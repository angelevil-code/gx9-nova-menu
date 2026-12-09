#!/usr/bin/env python3
"""test_navv4_novahold_regression.py -- novahold's three acceptance suites, KEYADDR=0, against THIS
binary -- with the ONE assertion that the 2026-12-09 P0 hook-safety fix deliberately supersedes.

Why a local runner next to the protected port/gx9/novanav/test_novanav_regression.py
----------------------------------------------------------------------------------
That runner (read-only input) is the project's "novahold's own suites pass unchanged" gate: it
imports novahold's three suites, appends KEYADDR=0 to every CFG, and requires the 124 checks to
pass.  One of those checks asserts, for the "front buffer is not pixels" REFUSE, that the 48-byte
trampoline slot at 0x03E9F098 is back to 0xFF.  Wiping it is exactly the P0-1 hazard the fix
removes: the firmware's cache helper only invalidates the CALLING core, so another core may still
hold the old B.W in its I-cache and would fault on 0xFF.  The new contract is "a REFUSE may leave
OUR executable trampoline, and a stale B.W into it is a pass-through".

So this runner reuses the protected runner's mechanism verbatim (import it: its module-level patch
is what appends KEYADDR=0 to every CFG), imports the same protected suites, and replaces exactly
that one scenario's slot assertion with the STRONGER new one: the slot must still be the payload's
assembled stub, its hook literal must point into the payload, and a stale entry through it must
pass through (real swap, no fault).  Every other check is the protected suite's own.

usage: python port/gx9/navv4/test_navv4_novahold_regression.py [--bin out/GX9LDR_NAVV4.BIN]
exit 0 = all three suites passed (with that one superseded assertion replaced).
"""
from __future__ import annotations

import argparse
import runpy
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
NOVANAV = HERE.parent / "novanav"
NOVAHOLD = HERE.parent / "novahold"
sys.path.insert(0, str(NOVANAV))
sys.path.insert(0, str(NOVAHOLD))

import test_novanav_regression as R          # noqa: E402  (patches Machine.__init__: KEYADDR=0)
H = R.H                                      # noqa: E402

STUB_SLOT = H.STUB_SLOT
STUB_LEN = H.STUB_LEN
FUNNEL = H.FUNNEL
PAYLOAD_BASE = H.PAYLOAD_BASE

_orig_s8 = H.s8_failclosed


def s8_new_contract(payload, name, why, **kw):
    if not kw.get("front_blank"):
        return _orig_s8(payload, name, why, **kw)

    print(f"S8 ({name}): must REFUSE, keep OUR executable trampoline (P0-1 supersedes 'wiped')")
    cfg = b"HOOK=1\nFRAMES=4\nHOLD=0\nSETTLE=0\nPROBE=0\nDRAW=1\n"
    m = H.Machine(payload, cfg, **kw)
    m.entry()
    H.ck(m.error is None, "entry finished without fault", m.error or "")
    log = m.log()
    H.ck(b"verdict=REFUSE" in log, "verdict=REFUSE", log[:60].decode("latin-1"))
    H.ck(H.kv(log, "why") == why, f"why={why}", str(H.kv(log, "why")))
    H.ck(m.site() == m.site_expect,
         "the funnel's bytes are exactly as found (not patched / restored)", hex(m.site()))
    H.ck(m.fb_after() == m.snap_fb, "no framebuffer byte written")
    H.ck(m.rd(STUB_SLOT, 4) == bytes.fromhex("2de90f50"),
         "the stub slot is NOT wiped: it still starts with the assembled stub",
         m.rd(STUB_SLOT, 4).hex())
    H.ck(m.rd(STUB_SLOT, STUB_LEN) != b"\xFF" * STUB_LEN,
         "the trampoline was not wiped to 0xFF (a stale B.W stays safe)")
    hook = m.u32(STUB_SLOT + 0x24)
    H.ck(hook & 1 == 1 and PAYLOAD_BASE <= (hook & ~1) < 0x00C40000,
         "the stub's hook literal is a Thumb pointer into this payload", hex(hook))
    # the new contract in one line: re-patch the funnel (what a stale I-cache would still execute)
    # and prove the leftover trampoline turns it into a pass-through, not a fault or a suppression.
    m.uc.mem_write(FUNNEL, H.enc_bw(FUNNEL, STUB_SLOT))
    egl0 = m.egl
    m.wrapper()
    H.ck(m.error is None, "a stale B.W into the leftover trampoline runs without fault", m.error or "")
    H.ck(m.egl == egl0 + 1, "the stale entry passes through (the funnel's real swap ran)",
         f"egl {egl0}->{m.egl}")
    return m


H.s8_failclosed = s8_new_contract


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NAVV4.BIN"))
    args = ap.parse_args()
    payload = Path(args.bin).read_bytes()
    if payload[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)

    failed = 0
    for name in R.SUITES:
        path = NOVAHOLD / name
        if not path.exists():
            raise SystemExit(f"missing suite: {path}")
        print(f"\n===== {name} -- against {args.bin}, every CFG + KEYADDR=0 =====")
        sys.argv = [name, "--bin", args.bin]
        code = 1
        try:
            if name == "test_novahold_unicorn.py":
                code = H.main()
            else:
                runpy.run_path(str(path), run_name="__main__")
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
        if code != 0:
            failed += 1
            print(f"----- {name}: FAILED (exit {code})")

    if failed:
        print(f"\nREGRESSION FAILED: {failed}/{len(R.SUITES)} novahold suites did not pass")
        return 1
    print(f"\nREGRESSION PASS: all {len(R.SUITES)} novahold suites pass on {args.bin} with KEYADDR=0"
          "\n  (one assertion superseded: the 0xFF wipe after the pixel-guard REFUSE -- see the\n"
          "   module docstring; the replacement asserts the leftover trampoline is executable and\n"
          "   that a stale B.W through it passes through)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
