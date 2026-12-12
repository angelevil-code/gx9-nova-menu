#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_navv43_mut.py -- THE MUTATION SELF-CHECK navv42 did not have.

WHY.  navv42 deleted navv41's liveness layer, so the red team could make the relay's `g_lut3d_on`
gate permanently false (the firmware-apply path can then never write a LUT byte, `apbl` stays 0,
the camera shows no look) and every shipped suite stayed green: test_navv42_fix 111/111 and
test_navv42_grid 315/315.  THAT is the navv40 accident, one build later, and a gate that is 100 %
green on a dead payload is not a gate.

WHAT THIS DOES (run by build_navv43.sh, and by hand)
  1. finds the relay's `g_lut3d_on` gate BY SYMBOL in the delivered navv43 image (so a rebuild moves
     it and this follows);
  2. rewrites that one load into `movs r1,#0` -- the relay ALWAYS believes the LUT is off, i.e. the
     section write can never happen; everything else is byte-identical;
  3. seals the mutant and runs the SHIPPED liveness suite (test_navv43_live.py) against it;
  4. requires **at least 20 assertions to turn red**.  Fewer than 20 -> MUTANT SURVIVED -> exit 1.
     A build that ships this file's payload must never be able to pass that check with a blind suite.

`--expect` exists so the threshold is visible in the build log; 20 is the floor the red team's P0-1
fix was accepted on.

usage: python -B check_navv43_mut.py [--bin out/navv43.sealed.bin] [--nm out/navanav.nm.txt]
exit 0 = the mutant is caught by >= 20 assertions.
"""
from __future__ import annotations

import argparse
import re
import struct
import subprocess
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True

BASE = 0xA13000
GATE_MIN = 20


def load_syms(p: Path) -> dict:
    s = {}
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        f = line.split()
        if len(f) == 3 and f[1] in "TtBbDdRr":
            s[f[2]] = int(f[0], 16)
    return s


def find_gate(img: bytearray, relay_va: int, on_va: int) -> int:
    """offset of the `ldrb r1,[r1]` that tests g_lut3d_on (literal-pool word == &g_lut3d_on)."""
    r = relay_va - BASE
    for i in range(r, min(len(img), r + 0x200)):
        if img[i:i + 2] != b"\x09\x78":                       # ldrb r1,[r1]
            continue
        ins = struct.unpack_from("<H", img, i - 2)[0]
        if (ins & 0xF800) != 0x4800:                          # ldr r1,[pc,#imm8]
            continue
        lit = (i - 2 + 4) & ~3
        lit += (ins & 0xFF) * 4
        if lit + 4 > len(img):
            continue
        if struct.unpack_from("<I", img, lit)[0] == on_va:
            return i
    raise SystemExit("relay g_lut3d_on gate not found -- the relay moved; fix this probe")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv43.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    ap.add_argument("--seal", default=str(ROOT / "kit" / "payload_seal.py"))
    ap.add_argument("--luts", default=str(ROOT / "out" / "luts"))
    ap.add_argument("--cardconf", default=str(HERE / "cardconf"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV40.BIN"))
    ap.add_argument("--parent-nm", default=str(ROOT / "port" / "gx9" / "navv40" /
                                              "out" / "navanav.nm.txt"))
    ap.add_argument("--expect", type=int, default=GATE_MIN)
    a = ap.parse_args()

    blob = Path(a.bin).read_bytes()
    if blob[:4] != b"GXLD":
        raise SystemExit("not a GXLD image: %s" % a.bin)
    syms = load_syms(Path(a.nm))
    imlen = struct.unpack_from("<I", blob, 4)[0]
    img = bytearray(blob[:imlen])
    gate = find_gate(img, syms["lut3d_relay"], syms["g_lut3d_on"])
    before = bytes(img[gate:gate + 2])
    img[gate:gate + 2] = b"\x00\x21"                          # movs r1,#0
    tag = zlib.crc32(bytes(img)) & 0xFFFFFFFF
    mutdir = HERE / "out" / "mut"
    mutdir.mkdir(parents=True, exist_ok=True)
    raw = mutdir / ("navv43-relaydead-%08x.raw" % tag)
    sealed = mutdir / ("navv43-relaydead-%08x.sealed.bin" % tag)
    raw.write_bytes(bytes(img))
    subprocess.run([sys.executable, "-B", a.seal, "seal", str(raw), str(sealed),
                    "--fw-ver", "0x0151", "--abi", "1", "--flags", "1"],
                   check=True, stdout=subprocess.DEVNULL)
    print("mutation: relay g_lut3d_on gate @ 0x%x (%s -> 00 21), mutant %s"
          % (gate + BASE, before.hex(), sealed.name))

    cmd = [sys.executable, "-B", str(HERE / "test_navv43_live.py"),
           "--bin", str(sealed), "--nm", a.nm, "--cardconf", a.cardconf, "--luts", a.luts,
           "--parent", a.parent, "--parent-nm", a.parent_nm]
    r = subprocess.run(cmd, cwd=str(HERE), capture_output=True, text=True, errors="replace")
    out = (r.stdout or "") + (r.stderr or "")
    red = re.findall(r"^\s*\[FAIL\]\s+(.*)$", out, re.M)
    print("mutation: the liveness suite returned exit=%d with %d RED assertions" %
          (r.returncode, len(red)))
    for line in red[:8]:
        print("  - %s" % line.strip()[:120])
    if len(red) > 8:
        print("  ... and %d more" % (len(red) - 8))

    if r.returncode == 0:
        print("MUTANT SURVIVED THE WHOLE SUITE (exit 0): the gate is blind -- FAIL", file=sys.stderr)
        return 1
    if len(red) < a.expect:
        print("MUTANT TOO QUIET: only %d assertions went red, the floor is %d -- FAIL"
              % (len(red), a.expect), file=sys.stderr)
        return 1
    print("MUTATION CAUGHT: %d >= %d assertions went red on a payload whose relay can never write "
          "a section byte." % (len(red), a.expect))
    return 0


if __name__ == "__main__":
    sys.exit(main())
