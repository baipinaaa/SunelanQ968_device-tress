#!/usr/bin/env python3
"""Pack a TWRP recovery-in-vendor_boot image for Sunelan Q968 (YQ5).

Android 13 GKI keeps the stock boot.img (generic first-stage ramdisk + GKI
kernel).  The TWRP recovery ramdisk is built as the vendor_boot ramdisk
(header v4, lz4 legacy, stock DTB).  This script takes the vendor_boot.img
produced by the AOSP build, verifies its header/ramdisk/DTB/table layout,
and appends the stock vendor_boot vbmeta + AVBf footer, padding to the
104,857,600-byte vendor_boot partition size.

It does not compile anything.
"""
import argparse
import hashlib
import struct
import sys
from pathlib import Path

PAGE = 4096
PART_SIZE = 104857600
HEADER_V4_SIZE = 2128


def align(n, a=PAGE):
    return (n + a - 1) // a * a


def parse_vendor_boot(data: bytes):
    if len(data) < PAGE:
        raise ValueError("vendor_boot image too small")
    if data[:8] != b"VNDRBOOT":
        raise ValueError(f"bad vendor_boot magic: {data[:8]!r}")
    (ver, page, kernel_addr, ramdisk_addr, vrsize) = struct.unpack_from("<IIIII", data, 8)
    cmdline = data[28:28 + 2048].split(b"\0", 1)[0].decode("ascii", "replace")
    tags_addr = struct.unpack_from("<I", data, 2076)[0]
    name = data[2080:2096].split(b"\0", 1)[0].decode("ascii", "replace")
    hsize, dtbsize = struct.unpack_from("<II", data, 2096)
    dtbaddr = struct.unpack_from("<Q", data, 2104)[0]
    tsize, tnum, tesize, bcsize = struct.unpack_from("<IIII", data, 2112)
    if ver != 4:
        raise ValueError(f"expected vendor_boot header v4, got {ver}")
    if page != PAGE:
        raise ValueError(f"unexpected page size {page}")
    if hsize != HEADER_V4_SIZE:
        raise ValueError(f"unexpected header size {hsize}")
    if tesize != 108:
        raise ValueError(f"unexpected table entry size {tesize}")
    if tsize != tnum * tesize:
        raise ValueError(f"table size {tsize} != {tnum}*{tesize}")

    vr_off = page
    dtb_off = align(vr_off + vrsize, page)
    table_off = align(dtb_off + dtbsize, page)
    bootconfig_off = align(table_off + tsize, page)
    content_end = align(bootconfig_off + bcsize, page)

    entries = []
    for i in range(tnum):
        off = table_off + i * tesize
        rsize, roff, rtype = struct.unpack_from("<III", data, off)
        rname = data[off + 12:off + 32].split(b"\0", 1)[0].decode("ascii", "replace")
        board_id = data[off + 32:off + 108]
        if roff + rsize > vrsize:
            raise ValueError(f"table entry {i} exceeds vendor ramdisk size")
        entries.append({"size": rsize, "offset": roff, "type": rtype, "name": rname,
                        "board_id": board_id.hex()})

    if vrsize == 0:
        raise ValueError("vendor ramdisk is empty")
    if dtbsize == 0:
        raise ValueError("DTB is empty")

    return {
        "version": ver, "page": page,
        "kernel_addr": kernel_addr, "ramdisk_addr": ramdisk_addr,
        "tags_addr": tags_addr, "dtb_addr": dtbaddr,
        "cmdline": cmdline, "name": name, "header_size": hsize,
        "vrsize": vrsize, "dtbsize": dtbsize, "tsize": tsize,
        "tnum": tnum, "tesize": tesize, "bcsize": bcsize,
        "vr_off": vr_off, "dtb_off": dtb_off, "table_off": table_off,
        "bootconfig_off": bootconfig_off, "content_end": content_end,
        "entries": entries,
        "ramdisk": data[vr_off:vr_off + vrsize],
        "dtb": data[dtb_off:dtb_off + dtbsize],
    }


def make_footer(image_end, vbmeta_size):
    foot = bytearray(64)
    foot[0:4] = b"AVBf"
    struct.pack_into(">II", foot, 4, 1, 0)
    struct.pack_into(">QQQ", foot, 12, image_end, image_end, vbmeta_size)
    return bytes(foot)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--built-vendor-boot", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--vbmeta", help="stock vendor_boot vbmeta blob (2240 B)")
    g.add_argument("--stock-vendor-boot", help="extract stock vbmeta from a full stock vendor_boot image")
    ap.add_argument("--dtb", help="expected DTB blob (stock vendor_boot DTB)")
    ap.add_argument("--output", required=True)
    ap.add_argument("--part-size", type=int, default=PART_SIZE)
    ap.add_argument("--inspect-only", action="store_true")
    a = ap.parse_args()

    built_data = Path(a.built_vendor_boot).read_bytes()
    info = parse_vendor_boot(built_data)
    content_end = info["content_end"]
    if len(built_data) < content_end:
        raise SystemExit(f"built vendor_boot truncated: {len(built_data)} < {content_end}")

    if a.dtb:
        dtb = Path(a.dtb).read_bytes()
        if info["dtb"] != dtb:
            raise SystemExit("built vendor_boot DTB does not match expected stock DTB")
    if a.vbmeta:
        vb = Path(a.vbmeta).read_bytes()
    else:
        stock = parse_vendor_boot(Path(a.stock_vendor_boot).read_bytes())
        # stock vendor_boot: vbmeta sits right after aligned content end
        off = stock["content_end"]
        # stock footer gives exact vb size
        sf = Path(a.stock_vendor_boot).read_bytes()
        vb_off, vb_size = struct.unpack_from(">QQQ", sf, len(sf) - 64 + 12)[1:]
        vb = sf[vb_off:vb_off + vb_size]
    if vb[:4] != b"AVB0":
        raise SystemExit(f"vbmeta magic is not AVB0: {vb[:4]!r}")

    if content_end + len(vb) + 64 > a.part_size:
        raise SystemExit(f"image+vbmeta does not fit in {a.part_size} bytes")

    print(f"built vendor_boot: size={len(built_data)} content_end={content_end} "
          f"vrsize={info['vrsize']} dtbsize={info['dtbsize']} "
          f"table={info['tnum']}x{info['tesize']} bootconfig={info['bcsize']}")
    print(f"header: version={info['version']} page={info['page']} "
          f"kernel_addr=0x{info['kernel_addr']:x} ramdisk_addr=0x{info['ramdisk_addr']:x} "
          f"tags_addr=0x{info['tags_addr']:x} dtb_addr=0x{info['dtb_addr']:x} "
          f"cmdline={info['cmdline']!r}")
    for i, e in enumerate(info["entries"]):
        print(f"  entry[{i}]: size={e['size']} offset={e['offset']} type={e['type']} name={e['name']!r}")
    print(f"ramdisk sha256={hashlib.sha256(info['ramdisk']).hexdigest()[:16]} "
          f"dtb sha256={hashlib.sha256(info['dtb']).hexdigest()[:16]} "
          f"vbmeta size={len(vb)} sha256={hashlib.sha256(vb).hexdigest()[:16]}")

    if a.inspect_only:
        return

    out = bytearray(a.part_size)
    out[0:content_end] = built_data[0:content_end]
    out[content_end:content_end + len(vb)] = vb
    foot = make_footer(content_end, len(vb))
    out[a.part_size - 64:a.part_size] = foot

    Path(a.output).parent.mkdir(parents=True, exist_ok=True)
    Path(a.output).write_bytes(out)

    # Self-check output.
    chk = parse_vendor_boot(bytes(out))
    assert chk["ramdisk"] == info["ramdisk"]
    assert chk["dtb"] == info["dtb"]
    assert out[content_end:content_end + len(vb)] == vb
    assert out[-64:] == foot
    print(f"output: {a.output} size={len(out)} content_end={content_end} "
          f"vbmeta_off={content_end} sha256={hashlib.sha256(out).hexdigest()}")


if __name__ == "__main__":
    main()
