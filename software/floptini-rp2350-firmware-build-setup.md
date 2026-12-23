# Floptini RP2350 Firmware Build & Bring-Up Setup (Debian Linux)

This guide documents the software stack, directory layout, build instructions, hardware pinout, and USB serial bring-up monitor firmware for developing **Floptini** on the **Raspberry Pi Pico 2 (RP2350)** under Debian 13 (`amd64`).

---

## 1. Required System Packages

Install the ARM bare-metal cross-compiler toolchain, CMake build tools, USB libraries (for `picotool`), Git, and serial console utilities:

```bash
sudo apt update
sudo apt install -y \
  cmake \
  ninja-build \
  build-essential \
  pkg-config \
  libusb-1.0-0-dev \
  gcc-arm-none-eabi \
  libnewlib-arm-none-eabi \
  libstdc++-arm-none-eabi-newlib \
  git \
  minicom \
  tio
```

---

## 2. Pico SDK & `picotool` Installation

### 2.1 Clone and Configure `pico-sdk`

Install the official Raspberry Pi Pico SDK into `~/pico/pico-sdk` with submodules initialized:

```bash
mkdir -p ~/pico
cd ~/pico
git clone https://github.com/raspberrypi/pico-sdk.git
cd pico-sdk
git submodule update --init
```

Add the `PICO_SDK_PATH` environment variable to your `~/.bashrc` so CMake automatically locates the SDK:

```bash
echo 'export PICO_SDK_PATH="$HOME/pico/pico-sdk"' >> ~/.bashrc
source ~/.bashrc
```

### 2.2 Build and Install `picotool`

Building `picotool` from source enables command-line flashing, binary inspection (`picotool info`), and rebooting without manually unplugging the USB cable:

```bash
cd ~/pico
git clone https://github.com/raspberrypi/picotool.git
cd picotool
mkdir build && cd build
cmake ..
make -j$(nproc)
sudo make install
```

### 2.3 Configure USB `udev` Permissions

Allow non-root user access to the RP2350 in both BOOTSEL mode (`2e8a:000f`) and USB CDC stdio mode (`2e8a:000a`):

```bash
sudo tee /etc/udev/rules.d/99-pico.rules > /dev/null << 'EOF'
SUBSYSTEM=="usb", ATTRS{idVendor}=="2e8a", ATTRS{idProduct}=="0003", MODE="0666"
SUBSYSTEM=="usb", ATTRS{idVendor}=="2e8a", ATTRS{idProduct}=="000a", MODE="0666"
SUBSYSTEM=="usb", ATTRS{idVendor}=="2e8a", ATTRS{idProduct}=="000f", MODE="0666"
EOF

sudo udevadm control --reload-rules
sudo udevadm trigger
```

*(Optional)* Ensure your user belongs to the `dialout` group for `/dev/ttyACM0` serial port access:

```bash
sudo usermod -aG dialout $USER
```
*(Log out and back in if you were not already in `dialout`.)*

---

## 3. Repository & Firmware Directory Layout

The Floptini repository resides at `~/Projects/floptini` with firmware isolated under `Software/`:

```text
~/Projects/floptini/
├── Hardware/                  # KiCad schematic, PCB, and manufacturing files
└── Software/
    ├── .gitignore             # Excludes build/ directories and compiled artifacts
    └── bringup/
        ├── CMakeLists.txt
        ├── pico_sdk_import.cmake
        ├── main.c
        └── build/             # Out-of-source CMake build directory (untracked)
```

### 3.1 `Software/.gitignore`

Ensure compiled binaries and CMake build directories are excluded from Git tracking:

```gitignore
build/
*.uf2
*.elf
*.bin
*.hex
*.dis
*.map
```

### 3.2 `Software/bringup/CMakeLists.txt`

Configure CMake for the RP2350 (`pico2` board target) with USB CDC serial enabled and UART stdio disabled:

```cmake
cmake_minimum_required(VERSION 3.13)

include(pico_sdk_import.cmake)

project(floptini_bringup C CXX ASM)
set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)

set(PICO_BOARD pico2)
set(PICO_PLATFORM rp2350)

pico_sdk_init()

add_executable(floptini_bringup
    main.c
)

target_link_libraries(floptini_bringup
    pico_stdlib
)

# Enable USB serial console, disable hardware UART stdio
pico_enable_stdio_usb(floptini_bringup 1)
pico_enable_stdio_uart(floptini_bringup 0)

pico_add_extra_outputs(floptini_bringup)
```

Copy `pico_sdk_import.cmake` from the installed SDK into `Software/bringup/`:

```bash
cp "$PICO_SDK_PATH/external/pico_sdk_import.cmake" ~/Projects/floptini/Software/bringup/
```

---

## 4. Hardware Pin Assignments & Logic Polarity Summary

Floptini connects the RP2350 (`GP2`–`GP20`) to the 34-pin Shugart floppy interface (`J4`) through inverting open-collector output drivers (`74LS06` / `74AHCT1G14`) and inverting Schmitt-trigger inputs (`74LS06` / `74LVC1G14`):

* **Cold-Start Safety:** All Shugart bus lines are active-low (`~*`). Because the output buffers invert logic, driving a GPIO **LOW (`0`)** at boot leaves the open-collector output **HIGH-Z (pulled HIGH to +5V)**, keeping all drives deselected and write gates inactive.

### 4.1 Outputs (RP2350 → Shugart Bus)

| RP2350 GPIO | Signal Name | J4 Pin | Function / Polarity (`GP=1` Asserts Bus Low) |
| :--- | :--- | :--- | :--- |
| `GP3` | `~WDATA` | Pin 22 | Write Data |
| `GP5` | `~WGATE` | Pin 24 | Write Gate |
| `GP6` | `~STEP` | Pin 20 | Step Pulse |
| `GP7` | `~DIR` | Pin 18 | Step Direction (`0` = Out toward Track 0, `1` = In) |
| `GP8` | `~MTRON` | Pin 16 | Spindle Motor Enable |
| `GP9` | `~DS0` | Pin 10 | Drive Select 0 |
| `GP10` | `~DS1` | Pin 12 | Drive Select 1 |
| `GP11` | `~DS2` | Pin 14 | Drive Select 2 |
| `GP12` | `~SIDE1` | Pin 32 | Head / Side Select (`0` = Side 0, `1` = Side 1) |
| `GP13` | `~HDL-DS` | Pin 2 | High-Density Select (`1` = HD 1.44 MB) |
| `GP17` | `LED` | — | FDC Activity LED `D4` (Active-HIGH via `U2F`) |
| `GP18` | `~INU-HDL` | Pin 4 | In-Use / Head Load |
| `GP19` | `~DS3-OUT` | Pin 6 | Drive Select 3 Output |

### 4.2 Inputs (Shugart Bus → RP2350)

| RP2350 GPIO | Signal Name | J4 Pin | Function / Polarity (`GP=1` When Bus Low) |
| :--- | :--- | :--- | :--- |
| `GP2` | `~RDATA` | Pin 30 | Raw Read Data Flux Pulses |
| `GP4` | `~INDEX` | Pin 8 | Index Hole Pulse |
| `GP14` | `~TRK00` | Pin 26 | Track 00 Sensor |
| `GP15` | `~WPT` | Pin 28 | Write Protect Sensor |
| `GP16` | `~RDY-DC` | Pin 34 | Ready / Disk Change Latch |
| `GP20` | `~DS3-IN` | Pin 6 | Drive Select 3 / Ready Input |

---

## 5. Bring-Up Monitor Firmware (`Software/bringup/main.c`)

Save the following complete monitor firmware as `~/Projects/floptini/Software/bringup/main.c`:

```c
#include <stdio.h>
#include "pico/stdlib.h"

// =========================================================================
// 1. PIN DEFINITIONS (Verified against floptini.kicad_sch)
// =========================================================================
// Outputs to Shugart Bus (All pass through inverting 74LS06 / 74AHCT1G14:
// GP = 0 -> Shugart bus pulled HIGH (= INACTIVE)
// GP = 1 -> Shugart bus driven LOW  (= ACTIVE)
#define PIN_WDATA     3   // ~WDATA   (J4 Pin 22)
#define PIN_WGATE     5   // ~WGATE   (J4 Pin 24)
#define PIN_STEP      6   // ~STEP    (J4 Pin 20)
#define PIN_DIR       7   // ~DIR     (J4 Pin 18: 0=Out toward Track 0, 1=In)
#define PIN_MOTEA     8   // ~MTRON   (J4 Pin 16)
#define PIN_DRVSEL0   9   // ~DS0     (J4 Pin 10)
#define PIN_DRVSEL1   10  // ~DS1     (J4 Pin 12)
#define PIN_DRVSEL2   11  // ~DS2     (J4 Pin 14)
#define PIN_SIDE1     12  // ~SIDE1   (J4 Pin 32: 0=Side 0, 1=Side 1)
#define PIN_DENSITY   13  // ~HDL-DS  (J4 Pin 2:  1=HD 1.44MB)
#define PIN_LED       17  // FDC Activity LED D4 (Active-HIGH via U2F)
#define PIN_INU_HDL   18  // ~INU-HDL (J4 Pin 4)
#define PIN_DS3_OUT   19  // ~DS3-RDY Out (J4 Pin 6)

// Inputs from Shugart Bus (All inverted by U3 74LS06 / U4 74LVC1G14:
// GP = 0 -> Shugart bus is HIGH (= INACTIVE)
// GP = 1 -> Shugart bus is LOW  (= ACTIVE)
#define PIN_RDATA     2   // ~RDATA   (J4 Pin 30)
#define PIN_INDEX     4   // ~INDEX   (J4 Pin 8)
#define PIN_TRK00     14  // ~TRK00   (J4 Pin 26)
#define PIN_WPT       15  // ~WPT     (J4 Pin 28)
#define PIN_DSKCHG    16  // ~RDY-DC  (J4 Pin 34)
#define PIN_DS3_IN    20  // ~DS3-RDY In (J4 Pin 6)

#define INVERTING_DRIVER 1
#define INVERTING_INPUT  1

static int current_track = -1; // -1 = unknown until Track 00 seek
static uint32_t step_rate_ms = 6; // Default 6 ms (cycles 3 -> 6 -> 12 ms)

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

static void select_drive(int drive_num) {
    // Deassert all drive select lines first
    set_shugart_out(PIN_DRVSEL0, false);
    set_shugart_out(PIN_DRVSEL1, false);
    set_shugart_out(PIN_DRVSEL2, false);
    set_shugart_out(PIN_DS3_OUT, false);

    switch (drive_num) {
        case 0: set_shugart_out(PIN_DRVSEL0, true); break;
        case 1: set_shugart_out(PIN_DRVSEL1, true); break;
        case 2: set_shugart_out(PIN_DRVSEL2, true); break;
        case 3: set_shugart_out(PIN_DS3_OUT, true); break;
        default: break; // -1 = None selected
    }
    set_shugart_out(PIN_LED, drive_num >= 0);
}

static void test_activity_led(int active_drive) {
    printf("Blinking Activity LED D4 (GP17) 5 times...\n");
    for (int i = 0; i < 5; i++) {
        set_shugart_out(PIN_LED, true);
        sleep_ms(150);
        set_shugart_out(PIN_LED, false);
        sleep_ms(150);
    }
    // Restore LED state to reflect current drive selection
    set_shugart_out(PIN_LED, active_drive >= 0);
    printf("Activity LED test complete.\n");
}

static void cycle_step_rate(void) {
    if (step_rate_ms == 3) {
        step_rate_ms = 6;
    } else if (step_rate_ms == 6) {
        step_rate_ms = 12;
    } else {
        step_rate_ms = 3;
    }
    printf("Step rate -> %lu ms per step (%s)\n",
           (unsigned long)step_rate_ms,
           step_rate_ms == 3 ? "Fast 3.5-inch" :
           (step_rate_ms == 6 ? "Standard 3.5/5.25-inch" : "Slow legacy 5.25-inch"));
}

static void step_head(bool step_in) {
    set_shugart_out(PIN_DIR, step_in);
    sleep_us(10); // Direction setup time before step pulse
    set_shugart_out(PIN_STEP, true);
    sleep_us(10); // Shugart minimum step pulse width (~1-3 us)
    set_shugart_out(PIN_STEP, false);
    sleep_ms(step_rate_ms);

    if (get_shugart_in(PIN_TRK00)) {
        current_track = 0;
    } else if (current_track >= 0) {
        current_track += step_in ? 1 : -1;
        if (current_track < 0) current_track = 0;
    }
}

static bool seek_track_0(void) {
    printf("Seeking Track 0 (step rate: %lu ms)...\n", (unsigned long)step_rate_ms);
    for (int i = 0; i < 85; i++) {
        if (get_shugart_in(PIN_TRK00)) {
            current_track = 0;
            printf("Reached Track 0 after %d steps.\n", i);
            return true;
        }
        step_head(false); // Step outward toward Track 0
    }
    printf("WARNING: ~TRK00 never asserted after 85 steps!\n");
    return false;
}

static void seek_to_track(int target_track) {
    if (current_track < 0) {
        if (!seek_track_0()) return;
    }
    printf("Seeking from Track %d to Track %d (step rate: %lu ms)...\n",
           current_track, target_track, (unsigned long)step_rate_ms);
    while (current_track < target_track) {
        step_head(true);
    }
    while (current_track > target_track && !get_shugart_in(PIN_TRK00)) {
        step_head(false);
    }
    printf("At Track %d (~TRK00=%d)\n", current_track, get_shugart_in(PIN_TRK00));
}

static void full_stroke_sweep(int max_track) {
    printf("Running full-stroke seek sweep (0 -> %d -> 0 at %lu ms/step)...\n",
           max_track, (unsigned long)step_rate_ms);
    if (!seek_track_0()) return;

    for (int i = 0; i < max_track; i++) {
        step_head(true);
    }
    printf("Reached inner target (Track %d, ~TRK00=%d). Returning to Track 0...\n",
           current_track, get_shugart_in(PIN_TRK00));

    int return_steps = 0;
    while (!get_shugart_in(PIN_TRK00) && return_steps < (max_track + 5)) {
        step_head(false);
        return_steps++;
    }
    if (get_shugart_in(PIN_TRK00)) {
        current_track = 0;
        printf("Sweep complete: ~TRK00 re-asserted in %d outward steps (expected %d).\n",
               return_steps, max_track);
    } else {
        printf("WARNING: Missed steps on return (~TRK00 not asserted after %d steps).\n",
               return_steps);
    }
}

static void clear_disk_change(void) {
    printf("Clearing ~RDY-DC latch (before: ~RDY-DC=%d)...\n", get_shugart_in(PIN_DSKCHG));
    if (get_shugart_in(PIN_TRK00)) {
        step_head(true);
        step_head(false);
    } else {
        step_head(false);
        step_head(true);
    }
    printf("After step toggle: ~RDY-DC=%d | ~TRK00=%d\n",
           get_shugart_in(PIN_DSKCHG), get_shugart_in(PIN_TRK00));
}

static void measure_rpm(void) {
    printf("Measuring spindle RPM (waiting for ~INDEX pulses)...\n");
    uint32_t start_wait = to_ms_since_boot(get_absolute_time());

    while (get_shugart_in(PIN_INDEX)) {
        if (to_ms_since_boot(get_absolute_time()) - start_wait > 1000) {
            printf("Timeout: ~INDEX stuck active.\n");
            return;
        }
    }
    while (!get_shugart_in(PIN_INDEX)) {
        if (to_ms_since_boot(get_absolute_time()) - start_wait > 1000) {
            printf("Timeout: No ~INDEX pulse detected (check Drive Select, ~MTRON, or disk).\n");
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

static void print_status(int active_drive, bool motor, bool side1, bool hd, bool inu_hdl) {
    printf("\n--- Floptini Bus Status (1=Active/Asserted, 0=Inactive) ---\n");
    printf("Inputs : ~TRK00=%d | ~INDEX=%d | ~WPT=%d | ~RDY-DC=%d | ~RDATA=%d | ~DS3-IN=%d\n",
           get_shugart_in(PIN_TRK00), get_shugart_in(PIN_INDEX),
           get_shugart_in(PIN_WPT),   get_shugart_in(PIN_DSKCHG),
           get_shugart_in(PIN_RDATA), get_shugart_in(PIN_DS3_IN));
    printf("Outputs: Drive=%s | ~MTRON=%d | ~SIDE1=%d | ~HDL-DS=%d | ~INU-HDL=%d\n",
           active_drive < 0 ? "NONE" : (active_drive == 0 ? "DS0" :
           (active_drive == 1 ? "DS1" : (active_drive == 2 ? "DS2" : "DS3"))),
           motor, side1, hd, inu_hdl);
    printf("State  : Track=%d | StepRate=%lu ms\n",
           current_track, (unsigned long)step_rate_ms);
}

static void print_menu(void) {
    printf("\n=== Floptini Hardware Bring-Up Monitor ===\n");
    printf(" [s] Read all input & output status bits\n");
    printf(" [l] Blink Activity LED D4 test (GP17)\n");
    printf(" [d] Cycle Drive Select (NONE -> DS0 -> DS1 -> DS2 -> DS3 + LED)\n");
    printf(" [m] Toggle Motor Enable (~MTRON)\n");
    printf(" [u] Toggle In-Use / Head Load (~INU-HDL, Pin 4)\n");
    printf(" [p] Cycle Step Rate (3 ms / 6 ms / 12 ms)\n");
    printf(" [0] Seek Track 0 (~TRK00)\n");
    printf(" [4] Seek Track 40 (mid-disk / 40-trk inner)\n");
    printf(" [7] Seek Track 79 (80-trk inner)\n");
    printf(" [w] Full-stroke seek sweep (0 -> 79 -> 0)\n");
    printf(" [+] Step IN 1 track\n");
    printf(" [-] Step OUT 1 track\n");
    printf(" [c] Clear Disk Change latch (~RDY-DC step sequence)\n");
    printf(" [h] Toggle Head / Side (~SIDE1)\n");
    printf(" [k] Toggle Density Select (~HDL-DS)\n");
    printf(" [r] Measure Spindle RPM via ~INDEX\n");
    printf(" [x] Safe Idle Reset (all outputs INACTIVE)\n");
    printf(" [?] Show menu\n");
}

int main(void) {
    init_floptini_gpio();
    stdio_init_all();

    while (!stdio_usb_connected()) {
        sleep_ms(100);
    }
    sleep_ms(200);

    int active_drive = -1; // -1 = None, 0..3 = DS0..DS3
    bool motor = false;
    bool side1 = false;
    bool hd = false;
    bool inu_hdl = false;

    printf("\nFloptini RP2350 Bring-Up Monitor Ready.\n");
    print_menu();

    while (true) {
        int ch = getchar_timeout_us(100000);
        if (ch == PICO_ERROR_TIMEOUT) continue;

        switch (ch) {
            case 's':
                print_status(active_drive, motor, side1, hd, inu_hdl);
                break;
            case 'l':
                test_activity_led(active_drive);
                break;
            case 'd':
                active_drive++;
                if (active_drive > 3) active_drive = -1;
                select_drive(active_drive);
                printf("Drive Select -> %s\n",
                       active_drive < 0 ? "NONE (All Bus High)" :
                       (active_drive == 0 ? "DS0 (Pin 10 Low)" :
                       (active_drive == 1 ? "DS1 (Pin 12 Low)" :
                       (active_drive == 2 ? "DS2 (Pin 14 Low)" : "DS3 (Pin 6 Low)"))));
                break;
            case 'm':
                motor = !motor;
                set_shugart_out(PIN_MOTEA, motor);
                printf("~MTRON -> %s\n", motor ? "ON (Bus Low)" : "OFF (Bus High)");
                break;
            case 'u':
                inu_hdl = !inu_hdl;
                set_shugart_out(PIN_INU_HDL, inu_hdl);
                printf("~INU-HDL (Pin 4) -> %s\n", inu_hdl ? "ACTIVE (Bus Low)" : "INACTIVE (Bus High)");
                break;
            case 'p':
                cycle_step_rate();
                break;
            case '0':
                seek_track_0();
                break;
            case '4':
                seek_to_track(40);
                break;
            case '7':
                seek_to_track(79);
                break;
            case 'w':
                full_stroke_sweep(79);
                break;
            case '+':
                step_head(true);
                printf("Stepped IN -> Track %d (~TRK00=%d)\n", current_track, get_shugart_in(PIN_TRK00));
                break;
            case '-':
                step_head(false);
                printf("Stepped OUT -> Track %d (~TRK00=%d)\n", current_track, get_shugart_in(PIN_TRK00));
                break;
            case 'c':
                clear_disk_change();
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
            case 'x':
                active_drive = -1;
                motor = false;
                side1 = false;
                hd = false;
                inu_hdl = false;
                current_track = -1;
                init_floptini_gpio();
                printf("Safe Idle Reset: All Shugart outputs deasserted (Bus High).\n");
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
```

---

## 6. Building and Flashing the Bring-Up Firmware

### 6.1 Configure and Compile

Run an out-of-source CMake build inside `Software/bringup/build`:

```bash
cd ~/Projects/floptini/Software/bringup
mkdir -p build && cd build
cmake -DPICO_BOARD=pico2 ..
make -j$(nproc)
```

Verify the generated UF2 image targets the RP2350 ARM-S architecture:

```bash
picotool info -a floptini_bringup.uf2
```

### 6.2 Flash to Raspberry Pi Pico 2

1. Hold the **BOOTSEL** button on the Pico 2 while plugging it into USB (or run `sudo picotool reboot -f -u` if firmware with USB stdio is already running).
2. Load and reboot into the new firmware:

```bash
picotool load -x floptini_bringup.uf2
```

*(Alternatively, copy `floptini_bringup.uf2` directly to the mounted `RP2350` mass-storage volume.)*

---

## 7. Serial Console Verification (`minicom`)

Once the firmware boots, the Pico 2 enumerates as `/dev/ttyACM0`. Connect using `minicom`:

```bash
minicom -D /dev/ttyACM0 -b 115200
```

* **Exit `minicom`:** Press `Ctrl+A`, then `X`, and confirm `Yes`.
* **Toggle local echo (if needed):** Press `Ctrl+A`, then `E`.

---

## 8. Quick Replication Checklist

1. Install `cmake`, `gcc-arm-none-eabi`, `libusb-1.0-0-dev`, `git`, and `minicom` via `apt`.
2. Clone `pico-sdk` (with `--init` submodules) and set `PICO_SDK_PATH`.
3. Build `picotool` from source and install `/etc/udev/rules.d/99-pico.rules`.
4. Clone `lynchaj/floptini` into `~/Projects/floptini`.
5. Place `CMakeLists.txt`, `pico_sdk_import.cmake`, and `main.c` in `Software/bringup/`.
6. Run `cmake -DPICO_BOARD=pico2 .. && make -j$(nproc)` in `Software/bringup/build`.
7. Flash `floptini_bringup.uf2` with `picotool load -x` and open `/dev/ttyACM0` in `minicom`.
