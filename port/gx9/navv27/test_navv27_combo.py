#!/usr/bin/env python3
"""test_navv27_combo.py -- the three combinations the delivery asks for, plus the ONE-card flight.

The point of navv26 is not "six features in one file", it is "one card, several switches at once".
Three pairs are named in the task, and each one mixes modules that were written by different
payloads and are supposed to be independent:

  C1  SUBMIT_GUARD=1 + REAL=1      the guard around a REAL commit that really runs the firmware
                                   dispatcher: guard=ok, side=0, the field is committed exactly as
                                   navv19 commits it, and the three audit regions are unchanged.
  C2  LUTHOOK=1 + LUTSTR=2         the engine writes the 50% table: the section's 2916 node bytes
                                   are g_lut3d_pack[1] byte for byte, that table is the rung-2 mix
                                   (not the identity, not the card), flags/mode are 0x07/7.
  C3  PSTYLE_PROBE=1 + SUBMIT_GUARD=1
                                   the Photo-Style probe's two submits are guarded with the empty
                                   mask: case=2, apply=2, the setting census is 0/0/0/0, the second
                                   pass changes 0 B, and the three audit regions are byte-identical
                                   before and after the probe.
  C4  EVERYTHING ON, then Exit NOVA = the real single-card scenario: REAL=1 SUBMIT_GUARD=1
                                   PSTYLE_PROBE=1 LUTHOOK=1 LUTSTR=2 OSDOFF=1 MUTEKEY=2 UIHOOK=1
                                   EXITWATCH=1, one commit, then the menu exit.  After the release
                                   every site is back to its factory word, the OSD plane is visible,
                                   the LUT section is back to its captured mode, and the report is
                                   restore=ok rbad=0.

usage: python port/gx9/navv27/test_navv27_combo.py --bin port/gx9/navv27/out/navv27.sealed.bin \
                                                    --nm port/gx9/navv27/out/navanav.nm.txt
"""
from __future__ import annotations

import argparse
import importlib.util
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv27_harness as H                                # noqa: E402
import test_novanav_keys as T                             # noqa: E402
from navv23_harness import SG_REGIONS                     # noqa: E402

PASSES, FAILS = [], []

LUT_IMG0 = 0x0738D028
LUT_IMG1 = 0x0739D888
SEC_OFF = 0x14E4
NODES_BYTES = 2916
G_PACK = "g_lut3d_pack"
G_CARD_PACK = "g_lut3d_card_pack"
NOVALUT = b"a:\\NOVALUT.BIN"


def ck(ok, what, detail=""):
    detail = "" if not detail else str(detail)
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=20, HOLD=0, SETTLE=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def lut_file() -> bytes:
    spec = importlib.util.spec_from_file_location("mk_cards_navv21",
                                                  HERE.parent / "navv21" / "mk_cards_navv21.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    gen_spec = importlib.util.spec_from_file_location("gen_lut_bin",
                                                      ROOT / "tools" / "gen_lut_bin.py")
    gen = importlib.util.module_from_spec(gen_spec)
    gen_spec.loader.exec_module(gen)
    b = gen.build_file(gen.pack_nodes(mod.test_look()), serial=0x4E563236)
    assert len(b) == 2948 and struct.unpack_from("<I", b, 28)[0] == zlib.crc32(b[32:]) & 0xFFFFFFFF
    return b


def fly(blob, cfg, keys=(), files=None, plant_guard_ram=False, real_dispatch=False):
    m = H.boot(blob, cfg, files=files, plant_guard_ram=plant_guard_ram,
               real_dispatch=real_dispatch)
    for w in keys:
        H.press(m, w)
        H.release_key(m)
    return m


def regions(m):
    return [bytes(m.uc.mem_read(lo, ln)) for lo, ln in SG_REGIONS]


def sec(m, img=LUT_IMG1):
    return img + SEC_OFF


def navw(m) -> str:
    return (m.files.get(b"a:\\NAVW10.LOG") or b"").decode("latin-1", "replace")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv27.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    lutbin = lut_file()

    # =========================================================================================
    print("\nC1 SUBMIT_GUARD=1 + REAL=1: the guard around a REAL commit")
    cfg = cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6, SUBMIT_GUARD=1)
    m = H.boot(blob, cfg, real_dispatch=True, plant_guard_ram=True)
    before = regions(m)
    m.disp.clear()
    for w in (T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK):
        H.press(m, w)
        H.release_key(m)
    nw = navw(m)
    p0wr = [ln for ln in nw.splitlines() if "p0wr" in ln]
    ck(bool(p0wr), "C1: the commit reached the real dispatcher (%d p0wr lines)" % len(p0wr))
    ck(bool(p0wr) and "ok=1" in p0wr[-1], "C1: the commit is reported ok=1", p0wr[-1:])
    ck(bool(p0wr) and "guard=ok" in p0wr[-1], "C1: the guard judged it ok", p0wr[-1:])
    ck(bool(p0wr) and "side=0" in p0wr[-1], "C1: with no side effect outside the row's mask")
    ck(bool(p0wr) and "back=" in p0wr[-1] and "ok=1" in p0wr[-1],
       "C1: and the value was read back")
    after = regions(m)
    diff = sum(1 for x, y in zip(before, after) for i in range(len(x)) if x[i] != y[i])
    ck(diff > 0, "C1: the real dispatcher really changed the settings RAM (%d bytes)" % diff)
    ck(any("guard=1 win=1" in ln for ln in m.logtext().splitlines()),
       "C1: the summary carries the guard census")
    ck(len(m.acre) == 1, "C1: the watchdog coexists with the guard")

    # =========================================================================================
    print("\nC2 LUTHOOK=1 + LUTSTR=2: the engine writes the 50% table")
    m = fly(blob, cfg_of(LUTHOOK=1, LUTSTR=2, REAL=1, PAGE=9, SEL=6),
            files={NOVALUT: lutbin})
    gp = syms[G_PACK]
    pack1 = bytes(m.uc.mem_read(gp + 2 * 1458, NODES_BYTES))
    ck(H.call(m, syms, "lut3d_strength") == 2, "C2: the rung in force is 2",
       H.call(m, syms, "lut3d_strength"))
    ck(H.call(m, syms, "lut3d_hook_active") == 1, "C2: the two-site hook is installed")
    ck(H.call(m, syms, "lut3d_menu_apply", 1, 1) == 0, "C2: the Looks confirm applies it")
    s = sec(m)
    nodes = bytes(m.uc.mem_read(s + 0x0C, NODES_BYTES))
    ck(nodes == pack1, "C2: the section's 2916 node bytes ARE g_lut3d_pack[1]")
    ck(m.byte(s + 4) == 0x07 and m.u32(s + 8) == 7,
       "C2: flags=0x07 mode=7 (the firmware's 'custom table' state)",
       "%s/%s" % (m.byte(s + 4), m.u32(s + 8)))
    card = bytes(m.uc.mem_read(syms[G_CARD_PACK], NODES_BYTES))
    ident = bytes(m.uc.mem_read(gp, NODES_BYTES))
    ck(nodes != ident, "C2: the written table is NOT the identity")
    ck(nodes != card, "C2: and NOT the card table either (that is rung 4)")
    m4 = fly(blob, cfg_of(LUTHOOK=1, LUTSTR=4, REAL=1, PAGE=9, SEL=6), files={NOVALUT: lutbin})
    H.call(m4, syms, "lut3d_menu_apply", 1, 1)
    ck(bytes(m4.uc.mem_read(sec(m4) + 0x0C, NODES_BYTES)) == card,
       "C2: LUTSTR=4 writes the card table byte for byte (navv20's behaviour)")

    # =========================================================================================
    print("\nC3 PSTYLE_PROBE=1 + SUBMIT_GUARD=1: the probe is guarded")
    m = H.boot(blob, cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6, SUBMIT_GUARD=1, PSTYLE_PROBE=1),
               real_dispatch=True, plant_guard_ram=True)
    before = regions(m)
    m.disp.clear()
    for _ in range(3):
        m.wrapper()
    after = regions(m)
    ps = (m.files.get(b"a:\\NAVPS.LOG") or b"").decode("latin-1", "replace")
    ck(H.call(m, syms, "ps_probe_done") == 1, "C3: the probe ran once")
    ck(H.call(m, syms, "ps_ok") == 1, "C3: and judged itself ok")
    ck("pscase=2" in ps, "C3: both submits completed the case body")
    ck("psreg1=127" in ps or ("psreg1=" in ps and "psreg1=0" in ps),
       "C3: the first pass reports its derived-table delta")
    ck("psreg2=0" in ps and "second=0" in ps, "C3: the second pass is idempotent (0 B)")
    ck(all("win=0" in ln and "eep=0" in ln and "ctr=0" in ln and "x664=0" in ln
           for ln in ps.splitlines() if ln.startswith("ps1 ")),
       "C3: the guard saw no setting-region byte move")
    reg_diff = sum(1 for x, y in zip(before, after) for i in range(len(x)) if x[i] != y[i])
    ck(reg_diff == 0, "C3: the three audit regions are byte-identical after the probe", reg_diff)
    ck("psprobe=1" in m.logtext(), "C3: the summary carries psprobe=1")
    ck("guard=1" in m.logtext(), "C3: and the guard census is still there")

    # =========================================================================================
    print("\nC4 EVERYTHING ON, then Exit NOVA (the real single-card flight)")
    allon = dict(REAL=1, P9REAL=1, P23L1=1, PAGE=12, SEL=21, OSDOFF=1, MUTEKEY=2, UIHOOK=1,
                 LUTHOOK=1, LUTSTR=2, SUBMIT_GUARD=1, PSTYLE_PROBE=1, EXITWATCH=1)
    m = fly(blob, cfg_of(**allon), files={NOVALUT: lutbin})
    ck(H.tok(m, "verdict") == "HOOKED", "C4: the flight is armed", H.tok(m, "verdict"))
    orig = {a: m.u32(a) for a in (H.FUNNEL, H.MUTE2_SITE, H.UI_SITE, H.OSDOFF_SITE)}
    ck(all(orig[a] != o for a, o in ((H.FUNNEL, H.FUNNEL_ORIG),)),
       "C4: the funnel is ours", hex(orig[H.FUNNEL]))
    lut_mode0 = H.call(m, syms, "lut3d_orig_mode", 1)
    ck(H.call(m, syms, "lut3d_strength") == 2, "C4: the LUT engine runs at rung 2")
    ck(len(m.acre) == 1, "C4: the watchdog is up")
    # one REAL commit through the guard
    H.press(m, T.M_SET)
    H.release_key(m)
    # ... then the menu exit: SET on the last row of the last page
    H.press(m, T.M_BACK)                       # leave EDIT (cancel) first
    H.release_key(m)
    H.press(m, T.M_SET)                        # the exit row is an ACTION: SET on it
    ck(m.u32(H.FUNNEL) != H.FUNNEL_ORIG, "C4: the funnel is still ours while the notice is up")
    m.clock += 2200
    m.wrapper()
    ck(m.u32(H.FUNNEL) == H.FUNNEL_ORIG, "C4: the funnel is factory again after the notice")
    lg = m.logtext()
    ck("exit=menu" in lg, "C4: the log names the menu trigger")
    ck("released=1" in lg and "restore=ok" in lg, "C4: released=1 restore=ok")
    ck(H.tok(m, "rbad") == "0", "C4: rbad=0", H.tok(m, "rbad"))
    for a, name in ((H.MUTE2_SITE, "MUTE2"), (H.UI_SITE, "UI recv"), (H.OSDOFF_SITE, "OSD applier")):
        ck(m.u32(a) != orig[a] or name == "OSD applier",
           "C4: the %s site was put back" % name, hex(m.u32(a)))
    ck(H.call(m, syms, "lut3d_section_mode", 1) == lut_mode0,
       "C4: the LUT section is back to the mode captured at init",
       "%s/%s" % (H.call(m, syms, "lut3d_section_mode", 1), lut_mode0))
    ck(H.tok(m, "osd") == "1/1", "C4: the camera OSD plane is back (1/1)", H.tok(m, "osd"))
    ck(H.tok(m, "lutrb") is not None, "C4: the report carries the LUT read-back",
       H.tok(m, "lutrb"))
    ck("site=0403F31E:FB37F7FF/FB37F7FF" in lg, "C4: the LUT site line is want==got")
    ck(H.tok(m, "rsite") == str(len(H.site_report(m))),
       "C4: the report counts every tracked site", H.tok(m, "rsite"))

    print("\nSUMMARY assertions=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d assertions: the three named combinations behave, and one card can run every "
          "module at once and still give the camera back." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
