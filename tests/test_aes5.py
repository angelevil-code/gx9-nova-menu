#!/usr/bin/env python3
"""Cipher tests.

The decisive test is on real Panasonic firmware: with the *published* GM5 and
GM1 keys, every encrypted section of the official packages must decrypt to
plaintext whose SHA-256 equals the digest stored in the container directory.
That is an absolute oracle -- there is no way to pass it by accident.
"""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "kit"))
import aes5  # noqa: E402
import upd as U  # noqa: E402

fails = 0


def check(name, cond, detail=""):
    global fails
    if not cond:
        fails += 1
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"  {detail}" if detail else ""))


def real_firmware(label, path, key_hex, expect_sections):
    print(f"\n== {label}: {os.path.basename(path)}")
    if not os.path.exists(path):
        check(f"{label} present", False, path)
        return
    img = U.UpdImage.open(path)
    key = bytes.fromhex(key_hex)
    n = 0
    for sec in img.sections:
        if sec.size == 0 or not sec.encrypted:
            continue
        try:
            pt = img.decrypt_section(sec, key)
        except U.UpdError as e:
            check(f"{label} {sec.name}", False, str(e))
            continue
        check(f"{label} {sec.name}", hashlib.sha256(pt).digest() == sec.sha256)
        n += 1
    check(f"{label} section count", n == expect_sections, f"{n} != {expect_sections}")


def main():
    print("== FIPS-197 + code path cross-check")
    check("aes5.selftest", aes5.selftest(verbose=False))

    print("\n== wrong key must be rejected, not silently accepted")
    img = U.UpdImage.open(os.path.join(ROOT, "fw/GX9__V15.bin"))
    sec = next(s for s in img.sections if s.encrypted and s.size >= 4096)
    try:
        img.decrypt_section(sec, bytes(16))
        check("zero key rejected on GX9", False)
    except U.UpdError:
        check("zero key rejected on GX9", True)

    gm5 = os.environ.get("GM5_BIN", os.path.normpath(os.path.join(
        ROOT, "..", "nova-work", "gm5", "GM5__V11.bin")))
    gm1 = os.environ.get("GM1_BIN", os.path.normpath(os.path.join(
        ROOT, "..", "nova-work", "gm1", "GM1__V11.bin")))
    # GX80's content key is published in NOVA's own installer
    # (repo/installer/gx80inst/rebuild.py:19) -- so the source side of the port
    # needs no camera at all.
    real_firmware("GX80-V13", os.path.join(ROOT, "fw/gx80/GX80_V13.bin"),
                  "83fb5ef0c369cfa8961284c73fc82090", 21)
    real_firmware("GM5", gm5, "f630c6cfad87f78031327ba55193fa4c", 8)
    real_firmware("GM1", gm1, "350481b566d22d5b89dc46775e644622", 6)

    print(f"\n{'PASS' if fails == 0 else 'FAIL'} -- {fails} failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
