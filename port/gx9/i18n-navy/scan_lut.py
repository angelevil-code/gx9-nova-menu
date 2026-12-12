#!/usr/bin/env python3
"""scan_lut.py -- what user-visible English does navv31/34/35 (and 32/33/36) still lack a
Chinese entry for?  Read-only; it never writes into port/gx9/navv*.

WHY: reports/i18n-navy-2026-12-11.md covered navv18/navv19's copy.  navv21..navv36 added
product strings of their own (LUT strength, LUT slot, Restored:, Probe:, ...).  This script
lists every C string literal in the chosen version trees, marks the ones the current zh pack
already answers (FNV-1a id present), and then keeps only the candidates that LOOK like UI copy
-- a human still has to say which are UI and which are log fields / CFG keys / paths.

The "candidate" filter is deliberately over-inclusive: a missed UI string costs a screen, an
extra log token only costs a line in the ledger.

usage: python3 port/gx9/i18n-navy/scan_lut.py [--pack out/NOVALANG_NAVV19_ZH.BIN] [--json ...]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

from inventory import fnv, literals, read_pack  # noqa: E402

VERSIONS = ("navv31", "navv32", "navv33", "navv34", "navv35", "navv36")
PACK = ROOT / "out" / "NOVALANG_NAVV19_ZH.BIN"

# a literal is a UI CANDIDATE when it is prose rather than a field name / path / format string.
FIELDISH = re.compile(r"[=:]$|^[a-z]|_|\\|%[0-9.]*[sduxXc]|^a:|^/|^[A-Z0-9_.-]{1,6}$")
# explicit non-visible families, kept so the ledger can say WHY a literal was skipped
NONUI_FUNCS = ("sb_s", "sb_d", "sb_x2", "sb_x8", "put_s", "put_hex", "p_file_write",
               "cfg_num", "cfg_str", "lut_log_one", "ev_put", "p0_evt", "p9_evt", "p23_ev")


def scan_version(v: str, pack_ids: dict[int, str]) -> dict:
    d = ROOT / "port" / "gx9" / v
    lits = []
    for p in sorted(d.glob("*")):
        if p.suffix not in (".c", ".h"):
            continue
        for val, line, func in literals(p):
            if not val:
                continue
            lits.append(dict(en=val, file=p.name, line=line, func=func,
                             id="0x%08x" % fnv(val), zh=pack_ids.get(fnv(val), "")))
    return dict(version=v, literals=lits)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default=str(PACK))
    ap.add_argument("--json", default=str(ROOT / "out" / "i18n-lut" / "scan.json"))
    a = ap.parse_args()
    pack = read_pack(Path(a.pack))
    out = dict(pack=dict(path=a.pack, strings=len(pack)), versions={})
    for v in VERSIONS:
        if not (ROOT / "port" / "gx9" / v).is_dir():
            continue
        r = scan_version(v, pack)
        cand = [l for l in r["literals"] if not l["zh"] and not FIELDISH.search(l["en"])
                and len(l["en"]) > 1 and any(c.isalpha() for c in l["en"])]
        # de-dup by string, keep first sight + all sites
        merged = {}
        for l in cand:
            m = merged.setdefault(l["en"], dict(en=l["en"], id=l["id"], sites=[]))
            m["sites"].append("%s:%d %s" % (l["file"], l["line"], l["func"]))
        r["untranslated_candidates"] = sorted(merged.values(), key=lambda m: m["en"].lower())
        out["versions"][v] = r
        print("%s: %d literals, %d without a zh entry, %d prose-like candidates" % (
            v, len(r["literals"]), sum(1 for l in r["literals"] if not l["zh"]),
            len(r["untranslated_candidates"])))
    Path(a.json).parent.mkdir(parents=True, exist_ok=True)
    Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("json: %s" % a.json)

    # union over the three versions the brief names
    union = {}
    for v in ("navv31", "navv34", "navv35"):
        if v not in out["versions"]:
            continue
        for m in out["versions"][v]["untranslated_candidates"]:
            u = union.setdefault(m["en"], dict(en=m["en"], id=m["id"], versions=[], sites=[]))
            if v not in u["versions"]:
                u["versions"].append(v)
            u["sites"].extend(m["sites"])
    print("\n==== union navv31/34/35: %d candidates ====" % len(union))
    for m in sorted(union.values(), key=lambda m: m["en"].lower()):
        print("%-52r %s  %s" % (m["en"], ",".join(x[4:] for x in m["versions"]), m["sites"][0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
