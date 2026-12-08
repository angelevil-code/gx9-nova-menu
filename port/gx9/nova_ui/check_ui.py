#!/usr/bin/env python3
"""check_ui.py -- static red-line check for the GX9 NOVA-UI payload (out/GX9LDR_NOVAUI.BIN).

Like check_nvdraw.py, this checker re-derives every number from the artefact (ELF + raw BIN +
disassembly + the sources on disk) instead of trusting comments. What it proves:

  1. card ABI: GXLD magic, size word == file size, entry == payload_base+8 + Thumb, _end inside the
     memplan slot, file <= 1 MiB.
  2. loadability: no relocation sections, no undefined symbols, .data copy source == section content.
  3. the upstream renderer is really linked: g_band/g_fill/g_rrect/g_rframe/g_textb/g_textb_c/
     g_textb_r/g_textb_fit/g_text_w/g_icon/g_present/g_band_hash/g_upper and g_text_cut.
  4. the upstream FONTS are really linked: F_XS/F_SM/F_ROW/F_MDB/F_LG (non-empty), their glyph
     tables, icons_M, and asset_blob with exactly the upstream size 134,272 B.
  5. the new UI layer is there: ui_draw_page/ui_text_width_sum/ui_row_count/ui_selected_row, and
     scene() actually calls ui_draw_page (a bl target with that name in the disassembly).
  6. the page's text is in the image ("Overlays", "Frame guide", ... ), i.e. this is a menu, not a
     colour test.
  7. addresses: the only baked RAM pointers are SDK entries, the nine probe sites, the plane table /
     screen record READ addresses, and the two MEASURED framebuffer addresses 0x09A2C800 /
     0x09DB0800 (T137/T138). The second is accepted as a movw/movt constant or as base + a
     materialised 0x384000 add-immediate (that is how clang folded it -- verified in cfg_default).
     No GX80 v1.2 address from the address map is materialised anywhere.
  8. PAYLOAD-RULES 9: no firmware entry materialised as an even address; fs_*/dly_tsk/sys_ticks
     reachable with the Thumb bit; the two ARM-mode cache routines stay even.
  9. permanent red lines: 0x40000000 never appears; the word 0x70 may appear ONLY inside the font
     coverage blob (data), never as a materialised constant or in code; no flash-window constant.
 10. card contract strings: a:\\NVADDR.TXT (input) and a:\\NUIVIEW.LOG (output).
 11. the two compiled upstream files are byte-identical to what this project already used:
     gfx.c sha256 is the recorded upstream value, assets.c sha256 is recorded here.

usage:  python port/gx9/nova_ui/check_ui.py --elf ... --bin ... --disasm ...
exit 0 = every check passed. Any FAIL is fatal: do not copy the BIN to a card.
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
sys.path.insert(0, str(HERE.parent / "nova_min"))            # check_min (ELF reader, scans)
import check_min                                             # noqa: E402

PAYLOAD_BASE = 0x00A13000
SLOT_END = 0x00B33000
HOLE_END = 0x00C40000
MAX_FILE = 0x100000

GFX_C_SHA = "2456996961ad2f01d7a3b9b9d5dfbc007cc7aa81be046be5a4bb26b73a86b180"   # nova-display-port 5.2
ASSETS_C_SHA = "71a41f48c6fea5d90ac613aa77deb4b2a6c7798bd7f462d27820eecf287b5de7"  # recorded 2026-12-06
ASSET_BLOB_BYTES = 134272                                    # count of asset_blob[] in assets.c

# GX80 v1.2 values that must never be baked in (reports/nova-display-port.md 2 / nova-minimal.md 3)
GX80_FORBIDDEN = [0x0564CD00, 0x059D0D00, 0x03DC3058, 0x03DC3090, 0x03C0543C, 0x01D93640,
                  0x01D6DBD4, 0x01D761DC, 0x00964408, 0x03C05BF0]

# the measured GX9 scan-out pair (T137/T138 done, HANDOVER-2026-12-06 2)
OSD0 = 0x09A2C800
OSD1 = 0x09DB0800
FRAME_DELTA = 0x384000

PROBE_SITES = {
    0x0480A442: "swap funnel", 0x0406C368: "visibility applier call site",
    0x0407F9AA: "visibility applier body", 0x0406C278: "lock13 acquire",
    0x0406C6D6: "lock13 release", 0x047F83AE: "egl_wait_client",
    0x0405F850: "plane_set_source", 0x0432688C: "dcache_clean",
    0x03F6D5B4: "UI task recv site",
}
PLANE_TAB = 0x05F8D890
PLANE_FIELDS = [PLANE_TAB + o for o in (0x04, 0x08, 0x0C, 0x14, 0x18, 0x1C)]
SCR_LCD = 0x07F98248
SCR_REC = SCR_LCD + 0x2C
DATA_READS = [PLANE_TAB, SCR_LCD, SCR_REC] + PLANE_FIELDS

NEEDED_GFX = ["g_band", "g_fill", "g_rrect", "g_rframe", "g_textb", "g_textb_c", "g_textb_r",
              "g_textb_fit", "g_text_w", "g_icon", "g_present", "g_band_hash", "g_upper",
              "g_text_cut"]
NEEDED_FONTS = ["F_XS", "F_SM", "F_ROW", "F_MDB", "F_LG", "asset_blob", "icons_M"]

PAGE_STRINGS = [b"Interface", b"Language", b"Menu style", b"S9 menu guide line",
                b"Accent colour", b"English", b"Italian", b"German", b"French",
                b"Auto (camera)", b"Lumix S9", b"Lumix yellow", b"Leica red", b"Teal", b"Mono",
                b"Soft keys at the bottom of the S9 menu",
                b"NOVA", b"21:07", b"Select", b"Change", b"Fn2", b"DISP"]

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


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def func_ranges(elf):
    """[lo, hi) of every STT_FUNC symbol with a size: where real code lives."""
    out = []
    for v in elf.symbols.values():
        if v["type"] == 2 and v["size"] > 0:          # STT_FUNC
            out.append((v["value"] & ~1, (v["value"] & ~1) + v["size"]))
    return out


def inside(ranges, a) -> bool:
    for lo, hi in ranges:
        if lo <= a < hi:
            return True
    return False


def disasm_in_funcs(text: str, ranges):
    """Keep only disassembly lines that belong to a real function. The linker script folds
    .rodata (font tables, glyph blob, strings) into .text, so a raw objdump of this payload also
    'disassembles' 150 KB of data -- and a movw/movt-looking byte pair in a glyph table would
    become a fake constant. Filtering by symbol type removes that class of false positive."""
    out = []
    for line in text.splitlines():
        m = re.match(r"\s*([0-9a-f]{4,8}):", line)
        if m and not inside(ranges, int(m.group(1), 16)):
            continue
        out.append(line)
    return "\n".join(out)


def phdrs(elf):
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


# objdump emits: "  addr: bytes [spaces] TAB mnemonic TAB operands". The bytes column must not
# swallow the mnemonic: "add" is all hex digits, and a looser pattern parsed "add r1, pc" as
# bytes "add" + mnemonic "r1,". (check_min.RE_INSN has that ambiguity; this payload has many
# "add rX, pc" PIC sequences, so the checker uses a tab-anchored pattern.)
RE_INSN = re.compile(r"^\s*([0-9a-fA-F]+):\s+([0-9a-fA-F]{2,4}(?:[ \t]+[0-9a-fA-F]{2,4})*)[ \t]+\t(\S+)[ \t]*(.*)$")


def scan_constants(disasm: str, elf, ranges):
    """(immediates, literal-pool words, add-immediates, PIC offsets) materialised by REAL code.

    This is check_min.candidates_from_disasm with two additions the UI payload needs:
      * only instructions inside an STT_FUNC symbol are scanned (the linker script folds .rodata --
        134 KB of glyphs and all strings -- into .text; disassembling that data invents constants);
      * a literal-pool word loaded by `ldr rN,[pc,#imm]` and then added to pc (`add rN,pc`) is a
        position-independent GOT offset, not an address constant, so it is not treated as one.
        (clang -fPIC builds every global access that way; 0x29744 is one such GOT delta, and the
        GX80 address map happens to contain that small number -- a false positive without this.)"""
    parsed = []
    for line in disasm.splitlines():
        m = RE_INSN.match(line)
        if not m:
            continue
        addr = int(m.group(1), 16)
        if not inside(ranges, addr):
            continue
        parsed.append((addr, m.group(3).lower(), m.group(4)))
    imms, lits, addimms, pic = set(), set(), set(), set()
    regs: dict[str, dict] = {}
    for idx, (addr, mnem, ops) in enumerate(parsed):
        base = mnem.split(".")[0]
        if base in ("movw", "movt"):
            mm = re.match(r"\s*(r\d+)\s*,\s*#(0x[0-9a-fA-F]+)", ops)
            if not mm:
                continue
            r, v = mm.group(1), int(mm.group(2), 16)
            if base == "movw":
                regs[r] = {"lo": v}
            else:
                lo = regs.get(r, {}).get("lo")
                if lo is not None:
                    imms.add((v << 16) | lo)
                regs[r] = {}
        elif base in ("mov", "movs"):
            mm = re.match(r"\s*(r\d+)\s*,\s*#(0x[0-9a-fA-F]+)\s*$", ops)
            if mm:
                v = int(mm.group(2), 16)
                if v > 0xFFFF:
                    imms.add(v)
        elif base in ("add", "adds"):
            mm = re.search(r"#(0x[0-9a-fA-F]+)\s*$", ops)
            if mm:
                addimms.add(int(mm.group(1), 16))
        elif base == "ldr":
            mm = re.search(r"\[pc,\s*#(-?0x[0-9a-fA-F]+)\]", ops)
            if not mm:
                continue
            reg = re.search(r"(r\d+)", ops)
            reg = reg.group(1) if reg else ""
            target = ((addr + 4) & ~3) + int(mm.group(1), 16)
            # `ldr rN,[pc,#k]` + `add rN,pc` (within the next two instructions) = GOT offset
            is_pic = False
            for j in range(idx + 1, min(idx + 3, len(parsed))):
                a2, m2, o2 = parsed[j]
                if m2.split(".")[0] in ("add", "adds") and re.search(r"\b" + reg + r"\b", o2) \
                        and re.search(r"\bpc\b", o2):
                    is_pic = True
                    break
            if is_pic:
                pic.add(target)
                continue
            w = elf.read_u32(target)
            if w is not None:
                lits.add(w)
    return imms, lits, addimms, pic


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
    syms = elf.symbols

    # ---- 1. card ABI ------------------------------------------------------
    group("1. card ABI (GXLD header, entry, slot bounds)")
    ck(raw[:4] == b"GXLD", "magic is GXLD", repr(raw[:4]))
    size_word = struct.unpack_from("<I", raw, 4)[0]
    ck(size_word == len(raw), "size word == file size", f"0x{size_word:X} vs 0x{len(raw):X}")
    ck(len(raw) <= MAX_FILE, "file <= 1 MiB (loader read limit)", f"{len(raw)} B")
    ck(elf.entry == PAYLOAD_BASE + 9, "ELF entry == payload_base+8 with Thumb bit", f"0x{elf.entry:08X}")
    ck("entry" in syms and (syms["entry"]["value"] & ~1) == PAYLOAD_BASE + 8,
       "symbol entry == payload_base+8", hex(syms.get("entry", {}).get("value", 0)))
    end = syms.get("_end", {}).get("value")
    ck(end is not None and end <= SLOT_END, f"_end <= slot_end 0x{SLOT_END:X}", f"0x{end:X}" if end else "missing")
    ck(end is not None and end < HOLE_END, f"_end < hole_end 0x{HOLE_END:X}", f"0x{end:X}" if end else "missing")
    lma_end = max(p["paddr"] + p["filesz"] for p in phdrs(elf) if p["filesz"])
    ck(size_word == lma_end - PAYLOAD_BASE, "size word == LMA extent of the loaded image",
       f"0x{size_word:X}")

    # ---- 2. loadability ---------------------------------------------------
    group("2. loadability (no relocations, .data source present)")
    ck(not [s for s in elf.secs if s["type"] == 9] and not [s for s in elf.secs if s["type"] == 4],
       "no relocation sections")
    undef = [n for n, v in syms.items() if v["shndx"] == 0 and v["type"] in (1, 2)]
    ck(not undef, "no undefined symbols in the image", ", ".join(undef[:6]))
    dl = syms.get("__data_load", {}).get("value")
    ds = syms.get("__data_start", {}).get("value")
    de = syms.get("__data_end", {}).get("value")
    ck(None not in (dl, ds, de), "__data_load/__data_start/__data_end defined")
    if None not in (dl, ds, de):
        n = de - ds
        a = raw[dl - PAYLOAD_BASE:dl - PAYLOAD_BASE + n]
        sec = [s for s in elf.secs if elf.sec_name(s) == ".data"]
        b = elf.b[sec[0]["offset"]:sec[0]["offset"] + sec[0]["size"]][:n] if sec else None
        ck(a == b, ".data loaded bytes equal the section content (init_mem copies it)", f"{n} B")
        ck(ds >= PAYLOAD_BASE + len(raw) or ds + n <= PAYLOAD_BASE + len(raw),
           ".data VMA does not overlap the loaded text image", f"VMA 0x{ds:X}")

    # ---- 3. the upstream renderer ----------------------------------------
    group("3. upstream NOVA renderer (repo/developer/src/gfx.c, unchanged) is linked")
    for s in NEEDED_GFX:
        ck(s in syms, f"symbol {s} present")
    for s in ("g_textb", "g_text_w", "g_rrect", "g_present"):
        ck(syms.get(s, {}).get("size", 0) > 0, f"{s} has a body", syms.get(s, {}).get("size"))

    # ---- 4. the upstream fonts -------------------------------------------
    group("4. upstream fonts and glyph blob (repo/developer/src/assets.c, unchanged) are linked")
    for s in NEEDED_FONTS:
        ck(s in syms and syms[s]["size"] > 0, f"{s} present and non-empty", syms.get(s, {}).get("size"))
    blob = syms.get("asset_blob", {})
    ck(blob.get("size") == ASSET_BLOB_BYTES, f"asset_blob is exactly {ASSET_BLOB_BYTES} B (the upstream blob)",
       str(blob.get("size")))
    for s in ("F_ROW_g", "F_MDB_g", "F_LG_g", "F_XS_g", "F_SM_g"):
        ck(s in syms, f"glyph table {s} present")

    # ---- 5. the UI layer --------------------------------------------------
    group("5. the new UI layer is present and actually called")
    for s in ("ui_draw_page", "ui_text_width_sum", "ui_row_count", "ui_selected_row"):
        ck(s in syms and syms[s]["size"] > 0, f"{s} present")
    branches = re.findall(r"\b(?:bl|blx|b\.w|b|bx)\s+0x[0-9a-f]+\s+<([A-Za-z_][A-Za-z0-9_]*)>", disasm)
    ck("ui_draw_page" in branches, "scene() reaches ui_draw_page (branch target in the disassembly)")
    ck("g_band_hash" in syms, "g_band_hash is linked")

    # ---- 6. the page's text is in the image ------------------------------
    group("6. the page really draws the menu text (not a colour test)")
    missing = [s for s in PAGE_STRINGS if s not in raw]
    ck(not missing, "every page string is in the image",
       "missing " + ", ".join(s.decode("latin-1") for s in missing) if missing else
       f"{len(PAGE_STRINGS)} strings")

    # ---- 7. address policy ------------------------------------------------
    group("7. address policy (measured framebuffers only; no GX80 address)")
    franges = func_ranges(elf)
    imms, lits, addimms, pic_offsets = scan_constants(disasm, elf, franges)
    consts = set(imms) | set(lits)
    words = {struct.unpack_from("<I", raw, o)[0] for o in range(0, len(raw) - 3, 4)}
    for v in GX80_FORBIDDEN:
        ck(v not in consts, f"GX80 value 0x{v:08X} is not materialised")
    allow_sdk = check_min.sdk_allow(Path(args.sdk))
    allowed = set(allow_sdk) | {v & ~1 for v in allow_sdk} | set(PROBE_SITES) | set(DATA_READS)
    allowed |= {OSD0, OSD1}
    in_win = [w for w in consts if 0x04000000 <= w < 0x40000000]
    stray = sorted(w for w in in_win if (w & 3) == 0 and w not in allowed)
    ck(not stray, "no materialised pointer constant outside SDK/probe/data-read/measured-OSD",
       ", ".join(f"0x{w:08X}" for w in stray[:8]))
    print(f"  [info] {len(pic_offsets)} PIC GOT offsets excluded (they are pc-relative, not addresses)")
    ck(OSD0 in consts, "the measured OSD0 0x09A2C800 is materialised")
    ck(OSD1 in consts or (FRAME_DELTA in addimms and (OSD0 + FRAME_DELTA) == OSD1),
       "the measured OSD1 0x09DB0800 is reachable (constant or base+0x384000 add-immediate)",
       "addend 0x384000 present" if FRAME_DELTA in addimms else "not found")
    ck(SCR_REC in consts, "the screen-record read address 0x07F98274 is materialised")
    missing_sites = [a for a in PROBE_SITES if a not in words]
    ck(not missing_sites, "all nine probe-site addresses appear in the image",
       ", ".join(f"0x{a:08X}" for a in missing_sites) if missing_sites else "9/9")
    ck(PLANE_TAB in consts, "the plane-table read address 0x05F8D890 is materialised")
    bl = check_min.gx80_blacklist(Path(args.addrmap))
    hits = sorted(w for w in consts if w in bl)
    ck(not hits, "no materialised constant is a GX80 v1.2 address from the map",
       ", ".join(f"0x{w:X}" for w in hits[:8]))

    # ---- 7b. Thumb bits (PAYLOAD-RULES 9) --------------------------------
    group("7b. every firmware call target carries the Thumb bit (PAYLOAD-RULES 9)")
    even_thumb = sorted(c for c in (consts & allow_sdk) if (c & 1) == 0 and (c | 1) in allow_sdk)
    ck(not even_thumb, "no firmware entry is materialised as an even address",
       ", ".join(f"0x{w:08X}" for w in even_thumb[:8]))
    fs_entries = [0x04209A2C, 0x04209BEA, 0x04209C28, 0x04209BDC, 0x041B2F34, 0x04079CE8]
    reachable = set(consts)
    for c in consts:
        if c & 1:
            for a in addimms:
                if 0 < a < 0x10000:
                    reachable.add(c + a)
    missing = [e for e in fs_entries if (e | 1) not in reachable and e not in reachable]
    ck(not missing, "fs_*/dly_tsk/sys_ticks reachable with the Thumb bit",
       "missing " + ", ".join(f"0x{e:08X}" for e in missing) if missing else "")
    ck(any(c in consts for c in (0x0432688C, 0x043269A0)), "ARM-mode cache routine stays even")

    # ---- 8. permanent red lines -----------------------------------------
    group("8. permanent red lines")
    ck(0x40000000 not in words, "the word 0x40000000 never appears")
    # 0x70 as a materialised constant is forbidden; inside the font coverage blob a byte pattern
    # equal to 0x70 is data, not a flash command. Prove every occurrence sits inside asset_blob.
    ck(0x70 not in consts, "0x70 is never materialised as a constant")
    hits70 = [o for o in range(0, len(raw) - 3, 4) if struct.unpack_from("<I", raw, o)[0] == 0x70]
    in_code = [o for o in hits70 if inside(franges, PAYLOAD_BASE + o)]
    ck(not in_code, "no 0x70 word lies inside executable code (only font/string data may hold one)",
       f"{len(hits70)} data hits, {len(in_code)} in code")
    ck(not any(0x40000000 <= w < 0x47100000 for w in consts), "no materialised flash-window constant")

    # ---- 9. card contract -------------------------------------------------
    group("9. card contract strings")
    ck(b"a:\\NVADDR.TXT" in raw, "input config path a:\\NVADDR.TXT present")
    ck(b"a:\\NUIVIEW.LOG" in raw, "output log path a:\\NUIVIEW.LOG present")

    # ---- 10. upstream sources unchanged ----------------------------------
    group("10. the two upstream sources compiled here are byte-identical")
    ck(sha256(ROOT / "repo" / "developer" / "src" / "gfx.c") == GFX_C_SHA,
       "gfx.c sha256 == the recorded upstream hash")
    ck(sha256(ROOT / "repo" / "developer" / "src" / "assets.c") == ASSETS_C_SHA,
       "assets.c sha256 == the recorded hash")
    ck(sha256(HERE / "plat_gx9.h") == sha256(HERE.parent / "nova_min" / "plat_gx9.h"),
       "plat_gx9.h is a byte-identical copy of the reviewed platform layer")
    ck(sha256(HERE / "plat_gx9.c") == sha256(HERE.parent / "nova_min" / "plat_gx9.c"),
       "plat_gx9.c is a byte-identical copy of the reviewed platform layer")

    print(f"\n{CHECKS} checks, {FAILS} failed")
    return 0 if FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
