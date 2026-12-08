#!/usr/bin/env python3
"""test_hookdraw_slotclean.py -- the cross-flight state bug found on hardware, pinned down.

    python port/gx9/hookdraw/test_hookdraw_slotclean.py

What hardware showed (2026-12-06, second flight)
------------------------------------------------
Flight 1 (L1) installed the stub into the 104 B of loader-slot padding at 0x03E9F098 and ran fine.
Flight 2 (L2-solid) was REFUSED before doing anything: `when=install verdict=REFUSE why=0x00000022`
(WHY_SLOT).  The camera's power-off does NOT clear that RAM, so the bytes we wrote were still there and
the install check ("padding must still be 0xFF") failed.  Without a fix, every flight after the first
one fails closed, and the only way out is a re-flash.

The fix
-------
Clean the leftover on the NEXT install, and only when the padding is byte-identical to our own stub
blob.  Never wipe on release: the hook is executing *through* those bytes (the funnel branches to the
stub, the stub calls hook_swap, and the stub's own return path runs the rest of it) -- wiping inside
unhook() pulled the floor out from under the running hook and broke 4 unicorn checks.

This test proves the three cases
--------------------------------
  1. virgin padding          -> installs, cleaned=0
  2. our own leftover stub   -> installs, cleaned=1     (the hardware bug, now self-healing)
  3. somebody else's bytes   -> REFUSE why=0x22         (fail-closed is preserved)
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(ROOT, "port", "gx9", "novahold"))     # the unicorn harness lives here
import test_novahold_unicorn as H            # noqa: E402

STUB_SLOT = 0x03E9F098
STUB_SLOT_LEN = 104
PAYLOAD_BASE = 0x00A13000


def flight_log(m) -> bytes:
    """The payload writes a:\\HOOKDRAW.LOG (two literal backslashes -- that is the constant the checker
    also asserts).  On the camera's FAT the separator repeats are normalised, so the file lands at the
    card root; the harness keys the emulated FS on the exact string, so look up whichever key ends in
    HOOKDRAW.LOG instead of assuming one spelling."""
    for k, v in m.files.items():
        if k.upper().endswith(b"HOOKDRAW.LOG"):
            return bytes(v)
    return b""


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


def kvraw(log: bytes, key: str):
    want = key.encode() + b"="
    for ln in log.replace(b"\r", b"").split(b"\n"):
        for tok in ln.split(b" "):
            if tok.startswith(want):
                return tok.split(b"=", 1)[1]
    return None


def stub_blob(elf: str, payload: bytes):
    nm = subprocess.run([os.path.join(ROOT, "tools", "llvm", "bin", "llvm-nm.exe"), elf],
                        capture_output=True, text=True).stdout
    addrs = {}
    for line in nm.splitlines():
        p = line.split()
        if len(p) == 3 and p[2] in ("stub_h_blob", "stub_h_blob_end"):
            addrs[p[2]] = int(p[0], 16)
    lo, hi = addrs["stub_h_blob"], addrs["stub_h_blob_end"]
    return payload[lo - PAYLOAD_BASE:hi - PAYLOAD_BASE]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=os.path.join(ROOT, "out", "GX9LDR_DISPHOLD.BIN"))
    ap.add_argument("--elf", default=os.path.join(HERE, "out", "hookdraw.elf"))
    a = ap.parse_args()
    payload = open(a.bin, "rb").read()
    blob = stub_blob(a.elf, payload)
    cfg = b"DRAW=0\nFRAMES=8\nHOLD=0\nSETTLE=0\nPROBE=0\n"
    fails = []

    def ck(ok, what, detail=""):
        print(("  [PASS] " if ok else "  [FAIL] ") + what + (("  (" + detail + ")") if detail else ""))
        if not ok:
            fails.append(what)

    # The payload asks the firmware for "a:\\HOOKDRAW.CFG" (two literal backslashes -- the same
    # spelling check_hookdraw.py asserts).  The harness plants the single-backslash spelling, so the
    # payload would not find it and would silently run on defaults (cfg=0, FRAMES=600).  Plant it under
    # the exact key the payload uses.
    CFG_KEY = b"a:" + b"\\\\" + b"HOOKDRAW.CFG"

    def run(pad=None, drive=True):
        m = H.Machine(payload, cfg)
        m.files[CFG_KEY] = bytearray(cfg)
        if pad is not None:
            m.uc.mem_write(STUB_SLOT, pad)
        m.entry()
        if drive:
            # a HOOKED run writes its log at RELEASE (when=final), not at install, so drive past the
            # FRAMES budget to get the record we want to read
            for _ in range(10):
                m.wrapper()
        return m

    print(f"our stub blob: {len(blob)} B (padding is {STUB_SLOT_LEN} B)")
    ck(len(blob) < STUB_SLOT_LEN, "the stub fits in the padding")

    print("\n=== 1. virgin padding (all 0xFF) ===")
    m = run()
    v = kvraw(flight_log(m), "verdict")
    ck(v in (b"HOOKED", b"HOOKED-THEN-RELEASED"), "installs on a virgin slot", v.decode(errors="replace"))
    ck(kvint(flight_log(m), "cleaned") == 0, "nothing needed cleaning", f"cleaned={kvint(flight_log(m),'cleaned')}")

    print("\n=== 2. our own stub left over from a previous flight (the hardware case) ===")
    pad = blob + bytes([0xFF]) * (STUB_SLOT_LEN - len(blob))
    m2 = run(pad)
    v2 = kvraw(flight_log(m2), "verdict")
    ck(v2 in (b"HOOKED", b"HOOKED-THEN-RELEASED"), "installs anyway (self-healing)", v2.decode(errors="replace"))
    ck(kvint(flight_log(m2), "cleaned") == 1, "and reports cleaned=1", f"cleaned={kvint(flight_log(m2),'cleaned')}")
    after = bytes(m2.uc.mem_read(STUB_SLOT, STUB_SLOT_LEN))
    # The property that matters is not the exact byte layout left behind (the payload fills one
    # literal at install and restores the site on release), it is that the NEXT flight still works.
    # Seed a fresh machine with whatever the run left in the padding and check it installs again.
    print("        leftover in the padding:", "0xFF (clean)" if all(b == 0xFF for b in after)
          else f"{sum(1 for b in after if b != 0xFF)} non-0xFF bytes")
    m3b = H.Machine(payload, cfg)
    m3b.files[CFG_KEY] = bytearray(cfg)
    m3b.uc.mem_write(STUB_SLOT, after)
    m3b.entry()
    for _ in range(10):
        m3b.wrapper()
    v4 = kvraw(flight_log(m3b), "verdict")
    ck(v4 in (b"HOOKED", b"HOOKED-THEN-RELEASED"),
       "a SECOND flight on whatever the first left behind still installs",
       v4.decode(errors="replace") if v4 else "no verdict")
    ck(kvint(flight_log(m2), "frames") != 0, "and the hook really ran afterwards",
       f"frames={kvint(flight_log(m2),'frames')}")

    print("\n=== 3. foreign bytes in the padding must still refuse (fail-closed) ===")
    m3 = run(bytes([0x00]) * STUB_SLOT_LEN)
    v3 = kvraw(flight_log(m3), "verdict")
    why = kvint(flight_log(m3), "why")
    ck(v3 == b"REFUSE", "refuses foreign padding", v3.decode(errors="replace"))
    ck(why == 0x22, "with WHY_SLOT (0x22)", f"why=0x{why:02X}" if why is not None else "why=?")
    ck(kvint(flight_log(m3), "frames") == 0, "and never installs the hook",
       f"frames={kvint(flight_log(m3),'frames')}")

    print()
    if fails:
        print(f"FAIL ({len(fails)})")
        for f in fails:
            print("  - " + f)
        return 1
    print("PASS -- a leftover stub self-heals on the next install, foreign bytes still refuse")
    return 0


if __name__ == "__main__":
    sys.exit(main())
