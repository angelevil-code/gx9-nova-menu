#!/usr/bin/env python3
"""tag_lut.py -- stamp our mark into the top byte of a table's serial.

The 2948-byte card format puts the serial at offset 24..27 (little endian) and the
CRC at 28..31, and the CRC covers bytes 32..2948 only. So the serial's top byte sits
outside both the CRC and every value the firmware compares: the upload gate checks
byte0-2 and the two u16s at +4/+6, and ignores byte3. That makes byte3 a free,
non-functional field -- exactly what a signature needs.

We write 'G' (0x47) there, so any table that left this project can be identified by
looking at four bytes, and no card behaviour changes by a single pixel.

    python tools/tag_lut.py --check   private/loop5/NOVALU*.BIN
    python tools/tag_lut.py --apply   private/loop5/NOVALU*.BIN
"""

from __future__ import annotations

import argparse
import pathlib
import struct
import sys
import zlib

FILE_LEN = 2948
SERIAL_OFF = 24
CRC_OFF = 28
TAG = 0x47          # 'G'
MAGIC = b"NVLUTBIN"


def inspect(data: bytes) -> tuple[int, int, int]:
    """Return (serial, crc_stored, crc_computed)."""
    serial = struct.unpack_from("<I", data, SERIAL_OFF)[0]
    stored = struct.unpack_from("<I", data, CRC_OFF)[0]
    computed = zlib.crc32(data[32:FILE_LEN]) & 0xFFFFFFFF
    return serial, stored, computed


def tag(data: bytes) -> bytes:
    serial = struct.unpack_from("<I", data, SERIAL_OFF)[0]
    new = (serial & 0x00FFFFFF) | (TAG << 24)
    out = bytearray(data)
    struct.pack_into("<I", out, SERIAL_OFF, new)
    return bytes(out)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="report each file's tag, change nothing")
    g.add_argument("--apply", action="store_true", help="write the tag in place")
    ap.add_argument("files", nargs="+", help="NOVALUT.BIN files")
    args = ap.parse_args(argv)

    bad = 0
    for name in args.files:
        p = pathlib.Path(name)
        data = p.read_bytes()
        if len(data) != FILE_LEN or data[:8] != MAGIC:
            print(f"  {p.name:<20} NOT a card table ({len(data)} B, magic {data[:8]!r})")
            bad += 1
            continue
        serial, stored, computed = inspect(data)
        if stored != computed:
            print(f"  {p.name:<20} CRC MISMATCH {stored:08x} != {computed:08x} -- refused")
            bad += 1
            continue
        in_top = serial >> 24
        if args.check:
            mark = "tagged" if in_top == TAG else "untagged"
            print(f"  {p.name:<20} serial {serial:08X}  top {in_top:02X}  {mark}")
        else:
            if in_top == TAG:
                print(f"  {p.name:<20} serial {serial:08X}  already tagged")
                continue
            out = tag(data)
            p.write_bytes(out)
            after = struct.unpack_from("<I", out, SERIAL_OFF)[0]
            _, st2, cp2 = inspect(out)
            ok = (st2 == cp2)
            print(f"  {p.name:<20} {serial:08X} -> {after:08X}  crc {'ok' if ok else 'BROKEN'}")
            if not ok:
                bad += 1

    if bad:
        print(f"  {bad} file(s) refused or broken", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
