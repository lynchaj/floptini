# Floptini Firmware Design Guide: MFM Codec, NEC765 Sector Metadata & TinyUSB Composite (`CDC + MSC`)

This document explains the design logic, data structures, and purpose of the **MFM Bitstream Encoder/Decoder (`mfm_codec.h` / `mfm_codec.c`)**, **NEC uPD765 Sector Header/Trailer Metadata Inspector**, and **TinyUSB Composite (`CDC + MSC`)** firmware modules for the **Floptini RP2350** floppy interface.

---

## 1. End-to-End Firmware Data Pipeline

When Floptini operates as a USB floppy controller, data flows through four distinct layers:

```text
[Host OS (Linux / Windows / macOS)]
       |  USB Mass Storage (SCSI READ10 / WRITE10) + USB CDC Serial Console
       v
[TinyUSB Composite Device: usb_descriptors.c + tusb_config.h + main.c]
       |  0-based LBA (Logical Block Address)
       v
[Multi-Track RAM Cache: track_cache.h / track_cache.c]
       |  1-based CHS (Cylinder, Head, Sector) + 16-slot (144 KB) LRU Cache
       v
[MFM Bitstream Codec & NEC765 Metadata Parser: mfm_codec.h / mfm_codec.c]
       |  80 ns Flux Transition Intervals + CRC-16-CCITT (0x1021)
       v
[RP2350 PIO State Machines + Shugart Bus Drivers (~RDATA / ~WDATA / ~INDEX)]
```

---

## 2. MFM Bitstream Encoding & Decoding (`mfm_codec.h` / `mfm_codec.c`)

### 2.1 Why MFM Flux Decoding Is Necessary
A floppy disk drive does not output digital bytes; `~RDATA` (`GP2`) outputs narrow **flux transition pulses** (`~150-500 ns` wide) whenever a magnetic flux reversal passes under the read head. Modified Frequency Modulation (**MFM**) encodes both **clock** and **data** bits into pulse intervals of three discrete durations:

| Pulse Spacing | 1.44 MB HD (`500 kbps`, `1 us` cell) | 720 KB DD (`250 kbps`, `2 us` cell) | `80 ns` PIO Ticks (HD / DD) | Bitcell Pattern |
| :--- | :---: | :---: | :---: | :--- |
| **Short (`2T`)** | `2.0 us` | `4.0 us` | `25` / `50` ticks | `10` (Adjacent `1` data bits, or `0` followed by `0`) |
| **Medium (`3T`)** | `3.0 us` | `6.0 us` | `37-38` / `75` ticks | `100` (`1` data bit followed by `0` data bit) |
| **Long (`4T`)** | `4.0 us` | `8.0 us` | `50` / `100` ticks | `1000` (`1` data bit, `0` data bit, `1` data bit) |

### 2.2 Software Phase-Locked Loop (`quantize_flux_to_bits`)
Spindle motors vary slightly in speed (`+/-1.5%` to `+/-3%`), and peak shift occurs on inner cylinders due to magnetic bit crowding. Instead of dividing intervals by a rigid constant, `quantize_flux_to_bits()` tracks the bitcell period dynamically within a **`+/-12.5%` capture window**, converting `80 ns` PIO tick counts into a clean binary stream of MFM clock and data bitcells.

### 2.3 Missing-Clock Address Marks (`0x4489` and `0x5224`)
To allow a controller (such as an **NEC uPD765**, **Intel 8272**, or Floptini's RP2350) to synchronize byte boundaries anywhere on a track without a separate clock wire, IBM System/34 MFM embeds **deliberate clock violations** (a `4T` gap where a clock bit is omitted) that can never occur in normal MFM data:

* **`0xA1` Sync Byte (`0x4489` raw):** Normal `0xA1` (`10100001`) encodes as `0x44A9`, but omitting the clock bit between bits 4 and 5 produces **`0x4489`**. Three consecutive `0x4489` words (`0xA1, 0xA1, 0xA1`) mark the start of every Sector ID header and Data field.
* **`0xC2` Index Sync (`0x5224` raw):** Three consecutive `0x5224` words followed by **`0xFC`** mark the **Index Address Mark (IAM)** immediately after the physical `~INDEX` hole.

---

## 3. NEC uPD765 Sector Header & Trailer Metadata (`mfm_track_report_t`)

Every IBM-compatible floppy sector consists of two separate records separated by **Gap 2** (`22` bytes of `0x4E`, giving the drive head time to switch from read to write without overwriting the sector header):

### 3.1 Sector ID Header (Communicates Sector Identity to the Controller)
1. **Sync:** `12 x 0x00` (VFO lock) + `3 x 0xA1` (`0x4489` missing-clock sync)
2. **IDAM (`0xFE`):** ID Address Mark
3. **CHRN Metadata (`4` bytes):**
   * **`C` (Cylinder):** Physical cylinder number (`0-79`)
   * **`H` (Head):** Side (`0` or `1`)
   * **`R` (Record / Sector ID):** 1-based sector number (`1-18` for HD, `1-9` for DD)
   * **`N` (Size Code):** Payload length = `128 * (2^N)` bytes (`N = 2` -> `512` bytes)
4. **ID Trailer (`2` bytes):** Big-endian **CRC-16-CCITT** (`poly 0x1021`, `init 0xFFFF`) computed over `[0xA1, 0xA1, 0xA1, 0xFE, C, H, R, N]`.

### 3.2 Sector Data Field & Trailer
1. **Sync:** `12 x 0x00` + `3 x 0xA1` (`0x4489`)
2. **DAM (`0xFB`) or DDAM (`0xF8`):** Data Address Mark (`0xFB` = normal sector, `0xF8` = Deleted Data Address Mark)
3. **Payload:** `512` bytes of user/filesystem data (for `N = 2`)
4. **Data Trailer (`2` bytes):** Big-endian **CRC-16-CCITT** computed over `[0xA1, 0xA1, 0xA1, 0xFB/0xF8, <512 data bytes>]`
5. **Gap 3 (`0x4E`):** Inter-sector write splice padding (`108` bytes for 1.44 MB HD, `80` bytes for 720 KB DD).

### 3.3 Diagnostic Metadata Table (`mfm_print_track_report`)
Calling `mfm_print_track_report()` over the USB CDC serial console outputs a complete table of every sector header and trailer discovered on the track—showing `C`, `H`, `R`, `N`, `DAM` vs. `DDAM`, and both the **read CRC** from disk and the **calculated CRC**—so you can inspect copy-protected disks, non-standard sector numbering, or weak sectors directly from `minicom`.

---

## 4. TinyUSB Composite (`CDC + MSC`) Files

| File | Purpose |
| :--- | :--- |
| **`CMakeLists.txt`** | Links `pico_stdlib`, `hardware_pio`, `hardware_dma`, `tinyusb_device`, and `tinyusb_board` while disabling default `pico_stdio_usb` so custom composite descriptors take over USB enumeration. |
| **`tusb_config.h`** | Enables `CFG_TUD_CDC = 1` and `CFG_TUD_MSC = 1` with `512`-byte MSC bulk buffers matching floppy sector size. |
| **`usb_descriptors.c`** | Defines an Interface Association Descriptor (**IAD**) exposing USB CDC ACM (Interfaces `0` & `1`, `/dev/ttyACM0`) and USB Mass Storage (Interface `2`, `/dev/sdX`) simultaneously over one USB cable. |
| **`main.c`** | Connects `tud_msc_read10_cb()` and `tud_msc_write10_cb()` to `track_cache_read()` / `track_cache_write()`, runs `track_cache_task()` for `500 ms` write-back coalescing, and serves diagnostic commands over CDC. |
| **`pio_flux.h` / `pio_flux.c` / `flux_io.pio`** | Captures and replays raw `80 ns` flux transition intervals via RP2350 PIO state machines and DMA synchronized to `~INDEX`. |
