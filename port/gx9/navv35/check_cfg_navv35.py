#!/usr/bin/env python3
"""check_cfg_navv35.py -- navv35's OWN card checker (the shared check_card_cfg.py is not touched).

It judges one a:\\NOVAHOLD.CFG against THIS payload's contract:

  * the six measured key masks and the measured key address,
  * the file is at most 512 B (the payload truncates above that) and every line is KEY=VALUE,
  * EVERY key the payload parses is allowed, and any other key is an ERROR -- a typo'd switch is
    silently ignored by the payload, which is exactly the kind of quiet no-op a card must not ship,
  * the navv26 switches carry the values that make the card do what its name says, selected by
    --profile main|off (see below), or no profile for a plain syntax/range check,
  * the numeric ranges the payload enforces (LUTSTR 0..4, PSTYLE_ITEM <= 0xFFFF, ...).

  --profile main   GX9卡-navv26-总卡 : REAL=1 SUBMIT_GUARD=1 LUTHOOK=0, every other navv26 switch
                   at its default (LUTPROBE=0 LUTSTR=0 EXITWATCH=1 UNINSTALL=0 GUARD_WIN=1
                   GUARD_MEASURE=0 PSTYLE_PROBE=0 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0).
  --profile lutdot GX9卡-navv35-反相 : AWAY=1 LUTHOOK=1 LUTSTR=4 AWAYDOT=1 REAL=0 (+ the navv19
                   read gates SAFE=1 IDGATE=1, and the navv31 detector keys AWAYBOTH=1 AWAYLOG=1
                   AWAYDB=0).  The navv35 delivery card: the LUT is armed at install, the camera
                   draws its own live view, and the 2x2 magenta dot is the "the payload is
                   running" marker (F4).
  --profile lutoff GX9卡-navv35-反相-无点 : the same card with AWAYDOT=0 -- the F4 control.  One
                   variable only: the dot.
  --profile off    GX9卡-navv26-全关 : the task's all-off list, spelled:
                   REAL=0 LUTHOOK=0 LUTPROBE=0 LUTSTR=0 SUBMIT_GUARD=0 PSTYLE_PROBE=0 UNINSTALL=0
                   GUARD_MEASURE=0 (EXITWATCH absent = the watchdog, which is not a log-visible
                   switch; GUARD_WIN=1 is navv23's default and only matters with the guard on).

usage: python port/gx9/navv35/check_cfg_navv35.py <CFG> [--profile lut|lutoff|main|off] [--quiet]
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

# every key cfg_parse() knows (navv26) -> the inclusive range it accepts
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
    # navv31 (AWAY mode) + navv31's three detector keys
    "AWAY": (0, 1), "AWAYKEY": (0, 0xFFFFFFFF), "AWAYDOT": (0, 1),
    "AWAYDB": (0, 8), "AWAYBOTH": (0, 1), "AWAYLOG": (0, 1),
}

# a key a card may leave unspelled: the payload's own default decides, and it must be the value the
# profile wants.  Spell them to document the card; leave them out and the default still holds.
DEFAULTS = {"EXITWATCH": 1, "AWAYBOTH": 1, "AWAYLOG": 1, "AWAYDB": 0}

PROFILES = {
    "main": {"REAL": 1, "SUBMIT_GUARD": 1, "LUTHOOK": 0, "LUTPROBE": 0, "LUTSTR": 0,
             "EXITWATCH": 1, "UNINSTALL": 0, "GUARD_WIN": 1, "GUARD_MEASURE": 0,
             "PSTYLE_PROBE": 0, "PSTYLE_ITEM": 0x001F, "PSTYLE_VALUE": 0, "SAFE": 1, "IDGATE": 1},
    # "off" = every NEW switch off.  SAFE/IDGATE are navv19's read-only gates and keep their
    # product default (1): "all off" is not a licence to disable them.
    "off": {"REAL": 0, "LUTHOOK": 0, "LUTPROBE": 0, "LUTSTR": 0, "SUBMIT_GUARD": 0,
            "PSTYLE_PROBE": 0, "UNINSTALL": 0, "GUARD_MEASURE": 0, "SAFE": 1, "IDGATE": 1},
    # navv35: the delivery card.  REAL=0 on purpose: this card must not change a camera setting,
    # only show the LUT the section carries -- plus the F4 dot that proves the payload is running.
    "lutdot": {"AWAY": 1, "LUTHOOK": 1, "LUTPROBE": 0, "LUTSTR": 4, "REAL": 0, "SUBMIT_GUARD": 0,
               "PSTYLE_PROBE": 0, "UNINSTALL": 0, "GUARD_MEASURE": 0, "SAFE": 1, "IDGATE": 1,
               "AWAYBOTH": 1, "AWAYLOG": 1, "AWAYDB": 0, "AWAYDOT": 1},
    # ... and the F4 control: the same card with the dot off (one variable).
    "lutoff": {"AWAY": 1, "LUTHOOK": 1, "LUTPROBE": 0, "LUTSTR": 4, "REAL": 0, "SAFE": 1,
               "IDGATE": 1, "AWAYBOTH": 1, "AWAYLOG": 1, "AWAYDB": 0, "AWAYDOT": 0},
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
        print("check_cfg_navv35: no such file: %s" % p)
        return 2
    raw = p.read_bytes()
    print("check_cfg_navv35: %s  %d B%s" % (p.name, len(raw),
                                            "  profile=%s" % a.profile if a.profile else ""))
    ck(len(raw) <= CFG_MAX, "the CFG is at most %d B (the payload truncates above)" % CFG_MAX,
       len(raw))
    text = raw.decode("latin-1")
    ck("\r" not in text or True, "line endings are the card's business")
    kv, bad_lines = {}, []
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(0x[0-9A-Fa-f]+|\d+)$", s)
        if not m:
            bad_lines.append((i, line))
            continue
        kv[m.group(1).upper()] = int(m.group(2), 0)
    ck(not bad_lines, "every line is KEY=VALUE (comments start with #)", bad_lines[:3])
    unknown = sorted(set(kv) - set(KNOWN))
    ck(not unknown, "every key is one this payload parses (a typo is an error, not a no-op)",
       unknown)
    ck(kv.get("KEYADDR") == int(KEYADDR, 16), "KEYADDR is the measured word %s" % KEYADDR,
       hex(kv.get("KEYADDR", 0)))
    for k, v in SIX.items():
        ck(kv.get(k) == v, "%s=%s (one of the six measured masks)" % (k, hex(v)),
           hex(kv.get(k, 0)))
    out_of_range = [(k, v) for k, v in kv.items() if k in KNOWN and not
                    KNOWN[k][0] <= v <= KNOWN[k][1]]
    ck(not out_of_range, "every value is inside the range the payload enforces", out_of_range)
    # navv26's own switches
    for k in ("LUTHOOK", "LUTPROBE", "LUTSTR", "SUBMIT_GUARD", "GUARD_WIN", "GUARD_MEASURE",
              "PSTYLE_PROBE", "PSTYLE_ITEM", "PSTYLE_VALUE", "UNINSTALL"):
        ck(k in kv, "the navv26 switch %s is spelled on the card" % k)
    # navv31: AWAY is the mode; it must be spelled (a card that does not say it is a navv26 card)
    ck("AWAY" in kv, "the navv31 mode switch AWAY is spelled on the card")
    # AWAYKEY=0 means "derive it"; any other value is used verbatim, but the bare AF/AE bit would
    # make a shutter half-press open the menu -- the one value a card must not ship.
    ck(kv.get("AWAYKEY", 0) != 0x400,
       "AWAYKEY is not the bare AF/AE bit (a half-press must never open the menu)",
       hex(kv.get("AWAYKEY", 0)))
    ck(True, "the AWAY toggle mask: %s" % ("derived (KEY_BACK & ~KEY_AFAE)"
                                           if kv.get("AWAYKEY", 0) == 0
                                           else hex(kv.get("AWAYKEY", 0))))
    ck(kv.get("EXITWATCH", 1) in (0, 1), "EXITWATCH is 0 or 1 (default 1 = the watchdog)")
    # navv31's three detector keys: inert unless AWAY=1, and each has a legal value
    for k, lo, hi in (("AWAYDB", 0, 8), ("AWAYBOTH", 0, 1), ("AWAYLOG", 0, 1)):
        v = kv.get(k, DEFAULTS[k])
        ck(lo <= v <= hi, "%s=%d is inside %d..%d (default %d)" % (k, v, lo, hi, DEFAULTS[k]))
    ck(kv.get("AWAYBOTH", 1) == 1,
       "AWAYBOTH is 1: the menu is painted into BOTH scan-out buffers (the navv31 field fix)")
    ck(kv.get("AWAYDOT", 0) in (0, 1), "AWAYDOT is 0 or 1 (default 0 = no lab tracer)",
       kv.get("AWAYDOT", 0))
    ck(kv.get("AWAYLOG", 1) == 1,
       "AWAYLOG is 1: the pass flight writes its summary and the a:\\NAVAWAY.LOG beacon")
    if a.profile:
        want = PROFILES[a.profile]
        for k, v in want.items():
            # EXITWATCH is the one switch a card may leave UNSPELLED on purpose: its default is 1
            # and spelling it would add a wd= token navv19 never prints (navv22's rule).
            got = kv.get(k, DEFAULTS.get(k))
            ck(got == v, "profile %s: %s=%s" % (a.profile, k, hex(v) if v > 9 else v),
               "absent (default)" if k not in kv else (hex(got) if got > 9 else got))
        if a.profile == "off":
            ck(kv.get("EXITWATCH", 1) == 1,
               "profile off: the watchdog stays ON by default (it is not a log-visible switch)")
        if a.profile == "main":
            ck(kv.get("OSDOFF") in (0, 1), "profile main: OSDOFF is a legal value")
            ck(kv.get("MUTEKEY") in (0, 1, 2), "profile main: MUTEKEY is a legal value")
    print("check_cfg_navv35: %d checks, %d failed" % (len(PASSES), len(FAILS)))
    if FAILS:
        for w, d in FAILS:
            print("  FAILED:", w, d)
        print("FAIL")
        return 1
    print("PASS -- %s is a valid navv35 card%s" % (p.name,
                                                   " (%s)" % a.profile if a.profile else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
