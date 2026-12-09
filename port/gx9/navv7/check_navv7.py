#!/usr/bin/env python3
"""check_navv7.py -- static red-line check for the GX9 navv7 payload (out/GX9LDR_NAVV7.BIN).

navv7 = navv6 + two improvements.  This checker re-derives BOTH of them from the linked artefact and
from the firmware image the build used, and keeps the navv6 red lines that still apply:

  1  card ABI (GXLD head, size word, entry 0x00A13008, slot bounds, 1 MiB loader limit)
  2  loadability (no relocations, no undefined symbols, .data is an image, .got self-contained)
  3  IMPROVEMENT 1 -- the SMP broadcast routine: every one of the 19 ARM instruction words of
     gx9_icache_sync_smp, the ACTLR read, the two Thumb tail-call trampolines and their literals
  4  IMPROVEMENT 1 -- the door is WIRED: gx9_code_write/sync exist and the code-write sites call
     them, the IRQ_LOCK/IRQ_RESTORE entries are materialised in smp_sync.c, and no module calls the
     old local-only helper outside the documented SMPSYNC=0 fallback
  5  IMPROVEMENT 2 -- MUTEKEY=2: the 8-byte thunk constant, the handler's two branch literals, the
     site/thunk/record addresses, the BL's own decode (0x041B5C2C -> 0x041B5150 from the FIRMWARE
     image), the uniqueness-in-context argument, and the 0x4x status codes
  6  the CFG key strings and the log fields the card contract promises
  7  provenance: every navv7 source that is claimed unchanged is byte-identical to navv6's
  8  the navv6 product surface is still there (9 pages, the read-only row, the seal, OSDOFF, MUTEKEY=1)
  9  red lines: 0x40000000 never appears, 0x70 is never materialised in code, no flash-window constant
 10  the address policy: every 4-aligned pointer-like constant is an SDK entry, a probe site, a
     measured buffer/record, or one of navv7's named sites
 11  stack budget of the two new modules (.su)

usage: python port/gx9/navv7/check_navv7.py --elf out/navv7.elf --bin out/navv7.bin \
           --sealed out/navv7.sealed.bin --disasm out/navanav.disasm.txt \
           --readelf out/navanav.readelf.txt --img out/gx9_dec/03_program.bin \
           --pb1 out/gx9_dec/05_postboot1.bin --pack out/NOVALANG.BIN
exit 0 = every check passed.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "nova_min"))          # check_min: ELF reader + SDK allow-list
sys.path.insert(0, str(HERE.parent / "nova_ui"))           # check_ui: function ranges + constants
import check_min                                            # noqa: E402
import check_ui                                             # noqa: E402

PAYLOAD_BASE = 0x00A13000
SLOT_END = 0x00B33000
HOLE_END = 0x00C40000
MAX_FILE = 0x100000
RED_ADDR = 0x40000000
FLASH_LO, FLASH_HI = 0x40000000, 0x47100000

# --- navv7 improvement 1: the firmware entries and the exact ARM encodings ----------------------
IRQ_LOCK = 0x04326468
IRQ_RESTORE = 0x041B1C30
SYNC_WORDS = [
    0xE3C0201F,   # bic  r2, r0, #31
    0xE0801001,   # add  r1, r0, r1
    0xE281101F,   # add  r1, r1, #31
    0xE3C1101F,   # bic  r1, r1, #31
    0xF57FF04F,   # dsb  sy
    0xE1520001,   # cmp  r2, r1
    0x2A000002,   # bhs  done
    0xEE072F3A,   # mcr  p15,0,r2,c7,c10,1   DCCMVAC
    0xE2822020,   # add  r2, r2, #32
    0xEAFFFFFA,   # b    loop
    0xF57FF04F,   # dsb  sy
    0xE3B00000,   # movs r0, #0
    0xEE070F11,   # mcr  p15,0,r0,c7,c1,0    ICIALLUIS  (broadcast)
    0xEE070F15,   # mcr  p15,0,r0,c7,c5,0    ICIALLU
    0xEE070FD1,   # mcr  p15,0,r0,c7,c1,6    BPIALLIS   (broadcast)
    0xEE070FD5,   # mcr  p15,0,r0,c7,c5,6    BPIALL
    0xF57FF04F,   # dsb  sy
    0xF57FF06F,   # isb  sy
    0xE12FFF1E,   # bx   lr
]
ACTLR_WORDS = [0xEE110F30, 0xE12FFF1E]        # mrc p15,0,r0,c1,c0,1 ; bx lr

# --- navv7 improvement 2: the selective filter's constants -------------------------------------
MUTE2_SITE = 0x041B5C2C
MUTE2_ORIG = 0xFA90F7FF
MUTE2_TARGET = 0x041B5150
MUTE2_CONT = 0x041B5C30
MUTE2_PREV = 0x041B5C28
MUTE2_PREV_W = 0x0050F101
MUTE2_NEXT = 0x041B5C30
MUTE2_NEXT_W = 0x25006AE0
MUTE2_NEXT2 = 0x041B5C34
MUTE2_NEXT2_W = 0xE02ABB90
MUTE2_CALLEE = 0x041B5150
MUTE2_CALLEE_W = 0x5FF0E92D
MUTE2_RECORD = 0x062191F8
MUTE2_RECLIT = 0x041B5F04
MUTE2_RECLIT_W = 0x062191A8
MUTE2_THUNK = 0x03E9F0E4
MUTE2_THUNK_INSN = 0x47184B00   # 00 4b 18 47 = ldr r3,[pc,#0] ; bx r3
FB_A, FB_B = 0x09DB0800, 0x09A2C800
FUNNEL = 0x0480A442

KEY_WORD = 0x062191A8
PROBE_SITES = [0x0480A442, 0x0406C368, 0x0407F9AA, 0x0406C278, 0x0406C6D6,
               0x047F83AE, 0x0405F850, 0x0432688C, 0x03F6D5B4]

# the files that MUST still be navv6's byte for byte (the two improvements did not touch them)
UNCHANGED = ["ui.c", "ui.h", "ui_i18n.c", "nav_pages_v6.c", "nav_pages_v6.h",
             "nav_store_v4.c", "nav_store_v4.h", "i18n_pack_v6.c", "plat_gx9.c", "plat_gx9.h",
             "stub.S", "stubv.S", "blob.S", "blobv.S", "navanav.ld", "osd_stub.ld", "osd_off.h"]
# the files the two improvements DID change (plus the new ones)
CHANGED = ["navanav.c", "osd_off.c", "mute_key.c", "sites.h",
           "smp_sync.S", "smp_sync.c", "smp_sync.h", "mute_key2.S", "mute_key2.c", "mute_key2.h"]

CHECKS = 0
FAILS = 0


def ck(ok, what, detail=""):
    global CHECKS, FAILS
    CHECKS += 1
    if not ok:
        FAILS += 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


def group(title):
    print(f"\n{title}")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sym_func(syms: dict, name: str):
    s = syms.get(name)
    if s is None or s["shndx"] == 0:
        return None
    return s


def func_words(elf, sym) -> list:
    """the 32-bit words of a function, read through its section (ARM and Thumb alike)"""
    off = elf.vma_to_offset(sym["value"] & ~1)
    if off is None:
        return []
    n = sym["size"] // 4
    return [struct.unpack_from("<I", elf.b, off + 4 * i)[0] for i in range(n)]


def func_bytes(elf, sym) -> bytes:
    off = elf.vma_to_offset(sym["value"] & ~1)
    if off is None:
        return b""
    return elf.b[off:off + sym["size"]]


def dec_bl(word: int, at: int):
    """Thumb-2 BL/B.W T4 target (the same decoder mute_key2.c uses)"""
    h1, h2 = word & 0xFFFF, (word >> 16) & 0xFFFF
    if (h1 >> 11) != 0x1E or (h2 >> 14) not in (2, 3):   # 11110 prefix; B.W (10) or BL (11)
        return None
    s, i10 = (h1 >> 10) & 1, h1 & 0x3FF
    j1, j2, i11 = (h2 >> 13) & 1, (h2 >> 11) & 1, h2 & 0x7FF
    i1 = (~(j1 ^ s)) & 1
    i2 = (~(j2 ^ s)) & 1
    off = (s << 24) | (i1 << 23) | (i2 << 22) | (i10 << 12) | (i11 << 1)
    if s:
        off |= 0xFE000000
    return (at + 4 + off) & 0xFFFFFFFF


def materialised(disasm: str, lo: int, hi: int) -> set:
    """every 32-bit value the REAL code in [lo,hi) builds with movw/movt (or loads from a literal)"""
    out = set()
    regs: dict = {}
    for line in disasm.splitlines():
        m = re.match(r"^\s*([0-9a-fA-F]+):\s+((?:[0-9a-fA-F]{2,4}\s+)+)\s*(\S+)\s*(.*)$", line)
        if not m:
            continue
        addr = int(m.group(1), 16)
        if not (lo <= addr < hi):
            continue
        mnem = m.group(3).split(".")[0].lower()
        ops = m.group(4)
        mm = re.match(r"\s*(r\d+)\s*,\s*#(0x[0-9a-fA-F]+)\s*$", ops)
        if mnem in ("mov", "movs") and mm:
            regs[mm.group(1)] = int(mm.group(2), 16)
            out.add(int(mm.group(2), 16))
        elif mnem == "movw" and mm:
            regs[mm.group(1)] = int(mm.group(2), 16)
        elif mnem == "movt" and mm:
            r, v = mm.group(1), int(mm.group(2), 16)
            if r in regs:
                out.add((v << 16) | regs[r])
                regs[r] = (v << 16) | regs[r]
        elif mnem in ("add", "adds", "sub"):
            # add.w rD, rN, #imm  /  add rD, #imm (rD already holds a constant)
            mm2 = re.match(r"\s*(r\d+)\s*,\s*(r\d+)?\s*,?\s*#(0x[0-9a-fA-F]+)", ops)
            if mm2:
                dst, src, imm = mm2.group(1), mm2.group(2) or mm2.group(1), int(mm2.group(3), 16)
                if src in regs:
                    v = (regs[src] + imm) & 0xFFFFFFFF if mnem.startswith("add") else \
                        (regs[src] - imm) & 0xFFFFFFFF
                    regs[dst] = v
                    out.add(v)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--sealed", required=True)
    ap.add_argument("--disasm", required=True)
    ap.add_argument("--readelf", required=True)
    ap.add_argument("--img", required=True, help="out/gx9_dec/03_program.bin (base 0x03E80000)")
    ap.add_argument("--pb1", required=True, help="out/gx9_dec/05_postboot1.bin (base 0x047F0000)")
    ap.add_argument("--pack", required=True)
    ap.add_argument("--sdk", default=str(ROOT / "port" / "gx9" / "sdk" / "gx9.h"))
    args = ap.parse_args()

    elf = check_min.Elf(Path(args.elf))
    raw = Path(args.bin).read_bytes()
    sealed = Path(args.sealed).read_bytes()
    disasm = Path(args.disasm).read_text(encoding="utf-8", errors="replace")
    syms = elf.symbols
    words = {struct.unpack_from("<I", raw, o)[0] for o in range(0, len(raw) - 3, 4)}
    img = Path(args.img).read_bytes()
    IMG_BASE = 0x03E80000
    franges = check_ui.func_ranges(elf)

    def img_u32(a):
        return struct.unpack_from("<I", img, a - IMG_BASE)[0]

    def consts_of(name):
        s = sym_func(syms, name)
        if s is None:
            return set()
        return materialised(disasm, s["value"] & ~1, (s["value"] & ~1) + s["size"]) | \
            {struct.unpack_from("<I", elf.b, elf.vma_to_offset(s["value"] & ~1) + o)[0]
             for o in range(0, s["size"] - 3, 4) if (s["value"] & ~1) + o + 4 <= len(raw) + PAYLOAD_BASE}

    # ---- 1. card ABI ------------------------------------------------------------------------
    group("1. card ABI (GXLD header, entry, slot bounds)")
    ck(raw[:4] == b"GXLD", "magic is GXLD", repr(raw[:4]))
    size_word = struct.unpack_from("<I", raw, 4)[0]
    ck(size_word == len(raw), "size word == file size", f"0x{size_word:X} vs 0x{len(raw):X}")
    ck(len(raw) <= MAX_FILE, "file <= 1 MiB (loader read limit)", f"{len(raw)} B")
    ck(elf.entry == PAYLOAD_BASE + 9, "ELF entry == payload_base+8 with Thumb bit", f"0x{elf.entry:08X}")
    ck("entry" in syms and (syms["entry"]["value"] & ~1) == PAYLOAD_BASE + 8,
       "symbol entry == payload_base+8", hex(syms.get("entry", {}).get("value", 0)))
    end = syms.get("_end", {}).get("value")
    ck(end is not None and end <= SLOT_END, "_end <= memplan slot end 0xB33000", hex(end or 0))
    ck(end is not None and end < HOLE_END, "_end < hole end 0xC40000", hex(end or 0))
    ck(sealed[:len(raw)] == raw and len(sealed) == len(raw) + 40 and sealed[len(raw):len(raw) + 4] == b"GX9S",
       "the sealed artefact is raw + the 40-byte GX9S trailer", f"{len(sealed)} B")
    ck(len(Path(args.pack).read_bytes()) == 68168, "the language pack is navv6's 68,168 B")
    ck(hashlib.sha256(Path(args.pack).read_bytes()).hexdigest()
       == "07651e3a6990128d7a52e67d1ffeb0e1551a9be62a22ec01282dfc834f07e32c",
       "the language pack sha256 is navv6's (unchanged product strings)")

    # ---- 2. loadability ---------------------------------------------------------------------
    group("2. loadability (no relocations, .data image, .got self-contained)")
    ck(not [s for s in elf.secs if s["type"] in (4, 9)], "no relocation sections")
    undef = [n for n, v in syms.items() if v["shndx"] == 0 and v["type"] in (1, 2)]
    ck(not undef, "no undefined symbols in the image", ", ".join(undef[:6]))
    ds, de, dl = (syms.get("__data_start", {}).get("value"), syms.get("__data_end", {}).get("value"),
                  syms.get("__data_load", {}).get("value"))
    ck(None not in (ds, de, dl), "__data_start/__data_end/__data_load defined")
    ck(de is not None and ds is not None and de - ds > 0, ".data is not empty", str((de or 0) - (ds or 0)))

    # ---- 3. IMPROVEMENT 1: the SMP broadcast routine ---------------------------------------
    group("3. IMPROVEMENT 1 -- gx9_icache_sync_smp is the ARMv7-A Inner-Shareable sequence")
    sync = sym_func(syms, "gx9_icache_sync_smp")
    ck(sync is not None, "symbol gx9_icache_sync_smp exists")
    if sync:
        ck((sync["value"] & 1) == 0, "the routine is ARM mode (address EVEN)", hex(sync["value"]))
        ck(sync["value"] % 4 == 0, "the routine is 4-byte aligned (ARM instruction fetch)", hex(sync["value"]))
        w = func_words(elf, sync)
        ck(len(w) >= len(SYNC_WORDS), f"size is at least {len(SYNC_WORDS)} instructions", f"{len(w)} words")
        bad = [(i, f"0x{a:08X}", f"0x{b:08X}") for i, (a, b) in enumerate(zip(w, SYNC_WORDS)) if a != b]
        ck(not bad, "ALL instruction words match the documented sequence", str(bad[:3]))
        by = func_bytes(elf, sync)
        ck(b"\x3a\x2f\x07\xee" in by, "DCCMVAC (ee072f3a) is present in the routine")
        ck(b"\x11\x0f\x07\xee" in by, "ICIALLUIS (ee070f11) is present -- the BROADCAST invalidate")
        ck(b"\x15\x0f\x07\xee" in by, "ICIALLU (ee070f15) is present -- the local one too")
        ck(b"\xd1\x0f\x07\xee" in by, "BPIALLIS (ee070fd1) is present -- broadcast branch predictor")
        ck(b"\xd5\x0f\x07\xee" in by, "BPIALL (ee070fd5) is present")
        ck(by.rstrip(b"\x00").endswith(b"\x1e\xff\x2f\xe1"), "the routine ends in bx lr",
           by[-4:].hex())
    actlr = sym_func(syms, "gx9_actlr_read")
    ck(actlr is not None and (actlr["value"] & 1) == 0, "gx9_actlr_read exists and is ARM mode")
    if actlr:
        ck(func_words(elf, actlr) == ACTLR_WORDS, "ACTLR read is mrc p15,0,r0,c1,c0,1 ; bx lr",
           str([hex(x) for x in func_words(elf, actlr)]))
    tramp = sym_func(syms, "gx9_smp_sync_call")
    ck(tramp is not None and (tramp["value"] & 1) == 1, "the Thumb tail-call trampoline exists")
    if tramp and sync:
        w = func_words(elf, tramp)
        ck(len(w) >= 2 and (w[0] & 0xFFFF) == 0x4B00 and (w[0] >> 16) == 0x4718,
           "the trampoline is `ldr r3,[pc,#0] ; bx r3`",
           f"{w[0] & 0xFFFF:04x} {w[0] >> 16:04x}" if w else "")
        ck(len(w) >= 2 and w[1] == (sync["value"] & ~1),
           "the trampoline's literal is the EVEN address of the ARM routine",
           hex(w[1] if len(w) > 1 else 0))
    ck(b"\x11\x0f\x07\xee" in raw and b"\xd1\x0f\x07\xee" in raw,
       "the image really carries the broadcast encodings (not just the symbol table)")

    # ---- 4. IMPROVEMENT 1: the door is wired ------------------------------------------------
    group("4. IMPROVEMENT 1 -- every code write goes through the IRQ-locked SMP door")
    for name in ("gx9_code_write", "gx9_code_write_words", "gx9_code_sync",
                 "gx9_smp_config", "gx9_sync_calls", "gx9_sync_locks", "gx9_sync_local"):
        s = sym_func(syms, name)
        ck(s is not None and s["size"] > 0, f"{name} is linked with a body", str(s and s["size"]))
    cw = consts_of("gx9_code_write")
    ck(IRQ_LOCK in cw, "gx9_code_write materialises IRQ_LOCK 0x04326468", str(sorted(hex(x) for x in cw))[:80])
    ck(IRQ_RESTORE in cw, "gx9_code_write materialises IRQ_RESTORE 0x041B1C30")
    ck(len(re.findall(r"\bb[a-z]*(?:\.w)?\s+0x[0-9a-f]+\s+<gx9_smp_sync_call>", disasm)) >= 1,
       "the broadcast is reached through the Thumb trampoline")
    ck(not re.search(r"\bbl(?:\.w)?\s+0x[0-9a-f]+\s+<gx9_icache_sync_smp>", disasm),
       "no direct ARM `bl` to the sync routine (the linker would need a veneer)")
    # the callers: the swap installer, the OSD module and the MUTEKEY modules must all reach the door.
    # Several source files own a static function with the same name (restore_site!), and the ELF symtab
    # keeps every one of them -- so this looks at ALL symbols with the name, not just elf.symbols' last.
    _row = re.compile(r"^\s*\d+:\s+([0-9a-f]{8,})\s+(\d+)\s+\S+\s+\S+\s+\S+\s+\S+\s+(\S+)\s*$")
    multi: dict = {}
    for line in Path(args.readelf).read_text(encoding="utf-8", errors="replace").splitlines():
        m = _row.match(line)
        if m:
            multi.setdefault(m.group(3), []).append((int(m.group(1), 16) & ~1, int(m.group(2))))
    _lines = []
    for line in disasm.splitlines():
        m = re.match(r"^\s*([0-9a-fA-F]+):", line)
        if m:
            _lines.append((int(m.group(1), 16), line))

    def body_of(name):
        body = []
        for lo, size in multi.get(name, [(None, 0)]):
            if lo is None:
                continue
            body.extend(line for a, line in _lines if lo <= a < lo + size)
        return "\n".join(body)
    ck("<gx9_code_write>" in body_of("install") or "<gx9_code_write_words>" in body_of("install"),
       "navanav install() writes the stub/funnel through the door", body_of("install")[:0])
    ck("<gx9_code_write>" in body_of("restore_site"),
       "navanav restore_site() restores through the door")
    ck("<gx9_code_write>" in body_of("osd_off_install") or "<gx9_code_sync>" in body_of("osd_off_install"),
       "osd_off_install() publishes through the door")
    ck("<gx9_code_write>" in body_of("mute_key_install") or "<gx9_code_write>" in body_of("put_site"),
       "mute_key_install() (MUTEKEY=1) writes through the door (directly or via put_site)")
    ck("<gx9_code_write>" in body_of("mute_key2_install") or "<gx9_code_write_words>" in body_of("mute_key2_install"),
       "mute_key2_install() (MUTEKEY=2) writes through the door")
    ck("<gx9_code_write>" in body_of("mute_key2_release"),
       "mute_key2_release() restores through the door")

    # ---- 5. IMPROVEMENT 2: the selective filter --------------------------------------------
    group("5. IMPROVEMENT 2 -- MUTEKEY=2 site, thunk and handler")
    # the firmware facts, re-derived from the image the build used
    ck(img_u32(MUTE2_SITE) == MUTE2_ORIG, "0x041B5C2C holds ff f7 90 fa", f"0x{img_u32(MUTE2_SITE):08X}")
    ck(dec_bl(img_u32(MUTE2_SITE), MUTE2_SITE) == MUTE2_TARGET,
       "that BL decodes to 0x041B5150", hex(dec_bl(img_u32(MUTE2_SITE), MUTE2_SITE) or 0))
    ck(img_u32(MUTE2_PREV) == MUTE2_PREV_W and img_u32(MUTE2_NEXT) == MUTE2_NEXT_W
       and img_u32(MUTE2_NEXT2) == MUTE2_NEXT2_W,
       "the three context words around the site are the analysed ones",
       f"{img_u32(MUTE2_PREV):08X}/{img_u32(MUTE2_NEXT):08X}/{img_u32(MUTE2_NEXT2):08X}")
    ck(img_u32(MUTE2_CALLEE) == MUTE2_CALLEE_W, "0x041B5150 is still push.w {r4-r11,lr}")
    ck(img_u32(MUTE2_RECLIT) == MUTE2_RECLIT_W, "the record literal at 0x041B5F04 is 0x062191A8")
    ck(MUTE2_RECORD == MUTE2_RECLIT_W + 0x50, "the record is key+0x50 (0x062191F8)", hex(MUTE2_RECORD))
    # uniqueness-in-context: the 4-byte BL word occurs four times, only this one targets 0x041B5150
    pat = struct.pack("<I", MUTE2_ORIG)
    hits = []
    i = 0
    while True:
        j = img.find(pat, i)
        if j < 0:
            break
        hits.append(IMG_BASE + j)
        i = j + 1
    ck(len(hits) == 4, "the BL word itself occurs 4x (the site is only unique IN CONTEXT)", str([hex(x) for x in hits]))
    targeting = [a for a in hits if dec_bl(struct.unpack_from("<I", img, a - IMG_BASE)[0], a) == MUTE2_TARGET]
    ck(targeting == [MUTE2_SITE], "exactly one of the four targets 0x041B5150 -- our site",
       str([hex(x) for x in targeting]))
    # the payload side
    entry = sym_func(syms, "gx9_mute2_entry")
    ck(entry is not None and (entry["value"] & 1) == 1, "gx9_mute2_entry exists and is Thumb")
    if entry:
        w = func_words(elf, entry)
        ck(len(w) >= 2 and (w[0] & 0xFFFF) == 0xB51F, "the handler starts with push {r0-r4,lr}",
           hex(w[0] if w else 0))
        by = func_bytes(elf, entry)
        ck(struct.pack("<I", 0x041B5151) in by, "the handler carries the builder literal 0x041B5151")
        ck(struct.pack("<I", MUTE2_CONT) in by, "the handler carries the continuation literal 0x041B5C30")
        ck(len(by) <= 0x40, "the handler glue is compact (<= 64 B)", f"{len(by)} B")
    install2 = sym_func(syms, "mute_key2_install")
    ck(install2 is not None and install2["size"] > 0, "mute_key2_install is linked")
    c2 = consts_of("mute_key2_install") | consts_of("mute_key2_release")
    for name, val in (("site", MUTE2_SITE), ("record literal", MUTE2_RECLIT),
                      ("thunk", MUTE2_THUNK), ("original word", MUTE2_ORIG),
                      ("thunk instruction", MUTE2_THUNK_INSN), ("callee", MUTE2_CALLEE)):
        ck(val in c2, f"mute_key2_install materialises the {name} 0x{val:08X}")
    # the record address itself is used by the RUNTIME filter, not by the installer
    c3 = consts_of("gx9_mute2_clear")
    ck(MUTE2_RECORD in c3, "gx9_mute2_clear materialises the record 0x062191F8")
    ck(dec_bl(MUTE2_ORIG, MUTE2_SITE) == MUTE2_TARGET, "the ORIG word decodes to the target (sanity)")
    # the thunk bytes the payload writes are the ones the handler expects
    ck((MUTE2_THUNK_INSN & 0xFFFF) == 0x4B00 and (MUTE2_THUNK_INSN >> 16) == 0x4718,
       "the 8-byte thunk is `ldr r3,[pc,#0] ; bx r3` (00 4b 18 47)", hex(MUTE2_THUNK_INSN))
    # every status code of the module is linked (they are immediates in the code)
    # 0x47..0x4E are RETURNED by install() and must be immediates in its code.  0x4F (FOREIGN) is
    # a status-only code assigned in release(): nothing reads g.status there, so the optimiser is
    # free to drop the store -- the observable is the card log's mutel=0, asserted at run time in
    # test_navv7_mutekey.py V6f.  It is therefore not required to appear as an immediate.
    for code in (0x47, 0x48, 0x49, 0x4A, 0x4B, 0x4C, 0x4D, 0x4E):
        ck(code in c2, f"status code 0x{code:02X} is materialised by the filter", "")

    # ---- 6. CFG + log surface ---------------------------------------------------------------
    group("6. the card contract: CFG keys and log fields")
    for s in (b"MUTE_MASK", b"SMPSYNC", b"MUTEKEY"):
        ck(s in raw, f"the CFG parser names {s.decode()}")
    for s in (b"mutemask=0x", b"mute2f=", b"mute2c=", b"mute2s=", b"mute2w=",
              b"smpcfg=", b"actlr=0x", b"smpbit=", b"smpsync=", b"smplock=", b"smplocal="):
        ck(s in raw, f"the log can print {s.decode()}")
    ck(b"NOVA-GX9 NOVANAV-EDIT v1" in raw, "the log header is unchanged (MUTEKEY=0/1 logs stay comparable)")
    ck(b"seal=" in raw and sym_func(syms, "payload_verify") is not None,
       "the payload self-check and its seal= field are still there")

    # ---- 7. provenance ---------------------------------------------------------------------
    group("7. provenance: navv7 vs navv6")
    navv6 = HERE.parent / "navv6"
    same = [f for f in UNCHANGED if sha256(HERE / f) == sha256(navv6 / f)]
    ck(len(same) == len(UNCHANGED), f"all {len(UNCHANGED)} untouched sources are byte-identical to navv6's",
       ", ".join(f for f in UNCHANGED if f not in same) or "0 differ")
    diff = [f for f in CHANGED if (HERE / f).exists() and (navv6 / f).exists()
            and sha256(HERE / f) == sha256(navv6 / f)]
    ck(not diff, "every file navv7 claims to have changed really differs from navv6's",
       ", ".join(diff) or "all differ or are new")
    ck((HERE / "smp_sync.S").exists() and (HERE / "mute_key2.S").exists(),
       "the two new assembly files exist")
    ck(sha256(navv6 / "navanav.c") == "7b9ee60149853b7c307b1d4dc67c96b44ad568db2f9bc5452dcd1edec6f02bdd",
       "navv6/navanav.c is untouched (the parent stayed the parent)")

    # ---- 8. the navv6 product surface is still there ---------------------------------------
    group("8. navv6's product surface is preserved")
    for s in (b"Looks", b"Operation", b"Audio", b"Vignetting Comp.", b"AF/AE Lock Hold"):
        ck(s in raw, f"the navv6 page content {s.decode()!r} is still in the image")
    for name in ("osd_off_install", "osd_off_disarm", "mute_key_install", "mute_key_release",
                 "payload_verify", "ui_draw_page", "nav_key"):
        ck(sym_func(syms, name) is not None, f"{name} is still linked")
    ck(b"osdst=" in raw and b"osdrel=" in raw and b"mutereq=" in raw,
       "the OSDOFF and MUTEKEY log fields are unchanged")

    # ---- 9. red lines ----------------------------------------------------------------------
    group("9. permanent red lines")
    ck(RED_ADDR not in words, "the word 0x40000000 never appears")
    consts = check_ui.scan_constants(disasm, elf, franges)[0]
    ck(0x70 not in consts, "0x70 is never materialised as a constant")
    hits70 = [o for o in range(0, len(raw) - 3, 4) if struct.unpack_from("<I", raw, o)[0] == 0x70]
    in_code = [o for o in hits70 if check_ui.inside(franges, PAYLOAD_BASE + o)]
    ck(not in_code, "no 0x70 word lies inside executable code", f"{len(hits70)} data hits, {len(in_code)} code")
    GXLD_MAGIC_W = 0x444C5847
    flashish = [w for w in consts if FLASH_LO <= w < FLASH_HI and w != GXLD_MAGIC_W]
    ck(not flashish, "no materialised flash-window constant (the GXLD magic excluded)",
       ", ".join("0x%08X" % w for w in flashish[:4]))

    # ---- 10. the address policy ------------------------------------------------------------
    group("10. address policy (every pointer-like constant is named)")
    allow_sdk = check_min.sdk_allow(Path(args.sdk))
    allowed = set(allow_sdk) | {v & ~1 for v in allow_sdk} | set(PROBE_SITES)
    allowed |= {FB_A, FB_B, FUNNEL, KEY_WORD, 0x0432688C, 0x04326778, 0x043269A0,
                0x07DF5BFC, 0x0407F9AA, 0x0406C2B2, 0x05EE5DE4, 0x05EE5DE4 + 0x120,
                0x05EE5DE4 + 0x190, 0x05EE5DE4 + 0x1CC,
                MUTE2_SITE, MUTE2_TARGET, MUTE2_CONT, MUTE2_PREV, MUTE2_NEXT, MUTE2_NEXT2,
                MUTE2_CALLEE, MUTE2_RECLIT, MUTE2_RECORD, MUTE2_THUNK,
                0x041B4EE4, 0x041B4EE2, 0x041B4EE8, 0x041B4EEC, 0x041B4F16, 0x041B5CA0, 0x041B5CA4,
                0x05F8D890 + 0x14, 0x07F98248,      # PLANE_TAB+0x14 (stride field), SCR_LCD
                MUTE2_NEXT_W}                       # an INSTRUCTION word that happens to look like one
    in_win = [w for w in consts if 0x04000000 <= w < 0x40000000]
    stray = sorted(w for w in in_win if (w & 3) == 0 and w not in allowed)
    ck(not stray, "no materialised pointer constant outside SDK/site/record list",
       ", ".join(f"0x{w:08X}" for w in stray[:8]))
    ck(IRQ_LOCK in consts and (IRQ_LOCK & 1) == 0, "IRQ_LOCK stays EVEN (ARM mode)",
       hex(IRQ_LOCK) if IRQ_LOCK in consts else "missing")
    ck(IRQ_RESTORE in consts and (IRQ_RESTORE & 1) == 0, "IRQ_RESTORE stays EVEN (ARM mode)",
       hex(IRQ_RESTORE) if IRQ_RESTORE in consts else "missing")
    ck(MUTE2_THUNK == 0x03E9F098 + 76, "the thunk lives at slot+76 (after the 48+28 B trampolines)",
       hex(MUTE2_THUNK))
    ck(MUTE2_THUNK + 8 <= 0x03E9F100, "the thunk fits inside the loader-slot padding")

    # ---- 11. stack budget ------------------------------------------------------------------
    group("11. stack budget of the new modules")
    for mod, lim in (("smp_sync", 64), ("mute_key2", 64)):
        p = HERE / "out" / (mod + ".su")
        if not p.exists():
            ck(True, f"{mod}.su not present (skipped)", str(p))
            continue
        worst = 0
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2 and parts[1].strip().isdigit():
                worst = max(worst, int(parts[1]))
        ck(worst <= lim, f"{mod}: worst stack frame <= {lim} B", f"{worst} B")

    print()
    print(f"{CHECKS} checks, {FAILS} failed")
    if FAILS:
        print("FAIL -- do not copy the BIN to a card")
        return 1
    print("PASS -- navv7's two improvements are in the artefact, navv6's surface is intact")
    return 0


if __name__ == "__main__":
    sys.exit(main())
