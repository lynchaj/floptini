# Floptini — RP2350 USB Floppy Controller & Raw Flux Archiver

**Floptini** is an open-source hardware and firmware project built around the **Raspberry Pi Pico 2 (RP2350)** that bridges vintage Shugart-bus floppy disk drives (`3.5"`, `5.25"`, and `8"` with adapters) to modern PCs over USB.

Unlike standard USB floppy drives—which rely on fixed-function controller ASICs that only understand 1.44 MB / 720 KB DOS disks—Floptini uses the RP2350's **Programmable I/O (PIO)** state machines and DMA engine to capture and generate raw magnetic flux transitions directly at **80 ns resolution** (`12.5 MHz` effective sampling). This allows Floptini to act simultaneously as:
1. **A Plug-and-Play USB Mass Storage Drive (MSC):** Insert an IBM-formatted floppy disk and browse, read, and write files directly in your desktop file manager without special drivers.
2. **A Raw Flux Preservation & Write-Back Tool (CDC + Python Suite):** Archive copy-protected, skewed, single-density FM, double-density MFM, and vintage S-100 hard-sectored disks (North Star, Vector Graphic / Micropolis) to `.SCP`, `.IMD`, `.IMG`, `.NSI`, and `.VGI` formats—and write `.IMG`, `.IMD`, `.SCP`, `.NSI`, or `.VGI` images back onto physical media.

---

## How Floptini Works (Background for Hobbyists)

### 1. Why Raw Flux Matters
Floppy disks don't store `1`s and `0`s directly; they store **magnetic flux reversals** on iron-oxide media. As the disk spins at `300 RPM` (one revolution every `200 ms`), the drive's read head outputs a brief low-going pulse (`~RDATA`) every time it passes a magnetic reversal.
* In **Single-Density FM** (used on early 8" disks, TRS-80, North Star SD, and S-100 systems), each bit cell has a clock pulse and an optional data pulse (`4 µs` or `8 µs` intervals).
* In **Double-Density & High-Density MFM** (used on IBM PC, Amiga, Atari ST, and CP/M systems), clock pulses are omitted unless two `0` bits appear in a row, producing three distinct pulse intervals: **`2 µs`, `3 µs`, and `4 µs`** at `500 kbps` HD (or **`4 µs`, `6 µs`, and `8 µs`** at `250 kbps` DD).

Floptini's RP2350 PIO state machine measures the exact time between consecutive `~RDATA` pulses in **80 ns ticks** and streams those intervals into SRAM via DMA. Because the raw timing is preserved before any decoding happens, software on your PC can reconstruct tracks even when disks use non-standard sector sizes, unusual interleave skews, deleted data marks, or weak/marginal bits.

### 2. Dual-Personality USB Composite Firmware
When plugged into a PC, Floptini enumerates as a **TinyUSB Composite Device** providing two interfaces at once:
* **USB Mass Storage (MSC):** Presents the floppy drive as a standard removable block device (`FLOPTINI USB Floppy Drive`). An **LRU RAM track cache** buffers full tracks in RP2350 SRAM and coalesces burst FAT directory/allocation writes for `500 ms` before committing them to disk, dramatically reducing head thrashing and media wear.
* **USB Serial Diagnostic & Flux Console (CDC `/dev/ttyACM0`):** Provides an interactive terminal menu (`?`) for manual head stepping, drive status checks (`~WPT` write-protect, `~RDY-DC` disk-change), NEC765/System-34 track metadata inspection, and high-speed binary flux streaming (`x`, `X`, and `w` commands) for the host Python suite.

### 3. Write Precompensation on Inner Cylinders
On high-density `500 kbps` disks, magnetic domains are packed closer together on inner tracks (cylinders `40–79`), causing adjacent flux reversals to magnetically repel each other ("bit shift" or peak shift). When writing `.IMG` or `.IMD` files back to physical media, Floptini's host encoder automatically applies **±120 ns early/late write precompensation** starting at Cylinder 40 (configurable via `--precomp-cyl`) so inner tracks read back reliably on both Floptini and vintage PC controllers.

---

## Hardware Architecture & Pinout

Floptini interfaces the 3.3V RP2350 to standard 5V TTL open-collector Shugart floppy signals using Schmitt-trigger inverters (`74HC14` / `74LVC14`) on inputs and open-collector buffers (`7407` / `74LS07` / `74LVC07`) on outputs:

| RP2350 GPIO | Shugart Signal | Direction | Function |
| :--- | :--- | :--- | :--- |
| **GP2** | `~RDATA` (Pin 30) | Input (PIO0 SM0) | Raw magnetic flux read pulses |
| **GP3** | `~WDATA` (Pin 22) | Output (PIO0 SM1) | Raw magnetic flux write pulses |
| **GP4** | `~INDEX` (Pin 8) | Input | Index hole pulse (`1/rev` soft-sector; `10` or `16/rev` hard-sector) |
| **GP5** | `~WGATE` (Pin 24) | Output | Write enable gate (asserted only during index-cued track writes) |
| **GP12** | `~SIDE1` (Pin 32) | Output | Head select (`0` = Bottom/Head 0, `1` = Top/Head 1) |
| **GP13** | `~DENSITY` (Pin 2) | Output | Data rate / density select (`1` = 500 kbps HD, `0` = 250 kbps DD) |
| **GP15** | `~WPT` (Pin 28) | Input | Write-protect notch sensor (`1` = protected, blocks writes in hardware & firmware) |
| **GP17** | `LED` | Output | Activity indicator (illuminates during flux capture & write-back) |

---

## Building & Flashing the RP2350 Firmware

1. **Prerequisites:** Install the Raspberry Pi Pico SDK (`PICO_SDK_PATH` set in your environment) and `arm-none-eabi-gcc`.
2. **Compile `floptini_composite_msc.uf2`:**
   ```bash
   cd software/composite_msc
   cmake -B build -S . -DPICO_PLATFORM=rp2350-arm-s
   cmake --build build -j\$(nproc)
   ```
3. **Flash to Pico 2:** Hold the **BOOTSEL** button while plugging in your RP2350 board, then copy `build/floptini_composite_msc.uf2` onto the `RP2350` USB drive.

---

## Host-Side Python Suite (`software/composite_msc/`)

The host software is organized into 8 compact, single-responsibility Python modules with zero circular dependencies:

* **`floptini_flux_tool.py`**: Main CLI entry point orchestrating multi-track disk capture, write-back, single-track pulse histograms, and offline `.IMD` -> `.IMG` conversion.
* **`floptini_serial.py`**: USB CDC serial driver (`'x'` soft-sector capture, `'X'` 210 ms hard-sector capture, `'w'` binary track write) and sector-merging multi-read retry loop.
* **`flux_decode.py`**: 80 ns PIO timing constants, CRC-16/CCITT-FALSE, phase-locked-loop (PLL) bitcell quantizer, and IBM System/34 MFM (`500`/`300`/`250 kbps`) & IBM 3740 FM (`250`/`150`/`125 kbps`) decoders.
* **`flux_encode.py`**: Full-track IBM System/34 MFM and IBM 3740 FM flux encoders with inner-cylinder write precompensation (`±120 ns`).
* **`hard_sector_decode.py`**: Specialized decoders and retry mergers for **North Star Horizon/Advantage** (10 hard sectors, `.NSI`) and **Vector Graphic / Micropolis** (16 hard sectors, `.VGI`).
* **`hard_sector_encode.py`**: Track encoders and file readers/writers for `.NSI` and `.VGI` hard-sectored disk images.
* **`image_io.py`**: Pure-Python standard-library readers and writers for raw mountable `.IMG` sector images and Dave Dunfield `.IMD` archives.
* **`scp_io.py`**: Reader and exporter for 25 ns SuperCard Pro (`.SCP`) raw flux archives.

### Installing Host Dependencies (Debian 13 / Ubuntu)
* **For hardware capture, write-back, and `.SCP`/`.NSI`/`.VGI` operations:**
  ```bash
  sudo apt update && sudo apt install -y python3-numpy python3-serial python3-matplotlib
  ```
* **For offline `.IMD` to `.IMG` conversion (`--imd-to-img`):** Uses only the Python 3 standard library—no third-party packages needed.

### Step-by-Step Usage Examples

* **1. Archive a 3.5" 1.44 MB HD or 720 KB DD disk to both `.IMG` and `.IMD` (with up to 5 retries on weak sectors):**
  ```bash
  python3 floptini_flux_tool.py -p /dev/ttyACM0 -c 80 --heads 2 --retries 5 --img disk.img --imd disk.imd
  ```
* **2. Archive a 5.25" 360 KB DS/DD disk to `.IMG` and raw `.SCP` flux:**
  ```bash
  python3 floptini_flux_tool.py -p /dev/ttyACM0 -c 40 --heads 2 --img dos360k.img --scp dos360k.scp
  ```
* **3. Write an `.IMG`, `.IMD`, or `.SCP` file back to a physical floppy with read-back verification:**
  ```bash
  python3 floptini_flux_tool.py -p /dev/ttyACM0 --write-img disk.img --verify
  python3 floptini_flux_tool.py -p /dev/ttyACM0 --write-imd archive.imd --verify
  python3 floptini_flux_tool.py -p /dev/ttyACM0 --write-scp disk.scp --verify
  ```
* **4. Archive S-100 hard-sectored disks (North Star 10-sector or Vector Graphic 16-sector):**
  ```bash
  python3 floptini_flux_tool.py -p /dev/ttyACM0 -c 35 --heads 1 --retries 5 --nsi northstar.nsi
  python3 floptini_flux_tool.py -p /dev/ttyACM0 -c 77 --heads 1 --retries 5 --vgi vectorgraphic.vgi
  ```
* **5. Write a North Star (`.NSI`) or Vector Graphic (`.VGI`) hard-sector image back to physical media:**
  ```bash
  python3 floptini_flux_tool.py -p /dev/ttyACM0 --write-nsi northstar.nsi --verify
  python3 floptini_flux_tool.py -p /dev/ttyACM0 --write-vgi vectorgraphic.vgi --verify
  ```
* **6. Inspect flux pulse timing on the current track (plots a live histogram of `2/3/4 µs` or `4/6/8 µs` peaks):**
  ```bash
  python3 floptini_flux_tool.py -p /dev/ttyACM0 --single-track
  ```
* **7. Convert an existing `.IMD` archive to a mountable `.IMG` file offline:**
  ```bash
  python3 floptini_flux_tool.py --imd-to-img archive.imd --img archive.img
  ```
* **8. Mount a captured `.IMG` file on Linux to access files:**
  ```bash
  sudo mount -o loop,ro,uid=(id -u),gid=(id -g) disk.img /mnt
  ls -la /mnt
  sudo umount /mnt
  # Or inspect FAT12 disks without root using mtools:
  mdir -i disk.img ::
  ```
