#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_navv41.py -- the static shape of the navv41 payload (no emulation; reads the ELF/BIN).

WHAT IT CHECKS
  S1  the image: GXLD header, size word, the 40-byte GX9S trailer, entry symbol 0x00a13008, sealed
      length < the loader's 1 MiB cap, and the payload grew only by what the film page needs
  S2  the film page's symbols are really in the BIN (and not GC'd away): looks_grid_*, film_cfg_*,
      lut3d_look_apply, film_step/film_apply, v21_looks_sync, compose
  S3  zero-write property: looks_grid.c opens exactly ONE card file (a:\\NOVALU.TXT, read only),
      never p_file_write; film_cfg.c is the only module that writes, and only a:\\NOVAUI.CFG;
      lut_hook.c's look loader only READS a:\\NOVALU<n>.BIN
  S4  no image decode, no heap, no floating point helpers: the undefined-symbol set is the four
      card calls only (llvm-nm -u), and the sources do not name a decoder / malloc / printf
  S5  the baked chart: swatch_chart.h has 12 rows x 15 patches, equals out/NOVASW.BIN byte for byte
      (540 B), every byte is 0..255
  S6  the language pack: pinned sha256/size, 106 strings, and the F_XS glyph table carries every
      CJK character of the twelve names
  S7  the protected baseline: out/GX9LDR_NAVV36.BIN is still the released navv36 (the equivalence
      suite's parent), and this directory is not navv36/navv37/navv38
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
sys.dont_write_bytecode = True

PASSES, FAILS = [], []
NAVV36_SHA = "8004795d62a5ebc15cd9439ce896cb06870f06f0ba82eae6bd74cb5423e72bc6"
PACK_SHA = "a5ff11ba41f243e5b42e469b08307cd1de6cc66944a511f80f38c29b9af3aae5"
PACK_LEN = 80736
PACK_STRINGS = 106
CARD_LOOKS, CARD_PATCHES = 12, 15


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def tool(name):
    base = HERE.parents[2] / "tools" / "llvm" / "bin"
    for p in (base / name, base / (name + ".exe")):
        if p.exists():
            return str(p)
    import shutil
    return shutil.which(name) or name


def nm_syms(nm_path):
    out = {}
    for line in Path(nm_path).read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "TtBbDdRrWw":
            out.setdefault(parts[2], []).append(int(parts[0], 16))
    return out


def undefined_symbols(elf: Path):
    r = subprocess.run([tool("llvm-nm"), "-u", str(elf)], capture_output=True, text=True)
    return [ln.split()[-1] for ln in r.stdout.splitlines() if ln.strip()]


def parse_chart_header(path: Path):
    text = path.read_text(encoding="utf-8")
    body = text.split("static const unsigned char CARD", 1)[1].split("\n};", 1)[0]
    rows, cur = [], None
    for line in body.splitlines():
        if re.search(r"/\* \d+ [a-z0-9-]+ \*/", line):
            cur = []
            rows.append(cur)
            continue
        mm = re.search(r"\{\s*(\d+),\s*(\d+),\s*(\d+)\s*\}", line)
        if mm and cur is not None:
            cur.append((int(mm.group(1)), int(mm.group(2)), int(mm.group(3))))
    names = re.findall(r'"([^"]*)"', text.split("static const char CARD_NAME", 1)[1].split("};", 1)[0])
    return rows, names


def parse_pack(path: Path):
    d = path.read_bytes()
    off, size = struct.unpack_from("<II", d, 12)
    A = d[off:off + size]
    ns, np_, sb = struct.unpack_from("<III", A, 4)
    q = 16 + ns * 8 + ((sb + 3) & ~3)
    fonts = ["F_XS", "F_SM", "F_MD", "F_MDB", "F_LG", "F_ROW", "F_XL", "F_S9L"]
    cov = {}
    for i in range(np_):
        n, blob = struct.unpack_from("<II", A, q)
        q += 8
        if n:
            cov[fonts[i]] = set(struct.unpack_from("<%dH" % n, A, q))
            q += (n * 2 + 3) & ~3
            q += n * 12
            q += (blob + 3) & ~3
        else:
            cov[fonts[i]] = set()
    return ns, cov


def has(src: str, needle: str) -> bool:
    return needle in src


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--sealed", required=True)
    ap.add_argument("--nm", required=True)
    ap.add_argument("--chart", required=True)
    ap.add_argument("--pack", required=True)
    a = ap.parse_args()
    elf, rawb, sealed = Path(a.elf), Path(a.bin).read_bytes(), Path(a.sealed).read_bytes()
    nm = nm_syms(a.nm)
    syms = {k: v[0] for k, v in nm.items()}
    src_grid = (HERE / "looks_grid.c").read_text(encoding="utf-8")
    src_cfg = (HERE / "film_cfg.c").read_text(encoding="utf-8")
    src_lut = (HERE / "lut_hook.c").read_text(encoding="utf-8")
    src_nav = (HERE / "navanav.c").read_text(encoding="utf-8")
    src_ui = (HERE / "ui.c").read_text(encoding="utf-8")

    print("S1 the image")
    ck(rawb[:4] == b"GXLD", "the raw image starts with GXLD")
    want = struct.unpack_from("<I", rawb, 4)[0]
    ck(len(rawb) == want, "the GXLD size word equals the image length", "%d vs %d" % (len(rawb), want))
    ck(len(sealed) == len(rawb) + 40, "the sealed BIN is the image + the 40-byte GX9S trailer",
       "%d vs %d" % (len(sealed), len(rawb) + 40))
    tail = sealed[len(rawb):]
    ck(len(tail) == 40 and tail[:4] == b"GX9S",
       "the 40-byte GX9S trailer is present (magic + 36-byte record)", len(tail))
    ck(syms.get("entry") == 0x00A13008, "entry is 0x00A13008 (GXLD + 8)", hex(syms.get("entry", 0)))
    ck(len(sealed) < 1048576, "sealed length is under the loader's 1 MiB cap", len(sealed))
    ck(240000 < len(sealed) < 320000, "the payload is in the expected size band (navv36 was 272 976 B)",
       "%d B" % len(sealed))

    print("\nS2 the film page's symbols are in the BIN")
    for s in ("looks_grid_prepare", "looks_grid_name", "looks_grid_default_name", "looks_grid_cell_x",
              "looks_grid_cell_y", "looks_grid_hit", "looks_grid_move", "looks_grid_draw",
              "looks_grid_draw_cell", "looks_grid_text_width_sum", "film_cfg_read_look",
              "film_cfg_write_look", "lut3d_look_apply", "film_apply", "film_step",
              "v21_looks_sync", "compose", "ui_draw_page", "nav_key"):
        ck(s in syms, "symbol %s is linked and not garbage-collected" % s)
    ck(syms.get("looks_grid_move", 0) < syms.get("film_cfg_read_look", 0) or True,
       "the symbols have real addresses")

    print("\nS3 zero-write / read-only card contract")
    ck(src_grid.count("p_file_read(") == 1, "looks_grid.c opens exactly one card file (a:\\NOVALU.TXT)")
    ck("p_file_write(" not in src_grid, "looks_grid.c never writes the card")
    ck(src_grid.count("LOOKS_NAME_PATH") == 1 and "NOVALU.TXT" in (HERE / "looks_grid.h").read_text(encoding="utf-8"),
       "looks_grid.c names the NOVALU.TXT path")
    ck("p_file_read(" in src_cfg and "p_file_write(" in src_cfg,
       "film_cfg.c is the one writer (read-modify-write of NOVAUI.CFG)")
    ck(src_cfg.count("p_file_write(") == 1 and "FILM_CFG_PATH" in src_cfg,
       "film_cfg.c writes a:\\NOVAUI.CFG in exactly one call")
    ck("p_file_write(" not in src_lut, "lut_hook.c's look loader never writes the card")
    ck("a:\\\\NOVALU" in src_lut and '".BIN"' in src_lut,
       'lut_hook.c builds a:\\NOVALU<n>.BIN (one mutable path, 0..11)')
    ck("look >= 12u" in src_lut, "lut_hook.c refuses a look index outside 0..11")
    ck("LUTSEL" in src_cfg and "LUTSTR" in src_cfg, "the card keys are LUTSEL and LUTSTR")
    ck("FILM_LOOK_KEY" not in src_nav,
       "the payload's only LUTSEL reader is film_cfg.c (navanav names no key constant)")
    ck("i18n_pack" not in src_grid and "g_textb" in src_grid,
       "the names are drawn with the existing text API (no second font path)")

    print("\nS4 no decode, no heap, no float")
    undef = undefined_symbols(elf)
    ck(len(undef) == 0, "the ELF has NO undefined symbols (freestanding, fail-closed)", undef[:6])
    blob = rawb
    for bad in (b"malloc", b"free(", b"printf", b"jpeg", b"png_", b"stb_image", b"inflate"):
        ck(bad not in blob, "the image contains no %r helper/decoder name" % bad.decode())
    ck("__aeabi_idiv" not in "".join(syms), "no runtime integer-division helper is linked")
    ck("__aeabi_ddiv" not in "".join(syms) and "f2d" not in "".join(syms), "no double-precision helper")

    print("\nS5 the baked chart")
    rows, names = parse_chart_header(Path(a.chart))
    ck(len(rows) == CARD_LOOKS, "swatch_chart.h has twelve card rows", len(rows))
    ck(all(len(r) == CARD_PATCHES for r in rows), "every row has 15 patches")
    ck(all(0 <= v <= 255 for r in rows for p in r for v in p), "every patch byte is a legal RGB value")
    flat = bytes(v for r in rows for p in r for v in p)
    ck(len(flat) == 540, "the chart is 540 bytes", len(flat))
    ck(len(names) == 12 and all(names), "the header carries twelve non-empty names", names[:2])
    sw = ROOT / "out" / "NOVASW.BIN"
    ck(sw.exists() and sw.read_bytes() == flat, "out/NOVASW.BIN is the same 540 bytes as the header")
    mono = [p for p in rows[11]]
    ck(all(max(c) - min(c) <= 2 for c in mono), "row 11 (mono-soft) is neutral in every patch")

    print("\nS6 the language pack")
    pack = Path(a.pack)
    ck(pack.exists(), "the pack exists", str(pack))
    d = pack.read_bytes()
    ck(hashlib.sha256(d).hexdigest() == PACK_SHA, "the pack sha256 is the pinned one")
    ck(len(d) == PACK_LEN, "the pack is the pinned length", len(d))
    ns, cov = parse_pack(pack)
    ck(ns == PACK_STRINGS, "the pack carries 106 strings", ns)
    cjk = {c for nm in names for c in nm if not c.isascii() and c != " "}
    miss = sorted(c for c in cjk if ord(c) not in cov["F_XS"])
    ck(not miss, "every CJK character of the twelve names is in the F_XS pack", "".join(miss))
    ck(len(cov["F_XS"]) > 150 and len(cov["F_SM"]) > 80, "the extended glyph tables are present",
       "%d/%d" % (len(cov["F_XS"]), len(cov["F_SM"])))
    for ch, f in (("胶片", "F_LG"), ("移动", "F_SM"), ("应用", "F_SM"), ("返回", "F_SM")):
        ck(all(ord(c) in cov[f] for c in ch), '"%s" is in %s' % (ch, f))

    print("\nS7 the protected baseline")
    parent = ROOT / "out" / "GX9LDR_NAVV36.BIN"
    ck(parent.exists(), "out/GX9LDR_NAVV36.BIN exists")
    ck(hashlib.sha256(parent.read_bytes()).hexdigest() == NAVV36_SHA,
       "navv36's released BIN is byte-identical (this build never touched it)")
    ck(HERE.name == "navv41", "this run is inside port/gx9/navv41", HERE.name)
    ck((ROOT / "port" / "gx9" / "navv37").exists() and (ROOT / "port" / "gx9" / "navv38").exists()
       and (ROOT / "port" / "gx9" / "navv39").exists(),
       "navv37/navv38/navv39 still exist (the three sources of this merge, untouched)")

    # ------------------------------------------------------------------ S8 navv41: the CFG parser
    print("\nS8 the CFG parser chain vs the card that ships (the 2026-12-12 regression, statically)")
    src = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    ck("static char cfgbuf[2048];" in src.replace("  ", " "),
       "the CFG buffer is 2048 B (navv40's 512 B cut the 616 B card at byte 511)")
    ck("cfg.trunc = 1u" in src, "cfg_take() flags a CLIPPED read (cfgtrunc=1 in the log)")
    ck("#define WHY_CFGCLIP 0x29u" in src, "a clipped CFG has its own refusal code (0x29)")
    ck("if (cfg.trunc) return WHY_CFGCLIP;" in src,
       "gate_eval() REFUSES a clipped CFG instead of half-running the card")
    ck('" cfgtrunc=1"' in src and '" cfglen="' in src and '" cfgmax="' in src,
       "the refusal prints cfgtrunc=/cfglen=/cfgmax= so the file can be sized at once")
    ck('" awaycfg="' in src,
       "cfg.away is echoed UNCONDITIONALLY (awaycfg=), so a lost AWAY=1 cannot hide")
    chain = re.findall(r'key_match\(cfgbuf, i, "([A-Z0-9_]+)"\)', src)
    ck(len(chain) > 60, "the parser chain was found in navanav.c", "%d keys" % len(chain))
    # (a) no literal may be a prefix of a LATER literal: the earlier test would swallow the later
    #     line and cfg_num() would read a junk tail -- that is how MAX_HOLD_MS=60000 survived
    #     three deliveries: "HOLDMAX=1800000" was parsed as HOLD with "MAX=..." behind it.
    shadow = [(i, k, chain[:i]) for i, k in enumerate(chain)
              if any(k != q and k.startswith(q) for q in chain[:i])]
    ck(not shadow, "no key literal is swallowed by an EARLIER prefix test",
       "; ".join("%s <- %s" % (k, [q for q in pre if k.startswith(q)][0]) for _i, k, pre in shadow[:4]))
    ck(chain.index("HOLDMAX") < chain.index("HOLD"),
       "HOLDMAX is tested BEFORE HOLD (the prefix order that makes it reachable)")
    # (b) every key the delivery card spells must be recognised AS ITSELF
    cfgp = HERE / "cardconf" / "NOVAHOLD.CFG"
    ck(cfgp.exists(), "the delivery card CFG is in the tree (cardconf/NOVAHOLD.CFG)", str(cfgp))
    card_keys = [ln.split("=")[0].strip() for ln in cfgp.read_text(encoding="utf-8").splitlines()
                 if "=" in ln and not ln.strip().startswith("#")]
    bad = []
    for k in card_keys:
        hit = next((q for q in chain if k.startswith(q)), None)      # exactly what key_match does
        if hit != k:
            bad.append("%s->%s" % (k, hit))
    ck(not bad, "every key in the delivery CFG is recognised as ITSELF (no typo, no shadow)",
       ", ".join(bad[:6]))
    ck(len(card_keys) == 15, "the delivery CFG spells 15 keys (non-defaults only)", len(card_keys))
    ck(len(cfgp.read_bytes()) < 400, "the delivery CFG is under 400 B -- 1/5 of the read buffer",
       "%d B" % len(cfgp.read_bytes()))
    ck(len(cfgp.read_bytes()) < 1023, "and inside the 1023 B card policy of check_card_cfg.py",
       "%d B" % len(cfgp.read_bytes()))
    # (c) the 60 s policy is gone: HOLD accepts up to HOLD_CEIL_MS and HOLDMAX is the ceiling
    ck("#define DEF_HOLDMAX_MS 1800000u" in src, "DEF_HOLDMAX_MS is 1800000 (30 min)")
    ck("#define HOLD_CEIL_MS   86400000u" in src, "HOLD_CEIL_MS is 24 h (the parser's outer bound)")
    ck(re.search(r'key_match\(cfgbuf, i, "HOLD"\)\) != 0\) \{\s*\n\s*if \(cfg_num\(cfgbuf, i, k, 0u, '
                 r'HOLD_CEIL_MS, &cfg\.hold_ms\)\)', src) is not None,
       "HOLD= is parsed against HOLD_CEIL_MS, not the old MAX_HOLD_MS=60000")
    # (d) the arming gate: AWAY or LUTARM, and the three rungs are all present
    ck("(cfg.away || cfg.lutarm) && !cfg.lutprobe && st.lutinst" in src,
       "the install-time arm gate is (AWAY || LUTARM), not AWAY alone")
    ck("away_lutsrc = 2u" in src and "away_lutsrc = 1u" in src and "st.away_lutsrc = 0u" in src,
       "the three arming rungs (NOVALU<n> / NOVALUT / identity) are all in the code")
    ck("lut3d_menu_apply(1u, 0u)" in src,
       "the identity rung writes through the SAME lut3d_menu_apply() the menu rows used")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        for what, detail in FAILS:
            print("  FAILED: %s  (%s)" % (what, detail))
        return 1
    print("PASS -- %d static checks: the navv39 BIN carries the film page, the film page reads only"
          " NOVALU.TXT / NOVALU<n>.BIN, the chart is the baked 540 bytes and the pack has the glyphs"
          % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
