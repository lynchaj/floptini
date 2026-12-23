#include "pio_flux.h"
#include "flux_io.pio.h"
#include "hardware/pio.h"
#include "hardware/dma.h"
#include "hardware/clocks.h"
#include "pico/stdlib.h"
#include <string.h>

static PIO  flux_pio    = pio0;
static uint sm_capture  = 0;
static uint sm_write    = 1;
static uint off_capture = 0;
static uint off_write   = 0;
static int  dma_chan_rx = -1;
static int  dma_chan_tx = -1;

static uint32_t shared_flux_buf[MAX_FLUX_TRANSITIONS];

static inline bool is_index_active(void) {
    return gpio_get(FLOPTINI_PIN_INDEX); // Active-HIGH at Pico after inverter
}

static inline bool is_write_protected(void) {
    return gpio_get(FLOPTINI_PIN_WPT);   // Active-HIGH at Pico when write-protected
}

static bool wait_for_index_rising_edge(uint32_t timeout_ms) {
    uint32_t start = to_ms_since_boot(get_absolute_time());
    while (is_index_active()) {
        if (to_ms_since_boot(get_absolute_time()) - start > timeout_ms) return false;
    }
    while (!is_index_active()) {
        if (to_ms_since_boot(get_absolute_time()) - start > timeout_ms) return false;
    }
    return true;
}

void pio_flux_init(void) {
    // 150 MHz / 6.0 = 25 MHz PIO clock (40 ns cycle, 80 ns per 2-cycle loop)
    float clkdiv = (float)clock_get_hz(clk_sys) / 25000000.0f;

    // Load & configure flux_capture state machine (JMP pin = ~RDATA on GP2)
    off_capture = pio_add_program(flux_pio, &flux_capture_program);
    pio_sm_config c_cap = flux_capture_program_get_default_config(off_capture);
    sm_config_set_in_pins(&c_cap, FLOPTINI_PIN_RDATA);
    sm_config_set_jmp_pin(&c_cap, FLOPTINI_PIN_RDATA);
    sm_config_set_clkdiv(&c_cap, clkdiv);
    sm_config_set_fifo_join(&c_cap, PIO_FIFO_JOIN_RX);
    pio_gpio_init(flux_pio, FLOPTINI_PIN_RDATA);
    pio_sm_set_consecutive_pindirs(flux_pio, sm_capture, FLOPTINI_PIN_RDATA, 1, false);
    pio_sm_init(flux_pio, sm_capture, off_capture, &c_cap);

    // Load & configure flux_write state machine (SET pin = ~WDATA on GP3)
    off_write = pio_add_program(flux_pio, &flux_write_program);
    pio_sm_config c_wr = flux_write_program_get_default_config(off_write);
    sm_config_set_set_pins(&c_wr, FLOPTINI_PIN_WDATA, 1);
    sm_config_set_clkdiv(&c_wr, clkdiv);
    sm_config_set_fifo_join(&c_wr, PIO_FIFO_JOIN_TX);
    pio_gpio_init(flux_pio, FLOPTINI_PIN_WDATA);
    pio_sm_set_consecutive_pindirs(flux_pio, sm_write, FLOPTINI_PIN_WDATA, 1, true);
    pio_sm_set_pins_with_mask(flux_pio, sm_write, 0, 1u << FLOPTINI_PIN_WDATA);
    pio_sm_init(flux_pio, sm_write, off_write, &c_wr);

    dma_chan_rx = dma_claim_unused_channel(true);
    dma_chan_tx = dma_claim_unused_channel(true);
}

size_t pio_flux_capture_revolution(uint32_t *tick_buf, size_t max_ticks, uint32_t timeout_ms) {
    if (!tick_buf || max_ticks == 0) return 0;

    pio_sm_set_enabled(flux_pio, sm_capture, false);
    pio_sm_clear_fifos(flux_pio, sm_capture);
    pio_sm_restart(flux_pio, sm_capture);
    pio_sm_exec(flux_pio, sm_capture, pio_encode_jmp(off_capture));

    dma_channel_config cfg = dma_channel_get_default_config(dma_chan_rx);
    channel_config_set_transfer_data_size(&cfg, DMA_SIZE_32);
    channel_config_set_read_increment(&cfg, false);
    channel_config_set_write_increment(&cfg, true);
    channel_config_set_dreq(&cfg, pio_get_dreq(flux_pio, sm_capture, false));

    dma_channel_configure(
        dma_chan_rx, &cfg,
        tick_buf,
        &flux_pio->rxf[sm_capture],
        max_ticks,
        false
    );

    if (!wait_for_index_rising_edge(timeout_ms)) return 0;

    dma_channel_start(dma_chan_rx);
    pio_sm_set_enabled(flux_pio, sm_capture, true);

    sleep_ms(10); // Clear ~2-4 ms index pulse width
    bool got_second_index = wait_for_index_rising_edge(timeout_ms);

    pio_sm_set_enabled(flux_pio, sm_capture, false);
    uint32_t remaining = dma_channel_hw_addr(dma_chan_rx)->transfer_count;
    dma_channel_abort(dma_chan_rx);

    if (!got_second_index) return 0;
    return max_ticks - remaining;
}

bool pio_flux_write_revolution(const uint32_t *tick_buf, size_t tick_count, uint32_t timeout_ms) {
    if (!tick_buf || tick_count == 0) return false;
    if (is_write_protected()) return false;

    pio_sm_set_enabled(flux_pio, sm_write, false);
    pio_sm_clear_fifos(flux_pio, sm_write);
    pio_sm_restart(flux_pio, sm_write);
    pio_sm_exec(flux_pio, sm_write, pio_encode_jmp(off_write));
    pio_sm_set_pins_with_mask(flux_pio, sm_write, 0, 1u << FLOPTINI_PIN_WDATA);

    dma_channel_config cfg = dma_channel_get_default_config(dma_chan_tx);
    channel_config_set_transfer_data_size(&cfg, DMA_SIZE_32);
    channel_config_set_read_increment(&cfg, true);
    channel_config_set_write_increment(&cfg, false);
    channel_config_set_dreq(&cfg, pio_get_dreq(flux_pio, sm_write, true));

    dma_channel_configure(
        dma_chan_tx, &cfg,
        &flux_pio->txf[sm_write],
        tick_buf,
        tick_count,
        false
    );

    if (!wait_for_index_rising_edge(timeout_ms)) return false;

    gpio_put(FLOPTINI_PIN_WGATE, 1);
    gpio_put(FLOPTINI_PIN_LED, 1);

    dma_channel_start(dma_chan_tx);
    pio_sm_set_enabled(flux_pio, sm_write, true);

    dma_channel_wait_for_finish_blocking(dma_chan_tx);
    while (!pio_sm_is_tx_fifo_empty(flux_pio, sm_write)) {
        tight_loop_contents();
    }
    sleep_us(20);

    pio_sm_set_enabled(flux_pio, sm_write, false);
    pio_sm_set_pins_with_mask(flux_pio, sm_write, 0, 1u << FLOPTINI_PIN_WDATA);
    gpio_put(FLOPTINI_PIN_WGATE, 0);
    gpio_put(FLOPTINI_PIN_LED, 0);

    return true;
}

bool floptini_hw_read_track(uint8_t cyl, uint8_t head, mfm_data_rate_t rate,
                            uint8_t expected_sectors, uint8_t *track_data_out,
                            mfm_track_report_t *report_out) {
    (void)cyl; // Caller seeks cylinder via stepper routine prior to calling
    gpio_put(FLOPTINI_PIN_SIDE1, head ? 1 : 0);
    gpio_put(FLOPTINI_PIN_DENSITY, (rate == MFM_RATE_HD_500K) ? 1 : 0);
    sleep_us(100);

    mfm_track_report_t local_report;
    mfm_track_report_t *rep = report_out ? report_out : &local_report;

    for (int attempt = 0; attempt < 3; attempt++) {
        size_t n = pio_flux_capture_revolution(shared_flux_buf, MAX_FLUX_TRANSITIONS, 500);
        if (n > 0 && mfm_decode_track(shared_flux_buf, n, rate, expected_sectors, track_data_out, rep)) {
            return true;
        }
    }
    return false;
}

bool floptini_hw_write_track(uint8_t cyl, uint8_t head, mfm_data_rate_t rate,
                             uint8_t sectors_per_track, const uint8_t *track_data_in) {
    if (is_write_protected()) return false;

    gpio_put(FLOPTINI_PIN_SIDE1, head ? 1 : 0);
    gpio_put(FLOPTINI_PIN_DENSITY, (rate == MFM_RATE_HD_500K) ? 1 : 0);
    sleep_us(100);

    size_t n = mfm_encode_track(cyl, head, sectors_per_track, rate,
                                track_data_in, shared_flux_buf, MAX_FLUX_TRANSITIONS);
    if (n == 0) return false;

    return pio_flux_write_revolution(shared_flux_buf, n, 500);
}

uint32_t *pio_flux_get_shared_buf(size_t *max_entries) {
    if (max_entries) *max_entries = MAX_FLUX_TRANSITIONS;
    return shared_flux_buf;
}

size_t pio_flux_capture_timed_ms(uint32_t *tick_buf, size_t max_ticks, uint32_t duration_ms) {
    if (!tick_buf || max_ticks == 0) return 0;

    pio_sm_set_enabled(flux_pio, sm_capture, false);
    pio_sm_clear_fifos(flux_pio, sm_capture);
    pio_sm_restart(flux_pio, sm_capture);
    pio_sm_exec(flux_pio, sm_capture, pio_encode_jmp(off_capture));

    dma_channel_config cfg = dma_channel_get_default_config(dma_chan_rx);
    channel_config_set_transfer_data_size(&cfg, DMA_SIZE_32);
    channel_config_set_read_increment(&cfg, false);
    channel_config_set_write_increment(&cfg, true);
    channel_config_set_dreq(&cfg, pio_get_dreq(flux_pio, sm_capture, false));

    dma_channel_configure(
        dma_chan_rx, &cfg,
        tick_buf,
        &flux_pio->rxf[sm_capture],
        max_ticks,
        false
    );

    dma_channel_start(dma_chan_rx);
    pio_sm_set_enabled(flux_pio, sm_capture, true);

    sleep_ms(duration_ms);

    pio_sm_set_enabled(flux_pio, sm_capture, false);
    uint32_t remaining = dma_channel_hw_addr(dma_chan_rx)->transfer_count;
    dma_channel_abort(dma_chan_rx);

    return max_ticks - remaining;
}
