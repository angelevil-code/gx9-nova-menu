#!/usr/bin/env python3
"""check_loader.py -- build and verify the GX9 loader stub (out/loader_gx9.bin).

What it does
------------
1. rebuilds port/gx9/loader_gx9.S with tools/llvm (clang -> ld.lld
   -Ttext=0x3E9F000 -> llvm-objcopy) and compares the result byte-for-byte with
   out/loader_gx9.bin;
2. cross-checks every constant the stub claims against the artifact that proves
   it (port/gx9/sdk/gx9.h, out/gx9_memplan.json, reports/loader-hook.md);
3. disassembles the image at its *runtime* address 0x3E9F000 and walks it
   instruction by instruction: literal loads, call sites, loader_status fields,
   tail branch, branch ranges;
4. rejects any GX80 residue (addresses or the old file name) anywhere in the
   image, in both byte orders;
5. prints a per-instruction audit table, which is what reports/loader-stub.md
   cites.

Exit code 0 = every check passed.  Any FAIL -> exit 1.

Usage:  python port/gx9/check_loader.py [--keep]
Writing out/loader_gx9.bin is done by ld/objcopy into a temp dir; this script
never writes into the repository.
"""

import argparse
import hashlib
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import capstone
    from capstone import arm as cs_arm
except ImportError:                                    # pragma: no cover
    sys.exit("check_loader: python package 'capstone' is missing "
             "(pip install capstone -i https://pypi.tuna.tsinghua.edu.cn/simple)")

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "port" / "gx9" / "loader_gx9.S"
BIN = ROOT / "out" / "loader_gx9.bin"
SDK = ROOT / "port" / "gx9" / "sdk" / "gx9.h"
MEM = ROOT / "out" / "gx9_memplan.json"
HOOKMD = ROOT / "reports" / "loader-hook.md"
HOOKENC = ROOT / "out" / "loader_analysis" / "bl_encode_check.json"
LLVM = ROOT / "tools" / "llvm" / "bin"

SLOT_BASE = 0x03E9F000            # cross-checked against reports/loader-hook.md
HOOK_SITE = 0x0407D030            # ditto
CODE_LIMIT = 0x100                # loader_status starts at slot+0x100
IMAGE_SIZE = 0x120                # 0x100 code window + 32 B loader_status = 288

# GX80 values that must never appear in a GX9 stub (loader v6 + its targets).
GX80_ADDRS = {
    "gx80 stub slot 0x3F000": 0x0003F000,
    "gx80 loader_status 0x3F100": 0x0003F100,
    "gx80 payload 0x800000": 0x00800000,
    "gx80 payload entry 0x800009": 0x00800009,
    "gx80 tail-call v1.3 0x1A7862": 0x001A7862,
    "gx80 tail-call v1.2 0x1A77E6": 0x001A77E6,
    "gx80 hook v1.2 0x1A7EE0": 0x001A7EE0,
    "gx80 hook v1.3 0x1A7F5C": 0x001A7F5C,
    "fs_open v1.2 0x31777C": 0x0031777C,
    "fs_open v1.3 0x317850": 0x00317850,
    "fs_read v1.2 0x317888": 0x00317888,
    "fs_read v1.3 0x31795C": 0x0031795C,
    "fs_close v1.2 0x31787A": 0x0031787A,
    "fs_close v1.3 0x31794E": 0x0031794E,
    "dcache v1.2 0x43413C": 0x0043413C,
    "dcache v1.3 0x43423C": 0x0043423C,
    "icache v1.2 0x434250": 0x00434250,
    "icache v1.3 0x434350": 0x00434350,
}

RESULTS = []          # (level, name, detail)
VERBOSE = False       # -v: also echo every PASS line


def add(level, name, detail=""):
    RESULTS.append((level, name, detail))
    return level != "FAIL"


def ok(name, detail=""):
    return add("PASS", name, detail)


def fail(name, detail=""):
    add("FAIL", name, detail)
    return False


# --------------------------------------------------------------------------- #
# toolchain
# --------------------------------------------------------------------------- #
def tool(name):
    for cand in (LLVM / (name + ".exe"), LLVM / name):
        if cand.is_file():
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise SystemExit("check_loader: %s not found under %s (run . tools/env.sh)" % (name, LLVM))


def run(cmd, what):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as e:
        raise SystemExit("check_loader: %s could not start: %s" % (what, e))
    if p.returncode != 0:
        raise SystemExit("check_loader: %s failed (rc=%d)\n%s\n%s"
                         % (what, p.returncode, p.stdout, p.stderr))
    return p.stdout


def build(tmp):
    obj, elf, raw = tmp / "l.o", tmp / "l.elf", tmp / "l.bin"
    only, nmout = tmp / "l.text.bin", None
    run([tool("clang"), "--target=armv7a-none-eabi", "-march=armv7-a", "-mthumb",
         "-c", "-o", str(obj), str(SRC)], "clang -c loader_gx9.S")
    run([tool("ld.lld"), "-Ttext=0x%08X" % SLOT_BASE, "-e", "_start",
         "-o", str(elf), str(obj)], "ld.lld")
    run([tool("llvm-objcopy"), "-O", "binary", str(elf), str(raw)], "objcopy")
    run([tool("llvm-objcopy"), "-O", "binary", "--only-section=.text",
         str(elf), str(only)], "objcopy --only-section=.text")
    nmout = run([tool("llvm-nm"), "-n", "--defined-only", str(elf)], "llvm-nm")
    readelf = run([tool("llvm-readelf"), "-h", str(elf)], "llvm-readelf -h")
    return dict(raw=raw, only=only, nm=nmout, readelf=readelf)


def parse_nm(text):
    syms = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 3:
            try:
                syms[parts[2]] = int(parts[0], 16)
            except ValueError:
                pass
    return syms


# --------------------------------------------------------------------------- #
# source / evidence parsing
# --------------------------------------------------------------------------- #
def parse_src_defines(text):
    out = {}
    for m in re.finditer(r"^#define\s+(\w+)\s+(0x[0-9A-Fa-f]+)\b", text, re.MULTILINE):
        out[m.group(1)] = int(m.group(2), 16)
    return out


def parse_sdk(path):
    """fs_* / cache entry points from the fail-closed SDK header."""
    text = path.read_text(encoding="utf-8", errors="replace")
    table = {}
    unresolved = set(re.findall(r'#error\s+"gx9 unresolved:\s*(\w+)', text))
    for m in re.finditer(r"FW\(\s*[^,]*,\s*(\w+)\s*,\s*(0x[0-9A-Fa-f]+)", text):
        table[m.group(1)] = int(m.group(2), 16)
    for m in re.finditer(r"\(\*\s*const\s+(\w+)\)[^=]*=\s*[^;]*?(0x[0-9A-Fa-f]+)\s*;", text):
        table[m.group(1)] = int(m.group(2), 16)
    return table, unresolved


# --------------------------------------------------------------------------- #
# arm helpers
# --------------------------------------------------------------------------- #
def bl_thumb(addr, target):
    """Encode a Thumb-2 BL (T1).  Used to cross-check the hook-site bytes."""
    off = target - (addr + 4)
    if off % 2 or not (-(1 << 24) <= off < (1 << 24)):
        return None
    imm = off & 0x1FFFFFF
    s = (imm >> 24) & 1
    i1 = (imm >> 23) & 1
    i2 = (imm >> 22) & 1
    imm10 = (imm >> 12) & 0x3FF
    imm11 = (imm >> 1) & 0x7FF
    j1 = (i1 ^ s) ^ 1
    j2 = (i2 ^ s) ^ 1
    return struct.pack("<HH", 0xF000 | (s << 10) | imm10,
                       0xF800 | (j1 << 13) | (j2 << 11) | imm11)


def adr_target(insn):
    """Absolute target of ADR / ADR.W (capstone may call the wide form addw)."""
    regs = [o for o in insn.operands]
    if insn.mnemonic == "adr" and len(regs) >= 2:
        return ((insn.address + 4) & ~3) + regs[1].imm
    if insn.mnemonic == "addw" and len(regs) >= 3 and regs[1].type == cs_arm.ARM_OP_REG \
            and regs[1].reg == cs_arm.ARM_REG_PC:
        return ((insn.address + 4) & ~3) + regs[2].imm
    return None


def literal_addr(insn):
    """Effective address of a Thumb LDR (literal), else None."""
    for op in insn.operands:
        if op.type == cs_arm.ARM_OP_MEM and op.mem.base == cs_arm.ARM_REG_PC:
            return ((insn.address + 4) & ~3) + op.mem.disp
    return None


def dest_is_pc(insn):
    return bool(insn.operands) and insn.operands[0].type == cs_arm.ARM_OP_REG \
        and insn.operands[0].reg == cs_arm.ARM_REG_PC


DEF_MNEM = {"mov", "movs", "mov.w", "add", "adds", "add.w", "addw",
            "sub", "subs", "ldr", "ldr.w", "adr"}


def find_def(insns, idx, reg):
    """Nearest preceding instruction that writes `reg` (tiny dataflow for the stub)."""
    for j in range(idx - 1, -1, -1):
        if insns[j].mnemonic in DEF_MNEM and dest_reg(insns[j]) == reg:
            return j, insns[j]
    return None, None


def dest_reg(insn):
    return insn.reg_name(insn.operands[0].reg) if insn.operands and \
        insn.operands[0].type == cs_arm.ARM_OP_REG else None


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="build and verify out/loader_gx9.bin")
    ap.add_argument("--keep", action="store_true", help="keep the temp build dir")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="echo every PASS line, not just failures")
    args = ap.parse_args()
    global VERBOSE
    VERBOSE = args.verbose

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    src_text = SRC.read_text(encoding="utf-8")
    defines = parse_src_defines(src_text)
    sdk, sdk_unresolved = parse_sdk(SDK)

    print("=" * 78)
    print("loader_gx9 check  --  GX9 card-boot loader stub")
    print("  source : %s" % SRC.relative_to(ROOT).as_posix())
    print("  image  : %s" % BIN.relative_to(ROOT).as_posix())
    print("  slot   : 0x%08X   loader_status: 0x%08X   payload: 0x%08X"
          % (SLOT_BASE, SLOT_BASE + CODE_LIMIT, 0x00A13000))
    print("=" * 78)

    # ---- 0. the SDK header must still resolve the five entry points -------
    print("\n[0] evidence: port/gx9/sdk/gx9.h")
    need = {"fs_open": "FS_OPEN", "fs_read": "FS_READ", "fs_close": "FS_CLOSE",
            "dcache_clean": "DCACHE_CLEAN", "icache_invalidate_all": "ICACHE_INV_ALL"}
    resolved = True
    for hname, dname in need.items():
        if hname in sdk_unresolved or hname not in sdk:
            resolved = fail("sdk header resolves %s" % hname,
                            "#error unresolved -> the stub must use the documented "
                            "pool-patch fallback (reports/loader-stub.md 5.2)")
            continue
        if dname not in defines:
            resolved = fail("source defines %s" % dname)
            continue
        good = defines[dname] == sdk[hname]
        (ok if good else fail)("%s == gx9.h %s" % (dname, hname),
                               "0x%08X vs 0x%08X" % (defines[dname], sdk[hname]))
        resolved = resolved and good
    if not resolved:
        print("\nABORT: an entry point is unresolved; refusing to certify a stub "
              "that would branch to a guessed address.")
        return report()

    # ---- 1. build + reproducibility --------------------------------------
    tmp = Path(tempfile.mkdtemp(prefix="loader_gx9_"))
    try:
        b = build(tmp)
        raw = b["raw"].read_bytes()
        only_text = b["only"].read_bytes()
        nmout = b["nm"]
        readelf = b["readelf"]
        shipped = BIN.read_bytes() if BIN.is_file() else b""
        print("\n[1] rebuild with tools/llvm (clang/lld 23.1.7)")
        if raw == shipped:
            ok("rebuild is byte-identical to out/loader_gx9.bin",
               "sha256 %s" % hashlib.sha256(raw).hexdigest())
        else:
            fail("rebuild differs from out/loader_gx9.bin",
                 "built %d B, shipped %d B" % (len(raw), len(shipped)))
        (ok if only_text == raw else fail)(".text carries all image bytes")
        syms = parse_nm(nmout)
        m = re.search(r"Entry point address:\s+0x([0-9a-fA-F]+)", readelf)
        entry = int(m.group(1), 16) if m else -1
        (ok if entry & ~1 == SLOT_BASE else fail)(
            "ELF entry point == slot base (Thumb bit allowed)",
            "0x%X" % entry if m else "unparsed")
        missing = [s for s in ("_start", "ldr_name", "loader_gx9_pool",
                               "loader_gx9_pool_end", "loader_gx9_code_end",
                               "loader_gx9_image_end") if s not in syms]
        (ok if not missing else fail)("checker symbols present in the ELF", str(missing))
        code_end = syms.get("loader_gx9_code_end", SLOT_BASE) - SLOT_BASE
        image_end = syms.get("loader_gx9_image_end", SLOT_BASE) - SLOT_BASE
        (ok if syms.get("_start") == SLOT_BASE else fail)(
            "_start linked at 0x%08X" % SLOT_BASE, "got 0x%08X" % syms.get("_start", 0))
        (ok if code_end <= CODE_LIMIT else fail)(
            "code+string+pool fits below slot+0x100",
            "%d of %d B used, %d B headroom" % (code_end, CODE_LIMIT, CODE_LIMIT - code_end))
        (ok if image_end == IMAGE_SIZE else fail)(
            "image ends at slot+0x%X" % IMAGE_SIZE, "got +0x%X" % image_end)
    finally:
        if args.keep:
            print("   (temp build dir kept: %s)" % tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)

    # The audited bytes are the shipped artifact when it has the right size, so a
    # corrupted out/loader_gx9.bin is caught field by field; otherwise the rebuild.
    if shipped and len(shipped) == len(raw) == IMAGE_SIZE:
        img, audit_src = shipped, "out/loader_gx9.bin"
    else:
        img, audit_src = raw, "the rebuild (shipped file missing or wrong size)"

    # ---- 2. size / magic / string / padding ------------------------------
    print("\n[2] image shape")
    (ok if len(img) <= 288 else fail)("size <= 288 B (the GX80 slot size)", "%d B" % len(img))
    (ok if len(img) == IMAGE_SIZE else fail)(
        "size == 0x120 = 0x100 code window + 32 B loader_status", "%d B" % len(img))
    (ok if img[CODE_LIMIT:IMAGE_SIZE] == b"\x00" * 32 else fail)(
        "slot+0x100..+0x11F zeroed (loader_status initial image)")
    pad = img[code_end:CODE_LIMIT]
    (ok if pad == b"\xff" * len(pad) else fail)(
        "slot+0x%02X..+0xFF padded 0xFF like the GX80 installer" % code_end,
        "%d B" % len(pad))
    magic = defines.get("LDR_MAGIC")
    if magic is None:
        magic = 0x444C5847
        fail("source defines LDR_MAGIC")
    (ok if img.count(struct.pack("<I", magic)) == 1 else fail)(
        'magic "GXLD" present exactly once',
        "%d occurrence(s)" % img.count(struct.pack("<I", magic)))
    name = ""
    if "ldr_name" in syms:
        off = syms["ldr_name"] - SLOT_BASE
        end = img.find(b"\x00", off)
        name = img[off:end].decode("ascii", "replace")
        (ok if end > off and name.startswith("a:\\") and name.upper().endswith(".BIN") else fail)(
            "card path is a NUL-terminated a:\\....BIN string", repr(name))
        mname = re.search(r'#define\s+LDR_FILE\s+"([^"]*)"', src_text)
        default_name = mname.group(1).encode().decode("unicode_escape") if mname else None
        (ok if name == default_name else fail)(
            "image path == the source LDR_FILE default", "%r vs %r" % (name, default_name))
        (ok if name == "a:\\GX9LDR.BIN" else add(
            "INFO", "LDR_FILE is not the GX9 default", repr(name)))

    # ---- 3. cross-check the claimed constants ----------------------------
    print("\n[3] evidence: out/gx9_memplan.json + reports/loader-hook.md")
    mem = json.loads(MEM.read_text(encoding="utf-8"))
    layout = mem["layout"]
    payload = int(layout["payload_base"], 16)
    (ok if defines.get("PAYLOAD_BASE") == payload else fail)(
        "PAYLOAD_BASE == memplan layout.payload_base",
        "0x%08X vs 0x%08X" % (defines.get("PAYLOAD_BASE", -1), payload))
    pmax = defines.get("PAYLOAD_MAX", 0)
    journal, slot_end = int(layout["journal"], 16), int(layout["slot_end"], 16)
    top = payload + pmax
    (ok if top <= journal else fail)(
        "1 MiB read window stops below the journal",
        "0x%08X+0x%X = 0x%08X <= 0x%08X" % (payload, pmax, top, journal))
    (ok if top <= slot_end else fail)(
        "1 MiB read window stays inside the memplan slot", "0x%08X <= 0x%08X" % (top, slot_end))
    (ok if payload % 0x1000 == 0 else fail)("payload base is 4 KiB aligned")
    md = HOOKMD.read_text(encoding="utf-8")
    for label, const in (("hook site 0x0407D030", "0x0407D030"),
                         ("original callee 0x0407C8EE", "0x0407C8EE"),
                         ("stub slot 0x3E9F000", "0x3E9F000")):
        (ok if const in md else fail)("reports/loader-hook.md still states %s" % label)
    if HOOKENC.is_file():
        want = bytes.fromhex(json.loads(HOOKENC.read_text(encoding="utf-8"))["bytes"])
        got = bl_thumb(HOOK_SITE, SLOT_BASE)
        (ok if got == want else fail)(
            "bl 0x0407D030 -> slot re-encodes to the recorded hook bytes",
            "%s vs %s" % (got.hex() if got else "out of range", want.hex()))

    # ---- 4. per-instruction audit ---------------------------------------
    print("\n[4] disassembly at the runtime address 0x%08X  (auditing %s)"
          % (SLOT_BASE, audit_src))
    text_end = (syms.get("ldr_name") or (SLOT_BASE + code_end)) - SLOT_BASE
    md_cs = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    md_cs.detail = True
    insns = list(md_cs.disasm(img[:text_end], SLOT_BASE))
    (ok if sum(i.size for i in insns) == text_end else fail)(
        "instruction region decodes exactly once (0x%X..0x%X is code)" % (0, text_end),
        "%d of %d B" % (sum(i.size for i in insns), text_end))
    (ok if text_end < code_end else fail)(
        "a data region follows the code (path string + literal pool)",
        "0x%02X..0x%02X" % (text_end, code_end))

    pool_lo = syms.get("loader_gx9_pool", SLOT_BASE)
    pool_hi = syms.get("loader_gx9_pool_end", SLOT_BASE)
    expect_pool = [
        ("loader_gx9_pool_fs_open",  defines.get("FS_OPEN", 0) | 1,     "thumb"),
        ("loader_gx9_pool_fs_read",  defines.get("FS_READ", 0) | 1,     "thumb"),
        ("loader_gx9_pool_fs_close", defines.get("FS_CLOSE", 0) | 1,    "thumb"),
        ("loader_gx9_pool_dcache",   defines.get("DCACHE_CLEAN", 0),    "arm"),
        ("loader_gx9_pool_icache",   defines.get("ICACHE_INV_ALL", 0),  "arm"),
        ("loader_gx9_pool_tail",     defines.get("ORIG_CALLEE", 0) | 1, "thumb"),
        ("loader_gx9_pool_status",   SLOT_BASE + CODE_LIMIT,            "data"),
        ("loader_gx9_pool_payload",  defines.get("PAYLOAD_BASE", 0),    "data"),
        ("loader_gx9_pool_magic",    magic,                             "data"),
    ]
    print("\n  literal pool 0x%08X..0x%08X  (all absolute GX9 values live here)"
          % (pool_lo, pool_hi))
    print("  %-28s %-10s %-10s %-6s %s" % ("symbol", "expected", "in image", "state", "result"))
    for nm, want, kind in expect_pool:
        if nm not in syms:
            fail("pool symbol %s present" % nm)
            continue
        off = syms[nm] - SLOT_BASE
        got = struct.unpack("<I", img[off:off + 4])[0]
        state = {(1): "Thumb", (0): "ARM"}.get(want & 1, "?") if kind in ("thumb", "arm") else "-"
        good = got == want
        if kind == "thumb" and not want & 1:
            good = False
        if kind == "arm" and want & 1:
            good = False
        (ok if good else fail)("pool word %s" % nm,
                               "want 0x%08X got 0x%08X" % (want, got))
        print("  %-28s 0x%08X 0x%08X %-6s %s"
              % (nm, want, got, state, "ok" if good else "MISMATCH"))

    print("\n  %-9s %-12s %-24s %s"
          % ("addr", "bytes", "instruction", "resolved meaning"))
    print("  " + "-" * 74)

    loads = {}            # insn address -> (reg, word, symbol)
    calls = []            # (insn index, reg, target word)
    payload_calls = []    # blx through a register computed from the payload base
    tails = []            # (addr, word)
    state_offsets = set()
    imm_hits = []
    bad_pc_rel = []
    for idx, i in enumerate(insns):
        note = ""
        la = literal_addr(i)
        atgt = adr_target(i)
        if la is not None:
            if pool_lo <= la < pool_hi:
                word = struct.unpack("<I", img[la - SLOT_BASE:la - SLOT_BASE + 4])[0]
                owner = [n for n, a in syms.items()
                         if a == la and n.startswith("loader_gx9_pool_")]
                note = "-> %s = 0x%08X" % (owner[0] if owner else "pool", word)
                if dest_is_pc(i):
                    tails.append((i.address, word))
                else:
                    loads[i.address] = (dest_reg(i), word, owner[0] if owner else "?")
            else:
                bad_pc_rel.append((i.address, la))
                note = "-> 0x%08X  OUT OF IMAGE" % la
        elif atgt is not None:
            lbl = [n for n, a in syms.items() if a == atgt and n == "ldr_name"]
            note = "-> 0x%08X (%s)" % (atgt, lbl[0] if lbl else "not ldr_name")
            if not lbl:
                bad_pc_rel.append((i.address, atgt))
            if not (SLOT_BASE <= atgt < SLOT_BASE + code_end):
                bad_pc_rel.append((i.address, atgt))
        elif i.mnemonic in ("bl", "blx", "b", "bx", "b.w") and i.operands:
            op = i.operands[-1]
            if op.type == cs_arm.ARM_OP_IMM:
                note = "-> 0x%08X" % op.imm
                if not (SLOT_BASE <= op.imm < SLOT_BASE + code_end):
                    fail("branch leaves the stub", "0x%08X at 0x%08X" % (op.imm, i.address))
            elif op.type == cs_arm.ARM_OP_REG:
                reg = i.reg_name(op.reg)
                prev = loads.get(insns[idx - 1].address) if idx else None
                if prev and prev[0] == reg:
                    note = "-> %s <- %s" % (reg, prev[2])
                    calls.append((idx, reg, prev[1]))
                else:
                    _, d = find_def(insns, idx, reg) if idx else (None, None)
                    if d is not None and d.mnemonic.split(".")[0] == "add" \
                            and "r6" in d.op_str and "#9" in d.op_str:
                        note = "-> %s <- payload base + 9 (Thumb bit set)" % reg
                        payload_calls.append(i.address)
                    else:
                        note = "-> %s (register, not from the pool or base+9!)" % reg
                        if i.mnemonic == "blx":
                            fail("indirect call through an unexplained register",
                                 "0x%08X blx %s" % (i.address, reg))
        if i.mnemonic in ("ldr", "str") and len(i.operands) >= 2 and \
                i.operands[1].type == cs_arm.ARM_OP_MEM and \
                i.operands[1].mem.base == cs_arm.ARM_REG_R4:
            state_offsets.add(i.operands[1].mem.disp)
        for op in i.operands:
            if op.type == cs_arm.ARM_OP_IMM:
                for label, bad in GX80_ADDRS.items():
                    if op.imm in (bad, bad | 1):
                        imm_hits.append((i.address, i.mnemonic, op.imm, label))
        print("  %08X  %-12s %-24s %s" % (i.address, i.bytes.hex(), i.mnemonic + " " + i.op_str, note))

    # register discipline (someone editing the stub must not silently break it)
    first = insns[0] if insns else None
    (ok if first and first.mnemonic.split(".")[0] == "push" and
     set(re.findall(r"r\d+|lr", first.op_str)) ==
     {"r0", "r1", "r2", "r3", "r4", "r5", "r6", "lr"} else fail)(
        "prologue saves exactly r0-r6,lr", first.op_str if first else "empty")
    pops = [i for i in insns if i.mnemonic.split(".")[0] == "pop"]
    (ok if len(pops) == 1 and set(re.findall(r"r\d+|lr", pops[0].op_str)) ==
     {"r0", "r1", "r2", "r3", "r4", "r5", "r6", "lr"} else fail)(
        "epilogue restores exactly r0-r6,lr", pops[0].op_str if pops else "missing")
    frame = [i.mnemonic.split(".")[0] for i in insns
             if i.mnemonic.split(".")[0] in ("add", "sub") and "sp" in i.op_str]
    (ok if frame.count("sub") == 1 and frame.count("add") == 1 else fail)(
        "stack frame opened and closed exactly once (sub/add sp,#0x20)",
        "%d sub / %d add" % (frame.count("sub"), frame.count("add")))

    want_calls = [("r5", defines.get("FS_OPEN", 0) | 1, "fs_open"),
                  ("r3", defines.get("FS_READ", 0) | 1, "fs_read"),
                  ("r3", defines.get("FS_CLOSE", 0) | 1, "fs_close"),
                  ("r3", defines.get("DCACHE_CLEAN", 0), "dcache_clean"),
                  ("r3", defines.get("ICACHE_INV_ALL", 0), "icache_invalidate_all")]
    print("\n  call order (every target comes from the pool):")
    got_calls = [(r, w) for _, r, w in calls]
    for n, (reg, want, label) in enumerate(want_calls):
        got = got_calls[n] if n < len(got_calls) else ("-", 0)
        (ok if got == (reg, want) else fail)(
            "call %d: %s -> %s" % (n + 1, reg, label),
            "got %s -> 0x%08X, want %s -> 0x%08X" % (got[0], got[1], reg, want))
    (ok if len(got_calls) == len(want_calls) else fail)(
        "exactly %d pool-indirect call sites" % len(want_calls), "found %d" % len(got_calls))

    (ok if len(payload_calls) == 1 else fail)(
        "payload entered via blx through payload_base+9", "%d site(s)" % len(payload_calls))
    addw = [i for i in insns if i.mnemonic.startswith("add") and "r1" in i.op_str
            and "r6" in i.op_str and "#9" in i.op_str]
    (ok if addw else fail)("payload entry computed as base+9 (Thumb bit set)")

    print("\n  tail branch:")
    (ok if len(tails) == 1 else fail)("exactly one ldr.w pc (tail branch)", "%d" % len(tails))
    if tails:
        a, w = tails[0]
        (ok if w == (defines.get("ORIG_CALLEE", 0) | 1) else fail)(
            "tail target == ORIG_CALLEE with the Thumb bit",
            "0x%08X -> Thumb at 0x%08X" % (w, w & ~1))
        after = [i for i in insns if i.address > a]
        (ok if all(i.mnemonic.split(".")[0] == "nop" for i in after) else fail)(
            "nothing follows the tail branch except alignment padding",
            "%d instruction(s) after 0x%08X" % (len(after), a))

    print("\n  loader_status field discipline:")
    (ok if state_offsets == {0x0, 0x4, 0x8, 0xC} else fail)(
        "accesses are exactly {+0,+4,+8,+C} (open_rc/bytes_read/ret/tries)",
        " ".join(sorted("+0x%X" % o for o in state_offsets)))

    (ok if not bad_pc_rel else fail)("every PC-relative literal lands inside the image",
                                     str(bad_pc_rel))
    (ok if not imm_hits else fail)("no instruction immediate equals a GX80 address",
                                   "; ".join("0x%08X %s 0x%08X %s" % h for h in imm_hits))

    print("\n[5] GX80 residue sweep over the whole image")
    leaks = []
    for label, addr in GX80_ADDRS.items():
        for pat in (struct.pack("<I", addr), struct.pack(">I", addr)):
            if pat in img:
                leaks.append("%s [%s]" % (label, pat.hex()))
    for text in (b"GX80", b"GX80LDR", b"a:\\GX80"):
        if text in img:
            leaks.append("string %r" % text)
    (ok if not leaks else fail)("no GX80 address or file-name residue",
                                "; ".join(leaks) if leaks else "clean")

    print("\n[6] layout arithmetic asserted by the memplan")
    for label, val in (("payload base", payload),
                       ("payload base + 1 MiB", payload + pmax),
                       ("journal", journal), ("NOVA stub", int(layout["stub"], 16)),
                       ("slot end", slot_end)):
        print("  %-22s 0x%08X" % (label, val))
    (ok if payload < int(layout["nova_base"], 16) else fail)(
        "payload base precedes NOVA.BIN inside the payload image")

    print("\n" + "=" * 78)
    return report()


def report():
    n_pass = sum(1 for r in RESULTS if r[0] == "PASS")
    n_fail = sum(1 for r in RESULTS if r[0] == "FAIL")
    n_info = sum(1 for r in RESULTS if r[0] == "INFO")
    print("SUMMARY: %d passed, %d failed, %d info" % (n_pass, n_fail, n_info))
    for level, name, detail in RESULTS:
        if level in ("FAIL", "INFO") or (VERBOSE and level == "PASS"):
            print("  %-4s %s%s" % (level, name, ("  [" + detail + "]") if detail else ""))
    if n_fail:
        print("RESULT: FAIL")
        return 1
    print("RESULT: PASS (%d checks)" % n_pass)
    return 0


if __name__ == "__main__":
    sys.exit(main())
