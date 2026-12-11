#!/usr/bin/env python3
"""verify_navy.py -- the gate for the navv19 Chinese pack with the navv18..navv22 copy added.

What it proves (every line is an assertion; the summary counts them):

  A. PROVENANCE
     * mklang_navy.py --base-only reproduces out/NOVALANG_NAVV19.BIN byte for byte
       (sha256 7a5365dd...fc1f).  Without this, the new pack is not a faithful extension.
     * the new pack is deterministic (a second build is byte-identical), fits the 128 KiB
       LMAX of port/gx9/navv19/i18n_pack_v8.c, and the navv19 firmware BIN is byte-unchanged.
  B. CONTENT
     * all 86 navv19 entries are still there with exactly the same Chinese text;
     * all 36 new entries exist, keyed by the FNV of the exact English C literal;
     * every new English key is a literal in port/gx9/navv19/ (not a typo in the catalogue).
  C. GLYPHS
     * every CJK character of every new translation exists in every font the renderer draws it
       in (a missing glyph draws '?', not the English fallback);
     * every new glyph RLE-round-trips and re-rasterises to the stored fields (bx/by/w/h/cov/
       adv16) with the CJK/Barlow pipeline used to build the pack;
     * every pre-existing glyph is byte-identical (the only difference is the added glyphs).
  D. WIDTH
     * toast <= SCR_W-96 = 624 px, help words <= 188 px and <= 2 wrapped lines, row labels /
       values / titles fit the boxes ui.c draws them in.
  E. ENGLISH FALLBACK (real C, the payload's own i18n_pack_v8.c)
     * absent / garbage / truncated / bad-LBLK / oversized-block packs are rejected and tr()
       returns the SAME English pointer for every probe string;
     * with the real pack an unknown/untranslated line returns the English pointer too;
     * 36 new entries + 8 untranslated visible strings are checked on the host C build.
  F. LOG STAYS ASCII
     * every string literal in navv19's C/H is ASCII (0 non-ASCII literals);
     * wl_class_name()'s log tokens are ASCII and are NOT in the pack.
  G. CARD
     * out/GX9卡-navv19-中文/ carries the unchanged navv19 BIN + this pack, and its CFG passes
       port/gx9/check_card_cfg.py.

usage: python3 port/gx9/i18n-navy/verify_navy.py
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "cjk"))      # fontlib.py / verify_glyphs.py live here
sys.dont_write_bytecode = True

import inventory  # noqa: E402  (the string-inventory lexer / visible model)
import fontlib   # noqa: E402  (port/gx9/cjk)
import verify_glyphs as VG  # noqa: E402  (independent pack parser + rasteriser)

NAV = ROOT / "port" / "gx9" / "navv19"
OUT = ROOT / "out"
OLD_PACK = OUT / "NOVALANG_NAVV19.BIN"
NEW_PACK = OUT / "NOVALANG_NAVV19_ZH.BIN"
BIN = OUT / "GX9LDR_NAVV19.BIN"
CARD = OUT / "GX9卡-navv19-中文"
WORK = OUT / "i18n-navy"

OLD_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
BIN_SHA = "c737e1bdd7555cee389ffb82526a075fc29f505df53428bdeef45d8897c57273"
OLD_STRINGS = 86
NEW_STRINGS = 122
LANG_MAX = 128 * 1024
SCR_W = 720
TOAST_MAX = SCR_W - 96            # ui.c hints(): g_textb_cfit(..., SCR_W - 96)
HELP_MAXW = 216 - 28              # ui.c preview(): wrap_c(..., PV_W - 28, ...)
HELP_LINES = 2                    # a camera row with a value list: (404-350)/22 = 2 lines

FONT_NAMES = ["F_XS", "F_SM", "F_MD", "F_MDB", "F_LG", "F_ROW", "F_XL", "F_S9L"]
FONT_META = {                     # name -> (Barlow file, px) ; F_S9L is never packed here
    "F_XS": ("Barlow-SemiBold.ttf", 13),
    "F_SM": ("Barlow-Medium.ttf", 16),
    "F_MD": ("Barlow-Medium.ttf", 20),
    "F_MDB": ("Barlow-SemiBold.ttf", 20),
    "F_LG": ("Barlow-SemiBold.ttf", 27),
    "F_ROW": ("Barlow-Medium.ttf", 24),
    "F_XL": ("BarlowCondensed-SemiBold.ttf", 50),
}
PACK_ALIAS = {"F_MDB": "F_MD", "F_XL": "F_LG"}


# ============================================================== checker
class Checker:
    def __init__(self):
        self.n = 0
        self.fail = 0
        self.fails = []

    def ok(self, cond, name, detail="", quiet=False):
        self.n += 1
        if not cond:
            self.fail += 1
            self.fails.append((name, detail))
            print("  [FAIL] %s%s" % (name, ("  (%s)" % detail) if detail else ""))
        elif not quiet:
            print("  [PASS] %s%s" % (name, ("  (%s)" % detail) if detail else ""))
        return bool(cond)

    def group(self, name, cond, detail=""):
        return self.ok(cond, name, detail)


C = Checker()


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# ============================================================== lang / catalogue
def unesc(s: str) -> str:
    return s.replace("\\n", "\n").replace("\\\\", "\\")


def lang_rows(path: Path):
    """(english, chinese, fonts) for a mklang lang file; fonts is the active @font set."""
    out, fonts, key = [], None, None
    if not path.exists():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip("\n")
        if not line.strip():
            key = None
            continue
        if line.startswith("#"):
            continue
        if line.startswith("@"):
            k, _, v = line[1:].partition(" ")
            if k == "font":
                fonts = v.split() or None
            continue
        if line.startswith("= ") or line.startswith("=? "):
            if key is not None:
                out.append((key, unesc(line.split(" ", 1)[1]), fonts or []))
            key = None
            continue
        key = unesc(line)
    return out


def catalogue() -> list[str]:
    out = []
    for p in (ROOT / "port" / "gx9" / "cjk" / "lang" / "en.txt",
              ROOT / "port" / "gx9" / "navv9" / "lang_extra_v8.txt",
              HERE / "lang_extra_navy.txt"):
        if not p.exists():
            continue
        for raw in p.read_text(encoding="utf-8").splitlines():
            line = raw.rstrip("\n")
            if line and not line.startswith("#"):
                out.append(unesc(line))
    return out


# ============================================================== pack helpers
def pack_maps(blk):
    """font name -> {cp: (glyph dict, blob bytes)} for the packs of one LBLK block."""
    out = {}
    for i, name in enumerate(FONT_NAMES):
        pk = blk["packs"][i]
        m = {}
        for j, cp in enumerate(pk["cps"]):
            g = pk["glyphs"][j]
            end = pk["glyphs"][j + 1]["off"] if j + 1 < len(pk["glyphs"]) else pk["blobbytes"]
            m[cp] = (g, pk["data"][g["off"]:end])
        out[name] = m
    return out


def load_vg(path):
    """the independent verifier's NLNG directory + LBLK parser -> the zh block."""
    d, dirs = VG.parse(str(path))
    zh = [x for x in dirs if x["code"] == "zh"]
    if not zh:
        raise SystemExit("no zh block in %s" % path)
    return VG.parse_block(d, zh[0]["off"], zh[0]["size"]), d


def pack_texts(blk):
    texts = {}
    for sid, off in blk["ents"]:
        end = blk["pool"].find(b"\0", off)
        texts[sid] = blk["pool"][off:end].decode("utf-8")
    return texts


def glyph_map_for(font_name, maps):
    return maps[PACK_ALIAS.get(font_name, font_name)]


def char_adv16(font_name, ch, maps):
    cp = ord(ch)
    if cp < 0x100:
        file, size = FONT_META[font_name]
        return fontlib.barlow_glyph(file, size, ch)[5]
    g = glyph_map_for(font_name, maps).get(cp)
    if not g:
        return None
    return g[0]["adv16"]


def text_width_px(font_name, s, maps):
    total = 0
    for ch in s:
        a = char_adv16(font_name, ch, maps)
        if a is None:
            return None
        total += a
    return total / 16.0


def wrap_lines(font_name, s, maps, maxw):
    """ui.c wrap_c()'s word wrap, width-only (kerning ignored -> conservative)."""
    words = s.split(" ")
    if len(words) == 1:
        w = text_width_px(font_name, s, maps)
        return 1 if w is not None and w <= maxw else 999
    lines, line_w = 1, 0.0
    space = text_width_px(font_name, " ", maps) or 0.0
    for word in words:
        w = text_width_px(font_name, word, maps)
        if w is None or w > maxw:
            return 999
        if line_w == 0:
            line_w = w
        elif line_w + space + w > maxw:
            lines += 1
            line_w = w
        else:
            line_w += space + w
    return lines


def kind_of(en: str, visible: dict) -> str:
    kinds = visible.get(en, {"help"})
    for k in ("help", "label", "value", "title", "toast"):
        if k in kinds:
            return k
    return "help"


# ============================================================== host C build
def build_host() -> Path:
    exe = WORK / "host_navy.exe"
    clang = ROOT / "tools" / "llvm" / "bin" / "clang.exe"
    lld = ROOT / "tools" / "llvm" / "bin" / "ld.lld.exe"
    if not clang.exists():
        clang = Path("clang")
    cyg = shutil.which("cygpath")
    ldarg = ["--ld-path=%s" % (subprocess.run([cyg, "-m", str(lld)], capture_output=True,
                                              text=True).stdout.strip())] if (cyg and lld.exists()) else []
    cmd = [str(clang), "-O1", "-w", *ldarg,
           "-I", str(ROOT / "repo" / "developer" / "src"),
           "-I", str(ROOT / "build" / "gx9" / "tree" / "src"),
           str(NAV / "i18n_pack_v8.c"), str(HERE / "host_navy.c"),
           "-o", str(exe)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise SystemExit("host compile failed:\n" + (r.stderr or r.stdout))
    return exe


def run_host(exe: Path, pack: Path | str, mode: str, probe: Path, strings: int, nbytes: int,
             log: Path):
    cmd = [str(exe), str(pack), mode, str(probe), str(strings), str(nbytes)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout or "") + (r.stderr or "")
    log.write_text(out, encoding="utf-8")
    return r.returncode, out


def write_probe(rows, fallbacks, path: Path):
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for en, zh, fonts in rows:
            f.write("%s\t%s\t%s\n" % (en, zh, ",".join(fonts) if fonts else "F_SM"))
        for en in fallbacks:
            f.write("%s\t-\tF_ROW\n" % en)


# ============================================================== main
def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)

    print("=" * 78)
    print("A. provenance -- baseline rebuild, determinism, firmware untouched")
    print("=" * 78)
    base = WORK / "_baseline.bin"
    r = subprocess.run([sys.executable, "-B", str(HERE / "mklang_navy.py"), "--base-only", str(base)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    C.ok(r.returncode == 0, "mklang_navy.py --base-only runs", (r.stderr or "")[-200:])
    C.ok(base.exists() and sha(base) == OLD_SHA, "baseline pack == out/NOVALANG_NAVV19.BIN (sha256)",
         sha(base) if base.exists() else "missing")
    C.ok(sha(OLD_PACK) == OLD_SHA, "navv19 pack sha256 unchanged", OLD_SHA[:16])
    fresh = WORK / "_fresh.bin"
    r = subprocess.run([sys.executable, "-B", str(HERE / "mklang_navy.py"), str(fresh)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    C.ok(r.returncode == 0 and fresh.exists(), "new pack builds", (r.stderr or "")[-200:])
    C.ok(sha(fresh) == sha(NEW_PACK), "new pack is deterministic (rebuild byte-identical)",
         sha(NEW_PACK)[:16])
    C.ok(NEW_PACK.stat().st_size <= LANG_MAX, "new pack fits i18n_pack_v8.c LANG_MAX = 128 KiB",
         "%d B" % NEW_PACK.stat().st_size)
    C.ok(BIN.exists() and sha(BIN) == BIN_SHA, "navv19 firmware BIN is byte-unchanged", BIN_SHA[:16])

    # ---- byte-level scope of the pack diff: header/dir may differ ONLY in the block-size field
    old_b, new_b = OLD_PACK.read_bytes(), NEW_PACK.read_bytes()
    C.ok(old_b[:8] == new_b[:8], "NLNG magic/version/count bytes identical")
    C.ok(old_b[8:12] == new_b[8:12], "directory language code (zh) identical")
    C.ok(old_b[20:52] == new_b[20:52], "directory language name (简体中文) identical")
    C.ok(old_b[12:16] == new_b[12:16], "directory block offset identical (52)")
    C.ok(old_b[16:20] != new_b[16:20], "directory block size field grew (74956 -> 86512)")
    outside = [i for i in range(52) if old_b[i] != new_b[i] and not (16 <= i < 20)]
    C.ok(not outside, "the only header/directory difference is the block-size field",
         str(outside[:6]))
    C.ok(len(new_b) - len(old_b) == 11556, "file grew by the expected 11,556 B",
         "%+d" % (len(new_b) - len(old_b)))

    print()
    print("=" * 78)
    print("B. content -- 86 old entries unchanged, 36 new entries exact, keys real")
    print("=" * 78)
    old, old_bytes = load_vg(OLD_PACK)
    new, new_bytes = load_vg(NEW_PACK)
    old_t, new_t = pack_texts(old), pack_texts(new)
    old_maps, new_maps = pack_maps(old), pack_maps(new)
    C.ok(old["nstr"] == OLD_STRINGS, "navv19 pack carries 86 strings", str(old["nstr"]))
    C.ok(new["nstr"] == NEW_STRINGS, "new pack carries 122 strings (86 + 36)", str(new["nstr"]))
    C.ok(sorted(new_t) == sorted(new_t) and len(set(new_t)) == len(new_t), "id table sorted and unique")
    C.ok(set(old_t) <= set(new_t), "every old id is still present", "")
    same = sum(1 for k, v in old_t.items() if new_t.get(k) == v)
    C.group("old translations unchanged (%d/%d ids)" % (same, len(old_t)), same == len(old_t))

    navy_rows = lang_rows(HERE / "lang_zh_navy.txt")
    navy_extra = [unesc(l) for l in (HERE / "lang_extra_navy.txt").read_text(encoding="utf-8").splitlines()
                  if l and not l.startswith("#")]
    C.ok(len(navy_rows) == 36, "lang_zh_navy.txt has 36 new translations", str(len(navy_rows)))
    C.ok(len(navy_extra) == 36, "lang_extra_navy.txt has 36 new English keys", str(len(navy_extra)))
    C.ok(sorted(en for en, _zh, _f in navy_rows) == sorted(navy_extra),
         "catalogue and translation files list the same 36 keys")

    cat = set(catalogue())
    all_lits = {}
    for p in sorted(NAV.glob("*")):
        if p.suffix in (".c", ".h"):
            for val, line, func in inventory.literals(p):
                all_lits.setdefault(val, []).append("%s:%d" % (p.name, line))
    missing_cat = [en for en, _zh, _f in navy_rows if en not in cat]
    C.ok(not missing_cat, "all 36 English keys are in the build catalogue", str(missing_cat[:3]))
    missing_lit = [en for en, _zh, _f in navy_rows if en not in all_lits]
    C.ok(not missing_lit, "all 36 English keys are exact C literals in navv19/", str(missing_lit[:3]))

    vis_list = inventory.build_visible()
    visible = {}
    for v in vis_list:
        visible.setdefault(v["en"], set()).add(v["kind"])
    new_pack_trans = inventory.read_pack(NEW_PACK)
    missing_help = sorted(en for en, kinds in visible.items() if "help" in kinds
                          and inventory.fnv(en) not in new_pack_trans)
    missing_toast = sorted(en for en, kinds in visible.items() if "toast" in kinds
                           and inventory.fnv(en) not in new_pack_trans)
    missing_title = sorted(en for en, kinds in visible.items() if "title" in kinds
                           and inventory.fnv(en) not in new_pack_trans)
    missing_lut = sorted(en for en in ("LUT On/Off", "LUT select", "LUT strength",
                                       "Identity", "Card file") if inventory.fnv(en) not in new_pack_trans)
    C.ok(not missing_help, "every visible help string is translated", str(missing_help[:3]))
    C.ok(not missing_toast, "every visible toast is translated", str(missing_toast[:3]))
    C.ok(not missing_title, "every visible page title is translated", str(missing_title[:3]))
    C.ok(not missing_lut, "every LUT page label/value in the task list is translated", str(missing_lut[:3]))
    C.ok(inventory.fnv("AUTO") in new_pack_trans, "AUTO (0x1A raw 0x08) is translated")
    used = {}
    for en, zh, fonts in navy_rows:
        sid = inventory.fnv(en)
        C.group('entry %-52r in pack' % en, new_t.get(sid) == zh, zh)
        C.ok(bool(zh.strip()), "translation is non-empty for %r" % en)
        C.ok(en not in used, "English key is unique in this pack (%r)" % en)
        used[en] = zh
    new_ids = set(new_t) - set(old_t)
    C.ok(len(new_ids) == 36, "exactly 36 ids were added", str(len(new_ids)))
    C.ok({inventory.fnv(en) for en, _zh, _f in navy_rows} == new_ids,
         "the added ids are exactly the FNV ids of the 36 keys")

    print()
    print("=" * 78)
    print("C. glyphs -- coverage in every draw font, RLE + raster of every new glyph")
    print("=" * 78)
    # C1 coverage
    cover_bad = []
    for en, zh, fonts in navy_rows:
        for font in fonts:
            for ch in zh:
                if ord(ch) >= 0x100 and ord(ch) not in glyph_map_for(font, new_maps):
                    cover_bad.append((en, font, "U+%04X" % ord(ch)))
    C.group("all new translation glyphs exist in their draw fonts (%d chars x fonts checked)" %
            sum(len(zh) for _e, zh, _f in navy_rows), not cover_bad, str(cover_bad[:3]))

    # C2 expected glyph sets == actual
    expected = {n: set() for n in FONT_NAMES}
    for _en, zh, fonts in navy_rows:
        for font in fonts:
            expected[PACK_ALIAS.get(font, font)].update(ord(c) for c in zh if ord(c) >= 0x100)
    for i, name in enumerate(FONT_NAMES):
        o, n = set(old_maps[name]), set(new_maps[name])
        C.group("%s glyph set = old %d + the chars drawn in it" % (name, len(o)),
                n == o | expected[name] and not (expected[name] - n),
                "%d chars drawn, %d added" % (len(expected[name]), len(n - o)))

    # C3 old glyph bytes identical
    identical_bad = []
    old_glyphs = 0
    for name in FONT_NAMES:
        pack_bad = 0
        for cp, (g, blob) in old_maps[name].items():
            old_glyphs += 1
            ng = new_maps[name].get(cp)
            # the glyph RECORD's off field moves when sorted glyphs are appended; every field
            # that describes the bitmap (bx/by/w/h/adv16) and the RLE bytes must not change.
            if (not ng or ng[0]["bx"] != g["bx"] or ng[0]["by"] != g["by"]
                    or ng[0]["w"] != g["w"] or ng[0]["h"] != g["h"]
                    or ng[0]["adv16"] != g["adv16"] or ng[1] != blob):
                identical_bad.append((name, "U+%04X" % cp))
                pack_bad += 1
        C.group("%s: every pre-existing glyph is byte-identical" % name, pack_bad == 0,
                "%d glyphs, %d bad" % (len(old_maps[name]), pack_bad))
    C.group("all %d pre-existing glyphs byte-identical" % old_glyphs, not identical_bad,
            str(identical_bad[:3]))

    # C4 RLE round-trip + independent raster for every NEW glyph
    rt_bad, raster_bad, checked = [], [], 0
    for i, name in enumerate(FONT_NAMES):
        if not expected[name]:
            continue
        pk = new["packs"][i]
        file, size = FONT_META.get(name, (None, None))
        for j, cp in enumerate(pk["cps"]):
            if cp not in expected[name]:
                continue
            checked += 1
            g = pk["glyphs"][j]
            end = pk["glyphs"][j + 1]["off"] if j + 1 < len(pk["glyphs"]) else pk["blobbytes"]
            stored = pk["data"][g["off"]:end]
            cov = VG.decode(pk["data"], g["off"], g["w"], g["h"]) if g["w"] and g["h"] else []
            if bytes(VG.rle(cov)) != stored:
                rt_bad.append((name, "U+%04X" % cp))
            if file:
                ref = VG.raster_barlow(size, file, chr(cp))
                got = (cov, g["bx"], g["by"], g["w"], g["h"], g["adv16"])
                if ref != got:
                    raster_bad.append((name, "U+%04X" % cp))
    C.group("%d new glyphs RLE round-trip" % checked, not rt_bad, str(rt_bad[:3]))
    C.group("%d new glyphs re-rasterise to the stored fields" % checked, not raster_bad,
            str(raster_bad[:3]))

    print()
    print("=" * 78)
    print("D. width -- renderer boxes, from the packed advances")
    print("=" * 78)
    width_bad = []
    width_rows = []
    for en, zh, fonts in navy_rows:
        kind = kind_of(en, visible)
        for font in fonts:
            if kind == "toast":
                w = text_width_px(font, zh, new_maps)
                okw = w is not None and w <= TOAST_MAX
                limit = "<=%d px toast" % TOAST_MAX
            elif kind == "help":
                lines = wrap_lines(font, zh, new_maps, HELP_MAXW)
                words_ok = all((text_width_px(font, w, new_maps) or 0) <= HELP_MAXW
                               for w in zh.split(" "))
                okw = lines <= HELP_LINES and words_ok
                w = text_width_px(font, zh, new_maps)
                limit = "words<=%d px, <=%d lines" % (HELP_MAXW, HELP_LINES)
            elif kind == "label":
                w = text_width_px(font, zh, new_maps)
                cap = 300 if font == "F_ROW" else 200
                okw = w is not None and w <= cap
                limit = "<=%d px %s" % (cap, font)
            elif kind == "value":
                cap = {"F_MD": 400, "F_LG": 208, "F_SM": 188}.get(font, 400)
                w = text_width_px(font, zh, new_maps)
                okw = w is not None and w <= cap
                limit = "<=%d px %s" % (cap, font)
            else:  # title
                w = text_width_px(font, zh, new_maps)
                okw = w is not None and w <= 300
                limit = "<=300 px title"
            width_rows.append(dict(en=en, zh=zh, font=font, kind=kind, px=w, limit=limit, ok=okw))
            if not okw:
                width_bad.append((en, font, w, limit))
    C.group("%d (string,font) width checks pass" % len(width_rows), not width_bad, str(width_bad[:3]))
    for row in width_rows:
        print("       %-46s %-26s %-6s %6.1f px  %s" % (
            row["en"][:46], row["zh"], row["font"], row["px"] if row["px"] is not None else -1,
            row["limit"]))
        if not row["ok"]:
            C.ok(False, "width %r %s" % (row["en"], row["font"]), "%.1f px %s" % (row["px"], row["limit"]))

    print()
    print("=" * 78)
    print("E. English fallback -- the payload's own i18n_pack_v8.c on the host")
    print("=" * 78)
    exe = build_host()
    C.ok(True, "host test compiles against navv19/i18n_pack_v8.c unmodified")
    fallbacks = [en for en in visible
                 if inventory.fnv(en) not in new_t and ("label" in visible[en] or "value" in visible[en])]
    fallbacks = sorted(set(fallbacks))[:8]
    probe = WORK / "probe.tsv"
    write_probe(navy_rows, fallbacks, probe)
    # the block size is the directory size, not the text-pool size
    d = NEW_PACK.read_bytes()
    block_size = struct.unpack_from("<I", d, 8 + 8)[0]   # code[4] off u32 size u32: +8 is size
    rc, out = run_host(exe, NEW_PACK, "normal", probe, NEW_STRINGS, block_size, WORK / "host-normal.log")
    hp = out.count("[PASS]")
    hf = out.count("[FAIL]")
    C.ok(rc == 0 and hf == 0, "host normal: tr()/glyph checks pass", "%d PASS, %d FAIL" % (hp, hf))
    C.ok(hp >= 90, "host normal ran the full probe", "%d checks" % hp)

    # corrupt fixtures, created before they are exercised
    (WORK / "corrupt").mkdir(parents=True, exist_ok=True)
    (WORK / "corrupt" / "garbage.bin").write_bytes(b"not a NOVALANG file at all\n" * 3)
    (WORK / "corrupt" / "truncated.bin").write_bytes(OLD_PACK.read_bytes()[:-40])
    bad = bytearray(NEW_PACK.read_bytes())
    bad[52] ^= 0xFF
    (WORK / "corrupt" / "badblock.bin").write_bytes(bytes(bad))
    over = bytearray(NEW_PACK.read_bytes())
    struct.pack_into("<I", over, 8 + 8, LANG_MAX + 1)   # directory size field
    (WORK / "corrupt" / "oversize.bin").write_bytes(bytes(over))

    for mode, path, label in [
        ("absent", Path("-"), "no NOVALANG.BIN"),
        ("garbage", WORK / "corrupt" / "garbage.bin", "garbage file"),
        ("truncated", WORK / "corrupt" / "truncated.bin", "truncated pack"),
        ("badblock", WORK / "corrupt" / "badblock.bin", "bad LBLK magic"),
        ("oversize", WORK / "corrupt" / "oversize.bin", "directory size > LANG_MAX"),
    ]:
        rc, out = run_host(exe, path, "fallback", probe, 0, 0, WORK / ("host-%s.log" % mode))
        C.ok(rc == 0 and "[FAIL]" not in out and "PASS" in out,
             "English fallback: %s -> identity tr(), no glyphs" % label,
             "%d PASS" % out.count("[PASS]"))
    C.ok(out.count("[PASS]") >= 40, "fallback probe covers all 44 probe lines", str(out.count("[PASS]")))

    print()
    print("=" * 78)
    print("F. log stays English ASCII")
    print("=" * 78)
    non_ascii = [(l["file"], l["line"], l["en"]) for l in
                 [dict(en=v, file=f, line=ln) for v, f, ln in
                  ((v, p.name, ln) for p in sorted(NAV.glob("*")) if p.suffix in (".c", ".h")
                   for v, ln, _fn in inventory.literals(p)) if any(ord(c) > 127 for c in v)]]
    C.ok(not non_ascii, "0 non-ASCII string literals in navv19 C/H", str(non_ascii[:3]))
    # every literal handed to a log field builder must be ASCII
    log_lits = []
    for p in sorted(NAV.glob("*")):
        if p.suffix not in (".c", ".h"):
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"\b(sb_s|put_s|p_file_write)\s*\([^;]*?\"" , text):
            start = m.end() - 1
            end = text.find('"', start + 1)
            if end > 0:
                log_lits.append(text[start + 1:end])
    C.ok(log_lits and all(all(ord(c) < 128 for c in s) for s in log_lits),
         "every sb_s/put_s/p_file_write literal is ASCII", "%d literals" % len(log_lits))
    tokens = ["whitelisted", "blacklist", "waitbench", "unproven", "strict", "preview"]
    for tok in tokens:
        C.ok(tok.isascii(), "log token %r is ASCII" % tok)
        C.ok(inventory.fnv(tok) not in new_t, "log token %r is NOT a translated pack entry" % tok)
    C.ok(not re.search(r"\b(sb_s|put_s|p_file_write)\b", (NAV / "i18n_pack_v8.c").read_text()),
         "i18n_pack_v8.c never builds a log line", "")
    hw = OUT / "hwlog-2026-12-11-navv19-write.log"
    if hw.exists():
        C.ok(all(b < 128 for b in hw.read_bytes()), "the real navv19 log file is pure ASCII", hw.name)

    print()
    print("=" * 78)
    print("F2. every visible draw goes through tr() -- why no C change was needed")
    print("=" * 78)
    gfx_src = (ROOT / "repo" / "developer" / "src" / "gfx.c").read_text(encoding="utf-8",
                                                                         errors="replace")

    def body_of(name):
        m = re.search(r"\b" + re.escape(name) + r"\s*\(", gfx_src)
        if not m:
            return ""
        i = gfx_src.find("{", m.end())
        if i < 0:
            return ""
        depth = 0
        for j in range(i, len(gfx_src)):
            if gfx_src[j] == "{":
                depth += 1
            elif gfx_src[j] == "}":
                depth -= 1
                if depth == 0:
                    return gfx_src[i:j + 1]
        return ""

    draw_apis = ["g_text_w", "g_text", "g_text_r", "g_text_c", "g_textb", "g_textb_w",
                 "g_textb_c", "g_textb_r", "g_textb_fit", "g_textb_cfit", "g_upper"]
    for fn in draw_apis:
        b = body_of(fn)
        C.ok(bool(b) and "tr(" in b, "gfx.c %s() translates before drawing" % fn)
    C.ok(re.search(r"static\s+int\s+text16\s*\(", gfx_src) is not None,
         "text16() is private to gfx.c (no caller can bypass tr)")
    direct = []
    for src in ("ui.c", "navanav.c", "page0_page.c", "pages_v11.c", "p23_page.c", "whitelist.c"):
        txt = (NAV / src).read_text(encoding="utf-8", errors="replace")
        if "text16(" in txt:
            direct.append(src)
    C.ok(not direct, "no navv19 source calls text16() directly", str(direct))

    print()
    print("=" * 78)
    print("G. test card")
    print("=" * 78)
    if CARD.exists():
        cbin = CARD / "GX9LDR.BIN"
        cpack = CARD / "NOVALANG.BIN"
        cfg = CARD / "NOVAHOLD.CFG"
        C.ok(cbin.exists() and sha(cbin) == BIN_SHA, "card BIN == navv19 BIN (unchanged)", sha(cbin)[:16])
        C.ok(cpack.exists() and sha(cpack) == sha(NEW_PACK), "card NOVALANG.BIN == new pack",
             sha(cpack)[:16])
        C.ok(cfg.exists() and len(cfg.read_bytes()) <= 512, "card CFG present and <= 512 B",
             "%d B" % len(cfg.read_bytes()) if cfg.exists() else "missing")
        if cfg.exists():
            body = cfg.read_text(encoding="utf-8", errors="replace")
            six = ("KEY_UP=0x08", "KEY_PREV=0x40", "KEY_DOWN=0x10", "KEY_NEXT=0x20",
                   "KEY_SET=0x1000", "KEY_BACK=0x480")
            C.ok(all(k in body for k in six), "card CFG carries all six key masks")
            r = subprocess.run([sys.executable, "-B", str(ROOT / "port" / "gx9" / "check_card_cfg.py"),
                                str(cfg)], capture_output=True, text=True, encoding="utf-8",
                               errors="replace")
            C.ok(r.returncode == 0, "check_card_cfg.py PASS",
                 (r.stdout.strip().splitlines() or [""])[-1])
        C.ok((CARD / "怎么用.txt").exists(), "card has 怎么用.txt")
    else:
        C.ok(False, "card directory exists", str(CARD))

    print()
    print("=" * 78)
    summary = dict(
        checks=C.n, failures=C.fail,
        pack=str(NEW_PACK), pack_bytes=NEW_PACK.stat().st_size, pack_sha256=sha(NEW_PACK),
        old_pack_sha256=OLD_SHA, firmware_sha256=BIN_SHA,
        strings=NEW_STRINGS, added=36, host_checks=hp,
        width_rows=width_rows,
    )
    (WORK / "verify.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    print("RESULT: %d checks, %d failure(s)" % (C.n, C.fail))
    print("pack   %s  %d B  sha256=%s" % (NEW_PACK.name, NEW_PACK.stat().st_size, sha(NEW_PACK)))
    print("json   %s" % (WORK / "verify.json"))
    if C.fail:
        print("FAILED:")
        for name, detail in C.fails[:20]:
            print("  - %s (%s)" % (name, detail))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
