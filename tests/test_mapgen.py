#!/usr/bin/env python3
"""Cross-image matcher test.

Uses two official, fully decryptable packages (GM1 and GM5, keys published by
open-camera-firmware) because they are the only pair for which the plaintext can
actually be checked.  The `armcode` sections are real ARM/Thumb-2 firmware and
they differ in 88 % of their bytes, so a matcher that "just hashes bytes" scores
zero on this test.

The matcher builds the map from the body-hash signal only; string references --
which it never saw -- are the independent oracle.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "kit"))
import mapgen  # noqa: E402
import upd  # noqa: E402

GM1 = os.environ.get("GM1_BIN", os.path.normpath(os.path.join(ROOT, "..", "nova-work", "gm1", "GM1__V11.bin")))
GM5 = os.environ.get("GM5_BIN", os.path.normpath(os.path.join(ROOT, "..", "nova-work", "gm5", "GM5__V11.bin")))
GM1_KEY = "350481b566d22d5b89dc46775e644622"
GM5_KEY = "f630c6cfad87f78031327ba55193fa4c"
BASE = 0x1760000            # armcode load address in both packages

fails = 0


def check(name, cond, detail=""):
    global fails
    if not cond:
        fails += 1
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"  {detail}" if detail else ""))


def main():
    for p in (GM1, GM5):
        if not os.path.exists(p):
            print(f"SKIP: {p} not present")
            return 0

    img1, img5 = upd.UpdImage.open(GM1), upd.UpdImage.open(GM5)
    a = img1.decrypt_section(img1.by_name("armcode"), bytes.fromhex(GM1_KEY))
    b = img5.decrypt_section(img5.by_name("armcode"), bytes.fromhex(GM5_KEY))
    check("GM1/GM5 plaintext recovered", len(a) == len(b) == 0x340000)

    fa, sa = mapgen.scan_functions(a, BASE)
    fb, sb = mapgen.scan_functions(b, BASE)
    check("function discovery", len(fa) > 5000 and len(fb) > 5000,
          f"{sa} / {sb}")

    res = mapgen.match(fa, fb, use_strings=False)
    check("hash matches found", len(res) > 5000, f"{len(res)} pairs")

    all_s = sorted({s for f in fa for s in f.strings})
    hold = set(all_s[len(all_s) // 2:])
    dst_of = {r["src"]: r["dst"] for r in res}
    dst_by = {f.start: f for f in fb}
    checked = agreed = 0
    for f in fa:
        if not (f.strings & hold) or f.start not in dst_of:
            continue
        d = dst_by.get(dst_of[f.start])
        if d is not None:
            checked += 1
            agreed += 1 if d.strings & hold else 0
    prec = agreed / checked if checked else 0.0
    check("independent string oracle sample", checked >= 20, f"{checked} functions")
    check("precision >= 0.90 (measured, documented)", prec >= 0.90, f"{prec:.3f}")
    if prec < 0.98:
        print(f"NOTE: precision {prec:.3f} is why the pipeline refuses to build from "
              f"'medium'/REFUSE rows and why the report requires a second evidence channel.")

    print(f"\n{'PASS' if fails == 0 else 'FAIL'} -- {fails} failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
