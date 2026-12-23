#!/usr/bin/env python3
"""Resolve ELF DT_NEEDED dependency closure from extracted stock partitions.

Read-only helper for S2-2: chooses the minimal set of stock /vendor files
needed by the TEE/KeyMint/Gatekeeper services and prints a copy plan.
"""
import os, struct, sys

def parse_elf(path):
    with open(path, 'rb') as f:
        data = f.read()
    if data[:4] != b'\x7fELF':
        return None
    cls = data[4]
    endian = '<' if data[5] == 1 else '>'
    is64 = cls == 2
    if is64:
        e_shoff, = struct.unpack_from(endian+'Q', data, 0x28)
        e_shentsize, e_shnum = struct.unpack_from(endian+'HH', data, 0x3a)
        e_phoff, = struct.unpack_from(endian+'Q', data, 0x20)
        e_phentsize, e_phnum = struct.unpack_from(endian+'HH', data, 0x36)
    else:
        e_shoff, = struct.unpack_from(endian+'I', data, 0x20)
        e_shentsize, e_shnum = struct.unpack_from(endian+'HH', data, 0x2e)
        e_phoff, = struct.unpack_from(endian+'I', data, 0x1c)
        e_phentsize, e_phnum = struct.unpack_from(endian+'HH', data, 0x2a)
    loads = []
    for i in range(e_phnum):
        off = e_phoff + i*e_phentsize
        p_type, = struct.unpack_from(endian+'I', data, off)
        if is64:
            p_offset, = struct.unpack_from(endian+'Q', data, off+8)
            p_vaddr, = struct.unpack_from(endian+'Q', data, off+16)
            p_filesz, = struct.unpack_from(endian+'Q', data, off+32)
        else:
            p_offset, p_vaddr, p_filesz = struct.unpack_from(endian+'III', data, off+4)
            p_filesz, = struct.unpack_from(endian+'I', data, off+16)
        if p_type == 1:
            loads.append((p_vaddr, p_vaddr+p_filesz, p_offset))
    dyn = None
    for i in range(e_phnum):
        off = e_phoff + i*e_phentsize
        p_type, = struct.unpack_from(endian+'I', data, off)
        if p_type == 2:
            if is64:
                p_offset, = struct.unpack_from(endian+'Q', data, off+8)
                p_filesz, = struct.unpack_from(endian+'Q', data, off+32)
            else:
                p_offset, p_filesz = struct.unpack_from(endian+'II', data, off+4)
                p_filesz, = struct.unpack_from(endian+'I', data, off+16)
            dyn = (p_offset, p_filesz)
    if dyn is None:
        return {'class': cls, 'needed': [], 'soname': None, 'rpath': []}
    def v2o(va):
        for s, e, o in loads:
            if s <= va < e:
                return o + (va - s)
        return None
    entries = []
    pos = dyn[0]
    while pos + (16 if is64 else 8) <= dyn[0] + dyn[1]:
        if is64:
            tag, val = struct.unpack_from(endian+'qQ', data, pos)
            pos += 16
        else:
            tag, val = struct.unpack_from(endian+'iI', data, pos)
            pos += 8
        if tag == 0:
            break
        entries.append((tag, val))
    strtab_va = next((v for t, v in entries if t == 5), None)
    strtab_off = v2o(strtab_va) if strtab_va is not None else None
    def s_at(off):
        if strtab_off is None or off is None:
            return ''
        o = strtab_off + off
        end = data.find(b'\0', o)
        return data[o:end].decode('utf-8', 'replace')
    needed = []
    soname = None
    rpaths = []
    for tag, val in entries:
        if tag == 1:
            needed.append(s_at(val))
        elif tag == 14:
            soname = s_at(val)
        elif tag in (15, 29):
            rpaths.extend(s_at(val).split(':'))
    return {'class': cls, 'needed': needed, 'soname': soname, 'rpath': rpaths}

def main():
    base = 'G:/AIWORK/SunelanQ968/twrp/extract'
    roots = [os.path.join(base, p) for p in ('vendor', 'vendor_dlkm', 'system_ext', 'product', 'odm', 'system')]
    # name -> full stock path, search lib64 and lib under each root
    index = {}
    for root in roots:
        for sub in ('lib64', 'lib', 'lib64/hw', 'lib/hw', 'bin', 'bin/hw', 'etc'):
            d = os.path.join(root, sub)
            if os.path.isdir(d):
                for n in os.listdir(d):
                    index.setdefault(n, os.path.join(d, n))
    # also top-level lib64 symlinks etc.
    seeds = sys.argv[1:] or [
        os.path.join(base, 'vendor/bin/hw/android.hardware.security.keymint@2.0-unisoc.service.trusty'),
        os.path.join(base, 'vendor/bin/hw/android.hardware.gatekeeper@1.0-service.trusty'),
        os.path.join(base, 'vendor/bin/tee_rpc'),
        os.path.join(base, 'vendor/bin/hw/vendor.sprd.hardware.trusty-service'),
        os.path.join(base, 'vendor/bin/sprdstorageproxyd'),
    ]
    seen = set()
    queue = list(seeds)
    unresolved = set()
    result = {}
    while queue:
        p = queue.pop(0)
        if p in seen:
            continue
        if not os.path.exists(p):
            unresolved.add(p)
            continue
        seen.add(p)
        info = parse_elf(p)
        if not info:
            continue
        result[p] = info
        for n in info['needed']:
            cand = index.get(n)
            if cand and cand not in seen:
                queue.append(cand)
            elif not cand:
                unresolved.add(n)
    print('FILES', len(result))
    for p in sorted(result):
        info = result[p]
        cls = '64' if info['class'] == 2 else '32'
        print(f'{cls} {os.path.relpath(p, base)}')
    print('UNRESOLVED')
    for n in sorted(unresolved):
        print(n)

if __name__ == '__main__':
    main()
