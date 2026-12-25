#!/usr/bin/env python3
"""
Hard-Sector Vintage Disk Decoders for Floptini RP2350:
  - North Star Horizon / Advantage (10 hard sectors -> .NSI)
  - Vector Graphic / Micropolis (16 hard sectors -> .VGI)
"""
import numpy as np
from flux_codec import quantize_to_bitcells


def northstar_checksum(data: bytes) -> int:
    """North Star 8-bit rotate-left XOR checksum."""
    csum = 0
    for b in data:
        x = (csum ^ b) & 0xFF
        csum = ((x << 1) | (x >> 7)) & 0xFF
    return csum


def _extract_aligned_bytes(bits: np.ndarray, start_bit: int, byte_count: int) -> bytes:
    """Read `byte_count` MFM/FM data bytes starting at data bitcell `start_bit`."""
    out = bytearray(byte_count)
    n_bits = len(bits)
    for idx in range(byte_count):
        base = start_bit + idx * 16
        if base + 16 > n_bits:
            break
        val = 0
        for b in range(8):
            val = (val << 1) | int(bits[base + b * 2])
        out[idx] = val
    return bytes(out)


def decode_northstar_track(ticks_80ns: np.ndarray, pad_missing: bool = True):
    """
    Auto-detect and decode a 10-sector North Star track (DD 512B MFM or SD 256B FM).
    Returns (format_label, sectors_list) where sectors_list has 10 entries (bytes or None).
    """
    for label, cell_ns, sec_size, is_dd in (
        ("NS-DD-512", 2000.0, 512, True),
        ("NS-SD-256", 4000.0, 256, False),
    ):
        bits = quantize_to_bitcells(ticks_80ns, cell_ns)
        n_bits = len(bits)
        if n_bits < (sec_size + 16) * 16:
            continue

        found_sectors = []
        pos = 48
        while pos + (sec_size + 3) * 16 < n_bits and len(found_sectors) < 10:
            b0 = 0
            for k in range(8):
                b0 = (b0 << 1) | int(bits[pos + k * 2])
            if b0 == 0xFB:
                prev1 = _extract_aligned_bytes(bits, pos - 32, 2)
                if prev1 == b"\x00\x00":
                    data_start = pos + 16
                    if is_dd:
                        b1 = _extract_aligned_bytes(bits, pos + 16, 1)[0]
                        if b1 != 0xFB:
                            pos += 1
                            continue
                        data_start = pos + 32

                    payload = _extract_aligned_bytes(bits, data_start, sec_size)
                    csum_read = _extract_aligned_bytes(bits, data_start + sec_size * 16, 1)[0]
                    csum_calc = northstar_checksum(payload)
                    if csum_read == csum_calc:
                        found_sectors.append(payload)
                        pos = data_start + (sec_size + 4) * 16
                        continue
            pos += 1

        if len(found_sectors) >= (8 if pad_missing else 1):
            while len(found_sectors) < 10:
                found_sectors.append(b"\xE5" * sec_size if pad_missing else None)
            return label, found_sectors[:10]

    return None


def decode_vector_graphic_track(ticks_80ns: np.ndarray, expected_cyl: int, pad_missing: bool = True):
    """
    Decode a 16-sector Vector Graphic / Micropolis MFM track (250 kbps, 256-byte sectors).
    Frame: [0x00 preamble] [0xFF] [0x87] [Track] [Sector 0..15] [0x00] [256B Data] [Checksum]
    """
    bits = quantize_to_bitcells(ticks_80ns, 2000.0)
    n_bits = len(bits)
    if n_bits < 270 * 16:
        return None

    sector_map = {}
    pos = 32
    while pos + 265 * 16 < n_bits and len(sector_map) < 16:
        hdr = _extract_aligned_bytes(bits, pos, 5)
        if hdr[0] == 0xFF and hdr[1] in (0x87, 0x0F):
            trk_id = hdr[2] & 0x7F
            sec_id = hdr[3] & 0x0F
            if trk_id == expected_cyl and sec_id not in sector_map:
                payload = _extract_aligned_bytes(bits, pos + 5 * 16, 256)
                csum_read = _extract_aligned_bytes(bits, pos + 261 * 16, 1)[0]
                csum_calc = 0
                for b in hdr[1:5] + payload:
                    csum_calc = (csum_calc + b + (csum_calc >> 8)) & 0xFF
                if csum_read == csum_calc:
                    sector_map[sec_id] = payload
                    pos += 262 * 16
                    continue
        pos += 1

    if len(sector_map) < (10 if pad_missing else 1):
        return None

    default_val = (b"\xE5" * 256) if pad_missing else None
    ordered = [sector_map.get(s, default_val) for s in range(16)]
    return "VG-MFM-256", ordered


def capture_and_decode_hard_sector_track(
    dev,
    mode: str,
    expected_cyl: int,
    max_attempts: int = 3,
    hard_sector: bool = True,
):
    """
    Capture and decode a North Star ('nsi', 10 sectors) or Vector Graphic ('vgi', 16 sectors)
    track, re-reading up to `max_attempts` times and merging clean sectors across reads.
    Returns (ticks, decoded_tuple_or_None, attempts_used).
    """
    total_secs = 10 if mode == "nsi" else 16
    merged = [None] * total_secs
    best_ticks = None
    best_label = None
    sec_size = 256

    for attempt in range(1, max(1, max_attempts) + 1):
        ticks = dev.capture_flux(hard_sector=hard_sector)
        if best_ticks is None:
            best_ticks = ticks

        res = (
            decode_northstar_track(ticks, pad_missing=False)
            if mode == "nsi"
            else decode_vector_graphic_track(ticks, expected_cyl, pad_missing=False)
        )
        if res is None:
            continue

        label, secs = res
        if best_label is None:
            best_label = label

        for idx in range(min(total_secs, len(secs))):
            if secs[idx] is not None:
                sec_size = len(secs[idx])
                if merged[idx] is None:
                    merged[idx] = secs[idx]
                    best_ticks = ticks

        if all(s is not None for s in merged):
            return best_ticks, (best_label, merged), attempt

    good_count = sum(1 for s in merged if s is not None)
    min_required = 8 if mode == "nsi" else 10
    if good_count < min_required:
        return best_ticks, None, max(1, max_attempts)

    padded = [s if s is not None else (b"\xE5" * sec_size) for s in merged]
    return best_ticks, (best_label, padded), max(1, max_attempts)


def write_raw_sector_image(filename: str, track_sectors_list: list):
    """Write sequential raw sector image (.NSI or .VGI)."""
    with open(filename, "wb") as f:
        for sectors in track_sectors_list:
            for sec_bytes in sectors:
                f.write(sec_bytes)
    print(f"Saved raw hard-sector image: {filename} ({len(track_sectors_list)} tracks)")


def encode_northstar_track(sectors: list, is_dd: bool = True) -> np.ndarray:
    """
    Encode 10 North Star hard sectors into 80 ns PIO flux intervals.
    - DD (512 B/sec, MFM 250 kbps): [0x00*16] [0xFB 0xFB] [512B Data] [Checksum] [0x00 tail]
    - SD (256 B/sec, FM 125 kbps):  [0x00*12] [0xFB]      [256B Data] [Checksum] [0x00 tail]
    """
    from flux_codec import _bitcells_to_ticks_80ns, _encode_fm_bytes, _encode_mfm_bytes

    if len(sectors) != 10:
        raise ValueError(f"North Star track requires 10 sectors, got {len(sectors)}.")

    cell_ns = 2000.0 if is_dd else 4000.0
    # Target ~19.8 ms per hard-sector slot (198 ms / 10 sectors at 300 RPM)
    slot_bits = int(19_800_000.0 / cell_ns)
    bits = []
    prev = 0

    for sec_data in sectors:
        csum = bytes([northstar_checksum(sec_data)])
        if is_dd:
            frame = (b"\x00" * 16) + b"\xFB\xFB" + sec_data + csum
            sec_bits, prev = _encode_mfm_bytes(frame, prev)
            pad_len = max(16, (slot_bits - len(sec_bits)) // 16)
            pad_bits, prev = _encode_mfm_bytes(b"\x00" * pad_len, prev)
        else:
            frame = (b"\x00" * 12) + b"\xFB" + sec_data + csum
            sec_bits = _encode_fm_bytes(frame)
            pad_len = max(8, (slot_bits - len(sec_bits)) // 16)
            pad_bits = _encode_fm_bytes(b"\x00" * pad_len)

        bits.extend(sec_bits)
        bits.extend(pad_bits)

    return _bitcells_to_ticks_80ns(bits, cell_ns, precomp_ns=0.0)


def encode_vector_graphic_track(cyl: int, sectors: list) -> np.ndarray:
    """
    Encode 16 Vector Graphic / Micropolis hard sectors (256 B/sec, MFM 250 kbps) into 80 ns ticks.
    Frame: [0x00*12] [0xFF] [0x87] [Track] [Sector 0..15] [0x00] [256B Data] [Checksum] [0x00 tail]
    """
    from flux_codec import _bitcells_to_ticks_80ns, _encode_mfm_bytes

    if len(sectors) != 16:
        raise ValueError(f"Vector Graphic track requires 16 sectors, got {len(sectors)}.")

    cell_ns = 2000.0
    # Target ~12.35 ms per hard-sector slot (197.6 ms / 16 sectors at 300 RPM)
    slot_bits = int(12_350_000.0 / cell_ns)
    bits = []
    prev = 0

    for sec_id, sec_data in enumerate(sectors):
        hdr_body = bytes([0x87, cyl & 0x7F, sec_id & 0x0F, 0x00])
        csum = 0
        for b in hdr_body + sec_data:
            csum = (csum + b + (csum >> 8)) & 0xFF

        frame = (b"\x00" * 12) + b"\xFF" + hdr_body + sec_data + bytes([csum])
        sec_bits, prev = _encode_mfm_bytes(frame, prev)
        pad_len = max(8, (slot_bits - len(sec_bits)) // 16)
        pad_bits, prev = _encode_mfm_bytes(b"\x00" * pad_len, prev)

        bits.extend(sec_bits)
        bits.extend(pad_bits)

    return _bitcells_to_ticks_80ns(bits, cell_ns, precomp_ns=0.0)


def read_nsi_file(filename: str, cylinders: int = None, heads: int = None):
    """
    Read a North Star 10-hard-sector image (.NSI) into a track list.
    Auto-detects DD (512 B/sec = 5,120 B/trk) vs SD (256 B/sec = 2,560 B/trk)
    and 35-track SS / 35-track DS / 70-track DS geometries.
    """
    with open(filename, "rb") as f:
        raw = f.read()

    size = len(raw)
    known = {
        89600:  (35, 1, 256, False),  # 35 trk, 1 head, SD 256B
        179200: (35, 1, 512, True),   # 35 trk, 1 head, DD 512B (or 35x2 SD)
        358400: (35, 2, 512, True),   # 35 trk, 2 heads, DD 512B
        716800: (70, 2, 512, True),   # 70 trk, 2 heads, DD 512B (Advantage)
    }
    if size in known and cylinders is None and heads is None:
        cyls, hds, sec_size, is_dd = known[size]
    else:
        is_dd = (size % 5120 == 0)
        sec_size = 512 if is_dd else 256
        trk_bytes = 10 * sec_size
        if size % trk_bytes != 0:
            raise ValueError(f"{filename} ({size} B) is not a valid multiple of 10-sector North Star tracks.")
        total_trks = size // trk_bytes
        hds = heads if heads is not None else (2 if total_trks > 40 else 1)
        cyls = cylinders if cylinders is not None else (total_trks // hds)

    trk_bytes = 10 * sec_size
    if size != cyls * hds * trk_bytes:
        raise ValueError(f"{filename} size ({size} B) does not match {cyls}x{hds}x10 @ {sec_size}B.")

    tracks = []
    offset = 0
    for cyl in range(cyls):
        for head in range(hds):
            secs = [raw[offset + s * sec_size : offset + (s + 1) * sec_size] for s in range(10)]
            offset += trk_bytes
            tracks.append({"cyl": cyl, "head": head, "sectors": secs, "is_dd": is_dd})

    fmt = "NS-DD-512" if is_dd else "NS-SD-256"
    print(f"Loaded North Star image: {filename} ({cyls}x{hds}x10 @ {sec_size}B, {fmt})")
    return tracks, cyls, hds


def read_vgi_file(filename: str, cylinders: int = None, heads: int = None):
    """
    Read a Vector Graphic / Micropolis 16-hard-sector image (.VGI, 256 B/sec = 4,096 B/trk).
    Auto-detects 77-track SS (315,392 B) and 77-track DS (630,784 B) geometries.
    """
    with open(filename, "rb") as f:
        raw = f.read()

    size = len(raw)
    trk_bytes = 16 * 256  # 4,096 bytes per track
    if size % trk_bytes != 0:
        raise ValueError(f"{filename} ({size} B) is not a valid multiple of 4,096-byte Vector Graphic tracks.")

    total_trks = size // trk_bytes
    if cylinders is None and heads is None:
        if total_trks == 154:
            cyls, hds = 77, 2
        else:
            cyls, hds = total_trks, 1
    else:
        hds = heads if heads is not None else 1
        cyls = cylinders if cylinders is not None else (total_trks // hds)

    if size != cyls * hds * trk_bytes:
        raise ValueError(f"{filename} size ({size} B) does not match {cyls}x{hds}x16 @ 256B.")

    tracks = []
    offset = 0
    for cyl in range(cyls):
        for head in range(hds):
            secs = [raw[offset + s * 256 : offset + (s + 1) * 256] for s in range(16)]
            offset += trk_bytes
            tracks.append({"cyl": cyl, "head": head, "sectors": secs})

    print(f"Loaded Vector Graphic image: {filename} ({cyls}x{hds}x16 @ 256B, VG-MFM-256)")
    return tracks, cyls, hds
