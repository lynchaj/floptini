#include <stdio.h>
#include "pico/stdlib.h"

// =========================================================================
// 1. PIN DEFINITIONS (Verified against floptini.kicad_sch)
// =========================================================================
// Outputs to Shugart Bus (All pass through inverting 74LS06 / 74AHCT1G14:
// GP = 0 -> Shugart bus pulled HIGH (= INACTIVE)
// GP = 1 -> Shugart bus driven LOW  (= ACTIVE)
#define PIN_WDATA     3   // ~WDATA  (J4 Pin 22)
#define PIN_WGATE     5   // ~WGATE  (J4 Pin 24)
#define PIN_STEP      6   // ~STEP   (J4 Pin 20)
#define PIN_DIR       7   // ~DIR    (J4 Pin 18: 0=Out toward Track 0, 1=In)
#define PIN_MOTEA     8   // ~MTRON  (J4 Pin 16)
#define PIN_DRVSEL0   9   // ~DS0    (J4 Pin 10)
#define PIN_DRVSEL1   10  // ~DS1    (J4 Pin 12)
#define PIN_DRVSEL2   11  // ~DS2    (J4 Pin 14)
#define PIN_SIDE1     12  // ~SIDE1  (J4 Pin 32: 0=Side 0, 1=Side 1)
#define PIN_DENSITY   13  // ~HDL-DS (J4 Pin 2:  1=HD 1.44MB)
#define PIN_LED       17  // FDC Activity LED D4 (Active-HIGH via U2F)
#define PIN_INU_HDL   18  // ~INU-HDL (J4 Pin 4)
#define PIN_DS3_OUT   19  // ~DS3-RDY Out (J4 Pin 6)

// Inputs from Shugart Bus (All inverted by U3 74LS06 / U4 74LVC1G14:
// GP = 0 -> Shugart bus is HIGH (= INACTIVE)
// GP = 1 -> Shugart bus is LOW  (= ACTIVE)
#define PIN_RDATA     2   // ~RDATA  (J4 Pin 30)
#define PIN_INDEX     4   // ~INDEX  (J4 Pin 8)
#define PIN_TRK00     14  // ~TRK00  (J4 Pin 26)
#define PIN_WPT       15  // ~WPT    (J4 Pin 28)
#define PIN_DSKCHG    16  // ~RDY-DC (J4 Pin 34)
#define PIN_DS3_IN    20  // ~DS3-RDY In (J4 Pin 6)

#define INVERTING_DRIVER 1
#define INVERTING_INPUT  1

static inline void set_shugart_out(uint pin, bool active) {
    gpio_put(pin, INVERTING_DRIVER ? active : !active);
}

static inline bool get_shugart_in(uint pin) {
    bool raw = gpio_get(pin);
    return INVERTING_INPUT ? raw : !raw;
}

static void init_floptini_gpio(void) {
    const uint out_pins[] = {
        PIN_WDATA, PIN_WGATE, PIN_STEP, PIN_DIR,
        PIN_MOTEA, PIN_DRVSEL0, PIN_DRVSEL1, PIN_DRVSEL2,
        PIN_SIDE1, PIN_DENSITY, PIN_LED, PIN_INU_HDL, PIN_DS3_OUT
    };

    // Pre-load INACTIVE state (0) BEFORE enabling outputs to prevent boot glitches
    for (size_t i = 0; i < sizeof(out_pins)/sizeof(out_pins[0]); i++) {
        gpio_init(out_pins[i]);
        set_shugart_out(out_pins[i], false);
        gpio_set_dir(out_pins[i], GPIO_OUT);
    }

    const uint in_pins[] = {
        PIN_RDATA, PIN_INDEX, PIN_TRK00, PIN_WPT, PIN_DSKCHG, PIN_DS3_IN
    };

    // External 10K pull-ups to VDD (RN5) are on board; disable internal pulls
    for (size_t i = 0; i < sizeof(in_pins)/sizeof(in_pins[0]); i++) {
        gpio_init(in_pins[i]);
        gpio_set_dir(in_pins[i], GPIO_IN);
        gpio_disable_pulls(in_pins[i]);
    }
}

static void step_head(bool step_in) {
    set_shugart_out(PIN_DIR, step_in);
    sleep_us(10); // Direction setup time before step pulse
    set_shugart_out(PIN_STEP, true);
    sleep_us(10); // Shugart minimum step pulse width (~1-3 us)
    set_shugart_out(PIN_STEP, false);
    sleep_ms(6);  // Safe 6 ms step rate for 5.25" & 3.5" drives
}

static void seek_track_0(void) {
    printf("Seeking Track 0...\n");
    for (int i = 0; i < 85; i++) {
        if (get_shugart_in(PIN_TRK00)) { // Active-HIGH at Pico when at Track 0
            printf("Reached Track 0 after %d steps.\n", i);
            return;
        }
        step_head(false); // Step outward toward Track 0
    }
    printf("WARNING: ~TRK00 never asserted after 85 steps!\n");
}

static void measure_rpm(void) {
    printf("Measuring spindle RPM (waiting for ~INDEX pulses)...\n");
    uint32_t start_wait = to_ms_since_boot(get_absolute_time());

    // Wait for ~INDEX to be inactive (0 at Pico), then assert active (1 at Pico)
    while (get_shugart_in(PIN_INDEX)) {
        if (to_ms_since_boot(get_absolute_time()) - start_wait > 1000) {
            printf("Timeout: ~INDEX stuck active.\n");
            return;
        }
    }
    while (!get_shugart_in(PIN_INDEX)) {
        if (to_ms_since_boot(get_absolute_time()) - start_wait > 1000) {
            printf("Timeout: No ~INDEX pulse detected (check ~DS0, ~MTRON, or disk).\n");
            return;
        }
    }

    uint64_t t1 = time_us_64();
    sleep_ms(10); // Skip past ~2-4 ms index pulse width

    while (!get_shugart_in(PIN_INDEX)) {
        if (time_us_64() - t1 > 1000000) {
            printf("Timeout waiting for second ~INDEX pulse.\n");
            return;
        }
    }
    uint64_t t2 = time_us_64();
    double period_ms = (t2 - t1) / 1000.0;
    double rpm = 60000.0 / period_ms;
    printf("Index period: %.2f ms -> %.1f RPM\n", period_ms, rpm);
}

static void print_status(void) {
    printf("\n--- Floptini Status (1=Active/Asserted, 0=Inactive) ---\n");
    printf("~TRK00: %d | ~INDEX: %d | ~WPT: %d | ~RDY-DC: %d | ~RDATA: %d | ~DS3-IN: %d\n",
           get_shugart_in(PIN_TRK00), get_shugart_in(PIN_INDEX),
           get_shugart_in(PIN_WPT),   get_shugart_in(PIN_DSKCHG),
           get_shugart_in(PIN_RDATA), get_shugart_in(PIN_DS3_IN));
}

static void print_menu(void) {
    printf("\n=== Floptini Hardware Bring-Up Menu ===\n");
    printf(" [s] Read input pin status\n");
    printf(" [d] Toggle Drive Select 0 (~DS0 + Activity LED)\n");
    printf(" [m] Toggle Motor Enable (~MTRON)\n");
    printf(" [0] Seek Track 0 (~TRK00)\n");
    printf(" [+] Step IN 1 track\n");
    printf(" [-] Step OUT 1 track\n");
    printf(" [h] Toggle Head / Side (~SIDE1)\n");
    printf(" [k] Toggle Density Select (~HDL-DS)\n");
    printf(" [r] Measure Spindle RPM via ~INDEX\n");
    printf(" [?] Show menu\n");
}

int main(void) {
    // 1. Immediately force all Shugart outputs safe before USB enumeration
    init_floptini_gpio();

    // 2. Initialize USB CDC serial
    stdio_init_all();

    while (!stdio_usb_connected()) {
        sleep_ms(100);
    }
    sleep_ms(200);

    bool dsel = false;
    bool motor = false;
    bool side1 = false;
    bool hd = false;

    printf("\nFloptini RP2350 Bring-Up Firmware Ready.\n");
    print_menu();

    while (true) {
        int ch = getchar_timeout_us(100000);
        if (ch == PICO_ERROR_TIMEOUT) continue;

        switch (ch) {
            case 's':
                print_status();
                break;
            case 'd':
                dsel = !dsel;
                set_shugart_out(PIN_DRVSEL0, dsel);
                set_shugart_out(PIN_LED, dsel); // Mirror ~DS0 on D4 Activity LED
                printf("~DS0 -> %s\n", dsel ? "ACTIVE (Bus Low)" : "INACTIVE (Bus High)");
                break;
            case 'm':
                motor = !motor;
                set_shugart_out(PIN_MOTEA, motor);
                printf("~MTRON -> %s\n", motor ? "ON (Bus Low)" : "OFF (Bus High)");
                break;
            case '0':
                seek_track_0();
                break;
            case '+':
                step_head(true);
                printf("Stepped IN 1 track (~TRK00=%d)\n", get_shugart_in(PIN_TRK00));
                break;
            case '-':
                step_head(false);
                printf("Stepped OUT 1 track (~TRK00=%d)\n", get_shugart_in(PIN_TRK00));
                break;
            case 'h':
                side1 = !side1;
                set_shugart_out(PIN_SIDE1, side1);
                printf("~SIDE1 -> %s\n", side1 ? "Side 1 (Bus Low)" : "Side 0 (Bus High)");
                break;
            case 'k':
                hd = !hd;
                set_shugart_out(PIN_DENSITY, hd);
                printf("~HDL-DS -> %s\n", hd ? "HD 1.44MB (Bus Low)" : "DD 720KB (Bus High)");
                break;
            case 'r':
                measure_rpm();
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
