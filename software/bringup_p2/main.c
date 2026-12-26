#include <stdio.h>
#include <stdlib.h>
#include <ctype.h>
#include "pico/stdlib.h"
#include "hardware/clocks.h"
#include "p2_tests.h"

static int read_int_prompt(const char *prompt, int min_val, int max_val, int cur_val) {
    printf("%s [%d..%d] (current %d): ", prompt, min_val, max_val, cur_val);
    fflush(stdout);

    char buf[16];
    size_t idx = 0;
    while (idx < sizeof(buf) - 1) {
        int ch = getchar();
        if (ch == '\r' || ch == '\n') {
            putchar('\n');
            break;
        }
        if ((ch == '\b' || ch == 127) && idx > 0) {
            idx--;
            printf("\b \b");
            fflush(stdout);
        } else if (isdigit(ch)) {
            buf[idx++] = (char)ch;
            putchar(ch);
            fflush(stdout);
        }
    }
    if (idx == 0) return cur_val;
    buf[idx] = '\0';
    int val = atoi(buf);
    if (val < min_val) val = min_val;
    if (val > max_val) val = max_val;
    return val;
}

static void print_menu(const p2_ctx_t *ctx) {
    static const char *drv_names[] = { "0 (DS0)", "1 (DS1)", "2 (DS2)", "3 (DS3)" };
    const char *drv = (ctx->hw.active_drive >= 0 && ctx->hw.active_drive <= 3)
                      ? drv_names[ctx->hw.active_drive] : "NONE";

    printf("\n==================<< FLOPTINI BRINGUP - PHASE 2 (RDATA/WDATA) >>================\n");
    printf("DRIVE: %-7s CYL: %02u  HEAD: %u  SEC: %02u  ENC: %s (%s)  RPM: %.1f  WPT: %s\n",
           drv, ctx->target_cyl, ctx->target_head, ctx->target_sec,
           p2_enc_name(ctx->enc_mode), p2_enc_name(ctx->detected_enc),
           ctx->last_rpm, floptini_get_in(PIN_WPT) ? "ON " : "OFF");
    printf("--------------------------------------------------------------------------------\n");
    printf("[SETUP & TARGETS]\n");
    printf("  (U) Unit/Drive    (C) Cylinder [00-79]   (H) Head [0/1]\n");
    printf("  (S) Sector [01-18]       (E) Encoding [AUTO/SD/DD/HD]\n\n");
    printf("[READ-ONLY DIAGNOSTICS - RDATA (Safe on Reference Disks)]\n");
    printf("  (I) Identify Encoding & Flux Histogram (1 Rev Capture)\n");
    printf("  (T) Read Track (Decode IDAM/DAM & CRC Summary)\n");
    printf("  (R) Read Sector & Hex/ASCII Dump\n");
    printf("  (L) Loop Read Track (Continuous Scope/Probe Mode)\n\n");
    printf("[WRITE & SURFACE DIAGNOSTICS - WDATA/WGATE (Requires Scratch Disk)]\n");
    printf("  (P) Write/Verify Worst-Case Flux Pattern Track (0xDB/0x6D)\n");
    printf("  (W) Write/Verify LFSR Pseudo-Random Sector\n");
    printf("  (F) Format Track (Configurable Interleave)\n");
    printf("  (D) Format Full Disk\n");
    printf("  (B) Bad Sector Surface Scan (Full-Disk LFSR Write/Verify)\n");
    printf("  (X) Safe Idle Reset (Park Head Track 0 & Motor Off)\n");
    printf("  (?) Show Menu\n");
    printf("=== OPTION ===> ");
    fflush(stdout);
}

int main(void) {
    set_sys_clock_khz(150000, true); // Exact 150.0 MHz for 6.667 ns PIO flux timing

    p2_ctx_t ctx = {
        .target_cyl   = 0,
        .target_head  = 0,
        .target_sec   = 1,
        .enc_mode     = ENC_AUTO,
        .detected_enc = ENC_AUTO,
        .last_rpm     = 0.0
    };
    floptini_hw_init(&ctx.hw);
    stdio_init_all();

    while (!stdio_usb_connected()) {
        sleep_ms(100);
    }
    sleep_ms(200);

    // Default to Drive 0 selected for convenience
    floptini_select_drive(&ctx.hw, 0);
    print_menu(&ctx);

    while (true) {
        int ch = getchar_timeout_us(100000);
        if (ch == PICO_ERROR_TIMEOUT) continue;
        ch = toupper(ch);
        if (isprint(ch)) printf("%c\n", ch);

        switch (ch) {
            case 'U': {
                int d = read_int_prompt("Select Drive", 0, 3,
                                        ctx.hw.active_drive < 0 ? 0 : ctx.hw.active_drive);
                floptini_select_drive(&ctx.hw, d);
                break;
            }
            case 'C':
                ctx.target_cyl = (uint8_t)read_int_prompt("Target Cylinder", 0, 79, ctx.target_cyl);
                break;
            case 'H':
                ctx.target_head = (uint8_t)read_int_prompt("Target Head", 0, 1, ctx.target_head);
                break;
            case 'S':
                ctx.target_sec = (uint8_t)read_int_prompt("Target Sector", 1, 18, ctx.target_sec);
                break;
            case 'E':
                ctx.enc_mode = (floptini_enc_t)((ctx.enc_mode + 1) % 4);
                printf("Encoding Mode -> %s\n", p2_enc_name(ctx.enc_mode));
                break;
            case 'I':
                p2_test_identify_histogram(&ctx);
                break;
            case 'T':
                p2_test_read_track(&ctx);
                break;
            case 'R':
                p2_test_read_sector_dump(&ctx);
                break;
            case 'L':
                p2_test_loop_read_track(&ctx);
                break;
            case 'P':
                p2_test_pattern_track(&ctx);
                break;
            case 'W':
                p2_test_write_verify_lfsr_sector(&ctx);
                break;
            case 'F':
                p2_test_format_track(&ctx);
                break;
            case 'D':
                p2_test_format_disk(&ctx);
                break;
            case 'B':
                p2_test_bad_sector_scan(&ctx);
                break;
            case 'X':
                if (ctx.hw.active_drive >= 0 && ctx.hw.motor_on) {
                    floptini_seek_track_0(&ctx.hw, NULL);
                }
                floptini_hw_reset_idle(&ctx.hw);
                printf("Safe Idle Reset: Head parked & all outputs deasserted.\n");
                break;
            case '?':
            case '\r':
            case '\n':
                break;
            default:
                continue;
        }
        print_menu(&ctx);
    }
}
