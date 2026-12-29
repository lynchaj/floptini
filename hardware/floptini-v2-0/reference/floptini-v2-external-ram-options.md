# Floptini v2 Planning Note: External RAM Expansion Options (`23AA04M` vs. RP2350 QSPI PSRAM)

**Purpose:** Evaluate external memory expansion options for a future **Floptini v2** revision to support full-disk RAM caching (`1.44 MB` / `720 KB`) and multi-revolution raw flux captures (`3–5+` consecutive revolutions) while keeping single-revolution PIO DMA capture in internal RP2350 SRAM (`520 KB`).

---

## 1. Performance Context: Floppy Bandwidth vs. Serial Memory

* **Floppy Disk Data Rate:** At `500 kbps` HD MFM, a floppy transfers **`62.5 KB/s`** of decoded data, or roughly **`~260 KB`** of raw `80 ns` PIO flux intervals per `200 ms` spindle revolution (`300 RPM`).
* **Architectural Split:**
  * **Internal RP2350 SRAM (`520 KB`):** Always keep the active single-revolution PIO capture/playback DMA buffer (`260 KB`) in internal SRAM for deterministic single-cycle access and zero bus contention.
  * **External Memory (v2):** Used as a secondary track/disk cache (`1.44 MB` whole-disk cache) or multi-revolution ring buffer copied out of internal SRAM between revolutions.

---

## 2. Option Comparison: QSPI PSRAM vs. Microchip `23AA04M`

| Feature | RP2350 QSPI PSRAM (`APS6404L-3SQR-SN`, 8 MB) | Microchip `23AA04M-I/P` (`512 KB` SPI/SQI SRAM) |
| :--- | :--- | :--- |
| **Capacity** | **8 MB (`64 Mbit`)** — holds 5+ full 1.44 MB disks or 30+ revolutions of raw flux | **512 KB (`4 Mbit`)** — holds ~55 tracks or 2 raw flux revolutions |
| **Extra GPIO Pins Needed** | **Only 1 GPIO** (`GP0`, `GP8`, `GP19`, or `GP47` as `QSPI_CS1n`); shares `CLK` & `SD0`–`SD3` with onboard Flash | **4 GPIOs** for standard SPI (`CS`, `SCK`, `SI`, `SO`) or **6 GPIOs** for Quad SQI |
| **CPU Access Model** | **Memory-mapped (`0x11000000`)** via RP2350 XIP cache — read/write directly via C pointers (`psram_buf[i]`) | **Command-based SPI driver** — requires sending read/write opcodes + 24-bit address over SPI/PIO |
| **Effective Bandwidth** | **~40–60 MB/s** (up to `133 MHz` QSPI with 16 KB XIP cache) | **~2.5 MB/s** (`20 MHz` SPI) or **~10 MB/s** (`20 MHz` Quad SQI) |
| **Package / Soldering** | **SMD only** (`8-SOIC` `1.27 mm` pitch) | **Through-hole `8-PDIP` available** (`23AA04M-I/P`) |
| **Pico 2 Module Compatibility** | Requires tapping the QSPI bus (included onboard on **Pimoroni Pico Plus 2**, or requires soldering to Pico 2 bottom Flash pads) | Connects directly to standard **Raspberry Pi Pico 2** 40-pin DIP edge headers |

---

## 3. Hardware Wiring Details

### Option A: Microchip `23AA04M-I/P` (`8-PDIP`, Through-Hole, Zero Pico 2 Mod)
Because a standard **Raspberry Pi Pico 2** module does not route its QSPI Flash data pins (`SD0`–`SD3`) out to the 40-pin DIP edge headers, the `23AA04M` is the simplest drop-in expansion for a socketed Pico 2:

* **Standard 4-Wire SPI Mode (4 spare GPIOs, `~2.5 MB/s` — ~40x faster than HD floppy):**
  * `23AA04M Pin 1 (CS#)` -> Spare Pico 2 GPIO (e.g., `GP21`)
  * `23AA04M Pin 2 (SO / SIO1)` -> Hardware `SPI` `RX` (or PIO SPI)
  * `23AA04M Pin 3 (SIO2)` -> Tie to `3.3V` (`VDD`) in 1-bit SPI mode
  * `23AA04M Pin 4 (VSS)` -> `GND`
  * `23AA04M Pin 5 (SI / SIO0)` -> Hardware `SPI` `TX`
  * `23AA04M Pin 6 (SCK)` -> Hardware `SPI` `SCK`
  * `23AA04M Pin 7 (HOLD# / SIO3)` -> Tie to `3.3V` (`VDD`) in 1-bit SPI mode
  * `23AA04M Pin 8 (VCC)` -> `3.3V` (`3V3_OUT` on Pico 2) with `0.1 uF` ceramic decoupling capacitor
* **Quad SQI Mode (6 spare GPIOs, `~10 MB/s`):**
  * Connects `CS#`, `SCK`, and `SIO0`–`SIO3` to 6 consecutive Pico 2 GPIOs driven by a dedicated RP2350 PIO state machine (transferring a `9 KB` track in `< 1 ms`).

### Option B: RP2350 QSPI PSRAM (`APS6404L-3SQR-SN`, `8 MB`, Memory-Mapped)
* **Drop-In Board Option (Pimoroni Pico Plus 2):**
  * Uses the exact same 40-pin DIP footprint as the Raspberry Pi Pico 2 and includes an onboard `8 MB` `APS6404L` wired to `GP47` (`QSPI_CS1n`).
  * Requires **zero PCB changes** on Floptini v1/v2 and is natively supported in `pico-sdk` (`0x11000000` cached XIP address space).
* **Custom Bare-Chip RP2350 v2 PCB Option:**
  * Share `QSPI_SCLK` and `QSPI_SD0`–`QSPI_SD3` with the `W25Q128` boot Flash, and route `GP0` (or `GP8` / `GP19` / `GP47`) through a `10 kOhm` pull-up resistor to `3.3V` to the PSRAM `CE#` pin.

---

## 4. Recommended Path for Floptini v2

1. **Preserve the 40-pin Pico 2 DIP socket** on Floptini v2 so both standard **Raspberry Pi Pico 2** boards and **Pimoroni Pico Plus 2** (`8 MB` PSRAM) boards work as drop-in modules.
2. **Add an optional `8-PDIP` footprint for `23AA04M-I/P`** wired to 4–6 spare GPIOs (with `3.3V` / `0.1 uF` decoupling). This keeps Floptini v2 **100% through-hole**, requires zero hardware modifications to a standard Pico 2, and provides `512 KB` of fast external SRAM (`2.5–10 MB/s`) for multi-revolution flux captures and expanded track caching.


# Floptini Memory Expansion Reference: Pimoroni Pico Plus 2 (`8 MB` PSRAM) & v2 External RAM Options

**Purpose:** Document drop-in PSRAM expansion on **Floptini v1.0** using the **Pimoroni Pico Plus 2**, runtime PSRAM auto-detection for a single universal `.uf2` firmware image, and hardware memory expansion options (`23AA04M` vs. QSPI PSRAM) for a future **Floptini v2** PCB.

---

## 1. Performance Context: Floppy Bandwidth vs. Serial Memory

* **Floppy Disk Data Rate:** At `500 kbps` HD MFM, a floppy transfers **`62.5 KB/s`** of decoded data, or roughly **`~260 KB`** of raw `80 ns` PIO flux intervals per `200 ms` spindle revolution (`300 RPM`).
* **Architectural Split:**
  * **Internal RP2350 SRAM (`520 KB`):** Always keep the active single-revolution PIO capture/playback DMA buffer (`260 KB`) in internal SRAM for deterministic single-cycle access and zero bus contention.
  * **External Memory (`PSRAM` / `SPI SRAM`):** Used as a whole-disk cache (`160` tracks = `1.44 MB`) or multi-revolution ring buffer (`3–5+` consecutive revolutions) copied out of internal SRAM between revolutions.

---

## 2. Drop-In Upgrade on Floptini v1.0: Pimoroni Pico Plus 2 (`8 MB` PSRAM)

The **Pimoroni Pico Plus 2** is a direct, drop-in physical and electrical replacement for the standard Raspberry Pi Pico 2 in Floptini v1.0's 40-pin DIP socket—requiring **zero PCB modifications**:

* **Identical 40-Pin DIP Pinout:** `GP0`–`GP28`, `3V3`, `VSYS`, and `GND` match the standard Raspberry Pi Pico 2 pin-for-pin, keeping all `GP2`–`GP20` Shugart bus signals untouched.
* **Internal PSRAM Chip Select (`GP47`):** Uses the `RP2350B` package and routes the onboard `8 MB` `APS6404L` QSPI PSRAM to internal **`GP47` (`QSPI_CS1n`)**, leaving all 40 edge-header pins free.
* **Memory-Mapped Access (`0x11000000`):** Mapped directly into the RP2350 XIP cached address space (`~40–60 MB/s`), allowing C code to access a `1.44 MB` whole-disk image buffer via normal pointers.
* **Physical Note:** Uses a **USB-C** connector instead of Micro-USB at the same front edge; ensure no tall through-hole parts sit immediately against the front edge of the Pico socket.

---

## 3. Universal `.uf2` Firmware: Runtime PSRAM Auto-Detection

You do not need separate firmware binaries for a standard Pico 2 and a Pimoroni Pico Plus 2. One `.uf2` image can probe PSRAM at boot and scale `track_cache` dynamically:

### 3.1 CMake Configuration (`CMakeLists.txt`)
Define `PICO_RP2350_PSRAM_CS_PIN=47` so `pico-sdk` includes the boot-time PSRAM size probe even when building for `PICO_BOARD=pico2`:

```cmake
target_compile_definitions(floptini_composite_msc PRIVATE
    PICO_RP2350_PSRAM_CS_PIN=47
)
```

*(Because `GP47` is internal to the `RP2350B` and unconnected on a standard `RP2350A` Pico 2, probing it at boot is safe: it reports `0` bytes on a standard Pico 2 and `8,388,608` bytes on a Pimoroni Pico Plus 2.)*

### 3.2 Dynamic Track Cache Pool Selection (`track_cache.c`)
Place the expanded `160`-slot (`1.44 MB`) cache pool in the `.psram` linker section (`__attribute__((section(".psram")))`) and switch `active_pool` inside `track_cache_init()`:

```c
#define SRAM_CACHE_SLOTS   8     // 72 KB in internal RP2350 SRAM
#define PSRAM_CACHE_SLOTS  160   // 1.44 MB (80 cyl * 2 heads) in external QSPI PSRAM

static track_slot_t sram_pool[SRAM_CACHE_SLOTS];
static track_slot_t __attribute__((section(".psram"))) psram_pool[PSRAM_CACHE_SLOTS];

static track_slot_t *active_pool = sram_pool;
static int active_slot_count     = SRAM_CACHE_SLOTS;

// Inside track_cache_init():
// Check detected PSRAM size (e.g., via pico-sdk PSRAM size symbol/API):
// If PSRAM >= 2 MB:
//     active_pool       = psram_pool;
//     active_slot_count = PSRAM_CACHE_SLOTS;
// Else:
//     active_pool       = sram_pool;
//     active_slot_count = SRAM_CACHE_SLOTS;
```

---

## 4. Floptini v2 PCB Options: QSPI PSRAM vs. Microchip `23AA04M`

| Feature | RP2350 QSPI PSRAM (`APS6404L-3SQR-SN`, 8 MB) | Microchip `23AA04M-I/P` (`512 KB` SPI/SQI SRAM) |
| :--- | :--- | :--- |
| **Capacity** | **8 MB (`64 Mbit`)** — holds 5+ full 1.44 MB disks or 30+ revolutions of raw flux | **512 KB (`4 Mbit`)** — holds ~55 tracks or 2 raw flux revolutions |
| **Extra GPIO Pins Needed** | **1 GPIO** (`QSPI_CS1n`) when sharing native QSPI pins; or **6 GPIOs** via PIO QSPI | **4 GPIOs** for standard SPI (`CS`, `SCK`, `SI`, `SO`) or **6 GPIOs** for Quad SQI |
| **CPU Access Model** | **Memory-mapped (`0x11000000`)** on native QSPI; or PIO DMA read/write if wired to edge GPIOs | **Command-based SPI/PIO driver** — sends read/write opcodes + 24-bit address |
| **Effective Bandwidth** | **~40–60 MB/s** (native QSPI) or **~30–50 MB/s** (PIO QSPI) | **~2.5 MB/s** (`20 MHz` SPI) or **~10 MB/s** (`20 MHz` Quad SQI) |
| **Package / Soldering** | **SMD only** (`8-SOIC` `1.27 mm` pitch) | **Through-hole `8-PDIP` available** (`23AA04M-I/P`) |
| **PCB Integration Caveat** | Standard Pico 2 DIP headers do **not** expose native `QSPI_SCLK`/`SD0`–`SD3`; native QSPI requires either a **Pimoroni Pico Plus 2** module or a bare-chip RP2350 v2 PCB | Connects directly to standard **Raspberry Pi Pico 2** 40-pin DIP edge headers |

### 4.1 Microchip `23AA04M-I/P` (`8-PDIP`, Through-Hole) Wiring
* **Standard 4-Wire SPI Mode (`4` spare GPIOs, `~2.5 MB/s` — ~40x faster than HD floppy):**
  * `Pin 1 (CS#)` -> Spare Pico 2 GPIO (e.g., `GP21`)
  * `Pin 2 (SO / SIO1)` -> Hardware `SPI` `RX` (or PIO SPI)
  * `Pin 3 (SIO2)` -> Tie to `3.3V` (`VDD`) in 1-bit SPI mode
  * `Pin 4 (VSS)` -> `GND`
  * `Pin 5 (SI / SIO0)` -> Hardware `SPI` `TX`
  * `Pin 6 (SCK)` -> Hardware `SPI` `SCK`
  * `Pin 7 (HOLD# / SIO3)` -> Tie to `3.3V` (`VDD`) in 1-bit SPI mode
  * `Pin 8 (VCC)` -> `3.3V` (`3V3_OUT` on Pico 2) + `0.1 uF` decoupling capacitor
* **Quad SQI Mode (`6` spare GPIOs, `~10 MB/s`):**
  * Drives `CS#`, `SCK`, and `SIO0`–`SIO3` using a dedicated RP2350 PIO state machine (transferring a `9 KB` track in `< 1 ms`).

### 4.2 Recommended Path for Floptini v2
1. **Keep the 40-pin Pico 2 DIP socket** so both standard **Raspberry Pi Pico 2** boards and **Pimoroni Pico Plus 2** (`8 MB` PSRAM) boards drop in without hardware modifications.
2. **Add an optional `8-PDIP` footprint for `23AA04M-I/P`** on `4`–`6` spare GPIOs if you want a **100% through-hole** `512 KB` external SRAM option that works with a standard off-the-shelf Pico 2.
