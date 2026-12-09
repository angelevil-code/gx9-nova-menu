#!/usr/bin/env python3
"""test_navv11_fields.py -- the three generated headers ARE the analysis artefacts, field for field.

WHAT THIS PROVES (and what it deliberately does not)
  It re-reads the inputs INDEPENDENTLY of the generator's Python objects -- items.json with its own
  parser, repo/developer/src/natmenu_table.inc with its own regex -- and compares them with the C
  headers the compiler actually sees.  A hand edit, a stale header, or a generator bug that drops a
  row fails here, not on the camera.

    A  page 0's shape: 32 rows, 24 with a field, 22 committable, 2 gate-only, 8 with no field,
       6 bitfields, 9 rows whose item has no sub table
    B  page 0 per row: id, kind, bit, width, address, gate, evidence, value table in its own order
    C  page 0 addresses: inside the mirror window, aligned, bitfields 4-byte with a bit in 0..31,
       and a bit collision only where rows really share a word (0x3904 bits 25/27, 0x3910 bits 9/11)
    D  page 0 labels: never invented
    E  page 0 value names: only where the GX80 sequence is identical
    F  page 0 header: P0_JSON_SHA256 == sha256(items.json); the generator replays it; and the table
       is SEMANTICALLY IDENTICAL to navv10's page0_fields.h (the page-0 machine was carried over)
    G  page 9's shape: 22 rows, 17 with a field (8 A + 9 B), 16 committable, 1 gate-only,
       5 with no field, 5 bitfields, 4 rows with sub==0
    H  page 9 per row: id, kind, bit, width, address, gate, evidence, value table
    I  page 9 addresses and the two shared words: 0x0025(3) / 0x002D(4) / 0x0027(8) / 0x002A(9) in
       mirror+0x390C, 0x007E(11) in mirror+0x3910; plus the 10 item ids page 9 shares with page 0
       having the SAME address/kind/evidence in both headers
    J  page 9 labels and names
    K  page 9 header: P9_JSON_SHA256 == sha256(page-map-others/items.json); generator replay
    L  pages 2/3: 32/21 rows, ids and labels from the JSON, and NO address member at all -- the
       header structurally cannot write
    M  three-way consistency: generator <-> header <-> JSON, for all three headers

usage: python port/gx9/navv11/test_navv11_fields.py [-v]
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
ITEMS0 = ROOT / "out" / "page0-map" / "items.json"
ITEMS9 = ROOT / "out" / "page-map-others" / "items.json"
NATMENU = ROOT / "repo" / "developer" / "src" / "natmenu_table.inc"
HDR0 = HERE / "page0_fields.h"
HDR9 = HERE / "page9_fields.h"
HDR23 = HERE / "p23_fields.h"
HDR0_10 = HERE.parent / "navv10" / "page0_fields.h"

FAILED: list[str] = []
CHECKS = 0


def ck(ok, what, detail=""):
    global CHECKS
    CHECKS += 1
    if not ok:
        FAILED.append(what)
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


# --------------------------------------------------------------------------- the C headers, parsed
def parse_fields(hdr: Path, prefix: str, nname: str):
    txt = hdr.read_text(encoding="utf-8")
    subs, names = {}, {}
    for m in re.finditer(r"static const u16 (%s_sub_\d+)\[(\d+)\] = \{([^}]*)\};" % prefix, txt):
        subs[m.group(1)] = [int(x, 16) for x in m.group(3).replace(" ", "").split(",") if x]
    for m in re.finditer(r'static const char \*const (%s_nm_\d+)\[(\d+)\] = \{([^}]*)\};' % prefix, txt):
        names[m.group(1)] = [s.strip().strip('"') for s in m.group(3).split(",")]
    rows = []
    body = txt.split("static const %s_field %sF[%s_N] = {" % (prefix, prefix.upper(), prefix.upper()),
                     1)[1].split("};", 1)[0]
    kind0 = {"%sK_NONE" % prefix.upper(): 0}
    for i, k in enumerate(("NONE", "D8", "D16", "BIT")):
        kind0["%sK_%s" % (prefix.upper(), k)] = i
    for line in body.splitlines():
        line = line.split("/*", 1)[0]
        line = re.sub(r"\s*,\s*", ",", line)
        m = re.search(r"\{\s*0x([0-9a-fA-F]+)u,(\w+),(\w+),\"((?:[^\"\\]|\\.)*)\","
                      r"0x([0-9a-fA-F]+),(\w+),(\d+),(\d+),(\d+),(\d+),(\d+)\s*\}", line)
        if not m:
            continue
        rows.append(dict(addr=int(m.group(1), 16), sub_ref=m.group(2), nm_ref=m.group(3),
                         label=m.group(4), id=int(m.group(5), 16),
                         kind=m.group(6), kindn=kind0.get(m.group(6), -1),
                         bit=int(m.group(7)), width=int(m.group(8)),
                         nsub=int(m.group(9)), gate=int(m.group(10)), ev=int(m.group(11)),
                         sub=subs.get(m.group(2)), nm=names.get(m.group(3))))
    consts = {}
    U = prefix.upper()
    for k in ("%s_N", "%s_MIRROR", "%s_GBLOCK", "%s_GSAVE", "%s_ROW_TABLE", "%s_PAGEID",
              "%s_FW_DISPATCH"):
        kk = k % U
        m = re.search(r"#define %s\s+0x([0-9a-fA-F]+)u|#define %s\s+(\d+)" % (kk, kk), txt)
        consts[kk] = int(m.group(1), 16) if m and m.group(1) else (int(m.group(2)) if m and m.group(2) else None)
    m = re.search(r'#define %s_JSON_SHA256 "([0-9a-f]{64})"' % U, txt)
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


KIND0 = {"direct8": "P0K_D8", "direct16": "P0K_D16", "bitfield": "P0K_BIT"}
KIND9 = {"direct8": "P9K_D8", "direct16": "P9K_D16", "bitfield": "P9K_BIT"}


def cat(row, prefix):
    if row["kind"] == "%sK_NONE" % prefix:
        return "none"
    if row["gate"] or not row["nsub"]:
        return "gate"
    return "real"


def check_page(tag, items, rows, consts, prefix, want_rows, want_fields, want_real, want_gate,
               want_none, want_bits, want_sub0, gx, json_sha, txt, kinds):
    U = prefix.upper()
    print("%s the model's shape" % tag)
    ck(len(items) == want_rows, "items.json has %d rows" % want_rows, str(len(items)))
    ck(len(rows) == want_rows, "the header declares %d rows" % want_rows, str(len(rows)))
    ck(consts["%s_N" % U] == want_rows, "%s_N == %d" % (U, want_rows), str(consts["%s_N" % U]))
    field_rows = [r for r in rows if r["kind"] != "%sK_NONE" % U]
    ck(len(field_rows) == want_fields, "%d rows have a field" % want_fields, str(len(field_rows)))
    ck(sum(1 for r in rows if cat(r, U) == "real") == want_real,
       "%d rows are committable" % want_real, str(sum(1 for r in rows if cat(r, U) == "real")))
    ck(sum(1 for r in rows if cat(r, U) == "gate") == want_gate,
       "%d rows have a field but no sub table" % want_gate,
       str(sum(1 for r in rows if cat(r, U) == "gate")))
    ck(sum(1 for r in rows if cat(r, U) == "none") == want_none,
       "%d rows have no field at all" % want_none,
       str(sum(1 for r in rows if cat(r, U) == "none")))
    ck(sum(1 for r in rows if r["kind"] == "%sK_BIT" % U) == want_bits,
       "%d rows are bitfields" % want_bits, str(sum(1 for r in rows if r["kind"] == "%sK_BIT" % U)))
    ck(sum(1 for r in rows if r["gate"]) == want_sub0,
       "%d rows have sub==0" % want_sub0, str(sum(1 for r in rows if r["gate"])))
    ck([r["id"] for r in rows] == [int(it["id"], 16) for it in items],
       "the row ORDER is the camera's row-table order (items.json)")
    ck(len({r["id"] for r in rows}) == want_rows, "no duplicate item id")

    print("%s per row: id / kind / bit / width / address / gate / evidence / value table" % tag)
    bad = []
    for i, (r, it) in enumerate(zip(rows, items)):
        want_kind = kinds.get(it["write_kind"], "%sK_NONE" % U)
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
        if r["bit"] != (want_bit if want_kind == "%sK_BIT" % U else 0):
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

    print("%s addresses: window, alignment, the shared words" % tag)
    lo, hi = 0x06137C90, 0x0613C000
    off = [r for r in rows if r["addr"] and not (lo <= r["addr"] < hi)]
    ck(not off, "every field address is inside 0x06137C90..0x0613C000", str([hex(r["addr"]) for r in off]))
    al = [r for r in rows if r["kind"] != "%sK_NONE" % U and r["addr"] % max(1, r["width"])]
    ck(not al, "every field address is aligned for its width", str([hex(r["addr"]) for r in al]))
    ck(consts["%s_MIRROR" % U] == lo, "%s_MIRROR is the settings mirror" % U, hex(consts["%s_MIRROR" % U]))
    ck(consts["%s_GBLOCK" % U] == 0x0613B0E0, "%s_GBLOCK is 0x0613B0E0" % U, hex(consts["%s_GBLOCK" % U]))
    ck(consts["%s_GSAVE" % U] == 0x2C, "%s_GSAVE is 0x2C" % U, hex(consts["%s_GSAVE" % U]))
    ck(consts["%s_FW_DISPATCH" % U] == 0x04270042, "%s_FW_DISPATCH is the dispatcher" % U,
       hex(consts["%s_FW_DISPATCH" % U]))
    ck(all(0 <= r["bit"] <= 31 for r in rows if r["kind"] == "%sK_BIT" % U),
       "every bit number is in 0..31")
    ck(all(r["width"] == 4 for r in rows if r["kind"] == "%sK_BIT" % U),
       "a bitfield is a 4-byte read (the shared word)")

    print("%s labels are never invented" % tag)
    ck(all(r["label"] for r in rows), "every row has a label")
    ck(all(all(0x20 <= ord(c) < 0x7F for c in r["label"]) for r in rows),
       "every label is printable ASCII (the payload's fonts are ASCII)")
    for i, (r, it) in enumerate(zip(rows, items)):
        nm = (it.get("name") or "")
        want = nm if nm and nm.lower() != "unknown" else "Item 0x%04X" % int(it["id"], 16)
        if r["label"] != want:
            ck(False, "row %d label is %r, want %r" % (i, r["label"], want))
            break
    else:
        ck(True, "every label is items.json's name or 'Item 0xNNNN'")

    print("%s value names are the GX80 model's, and only where the sequence matches" % tag)
    named, unnamed = 0, 0
    for i, r in enumerate(rows):
        if not r["sub"]:
            ck(r["nm"] is None, "row %d has no value table and therefore no names" % i)
            continue
        g = gx.get(r["id"])
        want_names = bool(g and g[0] == r["sub"] and all(x for x in g[1]))
        if want_names:
            named += 1
            ck(r["nm"] == g[1], "row %d names come from the GX80 model (sequence identical)" % i)
        else:
            unnamed += 1
            ck(r["nm"] is None, "row %d draws raw codes (GX80 sequence differs)" % i)
        if r["nm"] is not None:
            ck(len(r["nm"]) == len(r["sub"]), "row %d: one name per value" % i,
               "%d/%d" % (len(r["nm"]), len(r["sub"])))
    ntab = sum(1 for r in rows if r["sub"])
    ck(named + unnamed == ntab, "every row with a value table is accounted for",
       "%d named + %d raw" % (named, unnamed))

    print("%s the header is the one the JSON generates" % tag)
    ck(consts["JSON_SHA"] == json_sha, "%s_JSON_SHA256 == sha256(items.json)" % U,
       str(consts["JSON_SHA"])[:16])
    return named, unnamed


def main() -> int:
    doc0 = json.load(io.open(ITEMS0, encoding="utf-8"))
    doc9 = json.load(io.open(ITEMS9, encoding="utf-8"))
    items0 = doc0["items"]
    items9 = [it for it in doc9["items"] if int(it.get("page", 0)) == 9]
    rows0, c0, txt0 = parse_fields(HDR0, "p0", "P0")
    rows9, c9, txt9 = parse_fields(HDR9, "p9", "P9")
    gx = gx80()

    named0, raw0 = check_page("A", items0, rows0, c0, "p0", 32, 24, 22, 2, 8, 6, 9, gx,
                              hashlib.sha256(ITEMS0.read_bytes()).hexdigest(), txt0, KIND0)
    ck(named0 >= 15, "page 0: at least 15 rows carry GX80 names", str(named0))
    ck(raw0 <= 8, "page 0: at most 8 rows fall back to raw codes", str(raw0))

    print("C page 0's specific shared words")
    ck(c0["P0_ROW_TABLE"] == 0x05EB08E0, "P0_ROW_TABLE is page 0's row table", hex(c0["P0_ROW_TABLE"]))
    ck(c0["P0_PAGEID"] == 0, "P0_PAGEID is 0")
    words = {}
    for r in rows0:
        if r["kind"] == "P0K_BIT":
            words.setdefault(r["addr"], set()).add(r["bit"])
    ck(words.get(0x0613B594) == {25, 27}, "0x18/0x17 share 0x3904 as bits 25/27",
       str(sorted(words.get(0x0613B594, []))))
    ck(words.get(0x0613B5A0) == {11, 9}, "0x7E/0x7C share 0x3910 as bits 11/9",
       str(sorted(words.get(0x0613B5A0, []))))

    print("F page 0 == navv10's page 0 (the machine was carried over, not rewritten)")
    old_rows, old_c, _ = parse_fields(HDR0_10, "p0", "P0")
    cmp_keys = ("addr", "id", "kind", "bit", "width", "nsub", "gate", "ev", "label", "sub", "nm")
    diffs = [(i, k) for i, (a, b) in enumerate(zip(rows0, old_rows)) for k in cmp_keys if a[k] != b[k]]
    ck(not diffs, "all 32 rows are field-for-field equal to navv10's page0_fields.h", str(diffs[:4]))
    ck(len(rows0) == len(old_rows), "both headers declare 32 rows")
    ck(all(c0[k] == old_c[k] for k in old_c if k != "JSON_SHA"),
       "every P0_ constant is navv10's", str([(k, c0[k], old_c[k]) for k in old_c if k != "JSON_SHA"
                                              and c0[k] != old_c[k]]))

    named9, raw9 = check_page("G", items9, rows9, c9, "p9", 22, 17, 16, 1, 5, 5, 4, gx,
                              hashlib.sha256(ITEMS9.read_bytes()).hexdigest(), txt9, KIND9)
    ck(named9 >= 10, "page 9: at least 10 rows carry GX80 names", str(named9))
    ck(raw9 <= 7, "page 9: at most 7 rows fall back to raw codes", str(raw9))

    print("I page 9's specific constants and shared words")
    ck(c9["P9_ROW_TABLE"] == 0x05EB23C0, "P9_ROW_TABLE is page 9's row table", hex(c9["P9_ROW_TABLE"]))
    ck(c9["P9_PAGEID"] == 9, "P9_PAGEID is 9")
    ck(c9["P9_FW_DISPATCH"] == c0["P0_FW_DISPATCH"],
       "page 9 uses the SAME dispatcher as page 0 (0x04270042)")
    words9 = {}
    for r in rows9:
        if r["kind"] == "P9K_BIT":
            words9.setdefault(r["addr"], set()).add(r["bit"])
    ck(words9.get(0x0613B59C) == {3, 4, 8, 9},
       "0x25/0x2D/0x27/0x2A share mirror+0x390C as bits 3/4/8/9",
       str(sorted(words9.get(0x0613B59C, []))))
    ck(words9.get(0x0613B5A0) == {11}, "0x7E is bit 11 of mirror+0x3910",
       str(sorted(words9.get(0x0613B5A0, []))))
    # the ten ids page 9 shares with page 0 must be identical in both generated tables
    shared = sorted({r["id"] for r in rows0} & {r["id"] for r in rows9})
    ck(shared == [0x0006, 0x0007, 0x000A, 0x0019, 0x001F, 0x0029, 0x0032, 0x0055, 0x005B, 0x007E],
       "exactly the ten documented ids are shared with page 0", str([hex(x) for x in shared]))
    m0 = {r["id"]: r for r in rows0}
    bad = []
    for r in rows9:
        if r["id"] not in m0:
            continue
        o = m0[r["id"]]
        for k in ("addr", "kindn", "bit", "width", "gate", "ev", "sub"):
            if r[k] != o[k]:
                bad.append((hex(r["id"]), k))
    ck(not bad, "the ten shared ids have the same field/kind/evidence on both pages", str(bad[:4]))

    print("K page 9 header: generator replay and JSON sha")
    sys.path.insert(0, str(HERE))
    import gen_fields
    arts = gen_fields.build_all()
    ck(arts["page0_fields.h"][0] == txt0, "gen_fields.py renders exactly page0_fields.h")
    ck(arts["page9_fields.h"][0] == txt9, "gen_fields.py renders exactly page9_fields.h")
    ck(arts["p23_fields.h"][0] == HDR23.read_text(encoding="utf-8"),
       "gen_fields.py renders exactly p23_fields.h")

    print("L pages 2/3: preview rows, and structurally no address")
    t23 = HDR23.read_text(encoding="utf-8")
    ck("static const p23_item P2F[P2_N]" in t23 and "static const p23_item P3F[P3_N]" in t23,
       "the header declares both preview tables")
    ck("typedef struct {\n    const char *label;          /* row label (never invented: 'Item 0xNNNN' when unknown) */\n    u16 id;                     /* menu item id (the level-1 recipe's item) */\n} p23_item;"
       in t23,
       "p23_item has NO field address member (there is nothing here that could write)")
    ck("write_abs" not in t23 and "0x0613" not in t23,
       "the pages-2/3 header contains no mirror address at all")
    ck(c9["JSON_SHA"] == hashlib.sha256(ITEMS9.read_bytes()).hexdigest(),
       "P9_JSON_SHA256 and P23_JSON_SHA256 come from the same page-map-others file")
    ck('P23_JSON_SHA256 "%s"' % hashlib.sha256(ITEMS9.read_bytes()).hexdigest() in t23,
       "P23_JSON_SHA256 == sha256(page-map-others/items.json)")
    for pg, n, table in ((2, 32, "0x05EB3610"), (3, 21, "0x05EB3358")):
        want = [int(it["id"], 16) for it in doc9["items"] if int(it.get("page", 0)) == pg]
        body = t23.split("static const p23_item P%dF[P%d_N] = {" % (pg, pg), 1)[1].split("};", 1)[0]
        got = [int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{4}) \},", body)]
        ck(len(got) == n, "page %d has %d preview rows" % (pg, n), str(len(got)))
        ck(got == want, "page %d: the row order and ids are items.json's" % pg)
        ck(re.search(r"#define P%d_ROW_TABLE\s+%su" % (pg, table), t23) is not None,
           "page %d's row table is %s" % (pg, table))
        ck(re.search(r"#define P%d_PAGEID\s+%du" % (pg, pg), t23) is not None,
           "page %d's G_BLOCK page id is %d" % (pg, pg))
        for it in [x for x in doc9["items"] if int(x.get("page", 0)) == pg][:4]:
            nm = (it.get("name") or "")
            want_lbl = nm if nm and nm.lower() != "unknown" else "Item 0x%04X" % int(it["id"], 16)
            ck(('"%s"' % want_lbl) in body,
               "page %d row 0x%s is labelled %r" % (pg, it["id"][2:], want_lbl))

    print("M three-way consistency: generator <-> header <-> JSON")
    for name, (text, model) in arts.items():
        p = HERE / name
        ck(p.is_file() and p.read_text(encoding="utf-8") == text,
           "%s on disk == what the generator renders now" % name)
    ck(len(arts["page0_fields.h"][1]) == 32, "generator model: page 0 has 32 rows")
    ck(len(arts["page9_fields.h"][1]) == 22, "generator model: page 9 has 22 rows")
    ck(len(arts["p23_fields.h"][1][2]) == 32 and len(arts["p23_fields.h"][1][3]) == 21,
       "generator model: pages 2/3 have 32/21 preview rows")

    print()
    print(f"{CHECKS} checks, {len(FAILED)} failed")
    if FAILED:
        print("FAIL")
        return 1
    print("PASS -- the three generated headers are the analysis artefacts, field for field")
    return 0


if __name__ == "__main__":
    sys.exit(main())
