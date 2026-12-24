#!/usr/bin/env python3
"""
Floptini RP2350 Host-Side Raw Flux Capture, FM/MFM Decoder & .IMG/.IMD/.SCP Exporter
Requires: python3-serial, python3-numpy, python3-matplotlib
"""
import argparse
import datetime
import os
import struct
import time

TICK_NS = 80.0       # Floptini PIO tick = 80 ns
SCP_TICK_NS = 25.0   # SuperCard Pro tick = 25 ns



def crc16_ccitt(data: bytes, init: int = 0xFFFF) -> int:
    crc = init
    for b in data:
        crc ^= (b << 8)
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def quantize_to_bitcells(ticks_80ns, cell_ns: float):
    """Convert 80 ns flux transition intervals into binary bitcells (1=transition, 0=none)."""
    import numpy as np
    nominal = cell_ns / TICK_NS
    cell = nominal
    min_c, max_c = nominal * 0.875, nominal * 1.125
    bits = []
    for t in ticks_80ns:
        if t <= 0:
            continue
        cells = int(round(t / cell))
        cells = max(1, min(16, cells))
        if 2 <= cells <= 4:
            measured = t / cells
            cell += (measured - cell) * 0.125
            cell = max(min_c, min(max_c, cell))
        if cells > 1:
            bits.extend([0] * (cells - 1))
        bits.append(1)
    return np.array(bits, dtype=np.uint8)


def decode_mfm_track(ticks_80ns, rate_kbps: int):
    """
    Decode IBM System/34 MFM track (250, 300, or 500 kbps).
    Returns (imd_mode, sectors_list) where sectors_list has
    (sec_id, status, data_bytes, size_code, cyl, head).
    """
    import numpy as np
    cell_ns = 1_000_000.0 / (rate_kbps * 2.0)  # 1000 ns at 500k, 2000 ns at 250k
    bits = quantize_to_bitcells(ticks_80ns, cell_ns)
    n_bits = len(bits)
    if n_bits < 128:
        return None

    words = np.zeros(n_bits - 15, dtype=np.uint16)
    acc = 0
    for i in range(n_bits):
        acc = ((acc << 1) | int(bits[i])) & 0xFFFF
        if i >= 15:
            words[i - 15] = acc

    sync_positions = np.where(words == 0x4489)[0]
    a1_triplets = []
    sync_set = set(sync_positions.tolist())
    for p in sync_positions:
        if (p + 16) in sync_set and (p + 32) in sync_set:
            a1_triplets.append(int(p))

    if not a1_triplets:
        return None

    def read_mfm_byte(pos: int) -> int:
        val = 0
        for b in range(8):
            val = (val << 1) | int(bits[pos + b * 2 + 1])
        return val

    sectors = []
    active_hdr = None

    for p in a1_triplets:
        mark_pos = p + 48
        if mark_pos + 16 > n_bits:
            continue
        mark = read_mfm_byte(mark_pos)

        if mark == 0xFE and mark_pos + 7 * 16 <= n_bits:  # IDAM
            hdr = bytes([read_mfm_byte(mark_pos + i * 16) for i in range(5)])
            crc_read = (read_mfm_byte(mark_pos + 5 * 16) << 8) | read_mfm_byte(mark_pos + 6 * 16)
            crc_calc = crc16_ccitt(b"\xA1\xA1\xA1" + hdr)
            active_hdr = {
                "cyl": hdr[1],
                "head": hdr[2],
                "sec": hdr[3],
                "n": hdr[4],
                "id_ok": (crc_read == crc_calc),
            }
        elif mark in (0xFB, 0xF8) and active_hdr is not None:  # DAM / DDAM
            sz = 128 << (active_hdr["n"] & 0x07)
            if sz > 4096:
                sz = 512
            if mark_pos + (sz + 3) * 16 <= n_bits:
                payload = bytes([read_mfm_byte(mark_pos + (b + 1) * 16) for b in range(sz)])
                crc_read = (read_mfm_byte(mark_pos + (sz + 1) * 16) << 8) | read_mfm_byte(mark_pos + (sz + 2) * 16)
                crc_calc = crc16_ccitt(b"\xA1\xA1\xA1" + bytes([mark]) + payload)
                data_ok = (crc_read == crc_calc) and active_hdr["id_ok"]
                deleted = (mark == 0xF8)

                if data_ok:
                    status = 0x03 if deleted else 0x01
                else:
                    status = 0x07 if deleted else 0x05

                sectors.append((
                    active_hdr["sec"],
                    status,
                    payload,
                    active_hdr["n"],
                    active_hdr["cyl"],
                    active_hdr["head"],
                ))
                active_hdr = None

    if not sectors:
        return None

    imd_mode = {500: 3, 300: 4, 250: 5}.get(rate_kbps, 5)
    return imd_mode, sectors



def decode_fm_track(ticks_80ns, rate_kbps: int):
    """
    Decode IBM 3740 Single-Density FM track (125, 150, or 250 kbps).
    FM uses 2 bitcells per data bit: [Clock=1][Data=0/1],
    with missing clocks on IDAM (0xF57E), DAM (0xF56F), and DDAM (0xF56A).
    """
    import numpy as np
    cell_ns = 1_000_000.0 / (rate_kbps * 2.0)  # 4000 ns at 125k, 2000 ns at 250k
    bits = quantize_to_bitcells(ticks_80ns, cell_ns)
    n_bits = len(bits)
    if n_bits < 128:
        return None

    words = np.zeros(n_bits - 15, dtype=np.uint16)
    acc = 0
    for i in range(n_bits):
        acc = ((acc << 1) | int(bits[i])) & 0xFFFF
        if i >= 15:
            words[i - 15] = acc

    idam_positions = np.where(words == 0xF57E)[0]
    if len(idam_positions) == 0:
        return None

    def read_fm_byte(pos: int) -> int:
        val = 0
        for b in range(8):
            val = (val << 1) | int(bits[pos + b * 2 + 1])
        return val

    events = []
    for p in idam_positions:
        events.append((int(p), "IDAM"))
    for mark_word, label in ((0xF56F, "DAM"), (0xF56A, "DDAM")):
        for p in np.where(words == mark_word)[0]:
            events.append((int(p), label))
    events.sort(key=lambda x: x[0])

    sectors = []
    active_hdr = None
    for pos, kind in events:
        if kind == "IDAM" and pos + 7 * 16 <= n_bits:
            hdr = bytes([read_fm_byte(pos + i * 16) for i in range(5)])
            crc_read = (read_fm_byte(pos + 5 * 16) << 8) | read_fm_byte(pos + 6 * 16)
            crc_calc = crc16_ccitt(hdr)
            active_hdr = {
                "cyl": hdr[1],
                "head": hdr[2],
                "sec": hdr[3],
                "n": hdr[4],
                "id_ok": (crc_read == crc_calc),
            }
        elif kind in ("DAM", "DDAM") and active_hdr is not None:
            sz = 128 << (active_hdr["n"] & 0x07)
            if sz > 4096:
                sz = 128
            if pos + (sz + 3) * 16 <= n_bits:
                mark_byte = read_fm_byte(pos)
                payload = bytes([read_fm_byte(pos + (b + 1) * 16) for b in range(sz)])
                crc_read = (read_fm_byte(pos + (sz + 1) * 16) << 8) | read_fm_byte(pos + (sz + 2) * 16)
                crc_calc = crc16_ccitt(bytes([mark_byte]) + payload)
                data_ok = (crc_read == crc_calc) and active_hdr["id_ok"]
                deleted = (kind == "DDAM")
                status = (0x03 if deleted else 0x01) if data_ok else (0x07 if deleted else 0x05)
                sectors.append((
                    active_hdr["sec"],
                    status,
                    payload,
                    active_hdr["n"],
                    active_hdr["cyl"],
                    active_hdr["head"],
                ))
                active_hdr = None

    if not sectors:
        return None

    imd_mode = {250: 0, 150: 1, 125: 2}.get(rate_kbps, 2)
    return imd_mode, sectors


def auto_decode_track(ticks_80ns):
    """Try MFM (500/300/250 kbps) and FM (250/150/125 kbps), returning the best match."""
    candidates = [
        ("MFM-500", lambda: decode_mfm_track(ticks_80ns, 500)),
        ("MFM-300", lambda: decode_mfm_track(ticks_80ns, 300)),
        ("MFM-250", lambda: decode_mfm_track(ticks_80ns, 250)),
        ("FM-250",  lambda: decode_fm_track(ticks_80ns, 250)),
        ("FM-150",  lambda: decode_fm_track(ticks_80ns, 150)),
        ("FM-125",  lambda: decode_fm_track(ticks_80ns, 125)),
    ]
    best = None
    best_score = (-1, -1)
    for label, fn in candidates:
        res = fn()
        if res is not None:
            mode, sectors = res
            good = sum(1 for s in sectors if s[1] in (0x01, 0x03))
            score = (good, len(sectors))
            if score > best_score:
                best_score = score
                best = (label, mode, sectors)
    return best


class FloptiniSerial:
    def __init__(self, port="/dev/ttyACM0"):
        import serial
        self.ser = serial.Serial(port, 115200, timeout=5)
        time.sleep(0.1)
        self.ser.reset_input_buffer()

    def close(self):
        self.ser.close()

    def send_cmd(self, ch: bytes):
        self.ser.write(ch)
        self.ser.flush()
        time.sleep(0.05)
        self.ser.reset_input_buffer()

    def capture_flux(self, hard_sector: bool = False):
        import numpy as np
        self.ser.reset_input_buffer()
        self.ser.write(b"X" if hard_sector else b"x")
        self.ser.flush()
        hdr = self.ser.read(8)
        if len(hdr) < 8 or hdr[:4] != b"FLUX":
            raise RuntimeError(f"Invalid FLUX header: {hdr!r}")
        count = struct.unpack("<I", hdr[4:8])[0]
        raw = self.ser.read(count * 4)
        if len(raw) != count * 4:
            raise RuntimeError(f"Short read: expected {count * 4}, got {len(raw)}")
        return np.frombuffer(raw, dtype="<u4")


def capture_and_decode_track(
    dev: FloptiniSerial,
    max_attempts: int = 3,
    expected_sectors: int = None,
    hard_sector: bool = False,
):
    """
    Capture and decode an IBM FM/MFM track, automatically re-reading up to
    `max_attempts` times if any sector fails CRC-16 or is missing, merging
    good sectors across attempts.
    Returns (ticks, decoded_tuple_or_None, attempts_used).
    """
    best_ticks = None
    best_label = None
    best_mode = None
    sector_order = []
    merged_sectors = {}  # sec_id -> sector tuple

    for attempt in range(1, max(1, max_attempts) + 1):
        ticks = dev.capture_flux(hard_sector=hard_sector)
        if best_ticks is None:
            best_ticks = ticks

        res = auto_decode_track(ticks)
        if res is None:
            continue

        label, mode, sectors = res
        if best_label is None:
            best_label, best_mode = label, mode

        for sec in sectors:
            sec_id, status = sec[0], sec[1]
            if sec_id not in merged_sectors:
                sector_order.append(sec_id)
                merged_sectors[sec_id] = sec
            elif status in (0x01, 0x03) and merged_sectors[sec_id][1] not in (0x01, 0x03):
                # Upgrade previously bad CRC sector with clean read
                merged_sectors[sec_id] = sec
                best_ticks = ticks

        total_found = len(merged_sectors)
        good_count = sum(1 for s in merged_sectors.values() if s[1] in (0x01, 0x03))
        target_count = expected_sectors if expected_sectors is not None else total_found

        if total_found >= target_count and good_count == total_found and total_found > 0:
            ordered = [merged_sectors[sid] for sid in sector_order]
            return best_ticks, (best_label, best_mode, ordered), attempt

    if not merged_sectors:
        return best_ticks, None, max(1, max_attempts)

    ordered = [merged_sectors[sid] for sid in sector_order]
    return best_ticks, (best_label, best_mode, ordered), max(1, max_attempts)


def read_imd_file(filename: str, fill_byte: int = 0xE5):
    """
    Parse a Dave Dunfield ImageDisk (.IMD) file into the internal track list
    used by write_img_file(). Returns (tracks, inferred_cyls, inferred_heads).
    """
    with open(filename, "rb") as f:
        raw = f.read()

    eof_idx = raw.find(b"\x1a")
    if eof_idx == -1:
        raise ValueError(f"{filename} is not a valid ImageDisk (.IMD) file (missing 0x1A header terminator).")

    comment = raw[:eof_idx].decode("ascii", errors="replace").strip()
    if comment:
        print(f"IMD Header: {comment.splitlines()[0]}")

    pos = eof_idx + 1
    n_bytes = len(raw)
    tracks = []
    max_cyl = 0
    max_head = 0

    while pos + 5 <= n_bytes:
        mode = raw[pos]
        cyl = raw[pos + 1]
        head_byte = raw[pos + 2]
        nsec = raw[pos + 3]
        sz_code = raw[pos + 4]
        pos += 5

        head = head_byte & 0x3F
        has_cyl_map = bool(head_byte & 0x80)
        has_head_map = bool(head_byte & 0x40)
        sec_size = 128 << (sz_code & 0x07)

        if pos + nsec > n_bytes:
            raise ValueError(f"Truncated sector numbering map at Cyl {cyl} Head {head}.")
        sec_ids = list(raw[pos : pos + nsec])
        pos += nsec

        if has_cyl_map:
            if pos + nsec > n_bytes:
                raise ValueError(f"Truncated cylinder map at Cyl {cyl} Head {head}.")
            sec_cyls = list(raw[pos : pos + nsec])
            pos += nsec
        else:
            sec_cyls = [cyl] * nsec

        if has_head_map:
            if pos + nsec > n_bytes:
                raise ValueError(f"Truncated head map at Cyl {cyl} Head {head}.")
            sec_heads = list(raw[pos : pos + nsec])
            pos += nsec
        else:
            sec_heads = [head] * nsec

        sectors = []
        for idx in range(nsec):
            if pos >= n_bytes:
                raise ValueError(f"Unexpected EOF in sector data at Cyl {cyl} Head {head} Sec {sec_ids[idx]}.")
            rec_type = raw[pos]
            pos += 1

            if rec_type == 0x00:
                status = 0x00
                payload = bytes([fill_byte]) * sec_size
            elif rec_type in (0x01, 0x03, 0x05, 0x07):
                if pos + sec_size > n_bytes:
                    raise ValueError(f"Truncated raw sector at Cyl {cyl} Head {head} Sec {sec_ids[idx]}.")
                status = rec_type
                payload = raw[pos : pos + sec_size]
                pos += sec_size
            elif rec_type in (0x02, 0x04, 0x06, 0x08):
                if pos >= n_bytes:
                    raise ValueError(f"Truncated compressed sector at Cyl {cyl} Head {head} Sec {sec_ids[idx]}.")
                status = rec_type - 1
                payload = bytes([raw[pos]]) * sec_size
                pos += 1
            else:
                raise ValueError(f"Unknown IMD sector record type 0x{rec_type:02X} at Cyl {cyl} Head {head}.")

            sectors.append((sec_ids[idx], status, payload, sz_code, sec_cyls[idx], sec_heads[idx]))

        max_cyl = max(max_cyl, cyl)
        max_head = max(max_head, head)
        tracks.append({
            "mode": mode,
            "cyl": cyl,
            "head": head,
            "sec_size_code": sz_code,
            "sectors": sectors,
        })

    if not tracks:
        raise ValueError(f"No tracks decoded from {filename}.")

    return tracks, max_cyl + 1, max_head + 1


def write_img_file(filename: str, tracks: list, cylinders: int, heads: int, fill_byte: int = 0xE5):
    """
    Write decoded tracks to a raw mountable floppy sector image (.IMG).
    Orders sectors strictly by Cylinder -> Head -> Sector ID (1..N) so
    interleaved disks mount cleanly as standard block devices on Linux.
    """
    if not tracks:
        print("No decoded tracks available to write .IMG file.")
        return

    sample_trk = tracks[0]
    sec_size = 128 << (sample_trk["sec_size_code"] & 0x07)
    max_sec_id = max(
        (s[0] for trk in tracks for s in trk["sectors"]),
        default=len(sample_trk["sectors"]),
    )
    min_sec_id = min(
        (s[0] for trk in tracks for s in trk["sectors"]),
        default=1,
    )
    first_sec = 0 if min_sec_id == 0 else 1
    sectors_per_track = (max_sec_id - first_sec) + 1

    track_lookup = {}
    for trk in tracks:
        sec_map = {}
        for sec_id, status, data, _, _, _ in trk["sectors"]:
            if sec_id not in sec_map or status in (0x01, 0x03):
                sec_map[sec_id] = (status, data)
        track_lookup[(trk["cyl"], trk["head"])] = sec_map

    bad_or_missing = 0
    filler = bytes([fill_byte]) * sec_size

    with open(filename, "wb") as f:
        for cyl in range(cylinders):
            for head in range(heads):
                sec_map = track_lookup.get((cyl, head), {})
                for sec_id in range(first_sec, first_sec + sectors_per_track):
                    entry = sec_map.get(sec_id)
                    if entry is not None:
                        status, data = entry
                        if status not in (0x01, 0x03):
                            bad_or_missing += 1
                        if len(data) == sec_size:
                            f.write(data)
                        else:
                            f.write((data + filler)[:sec_size])
                    else:
                        bad_or_missing += 1
                        f.write(filler)

    total_bytes = cylinders * heads * sectors_per_track * sec_size
    print(
        f"\nSaved raw disk image: {filename} "
        f"({cylinders}x{heads}x{sectors_per_track} @ {sec_size}B = {total_bytes // 1024} KB"
        + (f", {bad_or_missing} bad/missing sectors padded" if bad_or_missing else "")
        + ")"
    )


def write_imd_file(filename: str, tracks: list, comment: str):
    """Write decoded tracks to Dave Dunfield ImageDisk (.IMD) format."""
    now = datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    header = f"IMD 1.18: {now}\r\n{comment}\r\n\x1a".encode("ascii")

    with open(filename, "wb") as f:
        f.write(header)
        for trk in tracks:
            nsec = len(trk["sectors"])
            f.write(bytes([trk["mode"], trk["cyl"], trk["head"], nsec, trk["sec_size_code"]]))
            f.write(bytes([s[0] for s in trk["sectors"]]))
            for sec_id, status, data, _, _, _ in trk["sectors"]:
                if status == 0x00:
                    f.write(b"\x00")
                elif len(set(data)) == 1:
                    f.write(bytes([0x02, data[0]]))
                else:
                    f.write(bytes([status]))
                    f.write(data)
    print(f"Saved ImageDisk archive: {filename} ({len(tracks)} tracks)")


def export_scp(filename: str, track_map: dict, total_tracks: int):
    """Export multi-track dictionary {(cyl, head): ticks_80ns} to SuperCard Pro .SCP format."""
    import numpy as np
    header = bytearray(0x10 + 168 * 4)
    header[0:3] = b"SCP"
    header[3] = 0x19        # Version 2.5
    header[4] = 0x04        # Disk type: Other / Generic
    header[5] = 1           # 1 revolution per track
    header[6] = 0           # Start track 0
    header[7] = total_tracks - 1
    header[8] = 0x01        # Flags: Index-cued
    header[9] = 0x00        # 16-bit cell width
    header[10] = 0x00       # Both heads
    header[11] = 0x00       # 25 ns resolution

    body = bytearray()
    for trk_idx in range(total_tracks):
        cyl = trk_idx // 2
        head = trk_idx % 2
        if (cyl, head) not in track_map:
            continue
        ticks_80ns = track_map[(cyl, head)]
        scp_ticks = np.clip(np.round(ticks_80ns * (TICK_NS / SCP_TICK_NS)), 1, 65535).astype(">u2")
        index_time = int(np.sum(scp_ticks))

        offset = len(header) + len(body)
        struct.pack_into("<I", header, 0x10 + trk_idx * 4, offset)

        trk_hdr = bytearray(16)
        trk_hdr[0:3] = b"TRK"
        trk_hdr[3] = trk_idx
        struct.pack_into("<III", trk_hdr, 4, index_time, len(scp_ticks), 16)
        body.extend(trk_hdr)
        body.extend(scp_ticks.tobytes())

    checksum = (sum(header[0x10:]) + sum(body)) & 0xFFFFFFFF
    struct.pack_into("<I", header, 0x0C, checksum)

    with open(filename, "wb") as f:
        f.write(header)
        f.write(body)
    print(f"Saved SuperCard Pro archive: {filename} ({len(track_map)} tracks)")


def main():
    ap = argparse.ArgumentParser(description="Floptini Multi-Track Disk Imager (.IMG, .IMD & .SCP)")
    ap.add_argument("-p", "--port", default="/dev/ttyACM0", help="Serial port (default: /dev/ttyACM0)")
    ap.add_argument("-c", "--cylinders", type=int, default=None, help="Number of cylinders (default: 80 for capture, auto for --imd-to-img)")
    ap.add_argument("--heads", type=int, default=None, choices=[1, 2], help="Number of heads (default: 2 for capture, auto for --imd-to-img)")
    ap.add_argument("--retries", type=int, default=3, help="Max read attempts per track on bad CRC (default: 3)")
    ap.add_argument("--hard-sector", action="store_true", help="210 ms timed capture (North Star / Vector Graphic)")
    ap.add_argument("--img", help="Output mountable raw sector image (.IMG) filename")
    ap.add_argument("--imd", help="Output Dave Dunfield ImageDisk (.IMD) filename")
    ap.add_argument("--imd-to-img", metavar="INPUT_IMD", help="Convert an existing .IMD file directly to .IMG without hardware")
    ap.add_argument("--scp", help="Output SuperCard Pro (.SCP) raw flux filename")
    ap.add_argument("--single-track", action="store_true", help="Capture current track only and plot histogram")
    ap.add_argument("--nsi", help="Output North Star 10-hard-sector image (.NSI)")
    ap.add_argument("--vgi", help="Output Vector Graphic 16-hard-sector image (.VGI)")

    args = ap.parse_args()

    if args.imd_to_img:
        tracks, inferred_cyls, inferred_heads = read_imd_file(args.imd_to_img)
        cyls = args.cylinders if args.cylinders is not None else inferred_cyls
        heads = args.heads if args.heads is not None else inferred_heads
        out_img = args.img if args.img else os.path.splitext(args.imd_to_img)[0] + ".img"
        write_img_file(out_img, tracks, cyls, heads)
        return

    cylinders = args.cylinders if args.cylinders is not None else 80
    heads = args.heads if args.heads is not None else 2

    import numpy as np
    from hard_sector_decoders import capture_and_decode_hard_sector_track, write_raw_sector_image
    dev = FloptiniSerial(args.port)
    try:
        if args.single_track:
            import matplotlib.pyplot as plt
            ticks = dev.capture_flux(hard_sector=args.hard_sector)
            print(f"Captured {len(ticks)} transitions ({np.sum(ticks) * TICK_NS / 1e6:.2f} ms)")
            res = auto_decode_track(ticks)
            if res:
                label, mode, secs = res
                print(f"Auto-Detected: {label} | Sectors: {len(secs)}")
            us = (ticks * TICK_NS) / 1000.0
            plt.hist(us[us <= 14.0], bins=160, range=(1.0, 12.0), edgecolor="black")
            plt.title("Floptini Single-Track Flux Histogram")
            plt.xlabel("Pulse Interval (us)")
            plt.ylabel("Count")
            plt.show()
            return

        dev.send_cmd(b"0")  # Recalibrate to Cylinder 0
        decoded_tracks = []
        raw_hard_tracks = []
        scp_map = {}
        expected_secs = None

        for cyl in range(cylinders):
            if cyl > 0:
                dev.send_cmd(b"+")
            for head in range(heads):
                if head == 1:
                    dev.send_cmd(b"h")

                if args.nsi or args.vgi:
                    hs_mode = "nsi" if args.nsi else "vgi"
                    hs_label = "NORTH STAR" if args.nsi else "VECTOR GRAPHIC"
                    hs_total = 10 if args.nsi else 16
                    ticks, hs_res, attempts = capture_and_decode_hard_sector_track(
                        dev,
                        mode=hs_mode,
                        expected_cyl=cyl,
                        max_attempts=args.retries,
                        hard_sector=True,
                    )
                    scp_map[(cyl, head)] = ticks
                    if hs_res:
                        label, secs = hs_res
                        retry_note = f" [recovered in {attempts} reads]" if attempts > 1 else ""
                        print(f"Cyl {cyl:02d} Head {head}: {label} ({hs_total} hard sectors){retry_note}")
                        raw_hard_tracks.append(secs)
                    else:
                        print(f"Cyl {cyl:02d} Head {head}: NO {hs_label} SYNC ({len(ticks)} transitions)")
                else:
                    ticks, decoded, attempts = capture_and_decode_track(
                        dev,
                        max_attempts=args.retries,
                        expected_sectors=expected_secs,
                        hard_sector=args.hard_sector,
                    )
                    scp_map[(cyl, head)] = ticks
                    if decoded:
                        label, mode, sectors = decoded
                        good = sum(1 for s in sectors if s[1] in (0x01, 0x03))
                        sz_code = sectors[0][3]
                        if expected_secs is None and good == len(sectors):
                            expected_secs = len(sectors)
                        retry_note = f" [recovered in {attempts} reads]" if attempts > 1 else ""
                        print(
                            f"Cyl {cyl:02d} Head {head}: {label:7s} | "
                            f"{good}/{len(sectors)} sectors OK (N={sz_code}){retry_note}"
                        )
                        decoded_tracks.append({
                            "mode": mode,
                            "cyl": cyl,
                            "head": head,
                            "sec_size_code": sz_code,
                            "sectors": sectors,
                        })
                    else:
                        print(f"Cyl {cyl:02d} Head {head}: UNFORMATTED / NON-IBM ({len(ticks)} transitions)")

                if head == 1:
                    dev.send_cmd(b"h")  # Return head select to Side 0 before next step

        if args.img and decoded_tracks:
            write_img_file(args.img, decoded_tracks, cylinders, heads)
        if args.imd and decoded_tracks:
            write_imd_file(args.imd, decoded_tracks, f"Floptini RP2350 Capture ({cylinders} cyl, {heads} head)")
        if args.nsi and raw_hard_tracks:
            write_raw_sector_image(args.nsi, raw_hard_tracks)
        if args.vgi and raw_hard_tracks:
            write_raw_sector_image(args.vgi, raw_hard_tracks)
        if args.scp and scp_map:
            export_scp(args.scp, scp_map, cylinders * heads)

    finally:
        dev.close()


if __name__ == "__main__":
    main()
