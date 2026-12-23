# Floptini RP2350 Firmware Architecture Guide: PIO Flux Capture, Host Analysis & TinyUSB Mass Storage

This document outlines the next-stage firmware roadmap for **Floptini** (USB-to-Shugart Minidrive interface on the **Raspberry Pi Pico 2 / RP2350**) once initial hardware bring-up is complete.

---

## 1. RP2350 PIO State Machine: Raw `~RDATA` Flux Capture

On Floptini, `~RDATA` arrives on **`GP2`** and `~INDEX` arrives on **`GP4`**. Both inputs pass through inverting Schmitt triggers on the PCB, so an active low pulse on the Shugart bus reads as **`1` (HIGH)** at the RP2350 GPIO pin.

### 1.1 Timing & Clock Math

* **RP2350 System Clock:** `150 MHz` (`6.67 ns` per cycle)
* **Target PIO Clock:** Divide by `6.0` → **`25 MHz` (`40 ns` per instruction cycle)**
* **2-Cycle Loop Resolution:** `80 ns` per tick
* **Expected MFM Pulse Intervals at `80 ns` Resolution:**
  * **1.44 MB HD (500 kbps):** `2 µs` (`25` ticks), `3 µs` (`37–38` ticks), `4 µs` (`50` ticks)
  * **720 KB DD (250 kbps):** `4 µs` (`50` ticks), `6 µs` (`75` ticks), `8 µs` (`100` ticks)

### 1.2 Notional PIO Program (`flux_capture.pio`)

```pio
.program flux_capture

; Pin assignments:
;   IN pin 0 = GP2 (~RDATA, active-HIGH at Pico after inverter)
;   JMP pin  = GP4 (~INDEX, active-HIGH at Pico after inverter)
;
; Clock divider = 6.0 at 150 MHz -> 25 MHz (40 ns per instruction cycle)
; Loop resolution = 2 cycles = 80 ns per count.

.wrap_target
public start:
    wait 0 pin 1        ; Ensure ~INDEX (GP4) is low first
    wait 1 pin 1        ; Trigger capture on leading edge of ~INDEX

capture_loop:
    mov x, ~null        ; Load X = 0xFFFFFFFF (countdown timer)

wait_rdata_high:
    jmp pin, check_done ; Optional: check if second ~INDEX arrived (1 revolution)
    jmp pin_is_low      ; Jump if ~RDATA is still 0
    jmp edge_detected   ; ~RDATA went 1 -> pulse arrived!

pin_is_low:
    jmp x-- wait_rdata_high ; Decrement X (2 cycles total per loop = 80 ns)

edge_detected:
    mov isr, ~x         ; Invert countdown to get elapsed 80 ns ticks
    push noblock        ; Push 32-bit tick count to RX FIFO for DMA
    wait 0 pin 0        ; Wait for ~RDATA pulse (~150-500 ns wide) to return to 0
    jmp capture_loop

check_done:
    jmp pin_is_low
.wrap
```

### 1.3 C / DMA Integration Notes (`pico-sdk`)

* **SRAM Buffer Capacity:** The RP2350 provides **520 KB of SRAM**, which easily holds **2 full disk revolutions** of raw 32-bit transition intervals (~45,000–90,000 transitions = ~180–360 KB) in a single non-blocking DMA transfer.
* **Index Synchronization:** Attach a hardware GPIO IRQ on `GP4` (`GPIO_IRQ_EDGE_RISE`) to start the PIO state machine and DMA channel on the first `~INDEX` rising edge and halt DMA cleanly on the second `~INDEX` rising edge (`1` complete revolution).

---

## 2. Host-Side Python Script: Flux Timing Inspector & Histogram Plotter

Once the RP2350 streams a captured `uint32_t` tick array over USB CDC (`/dev/ttyACM0`), `inspect_flux.py` converts tick counts into microseconds, computes spindle RPM, saves the raw binary dump, and plots the MFM flux interval histogram.

### 2.1 Host Dependencies (Debian 13)

```bash
sudo apt install -y python3-serial python3-numpy python3-matplotlib
```

### 2.2 `inspect_flux.py`

```python
#!/usr/bin/env python3
import struct
import sys
import numpy as np
import serial
import matplotlib.pyplot as plt

PORT = "/dev/ttyACM0"
BAUD = 115200
TICK_NS = 80.0  # 2 PIO cycles at 25 MHz = 80 ns per count


def capture_track(port=PORT):
    with serial.Serial(port, BAUD, timeout=5) as ser:
        ser.reset_input_buffer()
        # Send notional 'f' (Flux Dump) command to Floptini monitor
        ser.write(b"f")

        # Read 4-byte magic header "FLUX" + uint32 sample count
        header = ser.read(8)
        if len(header) < 8 or header[:4] != b"FLUX":
            raise RuntimeError(f"Invalid header received: {header!r}")

        count = struct.unpack("<I", header[4:8])[0]
        print(f"Receiving {count} flux transitions ({count * 4} bytes)...")

        raw = ser.read(count * 4)
        if len(raw) != count * 4:
            raise RuntimeError(f"Short read: expected {count * 4}, got {len(raw)}")

        ticks = np.frombuffer(raw, dtype="<u4")
        return ticks


def analyze_and_plot(ticks):
    us = (ticks * TICK_NS) / 1000.0
    total_ms = np.sum(us) / 1000.0

    print(f"Transitions captured : {len(us)}")
    print(f"Track rotation time  : {total_ms:.2f} ms ({60000.0 / total_ms:.1f} RPM)")
    print(f"Min / Median / Max   : {np.min(us):.2f} us / {np.median(us):.2f} us / {np.max(us):.2f} us")

    # Filter out long unformatted gaps (> 12 us) for peak histogram
    valid = us[us <= 12.0]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 7))

    # 1. Pulse Interval Histogram (shows 2/3/4 us HD or 4/6/8 us DD peaks)
    ax1.hist(valid, bins=150, range=(1.0, 10.0), color="#1f77b4", edgecolor="black", alpha=0.8)
    ax1.set_title("Floptini MFM/FM Flux Interval Histogram")
    ax1.set_xlabel("Pulse Interval (µs)")
    ax1.set_ylabel("Transition Count")
    ax1.grid(True, alpha=0.3)

    # 2. Scatter plot across track position (reveals sector headers & gaps)
    idx = np.arange(len(valid))
    ax2.scatter(idx[::4], valid[::4], s=1, alpha=0.5, color="#2ca02c")
    ax2.set_title("Flux Intervals Across Track Revolution (Subsampled 4:1)")
    ax2.set_xlabel("Transition Index")
    ax2.set_ylabel("Interval (µs)")
    ax2.set_ylim(1.0, 10.0)
    ax2.grid(True, alpha=0.3)

    plt.tight_layout()
    plt.show()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        ticks = np.fromfile(sys.argv[1], dtype="<u4")
    else:
        ticks = capture_track()
        ticks.tofile("track_capture.bin")
        print("Saved raw capture to track_capture.bin")

    analyze_and_plot(ticks)
```

---

## 3. TinyUSB Mass Storage (MSC) Integration Options on RP2350

Because `pico-sdk` includes **TinyUSB** natively, there are three architectural approaches for connecting Floptini to a host computer:

| Architecture Option | How It Works | Pros | Cons / Caveats |
| :--- | :--- | :--- | :--- |
| **1. Pure USB Mass Storage (`tud_msc`)** | RP2350 presents a standard `512 B/sector` block device (`1440` or `2880` sectors) and translates LBA reads/writes to `(Cylinder, Head, Sector)`. | Plug-and-play on Linux, Windows, and macOS (`mount`, `dd`, `mkfs.vfat`, `mtools`) with zero host software. | No USB serial debug console; random FAT writes cause excessive seeks unless cached; limited to standard 512-byte sector formats. |
| **2. Composite USB Device (`CDC + MSC`)** *(Recommended)* | TinyUSB exposes **both** a Mass Storage block device (`/dev/sda`) **and** a USB CDC serial console (`/dev/ttyACM0`) simultaneously over one USB cable. | Mount standard FAT12 disks as a drive **while** viewing seek/CRC diagnostics or running raw commands over `/dev/ttyACM0`. | Requires custom `usb_descriptors.c` and `tusb_config.h` rather than default `pico_stdio_usb` descriptors. |
| **3. Flux-Stream Protocol (`CDC` or Vendor Bulk)** | RP2350 streams raw PIO flux buffers over USB to host software (similar to Greaseweazle or FluxEngine). | Preserves copy-protected, non-PC, CP/M, Apple, Amiga, and FM disks; simpler firmware without on-chip MFM encoding. | Does not appear as a native drag-and-drop USB drive in the OS file manager without host tools. |

### 3.1 Key Engineering Notes for Composite `CDC + MSC` on RP2350

1. **Full-Track RAM Cache:** A full 1.44 MB HD track (`18 sectors × 512 bytes`) is only **`9,216 bytes` (`9 KB`)**. With **520 KB of SRAM** on the RP2350, firmware can cache multiple tracks in RAM, coalesce host sector writes with a short dirty-flush timer (~500 ms), and write an entire track in one spindle revolution.
2. **Media Change Handling (`tud_msc_test_unit_ready_cb`):** Poll `PIN_DSKCHG` (`GP16`). When a disk is ejected (`~RDY-DC` active), report `SCSI_SENSE_NOT_READY` (`Medium not present`) so the host OS refreshes the block device cleanly on disk swaps.
3. **Write-Protect Reporting (`tud_msc_is_writable_cb`):** Return `!get_shugart_in(PIN_WPT)` (`GP15`) so sliding the floppy write-protect tab makes the USB volume read-only.
4. **Dual-Core Partitioning:**
   * **Core 0:** Runs `tud_task()`, USB CDC CLI, LBA-to-CHS translation, and the RAM track cache.
   * **Core 1:** Dedicated hard real-time floppy controller driving PIO flux capture/generation, MFM bit decoding/encoding, CRC-16 (`0x1021`) checks, and stepper timing without USB interrupt jitter.
