#include "floptini_hw.h"

void floptini_hw_init(floptini_state_t *state) {
    const uint out_pins[] = {
        PIN_WDATA, PIN_WGATE, PIN_STEP, PIN_DIR,
        PIN_MOTEA, PIN_DRVSEL0, PIN_DRVSEL1, PIN_DRVSEL2,
        PIN_SIDE1, PIN_DENSITY, PIN_LED, PIN_INU_HDL, PIN_DS3_OUT
    };

    // Pre-load INACTIVE state (0) BEFORE enabling outputs to prevent boot glitches
    for (size_t i = 0; i < sizeof(out_pins) / sizeof(out_pins[0]); i++) {
        gpio_init(out_pins[i]);
        floptini_set_out(out_pins[i], false);
        gpio_set_dir(out_pins[i], GPIO_OUT);
    }

    const uint in_pins[] = {
        PIN_RDATA, PIN_INDEX, PIN_TRK00, PIN_WPT, PIN_DSKCHG, PIN_DS3_IN
    };

    // External 10K pull-ups to VDD (RN5) are on board; disable internal pulls
    for (size_t i = 0; i < sizeof(in_pins) / sizeof(in_pins[0]); i++) {
        gpio_init(in_pins[i]);
        gpio_set_dir(in_pins[i], GPIO_IN);
        gpio_disable_pulls(in_pins[i]);
    }

    if (state) {
        state->active_drive  = -1;
        state->current_track = -1;
        state->motor_on      = false;
        state->side1         = false;
        state->density_hd    = false;
        state->inu_hdl       = false;
    }
}

void floptini_hw_reset_idle(floptini_state_t *state) {
    floptini_hw_init(state);
}

void floptini_select_drive(floptini_state_t *state, int drive_num) {
    floptini_set_out(PIN_DRVSEL0, false);
    floptini_set_out(PIN_DRVSEL1, false);
    floptini_set_out(PIN_DRVSEL2, false);
    floptini_set_out(PIN_DS3_OUT, false);

    switch (drive_num) {
        case 0: floptini_set_out(PIN_DRVSEL0, true); break;
        case 1: floptini_set_out(PIN_DRVSEL1, true); break;
        case 2: floptini_set_out(PIN_DRVSEL2, true); break;
        case 3: floptini_set_out(PIN_DS3_OUT, true); break;
        default: drive_num = -1; break;
    }
    floptini_set_out(PIN_LED, drive_num >= 0);

    if (state) {
        state->active_drive = drive_num;
    }
}

void floptini_set_motor(floptini_state_t *state, bool on) {
    floptini_set_out(PIN_MOTEA, on);
    if (state) state->motor_on = on;
}

void floptini_set_side(floptini_state_t *state, bool side1) {
    floptini_set_out(PIN_SIDE1, side1);
    if (state) state->side1 = side1;
}

void floptini_set_density(floptini_state_t *state, bool hd) {
    floptini_set_out(PIN_DENSITY, hd);
    if (state) state->density_hd = hd;
}

void floptini_set_inu_hdl(floptini_state_t *state, bool active) {
    floptini_set_out(PIN_INU_HDL, active);
    if (state) state->inu_hdl = active;
}

void floptini_step_head(floptini_state_t *state, bool step_in) {
    floptini_set_out(PIN_DIR, step_in);
    sleep_us(10); // Direction setup time before step pulse
    floptini_set_out(PIN_STEP, true);
    sleep_us(10); // Shugart minimum step pulse width (~1-3 us)
    floptini_set_out(PIN_STEP, false);
    sleep_ms(6);  // Safe 6 ms step rate for 5.25" & 3.5" drives

    if (!state) return;

    if (floptini_get_in(PIN_TRK00)) {
        state->current_track = 0;
    } else if (state->current_track >= 0) {
        state->current_track += step_in ? 1 : -1;
        if (state->current_track < 0) state->current_track = 0;
    }
}

bool floptini_seek_track_0(floptini_state_t *state, int *steps_taken) {
    for (int i = 0; i < 85; i++) {
        if (floptini_get_in(PIN_TRK00)) {
            if (state) state->current_track = 0;
            if (steps_taken) *steps_taken = i;
            return true;
        }
        floptini_step_head(state, false);
    }
    if (steps_taken) *steps_taken = 85;
    return false;
}

bool floptini_seek_to_track(floptini_state_t *state, int target_track) {
    if (!state) return false;
    if (state->current_track < 0) {
        if (!floptini_seek_track_0(state, NULL)) return false;
    }
    while (state->current_track < target_track) {
        floptini_step_head(state, true);
    }
    while (state->current_track > target_track && !floptini_get_in(PIN_TRK00)) {
        floptini_step_head(state, false);
    }
    return (state->current_track == target_track);
}

bool floptini_clear_disk_change(floptini_state_t *state) {
    if (floptini_get_in(PIN_TRK00)) {
        floptini_step_head(state, true);
        floptini_step_head(state, false);
    } else {
        floptini_step_head(state, false);
        floptini_step_head(state, true);
    }
    return !floptini_get_in(PIN_DSKCHG);
}

bool floptini_measure_rpm(double *period_ms_out, double *rpm_out, const char **err_msg) {
    uint32_t start_wait = to_ms_since_boot(get_absolute_time());

    while (floptini_get_in(PIN_INDEX)) {
        if (to_ms_since_boot(get_absolute_time()) - start_wait > 1000) {
            if (err_msg) *err_msg = "Timeout: ~INDEX stuck active.";
            return false;
        }
    }
    while (!floptini_get_in(PIN_INDEX)) {
        if (to_ms_since_boot(get_absolute_time()) - start_wait > 1000) {
            if (err_msg) *err_msg = "Timeout: No ~INDEX pulse detected (check Drive Select, ~MTRON, or disk).";
            return false;
        }
    }

    uint64_t t1 = time_us_64();
    sleep_ms(10); // Skip past ~2-4 ms index pulse width

    while (!floptini_get_in(PIN_INDEX)) {
        if (time_us_64() - t1 > 1000000) {
            if (err_msg) *err_msg = "Timeout waiting for second ~INDEX pulse.";
            return false;
        }
    }
    uint64_t t2 = time_us_64();
    double period_ms = (t2 - t1) / 1000.0;

    if (period_ms_out) *period_ms_out = period_ms;
    if (rpm_out) *rpm_out = 60000.0 / period_ms;
    return true;
}
