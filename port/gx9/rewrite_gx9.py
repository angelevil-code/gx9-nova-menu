#!/usr/bin/env python3
"""rewrite_gx9.py -- three-level firmware-address rewriter: GX80 v1.2 -> GX80 v1.3 -> DC-GX9.

The upstream NOVA port13 toolchain moves *one* camera's sources between two firmware
versions (`extract_addrs.py` inventories, `mkv13.py` rewrites one delta and refuses on
anything unverified).  This script keeps that discipline but crosses models:

    v1.2 literal  --(addrmap_v12_v13.tsv `v13` column)-->  v1.3 address
    v1.3 address  --(GX9 maps, class high|single only)-->  GX9 address

and it reuses `repo/developer/tools/port13/extract_addrs.py` (`scan_file`, `classify`,
`region`, `strip`) so the inventory rules are literally the upstream ones, not a
re-implementation.

FAIL-CLOSED CONTRACT (default, no flag)
    Every literal that looks like a firmware address must resolve through BOTH levels
    with class `high` or `single`.  If even one does not, the script writes the full
    per-site report and exits 2 **without producing a source tree**.  A tree with raw
    v1.2 addresses in it is worse than no tree: it builds, and then writes the wrong
    code into someone's camera.

    Exit codes: 0 = tree complete (all sites resolved), or --check, or the --allow-partial
                    tree was written (its NOT_FOR_DEVICE marker is the real signal)
                1 = bad input or internal error
                2 = strict refusal (unresolved sites; no tree emitted)

--allow-partial  (compile verification only)
    Unresolved sites keep their original v1.2 literal, the tree is stamped
    `NOT_FOR_DEVICE`, the unresolved sites are written to `GX9_UNRESOLVED.tsv` and the
    tree's build.sh prints a warning banner.  A partial tree a) is not a device build,
    b) still trips `port/gx9/check_literals.py` (that is the point of the gate), but
    c) compiles, so the compiler can tell us whether the *rewrite mechanics* are sound.
    Exit 0: the partial tree was produced.  Check `rewrite_summary.json` / the marker.

SCOPE (the same roots the task names, and the same skips extract_addrs uses for
version-independent files):
    repo/developer/src/**   .c .h .S .inc   (minus src/fwid.h, src/fwdisp.c)
    repo/developer/sdk/gx80.h
    repo/developer/emu.py
    repo/developer/test/**  .py .c .h .inc  (minus test/fw/**)
`repo/` is only ever read.

REPORT
    build/gx9/REWRITE_REPORT.tsv   one row per literal occurrence examined
    build/gx9/rewrite_summary.json every number in reports/rewrite.md
    build/gx9/tree/                the rewritten tree (only when it is safe / partial)

See reports/rewrite.md for the measured coverage and the table backlog.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent          # nova-gx9/port/gx9
NOVA = HERE.parent.parent                       # nova-gx9
EXTRACT_DIR = NOVA / "repo/developer/tools/port13"
sys.dont_write_bytecode = True                   # repo/ is read-only: never drop __pycache__ there
if str(EXTRACT_DIR) not in sys.path:
    sys.path.insert(0, str(EXTRACT_DIR))

import extract_addrs as X                        # noqa: E402  (upstream inventory rules)
# ----------------------------------------------------------------------------------
# constants / policy
# ----------------------------------------------------------------------------------
#: only these evidence classes may be rewritten (task rule; `medium`/`REFUSE` never)
ACCEPT_CLASSES = {"high", "single"}

#: extract_addrs skips these by design (they hold BOTH firmware versions already)
SKIP_FILES = {"src/fwid.h", "src/fwdisp.c", "fwdisp.ld"}

#: upstream also excludes the v1.2/v1.3 fixture tree under test/
SKIP_PREFIXES = ("test/fw/",)

#: files that are raw firmware *bytes*, not address tables.  `unhook_tab.inc` holds the
#: 68 patch sites' original instruction words; a value there can coincide with a v1.2
#: address (0x01d22594 is an instruction word, not a pointer).  Rewriting such a value
#: to a GX9 address corrupts the unhook table silently -> they are refused, not skipped,
#: because the table MUST be regenerated from GX9 bytes before a device build.
OPAQUE_FILES = {"src/unhook_tab.inc": "68 patch-site instruction words; regenerate from GX9 bytes"}

#: addrmap region -> the five buckets the task asks about
REGION_GROUP = {
    "program_code": "code", "program_data": "data", "settings_ram": "settings",
    "ram": "ram", "ram_uncached": "ram",
    "postboot1": "postboot", "postboot2": "postboot", "postboot5": "postboot",
    "nova_own": "nova_own", "mmio": "mmio",
}
REGION_ORDER = ("code", "data", "settings", "ram", "postboot", "nova_own", "mmio", "unknown")

LIT_ANY = re.compile(r"0x([0-9a-fA-F]{1,8})")


# ----------------------------------------------------------------------------------
# small helpers
# ----------------------------------------------------------------------------------
def hx(v: int) -> str:
    return f"0x{v:08x}" if v else ""


def fingerprint(path: Path) -> dict:
    if not path.exists():
        return {"path": str(path), "present": False}
    b = path.read_bytes()
    return {"path": str(path), "present": True, "bytes": len(b),
            "sha256": hashlib.sha256(b).hexdigest()}


def read_tsv(path: Path) -> list[list[str]]:
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if line.strip():
                rows.append(line.split("\t"))
    return rows


def col(header: list[str], *names: str) -> int | None:
    for n in names:
        if n in header:
            return header.index(n)
    return None


def cell(row: list[str], idx: int | None) -> str:
    if idx is None or idx >= len(row):
        return ""
    return row[idx]


def parse_hex(s: str) -> int:
    s = (s or "").strip()
    if not s or s.lower() in {"-", "none", "0x"}:
        return 0
    try:
        return int(s, 16)
    except ValueError:
        return 0


def region_group(region: str) -> str:
    return REGION_GROUP.get(region, region or "unknown")


def fmt_literal(old: str, new: int) -> str:
    """Re-emit a literal in the same shape as the old one (mkv13.py's `fmt`)."""
    m = re.fullmatch(r"(0[xX])([0-9a-fA-F]+)([uUlL]*)", old)
    if not m:
        return f"0x{new:x}"
    pre, dig, suf = m.groups()
    width = len(dig)
    s = f"{new:0{width}x}"
    if dig.isupper() or (any(c.isalpha() for c in dig) and dig == dig.upper()):
        s = s.upper()
    return pre + s + suf


# ----------------------------------------------------------------------------------
# map model
# ----------------------------------------------------------------------------------
@dataclass(frozen=True)
class V13Row:
    v12: int
    v13: int
    conf: str
    region: str
    kind: str


@dataclass(frozen=True)
class L2Row:
    channel: str
    v13: int
    gx9: int
    cls: str
    region: str
    v12: int = 0
    note: str = ""


@dataclass
class Decision:
    decision: str                 # rewrite | refuse | skip
    reason: str = ""
    detail: str = ""
    v13: int = 0
    gx9: int = 0
    cls: str = ""
    channel: str = ""
    region: str = ""


@dataclass
class Site:
    rel: str
    line: int
    col: int
    start: int
    end: int
    text: str
    value: int
    kind: str
    region: str = ""
    d: Decision = field(default_factory=lambda: Decision("skip"))


class Maps:
    """Loaded, validated mapping evidence.  All lookup is by the v1.3 address."""

    def __init__(self, maps_root: Path):
        self.root = maps_root
        self.v12v13: dict[int, V13Row] = {}
        self.v12v13_extra: dict[int, V13Row] = {}
        self.l2: dict[int, list[L2Row]] = {}
        self.loaded: dict[str, str] = {}        # channel -> path or '(absent)'
        self.skipped: list[str] = []
        self.equiv_report: list[dict] = []
        self.anchor_report: dict = {}

    # -- level 1 -------------------------------------------------------------------
    def load_v12_v13(self, path: Path) -> None:
        if not path.exists():
            raise SystemExit(f"rewrite_gx9: missing level-1 map {path}")
        rows = read_tsv(path)
        h = rows[0]
        i12, i13 = col(h, "v12"), col(h, "v13")
        ic, ir, ik = col(h, "confidence"), col(h, "region"), col(h, "kind")
        if i12 is None or i13 is None:
            raise SystemExit(f"rewrite_gx9: {path} has no v12/v13 columns")
        for r in rows[1:]:
            v12 = parse_hex(cell(r, i12))
            if not v12:
                continue
            self.v12v13[v12] = V13Row(v12, parse_hex(cell(r, i13)),
                                      cell(r, ic).strip(), cell(r, ir).strip(), cell(r, ik).strip())
        self.loaded["v12_v13"] = str(path)

    # -- level 2 -------------------------------------------------------------------
    def _add(self, row: L2Row) -> None:
        if not row.v13:
            return
        bucket = self.l2.setdefault(row.v13, [])
        key = (row.channel, row.gx9, row.cls)
        if all((b.channel, b.gx9, b.cls) != key for b in bucket):
            bucket.append(row)

    def load_gx9_table(self, channel: str, path: Path, gx9_cols=("gx9",),
                       v13_col="v13", v12_col="v12", cls_col="class",
                       region_col="region") -> bool:
        """Generic v12/v13 -> GX9 table loader (final map, data_map, postboot maps)."""
        if not path.exists():
            self.loaded[channel] = "(absent)"
            return False
        rows = read_tsv(path)
        h = rows[0]
        ig = col(h, *gx9_cols)
        i13 = col(h, v13_col)
        i12 = col(h, v12_col)
        ic = col(h, cls_col, "conf", "confidence")
        ir = col(h, region_col)
        if ig is None or (i13 is None and i12 is None):
            self.skipped.append(f"{channel}: {path.name} has no usable columns")
            self.loaded[channel] = f"(unparsed) {path}"
            return False
        n = 0
        for r in rows[1:]:
            v12 = parse_hex(cell(r, i12))
            v13 = parse_hex(cell(r, i13)) if i13 is not None else 0
            if not v13 and v12:
                # a v12-only table: normalise the key to v1.3 via the level-1 map
                v13 = self.v12v13.get(v12).v13 if v12 in self.v12v13 else 0
            if not v13:
                continue
            self._add(L2Row(channel, v13, parse_hex(cell(r, ig)), cell(r, ic).strip(),
                            cell(r, ir).strip(), v12))
            n += 1
        self.loaded[channel] = f"{path} ({n} rows)"
        return True

    def load_hook_sites(self, path: Path) -> bool:
        """hook_sites.tsv: `gx80_addr` is a **v1.3** address (reports/hook-sites.md §1).

        The other GX9 tables key on the v1.3 address too, so a hook row whose site is
        only known as a hook (e.g. the postboot1 swap funnel) can still resolve.
        """
        if not path.exists():
            self.loaded["hook_sites"] = "(absent)"
            return False
        rows = read_tsv(path)
        h = rows[0]
        ia = col(h, "gx80_addr")
        ig = col(h, "gx9_addr")
        ic = col(h, "class")
        if ia is None or ig is None or ic is None:
            self.skipped.append(f"hook_sites: {path.name} has no gx80_addr/gx9_addr/class")
            self.loaded["hook_sites"] = f"(unparsed) {path}"
            return False
        n = 0
        for r in rows[1:]:
            v13 = parse_hex(cell(r, ia))
            if not v13:
                continue
            name = cell(r, col(h, "name"))
            self._add(L2Row("hook_sites", v13, parse_hex(cell(r, ig)), cell(r, ic).strip(),
                            "postboot1" if v13 >= 0x920000 else "program_code", 0, name))
            n += 1
        self.loaded["hook_sites"] = f"{path} ({n} rows, keyed by v1.3 site address)"
        return True

    # -- validation-only channels ---------------------------------------------------
    def check_equivalents(self, path: Path, accepted: dict[int, L2Row]) -> None:
        """equivalents.json is name-keyed; its `src_func` is a third address baseline.

        Measured: 9/10 `src_func` are v1.3 values but not the v1.3 of their own SDK
        entry (fs_open: src_func 0x31784c vs addrmap_v12_v13 0x31784c? -> see report),
        so it cannot key a literal lookup.  Its `dst` is validated against the accepted
        GX9 map instead: every names-resolved SDK entry must agree with the map.
        """
        if not path.exists():
            self.loaded["equivalents"] = "(absent)"
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        have = {row.gx9 for row in accepted.values()}
        for name, d in sorted(data.items()):
            dst = parse_hex(str(d.get("dst", "")))
            self.equiv_report.append({
                "name": name, "src_func": str(d.get("src_func", "")), "dst": d.get("dst"),
                "dst_in_accepted_map": bool(dst) and dst in have,
            })
        self.loaded["equivalents"] = f"{path} ({len(self.equiv_report)} entries, validation only)"

    def check_anchors(self, path: Path, accepted: dict[int, L2Row]) -> None:
        if not path.exists():
            self.loaded["lfr_anchors"] = "(absent)"
            return
        rows = read_tsv(path)
        h = rows[0]
        iaddr, iver = col(h, "addr"), col(h, "verified")
        verified = set()
        total = 0
        for r in rows[1:]:
            total += 1
            a = parse_hex(cell(r, iaddr))
            if a and cell(r, iver).strip() == "verified":
                verified.add(a)
        hit = sorted(a for a in {row.gx9 for row in accepted.values()} if a in verified)
        self.anchor_report = {"anchors": total, "verified": len(verified),
                              "accepted_gx9_hitting_a_verified_anchor": len(hit),
                              "hits": [hx(a) for a in hit]}
        self.loaded["lfr_anchors"] = f"{path} ({total} anchors, {len(verified)} verified, validation only)"

    # -- lookup --------------------------------------------------------------------
    def resolve(self, value: int) -> Decision:
        exact = value in self.v12v13
        base = value & ~1
        if not exact and base in self.v12v13:
            key, thumb = base, bool(value & 1)
        elif exact:
            key, thumb = value, False
        else:
            return Decision("refuse", "L1_MISSING",
                            "v1.2 address not in addrmap_v12_v13.tsv")
        row1 = self.v12v13[key]
        region = region_group(row1.region)
        if row1.conf and row1.conf != "high":
            return Decision("refuse", "L1_LOWCONF", f"v1.2->v1.3 confidence {row1.conf!r}", region=region)
        if not row1.v13:
            return Decision("refuse", "L1_EMPTY", "v13 column empty", region=region)
        v13 = row1.v13
        rows = self.l2.get(v13, [])
        if not rows:
            return Decision("refuse", "L2_ABSENT", f"v1.3 {hx(v13)} not in any GX9 table", v13=v13, region=region)
        accepted = [r for r in rows if r.cls in ACCEPT_CLASSES]
        if not accepted:
            classes = "; ".join(sorted({f"{r.channel}={r.cls or '(none)'}" for r in rows}))
            return Decision("refuse", "L2_CLASS", f"no high/single evidence for v1.3 {hx(v13)}: {classes}",
                            v13=v13, region=region)
        gx9s = {r.gx9 for r in accepted if r.gx9}
        if not gx9s:
            return Decision("refuse", "L2_ZERO", "accepted rows carry no GX9 address", v13=v13, region=region)
        if len(gx9s) > 1:
            detail = "; ".join(f"{r.channel}={hx(r.gx9)}({r.cls})" for r in accepted)
            return Decision("refuse", "CONFLICT", f"accepted channels disagree: {detail}",
                            v13=v13, region=region)
        gx9 = gx9s.pop()
        cls = "high" if any(r.cls == "high" for r in accepted) else "single"
        channels = "+".join(sorted({r.channel for r in accepted}))
        new = gx9 | (1 if thumb else 0)
        if new == value:
            return Decision("skip", "NOOP_IDENTITY", "mapped value equals the v1.2 literal",
                            v13=v13, gx9=gx9, cls=cls, channel=channels, region=region)
        return Decision("rewrite", "", "", v13=v13, gx9=new, cls=cls, channel=channels, region=region)


# ----------------------------------------------------------------------------------
# inventory
# ----------------------------------------------------------------------------------
def scoped_files(root: Path) -> list[tuple[Path, str]]:
    """The four roots named by the task, with extract_addrs' version-independent skips."""
    out: list[tuple[Path, str]] = []
    src = root / "src"
    if src.is_dir():
        for p in sorted(src.rglob("*")):
            if p.is_file() and p.suffix in {".c", ".h", ".S", ".inc"}:
                out.append((p, "src/" + p.relative_to(src).as_posix()))
    sdk = root / "sdk" / "gx80.h"
    if sdk.is_file():
        out.append((sdk, "sdk/gx80.h"))
    emu = root / "emu.py"
    if emu.is_file():
        out.append((emu, "emu.py"))
    test = root / "test"
    if test.is_dir():
        for p in sorted(test.rglob("*")):
            if p.is_file() and p.suffix in {".py", ".c", ".h", ".inc"}:
                out.append((p, "test/" + p.relative_to(test).as_posix()))
    return [(p, rel) for p, rel in out
            if rel not in SKIP_FILES and not rel.startswith(SKIP_PREFIXES)]


def load_universe(maps_root: Path) -> dict[int, str]:
    """Exactly check_literals.py's address universe: union map `v12` + SDK catalog `gx80`."""
    uni: dict[int, str] = {}
    union = maps_root / "gx9_port" / "gx9_addrmap_union.tsv"
    if union.exists():
        rows = read_tsv(union)
        i = col(rows[0], "v12") if rows else None
        for r in rows[1:]:
            v = parse_hex(cell(r, 0 if i is None else i))
            if v:
                uni[v] = "union"
    rep = maps_root / "gx9_sdk_report.json"
    if rep.exists():
        data = json.loads(rep.read_text(encoding="utf-8"))
        for e in data.get("entries", []):
            v = parse_hex(str(e.get("gx80", "")))
            if v:
                uni[v] = "catalog"
    return uni


def strip_comments_only(text: str, lang: str) -> str:
    """Blank comments (same length) but keep strings.

    Needed because `extract_addrs.asm_strings()` restores quoted asm-looking text from
    the *raw* file, including quotes that sit inside a `/* ... */` comment.  Without
    this check the rewriter would "translate" a comment that documents a v1.2 address
    (no gate benefit -- check_literals strips comments -- and it destroys evidence).
    """
    out = list(text)
    i, n = 0, len(text)

    def blank(a: int, b: int) -> None:
        for k in range(a, b):
            if out[k] != "\n":
                out[k] = " "

    while i < n:
        c = text[i]
        if lang == "py":
            if c == "#":
                j = text.find("\n", i)
                j = n if j < 0 else j
                blank(i, j)
                i = j
                continue
            if text.startswith(('"""', "'''"), i):
                q = text[i:i + 3]
                j = text.find(q, i + 3)
                i = n if j < 0 else j + 3
                continue
            if c in ('"', "'"):
                j = i + 1
                while j < n and text[j] != c and text[j] != "\n":
                    j += 2 if text[j] == "\\" else 1
                i = j + 1
                continue
        else:
            if text.startswith("/*", i):
                j = text.find("*/", i + 2)
                j = n if j < 0 else j + 2
                blank(i, j)
                i = j
                continue
            if text.startswith("//", i) or (lang == "S" and c == "@"):
                j = text.find("\n", i)
                j = n if j < 0 else j
                blank(i, j)
                i = j
                continue
            if c == '"' or c == "'":
                j = i + 1
                while j < n and text[j] != c and text[j] != "\n":
                    j += 2 if text[j] == "\\" else 1
                i = j + 1
                continue
        i += 1
    return "".join(out)


def inventory(root: Path, universe: dict[int, str], maps: Maps) -> list[Site]:
    sites: list[Site] = []
    for path, rel in scoped_files(root):
        rows, text = X.scan_file(str(path), rel)
        X.classify(rows)
        lang = "S" if rel.endswith(".S") else "py" if rel.endswith(".py") else "c"
        no_comment = strip_comments_only(text, lang)
        for r in rows:
            value = r["value"]
            base = value & ~1
            in_uni = value in universe or base in universe
            kind = r["kind"]
            addr_kind = kind.startswith("addr:")
            if not (in_uni or addr_kind):
                continue
            site = Site(rel, r["line"], r["col"], r["start"], r["end"], r["text"], value, kind)
            if no_comment[r["start"]:r["end"]].strip() == "":
                site.d = Decision("skip", "COMMENT_TEXT",
                                  "literal sits inside a comment (v1.2 evidence, not code); "
                                  "the gate strips comments, so rewriting it would only destroy evidence")
            elif rel in OPAQUE_FILES:
                site.d = Decision("refuse", "ENC_TABLE", OPAQUE_FILES[rel])
            elif kind == "noaddr":
                site.d = Decision("skip", "NOADDR",
                                  "extract_addrs reviewed this as a constant, not an address"
                                  + (" (gate counts it: grep-only hit)" if in_uni else ""))
            elif kind == "enc":
                site.d = Decision("skip", "ENC",
                                  "firmware byte/instruction word, must be re-taken from GX9 bytes")
            elif kind == "UNDECIDED":
                site.d = Decision("refuse", "UNDECIDED",
                                  "shifting-region literal not in NONADDR; upstream refuses these")
            else:
                site.d = maps.resolve(value)
                if site.d.decision != "rewrite":
                    site.d.detail = (site.d.detail + f" [{kind}]").strip()
            base = value & ~1
            site.region = site.d.region or (
                region_group(maps.v12v13[base].region) if base in maps.v12v13
                else region_group(X.region(value) or "unknown"))
            sites.append(site)
    return sites


def canonical_src_sites(root: Path, universe: dict[int, str]) -> list[tuple[str, int, int]]:
    """Reproduce port/gx9/check_literals.py's 992/760 measurement (src/ only, exact match).

    check_literals strips comments but NOT string literals, and scans only src/ -- so a
    couple of its hits are grep-only matches inside strings.  Keeping its rules here
    lets the report state the same 992/760 number the payload gate states.
    """
    try:
        import check_literals as CL
    except ImportError:
        return []

    def _strip(text: str) -> str:
        """check_literals renamed its comment stripper in a later revision."""
        if hasattr(CL, "strip_comments"):
            return CL.strip_comments(text)
        if hasattr(CL, "mask_c"):
            return CL.mask_c(text)[0]
        return text

    sites: list[tuple[str, int, int]] = []
    src = root / "src"
    skip = {"src/fwid.h", "src/fwdisp.c"}
    for p in sorted(src.rglob("*")):
        if not p.is_file() or p.suffix not in {".c", ".h", ".S", ".inc"}:
            continue
        rel = "src/" + p.relative_to(src).as_posix()
        if rel in skip:
            continue
        text = _strip(p.read_text(encoding="utf-8", errors="replace"))
        for ln, line in enumerate(text.splitlines(), 1):
            for m in LIT_ANY.finditer(line):
                v = int(m.group(1), 16)
                if v in universe:
                    sites.append((rel, ln, v))
    return sites


def gate_only_sites(sites: list[Site], canonical: list[tuple[str, int, int]], maps: Maps) -> int:
    """Add report rows for check_literals hits that are not address occurrences.

    check_literals.py strips C comments but not C string literals, and its comment
    stripper does not know the assembler's `@` comments -- so a quoted "bl 0x2b903e"
    or a `@ ... at 0x1651da` note counts as a raw address.  No correct rewrite can
    clear those; they are recorded here as gate false positives, not as work.
    """
    have = {(s.rel, s.line, s.value) for s in sites}
    added = 0
    for rel, ln, v in canonical:
        if (rel, ln, v) in have:
            continue
        where = "assembler `@` comment" if rel.endswith((".S", ".s")) else "string literal"
        s = Site(rel, ln, 0, -1, -1, f"0x{v:x}", v, "gate-only")
        s.d = Decision("refuse", "GATE_ONLY",
                       f"check_literals counts a literal inside a {where}; "
                       "not an address occurrence (gate false positive, cannot be cleared by rewriting)")
        base = v & ~1
        s.region = (region_group(maps.v12v13[base].region) if base in maps.v12v13
                    else region_group(X.region(v) or "unknown"))
        sites.append(s)
        added += 1
    return added


# ----------------------------------------------------------------------------------
# statistics
# ----------------------------------------------------------------------------------
def count_by(iterable, key):
    out: dict[str, int] = {}
    for item in iterable:
        k = key(item)
        out[k] = out.get(k, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))


def build_stats(sites: list[Site], canonical: list[tuple[str, int, int]],
                universe: dict[int, str], maps: Maps) -> dict:
    # map (file,line,value) -> decision, to attach decisions to the canonical subset
    by_spot: dict[tuple[str, int, int], Decision] = {}
    for s in sites:
        by_spot.setdefault((s.rel, s.line, s.value), s.d)

    def canon_decision(rel: str, ln: int, v: int) -> tuple[Decision, bool]:
        d = by_spot.get((rel, ln, v))
        if d is not None:
            return d, False
        # gate-only hit (string literal / not scanned by extract_addrs)
        return Decision("refuse", "GATE_ONLY", "check_literals-only hit (string literal)"), True

    canon_rows = []
    for rel, ln, v in canonical:
        d, gate_only = canon_decision(rel, ln, v)
        canon_rows.append({"file": rel, "line": ln, "value": v, "d": d, "gate_only": gate_only})

    distinct: dict[int, Decision] = {}
    for rel, ln, v in canonical:
        d, _ = canon_decision(rel, ln, v)
        prev = distinct.get(v)
        if prev is None or (prev.decision != "rewrite" and d.decision == "rewrite"):
            distinct[v] = d

    # An address is only *gate-clean* when every canonical occurrence of it is
    # rewritten; e.g. 0x182408 is rewritten in fw.c but still sits in a tramp.S @
    # comment, which check_literals cannot distinguish from code.
    occ: dict[int, set[str]] = {}
    for rel, ln, v in canonical:
        occ.setdefault(v, set()).add(canon_decision(rel, ln, v)[0].decision)
    gate_clean = sum(1 for s in occ.values() if s == {"rewrite"})

    def region_of(v: int, d: Decision) -> str:
        if d.region:
            return d.region
        base = v & ~1
        if base in maps.v12v13:
            return region_group(maps.v12v13[base].region)
        for row in maps.l2.get(v, []):
            if row.region:
                return region_group(row.region)
        return region_group(X.region(v) or "unknown")

    per_region: dict[str, dict[str, int]] = {}
    for v, d in distinct.items():
        reg = region_of(v, d)
        slot = per_region.setdefault(reg, {"total": 0, "rewrite": 0, "refuse": 0, "skip": 0})
        slot["total"] += 1
        slot[d.decision if d.decision in ("rewrite", "refuse", "skip") else "refuse"] += 1

    refusal_reasons: dict[str, int] = {}
    for v, d in distinct.items():
        if d.decision != "rewrite":
            refusal_reasons[d.reason] = refusal_reasons.get(d.reason, 0) + 1

    # Which table says what about each refused address -- this is the "which map do I
    # fill next" table.  A key like "gx9_addrmap_final=REFUSE" means the only evidence
    # is a refused row; "gx9_addrmap_final=REFUSE; data_map=medium" means the data map
    # saw it but at medium confidence.
    refusal_evidence: dict[str, int] = {}
    refusal_by_region: dict[str, dict[str, int]] = {}
    for v, d in distinct.items():
        if d.decision == "rewrite":
            continue
        key = evidence_label(maps, d)
        refusal_evidence[key] = refusal_evidence.get(key, 0) + 1
        reg = region_of(v, d)
        slot = refusal_by_region.setdefault(reg, {})
        slot[key] = slot.get(key, 0) + 1

    canonical_stats = {
        "literal_occurrences": len(canonical),
        "distinct_addresses": len(distinct),
        "translatable_addresses": sum(1 for d in distinct.values() if d.decision == "rewrite"),
        "gate_clean_addresses": gate_clean,
        "partially_translated_addresses": sum(1 for d in distinct.values() if d.decision == "rewrite") - gate_clean,
        "refused_addresses": sum(1 for d in distinct.values() if d.decision != "rewrite"),
        "translatable_occurrences": sum(1 for r in canon_rows if r["d"].decision == "rewrite"),
        "refused_occurrences": sum(1 for r in canon_rows if r["d"].decision != "rewrite"),
        "gate_only_occurrences": sum(1 for r in canon_rows if r["gate_only"]),
        "by_region": {r: per_region[r] for r in sorted(per_region, key=lambda x: (REGION_ORDER.index(x) if x in REGION_ORDER else 99))},
        "refusal_reasons": dict(sorted(refusal_reasons.items(), key=lambda kv: (-kv[1], kv[0]))),
        "refusal_evidence": dict(sorted(refusal_evidence.items(), key=lambda kv: (-kv[1], kv[0]))),
        "refusal_by_region": {r: dict(sorted(refusal_by_region[r].items(), key=lambda kv: (-kv[1], kv[0])))
                              for r in sorted(refusal_by_region)},
    }

    all_region: dict[str, dict[str, int]] = {}
    for s in sites:
        slot = all_region.setdefault(s.region or "unknown",
                                     {"total": 0, "rewrite": 0, "refuse": 0, "skip": 0})
        slot["total"] += 1
        slot[s.d.decision] += 1

    scope_stats = {
        "sites_examined": len(sites),
        "sites_by_decision": count_by(sites, lambda s: s.d.decision),
        "sites_by_reason": count_by(sites, lambda s: s.d.reason or "(rewrite)"),
        "sites_by_file": count_by(sites, lambda s: s.rel),
        "sites_by_region": {r: all_region[r] for r in sorted(all_region, key=lambda x: (REGION_ORDER.index(x) if x in REGION_ORDER else 99))},
        "distinct_addresses": len({s.value & ~1 for s in sites}),
        "rewritable_files": sorted({s.rel for s in sites if s.d.decision == "rewrite"}),
        "conflicts": _conflicts(sites),
    }
    return {"canonical": canonical_stats, "scope": scope_stats}


def _conflicts(sites: list[Site]) -> list[dict]:
    """Distinct GX9 addresses where two accepted channels disagree (all refused)."""
    out: dict[int, dict] = {}
    for s in sites:
        if s.d.reason != "CONFLICT":
            continue
        rec = out.setdefault(s.value & ~1, {
            "value": hx(s.value & ~1), "v13": hx(s.d.v13),
            "detail": s.d.detail, "occurrences": 0, "files": [],
        })
        rec["occurrences"] += 1
        loc = f"{s.rel}:{s.line}"
        if len(rec["files"]) < 4 and loc not in rec["files"]:
            rec["files"].append(loc)
    return [out[k] for k in sorted(out)]


def evidence_label(maps: Maps, d: Decision) -> str:
    """Stable one-line label for *why* an address is refused (which table said what)."""
    if d.reason == "L1_MISSING":
        return "L1: v1.2 address not in addrmap_v12_v13.tsv"
    if d.reason == "GATE_ONLY":
        return "gate false positive (string / @ comment)"
    if d.reason == "CONFLICT":
        tail = d.detail.split("accepted channels disagree: ")[-1].strip()
        return "CONFLICT: " + (tail or "accepted channels disagree")
    rows = maps.l2.get(d.v13, [])
    if not rows:
        return "(no table row)"
    return "; ".join(sorted({f"{r.channel}={r.cls or '(none)'}" for r in rows}))


def gate_snapshot(tree: Path, universe: dict[int, str]) -> dict:
    """check_literals.py's count, computed on the emitted tree (same rules)."""
    sites = canonical_src_sites(tree, universe)
    return {"literal_occurrences": len(sites),
            "distinct_addresses": len({v for _, _, v in sites})}


# ----------------------------------------------------------------------------------
# tree
# ----------------------------------------------------------------------------------
def write_text(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        f.write(text)


def copy_repo_tree(src: Path, dst: Path) -> None:
    ignore = shutil.ignore_patterns("out", "tmp.*", "__pycache__", ".git")
    shutil.copytree(src, dst, ignore=ignore)


def apply_edits(root: Path, sites: list[Site]) -> int:
    edits_by_file: dict[str, list[Site]] = {}
    for s in sites:
        if s.d.decision == "rewrite":
            edits_by_file.setdefault(s.rel, []).append(s)
    n = 0
    for rel, items in edits_by_file.items():
        p = root / rel
        text = p.read_text(encoding="utf-8")
        for s in sorted(items, key=lambda x: -x.start):
            if text[s.start:s.end] != s.text:
                raise SystemExit(
                    f"rewrite_gx9: internal offset mismatch in {rel}:{s.line} "
                    f"({text[s.start:s.end]!r} != {s.text!r}) -- refusing to write a corrupt tree")
            new = fmt_literal(s.text, s.d.gx9)
            text = text[:s.start] + new + text[s.end:]
            s.d.detail = f"{s.d.detail} -> {new}".strip()
            n += 1
        write_text(p, text)
    return n


BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".bin", ".ico", ".webp", ".zip",
                   ".woff", ".woff2", ".ttf", ".7z", ".gz", ".pyc"}
LIT_TOKEN = re.compile(r"0[xX][0-9a-fA-F]+[uUlL]*")


def verify_rewritten(repo: Path, tree: Path, sites: list[Site]) -> list[str]:
    """Prove the emitted tree differs from repo/ only at the reported literal sites.

    Reads every text file in both trees, requires equal line counts, and for every
    changed line requires (a) the non-literal text to be identical and (b) each changed
    literal to be exactly `fmt_literal(old, mapped GX9)` of a rewrite row on that line.
    """
    problems: list[str] = []
    per_file: dict[str, dict[int, list[Site]]] = {}
    for s in sites:
        if s.d.decision == "rewrite":
            per_file.setdefault(s.rel, {}).setdefault(s.line, []).append(s)
    for p in repo.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(repo).as_posix()
        if rel.split("/")[0] in ("out",) or "__pycache__" in rel or p.suffix.lower() in BINARY_SUFFIXES:
            continue
        q = tree / rel
        if not q.exists():
            problems.append(f"{rel}: missing from the tree")
            continue
        if p.read_bytes() == q.read_bytes():
            continue
        if rel not in per_file:
            problems.append(f"{rel}: changed but has no rewrite row")
            continue
        a = p.read_text(encoding="utf-8", errors="replace").splitlines()
        b = q.read_text(encoding="utf-8", errors="replace").splitlines()
        if len(a) != len(b):
            problems.append(f"{rel}: line count changed {len(a)} -> {len(b)}")
            continue
        rows = per_file[rel]
        for i, (sa, sb) in enumerate(zip(a, b), 1):
            if sa == sb:
                continue
            if i not in rows:
                problems.append(f"{rel}:{i}: changed but no rewrite row")
                continue
            if LIT_TOKEN.sub("<L>", sa) != LIT_TOKEN.sub("<L>", sb):
                problems.append(f"{rel}:{i}: non-literal text changed")
                continue
            got = {int(m.group(0).rstrip("uUlL"), 16) for m in LIT_TOKEN.finditer(sb)}
            for s in rows[i]:
                if int(fmt_literal(s.text, s.d.gx9).rstrip("uUlL"), 16) not in got:
                    problems.append(f"{rel}:{i}: expected {s.text} -> {fmt_literal(s.text, s.d.gx9)}")
    for rel in per_file:
        if not (repo / rel).exists():
            problems.append(f"{rel}: rewrite row for a file that does not exist in repo")
    return problems


def prepare_tree(tree: Path, nova: Path, log: list[str]) -> dict:
    """Make the copied tree a GX9 build tree: link scripts + the one build.sh tweak.

    Must match what port/gx9/build-tree.sh's default path does:
      nova.ld / nova_payload.ld <- port/gx9/nova_gx9.ld / nova_payload_gx9.ld
      build.sh: ` -O3 ` -> ` ${OPT:--O2} `  (the same single change build/README.md documents)
    """
    for src_rel, dst_rel in (("port/gx9/nova_gx9.ld", "nova.ld"),
                             ("port/gx9/nova_payload_gx9.ld", "nova_payload.ld")):
        shutil.copyfile(nova / src_rel, tree / dst_rel)
        log.append(f"copy {src_rel} -> {dst_rel}")

    b = tree / "build.sh"
    t = b.read_text(encoding="utf-8")
    if "${OPT:--O2}" in t:
        pass
    elif " -O3 " in t:
        t = t.replace(" -O3 ", " ${OPT:--O2} ", 1)
        write_text(b, t)
        log.append("build.sh: -O3 -> ${OPT:--O2}")
    else:
        raise SystemExit("rewrite_gx9: tree/build.sh has neither -O3 nor ${OPT:--O2}; upstream changed?")

    # memplan is the single source of truth for the anchor (same values build-tree.sh checks)
    plan = json.loads((nova / "out/gx9_memplan.json").read_text(encoding="utf-8"))
    layout = plan.get("layout", {})
    chosen = plan.get("chosen", {})
    want = [layout.get("payload_base"), layout.get("slot_end"),
            chosen.get("hole_end") or layout.get("hole_end"), layout.get("far_base")]
    for f in ("nova.ld", "nova_payload.ld"):
        text = (tree / f).read_text(encoding="utf-8").lower()
        for v in want:
            if v and str(v).lower() not in text:
                raise SystemExit(f"rewrite_gx9: {f} does not contain memplan value {v} -- stale")
    log.append("link scripts match out/gx9_memplan.json anchors")
    return {"anchors_checked": [str(v) for v in want if v]}


def _fix_build_sh(tree, base: str, slot_end: str) -> None:
    """Point the tree's build.sh defaults at the GX9 layout.

    A bare `./build.sh` would otherwise link GX9 code at the GX80 base
    (0x80c000) and print the GX80 limit (00910000).  That is a silent
    wrong-binary trap, so it is fixed here (Python, not shell: the bundled
    sed on this host is WinuxCmd's and does not handle ${...} patterns).
    """
    p = Path(tree) / "build.sh"
    if not p.is_file():
        return
    text = p.read_text(encoding="utf-8", errors="replace")
    text = text.replace("BASE=${1:-0x80c000}", f"BASE=${{1:-{base}}}")
    text = text.replace("(limit 00910000)", f"(limit {slot_end})")
    p.write_text(text, encoding="utf-8")


def emit_tree(args, union_sites: list[Site], stats: dict, partial: bool,
              unresolved: list[Site], summary: dict) -> Path:
    nova = NOVA
    tree = Path(args.out_tree)
    tmp = tree.parent / f".{tree.name}.tmp-{os.getpid()}"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.parent.mkdir(parents=True, exist_ok=True)
    copy_repo_tree(nova / "repo/developer", tmp)
    n_edits = apply_edits(tmp, union_sites)
    problems = verify_rewritten(nova / "repo/developer", tmp, union_sites)
    if problems:
        shutil.rmtree(tmp)
        for x in problems[:20]:
            print(f"rewrite_gx9: VERIFY FAIL {x}", file=sys.stderr)
        raise SystemExit(f"rewrite_gx9: tree verification failed ({len(problems)} problem(s)); nothing published")
    summary["verification"] = {"only_reported_literals_changed": True, "problems": 0,
                               "line_level": True, "files_scanned": "all text files"}
    prep_log: list[str] = []
    prepare_tree(tmp, nova, prep_log)

    # provenance / safety markers
    marker = {
        "tool": "port/gx9/rewrite_gx9.py",
        "mode": "partial" if partial else "strict",
        "not_for_device": partial,
        "repo": "repo/developer",
        "level1_map": "repo/developer/tools/port13/addrmap_v12_v13.tsv",
        "level2_maps": {k: str(v) for k, v in summary["maps"].items()},
        "sites_rewritten": n_edits,
        "sites_unresolved": len(unresolved),
        "generated_at": summary["generated_at"],
    }
    (tmp / ".gx9-rewrite.json").write_text(json.dumps(marker, indent=1) + "\n", encoding="utf-8")

    if partial:
        (tmp / "NOT_FOR_DEVICE").write_text(
            "GX9 PARTIAL TREE -- NOT FOR DEVICE\n"
            "================================\n"
            f"{len(unresolved)} firmware-address literal(s) are unresolved and still contain\n"
            "their GX80 v1.2 value.  This tree exists ONLY for compile verification\n"
            "(`--allow-partial`); it must never be packed into a payload or written to a\n"
            "camera.  Per-site list: GX9_UNRESOLVED.tsv; full report:\n"
            "build/gx9/REWRITE_REPORT.tsv; numbers: reports/rewrite.md.\n", encoding="utf-8")
        with (tmp / "GX9_UNRESOLVED.tsv").open("w", encoding="utf-8", newline="") as f:
            f.write("loc\tliteral\tv13\tgx9\tclass\treason\tdetail\n")
            for s in sorted(unresolved, key=lambda x: (x.rel, x.line, x.col)):
                f.write("\t".join([f"{s.rel}:{s.line}", s.text, hx(s.d.v13), hx(s.d.gx9),
                                   s.d.cls or "-", s.d.reason or "-",
                                   (s.d.detail or "").replace("\t", " ")]) + "\n")
        # a banner in the build so nobody mistakes the artefact for a device build
        b = tmp / "build.sh"
        t = b.read_text(encoding="utf-8")
        banner = ('echo "GX9-PARTIAL TREE: NOT FOR DEVICE -- unresolved v1.2 literals remain (see NOT_FOR_DEVICE)" >&2\n')
        if banner not in t:
            t = t.replace("set -e\n", "set -e\n" + banner, 1)
            write_text(b, t)

    # publish atomically
    if tree.exists():
        ours = (tree / ".gx9-rewrite.json").exists()
        if not ours:
            shutil.rmtree(tmp)
            raise SystemExit(f"rewrite_gx9: {tree} exists and was not produced by this tool; refusing to overwrite")
        shutil.rmtree(tree)
    shutil.move(str(tmp), str(tree))

    summary["tree"] = {"path": str(tree),
                       "files": sum(1 for p in tree.rglob("*") if p.is_file()),
                       "edits": n_edits, "preparation": prep_log}
    return tree


# ----------------------------------------------------------------------------------
# main
# ----------------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Three-level GX9 firmware-address rewriter (fail-closed by default).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="exit 0 = complete tree / --check, 1 = bad input, 2 = fail-closed refusal; "
               "--allow-partial exits 0 once the partial tree is written (marked NOT_FOR_DEVICE).")
    ap.add_argument("--repo", default=str(NOVA / "repo/developer"), help="source tree (read-only)")
    ap.add_argument("--maps", default=str(NOVA / "out"), help="directory holding the mapping tables")
    ap.add_argument("--out-tree", default=str(NOVA / "build/gx9/tree"), help="rewritten tree destination")
    ap.add_argument("--report", default=str(NOVA / "build/gx9/REWRITE_REPORT.tsv"))
    ap.add_argument("--summary", default=str(NOVA / "build/gx9/rewrite_summary.json"))
    ap.add_argument("--allow-partial", action="store_true",
                    help="compile verification only: keep unresolved literals, stamp NOT_FOR_DEVICE")
    ap.add_argument("--check", action="store_true", help="inventory + coverage only; write no tree")
    ap.add_argument("--max-print", type=int, default=15)
    args = ap.parse_args(argv)

    # `--check` must not clobber the artefacts of the last real rewrite run: unless the
    # caller names paths explicitly, it writes its own check-only report/summary.
    if args.check:
        if args.report == str(NOVA / "build/gx9/REWRITE_REPORT.tsv"):
            args.report = str(NOVA / "build/gx9/rewrite_check.tsv")
        if args.summary == str(NOVA / "build/gx9/rewrite_summary.json"):
            args.summary = str(NOVA / "build/gx9/rewrite_check.json")

    repo = Path(args.repo).resolve()
    maps_root = Path(args.maps).resolve()
    if not (repo / "src").is_dir():
        print(f"rewrite_gx9: no src/ under {repo}", file=sys.stderr)
        return 1

    maps = Maps(maps_root)
    maps.load_v12_v13(repo / "tools/port13/addrmap_v12_v13.tsv")
    maps.load_gx9_table("gx9_addrmap_final", maps_root / "gx9_port/gx9_addrmap_final.tsv")
    maps.load_gx9_table("data_map", maps_root / "data_map.tsv", gx9_cols=("dst",))
    # postboot tables are produced by a sibling agent; pick them up when they exist
    maps.load_gx9_table("postboot_map", maps_root / "postboot_map.tsv", gx9_cols=("dst_addr", "gx9", "dst"))
    maps.load_gx9_table("postboot_map_ghidra", maps_root / "postboot_map_ghidra.tsv", gx9_cols=("gx9", "dst"))
    maps.load_hook_sites(maps_root / "hook_sites.tsv")

    # postboot tables are in container address space; the runtime image is
    # +0x3BB0000 away (verified: 10/10 shared rows agree after rebasing).
    PB_REBASE = 0x3BB0000
    for v13, rows in list(maps.l2.items()):
        fixed = []
        for r in rows:
            if r.channel in ("postboot_map_ghidra", "hook_sites") and r.gx9 and r.gx9 < 0x03E80000:
                r = L2Row(r.channel, r.v13, r.gx9 + PB_REBASE, r.cls, r.region, r.v12)
            fixed.append(r)
        maps.l2[v13] = fixed

    # accepted GX9 rows (for the validation-only channels)
    accepted: dict[int, L2Row] = {}
    for v13, rows in maps.l2.items():
        ok = [r for r in rows if r.cls in ACCEPT_CLASSES and r.gx9]
        if ok:
            accepted[v13] = sorted(ok, key=lambda r: (r.cls != "high", r.channel))[0]
    maps.check_equivalents(maps_root / "equivalents.json", accepted)
    maps.check_anchors(maps_root / "lfr_anchors.tsv", accepted)

    universe = load_universe(maps_root)
    if not universe:
        print("rewrite_gx9: empty address universe (no union map / SDK report)", file=sys.stderr)
        return 1

    sites = inventory(repo, universe, maps)
    canonical = canonical_src_sites(repo, universe)
    gate_only_sites(sites, canonical, maps)
    stats = build_stats(sites, canonical, universe, maps)

    rewrites = [s for s in sites if s.d.decision == "rewrite"]
    unresolved = [s for s in sites if s.d.decision == "refuse"]
    skipped = [s for s in sites if s.d.decision == "skip"]

    summary = {
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "mode": ("check" if args.check else ("partial" if args.allow_partial else "strict")),
        "repo": str(repo),
        "universe": {"addresses": len(universe), "union": str(maps_root / "gx9_port/gx9_addrmap_union.tsv"),
                     "sdk_report": str(maps_root / "gx9_sdk_report.json")},
        "maps": maps.loaded,
        "map_skips": maps.skipped,
        "inputs": {
            "level1": fingerprint(repo / "tools/port13/addrmap_v12_v13.tsv"),
            "gx9_addrmap_final": fingerprint(maps_root / "gx9_port/gx9_addrmap_final.tsv"),
            "gx9_addrmap_union": fingerprint(maps_root / "gx9_port/gx9_addrmap_union.tsv"),
            "data_map": fingerprint(maps_root / "data_map.tsv"),
            "hook_sites": fingerprint(maps_root / "hook_sites.tsv"),
            "postboot_map": fingerprint(maps_root / "postboot_map.tsv"),
            "postboot_map_ghidra": fingerprint(maps_root / "postboot_map_ghidra.tsv"),
            "equivalents": fingerprint(maps_root / "equivalents.json"),
            "lfr_anchors": fingerprint(maps_root / "lfr_anchors.tsv"),
            "gx9_sdk_report": fingerprint(maps_root / "gx9_sdk_report.json"),
            "gx9_memplan": fingerprint(NOVA / "out/gx9_memplan.json"),
            "extract_addrs": fingerprint(EXTRACT_DIR / "extract_addrs.py"),
        },
        "level1": {"addrs": len(maps.v12v13),
                   "v13_present": sum(1 for r in maps.v12v13.values() if r.v13),
                   "confidence": count_by(maps.v12v13.values(), lambda r: r.conf or "(none)")},
        "level2": {
            "distinct_v13_keys": len(maps.l2),
            "classes": count_by([r for rows in maps.l2.values() for r in rows], lambda r: r.cls or "(none)"),
            "channels": count_by([r for rows in maps.l2.values() for r in rows], lambda r: r.channel),
        },
        "equivalents_validation": maps.equiv_report,
        "anchor_validation": maps.anchor_report,
        "counts": {
            "sites_examined": len(sites),
            "rewrite": len(rewrites),
            "refuse": len(unresolved),
            "skip": len(skipped),
        },
        "stats": stats,
    }

    # ---- report ------------------------------------------------------------------
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    with report.open("w", encoding="utf-8", newline="") as f:
        f.write("file\tline\tcol\tloc\tkind\tregion\torig\tv13\tgx9\tclass\tchannel\tdecision\treason\tdetail\n")
        for s in sorted(sites, key=lambda x: (x.rel, x.line, x.col)):
            f.write("\t".join([
                s.rel, str(s.line), str(s.col), f"{s.rel}:{s.line}", s.kind, s.region or "unknown",
                s.text, hx(s.d.v13), hx(s.d.gx9), s.d.cls or "-", s.d.channel or "-",
                s.d.decision, s.d.reason or "-", (s.d.detail or "").replace("\t", " "),
            ]) + "\n")

    Path(args.summary).parent.mkdir(parents=True, exist_ok=True)
    Path(args.summary).write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")

    # ---- console -----------------------------------------------------------------
    c = stats["canonical"]
    sc = stats["scope"]
    print(f"rewrite_gx9: repo {repo}")
    print("  level-1  addrmap_v12_v13.tsv: "
          f"{summary['level1']['addrs']} addresses, v13 present {summary['level1']['v13_present']}")
    print("  level-2  tables: " + ", ".join(f"{k}" for k in summary["maps"]))
    print(f"  inventory: {sc['sites_examined']} literal(s) in scope, "
          f"{len(rewrites)} rewrite / {len(unresolved)} refuse / {len(skipped)} skip")
    for name in ("gx9_addrmap_final", "data_map", "hook_sites", "postboot_map", "postboot_map_ghidra"):
        print(f"    {name:22s} {summary['maps'].get(name, '(absent)')}")
    print(f"  check_literals-parity subset (src/ only): "
          f"{c['literal_occurrences']} literal(s) at {c['distinct_addresses']} address(es) -> "
          f"translatable {c['translatable_addresses']}, refused {c['refused_addresses']}")
    print("  per region (distinct addresses):")
    for reg, row in c["by_region"].items():
        print(f"    {reg:10s} total {row['total']:4d}  rewrite {row['rewrite']:4d}  refuse {row['refuse']:4d}")
    print("  refusal reasons (distinct addresses): "
          + ", ".join(f"{k}={v}" for k, v in c["refusal_reasons"].items()))
    if sc["conflicts"]:
        print(f"  conflicts (refused; {len(sc['conflicts'])} distinct address(es)):")
        for x in sc["conflicts"][:args.max_print]:
            print(f"    {x['value']}  x{x['occurrences']}  {x['detail']}  ({', '.join(x['files'])})")
    eq_ok = sum(1 for e in maps.equiv_report if e["dst_in_accepted_map"])
    if maps.equiv_report:
        print(f"  equivalents.json cross-check: {eq_ok}/{len(maps.equiv_report)} dst values "
              f"appear in the accepted GX9 map")
    if maps.anchor_report:
        print(f"  lfr_anchors cross-check: {maps.anchor_report['accepted_gx9_hitting_a_verified_anchor']}"
              f" of {len(accepted)} accepted GX9 addresses hit a verified anchor")

    if args.check:
        print("rewrite_gx9: --check only; no tree written")
        return 0

    if not unresolved:
        tree = emit_tree(args, sites, stats, False, [], summary)
        _fix_build_sh(tree, "0x00a13000", "0x00B33000")
        summary["tree"]["gate_remaining"] = gate_snapshot(tree, universe)
        Path(args.summary).write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
        g = summary["tree"]["gate_remaining"]
        print(f"rewrite_gx9: COMPLETE tree written to {tree} "
              f"({summary['tree']['edits']} literal(s) rewritten; literal gate: "
              f"{g['literal_occurrences']} left)")
        return 0

    if args.allow_partial:
        tree = emit_tree(args, sites, stats, True, unresolved, summary)
        _fix_build_sh(tree, "0x00a13000", "0x00B33000")
        summary["tree"]["gate_remaining"] = gate_snapshot(tree, universe)
        Path(args.summary).write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
        g = summary["tree"]["gate_remaining"]
        print()
        print("  " + "=" * 74)
        print(f"  PARTIAL TREE (--allow-partial): {tree}")
        print(f"  {len(unresolved)} unresolved literal(s) keep their GX80 v1.2 value.")
        print(f"  literal gate still sees {g['literal_occurrences']} literal(s) at "
              f"{g['distinct_addresses']} address(es) -- it MUST refuse this tree")
        print("  Marker: NOT_FOR_DEVICE  /  list: GX9_UNRESOLVED.tsv")
        print("  This tree is for COMPILE VERIFICATION ONLY -- never for a device.")
        print("  " + "=" * 74)
        return 0

    # strict, and something did not resolve: no usable tree.
    out_tree = Path(args.out_tree)
    if out_tree.exists() and (out_tree / ".gx9-rewrite.json").exists():
        shutil.rmtree(out_tree)
        print(f"  removed stale tree {out_tree} (fail-closed: no usable tree on refusal)")
    print()
    print(f"rewrite_gx9: REFUSED -- {len(unresolved)} unresolved literal(s); no tree produced.")
    print("  top refusal reasons:")
    for k, v in list(c["refusal_reasons"].items())[:args.max_print]:
        print(f"    {k:12s} {v}")
    print(f"  full per-site report: {report}")
    print("  compile-verification only: re-run with --allow-partial (marks the tree NOT_FOR_DEVICE)")
    return 2


if __name__ == "__main__":
    sys.exit(main())
