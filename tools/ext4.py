#!/usr/bin/env python3
"""Minimal read-only ext4 reader (extents + classic block maps, htree dirs)."""
import os
import struct


class Ext4:
    def __init__(self, path):
        self.path = path
        self.f = open(path, 'rb')
        sb = self._read(1024, 1024)
        if struct.unpack_from('<H', sb, 0x38)[0] != 0xEF53:
            raise ValueError('not ext4: %s' % path)
        self.sb = sb
        self.inodes_count = struct.unpack_from('<I', sb, 0x0)[0]
        self.blocks_count = struct.unpack_from('<I', sb, 0x4)[0]
        log_bs = struct.unpack_from('<I', sb, 0x18)[0]
        self.block_size = 1024 << log_bs
        self.blocks_per_group = struct.unpack_from('<I', sb, 0x20)[0]
        self.inodes_per_group = struct.unpack_from('<I', sb, 0x28)[0]
        self.rev = struct.unpack_from('<I', sb, 0x4C)[0]
        self.inode_size = struct.unpack_from('<H', sb, 0x58)[0] if self.rev else 128
        self.feature_compat = struct.unpack_from('<I', sb, 0x5C)[0]
        self.feature_incompat = struct.unpack_from('<I', sb, 0x60)[0]
        self.feature_ro_compat = struct.unpack_from('<I', sb, 0x64)[0]
        self.desc_size = 32
        if self.feature_incompat & 0x80:  # 64bit
            self.desc_size = struct.unpack_from('<H', sb, 0xFE)[0] or 64
        self.groups = (self.blocks_count - 1) // self.blocks_per_group + 1
        self._inode_tables = {}

    def _read(self, off, size):
        self.f.seek(off)
        d = self.f.read(size)
        if len(d) != size:
            raise IOError('short read at %d (%d/%d)' % (off, len(d), size))
        return d

    def _read_block(self, blk, count=1):
        return self._read(blk * self.block_size, self.block_size * count)

    def _group_desc(self, g):
        gdt = 1024 + self.block_size if self.block_size > 1024 else 2048
        d = self._read(gdt + g * self.desc_size, self.desc_size)
        # bg_inode_table_lo offset 8, bg_inode_bitmap_lo 4, bg_block_bitmap_lo 0
        it_lo = struct.unpack_from('<I', d, 8)[0]
        it_hi = struct.unpack_from('<I', d, 40)[0] if self.desc_size >= 64 else 0
        return (it_hi << 32) | it_lo

    def _inode(self, ino):
        if ino < 1 or ino > self.inodes_count:
            raise ValueError('bad inode %d' % ino)
        g = (ino - 1) // self.inodes_per_group
        idx = (ino - 1) % self.inodes_per_group
        tbl = self._inode_tables.setdefault(g, self._group_desc(g))
        off = tbl * self.block_size + idx * self.inode_size
        return self._read(off, self.inode_size)

    def inode_info(self, ino):
        d = self._inode(ino)
        mode = struct.unpack_from('<H', d, 0)[0]
        size = struct.unpack_from('<I', d, 4)[0]
        if mode & 0xF000 == 0x8000:  # regular file: i_size_high
            size |= struct.unpack_from('<I', d, 0x6C)[0] << 32
        flags = struct.unpack_from('<I', d, 0x20)[0]
        return {'mode': mode, 'size': size, 'flags': flags, 'raw': d}

    def _ext2_block_map(self, ino: bytes, block_idx):
        ptrs = struct.unpack_from('<15I', ino, 0x28)
        bs = self.block_size
        per = bs // 4
        if block_idx < 12:
            return ptrs[block_idx]
        idx = block_idx - 12
        if idx < per:
            return struct.unpack('<I', self._read_block(ptrs[12], 1)[idx * 4:idx * 4 + 4])[0]
        idx -= per
        if idx < per * per:
            b = self._read_block(ptrs[13], 1)
            p = struct.unpack_from('<I', b, (idx // per) * 4)[0]
            if not p:
                return 0
            return struct.unpack_from('<I', self._read_block(p, 1), (idx % per) * 4)[0]
        idx -= per * per
        b = self._read_block(ptrs[14], 1)
        p = struct.unpack_from('<I', b, (idx // (per * per)) * 4)[0]
        b2 = self._read_block(p, 1)
        p2 = struct.unpack_from('<I', b2, ((idx // per) % per) * 4)[0]
        return struct.unpack_from('<I', self._read_block(p2, 1), (idx % per) * 4)[0]

    def _extents(self, data, depth_limit=8):
        """Yield (logical_block, length, physical_block) from an extent tree node."""
        if depth_limit <= 0:
            return
        magic, entries, maxe, depth = struct.unpack_from('<HHHH', data, 0)
        if magic != 0xF30A:
            raise ValueError('bad extent magic %#x' % magic)
        if depth == 0:
            for i in range(entries):
                o = 12 + i * 12
                ee_block, ee_len, ee_start_hi, ee_start_lo = struct.unpack_from('<IHHI', data, o)
                uninit = ee_len > 32768
                if uninit:
                    ee_len -= 32768
                if ee_len == 0:
                    continue
                yield ee_block, ee_len, (ee_start_hi << 32) | ee_start_lo, uninit
        else:
            for i in range(entries):
                o = 12 + i * 12
                ei_block, leaf_lo, leaf_hi, _ = struct.unpack_from('<IIHH', data, o)
                leaf = (leaf_hi << 32) | leaf_lo
                child = self._read_block(leaf, 1)
                yield from self._extents(child, depth_limit - 1)

    def _extent_list(self, inode_raw):
        if not (struct.unpack_from('<I', inode_raw, 0x20)[0] & 0x80000):
            return None
        return list(self._extents(inode_raw[0x28:0x28 + 60]))

    def read_file(self, ino):
        info = self.inode_info(ino)
        size = info['size']
        raw = info['raw']
        mode = info['mode']
        if mode & 0xF000 == 0xA000:  # symlink
            if size <= 60 and not (info['flags'] & 0x80000):
                return raw[0x28:0x28 + size]
        ext = self._extent_list(raw)
        out = bytearray()
        remaining = size
        if ext is not None:
            ext.sort()
            cur = 0
            for logical, length, phys, uninit in ext:
                start_byte = logical * self.block_size
                if start_byte > cur and remaining > 0:
                    # sparse hole
                    hole = min(start_byte - cur, remaining)
                    out.extend(b'\0' * hole)
                    cur += hole
                    remaining -= hole
                if remaining <= 0:
                    break
                if start_byte < cur:
                    # overlapping extents (shouldn't happen)
                    continue
                nbytes = min(length * self.block_size, remaining)
                if uninit:
                    out.extend(b'\0' * nbytes)
                else:
                    out.extend(self._read(phys * self.block_size, nbytes))
                cur += nbytes
                remaining -= nbytes
        else:
            nblocks = (size + self.block_size - 1) // self.block_size
            for b in range(nblocks):
                p = self._ext2_block_map(raw, b) if b < nblocks else 0
                want = min(self.block_size, remaining)
                if p:
                    out.extend(self._read(p * self.block_size, want))
                else:
                    out.extend(b'\0' * want)
                remaining -= want
                if remaining <= 0:
                    break
        return bytes(out[:size])

    def readlink(self, ino):
        info = self.inode_info(ino)
        if info['mode'] & 0xF000 != 0xA000:
            raise ValueError('not symlink')
        return self.read_file(ino).decode('utf-8', 'surrogateescape')

    def listdir(self, ino):
        """Return dict name -> (ino, file_type). Works for linear and htree dirs."""
        info = self.inode_info(ino)
        if info['mode'] & 0xF000 != 0x4000:
            raise ValueError('not dir')
        size = info['size']
        raw = info['raw']
        ext = self._extent_list(raw)
        bs = self.block_size
        entries = {}
        if ext is not None:
            blocks = []
            for logical, length, phys, uninit in ext:
                if uninit:
                    continue
                blocks.extend(range(phys, phys + length))
        else:
            blocks = [self._ext2_block_map(raw, b) for b in range((size + bs - 1) // bs)]
        for phys in blocks:
            if not phys:
                continue
            b = self._read_block(phys, 1)
            o = 0
            while o + 8 <= bs:
                e_ino, rec_len, name_len, ft = struct.unpack_from('<IHBB', b, o)
                if rec_len < 8 or rec_len > bs - o or rec_len % 4 != 0:
                    break
                if name_len > rec_len - 8 or name_len > 255:
                    break
                name = b[o + 8:o + 8 + name_len]
                if e_ino and name not in (b'.', b'..') and b'\0' not in name:
                    try:
                        entries[name.decode('utf-8', 'surrogateescape')] = (e_ino, ft)
                    except Exception:
                        pass
                o += rec_len
        return entries

    def lookup(self, path, root=2):
        ino = root
        parts = [p for p in path.split('/') if p]
        for p in parts:
            d = self.listdir(ino)
            if p not in d:
                return None
            ino = d[p][0]
        return ino

    def walk(self, root_ino=2, prefix=''):
        d = self.listdir(root_ino)
        for name, (ino, ft) in d.items():
            p = prefix + '/' + name
            mode = struct.unpack_from('<H', self._inode(ino), 0)[0] & 0xF000
            yield p, ino, mode
            if mode == 0x4000:
                yield from self.walk(ino, p)

    def close(self):
        self.f.close()
