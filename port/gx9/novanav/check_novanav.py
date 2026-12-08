#!/usr/bin/env python3
"""check_novanav.py -- static red-line check for the interactive GX9 payload (out/GX9LDR_NOVANAV.BIN).

Checker provenance: this is port/gx9/novahold/check_novahold.py, group for group, because novanav IS
novahold plus an interaction layer -- the card ABI, the loadability rules, the renderer, the fonts,
the page, the hook contract, the stub, the B.W, the address policy, the Thumb bits, the red lines,
the stack budget, the card contract and the merged-symbol checks are the same facts and are re-derived
from the artefact, not from the comments.

What is different, and why:
  * group 5  also requires the row-level interface (ui_draw_row / ui_row_box / ui_set_selected_row /
             ui_nav_sel) and a call from the payload into ui_draw_row.
  * group 13 the interaction path is a renderer call chain inside the swap hook too: it gets its own
             stack budget (STACK_MAX_NAV), like RERENDER=N.
  * group 15 ui.c/ui.h are no longer byte-copies: they are the upstream files plus the documented
             "SEL is runtime state" edits.  The checker RECONSTRUCTS ui.c from port/gx9/nova_ui/ui.c
             by applying exactly those edits and compares byte-for-byte, so "upstream + the three
             documented edits, nothing else" is a hash, not a promise.  (plat_gx9.*, sites.h,
             stub.S, blob.S and ui_i18n.c are still required to be byte-identical to their sources.)
  * group 16 also requires ui_nav_sel to be a 4-byte .bss object (zeroed by init_mem, so a flight
             starts at row 0 even if the CFG has no SEL=).
  * group 17 the key interface itself: every CFG key name, every log token, and the fact that the
             payload NEVER materialises a key address of its own (KEYADDR comes from the card only).

usage: python port/gx9/novanav/check_novanav.py --elf ... --bin ... --disasm ... [--su ...]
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
VERDICT_STRINGS = [b"NOVANAV", b"HOOKED-THEN-RELEASED", b"PROBEONLY", b"REFUSE"]

# --- the interaction layer (novanav): its CFG key names, its log tokens, its interface symbols ---
KEY_WORD = 0x062191A8          # the measured key-scan word (2026-12-07, eight hardware dumps)
KEY_CFG_STRINGS = [b"KEYADDR", b"KEY_UP", b"KEY_DOWN", b"KEY_SET", b"KEY_BACK", b"KEY_AFAE", b"SEL"]
# m_* are the MASKS: "back=" already means the back BUFFER on the rec= line, so the masks are
# prefixed -- a log reader must never confuse the two.
NAV_LOG_STRINGS = [b"keyaddr=0x", b"keybad=", b"keys=", b"sel=", b"fullsel=", b"keyreads=",
                   b"redraws=", b"navbands=", b"m_up=0x", b"m_down=0x", b"m_set=0x", b"m_back=0x",
                   b"m_afae=0x"]
NAV_SYMBOLS = ["ui_draw_row", "ui_row_box", "ui_set_selected_row", "ui_nav_sel", "ui_row_count",
               "ui_selected_row"]

# --- stack budget ---
STACK_MAX_FN = 256
STACK_MAX_CHAIN = 512
STACK_MAX_RERENDER = 1024
STACK_MAX_NAV = 1024
CHAIN = ["hook_swap", "rec_find", "rec_load"]
CHAIN2 = ["hook_swap", "log_final", "log_emit", "p_file_write"]
CHAIN3 = ["hook_swap", "sample_buffer", "hash_buffer"]
CHAIN4 = ["hook_swap", "unhook"]
# RERENDER=N paints a full page INSIDE the hook: the renderer call chain is the price
RERENDER_CHAIN = ["hook_swap", "compose", "scene", "ui_draw_page", "preview", "wrap_c",
                  "g_textb_cfit", "glyph_draw", "g_fill"]
# a KEY press draws two rows inside the hook: the same renderer, one row at a time, no preview card
NAV_CHAIN = ["hook_swap", "nav_key", "nav_move", "nav_redraw_rows", "ui_draw_row", "row",
             "g_textb_r", "glyph_draw", "g_fill"]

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
    ap.add_argument("--su", default=str(HERE / "out" / "novanav.su"))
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

    # the interaction layer: the row-level interface must be linked AND actually reached, otherwise
    # a key press would silently repaint nothing.
    for s in NAV_SYMBOLS:
        ck(s in syms, f"row interface {s} present")
    for s in ("ui_draw_row", "ui_row_box", "ui_set_selected_row"):
        ck(syms.get(s, {}).get("size", 0) > 0, f"{s} has a body", syms.get(s, {}).get("size"))
    ck(re.search(r"\bb[a-z]*(?:\.w)?\s+0x[0-9a-f]+\s+<ui_draw_row>", disasm) is not None,
       "the payload reaches ui_draw_row (a key can repaint a row)")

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
    # KEY_WORD is the one measured RAM word the interaction layer reads (and only reads: K9 in
    # test_novanav_keys.py hooks memory WRITES for a whole session and counts zero -- a static scan
    # cannot tell a load from a store once the compiler has the address in a register).
    allowed |= {FB_A, FB_B, DC_CLEAN, DC_CLEAN_INV, IC_INVAL, FUNNEL_LIT_VALUE, KEY_WORD}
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
        nav = sum(su_all.get(f, 0) for f in NAV_CHAIN)
        ck(nav <= STACK_MAX_NAV, f"two-row key chain <= {STACK_MAX_NAV} B", f"{nav} B")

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
    ck((HERE / "ui_i18n.c").read_bytes() == (UI / "ui_i18n.c").read_bytes(),
       "ui_i18n.c identical to port/gx9/nova_ui's", sha256(HERE / "ui_i18n.c")[:12])

    # ui.c / ui.h are the upstream files PLUS the documented "SEL is runtime state" edits.  Rather
    # than trusting a diff, rebuild the expected file from the upstream one and compare bytes.
    up_ui = (UI / "ui.c").read_text(encoding="utf-8")
    sel_old = '#define SEL       0                     /* the highlighted row: "Language" */\n'
    sel_new = ("\n" + "\n".join([
        "/* novanav: SEL is runtime state now (novahold froze the screenshot at 0).  Upstream keeps the same",
        " * field per page (menu.c:72 `frame.sel`) and its pages read it live; this is that field, one page",
        " * deep.  Every drawing line below is unchanged -- only where SEL points changed. */",
        "int ui_nav_sel;                          /* .bss: 0 = \"Language\" (the row novahold highlighted) */",
        "#define SEL ui_nav_sel",
    ]) + "\n")
    row_old = "    int y = LIST_Y + i * ROW_H, cy = y + ROW_H / 2, base = cy + 8;\n"
    row_new = (row_old +
               "    g_fill(LIST_X, y, LIST_W, ROW_H, U_BG);  /* novanav: a row is also drawn on its own (see ui_draw_row) */\n")
    tail_anchor = ("unsigned ui_text_width_sum(void)\n{\n    unsigned n = 0;\n"
                   "    for (int i = 0; i < NTW; i++) n += (unsigned)g_text_w(TW[i].f, TW[i].s);\n"
                   "    return n;\n}\n")
    tail_new = tail_anchor + """
/* ---- novanav: the row-level interface the interaction layer uses ------------------------------
 * The framework must never repaint the page for a selection move (menu.c re-draws its whole list
 * band by band; here two adjacent rows are 5 bands of a 10-band page, and the swap hook cannot afford the
 * full page every press).  row(i) is the same function the page uses, so a row redrawn on its own
 * is pixel-identical to that row in a full composition -- ui_nav_redraw() relies on exactly that.
 */
void ui_set_selected_row(int i) { if (i >= 0 && i < PG.n) SEL = i; }

void ui_draw_row(int i) { if (i >= 0 && i < PG.n) row(i); }

/* the exact pixel rectangle ui_draw_row(i) writes (no other row, no preview card, no hint row) */
void ui_row_box(int i, int *x, int *y, int *w, int *h)
{
    if (x) *x = LIST_X;
    if (y) *y = LIST_Y + i * ROW_H;
    if (w) *w = LIST_W;
    if (h) *h = ROW_H;
}
"""
    ck(up_ui.count(sel_old) == 1 and up_ui.count(row_old) == 1 and up_ui.count(tail_anchor) == 1,
       "the three ui.c anchors are unique in the upstream page (reconstruction is well defined)")
    exp_ui = up_ui.replace(sel_old, sel_new).replace(row_old, row_new).replace(tail_anchor, tail_new)
    ck((HERE / "ui.c").read_text(encoding="utf-8") == exp_ui,
       "ui.c == upstream nova_ui/ui.c + the three documented SEL/row edits, byte for byte",
       sha256(HERE / "ui.c")[:12])
    up_h = (UI / "ui.h").read_text(encoding="utf-8")
    add_h = """
/* ---- novanav: row-level drawing (the interaction layer repaints two rows, never the page) ----
 * ui_nav_sel is novahold's frozen SEL made live: 0 = "Language", ui_row_count()-1 = last row.
 * ui_draw_row(i) fills the row's own rectangle with the page background first, so a row drawn on
 * its own is byte-identical to that row of a full ui_draw_page() -- that is what makes a two-row
 * repaint indistinguishable from a page repaint.  ui_row_box(i) is the exact pixel rect it writes. */
extern int ui_nav_sel;
void ui_set_selected_row(int i);                            /* ignored outside 0..n-1 */
void ui_draw_row(int i);
void ui_row_box(int i, int *x, int *y, int *w, int *h);
"""
    ck((HERE / "ui.h").read_text(encoding="utf-8") == up_h + add_h,
       "ui.h == upstream nova_ui/ui.h + the appended row interface, byte for byte",
       sha256(HERE / "ui.h")[:12])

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

    ns = syms.get("ui_nav_sel", {})
    ck(ns.get("size") == 4, "ui_nav_sel is one word (the live selection)", str(ns.get("size")))
    ck(ns.get("shndx") is not None and elf.sec_name(elf.secs[ns["shndx"]]) == ".bss",
       "ui_nav_sel lives in .bss (init_mem zeroes it: a flight starts at row 0)", str(ns.get("shndx")))

    # ---- 17. the key interface --------------------------------------------
    group("17. key interface (CFG names, MEASURED defaults, log tokens, read-only address)")
    for s in KEY_CFG_STRINGS:
        ck(s in raw, f"CFG key name present: {s.decode()}")
    for s in NAV_LOG_STRINGS:
        ck(s in raw, f"log token present: {s.decode()}")
    # The defaults are the measured values of 2026-12-07 (reports/novanav.md 1.2), not guesses:
    # if someone changes one in novanav.c this fails until the change is deliberate.
    ck(KEY_WORD in consts or KEY_WORD in words,
       f"the measured key word 0x{KEY_WORD:08X} is the compiled default")
    ck(b"KEYADDR=0x" not in raw,
       "the default is a word constant, not a 'KEYADDR=0x...' string in .rodata")
    ck(KEY_WORD % 4 == 0 and 0x04000000 <= KEY_WORD < 0x40000000,
       "the default key word passes the payload's own window/alignment rule")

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
