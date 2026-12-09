#!/usr/bin/env python3
"""dump natmenu_table.inc: each S9 row's label, its nm_items[] entry (by INDEX) and value list.

Read-only analysis helper for navv6's page selection.  Not part of the build.
"""
from __future__ import annotations
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
INC = ROOT / "repo" / "developer" / "src" / "natmenu_table.inc"

ITEM_RE = re.compile(
    r"^  \{0x([0-9a-fA-F]{3}), (NM_K_\w+), (NM_C_\w+), 0x([0-9a-fA-F]{2}), (NM_G_\w+), (\d), "
    r"0x([0-9a-fA-F]{4}), 0x([0-9a-fA-F]{4}), (\w+), 0x([0-9a-fA-F]{8}), 0x([0-9a-fA-F]{2}), (\d+), "
    r"(\d+), (\d+), ")


def main() -> int:
    lines = INC.read_text(encoding="utf-8").splitlines()

    # nm_values entries, in table order: text is None when the 6th field is 0
    vals = []
    in_vals = False
    for i, ln in enumerate(lines, 1):
        if "nm_values[421] =" in ln:
            in_vals = True
            continue
        if in_vals and ln.startswith("};"):
            in_vals = False
            continue
        if in_vals:
            m = re.match(r'\s*\{0x[0-9a-fA-F]+, 0x[0-9a-fA-F]+, 0x[0-9a-fA-F]+, 0x[0-9a-fA-F]+, 0x[0-9a-fA-F]+, (?:0|"((?:[^"\\]|\\.)*)")\},', ln)
            if m:
                vals.append((i, m.group(1)))

    # nm_items[] in order
    items = []
    in_items = False
    for i, ln in enumerate(lines, 1):
        if "nm_items[NM_ITEM_COUNT] =" in ln:
            in_items = True
            continue
        if in_items and ln.startswith("};"):
            break
        if in_items:
            m = ITEM_RE.match(ln)
            if m:
                comment = ln.split("/*", 1)[1].split("*/")[0].strip() if "/*" in ln else ""
                items.append((i, int(m.group(1), 16), int(m.group(13)), int(m.group(14)), comment))

    rows = []
    in_rows = False
    for i, ln in enumerate(lines, 1):
        if "nm_s9_rows[NM_S9_ROWS] =" in ln:
            in_rows = True
            continue
        if in_rows and ln.startswith("};"):
            break
        if in_rows:
            m = re.match(r'\s*\{(\d+), "((?:[^"\\]|\\.)*)", (\d)\},', ln)
            if m:
                rows.append((i, int(m.group(1)), m.group(2), int(m.group(3))))

    subtabs = []
    in_sub = False
    for i, ln in enumerate(lines, 1):
        if "nm_s9_subtabs[NM_S9_SUBTABS] =" in ln:
            in_sub = True
            continue
        if in_sub and ln.startswith("};"):
            break
        if in_sub:
            m = re.match(r'\s*\{"((?:[^"\\]|\\.)*)", (\d+), (\d+)\},', ln)
            if m:
                subtabs.append((i, m.group(1), int(m.group(2)), int(m.group(3))))

    only = sys.argv[1] if len(sys.argv) > 1 else None
    maxv = len(vals)
    print(f"== values parsed: {maxv} (table says 421) ==")
    print("== subtabs ==")
    for ln, name, first, count in subtabs:
        print(f"  :{ln} {name!r} rows {first}..{first + count - 1}")
    print("== rows ==")
    for ln, idx, label, match in rows:
        if only and only not in label:
            continue
        if idx >= len(items):
            print(f"  :{ln} {label!r} item_index={idx} OUT OF RANGE")
            continue
        iln, iid, vf, vn, comment = items[idx]
        if vf + vn > maxv:
            print(f"  :{ln} {label!r} item_{idx} val range {vf}..{vf + vn - 1} BEYOND table ({maxv})")
            continue
        texts = [(vals[vf + k][1] if vals[vf + k][1] else "NULL") for k in range(vn)]
        flag = ""
        if vn == 0:
            flag = "  [no value list]"
        elif vn > 6:
            flag = "  [>6 values]"
        elif any(t == "NULL" for t in texts):
            flag = "  [some values have no text]"
        print(f"  :{ln} {label!r} item_{idx}=0x{iid:03x} (nm_items:{iln} {comment}) n={vn}{flag}")
        if 0 < vn <= 8:
            print(f"        values nm_values:{vals[vf][0]}..{vals[vf + vn - 1][0]}: " + " | ".join(texts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
