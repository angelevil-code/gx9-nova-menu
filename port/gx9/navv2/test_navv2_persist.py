#!/usr/bin/env python3
r"""test_navv2_persist.py -- the full "change -> SET confirm -> exit -> card" chain of the v2 payload.

Why this file exists
--------------------
test_navv2_store.py proves the store's own contract (S1..S5).  This suite walks the chain the operator
actually performs, with the measured key word injected through KEYADDR (the Machine from
test_novanav_keys), and pins the five behaviours the card round trip consists of:

    P1  no edit at all -> exit through the frame budget -> the card has NO a:\NOVAUI.CFG
        (regression anchor: an untouched menu must not create / truncate the file)
    P2  SET / DOWN / SET confirm / HOLD expiry -> a:\NOVAUI.CFG holds exactly the four confirmed
        values, and the store reports one successful save
    P3  the P2 file handed to a fresh Machine (card reinsert) -> the page reads the stored values back
        and a clean open + exit does not rewrite the file
    P4  SET / DOWN / Fn2 cancel (KEY_BACK in EDIT) / exit -> the card is P2's file, byte for byte, and
        was not even opened for writing (no write attempt, not merely an identical rewrite)
        NOTE: Fn2 is the payload's KEY_BACK mask (0x80).  navanav.c marks that value as inherited from
        GX80's K_FN2 and NOT measured on the GX9, so P4 proves the cancel/release CODE PATH for the
        configured mask, not that the physical Fn2 button produces 0x80 on this body.
    P5  SET / DOWN / HOLD expiry with the value still unconfirmed (no cancel) -> same: no new write

Every scenario injects real key values into the measured key word (KEYADDR = 0x062191A8 by default)
and uses the payload's own log (mode=, val=, edits=) as supporting evidence.  A card write is
detected three ways: the file's bytes, the store's save counter, and the identity of the bytearray the
harness holds (FS_OPEN mode 1 replaces it, so an identity change means the payload opened the file for
writing even if it wrote the same bytes).

usage: python port/gx9/navv2/test_navv2_persist.py [-v]
       (needs out/GX9LDR_NAVV2.BIN and port/gx9/navv2/out/navanav.readelf.txt, i.e. one build)
exit 0 = every assertion passed.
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

PAYLOAD = (ROOT / "out" / "GX9LDR_NAVV2.BIN").read_bytes()
PATH = b"a:" + b"\\" + b"NOVAUI.CFG"       # one backslash: NAV_STORE_PATH's own spelling
VAL_SYMS = ("v_lang", "v_style", "v_guide", "v_accent")

# P2 starts on an EMPTY card: row 0 (Language) shows the page default 1, so SET/DOWN/SET confirms 2.
# Only nav_store_set() marks the store dirty; the other three values stay at the store defaults.
P2_VALS = [2, 0, 1, 0]
P2_CARD = b"LANG_IDX=2\nMENU_STYLE=0\nS9_GUIDE=1\nACCENT=0\n"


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


def idle(m, n=1):
    for _ in range(n):
        m.wrapper()


def ival(m, name):
    return struct.unpack("<i", m.rd(T.SYMS[name][0], 4))[0]


def vals(m):
    return [ival(m, s) for s in VAL_SYMS]


def card(m):
    """the card file: None = no such file, b"" = an empty file (truncated but nothing written)."""
    b = m.files.get(PATH)
    return None if b is None else bytes(b)


def store_bytes(m, name):
    return bytes(m.rd(T.SYMS[name][0], 4))


def stat(m, i):
    return struct.unpack("<I", m.rd(T.SYMS["nav_store_stats"][0] + 4 * i, 4))[0]


def boot(cfg, plant=None):
    """a fresh Machine; returns (machine, the planted bytearray or None).

    The returned object is the identity oracle for "was the file opened for writing?": the harness'
    FS_OPEN mode 1 replaces files[path] with a NEW bytearray, so `m.files[PATH] is planted` stays true
    exactly as long as the payload never opened the card file for writing."""
    m = T.machine(PAYLOAD, cfg)
    planted = None
    if plant is not None:
        planted = bytearray(plant)
        m.files[PATH] = planted
    T.write_key(m, 0)
    m.entry()
    return m, planted


def p1_no_edit():
    print("P1: no edit -> exit -> no a:\\NOVAUI.CFG is created (regression anchor)")
    m, _ = boot(T.cfgtxt(FRAMES=5, HOLD=0))
    ck(m.error is None, "entry finished without fault", m.error or "")
    idle(m, 6)                                  # 6th exchange exceeds FRAMES=5: the release path runs
    ck(m.error is None, "the releasing exchange finished without fault", m.error or "")
    ck(m.egl == 1 and m.site() == H.FUNNEL_ORIG,
       "the exit really ran through the release path", f"egl={m.egl} site={hex(m.site())}")
    ck(b"when=final" in m.log(), "the payload wrote its final log", m.log()[:40].decode("latin-1"))
    ck(card(m) is None, "the card has NO a:\\NOVAUI.CFG", repr(card(m))[:40])
    ck(stat(m, 2) == 0 and stat(m, 3) == 0,
       "not one save was attempted (saves=0 save_failures=0)", f"{stat(m, 2)}/{stat(m, 3)}")
    ck(vals(m) == [1, 0, 1, 0], "the page kept its own defaults (Language=1, guide=1)", str(vals(m)))


def p2_confirm_hold():
    print("P2: SET / DOWN / SET confirm -> HOLD expiry -> the card carries the confirmed value")
    m, _ = boot(T.cfgtxt(FRAMES=1000, HOLD=1000))
    ck(m.error is None, "entry finished without fault", m.error or "")
    press(m, T.M_SET)                           # enter EDIT on row 0 (Language)
    press(m, T.M_DOWN)                          # 1 -> 2, in EDIT
    press(m, T.M_SET)                           # confirm: nav_store_set(0, 2) marks the store dirty
    ck(m.egl == 0, "still holding after the confirm (SET did not release)", f"egl={m.egl}")
    m.clock += 1500                             # HOLD=1000 has now expired
    m.wrapper()                                 # the releasing exchange: nav_persist() then unhook()
    ck(m.error is None, "the HOLD-expiry exchange finished without fault", m.error or "")
    ck(m.egl == 1 and m.site() == H.FUNNEL_ORIG,
       "HOLD expiry released the hold for real", f"egl={m.egl} site={hex(m.site())}")
    txt = card(m)
    ck(txt == P2_CARD, "a:\\NOVAUI.CFG holds exactly the confirmed values",
       repr(txt)[:80] if txt is not None else "no file")
    ck(store_bytes(m, "g_saved") == bytes(P2_VALS),
       "the store's saved copy equals the confirmed values", repr(store_bytes(m, "g_saved")))
    ck(stat(m, 2) == 1 and stat(m, 3) == 0,
       "exactly one save succeeded (saves=1 save_failures=0)", f"{stat(m, 2)}/{stat(m, 3)}")
    log = m.log()
    ck(b"when=final" in log, "the payload wrote its final log", log[:40].decode("latin-1"))
    ck(T.kv(log, "mode") == "NAV" and T.kv(log, "val") == "2" and T.kv(log, "edits") == "1",
       "the final log says mode=NAV val=2 edits=1",
       f"{T.kv(log, 'mode')}/{T.kv(log, 'val')}/{T.kv(log, 'edits')}")
    return txt


def p3_reload(txt):
    print("P3: reinsert the P2 card -> the page reads the stored values back")
    if txt is None:
        ck(False, "P3 needs P2's file, and P2 produced none")
        return
    m, planted = boot(T.cfgtxt(FRAMES=5, HOLD=0), plant=txt)
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(vals(m) == P2_VALS, "the page's four values come from the card", str(vals(m)))
    ck(T.kv(m.log(), "val") == "2", "the install log starts on the stored Language value",
       str(T.kv(m.log(), "val")))
    ck(stat(m, 0) == 1 and stat(m, 1) == 0,
       "the load succeeded (loads=1 load_failures=0)", f"{stat(m, 0)}/{stat(m, 1)}")
    ck(card(m) == txt and m.files.get(PATH) is planted,
       "opening the card does not rewrite the file", repr(card(m))[:60])
    idle(m, 6)                                  # leave through the frame budget
    ck(m.egl == 1 and m.site() == H.FUNNEL_ORIG, "the reinserted run exits normally",
       f"egl={m.egl}")
    ck(card(m) == txt and m.files.get(PATH) is planted,
       "a clean open + exit never opens the file for writing", repr(card(m))[:60])
    ck(stat(m, 2) == 0 and stat(m, 3) == 0, "no save was attempted on the clean run",
       f"{stat(m, 2)}/{stat(m, 3)}")


def p4_cancel(txt):
    print("P4: SET / DOWN / Fn2 cancel / exit -> the cancelled value is never written")
    if txt is None:
        ck(False, "P4 needs P2's file, and P2 produced none")
        return
    m, planted = boot(T.cfgtxt(FRAMES=1000, HOLD=60000), plant=txt)
    ck(m.error is None, "entry finished without fault", m.error or "")
    press(m, T.M_SET)                           # enter EDIT; row 0 reads 2 from the card
    press(m, T.M_DOWN)                          # 2 -> 3 (unconfirmed)
    press(m, T.M_BACK)                          # Fn2 in EDIT = cancel, NOT a release
    ck(m.egl == 0, "Fn2 in EDIT cancelled without releasing the hold", f"egl={m.egl}")
    ck(vals(m)[0] == 2, "the cancelled row is back to the card's value 2", str(vals(m)))
    ck(card(m) == txt and m.files.get(PATH) is planted,
       "the cancel wrote nothing", repr(card(m))[:60])
    press(m, T.M_BACK)                          # Fn2 in NAV = exit / release
    ck(m.error is None, "the releasing exchange finished without fault", m.error or "")
    ck(m.egl == 1 and m.site() == H.FUNNEL_ORIG, "the second Fn2 released the hold", f"egl={m.egl}")
    ck(card(m) == txt and m.files.get(PATH) is planted,
       "the card is still exactly P2's file, and was never opened for writing",
       repr(card(m))[:60])
    ck(store_bytes(m, "g_val") == bytes(P2_VALS) and store_bytes(m, "g_saved") == bytes(P2_VALS),
       "the store still holds the P2 values (the cancelled 3 never reached it)",
       f"{repr(store_bytes(m, 'g_val'))}/{repr(store_bytes(m, 'g_saved'))}")
    ck(stat(m, 2) == 0 and stat(m, 3) == 0,
       "not one save was attempted (saves=0 save_failures=0)", f"{stat(m, 2)}/{stat(m, 3)}")
    log = m.log()
    ck(T.kv(log, "mode") == "NAV" and T.kv(log, "val") == "2" and T.kv(log, "edits") == "1",
       "the final log says mode=NAV val=2 edits=1 (the step happened, then was undone)",
       f"{T.kv(log, 'mode')}/{T.kv(log, 'val')}/{T.kv(log, 'edits')}")


def p5_hold_without_confirm(txt):
    print("P5: SET / DOWN / HOLD expiry without confirm -> the unconfirmed value is never written")
    if txt is None:
        ck(False, "P5 needs P2's file, and P2 produced none")
        return
    m, planted = boot(T.cfgtxt(FRAMES=1000, HOLD=1000), plant=txt)
    ck(m.error is None, "entry finished without fault", m.error or "")
    press(m, T.M_SET)                           # enter EDIT; row 0 reads 2 from the card
    press(m, T.M_DOWN)                          # 2 -> 3, never confirmed
    ck(m.egl == 0, "still holding with the unconfirmed 3", f"egl={m.egl}")
    ck(card(m) == txt and m.files.get(PATH) is planted,
       "nothing is written while the edit is pending", repr(card(m))[:60])
    m.clock += 1500                             # HOLD=1000 expires with EDIT still open
    m.wrapper()                                 # release path: nav_persist() (not dirty), unhook()
    ck(m.error is None, "the HOLD-expiry exchange finished without fault", m.error or "")
    ck(m.egl == 1 and m.site() == H.FUNNEL_ORIG, "HOLD expiry released the hold", f"egl={m.egl}")
    ck(vals(m)[0] == 3, "the unconfirmed 3 was live in the page RAM", str(vals(m)))
    ck(card(m) == txt and m.files.get(PATH) is planted,
       "the card still holds P2's file, and was never opened for writing", repr(card(m))[:60])
    ck(store_bytes(m, "g_val") == bytes(P2_VALS) and store_bytes(m, "g_saved") == bytes(P2_VALS),
       "the store never saw the unconfirmed value",
       f"{repr(store_bytes(m, 'g_val'))}/{repr(store_bytes(m, 'g_saved'))}")
    ck(stat(m, 2) == 0 and stat(m, 3) == 0,
       "not one save was attempted (saves=0 save_failures=0)", f"{stat(m, 2)}/{stat(m, 3)}")
    log = m.log()
    ck(T.kv(log, "mode") == "EDIT", "the final log says mode=EDIT (the hold expired mid-edit)",
       str(T.kv(log, "mode")))
    ck(T.kv(log, "val") == "3" and T.kv(log, "edits") == "1",
       "the final log says val=3 edits=1 (the edit was live, just never confirmed)",
       f"{T.kv(log, 'val')}/{T.kv(log, 'edits')}")


def main() -> int:
    readelf = HERE / "out" / "navanav.readelf.txt"
    if not readelf.exists():
        raise SystemExit(f"missing {readelf} -- run sh port/gx9/navv2/build_navanav.sh first")
    T.SYMS = T.load_syms(readelf)
    for need in VAL_SYMS + ("g_val", "g_saved", "nav_store_stats"):
        if need not in T.SYMS:
            raise SystemExit(f"symbol {need} missing from {readelf}")
    if PAYLOAD[:4] != b"GXLD":
        raise SystemExit(f"not a GXLD payload: {ROOT / 'out' / 'GX9LDR_NAVV2.BIN'}")
    print(f"payload {len(PAYLOAD):,} B   store path {PATH.decode('latin-1')}\n")
    p1_no_edit()
    print()
    txt = p2_confirm_hold()
    print()
    p3_reload(txt)
    print()
    p4_cancel(txt)
    print()
    p5_hold_without_confirm(txt)
    print()
    if FAILED:
        print(f"FAIL ({len(FAILED)} failure(s))")
        for f in FAILED:
            print(f"  - {f}")
        return 1
    print("PASS -- P1 no file when untouched, P2 confirmed value written on HOLD expiry, "
          "P3 reloaded on reinsert, P4 cancel writes nothing, P5 unconfirmed HOLD exit writes nothing")
    return 0


if __name__ == "__main__":
    sys.exit(main())
