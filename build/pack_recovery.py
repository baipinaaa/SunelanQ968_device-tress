#!/usr/bin/env python3
"""Pack a TWRP recovery-as-boot image for Sunelan Q968 (YQ5).

Inputs:
  --stock-boot      project boot.img (kernel + os_version + stock vbmeta/footer source)
  --recovery-image  TWRP-built recovery.img (only its ramdisk is used)
    OR --ramdisk      raw TWRP ramdisk (e.g. cpio/lz4) directly

Output boot header v4: kernel from stock-boot, ramdisk from TWRP,
optional stock embedded vbmeta + AVBf footer (64 MiB partition layout).
This script does not compile anything; it only packs existing binaries.
"""
import argparse
import hashlib
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_boot import PAGE, align, parse_boot  # noqa: E402

PART_SIZE = 67108864  # 64 MiB boot partition


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stock-boot", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--recovery-image")
    g.add_argument("--ramdisk")
    ap.add_argument("--output", required=True)
    ap.add_argument("--vbmeta-mode", choices=("stock", "none"), default="stock")
    ap.add_argument("--part-size", type=int, default=PART_SIZE)
    a = ap.parse_args()

    stock = parse_boot(Path(a.stock_boot).read_bytes())
    kernel = stock["kernel"]
    kernel_size = len(kernel)
    if not kernel:
        raise SystemExit("stock kernel is empty")

    if a.recovery_image:
        rec = parse_boot(Path(a.recovery_image).read_bytes())
        ramdisk = rec["ramdisk"]
    else:
        ramdisk = Path(a.ramdisk).read_bytes()
    ramdisk_size = len(ramdisk)
    if not ramdisk:
        raise SystemExit("TWRP ramdisk is empty")

    # Header v4: copy stock header (os_version, cmdline, header_version=4, ...)
    header = bytearray(Path(a.stock_boot).read_bytes()[:PAGE])
    if header[:8] != b"ANDROID!":
        raise SystemExit("bad ANDROID! magic")
    hver = struct.unpack_from("<I", header, 40)[0]
    if hver != 4:
        raise SystemExit(f"stock boot header version is {hver}, expected 4")
    struct.pack_into("<II", header, 8, kernel_size, ramdisk_size)
    # signature_size (uint32 at 1580 in v4 header) must be 0 for our unsigned image
    struct.pack_into("<I", header, 1580, 0)

    out = bytearray(a.part_size)
    out[0:PAGE] = header[:PAGE]
    koff = PAGE
    out[koff:koff + kernel_size] = kernel
    roff = align(koff + kernel_size)
    out[roff:roff + ramdisk_size] = ramdisk
    image_end = align(roff + ramdisk_size)
    if image_end > a.part_size:
        raise SystemExit(f"image too large: {image_end} > {a.part_size}")

    if a.vbmeta_mode == "stock":
        if stock["vbmeta"] is None or stock["footer"] is None:
            raise SystemExit("stock boot has no AVBf footer/vbmeta")
        vb = stock["vbmeta"]
        if vb[:4] != b"AVB0":
            raise SystemExit("embedded vbmeta magic is not AVB0")
        if image_end + len(vb) + 64 > a.part_size:
            raise SystemExit("vbmeta does not fit in boot partition")
        out[image_end:image_end + len(vb)] = vb
        foot = bytearray(64)
        foot[0:4] = b"AVBf"
        struct.pack_into(">II", foot, 4, 1, 0)
        struct.pack_into(">QQQ", foot, 12, image_end, image_end, len(vb))
        out[a.part_size - 64:a.part_size] = foot
        print(f"vbmeta=stock offset={image_end} size={len(vb)} "
              f"sha256={hashlib.sha256(vb).hexdigest()[:16]}")
    else:
        print("vbmeta=none (pure boot image, no AVBf footer)")

    Path(a.output).parent.mkdir(parents=True, exist_ok=True)
    Path(a.output).write_bytes(out)

    # Self-check by re-parsing.
    chk = parse_boot(bytes(out))
    assert chk["kernel"] == kernel
    assert chk["ramdisk"] == ramdisk
    assert chk["header_version"] == 4
    if a.vbmeta_mode == "stock":
        assert chk["vbmeta"] == stock["vbmeta"]
    print(f"kernel:  {kernel_size} B md5={hashlib.md5(kernel).hexdigest()}")
    print(f"ramdisk: {ramdisk_size} B md5={hashlib.md5(ramdisk).hexdigest()} off={roff}")
    print(f"output:  {a.output} size={len(out)} image_end={image_end} "
          f"sha256={hashlib.sha256(out).hexdigest()}")


if __name__ == "__main__":
    main()
