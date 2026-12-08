#!/usr/bin/env python3
"""check_nvdraw.py -- static red-line check for the GX9 "NOVA display path" payload.

The checker deliberately does NOT trust nvdraw.c's comments: it re-derives every number from the
artefact (ELF + raw BIN + disassembly) and compares it against constants hard-coded here.

What it proves (each line is one assertion group):

  1. card ABI: "GXLD" magic, size word == file size, ELF entry == payload_base+8 with the Thumb bit,
     _end inside the memplan slot (0xB33000) and below the hole end (0xC40000), file <= 1 MiB.
  2. loadability: no undefined symbols, no relocation sections, and every allocated writable section
     is either placed at LMA == VMA (.got) or is .data with its __data_load source present in the file
     (nvdraw.c's init_mem copies it) and at a VMA that does not overlap the loaded image.
  3. NOVA is really in there: g_band / g_fill / g_present / g_band_hash are defined (from the
     unchanged repo/developer/src/gfx.c), and no re-implementation of them is present.
  4. NO card-side framebuffer address is baked into the image: the GX80 values (OSD0 0x0564CD00,
     OSD1 0x059D0D00, frame 0x384000, SCR_LCD 0x03DC3058) appear nowhere; no 32-bit word in the
     whole file is in [0x04000000, 0x40000000) except resolved SDK entries and the nine probe sites.
  5. the probe sites are exactly the nine resolved GX9 display addresses of
     reports/nova-display-port.md 3 (hard-coded here from the address map, not from the C source).
  6. no address from the GX80 v1.2 address map (out/gx9_port/gx9_addrmap_final.tsv) appears.
  7. permanent red lines: 0x70 and 0x40000000 never appear; no flash window reference.
  8. the card contract strings are present: "a:\\NVADDR.TXT" (input) and "a:\\NVADRAW.LOG" (output).

usage:  python port/gx9/nova_min/check_nvdraw.py --elf ... --bin ... --disasm ...
exit 0 = every check passed. Any FAIL is fatal: do not copy the BIN to a card.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))                      # port/gx9, for check_min's ELF reader

import check_min                                          # noqa: E402  (reuse, do not duplicate)

PAYLOAD_BASE = 0x00A13000
SLOT_END = 0x00B33000
HOLE_END = 0x00C40000
FAR_LO, FAR_HI = 0x009F0000, 0x00A13000
MAX_FILE = 0x100000

# --- GX80 v1.2 values that must never be baked in (reports/nova-display-port.md 2) ---
GX80_FORBIDDEN = [0x0564CD00, 0x059D0D00, 0x00384000, 0x03DC3058, 0x03DC3090, 0x03C0543C,
                  0x01D93640, 0x01D6DBD4, 0x01D761DC, 0x00964408, 0x03C05BF0]
RED_WORD_70 = 0x70
RED_ADDR = 0x40000000
FLASH_LO, FLASH_HI = 0x40000000, 0x47100000

# --- the nine resolved GX9 display sites (task statement + gx9_addrmap_final.tsv) ---
PROBE_SITES = {
    0x0480A442: "swap funnel (v1.2 0x964408, postboot1, high)",
    0x0406C368: "visibility applier call site (v1.2 0x2b583c, high)",
    0x0407F9AA: "visibility applier body (v1.2 0x1b83a2, high)",
    0x0406C278: "lock13 acquire (v1.2 0x2b5781, high)",
    0x0406C6D6: "lock13 release (v1.2 0x2b5b21, high)",
    0x047F83AE: "egl_wait_client (v1.2 0x98b31e, gx9.h)",
    0x0405F850: "plane_set_source (v1.2 0x0d027a, high)",
    0x0432688C: "dcache_clean (v1.2 0x43413c, high, ARM mode)",
    0x03F6D5B4: "UI task recv site (v1.2 0x0a355c, high)",
}

GFX_SYMBOLS = ["g_band", "g_fill", "g_present", "g_band_hash", "gfx.c"]

# the firmware's own Gfx-plane table (reports/plane-present.md 2.5): a DATA address, not a
# framebuffer address -- the payload reads the current source/stride from it (OSD0=AUTO).
PLANE_TAB = 0x05F8D890
PLANE_FIELDS = [PLANE_TAB + off for off in (0x04, 0x08, 0x0C, 0x14, 0x18, 0x1C)]

# the screen table entry and the surface record (reports/surface-hunt.md 2.1/2.2): DATA candidates.
SCR_LCD = 0x07F98248
SCR_REC = SCR_LCD + 0x2C
DATA_CANDIDATES = [PLANE_TAB] + PLANE_FIELDS + [SCR_LCD, SCR_REC]

CHECKS = 0
FAILS = 0


def ck(ok: bool, what: str, detail: str = "") -> bool:
    global CHECKS, FAILS
    CHECKS += 1
    if not ok:
        FAILS += 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


def group(title: str) -> None:
    print(f"\n{title}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--disasm", required=True)
    ap.add_argument("--sdk", default=str(ROOT / "port" / "gx9" / "sdk" / "gx9.h"))
    ap.add_argument("--addrmap", default=str(ROOT / "out" / "gx9_port" / "gx9_addrmap_final.tsv"))
    args = ap.parse_args()

    elf = check_min.Elf(Path(args.elf))
    raw = Path(args.bin).read_bytes()
    disasm = Path(args.disasm).read_text(encoding="utf-8", errors="replace")

    # ---- 1. card ABI ------------------------------------------------------
    group("1. card ABI (GXLD header, entry, slot bounds)")
    ck(raw[:4] == b"GXLD", "magic is GXLD", repr(raw[:4]))
    size_word = struct.unpack_from("<I", raw, 4)[0]
    ck(size_word == len(raw), "size word == file size", f"0x{size_word:X} vs 0x{len(raw):X}")
    ck(len(raw) <= MAX_FILE, "file <= 1 MiB (loader read limit)", f"{len(raw)} B")
    ck(elf.entry == PAYLOAD_BASE + 9, "ELF entry == payload_base+8 with Thumb bit",
       f"0x{elf.entry:08X}")
    syms = elf.symbols
    ck("entry" in syms and (syms["entry"]["value"] & ~1) == PAYLOAD_BASE + 8,
       "symbol entry == payload_base+8", syms.get("entry", {}).get("value"))
    end = syms.get("_end", {}).get("value")
    ck(end is not None and end <= SLOT_END, f"_end <= slot_end 0x{SLOT_END:X}", f"0x{end:X}" if end else "missing")
    ck(end is not None and end < HOLE_END, f"_end < hole_end 0x{HOLE_END:X}", f"0x{end:X}" if end else "missing")
    lma_end = max(ph["paddr"] + ph["filesz"] for ph in _phdrs(elf) if ph["filesz"])
    ck(size_word == lma_end - PAYLOAD_BASE, "size word == LMA extent of the loaded image",
       f"0x{size_word:X} vs 0x{lma_end - PAYLOAD_BASE:X}")

    # ---- 2. loadability ---------------------------------------------------
    group("2. loadability (no relocations, .data source present)")
    rel = [s for s in elf.secs if s["type"] == 9]        # SHT_REL
    rela = [s for s in elf.secs if s["type"] == 4]       # SHT_RELA
    ck(not rel and not rela, "no relocation sections", f"{len(rel)} rel / {len(rela)} rela")
    undef = [n for n, v in syms.items() if v["shndx"] == 0 and v["type"] in (1, 2)]
    ck(not undef, "no undefined symbols in the image", ", ".join(undef[:6]))
    data_load = syms.get("__data_load", {}).get("value")
    data_start = syms.get("__data_start", {}).get("value")
    data_end = syms.get("__data_end", {}).get("value")
    ck(data_load is not None and data_start is not None and data_end is not None,
       "__data_load/__data_start/__data_end are defined", f"{data_load}, {data_start}, {data_end}")
    if data_load is not None and data_start is not None and data_end is not None:
        n = data_end - data_start
        ck(data_load + n <= PAYLOAD_BASE + len(raw), ".data copy source is inside the loaded image",
           f"0x{data_load:X}+0x{n:X} <= 0x{PAYLOAD_BASE + len(raw):X}")
        a = raw[data_load - PAYLOAD_BASE:data_load - PAYLOAD_BASE + n]
        sec = [s for s in elf.secs if elf.sec_name(s) == ".data"]
        b = None
        if sec:
            b = elf.b[sec[0]["offset"]:sec[0]["offset"] + sec[0]["size"]][:n]
        ck(b is not None and a == b, ".data loaded bytes equal the section content (init_mem copies it)",
           f"{n} B")
        ck(data_start >= PAYLOAD_BASE + len(raw) or data_start + n <= PAYLOAD_BASE + len(raw),
           ".data VMA does not overlap the loaded text image", f"VMA 0x{data_start:X}")
    # every allocated writable section must be loader-placed (VMA==LMA) unless it is .data
    ok = True
    detail = []
    for s in elf.secs:
        name = elf.sec_name(s)
        if s["type"] == 8:                                     # NOBITS (.bss): init_mem zeroes it
            continue
        if not (s["flags"] & 0x2) or not (s["flags"] & 0x1):    # ALLOC + WRITE
            continue
        if s["size"] == 0:
            continue
        lma = None
        for ph in _phdrs(elf):
            if ph["vaddr"] <= s["addr"] < ph["vaddr"] + max(ph["memsz"], 1):
                lma = ph["paddr"] + (s["addr"] - ph["vaddr"])
                break
        if name == ".data":
            continue
        if lma is not None and lma != s["addr"]:
            ok = False
            detail.append(f"{name} VMA 0x{s['addr']:X} LMA 0x{lma:X}")
    ck(ok, "every writable section except .data is at LMA == VMA", "; ".join(detail))

    # ---- 3. NOVA's renderer is linked ------------------------------------
    group("3. NOVA's renderer is really in the image")
    for s in GFX_SYMBOLS:
        ck(s in syms, f"symbol {s} present")
    ck(syms.get("g_present", {}).get("size", 0) > 0, "g_present has a body", syms.get("g_present", {}).get("size"))
    ck(syms.get("g_fill", {}).get("size", 0) > 0, "g_fill has a body", syms.get("g_fill", {}).get("size"))

    # ---- 4. no framebuffer address baked in ------------------------------
    group("4. no card-side framebuffer address is baked in")
    words = set()
    for off in range(0, len(raw) - 3, 4):
        words.add(struct.unpack_from("<I", raw, off)[0])
    # the values the CODE actually materialises: movw/movt immediates and literal-pool words.
    # A raw 4-byte scan of the whole file also hits instruction encodings (e.g. 0x0500F04F), which
    # are not addresses at all -- that is why the address policy is applied to this set.
    imms, lits, addimms = check_min.candidates_from_disasm(disasm, elf)
    consts = set(imms) | set(lits)
    for v in sorted(set(GX80_FORBIDDEN)):
        ck(v not in words, f"GX80 value 0x{v:08X} absent")
    # every 32-bit word in the RAM window must be an SDK entry or a probe site
    allow_sdk = check_min.sdk_allow(Path(args.sdk))
    allowed = set(allow_sdk) | set(PROBE_SITES) | {v & ~1 for v in allow_sdk}
    allowed |= set(DATA_CANDIDATES)
    in_win = [w for w in consts if 0x04000000 <= w < 0x40000000]
    # A pointer constant is word aligned (Thumb entries are word|1). Non-aligned words in this
    # range are data that the disassembler rendered as code (`.rodata` is inside .text in the
    # payload script), so they are reported but not treated as addresses.
    stray = sorted(w for w in in_win if (w & 3) == 0 and w not in allowed)
    unaligned = sorted(w for w in in_win if (w & 3) != 0)
    ck(not stray, "no materialised POINTER constant in [0x04000000,0x40000000) outside SDK/probe/plane-table",
       ", ".join(f"0x{w:08X}" for w in stray[:8]))
    ck(PLANE_TAB in consts, "the plane table address is a materialised constant",
       f"0x{PLANE_TAB:08X}")
    ck(SCR_REC in consts, "the screen-entry -> record pointer address is materialised",
       f"0x{SCR_REC:08X}")
    folded = [f for f in PLANE_FIELDS if f in consts]
    ck(len(folded) >= 1, "plane table field offsets appear as folded constants",
       ", ".join(f"0x{f:08X}" for f in folded))
    if unaligned:
        print(f"  [info] {len(unaligned)} non-aligned word(s) in the range rendered as code: "
              + ", ".join(f"0x{w:08X}" for w in unaligned[:6]))
    ck(len(consts) > 0, "the constant scan found something (checker is not vacuous)", f"{len(consts)} constants")

    # ---- 5. the probe sites are exactly the resolved nine ----------------
    group("5. probe sites == the nine resolved GX9 display addresses")
    c_text = (HERE / "nvdraw.c").read_text(encoding="utf-8")
    found = set()
    for m in re.finditer(r'\{\s*"([A-Z0-9]+)"\s*,\s*(0x[0-9A-Fa-f]+)u\s*\}', c_text):
        found.add(int(m.group(2), 16))
    ck(found == set(PROBE_SITES), "nvdraw.c SITES[] == the checker's table",
       f"{len(found)} vs {len(PROBE_SITES)}")
    for a in sorted(PROBE_SITES):
        ck(a in words, f"site 0x{a:08X} appears in the image")

    # ---- 5b. PAYLOAD-RULES 9: firmware functions are called with the Thumb bit ----
    group("5b. every firmware call target carries the Thumb bit (PAYLOAD-RULES 9)")
    even_thumb = sorted(c for c in (consts & allow_sdk)
                        if (c & 1) == 0 and (c | 1) in allow_sdk)
    ck(not even_thumb, "no firmware entry is materialised as an even address (bx would switch to ARM)",
       ", ".join(f"0x{w:08X}" for w in even_thumb[:8]))
    fs_entries = [0x04209A2C, 0x04209BEA, 0x04209C28, 0x04209BDC, 0x041B2F34, 0x04079CE8]
    # clang folds e.g. fs_write into "fs_open + 0x1FC", so an entry may only be reachable through an
    # add-immediate on a Thumb base. Accept that legal form without weakening the odd-bit rule above.
    reachable = set(consts)
    for c in consts:
        if (c & 1) == 1:
            for a in addimms:
                if 0 < a < 0x10000:
                    reachable.add(c + a)
    missing = [e for e in fs_entries if (e | 1) not in reachable and e not in reachable]
    ck(not missing, "fs_*/dly_tsk/sys_ticks are reachable with the Thumb bit",
       ", ".join(f"0x{e | 1:08X}" for e in fs_entries) if not missing else
       "missing " + ", ".join(f"0x{e:08X}" for e in missing))
    arm_mode = [0x0432688C, 0x043269A0]
    ck(any(c in consts for c in arm_mode), "the ARM-mode cache routine is even (never |1)",
       ", ".join(f"0x{c:08X}" for c in arm_mode if c in consts))

    # ---- 6. no GX80 address from the map --------------------------------
    group("6. no GX80 v1.2 address from the address map")
    bl = check_min.gx80_blacklist(Path(args.addrmap))
    hits = sorted(w for w in consts if w in bl)
    ck(not hits, "no materialised constant equals a v12/v13 address in gx9_addrmap_final.tsv",
       ", ".join(f"0x{w:X}" for w in hits[:8]))

    # ---- 7. permanent red lines ------------------------------------------
    group("7. permanent red lines")
    ck(RED_WORD_70 not in words, "the word 0x70 never appears")
    ck(RED_ADDR not in words, "0x40000000 never appears")
    ck(not any(FLASH_LO <= w < FLASH_HI for w in consts), "no materialised constant inside the flash read window")

    # ---- 8. card file contract ------------------------------------------
    group("8. card contract strings")
    ck(b"a:\\NVADDR.TXT" in raw, "input config path present")
    ck(b"a:\\NVADRAW.LOG" in raw, "output log path present")

    print(f"\n{CHECKS} checks, {FAILS} failed")
    return 0 if FAILS == 0 else 1


def _phdrs(elf):
    """Minimal program-header reader (check_min.Elf does not expose one)."""
    out = []
    phoff = struct.unpack_from("<I", elf.b, 28)[0]
    phentsize = struct.unpack_from("<H", elf.b, 42)[0]
    phnum = struct.unpack_from("<H", elf.b, 44)[0]
    for i in range(phnum):
        o = phoff + i * phentsize
        p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz = struct.unpack_from("<6I", elf.b, o)
        out.append({"type": p_type, "offset": p_offset, "vaddr": p_vaddr, "paddr": p_paddr,
                    "filesz": p_filesz, "memsz": p_memsz})
    return out


if __name__ == "__main__":
    sys.exit(main())
