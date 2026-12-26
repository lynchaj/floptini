#!/usr/bin/env python3
"""
Low-level flux timing constants, CRC-16, bitcell quantization, and IBM FM/MFM decoders.
"""
import numpy as np

TICK_NS = 80.0       # Floptini PIO tick = 80 ns
SCP_TICK_NS = 25.0   # SuperCard Pro tick = 25 ns


def crc16_ccitt(data: bytes, init: int = 0xFFFF) -> int:
    """Compute CRC-16/CCITT-FALSE over `data`."""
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
    Returns (imd_mode, sectors_list) with (sec_id, status, data_bytes, size_code, cyl, head).
    """
    cell_ns = 1_000_000.0 / (rate_kbps * 2.0)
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
    sync_set = set(sync_positions.tolist())
    a1_triplets = [int(p) for p in sync_positions if (p + 16) in sync_set and (p + 32) in sync_set]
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

        if mark == 0xFE and mark_pos + 7 * 16 <= n_bits:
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
        elif mark in (0xFB, 0xF8) and active_hdr is not None:
            sz = 128 << (active_hdr["n"] & 0x07)
            if sz > 4096:
                sz = 512
            if mark_pos + (sz + 3) * 16 <= n_bits:
                payload = bytes([read_mfm_byte(mark_pos + (b + 1) * 16) for b in range(sz)])
                crc_read = (read_mfm_byte(mark_pos + (sz + 1) * 16) << 8) | read_mfm_byte(mark_pos + (sz + 2) * 16)
                crc_calc = crc16_ccitt(b"\xA1\xA1\xA1" + bytes([mark]) + payload)
                data_ok = (crc_read == crc_calc) and active_hdr["id_ok"]
                deleted = (mark == 0xF8)
                status = (0x03 if deleted else 0x01) if data_ok else (0x07 if deleted else 0x05)
                sectors.append((active_hdr["sec"], status, payload, active_hdr["n"], active_hdr["cyl"], active_hdr["head"]))
                active_hdr = None

    if not sectors:
        return None
    return {500: 3, 300: 4, 250: 5}.get(rate_kbps, 5), sectors


def decode_fm_track(ticks_80ns: np.ndarray, rate_kbps: int):
    """Decode IBM 3740 Single-Density FM track (125, 150, or 250 kbps)."""
    cell_ns = 1_000_000.0 / (rate_kbps * 2.0)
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

    events = [(int(p), "IDAM") for p in idam_positions]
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
                sectors.append((active_hdr["sec"], status, payload, active_hdr["n"], active_hdr["cyl"], active_hdr["head"]))
                active_hdr = None

    if not sectors:
        return None
    return {250: 0, 150: 1, 125: 2}.get(rate_kbps, 2), sectors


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
