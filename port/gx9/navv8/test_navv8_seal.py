#!/usr/bin/env python3
"""test_navv8_seal.py -- navv6's payload self-check: the GX9S trailer and the entry() policy.

navv6 is the first payload that verifies itself before it does anything (kit/payload_seal.py +
port/gx9/common/payload_verify.c).  This suite proves both halves against THIS build:

PC side (the release commands the build runs, byte-verified independently here)
  S0  out/navv8.bin is a GXLD image whose size word (+4) is its own length, entry (+8)=0x00A13009
  S1  seal appends exactly 40 B: the first len(raw) bytes and the 8-byte head are unchanged, the
      trailer's fmt/abi/fw_ver/payload_len/crc32/flags/reserved/pad are what the format says, and
      crc32 == zlib.crc32(image)
  S2  `payload_seal.py verify` PASSes (exit 0, rc 0)
  S3  one flipped code byte -> verify FAILs with rc -4 (CRC)
  S4  one flipped CRC field in the trailer -> FAIL rc -4
  S5  one flipped trailer-magic byte -> rc 1 ("no trailer"), the documented unsigned limit
  S6  one byte truncated -> FAIL rc -3 (length)
  S7  strip -> the original raw bytes; verify says rc 1 (old format)
  S8  sealing is deterministic; sealing a sealed file is refused
  S9  the build links the verifier: payload_verify is a symbol, the selftest was compiled out

Runtime (the REAL ARM object under unicorn, through navv6's own entry())
  R1  sealed + intact: entry RUNS; the card log says seal=0 and the flight hooks
  R2  sealed + one flipped code byte: entry does NOTHING -- no log, no hook, no RAM byte changed
  R3  raw old-format image (exactly the size word): RUNS under the documented legacy policy, seal=1
  R4  raw image + 40 bytes of junk (a destroyed trailer): REFUSED
  R5  sealed trailer with abi=2: REFUSED (and the PC verdict is -6)
  R6  sealed trailer demanding another firmware (fw=0x0152, flags bit0): REFUSED (PC -7)
  R7  sealed image but the loader reports one byte short: REFUSED
  R8  sealed image + 40 junk bytes appended: REFUSED (PC -3)

The policy under test (navanav.c entry()): rc==0 runs; rc==1 runs only when bytes_read is exactly
the GXLD size word; everything else returns 0 -- straight to the stub's .Ldone, i.e. the stock
firmware path with no card write and no RAM patch.

usage: python port/gx9/navv8/test_navv8_seal.py --raw out/navv8.bin --sealed out/navv8.sealed.bin
                                                 [--readelf port/gx9/navv8/out/navanav.readelf.txt]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "novanav"))          # the proven harness (read-only import)
import test_novanav_keys as T                             # noqa: E402
import v8_harness                                         # noqa: E402,F401  (loader_status shim)

H = T.H
ck = H.ck
kv = T.kv

BASE = 0x00A13000
ENTRY = BASE + 8
TRAILER = 40
SEAL_MAGIC = b"GX9S"
FW_VER = 0x0151
ABI = 1
FLAGS = 1
FUNNEL = H.FUNNEL
STUB_SLOT = H.STUB_SLOT

# payload_verify.h verdict codes -- the numbers the C side returns and this suite asserts
PV_OK = 0
PV_NO_TRAILER = 1
PV_ERR_LENGTH = -3
PV_ERR_CRC = -4
PV_ERR_ABI = -6
PV_ERR_FW_VER = -7

SEAL = ROOT / "kit" / "payload_seal.py"
CFG = b""                                                 # filled in main()


# --------------------------------------------------------------------------- helpers
def cli(*args) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-B", str(SEAL)] + [str(a) for a in args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)


def verify_rc(path: Path) -> tuple[int, int]:
    """(`payload_seal.py verify --json` exit code, rc field) -- the release command, unchanged."""
    r = cli("verify", path, "--expect-fw", "0x%04X" % FW_VER, "--expect-abi", str(ABI), "--json")
    try:
        rc = json.loads(r.stdout)["rc"]
    except Exception:                                     # noqa: BLE001
        rc = None
    return r.returncode, rc


def trailer_words(blob: bytes, off: int) -> dict:
    fmt, abi = struct.unpack_from("<HH", blob, off + 0x04)
    fw, plen, crc, flags = struct.unpack_from("<IIII", blob, off + 0x08)
    r0, r1, plo, phi = struct.unpack_from("<IIII", blob, off + 0x18)
    return dict(fmt=fmt, abi=abi, fw=fw, plen=plen, crc=crc, flags=flags,
                r0=r0, r1=r1, plo=plo, phi=phi)


def machine(payload: bytes, bytes_read: int | None = None):
    m = T.machine(payload, CFG)
    if bytes_read is not None:
        v8_harness.set_status(m, bytes_read)
    return m


def refused(m) -> bool:
    """entry() returned before touching anything: no card log, funnel original, slot still 0xFF."""
    return (m.files.get(H.LOG_PATH) is None
            and m.u32(FUNNEL) == H.FUNNEL_ORIG
            and m.rd(STUB_SLOT, 4) == b"\xff" * 4)


def fw_untouched(m) -> bool:
    """every firmware-RAM byte, minus the 28-byte loader_status the HARNESS itself rewrites.

    (The payload never writes those words; the refusal case R7 deliberately changes bytes_read to
    simulate a short read, so the harness's own knob is the one expected difference.)"""
    a, b = m.fw_after(), m.snap_fw
    lo = v8_harness.STATUS - H.FW_MAP[0]
    hi = lo + 0x1C
    return a[:lo] == b[:lo] and a[hi:] == b[hi:]


def patch(b: bytearray | bytes, off: int, value: bytes) -> bytearray:
    out = bytearray(b)
    out[off:off + len(value)] = value
    return out


# --------------------------------------------------------------------------- PC side
def s0_raw(raw: bytes) -> None:
    print("S0: the raw artefact is a GXLD image whose size word is its own length")
    ck(raw[:4] == b"GXLD", "raw starts with GXLD", repr(raw[:4]))
    ck(struct.unpack_from("<I", raw, 4)[0] == len(raw),
       "the size word (+4) equals the file length",
       f"{struct.unpack_from('<I', raw, 4)[0]}/{len(raw)}")
    ck(T.SYMS.get("entry", (0, 0))[0] in (ENTRY, ENTRY | 1),
       f"the entry SYMBOL is 0x{ENTRY:08X} (GXLD + 8; the stub blx's base+9 == Thumb)",
       "0x%08X" % T.SYMS.get("entry", (0, 0))[0])
    ck(raw[8:12] != b"\0\0\0\0", "the first entry instruction is real code at +8",
       raw[8:12].hex())


def s1_shape(raw: bytes, sealed: bytes) -> None:
    print("\nS1: seal appends exactly 40 B and nothing else changes")
    off = len(raw)
    ck(len(sealed) == off + TRAILER, "sealed = raw + 40 B", f"{len(sealed)} = {off} + {TRAILER}")
    ck(sealed[:off] == raw, "raw[0..size) is byte-identical in the sealed file")
    ck(sealed[:8] == raw[:8], "the 8-byte GXLD head (magic + size word) is untouched")
    ck(sealed[off:off + 4] == SEAL_MAGIC, "the trailer starts at the size word with GX9S",
       repr(sealed[off:off + 4]))
    w = trailer_words(sealed, off)
    ck(w["fmt"] == 1, "trailer fmt = 1", str(w["fmt"]))
    ck(w["abi"] == ABI, "trailer abi = 1 (r0=loader_status*, entry at +8, Thumb)", str(w["abi"]))
    ck(w["fw"] == FW_VER, "trailer fw_ver = 0x0151 (GX9 V1.5)", "0x%04X" % w["fw"])
    ck(w["plen"] == off, "trailer payload_len = the image length", f"{w['plen']}/{off}")
    ck(w["crc"] == zlib.crc32(raw) & 0xFFFFFFFF, "trailer crc32 = zlib.crc32(image)",
       "0x%08X" % w["crc"])
    ck(w["flags"] == FLAGS, "trailer flags = 1 (bit0: exact firmware)", "0x%X" % w["flags"])
    ck(w["r0"] == w["r1"] == w["plo"] == w["phi"] == 0,
       "reserved words and 8-byte pad are zero", str([w["r0"], w["r1"], w["plo"], w["phi"]]))


def s2_verify_pass(sealed: Path) -> None:
    print("\nS2: the release verify command PASSes")
    rc, v = verify_rc(sealed)
    ck(rc == 0, "`payload_seal.py verify` exits 0", str(rc))
    ck(v == PV_OK, "its verdict is rc=0 (PASS)", str(v))


def s3_bad_code(raw: bytes, good: bytes, tmp: Path) -> bytes:
    print("\nS3: one flipped code byte fails with rc=-4")
    bad = bytearray(good)
    # 0x1000 is inside the payload's ordinary code (.text.entry is [0x08, 0x800)); the trailer stays
    # intact.  It is deliberately NOT inside entry()'s own prologue -- a bit flip there would fault
    # before the CRC could protect anything, which is the honest limit of a self-check.
    bad[0x1000] ^= 0x01
    p = tmp / "bad_code.bin"
    p.write_bytes(bytes(bad))
    rc, v = verify_rc(p)
    ck(rc == 1 and v == PV_ERR_CRC, "verify FAILs with rc=-4 (CRC)", f"exit={rc} rc={v}")
    return bytes(bad)


def s4_bad_crc(raw: bytes, good: bytes, tmp: Path) -> None:
    print("\nS4: a damaged CRC field fails with rc=-4")
    bad = patch(good, len(raw) + 0x10, bytes([good[len(raw) + 0x10] ^ 0x01]))
    p = tmp / "bad_crc.bin"
    p.write_bytes(bytes(bad))
    rc, v = verify_rc(p)
    ck(rc == 1 and v == PV_ERR_CRC, "verify FAILs with rc=-4", f"exit={rc} rc={v}")


def s5_bad_magic(raw: bytes, good: bytes, tmp: Path) -> None:
    print("\nS5: a damaged trailer magic degrades to rc=1 (the honest unsigned limit)")
    bad = patch(good, len(raw), b"X")                   # GX9S -> X X 9 S
    p = tmp / "bad_magic.bin"
    p.write_bytes(bytes(bad))
    rc, v = verify_rc(p)
    ck(rc == 1 and v == PV_NO_TRAILER,
       "verify FAILs with rc=1 (no trailer) -- indistinguishable from old format",
       f"exit={rc} rc={v}")


def s6_truncated(raw: bytes, good: bytes, tmp: Path) -> None:
    print("\nS6: one byte short fails with rc=-3")
    p = tmp / "short.bin"
    p.write_bytes(good[:-1])
    rc, v = verify_rc(p)
    ck(rc == 1 and v == PV_ERR_LENGTH, "verify FAILs with rc=-3 (length)", f"exit={rc} rc={v}")


def s7_strip(raw: bytes, good: bytes, tmp: Path) -> None:
    print("\nS7: strip restores the exact raw bytes, which then verify as old format")
    p = tmp / "stripped.bin"
    r = cli("strip", tmp / "good.sealed", p)
    ck(r.returncode == 0, "`strip` exits 0", r.stdout.strip()[:60])
    ck(p.read_bytes() == raw, "the stripped file is byte-identical to the raw artefact")
    rc, v = verify_rc(p)
    ck(rc == 1 and v == PV_NO_TRAILER, "verify says rc=1 (no trailer)", f"exit={rc} rc={v}")


def s8_determinism(raw: bytes, good: bytes, tmp: Path) -> None:
    print("\nS8: sealing is deterministic; an already-sealed file is refused")
    again = tmp / "again.sealed"
    r = cli("seal", tmp / "raw.bin", again, "--fw-ver", "0x0151", "--abi", "1", "--flags", "1")
    ck(r.returncode == 0, "the second seal exits 0", str(r.returncode))
    ck(again.read_bytes() == good, "the two seals are byte-identical (no timestamps/randomness)")
    r = cli("seal", again, tmp / "twice.sealed")
    ck(r.returncode == 1, "sealing a sealed file is refused", f"exit={r.returncode}")


def s9_link_symbols(raw: bytes) -> None:
    print("\nS9: the verifier is linked and the selftest was compiled out")
    nm = HERE / "out" / "navanav.nm.txt"
    txt = nm.read_text(encoding="utf-8", errors="replace") if nm.exists() else ""
    if not txt:
        ck(False, "navanav.nm.txt exists (the build's symbol dump)")
        return
    names = {ln.split()[-1] for ln in txt.splitlines() if ln.split()}
    ck("payload_verify" in names, "payload_verify is linked into the image")
    ck("payload_verify_selftest" not in names,
       "-DPAYLOAD_VERIFY_NO_SELFTEST removed the selftest")
    ck(struct.pack("<I", FW_VER) in raw, "the expected firmware word 0x0151 is materialised",
       struct.pack("<I", FW_VER).hex())


# --------------------------------------------------------------------------- runtime
def r1_sealed_runs(sealed: bytes) -> None:
    print("\nR1: sealed + intact -> entry() RUNS, the log says seal=0, the flight hooks")
    m = machine(sealed)
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    log = m.log()
    ck(bool(log), "the payload wrote the card log (it ran past the check)")
    ck(kv(log, "seal") == "0", "the log says seal=0 (the GX9S trailer verified)", kv(log, "seal"))
    ck(kv(log, "verdict") == "HOOKED", "verdict=HOOKED", kv(log, "verdict"))
    ck(m.site() == struct.unpack("<I", H.enc_bw(FUNNEL, STUB_SLOT))[0],
       "the swap funnel carries the payload's B.W", "0x%08X" % m.site())
    ck(m.rd(STUB_SLOT, 4) == m.rd(T.SYMS["stub_h_blob"][0], 4),
       "the trampoline was copied into the loader slot")
    text = log.decode("latin-1")
    ck("rel=" in text and "sitew=0x" in text, "the P0 log fields are present (rel=, sitew=)")


def refused_case(name: str, payload: bytes, why: str, bytes_read: int | None = None) -> None:
    print(f"\n{name}: {why}")
    m = machine(payload, bytes_read)
    m.entry()
    ck(m.error is None, "entry returned (no fault)", m.error or "")
    ck(m.files.get(H.LOG_PATH) is None, "no card log was written")
    ck(m.u32(FUNNEL) == H.FUNNEL_ORIG, "the swap funnel is untouched", "0x%08X" % m.u32(FUNNEL))
    ck(m.rd(STUB_SLOT, 4) == b"\xff" * 4, "the trampoline slot is still 0xFF")
    ck(m.egl == 0 and m.submit == 0, "no swap reached the firmware (egl/submit 0)",
       f"{m.egl}/{m.submit}")
    ck(fw_untouched(m), "every byte of the emulated firmware RAM is unchanged")
    ck(refused(m), "the refusal test itself agrees: log absent, funnel original, slot clean")


def r3_old_format(raw: bytes) -> None:
    print("\nR3: an exact-length old-format image runs under the documented legacy policy")
    m = machine(raw)                                    # bytes_read = len(raw) = size word
    m.entry()
    ck(m.error is None, "entry finished without fault", m.error or "")
    log = m.log()
    ck(bool(log), "the payload ran")
    ck(kv(log, "seal") == "1", "the log says seal=1 (no trailer, legacy)", kv(log, "seal"))
    ck(m.site() == struct.unpack("<I", H.enc_bw(FUNNEL, STUB_SLOT))[0],
       "the swap funnel carries the payload's B.W")


def r5_bad_abi(raw: bytes, good: bytes, tmp: Path) -> None:
    bad = patch(good, len(raw) + 0x06, struct.pack("<H", 2))
    p = tmp / "abi2.bin"
    p.write_bytes(bytes(bad))
    rc, v = verify_rc(p)
    ck(rc == 1 and v == PV_ERR_ABI, "the PC twin agrees: rc=-6 (ABI)", f"exit={rc} rc={v}")
    refused_case("R5", bytes(bad), "sealed trailer with abi=2")


def r6_bad_fw(raw: bytes, good: bytes, tmp: Path) -> None:
    bad = patch(good, len(raw) + 0x08, struct.pack("<I", 0x0152))
    p = tmp / "fw152.bin"
    p.write_bytes(bytes(bad))
    rc, v = verify_rc(p)
    ck(rc == 1 and v == PV_ERR_FW_VER, "the PC twin agrees: rc=-7 (fw-exact demanded)",
       f"exit={rc} rc={v}")
    refused_case("R6", bytes(bad), "sealed trailer demanding fw 0x0152 (flags bit0 set)")


# --------------------------------------------------------------------------- main
def main() -> int:
    global CFG
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=str(HERE / "out" / "navv6.bin"))
    ap.add_argument("--sealed", default=str(HERE / "out" / "navv6.sealed.bin"))
    ap.add_argument("--readelf", default=str(HERE / "out" / "navanav.readelf.txt"))
    args = ap.parse_args()

    T.SYMS = T.load_syms(Path(args.readelf))
    for need in ("stub_h_blob", "hook_swap"):
        if need not in T.SYMS:
            raise SystemExit(f"symbol {need} missing from {args.readelf}")

    raw = Path(args.raw).read_bytes()
    sealed_path = Path(args.sealed)
    if not sealed_path.exists():
        raise SystemExit(f"missing sealed artefact {sealed_path} -- the build seals after linking")
    good = sealed_path.read_bytes()
    CFG = T.cfgtxt(FRAMES=5, HOLD=60000, PROBE=0)       # hook and stay: no release path needed
    t0 = time.time()
    print(f"raw {len(raw):,} B  sealed {len(good):,} B  trailer {TRAILER} B\n")

    with tempfile.TemporaryDirectory(dir=str(HERE / "out")) as td:
        tmp = Path(td)
        (tmp / "raw.bin").write_bytes(raw)
        (tmp / "good.sealed").write_bytes(good)
        s0_raw(raw)
        s1_shape(raw, good)
        s2_verify_pass(sealed_path)
        bad_code = s3_bad_code(raw, good, tmp)
        s4_bad_crc(raw, good, tmp)
        s5_bad_magic(raw, good, tmp)
        s6_truncated(raw, good, tmp)
        s7_strip(raw, good, tmp)
        s8_determinism(raw, good, tmp)
        s9_link_symbols(raw)
        r1_sealed_runs(good)
        refused_case("R2", bad_code, "sealed + one flipped code byte -> entry does nothing")
        r3_old_format(raw)
        refused_case("R4", raw + b"\xA5" * TRAILER, "raw image + 40 bytes of junk")
        r5_bad_abi(raw, good, tmp)
        r6_bad_fw(raw, good, tmp)
        refused_case("R7", good, "sealed image but the loader reports one byte short",
                     bytes_read=len(good) - 1)
        refused_case("R8", good + b"\x00" * TRAILER, "sealed image + 40 extra bytes")

    print()
    print(f"{H.CHECKS} checks, {H.FAILS} failed  ({time.time() - t0:.1f}s)")
    if H.FAILS:
        print("FAIL")
        return 1
    print("PASS -- the sealed artefact verifies, one flipped byte does not, and the camera-side")
    print("       policy (run sealed / run exact old format / refuse everything else) is what runs.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
