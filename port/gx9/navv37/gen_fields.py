#!/usr/bin/env python3
"""gen_fields.py -- generate the field tables of navv12 from the two analysis artefacts.

navv12 = navv11 + the UI-task queue read live and committed through the firmware's own handler.  Page 9
is the "second page 0": the SAME level-2 commit (0x0426E066 / 0x04270042) and the SAME 163-entry
jump table (0x0426E0D8) as page 0, only the row table differs (0x05EB23C0, 22 rows).  Because the
machinery is identical, the table must be generated exactly like page 0's -- from the analysis
artefact, never typed by hand:

    out/page0-map/items.json       -> page0_fields.h   (page 0, 32 rows, byte-identical to navv10's)
    out/page-map-others/items.json -> page9_fields.h   (page 9, 22 rows, 17 fields, 16 writable)
                                   -> p23_fields.h    (pages 2/3, preview only: rows and labels, NO
                                                       address, because those pages have no commit
                                                       path -- see navv12/README section 3)

WHY A GENERATOR AND NOT THREE HAND-WRITTEN TABLES
-------------------------------------------------
Every read and every write depends on one absolute address (and one bit, for the bitfields).  A
single mistyped hex digit would read a neighbour field or write a field nobody vetted.  The header
carries the sha256 of the JSON it came from, `--check` re-renders the file in memory and diffs it,
and build_navv12.sh runs `--check` BEFORE compiling -- "generated, not typed" is a gate.

PAGE 0 IS NOT REGENERATED DIFFERENTLY
-------------------------------------
The page-0 renderer below is navv10's, unchanged, and its only input is out/page0-map/items.json.
`test_navv12_fields.py` asserts page0_fields.h is byte-identical to navv10's copy, so navv12 cannot
have "improved" page 0 by accident.

WHAT COMES FROM WHERE
---------------------
  id/label/kind/bit/width/addr/gate/evidence/sub_values   the JSON, as in navv10
  nm[]    repo/developer/src/natmenu_table.inc, ONLY when the GX80 raw value sequence equals the
          row's sub_values element for element and every label is non-empty; else the raw code
  P2F/P3F id + label only.  No address is emitted for pages 2/3 on purpose: the analysis found
          24/32 and 16/21 rows land in the handler's default branch and write NOTHING, and the
          remaining rows' level-2 path is not a commit path this payload may use.  A table with an
          address for those pages would be an invitation to write them.

REFUSALS (fail closed, exit 1)
------------------------------
  * a row whose evidence is C, or whose write_kind is not one of the four known spellings,
  * a row with a field but no write_abs / width, or a bitfield without a bit number,
  * an address outside the mirror window or not aligned for its width,
  * a bitfield width other than 4, or a bit number outside 0..31,
  * a duplicate item id, a page with the wrong number of rows,
  * a page-9 row whose level is not the page-0 commit (constants.handlers["0/9"]),
  * a page-2/3 field is IGNORED, not emitted (those pages are preview-only BY POLICY); the
    generator only refuses a page-2/3 row that claims a write_kind without a write_abs.

usage:
  python port/gx9/navv12/gen_fields.py            # write the three headers next to this script
  python port/gx9/navv12/gen_fields.py --check    # exit 1 if any file differs from the JSON's product
  python port/gx9/navv12/gen_fields.py --dump     # print the models this generator derived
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
OUT0 = HERE / "page0_fields.h"
OUT9 = HERE / "page9_fields.h"
OUT23 = HERE / "p23_fields.h"

MIRROR = 0x06137C90          # the settings mirror (both JSONs' constants.mirror)
WINDOW = (0x06137C90, 0x0613C000)   # the mirror page range a field may live in
GBLOCK = 0x0613B0E0
GSAVE = 0x2C
DISPATCH = 0x04270042
COMMIT = 0x0426E066          # the level-2 handler page 0 AND page 9 enter

# page 9 / pages 2,3: the row tables the page registry hands out (items.json pages[].table, grade A;
# scan.py --verify re-reads both registries and checks them)
P9_TABLE = 0x05EB23C0
P9_PAGEID = 9
P9_ROWS = 22
P2_TABLE = 0x05EB3610
P2_PAGEID = 2
P2_ROWS = 32
P3_TABLE = 0x05EB3358
P3_PAGEID = 3
P3_ROWS = 21

KIND0 = {                    # page 0: items.json write_kind -> (macro, width, bit)
    "direct8":  ("P0K_D8", 1, False),
    "direct16": ("P0K_D16", 2, False),
    "bitfield": ("P0K_BIT", 4, True),
    "noop(default)": ("P0K_NONE", 0, False),
    "action(no-value)": ("P0K_NONE", 0, False),
}
KIND = {                     # page 9: same spellings, the page-9 prefix
    "direct8":  ("P9K_D8", 1, False),
    "direct16": ("P9K_D16", 2, False),
    "bitfield": ("P9K_BIT", 4, True),
    "noop(default)": ("P9K_NONE", 0, False),
    "action(no-value)": ("P9K_NONE", 0, False),
}


def die(msg: str) -> None:
    sys.stderr.write("gen_fields.py: REFUSE: %s\n" % msg)
    raise SystemExit(1)


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_json(p: Path) -> dict:
    if not p.is_file():
        die("missing %s" % p)
    return json.load(io.open(p, encoding="utf-8"))


# --------------------------------------------------------------------------- GX80 label source
def gx80_labels() -> dict[int, tuple[list[int], list[str]]]:
    """M:id -> (raw value sequence, English labels) from natmenu_table.inc.

    Same regex parser as navv10: nm_values[] entries are
    `{v, sid, sid, sid, dec, "NAME"},` and nm_items[] entries end with `/* M:id Name */`."""
    if not NATMENU.is_file():
        die("missing %s (the GX80 model the value labels come from)" % NATMENU)
    src = io.open(NATMENU, encoding="utf-8", errors="replace").read()
    vals = re.findall(
        r'\{(0x[0-9a-f]{4}), (0x[0-9a-f]{4}), (0x[0-9a-f]{4}), (0x[0-9a-f]{4}), (0x[0-9a-f]{4}), '
        r'("(?:[^"\\]|\\.)*"|0)\}', src)
    # navv14 P1 (red team): the 6th field of an nm_values[] entry is a QUOTED label or the bare
    # sentinel `0`.  The old parser kept both as strings, so a "0" sentinel became the label "0"
    # and a row could ship five identical "0" options (0x07 Stabilizer did exactly that).
    # A sentinel means "this value has no name" -> the WHOLE row's name table is dropped and the
    # UI falls back to the raw codes, which is always true.
    def _lab(f: str):
        return f[1:-1] if f.startswith('"') else None
    values = [(int(v[0], 16), _lab(v[5])) for v in vals]
    out: dict[int, tuple[list[int], list[str]]] = {}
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
        if start + cnt > len(values):
            continue
        raw = [values[start + k][0] for k in range(cnt)]
        names = [values[start + k][1] for k in range(cnt)]   # None = a sentinel (no name)
        out[int(m.group(2), 16)] = (raw, names)
    return out


def row_label(it: dict) -> str:
    rid = int(it["id"], 16)
    name = (it.get("name") or "").strip()
    return name if name and name.lower() != "unknown" else "Item 0x%04X" % rid


def build_rows(items: list[dict], page: int, want_n: int, gx) -> list[dict]:
    """the page's rows in the camera's own order, with the field data the JSON carries"""
    rows: list[dict] = []
    seen: set[int] = set()
    for it in items:
        if int(it.get("page", 0)) != page:
            continue
        rid = int(it["id"], 16)
        label = row_label(it)
        wkind = it.get("write_kind") or "noop(default)"
        if wkind not in KIND:
            die("page %d item 0x%04X: unknown write_kind %r" % (page, rid, wkind))
        kmac, kwidth, isbit = KIND[wkind]
        ev = (it.get("evidence") or "").strip().upper()
        if ev not in ("A", "B"):
            die("page %d item 0x%04X: evidence %r is not A/B -- C-grade rows are never written"
                % (page, rid, ev))
        sub = [int(v) & 0xFFFF for v in (it.get("sub_values") or [])]
        gate = 1 if (it.get("gate") or {}).get("sub_zero") else 0
        addr = 0
        bit = 0
        width = 0
        if kwidth:             # a row with a field: address/width/bit are mandatory
            if not it.get("write_abs"):
                die("page %d item 0x%04X has write_kind %s but no write_abs" % (page, rid, wkind))
            addr = int(it["write_abs"], 16)
            width = int(it.get("width_bytes") or 0)
            if width != kwidth:
                die("page %d item 0x%04X: width_bytes %r != %d for %s"
                    % (page, rid, width, kwidth, wkind))
            if not (WINDOW[0] <= addr < WINDOW[1]):
                die("page %d item 0x%04X: 0x%08X is outside the mirror window" % (page, rid, addr))
            if addr % width:
                die("page %d item 0x%04X: 0x%08X is not %d-byte aligned" % (page, rid, addr, width))
            if isbit:
                bit = it.get("bit")
                if not isinstance(bit, int) or not 0 <= bit <= 31:
                    die("page %d item 0x%04X: bitfield without a valid bit number (%r)"
                        % (page, rid, bit))
        if rid in seen:
            die("page %d: duplicate item id 0x%04X" % (page, rid))
        seen.add(rid)
        names = None
        g = gx.get(rid)
        if g and sub and g[0] == sub and all(x is not None for x in g[1]):
            names = [x for x in g[1]]
        rows.append(dict(id=rid, label=label, kind=kmac, bit=bit, width=width, addr=addr,
                         gate=gate, ev=0 if ev == "A" else 1, sub=sub, nm=names,
                         name=(it.get("name") or "")))
    if len(rows) != want_n:
        die("page %d has %d rows in items.json, the registry says %d" % (page, len(rows), want_n))
    return rows


# --------------------------------------------------------------------------- C rendering helpers
def cstr(s: str) -> str:
    out = []
    for ch in s:
        if ch in '\\"':
            out.append("\\" + ch)
        elif 0x20 <= ord(ch) < 0x7F:
            out.append(ch)
        else:
            out.append("?")           # the payload's fonts are ASCII; nothing here is non-ASCII
    return '"' + "".join(out) + '"'


# --------------------------------------------------------------------------- page 0 (navv10's)
def build_page0(gx) -> tuple[str, list[dict]]:
    doc = load_json(ITEMS0)
    items = doc["items"]
    consts = doc.get("constants", {})
    if int(consts.get("mirror", MIRROR), 16) != MIRROR:
        die("items.json constants.mirror is %s, this generator assumes 0x%08X"
            % (consts.get("mirror"), MIRROR))
    seen: set[int] = set()
    rows: list[dict] = []
    for it in items:
        rid = int(it["id"], 16)
        name = (it.get("name") or "").strip()
        label = name if name and name.lower() != "unknown" else "Item 0x%04X" % rid
        wkind = it.get("write_kind") or "noop(default)"
        if wkind not in KIND0:
            die("item 0x%04X: unknown write_kind %r" % (rid, wkind))
        kmac, kwidth, isbit = KIND0[wkind]
        ev = (it.get("evidence") or "").strip().upper()
        if ev not in ("A", "B"):
            die("item 0x%04X: evidence %r is not A/B -- C-grade rows are never written" % (rid, ev))
        sub = [int(v) & 0xFFFF for v in (it.get("sub_values") or [])]
        gate = 1 if (it.get("gate") or {}).get("sub_zero") else 0
        addr = 0
        bit = 0
        width = 0
        if kwidth:             # a row with a field: address/width/bit are mandatory
            if not it.get("write_abs"):
                die("item 0x%04X has write_kind %s but no write_abs" % (rid, wkind))
            addr = int(it["write_abs"], 16)
            width = int(it.get("width_bytes") or 0)
            if width != kwidth:
                die("item 0x%04X: width_bytes %r != %d for %s" % (rid, width, kwidth, wkind))
            if not (WINDOW[0] <= addr < WINDOW[1]):
                die("item 0x%04X: 0x%08X is outside the mirror window" % (rid, addr))
            if addr % width:
                die("item 0x%04X: 0x%08X is not %d-byte aligned" % (rid, addr, width))
            if isbit:
                bit = it.get("bit")
                if not isinstance(bit, int) or not 0 <= bit <= 31:
                    die("item 0x%04X: bitfield without a valid bit number (%r)" % (rid, bit))
        if rid in seen:
            die("duplicate item id 0x%04X" % rid)
        seen.add(rid)
        names = None
        g = gx.get(rid)
        if g and sub and g[0] == sub and all(x is not None for x in g[1]):
            names = [x for x in g[1]]
        rows.append(dict(id=rid, label=label, kind=kmac, bit=bit, width=width,
                         addr=addr, gate=gate, ev=0 if ev == "A" else 1,
                         sub=sub, nm=names, name=name))
    if len(rows) != 32:
        die("items.json has %d rows, the camera's page 0 has 32" % len(rows))
    return render_page0(rows, sha256_file(ITEMS0)), rows


def render_page0(rows: list[dict], json_sha: str) -> str:
    L: list[str] = []
    a = L.append
    a("/* page0_fields.h -- GENERATED by port/gx9/navv12/gen_fields.py from out/page0-map/items.json.")
    a(" * DO NOT EDIT: build_navv12.sh re-runs the generator with --check and refuses to compile a")
    a(" * header that is not exactly what the JSON on disk produces.")
    a(" *")
    a(" * One entry per row of the camera's page 0 (row table 0x05EB08E0, 32 rows + 0xFFFF), in the")
    a(" * camera's own order.  24 rows have a field; 8 have none (6 level-2 no-ops + 2 action rows).")
    a(" * kind/addr/bit/width/gate/evidence are the analysis artefact's; label and the value names")
    a(" * are its names (or the GX80 model's, only where the raw value sequence matches exactly, or")
    a(" * a raw hex code).  See page0_live.c for how the three row categories are treated.")
    a(" *")
    a(" * navv12: this table is page 0's UNCHANGED -- same rows, addresses, bits, value tables and")
    a(" * labels as navv10's page0_fields.h; only this comment's generator path differs.")
    a(" * test_navv12_fields.py compares the two headers field by field.")
    a(" */")
    a("#ifndef PAGE0_FIELDS_H")
    a("#define PAGE0_FIELDS_H")
    a("")
    a('#include "plat_gx9.h"      /* u8/u16/u32 */')
    a("")
    a("#define P0_N           %d    /* rows of the camera's page 0 (0xFFFF-terminated) */" % len(rows))
    a("#define P0_JSON_SHA256 \"%s\"" % json_sha)
    a("#define P0_MIRROR      0x%08Xu   /* the settings mirror the case bodies write */" % MIRROR)
    a("#define P0_GBLOCK      0x%08Xu   /* +0 page / +2 item / +4 value / +0xa level / +0xc table */"
      % GBLOCK)
    a("#define P0_GSAVE       0x2Cu    /* the block's length (GX80's is 0x28: do NOT copy) */")
    a("#define P0_ROW_TABLE   0x%08Xu   /* page 0's row table -- G_TBL must be THIS, not 0x05EB0800 */"
      % 0x05EB08E0)
    a("#define P0_PAGEID      0u       /* the camera's page-0 number in G_BLOCK */")
    a("#define P0_FW_DISPATCH 0x%08Xu  /* level+page dispatcher; call it with the Thumb bit */"
      % DISPATCH)
    a("")
    a("/* write_kind: how the case body stores the value.  P0K_NONE = the row has no field at all. */")
    a("#define P0K_NONE 0")
    a("#define P0K_D8   1              /* one byte at addr (direct8) */")
    a("#define P0K_D16  2              /* one halfword at addr (direct16) */")
    a("#define P0K_BIT  3              /* ONE bit of the 32-bit word at addr (bitfield) */")
    a("")
    a("typedef struct {")
    a("    u32 addr;                   /* absolute mirror address, 0 when kind == P0K_NONE */")
    a("    const u16 *sub;             /* the row's own value table (0 when it has none) */")
    a("    const char *const *nm;      /* display names, or 0 -> draw the raw code */")
    a("    const char *label;          /* row label (never invented: 'Item 0xNNNN' when unknown) */")
    a("    u16 id;                     /* menu item id (G_ITEM) */")
    a("    u8 kind;                    /* P0K_* */")
    a("    u8 bit;                     /* bit number for P0K_BIT, else 0 */")
    a("    u8 width;                   /* field width in bytes (1/2/4) */")
    a("    u8 nsub;                    /* entries in sub[] */")
    a("    u8 gate;                    /* 1 = sub==0: the level-2 gate rejects this item */")
    a("    u8 ev;                      /* 0 = A evidence, 1 = B (C is refused by the generator) */")
    a("} p0_field;")
    a("")
    a("/* row categories, derived (not a second table): REAL = a field we can read AND commit,")
    a(" * GATE = a field the level-2 gate refuses (sub==0), NONE = no value field at all. */")
    a("#define P0_CAT_REAL 0")
    a("#define P0_CAT_GATE 1")
    a("#define P0_CAT_NONE 2")
    a("#define P0_CAT(r) ((P0F[r].kind == P0K_NONE || !P0F[r].nsub) ? \\")
    a("                   (P0F[r].kind == P0K_NONE ? P0_CAT_NONE : P0_CAT_GATE) : \\")
    a("                   (P0F[r].gate ? P0_CAT_GATE : P0_CAT_REAL))")
    a("")

    for i, r in enumerate(rows):
        if not r["sub"]:
            continue
        a("static const u16 p0_sub_%02d[%d] = { %s };"
          % (i, len(r["sub"]), ", ".join("0x%04X" % v for v in r["sub"])))
        if r["nm"]:
            a("static const char *const p0_nm_%02d[%d] = { %s };"
              % (i, len(r["nm"]), ", ".join(cstr(s) for s in r["nm"])))
    a("")
    a("static const p0_field P0F[P0_N] = {")
    for i, r in enumerate(rows):
        sub = "p0_sub_%02d" % i if r["sub"] else "0"
        nm = "p0_nm_%02d" % i if r["nm"] else "0"
        a("    { 0x%08Xu, %-9s, %-4s, %-26s, 0x%04X, %s, %2d, %d, %2d, %d, %d },  /* %2d %s */"
          % (r["addr"], sub, nm, cstr(r["label"]), r["id"], r["kind"], r["bit"], r["width"],
             len(r["sub"]), r["gate"], r["ev"], i, r["label"]))
    a("};")
    a("")
    a("#endif /* PAGE0_FIELDS_H */")
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------- page 9 (navv12)
def build_page9(gx) -> tuple[str, list[dict]]:
    doc = load_json(ITEMS9)
    consts = doc.get("constants", {})
    if int(consts.get("mirror", MIRROR), 16) != MIRROR:
        die("page-map-others constants.mirror is %s, this generator assumes 0x%08X"
            % (consts.get("mirror"), MIRROR))
    handlers = consts.get("handlers") or {}
    if str(handlers.get("0/9", "")).lower() != "0x%08x" % COMMIT:
        die("page-map-others handlers['0/9'] is %r, want 0x%08X (the page-0 commit)"
            % (handlers.get("0/9"), COMMIT))
    if (doc.get("pages") or {}).get("9", {}).get("table", "").lower() != "0x%08x" % P9_TABLE:
        die("page-map-others pages['9'].table is %r, want 0x%08X"
            % ((doc.get("pages") or {}).get("9", {}).get("table"), P9_TABLE))
    rows = build_rows(doc["items"], 9, P9_ROWS, gx)
    fields = sum(1 for r in rows if r["kind"] != "P9K_NONE")
    if fields != 17:
        die("page 9 has %d field rows in the JSON, the analysis says 17" % fields)
    return render_page9(rows, sha256_file(ITEMS9)), rows


def render_page9(rows: list[dict], json_sha: str) -> str:
    nfields = sum(1 for r in rows if r["kind"] != "P9K_NONE")
    nsub0 = sum(1 for r in rows if r["gate"])
    L: list[str] = []
    a = L.append
    a("/* page9_fields.h -- GENERATED by port/gx9/navv12/gen_fields.py from")
    a(" * out/page-map-others/items.json (page 9).  DO NOT EDIT: build_navv12.sh re-runs the")
    a(" * generator with --check and refuses to compile a header that is not exactly what the JSON")
    a(" * on disk produces.")
    a(" *")
    a(" * Page 9 is the SECOND page 0: same level-2 handler 0x0426E066, same 163-entry jump table")
    a(" * 0x0426E0D8, same gate 0x0413F8BE, same G_BLOCK; only the row table differs (0x05EB23C0,")
    a(" * %d rows + 0xFFFF).  The table below therefore has page 0's shape: one entry per row in the" % len(rows))
    a(" * camera's own order, %d field rows (8 A + 9 B) and %d rows whose sub table is 0." % (nfields, nsub0))
    a(" * 16 field rows pass the gate and are committed at level 2; 0x0008 has a field but sub==0")
    a(" * (the gate refuses it: read-only '?', level-1 on SET).")
    a(" *")
    a(" * The 10 items page 9 shares with page 0 (0x06/07/0A/19/1F/29/32/55/5B/7E) have the SAME")
    a(" * address / kind / evidence in both artefacts; test_navv12_real.py re-checks this against")
    a(" * the real firmware bytes.")
    a(" */")
    a("#ifndef PAGE9_FIELDS_H")
    a("#define PAGE9_FIELDS_H")
    a("")
    a('#include "plat_gx9.h"      /* u8/u16/u32 */')
    a("")
    a("#define P9_N           %d    /* rows of the camera's page 9 (0xFFFF-terminated) */" % len(rows))
    a("#define P9_JSON_SHA256 \"%s\"" % json_sha)
    a("#define P9_MIRROR      0x%08Xu   /* the settings mirror the case bodies write */" % MIRROR)
    a("#define P9_GBLOCK      0x%08Xu   /* the SAME menu-job block page 0 uses */" % GBLOCK)
    a("#define P9_GSAVE       0x2Cu    /* the block's length (GX80's is 0x28: do NOT copy) */")
    a("#define P9_ROW_TABLE   0x%08Xu   /* page 9's row table, from both registries (grade A) */"
      % P9_TABLE)
    a("#define P9_PAGEID      %du       /* the camera's page-9 number in G_BLOCK */" % P9_PAGEID)
    a("#define P9_FW_DISPATCH 0x%08Xu  /* level+page dispatcher; call it with the Thumb bit */"
      % DISPATCH)
    a("")
    a("/* write_kind: how the case body stores the value.  P9K_NONE = the row has no field at all. */")
    a("#define P9K_NONE 0")
    a("#define P9K_D8   1              /* one byte at addr (direct8) */")
    a("#define P9K_D16  2              /* one halfword at addr (direct16) */")
    a("#define P9K_BIT  3              /* ONE bit of the 32-bit word at addr (bitfield) */")
    a("")
    a("typedef struct {")
    a("    u32 addr;                   /* absolute mirror address, 0 when kind == P9K_NONE */")
    a("    const u16 *sub;             /* the row's own value table (0 when it has none) */")
    a("    const char *const *nm;      /* display names, or 0 -> draw the raw code */")
    a("    const char *label;          /* row label (never invented: 'Item 0xNNNN' when unknown) */")
    a("    u16 id;                     /* menu item id (G_ITEM) */")
    a("    u8 kind;                    /* P9K_* */")
    a("    u8 bit;                     /* bit number for P9K_BIT, else 0 */")
    a("    u8 width;                   /* field width in bytes (1/2/4) */")
    a("    u8 nsub;                    /* entries in sub[] */")
    a("    u8 gate;                    /* 1 = sub==0: the level-2 gate rejects this item */")
    a("    u8 ev;                      /* 0 = A evidence, 1 = B (C is refused by the generator) */")
    a("} p9_field;")
    a("")
    a("/* row categories, derived (not a second table): REAL = a field we can read AND commit,")
    a(" * GATE = a field the level-2 gate refuses (sub==0), NONE = no value field at all. */")
    a("#define P9_CAT_REAL 0")
    a("#define P9_CAT_GATE 1")
    a("#define P9_CAT_NONE 2")
    a("#define P9_CAT(r) ((P9F[r].kind == P9K_NONE || !P9F[r].nsub) ? \\")
    a("                   (P9F[r].kind == P9K_NONE ? P9_CAT_NONE : P9_CAT_GATE) : \\")
    a("                   (P9F[r].gate ? P9_CAT_GATE : P9_CAT_REAL))")
    a("")

    for i, r in enumerate(rows):
        if not r["sub"]:
            continue
        a("static const u16 p9_sub_%02d[%d] = { %s };"
          % (i, len(r["sub"]), ", ".join("0x%04X" % v for v in r["sub"])))
        if r["nm"]:
            a("static const char *const p9_nm_%02d[%d] = { %s };"
              % (i, len(r["nm"]), ", ".join(cstr(s) for s in r["nm"])))
    a("")
    a("static const p9_field P9F[P9_N] = {")
    for i, r in enumerate(rows):
        sub = "p9_sub_%02d" % i if r["sub"] else "0"
        nm = "p9_nm_%02d" % i if r["nm"] else "0"
        a("    { 0x%08Xu, %-9s, %-4s, %-30s, 0x%04X, %s, %2d, %d, %2d, %d, %d },  /* %2d %s */"
          % (r["addr"], sub, nm, cstr(r["label"]), r["id"], r["kind"], r["bit"], r["width"],
             len(r["sub"]), r["gate"], r["ev"], i, r["label"]))
    a("};")
    a("")
    a("#endif /* PAGE9_FIELDS_H */")
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------- pages 2/3 (preview)
def build_p23(gx) -> tuple[str, dict[int, list[dict]]]:
    del gx                                     # pages 2/3 get no field and no value label
    doc = load_json(ITEMS9)
    pages = doc.get("pages") or {}
    for pg, table, n in ((2, P2_TABLE, P2_ROWS), (3, P3_TABLE, P3_ROWS)):
        p = pages.get(str(pg)) or {}
        if str(p.get("table", "")).lower() != "0x%08x" % table:
            die("pages['%d'].table is %r, want 0x%08X" % (pg, p.get("table"), table))
        if int(p.get("rows") or 0) != n:
            die("pages['%d'].rows is %r, want %d" % (pg, p.get("rows"), n))
    rows = {2: build_preview_rows(doc["items"], 2, P2_ROWS),
            3: build_preview_rows(doc["items"], 3, P3_ROWS)}
    return render_p23(rows, sha256_file(ITEMS9)), rows


def build_preview_rows(items: list[dict], page: int, want_n: int) -> list[dict]:
    """id + label only.  A field here would be a write this milestone must not have."""
    rows: list[dict] = []
    seen: set[int] = set()
    for it in items:
        if int(it.get("page", 0)) != page:
            continue
        rid = int(it["id"], 16)
        if rid in seen:
            die("page %d: duplicate item id 0x%04X" % (page, rid))
        seen.add(rid)
        wkind = it.get("write_kind") or "noop(default)"
        if wkind not in KIND:
            die("page %d item 0x%04X: unknown write_kind %r" % (page, rid, wkind))
        # POLICY, not capability: the analysis found these rows' level-2 path does not commit
        # (24/32 and 16/21 fall into the handler's default branch, and the rest are not a path this
        # payload may use).  The JSON may carry a write_abs for them; this generator deliberately
        # DROPS it -- p23_item has no address member, so there is nothing here that could write.
        if wkind in ("direct8", "direct16", "bitfield") and not it.get("write_abs"):
            die("page %d item 0x%04X claims %s but has no write_abs" % (page, rid, wkind))
        ev = (it.get("evidence") or "").strip().upper()
        if ev not in ("A", "B"):
            die("page %d item 0x%04X: evidence %r is not A/B" % (page, rid, ev))
        rows.append(dict(id=rid, label=row_label(it)))
    if len(rows) != want_n:
        die("page %d has %d rows in items.json, the registry says %d" % (page, len(rows), want_n))
    return rows


def render_p23(rows: dict[int, list[dict]], json_sha: str) -> str:
    L: list[str] = []
    a = L.append
    a("/* p23_fields.h -- GENERATED by port/gx9/navv12/gen_fields.py from")
    a(" * out/page-map-others/items.json (pages 2 and 3).  DO NOT EDIT.")
    a(" *")
    a(" * THESE TWO PAGES ARE PREVIEW-ONLY BY POLICY.  The analysis (reports/page-map-others-2026-")
    a(" * 12-09.md sections 4, 5, 8.2) found that 24 of page 2's 32 rows and 16 of page 3's 21 rows")
    a(" * fall into the level-2 handler's DEFAULT branch, which refreshes the UI and returns WITHOUT")
    a(" * writing any setting; and 21/11 of the rows have sub==0, which the gate rejects before the")
    a(" * case body.  There is no commit path this payload may use.  navv12 therefore shows the")
    a(" * camera's own rows here (so the operator can read the list) but marks every row ' *', reads")
    a(" * no field, writes no field, and sends SET to level 1 (the camera's own open handler) when")
    a(" * P23L1=1.  That is why this header has NO address and NO write_kind: there is nothing here")
    a(" * that could write.")
    a(" *")
    a(" * The labels are the JSON's names (GX80 same-id model, grade B) or 'Item 0xNNNN' when the")
    a(" * item has no name in the shared id space -- never an invented name.")
    a(" */")
    a("#ifndef P23_FIELDS_H")
    a("#define P23_FIELDS_H")
    a("")
    a('#include "plat_gx9.h"      /* u8/u16/u32 */')
    a("")
    a("#define P23_JSON_SHA256 \"%s\"" % json_sha)
    a("")
    a("#define P2_N           %d    /* rows of the camera's page 2 (0xFFFF-terminated) */" % len(rows[2]))
    a("#define P2_PAGEID      %du" % P2_PAGEID)
    a("#define P2_ROW_TABLE   0x%08Xu   /* page 2's row table (both registries, grade A) */" % P2_TABLE)
    a("#define P3_N           %d    /* rows of the camera's page 3 (0xFFFF-terminated) */" % len(rows[3]))
    a("#define P3_PAGEID      %du" % P3_PAGEID)
    a("#define P3_ROW_TABLE   0x%08Xu   /* page 3's row table (both registries, grade A) */" % P3_TABLE)
    a("")
    a("typedef struct {")
    a("    const char *label;          /* row label (never invented: 'Item 0xNNNN' when unknown) */")
    a("    u16 id;                     /* menu item id (the level-1 recipe's item) */")
    a("} p23_item;")
    a("")
    for pg in (2, 3):
        a("static const p23_item P%dF[P%d_N] = {" % (pg, pg))
        for i, r in enumerate(rows[pg]):
            a("    { %-30s, 0x%04X },  /* %2d */" % (cstr(r["label"]), r["id"], i))
        a("};")
        a("")
    a("#endif /* P23_FIELDS_H */")
    # the row-count check belongs in the generated text too
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------- main
def build_all() -> dict[str, tuple[str, object]]:
    gx = gx80_labels()
    t0, r0 = build_page0(gx)
    t9, r9 = build_page9(gx)
    t23, r23 = build_p23(gx)
    return {"page0_fields.h": (t0, r0), "page9_fields.h": (t9, r9), "p23_fields.h": (t23, r23)}


def main() -> int:
    arts = build_all()
    if "--dump" in sys.argv:
        print("page 0: %d rows" % len(arts["page0_fields.h"][1]))
        for i, r in enumerate(arts["page0_fields.h"][1]):
            print("  0 %2d %04X %-26s %-8s bit=%-2d w=%d addr=%08X gate=%d"
                  % (i, r["id"], r["label"], r["kind"], r["bit"], r["width"], r["addr"], r["gate"]))
        print("page 9: %d rows" % len(arts["page9_fields.h"][1]))
        for i, r in enumerate(arts["page9_fields.h"][1]):
            print("  9 %2d %04X %-26s %-8s bit=%-2d w=%d addr=%08X gate=%d nsub=%2d nm=%s"
                  % (i, r["id"], r["label"], r["kind"], r["bit"], r["width"], r["addr"],
                     r["gate"], len(r["sub"]), "yes" if r["nm"] else "no"))
        print("pages 2/3: %d + %d preview rows (no address emitted)"
              % (len(arts["p23_fields.h"][1][2]), len(arts["p23_fields.h"][1][3])))
        return 0
    bad = 0
    if "--check" in sys.argv:
        for name, (text, model) in arts.items():
            p = HERE / name
            if not p.is_file():
                die("%s does not exist (run the generator)" % p)
            if p.read_text(encoding="utf-8") != text:
                die("%s is not what the JSON generates -- re-run gen_fields.py" % p)
            print("gen_fields.py: --check PASS %s (%d rows)" % (name, len(model)))
        return 0
    for name, (text, model) in arts.items():
        (HERE / name).write_text(text, encoding="utf-8", newline="\n")
        print("gen_fields.py: wrote %s (%d rows, %d bytes)" % (name, len(model), len(text)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
