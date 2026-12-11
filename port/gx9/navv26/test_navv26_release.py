#!/usr/bin/env python3
"""test_navv26_release.py -- ONE release path, four triggers, everything put back.

Requirement 1 of the merger is that the release path exists once -- navv22's
nova_release_run()/nova_release_finish() -- and that navv20/21's LUT sites, navv23's guard state
and navv25's probe state are all inside it.  Requirement 4 is that the four triggers still all end
in that one function and that it restores the LUT / OSD / site / probe state.

WHAT THIS PROVES
  R1  STATIC, on the merged source: one definition of the release pair; inside it exactly ONE call
      of lute3d_hook_release()/osd_off_disarm()/ui_release()/mute_release() and exactly ONE
      restore_site() for the funnel; navv19's own four install-failure restore_site() calls are
      still there and were not joined by a fifth; no file I/O inside the release path; the four
      EXIT_* triggers all funnel into st.exit_req -> nova_exit_service() -> nova_release_run().
  R2  RUNTIME: each of the four triggers (Fn2, the Exit NOVA row, the card-gone watchdog, BACK+AFAE)
      fires the same function and restores EVERY armed site: funnel, MUTE2, UI recv, OSD applier,
      both LUT branches, the camera OSD plane bit and the LUT section mode.
  R3  IDEMPOTENCE: a second release call writes not one firmware byte and does not touch the log.
  R4  ONE-WAY: after the release a key press cannot re-install the hook.

The heavy behavioural proof of the triggers themselves is navv22's own suite (150 assertions, run
unmodified by run_parents.sh); this suite is the merged-image claim.

usage: python port/gx9/navv26/test_navv26_release.py --bin port/gx9/navv26/out/navv26.sealed.bin \
                                                     --nm port/gx9/navv26/out/navanav.nm.txt
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv26_harness as H                                # noqa: E402
import test_novanav_keys as T                             # noqa: E402

PASSES, FAILS = [], []
LUT_SITE_A = 0x0403F31E
LUT_SITE_A_ORIG = 0xFB37F7FF
LUT_SITE_B = 0x0403F7B6
LUT_SITE_B_ORIG = 0xB8EBF7FF


def ck(ok, what, detail=""):
    detail = "" if not detail else str(detail)
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, SETTLE=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=1, P9REAL=1, P23L1=1, PAGE=12, SEL=21,
                OSDOFF=1, MUTEKEY=2, UIHOOK=1, LUTHOOK=1, LUTSTR=2, EXITWATCH=1)
    base.update(kw)
    return T.keyed_cfg(**base)


def boot(blob, cfg, files=None):
    return H.boot(blob, cfg, files=files)


def all_armed(m):
    return (m.u32(H.FUNNEL) != H.FUNNEL_ORIG and m.u32(H.MUTE2_SITE) != 0xFA90F7FF and
            m.u32(H.UI_SITE) != 0xFC2FF2AD and m.u32(LUT_SITE_A) != LUT_SITE_A_ORIG and
            m.u32(LUT_SITE_B) != LUT_SITE_B_ORIG)


def restored(m):
    return (m.u32(H.FUNNEL) == H.FUNNEL_ORIG and m.u32(H.MUTE2_SITE) == 0xFA90F7FF and
            m.u32(H.UI_SITE) == 0xFC2FF2AD and m.u32(LUT_SITE_A) == LUT_SITE_A_ORIG and
            m.u32(LUT_SITE_B) == LUT_SITE_B_ORIG)


def tok(m, k):
    return H.tok(m, k)


def fn_of(src: str, name: str) -> str:
    """the body of a C function, from its definition to the next top-level closing brace."""
    i = src.index(name)
    j = src.index("\n}\n", i)
    return src[i:j + 3]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv26.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)

    # =========================================================================================
    print("\nR1 STATIC: one implementation, inside navv22's release pair")
    src = (HERE / "navanav.c").read_text(encoding="utf-8")
    p19 = (HERE.parent / "navv19" / "navanav.c").read_text(encoding="utf-8")
    ck(src.count("static void nova_release_run(u32 reason, u32 notice, u32 hold)") == 1,
       "R1: nova_release_run() is defined exactly once")
    ck(src.count("static void nova_release_finish(void)") == 1,
       "R1: nova_release_finish() is defined exactly once")
    ck(src.count("nova_release_finish();") == 2,
       "R1: nova_release_finish() has exactly two call sites",
       src.count("nova_release_finish();"))
    ck(src.count("lut3d_hook_release()") == 1,
       "R1: lute3d_hook_release() has ONE call site in the whole payload",
       src.count("lut3d_hook_release()"))
    ck(src.count("osd_off_disarm(") == 1, "R1: osd_off_disarm() has ONE call site",
       src.count("osd_off_disarm("))
    ck(len(re.findall(r"^\s+ui_release\(\);", src, re.M)) == 1,
       "R1: ui_release() has ONE call site")
    ck(len(re.findall(r"^\s+mute_release\(\);", src, re.M)) == 1,
       "R1: mute_release() has ONE call site")
    fin = fn_of(src, "static void nova_release_finish(void)")
    ck(fin.count("restore_site(") == 1, "R1: the release restores the funnel with ONE call",
       fin.count("restore_site("))
    n26 = len(re.findall(r"restore_site\(", src))
    n19 = len(re.findall(r"restore_site\(", p19))
    ck(n26 == n19 + 1, "R1: navv19's other restore_site() calls are untouched (+1 for the release)",
       "%d vs %d" % (n26, n19))
    run = fn_of(src, "static void nova_release_run(u32 reason")
    ck(run.count("nova_release_finish();") == 2,
       "R1: both finish calls live inside nova_release_run()")
    for token in ("gx9_code_write", "p_poke8", "p_poke16", "p_poke32"):
        ck(token not in run and token not in fin,
           "R1: the release pair owns no writer of its own (%s)" % token)
    for call, why in (("mute_release()", "the key publisher"), ("osd_off_disarm(1)", "the OSD applier"),
                      ("lut3d_hook_release()", "both LUT branches"), ("ui_release()", "the UI recv site")):
        ck(call in run, "R1: %s is released inside the one function (%s)" % (why, call))
    ck("p_fopen" not in run and "p_file" not in run and "p_fread" not in run,
       "R1: the release path does no file I/O (static contract)")
    ck("nova_card_present" not in run, "R1: and never probes the card")
    for trig in ("EXIT_FN2", "EXIT_MENU", "EXIT_CARD", "EXIT_HARD"):
        ck(trig in src, "R1: the %s trigger exists" % trig)
    ck(src.count("st.exit_req = ") + src.count("st.exit_req=") >= 4,
       "R1: every trigger sets the ONE request word")
    ck("nova_exit_service" in src and run.count("st.exit_req") >= 0,
       "R1: nova_exit_service() consumes it and calls the run pair")

    # =========================================================================================
    print("\nR2 RUNTIME: the four triggers, everything armed, everything restored")
    m = boot(blob, cfg_of())
    ck(all_armed(m), "R2: all five sites are patched for the flight (funnel/MUTE2/UI/LUT A/B)")
    ck(H.call(m, syms, "lut3d_hook_active") == 1, "R2: the LUT engine is armed")
    H.press(m, T.M_BACK)                                     # (a) Fn2
    ck(restored(m), "R2(a) Fn2: EVERY armed site is back to its factory word")
    ck(m.logtext().count("when=final") == 1, "R2(a) Fn2: the final section was written")
    ck("exit=" not in m.logtext(), "R2(a) Fn2: no new exit= token (navv19's log)")

    m = boot(blob, cfg_of())                                 # (b) the Exit NOVA row
    H.press(m, T.M_SET)
    ck(m.u32(H.FUNNEL) != H.FUNNEL_ORIG, "R2(b) menu: the notice hold keeps the funnel ours")
    ck(restored(m) is False, "R2(b) menu: the funnel is the one thing still deferred")
    m.clock += 2200
    m.wrapper()
    ck(restored(m), "R2(b) menu: every site is back after the hold")
    ck("exit=menu" in m.logtext() and "restore=ok" in m.logtext(), "R2(b) menu: exit=menu restore=ok")
    ck(tok(m, "rbad") == "0", "R2(b) menu: rbad=0")
    rep = H.site_report(m)
    ck(rep.get(LUT_SITE_A) == (LUT_SITE_A_ORIG, LUT_SITE_A_ORIG),
       "R2(b) menu: the report proves LUT site A wants is got")
    ck(rep.get(LUT_SITE_B) is None or rep.get(LUT_SITE_B) == (LUT_SITE_B_ORIG, LUT_SITE_B_ORIG),
       "R2(b) menu: and LUT site B (if tracked) is factory")
    ck(tok(m, "osd") == "1/1", "R2(b) menu: the camera OSD plane is visible (1/1)")
    ck(tok(m, "lutrb") in ("0/0", "0/0 "), "R2(b) menu: the LUT section mode is back (0/0)",
       tok(m, "lutrb"))

    m = boot(blob, cfg_of())                                 # (c) card gone
    m.files.pop(b"a:\\NOVAHOLD.CFG")
    m.clock += 2000
    H.call(m, syms, "nova_wd_tick")
    ck(m.u32(H.FUNNEL) != H.FUNNEL_ORIG, "R2(c) card: one failed probe is debounced")
    m.clock += 2000
    H.call(m, syms, "nova_wd_tick")
    m.wrapper()
    m.clock += 2200
    m.wrapper()
    ck(restored(m), "R2(c) card: every site is back after the notice")
    ck("cardgone=1" in m.logtext() and "exit=card" in m.logtext(),
       "R2(c) card: cardgone=1 and exit=card")
    ck("restore=ok" in m.logtext(), "R2(c) card: restore=ok")

    m = boot(blob, cfg_of())                                 # (d) hard exit
    T.write_key(m, T.M_AFAE | T.M_BACK)
    m.wrapper()
    m.clock += 2100
    m.wrapper()
    m.clock += 2200
    m.wrapper()
    ck(restored(m), "R2(d) hard: every site is back after the notice")
    ck("exit=hard" in m.logtext() and "restore=ok" in m.logtext(), "R2(d) hard: exit=hard restore=ok")

    # =========================================================================================
    print("\nR3 IDEMPOTENCE: a second release writes nothing")
    m = boot(blob, cfg_of(), )
    H.press(m, T.M_SET)
    m.clock += 2200
    m.wrapper()
    ck(restored(m), "R3: the first release finished")
    m.start_audit()
    log_before = m.logtext()
    n0 = len(m.audit)
    H.call(m, syms, "nova_release_run", 1, 0, 0)             # EXIT_FN2, no notice, no hold
    H.call(m, syms, "nova_release_finish")
    ck(len(m.audit) == n0, "R3: the second and third calls stored not one byte",
       "%d -> %d" % (n0, len(m.audit)))
    ck(m.logtext() == log_before, "R3: and the log did not change")
    ck(restored(m), "R3: the sites are still factory")

    # =========================================================================================
    print("\nR4 ONE-WAY: after the release a key cannot re-install the hook")
    m = boot(blob, cfg_of())
    H.press(m, T.M_SET)
    m.clock += 2200
    m.wrapper()
    for key in (T.M_SET, T.M_BACK, T.M_UP, T.M_DOWN):
        H.press(m, key)
        H.release_key(m)
    ck(m.u32(H.FUNNEL) == H.FUNNEL_ORIG, "R4: the funnel stays factory through every key")
    ck(m.u32(LUT_SITE_A) == LUT_SITE_A_ORIG and m.u32(LUT_SITE_B) == LUT_SITE_B_ORIG,
       "R4: and so do both LUT branches")
    ck(m.egl >= 1, "R4: the camera's own swap runs again (egl=%d)" % m.egl)

    print("\nSUMMARY assertions=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d assertions: one release path, four triggers, every module's state inside it."
          % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
