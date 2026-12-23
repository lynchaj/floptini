#include "floppy_drive.h"
#include "pio_flux.h"
#include "pico/stdlib.h"

static floppy_drive_state_t fdd = {
    .active_drive     = 0,
    .current_cyl      = -1,
    .motor_on         = false,
    .last_activity_ms = 0,
    .step_rate_ms     = FDD_STEP_RATE_MS
};

static inline uint32_t fdd_now_ms(void) {
    return to_ms_since_boot(get_absolute_time());
}

static inline void fdd_out(uint pin, bool active) {
    // Inverting 74LS06 / 74AHCT1G14 drivers: 1 = active-low on Shugart bus
    gpio_put(pin, active ? 1 : 0);
}

static inline bool fdd_in(uint pin) {
    // Inverting inputs: 1 = active-low on Shugart bus
    return gpio_get(pin) != 0;
}

static void fdd_select_bus(bool select) {
    fdd_out(FDD_PIN_DRVSEL0, false);
    fdd_out(FDD_PIN_DRVSEL1, false);
    fdd_out(FDD_PIN_DRVSEL2, false);
    fdd_out(FDD_PIN_DS3_OUT, false);

    if (select) {
        switch (fdd.active_drive) {
            case 0: fdd_out(FDD_PIN_DRVSEL0, true); break;
            case 1: fdd_out(FDD_PIN_DRVSEL1, true); break;
            case 2: fdd_out(FDD_PIN_DRVSEL2, true); break;
            case 3: fdd_out(FDD_PIN_DS3_OUT, true); break;
            default: break;
        }
    }
    fdd_out(FDD_PIN_LED, select);
}

static void fdd_step_pulse(bool step_in) {
    fdd_out(FDD_PIN_DIR, step_in);
    sleep_us(10); // Direction setup time before ~STEP edge
    fdd_out(FDD_PIN_STEP, true);
    sleep_us(10); // Minimum ~STEP pulse width
    fdd_out(FDD_PIN_STEP, false);
    sleep_ms(fdd.step_rate_ms);

    if (fdd_in(FDD_PIN_TRK00)) {
        fdd.current_cyl = 0;
    } else if (fdd.current_cyl >= 0) {
        fdd.current_cyl += step_in ? 1 : -1;
        if (fdd.current_cyl < 0) fdd.current_cyl = 0;
    }
}

void floppy_drive_init(uint8_t drive_select) {
    const uint out_pins[] = {
        FDD_PIN_WDATA, FDD_PIN_WGATE, FDD_PIN_STEP, FDD_PIN_DIR,
        FDD_PIN_MOTEA, FDD_PIN_DRVSEL0, FDD_PIN_DRVSEL1, FDD_PIN_DRVSEL2,
        FDD_PIN_SIDE1, FDD_PIN_DENSITY, FDD_PIN_LED, FDD_PIN_INU_HDL, FDD_PIN_DS3_OUT
    };

    // Pre-load INACTIVE state (0) BEFORE enabling outputs for cold-start safety
    for (size_t i = 0; i < sizeof(out_pins) / sizeof(out_pins[0]); i++) {
        gpio_init(out_pins[i]);
        fdd_out(out_pins[i], false);
        gpio_set_dir(out_pins[i], GPIO_OUT);
    }

    const uint in_pins[] = {
        FDD_PIN_RDATA, FDD_PIN_INDEX, FDD_PIN_TRK00, FDD_PIN_WPT, FDD_PIN_DSKCHG, FDD_PIN_DS3_IN
    };

    // Board uses external 10K pull-ups (RN5); disable internal pulls
    for (size_t i = 0; i < sizeof(in_pins) / sizeof(in_pins[0]); i++) {
        gpio_init(in_pins[i]);
        gpio_set_dir(in_pins[i], GPIO_IN);
        gpio_disable_pulls(in_pins[i]);
    }

    fdd.active_drive     = (drive_select <= 3) ? drive_select : 0;
    fdd.current_cyl      = -1;
    fdd.motor_on         = false;
    fdd.last_activity_ms = fdd_now_ms();
}

void floppy_drive_motor_on(void) {
    fdd.last_activity_ms = fdd_now_ms();
    fdd_select_bus(true);
    if (!fdd.motor_on) {
        fdd_out(FDD_PIN_MOTEA, true);
        sleep_ms(FDD_MOTOR_SPINUP_MS);
        fdd.motor_on = true;
    }
}

void floppy_drive_motor_off(void) {
    fdd_out(FDD_PIN_WGATE, false);
    fdd_out(FDD_PIN_MOTEA, false);
    fdd_select_bus(false);
    fdd.motor_on = false;
}

void floppy_drive_task(void) {
    if (fdd.motor_on && (fdd_now_ms() - fdd.last_activity_ms) >= FDD_MOTOR_IDLE_OFF_MS) {
        floppy_drive_motor_off();
    }
}

bool floppy_drive_recalibrate(void) {
    fdd_select_bus(true);
    for (int i = 0; i < 85; i++) {
        if (fdd_in(FDD_PIN_TRK00)) {
            fdd.current_cyl = 0;
            sleep_ms(FDD_HEAD_SETTLE_MS);
            return true;
        }
        fdd_step_pulse(false); // Step outward toward Track 0
    }
    fdd.current_cyl = -1;
    return false;
}

bool floppy_drive_seek(uint8_t target_cyl) {
    if (target_cyl > 84) return false;
    fdd.last_activity_ms = fdd_now_ms();
    fdd_select_bus(true);

    if (fdd.current_cyl < 0) {
        if (!floppy_drive_recalibrate()) return false;
    }

    if (fdd.current_cyl == (int16_t)target_cyl) {
        return true;
    }

    while (fdd.current_cyl < (int16_t)target_cyl) {
        fdd_step_pulse(true);
    }
    while (fdd.current_cyl > (int16_t)target_cyl && !fdd_in(FDD_PIN_TRK00)) {
        fdd_step_pulse(false);
    }

    sleep_ms(FDD_HEAD_SETTLE_MS);
    return (fdd.current_cyl == (int16_t)target_cyl);
}

bool floppy_drive_is_write_protected(void) {
    fdd_select_bus(true);
    return fdd_in(FDD_PIN_WPT);
}

bool floppy_drive_disk_changed(void) {
    fdd_select_bus(true);
    return fdd_in(FDD_PIN_DSKCHG);
}

bool floppy_drive_clear_disk_change(void) {
    fdd_select_bus(true);
    if (fdd_in(FDD_PIN_TRK00)) {
        fdd_step_pulse(true);
        fdd_step_pulse(false);
    } else {
        fdd_step_pulse(false);
        fdd_step_pulse(true);
    }
    sleep_ms(FDD_HEAD_SETTLE_MS);
    return !fdd_in(FDD_PIN_DSKCHG);
}

bool floppy_drive_read_track(uint8_t cyl, uint8_t head, mfm_data_rate_t rate,
                             uint8_t expected_sectors, uint8_t *track_data_out,
                             mfm_track_report_t *report_out) {
    floppy_drive_motor_on();
    if (!floppy_drive_seek(cyl)) {
        return false;
    }
    fdd.last_activity_ms = fdd_now_ms();
    return floptini_hw_read_track(cyl, head, rate, expected_sectors, track_data_out, report_out);
}

bool floppy_drive_write_track(uint8_t cyl, uint8_t head, mfm_data_rate_t rate,
                              uint8_t sectors_per_track, const uint8_t *track_data_in) {
    if (floppy_drive_is_write_protected()) {
        return false;
    }
    floppy_drive_motor_on();
    if (!floppy_drive_seek(cyl)) {
        return false;
    }
    fdd.last_activity_ms = fdd_now_ms();
    return floptini_hw_write_track(cyl, head, rate, sectors_per_track, track_data_in);
}
