#include <stdio.h>
#include "pico/stdlib.h"
#include "floptini_hw.h"

static void run_seek_track_0(floptini_state_t *state) {
    int steps = 0;
    printf("Seeking Track 0...\n");
    if (floptini_seek_track_0(state, &steps)) {
        printf("Reached Track 0 after %d steps.\n", steps);
    } else {
        printf("WARNING: ~TRK00 never asserted after %d steps!\n", steps);
    }
}

static void run_seek_to_track(floptini_state_t *state, int target_track) {
    printf("Seeking to Track %d...\n", target_track);
    if (floptini_seek_to_track(state, target_track)) {
        printf("At Track %d (~TRK00=%d)\n",
               state->current_track, floptini_get_in(PIN_TRK00));
    } else {
        printf("Seek to Track %d failed (~TRK00=%d)\n",
               target_track, floptini_get_in(PIN_TRK00));
    }
}

static void run_full_stroke_sweep(floptini_state_t *state, int max_track) {
    printf("Running full-stroke seek sweep (0 -> %d -> 0)...\n", max_track);
    if (!floptini_seek_track_0(state, NULL)) {
        printf("WARNING: Could not find Track 0 to start sweep.\n");
        return;
    }

    for (int i = 0; i < max_track; i++) {
        floptini_step_head(state, true);
    }
    printf("Reached inner target (Track %d, ~TRK00=%d). Returning to Track 0...\n",
           state->current_track, floptini_get_in(PIN_TRK00));

    int return_steps = 0;
    while (!floptini_get_in(PIN_TRK00) && return_steps < (max_track + 5)) {
        floptini_step_head(state, false);
        return_steps++;
    }
    if (floptini_get_in(PIN_TRK00)) {
        state->current_track = 0;
        printf("Sweep complete: ~TRK00 re-asserted in %d outward steps (expected %d).\n",
               return_steps, max_track);
    } else {
        printf("WARNING: Missed steps on return (~TRK00 not asserted after %d steps).\n",
               return_steps);
    }
}

static void run_clear_disk_change(floptini_state_t *state) {
    printf("Clearing ~RDY-DC latch (before: ~RDY-DC=%d)...\n",
           floptini_get_in(PIN_DSKCHG));
    floptini_clear_disk_change(state);
    printf("After step toggle: ~RDY-DC=%d | ~TRK00=%d\n",
           floptini_get_in(PIN_DSKCHG), floptini_get_in(PIN_TRK00));
}

static void run_measure_rpm(void) {
    double period_ms = 0.0;
    double rpm = 0.0;
    const char *err = NULL;

    printf("Measuring spindle RPM (waiting for ~INDEX pulses)...\n");
    if (floptini_measure_rpm(&period_ms, &rpm, &err)) {
        printf("Index period: %.2f ms -> %.1f RPM\n", period_ms, rpm);
    } else {
        printf("%s\n", err);
    }
}

static void print_status(const floptini_state_t *state) {
    static const char *drv_names[] = { "DS0", "DS1", "DS2", "DS3" };
    const char *drv = (state->active_drive >= 0 && state->active_drive <= 3)
                      ? drv_names[state->active_drive] : "NONE";

    printf("\n--- Floptini Bus Status (1=Active/Asserted, 0=Inactive) ---\n");
    printf("Inputs : ~TRK00=%d | ~INDEX=%d | ~WPT=%d | ~RDY-DC=%d | ~RDATA=%d | ~DS3-IN=%d\n",
           floptini_get_in(PIN_TRK00), floptini_get_in(PIN_INDEX),
           floptini_get_in(PIN_WPT),   floptini_get_in(PIN_DSKCHG),
           floptini_get_in(PIN_RDATA), floptini_get_in(PIN_DS3_IN));
    printf("Outputs: Drive=%s | ~MTRON=%d | ~SIDE1=%d | ~HDL-DS=%d | ~INU-HDL=%d | Track=%d\n",
           drv, state->motor_on, state->side1,
           state->density_hd, state->inu_hdl, state->current_track);
}

static void print_menu(void) {
    printf("\n=== Floptini Hardware Bring-Up Monitor (Phase 1) ===\n");
    printf(" [s] Read all input & output status bits\n");
    printf(" [d] Cycle Drive Select (NONE -> DS0 -> DS1 -> DS2 -> DS3 + LED)\n");
    printf(" [m] Toggle Motor Enable (~MTRON)\n");
    printf(" [u] Toggle In-Use / Head Load (~INU-HDL, Pin 4)\n");
    printf(" [0] Seek Track 0 (~TRK00)\n");
    printf(" [4] Seek Track 40 (mid-disk / 40-trk inner)\n");
    printf(" [7] Seek Track 79 (80-trk inner)\n");
    printf(" [w] Full-stroke seek sweep (0 -> 79 -> 0)\n");
    printf(" [+] Step IN 1 track\n");
    printf(" [-] Step OUT 1 track\n");
    printf(" [c] Clear Disk Change latch (~RDY-DC step sequence)\n");
    printf(" [h] Toggle Head / Side (~SIDE1)\n");
    printf(" [k] Toggle Density Select (~HDL-DS)\n");
    printf(" [r] Measure Spindle RPM via ~INDEX\n");
    printf(" [x] Safe Idle Reset (all outputs INACTIVE)\n");
    printf(" [?] Show menu\n");
}

int main(void) {
    floptini_state_t state;
    floptini_hw_init(&state);
    stdio_init_all();

    while (!stdio_usb_connected()) {
        sleep_ms(100);
    }
    sleep_ms(200);

    printf("\nFloptini RP2350 Bring-Up Monitor (Phase 1) Ready.\n");
    print_menu();

    while (true) {
        int ch = getchar_timeout_us(100000);
        if (ch == PICO_ERROR_TIMEOUT) continue;

        switch (ch) {
            case 's':
                print_status(&state);
                break;
            case 'd': {
                int next = state.active_drive + 1;
                if (next > 3) next = -1;
                floptini_select_drive(&state, next);
                printf("Drive Select -> %s\n",
                       next < 0 ? "NONE (All Bus High)" :
                       (next == 0 ? "DS0 (Pin 10 Low)" :
                       (next == 1 ? "DS1 (Pin 12 Low)" :
                       (next == 2 ? "DS2 (Pin 14 Low)" : "DS3 (Pin 6 Low)"))));
                break;
            }
            case 'm':
                floptini_set_motor(&state, !state.motor_on);
                printf("~MTRON -> %s\n", state.motor_on ? "ON (Bus Low)" : "OFF (Bus High)");
                break;
            case 'u':
                floptini_set_inu_hdl(&state, !state.inu_hdl);
                printf("~INU-HDL (Pin 4) -> %s\n",
                       state.inu_hdl ? "ACTIVE (Bus Low)" : "INACTIVE (Bus High)");
                break;
            case '0':
                run_seek_track_0(&state);
                break;
            case '4':
                run_seek_to_track(&state, 40);
                break;
            case '7':
                run_seek_to_track(&state, 79);
                break;
            case 'w':
                run_full_stroke_sweep(&state, 79);
                break;
            case '+':
                floptini_step_head(&state, true);
                printf("Stepped IN -> Track %d (~TRK00=%d)\n",
                       state.current_track, floptini_get_in(PIN_TRK00));
                break;
            case '-':
                floptini_step_head(&state, false);
                printf("Stepped OUT -> Track %d (~TRK00=%d)\n",
                       state.current_track, floptini_get_in(PIN_TRK00));
                break;
            case 'c':
                run_clear_disk_change(&state);
                break;
            case 'h':
                floptini_set_side(&state, !state.side1);
                printf("~SIDE1 -> %s\n", state.side1 ? "Side 1 (Bus Low)" : "Side 0 (Bus High)");
                break;
            case 'k':
                floptini_set_density(&state, !state.density_hd);
                printf("~HDL-DS -> %s\n",
                       state.density_hd ? "HD 1.44MB (Bus Low)" : "DD 720KB (Bus High)");
                break;
            case 'r':
                run_measure_rpm();
                break;
            case 'x':
                floptini_hw_reset_idle(&state);
                printf("Safe Idle Reset: All Shugart outputs deasserted (Bus High).\n");
                break;
            case '?':
            case '\r':
            case '\n':
                print_menu();
                break;
            default:
                break;
        }
    }
}
