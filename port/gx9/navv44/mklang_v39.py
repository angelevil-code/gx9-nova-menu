#!/usr/bin/env python3
"""mklang_v39.py -- build navv39's a:\\NOVALANG.BIN with the shared mklang.py, plus navv39's own
English catalogue (lang_extra_navv39.txt) and its own Chinese lines (lang_zh_navv39.txt).

Why a wrapper instead of editing the shared generator (unchanged from navv6's):
  * mklang.py lives in port/gx9/cjk/ and is the generator of record for the OTHER payloads;
    changing it (or lang/en.txt, or lang/zh.txt) would change navv4's / navv5's / navv6's
    NOVALANG.BIN sha256 and their builds pin that byte for byte.  navv39 must not touch them.
  * mklang.py decides "is this English key real?" from port/gx9/cjk/lang/en.txt.  navv39's new
    strings are product strings (the preview help, the mode-dependent hint words, the hint-row
    toasts) and none of them is in en.txt.  Without the catalogue they would be dropped as STALE
    and the Chinese UI would fall back to English.
  * the same wrapper is where navv39 raises the pack buffer ceiling: i18n_pack_v8.c's LANG_MAX and
    mklang.LANG_MAX must agree, so both are set from here.

It also merges lang_zh_navv39.txt into the shared zh.txt's translations (see parse()): navv39's Chinese
lines cannot live in the shared file because build_navv5.sh / build_navv6.sh pin the packs they
generate from it.

usage: python port/gx9/navv39/mklang_v39.py [out/NOVALANG.BIN]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CJK = HERE.parent / "cjk"
sys.path.insert(0, str(CJK))
sys.dont_write_bytecode = True

import mklang  # noqa: E402  (port/gx9/cjk/mklang.py, read-only)

# navv39 builds ON navv8's catalogue: the film page adds strings, but the 86 strings of the Chinese
# menu (including navv6's three pages and the preview hints) must stay translated.  Those live in
# navv8's own extra files, which are READ-ONLY inputs here -- exactly as navv8 read the shared zh.txt.
EXTRA_FILES = (HERE / "lang_extra_navv39.txt",
               HERE.parent / "navv8" / "lang_extra_v8.txt")   # English keys
ZH_FILES = (HERE / "lang_zh_navv39.txt",
            HERE.parent / "navv8" / "lang_zh_v8.txt")         # Chinese lines
_BASE_ENGLISH = mklang.english        # the shared catalogue, captured before the override
_BASE_PARSE = mklang.parse            # the shared parser, captured before the override


def parse(path):
    """the shared parser, plus navv39's Chinese lines merged into the zh entry.

    The shared port/gx9/cjk/lang/zh.txt is an INPUT of the PROTECTED navv5/navv6 builds, which pin
    the sha256 of the pack they generate from it.  Appending navv39's translations there would make
    those builds fail, so navv39 keeps them in lang_zh_navv39.txt and merges them here; the shared file
    stays exactly what navv5/navv6 consumed."""
    meta, tr, unsure = _BASE_PARSE(path)
    if os.path.basename(path) == "zh.txt":
        for extra in ZH_FILES:
            if extra.exists():
                m2, t2, u2 = _BASE_PARSE(str(extra))
                tr.update(t2)
                unsure.extend(u2)
    return meta, tr, unsure


# navv39's payload copy of i18n_pack.c uses this ceiling; keep the two in step.  The shared copy uses
# 64 KiB, which navv5's pack still fits and navv6/navv39's longer packs do not.
LANG_MAX = 128 * 1024


def english():
    """en.txt's catalogue + lang_extra_navv39.txt, in the same unescape form mklang parses.

    mklang.english() reads port/gx9/cjk/lang/en.txt; this returns that list plus navv39's extras.
    The order does not matter (callers build sets / count coverage)."""
    out = _BASE_ENGLISH()
    for extra in EXTRA_FILES:
        if not extra.exists():
            continue
        for line in extra.read_text(encoding="utf-8").splitlines():
            line = line.rstrip("\n")
            if line and not line.startswith("#"):
                out.append(mklang.unesc(line))
    return out


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = args[0] if args else str(HERE / "out" / "NOVALANG.BIN")
    mklang.english = english
    mklang.parse = parse
    mklang.LANG_MAX = LANG_MAX
    sys.argv = ["mklang_v39.py", out]
    print("mklang_v39.py: LANG_MAX %d B (i18n_pack_v8.c), catalogue = en.txt + %s, zh = zh.txt + %s"
          % (LANG_MAX, " + ".join(f.name for f in EXTRA_FILES),
             " + ".join(f.name for f in ZH_FILES)))
    return mklang.main()


if __name__ == "__main__":
    raise SystemExit(main())
