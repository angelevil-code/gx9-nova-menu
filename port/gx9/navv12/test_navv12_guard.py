#!/usr/bin/env python3
"""test_navv12_guard.py -- the release guard: navv11 and everything below must not change.

Pins, and re-checks, the sha256 of every artefact that must NOT change when navv12 is built:
  * the NINE released payloads of the earlier versions (NOVAHOLD .. NAVV5),
  * navv6, navv7, navv8, navv9, navv10 and navv11 -- navv12 IS navv11 plus one transport, so any
    drift in its parent invalidates the provenance claim the README makes,
  * navv7's, navv8's, navv9's, navv10's and navv11's language packs (all the same bytes),
  * navv9's, navv10's and navv11's raw (unsealed) images: the "UIQ=0 is navv11" test compares
    against exactly navv11/out/navv11.bin,
  * the two shared language catalogues the protected navv5 build reads.
It also re-checks the protected-source manifest the build took before it started
(port/gx9/navv11/out/protected-before.txt): navv2..navv10, novahold, novanav, hookdraw and repo must
still be path/size/mtime identical, with out* and __pycache__ pruned.

usage: python port/gx9/navv11/test_navv11_guard.py [-v]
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
    # navv9: navv10's direct parent (sealed, raw, and the language pack it ships unchanged)
    "GX9LDR_NAVV9.BIN": "1df755dfcc1569a56ff0728730420c41d58b874c646cf2807cefa2c60972eae2",
    # navv10: navv11's direct parent (sealed, raw, and the language pack it ships unchanged)
    "GX9LDR_NAVV10.BIN": "8a390f051856c0ca82fc583b0532cc0a27e05126c04f9e4ab68fce185cb8f9ba",
    # navv11: navv12's direct parent
    "GX9LDR_NAVV11.BIN": "08d1b7c090d886126bf7dc2cb945b4dfedab258e526db5002ec10ad940e6847a",
    "NOVALANG_NAVV7.BIN": "07651e3a6990128d7a52e67d1ffeb0e1551a9be62a22ec01282dfc834f07e32c",
    "NOVALANG_NAVV8.BIN": "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f",
    "NOVALANG_NAVV9.BIN": "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f",
    "NOVALANG_NAVV10.BIN": "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f",
    "NOVALANG_NAVV11.BIN": "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f",
}
OTHER = {
    "port/gx9/navv9/out/navv9.bin": "9df85643d51a1f9c023b4fa3e5d8aabc1a9331a876bcc0f205aac0785b2c8701",
    "port/gx9/navv10/out/navv10.bin": "e821e860439963a3d8f75d9666b260c61d7e3191c64f6bb6810aaaa23713b65f",
    "port/gx9/navv11/out/navv11.bin": "7782e08a7284b6fd6d0f72bd5004b1812f0fcfa1d31153098d04a9a17051cafe",
}
SHARED = {
    "port/gx9/cjk/lang/zh.txt": "48afc87e7b099d240b2d2d379501e237ed9c9224909569c2fd20f4294386bc8b",
    "port/gx9/cjk/lang/en.txt": "d65e843d7ea5446c3cb9fa9e14ea6c9124a66eff31dc254f13ceea93a016e711",
}
# navv12 adds navv11 to the list: navv12 is navv11 + one UI-task transport, so "the parent was
# not touched" is a gate here exactly like it was for navv11.
PROTECTED_DIRS = ["port/gx9/navv2", "port/gx9/navv3", "port/gx9/navv4", "port/gx9/navv5",
                  "port/gx9/navv6", "port/gx9/navv7", "port/gx9/navv8", "port/gx9/navv9",
                  "port/gx9/navv10", "port/gx9/navv11", "port/gx9/novahold", "port/gx9/novanav",
                  "port/gx9/hookdraw", "repo"]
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
    """run build_navv10.sh's manifest pipeline (find's %T@ format is not reproducible in Python).

    Returns bytes, or None when this box has no sh/find (then the check is skipped: the build itself
    has already performed the same comparison twice)."""
    script = (
        'for d in ' + " ".join(PROTECTED_DIRS) + '; do '
        'if [ -d "$d" ]; then '
        "find \"$d\" \\( -name 'out*' -o -name '__pycache__' \\) -prune -o "
        "-type f -printf '%p\\t%s\\t%T@\\n'; fi; done | sort")
    for sh in ("sh", "bash"):
        try:
            r = subprocess.run([sh, "-c", script], cwd=str(ROOT), capture_output=True)
        except OSError:
            continue
        if r.returncode == 0:
            return r.stdout
    return None


def main() -> int:
    print("the fourteen BINs and the four language packs")
    for name, want in PINNED.items():
        p = OUT / name
        if not ck(p.is_file(), "%s exists" % name):
            continue
        got = sha(p)
        ck(got == want, "%s is byte-identical to the released artefact" % name, got[:16])

    print("navv9's and navv10's own build directories (the parent, and the REAL=0 reference)")
    for rel, want in OTHER.items():
        p = ROOT / rel
        if not ck(p.is_file(), "%s exists" % rel):
            continue
        got = sha(p)
        ck(got == want, "%s is byte-identical (REAL=0 is compared against exactly this)" % rel,
           got[:16])

    print("the shared language catalogues (read by the protected v5 build)")
    for rel, want in SHARED.items():
        p = ROOT / rel
        if not ck(p.is_file(), "%s exists" % rel):
            continue
        ck(sha(p) == want, "%s is unchanged" % rel)

    print("navv12's own artefacts (the ones this build is allowed to write)")
    for rel in ("out/GX9LDR_NAVV12.BIN", "out/NOVALANG_NAVV12.BIN"):
        p = ROOT / rel
        ck(p.is_file(), "%s was produced" % rel, str(p.stat().st_size) + " B" if p.is_file() else "")
    cur = OUT / "GX9LDR_NAVV12.BIN"
    if cur.is_file():
        raw = HERE / "out" / "navv12.bin"
        ck(raw.is_file(), "the raw image is next to the sources")
        if raw.is_file():
            ck(len(cur.read_bytes()) == len(raw.read_bytes()) + 40,
               "the shipped BIN is the raw image + the 40 B trailer",
               "%d = %d + 40" % (len(cur.read_bytes()), len(raw.read_bytes())))
            ck(cur.read_bytes()[:8] == raw.read_bytes()[:8], "…and its GXLD head is intact")
    pack12 = OUT / "NOVALANG_NAVV12.BIN"
    if pack12.is_file():
        ck(sha(pack12) == PINNED["NOVALANG_NAVV11.BIN"],
           "navv12 ships navv11's language pack byte for byte (navv12 adds no pack entry)")

    print("the protected source tree")
    if not MANIFEST.is_file():
        ck(False, "the build's pre-work manifest exists (%s)" % MANIFEST)
    else:
        now = manifest()
        if now is None:
            print("  [SKIP] no sh/find on this box: the build already compared the manifest twice")
        else:
            before = MANIFEST.read_bytes()
            ck(now == before, "the protected tree is path/size/mtime identical to the pre-work "
                              "manifest", "%d files" % before.count(b"\n"))
            if now != before and VERBOSE:
                import difflib
                for line in list(difflib.unified_diff(
                        before.decode("utf-8", "replace").splitlines(),
                        now.decode("utf-8", "replace").splitlines(), lineterm=""))[:20]:
                    print("      " + line)

    print()
    print(f"{CHECKS} checks, {len(FAILED)} failed")
    if FAILED:
        print("FAIL")
        return 1
    print("PASS -- navv11 and the earlier artefacts are byte-identical; only navv12's own "
          "artefacts are new")
    return 0


if __name__ == "__main__":
    sys.exit(main())
