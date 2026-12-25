#!/usr/bin/env python3
"""
RP2350 USB CDC serial driver and multi-read sector-merging capture loop.
"""
import struct
import time
import numpy as np
import serial
from flux_codec import auto_decode_track


class FloptiniSerial:
    def __init__(self, port: str = "/dev/ttyACM0"):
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

    def write_track_flux(self, ticks_80ns: np.ndarray, is_hd: bool = True) -> None:
        """Stream 80 ns flux transition intervals to RP2350 and write one index-cued revolution."""
        payload = np.asarray(ticks_80ns, dtype="<u4").tobytes()
        count = len(ticks_80ns)
        hdr = b"w" + struct.pack("<IB", count, 1 if is_hd else 0)
        self.ser.reset_input_buffer()
        self.ser.write(hdr)
        self.ser.flush()
        self.ser.write(payload)
        self.ser.flush()

        resp = self.ser.read(4)
        if resp == b"WROK":
            return
        if resp == b"WRWP":
            raise RuntimeError("Floppy disk is write-protected (~WPT active).")
        if resp == b"WRSZ":
            raise RuntimeError(f"Track flux count ({count}) exceeds RP2350 buffer limit.")
        raise RuntimeError(f"Track write failed on RP2350 (response={resp!r}).")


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
