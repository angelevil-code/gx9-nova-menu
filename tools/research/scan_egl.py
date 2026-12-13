#!/usr/bin/env python3
"""scan_egl.py -- map the GX9 EGL layer from the firmware image, read-only.

What it does
------------
1. Finds every `{fn, name}` pair in every known module where `fn` falls inside a module's
   executable range and `name` points at an ASCII string beginning with egl/gl/vg --
   i.e. the EGL/GL dispatch tables.  Groups neighbouring pairs into one table.
2. Prints each table with the resolved name, the implementation address and its call count
   (`bl` sites across all modules).
3. Optionally (`--callers ADDR`) lists every `bl` site of one address.

Why the tables matter: the dispatch table is the only place where a *name* is attached to an
*address* in a stripped image, so it is the ground truth for "which function is eglSwapBuffers".

    python scan_egl.py
    python scan_egl.py --callers 0x047F9CE6
    python scan_egl.py --names eglWaitClient,eglMakeCurrent
"""
from __future__ import annotations

import argparse

import fw

# A "table" is a run of adjacent 8-byte {fn,name} pairs; allow one non-EGL pair of slack so a
# driver table with a non-EGL entry in the middle stays one table.
SLACK = 3
EXEC_RANGES = [(fw.MODULES[m][0], fw.MODULES[m][0] + len(fw.module_data(m)))
               for m in ("program", "postboot1", "postboot2", "postboot3", "postboot4", "postboot5")]
NAME_PREFIXES = ("egl", "gl", "vg", "dri", "dmp", "pvr", "osd")


def in_exec(va: int) -> bool:
    return any(lo <= va < hi for lo, hi in EXEC_RANGES)


def looks_like_name(va: int) -> bool:
    if not in_exec(va):
        return False
    try:
        s = fw.cstr(va, 40)
    except KeyError:
        return False
    return 3 <= len(s) <= 39 and all(32 <= ord(c) < 127 for c in s)


def find_pairs(want_prefix=True):
    pairs = []
    for mod in fw.MODULES:
        base = fw.MODULES[mod][0]
        data = fw.module_data(mod)
        for off in range(0, len(data) - 8, 4):
            fn = int.from_bytes(data[off:off + 4], "little")
            nm = int.from_bytes(data[off + 4:off + 8], "little")
            if not in_exec(fn & ~1) or not looks_like_name(nm):
                continue
            try:
                name = fw.cstr(nm, 40)
            except KeyError:
                continue
            if want_prefix and not name.startswith(NAME_PREFIXES):
                continue
            pairs.append((base + off, fn, nm, name))
    return pairs


def group(pairs):
    tables = []
    cur = []
    last = None
    for p in pairs:
        if last is not None and p[0] - last > 8 * (SLACK + 1):
            tables.append(cur)
            cur = []
        cur.append(p)
        last = p[0]
    if cur:
        tables.append(cur)
    return [t for t in tables if len(t) >= 3]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--callers", type=lambda s: int(s, 0), help="list bl sites of this address")
    ap.add_argument("--names", help="comma-separated substrings to highlight")
    a = ap.parse_args()
    fw.selfcheck()

    if a.callers is not None:
        sites = fw.callers(a.callers)
        print(f"{a.callers:#010x} is bl-called from {len(sites)} site(s)")
        for s in sites:
            print(f"  {s:#010x}")
        return 0

    want = [n.lower() for n in a.names.split(",")] if a.names else []
    pairs = find_pairs()
    tables = group(pairs)
    print(f"# {len(pairs)} {{fn,name}} pairs in {len(tables)} table-like runs\n")
    for ti, t in enumerate(tables):
        print(f"== table {ti}: {t[0][0]:#010x} .. {t[-1][0] + 8:#010x} ({len(t)} entries)")
        for va, fn, nm, name in t:
            c = len(fw.callers(fn & ~1))
            mark = " *" if want and any(w in name.lower() for w in want) else ""
            print(f"   {va:#010x}  fn {fn:#010x}  bl-callers {c:<3d}  {name}{mark}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
