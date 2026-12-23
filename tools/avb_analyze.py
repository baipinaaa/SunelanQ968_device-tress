#!/usr/bin/env python3
"""Dump AVB vbmeta / boot / vendor_boot facts (read-only)."""
import hashlib
import struct
import sys


def parse_vbmeta(d, off=0):
    if d[off:off + 4] != b'AVB0':
        return None
    h = d[off:off + 256]
    maj, minr = struct.unpack_from('>II', h, 4)
    auth, aux = struct.unpack_from('>QQ', h, 12)
    alg = struct.unpack_from('>I', h, 28)[0]
    ho, hs, so, ss, pko, pks, pmo, pms, do, ds = struct.unpack_from('>10Q', h, 32)
    ri = struct.unpack_from('>Q', h, 112)[0]
    flags = struct.unpack_from('>I', h, 120)[0]
    ril = struct.unpack_from('>I', h, 124)[0]
    rel = h[128:176].split(b'\0')[0].decode('utf8', 'replace')
    res = {'off': off, 'version': '%d.%d' % (maj, minr), 'auth': auth, 'aux': aux,
           'alg': alg, 'pubkey_size': pks, 'rollback': ri, 'flags': flags,
           'ril': ril, 'release': rel, 'props': [], 'chains': [], 'hashtrees': 0, 'hashes': 0}
    pk = d[off + 256 + auth + pko:off + 256 + auth + pko + pks]
    res['pubkey_sha256'] = hashlib.sha256(pk).hexdigest()
    stored = d[off + 256 + ho:off + 256 + ho + hs]
    calc = hashlib.sha256(h + d[off + 256 + auth:off + 256 + auth + aux]).digest()
    res['hash_ok'] = stored == calc
    p = off + 256 + auth + do
    end = p + ds
    while p + 16 <= end:
        tag, n = struct.unpack_from('>QQ', d, p)
        body = d[p + 16:p + 16 + n]
        if tag == 0 and n >= 16:
            kl, vl = struct.unpack_from('>QQ', body, 0)
            key = body[16:16 + kl].rstrip(b'\0').decode('utf8', 'replace')
            val = body[16 + kl + 1:16 + kl + 1 + vl].split(b'\0')[0].decode('utf8', 'replace')
            res['props'].append((key, val))
        elif tag == 1:
            res['hashtrees'] += 1
        elif tag == 2:
            res['hashes'] += 1
        elif tag == 4 and n >= 12:
            ridx, nlen, pklen = struct.unpack_from('>III', body, 0)
            name = body[76:76 + nlen].decode('utf8', 'replace')
            ckp = body[76 + nlen:76 + nlen + pklen]
            res['chains'].append((ridx, name, pklen, hashlib.sha256(ckp).hexdigest()[:16]))
        p += 16 + ((n + 7) // 8) * 8
    return res


def footer(d):
    if d[-64:-60] != b'AVBf':
        return None
    f = d[-64:]
    ver = struct.unpack_from('>II', f, 4)
    orig, vbo, vbs = struct.unpack_from('>QQQ', f, 12)
    return {'ver': ver, 'orig': orig, 'vbmeta_off': vbo, 'vbmeta_size': vbs}


def main(base):
    out = []
    for name in ['vbmeta_a', 'vbmeta_system_a', 'vbmeta_vendor_a', 'vbmeta_odm_a',
                 'vbmeta_product_a', 'vbmeta_system_ext_a']:
        path = base + '/stock/' + name + '.bin'
        r = parse_vbmeta(open(path, 'rb').read())
        out.append('== %s: %s' % (name, r))
        print(out[-1].replace('\n', ' ')[:1500])
    for name in ['boot.img', 'boot_a.bin']:
        path = base + '/../' + name if name == 'boot.img' else base + '/../' + name
        d = open(path, 'rb').read()
        fo = footer(d)
        print('== %s size=%d footer=%s' % (name, len(d), fo))
        if fo:
            r = parse_vbmeta(d, fo['vbmeta_off'])
            print('   embedded vbmeta:', {k: v for k, v in r.items() if k not in ('props', 'chains')}, 'chains', r['chains'])
        ks, rs = struct.unpack_from('<II', d, 8)
        hv = struct.unpack_from('<I', d, 40)[0]
        print('   boot hdr v%d kernel_size=%d ramdisk_size=%d kernel_md5=%s ramdisk_md5=%s' % (
            hv, ks, rs,
            hashlib.md5(d[4096:4096 + ks]).hexdigest(),
            hashlib.md5(d[((4096 + ks + 4095) // 4096) * 4096:((4096 + ks + 4095) // 4096) * 4096 + rs]).hexdigest()))
    d = open(base + '/stock/vendor_boot_a.bin', 'rb').read()
    fo = footer(d)
    print('== vendor_boot_a size=%d footer=%s' % (len(d), fo))
    if fo:
        r = parse_vbmeta(d, fo['vbmeta_off'])
        print('   embedded vbmeta:', {k: v for k, v in r.items() if k not in ('props', 'chains')})


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'twrp')
