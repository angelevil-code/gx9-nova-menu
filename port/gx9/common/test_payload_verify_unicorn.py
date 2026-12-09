#!/usr/bin/env python3
"""test_payload_verify_unicorn.py -- run the REAL ARM payload_verify() under unicorn.

Why unicorn and not a host build: PORT/gx9/PAYLOAD-RULES.md rule 1 says any payload code runs as a
real binary before it goes on a card, and rule 2 says this box's clang has a known miscompile at
-O1/-Os for a particular copy loop.  A host-compiled unit test would prove neither.  So this
harness compiles payload_verify.c with the exact flags every GX9 payload object uses, links it at
0x00B00000 with payload_verify_test.ld, loads the flat image into unicorn, and drives it with a
bitmask driver (test_payload_verify.c) plus direct calls from Python.

The sample is a REAL payload: out/GX9LDR_HOOKDRAW.BIN (11 KB, GXLD size word == file length) with
a trailer applied by kit/payload_seal.py at fw 0x0151 / abi 1.  It is planted at the real payload
base 0x00A13000, so addresses and image bytes are the ones the camera would see.

Assertions
  C side   bits 0..20 of payload_verify_test_main() -- PASS this, CRC that, old format, truncated,
           magic, ABI, fw with/without flag bit0, undefined flags, fmt, reserved, pad, CRC field,
           caller size word, NULL, <12 B, selftest, >1 MiB   (21)
  E2E      a real GXLD demo payload that calls payload_verify() and returns on a bad verdict:
           sealed -> work happens; corrupt/old -> nothing is written and the verdict is recorded
  Python   the same image called directly: PASS, one flipped byte -> -4, image-only -> 1, purity
           (memory unchanged), mask has no unknown bits, object has no undefined symbols and no
           writable .data, zlib cross-check of the CRC                        (>=8)
  Sizes    .o and loadable text/rodata/bss are printed and the "no selftest" variant measured

usage: python port/gx9/common/test_payload_verify_unicorn.py [--keep]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]                      # nova-gx9
OUT = HERE / "out"
sys.path.insert(0, str(ROOT))

from kit import payload_seal as seal         # noqa: E402

try:
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, \
        UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP
except ImportError:                          # pragma: no cover
    print("FAIL: python unicorn is not installed (pip install unicorn)")
    sys.exit(2)

# --- geometry -------------------------------------------------------------------------------
CODE_BASE = 0x00B00000                       # harness image
CODE_SIZE = 0x00010000
SAMPLE_BASE = 0x00A13000                     # the real GX9 payload base (nova_payload_gx9.ld)
SAMPLE_SIZE = 0x00040000                     # 256 KiB: room for today's 200 KiB payloads; stops
                                             # short of the harness image at 0x00B00000
MARKER = 0x00E00000                          # demo payload's RAM marker (never a fw address)
STACK_TOP = 0x00C0F000
STOP_ADDR = 0x00D00000

CF = ("--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC "
      "-fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access "
      "-fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections -Wall -Wextra")

REAL_CANDIDATES = ["GX9LDR_HOOKDRAW.BIN", "GX9LDR_NOVAHOLD.BIN", "GX9LDR_NAVV2.BIN",
                   "GX9LDR.BIN"]

# name of every C-side bit, in bit order -- a missing/failed bit is printed by name
C_BITS = [
    (0,  "real sealed sample: PASS"),
    (1,  "second call still PASS (stateless)"),
    (2,  "flip last code byte -> -4 (CRC)"),
    (3,  "flip middle code byte -> -4 (CRC)"),
    (4,  "one byte short -> -3 (length)"),
    (5,  "image only, no trailer -> 1 (old format)"),
    (6,  "GXLD magic broken -> -2"),
    (7,  "trailer magic destroyed -> 1 (no trailer)"),
    (8,  "trailer abi+1 -> -6"),
    (9,  "fw+1 with flag bit0 -> -7"),
    (10, "fw+1 without flag bit0 -> 0"),
    (11, "undefined flag bit -> -8"),
    (12, "fmt=2 -> -5"),
    (13, "reserved word != 0 -> -10"),
    (14, "trailer pad byte != 0 -> -10"),
    (15, "crc field ^1 -> -4"),
    (16, "caller size word +1 -> -3"),
    (17, "NULL base -> -1"),
    (18, "avail_len 11 -> -1"),
    (19, "payload_verify_selftest() == 0"),
    (20, "avail_len > 1 MiB -> -9"),
]

CHECKS = 0
FAILS = 0


def ck(ok, what, detail=""):
    global CHECKS, FAILS
    CHECKS += 1
    if not ok:
        FAILS += 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


def tool(name: str) -> str:
    """Locate a tool in the repo's LLVM (tools/llvm/bin, llvm-mingw) regardless of PATH/PATHEXT.

    On this box llvm-mingw ships BOTH a 1.4 KB extension-less `ld.lld` wrapper script and
    `ld.lld.exe`; launching the script through CreateProcess is WinError 193, so on Windows the
    .exe wins."""
    p = ROOT / "tools" / "llvm" / "bin" / name
    win = p.with_name(p.name + ".exe")
    cands = (win, p) if os.name == "nt" else (p, win)
    for cand in cands:
        if cand.exists():
            return str(cand)
    found = shutil.which(name) or shutil.which(name + ".exe")
    if found:
        return found
    print(f"FAIL: toolchain tool {name!r} not found under {p.parent} or on PATH\n"
          f"      (source tools/env.sh, or install the repo LLVM)")
    sys.exit(2)


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", **kw)


def need(p: Path, what: str):
    if not p.exists():
        print(f"FAIL: {what} missing at {p}")
        sys.exit(2)
    return p


def build() -> tuple[Path, Path, dict]:
    OUT.mkdir(parents=True, exist_ok=True)
    src_pv = HERE / "payload_verify.c"
    src_test = HERE / "test_payload_verify.c"
    ld = HERE / "payload_verify_test.ld"
    for p in (src_pv, src_test, ld):
        need(p, p.name)

    flags = CF.split() + ["-I", str(HERE)]
    pv_o, test_o = OUT / "payload_verify.o", OUT / "test_payload_verify.o"
    nost_o = OUT / "payload_verify_noselftest.o"
    elf, flat = OUT / "pvtest.elf", OUT / "pvtest.bin"

    steps = [
        ("compile payload_verify.c", [tool("clang")] + flags + ["-c", str(src_pv), "-o", str(pv_o)]),
        ("compile test_payload_verify.c",
         [tool("clang")] + flags + ["-c", str(src_test), "-o", str(test_o)]),
        ("compile payload_verify.c (no selftest, size reference)",
         [tool("clang")] + flags + ["-DPAYLOAD_VERIFY_NO_SELFTEST", "-c", str(src_pv),
                                    "-o", str(nost_o)]),
        ("link at 0x00B00000",
         [tool("ld.lld"), "-T", str(ld), "--entry=payload_verify", "--no-undefined",
          str(pv_o), str(test_o), "-o", str(elf)]),
        ("flat image",
         [tool("llvm-objcopy"), "-O", "binary", str(elf), str(flat)]),
    ]
    for what, cmd in steps:
        p = run(cmd)
        if p.returncode != 0:
            print(f"FAIL: {what}\n{p.stdout}\n{p.stderr}")
            sys.exit(2)

    sizes = {"pv_o_sections": section_sizes(pv_o), "pv_nost_sections": section_sizes(nost_o),
             "pv_o_bytes": pv_o.stat().st_size, "nost_o_bytes": nost_o.stat().st_size,
             "flat_bytes": flat.stat().st_size}

    # the integration demo: a real GXLD image that runs payload_verify() and returns on failure
    demo_c, demo_ld = HERE / "payload_verify_demo.c", HERE / "payload_verify_demo.ld"
    for p in (demo_c, demo_ld):
        need(p, p.name)
    demo_o, demo_elf, demo_bin = OUT / "payload_verify_demo.o", OUT / "demo.elf", OUT / "demo.bin"
    for what, cmd in (
        ("compile payload_verify_demo.c",
         [tool("clang")] + flags + ["-c", str(demo_c), "-o", str(demo_o)]),
        ("link demo as a GXLD image",
         [tool("ld.lld"), "-T", str(demo_ld), "--entry=entry", "--no-undefined",
          str(nost_o), str(demo_o), "-o", str(demo_elf)]),
        ("demo flat image", [tool("llvm-objcopy"), "-O", "binary", str(demo_elf), str(demo_bin)]),
    ):
        p = run(cmd)
        if p.returncode != 0:
            print(f"FAIL: {what}\n{p.stdout}\n{p.stderr}")
            sys.exit(2)
    # pad the flat image up to the GXLD size word, exactly like the real build script does
    raw = demo_bin.read_bytes()
    if raw[:4] != b"GXLD":
        print("FAIL: demo image does not start with GXLD (linker layout drifted)")
        sys.exit(2)
    want = int.from_bytes(raw[4:8], "little")
    if len(raw) > want or want - len(raw) > 3:
        print(f"FAIL: demo size word {want} vs flat {len(raw)}")
        sys.exit(2)
    demo_bin.write_bytes(raw + b"\0" * (want - len(raw)))

    return flat, pv_o, sizes, (demo_elf, demo_bin)


def build_at(opt: str) -> tuple[Path, Path]:
    """Link the same two objects at another -O level (the harness's own build is -O1).

    port/gx9/PAYLOAD-RULES.md rule 2: this box's clang miscompiles a copy loop at -O1/-Os
    (-O2 as well).  verify is a loop-heavy function, so the same 21 checks are re-run at -O2
    and -Os instead of trusting one level."""
    flags = CF.replace("-O1", f"-{opt}").split() + ["-I", str(HERE)]
    pv = OUT / f"payload_verify_{opt}.o"
    tst = OUT / f"test_payload_verify_{opt}.o"
    elf = OUT / f"pvtest_{opt}.elf"
    flat = OUT / f"pvtest_{opt}.bin"
    for what, cmd in (
        (f"compile payload_verify.c -{opt}",
         [tool("clang")] + flags + ["-c", str(HERE / "payload_verify.c"), "-o", str(pv)]),
        (f"compile test_payload_verify.c -{opt}",
         [tool("clang")] + flags + ["-c", str(HERE / "test_payload_verify.c"), "-o", str(tst)]),
        (f"link -{opt}",
         [tool("ld.lld"), "-T", str(HERE / "payload_verify_test.ld"), "--entry=payload_verify",
          "--no-undefined", str(pv), str(tst), "-o", str(elf)]),
        (f"flat -{opt}", [tool("llvm-objcopy"), "-O", "binary", str(elf), str(flat)]),
    ):
        r = run(cmd)
        if r.returncode != 0:
            print(f"FAIL: {what}\n{r.stdout}\n{r.stderr}")
            sys.exit(2)
    return flat, elf


def section_sizes(obj: Path) -> dict:
    """Sum allocatable section sizes the way the real payload linker spends them.

    .ARM.exidx* is discarded by both linker scripts, so it is not payload cost -- but it is in the
    .o, so report both numbers instead of quietly picking one."""
    out = run([tool("llvm-size"), "-A", str(obj)])
    groups = {"text": 0, "rodata": 0, "data": 0, "bss": 0, "exidx": 0}
    for line in out.stdout.splitlines():
        parts = line.split()
        if len(parts) < 2 or not parts[0].startswith("."):
            continue
        name, size = parts[0], parts[1]
        try:
            n = int(size)
        except ValueError:
            continue
        if name.startswith(".text"):
            groups["text"] += n
        elif name.startswith(".rodata"):
            groups["rodata"] += n
        elif name.startswith(".data"):
            groups["data"] += n
        elif name.startswith(".bss"):
            groups["bss"] += n
        elif name.startswith(".ARM.exidx"):
            groups["exidx"] += n
    groups["loadable"] = groups["text"] + groups["rodata"] + groups["data"]
    return groups


def nm(elf: Path) -> dict:
    out = run([tool("llvm-nm"), str(elf)])
    syms = {}
    for line in out.stdout.splitlines():
        parts = line.split()
        if len(parts) == 3:
            syms[parts[2]] = int(parts[0], 16)
        elif len(parts) == 2 and parts[0] in ("U",):
            syms[parts[1]] = None
    return syms


def pick_real_payload() -> tuple[Path, bytes]:
    for name in REAL_CANDIDATES:
        p = ROOT / "out" / name
        if p.exists():
            data = p.read_bytes()
            if data[:4] == b"GXLD" and len(data) >= 12:
                size = int.from_bytes(data[4:8], "little")
                if size == len(data):
                    return p, data
    # last resort: a synthetic but structurally valid image (kept so the harness never lies
    # about a skipped test); the run prints which sample it used.
    data = b"GXLD" + (4096).to_bytes(4, "little") + (0x00A13009).to_bytes(4, "little")
    data += bytes((i * 13 + 5) & 0xFF for i in range(4096 - 8))
    return Path("<synthetic>"), data


def s32(v: int) -> int:
    return v - (1 << 32) if v & 0x80000000 else v


class Machine:
    def __init__(self, flat: bytes, sealed: bytes, syms: dict):
        if len(sealed) > SAMPLE_SIZE:
            raise RuntimeError(f"sample {len(sealed)} B does not fit the {SAMPLE_SIZE} B window")
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc.mem_map(CODE_BASE, CODE_SIZE)
        self.uc.mem_map(SAMPLE_BASE, SAMPLE_SIZE)
        self.uc.mem_map(STACK_TOP & ~0xFFFF, 0x10000)
        self.uc.mem_map(STOP_ADDR, 0x1000)
        self.uc.mem_map(MARKER, 0x1000)              # demo payload's RAM marker
        self.uc.mem_write(CODE_BASE, flat)
        self.uc.mem_write(SAMPLE_BASE, sealed)
        self.syms = syms
        self.planted = bytes(sealed)

    def write_sample(self, blob: bytes):
        blob = bytes(blob)                       # unicorn wants bytes, not bytearray
        self.uc.mem_write(SAMPLE_BASE, blob)
        self.planted = blob

    def read_sample(self, n: int) -> bytes:
        return bytes(self.uc.mem_read(SAMPLE_BASE, n))

    def call(self, name: str, *args) -> int:
        return self.call_addr(self.syms[name], *args)

    def call_addr(self, fn: int, *args) -> int:
        uc = self.uc
        for reg, val in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2), args):
            uc.reg_write(reg, val & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
        uc.reg_write(UC_ARM_REG_LR, STOP_ADDR | 1)
        try:
            uc.emu_start(fn | 1, STOP_ADDR, count=200_000_000)
        except Exception as e:                      # noqa: BLE001
            raise RuntimeError(f"{name}: {type(e).__name__}: {e} "
                               f"at pc=0x{uc.reg_read(UC_ARM_REG_PC):08X}") from e
        return s32(uc.reg_read(UC_ARM_REG_R0))


def main(argv) -> int:
    print("== build ==")
    flat_path, pv_o, sizes, demo = build()
    flat = flat_path.read_bytes()
    syms = nm(OUT / "pvtest.elf")
    for nmneed in ("payload_verify", "payload_verify_selftest", "payload_verify_test_main"):
        need_sym = nmneed in syms
        ck(need_sym, f"symbol {nmneed} linked", f"0x{syms.get(nmneed, 0):08X}")
    print(f"  image {len(flat)} B, code 0x{CODE_BASE:08X}, sample 0x{SAMPLE_BASE:08X}")

    # --- object hygiene: no libc, no writable data ------------------------------------------
    undef = run([tool("llvm-nm"), "-u", str(pv_o)]).stdout.strip()
    ck(undef == "", "payload_verify.o has no undefined symbols (no libc)", undef or "none")
    ck(sizes["pv_o_sections"]["data"] == 0,
       "payload_verify.o has no writable .data (no __data load copy needed)",
       f"data={sizes['pv_o_sections']['data']} B")
    ck(sizes["pv_o_sections"]["rodata"] >= 64,
       "CRC nibble table is present in .rodata", f"{sizes['pv_o_sections']['rodata']} B")

    # --- the real payload + a real trailer ---------------------------------------------------
    src, image = pick_real_payload()
    ck(image[:4] == b"GXLD", f"sample image is GXLD ({src.name})", f"{len(image)} B")
    ck(int.from_bytes(image[4:8], "little") == len(image),
       "sample image's GXLD size word equals its real length")
    sealed, trailer = seal.seal_bytes(image, fw_ver=0x0151, abi=1, flags=0)
    ck(len(sealed) == len(image) + seal.TRAILER_SIZE, "seal appends exactly TRAILER_SIZE bytes",
       f"{len(image)} -> {len(sealed)} B")
    ck(trailer.payload_len == len(image), "trailer payload_len == image length")
    ck(trailer.crc == (zlib.crc32(image) & 0xFFFFFFFF),
       "trailer CRC equals zlib.crc32 of the image", f"0x{trailer.crc:08X}")
    ck(image[4:8] == sealed[4:8], "seal leaves the GXLD size word untouched")

    # --- run ---------------------------------------------------------------------------------
    m = Machine(flat, sealed, syms)
    hdr = int.from_bytes(sealed[4:8], "little")
    total = len(sealed)
    print("\n== C side (payload_verify_test_main, 21 checks) ==")
    try:
        mask = m.call("payload_verify_test_main", SAMPLE_BASE, total)
    except RuntimeError as e:
        ck(False, "payload_verify_test_main ran to completion", str(e))
        return 1
    for bit, what in C_BITS:
        ck(bool(mask & (1 << bit)), f"bit{bit:2d} {what}")
    ck(mask & ~((1 << len(C_BITS)) - 1) == 0, "driver returned no bits outside the contract",
       f"mask=0x{mask:05X}")

    print("\n== Python side (same image, direct calls) ==")
    ck(m.read_sample(total) == sealed, "memory is unchanged after every mutation/restore")
    rc = m.call("payload_verify", SAMPLE_BASE, hdr, total)
    ck(rc == 0, "payload_verify(real sealed payload) == 0", str(rc))

    bad = bytearray(sealed)
    bad[len(image) // 2] ^= 0x04
    m.write_sample(bad)
    rc = m.call("payload_verify", SAMPLE_BASE, hdr, total)
    ck(rc == -4, "payload_verify(one flipped code byte) == -4", str(rc))

    m.write_sample(sealed[:total - 1])
    rc = m.call("payload_verify", SAMPLE_BASE, hdr, total - 1)
    ck(rc == -3, "payload_verify(truncated trailer) == -3", str(rc))

    m.write_sample(sealed[:hdr])
    rc = m.call("payload_verify", SAMPLE_BASE, hdr, hdr)
    ck(rc == 1, "payload_verify(image only, no trailer) == 1 (old-format policy)", str(rc))

    m.write_sample(sealed)
    rc = m.call("payload_verify", SAMPLE_BASE, hdr, total)
    ck(rc == 0 and m.read_sample(total) == sealed, "verify is pure on the real sample")

    implausible = run([tool("llvm-objdump"), "-h", str(pv_o)]).stdout
    ck(" .data " not in implausible and not any(
        line.split()[1].startswith(".data") for line in implausible.splitlines()
        if len(line.split()) > 1 and line.split()[0].isdigit()),
       "object dump confirms no .data section")

    # --- integration demo --------------------------------------------------------------------
    print("\n== integration demo (a real GXLD payload that returns on a bad verdict) ==")
    demo_elf, demo_bin = demo
    dsyms = nm(demo_elf)
    ck(dsyms.get("entry") == SAMPLE_BASE + 8,
       "demo entry sits at image+8 (the stub's entry contract)",
       f"0x{dsyms.get('entry', 0):08X}")
    demo_img = demo_bin.read_bytes()
    ck(int.from_bytes(demo_img[4:8], "little") == len(demo_img),
       "demo GXLD size word equals its flat length", f"{len(demo_img)} B")
    demo_sealed = seal.seal_bytes(demo_img, fw_ver=0x0151, abi=1)[0]
    st_addr = SAMPLE_BASE + 0x30000          # fake loader_status: {open_rc, bytes_read, ret, tries}

    def run_demo(blob):
        m.uc.mem_write(MARKER, b"\0" * 8)
        m.write_sample(blob)
        m.uc.mem_write(st_addr, struct.pack("<IIII", 0, len(blob), 0, 0))
        reg = m.call_addr(dsyms["entry"], st_addr)
        return reg, struct.unpack("<II", bytes(m.uc.mem_read(MARKER, 8)))

    rc, (mark, why) = run_demo(demo_sealed)
    ck(rc == 0 and mark == 0x600D and why == 0,
       "sealed image: payload does its work (marker 0x600D)", f"mark=0x{mark:04X} why={why}")

    bad = bytearray(demo_sealed)
    bad[12] ^= 0x01                           # first code byte after the 8-byte head
    rc, (mark, why) = run_demo(bad)
    ck(rc == 0 and mark == 0 and why == 0xFFFFFFFC,
       "one flipped byte: NO work done, verdict recorded as -4 (then return -> stock)",
       f"mark=0x{mark:04X} why={why - (1 << 32) if why & 0x80000000 else why}")

    rc, (mark, why) = run_demo(demo_img)      # image only: old format, policy = strict
    ck(rc == 0 and mark == 0 and why == 1,
       "old format (no trailer): NO work done, verdict recorded as 1", f"mark=0x{mark:04X} why={why}")

    # --- differential: the camera verdict must equal the PC verdict --------------------------
    # kit/payload_seal.py and payload_verify.c are two implementations of one contract; if their
    # check order or a boundary ever diverges, the PC would call a card "PASS" that the camera
    # refuses (or worse).  60 mutations -- bit flips anywhere, truncations, header/trailer field
    # edits -- and every verdict compared.
    print("\n== differential: payload_verify (ARM) vs payload_seal.verify (PC), 60 cases ==")
    rng = random.Random(0x9C7A)
    cases = []
    for _ in range(40):
        b = bytearray(sealed)
        off = rng.randrange(len(b))
        b[off] ^= 1 << rng.randrange(8)
        cases.append(("flip@%d" % off, bytes(b)))
    for k in (1, 2, 3, 39, 40, 41, 200):
        cases.append(("trunc%d" % k, bytes(sealed[:-k])))
    for off in (0x00, 0x04, 0x05, hdr, hdr + 0x04, hdr + 0x06, hdr + 0x08, hdr + 0x0C,
                hdr + 0x10, hdr + 0x14, hdr + 0x18, hdr + 0x1C, hdr + 0x20):
        b = bytearray(sealed)
        b[off] ^= 0xFF
        cases.append(("field@0x%X" % off, bytes(b)))

    diff_bad = []
    for name, blob in cases:
        py = seal.verify_bytes(blob, expect_fw=0x0151, expect_abi=1).rc
        m.write_sample(blob)
        word = (int.from_bytes(blob[4:8], "little") if len(blob) >= 8 else 0)
        cam = m.call("payload_verify", SAMPLE_BASE, word, len(blob))
        if py != cam:
            diff_bad.append(f"{name}: pc={py} cam={cam}")
    ck(not diff_bad, f"all {len(cases)} mutations get the same verdict on both sides",
       "; ".join(diff_bad[:4]) if diff_bad else "exact match")
    m.write_sample(sealed)                        # leave the sample clean for the demo

    # --- optimisation sweep ------------------------------------------------------------------
    print("\n== other optimisation levels (same 21 checks) ==")
    full_mask = (1 << len(C_BITS)) - 1
    for opt in ("O2", "Os"):
        try:
            oflat, oelf = build_at(opt)
            om = Machine(oflat.read_bytes(), sealed, nm(oelf))
            omask = om.call("payload_verify_test_main", SAMPLE_BASE, total)
            ck(omask == full_mask, f"-{opt}: all {len(C_BITS)} checks pass",
               f"mask=0x{omask:05X}")
        except RuntimeError as e:
            ck(False, f"-{opt}: payload_verify_test_main ran", str(e))

    # --- size report -------------------------------------------------------------------------
    print("\n== sizes (clang 23.1.7, payload flags) ==")
    for label, key in (("with selftest   ", "pv_o_sections"),
                       ("without selftest", "pv_nost_sections")):
        g = sizes[key]
        print(f"  {label}: .o {sizes['pv_o_bytes'] if key == 'pv_o_sections' else sizes['nost_o_bytes']:5d} B"
              f"   text {g['text']:4d} + rodata {g['rodata']:3d} + data {g['data']} + bss {g['bss']:3d}"
              f"  = loadable {g['loadable']:4d} B (+ bss {g['bss']})   "
              f"[discarded .ARM.exidx {g['exidx']} B in the .o]")

    print(f"\n{'=' * 60}\n{CHECKS - FAILS} PASS / {FAILS} FAIL  (assertions: C {len(C_BITS)}, "
          f"Python {CHECKS - len(C_BITS)})")
    return 0 if FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
