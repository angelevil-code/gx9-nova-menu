#!/usr/bin/env python3
"""export_table.py -- the EN/ZH ledger of every visible string, for the report.

Reads two inventory JSONs (built with inventory.py: one against the navv19 pack, one against the
new pack) and writes a TSV with one row per visible (English, kind):

    kind  english  zh  before  after  where

`before`/`after` are "zh"/"en" -- what the screen shows with the old / new pack.  259 unique
English strings (260 (en,kind) rows; "Value encoding unproven: not opened" is both a help line and
a toast).  This is the audit trail behind the report's counts.

usage:
  python3 port/gx9/i18n-navy/inventory.py --json out/i18n-navy/inventory.json
  python3 port/gx9/i18n-navy/inventory.py --pack out/NOVALANG_NAVV19_ZH.BIN \
          --json out/i18n-navy/inventory-zh.json
  python3 port/gx9/i18n-navy/export_table.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORK = ROOT / "out" / "i18n-navy"
BEFORE = WORK / "inventory.json"
AFTER = WORK / "inventory-zh.json"
OUT = HERE / "visible-strings.tsv"


def main() -> int:
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    after = json.loads(AFTER.read_text(encoding="utf-8"))
    old = {(v["en"], v["kind"]): v for v in before["visible"]}
    new = {(v["en"], v["kind"]): v for v in after["visible"]}
    rows = []
    for key in sorted(new):
        en, kind = key
        n = new[key]
        b = old.get(key, {})
        rows.append((kind, en, n["zh"] or "", "zh" if b.get("zh") else "en",
                     "zh" if n["zh"] else "en", n["where"]))
    OUT.write_text("# visible strings of port/gx9/navv19, EN -> ZH\n"
                   "# before = out/NOVALANG_NAVV19.BIN, after = out/NOVALANG_NAVV19_ZH.BIN\n"
                   "kind\tenglish\tzh\tbefore\tafter\twhere\n" +
                   "\n".join("\t".join(r) for r in rows) + "\n", encoding="utf-8")
    olds = sum(1 for r in rows if r[3] == "zh")
    news = sum(1 for r in rows if r[4] == "zh")
    print("%s: %d rows, translated before %d, after %d, added %d" %
          (OUT, len(rows), olds, news, news - olds))
    return 0


if __name__ == "__main__":
    sys.exit(main())
