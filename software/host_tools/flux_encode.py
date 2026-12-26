#!/usr/bin/env python3
"""
IBM System/34 MFM & IBM 3740 FM track encoders with inner-cylinder write precompensation.
"""
import numpy as np
from flux_decode import TICK_NS, crc16_ccitt


def bitcells_to_ticks_80ns(bits: list, cell_ns: float, precomp_ns: float = 0.0) -> np.ndarray:
    """Convert binary bitcells (1=transition, 0=none) into 80 ns PIO tick intervals."""
    nominal_ticks = cell_ns / TICK_NS
    precomp_ticks = precomp_ns / TICK_NS
    ones = [i for i, b in enumerate(bits) if b]
    if len(ones) < 2:
        return np.array([], dtype="<u4")

    pos = [idx * nominal_ticks for idx in ones]
    if precomp_ticks > 0.0:
        for k in range(1, len(ones) - 1):
            d_prev = ones[k] - ones[k - 1]
            d_next = ones[k + 1] - ones[k]
            if d_prev == 2 and d_next > 2:
                pos[k] += precomp_ticks
            elif d_next == 2 and d_prev > 2:
                pos[k] -= precomp_ticks

    intervals = [max(2, int(round(pos[k] - pos[k - 1]))) for k in range(1, len(pos))]
    return np.array(intervals, dtype="<u4")


def encode_mfm_bytes(data: bytes, prev_data_bit: int = 0):
    """Encode raw bytes into MFM bitcells [Clock, Data] per bit."""
    out = []
    prev = prev_data_bit
    for byte in data:
        for shift in range(7, -1, -1):
            d = (byte >> shift) & 1
            c = 1 if (prev == 0 and d == 0) else 0
            out.append(c)
            out.append(d)
            prev = d
    return out, prev


def encode_fm_bytes(data: bytes):
    """Encode raw bytes into FM bitcells [Clock=1, Data] per bit."""
    out = []
    for byte in data:
        for shift in range(7, -1, -1):
            d = (byte >> shift) & 1
            out.append(1)
            out.append(d)
    return out


def encode_mfm_track(
    cyl: int,
    head: int,
    sectors: list,
    rate_kbps: int = 500,
    precomp_cyl: int = 40,
    precomp_ns: float = 120.0,
) -> np.ndarray:
    """Encode a full IBM System/34 MFM track into 80 ns PIO flux intervals."""
    cell_ns = 1_000_000.0 / (rate_kbps * 2.0)
    nsec = len(sectors)
    if rate_kbps == 500:
        gap4a, gap1, gap2, gap3 = 80, 50, 22, (108 if nsec <= 15 else 84)
    else:
        gap4a, gap1, gap2, gap3 = 80, 50, 22, (84 if nsec <= 9 else 54)

    bits = []
    prev = 0

    def add_bytes(b: bytes):
        nonlocal prev
        chunk, prev = encode_mfm_bytes(b, prev)
        bits.extend(chunk)

    def add_sync_a1():
        nonlocal prev
        for _ in range(3):
            for bit in (0, 1, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1):
                bits.append(bit)
        prev = 1

    def add_sync_c2():
        nonlocal prev
        for _ in range(3):
            for bit in (0, 1, 0, 1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1, 0, 0):
                bits.append(bit)
        prev = 0

    add_bytes(b"\x4E" * gap4a + b"\x00" * 12)
    add_sync_c2()
    add_bytes(b"\xFC" + b"\x4E" * gap1)

    for sec_id, status, payload, sz_code, sec_cyl, sec_head in sectors:
        add_bytes(b"\x00" * 12)
        add_sync_a1()
        id_hdr = bytes([0xFE, sec_cyl, sec_head, sec_id, sz_code])
        id_crc = crc16_ccitt(b"\xA1\xA1\xA1" + id_hdr)
        add_bytes(id_hdr + id_crc.to_bytes(2, "big") + b"\x4E" * gap2)

        add_bytes(b"\x00" * 12)
        add_sync_a1()
        dam = 0xF8 if status in (0x03, 0x04, 0x07, 0x08) else 0xFB
        data_crc = crc16_ccitt(b"\xA1\xA1\xA1" + bytes([dam]) + payload)
        add_bytes(bytes([dam]) + payload + data_crc.to_bytes(2, "big") + b"\x4E" * gap3)

    target_bits = int(196_000_000.0 / cell_ns)
    if len(bits) < target_bits:
        pad_bytes = max(16, (target_bits - len(bits)) // 16)
        add_bytes(b"\x4E" * pad_bytes)

    apply_precomp = precomp_ns if (rate_kbps == 500 and cyl >= precomp_cyl) else 0.0
    return bitcells_to_ticks_80ns(bits, cell_ns, precomp_ns=apply_precomp)


def encode_fm_track(cyl: int, head: int, sectors: list, rate_kbps: int = 125) -> np.ndarray:
    """Encode a full IBM 3740 Single-Density FM track into 80 ns PIO flux intervals."""
    cell_ns = 1_000_000.0 / (rate_kbps * 2.0)
    bits = []

    def add_bytes(b: bytes):
        bits.extend(encode_fm_bytes(b))

    def add_special_word(w: int):
        for shift in range(15, -1, -1):
            bits.append((w >> shift) & 1)

    add_bytes(b"\xFF" * 40 + b"\x00" * 6)
    add_special_word(0xF77A)
    add_bytes(b"\xFF" * 26)

    for sec_id, status, payload, sz_code, sec_cyl, sec_head in sectors:
        add_bytes(b"\x00" * 6)
        add_special_word(0xF57E)
        id_hdr = bytes([0xFE, sec_cyl, sec_head, sec_id, sz_code])
        id_crc = crc16_ccitt(id_hdr)
        add_bytes(id_hdr[1:] + id_crc.to_bytes(2, "big") + b"\xFF" * 11)

        add_bytes(b"\x00" * 6)
        is_deleted = status in (0x03, 0x04, 0x07, 0x08)
        mark_byte = 0xF8 if is_deleted else 0xFB
        add_special_word(0xF56A if is_deleted else 0xF56F)
        data_crc = crc16_ccitt(bytes([mark_byte]) + payload)
        add_bytes(payload + data_crc.to_bytes(2, "big") + b"\xFF" * 27)

    target_bits = int(196_000_000.0 / cell_ns)
    if len(bits) < target_bits:
        pad_bytes = max(16, (target_bits - len(bits)) // 16)
        add_bytes(b"\xFF" * pad_bytes)

    return bitcells_to_ticks_80ns(bits, cell_ns, precomp_ns=0.0)


def encode_track_from_record(trk: dict, precomp_cyl: int = 40, precomp_ns: float = 120.0):
    """Encode a track dictionary (from read_imd_file or read_img_file) into (ticks_80ns, is_hd)."""
    mode = trk["mode"]
    cyl = trk["cyl"]
    head = trk["head"]
    sectors = trk["sectors"]

    if mode in (3, 4, 5):
        rate = {3: 500, 4: 300, 5: 250}[mode]
        ticks = encode_mfm_track(cyl, head, sectors, rate_kbps=rate, precomp_cyl=precomp_cyl, precomp_ns=precomp_ns)
        return ticks, (rate == 500)
    rate = {0: 250, 1: 150, 2: 125}.get(mode, 125)
    ticks = encode_fm_track(cyl, head, sectors, rate_kbps=rate)
    return ticks, False
