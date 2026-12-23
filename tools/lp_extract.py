#!/usr/bin/env python3
"""Read-only liblp logical-partition extractor for Android 13 UMS9620 super.bin.

Exports A-slot logical partitions to ext4 images and extracts key text files
from system_a (without writing the full 2.65 GB image).
"""
import argparse
import hashlib
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ext4 import Ext4
from erofs import Erofs, LpPartitionReader

LP_GEOMETRY_MAGIC = 0x616C4467
LP_HEADER_MAGIC = 0x414C5030
SUPER_DEFAULT = r'E:\桌面\老人机\2-展讯T157深刷工具\BF\super.bin'
SECTOR = 512

KEY_EXT = {'.rc', '.prop', '.xml', '.conf', '.txt', '.json', '.fstab', '.cil',
           '.pcf', '.idc', '.kl', '.sh', '.policy', '.te'}
KEY_NAMES = {'init', 'init.rc', 'default.prop', 'build.prop', 'ueventd.rc',
             'plat_property_contexts', 'property_contexts', 'vendor_property_contexts',
             'plat_seapp_contexts', 'seapp_contexts', 'manifest.xml',
             'compatibility_matrix.xml', 'task_profiles.json', 'media_codecs.xml'}


class Lp:
    def __init__(self, path):
        self.path = path
        self.f = open(path, 'rb')
        self._load()

    def _read(self, off, size):
        self.f.seek(off)
        d = self.f.read(size)
        if len(d) != size:
            raise IOError('short read at %d' % off)
        return d

    def _load(self):
        g = self._read(4096, 52)
        magic, gsize = struct.unpack_from('<II', g, 0)
        if magic != LP_GEOMETRY_MAGIC:
            raise ValueError('bad LP geometry magic %#x' % magic)
        self.metadata_max_size, self.metadata_slot_count, self.logical_block_size = struct.unpack_from('<3I', g, 40)
        self.geometry_size = gsize
        # Slot 0 metadata lives at 4096 + 2*4096 per standard super layout on this device;
        # try a few candidate offsets to be safe.
        base_candidates = [4096 + 2 * 4096, 4096 + 4096, 4096 * 4]
        for base in base_candidates:
            h = self._read(base, 256)
            if struct.unpack_from('<I', h, 0)[0] == LP_HEADER_MAGIC:
                self.meta_off = base
                break
        else:
            raise ValueError('no LP metadata header found')
        h = self._read(self.meta_off, 256)
        magic, major, minor, hsize = struct.unpack_from('<IHHI', h, 0)
        h_ck, tables_size, t_ck = h[12:44], struct.unpack_from('<I', h, 44)[0], h[48:80]
        check = bytearray(h[:hsize])
        check[12:44] = b'\0' * 32
        self.checksum_ok = (hashlib.sha256(check).digest() == h_ck)
        self.version = '%d.%d' % (major, minor)
        self.header_size = hsize
        self.tables_size = tables_size
        self.tables_off = self.meta_off + hsize
        tables = self._read(self.tables_off, tables_size)
        self.tables_checksum_ok = (hashlib.sha256(tables).digest() == t_ck)
        descs = {}
        for i, name in enumerate(['partitions', 'extents', 'groups', 'block_devices']):
            o = 80 + i * 12
            descs[name] = struct.unpack_from('<3I', h, o)
        self.partitions = []
        off, num, esz = descs['partitions']
        for i in range(num):
            d = tables[off + i * esz: off + (i + 1) * esz]
            name = d[:36].split(b'\0')[0].decode()
            attrs, first, n, group = struct.unpack_from('<4I', d, 36)
            self.partitions.append({'name': name, 'attrs': attrs, 'first_extent': first,
                                    'num_extents': n, 'group': group})
        self.extents = []
        off, num, esz = descs['extents']
        for i in range(num):
            d = tables[off + i * esz: off + (i + 1) * esz]
            ns, tt, td, tsrc = struct.unpack_from('<QIQI', d, 0)
            self.extents.append({'sectors': ns, 'type': tt, 'target_data': td, 'target_source': tsrc})

    def part_extents(self, name):
        for p in self.partitions:
            if p['name'] == name:
                exts = self.extents[p['first_extent']:p['first_extent'] + p['num_extents']]
                return p, exts
        return None, None

    def export_image(self, name, out_path):
        p, exts = self.part_extents(name)
        if p is None:
            raise KeyError(name)
        total = sum(e['sectors'] for e in exts) * SECTOR
        written = 0
        with open(out_path, 'wb') as out:
            for e in exts:
                if e['type'] != 0:
                    raise ValueError('unsupported extent type %d' % e['type'])
                remaining = e['sectors'] * SECTOR
                off = e['target_data'] * SECTOR
                self.f.seek(off)
                while remaining:
                    chunk = self.f.read(min(remaining, 8 * 1024 * 1024))
                    if not chunk:
                        raise IOError('short read exporting %s' % name)
                    out.write(chunk)
                    remaining -= len(chunk)
                    written += len(chunk)
        return written

    def open_partition_ext4(self, name, tmp_dir='twrp/extract/.tmp'):
        """Open partition via a temporary image file (needed for system_a)."""
        os.makedirs(tmp_dir, exist_ok=True)
        path = os.path.join(tmp_dir, name + '.img')
        self.export_image(name, path)
        return Ext4(path), path

    def close(self):
        self.f.close()


def extract_key_files(super_path, out_dir, part='system_a'):
    lp = Lp(super_path)
    fs = None
    try:
        reader = LpPartitionReader(lp, part)
        fs = Erofs(reader)
        os.makedirs(out_dir, exist_ok=True)
        count = 0
        total = 0
        for path, nid, mode, info in fs.walk():
            if mode != 0x8000:
                continue
            base = os.path.basename(path)
            ext = os.path.splitext(base)[1].lower()
            if base in KEY_NAMES or base.startswith('fstab') or ext in KEY_EXT:
                if info['size'] > 2 * 1024 * 1024:
                    continue
                data = fs.read_file(info)
                dest = os.path.join(out_dir, path.lstrip('/'))
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, 'wb') as f:
                    f.write(data)
                count += 1
                total += len(data)
        print('system_keys: %d files, %.1f MB' % (count, total / 1048576))
    finally:
        if fs is not None:
            fs.close()
        lp.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--super', default=SUPER_DEFAULT)
    ap.add_argument('--out', default=r'G:\AIWORK\SunelanQ968\twrp\extract')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--images', default='vendor_a,odm_a,product_a,system_ext_a,vendor_dlkm_a')
    ap.add_argument('--skip-images', action='store_true')
    ap.add_argument('--system-keys', action='store_true')
    args = ap.parse_args()
    lp = Lp(args.super)
    print('LP version %s, metadata@%d, slots=%d, max=%d, lbs=%d, header_ck=%s, tables_ck=%s' % (
        lp.version, lp.meta_off, lp.metadata_slot_count, lp.metadata_max_size,
        lp.logical_block_size, lp.checksum_ok, lp.tables_checksum_ok))
    for p in lp.partitions:
        exts = lp.extents[p['first_extent']:p['first_extent'] + p['num_extents']]
        total_sectors = sum(e['sectors'] for e in exts)
        print('%-16s attrs=%#x extents=%d sectors=%d (%.1f MiB) first_extent=%d' % (
            p['name'], p['attrs'], p['num_extents'], total_sectors,
            total_sectors * SECTOR / 1048576.0, p['first_extent']))
        for e in exts:
            print('    extent sectors=%d type=%d target_data=%d (byte %d)' % (
                e['sectors'], e['type'], e['target_data'], e['target_data'] * SECTOR))
    if args.list:
        return
    super_out = os.path.join(args.out, 'super')
    os.makedirs(super_out, exist_ok=True)
    if not args.skip_images:
        os.makedirs(os.path.join(args.out, 'super'), exist_ok=True)
        for name in [x for x in args.images.split(',') if x]:
            out_path = os.path.join(super_out, name + '.img')
            if os.path.exists(out_path):
                print('skip existing', out_path)
                continue
            n = lp.export_image(name, out_path)
            print('exported %s -> %s (%d bytes)' % (name, out_path, n))
            with open(out_path, 'rb') as f:
                h = f.read(8)
                print('    magic:', h.hex())
    lp.close()
    if args.system_keys:
        extract_key_files(args.super, os.path.join(args.out, 'system_keys'))


if __name__ == '__main__':
    main()
