#!/usr/bin/env python3
"""check_literals.py -- fail-closed gate for raw v1.2 firmware addresses in src/.

Even a PERFECT SDK header is not enough: upstream NOVA also calls firmware by bare
address literal (`(int (*)(const char *))(0x2da8a6u | 1)`, patch sites in
`src/unhook_tab.inc`, `#define FW_REDRAW 0x002bd114u`, ...).  Those literals keep
pointing into the GX80 image on a GX9 and would produce a payload that looks fine
and corrupts the camera on its first hook.

This gate scans the *build tree* (never repo/) for any literal that equals a known
v1.2 firmware address (the 917 addresses of the union map plus the 43 catalog
entries) and refuses the build while any remain.  Comments are stripped first, so
documentation that mentions an address does not trip it.

Exit 0 = clean, 1 = raw literals remain, 2 = bad input.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SKIP_FILES = {
    # upstream extract_addrs.py skips these: version-independent by design
    "src/fwid.h",
    "src/fwdisp.c",
}


def strip_comments(text: str) -> str:
    out = []
    i, n = 0, len(text)
    state = "code"
    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if state == "code":
            if c == "/" and nxt == "*":
                state = "block"
                out.append("  ")
                i += 2
                continue
            if c == "/" and nxt == "/":
                state = "line"
                out.append("  ")
                i += 2
                continue
            if c == '"':
                state = "string"
            out.append(c)
            i += 1
        elif state == "block":
            if c == "*" and nxt == "/":
                state = "code"
                out.append("  ")
                i += 2
            else:
                out.append("\n" if c == "\n" else " ")
                i += 1
        elif state == "line":
            if c == "\n":
                state = "code"
                out.append("\n")
            else:
                out.append(" ")
            i += 1
        else:  # string
            out.append(c)
            if c == "\\":
                if i + 1 < n:
                    out.append(text[i + 1])
                    i += 2
                    continue
            elif c == '"':
                state = "code"
            i += 1
    return "".join(out)


def load_addresses(union: Path, report: Path) -> dict[int, str]:
    addrs: dict[int, str] = {}
    if union.exists():
        with union.open(encoding="utf-8") as f:
            header = f.readline().rstrip("\n").split("\t")
            col = header.index("v12") if "v12" in header else 0
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) <= col:
                    continue
                try:
                    addrs[int(parts[col], 16)] = "union map"
                except ValueError:
                    pass
    if report.exists():
        data = json.loads(report.read_text(encoding="utf-8"))
        for e in data.get("entries", []):
            try:
                addrs[int(str(e["gx80"]), 16)] = "SDK catalog"
            except (KeyError, ValueError):
                pass
    return addrs


def main() -> int:
    here = Path(__file__).resolve().parent
    nova = here.parent.parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", default=str(nova / "build/gx9"))
    ap.add_argument("--union", default=str(nova / "out/gx9_port/gx9_addrmap_union.tsv"))
    ap.add_argument("--report", default=str(nova / "out/gx9_sdk_report.json"))
    ap.add_argument("--max-print", type=int, default=25)
    a = ap.parse_args()

    tree = Path(a.tree)
    src = tree / "src"
    if not src.is_dir():
        print(f"check_literals: no src/ under {tree}", file=sys.stderr)
        return 2

    addrs = load_addresses(Path(a.union), Path(a.report))
    if not addrs:
        print("check_literals: address universe is empty (no union map / report)", file=sys.stderr)
        return 2

    lit = re.compile(r"0x([0-9a-fA-F]{1,8})")
    hits: dict[int, list[str]] = {}
    files = 0
    for p in sorted(src.rglob("*")):
        if not p.is_file() or p.suffix not in {".c", ".h", ".S", ".inc"}:
            continue
        rel = p.relative_to(tree).as_posix()
        if rel in SKIP_FILES:
            continue
        files += 1
        text = strip_comments(p.read_text(encoding="utf-8", errors="replace"))
        for ln, line in enumerate(text.splitlines(), 1):
            for m in lit.finditer(line):
                v = int(m.group(1), 16)
                if v in addrs:
                    hits.setdefault(v, []).append(f"{rel}:{ln}")

    total = sum(len(v) for v in hits.values())
    print(f"check_literals: scanned {files} files under {src}")
    print(f"check_literals: address universe {len(addrs)} (union map + SDK catalog)")
    print(f"check_literals: {total} raw v1.2 literal(s) at {len(hits)} distinct address(es) remain")
    if total:
        for i, (addr, where) in enumerate(sorted(hits.items(), key=lambda kv: -len(kv[1]))):
            if i >= a.max_print:
                print(f"  ... {len(hits) - a.max_print} more addresses")
                break
            print(f"  {addr:#09x}  x{len(where):<3} {', '.join(where[:4])}"
                  + (f" (+{len(where) - 4})" if len(where) > 4 else ""))
        print("check_literals: REFUSED -- these call sites still target the GX80 image")
        return 1
    print("check_literals: OK -- no raw v1.2 firmware address left in src/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
