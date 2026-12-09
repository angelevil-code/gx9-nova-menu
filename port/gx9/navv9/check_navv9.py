#!/usr/bin/env python3
"""check_navv9.py -- static red-line check for the GX9 navv9 payload (out/GX9LDR_NAVV9.BIN).

navv9 is the MERGE of two siblings that were both built on navv6:
  navv7 = navv6 + SMP code publish + MUTEKEY=2 selective key filter
  navv8 = navv6 + the user-visible UX fixes (preview marks, visible EDIT, page number,
          no fake DISP keycap, toasts, the 86-entry language pack)

This checker is navv8's, group for group, because navv9's UI side IS navv8's byte for byte, plus
navv7's static evidence (group 22).  What changed:

  * group 10's address policy allows navv7's named firmware sites (IRQ_LOCK/IRQ_RESTORE, the
    MUTEKEY=2 site and its five context/record words) -- they are deliberate, not stray pointers.
  * group 15 is navv9's provenance: navv9/navanav.c == navv7/navanav.c + navv8's ten navanav hunks,
    byte for byte; navv9/ui.c and navv9/ui.h == navv8's (text; navv9 stores LF, navv8 stored CRLF);
    the page model / language pack / hint texts == navv8's; every file navv9 did not touch is
    byte-identical to navv7's or navv6's.
  * group 22 is new: navv7's two improvements re-derived from THIS artefact and from the firmware
    image the build used -- the 19 ARM instruction words of gx9_icache_sync_smp, the ACTLR read,
    the SMP door and its callers, the MUTEKEY=2 site/thunk/handler and the BL decode.

usage: python port/gx9/navv9/check_navv9.py --elf out/navv9.elf --bin out/navv9.bin \
           --disasm out/navanav.disasm.txt --img out/gx9_dec/03_program.bin
exit 0 = every check passed. Any FAIL is fatal: do not copy the BIN to a card.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
import sys
import zlib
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
                b"Accent colour", b"Chinese",
                b"Read-only. This build's pack carries Chinese (Simplified) only",
                b"Lumix S9", b"Lumix yellow", b"Leica red", b"Teal", b"Mono",
                b"Soft keys at the bottom of the S9 menu",
                b"NOVA", b"Fn2", b"SET", b"^v", b"<>",
                # navv9 M2/H3: the per-mode hint words.  These two sets are what makes "which mode
                # am I in?" answerable on screen, so their presence is the text half of that fix.
                b"Select", b"Page", b"Change", b"Exit",
                b"Value", b"Confirm", b"Cancel",
                # navv9 L1: the hint-row toasts.
                b"First row", b"Last row", b"First page", b"Last page", b"List wraps",
                b"Read-only row"]
# navv9 M1/M3: strings that must NOT be in the image any more.  "21:07" was a hard-coded clock in
# the slot the camera uses for its own time; "DISP"/"Peek" was a keycap for a key nav_key() does not
# decode.  Their ABSENCE is the assertion -- presence here is the regression.
GONE_STRINGS = [b"21:07", b"DISP", b"Peek"]
# navv6 CHANGE 2: the 20 upstream language names are no longer a menu value list.  If one of them
# reappears in the image, the dead list is back (or a string leaked in from somewhere else).
LANG_NAMES_GONE = [b"Auto (camera)", b"English", b"Italian", b"German", b"French", b"Spanish",
                   b"Portuguese", b"Dutch", b"Swedish", b"Danish", b"Norwegian", b"Finnish",
                   b"Polish", b"Czech", b"Hungarian", b"Romanian", b"Turkish", b"Russian",
                   b"Ukrainian", b"Greek"]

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
KEY_CFG_STRINGS = [b"KEYADDR", b"KEY_UP", b"KEY_DOWN", b"KEY_SET", b"KEY_BACK", b"KEY_AFAE", b"SEL",
                   b"VAL0", b"VAL1", b"VAL2", b"VAL3"]          # the last four: navanav EDIT
# m_* are the MASKS: "back=" already means the back BUFFER on the rec= line, so the masks are
# prefixed -- a log reader must never confuse the two.
NAV_LOG_STRINGS = [b"keyaddr=0x", b"keybad=", b"keys=", b"sel=", b"fullsel=", b"keyreads=",
                   b"redraws=", b"navbands=", b"m_up=0x", b"m_down=0x", b"m_set=0x", b"m_back=0x",
                   b"m_afae=0x",
                   # navanav EDIT: the live mode, the value index, and what editing cost
                   b"mode=", b"val=", b"edits=", b"editbands=", b"fullval="]
NAV_SYMBOLS = ["ui_draw_row", "ui_row_box", "ui_set_selected_row", "ui_nav_sel", "ui_row_count",
               "ui_selected_row"]
# navanav EDIT: the value interface, the live mode and the four values
EDIT_SYMBOLS = ["ui_value_count", "ui_value_get", "ui_value_set", "ui_draw_preview", "ui_preview_box"]
EDIT_STATE = ["nav_mode", "nav_edit_row", "nav_edits", "nav_fullval"]
EDIT_VALUES = ["v_lang", "v_style", "v_guide", "v_accent"]
EDIT_DEFAULTS = [0, 0, 1, 0]           # navv6: Language row read-only (its one value = 0), NOVA, ON, yellow
VARIANTS = [b"NOVANAV-EDIT", b"mode="]

# --- navv3 A: the page model (port/gx9/navlib/nav_pages.c:151-165) ---------------------------
PAGE_SYMBOLS = ["ui_init", "ui_page_count", "ui_page_index", "ui_page_next", "ui_page_prev",
                "ui_set_page", "ui_accent_index"]
# the eight calls ui.c actually drives the model with (nav_page_get / nav_page_value_index are
# additive helpers that --gc-sections drops because nothing needs them -- requiring a symbol that is
# correctly unreferenced would be a check on the linker, not on the payload)
NAV_PAGE_SYMBOLS = ["nav_page_count", "nav_page_title", "nav_page_rows", "nav_page_row_label",
                    "nav_page_row_choices", "nav_page_row_value", "nav_page_row_help",
                    "nav_page_row_current"]
PAGE_CFG_STRINGS = [b"KEY_PREV", b"KEY_NEXT", b"PAGE"]
PAGE_LOG_STRINGS = [b"page=", b"pages=", b"pagesw=", b"pageblocked=", b"fullpage=", b"scrolls=",
                    b"m_prev=0x", b"m_next=0x"]
# pages 1..5: titles (nav_pages_v4.c) and row labels.  Every one of them lives in nav_pages_v4.c
# only, so finding them in the image proves the model is linked, not copied.
PAGE_STRINGS_V3 = [b"Image Quality", b"Aspect Ratio", b"Picture Quality", b"i.Dynamic Range",
                   b"Long Shtr NR", b"Texture (video / live)",
                   b"Exposure Mode", b"Metering Mode", b"Shutter Type", b"Bracketing",
                   b"Focus Mode", b"AF/AE Lock", b"Focus/Shutter Priority", b"Pinpoint AF Setting"]
PAGE_STRINGS_V4 = [b"Video", b"Overlays",
                   b"Remove 29:59 limit", b"Hidden quality", b"4K bitrate (experimental)",
                   b"Open gate", b"4K 24p", b"Ultraviolet", b"Synchro Scan",
                   b"Auto level control off", b"Frame guide", b"Outside the frame", b"Safe area"]
# the CJK keys that must carry a translation for the new pages (the exact en.txt lines)
CJK_KEYS_V4 = [b"Video", b"Overlays", b"Remove 29:59 limit", b"Hidden quality",
               b"4K bitrate (experimental)", b"Open gate", b"4K 24p", b"Ultraviolet",
               b"Synchro Scan", b"Auto level control off", b"Frame guide", b"Outside the frame",
               b"Safe area"]
# navv6: pages 6 Looks / 7 Operation / 8 Audio and the four rows added to pages 1..3.  Every string
# below appears in nav_pages_v8.c only, so its presence in the image proves the model is linked.
PAGE_STRINGS_V6 = [b"Looks", b"Operation", b"Audio",
                   b"Vignetting Comp.", b"Exposure comp. in M",
                   b"AF/AE Lock Hold", b"AF+MF",
                   b"Cinelike D / V in Photo Style", b"L.Monochrome D in Photo Style",
                   b"Grain (photos)", b"Grain type", b"Film WB", b"Look colour",
                   b"Apply instantly",
                   b"Q.MENU Settings", b"Touch Scroll", b"Video Button", b"Menu Guide",
                   b"Constant Preview",
                   b"Sound Rec Level Disp.", b"Wind Noise Canceller", b"Wind Cut"]
# the same labels must have a Chinese line in zh.txt.  Four of them are camera-menu strings that
# NOVA's en.txt never needed; navv6 passes them through lang_extra_v8.txt (mklang_v8.py), so the
# catalogue for this build is en.txt + lang_extra_v8.txt.
CJK_KEYS_V6 = PAGE_STRINGS_V6
# navv9's own English source strings.  Every one is drawn by ui.c/navanav.c/nav_pages_v8.c and every
# one must therefore be in the build's catalogue (en.txt or lang_extra_v8.txt) AND have a Chinese
# line in lang_zh_v8.txt -- otherwise a Chinese menu shows an English word, which is exactly the
# "中英混排" complaint (review M6) this release fixes.
CJK_KEYS_V8 = [b"Page", b"Exit", b"Value", b"Confirm",
               b"First row", b"Last row", b"First page", b"Last page",
               b"List wraps", b"Read-only row",
               b"Preview only: does not change the camera",
               b"Select", b"Change", b"Cancel"]          # the three that en.txt already had
LANG_EXTRA = ["AF+MF", "Touch Scroll", "Video Button", "Menu Guide", "Chinese",
              "Read-only. This build's pack carries Chinese (Simplified) only; another language "
              "needs its own NOVALANG.BIN block",
              "Preview only: does not change the camera",
              "Page", "Exit", "Value", "Confirm",
              "First row", "Last row", "First page", "Last page", "List wraps", "Read-only row"]

# --- navv6 language pack: the block ceiling and the exact files that own it --------------------
I18N_PACK_SHARED = "i18n_pack.c"          # port/gx9/nova_ui/i18n_pack.c (unchanged input)
LANG_MAX_SHARED = 64 * 1024
LANG_MAX_V6 = 128 * 1024
# the pack navv6 ships (build_navv9.sh pins the sha256 after generating it; group 19 re-checks the
# block bound from the file itself when --pack is given)
PACK_NAME = "NOVALANG.BIN"
# The shared Chinese catalogue is an INPUT of the protected navv5 build (build_navv5.sh:182 pins the
# pack it generates from it).  navv6 must NOT append to it; its own lines live in lang_zh_v8.txt and
# mklang_v8.py merges them at pack time.  These two hashes pin that arrangement.
ZH_TXT_SHA = "48afc87e7b099d240b2d2d379501e237ed9c9224909569c2fd20f4294386bc8b"
ZH_TXT_LINES = 136
EN_TXT_SHA = "d65e843d7ea5446c3cb9fa9e14ea6c9124a66eff31dc254f13ceea93a016e711"
# navv4's new store wrapper must include the base module, not fork it.  This is the sha256 of
# port/gx9/navlib/nav_store.c, i.e. the exact bytes nav_store_v4.c pulls in.
NAV_STORE_C_SHA = "16c274304407fbbcf74cabfdab81aa9277c033e380381b9936af4a5cf01c9d37"
# pages.c:254-255 acc[] = {RGB(255,196,0), RGB(226,36,44), RGB(40,200,190), RGB(236,236,240)};
# RGB() adds alpha 0xFF, i.e. 0xAARRGGBB: these four words must be in the .data image.
ACCENT_WORDS = [0xFFFFC400, 0xFFE2242C, 0xFF28C8BE, 0xFFECECF0]

# --- navv4 OSDOFF: the camera OSD-plane switch -----------------------------------------------
# 0x0407F9AA is the visibility applier, 0x0406C2B2 the firmware builder that hands it the 11-word
# record, 0x05EE5DE4+0x1CC the shadow word whose bit0 is the OSD plane enable.  The 28-byte
# trampoline lives at 0x03E9F0C8, right after NOVAHOLD's 48-byte swap stub.
OSD_APPLIER = 0x0407F9AA
OSD_APPLIER_ORIG = 0xB0CEB510
OSD_BUILDER = 0x0406C2B2
OSD_SHADOW = 0x05EE5DE4
OSD_STUBV = 0x03E9F0C8
OSD_STUBV_LEN = 28
OSD_STUBV_HOOK = 0x18
OSD_CFG_STRINGS = [b"OSDOFF"]
OSD_LOG_STRINGS = [b"osdreq=", b"osdoff=", b"osdarm=", b"osdst=", b"osd0=0x"]
OSD_SYMBOLS = ["osd_off_install", "osd_off_disarm", "osd_vis_filter", "osd_off_shadow",
               "osd_off_armed", "osd_off_slot_matches"]

# --- navv5 MUTEKEY: the key-publisher mute ------------------------------------------------------
# One 4-byte function entry: 0x041B4EE4 `push {r4,r5,lr}; sub sp,#0x14` -> `movs r0,#1; bx lr`.
# The caller (0x041B5CA0) branches on the result, so returning 1 takes its SUCCESS arm and the
# firmware clears its own busy latch 0x05ECAC8C; 0 would take the rollback arm.  Everything below is
# [O]: out/swallow-study/verify_sites.py K1/K4/K5, re-derived by navv5/verify_mutekey_site.py.
MUTE_SITE = 0x041B4EE4
MUTE_ORIG = 0xB085B530
MUTE_PATCH = 0x47702001
MUTE_PREV = 0x041B4EE2
MUTE_PREV_HW = 0xBDF8
MUTE_NEXT = 0x041B4EE8
MUTE_NEXT_W = 0x24004605
MUTE_NEXT2 = 0x041B4EEC
MUTE_NEXT2_W = 0x20062201
MUTE_TAIL = 0x041B4F16
MUTE_TAIL_W = 0xFEEDF065
MUTE_CALLER = 0x041B5CA0
MUTE_CALLER_W = 0xF920F7FF
MUTE_CALLER_CBZ = 0x041B5CA4
MUTE_CALLER_CBZ_HW = 0xB118
MUTE_CFG_STRINGS = [b"MUTEKEY"]
MUTE_LOG_STRINGS = [b"mutereq=", b"mute=", b"mutest=0x", b"muteq=", b"mutel="]
MUTE_SYMBOLS = ["mute_key_install", "mute_key_release", "mute_key_installed",
                "mute_key_original", "mute_key_readback_ok", "mute_key_released_ok"]
# the release runs INSIDE hook_swap; the install runs inside entry()
MUTE_RELEASE_CHAIN = ["hook_swap", "mute_key_release", "put_site"]
MUTE_INSTALL_CHAIN = ["entry", "mute_key_install", "put_site"]


# --- navv7 IMPROVEMENT 1: the firmware entries and the exact ARM encodings ----------------------
IRQ_LOCK = 0x04326468
IRQ_RESTORE = 0x041B1C30
SYNC_WORDS = [
    0xE3C0201F, 0xE0801001, 0xE281101F, 0xE3C1101F, 0xF57FF04F, 0xE1520001, 0x2A000002,
    0xEE072F3A, 0xE2822020, 0xEAFFFFFA, 0xF57FF04F, 0xE3B00000, 0xEE070F11, 0xEE070F15,
    0xEE070FD1, 0xEE070FD5, 0xF57FF04F, 0xF57FF06F, 0xE12FFF1E,
]
ACTLR_WORDS = [0xEE110F30, 0xE12FFF1E]        # mrc p15,0,r0,c1,c0,1 ; bx lr

# --- navv7 IMPROVEMENT 2: the selective filter's constants -------------------------------------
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
IMG_BASE = 0x03E80000           # out/gx9_dec/03_program.bin is loaded here

# --- stack budget ---
STACK_MAX_FN = 256
STACK_MAX_CHAIN = 512
STACK_MAX_RERENDER = 1024
STACK_MAX_NAV = 1024
STACK_MAX_EDIT = 1024
STACK_MAX_PAGE = 1024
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
# an EDIT step draws the row AND the preview card inside the hook -- the card's wrap_c chain is the
# deep one (the card's help text), so it is budgeted on its own
EDIT_CHAIN = ["hook_swap", "nav_key", "nav_step", "nav_edit_step", "nav_redraw_edit",
              "ui_draw_preview", "preview", "wrap_c", "g_textb_cfit", "glyph_draw", "g_fill"]
# a page flip (KEY_PREV/KEY_NEXT) composes the WHOLE page inside the hook; the deepest renderer
# path is the same wrap_c chain the RERENDER path already budgets, plus ui_page_next
PAGE_CHAIN = ["hook_swap", "nav_key", "nav_page_step", "ui_page_next", "ui_set_page", "page_build"]
# OSDOFF's release path replays the saved record and restores the applier INSIDE the swap hook
OSD_CHAIN = ["hook_swap", "osd_off_disarm"]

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


def code_only(text: str) -> str:
    """The text with /* ... */ and // ... removed.

    Source-level assertions must not be satisfied (or broken) by PROSE.  navv9's files quote the very
    strings they removed -- ui.c says 'the literal "21:07"' in the comment that explains the fix --
    so a plain `in` test on the file would report the opposite of the truth."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//[^\n]*", " ", text)
    return text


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


def patch_files(text: str):
    """{target_path: [(old_start_line, [(tag, line), ...]), ...]} out of a multi-file unified diff.

    The target path is the `+++` line (git-style prefixes allowed).  Hunks are consumed by the
    line counts the @@ header declares, so a removed source line that happens to start with "---"
    cannot be mistaken for the next file's header (and vice versa).  navv3's v3-edits.patch touches
    three files, so the v2 single-file `patch_hunks()` below is kept for the older hops."""
    files: dict[str, list] = {}
    cur = None
    target = None
    for line in text.split("\n"):
        if line.startswith("--- ") and cur is None:
            continue                                  # old-file header: the target comes on +++
        if line.startswith("+++ "):
            target = line[4:].strip().split("\t")[0].strip()
            files.setdefault(target, [])
            cur = None
            continue
        if line.startswith("@@"):
            if target is None:
                raise ValueError("hunk before any +++ header: " + line)
            m = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
            if not m:
                raise ValueError("bad hunk header: " + line)
            cur = [int(m.group(1)), [],
                   int(m.group(2)) if m.group(2) is not None else 1,
                   int(m.group(4)) if m.group(4) is not None else 1]
            files[target].append(cur)
            continue
        if cur is None:
            continue
        if line[:1] in (" ", "-", "+"):
            cur[1].append((line[0], line[1:]))
            if line[0] in (" ", "-"):
                cur[2] -= 1
            if line[0] in (" ", "+"):
                cur[3] -= 1
            if cur[2] <= 0 and cur[3] <= 0:
                cur = None
    return {k: [(h[0], h[1]) for h in v] for k, v in files.items()}


def patch_hunks(text: str):
    """[(old_start_line, [(tag, line), ...]), ...] out of a single-file unified diff."""
    hunks = []
    cur = None
    for line in text.split("\n"):
        if line.startswith("@@"):
            m = re.match(r"^@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@", line)
            if not m:
                raise ValueError("bad hunk header: " + line)
            cur = (int(m.group(1)), [])
            hunks.append(cur)
        elif cur is not None and line[:1] in (" ", "-", "+"):
            cur[1].append((line[0], line[1:]))
    return hunks


def _hunk_fits(out, start: int, lines) -> bool:
    i = start
    for tag, txt in lines:
        if tag in (" ", "-"):
            if i >= len(out) or out[i] != txt:
                return False
            i += 1
    return True


def apply_hunks(base: str, hunks) -> str:
    """Apply the hunks to `base`; every context/removal line must match exactly (no fuzz).

    A hunk whose recorded line number has drifted is re-anchored by searching for its exact
    context, nearest offset first -- the same offset handling `patch` did for navv8's own build
    (navv7 inserts 23..69 lines before navv8's hunks, so their `@@` numbers are stale on purpose).
    Hunks are applied back to front so earlier hunk positions stay valid."""
    out = base.split("\n")
    for start_line, lines in sorted(hunks, key=lambda h: -h[0]):
        start = start_line - 1
        if not _hunk_fits(out, start, lines):
            found = None
            for d in range(1, len(out) + 1):
                for cand in (start + d, start - d):
                    if 0 <= cand < len(out) and _hunk_fits(out, cand, lines):
                        found = cand
                        break
                if found is not None:
                    break
            if found is None:
                i = start
                for tag, txt in lines:
                    if tag in (" ", "-"):
                        got = out[i] if i < len(out) else "<eof>"
                        if got != txt:
                            raise ValueError(f"line {i + 1}: {got!r} != {txt!r}")
                        i += 1
                raise ValueError("hunk context not found")
            start = found
        i = start
        for tag, txt in lines:
            if tag in (" ", "-"):
                i += 1
        new = [txt for tag, txt in lines if tag in (" ", "+")]
        out[start:i] = new
    return "\n".join(out)


def first_line_diff(a: str, b: str) -> str:
    if a == b:
        return "identical"
    al, bl = a.split("\n"), b.split("\n")
    for i in range(min(len(al), len(bl))):
        if al[i] != bl[i]:
            return f"first difference at line {i + 1}: {al[i][:70]!r} != {bl[i][:70]!r}"
    return f"line count differs: {len(al)} vs {len(bl)}"


def sym_bytes(elf, sym: dict, n: int):
    """the n initial bytes of a symbol (its section's file content at the symbol's address).

    A .bss object (SHT_NOBITS) has no file image: its initial value IS zero, which is what the
    loader writes, so those n bytes are reported as zeros."""
    for sec in elf.secs:
        if sec["addr"] and sec["addr"] <= sym["value"] < sec["addr"] + sec["size"]:
            if sec["type"] == 8:                     # SHT_NOBITS (.bss)
                return b"\0" * n
            off = sec["offset"] + (sym["value"] - sec["addr"])
            return elf.b[off:off + n]
    return None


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
    return [struct.unpack_from("<I", elf.b, off + 4 * i)[0] for i in range(sym["size"] // 4)]


def func_bytes(elf, sym) -> bytes:
    off = elf.vma_to_offset(sym["value"] & ~1)
    if off is None:
        return b""
    return elf.b[off:off + sym["size"]]


def dec_bl(word: int, at: int):
    """Thumb-2 BL/B.W T4 target (the same decoder mute_key2.c uses)"""
    h1, h2 = word & 0xFFFF, (word >> 16) & 0xFFFF
    if (h1 >> 11) != 0x1E or (h2 >> 14) not in (2, 3):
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
    """every 32-bit value the REAL code in [lo,hi) builds with movw/movt (or a small immediate)"""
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
    ap.add_argument("--disasm", required=True)
    ap.add_argument("--readelf", default=str(HERE / "out" / "navanav.readelf.txt"))
    ap.add_argument("--su", default=str(HERE / "out" / "navanav.su"))
    ap.add_argument("--su-gfx", default=str(HERE / "out" / "gfx.su"))
    ap.add_argument("--su-ui", default=str(HERE / "out" / "ui.su"))
    ap.add_argument("--su-plat", default=str(HERE / "out" / "plat_gx9.su"))
    ap.add_argument("--su-pages", default=str(HERE / "out" / "nav_pages_v8.su"))
    ap.add_argument("--su-osd", default=str(HERE / "out" / "osd_off.su"))
    ap.add_argument("--su-mute", default=str(HERE / "out" / "mute_key.su"))
    ap.add_argument("--pack", default=str(HERE / "out" / PACK_NAME))
    ap.add_argument("--sdk", default=str(ROOT / "port" / "gx9" / "sdk" / "gx9.h"))
    ap.add_argument("--img", default=str(ROOT / "out" / "gx9_dec" / "03_program.bin"))
    ap.add_argument("--pb1", default=str(ROOT / "out" / "gx9_dec" / "05_postboot1.bin"))
    ap.add_argument("--addrmap", default=str(ROOT / "out" / "gx9_port" / "gx9_addrmap_final.tsv"))
    ap.add_argument("--sealed", default=str(HERE / "out" / "navv9.sealed.bin"),
                    help="the SEALED artefact the build appends the GX9S trailer to")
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

    # the EDIT layer: the value interface and the preview call must be linked AND actually reached,
    # otherwise SET would enter a mode whose keys change nothing on screen.
    for s in EDIT_SYMBOLS:
        ck(s in syms, f"value interface {s} present")
    for s in ("ui_value_count", "ui_value_get", "ui_value_set", "ui_draw_preview", "ui_preview_box"):
        ck(syms.get(s, {}).get("size", 0) > 0, f"{s} has a body", syms.get(s, {}).get("size"))
    ck(re.search(r"\bb[a-z]*(?:\.w)?\s+0x[0-9a-f]+\s+<ui_draw_preview>", disasm) is not None,
       "the payload reaches ui_draw_preview (a value step repaints the card)")
    ck(re.search(r"\bb[a-z]*(?:\.w)?\s+0x[0-9a-f]+\s+<ui_value_set>", disasm) is not None,
       "the payload reaches ui_value_set (a key can change a value)")
    ck(re.search(r"\bb[a-z]*(?:\.w)?\s+0x[0-9a-f]+\s+<ui_value_count>", disasm) is not None,
       "the payload reaches ui_value_count (the wrap uses the row's list length)")

    # navv3 A: the page model.  ui.c must be DRIVEN by nav_pages.c, not merely link it: the page
    # code calls nav_page_title/rows/row_label/row_choices/row_value/row_help, and the payload calls
    # ui_page_next/ui_page_prev (otherwise a configured page key would flip nothing).
    for sname in PAGE_SYMBOLS:
        ck(sname in syms, f"page interface {sname} present")
    for sname in ("ui_page_count", "ui_page_index", "ui_page_next", "ui_page_prev", "ui_set_page",
                  "ui_accent_index", "ui_init"):
        ck(syms.get(sname, {}).get("size", 0) > 0, f"{sname} has a body",
           syms.get(sname, {}).get("size"))
    for sname in NAV_PAGE_SYMBOLS:
        ck(sname in syms and syms[sname]["size"] > 0, f"navlib page-model call {sname} linked")
    for target, what in (("ui_page_next", "the payload reaches ui_page_next (KEY_NEXT flips)"),
                         ("ui_page_prev", "the payload reaches ui_page_prev (KEY_PREV flips)"),
                         ("nav_page_title", "the page code reaches nav_page_title"),
                         ("nav_page_row_label", "the page code reaches nav_page_row_label"),
                         ("nav_page_row_help", "the page code reaches nav_page_row_help"),
                         ("nav_page_row_value", "the page code reaches nav_page_row_value")):
        ck(re.search(r"\bb[a-z]*(?:\.w)?\s+0x[0-9a-f]+\s+<%s>" % target, disasm) is not None, what)

    # navv4 OSDOFF: the filter, its install/disarm paths and the embedded visibility trampoline
    for sname in OSD_SYMBOLS:
        ck(sname in syms and syms[sname]["size"] > 0, f"OSDOFF symbol {sname} present")
    # the filter is not BRANCHED to: osd_off_install materialises (osd_vis_filter|1) into the
    # trampoline literal, which the stub loads with ldr/blx.  The constant check lives in group 7
    # where the materialised-constant scanner result is available.
    sv = syms.get("stubv_blob", {})
    sve = syms.get("stubv_blob_end", {})
    ck(sv.get("value") is not None and sve.get("value") is not None and
       sve["value"] - sv["value"] == OSD_STUBV_LEN,
       "stubv_blob is exactly 28 B", str((sve.get("value") or 0) - (sv.get("value") or 0)))
    for target in ("osd_off_install", "osd_off_disarm"):
        ck(re.search(r"\bb[a-z]*(?:\.w)?\s+0x[0-9a-f]+\s+<%s>" % target, disasm) is not None,
           f"the payload reaches {target}")

    # ---- 6. page text -----------------------------------------------------
    group("6. the page really draws the Interface text (not a colour test)")
    missing = [s for s in PAGE_STRINGS if s not in raw]
    ck(not missing, "every page string is in the image",
       "missing " + ", ".join(s.decode("latin-1") for s in missing) if missing else
       f"{len(PAGE_STRINGS)} strings")
    # navv9 M1/M3: the fake clock and the fake keycap are GONE, not merely unused.
    still = [s for s in GONE_STRINGS if s in raw]
    ck(not still, "the fake clock and the DISP/Peek keycap are absent from the image",
       ", ".join(s.decode("latin-1") for s in still) if still else "0 of 3 present")
    ck(b"Preview only: does not change the camera" in raw,
       "the preview help text is in the image (navv9 H1: pages 1..8 say they are previews)")
    # navv3 A: the three new pages' titles and row labels.  ui.c no longer holds a copy of the menu
    # text -- it fetches it from nav_pages.c -- so these strings can only be here through the model.
    missing = [s for s in PAGE_STRINGS_V3 if s not in raw]
    ck(not missing, "the navv3 pages' titles and row labels are in the image (from the page model)",
       "missing " + ", ".join(s.decode("latin-1") for s in missing) if missing else
       f"{len(PAGE_STRINGS_V3)} strings")
    # navv4: pages 4 Video and 5 Overlays.  Only nav_pages_v4.c can put these in the image.
    missing = [s for s in PAGE_STRINGS_V4 if s not in raw]
    ck(not missing, "the navv4 pages' titles and row labels are in the image",
       "missing " + ", ".join(s.decode("latin-1") for s in missing) if missing else
       f"{len(PAGE_STRINGS_V4)} strings")
    # navv6: the new pages' titles and row labels.  Only nav_pages_v8.c can put these in the image.
    missing = [s for s in PAGE_STRINGS_V6 if s not in raw]
    ck(not missing, "the navv6 pages' titles and row labels are in the image",
       "missing " + ", ".join(s.decode("latin-1") for s in missing) if missing else
       f"{len(PAGE_STRINGS_V6)} strings")
    # navv6 CHANGE 2: the read-only Language row replaced navv5's 20-name list; none of those names
    # may be left in the image (the help text mentions none of them).
    still = [s for s in LANG_NAMES_GONE if s in raw]
    ck(not still, "the dead 20-language list is GONE from the image",
       ", ".join(s.decode() for s in still) if still else "0 of 20 present")
    # ... and the Chinese side: every new English key is in THIS build's catalogue (en.txt +
    # lang_extra_v8.txt) and has a translation appended to zh.txt.
    en = set((ROOT / "port" / "gx9" / "cjk" / "lang" / "en.txt").read_text(
        encoding="utf-8").splitlines())
    extra = set((HERE / "lang_extra_v8.txt").read_text(encoding="utf-8").splitlines())
    zh_shared = ROOT / "port" / "gx9" / "cjk" / "lang" / "zh.txt"
    zht = zh_shared.read_text(encoding="utf-8") + "\n" + (HERE / "lang_zh_v8.txt").read_text(
        encoding="utf-8")
    for raw_key in CJK_KEYS_V4 + CJK_KEYS_V6 + CJK_KEYS_V8:
        key = raw_key.decode("latin-1")
        ck(key in en or key in extra, f"CJK: {key!r} is in the build's English catalogue")
        ck(re.search(r"(?m)^" + re.escape(key) + r"\n= .+$", zht) is not None,
           f"CJK: {key!r} has a translation in zh.txt + lang_zh_v8.txt")
    # the shared catalogue is exactly what the protected navv5 build consumed: navv6 adds its lines
    # in lang_zh_v8.txt, never by editing this file
    ck(sha256(zh_shared) == ZH_TXT_SHA,
       "port/gx9/cjk/lang/zh.txt is byte-identical to what navv5's build pinned", sha256(zh_shared)[:12])
    ck(len(zh_shared.read_text(encoding="utf-8").splitlines()) == ZH_TXT_LINES,
       "the shared zh.txt still has its 136 lines (no append, no edit)", str(ZH_TXT_LINES))
    ck(sha256(ROOT / "port" / "gx9" / "cjk" / "lang" / "en.txt") == EN_TXT_SHA,
       "the shared en.txt is untouched", EN_TXT_SHA[:12])
    ck((HERE / "lang_zh_v8.txt").exists(), "navv6's own Chinese catalogue exists")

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
    # navv4 OSDOFF: the filter is not branched to; install() materialises (osd_vis_filter|1) into
    # the trampoline literal.  That constant must be in the image.
    osd_hook = syms.get("osd_vis_filter", {}).get("value", 0) | 1
    ck(osd_hook > PAYLOAD_BASE and (osd_hook in consts or osd_hook in words),
       "osd_off_install materialises osd_vis_filter|1 for the trampoline literal", hex(osd_hook))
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

    # navv4 OSDOFF: the visibility trampoline is assembled at its final address, so the replay tail
    # (B.W to 0x0407F9AE) is a FIXED byte pair.  The hook literal must still be 0.
    if sv.get("value") is not None and sve.get("value") is not None:
        vb = raw[sv["value"] - PAYLOAD_BASE: sve["value"] - PAYLOAD_BASE]
        ck(len(vb) == OSD_STUBV_LEN, "visibility trampoline is 28 B", str(len(vb)))
        ck(struct.unpack_from("<I", vb, OSD_STUBV_HOOK)[0] == 0,
           "visibility trampoline hook literal is 0 (filled at run time)")
        ck(vb[:4] == bytes.fromhex("2de90f50"),
           "visibility trampoline starts with push.w {r0-r3,r12,lr}", vb[:4].hex())
        ck(vb[0x12:0x16] == bytes.fromhex("e0f168bc"),
           "replay tail is b.w 0x0407F9AE at 0x03E9F0DA", vb[0x12:0x16].hex())
        # encode independently and require the same four bytes
        ck(check_ui_enc_bw(OSD_STUBV + 0x12, OSD_APPLIER + 4) == vb[0x12:0x16],
           "an independent B.W encoder agrees with the assembled replay tail")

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
    # navv4 OSDOFF: the applier/builder are firmware code the hook must name, and 0x05EE5DE4 is the
    # display shadow block whose +0x1CC bit0 the install verifies.  All three are read modulo the
    # one v[8] write the applier's own leaf performs (we never store to the shadow directly).
    allowed |= {OSD_APPLIER, OSD_BUILDER, OSD_SHADOW}
    allowed |= {0x0406C278, 0x0406C6D6}          # lock 13, already PROBE_SITES names
    # navv5 MUTEKEY: the site it overwrites and the five neighbours it verifies before writing.  They
    # are firmware CODE addresses (the program segment), named once each and never called -- the
    # store goes through p_poke8 and the loads through p_peek*, both own functions.
    allowed |= {MUTE_SITE, MUTE_PREV, MUTE_NEXT, MUTE_NEXT2, MUTE_TAIL, MUTE_CALLER,
                MUTE_CALLER_CBZ}
    # navv7: the SMP door's two firmware entries (ARM mode, called through a Thumb trampoline) and
    # the MUTEKEY=2 site, its context words, the record literal and the thunk's instruction word.
    allowed |= {IRQ_LOCK, IRQ_RESTORE, MUTE2_SITE, MUTE2_PREV, MUTE2_NEXT, MUTE2_NEXT2,
                MUTE2_CALLEE, MUTE2_RECORD, MUTE2_RECLIT, MUTE2_THUNK, MUTE2_THUNK_INSN,
                MUTE2_NEXT_W, MUTE2_PREV_W, MUTE2_ORIG}
    # the compiler folds OSD_SHADOW+{0x120,0x190,0x1cc} into single addresses; they are the three
    # shadow words install() reads (UI source, UI mode, OSD enable)
    allowed |= {OSD_SHADOW + 0x120, OSD_SHADOW + 0x190, OSD_SHADOW + 0x1CC}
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
    # 0x444C5847 is the ASCII bytes "GXLD" (the header magic payload_verify.c compares against),
    # not a flash address; every OTHER word in the window would be one.
    GXLD_MAGIC_W = 0x444C5847
    flashish = [w for w in consts if FLASH_LO <= w < FLASH_HI and w != GXLD_MAGIC_W]
    ck(not flashish, "no materialised flash-window constant (the GXLD magic excluded)",
       ", ".join("0x%08X" % w for w in flashish[:4]))
    ck(GXLD_MAGIC_W in consts, "the GXLD magic is the one exception and it IS materialised")
    # navv3 B: pages.c:254-255's four accents, as the 0xAARRGGBB words the renderer blends with.
    # They live in ui.c's ACC_RGB[] .data table, so the word set -- not the constant scanner -- is
    # where they show up.
    miss_acc = [w for w in ACCENT_WORDS if w not in words]
    ck(not miss_acc, "the four pages.c:254 accents are materialised (Lumix yellow/Leica red/Teal/Mono)",
       ", ".join("0x%08X" % w for w in miss_acc) if miss_acc else
       ", ".join("0x%08X" % w for w in ACCENT_WORDS))

    # ---- 13. stack budget -------------------------------------------------
    group("13. stack budget (normal hook path and RERENDER=N path)")
    su = read_su(Path(args.su))
    su_all = dict(su)
    su_all.update(read_su(Path(args.su_gfx)))
    su_all.update(read_su(Path(args.su_ui)))
    su_all.update(read_su(Path(args.su_plat)))
    su_all.update(read_su(Path(args.su_pages)))
    su_all.update(read_su(Path(args.su_osd)))
    su_all.update(read_su(Path(args.su_mute)))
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
        ed = sum(su_all.get(f, 0) for f in EDIT_CHAIN)
        ck(ed <= STACK_MAX_EDIT, f"EDIT row+preview chain <= {STACK_MAX_EDIT} B", f"{ed} B")
        pg = sum(su_all.get(f, 0) for f in PAGE_CHAIN)
        ck(pg <= STACK_MAX_PAGE, f"page-flip chain <= {STACK_MAX_PAGE} B", f"{pg} B")
        osd = sum(su_all.get(f, 0) for f in OSD_CHAIN)
        ck(osd <= 1024, "OSDOFF release chain <= 1024 B", f"{osd} B")

    # ---- 14. card contract ------------------------------------------------
    group("14. card contract strings")
    for s in CARD_STRINGS:
        ck(s in raw, f"path string present: {s.decode()}")
    for s in VERDICT_STRINGS:
        ck(s in raw, f"verdict marker present: {s.decode()}")

    # ---- 15. merge provenance --------------------------------------------
    group("15. merge provenance (navv9 = navv7 + navv8's UX; both parents are protected inputs)")
    NM = HERE.parent / "nova_min"
    HD = HERE.parent / "hookdraw"
    UI = HERE.parent / "nova_ui"
    V6DIR = HERE.parent / "navv6"
    V7DIR = HERE.parent / "navv7"
    V8DIR = HERE.parent / "navv8"
    for f in ("plat_gx9.c", "plat_gx9.h"):
        ck((HERE / f).read_bytes() == (NM / f).read_bytes(),
           f"{f} identical to port/gx9/nova_min's", sha256(HERE / f)[:12])
    # sites.h is navv7's (the slot layout grew the OSDOFF and MUTEKEY=2 trampolines), so it is
    # compared to navv7 -- not to hookdraw's untouched original.
    ck((HERE / "sites.h").read_bytes() == (V7DIR / "sites.h").read_bytes(),
       "sites.h is byte-identical to navv7's (slot layout + STUB_SLOT_OSD/THUNK)", sha256(HERE / "sites.h")[:12])
    for f in ("stub.S", "blob.S"):
        ck((HERE / f).read_bytes() == (HD / f).read_bytes(),
           f"{f} identical to port/gx9/hookdraw's", sha256(HERE / f)[:12])
    ck((HERE / "ui_i18n.c").read_bytes() == (UI / "ui_i18n.c").read_bytes(),
       "ui_i18n.c identical to port/gx9/nova_ui's", sha256(HERE / "ui_i18n.c")[:12])

    # navv9 is a pure addition: navv7's sources, with navv8's UI files swapped in and navv8's ten
    # navanav.c hunks applied.  The patches and the parents are all protected inputs, so this group
    # is the hash that says "the merge is exactly these two", not a promise.
    NAVP = V8DIR / "v8-edits.patch"
    UIP = V8DIR / "v8-edits-ui.patch"
    ck((HERE / "v8-edits.patch").read_bytes() == NAVP.read_bytes(),
       "v8-edits.patch is navv8's, byte for byte (the navanav.c merge recipe)", sha256(HERE / "v8-edits.patch")[:12])
    ck((HERE / "v8-edits-ui.patch").read_bytes() == UIP.read_bytes(),
       "v8-edits-ui.patch is navv8's, byte for byte (the ui.c/ui.h recipe)", sha256(HERE / "v8-edits-ui.patch")[:12])
    navp_files = patch_files(NAVP.read_text(encoding="utf-8"))
    uip_files = patch_files(UIP.read_text(encoding="utf-8"))
    ck(sorted(navp_files) == ["port/gx9/navv8/navanav.c"],
       "v8-edits.patch touches exactly navv8/navanav.c", ",".join(sorted(navp_files)))
    ck(sorted(uip_files) == ["port/gx9/navv8/ui.c", "port/gx9/navv8/ui.h"],
       "v8-edits-ui.patch touches exactly navv8/ui.c + ui.h", ",".join(sorted(uip_files)))

    def same_text(a: Path, b: Path) -> bool:
        """byte equality modulo line endings: navv8's tree is CRLF, navv9's is LF, the compiler
        sees the same bytes and this comparison says so."""
        return a.read_text(encoding="utf-8").replace("\r\n", "\n") == \
            b.read_text(encoding="utf-8").replace("\r\n", "\n")

    # the ONE hand-merged file: navv7/navanav.c + navv8's ten hunks == navv9/navanav.c
    hs = navp_files["port/gx9/navv8/navanav.c"]
    ck(len(hs) == 10, "v8-edits.patch[navanav.c]: exactly 10 hunks", str(len(hs)))
    base = (V7DIR / "navanav.c").read_text(encoding="utf-8")
    try:
        got = apply_hunks(base, hs)
        ck(True, "the ten navv8 hunks apply to navv7/navanav.c cleanly")
    except ValueError as exc:
        ck(False, "the ten navv8 hunks apply to navv7/navanav.c cleanly", str(exc))
        got = None
    mine = (HERE / "navanav.c").read_text(encoding="utf-8")
    if got is not None:
        ck(got == mine, "navv9/navanav.c == navv7/navanav.c + v8-edits.patch[navanav.c], byte for byte",
           first_line_diff(got, mine))

    # the UI files are navv8's, unchanged (navv9 stores them LF; the text is what matters)
    for f in ("ui.c", "ui.h", "nav_pages_v8.c", "nav_pages_v8.h", "i18n_pack_v8.c",
              "mklang_v8.py", "lang_extra_v8.txt", "lang_zh_v8.txt"):
        ck(same_text(HERE / f, V8DIR / f), f"{f} is navv8's, unchanged (modulo LF/CRLF)",
           sha256(HERE / f)[:12])

    # everything navv7 changed is carried byte for byte; everything navv7 left alone is navv6's
    IDENTICAL_TO_V7 = ["smp_sync.S", "smp_sync.c", "smp_sync.h", "mute_key2.S", "mute_key2.c",
                       "mute_key2.h", "mute_key.c", "mute_key.h", "osd_off.c", "sites.h",
                       "verify_mutekey_site.py", "run_protected_test.py"]
    for f in IDENTICAL_TO_V7:
        ck((HERE / f).read_bytes() == (V7DIR / f).read_bytes(),
           f"{f} is byte-identical to navv7's", sha256(HERE / f)[:12])
    IDENTICAL_TO_V6 = ["ui_i18n.c", "nav_store_v4.c", "nav_store_v4.h", "osd_off.h",
                       "plat_gx9.c", "plat_gx9.h", "stub.S", "stubv.S", "blob.S",
                       "blobv.S", "navanav.ld", "osd_stub.ld", "tools_dump_natmenu.py"]
    for f in IDENTICAL_TO_V6:
        ck((HERE / f).read_bytes() == (V6DIR / f).read_bytes(),
           f"{f} is byte-identical to navv6's", sha256(HERE / f)[:12])
    ck(not (HERE / "nav_pages_v6.c").exists() and not (HERE / "nav_pages_v6.h").exists(),
       "the navv6 page-model filenames are gone (no stale copy)")
    for f in ("nav_pages_v8.c", "nav_pages_v8.h", "i18n_pack_v8.c", "mklang_v8.py",
              "lang_extra_v8.txt", "lang_zh_v8.txt", "check_navv9.py", "build_navv9.sh",
              "v8-edits.patch", "v8-edits-ui.patch", "test_navv9_mutekey.py",
              "test_navv9_equiv.py", "test_navv9_guard.py", "mk_cards_navv9.py", "README.md"):
        ck((HERE / f).exists(), f"{f} is present (new or inherited in navv9)")
    # the model's SHAPE is navv6's: only the helps, the preview flag and Off->OFF changed, so a
    # row-by-row comparison of labels and value lists must still match navv6 exactly.
    v6model = (V6DIR / "nav_pages_v6.c").read_text(encoding="utf-8")
    v9model = (HERE / "nav_pages_v8.c").read_text(encoding="utf-8")

    def rows_of(text):
        out = []
        for rm in re.finditer(r"static const nav_row (R_\w+)\[\] = \{(.*?)\n\};",
                              code_only(text), re.S):
            for m in re.finditer(
                    r'\{\s*"([^"]+)"\s*,\s*(?:HELP_PREVIEW|0|"(?:[^"\\]|\\.)*")\s*,'
                    r'\s*NA\((V_\w+)\)\s*,\s*(\d+)\s*,\s*(V_\w+)\s*\}', rm.group(2)):
                out.append((rm.group(1), m.group(1), m.group(2), m.group(3), m.group(4)))
        return out
    r6, r9 = rows_of(v6model), rows_of(v9model)
    ck(len(r6) == len(r9) == 47, "both models declare 47 rows", f"{len(r6)}/{len(r9)}")
    ck([x[1:] for x in r6] == [x[1:] for x in r9],
       "every row's label / value list / current index is IDENTICAL to navv6's (only the help changed)")
    ck((HERE / "ui.c").read_text(encoding="utf-8") != (V7DIR / "ui.c").read_text(encoding="utf-8"),
       "ui.c differs from navv7's (the UX is real, not claimed)")
    ck((HERE / "navanav.c").read_text(encoding="utf-8") != (V8DIR / "navanav.c").read_text(encoding="utf-8"),
       "navanav.c differs from navv8's (the SMP/MUTEKEY=2 layer is real, not claimed)")

    # navv5's store wrapper must INCLUDE navlib's file writer, never fork it.
    stxt = (HERE / "nav_store_v4.c").read_text(encoding="utf-8")
    ck('#include "../navlib/nav_store.c"' in stxt,
       "nav_store_v4.c includes navlib/nav_store.c verbatim")
    ck("int nav_store_save(" not in stxt and "static int build(" not in stxt,
       "nav_store_v4.c does not define a second file writer")
    ck(sha256(HERE.parent / "navlib" / "nav_store.c") == NAV_STORE_C_SHA,
       "navlib/nav_store.c sha256 == the bytes navv6 wraps", NAV_STORE_C_SHA[:12])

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

    # navv3 A: the live page is one word in .bss too -- the test reads it straight out of RAM, so
    # "the key flipped the page" is a memory fact, not a log reading.
    pg = syms.get("ui_page", {})
    ck(pg.get("size") == 4, "ui_page is one word (the live page)", str(pg.get("size")))
    ck(pg.get("shndx") is not None and elf.sec_name(elf.secs[pg["shndx"]]) == ".bss",
       "ui_page lives in .bss (init_mem zeroes it: a flight starts on page 0)", str(pg.get("shndx")))

    # navanav EDIT: the mode is live state in .bss too (the test reads it straight out of RAM), and
    # the four values start on the page's own defaults -- a hash, not a comment.
    for s in EDIT_STATE:
        v = syms.get(s, {})
        ck(v.get("size") == 4, f"{s} is one word (live EDIT state)", str(v.get("size")))
        ck(v.get("shndx") is not None and elf.sec_name(elf.secs[v["shndx"]]) == ".bss",
           f"{s} lives in .bss (init_mem zeroes it: a flight starts in NAV)", str(v.get("shndx")))
    vals = []
    for s in EDIT_VALUES:
        v = syms.get(s, {})
        ck(v.get("size") == 4, f"{s} is one int (a live value)", str(v.get("size")))
        rb = sym_bytes(elf, v, 4) if v and "value" in v else None
        vals.append(struct.unpack("<i", rb)[0] if rb and len(rb) == 4 else None)
    ck(vals == EDIT_DEFAULTS, "the four values start on pages.c's defaults {1,0,1,0}", str(vals))

    # ---- 17. the key interface --------------------------------------------
    group("17. key interface (CFG names, MEASURED defaults, log tokens, read-only address)")
    for s in KEY_CFG_STRINGS:
        ck(s in raw, f"CFG key name present: {s.decode()}")
    for s in PAGE_CFG_STRINGS:
        ck(s in raw, f"page CFG key name present: {s.decode()}")
    for s in OSD_CFG_STRINGS:
        ck(s in raw, f"OSDOFF CFG key name present: {s.decode()}")
    for s in NAV_LOG_STRINGS:
        ck(s in raw, f"log token present: {s.decode()}")
    for s in PAGE_LOG_STRINGS:
        ck(s in raw, f"page log token present: {s.decode()}")
    for s in OSD_LOG_STRINGS:
        ck(s in raw, f"OSDOFF log token present: {s.decode()}")
    # The defaults are the measured values of 2026-12-07 (reports/novanav.md 1.2), not guesses:
    # if someone changes one in novanav.c this fails until the change is deliberate.
    ck(KEY_WORD in consts or KEY_WORD in words,
       f"the measured key word 0x{KEY_WORD:08X} is the compiled default")
    ck(b"KEYADDR=0x" not in raw,
       "the default is a word constant, not a 'KEYADDR=0x...' string in .rodata")
    ck(KEY_WORD % 4 == 0 and 0x04000000 <= KEY_WORD < 0x40000000,
       "the default key word passes the payload's own window/alignment rule")
    # navv3 A: KEY_PREV/KEY_NEXT default to 0 (unmeasured masks stay off).  Spelled as strings they
    # would be a card contract, not a compiled default, so the check is that NEITHER name is
    # written as "KEY_x=0x..." data -- the value comes from cfg_default()'s literal 0 and only the
    # log's m_prev=/m_next= materialise at run time.
    ck(b"KEY_PREV=0x" not in raw and b"KEY_NEXT=0x" not in raw,
       "KEY_PREV/KEY_NEXT are not baked in as 'KEY_x=0x...' strings (defaults are compiled 0)")
    for s in VARIANTS:
        ck(s in raw, f"variant marker present: {s.decode()}")
    # the EDIT mode's strings are separate rodata: "NAV" and "EDIT" are chosen at run time, and
    # neither is spelled as a whole "mode=..." literal (that would mean a hard-coded mode)
    ck(b"mode=NAV" not in raw and b"mode=EDIT" not in raw,
       "the logged mode is chosen at run time, not baked in as a string")

    # ---- 18. the MUTEKEY contract ---------------------------------------
    group("18. MUTEKEY contract (one 4-byte site, gated, reversible, invisible when off)")
    # (a) the words the patch is made of, and every neighbour the install verifies, are IN the image.
    #     If clang folded one of them into a different form this fails -- and that is the point.
    for name, val in (("the firmware prologue", MUTE_ORIG), ("the patch word", MUTE_PATCH),
                      ("the site", MUTE_SITE), ("site+4", MUTE_NEXT_W), ("site+8", MUTE_NEXT2_W),
                      ("tail", MUTE_TAIL_W), ("caller bl", MUTE_CALLER_W)):
        ck(val in consts or val in words, f"{name} = 0x{val:08X} is materialised in the image")
    for name, hw in (("previous halfword", MUTE_PREV_HW), ("caller cbz", MUTE_CALLER_CBZ_HW)):
        ck(re.search(r"#0x%x\b" % hw, disasm, re.I) is not None,
           f"{name} 0x{hw:04X} materialised (movw)")
    # (b) the gate compares the CFG key word against 0x062191A8: movw #0x91a8 + movt #0x621, i.e.
    #     the refusal at the very top of install() before any access to the site.
    ck(re.search(r"movw\s+r\d+,\s*#0x91a8\b", disasm, re.I) is not None
       and re.search(r"movt\s+r\d+,\s*#0x621\b", disasm, re.I) is not None,
       "install() compares KEYADDR against 0x062191A8 (movw/movt pair)")
    ck(re.search(r"movw\s+r\d+,\s*#0x4ee4\b", disasm, re.I) is not None
       and re.search(r"movt\s+r\d+,\s*#0x41b\b", disasm, re.I) is not None,
       "the site is materialised as a DATA address (it is peeked/poked, never called)")
    # (c) the module is linked and the card/log vocabulary is in the image
    for s in MUTE_SYMBOLS:
        ck(s in syms, f"mute_key symbol {s} defined")
    for s in MUTE_CFG_STRINGS:
        ck(s in raw, f"CFG key name present: {s.decode()}")
    for s in MUTE_LOG_STRINGS:
        ck(s in raw, f"log token present: {s.decode()}")
    # (d) the source-level contract: ONE store site, both cache routines, the gate first, and a
    #     release that refuses to write over somebody else's bytes.
    msrc = (HERE / "mute_key.c").read_text(encoding="utf-8")
    # navv7: the one store site goes through gx9_code_write() (IRQ-locked stores + SMP broadcast),
    # so mute_key.c no longer owns a p_poke8 or a cache-helper call at all.
    ck(msrc.count("p_poke8(") == 0, "mute_key.c stores through the SMP door, not p_poke8",
       str(msrc.count("p_poke8(")))
    ck(msrc.count("gx9_code_write(MUTE_SITE") == 1,
       "mute_key.c reaches gx9_code_write() at exactly ONE site",
       str(msrc.count("gx9_code_write(MUTE_SITE")))
    ck(msrc.count("dcache_clean(") == 0 and msrc.count("icache_invalidate_all(") == 0,
       "the local-only cache helpers are gone from mute_key.c (the door owns them)",
       f"{msrc.count('dcache_clean(')}/{msrc.count('icache_invalidate_all(')}")
    i_inst = msrc.index("unsigned mute_key_install(")
    i_rel = msrc.index("unsigned mute_key_release(")
    i_end = msrc.index("unsigned mute_key_installed(")
    src_inst, src_rel = msrc[i_inst:i_rel], msrc[i_rel:i_end]
    ck("keyaddr != MUTE_KEYADDR" in src_inst
       and src_inst.index("keyaddr != MUTE_KEYADDR") < src_inst.index("p_peek32(MUTE_SITE)"),
       "the KEYADDR gate runs BEFORE install() reads the site")
    ck("cur != MUTE_PATCH" in src_rel
       and src_rel.index("cur != MUTE_PATCH") < src_rel.index("put_site(g.orig)"),
       "release() restores only after checking the site still holds OUR patch word")
    ck("if (!g.installed) return g.released;" in msrc,
       "release() is a no-op when nothing is installed (MUTEKEY=0 pays no cache call)")
    # (e) navanav.c: installed after the hook and the OSD plane, released FIRST on all four exits
    navsrc = (HERE / "navanav.c").read_text(encoding="utf-8")
    ck(navsrc.index("iw = install();") < navsrc.index("mute_key_install(cfg.keyaddr)"),
       "entry() installs the mute after the swap hook")
    ck(navsrc.index("st.osdst = osd_off_install();") < navsrc.index("mute_key_install(cfg.keyaddr)"),
       "... and after the OSD plane (OSDOFF)")
    ck(navsrc.count("mute_release();") == 4, "the four ways out each call mute_release()",
       str(navsrc.count("mute_release();")))
    ck("if (cfg.mutekey == 2u) (void)mute_key2_release();" in navsrc
       and "else if (cfg.mutekey == 1u) (void)mute_key_release();" in navsrc,
       "mute_release() dispatches mode 2 to mute_key2_release() and mode 1 to mute_key_release()")
    nlines = navsrc.split("\n")
    bad = []
    for i, ln in enumerate(nlines):
        if "osd_off_disarm(1)" not in ln:
            continue
        if "mute_release()" not in "\n".join(nlines[max(0, i - 4):i]):
            bad.append(i + 1)
    ck(not bad, "every osd_off_disarm(1) call site is preceded by mute_release()", str(bad))
    ck('key_match(cfgbuf, i, "MUTEKEY")' in navsrc, "the CFG key is MUTEKEY")
    ck("0u, 2u, &cfg.mutekey" in navsrc, "MUTEKEY accepts 0..2 (0 off / 1 full mute / 2 selective)")
    ck("cfg.mutekey = 0u;" in navsrc, "MUTEKEY defaults to 0 (navv4's flight is the default)")
    # (f) the new code's stack, on both paths it runs from
    su_all = {}
    for p in (args.su, args.su_gfx, args.su_ui, args.su_plat, args.su_pages, args.su_osd,
              args.su_mute):
        su_all.update(read_su(Path(p)))
    su_mute = read_su(Path(args.su_mute))
    ck(bool(su_mute) and "mute_key_install" in su_mute, "mute_key stack-usage file parsed",
       f"{len(su_mute)} functions")
    big = [(k, v) for k, v in su_mute.items() if v > STACK_MAX_FN]
    ck(not big, f"every mute frame <= {STACK_MAX_FN} B", str(big[:3]))
    for chain in (MUTE_RELEASE_CHAIN, MUTE_INSTALL_CHAIN):
        tot = sum(su_all.get(f, 0) for f in chain)
        ck(tot <= 1024, f"{' < '.join(chain)} <= 1024 B", f"{tot} B")

    bss = syms.get("__bss_end", {}).get("value", 0) - syms.get("__bss_start", {}).get("value", 0)
    print(f"\n[info] size={len(raw)} B  _end=0x{end:X}  bss={bss} B  "
          f"margin_to_slot_end={SLOT_END - end} B")
    # ---- 19. the read-only Language row and the pack that backs it -----------------
    group("19. the model's size and the read-only Language row (one value, pack truth, no EDIT path)")
    model = (HERE / "nav_pages_v8.c").read_text(encoding="utf-8")
    # the model's size, re-derived from the source: 9 pages / 47 rows / 147 values.  The row tables
    # refer to their value arrays with NA(V_*), so the totals cannot drift silently.
    arrays = {}
    for am in re.finditer(r"static const char \*const (V_\w+)\[\] = \{(.*?)\};", model, re.S):
        arrays[am.group(1)] = len(re.findall(r'"(?:[^"\\]|\\.)*"', am.group(2)))
    rows_n = vals_n = 0
    per_table = {}
    for rm in re.finditer(r"static const nav_row (R_\w+)\[\] = \{(.*?)\n\};", model, re.S):
        names = re.findall(r"NA\((V_\w+)\)", rm.group(2))
        rows_n += len(names)
        vals_n += sum(arrays.get(n, 0) for n in names)
        per_table[rm.group(1)] = sum(arrays.get(n, 0) for n in names)
    # per-page value-list lengths, against the number this README/build-info reports
    WANT_VALUES = {"R_IFACE": 9, "R_IQ": 22, "R_EXPO": 17, "R_FOCUS": 17, "R_VIDEO": 27,
                   "R_OVER": 18, "R_LOOKS": 17, "R_OPERATION": 10, "R_AUDIO": 10}
    for table, n in WANT_VALUES.items():
        ck(per_table.get(table) == n,
           f"{table} has {n} values (sum of its NA(V_*) lists)", str(per_table.get(table)))
    model_hdr = (HERE / "nav_pages_v8.h").read_text(encoding="utf-8")
    ck("#define NAV_MAX_PAGES 9" in model_hdr, "nav_pages_v8.h declares NAV_MAX_PAGES 9",
       "9 pages")
    ck(rows_n == 47, "the row tables hold 47 rows", str(rows_n))
    ck(vals_n == 147, "their value lists hold 147 values", str(vals_n))
    info = re.search(r"static const nav_page_info INFO\[\] = \{(.*?)\};", model, re.S)
    pages = re.findall(r'\{ "([^"]+)", (\d+) \}', info.group(1)) if info else []
    ck(len(pages) == 9 and sum(int(n) for _, n in pages) == 47,
       "INFO matches: 9 pages whose row counts sum to 47",
       str([(t, n) for t, n in pages]))
    m = re.search(r"static const char \*const V_LANG1\[\] = \{(.*?)\};", model, re.S)
    ck(m is not None and m.group(1).strip() == '"Chinese"',
       "V_LANG1 holds exactly the one language the pack carries",
       m.group(1).strip() if m else "missing")
    ck(re.search(r"NA\(V_LANG1\), 0, V_LANG1", model) is not None,
       "page 0 row 0 uses V_LANG1 with current index 0 (the only value)")
    ck("Chinese (Simplified) only" in model,
       "the Language help says the pack carries Simplified Chinese only")
    nav = (HERE / "navanav.c").read_text(encoding="utf-8")
    ck("if (ui_value_count(r) < 2) { nav_toast_show(\"Read-only row\"); return; }" in nav,
       "nav_enter_edit() still refuses a row with fewer than two values -- and now SAYS so",
       "the read-only row answers in the hint row instead of returning silently")
    ui = (HERE / "ui.c").read_text(encoding="utf-8")
    ck("int v_lang = 0," in ui, "ui.c's v_lang starts at 0 (the model's current value)")
    ck("Auto (camera)" not in ui and "Auto (camera)" not in model,
       "the 20-language value list is gone from both ui.c and the model")
    shared_path = HERE.parent / "nova_ui" / I18N_PACK_SHARED
    shared = shared_path.read_text(encoding="utf-8")
    mine = (HERE / "i18n_pack_v8.c").read_text(encoding="utf-8")
    marker = "/* i18n_pack.c -- the REAL i18n behind gfx.c, for the GX9 payload build."
    ck(marker in shared and marker in mine, "both loaders start from the same original header")
    cut = mine.index(marker)
    mine_lang = next(l for l in mine.splitlines() if l.startswith("#define LANG_MAX"))
    shared_lang = next(l for l in shared.splitlines() if l.startswith("#define LANG_MAX"))
    body = mine[cut:].replace(mine_lang, shared_lang)
    ck(body == shared, "i18n_pack_v8.c == the shared loader + a header and the ceiling (nothing else)",
       first_line_diff(shared, body))
    ck("#define LANG_MAX    (128u * 1024u)" in mine,
       "navv6's loader raises the fixed buffer to 128 KiB", str(LANG_MAX_V6))
    ck("#define LANG_MAX    (64u * 1024u)" in shared,
       "the SHARED loader still says 64 KiB (navv4/navv5 are unaffected)", str(LANG_MAX_SHARED))
    pack_path = Path(args.pack)
    ck(pack_path.exists(), f"the language pack exists: {pack_path.name}")
    if pack_path.exists():
        pk = pack_path.read_bytes()
        ck(pk[:4] == b"NLNG", "pack magic is NLNG", repr(pk[:4]))
        nlang = struct.unpack_from("<H", pk, 6)[0]
        ck(nlang == 1, "the pack holds exactly ONE language block", str(nlang))
        code = pk[8:12].rstrip(b"\0").decode("latin1")
        blk_off, blk_size = struct.unpack_from("<II", pk, 12)
        ck(code == "zh", "the block code is zh (the model's one language)", code)
        ck(blk_size <= LANG_MAX_V6, "the block fits navv6's 128 KiB buffer", f"{blk_size} B")
        ck(blk_size > LANG_MAX_SHARED,
           "and it is bigger than the shared 64 KiB ceiling navv6 had to raise", f"{blk_size} B")
        ck("简体中文".encode("utf-8") in pk,
           "the pack carries 简体中文 (the row's translated value / @name)")
        ck(len(pk) <= 256 * 1024, "the pack file itself is small enough for the card reader", f"{len(pk)} B")


    # ---- 20. the P0 hook-recovery rebase ----------------------------------
    # ---- 19b. navv9: the UX contract, checked against the SOURCE (the runtime half lives in
    # test_navv9_ux.py).  Every assertion here names the review item it enforces.
    group("19b. navv9 UX contract: preview marks, per-mode hints, no fake clock/keycap")
    # `*_src` is the file as written (prose included, for "does the file say X" questions);
    # `model`/`ui`/`nav` are CODE ONLY, which is what "does the payload do X" has to ask.
    model_src = (HERE / "nav_pages_v8.c").read_text(encoding="utf-8")
    model = code_only(model_src)
    hdr = (HERE / "nav_pages_v8.h").read_text(encoding="utf-8")
    ui = code_only((HERE / "ui.c").read_text(encoding="utf-8"))
    uih = (HERE / "ui.h").read_text(encoding="utf-8")
    nav = code_only((HERE / "navanav.c").read_text(encoding="utf-8"))

    # H1 -- the preview flag is PER PAGE and the model says why.
    ck("#define HELP_PREVIEW" in model,
       "H1: the model defines HELP_PREVIEW (one help text for every display-only row)")
    ck('"Preview only: does not change the camera"' in model,
       "H1: the help literally says 'Preview only' (the phrase the contract names)")
    ck("int preview;" in model and "nav_page_row_preview" in model,
       "H1: nav_page_t carries the preview flag and the per-row accessor exists")
    ck("int nav_page_row_preview(int page, int row);" in hdr,
       "H1: the accessor is declared in the header (ui.c can ask the model)")
    pages_tbl = re.search(r"static const nav_page_t PAGES\[\] = \{(.*?)\n\};", model, re.S)
    ck(pages_tbl is not None, "H1: the PAGES table is present")
    if pages_tbl:
        entries = re.findall(r'\{ "([^"]+)", NA\((R_\w+)\), (R_\w+), (\d) \}', pages_tbl.group(1))
        ck(len(entries) == 9, "H1: PAGES declares 9 pages", str(len(entries)))
        ck([e[0] for e in entries] == ["Interface", "Image Quality", "Exposure", "Focus", "Video",
                                       "Overlays", "Looks", "Operation", "Audio"],
           "H1: the page order is navv6's", ",".join(e[0] for e in entries))
        ck(entries and entries[0][3] == "0",
           "H1: page 0 (Interface) has preview=0 -- the four rows have a real effect")
        ck(all(e[3] == "1" for e in entries[1:]),
           "H1: pages 1..8 all have preview=1 (no page half-marked)",
           ",".join(f"{e[0]}={e[3]}" for e in entries[1:]))

    # H1/H5 -- exactly one help text per preview row, and it is HELP_PREVIEW; page 0 is untouched.
    body = model[model.index("static const nav_row R_IFACE"):]
    iface_body = body[:body.index("static const nav_row R_IQ")]
    ck("HELP_PREVIEW" not in iface_body,
       "H1: page 0's four rows carry NO preview help (marking them would be a lie the other way)")
    ck('"Read-only. This build\'s pack carries Chinese (Simplified) only' in iface_body,
       "H1: page 0 keeps its real Language help (the read-only explanation)")
    preview_rows = re.findall(r'\{\s*"[^"]+"\s*,\s*HELP_PREVIEW\s*,\s*NA\(', model)
    ck(len(preview_rows) == 43,
       "H1: 43 of the 47 rows are marked previews (pages 1..8)", str(len(preview_rows)))
    # H5: the upstream paragraphs are gone from the ROW TABLES.  (They are still quoted in the file's
    # doc comments -- that is where the justification for deleting them lives, so the check runs on
    # the initializers, not on the prose.)
    row_tables = model_src[model_src.index("static const nav_row R_IFACE"):]
    row_tables = code_only(row_tables)
    for banned in ("judge it on the file", "less noise reduction, more detail",
                   "adds ~0.7-1.1 s per JPEG", "Apply each film's characteristic white balance"):
        ck(banned not in row_tables,
           f"H5: the upstream paragraph {banned[:34]!r}... is gone from every row table")

    # M6 -- one spelling of off.
    ck('"Off"' not in model, "M6: no value list spells it 'Off' any more (one spelling: OFF)")
    ck(model.count('"OFF"') >= 7, "M6: OFF is the spelling in every list that had Off",
       str(model.count('"OFF"')))

    # H3 -- the mode is drawn.  ui.c must actually paint a difference, and navanav must call it.
    ck("int edit = (i == ui_edit_row);" in ui,
       "H3: row() consults the locked-row mirror (the row knows it is being edited)")
    ck("g_rframe(LIST_X, y + 2, LIST_W, ROW_H - 4, 12, 2, acc)" in ui,
       "H3: the locked row gets a 2 px accent frame")
    ck("g_rrect(LIST_X, y + 10, 5, ROW_H - 20, 2, acc)" in ui,
       "H3: its rail thickens 3 -> 5 px")
    ck("chev(LIST_X + 8, cy, acc)" in ui, "H3: and a '>' cursor appears at its left")
    ck("if (st.composed) nav_redraw_mode(r, 0);" in nav,
       "H3: nav_enter_edit() repaints the mode (this is the line navv6 did not have)")
    ck(nav.count("nav_redraw_mode(r,") >= 3,
       "H3: enter / confirm / cancel all repaint the mode", str(nav.count("nav_redraw_mode(r,")))
    ck("ui_edit_begin(r);" in nav,
       "H3: nav_enter_edit() publishes the locked row to the renderer")
    ck("nav_mode = MODE_EDIT;\n    ui_edit_begin(r);\n" in nav,
       "H3: the mode and the row frame are turned on in the same statement pair")

    # H3/M2 -- two word sets, chosen by the mode.
    ck('static const char *const NAV_L[4] = { "Select", "Page", "Change", "Exit" };' in ui,
       "M2: the NAV legend is Select/Page/Change/Exit (<> pages, it never selected)")
    ck('static const char *const EDT_L[3] = { "Value", "Confirm", "Cancel" };' in ui,
       "M2: the EDIT legend is Value/Confirm/Cancel")
    ck("static int hint_n(void)            { return (ui_edit_row >= 0) ? 3 : 4; }" in ui,
       "M2: the legend's length follows the mode")
    ck('{ "<>", "^v", "SET", "Fn2", "DISP" }' not in ui and '"Peek"' not in ui,
       "M1: the five-word legend (with its DISP/Peek keycap) is deleted, not disabled")
    ck('"PAGE_CLOCK"' not in ui and "21:07" not in ui,
       "M3: the hard-coded clock is gone from ui.c")
    ck("page_index_text(idx);" in ui and "g_textb_r(&F_MDB, 696, 25, idx" in ui,
       "M3: the top-right slot prints the page position instead")

    # L1 -- the toasts exist and are wired.
    for msg in ('"First row"', '"Last row"', '"First page"', '"Last page"',
                '"List wraps"', '"Read-only row"'):
        ck(msg in nav, f"L1/L2: the hint row can say {msg}")
    ck("if (nav_toast_left) nav_toast_tick();" in nav,
       "L1: the toast counts down once per suppressed exchange")
    ck("ui_toast_end();\n    nav_toast_left = 0;" in nav,
       "L1: a full recompose clears the toast (a stale message cannot survive a page flip)")
    ck("void ui_draw_hints(void) { ensure(); hints(); }" in ui,
       "L1: the hint row has its own draw entry point")
    ck("void ui_hints_box(int *x, int *y, int *w, int *h)" in ui,
       "L1: ... and its own rectangle, so a toast repaints one band")

    # the log can say which path a key press took.
    for tok in ("modebands=", "hintbands=", "toasts="):
        ck(tok.encode() in raw, f"H3/L1: the log carries {tok}")

    group("20. P0 hook-recovery: navv9 still carries navsafe's 2026-12-09 fix (navv5 -> navv7 -> navv9)")
    # the P0 regions are compared against navv7's, which is navv5's P0 fix plus the SMP door: navv9
    # does not edit navanav.c beyond navv8's ten UX hunks, so "same text as navv7" is the claim.
    V5DIR = HERE.parent / "navv5"
    V7DIR = HERE.parent / "navv7"
    v5nav = (V7DIR / "navanav.c").read_text(encoding="utf-8")
    # the region comparison below is TEXTUAL, comments and blank lines included, so it needs the
    # file as written -- `nav` (used by group 19b) is comment-stripped.
    nav_src = (HERE / "navanav.c").read_text(encoding="utf-8")
    # the five P0 behaviours, by their source spelling.  The behavioural proof is H1-H7 of
    # ../navv4/test_navv4_hooksafe.py, which build_navv9.sh runs against THIS binary.
    ck("if (st.done) return 0u;" in nav,
       "hook_swap() passes through once the hold is released (the st.done gate)")
    ck("wipe_stub" not in nav, "navv6 never wipes the trampoline (P0-1/P0-3)",
       str(nav.count("wipe_stub")))
    ck("static u32 restore_site(u32 patched)" in nav and "REL_NOTOURS" in nav,
       "the release restores only when the site holds OUR patch word (P0-3)")
    ck(nav.count("p_peek32(FUNNEL) == FUNNEL_ORIG") >= 2,
       "the restore writes the original bytes back and READS them back",
       str(nav.count("p_peek32(FUNNEL) == FUNNEL_ORIG")))
    ck("else if (site == patch)" in nav and "st.patched = patch;" in nav,
       "install() is three-state (ORIG / OUR_PATCH / OTHER) and adopts a leftover patch (P0-2)")
    ck("return WHY_BLOB;" in nav and "if (st.patched) st.rel = restore_site(st.patched);" in nav,
       "a refused install gives an adopted site back instead of stranding it")
    ck('sb_s(&s, " rel=")' in nav and "sb_rel(" in nav,
       "the release verdict is logged (rel= 0 / 0x41 / 0x42 / 0x43)")
    ck('sb_s(&s, " sitew=0x")' in nav, "the word install() read is logged (sitew=)")
    ck("osd_off_site_word()" in nav and "osd_off_rel()" in nav,
       "the OSD plane logs its own install word and restore verdict (osdsite=/osdrel=)")
    for marker in ("if (st.done) return 0u;", "else if (site == patch)", "REL_NOTOURS"):
        ck(marker in v5nav, "the same P0 marker is in navv7/navanav.c: " + marker[:34])
    ck((HERE / "osd_off.c").read_bytes() == (V7DIR / "osd_off.c").read_bytes()
       and (HERE / "osd_off.h").read_bytes() == (V5DIR / "osd_off.h").read_bytes(),
       "osd_off.c is navv7's P0-fixed + SMP-door version; osd_off.h is navv5's untouched header")
    for f in ("navanav.c", "osd_off.c"):
        src = (HERE / f).read_text(encoding="utf-8")
        ck("wipe_stubv" not in src and "wipe_stub" not in src, f"{f}: the wipe helpers are gone")
    for s in ("rel=", "sitew=0x", "osdsite=0x", "osdrel="):
        ck(s.encode() in raw, f"log token present: {s}")
    # and the rebase claim is exact: navv5 + v6-edits.patch == navv6 is group 15; here the P0 code
    # itself must be the SAME TEXT, not merely "somewhere in the file".  Each region below is a
    # block navsafe rewrote; navv6 must carry it verbatim.
    def region(src, a, b, what):
        try:
            i = src.index(a)
            j = src.index(b, i)
        except ValueError:
            ck(False, f"navanav.c has the {what} region ({a.strip()!r})")
            return None
        return src[i:j]

    for a, b, what in (
            ("static int slot_is_our_stub(void)", "/* returns 1 = suppress the exchange",
             "slot_is_our_stub + restore_site + unhook"),
            ("    site = p_peek32(FUNNEL);", "    /* (e) the 104 B of padding",
             "install()'s three-state site check"),
            ("    iw = install();", "    st.rr = cfg.rerender;",
             "entry()'s install-refusal path")):
        r5 = region(v5nav, a, b, what)
        r6 = region(nav_src, a, b, what)
        ck(r5 is not None and r6 is not None and r5 == r6,
           f"{what} is byte-identical to the P0-fixed navv7's", first_line_diff(r5 or "", r6 or ""))
    # the two release sites that used to wipe the trampoline: same text in navv5 and navv6, and the
    # wipe call is gone from both (H1/H2/H5 prove the behaviour under unicorn).
    for line in ("            unhook();        /* fail closed: give the site back; the trampoline STAYS (P0-1) */",
                 "                unhook();             /* fail closed; the trampoline STAYS (P0-1) */"):
        ck(nav_src.count(line) == 1 and v5nav.count(line) == 1,
           "the P0 release site is the fixed navv5's: " + line.split("/*")[1].strip()[:28])


    # ---- 21. the payload self-check --------------------------------------
    group("21. payload self-check: GX9S trailer verified before the first RAM write")
    ck('#include "../common/payload_verify.h"' in nav,
       "navanav.c includes ../common/payload_verify.h")
    i_entry = nav.index("int entry(u32 status)")
    i_verify = nav.index("payload_verify(gx, gx[1], ls->bytes_read)")
    i_init = nav.index("init_mem();", i_entry)
    ck(i_entry < i_verify < i_init,
       "payload_verify() is the first thing entry() does (before init_mem())",
       f"entry<{i_verify - i_entry}<init")
    ck("if (vrc != PV_OK && !(vrc == PV_NO_TRAILER && ls->bytes_read == gx[1])) return 0;" in nav,
       "the documented policy is the code: sealed or exact old format runs, everything else returns")
    ck("const unsigned *gx = (const unsigned *)0x00A13000u;" in nav,
       "the GXLD head is read from 0x00A13000")
    ck("payload_verify" in syms, "payload_verify is a linked symbol")
    ck("payload_verify_selftest" not in syms,
       "the selftest is compiled out (-DPAYLOAD_VERIFY_NO_SELFTEST)")
    ck("payload_verify.o" in (HERE / "build_navv9.sh").read_text(encoding="utf-8"),
       "build_navv9.sh links payload_verify.o")
    bsrc = (HERE / "build_navv9.sh").read_text(encoding="utf-8")
    ck("-DPAYLOAD_VERIFY_NO_SELFTEST" in bsrc and "../common/payload_verify.c" in bsrc,
       "build_navv9.sh compiles ../common/payload_verify.c with the selftest off")
    ck("payload_seal.py" in bsrc and ' --fw-ver 0x0151 --abi 1 --flags 1' in bsrc,
       "build_navv9.sh seals with --fw-ver 0x0151 --abi 1 --flags 1")
    ck('verify "$OUT/navv9.sealed.bin"' in bsrc, "build_navv9.sh verifies the sealed artefact")
    ck("-DPAYLOAD_FW_EXPECTED" not in bsrc,
       "the build does not override the firmware word (the header's 0x0151 applies)")
    pvh = (HERE.parent / "common" / "payload_verify.h").read_text(encoding="utf-8")
    ck("#define PAYLOAD_FW_EXPECTED  0x0151u" in pvh, "payload_verify.h expects fw 0x0151")
    ck("#define PAYLOAD_ABI_EXPECTED 1u" in pvh, "payload_verify.h expects ABI 1")
    ck("#define PV_TRAILER_SIZE    40u" in pvh, "the trailer is 40 B")
    sealed_path = Path(args.sealed)
    if sealed_path.exists():
        sealed = sealed_path.read_bytes()
        ck(len(sealed) == len(raw) + 40, "the sealed artefact is raw + 40 B",
           f"{len(sealed)} = {len(raw)} + 40")
        ck(sealed[:len(raw)] == raw, "its first size-word bytes are the raw image, byte for byte")
        ck(sealed[len(raw):len(raw) + 4] == b"GX9S", "the trailer magic is GX9S",
           repr(sealed[len(raw):len(raw) + 4]))
        fw, plen = struct.unpack_from("<II", sealed, len(raw) + 0x08)
        ck(fw == 0x0151 and plen == len(raw),
           "the trailer names fw 0x0151 and this image's length", f"0x{fw:04X}/{plen}")
        ck(struct.unpack_from("<I", sealed, len(raw) + 0x10)[0]
           == zlib.crc32(raw) & 0xFFFFFFFF, "the trailer CRC equals zlib.crc32(image)")
    else:
        ck(False, f"the sealed artefact exists: {sealed_path}")

    # ---- 22. navv7's two improvements, re-derived from THIS artefact ----------------------
    group("22. navv7 IMPROVEMENT 1+2 -- SMP publish sequence, the door, the MUTEKEY=2 filter")
    img = Path(args.img).read_bytes()

    def img_u32(addr: int) -> int:
        return struct.unpack_from("<I", img, addr - IMG_BASE)[0]

    def consts_of(name):
        sym = sym_func(syms, name)
        if sym is None:
            return set()
        off = elf.vma_to_offset(sym["value"] & ~1)
        lit = {struct.unpack_from("<I", elf.b, off + o)[0]
               for o in range(0, sym["size"] - 3, 4)} if off is not None else set()
        return materialised(disasm, sym["value"] & ~1, (sym["value"] & ~1) + sym["size"]) | lit

    sync = sym_func(syms, "gx9_icache_sync_smp")
    ck(sync is not None, "symbol gx9_icache_sync_smp exists")
    if sync:
        ck((sync["value"] & 1) == 0, "the routine is ARM mode (address EVEN)", hex(sync["value"]))
        ck(sync["value"] % 4 == 0, "the routine is 4-byte aligned (ARM instruction fetch)", hex(sync["value"]))
        w = func_words(elf, sync)
        ck(len(w) >= len(SYNC_WORDS), f"size is at least {len(SYNC_WORDS)} instructions", f"{len(w)} words")
        bad = [(i, f"0x{a:08X}", f"0x{b:08X}") for i, (a, b) in enumerate(zip(w, SYNC_WORDS)) if a != b]
        ck(not bad, "ALL 19 instruction words match the documented Inner-Shareable sequence", str(bad[:3]))
        by = func_bytes(elf, sync)
        for name, pat in (("DCCMVAC (ee072f3a)", b"\x3a\x2f\x07\xee"),
                          ("ICIALLUIS (ee070f11)", b"\x11\x0f\x07\xee"),
                          ("ICIALLU (ee070f15)", b"\x15\x0f\x07\xee"),
                          ("BPIALLIS (ee070fd1)", b"\xd1\x0f\x07\xee"),
                          ("BPIALL (ee070fd5)", b"\xd5\x0f\x07\xee")):
            ck(pat in by, f"{name} is present in the routine")
        ck(by.rstrip(b"\x00").endswith(b"\x1e\xff\x2f\xe1"), "the routine ends in bx lr", by[-4:].hex())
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

    for name in ("gx9_code_write", "gx9_code_write_words", "gx9_code_sync",
                 "gx9_smp_config", "gx9_sync_calls", "gx9_sync_locks", "gx9_sync_local"):
        sym = sym_func(syms, name)
        ck(sym is not None and sym["size"] > 0, f"{name} is linked with a body", str(sym and sym["size"]))
    cw = consts_of("gx9_code_write")
    ck(IRQ_LOCK in cw, "gx9_code_write materialises IRQ_LOCK 0x04326468")
    ck(IRQ_RESTORE in cw, "gx9_code_write materialises IRQ_RESTORE 0x041B1C30")
    ck(len(re.findall(r"\bb[a-z]*(?:\.w)?\s+0x[0-9a-f]+\s+<gx9_smp_sync_call>", disasm)) >= 1,
       "the broadcast is reached through the Thumb trampoline")
    ck(not re.search(r"\bbl(?:\.w)?\s+0x[0-9a-f]+\s+<gx9_icache_sync_smp>", disasm),
       "no direct ARM `bl` to the sync routine (the linker would need a veneer)")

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
       "navanav install() writes the stub/funnel through the door")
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
    pat = struct.pack("<I", MUTE2_ORIG)
    hits = []
    i = 0
    while True:
        j = img.find(pat, i)
        if j < 0:
            break
        hits.append(IMG_BASE + j)
        i = j + 1
    ck(len(hits) == 4, "the BL word itself occurs 4x (the site is only unique IN CONTEXT)",
       str([hex(x) for x in hits]))
    targeting = [x for x in hits if dec_bl(struct.unpack_from("<I", img, x - IMG_BASE)[0], x) == MUTE2_TARGET]
    ck(targeting == [MUTE2_SITE], "exactly one of the four targets 0x041B5150 -- our site",
       str([hex(x) for x in targeting]))
    entry2 = sym_func(syms, "gx9_mute2_entry")
    ck(entry2 is not None and (entry2["value"] & 1) == 1, "gx9_mute2_entry exists and is Thumb")
    if entry2:
        w = func_words(elf, entry2)
        ck(len(w) >= 2 and (w[0] & 0xFFFF) == 0xB51F, "the handler starts with push {r0-r4,lr}",
           hex(w[0] if w else 0))
        by = func_bytes(elf, entry2)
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
    c3 = consts_of("gx9_mute2_clear")
    ck(MUTE2_RECORD in c3, "gx9_mute2_clear materialises the record 0x062191F8")
    ck((MUTE2_THUNK_INSN & 0xFFFF) == 0x4B00 and (MUTE2_THUNK_INSN >> 16) == 0x4718,
       "the 8-byte thunk is `ldr r3,[pc,#0] ; bx r3` (00 4b 18 47)", hex(MUTE2_THUNK_INSN))
    for code in (0x47, 0x48, 0x49, 0x4A, 0x4B, 0x4C, 0x4D, 0x4E):
        ck(code in c2, f"status code 0x{code:02X} is materialised by the filter", "")

    print()
    print(f"{CHECKS} checks, {FAILS} failed")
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
