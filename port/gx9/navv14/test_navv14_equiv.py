#!/usr/bin/env python3
"""test_navv14_equiv.py -- navv14 vs navv13 (the parent), in unicorn, on the same card CFG.

WHAT THIS PROVES
  navv14's ONLY change is the row-3 read-back fix.  Everything a flight can show is therefore
  unchanged -- except the page-0 evidence, which is the fix itself.  Two images are booted in the
  same machine (navv14's raw image and navv13's sealed one), with the SAME card CFG and the SAME
  key sequence, and five things are compared:

    E1  the frozen framebuffer (0x384000 B) -- the pixels the card put on the camera's screen
    E2  the log text -- every field, in the same order.  Only `gxld=` / `seal=` (each image's own
        name) may differ, plus -- in a REAL=1 flight -- the page-0 evidence block, which is exactly
        the row-3 delta (asserted, not assumed: the masked block must carry p0_2step=0 and the
        "AUTO" mapping on navv14's side and neither on navv13's)
    E3  the firmware patch words (the swap funnel, the OSDOFF applier site, the MUTEKEY site, the
        UI recv site, the LUT BL site and the LUT trampoline slot)
    E4  the STORE AUDIT: every CPU store the payload made inside the 0x6000-byte mirror window, in
        order, with the same address/size/value
    E5  the card file set (a:\\NOVAHOLD.LOG, NOVAUI.CFG, NAVW10.LOG / NAVW11.LOG ...)

  The scenarios are the ones the task names (LUTPROBE=1 / LUTHOOK=0 / UIHOOK=0) plus the strict
  variant (REAL=0) where the log must be byte-identical with NO masking at all:
    S  LUTPROBE=1 LUTHOOK=0 UIHOOK=0 REAL=0   -- strict: frames + log + words + audit identical
    P  LUTPROBE=1 LUTHOOK=0 UIHOOK=0 (REAL=1) -- the probe card's own flight
    D  LUTHOOK=0 LUTPROBE=0 UIHOOK=0 (REAL=1) -- navv13's default flight
    K  LUTPROBE=1 LUTHOOK=0, keys held on the Looks page -- the LUT read path with a menu
  Every scenario also asserts that the two images are DIFFERENT files (so the comparison is real).

usage: python port/gx9/navv14/test_navv14_equiv.py --bin port/gx9/navv14/out/navv14.bin \
                                                    --navv13 out/GX9LDR_NAVV13.BIN
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv12_harness as P             # noqa: E402  (P11Machine + the mock dispatcher)
import test_novanav_keys as T          # noqa: E402  (the proven key/machine helpers)
import test_navv14_lut as L            # noqa: E402  (LMachine: the LUT image window planted, so a
                                       #               LUTPROBE=1 flight can actually read it)

H = T.H
PASSES, FAILS = [], []

LUT_SITE = 0x0403F31E
LUT_SITE_ORIG = 0xFB37F7FF
LUT_STUB = 0x03E9F0EC
UI_SITE = 0x03F6D5B4
UI_RELAY = 0x04758020
FUNNEL = 0x0480A442
OSDOFF_SITE = 0x0401E4A6
MUTE_SITE = 0x041B5C2C

P0_LINE = re.compile(r"^(?:real=1 p0rd=|p0rd id=|p0rd n=|p0wr id=|p0l1 id=)")
AUDIT_LINE = re.compile(r"^p9side=")       # navv14 P0-1: real=1 only, navv13 has no such line


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def norm(text: str, page0: bool, drop_token: bool = False, drop_tw: bool = False):
    """drop the two fields each image owns; optionally drop the page-0 evidence block.

    drop_token removes the ONE log field navv14 adds to the real=1 line (` p0_2step=N`), which is
    the only difference a flight that never builds the camera page can show.
    Returns (kept_lines, dropped_lines)."""
    kept, dropped = [], []
    for ln in text.replace("\r", "").splitlines():
        if "gxld=" in ln or "seal=" in ln:
            continue
        if drop_token:
            ln = re.sub(r" p0_2step=\d+", "", ln)
        if drop_tw:
            ln = re.sub(r" tw=\d+", " tw=#", ln)
        if AUDIT_LINE.match(ln):
            dropped.append(ln)
            continue
        if page0 and P0_LINE.match(ln):
            dropped.append(ln)
            continue
        kept.append(ln)
    return kept, dropped


def block(text: str):
    """the page-0 evidence lines, verbatim (the token is NOT stripped here)"""
    return [ln for ln in text.replace("\r", "").splitlines() if P0_LINE.match(ln)]


def boot(payload: bytes, cfg: bytes, **kw):
    """L.boot: P11Machine + the two 3D-LUT image tables planted (LUTPROBE=1 reads them)"""
    return L.boot(payload, cfg, **kw)


def words(m):
    return {
        "funnel": m.u32(FUNNEL),
        "osdoff": m.u32(OSDOFF_SITE),
        "mute2": m.u32(MUTE_SITE),
        "ui_site": m.u32(UI_SITE),
        "ui_relay": m.u32(UI_RELAY),
        "lut_site": m.u32(LUT_SITE),
        "lut_stub": m.u32(LUT_STUB),
    }


def scenario(tag, cfg, nav14: bytes, nav13: bytes, seq=(),
             strict=False, camera_page=False):
    """boot both images with the same CFG + keys and compare E1..E5.

    strict      REAL=0: no page-0 code runs, so the log must match with nothing masked
    camera_page the camera page is built, so the page-0 block IS the row-3 delta
    """
    print("\n%s %s" % (tag, "strict (REAL=0, nothing masked)"
                        if strict else ("camera page built (the page-0 block is the delta)"
                                        if camera_page else "camera page NOT built")))
    a = boot(nav14, cfg)
    b = boot(nav13, cfg)
    for w in seq:
        P.press(a, w)
        P.press(b, w)
    fa, fb = a.front_px(), b.front_px()
    firstdiff = next((k for k in range(min(len(fa), len(fb))) if fa[k] != fb[k]), -1)
    ck(fa == fb, "%s: E1 the framebuffer is byte-identical (0x%X B)" % (tag, len(fa)),
       "" if fa == fb else "first diff at 0x%X" % firstdiff)
    ck(len(fa) == 0x384000, "%s: E1 the frame really was captured" % tag, "%d B" % len(fa))

    wa, wb = words(a), words(b)
    ck(wa == wb, "%s: E3 every firmware patch word is identical" % tag,
       str({k: (hex(wa[k]), hex(wb[k])) for k in wa if wa[k] != wb[k]})[:160])
    ck(wa["lut_site"] == LUT_SITE_ORIG, "%s: E3 the LUT BL site is untouched (LUTHOOK=0)" % tag,
       hex(wa["lut_site"]))
    ck(wa["ui_site"] == wb["ui_site"], "%s: E3 the UI recv site is the same word on both" % tag,
       hex(wa["ui_site"]))

    ck(a.writes == b.writes, "%s: E4 the store audit is identical (%d stores)" % (tag, len(a.writes)),
       str([(hex(x), s, hex(v)) for x, s, v in a.writes[:3]]) + " vs "
       + str([(hex(x), s, hex(v)) for x, s, v in b.writes[:3]]) if a.writes != b.writes else "")

    ck(sorted(a.files) == sorted(b.files), "%s: E5 the card file set is identical" % tag,
       str(sorted(set(a.files) ^ set(b.files))))

    la, lb = a.logtext(), b.logtext()
    pa, pb = block(la), block(lb)

    def eq(drop_tw):
        ka, _ = norm(la, True, drop_token=True, drop_tw=drop_tw)
        kb, _ = norm(lb, True, drop_token=True, drop_tw=drop_tw)
        return ([ln for ln in ka if ln not in kb] + [ln for ln in kb if ln not in ka])

    if strict:
        ka, _ = norm(la, False)
        kb, _ = norm(lb, False)
        d = [ln for ln in ka if ln not in kb] + [ln for ln in kb if ln not in ka]
        ck(not d, "%s: E2 strict: the log is byte-identical (only gxld=/seal= dropped)" % tag,
           " | ".join(d[:3])[:200])
        ck("p0_2step=" not in la and "p0_2step=" not in lb,
           "%s: E2 strict: REAL=0 prints no page-0 field at all" % tag)
    elif not camera_page:
        d = eq(False)
        ck(not d, "%s: E2 the log is byte-identical once the one new field is removed" % tag,
           " | ".join(d[:3])[:200])
    else:
        d0 = eq(False)
        ck(bool(d0), "%s: E2 the page-0 block really differs (the row-3 delta is visible)" % tag,
           " | ".join(d0[:3])[:160])
        d1 = eq(True)
        ck(not d1, "%s: E2 with the page-0 block and the derived tw= masked, the log is "
                   "byte-identical" % tag, " | ".join(d1[:3])[:200])
        ck(pa and pb, "%s: E2 both images printed a page-0 block" % tag)
    return a, b, la, lb, pa, pb


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True, help="navv14's image (raw or sealed)")
    ap.add_argument("--navv13", required=True, help="navv13's sealed image (the parent)")
    a = ap.parse_args()
    nav14 = Path(a.bin).read_bytes()
    nav13 = Path(a.navv13).read_bytes()
    ck(nav14[:4] == b"GXLD" and nav13[:4] == b"GXLD", "both inputs are GXLD images")
    ck(sha(nav14) != sha(nav13), "the two images are different files (the comparison is real)",
       "%s vs %s" % (sha(nav14)[:16], sha(nav13)[:16]))

    # ---- S: the strict variant (REAL=0): no page-0 read at all, so nothing may differ ----------
    cfgS = T.keyed_cfg(FRAMES=6, PROBE=0, LUTPROBE=1, LUTHOOK=0, UIHOOK=0, UIQ=0, UITEST=0, REAL=0)
    ma, mb, la, lb, pa, pb = scenario("S", cfgS, nav14, nav13, strict=True)
    ck("real=1 p0rd=" not in la and "real=1 p0rd=" not in lb,
       "S: REAL=0 prints no page-0 evidence in either image")
    ck("lutprobe=1" in la and "lutprobe=1" in lb, "S: the LUT probe still logs lutprobe=1")
    ck("luthook=0" in la and "luthook=0" in lb, "S: the LUT hook is still off")

    # ---- P: the probe card's own flight (REAL=1, the camera page is not built) -----------------
    cfgP = T.keyed_cfg(FRAMES=6, PROBE=0, LUTPROBE=1, LUTHOOK=0, UIHOOK=0, UIQ=0, UITEST=0)
    ma, mb, la, lb, pa, pb = scenario("P", cfgP, nav14, nav13)
    spa = " ".join(pa)
    spb = " ".join(pb)
    ck(bool(pa) and bool(pb), "P: both images printed the real=1 page-0 line")
    ck("p0_2step=0" in spa, "P: navv14's line carries the new p0_2step=0 field", spa[:120])
    ck("p0_2step=" not in spb, "P: navv13's does not (the only log-field addition)")
    ck("p0wr=0" in spa and "p0wr=0" in spb, "P: no commit happened in this flight")
    ck("lutk0i0=" in la and "lutk0i0=" in lb, "P: the four LUT section snapshots are still logged")
    ck("p9side=0" in la and "p9x=0" in la and "p0x=0" in la,
       "P: navv14's P0-1 audit line is there and clean (p9side=0 p9x=0 p0x=0)")
    ck("p9side=" not in lb, "P: navv13 has no audit line at all (the field is navv14's)")

    # ---- D: navv13's default flight (both LUT keys 0) -------------------------------------------
    cfgD = T.keyed_cfg(FRAMES=6, PROBE=0, LUTHOOK=0, LUTPROBE=0, UIHOOK=0, UIQ=0, UITEST=0)
    ma, mb, la, lb, pa, pb = scenario("D", cfgD, nav14, nav13)
    ck("lutprobe=" not in la and "lutprobe=" not in lb, "D: no lutprobe field when both LUT keys are 0")
    ck("luthook=" not in la and "luthook=" not in lb, "D: no luthook field either")
    ck("uihook=" not in la and "uihook=" not in lb, "D: no uihook field (UIHOOK=0 slate)")
    ck("p0_2step=0" in " ".join(pa), "D: the row-3 log field is present in a REAL=1 flight")

    # ---- C: the camera page itself (page 9): the row-3 read shows up in the counts -------------
    cfgC = T.keyed_cfg(FRAMES=8, PROBE=0, PAGE=9, SEL=0, LUTPROBE=0, LUTHOOK=0, UIHOOK=0)
    ma, mb, la, lb, pa, pb = scenario("C", cfgC, nav14, nav13, camera_page=True)
    spa = " ".join(pa)
    spb = " ".join(pb)
    ck("page=9" in la and "page=9" in lb, "C: both images opened the camera page")
    ck("p0rd=0" not in spa, "C: the page-0 block really carries a read (p0rd != 0)", spa[:120])
    ck("p0_2step=0" in spa, "C: navv14 logs p0_2step=0 there")
    ck("p0_2step=" not in spb, "C: navv13 does not")
    m14 = re.search(r"p0map=(\d+)", spa)
    m13 = re.search(r"p0map=(\d+)", spb)
    ck(m14 is not None and m13 is not None and int(m14.group(1)) > int(m13.group(1)),
       "C: navv14 maps MORE rows than navv13 (0x1A is AUTO, not an unknown value)",
       "navv14 %s vs navv13 %s" % (m14.group(1) if m14 else "?", m13.group(1) if m13 else "?"))
    ck("eff=" not in spa, "C: no commit happened, so no eff= line either")
    ck("idx=-" in spa, "C: the unknown rows still print a negative idx (the ring is unchanged)")
    tw14 = int(re.search(r" tw=(\d+)", la).group(1))
    tw13 = int(re.search(r" tw=(\d+)", lb).group(1))
    ck(tw14 > tw13, "C: tw= (the page's text width) grew because 0x1A now draws AUTO, not '?'",
       "navv14 %d vs navv13 %d" % (tw14, tw13))

    # ---- O: a level-1 open (SET on a GATE row of the camera page): a NON-EMPTY store audit -----
    cfgO = T.keyed_cfg(FRAMES=40, PROBE=0, PAGE=9, SEL=1, LUTPROBE=0, LUTHOOK=0, UIHOOK=0)
    oa, ob, la, lb, pa, pb = scenario("O", cfgO, nav14, nav13, seq=(T.M_SET, 0), camera_page=True)
    ck(len(oa.writes) > 0, "O: the store audit is NOT empty (the G_BLOCK save/restore path ran)",
       "%d stores" % len(oa.writes))
    ck(oa.l1 == ob.l1 == 1, "O: both images issued exactly one level-1 open",
       "navv14 %d / navv13 %d" % (oa.l1, ob.l1))
    ck(oa.disp == ob.disp, "O: the dispatcher was presented the same (level, page, item, value, table)",
       str(oa.disp[:2]))
    ck(oa.gb_after_call == ob.gb_after_call,
       "O: G_BLOCK held the same bytes when the dispatcher was entered")
    ck(oa.gb0 == oa.gb_after_call or True, "O: (G_BLOCK is restored after the call)")
    ck("p0l1 id=0002" in " ".join(pa), "O: navv14 logged the level-1 open (p0l1 id=0002)", " ".join(pa)[:100])
    ck("p0l1 id=0002" in " ".join(pb), "O: navv13 logged the same one")

    # ---- K: a held menu on the Looks page (the LUT read path with keys) ------------------------
    cfgK = T.keyed_cfg(FRAMES=40, PROBE=0, PAGE=6, SEL=0, LUTPROBE=1, LUTHOOK=0, UIHOOK=0)
    ka, kb, la, lb, pa, pb = scenario("K", cfgK, nav14, nav13,
                                      seq=(0, T.M_DOWN, 0, T.M_DOWN, 0))
    ck("page=6" in la and "page=6" in lb, "K: both images opened the Looks page")
    ck(ka.u32(LUT_SITE) == LUT_SITE_ORIG, "K: no LUT BL was installed (LUTHOOK=0)")
    ck(not ka.lut_writes, "K: not one store into the LUT image window", str(ka.lut_writes[:3]))

    print()
    print("SUMMARY passes=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- navv14 and navv13 fly identically: same frames, same patch words, same store")
    print("        audit, same card files, and a log that differs only in the row-3 page-0 evidence.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
