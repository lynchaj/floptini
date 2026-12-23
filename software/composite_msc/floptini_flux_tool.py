#!/usr/bin/env python3
"""
Floptini RP2350 Host-Side Raw Flux Capture, FM/MFM Decoder & .IMD/.SCP Exporter
Requires: python3-serial, python3-numpy, python3-matplotlib
"""
import argparse
import datetime
import struct
import time
import numpy as np
import serial
import matplotlib.pyplot as plt

TICK_NS = 80.0       # Floptini PIO tick = 80 ns
SCP_TICK_NS = 25.0   # SuperCard Pro tick = 25 ns

from hard_sector_decoders import (
    decode_northstar_track,
    decode_vector_graphic_track,
    write_raw_sector_image,
)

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


def quantize_to_bitcells(ticks_80ns: np.ndarray, cell_ns: float) -> np.ndarray:
    """Convert 80 ns flux transition intervals into binary bitcells (1=transition, 0=none)."""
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


def decode_mfm_track(ticks_80ns: np.ndarray, rate_kbps: int):
    """
    Decode IBM System/34 MFM track (250, 300, or 500 kbps).
    Returns (imd_mode, sectors_list) where sectors_list has
    (sec_id, status, data_bytes, size_code, cyl, head).
    """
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


def decode_fm_track(ticks_80ns: np.ndarray, rate_kbps: int):
    """
    Decode IBM 3740 Single-Density FM track (125, 150, or 250 kbps).
    FM uses 2 bitcells per data bit: [Clock=1][Data=0/1],
    with missing clocks on IDAM (0xF57E), DAM (0xF56F), and DDAM (0xF56A).
    """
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

def auto_decode_track(ticks_80ns: np.ndarray):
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

    def capture_flux(self, hard_sector: bool = False) -> np.ndarray:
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
    print(f"\nSaved ImageDisk archive: {filename} ({len(tracks)} tracks)")


def export_scp(filename: str, track_map: dict, total_tracks: int):
    """Export multi-track dictionary {(cyl, head): ticks_80ns} to SuperCard Pro .SCP format."""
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
    ap = argparse.ArgumentParser(description="Floptini Multi-Track Disk Imager (.IMD & .SCP)")
    ap.add_argument("-p", "--port", default="/dev/ttyACM0", help="Serial port (default: /dev/ttyACM0)")
    ap.add_argument("-c", "--cylinders", type=int, default=80, help="Number of cylinders (40 or 80)")
    ap.add_argument("--heads", type=int, default=2, choices=[1, 2], help="Number of heads (1 or 2)")
    ap.add_argument("--hard-sector", action="store_true", help="210 ms timed capture (North Star / Vector Graphic)")
    ap.add_argument("--imd", help="Output Dave Dunfield ImageDisk (.IMD) filename")
    ap.add_argument("--scp", help="Output SuperCard Pro (.SCP) raw flux filename")
    ap.add_argument("--single-track", action="store_true", help="Capture current track only and plot histogram")
    ap.add_argument("--nsi", help="Output North Star 10-hard-sector image (.NSI)")
    ap.add_argument("--vgi", help="Output Vector Graphic 16-hard-sector image (.VGI)")

    args = ap.parse_args()

    dev = FloptiniSerial(args.port)
    try:
        if args.single_track:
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
        imd_tracks = []
        raw_hard_tracks = []
        scp_map = {}

        for cyl in range(args.cylinders):
            if cyl > 0:
                dev.send_cmd(b"+")
            for head in range(args.heads):
                if head == 1:
                    dev.send_cmd(b"h")

                ticks = dev.capture_flux(hard_sector=args.hard_sector)
                scp_map[(cyl, head)] = ticks

                if args.nsi:
                    ns_res = decode_northstar_track(ticks)
                    if ns_res:
                        label, secs = ns_res
                        print(f"Cyl {cyl:02d} Head {head}: {label} (10 hard sectors)")
                        raw_hard_tracks.append(secs)
                    else:
                        print(f"Cyl {cyl:02d} Head {head}: NO NORTH STAR SYNC ({len(ticks)} transitions)")
                elif args.vgi:
                    vg_res = decode_vector_graphic_track(ticks, cyl)
                    if vg_res:
                        label, secs = vg_res
                        print(f"Cyl {cyl:02d} Head {head}: {label} (16 hard sectors)")
                        raw_hard_tracks.append(secs)
                    else:
                        print(f"Cyl {cyl:02d} Head {head}: NO VECTOR GRAPHIC SYNC ({len(ticks)} transitions)")
                else:
                    decoded = auto_decode_track(ticks)
                    if decoded:
                        label, mode, sectors = decoded
                        good = sum(1 for s in sectors if s[1] in (0x01, 0x03))
                        sz_code = sectors[0][3]
                        print(f"Cyl {cyl:02d} Head {head}: {label:7s} | {good}/{len(sectors)} sectors OK (N={sz_code})")
                        imd_tracks.append({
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

        if args.imd and imd_tracks:
            write_imd_file(args.imd, imd_tracks, f"Floptini RP2350 Capture ({args.cylinders} cyl, {args.heads} head)")
        if args.nsi and raw_hard_tracks:
            write_raw_sector_image(args.nsi, raw_hard_tracks)
        if args.vgi and raw_hard_tracks:
            write_raw_sector_image(args.vgi, raw_hard_tracks)
        if args.scp and scp_map:
            export_scp(args.scp, scp_map, args.cylinders * args.heads)

    finally:
        dev.close()


if __name__ == "__main__":
    main()
