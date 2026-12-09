#!/usr/bin/env python3
"""gen_capability.py -- generate docs/CAPABILITY-MATRIX.md.

WHY A GENERATOR AND NOT A HAND-WRITTEN TABLE
--------------------------------------------
The matrix answers one question per menu row: "if I press SET on this row, does the camera
really change?"  A hand-typed table drifts from the code within one build.  Worse, the row that
matters most (the 22 rows navv10 really writes) depends on ids, evidence grades and the sub==0
gate that already live in machine-readable form.  So the document is rendered from the same
artefacts the payload is built from, and the generator refuses to render when they disagree.

SOURCES (all read-only; this script writes one file: docs/CAPABILITY-MATRIX.md)
-------------------------------------------------------------------------------
  1. out/page0-map/items.json       32 rows of the camera's page 0: id, display name, evidence
                                    grade A/B, `gate.sub_zero`, value table (sub_values), live dump
                                    values.  This file lives in the workspace checkout (out/ is
                                    .gitignored), so pass --items on a fresh clone.
  2. port/gx9/navv10/README.md      section 1 row table (display name + REAL/GATE/NONE),
                                    section 5.1 (the nine sub==0 ids), section 6.2 (the three
                                    rows whose write is NOT proven offline), section 8.6 (the
                                    four GX9-only ids that have no name yet).
  3. port/gx9/navv10/nav_pages_v8.c the 9 navv9 pages / 47 rows / 147 values.  navv10's copy is
                                    byte-identical to navv9's, which is why the matrix can say
                                    "pages 2-9 are display only" without trusting a comment.
  4. port/gx9/navv10/page0_fields.h carries P0_JSON_SHA256 -- the sha256 of the exact items.json
                                    the navv10 binary was built from.  The generator verifies it,
                                    so the matrix cannot describe a different JSON than the one
                                    compiled into the payload.
  5. artifacts/GX9LDR_NAVV14.BIN + reports/navv14-2026-12-09.md
                                    the current payload's size/sha256 and assertion count.  The
                                    generator reads the artefact and requires the report to agree,
                                    so the "current payload" banner cannot drift from the file.

CROSS-CHECKS (fail closed: exit 1, no file written)
---------------------------------------------------
  * the README table has 32 rows, one per items.json id, in page-0 order;
  * the category derived from items.json equals the README's REAL/GATE/NONE for every row
    (REAL = has a value table and a writable case body; GATE = sub==0 but a field is read;
    NONE = no field at all);
  * the nine sub==0 ids in items.json equal the nine ids listed in README section 5.1;
  * the three unproven-write ids equal README section 6.2; the four nameless ids equal README
    section 8.6;
  * the page model has 9 pages / 47 rows / 147 values (navv9's own shape);
  * items.json sha256 == P0_JSON_SHA256;
  * artifacts/GX9LDR_NAVV14.BIN size + sha256 prefix == the values quoted in the navv14 report.

usage:
  python docs/gen_capability.py                 # write docs/CAPABILITY-MATRIX.md
  python docs/gen_capability.py --check         # exit 1 if the file on disk differs
  python docs/gen_capability.py --stdout        # print, write nothing
  python docs/gen_capability.py --items PATH    # explicit items.json (workspace checkout)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DOC = ROOT / "docs" / "CAPABILITY-MATRIX.md"

README = ROOT / "port" / "gx9" / "navv10" / "README.md"
NAV_PAGES = ROOT / "port" / "gx9" / "navv10" / "nav_pages_v8.c"
FIELDS_H = ROOT / "port" / "gx9" / "navv10" / "page0_fields.h"

# Where out/page0-map/items.json may live.  out/ is .gitignored, so on a clone only the first
# candidate is absent and --items (or the sibling workspace) supplies the file.
ITEM_CANDIDATES = [
    ROOT / "out" / "page0-map" / "items.json",
    ROOT.parent / "nova-gx9" / "out" / "page0-map" / "items.json",
    ROOT.parent / "gx9" / "out" / "page0-map" / "items.json",
]

# The page model's shape, asserted rather than trusted: navv9 is 9 pages / 47 rows / 147 values.
WANT_PAGES = 9
WANT_ROWS = 47
WANT_VALUES = 147
# The camera's page 0 is 32 rows; 24 have a field (22 REAL + 2 GATE), 22 are written.
WANT_CAM_ROWS = 32
WANT_REAL, WANT_GATE, WANT_NONE = 22, 2, 8
WANT_SUBZERO = 9
WANT_UNPROVEN = 3
WANT_UNNAMED = 4

# navv14 corrections (reports/navv14-2026-12-09.md §2/§5.1, reports/row3-fix-2026-12-09.md §0).
# navv10's three "unproven write" rows were read back from derived fields; navv14 reads the stored
# fields instead. 0x0007's row state is 2 (the camera greys it out), so it is not counted in the
# "writable" figure even though level-2 really stores it.
NAVV14_ROW_FLAG = {
    "0x0007": "⚠ row state=2（相机灰显），不计入「可写」；回读改 `eep+0x6A`（navv14）",
    "0x0036": "✅ 回读改 `eep+0x84` bit19（navv14）；不再算「写不进」",
    "0x001a": "⚠ 单调闸门：单发 `why=monotonic` 按设计不写；`L1A2STEP=1` 两步可写（navv14）",
    "0x007c": "⚠ `sub=0` 闸门仍在：SET 开原生屏；回读改 `eep+0x88` bit9（navv14，仍不计入可写）",
}
NAVV14_BIN = ROOT / "artifacts" / "GX9LDR_NAVV14.BIN"
NAVV14_REPORT = ROOT / "reports" / "navv14-2026-12-09.md"


def die(msg: str) -> "NoReturn":  # type: ignore[name-defined]
    print(f"gen_capability: {msg}", file=sys.stderr)
    raise SystemExit(1)


def find_items(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.exists():
            die(f"--items {p} does not exist")
        return p
    for p in ITEM_CANDIDATES:
        if p.exists():
            return p
    die(
        "out/page0-map/items.json not found.  It is build output (.gitignored); run this from the\n"
        "  workspace checkout, or pass --items /path/to/nova-gx9/out/page0-map/items.json"
    )


# ---------------------------------------------------------------------------
# source 1: the page-0 field map
# ---------------------------------------------------------------------------
def load_items(path: Path) -> dict:
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    data = json.loads(raw.decode("utf-8"))
    raw_items = data.get("items")
    if not isinstance(raw_items, list) or len(raw_items) != WANT_CAM_ROWS:
        die(f"{path}: expected {WANT_CAM_ROWS} items, found {len(raw_items) if isinstance(raw_items, list) else 'none'}")
    if len({it["id"].lower() for it in raw_items}) != WANT_CAM_ROWS:
        die(f"{path}: duplicate item ids")

    # items[] is NOT in page-table order (items[].idx is the jump-table entry, id-2).  The row
    # order on screen is page0.rows_detail: the 32 entries of the table at 0x05EB08E0.
    detail = (data.get("page0") or {}).get("rows_detail")
    if not isinstance(detail, list) or len(detail) != WANT_CAM_ROWS:
        die(f"{path}: page0.rows_detail missing or not {WANT_CAM_ROWS} rows")
    by_id = {it["id"].lower(): it for it in raw_items}
    order = [r["id"].lower() for r in detail]
    if len(set(order)) != WANT_CAM_ROWS or set(order) != set(by_id):
        die(f"{path}: page0.rows_detail and items[] have different id sets")
    items = [by_id[i] for i in order]
    return {"sha256": sha, "items": items}


def category_of(it: dict) -> str:
    """REAL/GATE/NONE, derived from the field map only (README must agree)."""
    nsub = len(it.get("sub_values") or [])
    kind = it.get("write_kind") or ""
    has_field = bool(it.get("write_abs")) or it.get("bit") is not None
    sub_zero = bool((it.get("gate") or {}).get("sub_zero"))
    if nsub and kind not in ("noop(default)", "action(no-value)"):
        return "REAL"
    if sub_zero and has_field:
        return "GATE"
    return "NONE"


# ---------------------------------------------------------------------------
# source 2: the navv10 report (row names, sub==0 ids, unproven ids, nameless ids)
# ---------------------------------------------------------------------------
ROW_RE = re.compile(
    r"^[ ]+(\d{1,2})[ ]+(0x[0-9A-Fa-f]{4})[ ]+(.+?)[ ]{2,}(REAL|GATE|NONE)[ ]+(\S.*)$", re.M
)
UNPROVEN_RE = re.compile(r"^\|\s*`(0x[0-9A-Fa-f]{2,4})`[^|]*\|", re.M)
NAMLESS_RE = re.compile(r"4 个 GX9 新增 id[^（]*（([^）]+)）")
SUBZERO_RE = re.compile(r"`(0x02 / 0x32 /[^`]+)`")
NAVV10_BIN_RE = re.compile(r"\*\*([0-9]{1,3}(?:,[0-9]{3})+ B)\*\*.*?封尾 `([0-9a-f]{8})", re.S)
ASSERT_RE = re.compile(r"断言：\*\*([0-9][0-9,]*) 条\*\*")


def load_readme(path: Path) -> dict:
    txt = path.read_text(encoding="utf-8")

    rows = [
        {
            # the two-digit rows have one leading space, the one-digit rows two; [ ]+ handles both
            "idx": int(m.group(1)),
            "id": m.group(2),
            "name": m.group(3).strip(),
            "cat": m.group(4),
            "what": m.group(5).strip(),
        }
        for m in ROW_RE.finditer(txt)
    ]
    if len(rows) != WANT_CAM_ROWS:
        die(f"{path}: parsed {len(rows)} page-0 rows from the section 1 table, expected {WANT_CAM_ROWS}")

    # section 6.2: the three rows whose write is not proven against real firmware bytes
    sec62 = re.search(r"### 6\.2(.*?)### 6\.3", txt, re.S)
    if not sec62:
        die(f"{path}: section 6.2 (rows not proven offline) not found")
    def norm(x: str) -> str:
        return f"0x{int(x.strip().strip(chr(96)), 16):04x}"

    unproven = {norm(m.group(1)) for m in UNPROVEN_RE.finditer(sec62.group(1))}

    # section 8.6: the four ids that still have no name
    m = NAMLESS_RE.search(txt)
    if not m:
        die(f"{path}: section 8.6 (nameless GX9 ids) not found")
    nameless = {norm(x.strip()) for x in re.split(r"[/、]", m.group(1)) if x.strip()}

    # section 5.1: the nine sub==0 ids (used as a second opinion on items.json's gate)
    m = SUBZERO_RE.search(txt)
    if not m:
        die(f"{path}: section 5.1 (sub==0 id list) not found")
    subzero = {norm(x.strip()) for x in re.split(r"[/、]", m.group(1)) if x.strip()}

    # one-pager: artefact size + sealed sha256 prefix
    mbin = NAVV10_BIN_RE.search(txt)
    if not mbin:
        die(f"{path}: could not read the navv10 artefact size/sha from the header")
    size, sha8 = mbin.group(1), mbin.group(2)

    massert = ASSERT_RE.search(txt)
    if not massert:
        die(f"{path}: could not read the assertion count from the header")
    assertions = int(massert.group(1).replace(",", ""))

    return {
        "rows": rows,
        "unproven": unproven,
        "nameless": nameless,
        "subzero": subzero,
        "bin_size": size,
        "bin_sha8": sha8,
        "assertions": assertions,
    }


# ---------------------------------------------------------------------------
# source 3: the navv9 page model (9 pages / 47 rows / 147 values)
# ---------------------------------------------------------------------------
PAGES_RE = re.compile(r"static const nav_page_t PAGES\[\] = \{(.*?)\n\};", re.S)
PAGE_ENTRY_RE = re.compile(r'\{\s*"([^"]+)"\s*,\s*NA\(R_(\w+)\)\s*,\s*R_\w+\s*,\s*(\d)\s*\}')
ROW_BLOCK_RE = re.compile(r"static const nav_row R_(\w+)\[\] = \{(.*?)\n\};", re.S)
ROW_LABEL_RE = re.compile(r'\{\s*"((?:[^"\\]|\\.)*)"\s*,\s*')
VALUE_ARRAY_RE = re.compile(r"static const char \*const (V_\w+)\[\] = \{(.*?)\};", re.S)


def load_page_model(path: Path) -> list[dict]:
    src = path.read_text(encoding="utf-8")

    value_arrays: dict[str, list[str]] = {}
    for m in VALUE_ARRAY_RE.finditer(src):
        body = re.sub(r"/\*.*?\*/", "", m.group(2), flags=re.S)
        body = re.sub(r"//[^\n]*", "", body)
        value_arrays[m.group(1)] = re.findall(r'"((?:[^"\\]|\\.)*)"', body)

    blocks = {m.group(1): m.group(2) for m in ROW_BLOCK_RE.finditer(src)}

    m = PAGES_RE.search(src)
    if not m:
        die(f"{path}: PAGES[] table not found")
    pages = []
    for title, arr, preview in PAGE_ENTRY_RE.findall(m.group(1)):
        body = blocks.get(arr)
        if body is None:
            die(f"{path}: row table R_{arr} (page {title!r}) not found")
        labels = ROW_LABEL_RE.findall(body)
        n_values = 0
        for ref in re.findall(r"NA\((V_\w+)\)", body):
            n_values += len(value_arrays.get(ref, []))
        pages.append(
            {
                "title": title,
                "preview": int(preview),
                "rows": labels,
                "values": n_values,
            }
        )

    n_rows = sum(len(p["rows"]) for p in pages)
    n_values = sum(p["values"] for p in pages)
    if len(pages) != WANT_PAGES:
        die(f"{path}: {len(pages)} pages, expected {WANT_PAGES}")
    if n_rows != WANT_ROWS:
        die(f"{path}: {n_rows} rows, expected {WANT_ROWS}")
    if n_values != WANT_VALUES:
        die(f"{path}: {n_values} values, expected {WANT_VALUES}")
    return pages


# ---------------------------------------------------------------------------
# source 4: the build-time pin of items.json
# ---------------------------------------------------------------------------
def load_pinned_json_sha(path: Path) -> str:
    m = re.search(r'#define P0_JSON_SHA256 "([0-9a-f]{64})"', path.read_text(encoding="utf-8"))
    if not m:
        die(f"{path}: P0_JSON_SHA256 not found")
    return m.group(1)


# ---------------------------------------------------------------------------
# source 5: the current payload's artefact + assertion count (navv14)
# ---------------------------------------------------------------------------
def load_navv14() -> dict:
    """Cross-check the navv14 report against the released artefact, not against prose."""
    if not NAVV14_BIN.exists():
        die(f"{NAVV14_BIN} not found (the navv14 banner needs the released artefact)")
    raw = NAVV14_BIN.read_bytes()
    text = NAVV14_REPORT.read_text(encoding="utf-8")
    size = f"{len(raw):,} B"
    sha8 = hashlib.sha256(raw).hexdigest()[:8]
    if size not in text:
        die(f"{NAVV14_REPORT}: {size} (actual {NAVV14_BIN.name} size) not found")
    if sha8 not in text:
        die(f"{NAVV14_REPORT}: sealed sha256 prefix {sha8} (actual artefact) not found")
    m = re.search(r"\*\*([0-9][0-9,]*) 条\*\* navv14 自有断言", text)
    if not m:
        die(f"{NAVV14_REPORT}: navv14 assertion count not found")
    return {"size": size, "sha8": sha8, "assertions": int(m.group(1).replace(",", ""))}


# ---------------------------------------------------------------------------
# cross-checks
# ---------------------------------------------------------------------------
def cross_check(items: list[dict], readme: dict) -> None:
    by_id = {it["id"].lower(): it for it in items}
    readme_ids = [r["id"].lower() for r in readme["rows"]]
    if set(readme_ids) != set(by_id):
        only_items = sorted(set(by_id) - set(readme_ids))
        only_readme = sorted(set(readme_ids) - set(by_id))
        die(f"items.json and README section 1 disagree on ids: items-only={only_items} readme-only={only_readme}")

    cats = {"REAL": 0, "GATE": 0, "NONE": 0}
    for r, it in zip(readme["rows"], items):
        if r["id"].lower() != it["id"].lower():
            die(f"row order differs at index {r['idx']}: README {r['id']} vs items.json {it['id']}")
        derived = category_of(it)
        if derived != r["cat"]:
            die(f"{r['id']}: category derived from items.json = {derived}, README says {r['cat']}")
        cats[derived] += 1
    if cats != {"REAL": WANT_REAL, "GATE": WANT_GATE, "NONE": WANT_NONE}:
        die(f"page-0 category counts are {cats}, expected REAL/GATE/NONE = 22/2/8")

    subzero = sorted(it["id"].lower() for it in items if (it.get("gate") or {}).get("sub_zero"))
    if set(subzero) != readme["subzero"]:
        die(f"sub==0 ids differ: items.json={subzero} README section 5.1={sorted(readme['subzero'])}")
    if len(subzero) != WANT_SUBZERO:
        die(f"{len(subzero)} sub==0 rows, expected {WANT_SUBZERO}")

    if len(readme["unproven"]) != WANT_UNPROVEN:
        die(f"{len(readme['unproven'])} unproven-write ids, expected {WANT_UNPROVEN}")
    if not readme["unproven"] <= set(by_id):
        die(f"unproven-write ids not in items.json: {sorted(readme['unproven'] - set(by_id))}")

    if len(readme["nameless"]) != WANT_UNNAMED:
        die(f"{len(readme['nameless'])} nameless ids, expected {WANT_UNNAMED}")
    bad = [i for i in readme["nameless"] if (by_id[i].get("name") or "").strip()]
    if bad:
        die(f"README says these ids have no name, but items.json has one: {bad}")


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------
def cell_truth(it: dict) -> tuple[str, str]:
    cat = category_of(it)
    iid = (it.get("id") or "").lower()
    if cat == "REAL":
        # navv14: 0x0007 is a real write path but the camera greys the row (state=2), and 0x1A
        # needs the two-step recipe; say so instead of a bare "yes".
        if iid == "0x0007":
            return "是", "是（state=2，不计入可写）"
        if iid == "0x001a":
            return "是", "是（需两步）"
        return "是", "是"
    if cat == "GATE":
        return "是", "否（走原生）"
    return "否", "否（走原生）"


def cell_native(it: dict) -> str:
    if (it.get("gate") or {}).get("sub_zero"):
        return "是"
    if category_of(it) == "NONE":
        # 0x001F Filter Settings: sub != 0 but its case body is a level-2 no-op, so SET still
        # takes the level-1 "open the camera's own menu" path (navv10 README section 0/5.1).
        return "否（no-op 也走原生）"
    return "否"


def render_matrix(items, readme, pages, provenance, navv14) -> str:
    by_id = {it["id"].lower(): it for it in items}
    cats = {c: sum(1 for it in items if category_of(it) == c) for c in ("REAL", "GATE", "NONE")}
    n_read = cats["REAL"] + cats["GATE"]
    n_write = cats["REAL"]
    n_level1 = WANT_SUBZERO + 1  # 0x1F is a no-op with sub != 0
    n_proven = n_write - len(readme["unproven"])
    grades = {g: sum(1 for it in items if it.get("evidence") == g) for g in ("A", "B")}
    # 21 of the 24 read rows map to a value table: the two GATE rows have no table at all, and
    # 0x1A's live value (0x08) is not in its table (items.json in_sub_values == False).
    unmapped = [
        it for it in items
        if category_of(it) == "GATE" or it.get("in_sub_values") is False
    ]
    mapped = n_read - len(unmapped)
    unmapped_ids = "、".join(f"`{it['id']}`" for it in unmapped)

    def ids_in_page_order(id_set: set[str]) -> str:
        return "、".join(f"`{it['id']}`" for it in items if it["id"].lower() in id_set)

    nameless_ids = ids_in_page_order(readme["nameless"])
    iface_write_rows = [r for r in pages[0]["rows"] if r != "Language"]
    preview_rows = sum(len(p["rows"]) for p in pages if p["preview"])
    iface_rows = sum(len(p["rows"]) for p in pages if not p["preview"])
    if preview_rows + iface_rows != WANT_ROWS:
        die("page model preview/interface split does not add up to 47 rows")

    L: list[str] = []
    a = L.append
    a("# 能力矩阵：每一行到底能做什么")
    a("")
    a("> **生成文件，不要手改。** 重新生成：`python docs/gen_capability.py`；校验：`--check`。")
    a("> 脚本把五个来源交叉核对，任何一处对不上就拒绝出文件（exit 1）。")
    a("")
    a("| 来源 | 它提供什么 | 本次用的值 |")
    a("|---|---|---|")
    a(f"| `out/page0-map/items.json` | 相机页 0 的 32 行：id、证据等级、`sub==0` 闸门、值表、真机 dump 回读 | sha256 `{provenance['items_sha'][:16]}…`（与 `page0_fields.h` 的 `P0_JSON_SHA256` 相同） |")
    a(f"| `port/gx9/navv10/README.md` §1 | 每行的显示名与 REAL/GATE/NONE 分类 | {WANT_CAM_ROWS} 行，{cats['REAL']} / {cats['GATE']} / {cats['NONE']} |")
    a(f"| `port/gx9/navv10/README.md` §5.1 / §6.2 / §8.6 | {WANT_SUBZERO} 个 `sub==0` id、{len(readme['unproven'])} 行写未证实（navv10 旧口径，navv14 已更正）、{len(readme['nameless'])} 个未命名 id | 与 items.json 逐项核对通过 |")
    a(f"| `port/gx9/navv10/nav_pages_v8.c` | navv9 的页面模型：{WANT_PAGES} 页 / {WANT_ROWS} 行 / {WANT_VALUES} 值（navv10 里逐字节相同） | {preview_rows} 行只显示、{iface_rows} 行 Interface |")
    a(f"| `artifacts/GX9LDR_NAVV14.BIN` + `reports/navv14-2026-12-09.md` | 当前载荷的尺寸/哈希/断言数 | **{navv14['size']}** / `{navv14['sha8']}…` / **{navv14['assertions']} 条** |")
    a("")
    a(f"> navv10 产物：`artifacts/GX9LDR_NAVV10.BIN` **{readme['bin_size']}**，封尾 sha256 `{readme['bin_sha8']}…`，**{readme['assertions']} 条断言**。")
    a(f"> **当前载荷是 navv14**：`artifacts/GX9LDR_NAVV14.BIN` **{navv14['size']}**，封尾 sha256 `{navv14['sha8']}…`，**{navv14['assertions']} 条自有断言**。")
    a("> navv14 把 `0x07` / `0x36` / `0x7C` 的回读改到存储字段，并解释 `0x1A` 的单调闸门；")
    a("> 行内标了「navv14」的以 navv14 为准，其余行仍是 navv10 的口径。**navv14 也没有上过真机。**")
    a("> 本表只覆盖**相机页 0**（界面第 10 页）；相机页 9 的 17 读 / 16 写路径与 LUT 三行不在这里，")
    a("> 见 `reports/navv11-2026-12-09.md`、`reports/navv13-2026-12-09.md`。")
    a(f"> **navv10 二进制**从未上过真机：下面的\"真写\"是\"运行时有这条写路径、离线用真固件字节证过\"，")
    a("> 不是\"真机上按一下确认变过\"。真机状态见 README 的\"已验证 / 尚未验证\"两张表。")
    a("")
    a("## 0. 怎么读这张表")
    a("")
    a("| 列 | 含义 |")
    a("|---|---|")
    a("| 页 | 界面角标 1–10。页 1 = Interface（我们自己的页），页 2–9 = 内容页，**页 10 = Camera = 相机自己的第 0 页**（`REAL=1` 时才有）。 |")
    a("| 行 | `#行号` + `0xID` + 显示名。行号是相机页 0 表里的顺序（`0x05EB08E0` 起 32 行），也是屏幕上的顺序。 |")
    a("| 真读 | 这一行画出来的值**来自相机 RAM 的设置镜像**（`p_peek16/8/32(mirror+off)`），不是占位值。 |")
    a("| 真写 | 按 SET 确认后，值走**固件自己的** level-2 commit（`p_call(0x04270043)`），写完回读校验。 |")
    a("| `sub==0` → 原生 | 这一行的 `sub` 指针是空：level-2 闸门不会放行，SET 改走 level-1（`0x0426F412`），**打开相机自己的界面**。 |")
    a("| 证据 | `A` = 真固件字节 / 真机 RAM dump 的直接证据；`B` = 结构 + 值表推断；`C` 级生成器直接拒绝（不写）。 |")
    a("| 未证实 | 这一行里**没有被离线证据覆盖**的部分。空 = 该行在离线范围内已经证完。 |")
    a("")
    a("> **`REAL=0` 时这一切都不存在**：页 10 不出现（9 页），`p0_*` 第一行就 return，")
    a("> 帧/日志/站点与 navv9 逐字节等价（`test_navv10_equiv.py` 42 条）。回退就是改 CFG。")
    a("")
    a("## 1. 一页纸数字")
    a("")
    a("| 问题 | 答案 |")
    a("|---|---|")
    a(f"| 相机页 0 有多少行 | **{WANT_CAM_ROWS}** |")
    a(f"| 真读 | **{n_read} 行**（{cats['REAL']} REAL + {cats['GATE']} GATE；{cats['NONE']} 行没有字段） |")
    a(f"| 真写（写路径） | **{n_write} 行**（全部 REAL；写完必回读）；按「可写」口径 **{n_write - 1} 行**（`0x0007` row `state=2` 不计，红队 P1-1） |")
    a(f"| navv10 的 {n_proven}/{n_write} 闭环 | 旧口径（离线写 → 回读 → 还原）。navv14 把 `0x07` / `0x36` / `0x7C` 的回读改到存储字段，`0x1A` 改两步；**仍未上真机** |")
    a(f"| navv10 的 {len(readme['unproven'])} 行「写不进」 | navv14 归因：`0x07` / `0x36` 是回读读错派生字段（写成功），`0x1A` 是单调闸门（单发按设计不写，`L1A2STEP=1` 两步可写）——不是“外设依赖” |")
    a(f"| `sub==0` 行 | **{WANT_SUBZERO} 行**；再加 `0x001F`（no-op 但 sub≠0）= **{n_level1} 行**走 level-1 打开原生界面 |")
    a(f"| 没有字段、行尾 `*` | **{cats['NONE']} 行** |")
    a(f"| 证据等级 | A {grades['A']} 行 / B {grades['B']} 行 / C 0 行（C 会被 `gen_fields.py` 拒绝） |")
    a(f"| 名称未定（显示原始值码） | **{len(readme['nameless'])} 个 GX9 新 id**：{nameless_ids} |")
    a(f"| 值表对不上（显示 `?`、只读） | **{len(unmapped)} 行**：{unmapped_ids} —— 两个 GATE 有字段没有值表；`0x1A` 的 `0x08` 在 navv14 显示 **AUTO**、可编辑（`0x0008` 仍不进值表） |")
    a("")
    a(f"## 2. 相机页 0（界面第 10 页）—— {WANT_CAM_ROWS} 行")
    a("")
    a("| 页 | 行 | 真读 | 真写 | `sub==0` → 原生 | 证据 | 未证实 |")
    a("|---:|---|---|---|---|---|---|")
    for pos, it in enumerate(items):
        r = readme["rows"][pos]
        iid = it["id"]
        read, write = cell_truth(it)
        native = cell_native(it)
        ev = it.get("evidence") or "?"
        flags = []
        iid_l = iid.lower()
        if iid_l in NAVV14_ROW_FLAG:
            flags.append(NAVV14_ROW_FLAG[iid_l])
        elif iid_l in readme["unproven"]:
            flags.append("⚠ 写未证实（离线回读被改回）")
        if native.startswith("是") or native.startswith("否（no-op"):
            flags.append("⚠ level-1 屏幕交接未证实")
        if iid.lower() in readme["nameless"]:
            flags.append("⚠ 名称未定（显示原始码）")
        a(f"| 10 | `#{pos}` `{iid}` {r['name']} | {read} | {write} | {native} | {ev} | {'；'.join(flags) if flags else '—'} |")
    a("")
    a(f"### 2.1 这 {WANT_CAM_ROWS} 行里，三种类别的行为")
    a("")
    a("| 类别 | 行数 | 屏幕 | 按 SET |")
    a("|---|---:|---|---|")
    a(f"| **REAL** | {cats['REAL']} | 相机真实值；反查值表得到索引，反查不到显示 `?` | 进改值态；确认 = level-2 commit + 回读校验 |")
    a(f"| **GATE** | {cats['GATE']} | 读原始值，但没有值表可对 → `?` | level-1：打开相机自己的界面（不是写字段） |")
    a(f"| **NONE** | {cats['NONE']} | `?` + 行尾 `*` | level-1：打开相机自己的界面 |")
    a("")
    a("两个细节，文档里常被说错：")
    a("")
    a(f"1. **{n_read} 行真读，但只有 {mapped} 行能反查到值表**：`p0rd n={n_read} map={mapped} unk={len(unmapped)} none={cats['NONE']}`。")
    a(f"   {len(unmapped)} 个 `?` 是 {unmapped_ids} —— 两个 GATE 有字段但没有值表；`0x1A` 的 `0x08` 在 navv14 显示 AUTO、可编辑（不是新值，是同一字节族里 ISO 半边的合法值）。")
    a("2. **位域由固件读-改-写**：6 个位域分布在 4 个 32 位字（`0x18`/`0x17` → `mirror+0x3904`、")
    a("   `0x8D` → `mirror+0x3908`、`0x36` → `mirror+0x390C`、`0x7E`/`0x7C` → `mirror+0x3910`）。")
    a("   我们只调 case 体，固件自己 `bfi`；但“邻位一位不动”不是 6/6 都验过——`0x8D` 写 bit26 会把")
    a("   整字改成 `eep_fix` 的值，见 `redteam-navv11` 的位域审计。")
    a("")
    a(f"## 3. NOVA 页 1–9 —— {WANT_ROWS} 行")
    a("")
    a(f"页 1 = Interface 是我们自己的页；页 2–9 是相机设置的\"预览\"。**除页 1 的 {len(iface_write_rows)} 行写卡外，")
    a("这些行不改相机**。旧文档写的\"页 1–5 只改显示\"是 6 页时代的范围；navv6 起内容页已扩到 8 页。")
    a("")
    a("| 页 | 行 | 按 SET/确认后的真实效果 | 真读 | 真写 | 未证实 |")
    a("|---:|---|---|---|---|---|")
    for page_no, page in enumerate(pages, start=1):
        for row_no, label in enumerate(page["rows"]):
            if page["preview"]:
                effect = "只改我们自己的显示变量：不写卡、不改相机（行尾 `*` + \"仅预览\" help）"
            elif label == "Language":
                effect = "只读：只显示卡上的语言（1 个值），不切换界面"
            elif label == "Accent colour":
                effect = "写 `NOVAUI.CFG`（我们的设置）+ 立即改变我们界面的强调色"
            else:
                effect = "写 `NOVAUI.CFG`（我们的设置，重插卡读回），不改相机"
            read = "否"
            write = "否（写卡）" if (not page["preview"] and label != "Language") else "否"
            a(f"| {page_no} | `#{row_no}` {label} | {effect} | {read} | {write} | 真机未验证（navv9 全部未上机） |")
    a("")
    a("> 为什么保留这些行：它们是 NOVA 菜单模型的移植目标，页面/值列表按上游 `pages.c` 搬过来。")
    a("> navv8 起每行都带 `*` 和\"仅预览\"help，**不再把编出来的当前值当真值**；但\"把值真正写进相机\"")
    a(f"> 仍只完成了页 10 的 {n_write} 条写路径（按「可写」口径 {n_write - 1} 行；navv10 起）。")
    a("")
    a("## 4. 这张表没有说的")
    a("")
    a("- **真机状态**：navv4 及之后（含 navv11–navv14）全部没有上过真机。这里写\"是\"只代表代码里有这条路、离线证过。")
    a("- **写会不会让相机重新取景 / 闪一下**：未知（固件成功收尾会 `bl 0x413E53A / 0x41AFE5E`，语义未定名）。")
    a("- **level-1 的屏幕交接**：`P0L1=1` 会调固件打开处理器并立刻释放冻结帧；相机原生界面是否马上可见、")
    a("  时序是否安全，**未验证**。不回来就按 Fn2 或关机（只写 RAM）。")
    a("- **运行期值状态**：闸门查的是\"值\"的 `state`，不是行的。真机上某些值可能被相机置为不可用，")
    a("  那时 SET 会 `ok=0 why=back` —— 这是设计，不是 bug。")
    a("- **4 个 GX9 新 id 的名字**：`page0-map` 里没有，本表不猜，按原始码显示。")
    a("")
    a("---")
    a("")
    a(f"生成：`docs/gen_capability.py` · items.json `{provenance['items_sha'][:16]}…` · "
      f"`page0_fields.h:P0_JSON_SHA256` 一致 · navv10 `{readme['bin_size']}` / `{readme['bin_sha8']}…`")
    a("")
    return "\n".join(L)


def main() -> int:
    # The document contains the "⚠" marker; a GBK console (the Windows default here) cannot
    # print it.  The file itself is always written as UTF-8.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser(description="generate docs/CAPABILITY-MATRIX.md")
    ap.add_argument("--items", help="path to out/page0-map/items.json")
    ap.add_argument("--readme", default=str(README), help="path to port/gx9/navv10/README.md")
    ap.add_argument("--nav-pages", default=str(NAV_PAGES), help="path to nav_pages_v8.c")
    ap.add_argument("--fields-h", default=str(FIELDS_H), help="path to page0_fields.h")
    ap.add_argument("--out", default=str(OUT_DOC), help="output markdown")
    ap.add_argument("--check", action="store_true", help="exit 1 if the file on disk differs")
    ap.add_argument("--stdout", action="store_true", help="print, write nothing")
    args = ap.parse_args()

    items_path = find_items(args.items)
    items = load_items(items_path)["items"]
    readme = load_readme(Path(args.readme))
    pages = load_page_model(Path(args.nav_pages))
    pinned = load_pinned_json_sha(Path(args.fields_h))
    navv14 = load_navv14()

    actual_sha = hashlib.sha256(items_path.read_bytes()).hexdigest()
    if actual_sha != pinned:
        die(
            f"{items_path} sha256 {actual_sha[:16]}… != P0_JSON_SHA256 {pinned[:16]}… "
            "(the JSON changed after the navv10 build; rebuild or point --items at the built map)"
        )
    cross_check(items, readme)

    provenance = {"items_sha": actual_sha}
    text = render_matrix(items, readme, pages, provenance, navv14)

    if args.stdout:
        sys.stdout.write(text)
        return 0

    out = Path(args.out)
    if args.check:
        if not out.exists():
            die(f"{out} does not exist (run without --check to write it)")
        if out.read_text(encoding="utf-8") != text:
            die(f"{out} is stale: regenerate with `python docs/gen_capability.py`")
        print(f"PASS  {out.relative_to(ROOT)} matches the sources")
        return 0

    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {out.relative_to(ROOT)}")
    print(
        f"  page 10: {WANT_CAM_ROWS} rows, read {WANT_REAL + WANT_GATE}, write paths {WANT_REAL} "
        f"({WANT_REAL - 1} counted writable; 0x0007 state=2 excluded), sub==0 {WANT_SUBZERO}, none {WANT_NONE}"
    )
    print(f"  pages 1-9: {WANT_PAGES} pages / {WANT_ROWS} rows / {WANT_VALUES} values")
    print(f"  current payload: navv14 {navv14['size']} / {navv14['sha8']}… / {navv14['assertions']} assertions")
    print(f"  items.json sha256 {actual_sha[:16]}… == P0_JSON_SHA256")
    return 0


if __name__ == "__main__":
    sys.exit(main())
