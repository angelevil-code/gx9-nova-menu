#!/usr/bin/env python3
"""inventory.py -- the user-visible string inventory of port/gx9/navv19 (read-only).

Three jobs:

  1. scan EVERY C string literal in port/gx9/navv19/*.c/*.h with a real lexer (comments and char
     constants are not strings; escapes are decoded), record file:line + enclosing function;
  2. build the VISIBLE set from the page model (nav_pages_v8.c tables, the generated
     page0/page9/p23 field headers) and from the explicit title/help/toast functions, then attach
     to each visible string the font(s) the renderer draws it in and whether the 86-entry navv19
     pack already translates it;
  3. report the visible strings that are NOT translated, grouped by kind, and count the literals
     that are NOT visible (log fields, CFG keys, paths, evidence names) -- those must stay English
     ASCII.

The visible set is deliberately derived from the model, not from a grep: a label that only exists
in a generated header is still drawn, and a log field (e.g. " unproven=") is a literal but must
never be translated.

usage: python3 port/gx9/i18n-navy/inventory.py [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
NAV = ROOT / "port" / "gx9" / "navv19"
PACK = ROOT / "out" / "NOVALANG_NAVV19.BIN"
TEXT_EXT = (".c", ".h")

# font sets, exactly as mklang.py's @font lines need them
F_TITLE = ["F_LG"]
F_LABEL = ["F_ROW", "F_XS"]
F_VALUE = ["F_MD", "F_LG", "F_SM"]
F_SM = ["F_SM"]


# --------------------------------------------------------------------------- C string lexer
def literals(path: Path):
    """(value, line, func) for every C string literal; comments/char constants skipped."""
    text = path.read_text(encoding="utf-8", errors="replace")
    out, i, n = [], 0, len(text)
    line = 1
    func = ""
    while i < n:
        c = text[i]
        if c == "\n":
            line += 1
            i += 1
        elif c == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif c == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            line += text.count("\n", i, j)
            i = j
        elif c == "'":                      # char constant: skip, do not mistake for a string
            i += 1
            while i < n and text[i] != "'":
                if text[i] == "\\":
                    i += 1
                if i < n and text[i] == "\n":
                    line += 1
                i += 1
            i += 1
        elif c == '"':
            start_line = line
            j = i + 1
            buf = []
            while j < n and text[j] != '"':
                if text[j] == "\\" and j + 1 < n:
                    e = text[j + 1]
                    mapping = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"',
                               "0": "\0", "a": "\a", "b": "\b", "f": "\f", "v": "\v"}
                    if e in mapping:
                        buf.append(mapping[e])
                        j += 2
                        continue
                    if e == "x":
                        m = re.match(r"[0-9a-fA-F]{1,2}", text[j + 2:])
                        if m:
                            buf.append(chr(int(m.group(0), 16)))
                            j += 2 + len(m.group(0))
                            continue
                    buf.append(e)           # unknown escape: keep the character (e.g. \')
                    j += 2
                    continue
                if text[j] == "\n":
                    line += 1
                buf.append(text[j])
                j += 1
            out.append(("".join(buf), start_line, func))
            i = j + 1
        else:
            # remember the enclosing function: 'name(' at the start of a line after a type
            if c.isalpha() or c == "_":
                m = re.match(r"[A-Za-z_]\w*", text[i:])
                if m:
                    name = m.group(0)
                    k = i + len(name)
                    while k < n and text[k] in " \t":
                        k += 1
                    if k < n and text[k] == "(" and text.rfind("\n", 0, i) >= 0:
                        head = text[text.rfind("\n", 0, i) + 1:i]
                        if head.strip() and not head.lstrip().startswith(("#", "//", "*")):
                            func = name
                    i += len(name)
                    continue
            i += 1
    return out


# --------------------------------------------------------------------------- pack text table
def read_pack(path: Path) -> dict[str, str]:
    d = path.read_bytes()
    if d[:4] != b"NLNG":
        raise SystemExit("not NLNG: %s" % path)
    _ver, cnt = struct.unpack_from("<HH", d, 4)
    blocks = []
    for i in range(cnt):
        o = 8 + 44 * i
        code = d[o:o + 4].split(b"\0")[0].decode("ascii")
        off, size = struct.unpack_from("<II", d, o + 4)
        blocks.append((code, off, size))
    zhs = [b for b in blocks if b[0] == "zh"]
    if not zhs:
        return {}
    _code, off, size = zhs[0]
    A = d[off:off + size]
    if A[:4] != b"LBLK":
        raise SystemExit("bad LBLK")
    ns, _np, sb = struct.unpack_from("<III", A, 4)
    text = A[16 + ns * 8:]
    out = {}
    for i in range(ns):
        sid, toff = struct.unpack_from("<II", A, 16 + i * 8)
        end = text.find(b"\0", toff)
        out[sid] = text[toff:end].decode("utf-8")
    return out


def fnv(s: str) -> int:
    h = 0x811C9DC5
    for b in s.encode("utf-8"):
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h


# --------------------------------------------------------------------------- visible model
def quoted(s: str):
    return re.findall(r'"((?:[^"\\]|\\.)*)"', s)


def nav_pages() -> list[dict]:
    src = (NAV / "nav_pages_v8.c").read_text(encoding="utf-8", errors="replace")
    vis: list[dict] = []

    def add(en, kind, fonts, where, note=""):
        vis.append(dict(en=en, kind=kind, fonts=fonts, where=where, note=note))

    # page titles
    for m in re.finditer(r'^    \{ "([^"]+)", NA\(R_\w+\)', src, re.M):
        add(m.group(1), "title", F_TITLE, "nav_pages_v8.c:PAGES", "page title, F_LG")
    # values arrays
    for m in re.finditer(r"static const char \*const (V_\w+)\[\] = \{(.*?)\};", src, re.S):
        for v in quoted(m.group(2)):
            add(v, "value", F_VALUE, "nav_pages_v8.c:%s" % m.group(1), "choice value")

    def help_text(tok: str) -> str:
        tok = tok.strip()
        if tok == "0":
            return ""
        if tok == "HELP_PREVIEW":
            return "Preview only: does not change the camera"
        return tok[1:-1]

    # rows: label + help + value-array name
    for m in re.finditer(r'^    \{ "((?:[^"\\]|\\.)*)",\s*(0|HELP_PREVIEW|"(?:[^"\\]|\\.)*"),\s*NA\((V_\w+)\)',
                         src, re.M):
        add(m.group(1), "label", F_LABEL, "nav_pages_v8.c:row", "row label, F_ROW + caption F_XS")
        h = help_text(m.group(2))
        if h:
            add(h, "help", F_SM, "nav_pages_v8.c:row", "preview-card help, F_SM")
    return vis


def gen_fields(fname: str, prefix: str, nm_re: str, row_re: str) -> list[dict]:
    src = (NAV / fname).read_text(encoding="utf-8", errors="replace")
    vis: list[dict] = []
    for m in re.finditer(nm_re, src, re.S):
        for v in quoted(m.group(1)):
            vis.append(dict(en=v, kind="value", fonts=F_VALUE, where="%s:%s" % (fname, m.group(0)[:24]),
                            note="camera row value"))
    for m in re.finditer(row_re, src):
        vis.append(dict(en=m.group(1), kind="label", fonts=F_LABEL, where="%s:%s" % (fname, prefix),
                        note="camera row label"))
    return vis


def page0_page() -> list[dict]:
    src = (NAV / "page0_page.c").read_text(encoding="utf-8", errors="replace")
    vis = []
    for name, pat, kind, fonts in [
        ("P0_TITLE", r'#define P0_TITLE "([^"]+)"', "title", F_TITLE),
        ("P0_H_REAL", r'#define P0_H_REAL\s+"([^"]+)"', "help", F_SM),
        ("P0_H_UNK", r'#define P0_H_UNK\s+"([^"]+)"', "help", F_SM),
        ("P0_H_GATE", r'#define P0_H_GATE\s+"([^"]+)"', "help", F_SM),
        ("P0_H_NONE", r'#define P0_H_NONE\s+"([^"]+)"', "help", F_SM),
        ("P0_H_AUTO", r'#define P0_H_AUTO\s+"([^"]+)"', "help", F_SM),
    ]:
        m = re.search(pat, src)
        if m:
            vis.append(dict(en=m.group(1), kind=kind, fonts=fonts, where="page0_page.c:%s" % name,
                            note="camera page 0"))
    return vis


def pages_v11() -> list[dict]:
    src = (NAV / "pages_v11.c").read_text(encoding="utf-8", errors="replace")
    vis = []
    for name, pat, kind, fonts in [
        ("P9_TITLE", r'#define P9_TITLE "([^"]+)"', "title", F_TITLE),
        ("P9_H_REAL", r'#define P9_H_REAL\s+"([^"]+)"', "help", F_SM),
        ("P9_H_UNK", r'#define P9_H_UNK\s+"([^"]+)"', "help", F_SM),
        ("P9_H_GATE", r'#define P9_H_GATE\s+"([^"]+)"', "help", F_SM),
        ("P9_H_NONE", r'#define P9_H_NONE\s+"([^"]+)"', "help", F_SM),
        ("P9_H_OFF", r'#define P9_H_OFF\s+"([^"]+)"', "help", F_SM),
    ]:
        m = re.search(pat, src)
        if m:
            vis.append(dict(en=m.group(1), kind=kind, fonts=fonts, where="pages_v11.c:%s" % name,
                            note="camera page 9"))
    return vis


def p23_page() -> list[dict]:
    src = (NAV / "p23_page.c").read_text(encoding="utf-8", errors="replace")
    vis = []
    for v in re.findall(r'return "(Camera\d?)";', src):
        vis.append(dict(en=v, kind="title", fonts=F_TITLE, where="p23_page.c:p23_title",
                        note="camera pages 2/3"))
    m = re.search(r'const char \*p23_help\(void\) \{ return "([^"]+)"; \}', src)
    if m:
        vis.append(dict(en=m.group(1), kind="help", fonts=F_SM, where="p23_page.c:p23_help",
                        note="pages 2/3 preview help"))
    return vis


def whitelist() -> list[dict]:
    src = (NAV / "whitelist.c").read_text(encoding="utf-8", errors="replace")
    vis = []
    for fn, kind in (("wl_help", "help"), ("wl_toast", "toast")):
        m = re.search(r"const char \*%s\(int klass\)\s*\{(.*?)\n\}" % fn, src, re.S)
        if not m:
            continue
        for v in quoted(m.group(1)):
            vis.append(dict(en=v, kind=kind, fonts=F_SM, where="whitelist.c:%s" % fn,
                            note="whitelist class text"))
    # wl_class_name is the LOG token (kept English on purpose) -- recorded separately
    return vis


def navanav() -> list[dict]:
    src = (NAV / "navanav.c").read_text(encoding="utf-8", errors="replace")
    vis = []
    for m in re.finditer(r'nav_toast_show\((.*?)\);', src, re.S):
        for v in quoted(m.group(1)):
            vis.append(dict(en=v, kind="toast", fonts=F_SM, where="navanav.c:nav_toast_show(%d)" % (
                src[:m.start()].count("\n") + 1), note="hint-row toast"))
    return vis


def ui_c() -> list[dict]:
    src = (NAV / "ui.c").read_text(encoding="utf-8", errors="replace")
    vis = []
    for arr in ("NAV_L", "EDT_L"):
        m = re.search(r"static const char \*const %s\[\d+\] = \{(.*?)\};" % arr, src, re.S)
        if m:
            for v in quoted(m.group(1)):
                vis.append(dict(en=v, kind="hint", fonts=F_SM, where="ui.c:%s" % arr,
                                note="hint row word"))
    for v in re.findall(r'return "(AUTO)";', src):
        vis.append(dict(en=v, kind="value", fonts=F_VALUE, where="ui.c:value_of",
                        note="0x1A raw 0x08 has no list entry; shown as AUTO"))
    return vis


def build_visible() -> list[dict]:
    vis = []
    vis += nav_pages()
    vis += gen_fields("page0_fields.h", "P0F", r"static const char \*const (p0_nm_\w+)\[\d+\] = \{(.*?)\};",
                      r'p0_nm_\w+\s*,\s*"((?:[^"\\]|\\.)*)"')
    vis += gen_fields("page9_fields.h", "P9F", r"static const char \*const (p9_nm_\w+)\[\d+\] = \{(.*?)\};",
                      r'p9_nm_\w+\s*,\s*"((?:[^"\\]|\\.)*)"')
    # p23 labels: every { "label", 0xNNNN } row
    src = (NAV / "p23_fields.h").read_text(encoding="utf-8", errors="replace")
    for m in re.finditer(r'\{ "((?:[^"\\]|\\.)*)"\s*,\s*0x[0-9A-Fa-f]{4} \}', src):
        vis.append(dict(en=m.group(1), kind="label", fonts=F_LABEL, where="p23_fields.h:row",
                        note="camera pages 2/3 row label"))
    vis += page0_page() + pages_v11() + p23_page() + whitelist() + navanav() + ui_c()

    # de-duplicate by (English, kind); the same string may be drawn at several places
    seen = {}
    for v in vis:
        k = (v["en"], v["kind"])
        if k in seen:
            seen[k]["where"] += ", " + v["where"]
        else:
            seen[k] = dict(v)
    return sorted(seen.values(), key=lambda v: (v["kind"], v["en"]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=str(HERE / "out" / "inventory.json"))
    ap.add_argument("--pack", default=str(PACK))
    a = ap.parse_args()
    pack_path = Path(a.pack)
    packs = read_pack(pack_path)
    trans = {sid: t for sid, t in packs.items()}          # id -> Chinese

    visible = build_visible()
    for v in visible:
        sid = fnv(v["en"])
        v["id"] = "0x%08x" % sid
        v["zh"] = trans.get(sid, "")

    # all literals, for the "not visible" side of the ledger
    all_lits = []
    for p in sorted(NAV.glob("*")):
        if p.suffix not in TEXT_EXT:
            continue
        for val, line, func in literals(p):
            all_lits.append(dict(en=val, file=p.name, line=line, func=func))
    vis_keys = {v["en"] for v in visible}

    # a visible key may be a substring of a literal (e.g. the LUT toast comes from wl_toast());
    # classify a literal as visible when it equals a visible key OR is one of the known ternary
    # fragments already collected.  Everything else is log/CFG/path/internal.
    non_vis = [l for l in all_lits if l["en"] not in vis_keys]

    # logging-side literals: those handed to the evidence builders.  Their contract is ASCII.
    log_funcs = ("sb_s", "sb_d", "sb_x2", "sb_x8", "put_s", "put_hex", "p_file_write",
                 "cfg_num", "cfg_str", "lut_log_one", "ev_put", "p0_evt", "p9_evt", "p23_ev")
    log_lits = [l for l in all_lits if any(re.search(r"\b%s\b" % re.escape(f), l["func"]) for f in log_funcs)]

    summary = dict(
        pack=dict(path=str(pack_path), bytes=pack_path.stat().st_size,
                  sha256=__import__("hashlib").sha256(pack_path.read_bytes()).hexdigest(),
                  strings=len(packs)),
        literals_total=len(all_lits),
        literals_non_visible=len(non_vis),
        visible_total=len(visible),
        visible_covered=sum(1 for v in visible if v["zh"]),
        visible_missing=sum(1 for v in visible if not v["zh"]),
    )
    out = dict(summary=summary, visible=visible, non_visible=non_vis)
    Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    print("visible strings        %d" % summary["visible_total"])
    print("  already translated   %d" % summary["visible_covered"])
    print("  missing              %d" % summary["visible_missing"])
    print("C literals (all)       %d   non-visible %d" % (len(all_lits), len(non_vis)))
    print("  non-ASCII literals   %d" % sum(1 for l in all_lits if any(ord(c) > 127 for c in l["en"])))
    by = {}
    for v in visible:
        if not v["zh"]:
            by.setdefault(v["kind"], []).append(v)
    for kind in sorted(by):
        print("\n-- missing %s (%d)" % (kind, len(by[kind])))
        for v in by[kind]:
            print("  %-58r %s" % (v["en"], v["where"]))
    print("\njson: %s" % a.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
