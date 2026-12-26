# Floptini USB Composite Firmware (`composite_msc`)

**`floptini_composite_msc.uf2`** is the standalone Raspberry Pi Pico 2 (`RP2350`) production firmware for **Floptini**. Using the RP2350's **Programmable I/O (PIO)** state machines and DMA engine, it captures and generates raw magnetic flux transitions at **80 ns resolution** (`12.5 MHz` effective sampling) and enumerates over USB as a **TinyUSB Composite Device** with two simultaneous interfaces—requiring **no host-side drivers or Python tools** for everyday floppy access:

1. **USB Mass Storage Class (MSC):** Presents standard IBM-formatted floppy disks (`1.44 MB` HD and `720 KB` DD) as a standard removable block device (`FLOPTINI USB Floppy Drive`) in your OS file manager. An **LRU RAM track cache** buffers full tracks in RP2350 SRAM and coalesces burst FAT directory/allocation writes for `500 ms` before committing to media, reducing head thrashing and disk wear.
2. **USB CDC Serial Console (`/dev/ttyACM0`):** Provides an interactive terminal menu (`?`) for manual head stepping, drive status checks (`~WPT` write-protect, `~RDY-DC` disk-change), System-34/NEC765 track metadata inspection, and binary flux streaming (`x`, `X`, and `w` commands) used by the optional host suite in `../host_tools/`.

---

## How Raw Flux Capture Works

Floppy disks store **magnetic flux reversals** on iron-oxide media rather than raw bits. As the disk spins at `300 RPM` (`200 ms` per revolution), the read head outputs a low-going pulse (`~RDATA`) at each magnetic reversal:
* **Single-Density FM** (`8"` disks, TRS-80, North Star SD, S-100): Clock pulse + optional data pulse (`4 µs` or `8 µs` intervals).
* **Double-Density & High-Density MFM** (IBM PC, Amiga, Atari ST, CP/M): Omitted clock pulses unless consecutive `0` bits occur, yielding **`2 µs`, `3 µs`, and `4 µs`** intervals at `500 kbps` HD (or **`4 µs`, `6 µs`, and `8 µs`** at `250 kbps` DD).

PIO0 SM0 measures exact intervals between `~RDATA` edges in **80 ns ticks** and streams them into SRAM via DMA, while PIO0 SM1 replays index-cued `80 ns` interval streams onto `~WDATA` with `~WGATE` asserted.

---

## Hardware Architecture & Pinout

Floptini interfaces the 3.3V RP2350 to 5V TTL open-collector Shugart signals using Schmitt-trigger inverters (`74HC14` / `74LVC14` / `74LVC1G14`) on inputs and open-collector buffers (`74LS06` / `7407`) on outputs:

| RP2350 GPIO | Shugart Signal | Direction | Function |
| :--- | :--- | :--- | :--- |
| **GP2** | `~RDATA` (Pin 30) | Input (PIO0 SM0) | Raw magnetic flux read pulses |
| **GP3** | `~WDATA` (Pin 22) | Output (PIO0 SM1) | Raw magnetic flux write pulses |
| **GP4** | `~INDEX` (Pin 8) | Input | Index hole pulse (`1/rev` soft-sector; `10` or `16/rev` hard-sector) |
| **GP5** | `~WGATE` (Pin 24) | Output | Write enable gate (asserted only during index-cued track writes) |
| **GP12** | `~SIDE1` (Pin 32) | Output | Head select (`0` = Bottom/Head 0, `1` = Top/Head 1) |
| **GP13** | `~HDL-DS` (Pin 2) | Output | Data rate / density select (`1` = 500 kbps HD, `0` = 250 kbps DD) |
| **GP15** | `~WPT` (Pin 28) | Input | Write-protect notch sensor (`1` = protected, blocks writes) |
| **GP17** | `LED` | Output | Activity indicator (illuminates during flux capture & write-back) |

---

## Building & Flashing (`Debian 13` / Pico SDK v2.0+)

1. **Prerequisites:** Install `arm-none-eabi-gcc`, `cmake`, and the Raspberry Pi Pico SDK (`PICO_SDK_PATH` exported in your environment).
2. **Compile `floptini_composite_msc.uf2`:**
   ```bash
   cd software/composite_msc
   cmake -B build -S . -DPICO_PLATFORM=rp2350-arm-s
   cmake --build build -j\$(nproc)
   ```
3. **Flash to Pico 2:** Hold **BOOTSEL** while plugging in the Pico 2, then copy `build/floptini_composite_msc.uf2` onto the `RP2350` USB mass storage drive.

---

## Using Without Host Tools

* **Mount as a USB Floppy Drive:** Insert a FAT12-formatted 3.5" disk; Linux/macOS/Windows will automatically detect `FLOPTINI USB Floppy Drive` as a standard removable block device.
* **Interactive Serial Terminal:** Connect with `minicom -D /dev/ttyACM0 -b 115200` (or `picocom`) and press `?` to step heads, inspect sensors, or dump decoded track headers directly on the RP2350.
* **Advanced Flux Archiving & Write-Back:** See `../host_tools/README.md` for archiving and writing `.IMG`, `.IMD`, `.SCP`, `.NSI`, and `.VGI` disk images.
