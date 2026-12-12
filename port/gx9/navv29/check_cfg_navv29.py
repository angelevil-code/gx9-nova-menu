#!/usr/bin/env python3
"""check_cfg_navv29.py -- navv29's OWN card checker (the shared check_card_cfg.py is not touched).

It judges one a:\\NOVAHOLD.CFG against THIS payload's contract.  The only new key over navv26 is
LUTINSTR, so this file is navv26's checker plus that key plus its two profiles:

  * every key the payload parses is allowed, any other key is an ERROR (a typo'd switch is
    silently ignored by the payload -- exactly the quiet no-op a card must not ship),
  * the file is at most 512 B and every line is KEY=VALUE,
  * the six measured key masks and the measured key address,
  * the numeric ranges the payload enforces (LUTSTR 0..4, LUTINSTR 0..1, ...).

  --profile instr   GX9卡-拍照LUT仪表 : LUTINSTR=1 LUTHOOK=1 LUTSTR=4 REAL=0.
                    It also requires OSDOFF to be 0/absent: the instrument's three trampolines
                    live in the 28-byte OSDOFF slot (0x03E9F0C8), and nav_instr_install()
                    refuses (instrst=0x85) rather than share it.  SAFE=1 keeps the read-only
                    refuse file active.
  --profile off     GX9卡-navv29-全关 : every new switch at its off value; this card is navv26
                    byte for byte (LUTINSTR=0 is the default, so spelling it only costs a cfg=).

usage: python port/gx9/navv29/check_cfg_navv29.py <CFG> [--profile instr|off] [--quiet]
exit 0 = the card is valid.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CFG_MAX = 512
KEYADDR = "0x062191A8"
SIX = {"KEY_UP": 0x08, "KEY_PREV": 0x40, "KEY_DOWN": 0x10, "KEY_NEXT": 0x20,
       "KEY_SET": 0x1000, "KEY_BACK": 0x80}

# every key cfg_parse() knows (navv29 = navv26 + LUTINSTR) -> the inclusive range it accepts
KNOWN = {
    "HOOK": (0, 1), "FRAMES": (0, 1 << 31), "HOLD": (0, 1 << 31), "SETTLE": (0, 1 << 31),
    "WAIT": (0, 1 << 31), "PANELW": (0, 1 << 20), "PROBE": (0, 1), "DRAW": (0, 1),
    "INTACT": (0, 1), "PATTERN": (0, 1 << 20), "INV": (0, 1), "REPAIR": (0, 1 << 20),
    "RERENDER": (0, 1 << 20), "KEYADDR": (0, 0xFFFFFFFF), "KEY_UP": (0, 0xFFFFFFFF),
    "KEY_DOWN": (0, 0xFFFFFFFF), "KEY_SET": (0, 0xFFFFFFFF), "KEY_BACK": (0, 0xFFFFFFFF),
    "KEY_AFAE": (0, 0xFFFFFFFF), "KEY_PREV": (0, 0xFFFFFFFF), "KEY_NEXT": (0, 0xFFFFFFFF),
    "PAGE": (0, 32), "OSDOFF": (0, 1), "MUTEKEY": (0, 2), "MUTE_MASK": (0, 0xFFFFFFFF),
    "SMPSYNC": (0, 2), "REAL": (0, 1), "P0L1": (0, 2), "L1A2STEP": (0, 1),
    "WHITELIST_STRICT": (0, 1), "SUBMIT_GUARD": (0, 1), "GUARD_WIN": (0, 1),
    "GUARD_MEASURE": (0, 1), "PSTYLE_PROBE": (0, 1), "PSTYLE_ITEM": (0, 0xFFFF),
    "PSTYLE_VALUE": (0, 0xFFFF), "P9REAL": (0, 1), "P9L1": (0, 2), "P23L1": (0, 2),
    "UIHOOK": (0, 1), "UIQ": (0, 1), "UITEST": (0, 1), "LUTPROBE": (0, 1),
    "LUTHOOK": (0, 1), "LUTSTR": (0, 4), "LUTINSTR": (0, 1),
    "FUSE": (0, 1), "SAFE": (0, 1), "IDGATE": (0, 1),
    "EXITWATCH": (0, 1), "UNINSTALL": (0, 1), "SEL": (0, 1 << 20), "VAL0": (0, 1 << 20),
    "VAL1": (0, 1 << 20), "VAL2": (0, 1 << 20), "VAL3": (0, 1 << 20),
}

PROFILES = {
    # the instrument card: the meter on, the inverted LUT engine on, no camera write path.
    "instr": {"LUTINSTR": 1, "LUTHOOK": 1, "LUTSTR": 4, "LUTPROBE": 0, "REAL": 0,
              "OSDOFF": 0, "SUBMIT_GUARD": 0, "UNINSTALL": 0, "SAFE": 1, "IDGATE": 1},
    # every new switch off; SAFE/IDGATE keep navv19's product default (1).
    "off": {"LUTINSTR": 0, "LUTHOOK": 0, "LUTPROBE": 0, "LUTSTR": 0, "REAL": 0,
            "SUBMIT_GUARD": 0, "PSTYLE_PROBE": 0, "UNINSTALL": 0, "GUARD_MEASURE": 0,
            "SAFE": 1, "IDGATE": 1},
}

FAILS, PASSES = [], []


def ck(ok, what, detail=""):
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what,
                           ("  (" + str(detail) + ")") if detail else ""))
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cfg")
    ap.add_argument("--profile", choices=sorted(PROFILES))
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    p = Path(a.cfg)
    if not p.exists():
        print("missing %s" % p)
        return 1
    raw = p.read_bytes()
    ck(len(raw) <= CFG_MAX, "the card is at most %d B (the payload truncates above that)" % CFG_MAX,
       len(raw))
    ck(b"\x00" not in raw, "the card has no NUL byte")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        print("  [FAIL] the card is not UTF-8")
        return 1

    vals = {}
    bad_lines = []
    for nr, ln in enumerate(text.splitlines(), 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(0[xX][0-9A-Fa-f]+|\d+)$", s)
        if not m:
            bad_lines.append((nr, ln))
            continue
        k = m.group(1).upper()
        vals[k] = int(m.group(2), 0)
    ck(not bad_lines, "every non-comment line is KEY=VALUE", bad_lines[:3])
    for k in sorted(vals):
        if k not in KNOWN:
            print("  [FAIL] unknown key %s (a typo is silently ignored by the payload)" % k)
            FAILS.append(("unknown key %s" % k, ""))
    for k, v in sorted(vals.items()):
        if k in KNOWN:
            lo, hi = KNOWN[k]
            ck(lo <= v <= hi, "%s=%d is inside the payload's range %d..%d" % (k, v, lo, hi))
    ck(vals.get("KEYADDR") is None or vals["KEYADDR"] == int(KEYADDR, 16),
       "KEYADDR is the measured key word %s" % KEYADDR,
       hex(vals.get("KEYADDR", 0)))
    for k, want in SIX.items():
        ck(k in vals and vals[k] == want, "the measured mask %s=0x%X" % (k, want),
           vals.get(k))

    if a.profile:
        print("  -- profile %s" % a.profile)
        for k, want in PROFILES[a.profile].items():
            have = vals.get(k, 0)          # absent = the payload's default, which is 0 here
            ck(have == want, "%s=%d (profile %s)" % (k, want, a.profile), have)
        if a.profile == "instr":
            # the instrument's trampolines live in the OSDOFF slot: this is a hard requirement
            ck(not vals.get("OSDOFF", 0), "OSDOFF is 0/absent -- the instrument needs that slot")
            ck(vals.get("LUTHOOK") == 1 and vals.get("LUTSTR") == 4,
               "the LUT engine is on with the card table at full strength")
            ck(b"LUTINSTR=1" in raw, "the literal LUTINSTR=1 is spelled (not left to the default)")

    if not a.quiet:
        print("  %d PASS / %d FAIL -- %s" % (len(PASSES), len(FAILS), p.name))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
