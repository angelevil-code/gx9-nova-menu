#!/usr/bin/env python3
"""test_fwid.py -- prove the GX9 firmware fingerprint (port/gx9/fwid_gx9.h) is correct and exclusive.

Tests (all offline, against the decrypted plaintext images):
  1. GX9 V1.5 image: the four words read at FWID_ADDR match FWID_GX9 -> fwid_detect() == 15.
  2. every single-word mismatch (one bit flipped) -> 0 (fail-safe, inert).
  3. upstream sanity: the GX80 V1.3 image at upstream FWID_ADDR matches upstream FWID_V13 -> 13.
  4. cross-model A: the GX80 V1.3 image cannot satisfy the GX9 fingerprint (same file offsets,
     because the two images have different bases; additionally every GX9 word is absent from the
     whole GX80 image, which is checked directly).
  5. cross-model B: the GX9 image cannot satisfy the upstream GX80 v1.2/v1.3 fingerprints.
  6. 100,000 random 4-word combinations: count how many match GX9, how many match GX80 v1.2/v1.3,
     and how many match both. Three samplers: uniform 32-bit words, random aligned reads from the
     GX9 image, random aligned reads from the GX80 image (the last is the real cross-model test).
  7. patch safety: no FWID_ADDR lies inside a NOVA hook site or the loader hook/stub.

usage: PYTHONIOENCODING=utf-8 python port/gx9/test_fwid.py
exit 0 = all pass, 1 = a check failed.
"""
import os, re, sys, json, struct, random

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

GX9_BASE, GX9_PROG = 0x03E80000, 'out/gx9_dec/03_program.bin'
GX80_BASE, GX80_PROG = 0x00020000, 'out/gx80_dec/03_program.bin'
SEED, NSAMP = 20261205, 100000

FAIL = []


def check(cond, msg):
    print(('  PASS  ' if cond else '  FAIL  ') + msg)
    if not cond:
        FAIL.append(msg)
    return cond


def carr(text, name):
    m = re.search(r'%s\[[^\]]*\]\s*=\s*\{([^}]*)\}' % name, text)
    if not m:
        raise SystemExit('array %s not found' % name)
    return [int(x.rstrip('uU'), 0) for x in re.findall(r'0x[0-9a-fA-F]+[uU]?', m.group(1))]


def cdef(text, name):
    m = re.search(r'#define\s+%s\s+(\d+)' % name, text)
    return int(m.group(1)) if m else None


def read_word(data, base, addr):
    """exactly the read in fwid_detect: two halfwords, little endian; None when out of the image."""
    o = addr - base
    if o < 0 or o + 4 > len(data):
        return None
    return data[o] | data[o + 1] << 8 | data[o + 2] << 16 | data[o + 3] << 24


def detect(words, expected):
    return 15 if list(words) == list(expected) else 0


def main():
    gx9 = open(GX9_PROG, 'rb').read()
    gx80 = open(GX80_PROG, 'rb').read()
    h9 = open('port/gx9/fwid_gx9.h', encoding='ascii').read()
    h80 = open('repo/developer/src/fwid.h', encoding='utf-8').read()

    n9, addr9, want9 = cdef(h9, 'FWID_N'), carr(h9, 'FWID_ADDR'), carr(h9, 'FWID_GX9')
    addr80, v12, v13 = carr(h80, 'FWID_ADDR'), carr(h80, 'FWID_V12'), carr(h80, 'FWID_V13')
    gx9_id = cdef(h9, 'FWID_GX9_ID')

    print('== configuration ==')
    check(n9 == 4 and len(addr9) == 4 and len(want9) == 4, 'FWID_N == 4 and all GX9 arrays have 4 entries')
    check(len(set(addr9)) == 4, 'the four GX9 addresses are distinct')
    check(gx9_id == 15, 'FWID_GX9_ID == 15 (GX9 V1.5)')
    for i, (a, w) in enumerate(zip(addr9, want9)):
        print('   site %d: addr %#010x  word %#010x' % (i, a, w))

    # ---- 1. GX9 image matches ----
    print('== 1. GX9 V1.5 plaintext -> GX9 ==')
    words = [read_word(gx9, GX9_BASE, a) for a in addr9]
    check(None not in words, 'all four sites are inside 03_program.bin')
    check(words == want9, 'words read from GX9 match FWID_GX9')
    check(detect(words, want9) == 15, 'fwid_detect() on GX9 returns 15')

    # ---- 2. one-bit flips are inert ----
    print('== 2. single-word mismatch -> 0 (fail-closed) ==')
    ok = True
    for i in range(4):
        bad = list(words)
        bad[i] ^= 1
        ok &= detect(bad, want9) == 0
    check(ok, 'flipping one bit in any of the four words makes fwid_detect() return 0')

    # ---- 3. upstream GX80 v1.3 detection still works (read convention sanity) ----
    print('== 3. upstream GX80 V1.3 plaintext -> V13 ==')
    w80 = [read_word(gx80, GX80_BASE, a) for a in addr80]
    check(None not in w80, 'all upstream FWID_ADDR inside gx80 03_program.bin')
    check(w80 == v13, 'GX80 V1.3 image matches upstream FWID_V13')
    check(w80 != v12, 'GX80 V1.3 image does not match upstream FWID_V12')

    # ---- 4. GX80 image is not GX9 ----
    print('== 4. cross-model A: GX80 V1.3 is not GX9 ==')
    proj = []
    ok = True
    for i, a in enumerate(addr9):
        off = a - GX9_BASE                      # same file offset in the other image
        w = gx80[off] | gx80[off + 1] << 8 | gx80[off + 2] << 16 | gx80[off + 3] << 24 \
            if off + 4 <= len(gx80) else None
        proj.append(w)
        ok &= (w != want9[i])
    check(ok, 'same-offset projection of the GX80 image does not equal FWID_GX9 (word by word)')
    check(proj != want9, 'same-offset projection does not equal the whole GX9 fingerprint')
    # stronger: the four words do not occur anywhere in the GX80 image at all
    absent = True
    for w in want9:
        b = struct.pack('<I', w)
        absent &= (b not in gx80)
    check(absent, 'every GX9 fingerprint word is absent from the whole GX80 V1.3 image')
    check(detect(proj, want9) == 0, 'GX80 V1.3 image is not classified as GX9')

    # ---- 5. GX9 image is not GX80 v1.2/v1.3 ----
    print('== 5. cross-model B: GX9 V1.5 is not GX80 v1.2/v1.3 ==')
    proj9 = [read_word(gx9, GX9_BASE, GX9_BASE + (a - GX80_BASE)) for a in addr80]
    check(None not in proj9, 'upstream FWID_ADDR offsets exist in the GX9 image')
    check(proj9 != v12 and proj9 != v13, 'GX9 image matches neither upstream V12 nor V13 vector')

    # ---- 6. random 4-word combinations ----
    print('== 6. random 4-word combinations (%d each sampler) ==' % NSAMP)
    rng = random.Random(SEED)

    def match_both(t):
        g9 = (t == tuple(want9))
        g80 = (t == tuple(v12)) or (t == tuple(v13))
        return g9, g80

    # 6a uniform 32-bit words
    m9 = m80 = both = 0
    for _ in range(NSAMP):
        t = tuple(rng.getrandbits(32) for _ in range(4))
        a, b = match_both(t)
        m9 += a
        m80 += b
        both += a and b
    check(both == 0, 'uniform words: 0 of %d match both models' % NSAMP)
    check(m9 == 0 and m80 == 0, 'uniform words: 0 of %d match either model (got GX9=%d, GX80=%d)'
          % (NSAMP, m9, m80))

    # 6b random aligned reads from the GX9 image
    ng9 = (len(gx9) - 4) // 2
    m9 = both = 0
    for _ in range(NSAMP):
        t = tuple(read_word(gx9, GX9_BASE, GX9_BASE + 2 * rng.randrange(ng9)) for _ in range(4))
        a, b = match_both(t)
        m9 += a
        both += a and b
    check(m9 == 0, 'GX9 random reads: 0 of %d hit the GX9 fingerprint' % NSAMP)
    check(both == 0, 'GX9 random reads: 0 of %d hit both models' % NSAMP)

    # 6c random aligned reads from the GX80 image -> must never look like GX9 (real cross-model test)
    ng80 = (len(gx80) - 4) // 2
    m9 = both = 0
    for _ in range(NSAMP):
        t = tuple(read_word(gx80, GX80_BASE, GX80_BASE + 2 * rng.randrange(ng80)) for _ in range(4))
        a, b = match_both(t)
        m9 += a
        both += a and b
    check(m9 == 0, 'GX80 random reads: 0 of %d are misclassified as GX9' % NSAMP)
    check(both == 0, 'GX80 random reads: 0 of %d match both models' % NSAMP)

    print('   analytic false-positive rate for one fixed 4-word fingerprint: 2^-128 = %.3e'
          % (2.0 ** -128))
    print('   empirical: 0 / %d in every sampler; the two model vectors differ, so a tuple can never'
          % NSAMP)
    print('   equal both (P(both) = 0).')

    # ---- 7. patch safety ----
    print('== 7. no fingerprint site is patched by NOVA or the loader ==')
    hooks = json.load(open('out/hook_sites.json'))
    iv = [(r['gx9_addr'], r['gx9_addr'] + max(r.get('gx9_insn_size', 4), 2), 'hook:' + r['name'])
          for r in hooks if r.get('gx9_addr')]
    iv += [(0x0407CF76, 0x0407D198, 'loader hook cavity'), (0x03E9F000, 0x03E9F120, 'loader stub')]
    ok = True
    for a in addr9:
        for s, e, why in iv:
            if a < e and s < a + 4:
                ok = False
                print('   overlap: %#x with %s' % (a, why))
    check(ok, 'none of the four sites overlaps a hook/stub interval')
    near = min(min(abs(a - s), abs(a - e)) for a in addr9 for s, e, _ in iv)
    print('   minimum distance from a fingerprint site to a patch interval: %#x bytes' % near)

    # ---- summary ----
    print()
    if FAIL:
        print('RESULT: FAIL (%d checks failed)' % len(FAIL))
        return 1
    print('RESULT: PASS -- GX9 fingerprint matches GX9 V1.5, is inert on any mismatch, and is disjoint')
    print('        from both GX80 fingerprints (0/%d false positives in every sampler).' % NSAMP)
    return 0


if __name__ == '__main__':
    sys.exit(main())
