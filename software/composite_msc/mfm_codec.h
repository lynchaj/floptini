#ifndef FLOPTINI_MFM_CODEC_H
#define FLOPTINI_MFM_CODEC_H

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

// IBM System/34 MFM Special Sync & Address Marks
#define MFM_SYNC_A1_RAW         0x4489  // 0xA1 with missing clock between bits 4 & 5
#define MFM_SYNC_C2_RAW         0x5224  // 0xC2 with missing clock between bits 3 & 4
#define MFM_MARK_IAM            0xFC    // Index Address Mark (preceded by 3x 0xC2)
#define MFM_MARK_IDAM           0xFE    // ID Address Mark (preceded by 3x 0xA1)
#define MFM_MARK_DAM            0xFB    // Data Address Mark (preceded by 3x 0xA1)
#define MFM_MARK_DDAM           0xF8    // Deleted Data Address Mark (preceded by 3x 0xA1)

// Standard IBM PC 1.44 MB HD Gap Lengths (in bytes)
#define MFM_GAP4A_LEN           80      // Post-Index Gap (0x4E)
#define MFM_GAP1_LEN            50      // Post-IAM Gap (0x4E)
#define MFM_GAP2_LEN            22      // ID-to-Data Gap (0x4E)
#define MFM_GAP3_HD_LEN         108     // Inter-Sector Gap for 18-sector HD (0x4E)
#define MFM_GAP3_DD_LEN         80      // Inter-Sector Gap for 9-sector DD (0x4E)
#define MFM_SYNC_ZERO_LEN       12      // VFO Sync Field (0x00)

// Bitcell nominal durations at 80 ns PIO tick resolution (25 MHz / 2-cycle loop)
// HD (500 kbps): 1 bitcell = 1.0 us = 12.5 ticks -> pulses at 25 (2us), 37.5 (3us), 50 (4us)
// DD (250 kbps): 1 bitcell = 2.0 us = 25.0 ticks -> pulses at 50 (4us), 75 (6us), 100 (8us)
typedef enum {
    MFM_RATE_DD_250K = 0,               // 720 KB / 360 KB Double Density (2 us bitcell)
    MFM_RATE_HD_500K = 1                // 1.44 MB / 1.2 MB High Density (1 us bitcell)
} mfm_data_rate_t;

// Captured NEC uPD765 / Intel 8272 Sector Metadata (for diagnostics & inspection)
typedef struct {
    bool     id_valid;                  // True if IDAM + 4-byte CHRN + CRC-16 matched
    bool     data_valid;                // True if DAM/DDAM + payload + CRC-16 matched
    bool     deleted_data;              // True if DDAM (0xF8) instead of DAM (0xFB)
    uint8_t  cyl;                       // C: Cylinder number recorded in sector ID field
    uint8_t  head;                      // H: Head number recorded in sector ID field
    uint8_t  sector;                    // R: Sector record ID (1-based)
    uint8_t  size_code;                 // N: Size code (0=128, 1=256, 2=512, 3=1024)
    uint16_t id_crc_read;               // 16-bit CRC read from disk ID field
    uint16_t id_crc_calc;               // 16-bit CRC computed over [A1 A1 A1 FE C H R N]
    uint16_t data_crc_read;             // 16-bit CRC read from disk Data field
    uint16_t data_crc_calc;             // 16-bit CRC computed over [A1 A1 A1 FB/F8 + Data]
    uint32_t id_bit_offset;             // Bit offset from Index where IDAM was found
    uint32_t data_bit_offset;           // Bit offset from Index where DAM/DDAM was found
} mfm_sector_meta_t;

typedef struct {
    uint8_t           sectors_found;
    uint8_t           crc_errors;
    bool              iam_found;        // True if Index Address Mark (0xFC) detected
    mfm_sector_meta_t sectors[26];      // Metadata for every sector header seen on track
} mfm_track_report_t;

// CRC-16-CCITT (Poly 0x1021, Init 0xFFFF) used by NEC uPD765 / IBM System/34
uint16_t mfm_crc16_init(void);
uint16_t mfm_crc16_update(uint16_t crc, uint8_t byte);
uint16_t mfm_crc16_buf(uint16_t crc, const uint8_t *buf, size_t len);

// Decode raw 80 ns PIO flux intervals from one revolution into sector data + NEC765 metadata
bool mfm_decode_track(const uint32_t *flux_ticks,
                      size_t flux_count,
                      mfm_data_rate_t rate,
                      uint8_t expected_sectors,
                      uint8_t *track_data_out,
                      mfm_track_report_t *report_out);

// Encode a full track of 512-byte sectors into raw 80 ns PIO flux intervals for ~WDATA
size_t mfm_encode_track(uint8_t cyl,
                        uint8_t head,
                        uint8_t sectors_per_track,
                        mfm_data_rate_t rate,
                        const uint8_t *track_data_in,
                        uint32_t *flux_ticks_out,
                        size_t max_flux_ticks);

// Print human-readable NEC765 sector header/trailer metadata over serial console
void mfm_print_track_report(const mfm_track_report_t *report);

#endif // FLOPTINI_MFM_CODEC_H
