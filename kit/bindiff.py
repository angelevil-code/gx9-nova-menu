#!/usr/bin/env python3
"""bindiff -- structure-aware function matching for two Lumix firmware images.

mapgen's first matcher compares normalised instruction *sequences*, which works
when the same compiler produced both images (GX80 v1.2 -> v1.3, GM1 -> GM5) but
fails across generations: NOVA's kernel/file entry points are recompiled, so
their byte streams differ even though the functions are the same.

This module adds three recompilation-tolerant signals and combines them:

  callees   the set of BL targets that are themselves function starts, mapped
            through the current mapping.  A recompiled function keeps calling
            the same helpers.
  literals  the multiset of 32-bit constants a function loads from its literal
            pool (image pointers excluded).  Mode flags, format masks and
            magic numbers survive recompilation; register allocation does not
            touch them.
  mnemes    the multiset of instruction mnemonics (no operands at all).

Matching is seeded by functions whose *relocation-masked bytes* are identical
in both images (mapgen's masked hash), then propagated: an unmatched function is
scored against same-size-band candidates and accepted only when it wins by a
margin.  Everything else stays REFUSE -- no guessing.
"""
from __future__ import annotations

import bisect
import collections
import hashlib
import math
import re
import sys

import mapgen as M


class Prof:
    __slots__ = ("start", "end", "size", "callees", "calls", "svcs", "literals", "mnemes", "strings", "body")

    def __init__(self, start, end, size):
        self.start = start
        self.end = end
        self.size = size
        self.callees = set()
        self.calls = set()
        self.svcs = collections.Counter()
        self.literals = collections.Counter()
        self.mnemes = collections.Counter()
        self.strings = frozenset()
        self.body = ""


def profile(data, base, fns):
    """One pass: fill callees / literals / mnemonics for every function."""
    starts = [f.start for f in fns]
    prof = {}
    for f in fns:
        prof[f.start] = Prof(f.start, f.end, f.size)
    start_set = set(starts)
    lo, hi = base, base + len(data)
    ldr_re = re.compile(r"\[pc, #(-?0x[0-9a-f]+|-?\d+)\]")

    for insn in M.iter_insns(data, base):
        idx = bisect.bisect_right(starts, insn.address) - 1
        if idx < 0:
            continue
        f = fns[idx]
        if not (f.start <= insn.address < f.end):
            continue
        p = prof[f.start]
        p.mnemes[insn.mnemonic] += 1
        m = insn.mnemonic
        if m == "svc":
            p.svcs[insn.op_str] += 1
        if m in ("bl", "blx") and insn.op_str.startswith("#"):
            try:
                tgt = int(insn.op_str[1:], 16)
            except ValueError:
                continue
            p.calls.add(tgt)
            if tgt in start_set:
                p.callees.add(tgt)
        elif m.startswith("ldr") and "[pc," in insn.op_str:
            mm = ldr_re.search(insn.op_str)
            if not mm:
                continue
            lit = (insn.address + 4 + int(mm.group(1), 0)) & ~3
            off = lit - base
            if 0 <= off <= len(data) - 4:
                val = int.from_bytes(data[off:off + 4], "little")
                if not (lo <= val < hi):          # skip pointers into the image
                    p.literals[val] += 1

    for f in fns:
        p = prof[f.start]
        p.strings = f.strings
        p.body = f.body_hash
    return prof


def masked_anchor(src_data, src_base, dst_data, dst_base, sf, df, min_size=8):
    """Functions whose bytes are identical once image addresses are masked."""
    def masked(data, base, f):
        blob = bytearray(data[f.start - base:f.end - base])
        for i in range(0, len(blob) - 3):
            v = int.from_bytes(blob[i:i + 4], "little")
            if base <= v < base + len(data):
                blob[i:i + 4] = b"\0\0\0\0"
        return hashlib.sha1(bytes(blob)).hexdigest()

    si, di = collections.defaultdict(list), collections.defaultdict(list)
    for f in sf:
        if f.size >= min_size:
            si[(masked(src_data, src_base, f), f.size)].append(f.start)
    for f in df:
        if f.size >= min_size:
            di[(masked(dst_data, dst_base, f), f.size)].append(f.start)
    anchors = {}
    for k in set(si) & set(di):
        if len(si[k]) == 1 and len(di[k]) == 1:
            anchors[si[k][0]] = di[k][0]
    return anchors


def _jaccard(a, b):
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


def _counter_sim(a, b):
    if not a and not b:
        return 0.0
    inter = sum((a & b).values())
    union = sum((a | b).values())
    return inter / union if union else 0.0


def match_svcs(src_prof, dst_prof):
    """Anchor functions that are syscall traps, matched by the ABI number.

    The `svc #imm` numbers are an ABI: GX80 and GX9 use the same uITRON-style
    syscall table (histograms of both images agree on 0xff/0xfc/0xdf/0xb7/...).
    A function whose whole body is "set up registers; svc #N" is therefore the
    same kernel trap in both images.
    """
    def index(prof):
        idx = collections.defaultdict(list)
        for p in prof.values():
            if len(p.svcs) == 1 and p.size >= 6:
                key = tuple(sorted(p.svcs.items()))
                idx[key].append(p)
        return idx
    si, di = index(src_prof), index(dst_prof)
    out = {}
    for key, cands in si.items():
        other = di.get(key, [])
        if len(cands) == 1 and len(other) == 1:
            a, b = cands[0], other[0]
            ratio = b.size / a.size if a.size else 0
            if 0.5 <= ratio <= 2.0:
                out[a.start] = b.start
    return out


def _lit_key(p, min_lits=1):
    """Order-independent key of the non-pointer literals a function loads."""
    if len(p.literals) < min_lits:
        return None
    items = sorted(p.literals.items())
    return hashlib.sha1(repr(items).encode()).hexdigest()


def match(src, dst, src_prof, dst_prof, anchors, threshold=0.55, margin=0.10, rounds=4):
    """Extend the anchor set using literal-pool + call-graph evidence.

    Candidates are pruned with a hash of the function's literal multiset (an
    order-independent, recompilation-tolerant fingerprint), then ranked by the
    calls it makes to already-mapped functions.
    """
    mapping = dict(anchors)
    evidence = {k: f"byte-identical function (masked hash), {src_prof[k].size} B" for k in anchors}
    used_dst = set(mapping.values())

    dst_by_lit = collections.defaultdict(list)
    for dp in dst_prof.values():
        k = _lit_key(dp)
        if k:
            dst_by_lit[k].append(dp)
    src_with_key = [sp for sp in src_prof.values() if _lit_key(sp)]
    print(f"seed anchors: {len(mapping)}   src with literal fingerprint: {len(src_with_key)}")

    for rnd in range(rounds):
        added = 0
        for sp in src_with_key:
            if sp.start in mapping or sp.size < 16:
                continue
            cands = dst_by_lit.get(_lit_key(sp), ())
            if not cands:
                continue
            mapped_callees = {mapping[c] for c in sp.callees if c in mapping}
            scored = []
            for dp in cands:
                if dp.start in used_dst:
                    continue
                ratio = dp.size / sp.size if sp.size else 0
                if not (0.6 <= ratio <= 1.7):
                    continue
                callee_sim = _jaccard(mapped_callees, dp.callees & used_dst) if mapped_callees else 0.0
                mne_sim = _counter_sim(sp.mnemes, dp.mnemes)
                size_sim = 1.0 - abs(sp.size - dp.size) / max(sp.size, dp.size)
                score = 0.5 * callee_sim + 0.3 * mne_sim + 0.2 * size_sim
                scored.append((score, dp.start, callee_sim, mne_sim, size_sim))
            if not scored:
                continue
            scored.sort(reverse=True)
            if scored[0][0] < threshold:
                continue
            if len(scored) > 1 and scored[0][0] - scored[1][0] < margin:
                continue
            score, d_start, cs, ms, ss = scored[0]
            mapping[sp.start] = d_start
            used_dst.add(d_start)
            evidence[sp.start] = (f"structural: same literal pool, callee {cs:.2f}, "
                                  f"mnemonics {ms:.2f}, size {sp.size}->{dst_prof[d_start].size}")
            added += 1
        print(f"round {rnd + 1}: +{added} (total {len(mapping)})")
        if added == 0:
            break
    return mapping, evidence


def _prefix(f, n=6):
    return tuple(f.tokens[:n]) if len(f.tokens) >= 4 else None


def match_tokens(sf, df, mapping, min_ratio=0.90, margin=0.04, max_cands=200):
    """Nearest-neighbour token-sequence matching, seeded by the prefix index.

    This is what recovers functions that were recompiled (same source, different
    instruction selection): their instruction sequence is nearly the same, so a
    high SequenceMatcher ratio with a *unique* best candidate is strong evidence.
    """
    import difflib
    by_prefix = collections.defaultdict(list)
    for g in df:
        k = _prefix(g)
        if k:
            by_prefix[k].append(g)
    out, ev = {}, {}
    used = set(mapping.values())
    for f in sf:
        if f.start in mapping:
            continue
        k = _prefix(f)
        if k is None:
            continue
        cands = by_prefix.get(k, [])
        if not cands:
            k4 = tuple(f.tokens[:4])
            cands = [g for g in df if len(g.tokens) >= 4 and tuple(g.tokens[:4]) == k4][:max_cands]
        if not cands or len(cands) > max_cands:
            continue
        scored = []
        for g in cands:
            if g.start in used:
                continue
            r = g.size / f.size if f.size else 0
            if not (0.6 <= r <= 1.7):
                continue
            scored.append((difflib.SequenceMatcher(None, f.tokens, g.tokens,
                                                   autojunk=False).ratio(), g))
        if not scored:
            continue
        scored.sort(key=lambda x: -x[0])
        best_r, best_g = scored[0]
        if best_r < min_ratio:
            continue
        if len(scored) > 1 and best_r - scored[1][0] < margin:
            continue
        out[f.start] = best_g.start
        used.add(best_g.start)
        ev[f.start] = f"token sequence {best_r:.2f} identical-prefix match, size {f.size}->{best_g.size}"
    return out, ev


def align_by_order(src_prof, dst_prof, mapping, min_score=0.45):
    """Align the functions that sit between two already-mapped anchors.

    Linkers keep a section's function order, so between anchor A and anchor B the
    source functions correspond, in order, to the target functions between A' and
    B'.  When the two runs have the same length the correspondence is 1:1 and is
    very strong evidence; when they differ we align them with a small dynamic
    program scored on size and mnemonic similarity.
    """
    sf = sorted(src_prof.values(), key=lambda p: p.start)
    df = sorted(dst_prof.values(), key=lambda p: p.start)
    s_pos = {p.start: i for i, p in enumerate(sf)}
    d_pos = {p.start: i for i, p in enumerate(df)}
    anchors = sorted((s_pos[s], d_pos[d], s, d) for s, d in mapping.items()
                     if s in s_pos and d in d_pos)
    out, ev = {}, {}
    for (i0, j0, s0, d0), (i1, j1, s1, d1) in zip(anchors, anchors[1:]):
        if i1 <= i0 + 1 or j1 <= j0 + 1:
            continue
        srun = sf[i0 + 1:i1]
        drun = df[j0 + 1:j1]
        if not srun or not drun:
            continue
        if len(srun) == len(drun):
            ok = True
            for a, b in zip(srun, drun):
                ratio = b.size / a.size if a.size else 0
                if not (0.6 <= ratio <= 1.7):
                    ok = False
                    break
                if _counter_sim(a.mnemes, b.mnemes) < min_score:
                    ok = False
                    break
            if ok:
                for a, b in zip(srun, drun):
                    if a.start in mapping:
                        continue
                    out[a.start] = b.start
                    ev[a.start] = (f"order-aligned 1:1 between anchors {s0:#x}->{d0:#x} and "
                                   f"{s1:#x}->{d1:#x} (size {a.size}->{b.size})")
        elif len(srun) <= 40 and len(drun) <= 60:
            # small DP alignment on size + mnemonic shape
            n, m = len(srun), len(drun)
            INF = 1e9
            dp = [[INF] * (m + 1) for _ in range(n + 1)]
            back = [[None] * (m + 1) for _ in range(n + 1)]
            dp[0][0] = 0.0
            for i in range(n + 1):
                for j in range(m + 1):
                    if dp[i][j] == INF:
                        continue
                    if i < n:
                        c = dp[i][j] + 1.0
                        if c < dp[i + 1][j]:
                            dp[i + 1][j], back[i + 1][j] = c, (i, j, "skipS")
                    if j < m:
                        c = dp[i][j] + 1.0
                        if c < dp[i][j + 1]:
                            dp[i][j + 1], back[i][j + 1] = c, (i, j, "skipD")
                    if i < n and j < m:
                        a, b = srun[i], drun[j]
                        r = b.size / a.size if a.size else 0
                        if 0.6 <= r <= 1.7:
                            sim = _counter_sim(a.mnemes, b.mnemes)
                            if sim >= min_score:
                                c = dp[i][j] + (1.0 - sim)
                                if c < dp[i + 1][j + 1]:
                                    dp[i + 1][j + 1], back[i + 1][j + 1] = c, (i, j, "pair")
            i, j = n, m
            pairs = []
            while (i, j) != (0, 0) and back[i][j]:
                pi, pj, act = back[i][j]
                if act == "pair":
                    pairs.append((srun[pi], drun[pj]))
                i, j = pi, pj
            for a, b in pairs:
                if a.start in mapping:
                    continue
                out[a.start] = b.start
                ev[a.start] = (f"order-aligned (DP) between anchors {s0:#x}->{d0:#x} and "
                               f"{s1:#x}->{d1:#x} (size {a.size}->{b.size}, "
                               f"mnemonics {_counter_sim(a.mnemes, b.mnemes):.2f})")
    return out, ev


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("src")
    p.add_argument("dst")
    p.add_argument("--src-base", type=lambda x: int(x, 0), required=True)
    p.add_argument("--dst-base", type=lambda x: int(x, 0), required=True)
    p.add_argument("--probe", help="comma separated source addresses to report on")
    a = p.parse_args(argv)

    sd, dd = open(a.src, "rb").read(), open(a.dst, "rb").read()
    sf, s1 = M.scan_functions(sd, a.src_base)
    df, d2 = M.scan_functions(dd, a.dst_base)
    print("scan:", s1, d2)
    sp = profile(sd, a.src_base, sf)
    dp = profile(dd, a.dst_base, df)
    anchors = masked_anchor(sd, a.src_base, dd, a.dst_base, sf, df)
    svc_anchors = match_svcs(sp, dp)
    print(f"svc-ABI anchors: {len(svc_anchors)} (overlap with byte anchors: {len(set(svc_anchors) & set(anchors))})")
    anchors.update(svc_anchors)
    mapping, ev = match(sf, df, sp, dp, anchors)
    tok_map, tok_ev = match_tokens(sf, df, mapping)
    print(f"token-sequence matches: +{len(tok_map)}")
    mapping.update(tok_map); ev.update(tok_ev)
    order_map, order_ev = align_by_order(sp, dp, mapping)
    before = len(mapping)
    for k, v in order_map.items():
        if k not in mapping and v not in set(mapping.values()):
            mapping[k] = v
            ev[k] = order_ev[k]
    print(f"order alignment: +{len(mapping) - before} (total {len(mapping)})")
    if a.probe:
        for tok in a.probe.split(","):
            ad = int(tok, 0)
            print(f"  probe {ad:#x} -> {mapping.get(ad, 0):#x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
