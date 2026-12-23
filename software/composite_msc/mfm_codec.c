#include "mfm_codec.h"
#include <stdio.h>
#include <string.h>

// =========================================================================
// 1. CRC-16-CCITT (Polynomial 0x1021, Initial Value 0xFFFF)
// =========================================================================
uint16_t mfm_crc16_init(void) {
    return 0xFFFF;
}

uint16_t mfm_crc16_update(uint16_t crc, uint8_t byte) {
    crc ^= ((uint16_t)byte << 8);
    for (int i = 0; i < 8; i++) {
        if (crc & 0x8000) {
            crc = (uint16_t)((crc << 1) ^ 0x1021);
        } else {
            crc <<= 1;
        }
    }
    return crc;
}

uint16_t mfm_crc16_buf(uint16_t crc, const uint8_t *buf, size_t len) {
    for (size_t i = 0; i < len; i++) {
        crc = mfm_crc16_update(crc, buf[i]);
    }
    return crc;
}

// =========================================================================
// 2. Bitstream Helper & Software PLL Flux Quantizer
// =========================================================================
#define MAX_TRACK_BITS 220000

typedef struct {
    uint8_t  bits[(MAX_TRACK_BITS + 7) / 8];
    uint32_t bit_count;
} mfm_bitstream_t;

static mfm_bitstream_t rx_bits;

static inline void bs_clear(mfm_bitstream_t *bs) {
    memset(bs->bits, 0, sizeof(bs->bits));
    bs->bit_count = 0;
}

static inline void bs_push_bit(mfm_bitstream_t *bs, uint8_t bit) {
    if (bs->bit_count >= MAX_TRACK_BITS) return;
    if (bit) {
        bs->bits[bs->bit_count >> 3] |= (uint8_t)(1u << (7u - (bs->bit_count & 7u)));
    }
    bs->bit_count++;
}

static inline uint8_t bs_get_bit(const mfm_bitstream_t *bs, uint32_t pos) {
    if (pos >= bs->bit_count) return 0;
    return (bs->bits[pos >> 3] >> (7u - (pos & 7u))) & 1u;
}

static uint8_t bs_read_mfm_byte(const mfm_bitstream_t *bs, uint32_t pos) {
    uint8_t val = 0;
    for (int i = 0; i < 8; i++) {
        val = (uint8_t)((val << 1) | bs_get_bit(bs, pos + (uint32_t)(i * 2 + 1)));
    }
    return val;
}

static uint16_t bs_read_raw16(const mfm_bitstream_t *bs, uint32_t pos) {
    uint16_t raw = 0;
    for (int i = 0; i < 16; i++) {
        raw = (uint16_t)((raw << 1) | bs_get_bit(bs, pos + (uint32_t)i));
    }
    return raw;
}

static void quantize_flux_to_bits(const uint32_t *flux_ticks, size_t flux_count,
                                  mfm_data_rate_t rate, mfm_bitstream_t *out_bs) {
    bs_clear(out_bs);

    int32_t nominal_cell_x16 = (rate == MFM_RATE_HD_500K) ? 200 : 400;
    int32_t cell_x16         = nominal_cell_x16;
    int32_t min_cell_x16     = (nominal_cell_x16 * 7) / 8;
    int32_t max_cell_x16     = (nominal_cell_x16 * 9) / 8;

    for (size_t i = 0; i < flux_count; i++) {
        int32_t interval_x16 = (int32_t)flux_ticks[i] * 16;
        if (interval_x16 <= 0) continue;

        int32_t cells = (interval_x16 + (cell_x16 / 2)) / cell_x16;
        if (cells < 1) cells = 1;
        if (cells > 16) cells = 16;

        if (cells >= 2 && cells <= 4) {
            int32_t measured_cell = interval_x16 / cells;
            cell_x16 += (measured_cell - cell_x16) / 8;
            if (cell_x16 < min_cell_x16) cell_x16 = min_cell_x16;
            if (cell_x16 > max_cell_x16) cell_x16 = max_cell_x16;
        }

        for (int32_t z = 0; z < cells - 1; z++) {
            bs_push_bit(out_bs, 0);
        }
        bs_push_bit(out_bs, 1);
    }
}

// =========================================================================
// 3. MFM Track Decoder & NEC765 Metadata Extractor
// =========================================================================
bool mfm_decode_track(const uint32_t *flux_ticks,
                      size_t flux_count,
                      mfm_data_rate_t rate,
                      uint8_t expected_sectors,
                      uint8_t *track_data_out,
                      mfm_track_report_t *report_out) {
    if (!flux_ticks || flux_count == 0 || !report_out) return false;

    memset(report_out, 0, sizeof(*report_out));
    quantize_flux_to_bits(flux_ticks, flux_count, rate, &rx_bits);

    int active_sector_idx = -1;
    uint32_t pos = 0;

    while (pos + 64 < rx_bits.bit_count) {
        uint16_t raw16 = bs_read_raw16(&rx_bits, pos);

        if (raw16 == MFM_SYNC_C2_RAW &&
            bs_read_raw16(&rx_bits, pos + 16) == MFM_SYNC_C2_RAW &&
            bs_read_raw16(&rx_bits, pos + 32) == MFM_SYNC_C2_RAW) {
            uint8_t mark = bs_read_mfm_byte(&rx_bits, pos + 48);
            if (mark == MFM_MARK_IAM) {
                report_out->iam_found = true;
                pos += 64;
                continue;
            }
        }

        if (raw16 == MFM_SYNC_A1_RAW &&
            bs_read_raw16(&rx_bits, pos + 16) == MFM_SYNC_A1_RAW &&
            bs_read_raw16(&rx_bits, pos + 32) == MFM_SYNC_A1_RAW) {

            uint32_t mark_pos = pos + 48;
            uint8_t mark = bs_read_mfm_byte(&rx_bits, mark_pos);

            if (mark == MFM_MARK_IDAM && (mark_pos + 7 * 16) <= rx_bits.bit_count) {
                uint8_t hdr[5];
                hdr[0] = mark;
                for (int i = 0; i < 4; i++) {
                    hdr[1 + i] = bs_read_mfm_byte(&rx_bits, mark_pos + (uint32_t)((i + 1) * 16));
                }
                uint8_t crc_hi = bs_read_mfm_byte(&rx_bits, mark_pos + 5 * 16);
                uint8_t crc_lo = bs_read_mfm_byte(&rx_bits, mark_pos + 6 * 16);
                uint16_t crc_read = (uint16_t)(((uint16_t)crc_hi << 8) | crc_lo);

                uint16_t crc = mfm_crc16_init();
                crc = mfm_crc16_update(crc, 0xA1);
                crc = mfm_crc16_update(crc, 0xA1);
                crc = mfm_crc16_update(crc, 0xA1);
                crc = mfm_crc16_buf(crc, hdr, 5);

                if (report_out->sectors_found < 26) {
                    active_sector_idx = report_out->sectors_found++;
                    mfm_sector_meta_t *m = &report_out->sectors[active_sector_idx];
                    m->id_valid      = (crc == crc_read);
                    m->cyl           = hdr[1];
                    m->head          = hdr[2];
                    m->sector        = hdr[3];
                    m->size_code     = hdr[4];
                    m->id_crc_read   = crc_read;
                    m->id_crc_calc   = crc;
                    m->id_bit_offset = mark_pos;
                    if (!m->id_valid) report_out->crc_errors++;
                }

                pos = mark_pos + 7 * 16;
                continue;
            }

            if ((mark == MFM_MARK_DAM || mark == MFM_MARK_DDAM) && active_sector_idx >= 0) {
                mfm_sector_meta_t *m = &report_out->sectors[active_sector_idx];
                uint32_t sec_bytes = 128u << (m->size_code & 0x07u);
                if (sec_bytes > 1024) sec_bytes = 512;

                if (mark_pos + (sec_bytes + 3) * 16 <= rx_bits.bit_count) {
                    uint16_t crc = mfm_crc16_init();
                    crc = mfm_crc16_update(crc, 0xA1);
                    crc = mfm_crc16_update(crc, 0xA1);
                    crc = mfm_crc16_update(crc, 0xA1);
                    crc = mfm_crc16_update(crc, mark);

                    uint8_t *dst = NULL;
                    if (track_data_out && sec_bytes == 512 &&
                        m->sector >= 1 && m->sector <= expected_sectors) {
                        dst = &track_data_out[(m->sector - 1) * 512];
                    }

                    for (uint32_t b = 0; b < sec_bytes; b++) {
                        uint8_t d = bs_read_mfm_byte(&rx_bits, mark_pos + (b + 1) * 16);
                        crc = mfm_crc16_update(crc, d);
                        if (dst) dst[b] = d;
                    }

                    uint8_t crc_hi = bs_read_mfm_byte(&rx_bits, mark_pos + (sec_bytes + 1) * 16);
                    uint8_t crc_lo = bs_read_mfm_byte(&rx_bits, mark_pos + (sec_bytes + 2) * 16);
                    uint16_t crc_read = (uint16_t)(((uint16_t)crc_hi << 8) | crc_lo);

                    m->data_valid      = (crc == crc_read);
                    m->deleted_data    = (mark == MFM_MARK_DDAM);
                    m->data_crc_read   = crc_read;
                    m->data_crc_calc   = crc;
                    m->data_bit_offset = mark_pos;
                    if (!m->data_valid) report_out->crc_errors++;

                    active_sector_idx = -1;
                    pos = mark_pos + (sec_bytes + 3) * 16;
                    continue;
                }
            }
        }

        pos++;
    }

    return (report_out->sectors_found >= expected_sectors) && (report_out->crc_errors == 0);
}


// =========================================================================
// 4. MFM Track Encoder (Generates Raw 80 ns Flux Intervals for PIO ~WDATA)
// =========================================================================
typedef struct {
    uint32_t *ticks;
    size_t    count;
    size_t    max_count;
    uint32_t  cell_ticks;
    uint32_t  accum_ticks;
    uint8_t   prev_data_bit;
} mfm_enc_state_t;

static void enc_emit_bitcell(mfm_enc_state_t *st, uint8_t bit) {
    if (bit) {
        if (st->count < st->max_count && st->accum_ticks > 0) {
            st->ticks[st->count++] = st->accum_ticks;
        }
        st->accum_ticks = st->cell_ticks;
    } else {
        st->accum_ticks += st->cell_ticks;
    }
}

static void enc_emit_byte(mfm_enc_state_t *st, uint8_t byte) {
    for (int i = 7; i >= 0; i--) {
        uint8_t d = (byte >> i) & 1u;
        uint8_t c = (st->prev_data_bit == 0 && d == 0) ? 1u : 0u;
        enc_emit_bitcell(st, c);
        enc_emit_bitcell(st, d);
        st->prev_data_bit = d;
    }
}

static void enc_emit_raw16(mfm_enc_state_t *st, uint16_t raw16) {
    for (int i = 15; i >= 0; i--) {
        uint8_t bit = (raw16 >> i) & 1u;
        enc_emit_bitcell(st, bit);
    }
    st->prev_data_bit = raw16 & 1u;
}

static void enc_emit_repeat(mfm_enc_state_t *st, uint8_t byte, size_t count) {
    for (size_t i = 0; i < count; i++) {
        enc_emit_byte(st, byte);
    }
}

size_t mfm_encode_track(uint8_t cyl,
                        uint8_t head,
                        uint8_t sectors_per_track,
                        mfm_data_rate_t rate,
                        const uint8_t *track_data_in,
                        uint32_t *flux_ticks_out,
                        size_t max_flux_ticks) {
    if (!track_data_in || !flux_ticks_out || max_flux_ticks == 0) return 0;

    mfm_enc_state_t st = {
        .ticks         = flux_ticks_out,
        .count         = 0,
        .max_count     = max_flux_ticks,
        .cell_ticks    = (rate == MFM_RATE_HD_500K) ? 13u : 25u,
        .accum_ticks   = 0,
        .prev_data_bit = 0
    };

    uint8_t gap3_len = (sectors_per_track >= 15) ? MFM_GAP3_HD_LEN : MFM_GAP3_DD_LEN;

    // 1. Post-Index Gap 4a + Sync + Index Address Mark (IAM) + Gap 1
    enc_emit_repeat(&st, 0x4E, MFM_GAP4A_LEN);
    enc_emit_repeat(&st, 0x00, MFM_SYNC_ZERO_LEN);
    enc_emit_raw16(&st, MFM_SYNC_C2_RAW);
    enc_emit_raw16(&st, MFM_SYNC_C2_RAW);
    enc_emit_raw16(&st, MFM_SYNC_C2_RAW);
    enc_emit_byte(&st, MFM_MARK_IAM);
    enc_emit_repeat(&st, 0x4E, MFM_GAP1_LEN);

    // 2. Encode each sector (1 .. sectors_per_track)
    for (uint8_t s = 1; s <= sectors_per_track; s++) {
        // ID Field
        enc_emit_repeat(&st, 0x00, MFM_SYNC_ZERO_LEN);
        enc_emit_raw16(&st, MFM_SYNC_A1_RAW);
        enc_emit_raw16(&st, MFM_SYNC_A1_RAW);
        enc_emit_raw16(&st, MFM_SYNC_A1_RAW);

        uint8_t id_hdr[5];
        id_hdr[0] = MFM_MARK_IDAM;
        id_hdr[1] = cyl;
        id_hdr[2] = head;
        id_hdr[3] = s;
        id_hdr[4] = 0x02;

        uint16_t id_crc = mfm_crc16_init();
        id_crc = mfm_crc16_update(id_crc, 0xA1);
        id_crc = mfm_crc16_update(id_crc, 0xA1);
        id_crc = mfm_crc16_update(id_crc, 0xA1);
        id_crc = mfm_crc16_buf(id_crc, id_hdr, 5);

        for (int i = 0; i < 5; i++) enc_emit_byte(&st, id_hdr[i]);
        enc_emit_byte(&st, (uint8_t)(id_crc >> 8));
        enc_emit_byte(&st, (uint8_t)(id_crc & 0xFF));

        // Gap 2 (Write Splice Zone)
        enc_emit_repeat(&st, 0x4E, MFM_GAP2_LEN);

        // Data Field
        enc_emit_repeat(&st, 0x00, MFM_SYNC_ZERO_LEN);
        enc_emit_raw16(&st, MFM_SYNC_A1_RAW);
        enc_emit_raw16(&st, MFM_SYNC_A1_RAW);
        enc_emit_raw16(&st, MFM_SYNC_A1_RAW);
        enc_emit_byte(&st, MFM_MARK_DAM);

        const uint8_t *sec_ptr = &track_data_in[(s - 1) * 512];
        uint16_t data_crc = mfm_crc16_init();
        data_crc = mfm_crc16_update(data_crc, 0xA1);
        data_crc = mfm_crc16_update(data_crc, 0xA1);
        data_crc = mfm_crc16_update(data_crc, 0xA1);
        data_crc = mfm_crc16_update(data_crc, MFM_MARK_DAM);
        data_crc = mfm_crc16_buf(data_crc, sec_ptr, 512);

        for (int i = 0; i < 512; i++) enc_emit_byte(&st, sec_ptr[i]);
        enc_emit_byte(&st, (uint8_t)(data_crc >> 8));
        enc_emit_byte(&st, (uint8_t)(data_crc & 0xFF));

        // Gap 3 (Inter-Sector Gap)
        enc_emit_repeat(&st, 0x4E, gap3_len);
    }

    // 3. Trailing Gap 4b padding up to Index
    enc_emit_repeat(&st, 0x4E, 256);

    return st.count;
}

// =========================================================================
// 5. Diagnostic Metadata Printer (NEC uPD765 Style Sector Inspection)
// =========================================================================
void mfm_print_track_report(const mfm_track_report_t *report) {
    if (!report) return;
    printf("\n=== NEC765 / IBM System/34 Track Metadata Report ===\n");
    printf("IAM (0xFC) Found: %s | Sectors Seen: %u | CRC Errors: %u\n",
           report->iam_found ? "YES" : "NO",
           report->sectors_found,
           report->crc_errors);
    printf("Idx | C  | H | R  | N | Size | ID CRC (Read/Calc) | Data Mark | Data CRC (Read/Calc)\n");
    printf("----+----+---+----+---+------+--------------------+-----------+----------------------\n");

    for (uint8_t i = 0; i < report->sectors_found; i++) {
        const mfm_sector_meta_t *m = &report->sectors[i];
        uint16_t sz = (uint16_t)(128u << (m->size_code & 0x07u));
        printf("%3u | %2u | %1u | %2u | %1u | %4u | 0x%04X / 0x%04X %s | %-9s | 0x%04X / 0x%04X %s\n",
               i,
               m->cyl, m->head, m->sector, m->size_code, sz,
               m->id_crc_read, m->id_crc_calc, m->id_valid ? "OK " : "ERR",
               m->deleted_data ? "DDAM(F8)" : "DAM(FB) ",
               m->data_crc_read, m->data_crc_calc, m->data_valid ? "OK " : "ERR");
    }
}
