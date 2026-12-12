#!/usr/bin/env python3
"""inventory_lut.py -- user-visible string inventory for one navv3x tree (read-only).

Same derivation as inventory.py, but parameterised by version and with the 2026-12-12 question:
which visible strings does the CURRENT zh pack (the 122-entry navv19 one) still leave in English,
split into "product copy this round must translate" and "camera row labels/values (the 150-item
canon set the navv19 round documented as out of budget)".

Sources of the visible set (not a grep):
  nav_pages_v8.c   PAGES[] titles, R_*[] rows (label, help), V_*[] value lists
  page0_page.c     P0_TITLE / P0_H_* help defines
  pages_v11.c      P9_TITLE / P9_H_* help defines, V22_EXIT_LABEL / V22_EXIT_HELP
  p23_page.c       p23 titles / help
  ui.c             NAV_L/EDT_L hint words, ui_draw_exit_notice strings
  navanav.c        nav_toast_show(...) literals
  whitelist.c      wl_help() / wl_toast()
Camera field labels and values (page0_fields.h / page9_fields.h / p23_fields.h) are counted
separately as "camera field" and are NOT part of this round's must-list.

usage: python3 port/gx9/i18n-navy/inventory_lut.py [--nav port/gx9/navv34] [--pack ...] [--json ...]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

from inventory import fnv, literals, read_pack  # noqa: E402

F_TITLE = ["F_LG"]
F_LABEL = ["F_ROW", "F_XS"]
F_VALUE = ["F_LG", "F_SM"]          # ui.c draws F_MDB in rows; i18n borrows the F_MD pack, but
F_VALUE += ["F_MD"]                  # the pack itself must carry the glyphs, so list F_MD too
F_SM = ["F_SM"]


def quoted(s: str) -> list[str]:
    return re.findall(r'"((?:[^"\\]|\\.)*)"', s)


def nav_pages(nav: Path) -> list[dict]:
    src = (nav / "nav_pages_v8.c").read_text(encoding="utf-8", errors="replace")
    vis = []

    def add(en, kind, fonts, where, note=""):
        vis.append(dict(en=en, kind=kind, fonts=fonts, where=where, note=note))

    for m in re.finditer(r'^    \{ "([^"]+)", NA\(R_\w+\)', src, re.M):
        add(m.group(1), "title", F_TITLE, "nav_pages_v8.c:PAGES", "page title, F_LG")
    for m in re.finditer(r"static const char \*const (V_\w+)\[\] = \{(.*?)\};", src, re.S):
        for v in quoted(m.group(2)):
            add(v, "value", F_VALUE, "nav_pages_v8.c:%s" % m.group(1), "choice value")
    for m in re.finditer(r'^    \{ "((?:[^"\\]|\\.)*)",\s*(0|HELP_PREVIEW|"(?:[^"\\]|\\.)*"),\s*NA\((V_\w+)\)',
                         src, re.M):
        add(m.group(1), "label", F_LABEL, "nav_pages_v8.c:row", "row label, F_ROW + caption F_XS")
        h = m.group(2).strip()
        if h.startswith('"'):
            add(h[1:-1], "help", F_SM, "nav_pages_v8.c:row", "preview-card help, F_SM")
        elif h == "HELP_PREVIEW":
            mm = re.search(r'#define HELP_PREVIEW "([^"]+)"', src)
            if mm:
                add(mm.group(1), "help", F_SM, "nav_pages_v8.c:HELP_PREVIEW", "preview help, F_SM")
    return vis


def footer_page(nav: Path, fname: str, defs: list[tuple[str, str, str, list[str]]]) -> list[dict]:
    src = (nav / fname).read_text(encoding="utf-8", errors="replace")
    vis = []
    for name, pat, kind, fonts in defs:
        m = re.search(pat, src)
        if m:
            vis.append(dict(en=m.group(1), kind=kind, fonts=fonts, where="%s:%s" % (fname, name),
                            note="page footer"))
    return vis


def page0_page(nav: Path) -> list[dict]:
    return footer_page(nav, "page0_page.c", [
        ("P0_TITLE", r'#define P0_TITLE "([^"]+)"', "title", F_TITLE)] +
        [(n, r'#define %s\s+"([^"]+)"' % n, "help", F_SM) for n in
         ("P0_H_REAL", "P0_H_UNK", "P0_H_GATE", "P0_H_NONE", "P0_H_AUTO")])


def pages_v11(nav: Path) -> list[dict]:
    return footer_page(nav, "pages_v11.c", [
        ("P9_TITLE", r'#define P9_TITLE "([^"]+)"', "title", F_TITLE),
        ("V22_EXIT_LABEL", r'#define V22_EXIT_LABEL "([^"]+)"', "label", F_LABEL),
        ("V22_EXIT_HELP", r'#define V22_EXIT_HELP\s+"([^"]+)"', "help", F_SM)] +
        [(n, r'#define %s\s+"([^"]+)"' % n, "help", F_SM) for n in
         ("P9_H_REAL", "P9_H_UNK", "P9_H_GATE", "P9_H_NONE", "P9_H_OFF")])


def p23_page(nav: Path) -> list[dict]:
    src = (nav / "p23_page.c").read_text(encoding="utf-8", errors="replace")
    vis = [dict(en=v, kind="title", fonts=F_TITLE, where="p23_page.c:p23_title", note="pages 2/3")
           for v in re.findall(r'return "(Camera\d?)";', src)]
    m = re.search(r'const char \*p23_help\(void\) \{ return "([^"]+)"; \}', src)
    if m:
        vis.append(dict(en=m.group(1), kind="help", fonts=F_SM, where="p23_page.c:p23_help",
                        note="pages 2/3 help"))
    return vis


def whitelist(nav: Path) -> list[dict]:
    src = (nav / "whitelist.c").read_text(encoding="utf-8", errors="replace")
    vis = []
    for fn, kind in (("wl_help", "help"), ("wl_toast", "toast")):
        m = re.search(r"const char \*%s\(int klass\)\s*\{(.*?)\n\}" % fn, src, re.S)
        if not m:
            continue
        for v in quoted(m.group(1)):
            vis.append(dict(en=v, kind=kind, fonts=F_SM, where="whitelist.c:%s" % fn,
                            note="whitelist class text"))
    return vis


def navanav(nav: Path) -> list[dict]:
    src = (nav / "navanav.c").read_text(encoding="utf-8", errors="replace")
    vis = []
    for m in re.finditer(r"nav_toast_show\((.*?)\);", src, re.S):
        for v in quoted(m.group(1)):
            vis.append(dict(en=v, kind="toast", fonts=F_SM,
                            where="navanav.c:%d" % (src[:m.start()].count("\n") + 1),
                            note="hint-row toast"))
    return vis


def navanav_notice(nav: Path) -> list[dict]:
    """navv22's release notice: navanav.c passes the two lines, ui.c draws the other two."""
    src = (nav / "navanav.c").read_text(encoding="utf-8", errors="replace")
    vis = []
    for m in re.finditer(r"ui_draw_exit_notice\((.*?)\);", src, re.S):
        for v in quoted(m.group(1)):
            vis.append(dict(en=v, kind="title", fonts=F_TITLE,
                            where="navanav.c:%d" % (src[:m.start()].count("\n") + 1),
                            note="release notice line 1 (F_LG)"))
    for v in re.findall(r'\bp = "(Restored: [^"]+)"', src):
        vis.append(dict(en=v, kind="title", fonts=["F_MD"], where="navanav.c:notice_paint",
                        note="release notice line 2 (F_MDB -> F_MD pack)"))
    return vis


def ui_c(nav: Path) -> list[dict]:
    src = (nav / "ui.c").read_text(encoding="utf-8", errors="replace")
    vis = []
    for arr in ("NAV_L", "EDT_L"):
        m = re.search(r"static const char \*const %s\[\d+\] = \{(.*?)\};" % arr, src, re.S)
        if m:
            for v in quoted(m.group(1)):
                vis.append(dict(en=v, kind="hint", fonts=F_SM, where="ui.c:%s" % arr,
                                note="hint row word"))
    m = re.search(r"void ui_draw_exit_notice\((.*?)\n\}", src, re.S)
    if m:
        for v in quoted(m.group(1)):
            vis.append(dict(en=v, kind="title" if len(v) < 20 else "help",
                            fonts=F_TITLE if len(v) < 20 else F_SM,
                            where="ui.c:ui_draw_exit_notice", note="release notice"))
    return vis


def camera_fields(nav: Path) -> list[dict]:
    vis = []
    for fname, prefix in (("page0_fields.h", "p0"), ("page9_fields.h", "p9")):
        src = (nav / fname).read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"static const char \*const (%s_nm_\w+)\[\d+\] = \{(.*?)\};" % prefix,
                             src, re.S):
            for v in quoted(m.group(2)):
                vis.append(dict(en=v, kind="value", fonts=F_VALUE, where=fname + ":" + m.group(1)))
        for m in re.finditer(r'%s_nm_\w+\s*,\s*"((?:[^"\\]|\\.)*)"' % prefix, src):
            vis.append(dict(en=m.group(1), kind="label", fonts=F_LABEL, where=fname + ":row"))
    src = (nav / "p23_fields.h").read_text(encoding="utf-8", errors="replace")
    for m in re.finditer(r'\{ "((?:[^"\\]|\\.)*)"\s*,\s*0x[0-9A-Fa-f]{4} \}', src):
        vis.append(dict(en=m.group(1), kind="label", fonts=F_LABEL, where="p23_fields.h:row"))
    for m in re.finditer(r'\{ "((?:[^"\\]|\\.)*)"\s*,\s*-1 \}', src):
        vis.append(dict(en=m.group(1), kind="value", fonts=F_VALUE, where="p23_fields.h:row"))
    return vis


def dedup(vis: list[dict]) -> list[dict]:
    seen = {}
    for v in vis:
        k = (v["en"], v["kind"])
        if k in seen:
            if v["where"] not in seen[k]["where"]:
                seen[k]["where"] += ", " + v["where"]
        else:
            seen[k] = dict(v)
    return sorted(seen.values(), key=lambda v: (v["kind"], v["en"]))


def build(nav: Path) -> tuple[list[dict], list[dict]]:
    must = []
    must += nav_pages(nav) + page0_page(nav) + pages_v11(nav) + p23_page(nav)
    must += whitelist(nav) + navanav(nav) + ui_c(nav) + navanav_notice(nav)
    return dedup(must), dedup(camera_fields(nav))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--nav", default=str(ROOT / "port" / "gx9" / "navv34"))
    ap.add_argument("--pack", default=str(ROOT / "out" / "NOVALANG_NAVV19_ZH.BIN"))
    ap.add_argument("--json", default=str(ROOT / "out" / "i18n-lut" / "inventory.json"))
    a = ap.parse_args()
    nav = Path(a.nav)
    pack = read_pack(Path(a.pack))
    must, cam = build(nav)
    for v in must + cam:
        v["id"] = "0x%08x" % fnv(v["en"])
        v["zh"] = pack.get(fnv(v["en"]), "")
    out = dict(nav=str(nav), pack=a.pack, must=must, camera=cam)
    Path(a.json).parent.mkdir(parents=True, exist_ok=True)
    Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    miss = [v for v in must if not v["zh"]]
    print("%s: must-strings %d (translated %d, missing %d); camera field strings %d (missing %d)"
          % (nav.name, len(must), len(must) - len(miss), len(miss), len(cam),
             sum(1 for v in cam if not v["zh"])))
    for v in miss:
        print("  %-58r %-6s %-12s %s" % (v["en"], v["kind"], ",".join(v["fonts"]), v["where"]))
    print("json: %s" % a.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
