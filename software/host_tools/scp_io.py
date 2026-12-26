#!/usr/bin/env python3
"""
SuperCard Pro (.SCP) raw flux archive reader and exporter.
"""
import struct
import numpy as np
from flux_decode import SCP_TICK_NS, TICK_NS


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


def read_scp_file(filename: str):
    """Parse a SuperCard Pro (.SCP) archive into (tracks, inferred_cyls, inferred_heads)."""
    with open(filename, "rb") as f:
        raw = f.read()

    if len(raw) < 0x10 + 168 * 4 or raw[0:3] != b"SCP":
        raise ValueError(f"{filename} is not a valid SuperCard Pro (.SCP) file.")

    revs_per_track = max(1, raw[5])
    start_trk = raw[6]
    end_trk = raw[7]
    flags = raw[8]
    bit_width = raw[9]
    heads_flag = raw[10]
    res_step = raw[11]

    if bit_width != 0:
        raise ValueError(f"Unsupported SCP bit width code {bit_width} (only 16-bit cells supported).")

    scp_tick_ns = SCP_TICK_NS * (res_step + 1)
    scale = scp_tick_ns / TICK_NS

    tracks = []
    max_cyl = 0
    max_head = 0

    for trk_idx in range(start_trk, min(end_trk + 1, 168)):
        offset = struct.unpack_from("<I", raw, 0x10 + trk_idx * 4)[0]
        if offset == 0 or offset + 16 > len(raw):
            continue
        if raw[offset : offset + 3] != b"TRK":
            continue

        _, num_cells, data_rel_off = struct.unpack_from("<III", raw, offset + 4)
        data_start = offset + data_rel_off
        data_end = data_start + num_cells * 2
        if num_cells == 0 or data_end > len(raw):
            continue

        scp_ticks = np.frombuffer(raw[data_start:data_end], dtype=">u2").astype(np.float64)
        accum = 0.0
        merged = []
        for val in scp_ticks:
            if val == 0:
                accum += 65536.0
            else:
                merged.append(accum + val)
                accum = 0.0

        if not merged:
            continue

        ticks_80ns = np.clip(np.round(np.array(merged) * scale), 2, 0xFFFFFFFF).astype("<u4")
        median_ns = float(np.median(ticks_80ns)) * TICK_NS
        is_hd = median_ns < 3500.0

        if heads_flag == 1:
            cyl, head = trk_idx, 0
        elif heads_flag == 2:
            cyl, head = trk_idx, 1
        else:
            cyl, head = trk_idx // 2, trk_idx % 2

        max_cyl = max(max_cyl, cyl)
        max_head = max(max_head, head)
        tracks.append({
            "cyl": cyl,
            "head": head,
            "ticks_80ns": ticks_80ns,
            "is_hd": is_hd,
            "revs": revs_per_track,
            "flags": flags,
        })

    if not tracks:
        raise ValueError(f"No valid flux tracks found in {filename}.")

    print(f"Loaded SuperCard Pro archive: {filename} ({len(tracks)} tracks, {scp_tick_ns:.0f} ns tick)")
    return tracks, max_cyl + 1, max_head + 1
