# Floptini Phase 2 Bring-Up Application (`RDATA` / `WDATA` Verification) — Architecture & Test Plan

**Date:** December 25, 2026  
**Project:** Floptini (`lynchaj/floptini` — Raspberry Pi Pico 2 / RP2350 Floppy Interface)  
**Design Inspiration:** `FDCMON` / `FDU` (`RomWBW`) diagnostic menu philosophy  
**Status:** Architectural & bring-up test plan (ready for implementation after `bringup_p1` mechanical verification)

---

## 1. Repository Layout & Firmware Packaging Strategy
Rename the existing mechanical bring-up tool to **`bringup_p1`** and introduce **`bringup_p2`** as a separate `.uf2` target. Both applications share a common low-level hardware driver (`floptini_hw`) so pin definitions, polarities, and step timings are maintained in one place without merging the user interfaces:

* **`software/common/` (`floptini_hw.c` / `floptini_hw.h`):**
  * Shared hardware abstraction layer extracted from Phase 1 covering GPIO initialization, `/DRVSEL`, `/MOTOR`, activity LED, `/STEP` + `/DIR`, `/SIDE`, `/TRK0`, `/INDEX`, and `/WPT` sensing.
* **`software/bringup_p1/` -> `floptini_bringup_p1.uf2` (Mechanical & Control Signals):**
  * Renamed from the original `bringup` target with **zero functional changes** to its simple mechanical exerciser menu.
  * Locks `WGATE` inactive so hobbyists cannot accidentally overwrite a disk during initial board power-up and mechanical alignment.
* **`software/bringup_p2/` -> `floptini_bringup_p2.uf2` (Flux Read/Write & Surface Diagnostics):**
  * Links against `floptini_hw` and adds PIO flux capture/playback + soft MFM/FM codec diagnostics.
  * Isolates signal-integrity faults (`RDATA`, `WDATA`, `WGATE`) from mechanical faults before running the full `composite_msc` production firmware (`floptini_composite_msc.uf2`).

---

## 2. Phase 2 Serial Console Menu Structure (`80×24` Friendly)
Modeled after `FDU`'s persistent state header, grouping safe **Read-Only (`RDATA`)** checks ahead of destructive **Write/Surface (`WDATA`)** operations:

```text
==================<< FLOPTINI BRINGUP - PHASE 2 (RDATA/WDATA) >>================
DRIVE: 0  CYL: 00  HEAD: 0  SEC: 01  ENC: AUTO (DD-MFM)  RPM: 300.1  WPT: OFF
--------------------------------------------------------------------------------
[SETUP & TARGETS]
  (U) Unit/Drive [0/1]     (C) Cylinder [00-79]   (H) Head [0/1]
  (S) Sector [01-18]       (E) Encoding [AUTO/SD/DD/HD]

[READ-ONLY DIAGNOSTICS - RDATA (Safe on Reference Disks)]
  (I) Identify Encoding & Flux Histogram (1 Rev Capture)
  (T) Read Track (Decode IDAM/DAM & CRC Summary)
  (R) Read Sector & Hex/ASCII Dump
  (L) Loop Read Track (Continuous Scope/Probe Mode)

[WRITE & SURFACE DIAGNOSTICS - WDATA/WGATE (Requires Scratch Disk)]
  (P) Write/Verify Worst-Case Flux Pattern Track (0xDB/0x6D)
  (W) Write/Verify LFSR Pseudo-Random Sector
  (F) Format Track (Configurable Interleave)
  (D) Format Full Disk
  (B) Bad Sector Surface Scan (Full-Disk LFSR Write/Verify)
  (X) Exit / Park Head & Motor Off
=== OPTION ===>
```

### Built-In Safety & Troubleshooting Guardrails
* **Hardware Write-Protect Check (`/WPT`):** All write/format commands (`P`, `W`, `F`, `D`, `B`) verify `/WPT` is inactive and prompt for explicit `Y` confirmation before asserting `WGATE`.
* **Continuous Loop Mode `(L)`:** Repeats `INDEX`-synced track captures until any key is pressed, giving builders a steady trigger for oscilloscope or logic-analyzer probing on `RDATA` and buffer pins.
* **No Filesystem Coupling:** Bad sector scanning reports exact `C/H/S` coordinates and failure types rather than modifying FAT-12 tables, keeping the bring-up firmware OS-agnostic (CP/M, North Star, MS-DOS, etc.).

---

## 3. Progressive Verification Gates & Pass/Fail Criteria

### Gate 1: Drive Speed & Encoding Identification `(I)` — `RDATA` Only
* **Test:** Captures one `INDEX`-to-`INDEX` revolution (`~200 ms` @ 300 RPM; `~167 ms` @ 360 RPM) and bins falling-edge flux intervals into an ASCII histogram.
* **Pass Criteria:**
  * **RPM:** Within `±1.5%` of nominal (`295.5–304.5 RPM` or `354.6–365.4 RPM`).
  * **Histogram Peaks (>95% of pulses inside expected bins):**
    * **HD MFM (500 kbps):** `2.0 µs`, `3.0 µs`, `4.0 µs` (`±0.35 µs`)
    * **DD MFM (250 kbps):** `4.0 µs`, `6.0 µs`, `8.0 µs` (`±0.65 µs`)
    * **SD FM (125/250 kbps):** `4.0 µs`, `8.0 µs` (`±0.65 µs`)
* **Diagnostic Clues on Failure:**
  * *No transitions:* Check `/DRVSEL`, `/MOTOR`, disk insertion, or `RDATA` pull-up / Schmitt-trigger buffer polarity.
  * *Continuous random 1–2 µs pulses with no disk:* Floating `RDATA` input or missing pull-up resistor.
  * *Peaks shifted by ~20% (`3.3 / 5.0 / 6.7 µs`):* 360 RPM drive (1.2 MB 5.25") reading DD media at 300 kbps instead of 250 kbps.

### Gate 2: Soft-Decoded Track & Sector Read `(T)` and `(R)` — `RDATA` Only
* **Test:** Locks onto MFM/FM sync marks (`0xA1` with missing clock transitions) on a known-good reference disk, validates all `IDAM` and `DAM` CRC-16 checksums, and dumps sector payloads.
* **Pass Criteria:**
  * `100%` of expected sectors recovered (`9/9` on 360 KB DD; `18/18` on 1.44 MB HD) with **`0` Header CRC** and **`0` Data CRC** errors on both **Cylinder 0** and **Cylinder 39/79**.
  * Hex/ASCII dump `(R)` shows clean boot sector or directory strings.
* **Diagnostic Clues on Failure:**
  * *Cylinder 0 passes, Cylinder 79 fails CRC:* Marginal `RDATA` signal conditioning or dirty/weak read head.
  * *Headers pass, Data fields fail CRC:* PIO FIFO / DMA buffer underrun or timing jitter.

### Gate 3: Worst-Case Flux Pattern Write & Read-Back `(P)` — `WDATA` / `WGATE`
* **Test:** Writes a full track of high-stress alternating flux patterns (`0xDB` / `0x6D`) on a scratch disk, cleanly deasserts `WGATE` at `INDEX`, and reads back the pulse histogram.
* **Pass Criteria:**
  * Clean `2/3/4 µs` (HD) or `4/6/8 µs` (DD) histogram peaks on both **Cylinder 0** and **Cylinder 79**, with inner-track peak shift `< ±10%` and no splice corruption at `INDEX`.
* **Diagnostic Clues on Failure:**
  * *Media untouched:* Check `WGATE` polarity, `/WPT` sensor state, or `74LS06` open-collector sink drive on `/WDATA` and `/WGATE`.
  * *Inner cylinder peaks smear together:* Write precompensation (`~120–140 ns` early/late shift on inner tracks) needs adjustment.

### Gate 4: LFSR Sector Write/Verify & Track/Disk Formatting `(W)`, `(F)`, `(D)`
* **Test:** Formats a track `(F)` or entire disk `(D)` with configurable sector interleave (`1:1`, `2:1`, `3:1`), writes a deterministic **16-bit Galois LFSR pseudo-random sequence** seeded by `(Cylinder << 8) | (Head << 7) | Sector`, and verifies byte-for-byte read-back.
* **Pass Criteria:**
  * Formatting completes with zero `INDEX` overrun (all sectors + `GAP3`/`GAP4B` fit within one revolution).
  * Sector write/verify `(W)` passes with `0` byte mismatches and `0` retries.
* **Diagnostic Clues on Failure:**
  * *Adjacent sector header corrupted after single-sector write:* `WGATE` turn-off delay is too slow, clipping the following `IDAM` sync field.
  * *Data matches wrong cylinder/head:* Stepper rate too fast for drive mechanics or `/SIDE` polarity inverted.

### Gate 5: Full-Surface Bad Sector Burn-In Scan `(B)`
* **Test:** Sweeps all cylinders (`0–39` or `0–79`), both heads (`0–1`), and all sectors (`1–N`), writing unique `C/H/S`-seeded LFSR data and immediately verifying read-back.
* **Pass Criteria:**
  * `0` bad sectors on verified media, and repeatable detection of exact `C/H/S` coordinates on disks with known physical defects.
  * Reports defect coordinates and exact failure class (`NO_IDAM`, `ID_CRC`, `NO_DAM`, `DATA_CRC`, or `DATA_MISMATCH @ Offset`).

---

## 4. Recommended Implementation Order
1. **Extract `floptini_hw` & rename `bringup` -> `bringup_p1`** (verifying `floptini_bringup_p1.uf2` builds cleanly with unchanged functionality).
2. **Create `bringup_p2` menu shell & persistent status banner** (linking `floptini_hw`).
3. **`(I)` Flux pulse histogram & RPM/encoding detector** (`RDATA` only).
4. **`(T)` & `(R)` Soft MFM/FM track/sector decoder + hex/ASCII dump** (`RDATA` only).
5. **`(P)` & `(W)` Worst-case flux pattern track write + LFSR sector write/verify** (`WDATA`/`WGATE`).
6. **`(F)`, `(D)`, & `(B)` Track/disk formatter + full-surface LFSR defect scanner**.
