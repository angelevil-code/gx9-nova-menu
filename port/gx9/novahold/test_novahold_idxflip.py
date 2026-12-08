#!/usr/bin/env python3
"""test_novahold_idxflip.py -- the freeze's core claim as a number in the card log.

    python port/gx9/novahold/test_novahold_idxflip.py

L1's acceptance criterion in `reports/L1-BENCH-CARD.md` is "idx_before == idx_after": the firmware
believes it swapped, but the scan-out index never moved.  Before this, the payload only logged the
last observed `idx=`, so a reader could not tell "it held" from "it moved and came back" -- and after a
power cycle there is no second chance to look.

`idxflips=` counts how many suppressed exchanges saw a front index different from the one latched on
the first call.  With the freeze working it is 0; if the freeze stops holding it is >0.

This test proves the counter is real in BOTH directions:
  1. a normal run                                 -> idxflips=0
  2. scribble a different index into the record    -> idxflips>0   (the counter is not decoration)
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
import test_novahold_unicorn as H            # noqa: E402


def kvint(log: bytes, key: str):
    want = key.encode() + b"="
    for ln in log.replace(b"\r", b"").split(b"\n"):
        for tok in ln.split(b" "):
            if tok.startswith(want):
                try:
                    return int(tok.split(b"=", 1)[1], 0)
                except ValueError:
                    return None
    return None


def run(payload, cfg):
    m = H.Machine(payload, cfg)
    m.entry()
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=os.path.join(ROOT, "out", "GX9LDR_NOVAHOLD_ZH.BIN"))
    a = ap.parse_args()
    payload = open(a.bin, "rb").read()
    fails = []

    def ck(ok, what, detail=""):
        print(("  [PASS] " if ok else "  [FAIL] ") + what + (("  (" + detail + ")") if detail else ""))
        if not ok:
            fails.append(what)

    cfg = b"FRAMES=6\nHOLD=0\nSETTLE=0\n"

    print("=== 1. freeze holding -> idxflips must be 0 ===")
    m = run(payload, cfg)
    ck(m.error is None, "entry ran without fault", m.error or "")
    idx0 = m.u16(H.REC + 0x0E)
    for _ in range(7):                      # 7 suppressed exchanges, then the 8th releases + logs
        m.wrapper()
    m.wrapper()
    log = m.log()
    n = kvint(log, "idxflips")
    filed = b"idxflips=" in log
    ck(filed, "the log carries the idxflips= field")
    ck(n == 0, "no suppressed exchange saw the index move", f"idxflips={n} (idx stayed {idx0})")
    ck(kvint(log, "suppressed") != 0, "and the payload really did suppress some exchanges",
       f"suppressed={kvint(log, 'suppressed')}")
    print("        " + " ".join(t.decode() for t in log.split()
                                if t.startswith((b"frames=", b"suppressed=", b"idx=", b"idxflips="))))

    print("\n=== 2. move the record's index under the payload -> idxflips must go up ===")
    m2 = run(payload, cfg)
    ck(m2.error is None, "control ran without fault", m2.error or "")
    before = m2.u16(H.REC + 0x0E)
    for _ in range(3):                      # let it latch and suppress normally
        m2.wrapper()
    # the firmware (or anything else) flips the index we froze on
    m2.uc.mem_write(H.REC + 0x0E, bytes([0x01 - (before & 1), 0x00]))
    for _ in range(6):                      # continue: every exchange now sees a different index
        m2.wrapper()
    log2 = m2.log()
    n2 = kvint(log2, "idxflips")
    ck(n2 is not None and n2 > 0, "the counter notices a moved index", f"idxflips={n2}")
    print("        " + " ".join(t.decode() for t in log2.split()
                                if t.startswith((b"frames=", b"suppressed=", b"idx=", b"idxflips="))))

    print()
    if fails:
        print(f"FAIL ({len(fails)})")
        for f in fails:
            print("  - " + f)
        return 1
    print("PASS -- idxflips= is 0 while the freeze holds and >0 when the index moves")
    return 0


if __name__ == "__main__":
    sys.exit(main())
