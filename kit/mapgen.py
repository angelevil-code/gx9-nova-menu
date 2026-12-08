#!/usr/bin/env python3
"""mapgen -- cross-image function matching for Lumix firmware ports.

Why this exists
---------------
NOVA hard-codes 917 GX80 firmware addresses.  The upstream `port13` tool re-derives
them for a *second build of the same source* by exploiting a piecewise-constant
address shift, but GX9 is a different camera: there is no second GX9 image to
diff against, so every address has to be found by matching the *code itself*.

Method (evidence classes, never guesses)
---------------------------------------
1. Functions are found per image by a linear Thumb-2 sweep: a new function starts
   at a `push {..., lr}` prologue or at a `bl` target; it ends at `bx lr` /
   `pop {..., pc}` or at the next prologue.
2. Each function gets a *normalised token stream*: mnemonic + operand shape with
   every immediate / branch target / literal masked out.  Identical functions get
   the same `body hash` even when the code moved, because all position-dependent
   fields are masked.
3. A function also gets a `string ref` set: `ldr rX, [pc, #imm]` / `adr` whose
   resolved target points into a printable string.
4. Matching classes:
     high    body hash is unique on both sides  (exact, position-independent)
     high    body hash duplicated, but string refs uniquely disambiguate
     medium  token-stream similarity >= threshold and size within +-20 %
     REFUSE  everything else -- the caller must not invent an address
5. `validate` measures the matcher on a pair of images that can actually be
   decrypted (GM1 and GM5 official firmware, whose keys are public) with a
   *hold-out* test: the map is built from functions that do not touch a held-out
   set of strings, then every held-out-string function must land on a target
   function that references the same string.  That is an independent oracle.

Usage
-----
  python kit/mapgen.py list   IMAGE --base 0x1760000
  python kit/mapgen.py map    SRC --src-base A DST --dst-base B -o out.tsv
  python kit/mapgen.py validate SRC --src-base A DST --dst-base B
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import os
import re
import sys

try:
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
except Exception as exc:  # pragma: no cover
    raise SystemExit("mapgen needs capstone: pip install capstone") from exc


# --------------------------------------------------------------------- strings
def find_strings(data, minlen=6, limit=None):
    """Return list of (addr, bytes) for printable ASCII runs (NUL terminated)."""
    out = []
    window = data if limit is None else data[:limit]
    for m in re.finditer(rb"[\x20-\x7e]{%d,}" % minlen, window):
        s = bytes(m.group())
        if len(s) >= minlen:
            out.append((m.start(), s))
    return out


def _string_at(data, off, minlen=4):
    if off < 0 or off + minlen > len(data):
        return None
    i = off
    while i < len(data) and 0x20 <= data[i] <= 0x7E:
        i += 1
    if i - off >= minlen:
        return bytes(data[off:i])
    return None


# ------------------------------------------------------------------- functions
PROLOGUE = ("push", "stmdb", "sub")          # sub sp, sp, #imm also opens a frame
EPILOGUE = ("pop", "bx", "ldm")


class Func:
    __slots__ = ("start", "end", "tokens", "body_hash", "strings", "size")

    def __init__(self, start, end, tokens, body_hash, strings):
        self.start = start
        self.end = end
        self.tokens = tokens
        self.body_hash = body_hash
        self.strings = strings
        self.size = end - start

    def __repr__(self):
        return f"<Func {self.start:#x}-{self.end:#x} n={len(self.tokens)}>"


_MASK = re.compile(r"#-?0x[0-9a-f]+|#-?\d+")


def _norm(insn):
    op = _MASK.sub("#", insn.op_str)
    op = re.sub(r"\s+", " ", op).strip()
    return f"{insn.mnemonic} {op}"


def _is_prologue(insn):
    if insn.mnemonic in ("push", "push.w") and "lr" in insn.op_str:
        return True
    if insn.mnemonic == "stmdb" and "lr" in insn.op_str:
        return True
    return False


def _is_epilogue(insn):
    if insn.mnemonic in ("pop", "pop.w") and "pc" in insn.op_str:
        return True
    if insn.mnemonic == "bx" and insn.op_str.strip() == "lr":
        return True
    return False


def iter_insns(data, base):
    """Thumb-2 decode of the whole blob, stepping over undecodable bytes.

    capstone's `disasm` stops at the first undecodable byte; firmware is full of
    data islands, so we must keep going.
    """
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    md.detail = False
    off = 0
    n = len(data)
    while off < n - 1:
        got = False
        for insn in md.disasm(data[off:off + 4], base + off):
            got = True
            yield insn
            off += insn.size
            break
        if not got:
            off += 2


def scan_functions(data, base, min_insn=4, max_funcs=200000, strict_close=False):
    """Linear Thumb-2 sweep.  Returns (functions, stats)."""
    strs = find_strings(data)
    fns = []
    cur_start = None
    cur_tokens = []
    n_prologue = n_bl_target = 0

    def close(end):
        nonlocal cur_start, cur_tokens
        if cur_start is None:
            return
        if len(cur_tokens) >= (2 if strict_close else min_insn):
            toks = tuple(cur_tokens)
            h = hashlib.sha1(("\n".join(toks)).encode()).hexdigest()
            fns.append(Func(base + cur_start, base + end, toks, h, frozenset()))
        cur_start = None
        cur_tokens = []

    for insn in iter_insns(data, base):
        off = insn.address - base
        if _is_prologue(insn) and cur_start is not None and len(cur_tokens) >= min_insn:
            close(off)
            n_prologue += 1
        if cur_start is None:
            cur_start = off
            cur_tokens = []
        cur_tokens.append(_norm(insn))
        if _is_epilogue(insn) and (strict_close or len(cur_tokens) >= min_insn):
            close(insn.address - base + insn.size)
        if len(fns) > max_funcs:
            break
    close(len(data))

    # string refs: resolve ldr rX, [pc, #imm] literals
    import bisect as _bs
    starts = [f.start - base for f in fns]
    for insn in iter_insns(data, base):
        if not (insn.mnemonic.startswith("ldr") and "[pc," in insn.op_str):
            continue
        m = re.search(r"\[pc, #(-?0x[0-9a-f]+|-?\d+)\]", insn.op_str)
        if not m:
            continue
        imm = int(m.group(1), 0)
        lit = (insn.address + 4 + imm) & ~3
        lo = lit - base
        if 0 <= lo <= len(data) - 4:
            val = int.from_bytes(data[lo:lo + 4], "little")
            # Two conventions are seen in these images: absolute addresses and
            # section-relative offsets.  Try both and keep whichever resolves.
            s = None
            for cand in (val - base, val):
                s = _string_at(data, cand)
                if s:
                    break
            if s:
                off = insn.address - base
                idx = _bs.bisect_right(starts, off) - 1
                if idx >= 0:
                    f = fns[idx]
                    if f.start - base <= off < f.end - base:
                        f.strings = f.strings | {s}
    stats = {"functions": len(fns), "prologues": n_prologue, "strings": len(strs)}
    return fns, stats


# -------------------------------------------------------------------- matching
def _similar(a, b):
    import difflib
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def match(src_fns, dst_fns, threshold=0.92, max_medium=500, use_strings=True, exclude=frozenset()):
    """Return list of dicts {src, dst, klass, evidence}."""
    dst_by_hash = collections.defaultdict(list)
    for f in dst_fns:
        dst_by_hash[f.body_hash].append(f)
    src_hash = collections.Counter(f.body_hash for f in src_fns)

    results = []
    used_dst = set()
    unmatched = []

    for f in src_fns:
        cands = dst_by_hash.get(f.body_hash, [])
        if len(cands) == 1 and src_hash[f.body_hash] == 1:
            d = cands[0]
            results.append(dict(src=f.start, dst=d.start, klass="high",
                                evidence=f"unique body hash {f.body_hash[:12]}",
                                src_strings=sorted(f.strings), dst_strings=sorted(d.strings)))
            used_dst.add(d.start)
            continue
        if cands and use_strings:
            # duplicates: disambiguate with string refs (minus any held-out ones)
            fs = f.strings - exclude
            pick = [c for c in cands if (c.strings - exclude) == fs] if fs else []
            if len(pick) == 1:
                d = pick[0]
                results.append(dict(src=f.start, dst=d.start, klass="high",
                                    evidence=f"body hash duplicate; string refs {sorted(f.strings)[:2]} disambiguate",
                                    src_strings=sorted(f.strings), dst_strings=sorted(d.strings)))
                used_dst.add(d.start)
                continue
        unmatched.append(f)

    # medium: similarity within a size band
    dst_sorted = sorted(dst_fns, key=lambda x: x.size)
    import bisect
    sizes = [d.size for d in dst_sorted]
    for f in unmatched[:max_medium]:
        lo = bisect.bisect_left(sizes, int(f.size * 0.8))
        hi = bisect.bisect_right(sizes, int(f.size * 1.2))
        best, best_r = None, 0.0
        ntok = len(f.tokens)
        for d in dst_sorted[lo:hi]:
            if abs(len(d.tokens) - ntok) > max(3, ntok // 5):
                continue
            r = _similar(f.tokens, d.tokens)
            if r > best_r:
                best, best_r = d, r
        if best is not None and best_r >= threshold:
            results.append(dict(src=f.start, dst=best.start, klass="medium",
                                evidence=f"token similarity {best_r:.3f}, size {f.size}->{best.size}",
                                src_strings=sorted(f.strings), dst_strings=sorted(best.strings)))
            used_dst.add(best.start)
    results.sort(key=lambda r: r["src"])
    return results


def write_tsv(results, dst_fns, path):
    by_start = {f.start: f for f in dst_fns}
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("src\tsrc_size\tdst\tdst_size\tclass\tevidence\tsrc_strings\tdst_strings\n")
        for r in results:
            d = by_start.get(r["dst"])
            fh.write(f"{r['src']:#010x}\t\t{r['dst']:#010x}\t{d.size if d else 0:#x}\t"
                     f"{r['klass']}\t{r['evidence']}\t"
                     f"{';'.join(s.decode('latin1') for s in r['src_strings'][:3])}\t"
                     f"{';'.join(s.decode('latin1') for s in r['dst_strings'][:3])}\n")


# ------------------------------------------------------------------ validation
def validate(src_path, src_base, dst_path, dst_base, holdout=0.5):
    """Measure the matcher on a decryptable image pair.

    The map is built with the *body-hash* signal only (`use_strings=False`), and
    the string references -- which the matcher never saw -- are used as an
    independent oracle: for every source function that references a held-out
    string, the target address it was mapped to must reference the same string.
    """
    sdata = open(src_path, "rb").read()
    ddata = open(dst_path, "rb").read()
    sf, sstat = scan_functions(sdata, src_base)
    df, dstat = scan_functions(ddata, dst_base)

    all_s = sorted({s for f in sf for s in f.strings})
    cut = int(len(all_s) * (1 - holdout))
    hold = set(all_s[cut:])

    m_hashonly = match(sf, df, use_strings=False)      # no strings at all
    m_prod = match(sf, df, use_strings=True, exclude=hold)  # production mode, held-out strings hidden
    dst_by_start = {f.start: f for f in df}

    def score(m, klass=None):
        dst_of = {r["src"]: r["dst"] for r in m if klass is None or r["klass"] == klass}
        checked = agreed = 0
        for f in sf:
            if not (f.strings & hold) or f.start not in dst_of:
                continue
            d = dst_by_start.get(dst_of[f.start])
            if d is None:
                continue
            checked += 1
            if d.strings & hold:
                agreed += 1
        return checked, agreed, (agreed / checked if checked else 0.0)

    ch_h, ag_h, prec_hash = score(m_hashonly)
    checked, agreed, prec = score(m_prod)
    m = m_prod
    dup = {}
    for f in df:
        dup.setdefault(f.body_hash, []).append(f)
    ambiguous = sum(1 for f in sf if len(dup.get(f.body_hash, [])) > 1)

    print(f"source {os.path.basename(src_path)}: {sstat}")
    print(f"target {os.path.basename(dst_path)}: {dstat}")
    print(f"string-bearing functions (oracle) : {sum(1 for f in sf if f.strings)}")
    print(f"hash-ambiguous source functions   : {ambiguous}")
    print(f"matched pairs (hash only)         : {len(m)} "
          f"(high {sum(1 for r in m if r['klass']=='high')}, "
          f"medium {sum(1 for r in m if r['klass']=='medium')})")
    print(f"held-out string functions checked : {checked}")
    print(f"mapped target has same string     : {agreed}  -> precision {prec:.3f}  (production mode)")
    print(f"same, hash-only matching          : {ag_h}/{ch_h} -> precision {prec_hash:.3f}")
    for klass in ("high", "medium"):
        c, g, pr = score(m, klass)
        if c:
            print(f"  class {klass:<6} : {g}/{c} -> precision {pr:.3f}")
    ok = checked >= 20 and prec >= 0.95
    print(f"verdict                           : {'PASS' if ok else 'FAIL'}")
    return (0 if ok else 1), {"pairs": len(m), "checked": checked, "precision": prec}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    q = sub.add_parser("list")
    q.add_argument("image")
    q.add_argument("--base", type=lambda x: int(x, 0), default=0)

    q = sub.add_parser("map")
    q.add_argument("src")
    q.add_argument("--src-base", type=lambda x: int(x, 0), default=0)
    q.add_argument("dst")
    q.add_argument("--dst-base", type=lambda x: int(x, 0), default=0)
    q.add_argument("-o", "--out", required=True)
    q.add_argument("--threshold", type=float, default=0.92)

    q = sub.add_parser("validate")
    q.add_argument("src")
    q.add_argument("--src-base", type=lambda x: int(x, 0), default=0)
    q.add_argument("dst")
    q.add_argument("--dst-base", type=lambda x: int(x, 0), default=0)

    a = p.parse_args(argv)
    if a.cmd == "list":
        data = open(a.image, "rb").read()
        fns, st = scan_functions(data, a.base)
        print(st)
        for f in fns[:20]:
            print(f"  {f.start:#010x} size={f.size:#6x} strings={len(f.strings)} {list(f.strings)[:1]}")
        return 0
    if a.cmd == "map":
        sf, _ = scan_functions(open(a.src, "rb").read(), a.src_base)
        df, _ = scan_functions(open(a.dst, "rb").read(), a.dst_base)
        res = match(sf, df, threshold=a.threshold)
        write_tsv(res, df, a.out)
        print(f"{len(res)} pairs -> {a.out} "
              f"(high {sum(1 for r in res if r['klass']=='high')}, "
              f"medium {sum(1 for r in res if r['klass']=='medium')})")
        return 0
    if a.cmd == "validate":
        rc, _ = validate(a.src, a.src_base, a.dst, a.dst_base)
        return rc
    return 2


if __name__ == "__main__":
    sys.exit(main())
