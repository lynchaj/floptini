#!/usr/bin/env python3
"""
Standard .IMG and .IMD disk image file readers and writers (pure Python stdlib).
"""
import datetime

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


def read_imd_file(filename: str, fill_byte: int = 0xE5):
    """Parse a Dave Dunfield ImageDisk (.IMD) file into (tracks, inferred_cyls, inferred_heads)."""
    with open(filename, "rb") as f:
        raw = f.read()

    eof_idx = raw.find(b"\x1a")
    if eof_idx == -1:
        raise ValueError(f"{filename} is not a valid ImageDisk (.IMD) file (missing 0x1A terminator).")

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
    """Write decoded tracks to a raw mountable floppy sector image (.IMG)."""
    if not tracks:
        print("No decoded tracks available to write .IMG file.")
        return

    sample_trk = tracks[0]
    sec_size = 128 << (sample_trk["sec_size_code"] & 0x07)
    max_sec_id = max((s[0] for trk in tracks for s in trk["sectors"]), default=len(sample_trk["sectors"]))
    min_sec_id = min((s[0] for trk in tracks for s in trk["sectors"]), default=1)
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
                        f.write(data if len(data) == sec_size else (data + filler)[:sec_size])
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


def read_img_file(
    filename: str,
    cylinders: int = None,
    heads: int = None,
    sectors_per_track: int = None,
    sec_size: int = 512,
):
    """Read a raw sector image (.IMG) into (tracks, cyls, heads)."""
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
        mode = 3 if spt >= 15 else 5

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
