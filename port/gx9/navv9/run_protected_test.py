#!/usr/bin/env python3
"""run_protected_test.py -- run one of navv4's READ-ONLY suites against the navv7 binary.

navv4/ is a protected input (build_navv7.sh's manifest): its suites are the independent oracle, so
navv7 must not edit or copy them.  Two of them are part of navv7's gate:

    ../navv4/test_navv4_osdoff.py    O0-O4  (OSD plane switch)
    ../navv4/test_navv4_hooksafe.py  H1-H7  (the P0 hook-recovery contract navv6 rebased onto)

Both call Machine.entry() directly; navv6's entry now verifies the GX9S trailer, and the shared
harness predates the trailer (it passes a zeroed loader_status).  Importing v6_harness first gives
every entry() the loader_status the flashed stub would have written -- see v6_harness.py.

usage: python port/gx9/navv7/run_protected_test.py <suite.py> [suite args...]
exit code = the suite's own.
"""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "navv6"))     # v6_harness lives with the parent (read-only)

import v6_harness                                    # noqa: E402,F401  (patches H.Machine first)

target = Path(sys.argv[1]).resolve()
# `python <script>` puts the script's directory on sys.path; runpy.run_path does not, and the
# navv4 suites import each other (test_navv4_hooksafe imports test_navv4_osdoff).
sys.path.insert(0, str(target.parent))
sys.argv = [str(target)] + sys.argv[2:]
runpy.run_path(str(target), run_name="__main__")
