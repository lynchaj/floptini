#include "p2_tests.h"
#include <stdio.h>
#include <ctype.h>

static uint32_t g_flux_buf[MAX_FLUX_SAMPLES];
static track_decode_t g_trk;

const char *p2_enc_name(floptini_enc_t enc) {
    switch (enc) {
        case ENC_SD_FM:  return "SD-FM";
        case ENC_DD_MFM: return "DD-MFM";
        case ENC_HD_MFM: return "HD-MFM";
        default:         return "AUTO";
    }
}

static floptini_enc_t resolve_enc(p2_ctx_t *ctx) {
    if (ctx->enc_mode != ENC_AUTO) return ctx->enc_mode;
    if (ctx->detected_enc != ENC_AUTO) return ctx->detected_enc;
    return ctx->hw.density_hd ? ENC_HD_MFM : ENC_DD_MFM;
}

static bool prepare_drive_and_seek(p2_ctx_t *ctx) {
    if (ctx->hw.active_drive < 0) {
        printf("ERROR: No drive selected (use [U] to select Drive 0..3).\n");
        return false;
    }
    if (!ctx->hw.motor_on) {
        floptini_set_motor(&ctx->hw, true);
        printf("Spinning up motor (500 ms)...\n");
        sleep_ms(500);
    }
    floptini_enc_t enc = resolve_enc(ctx);
    floptini_set_density(&ctx->hw, enc == ENC_HD_MFM);
    floptini_set_side(&ctx->hw, ctx->target_head != 0);

    if (!floptini_seek_to_track(&ctx->hw, ctx->target_cyl)) {
        printf("ERROR: Failed to seek Cylinder %u.\n", ctx->target_cyl);
        return false;
    }
    return true;
}

static bool confirm_destructive_write(const char *op_name) {
    if (floptini_get_in(PIN_WPT)) {
        printf("ABORTED: Disk is WRITE-PROTECTED (~WPT active)!\n");
        return false;
    }
    printf("WARNING: %s will OVERWRITE media! Insert SCRATCH disk.\n", op_name);
    printf("Press 'Y' to proceed, any other key to abort: ");
    fflush(stdout);
    int ch = getchar();
    printf("%c\n", isprint(ch) ? ch : ' ');
    return (ch == 'Y' || ch == 'y');
}

void p2_test_identify_histogram(p2_ctx_t *ctx) {
    if (!prepare_drive_and_seek(ctx)) return;

    uint32_t count = 0;
    double rev_ms = 0.0;
    printf("[Gate 1] Capturing 1 revolution on Cyl %02u Head %u...\n",
           ctx->target_cyl, ctx->target_head);

    if (!p2_capture_revolution(g_flux_buf, MAX_FLUX_SAMPLES, &count, &rev_ms)) {
        printf("FAIL: Capture timeout (check ~INDEX, ~RDATA, motor, or disk).\n");
        return;
    }

    p2_analyze_histogram(g_flux_buf, count, rev_ms, &g_trk);
    ctx->detected_enc = g_trk.detected_enc;
    ctx->last_rpm = g_trk.rpm;

    printf("Revolution: %.2f ms (%.1f RPM) | Transitions: %lu | Detected: %s\n",
           g_trk.rev_ms, g_trk.rpm, (unsigned long)count,
           p2_enc_name(g_trk.detected_enc));

    uint32_t max_bin = 1;
    for (int i = 2; i < 20; i++) {
        if (g_trk.hist_bins[i] > max_bin) max_bin = g_trk.hist_bins[i];
    }

    printf("\nFlux Interval Histogram (0.5 us/bin):\n");
    for (int i = 2; i < 20; i++) {
        float us = i * 0.5f;
        int bars = (int)((g_trk.hist_bins[i] * 40u) / max_bin);
        printf(" %4.1f-%4.1f us | %6lu | ",
               us, us + 0.5f, (unsigned long)g_trk.hist_bins[i]);
        for (int b = 0; b < bars; b++) putchar('#');
        putchar('\n');
    }

    bool rpm_ok = (g_trk.rpm >= 295.0 && g_trk.rpm <= 305.0) ||
                  (g_trk.rpm >= 354.0 && g_trk.rpm <= 366.0);
    printf("Gate 1 Result: %s\n",
           (rpm_ok && g_trk.detected_enc != ENC_AUTO) ? "PASS" : "CHECK WARNINGS ABOVE");
}


void p2_test_read_track(p2_ctx_t *ctx) {
    if (!prepare_drive_and_seek(ctx)) return;

    uint32_t count = 0;
    double rev_ms = 0.0;
    if (!p2_capture_revolution(g_flux_buf, MAX_FLUX_SAMPLES, &count, &rev_ms)) {
        printf("FAIL: Flux capture timeout.\n");
        return;
    }

    p2_analyze_histogram(g_flux_buf, count, rev_ms, &g_trk);
    ctx->last_rpm = g_trk.rpm;
    p2_decode_track(g_flux_buf, count, resolve_enc(ctx), &g_trk);

    printf("\n[Gate 2] Track Decode (Cyl %02u Head %u | %s | %.1f RPM): %d sectors found\n",
           ctx->target_cyl, ctx->target_head, p2_enc_name(resolve_enc(ctx)),
           g_trk.rpm, g_trk.sector_count);

    int ok_cnt = 0;
    for (int i = 0; i < g_trk.sector_count; i++) {
        const decoded_sector_t *s = &g_trk.sectors[i];
        bool ok = s->id_crc_ok && s->data_found && s->data_crc_ok;
        if (ok) ok_cnt++;
        printf("  Slot %02d: C=%02u H=%u S=%02u (%4u B) | ID_CRC:%s | DATA:%s\n",
               i + 1, s->cyl, s->head, s->sec_id, s->byte_len,
               s->id_crc_ok ? "OK " : "ERR",
               !s->data_found ? "MISSING" : (s->data_crc_ok ? "OK " : "CRC_ERR"));
    }
    printf("Gate 2 Summary: %d/%d sectors clean.\n", ok_cnt, g_trk.sector_count);
}

void p2_test_read_sector_dump(p2_ctx_t *ctx) {
    if (!prepare_drive_and_seek(ctx)) return;

    uint32_t count = 0;
    double rev_ms = 0.0;
    if (!p2_capture_revolution(g_flux_buf, MAX_FLUX_SAMPLES, &count, &rev_ms)) {
        printf("FAIL: Flux capture timeout.\n");
        return;
    }

    p2_analyze_histogram(g_flux_buf, count, rev_ms, &g_trk);
    p2_decode_track(g_flux_buf, count, resolve_enc(ctx), &g_trk);

    const decoded_sector_t *found = NULL;
    for (int i = 0; i < g_trk.sector_count; i++) {
        if (g_trk.sectors[i].sec_id == ctx->target_sec) {
            found = &g_trk.sectors[i];
            break;
        }
    }

    if (!found) {
        printf("Sector %02u not found on Cyl %02u Head %u.\n",
               ctx->target_sec, ctx->target_cyl, ctx->target_head);
        return;
    }

    printf("\nHex/ASCII Dump — C:%02u H:%u S:%02u (%u B, ID_CRC=%s, DATA_CRC=%s):\n",
           found->cyl, found->head, found->sec_id, found->byte_len,
           found->id_crc_ok ? "OK" : "ERR", found->data_crc_ok ? "OK" : "ERR");

    for (uint16_t off = 0; off < found->byte_len; off += 16) {
        printf("%04X: ", off);
        for (int b = 0; b < 16; b++) printf("%02X ", found->data[off + b]);
        printf(" |");
        for (int b = 0; b < 16; b++) {
            uint8_t c = found->data[off + b];
            putchar((c >= 32 && c < 127) ? c : '.');
        }
        printf("|\n");
    }
}

void p2_test_loop_read_track(p2_ctx_t *ctx) {
    if (!prepare_drive_and_seek(ctx)) return;
    printf("Looping INDEX-synced track reads on Cyl %02u Head %u (press any key to stop)...\n",
           ctx->target_cyl, ctx->target_head);

    uint32_t iter = 0;
    while (getchar_timeout_us(0) == PICO_ERROR_TIMEOUT) {
        uint32_t count = 0;
        double rev_ms = 0.0;
        if (p2_capture_revolution(g_flux_buf, MAX_FLUX_SAMPLES, &count, &rev_ms)) {
            iter++;
            if ((iter % 5u) == 0u) {
                printf("  Pass %lu: %.2f ms, %lu edges\n",
                       (unsigned long)iter, rev_ms, (unsigned long)count);
            }
        }
    }
    printf("Loop stopped after %lu captures.\n", (unsigned long)iter);
}

void p2_test_pattern_track(p2_ctx_t *ctx) {
    if (!prepare_drive_and_seek(ctx)) return;
    if (!confirm_destructive_write("Write Worst-Case Pattern Track")) return;

    floptini_enc_t enc = resolve_enc(ctx);
    uint32_t n = p2_build_pattern_track(g_flux_buf, MAX_FLUX_SAMPLES, ctx->target_cyl, enc);
    printf("[Gate 3] Writing %lu flux transitions (0xDB/0x6D) on Cyl %02u Head %u...\n",
           (unsigned long)n, ctx->target_cyl, ctx->target_head);

    if (!p2_write_flux_track(g_flux_buf, n)) {
        printf("FAIL: Flux write timed out or aborted.\n");
        return;
    }

    sleep_ms(20);
    p2_test_identify_histogram(ctx);
}



void p2_test_write_verify_lfsr_sector(p2_ctx_t *ctx) {
    if (!prepare_drive_and_seek(ctx)) return;
    if (!confirm_destructive_write("Format & LFSR Verify Track")) return;

    floptini_enc_t enc = resolve_enc(ctx);
    uint8_t num_sec = (enc == ENC_HD_MFM) ? 18 : 9;

    uint32_t n = p2_build_formatted_track(g_flux_buf, MAX_FLUX_SAMPLES,
                                          ctx->target_cyl, ctx->target_head,
                                          num_sec, 1, enc, true);
    if (!p2_write_flux_track(g_flux_buf, n)) {
        printf("FAIL: Track write failed.\n");
        return;
    }

    uint32_t rx_cnt = 0;
    double rev_ms = 0.0;
    if (!p2_capture_revolution(g_flux_buf, MAX_FLUX_SAMPLES, &rx_cnt, &rev_ms)) {
        printf("FAIL: Read-back capture failed.\n");
        return;
    }

    p2_analyze_histogram(g_flux_buf, rx_cnt, rev_ms, &g_trk);
    p2_decode_track(g_flux_buf, rx_cnt, enc, &g_trk);

    bool found = false;
    for (int i = 0; i < g_trk.sector_count; i++) {
        decoded_sector_t *s = &g_trk.sectors[i];
        if (s->sec_id == ctx->target_sec) {
            found = true;
            int bad_off = p2_verify_lfsr_sector(s->data, s->byte_len,
                                               ctx->target_cyl, ctx->target_head, s->sec_id);
            if (s->id_crc_ok && s->data_crc_ok && bad_off < 0) {
                printf("[Gate 4] PASS: C:%02u H:%u S:%02u LFSR 512-byte payload verified 100%%!\n",
                       ctx->target_cyl, ctx->target_head, s->sec_id);
            } else {
                printf("[Gate 4] FAIL: ID_CRC=%d DATA_CRC=%d LFSR_ERR_OFFSET=%d\n",
                       s->id_crc_ok, s->data_crc_ok, bad_off);
            }
            break;
        }
    }
    if (!found) {
        printf("[Gate 4] FAIL: Target Sector %02u missing on read-back.\n", ctx->target_sec);
    }
}

void p2_test_format_track(p2_ctx_t *ctx) {
    if (!prepare_drive_and_seek(ctx)) return;
    if (!confirm_destructive_write("Format Single Track")) return;

    printf("Select interleave (default 1): ");
    fflush(stdout);
    int ch = getchar();
    uint8_t ilv = (ch >= '1' && ch <= '4') ? (uint8_t)(ch - '0') : 1;
    printf("%u\n", ilv);

    floptini_enc_t enc = resolve_enc(ctx);
    uint8_t num_sec = (enc == ENC_HD_MFM) ? 18 : 9;
    uint32_t n = p2_build_formatted_track(g_flux_buf, MAX_FLUX_SAMPLES,
                                          ctx->target_cyl, ctx->target_head,
                                          num_sec, ilv, enc, false);
    if (p2_write_flux_track(g_flux_buf, n)) {
        printf("Formatted Cyl %02u Head %u (%u sectors, %u:1 interleave).\n",
               ctx->target_cyl, ctx->target_head, num_sec, ilv);
        p2_test_read_track(ctx);
    } else {
        printf("FAIL: Format track write error.\n");
    }
}

void p2_test_format_disk(p2_ctx_t *ctx) {
    if (!prepare_drive_and_seek(ctx)) return;
    if (!confirm_destructive_write("FORMAT ENTIRE DISK")) return;

    floptini_enc_t enc = resolve_enc(ctx);
    uint8_t max_cyl = (enc == ENC_HD_MFM) ? 80 : 40;
    uint8_t num_sec = (enc == ENC_HD_MFM) ? 18 : 9;

    printf("Formatting %u cylinders x 2 heads (%s, %u sec/trk)...\n",
           max_cyl, p2_enc_name(enc), num_sec);

    for (uint8_t c = 0; c < max_cyl; c++) {
        floptini_seek_to_track(&ctx->hw, c);
        for (uint8_t h = 0; h < 2; h++) {
            floptini_set_side(&ctx->hw, h != 0);
            uint32_t n = p2_build_formatted_track(g_flux_buf, MAX_FLUX_SAMPLES,
                                                  c, h, num_sec, 1, enc, false);
            if (!p2_write_flux_track(g_flux_buf, n)) {
                printf("\nABORTED at Cyl %02u Head %u.\n", c, h);
                return;
            }
        }
        printf("\r  Formatted Cyl %02u / %02u", c + 1, max_cyl);
        fflush(stdout);
    }
    printf("\nFull disk format complete.\n");
}

void p2_test_bad_sector_scan(p2_ctx_t *ctx) {
    if (!prepare_drive_and_seek(ctx)) return;
    if (!confirm_destructive_write("FULL-DISK LFSR BAD SECTOR SCAN")) return;

    floptini_enc_t enc = resolve_enc(ctx);
    uint8_t max_cyl = (enc == ENC_HD_MFM) ? 80 : 40;
    uint8_t num_sec = (enc == ENC_HD_MFM) ? 18 : 9;
    uint32_t bad_count = 0;

    printf("[Gate 5] Sweeping %u cyls x 2 heads x %u sectors with C/H/S LFSR...\n",
           max_cyl, num_sec);

    for (uint8_t c = 0; c < max_cyl; c++) {
        floptini_seek_to_track(&ctx->hw, c);
        for (uint8_t h = 0; h < 2; h++) {
            floptini_set_side(&ctx->hw, h != 0);
            uint32_t n = p2_build_formatted_track(g_flux_buf, MAX_FLUX_SAMPLES,
                                                  c, h, num_sec, 1, enc, true);
            if (!p2_write_flux_track(g_flux_buf, n)) {
                printf("\n  DEFECT C:%02u H:%u — WRITE_TIMEOUT\n", c, h);
                bad_count += num_sec;
                continue;
            }

            uint32_t rx_cnt = 0;
            double rev_ms = 0.0;
            if (!p2_capture_revolution(g_flux_buf, MAX_FLUX_SAMPLES, &rx_cnt, &rev_ms)) {
                printf("\n  DEFECT C:%02u H:%u — READ_TIMEOUT\n", c, h);
                bad_count += num_sec;
                continue;
            }

            p2_decode_track(g_flux_buf, rx_cnt, enc, &g_trk);
            for (uint8_t s_id = 1; s_id <= num_sec; s_id++) {
                const decoded_sector_t *sec = NULL;
                for (int k = 0; k < g_trk.sector_count; k++) {
                    if (g_trk.sectors[k].sec_id == s_id) {
                        sec = &g_trk.sectors[k];
                        break;
                    }
                }
                if (!sec) {
                    printf("\n  DEFECT C:%02u H:%u S:%02u — NO_IDAM\n", c, h, s_id);
                    bad_count++;
                } else if (!sec->id_crc_ok) {
                    printf("\n  DEFECT C:%02u H:%u S:%02u — ID_CRC_ERR\n", c, h, s_id);
                    bad_count++;
                } else if (!sec->data_found) {
                    printf("\n  DEFECT C:%02u H:%u S:%02u — NO_DAM\n", c, h, s_id);
                    bad_count++;
                } else if (!sec->data_crc_ok) {
                    printf("\n  DEFECT C:%02u H:%u S:%02u — DATA_CRC_ERR\n", c, h, s_id);
                    bad_count++;
                } else {
                    int off = p2_verify_lfsr_sector(sec->data, sec->byte_len, c, h, s_id);
                    if (off >= 0) {
                        printf("\n  DEFECT C:%02u H:%u S:%02u — DATA_MISMATCH @ Offset %d\n",
                               c, h, s_id, off);
                        bad_count++;
                    }
                }
            }
        }
        printf("\r  Scanning Cyl %02u / %02u (Defects: %lu)",
               c + 1, max_cyl, (unsigned long)bad_count);
        fflush(stdout);
    }
    printf("\n[Gate 5] Surface Scan Complete — Total Bad Sectors: %lu\n",
           (unsigned long)bad_count);
}
