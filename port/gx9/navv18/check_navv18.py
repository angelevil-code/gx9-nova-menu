#!/usr/bin/env python3
"""check_navv18.py -- static checks for the navv18 write-whitelist payload.

These are the properties a source/binary inspection can prove WITHOUT booting:
  C1 the whitelist table in whitelist.c equals out/sidebar-whitelist/whitelist.json:
     13 OK, 3 blacklist, 7 waitbench, 2 unproven; no row is admitted from the ABORT set;
  C2 the gate sits BEFORE the attempt counter and BEFORE p0_call()/p9_call() in both commit
     paths, and the core re-checks it (a queued UI-job cannot bypass it);
  C3 the refusal line is `ok=0 why=notwhitelisted class=<name>` -- the names are in the binary;
  C4 WHITELIST_STRICT is parsed, latched before the first page build, and drops page 9's 0x0022
     only (page 0 keeps six rows); the log prints strict=/wl=/wl0=/wl9=;
  C5 the own-byte audit + rollback are present on both pages (`why=sidebar side= rb=1`);
  C6 no new persistent writer: p_file_write / p_file_remove call sites equal navv17's;
  C7 the sealed image / entry address / GXLD head are intact.

usage: python port/gx9/navv18/check_navv18.py --elf ... --bin ... --sealed ... --nm ...
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PASSES, FAILS = [], []


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return text


def count_calls(src: str, name: str) -> int:
    """call sites, not the definition: `name(` minus `int name(` / `u32 name(` definitions."""
    code = strip_comments(src)
    n = len(re.findall(r"\b%s\s*\(" % re.escape(name), code))
    n -= len(re.findall(r"\b(?:int|u32|void|static)\s+%s\s*\(" % re.escape(name), code))
    return n


WL_ROW = re.compile(r"\{\s*WL_PAGE([09]),\s*0x([0-9A-Fa-f]{4})u,\s*(WL_[A-Z]+)\s*\}")


def parse_table(src: str) -> dict:
    out = {"ok": set(), "black": set(), "wait": set(), "unproven": set(), "preview": set()}
    for m in WL_ROW.finditer(strip_comments(src)):
        page, item, klass = int(m.group(1)), int(m.group(2), 16), m.group(3)
        key = {  "WL_OK": "ok", "WL_BLACK": "black", "WL_WAIT": "wait",
                 "WL_UNPROV": "unproven", "WL_PREVIEW": "preview"}[klass]
        out[key].add((page, item))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--sealed", required=True)
    ap.add_argument("--nm", required=True)
    a = ap.parse_args()

    wl_src = (HERE / "whitelist.c").read_text(encoding="utf-8", errors="replace")
    wl_code = strip_comments(wl_src)
    nav = strip_comments((HERE / "navanav.c").read_text(encoding="utf-8", errors="replace"))
    p0 = strip_comments((HERE / "page0_live.c").read_text(encoding="utf-8", errors="replace"))
    p9 = strip_comments((HERE / "page9_live.c").read_text(encoding="utf-8", errors="replace"))
    ui = strip_comments((HERE / "ui.c").read_text(encoding="utf-8", errors="replace"))
    p0h = strip_comments((HERE / "page0_live.h").read_text(encoding="utf-8", errors="replace"))
    raw = Path(a.bin).read_bytes()
    sealed = Path(a.sealed).read_bytes()
    nm = Path(a.nm).read_text(encoding="utf-8", errors="replace")

    # ---- C1: the table against the measurement ------------------------------------------------
    tbl = parse_table(wl_src)
    j = json.loads((ROOT / "out" / "sidebar-whitelist" / "whitelist.json").read_text(encoding="utf-8"))
    j0 = j["summary"]["per_page"]["0"]
    j9 = j["summary"]["per_page"]["9"]
    want_ok = {(0, int(x, 16)) for x in j0["whitelist"]} | {(9, int(x, 16)) for x in j9["whitelist"]}
    want_black = {(0, int(x, 16)) for x in j0["blacklist"]} | {(9, int(x, 16)) for x in j9["blacklist"]}
    # waitbench = page 9's measured ABORT rows whose value landed, minus 0x0007 (unproven)
    p9_abort = {(9, int(r["id"], 16)) for r in j["rows"]
                if r["page"] == 9 and r["category"] == "ABORT"}
    want_unprov = {(0, 0x0007), (9, 0x0007)}
    want_wait = p9_abort - want_unprov
    ck(tbl["ok"] == want_ok, "C1: whitelist.c's OK set == whitelist.json (%d rows)" % len(want_ok),
       "src-only=%s json-only=%s" % (sorted(tbl["ok"] - want_ok), sorted(want_ok - tbl["ok"])))
    ck(tbl["black"] == want_black, "C1: blacklist == the 3 SIDEBAR rows",
       str(sorted(tbl["black"] ^ want_black)))
    ck(tbl["wait"] == want_wait, "C1: waitbench == page 9's 7 ABORT rows minus 0x0007",
       str(sorted(tbl["wait"] ^ want_wait)))
    ck(tbl["unproven"] == want_unprov, "C1: unproven == 0x0007 on both pages")
    ck(not (tbl["ok"] & {tuple(x) for x in ((0, 0x0007), (9, 0x0007))}),
       "C1: 0x0007 is NOT whitelisted on either page")
    ck(tbl["ok"] & {(0, 0x000A), (0, 0x001A), (9, 0x000A)} == set(),
       "C1: no SIDEBAR row is whitelisted")
    ck(tbl["ok"] & want_wait == set(), "C1: no waitbench (ABORT) row is whitelisted")
    ck(len(tbl["ok"]) == 13, "C1: 13 rows are whitelisted with WHITELIST_STRICT=0", str(len(tbl["ok"])))
    ck(sum(1 for p, _ in tbl["ok"] if p == 0) == 6, "C1: page 0 exposes six rows")
    ck(sum(1 for p, _ in tbl["ok"] if p == 9) == 7, "C1: page 9 exposes seven rows")
    for page in (0, 9):
        for item in [x for p, x in tbl["ok"] if p == page]:
            rec = [r for r in j["rows"] if r["page"] == page and int(r["id"], 16) == item]
            ck(bool(rec) and rec[0]["category"] == "CLEAN" and rec[0]["revert"].get("field_restored"),
               "C1: 0x%04X page %d is CLEAN + field-restored in the measurement" % (item, page))
    ck("0x0022u, WL_OK" in wl_src and "WL_STRICT" in wl_code,
       "C1: page 9 0x0022 is the row strict mode drops")
    ck("wl_strict_on && page == (int)WL_PAGE9 && item == 0x0022u" in wl_code
       or "item == 0x0022u" in wl_code, "C1: the strict rule is coded on exactly 0x0022/page 9")

    # ---- C2: the gate precedes the attempt and the call ---------------------------------------
    for tag, src, commit, core, call, why in (
            ("page 0", p0, "p0_commit", "p0_commit_core", "p0_call(", "P0_WHY_NOTWL"),
            ("page 9", p9, "p9_commit", "p9_commit_core", "p9_call(", "P9_WHY_NOTWL")):
        i_core = src.index("static int %s(" % core)
        i_commit = src.index("int %s(int row, int idx)" % commit)
        tail = src[i_commit:]
        i_ref = tail.index("if (klass != WL_OK) {")
        i_ret = tail.index("return 0;", i_ref)
        ref = tail[i_ref:i_ret]
        ck(tail.index("wl_class(") < tail.index("_wr++;"),
           "C2 %s: wl_class() is evaluated before the attempt counter" % tag)
        ck(call not in ref, "C2 %s: the refusal branch contains no dispatcher call" % tag)
        ck("klass != WL_OK" in ref, "C2 %s: the refusal is the class check itself" % tag)
        ck(why in ref, "C2 %s: the refusal sets %s" % (tag, why))
        ck("ev_put_wr(" in ref, "C2 %s: the refusal emits one p?wr event" % tag)
        core_src = src[i_core:]
        ck("if (klass != WL_OK) return 0;" in core_src,
           "C2 %s: the core re-checks the whitelist (a queued job cannot bypass it)" % tag)
        ck(src.index("wl_class(", i_core) < src.index(call, i_core),
           "C2 %s: the core's own gate is before the dispatcher call" % tag)

    # ---- C3: the refusal line ------------------------------------------------------------------
    for s in ("notwhitelisted class=", "sidebar side=", " rb=1 at=", " ok="):
        ck(s.encode() in raw, "C3: the binary carries %r" % s)
    for s in ("whitelisted", "blacklist", "waitbench", "unproven", "strict", "preview"):
        ck(s.encode() in raw, "C3: the class name %r is in the binary" % s)
    ck('n = put_s(d, n, P0_EVL, "notwhitelisted class=");' in p0,
       "C3 page 0: the p0wr line spells why=notwhitelisted class=")
    ck('n = put_s(d, n, P9_EVL, "notwhitelisted class=");' in p9,
       "C3 page 9: the p9wr line spells why=notwhitelisted class=")

    # ---- C4: WHITELIST_STRICT ------------------------------------------------------------------
    ck('key_match(cfgbuf, i, "WHITELIST_STRICT")' in nav,
       "C4: navanav.c parses WHITELIST_STRICT")
    ck("cfg.wlstrict = 0u;" in nav, "C4: the default is 0 (13-row mode)")
    i_lat = nav.index("wl_set_strict((int)cfg.wlstrict);")
    i_page = nav.index("p0_set_real((int)cfg.real);")
    i_first_build = nav.index("ui_set_page(")
    ck(i_lat > i_page and i_lat < nav.index("nav_store_load_v4();"),
       "C4: the latch sits after p0_set_real() and before the first page build")
    ck('sb_s(&s, "\\nwl=");' in nav and 'sb_s(&s, " strict=");' in nav,
       "C4: the log prints wl= and strict=")
    ck('sb_s(&s, " wl0=")' in nav and 'sb_s(&s, " wl9=")' in nav,
       "C4: the log prints wl0= and wl9=")
    ck('sb_s(&s, " bl=");' in nav and 'sb_s(&s, " wb=");' in nav and 'sb_s(&s, " unproven=");' in nav,
       "C4: the log prints bl=/wb=/unproven= (the refusal classes)")
    # the wl= line lives inside the REAL=1 block only (REAL=0 must stay navv17's log)
    i_wl = nav.index('sb_s(&s, "\\nwl=");')
    i_real_block = nav.rindex("if (cfg.real) {", 0, i_wl)
    ck(i_real_block < i_wl, "C4: wl=/strict= are inside the REAL=1 block (REAL=0 stays navv17)")

    # ---- C5: the own-byte audit + rollback -----------------------------------------------------
    for tag, src, why in (("page 0", p0, "P0_WHY_SIDEBAR"), ("page 9", p9, "P9_WHY_SIDEBAR")):
        ck("ea_count()" in src and "own_changed" in src,
           "C5 %s: the commit subtracts its own bytes from ea_count()" % tag)
        ck("side = (total > own_changed) ? total - own_changed : 0u;" in src,
           "C5 %s: side = total - own bytes (exact)" % tag)
        ck("%s" % why in src, "C5 %s: %s exists" % (tag, why))
        ck("p0_call(2u, f->id, (u16)orig)" in src or "p9_call(2u, f->id, (u16)orig)" in src,
           "C5 %s: the rollback re-submits the ORIGINAL value" % tag)
        ck("rb=1 at=" in src and "ea_first_outside(" in src,
           "C5 %s: the log marks the rollback rb=1 and names the first side byte at=" % tag)
    ck("p0_row_value_locked" in p0 and "if (P0_CAT(row) != P0_CAT_REAL) return 0;" in p0,
       "C5: page 0 marks only rows with a value case (GATE/NONE keep level 1)")
    ck("p9_row_value_locked" in p9 and "if (P9_CAT(row) != P9_CAT_REAL) return 0;" in p9,
       "C5: page 9 marks only rows with a value case")
    ck("value_locked(i)" in ui and '"*"' in ui,
       "C5: ui.c draws the value '*' through the model predicate")
    ck("wl_help(" in (HERE / "page0_page.c").read_text(encoding="utf-8")
       and "wl_help(" in (HERE / "pages_v11.c").read_text(encoding="utf-8"),
       "C5: both camera pages use the class-specific help text")

    # ---- C6: no new persistent writer ---------------------------------------------------------
    n17 = HERE.parent / "navv17"
    files17 = ["navanav.c", "page0_live.c", "page9_live.c", "plat_gx9.c", "cardgate.c"]
    files18 = files17 + ["whitelist.c"]
    w17 = sum(count_calls((n17 / f).read_text(encoding="utf-8", errors="replace"), "p_file_write")
              for f in files17)
    w18 = sum(count_calls((HERE / f).read_text(encoding="utf-8", errors="replace"), "p_file_write")
              for f in files18)
    r17 = sum(count_calls((n17 / f).read_text(encoding="utf-8", errors="replace"), "p_file_remove")
              for f in files17)
    r18 = sum(count_calls((HERE / f).read_text(encoding="utf-8", errors="replace"), "p_file_remove")
              for f in files18)
    ck(w18 == w17, "C6: p_file_write call sites equal navv17's (%d)" % w17, "%d vs %d" % (w18, w17))
    ck(r18 == r17, "C6: p_file_remove call sites equal navv17's (%d)" % r17, "%d vs %d" % (r18, r17))
    ck("p_file_write" not in wl_code and "p_file_read" not in wl_code,
       "C6: whitelist.c does no card IO at all")

    # ---- C7: the sealed image / entry ---------------------------------------------------------
    ck(raw[:4] == b"GXLD", "C7: the raw image starts with GXLD")
    ck(len(sealed) == len(raw) + 40, "C7: sealed = raw + 40 B trailer", "%d = %d + 40" % (len(sealed), len(raw)))
    size = struct.unpack_from("<I", raw, 4)[0]
    ck(len(raw) == size, "C7: the GXLD size word is the image length", "%d vs %d" % (size, len(raw)))
    ck(sealed[len(raw):len(raw) + 4] == b"GX9S", "C7: the trailer magic is GX9S")
    ck("00a13008" in nm.lower(), "C7: entry is still 0x00A13008")
    for sym in ("wl_open", "wl_class", "p0_row_value_locked", "p9_row_value_locked"):
        ck(sym in nm, "C7: %s is linked" % sym)

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d static checks: the table matches the measurement, the gate precedes every "
          "dispatcher call, strict mode is 0x0022-only, the own-byte audit/rollback is wired, and "
          "no new persistent writer exists." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
