#!/usr/bin/env python3
"""log_verdict.py -- turn a NOVA payload log on the card into a verdict you can act on.

The payloads write one long line per boot. Reading them by eye is how a night gets
wasted, so this prints a short table:

    verdict        what the payload decided
    firmware       how many bytes of firmware we changed this flight (0 = zero patch)
    section        how many bytes we wrote into the camera's LUT section
    slots          per-slot result for the LUTSLOT=all builds
    look           which look the card asked for
    hotboot        True when the log shows the DRAM survived (fuse_kept), i.e. the
                   previous flight's patches were still resident --结论要打折

Usage
    python tools/log_verdict.py                     # newest *.LOG on the card
    python tools/log_verdict.py H:/NOVAHOLD.LOG
    python tools/log_verdict.py --card H:/          # every log on the card
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys

FIELDS = re.compile(r'([a-z0-9_]+)=([^\s]+)')

VERDICTS = {
    "HOOKED": "navv50-family: the funnel hook installed (older builds do not report sites=)",
    "VD_LUT": "LUT armed (hook installed, section written)",
    "VD_SECTION": "section written, no hook installed (section-only)",
    "VD_NONE": "card asked for nothing -- pure control flight",
    "VD_REFUSE": "no usable table -- not one section byte was written",
    "VD_BADSEC": "section header not sane -- refused, nothing written",
    "VD_FAIL": "the one site refused to install -- nothing else done",
    "VD_SLOTNONE": "LUTSLOT=none -- zero stores, zero apply calls",
    "direct": "wrote section(s) and called the firmware's own apply",
}

SLOT_LINE = re.compile(r"^\s*slot=(\d+)\s+(.*)$")


def parse_line(line: str) -> dict:
    return {k: v for k, v in FIELDS.findall(line)}


def card_roots(explicit: str | None) -> list[pathlib.Path]:
    if explicit:
        p = pathlib.Path(explicit)
        return [p] if p.is_dir() else [p.parent]
    for letter in "HIJKLMNOPQRS":
        p = pathlib.Path(f"{letter}:/")
        try:
            if p.is_dir() and ((p / "DCIM").is_dir() or (p / "NOVAHOLD.CFG").is_file()):
                return [p]
        except OSError:
            continue
    return []


def newest_logs(root: pathlib.Path, limit: int = 4) -> list[pathlib.Path]:
    logs = sorted(root.glob("*.LOG"), key=lambda f: f.stat().st_mtime, reverse=True)
    return logs[:limit]


def report(path: pathlib.Path) -> int:
    text = path.read_text(encoding="utf-8", errors="replace")
    head = next((ln for ln in text.splitlines() if "verdict=" in ln or "when=install" in ln), "")
    f = parse_line(head)

    print(f"\n=== {path.name} ===")
    if not f:
        print("  (no fields found -- is this one of our logs?)")
        return 1

    verdict = f.get("verdict", "-")
    print(f"  verdict      : {verdict}  ({VERDICTS.get(verdict, 'unknown verdict code')})")
    mboot = re.search(r"boot#(\d+)", head)
    if mboot:
        print(f"  boot         : {mboot.group(1)}")
    for key, label in (("lutmode", "lutmode"), ("lutslot", "lutslot"), ("lutsel", "lutsel"),
                       ("sites", "firmware sites"), ("guard", "guard"), ("stale", "stale sites")):
        if key in f:
            print(f"  {label:<13}: {f[key]}")

    hot = ("fuse_kept" in text) or (f.get("stale") not in (None, "0"))
    print(f"  hotboot      : {'YES -- conclusions are contaminated, pull the battery 2 min' if hot else 'no'}")

    # firmware bytes changed
    sites_raw = f.get("sites")
    if sites_raw is None:
        print("  firmware     : not reported by this build (only navv65/67/68 report sites=)")
    elif sites_raw.isdigit() and int(sites_raw) == 0:
        print("  firmware     : 0 bytes (zero patch)")
    elif sites_raw.isdigit():
        print(f"  firmware     : {sites_raw} site(s) patched (~{int(sites_raw) * 4} B)")
    else:
        print(f"  firmware     : {sites_raw}")

    # per-slot lines (navv67 LUTSLOT=all)
    slots = []
    for line in text.splitlines():
        m = SLOT_LINE.match(line)
        if m:
            slots.append((int(m.group(1)), parse_line(m.group(2))))
    if slots:
        print("  slots:")
        print("    slot   section      sec0  sec4  wrote  skip  fresh  applied")
        for idx, sf in slots:
            print("    {:<5}  0x{:<9} {:<5} {:<5} {:<6} {:<5} {:<6} {}".format(
                idx, sf.get("sec", "-")[2:], sf.get("sec0", "-"), sf.get("sec4", "-"),
                sf.get("wrote", "-"), sf.get("skip", "-"), sf.get("fresh", "-"),
                sf.get("applied", "-")))
        wrote = sum(1 for _, s in slots if s.get("wrote") == "1")
        applied = sum(1 for _, s in slots if s.get("applied") == "1")
        print(f"    -> wrote={wrote} applied={applied}")
        if applied and not wrote:
            print("    !! applied>0 with wrote=0 is contradictory -- report it")
        elif wrote and not applied:
            print("    !! wrote the section but the gate never let it through")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log", nargs="?", help="a .LOG file")
    ap.add_argument("--card", help="card root; report every log on it")
    args = ap.parse_args(argv)

    if args.log:
        rc = report(pathlib.Path(args.log))
        print()
        return rc

    for root in card_roots(args.card):
        logs = newest_logs(root)
        if not logs:
            print(f"no *.LOG on {root}")
            return 3
        for lg in logs:
            report(lg)
        print()
        return 0

    print("no card found -- insert it, or pass a .LOG path", file=sys.stderr)
    return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
