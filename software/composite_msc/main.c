#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include "pico/stdlib.h"
#include "bsp/board_api.h"
#include "tusb.h"

#include "floppy_drive.h"
#include "pio_flux.h"
#include "mfm_codec.h"
#include "track_cache.h"

static bool is_hd_mode = true; // true = 1.44 MB HD (18 sec), false = 720 KB DD (9 sec)
static uint8_t diag_track_buf[MAX_SECTORS_PER_TRACK * SECTOR_SIZE_BYTES];

static uint8_t diag_cyl = 0; 
static bool diag_head = false;

static void cdc_write_raw_flux(void) {
    // Read 5-byte header: uint32_t count + uint8_t is_hd
    uint8_t hdr[5];
    size_t got = 0;
    uint32_t start_ms = to_ms_since_boot(get_absolute_time());
    while (got < sizeof(hdr)) {
        if (tud_cdc_available()) {
            got += tud_cdc_read(hdr + got, (uint32_t)(sizeof(hdr) - got));
        }
        tud_task();
        if (to_ms_since_boot(get_absolute_time()) - start_ms > 2000) {
            tud_cdc_write("WRER", 4);
            tud_cdc_write_flush();
            return;
        }
    }

    uint32_t count = 0;
    memcpy(&count, &hdr[0], 4);
    uint8_t is_hd = hdr[4];

    size_t max_ticks = 0;
    uint32_t *buf = pio_flux_get_shared_buf(&max_ticks);

    if (count == 0 || count > max_ticks) {
        // Drain incoming bytes if oversized so serial stream stays synchronized
        size_t to_drain = count * sizeof(uint32_t);
        uint8_t discard[64];
        while (to_drain > 0) {
            if (tud_cdc_available()) {
                size_t chunk = to_drain > sizeof(discard) ? sizeof(discard) : to_drain;
                to_drain -= tud_cdc_read(discard, (uint32_t)chunk);
            }
            tud_task();
        }
        tud_cdc_write("WRSZ", 4);
        tud_cdc_write_flush();
        return;
    }

    // Receive count * uint32_t 80 ns flux intervals over USB CDC
    uint8_t *byte_ptr = (uint8_t *)buf;
    size_t total_bytes = count * sizeof(uint32_t);
    size_t recvd = 0;
    start_ms = to_ms_since_boot(get_absolute_time());
    while (recvd < total_bytes) {
        if (tud_cdc_available()) {
            size_t chunk = total_bytes - recvd;
            recvd += tud_cdc_read(byte_ptr + recvd, (uint32_t)chunk);
            start_ms = to_ms_since_boot(get_absolute_time());
        }
        tud_task();
        if (to_ms_since_boot(get_absolute_time()) - start_ms > 3000) {
            tud_cdc_write("WRER", 4);
            tud_cdc_write_flush();
            return;
        }
    }

    if (floppy_drive_is_write_protected()) {
        tud_cdc_write("WRWP", 4);
        tud_cdc_write_flush();
        return;
    }

    floppy_drive_motor_on();
    gpio_put(FLOPTINI_PIN_DENSITY, is_hd ? 1 : 0);
    sleep_us(200);

    bool ok = pio_flux_write_revolution(buf, count, 600);
    tud_cdc_write(ok ? "WROK" : "WRER", 4);
    tud_cdc_write_flush();
}




// =========================================================================
// USB CDC Formatted Print Helper
// =========================================================================
static void cdc_printf(const char *fmt, ...) {
    if (!tud_cdc_connected()) return;
    char buf[256];
    va_list args;
    va_start(args, fmt);
    int len = vsnprintf(buf, sizeof(buf), fmt, args);
    va_end(args);
    if (len > 0) {
        tud_cdc_write(buf, (uint32_t)len);
        tud_cdc_write_flush();
    }
}

static void cdc_print_track_report(const mfm_track_report_t *report) {
    if (!report) return;
    cdc_printf("\r\n=== NEC765 / IBM System/34 Track Metadata Report ===\r\n");
    cdc_printf("IAM (0xFC) Found: %s | Sectors Seen: %u | CRC Errors: %u\r\n",
               report->iam_found ? "YES" : "NO",
               report->sectors_found,
               report->crc_errors);
    cdc_printf("Idx | C  | H | R  | N | Size | ID CRC (Read/Calc) | Data Mark | Data CRC (Read/Calc)\r\n");
    cdc_printf("----+----+---+----+---+------+--------------------+-----------+----------------------\r\n");

    for (uint8_t i = 0; i < report->sectors_found; i++) {
        const mfm_sector_meta_t *m = &report->sectors[i];
        uint16_t sz = (uint16_t)(128u << (m->size_code & 0x07u));
        cdc_printf("%3u | %2u | %1u | %2u | %1u | %4u | 0x%04X / 0x%04X %s | %-9s | 0x%04X / 0x%04X %s\r\n",
                   i,
                   m->cyl, m->head, m->sector, m->size_code, sz,
                   m->id_crc_read, m->id_crc_calc, m->id_valid ? "OK " : "ERR",
                   m->deleted_data ? "DDAM(F8)" : "DAM(FB) ",
                   m->data_crc_read, m->data_crc_calc, m->data_valid ? "OK " : "ERR");
    }
}

static void cdc_print_menu(void) {
    cdc_printf("\r\n=== Floptini Composite CDC + MSC Console ===\r\n");
    cdc_printf(" [i] Inspect Track 0 Head 0 NEC765 Sector Metadata\r\n");
    cdc_printf(" [g] Toggle Geometry (Current: %s)\r\n",
               is_hd_mode ? "1.44 MB HD (18 sec/trk)" : "720 KB DD (9 sec/trk)");
    cdc_printf(" [0] Recalibrate Drive (Seek Track 0)\r\n");
    cdc_printf(" [f] Flush All Dirty Cache Tracks to Disk\r\n");
    cdc_printf(" [s] Show Drive Status (~WPT, ~RDY-DC)\r\n");
    cdc_printf(" [?] Show Menu\r\n");
}

static void cdc_dump_raw_flux(bool hard_sector_timed) {
    size_t max_ticks = 0;
    uint32_t *buf = pio_flux_get_shared_buf(&max_ticks);

    floppy_drive_motor_on();
    sleep_us(100);

    size_t count = hard_sector_timed
        ? pio_flux_capture_timed_ms(buf, max_ticks, 210)
        : pio_flux_capture_revolution(buf, max_ticks, 600);

    // Binary frame: 4-byte magic "FLUX" + uint32_t transition count + count * uint32_t ticks
    uint8_t hdr[8];
    hdr[0] = 'F'; hdr[1] = 'L'; hdr[2] = 'U'; hdr[3] = 'X';
    uint32_t cnt32 = (uint32_t)count;
    memcpy(&hdr[4], &cnt32, 4);

    tud_cdc_write(hdr, 8);
    tud_cdc_write_flush();

    const uint8_t *byte_ptr = (const uint8_t *)buf;
    size_t total_bytes = count * sizeof(uint32_t);
    size_t sent = 0;
    while (sent < total_bytes) {
        uint32_t avail = tud_cdc_write_available();
        if (avail > 0) {
            size_t chunk = total_bytes - sent;
            if (chunk > avail) chunk = avail;
            sent += tud_cdc_write(byte_ptr + sent, (uint32_t)chunk);
        }
        tud_task();
    }
    tud_cdc_write_flush();
}


// =========================================================================
// TinyUSB MSC Callbacks
// =========================================================================
void tud_msc_inquiry_cb(uint8_t lun, uint8_t vendor_id[8],
                        uint8_t product_id[16], uint8_t product_rev[4]) {
    (void)lun;
    memcpy(vendor_id,  "FLOPTINI", 8);
    memcpy(product_id, "USB Floppy Drive", 16);
    memcpy(product_rev, "1.0 ", 4);
}

bool tud_msc_test_unit_ready_cb(uint8_t lun) {
    // Detect disk eject/swap via ~RDY-DC (Pin 34)
    if (floppy_drive_disk_changed()) {
        track_cache_invalidate_all();
        if (!floppy_drive_clear_disk_change()) {
            // No disk inserted in drive
            tud_msc_set_sense(lun, SCSI_SENSE_NOT_READY, 0x3A, 0x00);
            return false;
        }
        // New disk detected: notify host of Unit Attention (Medium May Have Changed)
        tud_msc_set_sense(lun, SCSI_SENSE_UNIT_ATTENTION, 0x28, 0x00);
        return false;
    }
    return true;
}

void tud_msc_capacity_cb(uint8_t lun, uint32_t *block_count, uint16_t *block_size) {
    (void)lun;
    *block_count = floppy_total_sectors();
    *block_size  = SECTOR_SIZE_BYTES;
}

bool tud_msc_start_stop_cb(uint8_t lun, uint8_t power_condition, bool start, bool load_eject) {
    (void)lun;
    (void)power_condition;
    if (load_eject && !start) {
        track_cache_flush_all();
        track_cache_invalidate_all();
        floppy_drive_motor_off();
    }
    return true;
}

int32_t tud_msc_read10_cb(uint8_t lun, uint32_t lba, uint32_t offset,
                          void *buffer, uint32_t bufsize) {
    (void)lun;
    return track_cache_read(lba, offset, buffer, bufsize);
}

int32_t tud_msc_write10_cb(uint8_t lun, uint32_t lba, uint32_t offset,
                           uint8_t *buffer, uint32_t bufsize) {
    (void)lun;
    if (floppy_drive_is_write_protected()) {
        tud_msc_set_sense(lun, SCSI_SENSE_DATA_PROTECT, 0x27, 0x00);
        return -1;
    }
    return track_cache_write(lba, offset, buffer, bufsize);
}

bool tud_msc_is_writable_cb(uint8_t lun) {
    (void)lun;
    return !floppy_drive_is_write_protected();
}

int32_t tud_msc_scsi_cb(uint8_t lun, uint8_t const scsi_cmd[16],
                        void *buffer, uint16_t bufsize) {
    (void)scsi_cmd;
    (void)buffer;
    (void)bufsize;
    tud_msc_set_sense(lun, SCSI_SENSE_ILLEGAL_REQUEST, 0x20, 0x00);
    return -1;
}

// =========================================================================
// TinyUSB CDC Serial Console Task
// =========================================================================
static void cdc_task(void) {
    if (!tud_cdc_available()) return;

    char buf[32];
    uint32_t count = tud_cdc_read(buf, sizeof(buf));
    for (uint32_t i = 0; i < count; i++) {
        switch (buf[i]) {
            case 'i': {
                mfm_data_rate_t rate = is_hd_mode ? MFM_RATE_HD_500K : MFM_RATE_DD_250K;
                uint8_t spt = is_hd_mode ? 18 : 9;
                mfm_track_report_t report;
                cdc_printf("\r\nCapturing Track 0, Head 0...\r\n");
                bool ok = floppy_drive_read_track(0, 0, rate, spt, diag_track_buf, &report);
                cdc_print_track_report(&report);
                cdc_printf("Track Decode Status: %s\r\n", ok ? "SUCCESS" : "PARTIAL / ERRORS");
                break;
            }
            case 'g':
                track_cache_flush_all();
                is_hd_mode = !is_hd_mode;
                track_cache_init(80, 2, is_hd_mode ? 18 : 9);
                cdc_printf("\r\nGeometry switched to: %s\r\n",
                           is_hd_mode ? "1.44 MB HD (80x2x18)" : "720 KB DD (80x2x9)");
                break;
            case '0':
                diag_cyl = 0;
                cdc_printf("\r\nRecalibrating to Track 0: %s\r\n",
                           floppy_drive_recalibrate() ? "OK" : "FAILED");
                break;
            case 'f':
                cdc_printf("\r\nFlushing track cache: %s\r\n",
                           track_cache_flush_all() ? "OK" : "ERROR");
                break;
            case 's':
                cdc_printf("\r\nDrive Status -> Write-Protected: %s | Disk-Changed: %s\r\n",
                           floppy_drive_is_write_protected() ? "YES" : "NO",
                           floppy_drive_disk_changed() ? "YES" : "NO");
                break;
            case '?':
            case '\r':
            case '\n':
                cdc_print_menu();
                break;
            case 'x':
                cdc_dump_raw_flux(false); // Soft-sector (~INDEX to ~INDEX) raw flux dump
                break;
            case 'X':
                cdc_dump_raw_flux(true);  // Hard-sector / timed (210 ms) raw flux dump
                break;
            case '+':
                floppy_drive_seek((uint8_t)(diag_cyl < 79 ? ++diag_cyl : 79));
                cdc_printf("\r\nCylinder -> %u\r\n", diag_cyl);
                break;
            case '-':
                floppy_drive_seek((uint8_t)(diag_cyl > 0 ? --diag_cyl : 0));
                cdc_printf("\r\nCylinder -> %u\r\n", diag_cyl);
                break;
            case 'h':
                diag_head = !diag_head;
                gpio_put(FDD_PIN_SIDE1, diag_head ? 1 : 0);
                cdc_printf("\r\nHead -> %u\r\n", diag_head ? 1 : 0);
                break;

            case 'w':
                cdc_write_raw_flux();
                break;

            default:
                break;
        }
    }
}

// =========================================================================
// Main Entry Point
// =========================================================================
int main(void) {
    board_init();

    // 1. Force all Shugart outputs safe (HIGH/inactive) before USB enumeration
    floppy_drive_init(0);

    // 2. Initialize PIO state machines & DMA channels for ~RDATA / ~WDATA
    pio_flux_init();

    // 3. Initialize 16-slot (144 KB) RAM track cache (default 1.44 MB HD)
    track_cache_init(80, 2, 18);

    // 4. Start TinyUSB Composite CDC + MSC device stack
    tusb_init();

    while (true) {
        tud_task();          // Service USB endpoints
        cdc_task();          // Service serial diagnostic commands
        track_cache_task();  // Flush dirty tracks after 500 ms idle
        floppy_drive_task(); // Spin down drive motor after 3 s idle
    }
}
