#!/usr/bin/env python3
"""fw.py -- read-only GX9 firmware access helper for the EGL-layer study.

Everything here is READ ONLY: modules under out/gx9_dec/ are opened 'rb' and never written.

Module -> runtime base table
---------------------------
Bases are the ones already proven in this workspace (reports/firmware-map-2026-12-09.md,
reports/menu-draw-2026-12-09.md, reports/install-safety-2026-12-09.md) and re-checked here by
asserting a known instruction word at a known function entry (see `selfcheck()`):

    03_program.bin     0x03E80000   (0x0405F850 = 2d e9 f0 4f  push.w {r4-r11,lr})
    05_postboot1.bin   0x047F0000   (0x047F9C64 = 70 b5        push {r4,r5,r6,lr})
    06_postboot2.bin   0x04C30000

The UPD section table's "load" column is NOT these addresses (it is the container's own
placement field); do not use it.

Thumb BL decoding is byte-pattern based, not linear disassembly -- the same reason
kit/callsites.py exists: capstone driven linearly desynchronises the moment it meets data.
`bl_sites()` here is a re-implementation of kit/callsites.py's strict rule
(h1 & 0xF800 == 0xF000, h2 & 0xC000 == 0xC000 and h2 & 0x8000) so this directory stays
self-contained.
"""
from __future__ import annotations

import os

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))   # workspace root (private/eglhook/scripts -> .)
DEC = os.path.join(ROOT, "out", "gx9_dec")

# name -> (runtime base, file)
MODULES = {
    "loader1": (0x00000000, "00_loader1.bin"),
    "loader2": (0x00001000, "01_loader2.bin"),
    "loader3": (0x00009000, "02_loader3.bin"),
    "program": (0x03E80000, "03_program.bin"),
    "postboot1": (0x047F0000, "05_postboot1.bin"),
    "postboot2": (0x04C30000, "06_postboot2.bin"),
    "postboot3": (0x05000000, "07_postboot3.bin"),
    "postboot4": (0x05020000, "08_postboot4.bin"),
    "postboot5": (0x05040000, "09_postboot5.bin"),
}

# (va, expected u32) -- a module whose bytes do not match is refused, not guessed at
KNOWN_WORDS = {
    "program": [(0x0405F850, 0x4FF0E92D)],    # push.w {r4-r11,lr}
    "postboot1": [(0x047F9C64, 0x4605B570)],  # eglSwapBuffers entry: push {r4,r5,r6,lr}; mov r5,r0
}

_cache: dict[str, bytes] = {}


def module_data(name: str) -> bytes:
    if name not in _cache:
        with open(os.path.join(DEC, MODULES[name][1]), "rb") as f:
            _cache[name] = f.read()
    return _cache[name]


def module_of(va: int) -> tuple[str, int]:
    """(module, offset) containing va. Raises KeyError if no module covers it."""
    for name, (base, _fn) in MODULES.items():
        if base <= va < base + len(module_data(name)):
            return name, va - base
    raise KeyError(f"no module covers {va:#010x}")


def read(va: int, n: int) -> bytes:
    name, off = module_of(va)
    data = module_data(name)
    if off + n > len(data):
        raise KeyError(f"{va:#010x}+{n:#x} runs past the end of {name}")
    return data[off:off + n]


def u16(va: int) -> int:
    return int.from_bytes(read(va, 2), "little")


def u32(va: int) -> int:
    return int.from_bytes(read(va, 4), "little")


def s32(va: int) -> int:
    v = u32(va)
    return v - (1 << 32) if v & 0x80000000 else v


def cstr(va: int, maxlen: int = 96) -> str:
    """NUL-terminated latin-1 string at va (module bounds enforced)."""
    name, off = module_of(va)
    data = module_data(name)
    chunk = data[off:off + maxlen]
    z = chunk.split(b"\x00")[0]
    return z.decode("latin-1", "replace")


_md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
_md.detail = False
_md.syntax = 0  # CS_OPT_SYNTAX_DEFAULT; no ARM register-name aliasing surprises


def disasm(va: int, length: int):
    """Linear disassembly of [va, va+length). Stops at the first undecodable byte pair.

    This is safe for whole FUNCTIONS verified to be code; never use it to sweep a segment
    looking for call sites (see the module docstring).
    """
    out = []
    name, off = module_of(va)
    data = module_data(name)
    code = data[off:off + length]
    for ins in _md.disasm(code, va):
        out.append((ins.address, ins.bytes, ins.mnemonic, ins.op_str))
    return out


def _thumb_bl_imm(h1: int, h2: int):
    if (h1 & 0xF800) != 0xF000:
        return None
    if (h2 & 0x8000) == 0 or (h2 & 0xC000) != 0xC000:
        return None
    s = (h1 >> 10) & 1
    imm10 = h1 & 0x3FF
    j1 = (h2 >> 13) & 1
    j2 = (h2 >> 11) & 1
    imm11 = h2 & 0x7FF
    i1 = 1 ^ j1 ^ s
    i2 = 1 ^ j2 ^ s
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | (imm10 << 12) | (imm11 << 1)
    if s:
        imm -= 1 << 25
    return imm


_bl_index: dict[str, dict[int, list[int]]] = {}


def _bl_index_for(name: str) -> dict[int, list[int]]:
    """target VA -> [call site VAs] for one module (2-byte aligned strict BL scan)."""
    if name in _bl_index:
        return _bl_index[name]
    data = module_data(name)
    base = MODULES[name][0]
    idx: dict[int, list[int]] = {}
    for i in range(0, len(data) - 3, 2):
        h1 = data[i] | (data[i + 1] << 8)
        if (h1 & 0xF800) != 0xF000:
            continue
        h2 = data[i + 2] | (data[i + 3] << 8)
        imm = _thumb_bl_imm(h1, h2)
        if imm is None:
            continue
        site = base + i
        idx.setdefault(site + 4 + imm, []).append(site)
    _bl_index[name] = idx
    return idx


def callers(va: int, modules=None) -> list[int]:
    """All `bl` sites whose target is exactly va. Known blind spot: tail-call `b.w`."""
    names = modules or list(MODULES)
    hits: list[int] = []
    for name in names:
        hits.extend(_bl_index_for(name).get(va, []))
    return sorted(hits)


def bl_targets_in(va: int, length: int) -> list[int]:
    """`bl` targets inside a known code range, in order (reads the encoding at each site)."""
    out = []
    for i in range(0, length - 3, 2):
        h1 = u16(va + i)
        h2 = u16(va + i + 2)
        imm = _thumb_bl_imm(h1, h2)
        if imm is not None:
            out.append(va + i + 4 + imm)
    return out


def selfcheck() -> None:
    for mod, words in KNOWN_WORDS.items():
        for va, want in words:
            got = u32(va)
            if got != want:
                raise SystemExit(f"SELFCHECK FAIL {mod} @ {va:#010x}: {got:#010x} != {want:#010x}")


if __name__ == "__main__":
    selfcheck()
    for n, (b, f) in MODULES.items():
        print(f"{n:10s} base {b:#010x} size {len(module_data(n)):#09x}  {f}")
    print("selfcheck OK")
