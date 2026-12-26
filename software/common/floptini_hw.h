#ifndef FLOPTINI_HW_H
#define FLOPTINI_HW_H

#include <stdbool.h>
#include "pico/stdlib.h"
#include "floptini_pins.h"

typedef struct {
    int active_drive;   // -1 = None, 0..3 = DS0..DS3
    int current_track;  // -1 = Unknown until Track 00 seek
    bool motor_on;
    bool side1;
    bool density_hd;
    bool inu_hdl;
} floptini_state_t;

// Low-level Shugart bus signal helpers
static inline void floptini_set_out(uint pin, bool active) {
    gpio_put(pin, INVERTING_DRIVER ? active : !active);
}

static inline bool floptini_get_in(uint pin) {
    bool raw = gpio_get(pin);
    return INVERTING_INPUT ? raw : !raw;
}

// Initialization & safe idle reset
void floptini_hw_init(floptini_state_t *state);
void floptini_hw_reset_idle(floptini_state_t *state);

// Drive & bus control lines
void floptini_select_drive(floptini_state_t *state, int drive_num);
void floptini_set_motor(floptini_state_t *state, bool on);
void floptini_set_side(floptini_state_t *state, bool side1);
void floptini_set_density(floptini_state_t *state, bool hd);
void floptini_set_inu_hdl(floptini_state_t *state, bool active);

// Head stepping & seeking
void floptini_step_head(floptini_state_t *state, bool step_in);
bool floptini_seek_track_0(floptini_state_t *state, int *steps_taken);
bool floptini_seek_to_track(floptini_state_t *state, int target_track);
bool floptini_clear_disk_change(floptini_state_t *state);

// Spindle speed measurement (returns true on success, false on timeout)
bool floptini_measure_rpm(double *period_ms_out, double *rpm_out, const char **err_msg);

#endif // FLOPTINI_HW_H
