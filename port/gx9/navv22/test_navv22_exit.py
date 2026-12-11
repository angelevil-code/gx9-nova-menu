#!/usr/bin/env python3
"""test_navv22_exit.py -- "回到相机的标准状态": the four triggers, one release path, the report.

What the user asked for (verbatim): "一旦我们不用 nova 的时候，我们得能回到相机的标准状态."
This suite drives the REAL payload under unicorn:

  S1  THE MENU EXIT (all four hooks armed).  SET on "Exit NOVA" -> every site read back to its
      analysed original, the OSD plane bit back to 1, the LUT section mode back to 0, the notice
      frame on the frozen front, ~2 s hold, then the funnel is restored and the camera swaps for
      real.  Afterwards a stale key cannot re-take the screen.
  S2  Fn2 (KEY_BACK) keeps navv19's behaviour: immediate release, no notice, rel=0, no new fields.
  S3  THE CARD-GONE WATCHDOG: the probe is a dedicated acre_tsk task calling nova_wd_tick(); two
      consecutive failed opens of NOVAHOLD.CFG/GX9LDR.BIN set cardgone=1, the exchange service
      releases, and the card-present / debounce controls stay put.
  S4  THE HARD EXIT: BACK+AFAE held 2 s, menu-independent; a single AFAE does nothing, a single
      BACK is Fn2, the combination fires; the watchdog can fire it too when the hook is stalled.
  S5  IDEMPOTENCE: nova_release_run() twice makes no second write; a hold-path begin+finish+repeat
      is clean.
  S6  UNINSTALL=1: restores five known leftovers + the OSD plane + the LUT sections, paints nothing,
      installs nothing, starts no task, writes one "when=uninstall" line; a clean camera is
      reported ok with no camera-byte write; a foreign word is left alone and reported FAIL.
  S7  The exit row's PLACEMENT: last row of the last page for REAL=0 (page 8) and REAL=1 (page 12),
      absent everywhere else, label "Exit NOVA".

usage: python port/gx9/navv22/test_navv22_exit.py --bin port/gx9/navv22/out/navv22.sealed.bin \\
                                                   --nm port/gx9/navv22/out/navanav.nm.txt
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
sys.path.insert(0, str(HERE.parent / "novanav"))

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE          # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_PC, UC_ARM_REG_LR)  # noqa: E402

import navv22_harness as N                                    # noqa: E402
import test_novanav_keys as T                                # noqa: E402

H = T.H
PASSES, FAILS = [], []
SYMS: dict = {}

FUNNEL = N.FUNNEL
OSD = 0x0407F9AA
MUTE1 = 0x041B4EE4
MUTE2 = 0x041B5C2C
UISITE = 0x03F6D5B4
LUT = 0x0403F31E
ORIG = {FUNNEL: 0xB5704A40, OSD: 0xB0CEB510, MUTE1: 0xB085B530,
        MUTE2: 0xFA90F7FF, UISITE: 0xFC2FF2AD, LUT: 0xFB37F7FF}
MUTE1_PATCH = 0x47702001
OSD_SHADOW = 0x05EE5DE4 + 0x1CC


def load_nm(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "TtBbDd":
            out[parts[2]] = int(parts[0], 16)
    return out


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, SETTLE=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=0, SEL=0)
    base.update(kw)
    return T.keyed_cfg(**base)


ALL = dict(FRAMES=6000, HOLD=0, SETTLE=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
           FUSE=0, SAFE=0, IDGATE=0, REAL=1, P9REAL=0, P23L1=0, PAGE=12, SEL=21,
           OSDOFF=1, MUTEKEY=2, UIHOOK=1, UIQ=0, LUTHOOK=1, LUTPROBE=0)


class ExitMachine(N.WdMachine):
    """GateMachine + the two firmware blocks the UI/LUT hooks touch, and their kernel stubs."""

    def __init__(self, payload, cfg, acre_ret=7, **kw):
        super().__init__(payload, cfg, acre_ret=acre_ret, **kw)
        self.syms = dict(SYMS)
        uc = self.uc
        try:
            uc.mem_map(0x07380000, 0x00040000)          # the two 3D-LUT image slots
        except Exception:                                # noqa: BLE001
            pass
        uc.hook_add(UC_HOOK_CODE, self._ret0, begin=0x0421ACF4, end=0x0421ACF4)   # msg_send
        uc.hook_add(UC_HOOK_CODE, self._retm1, begin=0x0421AE16, end=0x0421AE16)  # msg_recv

    def _ret0(self, uc, address, size, user):
        uc.reg_write(UC_ARM_REG_R0, 0)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _retm1(self, uc, address, size, user):
        uc.reg_write(UC_ARM_REG_R0, 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))


def boot(payload, cfg, files=None, audit=False, acre_ret=7):
    m = ExitMachine(payload, cfg, acre_ret=acre_ret)
    m.uc.mem_write(T.KEYBLK, struct.pack("<I", 0))
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    if audit:
        m.start_audit()
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def call(m, name, *args):
    """call a payload function (static ones included) and return r0."""
    from unicorn.arm_const import UC_ARM_REG_SP
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, H.STACK_TOP)
    uc.reg_write(UC_ARM_REG_LR, H.STOP_ADDR | 1)
    for i, a in enumerate(list(args)[:4]):
        uc.reg_write(UC_ARM_REG_R0 + i, a & 0xFFFFFFFF)
    try:
        uc.emu_start(SYMS[name] | 1, H.STOP_ADDR, count=40_000_000)
    except Exception as exc:                              # noqa: BLE001
        m.error = "%s: %s" % (type(exc).__name__, exc)
    return uc.reg_read(UC_ARM_REG_R0)


def cstr(m, addr):
    b = bytes(m.uc.mem_read(addr, 48))
    return b.split(b"\0")[0].decode("latin-1")


def tok(m, key):
    return N.logtok(m.logtext(), key)


def site_report(m):
    out = {}
    for ln in m.logtext().splitlines():
        mm = re.match(r"site=([0-9A-Fa-f]{8}):([0-9A-Fa-f]{8})/([0-9A-Fa-f]{8})$", ln.strip())
        if mm:
            out[int(mm.group(1), 16)] = (int(mm.group(2), 16), int(mm.group(3), 16))
    return out


def press(m, word):
    T.write_key(m, word)
    m.wrapper()


def release_key(m):
    T.write_key(m, 0)
    m.wrapper()


def fw_stores_since(m, n0):
    return [w for w in m.outside_payload()[n0:] if w[0] < 0x06200000]


def snap_sites(m):
    return {a: m.u32(a) for a in ORIG}


def diff_px(a, b):
    n = 0
    for i in range(0, min(len(a), len(b)), 4):
        if a[i:i + 4] != b[i:i + 4]:
            n += 1
    return n


# ===========================================================================
def s1_menu_exit(blob):
    print("\nS1 the menu exit (Exit NOVA, all hooks)")
    m = boot(blob, cfg_of(**ALL), audit=True)
    ck(tok(m, "verdict") == "HOOKED", "S1: the flight is armed", tok(m, "verdict") or "?")
    ck(len(m.acre) == 1, "S1: the watchdog task was created (one acre_tsk)")
    ts = m.acre[0]["words"] if m.acre else ()
    ck(len(ts) == 6 and ts[0] == 2, "S1: T_CTSK.tskatr = TA_ACT", str(ts[:1]))
    ck(len(ts) == 6 and ts[3] == 200, "S1: the watchdog runs at priority 200 (below the UI task)")
    ck(len(ts) == 6 and ts[4] == 4096, "S1: its stack is the 4 KiB static array")
    ck(len(ts) == 6 and ts[5] == ts[5] and ts[5] != 0, "S1: T_CTSK.stk names a real stack")

    before = snap_sites(m)
    ck(before[FUNNEL] == 0x9E29F694, "S1: the funnel holds this image's B.W", hex(before[FUNNEL]))
    for a, name in ((OSD, "OSD applier"), (MUTE2, "MUTE2 site"), (UISITE, "UI recv site"), (LUT, "LUT site")):
        ck(before[a] != ORIG[a], "S1: %s is patched for the flight" % name, hex(before[a]))
    ck(m.u32(OSD_SHADOW) & 1 == 0, "S1: the camera OSD plane is off (we cleared it)")
    fb_menu = m.fb_snapshot()

    # SET on the Exit row: the service starts the release and holds the funnel for the notice
    T.write_key(m, T.M_SET)
    m.wrapper()
    ck(m.error is None, "S1: SET on the Exit row does not fault")
    ck(m.u32(FUNNEL) == before[FUNNEL], "S1: the funnel is still ours while the notice is up")
    ck(m.egl == 0, "S1: the exchange is suppressed (no real swap while the notice is up)")
    fb_notice = m.fb_snapshot()
    px = diff_px(fb_menu, fb_notice)
    ck(px > 100000, "S1: the notice really repainted the frame (full-screen)", "%d px" % px)
    ck(m.u32(OSD) == ORIG[OSD], "S1: the OSD applier was restored BEFORE the notice")
    ck(m.u32(MUTE2) == ORIG[MUTE2], "S1: the mute site was restored BEFORE the notice")
    ck(m.u32(UISITE) == ORIG[UISITE], "S1: the UI recv site was restored BEFORE the notice")
    ck(m.u32(LUT) == ORIG[LUT], "S1: the LUT site was restored BEFORE the notice")
    ck(m.u32(OSD_SHADOW) & 1 == 1, "S1: the camera OSD plane is back on")
    ck(tok(m, "exit") is None, "S1: no final log yet (the hold is not over)")

    m.clock += 1000
    m.wrapper()
    ck(m.u32(FUNNEL) == before[FUNNEL], "S1: 1 s is not enough -- the funnel is still ours (2 s hold)")
    ck(m.egl == 0, "S1: still no real swap at 1 s")

    m.clock += 1200
    m.wrapper()
    ck(m.u32(FUNNEL) == ORIG[FUNNEL], "S1: after ~2.2 s the funnel is back to the original B.W")
    ck(m.egl == 1, "S1: the deadline exchange ran for real (eglSwapBuffers called)")
    lg = m.logtext()
    ck("exit=menu" in lg, "S1: the log names the menu trigger")
    ck("released=1" in lg, "S1: the log says the hook is one-way released")
    ck("restore=ok" in lg, "S1: the read-back verdict is ok")
    ck(tok(m, "rbad") == "0", "S1: no read-back mismatch", tok(m, "rbad") or "?")
    ck(tok(m, "rsite") == "5", "S1: all five sites were tracked", tok(m, "rsite") or "?")
    rep = site_report(m)
    ck(len(rep) == 5, "S1: five site= lines in the report", str(len(rep)))
    for a in (FUNNEL, OSD, MUTE2, UISITE, LUT):
        ck(a in rep, "S1: site 0x%08X is in the report" % a)
        if a in rep:
            ck(rep[a][0] == ORIG[a], "S1: 0x%08X want = the analysed original" % a, hex(rep[a][0]))
            ck(rep[a][1] == rep[a][0], "S1: 0x%08X got == want (read back)" % a, hex(rep[a][1]))
    ck(tok(m, "osd") == "1/1", "S1: the OSD plane word reads back 1/1", tok(m, "osd") or "?")
    ck(tok(m, "lutrb") is not None and tok(m, "lutrb").split("/")[0] ==
       tok(m, "lutrb").split("/")[1], "S1: the LUT mode reads back want==got", tok(m, "lutrb") or "?")
    ck("rel=0" in lg, "S1: rel=0 (the funnel write-back read back)")

    n0 = len(m.outside_payload())
    m.wrapper()
    ck(m.egl == 2, "S1: the next exchange is the camera's (a second real swap)")
    ck(m.u32(FUNNEL) == ORIG[FUNNEL], "S1: still the original funnel")
    # a stale key must NOT re-take the screen
    press(m, T.M_BACK)
    ck(m.u32(FUNNEL) == ORIG[FUNNEL], "S1: BACK after the release does not re-install the hook")
    press(m, T.M_SET)
    ck(m.u32(FUNNEL) == ORIG[FUNNEL], "S1: SET after the release does not re-install the hook")
    ck(m.egl >= 3, "S1: every exchange after the release is a real swap")
    ck(fw_stores_since(m, n0) == [], "S1: not one firmware byte is written after the release",
       str(fw_stores_since(m, n0)[:4]))
    # validation #5: the SWAP RETURN VALUE is no longer modified.  Call hook_swap directly with a
    # stale-B.W situation and a sentinel index: it must return 0 (let the exchange run) and leave
    # *idxp untouched.
    sentinel = 0x00BE0000
    m.uc.mem_write(sentinel, struct.pack("<I", 0xDEADBEEF))
    r = call(m, "hook_swap", H.SCR_LCD, sentinel)
    ck(r == 0, "S1: hook_swap() returns 0 after the release (pass-through)", hex(r))
    ck(m.u32(sentinel) == 0xDEADBEEF, "S1: the released hook does not rewrite the swap index")
    return m


# ===========================================================================
def s2_fn2(blob):
    print("\nS2 Fn2 keeps navv19's behaviour (no notice, no new fields)")
    m = boot(blob, cfg_of(**ALL))
    fb0 = m.fb_snapshot()
    press(m, T.M_BACK)
    ck(m.egl == 1, "S2: the BACK exchange itself really swaps")
    ck(m.u32(FUNNEL) == ORIG[FUNNEL], "S2: the funnel is restored in the same exchange")
    ck(m.fb_snapshot() == fb0, "S2: no exit notice is painted on the Fn2 path")
    lg = m.logtext()
    ck("rel=0" in lg, "S2: the navv19 rel= verdict is still there")
    ck("exit=" not in lg and "released=" not in lg and "restore=" not in lg,
       "S2: Fn2 adds none of the new log fields")
    for a in (OSD, MUTE2, UISITE, LUT):
        ck(m.u32(a) == ORIG[a], "S2: site 0x%08X is back to the original" % a)
    ck(m.u32(OSD_SHADOW) & 1 == 1, "S2: the OSD plane is back on")


# ===========================================================================
def s3_cardgone(blob):
    print("\nS3 card gone -> watchdog self-unload")
    m = boot(blob, cfg_of(**ALL))
    m.files.pop(b"a:\\NOVAHOLD.CFG")                  # and there is no GX9LDR.BIN in the map
    m.clock += 2000
    call(m, "nova_wd_tick")
    ck(m.u32(FUNNEL) != ORIG[FUNNEL], "S3: one failed probe is not enough (debounce)")
    m.clock += 2000
    call(m, "nova_wd_tick")
    ck(m.error is None, "S3: the second failed probe does not fault")
    m.wrapper()                                        # the service starts the release
    ck(m.u32(FUNNEL) != ORIG[FUNNEL], "S3: the release runs in the exchange service (notice up)")
    m.clock += 2000
    m.wrapper()
    ck(m.u32(FUNNEL) == ORIG[FUNNEL], "S3: the funnel is restored after the notice")
    lg = m.logtext()
    ck("cardgone=1" in lg, "S3: the log records cardgone=1")
    ck("exit=card" in lg, "S3: the log names the card trigger")
    ck("restore=ok" in lg, "S3: all sites read back")
    ck(m.egl == 1, "S3: the camera swapped for real at the deadline")
    m.wrapper()
    ck(m.egl == 2 and m.u32(FUNNEL) == ORIG[FUNNEL], "S3: the screen stays the camera's afterwards")

    # control A: card present -> the probe never releases
    m2 = boot(blob, cfg_of(**ALL))
    for _ in range(6):
        m2.clock += 2000
        call(m2, "nova_wd_tick")
    ck(m2.u32(FUNNEL) != ORIG[FUNNEL], "S3: six probes with the card present release nothing")
    ck("cardgone=1" not in m2.logtext(), "S3: cardgone is not set while the card answers")

    # control B: one failure then success resets the counter
    m3 = boot(blob, cfg_of(**ALL))
    cfgbytes = bytes(m3.files[b"a:\\NOVAHOLD.CFG"])
    m3.files.pop(b"a:\\NOVAHOLD.CFG")
    m3.clock += 2000
    call(m3, "nova_wd_tick")
    m3.files[b"a:\\NOVAHOLD.CFG"] = bytearray(cfgbytes)
    m3.clock += 2000
    call(m3, "nova_wd_tick")
    m3.files.pop(b"a:\\NOVAHOLD.CFG")
    m3.clock += 2000
    call(m3, "nova_wd_tick")
    ck(m3.u32(FUNNEL) != ORIG[FUNNEL], "S3: fail-success-fail does not accumulate (counter reset)")
    ck("cardgone=1" not in m3.logtext(), "S3: the debounced counter did not trip")

    # control C: a body that cannot create the task says wd=0 when the card asked
    m4 = boot(blob, cfg_of(EXITWATCH=1, **{k: v for k, v in ALL.items() if k != "FRAMES"}),
              acre_ret=-1)
    lg4 = m4.logtext()
    ck(" wd=0" in lg4, "S3: acre_tsk failure is visible as wd=0 (no silent success)")
    ck(m4.u32(FUNNEL) != ORIG[FUNNEL], "S3: a task-creation failure does not break the hook")


# ===========================================================================
def s4_hard(blob):
    print("\nS4 the hard exit (BACK+AFAE >= 2 s)")
    # a single AFAE does nothing
    m = boot(blob, cfg_of(**ALL))
    press(m, T.M_AFAE)
    m.clock += 5000
    for _ in range(3):
        m.wrapper()
    ck(m.u32(FUNNEL) != ORIG[FUNNEL], "S4: a single AFAE never releases")
    ck(m.egl == 0, "S4: a single AFAE suppresses normally")

    # a single BACK is still Fn2 (immediate)
    m2 = boot(blob, cfg_of(**ALL))
    press(m2, T.M_BACK)
    ck(m2.u32(FUNNEL) == ORIG[FUNNEL] and m2.egl == 1, "S4: a single BACK is Fn2 (not the hard path)")
    ck("exit=" not in m2.logtext(), "S4: the single BACK is not logged as a hard exit")

    # the combination: AFAE held, then BACK -- 1 s no, 2 s yes
    m3 = boot(blob, cfg_of(**ALL))
    press(m3, T.M_AFAE)
    ck(m3.u32(FUNNEL) != ORIG[FUNNEL], "S4: AFAE alone is inert")
    T.write_key(m3, T.M_AFAE | T.M_BACK)
    m3.wrapper()
    ck(m3.u32(FUNNEL) != ORIG[FUNNEL], "S4: BACK+AFAE does not release on the press edge")
    m3.clock += 1000
    m3.wrapper()
    ck(m3.u32(FUNNEL) != ORIG[FUNNEL], "S4: 1 s of the combination is not enough")
    ck(m3.egl == 0, "S4: no real swap while the combination is being held")
    m3.clock += 1100
    m3.wrapper()
    ck(m3.u32(FUNNEL) != ORIG[FUNNEL], "S4: at 2.1 s the notice starts (funnel still ours)")
    ck(m3.egl == 0, "S4: the notice exchange is suppressed")
    m3.clock += 2000
    m3.wrapper()
    ck(m3.u32(FUNNEL) == ORIG[FUNNEL], "S4: the hard exit completes after the notice")
    lg = m3.logtext()
    ck("exit=hard" in lg, "S4: the log names the hard trigger")
    ck("restore=ok" in lg, "S4: the hard exit read every site back")
    ck(m3.egl == 1, "S4: the camera swapped for real")

    # the watchdog fallback: the combo reaches 2 s with NO hook exchange at all
    m4 = boot(blob, cfg_of(**ALL))
    T.write_key(m4, T.M_AFAE | T.M_BACK)
    m4.clock += 2000
    call(m4, "nova_wd_tick")              # latches hard_since
    ck(m4.u32(FUNNEL) != ORIG[FUNNEL], "S4: the watchdog does not fire before 2 s")
    m4.clock += 2100
    call(m4, "nova_wd_tick")              # 2.1 s held -> request
    ck(m4.u32(FUNNEL) != ORIG[FUNNEL], "S4: the request alone does not write (still armed)")
    m4.clock += 600
    call(m4, "nova_wd_tick")              # stalled grace -> the watchdog finishes it
    ck(m4.u32(FUNNEL) == ORIG[FUNNEL], "S4: a stalled hook still gets the camera back")
    ck("exit=hard" in m4.logtext(), "S4: the watchdog's hard exit is in the log")


# ===========================================================================
def s5_idempotent(blob):
    print("\nS5 the release is idempotent and writes nothing on the second call")
    m = boot(blob, cfg_of(**ALL), audit=True)
    r = call(m, "nova_release_run", 1, 0, 0)      # EXIT_FN2, no notice, no hold
    ck(m.error is None, "S5: the first release returns normally")
    ck(m.u32(FUNNEL) == ORIG[FUNNEL], "S5: the first release restores the funnel")
    n0 = len(m.outside_payload())
    call(m, "nova_release_run", 1, 0, 0)
    call(m, "nova_release_run", 2, 1, 0)
    ck(m.u32(FUNNEL) == ORIG[FUNNEL], "S5: repeated calls leave the funnel original")
    ck(fw_stores_since(m, n0) == [], "S5: repeated calls write no firmware byte",
       str(fw_stores_since(m, n0)[:3]))

    # the hold path: begin, finish, repeat
    m2 = boot(blob, cfg_of(**ALL), audit=True)
    call(m2, "nova_release_run", 2, 1, 2000)      # EXIT_MENU with the notice hold
    ck(m2.u32(FUNNEL) != ORIG[FUNNEL], "S5: the hold path leaves the funnel up on purpose")
    n1 = len(m2.outside_payload())
    call(m2, "nova_release_run", 2, 1, 0)         # finish
    ck(m2.u32(FUNNEL) == ORIG[FUNNEL], "S5: the finish restores the funnel")
    n2 = len(m2.outside_payload())
    call(m2, "nova_release_run", 2, 1, 0)
    call(m2, "nova_release_run", 4, 1, 0)
    ck(m2.u32(FUNNEL) == ORIG[FUNNEL], "S5: begin+finish+repeat is clean")
    ck(fw_stores_since(m2, n2) == [], "S5: no write after the finish",
       str(fw_stores_since(m2, n2)[:3]))
    ck(n2 > n1, "S5: the finish itself did write (it restored the funnel)")


# ===========================================================================
def s6_uninstall(blob):
    print("\nS6 UNINSTALL=1 restores and leaves, painting/installing nothing")
    a = boot(blob, cfg_of(**ALL))
    left = snap_sites(a)
    a.wrapper()
    left = snap_sites(a)

    cfgU = cfg_of(UNINSTALL=1, **{k: v for k, v in ALL.items() if k != "FRAMES"})
    b = ExitMachine(blob, cfgU)
    b.uc.mem_write(T.KEYBLK, struct.pack("<I", 0))
    for addr, word in left.items():
        if addr != MUTE1:
            b.uc.mem_write(addr, struct.pack("<I", word))
    b.uc.mem_write(MUTE1, struct.pack("<I", MUTE1_PATCH))     # a MUTEKEY=1 leftover too
    b.uc.mem_write(OSD_SHADOW, struct.pack("<I", (b.u32(OSD_SHADOW) & ~1) | 0))
    fb0 = b.fb_snapshot()
    b.entry()
    ck(b.error is None, "S6: the uninstall card does not fault")
    ck(b.acre == [], "S6: the uninstall card creates no watchdog task")
    ck(b.u32(FUNNEL) == ORIG[FUNNEL], "S6: the funnel is restored")
    for addr in (OSD, MUTE1, MUTE2, UISITE, LUT):
        ck(b.u32(addr) == ORIG[addr], "S6: site 0x%08X is restored" % addr, hex(b.u32(addr)))
    ck(b.fb_snapshot() == fb0, "S6: the uninstall card painted not one framebuffer byte")
    lg = b.logtext()
    ck(lg.count("when=uninstall") == 1, "S6: exactly one uninstall log line")
    ck("verdict=UNINSTALL" in lg, "S6: verdict=UNINSTALL")
    ck("when=install" not in lg and "verdict=HOOKED" not in lg, "S6: it never installed a hook")
    ck("restore=ok" in lg, "S6: the report is ok", tok(b, "restore") or "?")
    ck(tok(b, "rbad") == "0", "S6: no mismatch in the leftover restore", tok(b, "rbad") or "?")
    rep = site_report(b)
    ck(len(rep) >= 6, "S6: the report names every known site", str(len(rep)))
    ck(tok(b, "osd") == "1/1", "S6: the OSD plane is back (and reported)", tok(b, "osd") or "?")
    ck("lutrb=" in lg, "S6: the LUT mode is in the report")
    ck(b.u32(LUT) == ORIG[LUT], "S6: the LUT BL is back")
    ck("site=0403F31E:FB37F7FF/FB37F7FF" in lg, "S6: the LUT site line is want==got")

    # a clean camera: nothing to restore, nothing to write, still ok
    c = ExitMachine(blob, cfg_of(UNINSTALL=1))
    c.uc.mem_write(T.KEYBLK, struct.pack("<I", 0))
    c.start_audit()
    c.entry()
    fw = [w for w in c.outside_payload() if w[0] < 0x06200000]
    ck(c.error is None, "S6: a clean uninstall boots")
    ck(fw == [], "S6: a clean camera gets no firmware write at all", str(fw[:4]))
    ck("restore=ok" in c.logtext(), "S6: a clean camera is reported ok")
    ck("rbad=0" in c.logtext(), "S6: nothing is claimed missing")

    # a foreign word: never written over, reported FAIL
    d = ExitMachine(blob, cfg_of(UNINSTALL=1))
    d.uc.mem_write(T.KEYBLK, struct.pack("<I", 0))
    d.uc.mem_write(FUNNEL, struct.pack("<I", 0x12345678))
    d.entry()
    ck(d.u32(FUNNEL) == 0x12345678, "S6: a foreign funnel word is left untouched")
    ck("restore=FAIL" in d.logtext(), "S6: and the report says FAIL")


# ===========================================================================
def s7_row(blob):
    print("\nS7 the exit row is the LAST row of the LAST page")
    m0 = boot(blob, cfg_of())                                     # REAL=0 -> last page 8
    ck(call(m0, "v11_page_rows", 8) == 4, "S7: REAL=0 page 8 has 3 rows + the exit row")
    ck(call(m0, "v11_page_rows", 0) == 4, "S7: page 0 still has its 4 rows")
    ck(call(m0, "v11_page_is_exit_row", 8, 3) == 1, "S7: REAL=0 (8,3) is the exit row")
    ck(call(m0, "v11_page_is_exit_row", 8, 2) == 0, "S7: the row above it is not")
    ck(call(m0, "v11_page_is_exit_row", 0, 3) == 0, "S7: the same row index on page 0 is not")
    lab = cstr(m0, call(m0, "v11_page_row_label", 8, 3))
    ck(lab == "Exit NOVA", "S7: the label is 'Exit NOVA'", lab)

    m1 = boot(blob, cfg_of(**ALL))                                # REAL=1 -> last page 12 (Camera3)
    ck(call(m1, "v11_page_rows", 12) == 22, "S7: REAL=1 page 12 has 21 rows + the exit row")
    ck(call(m1, "v11_page_is_exit_row", 12, 21) == 1, "S7: REAL=1 (12,21) is the exit row")
    ck(call(m1, "v11_page_is_exit_row", 12, 20) == 0, "S7: (12,20) is not")
    ck(call(m1, "v11_page_rows", 11) == 32, "S7: camera page 2 keeps its 32 rows")
    lab1 = cstr(m1, call(m1, "v11_page_row_label", 12, 21))
    ck(lab1 == "Exit NOVA", "S7: the REAL=1 exit row has the same label", lab1)
    ck(call(m1, "v11_page_row_choices", 12, 21) == 0, "S7: the exit row has no value list")
    ck(call(m1, "v11_page_row_current", 12, 21) == 0xFFFFFFFF, "S7: it has no current value")


def main():
    global SYMS
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv22.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    SYMS = load_nm(Path(a.nm))
    ck(blob[:4] == b"GXLD", "the card image is a GXLD payload")
    ck("nova_release_run" in SYMS and "nova_wd_tick" in SYMS, "the test symbols are present")

    s1_menu_exit(blob)
    s2_fn2(blob)
    s3_cardgone(blob)
    s4_hard(blob)
    s5_idempotent(blob)
    s6_uninstall(blob)
    s7_row(blob)

    print("\nSUMMARY assertions=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d assertions: four triggers, one release path, read-back report, watchdog, "
          "uninstall, and the one-way release." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
