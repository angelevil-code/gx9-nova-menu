#!/usr/bin/env python3
"""card_look.py -- put a look on the SD card in one command.

The GX9 reads its 3D LUT from `NOVALU<n>.BIN` (12 slots) on the card and picks
the slot named by `LUTSEL=` in `NOVAUI.CFG`.  This tool fills the slots and
sets the selector, so switching a look is:

    python tools/card_look.py set portra-400

Nothing here touches the camera: it only writes files to the mounted card, the
same way Explorer would.  Safe-eject afterwards (the tool syncs, it does not
dismount).

Subcommands
    list                 every look in out/luts/ plus the card's state
    status               what is on the card right now
    set <look> [--all]   write <look> into slot 0 and point LUTSEL at it
                         (--all: fill all twelve slots with it as well)
    fill <l0,l1,...>     fill slots from the given look names, in order
    off                  point LUTSEL at a slot holding a no-op table, if present

Exit codes: 0 ok, 2 bad usage, 3 card not found, 4 look not found.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
LUTS = ROOT / "out" / "luts"
LOOK_BYTES = 2948
SLOTS = 12

# the twelve that ship on the demo card, in slot order
SHIPPED = [
    "gold-200", "portra-400", "portra-800", "ektar-100",
    "velvia-50", "teal-orange", "classic-chrome", "kodak-2383",
    "eterna", "pro-400h", "acros-100", "mono-soft",
]

CN = {
    "gold-200": "柯达金 200", "portra-400": "波特拉 400", "portra-800": "波特拉 800",
    "ektar-100": "埃克塔 100", "velvia-50": "维尔维亚 50", "teal-orange": "青橙",
    "classic-chrome": "经典铬", "kodak-2383": "柯达 2383", "eterna": "依特纳",
    "pro-400h": "专业 400H", "acros-100": "阿克罗斯 100", "mono-soft": "黑白柔",
}


def looks() -> dict[str, pathlib.Path]:
    out = {}
    if not LUTS.is_dir():
        return out
    for d in sorted(LUTS.iterdir()):
        f = d / "NOVALUT.BIN"
        if d.is_dir() and f.is_file() and f.stat().st_size == LOOK_BYTES:
            out[d.name] = f
    return out


def find_card(explicit: str | None) -> pathlib.Path:
    if explicit:
        p = pathlib.Path(explicit)
        if (p / "DCIM").is_dir() or (p / "NOVAHOLD.CFG").is_file():
            return p
        sys.exit(f"not a card root: {p}")
    for letter in "HIJKLMNOPQRS":
        p = pathlib.Path(f"{letter}:/")
        try:
            if p.is_dir() and ((p / "DCIM").is_dir() or (p / "NOVAHOLD.CFG").is_file()):
                return p
        except OSError:
            continue
    sys.exit("no card found -- insert it and retry, or pass --card H:/")


def read_sel(card: pathlib.Path) -> int | None:
    cfg = card / "NOVAUI.CFG"
    if not cfg.is_file():
        return None
    m = re.search(r"^LUTSEL=(\d+)\s*$", cfg.read_text(encoding="utf-8", errors="replace"), re.M)
    return int(m.group(1)) if m else None


def write_sel(card: pathlib.Path, n: int) -> None:
    cfg = card / "NOVAUI.CFG"
    text = cfg.read_text(encoding="utf-8", errors="replace") if cfg.is_file() else ""
    if re.search(r"^LUTSEL=", text, re.M):
        text = re.sub(r"^LUTSEL=.*$", f"LUTSEL={n}", text, flags=re.M)
    else:
        text = text.rstrip("\n") + f"\nLUTSEL={n}\n"
    cfg.write_text(text, encoding="utf-8", newline="\n")


def sync(card: pathlib.Path) -> None:
    drive = str(card)[0].upper()
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"Write-VolumeCache -DriveLetter {drive} -ErrorAction SilentlyContinue"],
            capture_output=True, timeout=60,
        )
    except Exception:
        pass


def sha(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def cmd_list(args) -> int:
    card = find_card(args.card) if args.card or True else None
    have = looks()
    current = read_sel(card) if card else None
    print(f"card: {card}   LUTSEL={current}")
    print(f"{'slot':>4}  {'look':<18} {'中文':<12} {'sha256':<12} on card")
    for i in range(SLOTS):
        name = SHIPPED[i] if i < len(SHIPPED) else ""
        f = card / f"NOVALU{i}.BIN" if card else None
        oncard = sha(f) if f and f.is_file() else "-"
        cn = CN.get(name, "")
        have_sha = sha(have[name]) if name in have else "-"
        mark = "" if oncard == "-" or have_sha == "-" else ("  same" if oncard == have_sha else "  DIFFERENT")
        print(f"{i:>4}  {name:<18} {cn:<12} {have_sha:<12} {oncard}{mark}")
    return 0


def cmd_status(args) -> int:
    card = find_card(args.card)
    sel = read_sel(card)
    print(f"card {card}  LUTSEL={sel}")
    for i in range(SLOTS):
        f = card / f"NOVALU{i}.BIN"
        if f.is_file():
            print(f"  slot {i:>2}: {f.stat().st_size:>5} B  {sha(f)}")
    for extra in ("NOVALUT.BIN", "GX9LDR.BIN", "NOVAHOLD.CFG"):
        f = card / extra
        if f.is_file():
            print(f"  {extra:<15} {f.stat().st_size:>7} B  {sha(f)}")
    return 0


def _put(card: pathlib.Path, slot: int, src: pathlib.Path) -> None:
    dst = card / f"NOVALU{slot}.BIN"
    shutil.copyfile(src, dst)
    if dst.stat().st_size != LOOK_BYTES:
        sys.exit(f"short write: {dst}")


def cmd_set(args) -> int:
    card = find_card(args.card)
    have = looks()
    if args.look not in have:
        print(f"no such look: {args.look}", file=sys.stderr)
        print("pick one of: " + " ".join(sorted(have)), file=sys.stderr)
        return 4
    _put(card, 0, have[args.look])
    if args.all:
        for i in range(1, SLOTS):
            _put(card, i, have[args.look])
    shutil.copyfile(have[args.look], card / "NOVALUT.BIN")
    write_sel(card, 0)
    sync(card)
    print(f"slot 0 = {args.look} ({CN.get(args.look, '')})  LUTSEL=0"
          + ("  (all 12 slots)" if args.all else ""))
    return 0


def cmd_fill(args) -> int:
    card = find_card(args.card)
    have = looks()
    names = [n.strip() for n in args.looks.split(",") if n.strip()]
    if len(names) > SLOTS:
        return 2
    for i, n in enumerate(names):
        if n not in have:
            print(f"no such look: {n}", file=sys.stderr)
            return 4
        _put(card, i, have[n])
    shutil.copyfile(have[names[0]], card / "NOVALUT.BIN")
    write_sel(card, 0)
    sync(card)
    print("filled: " + ", ".join(f"{i}={n}" for i, n in enumerate(names)))
    return 0


def cmd_off(args) -> int:
    card = find_card(args.card)
    for i in range(SLOTS):
        if (card / f"NOVALU{i}.BIN").is_file():
            write_sel(card, i)
            print(f"LUTSEL={i} (that slot's table stays; replace the file with a no-op to go stock)")
            return 0
    print("no slots on the card", file=sys.stderr)
    return 3


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--card", help="card root (default: first drive with DCIM/ or NOVAHOLD.CFG)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list").set_defaults(fn=cmd_list)
    sub.add_parser("status").set_defaults(fn=cmd_status)

    p = sub.add_parser("set")
    p.add_argument("look")
    p.add_argument("--all", action="store_true", help="fill all twelve slots")
    p.set_defaults(fn=cmd_set)

    p = sub.add_parser("fill")
    p.add_argument("looks", help="comma-separated look names, slot 0 first")
    p.set_defaults(fn=cmd_fill)

    sub.add_parser("off").set_defaults(fn=cmd_off)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
