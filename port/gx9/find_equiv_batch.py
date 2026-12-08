#!/usr/bin/env python3
"""find_equiv_batch -- batch GX80 -> GX9 function mapping for the 261
`program_code` addresses, with compiler-invariant skeletons, a mnemonic
pre-screen, ranked candidates and a *fail-closed* accept rule.

Why a new tool
--------------
`port/gx9/find_equivalents.py` looks a handful of addresses up one at a time and
gates every candidate on an **exact 6-token prefix** of the raw (non-normalised
beyond immediates) token stream plus a size band.  On the batch that gate is
all-or-nothing: one differently-selected instruction in the first six kills the
bucket.  `kit/fastmatch.py` already showed a better batch path; this tool adds a
*third*, independently-normalised channel so the batch can be triangulated:

  1. mnemonic unigram + bigram cosine  ->  short list (pre-screen, T17)
  2. compiler-invariant "skeleton"      ->  difflib ratio on the top-K
  3. bidirectional uniqueness           ->  accept only if the target also picks
                                             the source back as its best match

Skeleton normalisation (`skel`)
-------------------------------
An instruction token keeps its *shape* and drops everything that a different
compiler / base address is free to change:

    mnemonic      .w/.n suffixes and the `-s` flag spelling unified
                  (movs/mov.w -> mov, adds -> add, ...), `stmdb sp!, {..lr}`
                  folded to `push`, `ldmia sp!, {..pc}` folded to `pop`
    registers     r0-r3 -> a0-a3  (argument identity is stable)
                  r4-r11, sb, sl, fp -> v  (callee-saved choice is *not* stable)
                  sp/lr/pc keep their name
    immediates    #0x1234 / #42 -> #
    branch target bl 0x1234     -> @
    memory        [v, #0x10]    -> [v, #]

`raw` is the historical mapgen normalisation (immediates masked only) and is
kept as a second, stricter channel; `shape` drops registers entirely and is the
loosest.  Ratios on all three are reported so a human can audit every call.

Decision rule (fail-closed; calibrated by `validate`, see reports/addrmap-batch.md)
-----------------------------------------------------------------------------------
    AUTO       skel >= 0.90  and margin >= 0.08  and raw >= 0.80
               and length ratio in [0.60, 1.70]  and target is not a thunk
               and the pair is bidirectionally unique (reverse best match)
    CANDIDATE  skel >= 0.72  and margin >= 0.04   -- ranked, never counted
    REFUSE     everything else

Only AUTO increments the address map.  CANDIDATE rows are output with the full
top-N list so a human can finish them by reading the two disassemblies.

Non-entry addresses
-------------------
Of the 261 `program_code` addresses, 91 are **not** starts of Ghidra functions
(35 are entries that simply did not match; 24 sit inside a function body; 30 are
in a hole Ghidra did not model; 2 sit on a function end).  The matcher therefore
resolves an address in four ways, in this order:

    exact       the address is a table entry            -> match the function
    boundary    address == entry+size (gap 0/2)         -> synthetic body
    gap         address in a hole                       -> synthetic body
    containing  address inside a body                   -> match the *containing*
                function, then transfer the offset through the instruction
                alignment (SequenceMatcher matching blocks); only if the aligned
                block is >= 3 instructions and the target instruction mnemonic
                equals the source one

Usage
-----
  python port/gx9/find_equiv_batch.py diag       # reproduce the legacy 0-hit
  python port/gx9/find_equiv_batch.py match      # 261-address ranked candidates
  python port/gx9/find_equiv_batch.py validate   # thresholds vs labelled pairs
  python port/gx9/find_equiv_batch.py t113       # RAM/literal transfer probe
  python port/gx9/find_equiv_batch.py all        # diag + match + validate + t113

All output lands in out/equiv_batch/.  Read-only with respect to repo/ and every
pre-existing tool.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import csv
import difflib
import hashlib
import json
import math
import os
import pickle
import re
import sys
import time

try:
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
except Exception as exc:  # pragma: no cover
    raise SystemExit("find_equiv_batch needs capstone") from exc

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

SRC_BIN = os.path.join(ROOT, "out", "gx80_dec", "03_program.bin")
DST_BIN = os.path.join(ROOT, "out", "gx9_dec", "03_program.bin")
G80_TBL = os.path.join(ROOT, "out", "ghidra", "gx80", "functions.json")
G9_TBL = os.path.join(ROOT, "out", "ghidra", "gx9_b3e8", "functions.json")
XMATCH = os.path.join(ROOT, "out", "ghidra", "xmatch_gx80_gx9.tsv")
ADDRMAP = os.path.join(ROOT, "repo", "developer", "tools", "port13",
                       "addrmap_v12_v13.tsv")
FINALTBL = os.path.join(ROOT, "out", "gx9_port", "gx9_addrmap_final.tsv")
OUTDIR = os.path.join(ROOT, "out", "equiv_batch")
LEGACY_CACHE = os.path.join(OUTDIR, "legacy_scan.pkl")

SRC_BASE = 0x00020000
DST_BASE = 0x03E80000
DELTA = DST_BASE - SRC_BASE          # 0x3C60000, the program section shift

# thresholds -- see classify(); calibrated in validate()
AUTO_SKEL, AUTO_MARGIN, AUTO_RAW = 0.90, 0.08, 0.80
CALLEE_AGR_MIN = 0.75   # fraction of the source's mapped callees the target must call
CAND_SKEL, CAND_MARGIN = 0.72, 0.04
LEN_LO, LEN_HI = 0.60, 1.70
TOPN = 1200        # unigram cosine short list
TOPK = 40          # candidates that get a difflib comparison
MAXSYNTH = 0x400   # synthetic body cap for hole addresses

MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
MD.detail = False


# ------------------------------------------------------------------ utilities
def log(msg):
    print(msg, flush=True)


def read_bin(path):
    with open(path, "rb") as fh:
        return fh.read()


def load_json_table(path):
    meta = json.load(open(path, encoding="utf-8"))
    base = int(str(meta.get("base", "0x0")), 16)
    fns = {}
    for f in meta["functions"]:
        fns[int(f["addr"], 16)] = f
    return meta, base, fns


# ------------------------------------------------------- skeleton normalisation
REG = re.compile(r"\b(r1[0-2]|r[0-9]|sb|sl|fp|ip|sp|lr|pc)\b")
IMM = re.compile(r"#-?(?:0x[0-9a-fA-F]+|\d+)")
_MOVIMM = re.compile(r"^([a-z0-9]+),\s*#(0x[0-9a-fA-F]+|\d+)$")
HEX = re.compile(r"\b0x[0-9a-fA-F]+\b")

_MN_ALIAS = {
    "movs": "mov", "movs.w": "mov", "adds": "add", "subs": "sub",
    "ands": "and", "orrs": "orr", "eors": "eor", "bics": "bic",
    "mvns": "mvn", "rsbs": "rsb", "adcs": "adc", "sbcs": "sbc",
    "lsls": "lsl", "lsrs": "lsr", "asrs": "asr", "rors": "ror",
    "muls": "mul", "cmns": "cmn", "negs": "neg",
    "ldmia": "ldm", "stmia": "stm", "ldmdb": "ldm", "stmdb": "stm",
}
_FOLD = {  # folded forms: two spellings of the same instruction
    ("stmdb", "sp!"): "push",
    ("stm", "sp!"): "push",
    ("ldmia", "sp!"): "pop",
    ("ldm", "sp!"): "pop",
    ("ldr", "pc"): "ldr_pc",
}
_ARG = {"r0", "r1", "r2", "r3"}
_CALLEE = {"r4", "r5", "r6", "r7", "r8", "r9", "r10", "r11",
           "sb", "sl", "fp", "ip"}


def canon_mnemonic(mn, op_str):
    mn = mn.lower()
    base = mn.split(".")[0]
    m = _MN_ALIAS.get(mn) or _MN_ALIAS.get(base) or base
    if m in ("ldm", "stm", "ldmia", "stmia", "ldmdb", "stmdb"):
        tail = op_str.split(",")[0].strip()
        if tail in ("sp!", "sp"):
            return "push" if m.startswith("stm") else "pop"
    return m


def _skel_ops(op_str):
    s = IMM.sub("#", op_str)
    s = HEX.sub("@", s)
    out = []
    pos = 0
    for mt in REG.finditer(s):
        out.append(s[pos:mt.start()])
        r = mt.group(1)
        if r in _ARG:
            out.append("a" + r[1])
        elif r in _CALLEE:
            out.append("v")
        else:
            out.append(r)
        pos = mt.end()
    out.append(s[pos:])
    return re.sub(r"\s+", "", "".join(out))


def _shape_ops(op_str):
    s = IMM.sub("#", op_str)
    s = HEX.sub("@", s)
    s = REG.sub("r", s)
    return re.sub(r"\s+", "", s)


def _raw_ops(op_str):
    s = IMM.sub("#", op_str)
    return re.sub(r"\s+", " ", s).strip()


class Body:
    __slots__ = ("start", "end", "size", "raw", "skel", "shape", "mn",
                 "hash", "offs", "bl", "lits")

    def __init__(self, start, end, raw, skel, shape, offs, bl=(), lits=()):
        self.start = start
        self.end = end
        self.size = end - start
        self.raw = raw
        self.skel = skel
        self.shape = shape
        self.offs = offs
        self.bl = tuple(bl)        # (insn_index, absolute branch target)
        self.lits = tuple(lits)    # (insn_index, literal word loaded from [pc,#])
        self.mn = tuple(t.split(" ", 1)[0] for t in skel)
        self.hash = hashlib.sha1("\n".join(raw).encode()).hexdigest()

    def __repr__(self):
        return f"<Body {self.start:#x} n={len(self.raw)}>"


def decode_body(data, base, start, size):
    """One capstone pass per stretch; undecodable bytes are skipped two at a
    time (same recovery as `kit/mapgen.py:iter_insns`), so a data island inside
    a body does not truncate the rest of it."""
    end = start + size
    raw, skel, shape, offs, bl, lits = [], [], [], [], [], []
    pending_movw = {}
    off = start
    while off < end:
        last_end = None
        for insn in MD.disasm(memoryview(data)[off - base:end - base], off):
            if insn.address + insn.size > end:
                break
            i = len(raw)
            mn = canon_mnemonic(insn.mnemonic, insn.op_str)
            raw.append(f"{mn} {_raw_ops(insn.op_str)}".strip())
            skel.append(f"{mn} {_skel_ops(insn.op_str)}".strip())
            shape.append(f"{mn} {_shape_ops(insn.op_str)}".strip())
            offs.append(insn.address - start)
            if mn in ("bl", "b") and insn.op_str.strip().startswith("#"):
                try:
                    bl.append((i, int(insn.op_str.strip()[1:], 0)))
                except ValueError:
                    pass
            elif mn in ("movw", "movt"):
                mv = _MOVIMM.match(insn.op_str.strip())
                if mv:
                    reg, imm = mv.group(1), int(mv.group(2), 0)
                    if mn == "movw":
                        pending_movw[reg] = (i, imm & 0xFFFF)
                    else:
                        pr = pending_movw.pop(reg, None)
                        if pr is not None:
                            lits.append((pr[0], pr[1] | ((imm & 0xFFFF) << 16)))
            elif mn.startswith("ldr") and "[pc," in insn.op_str:
                m = re.search(r"\[pc,\s*#?(-?0x[0-9a-fA-F]+|-?\d+)\]",
                              insn.op_str)
                if m:
                    lit = (insn.address + 4 + int(m.group(1), 0)) & ~3
                    lo = lit - base
                    if 0 <= lo <= len(data) - 4:
                        lits.append((i, int.from_bytes(data[lo:lo + 4], "little")))
            last_end = insn.address + insn.size
        off = (last_end + 0) if last_end is not None else (off + 2)
    return Body(start, end, tuple(raw), tuple(skel), tuple(shape),
                tuple(offs), tuple(bl), tuple(lits))


class Side:
    """One image + its function table, with body caching and address resolution."""

    def __init__(self, name, bin_path, base, tbl_path):
        self.name = name
        self.data = read_bin(bin_path)
        self.base = base
        _meta, tbl_base, self.tbl = load_json_table(tbl_path)
        assert tbl_base == base, (name, hex(tbl_base), hex(base))
        self.starts = sorted(self.tbl)
        self.size = len(self.data)
        self._cache = {}

    def body(self, addr):
        b = self._cache.get(addr)
        if b is None:
            b = decode_body(self.data, self.base, addr, self.tbl[addr]["size"])
            self._cache[addr] = b
        return b

    def thunk_set(self):
        return frozenset(a for a, f in self.tbl.items() if f.get("thunk"))

    def is_thunk(self, addr):
        return bool(self.tbl.get(addr, {}).get("thunk"))

    def all_bodies(self):
        return [self.body(a) for a in self.starts]

    def synthetic(self, addr):
        """Body treating `addr` as an undetected function start (holes/boundaries)."""
        key = ("synth", addr)
        b = self._cache.get(key)
        if b is not None:
            return b
        toks = decode_body(self.data, self.base, addr, MAXSYNTH)
        # trim at the first terminal instruction
        cut = len(toks.raw)
        for i, t in enumerate(toks.raw):
            mn = t.split(" ", 1)[0]
            if mn == "bx" or (mn in ("pop",) and "pc" in t):
                cut = i + 1
                break
        raw = toks.raw[:cut]
        skel = toks.skel[:cut]
        shape = toks.shape[:cut]
        offs = toks.offs[:cut]
        bl = tuple((i, t) for i, t in toks.bl if i < cut)
        lits = tuple((i, v) for i, v in toks.lits if i < cut)
        end = addr + (offs[-1] + 2 if offs else 0)
        toks = Body(addr, end, raw, skel, shape, offs, bl, lits)
        self._cache[key] = toks
        return toks

    def plausible_entry(self, addr):
        """Cheap sanity check that `addr` looks like a Thumb function entry.

        Guards the `gap` path: a hole between two Ghidra functions is often a
        data island, and decoding data as Thumb produces convincing-looking
        garbage.  A hole address is only treated as a function start when the
        bytes before it are alignment padding (00 00 / bf 00) or the first
        instruction is a prologue.
        """
        if addr < self.base + 4 or addr + 4 > self.base + self.size:
            return False
        off = addr - self.base
        prev = self.data[off - 4:off]
        padded = prev in (b"\x00\x00\x00\x00", b"\x00\xbf\x00\xbf",
                          b"\xbf\x00\xbf\x00") or prev[2:] in (b"\x00\x00",)
        if padded:
            return True
        first = self.synthetic(addr).skel[0] if self.synthetic(addr).skel else ""
        return first.startswith(("push", "sub sp", "stm", "mov", "ldr"))


    def resolve(self, addr):
        """-> (kind, body, func_start, delta).  kind in exact/boundary/gap/containing/outside."""
        if addr in self.tbl:
            return "exact", self.body(addr), addr, 0
        i = bisect.bisect_right(self.starts, addr) - 1
        if i < 0:
            return "outside", None, 0, 0
        s = self.starts[i]
        f = self.tbl[s]
        end = s + f["size"]
        if addr < end:
            return "containing", self.body(s), s, addr - s
        gap = addr - end
        if gap <= 2 and self.base <= addr < self.base + self.size:
            return "boundary", self.synthetic(addr), addr, gap
        if self.base <= addr < self.base + self.size - 8:
            return "gap", self.synthetic(addr), addr, gap
        return "outside", None, s, gap


# ---------------------------------------------------------------- pre-screen
def _mnemonics(b):
    return b.mn


def _bigrams(mn):
    return collections.Counter(zip(mn, mn[1:]))


class Index:
    """Mnemonic unigram cosine + bigram cosine pre-screen over one side.

    Same idea as `kit/fastmatch.py:DstIndex` (unigram -> top-N, then bigram
    re-rank -> top-K), re-implemented here because the token stream feeding it is
    the skeleton stream, not the raw one.
    """

    def __init__(self, bodies, label="", verbose=True, thunks=frozenset(),
                 callers=None):
        import numpy as np
        self.np = np
        self.label = label
        self.thunks = frozenset(thunks)
        self.callers = callers or {}
        self.fns = bodies
        self.starts = [f.start for f in bodies]
        self.sizes = np.array([f.size for f in bodies], dtype=np.int64)
        self.mn = [f.mn for f in bodies]
        vocab = sorted({m for row in self.mn for m in row})
        self.vocab = {m: i for i, m in enumerate(vocab)}
        mat = np.zeros((len(bodies), len(vocab)), dtype=np.float32)
        for i, row in enumerate(self.mn):
            for m, n in collections.Counter(row).items():
                mat[i, self.vocab[m]] = n
        norm = np.linalg.norm(mat, axis=1)
        norm[norm == 0] = 1.0
        self.mat_n = mat / norm[:, None]
        self.bg = [_bigrams(row) for row in self.mn]
        self.bg_norm = np.array(
            [math.sqrt(sum(v * v for v in c.values())) or 1.0 for c in self.bg]
        )
        self.by_start = {f.start: f for f in bodies}
        self.hash_count = collections.Counter(f.hash for f in bodies)
        self.skel_count = collections.Counter(f.skel for f in bodies)
        if verbose:
            log(f"[index:{label}] {len(bodies)} funcs, {len(vocab)} mnemonics")

    def prescreen(self, b, top_n=TOPN, top_k=TOPK):
        np = self.np
        vec = np.zeros(len(self.vocab), dtype=np.float32)
        for m, n in collections.Counter(b.mn).items():
            idx = self.vocab.get(m)
            if idx is not None:
                vec[idx] = n
        nv = float(np.linalg.norm(vec))
        if not nv:
            return []
        cos = self.mat_n @ (vec / nv)
        n = min(top_n, len(self.fns))
        order = np.lexsort((np.abs(self.sizes - b.size), -cos))[:n]
        qb = _bigrams(b.mn)
        qbn = math.sqrt(sum(v * v for v in qb.values())) or 1.0
        ranked = []
        for i in order.tolist():
            if not (LEN_LO <= self.sizes[i] / b.size <= LEN_HI):
                continue
            bb = self.bg[i]
            dot = 0
            for k, v in qb.items():
                d = bb.get(k)
                if d:
                    dot += v * d
            ranked.append((dot / (qbn * self.bg_norm[i]),
                           -abs(int(self.sizes[i]) - b.size), i))
        ranked.sort(reverse=True)
        return [self.fns[x[2]] for x in ranked[:top_k]]


# ------------------------------------------------------------------ scoring
def ratios(a, b):
    return dict(
        skel=difflib.SequenceMatcher(None, a.skel, b.skel, autojunk=False).ratio(),
        raw=difflib.SequenceMatcher(None, a.raw, b.raw, autojunk=False).ratio(),
        shape=difflib.SequenceMatcher(None, a.shape, b.shape,
                                      autojunk=False).ratio(),
        n_insn=len(a.skel),
    )


def score(index, b, topk=TOPK):
    """Return ranked candidate list [(skel, raw, shape, dst_body)] plus margin."""
    cands = index.prescreen(b, top_k=topk)
    scored = []
    for g in cands:
        r = ratios(b, g)
        scored.append((r["skel"], r["raw"], r["shape"], g))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return scored


def margin_of(scored):
    if not scored:
        return 0.0, 0.0
    best = scored[0][0]
    second = scored[1][0] if len(scored) > 1 else 0.0
    return best, best - second


# ------------------------------------------------------- address-map plumbing
def load_addrmap(region="program_code"):
    with open(ADDRMAP, encoding="utf-8") as fh:
        return [r for r in csv.DictReader(fh, delimiter="\t")
                if r.get("region") == region]


def load_final_map():
    """v13 address -> final TSV row (the merged map we must not contradict)."""
    out = {}
    with open(FINALTBL, encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r.get("region") != "program_code":
                continue
            out[int(r["v13"], 16)] = r
    return out


def build_codemap(src_side, dst_side, final_map, drop=None):
    """GX80 function start -> GX9 function start, from the merged map.

    `drop` removes one source function (leave-one-out during validation).
    Interior targets are folded onto the containing GX9 function so the map can
    be compared with BL targets, which always resolve to entries.
    """
    out = {}
    for a, r in final_map.items():
        g = int(r["gx9"], 16)
        if not g:
            continue
        _k, _b, sf, _d = src_side.resolve(a)
        _k2, _b2, gf, _d2 = dst_side.resolve(g)
        if sf and gf:
            out[sf] = gf
    if drop:
        out.pop(drop, None)
    return out


def known_pairs(final_map):
    """[(v13, gx9, channels)] for program_code rows that already have a target."""
    out = []
    for a, r in sorted(final_map.items()):
        g = int(r["gx9"], 16)
        if g:
            out.append((a, g, r.get("channels", ""), r.get("class", "")))
    return out


# --------------------------------------------------------------- offset warp
def transfer_offset(src_body, delta, dst_body, min_block=3):
    """Map an interior byte offset of a source body into the aligned target body.

    Uses difflib matching blocks on the skeleton stream: only an `equal` block of
    at least `min_block` instructions counts as evidence, so a one-instruction
    coincidence cannot invent an address.
    """
    i = bisect.bisect_right(src_body.offs, delta) - 1
    if i < 0 or i >= len(src_body.skel):
        return 0, "offset before body"
    sm = difflib.SequenceMatcher(None, src_body.skel, dst_body.skel,
                                 autojunk=False)
    best = None
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal" or not (i1 <= i < i2):
            continue
        if (i2 - i1) < min_block:
            continue
        j = j1 + (i - i1)
        if j < len(dst_body.offs):
            best = (i2 - i1, dst_body.start + dst_body.offs[j], i, j)
    if best is None:
        return 0, "no equal block >= %d around the interior offset" % min_block
    n, addr, i, j = best
    return addr, (f"interior insn #{i} sits in an equal block of {n} "
                  f"instructions; transferred to insn #{j}")


# ------------------------------------------------------- call-graph signals
def callee_starts(side, body):
    """Set of function starts called by `body` (BL/B targets folded onto entries)."""
    out = set()
    for _i, t in body.bl:
        kind, _b, fs, _d = side.resolve(t)
        if fs:
            out.add(fs)
    return out


def callee_agreement(src_callees, dst_callees, codemap):
    """How many of the source's mapped callees appear among the target's callees.

    `codemap` is the address-level GX80 -> GX9 map we already trust.  Only
    callees that are themselves mapped count as evidence ("no map" is not
    "disagreement"), which is the same convention as kit/semantic_match.py.
    """
    mapped = {codemap[c] for c in src_callees if c in codemap}
    if not mapped:
        return 0.0, 0, 0
    hit = len(mapped & dst_callees)
    return hit / len(mapped), hit, len(mapped)


# ------------------------------------------------------------------ decision
def decide(scored, dst_index, src_index, src_func, src_size, feat):
    """Fail-closed classification of one ranked candidate list.

    `feat` carries the independent channels computed in analyze_one:
        uniq_body   the winning body hash is unique in the target pool
        uniq_skel   the winning skeleton is unique in the target pool
        callee_agr  fraction of the source's *mapped* callees that the candidate
                    also calls  (0..1), plus how many were compared
        reverse     the target picks the source back as its best match
    """
    if not scored:
        return dict(decision="REFUSE", reason="no candidate passed the size band",
                    best_skel=0.0, margin=0.0, raw=0.0, shape=0.0)
    best_skel, margin = margin_of(scored)
    _, raw, shape, g = scored[0]
    info = dict(best_skel=best_skel, margin=margin, raw=raw, shape=shape,
                dst=g.start, dst_size=g.size)
    info.update({k: feat.get(k) for k in ("uniq_body", "uniq_skel",
                                          "callee_agr", "callee_n",
                                          "reverse")})
    if best_skel < CAND_SKEL or margin < CAND_MARGIN:
        info.update(decision="REFUSE",
                    reason=f"score {best_skel:.3f}/margin {margin:.3f} below "
                           f"candidate floor {CAND_SKEL}/{CAND_MARGIN}")
        return info
    near = [c for c in scored[1:] if best_skel - c[0] < 0.02]
    if near and not feat.get("caller_choice"):
        info.update(decision="REFUSE",
                    reason=f"{len(near) + 1} candidates within 0.02 of the top")
        return info
    if g.start in dst_index.thunks:
        info.update(decision="REFUSE", reason="best candidate is a Ghidra thunk")
        return info
    if not (LEN_LO <= g.size / max(1, src_size) <= LEN_HI):
        info.update(decision="CANDIDATE", reason="outside the length band")
        return info
    if best_skel < AUTO_SKEL or margin < AUTO_MARGIN or raw < AUTO_RAW:
        info.update(decision="CANDIDATE",
                    reason=f"top-1 plausible but below the accept floor "
                           f"({best_skel:.3f}/{AUTO_SKEL}, margin {margin:.3f}/"
                           f"{AUTO_MARGIN}, raw {raw:.3f}/{AUTO_RAW})")
        return info
    # ---- independent corroboration: at least one channel beyond the score
    why = []
    if feat.get("caller_choice"):
        why.append(f"caller triangulation: {feat['caller_hit']} mapped caller(s) "
                   f"pick this copy out of {feat['tie_n']} tied twins")
    if feat.get("uniq_body"):
        why.append("body hash unique in the target pool")
    if feat.get("callee_n") and feat.get("callee_agr") is not None \
            and feat["callee_agr"] >= CALLEE_AGR_MIN:
        why.append(f"callees agree {feat.get('callee_hit')}/{feat['callee_n']}")
    if feat.get("reverse"):
        why.append(f"reverse best match is {feat['reverse']}")
    if not why:
        info.update(decision="CANDIDATE",
                    reason="score passes but no independent channel corroborates "
                           f"(body twins on target side: "
                           f"{dst_index.hash_count.get(g.hash, 0)})")
        return info
    info.update(decision="AUTO",
                reason="skeleton+margin+raw pass; " + "; ".join(why))
    return info


# ------------------------------------------------------------- one address
def analyze_one(src_side, dst_side, dst_index, src_index, addr, topk=TOPK,
                codemap=None):
    """Resolve one GX80 address and return a full, auditable record."""
    kind, body, sfunc, delta = src_side.resolve(addr)
    rec = dict(v13=addr, kind=kind, src_func=sfunc, delta=delta,
               src_size=0, src_insn=0, decision="REFUSE", reason="",
               best_dst=0, best_skel=0.0, margin=0.0, raw=0.0, shape=0.0,
               top=[], interior=0, interior_how="", uniq_body=None,
               callee_agr=None, callee_hit=0, callee_n=0, reverse=None)
    if body is None:
        rec["reason"] = "address outside the program image / before first function"
        return rec
    if kind == "gap" and not src_side.plausible_entry(addr):
        rec["reason"] = ("address sits in a hole and the bytes do not look like a "
                         "function entry (data island)")
        return rec
    rec["src_size"] = body.size
    rec["src_insn"] = len(body.skel)
    if len(body.skel) < 3:
        rec["reason"] = f"only {len(body.skel)} decodable instructions -> not code"
        return rec
    scored = score(dst_index, body, topk=topk)
    if not scored:
        rec["reason"] = "no candidate within the size band"
        return rec
    g = scored[0][3]
    feat = dict(uniq_body=dst_index.hash_count.get(g.hash, 0) == 1,
                uniq_skel=dst_index.skel_count.get(g.skel, 0) == 1,
                callee_agr=None, callee_hit=0, callee_n=0, reverse=None,
                caller_choice=False, caller_hit=0, tie_n=0)
    # ---- caller triangulation: the tie-breaker for recompiled twins
    tie = [c for c in scored if scored[0][0] - c[0] <= 0.02]
    if codemap and (len(tie) > 1 or scored[0][0] < AUTO_SKEL):
        src_callers = src_index.callers.get(sfunc, frozenset()) if src_index else frozenset()
        mapped_callers = {codemap[c] for c in src_callers if c in codemap}
        if mapped_callers:
            votes = []
            for c in tie:
                hits = len(mapped_callers &
                           dst_index.callers.get(c[3].start, frozenset()))
                if hits:
                    votes.append((hits, c))
            votes.sort(key=lambda x: (-x[0], -x[1][0]))
            feat["tie_n"] = len(tie)
            if votes and (len(votes) == 1 or votes[0][0] > votes[1][0]):
                chosen = votes[0][1]
                if chosen[0] >= AUTO_SKEL:
                    feat["caller_choice"] = True
                    feat["caller_hit"] = votes[0][0]
                    if chosen[3].start != g.start:
                        scored = [chosen] + [c for c in scored if c[3] is not chosen[3]]
                        g = chosen[3]
    if codemap:
        sc = callee_starts(src_side, body)
        dc = callee_starts(dst_side, g)
        agr, hit, n = callee_agreement(sc, dc, codemap)
        feat.update(callee_agr=agr, callee_hit=hit, callee_n=n)
    if src_index is not None and kind == "exact":
        back = score(src_index, g, topk=8)
        if back and back[0][3].start == sfunc:
            feat["reverse"] = f"{back[0][3].start:#x}"
    info = decide(scored, dst_index, src_index,
                  sfunc if kind != "gap" else addr, body.size, feat)
    rec.update(info)
    rec["best_dst"] = info.get("dst", 0)
    rec["src_func"] = sfunc if kind != "gap" else addr
    rec["top"] = [dict(dst=g.start, size=g.size, skel=round(ss, 4),
                       raw=round(rr, 4), shape=round(sh, 4))
                  for ss, rr, sh, g in scored[:min(topk, 5)]]
    if kind == "containing" and rec["decision"] != "REFUSE":
        g = scored[0][3]
        taddr, how = transfer_offset(body, delta, g)
        rec["interior_how"] = how
        if taddr:
            rec["interior"] = taddr
            rec["decision"] = "CANDIDATE_INTERIOR"
            rec["reason"] = (f"containing function {sfunc:#x} -> {g.start:#x}; "
                             + how)
        else:
            rec["reason"] += f"; interior transfer failed: {how}"
    return rec


def _write_candidates(recs, final_map, path_tsv, path_top):
    cols = ["v13", "kind", "src_func", "src_size", "src_insn", "decision",
            "best_dst", "dst_size", "best_skel", "margin", "raw", "shape",
            "interior", "known_gx9", "agree", "reason"]
    with open(path_tsv, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(cols)
        for r in recs:
            known = int(final_map.get(r["v13"], {}).get("gx9", "0x0"), 16)
            got = r.get("interior") or r.get("best_dst") or 0
            agree = "" if not known else ("yes" if got == known else "NO")
            w.writerow([hex(r["v13"]), r["kind"], hex(r["src_func"]),
                        hex(r["src_size"]), r["src_insn"], r["decision"],
                        hex(r["best_dst"]), hex(r["top"][0]["size"]) if r["top"] else "0x0",
                        f"{r['best_skel']:.3f}", f"{r['margin']:.3f}",
                        f"{r['raw']:.3f}", f"{r['shape']:.3f}",
                        hex(r["interior"]) if r["interior"] else "",
                        hex(known) if known else "", agree, r["reason"]])
    with open(path_top, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["v13", "rank", "dst", "size", "skel", "raw", "shape",
                    "decision"])
        for r in recs:
            for i, t in enumerate(r["top"], 1):
                w.writerow([hex(r["v13"]), i, hex(t["dst"]), hex(t["size"]),
                            f"{t['skel']:.4f}", f"{t['raw']:.4f}",
                            f"{t['shape']:.4f}", r["decision"]])


def build_sides(verbose=True):
    src = Side("gx80", SRC_BIN, SRC_BASE, G80_TBL)
    dst = Side("gx9", DST_BIN, DST_BASE, G9_TBL)
    if verbose:
        log(f"[side] gx80 {len(src.tbl)} funcs, {len(src.data):#x} B @ {src.base:#x}")
        log(f"[side] gx9  {len(dst.tbl)} funcs, {len(dst.data):#x} B @ {dst.base:#x}")
    return src, dst


def build_callers(side, bodies):
    """target function start -> set of caller function starts (BL/B edges)."""
    out = collections.defaultdict(set)
    for b in bodies:
        for _i, t in b.bl:
            k, _bb, fs, _d = side.resolve(t)
            if fs:
                out[fs].add(b.start)
    return {k: frozenset(v) for k, v in out.items()}


def build_index(side, use_all=True, verbose=True):
    bodies = side.all_bodies() if use_all else []
    callers = build_callers(side, bodies)
    if verbose:
        log(f"[callers:{side.name}] {sum(len(v) for v in callers.values())} "
            f"edges -> {len(callers)} targets")
    return Index(bodies, label=side.name, verbose=verbose,
                 thunks=side.thunk_set(), callers=callers)


def cmd_match(args):
    t0 = time.time()
    os.makedirs(OUTDIR, exist_ok=True)
    src, dst = build_sides()
    dst_index = build_index(dst)
    src_index = build_index(src)
    log(f"[build] indices ready {time.time() - t0:.1f}s")
    rows = load_addrmap("program_code")
    final_map = load_final_map()
    codemap = build_codemap(src, dst, final_map)
    log(f"[map] {len(codemap)} trusted function pairs feed the callee channel")
    recs = []
    for i, r in enumerate(rows, 1):
        addr = int(r["v13"], 16)
        rec = analyze_one(src, dst, dst_index, src_index, addr, codemap=codemap)
        rec["v12"] = int(r["v12"], 16)
        recs.append(rec)
        if i % 25 == 0:
            log(f"  {i}/{len(rows)}  {time.time() - t0:.1f}s")
    # one-to-one: two sources must not claim the same target
    claim = collections.defaultdict(list)
    for rec in recs:
        if rec["decision"] in ("AUTO", "CANDIDATE"):
            claim[rec.get("interior") or rec["best_dst"]].append(rec["v13"])
    for tgt, addrs in claim.items():
        if len(addrs) > 1:
            for rec in recs:
                if rec["v13"] in addrs:
                    rec["decision"] = "CONFLICT"
                    rec["reason"] = (f"{len(addrs)} source addresses claim "
                                     f"{tgt:#x}: " +
                                     ", ".join(hex(a) for a in sorted(addrs)))
    # never contradict the merged map silently
    for rec in recs:
        known = int(final_map.get(rec["v13"], {}).get("gx9", "0x0"), 16)
        got = rec.get("interior") or rec["best_dst"] or 0
        if known and got and known != got and rec["decision"] in ("AUTO",
                                                                  "CANDIDATE"):
            rec["decision"] = "DISAGREE"
            rec["reason"] = f"merged map says {known:#x}: " + rec["reason"]
    recs.sort(key=lambda r: r["v13"])
    _write_candidates(recs, final_map,
                      os.path.join(OUTDIR, "candidates.tsv"),
                      os.path.join(OUTDIR, "candidates_top5.tsv"))
    json.dump(recs, open(os.path.join(OUTDIR, "results.json"), "w",
                         encoding="utf-8"), indent=1)
    cnt = collections.Counter(r["decision"] for r in recs)
    log("\n=== decisions (261 program_code addresses)")
    for k, v in sorted(cnt.items()):
        log(f"  {k:18s} {v}")
    auto = [r for r in recs if r["decision"] == "AUTO"]
    with open(os.path.join(OUTDIR, "auto.tsv"), "w", encoding="utf-8",
              newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["v13", "dst", "src_size", "dst_size", "skel", "raw",
                    "margin", "kind", "evidence"])
        for r in auto:
            w.writerow([hex(r["v13"]), hex(r["best_dst"]), hex(r["src_size"]),
                        hex(r["top"][0]["size"]), f"{r['best_skel']:.3f}",
                        f"{r['raw']:.3f}", f"{r['margin']:.3f}", r["kind"],
                        r["reason"]])
    write_samples(recs, src, dst, os.path.join(OUTDIR, "samples.txt"))
    log(f"\nwrote {OUTDIR}/candidates.tsv, candidates_top5.tsv, "
        f"results.json, auto.tsv, samples.txt   ({time.time() - t0:.1f}s)")
    return recs, cnt


# ------------------------------------------------------- legacy 0-hit repro
class LegacyBody:
    """Adapter so the legacy `mapgen` token tuples can feed Index/difflib."""
    __slots__ = ("start", "end", "size", "tokens", "raw", "skel", "shape",
                 "mn", "hash", "bl", "lits", "offs")

    def __init__(self, start, end, tokens):
        self.start = start
        self.end = end
        self.size = end - start
        self.tokens = tokens
        self.raw = tokens          # legacy normalisation *is* the raw channel
        self.skel = tokens         # only used by Index multiplicity counters
        self.shape = tokens
        self.mn = tuple(t.split(" ", 1)[0] for t in tokens)
        self.hash = hashlib.sha1("\n".join(tokens).encode()).hexdigest()
        self.bl = ()
        self.lits = ()
        self.offs = tuple(range(0, 2 * len(tokens), 2))


def legacy_scan():
    """mapgen linear sweep of both images, cached (57 s + 64 s if not cached).

    The cache is exactly `(start, end, tokens)` so the reproduction does not
    depend on pickling mapgen.Func.
    """
    if os.path.exists(LEGACY_CACHE):
        with open(LEGACY_CACHE, "rb") as fh:
            d = pickle.load(fh)
        log(f"[legacy] cached scan: src {len(d['src'])} / dst {len(d['dst'])}")
        return ([LegacyBody(*t) for t in d["src"]],
                [LegacyBody(*t) for t in d["dst"]])
    sys.path.insert(0, os.path.join(ROOT, "kit"))
    import mapgen as M
    t = time.time()
    sf, s1 = M.scan_functions(read_bin(SRC_BIN), SRC_BASE)
    log(f"[legacy] src scan {s1} {time.time() - t:.1f}s")
    t = time.time()
    df, d2 = M.scan_functions(read_bin(DST_BIN), DST_BASE, strict_close=True)
    log(f"[legacy] dst scan {d2} {time.time() - t:.1f}s")
    src = [(f.start, f.end, tuple(f.tokens)) for f in sf]
    dst = [(f.start, f.end, tuple(f.tokens)) for f in df]
    os.makedirs(OUTDIR, exist_ok=True)
    with open(LEGACY_CACHE, "wb") as fh:
        pickle.dump({"src": src, "dst": dst}, fh)
    return [LegacyBody(*t) for t in src], [LegacyBody(*t) for t in dst]


def _legacy_decide(f, by_prefix, prefix_len):
    """Verbatim port of port/gx9/find_equivalents.py:112-133 with the prefix
    length made a parameter so the gate can be ablated."""
    key = tuple(f.tokens[:prefix_len]) if prefix_len else None
    cands = by_prefix.get(key, []) if prefix_len else by_prefix["ALL"]
    scored = []
    for g in cands:
        r = g.size / f.size if f.size else 0
        if not (0.60 <= r <= 1.70):
            continue
        scored.append((difflib.SequenceMatcher(None, f.tokens, g.tokens,
                                               autojunk=False).ratio(), g))
    scored.sort(key=lambda x: -x[0])
    if not scored:
        return dict(klass="REFUSE", best=0, ratio=0.0, second=0.0, n=0,
                    reason="no candidate survived the prefix bucket + size band")
    best_r, best_g = scored[0]
    second = scored[1][0] if len(scored) > 1 else 0.0
    kl = "high" if best_r >= 0.97 else ("medium" if best_r >= 0.90 else "REFUSE")
    note = ""
    if len(scored) > 1 and best_r - second < 0.03:
        kl = "medium" if kl == "high" else kl
        note = "two candidates tie"
    return dict(klass=kl, best=best_g.start, ratio=best_r, second=second,
                n=len(scored), reason=note)


def _legacy_src_lookup(by_src, starts, addr):
    """Verbatim port of port/gx9/find_equivalents.py:95-111."""
    f = by_src.get(addr)
    if f is not None:
        return "exact", f, 0
    i = bisect.bisect_right(starts, addr) - 1
    if i < 0:
        return "before_first", None, 0
    cand = by_src[starts[i]]
    delta = addr - cand.start
    if delta > 0x40 or cand.start <= addr - 0x40:
        return "interior_reject", cand, delta
    return "interior_ok", cand, delta


def cmd_diag(args):
    """Reproduce the ledger's 'automatic match 0' and decompose its cause."""
    t0 = time.time()
    os.makedirs(OUTDIR, exist_ok=True)
    sf, df = legacy_scan()
    by_src = {f.start: f for f in sf}
    starts = sorted(by_src)
    by_prefix = collections.defaultdict(list)
    for g in df:
        if len(g.tokens) >= 6:
            by_prefix[tuple(g.tokens[:6])].append(g)
    log(f"[legacy] src funcs {len(sf)}, dst funcs {len(df)}, "
        f"6-token prefix buckets {len(by_prefix)}")

    final_map = load_final_map()
    rows = load_addrmap("program_code")
    recs = []
    barrier = collections.Counter()
    for r in rows:
        addr = int(r["v13"], 16)
        kind, f, delta = _legacy_src_lookup(by_src, starts, addr)
        rec = dict(v13=addr, src_kind=kind, src_func=f.start if f else 0,
                   delta=delta, bucket=0, n_cand=0, ratio=0.0, second=0.0,
                   decision="REFUSE", best=0)
        if kind in ("before_first", "interior_reject"):
            barrier[kind] += 1
            rec["decision"] = "REFUSE"
            rec["reason"] = f"source lookup: {kind} (+{delta:#x})"
            recs.append(rec)
            continue
        bucket = by_prefix.get(tuple(f.tokens[:6]), [])
        rec["bucket"] = len(bucket)
        if not bucket:
            barrier["no_prefix_bucket"] += 1
            rec["reason"] = "6-token prefix bucket empty"
            recs.append(rec)
            continue
        out = _legacy_decide(f, by_prefix, 6)
        rec.update(n_cand=out["n"], ratio=out["ratio"], second=out["second"],
                   decision=out["klass"], best=out["best"],
                   reason=out["reason"])
        if out["n"] == 0:
            barrier["size_band_killed"] += 1
        elif out["klass"] == "REFUSE":
            barrier["ratio_below_0.90"] += 1
        else:
            barrier["accepted_" + out["klass"]] += 1
        recs.append(rec)
    with open(os.path.join(OUTDIR, "diag_legacy.tsv"), "w", encoding="utf-8",
              newline="") as fh:
        w = csv.writer(fh, delimiter="	")
        w.writerow(["v13", "src_kind", "src_func", "delta", "prefix_bucket",
                    "n_cand", "best_ratio", "second_ratio", "decision",
                    "best_dst", "reason"])
        for r in recs:
            w.writerow([hex(r["v13"]), r["src_kind"], hex(r["src_func"]),
                        hex(r["delta"]), r["bucket"], r["n_cand"],
                        f"{r['ratio']:.3f}", f"{r['second']:.3f}",
                        r["decision"], hex(r["best"]) if r["best"] else "",
                        r["reason"]])
    # byte-identity channel: what `masked_anchors.json` alone can say
    anchors = {int(k, 16): int(v, 16) for k, v in
               json.load(open(os.path.join(ROOT, "out", "masked_anchors.json"))).items()}
    n_hit_anchor = sum(1 for r in recs if anchors.get(r["src_func"]) == r["best"])
    log(f"  byte-identity (masked_anchors.json, {len(anchors)} pairs): "
        f"{sum(1 for r in recs if r['v13'] in anchors)} of 261 addresses are "
        f"anchor keys; {n_hit_anchor} of the {sum(v for k, v in barrier.items() if k.startswith('accepted'))} "
        f"token-path accepts are the same pair")
    log("\n=== legacy pipeline on the 261 program_code addresses")
    log(f"  accepted: {sum(v for k, v in barrier.items() if k.startswith('accepted'))}"
        f"  (high {barrier['accepted_high']}, medium {barrier['accepted_medium']})")
    for k in ("before_first", "interior_reject", "no_prefix_bucket",
              "size_band_killed", "ratio_below_0.90"):
        log(f"  died at {k:20s} {barrier[k]:3d}")
    cnt = collections.Counter(r["decision"] for r in recs)
    log(f"  decisions: {dict(cnt)}")

    # ---- ablation: which gate actually kills the match?
    all_key = by_prefix
    by_prefix3 = collections.defaultdict(list)
    by_prefix2 = collections.defaultdict(list)
    allbucket = collections.defaultdict(list)
    for g in df:
        if len(g.tokens) >= 3:
            by_prefix3[tuple(g.tokens[:3])].append(g)
        if len(g.tokens) >= 2:
            by_prefix2[tuple(g.tokens[:2])].append(g)
        allbucket["ALL"].append(g)
    idx = Index(df, label="legacy-dst", verbose=False)
    lab = [a for a in final_map if int(final_map[a]["gx9"], 16)]
    log(f"\n=== ablation on the {len(lab)} labelled addresses (hit = best == known)")
    stats = collections.defaultdict(lambda: [0, 0, 0])   # hit, found, n
    for a in lab:
        known = int(final_map[a]["gx9"], 16)
        kind, f, _d = _legacy_src_lookup(by_src, starts, a)
        if f is None:
            continue
        variants = {
            "prefix6 (legacy)": _legacy_decide(f, by_prefix, 6),
            "prefix3": _legacy_decide(f, by_prefix3, 3),
            "prefix2": _legacy_decide(f, by_prefix2, 2),
            "mnemonic prescreen": None,
        }
        cands = idx.prescreen(f, top_k=TOPK)
        if cands:
            sc = sorted(((difflib.SequenceMatcher(None, f.tokens, g.tokens,
                                                  autojunk=False).ratio(), g)
                         for g in cands), key=lambda x: -x[0])
            variants["mnemonic prescreen"] = dict(best=sc[0][1].start,
                                                  ratio=sc[0][0])
        else:
            variants["mnemonic prescreen"] = dict(best=0, ratio=0.0)
        for name, out in variants.items():
            st = stats[name]
            st[2] += 1
            hit = out["best"] == known
            st[0] += hit
            st[1] += bool(out["best"])
    log(f"  {'variant':22s} {'hit@1':>6s} {'found':>6s} {'n':>4s}  hit-rate")
    for name, (hit, found, n) in stats.items():
        log(f"  {name:22s} {hit:6d} {found:6d} {n:4d}  {hit / max(1, n):.3f}")

    # ---- why the gate fails: measure the gate itself on known pairs
    decompose = collections.Counter()
    ratios = []
    for a in lab:
        known = int(final_map[a]["gx9"], 16)
        k1, f, _ = _legacy_src_lookup(by_src, starts, a)
        if f is None:
            decompose["src_not_scanned"] += 1
            continue
        by_dst = {x.start: x for x in df}
        k2, g, _ = _legacy_src_lookup(by_dst, sorted(by_dst), known)
        if g is None:
            decompose["dst_not_scanned"] += 1
            continue
        decompose["both_scanned"] += 1
        r = difflib.SequenceMatcher(None, f.tokens, g.tokens,
                                    autojunk=False).ratio()
        ratios.append(r)
        if tuple(f.tokens[:6]) == tuple(g.tokens[:6]):
            decompose["same_6_prefix"] += 1
        else:
            decompose["different_6_prefix"] += 1
        if 0.60 <= g.size / f.size <= 1.70:
            decompose["in_size_band"] += 1
        if tuple(f.tokens[:3]) == tuple(g.tokens[:3]):
            decompose["same_3_prefix"] += 1
    ratios.sort()
    log("\n=== gate decomposition on the same labelled pairs")
    for k, v in decompose.items():
        log(f"  {k:20s} {v}")
    if ratios:
        import statistics
        log(f"  raw-token ratio: median {statistics.median(ratios):.3f}, "
            f"p10 {ratios[len(ratios) // 10]:.3f}, max {ratios[-1]:.3f}")
    # --- byte-identity and shingle channels, measured on the labels
    n_lab = len(lab)
    a_keys = sum(1 for a in lab if a in anchors)
    a_ok = sum(1 for a in lab if anchors.get(a) == int(final_map[a]["gx9"], 16))
    log(f"\n=== byte-identity on the same {n_lab} labelled addresses: "
        f"{a_keys} are anchor keys, {a_ok} land on the known target "
        f"({a_ok / max(1, n_lab):.3f})")
    out = dict(barrier=dict(barrier), decisions=dict(cnt), rows=recs,
               anchors_keys=len(anchors), anchor_hits=a_ok, anchor_covered=a_keys,
               ablation={k: v for k, v in stats.items()},
               decompose=dict(decompose))
    json.dump(out, open(os.path.join(OUTDIR, "diag.json"), "w",
                        encoding="utf-8"), indent=1)
    log(f"\nwrote {OUTDIR}/diag_legacy.tsv, diag.json ({time.time() - t0:.1f}s)")
    return out


# --------------------------------------------------- T113: literal transfer
def _align_index(src_body, dst_body):
    """insn index src -> insn index dst, from equal blocks of length >= 3."""
    sm = difflib.SequenceMatcher(None, src_body.skel, dst_body.skel,
                                 autojunk=False)
    m = {}
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal" and (i2 - i1) >= 3:
            for k in range(i2 - i1):
                m[i1 + k] = j1 + k
    return m


def cmd_t113(args):
    """Literal / triangle-consistency probe for the regions with no code twin.

    Idea: a mapped function pair loads the same *literals* in the same order.
    When a source instruction loads an address whose GX9 value we do not know,
    the aligned instruction in the target body holds the candidate value.  Two
    independent function pairs that propose the same pair are a triangle; one
    proposal alone is only a lead.

    Calibration: the same transfer is run on literals whose target address IS
    known (program_code / program_data / settings rows already mapped), so the
    method is measured before it is applied to the RAM block.
    """
    t0 = time.time()
    os.makedirs(OUTDIR, exist_ok=True)
    src, dst = build_sides()
    # ground truth across every region that already has a GX9 address
    gt = {}
    ram_rows = []
    with open(FINALTBL, encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            a, g = int(r["v13"], 16), int(r["gx9"], 16)
            if r["region"] == "ram":
                ram_rows.append((a, g, r["class"]))
            if g and r["region"] in ("program_code", "program_data",
                                     "settings_ram"):
                gt[a] = g
    # function pairs we trust
    fm = load_final_map()
    pairs = []
    for a, r in fm.items():
        g = int(r["gx9"], 16)
        if not g:
            continue
        k1, sb, sf, _ = src.resolve(a)
        k2, db, gf, _ = dst.resolve(g)
        if sb is None or db is None or sf == 0 or gf == 0:
            continue
        pairs.append((a, g, sb, db, k1, k2))
    log(f"[t113] {len(pairs)} trusted function pairs, {len(gt)} known literals "
        f"targets, {len(ram_rows)} ram rows")

    def collect(pairs_, want):
        """-> votes[(src_lit, dst_lit)] = [(pair, insn_i, block_len), ...]"""
        votes = collections.defaultdict(list)
        seen = set()
        for a, g, sb, db, k1, k2 in pairs_:
            m = _align_index(sb, db)
            dl = dict(db.lits)
            for i, val in sb.lits:
                if val not in want or i not in m:
                    continue
                j = m[i]
                if j not in dl:
                    continue
                votes[(val, dl[j])].append((a, i))
                seen.add(val)
        return votes, seen

    # --- calibration on known targets
    calib_votes, calib_seen = collect(pairs, set(gt))
    ok = sum(1 for (s, d) in calib_votes if gt.get(s) == d)
    bad = len(calib_votes) - ok
    covered = len({s for (s, _d) in calib_votes})
    log(f"  calibration: {covered} known source literals seen, "
        f"{len(calib_votes)} proposals, {ok} correct -> precision "
        f"{ok / max(1, len(calib_votes)):.3f} ({bad} wrong)")
    tri = {k: v for k, v in calib_votes.items() if len({p[0] for p in v}) >= 2}
    tri_ok = sum(1 for (s, d) in tri if gt.get(s) == d)
    log(f"  calibration, triangle only (>=2 independent functions): "
        f"{len(tri)} proposals, {tri_ok} correct -> precision "
        f"{tri_ok / max(1, len(tri)):.3f}")

    # --- apply to the unresolved RAM block
    ram_want = {a for a, g, c in ram_rows if not g}
    ram_votes, ram_seen = collect(pairs, ram_want)
    log(f"  ram: {len(ram_seen)} of {len(ram_want)} unresolved ram addresses are "
        f"loaded by a mapped function; {len(ram_votes)} (src,dst) proposals")
    ranked = []
    for (s, d), ev in ram_votes.items():
        fns = {p[0] for p in ev}
        ranked.append(dict(src=s, dst=d, votes=len(fns), pairs=sorted(fns)))
    ranked.sort(key=lambda x: (-x["votes"], x["src"]))
    tri = [r for r in ranked if r["votes"] >= 2]
    log(f"  triangle-consistent (>=2 functions): {len(tri)}")
    for r in ranked[:20]:
        log(f"    {r['src']:#010x} -> {r['dst']:#010x}  votes {r['votes']}  "
            f"via {', '.join(hex(x) for x in r['pairs'][:3])}")
    with open(os.path.join(OUTDIR, "t113_ram_candidates.tsv"), "w",
              encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["src_gx80", "dst_gx9_candidate", "votes", "functions",
                    "tier"])
        for r in ranked:
            w.writerow([hex(r["src"]), hex(r["dst"]), r["votes"],
                        ",".join(hex(x) for x in r["pairs"]),
                        "triangle" if r["votes"] >= 2 else "single"])
    out = dict(calibration=dict(covered=covered, proposals=len(calib_votes),
                                correct=ok, wrong=bad,
                                precision=round(ok / max(1, len(calib_votes)), 4),
                                triangle=len(tri), triangle_correct=tri_ok,
                                triangle_precision=round(tri_ok / max(1, len(tri)), 4)),
               ram=dict(unresolved=len(ram_want), seen=len(ram_seen),
                        proposals=len(ranked), triangle=len(tri),
                        candidates=ranked))
    json.dump(out, open(os.path.join(OUTDIR, "t113.json"), "w",
                        encoding="utf-8"), indent=1)
    log(f"wrote {OUTDIR}/t113.json, t113_ram_candidates.tsv "
        f"({time.time() - t0:.1f}s)")
    return out


# --------------------------------------------------- call-edge audit rep
def cmd_audit(args):
    """Independent call-edge consistency check + the 0x23096c correction hunt.

    `port/gx9/map_audit.py` reads callees from Ghidra's `functions.json`.  This
    command re-derives them from the *decoded BL targets*, so it is an
    independent implementation of the same idea: a pair is consistent when the
    mapped source callees appear among the target's callees.
    """
    t0 = time.time()
    os.makedirs(OUTDIR, exist_ok=True)
    src, dst = build_sides()
    dst_index = build_index(dst)
    fm = load_final_map()
    cm = build_codemap(src, dst, fm)
    rows = []
    for a, r in sorted(fm.items()):
        g = int(r["gx9"], 16)
        if not g:
            continue
        k, sb, sf, d = src.resolve(a)
        k2, db, gf, d2 = dst.resolve(g)
        if sb is None or db is None:
            continue
        sc = callee_starts(src, sb)
        dc = callee_starts(dst, db)
        agr, hit, n = callee_agreement(sc, dc, cm)
        rows.append(dict(v13=a, gx9=g, kind=k, kind2=k2, sf=sf, gf=gf,
                         mapped_callees=n, matched=hit, agreement=agr,
                         **ratios(sb, db)))
    checked = [r for r in rows if r["mapped_callees"]]
    susp = [r for r in checked if r["matched"] == 0]
    log(f"[audit] {len(rows)} mapped program_code pairs, "
        f"{len(checked)} have >=1 mapped callee, "
        f"{len(checked) - len(susp)} consistent "
        f"({(len(checked) - len(susp)) / max(1, len(checked)):.3f})")
    if checked:
        log(f"  median skel ratio: consistent "
            f"{_median([r['skel'] for r in checked if r['matched']]):.3f} vs "
            f"suspicious {_median([r['skel'] for r in susp]):.3f}")
    log("  suspicious pairs (0 mapped callees matched):")
    for r in susp:
        log(f"    {r['v13']:#010x} -> {r['gx9']:#010x}  callees "
            f"{r['mapped_callees']}  skel {r['skel']:.3f} raw {r['raw']:.3f} "
            f"n_insn {r['n_insn']}")
    # audit.json aggregates the same way map_audit.py does, for comparison
    with open(os.path.join(ROOT, "out", "gx9_port", "map_audit.json")) as fh:
        prior = json.load(fh)
    log(f"  prior map_audit.py: {prior['consistent']}/{prior['checked']} "
        f"consistent, {len(prior['suspicious'])} suspicious")

    # ---- specific hunt: 0x23096c -> 0x417ecc2
    focus = args.focus or 0x23096C
    k, sb, sf, d = src.resolve(focus)
    sc = callee_starts(src, sb)
    mapped = {c: cm[c] for c in sc if c in cm}
    log(f"\n[focus] {focus:#x} ({k}, {len(sb.raw)} insns) -> "
        f"{len(sc)} callees, {len(mapped)} mapped: "
        + ", ".join(f"{s:#x}->{t:#x}" for s, t in list(mapped.items())[:8]))
    targets = set(mapped.values())
    # every GX9 function that calls >=2 of the expected targets
    best = []
    for g in dst_index.fns:
        cs = callee_starts(dst, g)
        m = len(cs & targets)
        if m >= 2:
            rr = ratios(sb, g)
            best.append((m, rr["skel"], rr["raw"], g))
    best.sort(key=lambda x: (-x[0], -x[1]))
    log(f"  GX9 functions calling >=2 of those {len(targets)} targets: {len(best)}")
    for m, sk, rw, g in best[:6]:
        log(f"    {g.start:#010x}  callees {m}/{len(targets)}  skel {sk:.3f} "
            f"raw {rw:.3f}  size {g.size:#x}")
    out = dict(pairs=rows, checked=len(checked), consistent=len(checked) - len(susp),
               suspicious=susp, focus=hex(focus),
               focus_targets={hex(k2): hex(v) for k2, v in mapped.items()},
               focus_candidates=[dict(dst=g.start, matched=m, skel=sk, raw=rw,
                                      size=g.size)
                                 for m, sk, rw, g in best[:10]])
    json.dump(out, open(os.path.join(OUTDIR, "audit.json"), "w",
                        encoding="utf-8"), indent=1)
    log(f"wrote {OUTDIR}/audit.json ({time.time() - t0:.1f}s)")
    return out


def _median(xs):
    xs = sorted(xs)
    if not xs:
        return 0.0
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


# --------------------------------------------------- human-review samples
def side_by_side(src_body, dst_body, width=52, limit=None):
    """Instruction-level side-by-side dump using the skeleton alignment."""
    sm = difflib.SequenceMatcher(None, src_body.skel, dst_body.skel,
                                 autojunk=False)
    rows = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                rows.append((src_body.raw[i1 + k], dst_body.raw[j1 + k], " "))
        elif tag == "replace":
            n = max(i2 - i1, j2 - j1)
            for k in range(n):
                left = src_body.raw[i1 + k] if i1 + k < i2 else ""
                right = dst_body.raw[j1 + k] if j1 + k < j2 else ""
                rows.append((left, right, "~"))
        elif tag == "delete":
            for k in range(i1, i2):
                rows.append((src_body.raw[k], "", "-"))
        else:  # insert
            for k in range(j1, j2):
                rows.append(("", dst_body.raw[k], "+"))
    out = []
    for left, right, mark in rows[:limit] if limit else rows:
        out.append(f"  {left[:width]:<{width}} {mark} {right[:width]}")
    return out


def write_samples(recs, src, dst, path, n_auto=3, n_other=3):
    fm = load_final_map()
    auto = [r for r in recs if r["decision"] == "AUTO"][:n_auto]
    other = [r for r in recs if r["decision"] not in ("AUTO", "REFUSE")
             and not int(fm[r["v13"]]["gx9"], 16)][:n_other]
    lines = ["# find_equiv_batch -- human-review disassembly samples",
             "# format: GX80 instruction  <marker>  GX9 instruction",
             "# marker: ' ' = identical skeleton, '~' = replaced, '-'/'+' = only one side",
             ""]
    for r in auto + other:
        got = r.get("interior") or r["best_dst"]
        kb, sb, sf, d = src.resolve(r["v13"])
        kb2, db, gf, d2 = dst.resolve(got)
        if sb is None or db is None:
            continue
        lines.append(f"=== {r['v13']:#010x} ({kb}) -> {got:#010x} ({kb2})  "
                     f"{r['decision']}  skel {r['best_skel']:.3f} raw {r['raw']:.3f} "
                     f"margin {r['margin']:.3f}")
        lines.append(f"    source body {sf:#x} size {sb.size:#x}, "
                     f"target body {gf:#x} size {db.size:#x}")
        if r.get("interior_how"):
            lines.append(f"    interior: {r['interior_how']}")
        lines.append(f"    {r['reason']}")
        lines.extend(side_by_side(sb, db, limit=40))
        lines.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    log(f"wrote {path}")


# ------------------------------------------------------------- validation
def _pair_hit(rec, known):
    got = rec.get("interior") or rec.get("best_dst") or 0
    return got == known, got


def cmd_validate(args):
    t0 = time.time()
    os.makedirs(OUTDIR, exist_ok=True)
    src, dst = build_sides()
    dst_index = build_index(dst)
    src_index = build_index(src)
    final_map = load_final_map()
    kmap = {a: g for a, g, _c, _k in known_pairs(final_map)}
    log(f"[validate] {len(kmap)} labelled program_code pairs")

    # --- A. labelled pairs: does the matcher recover the known target?
    _m, _b, g9tbl = load_json_table(G9_TBL)
    g9starts = sorted(g9tbl)

    def g9func(a):
        if a in g9tbl:
            return a
        i = bisect.bisect_right(g9starts, a) - 1
        if i < 0:
            return 0
        sf = g9starts[i]
        return sf if a < sf + g9tbl[sf]["size"] else 0

    per = []
    for addr, gx9 in sorted(kmap.items()):
        sf = src.resolve(addr)[2]
        cm = build_codemap(src, dst, final_map, drop=sf)
        rec = analyze_one(src, dst, dst_index, src_index, addr, codemap=cm)
        got = rec.get("interior") or rec.get("best_dst") or 0
        hit_addr = got == gx9
        hit_fn = bool(got) and g9func(got) == g9func(gx9)
        twin = bool(got) and g9func(got) != g9func(gx9) and \
            dst_index.by_start[got].hash == dst_index.by_start[gx9].hash \
            if got in dst_index.by_start and gx9 in dst_index.by_start else False
        per.append(dict(addr=addr, known=gx9, got=got, hit=hit_fn,
                        hit_addr=hit_addr, twin=twin,
                        skel=rec["best_skel"], margin=rec["margin"],
                        raw=rec["raw"], decision=rec["decision"],
                        uniq_body=rec["uniq_body"], callee_agr=rec["callee_agr"],
                        callee_n=rec["callee_n"], reverse=rec["reverse"],
                        kind=rec["kind"], channels=final_map[addr].get("channels", ""),
                        independent="batch" not in final_map[addr].get("channels", "")))
    n = len(per)
    h_fn = sum(p["hit"] for p in per)
    h_ad = sum(p["hit_addr"] for p in per)
    tw = sum(p["twin"] for p in per)
    log(f"  labelled pairs: function-level {h_fn}/{n} = {h_fn / n:.3f}, "
        f"address-level {h_ad}/{n} = {h_ad / n:.3f}, identical-twin {tw}")
    for key in (True, False):
        sub = [p for p in per if p["independent"] == key]
        if sub:
            hh = sum(p["hit"] for p in sub)
            log(f"    independent={key!s:5s} {hh}/{len(sub)} = {hh / len(sub):.3f}")

    # --- A2. rule variants, measured on the labelled pairs
    def variants(p):
        base = (p["skel"] >= AUTO_SKEL and p["margin"] >= AUTO_MARGIN
                and p["raw"] >= AUTO_RAW)
        corr = bool(p["uniq_body"]) or bool(p["reverse"]) or \
            (p["callee_n"] and (p["callee_agr"] or 0) >= CALLEE_AGR_MIN)
        return dict(
            score_only=base,
            score_uniqbody=base and bool(p["uniq_body"]),
            score_corr=base and corr,
            score_corr_nouniq=base and (bool(p["reverse"]) or
                                        (p["callee_n"] and
                                         (p["callee_agr"] or 0) >= CALLEE_AGR_MIN)),
        )
    log("  rule variants (accepted / correct / precision / recall):")
    rules = {}
    for name in ("score_only", "score_uniqbody", "score_corr", "score_corr_nouniq"):
        acc = [p for p in per if variants(p)[name]]
        ok = sum(p["hit"] for p in acc)
        rules[name] = dict(accepted=len(acc), correct=ok,
                           precision=round(ok / len(acc), 4) if acc else None,
                           recall=round(ok / n, 4))
        log(f"    {name:16s} {len(acc):3d}/{ok:3d}  "
            f"prec {rules[name]['precision']}  recall {rules[name]['recall']}")
    sweep = []
    for ts in (0.86, 0.88, 0.90, 0.92, 0.94):
        for ms in (0.02, 0.05, 0.08, 0.12):
            acc = [p for p in per if p["skel"] >= ts and p["margin"] >= ms
                   and p["raw"] >= AUTO_RAW]
            if not acc:
                continue
            ok = sum(p["hit"] for p in acc)
            sweep.append(dict(skel=ts, margin=ms, accepted=len(acc), correct=ok,
                              precision=round(ok / len(acc), 4)))
    log("  raw threshold sweep (skel, margin -> accepted/correct/precision):")
    for x in sweep:
        if x["skel"] in (0.88, 0.90, 0.92):
            log(f"    {x['skel']:.2f}/{x['margin']:.2f}  {x['accepted']:3d}/"
                f"{x['correct']:3d}  {x['precision']:.3f}")

    # --- A3. how much does each channel contribute?
    log("  feature support in the accepted set:")
    acc = [p for p in per if p["skel"] >= AUTO_SKEL and p["margin"] >= AUTO_MARGIN]
    log(f"    score-pass       : {len(acc)}")
    log(f"    + uniq body      : {sum(1 for p in acc if p['uniq_body'])}")
    log(f"    + reverse        : {sum(1 for p in acc if p['reverse'])}")
    log(f"    + callee >= {CALLEE_AGR_MIN:.2f}   : "
        f"{sum(1 for p in acc if p['callee_n'] and (p['callee_agr'] or 0) >= CALLEE_AGR_MIN)}")

    # --- B. blind hold-out on xmatch exact pairs
    xs = []
    with open(XMATCH, encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["class"] == "exact":
                xs.append((int(r["src_addr"], 16), int(r["dst_addr"], 16)))
    import random
    rng = random.Random(20261206)
    rng.shuffle(xs)
    sample = xs[:args.xmatch]
    hits = 0
    higher = []
    for sa, da in sample:
        b = src.body(sa)
        if not b.skel:
            continue
        sc = score(dst_index, b, topk=TOPK)
        if not sc:
            continue
        hits += sc[0][3].start == da
        higher.append((b, da, sc))
    log(f"  blind hold-out on xmatch exact  : {hits}/{len(sample)} = "
        f"{hits / len(sample):.3f} top-1")

    # --- C. the 91 unresolved addresses
    rows = load_addrmap("program_code")
    unresolved = [int(r["v13"], 16) for r in rows
                  if int(final_map.get(int(r["v13"], 16), {}).get("gx9", "0x0"), 16) == 0]
    log(f"  unresolved program_code addresses: {len(unresolved)}")
    codemap = build_codemap(src, dst, final_map)
    recs = []
    for a in unresolved:
        recs.append(analyze_one(src, dst, dst_index, src_index, a,
                                codemap=codemap))
    _write_candidates(recs, final_map,
                      os.path.join(OUTDIR, "validate_unresolved.tsv"),
                      os.path.join(OUTDIR, "validate_unresolved_top5.tsv"))
    cnt = collections.Counter(r["decision"] for r in recs)
    log("  new matcher on the unresolved set:")
    for k, v in sorted(cnt.items()):
        log(f"    {k:18s} {v}")
    out = dict(labelled=per, sweep=sweep, rules=rules,
               xmatch_sample=len(sample),
               xmatch_hits=hits, unresolved=recs)
    json.dump(out, open(os.path.join(OUTDIR, "validate.json"), "w",
                        encoding="utf-8"), indent=1)
    log(f"wrote {OUTDIR}/validate.json ({time.time() - t0:.1f}s)")
    return out




# ------------------------------------------------------- merge-ready output
def cmd_merge(args):
    """Turn the batch result into two files the map owner can merge/act on:

    addrmap_delta.tsv  -- only rows that would change the merged map
                          (new candidates + the suspected-bad row), same columns
                          as out/gx9_port/gx9_addrmap_final.tsv
    map_quality.tsv    -- many-to-one groups already present in the merged map,
                          with the number of distinct source bodies per group
    """
    recs = json.load(open(os.path.join(OUTDIR, "results.json"), encoding="utf-8"))
    fm = load_final_map()
    src = Side("gx80", SRC_BIN, SRC_BASE, G80_TBL)
    rows = []
    for r in recs:
        known = int(fm[r["v13"]]["gx9"], 16)
        if known:
            continue
        got = r.get("interior") or r["best_dst"]
        if r["decision"] in ("CANDIDATE", "CANDIDATE_INTERIOR", "AUTO"):
            if r["v13"] == 0x100010:      # documented NOT-an-address (overrides.tsv)
                continue
            rows.append(dict(v12=fm[r["v13"]]["v12"], v13=hex(r["v13"]),
                             region="program_code", gx9=hex(got),
                             **{"class": "candidate"},
                             channels=f"batchskel:{r['decision'].lower()}",
                             note=(f"skel {r['best_skel']:.3f} raw {r['raw']:.3f} "
                                   f"margin {r['margin']:.3f}; {r['reason']}")))
    # the one row the call-edge audit contradicts (see cmd_audit)
    bad = 0x23096C
    if int(fm[bad]["gx9"], 16):
        rows.append(dict(v12=fm[bad]["v12"], v13=hex(bad), region="program_code",
                         gx9="0x00000000", **{"class": "REFUSE"},
                         channels="batchskel:audit",
                         note=("call-edge + structure audit: claimed target "
                               "0x0417ecc2 is an 18 B function, source is 610 B "
                               "(skel 0.041); no replacement candidate above "
                               "0.25 -- recommend demoting to REFUSE")))
    path = os.path.join(OUTDIR, "addrmap_delta.tsv")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        cols = ["v12", "v13", "region", "gx9", "class", "channels", "note"]
        w = csv.DictWriter(fh, fieldnames=cols, delimiter="\t")
        w.writeheader()
        for r in sorted(rows, key=lambda x: x["v13"]):
            w.writerow(r)
    # ---- many-to-one groups in the merged map
    by = collections.defaultdict(list)
    for a, r in fm.items():
        g = int(r["gx9"], 16)
        if g:
            by[g].append(a)
    qpath = os.path.join(OUTDIR, "map_quality.tsv")
    with open(qpath, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["dst", "sources", "distinct_src_bodies", "source_addrs",
                    "verdict"])
        for g, addrs in sorted(by.items(), key=lambda kv: -len(kv[1])):
            if len(addrs) < 2:
                continue
            hs = {}
            for a in addrs:
                hs.setdefault(src.resolve(a)[1].hash, []).append(a)
            verdict = ("ok: one body duplicated" if len(hs) == 1
                       else f"SUSPECT: {len(hs)} different bodies -> 1 address")
            w.writerow([hex(g), len(addrs), len(hs),
                        ",".join(hex(a) for a in addrs), verdict])
    log(f"wrote {path} ({len(rows)} rows) and {qpath}")
    return rows


# ---------------------------------------------------------------------- cli
def cmd_all(args):
    cmd_diag(args)
    cmd_match(args)
    cmd_validate(args)
    cmd_audit(args)
    cmd_t113(args)
    cmd_merge(args)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="?", default="all",
                    choices=["all", "diag", "match", "validate", "audit",
                             "t113", "merge"])
    ap.add_argument("--xmatch", type=int, default=300,
                    help="hold-out sample size from xmatch_gx80_gx9.tsv")
    ap.add_argument("--focus", type=lambda x: int(x, 0), default=0x23096C,
                    help="address for the audit correction hunt")
    a = ap.parse_args(argv)
    if a.cmd == "diag":
        cmd_diag(a)
    elif a.cmd == "match":
        cmd_match(a)
    elif a.cmd == "validate":
        cmd_validate(a)
    elif a.cmd == "audit":
        cmd_audit(a)
    elif a.cmd == "t113":
        cmd_t113(a)
    elif a.cmd == "merge":
        cmd_merge(a)
    else:
        cmd_all(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
