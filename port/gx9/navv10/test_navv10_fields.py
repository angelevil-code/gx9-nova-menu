#!/usr/bin/env python3
"""test_navv10_fields.py -- page0_fields.h is the analysis artefact, field for field.

WHAT THIS PROVES (and what it deliberately does not)
  It re-reads the two inputs INDEPENDENTLY of the generator's Python objects -- items.json with its
  own parser, and repo/developer/src/natmenu_table.inc with its own regex -- and compares them with
  the C header the compiler actually sees.  So a hand edit of page0_fields.h, a stale header, or a
  generator bug that silently drops a row all fail here, not on the camera.

    A  the model's shape: 32 rows, 24 with a field, 22 committable, 2 gate-only, 8 with no field,
       6 bitfields, 9 rows whose item has no sub table
    B  per row: item id, kind, bit, width, absolute address, gate flag, evidence grade, and the
       sub value table IN ITS OWN ORDER
    C  the addresses are inside the mirror window and aligned for their width; bitfields are 4-byte
       reads with a bit in 0..31; a bit number collides only between rows that really share a word
    D  the labels: never invented -- items.json's name, or "Item 0xNNNN" for the four GX9-only ids
    E  the value names: present ONLY where the GX80 model's raw value sequence is identical, and
       then every name is a GX59... a GX9-plausible ASCII string; absent (raw hex at run time)
       everywhere else.  Recomputed from natmenu_table.inc, not trusted from the header.
    F  the header's P0_JSON_SHA256 is the sha256 of the items.json on disk right now.

usage: python port/gx9/navv10/test_navv10_fields.py [-v]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ITEMS = ROOT / "out" / "page0-map" / "items.json"
NATMENU = ROOT / "repo" / "developer" / "src" / "natmenu_table.inc"
HDR = HERE / "page0_fields.h"

FAILED: list[str] = []
CHECKS = 0


def ck(ok, what, detail=""):
    global CHECKS
    CHECKS += 1
    if not ok:
        FAILED.append(what)
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


# --------------------------------------------------------------------------- the C header, parsed
def parse_header():
    txt = HDR.read_text(encoding="utf-8")
    subs, names = {}, {}
    for m in re.finditer(r"static const u16 (p0_sub_\d+)\[(\d+)\] = \{([^}]*)\};", txt):
        subs[m.group(1)] = [int(x, 16) for x in m.group(3).replace(" ", "").split(",") if x]
    for m in re.finditer(r'static const char \*const (p0_nm_\d+)\[(\d+)\] = \{([^}]*)\};', txt):
        names[m.group(1)] = [s.strip().strip('"') for s in m.group(3).split(",")]
    rows = []
    body = txt.split("static const p0_field P0F[P0_N] = {", 1)[1].split("};", 1)[0]
    for line in body.splitlines():
        line = line.split("/*", 1)[0]
        line = re.sub(r"\s*,\s*", ",", line)
        m = re.search(r"\{\s*0x([0-9a-fA-F]+)u,(\w+),(\w+),\"((?:[^\"\\]|\\.)*)\","
                      r"0x([0-9a-fA-F]+),(\w+),(\d+),(\d+),(\d+),(\d+),(\d+)\s*\}", line)
        if not m:
            continue
        rows.append(dict(addr=int(m.group(1), 16), sub_ref=m.group(2), nm_ref=m.group(3),
                         label=m.group(4), id=int(m.group(5), 16),
                         kind=m.group(6), bit=int(m.group(7)), width=int(m.group(8)),
                         nsub=int(m.group(9)), gate=int(m.group(10)), ev=int(m.group(11)),
                         sub=subs.get(m.group(2)), nm=names.get(m.group(3))))
    consts = {}
    for k in ("P0_N", "P0_MIRROR", "P0_GBLOCK", "P0_GSAVE", "P0_ROW_TABLE", "P0_PAGEID",
              "P0_FW_DISPATCH"):
        m = re.search(r"#define %s\s+0x([0-9a-fA-F]+)u|#define %s\s+(\d+)" % (k, k), txt)
        consts[k] = int(m.group(1), 16) if m.group(1) else int(m.group(2)) if m else None
    m = re.search(r'#define P0_JSON_SHA256 "([0-9a-f]{64})"', txt)
    consts["JSON_SHA"] = m.group(1) if m else None
    return rows, consts, txt


# --------------------------------------------------------------------------- natmenu_table.inc
def gx80():
    src = io.open(NATMENU, encoding="utf-8", errors="replace").read()
    vals = re.findall(
        r'\{(0x[0-9a-f]{4}), (0x[0-9a-f]{4}), (0x[0-9a-f]{4}), (0x[0-9a-f]{4}), (0x[0-9a-f]{4}), '
        r'("(?:[^"\\]|\\.)*"|0)\}', src)
    seq = [(int(v[0], 16), v[5]) for v in vals]
    out = {}
    for line in src.splitlines():
        m = re.search(r"/\* (\w+):0x([0-9a-f]+) ([^*]+)\*/\s*$", line)
        if not m or m.group(1) != "M":
            continue
        head = line.split("{", 2)[1].split("}", 1)[0]
        toks = [t.strip() for t in head.split(",")]
        if len(toks) < 14 or not toks[1].startswith("NM_K_"):
            continue
        try:
            start, cnt = int(toks[12]), int(toks[13])
        except ValueError:
            continue
        if start + cnt > len(seq):
            continue
        out[int(m.group(2), 16)] = ([seq[start + k][0] for k in range(cnt)],
                                    [seq[start + k][1].strip('"') for k in range(cnt)])
    return out


KIND = {"direct8": "P0K_D8", "direct16": "P0K_D16", "bitfield": "P0K_BIT"}


def cat(row):
    if row["kind"] == "P0K_NONE":
        return "none"
    if row["gate"] or not row["nsub"]:
        return "gate"
    return "real"


def main() -> int:
    items = json.load(io.open(ITEMS, encoding="utf-8"))["items"]
    rows, consts, txt = parse_header()
    gx = gx80()

    print("A the model's shape")
    ck(len(items) == 32, "items.json has 32 rows (the camera's page 0)", str(len(items)))
    ck(len(rows) == 32, "the header declares 32 rows", str(len(rows)))
    ck(consts["P0_N"] == 32, "P0_N == 32", str(consts["P0_N"]))
    field_rows = [r for r in rows if r["kind"] != "P0K_NONE"]
    ck(len(field_rows) == 24, "24 rows have a field", str(len(field_rows)))
    ck(sum(1 for r in rows if cat(r) == "real") == 22, "22 rows are committable",
       str(sum(1 for r in rows if cat(r) == "real")))
    ck(sum(1 for r in rows if cat(r) == "gate") == 2, "2 rows have a field but no sub table",
       str(sum(1 for r in rows if cat(r) == "gate")))
    ck(sum(1 for r in rows if cat(r) == "none") == 8, "8 rows have no field at all",
       str(sum(1 for r in rows if cat(r) == "none")))
    ck(sum(1 for r in rows if r["kind"] == "P0K_BIT") == 6, "6 rows are bitfields",
       str(sum(1 for r in rows if r["kind"] == "P0K_BIT")))
    ck(sum(1 for r in rows if r["gate"]) == 9, "9 rows have sub==0 (the level-2 gate would drop them)",
       str(sum(1 for r in rows if r["gate"])))
    ck([r["id"] for r in rows] == [int(it["id"], 16) for it in items],
       "the row ORDER is the camera's row-table order (items.json)")
    ck(len({r["id"] for r in rows}) == 32, "no duplicate item id")

    print("B per row: id / kind / bit / width / address / gate / evidence / value table")
    bad = []
    for i, (r, it) in enumerate(zip(rows, items)):
        want_kind = KIND.get(it["write_kind"], "P0K_NONE")
        want_ev = 0 if it["evidence"] == "A" else 1
        want_addr = int(it["write_abs"], 16) if it.get("write_abs") else 0
        want_bit = it.get("bit") or 0
        want_sub = [int(v) for v in (it.get("sub_values") or [])]
        why = []
        if r["id"] != int(it["id"], 16):
            why.append("id")
        if r["kind"] != want_kind:
            why.append("kind")
        if int(r["addr"]) != want_addr:
            why.append("addr")
        if r["bit"] != (want_bit if want_kind == "P0K_BIT" else 0):
            why.append("bit")
        if (r["width"] or 0) != (int(it.get("width_bytes") or 0)):
            why.append("width")
        if r["gate"] != (1 if it["gate"]["sub_zero"] else 0):
            why.append("gate")
        if r["ev"] != want_ev:
            why.append("ev")
        if (r["sub"] or []) != want_sub:
            why.append("sub")
        if why:
            bad.append((i, it["id"], why))
    ck(not bad, "every row matches items.json (id/kind/addr/bit/width/gate/evidence/sub)", str(bad[:4]))

    print("C the addresses are inside the mirror window and correctly aligned")
    lo, hi = 0x06137C90, 0x0613C000
    off = [r for r in rows if r["addr"] and not (lo <= r["addr"] < hi)]
    ck(not off, "every field address is inside 0x06137C90..0x0613C000", str([hex(r["addr"]) for r in off]))
    al = [r for r in rows if r["kind"] != "P0K_NONE" and r["addr"] % max(1, r["width"])]
    ck(not al, "every field address is aligned for its width", str([hex(r["addr"]) for r in al]))
    ck(consts["P0_MIRROR"] == lo, "P0_MIRROR is the settings mirror 0x06137C90", hex(consts["P0_MIRROR"]))
    ck(consts["P0_GBLOCK"] == 0x0613B0E0, "P0_GBLOCK is 0x0613B0E0", hex(consts["P0_GBLOCK"]))
    ck(consts["P0_GSAVE"] == 0x2C, "P0_GSAVE is 0x2C (the GX9 block, not GX80's 0x28)",
       hex(consts["P0_GSAVE"]))
    ck(consts["P0_ROW_TABLE"] == 0x05EB08E0, "P0_ROW_TABLE is page 0's row table 0x05EB08E0",
       hex(consts["P0_ROW_TABLE"]))
    ck(consts["P0_FW_DISPATCH"] == 0x04270042, "P0_FW_DISPATCH is the level/page dispatcher",
       hex(consts["P0_FW_DISPATCH"]))
    words = {}
    for r in rows:
        if r["kind"] == "P0K_BIT":
            words.setdefault(r["addr"], set()).add(r["bit"])
    ck(0x0613B594 in words and words[0x0613B594] == {25, 27},
       "0x18/0x17 share mirror+0x3904 as bits 25/27", str(sorted(words.get(0x0613B594, []))))
    ck(0x0613B5A0 in words and words[0x0613B5A0] == {11, 9},
       "0x7E/0x7C share mirror+0x3910 as bits 11/9", str(sorted(words.get(0x0613B5A0, []))))
    ck(all(0 <= r["bit"] <= 31 for r in rows if r["kind"] == "P0K_BIT"),
       "every bit number is in 0..31")
    ck(all(r["width"] == 4 for r in rows if r["kind"] == "P0K_BIT"),
       "a bitfield is a 4-byte read (the shared word)")

    print("D the labels are never invented")
    ck(all(r["label"] for r in rows), "every row has a label")
    ascii_ok = all(all(0x20 <= ord(c) < 0x7F for c in r["label"]) for r in rows)
    ck(ascii_ok, "every label is printable ASCII (the payload's fonts are ASCII)")
    unknown = [(i, it) for i, it in enumerate(items) if (it.get("name") or "").lower() in ("", "unknown")]
    ck(len(unknown) == 4, "4 rows have no name in the analysis artefact", str(len(unknown)))
    for i, it in unknown:
        ck(rows[i]["label"] == "Item 0x%04X" % int(it["id"], 16),
           "row %d is labelled 'Item 0x%s' (never an invented name)" % (i, it["id"][2:]),
           rows[i]["label"])
    for i, it in enumerate(items):
        nm = (it.get("name") or "")
        if nm and nm.lower() != "unknown":
            ck(rows[i]["label"] == nm, "row %d keeps items.json's name %r" % (i, nm), rows[i]["label"])

    print("E the value names are the GX80 model's, and only where the value sequence matches")
    named, unnamed = 0, 0
    for i, r in enumerate(rows):
        if not r["sub"]:
            ck(r["nm"] is None, "row %d has no value table and therefore no names" % i)
            continue
        g = gx.get(r["id"])
        want_names = bool(g and g[0] == r["sub"] and all(x for x in g[1]))
        if want_names:
            named += 1
            ok = r["nm"] == g[1]
            ck(ok, "row %d names come from the GX80 model (sequence identical)" % i,
               str(r["nm"] if not ok else g[1])[:70])
            ck(all(isinstance(x, str) and x and all(0x20 <= ord(c) < 0x7F for c in x) for x in r["nm"]),
               "row %d: every name is a non-empty ASCII string" % i)
        else:
            unnamed += 1
            ck(r["nm"] is None,
               "row %d draws raw codes (the GX80 sequence does not match, so no label is attached)" % i,
               ("gx80 " + str([hex(v) for v in g[0]])) if g else "no GX80 item")
        if r["nm"] is not None:
            ck(len(r["nm"]) == len(r["sub"]),
               "row %d: one name per value" % i, "%d/%d" % (len(r["nm"]), len(r["sub"])))
    # 23 of the 32 rows carry a value table: the 22 field rows that are not 0x02/0x7C, plus 0x1F
    # (Filter Settings), whose item HAS a 3-value table but whose case body is a level-2 no-op.
    ntab = sum(1 for r in rows if r["sub"])
    ck(ntab == 23, "23 rows carry a value table (22 field rows + 0x1F, which has none)", str(ntab))
    ck(named + unnamed == ntab, "every row with a value table is accounted for",
       "%d named + %d raw" % (named, unnamed))
    ck(named >= 15, "at least 15 rows carry GX80 names", str(named))
    ck(unnamed <= 8, "at most 8 rows fall back to raw codes", str(unnamed))
    ck(rows[0]["nm"] == ["4:3", "3:2", "16:9", "1:1"],
       "Aspect Ratio's names are the four the hardware dump closed", str(rows[0]["nm"]))

    print("F the header is the one items.json generates")
    want = hashlib.sha256(ITEMS.read_bytes()).hexdigest()
    ck(consts["JSON_SHA"] == want, "P0_JSON_SHA256 == sha256(items.json)", str(consts["JSON_SHA"])[:16])
    sys.path.insert(0, str(HERE))
    import gen_fields
    text, _rows = gen_fields.build()
    ck(text == txt, "gen_fields.py renders exactly this header (the build's --check, twice removed)")

    print()
    print(f"{CHECKS} checks, {len(FAILED)} failed")
    if FAILED:
        print("FAIL")
        return 1
    print("PASS -- page0_fields.h is the page-0 field analysis, field for field")
    return 0


if __name__ == "__main__":
    sys.exit(main())
