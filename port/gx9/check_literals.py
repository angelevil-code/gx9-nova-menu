#!/usr/bin/env python3
"""check_literals.py -- fail-closed gate for raw v1.2 firmware addresses in src/.

Even a PERFECT SDK header is not enough: upstream NOVA also calls firmware by bare
address literal (`(int (*)(const char *))(0x2da8a6u | 1)`, patch sites in
`src/unhook_tab.inc`, `#define FW_REDRAW 0x002bd114u`, ...).  Those literals keep
pointing into the GX80 image on a GX9 and would produce a payload that looks fine
and corrupts the camera on its first hook.

This gate scans the *build tree* (never repo/) for any literal that equals a known
v1.2 firmware address (the 917 addresses of the union map plus the 43 catalog
entries) and refuses the build while any remain.

What counts as live code (and therefore as a hit)
-------------------------------------------------
* C/C++ `"..."` and `'...'` string/char literals are blanked, so a log message
  such as "engine key row 0x1037af4 not stock" is *text*, not a call site.
* C/C++ `//` and `/* ... */` comments are blanked.
* Assembler `@ ...` comments are blanked, and a `#` that starts a whole line is
  blanked as an assembler comment.  A `#` after code is left alone because on ARM
  it is also the immediate prefix (`movs r0, #0`); when in doubt this gate keeps
  the literal and reports it -- a missed address is fatal, a false positive is
  loud and fixable.

What is deliberately *not* blanked
-----------------------------------
* `__asm__("... .word 0x... ...")`: an inline-asm string is compiled into the
  image, so its contents are code, not text.  Those strings are restored before
  scanning (same rule as upstream `extract_addrs.asm_strings()`).
* `.word 0x...` in a `.S` file is a live literal even though the *comment* next
  to it is not.  A `.S` file is compiled, so its instructions are gated.

Thumb-bit pointers
------------------
On ARM/Thumb a function address is stored as `addr | 1`.  The address universe
stores the even form, so `0x164f83` (= `0x164f82 | 1`) used to slip through the
old gate.  Matching now clears bit 0 for odd literals (disable with `--no-thumb`),
because a Thumb pointer is still a raw v1.2 address and must be relocated.

Usage
-----
    python port/gx9/check_literals.py --tree build/gx9/tree
    python port/gx9/check_literals.py --tree build/gx9/tree --explain
    python port/gx9/check_literals.py --tree build/gx9/tree --no-thumb   # old exact-match parity

Exit 0 = clean, 1 = raw literals remain, 2 = bad input.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

EXTENSIONS = {".c", ".h", ".S", ".inc"}

SKIP_FILES = {
    # upstream extract_addrs.py skips these: version-independent by design
    "src/fwid.h",
    "src/fwdisp.c",
}

# Carried over verbatim from repo/developer/tools/port13/extract_addrs.py.
# Values that fall inside a firmware address range but are known constants
# (masks, sizes, magics, ISO x100, 16.16 gains).  Verified disjoint from the
# 923-value universe this gate loads, so it cannot hide a real address.
NONADDR = {
    0x1000000, 0xfffffe, 0x20000, 0x40000, 0x80000, 0x100000, 0x200000,
    0x400000, 0x800000, 0x1000193, 0x811c9dc5, 0xffffff, 0xff00ff, 0xffc400,
    0xff0000, 0x10000000, 0x20000000, 0x08000000, 0x0fffffff, 0x4200000,
    0x13880, 0x186a0, 0x1fbd0, 0x27100, 0x30d40,          # ISO values x100
    0x550000, 0xab0000,                                   # pstyle 16.16 gains
    0x3153434e, 0x30385847, 0x47444d4e,                   # magics
    0xa000a, 0x404040,
}

CODE, STRING, COMMENT = 0, 1, 2

LITERAL = re.compile(r"0x([0-9a-fA-F]{1,8})")

# GNU inline asm: __asm__( / asm volatile ( / __asm__ __volatile__ (
_ASM_OPEN = re.compile(
    r"(?<![\w])(?:__asm__(?![\w])|__asm(?![\w])|_asm(?![\w])|asm(?![\w]))"
    r"\s*(?:__volatile__|volatile)?\s*\(")

# `#` at line start is a comment in some assemblers, but a cpp directive in .S
_CPP_DIRECTIVE = re.compile(
    r"(include_next|include|define|undef|ifdef|ifndef|elif|else|endif|"
    r"if|pragma|error|warning|line|import)\b")

# ---------------------------------------------------------------------------
# masking: blank comments + string contents, preserve byte offsets and newlines
# ---------------------------------------------------------------------------


def _blank(buf: list[str], kind: list[int], a: int, b: int, k: int) -> None:
    a, b = max(0, a), min(len(buf), b)
    for j in range(a, b):
        if buf[j] != "\n":
            buf[j] = " "
        kind[j] = k


def mask_c(text: str) -> tuple[str, list[int], list[tuple[int, int]]]:
    """Blank C comments and string/char literal contents.

    Returns (masked_text, kind, string_spans).  same length as *text*, newlines
    kept, so line numbers in the masked text match the source file.
    """
    n = len(text)
    buf = list(text)
    kind = [CODE] * n
    strings: list[tuple[int, int]] = []
    i = 0
    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            _blank(buf, kind, i, j, COMMENT)
            i = j
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            # a trailing backslash continues the line comment
            j = i
            while j < n:
                if text[j] == "\n":
                    k = j - 1
                    bs = 0
                    while k >= i and text[k] == "\\":
                        bs += 1
                        k -= 1
                    if bs % 2 == 0:
                        break
                j += 1
            _blank(buf, kind, i, j, COMMENT)
            i = j
            continue
        if c == '"' or c == "'":
            q = c
            j = i + 1
            while j < n:
                ch = text[j]
                if ch == "\\":
                    j += 2
                    continue
                if ch == q:
                    j += 1
                    break
                if ch == "\n":          # unterminated: do not eat the newline
                    break
                j += 1
            j = min(j, n)
            _blank(buf, kind, i, j, STRING)
            strings.append((i, j))
            i = j
            continue
        i += 1
    return "".join(buf), kind, strings


def restore_inline_asm(
    text: str, masked: str, kind: list[int], strings: list[tuple[int, int]]
) -> tuple[str, list[int]]:
    """Turn string literals inside `__asm__(...)` back into code.

    An inline-asm string is assembled into the payload, so `.word 0x164f83`
    inside it is a live address, not documentation.  Upstream extract_addrs.py
    applies the same rule (it calls it `asm_strings()`).
    """
    if not strings:
        return masked, kind
    buf = list(masked)
    for m in _ASM_OPEN.finditer(masked):
        depth = 0
        j = m.end() - 1               # position of the opening '('
        while j < len(masked):
            ch = masked[j]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        a, b = m.end(), min(j + 1, len(masked))
        for s, e in strings:
            if a <= s < b:
                for k in range(s, e):
                    buf[k] = text[k]
                    kind[k] = CODE
    return "".join(buf), kind


def mask_asm(text: str) -> tuple[str, list[int]]:
    """Blank assembler comments and string contents (ARM/GNU syntax)."""
    n = len(text)
    buf = list(text)
    kind = [CODE] * n
    i = 0
    while i < n:
        c = text[i]
        if c == '"':                   # .ascii/.asciz payload: text, not code
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == '"':
                    j += 1
                    break
                if text[j] == "\n":
                    break
                j += 1
            _blank(buf, kind, i, min(j, n), STRING)
            i = min(j, n)
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            j = n if j < 0 else j
            _blank(buf, kind, i, j, COMMENT)
            i = j
            continue
        if c == "@":                   # ARM comment, anywhere on the line
            j = text.find("\n", i)
            j = n if j < 0 else j
            _blank(buf, kind, i, j, COMMENT)
            i = j
            continue
        if c == "#":
            ls = text.rfind("\n", 0, i) + 1
            if text[ls:i].strip() == "":        # first non-space char on line
                eol = text.find("\n", i)
                eol = n if eol < 0 else eol
                rest = text[i + 1:eol].lstrip()
                # keep cpp directives and bare numeric line-markers; everything
                # else on a line of its own is an assembler comment.  A `#`
                # after real code is never touched (ARM immediate prefix).
                line_marker = re.match(
                    r"(?:0[xX][0-9a-fA-F]+|\d+)\s*(?:\"[^\"]*\"\s*)?$", rest)
                if not _CPP_DIRECTIVE.match(rest) and not line_marker:
                    _blank(buf, kind, i, eol, COMMENT)
                    i = eol
                    continue
        i += 1
    return "".join(buf), kind


# ---------------------------------------------------------------------------
# address universe
# ---------------------------------------------------------------------------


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


def match_address(value: int, addrs: dict[int, str], thumb: bool) -> int | None:
    """Return the v1.2 address this literal denotes, or None.

    `value | 1` (Thumb function pointer) resolves to the even address in the
    universe.  Only odd values are normalised, and the even address must still be
    a real universe member, so a mask/colour constant cannot leak in.
    """
    if value in addrs:
        return value
    if thumb and (value & 1) and (value & ~1) in addrs:
        return value & ~1
    return None


# ---------------------------------------------------------------------------
# scan
# ---------------------------------------------------------------------------


def mask_file(path: Path) -> tuple[str, str, list[int], list[tuple[int, int]]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix == ".S":
        masked, kind = mask_asm(text)
        return text, masked, kind, []
    masked, kind, strings = mask_c(text)
    masked, kind = restore_inline_asm(text, masked, kind, strings)
    return text, masked, kind, strings


def snippet(line: str, col: int, width: int = 64) -> str:
    a = max(0, col - width // 2)
    b = min(len(line), col + width // 2)
    s = line[a:b].replace("\t", " ").strip()
    return ("…" if a > 0 else "") + s + ("…" if b < len(line) else "")


def scan_tree(
    tree: Path, addrs: dict[int, str], thumb: bool, include_skipped: bool
) -> tuple[int, list[dict]]:
    """Return (non-skipped file count, records).

    A record is one address-universe (or Thumb) match, including matches that
    were suppressed because they sit in a string/comment/whitelist file.
    """
    src = tree / "src"
    files = 0
    records: list[dict] = []
    for p in sorted(src.rglob("*")):
        if not p.is_file() or p.suffix not in EXTENSIONS:
            continue
        rel = p.relative_to(tree).as_posix()
        skipped = rel in SKIP_FILES
        if skipped and not include_skipped:
            continue
        if not skipped:
            files += 1
        text, masked, kind, _ = mask_file(p)
        raw_lines = text.split("\n")
        offset = 0                       # absolute offset in the file
        for ln, line in enumerate(raw_lines, 1):
            for m in LITERAL.finditer(line):
                v = int(m.group(1), 16)
                pos = offset + m.start()
                matched = match_address(v, addrs, thumb)
                if matched is None:
                    continue
                if skipped:
                    verdict = "白名单"
                elif kind[pos] == STRING:
                    verdict = "字符串"
                elif kind[pos] == COMMENT:
                    verdict = "注释"
                else:
                    verdict = "地址"
                records.append({
                    "file": rel,
                    "line": ln,
                    "value": v,
                    "matched": matched,
                    "verdict": verdict,
                    "context": snippet(line, m.start()),
                })
            offset += len(line) + 1
    return files, records


def main() -> int:
    # the --explain verdicts are Chinese; keep them readable when piped to a file
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    here = Path(__file__).resolve().parent
    nova = here.parent.parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", default=str(nova / "build/gx9"))
    ap.add_argument("--union", default=str(nova / "out/gx9_port/gx9_addrmap_union.tsv"))
    ap.add_argument("--report", default=str(nova / "out/gx9_sdk_report.json"))
    ap.add_argument("--max-print", type=int, default=25)
    ap.add_argument("--explain", action="store_true",
                    help="print every match with file:line, context and verdict "
                         "(地址/字符串/注释/白名单)")
    ap.add_argument("--max-explain", type=int, default=0,
                    help="cap --explain lines (0 = all)")
    ap.add_argument("--no-thumb", action="store_true",
                    help="exact match only; do not resolve addr|1 Thumb pointers "
                         "(old-gate parity)")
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

    thumb = not a.no_thumb
    files, records = scan_tree(tree, addrs, thumb, include_skipped=a.explain)

    hits = [r for r in records if r["verdict"] == "地址"]
    by_addr: dict[int, list[str]] = {}
    for r in hits:
        by_addr.setdefault(r["matched"], []).append(f"{r['file']}:{r['line']}")

    total = len(hits)
    print(f"check_literals: scanned {files} files under {src}")
    print(f"check_literals: address universe {len(addrs)} (union map + SDK catalog)")
    print(f"check_literals: {total} raw v1.2 literal(s) at {len(by_addr)} distinct address(es) remain")
    if total:
        for i, (addr, where) in enumerate(sorted(by_addr.items(), key=lambda kv: -len(kv[1]))):
            if i >= a.max_print:
                print(f"  ... {len(by_addr) - a.max_print} more addresses")
                break
            print(f"  {addr:#09x}  x{len(where):<3} {', '.join(where[:4])}"
                  + (f" (+{len(where) - 4})" if len(where) > 4 else ""))
        print("check_literals: REFUSED -- these call sites still target the GX80 image")
    else:
        print("check_literals: OK -- no raw v1.2 firmware address left in src/")

    if a.explain:
        print()
        print(f"check_literals: --explain {len(records)} match(es): "
              f"地址 {total} / 字符串 {sum(r['verdict'] == '字符串' for r in records)} / "
              f"注释 {sum(r['verdict'] == '注释' for r in records)} / "
              f"白名单 {sum(r['verdict'] == '白名单' for r in records)}")
        limit = a.max_explain if a.max_explain > 0 else len(records)
        for i, r in enumerate(records):
            if i >= limit:
                print(f"  ... {len(records) - limit} more")
                break
            thumb_note = ""
            if r["verdict"] == "地址" and r["value"] != r["matched"]:
                thumb_note = f" (Thumb {r['value']:#x} = {r['matched']:#x}|1)"
            print(f"  {r['file']}:{r['line']}: {r['context']} → {r['verdict']}{thumb_note}")

    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
