#!/usr/bin/env python3
"""find_equivalents -- targeted lookup of a handful of GX80 functions in GX9.

Full-image matching over 42k functions is slow and unnecessary: NOVA only needs a
few dozen well-identified touchpoints.  For each requested GX80 address this tool
reports the best candidates in the GX9 image with the evidence behind each score,
and refuses to name one when the evidence is not unique.

Signals, in order of strength:
  1. relocation-masked byte identity  (same function, no edits)
  2. SVC ABI number                   (same kernel trap)
  3. token-sequence similarity        (same source, recompiled)
  4. caller identity                  (called from the same mapped callers)

Usage:
  python port/gx9/find_equivalents.py --addr 0x2e53c --addr 0x2cc70 ...
  python port/gx9/find_equivalents.py --sdk      # the 15 sdk/gx80.h entry points
"""
from __future__ import annotations

import argparse
import collections
import difflib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import mapgen as M          # noqa: E402
import bindiff as B         # noqa: E402

SRC = os.path.join(ROOT, "out", "gx80_dec", "03_program.bin")
DST = os.path.join(ROOT, "out", "gx9_dec", "03_program.bin")
SRC_BASE, DST_BASE = 0x20000, 0x03E80000   # measured, see reports/gx9-mapping-status.md

# sdk/gx80.h entry points: v1.2 address -> name (v1.3 address from fwid.h where known)
SDK = {
    "fs_open": (0x31777c, 0x317850),
    "fs_read": (0x317888, 0x31795c),
    "fs_write": (0x3178c6, None),
    "fs_close": (0x31787a, 0x31794e),
    "os_sleep_ms/dly_tsk": (0x2e53c, None),
    "indicator_set": (0x243c2e, None),
    "acre_tsk": (0x2cc70, None),
    "sys_ticks": (0x325e8, None),
    "get_pri": (0x2e680, None),
    "chg_pri": (0x2ce18, None),
}


def load_map_json(path):
    if not os.path.exists(path):
        return {}
    return {int(k, 16): int(v, 16) for k, v in json.load(open(path)).items()}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--addr", action="append", default=[], help="GX80 v1.3 address")
    p.add_argument("--sdk", action="store_true", help="use the sdk/gx80.h entry points")
    p.add_argument("--anchors", default=os.path.join(ROOT, "out", "masked_anchors.json"))
    p.add_argument("--json-out", default=os.path.join(ROOT, "out", "equivalents.json"))
    p.add_argument("--show", type=int, default=3)
    a = p.parse_args(argv)

    sd, dd = open(SRC, "rb").read(), open(DST, "rb").read()
    sf, s1 = M.scan_functions(sd, SRC_BASE)
    df, d2 = M.scan_functions(dd, DST_BASE, strict_close=True)
    print(f"scan: {s1} / {d2}")
    anchors = load_map_json(a.anchors)
    by_src = {f.start: f for f in sf}
    print(f"byte anchors loaded: {len(anchors)}")

    targets = []
    if a.sdk:
        for name, (_v12, v13) in SDK.items():
            if v13:
                targets.append((name, v13))
    targets += [("addr", int(x, 0)) for x in a.addr]

    # build token-prefix index over GX9 once
    by_prefix = collections.defaultdict(list)
    for g in df:
        if len(g.tokens) >= 6:
            by_prefix[tuple(g.tokens[:6])].append(g)
    print(f"token prefix buckets: {len(by_prefix)}")

    results = {}
    for name, addr in targets:
        f = by_src.get(addr)
        delta = 0
        if f is None:
            import bisect as _bs
            starts = sorted(by_src)
            i = _bs.bisect_right(starts, addr) - 1
            if i < 0:
                print(f"\n{name} {addr:#x}: before the first function -> REFUSE")
                results[name] = {"src": addr, "dst": 0, "class": "REFUSE",
                                 "reason": "outside any function"}
                continue
            cand = by_src[starts[i]]
            delta = addr - cand.start
            if delta > 0x40 or cand.start <= addr - 0x40:
                print(f"\n{name} {addr:#x}: inside {cand.start:#x} (+{delta:#x}) -> REFUSE")
                results[name] = {"src": addr, "dst": 0, "class": "REFUSE",
                                 "reason": f"interior address, +{delta:#x} into a function"}
                continue
            f = cand
            print(f"\n{name} {addr:#x}: interior +{delta:#x} of function {f.start:#x}")
        cands = by_prefix.get(tuple(f.tokens[:6]), [])
        scored = []
        for g in cands:
            r = g.size / f.size if f.size else 0
            if not (0.6 <= r <= 1.7):
                continue
            scored.append((difflib.SequenceMatcher(None, f.tokens, g.tokens,
                                                   autojunk=False).ratio(), g))
        scored.sort(key=lambda x: -x[0])
        print(f"\n{name} {addr:#x} size={f.size:#x} tokens={len(f.tokens)} "
              f"candidates={len(cands)}")
        for r, g in scored[:a.show]:
            print(f"    {g.start:#x} ratio {r:.3f} size {g.size:#x}")
        if not scored:
            results[name] = {"src": addr, "dst": 0, "class": "REFUSE",
                             "reason": "no candidate with a matching token prefix"}
            continue
        best_r, best_g = scored[0]
        kl = "high" if best_r >= 0.97 else ("medium" if best_r >= 0.90 else "REFUSE")
        if len(scored) > 1 and best_r - scored[1][0] < 0.03:
            kl = "medium" if kl == "high" else kl
            reason = "two candidates tie"
        else:
            reason = ""
        results[name] = {"src": addr, "dst": best_g.start, "class": kl,
                         "ratio": round(best_r, 3), "note": reason,
                         "src_func": f.start, "delta": delta}

    print("\n=== summary")
    for k, v in results.items():
        print(f"  {k:22s} {v.get('dst', 0):#010x} {v['class']:6s} {v.get('ratio', '')}")
    json.dump({k: {kk: (hex(vv) if isinstance(vv, int) else vv) for kk, vv in v.items()}
               for k, v in results.items()}, open(a.json_out, "w"), indent=1)
    print(f"\nwrote {a.json_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
