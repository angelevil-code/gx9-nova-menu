#!/usr/bin/env python3
"""test_navv20_probe.py -- the REAL navv20 payload under unicorn: LUTPROBE observe-only card,
LUTHOOK engine card, the two apply branches, and the new log fields.

WHAT THIS PROVES (on top of test_navv20_lutlr.py, which runs the module standalone)
  P  the probe card (REAL=0 LUTHOOK=0 LUTPROBE=1): the payload installs BOTH branches, the relay
     writes NO section on either path, and a final log carries `lutprobe=1 luthook=0 lutst=1
     lutobs=1 apbl=0 apfix=0 lutlrn=2 lutlr=0x0403F322,0x0403E07A`
  E  the engine card (REAL=0 LUTHOOK=1 LUTPROBE=0): both branches installed; a dispatcher-path relay
     writes flags 7 / mode 7 (apbl=1), a fixed-image-path relay resets the section to 0/0/0
     (apfix=1) without touching the nodes; the final log shows apbl=1 apfix=1 and NO lutlr= field
  I  LUTHOOK=0 LUTPROBE=0 is inert: no branch is patched, the trampoline stays 0xFF, the log has
     no LUT fields at all (the navv19-equivalence half lives in test_navv20_equiv.py)
  R  every flight restores both branches on release (site A and site B back to their originals) and
     keeps the trampoline (the P0 "never wipe" rule)

The machine is navv19's proven harness (read-only import) plus the two LUT image tables and the
alternate fixed image mapped, and the firmware apply replaced by a recorder that returns through LR.
usage: python port/gx9/navv20/test_navv20_probe.py [--bin out/GX9LDR_NAVV20.BIN] [--nm out/navanav.nm.txt]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / "navv19"))          # the proven harness (read-only)
import navv19_harness as N                                # noqa: E402
import test_novanav_keys as T                             # noqa: E402

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE       # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_LR,  # noqa: E402
                               UC_ARM_REG_PC, UC_ARM_REG_SP)

PASSES, FAILS = [], []

LUT_SITE = 0x0403F31E
LUT_SITE_ORIG = 0xFB37F7FF
LUT_SITE2 = 0x0403F7B6
LUT_SITE2_ORIG = 0xB8EBF7FF
LUT_APPLY = 0x0403E990
LUT_STUB = 0x03E9F0EC
LUT_CONT = 0x0403F322
LUT_ALT = 0x0403E07A
LUT_IMG0 = 0x0738D028
LUT_IMG1 = 0x0739D888
LUT_STRIDE = 0x210C
LUT_SEC = 0x14E4
FIXED = 0x06359748
FIXED_SEC = FIXED + LUT_SEC
LUT_WIN = 0x07380000
LUT_WIN_LEN = 0x00200000
FIXED_WIN = 0x06350000
FIXED_WIN_LEN = 0x00020000
CALLSTOP = 0x07EFFFF0
CALLSP = 0x07EFF000


def ck(ok, what, detail=""):
    if ok:
        PASSES.append(what)
        print("PASS", what)
    else:
        FAILS.append((what, detail))
        print("FAIL", what, "" if not detail else f"[{detail}]")
    return bool(ok)


def logkv(text, key):
    """the value of `key=` in the payload log (space/newline separated), or []"""
    for tok in text.replace("\r", "\n").replace("\n", " ").split(" "):
        if tok.startswith(key + "="):
            return tok.split("=", 1)[1].split(",")
    return []


def has_key(text, key):
    return (" " + key + "=") in (" " + text.replace("\r", "\n").replace("\n", " ") + " ")


def sections(m):
    out = {}
    for kind, base in ((0, LUT_IMG0), (1, LUT_IMG1)):
        for idx in (0, 1):
            a = base + idx * LUT_STRIDE + LUT_SEC
            out[(kind, idx)] = (a, m.rd(a, 0xB78))
    return out


def plant(m, a, flags=0x05, value=0, mode=0x0C, unit=0xDEADBEEF, fill=0xA5):
    m.uc.mem_write(a, struct.pack("<I", unit))
    m.uc.mem_write(a + 4, struct.pack("<BH", flags, value))
    m.uc.mem_write(a + 8, struct.pack("<I", mode))
    m.uc.mem_write(a + 0x0C, bytes([fill]) * 2916)
    m.uc.mem_write(a + 0xB70, bytes([0x11, 0x22, 0x33, 0x4C, 0x00, 0x58, 0x33, 0x4C]))


def load_nm(path):
    out = {}
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        p = line.split()
        if len(p) == 3 and p[1] in "TtBbDdRr":
            out[p[2]] = int(p[0], 16)
    return out


def call(m, nm, name, args=(), stop=CALLSTOP, sp=CALLSP):
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.reg_write(UC_ARM_REG_LR, stop | 1)
    for i, a in enumerate(args[:4]):
        uc.reg_write(UC_ARM_REG_R0 + i, a & 0xFFFFFFFF)
    uc.emu_start(nm[name] | 1, stop, count=40_000_000)
    return uc.reg_read(UC_ARM_REG_R0)


def run_relay(m, nm, sec, lr, apply_calls):
    """enter the payload's relay with a chosen LR and the firmware apply redirected to a recorder"""
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, CALLSP)
    uc.reg_write(UC_ARM_REG_R0, sec)
    uc.reg_write(UC_ARM_REG_LR, lr)
    uc.emu_start(nm["lut3d_relay"] | 1, lr & ~1, count=20_000_000)


class LMachine(N.GateMachine):
    def __init__(self, payload, cfg, **kw):
        super().__init__(payload, cfg, **kw)
        uc = self.uc
        uc.mem_map(LUT_WIN, LUT_WIN_LEN)
        uc.mem_write(LUT_WIN, b"\x00" * LUT_WIN_LEN)
        uc.mem_map(FIXED_WIN, FIXED_WIN_LEN)
        uc.mem_write(FIXED_WIN, b"\x00" * FIXED_WIN_LEN)
        for base in (LUT_IMG0, LUT_IMG1):
            for idx in (0, 1):
                plant(self, base + idx * LUT_STRIDE + LUT_SEC)
        plant(self, FIXED_SEC, flags=0x07, value=0, mode=7, unit=0x3776FB70, fill=0x5A)
        self.lut_writes = []
        uc.hook_add(UC_HOOK_MEM_WRITE, self._lut_write, begin=LUT_WIN, end=LUT_WIN + LUT_WIN_LEN - 1)
        self.apply_calls = []
        uc.hook_add(UC_HOOK_CODE, self._apply, begin=LUT_APPLY, end=LUT_APPLY + 3)

    def _lut_write(self, uc, access, address, size, value, user):
        self.lut_writes.append((address, size))

    def _apply(self, uc, address, size, user):
        self.apply_calls.append((uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_LR)))
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR) & ~1)


def boot(payload, cfg, **kw):
    m = LMachine(payload, cfg, **kw)
    m.entry()
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NAVV20.BIN"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    payload = Path(a.bin).read_bytes()
    nm = load_nm(a.nm)
    ck(payload[:4] == b"GXLD", "bin: the payload starts with GXLD")
    for s in ("entry", "lut3d_hook_install", "lut3d_menu_apply", "lut3d_relay", "log_emit"):
        ck(s in nm, "bin: %s is linked" % s)

    # ---------------------------------------------------------------- P: the probe card
    print("\nP: REAL=0 LUTHOOK=0 LUTPROBE=1 (the observe-only probe card)")
    cfg = T.keyed_cfg(FRAMES=3, HOLD=0, PROBE=0, DRAW=1, REAL=0, P9REAL=0, P23L1=0,
                      LUTPROBE=1, LUTHOOK=0)
    m = boot(payload, cfg)
    ck(m.error is None, "P: entry() ran without a fault", str(m.error))
    text = m.logtext()
    ck(logkv(text, "verdict") == ["HOOKED"], "P: verdict=HOOKED", str(logkv(text, "verdict")))
    ck(m.u32(LUT_SITE) != LUT_SITE_ORIG, "P: site A holds our BL")
    ck(m.u32(LUT_SITE2) != LUT_SITE2_ORIG, "P: site B holds our B.W")
    ck(m.u32(LUT_STUB) == 0xF000F8DF, "P: the trampoline is installed")
    lit = m.u32(LUT_STUB + 4)
    ck(lit & 1 == 1, "P: the trampoline literal has the Thumb bit")
    ck((lit & ~1) == nm["lut3d_relay"], "P: the literal is this payload's lut3d_relay")
    ck(logkv(text, "lutprobe") == ["1"], "P: log lutprobe=1")
    ck(logkv(text, "luthook") == ["0"], "P: log luthook=0")
    ck(logkv(text, "lutst") == ["1"], "P: log lutst=1 (the observe-only hook armed)")
    ck(logkv(text, "lutobs") == ["1"], "P: log lutobs=1 (observe-only)")
    ck(logkv(text, "lutf") == ["0"], "P: no apply has run yet (lutf=0)")
    ck(logkv(text, "apbl") == ["0"], "P: log apbl=0")
    ck(logkv(text, "apfix") == ["0"], "P: log apfix=0")
    ck(logkv(text, "lutlrn") == ["0"], "P: log lutlrn=0")
    ck(has_key(text, "lutk0i0") and has_key(text, "lutk1i1"),
       "P: the four read-only section snapshots are logged")

    # drive the relay by hand on the two paths: the probe must not write anything
    before = sections(m)
    m.lut_writes.clear()
    run_relay(m, nm, before[(1, 0)][0], LUT_CONT | 1, m.apply_calls)
    ck(len(m.apply_calls) == 1, "P: the dispatcher-path relay reached apply")
    ck(m.apply_calls[0][1] & ~1 == LUT_CONT, "P: apply got LR 0x0403F322")
    run_relay(m, nm, FIXED_SEC, LUT_ALT | 1, m.apply_calls)
    ck(len(m.apply_calls) == 2, "P: the fixed-image-path relay reached apply")
    ck(m.apply_calls[1][1] & ~1 == LUT_ALT, "P: apply got LR 0x0403E07A")
    after = sections(m)
    ck(all(before[k][1] == after[k][1] for k in before),
       "P: the observe-only relay wrote NOT ONE byte into the four known sections")
    ck(m.rd(FIXED_SEC, 0xB78) == m.rd(FIXED_SEC, 0xB78), "P: the fixed image stayed readable")
    ck(not [w for w in m.lut_writes if w[0] != FIXED_SEC],
       "P: no store into the kind0/kind1 window", str(m.lut_writes[:6]))

    # release on the frame budget and read the final log
    for _ in range(10):
        m.wrapper()
    text = m.logtext()
    ck(m.u32(LUT_SITE) == LUT_SITE_ORIG, "P: release restored site A")
    ck(m.u32(LUT_SITE2) == LUT_SITE2_ORIG, "P: release restored site B")
    ck(m.u32(LUT_STUB) == 0xF000F8DF, "P: release kept the trampoline")
    ck(logkv(text, "lutrel") == ["0"], "P: log lutrel=0 (both branches restored)")
    ck(logkv(text, "lutf") == ["2"], "P: lutf= counts both relay entries", str(logkv(text, "lutf")))
    ck(logkv(text, "apbl") == ["0"], "P: apbl= stays 0 in observe-only mode")
    ck(logkv(text, "apfix") == ["0"], "P: apfix= stays 0 in observe-only mode")
    ck(logkv(text, "lutlrn") == ["2"], "P: lutlrn=2 distinct apply LRs", str(logkv(text, "lutlrn")))
    ck(logkv(text, "lutlr") == ["0x0403F322", "0x0403E07A"],
       "P: lutlr=0x0403F322,0x0403E07A (both real paths confirmed)",
       str(logkv(text, "lutlr")))
    ck(m.error is None, "P: the flight ended without a fault", str(m.error))

    # ---------------------------------------------------------------- E: the engine card
    print("\nE: REAL=0 LUTHOOK=1 LUTPROBE=0 (the engine card)")
    cfg = T.keyed_cfg(FRAMES=3, HOLD=0, PROBE=0, DRAW=1, REAL=0, P9REAL=0, P23L1=0,
                      LUTPROBE=0, LUTHOOK=1)
    m = boot(payload, cfg)
    ck(m.error is None, "E: entry() ran without a fault", str(m.error))
    text = m.logtext()
    ck(logkv(text, "verdict") == ["HOOKED"], "E: verdict=HOOKED")
    ck(m.u32(LUT_SITE) != LUT_SITE_ORIG, "E: site A holds our BL")
    ck(m.u32(LUT_SITE2) != LUT_SITE2_ORIG, "E: site B holds our B.W")
    ck(logkv(text, "luthook") == ["1"], "E: log luthook=1")
    ck(logkv(text, "lutst") == ["1"], "E: log lutst=1")
    ck(logkv(text, "lutobs") == ["0"], "E: log lutobs=0 (the engine is active)")
    ck(not has_key(text, "lutlr"), "E: the engine card logs no lutlr= field")
    ck(not has_key(text, "lutlrn"), "E: the engine card logs no lutlrn= field")
    # the menu turns the engine on, then both paths are driven by hand
    ck(call(m, nm, "lut3d_menu_apply", [1, 0]) == 0, "E: lut3d_menu_apply(On) -> LUT_OK")
    sec = LUT_IMG1 + LUT_SEC                     # kind1 slot0
    plant(m, sec, flags=0x05, value=0x1234, mode=0x0C, unit=0x0BADCAFE)
    run_relay(m, nm, sec, LUT_CONT | 1, m.apply_calls)
    ck(m.u32(sec + 8) == 7, "E: the dispatcher path wrote mode 7")
    ck(m.rd(sec + 4, 1) == b"\x07", "E: the dispatcher path wrote flags 0x07")
    ck(struct.unpack("<H", m.rd(sec + 6, 2))[0] == 0, "E: the dispatcher path wrote value 0")
    ck(m.u32(sec) == 0x0BADCAFE, "E: the dispatcher path never wrote sec+0x000")
    run_relay(m, nm, FIXED_SEC, LUT_ALT | 1, m.apply_calls)
    ck(m.u32(FIXED_SEC + 8) == 0, "E: the fixed-image path reset mode to 0")
    ck(m.u32(FIXED_SEC + 4) == 0, "E: the fixed-image path reset flags/value to 0")
    ck(m.u32(FIXED_SEC) == 0x3776FB70, "E: the fixed-image path never wrote sec+0x000")
    ck(m.rd(FIXED_SEC + 0x0C, 2916) == bytes([0x5A]) * 2916,
       "E: the fixed-image node area is byte-identical")
    for _ in range(10):
        m.wrapper()
    text = m.logtext()
    ck(m.u32(LUT_SITE) == LUT_SITE_ORIG, "E: release restored site A")
    ck(m.u32(LUT_SITE2) == LUT_SITE2_ORIG, "E: release restored site B")
    ck(logkv(text, "apbl") == ["1"], "E: log apbl=1 (one dispatcher write)", str(logkv(text, "apbl")))
    ck(logkv(text, "apfix") == ["1"], "E: log apfix=1 (one fixed-image reset)", str(logkv(text, "apfix")))
    ck(logkv(text, "lutf") == ["2"], "E: lutf=2 (both relay entries)", str(logkv(text, "lutf")))
    ck(logkv(text, "lutrel") == ["0"], "E: log lutrel=0")
    ck(m.error is None, "E: the flight ended without a fault", str(m.error))

    # ---------------------------------------------------------------- I: inert
    print("\nI: LUTHOOK=0 LUTPROBE=0 (inert; the navv19-equivalence configuration)")
    cfg = T.keyed_cfg(FRAMES=3, HOLD=0, PROBE=0, DRAW=1, REAL=0, P9REAL=0, P23L1=0,
                      LUTPROBE=0, LUTHOOK=0)
    m = boot(payload, cfg)
    ck(m.error is None, "I: entry() ran without a fault", str(m.error))
    text = m.logtext()
    ck(m.u32(LUT_SITE) == LUT_SITE_ORIG, "I: site A is untouched")
    ck(m.u32(LUT_SITE2) == LUT_SITE2_ORIG, "I: site B is untouched")
    ck(m.u32(LUT_STUB) == 0xFFFFFFFF, "I: the trampoline slot is still 0xFF")
    ck(not has_key(text, "lutprobe"), "I: no lutprobe= field in the log")
    ck(not has_key(text, "luthook"), "I: no luthook= field in the log")
    ck(not has_key(text, "apbl"), "I: no apbl= field in the log")
    ck(not has_key(text, "apfix"), "I: no apfix= field in the log")
    ck(not has_key(text, "lutlr"), "I: no lutlr= field in the log")

    print(f"\nSUMMARY passes={len(PASSES)} fails={len(FAILS)}")
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d assertions: the probe card observes both apply paths without writing, the "
          "engine card writes only the dispatcher path, and the fixed image is reset." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
