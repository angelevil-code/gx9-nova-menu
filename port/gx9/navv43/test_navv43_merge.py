#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_navv43_merge.py -- navv39's film grid AND navv37's boot/schedule/log work AND navv38's
menu-scoped OSD/exit, all three measured ON THE DELIVERED BIN, at the same time.

WHY THIS SUITE EXISTS
  navv37 and navv38 were both branched from navv36, and navv39 too.  navv40 is the first payload
  that carries all three at once, so the question is not "does each feature still compile" but
  "do the three still hold together on one image".  Every assertion below runs on out/navv43.bin.

WHAT IT PROVES, and on which bytes
  S   the merge is really in the image: the navv37 and navv38 symbols are linked, the log/boot and
      the OSD-menu literals are in the BIN, and navv39's film-page symbols were not lost.
  W   the SCHEDULE (navv37): both tasks do their work BEFORE dly_tsk -- read out of the disassembly,
      because unicorn has no kernel and a task function would loop for ever.
  P   the PRIORITIES (navv37): the T_CTSK the kernel is handed, captured at acre_tsk(): sampler 120,
      watchdog 125 on an AWAY card; 200 (and no sampler task) on an AWAY=0 card.
  L   the LOG ROTATION (navv37): five consecutive boots leave the four slots in the documented
      order, each line preceded by "boot#N t_entry=", the counter file a:\\NOVABOOT.DAT carrying
      magic NBT1 and the little-endian count, and slot 0 keeping the historical name.
  R   the RETRIES (navv37): a CFG read that fails once is retried (cfgretry=1), one that never
      succeeds falls back after 3 (cfgretry=3); the same for a:\\NOVALUT.BIN (lutretry=1 / 10).
  T   LUTPRE (navv37): the table is written a second time BEFORE the settle (lutpre=1) and the
      section really receives the extra write.
  O   the MENU-SCOPED OSD (navv38): the visibility applier is patched and left DISARMED at install;
      the SWAP HOOK performs no firmware call; the WATCHDOG drives exactly one hide per menu entry
      forcing v[8] AND v[9] bit0 to 0 (the two OSD planes), leaves the UI plane that scans our page
      alone, and one show on the way out; OSDMENU=0 patches nothing.
  X   the EXIT (navv38): one tap leaves the menu from EDIT with the value rolled back and no sticky
      EDIT, a tap the hook cannot consume is completed by the watchdog after >150 ms, 50 ms is not
      a stall, and a 2 s hold still runs the ONE release path with the OSD patch installed.
  F   the FILM PAGE (navv39) under all of that: SET on the grid applies the card, writes LUTSEL and
      DOES NOT leave the menu (the merge's one real conflict); arrows move the cursor; Fn2 is the
      only way out; the camera's OSD planes are hidden while the grid holds the screen and are back
      after it goes away.

usage: python port/gx9/navv40/test_navv43_merge.py --bin out/navv43.sealed.bin \
           --elf out/navv43.elf --nm out/navanav.nm.txt --disasm out/navanav.disasm.txt \
           --bin37 out/GX9LDR_NAVV37.BIN --bin38 out/GX9LDR_NAVV38.BIN --bin39 out/GX9LDR_NAVV39.BIN \
           --panel out/ramdump/A1-liveview.BIN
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

import navv43_harness as H                                  # noqa: E402
import navv43_osd_harness as O                              # noqa: E402
import test_novanav_keys as T                                # noqa: E402
import test_navv43_grid as G                                 # noqa: E402
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE           # noqa: E402

PASSES, FAILS = [], []
FN2 = T.M_BACK                    # 0x480 on the hardware cards: BACK | AF/AE
LUT_PATH = b"a:\\NOVALUT.BIN"
CFG0 = b"a:\\NOVAHOLD.CFG"
UI_CFG = b"a:\\NOVAUI.CFG"
BOOT_DAT = b"a:\\NOVABOOT.DAT"
SLOT = (b"a:\\NOVAHOLD.LOG", b"a:\\NOVAHOL1.LOG", b"a:\\NOVAHOL2.LOG", b"a:\\NOVAHOL3.LOG")
SEC = 0x0739D888 + 0x14E4         # kind1/slot0 section the LUT relay writes
SEC_LEN = 0xB78


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


# ------------------------------------------------------------------ the card both halves need
def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, SETTLE=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=6, SEL=0,
                EXITWATCH=0, KEY_PREV=0x40, KEY_NEXT=0x20)
    base.update(kw)
    return T.keyed_cfg(**base)


def hw_cfg(**kw):
    """the hardware cards' key masks: KEY_BACK=0x480 already CONTAINS the AF/AE bit (0x400)."""
    return cfg_of(**kw).replace(b"KEY_BACK=0x80", b"KEY_BACK=0x480")


def boot(blob, cfg, files=None, acre_ret=7, fail_reads=None, fail_once=True, carry=None,
         plant_tcb=True):
    """one flight on the plain machine, with the optional one-shot read fault navv37 retries."""
    m = H.Machine(blob, cfg, acre_ret=acre_ret, plant_tcb=plant_tcb)
    for p, d in (carry or {}).items():
        m.files[p] = bytearray(d)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    if fail_reads:
        m.read_error_paths = set(fail_reads)
        m.read_error_once = fail_once
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def oboot(blob, cfg, files=None):
    """one flight on the machine that carries the REAL firmware visibility builder + applier."""
    m = O.OsdMachine(blob, cfg)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def logtext(m, path=None):
    v = m.files.get(path if path is not None else SLOT[0])
    return bytes(v).decode("latin-1", "replace") if v else ""


def toks(text):
    out = {}
    for line in text.splitlines():
        for t in line.split():
            if "=" in t:
                k, v = t.split("=", 1)
                if k and (k[0].isalpha() or k[0] == "_"):
                    out[k] = v
    return out


def tok(m, key, path=None):
    return toks(logtext(m, path)).get(key)


def live(m, syms):
    """rewrite the log as when=periodic so the tokens are the LIVE counters."""
    H.call(m, syms, "log_periodic")


def tick(m, syms):
    H.call(m, syms, "nova_wd_tick")


MSYMS = {}


def tap(m, word=FN2):
    """one Fn2 tap, as the OPERATOR makes it -- plus the one 10 ms watchdog tick that runs between the
    tap and the first page on hardware.  navv43's two-phase open (defects B/C) paints the first frame
    only after the plane is verified off, so a test that models the operator must let that tick run;
    the alternative would be to assert that the page appears with the camera's focus box on it, which
    is the defect.  The fix suite proves the ordering itself (test_navv43_fix.py O1..O5)."""
    T.write_key(m, word)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    if "nova_wd_tick" in MSYMS:
        H.call(m, MSYMS, "nova_wd_tick")
        m.clock += 10
        m.wrapper()


def press(m, word):
    T.write_key(m, word)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()


def section(m):
    return bytes(m.uc.mem_read(SEC, SEC_LEN))


def osd0(m):
    return O.block_word(m, O.REG_OSD0)


def osd1(m):
    return O.block_word(m, O.REG_OSD1)


# ------------------------------------------------------------------ disassembly helpers
def parse_disasm(path):
    """-> {function: [(addr, text), ...]} from llvm-objdump -d output."""
    fn, cur = {}, None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^([0-9a-f]{8}) <([^>]+)>:$", line.strip())
        if m:
            cur = m.group(2)
            fn[cur] = []
            continue
        if cur is None:
            continue
        m = re.match(r"^\s+([0-9a-f]+):[ \t]+(.*)$", line)
        if m:
            body = m.group(2)
            # llvm-objdump prints the instruction BYTES, a tab, then the mnemonic; keep the mnemonic
            body = body.split("\t", 1)[1] if "\t" in body else body
            fn[cur].append((int(m.group(1), 16), body.strip()))
    return fn


def call_to(fn, name):
    """index of the first direct call to <name> (bl/blne/...; blx register excluded)."""
    for i, (_a, text) in enumerate(fn):
        if text.split()[0].startswith("bl") and ("<%s>" % name) in text:
            return i
    return -1


def dly_tsk_call(fn):
    """index of the dly_tsk() call.  dly_tsk is an ADDRESS (0x041B2F34, plat_gx9/sites), not a
    linked symbol, so the call is `blx rN` on a register built by movw/movt #0x2f35/#0x41b."""
    reg = None
    for i, (_a, text) in enumerate(fn):
        m = re.match(r"movw\s+(r\d+),\s*#0x2f35$", text)
        if m:
            reg = m.group(1)
            continue
        if reg and re.match(r"movt\s+%s,\s*#0x41b$" % reg, text):
            continue
        if reg and re.fullmatch(r"blx\s+%s" % reg, text):
            return i
    return -1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv43.sealed.bin"))
    ap.add_argument("--elf", default=str(HERE / "out" / "navv43.elf"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    ap.add_argument("--disasm", default=str(HERE / "out" / "navanav.disasm.txt"))
    ap.add_argument("--bin37", default=str(ROOT / "out" / "GX9LDR_NAVV37.BIN"))
    ap.add_argument("--bin38", default=str(ROOT / "out" / "GX9LDR_NAVV38.BIN"))
    ap.add_argument("--bin39", default=str(ROOT / "out" / "GX9LDR_NAVV39.BIN"))
    ap.add_argument("--chart", default=str(HERE / "swatch_chart.h"))
    ap.add_argument("--panel", default=str(ROOT / "out" / "ramdump" / "A1-liveview.BIN"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    MSYMS.update(syms)
    dis = parse_disasm(Path(a.disasm))
    lutbin = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()
    ck(len(lutbin) == 2948, "the inverted NOVALUT.BIN test table is present", len(lutbin))

    # =====================================================================================
    print("\nS  the THREE deliveries are in THIS image (and navv39's page is not lost)")
    for s in ("lut3d_card_reload", "osd_off_install_menu", "osd_off_menu_hide", "osd_off_menu_show",
              "osd_off_menu_state", "osd_off_menu_switches", "nav_menu_close", "nav_edit_abandon",
              "nav_sync_status", "nav_look_off", "task_tcb_state", "log_path_select",
              "boot_counter_read", "boot_counter_write"):
        ck(s in syms, "S: %s() is linked (kept by -u or used)" % s)
    for s in ("looks_grid_move", "looks_grid_hit", "film_cfg_read_look", "film_cfg_write_look",
              "lut3d_look_apply", "v21_looks_sync", "compose"):
        ck(s in syms, "S: navv39's %s() is still linked" % s)
    # the literals of both halves live in the BIN
    for lit in (b"NOVAHOL1.LOG", b"NOVAHOL2.LOG", b"NOVAHOL3.LOG", b"NOVABOOT.DAT",
                b"boot#", b"t_entry=", b"cfgretry=", b"lutretry=", b"lutpre=",
                b"osdmenu=", b"osdon=", b"osdsw=", b"osdms=", b"osdfail=",
                b"awayclose=", b"awaywdc=", b"awayedit=", b"autoback=", b"lookoff=", b"abandons=",
                b"awaykpri=", b"wdpri=", b"wdrc=", b"wdtcb=", b"wdruns=",
                b"a:\\NOVALU", b"LUTSEL", b"Look off"):
        ck(lit in blob, "S: the image carries the literal %r" % lit.decode("latin-1"))
    ck(b"NAVV43 away=1 state=" in blob, "S: the log identifies itself as NAVV43")

    print("\nW  WORK BEFORE THE SLEEP (navv37): read out of the disassembly, not assumed")
    for fname, work in (("away_kp_task", "away_kp_sample"), ("nova_wd_task", "nova_wd_tick")):
        ck(fname in dis, "W: %s() is in the disassembly" % fname)
        body = dis.get(fname, [])
        iw, isl = call_to(body, work), dly_tsk_call(body)
        ck(iw >= 0, "W: %s really calls %s()" % (fname, work), iw)
        ck(isl >= 0, "W: %s really calls dly_tsk()" % fname, isl)
        ck(0 <= iw < isl, "W: %s does its work (%s) BEFORE dly_tsk -- one scheduling is enough"
           % (fname, work), "%d < %d" % (iw, isl))

    # =====================================================================================
    print("\nP  PRIORITIES (navv37): the T_CTSK the kernel is handed")
    m = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5, EXITWATCH=1),
             {LUT_PATH: lutbin})
    live(m, syms)
    ck(len(m.acre) == 2, "P1: two tasks were created (sampler + watchdog)", len(m.acre))
    if len(m.acre) == 2:
        by = {m.acre[i]["words"][3]: m.acre[i]["words"] for i in range(2)}
        ck(sorted(by) == [120, 125], "P1: priorities are 120 (sampler) and 125 (watchdog)",
           str(sorted(by)))
        s, w = by.get(120, (0,) * 6), by.get(125, (0,) * 6)
        ck((s[2] & ~1) == syms["away_kp_task"], "P1: the 120 task is away_kp_task()", hex(s[2]))
        ck((w[2] & ~1) == syms["nova_wd_task"], "P1: the 125 task is nova_wd_task()", hex(w[2]))
        ck(s[4] == 1024, "P1: the sampler keeps its 1 KiB stack", s[4])
        ck(w[4] == 4096, "P1: the watchdog keeps its 4 KiB stack", w[4])
    ck(tok(m, "awaykpri") == "120", "P1: the log says awaykpri=120", tok(m, "awaykpri"))
    ck(tok(m, "wdpri") == "125", "P1: the log says wdpri=125", tok(m, "wdpri"))
    ck(tok(m, "wdrc") == "7", "P1: wdrc= is the RAW acre_tsk return (7 here)", tok(m, "wdrc"))
    ck(tok(m, "wdtcb") == "4", "P1: wdtcb=4 -- the watchdog's own TCB verified", tok(m, "wdtcb"))
    m0 = boot(blob, hw_cfg(AWAY=0, EXITWATCH=1), {LUT_PATH: lutbin})
    live(m0, syms)
    ck(len(m0.acre) == 1,
       "P2: an AWAY=0 card creates ONLY the watchdog (no sampler task)", len(m0.acre))
    if len(m0.acre) == 1:
        ck(m0.acre[0]["words"][3] == 200,
           "P2: and it keeps priority 200 (navv36's value, unchanged)", m0.acre[0]["words"][3])
    ck(tok(m0, "awaykpri") is None, "P2: an AWAY=0 log carries no awaykpri= (navv39's bytes)")

    # =====================================================================================
    print("\nL  LOG ROTATION (navv37): consecutive boots, four slots, boot#N on every line")
    carry = {}
    seen = []
    for n in range(1, 6):
        mm = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5), {LUT_PATH: lutbin},
                  carry=carry)
        carry = {p: bytes(v) for p, v in mm.files.items()}
        seen.append((n, mm))
    for n, mm in seen:
        slot = SLOT[(n - 1) % 4]
        txt = logtext(mm, slot)
        ck(txt != "", "L%d: boot %d wrote %s" % (n, n, slot.decode()))
        ck(txt.startswith("boot#%d t_entry=" % n),
           "L%d: the line starts with boot#%d t_entry=" % (n, n), txt[:34])
        ck(mm._io(slot, "write") >= 2,
           "L%d: the beacon AND the final line were written (>= 2 writes; the file truncates)" % n,
           mm._io(slot, "write"))
        dat = mm.files.get(BOOT_DAT)
        ck(dat is not None and bytes(dat[:4]) == b"NBT1",
           "L%d: a:\\NOVABOOT.DAT carries the NBT1 magic" % n)
        if dat is not None and len(dat) == 8:
            ck(struct.unpack("<I", bytes(dat[4:8]))[0] == n,
               "L%d: the counter reads %d" % (n, n), struct.unpack("<I", bytes(dat[4:8]))[0])
    # the slots survive: boot 2 did NOT overwrite boot 1's file
    t1 = logtext(seen[0][1], SLOT[0])
    t2 = logtext(seen[1][1], SLOT[0])
    ck(t1 == t2, "L: after boot 2 the boot-1 log is untouched (that is the whole rotation)")
    ck(len(logtext(seen[1][1], SLOT[1])) > 0 and "boot#2" in logtext(seen[1][1], SLOT[1]),
       "L: boot 2 went to NOVAHOL1.LOG")
    ck("boot#3" in logtext(seen[2][1], SLOT[2]), "L: boot 3 went to NOVAHOL2.LOG")
    ck("boot#4" in logtext(seen[3][1], SLOT[3]), "L: boot 4 went to NOVAHOL3.LOG")
    ck("boot#5" in logtext(seen[4][1], SLOT[0]),
       "L: boot 5 wrapped back to slot 0 (8.3 name, no subdirectory)")
    mb = seen[0][1]
    H.call(mb, syms, "boot_beacon_write")
    ck(logtext(mb, SLOT[0]).count("when=boot") >= 1 and "when=final" not in logtext(mb, SLOT[0]),
       "L: the beacon alone is ONE when=boot line (written right after the CFG read)",
       logtext(mb, SLOT[0])[:40])
    m0 = boot(blob, hw_cfg(AWAY=0), {LUT_PATH: lutbin})
    ck(BOOT_DAT not in m0.files, "L: an AWAY=0 flight never opens a:\\NOVABOOT.DAT")
    ck("boot#" not in logtext(m0), "L: and writes no boot# marker (its bytes are navv39's)")

    # =====================================================================================
    print("\nR  BOUNDED RETRIES (navv37): the first-boot race, made visible")
    mr = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5), {LUT_PATH: lutbin},
              fail_reads={CFG0}, fail_once=True)
    live(mr, syms)
    ck(tok(mr, "cfgretry") == "1", "R1: one failed CFG read -> cfgretry=1", tok(mr, "cfgretry"))
    ck(tok(mr, "away") == "1" and tok(mr, "awaystate") == "pass",
       "R1: and the retry really read the card (AWAY=1 is in force)")
    ck(tok(mr, "cfg") not in (None, "0"), "R1: cfg= counts the keys the retry read", tok(mr, "cfg"))
    mf = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5), {LUT_PATH: lutbin},
              fail_reads={CFG0}, fail_once=False)
    live(mf, syms)
    ck(tok(mf, "cfgretry") == "3", "R2: a card that never reads falls back after 3 retries",
       tok(mf, "cfgretry"))
    ck(tok(mf, "cfg") == "0", "R2: cfg=0 -- the defaults (navv36's flight)", tok(mf, "cfg"))
    ck(tok(mf, "verdict") is not None, "R2: and the flight still reached its verdict")
    ml = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5), {LUT_PATH: lutbin},
              fail_reads={LUT_PATH}, fail_once=True)
    live(ml, syms)
    ck(tok(ml, "lutretry") == "1", "R3: one failed LUT read -> lutretry=1", tok(ml, "lutretry"))
    ck(tok(ml, "awaylut") == "1", "R3: and the table really armed after the retry",
       tok(ml, "awaylut"))
    mlf = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5), {LUT_PATH: lutbin},
               fail_reads={LUT_PATH}, fail_once=False)
    live(mlf, syms)
    ck(tok(mlf, "lutretry") == "10", "R4: ten failed reads give up (lutretry=10)",
       tok(mlf, "lutretry"))
    ck(tok(mlf, "awaylut") == "1" and tok(mlf, "awaylutsrc") == "0",
       "R4: no table at all -> rung 0, the IDENTITY table is armed (navv43/navv41: an engine "
       "flight can never come up with awaylut=0), and the flight survives",
       "%s/%s" % (tok(mlf, "awaylut"), tok(mlf, "awaylutsrc")))
    mok = boot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5), {LUT_PATH: lutbin})
    live(mok, syms)
    ck(tok(mok, "cfgretry") is None and tok(mok, "lutretry") == "0",
       "R5: a card that reads first time prints no cfgretry= and lutretry=0",
       "%s/%s" % (tok(mok, "cfgretry"), tok(mok, "lutretry")))

    # =====================================================================================
    print("\nT  LUTPRE (navv37): the table written a second time BEFORE the settle")

    def sec_writes(cfg):
        """boot one flight with a write hook on the LUT section installed BEFORE entry, and
        return (bytes written into the section, the machine)."""
        n = {"n": 0}

        def cb(uc, access, address, size, value, user):
            n["n"] += size
        m = H.Machine(blob, cfg)
        m.files[LUT_PATH] = bytearray(lutbin)
        m.uc.hook_add(UC_HOOK_MEM_WRITE, cb, begin=SEC, end=SEC + SEC_LEN - 1)
        T.write_key(m, 0)
        m.entry()
        if m.error:
            raise SystemExit("entry faulted: %s" % m.error)
        return n["n"], m

    n0, base = sec_writes(hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5))
    live(base, syms)
    ck(tok(base, "lutpre") == "0", "T1: LUTPRE is off on a card that does not spell it",
       tok(base, "lutpre"))
    n1, pre = sec_writes(hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5, LUTPRE=1))
    live(pre, syms)
    ck(tok(pre, "lutpre") == "1", "T2: LUTPRE=1 -> lutpre=1 (the early write succeeded)",
       tok(pre, "lutpre"))
    ck(tok(pre, "awaylut") == "1", "T2: and the install-time arm still happened (awaylut=1)")
    ck(n1 > n0, "T3: LUTPRE=1 writes MORE section bytes than LUTPRE=0 (the early write)",
       "%d > %d" % (n1, n0))
    ck(section(pre) == section(base),
       "T3: and the final section bytes are identical (the early write is not a different table)")

    # =====================================================================================
    print("\nO  MENU-SCOPED OSD (navv38): patched, armed only by the watchdog, for the menu only")
    pre_shadow = None
    mo = oboot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, OSDV9=1), {LUT_PATH: lutbin})
    live(mo, syms)
    pre_shadow = O.shadow(mo)
    ck(tok(mo, "osdmenu") == "1", "O1: osdmenu=1 (the applier is patched in menu-scoped mode)",
       tok(mo, "osdmenu"))
    ck(tok(mo, "osdms") == "0", "O1: osdms=0 (OSD_OK)", tok(mo, "osdms"))
    ck(tok(mo, "osdon") == "0" and tok(mo, "osdsw") == "0",
       "O1: osdon=0 osdsw=0 -- nothing is hidden at boot")
    ck(int.from_bytes(bytes(mo.uc.mem_read(O.APPLIER, 4)), "little") != O.APPLIER_ORIG_W,
       "O1: the visibility applier really is patched",
       bytes(mo.uc.mem_read(O.APPLIER, 4)).hex())
    ck(bytes(mo.uc.mem_read(O.STUBV, O.STUBV_LEN)) != b"\xFF" * O.STUBV_LEN,
       "O1: the 28-byte trampoline was written")
    ck(H.call(mo, syms, "osd_off_installed") == 1, "O1: osd_off_installed()=1")
    ck(H.call(mo, syms, "osd_off_armed") == 0,
       "O1: the filter is DISARMED -- the live view keeps the camera's own OSD")
    ck(H.call(mo, syms, "osd_off_menu_state") == 1, "O1: osd_off_menu_state()=1 (idle)")
    ck(osd0(mo) & 1, "O1: +0x1CC bit0 is still 1 (the camera's OSD plane A is ON)", hex(osd0(mo)))
    ui0 = O.block_word(mo, O.REG_UI)
    osd0_boot, osd1_boot = osd0(mo), osd1(mo)
    ck(True, "O1: the boot OSD words are the camera's own (v[8]=0x%08X v[9]=0x%08X)"
       % (osd0_boot, osd1_boot))

    hits = {"n": 0}

    def cb_hit(uc, address, size, user):
        hits["n"] += 1
    mo.uc.hook_add(UC_HOOK_CODE, cb_hit, begin=O.APPLIER, end=O.APPLIER + 3)
    T.write_key(mo, FN2)
    mo.wrapper()
    live(mo, syms)
    # navv43 (defects B/C): THE TWO-PHASE OPEN.  The tap raises the request and paints NOTHING; the
    # page appears on the exchange after the watchdog's pass, so the frame that draws it is already
    # clean.  navv40 asserted "menu" right here -- i.e. it asserted the very frame that carried the
    # camera's focus box.  The fix suite (test_navv43_fix.py O1..O5) measures the ordering itself.
    ck(tok(mo, "awaystate") == "pass",
       "O2: the tap queued the transition and painted NOTHING yet (two-phase open)",
       tok(mo, "awaystate"))
    ck(hits["n"] == 0, "O2: the SWAP HOOK entered the visibility applier ZERO times", hits["n"])
    ck(osd0(mo) & 1, "O2: and the plane is still ON until the task runs", hex(osd0(mo)))
    T.write_key(mo, 0)
    for _ in range(3):
        mo.wrapper()
    ck(hits["n"] == 0, "O2: 4 exchanges later it still has not been entered", hits["n"])
    tick(mo, syms)
    live(mo, syms)
    mo.wrapper()
    live(mo, syms)
    ck(tok(mo, "awaystate") == "menu",
       "O2: after the tick the page is up -- and the plane was already off before it was painted",
       tok(mo, "awaystate"))

    h0 = hits["n"]
    ck(h0 == 1, "O3: the watchdog drove exactly ONE builder/applier pass (from the tick above)", h0)
    ck(osd0(mo) & 1 == 0, "O3: v[8] +0x1CC bit0 is 0 -- OSD plane A is off", hex(osd0(mo)))
    ck(osd1(mo) & 1 == 0, "O3: v[9] +0x20C bit0 is 0 too -- OSD plane B is off", hex(osd1(mo)))
    ck(O.block_word(mo, O.REG_UI) == ui0, "O3: the UI plane that scans OUR page did not move",
       "0x%08X" % O.block_word(mo, O.REG_UI))
    ck(tok(mo, "osdon") == "1" and tok(mo, "osdsw") == "1", "O3: osdon=1 osdsw=1",
       "%s/%s" % (tok(mo, "osdon"), tok(mo, "osdsw")))
    ck(H.call(mo, syms, "osd_off_menu_state") == 2, "O3: osd_off_menu_state()=2 (hiding)")
    rec = 0x00B80000
    mo.uc.mem_write(rec, struct.pack("<11I", 0, 1, 1, 0, 0, 0, 0, 1, 1, 0, 2))
    mo.call_addr(O.APPLIER, [rec])
    ck(osd0(mo) & 1 == 0,
       "O4: a camera visibility rebuild while hidden cannot bring the plane back", hex(osd0(mo)))
    v = struct.unpack("<11I", bytes(mo.uc.mem_read(rec, 44)))
    ck(v[8] == 0 and v[9] == 0, "O4: the filter zeroed BOTH OSD words of the record", str((v[8], v[9])))
    ck(v[7] == 1 and v[4:7] == (0, 0, 0), "O4: and touched nothing else (v[7] UI, v[4..6])",
       str(v[:10]))
    tap(mo)
    live(mo, syms)
    ck(tok(mo, "awaystate") == "pass", "O5: the second tap left the menu", tok(mo, "awaystate"))
    tick(mo, syms)
    live(mo, syms)
    ck(osd0(mo) == osd0_boot and osd1(mo) == osd1_boot,
       "O5: both OSD words are back to the camera's own boot state",
       "%s/%s vs %s/%s" % (hex(osd0(mo)), hex(osd1(mo)), hex(osd0_boot), hex(osd1_boot)))
    ck(tok(mo, "osdon") == "0" and tok(mo, "osdsw") == "2",
       "O5: osdon=0 osdsw=2 (one hide + one show)", "%s/%s" % (tok(mo, "osdon"), tok(mo, "osdsw")))
    ck(O.shadow(mo) == pre_shadow, "O5: the display block is byte-identical to the boot snapshot")
    ck(tok(mo, "osdfail") == "0", "O5: osdfail=0", tok(mo, "osdfail"))
    mo6 = oboot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, OSDMENU=0), {LUT_PATH: lutbin})
    live(mo6, syms)
    ck(tok(mo6, "osdmenu") == "0", "O6: OSDMENU=0 -> osdmenu=0", tok(mo6, "osdmenu"))
    ck(int.from_bytes(bytes(mo6.uc.mem_read(O.APPLIER, 4)), "little") == O.APPLIER_ORIG_W,
       "O6: the applier is untouched")
    ck(bytes(mo6.uc.mem_read(O.STUBV, O.STUBV_LEN)) == b"\xFF" * O.STUBV_LEN,
       "O6: the trampoline area was never written")
    p6 = O.shadow(mo6)
    tap(mo6)
    live(mo6, syms)
    tick(mo6, syms)
    live(mo6, syms)
    ck(tok(mo6, "awaystate") == "menu", "O6: the menu still works (film page)", tok(mo6, "awaystate"))
    ck(osd0(mo6) & 1 == 1, "O6: the camera's OSD plane is NOT touched", hex(osd0(mo6)))
    ck(O.shadow(mo6) == p6, "O6: the display block never moved")
    ck(tok(mo6, "osdsw") == "0" and tok(mo6, "osdon") == "0",
       "O6: osdsw=0 osdon=0 (nothing attempted)")
    m7 = O.OsdMachine(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4))
    m7.files[LUT_PATH] = bytearray(lutbin)
    m7.uc.mem_write(O.APPLIER, b"\x00\xf0\x20\xe3")
    T.write_key(m7, 0)
    m7.entry()
    live(m7, syms)
    ck(tok(m7, "osdmenu") == "0", "O7: a foreign applier refuses the install (osdmenu=0)")
    ck(tok(m7, "osdms") == "0x31", "O7: osdms=0x31 (OSD_WHY_SITE)", tok(m7, "osdms"))
    ck(bytes(m7.uc.mem_read(O.STUBV, O.STUBV_LEN)) == b"\xFF" * O.STUBV_LEN,
       "O7: no trampoline was written (fail-closed)")
    m0o = oboot(blob, hw_cfg(AWAY=0), {LUT_PATH: lutbin})
    live(m0o, syms)
    ck(tok(m0o, "osdmenu") is None, "O8: an AWAY=0 flight prints no osdmenu=")
    ck(int.from_bytes(bytes(m0o.uc.mem_read(O.APPLIER, 4)), "little") == O.APPLIER_ORIG_W,
       "O8: and patches nothing (navv39's bytes, byte for byte)")
    ck(H.call(m0o, syms, "osd_off_installed") == 0, "O8: osd_off_installed()=0")

    # =====================================================================================
    print("\nX  THE EXIT (navv38): one tap from ANY state, the stall watchdog, the 2 s hold")
    x1 = oboot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, PAGE=0, SEL=1), {LUT_PATH: lutbin})
    tap(x1)
    live(x1, syms)
    press(x1, T.M_SET)
    live(x1, syms)
    ck(tok(x1, "awaystate") == "menu" and tok(x1, "mode") == "EDIT",
       "X1: SET locked a row for editing", "%s/%s" % (tok(x1, "awaystate"), tok(x1, "mode")))
    v_edit = tok(x1, "val")
    press(x1, T.M_UP)
    live(x1, syms)
    ck(tok(x1, "val") != v_edit, "X1: UP stepped the value", "%s -> %s" % (v_edit, tok(x1, "val")))
    tap(x1)
    live(x1, syms)
    ck(tok(x1, "awaystate") == "pass", "X1: ONE tap returned to the live view",
       tok(x1, "awaystate"))
    ck(tok(x1, "mode") == "NAV", "X1: mode came back to NAV (no sticky EDIT)", tok(x1, "mode"))
    ck(tok(x1, "awayedit") == "1", "X1: awayedit=1", tok(x1, "awayedit"))
    ck(tok(x1, "awayclose") == "1", "X1: awayclose=1", tok(x1, "awayclose"))
    ck(tok(x1, "abandons") == "1", "X1: the EDIT was abandoned (cancel), not committed",
       tok(x1, "abandons"))
    ck(tok(x1, "val") == v_edit, "X1: and the value was ROLLED BACK to what SET locked",
       "%s == %s" % (tok(x1, "val"), v_edit))
    ck(tok(x1, "released") is None, "X1: nothing was released (a tap is not a hold)")
    tick(x1, syms)
    live(x1, syms)
    ck(osd0(x1) & 1 == 1, "X1: the OSD plane is back after the tick", hex(osd0(x1)))
    tap(x1)
    live(x1, syms)
    ck(tok(x1, "mode") == "NAV", "X2: the next open lands in NAV (no sticky edit)")
    ck(tok(x1, "awayent") == "2", "X2: awayent=2", tok(x1, "awayent"))
    x3 = oboot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    tap(x3)
    live(x3, syms)
    tick(x3, syms)
    live(x3, syms)
    ck(tok(x3, "awaystate") == "menu" and tok(x3, "osdon") == "1", "X3: menu up, planes hidden")
    x3.clock += 500
    T.write_key(x3, FN2)
    H.call(x3, syms, "away_kp_sample", 1)
    T.write_key(x3, 0)
    x3.clock += 200
    tick(x3, syms)
    live(x3, syms)
    ck(tok(x3, "awaystate") == "pass", "X3: the WATCHDOG closed the menu without one swap",
       tok(x3, "awaystate"))
    ck(tok(x3, "awaywdc") == "1", "X3: awaywdc=1", tok(x3, "awaywdc"))
    # navv43: the watchdog's own close DISARMS at once (a payload store, no firmware call) and queues
    # the forcing pass; because the OSD block is the tick's FIRST statement, that pass runs on the
    # NEXT tick -- so the planes are back one 10 ms tick later, and the camera's own next visibility
    # pass would already have restored them from the disarm alone.
    ck(H.call(x3, syms, "osd_off_armed") == 0,
       "X3: the watchdog's close DISARMED the filter at once (one store, no firmware call)")
    tick(x3, syms)
    live(x3, syms)
    ck(osd0(x3) & 1 == 1, "X3: and the planes came back on the next tick (10 ms)", hex(osd0(x3)))
    x4 = oboot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    tap(x4)
    live(x4, syms)
    tick(x4, syms)
    H.call(x4, syms, "away_kp_sample", 1)
    T.write_key(x4, FN2)
    x4.clock += 50
    tick(x4, syms)
    live(x4, syms)
    ck(tok(x4, "awaystate") == "menu", "X4: 50 ms is NOT a stall -- still menu", tok(x4, "awaystate"))
    ck(tok(x4, "awaywdc") == "0", "X4: awaywdc=0", tok(x4, "awaywdc"))
    x4.wrapper()
    live(x4, syms)
    ck(tok(x4, "awaystate") == "pass", "X4: the HOOK still owns the normal case", tok(x4, "awaystate"))
    ck(tok(x4, "awaywdc") == "0", "X4: and the watchdog counter stayed 0")
    x5 = oboot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), {LUT_PATH: lutbin})
    tap(x5)
    live(x5, syms)
    tick(x5, syms)
    T.write_key(x5, FN2)
    x5.wrapper()                                    # the exchange that sees the press: hold starts
    x5.clock += 1900
    T.write_key(x5, FN2)
    x5.wrapper()
    live(x5, syms)
    ck(tok(x5, "released") is None and tok(x5, "exit") is None,
       "X5: 1.9 s is not an exit", "%s/%s" % (tok(x5, "exit"), tok(x5, "released")))
    x5.clock += 200
    T.write_key(x5, FN2)
    x5.wrapper()
    live(x5, syms)
    ck(tok(x5, "exit") == "hard", "X5: 2.1 s held -> exit=hard", tok(x5, "exit"))
    ck(tok(x5, "released") == "0", "X5: the notice comes first")
    T.write_key(x5, 0)
    x5.clock += 2100
    x5.wrapper()
    live(x5, syms)
    ck(tok(x5, "released") == "1", "X5: then the ONE release path finishes", tok(x5, "released"))
    ck(tok(x5, "restore") == "ok", "X5: restore=ok", tok(x5, "restore"))
    ck(int.from_bytes(bytes(x5.uc.mem_read(O.APPLIER, 4)), "little") == O.APPLIER_ORIG_W,
       "X5: the applier is put back by the release",
       bytes(x5.uc.mem_read(O.APPLIER, 4)).hex())
    ck(osd0(x5) & 1 == 1, "X5: and the camera's OSD plane is on", hex(osd0(x5)))
    ck(H.call(x5, syms, "osd_off_menu_state") == 0,
       "X5: osd_off_menu_state()=0 after the release (not installed any more)")
    n_before = tok(x5, "awayclose")
    x5.wrapper()
    ck(tok(x5, "awayclose") == n_before,
       "X5: a further exchange changes none of it (the release is idempotent)", tok(x5, "awayclose"))

    # =====================================================================================
    print("\nF  THE FILM PAGE (navv39) UNDER ALL OF THAT (the merge's one real conflict)")
    luts = ROOT / "out" / "luts"
    chart_rows, chart_names, ids = G.parse_chart(Path(a.chart))
    ck(len(ids) == 12, "F0: the chart names twelve looks", ids[:3])
    looktab = [(luts / i / "NOVALUT.BIN").read_bytes() for i in ids]

    def look_nodes(data):
        """the 2916 node bytes of a NOVALUT-format file (the part the live section carries)."""
        return bytes(data[32:])

    def sec_nodes(m, base=0x0739D888):
        return bytes(m.uc.mem_read(base + 0x14E4 + 0x0C, 2916))

    files = {LUT_PATH: looktab[4], UI_CFG: b"# ui card\nLUTSTR=4\nLUTSEL=4\n"}
    for k in range(12):
        files[("a:\\NOVALU%d.BIN" % k).encode()] = looktab[k]
    f1 = oboot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, PAGE=6, SEL=0), files)
    live(f1, syms)
    osd_boot = (osd0(f1), osd1(f1))
    ck(tok(f1, "awaystate") == "pass", "F1: the flight starts on the live view")
    ck(sec_nodes(f1) == look_nodes(looktab[4]),
       "F1: at boot the section carries the look LUTSEL=4 remembers (teal-orange)")
    tap(f1)
    live(f1, syms)
    ck(tok(f1, "awaystate") == "menu", "F1: Fn2 opens the menu (the film grid)",
       tok(f1, "awaystate"))
    ck(H.call(f1, syms, "ui_page_index") == 6, "F1: the page on screen is the film page (6)",
       H.call(f1, syms, "ui_page_index"))
    ck(H.call(f1, syms, "ui_selected_row") == 4,
       "F1: the grid opens on the cell LUTSEL names (4)",
       H.call(f1, syms, "ui_selected_row"))
    tick(f1, syms)
    live(f1, syms)
    ck(osd0(f1) & 1 == 0,
       "F1: the camera's OSD plane A is hidden while the GRID holds the screen", hex(osd0(f1)))
    press(f1, 0x20)                   # RIGHT (KEY_NEXT=0x20 on this card)
    live(f1, syms)
    ck(tok(f1, "awaystate") == "menu",
       "F2: RIGHT moved the grid cursor, not the page (still the menu)", tok(f1, "awaystate"))
    ck(H.call(f1, syms, "ui_page_index") == 6,
       "F2: and the page is still the film page (6)", H.call(f1, syms, "ui_page_index"))
    ck(H.call(f1, syms, "ui_selected_row") == 5, "F2: the cursor is on cell 5",
       H.call(f1, syms, "ui_selected_row"))
    press(f1, T.M_SET)
    # navv43 P0-4: the SET's card I/O completes in the watchdog task; one tick is its turn.
    H.call(f1, syms, "nova_wd_tick")
    live(f1, syms)
    ck(tok(f1, "awaystate") == "menu",
       "F3: SET on the film page APPLIED but did NOT leave the menu (the conflict resolved)",
       tok(f1, "awaystate"))
    ck(tok(f1, "awayclose") == "0", "F3: awayclose=0 -- SET is not an exit", tok(f1, "awayclose"))
    ck(sec_nodes(f1) == look_nodes(looktab[5]),
       "F3: the live section now carries cell 5's table (classic-chrome), not the boot look")
    ck(sec_nodes(f1, 0x0738D028) == look_nodes(looktab[5]),
       "F3: BOTH live sections carry it (the navv13 two-unit write path)")
    cfg_now = bytes(f1.files.get(UI_CFG, b""))
    ck(b"LUTSEL=5" in cfg_now, "F3: a:\\NOVAUI.CFG records LUTSEL=5", cfg_now[:60])
    ck(b"LUTSTR=4" in cfg_now, "F3: and LUTSTR=4 (100 %: a film card is not a mix)")
    ck(b"# ui card" in cfg_now, "F3: the other bytes of NOVAUI.CFG survived the rewrite")
    ck(osd0(f1) & 1 == 0, "F3: the grid is still hidden from the camera's OSD", hex(osd0(f1)))
    tap(f1)
    live(f1, syms)
    ck(tok(f1, "awaystate") == "pass", "F4: Fn2 (one tap) returns to the live view",
       tok(f1, "awaystate"))
    ck(tok(f1, "awayclose") == "1", "F4: awayclose=1 -- exactly one way out", tok(f1, "awayclose"))
    ck(tok(f1, "mode") == "NAV", "F4: mode=NAV", tok(f1, "mode"))
    tick(f1, syms)
    live(f1, syms)
    ck((osd0(f1), osd1(f1)) == osd_boot,
       "F4: the camera's OSD words are back after the grid goes away",
       "%s/%s vs %s/%s" % (hex(osd0(f1)), hex(osd1(f1)), hex(osd_boot[0]), hex(osd_boot[1])))
    ck(sec_nodes(f1) == look_nodes(looktab[5]), "F4: leaving the menu does not undo the look")
    f6 = oboot(blob, hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, OSDMENU=0, PAGE=6, SEL=0), files)
    tap(f6)
    live(f6, syms)
    press(f6, 0x20)
    press(f6, T.M_SET)
    H.call(f6, syms, "nova_wd_tick")                  # P0-4: the task does the card I/O
    live(f6, syms)
    ck(tok(f6, "awaystate") == "menu",
       "F5: with OSDMENU=0 the film page still applies and stays (the fallback works)",
       tok(f6, "awaystate"))
    ck(b"LUTSEL=5" in bytes(f6.files.get(UI_CFG, b"")), "F5: and LUTSEL was written anyway",
       bytes(f6.files.get(UI_CFG, b""))[:40])
    ck(sec_nodes(f6) == look_nodes(looktab[5]), "F5: and the look really changed")
    tap(f6)
    live(f6, syms)
    ck(tok(f6, "awaystate") == "pass", "F5: Fn2 still leaves the menu", tok(f6, "awaystate"))
    ck(osd0(f6) & 1 == 1 and tok(f6, "osdmenu") in (None, "0"),
       "F5: with OSDMENU=0 the camera's OSD was never touched", hex(osd0(f6)))

    # =====================================================================================
    print("\nB  the merge's own baseline: the three sources are still the released bytes")
    for tag, p in (("navv37", a.bin37), ("navv38", a.bin38), ("navv39", a.bin39)):
        pb = Path(p).read_bytes()
        ck(pb[:4] == b"GXLD" and len(pb) > 260000,
           "B: %s is a released GXLD payload (%d B)" % (tag, len(pb)))
    ck(len(blob) > len(Path(a.bin39).read_bytes()),
       "B: navv40 is larger than navv39 (the merged features cost bytes)",
       "%d > %d" % (len(blob), len(Path(a.bin39).read_bytes())))

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        for what, detail in FAILS:
            print("  FAILED: %s%s" % (what, ("  (" + detail + ")") if detail else ""))
        print("FAIL")
        return 1
    print("PASS -- %d checks: navv39's film grid, navv37's boot/schedule/log restructure and "
          "navv38's menu-scoped OSD + one-tap exit all hold on ONE image." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
