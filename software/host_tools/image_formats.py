#!/usr/bin/env python3
"""
Disk image file readers and exporters (.IMG, .IMD, and .SCP).
Pure Python standard library for .IMG/.IMD operations; lazy-loads numpy for .SCP export.
"""
import datetime
import struct

TICK_NS = 80.0
SCP_TICK_NS = 25.0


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


STANDARD_IMG_GEOMETRIES = {
    163840:  (40, 1, 8,  2, 5),  # 160 KB 5.25" SS/DD (MFM 250k)
    184320:  (40, 1, 9,  2, 5),  # 180 KB 5.25" SS/DD (MFM 250k)
    327680:  (40, 2, 8,  2, 5),  # 320 KB 5.25" DS/DD (MFM 250k)
    368640:  (40, 2, 9,  2, 5),  # 360 KB 5.25" DS/DD (MFM 250k)
    737280:  (80, 2, 9,  2, 5),  # 720 KB 3.5"  DS/DD (MFM 250k)
    1228800: (80, 2, 15, 2, 3),  # 1.2 MB 5.25" DS/HD (MFM 500k)
    1474560: (80, 2, 18, 2, 3),  # 1.44 MB 3.5" DS/HD (MFM 500k)
    2949120: (80, 2, 36, 2, 3),  # 2.88 MB 3.5" DS/ED (MFM 500k)
}


def read_img_file(
    filename: str,
    cylinders: int = None,
    heads: int = None,
    sectors_per_track: int = None,
    sec_size: int = 512,
):
    """
    Read a raw sector image (.IMG) into the internal track list used by write_imd_file()
    and encode_track_from_record(). Returns (tracks, cyls, heads).
    """
    with open(filename, "rb") as f:
        raw = f.read()

    file_size = len(raw)
    if file_size in STANDARD_IMG_GEOMETRIES and cylinders is None and heads is None and sectors_per_track is None:
        cyls, hds, spt, sz_code, mode = STANDARD_IMG_GEOMETRIES[file_size]
        sec_size = 128 << sz_code
    else:
        cyls = cylinders if cylinders is not None else 80
        hds = heads if heads is not None else 2
        sz_code = {128: 0, 256: 1, 512: 2, 1024: 3}.get(sec_size, 2)
        if sectors_per_track is not None:
            spt = sectors_per_track
        else:
            denom = cyls * hds * sec_size
            if denom == 0 or file_size % denom != 0:
                raise ValueError(
                    f"Cannot infer sectors/track for {file_size}-byte .IMG; pass -c, --heads, and --sectors."
                )
            spt = file_size // denom
        mode = 3 if spt >= 15 else 5  # Mode 3 = 500 kbps HD, Mode 5 = 250 kbps DD

    expected_bytes = cyls * hds * spt * sec_size
    if file_size != expected_bytes:
        raise ValueError(f"{filename} size ({file_size} B) does not match {cyls}x{hds}x{spt}@{sec_size}B ({expected_bytes} B).")

    tracks = []
    offset = 0
    for cyl in range(cyls):
        for head in range(hds):
            sectors = []
            for sec_id in range(1, spt + 1):
                payload = raw[offset : offset + sec_size]
                offset += sec_size
                sectors.append((sec_id, 0x01, payload, sz_code, cyl, head))
            tracks.append({
                "mode": mode,
                "cyl": cyl,
                "head": head,
                "sec_size_code": sz_code,
                "sectors": sectors,
            })

    print(f"Loaded raw disk image: {filename} ({cyls}x{hds}x{spt} @ {sec_size}B, IMD mode {mode})")
    return tracks, cyls, hds


def read_scp_file(filename: str):
    """
    Parse a SuperCard Pro (.SCP) raw flux archive into a track list suitable for
    FloptiniSerial.write_track_flux(). Converts 25 ns SCP ticks into 80 ns PIO ticks.
    Returns (tracks, inferred_cyls, inferred_heads).
    """
    import numpy as np

    with open(filename, "rb") as f:
        raw = f.read()

    if len(raw) < 0x10 + 168 * 4 or raw[0:3] != b"SCP":
        raise ValueError(f"{filename} is not a valid SuperCard Pro (.SCP) file.")

    revs_per_track = max(1, raw[5])
    start_trk = raw[6]
    end_trk = raw[7]
    flags = raw[8]
    bit_width = raw[9]
    heads_flag = raw[10]  # 0=both, 1=side 0 only, 2=side 1 only
    res_step = raw[11]    # 0 = 25 ns, 1 = 50 ns, etc.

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

        # Use Revolution 0 entry (12 bytes starting at offset + 4)
        _, num_cells, data_rel_off = struct.unpack_from("<III", raw, offset + 4)
        data_start = offset + data_rel_off
        data_end = data_start + num_cells * 2
        if num_cells == 0 or data_end > len(raw):
            continue

        scp_ticks = np.frombuffer(raw[data_start:data_end], dtype=">u2").astype(np.float64)
        # Handle SCP 0x0000 overflow markers (add 65536 to next cell)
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
        # Infer HD (500 kbps -> 2/3/4 us pulses) vs DD/FM (250/125 kbps -> 4/6/8 us pulses)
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
