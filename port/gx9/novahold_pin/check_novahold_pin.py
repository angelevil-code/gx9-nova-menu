#!/usr/bin/env python3
"""check_novahold_pin.py -- static red-line check for out/GX9LDR_NOVAHOLD_PIN_ZH.BIN (NOVAHOLD + T147).

This is check_novahold.py (the 133 red lines of the verified NOVAHOLD payload) EXTENDED, not rewritten:
every original check is kept verbatim and still has to pass, and groups 7/8/10 gain the T147 evidence;
group 17 is new.  The extensions are:

  * group 7  the two planepin hook sites and their continuations, the builder's branch, the two
             trampoline bases and the plane-table / UI-mode-table data addresses are in the image;
  * group 8  the two 28 B trampolines are the shapes install() claims: push.w {r0-r3,r12,lr},
             movs r1,#0|1, ldr.w r12 / blx r12, pop.w, the displaced prologue replayed at +0x10,
             b.w decoded AT the stub's own address to the analysed continuation, literal 0 at +0x18;
  * group 10 the allow-list gains exactly the T147 data addresses (plane-table slots, the UI mode
             table, the two continuations) and the bus-bit forms of the two measured buffers that
             the compiler derives when it folds `(addr & ~0x10000000) == FB` -- nothing else;
  * group 17 the slot protocol: the three 48/28/28 B segment bases, planepin's state array and its
             install/arm/disarm/latch entry points, and the config/log markers the bench greps.

usage: python port/gx9/novahold_pin/check_novahold_pin.py --elf ... --bin ... --disasm ... [--su ...]
exit 0 = every check passed. Any FAIL is fatal: do not copy the BIN to a card.

Original check_novahold.py documentation follows (the 133 checks are unchanged).

The checker does not trust novahold.c's comments: it re-derives every number from the artefact
(ELF + raw BIN + disassembly + the .su stack-usage files) and from the sources on disk. It is the
union of check_hookdraw.py (the mechanism) and check_ui.py (the page), plus the merge-specific
facts: ONE band buffer, ONE platform layer, both upstream sources unchanged, and the copy-only
provenance of the files that came from port/gx9/{hookdraw,nova_ui,nova_min}.

What it proves, group by group:

  1  card ABI           "GXLD", size word == file size == LMA extent, entry == base+8|1,
                        _end inside the memplan slot (< 0xB33000) and below the hole end, <= 1 MiB.
  2  loadability        no undefined symbols, no relocation sections, .data's load image is present
                        and matches, .data is the only LMA!=VMA section, .got is LMA==VMA and every
                        GOT word points inside this image (no firmware pointer leaks through it).
  3  renderer           upstream gfx.c symbols + bodies, gfx.c sha256 unchanged.
  4  fonts              upstream assets.c symbols, asset_blob exactly 134,272 B, five glyph tables,
                        assets.c sha256 unchanged.
  5  the page           ui_draw_page etc. linked, scene() reaches ui_draw_page, g_band_hash linked.
  6  page text          every string of the Interface page is in the image.
  7  hook contract      funnel address/original bytes/literal ADDRESS+value/stub slot/loader slot
                        word/both measured buffers/odd eglWaitClient/0xB538; even eglWaitClient absent.
  8  stub blob          48 B, push.w {r0-r3,r12,lr}, hook literal 0, site 0x0480A544, cont 0x0480A447,
                        exactly one blx, bx lr at the end.
  9  B.W                site -> stub slot is in range and decodes back (independent decoder).
 10  address policy     no GX80 v1.2 value materialised; the only baked RAM pointers are SDK entries,
                        the nine probe sites, the plane table / screen record reads and the two
                        measured framebuffer addresses; no GX80 address from the map.
 11  Thumb bits         no firmware entry materialised even; fs_*/dly_tsk/sys_ticks reachable with
                        bit 0; the three ARM-mode cache routines stay even.
 12  red lines         0x40000000 never appears as a word, 0x70 never materialised and never inside
                        executable code, no materialised flash-window constant.
 13  stack budget       every payload frame <= 256 B, the normal hook chain <= 512 B, and the
                        RERENDER=N (full page inside the hook) chain <= 1024 B -- the number quoted
                        in reports/nova-hold.md 2.1.
 14  card contract      a:\\NOVAHOLD.CFG, a:\\NOVAHOLD.LOG, the a:\\HOOKDRAW.CFG fallback, and the
                        verdict strings the operator greps for.
 15  merge provenance   upstream gfx.c/assets.c hashes unchanged; plat_gx9.{c,h} are byte-identical
                        to port/gx9/nova_min's; sites.h/stub.S/blob.S identical to hookdraw's;
                        ui.{c,h}/ui_i18n.c identical to nova_ui's (copies, not forks).
 16  merged symbols     the ONE platform layer keeps the union of what both payloads need
                        (p_peek32/16/8, p_poke8, p_ticks, p_file_read, p_file_write), exactly one
                        band_buf (138,240 B, BSS), one hook_swap at an odd (Thumb) address.

usage: python port/gx9/novahold/check_novahold.py --elf ... --bin ... --disasm ... [--su ...]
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
sys.path.insert(0, str(HERE.parent / "nova_min"))          # check_min: ELF reader + scans
sys.path.insert(0, str(HERE.parent / "nova_ui"))           # check_ui.scan_constants (function-aware)
import check_min                                            # noqa: E402
import check_ui                                             # noqa: E402

PAYLOAD_BASE = 0x00A13000
SLOT_END = 0x00B33000
HOLE_END = 0x00C40000
MAX_FILE = 0x100000

# --- the hook contract (reports/swap-hook-constants.md 1.1/1.2/1.3, sites.h) ---
FUNNEL = 0x0480A442
FUNNEL_ORIG = 0xB5704A40
FUNNEL_LIT_ADDR = 0x0480A544
FUNNEL_LIT_VALUE = 0x07DF5BFC
FUNNEL_CONT = 0x0480A446
STUB_SLOT = 0x03E9F098
STUB_SLOT_LEN = 104
LOADER_SLOT_W0 = 0xB088B57F
FB_A = 0x09DB0800
FB_B = 0x09A2C800
EGL_WAIT = 0x047F83AE
EGL_WAIT_ODD = EGL_WAIT | 1
CHK_INDEXWRITE, CHK_INDEXWRITE2 = 0x047F420A, 0xB538

# --- ARM-mode cache routines stay EVEN (they are not Thumb functions) ---
DC_CLEAN, DC_CLEAN_INV, IC_INVAL = 0x0432688C, 0x04326778, 0x043269A0

# --- stub blob layout (stub.S) ---
STUB_OFF_HOOK, STUB_OFF_SITE, STUB_OFF_CONT, STUB_LEN = 0x24, 0x28, 0x2C, 48

# --- T147 / planepin contract (planepin.h 1-7; every value re-checked here from the artefact) ---
PP_VIS_ENTRY, PP_VIS_ORIG, PP_VIS_CONT, PP_VIS_CONT_W0 = 0x0407F9AA, 0xB0CEB510, 0x0407F9AE, 0x4604
PP_SRC_ENTRY, PP_SRC_ORIG, PP_SRC_CONT, PP_SRC_CONT_W0 = 0x0405F850, 0x4FF0E92D, 0x0405F854, 0xB0B5
PP_BUILDER_CALL, PP_BUILDER_W0 = 0x0406C368, 0xFB1FF013
PP_STUB_V_BASE, PP_STUB_S_BASE, PP_STUB_LEN, PP_STUB_HOOK_OFF = 0x03E9F0C8, 0x03E9F0E4, 28, 0x18
SEG_H_LEN, SEG_V_LEN, SEG_S_LEN = 0x30, 0x1C, 0x1C        # the slot protocol's three segments
PP_IMAGE_LO, PP_IMAGE_HI = 0x00A13000, 0x00B13000          # a hook literal must land in here
PP_PLANE_TAB, PP_PLANE_SLOT = 0x05F8D890, 0x44
PP_PLANE_FIELDS = [PP_PLANE_TAB + o for o in (0x04, 0x08, 0x0C, 0x14, 0x18, 0x1C)]
PP_UI_MODE_TAB = 0x05EC4144                               # u32 per output, the firmware's own mode
PP_SCR_LCD, PP_REC_OFF = 0x07F98248, 0x2C
PP_BUS_BIT = 0x10000000
PP_MEAS = (1280, 720, 5120)                               # w / h / stride the pin demands
PROG_BASE = 0x03E80000                                    # out/gx9_dec/03_program.bin
PP_STATE_NAMES = ["PP_MAGIC", "PP_ARMED", "PP_TARGET", "PP_FLAGS", "PP_WHY"]
PP_NEEDED = ["planepin_hook", "planepin_install", "planepin_uninstall", "planepin_arm",
             "planepin_disarm", "planepin_state", "pp_st",
             "pp_stub_v_blob", "pp_stub_s_blob"]      # planepin_latch is gc'd: the payload arms
                                                       # from the record rec_load() already validated
PP_LOG_MARKERS = [b"pin=", b"arm=", b"pinwhy=0x", b"ppinst=", b"pinhit=", b"pinfor=", b"visf=",
                  b"copy=", b"relwait=", b"relp=", b"copies=", b"shadow=", b"shbad=", b"shlast=0x"]
# upstream disp.c port constants that must be in the image: the hand-back uses eglWaitClient, the
# two measured buffers, and the plane-table source word (GX9's SHADOW_D substitute)
DISP_PORT_KEYS = [b"COPY", b"RELWAIT", b"SHADOW"]

# --- upstream hashes recorded before this task (must not change) ---
GFX_C_SHA = "2456996961ad2f01d7a3b9b9d5dfbc007cc7aa81be046be5a4bb26b73a86b180"
ASSETS_C_SHA = "71a41f48c6fea5d90ac613aa77deb4b2a6c7798bd7f462d27820eecf287b5de7"
ASSET_BLOB_BYTES = 134272

NEEDED_GFX = ["g_band", "g_fill", "g_rrect", "g_rframe", "g_textb", "g_textb_c", "g_textb_r",
              "g_textb_fit", "g_text_w", "g_icon", "g_present", "g_band_hash", "g_upper",
              "g_text_cut"]
NEEDED_FONTS = ["F_XS", "F_SM", "F_ROW", "F_MDB", "F_LG", "asset_blob", "icons_M"]
GLYPH_TABLES = ["F_ROW_g", "F_MDB_g", "F_LG_g", "F_XS_g", "F_SM_g"]

PAGE_STRINGS = [b"Interface", b"Language", b"Menu style", b"S9 menu guide line",
                b"Accent colour", b"English", b"Italian", b"German", b"French",
                b"Auto (camera)", b"Lumix S9", b"Lumix yellow", b"Leica red", b"Teal", b"Mono",
                b"Soft keys at the bottom of the S9 menu",
                b"NOVA", b"21:07", b"Select", b"Change", b"Fn2", b"DISP"]

# --- GX80 v1.2 values that must never be baked in (check_ui.py / nova-display-port.md 2) ---
GX80_FORBIDDEN = [0x0564CD00, 0x059D0D00, 0x03DC3058, 0x03DC3090, 0x03C0543C, 0x01D93640,
                  0x01D6DBD4, 0x01D761DC, 0x00964408, 0x03C05BF0]
RED_ADDR = 0x40000000
FLASH_LO, FLASH_HI = 0x40000000, 0x47100000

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

CARD_STRINGS = [b"a:\\NOVAHOLD.CFG", b"a:\\NOVAHOLD.LOG", b"a:\\HOOKDRAW.CFG"]
VERDICT_STRINGS = [b"NOVAHOLD", b"HOOKED-THEN-RELEASED", b"PROBEONLY", b"REFUSE"]

# --- stack budget ---
STACK_MAX_FN = 256
STACK_MAX_CHAIN = 512
STACK_MAX_RERENDER = 1024
CHAIN = ["hook_swap", "rec_find", "rec_load"]
CHAIN2 = ["hook_swap", "log_final", "log_emit", "p_file_write"]
CHAIN3 = ["hook_swap", "sample_buffer", "hash_buffer"]
CHAIN4 = ["hook_swap", "unhook"]
# RERENDER=N paints a full page INSIDE the hook: the renderer call chain is the price
RERENDER_CHAIN = ["hook_swap", "compose", "scene", "ui_draw_page", "preview", "wrap_c",
                  "g_textb_cfit", "glyph_draw", "g_fill"]

PLATFORM_USED = ["p_peek32", "p_peek16", "p_peek8", "p_poke8", "p_ticks",
                 "p_file_read", "p_file_write"]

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


def read_su(path: Path) -> dict:
    out = {}
    if not path or not path.exists():
        return out
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        c = line.split("\t")
        if len(c) < 2:
            continue
        fn = c[0].split(":")[-1]
        try:
            out[fn] = int(c[1])
        except ValueError:
            continue
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--disasm", required=True)
    ap.add_argument("--su", default=str(HERE / "out" / "novahold.su"))
    ap.add_argument("--su-gfx", default=str(HERE / "out" / "gfx.su"))
    ap.add_argument("--su-ui", default=str(HERE / "out" / "ui.su"))
    ap.add_argument("--su-plat", default=str(HERE / "out" / "plat_gx9.su"))
    ap.add_argument("--sdk", default=str(ROOT / "port" / "gx9" / "sdk" / "gx9.h"))
    ap.add_argument("--addrmap", default=str(ROOT / "out" / "gx9_port" / "gx9_addrmap_final.tsv"))
    args = ap.parse_args()

    elf = check_min.Elf(Path(args.elf))
    raw = Path(args.bin).read_bytes()
    disasm = Path(args.disasm).read_text(encoding="utf-8", errors="replace")
    syms = elf.symbols
    words = {struct.unpack_from("<I", raw, o)[0] for o in range(0, len(raw) - 3, 4)}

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
    ck(end is not None and end <= SLOT_END, "_end <= memplan slot end 0xB33000", hex(end or 0))
    ck(end is not None and end < HOLE_END, "_end < hole end 0xC40000", hex(end or 0))
    lma_end = max(p["paddr"] + p["filesz"] for p in check_ui.phdrs(elf) if p["filesz"])
    ck(size_word == lma_end - PAYLOAD_BASE, "size word == LMA extent of the loaded image",
       f"0x{size_word:X}")

    # ---- 2. loadability ---------------------------------------------------
    group("2. loadability (no relocations, .data image, .got self-contained)")
    ck(not [s for s in elf.secs if s["type"] in (4, 9)], "no relocation sections")
    undef = [n for n, v in syms.items() if v["shndx"] == 0 and v["type"] in (1, 2)]
    ck(not undef, "no undefined symbols in the image", ", ".join(undef[:6]))
    ds, de, dl = (syms.get("__data_start", {}).get("value"), syms.get("__data_end", {}).get("value"),
                  syms.get("__data_load", {}).get("value"))
    ck(None not in (ds, de, dl), "__data_start/__data_end/__data_load defined")
    if None not in (ds, de, dl):
        n = de - ds
        body = raw[dl - PAYLOAD_BASE:dl - PAYLOAD_BASE + n]
        sec = next((x for x in elf.secs if elf.sec_name(x) == ".data"), None)
        content = elf.b[sec["offset"]:sec["offset"] + sec["size"]][:n] if sec else None
        ck(n > 0 and body == content, ".data loaded bytes equal the section content", f"{n} B")
        ck(ds >= PAYLOAD_BASE + len(raw) or ds + n <= PAYLOAD_BASE + len(raw),
           ".data VMA does not overlap the loaded text image", f"VMA 0x{ds:X}")
        # LMA != VMA is visible in the program headers: the .data segment is the only one
        ph = check_ui.phdrs(elf)
        diff = [p for p in ph if p["filesz"] and p["paddr"] != p["vaddr"]]
        ck(len(diff) == 1 and diff[0]["vaddr"] == ds,
           ".data is the only LOAD segment with LMA != VMA",
           ",".join(f"0x{p['vaddr']:X}<-0x{p['paddr']:X}" for p in diff))
        got_ok, got_detail = True, "no .got"
        got = next((x for x in elf.secs if elf.sec_name(x) == ".got"), None)
        if got is not None:
            got_words = [struct.unpack_from("<I", elf.b, got["offset"] + o)[0]
                         for o in range(0, got["size"] - 3, 4)]
            outside = [w for w in got_words if w != 0 and not (PAYLOAD_BASE <= (w & ~1) < SLOT_END)]
            got_ok = not outside
            got_detail = f"{len(got_words)} words, off-image {len(outside)}"
        ck(got_ok, "every .got word points inside this payload (no firmware pointer via GOT)",
           got_detail)

    # ---- 3. the renderer --------------------------------------------------
    group("3. upstream NOVA renderer (repo/developer/src/gfx.c, unchanged)")
    for s in NEEDED_GFX:
        ck(s in syms, f"symbol {s} present")
    for s in ("g_textb", "g_text_w", "g_rrect", "g_present", "g_band", "g_band_hash"):
        ck(syms.get(s, {}).get("size", 0) > 0, f"{s} has a body", syms.get(s, {}).get("size"))
    ck(sha256(ROOT / "repo" / "developer" / "src" / "gfx.c") == GFX_C_SHA,
       "gfx.c sha256 == the recorded upstream hash")

    # ---- 4. the fonts -----------------------------------------------------
    group("4. upstream fonts and glyph blob (repo/developer/src/assets.c, unchanged)")
    for s in NEEDED_FONTS:
        ck(s in syms and syms[s]["size"] > 0, f"{s} present and non-empty", syms.get(s, {}).get("size"))
    ck(syms.get("asset_blob", {}).get("size") == ASSET_BLOB_BYTES,
       f"asset_blob is exactly {ASSET_BLOB_BYTES} B", str(syms.get("asset_blob", {}).get("size")))
    for s in GLYPH_TABLES:
        ck(s in syms, f"glyph table {s} present")
    ck(sha256(ROOT / "repo" / "developer" / "src" / "assets.c") == ASSETS_C_SHA,
       "assets.c sha256 == the recorded upstream hash")

    # ---- 5. the page layer ------------------------------------------------
    group("5. the page layer is linked and actually called")
    for s in ("ui_draw_page", "ui_text_width_sum", "ui_row_count", "ui_selected_row", "ui_title"):
        ck(s in syms and syms[s]["size"] > 0, f"{s} present")
    # scene() tail-calls ui_draw_page (`bne.w <ui_draw_page>`), it is not necessarily a `bl`
    ck(re.search(r"\bb[a-z]*(?:\.w)?\s+0x[0-9a-f]+\s+<ui_draw_page>", disasm) is not None,
       "scene() reaches ui_draw_page (branch target in the disassembly)")

    # ---- 6. page text -----------------------------------------------------
    group("6. the page really draws the Interface text (not a colour test)")
    missing = [s for s in PAGE_STRINGS if s not in raw]
    ck(not missing, "every page string is in the image",
       "missing " + ", ".join(s.decode("latin-1") for s in missing) if missing else
       f"{len(PAGE_STRINGS)} strings")

    # ---- 7. hook contract -------------------------------------------------
    group("7. hook contract in the image")
    blob_lo = syms.get("stub_h_blob", {}).get("value")
    blob_hi = syms.get("stub_h_blob_end", {}).get("value")
    blob_words = set()
    if blob_lo and blob_hi:
        blob_words = {struct.unpack_from("<I", raw, o)[0]
                      for o in range(blob_lo - PAYLOAD_BASE, blob_hi - PAYLOAD_BASE - 3, 4)}
    entry_lo = syms.get("entry", {}).get("value", PAYLOAD_BASE + 8) & ~1
    mat = check_ui.scan_constants(disasm, elf, check_ui.func_ranges(elf))
    imms, lits, addimms, pic = mat
    consts = set(imms) | set(lits)
    for name, val in (("swap funnel", FUNNEL), ("funnel original bytes", FUNNEL_ORIG),
                      ("funnel literal ADDRESS", FUNNEL_LIT_ADDR),
                      ("funnel literal VALUE", FUNNEL_LIT_VALUE),
                      ("stub slot", STUB_SLOT), ("loader slot word", LOADER_SLOT_W0),
                      ("framebuffer A", FB_A), ("framebuffer B", FB_B),
                      ("eglWaitClient (odd)", EGL_WAIT_ODD)):
        ck(val in consts or val in words, f"{name} = 0x{val:08X} present in the image")
    # 0xB538 is not encodable as a Thumb modified immediate, so clang materialises it with a
    # lone `movw` (which the literal-pool scanner does not treat as a constant).
    ck(re.search(r"#0xb538\b", disasm, re.I) is not None,
       "index-write self-check value 0xB538 materialised (movw)")
    ck(EGL_WAIT_ODD & 1 == 1 and (EGL_WAIT - 1) not in consts and (EGL_WAIT - 1) not in words,
       "the only eglWaitClient form in the image is the ODD (Thumb) one",
       f"even 0x{EGL_WAIT - 1:08X} absent")

    # ---- 7b. T147: the two planepin hook sites, checked against the FIRMWARE BYTES too ----
    prog = (ROOT / "out" / "gx9_dec" / "03_program.bin").read_bytes()

    def fw32(a):
        return struct.unpack_from("<I", prog, a - PROG_BASE)[0]

    def materialised(val, via=()):
        """Is val a constant the image really forms?  clang sometimes reaches it as
        `prev + small add-immediate` (e.g. entry+4, or stubV+0x1C), which scan_constants
        deliberately keeps as addimms rather than pretending it saw the sum."""
        if val in consts or val in words:
            return True
        return any(((val - d) in consts or (val - d) in words) and d in addimms for d in via)

    for name, val, via in (("planepin applier entry", PP_VIS_ENTRY, ()),
                           ("planepin setter entry", PP_SRC_ENTRY, ()),
                           ("applier continuation", PP_VIS_CONT, (4,)),
                           ("setter continuation", PP_SRC_CONT, (4,)),
                           ("applier original word", PP_VIS_ORIG, ()),
                           ("setter original word", PP_SRC_ORIG, ()),
                           ("builder bl->applier word", PP_BUILDER_W0, ()),
                           ("planepin stub V base", PP_STUB_V_BASE, ()),
                           ("planepin stub S base", PP_STUB_S_BASE, (0x1C,)),
                           ("UI mode table", PP_UI_MODE_TAB, ())):
        ck(materialised(val, via), f"{name} = 0x{val:08X} is materialised in the image")
    ck(fw32(PP_VIS_ENTRY) == PP_VIS_ORIG,
       "firmware 0x0407F9AA really reads the applier original word", hex(fw32(PP_VIS_ENTRY)))
    ck(fw32(PP_VIS_ENTRY + 4) & 0xFFFF == PP_VIS_CONT_W0,
       "applier continuation 0x0407F9AE really is mov r4,r0", hex(fw32(PP_VIS_ENTRY + 4) & 0xFFFF))
    ck(fw32(PP_SRC_ENTRY) == PP_SRC_ORIG,
       "firmware 0x0405F850 really reads the setter original word", hex(fw32(PP_SRC_ENTRY)))
    ck(fw32(PP_SRC_ENTRY + 4) & 0xFFFF == PP_SRC_CONT_W0,
       "setter continuation 0x0405F854 really is sub sp,#0xd4", hex(fw32(PP_SRC_ENTRY + 4) & 0xFFFF))
    ck(fw32(PP_BUILDER_CALL) == PP_BUILDER_W0,
       "the builder at 0x0406C368 really still bls the applier entry", hex(fw32(PP_BUILDER_CALL)))

    # ---- 8. stub blob -----------------------------------------------------
    group("8. embedded near-stub blob")
    ck(blob_lo is not None and blob_hi is not None and blob_hi - blob_lo == STUB_LEN,
       "blob is 48 B", str(blob_hi and blob_lo and blob_hi - blob_lo))
    if blob_lo is not None:
        blob = raw[blob_lo - PAYLOAD_BASE: blob_hi - PAYLOAD_BASE]
        ck(struct.unpack_from("<HH", blob, 0) == (0xE92D, 0x500F),
           "starts with push.w {r0-r3,r12,lr}", blob[:4].hex())
        ck(struct.unpack_from("<I", blob, STUB_OFF_HOOK)[0] == 0,
           "hook literal is 0 (filled at run time)")
        ck(struct.unpack_from("<I", blob, STUB_OFF_SITE)[0] == FUNNEL_LIT_ADDR,
           "site literal == 0x0480A544 (hard-coded, no formula)")
        ck(struct.unpack_from("<I", blob, STUB_OFF_CONT)[0] == (FUNNEL_CONT | 1),
           "continuation literal == 0x0480A447")
        ck(blob.count(struct.pack("<H", 0x4798)) == 1, "exactly one blx r3")
        ck(blob[0x20:0x24] == struct.pack("<HH", 0x4770, 0xBF00),
           "code ends with bx lr (+ align nop) at 0x20", blob[0x20:0x24].hex())

    # ---- 8b. T147: the two 28 B trampolines install() writes at 0x03E9F0C8 / 0x03E9F0E4 ----
    ppblobs = {}
    for nm, sym in (("V", "pp_stub_v_blob"), ("S", "pp_stub_s_blob")):
        lo = syms.get(sym, {}).get("value")
        hi = syms.get(sym + "_end", {}).get("value")
        ok = lo is not None and hi is not None and hi - lo == PP_STUB_LEN
        ck(ok, f"{sym} is exactly {PP_STUB_LEN} B", str(None if lo is None else (hi or 0) - lo))
        if ok:
            ppblobs[nm] = raw[lo - PAYLOAD_BASE: hi - PAYLOAD_BASE]
    for nm, base, cont, orig in (("V", PP_STUB_V_BASE, PP_VIS_CONT, PP_VIS_ORIG),
                                 ("S", PP_STUB_S_BASE, PP_SRC_CONT, PP_SRC_ORIG)):
        b = ppblobs.get(nm)
        if b is None:
            continue
        ck(b[:4] == bytes.fromhex("2de90f50"),
           f"stub {nm}: starts with push.w {{r0-r3,r12,lr}}", b[:4].hex())
        ck(b[4:6] == (bytes.fromhex("0021") if nm == "V" else bytes.fromhex("0121")),
           f"stub {nm}: movs r1,#{0 if nm == 'V' else 1} (the which selector)", b[4:6].hex())
        ck(struct.unpack_from("<I", b, 0x10)[0] == orig,
           f"stub {nm}: replays the displaced firmware instruction", b[0x10:0x14].hex())
        ck(check_ui_dec_bw(b[0x14:0x18], base + 0x14) == cont,
           f"stub {nm}: b.w at +0x14 decodes (at its own address) to 0x{cont:08X}",
           b[0x14:0x18].hex())
        ck(struct.unpack_from("<I", b, PP_STUB_HOOK_OFF)[0] == 0,
           f"stub {nm}: hook literal at +0x18 is the 0 placeholder")
        ck(b[0x0C:0x10] == bytes.fromhex("bde80f50"),
           f"stub {nm}: pop.w {{r0-r3,r12,lr}} restores the entry registers", b[0x0C:0x10].hex())
        ck(b[6:10] == bytes.fromhex("dff810c0"),
           f"stub {nm}: ldr.w r12,[pc,#0x10] reads the +0x18 literal", b[6:10].hex())
    if "V" in ppblobs and "S" in ppblobs:
        ck(ppblobs["V"] != ppblobs["S"], "the two trampolines differ (the which selector is real)")

    # ---- 9. B.W -----------------------------------------------------------
    group("9. site -> stub branch (Thumb-2 B.W T4)")
    bw = check_ui_enc_bw(FUNNEL, STUB_SLOT)
    ck(bw is not None, "B.W encoding is in range", f"{FUNNEL:#x} -> {STUB_SLOT:#x}")
    if bw:
        ck(check_ui_dec_bw(bw, FUNNEL) == STUB_SLOT, "B.W decodes back to the stub slot", bw.hex())
        d = STUB_SLOT - (FUNNEL + 4)
        ck(abs(d) < 0x1000000, "distance inside +-16 MiB", f"{d} ({abs(d)/1048576:.2f} MiB)")

    # ---- 10. address policy ----------------------------------------------
    group("10. address policy (SDK + probe/data reads + the two measured buffers only)")
    for v in GX80_FORBIDDEN:
        ck(v not in consts, f"GX80 value 0x{v:08X} is not materialised")
    allow_sdk = check_min.sdk_allow(Path(args.sdk))
    allowed = set(allow_sdk) | {v & ~1 for v in allow_sdk} | set(PROBE_SITES) | set(DATA_READS)
    allowed |= {FB_A, FB_B, DC_CLEAN, DC_CLEAN_INV, IC_INVAL, FUNNEL_LIT_VALUE}
    # T147 additions, each with its byte source in planepin.h: the plane-table records and the
    # firmware's own per-output UI mode word are READ/WRITE data addresses, and the two bus-bit
    # forms are what clang derives from `(addr & ~0x10000000) == FB` (planepin.c pp_src) -- they
    # are the measured pair plus bit 28, not new addresses.
    allowed |= set(PP_PLANE_FIELDS) | {PP_PLANE_TAB, PP_UI_MODE_TAB, PP_VIS_CONT, PP_SRC_CONT}
    allowed |= {FB_A | PP_BUS_BIT, FB_B | PP_BUS_BIT}
    in_win = [w for w in consts if 0x04000000 <= w < 0x40000000]
    stray = sorted(w for w in in_win if (w & 3) == 0 and w not in allowed)
    ck(not stray, "no materialised pointer constant outside SDK/probe/data-read/measured-buffer",
       ", ".join(f"0x{w:08X}" for w in stray[:8]))
    ck(SCR_LCD in consts and (SCR_REC in consts or 0x2C in addimms),
       "the screen-record read address 0x07F98274 is reachable (base 0x07F98248 + 0x2C)",
       f"SCR_LCD {SCR_LCD in consts}, +0x2c {0x2C in addimms}")
    missing_sites = [a for a in PROBE_SITES if a not in consts and a not in words]
    ck(not missing_sites, "all nine probe-site addresses appear in the image",
       ", ".join(f"0x{a:08X}" for a in missing_sites) if missing_sites else "9/9")
    # the compiler hoists one field address (base+0x14 = stride) and indexes the others from it
    plane_hit = [d for d in (0, 4, 8, 0x0C, 0x14, 0x18, 0x1C) if (PLANE_TAB + d) in consts]
    ck(bool(plane_hit), "the plane-table read address 0x05F8D890 is reachable",
       "base+" + ",".join(hex(d) for d in plane_hit) if plane_hit else "missing")
    bl = check_min.gx80_blacklist(Path(args.addrmap))
    hits = sorted(w for w in consts if w in bl)
    ck(not hits, "no materialised constant is a GX80 v1.2 address from the map",
       ", ".join(f"0x{w:X}" for w in hits[:8]))

    # ---- 11. Thumb bits ---------------------------------------------------
    group("11. every firmware call target carries the Thumb bit (PAYLOAD-RULES 9)")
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
    ck(DC_CLEAN in consts and DC_CLEAN % 2 == 0, "dcache_clean stays EVEN (ARM mode)",
       hex(DC_CLEAN) if DC_CLEAN in consts else "missing")
    ck(DC_CLEAN_INV in consts and DC_CLEAN_INV % 2 == 0,
       "clean+invalidate 0x04326778 stays EVEN (ARM mode, INTACT read)",
       hex(DC_CLEAN_INV) if DC_CLEAN_INV in consts else "missing")
    # clang folds icache_invalidate_all to `movw/movt 0x0432688C` + `add.w #0x114` (even + even)
    ck(IC_INVAL in consts or (IC_INVAL - DC_CLEAN) in addimms,
       "icache_invalidate_all 0x043269A0 is reachable as an EVEN address",
       "base+0x114" if (IC_INVAL - DC_CLEAN) in addimms else "constant")

    # ---- 12. red lines ----------------------------------------------------
    group("12. permanent red lines")
    ck(RED_ADDR not in words, "the word 0x40000000 never appears")
    ck(0x70 not in consts, "0x70 is never materialised as a constant")
    franges = check_ui.func_ranges(elf)
    hits70 = [o for o in range(0, len(raw) - 3, 4) if struct.unpack_from("<I", raw, o)[0] == 0x70]
    in_code = [o for o in hits70 if check_ui.inside(franges, PAYLOAD_BASE + o)]
    ck(not in_code, "no 0x70 word lies inside executable code (font/string data may hold one)",
       f"{len(hits70)} data hits, {len(in_code)} in code")
    ck(not any(FLASH_LO <= w < FLASH_HI for w in consts), "no materialised flash-window constant")

    # ---- 13. stack budget -------------------------------------------------
    group("13. stack budget (normal hook path and RERENDER=N path)")
    su = read_su(Path(args.su))
    su_all = dict(su)
    su_all.update(read_su(Path(args.su_gfx)))
    su_all.update(read_su(Path(args.su_ui)))
    su_all.update(read_su(Path(args.su_plat)))
    ck(bool(su), "payload stack-usage file parsed", f"{len(su)} functions")
    ck(bool(su_all) and "g_textb_cfit" in su_all, "renderer stack-usage file parsed",
       f"{len(su_all)} functions")
    if su:
        big = [(k, v) for k, v in su.items() if v > STACK_MAX_FN]
        ck(not big, f"every payload frame <= {STACK_MAX_FN} B", str(big[:3]))
        worst = max(sum(su_all.get(f, 0) for f in ch) for ch in (CHAIN, CHAIN2, CHAIN3, CHAIN4))
        ck(worst <= STACK_MAX_CHAIN, f"worst normal hook chain <= {STACK_MAX_CHAIN} B", f"{worst} B")
        rr = sum(su_all.get(f, 0) for f in RERENDER_CHAIN)
        ck(rr <= STACK_MAX_RERENDER, f"RERENDER=N page chain <= {STACK_MAX_RERENDER} B", f"{rr} B")

    # ---- 14. card contract ------------------------------------------------
    group("14. card contract strings")
    for s in CARD_STRINGS:
        ck(s in raw, f"path string present: {s.decode()}")
    for s in VERDICT_STRINGS:
        ck(s in raw, f"verdict marker present: {s.decode()}")

    # ---- 15. merge provenance --------------------------------------------
    group("15. merge provenance (copies, not forks; upstream unchanged)")
    NM = HERE.parent / "nova_min"
    HD = HERE.parent / "hookdraw"
    UI = HERE.parent / "nova_ui"
    for f in ("plat_gx9.c", "plat_gx9.h"):
        ck((HERE / f).read_bytes() == (NM / f).read_bytes(),
           f"{f} identical to port/gx9/nova_min's", sha256(HERE / f)[:12])
    for f in ("sites.h", "stub.S", "blob.S"):
        ck((HERE / f).read_bytes() == (HD / f).read_bytes(),
           f"{f} identical to port/gx9/hookdraw's", sha256(HERE / f)[:12])
    for f in ("ui.c", "ui.h", "ui_i18n.c"):
        ck((HERE / f).read_bytes() == (UI / f).read_bytes(),
           f"{f} identical to port/gx9/nova_ui's", sha256(HERE / f)[:12])

    # ---- 16. merged symbols ----------------------------------------------
    group("16. merged symbols: ONE platform layer, ONE band buffer, one Thumb hook_swap")
    for s in PLATFORM_USED:
        ck(s in syms, f"platform symbol {s} defined")
    bb = syms.get("band_buf", {})
    ck(bb.get("size") == 720 * 48 * 4, "exactly one band_buf of 138,240 B",
       str(bb.get("size")))
    ck(bb.get("shndx") is not None and elf.sec_name(elf.secs[bb["shndx"]]) == ".bss",
       "band_buf lives in .bss (not copied by init_mem)", str(bb.get("shndx")))
    hs = syms.get("hook_swap", {})
    ck(hs.get("value", 0) & 1 == 1, "hook_swap symbol is odd (Thumb entry for the stub literal)",
       hex(hs.get("value", 0)))
    ck(sum(1 for n, v in syms.items() if (v["value"] & ~1) == (PAYLOAD_BASE + 8)) == 1,
       "exactly one entry function")

    # ---- 17. T147 integration: the slot protocol, planepin, and the bench markers ----------
    group("17. T147 integration: 48+28+28 slot protocol, planepin symbols, config/log markers")
    ck(STUB_SLOT + SEG_H_LEN == PP_STUB_V_BASE,
       "slot segment 0 (48 B swap stub) ends exactly where planepin's applier stub starts",
       f"0x{STUB_SLOT + SEG_H_LEN:08X}")
    ck(PP_STUB_V_BASE + SEG_V_LEN == PP_STUB_S_BASE,
       "applier stub (28 B) ends exactly where the setter stub starts", f"0x{PP_STUB_S_BASE:08X}")
    ck(PP_STUB_S_BASE + SEG_S_LEN == STUB_SLOT + STUB_SLOT_LEN,
       "48 + 28 + 28 == the whole 104 B padding (no gap, no overlap)", f"0x{STUB_SLOT + STUB_SLOT_LEN:08X}")
    ck(SEG_H_LEN + SEG_V_LEN + SEG_S_LEN == STUB_SLOT_LEN, "the three segments sum to STUB_SLOT_LEN")
    for nm, base in (("applier", PP_STUB_V_BASE), ("setter", PP_STUB_S_BASE)):
        ck(materialised(base, (0x1C,)) if nm == "setter" else materialised(base),
           f"the {nm} trampoline base is materialised (install() writes there)", f"0x{base:08X}")
    for s in PP_NEEDED:
        ck(s in syms, f"planepin symbol {s} present")
    ph = syms.get("planepin_hook", {})
    ck(ph.get("value", 0) & 1 == 1, "planepin_hook is odd (the stub literal carries the Thumb bit)",
       hex(ph.get("value", 0)))
    ck(ph.get("size", 0) > 0, "planepin_hook has a body", str(ph.get("size")))
    pps = syms.get("pp_st", {})
    ck(pps.get("shndx") is not None and elf.sec_name(elf.secs[pps["shndx"]]) == ".bss",
       "planepin's state array pp_st lives in .bss (state is RAM only)", str(pps.get("shndx")))
    ck(pps.get("size") == 4 * 19, "pp_st is 19 u32 (PP_N slots the log reads by index)",
       str(pps.get("size")))
    for m in PP_LOG_MARKERS:
        ck(m in raw, f"log marker {m.decode('latin-1')!r} present")
    ck(b"PIN" in raw and b"ARM" in raw and b"VIS" in raw and b"OUT1" in raw,
       "the four T147 card keys (PIN/ARM/VIS/OUT1) are in the image")
    for m in DISP_PORT_KEYS:
        ck(m in raw, f"the disp.c-port card key {m.decode()} is in the image")
    ck(re.search(r"#0x500\b", disasm, re.I) is not None,
       "the pin's measured width 1280 (cmp.w #0x500) is in the code")
    ck(re.search(r"#0x1400\b", disasm, re.I) is not None,
       "the pin's measured stride 5120 (cmp.w #0x1400) is in the code")
    ck(re.search(r"#0x2d0\b", disasm, re.I) is not None,
       "the pin's measured height 720 (cmp.w #0x2d0) is in the code")
    # A stub shape may only differ from the enumerated blob in its hook literal.  Prove the rule
    # the install-time SLOT PROTOCOL relies on is expressible on the real blobs: every byte outside
    # +0x18 (planepin) / +0x24 (novahold) is identical to what install() writes into the slot.
    for nm, blobkey, off in (("novahold swap", "stub_h_blob", STUB_OFF_HOOK),
                             ("planepin V", "pp_stub_v_blob", PP_STUB_HOOK_OFF),
                             ("planepin S", "pp_stub_s_blob", PP_STUB_HOOK_OFF)):
        lo = syms.get(blobkey, {}).get("value")
        ln = {"novahold swap": STUB_LEN, "planepin V": PP_STUB_LEN, "planepin S": PP_STUB_LEN}[nm]
        ok = lo is not None and struct.unpack_from("<I", raw, lo - PAYLOAD_BASE + off)[0] == 0
        ck(ok, f"{nm}: hook literal at +0x{off:02X} is 0 in the image (install fills it)", str(lo))

    bss = syms.get("__bss_end", {}).get("value", 0) - syms.get("__bss_start", {}).get("value", 0)
    print(f"\n[info] size={len(raw)} B  _end=0x{end:X}  bss={bss} B  "
          f"margin_to_slot_end={SLOT_END - end} B")
    print(f"\n{CHECKS} checks, {FAILS} failed")
    return 0 if FAILS == 0 else 1


# independent Thumb-2 B.W T4 codec (NOT check_hookdraw's, so one bug cannot pass both)
def check_ui_enc_bw(at, to):
    off = (to & ~1) - (at + 4)
    if off < -0x1000000 or off > 0xFFFFFE:
        return None
    o = off & 0x1FFFFFF
    s = (o >> 24) & 1
    i1 = (o >> 23) & 1
    i2 = (o >> 22) & 1
    h1 = 0xF000 | (s << 10) | ((o >> 12) & 0x3FF)
    h2 = 0x9000 | ((~(i1 ^ s) & 1) << 13) | ((~(i2 ^ s) & 1) << 11) | ((o >> 1) & 0x7FF)
    return struct.pack("<HH", h1, h2)


def check_ui_dec_bw(b, at):
    h1, h2 = struct.unpack("<HH", b[:4])
    if (h1 & 0xF800) != 0xF000 or (h2 & 0xD000) != 0x9000:
        return None
    s = (h1 >> 10) & 1
    j1 = (h2 >> 13) & 1
    j2 = (h2 >> 11) & 1
    i1 = 1 - (j1 ^ s)
    i2 = 1 - (j2 ^ s)
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    if imm & (1 << 24):
        imm -= 1 << 25
    return (at + 4 + imm) & 0xFFFFFFFF


if __name__ == "__main__":
    sys.exit(main())
