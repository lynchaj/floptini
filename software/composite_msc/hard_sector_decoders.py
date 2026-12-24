#!/usr/bin/env python3
"""
Hard-Sector Vintage Disk Decoders for Floptini RP2350:
  - North Star Horizon / Advantage (10 hard sectors -> .NSI)
  - Vector Graphic / Micropolis (16 hard sectors -> .VGI)
"""
import numpy as np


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
    # Try Double-Density MFM (250 kbps, 2000 ns bitcell, 512-byte sectors, sync = 0x00*4 + 0xFB 0xFB)
    from floptini_flux_tool import quantize_to_bitcells
    for label, cell_ns, sec_size, is_dd in (
        ("NS-DD-512", 2000.0, 512, True),
        ("NS-SD-256", 4000.0, 256, False),
    ):
        bits = quantize_to_bitcells(ticks_80ns, cell_ns)
        n_bits = len(bits)
        if n_bits < (sec_size + 16) * 16:
            continue

        # Scan bit-by-bit for 16 bits of 0x00 followed by 0xFB (and second 0xFB for DD)
        # In MFM/FM, 0x00 data = alternating clock/data bits (0xAAAA or 0x5555).
        # Search for 0xFB data byte preceded by at least 24 zero data bits.
        found_sectors = []
        pos = 48
        while pos + (sec_size + 3) * 16 < n_bits and len(found_sectors) < 10:
            # Check if data byte at `pos` == 0xFB
            b0 = 0
            for k in range(8):
                b0 = (b0 << 1) | int(bits[pos + k * 2])
            if b0 == 0xFB:
                # Verify preceding 2 bytes were 0x00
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
            # Pad any missing sector with 0xE5 so track geometry stays aligned
            while len(found_sectors) < 10:
                found_sectors.append(b"\xE5" * sec_size if pad_missing else None)
            return label, found_sectors[:10]

    return None


def decode_vector_graphic_track(ticks_80ns: np.ndarray, expected_cyl: int, pad_missing: bool = True):
    """
    Decode a 16-sector Vector Graphic / Micropolis MFM track (250 kbps, 256-byte sectors).
    Frame: [0x00 preamble] [0xFF] [0x87] [Track] [Sector 0..15] [0x00] [256B Data] [Checksum]
    """
    from floptini_flux_tool import quantize_to_bitcells

    bits = quantize_to_bitcells(ticks_80ns, 2000.0)
    n_bits = len(bits)
    if n_bits < 270 * 16:
        return None

    sector_map = {}
    pos = 32
    while pos + 265 * 16 < n_bits and len(sector_map) < 16:
        hdr = _extract_aligned_bytes(bits, pos, 5)
        # Check for Vector Graphic sync signature: 0xFF followed by 0x87 (or 0x0F)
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
