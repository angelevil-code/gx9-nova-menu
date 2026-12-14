#!/usr/bin/env python3
"""check_taskfree.py -- the gate's comment-tolerant hard assertion, independent of the suite.

WHY A SECOND CHECKER
  The suite already asserts "no acre_tsk/dly_tsk token in payload CODE" (its S9 block strips C and
  assembler comments).  This script is the shell gate's own copy so a change to the suite cannot
  weaken the one property navv74 exists for.  It reads the *sources* (what we wrote) -- the other
  three checks in check74.sh read the *artifact* (symbols, call targets, literals).

usage: python -B check_taskfree.py   (run from port/gx9/navv74)
exit 0 = no task/delay call token in any payload source's code.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
C_FILES = [p for p in sorted(HERE.glob("*.c")) if p.name != "check_taskfree.py"]
S_FILES = sorted(HERE.glob("*.S"))
TOKENS = re.compile(r"\b(acre_tsk|dly_tsk|slp_tsk|wup_tsk|T_CTSK|itskpri|stksz)\b")


def strip_c(text: str) -> str:
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            out.append(c)
            i += 1
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    out.append(text[i])
                    i += 1
                out.append(text[i])
                i += 1
            if i < n:
                out.append(text[i])
                i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def strip_asm(text: str) -> str:
    out = []
    for line in text.splitlines():
        line = line.split("@", 1)[0]
        out.append(line)
    txt = "\n".join(out)
    txt = re.sub(r"/\*.*?\*/", "", txt, flags=re.S)
    txt = re.sub(r"//[^\n]*", "", txt)
    return txt


def main() -> int:
    bad = 0
    for p in C_FILES:
        code = strip_c(p.read_text(encoding="utf-8", errors="replace"))
        hits = sorted(set(TOKENS.findall(code)))
        if hits:
            print("*** %s has task-call tokens in CODE: %s" % (p.name, hits))
            bad = 1
    for p in S_FILES:
        code = strip_asm(p.read_text(encoding="utf-8", errors="replace"))
        hits = sorted(set(TOKENS.findall(code)))
        if hits:
            print("*** %s has task-call tokens in CODE: %s" % (p.name, hits))
            bad = 1
    print("check_taskfree: %d C + %d asm sources, %s" %
          (len(C_FILES), len(S_FILES), "FAIL" if bad else "clean (no acre_tsk/dly_tsk in code)"))
    return bad


if __name__ == "__main__":
    sys.exit(main())
