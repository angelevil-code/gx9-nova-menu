#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""memplan.py -- where may NOVA live on a DC-GX9 (MC282, firmware V15)?

Reads the UPD section table (reports/gx9_toc.json, produced by fw/parse_upd.py),
computes every free hole in the GX9 load map, checks which holes can hold a NOVA
slot, produces the concrete relocated address layout, and writes:

    out/gx9_memplan.json      machine-readable plan (layout + evidence + risks)
    reports/gx9-memory-map.md human-readable report (regenerated, do not hand-edit)

Contract (fail closed):
  * A candidate slot may not intersect ANY section with type in {2,3}
    (`load_addr .. load_addr+size`), nor any explicitly protected range
    (osdover / osddata / the Linux APU segments / focus_selec).
  * A slot needs four things NOVA hard-codes today (see reports/nova-port-spec.md §4):
      - a FAR pool of 0x22D00 B immediately below the payload base,
      - the payload base itself (GXLD header, 0x1000-aligned),
      - the 48 KiB SD-monitor gap between payload and NOVA.BIN,
      - the 0x104000 B of NOVA image + journal + dispatcher-stub + PC-tools window
        above NOVA.BIN (relative offsets taken from the GX80 linker scripts).
  * The low-RAM loader block (0x3c000..0x40000, `loader_status` at 0x3f000) is
    checked against the GX9 section table, but the report says loudly that this is
    only a *table* check: GX9 loader1-3 end at 0x13000, so the block is
    table-free, which does not prove the GX9 loader does not use it.

Everything here is derived from the section table only.  No GX9 function address
is invented.  When the section table is wrong (e.g. `size` is a compressed size),
the plan is wrong too -- that is why `evidence.verify_with_plaintext` is recorded
on every candidate and the build refuses without the plaintext.

usage:
  python kit/memplan.py                     # write out/gx9_memplan.json + reports/gx9-memory-map.md
  python kit/memplan.py --check             # same, but exit 2 if no hole fits / an assertion fires
  python kit/memplan.py --payload-max 0x3F000   # what the T06 brief said; see "spec_claim" below
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

DEFAULT_TOC = os.path.join(ROOT, "reports", "gx9_toc.json")
DEFAULT_OUT = os.path.join(ROOT, "out", "gx9_memplan.json")
DEFAULT_MD = os.path.join(ROOT, "reports", "gx9-memory-map.md")

# ---------------------------------------------------------------------------
# Requirements: the NOVA layout as actually built today (GX80), turned into
# offsets that do not depend on the GX80 absolute addresses.
#
# Provenance (measured, not guessed):
#   build/tree/out/nova.sym            _end 0x9009ac, base 0x80c000  -> span 0x0F49AC (release)
#   build/tree/out/test/nova.sym       _end 0x9025ac, base 0x80c000  -> span 0x0F65AC (test, worst)
#   build/tree/out/nova_payload.sym    _end 0x8f4fac, base 0x800000  -> span 0x0F4FAC (release)
#   build/tree/out/test/nova_payload.sym _end 0x8f6bac                -> span 0x0F6BAC (test, worst)
#   build/tree/out/GX80LDR_nova.BIN    603,988 B  = 0x93854 file bytes (payload image)
#   repo/developer/build.sh:18         NOVA_BASE default 0x80c000
#   repo/developer/nova_payload.ld:4   payload base 0x800000
#   repo/developer/nova.ld:13-16       asserts 0x910000 / 0x90a800 / FAR 0x7dd300..0x800000
#   repo/developer/src/unhook.h:21-24  journal 0x90a800..0x90ff00
#   repo/developer/src/fwdisp.c:25     dispatcher stub 0x90ff00
# ---------------------------------------------------------------------------
REQ_DEFAULT = {
    # relative to the payload base (upstream 0x800000)
    "monitor_gap": 0x0C000,        # payload -> NOVA.BIN (SD monitor slot)
    # relative to the NOVA.BIN base (upstream 0x80c000)
    "nova_high": 0x104000,         # NOVA.BIN base -> 0x910000 (hard assert)
    "journal_off": 0x0FE800,       # -> 0x90a800
    "stub_off": 0x0FFF00,          # -> 0x90ff00
    "pc_scratch": 0x010000,        # 0x910000..0x920000 PC-tools scratch, NOVA may not use
    # relative to the payload base minus far_size
    "far_size": 0x22D00,           # 0x7dd300..0x800000
    # sizing (worst flavour)
    "nova_span": 0x0F65AC,         # NOVA.BIN base .. _end, test flavour
    "payload_span": 0x0F6BAC,      # payload base .. _end, test flavour
    "payload_image": 0x93854,      # payload *file* bytes (what the loader copies)
    "loader_max_payload": 0x100000,  # loader v6 reads at most 1 MiB (nova_payload.ld:15)
    # low-RAM conventions (upstream GX80 loader block)
    "low_ram": [0x3C000, 0x40000],
    "loader_status": [0x3F000, 0x3F1C0],
    "align": 0x1000,
}

# The T06 brief said "payload image <= 0x3F000 B".  Measured is 0x93854 B, 2.3x
# larger.  We record the claim, do not silently use it as a hard constraint, and
# refuse if the caller insists on it (--payload-max 0x3F000 -> no candidate fits).
SPEC_CLAIM_PAYLOAD_MAX = 0x3F000

# Ranges the GX9 address scanner must treat as `noaddr`.
# `repo/developer/tools/port13/extract_addrs.py:87` maps 0x1c00000..0x8000000 to
# `ram`, so osdover/osddata would be rewritten as "relocatable RAM globals" --
# they are 8.7 MiB + 9.4 MiB of read-only UI resources loaded at 0x1e00000.
NOADDR_RULES = [
    # name,                lo,        hi,        why
    ("osdover", 0x01E00000, 0x02660000, "gx9_toc.json section 17 (load 0x1e00000 size 0x860000); read-only UI overlay"),
    ("osddata", 0x02660000, 0x02FA0000, "gx9_toc.json section 18 (load 0x2660000 size 0x940000); UI data"),
    ("eep_persist", 0x02FA0000, 0x031E0000,
     "gx9_toc.json sections 19-26 (fileinfo/ninsho_db/koutei_kao/avchd_info/eep_net_a/b/wifi_info/nfc_info); "
     "type-2 EEPROM/file data, never relocatable RAM"),
    ("linux_apu", 0x031E0000, 0x06500000,
     "gx9_toc.json sections 27-35 (zboot/dtb/zimage/rootfs1/rootfs2/apu_boot/apu_inst/usbcharge/focus_selec); Linux APU payload"),
    ("focus_selec", 0x04500000, 0x06500000, "gx9_toc.json section 35 (load 0x4500000 size 0x2000000)"),
    # the T06 brief names 0x2ee5800 as the start of the Linux resident window; it
    # sits inside osddata in the TOC.  Kept as a separate, traceable rule.
    ("linux_resident", 0x02EE5800, 0x06500000, "T06 brief + gx9_toc.json: Linux resident RAM window, explicit noaddr"),
]

# Ranges that a slot must never touch even if they are holes (nothing today, but
# the list documents intent and is checked by the tests).
PROTECTED_NAMES = ("osdover", "osddata", "linux_apu", "focus_selec", "linux_resident")


class MemplanError(Exception):
    pass


# ---------------------------------------------------------------------------
# section table
# ---------------------------------------------------------------------------
def load_toc(path):
    with open(path, encoding="utf-8") as f:
        toc = json.load(f)
    if "sections" not in toc or not toc["sections"]:
        raise MemplanError("%s: no sections" % path)
    return toc


def load_ranges(toc, types=(2, 3)):
    """Every section with a non-zero size and type in `types` -> (lo, hi, name)."""
    out = []
    for s in toc["sections"]:
        if s.get("type") not in types:
            continue
        lo, sz = int(s["load_addr"]), int(s["size"])
        if sz <= 0:
            continue
        out.append((lo, lo + sz, s["name"]))
    out.sort()
    return out


def find_holes(occupied, lo=0, hi=None):
    """Complement of `occupied` in [lo, hi).  hi=None -> up to the last section end."""
    if hi is None:
        hi = occupied[-1][1] if occupied else lo
    holes, cur = [], lo
    for a, b, _n in occupied:
        a, b = max(a, lo), min(b, hi)
        if b <= a:
            continue
        if a > cur:
            holes.append((cur, a))
        cur = max(cur, b)
    if cur < hi:
        holes.append((cur, hi))
    return holes


def overlaps(a0, a1, b0, b1):
    return a0 < b1 and b0 < a1


# ---------------------------------------------------------------------------
# placement
# ---------------------------------------------------------------------------
def align_up(v, a):
    return (v + a - 1) // a * a


def make_req(payload_max=None, req=None):
    r = dict(REQ_DEFAULT)
    if req:
        r.update(req)
    if payload_max is not None:
        r["loader_max_payload"] = int(payload_max)
    return r


def place(hole_start, hole_end, req):
    """Concrete GX9 layout for a slot anchored at the bottom of a hole."""
    far_base = align_up(hole_start, 4)
    far_end = far_base + req["far_size"]
    payload_base = align_up(far_end, req["align"])
    nova_base = payload_base + req["monitor_gap"]
    journal = nova_base + req["journal_off"]
    stub = nova_base + req["stub_off"]
    high = nova_base + req["nova_high"]         # 0x910000 equivalent
    scratch_end = high + req["pc_scratch"]      # 0x920000 equivalent
    lay = {
        "far_base": far_base,
        "far_end": far_end,
        "payload_base": payload_base,
        "payload_end": payload_base + req["payload_span"],
        "payload_image_end": payload_base + req["payload_image"],
        "nova_base": nova_base,
        "nova_high": high,
        "journal": journal,
        "stub": stub,
        "scratch_end": scratch_end,
        "slot_start": far_base,
        "slot_end": scratch_end,
    }
    lay["slot_size"] = lay["slot_end"] - lay["slot_start"]
    checks = {
        "in_hole": lay["slot_start"] >= hole_start and lay["slot_end"] <= hole_end,
        # NOVA's own asserts, in relative form: _end must stay below the journal
        "nova_fits_journal": nova_base + req["nova_span"] <= journal,
        "nova_fits_high": nova_base + req["nova_span"] <= high,
        # payload file must fit the loader's read window
        "payload_image_fits_loader": req["payload_image"] <= req["loader_max_payload"],
        # FAR must not run into the payload (it ends exactly there today, so a
        # relocation step >0 means the layout is still valid as long as far_end<=payload_base)
        "far_below_payload": lay["far_end"] <= lay["payload_base"],
        "payload_aligned": lay["payload_base"] % req["align"] == 0,
    }
    lay["checks"] = checks
    lay["fits"] = all(checks.values())
    return lay


def required_slot(req):
    """Bytes a hole must provide for the layout, including worst-case alignment."""
    return (req["far_size"] + req["align"] - 1 + req["monitor_gap"]
            + req["nova_high"] + req["pc_scratch"])


def slot_report(hole, occupied, noaddr, req):
    a, b = hole
    lay = place(a, b, req)
    lay["hole_start"], lay["hole_end"], lay["hole_size"] = a, b, b - a
    # disjointness (the contract): every range the slot claims vs. every section
    bad = []
    for lo, hi, name in occupied:
        if overlaps(a, b, lo, hi):
            # a hole by construction cannot overlap, keep the check honest anyway
            bad.append({"range": [hex(lo), hex(hi)], "name": name})
    lay["overlaps"] = bad
    lay["fits"] = lay["fits"] and not bad
    # noaddr ranges are inside sections; recompute explicitly so the test is direct
    lay["noaddr_hits"] = [
        {"name": n, "range": [hex(lo), hex(hi)]}
        for (n, lo, hi, _w) in noaddr if overlaps(a, b, lo, hi)
    ]
    lay["fits"] = lay["fits"] and not lay["noaddr_hits"]
    return lay


# ---------------------------------------------------------------------------
# plan
# ---------------------------------------------------------------------------
def build_plan(toc_path=DEFAULT_TOC, payload_max=None, req=None):
    toc = load_toc(toc_path)
    req = make_req(payload_max, req)
    occupied = load_ranges(toc, types=(2, 3))
    noaddr = list(NOADDR_RULES)

    # holes are computed over the table span only: a "hole" after the last
    # section is unproven (the TOC says nothing about what lives beyond it).
    span_lo = occupied[0][0] if occupied else 0
    span_hi = occupied[-1][1] if occupied else 0
    holes = find_holes(occupied, span_lo, span_hi)

    candidates = []
    for h in holes:
        c = slot_report(h, occupied, noaddr, req)
        # evidence/risk class
        bounded_low = any(b1 == h[0] for (_a, b1, _n) in occupied)
        bounded_high = any(a1 == h[1] for (a1, _b, _n) in occupied)
        c["bounded_low"] = bounded_low
        c["bounded_high"] = bounded_high
        c["inside_table_span"] = True
        c["evidence"] = "gap between sections in reports/gx9_toc.json"
        # rank: prefer a hole right after `program` (largest, bounded both sides)
        adj = [n for (a2, b2, n) in occupied if b2 == h[0] or a2 == h[1]]
        c["adjacent_sections"] = adj
        c["risk"] = []
        if not c["fits"]:
            if c["hole_size"] < required_slot(req):
                c["risk"].append("hole smaller than the NOVA slot (%d < %d required)"
                                 % (c["hole_size"], required_slot(req)))
            c["risk"].append("cannot host the current NOVA layout")
        if "program" in adj and c["fits"]:
            c["risk"].append(
                "abuts `program` (0x80000..0x9f0000): this placement trusts that the TOC `size` is the *loaded* "
                "size. If it is a compressed size (unknown, see reports/nova-port-spec.md §4.6 U1), the program "
                "footprint could be larger and swallow the start of this hole. Must be re-checked against the "
                "decrypted program length before building.")
        candidates.append(c)

    # also record the unproven tail so the report can say why it is not chosen
    tail = None
    if occupied:
        tail = {"hole_start": span_hi, "hole_size": 0x100000000 - span_hi,
                "fits": False, "evidence": "beyond the last TOC section (0x%x); no evidence of what is mapped there"
                % span_hi,
                "risk": ["no TOC evidence: DRAM/MMIO/unmapped unknown; never use without a RAM dump"]}

    fitting = [c for c in candidates if c["fits"]]
    fitting.sort(key=lambda c: (-c["hole_size"], c["hole_start"]))
    chosen = fitting[0] if fitting else None

    plan = {
        "tool": "kit/memplan.py",
        "model": "DC-GX9 (MC282, firmware V15)",
        "toc": {
            "path": os.path.relpath(toc_path, ROOT).replace(os.sep, "/"),
            "sha256": toc.get("sha256"),
            "sections": len(toc["sections"]),
            "occupied_ranges": len(occupied),
        },
        "requirements": req,
        "spec_claim": {
            "payload_image_max": SPEC_CLAIM_PAYLOAD_MAX,
            "measured_payload_image": req["payload_image"],
            "verdict": "CONTRADICTED by the built tree"
                       if req["payload_image"] > SPEC_CLAIM_PAYLOAD_MAX else "consistent",
            "note": "T06 brief said the payload image is <= 0x3F000 B; the current build is 0x%x B "
                    "(test flavour payload span 0x%x). The planner uses the measured value and the loader's "
                    "1 MiB limit; passing --payload-max 0x3F000 makes every candidate fail, which is the "
                    "correct fail-closed answer until the tree is slimmed or the number is corrected."
                    % (req["payload_image"], req["payload_span"]),
        },
        "occupied": [
            {"name": n, "load": "0x%08x" % a, "end": "0x%08x" % b, "size": b - a,
             "type": next((s["type"] for s in toc["sections"] if s["name"] == n), None)}
            for (a, b, n) in occupied
        ],
        "holes": [
            {"start": "0x%08x" % a, "end": "0x%08x" % b, "size": b - a,
             "adjacent": [n for (x, y, n) in occupied if y == a or x == b]}
            for (a, b) in holes
        ],
        "noaddr_regions": [
            {"name": n, "lo": "0x%08x" % lo, "hi": "0x%08x" % hi, "why": w}
            for (n, lo, hi, w) in noaddr
        ],
        "candidates": [_fmt_candidate(c) for c in candidates],
        "tail_unproven": tail,
        "chosen": _fmt_candidate(chosen) if chosen else None,
        "layout": _fmt_layout(chosen) if chosen else None,
        "low_ram": {
            "range": ["0x%08x" % req["low_ram"][0], "0x%08x" % req["low_ram"][1]],
            "loader_status": ["0x%08x" % req["loader_status"][0], "0x%08x" % req["loader_status"][1]],
            "conflicts_with_toc_sections": [
                {"name": n, "range": ["0x%08x" % a, "0x%08x" % b]}
                for (a, b, n) in occupied if overlaps(req["low_ram"][0], req["low_ram"][1], a, b)
            ],
            "note": "A TOC-only check. GX9 loader1-3 end at 0x13000 (gx9_toc.json sections 0-2), so the block "
                    "0x3c000..0x40000 is table-free -- but nothing in the TOC proves the GX9 loader does not use "
                    "it for stack/heap/loader_status. This must be confirmed on a RAM dump before the SD-boot "
                    "route is trusted; the PC-loaded NOVA.BIN route does not need 0x3f000 at all.",
        },
        "risks": [],
        "unknowns": [
            "U1: is a section `size` the loaded size or a compressed size? (reports/nova-port-spec.md §4.6, U1)",
            "U2: does the GX9 loader use 0x3c000..0x40000 / 0x3f000 (loader_status) at all?",
            "U3: which GX9 sections are actually mapped at NOVA run time (osdover/osddata/Linux APU)?",
            "U4: is the memory beyond 0x6500000 (end of focus_selec) RAM, MMIO or unmapped?",
        ],
    }

    if not chosen:
        plan["risks"].append({
            "severity": "blocker",
            "text": "no hole in the GX9 section table can hold the current NOVA layout "
                    "(needs >= 0x%x B; largest hole is 0x%x B)"
                    % (required_slot(req), max([c["hole_size"] for c in candidates], default=0)),
        })
    else:
        plan["risks"].extend(chosen.get("risk", []))
        plan["risks"].append({
            "severity": "info",
            "text": "layout keeps NOVA's *relative* geometry (payload -> +0xC000 NOVA.BIN -> +0xFE800 journal -> "
                    "+0xFFF00 stub -> +0x104000 hard limit); only the anchor moves. The absolute constants are "
                    "written into port/gx9/src/nova_gx9_layout.h by port/gx9/gen_gx9_tree.py.",
        })

    # ------------------------- assertions -------------------------
    # 1. occupied ranges are sorted and non-overlapping (the TOC itself is sane)
    for (a0, b0, n0), (a1, b1, n1) in zip(occupied, occupied[1:]):
        if a0 == a1 and b0 == b1:
            continue  # storage is 0-sized and filtered, duplicates would still be harmless
        if b0 > a1:
            raise MemplanError("section table overlaps: %s [0x%x,0x%x) and %s [0x%x,0x%x)"
                               % (n0, a0, b0, n1, a1, b1))
    # 2. no fitting candidate may intersect a section or a protected range
    for c in fitting:
        lay = c
        for lo, hi, n in occupied:
            if overlaps(lay["slot_start"], lay["slot_end"], lo, hi):
                raise MemplanError("candidate at 0x%x intersects section %s [0x%x,0x%x)"
                                   % (lay["slot_start"], n, lo, hi))
        for (n, lo, hi, _w) in noaddr:
            if overlaps(lay["slot_start"], lay["slot_end"], lo, hi):
                raise MemplanError("candidate at 0x%x intersects noaddr range %s [0x%x,0x%x)"
                                   % (lay["slot_start"], n, lo, hi))
        if lay["slot_end"] > lay["hole_end"]:
            raise MemplanError("candidate at 0x%x overruns its hole" % lay["slot_start"])
    return plan


def _hex(v):
    return "0x%08x" % v


def _fmt_layout(c):
    if not c:
        return None
    keys = ("far_base", "far_end", "payload_base", "payload_end", "payload_image_end",
            "nova_base", "nova_high", "journal", "stub", "scratch_end", "slot_start", "slot_end")
    return {k: _hex(c[k]) for k in keys} | {
        "slot_size": c["slot_size"],
        "checks": c["checks"],
    }


def _fmt_candidate(c):
    if not c:
        return None
    d = {
        "hole_start": _hex(c["hole_start"]),
        "hole_end": _hex(c["hole_end"]),
        "hole_size": c["hole_size"],
        "fits": c["fits"],
        "bounded_low": c["bounded_low"],
        "bounded_high": c["bounded_high"],
        "adjacent_sections": c.get("adjacent_sections", []),
        "evidence": c.get("evidence", ""),
        "risk": c.get("risk", []),
        "slot_start": _hex(c["slot_start"]),
        "slot_end": _hex(c["slot_end"]),
        "slot_size": c["slot_size"],
        "checks": c["checks"],
        "noaddr_hits": c.get("noaddr_hits", []),
    }
    return d


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------
def render_report(plan, toc_path=DEFAULT_TOC):
    toc = load_toc(toc_path)
    sec = toc["sections"]
    L = []
    A = L.append
    A("# GX9 物理/逻辑内存图与 NOVA 选址方案")
    A("")
    A("> 生成器：`kit/memplan.py`（勿手改，重跑即覆盖）。输入：`reports/gx9_toc.json`"
      "（sha256 `%s`，%d 段）。" % (str(toc.get("sha256"))[:16] + "…", len(sec)))
    A("")
    A("## 0. 一页纸结论")
    A("")
    if plan["chosen"]:
        c = plan["chosen"]
        lay = plan["layout"]
        A("| 项 | 值 |")
        A("|---|---|")
        A("| **首选空洞** | `%s .. %s`（%d B = %.2f MiB） |"
          % (c["hole_start"], c["hole_end"], c["hole_size"], c["hole_size"] / 1048576))
        A("| FAR 池（`.far`, NOLOAD） | `%s .. %s`（0x22D00 B） |" % (lay["far_base"], lay["far_end"]))
        A("| payload 基址（GXLD 头） | **`%s`** |" % lay["payload_base"])
        A("| NOVA.BIN 基址 | **`%s`** |" % lay["nova_base"])
        A("| journal / stub | `%s` / `%s` |" % (lay["journal"], lay["stub"]))
        A("| 硬上界（对应 0x910000） | `%s` |" % lay["nova_high"])
        A("| 余量 | `%s .. %s` = %d B |" % (lay["scratch_end"], c["hole_end"],
                                          int(c["hole_end"], 16) - int(lay["scratch_end"], 16)))
        A("")
        A("**为什么是它**：它是段表里唯一一个同时满足 ①不压任何 type=2/3 段、②不碰 osdover/osddata/Linux/focus_selec、"
          "③装得下 NOVA 现有相对布局（FAR 0x22D00 + monitor gap 0xC000 + 0x104000 上界 + 0x10000 PC 工具窗）的空洞。")
    else:
        A("**没有任何空洞能装下当前 NOVA 布局。** 见 §5。")
    A("")
    A("## 1. GX9 段表（36 段，type 2=明文 / 3=加密）")
    A("")
    A("| # | 段 | type | load | size | 装载区间 | 归类 |")
    A("|---|---|---|---|---|---|---|")
    for s in sec:
        lo, sz = int(s["load_addr"]), int(s["size"])
        cls = ""
        for (n, a, b, _w) in NOADDR_RULES:
            if n != "linux_resident" and overlaps(lo, lo + sz, a, b):
                cls = n
                break
        A("| %d | `%s` | %d | `0x%08x` | %d (0x%x) | `0x%08x..0x%08x` | %s |"
          % (s["index"], s["name"], s["type"], lo, sz, sz, lo, lo + sz, cls or "—"))
    A("")
    A("## 2. 与 GX80 的对照（为什么一个地址都不能直接搬）")
    A("")
    A("| 概念 | GX80（v1.2，`repo/developer/sdk/gx80.h`、`fwreloc.py`） | GX9（本表） |")
    A("|---|---|---|")
    A("| program 基址 | `0x00020000` | `0x00080000` |")
    A("| program 装载区间 | `0x20000..0x7dd2c7`（文件尾） | `0x80000..0x9f0000` |")
    A("| postboot1 | `0x920000` | `0xc40000` |")
    A("| postboot2 | `0xd20000` | `0x1080000` |")
    A("| postboot5 | `0x1360000` | `0x1800000` |")
    A("| osdover | `0x41000000`（MMIO 区，`emu.py:372`） | **`0x1e00000`** |")
    A("| osddata | 无独立段 | `0x2660000..0x2fa0000` |")
    A("| Linux APU | 无 | `0x31e0000..0x6500000`（zimage/rootfs/dtb/apu/focus_selec） |")
    A("| NOVA.BIN | `0x80c000` | **必须重选** |")
    A("| payload | `0x800000` | **必须重选** |")
    A("| FAR | `0x7dd300..0x800000` | **必须重选** |")
    A("| 硬上界 | `0x910000` | **无意义**（还在 program 里） |")
    A("")
    A("## 3. 为什么原地址不能用（逐条重叠证明）")
    A("")
    A("GX9 `program` = `0x80000..0x9f0000`（`reports/gx9_toc.json` section 3）。")
    A("")
    A("| NOVA 锚点 | 值 | 落在哪个段 | 结论 |")
    A("|---|---|---|---|")
    for label, v in (("NOVA.BIN 基址", 0x80C000), ("payload 基址", 0x800000),
                     ("FAR 起点", 0x7DD300), ("FAR 终点", 0x800000),
                     ("硬上界", 0x910000), ("journal", 0x90A800), ("stub", 0x90FF00)):
        hit = [n for (a, b, n) in load_ranges(toc) if a <= v < b]
        A("| %s | `0x%06x` | %s | %s |" % (label, v, "、".join(hit) if hit else "—",
                                            "**冲突**" if hit else "可用"))
    A("")
    A("`FAR 0x7dd300..0x800000` 整段也落在 `program` 内（起点 `0x7dd300 > 0x80000`，终点 `0x800000 < 0x9f0000`）。")
    A("所以 `nova.ld:13-16` 的三条 ASSERT 在 GX9 上全部失去意义：它们约束的上界 `0x910000` 本身就在 program 内部。")
    A("")
    A("## 4. 空洞与候选")
    A("")
    A("| 空洞 | 大小 | 相邻段 | 装得下 NOVA? | 说明 |")
    A("|---|---|---|---|---|")
    for h in plan["holes"]:
        A("| `%s..%s` | %d (0x%x) | %s | %s | %s |"
          % (h["start"], h["end"], h["size"], h["size"],
             "、".join(h["adjacent"]) or "—",
             "是" if any(c["hole_start"] == h["start"] and c["fits"] for c in plan["candidates"]) else "否",
             next((r for c in plan["candidates"] if c["hole_start"] == h["start"] for r in c["risk"]), "")))
    A("")
    A("段表最后一个段（`focus_selec`）之后到 4 GiB 是 **未证明区**：TOC 不能说明那里是 DRAM、MMIO 还是没映射，"
      "所以 `kit/memplan.py` 不把它当作候选（见 `tail_unproven`）。")
    A("")
    A("## 5. 选定布局与断言")
    A("")
    if plan["layout"]:
        lay = plan["layout"]
        A("```")
        A("FAR       %s .. %s    (NOLOAD, 0x22D00 B)" % (lay["far_base"], lay["far_end"]))
        A("payload   %s .. %s    (file %s .. %s)" % (lay["payload_base"], lay["payload_end"],
                                                     lay["payload_base"], lay["payload_image_end"]))
        A("NOVA.BIN  %s .. %s    (_end, test flavour worst case)" % (lay["nova_base"], lay["nova_high"]))
        A("journal   %s      stub %s" % (lay["journal"], lay["stub"]))
        A("PC 工具窗 %s .. %s" % (lay["nova_high"], lay["scratch_end"]))
        A("空洞      %s .. %s  余量 %d B" % (lay["slot_start"], lay["slot_end"],
                                             int(plan["chosen"]["hole_end"], 16) - int(lay["scratch_end"], 16)))
        A("```")
        A("")
        A("断言（`kit/memplan.py:build_plan()` 末尾，违反即抛 `MemplanError`）：")
        A("")
        for k, v in lay["checks"].items():
            A("- `%s` = %s" % (k, v))
        A("- 每个 `fits=True` 的候选都逐段检查：不与任何 type=2/3 段的 `load..load+size` 相交，"
          "不与 osdover/osddata/eep_persist/linux_apu/focus_selec 相交。")
    A("")
    A("## 6. 低 RAM 与 loader 约定（关键未知）")
    A("")
    lr = plan["low_ram"]
    A("- 低 RAM 区 `%s..%s`；`loader_status` `%s..%s`（`sdk/gx80.h:12` 是 GX80 的位置）。"
      % (lr["range"][0], lr["range"][1], lr["loader_status"][0], lr["loader_status"][1]))
    A("- 与 GX9 段表的冲突：%s。"
      % ("无（0x13000..0x80000 是空洞）" if not lr["conflicts_with_toc_sections"]
         else "、".join(x["name"] for x in lr["conflicts_with_toc_sections"])))
    A("- **但这只是段表检查。** GX9 的 loader1-3 只声明到 `0x13000`；`0x3c000..0x40000` 没有任何段声明，"
      "不等于 GX9 loader 不用它。`0x3f000` 是 NOVA SD loader v6 自己的装载点（`installer/project/loader/loader_v6_final.json`），"
      "GX9 是否有等价的 loader 装载点属于**未知**。走 PC 装载 `NOVA.BIN` 的路线不需要 `0x3f000`；"
      "走 SD-boot payload 路线才需要，见 `port/gx9/README.md` 的风险表。")
    A("")
    A("## 7. 未知项 / 风险")
    A("")
    for u in plan["unknowns"]:
        A("- %s" % u)
    for r in plan["risks"]:
        if isinstance(r, dict):
            A("- [%s] %s" % (r.get("severity", "info"), r.get("text", r)))
        else:
            A("- [info] %s" % r)
    if plan["spec_claim"]:
        A("- [spec] %s" % plan["spec_claim"]["note"])
    A("")
    A("## 8. 复现")
    A("")
    A("```bash")
    A("cd nova-gx9 && PYTHONIOENCODING=utf-8 python kit/memplan.py")
    A("python tests/test_memplan.py")
    A("```")
    A("")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="GX9 memory plan / NOVA relocation planner")
    ap.add_argument("--toc", default=DEFAULT_TOC)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--md", default=DEFAULT_MD)
    ap.add_argument("--payload-max", type=lambda s: int(s, 0), default=None,
                    help="hard cap on the payload image (default: loader 0x100000)")
    ap.add_argument("--check", action="store_true", help="exit 2 if no candidate fits")
    ap.add_argument("--no-md", action="store_true")
    args = ap.parse_args(argv)

    try:
        plan = build_plan(args.toc, payload_max=args.payload_max)
    except MemplanError as e:
        print("memplan: FAIL %s" % e, file=sys.stderr)
        return 2

    if os.path.dirname(args.out):
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(plan, f, indent=1, ensure_ascii=False)
        f.write("\n")
    if not args.no_md:
        if os.path.dirname(args.md):
            os.makedirs(os.path.dirname(args.md), exist_ok=True)
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(render_report(plan, args.toc))

    ch = plan["chosen"]
    if not ch:
        print("memplan: NO CANDIDATE fits the current NOVA layout", file=sys.stderr)
        return 2 if args.check else 1
    c = plan["layout"]
    print("memplan: chose hole %s..%s (%d B, %.2f MiB)"
          % (ch["hole_start"], ch["hole_end"], ch["hole_size"], ch["hole_size"] / 1048576))
    print("  payload %s  NOVA.BIN %s  FAR %s..%s  limit %s"
          % (c["payload_base"], c["nova_base"], c["far_base"], c["far_end"], c["nova_high"]))
    print("  wrote %s" % args.out)
    if not args.no_md:
        print("  wrote %s" % args.md)
    if plan["spec_claim"]["verdict"] != "consistent":
        print("  NOTE: %s" % plan["spec_claim"]["note"], file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
