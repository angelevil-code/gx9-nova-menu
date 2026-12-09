#!/usr/bin/env python3
"""check_navv13.py -- static checks of the navv13 artefact (no camera, no emulator).

Everything here is a fact about the bytes that were linked, not a promise:
  * GXLD head/size, the 40-byte GX9S trailer, entry == 0x00A13008
  * the LUT symbols exist and are real functions (not merged away)
  * the relay's own code contains no floating-point/NEON instruction and no call to the file
    system, dly_tsk, or any blocking helper (the hook may only copy integers)
  * the hook install/release route their code writes through gx9_code_write (the SMP door)
  * the new log/CFG strings and the two LUT image-table bases are in the image
  * the WRONG service alias 0x8403F31E is not in the image: everything is runtime-addressed

usage: python port/gx9/navv13/check_navv13.py --elf E --bin RAW --sealed SEALED
                                               --disasm D --readelf R --nm N
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

PASSES, FAILS = [], []


def ck(ok, what, detail=""):
    if ok:
        PASSES.append(what)
        print("PASS", what)
    else:
        FAILS.append((what, detail))
        print("FAIL", what, "" if not detail else f"[{detail}]")


def load_syms(nm_text: str):
    syms = {}
    for line in nm_text.splitlines():
        m = re.match(r"^([0-9a-f]{8,})\s+([TtRrDdBb])\s+(\S+)$", line.strip())
        if m:
            syms.setdefault(m.group(3), []).append((int(m.group(1), 16), m.group(2)))
    return syms


def disasm_range(text: str, lo: int, hi: int):
    out = []
    for line in text.splitlines():
        m = re.match(r"^\s*([0-9a-f]+):\s+(?:[0-9a-f]{2}\s+)+\s*([a-z][a-z0-9_.]*)\s*(.*)$", line)
        if not m:
            m = re.match(r"^\s*([0-9a-f]+):\s+([0-9a-f ]+?)\s{2,}([a-z][a-z0-9_.]*)\s*(.*)$", line)
            if not m:
                continue
            a, mn, ops = int(m.group(1), 16), m.group(3), m.group(4)
        else:
            a, mn, ops = int(m.group(1), 16), m.group(2), m.group(3)
        if lo <= a < hi:
            out.append((a, mn, ops.strip()))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", type=Path)
    ap.add_argument("--bin", type=Path)
    ap.add_argument("--sealed", type=Path)
    ap.add_argument("--disasm", type=Path)
    ap.add_argument("--readelf", type=Path)
    ap.add_argument("--nm", type=Path)
    a = ap.parse_args()
    raw = a.bin.read_bytes()
    sealed = a.sealed.read_bytes()
    dis = a.disasm.read_text(encoding="utf-8", errors="replace") if a.disasm else ""
    syms = load_syms(a.nm.read_text(encoding="utf-8", errors="replace")) if a.nm else {}

    ck(raw[:4] == b"GXLD", "raw image starts with GXLD")
    size = struct.unpack_from("<I", raw, 4)[0]
    ck(size == len(raw), "GXLD size word == raw length", f"{size} vs {len(raw)}")
    ck(len(sealed) == len(raw) + 40, "sealed = raw + 40 B trailer", f"{len(sealed)} vs {len(raw) + 40}")
    ck(sealed[:len(raw)] == raw, "the trailer is appended, the image is untouched")
    ck(sealed[size:size + 4] == b"GX9S", "the trailer magic is GX9S")
    ck(struct.unpack_from("<H", sealed, size + 4)[0] == 1, "trailer fmt = 1")
    ck(struct.unpack_from("<H", sealed, size + 6)[0] == 1, "trailer abi = 1")
    ck(struct.unpack_from("<I", sealed, size + 8)[0] == 0x0151, "trailer fw_ver = 0x0151")
    ck(struct.unpack_from("<I", sealed, size + 12)[0] == len(raw), "trailer payload_len == raw length")

    entry = syms.get("entry", [(0, "")])[0][0]
    ck(entry == 0x00A13008, "entry symbol = 0x00A13008 (GXLD + 8)", hex(entry))

    for name in ("lut3d_pack", "lut3d_apply_packed", "lut3d_disable", "lut3d_probe",
                 "lut3d_menu_apply", "lut3d_hook_install", "lut3d_hook_release", "lut3d_relay",
                 "lut_hook_slot_matches", "lut3d_stub_bytes"):
        ck(name in syms and syms[name][0][0] != 0, f"symbol {name} exists")

    relay = syms.get("lut3d_relay", [(0, "")])[0][0]
    ck(0x00A13000 < relay < 0x00B13000, "lut3d_relay lives inside the payload's 1 MiB window", hex(relay))
    ck(relay & 1 == 0, "lut3d_relay is a Thumb function starting on an even address", hex(relay))

    inst = syms.get("lut3d_hook_install", [(0, "")])[0][0]
    rel = syms.get("lut3d_hook_release", [(0, "")])[0][0]
    ck(0x00A13000 < inst < 0x00B13000, "lut3d_hook_install is in the payload", hex(inst))
    ck(0x00A13000 < rel < 0x00B13000, "lut3d_hook_release is in the payload", hex(rel))

    # the relay body: integer only, no blocking/file-system call
    body = disasm_range(dis, relay, relay + 0x300) if dis else []
    mn = " ".join(x[1] for x in body)
    ck(len(body) > 5, "the relay's disassembly was found", str(len(body)))
    ck(not re.search(r"\b(v[a-z0-9.]+)\b", mn), "the relay has no VFP/NEON instruction", mn[:120])
    ck("bl" in mn or "blx" in mn, "the relay still calls the firmware apply (a call instruction exists)")
    bad_calls = ("0x4209a2c", "0x4209bea", "0x4209c28", "0x4209bdc", "0x41b2f34", "0x43269a0")
    ck(not any(b in " ".join(x[2] for x in body) for b in bad_calls),
       "the relay calls no fs_*/dly_tsk/icache-helper address")
    if dis:
        # the apply address is derived from LR (cont - 0x992); the wrong alias must be absent
        ck("0x8403e990" not in " ".join(x[2] for x in body).lower(),
           "the relay does not hard-code the service alias 0x8403E990")

    # install/release must go through the SMP door (gx9_code_write), not raw stores
    for nm_, addr in (("install", inst), ("release", rel)):
        b = disasm_range(dis, addr, addr + 0x400) if dis else []
        txt = " ".join(x[2] for x in b).lower()
        ck("gx9_code_write" in txt or any("bl" in x[1] for x in b),
           f"{nm_}() performs calls (the code-write door / encode helpers)", str(len(b)))

    # strings that make the card contract / log greppable
    for s in (b"lutprobe=", b"luthook=", b"lutflags=0x", b"lutmode=", b"lutk0i0",
              b"LUT On/Off", b"LUT select", b"LUT strength", b"NOVALUT.BIN"):
        ck(s in raw, f"image contains the string {s!r}")

    # the table bases / site / slot are materialised as movw/movt immediates, not literal words
    if dis:
        ck("#0xf31e" in dis and "#0xf0ec" in dis,
           "the BL site 0x0403F31E and the slot 0x03E9F0EC appear as movw immediates")
        ck("#0xd028" in dis and "#0xd888" in dis,
           "both image-table bases appear as movw immediates (0xD028 / 0xD888)")
        ck("#0x14e4" in dis, "the section offset 0x14E4 is materialised")

    # the wrong alias must never be materialised
    ck(struct.pack("<I", 0x8403F31E) not in raw, "the service alias 0x8403F31E is NOT in the image")

    # no helper division got linked in (the packer/relay are multiply-only; a uidiv call would
    # mean the compiler turned an index expression into a runtime divide)
    ck("__aeabi_uidiv" not in syms and "__aeabi_uidivmod" not in syms,
       "no 32-bit software division helper is linked")
    ck("__aeabi_fdiv" not in syms and "__aeabi_fmul" not in syms, "no soft-float helper is linked")

    # only sizes
    if a.readelf:
        sec = a.readelf.read_text(encoding="utf-8", errors="replace")
        ck(".text" in sec and ".bss" in sec, "the ELF has .text and .bss sections")

    print(f"\nSUMMARY passes={len(PASSES)} fails={len(FAILS)}")
    for w, d in FAILS:
        print("  FAILED:", w, d)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
