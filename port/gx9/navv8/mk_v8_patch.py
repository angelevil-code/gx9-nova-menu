#!/usr/bin/env python3
"""mk_v8_patch.py -- regenerate v8-edits.patch / v8-edits-ui.patch from navv6 -> navv8.

WHAT THE PATCHES ARE FOR
  navv8 = navv6 + a documented set of edits.  check_navv8.py group 15 REBUILDS navv8's sources by
  applying these patches to navv6's and compares the result byte for byte, so "navv8 is navv6 plus
  these hunks and nothing else" is a test, not a claim.  A patch that no longer applies means the
  provenance claim is stale -- which is exactly what this file makes impossible to miss.

  Regenerate them whenever ui.c / ui.h / navanav.c change:
      python port/gx9/navv8/mk_v8_patch.py
  then re-run the build (which re-verifies them).

  Only these three files may appear in a patch.  Every other source in navv8 must be BYTE-IDENTICAL
  to navv6's (group 15 checks that too, file by file, with sha256).
"""
from __future__ import annotations

import difflib
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
V6 = HERE.parent / "navv6"

FILES = [("navanav.c", "v8-edits.patch"), ("ui.c", "v8-edits-ui.patch"), ("ui.h", "v8-edits-ui.patch")]


def main() -> int:
    chunks: dict[str, list[str]] = {}
    for name, out in FILES:
        a = (V6 / name).read_text(encoding="utf-8").splitlines()
        b = (HERE / name).read_text(encoding="utf-8").splitlines()
        d = list(difflib.unified_diff(
            a, b,
            fromfile="port/gx9/navv6/" + name,
            tofile="port/gx9/navv8/" + name,
            lineterm="", n=3))
        if not d:
            raise SystemExit(f"{name} is identical to navv6's: there is nothing to record")
        chunks.setdefault(out, []).extend(d)
    for out, lines in chunks.items():
        (HERE / out).write_text("\n".join(lines) + "\n", encoding="utf-8")
        hunks = sum(1 for l in lines if l.startswith("@@"))
        print(f"{out}: {hunks} hunks, {len(lines)} diff lines")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
