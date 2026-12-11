#!/usr/bin/env python3
"""check_cfg_navv22.py -- the navv22 card CFG checker (shared check_card_cfg.py + the two new keys).

The shared port/gx9/check_card_cfg.py is deliberately NOT modified: it belongs to every card
package.  navv22 adds EXITWATCH=(0,1) and UNINSTALL=(0,1); this wrapper checks a navv22 CFG with
those ranges and keeps every other range identical to the shared table.

usage: python check_cfg_navv22.py PATH_TO_NOVAHOLD.CFG [--uninstall]
exit 0 = every value is inside the range the payload accepts and the key masks are complete
(an UNINSTALL card is exempt from the key masks: it never takes the screen).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import check_card_cfg as SHARED          # noqa: E402  (read-only import)

RANGES = dict(SHARED.RANGES)
RANGES["EXITWATCH"] = (0, 1)
RANGES["UNINSTALL"] = (0, 1)
MAX_SIZE = 512


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    path = sys.argv[1]
    uninstall = "--uninstall" in sys.argv[2:]
    raw = Path(path).read_bytes()
    bad = 0
    print("  %s\n  %d B (limit %d)" % (path, len(raw), MAX_SIZE))
    if len(raw) > MAX_SIZE:
        print("  x over %d B: the payload truncates" % MAX_SIZE)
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
    if uninstall or seen == {"UNINSTALL"}:
        print("  . UNINSTALL card: no key masks required (it never takes the screen)")
    else:
        for k in ("KEY_UP", "KEY_DOWN", "KEY_SET", "KEY_BACK"):
            if k not in seen:
                print("  ! missing %s" % k)
                bad += 1
    print("\n" + ("PASS -- every value is inside the payload's range" if bad == 0
                  else "FAIL -- %d problem(s)" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
