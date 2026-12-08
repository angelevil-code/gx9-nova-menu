#!/usr/bin/env python3
"""gen_unhook_gx9.py -- rebuild the 68-site warm-restart unhook table for the GX9 image.

Read-only inputs:
  repo/developer/src/unhook_tab.inc        GX80 table: packed v1.2 site, 4-byte original, v1.3 delta,
                                           and the 5 v1.3 original-byte exceptions (UNHOOK_X13)
  out/gx9_dec/*.bin                        GX9 V1.5 plaintext sections
  out/gx80_dec/*.bin                       GX80 V1.3 plaintext sections (verification of the source table)
  out/hook_sites.tsv                       GX80 v1.3 -> GX9 mapping, class high/medium (hook hunter)
  out/gx9_port/gx9_addrmap_final.tsv       GX80 v1.2/v1.3 -> GX9 mapping, class high only

Policy (fail-closed, no neighbouring-address guessing):
  * a site maps only when hook_sites.tsv says high or medium AND gives a GX9 address, or when
    gx9_addrmap_final.tsv says high AND gives a non-zero GX9 address;
  * two maps that disagree are refused as a conflict;
  * the original bytes always come from the GX9 plaintext itself, 4 bytes (the GX80 table is 4-byte);
  * the instruction width at the GX9 site must equal the width at the GX80 site. The GX80 table restores
    a 4-byte window; if GX9 has a 2-byte instruction where GX80 had a 4-byte one, the patch/restore shape
    is different (e.g. the known grain_size_imm case) -> refused, not silently written.

Outputs:
  port/gx9/unhook_tab_gx9.inc   compile-ready table with absolute GX9 u32 addresses
  out/unhook_sites_gx9.tsv      all 68 rows with mapping / shape / verdict
  out/unhook_refused.tsv        the refused rows with an explicit reason

usage: python port/gx9/gen_unhook_gx9.py
"""
import os, re, csv, struct

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
os.chdir(ROOT)

OUT_INC = 'port/gx9/unhook_tab_gx9.inc'
OUT_ALL = 'out/unhook_sites_gx9.tsv'
OUT_REF = 'out/unhook_refused.tsv'

G80_SEC = [('out/gx80_dec/03_program.bin', 0x00020000, 0x00900000),
           ('out/gx80_dec/05_postboot1.bin', 0x00920000, 0x00400000),
           ('out/gx80_dec/06_postboot2.bin', 0x00d20000, 0x00600000),
           ('out/gx80_dec/09_postboot5.bin', 0x01360000, 0x001A0000)]
G9_SEC = [('out/gx9_dec/03_program.bin', 0x03E80000, 0x00970000),
          ('out/gx9_dec/05_postboot1.bin', 0x00C40000, 0x00440000),
          ('out/gx9_dec/06_postboot2.bin', 0x01080000, 0x00740000),
          ('out/gx9_dec/09_postboot5.bin', 0x01800000, 0x001C0000)]

_cache = {}


def _data(path):
    if path not in _cache:
        _cache[path] = open(path, 'rb').read()
    return _cache[path]


def read_img(secs, addr, n=4):
    """bytes at absolute address in the first matching section, or None."""
    for path, base, size in secs:
        if base <= addr and addr + n <= base + size:
            d = _data(path)
            o = addr - base
            if o + n <= len(d):
                return d[o:o + n], path, o
    return None, None, None


def parse_inc(path):
    t = open(path, encoding='utf-8').read()

    def ints(name):
        m = re.search(r'%s\[[^\]]*\]\s*=\s*\{([^}]*)\}' % name, t)
        return [int(x, 0) for x in m.group(1).split(',') if x.strip()]

    a3, o, d13, x = ints('UNHOOK_A3'), ints('UNHOOK_O'), ints('UNHOOK_D13'), ints('UNHOOK_X13')
    n = int(re.search(r'#define\s+UNHOOK_N\s+(\d+)', t).group(1))
    assert len(a3) == 3 * n and len(o) == n and len(d13) == n
    xmap = {x[2 * i]: x[2 * i + 1] for i in range(len(x) // 2)}
    return n, a3, o, d13, xmap


def main():
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)

    n, a3, o12, d13, xmap = parse_inc('repo/developer/src/unhook_tab.inc')
    assert n == 68

    hook = {}
    for r in csv.DictReader(open('out/hook_sites.tsv', encoding='utf-8'), delimiter='\t'):
        hook[int(r['gx80_addr'], 16)] = r
    amap = {}
    for r in csv.DictReader(open('out/gx9_port/gx9_addrmap_final.tsv', encoding='utf-8'), delimiter='\t'):
        amap[int(r['v13'], 16)] = r

    rows = []
    for i in range(n):
        a12 = (a3[3 * i] | a3[3 * i + 1] << 8 | a3[3 * i + 2] << 16) * 2
        a13 = a12 + 4 * d13[i]
        orig = xmap.get(i, o12[i])

        # the GX80 table itself must be reproducible from the GX80 V1.3 image
        b80, f80, off80 = read_img(G80_SEC, a13)
        assert b80 is not None and int.from_bytes(b80, 'little') == orig, \
            'GX80 v1.3 original mismatch at site %d (%#x)' % (i, a13)

        h = hook.get(a13)
        m = amap.get(a13)
        cands = []
        if h and h['class'] in ('high', 'medium') and h['gx9_addr']:
            cands.append((int(h['gx9_addr'], 16), 'hook_sites.tsv:' + h['class'], h['name']))
        if m and m['class'] == 'high' and int(m['gx9'], 16) != 0:
            cands.append((int(m['gx9'], 16), 'addrmap_final:high', m['channels']))

        status = 'REFUSED'
        reason = ''
        gx9 = None
        src = ''
        g80i = g9i = ''
        orig9 = None            # 4 bytes read from the GX9 plaintext (never the GX80 word)

        # GX80 instruction shape (first instruction in the 4-byte window)
        i80 = next(iter(md.disasm(b80, a13, count=1)), None)
        if i80:
            g80i = '%s %s/%dB' % (i80.mnemonic, i80.op_str, i80.size)

        if not cands:
            why = []
            if h:
                why.append('hook_sites.tsv=%s (%s)' % (h['class'], h['evidence']))
            else:
                why.append('hook_sites.tsv=absent')
            if m:
                if m['class'] == 'single':
                    why.append('addrmap_final=single (ghidra-only candidate %s, not high)' % m['gx9'])
                elif m['class'] == 'REFUSE':
                    why.append('addrmap_final=REFUSE')
                else:
                    why.append('addrmap_final=%s' % m['class'])
            else:
                why.append('addrmap_final=absent')
            reason = 'no usable high/medium mapping: ' + '; '.join(why)
            rows.append(dict(i=i, a12=a12, a13=a13, orig=orig, orig9=None, gx9='', src='', status=status,
                             reason=reason, g80i=g80i, g9i=''))
            continue

        addrs = {c[0] for c in cands}
        if len(addrs) > 1:
            reason = 'mapping conflict: ' + ', '.join('%s=%#x' % (c[1], c[0]) for c in cands)
            rows.append(dict(i=i, a12=a12, a13=a13, orig=orig, orig9=None, gx9='', src=', '.join(c[1] for c in cands),
                             status=status, reason=reason, g80i=g80i, g9i=''))
            continue

        gx9 = cands[0][0]
        src = '+'.join(c[1] for c in cands)
        b9, f9, off9 = read_img(G9_SEC, gx9)
        if b9 is None:
            reason = 'mapped %#x but outside the GX9 plaintext sections' % gx9
            rows.append(dict(i=i, a12=a12, a13=a13, orig=orig, orig9=None, gx9='%#x' % gx9, src=src, status=status,
                             reason=reason, g80i=g80i, g9i=''))
            continue

        orig9 = int.from_bytes(b9, 'little')
        i9 = next(iter(md.disasm(b9, gx9, count=1)), None)
        if i9:
            g9i = '%s %s/%dB' % (i9.mnemonic, i9.op_str, i9.size)

        # cross-check against the hook hunter's own original bytes for this site
        if h and h['gx9_addr'] and h['orig_bytes_gx9']:
            assert h['orig_bytes_gx9'] == b9.hex(), \
                'hook orig_bytes_gx9 mismatch at site %d: %s vs %s' % (i, h['orig_bytes_gx9'], b9.hex())

        if i80 is None or i9 is None:
            reason = 'cannot decode instruction at GX80 %#x or GX9 %#x' % (a13, gx9)
        elif i80.size != i9.size:
            reason = ('shape mismatch: GX80 %s vs GX9 %s (GX80 needs a %dB window, GX9 has a %dB one)'
                      % (g80i, g9i, i80.size, i9.size))
        else:
            status = 'OK'
            reason = ''

        rows.append(dict(i=i, a12=a12, a13=a13, orig=orig, orig9=orig9, gx9='%#x' % gx9, src=src,
                         status=status, reason=reason, g80i=g80i, g9i=g9i))

    ok = [r for r in rows if r['status'] == 'OK']
    ref = [r for r in rows if r['status'] != 'OK']
    assert len(ok) + len(ref) == 68

    # ---- table for the GX9 build ----
    L = []
    A = L.append
    A('/* unhook_tab_gx9.inc -- warm-restart unhook table for the GX9 port (DC-GX9, firmware V1.5).')
    A(' *')
    A(' * Generated by port/gx9/gen_unhook_gx9.py; do not edit by hand.')
    A(' * %d of the %d sites of repo/developer/src/unhook_tab.inc could be rebuilt for GX9.' % (len(ok), n))
    A(' *')
    A(' * Why the format differs from the GX80 table: a GX9 site address (0x03F6D5B4..0x00D2824E) does')
    A(' * not fit UNHOOK_A3 (packed 24-bit, max 0x1FFFFFE after the "<<1"), so the GX9 sites are stored as')
    A(' * absolute 32-bit addresses. Each entry is still a 4-byte window, exactly like the GX80 table.')
    A(' *')
    A(' * Consumer (GX9 build of src/unhook.h), one loop:')
    A(' *   for (i = 0; i < UNHOOK_GX9_N; i++) {')
    A(' *       u32 a = UNHOOK_GX9_ADDR[i], o = UNHOOK_GX9_O[i];')
    A(' *       if (uh_rd(a) == o) continue;')
    A(' *       b[0..3] = o little-endian; uh_write(a, b, 4);')
    A(' *   }')
    A(' * UNHOOK_GX9_IDX[i] is the index in the original GX80 table (audit trail, see')
    A(' * out/unhook_sites_gx9.tsv). All bytes below were read from the out/gx9_dec plaintext sections at generation time.')
    A(' *')
    A(' * The other %d sites are listed with a reason in out/unhook_refused.tsv; none of them was guessed.' % len(ref))
    A(' */')
    A('#define UNHOOK_GX9_N %d' % len(ok))
    A('static const unsigned int UNHOOK_GX9_ADDR[UNHOOK_GX9_N] = { %s };'
      % ', '.join('%su' % r['gx9'] for r in ok))
    A('static const unsigned int UNHOOK_GX9_O[UNHOOK_GX9_N] = { %s };'
      % ', '.join('%#010xu' % r['orig9'] for r in ok))
    A('static const unsigned char UNHOOK_GX9_IDX[UNHOOK_GX9_N] = { %s };'
      % ', '.join(str(r['i']) for r in ok))
    open(OUT_INC, 'w', encoding='ascii', newline='\n').write('\n'.join(L) + '\n')

    # ---- audit tables ----
    cols = ['idx', 'gx80_v12', 'gx80_v13', 'gx80_orig', 'gx9_addr', 'gx9_orig', 'map_source', 'status',
            'reason', 'gx80_insn', 'gx9_insn']
    def line(r):
        return [str(r['i']), '%#x' % r['a12'], '%#x' % r['a13'], '%#010x' % r['orig'], r['gx9'],
                ('' if r.get('orig9') is None else '%#010x' % r['orig9']), r['src'], r['status'],
                r['reason'], r['g80i'], r['g9i']]
    with open(OUT_ALL, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\t'.join(cols) + '\n')
        for r in rows:
            f.write('\t'.join(line(r)) + '\n')
    with open(OUT_REF, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\t'.join(cols) + '\n')
        for r in ref:
            f.write('\t'.join(line(r)) + '\n')

    print('wrote %s: %d OK / %d refused' % (OUT_INC, len(ok), len(ref)))
    print('wrote %s and %s' % (OUT_ALL, OUT_REF))
    for r in ok:
        print('  OK   #%02d  gx80 %#x  -> gx9 %s  (%s)' % (r['i'], r['a13'], r['gx9'], r['src']))
    by = {}
    for r in ref:
        key = 'shape mismatch' if r['reason'].startswith('shape') else 'no usable mapping'
        by[key] = by.get(key, 0) + 1
    print('refused breakdown:', by)


if __name__ == '__main__':
    main()
