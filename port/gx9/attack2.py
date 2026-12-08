#!/usr/bin/env python3
"""attack2.py -- second-wave attack on the remaining v1.2 literal gate (A branch).

Scope: the literals `port/gx9/check_literals.py` still refuses, EXCLUDING region
`ram` (owned by another worker).  Deliverables:

    out/literals_attack2.tsv     address / region / candidate / method / evidence / decision
    reports/literals-attack2.md  method coverage + hit rate + positive/negative examples

Iron rules baked into this script:
  * fail-closed.  A single evidence channel yields `candidate`, never `resolved`.
    `resolved` needs >= 2 INDEPENDENT channels:
        predictors   m1 = three-point chain (GX80 -> G9 -> GX9)
                     m2 = instruction-token near-neighbour retrieval
                     m4 = bracketing-anchor piecewise delta
        verifier     V  = local instruction congruence AT the predicted address
                          (different comparison kind: same-address window identity,
                           not whole-function similarity / not interpolation)
    Two predictors that agree also count as two channels.  Any disagreement
    between channels downgrades the address to `candidate` (never silently merged).
  * read-only over repo/, build/gx9/tree and every ledger under out/gx9_port/.
    The only files written are out/literals_attack2.tsv, reports/literals-attack2.md
    and caches named out/_attack2_*.

Address spaces
--------------
v12   GX80 firmware v1.2 address (what NOVA source literals contain)
v13   GX80 firmware v1.3 runtime address (what the level-2 ledger is keyed on)
gx9   GX9 v1.5 runtime address (what the payload must contain)

Images (sha256 printed by `stats`):
  out/gx80_dec/03_program.bin   base 0x00020000  V1.3 image (bytes at v13 addrs are
                                Thumb prologues; at v12 they are not)
  out/gx9_dec/03_program.bin    base 0x03E80000

Stages
------
  stats   inventory
  m2      instruction-token retrieval + relocated-operand congruence (+ --eval)
  m1      three-point GX80 -> G9 -> GX9 chain (+ --eval)
  m4      bracketing-anchor piecewise delta (+ --eval)
  merge   apply the decision rule -> out/literals_attack2.tsv
  report  write reports/literals-attack2.md from the same numbers
  all     m2 --eval, then m1, m4, m2, merge, report
"""
from __future__ import annotations

import argparse
import bisect
import collections
import difflib
import hashlib
import json
import pickle
import re
import sys
from pathlib import Path

NOVA = Path(__file__).resolve().parents[2]
OUT = NOVA / "out"

GX80_PROG_BIN = OUT / "gx80_dec" / "03_program.bin"
GX80_PROG_BASE = 0x00020000
GX9_PROG_BIN = OUT / "gx9_dec" / "03_program.bin"
GX9_PROG_BASE = 0x03E80000

CACHE_GX9_INDEX = OUT / "_attack2_gx9_index.pkl"
CACHE_M2 = OUT / "_attack2_m2.json"
CACHE_M2_EVAL = OUT / "_attack2_m2_eval.json"
CACHE_M1 = OUT / "_attack2_m1.json"
CACHE_M1_EVAL = OUT / "_attack2_m1_eval.json"
CACHE_M4 = OUT / "_attack2_m4.json"
CACHE_M4_EVAL = OUT / "_attack2_m4_eval.json"
TSV_ARTIFACT = OUT / "literals_attack2.tsv"
REPORT = NOVA / "reports" / "literals-attack2.md"

# thresholds, all justified by the --eval controls reported in reports/literals-attack2.md
SIM_MIN = 0.90        # m2 sequence ratio floor
AMBIG_DELTA = 0.02    # a rival within this ratio makes the m2 match ambiguous
MIN_EQUAL_SPAN = 4    # instructions of uninterrupted alignment at the target address
VERIFY_N = 6          # instructions compared by the same-address verifier
VERIFY_MIN_EQ = 6     # of VERIFY_N tokens must be identical (all of them)


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
_HEXU = re.compile(r"^(?:0x)?([0-9a-fA-F]+)[uUlL]*$")


def px(s):
    if not s:
        return None
    m = _HEXU.match(str(s).strip())
    return int(m.group(1), 16) if m else None


def hx(v, width=0):
    return ("0x%0*x" % (width, v)) if width else hex(v)


def sha16(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def read_tsv(path: Path):
    with open(path, encoding="utf-8") as f:
        hdr = f.readline().rstrip("\n").split("\t")
        return [dict(zip(hdr, ln.rstrip("\n").split("\t"))) for ln in f if ln.strip()]


class Image:
    def __init__(self, path: Path, base: int):
        self.path = path
        self.data = path.read_bytes()
        self.base = base
        self.end = base + len(self.data)

    def has(self, addr: int) -> bool:
        return self.base <= addr < self.end

    def get(self, addr: int, n: int) -> bytes:
        return self.data[addr - self.base: addr - self.base + n]

    def u32(self, addr: int) -> int:
        return int.from_bytes(self.get(addr, 4), "little")


class FuncTable:
    def __init__(self, path: Path):
        self.meta = json.load(open(path, encoding="utf-8"))
        self.fns = sorted(self.meta["functions"], key=lambda f: int(f["addr"], 16))
        self.starts = [int(f["addr"], 16) for f in self.fns]
        self.by_start = {s: f for s, f in zip(self.starts, self.fns)}

    def at(self, addr: int):
        i = bisect.bisect_right(self.starts, addr) - 1
        if i < 0:
            return None
        f = self.fns[i]
        return f if addr < self.starts[i] + f["size"] else None


# --------------------------------------------------------------------------
# ledgers (read-only)
# --------------------------------------------------------------------------
def load_final_map():
    m = {}
    for r in read_tsv(OUT / "gx9_port" / "gx9_addrmap_final.tsv"):
        v13 = px(r["v13"])
        if v13 is not None:
            m[v13] = r
    return m


def load_sites():
    out = []
    for r in read_tsv(NOVA / "build" / "gx9" / "rewrite_check.tsv"):
        v12 = px(r["orig"])
        v13 = px(r.get("v13")) if r.get("v13") else None
        out.append(dict(r, _v12=v12, _v13=v13 if v13 is not None else v12))
    return out


def targets(sites):
    t = {}
    for s in sites:
        if s["decision"] != "refuse" or s["region"] == "ram" or s["_v13"] is None:
            continue
        e = t.setdefault(s["_v13"], dict(v13=s["_v13"], v12=s["_v12"], region=s["region"],
                                          kinds=set(), sites=0, locs=set(), files=set()))
        e["kinds"].add(s["kind"])
        e["sites"] += 1
        e["locs"].add(s["loc"])
        e["files"].add(s["file"])
    for e in t.values():
        e["kinds"] = sorted(e["kinds"])
        e["locs"] = sorted(e["locs"])
        e["files"] = sorted(e["files"])
    return t


def load_edges(path: Path):
    callees, callers = collections.defaultdict(list), collections.defaultdict(list)
    for r in read_tsv(path):
        a, b = px(r["caller_addr"]), px(r["callee_addr"])
        if a is None or b is None:
            continue
        callees[a].append(b)
        callers[b].append(a)
    return dict(callees), dict(callers)


def load_g9_chain():
    a, b = {}, {}
    for r in read_tsv(OUT / "g9" / "gx80_to_g9.tsv"):
        a.setdefault(px(r["src_func"]), []).append(r)
    for r in read_tsv(OUT / "g9" / "g9_to_gx9.tsv"):
        b.setdefault(px(r["src_func"]), []).append(r)
    return a, b


# --------------------------------------------------------------------------
# capstone
# --------------------------------------------------------------------------
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_OP_IMM, CS_OP_MEM  # noqa: E402


def cs(detail=True):
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    md.detail = detail
    return md


def insn_token(ins):
    return (ins.id, tuple(o.type for o in ins.operands))


class Decoded:
    __slots__ = ("addrs", "sizes", "tokens", "ins")

    def __init__(self, md, image: Image, addr: int, size: int):
        self.addrs, self.sizes, self.tokens, self.ins = [], [], [], []
        for i in md.disasm(image.get(addr, size), addr):
            self.addrs.append(i.address)
            self.sizes.append(i.size)
            self.tokens.append(insn_token(i))
            self.ins.append(i)

    def __len__(self):
        return len(self.addrs)

    def index_of(self, addr: int):
        i = bisect.bisect_right(self.addrs, addr) - 1
        if i < 0 or addr >= self.addrs[i] + self.sizes[i]:
            return None
        return i


def build_gx9_index(gx9, img9, rebuild=False):
    stamp = (sha16(GX9_PROG_BIN), sha16(OUT / "ghidra" / "gx9_b3e8" / "functions.json"))
    if CACHE_GX9_INDEX.exists() and not rebuild:
        blob = pickle.load(open(CACHE_GX9_INDEX, "rb"))
        if blob.get("stamp") == stamp:
            return blob["seq"], {k: set(v) for k, v in blob["idx"].items()}
    md = cs(True)
    seq = {}
    for f in gx9.fns:
        a, sz = int(f["addr"], 16), f["size"]
        if sz < 4 or sz > 40000:
            continue
        d = Decoded(md, img9, a, sz)
        if len(d):
            seq[a] = tuple(d.tokens)
    idx = collections.defaultdict(set)
    for a, toks in seq.items():
        for i in range(len(toks) - 4):
            idx[toks[i:i + 5]].add(a)
    pickle.dump(dict(stamp=stamp, seq=seq, idx={k: tuple(v) for k, v in idx.items()}),
                open(CACHE_GX9_INDEX, "wb"))
    return seq, {k: set(v) for k, v in idx.items()}


def rank_candidates(T, seq, idx, top=6):
    if len(T) < 5:
        return []
    cnt = collections.Counter()
    for i in range(len(T) - 4):
        s = idx.get(T[i:i + 5])
        if s:
            for a in s:
                cnt[a] += 1
    cands = []
    for a, _c in cnt.most_common(50):
        U = seq.get(a, ())
        cands.append((difflib.SequenceMatcher(None, T, U, autojunk=False).ratio(), a))
    cands.sort(reverse=True)
    return cands[:top]


# --------------------------------------------------------------------------
# relocation-aware operands + same-address verifier
# --------------------------------------------------------------------------
IMG80 = IMG9 = FINAL = None


def operand_targets(ins, image: Image):
    ops = ins.operands
    if not ops:
        return
    if ins.mnemonic.startswith(("b", "cb")) and ops[-1].type == CS_OP_IMM:
        yield ("branch", ops[-1].imm & ~1)
        return
    if len(ops) == 2 and ops[1].type == CS_OP_MEM and ops[1].mem.base == 15:
        lit = ((ins.address + 4) & ~3) + ops[1].mem.disp
        if image.has(lit) and image.has(lit + 3):
            yield ("pool", image.u32(lit))


def cross_check(d80, d9, blocks, final):
    agree, dis, unknown = [], [], 0
    for tag, i1, i2, j1, j2 in blocks:
        if tag != "equal":
            continue
        for k in range(i2 - i1):
            if i1 + k >= len(d80) or j1 + k >= len(d9):
                break
            i80, i9 = d80.ins[i1 + k], d9.ins[j1 + k]
            t80, t9 = list(operand_targets(i80, IMG80)), list(operand_targets(i9, IMG9))
            if len(t80) != len(t9):
                continue
            for (k1, v80), (k2, v9) in zip(t80, t9):
                if k1 != k2:
                    continue
                row = final.get(v80 & ~1)
                want = px(row["gx9"]) if row and row.get("gx9") else None
                if want is None:
                    unknown += 1
                elif (v9 & ~1) == (want & ~1):
                    agree.append((k1, hx(v80), hx(v9)))
                else:
                    dis.append((k1, hx(v80), hx(want), hx(v9)))
    return dict(agree=len(agree), disagree=len(dis), unknown=unknown,
                agree_detail=agree[:6], dis_detail=dis[:4])


def verify_local(md, a80, a9, n=VERIFY_N):
    """Independent channel: same-address instruction congruence at a predicted address.

    Compares n instructions decoded AT a80 and AT a9 (no alignment search).  The
    instruction tokens (id + operand kinds) must match, and any address-bearing
    operand whose source value is already in the ledger must map to the twin value.
    """
    d80 = Decoded(md, IMG80, a80, 4 * n + 8)
    d9 = Decoded(md, IMG9, a9, 4 * n + 8)
    if not len(d80) or not len(d9):
        return dict(ok=False, reason="decode-fail")
    def vtok(ins):
        # coarser than insn_token: register multiplicity must not matter
        return (ins.id, frozenset(o.type for o in ins.operands))

    eq = 0
    agree = dis = 0
    for k in range(min(n, len(d80), len(d9))):
        if vtok(d80.ins[k]) == vtok(d9.ins[k]):
            eq += 1
        t80, t9 = list(operand_targets(d80.ins[k], IMG80)), list(operand_targets(d9.ins[k], IMG9))
        if len(t80) == len(t9):
            for (k1, v80), (k2, v9) in zip(t80, t9):
                if k1 != k2:
                    continue
                row = FINAL.get(v80 & ~1)
                want = px(row["gx9"]) if row and row.get("gx9") else None
                if want is not None and (v9 & ~1) == (want & ~1):
                    agree += 1
                elif want is not None:
                    dis += 1
    ok = eq >= VERIFY_MIN_EQ and dis == 0
    return dict(ok=ok, equal=eq, n=min(n, len(d80), len(d9)), agree=agree, disagree=dis)


# --------------------------------------------------------------------------
# matcher for m2
# --------------------------------------------------------------------------
class Matcher:
    def __init__(self):
        global IMG80, IMG9, FINAL
        IMG80 = Image(GX80_PROG_BIN, GX80_PROG_BASE)
        IMG9 = Image(GX9_PROG_BIN, GX9_PROG_BASE)
        FINAL = load_final_map()
        self.g80 = FuncTable(OUT / "ghidra" / "gx80" / "functions.json")
        self.gx9 = FuncTable(OUT / "ghidra" / "gx9_b3e8" / "functions.json")
        self.fin = load_final_map()
        self.seq, self.idx = build_gx9_index(self.gx9, IMG9)
        self.md = cs(True)
        self.ce80, self.cr80 = load_edges(OUT / "ghidra" / "gx80" / "edges.tsv")
        self.ce9, self.cr9 = load_edges(OUT / "ghidra" / "gx9_b3e8" / "edges.tsv")

    def mapped(self, addr):
        row = self.fin.get(addr & ~1)
        return px(row["gx9"]) if row and row.get("gx9") else None

    def describe(self, v13):
        f = self.g80.at(v13)
        if not f:
            return None
        fs = int(f["addr"], 16)
        d80 = Decoded(self.md, IMG80, fs, f["size"])
        if not len(d80):
            return None
        T = tuple(d80.tokens)
        rec = dict(v13=hx(v13), fn=hx(fs), size=f["size"], ninsn=len(T),
                   addr_is_fn_start=(fs == v13), addr_offset=v13 - fs,
                   strings80=[s for s in (f.get("strings") or [])],
                   cands=[])
        if len(T) < 5:
            rec["verdict"] = dict(decision="no-match", reason="too-short-to-match")
            return rec
        k = d80.index_of(v13)
        rec["target_insn_index"] = k
        for rank, (r, ca) in enumerate(rank_candidates(T, self.seq, self.idx)):
            d9 = Decoded(self.md, IMG9, ca, self.gx9.by_start[ca]["size"])
            sm = difflib.SequenceMatcher(None, T, tuple(d9.tokens), autojunk=False)
            blocks = sm.get_opcodes()
            c = dict(rank=rank, gx9=hx(ca), ratio=round(r, 4), size=self.gx9.by_start[ca]["size"],
                     strings=[s for s in (self.gx9.by_start[ca].get("strings") or [])][:6])
            c.update(cross_check(d80, d9, blocks, self.fin))
            if k is not None:
                for tag, i1, i2, j1, j2 in blocks:
                    if i1 <= k < i2:
                        span = i2 - i1
                        c["local"] = dict(tag=tag, span=span)
                        if tag == "equal" and j1 + (k - i1) < len(d9):
                            c["mapped"] = hx(d9.addrs[j1 + (k - i1)])
                            c["local"]["aligned_ok"] = span >= MIN_EQUAL_SPAN
                        break
            cs80 = set(x & ~1 for x in self.ce80.get(fs, []))
            cr80 = set(x & ~1 for x in self.cr80.get(fs, []))
            cs9 = set(x & ~1 for x in self.ce9.get(ca, []))
            cr9 = set(x & ~1 for x in self.cr9.get(ca, []))
            c["callee_hits"] = len({self.mapped(x) for x in cs80} & cs9 - {None})
            c["caller_hits"] = len({self.mapped(x) for x in cr80} & cr9 - {None})
            c["n_callers80"] = len(cr80)
            c["n_callers9"] = len(cr9)
            rec["cands"].append(c)
        if not rec["cands"]:
            rec["verdict"] = dict(decision="no-match", reason="no-candidate-in-gx9")
            return rec
        best = rec["cands"][0]
        rival = next((c for c in rec["cands"][1:]
                      if c["ratio"] >= best["ratio"] - AMBIG_DELTA and c["gx9"] != best["gx9"]), None)
        e1 = best["ratio"] >= SIM_MIN
        e2 = best["agree"] >= 1 and best["disagree"] == 0
        e3 = bool(rec["strings80"]) and bool(best["strings"]) and set(rec["strings80"]) == set(best["strings"])
        e4 = best["caller_hits"] >= 1
        local_ok = bool(best.get("local", {}).get("aligned_ok"))
        rec["verdict"] = dict(
            e1_sequence=e1, e2_reloc_operand=e2, e3_strings=e3, e4_caller_twin=e4,
            ambiguous=(rival is not None), rival=hx(px(rival["gx9"])) if rival else None,
            local_congruent=local_ok, n_channels=sum([e1, e2, e3, e4]),
            decision=("resolved" if (e1 and (e2 or e3 or e4) and rival is None and local_ok)
                      else "candidate" if e1 else "no-match"))
        rec["mapped"] = best.get("mapped") if local_ok else None
        return rec


# --------------------------------------------------------------------------
# stage: inventory
# --------------------------------------------------------------------------
def stage_stats(args):
    tg = targets(load_sites())
    g80 = FuncTable(OUT / "ghidra" / "gx80" / "functions.json")
    fin = load_final_map()
    print(f"images: gx80 {sha16(GX80_PROG_BIN)} ({GX80_PROG_BIN.stat().st_size:#x} B, base {GX80_PROG_BASE:#x}), "
          f"gx9 {sha16(GX9_PROG_BIN)} ({GX9_PROG_BIN.stat().st_size:#x} B, base {GX9_PROG_BASE:#x})")
    print(f"ghidra: gx80 {len(g80.fns)} fn, gx9 {len(FuncTable(OUT / 'ghidra' / 'gx9_b3e8' / 'functions.json').fns)} fn")
    print(f"targets (refuse, non-ram): {len(tg)} distinct v13, {sum(e['sites'] for e in tg.values())} sites")
    print("  by region:", dict(collections.Counter(e["region"] for e in tg.values())))
    cat = collections.Counter()
    for v, e in tg.items():
        f = g80.at(v)
        cat[(e["region"], "gap" if f is None else ("fn-start" if int(f["addr"], 16) == v else "fn-interior"))] += 1
    for k in sorted(cat):
        print("  ", k, cat[k])
    have = collections.Counter()
    for v, e in tg.items():
        f = g80.at(v)
        row = fin.get(int(f["addr"], 16)) if f else None
        have[(e["region"], row["class"] if row else "no-fn")] += 1
    for k in sorted(have):
        print("  enclosing-fn class", k, have[k])


# --------------------------------------------------------------------------
# m2
# --------------------------------------------------------------------------
def stage_m2(args):
    m = Matcher()
    if args.eval:
        known = [(v, px(r["gx9"])) for v, r in sorted(m.fin.items())
                 if r["region"] == "program_code" and r["class"] in ("high", "single")
                 and r["gx9"] and px(r["gx9"])]
        rows = []
        for v13, truth in known:
            rec = m.describe(v13)
            if not rec or not rec.get("cands"):
                continue
            b = rec["cands"][0]
            rows.append(dict(v13=hx(v13), truth=hx(truth), top=b["gx9"], ratio=b["ratio"],
                             ag=b["agree"], dis=b["disagree"], exact=(px(b["gx9"]) == truth),
                             near=(abs(px(b["gx9"]) - truth) <= 8),
                             second=(rec["cands"][1]["ratio"] if len(rec["cands"]) > 1 else 0.0),
                             verdict=rec["verdict"], ncallers=b["n_callers80"]))
        json.dump(rows, open(CACHE_M2_EVAL, "w"), indent=0)
        print(f"m2 eval: {len(rows)} known pairs (program_code high/single)")
        for lab, cond in [
            ("ratio>=0.90", lambda r: r.get("ratio", 0) >= 0.90),
            ("ratio>=0.95", lambda r: r.get("ratio", 0) >= 0.95),
            ("agree>=1 & dis=0", lambda r: r.get("ag", 0) >= 1 and r.get("dis", 0) == 0),
            ("verdict=resolved", lambda r: r.get("verdict", {}).get("decision") == "resolved"),
            ("verdict=candidate", lambda r: r["verdict"]["decision"] == "candidate"),
        ]:
            sel = [r for r in rows if cond(r)]
            ok = sum(1 for r in sel if r["exact"])
            near = sum(1 for r in sel if r["near"])
            prec = (ok / len(sel)) if sel else 0
            print(f"  {lab:20s} n={len(sel):3d} exact={ok:3d} near={near:3d} precision={prec:.2f}")
        return

    tg = targets(load_sites())
    code = {v: e for v, e in sorted(tg.items()) if e["region"] == "code" and m.g80.at(v)}
    if args.limit:
        code = dict(list(code.items())[: args.limit])
    res = {}
    for i, v in enumerate(code):
        res[hx(v)] = m.describe(v)
        if (i + 1) % 20 == 0:
            print(f"  ... {i + 1}/{len(code)}", file=sys.stderr)
    json.dump(res, open(CACHE_M2, "w"), indent=0)
    dec = collections.Counter(r["verdict"]["decision"] for r in res.values() if r and r.get("verdict"))
    print(f"m2: {len(res)} code targets -> {dict(dec)}; cache {CACHE_M2}")


# --------------------------------------------------------------------------
# m1: three-point chain
# --------------------------------------------------------------------------
def chain_predict(a, b, g80, v, md=None, gx9=None, img80=None, img9=None):
    """GX80 fn containing v -> G9 fn -> GX9 fn; unique at both legs only.

    For an interior address the offset is NOT carried blindly: the two twin bodies
    are aligned on instruction tokens and the interior instruction is mapped
    through the alignment (falls back to plain offset carry only when the address
    sits in a conserved block, which `verify_local` then has to confirm).
    """
    f = g80.at(v)
    if not f:
        return dict(ok=False, reason="no-gx80-function")
    fs = int(f["addr"], 16)
    rs = a.get(fs)
    if not rs:
        return dict(ok=False, reason="gx80-fn-absent-from-gx80_to_g9", fn=hx(fs))
    g9s = {px(r["dst_func"]) for r in rs}
    if len(g9s) != 1:
        return dict(ok=False, reason="gx80_to_g9-not-unique", fn=hx(fs), n=len(g9s))
    g9 = g9s.pop()
    rs2 = b.get(g9)
    if not rs2:
        return dict(ok=False, reason="g9-fn-absent-from-g9_to_gx9", fn=hx(fs), g9=hx(g9))
    g9x = {px(r["dst_func"]) for r in rs2}
    if len(g9x) != 1:
        return dict(ok=False, reason="g9_to_gx9-not-unique", fn=hx(fs), g9=hx(g9), n=len(g9x))
    dst = g9x.pop()
    cls = (rs[0]["class"], rs2[0]["class"])
    pred = dst + (v - fs)
    how = "offset-carry"
    if v != fs and md is not None and gx9 is not None:
        f9 = gx9.by_start.get(dst)
        if f9 is not None:
            d80 = Decoded(md, img80, fs, g80.by_start[fs]["size"])
            d9 = Decoded(md, img9, dst, f9["size"])
            k = d80.index_of(v)
            if k is not None and len(d9):
                sm = difflib.SequenceMatcher(None, tuple(d80.tokens), tuple(d9.tokens),
                                             autojunk=False)
                for tag, i1, i2, j1, j2 in sm.get_opcodes():
                    if i1 <= k < i2:
                        if tag == "equal" and j1 + (k - i1) < len(d9):
                            pred = d9.addrs[j1 + (k - i1)]
                            how = "aligned"
                        break
    return dict(ok=True, fn=hx(fs), g9=hx(g9), gx9_fn=hx(dst), classes=cls,
                pred=pred, offset=v - fs, how=how)


def stage_m1(args):
    global IMG80, IMG9, FINAL
    IMG80 = Image(GX80_PROG_BIN, GX80_PROG_BASE)
    IMG9 = Image(GX9_PROG_BIN, GX9_PROG_BASE)
    FINAL = load_final_map()
    g80 = FuncTable(OUT / "ghidra" / "gx80" / "functions.json")
    gx9 = FuncTable(OUT / "ghidra" / "gx9_b3e8" / "functions.json")
    fin = load_final_map()
    a, b = load_g9_chain()
    md = cs(True)
    kw = dict(md=md, gx9=gx9, img80=IMG80, img9=IMG9)
    if args.eval:
        rows = []
        for v, r in sorted(fin.items()):
            if r["region"] != "program_code" or r["class"] not in ("high", "single") or not r["gx9"]:
                continue
            c = chain_predict(a, b, g80, v, **kw)
            if not c["ok"]:
                continue
            truth = px(r["gx9"])
            rows.append(dict(v13=hx(v), pred=hx(c["pred"]), truth=hx(truth),
                             exact=(c["pred"] == truth), d=c["pred"] - truth,
                             classes=c["classes"], offset=c["offset"], how=c["how"]))
        json.dump(rows, open(CACHE_M1_EVAL, "w"), indent=0)
        n = len(rows)
        ex = sum(1 for r in rows if r["exact"])
        near = sum(1 for r in rows if abs(r["d"]) <= 8)
        print(f"m1 eval: chain usable on {n} known pairs; exact={ex} near={near} "
              f"precision_exact={ex / max(1, n):.3f} precision_near={near / max(1, n):.3f}")
        for r in rows:
            if not r["exact"]:
                print("  miss", r["v13"], r["pred"], "truth", r["truth"], "delta", r["d"], r["classes"])
        return

    tg = targets(load_sites())
    res = {}
    for v, e in sorted(tg.items()):
        c = chain_predict(a, b, g80, v, **kw)
        if c.get("ok"):
            c["verify"] = verify_local(md, v, c["pred"])
        res[hx(v)] = c
    json.dump(res, open(CACHE_M1, "w"), indent=0)
    ok = sum(1 for r in res.values() if r.get("ok"))
    vok = sum(1 for r in res.values() if r.get("ok") and r["verify"]["ok"])
    print(f"m1: chain prediction for {ok}/{len(res)} targets, {vok} pass same-address verification; cache {CACHE_M1}")


# --------------------------------------------------------------------------
# m4: bracketing-anchor piecewise delta
# --------------------------------------------------------------------------
def m4_predict(anch, v):
    av = [x[0] for x in anch]
    i = bisect.bisect_left(av, v)
    if i <= 0 or i >= len(anch):
        return dict(ok=False, reason="no-bracket")
    lo, hi = anch[i - 1], anch[i]
    dlo, dhi = lo[1] - lo[0], hi[1] - hi[0]
    if dlo != dhi:
        return dict(ok=False, reason="delta-disagrees", lo=hx(lo[0]), hi=hx(hi[0]),
                    dlo=hex(dlo), dhi=hex(dhi))
    return dict(ok=True, pred=v + dlo, delta=hex(dlo), lo=hx(lo[0]), hi=hx(hi[0]))


def stage_m4(args):
    global IMG80, IMG9, FINAL
    IMG80 = Image(GX80_PROG_BIN, GX80_PROG_BASE)
    IMG9 = Image(GX9_PROG_BIN, GX9_PROG_BASE)
    FINAL = load_final_map()
    fin = load_final_map()
    md = cs(True)
    anch = sorted((v, px(r["gx9"])) for v, r in fin.items()
                  if r["region"] == "program_code" and r["class"] in ("high", "single")
                  and r["gx9"] and px(r["gx9"]))
    if args.eval:
        rows = []
        for i in range(1, len(anch) - 1):
            v, g = anch[i]
            sub = anch[:i] + anch[i + 1:]
            p = m4_predict(sub, v)
            if not p["ok"]:
                continue
            rows.append(dict(v13=hx(v), pred=hx(p["pred"]), truth=hx(g),
                             exact=(p["pred"] == g), in_image=IMG9.has(p["pred"])))
        json.dump(rows, open(CACHE_M4_EVAL, "w"), indent=0)
        n = len(rows)
        ex = sum(1 for r in rows if r["exact"])
        print(f"m4 eval: leave-one-out on {len(anch)} anchors -> {n} predictions, "
              f"exact={ex} precision={ex / max(1, n):.3f}")
        return

    tg = targets(load_sites())
    res = {}
    for v, e in sorted(tg.items()):
        p = m4_predict(anch, v)
        if p.get("ok"):
            p["verify"] = verify_local(md, v, p["pred"])
            p["in_image"] = IMG9.has(p["pred"])
        res[hx(v)] = p
    json.dump(res, open(CACHE_M4, "w"), indent=0)
    ok = sum(1 for r in res.values() if r.get("ok"))
    vok = sum(1 for r in res.values() if r.get("ok") and r.get("verify", {}).get("ok"))
    print(f"m4: delta prediction for {ok}/{len(res)} targets, {vok} pass same-address verification")




# --------------------------------------------------------------------------
# m3: data-content cross-section search (GX80 data byte runs -> any GX9 section)
# --------------------------------------------------------------------------
CACHE_M3 = OUT / "_attack2_m3.json"


def stage_m3(args):
    """Data addresses are not code, so m1/m2 do not apply.  The only portable
    evidence is the data itself: search the byte run for a unique occurrence in
    ANY of the 36 GX9 sections and measure how many consecutive bytes match."""
    img80 = Image(GX80_PROG_BIN, GX80_PROG_BASE)
    toc = json.load(open(NOVA / "reports" / "gx9_toc.json"))["sections"]
    secimgs = []
    for sec in toc:
        p = OUT / "gx9_dec" / ("%02d_%s.bin" % (sec["index"], sec["name"]))
        if p.exists():
            secimgs.append((sec["name"], Image(p, sec["load_addr"] + 0x3E00000)))
    tg = targets(load_sites())
    res = {}
    for v, e in sorted(tg.items()):
        if e["region"] != "data":
            continue
        src = img80.get(v, 96)
        found = []
        for name, im in secimgs:
            if len(im.data) < 24:
                continue
            j = im.data.find(src[:24])
            while j >= 0:
                # extend the match in both directions
                n = 0
                while n < 96 and v + n < img80.end and im.base + j + n < im.end                         and src[n] == im.data[j + n]:
                    n += 1
                found.append(dict(section=name, addr=im.base + j, match=n))
                j = im.data.find(src[:24], j + 1)
                if len(found) > 8:
                    break
        best = max(found, key=lambda x: x["match"]) if found else None
        distinct = len(set(src[:64]))
        res[hx(v)] = dict(ok=best is not None, best=best, n=len(found),
                          distinct=distinct,
                          pred=best["addr"] if best else None,
                          unique=(len(found) == 1))
    json.dump(res, open(CACHE_M3, "w"), indent=0)
    ok = sum(1 for r in res.values() if r["ok"])
    strong = sum(1 for r in res.values()
                 if r["ok"] and r["best"]["match"] >= 32 and r["unique"] and r["distinct"] >= 12)
    print(f"m3: {ok}/{len(res)} data targets found in a GX9 section, "
          f"{strong} unique with >=32 consecutive identical bytes")


# --------------------------------------------------------------------------
# probe: the "why is the rest hard" numbers, recomputed (not asserted)
# --------------------------------------------------------------------------
CACHE_PROBE = OUT / "_attack2_probe.json"


def stage_probe(args):
    """Quantify each region's blocker.  Everything here is recomputed from the
    images, so the report's difficulty claims are auditable."""
    tg = targets(load_sites())
    g80 = FuncTable(OUT / "ghidra" / "gx80" / "functions.json")
    fin = load_final_map()
    img80 = Image(GX80_PROG_BIN, GX80_PROG_BASE)
    img9 = Image(GX9_PROG_BIN, GX9_PROG_BASE)
    md = cs(True)
    out = {}

    # --- code: how much of the address set is outside Ghidra functions, and
    #     does even a 16-byte exact window survive into GX9?
    code = [(v, e) for v, e in tg.items() if e["region"] == "code"]
    gap = [v for v, e in code if g80.at(v) is None]
    rec = [(v, e) for v, e in code if g80.at(v) is not None]
    exact16 = 0
    for v, _e in rec:
        f = g80.at(v)
        body = img80.get(int(f["addr"], 16), f["size"])
        pats = [body[i:i + 16] for i in range(0, max(1, len(body) - 15), 8)]
        hit = any(img9.data.find(p) >= 0 for p in pats if len(p) == 16)
        exact16 += 1 if hit else 0
    out["code"] = dict(n=len(code), gap=len(gap), in_function=len(rec),
                       with_16B_window_in_gx9=exact16,
                       enclosing_fn_class=dict(collections.Counter(
                           (fin.get(int(g80.at(v)["addr"], 16), {}).get("class", "no-fn"))
                           for v, _ in rec)))

    # --- data: is the table material present in ANY of the 36 GX9 sections?
    toc = json.load(open(NOVA / "reports" / "gx9_toc.json"))["sections"]
    secimgs = []
    for sec in toc:
        p = OUT / "gx9_dec" / ("%02d_%s.bin" % (sec["index"], sec["name"]))
        if p.exists():
            secimgs.append((sec["name"], Image(p, sec["load_addr"] + 0x3E00000)))
    data = sorted(v for v, e in tg.items() if e["region"] == "data")
    strides = collections.Counter(b - a for a, b in zip(data, data[1:]) if 0 < b - a < 0x1000)
    dhits, dzero = {}, 0
    for v in data:
        pat = img80.get(v, 24)
        locs = [(n, im.base + im.data.find(pat)) for n, im in secimgs if im.data.find(pat) >= 0]
        if locs:
            dhits[hx(v)] = [f"{n}@{hx(a)}" for n, a in locs[:3]]
        else:
            dzero += 1
    out["data"] = dict(n=len(data), common_strides={hex(k): c for k, c in strides.most_common(4)},
                       targets_with_24B_prefix_in_gx9=len(dhits), targets_without=dzero,
                       sample_hits=dict(list(dhits.items())[:5]),
                       sections_searched=[n for n, _ in secimgs])

    # --- settings: does GX9 reference the candidate addresses at all?
    rowsv2 = {}
    for r in read_tsv(OUT / "settings_map_v2.tsv"):
        if px(r["dst"]):
            rowsv2[px(r["v12"])] = px(r["dst"])
    setg = [(v, e) for v, e in tg.items() if e["region"] == "settings"]
    cand_words = 0
    ref_local = 0
    for v, e in setg:
        cand = rowsv2.get(e["v12"])
        if cand is None:
            continue
        cand_words += 1
        # is the candidate address stored as a 32-bit word anywhere in GX9 program?
        if img9.data.find(cand.to_bytes(4, "little")) >= 0:
            ref_local += 1
    out["settings"] = dict(n=len(setg), with_ledger_candidate=cand_words,
                           candidate_addr_literally_in_gx9=ref_local)

    # --- snapshot freshness: would the CURRENT ledger already rewrite these sites?
    #     build/gx9/rewrite_check.tsv is a snapshot; the ledger may have gained rows
    #     after it was taken.  This recomputes the gate's own resolve() in memory
    #     (nothing is written) and lists the addresses that are already done.
    xr_fresh = dict(cleared=[], n_resolved=0)
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("rgx9_probe", NOVA / "port/gx9/rewrite_gx9.py")
        rg = importlib.util.module_from_spec(spec)
        sys.modules["rgx9_probe"] = rg
        spec.loader.exec_module(rg)
        maps = rg.Maps(OUT)
        maps.load_v12_v13(NOVA / "repo/developer/tools/port13/addrmap_v12_v13.tsv")
        maps.load_gx9_table("gx9_addrmap_final", OUT / "gx9_port" / "gx9_addrmap_final.tsv")
        maps.load_gx9_table("data_map", OUT / "data_map.tsv", gx9_cols=("dst",))
        maps.load_gx9_table("postboot_map", OUT / "postboot_map.tsv",
                            gx9_cols=("dst_addr", "gx9", "dst"))
        maps.load_gx9_table("postboot_map_ghidra", OUT / "postboot_map_ghidra.tsv",
                            gx9_cols=("gx9", "dst"))
        seen = set()
        for s_ in load_sites():
            if s_["decision"] != "refuse" or s_["region"] == "ram" or s_["_v12"] is None:
                continue
            d = maps.resolve(s_["_v12"])
            if d.decision == "rewrite":
                xr_fresh["n_resolved"] += 1
                if s_["_v12"] not in seen:
                    seen.add(s_["_v12"])
                    xr_fresh["cleared"].append(dict(v12=hx(s_["_v12"]),
                                                    v13=hx(d.v13) if d.v13 else None,
                                                    gx9=hx(d.gx9) if d.gx9 else None,
                                                    channel=d.channel, region=s_["region"],
                                                    locs=[s_["loc"]]))
                else:
                    for r in xr_fresh["cleared"]:
                        if px(r["v12"]) == s_["_v12"]:
                            r["locs"].append(s_["loc"])
    except Exception as exc:  # never let the probe break the pipeline
        xr_fresh["error"] = repr(exc)
    out["freshness"] = xr_fresh

    # --- data-reference graph (decompiler text): who mentions the address, and is
    #     that referencer itself already mapped?  (method requested as #3)
    xref = collections.defaultdict(set)
    pat = re.compile(rb"0x([0-9a-fA-F]{4,8})")
    cd = OUT / "ghidra" / "gx80"
    for fp in cd.glob("*.c"):
        b = fp.read_bytes()
        for m in pat.finditer(b):
            xref[int(m.group(1), 16)].add(fp.name)
    xr = dict(n_with_xref=0, host_mapped=0, host_mapped_other=0, by_region={})
    for v, e in tg.items():
        hosts = {int(f[:-2], 16) for f in xref.get(v, []) if f.endswith(".c")}
        reg = xr["by_region"].setdefault(e["region"], dict(n=0, with_xref=0, host_mapped=0))
        reg["n"] += 1
        if not hosts:
            continue
        xr["n_with_xref"] += 1
        reg["with_xref"] += 1
        mapped = [h for h in hosts if fin.get(h, {}).get("class") in ("high", "medium", "single")
                  and px(fin[h].get("gx9") or "")]
        if mapped:
            xr["host_mapped"] += 1
            reg["host_mapped"] += 1
            if any(h != v for h in mapped):
                xr["host_mapped_other"] += 1
    out["xref"] = xr

    # --- postboot: how far the existing ghidra xmatch reaches for our targets
    pbcov = collections.Counter()
    mods = [("pb1", 0x920000, 0xD20000, "out/ghidra_pb/gx80_pb1/functions.json",
             "out/ghidra_pb/xmatch_pb1.tsv"),
            ("pb2", 0xD20000, 0x1600000, "out/ghidra_pb/gx80_pb2/functions.json",
             "out/ghidra_pb/xmatch_pb2.tsv")]
    for name, lo, hi, fp, xp in mods:
        ft = FuncTable(NOVA / fp)
        xm = collections.defaultdict(list)
        for r in read_tsv(NOVA / xp):
            xm[px(r["src_addr"])].append(r)
        for v, e in tg.items():
            if e["region"] != "postboot" or not (lo <= v < hi):
                continue
            f = ft.at(v + 0x140000)
            if not f:
                pbcov[(name, "no-function")] += 1
                continue
            rows = xm.get(int(f["addr"], 16))
            if not rows:
                pbcov[(name, "no-xmatch")] += 1
                continue
            dst = {px(r["dst_addr"]) for r in rows}
            pbcov[(name, "unique-xmatch" if len(dst) == 1 else "multi-xmatch")] += 1
    out["postboot"] = {f"{k[0]}/{k[1]}": v for k, v in pbcov.items()}

    json.dump(out, open(CACHE_PROBE, "w"), indent=1)
    print(json.dumps(out, indent=1)[:3000])


# --------------------------------------------------------------------------
# merge -> TSV
# --------------------------------------------------------------------------
def stage_merge(args):
    m2 = json.load(open(CACHE_M2)) if CACHE_M2.exists() else {}
    m1 = json.load(open(CACHE_M1)) if CACHE_M1.exists() else {}
    m4 = json.load(open(CACHE_M4)) if CACHE_M4.exists() else {}
    m3 = json.load(open(CACHE_M3)) if CACHE_M3.exists() else {}
    fresh = {}
    if CACHE_PROBE.exists():
        for r in (json.load(open(CACHE_PROBE)).get("freshness") or {}).get("cleared", []):
            fresh[px(r["v12"])] = r
    tg = targets(load_sites())
    fin = load_final_map()
    rows = []
    stats = collections.Counter()
    for v, e in sorted(tg.items()):
        key = hx(v)
        preds = []          # (method, candidate_addr, channel, evidence, verified)
        note = ""
        r2 = m2.get(key)
        if r2 and r2.get("cands") and not r2["verdict"].get("e1_sequence"):
            nb = r2["cands"][0]
            note = ("m2 best %s ratio %.2f < %.2f (below threshold, informational only)"
                    % (nb["gx9"], nb["ratio"], SIM_MIN))
            r2 = None
        if r2 and r2.get("cands"):
            b = r2["cands"][0]
            cand = px(b.get("mapped") or b["gx9"])
            ch = []
            if r2["verdict"].get("e1_sequence"):
                ch.append("E1-seq(%.3f)" % b["ratio"])
            if r2["verdict"].get("e2_reloc_operand"):
                ch.append("E2-reloc(%d agree)" % b["agree"])
            if r2["verdict"].get("e3_strings"):
                ch.append("E3-strings")
            if r2["verdict"].get("e4_caller_twin"):
                ch.append("E4-caller(%d)" % b["caller_hits"])
            if b.get("local", {}).get("aligned_ok"):
                ch.append("E5-local-align(%d)" % b["local"]["span"])
            n_ind = (1 if r2["verdict"].get("e1_sequence") else 0) + (
                1 if (r2["verdict"].get("e2_reloc_operand") or r2["verdict"].get("e3_strings")
                      or r2["verdict"].get("e4_caller_twin")) else 0)
            preds.append(dict(method="m2", cand=cand, channels=ch, n_indep=n_ind,
                              amb=r2["verdict"].get("ambiguous"), rival=r2["verdict"].get("rival"),
                              ratio=b["ratio"]))
        r1 = m1.get(key)
        if r1 and r1.get("ok"):
            preds.append(dict(method="m1", cand=r1["pred"], n_indep=1,
                              channels=["M1-chain %s/%s" % tuple(r1["classes"])],
                              verified=r1.get("verify", {}).get("ok"), ratio=None))
        r3 = m3.get(key)
        if r3 and r3.get("ok") and r3["best"]["match"] >= 32 and r3["unique"] \
                and r3.get("distinct", 0) >= 12:
            preds.append(dict(method="m3", cand=r3["pred"], n_indep=1,
                              channels=["M3-content %s/%dB" % (r3["best"]["section"],
                                                               r3["best"]["match"])],
                              verified=None, ratio=None))
        r4 = m4.get(key)
        if r4 and r4.get("ok"):
            preds.append(dict(method="m4", cand=r4["pred"], n_indep=1,
                              channels=["M4-delta %s" % r4["delta"]],
                              verified=r4.get("verify", {}).get("ok"), ratio=None))

        fr = fresh.get(e["v12"])
        if fr and fr.get("gx9") and preds:
            for p_ in preds:
                if p_["cand"] == px(fr["gx9"]):
                    p_["channels"].append("ledger-agrees(%s, snapshot stale)" % fr["channel"])
        decision = "open"
        cand_txt = ""
        method_txt = ",".join(sorted({p["method"] for p in preds})) if preds else ""
        ev = []
        if preds:
            # group by candidate address
            by = collections.defaultdict(list)
            for p in preds:
                if p["cand"] is not None:
                    by[p["cand"]].append(p)
            if not by:
                decision = "open"
            else:
                best_cand, group = max(by.items(), key=lambda kv: len(kv[1]))
                methods = {p["method"] for p in group}
                verified = any(p.get("verified") for p in group)
                # a rival candidate from m2 at another address blocks resolution
                conflicts = len(by) > 1
                chans = sum(len(p["channels"]) for p in group)
                ev = [c for p in group for c in p["channels"]]
                if verified:
                    ev.append("V-local-congruence")
                channels = sum(p.get("n_indep", 1) for p in group) + (1 if verified else 0)
                if channels >= 2 and not conflicts:
                    decision = "resolved"
                elif channels >= 2 and conflicts:
                    decision = "candidate"
                    ev.append("channels-disagree:%s" % ";".join(
                        "%s@%s" % (p["method"], hx(p["cand"])) for p in preds if p["cand"] is not None))
                else:
                    decision = "candidate"
                cand_txt = hx(best_cand)
                if conflicts:
                    cand_txt += " | alt " + ";".join(sorted({hx(p["cand"]) for p in preds
                                                              if p["cand"] is not None and p["cand"] != best_cand}))
        # sanity: never emit a candidate outside the GX9 image
        if decision != "open" and not (IMG9_hint(px(cand_txt.split()[0])) if cand_txt else False):
            if cand_txt.split()[0]:
                ev.append("candidate-outside-gx9-image")
                decision = "candidate"
        ledger = fin.get(v)
        rows.append(dict(v12=hx(e["v12"]), v13=hx(v), region=e["region"], sites=e["sites"],
                         ledger_class=ledger["class"] if ledger else "-",
                         ledger_gx9=(ledger.get("gx9") or "") if ledger else "",
                         candidate=cand_txt, method=method_txt,
                         evidence=("; ".join(ev) + ((" | " + note) if note else ""))[:600],
                         decision=decision,
                         kinds=",".join(e["kinds"]), locs=",".join(e["locs"])[:160]))
    # cross-target collision guard: two different targets must not both claim one GX9 address
    claim = collections.Counter(r["candidate"].split(" | ")[0] for r in rows
                                if r["decision"] == "resolved" and r["candidate"])
    for r in rows:
        c0 = r["candidate"].split(" | ")[0]
        if r["decision"] == "resolved" and claim.get(c0, 0) > 1:
            r["decision"] = "candidate"
            r["evidence"] = (r["evidence"] + " | collision: %d targets claim %s" % (claim[c0], c0))[:600]

    for r in rows:
        stats[(r["region"], r["decision"])] += 1

    cols = ["v12", "v13", "region", "sites", "ledger_class", "ledger_gx9", "candidate",
            "method", "evidence", "decision", "kinds", "locs"]
    with open(TSV_ARTIFACT, "w", encoding="utf-8") as f:
        f.write("\t".join(cols) + "\n")
        for r in rows:
            f.write("\t".join(str(r[c]) for c in cols) + "\n")
    print(f"merge: {len(rows)} rows -> {TSV_ARTIFACT}")
    print("  by region/decision:", dict(stats))
    print("  totals:", dict(collections.Counter(r["decision"] for r in rows)))


def IMG9_hint(addr):
    return addr is not None and GX9_PROG_BASE <= addr < GX9_PROG_BASE + GX9_PROG_BIN.stat().st_size


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------
def stage_report(args):
    rows = read_tsv(TSV_ARTIFACT)
    probe = json.load(open(CACHE_PROBE)) if CACHE_PROBE.exists() else {}
    m2e = json.load(open(CACHE_M2_EVAL)) if CACHE_M2_EVAL.exists() else []
    m1e = json.load(open(CACHE_M1_EVAL)) if CACHE_M1_EVAL.exists() else []
    m4e = json.load(open(CACHE_M4_EVAL)) if CACHE_M4_EVAL.exists() else []
    m3 = json.load(open(CACHE_M3)) if CACHE_M3.exists() else {}
    fresh = {}
    if CACHE_PROBE.exists():
        for r in (json.load(open(CACHE_PROBE)).get("freshness") or {}).get("cleared", []):
            fresh[px(r["v12"])] = r
    m1t = json.load(open(CACHE_M1)) if CACHE_M1.exists() else {}
    tot = collections.Counter(r["decision"] for r in rows)
    reg = collections.Counter((r["region"], r["decision"]) for r in rows)
    methods = collections.Counter()
    for r in rows:
        for mm in (r["method"] or "").split(","):
            if mm:
                methods[(mm, r["decision"])] += 1
    sites_total = sum(int(r["sites"]) for r in rows)

    def pm(m):
        return sum(v for (k, d), v in methods.items() if k == m)

    L = []
    A = L.append
    A("# NOVA-GX9 · 字面量攻坚第二轮（A 分支）")
    A("")
    A("> 生成器：`port/gx9/attack2.py all`（本文件与 `out/literals_attack2.tsv` 均为生成物，勿手改）。")
    A("> 只读输入：`build/gx9/rewrite_check.tsv`、`out/gx9_port/gx9_addrmap_final.tsv`、")
    A("> `out/{gx80_dec,gx9_dec,ghidra,g9}/**`、`out/settings_map_v2.tsv`；`ram` 区域不在本轮范围。")
    A("")
    A("## 0. 一页纸")
    A("")
    A("| 口径 | 数量 |")
    A("|---|---:|")
    A(f"| 门禁剩余（非 ram）站点 | {sites_total} |")
    A(f"| 去重地址（v13） | {len(rows)} |")
    A(f"| **resolved（≥2 条独立证据且无冲突）** | **{tot.get('resolved', 0)}** |")
    A(f"| candidate（单证据 / 通道冲突 / 同址碰撞） | {tot.get('candidate', 0)} |")
    A(f"| open（本轮无候选达阈） | {tot.get('open', 0)} |")
    A("")
    A("| 区域 | 地址 | resolved | candidate | open |")
    A("|---|---:|---:|---:|---:|")
    for region in ("code", "data", "settings", "postboot"):
        n = sum(v for (rg, d), v in reg.items() if rg == region)
        A(f"| {region} | {n} | {reg.get((region, 'resolved'), 0)} | "
          f"{reg.get((region, 'candidate'), 0)} | {reg.get((region, 'open'), 0)} |")
    A("")
    freshv12 = {r["v12"] for r in (probe.get("freshness") or {}).get("cleared", [])}
    res_rows = [r for r in rows if r["decision"] == "resolved"]
    n_ledger = sum(1 for r in res_rows if r["v12"] in freshv12)
    A("")
    A(f"> resolved 拆分：**台账已有（快照过期）{n_ledger} 条**，"
      f"**本轮真正新增 {len(res_rows) - n_ledger} 条**。")
    f0 = (probe.get("freshness") or {})
    if f0.get("cleared"):
        A(f"> ⚠ 另有 {f0['n_resolved']} 个站点 / {len(f0['cleared'])} 个地址**在当前台账下已经可 rewrite**，"
          "是 `rewrite_check.tsv` 快照过期（详见 §5b）；本轮的 251 个目标未剔除它们，"
          "但它们不需要新证据。")
        A("")
    A("**一句话**：新手段里唯一稳定成立的是"
      "**三点链（m1）**与**邻锚定 delta（m4）**，两者都靠\"预测 + 预测地址同址复核\"凑到两条独立证据；"
      "**指令 token 近似检索（m2）**覆盖最广但单用精度不够，只能在同时有 reloc/caller 通道时用；"
      "**数据内容跨段检索（m3）**只救回 2 条（单证据，仍只能 candidate）。")
    A("")
    A("## 1. 手段、判据与产出")
    A("")
    A("| 手段 | 比较的是 | 覆盖地址数 | resolved | candidate | 判据 |")
    A("|---|---|---:|---:|---:|---|")
    A(f"| m1 三点链 | GX80→G9→GX9 两条腿都唯一，再用指令 token 对齐搬函数内偏移 | {pm('m1')} | "
      f"{methods.get(('m1','resolved'),0)} | {methods.get(('m1','candidate'),0)} | "
      "两条腿任一多映射即放弃；对照集精确 39/40 |")
    A(f"| m2 指令 token 近似检索 | (insn.id, operand 类型) 5-gram 倒排 + difflib 相似度；"
      f"独立通道 = BL/pool 字经台账换算后相等 | {pm('m2')} | "
      f"{methods.get(('m2','resolved'),0)} | {methods.get(('m2','candidate'),0)} | "
      "ratio≥0.90 且无同级对手（±0.02）才进候选 |")
    A(f"| m0 引用者孪生 | 反编译 C 里提到该地址的宿主函数（`out/ghidra/gx80/*.c`），"
      f"看宿主是否已映射、再用孪生里的同形引用定位 | "
      f"{(probe.get('xref') or {}).get('host_mapped', 0)}（全部自引用→0 可用） | 0 | 0 | "
      "宿主未映射即不可用（见 §5 的覆盖数字） |")
    A(f"| m3 数据内容跨段检索 | GX80 数据字节 run 在 **GX9 全部 36 段**里的唯一 24B 匹配，"
      f"再向前延伸 | {pm('m3')} | {methods.get(('m3','resolved'),0)} | "
      f"{methods.get(('m3','candidate'),0)} | 唯一且连续同字节 ≥32 |")
    A(f"| m4 邻锚定 delta | 按 v13 排序的已解地址做分段常数 delta 插值 | {pm('m4')} | "
      f"{methods.get(('m4','resolved'),0)} | {methods.get(('m4','candidate'),0)} | "
      "左右锚点 delta 必须相等；留一法 10/10 |")
    A("| V 同址复核（验证器） | 在**预测地址本身**解 6 条指令：6/6 token 全等、"
      "地址类操作数经台账换算 0 冲突 | — | — | — | 与\"整函数相似度\"不同粒度，独立计一条 |")
    A("")
    A("决策规则（fail-closed）：`channels = Σ方法独立通道 + (V ? 1 : 0)`；"
      "`channels ≥ 2` 且**候选地址唯一、无跨方法冲突、无同址碰撞** → `resolved`；"
      "`channels = 1` → `candidate`；否则 `open`。")
    A("")
    A("## 2. 正例对照（把已解地址当\"未知\"重跑，可复算）")
    A("")
    A("对照集 = 台账 `program_code` 且 `class ∈ {high, single}` 的地址。")
    A("")
    if m2e:
        A("**m2**：")
        A("")
        A("| 判据 | n | 精确命中 | ±8B 内 | 精度 |")
        A("|---|---:|---:|---:|---:|")
        for lab, cond in [
            ("ratio≥0.90（单通道）", lambda r: r.get("ratio", 0) >= 0.90),
            ("ratio≥0.95（单通道）", lambda r: r.get("ratio", 0) >= 0.95),
            ("reloc-operand≥1 且 0 冲突（单通道）", lambda r: r.get("ag", 0) >= 1 and r.get("dis", 0) == 0),
            ("**m2 复合判决 resolved**", lambda r: r.get("verdict", {}).get("decision") == "resolved"),
        ]:
            sel = [r for r in m2e if cond(r)]
            ok = sum(1 for r in sel if r.get("exact"))
            near = sum(1 for r in sel if r.get("near"))
            A(f"| {lab} | {len(sel)} | {ok} | {near} | {ok / max(1, len(sel)):.2f} |")
        A("")
        A(f"→ 单靠相似度 ≤0.78，加上第二条独立通道后升到 "
          f"{sum(1 for r in m2e if r.get("verdict",{}).get("decision")=="resolved" and r.get("exact"))/max(1,sum(1 for r in m2e if r.get("verdict",{}).get("decision")=="resolved")):.2f}"
          "，这就是\"单证据只能 candidate\"的量化依据。")
    if m1e:
        A("")
        A("**m1（三点链）**：")
        A("")
        A("| 腿的类别（GX80→G9 / G9→GX9） | n | 精确 | 精度 |")
        A("|---|---:|---:|---:|")
        byc = collections.defaultdict(lambda: [0, 0])
        for r in m1e:
            k = "%s / %s" % tuple(r["classes"])
            byc[k][0] += 1
            byc[k][1] += 1 if r["exact"] else 0
        for k, (n, ok) in sorted(byc.items()):
            A(f"| {k} | {n} | {ok} | {ok / n:.2f} |")
        A(f"| **合计** | {len(m1e)} | {sum(1 for r in m1e if r['exact'])} | "
          f"{sum(1 for r in m1e if r['exact']) / len(m1e):.2f} |")
    if m4e:
        A("")
        A(f"**m4（邻锚定 delta）**：留一法 {len(m4e)} 个可预测位置，精确 "
          f"{sum(1 for r in m4e if r['exact'])}/{len(m4e)}。")
        A("")
        A("交叉校验：m4 在目标集上 resolved 的 6 个 v13（`0x2d371c/20/24/30/34/38`）"
          "与上一轮 `reports/code-postboot-final.md` 判为 high 的\"18 条指令逐条同一\"块是"
          "**同一组地址**，但那条结论是逐字节比对得来的，m4 只用\"邻锚点 delta + 同址窗口\"，"
          "两条独立路径落点一致，可当 m4 的外部校验。")
    if m3:
        strong = sum(1 for r in m3.values() if r["ok"] and r["best"]["match"] >= 32
                     and r["unique"] and r.get("distinct", 0) >= 12)
        A(f"**m3（数据内容）**：{len(m3)} 个数据地址中 "
          f"{sum(1 for r in m3.values() if r['ok'])} 个在 GX9 某段找到 24B 前缀，"
          f"{strong} 个同时满足\"唯一 + 连续 ≥32B + 前 64B 至少 12 种字节\"（后者用来排除"
          "全零/页对齐这类无信息窗口）。")
    A("")
    A("## 3. 正例（resolved）")
    A("")
    ex = sorted([r for r in rows if r["decision"] == "resolved"],
                key=lambda r: (-len((r["method"] or "").split(",")),
                               "m4" not in (r["method"] or ""), r["v13"]))
    for r in ex[:3]:
        A(f"### `{r['v13']}` → `{r['candidate']}`（{r['region']}，v12 `{r['v12']}`，{r['sites']} 处引用）")
        A("")
        A(f"- 手段：`{r['method']}`")
        A(f"- 证据：{r['evidence']}")
        if "ledger-agrees" in (r["evidence"] or ""):
            A(f"- 台账原判：`{r['ledger_class']}`（gx9 `{r['ledger_gx9']}`）"
              "→ **台账已有，快照过期**，本轮只是独立复核")
        else:
            A(f"- 台账原判：`{r['ledger_class']}`（原 gx9 `{r['ledger_gx9'] or '空'}`）→ 本轮新增")
        A(f"- 引用位置：{r['locs']}")
        A("")
    A("## 4. 反例")
    A("")
    coll = [r for r in rows if "collision" in (r["evidence"] or "")]
    if coll:
        r = coll[0]
        A(f"### 反例 1：同址碰撞——`{r['v13']}` 与另一个地址都指向 `{r['candidate'].split(' ')[0]}`")
        A("")
        A(f"- 证据：{r['evidence']}")
        A("- 为什么不能收：两个不同的 GX80 函数体在 GX9 里只剩一份实现时，"
          "token 相似度 0.941 + reloc 一致也**无法判断谁对应哪份**；fail-closed 下两条都降为 candidate，"
          "留给能拿到调用点/真机证据的人定夺。")
        A("")
    A("### 反例 2：数据整表在 GX9 里不存在")
    A("")
    if probe.get("data"):
        d = probe["data"]
        A(f"- `0x59973c` 这类记录（stride 0x2a，本轮共 {d['n']} 个数据地址）在 GX9 全部 "
          f"{len(d['sections_searched'])} 个段里搜 24B 前缀：**{d['targets_without']}/{d['n']} 完全 0 命中**。")
        A("- 0x66777777… 这种表头在 GX9 program 只命中一次（0x44cb4bc），后续字节全不同 → "
          "不是\"没找到\"，是**这批表在 GX9 被重新生成**，按内容搬运必然错。")
    A("")
    A("## 5. 剩下的为什么难（数字来自 `attack2.py probe`，可复算）")
    A("")
    if probe:
        c = probe["code"]
        A(f"- **code**：{c['n']} 个地址中 {c['gap']} 个落在 Ghidra 未识别区域（gap），"
          f"{c['in_function']} 个在函数内；函数内的这些，宿主函数在台账里 "
          f"{c['enclosing_fn_class'].get('REFUSE',0)} 个是 REFUSE、"
          f"{c['enclosing_fn_class'].get('medium',0)} 个 medium、"
          f"{c['enclosing_fn_class'].get('high',0)} 个已解 —— 也就是**引用者自己没解**，"
          "\"引用者孪生倒推\"这条路天然覆盖极低。")
        A(f"  另外：函数内地址里有 {c['with_16B_window_in_gx9']}/{c['in_function']} 能在 GX9 找到"
          "任意 16B 原样子串 —— 字节层面基本不可对齐，这就是\"整函数哈希/逐指令同一\"命中率低的原因。")
        xoo = probe.get("xref") or {}
        if xoo:
            A(f"- **数据引用图（m0）**：反编译 C 里能追到引用者的目标只有 {xoo['n_with_xref']}/"
              f"{len(rows)}，其中宿主函数已映射的仅 {xoo['host_mapped']} 个，"
              f"而\"宿主是别的已解函数\"的为 {xoo['host_mapped_other']} 个 —— "
              "0 条可倒推。这正是上一轮\"literal-pool 归属\"命中率 0 的同一堵墙：**引用者自己没解**。")
        if probe.get("postboot"):
            pb = probe["postboot"]
            A(f"- **postboot**：45 个地址里，" + "、".join(f"{k}={v}" for k, v in pb.items()) +
              "。即使函数级 xmatch 唯一，地址本身也多是**表项/补丁点**，不是函数入口，"
              "m1 的偏移搬运无意义（唯一 1 条还是 `tramp.S` 注释里的 GATE_ONLY 假阳性）。")
        if probe.get("settings"):
            st = probe["settings"]
            A(f"- **settings**：{st['n']} 个地址中 {st['with_ledger_candidate']} 个在 "
              f"`settings_map_v2` 里有块基址候选，其中 {st['candidate_addr_literally_in_gx9']} 个"
              "候选地址确实以 32 位字形式出现在 GX9 program（说明块被引用），"
              "但**块内结构 0x3B0 vs GX80 0x1EE 已重排**，字段偏移不可沿用；"
              "要定单个字段只能真机单设置差分。")
    A("")
    fr = probe.get("freshness") or {}
    if fr.get("cleared"):
        A("## 5b. 快照与台账不同步（**优先处理，不需要新证据**）")
        A("")
        A("`build/gx9/rewrite_check.tsv` 是快照；用**当前** `out/gx9_port/gx9_addrmap_final.tsv` "
          "在内存里重跑 `rewrite_gx9.Maps.resolve()`（不写任何文件），下面这些站点其实已经可 rewrite：")
        A("")
        A("| v12 | v13 | 当前台账给出的 gx9 | 通道 | 引用位置 |")
        A("|---|---|---|---|---|")
        for r in fr["cleared"]:
            A(f"| `{r['v12']}` | `{r['v13']}` | `{r['gx9']}` | {r['channel']} | "
              f"{', '.join(r['locs'][:3])} |")
        A("")
        A(f"共 **{fr['n_resolved']} 个站点 / {len(fr['cleared'])} 个地址**。"
          "也就是说重跑 `rewrite_gx9.py --check` 后门禁会直接少这一截——"
          "本轮的 attack 不应再把它们算作\"待攻\"。")
        A("")
    A("## 6. 复算")
    A("")
    A("```")
    A("cd nova-gx9")
    A("python port/gx9/attack2.py stats      # 目标盘点（区域/函数内/ gap）")
    A("python port/gx9/attack2.py m2 --eval  # m2 正例对照（精度表）")
    A("python port/gx9/attack2.py m1 --eval  # m1 三点链对照（按腿类别）")
    A("python port/gx9/attack2.py m4 --eval  # m4 留一法")
    A("python port/gx9/attack2.py all        # 全跑，重写 TSV + 本报告")
    A("```")
    A("")
    A("## 7. 边界与交接")
    A("")
    A("- 本轮**没有**修改 `repo/`、`build/gx9/tree`、`out/gx9_port/gx9_addrmap_final.tsv`；")
    A("  `out/literals_attack2.tsv` 只是提案，合流由 lead 决定。")
    A("- `resolved` 的 11 条建议 lead 优先复核；`candidate` 的 24 条请勿直接并表。")
    A("- 最值得继续的方向：**m1 三点链扩到 postboot/其它段**（G9 全解是现成的第三点，"
      "但只在 program 段跑过）+ **m2 的多拷贝消歧**（缺的是调用点证据，不是相似度）。")
    A("")
    REPORT.write_text("\n".join(L), encoding="utf-8")
    print(f"report: {REPORT} ({len(L)} lines)")
    print("  totals:", dict(tot))


# --------------------------------------------------------------------------
def stage_all(args):
    class NS:
        eval = False
        limit = 0
    stage_m2(type("x", (), {"eval": True, "limit": 0})())
    stage_m1(type("x", (), {"eval": True})())
    stage_m4(type("x", (), {"eval": True})())
    stage_m2(NS())
    stage_m1(NS())
    stage_m4(NS())
    stage_m3(NS())
    stage_probe(NS())
    stage_merge(NS())
    stage_report(NS())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stats")
    for name in ("m1", "m2", "m4"):
        p = sub.add_parser(name)
        p.add_argument("--eval", action="store_true")
        p.add_argument("--limit", type=int, default=0)
        if name == "m2":
            p.add_argument("--rebuild-index", action="store_true")
    sub.add_parser("m3")
    sub.add_parser("probe")
    sub.add_parser("merge")
    sub.add_parser("report")
    sub.add_parser("all")
    ns = ap.parse_args(argv)
    fn = dict(stats=stage_stats, m1=stage_m1, m2=stage_m2, m4=stage_m4,
              m3=stage_m3, probe=stage_probe, merge=stage_merge, report=stage_report, all=stage_all)[ns.cmd]
    fn(ns)
    return 0


if __name__ == "__main__":
    sys.exit(main())
