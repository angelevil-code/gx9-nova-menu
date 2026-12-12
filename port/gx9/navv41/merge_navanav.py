#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""resolve.py -- build port/gx9/navv41/navanav.c from the two three-way merges.

Step 1  navv36(base) + navv39(ours) + navv37(theirs)      -> m1
Step 2  resolve the one conflict in m1 (the version string) as NAVV41
Step 3  navv36(base) + step-2 result(ours) + navv38(theirs) -> m2
Step 4  resolve m2's three conflicts by hand (this file) as navv41

Line endings: every source in this tree is CRLF.  The merges are done and the conflicts split on
LF (normalised in memory); the result is written back as CRLF, which is what the compiler and every
other file of the directory have.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

W = Path(__file__).resolve().parents[3] / "nova-work" / "navv41-merge"
GX = W.parents[1] / "port" / "gx9"
VERSION_LINE = '    sb_s(&t, "NAVV41 away=1 state=");'


def nl(s: str) -> str:
    """exactly one trailing newline"""
    return s.rstrip("\n") + "\n"


def _lf(b: bytes) -> str:
    return b.decode("utf-8").replace("\r\n", "\n")


def merge(ours: Path, base: Path, theirs: Path, out: Path) -> int:
    r = subprocess.run(["git", "merge-file", "-p", str(ours), str(base), str(theirs)],
                       capture_output=True)
    out.write_bytes(r.stdout)
    return r.returncode


def split_conflicts(text: str):
    """-> list of ('text', s) / ('conflict', (ours, theirs)); no nesting in the inputs used here."""
    out, i = [], 0
    while True:
        a = text.find("<<<<<<< ", i)
        if a < 0:
            out.append(("text", text[i:]))
            return out
        out.append(("text", text[i:a]))
        b = text.find("\n=======\n", a)
        c = text.find("\n>>>>>>> ", b)
        if b < 0 or c < 0:
            raise SystemExit("unbalanced conflict markers")
        ours = text[text.find("\n", a) + 1:b]
        theirs = text[b + len("\n=======\n"):c + 1]
        out.append(("conflict", (ours, theirs)))
        i = text.find("\n", c + 1) + 1


def main() -> int:
    base = GX / "navv36" / "navanav.c"
    v37 = GX / "navv37" / "navanav.c"
    v38 = GX / "navv38" / "navanav.c"
    v39 = GX / "navv39" / "navanav.c"

    # ---- step 1: navv39's film work + navv37's boot/schedule/log work
    m1 = W / "m1.c"
    print("merge 37: rc", merge(v39, base, v37, m1))
    t1 = _lf(m1.read_bytes())
    n37 = 0
    resolved1 = []
    for kind, payload in split_conflicts(t1):
        if kind == "text":
            resolved1.append(payload)
            continue
        ours, theirs = payload
        assert "away=1 state=" in ours and "away=1 state=" in theirs, (ours, theirs)
        n37 += 1
        resolved1.append(VERSION_LINE + "\n")
    print("  step-1 conflicts resolved (version string):", n37)
    ours2 = W / "ours2.c"
    ours2.write_bytes("".join(resolved1).replace("\n", "\r\n").encode("utf-8"))

    # ---- step 2: + navv38's OSD/exit work
    m2 = W / "m2.c"
    print("merge 38: rc", merge(ours2, base, v38, m2))
    text = _lf(m2.read_bytes())
    out, n = [], 0
    for kind, payload in split_conflicts(text):
        if kind == "text":
            out.append(payload)
            continue
        ours, theirs = payload
        n += 1
        if n == 1:                                    # hstate struct: BOTH field groups
            out.append(nl(theirs) + nl(ours))
        elif n == 2:                                  # nav_step: navv38's helpers + navv39's comment
            last = "/* one direction step: the mode decides what the same physical key does */"
            body = theirs.rstrip("\n")
            assert body.endswith(last), repr(theirs[-120:])
            out.append(nl(body[: len(body) - len(last)]) + nl(ours))
        elif n == 3:                                  # SET: film page first, then EDIT/autoback
            # theirs opens with the SAME `if (nav_mode == MODE_EDIT) {` ours already wrote as the
            # `else if` branch, so only the comment block + the declaration are taken from it.
            first, rest = theirs.split("\n", 1)
            assert first.strip() == "if (nav_mode == MODE_EDIT) {", repr(first)
            out.append(nl(ours) + rest)
        elif n == 4:                                  # the version string, again
            assert "away=1 state=" in ours and "away=1 state=" in theirs
            out.append(VERSION_LINE + "\n")
        else:
            raise SystemExit("unexpected extra conflict")
    final = "".join(out)
    for marker in ("<<<<<<<", ">>>>>>>", "\n=======\n"):
        if marker in final:
            raise SystemExit("conflict marker left: %r" % marker)
    dst = GX / "navv41" / "navanav.c"
    dst.write_bytes(final.replace("\n", "\r\n").encode("utf-8"))
    print("step-2 conflicts resolved:", n, "->", dst, dst.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
