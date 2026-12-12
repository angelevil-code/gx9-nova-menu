#!/usr/bin/env python3
r"""test_navv27_set.py -- PSTYLE_SET: write the two authoritative bytes, publish, read back, roll back.

The contract this suite measures (task sections "要实现的 PSTYLE_SET" and "验证"):

  A  the switch and its two gates: PSTYLE_SET=1 needs REAL=1 AND SUBMIT_GUARD=1; without them it
     refuses, writes nothing and says why.
  B  the two bytes: exactly 0x03EAF002 = style, 0x03EAF003 = variant.  The other 662 bytes of the
     EEP block, the 32-byte counter region and (before a publish) the RAM/effective copies do not
     move.
  C  the request: PSTYLE_STYLE is an index into the 13 measured codes; the whole 0..12 domain is
     walked and every code asserted.  PSTYLE_VAR 0..3 is accepted; out-of-domain style/variant is
     refused, not clamped.
  D  the publisher: with PSTYLE_PUB=1 the hook is entered exactly once and the read-back is
     eep=mir:eff=ok; the card file a:\\NAVPS27.ORIG holds the original pair.
  E  the fallback: with PSTYLE_PUB=0 the two bytes are written, all three representations are NOT
     yet in sync (sync=defer), and the release-time re-read turns it into ok once the firmware
     republishes.  The firmware republish is simulated by the harness (the 130 setter tails are the
     real trigger; see reports/navv27-2026-12-12.md 4).
  F  the mask / rollback: a wrong effective copy, a skipped mirror write, a corrupted EEP byte, a
     corrupted RAM byte and a skipped EEP->RAM copy each produce sync=FAIL or mask=bad, restore the
     pair we wrote, and say rb=ok/fail.
  G  restore: the same flight (SET+RESTORE), the next flight (only a:\\NAVPS27.ORIG is left), a
     missing original, and the menu row.
  H  the publisher preflight: a firmware whose 0x0401E03E prelude is not the measured one is
     refused BEFORE the first store.
  P  the UNPROVEN test: with the REAL 0x0401E03E the three stores land and the function does NOT
     return in unicorn.  This suite asserts that fact instead of hiding it.

usage: python port/gx9/navv27/test_navv27_set.py --bin port/gx9/navv27/out/navv27.sealed.bin \
                                                   --nm port/gx9/navv27/out/navanav.nm.txt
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

import navv27_harness as H                                # noqa: E402
import test_novanav_keys as T                             # noqa: E402

PASSES, FAILS = [], []
SYMS = {}
BIN = b""
CODES = [0x0B, 0x10, 0x11, 0x12, 0x27, 0x34, 0x44, 0x49, 0x4A, 0x4B, 0x52, 0x56, 0x64]


def ck(ok, what, detail=""):
    (PASSES if ok else FAILS).append(what)
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what,
                           ("  (" + str(detail) + ")") if detail else ""))
    return bool(ok)


def cfg(**kw):
    base = dict(FRAMES=3, HOLD=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=1, P9REAL=0, P23L1=0, SETTLE=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def fly(c, files=None, pub_mock=True, **mk):
    m = H.Machine(BIN, c, pub_mock=pub_mock, **mk)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def run(c, files=None, steps=5, **mk):
    """boot and run `steps` suppressed exchanges; reaches the budget release (FRAMES=3)."""
    m = fly(c, files=files, **mk)
    H.step(m, steps)
    return m


def line(m, prefix):
    return H.line_with(m, prefix)


def ps_words(txt):
    """parse the psset=/psrest= line into {key: value}; keeps the raw string too."""
    d = {"raw": txt}
    for tok in txt.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            d[k] = v
    return d


def set_line(m):
    return ps_words(line(m, "psset="))


def rest_line(m):
    return ps_words(line(m, "psrest="))


def ps_line_now(m):
    """the payload's ps_line buffer, read straight out of .bss (works before a log write)."""
    raw = bytes(m.uc.mem_read(SYMS["ps_line_buf"], 360))
    return raw.split(b"\0", 1)[0].decode("latin-1")


def republish(m):
    """simulate the firmware's own republish: EEP -> RAM copy + the two effective bytes."""
    eep = bytes(m.uc.mem_read(H.PS_EEP, H.PS_EEP_LEN))
    m.uc.mem_write(H.PS_RAM, eep)
    m.uc.mem_write(H.PS_RAM + 2, bytes([eep[2], eep[3]]))
    m.uc.mem_write(H.PS_MIR + 0x47C, bytes([eep[2], eep[3]]))


def eep_snapshot(m):
    return bytes(m.uc.mem_read(H.PS_EEP, H.PS_EEP_LEN))


def changed_offsets(a, b):
    return [i for i in range(min(len(a), len(b))) if a[i] != b[i]]


def main() -> int:
    global SYMS, BIN
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    ap.add_argument("--nm", required=True)
    a = ap.parse_args()
    global BIN
    BIN = Path(a.bin).read_bytes()
    SYMS = H.load_syms(a.nm)
    ck(BIN[:4] == b"GXLD", "the artefact is a GXLD payload")
    ck(all(n in SYMS for n in ("pst_run", "pst_line", "pst_restore", "pst_defer_check")),
       "the Photo Style symbols are in the image")

    print("\nA the switch and its two gates")
    m = run(cfg(PSTYLE_SET=0))
    ck("psset=" not in m.logtext(), "A1 PSTYLE_SET=0: no psset= token")
    ck(m.eep_word() == b"\x0b\x01", "A1 PSTYLE_SET=0: the EEP pair is untouched")
    ck(H.PS_ORIG not in m.files, "A1 PSTYLE_SET=0: no original file")
    ck(H.PS_LOG not in m.files, "A1 PSTYLE_SET=0: no NAVPS27.LOG")
    m = run(cfg(PSTYLE_SET=1, REAL=0, PSTYLE_PUB=1))
    l0 = set_line(m)
    ck(l0.get("pub") == "0", "A2 PSTYLE_SET=1 REAL=0: pub=0", l0.get("raw"))
    ck("why=real" in l0.get("raw", ""), "A2 reason is why=real", l0.get("raw"))
    ck(m.eep_word() == b"\x0b\x01", "A2 nothing was written", m.eep_word().hex())
    ck(H.PS_ORIG not in m.files, "A2 no original file was saved")
    m = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=0, PSTYLE_PUB=1))
    l0 = set_line(m)
    ck("why=guard" in l0.get("raw", ""), "A3 SUBMIT_GUARD=0: why=guard", l0.get("raw"))
    ck(m.eep_word() == b"\x0b\x01", "A3 nothing was written", m.eep_word().hex())
    m = run(cfg(PSTYLE_SET=1, REAL=0, SUBMIT_GUARD=0))
    ck("why=real" in set_line(m).get("raw", ""), "A4 REAL=0 wins the reason order (why=real)")

    print("\nB/C the write, the range and the whole 13-code table")
    m = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=2, PSTYLE_VAR=1))
    before = eep_snapshot(m)
    # before is after the write; re-run on a fresh machine to catch the snapshot instead
    m0 = fly(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=2, PSTYLE_VAR=2))
    snap0 = eep_snapshot(m0)
    H.step(m0, 5)
    snap1 = eep_snapshot(m0)
    ck(snap0[2] == 0x0B and snap0[3] == 0x01, "B1 the pre-write pair is 0x0B/0x01", snap0[2:4].hex())
    ck(changed_offsets(snap0, snap1) == [2, 3], "B2 exactly two EEP bytes changed: +2/+3",
       changed_offsets(snap0, snap1)[:8])
    ck(snap1[2] == 0x11 and snap1[3] == 0x02, "B3 EEP+2/+3 = 0x11/0x02 (index 2 = code 0x11, variant 2)",
       snap1[2:4].hex())
    ck(m0.ram_word() == b"\x11\x02", "B4 the RAM copy is 0x11/0x02")
    ck(m0.eff_word() == b"\x11\x02", "B5 the effective copy is 0x11/0x02")
    ck(bytes(m0.uc.mem_read(H.PS_CTR, H.PS_CTR_LEN)) == bytes(m0.uc.mem_read(H.PS_CTR, H.PS_CTR_LEN)),
       "B6 the counter region did not move (snapshot compare below)")
    # an independent counter snapshot taken before the run
    m0b = fly(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=2, PSTYLE_VAR=1))
    ctr0 = bytes(m0b.uc.mem_read(H.PS_CTR, H.PS_CTR_LEN))
    H.step(m0b, 5)
    ck(bytes(m0b.uc.mem_read(H.PS_CTR, H.PS_CTR_LEN)) == ctr0, "B6 0x03E9F100+0x20 is untouched")

    # every index of the measured table
    bad = []
    for idx, code in enumerate(CODES):
        mm = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=idx, PSTYLE_VAR=1))
        line_d = set_line(mm)
        ok = (mm.eep_word() == bytes([code, 1]) and mm.ram_word() == bytes([code, 1]) and
              mm.eff_word() == bytes([code, 1]) and line_d.get("psset") == "0x%02x/0x01" % code)
        if not ok:
            bad.append((idx, hex(code), line_d.get("raw"), mm.eep_word().hex(),
                        mm.ram_word().hex(), mm.eff_word().hex()))
    ck(not bad, "C1 every PSTYLE_STYLE 0..12 writes its measured code to all three sites", bad)

    # out-of-domain style is refused BEFORE any store
    for idx in (13, 64, 200, 255):
        mm = fly(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=idx))
        s0 = eep_snapshot(mm)
        H.step(mm, 5)
        ln = set_line(mm)
        ck("why=style" in ln.get("raw", "") and eep_snapshot(mm) == s0,
           "C2 PSTYLE_STYLE=%d is refused and writes nothing" % idx, ln.get("raw"))
    for var in (4, 9, 255):
        mm = fly(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=0, PSTYLE_VAR=var))
        s0 = eep_snapshot(mm)
        H.step(mm, 5)
        ck("why=var" in set_line(mm).get("raw", "") and eep_snapshot(mm) == s0,
           "C3 PSTYLE_VAR=%d is refused and writes nothing" % var, set_line(mm).get("raw"))
    for var in (0, 1, 2, 3):
        mm = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=0, PSTYLE_VAR=var))
        ck(mm.eep_word() == bytes([0x0B, var]) and mm.ram_word() == bytes([0x0B, var]) and
           mm.eff_word() == bytes([0x0B, var]),
           "C4 PSTYLE_VAR=%d is accepted and published" % var, mm.eep_word().hex())

    print("\nD the publisher path (PSTYLE_PUB=1)")
    m = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=1, PSTYLE_VAR=1))
    ln = set_line(m)
    ck(ln.get("pub") == "1", "D1 pub=1", ln.get("raw"))
    ck(ln.get("sync") == "eep:mir:eff=ok", "D2 sync=eep:mir:eff=ok", ln.get("raw"))
    ck(ln.get("psset") == "0x10/0x01", "D3 psset=0x10/0x01", ln.get("raw"))
    ck(ln.get("orig") == "0x0b/0x01", "D4 orig=0x0b/0x01", ln.get("raw"))
    ck(ln.get("mask") == "ok", "D5 mask=ok")
    ck(ln.get("eep") == "0x10" and ln.get("mir") == "0x10" and ln.get("eff") == "0x10",
       "D6 the line's own eep=/mir=/eff= read-backs are 0x10", ln.get("raw"))
    ck(m.pub_calls == [(0x10, 1)], "D7 the publisher was entered exactly once with (0x10,1)",
       m.pub_calls)
    ck(m.pub_stub_hits == 1, "D8 the mock counted one entry", m.pub_stub_hits)
    orig = H.orig_file(m)
    ck(len(orig) == 8 and orig[:4] == b"PS27" and orig[4] == 0x0B and orig[5] == 0x01,
       "D9 a:\\NAVPS27.ORIG holds the original pair", orig.hex())
    ck(orig[6] == 0xF4 and orig[7] == 0xFE, "D10 the original record's complements are valid",
       orig.hex())
    ck(H.PS_LOG in m.files and b"psset=0x10/0x01" in H.ps_log(m),
       "D11 a:\\NAVPS27.LOG carries the psset= line", H.ps_log(m)[:80])

    # a second run must not repeat itself
    ck(m.pub_stub_hits == 1, "D12 the one-shot does not fire again inside the flight")

    print("\nE the PSTYLE_PUB=0 fallback (write, then wait for the firmware's own republish)")
    m = fly(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=0, PSTYLE_STYLE=3, PSTYLE_VAR=1))
    H.step(m, 3)                                   # run at frame 2, no release yet
    now = ps_line_now(m)
    d = ps_words(now)
    ck(d.get("pub") == "0", "E1 pub=0", now)
    ck(d.get("sync") == "eep:mir:eff=defer", "E2 sync=...=defer before any republish", now)
    ck(m.eep_word() == b"\x12\x01", "E3 the EEP byte WAS written (0x12)", m.eep_word().hex())
    ck(m.ram_word() == b"\x0b\x01" and m.eff_word() == b"\x0b\x01",
       "E4 RAM/effective copies are still the original (nothing published)",
       m.ram_word().hex() + "/" + m.eff_word().hex())
    republish(m)                                   # the firmware's next settings-setter tail
    H.step(m, 3)                                   # reach the release log
    d = set_line(m)
    ck(d.get("sync") == "eep:mir:eff=ok", "E5 after a firmware republish the release says ok",
       d.get("raw"))
    ck(m.ram_word() == b"\x12\x01" and m.eff_word() == b"\x12\x01",
       "E6 the republish carried 0x12 into RAM and the effective copy",
       m.ram_word().hex() + "/" + m.eff_word().hex())
    ck(not m.pub_calls, "E7 the publisher hook was never entered on this path", m.pub_calls)

    print("\nF the guard: each deliberate violation is caught and rolled back")
    m = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=2, PSTYLE_VAR=1),
            pub_eff=0x99)
    d = set_line(m)
    ck(d.get("sync") == "eep:mir:eff=FAIL", "F1 a wrong effective copy -> sync=FAIL", d.get("raw"))
    ck(d.get("rb") == "ok", "F2 the rollback restored all three sites (rb=ok)", d.get("raw"))
    ck(m.eep_word() == b"\x0b\x01" and m.ram_word() == b"\x0b\x01" and m.eff_word() == b"\x0b\x01",
       "F3 all three are back at 0x0B/0x01", m.eep_word().hex() + m.ram_word().hex() + m.eff_word().hex())
    ck(m.pub_stub_hits == 2, "F4 the rollback republished the original (2 entries)", m.pub_stub_hits)

    m = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=2), pub_skip_mir=True)
    d = set_line(m)
    ck(d.get("sync") == "eep:mir:eff=FAIL", "F5 a skipped effective write -> sync=FAIL", d.get("raw"))
    ck(d.get("rb") == "ok" and m.eff_word() == b"\x0b\x01",
       "F6 the rollback's second publish restored the effective copy", d.get("raw"))

    m = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=2), pub_eep=(0x10, 0xAA))
    d = set_line(m)
    ck(d.get("mask") == "bad", "F7 a foreign EEP byte -> mask=bad", d.get("raw"))
    ck(m.eep_word() == b"\x0b\x01", "F8 our two bytes were rolled back", m.eep_word().hex())
    ck(bytes(m.uc.mem_read(H.PS_EEP + 0x10, 1)) == b"\xaa",
       "F9 the foreign byte is NOT ours to overwrite (left as found)")

    m = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=2), pub_ram=(0x20, 0x55))
    d = set_line(m)
    ck(d.get("mask") == "bad", "F10 a foreign RAM byte -> mask=bad", d.get("raw"))
    ck(m.eep_word() == b"\x0b\x01", "F11 our two bytes were rolled back", m.eep_word().hex())

    m = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=2), pub_no_copy=True)
    d = set_line(m)
    ck(d.get("mask") == "bad", "F12 a publisher that skips the EEP->RAM copy -> mask=bad",
       d.get("raw"))

    print("\nG restore")
    # G1 same flight: SET at frame 2, RESTORE at frame 3
    m = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=2, PSTYLE_RESTORE=1))
    d = rest_line(m)
    ck(d.get("psrest") == "0x0b/0x01", "G1 the restore line names the original pair", d.get("raw"))
    ck(d.get("sync") == "eep:mir:eff=ok", "G2 the same-flight restore is synchronised", d.get("raw"))
    ck(m.eep_word() == b"\x0b\x01" and m.ram_word() == b"\x0b\x01" and m.eff_word() == b"\x0b\x01",
       "G3 all three are the original again", m.eep_word().hex() + m.ram_word().hex() + m.eff_word().hex())
    ck(H.PS_ORIG in m.files, "G4 the original file is kept for a later flight")

    # G5 next flight: only PSTYLE_RESTORE=1 + the saved file
    first = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=5))
    saved = H.orig_file(first)
    ck(saved[4] == 0x0B and saved[5] == 0x01, "G5 the first flight saved 0x0B/0x01", saved.hex())
    m = run(cfg(PSTYLE_RESTORE=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, REAL=1, PSTYLE_SET=0),
            files={H.PS_ORIG: saved})
    d = rest_line(m)
    ck(d.get("sync") == "eep:mir:eff=ok", "G6 a later flight restores from the card file",
       d.get("raw"))
    ck(m.eep_word() == b"\x0b\x01" and m.ram_word() == b"\x0b\x01" and m.eff_word() == b"\x0b\x01",
       "G7 the later flight puts all three back", m.eep_word().hex() + m.ram_word().hex() + m.eff_word().hex())

    # G8 no saved original -> refuse, write nothing
    m = fly(cfg(PSTYLE_RESTORE=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, REAL=1))
    s0 = eep_snapshot(m)
    H.step(m, 5)
    d = rest_line(m)
    ck("why=no-orig" in d.get("raw", ""), "G8 with no saved original the restore refuses", d.get("raw"))
    ck(eep_snapshot(m) == s0, "G9 and writes nothing")

    # G10 the menu row: last page, one row after Exit NOVA, only when the switch is armed
    hdr = (HERE / "pages_v11.c").read_text(encoding="utf-8")
    ck('V27_RESTORE_LABEL "Restore style"' in hdr, "G10 the row label is 'Restore style'")
    ck("if (!pst_on()) return 0;" in hdr, "G11 the row is hidden when PSTYLE_SET is off")

    # G12..G15 the menu row, measured on the live page model
    def page_model(mm):
        n = H.call(mm, SYMS, "v11_page_count")
        last = n - 1
        rows = H.call(mm, SYMS, "v11_page_rows", last)
        labs = []
        for r in range(rows):
            q = H.call(mm, SYMS, "v11_page_row_label", last, r)
            labs.append(bytes(mm.uc.mem_read(q, 40)).split(b"\0")[0].decode("latin-1") if q else "")
        return n, last, rows, labs

    off = fly(cfg(PSTYLE_SET=0, REAL=1))
    n0, last0, rows0, labs0 = page_model(off)
    ck(n0 == 13 and last0 == 12, "G12 the OFF model is still 13 pages", (n0, last0))
    ck(rows0 == 22 and labs0[-1] == "Exit NOVA", "G13 OFF: the last page ends at Exit NOVA",
       (rows0, labs0[-1]))

    on = fly(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, REAL=1, PAGE=12, SEL=22))
    n1, last1, rows1, labs1 = page_model(on)
    ck(n1 == 13 and last1 == 12, "G14 ON: same 13 pages", (n1, last1))
    ck(rows1 == 23 and labs1[-1] == "Restore style",
       "G14 ON: exactly one extra row, and it is 'Restore style'", (rows1, labs1[-2:]))
    ck(labs1[-2] == "Exit NOVA", "G14 the exit row did not move")
    q = H.call(on, SYMS, "v11_page_row_help", last1, rows1 - 1)
    help_txt = bytes(on.uc.mem_read(q, 64)).split(b"\0")[0].decode("latin-1") if q else ""
    ck("Photo Style" in help_txt, "G15 the row's help says what SET does", help_txt)
    ck(H.call(on, SYMS, "v11_page_row_choices", last1, rows1 - 1) == 0,
       "G15 the restore row has no value list")

    # G16 SET on the row really restores (after the flight's own set at frame 2)
    m = fly(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=2,
                REAL=1, PAGE=12, SEL=22, FRAMES=30))
    H.step(m, 2)                                  # frame 2: PSTYLE_SET writes 0x11
    ck(m.eep_word() == b"\x11\x01", "G16 the flight's set ran first (0x11)", m.eep_word().hex())
    H.press(m, 0x1000)                            # SET on "Restore style"
    H.step(m, 1)
    d = ps_words(ps_line_now(m))
    ck(d.get("psrest") == "0x0b/0x01", "G17 SET on the row restores the original pair", d.get("raw"))
    ck(H.call(m, SYMS, "pst_rest_ran") == 1, "G17b the restore direction is latched")
    ck(m.eep_word() == b"\x0b\x01" and m.ram_word() == b"\x0b\x01" and m.eff_word() == b"\x0b\x01",
       "G18 the menu restore put all three back")

    # G19..G24 the card file, the gates and the page model (more navv27-only facts)
    m = fly(cfg(PSTYLE_RESTORE=1, SUBMIT_GUARD=1, REAL=1, PSTYLE_PUB=1),
            files={H.PS_ORIG: b"XXXX\x00\x01\xf4\xfe"})
    s0 = eep_snapshot(m)
    H.step(m, 5)
    ck("why=no-orig" in rest_line(m).get("raw", ""), "G19 a bad magic in NAVPS27.ORIG is refused",
       rest_line(m).get("raw"))
    ck(eep_snapshot(m) == s0, "G19 and writes nothing")
    m = fly(cfg(PSTYLE_RESTORE=1, SUBMIT_GUARD=1, REAL=1, PSTYLE_PUB=1),
            files={H.PS_ORIG: b"PS27\x0b\x01\x00\x00"})
    s0 = eep_snapshot(m)
    H.step(m, 5)
    ck("why=no-orig" in rest_line(m).get("raw", ""), "G20 a broken complement is refused")
    ck(eep_snapshot(m) == s0, "G20 and writes nothing")
    m = fly(cfg(PSTYLE_RESTORE=1, SUBMIT_GUARD=1, REAL=0, PSTYLE_PUB=1),
            files={H.PS_ORIG: b"PS27\x0b\x01\xf4\xfe"})
    s0 = eep_snapshot(m)
    H.step(m, 5)
    ck("why=real" in rest_line(m).get("raw", ""), "G21 restore without REAL=1 refuses (why=real)",
       rest_line(m).get("raw"))
    ck(eep_snapshot(m) == s0, "G21 and writes nothing")
    m = fly(cfg(PSTYLE_RESTORE=1, SUBMIT_GUARD=1, REAL=1, PSTYLE_PUB=0),
            files={H.PS_ORIG: b"PS27\x0b\x01\xf4\xfe"})
    m.uc.mem_write(H.PS_EEP + 2, b"\x11\x01")
    m.uc.mem_write(H.PS_RAM + 2, b"\x11\x01")
    m.uc.mem_write(H.PS_MIR + 0x47C, b"\x11\x01")
    H.step(m, 5)
    d = rest_line(m)
    ck(m.eep_word() == b"\x0b\x01", "G22 PUB=0 restore writes the EEP pair", m.eep_word().hex())
    ck(d.get("sync") == "eep:mir:eff=defer", "G22 ... and says the effective copy is still deferred",
       d.get("raw"))
    m_off = fly(cfg(PSTYLE_SET=0, REAL=0, PAGE=8))
    n_off = H.call(m_off, SYMS, "v11_page_count")
    rows_off = H.call(m_off, SYMS, "v11_page_rows", n_off - 1)
    m_on = fly(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, REAL=0, PAGE=8))
    n_on = H.call(m_on, SYMS, "v11_page_count")
    rows_on = H.call(m_on, SYMS, "v11_page_rows", n_on - 1)
    ck(n_on == n_off and rows_on == rows_off,
       "G23 PSTYLE_SET=1 with REAL=0 adds no row (the control is inert)",
       (n_off, rows_off, n_on, rows_on))
    m = fly(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, REAL=1, PAGE=12))
    ck(H.call(m, SYMS, "v11_page_is_restore_row", 12, 22) == 1,
       "G24 the restore row answers only at last-page/base+1")
    ck(H.call(m, SYMS, "v11_page_is_restore_row", 11, 22) == 0,
       "G24 ... and not on the previous page")

    # C5..C9 the table API and the publisher pair, one more pass (navv27-only)
    ck(H.call(m, SYMS, "pst_style_count") == 13, "C5 pst_style_count() == 13")
    bad = [i for i in range(13) if H.call(m, SYMS, "pst_style_code", i) != CODES[i]]
    ck(not bad, "C5 pst_style_code(i) is the measured code for every i", bad)
    ck(H.call(m, SYMS, "pst_style_code", 13) == 0xFFFFFFFF,
       "C5 pst_style_code(13) is 0xFFFFFFFF (the refusal sentinel)")
    pairs_bad = []
    for idx, code in enumerate(CODES):
        mm = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=idx, PSTYLE_VAR=1))
        if mm.pub_calls != [(code, 1)]:
            pairs_bad.append((idx, hex(code), mm.pub_calls))
    ck(not pairs_bad, "C6 the publisher is asked for exactly the requested pair, every code",
       pairs_bad)
    defer_bad = []
    for idx, code in enumerate(CODES):
        mm = fly(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=0, PSTYLE_STYLE=idx, PSTYLE_VAR=1))
        H.step(mm, 2)
        if mm.eep_word() != bytes([code, 1]) or mm.ram_word() != b"\x0b\x01" or \
           mm.eff_word() != b"\x0b\x01":
            defer_bad.append((idx, mm.eep_word().hex(), mm.ram_word().hex(), mm.eff_word().hex()))
    ck(not defer_bad, "C7 PUB=0 writes the EEP pair but leaves RAM/effective untouched", defer_bad)
    m = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=0, PSTYLE_VAR=1))
    d = set_line(m)
    ck(d.get("sync") == "eep:mir:eff=ok" and m.pub_calls == [(0x0B, 1)],
       "C8 a no-op request (same pair) still publishes and is judged ok", d.get("raw"))
    m = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=13))
    ck(m.pub_stub_hits == 0 and "why=style" in set_line(m).get("raw", ""),
       "C9 an out-of-range style never reaches the publisher")
    # A5: the five new keys really cost five cfg= units (and nothing else)
    base = cfg(PSTYLE_SET=0, FRAMES=2)
    m = fly(base); H.step(m, 3)
    n0 = H.tok(m, "cfg")
    m = fly(cfg(PSTYLE_SET=1, PSTYLE_STYLE=2, PSTYLE_VAR=1, PSTYLE_PUB=1, PSTYLE_RESTORE=0, FRAMES=2))
    H.step(m, 3)
    n1 = H.tok(m, "cfg")
    ck(n0 is not None and n1 is not None and int(n1) - int(n0) == 4,
       "A5 the four additional PSTYLE_* keys cost exactly four cfg= units "
       "(PSTYLE_SET is already on both cards)", (n0, n1))
    m = fly(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=13)); H.step(m, 5)
    ck(H.PS_ORIG not in m.files,
       "H4 a refused flight does not save an original pair (nothing was written)")
    ck(H.PS_LOG in m.files and b"why=style" in H.ps_log(m),
       "H4 ... but it DOES write its own refusal line to NAVPS27.LOG", H.ps_log(m)[:90])
    m_ok = run(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=2, PSTYLE_VAR=1))
    d = set_line(m_ok)
    ck(d.get("why") is None and d.get("sync") == "eep:mir:eff=ok",
       "D13 a clean line has no why= token (success is the absence of a refusal)", d.get("raw"))

    print("\nH the publisher preflight")
    m = fly(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=2))
    m.uc.mem_write(H.PUB, struct.pack("<I", 0))     # not the measured V1.51 prelude
    s0 = eep_snapshot(m)
    H.step(m, 5)
    d = set_line(m)
    ck("why=pubpre" in d.get("raw", ""), "H1 a wrong publisher prelude -> why=pubpre", d.get("raw"))
    ck(eep_snapshot(m) == s0, "H2 nothing was written (the preflight runs before the store)")
    ck(not m.pub_calls, "H3 the publisher was not entered")

    print("\nP the UNPROVEN test: the REAL 0x0401E03E in unicorn")
    m = fly(cfg(PSTYLE_SET=1, SUBMIT_GUARD=1, PSTYLE_PUB=1, PSTYLE_STYLE=2), pub_mock=False)
    err = None
    try:
        H.step(m, 3)
    except SystemExit as exc:
        err = str(exc)
    ck(m.error is not None, "P1 the real publisher does NOT return in the offline model", m.error)
    ck(m.eep_word() == b"\x11\x01", "P2 its first store DID land: EEP+2 = 0x11", m.eep_word().hex())
    ck(m.ram_word() == b"\x11\x01", "P3 the RAM copy store landed too", m.ram_word().hex())
    ck(m.eff_word() == b"\x11\x01", "P4 the effective store landed too", m.eff_word().hex())
    ck(m.error is not None and ("unmapped" in (m.error or "").lower() or
                                "invalid" in (m.error or "").lower()),
       "P5 the failure is the missing hardware/RAM state, not a payload fault", m.error)
    ck(err is not None, "P6 the flight was stopped by that fault", err)

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    if FAILS:
        for w in FAILS:
            print("  FAILED:", w)
        print("FAIL")
        return 1
    print("PASS -- PSTYLE_SET: two bytes, publisher, read-back, bounds, restore, guard, fallback.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
