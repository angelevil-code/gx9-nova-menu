#!/usr/bin/env python3
"""key_from_block -- turn one 1 KiB service-mode read into the GX9 content key.

When the camera arrives, the only thing we need from it is 12 bytes of proof:

    read 0x84750000 .. 0x84750400   (1 KiB, opcode 0x5C, read-only)
    key = block[0x284:0x294]        (linked offset 0x8d0284 of the program)
    sha256(key) == 527bb069f7940900d77f3878a71e9c8bc9a4ac39145a505a4b6fda83c331ac9b

This script does the second half: it takes the block file, finds the key at the
expected offset, checks the published fingerprint, and prints the hex.  It also
scans the block for that fingerprint so a slightly different offset cannot hide
the key.

Read-only by construction: it never touches USB, it only parses a file.

Usage:
    python port/gx9/key_from_block.py gx9_block_84750200.bin
    python port/gx9/key_from_block.py block.bin --offset 0x84 --json out.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys

KEY_SHA256 = "527bb069f7940900d77f3878a71e9c8bc9a4ac39145a505a4b6fda83c331ac9b"
KEY_OFFSET = 0x284         # 0x84750284 - 0x84750000 (1 KiB-aligned block)
BLOCK_ADDR = 0x84750000


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("block")
    p.add_argument("--offset", type=lambda x: int(x, 0), default=KEY_OFFSET)
    p.add_argument("--json")
    a = p.parse_args(argv)

    data = open(a.block, "rb").read()
    print(f"block   : {a.block}  {len(data)} bytes")
    if len(data) < a.offset + 16:
        print(f"FAIL: block shorter than offset {a.offset:#x} + 16", file=sys.stderr)
        return 2

    hits = []
    key = data[a.offset:a.offset + 16]
    if hashlib.sha256(key).hexdigest() == KEY_SHA256:
        hits.append((a.offset, key, "at expected offset"))

    # independent scan: the fingerprint must not depend on us guessing the offset
    for off in range(0, max(0, len(data) - 15)):
        if hashlib.sha256(data[off:off + 16]).hexdigest() == KEY_SHA256:
            if not hits or hits[0][0] != off:
                hits.append((off, data[off:off + 16], "found by fingerprint scan"))

    if not hits:
        print("FAIL: no 16-byte window in this block has the published GX9 key fingerprint")
        print("      -> wrong block address, wrong camera state, or a stale/failed read")
        return 1

    for off, k, how in hits:
        print(f"KEY     : {k.hex()}   (offset {off:#x}, {how})")
        print(f"sha256  : {hashlib.sha256(k).hexdigest()}  MATCH")
        print(f"position: service address {BLOCK_ADDR + off:#x}")

    if a.json:
        json.dump({"block": a.block, "block_addr": f"{BLOCK_ADDR:#x}",
                   "key_hex": hits[0][1].hex(), "offset": hits[0][0],
                   "key_sha256": KEY_SHA256, "ok": True},
                  open(a.json, "w", encoding="utf-8"), indent=1)
    print("\nNext: python kit/gx9info.py decrypt fw/GX9__V15.bin --key <hex above> --out out/gx9_dec")
    return 0


if __name__ == "__main__":
    sys.exit(main())
