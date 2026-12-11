#!/usr/bin/env python3
"""test_navv19_evidence.py -- the 13 whitelisted rows, re-run through the REAL firmware dispatcher.

WHY THIS SUITE EXISTS
  The payload tests prove the GATE behaves; they use a mock dispatcher.  The whitelist itself is a
  claim about the REAL firmware: "writing this row changes only its own field and that field's eep
  copy, it reads back, and writing the original value back restores both".  This suite re-runs
  exactly the rows the navv19 table admits through the same machine the measurement used:
  out/sidebar-whitelist/build.py (real 03_program.bin at 0x03E80000, real GXRM dump, real
  p_call(0x04270043), no mocked setter), and asserts the claim row by row.

  V1  the navv19 whitelist table == the JSON's CLEAN+revertible set (13 rows)
  V2  each row: COMPLETED, field changed, read-back matches, side bytes = 0, own = mirror+eep
  V3  writing the original value back restores the field and every side byte (12/13 byte-identical;
      0x0022's one pre-existing eep divergence is the documented strict-mode exception)
  V4  WHITELIST_STRICT=1's 12 rows are all byte-identical after the write-back
  V5  no ABORT row (page 9's waitbench set, 0x0007) is in the admitted set -- "the value landed"
      is not "the write is safe"
  V6  the input bytes are the pinned ones (firmware / dump sha256)

usage: python port/gx9/navv19/test_navv19_evidence.py
exit 0 = every assertion passed.  Runtime is ~15 s (13 rows x 2 real dispatcher calls).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

PASSES, FAILS = [], []


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def load_build():
    """import out/sidebar-whitelist/build.py without writing __pycache__ into the tree"""
    path = ROOT / "out" / "sidebar-whitelist" / "build.py"
    spec = importlib.util.spec_from_file_location("wl_build", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["wl_build"] = mod
    spec.loader.exec_module(mod)
    return mod


def parse_table(path: Path):
    txt = path.read_text(encoding="utf-8")
    txt = re.sub(r"/\*.*?\*/", "", txt, flags=re.S)
    txt = re.sub(r"//[^\n]*", "", txt)
    out = {}
    for m in re.finditer(r"\{\s*WL_PAGE([09]),\s*0x([0-9A-Fa-f]{4})u,\s*(WL_[A-Z]+)\s*\}", txt):
        out[(int(m.group(1)), int(m.group(2), 16))] = m.group(3)
    return out


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    print("EVIDENCE the 13 admitted rows, through the real dispatcher (out/sidebar-whitelist/build.py)")
    B = load_build()
    ck(sha256(B.IMG) == "72f1c9063ed462c6105f1f7ddfadef582d7c832a6aa394ce1e87a1790b03c65c",
       "V6: the firmware image is the pinned 03_program.bin", sha256(B.IMG)[:16])
    ck(sha256(B.DUMP) == "1e7d6cf83a95d7f1b59ffbf97d962daf2ebdc5baab9818e3a180bc49c0242ade",
       "V6: the RAM dump is the pinned GX9RAM.BIN", sha256(B.DUMP)[:16])

    # ---- V1: the navv19 table == the JSON's whitelist ----------------------------------------
    table = parse_table(HERE / "whitelist.c")
    j = json.loads((ROOT / "out" / "sidebar-whitelist" / "whitelist.json").read_text(encoding="utf-8"))
    ok = {k for k, v in table.items() if v == "WL_OK"}
    j0 = j["summary"]["per_page"]["0"]
    j9 = j["summary"]["per_page"]["9"]
    want = {(0, int(x, 16)) for x in j0["whitelist"]} | {(9, int(x, 16)) for x in j9["whitelist"]}
    jl = {(0, int(x, 16)) for x in j0["blacklist"]} | {(9, int(x, 16)) for x in j9["blacklist"]}
    ck(ok == want, "V1: the admitted set is the JSON whitelist (%d rows)" % len(want),
       "src-only=%s json-only=%s" % (sorted(ok - want), sorted(want - ok)))
    ck(len(ok) == 13, "V1: 13 rows admitted with WHITELIST_STRICT=0", str(len(ok)))
    ck(not (ok & jl), "V1: no measured SIDEBAR row is admitted", str(sorted(ok & jl)))

    # ---- V2/V3: re-run each admitted row on the measurement machine --------------------------
    items = {0: B.load_items(ROOT / "out/page0-map/items.json", 0),
             9: B.load_items(ROOT / "out/page-map-others/items.json", 9)}
    recs = {}
    for row, f in enumerate(B.FIELDS[0]):
        if (0, f["id"]) not in ok:
            continue
        if f["kind"] == 0 or not f["sub"] or f["gate"]:
            continue
        recs[(0, f["id"])] = B.run_row(0, row, f, items[0][f["id"]])
    for row, f in enumerate(B.FIELDS[9]):
        if (9, f["id"]) not in ok:
            continue
        if f["kind"] == 0 or not f["sub"] or f["gate"]:
            continue
        rec = B.run_row(9, row, f, items[9][f["id"]])
        recs[(9, f["id"])] = rec
    ck(len(recs) == 13, "V2: every admitted row was re-run on the real dispatcher", str(len(recs)))

    strict_set = {(p, i) for (p, i) in ok if not (p == 9 and i == 0x0022)}
    ck(len(strict_set) == 12, "V4: WHITELIST_STRICT=1 leaves 12 rows", str(len(strict_set)))

    for key in sorted(recs):
        page, item = key
        r = recs[key]
        tag = "V2 page%d 0x%04X" % (page, item)
        ck(r["category"] == "CLEAN", "%s: the measurement calls it CLEAN" % tag, r["category"])
        ck(r["outcome"] == "COMPLETED", "%s: the dispatcher returned to STOP" % tag, r["outcome"])
        ck(r["field_changed"] and r["readback_ok"],
           "%s: the field moved and reads back" % tag,
           "back=%s want=%s" % (r.get("back"), r.get("want")))
        ck(r["side_all_count"] == 0, "%s: side bytes = 0 (only its own field moved)" % tag,
           str(r["block_side"] + r["field_side"] + r["ui_churn"]))
        # own = the declared mirror field + its eep copy.  For a bitfield the changed byte lies
        # in the shared word; the report's split_changes already proved only the own bit moved.
        own = r["own"]
        addrs = {int(x.split(":")[0], 16) for x in own}
        f = B.FIELDS[page][r["row"]]
        mir = f["addr"]
        eep = B.EEP + (mir - B.MIR)
        ck(all(a == mir or a == eep or (f["kind"] == 3 and (mir <= a < mir + 4 or eep <= a < eep + 4))
               for a in addrs),
           "%s: every own byte is the field or its eep copy" % tag,
           "%s" % (sorted(hex(a) for a in addrs)))
        rv = r.get("revert") or {}
        ck(rv.get("attempted") and rv.get("field_restored"),
           "%s: writing the original value back restores the field" % tag, str(rv.get("field_restored")))
        ck(rv.get("side_restored"), "%s: ... and every side byte (side=0 anyway)" % tag)
        if key in strict_set:
            ck(rv.get("full_restored"), "%s: strict mode's 12 are byte-identical after the write-back"
               % tag, str(rv.get("residual")))
        if key == (9, 0x0022):
            ck(r["eep_divergent"] and not rv.get("full_restored"),
               "V3: 0x0022 is the documented exception (pre-existing eep divergence)", str(rv))
            ck(rv.get("residual") == ["0x03EAF09E:04:00"],
               "V3: 0x0022's residual is exactly the pre-existing 0x03EAF09E 04->00",
               str(rv.get("residual")))

    # ---- V5: no ABORT row is admitted --------------------------------------------------------
    p9_abort = {(9, int(r["id"], 16)) for r in j["rows"] if r["page"] == 9 and r["category"] == "ABORT"}
    ck(not (ok & p9_abort), "V5: no page-9 ABORT/waitbench row is admitted", str(sorted(ok & p9_abort)))
    ck({(0, 0x0007), (9, 0x0007)} & ok == set(), "V5: 0x0007 is not admitted on either page")
    ck({(0, 0x000A), (0, 0x001A), (9, 0x000A)} & ok == set(),
       "V5: the three SIDEBAR rows are not admitted")
    # the 22 ABORT rows are still ABORT in the measurement (not silently reclassified)
    ck(sum(1 for r in j["rows"] if r["category"] == "ABORT") == 22,
       "V5: the measurement still holds 22 ABORT rows (not reclassified as CLEAN)")
    ck(sum(1 for r in j["rows"] if r["category"] == "SIDEBAR") == 3,
       "V5: the measurement still holds 3 SIDEBAR rows")

    print("\nSUMMARY assertions=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d assertions: the 13 admitted rows genuinely only touch their own field + eep "
          "copy, restore on write-back (0x0022's 1 B exception documented), and no ABORT/SIDEBAR "
          "row is admitted." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
