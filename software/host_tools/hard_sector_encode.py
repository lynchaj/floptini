#!/usr/bin/env python3
"""
Hard-sector track encoders & image file I/O for North Star (.NSI) and Vector Graphic (.VGI).
"""
import numpy as np
from flux_encode import bitcells_to_ticks_80ns, encode_fm_bytes, encode_mfm_bytes
from hard_sector_decode import northstar_checksum


def write_raw_sector_image(filename: str, track_sectors_list: list):
    """Write sequential raw sector image (.NSI or .VGI)."""
    with open(filename, "wb") as f:
        for sectors in track_sectors_list:
            for sec_bytes in sectors:
                f.write(sec_bytes)
    print(f"Saved raw hard-sector image: {filename} ({len(track_sectors_list)} tracks)")


def encode_northstar_track(sectors: list, is_dd: bool = True) -> np.ndarray:
    """Encode 10 North Star hard sectors into 80 ns PIO flux intervals."""
    if len(sectors) != 10:
        raise ValueError(f"North Star track requires 10 sectors, got {len(sectors)}.")

    cell_ns = 2000.0 if is_dd else 4000.0
    slot_bits = int(19_800_000.0 / cell_ns)
    bits = []
    prev = 0

    for sec_data in sectors:
        csum = bytes([northstar_checksum(sec_data)])
        if is_dd:
            frame = (b"\x00" * 16) + b"\xFB\xFB" + sec_data + csum
            sec_bits, prev = encode_mfm_bytes(frame, prev)
            pad_len = max(16, (slot_bits - len(sec_bits)) // 16)
            pad_bits, prev = encode_mfm_bytes(b"\x00" * pad_len, prev)
        else:
            frame = (b"\x00" * 12) + b"\xFB" + sec_data + csum
            sec_bits = encode_fm_bytes(frame)
            pad_len = max(8, (slot_bits - len(sec_bits)) // 16)
            pad_bits = encode_fm_bytes(b"\x00" * pad_len)

        bits.extend(sec_bits)
        bits.extend(pad_bits)

    return bitcells_to_ticks_80ns(bits, cell_ns, precomp_ns=0.0)


def encode_vector_graphic_track(cyl: int, sectors: list) -> np.ndarray:
    """Encode 16 Vector Graphic / Micropolis hard sectors (256 B/sec, MFM) into 80 ns ticks."""
    if len(sectors) != 16:
        raise ValueError(f"Vector Graphic track requires 16 sectors, got {len(sectors)}.")

    cell_ns = 2000.0
    slot_bits = int(12_350_000.0 / cell_ns)
    bits = []
    prev = 0

    for sec_id, sec_data in enumerate(sectors):
        hdr_body = bytes([0x87, cyl & 0x7F, sec_id & 0x0F, 0x00])
        csum = 0
        for b in hdr_body + sec_data:
            csum = (csum + b + (csum >> 8)) & 0xFF

        frame = (b"\x00" * 12) + b"\xFF" + hdr_body + sec_data + bytes([csum])
        sec_bits, prev = encode_mfm_bytes(frame, prev)
        pad_len = max(8, (slot_bits - len(sec_bits)) // 16)
        pad_bits, prev = encode_mfm_bytes(b"\x00" * pad_len, prev)

        bits.extend(sec_bits)
        bits.extend(pad_bits)

    return bitcells_to_ticks_80ns(bits, cell_ns, precomp_ns=0.0)


def read_nsi_file(filename: str, cylinders: int = None, heads: int = None):
    """Read a North Star 10-hard-sector image (.NSI) into a track list."""
    with open(filename, "rb") as f:
        raw = f.read()

    size = len(raw)
    known = {
        89600:  (35, 1, 256, False),
        179200: (35, 1, 512, True),
        358400: (35, 2, 512, True),
        716800: (70, 2, 512, True),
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
    """Read a Vector Graphic / Micropolis 16-hard-sector image (.VGI, 256 B/sec) into a track list."""
    with open(filename, "rb") as f:
        raw = f.read()

    size = len(raw)
    trk_bytes = 16 * 256
    if size % trk_bytes != 0:
        raise ValueError(f"{filename} ({size} B) is not a valid multiple of 4,096-byte Vector Graphic tracks.")

    total_trks = size // trk_bytes
    if cylinders is None and heads is None:
        cyls, hds = (77, 2) if total_trks == 154 else (total_trks, 1)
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
