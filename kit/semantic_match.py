#!/usr/bin/env python3
"""semantic_match -- match GX80 V1.3 functions to GX9 V1.5 by *decompiled C*.

Why this module exists
----------------------
`kit/mapgen.py` (linear Thumb sweep) and `kit/fastmatch.py` (Ghidra function set,
instruction tokens) both match *machine code*.  The 184 `program_code` addresses
that were still unresolved in `out/gx9_port/gx9_addrmap_union.tsv` are exactly
the functions whose machine code was recompiled for GX9: register allocation,
inlining and literal placement differ, so byte/token matching is blind on them
(reports/gx9-mapping-status.md §3).  The C that Ghidra reconstructs, however, is
much more stable: control flow, field offsets, RTOS error codes and the callee
graph survive a recompile even when the instruction stream does not.

This module therefore builds a *semantic fingerprint* from the decompiled C and
matches fingerprints instead of bytes.

Fingerprint channels
--------------------
  struct   statement / branch / loop / call counts, locals, args, return type,
           body size
  imm      multiset of immediate constants (0xffffffee style RTOS error codes,
           bitmasks, struct field offsets).  Constants that resolve to a *code
           address* in the same image are dropped: they are relocation noise,
           not semantics.
  callee   set of callees, normalised through the known GX80<->GX9 map so that
           "A calls {x,y}" can be compared with "B calls {x',y'}"
  str      string-literal set
  tok      token stream after variable/address normalisation
           (param_1->P, iVar1->V, FUN_x->FUN, 0x...->IMM ...), 3-gram shingles

Evidence classes (never a guess)
--------------------------------
  high     score / margin / support thresholds calibrated on the 77 mappings
           that were already confirmed by an independent channel
  medium   weaker, but still several independent feature groups agreeing
  REFUSE   everything else, plus every source address that is not a function
           entry in the Ghidra table (an interior patch site cannot be resolved
           from function-level C alone)

Reproduce
---------
  python kit/semantic_match.py --calibrate          # thresholds + curve
  python kit/semantic_match.py --holdout 300        # blind held-out test
  python kit/semantic_match.py --batch              # -> out/semantic_map.tsv
  python kit/semantic_match.py                      # all three

Inputs are read-only: both Ghidra exports, `xmatch_gx80_gx9.tsv`,
`gx9_addrmap_union.tsv`, `addrmap_v12_v13.tsv`.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import csv
import json
import math
import os
import random
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

GX80_DIR = os.path.join(ROOT, "out", "ghidra", "gx80")
GX9_DIR = os.path.join(ROOT, "out", "ghidra", "gx9_b3e8")
XM_PATH = os.path.join(ROOT, "out", "ghidra", "xmatch_gx80_gx9.tsv")
UNION_PATH = os.path.join(ROOT, "out", "gx9_port", "gx9_addrmap_union.tsv")
ADDRMAP_PATH = os.path.join(ROOT, "repo", "developer", "tools", "port13", "addrmap_v12_v13.tsv")
OUT_PATH = os.path.join(ROOT, "out", "semantic_map.tsv")

# ---------------------------------------------------------------- regexes
COMMENT = re.compile(r"/\*.*?\*/", re.S)
CONST_RE = re.compile(r"0x[0-9a-fA-F]+|\b\d+\b")
TOK_RE = re.compile(
    r'[A-Za-z_$][A-Za-z0-9_$]*|0x[0-9a-fA-F]+|\d+|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])\'|'
    r'==|!=|<=|>=|&&|\|\||<<|>>|->|\+\+|--|[-+*/%<>=!&|^~?:.,;(){}[\]]'
)
SYM_RE = re.compile(r"\b(thunk_)?(?:FUN|SUB)_([0-9a-fA-F]{6,8})\b")
CALL_RE = re.compile(r"\b(thunk_)?(?:FUN|SUB)_([0-9a-fA-F]{6,8})\s*\(")
EXT_CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
SIG_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_ \t\*]*?)\s+(FUN_[0-9a-fA-F]{6,8})\s*\((.*?)\)\s*$", re.M | re.S)
DECL_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_ \t]*?[* \t]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(\[[0-9]+\])?\s*;\s*$")

KEYWORDS = {
    "if", "else", "while", "for", "do", "switch", "case", "default", "return",
    "break", "continue", "goto", "sizeof", "void", "int", "uint", "char", "short",
    "long", "float", "double", "signed", "unsigned", "struct", "union", "enum",
    "typedef", "const", "static", "extern", "register", "volatile", "inline",
    "undefined1", "undefined2", "undefined3", "undefined4", "undefined5",
    "undefined6", "undefined7", "undefined8", "byte", "ushort", "code", "bool",
    "true", "false", "wchar_t", "size_t", "ptrdiff_t", "NaN", "infinity",
    "__int16", "__int32", "__int64", "__int128", "longlong", "ulonglong",
}
# C library / compiler helpers that show up as calls in decompiler output
LIBC_NAMES = {
    "memcpy", "memset", "memmove", "memcmp", "strcpy", "strncpy", "strlen",
    "strcmp", "strncmp", "strcat", "sprintf", "snprintf", "printf", "vsnprintf",
    "malloc", "calloc", "free", "realloc", "abs", "labs", "__aeabi_memcpy",
    "__aeabi_memset", "__aeabi_uidiv", "__aeabi_idiv", "__aeabi_uldivmod",
    "__aeabi_llsl", "__aeabi_llsr", "__aeabi_lmul", "sqrt", "sin", "cos",
}

VAR_RE = re.compile(
    r"^(?:p{0,2}[iuclbs]?(?:Var|TVar|CVar)\d+"
    r"|p{0,2}[iuclbs]?Stack_[0-9a-fA-F]+"
    r"|local_[0-9a-fA-F]+"
    r"|(?:u?i?[a-zA-Z]*)Ram[0-9a-fA-F]+"
    r"|(?:in|unaff|extraout|register|ret)(?:_|$)[A-Za-z0-9_]*"
    r"|s_[A-Za-z0-9_]+)$"
)

IDF_MIN, IDF_MAX = 1.0, 6.0
# Weights are calibrated on the 77 confirmed pairs (see --calibrate).  `tok`
# carries most of the signal; `imm` is deliberately not dominant because GX9
# moved several struct fields (src `DAT_x+0xa98` -> dst `DAT_y+0xfd0`), so equal
# C with different literal constants is still the same function.
CHANNEL_WEIGHTS = {"tok": 0.40, "imm": 0.20, "callee": 0.12, "caller": 0.14,
                   "str": 0.04, "struct": 0.10}
SHINGLE_N = 3


# ------------------------------------------------------------------ helpers
def _fnv_shingle(a: int, b: int, c: int) -> int:
    h = 0xCBF29CE484222325
    for v in (a, b, c):
        h ^= (v & 0xFFFFFFFF)
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h & 0xFFFFFFFFFFFF


def norm_token(tok: str) -> str:
    """Collapse decompiler-generated names so two builds become comparable."""
    if tok.startswith('"'):
        return "STR"
    if tok.startswith("'"):
        return "CHR"
    if tok.startswith("0x") or tok.isdigit():
        return "IMM"
    if tok.startswith("thunk_FUN_") or tok.startswith("thunk_SUB_"):
        return "FUN"
    if tok.startswith("FUN_") or tok.startswith("SUB_"):
        return "FUN"
    if tok.startswith("DAT_"):
        return "DAT"
    if tok.startswith("LAB_") or tok.startswith("LABEL_"):
        return "LAB"
    if tok.startswith("UNK_"):
        return "UNK"
    if tok.startswith("PTR_"):
        return "PTR"
    if VAR_RE.match(tok):
        return "V"
    if tok in KEYWORDS:
        return tok
    if tok in LIBC_NAMES:
        return tok
    return tok


# ------------------------------------------------------------------ parse C
class Func:
    __slots__ = (
        "addr", "name", "size", "callers", "ret", "nargs", "n_local",
        "n_stmt", "n_if", "n_loop", "n_call", "n_ret", "n_switch", "n_case",
        "n_deref", "consts", "consts_all", "callees", "externals", "strings",
        "shingles", "tok_hash", "warnings", "image", "thunk",
        "caller_set",
    )

    def __repr__(self):
        return f"<Func {self.image}:{self.addr:#010x} size={self.size}>"


def _is_code_addr(value: int, starts, ends) -> bool:
    """True when `value` looks like a linked address inside this image."""
    i = bisect.bisect_right(starts, value) - 1
    if i >= 0:
        if starts[i] <= value < ends[i]:
            return True
        # a pointer to the very end of a function / a 4-aligned literal slot
        if value == ends[i]:
            return True
    return False


def parse_c(text: str, starts, ends):
    """Parse one decompiled C file into the raw feature primitives."""
    body_text = COMMENT.sub(" ", text)
    brace = body_text.find("{")
    header = body_text[:brace] if brace >= 0 else body_text
    body = body_text[brace:] if brace >= 0 else ""

    m = SIG_RE.search(header)
    if m:
        ret = re.sub(r"\s+", " ", m.group(1)).strip()
        params = m.group(3).strip()
        if not params or params == "void":
            nargs = 0
        else:
            nargs = params.count(",") + 1
    else:
        ret, nargs = "?", 0

    # declarations: the run of `type name;` lines right after the opening brace
    n_local = 0
    for line in body.splitlines()[1:]:
        s = line.strip()
        if not s:
            if n_local:
                break
            continue
        if DECL_RE.match(s):
            n_local += 1
        else:
            break

    # statements: semicolons minus the two inside every `for (...;...;...)`
    n_stmt = body.count(";") - 2 * len(re.findall(r"\bfor\s*\(", body))
    n_if = len(re.findall(r"\bif\s*\(", body))
    n_loop = len(re.findall(r"\bfor\s*\(", body)) + len(re.findall(r"\bwhile\s*\(", body)) + len(re.findall(r"\bdo\s*\{", body))
    n_switch = len(re.findall(r"\bswitch\s*\(", body))
    n_case = len(re.findall(r"\bcase\s+", body)) + len(re.findall(r"\bdefault\s*:", body))
    n_ret = len(re.findall(r"\breturn\b", body))
    n_deref = body.count("*(") + body.count("* (")
    if n_stmt < 0:
        n_stmt = 0

    # callees: Ghidra function references plus named externals
    callees = set()
    n_call_sites = 0
    for mm in CALL_RE.finditer(body):
        callees.add(int(mm.group(2), 16))
        n_call_sites += 1
    externals = set()
    for mm in EXT_CALL_RE.finditer(body):
        name = mm.group(1)
        if name in KEYWORDS or name == "FUN":
            continue
        if name in LIBC_NAMES:
            externals.add(name)
            n_call_sites += 1
            continue
        if VAR_RE.match(name):
            continue
        externals.add(name)
        n_call_sites += 1

    # constants: hex + bare decimals; code-address-looking values are dropped
    consts = collections.Counter()
    consts_all = collections.Counter()
    for mm in CONST_RE.finditer(body):
        s = mm.group(0)
        try:
            v = int(s, 16) if s[:2].lower() == "0x" else int(s, 10)
        except ValueError:
            continue
        v &= 0xFFFFFFFF
        consts_all[v] += 1
        if _is_code_addr(v, starts, ends):
            continue  # relocation noise
        consts[v] += 1

    # normalised token stream -> 3-gram shingles
    toks = [norm_token(t) for t in TOK_RE.findall(body)]
    shingles = set()
    if len(toks) >= SHINGLE_N:
        for i in range(len(toks) - SHINGLE_N + 1):
            shingles.add(_fnv_shingle(_tok_id(toks[i]), _tok_id(toks[i + 1]), _tok_id(toks[i + 2])))
    elif toks:
        for t in toks:
            shingles.add(_fnv_shingle(_tok_id(t), 0, 0))
    tok_hash = 0xCBF29CE484222325
    for t in toks:
        tok_hash ^= _tok_id(t)
        tok_hash = (tok_hash * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF

    return dict(
        ret=ret, nargs=nargs, n_local=n_local, n_stmt=n_stmt, n_if=n_if,
        n_loop=n_loop, n_call=n_call_sites, n_ret=n_ret,
        n_switch=n_switch, n_case=n_case, n_deref=n_deref,
        consts=consts, consts_all=consts_all, callees=callees,
        externals=externals, shingles=shingles, tok_hash=tok_hash,
    )


_TOK_IDS: dict[str, int] = {}


def _tok_id(t: str) -> int:
    v = _TOK_IDS.get(t)
    if v is None:
        v = len(_TOK_IDS) + 1
        _TOK_IDS[t] = v
    return v


def load_image(img_dir: str) -> list[Func]:
    idx = os.path.join(img_dir, "functions.json")
    with open(idx, encoding="utf-8") as fh:
        meta = json.load(fh)
    image = meta.get("image") or os.path.basename(img_dir)
    recs = meta["functions"]
    starts, ends = [], []
    for r in recs:
        a = int(r["addr"], 16)
        starts.append(a)
        ends.append(a + max(0, int(r["size"])))
    order = sorted(range(len(starts)), key=lambda i: starts[i])
    starts = [starts[i] for i in order]
    ends = [ends[i] for i in order]

    out: list[Func] = []
    skipped = 0
    for r in recs:
        cf = r.get("c_file")
        if not cf:
            skipped += 1
            continue
        path = os.path.join(img_dir, cf)
        try:
            raw = open(path, "rb").read()
        except OSError:
            skipped += 1
            continue
        f = Func()
        f.addr = int(r["addr"], 16)
        f.name = r["name"]
        f.size = int(r["size"])
        f.callers = int(r.get("callers") or 0)
        f.warnings = bool(r.get("warnings"))
        f.thunk = bool(r.get("thunk"))
        f.image = image
        f.strings = frozenset(r.get("strings") or ())
        f.callees = set()
        f.externals = set()
        f.caller_set = frozenset()
        try:
            p = parse_c(raw.decode("utf-8", "replace"), starts, ends)
        except Exception:  # noqa: BLE001 - a broken C file must not kill the run
            skipped += 1
            continue
        for k, v in p.items():
            setattr(f, k, v)
        out.append(f)
    # reverse call graph (callers are not in functions.json, they are derived)
    rev_callers = collections.defaultdict(set)
    for f in out:
        for c in f.callees:
            rev_callers[c].add(f.addr)
    for f in out:
        f.caller_set = frozenset(rev_callers.get(f.addr, ()))
    return out, skipped


# --------------------------------------------------------------------- pool
class Pool:
    """Indexed target image + IDF weights."""

    def __init__(self, funcs: list[Func], rev_map: dict[int, set[int]]):
        self.funcs = funcs
        self.rev_map = rev_map
        self.by_addr = {f.addr: f for f in funcs}
        self.addrs = sorted(self.by_addr)
        self.n = len(funcs)
        self._callee_cache: dict[int, dict] = {}
        self._callee_cov: dict[int, tuple] = {}
        self._caller_cache: dict[int, dict] = {}
        self._caller_cov: dict[int, tuple] = {}
        # Ghidra `thunk` entries duplicate the body of their target: matching a
        # normal function to a thunk address would be wrong by construction, and
        # none of the 77 confirmed GX9 targets is a thunk.  Keep them out of the
        # candidate pool.
        self.cand = [i for i, f in enumerate(funcs) if not f.thunk]

        # ---- callee / caller normalisation: GX9 addr -> set of GX80 addrs
        for f in funcs:
            mapped: set[int] = set()
            covered = 0
            for c in f.callees:
                hit = rev_map.get(c)
                if hit:
                    mapped.update(hit)
                    covered += 1
            self._callee_cache[f.addr] = {"callees": frozenset(mapped), "externals": f.externals}
            self._callee_cov[f.addr] = (covered, len(f.callees))

            cmapped: set[int] = set()
            ccovered = 0
            for c in f.caller_set:
                hit = rev_map.get(c)
                if hit:
                    cmapped.update(hit)
                    ccovered += 1
            self._caller_cache[f.addr] = frozenset(cmapped)
            self._caller_cov[f.addr] = (ccovered, len(f.caller_set))

        # ---- document frequencies for every channel
        dfs = {ch: collections.Counter() for ch in ("tok", "imm", "callee", "caller", "str")}
        for f in funcs:
            for feat in f.shingles:
                dfs["tok"][feat] += 1
            for feat in f.consts:
                dfs["imm"][feat] += 1
            for feat in self._callee_cache[f.addr]["callees"]:
                dfs["callee"][feat] += 1
            for feat in self._callee_cache[f.addr]["externals"]:
                dfs["callee"][("X", feat)] += 1
            for feat in self._caller_cache[f.addr]:
                dfs["caller"][feat] += 1
            for s in f.strings:
                dfs["str"][s] += 1
        self.idf = {
            ch: {k: max(IDF_MIN, min(IDF_MAX, math.log((self.n + 1) / (v + 1)) + 1.0))
                 for k, v in counter.items()}
            for ch, counter in dfs.items()
        }

        # ---- inverted indexes for candidate generation (thunks excluded)
        self.tok_index = self._invert([(i, funcs[i].shingles) for i in self.cand], dfs["tok"])
        self.imm_index = self._invert([(i, funcs[i].consts.keys()) for i in self.cand], dfs["imm"])
        self.str_index = self._invert([(i, funcs[i].strings) for i in self.cand], dfs["str"])
        self.size_sorted = sorted((funcs[i] for i in self.cand), key=lambda f: f.size)
        self.sizes = [f.size for f in self.size_sorted]

    @staticmethod
    def _invert(docs, df):
        inv = collections.defaultdict(list)
        for i, feats in docs:
            for feat in feats:
                if df[feat] <= 6000:
                    inv[feat].append(i)
        return inv

    # -- target-side channel views
    def tok_feats(self, f: Func):
        return f.shingles

    def imm_feats(self, f: Func):
        return f.consts

    def str_feats(self, f: Func):
        return f.strings

    def callee_feats(self, f: Func):
        c = self._callee_cache[f.addr]
        out = set(c["callees"])
        out.update(("X", e) for e in c["externals"])
        return out

    def caller_feats(self, f: Func):
        return self._caller_cache[f.addr]


def retrieve(pool: Pool, src: Func, top_k: int = 420) -> list[Func]:
    """Cheap candidate generation over the target pool."""
    hits: dict[int, float] = collections.defaultdict(float)
    for feat in src.shingles:
        for i in pool.tok_index.get(feat, ()):
            hits[i] += 1.0
    for feat in src.consts:
        for i in pool.imm_index.get(feat, ()):
            hits[i] += 2.0
    for s in src.strings:
        for i in pool.str_index.get(s, ()):
            hits[i] += 25.0
    if not hits:
        return []
    best = sorted(hits.items(), key=lambda kv: (-kv[1], kv[0]))[:top_k]
    return [pool.funcs[i] for i, _ in best]


# ---------------------------------------------------------------- scoring
def _wjac(a, b, idf):
    """IDF-weighted multi-set Jaccard over sparse dicts/sets."""
    if not a or not b:
        return None
    if not isinstance(a, dict):
        a = {k: 1 for k in a}
    if not isinstance(b, dict):
        b = {k: 1 for k in b}
    inter = 0.0
    union = 0.0
    get = b.get
    for feat, ca in a.items():
        w = idf.get(feat, IDF_MAX)
        cb = get(feat, 0)
        if cb:
            inter += w * (ca if ca < cb else cb)
            union += w * (cb if ca < cb else ca)
        else:
            union += w * ca
    for feat, cb in b.items():
        if feat not in a:
            union += idf.get(feat, IDF_MAX) * cb
    return inter / union if union > 0 else None


def _struct_sim(a: Func, b: Func) -> float:
    pairs = ((a.n_stmt, b.n_stmt), (a.n_if, b.n_if), (a.n_loop, b.n_loop),
             (a.n_call, b.n_call), (a.n_local, b.n_local),
             (a.callers, b.callers))
    acc = 0.0
    for x, y in pairs:
        hi = max(x, y, 1)
        acc += 1.0 - abs(x - y) / hi
    shape = acc / len(pairs)
    size_r = min(a.size, b.size) / max(a.size, b.size, 1)
    arg_ok = 1.0 if a.nargs == b.nargs else 0.5 if abs(a.nargs - b.nargs) <= 1 else 0.0
    ret_ok = 1.0 if a.ret == b.ret else 0.6
    return 0.42 * shape + 0.28 * size_r + 0.1 * arg_ok + 0.1 * ret_ok + 0.1 * min(1.0, size_r * 1.5)


def _callgraph_score(mapped: set, src_set, min_conf: int) -> float | None:
    """How much of the *identifiable* call graph agrees, with count confidence.

    Only callees/callers that can be named through the known map are compared
    (an unmapped node is ignorance, not disagreement).  Precision is scaled by a
    confidence factor so that one coincidentally matching edge cannot score 1.0.
    """
    if not mapped or not src_set:
        return None
    inter = len(mapped & src_set)
    prec = inter / len(mapped)
    conf = min(1.0, len(mapped) / float(min_conf))
    return prec * conf


def score_pair(src: Func, dst: Func, pool: Pool) -> dict:
    idf = pool.idf
    ch = {}
    ch["tok"] = _wjac(src.shingles, pool.tok_feats(dst), idf["tok"])
    ch["imm"] = _wjac(src.consts, pool.imm_feats(dst), idf["imm"])
    ch["str"] = _wjac(src.strings, pool.str_feats(dst), idf["str"])

    # callee graph: only edges we can name are compared
    ch["callee"] = _callgraph_score(pool.callee_feats(dst),
                                    src.callees | {("X", e) for e in src.externals}, 3)

    # caller graph: the strongest disambiguator for recompiled twins
    ch["caller"] = _callgraph_score(pool.caller_feats(dst), src.caller_set, 4)

    ch["struct"] = _struct_sim(src, dst)

    num = 0.0
    den = 0.0
    for k, w in CHANNEL_WEIGHTS.items():
        v = ch.get(k)
        if v is None:
            continue
        num += w * v
        den += w
    total = num / den if den else 0.0

    # exact-shape bonuses: identical normalised token stream / constants
    if src.tok_hash == dst.tok_hash:
        total = min(1.0, total + 0.04)
        ch["tok_exact"] = 1.0
    if src.consts and src.consts == dst.consts:
        total = min(1.0, total + 0.03)
        ch["imm_exact"] = 1.0
    if src.strings and src.strings == dst.strings:
        total = min(1.0, total + 0.03)
        ch["str_exact"] = 1.0

    support = 0
    if (ch.get("tok") or 0) >= 0.60:
        support += 1
    if (ch.get("imm") or 0) >= 0.60:
        support += 1
    if (ch.get("callee") or 0) >= 0.60:
        support += 1
    if (ch.get("caller") or 0) >= 0.60:
        support += 1
    if (ch.get("str") or 0) >= 0.90:
        support += 1
    if ch.get("tok_exact"):
        support += 1
    if ch.get("imm_exact"):
        support += 1
    if ch.get("str_exact"):
        support += 1
    ch["_score"] = total
    ch["_support"] = support
    return ch


def match_function(src: Func, pool: Pool, cands: list[Func] | None = None, top_k: int = 420) -> dict:
    """Return the ranked candidates with channel details."""
    if cands is None:
        cands = retrieve(pool, src, top_k)
    ranked = []
    for d in cands:
        sc = score_pair(src, d, pool)
        ranked.append((sc["_score"], d, sc))
    ranked.sort(key=lambda t: (-t[0], t[1].addr))
    top = ranked[:12]
    if not top:
        return {"src": src, "top": [], "best": None, "second": None, "score": 0.0, "margin": 0.0}
    best_score = top[0][0]
    second_score = top[1][0] if len(top) > 1 else 0.0
    # ties at the top are ambiguity, not margin
    ties = [t for t in top if abs(t[0] - best_score) <= 1e-9]
    margin = best_score - second_score if len(ties) == 1 else 0.0
    return {
        "src": src, "top": top, "best": top[0][1], "best_score": best_score,
        "second": top[1][1] if len(top) > 1 else None,
        "second_score": second_score, "score": best_score, "margin": margin,
        "ties": len(ties),
    }


# ---------------------------------------------------------------- decisions
def decide(res: dict, hi, med) -> tuple[str, str]:
    """Map a match result to (class, evidence). hi/med are (score, margin, support)."""
    if res.get("best") is None:
        return "REFUSE", "no candidate"
    s, m, sup = res["score"], res["margin"], res["top"][0][2]["_support"]
    if res.get("ties", 1) > 1:
        return "REFUSE", f"tie at top ({res['ties']} candidates, score {s:.3f})"
    if s >= hi[0] and m >= hi[1] and sup >= hi[2]:
        return "high", f"score {s:.3f} margin {m:.3f} support {sup}"
    if s >= med[0] and m >= med[1] and sup >= med[2]:
        return "medium", f"score {s:.3f} margin {m:.3f} support {sup}"
    return "REFUSE", f"score {s:.3f} margin {m:.3f} support {sup} below threshold"


# ---------------------------------------------------------------- data loads
def load_union() -> dict:
    rows = {}
    with open(UNION_PATH, encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            rows[(int(r["v12"], 16), int(r["v13"], 16))] = r
    return rows


def load_addrmap() -> list[dict]:
    with open(ADDRMAP_PATH, encoding="utf-8") as fh:
        return [r for r in csv.DictReader(fh, delimiter="\t") if r["region"] == "program_code"]


def load_exact_pairs() -> list[tuple[int, int]]:
    out = []
    with open(XM_PATH, encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["class"] == "exact":
                out.append((int(r["src_addr"], 16), int(r["dst_addr"], 16)))
    return out


def build_rev_map(exact_pairs, known_pairs, exclude_src=frozenset()) -> dict[int, set[int]]:
    rev: dict[int, set[int]] = collections.defaultdict(set)
    for s, d in exact_pairs:
        if s in exclude_src:
            continue
        rev[d].add(s)
    for s, d in known_pairs:
        if s in exclude_src:
            continue
        rev[d].add(s)
    return rev


def resolve_source(by_addr: dict[int, Func], addrs: list[int], addr: int):
    """Return (kind, function). kind: entry | interior | none."""
    f = by_addr.get(addr)
    if f is not None:
        return "entry", f
    i = bisect.bisect_right(addrs, addr) - 1
    if i >= 0:
        f = by_addr[addrs[i]]
        if f.addr < addr < f.addr + f.size:
            return "interior", f
    return "none", None


# ---------------------------------------------------------------- reports
def fmt_ev(res: dict) -> str:
    sc = res["top"][0][2]
    parts = []
    for k in ("tok", "imm", "callee", "caller", "str", "struct"):
        v = sc.get(k)
        if v is not None:
            parts.append(f"{k}={v:.3f}")
    if sc.get("tok_exact"):
        parts.append("tok_exact")
    if sc.get("imm_exact"):
        parts.append("imm_exact")
    parts.append(f"score={res['score']:.3f}")
    parts.append(f"margin={res['margin']:.3f}")
    parts.append(f"support={sc['_support']}")
    return " ".join(parts)


def calibrate(g80: dict, gx9: Pool, known: list[tuple[int, int]], union: dict,
              exact_src: frozenset = frozenset()):
    """Run the matcher on the already-confirmed high mappings."""
    feats = []
    skipped = []
    for v12, v13 in known:
        kind, src = resolve_source(g80, g80_addrs, v13)
        truth = int(union[(v12, v13)]["gx9"], 16)
        truth_f = gx9.by_addr.get(truth)
        if kind != "entry" or truth_f is None:
            skipped.append((v12, v13, kind, truth))
            continue
        res = match_function(src, gx9)
        correct = res["best"].addr == truth
        top3 = [t[1].addr for t in res["top"][:3]]
        cands = retrieve(gx9, src)
        found = any(c.addr == truth for c in cands)
        feats.append({
            "v12": v12, "v13": v13, "truth": truth, "kind": kind,
            "best": res["best"].addr, "correct": correct, "in_top3": truth in top3,
            "found": found,
            "score": res["score"], "margin": res["margin"],
            "support": res["top"][0][2]["_support"], "ties": res["ties"],
            "hard": src.addr not in exact_src,
            "src": src, "res": res,
        })
    return feats, skipped


def eval_rule(feats, high, med) -> dict:
    """Apply a (T, margin, support) rule pair to calibration rows."""
    hi_acc = [f for f in feats if f["ties"] == 1 and f["score"] >= high[0]
              and f["margin"] >= high[1] and f["support"] >= high[2]]
    med_acc = [f for f in feats if f not in hi_acc and f["ties"] == 1
               and f["score"] >= med[0] and f["margin"] >= med[1] and f["support"] >= med[2]]
    hok = sum(1 for f in hi_acc if f["correct"])
    mok = sum(1 for f in med_acc if f["correct"])
    hard = [f for f in feats if f["hard"]]
    hard_hi = [f for f in hi_acc if f["hard"]]
    return {
        "hi_n": len(hi_acc), "hi_ok": hok,
        "hi_prec": hok / len(hi_acc) if hi_acc else 0.0,
        "hi_wilson": wilson_lower(hok, len(hi_acc)),
        "med_n": len(med_acc), "med_ok": mok,
        "med_prec": mok / len(med_acc) if med_acc else 0.0,
        "hard_n": len(hard), "hard_hi": len(hard_hi),
        "hard_hi_ok": sum(1 for f in hard_hi if f["correct"]),
        "cover": (len(hi_acc) + len(med_acc)) / len(feats) if feats else 0.0,
    }


def calib_curve(feats) -> list[dict]:
    """High/medium precision + coverage for a grid of (T, margin, support)."""
    grid = []
    for ts in (0.75, 0.78, 0.80, 0.82, 0.84, 0.86, 0.88, 0.90, 0.92, 0.94):
        for ms in (0.02, 0.05, 0.08, 0.10, 0.12, 0.15, 0.20, 0.25):
            g = {"t": ts, "m": ms}
            hi_acc = [f for f in feats if f["score"] >= ts and f["margin"] >= ms
                      and f["support"] >= 2 and f["ties"] == 1]
            hi_ok = sum(1 for f in hi_acc if f["correct"])
            g["hi_n"], g["hi_ok"] = len(hi_acc), hi_ok
            g["hi_prec"] = hi_ok / len(hi_acc) if hi_acc else 0.0
            g["hi_wilson"] = wilson_lower(hi_ok, len(hi_acc))
            # hard subset: no byte-exact twin in xmatch
            hard = [f for f in hi_acc if f["hard"]]
            g["hard_n"], g["hard_ok"] = len(hard), sum(1 for f in hard if f["correct"])
            g["coverage"] = len(hi_acc) / len(feats) if feats else 0.0
            grid.append(g)
    return grid


def wilson_lower(k: int, n: int, z: float = 1.96) -> float:
    if n == 0:
        return 0.0
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)
    return max(0.0, (c - r) / d)


# ---------------------------------------------------------------- main
g80_addrs: list[int] = []


def main(argv=None) -> int:
    global g80_addrs
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--holdout", type=int, default=0)
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--probe", type=lambda s: int(s, 16), default=None)
    ap.add_argument("--seed", type=int, default=20261205)
    ap.add_argument("--null", type=int, default=0)
    ap.add_argument("--hi", default="0.65,0.10,2")
    ap.add_argument("--med", default="0.55,0.05,2")
    ap.add_argument("--out", default=OUT_PATH)
    ap.add_argument("--top", type=int, default=12)
    args = ap.parse_args(argv)
    hi = (float(args.hi.split(",")[0]), float(args.hi.split(",")[1]), int(args.hi.split(",")[2]))
    med = (float(args.med.split(",")[0]), float(args.med.split(",")[1]), int(args.med.split(",")[2]))

    if not (args.calibrate or args.holdout or args.batch or args.probe):
        args.calibrate = True
        args.holdout = 300
        args.batch = True
    print(f"semantic_match: thresholds hi={hi} med={med}", file=sys.stderr)

    print("semantic_match: loading GX80 ...", file=sys.stderr)
    gx80_list, sk80 = load_image(GX80_DIR)
    g80 = {f.addr: f for f in gx80_list}
    g80_addrs[:] = sorted(g80)
    print(f"  {len(gx80_list)} functions parsed ({sk80} skipped)", file=sys.stderr)

    print("semantic_match: loading GX9 ...", file=sys.stderr)
    gx9_list, sk9 = load_image(GX9_DIR)
    print(f"  {len(gx9_list)} functions parsed ({sk9} skipped)", file=sys.stderr)

    addrmap = load_addrmap()
    union = load_union()
    exact = load_exact_pairs()

    known = []
    unknown = []
    for r in addrmap:
        v12, v13 = int(r["v12"], 16), int(r["v13"], 16)
        u = union.get((v12, v13))
        if u is None:
            continue
        if u["class"] == "high":
            known.append((v12, v13))
        elif u["class"] == "REFUSE":
            unknown.append(r)
    print(f"  addrmap program_code={len(addrmap)} known={len(known)} unknown={len(unknown)}", file=sys.stderr)

    # hold-out sample from the exact pairs, disjoint from the calibration set
    hold_src = set()
    hold = []
    if args.holdout:
        known_src = {v13 for _, v13 in known}
        cands = [(s, d) for s, d in exact if s not in known_src]
        rng = random.Random(args.seed)
        hold = rng.sample(cands, min(args.holdout, len(cands)))
        hold_src = {s for s, _ in hold}

    rev_map = build_rev_map(exact, known, exclude_src=hold_src)
    print("semantic_match: indexing GX9 ...", file=sys.stderr)
    pool = Pool(gx9_list, rev_map)
    print(f"  pool={pool.n} rev_map={len(rev_map)}", file=sys.stderr)

    if args.probe is not None:
        kind, src = resolve_source(g80, g80_addrs, args.probe)
        print(f"probe {args.probe:#x}: {kind}")
        if src is not None:
            print(f"  src {src.name} size={src.size} callers={src.callers} ret={src.ret} args={src.nargs}")
            res = match_function(src, pool)
            for i, (s, d, sc) in enumerate(res["top"][:args.top]):
                print(f"  #{i} {d.addr:#010x} {d.name} size={d.size} score={s:.4f} "
                      f"tok={sc.get('tok')} imm={sc.get('imm')} cal={sc.get('callee')} "
                      f"str={sc.get('str')} struct={sc.get('struct')} support={sc['_support']}")
        return 0

    if args.null:
        # Sanity check: random GX80 functions are NOT a true null -- most of them
        # do have a GX9 counterpart (28 % are byte-identical).  High acceptance
        # here therefore tracks coverage of the shared codebase, not error rate.
        rng = random.Random(args.seed ^ 0x5A5A)
        pool_addrs = [a for a in g80 if not g80[a].thunk and g80[a].size >= 16]
        sample = rng.sample(pool_addrs, min(args.null, len(pool_addrs)))
        null_rows = []
        for a in sample:
            res = match_function(g80[a], pool)
            if res["best"] is not None:
                null_rows.append((res["score"], res["margin"], res["top"][0][2]["_support"]))
        null_rows.sort(key=lambda t: -t[0])
        if null_rows:
            n = len(null_rows)
            print(f"\nrandom-source coverage check: {n} random GX80 functions")
            for pct in (1.0, 0.99, 0.95, 0.90):
                idx = min(n - 1, int(n * (1 - pct)))
                print(f"  best-score p{int(pct * 100)}: {null_rows[idx][0]:.3f} "
                      f"margin {null_rows[idx][1]:.3f} support {null_rows[idx][2]}")
            over = [r for r in null_rows if r[0] >= hi[0] and r[1] >= hi[1] and r[2] >= hi[2]]
            print(f"  accepted as high: {len(over)}/{n} = {len(over) / n:.3f} "
                  f"(compare: 28 % of GX80 functions are byte-identical to a GX9 twin)")

    if args.calibrate:
        exact_src = frozenset(s for s, _ in exact)
        feats, skipped = calibrate(g80, pool, known, union, exact_src)
        ok = sum(1 for f in feats if f["correct"])
        top3 = sum(1 for f in feats if f["in_top3"])
        print(f"calibrate: {len(feats)} function-level known pairs ({len(skipped)} skipped: not entry-level)")
        print(f"  top-1 {ok}/{len(feats)} = {ok / max(1, len(feats)):.3f}")
        print(f"  top-3 {top3}/{len(feats)} = {top3 / max(1, len(feats)):.3f}")
        hard = [f for f in feats if f["hard"]]
        if hard:
            hok = sum(1 for f in hard if f["correct"])
            print(f"  hard subset (no byte-exact twin): top-1 {hok}/{len(hard)} = {hok / len(hard):.3f}")
        print(f"  retrieval recall (truth among {420} candidates): {sum(1 for f in feats if f['found'])}/{len(feats)}")
        for f in feats:
            print(f"    CAL {f['v13']:#08x} truth={f['truth']:#010x} best={f['best']:#010x} "
                  f"ok={int(f['correct'])} found={int(f['found'])} score={f['score']:.3f} "
                  f"margin={f['margin']:.3f} support={f['support']} ties={f['ties']} hard={int(f['hard'])}")
        if skipped:
            print(f"  skipped: {[(hex(v12), hex(v13), k) for v12, v13, k, _ in skipped]}")

        grid = calib_curve(feats)
        print("\n  threshold grid (high = T/margin/support>=2, ties excluded):")
        print("    T     M     n    ok   prec   wilson  hard_n hard_ok  coverage")
        for g in sorted(grid, key=lambda x: (-x["hi_prec"], -x["coverage"])):
            print(f"    {g['t']:.2f}  {g['m']:.2f}  {g['hi_n']:2d}  {g['hi_ok']:2d}  "
                  f"{g['hi_prec']:.3f}  {g['hi_wilson']:.3f}   {g['hard_n']:2d}     {g['hard_ok']:2d}      "
                  f"{g['coverage']:.3f}")

        print("\n  candidate rules (high first, then medium):")
        for hh, mm in [((0.65, 0.10, 2), (0.55, 0.05, 2)),
                       ((0.65, 0.10, 1), (0.55, 0.05, 1)),
                       ((0.70, 0.12, 2), (0.60, 0.08, 2)),
                       ((0.75, 0.15, 2), (0.65, 0.10, 2)),
                       ((0.80, 0.05, 2), (0.76, 0.03, 2))]:
            r = eval_rule(feats, hh, mm)
            print(f"    high>={hh}  medium>={mm} -> high {r['hi_ok']}/{r['hi_n']} "
                  f"prec={r['hi_prec']:.3f} wilson={r['hi_wilson']:.3f} | "
                  f"medium {r['med_ok']}/{r['med_n']} prec={r['med_prec']:.3f} | "
                  f"hard high {r['hard_hi_ok']}/{r['hard_hi']} of {r['hard_n']} | cover {r['cover']:.2f}")

    if args.holdout:
        print(f"\nholdout: {len(hold)} exact pairs (seed {args.seed}), truth withheld from rev_map")
        n_ok = n_top3 = n_high = n_high_ok = n_med = n_med_ok = n_ref = 0
        for s, d in hold:
            src = g80.get(s)
            if src is None or d not in pool.by_addr:
                continue
            res = match_function(src, pool)
            if res["best"] is None:
                continue
            top3 = [t[1].addr for t in res["top"][:3]]
            ok = res["best"].addr == d
            n_ok += ok
            n_top3 += d in top3
            cls, _ = decide(res, hi, med)
            if cls == "high":
                n_high += 1
                n_high_ok += ok
            elif cls == "medium":
                n_med += 1
                n_med_ok += ok
            else:
                n_ref += 1
        n = len(hold)
        print(f"  recall top-1: {n_ok}/{n} = {n_ok / max(1, n):.3f}")
        print(f"  recall top-3: {n_top3}/{n} = {n_top3 / max(1, n):.3f}")
        print(f"  high-class: {n_high} accepted, {n_high_ok} correct "
              f"(precision {n_high_ok / max(1, n_high):.3f}, wilson {wilson_lower(n_high_ok, n_high):.3f})")
        print(f"  medium-class: {n_med} accepted, {n_med_ok} correct; REFUSE {n_ref}")

    if args.batch:
        run_batch(g80, g80_addrs, pool, addrmap, union, hi, med, args)

    return 0


def run_batch(g80, g80_addrs, pool, addrmap, union, hi, med, args):
    rows = []
    matched = []           # (row_index, v13, target, score, margin)
    known_targets = {int(u["gx9"], 16) for u in union.values() if u["class"] == "high"}
    for r in addrmap:
        v12, v13 = int(r["v12"], 16), int(r["v13"], 16)
        u = union.get((v12, v13))
        if u is None or u["class"] != "REFUSE":
            continue
        kind, src = resolve_source(g80, g80_addrs, v13)
        if kind == "none":
            rows.append((v12, v13, 0, "REFUSE", 0.0, 0.0,
                         "source address is not inside any Ghidra GX80 function"))
            continue
        res = match_function(src, pool)
        cls, why = decide(res, hi, med)
        if src.thunk:
            cls, why = "REFUSE", f"source is a Ghidra thunk alias; its C is {src.name}'s body ({why})"
        best = res.get("best")
        if kind == "interior":
            # function-level evidence only: the *site* offset is not established
            rows.append((v12, v13, 0, "REFUSE", res.get("score", 0.0), res.get("margin", 0.0),
                         f"source interior +{v13 - src.addr:#x} of {src.addr:#08x} ({src.name}); "
                         f"function-level best {best.addr:#010x} {best.name}({best.size}B) "
                         f"would be {cls} ({why}); site offset unresolved -> REFUSE"))
        elif cls in ("high", "medium"):
            idx = len(rows)
            rows.append((v12, v13, best.addr, cls, res["score"], res["margin"],
                         f"{src.name}({src.size}B) -> {best.name}({best.size}B); " + fmt_ev(res)))
            matched.append((idx, v13, best.addr, res["score"], res["margin"]))
        else:
            rows.append((v12, v13, 0, "REFUSE", res.get("score", 0.0), res.get("margin", 0.0),
                         f"best {best.addr:#010x} {best.name}({best.size}B) {why}"))

    # ---- one-to-one enforcement: a GX9 function may be claimed by one source,
    # and never by a source when an already-confirmed mapping owns it.
    claims = collections.defaultdict(list)
    for idx, v13, target, score, margin in matched:
        claims[target].append(idx)
    n_conflict = 0
    for target, idxs in claims.items():
        if target in known_targets:
            for idx in idxs:
                v12, v13, _, cls, sc, mg, ev = rows[idx]
                rows[idx] = (v12, v13, 0, "REFUSE", sc, mg,
                             f"target {target:#010x} already claimed by a confirmed mapping; " + ev)
                n_conflict += 1
        elif len(idxs) > 1:
            for idx in idxs:
                v12, v13, _, cls, sc, mg, ev = rows[idx]
                rows[idx] = (v12, v13, 0, "REFUSE", sc, mg,
                             f"target {target:#010x} claimed by {len(idxs)} sources (one-to-one violated); " + ev)
                n_conflict += 1

    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("v12\tv13\tgx9_addr\tclass\tscore\tmargin\tevidence\n")
        for v12, v13, gx9, cls, sc, mg, ev in rows:
            fh.write(f"0x{v12:08x}\t0x{v13:08x}\t0x{gx9:08x}\t{cls}\t{sc:.4f}\t{mg:.4f}\t{ev}\n")
    cnt = collections.Counter(r[3] for r in rows)
    kinds = collections.Counter()
    matrix = collections.Counter()
    by_v13 = {r[1]: r for r in rows}
    for r in addrmap:
        v12, v13 = int(r["v12"], 16), int(r["v13"], 16)
        u = union.get((v12, v13))
        if u is None or u["class"] != "REFUSE":
            continue
        kind, _ = resolve_source(g80, g80_addrs, v13)
        kinds[kind] += 1
        matrix[(kind, by_v13[v13][3])] += 1
    print(f"\nbatch: {len(rows)} unknown program_code addresses -> {dict(cnt)}")
    print(f"  source kind: {dict(kinds)}")
    for kind in ("entry", "interior", "none"):
        row = {cls: matrix[(kind, cls)] for cls in ("high", "medium", "REFUSE")}
        print(f"    {kind:9s} {row}")
    print(f"  one-to-one conflicts refused: {n_conflict}")
    print(f"  wrote {args.out}")


if __name__ == "__main__":
    sys.exit(main())
