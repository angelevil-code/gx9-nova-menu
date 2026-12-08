#!/usr/bin/env python3
"""ram_probe -- fast single-cell RAM reads over the GX9 service interface.

The 1 KiB block reader (`ram_watch.py`) is great for structures, but a single
`0x48` frame reads one u16/u32 cell and costs ~1 ms, which is ~1000x cheaper.
That makes it practical to watch hundreds of addresses while an operator works
the menu.

Protocol (from the published DC-G9 RAM tool, `info/g9/g9_ram_tool.c`):

    req[0]=0x08 req[1]=0x00 req[2]=0xff req[3]=0x48
    req[4]=is_write(0)  req[5]=is_u32
    req[6:10]=address little-endian
    req[14]=checksum req[15]=0
    reply: byte3 must be 0x49, byte4 = width, bytes5..8 = value

Safety: read-only. `usb_read.assert_read_only` refuses opcode 0x70 (froze real
hardware in the field), the write opcode 0x9C, and address 0x40000000.

Usage
-----
    python port/gx9/ram_probe.py --read 0x0634fcd4 --read 0x0634fcd6
    python port/gx9/ram_probe.py --watch --interval 0.05 --seconds 60 \
        --addr 0x0634fcd4 --addr 0x0634fcd6 --addr 0x0634fce0
    python port/gx9/ram_probe.py --file out/ram_candidates_v2.txt
"""
from __future__ import annotations

import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import usb_read as U  # noqa: E402


def read_cell(dev, addr: int, wide: bool = False) -> int:
    reply = U.exchange(dev, U.build_word_read(addr, wide))
    problems, value = U.validate_word_reply(reply, wide)
    if problems:
        raise RuntimeError(f"cell {addr:#010x}: {', '.join(problems)}")
    return value


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--addr", action="append", default=[], help="address to read (hex)")
    ap.add_argument("--file", help="file with one hex address per line")
    ap.add_argument("--read", action="append", default=[], help="one-shot address")
    ap.add_argument("--wide", action="store_true", help="read u32 instead of u16")
    ap.add_argument("--watch", action="store_true", help="repeat until --seconds")
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--interval", type=float, default=0.05)
    ap.add_argument("--out", help="write a TSV log of every sweep")
    a = ap.parse_args(argv)

    addrs = [int(x, 0) for x in a.read + a.addr]
    if a.file:
        addrs += [int(x, 0) for x in open(a.file).read().split()]
    if not addrs:
        ap.print_help()
        return 2

    dev = U.open_camera()
    log = open(a.out, "w", encoding="utf-8") if a.out else None
    if log:
        log.write("t\t" + "\t".join(f"{x:#010x}" for x in addrs) + "\n")

    if not a.watch:
        for addr in addrs:
            print(f"{addr:#010x} = {read_cell(dev, addr, a.wide):#06x}")
        return 0

    t0 = time.time()
    n = 0
    try:
        while time.time() - t0 < a.seconds:
            row = []
            for addr in addrs:
                try:
                    row.append(read_cell(dev, addr, a.wide))
                except Exception as e:               # a dropped cell must not kill the run
                    print(f"  {addr:#010x} failed: {e}", file=sys.stderr)
                    row.append(None)
            stamp = time.time() - t0
            print(f"{stamp:7.2f}s " + " ".join(
                f"{v:#06x}" if v is not None else "----" for v in row))
            if log:
                log.write(f"{stamp:.3f}\t" + "\t".join(
                    f"{v:#06x}" if v is not None else "-" for v in row) + "\n")
            n += 1
            time.sleep(a.interval)
    finally:
        if log:
            log.close()
    print(f"done: {n} sweeps of {len(addrs)} cell(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
