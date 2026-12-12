#!/usr/bin/env python3
r"""test_navv33_combo.py -- the COMBINATION: navv31's Fn2 + navv32's LUT slots on one card.

Every other navv33 suite tests one branch (equiv: AWAY=0 == navv32; vs31: AWAY=1 == navv31;
slots: the eight slots; away: the detector).  This one tests the thing the merge exists for:

    AWAY=1 + LUTSLOT=1   boots on slot 1, grades the live view with that table;
    one Fn2 tap          menu up, the Looks page is already on the slot row;
    SET, DOWN, SET       slot 2 is read, validated, mixed at the rung and written to the section --
                         no reboot, and the relay keeps pushing the NEW table;
    one more tap         back to pass-through: the picture is slot 2's table;
    hold 2 s             the ONE release path, with navv22's notice.

It also pins the two things the merge had to reconcile on the Looks page:

    rows 0/1 follow the SECTION (navv31)    -- so editing the strength cannot switch the LUT off
    row 3 is the slot (navv32)              -- and a switch must not disturb rows 0/1

and the fallback contract on a pass-through card: a slot whose file is missing falls back to
a:\NOVALUT.BIN, says so in the log (lutfallback=1) and on screen, and writes no broken section.

usage: python port/gx9/navv33/test_navv33_combo.py --bin out/navv33.sealed.bin \
           --nm out/navanav.nm.txt
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv33_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
import navv12_harness as P                                  # noqa: E402   (P.press)
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_LR, UC_ARM_REG_SP  # noqa: E402

PASSES, FAILS = [], []
GROUPS = []

LUT_IMG0 = 0x0738D028
LUT_IMG1 = 0x0739D888
SEC_OFF = 0x14E4
NODE_OFF = 0x0C
SIG_OFF = 0xB70
NODES = 729
PACK_BYTES = 2916
LUT_APPLY = 0x0403E990
SITE_A = 0x0403F31E
SITE_A_ORIG = 0xFB37F7FF
SITE_B = 0x0403F7B6
SITE_B_ORIG = 0xB8EBF7FF
SCRATCH = 0x00B00000
BCN_PATH = b"a:\\NAVAWAY.LOG"
MIN_CHECKS = 60


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def group(name):
    GROUPS.append((name, len(PASSES), len(FAILS)))
    print("\n== %s" % name)


def gstat():
    out, prev = [], (0, 0)
    for i, (name, p, f) in enumerate(GROUPS):
        label = GROUPS[i - 1][0] if i else "head"
        out.append("%s %d/%d" % (label, p - prev[0], f - prev[1]))
        prev = (p, f)
    out.append("%s %d/%d" % (GROUPS[-1][0] if GROUPS else "all",
                            len(PASSES) - prev[0], len(FAILS) - prev[1]))
    return "  ".join(out)


# --------------------------------------------------------------------------- tables and files
def identity729() -> bytes:
    out = bytearray(NODES * 3)
    at = 0
    for i in range(9):
        for j in range(9):
            for k in range(9):
                out[at + 0] = min(8 * i, 63)
                out[at + 1] = min(8 * j, 63)
                out[at + 2] = min(8 * k, 63)
                at += 3
    return bytes(out)


def invert729() -> bytes:
    src = identity729()
    out = bytearray(len(src))
    for n in range(NODES):
        out[3 * n + 0] = 63 - src[3 * n + 0]
        out[3 * n + 1] = src[3 * n + 1]
        out[3 * n + 2] = src[3 * n + 2]
    return bytes(out)


def warm729() -> bytes:
    src = identity729()
    out = bytearray(len(src))
    for n in range(NODES):
        out[3 * n + 0] = min(63, src[3 * n + 0] + 2)
        out[3 * n + 1] = max(0, src[3 * n + 1] - 6)
        out[3 * n + 2] = min(63, src[3 * n + 2] + 8)
    return bytes(out)


def lut_file(nodes: bytes) -> bytes:
    hdr = b"NOVALUTBIN"[:0] + b"NVLUTBIN" + struct.pack("<HHIIII", 1, 32, 729, 7, 7, 0x5A5A5A5A)
    return hdr + struct.pack("<I", zlib.crc32(nodes) & 0xFFFFFFFF) + nodes


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, PROBE=0, SETTLE=0, DRAW=1, INTACT=0, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0,
                EXITWATCH=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def boot(blob, files, **kw):
    return H.boot(blob, cfg_of(**kw), files={k: bytes(v) for k, v in files.items()})


# --------------------------------------------------------------------------- machine helpers
def pack_payload(m, syms, table: bytes) -> bytes:
    m.uc.mem_write(SCRATCH, table)
    H.call(m, syms, "lut3d_pack", SCRATCH + 0x8000, SCRATCH)
    return bytes(m.uc.mem_read(SCRATCH + 0x8000, PACK_BYTES))


def strength_pack(m, syms, card_packed: bytes, rung: int) -> bytes:
    m.uc.mem_write(SCRATCH + 0x10000, card_packed)
    H.call(m, syms, "lut3d_unpack", SCRATCH + 0x20000, SCRATCH + 0x10000)
    H.call(m, syms, "lut9_strength", SCRATCH + 0x20000, SCRATCH + 0x30000, rung * 25)
    H.call(m, syms, "lut3d_pack", SCRATCH + 0x40000, SCRATCH + 0x30000)
    return bytes(m.uc.mem_read(SCRATCH + 0x40000, PACK_BYTES))


def sec(m, img=LUT_IMG1):
    return bytes(m.uc.mem_read(img + SEC_OFF, 0xB78))


def nodes(m, img=LUT_IMG1):
    return bytes(m.uc.mem_read(img + SEC_OFF + NODE_OFF, PACK_BYTES))


def sig_serial(m, img=LUT_IMG1):
    s = bytes(m.uc.mem_read(img + SEC_OFF + SIG_OFF, 8))
    return s[0] | (s[1] << 8) | (s[2] << 16) | (s[4] << 24)


def fields(m, img=LUT_IMG1):
    raw = sec(m, img)
    return {"flags": raw[4], "value": struct.unpack_from("<H", raw, 6)[0],
            "mode": struct.unpack_from("<I", raw, 8)[0]}


def live(m, syms):
    H.call(m, syms, "log_periodic")
    return m


def tap(m, word=0x80):
    T.write_key(m, word)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()


def fire(m, site, sec_addr, lr_ret):
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP)
    uc.reg_write(UC_ARM_REG_R0, sec_addr)
    uc.reg_write(UC_ARM_REG_LR, lr_ret)
    uc.emu_start(site | 1, lr_ret & ~1, count=2_000_000)
    return uc.reg_read(UC_ARM_REG_PC)


def row(m, syms, r):
    return H.call(m, syms, "ui_value_get", r)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv33.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    inv, idn, warm = invert729(), identity729(), warm729()
    # the card files carry the PACKED tables (2916 B of node bytes), and the payload's own packer
    # is what produces them -- no Python re-implementation of lut3d_pack.
    probe = boot(blob, {}, AWAY=1, LUTHOOK=1)
    packed = {k: pack_payload(probe, syms, v) for k, v in (("inv", inv), ("id", idn), ("warm", warm))}
    crcs = {k: zlib.crc32(v) & 0xFFFFFFFF for k, v in packed.items()}
    files = {b"a:\\NOVALUT.BIN": lut_file(packed["inv"]),
             b"a:\\NOVALU0.BIN": lut_file(packed["id"]),
             b"a:\\NOVALU1.BIN": lut_file(packed["warm"])}

    # =====================================================================================
    group("C1 AWAY=1 + LUTSLOT=1 boots on slot 1, grades, and shows the truth on Looks")
    m = boot(blob, files, AWAY=1, LUTHOOK=1, LUTSTR=4, LUTSLOT=1, PAGE=6, SEL=3)
    live(m, syms)
    ck(H.tok(m, "verdict") == "HOOKED", "C1: the flight is HOOKED", H.tok(m, "verdict"))
    ck(H.tok(m, "away") == "1" and H.tok(m, "awaystate") == "pass",
       "C1: it boots in pass-through", H.tok(m, "awaystate"))
    ck(H.tok(m, "awaylut") == "1" and H.tok(m, "awaylutw") == "0",
       "C1: the LUT was armed at install", H.tok(m, "awaylut"))
    ck(H.tok(m, "lutslot") == "1", "C1: the log says lutslot=1", H.tok(m, "lutslot"))
    ck(H.tok(m, "lutfile") == "NOVALU0.BIN", "C1: it opened NOVALU0.BIN", H.tok(m, "lutfile"))
    ck(H.tok(m, "lutfallback") == "0", "C1: no fallback", H.tok(m, "lutfallback"))
    ck(nodes(m) == packed["id"], "C1: the section carries slot 1's identity table")
    ck(sig_serial(m) == crcs["id"],
       "C1: serial = CRC-32(2916 node bytes) of slot 1's table, not the header's serial",
       "0x%08X" % sig_serial(m))
    f = fields(m)
    ck(f["flags"] == 0x07 and f["mode"] == 7, "C1: the section is ON (flags 0x07 mode 7)",
       "0x%02x/%d" % (f["flags"], f["mode"]))
    ck(H.call(m, syms, "ui_row_count") == 4, "C1: the Looks page has four rows")
    ck(row(m, syms, 3) == 1, "C1: row 3 shows the slot in force (1)", row(m, syms, 3))
    ck(row(m, syms, 0) == 1 and row(m, syms, 1) == 1,
       "C1: rows 0/1 follow the SECTION (On / Card), not the page seed -- navv31's merge",
       "%d/%d" % (row(m, syms, 0), row(m, syms, 1)))
    ck(row(m, syms, 2) == 4, "C1: row 2 shows the rung from the card (4)", row(m, syms, 2))
    ck(H.tok(m, "lutlive") == "1", "C1: the strength/slot rows are live (LUTHOOK=1)")

    # =====================================================================================
    group("C2 one tap: menu up on the slot row; switch to slot 2 without a reboot")
    tap(m)
    live(m, syms)
    ck(H.tok(m, "awaystate") == "menu", "C2: one Fn2 tap opens the menu", H.tok(m, "awaystate"))
    ck(H.call(m, syms, "ui_page_index") == 6, "C2: it opens on the Looks page")
    ck(H.call(m, syms, "ui_selected_row") == 3, "C2: with the slot row selected")
    ck(row(m, syms, 3) == 1, "C2: showing slot 1")
    P.press(m, T.M_SET)                              # SET -> EDIT
    ck(row(m, syms, 3) == 1, "C2: SET enters EDIT without changing the slot")
    P.press(m, T.M_DOWN)                             # DOWN -> 2
    ck(row(m, syms, 3) == 2, "C2: DOWN steps the row to slot 2", row(m, syms, 3))
    ck(nodes(m) == packed["id"], "C2: the section has NOT changed yet (not confirmed)")
    P.press(m, T.M_SET)                              # SET -> confirm
    ck(row(m, syms, 3) == 2, "C2: the confirm keeps slot 2")
    ck(nodes(m) == packed["warm"], "C2: slot 2's table is in the section NOW")
    ck(sig_serial(m) == crcs["warm"], "C2: signed with slot 2's content hash",
       "0x%08X" % sig_serial(m))
    f = fields(m)
    ck(f["flags"] == 0x07 and f["mode"] == 7, "C2: the LUT stayed ON across the switch",
       "0x%02x/%d" % (f["flags"], f["mode"]))
    live(m, syms)
    ck(H.tok(m, "lutslot") == "2" and H.tok(m, "lutfile") == "NOVALU1.BIN",
       "C2: the log moved to slot 2 / NOVALU1.BIN",
       "%s/%s" % (H.tok(m, "lutslot"), H.tok(m, "lutfile")))
    ck(H.tok(m, "lutfallback") == "0", "C2: no fallback")
    ck(row(m, syms, 0) == 1 and row(m, syms, 1) == 1,
       "C2: rows 0/1 are still (On / Card) after the switch -- the slot row did not disturb them",
       "%d/%d" % (row(m, syms, 0), row(m, syms, 1)))
    m.uc.mem_write(LUT_APPLY, b"\x70\x47")
    pc = fire(m, SITE_A, LUT_IMG1 + SEC_OFF, 0x0403F322)
    ck(pc == 0x0403F322, "C2: the patched apply returns where the firmware expects", hex(pc))
    ck(nodes(m) == packed["warm"], "C2: and the relay pushed slot 2's table, not a stale one")

    # =====================================================================================
    group("C3 strength edit does NOT switch the LUT off, and rows 0/1 follow the section")
    P.press(m, T.M_UP)                               # row 3 -> 2 (the strength row)
    ck(H.call(m, syms, "ui_selected_row") == 2, "C3: UP moves to the strength row",
       H.call(m, syms, "ui_selected_row"))
    ck(row(m, syms, 2) == 4, "C3: it starts at the card's rung 4")
    P.press(m, T.M_SET)                              # EDIT
    P.press(m, T.M_UP)                               # 4 -> 3
    P.press(m, T.M_SET)                              # confirm
    live(m, syms)
    ck(H.tok(m, "lutstr") == "3", "C3: the rung is now 3", H.tok(m, "lutstr"))
    f = fields(m)
    ck(f["flags"] == 0x07 and f["mode"] == 7,
       "C3: the section is STILL ON -- the strength confirm did not send (0,0) (the navv31 bug "
       "that this merge had to keep fixed)", "0x%02x/%d" % (f["flags"], f["mode"]))
    ck(nodes(m) == strength_pack(m, syms, packed["warm"], 3),
       "C3: and the nodes are the payload's own rung-3 mix of slot 2's table")
    ck(row(m, syms, 0) == 1 and row(m, syms, 1) == 1,
       "C3: rows 0/1 are still (On / Card)", "%d/%d" % (row(m, syms, 0), row(m, syms, 1)))
    ck(row(m, syms, 3) == 2, "C3: row 3 still shows slot 2", row(m, syms, 3))
    ck(H.tok(m, "lutslot") == "2", "C3: the slot in force did not move", H.tok(m, "lutslot"))

    # =====================================================================================
    group("C4 back to pass-through: the live view is slot 2's table")
    tap(m)
    live(m, syms)
    ck(H.tok(m, "awaystate") == "pass", "C4: the second tap hands the screen back",
       H.tok(m, "awaystate"))
    ck(nodes(m) == strength_pack(m, syms, packed["warm"], 3),
       "C4: the section still carries the slot-2 rung-3 table")
    ck(sig_serial(m) != 0 and sig_serial(m) != crcs["warm"],
       "C4: the signature moved on with the rung (the serial is part of it; not the raw content "
       "hash any more)", hex(sig_serial(m)))
    egl0 = m.egl
    for _ in range(20):
        m.wrapper()
    live(m, syms)
    ck(m.egl == egl0 + 20, "C4: twenty exchanges really happened", m.egl - egl0)
    ck(H.tok(m, "apass") not in (None, "0"), "C4: and they are counted as pass", H.tok(m, "apass"))
    ck(H.tok(m, "lutslot") == "2" and H.tok(m, "lutfile") == "NOVALU1.BIN",
       "C4: the log still reports slot 2 / NOVALU1.BIN")
    m.uc.mem_write(LUT_APPLY, b"\x70\x47")
    pc = fire(m, SITE_A, LUT_IMG1 + SEC_OFF, 0x0403F322)
    ck(pc == 0x0403F322, "C4: the firmware's apply still reaches the relay", hex(pc))
    ck(nodes(m) == strength_pack(m, syms, packed["warm"], 3),
       "C4: and the relay re-wrote slot 2's rung-3 table")
    tap(m)                                           # menu again, for the beacon
    m.clock += 1
    H.call(m, syms, "nova_wd_tick")
    bcn = bytes(m.files.get(BCN_PATH, b"")).decode("latin-1")
    ck(bool(bcn), "C4: the watchdog wrote a:\\NAVAWAY.LOG on a multi-LUT AWAY card")
    ck("lutslot=2" in bcn and "lutfile=NOVALU1.BIN" in bcn,
       "C4: the beacon names the slot and the file", bcn.strip()[:140])
    ck("tap=3" in bcn, "C4: and counts all three taps of this flight", bcn.strip()[:100])

    # =====================================================================================
    group("C5 a missing slot file falls back to NOVALUT.BIN, never to a broken section")
    m2 = boot(blob, {b"a:\\NOVALUT.BIN": lut_file(packed["inv"]),
                     b"a:\\NOVALU1.BIN": lut_file(packed["warm"])},
              AWAY=1, LUTHOOK=1, LUTSTR=4, LUTSLOT=3, PAGE=6, SEL=3)
    live(m2, syms)
    ck(H.tok(m2, "lutslot") == "3", "C5: the card asked for slot 3", H.tok(m2, "lutslot"))
    ck(H.tok(m2, "lutfile") == "NOVALUT.BIN", "C5: and got NOVALUT.BIN", H.tok(m2, "lutfile"))
    ck(H.tok(m2, "lutfallback") == "1", "C5: lutfallback=1 says so", H.tok(m2, "lutfallback"))
    ck(nodes(m2) == packed["inv"], "C5: the section carries the fallback table")
    ck(fields(m2)["flags"] == 0x07, "C5: and it is applied (flags 0x07)")
    tap(m2)
    live(m2, syms)
    P.press(m2, T.M_SET)
    P.press(m2, T.M_DOWN)
    P.press(m2, T.M_SET)
    ck(row(m2, syms, 3) == 4, "C5: the row moved to slot 4", row(m2, syms, 3))
    ck(nodes(m2) == packed["inv"], "C5: slot 4 has no file, so the section is the fallback table")
    ck(H.tok(m2, "lutfallback") == "1", "C5: still fallback=1")
    ck(H.tok(m2, "verdict") == "HOOKED", "C5: the flight is unharmed", H.tok(m2, "verdict"))
    P.press(m2, T.M_SET)
    P.press(m2, T.M_DOWN)
    P.press(m2, T.M_SET)
    ck(row(m2, syms, 3) == 5, "C5: the row can still be moved (slot 5)", row(m2, syms, 3))
    ck(nodes(m2) == packed["inv"], "C5: and the fallback table is still what is on screen")

    # =====================================================================================
    group("C6 no LUTSLOT: the merged build is navv31's card (no slot vocabulary at all)")
    m3 = boot(blob, {b"a:\\NOVALUT.BIN": lut_file(packed["inv"])}, AWAY=1, LUTHOOK=1,
              LUTSTR=4, PAGE=6, SEL=3)
    live(m3, syms)
    ck(H.tok(m3, "lutslot") is None, "C6: the log has no lutslot= (navv31's exact line)",
       H.tok(m3, "lutslot"))
    ck(H.tok(m3, "lutfile") is None and H.tok(m3, "lutfallback") is None,
       "C6: nor lutfile=/lutfallback=")
    ck(H.call(m3, syms, "lut3d_slot_cfg") == 0, "C6: the module says 'no slot configured'")
    ck(row(m3, syms, 3) == 0, "C6: the slot row still exists and shows slot 0", row(m3, syms, 3))
    ck(nodes(m3) == packed["inv"], "C6: and the fixed NOVALUT.BIN table is applied")
    tap(m3)
    H.call(m3, syms, "nova_wd_tick")
    bcn3 = bytes(m3.files.get(BCN_PATH, b"")).decode("latin-1")
    ck(bool(bcn3) and "lutslot=" not in bcn3,
       "C6: the beacon of a no-slot card carries no slot field", bcn3.strip()[:100])

    # =====================================================================================
    group("C7 the release path is still ONE path, and it is idempotent")
    m4 = boot(blob, files, AWAY=1, LUTHOOK=1, LUTSTR=4, LUTSLOT=1, PAGE=6, SEL=3)
    tap(m4)
    P.press(m4, T.M_SET)
    P.press(m4, T.M_DOWN)
    P.press(m4, T.M_SET)
    ck(nodes(m4) == packed["warm"], "C7: the table was switched before the release")
    T.write_key(m4, 0x80)
    m4.wrapper()                                     # press: the menu is already up -> latch
    m4.clock += 2100
    m4.wrapper()                                     # held 2 s -> EXIT_HARD + notice
    live(m4, syms)
    ck(H.tok(m4, "exit") == "hard", "C7: exit=hard", H.tok(m4, "exit"))
    ck(H.tok(m4, "released") == "0", "C7: the notice is up, the funnel is still ours")
    m4.clock += 2100
    m4.wrapper()                                     # the notice deadline -> restore
    ck(H.tok(m4, "released") == "1", "C7: released=1", H.tok(m4, "released"))
    ck(H.tok(m4, "restore") == "ok", "C7: restore=ok", H.tok(m4, "restore"))
    ck(H.tok(m4, "verdict") == "HOOKED-THEN-RELEASED",
       "C7: the log says the flight ended in a release", H.tok(m4, "verdict"))
    ck(m4.u32(SITE_A) == SITE_A_ORIG and m4.u32(SITE_B) == SITE_B_ORIG,
       "C7: both apply sites are back to the analysed words")
    f = fields(m4)
    ck(f["flags"] == 0 and f["mode"] == 0, "C7: the section is back to the captured standard state",
       "0x%02x/%d" % (f["flags"], f["mode"]))
    ck(H.call(m4, syms, "lut3d_hook_active") == 0, "C7: the hook reports inactive")
    ck(H.call(m4, syms, "lut3d_hook_rel") == 0, "C7: lutrel=OK")
    before = sec(m4)
    ck(H.call(m4, syms, "lut3d_hook_release") == 0x73,
       "C7: a SECOND release is LUT_REL_NONE (0x73)",
       hex(H.call(m4, syms, "lut3d_hook_release")))
    ck(sec(m4) == before, "C7: ... and writes nothing (idempotent)")
    ck(H.call(m4, syms, "lut3d_slot") == 2, "C7: the slot module still remembers slot 2")
    ck(H.call(m4, syms, "lut3d_slot_set", 0) == 0, "C7: a slot load after the release still works")
    ck(sec(m4) == before, "C7: ... and writes no section (the LUT is off)")

    # ------------------------------------------------------------------ summary
    print("\nSUMMARY passes=%d fails=%d" % (len(PASSES), len(FAILS)))
    print("groups: " + gstat())
    if FAILS:
        for w, d in FAILS[:30]:
            print("  FAILED:", w, d)
        print("FAIL")
        return 1
    if len(PASSES) < MIN_CHECKS:
        print("FAIL -- only %d assertions (the delivery requires >= %d)" % (len(PASSES), MIN_CHECKS))
        return 1
    print("PASS -- %d assertions: AWAY=1 + LUTSLOT boots on its slot, the menu switches the table "
          "live, the Looks rows 0/1 follow the section while row 3 stays the slot, a missing file "
          "falls back, and the release path is one idempotent path." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
