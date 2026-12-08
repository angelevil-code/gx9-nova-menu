#!/usr/bin/env python3
"""test_novanav_regression.py -- run novahold's three acceptance suites against the novanav binary
with the interaction layer switched OFF, and require them to pass unchanged.

Why this file exists
--------------------
novahold's suites build their own CFG (HOOK=1, FRAMES=..., ...) and know nothing about KEYADDR.
novanav's DEFAULT key word is the measured 0x062191A8, which the novahold harness does not map --
on the camera it is ordinary firmware RAM, in unicorn it is a hole.  An unmodified run would
therefore fault inside the key poll, which says nothing about the payload and everything about the
missing page of RAM.

This runner appends `KEYADDR=0` to every CFG the suites build, i.e. it runs them in the configuration
they are actually about: keys off.  That is the regression the deliverable promises -- "KEYADDR=0
behaves like novahold" -- asserted by novahold's OWN acceptance set (124 checks: pixels, band
hashes, suppression, release, probe, fail-closed ladder, RERENDER, INTACT, pass-through, cfg
fallback, pair order) plus the repair and idxflip suites.

Nothing under port/gx9/novahold/ is modified: the hook is one assignment to Machine.__init__ in THIS
process, and every suite file is executed read-only (runpy, and bytecode writing is disabled so the
import does not even drop a __pycache__ there).

usage: python port/gx9/novanav/test_novanav_regression.py [--bin out/GX9LDR_NOVANAV.BIN]
exit 0 = all three suites passed with keys off.
"""
from __future__ import annotations

import argparse
import runpy
import sys
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
NOVAHOLD = HERE.parent / "novahold"
SUITES = ("test_novahold_unicorn.py", "test_novahold_repair.py", "test_novahold_idxflip.py")

sys.path.insert(0, str(NOVAHOLD))
import test_novahold_unicorn as H                                   # noqa: E402

_orig_init = H.Machine.__init__


def _init_keys_off(self, payload, cfg, *a, **kw):
    """the only change: every scenario runs in the "keys off" configuration"""
    if cfg is None:
        cfg = b"KEYADDR=0\n"
    elif b"KEYADDR" not in cfg:
        cfg = cfg + b"KEYADDR=0\n"
    _orig_init(self, payload, cfg, *a, **kw)


H.Machine.__init__ = _init_keys_off


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NOVANAV.BIN"))
    args = ap.parse_args()
    payload = Path(args.bin).read_bytes()
    if payload[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)

    failed = 0
    for name in SUITES:
        path = NOVAHOLD / name
        if not path.exists():
            raise SystemExit(f"missing suite: {path}")
        print(f"\n===== {name} -- against {args.bin}, every CFG + KEYADDR=0 =====")
        sys.argv = [name, "--bin", args.bin]
        code = 1
        try:
            if name == "test_novahold_unicorn.py":
                # call the imported module's main(): running it as __main__ would define a SECOND
                # Machine class inside __main__ and the patch above would not reach it.
                code = H.main()
            else:
                # these two only use H.Machine (the patched class) from inside their own body
                runpy.run_path(str(path), run_name="__main__")
        except SystemExit as e:                                     # the suites end with sys.exit(main())
            code = e.code if isinstance(e.code, int) else 1
        if code != 0:
            failed += 1
            print(f"----- {name}: FAILED (exit {code})")

    if failed:
        print(f"\nREGRESSION FAILED: {failed}/{len(SUITES)} novahold suites did not pass")
        return 1
    print(f"\nREGRESSION PASS: all {len(SUITES)} novahold suites pass on {args.bin} with KEYADDR=0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
