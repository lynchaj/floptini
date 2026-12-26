#ifndef P2_TESTS_H
#define P2_TESTS_H

#include <stdint.h>
#include <stdbool.h>
#include "floptini_hw.h"
#include "p2_flux.h"

typedef struct {
    floptini_state_t hw;
    uint8_t target_cyl;
    uint8_t target_head;
    uint8_t target_sec;
    floptini_enc_t enc_mode;
    floptini_enc_t detected_enc;
    double last_rpm;
} p2_ctx_t;

const char *p2_enc_name(floptini_enc_t enc);

// Gate 1: Capture 1 revolution & print flux interval histogram + RPM/encoding
void p2_test_identify_histogram(p2_ctx_t *ctx);

// Gate 2: Soft-decode track IDAM/DAM & dump single sector
void p2_test_read_track(p2_ctx_t *ctx);
void p2_test_read_sector_dump(p2_ctx_t *ctx);
void p2_test_loop_read_track(p2_ctx_t *ctx);

// Gate 3: Worst-case flux pattern track write & histogram verify
void p2_test_pattern_track(p2_ctx_t *ctx);

// Gate 4: LFSR sector write/verify & track/disk format
void p2_test_write_verify_lfsr_sector(p2_ctx_t *ctx);
void p2_test_format_track(p2_ctx_t *ctx);
void p2_test_format_disk(p2_ctx_t *ctx);

// Gate 5: Full-surface LFSR bad sector scan
void p2_test_bad_sector_scan(p2_ctx_t *ctx);

#endif // P2_TESTS_H
