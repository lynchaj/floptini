#ifndef FLOPTINI_FLOPPY_DRIVE_H
#define FLOPTINI_FLOPPY_DRIVE_H

#include <stdbool.h>
#include <stdint.h>
#include "mfm_codec.h"

// Pin assignments verified against floptini.kicad_sch
// All Shugart bus signals pass through inverting buffers:
//   GPIO = 0 -> Shugart bus HIGH (INACTIVE)
//   GPIO = 1 -> Shugart bus LOW  (ACTIVE)
#define FDD_PIN_WDATA       3   // ~WDATA   (J4 Pin 22)
#define FDD_PIN_WGATE       5   // ~WGATE   (J4 Pin 24)
#define FDD_PIN_STEP        6   // ~STEP    (J4 Pin 20)
#define FDD_PIN_DIR         7   // ~DIR     (J4 Pin 18: 0=Out toward Track 0, 1=In)
#define FDD_PIN_MOTEA       8   // ~MTRON   (J4 Pin 16)
#define FDD_PIN_DRVSEL0     9   // ~DS0     (J4 Pin 10)
#define FDD_PIN_DRVSEL1     10  // ~DS1     (J4 Pin 12)
#define FDD_PIN_DRVSEL2     11  // ~DS2     (J4 Pin 14)
#define FDD_PIN_SIDE1       12  // ~SIDE1   (J4 Pin 32: 0=Side 0, 1=Side 1)
#define FDD_PIN_DENSITY     13  // ~HDL-DS  (J4 Pin 2:  1=HD 1.44MB)
#define FDD_PIN_LED         17  // FDC Activity LED D4
#define FDD_PIN_INU_HDL     18  // ~INU-HDL (J4 Pin 4)
#define FDD_PIN_DS3_OUT     19  // ~DS3-RDY Out (J4 Pin 6)

#define FDD_PIN_RDATA       2   // ~RDATA   (J4 Pin 30)
#define FDD_PIN_INDEX       4   // ~INDEX   (J4 Pin 8)
#define FDD_PIN_TRK00       14  // ~TRK00   (J4 Pin 26)
#define FDD_PIN_WPT         15  // ~WPT     (J4 Pin 28)
#define FDD_PIN_DSKCHG      16  // ~RDY-DC  (J4 Pin 34)
#define FDD_PIN_DS3_IN      20  // ~DS3-RDY In (J4 Pin 6)

// Drive timing defaults
#define FDD_STEP_RATE_MS        3       // 3 ms step rate (safe for 3.5" & modern 5.25")
#define FDD_HEAD_SETTLE_MS      15      // 15 ms head settling time after seek
#define FDD_MOTOR_SPINUP_MS     500     // 500 ms spindle motor spin-up delay
#define FDD_MOTOR_IDLE_OFF_MS   3000    // Spin down motor after 3 seconds of inactivity

typedef struct {
    uint8_t active_drive;       // 0..3 (default 0 = ~DS0)
    int16_t current_cyl;        // -1 = uncalibrated, 0..84 = known cylinder
    bool    motor_on;
    uint32_t last_activity_ms;
    uint32_t step_rate_ms;
} floppy_drive_state_t;

// Initialize GPIOs in cold-start safe state (all bus lines HIGH/inactive)
void floppy_drive_init(uint8_t drive_select);

// Periodic housekeeping (call in main loop to spin down idle motor)
void floppy_drive_task(void);

// Motor, head, and seek primitives
void floppy_drive_motor_on(void);
void floppy_drive_motor_off(void);
bool floppy_drive_recalibrate(void);
bool floppy_drive_seek(uint8_t target_cyl);

// Status & media change helpers
bool floppy_drive_is_write_protected(void);
bool floppy_drive_disk_changed(void);
bool floppy_drive_clear_disk_change(void);

// High-level track I/O wrappers (selects drive, spins up motor, seeks, reads/writes)
bool floppy_drive_read_track(uint8_t cyl, uint8_t head, mfm_data_rate_t rate,
                             uint8_t expected_sectors, uint8_t *track_data_out,
                             mfm_track_report_t *report_out);

bool floppy_drive_write_track(uint8_t cyl, uint8_t head, mfm_data_rate_t rate,
                              uint8_t sectors_per_track, const uint8_t *track_data_in);

#endif // FLOPTINI_FLOPPY_DRIVE_H
