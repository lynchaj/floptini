#include "p2_flux.h"
#include <string.h>
#include "hardware/pio.h"
#include "hardware/clocks.h"
#include "floptini_flux.pio.h"

#define SYS_CLK_MHZ 150.0f

uint16_t p2_crc16(const uint8_t *data, size_t len, uint16_t init) {
    uint16_t crc = init;
    for (size_t i = 0; i < len; i++) {
        crc ^= (uint16_t)data[i] << 8;
        for (int b = 0; b < 8; b++) {
            if (crc & 0x8000) crc = (crc << 1) ^ 0x1021;
            else              crc <<= 1;
        }
    }
    return crc;
}

void p2_fill_lfsr_sector(uint8_t *buf, size_t len, uint8_t cyl, uint8_t head, uint8_t sec) {
    uint16_t lfsr = (uint16_t)(((cyl & 0x7F) << 8) | ((head & 0x01) << 7) | (sec & 0x7F));
    if (lfsr == 0) lfsr = 0xACE1u;

    for (size_t i = 0; i < len; i++) {
        buf[i] = (uint8_t)(lfsr & 0xFFu);
        uint16_t lsb = lfsr & 1u;
        lfsr >>= 1;
        if (lsb) lfsr ^= 0xB400u; // Maximal-length 16-bit Galois polynomial
    }
}

int p2_verify_lfsr_sector(const uint8_t *buf, size_t len, uint8_t cyl, uint8_t head, uint8_t sec) {
    uint16_t lfsr = (uint16_t)(((cyl & 0x7F) << 8) | ((head & 0x01) << 7) | (sec & 0x7F));
    if (lfsr == 0) lfsr = 0xACE1u;

    for (size_t i = 0; i < len; i++) {
        uint8_t expected = (uint8_t)(lfsr & 0xFFu);
        if (buf[i] != expected) return (int)i;
        uint16_t lsb = lfsr & 1u;
        lfsr >>= 1;
        if (lsb) lfsr ^= 0xB400u;
    }
    return -1; // All bytes matched
}

bool p2_capture_revolution(uint32_t *ticks_buf, uint32_t max_samples,
                           uint32_t *out_count, double *out_rev_ms) {
    PIO pio = pio0;
    uint sm = 0;
    uint offset = pio_add_program(pio, &flux_capture_program);

    pio_sm_config c = flux_capture_program_get_default_config(offset);
    sm_config_set_jmp_pin(&c, PIN_RDATA);
    sm_config_set_in_shift(&c, false, false, 32);
    sm_config_set_fifo_join(&c, PIO_FIFO_JOIN_RX);
    sm_config_set_clkdiv(&c, 1.0f);

    pio_sm_init(pio, sm, offset, &c);
    pio_sm_set_enabled(pio, sm, true);

    // Wait for first INDEX edge (timeout 600 ms)
    uint64_t wait_start = time_us_64();
    while (floptini_get_in(PIN_INDEX)) {
        if (time_us_64() - wait_start > 600000) goto fail;
    }
    while (!floptini_get_in(PIN_INDEX)) {
        if (time_us_64() - wait_start > 600000) goto fail;
    }

    uint64_t t_rev_start = time_us_64();
    // Wait for INDEX pulse to fall so we detect the second INDEX rising edge
    while (floptini_get_in(PIN_INDEX)) {
        if (!pio_sm_is_rx_fifo_empty(pio, sm) && *out_count < max_samples) {
            uint32_t raw = pio_sm_get(pio, sm);
            ticks_buf[(*out_count)++] = (0xFFFFFFFFu - raw) * 2u; // 2 cycles/loop
        }
        if (time_us_64() - t_rev_start > 400000) goto fail;
    }

    *out_count = 0;
    while (!floptini_get_in(PIN_INDEX)) {
        while (!pio_sm_is_rx_fifo_empty(pio, sm)) {
            uint32_t raw = pio_sm_get(pio, sm);
            if (*out_count < max_samples) {
                ticks_buf[(*out_count)++] = (0xFFFFFFFFu - raw) * 2u;
            }
        }
        if (time_us_64() - t_rev_start > 400000) goto fail;
    }

    uint64_t t_rev_end = time_us_64();
    *out_rev_ms = (t_rev_end - t_rev_start) / 1000.0;

    pio_sm_set_enabled(pio, sm, false);
    pio_remove_program(pio, &flux_capture_program, offset);
    return true;

fail:
    pio_sm_set_enabled(pio, sm, false);
    pio_remove_program(pio, &flux_capture_program, offset);
    return false;
}





void p2_analyze_histogram(const uint32_t *ticks_buf, uint32_t count,
                          double rev_ms, track_decode_t *out) {
    memset(out->hist_bins, 0, sizeof(out->hist_bins));
    out->sample_count = count;
    out->rev_ms = rev_ms;
    out->rpm = (rev_ms > 0.0) ? (60000.0 / rev_ms) : 0.0;

    uint32_t hd_hits = 0; // 1.65 - 4.35 us
    uint32_t dd_hits = 0; // 3.40 - 8.60 us
    uint32_t mid_6us = 0; // 5.30 - 6.70 us (distinguishes DD MFM from SD FM)

    for (uint32_t i = 0; i < count; i++) {
        float us = (float)ticks_buf[i] / SYS_CLK_MHZ;
        int bin = (int)(us * 2.0f);
        if (bin >= 0 && bin < 24) out->hist_bins[bin]++;

        if (us >= 1.65f && us <= 4.35f) hd_hits++;
        if (us >= 3.40f && us <= 8.60f) dd_hits++;
        if (us >= 5.30f && us <= 6.70f) mid_6us++;
    }

    if (count < 500) {
        out->detected_enc = ENC_AUTO;
    } else if (hd_hits > (count * 80u) / 100u && mid_6us < (count / 20u)) {
        out->detected_enc = ENC_HD_MFM;
    } else if (dd_hits > (count * 80u) / 100u && mid_6us > (count / 15u)) {
        out->detected_enc = ENC_DD_MFM;
    } else if (dd_hits > (count * 75u) / 100u) {
        out->detected_enc = ENC_SD_FM;
    } else {
        out->detected_enc = ENC_AUTO;
    }
}

void p2_decode_track(const uint32_t *ticks_buf, uint32_t count,
                     floptini_enc_t enc_hint, track_decode_t *out) {
    out->sector_count = 0;
    floptini_enc_t enc = (enc_hint == ENC_AUTO) ? out->detected_enc : enc_hint;
    if (enc == ENC_AUTO) enc = ENC_DD_MFM;

    // Nominal half-bit cell in 150 MHz ticks: HD=150 (1.0 us), DD=300 (2.0 us)
    float cell_ticks = (enc == ENC_HD_MFM) ? 150.0f : 300.0f;
    uint16_t shift_reg = 0;
    uint8_t cur_byte = 0;
    int bit_cnt = 0;
    bool synced = false;

    enum { STATE_SEARCH, STATE_IDAM, STATE_DAM } state = STATE_SEARCH;
    uint8_t hdr_buf[7];
    int hdr_idx = 0;
    decoded_sector_t *cur_sec = NULL;
    int data_idx = 0;

    for (uint32_t i = 0; i < count; i++) {
        float interval = (float)ticks_buf[i];
        int cells = (int)((interval / cell_ticks) + 0.5f);
        if (cells < 2) cells = 2;
        if (cells > 5) {
            synced = false;
            state = STATE_SEARCH;
            continue;
        }

        // Adapt cell period gently to track spindle speed variations
        float measured_cell = interval / (float)cells;
        cell_ticks = cell_ticks * 0.90f + measured_cell * 0.10f;

        // Emit (cells - 1) '0' bits followed by '1' flux transition bit
        for (int c = 0; c < cells; c++) {
            uint16_t bit = (c == cells - 1) ? 1u : 0u;
            shift_reg = (uint16_t)((shift_reg << 1) | bit);

            // Detect 0xA1 sync byte with missing clock (0x4489 in MFM)
            if (shift_reg == 0x4489u) {
                synced = true;
                bit_cnt = 0;
                cur_byte = 0;
                continue;
            }

            if (!synced) continue;

            bit_cnt++;
            if ((bit_cnt & 1) == 0) {
                // Even half-cell holds data bit in MFM
                cur_byte = (uint8_t)((cur_byte << 1) | bit);
            }

            if (bit_cnt == 16) {
                bit_cnt = 0;
                if (state == STATE_SEARCH) {
                    if (cur_byte == 0xFE && out->sector_count < MAX_SECTORS_PER_TRACK) {
                        hdr_buf[0] = 0xFE;
                        hdr_idx = 1;
                        state = STATE_IDAM;
                    } else if ((cur_byte == 0xFB || cur_byte == 0xF8) && cur_sec != NULL) {
                        cur_sec->data_found = true;
                        data_idx = 0;
                        hdr_buf[0] = cur_byte;
                        state = STATE_DAM;
                    }
                } else if (state == STATE_IDAM) {
                    hdr_buf[hdr_idx++] = cur_byte;
                    if (hdr_idx == 7) {
                        decoded_sector_t *s = &out->sectors[out->sector_count++];
                        memset(s, 0, sizeof(*s));
                        s->id_found  = true;
                        s->cyl       = hdr_buf[1];
                        s->head      = hdr_buf[2];
                        s->sec_id    = hdr_buf[3];
                        s->size_code = hdr_buf[4] & 0x03u;
                        s->byte_len  = (uint16_t)(128u << s->size_code);
                        uint16_t rx_crc   = ((uint16_t)hdr_buf[5] << 8) | hdr_buf[6];
                        uint16_t calc_crc = p2_crc16(hdr_buf, 5, 0xCDB4u); // 3x 0xA1 CRC init
                        s->id_crc_ok = (rx_crc == calc_crc);
                        cur_sec = s;
                        state = STATE_SEARCH;
                    }
                } else if (state == STATE_DAM) {
                    if (data_idx < cur_sec->byte_len) {
                        cur_sec->data[data_idx++] = cur_byte;
                    } else if (data_idx == cur_sec->byte_len) {
                        hdr_buf[1] = cur_byte; // CRC high
                        data_idx++;
                    } else {
                        uint16_t rx_crc   = ((uint16_t)hdr_buf[1] << 8) | cur_byte;
                        uint16_t calc_crc = p2_crc16(&hdr_buf[0], 1, 0xCDB4u);
                        calc_crc = p2_crc16(cur_sec->data, cur_sec->byte_len, calc_crc);
                        cur_sec->data_crc_ok = (rx_crc == calc_crc);
                        cur_sec = NULL;
                        state = STATE_SEARCH;
                    }
                }
            }
        }
    }
}






bool p2_write_flux_track(const uint32_t *ticks_buf, uint32_t count) {
    if (count == 0 || floptini_get_in(PIN_WPT)) return false;

    PIO pio = pio0;
    uint sm = 1;
    uint offset = pio_add_program(pio, &flux_write_program);

    pio_gpio_init(pio, PIN_WDATA);
    pio_gpio_init(pio, PIN_WGATE);
    pio_sm_set_consecutive_pindirs(pio, sm, PIN_WDATA, 1, true);
    pio_sm_set_consecutive_pindirs(pio, sm, PIN_WGATE, 1, true);

    pio_sm_config c = flux_write_program_get_default_config(offset);
    sm_config_set_out_pins(&c, PIN_WDATA, 1);
    sm_config_set_set_pins(&c, PIN_WGATE, 1);
    sm_config_set_fifo_join(&c, PIO_FIFO_JOIN_TX);
    sm_config_set_clkdiv(&c, 1.0f);

    pio_sm_init(pio, sm, offset, &c);
    pio_sm_set_enabled(pio, sm, true);

    uint64_t t_start = time_us_64();

    for (uint32_t i = 0; i < count; i++) {
        while (pio_sm_is_tx_fifo_full(pio, sm)) {
            if (time_us_64() - t_start > 600000) goto fail;
        }
        pio_sm_put(pio, sm, ticks_buf[i]);
    }
    while (pio_sm_is_tx_fifo_full(pio, sm)) {
        if (time_us_64() - t_start > 600000) goto fail;
    }
    pio_sm_put(pio, sm, 0u); // End sentinel

    while (!pio_sm_is_tx_fifo_empty(pio, sm)) {
        if (time_us_64() - t_start > 600000) goto fail;
    }
    sleep_us(20);

    pio_sm_set_enabled(pio, sm, false);
    pio_remove_program(pio, &flux_write_program, offset);

    // Restore standard SIO control on WDATA and WGATE with inactive levels
    gpio_init(PIN_WDATA);
    floptini_set_out(PIN_WDATA, false);
    gpio_set_dir(PIN_WDATA, GPIO_OUT);

    gpio_init(PIN_WGATE);
    floptini_set_out(PIN_WGATE, false);
    gpio_set_dir(PIN_WGATE, GPIO_OUT);
    return true;

fail:
    pio_sm_set_enabled(pio, sm, false);
    pio_remove_program(pio, &flux_write_program, offset);
    gpio_init(PIN_WDATA);
    floptini_set_out(PIN_WDATA, false);
    gpio_set_dir(PIN_WDATA, GPIO_OUT);
    gpio_init(PIN_WGATE);
    floptini_set_out(PIN_WGATE, false);
    gpio_set_dir(PIN_WGATE, GPIO_OUT);
    return false;
}

typedef struct {
    uint32_t *buf;
    uint32_t max;
    uint32_t count;
    uint32_t cell_ticks;
    int32_t  precomp_ticks;
    uint32_t accum_ticks;
    uint8_t  prev_bit;
    uint8_t  prev_cells;
} mfm_enc_ctx_t;

static void mfm_emit_byte(mfm_enc_ctx_t *ctx, uint8_t byte, bool is_a1_sync) {
    for (int b = 7; b >= 0; b--) {
        uint8_t d_bit = (byte >> b) & 1u;
        uint8_t c_bit = (!ctx->prev_bit && !d_bit) ? 1u : 0u;
        if (is_a1_sync && b == 2) c_bit = 0; // Suppress clock bit 5 for 0x4489 sync

        uint8_t pair[2] = { c_bit, d_bit };
        for (int p = 0; p < 2; p++) {
            ctx->accum_ticks += ctx->cell_ticks;
            if (pair[p]) {
                uint32_t interval = ctx->accum_ticks;
                if (ctx->precomp_ticks != 0 && ctx->prev_cells == 2 &&
                    interval > (ctx->cell_ticks * 2 + 40)) {
                    interval += (uint32_t)ctx->precomp_ticks;
                }
                if (ctx->count < ctx->max) {
                    ctx->buf[ctx->count++] = interval;
                }
                ctx->prev_cells = (uint8_t)(ctx->accum_ticks / ctx->cell_ticks);
                ctx->accum_ticks = 0;
            }
        }
        ctx->prev_bit = d_bit;
    }
}

uint32_t p2_build_pattern_track(uint32_t *ticks_buf, uint32_t max_samples,
                                uint8_t cyl, floptini_enc_t enc) {
    bool is_hd = (enc == ENC_HD_MFM);
    mfm_enc_ctx_t ctx = {
        .buf = ticks_buf,
        .max = max_samples,
        .count = 0,
        .cell_ticks = is_hd ? 150u : 300u,
        .precomp_ticks = (cyl >= 40) ? (is_hd ? 18 : 30) : 0, // ~120-200 ns
        .accum_ticks = 0,
        .prev_bit = 0,
        .prev_cells = 2
    };

    uint32_t track_bytes = is_hd ? 12200u : 6100u;
    for (uint32_t i = 0; i < track_bytes; i++) {
        mfm_emit_byte(&ctx, (i & 1u) ? 0x6Du : 0xDBu, false);
    }
    return ctx.count;
}

uint32_t p2_build_formatted_track(uint32_t *ticks_buf, uint32_t max_samples,
                                  uint8_t cyl, uint8_t head, uint8_t num_sectors,
                                  uint8_t interleave, floptini_enc_t enc,
                                  bool fill_lfsr) {
    bool is_hd = (enc == ENC_HD_MFM);
    if (num_sectors == 0 || num_sectors > MAX_SECTORS_PER_TRACK) {
        num_sectors = is_hd ? 18 : 9;
    }
    if (interleave == 0 || interleave >= num_sectors) interleave = 1;

    uint8_t order[MAX_SECTORS_PER_TRACK] = {0};
    bool used[MAX_SECTORS_PER_TRACK] = {false};
    uint8_t slot = 0;
    for (uint8_t s = 0; s < num_sectors; s++) {
        while (used[slot]) slot = (uint8_t)((slot + 1) % num_sectors);
        order[slot] = (uint8_t)(s + 1);
        used[slot] = true;
        slot = (uint8_t)((slot + interleave) % num_sectors);
    }

    mfm_enc_ctx_t ctx = {
        .buf = ticks_buf,
        .max = max_samples,
        .count = 0,
        .cell_ticks = is_hd ? 150u : 300u,
        .precomp_ticks = (cyl >= 40) ? (is_hd ? 18 : 30) : 0,
        .accum_ticks = 0,
        .prev_bit = 0,
        .prev_cells = 2
    };

    // GAP4A (80x 0x4E) + Sync (12x 0x00)
    for (int i = 0; i < 80; i++) mfm_emit_byte(&ctx, 0x4E, false);
    for (int i = 0; i < 12; i++) mfm_emit_byte(&ctx, 0x00, false);

    uint8_t sec_buf[512];
    uint8_t gap3_len = is_hd ? 84 : 50;

    for (uint8_t idx = 0; idx < num_sectors; idx++) {
        uint8_t sec_id = order[idx];

        // IDAM Sync (12x 0x00, 3x 0xA1, 0xFE)
        for (int i = 0; i < 12; i++) mfm_emit_byte(&ctx, 0x00, false);
        for (int i = 0; i < 3; i++)  mfm_emit_byte(&ctx, 0xA1, true);
        mfm_emit_byte(&ctx, 0xFE, false);

        uint8_t id_hdr[5] = { 0xFE, cyl, head, sec_id, 0x02 }; // 512-byte sectors
        uint16_t id_crc = p2_crc16(id_hdr, 5, 0xCDB4u);
        mfm_emit_byte(&ctx, cyl, false);
        mfm_emit_byte(&ctx, head, false);
        mfm_emit_byte(&ctx, sec_id, false);
        mfm_emit_byte(&ctx, 0x02, false);
        mfm_emit_byte(&ctx, (uint8_t)(id_crc >> 8), false);
        mfm_emit_byte(&ctx, (uint8_t)(id_crc & 0xFF), false);

        // GAP2 (22x 0x4E)
        for (int i = 0; i < 22; i++) mfm_emit_byte(&ctx, 0x4E, false);

        // DAM Sync (12x 0x00, 3x 0xA1, 0xFB)
        for (int i = 0; i < 12; i++) mfm_emit_byte(&ctx, 0x00, false);
        for (int i = 0; i < 3; i++)  mfm_emit_byte(&ctx, 0xA1, true);
        mfm_emit_byte(&ctx, 0xFB, false);

        if (fill_lfsr) p2_fill_lfsr_sector(sec_buf, 512, cyl, head, sec_id);
        else           memset(sec_buf, 0xE5, 512);

        uint8_t dam_mark = 0xFB;
        uint16_t data_crc = p2_crc16(&dam_mark, 1, 0xCDB4u);
        data_crc = p2_crc16(sec_buf, 512, data_crc);

        for (int b = 0; b < 512; b++) mfm_emit_byte(&ctx, sec_buf[b], false);
        mfm_emit_byte(&ctx, (uint8_t)(data_crc >> 8), false);
        mfm_emit_byte(&ctx, (uint8_t)(data_crc & 0xFF), false);

        // GAP3
        for (int i = 0; i < gap3_len; i++) mfm_emit_byte(&ctx, 0x4E, false);
    }

    // Short GAP4B tail without overflowing INDEX
    for (int i = 0; i < 64; i++) mfm_emit_byte(&ctx, 0x4E, false);
    return ctx.count;
}
