#!/usr/bin/env python3
"""xmatch -- pair functions between two Ghidra headless exports.

Why this exists
---------------
`kit/mapgen.py` matches *raw instruction tokens* and needs a linear Thumb sweep.
This tool works on the output of `tools/ghidra/import.sh` instead, so it uses
Ghidra's own analysis: real function boundaries, call graph and string refs.

Method (deterministic, no guessing)
-----------------------------------
1. For every exported function, take its decompiled C body and normalise it:
   mask absolute addresses (`0x00020088` -> `0xADDR`) and auto-generated symbol
   names (`FUN_0031795c` -> `FUN_ADDR`), collapse whitespace.
2. `exact`   : the normalised body *and* the body size agree.  Unique on both
               sides -> high confidence.  Duplicated -> emitted as `exact-multi`
               for a human to disambiguate (string refs / callers differ).
3. `strings` : body differs but the function references the same non-empty set of
               string literals and the same body size (+-8 B) -> candidate only.
4. Everything else is not emitted.  Silence is intentional: this tool produces
   *candidates*, never an authoritative address map.

Usage
-----
  python tools/ghidra/xmatch.py out/ghidra/gx80 out/ghidra/gx9_b3e8 \\
      -o out/ghidra/xmatch_gx80_gx9.tsv
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import re
import sys

HEX = re.compile(r"0x[0-9a-fA-F]{4,8}")
NAME = re.compile(r"\b(FUN|DAT|LAB|SUB|UNK|s|u|thunk)_[0-9a-fA-F]{6,8}\b")
HDR = re.compile(r"^/\*.*?\*/", re.S)


def normalise_c(path: str) -> str | None:
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return None
    text = HDR.sub("", raw.decode("utf-8", "replace"))
    text = HEX.sub("0xADDR", text)
    text = NAME.sub(r"\1_ADDR", text)
    return hashlib.sha256(re.sub(r"\s+", " ", text).strip().encode()).hexdigest()


def load(image_dir: str) -> dict:
    idx = os.path.join(image_dir, "functions.json")
    if not os.path.exists(idx):
        sys.exit(f"xmatch: {idx} missing - run tools/ghidra/import.sh first")
    with open(idx, encoding="utf-8") as fh:
        data = json.load(fh)
    out = {}
    for f in data["functions"]:
        if not f.get("c_file"):
            continue
        body = normalise_c(os.path.join(image_dir, f["c_file"]))
        if body is None:
            continue
        out[f["addr"]] = {
            "addr": f["addr"],
            "name": f["name"],
            "size": f["size"],
            "callers": f["callers"],
            "strings": tuple(sorted(f.get("strings") or ())),
            "body": body,
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", help="source image dir, e.g. out/ghidra/gx80")
    ap.add_argument("dst", help="target image dir, e.g. out/ghidra/gx9_b3e8")
    ap.add_argument("-o", "--out", default="-")
    ap.add_argument("--min-size", type=int, default=8, help="ignore bodies smaller than this")
    args = ap.parse_args()

    src = load(args.src)
    dst = load(args.dst)
    print(f"xmatch: {args.src} {len(src)} functions | {args.dst} {len(dst)} functions", file=sys.stderr)

    # exact: (body hash, size) -> addresses
    def bucket(fn):
        b = collections.defaultdict(list)
        for f in fn.values():
            if f["size"] >= args.min_size:
                b[(f["body"], f["size"])].append(f["addr"])
        return b

    bs, bd = bucket(src), bucket(dst)

    # strings+size fallback for bodies that did not match exactly
    strmap = collections.defaultdict(list)
    for f in dst.values():
        if f["strings"] and f["size"] >= args.min_size:
            strmap[(f["strings"], f["size"])].append(f["addr"])

    rows = []
    exact_uniq = exact_multi = strcand = 0
    for key, saddrs in bs.items():
        daddrs = bd.get(key)
        if daddrs:
            cls = "exact" if len(saddrs) == 1 and len(daddrs) == 1 else "exact-multi"
            if cls == "exact":
                exact_uniq += 1
            else:
                exact_multi += 1
            for sa in saddrs:
                for da in daddrs:
                    rows.append((cls, src[sa], dst[da], f"body+size({src[sa]['size']})"))
            continue
        # fallback: unique string set + same size
        for sa in saddrs:
            s = src[sa]
            if not s["strings"]:
                continue
            cand = strmap.get((s["strings"], s["size"]))
            if cand and len(cand) == 1:
                strcand += 1
                rows.append(("strings", s, dst[cand[0]], "same string refs + size"))

    out = sys.stdout if args.out == "-" else open(args.out, "w", encoding="utf-8", newline="\n")
    with out:
        out.write("class\tsrc_addr\tsrc_name\tsrc_size\tdst_addr\tdst_name\tdst_size\tevidence\n")
        for cls, s, d, ev in rows:
            out.write(f"{cls}\t{s['addr']}\t{s['name']}\t{s['size']}\t{d['addr']}\t{d['name']}\t{d['size']}\t{ev}\n")

    total = len(src)
    print(
        f"xmatch: exact-unique={exact_uniq} exact-multi-groups={exact_multi} "
        f"string-candidates={strcand} rows={len(rows)} "
        f"-> {exact_uniq}/{total} source functions pinned 1:1 "
        f"({100.0*exact_uniq/max(1,total):.1f}%)",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
