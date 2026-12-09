#!/usr/bin/env python3
"""mklang_v6.py -- build navv6's a:\\NOVALANG.BIN with the shared mklang.py, plus navv6's own
English catalogue (lang_extra.txt).

Why a wrapper instead of editing the shared generator:
  * mklang.py lives in port/gx9/cjk/ and is the generator of record for the OTHER payloads;
    changing it (or lang/en.txt) would change navv4's / navv5's NOVALANG.BIN sha256 and their
    builds pin that byte for byte.  navv6 must not touch them.
  * mklang.py decides "is this English key real?" from port/gx9/cjk/lang/en.txt.  navv6's new
    menu labels are real upstream camera strings (natmenu_table.inc) and two of the strings are
    navv6 product strings; none of them is in en.txt.  Without the catalogue they would be dropped
    as STALE and the Chinese UI would fall back to English.
  * the same wrapper is where navv6 raises the pack buffer ceiling, if the translations need it:
    i18n_pack_v6.c's LANG_MAX and mklang.LANG_MAX must agree, so both are set from here.

It also merges lang_zh_v6.txt into the shared zh.txt's translations (see parse()): navv6's Chinese
lines cannot live in the shared file because build_navv5.sh pins the pack it generates from it.

usage: python port/gx9/navv6/mklang_v6.py [out/NOVALANG.BIN]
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

EXTRA = HERE / "lang_extra.txt"       # English keys this build adds to the catalogue
ZH_EXTRA = HERE / "lang_zh_v6.txt"    # Chinese lines this build adds to the shared zh.txt
_BASE_ENGLISH = mklang.english        # the shared catalogue, captured before the override
_BASE_PARSE = mklang.parse            # the shared parser, captured before the override


def parse(path):
    """the shared parser, plus navv6's Chinese lines merged into the zh entry.

    The shared port/gx9/cjk/lang/zh.txt is an INPUT of the PROTECTED navv5 build, which pins the
    sha256 of the pack it generates from it (build_navv5.sh:182).  Appending navv6's translations
    there would make navv5's build fail, so navv6 keeps them in lang_zh_v6.txt and merges them here;
    the shared file stays exactly what navv5 consumed."""
    meta, tr, unsure = _BASE_PARSE(path)
    if os.path.basename(path) == "zh.txt" and ZH_EXTRA.exists():
        m2, t2, u2 = _BASE_PARSE(str(ZH_EXTRA))
        tr.update(t2)
        unsure.extend(u2)
    return meta, tr, unsure

# navv6's payload copy of i18n_pack.c uses this ceiling; keep the two in step.  navv5's shared copy
# uses 64 KiB, which navv6's longer pack would cross, so navv6 raises BOTH halves here.
LANG_MAX = 128 * 1024


def english():
    """en.txt's catalogue + lang_extra.txt, in the same unescape form mklang parses.

    mklang.english() reads port/gx9/cjk/lang/en.txt; this returns that list plus navv6's extras.
    The order does not matter (callers build sets / count coverage)."""
    out = _BASE_ENGLISH()
    if EXTRA.exists():
        for line in EXTRA.read_text(encoding="utf-8").splitlines():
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
    sys.argv = ["mklang_v6.py", out]
    print("mklang_v6.py: LANG_MAX %d B (i18n_pack_v6.c), catalogue = en.txt + %s, zh = zh.txt + %s"
          % (LANG_MAX, EXTRA.name, ZH_EXTRA.name))
    return mklang.main()


if __name__ == "__main__":
    raise SystemExit(main())
