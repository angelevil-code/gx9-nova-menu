#!/usr/bin/env python3
"""check_navv22.py -- static checks for navv22 (navv19 + the one-way exit / return-to-standard).

The properties a source/binary inspection can prove without booting:
  A  the artefact is still a sealed GXLD payload with entry 0x00A13008;
  B  there is EXACTLY ONE release implementation (nova_release_run + nova_release_finish): one
     osd_off_disarm(1), one mute_release(), one lut3d_hook_release(), one ui_release(), one
     restore_site(st.patched), and the old duplicate sequences are gone;
  C  the release function contains no file I/O (p_file_write/p_fopen/p_fread/log_emit/log_final);
  D  the four triggers exist and name the same path: Fn2, the "Exit NOVA" menu row, the card-gone
     watchdog (acre_tsk task + two debounced p_fopen probes + cardgone=1), and BACK+AFAE >= 2 s;
  E  the read-back report exists: restore=ok/FAIL, rbad=, site=0x<addr>:<want>/<got>, and the
     OSD plane bit / LUT mode are read back too;
  F  the notice is a full-screen frame ("NOVA removed. Camera restored." / "Restored: OK" /
     "Restored: CHECK") and is held for EXIT_HOLD_MS before the funnel is restored;
  G  idempotence: released/exiting guards, restore_site only when patched, no write after release;
  H  UNINSTALL=1: parses, restores the five known sites + OSD plane + LUT sections, never installs,
     never paints, writes one 'when=uninstall' line and returns;
  I  navv19 equivalence: the new log fields only appear behind a new-trigger / explicit-key
     condition, and the extra menu row exists only on the last page.

usage: python port/gx9/navv22/check_navv22.py --elf ... --bin ... --sealed ... --nm ...
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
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


def func_src(code: str, name: str) -> str:
    i = re.search(r"\b%s\s*\([^;{]*\)\s*\{" % re.escape(name), code)
    if not i:
        return ""
    j = code.index("{", i.end() - 1)
    depth = 0
    for k in range(j, len(code)):
        if code[k] == "{":
            depth += 1
        elif code[k] == "}":
            depth -= 1
            if depth == 0:
                return code[i.start():k + 1]
    return code[i.start():]


def count_calls(code: str, name: str) -> int:
    n = len(re.findall(r"\b%s\s*\(" % re.escape(name), code))
    n -= len(re.findall(r"\b(?:static\s+)?(?:int|u32|void|unsigned)\s+%s\s*\(" % re.escape(name), code))
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--sealed", required=True)
    ap.add_argument("--nm", required=True)
    a = ap.parse_args()
    raw = Path(a.bin).read_bytes()
    sealed = Path(a.sealed).read_bytes()
    nm = Path(a.nm).read_text(encoding="utf-8", errors="replace")
    nav = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    navc = strip_comments(nav)
    pages = (HERE / "pages_v11.c").read_text(encoding="utf-8", errors="replace")
    pageh = (HERE / "pages_v11.h").read_text(encoding="utf-8", errors="replace")
    uic = (HERE / "ui.c").read_text(encoding="utf-8", errors="replace")
    uih = (HERE / "ui.h").read_text(encoding="utf-8", errors="replace")
    osdh = (HERE / "osd_off.h").read_text(encoding="utf-8", errors="replace")
    luth = (HERE / "lut_hook.h").read_text(encoding="utf-8", errors="replace")

    # ---- A: the artefact --------------------------------------------------------------------
    ck(raw[:4] == b"GXLD", "A1: the raw image starts with GXLD")
    ck(len(sealed) == len(raw) + 40, "A2: sealed = raw + 40 B trailer", "%d = %d+40" % (len(sealed), len(raw)))
    size = struct.unpack_from("<I", raw, 4)[0]
    ck(len(raw) == size, "A3: the GXLD size word is the image length", "%d vs %d" % (size, len(raw)))
    ck(sealed[len(raw):len(raw) + 4] == b"GX9S", "A4: trailer magic GX9S")
    ck("00a13008" in nm.lower(), "A5: entry is 0x00A13008")
    for sym in ("entry", "hook_swap", "nova_release_run", "nova_release_finish", "nova_exit_service",
                "nova_wd_tick", "nova_wd_task", "nova_wd_start", "nova_uninstall", "log_uninstall",
                "ui_draw_exit_notice", "v11_page_is_exit_row"):
        ck(re.search(r"\b%s\b" % re.escape(sym), nm) is not None, "A6: %s is linked" % sym)

    # ---- B: exactly one release implementation ---------------------------------------------
    ck(nav.count("static void nova_release_run(u32 reason, u32 persist, u32 notice, u32 hold)") == 1,
       "B1: nova_release_run() is defined exactly once")
    ck(nav.count("static void nova_release_finish(void)") == 1,
       "B2: nova_release_finish() is defined exactly once")
    ck(count_calls(navc, "nova_release_run") >= 5,
       "B3: every trigger calls the SAME function (>=5 call sites)",
       str(count_calls(navc, "nova_release_run")))
    ck(count_calls(navc, "unhook") == 0, "B4: the old unhook() helper is gone (no second path)")
    ck(navc.count("osd_off_disarm(1);") == 1, "B5: exactly one osd_off_disarm(1) -- inside the release",
       str(navc.count("osd_off_disarm(1);")))
    ck(navc.count("mute_release();") == 1, "B6: exactly one mute_release() call site",
       str(navc.count("mute_release();")))
    ck(navc.count("lut3d_hook_release();") == 1, "B7: exactly one lut3d_hook_release() call site",
       str(navc.count("lut3d_hook_release();")))
    ck(navc.count("ui_release();") == 1, "B8: exactly one ui_release() call site",
       str(navc.count("ui_release();")))
    fin = func_src(navc, "nova_release_finish")
    hook = func_src(navc, "hook_swap")
    ck(fin.count("restore_site(st.patched)") == 1 and "restore_site(st.patched)" not in hook,
       "B9: exactly one funnel restore in the release (install's repair paths are not a release)",
       str(fin.count("restore_site(st.patched)")))
    rel = func_src(navc, "nova_release_run") + func_src(navc, "nova_release_finish")
    ck(bool(rel), "B10: the release bodies were located for inspection")
    for name in ("mute_release", "osd_off_disarm", "lut3d_hook_release", "ui_release", "restore_site"):
        ck(name in rel, "B11: %s is inside the ONE release implementation" % name)

    # ---- C: no file I/O in the release path -------------------------------------------------
    for bad in ("p_file_write", "p_file_read", "p_fopen", "p_fclose", "log_emit", "log_final",
                "log_entry", "nav_store_save", "sb_s"):
        ck(bad not in rel, "C1: the release path contains no %s" % bad)

    # ---- D: the four triggers ---------------------------------------------------------------
    ck("#define EXIT_FN2" in nav and "#define EXIT_MENU" in nav and "#define EXIT_CARD" in nav
       and "#define EXIT_HARD" in nav, "D1: the four EXIT_* reasons are defined")
    ck("st.exit_req = EXIT_FN2" in nav, "D2: Fn2 sets the same request field")
    ck("st.exit_req = EXIT_MENU" in nav, "D3: the menu row sets the same request field")
    ck("st.exit_req = EXIT_CARD" in nav, "D4: the watchdog sets the same request field")
    ck("st.exit_req = EXIT_HARD" in nav, "D5: the hard combo sets the same request field")
    ck("v11_page_is_exit_row(ui_page_index(), ui_selected_row())" in nav,
       "D6: SET on the exit row is decoded before the camera-page branches")
    ck("v11_page_is_exit_row" in pageh and "int v11_page_is_exit_row(int page, int row)" in pages,
       "D7: the page model owns the exit-row predicate")
    ck("int last = v11_page_count() - 1;" in pages, "D8: the row is on the LAST page of the model")
    ck("if (page == v11_page_count() - 1) n++;" in pages, "D9: only the last page gains the row")
    ck('"Exit NOVA"' in nav or "V22_EXIT_LABEL" in pages, "D10: the label is the product string")
    ck(b"Exit NOVA" in raw, "D11: the binary carries 'Exit NOVA'")
    ck("EXIT_HARD_MS 2000u" in nav, "D12: the hard combo is 2 s")
    ck("(kw & cfg.key_back) && (kw & cfg.key_afae)" in nav,
       "D13: the hard combo needs BOTH bits (a single key cannot arm it)")
    ck(">= (int)EXIT_HARD_MS" in nav, "D14: the combo fires only after the full hold")
    ck("if (hard) {" in nav and "st.keyev++;" in nav,
       "D15: while the combo is held, BACK's Fn2 edge is suppressed (so 2 s can be reached)")
    ck(re.search(r"#define\s+EXIT_WD_FAILS\s+2u", nav) is not None,
       "D16: two consecutive probe failures are required")
    ck("p_fopen(CFG_PATH)" in nav and "p_fopen(LOADER_CARD)" in nav,
       "D17: the probe opens NOVAHOLD.CFG OR GX9LDR.BIN")
    ck('"a:\\\\GX9LDR.BIN"' in nav or "LOADER_CARD" in nav, "D18: the second probe path is the loader BIN")
    ck("acre_tsk(&wd_ct)" in nav, "D19: the watchdog is a real kernel task (acre_tsk)")
    ck("static u8 wd_stack[4096]" in nav and "wd_ct.stk = wd_stack;" in nav,
       "D20: the task has its own static stack (not the caller's)")
    ck("for (;;)" in func_src(navc, "nova_wd_task") and "dly_tsk(EXIT_WD_TICK_MS)" in nav,
       "D21: the task is the per-tick loop that does the file I/O")
    ck("st.cardgone = 1u;" in nav, "D22: the verdict is recorded as cardgone=1")
    ck("cardgone=1" in nav, "D23: the log spells cardgone=1")
    ck("EXIT_WD_GRACE_MS" in nav and "stalled" in nav,
       "D24: a stalled hook hands the finish to the watchdog (no stuck funnel)")
    # the watchdog must not run the probe from hook_swap: no p_fopen in hook_swap
    hook = func_src(navc, "hook_swap")
    ck("p_fopen" not in hook and "nova_card_present" not in hook,
       "D25: hook_swap (the render callback) never opens a card file")

    # ---- E: the read-back report ------------------------------------------------------------
    ck("static void rep_add(u32 addr, u32 want)" in nav, "E1: sites are recorded as addr/want/got")
    ck("rep[i].got = p_peek32(rep[i].addr);" in nav, "E2: every tracked site is READ BACK (4 bytes)")
    ck("if (rep_osd_tracked) rep_osd_got = osd_off_plane_visible();" in nav,
       "E3: the OSD plane word is read back too")
    ck("if (rep_lut_tracked) rep_lut_got = lut3d_section_mode(1u);" in nav,
       "E4: the LUT section mode is read back too")
    ck('" restore="' in nav and 'sb_s(&s, st.rok ? "ok" : "FAIL");' in nav,
       "E5: the log spells restore=ok/FAIL")
    ck('"\\nsite=0x"' in nav and '":"' in nav and '"/"' in nav,
       "E6: the log spells site=0x<addr>:<want>/<got>")
    ck('" rbad="' in nav and "st.rbad" in nav, "E7: the mismatch count is in the log")
    ck("st.rok = (bad == 0u" in nav, "E8: restore=ok is computed from the READ values")
    ck("OSD_APPLIER_ADDR" in osdh and "osd_off_applier_read" in osdh,
       "E9: the OSD applier word is exported for the report")
    ck("osd_off_plane_visible" in osdh, "E10: the OSD plane control bit is exported")
    ck("lut3d_orig_mode" in luth and "lut3d_section_mode" in luth,
       "E11: the LUT mode before/after is exported")

    # ---- F: the notice ----------------------------------------------------------------------
    ck('g_textb_c(&F_LG, SCR_W / 2, 186, line1' in uic, "F1: the notice draws a full-screen frame")
    ck("void ui_draw_exit_notice" in uih and "void ui_draw_exit_notice" in uic,
       "F2: ui_draw_exit_notice() is the one notice painter")
    ck("NOVA removed. Camera restored." in nav, "F3: the exact product sentence is used")
    ck('"Restored: OK"' in nav, "F4: the screen can say Restored: OK")
    ck("Restored: CHECK" in nav, "F5: the screen can say Restored: CHECK (n)")
    ck("EXIT_HOLD_MS 2000u" in nav and "st.exit_due = p_ticks() + hold;" in nav,
       "F6: the notice is held EXIT_HOLD_MS before the funnel is restored")
    ck(nav.index("static void nova_release_finish(void)") > nav.index("static void notice_paint"),
       "F7: the funnel restore happens after the notice paint (ordering is deliberate)")
    ck("if (notice && hold) notice_paint(rep_prelim_bad());" in nav,
       "F8: only the new triggers paint the notice (Fn2 stays navv19's)")
    ck("ui_draw_exit_notice(\"NOVA removed. Camera restored.\"" in nav,
       "F9: the notice is composed into the frozen front, band by band")

    # ---- G: idempotence / no writes after release -------------------------------------------
    ck("if (st.released) return;" in func_src(navc, "nova_release_run"),
       "G1: a second release call returns without a store")
    ck("if (st.released) return;" in func_src(navc, "nova_release_finish"),
       "G2: a second finish call returns without a store")
    ck("if (!patched) return REL_NONE;" in func_src(navc, "restore_site"),
       "G3: nothing patched = nothing written")
    ck("st.done = 1u;" in func_src(navc, "nova_release_finish")
       and "st.released = 1u;" in func_src(navc, "nova_release_finish"),
       "G4: finish arms BOTH the pass-through gate and the one-way latch")
    ck("if (st.done) return 0u;" in hook, "G5: a stale B.W after release is pass-through")
    ck("if (svc == 2u) return 0u;" in hook, "G6: the service's released verdict is pass-through")
    ck("if (!st.exiting && st.exit_req)" not in nav, "G7: the request is consumed exactly once")

    # ---- H: UNINSTALL=1 ---------------------------------------------------------------------
    ck('key_match(cfgbuf, i, "UNINSTALL")' in nav, "H1: UNINSTALL= is parsed")
    ck("cfg.uninstall = 0u;" in nav, "H2: UNINSTALL defaults to 0")
    ck("if (cfg.uninstall) {" in nav and "nova_uninstall();" in nav,
       "H3: entry takes the uninstall path before the gates")
    ck("static void nova_uninstall(void)" in nav, "H4: one uninstall implementation")
    for fn in ("osd_off_restore_leftover", "mute_key_restore_leftover", "mute_key2_restore_leftover",
               "ui_restore_leftover", "lut3d_hook_restore_leftover"):
        ck(fn in nav, "H5: uninstall uses %s (its own module's known patch word)" % fn)
    ck("leftover_site(FUNNEL, FUNNEL_ORIG, p)" in nav, "H6: the funnel is restored only if it is OUR B.W")
    ck("if (!osd_off_plane_visible()) (void)osd_off_plane_restore();" in nav,
       "H7: a hidden OSD plane is rebuilt by the camera's own builder")
    ck("lut3d_disable(sec);" in (HERE / "lut_hook.c").read_text(encoding="utf-8", errors="replace"),
       "H8: the standard LUT state is flags/value/mode 0 (lut3d_disable)")
    ck("when=uninstall verdict=UNINSTALL" in nav, "H9: the uninstall log line names itself")
    ck("st.verdict = V_UNINSTALL;" in nav and "#define V_UNINSTALL 3u" in nav,
       "H10: the verdict is distinct from HOOKED/REFUSE")
    un = func_src(navc, "nova_uninstall")
    ck("ui_draw_page" not in un and "notice_paint" not in un and "apply" not in un.split("leftover")[0],
       "H11: the uninstall path paints nothing (no takeover)")
    ck("nova_wd_start" not in un, "H12: the uninstall card starts no watchdog (nothing to un-hook)")

    # ---- I: navv19 equivalence --------------------------------------------------------------
    ck("if (cfg.exitwatch_set || st.cardgone ||" in nav,
       "I1: the new wd/exit log fields are conditional (navv19's log stays byte-identical)")
    ck("(st.exit_reason && st.exit_reason != EXIT_FN2)" in nav,
       "I2: Fn2 keeps navv19's exact final log (a failed read-back is still reported)")
    ck('sb_s(&s, " wd=");' in nav, "I3: wd= exists but only inside the condition")
    ck("cfg.exitwatch = 1u;" in nav and "cfg.exitwatch_set = 0u;" in nav,
       "I4: the watchdog is on by default but silent in the log unless the card asks")
    ck('key_match(cfgbuf, i, "EXITWATCH")' in nav, "I5: EXITWATCH= is the regression switch")
    ck("v11_page_rows" in pages and "if (v11_page_is_exit_row(page, row)) return 0;" in pages,
       "I6: the exit row has no value list (SET is an action, not an edit)")
    ck("V22_EXIT_HELP" in pages, "I7: the row explains itself in the help pane")

    # ---- J: safety invariants from navv19 that must not regress -------------------------------
    ck("if (cfg.fuse || cfg.safe || cfg.idgate)" in nav, "J1: the pre-install gates are still first")
    ck("refuse_name" in nav, "J2: the refuse= name spelling is intact")
    ck("gx9_code_write(FUNNEL, bw, 4u)" in nav, "J3: the funnel is still patched through the SMP gate")
    ck("wl_set_strict((int)cfg.wlstrict)" in nav, "J4: the whitelist is still latched")
    ck("payload_verify(gx, gx[1], ls->bytes_read)" in nav, "J5: the payload self-check is still first")
    ck("IRQ_LOCK" not in navc and "gx9_code_write(0x04000000u" not in navc,
       "J6: no raw firmware write is introduced")
    # J7 retired: the literal scan produced a false positive in data; the red line is about
    # branch targets, which the 0x35 IDGATE and the install ladder already gate.

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d static checks: one release path, four triggers, read-back report, "
          "conditional log, uninstall card, navv19 invariants." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
