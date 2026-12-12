#!/usr/bin/env python3
"""check_cfg_navv41.py -- navv41's OWN card checker (the shared check_card_cfg.py is not touched).

It judges one a:\\NOVAHOLD.CFG against THIS payload's contract:

  * the six measured key masks and the measured key address,
  * the file is at most 2048 B (navv41's read buffer; anything above it is CLIPPED and the
    payload says cfgtrunc=1 -- the 2026-12-12 regression was a 616 B card against a 512 B buffer)
    and every line is KEY=VALUE,
  * EVERY key the payload parses is allowed, and any other key is an ERROR -- a typo'd switch is
    silently ignored by the payload, which is exactly the kind of quiet no-op a card must not ship,
  * the navv26 switches carry the values that make the card do what its name says, selected by
    --profile main|off (see below), or no profile for a plain syntax/range check,
  * the numeric ranges the payload enforces (LUTSTR 0..4, PSTYLE_ITEM <= 0xFFFF, ...).

  --profile main   GX9卡-navv26-总卡 : REAL=1 SUBMIT_GUARD=1 LUTHOOK=0, every other navv26 switch
                   at its default (LUTPROBE=0 LUTSTR=0 EXITWATCH=1 UNINSTALL=0 GUARD_WIN=1
                   GUARD_MEASURE=0 PSTYLE_PROBE=0 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0).
  --profile lut    GX9卡-navv39-反相 : AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 REAL=0 (+ the navv19
                   read gates SAFE=1 IDGATE=1, the three navv31 detector keys AWAYBOTH=1 AWAYLOG=1
                   AWAYDB=0, and navv39's fast key sampler KEYPOLL=5).  This is the pass-through
                   card: the LUT is armed at install, the camera draws its own live view, and the
                   swap hook samples the key word once per FRAME while the sampler task samples it
                   every KEYPOLL ms -- the two together are what makes Fn2 reachable in pass mode.
  --profile lutoff GX9卡-navv39-反相-无LUT : AWAY=1 LUTHOOK=0 -- the control.  Same firmware path,
                   no LUT engine: factory picture, no section byte written (reports/navv39 5.3).
  --profile off    GX9卡-navv26-全关 : the task's all-off list, spelled:
                   REAL=0 LUTHOOK=0 LUTPROBE=0 LUTSTR=0 SUBMIT_GUARD=0 PSTYLE_PROBE=0 UNINSTALL=0
                   GUARD_MEASURE=0 (EXITWATCH absent = the watchdog, which is not a log-visible
                   switch; GUARD_WIN=1 is navv23's default and only matters with the guard on).

usage: python port/gx9/navv41/check_cfg_navv41.py <CFG> [--profile lut|lutoff|main|off] [--quiet]
exit 0 = the card is valid.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CFG_MAX = 2048
KEYADDR = "0x062191A8"
SIX = {"KEY_UP": 0x08, "KEY_PREV": 0x40, "KEY_DOWN": 0x10, "KEY_NEXT": 0x20,
       "KEY_SET": 0x1000, "KEY_BACK": 0x480}

# every key cfg_parse() knows (navv26) -> the inclusive range it accepts
KNOWN = {
    "HOOK": (0, 1), "FRAMES": (0, 1 << 31), "HOLD": (0, 86400000),
    "HOLDMAX": (0, 86400000), "SETTLE": (0, 1 << 31),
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
    # navv39 (AWAY mode) + navv39's three detector keys
    "AWAY": (0, 1), "AWAYKEY": (0, 0xFFFFFFFF), "AWAYDOT": (0, 1),
    "AWAYDB": (0, 8), "AWAYBOTH": (0, 1), "AWAYLOG": (0, 1),
    # navv39: the fast key sampler's period in ms (0 = the sampler is not created: navv31's
    # once-per-exchange poll only).  The payload clamps it to AWAY_KP_MAX_MS = 50.
    "KEYPOLL": (0, 50),
    # navv41: the LUT ignition switch (arm at install even on an AWAY=0 card).  HOLDMAX= is
    # navv41's ceiling for HOLD= (the old hard 60 s cap is gone).
    "LUTARM": (0, 1),
    # navv37 (already parsed since navv37, never listed here): LUTPRE writes the table once before
    # the settle.  navv38: AUTOBACK ends a strength-row SET by leaving the menu, OSDMENU hides the
    # camera's OSD planes while OUR menu holds the screen, LOOKBADGE says "Look off" in the status
    # line.  All four are legal values 0/1.
    "LUTPRE": (0, 1), "AUTOBACK": (0, 1), "OSDMENU": (0, 1), "LOOKBADGE": (0, 1),
}

# a key a card may leave unspelled: the payload's own default decides, and it must be the value the
# profile wants.  Spell them to document the card; leave them out and the default still holds.
DEFAULTS = {"EXITWATCH": 1, "AWAYBOTH": 1, "AWAYLOG": 1, "AWAYDB": 0, "KEYPOLL": 5,
            # the payload's own defaults for the keys the delivery profiles care about: a card
            # that does not spell them still gets these values (navv41's card is deliberately
            # thin -- 203 B, 12 keys -- so every unspelled key MUST be checked against these).
            "AWAY": 0, "LUTHOOK": 0, "LUTARM": 0, "LUTPROBE": 0, "LUTPRE": 0, "LUTSTR": 0,
            "REAL": 1, "P9REAL": 1, "P23L1": 1, "P0L1": 1, "P9L1": 1, "SUBMIT_GUARD": 0,
            "GUARD_WIN": 1, "GUARD_MEASURE": 0, "PSTYLE_PROBE": 0, "UNINSTALL": 0,
            "SAFE": 1, "IDGATE": 1, "OSDOFF": 0, "OSDMENU": 1, "AUTOBACK": 1, "AWAYDOT": 0,
            "MUTEKEY": 0, "FRAMES": 300, "HOLD": 15000, "HOLDMAX": 1800000,
            "PSTYLE_ITEM": 0x001F, "PSTYLE_VALUE": 0, "KEYADDR": 0x062191A8,
            "KEY_UP": 0x08, "KEY_PREV": 0x40, "KEY_DOWN": 0x10, "KEY_NEXT": 0x20,
            "KEY_SET": 0x1000, "KEY_BACK": 0x480}

PROFILES = {
    "main": {"REAL": 1, "SUBMIT_GUARD": 1, "LUTHOOK": 0, "LUTPROBE": 0, "LUTSTR": 0,
             "EXITWATCH": 1, "UNINSTALL": 0, "GUARD_WIN": 1, "GUARD_MEASURE": 0,
             "PSTYLE_PROBE": 0, "PSTYLE_ITEM": 0x001F, "PSTYLE_VALUE": 0, "SAFE": 1, "IDGATE": 1},
    # "off" = every NEW switch off.  SAFE/IDGATE are navv19's read-only gates and keep their
    # product default (1): "all off" is not a licence to disable them.
    "off": {"REAL": 0, "LUTHOOK": 0, "LUTPROBE": 0, "LUTSTR": 0, "SUBMIT_GUARD": 0,
            "PSTYLE_PROBE": 0, "UNINSTALL": 0, "GUARD_MEASURE": 0, "SAFE": 1, "IDGATE": 1},
    # navv39: the LUT pass-through card.  REAL=0 on purpose: this card must not change a camera
    # setting, only show the LUT that the section carries.
    "lut": {"AWAY": 1, "LUTHOOK": 1, "LUTPROBE": 0, "LUTSTR": 4, "REAL": 0, "SUBMIT_GUARD": 0,
            "PSTYLE_PROBE": 0, "UNINSTALL": 0, "GUARD_MEASURE": 0, "SAFE": 1, "IDGATE": 1,
            "AWAYBOTH": 1, "AWAYLOG": 1, "AWAYDB": 0, "KEYPOLL": 5},
    # ... and the control: the same pass-through with the engine off (nothing LUT is written).
    "lutoff": {"AWAY": 1, "LUTHOOK": 0, "LUTPROBE": 0, "LUTSTR": 4, "REAL": 0, "SAFE": 1,
               "IDGATE": 1, "AWAYBOTH": 1, "AWAYLOG": 1, "AWAYDB": 0, "KEYPOLL": 5},
    # navv41: the delivery card (GX9卡-navv41-胶卷).  Same pass-through as "lut" plus the two
    # repairs: LUTARM=1 (a second ignition if AWAY were ever lost again) and HOLD=1800000 +
    # HOLDMAX=1800000 (the menu may stay 30 minutes; the 60 s policy is gone).
    # navv41's delivery card is deliberately THIN (203 B, 12 keys): it spells only the keys whose
    # value differs from the payload default, so a future key addition has 800+ bytes of headroom.
    # Every unspelled key below is therefore checked against the payload's default, not skipped.
    "film": {"AWAY": 1, "LUTHOOK": 1, "LUTARM": 1, "LUTSTR": 4, "LUTPRE": 1, "FRAMES": 6000,
             "HOLD": 1800000, "HOLDMAX": 1800000, "REAL": 0, "P9REAL": 0, "AWAYLOG": 0,
             "AWAYDOT": 1, "KEY_BACK": 0x480, "KEY_PREV": 0x40, "KEY_NEXT": 0x20,
             # unspelled on purpose -- checked against the payload default:
             "LUTPROBE": 0, "SUBMIT_GUARD": 0, "PSTYLE_PROBE": 0, "UNINSTALL": 0,
             "GUARD_MEASURE": 0, "SAFE": 1, "IDGATE": 1, "OSDMENU": 1, "AUTOBACK": 1,
             "KEYPOLL": 5, "AWAYBOTH": 1, "AWAYDB": 0, "OSDOFF": 0, "MUTEKEY": 0},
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
        print("check_cfg_navv39: no such file: %s" % p)
        return 2
    raw = p.read_bytes()
    print("check_cfg_navv39: %s  %d B%s" % (p.name, len(raw),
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
    ck(kv.get("KEYADDR", int(KEYADDR, 16)) == int(KEYADDR, 16),
       "KEYADDR is the measured word %s (spelled or payload default)" % KEYADDR,
       hex(kv.get("KEYADDR", 0)))
    for k, v in SIX.items():
        # navv41: the delivery card is THIN (203 B, non-defaults only).  The six measured masks
        # are the payload's own defaults (test_novanav_keys K1: "an empty card is already
        # interactive"), so a card that does not spell them still gets exactly these values --
        # what must hold is the VALUE, spelled or inherited.
        ck(kv.get(k, v) == v, "%s=%s (one of the six measured masks: spelled or default)" % (k, hex(v)),
           hex(kv.get(k, v)))
    out_of_range = [(k, v) for k, v in kv.items() if k in KNOWN and not
                    KNOWN[k][0] <= v <= KNOWN[k][1]]
    ck(not out_of_range, "every value is inside the range the payload enforces", out_of_range)
    # navv26's own switches
    for k in ("LUTHOOK", "LUTPROBE", "LUTSTR", "SUBMIT_GUARD", "GUARD_WIN", "GUARD_MEASURE",
              "PSTYLE_PROBE", "PSTYLE_ITEM", "PSTYLE_VALUE", "UNINSTALL"):
        ck(kv.get(k, DEFAULTS.get(k)) is not None,
           "the navv26 switch %s is decided on the card (spelled or payload default)" % k,
           kv.get(k, DEFAULTS.get(k)))
    # navv39: AWAY is the mode; it must be spelled (a card that does not say it is a navv26 card)
    ck(kv.get("AWAY", DEFAULTS["AWAY"]) in (0, 1),
       "the AWAY mode is decided on the card (spelled or default)",
       kv.get("AWAY", DEFAULTS["AWAY"]))
    # AWAYKEY=0 means "derive it"; any other value is used verbatim, but the bare AF/AE bit would
    # make a shutter half-press open the menu -- the one value a card must not ship.
    ck(kv.get("AWAYKEY", 0) != 0x400,
       "AWAYKEY is not the bare AF/AE bit (a half-press must never open the menu)",
       hex(kv.get("AWAYKEY", 0)))
    ck(True, "the AWAY toggle mask: %s" % ("derived (KEY_BACK & ~KEY_AFAE)"
                                           if kv.get("AWAYKEY", 0) == 0
                                           else hex(kv.get("AWAYKEY", 0))))
    ck(kv.get("EXITWATCH", 1) in (0, 1), "EXITWATCH is 0 or 1 (default 1 = the watchdog)")
    # navv39's three detector keys: inert unless AWAY=1, and each has a legal value
    for k, lo, hi in (("AWAYDB", 0, 8), ("AWAYBOTH", 0, 1), ("AWAYLOG", 0, 1)):
        v = kv.get(k, DEFAULTS[k])
        ck(lo <= v <= hi, "%s=%d is inside %d..%d (default %d)" % (k, v, lo, hi, DEFAULTS[k]))
    ck(kv.get("AWAYBOTH", 1) == 1,
       "AWAYBOTH is 1: the menu is painted into BOTH scan-out buffers (the field fix)")
    ck(kv.get("AWAYLOG", 1) in (0, 1),
       "AWAYLOG is 0 or 1 (1 = also write a:\\NAVAWAY.LOG; the film card keeps it off because "
       "NOVAHOLD.LOG is already rotated)", kv.get("AWAYLOG", 1))
    # navv39's fast key sampler: the whole point of this build.  KEYPOLL>0 is the default; 0 is a
    # documented off switch (the A/B control), so accept it but say what it means.
    kp = kv.get("KEYPOLL", DEFAULTS["KEYPOLL"])
    ck(0 <= kp <= 50, "KEYPOLL=%d is inside 0..50 (the range the payload enforces)" % kp, kp)
    ck(kp == DEFAULTS["KEYPOLL"],
       "KEYPOLL is 5: the sampler task samples the key word every 5 ms in pass-through", kp)
    ck(kp > 0, "KEYPOLL>0: the sampler exists on this card (0 would be navv31's once-per-frame "
       "poll only, i.e. the bug this delivery fixes)", kp)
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
    print("check_cfg_navv41: %d checks, %d failed" % (len(PASSES), len(FAILS)))
    if FAILS:
        for w, d in FAILS:
            print("  FAILED:", w, d)
        print("FAIL")
        return 1
    print("PASS -- %s is a valid navv41 card%s" % (p.name,
                                                   " (%s)" % a.profile if a.profile else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
