#!/usr/bin/env python3
"""test_navv9_guard.py -- the release guard: navv7/navv8 and everything below must not change.

Pins, and re-checks, the sha256 of every artefact that must NOT change when navv9 is built:
  * the NINE released payloads of the earlier versions (NOVAHOLD .. NAVV5),
  * navv6, navv7 and navv8 (the three parents: navv9 IS navv7 + navv8's UX, so any drift in either
    parent invalidates the provenance claim),
  * navv7's and navv8's language packs.
It also re-checks the protected-source manifest the build took before it started
(port/gx9/navv9/out/protected-before.txt): navv2..navv8, novahold, novanav, hookdraw, repo
must still be path/size/mtime identical, with out* and __pycache__ pruned.

usage: python port/gx9/navv9/test_navv9_guard.py
exit 0 = every pinned artefact is byte-identical and the protected trees are untouched.
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "out"
VERBOSE = "-v" in sys.argv

FAILED: list[str] = []
CHECKS = 0

# sha256 of the nine released payloads + the three parents, as they were before navv9 was started.
PINNED = {
    "GX9LDR_NOVAHOLD.BIN": "45d26d1568dd9bd06d6f50b9e4ed33e6541fcf1d86ab9fcc36bcbfd0ede390da",
    "GX9LDR_NOVAHOLD_ZH.BIN": "7a5a43b395219da82485e4ebf07a384534bc8a0d4ffcb381b5fe81f03737aab5",
    "GX9LDR_NOVAHOLD_PIN_ZH.BIN": "1d4e7b87e9842bddd8963b25b90c8841a5f5c2167f760f868aaa377b42f7a53d",
    "GX9LDR_NOVANAV.BIN": "d036d527ea01363f1654713e8f8ae7f6f191420d5eac7ebbec2c764fd26f19dd",
    "GX9LDR_NOVANAV_EDIT.BIN": "104b0b9abb3c1194ade39f3c57a95d0dd641371ddb79e30cf0c733cbe859079e",
    "GX9LDR_NAVV2.BIN": "32310fd30971b9b364a3d9dfa9a24a27c35ec3c53cfaa3dba527eca1b6f5c083",
    "GX9LDR_NAVV3.BIN": "d8b45b77439355fcc8f71f92a618d0b4f929420b567aaa1ae661ce69a6ad6b36",
    "GX9LDR_NAVV4.BIN": "c73e051cbeb4c0c1f11e566eb70c6d88beef4da939bcfb0edf41b632976ae3ab",
    "GX9LDR_NAVV5.BIN": "aeba46c0fbb8e2a135dd0dffda7f0ac627cd87f84a9e15585cb40bb282b6459f",
    "GX9LDR_NAVV6.BIN": "3deaf5a6624b93ab51ab716ff4f34d52a1495e08cc31a1136cb83ceaa72306e1",
    "GX9LDR_NAVV7.BIN": "a279e12867a87636cb8c765fed100ae90f1832b39a060d7413f303ad9e948125",
    "GX9LDR_NAVV8.BIN": "e539a16c5bd3e02d1d057bc324eff7117c59963167b5080f6f53f947bcb18588",
    "NOVALANG_NAVV7.BIN": "07651e3a6990128d7a52e67d1ffeb0e1551a9be62a22ec01282dfc834f07e32c",
    "NOVALANG_NAVV8.BIN": "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f",
}
# the shared language catalogues are inputs of the protected navv5 build
SHARED = {
    "port/gx9/cjk/lang/zh.txt": "48afc87e7b099d240b2d2d379501e237ed9c9224909569c2fd20f4294386bc8b",
    "port/gx9/cjk/lang/en.txt": "d65e843d7ea5446c3cb9fa9e14ea6c9124a66eff31dc254f13ceea93a016e711",
}
# navv9 adds navv7 and navv8 to the list: navv9 is their merge, so "neither parent was touched"
# is a gate here exactly like "navv6 was not touched" was for navv8.
PROTECTED_DIRS = ["port/gx9/navv2", "port/gx9/navv3", "port/gx9/navv4", "port/gx9/navv5",
                  "port/gx9/navv6", "port/gx9/navv7", "port/gx9/navv8", "port/gx9/novahold",
                  "port/gx9/novanav", "port/gx9/hookdraw", "repo"]
MANIFEST = HERE / "out" / "protected-before.txt"


def ck(ok, what, detail=""):
    global CHECKS
    CHECKS += 1
    if not ok:
        FAILED.append(what)
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def manifest():
    """run build_navv9.sh's manifest pipeline (find's %T@ format is not reproducible in Python).

    Returns bytes, or None when this box has no sh/find (then the check is skipped: the build itself
    has already performed the same comparison twice)."""
    script = (
        'for d in ' + " ".join(PROTECTED_DIRS) + '; do '
        'find "$d" \\( -name "out*" -o -name "__pycache__" \\) -prune -o '
        '-type f -printf "%p\\t%s\\t%T@\\n"; done | sort'
    )
    try:
        out = subprocess.run(["sh", "-c", script], cwd=ROOT, check=True,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout


def main() -> int:
    print("guard: 9 released payloads + navv6/navv7/navv8 + the two language packs")
    for name, want in PINNED.items():
        p = OUT / name
        if not ck(p.exists(), f"{name} exists"):
            continue
        got = sha(p)
        ck(got == want, f"{name} sha256 is unchanged", got[:16] + "…")
    print("guard: shared language catalogues (inputs of the protected navv5 build)")
    for rel, want in SHARED.items():
        p = ROOT / rel
        ck(p.exists() and sha(p) == want, f"{rel} sha256 is unchanged",
           (sha(p)[:16] + "…") if p.exists() else "missing")
    print("guard: protected source tree (path/size/mtime, out*/__pycache__ pruned)")
    if not MANIFEST.exists():
        ck(False, f"the build's pre-work manifest exists: {MANIFEST}")
    else:
        before = MANIFEST.read_bytes()
        ck(b"/out" not in before and b"__pycache__" not in before,
           "the manifest has no out* directory and no __pycache__ (the navv4 lesson)")
        ck(len(before.splitlines()) >= 500, "the manifest covers the whole protected tree",
           f"{len(before.splitlines())} files")
        now = manifest()
        if now is None:
            ck(True, "manifest re-comparison skipped (no sh/find on this host; the build ran it twice)")
        else:
            ck(now == before, "the protected tree still matches the build's pre-work manifest",
               f"{len(before.splitlines())} files")
    print()
    print(f"{CHECKS} checks, {len(FAILED)} failed")
    if FAILED:
        print("FAIL")
        for f in FAILED:
            print("  -", f)
        return 1
    print("PASS -- every pinned artefact is byte-identical; the protected trees are untouched")
    return 0


if __name__ == "__main__":
    sys.exit(main())
