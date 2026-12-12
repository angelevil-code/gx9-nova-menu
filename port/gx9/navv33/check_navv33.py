#!/usr/bin/env python3
r"""check_navv33.py -- the static half of the navv33 delivery (navv32 + navv31's Fn2 fix).

navv33 = navv32 (AWAY pass-through + LUTSLOT, one card with eight LUT files) + the navv31 rebuild
of the Fn2 detector (press edge, masked bit, level hold, `a:\NAWAY.LOG` beacon, section-driven
Looks rows).  The two features were developed on two branches of navv32; this directory is
navv32's tree with navv31's navanav.c changes MERGED in, and only navanav.c differs from navv32.

    ONE FILE CHANGED.  Every .c/.h/.S in port/gx9/navv33 is byte-identical to navv32's copy
    except navanav.c.  The LUT module (lut_hook.c/.h), the page model (nav_pages_v8) and the two
    strength modules are navv32's, unmodified -- the merge is a navanav.c merge, nothing else.

    AWAY=0 IS NAVV32.  That is a runtime property (test_navv33_equiv.py compares two real BINs
    scenario by scenario); K/L make it checkable in the source too: every navv31 branch is inside
    `if (cfg.away)`, and the one Looks-page change that navv31 made unconditional (rows 0/1 follow
    the section) is gated here so a flight the payload never armed keeps navv32's exact page.

    AWAY=1 IS NAVV31.  test_navv33_vs31.py compares two real BINs (navv31 vs navv33) on a no-slot
    card; K checks the five source properties that made navv31 work: the action is on the PRESS
    edge, the bit is judged as a bit, the hold is a LEVEL, the pixel verdict is recorded and not
    obeyed, and the beacon is written by the watchdog task (never by the display callback).

    THE LOOKS PAGE KEEPS BOTH.  Four rows (On/Off, select, strength, slot); rows 0/1 follow the
    section when -- and only when -- the payload itself could have written it behind the page's
    back (a slot card, or an AWAY flight whose install arm landed); row 3 is navv32's slot row.

WHAT IT CHECKS
  A  the artefact        a sealed GXLD image (header, size word, 40 B GX9S trailer, entry 0x00a13008)
  B  the diff map        exactly one source differs from navv32; the rest are byte-identical
  C  one implementation  the release pair, the LUT release, the OSD disarm, the UI release, the
                         funnel restore still have exactly one definition / call site
  D  the CFG contract    LUTSLOT=0..7, LUTNAME0..7, AWAYDB/AWAYBOTH/AWAYLOG, default slot 0, no
                         key = navv32, the name predicate rejects path separators, keys applied
                         BEFORE init
  E  the boot order      cfg -> slots -> lut3d_init -> take-over -> LUT hook -> AWAY auto-arm
  F  RAM                 _end below memplan slot_end 0x00B33000, the navv32 -> navv33 growth small
  G  the LUT modules     every LUT file is byte-identical to navv32's (the merge touched none)
  H  the slot structure  one file reader, one fallback, a content-hash serial, no new apply site
  I  the log             lutslot/lutfile/lutfallback only for a card that configured a slot
  J  the Looks page      four rows; row 3 the slot row; rows 0/1 section-gated (the merge)
  K  the AWAY detector   press edge, bit test, debounce, LEVEL hold, recorded-not-obeyed pixel
                         verdict, both scan-out buffers, the watchdog beacon, released=off
  L  the merge boundary  navv31's rows-from-section rule is gated on (slot cfg || away arm); the
                         navv32 slot row is untouched; the two branches cannot both write a row
  M  no lost capability  navv31's four AWAY keys AND navv32's two slot keys are all parsed and
                         wired; neither release path grew a twin

usage: python port/gx9/navv33/check_navv33.py --elf out/navv33.elf --bin out/navv33.bin \
         --sealed out/navv33.sealed.bin --nm out/navanav.nm.txt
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

# every source file the payload is built from; the ONE below is the only one navv33 changed
CHANGED = ("navanav.c",)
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
    ap.add_argument("--elf", default=str(HERE / "out" / "navv33.elf"))
    ap.add_argument("--bin", default=str(HERE / "out" / "navv33.bin"))
    ap.add_argument("--sealed", default=str(HERE / "out" / "navv33.sealed.bin"))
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
    print("\nB the diff map: ONE file changed, every other source is navv32's")
    for name in SOURCES:
        mine, theirs = HERE / name, GX9 / "navv32" / name
        if not mine.exists():
            ck(False, "B: %s exists" % name)
            continue
        same = theirs.exists() and norm(mine) == norm(theirs)
        if name in CHANGED:
            ck(not same, "B: %-16s CHANGED (navv32's differs)" % name)
        else:
            ck(same, "B: %-16s == navv32/%-16s" % (name, name),
               "" if same else "sha %s vs %s" % (sha(mine)[:12],
                                                 sha(theirs)[:12] if theirs.exists() else "-"))
    changed_on_disk = sorted(f for f in SOURCES if (HERE / f).exists() and
                             (GX9 / "navv32" / f).exists() and
                             norm(HERE / f) != norm(GX9 / "navv32" / f))
    ck(changed_on_disk == sorted(CHANGED), "B: exactly the one declared file differs",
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
    print("\nD the CFG contract: LUTSLOT / LUTNAME0..7, default slot 0, no key = navv32")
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
    print("\nF RAM: the .bss budget and the navv32 -> navv33 growth")
    bss_start = syms["__bss_start"][1]
    end = syms["_end"][1]
    bss = end - bss_start
    ck(end <= SLOT_END, "F: _end 0x%08X stays below memplan slot_end 0x%08X (headroom %d B)"
       % (end, SLOT_END, SLOT_END - end))
    szp = HERE / "out" / "navanav.size.txt"
    size = szp.read_text(encoding="utf-8") if szp.exists() else ""
    m = re.search(r"(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", size)
    ck(bool(m), "F: llvm-size's section table is available", (size or "").strip()[-60:])
    p28 = GX9 / "navv32" / "out" / "navanav.size.txt"
    if m and p28.exists():
        text, data, bss_sz = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m28 = re.search(r"(\d+)\s+(\d+)\s+(\d+)", p28.read_text(encoding="utf-8"))
        if m28:
            t28, d28, b28 = (int(m28.group(1)), int(m28.group(2)), int(m28.group(3)))
            print("     navv32: text %d data %d bss %d" % (t28, d28, b28))
            print("     navv33: text %d data %d bss %d   (+%d / +%d / +%d)"
                  % (text, data, bss_sz, text - t28, data - d28, bss_sz - b28))
            ck(data - d28 == 0,
               "F: .data does not grow: the detector's state and the three cfg words are .bss "
               "(navv32's string tables are untouched)", "+%d B" % (data - d28))
            ck(data <= DATA_SLOT, "F: .data stays inside its 8 KiB slot", data)
            ck(bss_sz - b28 < 0x300, "F: the detector state (hstate) + three cfg words cost "
               "< 768 B of .bss", bss_sz - b28)
            # navv31 dropped three hstate words (away_idle/away_held/away_want_n) and added
            # twelve, and cfg grew by AWAYDB/AWAYBOTH/AWAYLOG: a net +9 u32 of state + 3 cfg u32.
            ck(bss_sz - b28 >= 48, "F: ... and at least the net +9 detector words + 3 cfg words",
               bss_sz - b28)
            ck(0 < text - t28 < 0x1000, "F: the merged detector costs less than 4 KiB of .text",
               text - t28)
            ck(abs(bss_sz - bss) <= 8,
               "F: the section table and the symbol table agree on .bss (<=8 B padding)",
               "%d/%d" % (bss_sz, bss))

    # ---- G the LUT modules --------------------------------------------------------------------
    print("\nG the LUT modules: the merge touched NO LUT file")
    for f in ("lut3d_lite.c", "lut3d_lite.h", "lut_relay.S", "lut9.c", "lut9.h", "lut_str.c",
              "lut_str.h", "lut_cfg.c", "lut_cfg.h"):
        ck(norm(HERE / f) == norm(GX9 / "navv32" / f), "G: %s is byte-identical to navv32's" % f)
    ck(norm(HERE / "lut_relay.S") == norm(GX9 / "navv20" / "lut_relay.S"),
       "G: the relay is byte-identical to navv20's (navv21/navv32 never touched it)")
    ck(norm(HERE / "lut_hook.c") == norm(GX9 / "navv32" / "lut_hook.c"),
       "G: lut_hook.c is navv32's byte for byte (the slot loader is untouched)")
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
       "H: slot mode signs with the content hash, navv32's path keeps the header serial")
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
       "H: a card with no slot keeps navv32's exact read (header serial)")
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


    # ---- K the AWAY detector (navv31's fix, merged) ------------------------------------------
    print("\nK the AWAY detector: press edge, masked bit, LEVEL hold, recorded-not-obeyed pixel")
    ck("#define AWAY_ACT_TAP       1u" in src and "#define AWAY_ACT_EXIT      3u" in src,
       "K: the action set is TAP/EXIT (the release is not an action any more)")
    for gone in ("AWAY_ACT_MENU_ON", "AWAY_ACT_MENU_OFF", "away_want_n", "away_idle"):
        ck(gone not in src, "K: %s is gone from the source" % gone)
    act = branch_body(src, "static u32 away_key_act(u32 kw)\n{")
    ck("u32 on = ((kw & st.away_key) != 0u) ? 1u : 0u;" in act,
       "K: the sample is judged as a BIT (kw & away_key), never as a word")
    ck("kw ==" not in act and "kw !=" not in act,
       "K: away_key_act() contains no whole-word comparison")
    ck("if (on != st.away_raw) {" in act and "st.away_cnt = 0u;" in act,
       "K: a level CHANGE restarts the debounce")
    ck("if (st.away_lvl != st.away_raw && st.away_cnt >= st.away_db) {" in act,
       "K: the debounced level flips only after away_db agreeing samples (AWAYDB)")
    ck("return AWAY_ACT_TAP;" in act and act.count("return AWAY_ACT_TAP;") == 1,
       "K: exactly one TAP return, on 0 -> 1")
    ck("st.away_arm = 1u;" in act and "st.away_fn2ms = (u32)(now - st.away_press_t);" in act,
       "K: 1 -> 0 only re-arms the detector and measures the press")
    # the release branch must not be able to return an action
    rel = act[act.index("} else {", act.index("if (st.away_lvl)")):]
    rel = rel[:rel.index("\n    }") + 6] if "\n    }" in rel else rel
    ck("return AWAY_ACT" not in rel, "K: the release branch returns no action (re-arm only)",
       rel.strip().splitlines()[-1][:60] if rel.strip() else "")
    ck("if (st.away_hold && (int)(now - st.away_press_t) >= (int)EXIT_HARD_MS) {" in act,
       "K: the 2 s decision runs on the LEVEL (a missed sample cannot lose it)")
    ck(act.count("return AWAY_ACT_EXIT;") == 1, "K: exactly one EXIT return")
    tm = branch_body(src, "static u32 away_try_menu(void)\n{")
    ck("if (front_looks_like_pixels(" not in tm and
       "st.away_pix = front_looks_like_pixels(r.front, r.stride);" in tm,
       "K: the install-time pixel heuristic is RECORDED, not obeyed")
    ck("if (cfg.awayboth && r.back && r.back != r.front) {" in tm,
       "K: AWAYBOTH composes the other half of the scan-out pair")
    ck("return 1u;" in tm, "K: a readable record is always paint-able (no silent swallow)")
    ck(src.count("static u32 away_take_for_exit(void)") == 1,
       "K: away_take_for_exit() defined once (the notice needs a frame first)")
    ck(src.count("static void away_notice_both(void)") == 1,
       "K: away_notice_both() defined once")
    ck("!st.away_menu && !st.released) ? 1u : 0u;" in src,
       "K: a released flight is not in pass-through any more (away_pass_state)")
    ck(src.count("static void away_beacon_write(void)") == 2 and
       src.count("static void away_beacon_write(void)\n{") == 1,
       "K: one beacon writer (a forward declaration for the watchdog + one definition)")
    wd = branch_body(src, "__attribute__((noinline, used)) void nova_wd_tick(void)\n{")
    ck("if (st.away_bcn && cfg.away && cfg.awaylog && !st.released) {" in wd and
       "away_beacon_write();" in wd,
       "K: the WATCHDOG task is what writes the beacon (never the display callback)")
    bl = branch_body(src, "static void away_beacon_write(void)\n{")
    ck('p_file_write(AWAY_BCN_PATH, b, n)' in bl, "K: the beacon is one truncating file write")
    ck(src.count("p_file_write(AWAY_BCN_PATH") == 1, "K: ... and it is the only call site")
    ck('sb_s(&t, "NAVV33 away=1 state=")' in bl and 'sb_s(&t, " fn2ms=")' in bl and
       'sb_s(&t, " pix=0x")' in bl,
       "K: the beacon carries the whole story of one press")
    ck("if (lut3d_slot_cfg()) {" in bl and 'sb_s(&t, " lutslot=")' in bl,
       "K: ... plus the slot, when the card is a multi-LUT card")
    ck(bl.index('" lutslot="') < bl.index('" tap="'),
       "K: on a slot card the slot fields come BEFORE the counters, so they survive truncation")
    ck("if (n >= (u32)sizeof b - 1u) b[n - 1u] = '\\n';" in bl,
       "K: a full buffer still leaves ONE newline-terminated line")
    for tok_ in ("awaytap=", "awayseen=", "awayfn2=", "awaypix=0x", "awaydb=", "awayboth=",
                 "awaylog="):
        ck(src.count('sb_s(&s, " %s")' % tok_) == 1,
           "K: %s is printed from exactly one place in the summary" % tok_)
    ck("if (!st.away || st.released) sb_s(&s, \"off\");" in src,
       "K: a released flight logs awaystate=off, not a stale 'pass'")
    ck(src.count("if (cfg.awaylog && --st.logper == 0u) {") == 1,
       "K: the PASS branch rewrites the summary every LOG_PERIOD_FRAMES (AWAYLOG=1)")
    ck("st.away_db = cfg.awaydb;" in src and "st.away_arm = st.away_lvl ? 0u : 1u;" in src,
       "K: the detector is seeded from the key word latched at install")
    ck("#define AWAY_DB_MAX     8u" in src and "#define AWAY_MENU_MS    3000u" in src,
       "K: the two bounds are named constants")

    # ---- L the merge boundary -----------------------------------------------------------------
    print("\nL the merge boundary: navv31's rows-from-section rule, gated; navv32's slot row kept")
    vs = branch_body(src, "static void v21_looks_sync(void)\n{")
    ck("if (lut3d_slot_cfg()) {" in vs and "lut3d_menu_state(&lon, &lsel);" in vs,
       "L: navv32's engine-state sync for a slot card is still there")
    ck("if (cfg.away && st.away_lut) own = 1u;" in vs,
       "L: navv31's section authority applies to an AWAY flight whose arm landed")
    ck("u32 mode, own = 0u;" in vs and "if (own) {" in vs and
       "mode = lut3d_section_mode(1u);" in vs,
       "L: the section is consulted only under that gate")
    ck(vs.index("if (own) {") < vs.index("mode = lut3d_section_mode(1u);") and
       vs.index("if (lut3d_slot_cfg()) {") < vs.index("if (own) {"),
       "L: slot sync -> section refinement -> strength row -> slot row, in that order")
    ck("if (mode == 7u) { (void)ui_value_set(0, 1); (void)ui_value_set(1, 1); }" in vs and
       "else if (mode == 0u) { (void)ui_value_set(0, 0); }" in vs,
       "L: mode 7 = our card table (On/Card), mode 0 = off; any other mode leaves the row alone")
    ck(vs.count("(void)ui_value_set(3, (int)lut3d_slot());") == 1,
       "L: row 3 is synced once, to the module's slot")
    ck("if (ui_row_count() < 4) return;" in vs,
       "L: the four-row page is required before any of this runs")
    ck(src.count("if (lut3d_slot_cfg()) v21_looks_sync();") == 0 and
       src.count("if (st.away_lut) v21_looks_sync();") == 1,
       "L: the install-time latch is ONE call, after the arm (navv31's place, navv32's gate gone)")
    ck(src.count("v21_looks_sync();") == 3,
       "L: three call sites: page enter, boot page, install arm",
       src.count("v21_looks_sync();"))
    lp = branch_body(src, "static void log_emit(u32 mode)\n{")
    ck('away=1")' in lp and "if (cfg.away) {" in lp and
       lp.index("if (cfg.away) {") < lp.index('away=1")'),
       "L: the whole AWAY log block is inside if (cfg.away) in log_emit()")
    ck(src.count("if (cfg.away && !cfg.lutprobe && st.lutinst && lut3d_card_ok()) {") == 1,
       "L: the auto-arm condition is navv28's, unchanged")
    ck(src.count("if (own) {") == 1 and src.count("mode == 7u") == 1,
       "L: exactly one place turns the section mode into rows (the Looks sync)",
       "%d/%d" % (src.count("if (own) {"), src.count("mode == 7u")))

    # ---- M no lost capability -----------------------------------------------------------------
    print("\nM both branches' keys and paths are wired")
    for k, rng in (("AWAYDB", "0u, AWAY_DB_MAX"), ("AWAYBOTH", "0u, 1u"), ("AWAYLOG", "0u, 1u")):
        ck('key_match(cfgbuf, i, "%s")' % k in src, "M: navv31's %s is parsed" % k)
        ck("cfg_num(cfgbuf, i, k, %s, &cfg.%s)" % (rng, k.lower()) in src,
           "M: %s is range-checked %s" % (k, rng))
    for k, dst in (("LUTSLOT", "lutslot"), ("LUTNAME", "lutname")):
        ck('key_match(cfgbuf, i, "%s")' % k in src, "M: navv32's %s is parsed" % k)
    i_db = src.index('key_match(cfgbuf, i, "AWAYDB")')
    i_key = src.index('key_match(cfgbuf, i, "AWAYKEY")')
    i_away = src.index('key_match(cfgbuf, i, "AWAY")')
    i_lut = src.index('key_match(cfgbuf, i, "LUTSLOT")')
    ck(i_lut < i_db < i_key < i_away,
       "M: prefix-sensitive order: LUTSLOT/LUTNAME, AWAYDB/BOTH/LOG, AWAYKEY, AWAY",
       "%d/%d/%d/%d" % (i_lut, i_db, i_key, i_away))
    ck("cfg.awaydb = 0u;" in src and "cfg.awayboth = 1u;" in src and "cfg.awaylog = 1u;" in src,
       "M: navv31's defaults are 0/1/1")
    ck("cfg.lutslot = 0u;" in src and "cfg.lutslot_set = 0u;" in src,
       "M: navv32's slot default is 0 and 'spelled' is false")
    ck(src.count("lut3d_slot_set(slot)") == 1 and
       src.count("rc = lut3d_slot_set(slot);") == 1,
       "M: the slot switch has exactly one caller (the Looks row)")
    ck(src.count("rc = lut3d_menu_apply(lon, lsel);") == 1,
       "M: the slot switch applies through the existing menu path, once")
    ck(src.count("static u32 nova_exit_service(void)") == 1 and
       src.count("nova_exit_service();") >= 2,
       "M: one exit service, driven from the display branch(es)")
    ck("lut3d_slot_cfg()" in src and 'sb_s(&s, " lutslot=");' in src,
       "M: the log still reports the slot for a slot card")
    ck(lh.count("u32 lut3d_slot_set(u32 slot)") == 1 and
       lh.count("static u32 load_slot(u32 slot)") == 1,
       "M: the slot loader is still navv32's single implementation")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d static checks: one changed file, one release path, navv32's slot row and "
          "content-hash signature intact, navv31's press-edge detector / beacon / section-driven "
          "Looks rows merged behind the AWAY and slot gates, and neither branch's CFG keys lost."
          % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
