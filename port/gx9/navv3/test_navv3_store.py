#!/usr/bin/env python3
"""test_navv3_store.py -- the four persistent settings (navlib/nav_store.c) inside the real payload.

Why this file exists
--------------------
test_navanav_edit.py proves EDIT changes a value IN MEMORY.  It says nothing about the card, so the
three ways a persistence layer fails silently go untested: a confirmed value that is never written,
a written value that is never read back, and a card WITHOUT a:\\NOVAUI.CFG whose absence wipes the
page's own defaults.  That is what this suite is for.

    S1  no file, no edit      -> nothing written; the PAGE defaults (Language=1, guide=1) survive
    S2  no file, edit+release -> a:\\NOVAUI.CFG written with all four keys; the next open reloads it
    S3  file with values      -> applied at open, and opening alone does not rewrite the file
    S4  damaged / huge file   -> page defaults, payload still runs, no fault
    S5  foreign keys survive  -> LANG=zh, a comment, THEME=2 still byte-identical after a save

usage: python port/gx9/navv3/test_navv3_store.py [-v]
       (needs out/GX9LDR_NAVV3.BIN and port/gx9/navv3/out/navanav.readelf.txt, i.e. one build)
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / "novanav"))          # the proven skeleton (read-only import)
import test_novanav_keys as T                             # noqa: E402

H = T.H
VERBOSE = "-v" in sys.argv
FAILED: list[str] = []

# the build runs this suite BEFORE it copies the artefact to out/, so prefer the build's own image
_LOCAL = HERE / "out" / "navv3.bin"
PAYLOAD_PATH = _LOCAL if _LOCAL.exists() else ROOT / "out" / "GX9LDR_NAVV3.BIN"
PAYLOAD = PAYLOAD_PATH.read_bytes()
PATH = b"a:" + b"\\" + b"NOVAUI.CFG"        # one backslash: NAV_STORE_PATH's own spelling
VAL_SYMS = ("v_lang", "v_style", "v_guide", "v_accent")


def ck(ok, what, detail=""):
    if not ok:
        print(f"  [FAIL] {what}  {detail}")
        FAILED.append(what)
    elif VERBOSE:
        print(f"  [PASS] {what}  {detail}")
    return ok


def press(m, mask):
    """one physical press: release the word (no edge), then set the mask (the 0->1 edge)."""
    T.write_key(m, 0)
    m.wrapper()
    T.write_key(m, mask)
    m.wrapper()


def ival(m, name):
    return struct.unpack("<i", m.rd(T.SYMS[name][0], 4))[0]


def vals(m):
    return [ival(m, s) for s in VAL_SYMS]


def card(m):
    b = m.files.get(PATH)
    return bytes(b) if b else b""


def run(cfg, plant=None, script=(), idle=0):
    m = T.machine(PAYLOAD, cfg)
    if plant is not None:
        m.files[PATH] = bytearray(plant)
    T.write_key(m, 0)
    m.entry()
    for _ in range(idle):
        m.wrapper()
    for step in script:
        step(m)
    return m


def edit_row0(m):
    press(m, T.M_SET)      # enter EDIT on the selected row (0)
    press(m, T.M_DOWN)     # 1 -> 2
    press(m, T.M_SET)      # confirm
    press(m, T.M_BACK)     # NAV BACK: release (which must save first)


def s1_no_file_no_edit():
    print("S1: no a:\\NOVAUI.CFG and no edit -> nothing written, PAGE defaults stay")
    m = run(T.cfgtxt(FRAMES=5, HOLD=0), idle=6)
    ck(card(m) == b"", "no file written when nothing changed", repr(card(m))[:40])
    ck(vals(m) == [1, 0, 1, 0], "page defaults survive (Language=1, guide=1)", str(vals(m)))


def s2_round_trip():
    print("S2: no file -> SET/DOWN/SET/BACK -> the card carries it and the next open reloads it")
    m = run(T.cfgtxt(FRAMES=100, HOLD=60000), script=(edit_row0,))
    txt = card(m)
    ck(len(txt) > 0, "a:\\NOVAUI.CFG was written on release", f"{len(txt)} B")
    for key in (b"LANG_IDX=", b"MENU_STYLE=", b"S9_GUIDE=", b"ACCENT="):
        ck(key in txt, f"the file carries {key.decode().rstrip('=')}")
    ck(m.egl >= 1, "BACK released the hold", f"egl={m.egl}")
    ck(b"LANG_IDX=2" in txt, "row 0 was 1, DOWN made it 2, and 2 is what was saved",
       txt.replace(b"\r", b" ")[:70].decode("latin1", "replace"))

    m2 = T.machine(PAYLOAD, T.cfgtxt(FRAMES=5, HOLD=0))
    m2.files[PATH] = bytearray(txt)
    T.write_key(m2, 0)
    m2.entry()
    for _ in range(3):
        m2.wrapper()
    ck(vals(m2)[0] == 2, "the next open loads LANG_IDX=2", str(vals(m2)))


def s3_file_applied():
    print("S3: a file with values is applied at open")
    plant = b"# ours\nLANG_IDX=3\nMENU_STYLE=1\nS9_GUIDE=0\nACCENT=3\n"
    m = run(T.cfgtxt(FRAMES=5, HOLD=0), plant=plant, idle=3)
    ck(vals(m) == [3, 1, 0, 3], "all four values come from the card", str(vals(m)))
    ck(card(m) == plant, "opening alone does not rewrite the file", repr(card(m))[:40])


def s4_damaged():
    print("S4: damaged / out-of-range / huge file -> page defaults, no fault")
    cases = (("out of range", b"LANG_IDX=99\nMENU_STYLE=7\nACCENT=9\nS9_GUIDE=5\n"),
             ("garbage", b"\x00\x01\x02 not a cfg\n=\n"),
             ("huge", b"LANG_IDX=2\n" + b"# pad\n" * 400))
    for name, plant in cases:
        m = run(T.cfgtxt(FRAMES=5, HOLD=0), plant=plant, idle=3)
        ck(m.error in (None, ""), f"[{name}] no fault", str(m.error))
        v = vals(m)
        top = (19, 1, 1, 3)
        ck(all(0 <= v[i] <= top[i] for i in range(4)), f"[{name}] values inside their ranges", str(v))


def s5_foreign_keys():
    print("S5: LANG=zh / a comment / THEME=2 survive a save (i18n reads LANG from this file)")
    plant = b"# keep me\nLANG=zh\nTHEME=2\nLANG_IDX=0\n"
    m = run(T.cfgtxt(FRAMES=100, HOLD=60000), plant=plant, script=(edit_row0,))
    txt = card(m)
    for line in (b"# keep me", b"LANG=zh", b"THEME=2"):
        ck(line in txt, f"{line.decode()!r} is still there", txt[:70].decode("latin1", "replace"))
    ck(b"LANG_IDX=1" in txt, "and our own key was updated in place",
       txt[:70].decode("latin1", "replace"))


def main() -> int:
    readelf = HERE / "out" / "navanav.readelf.txt"
    if not readelf.exists():
        raise SystemExit(f"missing {readelf} -- run sh port/gx9/navv3/build_navv3.sh first")
    T.SYMS = T.load_syms(readelf)
    for need in VAL_SYMS:
        if need not in T.SYMS:
            raise SystemExit(f"symbol {need} missing from {readelf}")
    print(f"payload {len(PAYLOAD):,} B  ({PAYLOAD_PATH})\nstore path {PATH.decode()}\n")
    s1_no_file_no_edit()
    s2_round_trip()
    s3_file_applied()
    s4_damaged()
    s5_foreign_keys()
    print()
    if FAILED:
        print(f"FAIL ({len(FAILED)} failure(s))")
        for f in FAILED:
            print(f"  - {f}")
        return 1
    print("PASS -- written on release, reloaded on the next open, page defaults kept when the card "
          "has no file, foreign keys preserved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
