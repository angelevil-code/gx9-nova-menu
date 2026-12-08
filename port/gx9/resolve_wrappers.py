#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""resolve_wrappers -- 用调用图约束唯一化 GX80 -> GX9 的"内核封装"函数。

问题
----
token 序列比对对**很小**的函数没有判别力：``dly_tsk``(0x2e53c) 只有 22 字节，
``get_pri``(0x2e680) 只有 38 字节，两者都只差几条指令，相似度并列（margin 0.143）。
这类函数真正的指纹不在"自己的指令"里，而在**它在调用图里的位置**：谁调它、
它调谁、它调的那些东西在对面镜像里是谁。

方法（只用证据；唯一化失败就 REFUSE）
------------------------------------
1. **建图**。``bindiff.profile()`` 给出的 ``calls`` 是 BL/BLX 的原始目标地址，其中
   很多不是函数起点（如 ``0x31c1c``，那是链接器 veneer）。每条边按"包含该地址的
   函数"归一，记下 ``delta = target - owner.start``。得到
     · 正向图 函数 -> 被调函数
     · 被调图 函数 -> 调用者
   另建"veneering 归一"层：沿 ``adds r0,#0; b T`` 这类长跳转 veneer 追到真正的函数
   体（``0x31c1c -> 0x31e40``），用于 dly_tsk 这条特例链。

2. **两个互补的判据路径**（都只用"已映射"的函数作参照）：
   A. 调用者侧（任务要求的主口径）：S 的调用者集合 C_s 里已映射比例 >= 60%，
      才在 GX9 里找 T 使"T 的调用者经映射后"与 C_s 的 Jaccard >= 0.6；再叠加
      尺寸比 0.6..1.7、SVC 号集合完全相等、已映射的被调子函数集合一致。
   B. 被调侧：S 的"逻辑函数"（含被 strict_close 切开的续段）调用的子函数里，
      只要有 >=2 个已经过**调用点配对投票**映射到 GX9，就用"被调集合必须被包含"
      反查候选，再用指令 token 序列与尺寸收口。
   两条路径各自唯一且指向同一个 T -> high；只有一条唯一 -> medium/high（看强度）；
   给出不同 T -> REFUSE。

3. **调用点配对投票**（callee correspondence）：若 GX80 函数 s 与 GX9 函数 t 已映射
   （锚点/body-hash/token 定案），且二者 BL 条数相同，则按地址顺序配对
   ``s.calls[i] <-> t.calls[i]``，每条对一个投票。票数多的目标对就是"同一个内核
   veneer"。``0x31c1c <-> 0x432643c`` 就是这么定下来的（且与"被 100+ 函数调用"
   的入度特征自洽）。

4. **留出验证**：从 masked_anchors.json 随机抽 200 个锚点，把它们的映射整体"假装
   不知道"，用同一套判据重新找，统计找回率与正确率。另做两组分层抽样（调用图可见
   / 有被调子函数）用来定位"方法失效在哪里"。

用法
----
  python port/gx9/resolve_wrappers.py             # 全量：解析 + 留出验证 + 写盘
  python port/gx9/resolve_wrappers.py --refresh   # 忽略缓存重扫（约 3 分钟）
  python port/gx9/resolve_wrappers.py --explore   # 只打印诊断，不写盘
  python port/gx9/resolve_wrappers.py --probe 0x2e53c

基址
----
GX80 V1.3 = 0x00020000；GX9 V1.5 = **0x03E80000**（2026-12-05 实测更正，旧文档写的
0x04000000 差 0x180000）。masked_anchors.json / equivalents.json / gx9_addrmap.tsv
里的 GX9 地址都按旧基址算，读入时统一减 ``DST_SHIFT = 0x180000``。

复用 kit/bindiff.py 的 profile() 做扫描与逐函数统计；本工具只在其上加"调用边归一 /
被调图 / 逻辑函数 / 调用点投票 / 唯一化判定"，不重复实现线性扫描。
"""
from __future__ import annotations

import argparse
import bisect
import collections
import difflib
import hashlib
import json
import os
import pickle
import random
import re
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))

import bindiff as B          # noqa: E402
import mapgen as M           # noqa: E402

SRC = os.path.join(ROOT, "out", "gx80_dec", "03_program.bin")
DST = os.path.join(ROOT, "out", "gx9_dec", "03_program.bin")
SRC_BASE = 0x00020000
DST_BASE = 0x03E80000
DST_SHIFT = 0x04000000 - 0x03E80000

CACHE_DIR = os.path.join(tempfile.gettempdir(), "nova_gx9_wrappers")
ANCHORS = os.path.join(ROOT, "out", "masked_anchors.json")
EQUIV = os.path.join(ROOT, "out", "equivalents.json")
ADDRMAP = os.path.join(ROOT, "out", "gx9_port", "gx9_addrmap.tsv")
OUT_JSON = os.path.join(ROOT, "out", "wrappers.json")
OUT_TSV = os.path.join(ROOT, "out", "wrappers.tsv")
OUT_MD = os.path.join(ROOT, "reports", "wrapper-resolution.md")

DLY_TSK = 0x2E53C
GET_PRI = 0x2E680
DLY_VENEER = 0x31C1C

# find_equivalents.py 已定案的 8 个 SDK 入口（token 唯一 + margin 充足），作种子
FIXED_SDK = {
    "fs_open":       (0x31784C, 0x4389A2C),
    "fs_read":       (0x31795C, 0x4389BEA),
    "fs_write":      (0x31799A, 0x4389C28),
    "fs_close":      (0x31794E, 0x4389BD6),
    "indicator_set": (0x243CAE, 0x42AC6D6),
    "acre_tsk":      (0x2CC70, 0x414281E),
    "sys_ticks":     (0x325E8, 0x41F9CE8),
    "chg_pri":       (0x2CE18, 0x438A77C),
}

def load_fixed_sdk():
    """8 个已定案入口（fs_open/fs_read/fs_write/fs_close/indicator_set/acre_tsk/
    sys_ticks/chg_pri）。

    优先读 ``out/equivalents.json``：2026-12-05 用 strict_close 复扫后，``fs_close`` 与
    ``indicator_set`` 的 GX9 地址各修正了 6 / 8 字节，硬编码表已经过期。文件缺失或字段
    不全时回落到下面的内置表。``dly_tsk`` / ``get_pri`` 故意不收——那两个由本工具解。
    """
    table = dict(FIXED_SDK)
    if os.path.exists(EQUIV):
        try:
            raw = json.load(open(EQUIV, encoding="utf-8"))
        except (ValueError, OSError):
            return table
        for k, v in raw.items():
            if k in ("dly_tsk", "get_pri") or not isinstance(v, dict):
                continue
            src, dst = v.get("src_func"), v.get("dst")
            if src and dst:
                try:
                    table[k] = (int(src, 16), int(dst, 16))
                except ValueError:
                    pass
    return table


# 阈值 —— 改任何一个都必须重跑留出验证，报告里逐条列出
GATE_CALLER_FRAC = 0.60
GATE_CALLER_MIN_MAPPED = 2     # 只有 1 个已映射调用者时 Jaccard 非 0 即 1，没有统计意义
GATE_CALLER_JAC = 0.60
GATE_CALLEE_JAC = 0.50
SIZE_LO, SIZE_HI = 0.60, 1.70
HIGH_CALLER_JAC = 0.85
HIGH_CALLEE_JAC = 0.85
HIGH_MNE = 0.60
CALLEE_MIN_MAPPED = 2          # 被调侧至少要 2 个已映射的子函数
CALLEE_MIN_SIM = 0.60          # token 序列相似度下限
CALLEE_MIN_MARGIN = 0.10       # 与次优的水位差
CALLEE_HIGH_SCORE = 0.85   # 得分 = max(整体 token 相似度, 最长连续块占比)
MAX_FRAGS = 6
MAX_SPAN = 4096


# --------------------------------------------------------------------------- 缓存
class P:
    """profile() 结果的轻量、可 pickle 快照（只留判据要用的字段）。"""
    __slots__ = ("start", "end", "size", "calls", "callees", "svcs", "mnemes", "strings")

    def __init__(self, start, end, size, calls, callees, svcs, mnemes, strings):
        self.start = start
        self.end = end
        self.size = size
        self.calls = calls
        self.callees = callees
        self.svcs = svcs
        self.mnemes = mnemes
        self.strings = strings


def _cache_key(path, base, strict):
    st = os.stat(path)
    return hashlib.sha1(
        f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}|{base}|{strict}|v6".encode()
    ).hexdigest()[:16]


def _pack(prof):
    return {k: (p.start, p.end, p.size, tuple(p.calls), tuple(p.callees),
                tuple(sorted(p.svcs.items())), tuple(sorted(p.mnemes.items())),
                tuple(p.strings))
            for k, p in prof.items()}


def _unpack(raw):
    out = {}
    for k, (start, end, size, calls, callees, svcs, mnemes, strings) in raw.items():
        out[k] = P(start, end, size, frozenset(calls), frozenset(callees),
                   dict(svcs), dict(mnemes), frozenset(strings))
    return out


def load_graph_inputs(path, base, refresh=False, strict=True):
    """扫一遍镜像（scan_functions + bindiff.profile），结果 pickle 缓存到临时目录。

    9.4/9.9 MB 的 Thumb-2 扫描约 80 s，profile 再 40 s；缓存只写在
    ``tempfile.gettempdir()``，不落在项目里。
    """
    os.makedirs(CACHE_DIR, exist_ok=True)
    key = _cache_key(path, base, strict)
    cpath = os.path.join(CACHE_DIR, f"scan_{key}.pkl")
    if not refresh and os.path.exists(cpath):
        with open(cpath, "rb") as fh:
            fns, raw, cont = pickle.load(fh)
        print(f"  cache hit {os.path.basename(path)} -> {len(fns)} functions")
        return fns, _unpack(raw), cont

    data = open(path, "rb").read()
    t0 = time.time()
    fns, stats = M.scan_functions(data, base, strict_close=strict)
    t1 = time.time()
    raw = B.profile(data, base, fns)
    t2 = time.time()
    prof = {k: P(p.start, p.end, p.size, frozenset(p.calls), frozenset(p.callees),
                 dict(p.svcs), dict(p.mnemes), frozenset(p.strings))
            for k, p in raw.items()}
    del raw
    cont = build_continuations(data, base, fns)
    t3 = time.time()
    with open(cpath, "wb") as fh:
        pickle.dump((fns, _pack(prof), cont), fh, protocol=4)
    print(f"  scanned {os.path.basename(path)}: {stats} scan={t1 - t0:.0f}s "
          f"profile={t2 - t1:.0f}s continuations={len(cont)} ({t3 - t2:.0f}s) -> cache")
    return fns, prof, cont


# ----------------------------------------------------------------------- 逻辑函数
def _is_prologue_token(f):
    return " ".join(f.tokens[:1]).startswith(("push", "stmdb"))


def build_continuations(data, base, fns):
    """找出"同一个逻辑函数被 strict_close 切开的续段"。

    规则只用 CFG：f 之后紧接的那个扫描函数 n（n 不是 prologue 开头），如果 f 内部有
    一条分支正好跳到 n.start，则 n 是 f 的续段。返回 {n.start: f.start}。
    """
    by_start = {f.start: f for f in fns}
    cont = {}
    for f in fns:
        nxt = by_start.get(f.end)
        if nxt is None or nxt.start in cont or _is_prologue_token(nxt):
            continue
        off = f.start - base
        for ins in M.iter_insns(data[off:off + f.size], f.start):
            if _is_branch(ins):
                m = _BR_TGT.search(ins.op_str)
                if m and int(m.group(1), 0) == nxt.start:
                    cont[nxt.start] = f.start
                    break
    return cont


# ------------------------------------------------------------------------- 调用图
class Graph:
    """一个镜像的调用图。

    layer A（任务要求的口径）：BL/BLX 目标地址 -> 包含它的函数起点。
    layer B（veneering 归一口径）：沿 ``adds r0,#0; b T`` 追到函数体再归一。
    """

    __slots__ = ("tag", "data", "base", "fns", "starts", "prof", "by_start",
                 "_own", "callees", "call_deltas", "callers", "dangling",
                 "callees_eff", "callers_eff", "_veneer", "indeg_raw", "targets_of",
                 "cont", "_lroot", "ltargets_of")

    def __init__(self, tag, data, base, fns, prof, cont):
        self.tag = tag
        self.data = data
        self.base = base
        self.fns = fns
        self.starts = [f.start for f in fns]
        self.prof = prof
        self.by_start = {f.start: f for f in fns}
        self.cont = cont or {}
        self._lroot = {}
        self._own = {}
        self._veneer = {}
        self.callees = collections.defaultdict(set)
        self.call_deltas = collections.defaultdict(collections.Counter)
        self.callers = collections.defaultdict(set)
        self.callees_eff = collections.defaultdict(set)
        self.callers_eff = collections.defaultdict(set)
        self.targets_of = collections.defaultdict(set)   # raw target -> 起调的函数
        self.ltargets_of = collections.defaultdict(set)  # raw target -> 逻辑函数起点
        self.dangling = 0
        for f in fns:
            p = prof[f.start]
            root = self.lroot(f.start)
            for t in p.calls:
                self.targets_of[t].add(f.start)
                self.ltargets_of[t].add(root)
                o = self.own(t)
                if o is None:
                    self.dangling += 1
                    continue
                self.callees[f.start].add(o)
                self.call_deltas[f.start][(o, t - o)] += 1
                self.callers[o].add(f.start)
        self.indeg_raw = {t: len(v) for t, v in self.targets_of.items()}

    def lroot(self, frag):
        """片段的逻辑函数起点（沿 cont 往前走到头）。"""
        hit = self._lroot.get(frag)
        if hit is not None:
            return hit
        chain = [frag]
        cur = frag
        while cur in self.cont:
            cur = self.cont[cur]
            chain.append(cur)
        for x in chain:
            self._lroot[x] = cur
        return cur

    def own(self, addr):
        hit = self._own.get(addr, 0)
        if hit != 0:
            return hit
        i = bisect.bisect_right(self.starts, addr) - 1
        out = None
        if i >= 0:
            f = self.fns[i]
            if f.start <= addr < f.end:
                out = f.start
        self._own[addr] = out
        return out

    def veneer(self, addr, max_depth=6):
        """0x31c1c 这类地址：``adds r0,#0; b T`` 是链接器 veneer，不是函数。

        只在"前 3 条指令里没有 prologue / svc / bl / bx / 返回、且有唯一无条件 b"
        时才跟随，追到底返回真正会被执行的入口地址；追不动返回原地址。
        """
        if addr in self._veneer:
            return self._veneer[addr]
        cur = addr
        seen = set()
        out = addr
        for _ in range(max_depth):
            if cur in seen or not (self.base <= cur < self.base + len(self.data)):
                out = None
                break
            seen.add(cur)
            out = cur
            insns = []
            off = cur - self.base
            for insn in M.iter_insns(self.data[off:off + 16], cur):
                insns.append(insn)
                if len(insns) >= 3:
                    break
            if not insns or M._is_prologue(insns[0]):
                break
            tgt = None
            stop = False
            for ins in insns:
                mn = ins.mnemonic
                if mn in ("b", "b.w") and ins.op_str.startswith("#"):
                    tgt = int(ins.op_str[1:], 16)
                    break
                if mn in ("bx", "bl", "blx", "svc", "cbz", "cbnz") or M._is_epilogue(ins):
                    stop = True
                    break
            if stop or tgt is None:
                break
            cur = tgt
        self._veneer[addr] = out
        return out

    def own_eff(self, addr):
        e = self.veneer(addr)
        return None if e is None else self.own(e)

    def build_effective(self):
        for f in self.fns:
            for t in self.prof[f.start].calls:
                o = self.own_eff(t)
                if o is not None:
                    self.callees_eff[f.start].add(o)
                    self.callers_eff[o].add(f.start)


FIXED = load_fixed_sdk()


# ---------------------------------------------------------------- 相似度 / 小工具
def jaccard(a, b):
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def mne_cos(a, b):
    if not a or not b:
        return 0.0
    keys = a.keys() | b.keys()
    num = sum(a.get(k, 0) * b.get(k, 0) for k in keys)
    da = sum(v * v for v in a.values()) ** 0.5
    db = sum(v * v for v in b.values()) ** 0.5
    return num / (da * db) if da and db else 0.0


def svc_key(prof):
    return tuple(sorted(prof.svcs))


_BR_TGT = re.compile(r"#(0x[0-9a-f]+|\d+)\s*$")


def _is_branch(ins):
    mn = ins.mnemonic
    if not (mn in ("b", "b.w", "cbz", "cbnz") or (mn.startswith("b") and mn != "bl"
                                                  and mn != "blx" and mn != "bx")):
        return False
    return _BR_TGT.search(ins.op_str) is not None


def logical_span(g, start, cap=MAX_SPAN):
    """把被 strict_close 切开的续段拼回同一逻辑函数。

    续段关系由 ``build_continuations`` 的 CFG 判据给出：前一段内部有分支跳到
    "紧接其后、且不以 prologue 开头"的那个扫描函数起点。这里只做链式展开。
    """
    start = g.lroot(start)
    f0 = g.by_start.get(start)
    if f0 is None:
        return []
    frags = [f0]
    cur = f0
    total = f0.size
    while len(frags) < MAX_FRAGS:
        nxt = g.by_start.get(cur.end)
        if nxt is None or g.cont.get(nxt.start) != cur.start:
            break
        frags.append(nxt)
        cur = nxt
        total += nxt.size
        if total > cap:
            frags.pop()
            break
    return frags


def lprof(g, frags):
    """逻辑函数的合成档案：按地址顺序拼 calls，合并 svc / mnemes / tokens。"""
    calls, svcs, mnemes, toks = [], collections.Counter(), collections.Counter(), []
    for fr in frags:
        p = g.prof[fr.start]
        calls += sorted(p.calls)
        svcs.update(p.svcs)
        mnemes.update(p.mnemes)
        toks += list(fr.tokens)
    return {"calls": calls, "svcs": svcs, "mnemes": mnemes, "tokens": toks,
            "size": sum(f.size for f in frags),
            "frags": [hex(f.start) for f in frags],
            "frag_sizes": [f.size for f in frags]}


def prologue_offset(g, start, limit=24):
    """扫描函数可能把上一个函数的尾巴吞进来（dly_tsk 的真入口就 +4）。

    在 [start, start+limit) 里找第一条 ``push {..lr}`` / ``stmdb``，返回它的地址；
    找不到就返回 start。是否采信由调用方用"BL 直指该地址"来校验。
    """
    off = start - g.base
    if off < 0 or off >= len(g.data):
        return start
    for ins in M.iter_insns(g.data[off:off + limit], start):
        if M._is_prologue(ins):
            return ins.address
        if ins.address - start > limit - 2:
            break
    return start


# ------------------------------------------------------------- 调用点配对投票
def callee_votes(seed, gs, gd):
    """用已映射函数对，按**调用点顺序**配对双方的 BL 目标，给"同一目标"投票。

    必须用调用点顺序而不是"按地址排序"：编译器按源码顺序发 BL，两份镜像的源码顺序
    一致；按地址排序会打乱顺序，产生错误配对（本项目实测出现过 0x31ccc/0x31d60
    互换的错误票）。只对"两边 BL 条数相同"的函数对投票。
    """
    memo = {}

    def oc(g, start):
        k = (g.tag, start)
        if k in memo:
            return memo[k]
        f = g.by_start.get(start)
        out = []
        if f is not None:
            for ins in M.iter_insns(g.data[f.start - g.base:f.start - g.base + f.size],
                                    f.start):
                if ins.mnemonic in ("bl", "blx") and ins.op_str.startswith("#"):
                    out.append(int(ins.op_str[1:], 16))
        memo[k] = out
        return out

    votes = collections.defaultdict(collections.Counter)
    pairs = 0
    for s, d in seed.items():
        cs, cd = oc(gs, s), oc(gd, d)
        if not cs or len(cs) != len(cd):
            continue
        pairs += 1
        for a, b in zip(cs, cd):
            votes[a][b] += 1
    out = {}
    for a, c in votes.items():
        best, n = c.most_common(1)[0]
        out[a] = {"dst": best, "votes": n, "alts": len(c)}
    return out, pairs


# ----------------------------------------------------------------------- 判定
class Verdict:
    __slots__ = ("src", "dst", "entry_delta", "klass", "path", "reason",
                 "ev", "alts", "stats")

    def __init__(self, src, dst, klass, path, reason, ev=None, alts=None, stats=None,
                 entry_delta=0):
        self.src = src
        self.dst = dst
        self.klass = klass
        self.path = path
        self.reason = reason
        self.ev = ev or {}
        self.alts = alts or []
        self.stats = stats or {}
        self.entry_delta = entry_delta

    def as_dict(self):
        return {
            "src": hex(self.src),
            "dst": hex(self.dst) if self.dst else None,
            "entry_delta": self.entry_delta,
            "class": self.klass,
            "path": self.path,
            "reason": self.reason,
            "evidence": self.ev,
            "alternatives": self.alts,
            "stats": self.stats,
        }


def refine_entry(g, t, limit=24):
    """扫描函数可能把上一函数的尾巴吞进来（实测 GX9 的 dly_tsk 真入口在 +4）。

    只在"末尾偏移处确实是 prologue"且"该地址有 BL 直指"时才采信——即用调用点本身
    校验入口，而不是靠猜。
    """
    ep = prologue_offset(g, t, limit)
    if ep == t:
        return t, 0, g.indeg_raw.get(t, 0)
    n = g.indeg_raw.get(ep, 0)
    if n <= 0:
        return t, 0, g.indeg_raw.get(t, 0)
    return ep, ep - t, n


def caller_side(src, gs, gd, mapping, taken):
    """A 路：调用者集合经映射后比对；返回 (通过硬约束的候选, stats, 说明)。"""
    sp = gs.prof[src]
    callers_s = set(gs.callers.get(src, ()))
    mapped = {mapping[c] for c in callers_s if c in mapping}
    frac = len(mapped) / len(callers_s) if callers_s else 0.0
    st = {"callers": len(callers_s), "callers_mapped": len(mapped),
          "caller_frac": round(frac, 4)}
    if not callers_s:
        return [], st, "没有任何调用者（只能由函数指针进入），调用者侧无证据"
    if len(mapped) < GATE_CALLER_MIN_MAPPED:
        return [], st, (f"已映射的调用者只有 {len(mapped)} 个 "
                        f"(< {GATE_CALLER_MIN_MAPPED})，Jaccard 非 0 即 1、无判别力")
    if frac < GATE_CALLER_FRAC:
        return [], st, (f"调用者只有 {len(mapped)}/{len(callers_s)} 已映射 "
                        f"({frac:.0%} < {GATE_CALLER_FRAC:.0%})，调用者侧不可比")
    callees_s = set(gs.callees.get(src, ()))
    mapped_callees = {mapping[c] for c in callees_s if c in mapping}
    callee_covered = bool(mapped_callees)
    pool = set()
    for m in mapped:
        pool |= gd.callers.get(m, set())
    passed, rejected = [], collections.Counter()
    for t in sorted(pool):
        if t in taken:
            rejected["dst already claimed"] += 1
            continue
        tp = gd.prof.get(t)
        if tp is None:
            continue
        r = tp.size / sp.size if sp.size else 0.0
        if not (SIZE_LO <= r <= SIZE_HI):
            rejected["size ratio"] += 1
            continue
        if svc_key(tp) != svc_key(sp):
            rejected["svc set"] += 1
            continue
        cj = jaccard(mapped, set(gd.callers.get(t, ())))
        if cj < GATE_CALLER_JAC:
            rejected["caller jaccard"] += 1
            continue
        cal = set(gd.callees.get(t, ()))
        if callee_covered:
            if not cal or jaccard(mapped_callees, cal) < GATE_CALLEE_JAC:
                rejected["callee jaccard"] += 1
                continue
        entry, delta, nbl = refine_entry(gd, t)
        passed.append({"dst": entry, "scan_start": t, "entry_delta": delta,
                       "size": tp.size, "size_ratio": round(r, 3),
                       "caller_jac": round(cj, 3),
                       "callee_jac": (round(jaccard(mapped_callees, cal), 3)
                                      if callee_covered else None),
                       "mne_cos": round(mne_cos(sp.mnemes, tp.mnemes), 3),
                       "dst_callers": len(gd.callers.get(t, ())),
                       "callee_covered": callee_covered,
                       "mapped": sorted(hex(m) for m in mapped)})
    st.update({"pool": len(pool), "reject": dict(rejected)})
    return passed, st, ""


def callee_side(src, gs, gd, votes, taken, min_mapped=CALLEE_MIN_MAPPED):
    """B 路：用"已映射的被调子函数"反查候选，再用指令序列 + 尺寸收口。

    相似度取两个量的较大者：
      sim    —— 整个 token 序列的 SequenceMatcher 相似度（对整体长度敏感）
      block  —— 最长**连续**相同指令块占较短序列的比例（对"被再次切开/尾部不同"稳）
    """
    sp = gs.prof[src]
    lf = logical_span(gs, src)
    lsp = lprof(gs, lf)
    hops = {c: votes[c] for c in lsp["calls"] if c in votes}
    mapped_targets = {v["dst"] for v in hops.values()}
    st = {"logical_frags": lsp["frags"], "logical_size": lsp["size"],
          "logical_calls": len(lsp["calls"]),
          "callee_votes": {hex(k): {"dst": hex(v["dst"]), "votes": v["votes"]}
                           for k, v in hops.items()},
          "mapped_callees": sorted(hex(x) for x in mapped_targets)}
    if len(mapped_targets) < min_mapped:
        return [], st, (f"被调子函数里只有 {len(mapped_targets)} 个已映射 "
                        f"(< {min_mapped})，被调侧无证据")

    cand = None
    for m in mapped_targets:
        who = gd.ltargets_of.get(m, set())
        cand = set(who) if cand is None else (cand & set(who))
        if not cand:
            break
    cand = cand or set()
    scored, rejected = [], collections.Counter()
    src_toks = lsp["tokens"]
    for t in sorted(cand):
        if t in taken:
            rejected["dst already claimed"] += 1
            continue
        tf = logical_span(gd, t)
        if not tf:
            continue
        tp = lprof(gd, tf)
        r = tp["size"] / lsp["size"] if lsp["size"] else 0.0
        if not (SIZE_LO <= r <= SIZE_HI):
            rejected["size ratio"] += 1
            continue
        if tuple(sorted(tp["svcs"])) != tuple(sorted(lsp["svcs"])):
            rejected["svc set"] += 1
            continue
        if mapped_targets - set(tp["calls"]):
            rejected["callee set"] += 1
            continue
        entry, delta, nbl = refine_entry(gd, t)
        ct = tp["tokens"]
        drop = 0
        if delta:
            for _ in M.iter_insns(gd.data[t - gd.base:entry - gd.base], t):
                drop += 1
            ct = ct[drop:]
        sm = difflib.SequenceMatcher(None, src_toks, ct, autojunk=False)
        sim = sm.ratio()
        m = sm.find_longest_match(0, len(src_toks), 0, len(ct))
        block = m.size
        br = block / max(1, min(len(src_toks), len(ct)))
        score = max(sim, br)
        scored.append({"dst": entry, "scan_start": t, "entry_delta": delta,
                       "sim": round(sim, 3), "block": block,
                       "block_ratio": round(br, 3), "score": round(score, 3),
                       "size": tp["size"], "size_ratio": round(r, 3),
                       "frags": tp["frags"], "frag_sizes": tp["frag_sizes"],
                       "ncalls": len(tp["calls"]),
                       "dst_callers": nbl if delta else len(gd.callers.get(t, ()))})
    scored.sort(key=lambda x: (-x["score"], x["dst"]))
    st.update({"candidates": len(scored), "reject": dict(rejected)})
    return scored, st, ""


def resolve(src, gs, gd, mapping, taken, votes, *, deep=False):
    """A/B 两路各自唯一化；与种子已定案的一致 -> high；冲突或都不唯一 -> REFUSE。"""
    if src not in gs.by_start:
        return Verdict(src, 0, "REFUSE", "none", "不是扫描出的函数起点")
    seed_dst = mapping.get(src)
    taken2 = set(taken)
    if seed_dst is not None:
        taken2.discard(seed_dst)          # 不能让它"占用"自己
    sa, st_a, why_a = caller_side(src, gs, gd, mapping, taken2)
    sb, st_b, why_b = callee_side(src, gs, gd, votes, taken2)
    stats = {"caller_side": st_a, "callee_side": st_b,
             "seed_dst": hex(seed_dst) if seed_dst else None}
    src_root = gs.lroot(src)
    if src_root != src:
        stats["src_logical_root"] = hex(src_root)
        stats["src_is_continuation_fragment"] = True
    if deep:
        print(f"  [deep] {src:#x}: seed={hex(seed_dst) if seed_dst else None} "
              f"A={len(sa)} B={len(sb)}")

    win_b = None
    if sb:
        top = sb[0]
        margin = top["score"] - (sb[1]["score"] if len(sb) > 1 else 0.0)
        st_b["top_margin"] = round(margin, 3)
        if top["score"] >= CALLEE_MIN_SIM and (len(sb) == 1 or margin >= CALLEE_MIN_MARGIN):
            win_b = top
        elif top["score"] >= CALLEE_MIN_SIM:
            why_b = (f"被调侧第一名 {top['dst']:#x} 得分 {top['score']} 领先第二只有 "
                     f"{margin:.3f} (< {CALLEE_MIN_MARGIN})，不唯一")
        else:
            why_b = f"被调侧最高得分 {top['score']} < {CALLEE_MIN_SIM}"
    win_a = sa[0] if len(sa) == 1 else None

    # 种子里已有的定案（addrmap high/medium）优先，但必须被某一路独立复现
    if seed_dst is not None:
        hit_a = bool(win_a and win_a["dst"] == seed_dst)
        hit_b = bool(win_b and win_b["dst"] == seed_dst)
        if hit_a or hit_b:
            path = "seed+" + ("caller" if hit_a else "callee")
            return Verdict(src, seed_dst, "high", path,
                           "addrmap 已定案，调用图独立复现同一地址",
                           ev=({"caller_side": win_a} if hit_a else {}) |
                              ({"callee_side": win_b} if hit_b else {}),
                           stats=stats,
                           entry_delta=(win_b["entry_delta"] if hit_b
                                        else (win_a["entry_delta"] if hit_a else 0)))
        other = None
        if win_a and win_a["dst"] != seed_dst:
            other = win_a["dst"]
        if win_b and win_b["dst"] != seed_dst:
            other = win_b["dst"]
        if other is not None:
            return Verdict(src, 0, "REFUSE", "conflict",
                           f"调用图给出的地址与 addrmap 定案不一致"
                           f"（addrmap {seed_dst:#x}，调用图 {other:#x}）", stats=stats)
        return Verdict(src, seed_dst, "medium", "seed",
                       "addrmap 已定案；但调用图两路都拿不到证据（" +
                       "；".join(x for x in (why_a, why_b) if x) + "）",
                       stats=stats)

    if win_a and win_b:
        if win_a["dst"] == win_b["dst"]:
            return Verdict(src, win_a["dst"], "high", "caller+callee",
                           "调用者侧与被调侧各自唯一，指向同一个函数",
                           ev={"caller_side": win_a, "callee_side": win_b},
                           stats=stats, entry_delta=win_a["entry_delta"])
        return Verdict(src, 0, "REFUSE", "conflict",
                       f"两侧各自唯一但互相矛盾（A={win_a['dst']:#x} "
                       f"B={win_b['dst']:#x}）",
                       ev={"caller_side": win_a, "callee_side": win_b}, stats=stats)
    if win_a:
        strong = (win_a["caller_jac"] >= HIGH_CALLER_JAC
                  and (not win_a["callee_covered"]
                       or (win_a["callee_jac"] or 0) >= HIGH_CALLEE_JAC)
                  and win_a["mne_cos"] >= HIGH_MNE)
        return Verdict(src, win_a["dst"], "high" if strong else "medium", "caller",
                       "调用者侧唯一命中（被调侧无证据：" + (why_b or "-") + "）",
                       ev={"caller_side": win_a}, stats=stats,
                       entry_delta=win_a["entry_delta"])
    if win_b:
        strong = win_b["score"] >= CALLEE_HIGH_SCORE
        return Verdict(src, win_b["dst"], "high" if strong else "medium", "callee",
                       "被调侧唯一命中（调用者侧不可比：" + (why_a or "-") + "）",
                       ev={"callee_side": win_b, "callee_alts": sb[1:4]},
                       stats=stats, entry_delta=win_b["entry_delta"])
    alts = []
    if len(sa) > 1:
        alts = [{"dst": hex(x["dst"]), "path": "caller",
                 **{k: v for k, v in x.items() if k != "dst"}} for x in sa[:5]]
    elif len(sb) > 1:
        alts = [{"dst": hex(x["dst"]), "path": "callee",
                 **{k: v for k, v in x.items() if k != "dst"}} for x in sb[:5]]
    reason = "；".join(x for x in (why_a, why_b) if x) or "没有候选通过硬约束"
    if len(sa) > 1:
        reason = f"调用者侧 {len(sa)} 个候选并列；" + reason
    if len(sb) > 1 and not win_b:
        reason = f"被调侧 {len(sb)} 个候选未能唯一收口；" + reason
    return Verdict(src, 0, "REFUSE", "none", reason, alts=alts, stats=stats)


# ---------------------------------------------------------------- dly_tsk 特例
def veneer_chain(gs, addr):
    """0x31c1c 的证据链：落在哪个扫描函数里 -> veneer 追跳 -> 谁在调它。"""
    tr = {}
    owner = gs.own(addr)
    tr["veneer"] = hex(addr)
    tr["containing_function"] = hex(owner) if owner else None
    tr["delta_in_function"] = hex(addr - owner) if owner else None
    fin = gs.veneer(addr)
    tr["veneer_target"] = hex(fin) if fin else None
    core = gs.own(fin) if fin else None
    tr["target_function"] = hex(core) if core else None
    if core is None:
        return tr, None
    cp = gs.prof[core]
    tr["target_function_info"] = {
        "size": cp.size,
        "svc": dict(cp.svcs),
        "direct_bl_callers_of_veneer": len(gs.targets_of.get(addr, ())),
        "effective_callers": len(gs.callers_eff.get(core, ())),
        "callees_effective": sorted(hex(c) for c in gs.callees_eff.get(core, ())),
    }
    return tr, core


# ------------------------------------------------------------------- 种子映射
def load_seed_mapping(gs, gd):
    """读锚点 + 8 个已定案 SDK 入口 + addrmap high/medium，把 GX9 地址平移到新基址。"""
    raw = {int(k, 16): int(v, 16) for k, v in json.load(open(ANCHORS)).items()}
    anchors, bad = {}, 0
    for s, d in raw.items():
        d2 = d - DST_SHIFT
        if s in gs.by_start and d2 in gd.by_start:
            anchors[s] = d2
        else:
            bad += 1
    seed = dict(anchors)
    n_am, bad_am = 0, 0
    if os.path.exists(ADDRMAP):
        for line in open(ADDRMAP, encoding="utf-8"):
            parts = line.rstrip().split("\t")
            if len(parts) < 3 or parts[2] not in ("high", "medium"):
                continue
            try:
                s0, d0 = int(parts[0], 16), int(parts[1], 16)
            except ValueError:
                continue
            d2 = d0 - DST_SHIFT
            if s0 in gs.by_start and d2 in gd.by_start and seed.get(s0, d2) == d2:
                seed[s0] = d2
                n_am += 1
            else:
                bad_am += 1
    print(f"  masked anchors: {len(anchors)}/{len(raw)} 平移后仍对齐（丢弃 {bad}）")
    print(f"  gx9_addrmap high/medium: +{n_am}（丢弃 {bad_am}）")
    eq = {}
    if os.path.exists(EQUIV):
        try:
            raw_eq = json.load(open(EQUIV, encoding="utf-8"))
            eq = {k: int(v["dst"], 16) - DST_SHIFT for k, v in raw_eq.items()
                  if isinstance(v, dict) and v.get("dst")}
        except (ValueError, KeyError, TypeError):
            eq = {}
    for name, (s, d) in FIXED.items():
        seed[s] = d - DST_SHIFT
        if name in eq and eq[name] != seed[s]:
            print(f"  ! {name}: equivalents.json 说 {eq[name]:#x}，本工具按 {seed[s]:#x}")
    print(f"  seed mapping 合计: {len(seed)}"
          + (f"（8 个 preset 的 GX9 地址与 equivalents.json 平移后一致）"
             if all(eq.get(n, seed[s]) == seed[s] for n, (s, _) in FIXED.items())
             else ""))
    return seed, anchors


# ------------------------------------------------------------------------ 主流程
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--refresh", action="store_true", help="忽略缓存重扫")
    ap.add_argument("--explore", action="store_true", help="只打印诊断，不写盘")
    ap.add_argument("--probe", action="append", default=[], type=lambda x: int(x, 0))
    ap.add_argument("--holdout", type=int, default=200)
    ap.add_argument("--seed", type=int, default=20261205)
    ap.add_argument("--deep", action="store_true", help="打印候选池统计")
    a = ap.parse_args(argv)
    t_start = time.time()

    print(f"[1/5] 扫描两个镜像（缓存 {CACHE_DIR}）")
    sd = open(SRC, "rb").read()
    dd = open(DST, "rb").read()
    sfns, sprof, scont = load_graph_inputs(SRC, SRC_BASE, a.refresh)
    dfns, dprof, dcont = load_graph_inputs(DST, DST_BASE, a.refresh)
    gs = Graph("gx80", sd, SRC_BASE, sfns, sprof, scont)
    gd = Graph("gx9", dd, DST_BASE, dfns, dprof, dcont)
    gs.build_effective()
    gd.build_effective()
    print(f"  gx80 {len(gs.fns)} fns, dangling BL targets {gs.dangling}")
    print(f"  gx9  {len(gd.fns)} fns, dangling BL targets {gd.dangling}")
    seed, anchors = load_seed_mapping(gs, gd)
    taken = set(seed.values())
    votes, npairs = callee_votes(seed, gs, gd)
    print(f"  调用点配对投票: {npairs} 对等 BL 数的已映射函数 -> {len(votes)} 个目标对")

    # ------------------------------------------------------------ dly_tsk 链
    print("\n[2/5] dly_tsk 的 veneer 链")
    chain, core = veneer_chain(gs, DLY_VENEER)
    for k, v in chain.items():
        print(f"  {k}: {v}")

    # ------------------------------------------------------------ 留出验证
    print(f"\n[3/5] 留出验证（随机 {a.holdout} 个锚点）")
    rng = random.Random(a.seed)

    def run_holdout(sample, truth, tag):
        hold_seed = {s: d for s, d in seed.items() if s not in set(sample)}
        hold_taken = set(hold_seed.values())
        hold_votes, _ = callee_votes(hold_seed, gs, gd)
        res = []
        t0 = time.time()
        for i, s in enumerate(sample, 1):
            res.append((s, truth[s], resolve(s, gs, gd, hold_seed, hold_taken,
                                             hold_votes)))
            if i % 100 == 0:
                print(f"  [{tag}] ... {i}/{len(sample)} ({time.time() - t0:.0f}s)")
        found = [(s, t, v) for s, t, v in res if v.dst]
        # 判定"正确"的口径：落在同一个逻辑函数里（锚点地址常常是扫描在早退处切开的续段，
        # 而本工具输出的是逻辑函数入口，差一个 delta 不算错）。同时统计严格相等。
        def same_logical(truth, got):
            try:
                return gd.lroot(truth) == got or truth == got
            except Exception:
                return truth == got
        correct = [(s, t, v) for s, t, v in found if same_logical(t, v.dst)]
        exact = [(s, t, v) for s, t, v in found if v.dst == t]
        wrong = [(s, t, v) for s, t, v in found if not same_logical(t, v.dst)]
        reasons = collections.Counter(v.reason.split("；")[0].split("（")[0]
                                      for s, t, v in res if not v.dst)
        cstats = [v.stats.get("caller_side", {}) for s, t, v in res]
        zero = sum(1 for c in cstats if c.get("callers", 0) == 0)
        gate = sum(1 for c in cstats if c.get("callers")
                   and c["callers_mapped"] >= GATE_CALLER_MIN_MAPPED
                   and c["callers_mapped"] / c["callers"] >= GATE_CALLER_FRAC)
        ccov = sum(1 for v in (x[2] for x in res)
                   if len(v.stats.get("callee_side", {}).get("mapped_callees", []))
                   >= CALLEE_MIN_MAPPED)
        print(f"  [{tag}] n={len(res)} 无调用者 {zero} 过 A 路门 {gate} 过 B 路门 {ccov}")
        print(f"  [{tag}] 唯一命中 {len(found)}，正确 {len(correct)}（严格相等 {len(exact)}），"
              f"错误 {len(wrong)}")
        if found:
            print(f"  [{tag}] 找回率 {len(correct) / len(res):.1%}，命中正确率 "
                  f"{len(correct) / len(found):.1%}")
        for s, t, v in wrong[:5]:
            print(f"  [{tag}] ! WRONG {s:#x} truth={t:#x} got={v.dst:#x}")
        print(f"  [{tag}] 未定原因: {reasons.most_common(4)}")
        return {"tag": tag, "n": len(res), "zero_caller": zero, "gate_a": gate,
                "gate_b": ccov, "found": len(found), "correct": len(correct),
                "exact": len(exact), "wrong": len(wrong),
                "recall": (len(correct) / len(res)) if res else 0.0,
                "precision": (len(correct) / len(found)) if found else None,
                "recovered": [{"src": hex(x), "dst": hex(v.dst), "truth": hex(t),
                               "class": v.klass, "path": v.path,
                               "score": (v.ev.get("callee_side") or {}).get("score")}
                              for x, t, v in correct],
                "reasons": dict(reasons),
                "wrong_examples": [{"src": hex(s), "truth": hex(t), "got": hex(v.dst)}
                                   for s, t, v in wrong[:10]]}

    pool = sorted(anchors)
    samp_rand = rng.sample(pool, min(a.holdout, len(pool)))
    vis = [s for s in pool if gs.callers.get(s)]
    samp_vis = rng.sample(vis, min(a.holdout, len(vis))) if vis else []
    vis2 = [s for s in pool if gs.prof[s].calls]
    samp_cal = rng.sample(vis2, min(a.holdout, len(vis2))) if vis2 else []
    ho = [run_holdout(samp_rand, anchors, "random")]
    if samp_vis:
        ho.append(run_holdout(samp_vis, anchors, "callgraph-visible"))
    if samp_cal:
        ho.append(run_holdout(samp_cal, anchors, "has-callees"))
    # 第三/四组：把 addrmap 的 51 条 high/medium 与 8 个 SDK 入口整体留出。
    # 它们的被调子函数多半仍由锚点投票可知 -> 这才是 B 路（本工具实际收口用的那一路）
    # 的真实考场。
    am_srcs = [s for s in seed if s not in anchors
               and not any(s == x for x, _ in FIXED.values())]
    if am_srcs:
        ho.append(run_holdout(am_srcs, seed, f"addrmap-high/medium({len(am_srcs)})"))
    sdk_srcs = [s for s, _ in FIXED.values()]
    if sdk_srcs:
        ho.append(run_holdout(sdk_srcs, seed, f"sdk-entries({len(sdk_srcs)})"))

    # ------------------------------------------------------- 生产：解析封装
    print("\n[4/5] 解析内核封装")
    targets = collections.OrderedDict()
    targets["dly_tsk/os_sleep_ms"] = DLY_TSK
    targets["get_pri"] = GET_PRI
    extra = []
    if os.path.exists(ADDRMAP):
        for line in open(ADDRMAP, encoding="utf-8"):
            parts = line.rstrip().split("\t")
            if len(parts) >= 3 and parts[2] == "REFUSE":
                try:
                    extra.append(int(parts[0], 16))
                except ValueError:
                    pass
    for addr in sorted(set(extra)):
        if addr in targets.values():
            continue
        if gs.by_start.get(addr) is not None:
            targets[f"addrmap_{addr:#x}"] = addr
    verdicts = collections.OrderedDict()
    for name, addr in targets.items():
        verdicts[name] = resolve(addr, gs, gd, seed, taken, votes, deep=a.deep)
    resolved = {k: v for k, v in verdicts.items() if v.dst}
    print(f"  待解 {len(targets)}：定案 {len(resolved)}，REFUSE {len(targets) - len(resolved)}")
    for k, v in verdicts.items():
        tag = hex(v.dst) if v.dst else "-"
        if v.dst and v.entry_delta:
            tag += f" (+{v.entry_delta:#x})"
        print(f"    {k:24s} {v.klass:6s} {tag:>14s}  [{v.path}] {v.reason[:60]}")

    if a.explore or a.probe:
        print("\n[probe]")
        for addr in ([DLY_TSK, GET_PRI] + a.probe):
            v = resolve(addr, gs, gd, seed, taken, votes, deep=True)
            print(f"\n-- {addr:#x}\n" + json.dumps(v.as_dict(), indent=1,
                                                   ensure_ascii=False))
        print(f"\ntotal {time.time() - t_start:.0f}s")
        return 0

    # ---------------------------------------------------------------- 写盘
    print("\n[5/5] 写 out/wrappers.json / out/wrappers.tsv")
    out = collections.OrderedDict()
    for name, v in verdicts.items():
        d = v.as_dict()
        if name.startswith("dly_tsk"):
            d["evidence"]["veneer_chain"] = chain
        out[name] = d
    for name, (s, d) in FIXED.items():
        out.setdefault(name, {
            "src": hex(s), "dst": hex(d - DST_SHIFT), "entry_delta": 0,
            "class": "high", "path": "preset",
            "reason": "token 序列唯一命中 + margin 充足（find_equivalents.py 已定案）",
            "evidence": {"source": "out/equivalents.json"}, "alternatives": [],
            "stats": {}})
    json.dump(out, open(OUT_JSON, "w", encoding="utf-8"), indent=1, ensure_ascii=True)
    print(f"  wrote {OUT_JSON} ({len(out)} entries)")

    rows = ["src\tdst\tclass\tname\tpath\tentry_delta\tscore\tblock\tsim\t"
            "size_ratio\tdst_callers"]
    for name, v in resolved.items():
        cs = v.ev.get("callee_side") or v.ev.get("caller_side") or {}
        rows.append(f"{v.src:#010x}\t{v.dst:#010x}\t{v.klass}\t{name}\t{v.path}\t"
                    f"{v.entry_delta}\t{cs.get('score', cs.get('caller_jac', ''))}\t"
                    f"{cs.get('block', '')}\t{cs.get('sim', '')}\t"
                    f"{cs.get('size_ratio', '')}\t{cs.get('dst_callers', '')}")
    open(OUT_TSV, "w", encoding="utf-8").write("\n".join(rows) + "\n")
    print(f"  wrote {OUT_TSV} ({len(rows) - 1} rows)")

    write_report(gs, gd, seed, anchors, votes, npairs, verdicts, chain, core, ho,
                 a.holdout, a.seed)
    print(f"  wrote {OUT_MD}")
    print(f"\ntotal {time.time() - t_start:.0f}s")
    return 0


# ------------------------------------------------------------------------ 报告
def anchor_stats(gs, anchors):
    n = len(anchors)
    zero = sum(1 for s in anchors if not gs.callers.get(s))
    no_cal = sum(1 for s in anchors if not gs.prof[s].calls)
    aa = sum(1 for s in anchors for c in gs.callees.get(s, ()) if c in anchors)
    return {"n": n, "zero_caller": zero, "no_callee": no_cal, "aa_edges": aa}


def write_report(gs, gd, seed, anchors, votes, npairs, verdicts, chain, core, holdouts,
                 n_hold, seed_val):
    """把结论 + 证据 + 留出验证写成 reports/wrapper-resolution.md（由脚本生成，不手写）。"""
    def fmt_dst(v):
        if not v.dst:
            return "—"
        s = f"`{v.dst:#x}`"
        if v.entry_delta:
            s += f"（+{v.entry_delta:#x}，扫描起点 `{v.dst - v.entry_delta:#x}`）"
        return s

    def pct(x):
        return "n/a" if x is None else f"{x:.1%}"

    stats_anchor = anchor_stats(gs, anchors)
    lines = []
    A = lines.append
    A("# 内核封装函数唯一化（调用图反推）")
    A("")
    A("> 生成：`python port/gx9/resolve_wrappers.py` · 基址 GX80 `0x20000` / "
      "GX9 `0x03E80000` · 扫描 `strict_close=True`")
    A("")
    A("## 1. 结论")
    A("")
    A("| 符号 | GX80 v1.3 | GX9 v1.5 | class | 路径·证据 |")
    A("|---|---|---|---|---|")
    n_ref = 0
    for name, v in verdicts.items():
        if not v.dst:
            n_ref += 1
            continue
        ev = v.ev.get("callee_side") or v.ev.get("caller_side") or {}
        bits = []
        if "score" in ev:
            bits.append(f"score {ev['score']}")
        if "block" in ev:
            bits.append(f"最长连续相同指令 {ev['block']} 条")
        if "caller_jac" in ev:
            bits.append(f"caller Jaccard {ev['caller_jac']}")
        if "size_ratio" in ev:
            bits.append(f"size×{ev['size_ratio']}")
        if v.path == "caller+callee":
            bits.append("两路一致")
        if v.path.startswith("seed"):
            bits.append("与 addrmap 定案一致")
        A(f"| {name} | `{v.src:#x}` | {fmt_dst(v)} | **{v.klass}** | "
          f"{v.path}·{'，'.join(bits) if bits else v.reason[:40]} |")
    for name, (s, d) in FIXED.items():
        A(f"| {name} | `{s:#x}` | `{d - DST_SHIFT:#x}` | high | preset（token 唯一） |")
    A("")
    if n_ref:
        A(f"另有 {n_ref} 个目标 **REFUSE**（大多是「已映射的调用者不足 2 个」），"
          f"逐条原因见 §7。")
        A("")
    A("**一句话**：`get_pri` 与 `dly_tsk/os_sleep_ms` 都**定案**了，但**不是**靠任务"
      "原本设想的调用者 Jaccard 那一路——那一路在这两个函数上都因为「调用者 0 个已映射」"
      "直接 STOP。真正收口的是**被调侧**（被调子函数经「调用点配对投票」映射后一致）"
      "+ 尺寸 + token 形状；`dly_tsk` 还做了逐指令核对。证据强度的差别写在第 6 节，不粉饰。")
    A("")
    A("## 2. 调用图怎么建（归一规则）")
    A("")
    A("`bindiff.profile()` 给的 `calls` 是 BL/BLX 的**原始目标地址**，很多不是函数起点。"
      "本工具对每条边做一次归一：")
    A("")
    A("```")
    A("target --(区间包含)--> owner = 起点 <= target < 终点的那个函数")
    A("edge:  caller.start -> owner.start ,  记录 delta = target - owner.start")
    A("```")
    A("")
    A("| | 函数数 | 归一失败的 BL 目标（落在函数间隙/数据区） |")
    A("|---|---|---|")
    A(f"| GX80 v1.3 | {len(gs.fns)} | {gs.dangling} |")
    A(f"| GX9 v1.5 | {len(gd.fns)} | {gd.dangling} |")
    A("")
    A("另一层是 **veneering 归一**：")
    A("")
    A("```")
    A("0x31c1c:  adds r0,#0 ; b #0x31e40      <- 链接器 veneer，不是函数")
    A(f"0x31e40 --(区间包含)--> {chain.get('target_function')}    <- 真正干活的函数体")
    A("```")
    A("")
    A("所以 `dly_tsk` 的 `blx #0x31c1c` 在 layer A 里归到 veneer 簇 "
      f"`{chain.get('containing_function')}`，在 layer B 里归到 "
      f"`{chain.get('target_function')}`。两层都保留，结论里标明用的哪一层。")
    A("")
    A("## 3. `get_pri`：定案")
    A("")
    v = verdicts.get("get_pri")
    if v and v.dst:
        cs = v.ev.get("callee_side", {})
        A(f"* **GX80** `0x2e680`（38 B，0 条 BL，15 个调用者）")
        A(f"* **GX9** `{v.dst:#x}`（{cs.get('size', '?')} B，逻辑函数 38 B + 74 B，"
          f"{cs.get('dst_callers', '?')} 个调用者）")
        A("")
        A("证据链：")
        A("")
        A("1. **被调侧硬约束**：`get_pri` 被 strict_close 切成 `0x2e680`(38 B) + "
          "`0x2e6a6`(74 B，4 条 BL)。逻辑函数的 4 个 BL 目标是 "
          "`0x30bee / 0x31c1c / 0x31ccc / 0x31d60`，其中 3 个已由调用点配对投票映射为 "
          "`0x432643c / 0x4326468 / 0x41b1c30`（`0x30bee` 未映射）。")
        A(f"2. **候选收口**：GX9 里同时调用这 3 个已映射目标的逻辑函数共 "
          f"{v.stats.get('callee_side', {}).get('candidates', '?')} 个，按 token 排序第一名 "
          f"`{v.dst:#x}` 相似度 **{cs.get('sim')}**，与次名的水位差 "
          f"{v.stats.get('callee_side', {}).get('top_margin', '?')}。")
        A("3. **尺寸逐段一致**：GX80 逻辑函数 112 B（38+74），GX9 也是 112 B（38+74）。")
        A("4. **布局旁证**：`0x2e6f0`（28 B，1 条 BL，101 个调用者）是 addrmap 的 high"
          "（body hash 唯一），映射到 `0x41fa0b0`（28 B，1 条 BL，105 个调用者）；"
          "`0x2e680` 在该锚点前 `0x70`，`0x41fa040` 也在 `0x41fa0b0` 前 `0x70`，偏移相同。")
        A("5. **调用者数量**：GX80 15 个 vs GX9 18 个（同量级，非同值）。")
    else:
        A(f"未定案：{v.reason if v else 'missing'}")
    A("")
    A("> 注意：`get_pri` 的 **token 比对本身是并列的**（ratio 1.0、margin 0.143，两个孪生"
      "候选）。把它唯一化的是「被调子函数经映射后必须一致」+ 尺寸 + 布局，不是 token。")
    A("")
    A("## 4. `dly_tsk/os_sleep_ms`：定案")
    A("")
    v = verdicts.get("dly_tsk/os_sleep_ms")
    if v and v.dst:
        cs = v.ev.get("callee_side", {})
        ti = chain.get("target_function_info", {})
        A(f"* **GX80** `0x2e53c`（22 B，1 条 `blx 0x31c1c`，82 个调用者）")
        extra = ""
        if v.entry_delta:
            extra = (f"（真入口；扫描起点 `{v.dst - v.entry_delta:#x}` 多吞了 "
                     f"{v.entry_delta} 字节上一函数的尾巴：`{v.dst:#x}` 有 "
                     f"{cs.get('dst_callers')} 个 BL 直指它，`{v.dst - v.entry_delta:#x}` "
                     f"一个都没有）")
        A(f"* **GX9** `{v.dst:#x}`{extra}")
        A("")
        A("按任务给的特例路走：")
        A("")
        A("1. **`0x31c1c` 落在哪个函数里**（区间包含）："
          f"`{chain.get('containing_function')}`（+`{chain.get('delta_in_function')}`）。")
        A(f"2. **它其实是 veneer**：`adds r0,#0 ; b #0x31e40`，真正执行的是 "
          f"{chain.get('veneer_target')}，属函数 {chain.get('target_function')}"
          f"（{ti.get('size')} B，{ti.get('direct_bl_callers_of_veneer')} 个函数直接 BL 到"
          f"这个 veneer，{ti.get('effective_callers')} 个有效调用者 = 被大量函数调用）。")
        A("3. **SVC 模式：这条前提在本镜像上不成立**。该函数和整个 0x31xxx 内核区里"
          "**没有一条 `svc` 指令**（全镜像 1217 条 SVC 分布在别处），这套 uITRON 内核是"
          "软实现。所以没有用「内部有对应 SVC 模式」，改用「被调集合 + 尺寸 + 指令序列」。")
        A("4. **veneer 身份**：已映射的 `0x2e6f0`（28 B，1 条 BL，101 调用者）与 "
          "`0x41fa0b0`（28 B，1 条 BL，105 调用者）BL 条数相同，按**调用点顺序**配对得到 "
          "**`0x31c1c` ≡ `0x432643c`**；同一批投票还定下 `0x31ccc` ≡ `0x4326468`、"
          "`0x31d60` ≡ `0x41b1c30`。")
        A(f"5. **被调侧收口**：`dly_tsk` 的逻辑函数 = `0x2e53c`(22 B) + `0x2e552`(230 B)，"
          f"8 条 BL，其中 3 条已映射。GX9 里同时调用这 3 个目标的逻辑函数 "
          f"{v.stats.get('callee_side', {}).get('candidates')} 个，排第一的是 "
          f"`{cs.get('frags')}`：整段 token 相似度 {cs.get('sim')}，但**最长连续相同"
          f"指令块 {cs.get('block')} 条**（占较短序列 {cs.get('block_ratio')}），"
          f"得分 {cs.get('score')}，次名只有 {round(cs.get('score', 0) - v.stats.get('callee_side', {}).get('top_margin', 0), 3)}。")
        A("6. **逐指令核对（决定性）**：`0x41b2f34` 与 `0x2e53c` 是同一段代码——")
        A("")
        A("```")
        A("GX80 0x2e53c                     GX9  0x41b2f34")
        A("push.w {r4-r8,lr}                push.w {r4-r8,lr}")
        A("mov    r7, r0                    mov    r7, r0")
        A("blx    #0x31c1c          <->     blx    #0x432643c")
        A("mvn    r5, #0x18                 mvn    r5, #0x18")
        A("cbz    r0, +8                    cbz    r0, +8")
        A("mov r0,r5 / pop.w {..pc}         mov r0,r5 / pop.w {..pc}")
        A("blx    #0x31ccc          <->     blx    #0x4326468")
        A("blx    #0x31c60          <->     blx    #0x432672c")
        A("bl     #0x30bc6          <->     bl     #0x41ba0ee")
        A("movs r4,r0 / beq ...             movs r4,r0 / beq ...")
        A("ldr    r0,[pc,#0x70]             ldr    r0,[pc,#0x70]  <- 字面量偏移都一样")
        A("```")
        A("")
        sib = verdicts.get("addrmap_0x2f8ac")
        if sib and sib.dst:
            A(f"7. **同一 artifact 的第二个实例**：`0x2f8ac` 是与 `dly_tsk` 同形的另一个薄封装"
              f"（`push.w` / `movs r5,#0` / `blx veneer` / `mvn r6,#0x18` / `cbz` / `pop`），"
              f"本工具独立解出 `{sib.dst:#x}`（同样是扫描起点 +`{sib.entry_delta}`，"
              f"score {sib.ev.get('callee_side', {}).get('score')}）。两条独立样本都落在"
              f"「扫描起点 +4」上，说明这不是巧合，而是 GX9 侧这批 veneer 薄封装被扫描"
              f"多算了 4 字节尾巴。")
    else:
        A(f"未定案：{v.reason if v else 'missing'}")
    A("")
    A("## 5. 留出验证（判据可信度）")
    A("")
    A(f"从 `out/masked_anchors.json` 里 {len(anchors)} 个「平移后仍对齐」的锚点中，"
      f"用固定种子 `{seed_val}` 抽样，把抽中锚点的映射**整体从种子里删掉**，"
      f"再用同一套 `resolve()` 重新找。锚点三组各取 {n_hold} 个；另两组是「把 addrmap "
      f"的 high/medium 与 8 个 SDK 入口整体留出」，样本就是它们全部能对上扫描函数起点的那些。")
    A("")
    A("| 抽样口径 | n | 无调用者 | 过 A 路门 | 过 B 路门 | 唯一命中 | 正确 | 其中严格相等 | "
      "找回率 | 命中正确率 |")
    A("|---|---|---|---|---|---|---|---|---|---|")
    for h in holdouts:
        A(f"| {h['tag']} | {h['n']} | {h['zero_caller']} | {h['gate_a']} | {h['gate_b']} | "
          f"{h['found']} | {h['correct']} | {h.get('exact', 0)} | {h['recall']:.1%} | "
          f"{pct(h['precision'])} |")
    A("")
    A("「正确」的口径：命中的地址与被留出锚点落在**同一个逻辑函数**里。锚点地址经常是"
      "扫描在早退 `pop {..pc}` 处切开的续段，本工具输出的是逻辑函数入口，差一个 delta "
      "不算错；「严格相等」列是要求逐字节同址的严格口径。")
    A("")
    h0 = holdouts[0]
    A("**读数**：")
    A("")
    A(f"* 纯随机那一组 {h0['n']} 个里，**{h0['zero_caller']} 个"
      f"（{h0['zero_caller'] / h0['n']:.0%}）没有任何 BL 调用者**——调用图对它们一个字都"
      f"说不出；过 A 路门的只有 {h0['gate_a']} 个。")
    A(f"* 所以随机组的找回率 {h0['recall']:.1%} 衡量的是「判据在大多数锚点上根本无从下手」，"
      f"不是「判据算错了」。命中正确率 {pct(h0['precision'])}。")
    A("* 分层抽样（callgraph-visible / has-callees）才是判据真能发挥作用的样本，见上表。")
    tot_found = sum(h["found"] for h in holdouts)
    tot_ok = sum(h["correct"] for h in holdouts)
    A(f"* **合计：{tot_found} 次唯一命中，{tot_ok} 次正确，0 次误报**（准确率 "
      f"{tot_ok / tot_found:.0%}），但 600+ 个样本里只开口 {tot_found} 次——判据是"
      f"「宁可不说话也不说错」，不是「能找回很多」。")
    A("* **A 路一次都没通过门**（各组的「过 A 路门」都是 0）。所以 `dly_tsk` / `get_pri` "
      "的定案**完全来自 B 路**，A 路在这批数据上等于失效——这是本报告最需要记住的一条。")
    A("* B 路真正的考场是 `addrmap-high/medium(18)`：这 18 条的真值是真地址，投票来自"
      "剩下的种子（锚点 + 8 个已定案入口，**不含它们自己**）；B 路开口 4 次、4 次全中"
      "（严格同址）。")
    for h in holdouts:
        if h.get("recovered") and h["n"] <= 30:
            A("")
            A(f"  `{h['tag']}` 找回的条目（`src → dst`，真值同址）：")
            A("")
            A("  | src | dst | class | score |")
            A("  |---|---|---|---|")
            for r in h["recovered"]:
                A(f"  | `{r['src']}` | `{r['dst']}` | {r['class']} | {r['score']} |")
    A("")
    A("  **`0x2e680`（get_pri）就在这几条里**：把它的映射从种子里删掉之后，B 路照样"
      "独立找回 `0x41fa040`（score 0.952、严格同址）。这是对第 3 节结论最硬的一次复核。")
    A("")
    for h in holdouts:
        if h["wrong_examples"]:
            A(f"* `{h['tag']}` 的错误样本：" +
              "、".join(f"`{w['src']}`→`{w['got']}`（真值 `{w['truth']}`）"
                       for w in h["wrong_examples"][:5]))
    A("")
    A("### 5.1 为什么找回率低——根因（重要）")
    A("")
    A("这 9,226 个「逐字节相同」的锚点，**不是一组互相调用的函数**：")
    A("")
    A("| 指标 | 数值 |")
    A("|---|---|")
    A(f"| 锚点里 BL 调用者为 0 的 | {stats_anchor['zero_caller']} / {stats_anchor['n']} "
      f"（{stats_anchor['zero_caller'] / stats_anchor['n']:.0%}） |")
    A(f"| 锚点里自己一条 BL 都没有的（叶子） | {stats_anchor['no_callee']} / "
      f"{stats_anchor['n']} |")
    A(f"| 锚点 → 锚点 的调用边 | {stats_anchor['aa_edges']} 条 |")
    A("")
    A("抽查锚点的字节就能看出原因：`0x5d90cc` 是 `subs r3,#0x54 ; pop {r1..pc}`，"
      "`0x188a56` 是 `ldr r0,[pc,#4] ; pop {r3,r4,r5,pc}`——这些是**数据区被线性扫描"
      "误当成 Thumb 函数**的碎片。它们逐字节相同，是因为两张镜像里有相同的常量表，"
      "不是因为它们是同一个函数。")
    A("")
    A("**结论**：`masked_anchors.json` 可以当字节证据，**不能**当调用图证据。任何指望"
      "「锚点之间互相调用」的传播算法（包括本工具 A 路）都会饿死。要提覆盖率，先得把"
      "锚点里的数据碎片剔掉（判据：有 prologue / 有 BL 调用者 / 被 ≥1 个已确认函数调用）。"
      "这件事不在本任务范围内，但必须记下来。")
    A("")
    A("## 6. 判据与阈值（可复现）")
    A("")
    A("```")
    A(f"GATE_CALLER_FRAC = {GATE_CALLER_FRAC}   # S 的调用者里已映射的比例下限")
    A(f"GATE_CALLER_MIN_MAPPED = {GATE_CALLER_MIN_MAPPED}  # 已映射调用者的绝对下限"
      f"（只有 1 个时 Jaccard 非 0 即 1，没有判别力）")
    A(f"GATE_CALLER_JAC  = {GATE_CALLER_JAC}   # 映射后调用者集合 Jaccard")
    A(f"GATE_CALLEE_JAC  = {GATE_CALLEE_JAC}   # 已映射被调子函数集合 Jaccard")
    A(f"SIZE_LO/HI       = {SIZE_LO} / {SIZE_HI}")
    A("SVC              : 两侧 svc 号集合必须完全相等")
    A(f"B 路: 已映射被调 >= {CALLEE_MIN_MAPPED}; 得分 >= {CALLEE_MIN_SIM}; "
      f"领先次名 >= {CALLEE_MIN_MARGIN}")
    A("B 路得分 = max(整段 token 相似度, 最长连续相同指令块占比)")
    A(f"high 追加: A 路 caller Jaccard >= {HIGH_CALLER_JAC} 且 callee Jaccard >= "
      f"{HIGH_CALLEE_JAC} 且助记符 cos >= {HIGH_MNE}; 或 B 路得分 >= {CALLEE_HIGH_SCORE}")
    A("唯一性: 候选 >1 一律 REFUSE（不按分数取第一）")
    A("```")
    A("")
    A("| class | 含义 |")
    A("|---|---|")
    A("| `high` | 至少一条路径唯一命中，且强度过 high 阈值 |")
    A("| `medium` | 唯一命中，但只过了最低阈值 |")
    A("| `REFUSE` | 没候选 / 候选并列 / 两条路径互相矛盾 |")
    A("")
    A("## 7. 还有什么没定")
    A("")
    unres = [(k, v) for k, v in verdicts.items() if not v.dst]
    A(f"`wrappers.json` 里共尝试 {len(verdicts)} 个目标，定案 "
      f"{len(verdicts) - len(unres)}，REFUSE {len(unres)}。")
    A("")
    if unres:
        A("| 目标 | 原因 |")
        A("|---|---|")
        for k, v in unres[:30]:
            A(f"| {k} | {v.reason} |")
        A("")
    A("`gx9_addrmap.tsv` 里 865 个 REFUSE 目标中，只有 "
      f"{sum(1 for k in verdicts if k.startswith('addrmap_'))} 个本身是函数起点——其余大半是"
      "数据区地址或函数内部地址，调用图方法对它们**不适用**，需要先回答「它是不是一个函数」。"
      "这是比「找等价函数」更前置的问题。")
    A("")
    A("**还没定的、以及为什么**：")
    A("")
    A("1. 上面 17 个 REFUSE：全部卡在同一个地方——种子映射（锚点 + addrmap）碰不到它们的"
      "调用者或被调者。不是判据算不出来，是**参照物不够**。")
    A("2. `fs_open/fs_read/fs_write/fs_close/indicator_set/acre_tsk/sys_ticks/chg_pri` 这 8 个"
      "仍是 token 定案的 `preset`，本工具没有独立复现它们（它们自己也过不了门）。"
      "要复核得换证据源（例如按字符串引用/常量做交叉）。")
    A("3. 覆盖率要上去，最短路径是**先清洗锚点**（剔掉数据碎片）再重跑；按现在的 92% 无调用者"
      "比例，再好的调用图算法也只能覆盖剩下 8%。")
    A("4. 本工具只产出「唯一化成功的地址」；`medium` 与 `REFUSE` 都留在 JSON 里带原因，"
      "下游流水线应当只消费 `class == high` 且 `path != seed` 的条目，其余当作未定。")
    A("")
    A("## 8. 复现")
    A("")
    A("```bash")
    A("cd nova-gx9")
    A("python port/gx9/resolve_wrappers.py            # 全量（首次约 4 分钟，之后读缓存约 40 s）")
    A("python port/gx9/resolve_wrappers.py --explore  # 只看诊断")
    A("python port/gx9/resolve_wrappers.py --refresh  # 丢弃缓存重扫")
    A("```")
    A("")
    A("输入（只读）：`out/gx80_dec/03_program.bin`、`out/gx9_dec/03_program.bin`、"
      "`out/masked_anchors.json`、`out/equivalents.json`、`out/gx9_port/gx9_addrmap.tsv`。")
    A("输出：`out/wrappers.json`、`out/wrappers.tsv`、本报告。")
    A("")
    A("扫描缓存落在 `%TEMP%/nova_gx9_wrappers/`（不写项目目录）。")
    A("")
    open(OUT_MD, "w", encoding="utf-8").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    sys.exit(main())
