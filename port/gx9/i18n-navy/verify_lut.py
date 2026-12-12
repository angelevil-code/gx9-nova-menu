#!/usr/bin/env python3
"""verify_lut.py -- the gate for out/NOVALANG_NAVV34_ZH.BIN (navv19 zh pack + LUT/release copy).

Every line is an assertion; the summary counts them.

  A. PROVENANCE
     * mklang_lut.py --base122 reproduces out/NOVALANG_NAVV19_ZH.BIN byte for byte
       (sha256 a566cc28...10a9f).  Without that this wrapper is not a faithful extension.
     * the new pack is deterministic (a second build is byte-identical), fits the 128 KiB LANG_MAX
       of the payload's i18n_pack_v8.c, and the four released firmware BINs are byte-unchanged.
     * the ONLY header/directory byte that differs from the 122-entry pack is the block-size field.
  B. CONTENT
     * all 122 old entries are still there with exactly the same Chinese bytes;
     * the 23 new entries exist, keyed by the FNV of the exact English C literal, and each key is a
       literal in the version that draws it (11 in navv31/34/35, 12 more only in navv33);
     * both documented exclusions stay out ("Restored: CHECK" is only ever drawn with a " (n)"
       suffix, "NOVA 22" is a build tag) and are asserted to fall back to English.
  C. GLYPHS
     * every CJK character of every new translation exists in every font the renderer draws it in;
     * every pre-existing glyph is byte-identical (only additions are allowed);
     * every new glyph RLE-round-trips and re-rasterises from the TTF to the stored fields.
  D. WIDTH (from the packed advances, not estimates)
     * toast <= SCR_W-96 = 624 px, help words <= 188 px and <= 6 lines, labels/values/titles/notice
       fit the boxes ui.c draws them in.  Prints the widest (string, font) pair.
  E. ENGLISH FALLBACK (the payload's own i18n_pack_v8.c, unmodified, on the host)
     * absent / garbage / truncated / bad-LBLK / oversized packs are rejected and tr() then returns
       the SAME English pointer for every probe;
     * with the real pack, the 23 new lines translate and the documented-exclusion strings do not.
  F. LOG STAYS ASCII
     * 0 non-ASCII string literals in navv31/33/34/35; every log-builder literal is ASCII; the six
       wl_class_name() tokens are ASCII and are NOT pack entries; no new key is a log argument.
  G. UNTOUCHED TREES
     * every .c/.h/.S/.ld in the four delivery trees hashes the same as the manifest recorded before
       this round (port/gx9/i18n-navy/navv-src-sha256.txt).

usage: python3 port/gx9/i18n-navy/verify_lut.py
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "cjk"))
sys.dont_write_bytecode = True

import fontlib                    # noqa: E402  (port/gx9/cjk)
import inventory                  # noqa: E402  (lexer + pack reader)
import inventory_lut              # noqa: E402  (visible model for a navv3x tree)
import verify_navy as VN          # noqa: E402  (pack parser helpers, width/wrap, Checker)
import verify_glyphs as VG        # noqa: E402  (independent pack parser + rasteriser)

C = VN.C

NAV19 = ROOT / "port" / "gx9" / "navv19"
NAV31 = ROOT / "port" / "gx9" / "navv31"
NAV33 = ROOT / "port" / "gx9" / "navv33"
NAV34 = ROOT / "port" / "gx9" / "navv34"
NAV35 = ROOT / "port" / "gx9" / "navv35"
OUT = ROOT / "out"
OLD_PACK = OUT / "NOVALANG_NAVV19_ZH.BIN"      # 122 entries, the input of this round
NEW_PACK = OUT / "NOVALANG_NAVV34_ZH.BIN"      # 145 entries, this round's deliverable
WORK = OUT / "i18n-lut"

OLD_SHA = "a566cc281c90853b3445e1e69c6e93bde727113d1b9b1c196d2a89fe44410a9f"
BIN_SHA = {
    "navv31": "eb515cc6b893462e083189c3845cc799f3762f8140662f7e7692a4156dd20e0b",
    "navv33": "9d09847254fcda325ed48291a17e98f409cc673607f20dee0dd394d7b5bfd29d",
    "navv34": "ac918b7d505bc6c0d078c507ee39852632903bc442f1290aaad0f1a2fcfa6320",
    "navv35": "7856a7c00d738a5139526e76fcef49e7a83b9a0998d441b2b26d4cca8bb18b6f",
}
I18N_MD5 = "f708e5d6558ac503751d0d9275438db7"
LANG_MAX = 128 * 1024
SCR_W = 720
TOAST_MAX = SCR_W - 96          # ui.c hints(): g_textb_cfit(..., SCR_W - 96)
HELP_MAXW = 216 - 28            # ui.c preview(): wrap_c(..., PV_W - 28)
HELP_LINES = 2                  # a row WITH a value list has (352-34-hy)/22 = 2 lines
NOTICE_W = SCR_W - 112          # ui_draw_exit_notice: g_rframe(56, ..., SCR_W-112)
LABEL_ROW_MAX = 300             # LIST_X+20 .. value column; 468-34-20-32 leaves this comfortably
LABEL_XS_MAX = 200              # caption(): maxw = PV_W - 16
VALUE_MAX = {"F_MD": 216, "F_LG": 208, "F_SM": 188}
OLD_STRINGS, NEW_STRINGS = 122, 145

# the new strings, the fonts ui.c draws them in, and the box that applies.  Kept here rather than
# derived so that a change in either the copy or the draw path has to be edited twice.
SPEC = {
    "Exit NOVA": ("label", ["F_ROW", "F_XS"]),
    "SET: restore the camera and stop NOVA": ("help", ["F_SM"], 6),   # exit row: no value list
    "NOVA removed. Camera restored.": ("notice", ["F_LG"]),
    "Restored: OK": ("notice", ["F_MD"]),        # g_textb_c(&F_MDB, ...) -> i18n borrows F_MD
    "The camera has the screen back. Power off, or keep shooting.": ("notice", ["F_SM"]),
    "Probe: display only": ("toast", ["F_SM"]),
    "PS probe: ok": ("toast", ["F_SM"]),
    "PS probe: no effect": ("toast", ["F_SM"]),
    "Strength not saved": ("toast", ["F_SM"]),
    "Rollback failed": ("toast", ["F_SM"]),
    "Rolled back": ("toast", ["F_SM"]),
    "LUT slot": ("label", ["F_ROW", "F_XS"]),
    "Bad slot": ("toast", ["F_SM"]),
    "No LUT file": ("toast", ["F_SM"]),
    "Missing slot: NOVALUT": ("toast", ["F_SM"]),
}
for _i in range(8):
    SPEC["Slot %d" % _i] = ("value", ["F_MD", "F_LG", "F_SM"])

# strings this round deliberately does NOT translate (see lang_extra_lut.txt header)
EXCLUDED = ["Restored: CHECK", "NOVA 22"]
# ... and the reason each is unreachable/inappropriate, asserted in B7
EXCLUDED_WHY = {
    "Restored: CHECK": "only drawn as 'Restored: CHECK (n)' (dynamic buffer) -> exact-match tr() "
                       "cannot answer it; the OK path IS translated",
    "NOVA 22": "build tag drawn at F_XS maxw 48, not copy",
}
SLOT_ONLY = ["LUT slot", "Bad slot", "No LUT file", "Missing slot: NOVALUT"] + \
            ["Slot %d" % i for i in range(8)]        # navv32/33 feature; navv31/34/35 never draw it
NAVV31_LINEAGE = [k for k in SPEC if k not in SLOT_ONLY]

# fonts packed by mklang, in block order (F_S9L is never packed for this page)
FONT_NAMES = VN.FONT_NAMES
PACK_FONTS = ["F_XS", "F_SM", "F_MD", "F_LG", "F_ROW"]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def literals_of(nav: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for p in sorted(nav.glob("*")):
        if p.suffix in (".c", ".h", ".S", ".ld"):
            for val, line, _fn in inventory.literals(p):
                out.setdefault(val, []).append("%s:%d" % (p.name, line))
    return out


def catalogue_lut() -> list[str]:
    out = []
    for p in (ROOT / "port" / "gx9" / "cjk" / "lang" / "en.txt",
              ROOT / "port" / "gx9" / "navv9" / "lang_extra_v8.txt",
              HERE / "lang_extra_navy.txt", HERE / "lang_extra_lut.txt"):
        if not p.exists():
            continue
        for raw in p.read_text(encoding="utf-8").splitlines():
            line = raw.rstrip("\n")
            if line and not line.startswith("#"):
                out.append(VN.unesc(line))
    return out


def compile_host() -> Path:
    exe = WORK / "host_lut.exe"
    clang = ROOT / "tools" / "llvm" / "bin" / "clang.exe"
    lld = ROOT / "tools" / "llvm" / "bin" / "ld.lld.exe"
    if not clang.exists():
        clang = Path("clang")
    cyg = __import__("shutil").which("cygpath")
    ldarg = ["--ld-path=%s" % subprocess.run([cyg, "-m", str(lld)], capture_output=True,
                                             text=True).stdout.strip()] if (cyg and lld.exists()) else []
    cmd = [str(clang), "-O1", "-w", *ldarg,
           "-I", str(ROOT / "repo" / "developer" / "src"),
           "-I", str(ROOT / "build" / "gx9" / "tree" / "src"),
           str(NAV34 / "i18n_pack_v8.c"), str(HERE / "host_lut.c"),
           "-o", str(exe)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise SystemExit("host compile failed:\n" + (r.stderr or r.stdout))
    return exe


def run_host(exe: Path, pack, mode: str, probe: Path, strings: int, nbytes: int, log: Path):
    r = subprocess.run([str(exe), str(pack), mode, str(probe), str(strings), str(nbytes)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout or "") + (r.stderr or "")
    log.write_text(out, encoding="utf-8")
    return r.returncode, out


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    print("=" * 78)
    print("A. provenance -- baseline, determinism, firmware untouched, diff scope")
    print("=" * 78)

    base = WORK / "_base122.bin"
    r = subprocess.run([sys.executable, "-B", str(HERE / "mklang_lut.py"), "--base122", str(base)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    C.ok(r.returncode == 0, "mklang_lut.py --base122 runs", (r.stderr or "")[-200:])
    C.ok(base.exists() and sha(base) == OLD_SHA, "base122 pack == out/NOVALANG_NAVV19_ZH.BIN",
         sha(base) if base.exists() else "missing")
    C.ok(sha(OLD_PACK) == OLD_SHA, "122-entry pack sha256 unchanged", OLD_SHA[:16])

    fresh = WORK / "_fresh.bin"
    r = subprocess.run([sys.executable, "-B", str(HERE / "mklang_lut.py"), str(fresh)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    C.ok(r.returncode == 0 and fresh.exists(), "new pack builds", (r.stderr or "")[-200:])
    C.ok(sha(fresh) == sha(NEW_PACK), "new pack is deterministic (rebuild byte-identical)",
         sha(NEW_PACK)[:16])
    d = NEW_PACK.read_bytes()
    nbytes = struct.unpack_from("<I", d, 8 + 8)[0]          # dir: code[4] off u32 size u32
    C.ok(len(d) <= LANG_MAX, "file <= LANG_MAX", "%d B" % len(d))
    C.ok(nbytes <= LANG_MAX, "zh block <= i18n_pack_v8.c LANG_MAX = 128 KiB",
         "%d B, %d B spare" % (nbytes, LANG_MAX - nbytes))
    C.ok(md5(NAV34 / "i18n_pack_v8.c") == I18N_MD5 and md5(NAV19 / "i18n_pack_v8.c") == I18N_MD5,
         "navv34 i18n_pack_v8.c == navv19's (md5)", I18N_MD5[:12])
    src = (NAV34 / "i18n_pack_v8.c").read_text(encoding="utf-8")
    C.ok("#define LANG_MAX    (128u * 1024u)" in src and '"a:\\\\NOVALANG.BIN"' in src,
         "navv34 reads a:\\NOVALANG.BIN into a 128 KiB buffer", "")
    for v, h in BIN_SHA.items():
        p = OUT / ("GX9LDR_%s.BIN" % v.upper())
        C.ok(p.exists() and sha(p) == h, "%s firmware BIN byte-unchanged" % v, h[:16])

    old_b, new_b = OLD_PACK.read_bytes(), NEW_PACK.read_bytes()
    C.ok(old_b[:8] == new_b[:8], "NLNG magic/version/count identical")
    C.ok(old_b[8:16] == new_b[8:16], "directory language code + block offset identical")
    C.ok(old_b[20:52] == new_b[20:52], "directory language name (简体中文) identical")
    diff = [i for i in range(52) if old_b[i] != new_b[i]]
    C.ok(diff and all(16 <= i < 20 for i in diff), "only the block-size field differs in bytes 0..51",
         str(diff))
    C.ok(len(new_b) > len(old_b), "file grew (adds text + glyphs)", "%+d B" % (len(new_b) - len(old_b)))
    C.ok(new_b[52:56] == b"LBLK", "block starts with LBLK")

    print()
    print("=" * 78)
    print("B. content -- 122 old entries unchanged, 23 new entries exact, keys real")
    print("=" * 78)
    old, _ = VN.load_vg(OLD_PACK)
    new, _ = VN.load_vg(NEW_PACK)
    old_t, new_t = VN.pack_texts(old), VN.pack_texts(new)
    C.ok(old["nstr"] == OLD_STRINGS, "122-entry pack carries 122 strings", str(old["nstr"]))
    C.ok(new["nstr"] == NEW_STRINGS, "new pack carries 145 strings (122 + 23)", str(new["nstr"]))
    C.ok(list(new_t) == sorted(new_t) and len(set(new_t)) == len(new_t),
         "id table sorted and unique")
    C.ok(set(old_t) <= set(new_t), "every old id is still present", "")
    same = [k for k, v in old_t.items() if new_t.get(k) == v]
    C.group("all %d old translations byte-identical" % len(old_t), len(same) == len(old_t),
            "%d/%d" % (len(same), len(old_t)))

    extra = [VN.unesc(l) for l in (HERE / "lang_extra_lut.txt").read_text(encoding="utf-8")
             .splitlines() if l and not l.startswith("#")]
    rows = VN.lang_rows(HERE / "lang_zh_lut.txt")
    C.ok(len(extra) == 23, "lang_extra_lut.txt lists 23 new English keys", str(len(extra)))
    C.ok(len(rows) == 23, "lang_zh_lut.txt carries 23 translations", str(len(rows)))
    C.ok(sorted(en for en, _z, _f in rows) == sorted(extra),
         "catalogue and translation files list the same 23 keys")
    C.ok(len(set(extra)) == 23, "no duplicate English key", "")
    C.ok(set(extra) == set(SPEC), "the 23 keys are exactly the SPEC table", str(set(extra) ^ set(SPEC)))

    cat = set(catalogue_lut())
    C.ok(not [en for en in extra if en not in cat], "all 23 keys are in the build catalogue", "")
    lits = {v: literals_of(p) for v, p in
            (("navv19", NAV19), ("navv31", NAV31), ("navv33", NAV33),
             ("navv34", NAV34), ("navv35", NAV35))}
    C.ok(not [en for en in extra if en in lits["navv19"]],
         "none of the 23 is a navv19 literal (they are new copy)", "")
    missing31 = [en for en in NAVV31_LINEAGE if en not in lits["navv31"]]
    C.ok(not missing31, "the 11 navv31-lineage keys are exact literals in navv31", str(missing31[:3]))
    C.ok(not [en for en in NAVV31_LINEAGE if en not in lits["navv34"]],
         "and in navv34 (the pack's target)")
    C.ok(not [en for en in NAVV31_LINEAGE if en not in lits["navv35"]], "and in navv35")
    C.ok(not [en for en in SLOT_ONLY if en not in lits["navv33"]],
         "the 12 LUT-slot keys are exact literals in navv33", "")
    C.ok(all(en not in lits["navv34"] for en in SLOT_ONLY),
         "the 12 LUT-slot keys are NOT drawn by navv34 (navv33-only feature)")

    # reported as skipped on purpose -- assert that, so the omission can never be silent
    for en in EXCLUDED:
        C.ok(en not in extra, "documented exclusion %r is not a pack key" % en)
        C.ok(inventory.fnv(en) not in new_t, "documented exclusion %r has no entry" % en,
             EXCLUDED_WHY[en])
    C.ok(len(EXCLUDED) == 2,
         "exactly two new visible strings stay English (both asserted unreachable/computed)")

    for en, zh, fonts in rows:
        sid = inventory.fnv(en)
        C.group("entry %-52r -> %s" % (en, zh), new_t.get(sid) == zh, zh)
        C.ok(bool(zh.strip()), "translation non-empty for %r" % en)
    new_ids = set(new_t) - set(old_t)
    C.ok(len(new_ids) == 23, "exactly 23 ids were added", str(len(new_ids)))
    C.ok({inventory.fnv(en) for en in extra} == new_ids,
         "the added ids are exactly the FNV ids of the 23 keys")

    # the visible model of the two trees must agree: the 11 are visible in navv34, the 12 in navv33
    must34, cam34 = inventory_lut.build(NAV34)
    must33, _ = inventory_lut.build(NAV33)
    kind34 = {}
    for v in must34:
        kind34.setdefault(v["en"], set()).add(v["kind"])
    vis34 = {v["en"] for v in must34}
    vis33 = {v["en"] for v in must33}
    C.ok(all(en in vis34 for en in NAVV31_LINEAGE),
         "all 11 navv31-lineage keys are user-visible in navv34's model", "")
    C.ok(all(en in vis33 for en in SLOT_ONLY),
         "all 12 LUT-slot keys are user-visible in navv33's model", "")
    C.ok(not [en for en in SLOT_ONLY if en in vis34],
         "none of the 12 is visible in navv34's model")
    # what remains English in navv34's model, split the way the report is organised
    left_prose = sorted(en for en in vis34
                        if inventory.fnv(en) not in new_t and "value" not in kind34[en])
    left_values = sorted(en for en in vis34
                         if inventory.fnv(en) not in new_t and "value" in kind34[en])
    C.ok(left_prose == sorted(EXCLUDED),
         "the only untranslated non-value visible strings in navv34 are the two documented exclusions",
         "%d left: %r" % (len(left_prose), left_prose[:4]))
    C.ok(len(left_values) == 82,
         "82 menu-model values stay symbolic/English (documented canon, see report §7)",
         str(len(left_values)))
    cam_left = [v["en"] for v in cam34 if inventory.fnv(v["en"]) not in new_t]
    print("       camera field labels/values still English: %d (documented out-of-scope canon)"
          % len(cam_left))

    print()
    print("=" * 78)
    print("C. glyphs -- coverage, old bytes unchanged, RLE + raster of every new glyph")
    print("=" * 78)
    old_maps, new_maps = VN.pack_maps(old), VN.pack_maps(new)
    bad = []
    for en, zh, fonts in rows:
        for font in fonts:
            for ch in zh:
                if ord(ch) >= 0x100 and ord(ch) not in VN.glyph_map_for(font, new_maps):
                    bad.append((en, font, "U+%04X" % ord(ch)))
    C.group("every CJK glyph of every new translation exists in its draw fonts", not bad,
            str(bad[:3]))

    expected = {n: set() for n in PACK_FONTS}
    for _en, zh, fonts in rows:
        for font in fonts:
            expected[VN.PACK_ALIAS.get(font, font)].update(ord(c) for c in zh if ord(c) >= 0x100)
    for name in FONT_NAMES:
        o, n = set(old_maps[name]), set(new_maps[name])
        if name in PACK_FONTS:
            C.group("%s = old %d + %d drawn chars" % (name, len(o), len(expected[name])),
                    n == o | expected[name], "%d added" % len(n - o))
        else:
            C.ok(o == n == set(), "%s has no pack (borrowed/never drawn)" % name)

    identical_bad, old_glyphs = [], 0
    for name in FONT_NAMES:
        for cp, (g, blob) in old_maps[name].items():
            old_glyphs += 1
            ng = new_maps[name].get(cp)
            if (not ng or ng[0]["bx"] != g["bx"] or ng[0]["by"] != g["by"]
                    or ng[0]["w"] != g["w"] or ng[0]["h"] != g["h"]
                    or ng[0]["adv16"] != g["adv16"] or ng[1] != blob):
                identical_bad.append((name, "U+%04X" % cp))
    C.group("all %d pre-existing glyphs byte-identical" % old_glyphs, not identical_bad,
            str(identical_bad[:3]))

    rt_bad, raster_bad, checked = [], [], 0
    for i, name in enumerate(FONT_NAMES):
        if not expected.get(name):
            continue
        pk = new["packs"][i]
        file, size = VN.FONT_META.get(name, (None, None))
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
                if ref != (cov, g["bx"], g["by"], g["w"], g["h"], g["adv16"]):
                    raster_bad.append((name, "U+%04X" % cp))
    C.group("%d glyphs drawn by the new translations RLE round-trip" % checked,
            not rt_bad, str(rt_bad[:3]))
    C.group("%d glyphs drawn by the new translations re-rasterise from the TTF" % checked,
            not raster_bad, str(raster_bad[:3]))
    C.ok(all(cp >= 0x100 for name in PACK_FONTS for cp in new_maps[name]),
         "no ASCII/Latin-1 codepoint is packed (Barlow serves those)", "")

    print()
    print("=" * 78)
    print("D. width -- the renderer's boxes, from the packed adv16 values")
    print("=" * 78)
    width_rows, width_bad = [], []
    for en, zh, fonts in rows:
        kind = SPEC[en][0]
        for font in fonts:
            w = VN.text_width_px(font, zh, new_maps)
            if kind == "toast":
                cap, okw = TOAST_MAX, (w is not None and w <= TOAST_MAX)
                limit = "<=%d px toast" % TOAST_MAX
            elif kind == "notice":
                cap, okw = NOTICE_W, (w is not None and w <= NOTICE_W)
                limit = "<=%d px notice" % NOTICE_W
            elif kind == "help":
                maxlines = SPEC[en][2] if len(SPEC[en]) > 2 else HELP_LINES
                lines = VN.wrap_lines(font, zh, new_maps, HELP_MAXW)
                words_ok = all((VN.text_width_px(font, word, new_maps) or 0) <= HELP_MAXW
                               for word in zh.split(" "))
                okw = lines <= maxlines and words_ok
                cap = HELP_MAXW
                limit = "words<=%d px, <=%d lines" % (HELP_MAXW, maxlines)
            elif kind == "label":
                cap = LABEL_ROW_MAX if font == "F_ROW" else LABEL_XS_MAX
                okw = w is not None and w <= cap
                limit = "<=%d px %s" % (cap, font)
            else:                                   # value
                cap = VALUE_MAX[font]
                okw = w is not None and w <= cap
                limit = "<=%d px %s" % (cap, font)
            width_rows.append(dict(en=en, zh=zh, font=font, kind=kind, px=w, cap=cap,
                                   limit=limit, ok=bool(okw)))
            if not okw:
                width_bad.append((en, font, w, limit))
    C.group("%d (string,font) width checks pass" % len(width_rows), not width_bad,
            str(width_bad[:3]))
    for row in width_rows:
        print("       %-52s %-22s %-5s %7.1f px  %s" % (
            row["en"][:52], row["zh"], row["font"], row["px"] if row["px"] is not None else -1,
            row["limit"]))
    widest = max(width_rows, key=lambda r: (r["px"] or 0))
    C.group("widest pair is reported", True,
            "%s @%s = %.1f px (cap %d)" % (widest["en"], widest["font"], widest["px"], widest["cap"]))

    print()
    print("=" * 78)
    print("E. English fallback -- navv34's own i18n_pack_v8.c on the host")
    print("=" * 78)
    exe = compile_host()
    C.ok(True, "host test compiles against navv34/i18n_pack_v8.c unmodified")
    # fallback probes: strings that really have no entry -- untranslated menu values, the two
    # documented exclusions, and the dynamic "Restored: CHECK (n)" the notice builds
    value_left = sorted(en for en in vis34
                        if inventory.fnv(en) not in new_t and "value" in kind34[en])
    fallbacks = value_left[:3] + ["Restored: CHECK (2)", "Restored: CHECK", "NOVA 22"]
    C.ok(all(inventory.fnv(en) not in new_t for en in fallbacks),
         "every fallback probe really has no pack entry", str(fallbacks[:3]))
    probe = WORK / "probe.tsv"
    VN.write_probe(rows, fallbacks, probe)
    rc, out = run_host(exe, NEW_PACK, "normal", probe, NEW_STRINGS, nbytes,
                       WORK / "host-normal.log")
    hp, hf = out.count("[PASS]"), out.count("[FAIL]")
    C.ok(rc == 0 and hf == 0, "host normal: tr()/glyph checks pass", "%d PASS, %d FAIL" % (hp, hf))
    C.ok(hp >= 55, "host normal ran the whole probe", "%d checks" % hp)
    C.ok("string count is the expected 122 + 23" in out, "host saw 145 strings", "")

    (WORK / "corrupt").mkdir(parents=True, exist_ok=True)
    (WORK / "corrupt" / "garbage.bin").write_bytes(b"not a NOVALANG file at all\n" * 3)
    (WORK / "corrupt" / "truncated.bin").write_bytes(OLD_PACK.read_bytes()[:-40])
    badp = bytearray(NEW_PACK.read_bytes())
    badp[52] ^= 0xFF
    (WORK / "corrupt" / "badblock.bin").write_bytes(bytes(badp))
    over = bytearray(NEW_PACK.read_bytes())
    struct.pack_into("<I", over, 8 + 8, LANG_MAX + 1)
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

    print()
    print("=" * 78)
    print("F. log stays English ASCII")
    print("=" * 78)
    non_ascii = []
    for v, p in (("navv31", NAV31), ("navv33", NAV33), ("navv34", NAV34), ("navv35", NAV35)):
        for val, where in literals_of(p).items():
            if any(ord(c) > 127 for c in val):
                non_ascii.append((v, where[0], val))
    C.ok(not non_ascii, "0 non-ASCII string literals in navv31/33/34/35 C/H", str(non_ascii[:3]))

    log_ok, log_n = True, 0
    for p in (NAV31, NAV33, NAV34, NAV35):
        for f in sorted(p.glob("*")):
            if f.suffix not in (".c", ".h"):
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r"\b(sb_s|sb_d|sb_x2|sb_x8|put_s|put_hex|p_file_write)\s*\(",
                                 text):
                tail = text[m.end():m.end() + 400]
                for lit in re.finditer(r'"([^"\\]*(?:\\.[^"\\]*)*)"', tail):
                    log_n += 1
                    if any(ord(c) > 127 for c in lit.group(1)):
                        log_ok = False
    C.ok(log_ok, "every sb_*/put_*/p_file_write literal in the four trees is ASCII",
         "%d literals" % log_n)
    tokens = ["whitelisted", "blacklist", "waitbench", "unproven", "strict", "preview"]
    for tok in tokens:
        C.ok(tok.isascii() and inventory.fnv(tok) not in new_t,
             "log token %r is ASCII and not a pack entry" % tok)
    C.ok(not re.search(r"\b(sb_s|put_s|p_file_write)\b",
                       (NAV34 / "i18n_pack_v8.c").read_text(encoding="utf-8")),
         "i18n_pack_v8.c never builds a log line", "")
    hit = []
    for en in extra:
        q = '"' + en + '"'
        for p in (NAV31, NAV33, NAV34, NAV35):
            for f in sorted(p.glob("*")):
                if f.suffix not in (".c", ".h"):
                    continue
                text = f.read_text(encoding="utf-8", errors="replace")
                for m in re.finditer(r"\b(sb_s|sb_d|sb_x2|sb_x8|put_s|put_hex|p_file_write)\s*\(",
                                     text):
                    if q in text[m.end():m.end() + 600]:
                        hit.append((f.name, en))
    C.ok(not hit, "no new pack key is ever an argument to a log builder", str(hit[:3]))

    gfx = (ROOT / "repo" / "developer" / "src" / "gfx.c").read_text(encoding="utf-8",
                                                                   errors="replace")

    def body_of(name):
        m = re.search(r"\b" + re.escape(name) + r"\s*\(", gfx)
        if not m:
            return ""
        i = gfx.find("{", m.end())
        if i < 0:
            return ""
        depth = 0
        for j in range(i, len(gfx)):
            if gfx[j] == "{":
                depth += 1
            elif gfx[j] == "}":
                depth -= 1
                if depth == 0:
                    return gfx[i:j + 1]
        return ""

    draw = ["g_text_w", "g_text", "g_text_r", "g_text_c", "g_textb", "g_textb_w", "g_textb_c",
            "g_textb_r", "g_textb_fit", "g_textb_cfit", "g_upper"]
    missing_tr = [fn for fn in draw if "tr(" not in body_of(fn)]
    C.ok(not missing_tr, "all 11 gfx draw entries call tr() before drawing", str(missing_tr))
    C.ok(re.search(r"static\s+int\s+text16\s*\(", gfx) is not None, "text16() is private", "")
    direct = []
    for p in (NAV31, NAV33, NAV34, NAV35):
        for name in ("ui.c", "navanav.c", "page0_page.c", "pages_v11.c", "p23_page.c",
                     "whitelist.c"):
            f = p / name
            if not f.exists():
                continue
            txt = re.sub(r"/\*.*?\*/", " ", f.read_text(encoding="utf-8", errors="replace"),
                         flags=re.S)
            txt = re.sub(r"//[^\n]*", " ", txt)
            if "text16(" in txt:
                direct.append("%s/%s" % (p.name, name))
    C.ok(not direct, "no navv3x drawing source calls text16() directly", str(direct))

    print()
    print("=" * 78)
    print("G. untouched trees -- the manifest recorded before this round")
    print("=" * 78)
    man = HERE / "navv-src-sha256.txt"
    C.ok(man.exists(), "source manifest exists", man.name)
    checked_src, changed = 0, []
    for line in man.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        h, _, rel = line.partition("  ")
        p = ROOT / rel
        checked_src += 1
        if not p.exists() or sha(p) != h:
            changed.append(rel)
    C.group("%d payload source files hash the same as the pre-round manifest" % checked_src,
            not changed, str(changed[:3]))
    C.ok(checked_src >= 200, "the manifest covers all four trees", "%d files" % checked_src)

    summary = dict(
        checks=C.n, failures=C.fail,
        pack=str(NEW_PACK), pack_bytes=NEW_PACK.stat().st_size, pack_sha256=sha(NEW_PACK),
        block_bytes=nbytes, spare=LANG_MAX - nbytes, strings=NEW_STRINGS, added=23,
        old_pack_sha256=OLD_SHA, firmware_sha256=BIN_SHA,
        widest=dict(en=widest["en"], font=widest["font"], px=widest["px"], cap=widest["cap"]),
        width_rows=width_rows, host_checks=hp,
        camera_field_untranslated=len(cam_left),
        excluded=EXCLUDED,
    )
    (WORK / "verify.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    print()
    print("=" * 78)
    print("RESULT: %d checks, %d failure(s)" % (C.n, C.fail))
    print("pack   %s  %d B  sha256=%s" % (NEW_PACK.name, NEW_PACK.stat().st_size, sha(NEW_PACK)))
    print("block  %d B / 145 strings (%d B spare of 128 KiB)" % (nbytes, LANG_MAX - nbytes))
    print("widest %s @ %s = %.1f px (cap %d)" % (widest["en"], widest["font"], widest["px"],
                                                 widest["cap"]))
    print("json   %s" % (WORK / "verify.json"))
    if C.fail:
        print("FAILED:")
        for name, detail in C.fails[:20]:
            print("  - %s (%s)" % (name, detail))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
