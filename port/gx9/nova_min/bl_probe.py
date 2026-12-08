#!/usr/bin/env python3
"""Sanity probe for the BL scanner: how many BLs, and are known sites found?

Read-only. Used to justify the claim "0 callers of 0x405f850" in
reports/plane-present.md: a zero is only meaningful if the same scanner finds
callers for other functions of the same size/kind.
"""
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import contract_scan as C

img = C.load('program')
pb1 = C.load('pb1')
allimgs = [img, pb1]

tot = 0
tgt = Counter()
for im in allimgs:
    n = 0
    for site, target, linked in C.bl_targets(im):
        n += 1
        tgt[target & ~1] += 1
    print('%s: %d BL sites' % (os.path.basename(im.path), n))
    tot += n
print('total %d BL sites, %d distinct targets' % (tot, len(tgt)))

print()
print('# sanity: callers of functions the SDK report already trusts')
for name, a in [('memset_like 0x41b4cb8', 0x41b4cb8),
                ('lock13_acquire 0x406c278', 0x406c278),
                ('dcache_clean 0x432688c', 0x432688c),
                ('ui_redraw 0x426570a', 0x426570a),
                ('plane_set_source 0x405f850', 0x405f850)]:
    print('%-28s %d' % (name, tgt.get(a, 0)))

print()
print('# any target within 0x100 of plane_set_source?')
for k in sorted(tgt):
    if abs(k - 0x405f850) <= 0x100:
        print('  %08x x%d' % (k, tgt[k]))

print()
print('# top targets called from two or more sites (sanity that the decoder works at all)')
for k, c in tgt.most_common(8):
    print('  %08x x%d' % (k, c))
