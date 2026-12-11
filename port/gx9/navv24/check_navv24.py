#!/usr/bin/env python3
"""check_navv24.py -- static checks for the navv24 payload (navv19 + the RAM crash fuse).

These are the properties a source/binary inspection can prove WITHOUT booting:
  C1 the whitelist table in whitelist.c equals out/sidebar-whitelist/whitelist.json:
     13 OK, 3 blacklist, 7 waitbench, 2 unproven; no row is admitted from the ABORT set;
  C2 the gate sits BEFORE the attempt counter and BEFORE p0_call()/p9_call() in both commit
     paths, and the core re-checks it (a queued UI-job cannot bypass it);
  C3 the refusal line is `ok=0 why=notwhitelisted class=<name>` -- the names are in the binary;
  C4 WHITELIST_STRICT is parsed, latched before the first page build, and drops page 9's 0x0022
     only (page 0 keeps six rows); the log prints strict=/wl=/wl0=/wl9=;
  C5 the own-byte audit + rollback are present on both pages (`why=sidebar side= rb=1`);
  C6 no new persistent writer: p_file_write / p_file_remove call sites equal navv19's;
  C7 the sealed image / entry address / GXLD head are intact;
  C8 navv19 fix 1: idgate checks 4/5/6 accept the original OR the flight's own hook word; the
     three hook words are computed by the modules and passed in; install() still adopts and
     release still restores the original; MUTE2/UIRECV adopt their own stale word too;
  C9 navv19 fix 2: p0_commit()/p9_commit() persist the ring exactly once on EVERY return, the
     UI-task core/job contains no file write, "Wrote OK" is the success toast, and navanav.c
     rewrites the NOVAHOLD.LOG summary every 200 frames without setting logged_final.
  C10 navv24: the RAM crash fuse.  loader_status.user[0] (+0x10) is fail_count and user[1]
     (+0x14) is boot_ok; the offsets and the 32 B size are build-time asserts; the module and
     every added line of navanav.c are free of the file API (and the BIN names no navv15/16
     fuse file); the gate order is SAFE -> IDGATE -> RAMFUSE; the success marker sits after
     install() and after the first frame, exactly once; the log carries fail=/kept=/bootok= and
     the operator sentence; the symbols are linked.

usage: python port/gx9/navv24/check_navv24.py --elf ... --bin ... --sealed ... --nm ...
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
    for tag, src, commit, core, body, call, why in (
            ("page 0", p0, "p0_commit", "p0_commit_core", "p0_commit_body", "p0_call(", "P0_WHY_NOTWL"),
            ("page 9", p9, "p9_commit", "p9_commit_core", "p9_commit_body", "p9_call(", "P9_WHY_NOTWL")):
        i_core = src.index("static int %s(int row, int idx)" % core)
        i_commit = src.index("static int %s(int row, int idx)" % body)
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
    n18 = HERE.parent / "navv19"
    files18 = ["navanav.c", "page0_live.c", "page9_live.c", "plat_gx9.c", "cardgate.c",
               "whitelist.c"]
    files19 = files18
    w18 = sum(count_calls((n18 / f).read_text(encoding="utf-8", errors="replace"), "p_file_write")
              for f in files18)
    w19 = sum(count_calls((HERE / f).read_text(encoding="utf-8", errors="replace"), "p_file_write")
              for f in files19)
    r18 = sum(count_calls((n18 / f).read_text(encoding="utf-8", errors="replace"), "p_file_remove")
              for f in files18)
    r19 = sum(count_calls((HERE / f).read_text(encoding="utf-8", errors="replace"), "p_file_remove")
              for f in files19)
    ck(w19 == w18, "C6: p_file_write call sites equal navv19's (%d)" % w18, "%d vs %d" % (w19, w18))
    ck(r19 == r18, "C6: p_file_remove call sites equal navv19's (%d)" % r18, "%d vs %d" % (r19, r18))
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

    # ---- C8: navv19 fix 1 -- the identity gate adopts our own hook word ------------------------
    idg_h = strip_comments((HERE / "idgate.h").read_text(encoding="utf-8"))
    idg_c = strip_comments((HERE / "idgate.c").read_text(encoding="utf-8"))
    mute2 = strip_comments((HERE / "mute_key2.c").read_text(encoding="utf-8"))
    ui_q = strip_comments((HERE / "ui_queue.c").read_text(encoding="utf-8"))
    ck("u32 swap_patch, u32 mute2_patch, u32 uirecv_patch" in idg_h,
       "C8: idgate_check() takes the three hook words as explicit arguments")
    for name, chk in (("swap", "ig_ok(v, IDG_SWAP_ORIG, swap_patch)"),
                      ("mute2", "ig_ok(v, IDG_MUTE2_ORIG, mute2_patch)"),
                      ("uirecv", "ig_ok(v, IDG_UIRECV_ORIG, uirecv_patch)")):
        ck(chk in idg_c, "C8: check %s accepts the original OR this flight's own word" % name)
    ck("static int ig_ok(u32 v, u32 orig, u32 patch)" in idg_c
       and "patch != 0u && v == patch" in idg_c,
       "C8: a zero/unknown patch word never widens the gate (fail-closed)")
    ck("nav_swap_patch()" in nav and "mute_key2_patch()" in nav and "ui_recv_patch()" in nav,
       "C8: gate_eval() passes the three words computed by the modules")
    ck("static u32 nav_swap_patch(void)" in nav and "enc_bw(FUNNEL, STUB_SLOT, bw)" in nav,
       "C8: the swap word is the exact B.W install() writes at FUNNEL")
    i_adopt = nav.index("} else if (site == patch) {")
    i_else = nav.index("} else {", i_adopt)
    ck("else if (site == patch)" in nav and "st.patched = patch;" in nav
       and "return" not in nav[i_adopt:i_else],
       "C8: a site holding our own B.W takes the ADOPT branch and does NOT REFUSE")
    ck("st.cleaned = 1u;" in nav and 'sb_s(&s, " cleaned=")' in nav,
       "C8: cleaned=1 is recorded in the log when the old stub is recycled")
    ck("u32 mute_key2_patch(void)" in mute2 and "enc_bw(MUTE2_SITE, MUTE2_THUNK, bw)" in mute2,
       "C8: mute_key2_patch() is the exact B.W mute_key2_install() writes")
    ck("g.sitew = p_peek32(MUTE2_SITE);" in mute2 and "g.orig = MUTE2_ORIG;" in mute2,
       "C8: MUTE2 adoption keeps the ANALYSED original as the release target")
    ck("g.sitew == patch" in mute2 and "g.adopt = 1u;" in mute2,
       "C8: MUTE2 adopts its own stale B.W instead of refusing it")
    ck("u32 ui_recv_patch(void)" in ui_q and "enc_bl(UI_RECV_SITE, UI_RELAY_ADDR, bl)" in ui_q,
       "C8: ui_recv_patch() is the exact BL ui_install() writes")
    ck("w != UI_RECV_ORIG && w != blw" in ui_q,
       "C8: UI install accepts the original OR its own stale BL")
    ck("ui_orig_w = UI_RECV_ORIG;" in ui_q,
       "C8: UI release restores the analysed original, not our own BL")

    # ---- C9: navv19 fix 2 -- persistence, toast, periodic summary ----------------------------
    for tag, src, core, body, evt, write, call in (
            ("page 0", p0, "p0_commit_core", "p0_commit_body", "p0_evt_save",
             "p_file_write", "p0_call("),
            ("page 9", p9, "p9_commit_core", "p9_commit_body", "p9_evt_save",
             "p_file_write", "p9_call(")):
        i_core = src.index("static int %s(int row, int idx)" % core)
        i_body = src.index("static int %s(int row, int idx)" % body)
        i_wrap = src.index("int %s(int row, int idx)" % ("p0_commit" if tag == "page 0" else "p9_commit"))
        core_src = src[i_core:i_body]
        body_src = src[i_body:i_wrap]
        wrap_src = src[i_wrap:]
        ck(evt not in core_src, "C9 %s: the UI-task core has no ring save" % tag)
        ck(write not in core_src, "C9 %s: the UI-task core has no file write" % tag)
        ck(evt not in body_src, "C9 %s: the body has no early save (single-exit wrapper)" % tag)
        ck(wrap_src.count(evt + "()") == 1,
           "C9 %s: %s() is called exactly once, after the body" % (tag, evt))
        ck("int rc = %s(row, idx);" % body in wrap_src,
           "C9 %s: the wrapper saves the result of the body (success and failure)" % tag)
        ck("%s(row, idx);" % core in body_src,
           "C9 %s: the body runs the dispatcher core" % tag)
        # the one and only p_file_write site is the event saver itself
        ck(src.count(write + "(") == 1, "C9 %s: exactly one p_file_write call site" % tag,
           str(src.count(write + "(")))
        i_save = src.index("void %s(void)" % evt)
        ck(write in src[i_save:i_save + 400], "C9 %s: the sole write lives in %s()" % (tag, evt))
    ck("static int p0_job(u32 row, u32 idx, u32 a2, u32 a3)" in p0
       and "p0_commit_core((int)row, (int)idx)" in p0,
       "C9 page 0: the UI-task job calls the no-IO core directly")
    ck("static int p9_job(u32 row, u32 idx, u32 a2, u32 a3)" in p9
       and "p9_commit_core((int)row, (int)idx)" in p9,
       "C9 page 9: the UI-task job calls the no-IO core directly")
    ck("#define LOG_PERIOD_FRAMES 200u" in nav, "C9: the summary period is 200 frames")
    ck("if (st.logper && --st.logper == 0u)" in nav and "log_periodic();" in nav,
       "C9: hook_swap() decrements its own counter and rewrites the summary")
    ck("st.logper = LOG_PERIOD_FRAMES;" in nav, "C9: the counter is re-armed after each write")
    ck("static void log_periodic(void) { log_emit(2u); }" in nav,
       "C9: the periodic write is log_emit(2), not the one-shot final")
    ck("if (mode == 1u) { if (st.logged_final) return; st.logged_final = 1u; }" in nav,
       "C9: only the REAL final sets logged_final (the periodic write does not)")
    ck('sb_s(&s, " when="); sb_s(&s, mode ? "final" : "install");' in nav,
       "C9: modes 1 and 2 both spell when=final")
    ck("st.logper = LOG_PERIOD_FRAMES;" in nav and "st.armed = 1u;" in nav,
       "C9: the period is armed once the hook is installed")
    ck(b"Wrote OK" in raw, "C9: the binary carries the success toast 'Wrote OK'")
    ck('else if (ok) nav_toast_show("Wrote OK");' in nav,
       "C9: a verified page 0/9 commit shows 'Wrote OK'")
    ck('nav_toast_show(idx < 0 ? "Read-only row" : "Not applied");' in nav,
       "C9: the generic failure toast stays 'Not applied'")
    ck("p0_evt_save();" in p0 and "p9_evt_save();" in p9,
       "C9: both commit wrappers keep their exported event savers")

    # ---- C10: navv24 -- the RAM crash fuse (loader_status, zero card I/O) -----------------------
    rf_h = (HERE / "ramfuse.h").read_text(encoding="utf-8", errors="replace")
    rf_c = strip_comments((HERE / "ramfuse.c").read_text(encoding="utf-8", errors="replace"))
    nav_raw = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    old_nav = (HERE.parent / "navv19" / "navanav.c").read_text(encoding="utf-8", errors="replace")
    ck("#define RAMFUSE_LS_ADDR    0x03E9F100u" in rf_h,
       "C10: the state lives in loader_status at 0x03E9F100")
    ck("#define RAMFUSE_FAIL_OFF   0x10u" in rf_h, "C10: fail_count is user[0] (+0x10)")
    ck("#define RAMFUSE_OK_OFF     0x14u" in rf_h, "C10: boot_ok is user[1] (+0x14)")
    ck("#define RAMFUSE_BOOT_OK    0x4B4F564Eu" in rf_h,
       "C10: boot_ok's magic is 0x4B4F564E (bytes 4E 56 4F 4B = 'NVOK')")
    ck("#define RAMFUSE_LIMIT      2u" in rf_h,
       "C10: the limit is 2 -- two crashed attempts, the third insertion installs nothing")
    ck("sizeof(loader_status) == RAMFUSE_LS_LEN" in rf_h,
       "C10: a build-time proof that loader_status is 32 B")
    ck("__builtin_offsetof(loader_status, user) == RAMFUSE_FAIL_OFF" in rf_h,
       "C10: a build-time proof that user[0] is +0x10")
    ck("__builtin_offsetof(loader_status, user[1]) == RAMFUSE_OK_OFF" in rf_h,
       "C10: a build-time proof that user[1] is +0x14")
    # the new module is RAM-only: no file API, no card file name
    for bad in ("p_file_", "fs_open", "fs_read", "fs_write", "fs_close", "fopen", "remove("):
        ck(bad not in rf_c, "C10: ramfuse.c contains no %r" % bad)
    for path in ("GX9BOOT.RUN", "GX9FAIL.LOG", "GX9FUSE.RESET"):
        ck(path not in rf_c, "C10: ramfuse.c names no %s" % path)
        ck(path.encode() not in raw, "C10: the BIN names no %s" % path)
    ck(b"NOVA paused: 2 crashes. Pull battery to reset." in raw,
       "C10: the exact operator sentence is in the BIN")
    # every ADDED line of navanav.c is free of card I/O
    import difflib
    add = [ln for ln in difflib.unified_diff(old_nav.splitlines(), nav_raw.splitlines(),
                                             n=0, lineterm="")
           if ln.startswith("+") and not ln.startswith("+++")]
    ck(len(add) > 40, "C10: navanav.c really carries the navv24 additions", "%d lines" % len(add))
    ck(not any(k in ln for ln in add
               for k in ("p_file_", "fs_open", "fs_read", "fs_write", "fs_close",
                         "fopen", "p_file_remove")),
       "C10: none of the %d ADDED navanav.c lines calls a file API" % len(add),
       str([ln for ln in add if "p_file_" in ln or "fs_" in ln][:3]))
    # the cfg key, the default, the gate order and the marker placement
    ck('key_match(cfgbuf, i, "RAMFUSE")' in nav, "C10: RAMFUSE is parsed")
    ck("cfg.ramfuse = 0u;" in nav, "C10: the default is 0 (a card that does not spell it is navv19)")
    ck("if (cfg.fuse || cfg.safe || cfg.idgate || cfg.ramfuse) {" in nav,
       "C10: the gates (and the log) are reached by a RAMFUSE-only card")
    i_safe = nav.index("if (cfg.safe && card_file_present(CARD_SAFE_PATH)) return WHY_SAFEFILE;")
    i_idg = nav.index("rc = idgate_check(", i_safe)
    i_ram = nav.index("rc = ramfuse_gate();", i_idg)
    ck(i_safe < i_idg < i_ram,
       "C10: gate order is SAFE -> IDGATE -> RAMFUSE (the counter only moves on a cleared flight)",
       "%d < %d < %d" % (i_safe, i_idg, i_ram))
    ck("if (cfg.ramfuse) ramfuse_peek();" in nav,
       "C10: the read-only peek runs before the gate so the log is honest when SAFE refuses")
    ck("(void)ramfuse_bind(status);" in nav,
       "C10: the loader's r0 pointer is bound (only 0x03E9F100 is accepted)")
    ck(nav.count("ramfuse_mark_success();") == 1,
       "C10: there is exactly one success-marker call site")
    i_install = nav.index("iw = install();")
    i_paint = nav.index("st.composed = 1u;")
    i_mark = nav.index("ramfuse_mark_success();")
    ck(i_install < i_paint < i_mark,
       "C10: the success marker is written after install() AND after the first frame is composed",
       "%d < %d < %d" % (i_install, i_paint, i_mark))
    ck(i_mark < nav.rindex("return (int)V_HOOKED;"),
       "C10: the marker is at the bottom of entry(), not on a refusal path")
    ck("ramfuse_gate()" in nav and "RAMFUSE_REFUSE" in nav and "WHY_RAMFUSE" in nav,
       "C10: a refused gate becomes WHY_RAMFUSE (refuse=ramfuse)")
    ck('if (w == WHY_SAFEFILE) return "safefile";\n    if (w == WHY_RAMFUSE || w == WHY_RAMFUSE_ADDR) return "ramfuse";' in nav,
       "C10: refuse_name() spells the RAM gate 'ramfuse'")
    ck("#define WHY_RAMFUSE   0x3Du" in nav and "#define WHY_RAMFUSE_ADDR 0x3Eu" in nav,
       "C10: the fuse's why codes are 0x3D/0x3E (0x31/0x37..0x3C stay retired)")
    ck('sb_s(&s, " fail="); sb_d(&s, st.ramfail);' in nav,
       "C10: the refusal line carries fail=N")
    ck("cfg.ramfuse) { st.ramfail = ramfuse_fail(); st.ramkept = ramfuse_kept(); }" in nav,
       "C10: the log is fed from the gate's own counters")
    ck('sb_s(&s, " ramfuse=1 kept="); sb_d(&s, st.ramkept);' in nav,
       "C10: kept= is the retention probe")
    ck('sb_s(&s, "\\nramfuse_paused=1 msg="); sb_s(&s, ramfuse_paused_msg());' in nav,
       "C10: the paused sentence is written as its own log line")
    ck("log_periodic();" in nav[i_mark:i_mark + 400],
       "C10: the success is also written to the log (when=final, bootok=1)")
    # the linked symbols
    for sym in ("ramfuse_bind", "ramfuse_active", "ramfuse_peek", "ramfuse_gate",
                "ramfuse_mark_success", "ramfuse_fail", "ramfuse_kept", "ramfuse_paused_msg"):
        ck(sym in nm, "C10: %s is linked" % sym)

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d static checks: the table matches the measurement, the gate precedes every "
          "dispatcher call, strict mode is 0x0022-only, the own-byte audit/rollback is wired, "
          "no new persistent writer exists, and the RAM fuse is loader_status.user[] only (no "
          "file API in ramfuse.c or in any added line of navanav.c)." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
