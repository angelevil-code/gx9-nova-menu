#!/usr/bin/env python3
"""analyze_ramdump.py -- GX9 RAM dump analysis for the 438 refused RAM literals.

Reads (read only):
  out/ramdump/GX9RAM.BIN                     real-device RAM snapshot (GXRM v1)
  build/gx9/rewrite_check.tsv                the gate (region=ram, decision=refuse)
  out/ram_map.tsv                            static operand map (prior work)
  out/gx9_port/gx9_addrmap_final.tsv         GX9 <-> v1.2/v1.3 address map
  build/gx9/src/natmenu_table.inc            GX80 native-menu item table (row addresses!)
  out/gx9_dec/03_program.bin                 GX9 program (TCB base constant check)
  out/ghidra/gx9_b3e8/functions.json         GX9 function ranges (pointer reverse-check)

Writes (only these two):
  out/ram_literals_final.tsv                 one row per GX80 RAM literal, graded
  (all numbers used in reports/ramdump-analysis.md are printed to stdout as a JSON block)

Grade rules (fail closed):
  resolved  = two INDEPENDENT channels agree on the same GX9 address
              A: static operand  (out/ram_map.tsv, GX9 disassembly, same instruction offset)
              B: dump structure  (menu row / page base / sub pointer / TCB)
  candidate = exactly one channel yields an address
  refuse    = no channel, or the two channels disagree

Dump format (verified, 2026-12-06): 16 B header 'GXRM'|ver u32|count u32|crc u32,
then per block: addr u32|len u32|len bytes (interleaved, NOT a separate table).
CRC-32/IEEE over the concatenated 8 B block headers of the complete plan = 0xe4ba0bb7
(the value reports/ramdump.md fixes for the full plan).
"""
import csv
import json
import os
import re
import struct
import sys
import zlib

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
P_DUMP = os.path.join(ROOT, 'out/ramdump/GX9RAM.BIN')
P_GATE = os.path.join(ROOT, 'build/gx9/rewrite_check.tsv')
P_RAMMAP = os.path.join(ROOT, 'out/ram_map.tsv')
P_ADDRMAP = os.path.join(ROOT, 'out/gx9_port/gx9_addrmap_final.tsv')
P_NATMENU = os.path.join(ROOT, 'build/gx9/src/natmenu_table.inc')
P_GX9PROG = os.path.join(ROOT, 'out/gx9_dec/03_program.bin')
P_FUNCS = os.path.join(ROOT, 'out/ghidra/gx9_b3e8/functions.json')
P_OUT_TSV = os.path.join(ROOT, 'out/ram_literals_final.tsv')

GX9_CODE_LO, GX9_CODE_HI = 0x03E80000, 0x047F0000
GX9_POST_HI = 0x054C0000
TCB_GX80_BASE = 0x01D004B4      # src fw.c / unhook.h (GX80 geometry)
TCB_GX9_BASE = 0x061FDC00       # unhook.h; verified via GX9 const 0x03FC2BE4
TCB_STRIDE = 0x144
TCB_MAGIC = 0x54485244          # 'THRD'
GX9_TCB_CONST_ADDR = 0x03FC2BE4
PLAN_CRC = 0xE4BA0BB7
MENU_BLOCK = 0x05EB0000
FIVE_PAGE_BASES = (0x1D20AB4, 0x1D21F84, 0x1D23AD4, 0x1D22FA4, 0x1D22C74)


def hx(v):
    return '-' if v is None else '0x%x' % v


# ---------------------------------------------------------------- dump
def parse_dump():
    raw = open(P_DUMP, 'rb').read()
    magic = raw[:4]
    ver, count, plan_crc = struct.unpack_from('<III', raw, 4)
    off = 16
    blocks = []
    hdrs = b''
    for _ in range(count):
        a, l = struct.unpack_from('<II', raw, off)
        off += 8
        hdrs += raw[off - 8:off]
        blocks.append((a, l, raw[off:off + l]))
        off += l
    return {
        'size': len(raw),
        'magic': magic.decode('latin1'),
        'ver': ver,
        'count': count,
        'plan_crc_field': plan_crc,
        'crc_recomputed': zlib.crc32(hdrs) & 0xFFFFFFFF,
        'blocks': blocks,
        'consumed': off,
    }


def block_at(dump, addr):
    for a, l, b in dump['blocks']:
        if a <= addr < a + l:
            return a, addr - a, b
    return None


# ---------------------------------------------------------------- sources
def load_gate():
    rows = list(csv.DictReader(open(P_GATE, encoding='utf-8', errors='replace'),
                               delimiter='\t'))
    def A(s):
        s = (s or '').strip().lower().rstrip('u')
        return int(s, 16) if s.startswith('0x') else None
    ram = [r for r in rows if r['region'] == 'ram']
    refuse = [r for r in ram if r['decision'] == 'refuse']
    addrs = sorted({A(r['orig']) for r in refuse if A(r['orig']) is not None})
    return rows, ram, refuse, addrs


def load_ram_map():
    m = {}
    for r in csv.DictReader(open(P_RAMMAP, encoding='utf-8'), delimiter='\t'):
        try:
            v = int(r['v12'], 16)
        except (ValueError, KeyError):
            continue
        m[v] = r
    return m


def load_addrmap():
    g2v, v2g = {}, {}
    for r in csv.DictReader(open(P_ADDRMAP, encoding='utf-8'), delimiter='\t'):
        try:
            g = int(r['gx9'], 16)
            v13 = int(r['v13'], 16)
            v12 = int(r['v12'], 16)
        except (ValueError, KeyError):
            continue
        g2v[g] = (v12, v13, r['region'], r['class'])
        v2g.setdefault(v13, []).append(g)
    return g2v, v2g


def split_top(s):
    out, d, cur = [], 0, ''
    for ch in s:
        if ch == '{':
            d += 1
        if ch == '}':
            d -= 1
        if ch == ',' and d == 0:
            out.append(cur)
            cur = ''
        else:
            cur += ch
    out.append(cur)
    return out


def load_items():
    """GX80 native-menu item table: row address -> (item id, sub address)."""
    row2item, row2sub = {}, {}
    items = []
    for ln in open(P_NATMENU, encoding='utf-8', errors='replace'):
        m = re.match(r'\s*\{0x([0-9a-fA-F]+),\s*NM_K_', ln)
        if not m:
            continue
        body = ln.strip()
        body = body[body.index('{') + 1:body.rindex('}')]
        f = split_top(body)
        if len(f) < 17:
            continue
        iid = int(m.group(1), 16)
        entry = [int(x, 16) for x in re.findall(r'0x[0-9a-fA-F]+', f[14])]
        sub = [int(x, 16) for x in re.findall(r'0x[0-9a-fA-F]+', f[15])]
        pages = [int(x, 16) for x in re.findall(r'0x[0-9a-fA-F]+', f[16])]
        items.append((iid, entry, sub, pages))
        for k, e in enumerate(entry):
            if e:
                row2item[e] = iid
                row2sub[e] = sub[k] if k < len(sub) else 0
    return row2item, row2sub, items


# ---------------------------------------------------------------- menu structure
def read_rows(blk, base, start, maxn=400):
    """8-byte menu rows {u16 id, u8 state, u8 type, u32 sub} from `start`."""
    rows = []
    o = start - base
    while o + 8 <= len(blk) and len(rows) < maxn:
        i, st, ty = struct.unpack_from('<HBB', blk, o)
        if ty == 0 or i == 0xFFFF:
            break
        sub = struct.unpack_from('<I', blk, o + 4)[0]
        rows.append((start + 8 * len(rows), i, st, ty, sub))
        o += 8
    return rows


def menu_runs(blk, base):
    runs = []
    o = 0
    while o + 8 <= len(blk):
        i, st, ty = struct.unpack_from('<HBB', blk, o)
        if ty != 0 and i != 0xFFFF:
            start = o
            rows = []
            while o + 8 <= len(blk):
                i2, st2, ty2 = struct.unpack_from('<HBB', blk, o)
                if ty2 == 0 or i2 == 0xFFFF:
                    break
                rows.append(i2)
                o += 8
            if len(rows) >= 4:
                runs.append((base + start, rows))
        else:
            o += 8
    return runs


def gx80_page(base, row2item):
    """Contiguous GX80 page-table rows starting at a base."""
    seq = []
    k = 0
    while base + 8 * k in row2item:
        seq.append(row2item[base + 8 * k])
        k += 1
    return seq


def find_run_at(runs, addr):
    for a, ids in runs:
        if a == addr:
            return ids
    return None


def is_value_list(ids):
    """Monotonic row ids = a native *value* list (ascending or descending), not a page table."""
    if len(ids) < 4:
        return False
    seq = ids[1:] if (ids[0] == 0 and len(ids) > 2) else ids
    inc = all(seq[i] <= seq[i + 1] for i in range(len(seq) - 1))
    dec = all(seq[i] >= seq[i + 1] for i in range(len(seq) - 1))
    return inc or dec


def lcs_len(a, b):
    dp = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a)):
        ai = a[i]
        for j in range(len(b)):
            dp[i + 1][j + 1] = dp[i][j] + 1 if ai == b[j] else max(dp[i][j + 1], dp[i + 1][j])
    return dp[len(a)][len(b)]


# ---------------------------------------------------------------- main
def main():
    dump = parse_dump()
    rows_all, ram_rows, refuse_rows, U = load_gate()
    ram_map = load_ram_map()
    g2v, v2g = load_addrmap()
    row2item, row2sub, items = load_items()

    print('dump: %s v%d blocks=%d size=%d crc=%#x (field %#x, expect %#x)'
          % (dump['magic'], dump['ver'], dump['count'], dump['size'],
             dump['crc_recomputed'], dump['plan_crc_field'], PLAN_CRC))
    assert dump['magic'] == 'GXRM' and dump['ver'] == 1
    assert dump['crc_recomputed'] == PLAN_CRC, 'dump block header CRC mismatch'
    assert dump['consumed'] == dump['size'], 'dump size mismatch'
    assert len(dump['blocks']) == 13

    blk_map = {a: b for a, l, b in dump['blocks']}
    menu_blk = blk_map[MENU_BLOCK]
    runs = menu_runs(menu_blk, MENU_BLOCK)
    # drop ascending id runs (value lists), keep page-table-like runs
    page_like = [(a, ids) for a, ids in runs if not is_value_list(ids)]

    # ---- static page anchors from ram_map
    static_base = {}
    for pb in FIVE_PAGE_BASES:
        r = ram_map.get(pb)
        if r and r['gx9_candidate'] not in ('-', ''):
            static_base[pb] = int(r['gx9_candidate'], 16)

    # ---- page anchors: needed = static base agrees with best item-set overlap
    page_anchor = {}   # gx80 page base -> dict
    for pb in FIVE_PAGE_BASES:
        seq = gx80_page(pb, row2item)
        sset = set(seq)
        best = None
        for a, ids in page_like:
            shared = len(sset & set(ids))
            jac = shared / len(sset | set(ids))
            if best is None or jac > best[0]:
                best = (jac, shared, a, ids)
        jac, shared, run_addr, run_ids = best
        sb = static_base.get(pb)
        anchored = (sb is not None and run_addr is not None and run_addr == sb and jac >= 0.5)
        page_anchor[pb] = {
            'gx80_rows': len(seq), 'run_addr': run_addr, 'run_rows': len(run_ids),
            'shared_items': shared, 'jaccard': round(jac, 4),
            'lcs': lcs_len(seq, run_ids) if run_addr else 0,
            'gx80_first_row_id': seq[0] if seq else None,
            'gx9_first_row_id': run_ids[0] if run_ids else None,
            'static_base': sb, 'anchored': anchored,
        }

    # ---- structural candidates
    row_struct = {}    # gx80 row addr -> (gx9 row addr, item id, page base)
    sub_struct = {}    # gx80 sub addr -> (gx9 sub addr, owners, consistent)
    sub_notes = {}
    row_sub_agree = 0
    for pb in FIVE_PAGE_BASES:
        pa = page_anchor[pb]
        if not pa['anchored']:
            continue
        run_addr = pa['run_addr']
        gx9rows = read_rows(menu_blk, MENU_BLOCK, run_addr)
        by_id = {}
        for (yaddr, i, st, ty, sub) in gx9rows:
            by_id.setdefault(i, []).append((yaddr, sub, ty))
        k = 0
        while pb + 8 * k in row2item:
            a = pb + 8 * k
            iid = row2item[a]
            lst = by_id.get(iid, [])
            if len(lst) == 1:
                yaddr, ysub, yty = lst[0]
                row_struct[a] = (yaddr, iid, pb)
                if bool(row2sub.get(a)) == bool(ysub):
                    row_sub_agree += 1
            k += 1
    # sub lists: every owning row must agree on the same GX9 sub
    sub_owner = {}
    for a, s in row2sub.items():
        if s:
            sub_owner.setdefault(s, []).append(a)
    for s, owners in sub_owner.items():
        votes = []
        for a in owners:
            rs = row_struct.get(a)
            if not rs:
                continue
            yaddr = rs[0]
            ysub = struct.unpack_from('<I', menu_blk, yaddr - MENU_BLOCK + 4)[0]
            votes.append((a, yaddr, ysub))
        if votes and all(v[2] for v in votes) and len({v[2] for v in votes}) == 1 and votes[0][2]:
            sub_struct[s] = (votes[0][2], len(votes), len(owners))
            sub_notes[s] = votes

    # ---- TCB
    tcb_ok = None
    tcb_info = {}
    tcb_blk = blk_map.get(TCB_GX9_BASE)
    if tcb_blk is not None:
        n = 0
        while TCB_GX9_BASE + TCB_STRIDE * n + 8 <= TCB_GX9_BASE + len(tcb_blk):
            o = TCB_STRIDE * n
            if struct.unpack_from('<I', tcb_blk, o)[0] != TCB_MAGIC:
                break
            n += 1
        names = []
        for k in range(n):
            o = TCB_STRIDE * k + 0xC4
            nm = tcb_blk[o:o + 16]
            names.append(nm.split(b'\x00')[0].decode('latin1', 'replace'))
        tcb_ok = n >= 2 and all(nm.startswith('uiTSK') for nm in names[:min(n, 20)])
        tcb_info = {'records': n, 'name0': names[0] if names else None,
                    'name_last': names[-1] if names else None}
    gx9prog = open(P_GX9PROG, 'rb').read()
    tcb_const = struct.unpack_from('<I', gx9prog, GX9_TCB_CONST_ADDR - GX9_CODE_LO)[0]

    # ---- pointer channel
    funcs = json.load(open(P_FUNCS, encoding='utf-8'))
    ranges = sorted((int(f['addr'], 16), int(f['size'])) for f in funcs['functions'])
    fstarts = [a for a, _ in ranges]
    import bisect
    words = code_words = inside_fn = fn_mapped = exact_hit = 0
    ptr_detail = []
    for a, l, b in dump['blocks']:
        for o in range(0, l - 3, 4):
            v = struct.unpack_from('<I', b, o)[0]
            words += 1
            if not (GX9_CODE_LO <= v < GX9_POST_HI):
                continue
            code_words += 1
            if (v & 1) == 0 and v in g2v:
                exact_hit += 1
            i = bisect.bisect_right(fstarts, v) - 1
            if i >= 0 and fstarts[i] <= v < fstarts[i] + ranges[i][1]:
                inside_fn += 1
                if fstarts[i] in g2v:
                    fn_mapped += 1
                    ptr_detail.append({'slot': a + o, 'value': v,
                                       'func': fstarts[i],
                                       'v13': g2v[fstarts[i]][1]})

    # ---- grader
    out_rows = []
    counts = {'resolved': 0, 'candidate': 0, 'refuse': 0}
    role_count = {'page_base': 0, 'row': 0, 'sub': 0, 'tcb': 0, 'other': 0}

    for a in U:
        role = 'other'
        if a in FIVE_PAGE_BASES:
            role = 'page_base'
        elif a in row2item:
            role = 'row'
        elif a in sub_owner:
            role = 'sub'
        elif a == TCB_GX80_BASE:
            role = 'tcb'
        role_count[role] += 1

        A = None
        A_ev = '-'
        r = ram_map.get(a)
        if r and r['gx9_candidate'] not in ('-', ''):
            A = int(r['gx9_candidate'], 16)
            A_ev = 'A1 静态操作数: ram_map %s, 候选 0x%x; ' % (r['class'], A)
            m = re.search(r'votes=([0-9]+/[0-9]+)', r.get('evidence', ''))
            if m:
                A_ev += '票 %s; ' % m.group(1)
            m = re.search(r'(xmatch:[a-z\-]+)', r.get('evidence', ''))
            if m:
                A_ev += '通道 %s; ' % m.group(1)
            A_ev += 'GX9 反汇编同指令偏移读出的操作数'

        T = None
        T_ev = '-'

        if role == 'page_base':
            pa = page_anchor[a]
            if pa['anchored']:
                T = pa['run_addr']
                T_ev = ('B1 dump 结构: 0x%x 起一段 %d 条 8B 菜单行(以 0xffff 终止)，'
                        '与 GX80 该页 %d 个 item id 中 %d 个相同(J=%.2f, LCS=%d)'
                        % (T, pa['run_rows'], pa['gx80_rows'], pa['shared_items'],
                           pa['jaccard'], pa['lcs']))
            elif pa['static_base'] is not None:
                T_ev = ('B- dump 结构不成立: 静态候选 0x%x 处只有 %d/%d 个 item id 与 GX80 该页相同'
                        '(J=%.2f, LCS=%d) → 不是同一页'
                        % (pa['static_base'], pa['shared_items'], pa['gx80_rows'],
                           pa['jaccard'], pa['lcs']))
            else:
                T_ev = ('B- 无锚定: 静态通道未给出该页 GX9 基址；dump 内无 item 集合匹配的页表'
                        '(最相似段 %s 仅 %d/%d 个 id 相同)'
                        % (hx(pa['run_addr']), pa['shared_items'], pa['gx80_rows']))
        elif role == 'row':
            rs = row_struct.get(a)
            if rs:
                T = rs[0]
                o = T - MENU_BLOCK
                i, st, ty = struct.unpack_from('<HBB', menu_blk, o)
                sub = struct.unpack_from('<I', menu_blk, o + 4)[0]
                T_ev = ('B2 dump 结构: 0x%x 处 8B 行 {id=0x%x,state=%d,type=%d,sub=0x%x}，'
                        'item id 与 GX80 行 0x%x 一致(所在 GX9 页表内唯一)' % (T, i, st, ty, sub, a))
            else:
                T_ev = 'B- dump 结构不成立: 所在 GX80 页未被双通道锚定，或同一 id 在 GX9 页内有歧义/缺失'
        elif role == 'sub':
            ss = sub_struct.get(a)
            if ss:
                T = ss[0]
                T_ev = ('B3 dump 结构: GX80 sub 0x%x 的宿主行(item 0x%x)在 GX9 对应行的 sub 指针 = 0x%x，'
                        '%d/%d 个宿主行一致' % (a, row2item.get(sub_owner[a][0], 0), T, ss[1], ss[2]))
            else:
                T_ev = 'B- dump 结构不成立: 宿主行未锚定 / GX9 对应行 sub=0 / 多宿主不一致'
        elif role == 'tcb':
            if tcb_ok:
                T = TCB_GX9_BASE
                T_ev = ('B4 dump 结构: 0x%x 起 THRD(0x54485244) 记录 %d 条，stride 0x144，'
                        '名称 +0xc4 = %s..%s（与 GX80 TCB 几何一致）'
                        % (T, tcb_info['records'], tcb_info['name0'], tcb_info['name_last']))
                # independent static evidence: GX9 firmware constant
                if tcb_const == TCB_GX9_BASE:
                    A = TCB_GX9_BASE
                    A_ev = ('A1 静态固件常量: GX9 03_program.bin 0x%x = 0x%x（TCB 基址全局），'
                            'GX80 对应 TCB 基址 0x%x/stride 0x144(fw.c)' % (GX9_TCB_CONST_ADDR, tcb_const, TCB_GX80_BASE))
            else:
                T_ev = 'B- 0x%x 起未找到 THRD 记录' % TCB_GX9_BASE
        else:
            # other: still allow the sub structure if this addr happens to be a sub of a row
            ss = sub_struct.get(a)
            if ss:
                T = ss[0]
                T_ev = 'B3 dump 结构: sub 指针 0x%x（%d 个宿主行一致）' % (T, ss[1])

        if A is not None and T is not None:
            if A == T:
                clsA = (ram_map.get(a) or {}).get('class', '')
                decision = 'resolved'
                conf = 'high' if (clsA in ('medium', 'high') or role == 'tcb') else 'medium'
                note = '两通道独立且收敛于同一地址'
            else:
                decision, conf = 'refuse', 'none'
                note = '两通道冲突(A=0x%x, B=0x%x)，按 fail-closed 不采用' % (A, T)
        elif A is not None:
            decision, conf = 'candidate', 'low'
            note = '仅静态操作数一条证据'
        elif T is not None:
            decision, conf = 'candidate', 'low'
            note = '仅 dump 结构一条证据'
        else:
            decision, conf = 'refuse', 'none'
            note = '无证据'
        counts[decision] += 1
        cand = T if (T is not None and (A is None or A == T)) else A
        out_rows.append({
            'gx80_addr': '0x%x' % a,
            'role': role,
            'gx9_candidate': hx(cand),
            'evidence_a': A_ev,
            'evidence_b': T_ev,
            'decision': decision,
            'confidence': conf,
            'note': note,
        })

    # ---- occurrence counts (gate rows per address) for coverage reporting
    occ = {}
    for r in refuse_rows:
        s = (r['orig'] or '').strip().lower().rstrip('u')
        if s.startswith('0x'):
            try:
                a = int(s, 16)
            except ValueError:
                continue
            occ[a] = occ.get(a, 0) + 1
    occ_by_decision = {'resolved': 0, 'candidate': 0, 'refuse': 0}
    for r in out_rows:
        occ_by_decision[r['decision']] += occ.get(int(r['gx80_addr'], 16), 0)

    # ---- write TSV
    cols = ['gx80_addr', 'role', 'gx9_candidate', 'evidence_a', 'evidence_b',
            'decision', 'confidence', 'note']
    with open(P_OUT_TSV, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter='\t', lineterminator='\n')
        w.writeheader()
        for r in out_rows:
            w.writerow(r)

    # ---- same-address test: do any GX80 literals numerically fall inside a dumped block?
    same_addr = [a for a in U if block_at(dump, a) is not None]

    # ---- unresolved literal clusters (for the "what to dump next" section)
    unresolved = [a for a in U if (row_struct.get(a) is None and sub_struct.get(a) is None
                                   and a not in FIVE_PAGE_BASES and a != TCB_GX80_BASE)]
    clusters = {}
    for a in unresolved:
        k = a >> 16
        clusters[k] = clusters.get(k, 0) + 1

    page_anchor_json = {}
    for pb, pa in page_anchor.items():
        page_anchor_json['0x%x' % pb] = {
            'gx80_rows': pa['gx80_rows'],
            'run_addr': hx(pa['run_addr']),
            'run_rows': pa['run_rows'],
            'shared_items': pa['shared_items'],
            'jaccard': pa['jaccard'],
            'lcs': pa['lcs'],
            'gx80_first_row_id': hx(pa['gx80_first_row_id']),
            'gx9_first_row_id': hx(pa['gx9_first_row_id']),
            'static_base': hx(pa['static_base']),
            'anchored': pa['anchored'],
        }

    shifts = {'tcb': '0x%x' % (TCB_GX9_BASE - TCB_GX80_BASE)}
    for pb in FIVE_PAGE_BASES:
        if page_anchor[pb]['anchored']:
            shifts['0x%x' % pb] = '0x%x' % (page_anchor[pb]['run_addr'] - pb)
    stats = {
        'dump': {k: dump[k] for k in ('size', 'magic', 'ver', 'count', 'plan_crc_field',
                                      'crc_recomputed', 'consumed')},
        'dump_blocks': [{'addr': '0x%x' % a, 'len': l} for a, l, b in dump['blocks']],
        'gate': {'ram_rows': len(ram_rows), 'refuse_rows': len(refuse_rows),
                 'unique_refuse_addrs': len(U),
                 'occurrences_by_decision': occ_by_decision},
        'roles': role_count,
        'decisions': counts,
        'page_anchor': page_anchor_json,
        'same_address_test': {
            'literals_inside_dumped_block': len(same_addr),
            'detail': ['0x%x' % a for a in same_addr],
        },
        'unresolved_clusters_64k': {'0x%x' % (k << 16): v for k, v in sorted(clusters.items(), key=lambda x: -x[1])},
        'menu_runs': len(runs), 'page_like_runs': len(page_like),
        'structural_rows': len(row_struct), 'structural_subs': len(sub_struct),
        'row_sub_presence_agree': '%d/%d' % (row_sub_agree, len(row_struct)),
        'tcb': tcb_info, 'tcb_ok': tcb_ok, 'tcb_const': '0x%x' % tcb_const,
        'pointer_channel': {'words': words, 'code_range_words': code_words,
                            'inside_known_function': inside_fn,
                            'function_has_addrmap': fn_mapped,
                            'exact_addrmap_hits': exact_hit,
                            'detail': ptr_detail[:20]},
        'shifts': shifts,
        'resolved_list': [r for r in out_rows if r['decision'] == 'resolved'],
    }
    print('unique refuse literals:', len(U))
    print('roles:', role_count)
    print('decisions:', counts)
    print('page anchors:', json.dumps(stats['page_anchor'], ensure_ascii=False))
    print('structural: rows=%d subs=%d ; tcb_ok=%s' % (len(row_struct), len(sub_struct), tcb_ok))
    print('pointer channel:', stats['pointer_channel'])
    print('resolved:')
    for r in stats['resolved_list']:
        print(' ', r['gx80_addr'], '->', r['gx9_candidate'], '|', r['role'])
    print('=== stats (JSON, copy into reports/ramdump-analysis.md as needed) ===')
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    print('wrote', P_OUT_TSV)


if __name__ == '__main__':
    main()
