# floptini software folder

This folder contains the Floptini software stack, including Raspberry Pi Pico 2 (`RP2350`) firmware, hardware bring-up utilities, and host PC tools.

The goal of the Floptini project is to use entirely free and open-source software to produce free and open-source Floptini software and firmware.

## Primary Development Tools
* **Raspberry Pi Pico C/C++ SDK (v2.0+)** with TinyUSB and PIO assembly, built either via the VS Code Raspberry Pi Pico extension or directly from the Debian 13 command line (`cmake` + `make`).

---

## Directory Structure & Progressive Bring-Up Strategy

```text
software/
├── common/             # Shared low-level Shugart GPIO, stepping, seeking & RPM driver (floptini_hw)
├── bringup_p1/         # Phase 1 Bring-Up: Mechanical & control-line verification (safe, read-only)
├── bringup_p2/         # Phase 2 Bring-Up: RDATA/WDATA flux diagnostics, MFM/FM decode, format & surface scan
└── composite_msc/      # Production Firmware: USB CDC + Mass Storage floppy bridge (planned/in progress)
```

### 1. Immediate Goal — Staged Hardware Verification (`bringup_p1` & `bringup_p2`)
To protect vintage floppy media during initial board assembly and testing, hardware verification is split into two progressive firmware targets that share `software/common/floptini_hw`:

1. **Phase 1 — Mechanical & Bus Control (`bringup_p1` -> `floptini_bringup_p1.uf2`):**
   * Verifies Drive Select (`~DS0`–`~DS3`), activity LED, Motor Enable (`~MTRON`), Head Load/In-Use (`~INU-HDL`), head stepping (`~STEP`/`~DIR`), side selection (`~SIDE1`), density select (`~HDL-DS`), and sensor inputs (`~TRK00`, `~INDEX`, `~WPT`, `~RDY-DC`).
   * Locks `~WGATE` inactive so hobbyists can safely validate mechanics and spindle RPM before any write operations are enabled.
2. **Phase 2 — Flux Read/Write & Surface Verification (`bringup_p2` -> `floptini_bringup_p2.uf2`):**
   * **Read-Only (`RDATA`) Gates:** Captures `INDEX`-synced revolutions via PIO to plot flux interval histograms, auto-detect SD-FM / DD-MFM / HD-MFM encoding and RPM, soft-decode sector headers/data (`IDAM`/`DAM` CRC-16), dump sector payloads, and loop track reads for oscilloscope probing.
   * **Write & Surface (`WDATA`/`WGATE`) Gates:** Tests worst-case magnetic peak-shift patterns (`0xDB`/`0x6D`) with inner-cylinder write precompensation, writes/verifies deterministic 16-bit LFSR sector payloads, formats tracks/disks with configurable interleave, and runs full-surface bad-sector scans reporting exact `C/H/S` defect coordinates.

---

## Recommended `bringup_p1` Hardware Verification Sequence

Connect over USB serial (`115200` baud, e.g. `minicom -D /dev/ttyACM0`) with a known-good scratch disk inserted (test both write-protect tab open and closed), and run through this progression from idle bus to full-stroke mechanical checks:

1. **`s` — Check Idle Bus Baseline:** Confirm all outputs are inactive (`Drive=NONE`, `~MTRON=0`, `Track=-1`) and no inputs are stuck asserted (`~TRK00`, `~INDEX`, `~WPT`, `~RDY-DC`, `~RDATA` all `0` when no drive is selected).
2. **`d` — Select Drive (`DS0`):** Press `d` once to assert `~DS0` (Pin 10). Verify the Floptini activity LED (`D4`) and the floppy drive's front bezel LED illuminate.
3. **`s` — Read Selected Drive Sensors:** Verify `~WPT` reflects the disk's write-protect tab state and `~TRK00` shows `1` if the head is already parked at Track 0.
4. **`m` — Start Spindle Motor (`~MTRON`):** Press `m` to spin up the drive motor and listen for smooth spindle rotation.
5. **`u` — Assert In-Use / Head Load (`~INU-HDL`):** Press `u` if testing a 5.25" or 8" drive with a head-load solenoid or bezel lock (optional on most 3.5" drives).
6. **`r` — Measure Spindle RPM (`~INDEX`):** Confirm `~INDEX` pulses are detected cleanly and spindle speed settles near **300.0 RPM** (`~200.0 ms` period) or **360.0 RPM** (`~166.7 ms` period for 1.2 MB 5.25" drives).
7. **`0` — Home Head to Track 0 (`~TRK00`):** Verify the head steps outward and stops cleanly as soon as `~TRK00` asserts (`Track=0`).
8. **`+` then `-` — Single-Track Step & Direction Check:** Press `+` to step inward to Track 1 (`~TRK00` drops to `0`), then `-` to step back outward to Track 0 (`~TRK00` returns to `1`).
9. **`c` — Clear Disk Change Latch (`~RDY-DC`):** Confirm the step toggle clears `~RDY-DC` to `0` (on 3.5" HD drives, ejecting and reinserting the disk will re-assert `~RDY-DC=1` until cleared).
10. **`4` — Mid-Disk Seek (Track 40):** Verify smooth multi-step inward travel to Track 40 (safe inner limit for both 40-track and 80-track drives).
11. **`7` then `0` — Inner Track Seek (Track 79 -> Track 0):** *(80-track drives only)* Seek to Track 79, then command `0` to verify return to Track 0 without missed steps.
12. **`w` — Full-Stroke Seek Sweep (`0 -> 79 -> 0`):** *(80-track drives only)* Confirm outbound step count matches inbound step count (`79` steps) with `~TRK00` re-asserting cleanly.
13. **`h` and `k` — Toggle Side (`~SIDE1`) & Density (`~HDL-DS`):** Toggle each signal on and off while checking `s` (and probing J4 Pins 32 and 2 if desired) to verify clean 0V/5V transitions.
14. **`x` then `s` — Safe Idle Reset:** Press `x` to deassert all outputs (motor off, drive deselected, LED off), then `s` to confirm the bus has returned to a safe high-impedance idle state before powering down.

---

## Building from the Debian 13 Command Line

Each firmware target builds independently against `PICO_SDK_PATH`:

```bash
# Example: Build Phase 1 Mechanical Bring-Up Firmware
cd software/bringup_p1
mkdir -p build && cd build
cmake ..
make -j\$(nproc)
# Output: floptini_bringup_p1.uf2

# Example: Build Phase 2 Read/Write Flux Bring-Up Firmware
cd ../../bringup_p2
mkdir -p build && cd build
cmake ..
make -j\$(nproc)
# Output: floptini_bringup_p2.uf2
```

### 2. Mid-Term Goal — Floppy Controller & Flux Bridge Firmware (`composite_msc`)
* Create RP2350 firmware providing floppy disk primitives (seek, home, status sensing, track/sector read/write, and formatting) exposed over USB CDC and USB Mass Storage.

### 3. Long-Term Goal — Host Desktop Application
* Exercise basic disk functions (seek, home, write-protect check, track read/write, format).
* Create and write back full-disk images.
* Inspect and manipulate sector-level data and metadata.

### 4. Stretch Goal — Native Mass Storage Mounting
* Expose standard floppy disks directly to the host OS as removable mass storage devices for seamless file exchange.
