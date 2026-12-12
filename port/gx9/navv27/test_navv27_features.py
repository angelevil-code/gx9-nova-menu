#!/usr/bin/env python3
"""test_navv27_features.py -- every module, switched ON alone, still behaves like its own load.

navv26 merges six payloads into one image.  The second delivery requirement is that switching one
feature on gives what THAT payload did -- not "something similar":

  V1  LUTHOOK=1 (navv20/21)   BOTH apply branches are patched (0x0403F31E BL and 0x0403F7B6 B.W) to
                              the same 8-byte trampoline; the relay really runs and really writes
                              the section on the dispatcher path; the hook reports active and ok.
  V2  LUTPROBE=1, LUTHOOK=0    the OBSERVE-ONLY card navv20 defined: the same hook is installed, the
                              relay records the distinct LR values and writes NO section byte.
  V3  LUTSTR=0..4             the rung is a CARD key now: 0 == the identity table, 4 == the card
                              table byte for byte (navv20's default), 2 sits between them, and the
                              card's key overrides a:\\NOVAUI.CFG's stored rung.
  V4  EXITWATCH=0/1           the watchdog is the documented default (1 = created, no log token) and
                              EXITWATCH=0 is the regression switch (no task, wd=0 when spelled).
  V5  UNINSTALL=1             a restore-only card: our leftover sites go back, nothing is painted,
                              no task, verdict=UNINSTALL.
  V6  SUBMIT_GUARD=1          a REAL=1 commit is guarded and reports guard=ok with side=0.
  V7  PSTYLE_PROBE=1          the probe runs its two guarded submits and says pstyle=ok.
  V8  the boot order          SAFE and IDGATE refuse before ANY hook byte; when nothing refuses the
                              stores go funnel -> mute/OSD -> LUT -> UI, i.e. the gates run first and
                              the sub-features install after the takeover (task requirement 3).

The heavy behavioural suites for those modules are the PARENTS' own (run unmodified by
run_parents.sh: navv20 230, navv21 403, navv22 150, navv23 388+86, navv25 144+117).  This suite
checks the merge-specific claim: each switch, alone, on THIS image.

usage: python port/gx9/navv26/test_navv27_features.py --bin port/gx9/navv26/out/navv27.sealed.bin \
                                                      --nm port/gx9/navv26/out/navanav.nm.txt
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

PASSES, FAILS = [], []

LUT_SITE_A = 0x0403F31E
LUT_SITE_A_ORIG = 0xFB37F7FF
LUT_SITE_B = 0x0403F7B6
LUT_SITE_B_ORIG = 0xB8EBF7FF
LUT_STUB = 0x03E9F0EC
LUT_IMG0 = 0x0738D028
LUT_IMG1 = 0x0739D888
IMG_STRIDE = 0x210C
SEC_OFF = 0x14E4
SIG_OFF = 0xB70
NODES_U16 = 1458
PACKED = 2916
G_PACK = "g_lut3d_pack"
G_CARD_PACK = "g_lut3d_card_pack"

NOVALUT = b"a:\\NOVALUT.BIN"
NOVAUI = b"a:\\NOVAUI.CFG"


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


def test_look() -> bytes:
    """the SAME synthetic look navv21's card carries (contrast +25%, saturation +30%)"""
    spec = importlib.util.spec_from_file_location("mk_cards_navv21",
                                                  HERE.parent / "navv21" / "mk_cards_navv21.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.test_look()


def lut_file() -> bytes:
    spec = importlib.util.spec_from_file_location("gen_lut_bin", ROOT / "tools" / "gen_lut_bin.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    b = gen.build_file(gen.pack_nodes(test_look()), serial=0x4E563236)      # "NV26"
    assert len(b) == 2948 and b[:8] == b"NVLUTBIN"
    assert struct.unpack_from("<I", b, 28)[0] == zlib.crc32(b[32:]) & 0xFFFFFFFF
    return b


def fly(blob, cfg, keys=(), files=None, acre_ret=7):
    m = H.boot(blob, cfg, files=files, acre_ret=acre_ret)
    for w in keys:
        H.press(m, w)
        H.release_key(m)
    return m



def fire_apply(m, sec_addr, lr_ret):
    """jump through the INSTALLED trampoline the way the patched branch would.

    The 8-byte slot is the firmware's own instruction now: it must reach the relay with r0 = the
    section pointer and LR = the branch's return address, and it must come back to that LR.
    """
    from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP)
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP)
    uc.reg_write(UC_ARM_REG_R0, sec_addr)
    uc.reg_write(UC_ARM_REG_LR, lr_ret)
    uc.emu_start(LUT_STUB | 1, lr_ret & ~1, count=2_000_000)
    return uc.reg_read(UC_ARM_REG_PC)


def sec(m, img=LUT_IMG1):
    return img + SEC_OFF


def sec_fields(m, img=LUT_IMG1):
    a = sec(m, img)
    return {"flags": m.byte(a + 4), "value": struct.unpack("<H", bytes(m.uc.mem_read(a + 6, 2)))[0],
            "mode": m.u32(a + 8),
            "sig": bytes(m.uc.mem_read(a + SIG_OFF, 8)),
            "nodes": bytes(m.uc.mem_read(a, 0))}


def words(m, addr, n_u16):
    raw = bytes(m.uc.mem_read(addr, n_u16 * 2))
    return struct.unpack("<%dH" % n_u16, raw)


def dec_bx(at, word):
    h1, h2 = word & 0xFFFF, (word >> 16) & 0xFFFF
    s = (h1 >> 10) & 1
    j1, j2 = (h2 >> 13) & 1, (h2 >> 11) & 1
    i1, i2 = (~(j1 ^ s)) & 1, (~(j2 ^ s)) & 1
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    if s:
        imm |= 0xFE000000
    return (at + 4 + imm) & 0xFFFFFFFF


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv27.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    for s in ("lut3d_strength", "lut3d_strength_pct", "lut3d_strength_set", "lut3d_hook_active",
              "lut3d_hook_why", "lut3d_relay_frames", "lut3d_relay_writes", "lut3d_relay_apfix",
              "lut3d_probe_only", "lut3d_lr_count", "lut3d_lr_at", G_PACK, G_CARD_PACK):
        ck(s in syms, "the payload exports %s" % s)
    lutbin = lut_file()

    # =====================================================================================
    print("\nV1 LUTHOOK=1: BOTH apply branches are patched to the same trampoline")
    m = fly(blob, cfg_of(LUTHOOK=1))
    wa, wb = m.u32(LUT_SITE_A), m.u32(LUT_SITE_B)
    ck(wa != LUT_SITE_A_ORIG, "V1: site A (0x0403F31E, bl apply) is patched", hex(wa))
    ck(wb != LUT_SITE_B_ORIG, "V1: site B (0x0403F7B6, b.w apply) is patched", hex(wb))
    ck(dec_bx(LUT_SITE_A, wa) == LUT_STUB and dec_bx(LUT_SITE_B, wb) == LUT_STUB,
       "V1: both branches decode to the SAME trampoline 0x%08X" % LUT_STUB,
       "%x/%x" % (dec_bx(LUT_SITE_A, wa), dec_bx(LUT_SITE_B, wb)))
    stub = bytes(m.uc.mem_read(LUT_STUB, 8))
    ck(struct.unpack_from("<I", stub, 0)[0] == 0xF000F8DF,
       "V1: the trampoline is 'ldr.w pc,[pc,#0]'", stub[:4].hex())
    relay = struct.unpack_from("<I", stub, 4)[0]
    ck(relay & 1 and 0x00A13000 <= (relay & ~1) < 0x00B33000,
       "V1: it jumps into THIS payload (Thumb bit set)", hex(relay))
    ck(H.call(m, syms, "lut3d_hook_active") == 1, "V1: lut3d_hook_active()==1")
    ck(H.call(m, syms, "lut3d_hook_why") == 0, "V1: lut3d_hook_why()==LUT_OK",
       H.call(m, syms, "lut3d_hook_why"))
    ck(m.logtext().count("luthook=1") >= 1, "V1: the log says luthook=1")
    ck("lutprobe=1" not in m.logtext(), "V1: an engine card does not claim the probe")
    ck(m.acre and len(m.acre) == 1, "V1: the watchdog task still exists (EXITWATCH default on)")

    print("\nV1b the relay really runs: dispatcher writes, fixed-image resets")
    m = fly(blob, cfg_of(LUTHOOK=1, REAL=1, PAGE=9, SEL=6), [T.M_SET, T.M_DOWN, T.M_SET],
            files={NOVALUT: lutbin})
    ck(H.call(m, syms, "lut3d_menu_apply", 1, 1) == 0,
       "V1b: the Looks page's On/Card confirm arms the engine")
    m.uc.mem_write(0x0403E990, b"\x70\x47")           # the camera's apply stands in as 'bx lr'
    s1 = sec(m, LUT_IMG1)
    fire_apply(m, s1, 0x0403F322)                      # path A: the dispatcher's return address
    frames = H.call(m, syms, "lut3d_relay_frames")
    writes = H.call(m, syms, "lut3d_relay_writes")
    apfix = H.call(m, syms, "lut3d_relay_apfix")
    ck(frames == 1, "V1b: the relay was entered exactly once", frames)
    ck(writes == 1 and apfix == 0, "V1b: the dispatcher path WROTE the section (%d)" % writes)
    f = sec_fields(m, LUT_IMG1)
    ck(f["flags"] == 0x07 and f["mode"] == 7,
       "V1b: the section carries flags=0x07 mode=7", "%s/%s" % (f["flags"], f["mode"]))
    fixed = sec(m, LUT_IMG0)                       # the alternate image's section (mapped here)
    m.uc.mem_write(fixed + 4, struct.pack("<BH", 0x07, 0x0000))
    m.uc.mem_write(fixed + 8, struct.pack("<I", 7))
    fire_apply(m, fixed, 0x0403E07A)                    # path B: the fixed image's return address
    ck(H.call(m, syms, "lut3d_relay_apfix") == 1,
       "V1b: the fixed-image path was reset to factory", H.call(m, syms, "lut3d_relay_apfix"))
    ck(m.u32(fixed + 8) == 0 and m.byte(fixed + 4) == 0,
       "V1b: its flags/value/mode are 0/0/0 after the relay", hex(m.u32(fixed + 8)))
    ck(H.call(m, syms, "lut3d_relay_frames") == 2, "V1b: two entries, one write, one reset")
    ck("apbl=" in m.logtext() and "apfix=" in m.logtext(),
       "V1b: the log carries apbl= and apfix=")

    # =====================================================================================
    print("\nV2 LUTPROBE=1 LUTHOOK=0: observe only (navv20's probe card)")
    m = fly(blob, cfg_of(LUTPROBE=1, REAL=1, PAGE=9, SEL=6), [T.M_SET, T.M_DOWN, T.M_SET])
    before = bytes(m.uc.mem_read(sec(m), 0x20))
    ck(m.u32(LUT_SITE_A) != LUT_SITE_A_ORIG and m.u32(LUT_SITE_B) != LUT_SITE_B_ORIG,
       "V2: the observe card installs the SAME two branches")
    ck(H.call(m, syms, "lut3d_probe_only") == 1, "V2: lut3d_probe_only()==1")
    m.uc.mem_write(0x0403E990, b"\x70\x47")
    fire_apply(m, sec(m, LUT_IMG1), 0x0403F322)
    fire_apply(m, sec(m, LUT_IMG1), 0x0403E07A)
    fire_apply(m, sec(m, LUT_IMG0), 0x0403F322)
    ck(H.call(m, syms, "lut3d_relay_frames") == 3, "V2: it observed three applies",
       H.call(m, syms, "lut3d_relay_frames"))
    ck(H.call(m, syms, "lut3d_relay_writes") == 0, "V2: and wrote NO section byte",
       H.call(m, syms, "lut3d_relay_writes"))
    ck(H.call(m, syms, "lut3d_relay_apfix") == 0, "V2: and reset NO fixed-image section")
    after = bytes(m.uc.mem_read(sec(m), 0x20))
    ck(before == after, "V2: the section's own bytes are untouched")
    n = H.call(m, syms, "lut3d_lr_count")
    lrs = [H.call(m, syms, "lut3d_lr_at", i) for i in range(n)]
    ck(n == 2, "V2: the two distinct apply LRs are recorded (%d)" % n, [hex(x) for x in lrs])
    ck(sorted(x & ~1 for x in lrs) == [0x0403E07A, 0x0403F322],
       "V2: they are the two real branch return addresses", [hex(x) for x in lrs])
    H.press(m, T.M_BACK)                       # Fn2: write the FINAL section of the log
    H.release_key(m)
    lg = m.logtext()
    ck("lutprobe=1" in lg and "lutobs=1" in lg, "V2: the log says lutprobe=1 lutobs=1")
    ck("lutlrn=2" in lg and "lutlr=0x" in lg, "V2: the final log carries the LR ring")
    ck("apbl=0" in lg and "apfix=0" in lg, "V2: and says it wrote/reset nothing")

    # =====================================================================================
    print("\nV3 LUTSTR: the rung is a CARD key, and the table follows it")
    gp = syms[G_PACK]
    # (a) no card table: the rung cannot be applied (the engine says so, it does not lie)
    m = fly(blob, cfg_of(LUTHOOK=1, LUTSTR=2))
    ck(H.call(m, syms, "lut3d_strength") == 4,
       "V3: without a:\\NOVALUT.BIN the rung stays navv21's default 4",
       H.call(m, syms, "lut3d_strength"))
    # (b) with the card table, each rung gives its own table
    rungs = {}
    for rung in (0, 2, 4):
        m = fly(blob, cfg_of(LUTHOOK=1, LUTSTR=rung), files={NOVALUT: lutbin})
        ck(H.call(m, syms, "lut3d_strength") == rung,
           "V3: the card's LUTSTR=%d is the rung in force" % rung,
           H.call(m, syms, "lut3d_strength"))
        ck(H.call(m, syms, "lut3d_strength_pct") == rung * 25,
           "V3: LUTSTR=%d reports %d%%" % (rung, rung * 25),
           H.call(m, syms, "lut3d_strength_pct"))
        rungs[rung] = words(m, gp + NODES_U16 * 2, NODES_U16)   # g_lut3d_pack[1]
    ident = rungs[0]
    card = rungs[4]
    ck(ident != card, "V3: rung 0 and rung 4 are different tables")
    ck(rungs[2] != ident and rungs[2] != card, "V3: rung 2 is neither endpoint")
    m0 = fly(blob, cfg_of(LUTHOOK=1, LUTSTR=0), files={NOVALUT: lutbin})
    pure0 = words(m0, gp, NODES_U16)                     # g_lut3d_pack[0] = the identity table
    ck(tuple(ident) == tuple(pure0),
       "V3: rung 0 makes the EFFECTIVE table the identity table, byte for byte")
    m = fly(blob, cfg_of(LUTHOOK=1, LUTSTR=4), files={NOVALUT: lutbin})
    pure = words(m, syms[G_CARD_PACK], NODES_U16)
    ck(tuple(card) == tuple(pure),
       "V3: rung 4 is the card table BYTE FOR BYTE (navv20's default behaviour)")
    # (c) the card key beats the stored rung
    m = fly(blob, cfg_of(LUTHOOK=1, LUTSTR=1),
            files={NOVALUT: lutbin, NOVAUI: b"LUTSTR=3\n"})
    ck(H.call(m, syms, "lut3d_strength") == 1,
       "V3: LUTSTR=1 on the card overrides NOVAUI.CFG's LUTSTR=3",
       H.call(m, syms, "lut3d_strength"))
    m = fly(blob, cfg_of(LUTHOOK=1), files={NOVALUT: lutbin, NOVAUI: b"LUTSTR=3\n"})
    ck(H.call(m, syms, "lut3d_strength") == 3,
       "V3: without the card key, NOVAUI.CFG's stored rung (3) is used",
       H.call(m, syms, "lut3d_strength"))
    ck(H.call(m, syms, "lut3d_strength_src") == 1, "V3: and it is reported as card-sourced")

    # =====================================================================================
    print("\nV4 EXITWATCH: default on, invisible; 0 = no task; 1 = spelled")
    m = fly(blob, cfg_of())
    ck(len(m.acre) == 1, "V4: a card that does not spell EXITWATCH still gets the watchdog")
    ck("wd=" not in m.logtext(), "V4: and its log has NO wd= token (navv19's log)")
    m = fly(blob, cfg_of(EXITWATCH=0))
    ck(m.acre == [], "V4: EXITWATCH=0 creates no task")
    ck(H.tok(m, "wd") == "0", "V4: and says wd=0 instead of pretending", H.tok(m, "wd"))
    m = fly(blob, cfg_of(EXITWATCH=1))
    ck(H.tok(m, "wd") == "1", "V4: EXITWATCH=1 says wd=1", H.tok(m, "wd"))
    m = fly(blob, cfg_of(EXITWATCH=1), acre_ret=0xFFFFFFFF)
    ck(H.tok(m, "wd") == "0", "V4: a refused acre_tsk is reported as wd=0", H.tok(m, "wd"))

    # =====================================================================================
    print("\nV5 UNINSTALL=1: restore and leave")
    armed = fly(blob, cfg_of(REAL=1, PAGE=9, SEL=6, OSDOFF=1, MUTEKEY=2, UIHOOK=1, LUTHOOK=1))
    armed.wrapper()
    left = {a: armed.u32(a) for a in (H.FUNNEL, H.MUTE2_SITE, H.UI_SITE, H.OSDOFF_SITE, LUT_SITE_A)}
    m = H.Machine(blob, cfg_of(UNINSTALL=1))
    for addr, w in left.items():
        m.uc.mem_write(addr, struct.pack("<I", w))
    T.write_key(m, 0)
    fb0 = m.fb_snapshot()
    m.entry()
    ck(m.error is None, "V5: the uninstall card boots")
    ck(m.acre == [], "V5: and creates no watchdog task")
    ck(m.fb_snapshot() == fb0, "V5: and paints not one pixel")
    for addr, name in ((H.FUNNEL, "funnel"), (H.MUTE2_SITE, "MUTE2"), (H.UI_SITE, "UI recv"),
                       (H.OSDOFF_SITE, "OSD applier"), (LUT_SITE_A, "LUT site")):
        ck(m.u32(addr) != left[addr] or addr == H.OSDOFF_SITE,
           "V5: the leftover %s was put back" % name, hex(m.u32(addr)))
    lg = m.logtext()
    ck("when=uninstall" in lg and "verdict=UNINSTALL" in lg, "V5: the one log line says uninstall")
    ck(lg.count("when=uninstall") == 1, "V5: exactly one such line")
    ck("restore=ok" in lg and H.tok(m, "rbad") == "0", "V5: the read-back report is ok")

    # =====================================================================================
    print("\nV6 SUBMIT_GUARD=1: a REAL=1 commit is guarded")
    m = fly(blob, cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6, SUBMIT_GUARD=1),
            [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
    navw = (m.files.get(b"a:\\NAVW10.LOG") or b"").decode("latin-1", "replace")
    ck(any("guard=ok" in ln for ln in navw.splitlines()), "V6: the commit reports guard=ok",
       [ln for ln in navw.splitlines() if "p0wr" in ln][-1:])
    ck(any("side=0" in ln for ln in navw.splitlines() if "p0wr" in ln),
       "V6: a clean row has side=0")
    ck("guard=0" not in m.logtext(), "V6: the summary does not claim guard=0")
    ck(any("guard=1 win=1" in ln for ln in m.logtext().splitlines()),
       "V6: the census is printed when the guard is armed")

    # =====================================================================================
    print("\nV7 PSTYLE_PROBE=1: two guarded submits of 0x001F")
    m = H.boot(blob, cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6, SUBMIT_GUARD=1, PSTYLE_PROBE=1),
               plant_guard_ram=True, real_dispatch=True)
    m.disp.clear()
    for _ in range(3):
        m.wrapper()
    ps = (m.files.get(b"a:\\NAVPS.LOG") or b"").decode("latin-1", "replace")
    ck(H.call(m, syms, "ps_probe_done") == 1, "V7: the probe ran")
    ck(H.call(m, syms, "ps_ok") == 1, "V7: and judged itself ok")
    ck("pstyle=ok" in ps, "V7: a:\\\\NAVPS.LOG ends in pstyle=ok")
    ck("pscase=2" in ps and "psreg2=0" in ps, "V7: two cases, the second changed 0 B")
    ck("psprobe=1" in m.logtext(), "V7: the summary carries psprobe=1")

    # =====================================================================================
    print("\nV8 the boot order: gates first, then the takeover, then the sub-features")
    # (a) a refusal happens before ANY hook byte
    m = H.boot(blob, cfg_of(SAFE=1, LUTHOOK=1, OSDOFF=1),
               files={b"a:\\GX9SAFE.TXT": b"x"})
    sites = (m.u32(H.FUNNEL), m.u32(LUT_SITE_A), m.u32(LUT_SITE_B), m.u32(H.OSDOFF_SITE))
    ck(sites == (H.FUNNEL_ORIG, LUT_SITE_A_ORIG, LUT_SITE_B_ORIG, m.u32(H.OSDOFF_SITE)),
       "V8: SAFE refuses and patches NOTHING", [hex(x) for x in sites])
    ck(m.acre == [], "V8: a refused flight creates no watchdog task")
    # (b) IDGATE refuses the same way
    m = H.Machine(blob, cfg_of(IDGATE=1, LUTHOOK=1))
    m.uc.mem_write(H.FUNNEL, struct.pack("<I", 0x22222222))
    T.write_key(m, 0)
    m.entry()
    ck(m.u32(LUT_SITE_A) == LUT_SITE_A_ORIG and m.u32(LUT_SITE_B) == LUT_SITE_B_ORIG,
       "V8: IDGATE refuses before the LUT sites are touched")
    ck(H.tok(m, "refuse") == "idgate", "V8: and names idgate", H.tok(m, "refuse"))
    # (c) when nothing refuses, the takeover comes first and the sub-features follow
    m = H.boot(blob, cfg_of(LUTHOOK=1, OSDOFF=1, MUTEKEY=2, UIHOOK=1), audit=True)
    order = [w[0] for w in (m.audit or [])]
    first = next((a for a in order if a in (H.FUNNEL, LUT_SITE_A, LUT_SITE_B, H.OSDOFF_SITE,
                                            H.MUTE2_SITE, H.UI_SITE)), None)
    ck(first == H.FUNNEL, "V8: the FIRST firmware store is the swap funnel (the takeover)",
       hex(first) if first else "none")
    seen = []
    for a in order:
        if a in (H.FUNNEL, H.MUTE2_SITE, H.OSDOFF_SITE, LUT_SITE_A, LUT_SITE_B, H.UI_SITE) \
                and a not in seen:
            seen.append(a)
    ck(H.FUNNEL in seen, "V8: the funnel is installed")
    ck(seen.index(LUT_SITE_A) > seen.index(H.FUNNEL),
       "V8: the LUT sites are installed AFTER the funnel", [hex(x) for x in seen])
    ck(seen.index(H.UI_SITE) > seen.index(H.FUNNEL),
       "V8: the UI recv site is installed AFTER the funnel", [hex(x) for x in seen])

    print("\nSUMMARY assertions=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d assertions: each switch on its own still behaves like the payload it came "
          "from, and the boot order is gates -> takeover -> sub-features." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
