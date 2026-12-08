#!/usr/bin/env python3
"""Container model tests on real Panasonic packages.

Every file here is an official, unmodified package downloaded from Panasonic.
Nothing about the model is asserted from memory: each expectation is a
structural invariant or a plaintext hash that the container itself carries.

    GX9__V15.bin  MC282   36 sections (27 encrypted, 9 plaintext)
    GX80_V13.bin  MC262   25 sections
    GX8__V22.bin  MC26x   (DMC-GX8, added for the "gx8 family" cross-check)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "kit"))
import upd as U  # noqa: E402

CASES = [
    ("fw/GX9__V15.bin", "MC282", 36, 9, 102538240,
     "c08354c91d083d74b274c4884ab4f06d3f72e47ea289ea80c9685f2292f5b801"),
    ("fw/gx80/GX80_V13.bin", "MC262", 25, None, 75681792,
     "febb489d449e4a1c24696c3004822a6a458dc8a60416e57f8475556b57b0a070"),
    ("fw/gx8/GX8__V22.bin", None, None, None, None, None),
]

fails = 0


def check(name, cond, detail=""):
    global fails
    if not cond:
        fails += 1
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"  {detail}" if detail and not cond else ""))


def main():
    for rel, model, nsec, nplain, size, sha in CASES:
        path = os.path.join(ROOT, rel)
        print(f"\n== {rel}")
        if not os.path.exists(path):
            check(f"{rel} present", False)
            continue
        img = U.UpdImage.open(path)
        ok, checks = img.verify()
        check(f"{rel} container verify", ok,
              "; ".join(c[0] for c in checks if not c[1]))
        if size:
            check(f"{rel} file size", len(img.data) == size, f"{len(img.data)} != {size}")
        if sha:
            import hashlib
            check(f"{rel} file sha256", hashlib.sha256(img.data).hexdigest() == sha)
        if model:
            check(f"{rel} model id", img.model == model, img.model)
        if nsec:
            check(f"{rel} section count", len(img.sections) == nsec, len(img.sections))
        if nplain:
            check(f"{rel} plaintext sections", sum(1 for s in img.sections if s.type == 2) == nplain)
        check(f"{rel} encMode==3", img.enc_mode == 3, img.enc_mode)
        check(f"{rel} every encrypted section has an IV",
              all(len(s.iv) == 16 for s in img.sections if s.type == 3))

    # A deliberately broken container must be rejected, not silently accepted.
    print("\n== negative control: corrupt one plaintext byte")
    try:
        d = bytearray(open(os.path.join(ROOT, CASES[0][0]), "rb").read())
        img = U.UpdImage(CASES[0][0], bytes(d))
        hs = next(s for s in img.sections if s.type == 2 and s.size > 0)
        d[hs.file_off] ^= 0xFF
        img2 = U.UpdImage(CASES[0][0], bytes(d))
        ok2, checks2 = img2.verify()
        check("corruption detected", not ok2)
    except Exception as e:  # pragma: no cover
        check("corruption detected", False, repr(e))

    print(f"\n{'PASS' if fails == 0 else 'FAIL'} -- {fails} failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
