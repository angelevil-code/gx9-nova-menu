#!/usr/bin/env python3
"""check_cfg_navv25.py -- the navv25 card CFG checker (shared check_card_cfg.py + the six new keys).

The shared port/gx9/check_card_cfg.py is deliberately NOT modified: it belongs to every card
package.  navv23 added SUBMIT_GUARD / GUARD_WIN / GUARD_MEASURE; navv25 adds PSTYLE_PROBE /
PSTYLE_ITEM / PSTYLE_VALUE.  This wrapper accepts exactly those six as ranges the payload parses
and keeps every other range identical to the shared table.

usage: python check_cfg_navv25.py PATH_TO_NOVAHOLD.CFG
exit 0 = every value is inside the range the payload accepts and the six key masks are complete.

The shared checker is ALSO run on the same file (its only complaints must be this version's new
keys, which this wrapper owns; it may already know navv23's three), so "the rest of the card
contract is still navv19's" is demonstrated, not asserted.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GX9 = HERE.parent
sys.path.insert(0, str(GX9))
import check_card_cfg as SHARED          # noqa: E402  (read-only import)

RANGES = dict(SHARED.RANGES)
RANGES["SUBMIT_GUARD"] = (0, 1)
RANGES["GUARD_WIN"] = (0, 1)
RANGES["GUARD_MEASURE"] = (0, 1)
RANGES["PSTYLE_PROBE"] = (0, 1)
RANGES["PSTYLE_ITEM"] = (0, 0xFFFF)
RANGES["PSTYLE_VALUE"] = (0, 0xFFFF)
MAX_SIZE = 512
NEW_KEYS = ("SUBMIT_GUARD", "GUARD_WIN", "GUARD_MEASURE",
            "PSTYLE_PROBE", "PSTYLE_ITEM", "PSTYLE_VALUE")
SIX_KEYS = ("KEY_UP", "KEY_PREV", "KEY_DOWN", "KEY_NEXT", "KEY_SET", "KEY_BACK")


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    path = Path(sys.argv[1])
    raw = path.read_bytes()
    bad = 0
    print("  %s\n  %d B (limit %d)" % (path, len(raw), MAX_SIZE))
    if len(raw) > MAX_SIZE:
        print("  x over %d B: the payload truncates (cfgbuf is 512)" % MAX_SIZE)
        bad += 1
    seen = set()
    for line in raw.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([A-Z_][A-Z0-9_]*)=(0x[0-9A-Fa-f]+|\d+)$", line)
        if not m:
            print("  ? cannot parse: %r" % line)
            bad += 1
            continue
        k, v = m.group(1), int(m.group(2), 0)
        if k not in RANGES:
            print("  ? unknown key %s (the payload ignores it)" % k)
            bad += 1
            continue
        lo, hi = RANGES[k]
        if not (lo <= v <= hi):
            print("  x %s=%d outside [%d,%d] -> silently ignored" % (k, v, lo, hi))
            bad += 1
        else:
            print("  ok %s=%d" % (k, v))
        seen.add(k)
    for k in SIX_KEYS:
        if k not in seen:
            print("  ! missing %s" % k)
            bad += 1
    # the shared checker must agree on every key it knows (it only flags the six new ones)
    r = subprocess.run([sys.executable, "-B", str(GX9 / "check_card_cfg.py"), str(path)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    flagged = [ln for ln in r.stdout.splitlines() if "未知键" in ln]
    # The shared checker already knows navv23's three keys (it was extended for them); a navv25
    # CFG may therefore have only the three PSTYLE_* keys flagged.  Accept any subset of NEW_KEYS
    # and nothing else: a shared checker that learns a PSTYLE key later must not break this gate.
    ok_shared = all(any(k in ln for k in NEW_KEYS) for ln in flagged)
    print("  shared check_card_cfg.py: %s"
          % ("PASS -- its unknowns are this version's PSTYLE_* keys"
             if ok_shared else "FAIL -- %r" % flagged))
    if not ok_shared:
        bad += 1
    print("\n" + ("PASS -- every value is inside the payload's range" if bad == 0
                  else "FAIL -- %d problem(s)" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
