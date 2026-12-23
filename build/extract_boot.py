#!/usr/bin/env python3
"""Inspect/extract an Android boot image (header v3/v4, page 4096).

Used by the GitHub Actions workflow to obtain the kernel Image from the
project-provided boot.img and by pack_recovery.py to read embedded vbmeta.
"""
import argparse
import hashlib
import struct
from pathlib import Path

PAGE = 4096


def align(x, a=PAGE):
    return (x + a - 1) // a * a


def parse_boot(data: bytes):
    if data[:8] != b"ANDROID!":
        raise ValueError("not an Android boot image")
    kernel_size, ramdisk_size, os_version, header_size = struct.unpack_from("<IIII", data, 8)
    header_version = struct.unpack_from("<I", data, 40)[0]
    cmdline = data[44:44 + 1536].split(b"\0", 1)[0].decode("utf-8", "replace")
    if header_version not in (3, 4):
        raise ValueError(f"unsupported boot header version {header_version} (need v3/v4)")
    off = PAGE
    kernel = data[off:off + kernel_size]
    off = align(off + kernel_size)
    ramdisk = data[off:off + ramdisk_size]
    image_end = align(off + ramdisk_size)
    footer = None
    vbmeta = None
    if len(data) >= 64 and data[-64:-60] == b"AVBf":
        orig_size, vb_off, vb_size = struct.unpack_from(">QQQ", data, len(data) - 64 + 12)
        footer = {"orig_size": orig_size, "vbmeta_offset": vb_off, "vbmeta_size": vb_size}
        vbmeta = data[vb_off:vb_off + vb_size]
    return {
        "header_size": header_size,
        "header_version": header_version,
        "kernel_size": kernel_size,
        "ramdisk_size": ramdisk_size,
        "os_version": os_version,
        "cmdline": cmdline,
        "kernel": kernel,
        "ramdisk": ramdisk,
        "image_end": image_end,
        "footer": footer,
        "vbmeta": vbmeta,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--boot", required=True)
    ap.add_argument("--kernel-out")
    ap.add_argument("--ramdisk-out")
    ap.add_argument("--vbmeta-out")
    ap.add_argument("--inspect", action="store_true")
    a = ap.parse_args()
    data = Path(a.boot).read_bytes()
    info = parse_boot(data)
    print(f"boot={a.boot} size={len(data)} header=v{info['header_version']} "
          f"header_size={info['header_size']} kernel={info['kernel_size']} "
          f"ramdisk={info['ramdisk_size']} os_version=0x{info['os_version']:08x} "
          f"cmdline={info['cmdline']!r}")
    if info["footer"]:
        print(f"footer={info['footer']} vbmeta_sha256={hashlib.sha256(info['vbmeta']).hexdigest()[:16]}")
    if a.inspect:
        return
    if a.kernel_out:
        Path(a.kernel_out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.kernel_out).write_bytes(info["kernel"])
        print(f"wrote kernel {a.kernel_out} md5={hashlib.md5(info['kernel']).hexdigest()}")
    if a.ramdisk_out:
        Path(a.ramdisk_out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.ramdisk_out).write_bytes(info["ramdisk"])
        print(f"wrote ramdisk {a.ramdisk_out} md5={hashlib.md5(info['ramdisk']).hexdigest()}")
    if a.vbmeta_out and info["vbmeta"] is not None:
        Path(a.vbmeta_out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.vbmeta_out).write_bytes(info["vbmeta"])
        print(f"wrote vbmeta {a.vbmeta_out} size={len(info['vbmeta'])}")


if __name__ == "__main__":
    main()
