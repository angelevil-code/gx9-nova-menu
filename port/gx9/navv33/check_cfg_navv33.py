#!/usr/bin/env python3
"""check_cfg_navv33.py -- navv33's OWN card checker (navv32's slots + navv31's AWAY detector;
the shared check_card_cfg.py is never touched).

It judges one a:\\\\NOVAHOLD.CFG against THIS payload's contract:

  * the six measured key masks and the measured key address,
  * the file is at most 512 B (the payload truncates above that) and every line is KEY=VALUE,
  * EVERY key the payload parses is allowed, and any other key is an ERROR -- a typo'd switch is
    silently ignored by the payload, which is exactly the kind of quiet no-op a card must not ship,
  * the numeric ranges the payload enforces (LUTSTR 0..4, LUTSLOT 0..7, AWAYDB 0..8, PSTYLE_ITEM
    <= 0xFFFF, ...),
  * navv32: LUTSLOT / LUTNAME0..7 are string-aware.  A LUTNAME is an 8.3 file name -- 1..8 base
    characters, one '.', 1..3 extension characters, A-Z/a-z/0-9/_/- -- the SAME predicate the
    payload applies before it builds "a:\\<name>".  A name with a '\\', ':' or a long extension is
    an ERROR here even though the payload would just ignore the line: the operator asked for a file
    that will never be opened.
  * navv32: LUTSLOT/LUTNAME on a card that installs no LUT engine (LUTHOOK=0 LUTPROBE=0) is an
    ERROR: the module is never initialised, so the keys would do nothing at all.
  * navv31: AWAYDB/AWAYBOTH/AWAYLOG are checked against their ranges and their defaults, and a
    card that turns AWAY off while spelling them is a WARNING-shaped error (they are inert).

  --profile main    GX9卡-navv26-总卡      (REAL=1 SUBMIT_GUARD=1 LUTHOOK=0, navv26 defaults)
  --profile lut     GX9卡-LUT直通          (AWAY=1 LUTHOOK=1 LUTSTR=4 REAL=0)
  --profile lutoff  GX9卡-LUT直通-无LUT    (AWAY=1 LUTHOOK=0)
  --profile multi   GX9卡-多LUT            (AWAY=1 LUTHOOK=1 LUTSTR=4 REAL=0 LUTSLOT=0..7)
  --profile total   GX9卡-LUT总卡          (multi + AWAYBOTH=1 AWAYLOG=1 AWAYDB=0)
  --profile off     GX9卡-navv26-全关      (the task's all-off list)
  no profile        a plain syntax/range/name check of any navv33 card.

usage: python port/gx9/navv33/check_cfg_navv33.py <CFG> [--profile main|lut|lutoff|multi|total|off]
       [--quiet]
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
       "KEY_SET": 0x1000, "KEY_BACK": 0x480}

# every numeric key cfg_parse() knows (navv28 + navv32's LUTSLOT) -> the inclusive range it accepts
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
    "LUTHOOK": (0, 1), "LUTSTR": (0, 4), "FUSE": (0, 1), "SAFE": (0, 1), "IDGATE": (0, 1),
    "EXITWATCH": (0, 1), "UNINSTALL": (0, 1), "SEL": (0, 1 << 20), "VAL0": (0, 1 << 20),
    "VAL1": (0, 1 << 20), "VAL2": (0, 1 << 20), "VAL3": (0, 1 << 20),
    "AWAY": (0, 1), "AWAYKEY": (0, 0xFFFFFFFF), "AWAYDOT": (0, 1),
    # navv32
    "LUTSLOT": (0, 7),
    # navv31
    "AWAYDB": (0, 8), "AWAYBOTH": (0, 1), "AWAYLOG": (0, 1),
}
NAMES = {"LUTNAME%d" % i for i in range(8)}
NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,8}\.[A-Za-z0-9_-]{1,3}$")

PROFILES = {
    "main": {"REAL": 1, "SUBMIT_GUARD": 1, "LUTHOOK": 0, "LUTPROBE": 0, "LUTSTR": 0,
             "EXITWATCH": 1, "UNINSTALL": 0, "GUARD_WIN": 1, "GUARD_MEASURE": 0,
             "PSTYLE_PROBE": 0, "PSTYLE_ITEM": 0x001F, "PSTYLE_VALUE": 0, "SAFE": 1, "IDGATE": 1},
    "off": {"REAL": 0, "LUTHOOK": 0, "LUTPROBE": 0, "LUTSTR": 0, "SUBMIT_GUARD": 0,
            "PSTYLE_PROBE": 0, "UNINSTALL": 0, "GUARD_MEASURE": 0, "SAFE": 1, "IDGATE": 1},
    "lut": {"AWAY": 1, "LUTHOOK": 1, "LUTPROBE": 0, "LUTSTR": 4, "REAL": 0, "SUBMIT_GUARD": 0,
            "PSTYLE_PROBE": 0, "UNINSTALL": 0, "GUARD_MEASURE": 0, "SAFE": 1, "IDGATE": 1},
    "lutoff": {"AWAY": 1, "LUTHOOK": 0, "LUTPROBE": 0, "LUTSTR": 4, "REAL": 0, "SAFE": 1,
               "IDGATE": 1},
    "multi": {"AWAY": 1, "LUTHOOK": 1, "LUTPROBE": 0, "LUTSTR": 4, "REAL": 0, "SUBMIT_GUARD": 0,
              "PSTYLE_PROBE": 0, "UNINSTALL": 0, "GUARD_MEASURE": 0, "SAFE": 1, "IDGATE": 1},
    "total": {"AWAY": 1, "LUTHOOK": 1, "LUTPROBE": 0, "LUTSTR": 4, "LUTSLOT": 0,
              "AWAYBOTH": 1, "AWAYLOG": 1, "AWAYDB": 0, "REAL": 0, "SUBMIT_GUARD": 0,
              "PSTYLE_PROBE": 0, "UNINSTALL": 0, "GUARD_MEASURE": 0, "SAFE": 1, "IDGATE": 1},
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
    ap.add_argument("--profile", choices=sorted(PROFILES), default=None)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    p = Path(a.cfg)
    if not p.exists():
        print("check_cfg_navv33: no such file: %s" % p)
        return 2
    raw = p.read_bytes()
    print("check_cfg_navv33: %s  %d B%s" % (p.name, len(raw),
                                            "  profile=%s" % a.profile if a.profile else ""))
    ck(len(raw) <= CFG_MAX, "the CFG is at most %d B (the payload truncates above)" % CFG_MAX,
       len(raw))
    text = raw.decode("latin-1")
    kv, bad_lines = {}, []
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(\S+)$", s)
        if not m:
            bad_lines.append((i, line))
            continue
        key, val = m.group(1).upper(), m.group(2)
        if key in NAMES:
            kv[key] = val
        else:
            try:
                kv[key] = int(val, 0)
            except ValueError:
                bad_lines.append((i, line))
    ck(not bad_lines, "every line is KEY=VALUE (comments start with #)", bad_lines[:3])
    # navv32: LUTNAME values are names, not numbers; every numeric line must parse as a number
    unknown = sorted(set(kv) - set(KNOWN) - NAMES)
    ck(not unknown, "every key is one this payload parses (a typo is an error, not a no-op)",
       unknown)
    ck(kv.get("KEYADDR") == int(KEYADDR, 16), "KEYADDR is the measured word %s" % KEYADDR,
       hex(kv.get("KEYADDR", 0)))
    for k, v in SIX.items():
        ck(kv.get(k) == v, "%s=%s (one of the six measured masks)" % (k, hex(v)),
           hex(kv.get(k, 0)))
    out_of_range = [(k, v) for k, v in kv.items() if k in KNOWN and not
                    KNOWN[k][0] <= v <= KNOWN[k][1]]
    ck(not out_of_range, "every numeric value is inside the range the payload enforces",
       out_of_range)
    # navv32: the two new keys
    for k in sorted(k for k in kv if k in NAMES):
        ck(bool(NAME_RE.match(str(kv[k]))),
           "%s is an 8.3 file name (1..8 base . 1..3 ext, no path)" % k, kv[k])
    if "LUTSLOT" in kv:
        ck(0 <= kv["LUTSLOT"] <= 7, "LUTSLOT is 0..7", kv["LUTSLOT"])
    if "LUTSLOT" in kv or any(k in kv for k in NAMES):
        ck(kv.get("LUTHOOK", 0) == 1 or kv.get("LUTPROBE", 0) == 1,
           "LUTSLOT/LUTNAME only on a card that opens the LUT module (LUTHOOK=1 or LUTPROBE=1)",
           "LUTHOOK=%s LUTPROBE=%s" % (kv.get("LUTHOOK"), kv.get("LUTPROBE")))
    # navv31's three detector keys: ranges, defaults, and "inert without AWAY"
    for k, dflt in (("AWAYDB", 0), ("AWAYBOTH", 1), ("AWAYLOG", 1)):
        if k in kv:
            ck(0 <= kv[k] <= 8 if k == "AWAYDB" else 0 <= kv[k] <= 1,
               "%s is inside the range the payload enforces" % k, kv[k])
            ck(kv.get("AWAY", 0) == 1,
               "%s is only meaningful on an AWAY=1 card (the payload ignores it otherwise)" % k,
               kv.get("AWAY"))
        else:
            ck(True, "%s is absent -> the payload's default %d applies" % (k, dflt))
    # navv26/navv28's own switches
    for k in ("LUTHOOK", "LUTPROBE", "LUTSTR", "SUBMIT_GUARD", "GUARD_WIN", "GUARD_MEASURE",
              "PSTYLE_PROBE", "PSTYLE_ITEM", "PSTYLE_VALUE", "UNINSTALL"):
        ck(k in kv, "the navv26 switch %s is spelled on the card" % k)
    ck("AWAY" in kv, "the navv28 mode switch AWAY is spelled on the card")
    ck(kv.get("AWAYKEY", 0) != 0x400,
       "AWAYKEY is not the bare AF/AE bit (a half-press must never open the menu)",
       hex(kv.get("AWAYKEY", 0)))
    ck(True, "the AWAY toggle mask: %s" % ("derived (KEY_BACK & ~KEY_AFAE)"
                                           if kv.get("AWAYKEY", 0) == 0
                                           else hex(kv.get("AWAYKEY", 0))))
    ck(kv.get("EXITWATCH", 1) in (0, 1), "EXITWATCH is 0 or 1 (default 1 = the watchdog)")
    if a.profile:
        want = PROFILES[a.profile]
        for k, v in want.items():
            got = kv.get(k, 1 if k == "EXITWATCH" else None)
            ck(got == v, "profile %s: %s=%s" % (a.profile, k, hex(v) if v > 9 else v),
               "absent (default)" if got is None else (hex(got) if got > 9 else got))
        if a.profile == "multi":
            ck("LUTSLOT" in kv, "profile multi: LUTSLOT is spelled (the card picks a starting slot)")
            ck(0 <= kv.get("LUTSLOT", -1) <= 7, "profile multi: LUTSLOT is 0..7",
               kv.get("LUTSLOT"))
            # The default names already carry eight slots (slot 0 NOVALUT.BIN, 1..7 NOVALU0..6),
            # so LUTNAME is optional.  When the card DOES rename, it must name at least two
            # different files -- otherwise "multiple LUTs" is just a claim.
            named = sorted(k for k in NAMES if k in kv)
            if named:
                ck(len(named) >= 2, "profile multi: at least two LUTNAME<n> keys rename slots",
                   named)
                ck(len({str(kv[k]) for k in named}) == len(named),
                   "profile multi: the named slots point at different files",
                   {k: kv[k] for k in named})
            else:
                ck(True, "profile multi: no LUTNAME -- the eight default names are used")
                ck(True, "profile multi: the card's files must be NOVALUT.BIN / NOVALU0..6.BIN")
    print("check_cfg_navv33: %d checks, %d failed" % (len(PASSES), len(FAILS)))
    if FAILS:
        for w, d in FAILS:
            print("  FAILED:", w, d)
        print("FAIL")
        return 1
    print("PASS -- %s is a valid navv33 card%s" % (p.name,
                                                   " (%s)" % a.profile if a.profile else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
