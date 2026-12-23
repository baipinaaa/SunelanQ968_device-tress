#!/usr/bin/env python3
"""Extract an ext4 image to a directory (files, dirs, symlink manifest)."""
import argparse
import os
import stat
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ext4 import Ext4


def safe_rel(rel):
    parts = []
    for p in rel.split('/'):
        if p in ('', '.'):
            continue
        if p == '..':
            parts.append('__up__')
        else:
            parts.append(p)
    return os.path.join(*parts) if parts else ''


def extract(img, outdir):
    fs = Ext4(img)
    os.makedirs(outdir, exist_ok=True)
    symlinks = []
    specials = []
    counts = {'dir': 0, 'file': 0, 'link': 0, 'special': 0}
    bytes_total = 0
    for path, ino, mode in fs.walk(2):
        rel = safe_rel(path)
        dest = os.path.join(outdir, rel)
        if mode == 0x4000:
            os.makedirs(dest, exist_ok=True)
            counts['dir'] += 1
        elif mode == 0x8000:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            data = fs.read_file(ino)
            with open(dest, 'wb') as f:
                f.write(data)
            counts['file'] += 1
            bytes_total += len(data)
        elif mode == 0xA000:
            try:
                target = fs.readlink(ino)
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
            specials.append('%s mode=%o ino=%d' % (path, mode, ino))
            counts['special'] += 1
    with open(os.path.join(outdir, '..', os.path.basename(outdir) + '_symlinks.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(sorted(symlinks)) + '\n')
    with open(os.path.join(outdir, '..', os.path.basename(outdir) + '_specials.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(sorted(specials)) + '\n')
    fs.close()
    print('%s -> %s: %s, %.1f MiB' % (img, outdir, counts, bytes_total / 1048576.0))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('image')
    ap.add_argument('outdir')
    a = ap.parse_args()
    extract(a.image, a.outdir)
