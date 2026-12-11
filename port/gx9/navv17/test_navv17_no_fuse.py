#!/usr/bin/env python3
"""test_navv17_no_fuse.py -- the navv17 "no persistent fuse" suite, on the REAL sealed payload.

WHAT THIS SUITE HAS TO PROVE (reports/navv17-decision.md)
  A  REMOVAL: no code path opens, reads, writes or removes A:\\GX9BOOT.RUN, A:\\GX9FAIL.LOG or
     A:\\GX9FUSE.RESET.  A navv16 card carrying fail=3 (or any of 20+ damage shapes) boots navv17
     and installs normally.  This is the property that makes a false lock impossible: the state
     that used to be able to refuse a flight no longer exists.
  B  POWER CUTS: every persistent write navv17 still makes is either (a) a log no decision reads or
     (b) a settings file whose parser is fail-closed.  A torn tail at any tested byte N must leave
     the NEXT boot installing.  The matrix boots the real image with the torn prefix as the card.
  C  RAM DEADLINE: if the first display callback arrives >= 30 s after install(), the payload
     restores every site and lets the frame pass (late=1).  Before 30 s it holds normally.  This is
     pure RAM: there is no file to tear and no cross-boot state to false-lock.
  D  SAFE / IDGATE still work and are pure reads: a corrupted SAFE content still stops; a bad
     firmware version refuses this flight with zero writes.
  E  STATIC: the fuse module and its card paths are gone from the sources and the binary; cardgate
     has no writer; the deadline constant is 30000.

The suite counts its own assertions and fails below 200.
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

import navv17_harness as N            # noqa: E402
import test_novanav_keys as T         # noqa: E402

H = T.H
PASSES, FAILS = [], []
MIN_ASSERTIONS = 200


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, PROBE=0, DRAW=1, INTACT=0, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def boot(payload, cfg, files=None, plant=None, **kw):
    """one flight; `plant` is [(addr, bytes)] written before entry (for IDGATE tests)."""
    m = N.GateMachine(payload, cfg, **kw)
    for path, data in (files or {}).items():
        m.files[path] = bytearray(data)
    for addr, data in (plant or []):
        m.uc.mem_write(addr, data)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


FUSE_PATHS = (N.FUSE_PATH, N.LOG_PATH, N.RESET_PATH, N.RESET_DONE_PATH)
PAYLOAD_LOG = b"a:\\NOVAHOLD.LOG"


def fuse_io(m):
    return {p: m._io(p) for p in FUSE_PATHS}


def io_zero(io):
    return all(v == 0 for d in io.values() for v in d.values())


def installed(m):
    return m.u32(N.FUNNEL) != N.FUNNEL_ORIG


def refused(m):
    return N.logtok(m.logtext(), "verdict") == "REFUSE"


def words(m):
    return m.site_words()


# ---- deterministic fixture bytes ---------------------------------------------------------------
def legacy(fail=3, stage=0, seq=1, boot=1, ver=1):
    return N.slot_pack(seq=seq, boot=boot, fail=fail, stage=stage, ver=ver)


def dual(fail=3, stage=0, seq=9, boot=9, both=True):
    return N.fuse_record(boot=boot, fail=fail, stage=stage, seq=seq, both=both)


def det(n, seed=0x17):
    return bytes(((i * 37 + seed + (i >> 3)) & 0xFF) for i in range(n))


def damage_shapes():
    """(name, {card path: bytes}); all are states a navv16 card / a torn write can leave."""
    log3 = N.log_pack((1, N.LOG_ARMED), (2, N.LOG_ARMED), (3, N.LOG_ARMED))
    return [
        ("no fuse files at all", {}),
        ("RUN 0 B", {N.FUSE_PATH: b""}),
        ("RUN 1 B", {N.FUSE_PATH: b"A"}),
        ("RUN 32 B zeros", {N.FUSE_PATH: bytes(32)}),
        ("RUN 63 B zeros", {N.FUSE_PATH: bytes(63)}),
        ("RUN 64 B legacy fail=3", {N.FUSE_PATH: legacy(3, 0)}),
        ("RUN 64 B legacy READY fail=0", {N.FUSE_PATH: legacy(0, 2)}),
        ("RUN 64 B random", {N.FUSE_PATH: det(64)}),
        ("RUN 100 B (slot fail=2 + tail)", {N.FUSE_PATH: legacy(2, 2) + bytes(36)}),
        ("RUN 127 B zeros", {N.FUSE_PATH: bytes(127)}),
        ("RUN 128 B zeros", {N.FUSE_PATH: bytes(128)}),
        ("RUN 128 B 0xFF", {N.FUSE_PATH: b"\xff" * 128}),
        ("RUN 128 B random", {N.FUSE_PATH: det(128)}),
        ("RUN dual-slot fail=3 both", {N.FUSE_PATH: dual(3, 0)}),
        ("RUN dual-slot fail=3 one good slot", {N.FUSE_PATH: dual(3, 0, both=False)}),
        ("RUN dual-slot ARMED fail=0", {N.FUSE_PATH: dual(0, 1)}),
        ("RUN 4096 B random", {N.FUSE_PATH: det(4096)}),
        ("LOG 3 ARMED rows", {N.LOG_PATH: log3}),
        ("LOG 48 B garbage", {N.LOG_PATH: det(48, 3)}),
        ("LOG + RUN fail=3", {N.LOG_PATH: log3, N.FUSE_PATH: dual(3, 0)}),
        ("RESET file", {N.RESET_PATH: b"reset me"}),
        ("RESET + .DONE", {N.RESET_PATH: b"r", N.RESET_DONE_PATH: b"done"}),
        ("all three at once", {N.RESET_PATH: b"r", N.LOG_PATH: log3, N.FUSE_PATH: dual(3, 0)}),
    ]


# ---- A: stale state is inert ------------------------------------------------------------------
def section_removal(payload):
    print("\nA. stale navv16 state is INERT (no path can refuse from it)")
    shapes = damage_shapes()
    ck(len(shapes) >= 20, "A: the damage matrix has at least 20 shapes", "%d" % len(shapes))
    for name, files in shapes:
        for fuse in (1, 0):
            m = boot(payload, cfg_of(FUSE=fuse), files=files)
            before = {p: bytes(m.files[p]) for p in files}
            ck(installed(m), "A/%s/FUSE=%d: the flight installed (no false lock)" % (name, fuse))
            ck(not refused(m), "A/%s/FUSE=%d: verdict is not REFUSE" % (name, fuse))
            ck(io_zero(fuse_io(m)), "A/%s/FUSE=%d: zero fuse-file I/O" % (name, fuse))
            ck(all(bytes(m.files.get(p, b"")) == before[p] for p in files),
               "A/%s/FUSE=%d: the planted bytes were not touched" % (name, fuse))
            if fuse:
                ck("fuse=retired" in m.logtext(),
                   "A/%s: FUSE=1 is only the word fuse=retired" % name)
            else:
                ck("fuse=" not in m.logtext(),
                   "A/%s: FUSE=0 prints no fuse= field" % name)
            ck("refuse=fuse" not in m.logtext() and "reset=put" not in m.logtext(),
               "A/%s: the log carries no fuse refusal / reset instruction" % name)
    # a valid navv16 fail=3 card must not even be read: the counters are the proof
    m = boot(payload, cfg_of(FUSE=1), files={N.FUSE_PATH: dual(3, 0)})
    ck(fuse_io(m)[N.FUSE_PATH] == {"open": 0, "read": 0, "write": 0, "close": 0, "remove": 0},
       "A: a fail=3 record is never even opened")


# ---- B: power-cut matrix on the writes that remain --------------------------------------------
def cut_points(n, dense=64, step=16):
    pts = set(range(0, min(n, dense) + 1))
    pts.update(range(max(0, n - dense), n + 1))
    pts.update(range(0, n + 1, step))
    pts.update((0, 1, n // 4, n // 2, 3 * n // 4, n - 1, n))
    return sorted(p for p in pts if 0 <= p <= n)


def section_power_cuts(payload):
    print("\nB. power-cut matrix: every tested torn tail still boots into HOOKED")
    base = boot(payload, cfg_of(DRAW=0, FUSE=1))
    full_log = bytes(base.files[PAYLOAD_LOG])
    L = len(full_log)
    ck(L > 0, "B: the reference install log is non-empty", "%d B" % L)
    pts = cut_points(L)
    ck(len(pts) >= 100, "B: the log cut matrix covers >=100 byte positions", "%d of %d" % (len(pts), L))
    for n in pts:
        m = boot(payload, cfg_of(DRAW=0, FUSE=1), files={PAYLOAD_LOG: full_log[:n]})
        ok = installed(m) and not refused(m) and io_zero(fuse_io(m))
        ck(ok, "B/log cut at %d/%d B: next boot installs, no fuse I/O" % (n, L))
        if not ok:
            print("      verdict=%r why=%r" % (N.logtok(m.logtext(), "verdict"),
                                               N.logtok(m.logtext(), "why")))
    # the settings file: every prefix of a real NOVAUI.CFG, all byte positions
    full_cfg = b"LANG_IDX=1\nMENU_STYLE=0\nS9_GUIDE=1\nACCENT=2\n"
    ck(len(full_cfg) == 44, "B: the reference NOVAUI.CFG is 44 B", "%d" % len(full_cfg))
    for n in range(len(full_cfg) + 1):
        m = boot(payload, cfg_of(DRAW=0, FUSE=1),
                 files={b"a:\\NOVAUI.CFG": full_cfg[:n]})
        ok = installed(m) and not refused(m) and io_zero(fuse_io(m))
        ck(ok, "B/cfg cut at %d/%d B: next boot installs, no fuse I/O" % (n, len(full_cfg)))
    # a torn LOG is not read at all: the reader census is a static proof (section E), but also
    # assert here that the log bytes are rewritten (the log is evidence, not state).
    m = boot(payload, cfg_of(DRAW=0, FUSE=1), files={PAYLOAD_LOG: b"NAV"})
    ck(bytes(m.files[PAYLOAD_LOG]).startswith(b"NOVA-GX9"),
       "B: a torn log is simply overwritten with a fresh install line")


# ---- C: the RAM first-frame deadline -----------------------------------------------------------
def section_deadline(payload):
    print("\nC. the 30 s first-frame deadline is pure RAM and never false-locks")
    ref = boot(payload, cfg_of(DRAW=1, HOOK=0))
    refwords = words(ref)
    ck(refwords["funnel"] == N.FUNNEL_ORIG, "C: the reference probe left the funnel pristine")

    m = boot(payload, cfg_of(DRAW=1))
    ck(installed(m), "C: a normal flight installs the hook")
    ck("late=1" not in m.logtext(), "C: a normal flight does not print late=1")
    m.clock += 30001
    m.wrapper()                                    # the FIRST exchange arrives too late
    txt = m.logtext()
    ck(N.logtok(txt, "late") == "1", "C: a first exchange at +30 s sets late=1")
    ck(N.logtok(txt, "verdict") == "HOOKED-THEN-RELEASED",
       "C: the late flight logs HOOKED-THEN-RELEASED")
    ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG, "C: the late flight restores the funnel")
    # the stub slot is a COPY of the trampoline, not a firmware site to restore: a HOOK=0 probe
    # leaves it 0xFFFFFFFF while an installing flight copies the stub there.  Compare the real
    # sites only (funnel / mute / UI / OSD / LUT).
    def sites(m):
        return {k: v for k, v in words(m).items() if k != "stub0"}
    ck(sites(m) == sites(ref), "C: every firmware site is back to the probe reference",
       str({k: (hex(sites(m)[k]), hex(sites(ref)[k])) for k in sites(ref)
            if sites(m)[k] != sites(ref)[k]})[:160])
    ck("rel=0" in txt, "C: the release wrote its bytes back and read them (rel=0)")
    ck(io_zero(fuse_io(m)), "C: the deadline performed zero fuse-file I/O")

    # before the deadline the hook holds; the deadline is first-exchange only
    m = boot(payload, cfg_of(DRAW=1))
    m.clock += 29999
    m.wrapper()
    ck(installed(m), "C: a first exchange at +29.999 s still holds the hook")
    ck("late=1" not in m.logtext(), "C: ...and prints no late=1")
    m.clock += 30001                                # now +60 s, but this is the SECOND exchange
    m.wrapper()
    ck(installed(m), "C: the deadline does not fire on a later exchange")
    ck("late=1" not in m.logtext(), "C: ...and still no late=1")

    # exact boundary: >= 30000, tested on a fresh flight
    m = boot(payload, cfg_of(DRAW=1))
    m.clock += 30000
    m.wrapper()
    ck(N.logtok(m.logtext(), "late") == "1", "C: exactly +30.000 s fires the deadline (>=)")
    ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG, "C: the boundary flight restored the funnel")

    # HOLD budget and deadline are independent: a 1-filter flight releases via FRAMES, never late
    m = boot(payload, cfg_of(DRAW=1, FRAMES=1))
    m.wrapper()
    m.wrapper()
    ck(N.logtok(m.logtext(), "verdict") == "HOOKED-THEN-RELEASED",
       "C: FRAMES=1 releases on the second exchange")
    ck("late=1" not in m.logtext(), "C: ...and that release is not the deadline")


# ---- D: SAFE / IDGATE are read-only and still work --------------------------------------------
def section_safe_idgate(payload):
    print("\nD. SAFE and IDGATE survive, both read-only")
    m = boot(payload, cfg_of(SAFE=1, FUSE=1), files={N.SAFE_PATH: b"stop"})
    ck(refused(m) and N.logtok(m.logtext(), "refuse") == "safefile",
       "D: SAFE refuses with refuse=safefile")
    ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG, "D: SAFE installed nothing")
    ck(io_zero(fuse_io(m)), "D: SAFE refusal performed zero fuse-file I/O")
    ck(bytes(m.files[N.SAFE_PATH]) == b"stop", "D: the SAFE file was not touched")
    m = boot(payload, cfg_of(SAFE=1), files={N.SAFE_PATH: b""})
    ck(refused(m) and N.logtok(m.logtext(), "refuse") == "safefile",
       "D: an empty SAFE file still stops (content is irrelevant)")
    m = boot(payload, cfg_of(SAFE=0), files={N.SAFE_PATH: b"stop"})
    ck(installed(m) and not refused(m), "D: SAFE=0 ignores the same file")

    # IDGATE: corrupt the firmware version word.  The harness plants the stock firmware bytes.
    bad = struct.pack("<H", 0x9999)
    m = boot(payload, cfg_of(IDGATE=1, FUSE=1), plant=[(N.FWVER, bad)])
    ck(refused(m) and N.logtok(m.logtext(), "refuse") == "idgate",
       "D: a bad firmware version refuses with refuse=idgate")
    ck(N.logtok(m.logtext(), "why") == "0x00000033", "D: ...with why=0x33")
    ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG, "D: IDGATE installed nothing")
    ck(io_zero(fuse_io(m)), "D: IDGATE refusal performed zero fuse-file I/O")
    m = boot(payload, cfg_of(IDGATE=0, FUSE=1), plant=[(N.FWVER, bad)])
    ck(installed(m), "D: IDGATE=0 ignores the same bad version word")


# ---- E: static removal proof -------------------------------------------------------------------
def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return text


def section_static(payload, bin_path):
    print("\nE. static: the fuse module, its paths and its writer are gone")
    src = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    code = strip_comments(src)
    ck("#include \"fuse.h\"" not in code, "E: navanav.c does not include fuse.h")
    ck(re.search(r"\bfuse_\w+", code) is None,
       "E: no fuse_* symbol is called or defined in navanav.c")
    for p in ("GX9BOOT.RUN", "GX9FAIL.LOG", "GX9FUSE.RESET"):
        ck(p not in code, "E: navanav.c code has no %r path" % p)
    ck("card_file_present(CARD_SAFE_PATH)" in code, "E: the SAFE gate calls card_file_present")
    ck("FIRST_FRAME_DEADLINE_MS" in src and "30000u" in src,
       "E: the deadline constant is 30000 ms")
    ck("st.armed" in code and "st.late" in code, "E: the deadline uses armed/late")
    cgate = strip_comments((HERE / "cardgate.c").read_text(encoding="utf-8", errors="replace"))
    ck("p_file_write" not in cgate and "p_file_remove" not in cgate,
       "E: cardgate.c has no writer and no remove")
    ck("p_file_read" in cgate, "E: cardgate.c checks presence with a read")
    ck(not (HERE / "fuse.c").exists() and not (HERE / "fuse.h").exists(),
       "E: fuse.c / fuse.h do not exist in navv17")
    raw = Path(bin_path).read_bytes()
    for p in (b"GX9BOOT.RUN", b"GX9FAIL.LOG", b"GX9FUSE.RESET"):
        ck(p not in raw, "E: the binary carries no %r" % p.decode())
    ck(b"fuse=retired" in raw, "E: the binary carries the inert marker fuse=retired")
    ck(b"refuse=fuse" not in raw and b"reset=put" not in raw,
       "E: the binary carries no fuse refusal / reset text")
    ck(b"a:\\GX9SAFE.TXT" in raw and b"GX9SAFE.TXT" in raw,
       "E: the binary still carries the SAFE path")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True, help="navv17 sealed image")
    a = ap.parse_args()
    payload = Path(a.bin).read_bytes()
    ck(payload[:4] == b"GXLD", "the input is a GXLD image")
    ck(len(payload) > 40, "the input has a trailer-sized tail", "%d B" % len(payload))

    section_removal(payload)
    section_power_cuts(payload)
    section_deadline(payload)
    section_safe_idgate(payload)
    section_static(payload, a.bin)

    print("\nSUMMARY passes=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    if len(PASSES) < MIN_ASSERTIONS:
        print("FAIL: only %d assertions (minimum %d)" % (len(PASSES), MIN_ASSERTIONS))
        return 1
    print("PASS -- %d assertions; stale navv16 state is inert, every tested cut boots, "
          "the RAM deadline restores, and no fuse file is ever opened." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
