# Floptini Design Decision: Multi-Track RAM Cache & LBA-to-CHS Translation

This document records the architectural rationale, memory budget, and key assumptions behind the **RP2350 RAM Track Cache (`track_cache.h` / `track_cache.c`)** used in Floptini's USB Mass Storage (MSC) bridge.

---

## 1. Problem Statement: Host Filesystem Access Patterns vs. Floppy Mechanics

When a modern operating system (Linux, Windows, or macOS) mounts a FAT12 volume over USB Mass Storage (`tud_msc`), it treats the drive as a random-access 512-byte block device. Writing even a single small file triggers a burst of non-sequential 512-byte sector writes across multiple regions of the disk:

1. **FAT1 (File Allocation Table 1):** Cylinder 0, Head 0
2. **FAT2 (Backup File Allocation Table):** Cylinder 0, Head 0
3. **Root Directory Entries:** Cylinder 0, Head 0 / Head 1
4. **Data Clusters:** Outer cylinders (e.g., Cylinders 1–79)

### Consequences Without Caching
If `tud_msc_write10_cb()` writes directly to the physical floppy disk on every USB `WRITE(10)` command:
* **Severe Latency:** Each 512-byte write incurs spindle spin-up (~500 ms), mechanical head stepping (3–12 ms/track + 15 ms settling time), rotational latency (up to 200 ms at 300 RPM), and full-track read-modify-write overhead.
* **Premature Media & Head Wear:** Updating 18 sectors on a single track sequentially would require 18 separate head-load/write passes instead of 1 pass.
* **USB SCSI Timeouts:** Extended mechanical seek/write stalls can trigger host USB Mass Storage command resets if unbuffered.

---

## 2. Solution: Write-Back Multi-Track LRU Cache in RP2350 SRAM

Because the **RP2350** provides **520 KB of on-chip SRAM**, Floptini can buffer entire physical tracks in RAM and coalesce burst writes before committing them to magnetic media.

### 2.1 Memory Budget & Sizing Assumptions
* **Standard 1.44 MB HD Track Size:** `18 sectors × 512 bytes = 9,216 bytes (9 KB)` per track (one side of one cylinder).
* **Cache Pool Allocation:** `16 slots × 9,216 bytes = 147,456 bytes (~144 KB)`.
* **Remaining RP2350 SRAM:** `~372 KB` remains available for dual-revolution PIO flux capture buffers, MFM encode/decode scratchpads, TinyUSB FIFOs, and dual-core stacks.

### 2.2 Operational Behavior
1. **Whole-Track Read-Ahead:** When the host reads any 512-byte sector, Floptini captures one full index-to-index revolution (`~200 ms` at 300 RPM) and decodes all sectors on that track into a cache slot. Subsequent sequential sector reads on that track are served immediately from SRAM at full USB 12 Mbps speed.
2. **Write-Back Coalescing (`FLUSH_DELAY_MS = 500 ms`):** Host writes update the cached track in SRAM, set `dirty = true`, and reset `last_dirty_ms`. Once host write bursts pause for `500 ms`, `track_cache_task()` writes the entire modified track back to the floppy in **one single spindle revolution**.
3. **Least Recently Used (LRU) Eviction:** When all 16 slots are occupied and a new track is requested, the slot with the oldest `last_access_ms` timestamp is selected. If that victim slot is `dirty`, it is flushed cleanly to disk before the new track is loaded.
4. **Disk Swap & Eject Safety:**
   * On SCSI `START STOP UNIT` eject (`tud_msc_start_stop_cb`), `track_cache_flush_all()` commits any pending dirty tracks before invalidating the cache.
   * When `~RDY-DC` (Disk Change, `GP16`) asserts, the cache must be invalidated immediately so stale sectors from a previous floppy are never served to the host.

---

## 3. LBA-to-CHS Translation Conventions

IBM PC-compatible floppy disks map 0-based **Logical Block Addresses (LBA)** to physical **Cylinder, Head, Sector (CHS)** coordinates using 1-based sector numbering (`1 .. sectors_per_track`):

* $	ext{Sector} = (	ext{LBA} mod 	ext{SPT}) + 1$
* $	ext{Head} = \lfloor 	ext{LBA} / 	ext{SPT} floor mod 	ext{Heads}$
* $	ext{Cylinder} = \lfloor 	ext{LBA} / (	ext{SPT} 	imes 	ext{Heads}) floor$

### Supported Standard Geometries

| Format | Cylinders | Heads | Sectors / Track (`SPT`) | Total Sectors (`LBA`) | Formatted Capacity |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **3.5" HD** | 80 | 2 | 18 | 2,880 | 1,440 KB (1.44 MB) |
| **3.5" DD** | 80 | 2 | 9 | 1,440 | 720 KB |
| **5.25" HD** | 80 | 2 | 15 | 2,400 | 1,200 KB (1.2 MB) |
| **5.25" DD** | 40 | 2 | 9 | 720 | 360 KB |

---

## 4. Key Engineering Assumptions & Caveats

1. **Power-Loss / Surprise Removal Window:** Because writes are held in SRAM for up to `500 ms` (`FLUSH_DELAY_MS`) before physical write-back, pulling the USB cable or ejecting the disk mid-transfer without unmounting can lose unwritten cache data. Lighting the **Activity LED (`GP17`)** whenever any cache slot has `dirty == true` gives the user a clear visual "Do Not Eject / Write Busy" indicator.
2. **Write-Protect Interlock (`~WPT`, `GP15`):** `tud_msc_is_writable_cb()` reports the physical write-protect notch state to the host OS, and `hw_write_physical_track()` must re-verify `~WPT` immediately before asserting `~WGATE` (`GP5`).
3. **Core 0 / Core 1 Thread Safety:** In the final dual-core architecture, **Core 0** owns `cache_pool` and TinyUSB callbacks, passing a single track buffer pointer and `(cyl, head)` command to **Core 1** via RP2350 hardware FIFOs or a mutex-protected command struct so Core 1 never races with USB writes.
