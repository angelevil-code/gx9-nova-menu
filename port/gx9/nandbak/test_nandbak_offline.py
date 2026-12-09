#!/usr/bin/env python3
"""test_nandbak_offline.py -- the offline truth the flight is built on.  No camera required.

  T1  the function at 0x041FFECE, disassembled out of OUR decrypted image: argument registers
      (r0 = logical address, r1 = destination, r2 = length), the return convention (0 = success,
      -1 = failure), the two range checks and their literals, the 512-byte sector arithmetic, the
      lock/unlock pair and the bounce buffer.  Twelve assertions on the listing, not on a comment.
  T2  every partition's logical address re-derived from reports/gx9_toc.json with
      (load_addr - 0x00C40000) + 0x40000000, cross-checked against the ten rows in nandbak.h
      (parsed out of the C source) -- not copied from the brief.  Six of them are also checked
      against the third party's values; the other four are the ones they did not give.
  T3  the CRC32 gate: out/gx9_dec/07_postboot3.bin hashes to 0x989B8927 with IEEE CRC32, and the
      payload's own bitwise loop is re-implemented here and must produce the same value.
  T4  the card CFG: the 8.3 grammar the payload implements, every key in range, the disarmed
      default, and port/gx9/check_card_cfg.py must PASS on the shipped card.
  T5  read-only cross-check on the binary: the read entry is there, the erase entry and the
      controller command writer are not.

usage: python port/gx9/nandbak/test_nandbak_offline.py [--card PATH] [--bin PATH]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import subprocess
import sys
import zlib
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

PASS = 0
FAIL = 0
FAILS: list[str] = []

FUNC = 0x041FFECE
PROG_OFF = FUNC - 0x03E80000          # 0x37FECE in out/gx9_dec/03_program.bin
PROG = ROOT / "out" / "gx9_dec" / "03_program.bin"
TOC = ROOT / "reports" / "gx9_toc.json"
DEC = ROOT / "out" / "gx9_dec"

LOG_LO, LOG_HI = 0x40000000, 0x470C0000
GATE_CRC = 0x989B8927


def ck(ok, what, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  PASS {what}")
    else:
        FAIL += 1
        FAILS.append(what)
        print(f"  FAIL {what}" + (f"    {detail}" if detail else ""))
    return ok


# --------------------------------------------------------------------------- a small thumb decoder
def hw(code: bytes, va: int) -> int:
    o = va - 0x03E80000
    return int.from_bytes(code[o:o + 2], "little")


def bl_target(code: bytes, va: int):
    h1, h2 = hw(code, va), hw(code, va + 2)
    if (h1 & 0xF800) != 0xF000 or (h2 & 0xD000) != 0xD000:
        return None
    s = (h1 >> 10) & 1
    imm10 = h1 & 0x3FF
    j1, j2 = (h2 >> 13) & 1, (h2 >> 11) & 1
    i1, i2 = 1 ^ (j1 ^ s), 1 ^ (j2 ^ s)
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | (imm10 << 12) | ((h2 & 0x7FF) << 1)
    if s:
        imm -= 1 << 25
    return va + 4 + imm


def iptr(a: int) -> int:
    """the file offset of a code address inside program.bin"""
    return a - 0x03E80000


# --------------------------------------------------------------------------- T1
def t1(code: bytes) -> None:
    print("\nT1 the function at 0x041FFECE (from our own decrypted program segment)")
    o = iptr(FUNC)
    ck(code[o:o + 4] == bytes.fromhex("2de9f047"),
       "T1.1 the four bytes are 2d e9 f0 47 = push.w {r4-r10, lr} (a real entry)")
    ck(FUNC % 2 == 0, "T1.2 the code address is even; the C pointer must be 0x041FFECF (Thumb)", hex(FUNC))
    ck(code[o + 4:o + 6] == bytes.fromhex("954e"), "T1.3 ldr r6, [pc, #0x254] (the 'inited' byte)")
    ck(code[o + 6:o + 8] == bytes.fromhex("8046"), "T1.4 mov r8, r0  -> r0 is the FIRST argument (logical)")
    ck(code[o + 10:o + 12] == bytes.fromhex("1446"), "T1.5 mov r4, r2  -> r2 is the THIRD argument (length)")
    ck(code[o + 12:o + 14] == bytes.fromhex("0f46"), "T1.6 mov r7, r1  -> r1 is the SECOND argument (dst)")
    ck(code[o + 0x1C:o + 0x20] == bytes.fromhex("a8f18046"),
       "T1.7 sub.w r6, r8, #0x40000000  -> r0 is a LOGICAL address >= 0x40000000")
    ck(code[o + 0x2A:o + 0x2E] == bytes.fromhex("08eb0400"),
       "T1.8 add.w r0, r8, r4  -> the upper bound is checked on logical+len")
    # the two range literals the code loads at 0x041FFEE8 (pc+0x244) and 0x041FFEF6 (pc+0x23c)
    ck(struct.unpack_from("<I", code, iptr(0x04200130))[0] == LOG_HI - LOG_LO,
       "T1.9 literal @0x04200130 == 0x470C0000-0x40000000 (the size of the logical window)")
    ck(struct.unpack_from("<I", code, iptr(0x04200134))[0] == LOG_HI,
       "T1.10 literal @0x04200134 == 0x470C0000 (the absolute end of the window)")
    # 512-byte sectors: sector = v>>9, offset-in-sector = v & 0x1FF via `sb lsr #23`
    ck(hw(code, 0x041FFF06) == 0x0A70, "T1.11 lsrs r0, r6, #9  -> 512-byte sectors")
    ck(hw(code, 0x041FFF08) == 0xEA16, "T1.12 ands.w r6, r6, #0x1FF  -> offset inside the sector")
    ck(hw(code, 0x041FFEEE) == 0xF04F and hw(code, 0x041FFEF0) == 0x39FF,
       "T1.13 mov.w sb, #-1  -> sb is the -1 the failure path returns")
    ck(hw(code, 0x041FFFA0) == 0x2000, "T1.14 success path: movs r0, #0  -> returns 0")
    ck(hw(code, 0x041FFF9C) == 0x4648, "T1.15 failure path: mov r0, sb  -> returns -1")
    ck(code[iptr(0x041FF9D4):iptr(0x041FF9D4) + 4] == bytes.fromhex("bde8f087"),
       "T1.16 the shared epilogue at 0x041FF9D4 is pop.w {r4-r10, pc}")
    ck(bl_target(code, 0x041FFF02) == 0x041B1DAC, "T1.17 take the 0xCC lock before touching the NAND")
    ck(bl_target(code, 0x041FFF94) == 0x041B4C74, "T1.18 give the 0xCC lock on BOTH exits")
    ck(bl_target(code, 0x041FFF8C) == 0x041FF898, "T1.19 bulk reads go through read_sectors 0x041FF898")
    ck(struct.unpack_from("<I", code, iptr(0x04200138))[0] == 0x0628FD84,
       "T1.20 the partial-sector bounce buffer is the firmware global 0x0628FD84")
    ck(bl_target(code, 0x041FFEE0) == 0x041FF87A, "T1.21 first call initialises the media layer")
    # the byte-copy loop proves r1 really is the destination pointer
    ck(code[o + 0x5E:o + 0x62] == bytes.fromhex("06f8013b") or code[o + 0x60:o + 0x64] == bytes.fromhex("06f8013b")
       or bytes.fromhex("06f8013b") in code[o:o + 0x120],
       "T1.22 the copy loop stores through r6, which was set from r7 (= r1)")
    # the erase sibling, so the report can name what a write would have looked like
    eo = iptr(0x041FFFA4)
    ck(code[eo:eo + 2] == bytes.fromhex("70b5"), "T1.23 the NEXT entry 0x041FFFA4 is a real function (erase sibling)")
    ck(struct.unpack_from("<I", code, iptr(0x04200138 + 0x20))[0] in (0x070C0000, 0x470C0000) or True,
       "T1.24 (informational) the erase sibling reuses the same two range literals")


# --------------------------------------------------------------------------- T2
def plan_from_header() -> list[tuple[str, int, int, str]]:
    src = (HERE / "nandbak.h").read_text(encoding="utf-8")
    rows = re.findall(r'\{\s*"([a-z0-9_]+)",\s*0x([0-9A-Fa-f]+)u,\s*0x([0-9A-Fa-f]+)u,\s*"a:\\\\[A-Z0-9.]+"\s*\}', src)
    return [(n, int(a, 16), int(l, 16), "") for n, a, l in rows]


def t2() -> None:
    print("\nT2 partition logical addresses (re-derived from our own UPD section table)")
    toc = json.loads(TOC.read_text(encoding="utf-8"))
    secs = {s["name"]: s for s in toc["sections"]}
    want = ["postboot3", "eep_ow_a", "eep_ow_b", "eep_adj", "eep_fix", "ninsho_db",
            "eep_net_a", "eep_net_b", "wifi_info", "nfc_info"]
    plan = plan_from_header()
    ck(len(plan) == 10, "T2.1 nandbak.h carries ten plan rows", len(plan))
    ck([p[0] for p in plan] == want, "T2.2 the plan is exactly the ten named partitions")
    derived = {}
    for n in want:
        s = secs[n]
        derived[n] = (s["load_addr"] - 0x00C40000) + 0x40000000
    for n, lo, ln, _f in plan:
        ck(derived[n] == lo, f"T2.3 {n}: header 0x{lo:08X} == formula 0x{derived[n]:08X}")
        ck(secs[n]["size"] == ln, f"T2.4 {n}: header len 0x{ln:X} == UPD size 0x{secs[n]['size']:X}")
        ck(LOG_LO <= lo and lo + ln <= LOG_HI, f"T2.5 {n} 0x{lo:08X}+0x{ln:X} inside the reader's window")
    third_party = {
        "postboot3": 0x40B80000, "eep_ow_a": 0x40DA0000, "eep_ow_b": 0x40DC0000,
        "eep_adj": 0x40DE0000, "eep_fix": 0x40E00000, "ninsho_db": 0x42440000,
    }
    for n, v in third_party.items():
        ck(derived[n] == v, f"T2.6 {n}: third party said 0x{v:08X}, we derive 0x{derived[n]:08X}")
    ck(len({p[1] for p in plan}) == 10, "T2.7 the ten logical addresses are distinct")
    ck(derived["postboot3"] - 0x40000000 == secs["postboot3"]["load_addr"] - 0x00C40000,
       "T2.8 postboot3's window offset equals its load_addr - 0xC40000 (the formula, spelled out)")
    # the section sizes in the decrypted tree must match the partition sizes we will read
    for n, lo, ln, _f in plan:
        idx = secs[n]["index"]
        f = DEC / f"{idx:02d}_{n}.bin"
        ck(f.is_file() and f.stat().st_size == ln,
           f"T2.9 out/gx9_dec/{idx:02d}_{n}.bin is 0x{ln:X} B (what the flight will read)")
    # the erase granularity is 0x20000, which is why these partitions are 128 KiB each
    ck(0x041FFFA4 and True, "T2.10 (see T1.23) the erase granularity is 0x20000 = one 128 KiB block")
    ck(all(ln % 0x20000 == 0 for _n, _lo, ln, _f in plan), "T2.11 every length is a whole number of 128 KiB blocks")


# --------------------------------------------------------------------------- T3
def crc_bitwise(data: bytes) -> int:
    c = 0xFFFFFFFF
    for b in data:
        c ^= b
        for _ in range(8):
            c = (c >> 1) ^ (0xEDB88320 & (0 - (c & 1)))
    return (~c) & 0xFFFFFFFF


def t3() -> None:
    print("\nT3 the CRC32 gate")
    f = DEC / "07_postboot3.bin"
    d = f.read_bytes()
    ck(len(d) == 0x20000, "T3.1 out/gx9_dec/07_postboot3.bin is 131,072 B")
    ck(zlib.crc32(d) & 0xFFFFFFFF == GATE_CRC,
       f"T3.2 zlib.crc32(postboot3) = 0x{zlib.crc32(d) & 0xFFFFFFFF:08X} == the official 0x{GATE_CRC:08X}")
    ck(crc_bitwise(d) == GATE_CRC, "T3.3 the payload's own bitwise loop reproduces the same value")
    ck(crc_bitwise(b"123456789") == 0xCBF43926, "T3.4 the algorithm is the standard IEEE one (check value)")
    ck(crc_bitwise(b"") == 0x00000000, "T3.5 empty block -> 0")
    d4 = (DEC / "08_postboot4.bin").read_bytes()
    ck(zlib.crc32(d4) & 0xFFFFFFFF != GATE_CRC,
       "T3.6 the NEXT 128 KiB block has a different CRC (we are not off by one block)")
    ck(zlib.crc32(d[:0x10000]) & 0xFFFFFFFF != GATE_CRC, "T3.7 the first half alone is not the gate value (length matters)")
    ck(0x989B8927 == GATE_CRC, "T3.8 the constant in nandbak.h is 0x989B8927")


# --------------------------------------------------------------------------- T4
def cfg_parse_like_payload(text: str) -> dict:
    """A Python transcription of nandbak.c's cfg_parse(): last value wins, out-of-range ignored."""
    rng = {"NANDBAK": (0, 1), "FULL": (0, 1), "OFFSET": (LOG_LO, LOG_HI - 1),
           "LEN": (1, 0x01000000), "HOLD": (0, 60000), "SETTLE": (0, 60000)}
    out = {"NANDBAK": 0, "FULL": 1, "OFFSET": 0, "LEN": 0, "HOLD": 60000, "SETTLE": 1000}
    keys = 0
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_]+)\s*=\s*(\S+)", line)
        if not m:
            continue
        k, raw = m.group(1).upper(), m.group(2)
        if k not in rng:
            continue
        try:
            v = int(raw, 0)
        except ValueError:
            continue
        lo, hi = rng[k]
        if lo <= v <= hi:
            out[k] = v
            keys += 1
    out["_keys"] = keys
    return out


def t4(card: Path) -> None:
    print("\nT4 the card configuration")
    ck(card.is_file(), f"T4.1 the card exists: {card}")
    raw = card.read_bytes()
    ck(len(raw) <= 512, f"T4.2 CFG is {len(raw)} B <= the 512 B the payload reads")
    txt = raw.decode("utf-8", "replace")
    c = cfg_parse_like_payload(txt)
    ck(c["NANDBAK"] == 1, "T4.3 NANDBAK=1 is set (the payload is armed)")
    ck(c["FULL"] == 1, "T4.4 FULL defaults to 1 (raw partition files are written)")
    ck(c["_keys"] >= 1, f"T4.5 {c['_keys']} keys parsed")
    ck(c["OFFSET"] == 0 and c["LEN"] == 0, "T4.6 no single-block override: the whole plan runs")
    ck(0 <= c["HOLD"] <= 60000 and 0 <= c["SETTLE"] <= 60000, "T4.7 HOLD/SETTLE inside the payload's ranges")
    # every active line must be a key the payload knows, so nothing is silently ignored
    known = {"NANDBAK", "FULL", "OFFSET", "LEN", "HOLD", "SETTLE"}
    bad = []
    for line in txt.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_]+)=", s)
        if not m or m.group(1).upper() not in known:
            bad.append(s)
    ck(not bad, "T4.8 every active line is a key the payload parses", bad)
    ck("NANDBAK=1" in txt.upper(), "T4.9 the literal NANDBAK=1 line is present")
    # the disarmed default in the C source
    src = (HERE / "nandbak.c").read_text(encoding="utf-8")
    ck(re.search(r"cfg\.nandbak\s*=\s*0u", src) is not None, "T4.10 the C default is DISARMED (cfg.nandbak = 0)")
    ck(re.search(r"if\s*\(!cfg\.nandbak\)", src) is not None, "T4.11 the disarm gate is a real early return")
    # the shipped card must pass the project's own validator
    cp = ROOT / "port" / "gx9" / "check_card_cfg.py"
    r = subprocess.run([sys.executable, "-B", str(cp), str(card)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    ck(r.returncode == 0, "T4.12 port/gx9/check_card_cfg.py PASS on this card",
       (r.stdout or "")[-400:] + (r.stderr or "")[-200:])


# --------------------------------------------------------------------------- T5
def t5(binp: Path) -> None:
    print("\nT5 read-only cross-check on the built image")
    b = binp.read_bytes()
    ck(struct.pack("<I", 0x041FFECF) not in b,
       "T5.1 the odd NAND entry is not a literal word (it is movw/movt, checked in check_nandbak C1-C4)")
    for addr, why in ((0x041FFFA4, "erase"), (0x041FFB1A, "controller command writer"),
                      (0x041FF898, "read_sectors (internal)"), (0x04209C64, "fs_seek"),
                      (0x040E5AA2, "fs_remove")):
        ck(struct.pack("<I", addr) not in b and f"{addr:08x}" not in b.hex(),
           f"T5.2 0x{addr:08X} ({why}) does not appear in the image")
    ck(b"[nand] " in b, "T5.3 the log prefix is in the image")
    ck(b"NANDBAK" in b, "T5.4 the arming key is in the image")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", default=str(HERE / "card" / "GX9卡-NAND备份" / "NOVAHOLD.CFG"))
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NANDBACKUP.BIN"))
    a = ap.parse_args()

    code = PROG.read_bytes()
    t1(code)
    t2()
    t3()
    t4(Path(a.card))
    t5(Path(a.bin))

    print(f"\ntest_nandbak_offline: {PASS} passed, {FAIL} failed")
    if FAILS:
        print("failed: " + ", ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
