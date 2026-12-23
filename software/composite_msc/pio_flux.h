#ifndef FLOPTINI_PIO_FLUX_H
#define FLOPTINI_PIO_FLUX_H

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include "mfm_codec.h"

// Pin assignments matching floptini.kicad_sch
#define FLOPTINI_PIN_RDATA      2
#define FLOPTINI_PIN_WDATA      3
#define FLOPTINI_PIN_INDEX      4
#define FLOPTINI_PIN_WGATE      5
#define FLOPTINI_PIN_SIDE1      12
#define FLOPTINI_PIN_DENSITY    13
#define FLOPTINI_PIN_WPT        15
#define FLOPTINI_PIN_LED        17

// Maximum transitions per revolution (~100,000 max at 500 kbps HD + margin)
#define MAX_FLUX_TRANSITIONS    65000

void pio_flux_init(void);

size_t pio_flux_capture_revolution(uint32_t *tick_buf, size_t max_ticks, uint32_t timeout_ms);
bool pio_flux_write_revolution(const uint32_t *tick_buf, size_t tick_count, uint32_t timeout_ms);

bool floptini_hw_read_track(uint8_t cyl, uint8_t head, mfm_data_rate_t rate,
                            uint8_t expected_sectors, uint8_t *track_data_out,
                            mfm_track_report_t *report_out);

bool floptini_hw_write_track(uint8_t cyl, uint8_t head, mfm_data_rate_t rate,
                             uint8_t sectors_per_track, const uint8_t *track_data_in);

// Timed capture for hard-sectored disks (North Star / Vector Graphic) where ~INDEX fires every sector
size_t pio_flux_capture_timed_ms(uint32_t *tick_buf, size_t max_ticks, uint32_t duration_ms);

// Access the shared 65,000-entry flux buffer without extra SRAM allocation
uint32_t *pio_flux_get_shared_buf(size_t *max_entries);

#endif // FLOPTINI_PIO_FLUX_H

