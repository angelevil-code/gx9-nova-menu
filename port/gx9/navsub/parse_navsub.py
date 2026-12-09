#!/usr/bin/env python3
"""parse_navsub.py -- read a:\\NOVAHOLD.LOG from a navsub flight and print the verdict.

    python port/gx9/navsub/parse_navsub.py NOVAHOLD.LOG

It only reads the text the payload wrote; no camera and no binary analysis.  Exit 0 = the log
satisfies the card's PASS criteria, 1 = FAIL/aborted, 2 = not a navsub log.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

PASS = 0
FAIL = 1


def field(text: str, key: str):
    m = re.search(r"\b%s=([0-9A-Fa-fx]+)\b" % re.escape(key), text)
    return m.group(1) if m else None


def tok(line: str, key: str):
    """The raw token value after `key=`, letters allowed (abort=none, etc.)."""
    m = re.search(r"\b%s=([^\s]+)" % re.escape(key), line)
    return m.group(1) if m else None


def line_with(text: str, prefix: str) -> str:
    for line in text.splitlines():
        if line.startswith(prefix):
            return line
    return ""


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    text = Path(sys.argv[1]).read_text(encoding="latin-1", errors="replace")
    if "[sub] navsub=1" not in text:
        print("not a navsub log (no `[sub] navsub=1`)")
        return 2

    print("== navsub log summary ==")
    for key in ("[sub] cfg ", "[sub] snap ", "[sub] hole_pre=", "[sub] gate_pre=",
                "[sub] step2 ", "[sub] step3 ", "[sub] step4 ", "[sub] step5 ",
                "[sub] step6 ", "[sub] step7 ", "[sub] revert ", "[sub] readonly=",
                "[sub] fail ", "[sub] abort="):
        ln = line_with(text, key)
        if ln:
            print("  " + ln)

    abort = tok(line_with(text, "[sub] abort="), "abort")
    done = tok(line_with(text, "[sub] abort="), "done") or \
        tok(line_with(text, "[sub] readonly="), "done")
    ro = tok(line_with(text, "[sub] readonly="), "readonly")
    writes = tok(line_with(text, "[sub] abort="), "writes") or \
        tok(line_with(text, "[sub] readonly="), "writes")
    print("\n== verdict ==")
    if ro == "1":
        gate = tok(line_with(text, "[sub] gate_pre="), "gate_pre")
        ok = (gate == "0" and writes == "0" and done == "1")
        print("  read-only baseline: gate_pre=%s writes=%s -> %s"
              % (gate, writes, "PASS" if ok else "FAIL"))
        return PASS if ok else FAIL

    gate_pre = field(line_with(text, "[sub] gate_pre="), "gate_pre")
    gate_post = field(line_with(text, "[sub] step4 "), "gate_post")
    step5 = line_with(text, "[sub] step5 ")
    step6 = line_with(text, "[sub] step6 ")
    step7 = line_with(text, "[sub] step7 ")
    checks = {
        "gate_pre=0": gate_pre == "0",
        "gate_post=1": gate_post == "1",
        "apply=1": (field(step5, "apply") or "") not in ("", "0", "00000000"),
        "step7 row_ok=1": field(step7, "row_ok") == "1",
        "step7 sub=0": field(step7, "sub") in ("0", "00000000"),
        "step7 hole_ff=1": field(step7, "hole_ff") == "1",
        "step7 eep_eq=1": field(step7, "eep_eq") == "1",
        "step7 gb_eq=1": field(step7, "gb_eq") == "1",
        "abort=none": abort == "none",
        "done=1": done == "1",
    }
    for k, v in checks.items():
        print("  %-18s %s" % (k, "ok" if v else "FAIL"))
    if step6:
        print("  step6: %s" % step6.strip())
    if abort and abort != "none":
        print("  aborted at %s -- recovery line: %s" % (abort, line_with(text, "[sub] revert ").strip()))
    ok = all(checks.values())
    print("\n  %s" % ("PASS" if ok else "FAIL"))
    return PASS if ok else FAIL


if __name__ == "__main__":
    sys.exit(main())
