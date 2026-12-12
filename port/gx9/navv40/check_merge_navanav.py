#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_merge.py -- prove the navv40 merge really carries every line navv37/navv38 added.

For each of the three deliveries' diffs against the shared baseline navv36:
  * every ADDED line must appear in port/gx9/navv40/navanav.c;
  * the merge must not DELETE anything navv39 had (navv40 = navv39 + the other two), except the
    one version token that all three versions own.
"""
from __future__ import annotations

import sys
from pathlib import Path

W = Path(__file__).resolve().parents[3] / "nova-work" / "navv40-merge"
GX = W.parents[1] / "port" / "gx9"
MERGED = (GX / "navv40" / "navanav.c").read_text(encoding="utf-8").replace("\r\n", "\n")
VERSIONS = ('"NAVV37 away=1 state="', '"NAVV38 away=1 state="', '"NAVV39 away=1 state="',
            '"NAVV40 away=1 state="')


def added_lines(diff: Path):
    for ln in diff.read_text(encoding="utf-8").replace("\r\n", "\n").split("\n"):
        if ln.startswith("+++") or not ln.startswith("+"):
            continue
        body = ln[1:]
        if body.strip() == "":
            continue
        yield body


def main() -> int:
    bad, total = [], 0
    for name in ("d37.diff", "d38.diff", "d39.diff"):
        n = 0
        for body in added_lines(W / name):
            total += 1
            if any(v in body for v in VERSIONS):
                continue                     # the version token is navv40's own
            n += 1
            if body not in MERGED:
                bad.append((name, body))
        print("%-9s added lines carried: %d" % (name, n))
    print("total added-line checks: %d, missing: %d" % (total, len(bad)))
    for name, body in bad[:20]:
        print("  MISSING %s: %s" % (name, body))
    # nothing navv39 had may have been dropped, UNLESS navv37/navv38 deliberately replaced it
    replaced = set()
    for name in ("d37.diff", "d38.diff"):
        for ln in (W / name).read_text(encoding="utf-8").replace("\r\n", "\n").split("\n"):
            if ln.startswith("---") or not ln.startswith("-"):
                continue
            replaced.add(ln[1:].strip())
    v39 = (GX / "navv39" / "navanav.c").read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
    v40 = set(MERGED.split("\n"))
    gone = [ln for ln in v39 if ln not in v40 and "NAVV39 away=1 state=" not in ln
            and ln.strip() not in replaced and ln.strip() != ""]
    print("navv39 lines dropped without navv37/navv38 replacing them (must be 0):", len(gone))
    for ln in gone[:10]:
        print("  DROPPED:", ln)
    return 0 if not bad and not gone else 1


if __name__ == "__main__":
    sys.exit(main())
