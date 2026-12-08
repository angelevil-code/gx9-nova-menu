#!/usr/bin/env python3
"""gen_fwid_gx9.py -- generate port/gx9/fwid_gx9.h (GX9 firmware identity) with full evidence.

Read-only inputs:
  out/gx9_dec/*.bin            GX9 V1.5 plaintext sections (program base 0x03E80000)
  out/gx80_dec/*.bin           GX80 V1.3 plaintext sections (program base 0x00020000)
  out/hook_sites.json          NOVA execution hook sites in GX9 (must not be fingerprint sites)
  port/gx9/targets_gx9.draft.json   loader hook / stub addresses (must not be patch sites)
  out/ghidra/gx9_b3e8/*.c      Ghidra decompiled GX9 functions (function starts + call evidence)

Selection rules (all asserted here, nothing is guessed):
  1. site is a real Thumb-2 BL on an instruction boundary of a Ghidra function;
  2. the 4-byte word occurs exactly once in the whole GX9 plaintext (all sections) and
     zero times in the whole GX80 plaintext;
  3. site is not inside a NOVA hook site or the loader hook / stub interval;
  4. the BL target is an exact Ghidra function start;
  5. one site per quartile of the GX9 code span -> spread out, not clustered.

usage: python port/gx9/gen_fwid_gx9.py
"""
import os, re, json, struct, hashlib, glob

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
os.chdir(ROOT)
OUT_H = 'port/gx9/fwid_gx9.h'
OUT_TSV = 'out/fwid_gx9_evidence.tsv'

GX9_BASE = 0x03E80000
GX9_PROG = 'out/gx9_dec/03_program.bin'

# The four sites chosen by the search documented in reports/fwinteg.md.
# (site address, BL target) -- the expected word is read from the image, never hard-coded
# before the image check below.
SITES = [
    (0x03f60030, 0x040145d8),
    (0x0402842a, 0x040e70fc),
    (0x041431b8, 0x04020cdc),
    (0x0425dde0, 0x042432da),
]
GX9_ID = 15                     # firmware V1.5; same numbering scheme as upstream 12 / 13
CODE_SPAN = (0x03E80000, 0x042EB610)   # first..last BL in the program section


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def ghidra_index():
    """address -> (size, callers, c_file) for every decompiled GX9 function."""
    d = 'out/ghidra/gx9_b3e8'
    ents = {}
    for fn in os.listdir(d):
        if not fn.endswith('.c'):
            continue
        try:
            a = int(fn[:-2], 16)
        except ValueError:
            continue
        head = open(os.path.join(d, fn), errors='replace').readline()
        m = re.search(r'size=(\d+) bytes\s+callers=(\d+)', head)
        ents[a] = (int(m.group(1)) if m else 0, int(m.group(2)) if m else 0, os.path.join(d, fn))
    return ents


def owner(ents, addrs, x):
    import bisect
    i = bisect.bisect_right(addrs, x) - 1
    if i < 0:
        return None
    a = addrs[i]
    sz = ents[a][0]
    return a if a <= x < a + sz else None


def main():
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)

    sections = []
    for f in sorted(glob.glob('out/gx9_dec/*.bin')):
        d = open(f, 'rb').read()
        if d:
            sections.append((f, d))
    gx80 = [(f, open(f, 'rb').read()) for f in sorted(glob.glob('out/gx80_dec/*.bin'))]
    prog = open(GX9_PROG, 'rb').read()

    hooks = json.load(open('out/hook_sites.json'))
    patch_iv = [(r['gx9_addr'], r['gx9_addr'] + max(r.get('gx9_insn_size', 4), 2), 'hook:' + r['name'])
                for r in hooks if r.get('gx9_addr')]
    patch_iv += [(0x0407CF76, 0x0407D198, 'loader hook cavity'), (0x03E9F000, 0x03E9F120, 'loader stub')]

    ents = ghidra_index()
    addrs = sorted(ents)

    rows = []
    for i, (site, target) in enumerate(SITES):
        # 1. instruction boundary + real BL, checked by disassembling the owning function
        ow = owner(ents, addrs, site)
        assert ow is not None, 'site %#x is not inside a Ghidra function' % site
        size = ents[ow][0]
        insns = list(md.disasm(prog[ow - GX9_BASE:ow - GX9_BASE + size], ow))
        site_ins = [x for x in insns if x.address == site]
        assert len(site_ins) == 1, 'site %#x is not an instruction boundary' % site
        ins = site_ins[0]
        assert ins.mnemonic == 'bl' and ins.size == 4, 'site %#x is %s %s, not a BL' % (site, ins.mnemonic, ins.op_str)
        assert int(ins.op_str.replace('#', ''), 16) == target, 'site %#x BL target mismatch' % site

        # 2. exact 4-byte word from the plaintext
        word = struct.unpack_from('<I', prog, site - GX9_BASE)[0]
        wb = struct.pack('<I', word)
        gx9_hits = sum(d.count(wb) for _, d in sections)
        gx9_where = {os.path.basename(f): d.count(wb) for f, d in sections if wb in d}
        gx80_hits = sum(d.count(wb) for _, d in gx80)
        assert gx9_hits == 1, 'word %#x occurs %d times in GX9, expected 1' % (word, gx9_hits)
        assert gx80_hits == 0, 'word %#x also occurs in GX80' % word

        # 3. not a NOVA / loader patch site
        for s, e, why in patch_iv:
            assert not (site < e and s < site + 4), 'site %#x overlaps %s' % (site, why)
        dist = min(min(abs(site - s), abs(site - e)) for s, e, _ in patch_iv)
        nearest = min(patch_iv, key=lambda x: min(abs(site - x[0]), abs(site - x[1])))[2]

        # 4. target is an exact Ghidra function start
        assert target in ents, 'BL target %#x is not a Ghidra function' % target
        ctext = open(ents[ow][2], errors='replace').read()
        call = re.search(r'FUN_%08x\([^;\n]*' % target, ctext)
        assert call, 'decompiled %#x does not call FUN_%08x' % (ow, target)

        ctx = [x for x in insns if site - 10 <= x.address <= site + 6]
        ctx_s = ' | '.join('%#x: %s %s' % (x.address, x.mnemonic, x.op_str) for x in ctx)
        tins = list(md.disasm(prog[target - GX9_BASE:target - GX9_BASE + 12], target, count=3))
        target_ctx = ' ; '.join('%s %s' % (x.mnemonic, x.op_str) for x in tins)

        rows.append({
            'i': i, 'site': site, 'off': site - GX9_BASE, 'word': word,
            'gx9_hits': gx9_hits, 'gx9_where': ','.join('%s:%d' % kv for kv in gx9_where.items()),
            'gx80_hits': gx80_hits, 'target': target, 'owner': ow,
            'owner_size': ents[ow][0], 'owner_callers': ents[ow][1],
            'call': call.group(0).strip(), 'ctx': ctx_s, 'target_ctx': target_ctx,
            'dist': dist, 'nearest': nearest,
            'band': i,
        })

    # 5. one site per quartile of the code span, in ascending address order
    span = CODE_SPAN[1] - CODE_SPAN[0]
    for i, r in enumerate(rows):
        lo = CODE_SPAN[0] + span * i // 4
        hi = CODE_SPAN[0] + span * (i + 1) // 4
        assert lo <= r['site'] < hi, 'site %#x not in band %d' % (r['site'], i)
    assert [r['site'] for r in rows] == sorted(r['site'] for r in rows)

    # ---- emit the header ----
    head = []
    A = head.append
    A('/* fwid_gx9.h -- which firmware is this camera running?  GX9 port (DC-GX9, firmware V1.5).')
    A(' *')
    A(' * Drop-in replacement for repo/developer/src/fwid.h in the GX9 build (repo/ stays read-only).')
    A(' * Build with -DNOVA_FW=15 (the header defaults NOVA_FW to 15).')
    A(' *')
    A(' * Four Thumb-2 BL sites in GX9 program code, each one checked to be:')
    A(' *   - a real BL on an instruction boundary of a Ghidra function whose decompiled C calls the target;')
    A(' *   - outside every NOVA hook site and the loader hook/stub (out/hook_sites.json + targets draft);')
    A(' *   - encoded by a 4-byte word that occurs exactly once in the whole GX9 plaintext and zero times')
    A(' *     in the whole GX80 V1.3 plaintext.');
    A(' * The four sites sit in four different quartiles of the GX9 code span (0x03E80000..0x042EB610).')
    A(' *')
    A(' * Evidence per site (address / file offset / word / BL target):')
    for r in rows:
        A(' *   %#010x  off %#08x  word %#010x  bl %#010x  <- FUN_%08x (GHIDRA_SIZE %d, callers %d)'
          % (r['site'], r['off'], r['word'], r['target'], r['owner'], r['owner_size'], r['owner_callers']))
        A(' *       %s' % r['ctx'])
    A(' *')
    A(' * Inputs (sha256): 03_program.bin %s' % sha256('out/gx9_dec/03_program.bin'))
    A(' *                  gx80 03_program.bin %s' % sha256('out/gx80_dec/03_program.bin'))
    A(' * Generated by port/gx9/gen_fwid_gx9.py -- do not edit by hand.')
    A(' * THIS FILE IS VERSION-SPECIFIC: it only matches DC-GX9 V1.5; any other image returns 0 (inert). */')
    A('#pragma once')
    A('#ifndef NOVA_FW')
    A('#define NOVA_FW %d' % GX9_ID)
    A('#endif')
    A('#define FWID_N 4')
    A('#define FWID_GX9_ID %d' % GX9_ID)
    A('static const unsigned int FWID_ADDR[FWID_N] = { %s };' % ', '.join('%#010xu' % r['site'] for r in rows))
    A('static const unsigned int FWID_GX9[FWID_N]  = { %s };' % ', '.join('%#010xu' % r['word'] for r in rows))
    A('/* %s */' % ' / '.join('%#x -> bl %#x' % (r['site'], r['target']) for r in rows))
    A('/* GX9 firmware id, or 0 for any other firmware / image.  Same read shape as upstream fwid.h. */')
    A('static inline int fwid_detect(void)')
    A('{')
    A('    int m = 1;')
    A('    for (int i = 0; i < FWID_N; i++) {')
    A('        unsigned int w = *(volatile const unsigned short *)FWID_ADDR[i] |')
    A('                         ((unsigned int)*(volatile const unsigned short *)(FWID_ADDR[i] + 2) << 16);')
    A('        m &= w == FWID_GX9[i];')
    A('    }')
    A('    return m ? FWID_GX9_ID : 0;')
    A('}')
    A('/* explicit name used by port/gx9/test_fwid.py and the build overlay */')
    A('static inline int fwid_detect_gx9(void) { return fwid_detect(); }')
    open(OUT_H, 'w', encoding='ascii', newline='\n').write('\n'.join(head) + '\n')

    # ---- emit the evidence table ----
    cols = ['i', 'site', 'file_off', 'word', 'gx9_hits', 'gx9_sections', 'gx80_hits', 'bl_target',
            'ghidra_owner', 'owner_size', 'owner_callers', 'decompiled_call', 'band',
            'dist_to_nearest_patch', 'nearest_patch', 'context', 'target_context']
    with open(OUT_TSV, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\t'.join(cols) + '\n')
        for r in rows:
            f.write('\t'.join([
                str(r['i']), '%#x' % r['site'], '%#x' % r['off'], '%#x' % r['word'], str(r['gx9_hits']),
                r['gx9_where'], str(r['gx80_hits']), '%#x' % r['target'], '%#x' % r['owner'],
                str(r['owner_size']), str(r['owner_callers']), r['call'], str(r['band']),
                '%#x' % r['dist'], r['nearest'], r['ctx'], r['target_ctx']]) + '\n')

    print('wrote %s and %s' % (OUT_H, OUT_TSV))
    for r in rows:
        print('  band %d  %#x  off %#x  word %#x  -> bl %#x  (FUN_%08x)' %
              (r['band'], r['site'], r['off'], r['word'], r['target'], r['owner']))


if __name__ == '__main__':
    main()
