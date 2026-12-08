#!/usr/bin/env python3
"""map_audit -- independent quality check of the merged GX80->GX9 address map.

Per-pair scores (token ratio, margin, call evidence) can each be fooled.  This
script checks a *structural* invariant that none of the matchers optimise for:

    if source function A calls source function B, and both are mapped,
     then the target of A should call the target of B.

A map built by guessing will violate that constantly.  We report:

  * call-edge consistency over all mapped pairs that have at least one mapped
    callee (this is the headline number),
  * the pairs with zero consistency (candidates for review),
  * a per-class breakdown so a bad 'medium' bucket shows up.

Usage: python port/gx9/map_audit.py [--map out/gx9_port/gx9_addrmap_final.tsv]
"""
from __future__ import annotations

import argparse
import bisect
import collections
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import mapgen as M  # noqa: E402
import bindiff as B  # noqa: E402

SRC = os.path.join(ROOT, "out/gx80_dec/03_program.bin")
DST = os.path.join(ROOT, "out/gx9_dec/03_program.bin")
SRC_BASE, DST_BASE = 0x20000, 0x03E80000


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", default=os.path.join(ROOT, "out/gx9_port/gx9_addrmap_final.tsv"))
    ap.add_argument("--json", default=os.path.join(ROOT, "out/gx9_port/map_audit.json"))
    ap.add_argument("--anchors", default=os.path.join(ROOT, "out/anchor_map.tsv"),
                    help="extra function-level anchors (v12/v13 -> gx9_addr) to widen the audit")
    a = ap.parse_args(argv)

    sd, dd = open(SRC, "rb").read(), open(DST, "rb").read()
    sf, _ = M.scan_functions(sd, SRC_BASE, strict_close=True)
    df, _ = M.scan_functions(dd, DST_BASE, strict_close=True)
    sp = B.profile(sd, SRC_BASE, sf)
    dp = B.profile(dd, DST_BASE, df)

    # map: GX80 function start -> GX9 function start
    pairs, klass_of = {}, {}
    rows = list(csv.DictReader(open(a.map, encoding="utf-8"), delimiter="\t"))
    for r in rows:
        if not r.get("gx9") or r["gx9"] == "0x00000000":
            continue
        # call-edge consistency only means something for code rows; data/settings
        # rows point at tables or RAM cells, not functions.
        if r.get("region") not in ("program_code", "postboot1", "postboot2"):
            continue
        src = int(r["v13"], 16)
        dst = int(r["gx9"], 16)
        pairs[src] = dst
        klass_of[src] = r["class"]

    if a.anchors and os.path.exists(a.anchors):
        n0 = len(pairs)
        with open(a.anchors, encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                dst = (r.get("gx9_addr") or "").strip()
                src = (r.get("v13") or r.get("v12") or "").strip()
                if not dst or dst == "0x00000000" or not src:
                    continue
                try:
                    pairs.setdefault(int(src, 16), int(dst, 16))
                except ValueError:
                    pass
        print(f"anchors: +{len(pairs) - n0} pairs from {os.path.basename(a.anchors)}")

    # resolve each mapped source address to its containing function
    s_starts = sorted(sp)
    d_starts = sorted(dp)

    def containing(starts, prof, addr):
        i = bisect.bisect_right(starts, addr) - 1
        if i >= 0 and starts[i] <= addr < prof[starts[i]].end:
            return starts[i]
        return None

    edges = checked = consistent = 0
    per_class = collections.Counter()
    per_class_ok = collections.Counter()
    suspicious = []
    for s_addr, d_addr in pairs.items():
        s_fn = containing(s_starts, sp, s_addr)
        d_fn = containing(d_starts, dp, d_addr)
        if s_fn is None or d_fn is None:
            continue
        callees = sp[s_fn].callees
        mapped_callees = {c: pairs[c] for c in callees if c in pairs}
        if not mapped_callees:
            continue
        dst_callees = dp[d_fn].callees
        checked += 1
        ok = sum(1 for c, t in mapped_callees.items()
                 if t in dst_callees or t == d_fn)
        per_class[klass_of.get(s_addr, "anchor")] += 1
        if ok:
            consistent += 1
            per_class_ok[klass_of.get(s_addr, "anchor")] += 1
        else:
            suspicious.append((s_addr, s_fn, d_fn, len(mapped_callees)))
        edges += len(mapped_callees)

    rate = consistent / checked if checked else 0.0
    print(f"mapped pairs                      : {len(pairs)}")
    print(f"pairs with >=1 mapped callee      : {checked}")
    print(f"call-edge consistent pairs        : {consistent}  -> {rate:.1%}")
    for k in sorted(per_class):
        print(f"  class {k:<7}: {per_class_ok[k]}/{per_class[k]} = "
              f"{per_class_ok[k] / per_class[k]:.1%}")
    print(f"suspicious (0 consistency)        : {len(suspicious)}")
    for s_addr, s_fn, d_fn, n in suspicious[:10]:
        print(f"    src {s_fn:#010x} -> dst {d_fn:#010x}  ({n} mapped callees, none matched)")

    json.dump({
        "map": a.map, "pairs": len(pairs), "checked": checked,
        "consistent": consistent, "rate": rate,
        "per_class": {k: [per_class_ok[k], per_class[k]] for k in per_class},
        "suspicious": [{"src": hex(s), "src_fn": hex(f), "dst_fn": hex(d), "callees": n}
                       for s, f, d, n in suspicious],
    }, open(a.json, "w", encoding="utf-8"), indent=1)
    print(f"wrote {a.json}")
    return 0 if rate >= 0.6 else 1


if __name__ == "__main__":
    sys.exit(main())
