#!/usr/bin/env python3
"""
Low-level flux timing constants, CRC-16, bitcell quantization, and IBM FM/MFM track decoders.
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


def _bitcells_to_ticks_80ns(bits: list, cell_ns: float, precomp_ns: float = 0.0) -> np.ndarray:
    """
    Convert a list of binary bitcells (1=flux transition, 0=none) into 80 ns PIO tick intervals.
    When `precomp_ns` > 0 (e.g., 120 ns on inner cylinders for 500 kbps HD MFM), adjacent
    minimum-distance transitions (2 bitcells apart) are shifted outward to compensate for bit-shift.
    """
    nominal_ticks = cell_ns / TICK_NS
    precomp_ticks = precomp_ns / TICK_NS
    ones = [i for i, b in enumerate(bits) if b]
    if len(ones) < 2:
        return np.array([], dtype="<u4")

    # Compute ideal transition positions in 80 ns ticks
    pos = [idx * nominal_ticks for idx in ones]

    if precomp_ticks > 0.0:
        for k in range(1, len(ones) - 1):
            d_prev = ones[k] - ones[k - 1]
            d_next = ones[k + 1] - ones[k]
            if d_prev == 2 and d_next > 2:
                pos[k] += precomp_ticks   # Delay transition away from close predecessor
            elif d_next == 2 and d_prev > 2:
                pos[k] -= precomp_ticks   # Advance transition away from close successor

    intervals = []
    for k in range(1, len(pos)):
        dt = int(round(pos[k] - pos[k - 1]))
        intervals.append(max(2, dt))
    return np.array(intervals, dtype="<u4")


def _encode_mfm_bytes(data: bytes, prev_data_bit: int = 0):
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


def _encode_fm_bytes(data: bytes):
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
    """
    Encode a full IBM System/34 MFM track into 80 ns PIO flux intervals.
    `sectors` is a list of (sec_id, status, data_bytes, size_code, sec_cyl, sec_head).
    """
    cell_ns = 1_000_000.0 / (rate_kbps * 2.0)
    nsec = len(sectors)
    # Standard IBM System/34 gap lengths
    if rate_kbps == 500:
        gap4a, gap1, gap2, gap3 = 80, 50, 22, (108 if nsec <= 15 else 84)
    else:
        gap4a, gap1, gap2, gap3 = 80, 50, 22, (84 if nsec <= 9 else 54)

    bits = []
    prev = 0

    def add_bytes(b: bytes):
        nonlocal prev
        chunk, prev = _encode_mfm_bytes(b, prev)
        bits.extend(chunk)

    def add_sync_a1():
        nonlocal prev
        # Missing clock on bit 5 -> raw MFM word 0x4489
        for _ in range(3):
            for bit in (0, 1, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1):
                bits.append(bit)
        prev = 1

    def add_sync_c2():
        nonlocal prev
        # Missing clock on bit 4 -> raw MFM word 0x5224
        for _ in range(3):
            for bit in (0, 1, 0, 1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1, 0, 0):
                bits.append(bit)
        prev = 0

    # Post-index Gap 4a + IAM (0xC2*3 + 0xFC) + Gap 1
    add_bytes(b"\x4E" * gap4a + b"\x00" * 12)
    add_sync_c2()
    add_bytes(b"\xFC" + b"\x4E" * gap1)

    for sec_id, status, payload, sz_code, sec_cyl, sec_head in sectors:
        # ID Record: Sync + 0xA1*3 + 0xFE + C H R N + CRC16 + Gap 2
        add_bytes(b"\x00" * 12)
        add_sync_a1()
        id_hdr = bytes([0xFE, sec_cyl, sec_head, sec_id, sz_code])
        id_crc = crc16_ccitt(b"\xA1\xA1\xA1" + id_hdr)
        add_bytes(id_hdr + id_crc.to_bytes(2, "big") + b"\x4E" * gap2)

        # Data Record: Sync + 0xA1*3 + DAM(0xFB)/DDAM(0xF8) + Payload + CRC16 + Gap 3
        add_bytes(b"\x00" * 12)
        add_sync_a1()
        dam = 0xF8 if status in (0x03, 0x04, 0x07, 0x08) else 0xFB
        data_crc = crc16_ccitt(b"\xA1\xA1\xA1" + bytes([dam]) + payload)
        add_bytes(bytes([dam]) + payload + data_crc.to_bytes(2, "big") + b"\x4E" * gap3)

    # Gap 4b padding up to ~196 ms (leaving safe margin before 200 ms index pulse at 300 RPM)
    target_bits = int((196_000_000.0 / cell_ns))
    if len(bits) < target_bits:
        pad_bytes = max(16, (target_bits - len(bits)) // 16)
        add_bytes(b"\x4E" * pad_bytes)

    apply_precomp = precomp_ns if (rate_kbps == 500 and cyl >= precomp_cyl) else 0.0
    return _bitcells_to_ticks_80ns(bits, cell_ns, precomp_ns=apply_precomp)


def encode_fm_track(
    cyl: int,
    head: int,
    sectors: list,
    rate_kbps: int = 125,
) -> np.ndarray:
    """
    Encode a full IBM 3740 Single-Density FM track into 80 ns PIO flux intervals.
    """
    cell_ns = 1_000_000.0 / (rate_kbps * 2.0)
    bits = []

    def add_bytes(b: bytes):
        bits.extend(_encode_fm_bytes(b))

    def add_special_word(w: int):
        for shift in range(15, -1, -1):
            bits.append((w >> shift) & 1)

    # Gap 4a (0xFF) + Sync (0x00*6) + IAM (0xF77A) + Gap 1 (0xFF*26)
    add_bytes(b"\xFF" * 40 + b"\x00" * 6)
    add_special_word(0xF77A)
    add_bytes(b"\xFF" * 26)

    for sec_id, status, payload, sz_code, sec_cyl, sec_head in sectors:
        # IDAM (0xF57E) + C H R N + CRC16 + Gap 2 (0xFF*11)
        add_bytes(b"\x00" * 6)
        add_special_word(0xF57E)
        id_hdr = bytes([0xFE, sec_cyl, sec_head, sec_id, sz_code])
        id_crc = crc16_ccitt(id_hdr)
        add_bytes(id_hdr[1:] + id_crc.to_bytes(2, "big") + b"\xFF" * 11)

        # DAM (0xF56F) / DDAM (0xF56A) + Payload + CRC16 + Gap 3 (0xFF*27)
        add_bytes(b"\x00" * 6)
        is_deleted = status in (0x03, 0x04, 0x07, 0x08)
        mark_byte = 0xF8 if is_deleted else 0xFB
        add_special_word(0xF56A if is_deleted else 0xF56F)
        data_crc = crc16_ccitt(bytes([mark_byte]) + payload)
        add_bytes(payload + data_crc.to_bytes(2, "big") + b"\xFF" * 27)

    target_bits = int((196_000_000.0 / cell_ns))
    if len(bits) < target_bits:
        pad_bytes = max(16, (target_bits - len(bits)) // 16)
        add_bytes(b"\xFF" * pad_bytes)

    return _bitcells_to_ticks_80ns(bits, cell_ns, precomp_ns=0.0)


def encode_track_from_record(trk: dict, precomp_cyl: int = 40, precomp_ns: float = 120.0):
    """
    Encode a track dictionary (from read_imd_file or read_img_file) into (ticks_80ns, is_hd).
    IMD modes: 0=FM250, 1=FM150, 2=FM125, 3=MFM500, 4=MFM300, 5=MFM250.
    """
    mode = trk["mode"]
    cyl = trk["cyl"]
    head = trk["head"]
    sectors = trk["sectors"]

    if mode in (3, 4, 5):
        rate = {3: 500, 4: 300, 5: 250}[mode]
        ticks = encode_mfm_track(cyl, head, sectors, rate_kbps=rate,
                                 precomp_cyl=precomp_cyl, precomp_ns=precomp_ns)
        return ticks, (rate == 500)
    else:
        rate = {0: 250, 1: 150, 2: 125}.get(mode, 125)
        ticks = encode_fm_track(cyl, head, sectors, rate_kbps=rate)
        return ticks, False

