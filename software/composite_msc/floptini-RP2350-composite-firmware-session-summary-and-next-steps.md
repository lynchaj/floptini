# Floptini RP2350 Composite Firmware Session Summary & Next Steps

**Date:** December 23, 2026  
**Project Directory:** `~/projects/floptini/software/composite_msc`  
**Build Target:** `floptini_composite_msc.uf2` (Raspberry Pi Pico 2 / `rp2350-arm-s`)  
**Status:** Compiled and linked cleanly (`100%`); staged and waiting for Pico 2 hardware arrival before flashing and live testing.

---

## 1. What Was Built in This Session

We assembled and compiled the full **Floptini Composite USB (`CDC + MSC`)** firmware stack on Debian 13 (`amd64`). The firmware exposes both a USB Mass Storage block device (`/dev/sdX`) and a USB CDC serial diagnostic console (`/dev/ttyACM0`) over a single USB connection.

### Integrated Firmware Modules (`software/composite_msc/`)

* **`CMakeLists.txt` & `pico_sdk_import.cmake`:** Configures CMake for `PICO_BOARD=pico2` (`rp2350-arm-s`), compiles the PIO state machine header (`flux_io.pio`), and links `pico_stdlib`, `hardware_pio`, `hardware_dma`, `tinyusb_device`, and `tinyusb_board`.
* **`tusb_config.h` & `usb_descriptors.c`:** Implements a USB Interface Association Descriptor (**IAD**) composite device combining USB CDC ACM (Interfaces `0` & `1`) and USB Mass Storage Bulk-Only Transport (Interface `2`, `512`-byte blocks).
* **`floppy_drive.h` & `floppy_drive.c`:** Implements Shugart bus primitives (`GP2`–`GP20`) with cold-start safe output initialization, drive selection (`~DS0`–`~DS3`), spindle motor control (`~MTRON` with `3 s` idle spin-down), Track 0 recalibration (`~TRK00`), cylinder seeking, write-protect sensing (`~WPT`), and disk-change latch handling (`~RDY-DC`).
* **`pio_flux.h`, `pio_flux.c`, & `flux_io.pio`:** Uses RP2350 PIO state machines and DMA at `25 MHz` (`80 ns` loop resolution) to capture raw `~RDATA` flux transition intervals between consecutive `~INDEX` pulses and replay encoded flux intervals onto `~WDATA` while gating `~WGATE`.
* **`mfm_codec.h` & `mfm_codec.c`:** Quantizes `80 ns` flux intervals via a software PLL (`+/-12.5%` tolerance), detects IBM System/34 missing-clock sync marks (`0x4489` / `0x5224`), verifies CRC-16-CCITT (`0x1021`), extracts NEC uPD765 sector header/trailer metadata (`C`, `H`, `R`, `N`, `IDAM`, `DAM`/`DDAM`), and encodes 512-byte sectors back into raw flux intervals.
* **`track_cache.h` & `track_cache.c`:** Translates 0-based LBA to 1-based CHS (`80x2x18` for 1.44 MB HD or `80x2x9` for 720 KB DD) and manages an LRU RAM track cache with `500 ms` write-back coalescing.
* **`main.c`:** Ties TinyUSB MSC callbacks (`READ10`, `WRITE10`, `TEST_UNIT_READY`, `START_STOP`) to `track_cache` and `floppy_drive`, while serving an interactive diagnostic menu over USB CDC.

---

## 2. Build Troubleshooting & Fixes Resolved

1. **Missing `pico_sdk_import.cmake`:** Copied `$PICO_SDK_PATH/external/pico_sdk_import.cmake` into `~/projects/floptini/software/composite_msc/`.
2. **CMake Platform Name:** Updated `set(PICO_PLATFORM rp2350)` to `set(PICO_PLATFORM rp2350-arm-s)` in `CMakeLists.txt` so `pico-sdk` locates `rp2350-arm-s.cmake`.
3. **RP2350 SRAM Overflow (`110,096` bytes over `520 KB`):**
   * Reduced `TRACK_CACHE_SLOTS` in `track_cache.h` from `16` (`144 KB`) to **`8`** (`72 KB`).
   * Reduced `MAX_FLUX_TRANSITIONS` in `pio_flux.h` from `110,000` (`440 KB`) to **`65,000`** (`260 KB`), which still exceeds the maximum transitions in a `500 kbps` HD revolution at `300 RPM` while freeing **`252 KB`** of SRAM.
   * Re-ran `make -j$(nproc)` in `build/` and produced **`floptini_composite_msc.uf2`**.

---

## 3. What's Next (When the Pico 2 Hardware Arrives)

### Step 1: Inspect & Flash the Firmware
Hold **BOOTSEL** on the Raspberry Pi Pico 2 while plugging it into USB, then load the compiled binary:

```bash
cd ~/projects/floptini/software/composite_msc/build
picotool info -a floptini_composite_msc.uf2
picotool load -x floptini_composite_msc.uf2
```

### Step 2: Verify Composite USB Enumeration on Debian
After the Pico 2 reboots, confirm that both interfaces appear simultaneously:

```bash
dmesg | tail -n 20
lsblk
```

* **`/dev/ttyACM0`:** USB CDC diagnostic serial console.
* **`/dev/sdX`:** Removable `2880`-sector (`1.44 MB`) USB Mass Storage block device.

### Step 3: Exercise the Diagnostic Serial Console (`minicom`)
Connect to the serial port (`115200` baud) and press `?` to view the console menu:

```bash
minicom -D /dev/ttyACM0 -b 115200
```

Available test commands:
* `[s]` Check drive status (`~WPT` write-protect and `~RDY-DC` disk-change).
* `[0]` Recalibrate head to Track 0 (`~TRK00`).
* `[i]` Capture Track 0, Head 0 and print the **NEC765 / IBM System/34 Sector Metadata Report** (verifying `IDAM`, `CHRN`, `DAM`/`DDAM`, and CRC-16).
* `[g]` Toggle geometry between **1.44 MB HD** (`80x2x18`) and **720 KB DD** (`80x2x9`).
* `[f]` Flush dirty cached tracks to disk.

### Step 4: End-to-End Block Device Testing
Once Track 0 reads cleanly in `minicom`, test mounting or inspecting a formatted floppy disk as a standard Linux block device (e.g., `sudo mount -o ro /dev/sdX /mnt` or `mdir` via `mtools`).
