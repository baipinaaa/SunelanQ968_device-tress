#!/usr/bin/env python3
"""Extract newc (SVR4) cpio archives (supports concatenated archives, dirs, symlinks)."""
import os
import sys


def iter_cpio(data, offset=0):
    n = len(data)
    o = offset
    while o + 110 <= n:
        if data[o:o + 6] not in (b'070701', b'070702'):
            i = data.find(b'070701', o)
            if i < 0:
                return
            o = i
        hdr = data[o:o + 110]
        vals = [int(hdr[6 + 8 * i:14 + 8 * i], 16) for i in range(13)]
        ino, mode, uid, gid, nlink, mtime, filesize, devmajor, devminor, rdevmajor, rdevminor, namesize, check = vals
        name = data[o + 110:o + 110 + namesize - 1].decode('utf-8', 'replace')
        hdrlen = (110 + namesize + 3) & ~3
        start = o + hdrlen
        yield name, mode, filesize, mtime, uid, gid, data[start:start + filesize]
        o = start + filesize
        o = (o + 3) & ~3
        if name == 'TRAILER!!!':
            # continue if another archive follows
            continue


def extract(path, dest, quiet=False):
    with open(path, 'rb') as f:
        data = f.read()
    os.makedirs(dest, exist_ok=True)
    n = 0
    total = 0
    for name, mode, size, mtime, uid, gid, blob in iter_cpio(data):
        if name == 'TRAILER!!!':
            continue
        parts = []
        for p in name.replace('\\', '/').split('/'):
            if p in ('', '.'):
                continue
            if p == '..':
                continue
            parts.append(p)
        if not parts:
            continue
        rel = os.path.join(*parts)
        out = os.path.join(dest, rel)
        t = mode & 0o170000
        if t == 0o040000:
            os.makedirs(out, exist_ok=True)
            n += 1
        elif t == 0o120000:
            os.makedirs(os.path.dirname(out), exist_ok=True)
            if os.path.lexists(out):
                os.unlink(out)
            os.symlink(blob.decode('utf-8', 'surrogateescape'), out)
            n += 1
        else:
            os.makedirs(os.path.dirname(out), exist_ok=True)
            if os.path.isdir(out):
                # a directory entry already created this path; skip
                continue
            if os.path.lexists(out):
                os.unlink(out)
            with open(out, 'wb') as f:
                f.write(blob)
            try:
                os.chmod(out, mode & 0o7777)
            except OSError:
                pass
            n += 1
            total += len(blob)
    if not quiet:
        print('%s -> %s: %d entries, %.1f MiB' % (path, dest, n, total / 1048576.0))


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print('usage: cpio_extract.py <cpio> <dest>', file=sys.stderr)
        sys.exit(2)
    extract(sys.argv[1], sys.argv[2])
