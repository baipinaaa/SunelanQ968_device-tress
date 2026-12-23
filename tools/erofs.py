#!/usr/bin/env python3
"""Read-only EROFS (LZ4 fixed-output / legacy compression) extractor.

Format matches Linux 5.4 fs/erofs (used by baseline kernel for Android 13 Q968).
"""
import argparse
import os
import struct
import sys

EROFS_SUPER_OFFSET = 1024
EROFS_MAGIC = 0xE0F5E1E2
BLKSIZ = 4096


class ErofsError(Exception):
    pass


def lz4_decompress_block(data, expected):
    """Decompress an LZ4 raw block with zero padding. Returns bytes (>= expected)."""
    out = bytearray()
    i = 0
    n = len(data)
    while i < n and len(out) < expected:
        token = data[i]
        i += 1
        litlen = token >> 4
        if litlen == 15:
            while True:
                b = data[i]
                i += 1
                litlen += b
                if b != 255:
                    break
        if litlen:
            if i + litlen > n:
                raise ErofsError('lz4 literal overrun')
            out += data[i:i + litlen]
            i += litlen
        if len(out) >= expected:
            break
        if i + 2 > n:
            break
        offset = data[i] | (data[i + 1] << 8)
        i += 2
        if offset == 0:
            break
        matchlen = token & 15
        if matchlen == 15:
            while True:
                b = data[i]
                i += 1
                matchlen += b
                if b != 255:
                    break
        matchlen += 4
        start = len(out) - offset
        if start < 0:
            raise ErofsError('lz4 bad offset')
        if matchlen <= offset:
            out += out[start:start + matchlen]
        else:
            pattern = bytes(out[start:len(out)])
            reps, rem = divmod(matchlen, offset)
            out += pattern * reps + pattern[:rem]
    return bytes(out)


class Erofs:
    def __init__(self, img):
        if hasattr(img, 'read_at'):
            self.img = img
        else:
            self.img = open(img, 'rb')
            self._close = True
        sb = self.pread(EROFS_SUPER_OFFSET, 128)
        magic, checksum, compat = struct.unpack_from('<III', sb, 0)
        if magic != EROFS_MAGIC:
            raise ErofsError('bad erofs magic %#x' % magic)
        self.compat = compat
        self.blkszbits = sb[12]
        self.sb_extslots = sb[13]
        self.root_nid = struct.unpack_from('<H', sb, 14)[0]
        self.inos = struct.unpack_from('<Q', sb, 16)[0]
        self.blocks = struct.unpack_from('<I', sb, 36)[0]
        self.meta_blkaddr = struct.unpack_from('<I', sb, 40)[0]
        self.xattr_blkaddr = struct.unpack_from('<I', sb, 44)[0]
        self.incompat = struct.unpack_from('<I', sb, 80)[0]
        self.bs = 1 << self.blkszbits
        if self.bs != BLKSIZ:
            raise ErofsError('unsupported block size %d' % self.bs)
        self._inode_cache = {}

    def close(self):
        if getattr(self, '_close', False):
            self.img.close()

    def pread(self, off, size):
        if hasattr(self.img, 'read_at'):
            return self.img.read_at(off, size)
        self.img.seek(off)
        d = self.img.read(size)
        if len(d) != size:
            raise ErofsError('short read at %d' % off)
        return d

    def iloc(self, nid):
        return self.meta_blkaddr * self.bs + (nid << 5)

    def inode(self, nid):
        if nid in self._inode_cache:
            return self._inode_cache[nid]
        off = self.iloc(nid)
        raw = self.pread(off, 64)
        fmt, xattr = struct.unpack_from('<HH', raw, 0)
        version = fmt & 1
        datalayout = (fmt >> 1) & 7
        if version == 0:
            mode, nlink, size, res, i_u, ino, uid, gid = struct.unpack_from('<HHIIIIHH', raw, 4)
            isize = 32
        else:
            mode, res = struct.unpack_from('<HH', raw, 4)
            size, i_u, ino, uid, gid = struct.unpack_from('<QIIII', raw, 8)
            nlink = struct.unpack_from('<I', raw, 44)[0]
            isize = 64
        xsize = 0 if xattr == 0 else 12 + 4 * (xattr - 1)
        info = {'nid': nid, 'iloc': off, 'version': version, 'datalayout': datalayout,
                'xattr': xattr, 'xsize': xsize, 'isize': isize, 'mode': mode,
                'nlink': nlink, 'size': size, 'u': i_u, 'ino': ino, 'uid': uid, 'gid': gid}
        info['meta_end'] = off + isize + xsize
        self._inode_cache[nid] = info
        return info

    def _data_raw(self, info, start, length):
        """Read plain/inline data (uncompressed layouts)."""
        if length <= 0:
            return b''
        size = info['size']
        layout = info['datalayout']
        bs = self.bs
        if layout == 0:  # plain
            return self.pread(info['u'] * bs + start, length)
        if layout == 2:  # flat inline: last block inline
            nblocks = (size + bs - 1) // bs
            lastblk = nblocks - 1
            first_bytes = lastblk * bs
            out = bytearray()
            if start < first_bytes:
                n = min(length, first_bytes - start)
                out += self.pread(info['u'] * bs + start, n)
                start += n
                length -= n
            if length > 0:
                inoff = info['meta_end'] + (start - first_bytes)
                out += self.pread(inoff, length)
            return bytes(out)
        raise ErofsError('layout %d not raw' % layout)

    def _compressed_index(self, info, lcn):
        """Return (type, clusterofs, pblk_or_delta0)."""
        layout = info['datalayout']
        if layout == 1:
            # legacy VLE, fixed 8-byte indexes, no map header
            base = info['iloc'] + info['isize'] + info['xsize']
            pos = ((base + 7) & ~7) + 16 + lcn * 8
            d = self.pread(pos, 8)
            advise, cofs = struct.unpack_from('<HH', d, 0)
            t = advise & 3
            if t == 2:
                delta0, _ = struct.unpack_from('<HH', d, 4)
                return t, 4096, delta0
            pblk = struct.unpack_from('<I', d, 4)[0]
            return t, cofs, pblk
        if layout != 3:
            raise ErofsError('unknown compressed layout %d' % layout)
        pos = (info['iloc'] + info['isize'] + info['xsize'] + 7) & ~7
        hdr = self.pread(pos, 8)
        h_res, h_advise, h_alg, h_clusterbits = struct.unpack_from('<IHBB', hdr, 0)
        # Note: h_reserved1 is not used by this kernel version; struct is 8 bytes.
        # Layout: u32 reserved, u16 advise, u8 algorithmtype, u8 clusterbits
        lclusterbits = 12 + (h_clusterbits & 7)
        alg = h_alg & 15
        if alg != 0:
            raise ErofsError('unsupported erofs compression algorithm %d (nid %d)' % (alg, info['nid']))
        if lclusterbits != 12:
            raise ErofsError('unsupported logical clusterbits %d' % lclusterbits)
        if info.get('_z') is None:
            totalidx = (info['size'] + 4095) // 4096
            ebase = pos + 8
            info['_z'] = {'advise': h_advise, 'ebase': ebase, 'totalidx': totalidx}
        z = info['_z']
        if not (z['advise'] & 1):
            # full 8-byte indexes
            p = z['ebase'] + lcn * 8
            d = self.pread(p, 8)
            advise, cofs = struct.unpack_from('<HH', d, 0)
            t = advise & 3
            if t == 2:
                delta0, _ = struct.unpack_from('<HH', d, 4)
                return t, 4096, delta0
            pblk = struct.unpack_from('<I', d, 4)[0]
            return t, cofs, pblk
        # compacted 2B indexes (kernel algorithm)
        ebase_v = z['ebase']
        totalidx = z['totalidx']
        c4 = (32 - (ebase_v % 32)) // 4
        if c4 == 8:
            c4 = 0
        c2 = ((totalidx - c4) // 16) * 16 if (totalidx - c4) > 0 else 0
        if c2 < 0:
            c2 = 0
        if lcn < c4:
            shift = 2
            p = ebase_v + lcn * 4
        else:
            p = ebase_v + c4 * 4 + c2 * 2
            lcn2 = lcn - c4
            if lcn2 < c2:
                shift = 1
                p += 0  # recompute below
            else:
                shift = 2
                p += 0
        # compute exact pack base
        if lcn < c4:
            shift = 2
            p = ebase_v + lcn * 4
        else:
            p0 = ebase_v + c4 * 4
            lcn2 = lcn - c4
            if lcn2 < c2:
                shift = 1
                p = p0 + lcn2 * 2
            else:
                shift = 2
                p = p0 + c2 * 2 + (lcn2 - c2) * 4
        vcnt = 2 if shift == 2 else 16
        pack = (p // (vcnt << shift)) * (vcnt << shift)
        eofs = p - pack
        if shift == 2:
            pack = pack
            blk = self.pread(pack, 8)
        else:
            blk = self.pread(pack, 32)
        encodebits = ((vcnt << shift) - 4) * 8 // vcnt
        idx = (eofs - 0) >> shift
        base_bit = encodebits * idx
        v = struct.unpack_from('<I', blk, base_bit // 8)[0] >> (base_bit & 7)
        lo = v & 0xfff
        t = (v >> 12) & 3
        if t == 2:
            # NONHEAD
            if idx + 1 != vcnt:
                delta0 = lo
            else:
                # last cluster in pack stores delta[1]; derive delta0 from previous entry
                bb = encodebits * (idx - 1)
                vprev = struct.unpack_from('<I', blk, bb // 8)[0] >> (bb & 7)
                lo_prev = vprev & 0xfff
                tprev = (vprev >> 12) & 3
                if tprev != 2:
                    lo_prev = 0
                delta0 = lo_prev + 1
            return t, 4096, delta0
        cofs = lo
        # compute pblk via walking back nonheads as kernel does
        nblk = 1
        j = idx
        while j > 0:
            j -= 1
            bb = encodebits * j
            vv = struct.unpack_from('<I', blk, bb // 8)[0] >> (bb & 7)
            lo2 = vv & 0xfff
            t2 = (vv >> 12) & 3
            if t2 == 2:
                j -= lo2
            if j >= 0:
                nblk += 1
        base_pblk = struct.unpack_from('<I', blk, (vcnt << shift) - 4)[0]
        pblk = base_pblk + nblk
        return t, cofs, pblk

    def _read_compressed(self, info):
        size = info['size']
        if size == 0:
            return b''
        nclusters = (size + 4095) // 4096
        idxs = [self._compressed_index(info, lcn) for lcn in range(nclusters)]
        # resolve heads
        heads = []
        for lcn, (t, cofs, val) in enumerate(idxs):
            if t in (0, 1):
                heads.append((lcn, t, cofs, val))
            elif t != 2:
                raise ErofsError('bad cluster type %d at lcn %d nid %d' % (t, lcn, info['nid']))
        if not heads:
            raise ErofsError('no head in compressed inode %d' % info['nid'])
        out = bytearray(size)
        # map logical clusters to head range
        head_lcns = [h[0] for h in heads]
        for hi, (hlcn, htype, hcofs, pblk) in enumerate(heads):
            start = (hlcn << 12) | hcofs
            end = size if hi + 1 >= len(heads) else min(size, (head_lcns[hi + 1] << 12) | heads[hi + 1][2])
            if end <= start:
                continue
            want = end - start
            if htype == 0:  # PLAIN
                data = self.pread(pblk * self.bs, want)
            else:
                blk = self.pread(pblk * self.bs, self.bs)
                if self.incompat & 1:  # EROFS_FEATURE_INCOMPAT_LZ4_0PADDING
                    off = 0
                    while off < len(blk) and blk[off] == 0:
                        off += 1
                    blk = blk[off:]
                data = lz4_decompress_block(blk, want)
                if len(data) < want:
                    raise ErofsError('lz4 short output nid %d: got %d want %d' % (info['nid'], len(data), want))
                data = data[:want]
            out[start:start + len(data)] = data
        return bytes(out)

    def read_file(self, nid):
        info = self.inode(nid) if not isinstance(nid, dict) else nid
        layout = info['datalayout']
        if layout in (0, 2):
            return self._data_raw(info, 0, info['size'])
        return self._read_compressed(info)

    def listdir(self, nid):
        info = self.inode(nid)
        if info['mode'] & 0xF000 != 0x4000:
            raise ErofsError('not dir nid %d mode %o' % (nid, info['mode']))
        data = self.read_file(info)
        entries = {}
        bs = self.bs
        pos = 0
        total = len(data)
        while pos < total:
            blk = data[pos:pos + bs]
            maxsize = len(blk)
            if maxsize < 12:
                break
            nameoff0 = struct.unpack_from('<H', blk, 8)[0]
            if nameoff0 < 12 or nameoff0 > maxsize or nameoff0 % 12 != 0:
                break
            nd = nameoff0 // 12
            for i in range(nd):
                off = i * 12
                e_nid, nameoff, ft, res = struct.unpack_from('<QHBB', blk, off)
                nextoff = struct.unpack_from('<H', blk, off + 12 + 8)[0] if i + 1 < nd else maxsize
                if nextoff < nameoff or nextoff > maxsize:
                    nextoff = maxsize
                name = blk[nameoff:nextoff].rstrip(b'\0')
                if name and name not in (b'.', b'..'):
                    entries[name.decode('utf-8', 'surrogateescape')] = (e_nid, ft)
            pos += bs
        return entries

    def walk(self, nid=None, prefix=''):
        if nid is None:
            nid = self.root_nid
        for name, (cnid, ft) in self.listdir(nid).items():
            p = prefix + '/' + name
            info = self.inode(cnid)
            mode = info['mode'] & 0xF000
            yield p, cnid, mode, info
            if mode == 0x4000:
                yield from self.walk(cnid, p)


class LpPartitionReader:
    """Read a liblp logical partition without exporting the image."""
    def __init__(self, lp, name):
        p, exts = lp.part_extents(name)
        if p is None:
            raise KeyError(name)
        self.lp = lp
        self.exts = []
        pos = 0
        for e in exts:
            n = e['sectors'] * 512
            self.exts.append((pos, pos + n, e['target_data'] * 512))
            pos += n
        self.size = pos

    def read_at(self, off, size):
        out = bytearray()
        remaining = size
        p = off
        for start, end, phys in self.exts:
            if remaining <= 0:
                break
            if p >= end:
                continue
            if p < start:
                raise ErofsError('hole in lp partition')
            take = min(remaining, end - p)
            self.lp.f.seek(phys + (p - start))
            chunk = self.lp.f.read(take)
            if len(chunk) != take:
                raise ErofsError('short lp read')
            out += chunk
            p += take
            remaining -= take
        if remaining > 0:
            raise ErofsError('read beyond lp partition')
        return bytes(out)


def safe_rel(rel):
    parts = []
    for p in rel.split('/'):
        if p in ('', '.'):
            continue
        parts.append('__up__' if p == '..' else p)
    return os.path.join(*parts) if parts else ''


def extract(img, outdir, stats_only=False):
    fs = Erofs(img)
    counts = {'dir': 0, 'file': 0, 'link': 0, 'special': 0}
    layouts = {}
    total = 0
    symlinks = []
    specials = []
    if not stats_only:
        os.makedirs(outdir, exist_ok=True)
    for path, nid, mode, info in fs.walk():
        ld = info['datalayout']
        layouts[ld] = layouts.get(ld, 0) + 1
        if stats_only:
            continue
        rel = safe_rel(path)
        dest = os.path.join(outdir, rel)
        if mode == 0x4000:
            os.makedirs(dest, exist_ok=True)
            counts['dir'] += 1
        elif mode == 0x8000:
            data = fs.read_file(info)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, 'wb') as f:
                f.write(data)
            counts['file'] += 1
            total += len(data)
        elif mode == 0xA000:
            try:
                target = fs.read_file(info).decode('utf-8', 'surrogateescape')
            except Exception as e:
                target = '<err:%s>' % e
            symlinks.append('%s -> %s' % (path, target))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            try:
                if os.path.lexists(dest):
                    os.unlink(dest)
                os.symlink(target, dest)
            except OSError:
                with open(dest + '.symlink.txt', 'w', encoding='utf-8') as f:
                    f.write(target)
            counts['link'] += 1
        else:
            specials.append('%s mode=%o nid=%d' % (path, mode, nid))
            counts['special'] += 1
    if not stats_only:
        parent = os.path.dirname(outdir.rstrip('/\\'))
        base = os.path.basename(outdir.rstrip('/\\'))
        with open(os.path.join(parent, base + '_symlinks.txt'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(sorted(symlinks)) + '\n')
        with open(os.path.join(parent, base + '_specials.txt'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(sorted(specials)) + '\n')
    fs.close()
    if not stats_only:
        print('%s -> %s: %s, %.1f MiB, layouts=%s' % (img, outdir, counts, total / 1048576.0, layouts))
    else:
        print('%s: layouts=%s' % (img, layouts))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('image')
    ap.add_argument('outdir', nargs='?')
    ap.add_argument('--stats', action='store_true')
    a = ap.parse_args()
    extract(a.image, a.outdir or '', stats_only=a.stats)
