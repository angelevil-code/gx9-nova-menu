#!/usr/bin/env python3
"""test_navv21_menu.py -- navv21: the Looks page's LUT strength row, end to end through the REAL
payload in unicorn, including the card round trip.

WHAT IS DRIVEN
  The sealed navv21 BIN is booted exactly like the navv19 suites boot theirs (same machine, same key
  block), with PAGE=6 (Looks) and SEL=2 (the strength row).  The key sequence is the operator's:
  SET (edit) -> UP/DOWN (value) -> SET (confirm).  Nothing calls the engine directly: every write
  below is a consequence of the menu code path.

  The four cards the delivery defines are all covered:
    LUTHOOK=1 LUTPROBE=0  the row is REAL: the confirm rebuilds the mixed table, writes it through
                          the existing lut3d_menu_apply() and saves the rung to a:\\NOVAUI.CFG
    LUTHOOK=0             the row is a PREVIEW ("*"): no section byte moves
    LUTPROBE=1            the row is a PREVIEW: the observe-only card must not write a section
    no a:\\NOVALUT.BIN     the confirm is refused ("No card LUT") and the row goes back

  "Reboot" is a second machine booted from the SAME card dict, which is the only thing the camera
  really carries across a power cycle.

usage: python port/gx9/navv21/test_navv21_menu.py --bin out/navv21.sealed.bin --nm out/navanav.nm.txt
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
sys.path.insert(0, str(HERE.parent / "navv19"))          # the parent's proven harness (read-only)

import navv19_harness as N                                # noqa: E402
import navv12_harness as P                                # noqa: E402
import test_novanav_keys as T                             # noqa: E402

from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,  # noqa: E402
                               UC_ARM_REG_R3, UC_ARM_REG_LR)

PASSES, FAILS = [], []
STOP = 0x06FFFFF0
LUT_IMG0 = 0x0738D028
LUT_IMG1 = 0x0739D888
STRIDE = 0x210C
SEC = 0x14E4
SIG = 0xB70
SCRATCH = 0x00B00000          # free payload-window RAM (the image ends at 0x00AA06DC; stack top
                              # is 0x00C3F000), so every SCRATCH+offset below is real mapped RAM


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def load_syms(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "Tt":
            out[parts[2]] = int(parts[0], 16)
    return out


def call(m, addr: int, *args) -> int:
    uc = m.uc
    for i, a in enumerate(args[:4]):
        uc.reg_write((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)[i], a & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_LR, STOP | 1)
    uc.emu_start(addr | 1, STOP, count=4_000_000)
    return uc.reg_read(UC_ARM_REG_R0)


def gen_card(seed=0xC0FFEE11):
    out = bytearray(729 * 3)
    at = 0
    s = seed
    for i in range(9):
        for j in range(9):
            for k in range(9):
                s = (s * 1103515245 + 12345) & 0xFFFFFFFF
                d = (s >> 20) & 0x1F
                out[at + 0] = max(0, min(63, 8 * i + (d - 16)))
                out[at + 1] = max(0, min(63, 8 * j - (d - 16)))
                out[at + 2] = max(0, min(63, 8 * k + ((d * 3) % 9) - 4))
                at += 3
    return bytes(out)


def pack_in_payload(m, syms, lut729x3):
    """pack a 729x3 table with the PAYLOAD's own packer (no Python re-implementation)"""
    uc = m.uc
    uc.mem_write(SCRATCH, lut729x3)
    call(m, syms["lut3d_pack"], SCRATCH + 0x8000, SCRATCH)
    return bytes(uc.mem_read(SCRATCH + 0x8000, 2916))


def strength_pack(m, syms, card_packed, rung):
    """unpack -> lutc.c arithmetic (the payload's) -> pack: the table the engine must write"""
    uc = m.uc
    uc.mem_write(SCRATCH + 0x10000, card_packed)
    call(m, syms["lut3d_unpack"], SCRATCH + 0x20000, SCRATCH + 0x10000)
    call(m, syms["lut9_strength"], SCRATCH + 0x20000, SCRATCH + 0x30000, rung * 25)
    call(m, syms["lut3d_pack"], SCRATCH + 0x40000, SCRATCH + 0x30000)
    return bytes(uc.mem_read(SCRATCH + 0x40000, 2916))


def lut_file(nodes: bytes, serial: int) -> bytes:
    hdr = b"NVLUTBIN" + struct.pack("<HHIIII", 1, 32, 729, 7, 7, serial)
    return hdr + struct.pack("<I", zlib.crc32(nodes) & 0xFFFFFFFF) + nodes


def boot(payload, syms, *, page=6, sel=0, lut=None, files=None, **kw):
    # FRAMES= is the payload's suppressed-exchange budget: when it runs out the payload RELEASES
    # (restores the LUT sections and hands the display back), so a key sequence needs headroom.
    # The delivery card says FRAMES=6000; the same value is used here.
    cfg = T.keyed_cfg(FRAMES=6000, HOLD=0, PROBE=0, SETTLE=0, PAGE=page, REAL=0, SEL=sel, **kw)
    m = N.GateMachine(payload, cfg)
    # the LUT image tables live at 0x0738.. on the camera, outside the harness's default maps
    m.uc.mem_map(0x07380000, 0x00200000)
    for kind, base in ((0, LUT_IMG0), (1, LUT_IMG1)):
        for idx in (0, 1):
            sec = base + idx * STRIDE + SEC
            m.uc.mem_write(sec, struct.pack("<I", 0xDEADBEEF))
            m.uc.mem_write(sec + 4, struct.pack("<BH", 0x05, 0))
            m.uc.mem_write(sec + 8, struct.pack("<I", 0x0C))
            m.uc.mem_write(sec + 0x0C, b"\xA5" * 2916)
            m.uc.mem_write(sec + SIG, bytes((0x11, 0x22, 0x33, 0x4C, 0x00, 0x58, 0x33, 0x4C)))
    if lut is not None:
        m.files[b"a:\\NOVALUT.BIN"] = bytearray(lut)
    for k, v in (files or {}).items():
        m.files[k] = bytearray(v)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def sec_addr(kind=1, idx=0):
    return (LUT_IMG1 if kind else LUT_IMG0) + idx * STRIDE + SEC


def sec(m, kind=1, idx=0):
    return bytes(m.uc.mem_read(sec_addr(kind, idx), 0xB78))


def nodes(m, kind=1, idx=0):
    return bytes(m.uc.mem_read(sec_addr(kind, idx) + 0x0C, 2916))


def serial(m, kind=1, idx=0):
    s = bytes(m.uc.mem_read(sec_addr(kind, idx) + SIG, 8))
    return s[0] | (s[1] << 8) | (s[2] << 16) | (s[4] << 24)


def row_value(m, syms, r):
    return call(m, syms["ui_value_get"], r)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv21.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    payload = Path(a.bin).read_bytes()
    syms = load_syms(Path(a.nm))
    for s in ("ui_value_get", "ui_value_count", "nav_page_row_preview", "lut3d_strength",
              "lut3d_strength_src", "lut3d_strength_sets", "lut3d_pack", "lut3d_unpack",
              "lut9_strength", "lut3d_card_ok"):
        ck(s in syms, "the payload exports %s (the suite calls it directly)" % s)

    # ---------------------------------------------------------------- the row exists as a model
    m = boot(payload, syms, LUTHOOK=1, LUTPROBE=0, lut=b"")
    ck(call(m, syms["ui_value_count"], 2) == 5, "the strength row has 5 values (0/25/50/75/100%)")
    ck(row_value(m, syms, 2) == 4, "the row opens at index 4 (100%) with no LUTSTR on the card")
    ck(call(m, syms["nav_page_row_preview"], 6, 2) == 0,
       "LUTHOOK=1 LUTPROBE=0: row 2 is NOT marked preview (the '*' is gone)")

    # ---------------------------------------------------------------- card 1: the real row
    print("\n1: LUTHOOK=1 LUTPROBE=0 -- the row is real")
    card = gen_card()
    m = boot(payload, syms, LUTHOOK=1, LUTPROBE=0, lut=b"")
    card_packed = pack_in_payload(m, syms, card)
    card_file = lut_file(card_packed, 0x5A5A1234)
    m.files[b"a:\\NOVALUT.BIN"] = bytearray(card_file)
    m2 = boot(payload, syms, LUTHOOK=1, LUTPROBE=0, lut=card_file)
    card_packed = pack_in_payload(m2, syms, card)
    ck(call(m2, syms["lut3d_card_ok"]) == 1, "1: the engine accepted a:\\NOVALUT.BIN")
    ck(call(m2, syms["lut3d_strength"]) == 4, "1: the rung starts at 4")
    m2 = m2

    # row 0: LUT On/Off -> ON (one UP in EDIT wraps 0 -> 1 on a 2-value row)
    ck(row_value(m2, syms, 0) == 0, "1: the page opens with LUT On/Off = OFF")
    P.press(m2, 0x1000)
    P.press(m2, 0x08)
    P.press(m2, 0x1000)
    ck(row_value(m2, syms, 0) == 1, "1: row 0 (LUT On/Off) is now ON")
    ck(sec(m2, 1, 0)[4] == 0x07, "1: the kind1 section is live (flags 7)")
    # row 1: LUT select -> Card file
    P.press(m2, 0x10)
    P.press(m2, 0x1000)
    P.press(m2, 0x08)
    P.press(m2, 0x1000)
    ck(row_value(m2, syms, 1) == 1, "1: row 1 (LUT select) is now 'Card file'")
    ck(nodes(m2, 1, 0) == card_packed, "1: the card table is in the section (rung 4)")
    ck(serial(m2, 1, 0) == 0x5A5A1234, "1: with the card's serial")
    # row 2: strength -> UP once (4 -> 3 = 75%)
    P.press(m2, 0x10)
    P.press(m2, 0x1000)
    ck(row_value(m2, syms, 2) == 4, "1: SET on row 2 enters EDIT without changing the value")
    P.press(m2, 0x08)
    ck(row_value(m2, syms, 2) == 3, "1: UP steps 4 -> 3 (75%)")
    before_cfg = bytes(m2.files.get(b"a:\\NOVAUI.CFG", b"")) if b"a:\\NOVAUI.CFG" in m2.files else b""
    P.press(m2, 0x1000)                       # CONFIRM
    want = strength_pack(m2, syms, card_packed, 3)
    got = nodes(m2, 1, 0)
    d = next((i for i in range(2916) if got[i] != want[i]), -1)
    ck(got == want, "1: the section now holds the 75% mixed table (pack(lut9_strength(unpack(card),75)))",
       "first diff at node byte %d" % d)
    ck(got != card_packed, "1: ... and it is NOT the card table")
    ck(sec(m2, 1, 0)[4] == 0x07, "1: flags stay 7 (the LUT is still on)")
    ck(struct.unpack_from("<I", sec(m2, 1, 0), 8)[0] == 7, "1: mode stays 7")
    ck(serial(m2, 1, 0) != 0x5A5A1234 and (serial(m2, 1, 0) >> 24) == 0x50,
       "1: the signature carries the 75% rung's own serial (0x50...)")
    ck(call(m2, syms["lut3d_strength"]) == 3, "1: the engine reports rung 3")
    ck(call(m2, syms["lut3d_strength_src"]) == 0, "1: the rung came from the menu, not the card")
    ck(call(m2, syms["lut3d_strength_sets"]) == 1, "1: exactly one rebuild")
    cfg = bytes(m2.files.get(b"a:\\NOVAUI.CFG", b""))
    ck(b"LUTSTR=3" in cfg, "1: the rung was saved to a:\\NOVAUI.CFG", repr(cfg[:80]))
    ck(cfg != before_cfg, "1: the card file really changed")
    ck(sec(m2, 0, 0)[4] == 0x07, "1: the kind0 section was written too (both slots, as before)")

    # the same table must survive a reboot from the same card
    print("\n2: reboot from the same card")
    files = {b"a:\\NOVAUI.CFG": cfg, b"a:\\NOVALUT.BIN": bytearray(card_file)}
    m3 = boot(payload, syms, LUTHOOK=1, LUTPROBE=0, lut=None,
              files={k: bytes(v) for k, v in files.items()})
    # boot() also sets a:\\NOVALUT.BIN from `lut`; when lut is None the dict entry above is used
    ck(b"a:\\NOVALUT.BIN" in m3.files, "2: the booted card still carries the LUT file")
    ck(call(m3, syms["lut3d_strength"]) == 3, "2: the rung was restored from a:\\NOVAUI.CFG")
    ck(call(m3, syms["lut3d_strength_src"]) == 1, "2: ... and the engine says it came from the card")
    ck(call(m3, syms["lut3d_strength_sets"]) == 0, "2: reading it back needs no rebuild")
    ck(row_value(m3, syms, 2) == 3, "2: the Looks page shows 75% (the row follows the engine)")
    ck(call(m3, syms["nav_page_row_preview"], 6, 2) == 0, "2: the row is still real")
    # an unchanged confirm must not switch the LUT on by itself; the saved rung is what the first
    # real write uses once the operator turns the LUT on and picks the card table
    P.press(m3, 0x1000)
    P.press(m3, 0x1000)
    ck(row_value(m3, syms, 0) == 0, "2: an unchanged confirm leaves LUT On/Off alone (still OFF)")
    ck(sec(m3, 1, 0)[4] == 0x00, "2: ... so the section is still disabled (flags 0), not switched on")
    ck(b"LUTSTR=3" in bytes(m3.files.get(b"a:\\NOVAUI.CFG", b"")),
       "2: the card still holds LUTSTR=3 after the unchanged confirm")
    P.press(m3, 0x1000)                       # row 0 -> EDIT
    P.press(m3, 0x08)                         # -> ON
    P.press(m3, 0x1000)                       # confirm
    P.press(m3, 0x10)                         # row 1
    P.press(m3, 0x1000)                       # EDIT
    P.press(m3, 0x08)                         # -> Card file
    P.press(m3, 0x1000)                       # confirm
    ck(row_value(m3, syms, 1) == 1, "2: the card table is selected again")
    ck(nodes(m3, 1, 0) == want,
       "2: the FIRST real write after the reboot uses the restored 75% rung")
    ck(serial(m3, 1, 0) == ((0x5A5A1234 & 0x00FFFFFF) | 0x50000000),
       "2: ... with the 75% signature")

    # ---------------------------------------------------------------- card 2: LUTHOOK=0
    print("\n3: LUTHOOK=0 -- preview")
    m4 = boot(payload, syms, sel=2, LUTHOOK=0, LUTPROBE=0, lut=card_file)
    ck(call(m4, syms["nav_page_row_preview"], 6, 2) == 1, "3: row 2 is marked preview ('*')")
    ck(call(m4, syms["ui_selected_row"]) == 2, "3: the selection is on row 2")
    before = sec(m4, 1, 0)
    P.press(m4, 0x1000)                       # SET on row 2 -> EDIT
    P.press(m4, 0x08)                         # UP -> 3
    P.press(m4, 0x1000)                       # CONFIRM
    ck(sec(m4, 1, 0) == before, "3: neither section changed (a preview writes nothing)")
    ck(call(m4, syms["lut3d_strength"]) == 4, "3: the engine's rung is untouched")
    ck(call(m4, syms["lut3d_strength_sets"]) == 0, "3: no rebuild happened")
    ck(b"LUTSTR" not in bytes(m4.files.get(b"a:\\NOVAUI.CFG", b"")),
       "3: and nothing was saved to the card")

    # ---------------------------------------------------------------- card 3: LUTPROBE=1
    print("\n4: LUTPROBE=1 -- observe only")
    m5 = boot(payload, syms, sel=2, LUTHOOK=0, LUTPROBE=1, lut=card_file)
    ck(call(m5, syms["nav_page_row_preview"], 6, 2) == 1, "4: row 2 is marked preview ('*')")
    before = sec(m5, 1, 0)
    P.press(m5, 0x1000)
    P.press(m5, 0x08)
    P.press(m5, 0x1000)
    ck(sec(m5, 1, 0) == before, "4: the probe card wrote no section byte")
    ck(call(m5, syms["lut3d_strength"]) == 4, "4: the rung is untouched")
    m6 = boot(payload, syms, sel=2, LUTHOOK=1, LUTPROBE=1, lut=card_file)
    ck(call(m6, syms["nav_page_row_preview"], 6, 2) == 1,
       "4: even with LUTHOOK=1, LUTPROBE=1 keeps the row a preview (it may not write)")
    before = sec(m6, 1, 0)
    P.press(m6, 0x1000)
    P.press(m6, 0x08)
    P.press(m6, 0x1000)
    ck(sec(m6, 1, 0) == before, "4: ... and writes nothing")

    # ---------------------------------------------------------------- card 4: no card LUT
    print("\n5: no a:\\NOVALUT.BIN")
    m7 = boot(payload, syms, sel=2, LUTHOOK=1, LUTPROBE=0, lut=None)
    ck(call(m7, syms["lut3d_card_ok"]) == 0, "5: the engine reports no card table")
    ck(call(m7, syms["nav_page_row_preview"], 6, 2) == 0,
       "5: the row is still real (the '*' is not a card detector)")
    before = sec(m7, 1, 0)
    P.press(m7, 0x1000)
    P.press(m7, 0x08)                         # 4 -> 3
    P.press(m7, 0x1000)                       # CONFIRM -> refused
    ck(sec(m7, 1, 0) == before, "5: the confirm wrote nothing")
    ck(row_value(m7, syms, 2) == 4, "5: the row went back to the rung in force (4)")
    ck(call(m7, syms["lut3d_strength"]) == 4, "5: the engine's rung is unchanged")
    ck(b"LUTSTR" not in bytes(m7.files.get(b"a:\\NOVAUI.CFG", b"")),
       "5: nothing was written to the card")

    # ---------------------------------------------------------------- the other rows still work
    print("\n6: rows 0/1 are unchanged by navv21")
    m8 = boot(payload, syms, LUTHOOK=0, LUTPROBE=0, lut=card_file)
    ck(call(m8, syms["nav_page_row_preview"], 6, 0) == 0, "6: row 0 (LUT On/Off) is real")
    ck(call(m8, syms["nav_page_row_preview"], 6, 1) == 0, "6: row 1 (LUT select) is real")
    P.press(m8, 0x1000)
    P.press(m8, 0x08)
    P.press(m8, 0x1000)
    ck(sec(m8, 1, 0)[4] == 0x07, "6: LUTHOOK=0 still writes the section on a menu confirm (navv13)")
    P.press(m8, 0x10)                         # row 1
    P.press(m8, 0x1000)
    P.press(m8, 0x08)
    P.press(m8, 0x1000)
    ck(row_value(m8, syms, 1) == 1, "6: row 1 now selects the card table")
    ck(nodes(m8, 1, 0) == card_packed, "6: selecting 'Card file' still writes the card table")

    print(f"\nSUMMARY passes={len(PASSES)} fails={len(FAILS)}")
    if FAILS:
        for what, detail in FAILS[:20]:
            print("  FAILED:", what, detail)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
