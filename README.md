# floptini

**Open Source USB to Floppy Drive Controller for Retrobrew Computers & Hobbyists**

Floptini connects vintage **34-pin Shugart floppy disk drives** (3.5-inch and 5.25-inch, single- and double-sided, single- and high-density) to a modern PC over USB using a **Raspberry Pi Pico 2 (RP2350)**.

Unlike inexpensive off-the-shelf USB floppy drives that only understand 1.44 MB IBM PC high-density disks, Floptini captures and generates raw magnetic flux transitions directly at the Shugart interface—allowing hobbyists to both mount standard disks as a USB drive **and** archive or recover rare vintage formats.

---

## Project Status & Call for Collaborators

* **Hardware (`hardware/`):** Initial through-hole prototype schematic and PCB designed in KiCad 10 and ready for prototype manufacturing.
* **Firmware & Host Tools (`software/`):**
  * **Hardware Bring-Up Monitor (`software/bringup/`):** Interactive USB serial console (`minicom`) for testing Shugart control lines (`~DS0`–`~DS3`, `~MTRON`, `~STEP`, `~DIR`, `~TRK00`, `~SIDE1`, `~HDL-DS`, `~INDEX`, `~WPT`, `~RDY-DC`).
  * **Composite USB Floppy Firmware (`software/composite_msc/`):** Compiles cleanly for `pico2` (`rp2350-arm-s`), exposing both a **USB Mass Storage block device** (`/dev/sdX`) and a **USB CDC diagnostic serial console** (`/dev/ttyACM0`) simultaneously.
  * **Host Flux & Disk Archival Tools (`software/composite_msc/floptini_flux_tool.py` & `hard_sector_decoders.py`):** Captures raw `80 ns` PIO flux intervals over USB serial, plots pulse histograms, and exports `.SCP` (SuperCard Pro), `.IMD` (Dave Dunfield ImageDisk), `.NSI` (North Star), and `.VGI` (Vector Graphic) archives.

**Help Wanted:** Retrobrew hobbyists, RP2350 firmware developers, and vintage disk format enthusiasts are invited to build prototype boards, test drives, and contribute improvements. Post in the [GitHub Discussions](https://github.com) or join the threads on Retrobrew Computers:
* [Retrobrew Computers Thread: USB to FDC Devices](https://retrobrewcomputers.org&)
* [Retrobrew Computers Thread: Generic USB to 3.5" Floppy Replacement Circuits](https://retrobrewcomputers.org&)

* **Optional Drop-In Upgrade (`Pimoroni Pico Plus 2`):**  
  Floptini v1.0 works out of the box with a standard **Raspberry Pi Pico 2** (`520 KB` SRAM). Builders who want to cache an entire `1.44 MB` floppy disk in RAM at once or capture multi-revolution raw flux buffers can drop a **Pimoroni Pico Plus 2** (`8 MB` onboard QSPI PSRAM, `16 MB` Flash, USB-C) straight into the same 40-pin DIP socket with **zero PCB modifications** (`-DPICO_BOARD=pimoroni_pico_plus2`).

---

## Theory of Operations (Beginner-Friendly Overview)

If you are new to floppy disk internals or low-level disk preservation, here is how Floptini works from the magnetic surface of the disk up to your PC:

### 1. Why Vintage Floppy Disks Need a Special Interface
A standard USB floppy drive has a fixed controller chip inside that only knows how to talk to modern **1.44 MB (and sometimes 720 KB) IBM PC disks**. If you insert a disk from a **CP/M machine, Apple II, Commodore, Atari ST, Amiga, TRS-80, North Star Horizon, or Vector Graphic**, a commercial USB drive will either fail to read it or report it as unformatted.

Vintage floppy drives themselves, however, are surprisingly simple: they do not decode bytes or files. When a disk spins inside the drive, the magnetic read head simply outputs a tiny electrical pulse (`~RDATA`) every time the magnetic polarity on the disk flips. The **spacing in microseconds between those pulses** is what encodes the data.

### 2. How Floptini Bridges Vintage Drives to Modern USB
Floptini sits between a standard **34-pin Shugart floppy ribbon cable** and your PC's **USB port**:
* **Level Shifting & Bus Buffering (Hardware):** Vintage drives use `5V` active-low TTL signals, while the Raspberry Pi Pico 2 uses `3.3V` logic. Floptini uses inverting open-collector drivers (`74LS06`) and Schmitt-trigger buffers to safely drive the floppy bus and keep all drive lines inactive during power-up.
* **Precision Flux Timing with RP2350 PIO (Firmware):** The Pico 2's Programmable I/O (**PIO**) state machines act like dedicated hardware stopwatches running at `25 MHz` (`80 ns` resolution). Using DMA (Direct Memory Access), the RP2350 records the exact time between every magnetic flux pulse for an entire disk rotation (`~200 ms` at `300 RPM`) into its `520 KB` SRAM without missing a single transition.

### 3. Two Ways to Use Floptini
Because the RP2350 has plenty of processing speed and memory, Floptini supports **two operating modes over a single USB cable**:

1. **Mode A: Self-Contained USB Floppy Drive (`USB Mass Storage`):**
   * The Pico 2 decodes standard **MFM** (Modified Frequency Modulation) tracks on-chip, checks **CRC-16** checksums, caches tracks in SRAM, and presents the floppy to Linux, Windows, or macOS as a standard removable drive (`/dev/sdX`).
   * **Why use it:** Everyday convenience—you can mount FAT12 disks, copy files, or write `.img` disk images using standard OS tools (`mount`, `dd`, `mtools`) with zero extra software on your PC.
2. **Mode B: Raw Flux Reader & Vintage Archiver (`USB Serial` + Python Host Tools):**
   * On command over the USB serial console (`/dev/ttyACM0`), the Pico 2 streams the raw `80 ns` pulse timing array directly to `floptini_flux_tool.py` on your PC.
   * **Why use it:** Preserving **non-PC, mixed-density, or hard-sectored disks** whose formats differ from standard IBM PC MFM:
     * **`.SCP` (SuperCard Pro):** Saves the raw magnetic pulse timings untouched, preserving copy-protected or obscure formats for archival tools like *FluxEngine*, *Greaseweazle*, or *HxC*.
     * **`.IMD` (Dave Dunfield ImageDisk):** Decodes **FM (Single Density)** and **MFM (Double/High Density)** tracks—even disks that mix FM on Track 0 with MFM on later tracks—and records exact sector numbering, interleave, and CRC error flags.
     * **`.NSI` & `.VGI` (Hard-Sectored Images):** Uses a fixed `210 ms` timed capture to recover **10-sector North Star** and **16-sector Vector Graphic** disks that use physical index holes punched around the hub instead of soft-sector address marks.

---

## Repository Layout

```text
floptini/
├── hardware/                  # KiCad schematic, PCB layout, and BOM files
└── software/
    ├── bringup/               # Standalone GPIO & Shugart bus hardware test monitor
    └── composite_msc/         # Composite USB (CDC + MSC) firmware + Python archival tools
        ├── CMakeLists.txt
        ├── main.c
        ├── usb_descriptors.c
        ├── tusb_config.h
        ├── track_cache.h / .c # 8-slot (72 KB) LRU track cache & LBA-to-CHS mapper
        ├── mfm_codec.h / .c   # MFM bitstream encoder/decoder & NEC765 metadata report
        ├── pio_flux.h / .c    # RP2350 PIO + DMA flux capture & playback driver
        ├── flux_io.pio        # PIO assembly for ~RDATA capture & ~WDATA pulse generation
        ├── floppy_drive.h / .c# Stepper seek, motor timeout, ~WPT & ~RDY-DC control
        ├── floptini_flux_tool.py   # Host CLI for flux histograms, .IMD & .SCP imaging
        └── hard_sector_decoders.py # North Star (.NSI) & Vector Graphic (.VGI) decoders
```

---

## Quick Start (Debian Linux)

1. **Build the Firmware:** See [`software/composite_msc/floptini-pio-msc-architecture.md`](software/composite_msc/floptini-pio-msc-architecture.md) for Debian toolchain setup (`cmake`, `gcc-arm-none-eabi`, `pico-sdk`, and `picotool`).
2. **Flash to Pico 2:** Hold **BOOTSEL** while plugging in the Pico 2 and run:
   ```bash
   picotool load -x software/composite_msc/build/floptini_composite_msc.uf2
   ```
3. **Connect Serial Console:** Open `/dev/ttyACM0` at `115200` baud (`minicom -D /dev/ttyACM0 -b 115200`) and press `?` to view the interactive diagnostic menu.

---

## FAQ

* **Why use mostly through-hole components?**  
  Through-hole parts are used for the prototype phase so hobbyists can easily assemble, probe, and modify the board during hardware and firmware bring-up. Once the design is 100% proven, all components have direct SMD equivalents for a smaller revision.
* **How much do prototype PCBs cost?**  
  No cost for contributors willing to build, test, and help develop or verify software. Contact the maintainer via GitHub Discussions or the Retrobrew Computers forum to arrange a prototype PCB.
* **Which KiCad version was used?**  
  The hardware files in `hardware/` were created in KiCad 10.
* **Can I expand Floptini's RAM for whole-disk caching?**  
  Yes. On Floptini v1.0, swapping in a **Pimoroni Pico Plus 2** adds `8 MB` of memory-mapped QSPI PSRAM via internal `GP47` without using any of the 40 edge-header pins.


**Floppy disks forever!**
