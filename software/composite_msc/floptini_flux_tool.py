#!/usr/bin/env python3
"""
Floptini RP2350 Host-Side Raw Flux Capture, Write-Back & .IMG/.IMD/.SCP/.NSI/.VGI Tool
Requires: python3-serial, python3-numpy, python3-matplotlib (for hardware operations/plots)
"""
import argparse
import os
from image_formats import (
    export_scp,
    read_imd_file,
    read_img_file,
    read_scp_file,
    write_imd_file,
    write_img_file,
)

def main():
    ap = argparse.ArgumentParser(description="Floptini Multi-Track Disk Imager & Writer (.IMG, .IMD, .SCP, .NSI & .VGI)")
    ap.add_argument("-p", "--port", default="/dev/ttyACM0", help="Serial port (default: /dev/ttyACM0)")
    ap.add_argument("-c", "--cylinders", type=int, default=None, help="Number of cylinders (default: 80 for capture, auto for images)")
    ap.add_argument("--heads", type=int, default=None, choices=[1, 2], help="Number of heads (default: 2 for capture, auto for images)")
    ap.add_argument("--sectors", type=int, default=None, help="Sectors per track override for non-standard .IMG files")
    ap.add_argument("--retries", type=int, default=3, help="Max read/verify attempts per track (default: 3)")
    ap.add_argument("--hard-sector", action="store_true", help="210 ms timed capture (North Star / Vector Graphic)")
    ap.add_argument("--img", help="Output mountable raw sector image (.IMG) filename")
    ap.add_argument("--imd", help="Output Dave Dunfield ImageDisk (.IMD) filename")
    ap.add_argument("--imd-to-img", metavar="INPUT_IMD", help="Convert an existing .IMD file directly to .IMG without hardware")
    ap.add_argument("--write-img", metavar="INPUT_IMG", help="Write a raw sector image (.IMG) back to physical floppy")
    ap.add_argument("--write-imd", metavar="INPUT_IMD", help="Write a Dave Dunfield ImageDisk (.IMD) back to physical floppy")
    ap.add_argument("--write-scp", metavar="INPUT_SCP", help="Write a SuperCard Pro (.SCP) raw flux file back to physical floppy")
    ap.add_argument("--write-nsi", metavar="INPUT_NSI", help="Write a North Star 10-hard-sector image (.NSI) back to physical floppy")
    ap.add_argument("--write-vgi", metavar="INPUT_VGI", help="Write a Vector Graphic 16-hard-sector image (.VGI) back to physical floppy")
    ap.add_argument("--verify", action="store_true", help="Read back and verify every track after writing")
    ap.add_argument("--precomp-cyl", type=int, default=40, help="Start cylinder for 120 ns 500k MFM write precompensation (default: 40)")
    ap.add_argument("--scp", help="Output SuperCard Pro (.SCP) raw flux filename")
    ap.add_argument("--single-track", action="store_true", help="Capture current track only and plot histogram")
    ap.add_argument("--nsi", help="Output North Star 10-hard-sector image (.NSI)")
    ap.add_argument("--vgi", help="Output Vector Graphic 16-hard-sector image (.VGI)")

    args = ap.parse_args()

    if args.imd_to_img:
        tracks, inferred_cyls, inferred_heads = read_imd_file(args.imd_to_img)
        cyls = args.cylinders if args.cylinders is not None else inferred_cyls
        heads = args.heads if args.heads is not None else inferred_heads
        out_img = args.img if args.img else os.path.splitext(args.imd_to_img)[0] + ".img"
        write_img_file(out_img, tracks, cyls, heads)
        return

    import numpy as np
    from flux_codec import TICK_NS, auto_decode_track, encode_track_from_record
    from floptini_serial import FloptiniSerial, capture_and_decode_track
    from hard_sector_decoders import (
        capture_and_decode_hard_sector_track,
        encode_northstar_track,
        encode_vector_graphic_track,
        read_nsi_file,
        read_vgi_file,
        write_raw_sector_image,
    )

    # Write-back mode (--write-img, --write-imd, --write-scp, --write-nsi, --write-vgi)
    if any((args.write_img, args.write_imd, args.write_scp, args.write_nsi, args.write_vgi)):
        if args.write_imd:
            tracks, cyls, hds = read_imd_file(args.write_imd)
        elif args.write_img:
            tracks, cyls, hds = read_img_file(
                args.write_img,
                cylinders=args.cylinders,
                heads=args.heads,
                sectors_per_track=args.sectors,
            )
        elif args.write_scp:
            tracks, cyls, hds = read_scp_file(args.write_scp)
            if args.cylinders is not None:
                cyls = args.cylinders
            if args.heads is not None:
                hds = args.heads
        elif args.write_nsi:
            tracks, cyls, hds = read_nsi_file(args.write_nsi, cylinders=args.cylinders, heads=args.heads)
        else:
            tracks, cyls, hds = read_vgi_file(args.write_vgi, cylinders=args.cylinders, heads=args.heads)

        track_map = {(t["cyl"], t["head"]): t for t in tracks}
        dev = FloptiniSerial(args.port)
        try:
            dev.send_cmd(b"0")  # Recalibrate to Cylinder 0
            cur_cyl = 0
            cur_head = 0
            for cyl in range(cyls):
                for head in range(hds):
                    trk = track_map.get((cyl, head))
                    if trk is None:
                        continue
                    while cur_cyl < cyl:
                        dev.send_cmd(b"+")
                        cur_cyl += 1
                    if cur_head != head:
                        dev.send_cmd(b"h")
                        cur_head = head

                    if args.write_scp:
                        ticks, is_hd = trk["ticks_80ns"], trk["is_hd"]
                        desc = f"SCP raw flux ({'HD' if is_hd else 'DD/FM'})"
                    elif args.write_nsi:
                        ticks = encode_northstar_track(trk["sectors"], is_dd=trk["is_dd"])
                        is_hd = False
                        desc = "10 North Star hard sectors"
                    elif args.write_vgi:
                        ticks = encode_vector_graphic_track(cyl, trk["sectors"])
                        is_hd = False
                        desc = "16 Vector Graphic hard sectors"
                    else:
                        ticks, is_hd = encode_track_from_record(trk, precomp_cyl=args.precomp_cyl)
                        desc = f"{len(trk['sectors'])} sectors"

                    dev.write_track_flux(ticks, is_hd=is_hd)
                    status_msg = f"Cyl {cyl:02d} Head {head}: WROTE {desc} ({len(ticks)} transitions)"

                    if args.verify:
                        if args.write_scp:
                            rb_ticks = dev.capture_flux(hard_sector=args.hard_sector)
                            if len(rb_ticks) < int(len(ticks) * 0.5):
                                raise RuntimeError(
                                    f"Verify failed on Cyl {cyl} Head {head}: read back only {len(rb_ticks)} transitions"
                                )
                            status_msg += f" | VERIFY: {len(rb_ticks)} transitions read back"
                        elif args.write_nsi or args.write_vgi:
                            hs_mode = "nsi" if args.write_nsi else "vgi"
                            hs_total = 10 if args.write_nsi else 16
                            _, hs_res, _ = capture_and_decode_hard_sector_track(
                                dev,
                                mode=hs_mode,
                                expected_cyl=cyl,
                                max_attempts=args.retries,
                                hard_sector=True,
                            )
                            if not hs_res or hs_res[1] != trk["sectors"]:
                                raise RuntimeError(f"Verify failed on Cyl {cyl} Head {head}: hard-sector mismatch")
                            status_msg += f" | VERIFY: {hs_total}/{hs_total} OK"
                        else:
                            _, decoded, _ = capture_and_decode_track(
                                dev,
                                max_attempts=args.retries,
                                expected_sectors=len(trk["sectors"]),
                            )
                            if decoded:
                                _, _, v_secs = decoded
                                good = sum(1 for s in v_secs if s[1] in (0x01, 0x03))
                                status_msg += f" | VERIFY: {good}/{len(trk['sectors'])} OK"
                                if good != len(trk["sectors"]):
                                    raise RuntimeError(
                                        f"Verify failed on Cyl {cyl} Head {head}: only {good}/{len(trk['sectors'])} OK"
                                    )
                            else:
                                raise RuntimeError(f"Verify failed on Cyl {cyl} Head {head}: no valid sync read back")
                    print(status_msg)

            if cur_head != 0:
                dev.send_cmd(b"h")
            print("\nDisk write completed successfully!")
        finally:
            dev.close()
        return



    cylinders = args.cylinders if args.cylinders is not None else 80
    heads = args.heads if args.heads is not None else 2

    dev = FloptiniSerial(args.port)
    try:
        if args.single_track:
            import matplotlib.pyplot as plt
            ticks = dev.capture_flux(hard_sector=args.hard_sector)
            print(f"Captured {len(ticks)} transitions ({np.sum(ticks) * TICK_NS / 1e6:.2f} ms)")
            res = auto_decode_track(ticks)
            if res:
                label, mode, secs = res
                print(f"Auto-Detected: {label} | Sectors: {len(secs)}")
            us = (ticks * TICK_NS) / 1000.0
            plt.hist(us[us <= 14.0], bins=160, range=(1.0, 12.0), edgecolor="black")
            plt.title("Floptini Single-Track Flux Histogram")
            plt.xlabel("Pulse Interval (us)")
            plt.ylabel("Count")
            plt.show()
            return

        dev.send_cmd(b"0")  # Recalibrate to Cylinder 0
        decoded_tracks = []
        raw_hard_tracks = []
        scp_map = {}
        expected_secs = None

        for cyl in range(cylinders):
            if cyl > 0:
                dev.send_cmd(b"+")
            for head in range(heads):
                if head == 1:
                    dev.send_cmd(b"h")

                if args.nsi or args.vgi:
                    hs_mode = "nsi" if args.nsi else "vgi"
                    hs_label = "NORTH STAR" if args.nsi else "VECTOR GRAPHIC"
                    hs_total = 10 if args.nsi else 16
                    ticks, hs_res, attempts = capture_and_decode_hard_sector_track(
                        dev,
                        mode=hs_mode,
                        expected_cyl=cyl,
                        max_attempts=args.retries,
                        hard_sector=True,
                    )
                    scp_map[(cyl, head)] = ticks
                    if hs_res:
                        label, secs = hs_res
                        retry_note = f" [recovered in {attempts} reads]" if attempts > 1 else ""
                        print(f"Cyl {cyl:02d} Head {head}: {label} ({hs_total} hard sectors){retry_note}")
                        raw_hard_tracks.append(secs)
                    else:
                        print(f"Cyl {cyl:02d} Head {head}: NO {hs_label} SYNC ({len(ticks)} transitions)")
                else:
                    ticks, decoded, attempts = capture_and_decode_track(
                        dev,
                        max_attempts=args.retries,
                        expected_sectors=expected_secs,
                        hard_sector=args.hard_sector,
                    )
                    scp_map[(cyl, head)] = ticks
                    if decoded:
                        label, mode, sectors = decoded
                        good = sum(1 for s in sectors if s[1] in (0x01, 0x03))
                        sz_code = sectors[0][3]
                        if expected_secs is None and good == len(sectors):
                            expected_secs = len(sectors)
                        retry_note = f" [recovered in {attempts} reads]" if attempts > 1 else ""
                        print(
                            f"Cyl {cyl:02d} Head {head}: {label:7s} | "
                            f"{good}/{len(sectors)} sectors OK (N={sz_code}){retry_note}"
                        )
                        decoded_tracks.append({
                            "mode": mode,
                            "cyl": cyl,
                            "head": head,
                            "sec_size_code": sz_code,
                            "sectors": sectors,
                        })
                    else:
                        print(f"Cyl {cyl:02d} Head {head}: UNFORMATTED / NON-IBM ({len(ticks)} transitions)")

                if head == 1:
                    dev.send_cmd(b"h")  # Return head select to Side 0 before next step

        if args.img and decoded_tracks:
            write_img_file(args.img, decoded_tracks, cylinders, heads)
        if args.imd and decoded_tracks:
            write_imd_file(args.imd, decoded_tracks, f"Floptini RP2350 Capture ({cylinders} cyl, {heads} head)")
        if args.nsi and raw_hard_tracks:
            write_raw_sector_image(args.nsi, raw_hard_tracks)
        if args.vgi and raw_hard_tracks:
            write_raw_sector_image(args.vgi, raw_hard_tracks)
        if args.scp and scp_map:
            export_scp(args.scp, scp_map, cylinders * heads)

    finally:
        dev.close()

if __name__ == "__main__":
    main()
