# Floptini Host-Side Flux Archiving & Write-Back Suite (`host_tools`)

This directory contains the host PC Python CLI suite for **Floptini**. While the RP2350 `composite_msc` firmware operates standalone as a USB Mass Storage floppy drive and serial diagnostic console, **`host_tools` builds on top of `composite_msc`** (via its USB CDC binary flux commands `'x'`, `'X'`, and `'w'`) to archive, convert, and write back soft-sectored and hard-sectored vintage disk formats:

* **IBM System/34 MFM (`500` / `300` / `250 kbps`) & IBM 3740 FM (`250` / `150` / `125 kbps`):** `.IMG` and Dave Dunfield `.IMD`
* **Raw Flux Preservation:** 25 ns SuperCard Pro (`.SCP`)
* **S-100 Hard-Sectored Formats:** North Star Horizon/Advantage 10-sector (`.NSI`) and Vector Graphic / Micropolis 16-sector (`.VGI`)

*(Note: Requires `floptini_composite_msc.uf2` flashed on the Pico 2—see `../composite_msc/README.md`—except for offline `--imd-to-img` conversions, which require no hardware.)*

---

## Module Architecture

The host suite is organized into 8 compact, single-responsibility Python modules with zero circular dependencies:

* **`floptini_flux_tool.py`**: Main CLI entry point orchestrating multi-track disk capture, write-back, single-track pulse histograms, and offline `.IMD` → `.IMG` conversion.
* **`floptini_serial.py`**: USB CDC serial driver (`'x'` soft-sector capture, `'X'` 210 ms hard-sector capture, `'w'` binary track write) and sector-merging multi-read retry loop.
* **`flux_decode.py`**: 80 ns PIO timing constants, CRC-16/CCITT-FALSE, phase-locked-loop (PLL) bitcell quantizer, and IBM FM/MFM track decoders.
* **`flux_encode.py`**: Full-track IBM System/34 MFM and IBM 3740 FM flux encoders with automatic inner-cylinder write precompensation (`±120 ns` starting at Cylinder 40, configurable via `--precomp-cyl`).
* **`hard_sector_decode.py`**: Decoders and multi-read sector mergers for **North Star** (`.NSI`) and **Vector Graphic / Micropolis** (`.VGI`).
* **`hard_sector_encode.py`**: Track encoders and file readers/writers for `.NSI` and `.VGI` hard-sectored disk images.
* **`image_io.py`**: Pure-Python standard-library readers and writers for raw mountable `.IMG` sector images and Dave Dunfield `.IMD` archives.
* **`scp_io.py`**: Reader and exporter for 25 ns SuperCard Pro (`.SCP`) raw flux archives.

---

## Installing Host Dependencies (Debian 13 / Ubuntu)

* **For hardware capture, write-back, and `.SCP`/`.NSI`/`.VGI` operations:**
  ```bash
  sudo apt update && sudo apt install -y python3-numpy python3-serial python3-matplotlib
  ```
* **For offline `.IMD` to `.IMG` conversion (`--imd-to-img`):** Uses only the Python 3 standard library—no third-party packages required.

---

## Step-by-Step Usage Examples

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
