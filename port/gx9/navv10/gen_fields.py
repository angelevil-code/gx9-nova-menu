#!/usr/bin/env python3
"""gen_fields.py -- generate page0_fields.h from the page-0 field map (out/page0-map/items.json).

WHY A GENERATOR AND NOT A HAND-WRITTEN TABLE
--------------------------------------------
navv10 makes page 0 of the camera menu real: it reads mirror+off before drawing a row and commits a
new value through the firmware's own level-2 dispatcher.  Both directions depend on ONE fact per
row: the absolute address (and the bit, for the six bitfields).  A single mistyped hex digit would
point the read at a neighbour field and the write at a field nobody vetted -- exactly the failure
this milestone must not have.  So the table is machine-generated from the analysis artefact and the
build refuses to continue if the two disagree:

    out/page0-map/items.json   (page0-map subtask, evidence A/B per row, with the dump cross-check)
        -> gen_fields.py -> page0_fields.h -> p0_* tables in the payload

The header carries P0_JSON_SHA256, so a test can prove the bytes the compiler saw came from the
JSON that is on disk now.  `--check` re-renders the header in memory and diffs it against the file,
which is what build_navv10.sh runs before compiling -- "generated, not typed" is a gate, not a claim.

WHAT COMES FROM WHERE
---------------------
  id         items.json items[].id
  label      items.json items[].name ("unknown"/"" -> "Item 0xNNNN", never an invented name)
  kind/bit/width/addr
             items.json items[].write_kind / bit / width_bytes / write_abs
  gate       items.json items[].gate.sub_zero   (1 = the level-2 gate 0x0413F8BE rejects the row)
  ev         items.json items[].evidence        (A -> 0, B -> 1; C is refused outright)
  sub[]      items.json items[].sub_values      (the row's own value table, in its own order)
  nm[]       repo/developer/src/natmenu_table.inc nm_values[] -- the GX80 v1.2 labels of the item
             whose M:id is the same, USED ONLY WHEN THE GX80 RAW VALUE SEQUENCE IS IDENTICAL to this
             row's sub_values, element for element, and every label is a non-empty string.
             Otherwise nm is 0 and the payload draws the raw code ("0x0400").  Rationale: a label
             attached to the wrong value is a lie; a raw code is not.  18 of the 24 field rows have
             an identical sequence; 0x1A/0x29/0x09 do not (GX9's value domain differs by one rung),
             so they keep raw codes.

REFUSALS (fail closed, exit 1)
------------------------------
  * a row whose evidence is C, or whose write_kind is not one of the four known spellings,
  * a row with a field but no write_abs / width, or a bitfield without a bit number,
  * an address that is not inside the mirror window, or not aligned for its width,
  * a bitfield width other than 4, or a bit number outside 0..31,
  * a duplicate item id.
Each refusal names the row, so a change in the analysis artefact surfaces here instead of in a
wrong store on the camera.

usage:
  python port/gx9/navv10/gen_fields.py            # write page0_fields.h next to this script
  python port/gx9/navv10/gen_fields.py --check    # exit 1 if the file on disk differs
  python port/gx9/navv10/gen_fields.py --dump     # print the model this generator derived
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
OUT = HERE / "page0_fields.h"

MIRROR = 0x06137C90          # the settings mirror (items.json constants.mirror)
WINDOW = (0x06137C90, 0x0613C000)   # the mirror page range a field may live in

KIND = {                     # items.json write_kind -> (macro, width, bit)
    "direct8":  ("P0K_D8", 1, False),
    "direct16": ("P0K_D16", 2, False),
    "bitfield": ("P0K_BIT", 4, True),
    "noop(default)": ("P0K_NONE", 0, False),
    "action(no-value)": ("P0K_NONE", 0, False),
}


def die(msg: str) -> None:
    sys.stderr.write("gen_fields.py: REFUSE: %s\n" % msg)
    raise SystemExit(1)


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# --------------------------------------------------------------------------- GX80 label source
def gx80_labels() -> dict[int, tuple[list[int], list[str]]]:
    """M:id -> (raw value sequence, English labels) from natmenu_table.inc.

    The generated table is a plain C array literal, so the parse is a regex over whole lines rather
    than a C parser: nm_values[] entries are `{v, sid, sid, sid, dec, "NAME"},` and nm_items[]
    entries are `{id, NM_K_*, ..., start, count, {..}, {..}, {..}, addr}, /* M:id Name */`."""
    if not NATMENU.is_file():
        die("missing %s (the GX80 model the value labels come from)" % NATMENU)
    src = io.open(NATMENU, encoding="utf-8", errors="replace").read()
    vals = re.findall(
        r'\{(0x[0-9a-f]{4}), (0x[0-9a-f]{4}), (0x[0-9a-f]{4}), (0x[0-9a-f]{4}), (0x[0-9a-f]{4}), '
        r'("(?:[^"\\]|\\.)*"|0)\}', src)
    values = [(int(a, 16), f) for a, _b, _c, _d, _e, f in
              [(v[0], v[1], v[2], v[3], v[4], v[5]) for v in vals]]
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
        names = [values[start + k][1].strip('"') for k in range(cnt)]
        out[int(m.group(2), 16)] = (raw, names)
    return out


# --------------------------------------------------------------------------- the model
def build() -> tuple[str, list[dict]]:
    if not ITEMS.is_file():
        die("missing %s" % ITEMS)
    doc = json.load(io.open(ITEMS, encoding="utf-8"))
    items = doc["items"]
    consts = doc.get("constants", {})
    if int(consts.get("mirror", MIRROR), 16) != MIRROR:
        die("items.json constants.mirror is %s, this generator assumes 0x%08X"
            % (consts.get("mirror"), MIRROR))
    gx = gx80_labels()
    seen: set[int] = set()
    rows: list[dict] = []
    for it in items:
        rid = int(it["id"], 16)
        name = (it.get("name") or "").strip()
        label = name if name and name.lower() != "unknown" else "Item 0x%04X" % rid
        wkind = it.get("write_kind") or "noop(default)"
        if wkind not in KIND:
            die("item 0x%04X: unknown write_kind %r" % (rid, wkind))
        kmac, kwidth, isbit = KIND[wkind]
        ev = (it.get("evidence") or "").strip().upper()
        if ev not in ("A", "B"):
            die("item 0x%04X: evidence %r is not A/B -- C-grade rows are never written" % (rid, ev))
        sub = [int(v) & 0xFFFF for v in (it.get("sub_values") or [])]
        gate = 1 if (it.get("gate") or {}).get("sub_zero") else 0
        addr = 0
        bit = 0
        width = 0
        if kmac != "P0K_NONE":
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
        if g and sub and g[0] == sub and all(x for x in g[1]):
            names = g[1]
        rows.append(dict(id=rid, label=label, kind=kmac, bit=bit, width=width,
                         addr=addr, gate=gate, ev=0 if ev == "A" else 1,
                         sub=sub, nm=names, name=name))

    # the row order of the camera's page 0, exactly as items.json (== the ROM row table) has it
    if len(rows) != 32:
        die("items.json has %d rows, the camera's page 0 has 32" % len(rows))
    return render(rows, sha256_file(ITEMS)), rows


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


def render(rows: list[dict], json_sha: str) -> str:
    L: list[str] = []
    a = L.append
    a("/* page0_fields.h -- GENERATED by port/gx9/navv10/gen_fields.py from out/page0-map/items.json.")
    a(" * DO NOT EDIT: build_navv10.sh re-runs the generator with --check and refuses to compile a")
    a(" * header that is not exactly what the JSON on disk produces.")
    a(" *")
    a(" * One entry per row of the camera's page 0 (row table 0x05EB08E0, 32 rows + 0xFFFF), in the")
    a(" * camera's own order.  24 rows have a field; 8 have none (6 level-2 no-ops + 2 action rows).")
    a(" * kind/addr/bit/width/gate/evidence are the analysis artefact's; label and the value names")
    a(" * are its names (or the GX80 model's, only where the raw value sequence matches exactly, or")
    a(" * a raw hex code).  See page0_live.c for how the three row categories are treated.")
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
      % 0x0613B0E0)
    a("#define P0_GSAVE       0x2Cu    /* the block's length (GX80's is 0x28: do NOT copy) */")
    a("#define P0_ROW_TABLE   0x%08Xu   /* page 0's row table -- G_TBL must be THIS, not 0x05EB0800 */"
      % 0x05EB08E0)
    a("#define P0_PAGEID      0u       /* the camera's page-0 number in G_BLOCK */")
    a("#define P0_FW_DISPATCH 0x%08Xu  /* level+page dispatcher; call it with the Thumb bit */"
      % 0x04270042)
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

    # value tables + names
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


def main() -> int:
    text, rows = build()
    if "--dump" in sys.argv:
        for i, r in enumerate(rows):
            print("%2d %04X %-26s %-8s bit=%-2d w=%d addr=%08X gate=%d ev=%d nsub=%2d nm=%s"
                  % (i, r["id"], r["label"], r["kind"], r["bit"], r["width"], r["addr"],
                     r["gate"], r["ev"], len(r["sub"]), "yes" if r["nm"] else "no"))
        return 0
    if "--check" in sys.argv:
        if not OUT.is_file():
            die("%s does not exist (run the generator)" % OUT)
        old = OUT.read_text(encoding="utf-8")
        if old != text:
            die("%s is not what items.json generates -- re-run gen_fields.py" % OUT)
        print("gen_fields.py: --check PASS (%d rows, sha256(items.json)=%s)"
              % (len(rows), sha256_file(ITEMS)[:16]))
        return 0
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print("gen_fields.py: wrote %s (%d rows, %d bytes)" % (OUT.name, len(rows), len(text)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
