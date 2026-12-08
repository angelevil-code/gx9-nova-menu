#!/usr/bin/env python3
"""fastmatch -- batch GX80 -> GX9 function matching on the Ghidra function set.

Why this exists
---------------
`port/gx9/find_equivalents.py` looks up a handful of addresses one at a time and
re-runs `difflib` against every prefix-index bucket.  The upstream address list
has 261 `program_code` addresses, so the single-shot tool is both too slow and
impossible to *validate*.  This module keeps the same decision rule (token
similarity + margin over the runner-up) but makes it batchable and measurable.

Function universe
-----------------
Both sides come from Ghidra's function tables, **not** from the linear Thumb
sweep in `kit/mapgen.py`:

    out/ghidra/gx80/functions.json      21,216 functions, base 0x00020000
    out/ghidra/gx9_b3e8/functions.json  21,971 functions, base 0x03E80000

The linear sweep cuts data regions into Thumb "functions"; the old
`out/masked_anchors.json` (9,226 byte-identical *regions*) was mostly such
fragments -- only 428 of the 9,226 pairs (4.6%) have both endpoints in the
Ghidra tables.  Using the Ghidra tables on both sides keeps the candidate pool
and the ground truth honest.

Method
------
1. Every GX9 function body is decoded from `[addr, addr+size)` and normalised
   with `mapgen._norm` (immediates, branch targets and literal operands masked).
2. A **mnemonic unigram histogram** cosine keeps the top `TOP_N` (1200)
   candidates; those are re-ranked by a **mnemonic bigram** cosine, preferring
   candidates whose whole token stream is identical.  The best `TOP_K` (40) go
   to `difflib`.
3. `difflib.SequenceMatcher(None, a.tokens, b.tokens).ratio()`;
   `margin = best - second`.
4. Decision -- **never a guess**:
       high    ratio >= 0.90 and margin >= 0.20
       medium  ratio >= 0.82 and margin >= 0.12
       REFUSE  everything else
5. Source addresses (the addrmap's `v13` column) are resolved against the GX80
   Ghidra table: exact entry, or an interior reference matched through the
   containing function (the convention that recovered `fs_close`).  An address
   that is not inside any Ghidra function is REFUSEd, except when it sits exactly
   on a function-end boundary (gap 0/2), where a body is decoded up to the next
   Ghidra entry.

Validation
----------
`--validate N` samples N pairs from `out/ghidra/xmatch_gx80_gx9.tsv`
(`class == exact`, 5,937 pairs -- body+size identical after relocation), runs
the same matcher blind and reports recall / precision / medium-class error rate.
`--known` replays the nine SDK entry points confirmed by hand in
reports/gx9-mapping-status.md §3.5.

Output
------
`out/batch_map.tsv` with
    v12  v13  dst  ratio  margin  class  src_size  dst_size  evidence
keyed by v12 (sdk/gx80.h uses v12); `v13` is the address in the V1.3 plaintext
we hold.  REFUSE rows keep dst = 0x00000000 but still report the best
candidate's ratio/margin/address inside `evidence`, so a human can audit how
close the call was.

Base addresses (measured, see reports/gx9-mapping-status.md):
    GX80 V1.3 : 0x00020000
    GX9  V1.5 : 0x03E80000  (four published GX9 addresses locate uniquely at
                             offset addr-0x3E80000; boot literal 0x04327cb4
                             lands inside the 0x970000-byte image)

Usage
-----
  python kit/fastmatch.py --validate 300 --known --batch
  python kit/fastmatch.py --batch --cache /tmp/nova_fm_cache.pkl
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
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import mapgen as M  # noqa: E402

try:
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
except Exception as exc:  # pragma: no cover
    raise SystemExit("fastmatch needs capstone: pip install capstone") from exc

SRC_BIN = os.path.join(ROOT, "out", "gx80_dec", "03_program.bin")
DST_BIN = os.path.join(ROOT, "out", "gx9_dec", "03_program.bin")
SRC_BASE = 0x00020000
DST_BASE = 0x03E80000
G80_FUNCS = os.path.join(ROOT, "out", "ghidra", "gx80", "functions.json")
G9_FUNCS = os.path.join(ROOT, "out", "ghidra", "gx9_b3e8", "functions.json")
XMATCH = os.path.join(ROOT, "out", "ghidra", "xmatch_gx80_gx9.tsv")
ADDRMAP = os.path.join(ROOT, "repo", "developer", "tools", "port13", "addrmap_v12_v13.tsv")
OUT_TSV = os.path.join(ROOT, "out", "batch_map.tsv")

HIGH_RATIO, HIGH_MARGIN = 0.90, 0.20
MED_RATIO, MED_MARGIN = 0.82, 0.12
TOP_N = 1200          # unigram cosine short list
TOP_K = 40            # candidates that get a difflib comparison
GAP_TOL = 2           # address may sit on a function-end boundary and still count
SEED = 20261205       # deterministic validation sample

MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
MD.detail = False

# Nine SDK entry points confirmed by hand in reports/gx9-mapping-status.md §3.5.
KNOWN = [
    (0x317850, 0x4209A2C, "fs_open", ""),
    (0x31795C, 0x4209BEA, "fs_read", ""),
    (0x31799A, 0x4209C28, "fs_write", ""),
    (0x31794E, 0x4209BDC, "fs_close", "real entry after strict_close"),
    (0x325E8, 0x4079CE8, "sys_ticks", ""),
    (0x2CE18, 0x420A77C, "chg_pri", ""),
    (0x243CAE, 0x412C6DE, "indicator_set", ""),
    (0x2CC70, 0x3FC281E, "acre_tsk", "Ghidra entry is 0x3FC2820, 2 B later"),
    (0x2E680, 0x41FA040, "get_pri", ""),
]


# ------------------------------------------------------------------ decoding
def decode_tokens(data, base, start, size):
    """Normalised Thumb-2 tokens for exactly `[start, start+size)`."""
    end = start + size
    blob = memoryview(data)[start - base:end - base]
    toks = []
    off = 0
    while off < len(blob):
        progressed = False
        for insn in MD.disasm(blob[off:], start + off):
            if insn.address + insn.size > end:
                break
            toks.append(M._norm(insn))
            off = insn.address + insn.size - start
            progressed = True
        if not progressed:
            off += 2
    return tuple(toks)


def _hash(tokens):
    return hashlib.sha1("\n".join(tokens).encode()).hexdigest()


class FuncTable:
    """One Ghidra function table + on-demand body decoding."""

    def __init__(self, path, data, base):
        meta = json.load(open(path, encoding="utf-8"))
        self.data = data
        self.base = int(meta.get("base", hex(base)), 16)
        self.meta = {int(f["addr"], 16): f for f in meta["functions"]}
        self.starts = sorted(self.meta)
        self._cache = {}
        print(f"[table] {os.path.basename(os.path.dirname(path))}: "
              f"{len(self.meta)} functions, base {self.base:#x}")

    def __contains__(self, addr):
        return addr in self.meta

    def body(self, addr):
        f = self._cache.get(addr)
        if f is None:
            m = self.meta[addr]
            toks = decode_tokens(self.data, self.base, addr, m["size"])
            f = M.Func(addr, addr + m["size"], toks, _hash(toks), frozenset())
            self._cache[addr] = f
        return f

    def all_bodies(self):
        return [self.body(a) for a in self.starts]

    def at(self, addr):
        """Resolve an address to (function, info).

        info['kind'] is exact | containing | boundary | outside.  `boundary`
        means the address sits exactly on a function end (gap 0/2) and is treated
        as the start of an undetected function whose body runs to the next
        Ghidra entry (or 0x400 bytes).
        """
        if addr in self.meta:
            return self.body(addr), dict(kind="exact", delta=0, func_start=addr)
        i = bisect.bisect_right(self.starts, addr) - 1
        if i < 0:
            return None, dict(kind="outside", delta=0, func_start=0)
        s = self.starts[i]
        f = self.meta[s]
        end = s + f["size"]
        if addr < end:
            return self.body(s), dict(kind="containing", delta=addr - s, func_start=s)
        gap = addr - end
        if gap <= GAP_TOL:
            nxt = self.starts[i + 1] if i + 1 < len(self.starts) else None
            size = (nxt - addr) if nxt and 0 < nxt - addr <= 0x800 else 0x400
            toks = decode_tokens(self.data, self.base, addr, size)
            fn = M.Func(addr, addr + size, toks, _hash(toks), frozenset())
            return fn, dict(kind="boundary", delta=gap, func_start=addr)
        return None, dict(kind="outside", delta=gap, func_start=s)


# ------------------------------------------------------------------ dst index
def _mnemonics(f):
    return [t.split(" ", 1)[0] for t in f.tokens]


def _bigrams(mn):
    return collections.Counter(zip(mn, mn[1:]))


class DstIndex:
    """Unigram + bigram mnemonic vectors over every GX9 Ghidra function."""

    def __init__(self, fns):
        import numpy as np

        self.np = np
        self.fns = fns
        self.starts = [f.start for f in fns]
        self.sizes = np.array([f.size for f in fns], dtype=np.int64)
        self.mn = [_mnemonics(f) for f in fns]
        vocab = sorted({m for row in self.mn for m in row})
        self.vocab = {m: i for i, m in enumerate(vocab)}
        mat = np.zeros((len(fns), len(vocab)), dtype=np.float32)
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
        self.tok_hash = [f.body_hash for f in fns]
        print(f"[index] {len(fns)} GX9 functions, {len(vocab)} mnemonics")

    def prescreen(self, f, top_n=TOP_N, top_k=TOP_K):
        np = self.np
        ms = _mnemonics(f)
        vec = np.zeros(len(self.vocab), dtype=np.float32)
        for m, n in collections.Counter(ms).items():
            idx = self.vocab.get(m)
            if idx is not None:          # mnemonic seen only in the GX80 table
                vec[idx] = n
        nv = float(np.linalg.norm(vec))
        if not nv:
            return []
        cos = self.mat_n @ (vec / nv)
        order = np.lexsort((np.abs(self.sizes - f.size), -cos))
        order = order[: min(top_n, len(self.fns))]
        qb = _bigrams(ms)
        qbn = math.sqrt(sum(v * v for v in qb.values())) or 1.0
        qh = f.body_hash
        ranked = []
        for i in order.tolist():
            b = self.bg[i]
            dot = 0
            for k, v in qb.items():
                d = b.get(k)
                if d:
                    dot += v * d
            ranked.append((dot / (qbn * self.bg_norm[i]),
                           self.tok_hash[i] == qh,
                           -abs(int(self.sizes[i]) - f.size), i))
        ranked.sort(reverse=True)
        return [self.fns[x[3]] for x in ranked[:top_k]]


# -------------------------------------------------------------------- scoring
def classify(ratio, margin):
    if ratio >= HIGH_RATIO and margin >= HIGH_MARGIN:
        return "high"
    if ratio >= MED_RATIO and margin >= MED_MARGIN:
        return "medium"
    return "REFUSE"


def score(index, f):
    """Prescreen + difflib.  Returns a dict, never a guessed address."""
    cands = index.prescreen(f)
    if not cands:
        return dict(klass="REFUSE", best=None, best_r=0.0, second_r=0.0,
                    margin=0.0, second=None, n=0)
    scored = []
    for g in cands:
        r = difflib.SequenceMatcher(None, f.tokens, g.tokens, autojunk=False).ratio()
        scored.append((r, g))
    scored.sort(key=lambda x: -x[0])
    best_r, best = scored[0]
    second_r = scored[1][0] if len(scored) > 1 else 0.0
    margin = best_r - second_r
    return dict(klass=classify(best_r, margin), best=best, best_r=best_r,
                second_r=second_r, margin=margin, n=len(scored),
                second=scored[1][1] if len(scored) > 1 else None)


def describe(info):
    kind = info["kind"]
    if kind == "exact":
        return "Ghidra function start"
    if kind == "containing":
        return (f"interior +{info['delta']:#x} of Ghidra function "
                f"{info['func_start']:#x}; matched the containing function")
    if kind == "boundary":
        return (f"sits on the end boundary of Ghidra function {info['func_start']:#x}; "
                f"decoded forward to the next Ghidra entry")
    return (f"not inside a Ghidra function (gap {info['delta']:#x} after "
            f"{info['func_start']:#x})")


# ------------------------------------------------------------------ batch run
def load_addrmap():
    with open(ADDRMAP, encoding="utf-8") as fh:
        return [r for r in csv.DictReader(fh, delimiter="\t")
                if r.get("region") == "program_code"]


def run_batch(tab80, index, out_path):
    rows = load_addrmap()
    t0 = time.time()
    recs = []
    for r in rows:
        v12 = int(r["v12"], 16)
        v13 = int(r["v13"], 16) if r.get("v13") else 0
        rec = dict(v12=v12, v13=v13, dst=0, ratio=0.0, margin=0.0, klass="REFUSE",
                   src_size=0, dst_size=0, src_func=0, evidence="")
        if not v13:
            rec["evidence"] = "no v13 column"
            recs.append(rec)
            continue
        f, info = tab80.at(v13)
        if f is None:
            rec["evidence"] = f"{v13:#x}: {describe(info)}"
            recs.append(rec)
            continue
        s = score(index, f)
        rec.update(src_size=f.size, dst_size=s["best"].size, src_func=f.start,
                   ratio=s["best_r"], margin=s["margin"])
        if s["klass"] == "REFUSE":
            rec["evidence"] = (f"{describe(info)}; best {s['best'].start:#x} "
                               f"ratio {s['best_r']:.3f} margin {s['margin']:.3f} "
                               f"< {MED_RATIO:.2f}/{MED_MARGIN:.2f}")
        else:
            rec.update(dst=s["best"].start, klass=s["klass"])
            rec["evidence"] = (f"{describe(info)}; ratio {s['best_r']:.3f} "
                               f"margin {s['margin']:.3f} over "
                               f"{s['second'].start:#x} ({s['second_r']:.3f})")
        recs.append(rec)

    # Integrity: several upstream references may sit inside one GX80 function and
    # legitimately share one target.  Two *different* source functions claiming
    # one target cannot both be right, and the token evidence cannot say which
    # one is -- so the whole contest is refused rather than guessed.
    dst_sources = collections.defaultdict(set)
    for rec in recs:
        if rec["dst"]:
            dst_sources[rec["dst"]].add(rec["src_func"])
    shared = {d: s for d, s in dst_sources.items() if len(s) > 1}
    demoted = 0
    for rec in recs:
        if rec["dst"] in shared:
            rivals = sorted(shared[rec["dst"]] - {rec["src_func"]})
            rec["evidence"] += (
                f"; REFUSE: target {rec['dst']:#x} is also claimed by source "
                f"function(s) " + ", ".join(f"{x:#x}" for x in rivals)
                + f" ({len(shared[rec['dst']])} in total); ownership ambiguous")
            rec["klass"] = "REFUSE"
            rec["dst"] = 0
            demoted += 1

    with open(out_path, "w", encoding="utf-8", newline="") as fh:
        fh.write("v12\tv13\tdst\tratio\tmargin\tclass\tsrc_size\tdst_size\tevidence\n")
        for rec in recs:
            fh.write(f"{rec['v12']:#010x}\t{rec['v13']:#010x}\t{rec['dst']:#010x}\t"
                     f"{rec['ratio']:.3f}\t{rec['margin']:.3f}\t{rec['klass']}\t"
                     f"{rec['src_size']:#x}\t{rec['dst_size']:#x}\t{rec['evidence']}\n")
    counts = collections.Counter(rec["klass"] for rec in recs)
    print(f"[batch] {len(recs)} addresses in {time.time() - t0:.1f}s -> {out_path}")
    print(f"[batch] high {counts['high']}, medium {counts['medium']}, "
          f"REFUSE {counts['REFUSE']}")
    if shared:
        print(f"[batch] integrity: {demoted} pair(s) refused -- "
              f"{len(shared)} target(s) were claimed by different source functions")
    else:
        print("[batch] integrity: every GX9 target is claimed by exactly one "
              "GX80 source function")
    return counts


# ----------------------------------------------------------------- validation
def load_truth_pairs():
    pairs = []
    with open(XMATCH, encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r.get("class") == "exact":
                pairs.append((int(r["src_addr"], 16), int(r["dst_addr"], 16)))
    pairs.sort()
    return pairs


def validate(tab80, index, n, seed=SEED):
    pairs = load_truth_pairs()
    rnd = random.Random(seed)
    sample = rnd.sample(pairs, min(n, len(pairs)))
    g9_starts = set(index.starts)
    t0 = time.time()
    tally = collections.Counter()
    misses = []
    unavailable = 0
    for src, truth in sample:
        if src not in tab80 or truth not in g9_starts:
            unavailable += 1
            tally["unavailable"] += 1
            continue
        s = score(index, tab80.body(src))
        hit = s["best"] is not None and s["best"].start == truth
        tally[(s["klass"], hit)] += 1
        if not hit:
            misses.append((src, truth, s))
    print(f"[validate] {len(sample)} exact pairs from xmatch, seed {seed}, "
          f"{time.time() - t0:.1f}s")

    def cnt(klass, hit=None):
        if hit is None:
            return tally[(klass, True)] + tally[(klass, False)]
        return tally[(klass, hit)]

    n_ok = len(sample) - unavailable
    nonref = cnt("high") + cnt("medium")
    correct = cnt("high", True) + cnt("medium", True)
    print(f"[validate] usable pairs {n_ok} (unavailable {unavailable})")
    print(f"[validate] recovered  {correct}/{n_ok} = {correct / n_ok:.3f}  (recall)")
    print(f"[validate] precision  {correct}/{nonref} = "
          f"{correct / nonref if nonref else 0:.3f}")
    for klass in ("high", "medium"):
        tot = cnt(klass)
        ok = cnt(klass, True)
        print(f"[validate] {klass:6s} {ok}/{tot} correct "
              f"({ok / tot if tot else 0:.3f})")
    print(f"[validate] REFUSE {cnt('REFUSE')} (true pair was best candidate but "
          f"margin failed: {cnt('REFUSE', True)})")
    hp = cnt("high", True) / max(1, cnt("high"))
    print(f"[validate] high precision {hp:.3f} -> "
          f"{'PASS' if hp >= 0.95 else 'FAIL'}")
    return dict(sample=len(sample), usable=n_ok, unavailable=unavailable,
                recall=correct / n_ok if n_ok else 0.0,
                precision=correct / nonref if nonref else 0.0,
                high=cnt("high"), high_ok=cnt("high", True),
                medium=cnt("medium"), medium_ok=cnt("medium", True),
                refuse=cnt("REFUSE"), refuse_right=cnt("REFUSE", True),
                misses=misses)


def check_known(tab80, index):
    g9_starts = set(index.starts)
    ok = 0
    print("[known] hand-confirmed SDK entry points")
    for v13, exp, name, note in KNOWN:
        f, info = tab80.at(v13)
        if f is None:
            print(f"  {name:14s} {v13:#x}: unavailable ({describe(info)})")
            continue
        if exp not in g9_starts:
            print(f"  {name:14s} {v13:#x}: expected {exp:#x} is not a Ghidra entry")
            continue
        s = score(index, f)
        hit = s["best"] is not None and s["best"].start == exp
        ok += hit
        got = s["best"].start if s["best"] else 0
        print(f"  {name:14s} {v13:#x} -> {got:#x} (expected {exp:#x}) "
              f"{s['klass']:6s} ratio {s['best_r']:.3f} margin {s['margin']:.3f}"
              f"{'  OK' if hit else '  MISS'}{'  [' + note + ']' if note else ''}")
    print(f"[known] top-1 exact-address correct {ok}/{len(KNOWN)}")
    return ok


# ----------------------------------------------------------------- diagnostics
def interior_compare(tab80, index, min_delta=0x40):
    """Containing function vs a boundary re-cut, on the Ghidra universe."""
    out = []
    for r in load_addrmap():
        addr = int(r["v13"], 16) if r.get("v13") else 0
        if not addr or addr in tab80:
            continue
        f, info = tab80.at(addr)
        if f is None or info["kind"] != "containing":
            continue
        if info["delta"] <= min_delta:
            continue
        cut = M.Func(f.start, f.end, tuple(f.tokens), "cut", frozenset())
        # re-cut: decode from the address to the containing function's end
        toks = decode_tokens(tab80.data, tab80.base, addr, f.end - addr)
        cut = M.Func(addr, f.end, toks, _hash(toks), frozenset())
        out.append((addr, f.start, info["delta"], score(index, f), score(index, cut)))
    print(f"[interior] addresses with delta > {min_delta:#x}: {len(out)}")
    win = collections.Counter()
    classes = collections.Counter()
    rank = {"REFUSE": 0, "medium": 1, "high": 2}
    better = worse = 0
    for _, _, _, s1, s2 in out:
        if s1["best_r"] > s2["best_r"] + 1e-9:
            win["containing wins on ratio"] += 1
        elif s2["best_r"] > s1["best_r"] + 1e-9:
            win["cut wins on ratio"] += 1
        else:
            win["ratio tie"] += 1
        classes[(s1["klass"], s2["klass"])] += 1
        if rank[s1["klass"]] > rank[s2["klass"]]:
            better += 1
        elif rank[s1["klass"]] < rank[s2["klass"]]:
            worse += 1
    for k in sorted(win):
        print(f"[interior] {k}: {win[k]}")
    for (a, b), n in sorted(classes.items()):
        print(f"[interior] class containing={a:6s} cut={b:6s}: {n}")
    print(f"[interior] containing gives the better class {better} times, "
          f"worse {worse} times")
    return out


# ----------------------------------------------------------------------- main
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--validate", type=int, default=0, metavar="N",
                   help="hold-out test on N exact pairs from the Ghidra xmatch")
    p.add_argument("--batch", action="store_true", help="map the 261 program_code addresses")
    p.add_argument("--known", action="store_true", help="replay the 9 confirmed SDK entry points")
    p.add_argument("--interior-compare", action="store_true",
                   help="diagnostic: containing function vs re-cut on interior addresses")
    p.add_argument("--out", default=OUT_TSV)
    p.add_argument("--cache", default=None, help="pickle file for the decoded bodies")
    a = p.parse_args(argv)
    if not (a.batch or a.validate or a.known or a.interior_compare):
        p.print_help()
        return 2

    sd = open(SRC_BIN, "rb").read()
    dd = open(DST_BIN, "rb").read()
    t0 = time.time()
    if a.cache and os.path.exists(a.cache):
        with open(a.cache, "rb") as fh:
            bodies = pickle.load(fh)
        print(f"[cache] {len(bodies)} decoded GX9 bodies from {a.cache}")
    else:
        tab9 = FuncTable(G9_FUNCS, dd, DST_BASE)
        bodies = tab9.all_bodies()
        if a.cache:
            with open(a.cache, "wb") as fh:
                pickle.dump(bodies, fh)
            print(f"[cache] wrote {a.cache}")
    tab80 = FuncTable(G80_FUNCS, sd, SRC_BASE)
    print(f"[setup] tables + bodies in {time.time() - t0:.1f}s")
    index = DstIndex(bodies)

    if a.validate:
        validate(tab80, index, a.validate)
    if a.known:
        check_known(tab80, index)
    if a.interior_compare:
        interior_compare(tab80, index)
    if a.batch:
        run_batch(tab80, index, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
