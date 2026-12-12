#!/usr/bin/env python3
"""test_navv37_lutboot.py -- the three LUT-boot fixes, measured on the real image.

reports/lut-boot-timing-2026-12-12.md 5 gives three repairs, and this suite is their evidence:

  F1  per-boot nonce signature (the root fix).  The firmware gate 0x0403E87E uploads an already
      written section ONLY when the mode table 0x05ECE76C[unit] differs (forced, once) or when the
      section's signature differs (bytes 0..2 + u16@4 + u16@6; 0x0423C628) from the per-unit shadow
      0x06359738[unit*8].  navv31 always wrote the card file's fixed serial -> once the camera
      believed "this table is already loaded", every one of the 450 writes was dropped.  navv37
      reads the shadow at lut3d_init(), mixes a per-flight nonce (p_ticks) into the card serial's
      low 24 bits, and nudges it (+1) until it differs from BOTH shadows.
      Proven here with the REAL firmware gate instruction stream (same method as
      out/lut-boot-timing/gate_sim.py):
        L1  navv31's section signature vs its own shadow, table=7  -> NO upload  (the bug)
        L2  navv37's section signature vs the SAME shadow, table=7 -> UPLOAD     (the fix)
        L3  the equality branch: shadow == the signature navv37 would compute -> it nudges to a
            different one (lutnstep=1) and the gate uploads
        L4  consecutive boots (same p_ticks! only the shadow differs) produce different signatures
        L5  the comparator's rule is intact: byte 3 is ignored; bytes 0..2, u16@4 and u16@6 each
            force an upload when they differ

  F3  truth logging + boot beacon.
        L6  navv31 prints lutflags=0x07 lutmode=7 from compile-time constants even when the section
            holds flags=0x05 mode=3; navv37 prints the section's truth (0x05 / 3)
        L7  the new fields: lutunit=, lutsig= (== the bytes the relay writes), lutshadow= (== the
            planted per-unit shadow), lutshadowok=1, lutnonce= (the exact mix of p_ticks), lutnstep=
        L8  t_install_ms= is p_ticks() at install (card SETTLE + boot clock), and 0 on a refusal
        L9  lutlr0= is the LR of the FIRST apply (0x0403F322 dispatcher, 0x0403E07A fixed image)
        L10 the boot beacon: written after cfg_load for an AWAY card -- a flight refused at the gate
            leaves exactly the when=boot line, and a flight that reaches install has TWO log writes
            (beacon, then the install line that truncates it).  An AWAY=0 card writes no beacon.
  F4  the AWAYDOT discriminator.
        L11 AWAYDOT=1 paints the 2x2 magenta marker at the back buffer's top-right corner; =0
            paints nothing; in both cases suppressed=0 and the exchanges really happen.
  L12 the release path is still one function: two consecutive lut3d_hook_release() calls restore
      the sites once and then report LUT_REL_NONE without touching anything.

usage: python port/gx9/navv37/test_navv37_lutboot.py --bin out/navv37.sealed.bin \\
           --nm out/navanav.nm.txt --parent out/GX9LDR_NAVV34.BIN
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
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv37_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
from unicorn import (Uc, UcError, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE,  # noqa: E402
                     UC_PROT_ALL)
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,  # noqa: E402
                               UC_ARM_REG_SP)

PASSES, FAILS = [], []
LUT_PATH = b"a:\\NOVALUT.BIN"
SAFE_PATH = b"a:\\GX9SAFE.TXT"
LOG_PATH = b"a:\\NOVAHOLD.LOG"
LUT_SITE_A = 0x0403F31E
LUT_SITE_A_ORIG = 0xFB37F7FF
LUT_SITE_B = 0x0403F7B6
LUT_SITE_B_ORIG = 0xB8EBF7FF
LUT_APPLY = 0x0403E990
LUT_IMG0 = 0x0738D028
LUT_IMG1 = 0x0739D888
SEC_OFF = 0x14E4
SIG_OFF = 0xB70
FW_IMAGE = ROOT / "out" / "gx9_dec" / "03_program.bin"
FW_BASE = 0x03E80000
GATE = 0x0403E87E
UPLOAD_DESC = 0x0403E828
GATE_RET = 0x0403E99A
MODE_TABLE = 0x05ECE76C
SIG_SHADOW = 0x06359738
GATE_SEC = 0x0738E50C            # unit-0 section the gate simulation feeds
GATE_SEC1 = 0x0739ED6C           # unit-1 section
AWAY_DOT_WORD = 0xFF00FFFF
FB_WIN = (0x09A00000, 0x0A200000)
SCR_W = 720
BUS_BIT = 0x10000000
CARD_SERIAL = 0x5449564E         # out/lut-jpeg-test/NOVALUT.BIN (the inverted table)
LEGACY_SIG = bytes.fromhex("4e56494c5458334c")   # "NVILTX3L" -- what navv31 always writes


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def away_cfg(**kw):
    base = dict(AWAY=1, LUTHOOK=1, LUTSTR=4, REAL=0, P9REAL=0, P23L1=1, P0L1=1, FRAMES=6000,
                HOLD=0, PROBE=0, DRAW=1, FUSE=0, SAFE=0, IDGATE=0, PAGE=9, SEL=0, EXITWATCH=0,
                OSDOFF=1, SETTLE=3000)
    base.update(kw)
    return T.keyed_cfg(**base)


def boot(blob, cfg, lutbin=None, shadows=(None, None), clock=0, files=None, plant_sec=None):
    m = H.Machine(blob, cfg)
    m.clock = clock
    if lutbin is not None:
        m.files[LUT_PATH] = bytearray(lutbin)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    for u, s in enumerate(shadows):
        if s is not None:
            H.plant_shadow(m, u, s)
    if plant_sec is not None:
        img, raw = plant_sec
        m.uc.mem_write(img + SEC_OFF, raw)
    T.write_key(m, 0)
    m.start_audit()
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def sec(m, img=LUT_IMG1):
    return H.read_section(m, img)


def sig_of(m):
    return sec(m)[SIG_OFF:SIG_OFF + 8]


def nonce_of(t):
    """navv37 lut_hook.c nonce_seed(), re-derived here (32-bit, no division)."""
    t &= 0xFFFFFFFF
    t ^= t >> 16
    t = (t * 0x7FEB352D) & 0xFFFFFFFF
    t ^= t >> 15
    t = (t * 0x846CA68B) & 0xFFFFFFFF
    t ^= t >> 16
    return t if t else 0x9E3779B9


def mix_low(serial, nonce):
    return (serial & 0x00FFFFFF) ^ (nonce & 0x00FFFFFF)


def nudge(low, shadows):
    """the +1 loop of lut3d_nonce_apply(), re-derived: a signature collides when bytes 0..2,
    u16@4 and u16@6 all match."""
    hi = CARD_SERIAL & 0xFF000000
    for step in range(8):
        sig = sig_for(hi | low)
        if not any(sig_cmp(sig, s) for s in shadows if s is not None):
            return low, step
        low = (low + 1) & 0x00FFFFFF
    return low, 99


def sig_for(serial):
    return bytes([serial & 0xFF, (serial >> 8) & 0xFF, (serial >> 16) & 0xFF, 0x4C,
                  (0x5800 | (serial >> 24)) & 0xFF, (0x5800 | (serial >> 24)) >> 8, 0x33, 0x4C])


def sig_cmp(a, b):
    return a[0] == b[0] and a[1] == b[1] and a[2] == b[2] and a[4] == b[4] and a[5] == b[5] \
        and a[6] == b[6] and a[7] == b[7]


def gate(mode, sig, shadow, table_unit=7, unit=0, sec_addr=GATE_SEC):
    """execute the REAL firmware gate 0x0403E87E and report whether it reached the upload."""
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(FW_BASE, 0x00980000 + 0x1000, UC_PROT_ALL)
    uc.mem_write(FW_BASE, FW_IMAGE.read_bytes())
    uc.mem_map(0x05E00000, 0x00200000, UC_PROT_ALL)
    uc.mem_map(0x06000000, 0x00400000, UC_PROT_ALL)
    uc.mem_map(0x07380000, 0x00040000, UC_PROT_ALL)
    uc.mem_map(0x07000000, 0x00010000, UC_PROT_ALL)
    s = bytearray(0xB78)
    struct.pack_into("<I", s, 0, unit)
    s[4] = 7
    struct.pack_into("<I", s, 8, mode)
    for i in range(729):
        struct.pack_into("<HH", s, 0xC + 4 * i, i & 63, ((i * 7) & 63) | (((i * 3) & 63) << 6))
    s[SIG_OFF:SIG_OFF + 8] = sig
    uc.mem_write(sec_addr, bytes(s))
    uc.mem_write(SIG_SHADOW + unit * 8, shadow)
    tab = bytearray(32)
    struct.pack_into("<I", tab, unit * 4, table_unit)
    uc.mem_write(MODE_TABLE, bytes(tab))
    st = {"upload": 0, "ret": 0}

    def on_code(uc_, address, size, user):
        if address == UPLOAD_DESC:
            st["upload"] = 1
            uc_.emu_stop()
        elif address == GATE_RET:
            st["ret"] = 1
            uc_.emu_stop()

    uc.hook_add(UC_HOOK_CODE, on_code)
    uc.reg_write(UC_ARM_REG_SP, 0x07008000)
    uc.reg_write(UC_ARM_REG_R0, sec_addr)
    uc.reg_write(UC_ARM_REG_LR, GATE_RET)
    fault = None
    try:
        uc.emu_start(GATE | 1, GATE_RET, count=200000)
    except UcError as exc:                                     # noqa: BLE001
        fault = str(exc)
    return {"upload": st["upload"], "ret": st["ret"], "fault": fault,
            "shadow": bytes(uc.mem_read(SIG_SHADOW + unit * 8, 8)),
            "table": struct.unpack("<I", bytes(uc.mem_read(MODE_TABLE + unit * 4, 4)))[0]}


def fire(m, site, sec_addr, lr_ret):
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP)
    uc.reg_write(UC_ARM_REG_R0, sec_addr)
    uc.reg_write(UC_ARM_REG_LR, lr_ret)
    uc.emu_start(site | 1, lr_ret & ~1, count=2_000_000)
    return uc.reg_read(UC_ARM_REG_PC)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv37.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV34.BIN"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    parent = Path(a.parent).read_bytes()
    syms = H.load_syms(a.nm)
    lutbin = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()
    ck(FW_IMAGE.exists(), "the firmware program segment used by the gate simulation exists",
       str(FW_IMAGE))
    ck(len(lutbin) == 2948, "the inverted NOVALUT.BIN is the 2948 B test table", len(lutbin))

    # =====================================================================================
    print("\nL0 the control: navv31's signature on the inverted card")
    m31 = boot(parent, away_cfg(), lutbin, clock=2500)
    s31 = sig_of(m31)
    ck(s31 == LEGACY_SIG, "L0: navv31 writes its fixed card signature NVILTX3L", s31.hex())
    ck(H.tok(m31, "lutflags") == "0x07" and H.tok(m31, "lutmode") == "7",
       "L0: navv31's log prints the compile-time constants (the known false value)",
       "%s/%s" % (H.tok(m31, "lutflags"), H.tok(m31, "lutmode")))

    # =====================================================================================
    print("\nL1 the bug: table=7 and the shadow already holds OUR signature -> NO upload")
    r = gate(7, s31, s31, table_unit=7)
    ck(r["upload"] == 0 and r["fault"] is None,
       "L1: navv31's state (mode table 7, shadow == its signature) is dropped by the gate",
       "upload=%d fault=%s" % (r["upload"], r["fault"]))
    r2 = gate(7, s31, s31, table_unit=7, unit=1, sec_addr=GATE_SEC1)
    ck(r2["upload"] == 0 and r2["fault"] is None, "L1: the same on unit 1",
       "upload=%d fault=%s" % (r2["upload"], r2["fault"]))

    # =====================================================================================
    print("\nL2 the fix: navv37 reads the shadow and writes a DIFFERENT signature -> UPLOAD")
    # the previous flight was navv31: both units' shadows hold NVILTX3L
    m35 = boot(blob, away_cfg(), lutbin, shadows=(s31, s31), clock=2500)
    s35 = sig_of(m35)
    ck(s35 != s31, "L2: navv37's signature differs from the shadow it read",
       "%s vs %s" % (s35.hex(), s31.hex()))
    ck(s35[3:8] == LEGACY_SIG[3:8], "L2: the preserved conventions are untouched (byte3='L', "
       "u16@4=0x54/0x58, u16@6='3L')", s35.hex())
    ck(s35[0:3] != LEGACY_SIG[0:3], "L2: only the low 24 bits (bytes 0..2) moved", s35[0:3].hex())
    r = gate(7, s35, s31, table_unit=7)
    ck(r["upload"] == 1, "L2: THE FIX -- the same mode-table=7 gate now UPLOADS",
       "upload=%d fault=%s" % (r["upload"], r["fault"]))
    r = gate(7, s35, s31, table_unit=7, unit=1, sec_addr=GATE_SEC1)
    ck(r["upload"] == 1, "L2: and on unit 1", "upload=%d" % r["upload"])
    ck(H.tok(m35, "lutshadow") == "0x" + s31.hex().upper(),
       "L2: the log's lutshadow= is the planted shadow",
       H.tok(m35, "lutshadow"))
    ck(H.tok(m35, "lutshadowok") == "1", "L2: both units were read (lutshadowok=1)",
       H.tok(m35, "lutshadowok"))
    ck(H.tok(m35, "lutnstep") == "0", "L2: no nudge was needed (the nonce already differs)",
       H.tok(m35, "lutnstep"))

    # =====================================================================================
    print("\nL3 the equality branch: the shadow EQUALS the signature navv37 would compute")
    # same p_ticks (same clock) and the shadow set to L2's signature: the nonce candidate IS s35,
    # so only the +1 nudge can save the upload.
    m35b = boot(blob, away_cfg(), lutbin, shadows=(s35, s35), clock=2500)
    s35b = sig_of(m35b)
    ck(s35b != s35, "L3: the signature moved away from a shadow that equals the candidate",
       "%s -> %s" % (s35.hex(), s35b.hex()))
    ck(H.tok(m35b, "lutnstep") == "1", "L3: exactly one +1 iteration (lutnstep=1)",
       H.tok(m35b, "lutnstep"))
    ck(s35b[3:8] == LEGACY_SIG[3:8], "L3: conventions preserved after the nudge", s35b.hex())
    r = gate(7, s35b, s35, table_unit=7)
    ck(r["upload"] == 1, "L3: the gate uploads because the nudged signature differs",
       "upload=%d" % r["upload"])
    r = gate(7, s35, s35, table_unit=7)
    ck(r["upload"] == 0 and r["fault"] is None,
       "L3: (control) the un-nudged signature in that state would have been dropped",
       "upload=%d fault=%s" % (r["upload"], r["fault"]))

    # =====================================================================================
    print("\nL4 consecutive boots: same p_ticks, only the shadow differs -> different signatures")
    m35c = boot(blob, away_cfg(), lutbin, shadows=(s35b, s35b), clock=2500)
    s35c = sig_of(m35c)
    ck(s35c != s35b, "L4: boot 2 -> boot 3 also changes the signature", "%s -> %s"
       % (s35b.hex(), s35c.hex()))
    r = gate(7, s35c, s35b, table_unit=7)
    ck(r["upload"] == 1, "L4: boot 3's first apply is uploaded too", "upload=%d" % r["upload"])
    # per-boot NONCE variation (the seed): a different boot clock moves the candidate itself
    m35d = boot(blob, away_cfg(), lutbin, clock=2510)
    s35d = sig_of(m35d)
    ck(H.tok(m35d, "lutnonce") == "0x%08X" % nonce_of(2510),
       "L4: lutnonce= is exactly the mixed p_ticks (A-level, formula re-derived)",
       "%s vs %08X" % (H.tok(m35d, "lutnonce"), nonce_of(2510)))
    lo, steps = nudge(mix_low(CARD_SERIAL, nonce_of(2500)), (None, None))
    ck(s35[0:3] == bytes([lo & 0xFF, (lo >> 8) & 0xFF, (lo >> 16) & 0xFF]),
       "L4: the signature's low 24 bits are card_low24 ^ nonce (re-derived)", s35[0:3].hex())
    ck(s35d != s35, "L4: a different boot tick yields a different signature (per-boot nonce)",
       "%s vs %s" % (s35d.hex(), s35.hex()))

    # =====================================================================================
    print("\nL5 the comparator's rule is intact (the gate re-derived from real firmware bytes)")
    r = gate(7, bytes([s35[0], s35[1], s35[2], 0x00, *s35[4:]]), s35, table_unit=7)
    ck(r["upload"] == 0 and r["fault"] is None, "L5: byte 3 is IGNORED -- no upload", str(r))
    r = gate(7, bytes([s35[0] ^ 1, *s35[1:]]), s35, table_unit=7)
    ck(r["upload"] == 1, "L5: byte 0 differs -> upload", str(r))
    r = gate(7, bytes([*s35[0:4], s35[4] ^ 1, *s35[5:]]), s35, table_unit=7)
    ck(r["upload"] == 1, "L5: u16@4 differs -> upload", str(r))
    r = gate(7, bytes([*s35[0:6], s35[6] ^ 1, s35[7]]), s35, table_unit=7)
    ck(r["upload"] == 1, "L5: u16@6 differs -> upload", str(r))
    r = gate(7, s35, s35, table_unit=0)
    ck(r["upload"] == 1 and r["table"] == 7,
       "L5: a mode-table change still forces exactly one upload (navv31 behaviour preserved)",
       "upload=%d table=%d" % (r["upload"], r["table"]))
    r = gate(0, s35, s35, table_unit=7)
    ck(r["upload"] == 0 and r["fault"] is None, "L5: mode 0 still means 'no upload'", str(r))

    # =====================================================================================
    print("\nL6 the log is the SECTION's truth now, not a compile-time constant")
    planted = bytearray(0xB78)
    struct.pack_into("<I", planted, 0, 0)
    planted[4] = 0x05                       # the camera's own state: chroma-only, mode 3
    struct.pack_into("<I", planted, 8, 3)
    for i in range(729):
        struct.pack_into("<HH", planted, 0xC + 4 * i, i & 63, (i & 63))
    b31 = boot(parent, away_cfg(AWAY=0), lutbin, clock=2500,
               plant_sec=(LUT_IMG1, bytes(planted)))
    b36 = boot(blob, away_cfg(AWAY=0), lutbin, clock=2500,
               plant_sec=(LUT_IMG1, bytes(planted)))
    # an OBSERVE-ONLY flight (LUTPROBE=1 LUTHOOK=0): it reads the section but never writes it, so
    # the planted 0x05 / 3 survives to the log -- that is what makes this a READ and not a constant
    a36 = boot(blob, away_cfg(AWAY=1, LUTPROBE=1, LUTHOOK=0), lutbin, clock=2500,
               plant_sec=(LUT_IMG1, bytes(planted)))
    ck(H.tok(b31, "lutflags") == "0x07" and H.tok(b31, "lutmode") == "7",
       "L6: navv31 still prints 0x07 / 7 for a section holding 0x05 / 3",
       "%s/%s" % (H.tok(b31, "lutflags"), H.tok(b31, "lutmode")))
    # navv37 GATES the truth fields on AWAY: an AWAY=0 flight must stay byte-identical to navv34
    # (requirement 1 of this delivery), and navv34 printed the compile-time constants there.
    ck(H.tok(b36, "lutflags") == "0x07" and H.tok(b36, "lutmode") == "7",
       "L6: an AWAY=0 navv37 flight prints navv34's constants (byte-equivalence requirement)",
       "%s/%s" % (H.tok(b36, "lutflags"), H.tok(b36, "lutmode")))
    ck(H.tok(a36, "lutflags") == "0x05" and H.tok(a36, "lutmode") == "3",
       "L6: an AWAY=1 flight prints the section's real flags 0x05 and mode 3",
       "%s/%s" % (H.tok(a36, "lutflags"), H.tok(a36, "lutmode")))
    ck(sig_of(b36) == bytes(8) and sec(b36)[4] == 0x05,
       "L6: with AWAY=0 nothing wrote the section (the engine arms only on demand)",
       sig_of(b36).hex())
    ck(H.tok(b36, "lutnonce") is None and H.tok(b36, "lutshadowok") is None,
       "L6: an AWAY=0 flight prints no nonce/shadow field at all (nothing to explain, nothing read)")
    ck(H.tok(a36, "lutnonceon") == "1", "L6: an AWAY=1 flight reports the nonce armed (lutnonceon=1)",
       H.tok(a36, "lutnonceon"))
    ck(H.tok(a36, "lutshadowok") == "1",
       "L6: and it DID read both shadow units (lutshadowok=1)", H.tok(a36, "lutshadowok"))

    # =====================================================================================
    print("\nL7 the F3 evidence fields on a delivered-style AWAY flight")
    ck(H.tok(m35, "lutunit") == "0", "L7: lutunit= is the section's unit word",
       H.tok(m35, "lutunit"))
    ck(H.tok(m35, "lutsig") == "0x" + s35.hex().upper(),
       "L7: lutsig= equals the bytes the relay wrote", H.tok(m35, "lutsig"))
    ck(H.tok(m35, "lutshadow") != H.tok(m35, "lutsig"),
       "L7: lutsig= and lutshadow= differ (the whole point of F1)",
       "%s vs %s" % (H.tok(m35, "lutsig"), H.tok(m35, "lutshadow")))
    ck(H.tok(m35, "lutflags") == "0x07" and H.tok(m35, "lutmode") == "7",
       "L7: the AWAY auto-arm really wrote flags 0x07 / mode 7 (truth, not constants)",
       "%s/%s" % (H.tok(m35, "lutflags"), H.tok(m35, "lutmode")))
    # a unit-1 section picks shadow[1]
    unit1 = bytearray(planted)
    struct.pack_into("<I", unit1, 0, 1)
    m_u1 = boot(blob, away_cfg(), lutbin, shadows=(b"\x11" * 8, s35), clock=2500,
                plant_sec=(LUT_IMG1, bytes(unit1)))
    ck(H.tok(m_u1, "lutunit") == "1", "L7: a unit-1 section logs lutunit=1", H.tok(m_u1, "lutunit"))
    ck(H.tok(m_u1, "lutshadow") == "0x" + s35.hex().upper(),
       "L7: and lutshadow= is unit 1's copy (per-unit indexing)",
       H.tok(m_u1, "lutshadow"))

    # =====================================================================================
    print("\nL8 t_install_ms=")
    ck(H.tok(m35, "t_install_ms") == str(2500 + 3000),
       "L8: p_ticks() when install() started == boot clock + SETTLE(3000)",
       H.tok(m35, "t_install_ms"))
    m0 = boot(blob, away_cfg(SETTLE=0), lutbin, clock=2500)
    ck(H.tok(m0, "t_install_ms") == "2500",
       "L8: SETTLE=0 makes t_install_ms the boot clock itself", H.tok(m0, "t_install_ms"))
    m_ref = boot(blob, away_cfg(SAFE=1), lutbin, clock=2500, files={SAFE_PATH: b"x"})
    ck(H.tok(m_ref, "verdict") == "REFUSE", "L8: the SAFE card is refused", H.tok(m_ref, "verdict"))
    ck(H.tok(m_ref, "t_install_ms") == "0",
       "L8: a flight that never reached install logs t_install_ms=0", H.tok(m_ref, "t_install_ms"))

    # =====================================================================================
    print("\nL9 lutlr0= -- the FIRST apply's LR")
    m_lr = boot(blob, away_cfg(), lutbin, clock=2500)
    ck(H.tok(m_lr, "lutlr0") == "0x00000000", "L9: no apply has fired yet", H.tok(m_lr, "lutlr0"))
    m_lr.uc.mem_write(LUT_APPLY, b"\x70\x47")          # the firmware apply stands in as bx lr
    fire(m_lr, LUT_SITE_A, LUT_IMG1 + SEC_OFF, 0x0403F322)
    H.call(m_lr, syms, "log_periodic")
    ck(H.tok(m_lr, "lutlr0") == "0x0403F322",
       "L9: the dispatcher path is latched as the first LR", H.tok(m_lr, "lutlr0"))
    m_lr2 = boot(blob, away_cfg(), lutbin, clock=2500)
    m_lr2.uc.mem_write(LUT_APPLY, b"\x70\x47")
    fire(m_lr2, LUT_SITE_B, LUT_IMG1 + SEC_OFF, 0x0403E07A)
    H.call(m_lr2, syms, "log_periodic")
    ck(H.tok(m_lr2, "lutlr0") == "0x0403E07A",
       "L9: the fixed-image path is latched when it comes first", H.tok(m_lr2, "lutlr0"))

    # =====================================================================================
    print("\nL10 the boot beacon (when=boot, written right after cfg_load)")

    def tok37(text, key):
        mm = re.search(re.escape(key) + r"([0-9]+)", text)
        return mm.group(1) if mm else None

    # (a) the beacon itself: call the one writer on a booted machine and read the file it leaves.
    m_bcn = boot(blob, away_cfg(), lutbin, clock=2500)
    H.call(m_bcn, syms, "boot_beacon_write")
    lg = m_bcn.logtext()
    ck(lg.count("when=boot") == 1 and "when=install" not in lg,
       "L10: boot_beacon_write() leaves exactly one when=boot line", lg.splitlines()[0][:100])
    ck("away=1" in lg and "luthook=1" in lg and "lutprobe=0" in lg,
       "L10: the beacon names the switches this flight is running")
    ck("t_boot_ms=5500" in lg and "cfg=" in lg and "settle=3000" in lg,
       "L10: the beacon names the boot tick, the recognised-key count and the settle",
       lg.splitlines()[0][:140])
    # navv37: every line leads with boot#N / t_entry= (defect 2), then the report's identity token.
    ck(lg.splitlines()[0].startswith("boot#1 t_entry=") and
       "NOVA-GX9 NOVANAV-EDIT v1 gxld=0x" in lg.splitlines()[0],
       "L10: the beacon leads with the navv37 boot marker and keeps the report's identity token",
       lg.splitlines()[0][:80])
    ck(tok37(lg, "boot#") == "1", "L10: and the boot number is the one the counter handed out")
    ck("t_entry=" in lg, "L10: the entry tick is preserved for the later (final) line")
    ck("a:\\NAVAWAY.LOG" not in lg, "L10: the beacon is not the AWAY state beacon")
    # (b) an AWAY flight writes the log TWICE: the beacon, then the install line that truncates it.
    ck(m35._io(LOG_PATH, "write") == 2,
       "L10: a flight that reaches install writes the beacon AND the install line (2 writes)",
       m35._io(LOG_PATH, "write"))
    ck("when=install" in m35.logtext(), "L10: the install line is the one that survives")
    m31a = boot(parent, away_cfg(), lutbin, clock=2500)
    ck(m31a._io(LOG_PATH, "write") == 1,
       "L10: (control) navv31 writes the log once -- navv37's extra write is the beacon",
       m31a._io(LOG_PATH, "write"))
    # (c) a gated REFUSE still logs, so it also shows two writes: the beacon ran BEFORE the gate.
    m_ref = boot(blob, away_cfg(SAFE=1), lutbin, clock=2500, files={SAFE_PATH: b"x"})
    ck(H.tok(m_ref, "verdict") == "REFUSE", "L10: the SAFE card is refused",
       H.tok(m_ref, "verdict"))
    ck(m_ref._io(LOG_PATH, "write") == 2,
       "L10: a refused AWAY flight still wrote the beacon first (2 writes)",
       m_ref._io(LOG_PATH, "write"))
    m_ref31 = boot(parent, away_cfg(SAFE=1), lutbin, clock=2500, files={SAFE_PATH: b"x"})
    ck(m_ref31._io(LOG_PATH, "write") == 1,
       "L10: (control) the same refusal on navv31 writes once", m_ref31._io(LOG_PATH, "write"))
    # (d) an AWAY=0 card writes no beacon at all
    m_nb = boot(blob, away_cfg(AWAY=0), lutbin, clock=2500)
    ck(m_nb._io(LOG_PATH, "write") == 1,
       "L10: an AWAY=0 card writes no beacon (navv31's one write, byte-for-byte equivalence)",
       m_nb._io(LOG_PATH, "write"))
    ck("when=boot" not in m_nb.logtext(), "L10: ... and its log never says when=boot")

    # =====================================================================================
    print("\nL11 AWAYDOT: a 2x2 magenta marker, and it changes no suppression counter")
    for dot in (1, 0):
        m = boot(blob, away_cfg(AWAYDOT=dot), lutbin, clock=2500)
        rec = int(H.tok(m, "rec"), 16)
        idx = m.u16(rec + 0x0E)
        fa = m.u32(rec + 0x10) & ~BUS_BIT
        fb = m.u32(rec + 0x14) & ~BUS_BIT
        front, back = (fa, fb) if idx == 1 else (fb, fa)
        stride = m.u16(rec + 0x0C)
        fb0 = m.fb_after()
        m.audit = []
        m.wrapper()
        H.call(m, syms, "log_periodic")
        fb1 = m.fb_after()
        diffs = [i for i in range(0, min(len(fb0), len(fb1)), 4) if fb0[i:i + 4] != fb1[i:i + 4]]
        stores = [w for w in (m.audit or []) if FB_WIN[0] <= w[0] < FB_WIN[1]]
        ck(H.tok(m, "suppressed") == "0", "L11[dot=%d]: suppressed=0" % dot,
           H.tok(m, "suppressed"))
        ck(H.tok(m, "apass") in ("1", "2"), "L11[dot=%d]: the exchange really happened" % dot,
           H.tok(m, "apass"))
        ck(m.egl >= 1, "L11[dot=%d]: eglSwapBuffers fired" % dot, m.egl)
        if dot:
            want = (SCR_W - 4) * 4
            got = []
            for y in range(2):
                off = back - FB_WIN[0] + y * stride + want
                got.append(struct.unpack_from("<I", fb1, off)[0])
                got.append(struct.unpack_from("<I", fb1, off + 4)[0])
            ck(got == [AWAY_DOT_WORD] * 4, "L11: the marker is 2x2 magenta words at the back "
               "buffer's top-right corner", str([hex(x) for x in got]))
            ck(len(stores) == 4, "L11: exactly four audited stores (no cache op, no call)",
               str(len(stores)))
            ck(H.tok(m, "awaydots") == "1", "L11: awaydots= counts the paint",
               H.tok(m, "awaydots"))
            ck(len(diffs) == 4, "L11: only those four pixel words changed in the FB window",
               str(len(diffs)))
        else:
            ck(diffs == [], "L11: AWAYDOT=0 paints nothing (no pixel word changed)",
               str(len(diffs)))
            ck(not stores, "L11: and no store lands in the framebuffer window", str(len(stores)))
            ck(H.tok(m, "awaydots") == "0", "L11: awaydots=0", H.tok(m, "awaydots"))

    # =====================================================================================
    print("\nL12 the release path still restores once and is idempotent")
    m_rel = boot(blob, away_cfg(), lutbin, clock=2500)
    ck(m_rel.u32(LUT_SITE_A) != LUT_SITE_A_ORIG and m_rel.u32(LUT_SITE_B) != LUT_SITE_B_ORIG,
       "L12: the flight installed both LUT sites (setup)",
       "%08x/%08x" % (m_rel.u32(LUT_SITE_A), m_rel.u32(LUT_SITE_B)))
    ck(H.call(m_rel, syms, "lut3d_hook_active") == 1, "L12: the hook is active before the release")
    r1 = H.call(m_rel, syms, "lut3d_hook_release")
    ck(r1 == 0, "L12: the first release reports LUT_REL_OK", hex(r1))
    ck(m_rel.u32(LUT_SITE_A) == LUT_SITE_A_ORIG and m_rel.u32(LUT_SITE_B) == LUT_SITE_B_ORIG,
       "L12: both apply branches hold the camera's own words again",
       "%08x/%08x" % (m_rel.u32(LUT_SITE_A), m_rel.u32(LUT_SITE_B)))
    raw = sec(m_rel)
    ck(raw[4] == 0 and struct.unpack_from("<I", raw, 8)[0] == 0,
       "L12: the section is back to the captured 'no 3D LUT' state")
    fw1 = m_rel.fw_after()
    r2 = H.call(m_rel, syms, "lut3d_hook_release")
    ck(r2 == 0x73, "L12: the second release reports LUT_REL_NONE (nothing was patched)",
       hex(r2))
    ck(m_rel.fw_after() == fw1, "L12: and it writes nothing (the firmware window is identical)")
    ck(H.call(m_rel, syms, "lut3d_hook_active") == 0, "L12: the hook state is off")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: the real gate drops navv31's fixed signature in the 'already loaded' "
          "state and uploads navv37's per-flight one; the log fields are the section's truth; the "
          "boot beacon is early; AWAYDOT paints and suppresses nothing; the release is idempotent."
          % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
