#!/usr/bin/env python3
r"""check_navv32.py -- the static half of the navv32 delivery (LUTSLOT).

navv32 = navv28 (AWAY: the LUT pass-through mode) + LUTSLOT (one card, several LUT files).
The properties that make it a delivery rather than an experiment:

    FIVE FILES CHANGED.  Every .c/.h/.S in port/gx9/navv32 is byte-identical to navv28's copy
    except navanav.c (CFG + log + menu), lut_hook.c/.h (the slot loader / content-hash serial),
    nav_pages_v8.c/.h (the "LUT slot" row).  Nothing else.

    A CARD THAT SPELLS NO SLOT IS NAVV28.  That is a runtime property (test_navv32_equiv.py,
    two real BINs); section D/G/H make it checkable in the source too: the navv28 path is still
    there, the slot loader is the only new file reader, and lut3d_slot_set() writes no section.

WHAT IT CHECKS
  A  the artefact        a sealed GXLD image (header, size word, 40 B GX9S trailer, entry 0x00a13008)
  B  the diff map        exactly five sources differ from navv28; the rest are byte-identical
  C  one implementation  the release pair, the LUT release, the OSD disarm, the UI release, the
                         funnel restore still have exactly one definition / call site
  D  the CFG contract    LUTSLOT=0..7 and LUTNAME0..7 parsed, default slot 0, no key = navv28, the
                         name predicate rejects path separators, the keys are applied BEFORE init
  E  the boot order      cfg -> slots -> lut3d_init -> take-over -> LUT hook -> AWAY auto-arm
  F  RAM                 _end below memplan slot_end 0x00B33000, .data inside its 8 KiB slot, the
                         navv28 -> navv32 growth small (the eight names are 96 B)
  G  the LUT modules     lut3d_lite / lut9 / lut_str / lut_cfg / lut_relay byte-identical to
                         navv28's; lut_hook.c is the ONE changed LUT file
  H  the slot structure  one file reader, one fallback, a content-hash serial, a name predicate
                         that cannot build a path it did not validate, and no new apply site
  I  the log             lutslot/lutfile/lutfallback only inside the LUT block AND only for a card
                         that configured a slot (a no-slot card keeps navv28's exact line)
  J  the Looks page      four rows, "LUT slot" with eight values, row 3 a real control when the
                         engine may write and a preview otherwise

usage: python port/gx9/navv32/check_navv32.py --elf out/navv32.elf --bin out/navv32.bin \
         --sealed out/navv32.sealed.bin --nm out/navanav.nm.txt
exit 0 = every check passed.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
GX9 = HERE.parent
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PASSES, FAILS = [], []
SLOT_END = 0x00B33000          # port/gx9/nova_payload_gx9.ld (memplan slot_end)
DATA_SLOT = 0x2000             # ASSERT(.data <= 8 KiB)

# every source file the payload is built from; the five below are the ONLY ones navv32 changed
CHANGED = ("navanav.c", "lut_hook.c", "lut_hook.h", "nav_pages_v8.c", "nav_pages_v8.h")
SOURCES = (
    "navanav.c", "lut3d_lite.c", "lut3d_lite.h", "lut_hook.c", "lut_hook.h", "lut_relay.S", "lut9.c", "lut9.h",
    "lut_str.c", "lut_str.h", "lut_cfg.c", "lut_cfg.h", "ui.c", "ui.h", "ui_i18n.c", "ui_queue.c",
    "ui_queue.h", "nav_pages_v8.c", "nav_pages_v8.h", "nav_store_v4.c", "nav_store_v4.h",
    "page0_live.c", "page0_live.h", "page0_page.c", "page0_page.h", "page9_live.c", "page9_live.h",
    "pages_v11.c", "pages_v11.h", "p23_page.c", "p23_page.h", "p23_fields.h", "page9_fields.h",
    "page0_fields.h", "submit_guard.c", "submit_guard.h", "whitelist.c", "whitelist.h",
    "idgate.c", "idgate.h", "cardgate.c", "cardgate.h", "eep_audit.c", "eep_audit.h",
    "mute_key.c", "mute_key.h", "mute_key2.c", "mute_key2.h", "mute_key2.S", "smp_sync.c",
    "smp_sync.h", "smp_sync.S", "osd_off.c", "osd_off.h", "plat_gx9.c", "plat_gx9.h", "sites.h",
    "i18n_pack_v8.c", "stub.S", "stubv.S", "blob.S", "blobv.S", "navanav.ld", "osd_stub.ld",
    "gen_fields.py", "test_lut_stubs.c",
)


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def norm(p):
    """one line-ending convention: this tree mixes CRLF/LF, and git-style merges rewrite them."""
    return Path(p).read_bytes().replace(b"\r\n", b"\n")


def nm_map(nm_path) -> dict:
    out = {}
    for line in Path(nm_path).read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3:
            out[parts[2]] = (parts[1], int(parts[0], 16))
    return out


def read(p) -> bytes:
    return Path(p).read_bytes()


def branch_body(text: str, start: str) -> str:
    k = text.index(start)
    i = text.index("{", k)
    depth, j = 0, i
    while j < len(text):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[i:j + 1]
        j += 1
    return text[i:]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", default=str(HERE / "out" / "navv32.elf"))
    ap.add_argument("--bin", default=str(HERE / "out" / "navv32.bin"))
    ap.add_argument("--sealed", default=str(HERE / "out" / "navv32.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    binp, sealed, nm = Path(a.bin), Path(a.sealed), Path(a.nm)
    raw = read(binp)
    blob = read(sealed)
    syms = nm_map(nm)
    src = (HERE / "navanav.c").read_text(encoding="utf-8").replace("\r\n", "\n")
    lh = (HERE / "lut_hook.c").read_text(encoding="utf-8").replace("\r\n", "\n")
    lhh = (HERE / "lut_hook.h").read_text(encoding="utf-8").replace("\r\n", "\n")
    npg = (HERE / "nav_pages_v8.c").read_text(encoding="utf-8").replace("\r\n", "\n")

    # ---- A the artefact ----------------------------------------------------------------------
    print("\nA the artefact")
    ck(raw[:4] == b"GXLD", "A: the image starts with GXLD")
    ck(struct.unpack_from("<I", raw, 4)[0] == len(raw), "A: the GXLD size word equals the file length",
       "%d/%d" % (struct.unpack_from("<I", raw, 4)[0], len(raw)))
    ck(blob[:len(raw)] == raw, "A: the sealed file is the image + trailer")
    ck(len(blob) == len(raw) + 40, "A: the trailer is exactly 40 B", len(blob) - len(raw))
    ck(blob[len(raw):len(raw) + 4] == b"GX9S", "A: the trailer magic is GX9S")
    ck(syms.get("entry", ("", 0))[1] == 0x00A13008,
       "A: the entry symbol is 0x00A13008", hex(syms.get("entry", ("", 0))[1]))
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify",
                        str(sealed)], capture_output=True, text=True,
                       env={"PYTHONIOENCODING": "utf-8", "PATH": "/usr/bin:/bin"})
    ck(r.returncode == 0, "A: kit/payload_seal.py verify accepts it", (r.stdout or "").strip()[-80:])

    # ---- B the diff map ----------------------------------------------------------------------
    print("\nB the diff map: five files changed, every other source is navv28's")
    for name in SOURCES:
        mine, theirs = HERE / name, GX9 / "navv28" / name
        if not mine.exists():
            ck(False, "B: %s exists" % name)
            continue
        same = theirs.exists() and norm(mine) == norm(theirs)
        if name in CHANGED:
            ck(not same, "B: %-16s CHANGED (navv28's differs)" % name)
        else:
            ck(same, "B: %-16s == navv28/%-16s" % (name, name),
               "" if same else "sha %s vs %s" % (sha(mine)[:12],
                                                 sha(theirs)[:12] if theirs.exists() else "-"))
    changed_on_disk = sorted(f for f in SOURCES if (HERE / f).exists() and
                             (GX9 / "navv28" / f).exists() and
                             norm(HERE / f) != norm(GX9 / "navv28" / f))
    ck(changed_on_disk == sorted(CHANGED), "B: exactly the five declared files differ",
       changed_on_disk)

    # ---- C one implementation ----------------------------------------------------------------
    print("\nC one implementation of every release step")
    ck(src.count("static void nova_release_run(u32 reason, u32 notice, u32 hold)") == 1,
       "C: nova_release_run() defined once")
    ck(src.count("static void nova_release_finish(void)") == 1,
       "C: nova_release_finish() defined once")
    for token, expect in (("lut3d_hook_release()", 1), ("osd_off_disarm(", 1)):
        ck(src.count(token) == expect, "C: %s appears %d time(s) in navanav.c" % (token, expect),
           src.count(token))
    ck(len(re.findall(r"^\s+ui_release\(\);", src, re.M)) == 1, "C: ui_release() called once")
    ck(len(re.findall(r"^\s+mute_release\(\);", src, re.M)) == 1, "C: mute_release() called once")
    for f in ("lut_hook.c", "osd_off.c", "ui_queue.c", "mute_key.c", "mute_key2.c"):
        t = (HERE / f).read_text(encoding="utf-8")
        ck("nova_release" not in t, "C: %s does not know the release pair (one owner)" % f)
    ck(lh.count("u32 lut3d_hook_release(void)") == 1, "C: one LUT release implementation")
    ck(lh.count("static u32 restore_sections(void)") == 1, "C: one section restore helper")
    ck(lh.count("u32 lut3d_hook_install(void)") == 1, "C: one LUT install implementation")
    # the slot loader must NOT grow a second release/install/apply path
    ck(lh.count("static u32 parse_card_at(") == 1, "C: one card parser")
    ck(lh.count("static u32 load_slot(") == 1, "C: one slot loader")
    ck(lh.count("lut3d_apply_packed(") == 1 and lh.count("lut3d_disable(") == 2,
       "C: lut_hook.c still applies/switches a section only through the navv13 helpers",
       "%d/%d" % (lh.count("lut3d_apply_packed("), lh.count("lut3d_disable(")))

    # ---- D the CFG contract -------------------------------------------------------------------
    print("\nD the CFG contract: LUTSLOT / LUTNAME0..7, default slot 0, no key = navv28")
    for k in ("LUTSLOT", "LUTNAME"):
        ck('key_match(cfgbuf, i, "%s")' % k in src, "D: CFG key %s is parsed" % k)
    ck("cfg.lutslot = 0u;" in src, "D: the slot default is 0")
    ck("cfg.lutslot_set = 0u;" in src, "D: ... and 'the key was spelled' defaults to false")
    ck("cfg.lutname_set = 0u;" in src, "D: no LUTNAME is assumed")
    ck("cfg_num(cfgbuf, i, k, 0u, 7u, &cfg.lutslot)" in src,
       "D: LUTSLOT is range-checked 0..7 by the parser")
    ck("d < 8u && cfg_name(cfgbuf, i, k + 1u, cfg.lutname[d])" in src,
       "D: LUTNAME takes exactly one digit (0..7) and a validated name")
    ck("static u32 cfg_name(const char *buf, u32 i, u32 k, char out[12])" in src,
       "D: the name parser is a real function with its own range checks")
    kn = branch_body(src, "static u32 cfg_name(const char *buf, u32 i, u32 k, char out[12])\n{")
    for needle, why in (("c == '.'", "the dot is handled"), ("++base > 8u", "8 base chars max"),
                        ("++ext", "3 extension chars max"),
                        ("c == '_' || c == '-'", "only legal 8.3 characters"),
                        ("return 0;", "a bad name is refused")):
        ck(needle in kn, "D: cfg_name() has %s (%s)" % (needle, why))
    ck("lut3d_slot_name(ls, cfg.lutname[ls])" in src,
       "D: the names are handed to the module before init")
    ck(src.index("lut3d_slot_name(ls, cfg.lutname[ls])") <
       src.index("lut3d_slot_config(cfg.lutslot_set ? cfg.lutslot : 0u)") <
       src.index("        lut3d_init();", src.index("lut3d_slot_config(")),
       "D: names -> slot config -> lut3d_init() in that order")
    ck("if (cfg.lutslot_set || cfg.lutname_set)" in src,
       "D: only a card that spells a slot key enters the multi-LUT path")
    for k in ("LUTHOOK", "LUTPROBE", "LUTSTR", "SUBMIT_GUARD", "PSTYLE_PROBE", "EXITWATCH",
              "UNINSTALL", "SAFE", "IDGATE", "AWAY"):
        ck('key_match(cfgbuf, i, "%s")' % k in src, "D: the parent's %s key is still parsed" % k)

    # ---- E the boot order --------------------------------------------------------------------
    print("\nE the boot order: cfg -> slot names/config -> lut3d_init -> hook -> auto-arm")
    entry = src[src.index("int entry(u32 status)"):]
    order = [("if (cfg.lutprobe || cfg.luthook) {", "the LUT block"),
             ("lut3d_slot_config(", "the slot config"),
             ("        lut3d_init();", "lut3d_init"),
             ("iw = install();", "the takeover"),
             ("(void)lut3d_hook_install();", "the LUT hook"),
             ("st.away_lutw = lut3d_menu_apply(1u, 1u);", "the AWAY auto-arm")]
    pos = [entry.find(t) for t, _ in order]
    ck(all(i >= 0 for i in pos), "E: every boot landmark exists",
       [lbl for (t, lbl), i in zip(order, pos) if i < 0])
    ck(all(i >= 0 for i in pos) and pos == sorted(pos),
       "E: they appear in the documented order", pos)
    ck(entry.index("        lut3d_init();", entry.index("lut3d_slot_config(")) <
       entry.index("iw = install();"),
       "E: the slot is opened BEFORE the takeover (a boot decision, not a menu one)")
    ck("if (cfg.lutprobe || cfg.luthook) {\n        /* navv32: the eight slot names" in src,
       "E: the slot block is inside the existing LUT switch (LUTHOOK/LUTPROBE) -- no new file I/O")
    ck("if (cfg.away && !cfg.lutprobe && st.lutinst && lut3d_card_ok()) {" in src,
       "E: the AWAY auto-arm still needs a validated table (the fallback counts as one)")

    # ---- F RAM -------------------------------------------------------------------------------
    print("\nF RAM: the .bss budget and the navv28 -> navv32 growth")
    bss_start = syms["__bss_start"][1]
    end = syms["_end"][1]
    bss = end - bss_start
    ck(end <= SLOT_END, "F: _end 0x%08X stays below memplan slot_end 0x%08X (headroom %d B)"
       % (end, SLOT_END, SLOT_END - end))
    szp = HERE / "out" / "navanav.size.txt"
    size = szp.read_text(encoding="utf-8") if szp.exists() else ""
    m = re.search(r"(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", size)
    ck(bool(m), "F: llvm-size's section table is available", (size or "").strip()[-60:])
    p28 = GX9 / "navv28" / "out" / "navanav.size.txt"
    if m and p28.exists():
        text, data, bss_sz = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m28 = re.search(r"(\d+)\s+(\d+)\s+(\d+)", p28.read_text(encoding="utf-8"))
        if m28:
            t28, d28, b28 = (int(m28.group(1)), int(m28.group(2)), int(m28.group(3)))
            print("     navv28: text %d data %d bss %d" % (t28, d28, b28))
            print("     navv32: text %d data %d bss %d   (+%d / +%d / +%d)"
                  % (text, data, bss_sz, text - t28, data - d28, bss_sz - b28))
            ck(data - d28 < 256,
               "F: the new .data is only the pointer/string tables (8 slot names + 8 menu values)",
               "+%d B" % (data - d28))
            ck(data <= DATA_SLOT, "F: .data stays inside its 8 KiB slot", data)
            ck(bss_sz - b28 < 0x300, "F: the eight slot names + state cost < 768 B of .bss",
               bss_sz - b28)
            ck(bss_sz - b28 >= 8 * 12, "F: ... and at least the 8x12 name table",
               bss_sz - b28)
            ck(text - t28 < 0x1800, "F: the slot code costs less than 6 KiB of .text",
               text - t28)
            ck(abs(bss_sz - bss) <= 8,
               "F: the section table and the symbol table agree on .bss (<=8 B padding)",
               "%d/%d" % (bss_sz, bss))

    # ---- G the LUT modules --------------------------------------------------------------------
    print("\nG the LUT modules: only lut_hook.c changed")
    for f in ("lut3d_lite.c", "lut3d_lite.h", "lut_relay.S", "lut9.c", "lut9.h", "lut_str.c",
              "lut_str.h", "lut_cfg.c", "lut_cfg.h"):
        ck(norm(HERE / f) == norm(GX9 / "navv28" / f), "G: %s is byte-identical to navv28's" % f)
    ck(norm(HERE / "lut_relay.S") == norm(GX9 / "navv20" / "lut_relay.S"),
       "G: the relay is byte-identical to navv20's (navv21/navv28 never touched it)")
    ck(norm(HERE / "lut_hook.c") != norm(GX9 / "navv28" / "lut_hook.c"),
       "G: lut_hook.c IS the changed LUT file (the slot loader lives there)")
    for f in ("lut9.c", "lut_str.c", "lut_cfg.c"):
        t = (HERE / f).read_text(encoding="utf-8")
        lits = [x for x in re.findall(r"0x[0-9A-Fa-f]{8}", t)
                if 0x01000000 <= int(x, 16) < 0x08000000]
        ck(not lits, "G: %s contains no firmware address literal" % f, str(lits[:3]))
    for s in ("lut3d_hook_install", "lut3d_hook_release", "lut3d_strength_set", "lut3d_relay",
              "lut3d_slot", "lut3d_slot_set", "lut3d_slot_name", "lut3d_slot_config",
              "lut3d_slot_cfg", "lut3d_slot_fallback", "lut3d_slot_file", "lut3d_slot_serial",
              "g_lut3d_pack"):
        ck(s in syms, "G: %s is linked into the image" % s)
    ck("#define LUT_SITE            0x0403F31Eu" in lhh,
       "G: the one apply site is still the analysed 0x0403F31E (lut_hook.h)")

    # ---- H the slot structure -----------------------------------------------------------------
    print("\nH the slot structure: one reader, one fallback, a content-hash serial, no new site")
    ck(lh.count("p_file_read(") == 1, "H: exactly one p_file_read() call in lut_hook.c",
       lh.count("p_file_read("))
    ck('if (p_file_read(path_of(name), g_file, (u32)sizeof g_file) != (int)LUT_FILE_LEN)'
       in lh, "H: the one reader is parse_card_at() with the slot's own path")
    ck(lh.count("want = crc32(g_file + LUT_FILE_HDR, LUT3D_PACKED_BYTES);") == 1,
       "H: the content hash is the CRC-32 over the 2916 node bytes")
    ck("g_lut3d_card_serial = hash_serial ? want : ro_u32(g_file + 24);" in lh,
       "H: slot mode signs with the content hash, navv28's path keeps the header serial")
    ls = branch_body(lh, "static u32 load_slot(u32 slot)\n{")
    ck('parse_card_at("NOVALUT.BIN", 1u);' in ls,
       "H: the fallback is a fixed a:\\NOVALUT.BIN read (never a loop over slots)")
    ck("if (why == LUT_OK) { g_lutfell = 1u; return LUT_OK; }" in ls,
       "H: lutfallback is set only when the fallback really produced a table")
    ck("name_is(nm, \"NOVALUT.BIN\")" in ls,
       "H: slot 0's NOVALUT.BIN has no fallback to itself")
    ss = branch_body(lh, "u32 lut3d_slot_set(u32 slot)\n{")
    ck("if (slot >= LUT_SLOTS) return LUT_WHY_SLOTNUM;" in ss,
       "H: an out-of-range slot is refused")
    ck("lut3d_str_refresh();" in ss,
       "H: a slot load rebuilds the LUTSTR mix (the rung survives a switch)")
    for bad in ("lut3d_apply_packed(", "lut3d_disable(", "lut3d_menu_apply("):
        ck(bad not in ss,
           "H: lut3d_slot_set() does not %s (the section write stays the menu's job)" % bad)
    ck("if (why != LUT_OK) return why;" in ss and
       "g_lutslot = slot;" in ss and ss.index("if (why != LUT_OK) return why;") <
       ss.index("g_lutslot = slot;"),
       "H: a failed switch changes neither the table nor the slot in force")
    init = branch_body(lh, "void lut3d_init(void)\n{")
    ck('g_lut3d_card_why = (u8)load_slot(g_lutslot);' in init,
       "H: a slot card opens its slot at boot")
    ck('g_lut3d_card_why = (u8)parse_card_at("NOVALUT.BIN", 0u);' in init,
       "H: a card with no slot keeps navv28's exact read (header serial)")
    nk = branch_body(lh, "static u32 name_ok(const char *n)\n{")
    ck("c == '\\\\'" not in nk and "c == ':'" not in nk,
       "H: the name predicate does not whitelist a separator (it only whitelists legal 8.3 chars)")
    ck("return (base >= 1u && dot && ext >= 1u) ? 1u : 0u;" in nk,
       "H: a name needs a base, a dot and an extension")
    ck("static char g_path[3 + LUT_SLOT_NAME];" in lh,
       "H: the path buffer is sized for 'a:\\' + 8.3 + NUL, so a name cannot overrun it")
    ck('g_path[0] = '
       "'a'; g_path[1] = ':'; g_path[2] = '\\\\';" in lh,
       "H: the path is built as a fixed card root + validated name")
    ck(lhh.count("u32  lut3d_slot_set(u32 slot);") == 1, "H: the slot API is declared once")
    ck(lhh.count("#define LUT_SLOTS") == 1 and "8u" in lhh, "H: LUT_SLOTS is 8")

    # ---- I the log ----------------------------------------------------------------------------
    print("\nI the log: slot fields only for a card that configured a slot")
    i = src.index('sb_s(&s, " lutslot=");')
    blk = src[i - 200:i + 400]
    ck("if (lut3d_slot_cfg()) {" in blk,
       "I: the three fields are inside if (lut3d_slot_cfg())")
    ck('sb_s(&s, " lutfile=");' in blk and 'sb_s(&s, " lutfallback=");' in blk,
       "I: lutfile= and lutfallback= are printed next to lutslot=")
    j = src.rfind("if (cfg.lutprobe || cfg.luthook) {", 0, i)
    ck(j > 0 and i - j < 6000, "I: the block is inside the existing LUT log section",
       "%d B" % (i - j))
    ck(src.count('sb_s(&s, " lutslot=");') == 1, "I: lutslot= is printed from exactly one place")
    ck(src.count('sb_s(&s, " lutfile=");') == 1, "I: lutfile= is printed from exactly one place")

    # ---- J the Looks page ---------------------------------------------------------------------
    print("\nJ the Looks page: a fourth row, eight values")
    ck('{ "LUT slot",     0, NA(V_LUT_SLOT), 0, V_LUT_SLOT },' in npg,
       "J: the row is declared 'LUT slot' with the slot value list")
    ck('static const char *const V_LUT_SLOT[] = { "Slot 0", "Slot 1", "Slot 2", "Slot 3",\n'
       '                                          "Slot 4", "Slot 5", "Slot 6", "Slot 7" };' in npg,
       "J: the list is eight entries, 0..7")
    ck('{ "Interface", 4 }, { "Image Quality", 6 }, { "Exposure", 5 }, { "Focus", 6 },\n'
       '    { "Video", 8 }, { "Overlays", 3 }, { "Looks", 4 }, { "Operation", 5 }, '
       '{ "Audio", 3 },' in npg,
       "J: the page model reports four Looks rows")
    ck("if (page == 6) return (row == 2 || row == 3) ? (g_lut_str_live ? 0 : 1) : 0;" in npg,
       "J: row 3 follows the same live/preview latch as the strength row")
    ck("if (r < 0 || r > 3) return 1;" in src, "J: the Looks confirm handler covers row 3")
    ck("if (r == 3) return v32_looks_slot();" in src, "J: row 3 is the slot handler")
    v = branch_body(src, "static int v32_looks_slot(void)\n{")
    ck("rc = lut3d_slot_set(slot);" in v, "J: the handler loads the chosen slot")
    ck("lut3d_menu_state(&lon, &lsel);" in v and "rc = lut3d_menu_apply(lon, lsel);" in v,
       "J: ... and applies it through the EXISTING menu path (the engine's own On/Card state)")
    ck("ui_value_set(3, (int)lut3d_slot());" in v,
       "J: a refused switch puts the row back to the slot in force")
    ck('nav_toast_show("Missing slot: NOVALUT");' in v,
       "J: a fallback is announced on screen")
    ck("(void)ui_value_set(3, (int)lut3d_slot());" in src,
       "J: the Looks page syncs row 3 to the module when it is entered/flipped")
    ck("if (ui_row_count() < 4) return;" in src, "J: ... only when the fourth row exists")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d static checks: exactly five changed files, one release path, the two new "
          "CFG keys, one card reader, one fallback, the content-hash signature, the slot row, and "
          "navv28's log line untouched for a card that spells no slot." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
