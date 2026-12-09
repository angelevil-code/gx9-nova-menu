#!/usr/bin/env python3
"""parse_dump.py -- read a navprobe3 log (a:\\NOVAHOLD.LOG) and check it against the ROM template.

What it does
------------
 1. Rebuilds every dumped block from the log's `[hex]` lines (address-keyed, so it does not care
    how the payload wrapped them; a second dump of the same address -- the post-injection My Menu
    view -- is kept under its `name=`).
 2. Compares five WINDOWS of the menu block against the GX9 ROM template at 0x0472E69C (read
    straight out of out/gx9_dec/03_program.bin, program base 0x03E80000).  The runtime menu block
    is a whole-block memcpy of that template (boot record 0 of 0x03E80100: src 0x0472E69C,
    dst 0x05EB0000, len 0x28D7C), so "the page tables are identical" is a statement this script
    derives itself instead of trusting the payload's `cmp` lines.  The block HEAD is live state
    (page/item/value/level, two function pointers) and is reported, never required.
    The four extra windows the menu model asked for (page registries 0x05EB0530/0x05EB0590,
    page 0's table 0x05EB08E0, the My Menu area 0x05EB9660) are compared and reported too.
 3. Decodes the image-quality value table at 0x05EB23C0 (22 rows of {u16 id, u16 flags, u32 ptr},
    0xFFFF-terminated) and prints the flags distribution and the selected row (flags == 0x0102).
 4. Lists the G_BLOCK candidates the payload recorded, re-checks every field against the restored
    bytes, and independently re-scans the restored bytes with the same rule.
 5. Checks the My Menu LIST experiment (MYMENU=1): the 23-item list at 0x0613B9F4 must have been
    empty before the 2-byte write, the write must read back as 0x0019, the 500 ms re-check and the
    late watch are decoded, and a `mymenu_slot=0019` line is cross-checked against the page 0x15
    bytes this log itself carries (the row the firmware copied, not the bytes we wrote).
 6. Checks the log's internal consistency: the `[probe] rgn ... fnv=` value must equal the FNV-1a
    of the restored bytes, the `[probe] cmp` counts must equal what this script computes over the
    same window, and every block must arrive with the announced length.

usage
-----
    python port/gx9/navprobe/parse_dump.py out/NOVAHOLD.LOG
    python port/gx9/navprobe/parse_dump.py LOG --template out/gx9_dec/03_program.bin --json
    python port/gx9/navprobe/parse_dump.py LOG --require-consistent   # exit 4 if it differs

exit: 0 parsed, 3 no dump found, 4 the menu block is NOT identical to the template (only with
      --require-consistent), 5 a log integrity check failed (fnv / cmp / block / candidate /
      injection).
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

# --------------------------------------------------------------------------- the contract
# The blocks the payload writes.  (name, RAM address, length, template offset or None)
# The template offset is (address - 0x05EB0000) because the block is one memcpy of the template.
BLOCKS = [
    ("menu",   0x05EB0000, 0x1000, 0x0000),   # head + page 0's row table (at +0x800)
    ("pgt2",   0x05EB2000, 0x0400, 0x2000),   # page 9's row table
    ("vtab",   0x05EB23C0, 0x0200, 0x23C0),   # image-quality value table
    ("subt",   0x05EB1F80, 0x0100, 0x1F80),   # the sub-table the +0x2000 rows name
    ("regA",   0x05EB0530, 0x0080, 0x0530),   # page registry A (11 pages)
    ("regB",   0x05EB0590, 0x0060, 0x0590),   # page registry B (8 pages)
    ("pt0e",   0x05EB08E0, 0x0200, 0x08E0),   # page 0's table as the model names it
    ("mymenu", 0x05EB9660, 0x0100, 0x9660),   # page 0x15: 23 empty slots (My Menu)
    ("mirror", 0x06137C90, 0x0040, None),     # settings-mirror base twin (C4), not a copy
]
# (name, RAM address, length, template offset, must be identical?)
# The block HEAD is live state; the other four are the "is the copy faithful" windows.
WINDOWS = [
    ("head",  0x05EB0000, 0x0800, 0x0000, False),
    ("pt0",   0x05EB0800, 0x0400, 0x0800, True),
    ("pt1",   0x05EB2000, 0x0400, 0x2000, True),
    ("vtab",  0x05EB23C0, 0x0200, 0x23C0, True),
    ("subt",  0x05EB1F80, 0x0100, 0x1F80, True),
]
# Blocks v3 adds that a v1/v2 log simply does not have: parsed and reported when present, never
# required (a MYMENU=0 flight still prints them, but a truncated log may not).
OPTIONAL_BLOCKS = [
    ("mylist", 0x0613B9F4, 0x2E),      # the 23 x u16 My Menu list
    ("gblock", 0x0613B0E0, 0x2C),      # the GX80-shaped menu-global block twin
]
MYL_ADDR, MYL_BYTES, MYL_N = 0x0613B9F4, 0x2E, 23
MYM_PAGE, MYM_VIEW = 0x05EB9660, 0xC0
MYL_OUR_ID, MYL_EMPTY = 0x0019, 0xFFFF
GB_ADDR = 0x0613B0E0
TPL_ADDR = 0x0472E69C
TPL_BASE = 0x03E80000
MENU_BLOCK_LEN = 0x28D7C
GB_SAVE = 0x28
GB_ITEM_MAX = 0x200
GB_LEVEL_MAX = 3
GB_TBL_LO = 0x05EB0000          # "table -> 0x05EBxxxx"
GB_TBL_HI = 0x05EC0000
FULL_TABLE_ROWS = 22            # reports/property-channel-2026-12-09.md: 22 rows, then 0xFFFF
SEL_FLAGS = 0x0102              # the row whose value is the current selection
INJ_ID, INJ_STATE, INJ_TYPE = 0x0019, 0x04, 0x01

HEX_RE   = re.compile(r"^\[hex\]\s+([0-9A-Fa-f]{8}):\s*((?:[0-9A-Fa-f]{2}\s*)+)$")
BLOCK_RE = re.compile(r"^\[probe\]\s+block=([0-9A-Fa-f]{8})\s+len=([0-9A-Fa-f]{8})"
                      r"(?:\s+name=(\w+))?")
MATCH_RE = re.compile(r"^\[probe\]\s+match\s+addr=([0-9A-Fa-f]{8})\s+page=([0-9A-Fa-f]{4})"
                      r"\s+item=([0-9A-Fa-f]{4})\s+value=([0-9A-Fa-f]{4})\s+level=(\d+)"
                      r"\s+table=([0-9A-Fa-f]{8})")
CMP_RE   = re.compile(r"^\[probe\]\s+cmp\s+([0-9A-Fa-f]{8})\s+vs\s+tpl:\s+same=(\d+)\s+diff=(\d+)"
                      r"(?:\s+len=([0-9A-Fa-f]{8}))?")
CMPD_RE  = re.compile(r"^\[probe\]\s+cmpdiff\s+([0-9A-Fa-f]{8})\s+off=([0-9A-Fa-f]{8})"
                      r"\s+ram=([0-9A-Fa-f]{2})\s+tpl=([0-9A-Fa-f]{2})")
RGN_RE   = re.compile(r"^\[probe\]\s+rgn\s+(\w+)=([0-9A-Fa-f]{8})\s+len=([0-9A-Fa-f]{8})"
                      r"\s+fnv=([0-9A-Fa-f]{8})\s+diff=(\d+)")
SAMP_RE  = re.compile(r"^\[probe\]\s+sample=(\d+)\s+t=(\d+)")
MATCHES_RE = re.compile(r"^\[probe\]\s+matches=(\d+)\s+detail=(\d+)(?:\s+wide=(\d+))?")
SEG_RE   = re.compile(r"^\[probe\]\s+seg\s+i=(\d+)\s+lo=([0-9A-Fa-f]{8})\s+hi=([0-9A-Fa-f]{8})"
                      r"\s+hits=(\d+)")
BYTES_RE   = r"((?:[0-9A-Fa-f]{2}[ \t]+)*[0-9A-Fa-f]{2})"
INJ_PRE_RE = re.compile(r"^\[inject\]\s+pre=([0-9A-Fa-f]{8}):[ \t]*" + BYTES_RE + r"\s*$")
INJ_SUB_RE = re.compile(r"^\[inject\]\s+sub_src=([0-9A-Fa-f]{8})\s+sub=([0-9A-Fa-f]{8})")
INJ_WR_RE  = re.compile(r"^\[inject\]\s+wrote=[ \t]*" + BYTES_RE +
                        r"[ \t]+readback=[ \t]*" + BYTES_RE + r"[ \t]+match=(\d)")
INJ_REV_RE = re.compile(r"^\[inject\]\s+revert=(\w+)(?:\s+retry=(\d+))?\s+readback=[ \t]*"
                        + BYTES_RE + r"\s*$")
INJ_REF_RE = re.compile(r"^\[inject\]\s+refuse=0x([0-9A-Fa-f]{2})\s+reason=(\S+)")
# v2: the in-payload write audit / the delayed re-check / the final row
INJ_WSEQ_RE = re.compile(r"^\[inject\]\s+inject_wseq=(\S+)")
INJ_RECHECK_RE = re.compile(r"^\[inject\]\s+inject_recheck=(\d+)\s+inject_rewrite=(\d+)")
INJ_FINAL_RE = re.compile(r"^\[inject\]\s+inject_final=[ \t]*" + BYTES_RE +
                          r"\s+sig_ok=(\d)\s+state_ok=(\d)\s+id_ok=(\d)")
# v3: the My Menu LIST experiment
MYLIST_RE = re.compile(r"^\[probe\]\s+(mylist|mylist_final)=((?:[0-9A-Fa-f]{4}/){22}[0-9A-Fa-f]{4})"
                       r"\s+\(23\)")
P15_RE = re.compile(r"^\[probe\]\s+(p15|p15_post)=([0-9A-Fa-f,]+)\s+\(8 rows of 8\)")
GBLOCK_RE = re.compile(r"^\[probe\]\s+gblock\s+page=([0-9A-Fa-f]{4})\s+item=([0-9A-Fa-f]{4})"
                       r"\s+value=([0-9A-Fa-f]{4})\s+level=(\d+)\s+table=([0-9A-Fa-f]{8})")
MYBUILD_RE = re.compile(r"^\[probe\]\s+mybuild=([0-9A-Fa-f]{8}):([0-9A-Fa-f]{12})"
                        r"\s+orig=([0-9A-Fa-f]{12})\s+ok=(\d)")
MYM_SRC_RE = re.compile(r"^\[probe\]\s+mymenu_src\s+id=([0-9A-Fa-f]{4})\s+idx=(\d+)"
                        r"\s+state=(\d+)\s+type=(\d+)\s+sub=([0-9A-Fa-f]{8})")
MYM_WRITE_RE = re.compile(r"^\[probe\]\s+mymenu_write\s+addr=([0-9A-Fa-f]{8})"
                          r"\s+val=([0-9A-Fa-f]{4})\s+readback=([0-9A-Fa-f]{4})\s+ok=(\d)")
MYM_RECHECK_RE = re.compile(r"^\[probe\]\s+mymenu_recheck\s+list=([0-9A-Fa-f/]+)"
                            r"\s+slot0=([0-9A-Fa-f]{16})\s+ok=(\d)(?:\s+round=(\d+))?")
MYM_SLOT_RE = re.compile(r"^\[probe\]\s+mymenu_slot=([0-9A-Fa-f]{4})\s+state=(\d+)"
                         r"\s+type=(\d+)\s+sub=([0-9A-Fa-f]{8})(?:\s+at=(\w+))?")
MYM_RESET_RE = re.compile(r"^\[probe\]\s+mymenu_reset=(\d)\s+rewrite=(\d)")
MYM_OTHER_RE = re.compile(r"^\[probe\]\s+mymenu_reset=0\s+ok=0\s+why=(\w+)\s+item0=([0-9A-Fa-f]{4})")
MYM_REVERT_RE = re.compile(r"^\[probe\]\s+mymenu_revert=(\w+)(?:\s+retry=(\d+))?"
                           r"\s+readback=([0-9A-Fa-f]{4})")
MYM_REFUSE_RE = re.compile(r"^\[probe\]\s+mymenu_refuse=0x([0-9A-Fa-f]{2})\s+reason=(\S+)")
MYM_LATE_RE = re.compile(r"^\[probe\]\s+mymenu_late\s+ok=(\d)\s+steps=(\d+)\s+found=(\d)")
MYM_WATCH_RE = re.compile(r"^\[probe\]\s+mymenu_watch=1\s+ms=(\d+)\s+step=(\d+)")
SCANHDR_RE = re.compile(r"^\[probe\]\s+scan\s+lo=([0-9A-Fa-f]{8})\s+hi=([0-9A-Fa-f]{8})")
PRESIT_RE = re.compile(r"^\[probe\]\s+presit=(\S+)")
PRESITC_RE = re.compile(r"^\[probe\]\s+presitcode=(\S+)")
KV_RE    = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=([^\s]+)")


# --------------------------------------------------------------------------- model
@dataclass
class Match:
    addr: int
    page: int
    item: int
    value: int
    level: int
    table: int
    raw: bytes = b""

    def rule_ok(self) -> bool:
        return (self.page == 0 and self.item < GB_ITEM_MAX and self.level <= GB_LEVEL_MAX
                and GB_TBL_LO <= self.table < GB_TBL_HI)


@dataclass
class Dump:
    path: str = ""
    size: int = 0
    lines: int = 0
    blocks: dict = field(default_factory=dict)        # addr -> first bytes seen
    named: dict = field(default_factory=dict)         # name -> bytes (last one wins)
    block_len: dict = field(default_factory=dict)
    matches: list = field(default_factory=list)
    cmps: dict = field(default_factory=dict)
    cmpdiffs: list = field(default_factory=list)
    rgns: list = field(default_factory=list)
    samples: list = field(default_factory=list)
    matches_line: list = field(default_factory=list)
    segs: list = field(default_factory=list)
    inject: dict = field(default_factory=dict)
    mymenu: dict = field(default_factory=dict)     # v3: the list experiment
    scan: tuple = ()                               # the [probe] scan line: (lo, hi)
    mylist: dict = field(default_factory=dict)     # v3: the "[probe] mylist=" lines
    meta: dict = field(default_factory=dict)
    problems: list = field(default_factory=list)


def fnv32(b: bytes) -> int:
    h = 2166136261
    for x in b:
        h = ((h ^ x) * 16777619) & 0xFFFFFFFF
    return h


def _hexbytes(s: str) -> bytes:
    return bytes(int(t, 16) for t in s.split())


def parse_log(text: str, path: str = "") -> Dump:
    d = Dump(path=path, size=len(text.encode("latin-1")), lines=text.count("\n"))
    cur = None            # [addr, name, need, bytearray] of the block being collected
    want_match = None
    sample = 0
    for raw in text.splitlines():
        line = raw.rstrip("\r")
        m = BLOCK_RE.match(line)
        if m:
            a, n, nm = int(m.group(1), 16), int(m.group(2), 16), m.group(3)
            cur = [a, nm, n, bytearray()]
            d.block_len[a] = n
            want_match = None
            continue
        m = MATCH_RE.match(line)
        if m:
            want_match = Match(*(int(m.group(i), 16) for i in (1, 2, 3, 4, 5, 6)))
            d.matches.append(want_match)
            cur = None
            continue
        m = HEX_RE.match(line)
        if m:
            a, b = int(m.group(1), 16), _hexbytes(m.group(2))
            if want_match is not None and want_match.addr == a and not want_match.raw:
                want_match.raw = b
                want_match = None
                continue
            if cur is not None:
                exp = cur[0] + len(cur[3])
                if a == exp and len(cur[3]) + len(b) <= cur[2]:
                    cur[3].extend(b)
                    if len(cur[3]) == cur[2]:
                        blk = bytes(cur[3])
                        d.blocks.setdefault(cur[0], blk)
                        if cur[1]:
                            d.named[cur[1]] = blk
                        cur = None
                else:
                    d.problems.append("block %08X: hex line at %08X breaks the expected %08X"
                                      % (cur[0], a, exp))
                    cur = None
            continue
        m = CMP_RE.match(line)
        if m:
            d.cmps[int(m.group(1), 16)] = {"same": int(m.group(2)), "diff": int(m.group(3)),
                                           "len": int(m.group(4), 16) if m.group(4) else None}
            continue
        m = CMPD_RE.match(line)
        if m:
            d.cmpdiffs.append({"ram": int(m.group(1), 16), "off": int(m.group(2), 16),
                               "ram_byte": int(m.group(3), 16), "tpl_byte": int(m.group(4), 16)})
            continue
        m = RGN_RE.match(line)
        if m:
            d.rgns.append({"name": m.group(1), "addr": int(m.group(2), 16),
                           "len": int(m.group(3), 16), "fnv": int(m.group(4), 16),
                           "diff": int(m.group(5)), "sample": sample})
            continue
        m = SAMP_RE.match(line)
        if m:
            sample = int(m.group(1))
            d.samples.append({"n": sample, "t": int(m.group(2))})
            continue
        m = MATCHES_RE.match(line)
        if m:
            d.matches_line.append({"matches": int(m.group(1)), "detail": int(m.group(2)),
                                   "wide": int(m.group(3)) if m.group(3) else None,
                                   "sample": sample})
            continue
        m = SEG_RE.match(line)
        if m:
            d.segs.append({"i": int(m.group(1)), "lo": int(m.group(2), 16),
                           "hi": int(m.group(3), 16), "hits": int(m.group(4))})
            continue
        m = INJ_PRE_RE.match(line)
        if m:
            d.inject["pre_addr"] = int(m.group(1), 16)
            d.inject["pre"] = _hexbytes(m.group(2))
            continue
        m = INJ_SUB_RE.match(line)
        if m:
            d.inject["sub_src"] = int(m.group(1), 16)
            d.inject["sub"] = int(m.group(2), 16)
            continue
        m = INJ_WR_RE.match(line)
        if m:
            d.inject["wrote"] = _hexbytes(m.group(1))
            d.inject["readback"] = _hexbytes(m.group(2))
            d.inject["match"] = int(m.group(3))
            continue
        m = INJ_REV_RE.match(line)
        if m:
            d.inject["revert"] = m.group(1)
            if m.group(2) is not None:
                d.inject["revert_retry"] = int(m.group(2))
            d.inject["revert_rb"] = _hexbytes(m.group(3))
            continue
        m = INJ_WSEQ_RE.match(line)
        if m:
            d.inject["wseq"] = m.group(1)
            continue
        m = INJ_RECHECK_RE.match(line)
        if m:
            d.inject["recheck"] = int(m.group(1))
            d.inject["rewrites"] = int(m.group(2))
            continue
        m = INJ_FINAL_RE.match(line)
        if m:
            d.inject["final"] = _hexbytes(m.group(1))
            d.inject["sig_ok"] = int(m.group(2))
            d.inject["state_ok"] = int(m.group(3))
            d.inject["id_ok"] = int(m.group(4))
            continue
        m = MYLIST_RE.match(line)
        if m:
            d.mylist[m.group(1)] = [int(x, 16) for x in m.group(2).split("/")]
            continue
        m = P15_RE.match(line)
        if m:
            d.mymenu[m.group(1)] = bytes.fromhex("".join(m.group(2).split(",")))
            continue
        m = GBLOCK_RE.match(line)
        if m:
            d.mymenu["gblock"] = {"page": int(m.group(1), 16), "item": int(m.group(2), 16),
                                  "value": int(m.group(3), 16), "level": int(m.group(4)),
                                  "table": int(m.group(5), 16)}
            continue
        m = MYBUILD_RE.match(line)
        if m:
            d.mymenu["build"] = {"addr": int(m.group(1), 16), "got": m.group(2),
                                 "want": m.group(3), "ok": int(m.group(4))}
            continue
        m = MYM_SRC_RE.match(line)
        if m:
            d.mymenu["src"] = {"id": int(m.group(1), 16), "idx": int(m.group(2)),
                               "state": int(m.group(3)), "type": int(m.group(4)),
                               "sub": int(m.group(5), 16)}
            continue
        m = MYM_WRITE_RE.match(line)
        if m:
            d.mymenu.setdefault("writes", []).append(
                {"addr": int(m.group(1), 16), "val": int(m.group(2), 16),
                 "readback": int(m.group(3), 16), "ok": int(m.group(4))})
            continue
        m = MYM_RECHECK_RE.match(line)
        if m:
            d.mymenu.setdefault("rechecks", []).append(
                {"list": [int(x, 16) for x in m.group(1).split("/")],
                 "slot0": bytes.fromhex(m.group(2)), "ok": int(m.group(3)),
                 "round": int(m.group(4)) if m.group(4) is not None else None})
            continue
        m = MYM_SLOT_RE.match(line)
        if m:
            d.mymenu["slot"] = {"id": int(m.group(1), 16), "state": int(m.group(2)),
                                "type": int(m.group(3)), "sub": int(m.group(4), 16),
                                "at": m.group(5) or "?"}
            continue
        m = MYM_RESET_RE.match(line)
        if m:
            d.mymenu["reset"] = int(m.group(1))
            d.mymenu["rewrite"] = int(m.group(2))
            continue
        m = MYM_OTHER_RE.match(line)
        if m:
            d.mymenu["reset"] = 0
            d.mymenu["other"] = {"why": m.group(1), "item0": int(m.group(2), 16)}
            continue
        m = MYM_REVERT_RE.match(line)
        if m:
            d.mymenu["revert"] = {"what": m.group(1),
                                  "retry": int(m.group(2)) if m.group(2) is not None else 0,
                                  "readback": int(m.group(3), 16)}
            continue
        m = MYM_REFUSE_RE.match(line)
        if m:
            d.mymenu.setdefault("refusals", []).append(
                {"code": int(m.group(1), 16), "reason": m.group(2)})
            continue
        m = MYM_LATE_RE.match(line)
        if m:
            d.mymenu["late"] = {"ok": int(m.group(1)), "steps": int(m.group(2)),
                                "found": int(m.group(3))}
            continue
        m = MYM_WATCH_RE.match(line)
        if m:
            d.mymenu["watch"] = {"ms": int(m.group(1)), "step": int(m.group(2))}
            continue
        m = SCANHDR_RE.match(line)
        if m:
            d.scan = (int(m.group(1), 16), int(m.group(2), 16))
            continue
        m = PRESIT_RE.match(line)
        if m:
            d.meta["presit"] = m.group(1)
            continue
        m = PRESITC_RE.match(line)
        if m:
            d.meta["presitcode"] = m.group(1)
            continue
        m = INJ_REF_RE.match(line)
        if m:
            d.inject["refuse"] = int(m.group(1), 16)
            d.inject["reason"] = m.group(2)
            continue
        if line.startswith("[probe]"):
            for k, v in KV_RE.findall(line):
                d.meta.setdefault(k, v)
    if cur is not None:
        d.problems.append("block %08X: log ends at %d/%d bytes"
                          % (cur[0], len(cur[3]), cur[2]))
    return d


def load_template(path, base: int = TPL_BASE, addr: int = TPL_ADDR) -> bytes:
    data = Path(path).read_bytes()
    if addr < base:
        raise SystemExit("template address %08X is below the image base %08X" % (addr, base))
    off = addr - base
    if off >= len(data):
        raise SystemExit("template address %08X is past the end of %s (%d B)"
                         % (addr, path, len(data)))
    return data[off:]


def block_bytes(d: Dump, name: str, addr: int):
    if name in d.named:
        return d.named[name]
    return d.blocks.get(addr)


def window_bytes(d: Dump, addr: int, ln: int):
    """The bytes of [addr, addr+ln) out of whichever (first) block covers them, or None."""
    for baddr, b in d.blocks.items():
        if baddr <= addr and addr + ln <= baddr + len(b):
            o = addr - baddr
            return b[o:o + ln]
    return None


# --------------------------------------------------------------------------- analysis
def gap_runs(a: bytes, b: bytes) -> list:
    out, start = [], None
    for i in range(min(len(a), len(b))):
        if a[i] != b[i]:
            if start is None:
                start = i
        elif start is not None:
            out.append((start, i - start))
            start = None
    if start is not None:
        out.append((start, min(len(a), len(b)) - start))
    return out


def value_table(vtab: bytes) -> dict:
    rows = []
    for o in range(0, len(vtab) - 8 + 1, 8):
        rid, flags = struct.unpack_from("<HH", vtab, o)
        ptr = struct.unpack_from("<I", vtab, o + 4)[0]
        if rid == 0xFFFF:
            break
        rows.append({"off": o, "id": rid, "flags": flags, "ptr": ptr})
    hist = {}
    for r in rows:
        hist[r["flags"]] = hist.get(r["flags"], 0) + 1
    return {"rows": rows, "hist": hist,
            "selected": [r for r in rows if r["flags"] == SEL_FLAGS], "count": len(rows)}


def find_gblock(buf: bytes, base: int, item_max: int = GB_ITEM_MAX,
                level_max: int = GB_LEVEL_MAX, tbl_lo: int = GB_TBL_LO,
                tbl_hi: int = GB_TBL_HI) -> list:
    """The payload's rule, re-implemented (probe.h).  Only windows fully inside `buf` are tested."""
    hits = []
    for i in range(0, len(buf) - GB_SAVE + 1, 4):
        page, item = struct.unpack_from("<HH", buf, i)
        if page != 0 or item >= item_max:
            continue
        level = buf[i + 0x0A]
        table = struct.unpack_from("<I", buf, i + 0x0C)[0]
        if level > level_max or not (tbl_lo <= table < tbl_hi):
            continue
        value = struct.unpack_from("<H", buf, i + 4)[0]
        hits.append({"addr": base + i, "page": page, "item": item, "value": value,
                     "level": level, "table": table, "raw": buf[i:i + GB_SAVE]})
    return hits


def _hx(b) -> str:
    return " ".join("%02X" % x for x in b) if b else ""


def analyse(d: Dump, tpl: bytes | None) -> dict:
    rep = {"log": {"path": d.path, "size": d.size, "lines": d.lines},
           "payload": {k: v for k, v in ((k, d.meta.get(k)) for k in (
               "navprobe", "v", "gxld", "verdict", "when", "patched", "hooks", "done",
               "samples_done", "cut", "ovf", "logfail", "flushes", "why", "cfg", "cfgfile",
               "probe", "dumpmenu", "hookreq", "hook", "draw", "intact", "repair", "frames",
               "hold", "settle", "sample_ms", "inject", "mymenu", "revert", "watch", "log",
               "total_matches", "wide")) if v is not None},
           "samples": d.samples, "blocks": [], "windows": [], "menu_consistent": None,
           "value_table": None, "matches": [], "matches_line": d.matches_line, "segs": d.segs,
           "inject": None, "mymenu": None, "views": [], "problems": list(d.problems),
           "rescan_count": 0, "rescan": []}

    # ---- 1. the blocks that arrived, with the fnv the payload logged for them
    for name, addr, ln, off in BLOCKS:
        b = block_bytes(d, name, addr)
        logged = [x for x in d.rgns if x["addr"] == addr]
        r = {"name": name, "addr": addr, "len": ln, "have": len(b) if b else 0, "tpl_off": off,
             "log_fnv": logged[-1]["fnv"] if logged else None, "fnv_ok": None}
        if b is None:
            rep["problems"].append("block %s (%08X): not present in the log" % (name, addr))
        elif len(b) != ln:
            rep["problems"].append("block %s: %d of %d bytes" % (name, len(b), ln))
        if b is not None and r["log_fnv"] is not None:
            r["fnv_ok"] = (fnv32(b) == r["log_fnv"])
            if not r["fnv_ok"]:
                rep["problems"].append("block %s: fnv=%08X in the log but %08X over the restored "
                                       "bytes" % (name, r["log_fnv"], fnv32(b)))
        rep["blocks"].append(r)

    # ---- 1b. the v3 byte views (present in every v3 log; never required of a truncated one)
    for name, addr, ln in OPTIONAL_BLOCKS:
        b = d.named.get(name)
        v = {"name": name, "addr": addr, "len": ln, "have": len(b) if b else 0}
        if b is not None and len(b) != ln:
            rep["problems"].append("view %s (%08X): %d of %d bytes"
                                   % (name, addr, len(b), ln))
        rep["views"].append(v)
    myl = d.named.get("mylist")
    if myl is not None and d.mylist.get("mylist") is not None:
        items = [struct.unpack_from("<H", myl, 2 * i)[0] for i in range(MYL_N)]
        if items != d.mylist["mylist"]:
            rep["problems"].append("mylist: the item line disagrees with the %08X bytes" % MYL_ADDR)

    # ---- 2. the windows: the template comparison this script derives itself
    for name, addr, ln, off, required in WINDOWS:
        b = window_bytes(d, addr, ln)
        w = {"name": name, "addr": addr, "len": ln, "tpl_off": off, "required": required,
             "same": None, "diff": None, "first_diffs": []}
        if b is None:
            w["note"] = "not dumped"
        elif tpl is None or off + ln > len(tpl):
            w["note"] = "no template"
        else:
            t = tpl[off:off + ln]
            same = sum(1 for x, y in zip(b, t) if x == y)
            w["same"], w["diff"] = same, ln - same
            w["first_diffs"] = [{"off": o, "run": n} for o, n in gap_runs(b, t)[:8]]
            if addr in d.cmps:
                c = d.cmps[addr]
                cw = min(c["len"] or ln, ln)
                csame = sum(1 for i in range(cw) if b[i] == t[i])
                if (c["same"], c["diff"]) != (csame, cw - csame):
                    rep["problems"].append("cmp %08X in the log says same=%d diff=%d over %d B but "
                                           "the restored bytes give same=%d diff=%d"
                                           % (addr, c["same"], c["diff"], cw, csame, cw - csame))
        rep["windows"].append(w)
    # the four extra windows the menu model asked for are compared too, informationally
    for name, addr, ln, off in BLOCKS:
        if off is None or name in ("menu", "pgt2", "vtab", "subt"):
            continue
        b = block_bytes(d, name, addr)
        w = {"name": name, "addr": addr, "len": ln, "tpl_off": off, "required": False,
             "same": None, "diff": None, "first_diffs": []}
        if b is None:
            w["note"] = "not dumped"
        elif tpl is None or off + ln > len(tpl):
            w["note"] = "no template"
        else:
            t = tpl[off:off + ln]
            same = sum(1 for x, y in zip(b, t) if x == y)
            w["same"], w["diff"] = same, ln - same
            w["first_diffs"] = [{"off": o, "run": n} for o, n in gap_runs(b, t)[:8]]
        rep["windows"].append(w)

    req = [w for w in rep["windows"] if w["required"]]
    if req and all(w["diff"] is not None for w in req):
        rep["menu_consistent"] = all(w["diff"] == 0 for w in req)

    # ---- 3. the value table
    vtab = window_bytes(d, 0x05EB23C0, 0x200)
    if vtab:
        vt = value_table(vtab)
        rep["value_table"] = {"count": vt["count"],
                              "hist": {("%04X" % k): v for k, v in sorted(vt["hist"].items())},
                              "selected": [{"id": "%04X" % r["id"], "off": r["off"],
                                            "ptr": "%08X" % r["ptr"]} for r in vt["selected"]],
                              "rows": [{"id": "%04X" % r["id"], "flags": "%04X" % r["flags"],
                                        "ptr": "%08X" % r["ptr"]} for r in vt["rows"]]}
        if vt["count"] != FULL_TABLE_ROWS:
            rep["problems"].append("value table: %d rows, the documented table has %d"
                                   % (vt["count"], FULL_TABLE_ROWS))
        if len(vt["selected"]) != 1:
            rep["problems"].append("value table: %d rows carry the selected flag %04X, expected 1"
                                   % (len(vt["selected"]), SEL_FLAGS))

    # ---- 4. the candidates the payload recorded, re-checked against the restored bytes
    for m in d.matches:
        ok = m.rule_ok()
        raw_ok = None
        for name, addr, ln, off in BLOCKS:
            b = block_bytes(d, name, addr)
            if b and addr <= m.addr and m.addr + GB_SAVE <= addr + len(b):
                o = m.addr - addr
                if m.raw:
                    raw_ok = (b[o:o + GB_SAVE] == m.raw)
                    if not raw_ok:
                        rep["problems"].append("match %08X: the 0x28 bytes in the log differ from "
                                               "the restored block" % m.addr)
                break
        rep["matches"].append({"addr": "%08X" % m.addr, "page": "%04X" % m.page,
                               "item": "%04X" % m.item, "value": "%04X" % m.value,
                               "level": m.level, "table": "%08X" % m.table,
                               "rule_ok": ok, "raw_ok": raw_ok, "raw": m.raw.hex().upper()})
        if not ok:
            rep["problems"].append("match %08X does not satisfy the documented rule" % m.addr)

    # ---- 5. independent re-scan of the dumped bytes (deduped: the blocks overlap on purpose)
    found = {}
    for name, addr, ln, off in BLOCKS:
        b = block_bytes(d, name, addr)
        if b and name != "mymenu_post":
            for h in find_gblock(b, addr):
                found.setdefault(h["addr"], h)
    rep["rescan"] = [{"addr": "%08X" % a, "item": "%04X" % h["item"],
                      "table": "%08X" % h["table"]} for a, h in sorted(found.items())]
    rep["rescan_count"] = len(found)
    recorded = {m["addr"] for m in rep["matches"]}
    # the payload only walks [SCANLO, SCANHI): a hit inside a dumped block that is OUTSIDE that
    # window was never scanned on purpose (a narrowed card does exactly that), so it is not a
    # problem.  The window is the one the payload itself logged.
    scan_lo, scan_hi = d.scan if d.scan else (0x05E00000, 0x06400000)
    for a in found:
        if not (scan_lo <= a < scan_hi):
            continue
        if ("%08X" % a) not in recorded:
            rep["problems"].append("re-scan found %08X (inside the logged scan window %08X..%08X) "
                                   "but the payload did not record it" % (a, scan_lo, scan_hi))

    # ---- 5b. the recorded candidate count must match the match lines it wrote
    if d.matches_line:
        last = d.matches_line[-1]
        if last["detail"] != len(d.matches):
            rep["problems"].append("[probe] matches: detail=%d but the log carries %d match lines"
                                   % (last["detail"], len(d.matches)))

    # ---- 6. the My Menu experiment
    if d.inject:
        rep["inject"] = _analyse_inject(d, rep)
    # ---- 7. the v3 My Menu LIST experiment
    if d.mymenu:
        rep["mymenu"] = _analyse_mymenu(d, rep)
    return rep


def _row_sig(b: bytes) -> bytes:
    """The row identity EXCLUDING the state byte (+2).  MenuRefreshStates owns that byte, so v2's
    read-back / post-dump / ownership checks must not treat a camera-rewritten state as a failure."""
    if len(b) == 8:
        return bytes(b[0:2] + b[3:8])
    return bytes(b)


def _analyse_inject(d: Dump, rep: dict) -> dict:
    inj = {"requested": str(rep["payload"].get("inject", "?")) == "1",
           "revert_req": str(rep["payload"].get("revert", "?")),
           "pre": None, "sub": None, "sub_src": None, "wrote": None, "readback": None,
           "match": None, "revert": None, "revert_rb": None, "refuse": None, "reason": None,
           "post_diff_only_row": None, "status": "unknown"}
    for k in ("pre", "sub", "sub_src", "wrote", "readback", "match", "revert", "revert_rb",
              "refuse", "reason"):
        if k in d.inject:
            inj[k] = d.inject[k]
    if "refuse" in d.inject:
        inj["status"] = "refused"
    elif d.inject.get("wrote"):
        inj["status"] = "applied"
    pre = d.inject.get("pre")
    wrote = d.inject.get("wrote")
    if inj["status"] == "applied" and pre is not None and any(pre):
        rep["problems"].append("[inject] a row was written although the slot was not all zero")
    if wrote is not None and len(wrote) == 8:
        rid, state, typ = struct.unpack_from("<HBB", wrote, 0)
        sub = struct.unpack_from("<I", wrote, 4)[0]
        if (rid, state, typ) != (INJ_ID, INJ_STATE, INJ_TYPE):
            rep["problems"].append("[inject] wrote {id=%04X,state=%d,type=%d}, expected "
                                   "{0019,4,1}" % (rid, state, typ))
        if not (GB_TBL_LO <= sub < GB_TBL_LO + MENU_BLOCK_LEN):
            rep["problems"].append("[inject] wrote a sub 0x%08X outside the menu block" % sub)
        if "sub" in d.inject and sub != d.inject["sub"]:
            rep["problems"].append("[inject] wrote sub=0x%08X but read sub=0x%08X from 0x%08X"
                                   % (sub, d.inject["sub"], d.inject.get("sub_src", 0)))
        if d.inject.get("readback") is not None and \
                _row_sig(bytes(d.inject["readback"])) != _row_sig(wrote):
            rep["problems"].append("[inject] the write did not read back as written (state "
                                   "excluded)")
        if d.inject.get("readback") is not None and len(d.inject["readback"]) == 8:
            inj["state_after"] = d.inject["readback"][2]
        if d.inject.get("match") == 0:
            rep["problems"].append("[inject] match=0: the payload's own state-excluded "
                                   "read-back failed")
        if d.inject.get("sig_ok") == 0:
            rep["problems"].append("[inject] inject_final sig_ok=0: the row did not take")
    # the post-injection view of the same 0x100 bytes
    pre_blk = d.named.get("mymenu")
    post = d.named.get("mymenu_post")
    if post is not None and pre_blk is not None:
        runs = gap_runs(post, pre_blk)
        inj["post_diff_runs"] = [(o, n) for o, n in runs]
        # every differing byte must lie inside the 8-byte row we wrote (bytes that happened to be
        # equal before and after simply do not appear in the run list)
        only_row = all(o >= 0 and o + n <= 8 for o, n in runs)
        inj["post_diff_only_row"] = only_row
        if not only_row:
            # the pristine block was taken earlier in the flight, so allow the payload's pre bytes
            # to be the authority; anything beyond the row is still a problem
            rep["problems"].append("[inject] the post-injection dump differs from the pristine one "
                                   "beyond the 8-byte row: %s" % runs[:4])
        if wrote and _row_sig(post[0:8]) != _row_sig(wrote):
            rep["problems"].append("[inject] the post-injection dump does not hold the row "
                                   "(state excluded)")
    elif post is not None and wrote:
        if _row_sig(post[0:8]) != _row_sig(wrote):
            rep["problems"].append("[inject] the post-injection dump does not hold the row "
                                   "(state excluded)")
    if d.inject.get("revert") == "ok":
        if bytes(d.inject.get("revert_rb", b"")) != bytes(pre or b""):
            rep["problems"].append("[inject] revert=ok but the read-back is not the original bytes")
    elif d.inject.get("revert") == "fail":
        rep["problems"].append("[inject] revert=fail: the 8 bytes were NOT restored")
    elif d.inject.get("revert") == "skipped":
        if inj["revert_req"] == "1" and d.inject.get("wrote"):
            rep["problems"].append("[inject] revert=skipped although REVERT=1 and a row was "
                                   "written")
    elif d.inject.get("revert") == "refused":
        rep["problems"].append("[inject] revert=refused: the row was not ours any more, so it "
                               "may still be installed")
    return inj


def _slot_bytes(slot: dict) -> bytes:
    return struct.pack("<HBBI", slot["id"], slot["state"], slot["type"], slot["sub"])


def _analyse_mymenu(d: Dump, rep: dict) -> dict:
    """v3: the 2-byte My Menu LIST experiment.  Everything here is derived from the log's own
    lines and byte views; nothing is trusted just because the payload said so."""
    mm = d.mymenu
    out = {"requested": str(rep["payload"].get("mymenu", "?")) == "1",
           "revert_req": str(rep["payload"].get("revert", "?")),
           "watch": mm.get("watch"), "build": mm.get("build"), "src": mm.get("src"),
           "writes": list(mm.get("writes", [])), "rechecks": list(mm.get("rechecks", [])),
           "slot": mm.get("slot"), "reset": mm.get("reset"), "rewrite": mm.get("rewrite"),
           "other": mm.get("other"), "revert": mm.get("revert"),
           "refusals": list(mm.get("refusals", [])), "late": mm.get("late"),
           "list_before": d.mylist.get("mylist"), "list_after": d.mylist.get("mylist_final"),
           "status": "unknown"}
    if out["refusals"]:
        out["status"] = "refused"
    elif out["writes"]:
        out["status"] = "applied"
    elif not out["requested"]:
        out["status"] = "read_only"
    elif out["requested"]:
        out["status"] = "requested_but_silent"
        rep["problems"].append("[mymenu] MYMENU=1 but the log carries neither a write nor a refusal")

    for w in out["writes"]:
        if w["addr"] != MYL_ADDR or w["val"] not in (MYL_OUR_ID, MYL_EMPTY):
            rep["problems"].append("[mymenu] a write of %04X to %08X is not a list item of ours"
                                   % (w["val"], w["addr"]))
        elif w["readback"] != w["val"] or w["ok"] != 1:
            rep["problems"].append("[mymenu] the write of %04X did not read back (got %04X)"
                                   % (w["val"], w["readback"]))
    if out["writes"] and not out["requested"]:
        rep["problems"].append("[mymenu] an item was written although MYMENU=0")

    lb = out["list_before"]
    if lb is not None:
        if len(lb) != MYL_N:
            rep["problems"].append("[mymenu] the entry list has %d items, expected %d"
                                   % (len(lb), MYL_N))
        elif out["writes"] and set(lb) != {MYL_EMPTY}:
            rep["problems"].append("[mymenu] the item was written although the entry list was "
                                   "not empty (%s)" % "/".join("%04X" % x for x in lb[:4]))

    if out["writes"] and out["src"] is None:
        rep["problems"].append("[mymenu] no mymenu_src line although an item was written")
    src = out["src"]
    if src is not None and (src["id"], src["state"], src["type"]) != (MYL_OUR_ID, 4, 1):
        rep["problems"].append("[mymenu] the source row is {id=%04X,state=%d,type=%d}, expected "
                               "{0019,4,1}" % (src["id"], src["state"], src["type"]))
    if src is not None and not (0x05EB0000 <= src["sub"] < 0x05EB0000 + MENU_BLOCK_LEN):
        rep["problems"].append("[mymenu] the source sub %08X is outside the menu block" % src["sub"])

    # CAUSALITY: slot 0 may already hold the row when the payload starts (a previous flight's
    # menu open left it there, and RAM is not cleared by the power switch).  The payload logs page
    # 0x15 at entry, so the log itself says whether "mymenu_slot" is THIS flight's rebuild or a
    # leftover.  This is the difference between "the builder ran" and "the byte is just still there".
    out["slot_at_entry"] = None
    pre = d.named.get("p15v_pre")
    if pre is not None and len(pre) >= 8:
        out["slot_at_entry"] = _hx(pre[0:8])
    slot = out["slot"]
    if slot is not None:
        if slot["id"] != MYL_OUR_ID:
            rep["problems"].append("[mymenu] mymenu_slot says id=%04X, expected 0019"
                                   % slot["id"])
        if (slot["state"], slot["type"]) != (4, 1):
            rep["problems"].append("[mymenu] mymenu_slot says state=%d type=%d, expected 4/1"
                                   % (slot["state"], slot["type"]))
        if not (0x05EB0000 <= slot["sub"] < 0x05EB0000 + MENU_BLOCK_LEN):
            rep["problems"].append("[mymenu] mymenu_slot's sub %08X is outside the menu block"
                                   % slot["sub"])
        post = d.named.get("p15v_post")
        if post is not None and len(post) >= 8 and post[0:8] != _slot_bytes(slot):
            rep["problems"].append("[mymenu] mymenu_slot disagrees with the p15_post bytes "
                                   "(%s vs %s)" % (_hx(_slot_bytes(slot)), _hx(post[0:8])))
        if pre is not None and len(pre) >= 8 and pre[0:8] == _slot_bytes(slot):
            out["slot_stale"] = 1
            rep["problems"].append("[mymenu] slot 0 already held this row at ENTRY -- it is a "
                                   "leftover from an earlier flight, so mymenu_slot in THIS log "
                                   "does not prove that the builder ran now")

    rev = out["revert"]
    if rev is not None:
        if rev["what"] == "ok":
            if rev["readback"] != MYL_EMPTY:
                rep["problems"].append("[mymenu] revert=ok but the read-back is %04X"
                                       % rev["readback"])
            la = out["list_after"]
            if la is not None and len(la) == MYL_N and la[0] != MYL_EMPTY:
                rep["problems"].append("[mymenu] revert=ok but the final list still holds %04X"
                                       % la[0])
        elif rev["what"] == "fail":
            rep["problems"].append("[mymenu] revert=fail: the item was NOT restored")
        # refused is the documented fail-closed answer when the item is no longer ours
    return out


# --------------------------------------------------------------------------- printing
def print_report(rep: dict, out=None) -> None:
    out = sys.stdout if out is None else out

    def p(*a):
        print(*a, file=out)

    lg = rep["log"]
    p("navprobe log: %s (%d B, %d lines)" % (lg["path"], lg["size"], lg["lines"]))
    if rep["payload"]:
        p("payload: " + " ".join("%s=%s" % (k, v) for k, v in rep["payload"].items()))
    if rep["samples"]:
        p("samples: %d (%s)" % (len(rep["samples"]),
                                " ".join("t=%d" % s["t"] for s in rep["samples"])))
    p("")
    p("blocks restored from [hex]:")
    for b in rep["blocks"]:
        p("  %-8s %08X  %5d/%5d B  fnv=%s" % (b["name"], b["addr"], b["have"], b["len"],
                                              "ok" if b["fnv_ok"] else
                                              ("MISMATCH" if b["fnv_ok"] is False else "-")))
    p("")
    p("windows compared with the ROM template %08X:" % TPL_ADDR)
    for w in rep["windows"]:
        if w["diff"] is None:
            p("  %-6s %08X +%06X  %s" % (w["name"], w["addr"], w["tpl_off"], w.get("note", "-")))
            continue
        if w["diff"] == 0:
            verdict = "IDENTICAL"
        else:
            verdict = "differs: " + ", ".join("+%04X/%d" % (x["off"], x["run"])
                                              for x in w["first_diffs"][:4])
        p("  %-6s %08X +%06X  same=%4d diff=%3d  %-11s %s"
          % (w["name"], w["addr"], w["tpl_off"], w["same"], w["diff"], verdict,
             "REQUIRED" if w["required"] else "informational"))
    if rep["menu_consistent"] is True:
        p("")
        p("MENU BLOCK: CONSISTENT -- pt0, pt1, the value table and the sub-table are byte-identical")
        p("  to the ROM template; only the live head differs.")
    elif rep["menu_consistent"] is False:
        p("")
        p("MENU BLOCK: DIFFERS from the ROM template (see the required windows above).")
    else:
        p("")
        p("MENU BLOCK: cannot be judged (a required window is missing or there is no template).")
    if rep["value_table"]:
        vt = rep["value_table"]
        sel = ", ".join("%s (row +0x%02X -> %s)" % (s["id"], s["off"], s["ptr"])
                        for s in vt["selected"]) or "none"
        p("")
        p("value table 0x05EB23C0: %d rows, flags %s" % (vt["count"], vt["hist"]))
        p("  selected row (flags %04X): %s" % (SEL_FLAGS, sel))
    p("")
    p("G_BLOCK candidates: %d recorded, %d re-scanned inside the dumped blocks"
      % (len(rep["matches"]), rep["rescan_count"]))
    for m in rep["matches"]:
        p("  %s page=%s item=%s value=%s level=%d table=%s  rule=%s raw=%s"
          % (m["addr"], m["page"], m["item"], m["value"], m["level"], m["table"],
             "ok" if m["rule_ok"] else "BAD", "ok" if m["raw_ok"] in (True, None) else "BAD"))
    if rep["matches_line"]:
        p("  per sample: " + " ".join("sample %d: matches=%d detail=%d wide=%s"
                                      % (x["sample"], x["matches"], x["detail"], x["wide"])
                                      for x in rep["matches_line"]))
    if rep["segs"]:
        p("  segments: " + " ".join("[%08X..%08X hits=%d]" % (s["lo"], s["hi"], s["hits"])
                                    for s in rep["segs"]))
    if rep["inject"]:
        j = rep["inject"]
        p("")
        p("My Menu experiment 0x05EB9660 (INJECT): %s, REVERT=%s"
          % ("requested" if j["requested"] else "not requested", j["revert_req"]))
        if j["status"] == "refused":
            p("  refused: 0x%02X %s -- no row was written" % (j["refuse"], j["reason"]))
        elif j["status"] == "applied":
            p("  pre  = %s  (the empty slot)" % _hx(j["pre"]))
            p("  sub  = %08X (copied from %08X, page 0 row 9 = i.Dynamic)"
              % (j["sub"], j["sub_src"]))
            p("  wrote= %s  readback= %s  match=%s"
              % (_hx(j["wrote"]), _hx(j["readback"]), j["match"]))
            if j.get("post_diff_runs") is not None:
                p("  the post-injection dump differs from the pristine one in %s"
                  % (["+0x%02X/%d" % r for r in j["post_diff_runs"]] or "nothing"))
            p("  revert=%s readback=%s" % (j["revert"], _hx(j["revert_rb"])))
            if j["revert"] == "skipped" and j["revert_req"] == "0":
                p("  (REVERT=0: the row stays until power-off; the boot memcpy restores it)")
    if rep["views"]:
        p("")
        p("v3 byte views (0x0613B9F4 = the My Menu list, 0x0613B0E0 = the G_BLOCK twin):")
        for v in rep["views"]:
            p("  %-7s %08X  %3d/%3d B" % (v["name"], v["addr"], v["have"], v["len"]))
    if rep["mymenu"]:
        j = rep["mymenu"]
        p("")
        p("My Menu LIST experiment 0x0613B9F4 (MYMENU): %s, REVERT=%s, WATCH=%s ms"
          % ("requested" if j["requested"] else "not requested", j["revert_req"],
             (j["watch"] or {}).get("ms", "?")))
        if j["build"] is not None:
            b = j["build"]
            p("  call edge %08X: got %s want %s  ok=%d"
              % (b["addr"], b["got"], b["want"], b["ok"]))
        if j["list_before"] is not None:
            p("  list before: %s (%d items)" % ("/".join("%04X" % x for x in
                                                         j["list_before"][:4]) + "/...",
                                                len(j["list_before"])))
        if j["status"] == "refused":
            for r in j["refusals"]:
                p("  refused: 0x%02X %s -- no item was written" % (r["code"], r["reason"]))
        if j["src"] is not None:
            s = j["src"]
            p("  source row: page 0 idx=%d {id=%04X,state=%d,type=%d,sub=%08X}"
              % (s["idx"], s["id"], s["state"], s["type"], s["sub"]))
        for w in j["writes"]:
            p("  write: addr=%08X val=%04X readback=%04X ok=%d"
              % (w["addr"], w["val"], w["readback"], w["ok"]))
        for r in j["rechecks"]:
            p("  re-check%s: item0=%04X slot0=%s ok=%d%s"
              % (" round=%d" % r["round"] if r["round"] else "", r["list"][0],
                 _hx(r["slot0"]), r["ok"], "  <-- the firmware rebuilt My Menu"
                 if r["slot0"][0:2] == b"\x19\x00" else ""))
        if j["reset"] == 1:
            p("  the camera reset the list to 0xFFFF: reset=1, rewrites=%d" % (j["rewrite"] or 0))
        elif j["other"] is not None:
            p("  somebody else wrote item0=%04X (%s): no rewrite, the value is left alone"
              % (j["other"]["item0"], j["other"]["why"]))
        if j.get("slot_at_entry") is not None:
            p("  page 0x15 at entry: slot0=%s" % j["slot_at_entry"])
        if j["slot"] is not None:
            s = j["slot"]
            p("  SLOT 0 BUILT: {id=%04X,state=%d,type=%d,sub=%08X}  (seen at %s)"
              % (s["id"], s["state"], s["type"], s["sub"], s["at"]))
            if j.get("slot_stale"):
                p("  !! slot0 ALREADY held this row at entry: it is a leftover from an earlier")
                p("     flight, so this does NOT prove the builder ran during THIS flight.")
            else:
                p("  => the firmware's own builder copied a real page-0 row into My Menu item 1")
        elif j["writes"]:
            p("  slot 0 was NOT built during the flight (the menu was not opened while the item "
              "was set)")
        if j["late"] is not None:
            p("  late look: ok=%d steps=%d found=%d" % (j["late"]["ok"], j["late"]["steps"],
                                                        j["late"]["found"]))
        if j["revert"] is not None:
            r = j["revert"]
            p("  revert=%s retry=%d readback=%04X" % (r["what"], r["retry"], r["readback"]))
            if r["what"] == "kept" and j["revert_req"] == "0":
                p("  (REVERT=0: the item stays until the camera is switched off)")
    if rep["problems"]:
        p("")
        p("PROBLEMS (%d):" % len(rep["problems"]))
        for x in rep["problems"]:
            p("  - " + x)
    else:
        p("")
        p("log integrity: OK (fnv, cmp counts, block lengths, candidates, My Menu list)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("log", help="a:\\NOVAHOLD.LOG copied off the card")
    ap.add_argument("--template", default=str(Path(__file__).resolve().parents[3] /
                                              "out" / "gx9_dec" / "03_program.bin"),
                    help="GX9 program image (default out/gx9_dec/03_program.bin)")
    ap.add_argument("--template-base", default=hex(TPL_BASE))
    ap.add_argument("--template-addr", default=hex(TPL_ADDR))
    ap.add_argument("--json", action="store_true", help="print the parsed report as JSON")
    ap.add_argument("--require-consistent", action="store_true",
                    help="exit 4 unless the required windows match the template")
    a = ap.parse_args(argv)

    text = Path(a.log).read_bytes().decode("latin-1")
    d = parse_log(text, path=a.log)
    if not d.blocks and not d.block_len:
        print("no [probe] block= lines: this is not a navprobe dump", file=sys.stderr)
        return 3
    tpl = None
    try:
        tpl = load_template(a.template, int(a.template_base, 0), int(a.template_addr, 0))
    except SystemExit as exc:
        print("template unavailable (%s): the template comparison is skipped" % exc, file=sys.stderr)
        print("  pass --template with a copy of out/gx9_dec/03_program.bin to enable it",
              file=sys.stderr)
    rep = analyse(d, tpl)
    if a.json:
        print(json.dumps(rep, indent=2))
    else:
        print_report(rep)
    if rep["problems"]:
        return 5
    if a.require_consistent and rep["menu_consistent"] is not True:
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
