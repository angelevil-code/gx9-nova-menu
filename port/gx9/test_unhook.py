#!/usr/bin/env python3
"""test_unhook.py -- independent re-read of port/gx9/unhook_tab_gx9.inc against the GX9 plaintext.

For every emitted site it re-reads 4 bytes from out/gx9_dec at UNHOOK_GX9_ADDR[i] and requires
UNHOOK_GX9_O[i]. It also re-parses the GX80 table, rebuilds the GX80 v1.3 address of the same
index and checks that the GX80/GX9 instruction widths agree (the table-restore shape contract).

usage: PYTHONIOENCODING=utf-8 python port/gx9/test_unhook.py
"""
import os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

G80_SEC = [('out/gx80_dec/03_program.bin', 0x00020000),
           ('out/gx80_dec/05_postboot1.bin', 0x00920000),
           ('out/gx80_dec/06_postboot2.bin', 0x00d20000),
           ('out/gx80_dec/09_postboot5.bin', 0x01360000)]
G9_SEC = [('out/gx9_dec/03_program.bin', 0x03E80000),
          ('out/gx9_dec/05_postboot1.bin', 0x00C40000),
          ('out/gx9_dec/06_postboot2.bin', 0x01080000),
          ('out/gx9_dec/09_postboot5.bin', 0x01800000)]
FAIL = []


def check(cond, msg):
    print(('  PASS  ' if cond else '  FAIL  ') + msg)
    if not cond:
        FAIL.append(msg)


def read(secs, addr, n=4):
    for path, base in secs:
        d = open(path, 'rb').read()
        o = addr - base
        if 0 <= o and o + n <= len(d):
            return d[o:o + n]
    return None


def arr(text, name):
    m = re.search(r'%s\[[^\]]*\]\s*=\s*\{([^}]*)\}' % name, text)
    return [int(x.strip().rstrip('uU'), 0) for x in m.group(1).split(',') if x.strip()]


def main():
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    inc = open('port/gx9/unhook_tab_gx9.inc', encoding='ascii').read()
    n = int(re.search(r'#define\s+UNHOOK_GX9_N\s+(\d+)', inc).group(1))
    addr, orig, idx = arr(inc, 'UNHOOK_GX9_ADDR'), arr(inc, 'UNHOOK_GX9_O'), arr(inc, 'UNHOOK_GX9_IDX')

    print('== GX9 unhook table ==')
    check(n == 16 and len(addr) == len(orig) == len(idx) == 16, 'UNHOOK_GX9_N == 16 and all arrays agree')
    check(len(set(addr)) == 16, 'all 16 addresses distinct')
    check(len(set(idx)) == 16, 'all 16 GX80 source indices distinct')
    ok = True
    for i, (a, o, k) in enumerate(zip(addr, orig, idx)):
        b = read(G9_SEC, a)
        good = b is not None and int.from_bytes(b, 'little') == o
        ok &= good
        ins = next(iter(md.disasm(b, a, count=1)), None) if b else None
        print('   #%02d  gx9 %#010x  orig %#010x  %-22s  %s'
              % (k, a, o, (ins.mnemonic + ' ' + ins.op_str) if ins else '?', 'OK' if good else 'MISMATCH'))
    check(ok, 'every UNHOOK_GX9_O equals the 4 bytes in the GX9 plaintext at UNHOOK_GX9_ADDR')

    # 4-byte window shape on both sides for the same source entry
    t = open('repo/developer/src/unhook_tab.inc', encoding='utf-8').read()
    a3 = arr(t, 'UNHOOK_A3')
    d13 = [int(x) for x in re.search(r'UNHOOK_D13\[[^\]]*\]\s*=\s*\{([^}]*)\}', t).group(1).split(',') if x.strip()]
    ok = True
    for k in idx:
        a12 = (a3[3 * k] | a3[3 * k + 1] << 8 | a3[3 * k + 2] << 16) * 2
        a13 = a12 + 4 * d13[k]
        b80 = read(G80_SEC, a13)
        i80 = next(iter(md.disasm(b80, a13, count=1)), None)
        i9 = next(iter(md.disasm(read(G9_SEC, addr[idx.index(k)]), addr[idx.index(k)], count=1)), None)
        same = i80 is not None and i9 is not None and i80.size == i9.size
        ok &= same
        if not same:
            print('   width mismatch at GX80 %#x -> GX9 %#x' % (a13, addr[idx.index(k)]))
    check(ok, 'every kept site has the same instruction width on GX80 and GX9 (4-byte window contract)')

    print()
    if FAIL:
        print('RESULT: FAIL (%d)' % len(FAIL))
        return 1
    print('RESULT: PASS -- 16/16 GX9 originals reproduce from the plaintext, widths agree.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
