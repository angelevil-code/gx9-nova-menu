#!/usr/bin/env python3
"""ram_watch -- snapshot / diff GX9 RAM blocks to find the live menu state.

The camera exposes read-only 1 KiB block reads over the service interface
(opcode 0x5C).  RAM addresses are linked addresses; the service address is
`0x80000000 + link`.

Two modes:

    # take a snapshot of the watch list
    python port/gx9/ram_watch.py --snapshot out/ram_snap/s0

    # what changed between two snapshots?
    python port/gx9/ram_watch.py --diff out/ram_snap/s0 out/ram_snap/s1

A word that changes when the operator presses a button is *live state*: that is
how the 383 RAM literals in NOVA's sources get located without guessing.

Read-only by construction: it only ever emits opcode 0x5C frames, and it reuses
usb_read's frame builder and validator.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import usb_read as U  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(HERE))

DEFAULT_WATCH = [
    # low RAM / settings candidates
    0x00040000, 0x00041000, 0x00042000, 0x00043000, 0x00044000, 0x00045000,
    # settings mirror candidates seen in the first session
    0x03eaf000, 0x03eb0000, 0x03eb1000, 0x03eb2000,
    # top menu-structure candidates
    0x05eb0800, 0x05eb2000, 0x05eb3400, 0x05ec2c00, 0x05ec3c00, 0x05ec6c00,
    0x0621a000, 0x06350800,
]


def read_blocks(dev, addrs):
    out = {}
    for a in addrs:
        rep = U.exchange(dev, U.build_block_read(0x80000000 + a))
        problems = U.validate_block_reply(rep)
        if problems:
            raise SystemExit(f"block {a:#x} rejected: {problems}")
        out[a] = rep[4:4 + 1024]
    return out


def snapshot(label, addrs):
    dev = U.open_camera()
    blocks = read_blocks(dev, addrs)
    os.makedirs(label, exist_ok=True)
    for a, b in blocks.items():
        with open(os.path.join(label, f"{a:08x}.bin"), "wb") as f:
            f.write(b)
    with open(os.path.join(label, "index.txt"), "w", encoding="utf-8") as f:
        for a, b in blocks.items():
            f.write(f"{a:08x} {hashlib.sha256(b).hexdigest()}\n")
    print(f"snapshot {label}: {len(blocks)} blocks")


def diff(a, b):
    score = {}
    for p in sorted(glob.glob(os.path.join(a, "*.bin"))):
        name = os.path.basename(p)
        q = os.path.join(b, name)
        if not os.path.exists(q):
            continue
        x, y = open(p, "rb").read(), open(q, "rb").read()
        changes = [i for i in range(min(len(x), len(y))) if x[i] != y[i]]
        if changes:
            words = sorted({0x80000000 + int(name[:-4], 16) + (i & ~3) for i in changes})
            score[name] = (len(changes), words[:12])
    if not score:
        print("no differences")
        return 0
    print(f"{len(score)} block(s) changed:")
    for name, (n, words) in sorted(score.items(), key=lambda kv: -kv[1][0]):
        print(f"  {name}  {n} byte(s)  first words: "
              + " ".join(f"{w:#010x}" for w in words))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--snapshot", metavar="DIR")
    ap.add_argument("--watch", metavar="DIR", help="repeated snapshots into DIR/sNNNN")
    ap.add_argument("--seconds", type=int, default=180)
    ap.add_argument("--interval", type=float, default=1.0, help="pause between sweeps")
    ap.add_argument("--diff", nargs=2, metavar=("A", "B"))
    ap.add_argument("--blocks", help="file with one hex address per line")
    ap.add_argument("--add", action="append", default=[], help="extra block address")
    a = ap.parse_args(argv)

    addrs = list(DEFAULT_WATCH)
    if a.blocks:
        addrs += [int(x, 16) for x in open(a.blocks).read().split()]
    addrs += [int(x, 0) for x in a.add]
    addrs = sorted(set(addrs))

    if a.watch:
        import time
        dev = U.open_camera()
        os.makedirs(a.watch, exist_ok=True)
        t0 = time.time()
        n = 0
        while time.time() - t0 < a.seconds:
            try:
                blocks = read_blocks(dev, addrs)
            except Exception as e:
                print(f"sweep {n} failed: {e}", flush=True)
                break
            d = os.path.join(a.watch, f"s{n:04d}")
            os.makedirs(d, exist_ok=True)
            for ad, b in blocks.items():
                with open(os.path.join(d, f"{ad:08x}.bin"), "wb") as f:
                    f.write(b)
            print(f"sweep {n} t={time.time()-t0:6.1f}s ok", flush=True)
            n += 1
            time.sleep(a.interval)
        print(f"watch finished: {n} sweeps in {a.watch}")
        return 0
    if a.snapshot:
        return snapshot(a.snapshot, addrs) or 0
    if a.diff:
        return diff(*a.diff)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
