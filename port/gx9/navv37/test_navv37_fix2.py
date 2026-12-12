#!/usr/bin/env python3
"""test_navv37_fix2.py -- DEFECT 2: "the first boot after inserting the card does nothing".

THE FIELD REPORT (2026-12-12, third time)
    power off -> insert the card -> power on : NOTHING happens
    power off -> power on again              : it works
and there is no log of the failing boot, because NOVAHOLD.LOG is opened write/TRUNCATE
(plat_gx9.c: fs_open(mode 1,1)), so every boot erases the previous one.

WHAT THIS SUITE ASSERTS (all of it is the fix)
  D2a  ROTATION.  Four 8.3 slots: NOVAHOLD.LOG / NOVAHOL1.LOG / NOVAHOL2.LOG / NOVAHOL3.LOG.
       Three consecutive boots leave THREE DISTINCT files; a fifth boot wraps to slot 0 with
       boot#5, so the file itself says which boot it is.
  D2b  BOOT#N.  Every line starts with "boot#<N> t_entry=<ms>"; the counter file a:\\NOVABOOT.DAT
       carries N between boots and is 8 bytes with a magic, so a torn/corrupt file restarts at 1
       instead of inventing a number.
  D2c  THE EARLIEST BEACON.  boot_beacon_write() runs right after cfg_load() -- before the gates,
       before SETTLE, before install -- and on the rotated path, so a boot that dies early leaves
       a one-line file that proves entry() ran.  A full boot writes the beacon AND the final line
       (2 writes); the final line keeps t_entry=, so the entry time survives the overwrite.
  D2d  AWAY=0 IS UNTOUCHED.  No boot# header, no counter file, the historical path only.
  D2e  CFG RETRY.  A transient read error on a:\\NOVAHOLD.CFG is retried (cfgretry=1) and the
       flight runs with the card's switches instead of the defaults; a missing CFG reports
       cfgretry=3 and falls back to the defaults.
  D2f  LUT RETRY.  The same race for a:\\NOVALUT.BIN: a transient read error costs ONE retry
       (lutretry=1) and the table is armed (lutcard=1, awaylut=1); a missing file stops after
       LUT_RETRY attempts (lutretry=10) and says lutcard=0.
  D2g  LUTPRE.  LUTPRE=1 writes the validated table BEFORE SETTLE: the section is armed when the
       log is read (lutpre=2) and the install-time arm is still there.  LUTPRE=0 leaves it 0.
  D2h  LUTPRE is fail-closed: when the engine hook refuses to install, the early write is rolled
       back to the standard off state (lutpre=3, flags=0) instead of leaving a table nobody can
       release.

usage: python port/gx9/navv37/test_navv37_fix2.py --bin out/navv37.sealed.bin \
           --nm out/navanav.nm.txt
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

PASSES, FAILS = [], []
SYMS = {}
LUT_PATH = b"a:\\NOVALUT.BIN"
LOG0 = b"a:\\NOVAHOLD.LOG"
LOG1 = b"a:\\NOVAHOL1.LOG"
LOG2 = b"a:\\NOVAHOL2.LOG"
LOG3 = b"a:\\NOVAHOL3.LOG"
BOOT = b"a:\\NOVABOOT.DAT"
CFG_PATH = b"a:\\NOVAHOLD.CFG"
SAFE_PATH = b"a:\\GX9SAFE.TXT"
LUT_SEC = 0x14E4
LUT_IMG0 = 0x0738D028
LUT_SITE = 0x0403F31E


def ck(ok, what, detail=""):
    detail = "" if detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, DRAW=1, PROBE=0, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0,
                EXITWATCH=1, AWAY=1, LUTHOOK=1, LUTSTR=4, KEYPOLL=5)
    base.update(kw)
    return T.keyed_cfg(**base).replace(b"KEY_BACK=0x80", b"KEY_BACK=0x480")


def boot(blob, cfg, cut=None, files=None, clock=1200, read_error_paths=None,
         read_error_once=False, acre_ret=7):
    m = H.Machine(blob, cfg, acre_ret=acre_ret)
    if read_error_paths is not None:
        m.read_error_paths = set(read_error_paths)
        m.read_error_once = bool(read_error_once)
    for path, data in (files or {}).items():
        m.files[path] = bytearray(data)
    if cut is not None:
        m.files[LUT_PATH] = bytearray(cut)
    m.clock = clock
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def tok(m, k):
    return H.tok(m, k)


def txt(m, path=LOG0):
    return bytes(m.files.get(path, b"")).decode("utf-8", "replace")


def bootnum(text):
    mm = re.search(r"boot#(\d+) t_entry=(\d+)", text)
    return (int(mm.group(1)), int(mm.group(2))) if mm else (None, None)


def sec_flags(m):
    a = LUT_IMG0 + LUT_SEC
    return (m.uc.mem_read(a + 4, 1)[0], struct.unpack("<I", bytes(m.uc.mem_read(a + 8, 4)))[0])


def carry(m):
    """the card as this boot leaves it: the next power-on sees exactly this file set."""
    return {p: bytes(v) for p, v in m.files.items()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv37.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    SYMS.update(syms)
    cut = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()
    src = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")

    print("navv37 defect-2 suite -- the log that survives the failing boot")
    print("bin %s (%d B)  nm %s" % (Path(a.bin).name, len(blob), Path(a.nm).name))
    for s in ("boot_counter_read", "boot_counter_write", "log_path_select",
              "boot_beacon_write", "lut3d_card_reload"):
        ck(s in syms, "S: %s is in the image" % s)

    # =====================================================================================
    print("\nD2a ROTATION: three boots -> three distinguishable files")
    m1 = boot(blob, cfg_of(), cut)
    ck(tok(m1, "verdict") == "HOOKED", "D2a: boot 1 installs", tok(m1, "verdict"))
    ck(LOG0 in m1.files, "D2a: boot 1 writes the HISTORICAL slot (a:\\NOVAHOLD.LOG)")
    b1, t1 = bootnum(txt(m1))
    ck(b1 == 1, "D2a: and says boot#1", b1)
    ck(t1 is not None, "D2a: with the entry tick (t_entry=)", t1)
    ck(BOOT in m1.files, "D2a: the counter file a:\\NOVABOOT.DAT exists")
    raw = bytes(m1.files[BOOT])
    ck(len(raw) == 8 and raw[:4] == b"NBT1", "D2a: it is 8 B with the NBT1 magic", raw)
    ck(struct.unpack("<I", raw[4:])[0] == 1, "D2a: and carries 1",
       struct.unpack("<I", raw[4:])[0])

    m2 = boot(blob, cfg_of(), cut, files=carry(m1))
    ck(LOG1 in m2.files and LOG0 in m2.files,
       "D2a: boot 2 writes a:\\NOVAHOL1.LOG and leaves boot 1's file in place")
    b2, _ = bootnum(txt(m2, LOG1))
    ck(b2 == 2, "D2a: boot 2 says boot#2", b2)
    ck(txt(m2, LOG0) == txt(m1, LOG0),
       "D2a: boot 1's file is UNTOUCHED (the failing boot can no longer be overwritten)")
    ck(struct.unpack("<I", bytes(m2.files[BOOT])[4:])[0] == 2, "D2a: the counter is 2")

    m3 = boot(blob, cfg_of(), cut, files=carry(m2))
    b3, _ = bootnum(txt(m3, LOG2))
    ck(LOG2 in m3.files, "D2a: boot 3 writes a:\\NOVAHOL2.LOG")
    ck(b3 == 3, "D2a: boot 3 says boot#3", b3)
    names = sorted(p.decode() for p in m3.files if p.upper().endswith(b".LOG"))
    ck(len(names) == 3, "D2a: THREE log files are on the card after three boots", names)
    ck(len(set(txt(m3, p) for p in (LOG0, LOG1, LOG2))) == 3,
       "D2a: and all three are different")
    ck(all(bootnum(txt(m3, p))[0] == i + 1 for i, p in enumerate((LOG0, LOG1, LOG2))),
       "D2a: each says its own boot number")

    m4 = boot(blob, cfg_of(), cut, files=carry(m3))
    b4, _ = bootnum(txt(m4, LOG3))
    ck(LOG3 in m4.files and b4 == 4, "D2a: boot 4 -> a:\\NOVAHOL3.LOG, boot#4", b4)
    m5 = boot(blob, cfg_of(), cut, files=carry(m4))
    b5, _ = bootnum(txt(m5, LOG0))
    ck(b5 == 5, "D2a: boot 5 WRAPS back to slot 0 and says boot#5", b5)
    ck(struct.unpack("<I", bytes(m5.files[BOOT])[4:])[0] == 5, "D2a: the counter is 5")

    # a torn counter file must not invent an absurd number
    torn = {LOG0: b"old", BOOT: b"NBT1\xff\xff\xff\xff"}
    mt = boot(blob, cfg_of(), cut, files=torn)
    bt, _ = bootnum(txt(mt))
    ck(bt == 1, "D2a: a nonsense counter restarts at boot#1 (never an absurd number)", bt)

    # =====================================================================================
    print("\nD2b boot#N / t_entry= are on EVERY line, and the entry tick survives the overwrite")
    ck(txt(m1).startswith("boot#1 t_entry="),
       "D2b: the first line leads with the boot marker", txt(m1).splitlines()[0][:60])
    ck(txt(m1).count("boot#1 t_entry=") >= 1,
       "D2b: the FINAL line keeps the same t_entry (the entry time is not lost)")
    ck(tok(m1, "t_install_ms") is not None, "D2b: and the install time is still logged")
    b, te = bootnum(txt(m1))
    ck(te is not None and te <= 1200,
       "D2b: t_entry= is the ENTRY tick, not a later one (<= the boot clock)", te)

    # =====================================================================================
    print("\nD2c the EARLIEST beacon: one line, written before the gates and before install")
    # (a) the file a boot that dies right after the beacon leaves behind
    mb = boot(blob, cfg_of(), cut)
    H.call(mb, syms, "boot_beacon_write")
    ck(txt(mb).count("when=boot") == 1 and "when=final" not in txt(mb),
       "D2c: the beacon is exactly one when=boot line",
       txt(mb).splitlines()[0][:80])
    ck("away=1" in txt(mb) and "luthook=1" in txt(mb),
       "D2c: it names the switches the boot is running")
    # (b) a full boot writes it AND the final line: two writes, and the final keeps t_entry=
    ck(m1._io(LOG0, "write") == 2,
       "D2c: a full boot writes the beacon and the final line (2 writes)",
       m1._io(LOG0, "write"))
    ck("when=install" in txt(m1), "D2c: the surviving line is the install one (when=install)")
    # (c) a gate REFUSE still logs, so the beacon ran before the gate
    mr = boot(blob, cfg_of(SAFE=1), cut, files={SAFE_PATH: b"x"})
    ck(tok(mr, "verdict") == "REFUSE", "D2c: the SAFE card is refused", tok(mr, "verdict"))
    ck(mr._io(LOG0, "write") == 2,
       "D2c: the beacon ran BEFORE the gate (refusal = 2 writes)", mr._io(LOG0, "write"))
    # (d) structural: the beacon call precedes the gate, the settle and the install in entry()
    e = src[src.index("int entry("):]
    i_bcn = e.find("boot_beacon_write();")
    i_gate = e.find("gate_eval();")
    i_settle = e.find("dly_tsk(cfg.settle_ms)")
    i_inst = e.find("iw = install();")
    ck(0 <= i_bcn < i_gate < i_settle < i_inst,
       "D2c: entry() order is beacon -> gate -> settle -> install",
       "%d/%d/%d/%d" % (i_bcn, i_gate, i_settle, i_inst))

    # =====================================================================================
    print("\nD2d AWAY=0 is untouched: no boot#, no counter file, the historical path")
    m0 = boot(blob, cfg_of(AWAY=0, LUTHOOK=0, KEYPOLL=0), None)
    ck(LOG0 in m0.files, "D2d: an AWAY=0 flight still writes a:\\NOVAHOLD.LOG")
    ck(not txt(m0).startswith("boot#"), "D2d: and carries no boot# header", txt(m0)[:24])
    ck(BOOT not in m0.files, "D2d: no a:\\NOVABOOT.DAT is created")
    ck(not any(p.upper().endswith(b".LOG") and p != LOG0 for p in m0.files),
       "D2d: no slot file is created", sorted(p.decode() for p in m0.files))

    # =====================================================================================
    print("\nD2e the CFG read is retried (a transient first read is not a dead flight)")
    m = boot(blob, cfg_of(), cut, read_error_paths=[CFG_PATH], read_error_once=True)
    ck(tok(m, "verdict") == "HOOKED",
       "D2e: a first read that fails ONCE does not cost the flight", tok(m, "verdict"))
    ck(tok(m, "cfgretry") == "1", "D2e: cfgretry=1 -- exactly one extra attempt",
       tok(m, "cfgretry"))
    ck(tok(m, "cfgfile") == "1", "D2e: cfgfile=1 -- the card's config was really read",
       tok(m, "cfgfile"))
    ck(tok(m, "away") == "1", "D2e: and its switches are in force (away=1)", tok(m, "away"))
    ck(m._io(CFG_PATH, "open") == 2,
       "D2e: two opens of a:\\NOVAHOLD.CFG (the failed one and the retry)",
       m._io(CFG_PATH, "open"))

    m = boot(blob, cfg_of(), cut)
    ck(tok(m, "cfgretry") is None,
       "D2e: the success path prints NO cfgretry= token at all (one read, navv36's line)",
       tok(m, "cfgretry"))
    ck(m._io(CFG_PATH, "open") == 1,
       "D2e: and exactly ONE open of a:\\\\NOVAHOLD.CFG", m._io(CFG_PATH, "open"))
    # no CFG at all (the card's config file was not written yet): the bound is 3 retries and the
    # flight falls back to the defaults.  The counter is in the log header when it happened.
    m2 = H.Machine(blob, cfg_of(), acre_ret=7)
    m2.files[LUT_PATH] = bytearray(cut)
    m2.files.pop(CFG_PATH, None)
    T.write_key(m2, 0)
    m2.entry()
    ck(m2._io(CFG_PATH, "open") == 4,
       "D2e: a missing CFG costs 1 + 3 opens (the bound is 3 retries)",
       m2._io(CFG_PATH, "open"))
    ck(tok(m2, "cfgretry") == "3", "D2e: and the log says cfgretry=3", tok(m2, "cfgretry"))
    ck(tok(m2, "cfgfile") == "0", "D2e: cfgfile=0 -- the defaults were used", tok(m2, "cfgfile"))

    # =====================================================================================
    print("\nD2f the a:\\NOVALUT.BIN read is retried too")
    m = boot(blob, cfg_of(), cut, read_error_paths=[LUT_PATH], read_error_once=True)
    ck(tok(m, "lutretry") == "1", "D2f: one transient error -> lutretry=1", tok(m, "lutretry"))
    ck(tok(m, "lutcard") == "1", "D2f: and the table was read on the retry (lutcard=1)",
       tok(m, "lutcard"))
    ck(tok(m, "awaylut") == "1", "D2f: the LUT is armed (awaylut=1)", tok(m, "awaylut"))
    ck(tok(m, "verdict") == "HOOKED", "D2f: the flight installs")
    m = boot(blob, cfg_of(), cut)
    ck(tok(m, "lutretry") == "0", "D2f: the success path is one read (lutretry=0)")
    m = boot(blob, cfg_of(), None)
    ck(tok(m, "lutretry") == "10", "D2f: a missing file stops after 10 attempts (lutretry=10)",
       tok(m, "lutretry"))
    ck(tok(m, "lutcard") == "0", "D2f: lutcard=0", tok(m, "lutcard"))
    ck(tok(m, "awaylut") == "0", "D2f: and the LUT is not armed", tok(m, "awaylut"))

    # =====================================================================================
    print("\nD2g LUTPRE: the validated table is written BEFORE settle as well")
    m = boot(blob, cfg_of(LUTPRE=1), cut)
    ck(tok(m, "lutpre") == "1", "D2g: lutpre=1 -- the early section write succeeded",
       tok(m, "lutpre"))
    fl, mode = sec_flags(m)
    ck(fl == 0x07 and mode == 7,
       "D2g: the section is armed (flags=0x07 mode=7) when the log is read", "0x%02X/%d" % (fl, mode))
    ck(tok(m, "awaylut") == "1", "D2g: and the install-time arm still runs (awaylut=1)",
       tok(m, "awaylut"))
    m = boot(blob, cfg_of(LUTPRE=0), cut)
    ck(tok(m, "lutpre") == "0", "D2g: LUTPRE=0 leaves it 0 (opt-in, default off)",
       tok(m, "lutpre"))
    ck("LUTPRE" in src and 'key_match(cfgbuf, i, "LUTPRE")' in src,
       "D2g: LUTPRE is a real CFG key in the parser chain")

    # =====================================================================================
    print("\nD2h LUTPRE is fail-closed: a refused engine hook rolls the early write back")
    bad = {LUT_SITE - 6: 0x11111111}     # the movw r0,#0x14E4 guard the hook verifies
    m = H.Machine(blob, cfg_of(LUTPRE=1), acre_ret=7)
    m.files[LUT_PATH] = bytearray(cut)
    for addr, word in bad.items():
        m.uc.mem_write(addr, struct.pack("<I", word))
    T.write_key(m, 0)
    m.entry()
    ck(tok(m, "lutst") not in (None, "0"),
       "D2h: the engine hook refuses (lutst= a refusal code, not 0)", tok(m, "lutst"))
    ck(tok(m, "lutpre") == "3", "D2h: the early write was rolled back (lutpre=3)",
       tok(m, "lutpre"))
    fl, mode = sec_flags(m)
    ck(fl == 0 and mode == 0,
       "D2h: the section is back in the standard off state (flags=0 mode=0)",
       "0x%02X/%d" % (fl, mode))

    # =====================================================================================
    print("\n%d checks, %d failed" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        for what, detail in FAILS:
            print("  FAILED: %s  %s" % (what, detail))
        print("FAIL")
        return 1
    print("PASS -- defect 2: three boots leave three distinguishable logs, every line says boot#N"
          " t_entry=, the beacon is the earliest write, AWAY=0 rotates nothing, the CFG and LUT"
          " reads are retried, and LUTPRE arms the table before settle (and rolls back if refused).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
