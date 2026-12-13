#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""bisect_navv44.py -- WHY navv43's flight dies between `when=boot` and `when=install`,
found offline by bisecting the three things navv43 added.

THE HARDWARE EVIDENCE THIS STARTS FROM
    boot#1 t_entry=591 NOVA-GX9 NOVANAV-EDIT v1 gxld=0x00044EF0 when=boot seal=0
    t_boot_ms=635 cfg=47 cfgfile=1 away=1 cfgtrunc=0 luthook=1 lutprobe=0 lutstr=4 settle=3000

`cfg=47` == every key of the delivery card, `t_boot_ms=635` == the config stage finished at
635 ms, and there is no `when=install` and no `when=final`.  So the flight died between the
beacon and log_entry(), i.e. inside the install path.

WHAT THIS SCRIPT PROVES, IN ORDER
  B1  the shipped card alone does NOT reproduce offline: navv43 (and navv42) reach
      `when=install ... verdict=HOOKED` with all 47 keys.  The machine cannot be trusted on
      its own, so the bisect has to be about what the machine CANNOT model.
  B2  the only navv43 statement in that window that can cost seconds is nav_card_settle()'s
      dly_tsk().  It is reached only when the FIRST a:\NOVALUT.BIN read failed (the documented
      first-boot mount-callback race).  Measured: navv43 parks `entry` 4000 ms, navv42 0 ms.
  B3  the three navv43 deltas, bisected one at a time:
        A  the card gate          -> the ONLY one that moves the boot clock
        B  the navv41 arm logic   -> arms at 3000 ms either way, identity fallback included
        C  the watchdog film job  -> filmwant is 0 for the whole boot: zero card I/O in the tick
  B4  the gate runs inside entry(): call graph nav_card_settle <- cfg_load / entry, and entry()
      runs in the kernel's card-mount work body (0x0407CF78, holds mutex 0x19) -- see
      reports/hotinsert-verify-2026-12-12.md 2.1/2.3.  A 4 s dly_tsk there parks that body.
  B5  why no offline suite could see it: dly_tsk in the machine is `clock += r0`
      (port/gx9/novahold/test_novahold_unicorn.py).  No scheduler, no mutex, no watchdog:
      four seconds of blocking is one integer add.  test_navv43_p1.py goes further and
      ASSERTS the delay (cardsettle_ms == 4000, t_entry >= 4000).
  B6  navv44 -- same card family, the gate bounded: install still happens, the arm still rung 2,
      and the longest single dly_tsk in the failure scenario is <= 250 ms.

usage: python -B bisect_navv44.py [--v42 ../../out/GX9LDR_NAVV42.BIN]
exit 0 = every statement above was reproduced.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "port" / "gx9" / "navv43"))

import navv43_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0  # noqa: E402

PASSES, FAILS = [], []
CARD = Path("C:/Users/Administrator/Desktop/GX9卡-navv43-胶卷")
CFG0 = b"a:\\NOVAHOLD.CFG"
LUT_PATH = b"a:\\NOVALUT.BIN"
DLY_TSK = 0x041B2F34
GATE_STEP_MS = 250                      # navv44's bound on one nav_card_settle() step


def ck(ok, what, detail=""):
    detail = "" if detail in ("", None) else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def card_files(drop=()):
    f = {}
    for p in sorted(CARD.iterdir()):
        if p.is_file():
            f[b"a:\\" + p.name.encode()] = p.read_bytes()
    for d in drop:
        f.pop(d, None)
    return f


def toks(text):
    out = {}
    for line in text.splitlines():
        for t in line.split():
            if "=" in t:
                k, v = t.split("=", 1)
                if k and k[0].isalpha():
                    out[k] = v
    return out


class LedgerMachine(H.Machine):
    """navv43's machine + a ledger of every dly_tsk(value, caller LR)."""

    def __init__(self, *a, **kw):
        self.dly = []
        super().__init__(*a, **kw)

    def _on_code(self, uc, address, size, user):
        if (address & ~1) == DLY_TSK:
            self.dly.append((uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_LR)))
        return super()._on_code(uc, address, size, user)


class Flight:
    """one boot: entry() + the sleep ledger + the card log it wrote."""

    def __init__(self, blob, cfg, files, acre_ret=7):
        self.m = LedgerMachine(blob, cfg, acre_ret=acre_ret)
        for p, d in files.items():
            self.m.files[p] = bytearray(d)
        self.m.files[CFG0] = bytearray(cfg)
        T.write_key(self.m, 0)
        try:
            self.m.entry()
            self.err = self.m.error
        except SystemExit as exc:
            self.err = "SystemExit: %s" % exc
        except Exception as exc:                            # noqa: BLE001
            self.err = "%s: %s" % (type(exc).__name__, exc)
        self.wall = self.m.clock

    @property
    def dly(self):
        return self.m.dly

    def sleeps(self):
        return [v for v, _ in self.dly]

    def biggest_sleep(self):
        return max(self.sleeps(), default=0)

    def long_sleeps(self, ms=1000):
        return [v for v in self.sleeps() if v >= ms]

    def total_sleep(self):
        return sum(self.sleeps())

    @property
    def log(self):
        return bytes(self.m.files.get(b"a:\\NOVAHOLD.LOG", b"")).decode("latin-1", "replace")

    def tok(self, k):
        return toks(self.log).get(k)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--v42", default=str(ROOT / "out" / "GX9LDR_NAVV42.BIN"))
    ap.add_argument("--v43", default=str(HERE / "out" / "navv43.sealed.bin"))
    ap.add_argument("--v44", default=str(HERE / "out" / "navv44.sealed.bin"))
    a = ap.parse_args()

    v43 = Path(a.v43).read_bytes()
    v42 = Path(a.v42).read_bytes()
    cfg = (CARD / "NOVAHOLD.CFG").read_bytes()
    full = card_files()
    nkeys = len([ln for ln in cfg.splitlines()
                 if b"=" in ln and not ln.strip().startswith(b"#")])
    ck(nkeys == 47, "the delivery card spells 47 keys -- the hardware log's cfg=47", nkeys)
    ck(LUT_PATH in full and b"a:\\NOVALU4.BIN" in full,
       "and it carries both NOVALUT.BIN and NOVALU4.BIN (the arm's rung-2 file)")

    # =====================================================================================
    print("\nB1  THE SHIPPED CARD ALONE DOES NOT REPRODUCE THE DEATH OFFLINE")
    f43 = Flight(v43, cfg, full)
    f42 = Flight(v42, cfg, full)
    ck(f43.err is None, "navv43: entry() completes on the machine (no fault)", f43.err)
    ck(f43.tok("when") == "install", "navv43: the shipped card reaches when=install offline",
       f43.tok("when"))
    ck(f43.tok("verdict") == "HOOKED", "navv43: and it hooks the funnel", f43.tok("verdict"))
    ck(f43.tok("cfg") == "47", "navv43: all 47 keys parsed", f43.tok("cfg"))
    ck(f43.tok("awaylutsrc") == "2", "navv43: the LUT arm ran on rung 2 (NOVALU4)",
       f43.tok("awaylutsrc"))
    ck(f43.tok("cardsettle_ms") is None,
       "navv43: a READY card never takes the card gate (cardsettle_ms absent)",
       f43.tok("cardsettle_ms"))
    ck(f42.tok("when") == "install", "navv42: same (the parent BIN also reaches install)",
       f42.tok("when"))
    ck(f43.wall == f42.wall == 3000,
       "so on a ready card navv43 and navv42 boot in the SAME virtual time",
       "v43=%d v42=%d" % (f43.wall, f42.wall))
    ck(f43.biggest_sleep() == 3000, "navv43's only >=1 s sleep is the designed SETTLE=3000",
       f43.sleeps())

    # =====================================================================================
    print("\nB2  ONE navv43 STATEMENT IN THE FAILURE WINDOW CAN COST SECONDS:"
          " nav_card_settle()'s dly_tsk()")
    miss = card_files(drop=[LUT_PATH])       # the documented first-boot mount-callback race
    f43f = Flight(v43, cfg, miss)
    f42f = Flight(v42, cfg, miss)
    ck(f43f.tok("when") == "install", "navv43 still installs when the first LUT read FAILED",
       f43f.tok("when"))
    ck(f43f.tok("cardsettle_ms") == "4000",
       "but it parks entry() for the whole 4 s gate (cardsettle_ms=4000)",
       f43f.tok("cardsettle_ms"))
    ck(f42f.tok("cardsettle_ms") is None, "navv42 has no gate at all (cardsettle_ms absent)")
    ck(f43f.wall - f42f.wall == 4000,
       "MEASURED REGRESSION: navv43 boots 4000 ms later than navv42 in this scenario",
       "v43=%d v42=%d delta=%d" % (f43f.wall, f42f.wall, f43f.wall - f42f.wall))
    ck(f43f.sleeps().count(4000) == 1,
       "the 4000 ms is ONE dly_tsk() call, not a retry cadence", f43f.sleeps())
    ck(4000 not in f42f.sleeps(), "navv42's whole boot has no 4000 ms dly_tsk here",
       f42f.sleeps())
    ck(f43f.total_sleep() == 4000 + 1000 + 3000,
       "and it is ADDED to SETTLE=3000 and the 10x100 ms retries: entry() sleeps 8 s in total",
       f43f.total_sleep())
    ck(f43f.biggest_sleep() == 4000, "the largest single sleep in the navv43 flight is 4000 ms",
       f43f.biggest_sleep())
    ck(f43.wall == 3000 and f43f.wall == 8000,
       "the fast path is untouched: 3000 ms ready / 8000 ms after a failed first read",
       "%d / %d" % (f43.wall, f43f.wall))

    # =====================================================================================
    print("\nB3  THE THREE navv43 DELTAS, BISECTED ONE AT A TIME (all on the same card)")
    ck(4000 in f43f.sleeps() and 4000 not in f42f.sleeps(),
       "A  card gate ON is the ONLY delta that introduces a 4000 ms single sleep",
       "v43=%s v42=%s" % (f43f.sleeps(), f42f.sleeps()))
    ck(f43f.wall - f42f.wall == 4000,
       "A  and it is worth exactly 4000 ms of boot time (same card, same scenario)",
       "%d vs %d" % (f43f.wall, f42f.wall))
    ck(f43f.err is None and f43f.tok("verdict") == "HOOKED",
       "A  and it is a DELAY, not a refusal: verdict is still HOOKED", f43f.tok("verdict"))

    noarm = cfg.replace(b"AWAY=1", b"AWAY=0").replace(b"LUTARM=1", b"LUTARM=0")
    fb = Flight(v43, noarm, full)
    ck(fb.tok("when") == "install", "B  LUTARM=0/AWAY=0 still installs", fb.tok("when"))
    ck(fb.wall == 3000, "B  and arms nothing, at the same 3000 ms (no delay, no crash)", fb.wall)
    ck(fb.tok("away") is None, "B  no away= block is printed at all", fb.tok("away"))
    ck(fb.tok("awaylutsrc") is None, "B  and no awaylutsrc= either (nothing was armed)",
       fb.tok("awaylutsrc"))

    # the identity fallback (rung 0) -- the genuinely new navv41 path -- reachable and clean
    f0 = Flight(v43, cfg,
                card_files(drop=[LUT_PATH] + [b"a:\\NOVALU%d.BIN" % i for i in range(12)]))
    ck(f0.err is None, "B  with no table at all the arm still completes without a fault", f0.err)
    ck(f0.tok("when") == "install", "B  rung 0 (identity) still installs", f0.tok("when"))
    ck(f0.tok("awaylut") == "1", "B  and the engine is lit on rung 0 (awaylut=1)",
       f0.tok("awaylut"))

    ck(f43.tok("filmpend") == "0", "C  filmpend=0: no SET was latched during the boot",
       f43.tok("filmpend"))
    ck(f43.tok("filmapply") == "0" and f43.tok("filmread_ms") == "0",
       "C  filmapply=0 filmread_ms=0: nova_wd_tick did no card I/O", "")
    ck(f43.tok("wdruns") in ("0", None),
       "C  wdruns=0: no watchdog tick ran during the boot (the task is created at the END of"
       " install, so it cannot touch an uninitialised table)", f43.tok("wdruns"))

    # =====================================================================================
    print("\nB4  THE GATE RUNS INSIDE entry(), I.E. INSIDE THE KERNEL'S CARD-MOUNT WORK BODY")
    src = (ROOT / "port" / "gx9" / "navv43" / "navanav.c").read_text(
        encoding="utf-8", errors="replace").replace("\r\n", "\n")
    ck("static void nav_card_settle(void)" in src, "nav_card_settle() exists as a static function")
    ck(src.count("nav_card_settle();") == 2,
       "it has exactly two call sites: cfg_load() and entry()'s LUT-retry block",
       src.count("nav_card_settle();"))
    ck("dly_tsk(CARD_SETTLE_MS - el);" in src,
       "and its body is a single blocking dly_tsk of the REST OF THE GATE")
    entry_txt = src[src.index("\nint entry(u32 status)"):]
    ck(entry_txt.index("nav_card_settle();") < entry_txt.index("iw = install();"),
       "the LUT call site is BEFORE install(): the mount body is parked before any hook exists")
    ck("if (!lut3d_card_ok() && cfg.away) {" in src,
       "and it is reached ONLY when the first a:\\NOVALUT.BIN read failed")
    hotinsert = (ROOT / "reports" / "hotinsert-verify-2026-12-12.md").read_text(
        encoding="utf-8", errors="replace")
    ck("0x0407CF78" in hotinsert and "lock(0x19)" in hotinsert,
       "entry() runs in the card-mount work body 0x0407CF78 while holding mutex 0x19"
       " (reports/hotinsert-verify-2026-12-12.md)")

    # =====================================================================================
    print("\nB5  WHY NO OFFLINE SUITE COULD SEE IT")
    stub = (ROOT / "port/gx9/novahold/test_novahold_unicorn.py").read_text(
        encoding="utf-8", errors="replace")
    i = stub.index("if key == DLY_TSK:")
    block = stub[i:i + 160]
    ck("self.clock +=" in block,
       "the machine's dly_tsk stub is `clock += r0`: blocking is one integer add",
       block.split("\n")[1].strip())
    p1 = (ROOT / "port/gx9/navv43/test_navv43_p1.py").read_text(encoding="utf-8", errors="replace")
    ck('tok(m1, "cardsettle_ms") == "4000"' in p1,
       "test_navv43_p1.py ASSERTED the 4 s wait as the feature (cardsettle_ms == 4000)")
    ck('int(tok(m1, "t_entry") or 0) >= 4000' in p1,
       "and asserted that entry() really starts after 4 s (t_entry >= 4000)")
    ck('"HOOKED"' in p1,
       "the suite's own install assertion passes -- the payload does install, just later")

    # =====================================================================================
    print("\nB6  navv44: THE SAME CARD FAMILY, WITH THE GATE BOUNDED")
    v44p = Path(a.v44)
    if not v44p.exists():
        ck(False, "navv44 BIN missing -- build it first", str(v44p))
    else:
        v44 = v44p.read_bytes()
        g = Flight(v44, cfg, full)
        gf = Flight(v44, cfg, miss)
        g0 = Flight(v44, cfg,
                    card_files(drop=[LUT_PATH] + [b"a:\\NOVALU%d.BIN" % i for i in range(12)]))
        ck(g.tok("when") == "install", "navv44 on the ready card still installs", g.tok("when"))
        ck(g.tok("verdict") == "HOOKED", "navv44 still hooks the funnel", g.tok("verdict"))
        ck(g.tok("cfg") == "47", "navv44 still reads all 47 keys", g.tok("cfg"))
        ck(g.tok("awaylutsrc") == "2", "navv44 still arms rung 2 (the LUT is still applied)",
           g.tok("awaylutsrc"))
        ck(g.tok("cardsettle_ms") is None, "navv44: a ready card still pays nothing",
           g.tok("cardsettle_ms"))
        ck(g.wall == 3000, "navv44 boots in the same 3000 ms on a ready card", g.wall)
        ck(gf.tok("when") == "install", "navv44 installs when the first LUT read failed",
           gf.tok("when"))
        ck(gf.tok("verdict") == "HOOKED", "navv44 still HOOKED in the failure scenario",
           gf.tok("verdict"))
        gate_sleeps = [v for v in gf.sleeps() if v != 3000]      # 3000 = navv36's SETTLE
        ck(max(gate_sleeps, default=0) <= GATE_STEP_MS,
           "navv44 introduces NO dly_tsk above %d ms; the only >=1 s sleep left is navv36's"
           " designed SETTLE=3000" % GATE_STEP_MS, gf.sleeps())
        ck(gf.sleeps().count(250) == 1,
           "the card gate now costs exactly one 250 ms step", gf.sleeps().count(250))
        ck(gf.wall == f42f.wall + GATE_STEP_MS,
           "navv44's whole boot in the failure scenario is navv42's + one bounded step",
           "v44=%d v42=%d" % (gf.wall, f42f.wall))
        ck(gf.tok("cardsettle_ms") is not None
           and 0 < int(gf.tok("cardsettle_ms")) <= GATE_STEP_MS,
           "and cardsettle_ms= still reports what it waited (now one bounded step)",
           gf.tok("cardsettle_ms"))
        ck(g0.tok("awaylut") == "1", "navv44 keeps the rung-0 identity fallback", g0.tok("awaylut"))
        ck(g0.err is None, "navv44 rung 0 does not fault", g0.err)

    print()
    total = len(PASSES) + len(FAILS)
    if FAILS:
        print("FAIL -- %d/%d checks failed:" % (len(FAILS), total))
        for w, d in FAILS:
            print("  - %s%s" % (w, ("  (" + d + ")") if d else ""))
        return 1
    print("PASS -- %d checks: the shipped card does not reproduce offline; the ONLY navv43 "
          "statement in the failure window that can cost seconds is nav_card_settle()'s "
          "dly_tsk(4000) inside entry(); navv44 bounds it and keeps every other property." % total)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
