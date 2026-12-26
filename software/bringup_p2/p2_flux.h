#ifndef P2_FLUX_H
#define P2_FLUX_H

#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include "floptini_hw.h"

#define MAX_FLUX_SAMPLES 82000u   // Fits comfortably in RP2350 520 KB SRAM (~328 KB)
#define MAX_SECTORS_PER_TRACK 26

typedef enum {
    ENC_AUTO = 0,
    ENC_SD_FM,      // 125/250 kbps FM  (4 us / 8 us)
    ENC_DD_MFM,     // 250 kbps MFM     (4 us / 6 us / 8 us)
    ENC_HD_MFM      // 500 kbps MFM     (2 us / 3 us / 4 us)
} floptini_enc_t;

typedef struct {
    uint8_t  cyl;
    uint8_t  head;
    uint8_t  sec_id;
    uint8_t  size_code;     // 0=128, 1=256, 2=512, 3=1024
    uint16_t byte_len;
    bool     id_found;
    bool     id_crc_ok;
    bool     data_found;
    bool     data_crc_ok;
    uint8_t  data[1024];
} decoded_sector_t;

typedef struct {
    floptini_enc_t detected_enc;
    double   rpm;
    double   rev_ms;
    uint32_t sample_count;
    uint32_t hist_bins[24]; // 0.5 us bins from 0.0 us to 12.0 us
    int      sector_count;
    decoded_sector_t sectors[MAX_SECTORS_PER_TRACK];
} track_decode_t;

// Capture 1 revolution (INDEX-to-INDEX) of raw flux intervals (in 150 MHz ticks)
bool p2_capture_revolution(uint32_t *ticks_buf, uint32_t max_samples,
                           uint32_t *out_count, double *out_rev_ms);

// Build 0.5 us histogram and classify SD-FM / DD-MFM / HD-MFM
void p2_analyze_histogram(const uint32_t *ticks_buf, uint32_t count,
                          double rev_ms, track_decode_t *out);

// Decode MFM/FM IDAM & DAM fields from captured flux intervals
void p2_decode_track(const uint32_t *ticks_buf, uint32_t count,
                     floptini_enc_t enc_hint, track_decode_t *out);

// Write raw flux interval stream (ticks, 0-terminated) synced to INDEX
bool p2_write_flux_track(const uint32_t *ticks_buf, uint32_t count);

// Generate standard formatted MFM track with configurable interleave & write precomp
uint32_t p2_build_formatted_track(uint32_t *ticks_buf, uint32_t max_samples,
                                  uint8_t cyl, uint8_t head, uint8_t num_sectors,
                                  uint8_t interleave, floptini_enc_t enc,
                                  bool fill_lfsr);

// Generate worst-case peak-shift flux pattern track (0xDB / 0x6D)
uint32_t p2_build_pattern_track(uint32_t *ticks_buf, uint32_t max_samples,
                                uint8_t cyl, floptini_enc_t enc);

// Deterministic 16-bit Galois LFSR payload generator/verifier
void p2_fill_lfsr_sector(uint8_t *buf, size_t len, uint8_t cyl, uint8_t head, uint8_t sec);
int  p2_verify_lfsr_sector(const uint8_t *buf, size_t len, uint8_t cyl, uint8_t head, uint8_t sec);

// CRC-16 CCITT (init 0xFFFF, poly 0x1021)
uint16_t p2_crc16(const uint8_t *data, size_t len, uint16_t init);

#endif // P2_FLUX_H

