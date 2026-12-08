#!/usr/bin/env python3
"""make_v3_patch.py -- regenerate port/gx9/navv3/v3-edits.patch (the navv2 -> navv3 hop).

Why a generator and not `diff -u`: the diff on this box is WinuxCmd 1.2.1, and on this pair of files
it emits hunks whose declared line counts do not match their bodies (three lines around a blank line
go missing), which makes the patch unusable for the byte-for-byte provenance check.  Python's
difflib writes a consistent unified diff, and a generator makes the patch reproducible:

    python port/gx9/navv3/make_v3_patch.py          # writes v3-edits.patch and prints the counts
    python port/gx9/navv3/make_v3_patch.py --check  # exit 1 if the file on disk differs

The three files are the whole difference between the two directories; everything else in navv3 is a
byte-identical copy (check_navanav.py groups 15 assert that).
"""
from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V2 = HERE.parent / "navv2"
V3 = HERE
FILES = ("ui.c", "ui.h", "navanav.c")
OUT = HERE / "v3-edits.patch"


def build() -> str:
    parts: list[str] = []
    for name in FILES:
        a = (V2 / name).read_text(encoding="utf-8").splitlines(keepends=True)
        b = (V3 / name).read_text(encoding="utf-8").splitlines(keepends=True)
        parts.extend(difflib.unified_diff(
            a, b,
            fromfile="port/gx9/navv2/" + name,
            tofile="port/gx9/navv3/" + name,
            n=3))
    return "".join(parts)


def counts(text: str) -> dict[str, int]:
    out: dict[str, int] = {}
    cur = None
    for line in text.split("\n"):
        if line.startswith("+++ "):
            cur = line[4:].strip()
            out[cur] = 0
        elif line.startswith("@@") and cur is not None:
            out[cur] += 1
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    text = build()
    if args.check:
        old = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if old != text:
            print("v3-edits.patch is STALE -- rerun without --check", file=sys.stderr)
            return 1
        print("v3-edits.patch is up to date")
        return 0
    OUT.write_text(text, encoding="utf-8", newline="\n")
    for path, n in counts(text).items():
        print(f"{n:3d} hunks  {path}")
    print(f"wrote {OUT} ({len(text)} B)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
