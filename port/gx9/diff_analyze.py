#!/usr/bin/env python3
"""diff_analyze.py -- GX9 multi-state RAM dump differential.

WHAT IT IS FOR
  One RAM snapshot cannot tell a constant table from a live state word.  Two or
  more snapshots taken in controlled, different camera states can: whatever is
  byte-identical is a structural anchor, whatever moves is a state word, and the
  *direction* of the move says which subsystem it belongs to.

  This tool reads the dumps produced by port/gx9/payload_ramdiff.c (or the old
  single snapshot out/ramdump/GX9RAM.BIN), compares them address by address and
  prints

    1. the inputs and what was actually comparable (coverage, integrity);
    2. the STABLE region  -- candidates for structural anchoring, per region;
       plus re-checks of the anchors the project already relies on (TCB 'THRD',
       menu page-0 base, settings shadow, mode words);
    3. the CHANGED region -- one row per changed 32-bit word: value in every
       state, a class, a "most likely function" guess and an evidence strength;
    4. the cross-reference with out/ram_literals_final.tsv,
       out/settings_final.tsv and out/mode_state.tsv: which GX80 literals the
       changed slots sit on, and what each candidate's dynamics say about the
       role of its GX80 literal (supports / expected / check / not-exercised);
    5. the noise floor from repeated dumps of the same state, if supplied.

  It never upgrades a literal to "resolved" on its own: a differential is ONE
  dynamic channel.  The project's rule (two independent channels) still holds;
  what this adds is the ability to CONFIRM or FALSIFY a candidate by behaviour
  and to bind a struct offset to a setting by action.

INPUTS (read only)
  <dump files>                        GXRM v1, as written by the payload
                                      (header +0 = 'GXRM', +8 = block count,
                                       +12 = meta;  meta 0 = old unlabelled dump)
  out/ram_literals_final.tsv          GX80 RAM literal -> GX9 candidate grading
  out/settings_final.tsv              GX80 settings field -> GX9 block offset
  out/mode_state.tsv                  the 8 mode words measured over USB
  out/ramdump_plan.tsv                the block plan (region names/why)

OUTPUTS
  stdout (always); --json for machine use; --out FILE only when asked.

USAGE
  python port/gx9/diff_analyze.py out/GX9RAM1.BIN out/GX9RAM3.BIN
  python port/gx9/diff_analyze.py --dump S1=out/GX9RAM1.BIN \\
                                  --dump S1b=out/GX9RAM1R.BIN \\
                                  --dump S3=out/GX9RAM3.BIN --repeat R1=S1,S1b
  python port/gx9/diff_analyze.py --dump S0=out/ramdump/GX9RAM.BIN   # 1 dump OK

  Label rules: --dump LABEL=PATH wins; otherwise GX9RAM<N>[R|D|P].BIN becomes
  S<N> (+suffix), and anything else is labelled S0.. in argument order.
"""
import argparse
import csv
import json
import os
import struct
import sys

try:                       # console encoding is not our business; never crash on it
    sys.stdout.reconfigure(errors='replace')
    sys.stderr.reconfigure(errors='replace')
except Exception:
    pass

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))

P_RAMLIT = os.path.join(ROOT, 'out', 'ram_literals_final.tsv')
P_SETTINGS = os.path.join(ROOT, 'out', 'settings_final.tsv')
P_MODESTATE = os.path.join(ROOT, 'out', 'mode_state.tsv')
P_PLAN = os.path.join(ROOT, 'out', 'ramdump_plan.tsv')

GXRM = b'GXRM'
META_TAG = 0x53000000
META_MASK = 0xFF000000
TCB_BASE = 0x061FDC00
TCB_STRIDE = 0x144
TCB_MAGIC = 0x54485244          # 'THRD'
MENU_BLOCK = 0x05EB0000
MENU_END = 0x05F00000
PAGE0 = 0x05EB08E0              # menu page 0 base (resolved in ram_literals_final)
SETTINGS_BLOCK = 0x03EAF000

# ----------------------------------------------------------------------------
# Regions, most specific first.  Every name/evidence below is from an existing
# project artifact, not from this tool's imagination.
# ----------------------------------------------------------------------------
REGIONS = [
    # (base, length, short, name, evidence)
    (0x03EA2400, 0x00000400, 'setWB', 'settings WB rows',
     'out/settings_final.tsv dst 0x3EA2400/0x3EA2440'),
    (0x03EAF000, 0x00006800, 'settings', 'settings shadow (current block + 6 slots)',
     'out/settings_final.tsv: 22 dst addresses span 0x3EAF000..0x3EB5AA6'),
    (0x03EB5800, 0x00000400, 'setTail', 'settings tail (DCF name block)',
     'out/settings_final.tsv dst 0x3EB5AA0/0x3EB5AA6'),
    (0x0612B000, 0x00000400, 'mirA', 'settings mirror window A',
     'out/ramdump_plan.tsv block 5'),
    (0x06137C00, 0x00000800, 'mirB', 'settings mirror window B',
     'out/ramdump_plan.tsv block 6'),
    (0x0613B000, 0x00001400, 'mirC', 'settings mirror window C (13 candidates)',
     'out/ramdump_plan.tsv block 7'),
    (0x061FDC00, 0x00012C00, 'tcb', 'TCB array (THRD, stride 0x144)',
     'TCB base 0x061FDC00, stride 0x144, 234 THRD records'),
    (0x06219000, 0x00000400, 'key', 'key word window',
     'reports/boot-blockers.md 3: key_scan word 0x062191A8'),
    (0x0621A000, 0x00000400, 'mirD', 'key / settings mirror window',
     'out/ramdump_plan.tsv block 10'),
    (0x06293C00, 0x00000400, 'ptrtab', 'pointer-table window',
     'out/ramdump_plan.tsv block 11 (4 code pointers at +4..+0x10)'),
    (0x0634FC00, 0x00002000, 'mode', 'mode struct (mode_state.tsv words)',
     'out/mode_state.tsv: 8 addresses 0x634FCD4..0x6350944'),
    (0x06352C00, 0x00000400, 'tabwin', 'table window', 'out/ramdump_plan.tsv block 13'),
    (0x05EB0000, 0x00050000, 'menu', 'menu live table (8 B rows: id|state|type|sub)',
     'reports/ramdump-analysis.md 2.2 / reports/ram-live-state.md 2'),
    (0x05F00000, 0x00100000, 'menuX', 'menu upper overflow (deep plan only)',
     'reports/ramdump-analysis.md 6.1 #2'),
    (0x06000000, 0x0012B400, 'mirF', 'settings mirror front (deep plan only)',
     'reports/ramdump-analysis.md 6.1 #3 (62+11 literals)'),
    (0x03E00000, 0x000A2400, 'boot', 'boot / settings header',
     'reports/ramdump-analysis.md 6.1 #7'),
]

# What a given GX80 role implies for stability.  Used to grade a candidate:
#   stable_ok   : the role is a table/constant, so "unchanged" supports it
#   stable_want : the role is live state, so "unchanged" is counter-evidence
#   any         : no expectation
ROLE_EXPECT = {
    'page_base': ('stable_ok', 'page base / table pointer'),
    'sub': ('stable_ok', 'sub-table pointer'),
    'row': ('stable_ok', 'menu row (only +2/+3 state bytes are live)'),
    'tcb': ('any', 'TCB base'),
    'other': ('stable_want', 'settings / mode / other RAM cell'),
}


# ---------------------------------------------------------------- dump parsing
class Dump(object):
    def __init__(self, path, label):
        self.path = path
        self.label = label
        raw = open(path, 'rb').read()
        self.size = len(raw)
        self.magic = raw[:4]
        self.ver, self.count, self.meta = struct.unpack_from('<III', raw, 4)
        self.blocks = []          # (addr, len, bytes)
        self.truncated = False
        self.bad = []
        self.consumed = 0
        if self.magic != GXRM:
            self.bad.append('bad magic %r' % self.magic)
            return
        off = 16
        for i in range(self.count):
            if off + 8 > len(raw):
                self.truncated = True
                break
            a, l = struct.unpack_from('<II', raw, off)
            off += 8
            body = raw[off:off + l]
            if len(body) < l:
                self.truncated = True
                self.blocks.append((a, len(body), body))
                off += len(body)
                break
            self.blocks.append((a, l, body))
            off += l
        self.consumed = off
        if not self.truncated and off != len(raw):
            self.bad.append('trailing %d bytes after the last block' % (len(raw) - off))
        self.blocks.sort()
        self._index = [(a, a + l, b) for a, l, b in self.blocks]
        # meta: 0x53 tag | state << 16 | flags << 8 | tries
        if (self.meta & META_MASK) == META_TAG:
            self.state = (self.meta >> 16) & 0xFF
            self.flags = (self.meta >> 8) & 0xFF
            self.tries = self.meta & 0xFF
            self.deep = bool(self.flags & 1)
            self.repeat = bool(self.flags & 2)
        else:
            self.state = self.flags = self.tries = None
            self.deep = self.repeat = False

    def bytes_at(self, addr, n):
        for a, end, b in self._index:
            if a <= addr and addr + n <= end:
                o = addr - a
                return b[o:o + n]
        return None

    def val32(self, addr):
        b = self.bytes_at(addr, 4)
        return None if b is None else struct.unpack('<I', b)[0]

    def val16(self, addr):
        b = self.bytes_at(addr, 2)
        return None if b is None else struct.unpack('<H', b)[0]

    def total(self):
        return sum(l for _, l, _ in self.blocks)

    def block_sig(self):
        return tuple((a, l) for a, l, _ in self.blocks)


def label_from_path(path):
    base = os.path.basename(path).upper()
    stem, _, ext = base.rpartition('.')
    if stem.startswith('GX9RAM') and ext == 'BIN':
        rest = stem[len('GX9RAM'):]
        if rest and rest[0].isdigit():
            return 'S%s%s' % (rest[0], rest[1:])
        return 'S0%s' % rest
    return None


def parse_label_map(specs):
    out = []
    for spec in specs:
        if '=' not in spec:
            sys.exit('--dump needs LABEL=PATH, got %r' % spec)
        lab, path = spec.split('=', 1)
        out.append((lab.strip(), path.strip()))
    return out


# ---------------------------------------------------------------- dump compare
def common_intervals(dumps):
    """N-way intersection of the covered byte ranges, as [(start, length)]."""
    cur = [(a, a + l) for a, l, _ in dumps[0].blocks]
    for d in dumps[1:]:
        nxt = []
        for a, b in cur:
            for ca, cl, _ in d.blocks:
                lo, hi = max(a, ca), min(b, ca + cl)
                if lo < hi:
                    nxt.append((lo, hi))
        cur = sorted(set(nxt))
    merged = []
    for a, b in cur:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def byte_map(d):
    """addr -> byte for fast lookup inside the compared intervals."""
    m = {}
    for a, l, b in d.blocks:
        for i in range(l):
            m[a + i] = b[i]
    return m


def diff_bytes(dumps, intervals):
    """Return (compared_bytes, sorted list of differing addresses)."""
    total = 0
    out = []
    for lo, hi in intervals:
        n = hi - lo
        total += n
        # fast path: whole interval identical?
        slices = [d.bytes_at(lo, n) for d in dumps]
        if any(s is None for s in slices):
            continue
        base = slices[0]
        if all(s == base for s in slices[1:]):
            continue
        if n <= 4096:
            for i in range(n):
                if any(s[i] != base[i] for s in slices[1:]):
                    out.append(lo + i)
        else:
            for i in range(0, n, 4096):
                chunk = n - i if n - i < 4096 else 4096
                bs = [s[i:i + chunk] for s in slices]
                b0 = bs[0]
                if all(x == b0 for x in bs[1:]):
                    continue
                for j in range(chunk):
                    if any(x[j] != b0[j] for x in bs[1:]):
                        out.append(lo + i + j)
    return total, out


# ---------------------------------------------------------------- known tables
def load_ram_literals():
    """GX80 RAM literal -> GX9 candidate (+role)."""
    by_cand = {}
    rows = []
    if not os.path.exists(P_RAMLIT):
        return by_cand, rows
    for r in csv.DictReader(open(P_RAMLIT, encoding='utf-8', errors='replace'), delimiter='\t'):
        try:
            g80 = int(r['gx80_addr'], 16)
        except (ValueError, KeyError):
            continue
        cand = None
        try:
            if r.get('gx9_candidate', '-') not in ('-', ''):
                cand = int(r['gx9_candidate'], 16)
        except ValueError:
            cand = None
        rec = dict(g80=g80, g9=cand, role=r.get('role', 'other'),
                   decision=r.get('decision', ''), confidence=r.get('confidence', ''),
                   note=(r.get('note') or '').strip())
        rows.append(rec)
        if cand is not None:
            by_cand.setdefault(cand, []).append(rec)
    return by_cand, rows


def load_settings():
    by_dst = {}
    if not os.path.exists(P_SETTINGS):
        return by_dst
    for r in csv.DictReader(open(P_SETTINGS, encoding='utf-8', errors='replace'), delimiter='\t'):
        try:
            dst = int(r['dst'], 16)
        except (ValueError, KeyError):
            continue
        if dst:
            by_dst[dst] = dict(v12=r.get('v12', ''), cls=r.get('class', ''),
                               field=(r.get('field') or '').strip(),
                               evidence=(r.get('evidence') or '').strip())
    return by_dst


def load_mode_state():
    by_addr = {}
    if not os.path.exists(P_MODESTATE):
        return by_addr
    for r in csv.DictReader(open(P_MODESTATE, encoding='utf-8'), delimiter='\t'):
        try:
            a = int(r['addr'], 16)
        except (ValueError, KeyError):
            continue
        vals = {}
        for k in ('photo', 'video', 'photo_again'):
            try:
                vals[k] = int(r.get(k, ''), 16)
            except (TypeError, ValueError):
                pass
        by_addr[a] = dict(name=r.get('name', ''), verdict=r.get('verdict', ''), **vals)
    return by_addr


def load_plan():
    plan = []
    if not os.path.exists(P_PLAN):
        return plan
    for r in csv.DictReader(open(P_PLAN, encoding='utf-8'), delimiter='\t'):
        try:
            plan.append((int(r['block_addr'], 16), int(r['size'], 16),
                         (r.get('why') or '')[:70]))
        except (ValueError, KeyError):
            continue
    return plan


def region_of(addr):
    for lo, ln, short, name, ev in REGIONS:
        if lo <= addr < lo + ln:
            return dict(name=name, short=short, evidence=ev, base=lo, off=addr - lo)
    return dict(name='(unmapped region)', short='other', evidence='-', base=None, off=None)


def menu_runs(d):
    """8 B menu entries with a valid signature, grouped into contiguous runs.

    Signature = {u16 id != 0xFFFF, u8 state, u8 type in 1..3} -- the row shape of
    reports/ramdump-analysis.md 2.2.  A run of >= 4 entries whose ids are NOT
    monotonic is a page table; monotonic runs are value lists (natmenu.c read).
    """
    runs = []
    for a, l, b in d.blocks:
        o = 0
        while o + 8 <= l:
            iid, st, ty = struct.unpack_from('<HBB', b, o)
            if iid == 0xFFFF or ty not in (1, 2, 3):
                o += 8
                continue
            start = o
            ids = []
            while o + 8 <= l:
                i2, s2, t2 = struct.unpack_from('<HBB', b, o)
                if i2 == 0xFFFF or t2 not in (1, 2, 3):
                    break
                ids.append(i2)
                o += 8
            if len(ids) >= 4:
                runs.append((a + start, ids))
    return runs


def is_value_list(ids):
    """Monotonic ids = a native value list, not a page table (same rule as
    port/gx9/analyze_ramdump.py)."""
    if len(ids) < 4:
        return False
    seq = ids[1:] if (ids[0] == 0 and len(ids) > 2) else ids
    inc = all(seq[i] <= seq[i + 1] for i in range(len(seq) - 1))
    dec = all(seq[i] >= seq[i + 1] for i in range(len(seq) - 1))
    return inc or dec


def menu_row(addr, d0):
    """8 B menu row signature at addr & ~7 (ramdump-analysis 2.2)."""
    row = addr & ~7
    b = d0.bytes_at(row, 8)
    if not b or len(b) < 8:
        return None
    iid, st, ty = struct.unpack('<HBB', b[:4])
    if iid == 0xFFFF or ty not in (1, 2, 3):
        return None
    sub = struct.unpack_from('<I', b, 4)[0]
    return dict(row=row, id=iid, state=st, type=ty, sub=sub, off=addr - row)


# ---------------------------------------------------------------- annotation
def hexs(v, w=8):
    return '-' if v is None else ('0x%0*x' % (w, v))


def fmt_values(vals, dumps):
    parts = []
    for d, v in zip(dumps, vals):
        if v is None:
            parts.append('%s=-' % d.label)
        elif v <= 0xFFFF:
            parts.append('%s=%#06x' % (d.label, v))
        else:
            parts.append('%s=%#010x' % (d.label, v))
    return ' '.join(parts)


def annotate(addr, offs, vals, dumps, ramlit, settings, modestate, jitter):
    """Classify one changed slot.

    addr  = slot base (word aligned)
    offs  = which bytes of the slot actually changed (relative to addr)
    vals  = the slot's value in every dump

    Returns (cls, guess, strength, evidence, xref).  Every branch fails closed:
    a slot with no structure predicate keeps strength 'low' and says so.
    """
    d0 = dumps[0]
    reg = region_of(addr)
    first_off = min(offs) if offs else 0
    xref = dict(literals=[], settings=[], mode=[], row=None)
    ev = []
    strength = 'low'
    guess = reg['name']
    cls = 'other'
    in_menu = MENU_BLOCK <= addr < MENU_END

    # ---- 1. exact known addresses: settings dst / mode word / literal candidate
    for j in range(4):
        a = addr + j
        if a in settings:
            st = settings[a]
            xref['settings'].append(dict(addr=a, **st))
            ev.append('settings_final: %s (GX80 %s) at %s' % (
                (st['field'][:52] or 'unknown'), st['v12'], hex(a)))
            strength, cls = 'high', 'setting'
            guess = 'setting field: %s' % (st['field'][:60] or 'unknown')
        if a in modestate:
            m = modestate[a]
            xref['mode'].append(dict(addr=a, **m))
            pitch = []
            for k in ('photo', 'video'):
                v = m.get(k)
                if v is None:
                    continue
                for d, val in zip(dumps, vals):
                    if val is not None and val == v:
                        pitch.append('%s=%s' % (d.label, k))
            ev.append('mode_state.tsv %s photo=%s video=%s%s' % (
                m['name'], hexs(m.get('photo')), hexs(m.get('video')),
                (' -> ' + ','.join(pitch)) if pitch else ''))
            strength = 'high' if pitch else 'medium'
            cls = 'mode'
            guess = 'mode word: %s' % m['name']
        for rec in ramlit.get(a, []):
            xref['literals'].append(rec)
            ev.append('ram_literals: GX80 %s (%s, %s) -> GX9 %s' % (
                hex(rec['g80']), rec['role'], rec['decision'], hex(rec['g9'])))
            if strength != 'high':
                strength = 'medium'

    # ---- 2. menu live table: 8 B row {id u16, state u8, type u8, sub u32}
    if in_menu:
        row = menu_row(addr, d0)
        if row:
            xref['row'] = row
            off = (addr + first_off) - row['row']       # the byte that moved
            if off == 2:
                guess = 'menu row state byte (row+2, item id=0x%02X)' % row['id']
                cls = 'menu_state'
                vals08 = []
                for d in dumps:
                    b = d.bytes_at(addr + first_off, 1)
                    vals08.append(None if b is None else b[0])
                if any(v == 4 for v in vals08) and any(v == 2 for v in vals08):
                    strength = 'high'
                    ev.append('row state 0x04<->0x02 = the selection flag pattern of '
                              'reports/ram-live-state.md 2')
                else:
                    strength = 'medium'
                    ev.append('row signature {id=0x%02X,state=%d,type=%d,sub=%s}' % (
                        row['id'], row['state'], row['type'], hexs(row['sub'])))
            elif off == 3:
                guess = 'menu row type byte (row+3, item id=0x%02X)' % row['id']
                cls = 'menu_type'
                strength = 'medium'
                ev.append('row signature {id=0x%02X,state=%d,type=%d}' % (
                    row['id'], row['state'], row['type']))
            elif off >= 4:
                guess = 'menu row sub pointer (row+4, item id=0x%02X)' % row['id']
                cls = 'menu_sub'
                subv = [d.val32(row['row'] + 4) for d in dumps]
                if all(v is not None and MENU_BLOCK <= v < MENU_END for v in subv):
                    strength = 'high'
                    ev.append('every value points inside the menu live table 0x5EB0000..0x5F00000')
                else:
                    strength = 'medium'
                ev.append('row {id=0x%02X,state=%d,type=%d,sub now %s}' % (
                    row['id'], row['state'], row['type'],
                    hexs(d0.val32(row['row'] + 4))))
            else:
                guess = 'menu row item id (row+0, item id=0x%02X)' % row['id']
                cls = 'menu_id'
                strength = 'medium'
                ev.append('row signature {id=0x%02X,state=%d,type=%d}' % (
                    row['id'], row['state'], row['type']))
        else:
            guess = 'menu live table data (no row signature at this 8 B slot)'
            cls = 'menu_data'
            v = d0.bytes_at(addr, 4)
            if v:
                pv = struct.unpack('<I', v)[0]
                if MENU_BLOCK <= pv < MENU_END:
                    strength = 'medium'
                    ev.append('value %s points inside the menu live table' % hexs(pv))

    # ---- 3. TCB slot
    if TCB_BASE <= addr < TCB_BASE + 0x12C00:
        slot = (addr - TCB_BASE) // TCB_STRIDE
        foff = (addr - TCB_BASE) % TCB_STRIDE
        if cls == 'other':
            cls = 'tcb'
            guess = 'TCB slot %d, field +%#x' % (slot, foff)
            if strength == 'low':
                strength = 'medium'
        ev.append('TCB base 0x61FDC00, stride 0x144 -> slot %d +%#x' % (slot, foff))

    # ---- 4. settings shadow generic / mode struct generic
    if cls == 'other' and SETTINGS_BLOCK <= addr < SETTINGS_BLOCK + 0x6800:
        cls = 'setting'
        guess = 'settings shadow offset U+%#x (outside the 22 known dst addresses)' % (
            addr - SETTINGS_BLOCK)
        if strength == 'low':
            strength = 'medium'
    if cls == 'other' and reg['short'] == 'mode':
        cls = 'mode'
        guess = 'mode struct field (block +%#x)' % reg['off']

    # ---- 5. value-shape fallback (no structure predicate above)
    if not ev:
        nums = [v for v in vals if v is not None]
        if nums and all(v <= 0xFFFF for v in nums):
            lo = [v & 0xFF for v in nums]
            hi = [(v >> 8) & 0xFF for v in nums]
            if len(set(lo)) > 1 and len(set(hi)) == 1:
                ev.append('low byte moves, high byte fixed (%s)' %
                          ','.join(hex(x) for x in sorted(set(lo))))
            elif len(set(hi)) > 1 and len(set(lo)) == 1:
                ev.append('high byte moves, low byte fixed (%s)' %
                          ','.join(hex(x) for x in sorted(set(hi))))
        if nums and all(v != 0 for v in nums):
            diffs = sorted(set(nums))
            if len(diffs) > 1 and all(abs(b - a) in (1, 2, 0x100, 0x200)
                                      for a, b in zip(diffs, diffs[1:])):
                cls = 'counter'
                if guess == reg['name']:
                    guess = reg['name'] + ' counter-like value'
                ev.append('neighbouring states differ by +-1/+-2/+-0x100: %s' %
                          ','.join(hex(x) for x in diffs))

    if not ev:
        ev.append('value changed, no structure predicate matched')

    if addr in jitter:
        cls = 'jitter'
        guess = 'run-to-run noise (two dumps of the same state disagree)'
        strength = 'jitter'
        ev = ['same-state repeats disagree here: not a state word'] + ev

    return cls, guess, strength, '; '.join(ev), xref


def anchor_checks(dumps):
    """Re-check the structures the project already uses as anchors."""
    out = []

    def add(name, ok, detail):
        out.append(dict(name=name, ok=ok, detail=detail))

    d0 = dumps[0]
    # TCB magic + stride
    magic_ok, cnt = True, 0
    for d in dumps:
        v = d.val32(TCB_BASE)
        if v != TCB_MAGIC:
            magic_ok = False
    for i in range(0, 234):
        a = TCB_BASE + i * TCB_STRIDE
        if all(d.val32(a) == TCB_MAGIC for d in dumps):
            cnt += 1
    add('TCB base 0x%08X = THRD in every state' % TCB_BASE, magic_ok,
        '%d/%d slots carry THRD in all dumps' % (cnt, 234))
    add('TCB stride 0x144 consistent', cnt >= 200, '%d THRD slots found' % cnt)

    # menu page-0 base and first row
    row = menu_row(PAGE0, d0)
    add('menu page-0 base 0x%08X is an 8 B row' % PAGE0, row is not None,
        ('id=0x%02X state=%d type=%d sub=%s' % (row['id'], row['state'], row['type'], hexs(row['sub'])))
        if row else 'no row signature')
    # menu page tables: page-like runs (valid row signature, ids not monotonic)
    pages = []
    for d in dumps:
        runs = [(a, ids) for a, ids in menu_runs(d) if not is_value_list(ids)]
        pages.append(runs)
    n_page = min(len(r) for r in pages) if pages else 0
    rows0 = sum(len(ids) for _, ids in pages[0]) if pages else 0
    add('menu live table contains page-table runs', n_page >= 2,
        '%d non-monotonic runs, %d rows in %s' % (n_page, rows0, dumps[0].label))
    # row id / type must never move; the sub pointer may be rewritten when a page
    # is rebuilt, so that one is reported as a count rather than a PASS/FAIL.
    id_ok = id_total = 0
    sub_same = sub_total = 0
    moved_rows = []
    for base, ids in (pages[0] if pages else []):
        for k in range(len(ids)):
            a = base + 8 * k
            id_total += 1
            ok = True
            for off in (0, 1, 3):
                vals = [d.bytes_at(a + off, 1) for d in dumps]
                if any(v is None for v in vals) or any(v != vals[0] for v in vals[1:]):
                    ok = False
            if ok:
                id_ok += 1
            else:
                moved_rows.append(a)
            sub_total += 1
            vals = [d.bytes_at(a + 4, 4) for d in dumps]
            if all(v is not None and v == vals[0] for v in vals):
                sub_same += 1
    if id_total:
        add('page-table row id/type unchanged in every state', id_ok == id_total,
            '%d/%d rows%s' % (id_ok, id_total,
                              ('; moved: ' + ', '.join(hexs(x) for x in moved_rows[:6])) if moved_rows else ''))
        add('page-table sub pointers unchanged', True,
            '%d/%d rows keep the same sub pointer (a page rebuild may rewrite them)' % (
                sub_same, sub_total))

    # settings shadow first word per state
    sw = [(d.label, d.val32(SETTINGS_BLOCK)) for d in dumps]
    add('settings shadow 0x%08X readable' % SETTINGS_BLOCK,
        all(v is not None for _, v in sw),
        ', '.join('%s=%s' % (l, hexs(v)) for l, v in sw))

    # value lists (monotonic ids) are the sub-table payloads; they must be stable
    vl_rows = vl_stable = 0
    for base, ids in (menu_runs(dumps[0]) if dumps else []):
        if not is_value_list(ids):
            continue
        for k in range(len(ids)):
            a = base + 8 * k
            vl_rows += 1
            vals = [d.bytes_at(a, 8) for d in dumps]
            if all(v == vals[0] for v in vals):
                vl_stable += 1
    if vl_rows:
        add('menu value-list rows stable in every state', vl_stable == vl_rows,
            '%d/%d rows byte-identical' % (vl_stable, vl_rows))
    return out


def stable_region_summary(dumps, intervals, changed_addrs):
    """Per region: compared bytes, stable bytes, notable anchors."""
    stats = {}
    for lo, hi in intervals:
        for a in range(lo, hi):
            if a in changed_addrs:
                continue
            reg = region_of(a)
            k = reg['name']
            s = stats.setdefault(k, dict(region=reg, stable=0, total=0, first=None, last=None))
            s['stable'] += 1
            if s['first'] is None:
                s['first'] = a
            s['last'] = a
    # totals per region (compared bytes, including changed)
    for lo, hi in intervals:
        for a in range(lo, hi):
            reg = region_of(a)
            k = reg['name']
            s = stats.setdefault(k, dict(region=reg, stable=0, total=0, first=None, last=None))
            s['total'] += 1
    return stats


# ---------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description='GX9 multi-state RAM dump differential')
    ap.add_argument('dumps', nargs='*', help='GXRM dump files')
    ap.add_argument('--dump', action='append', default=[], metavar='LABEL=PATH',
                    help='explicit label (repeatable)')
    ap.add_argument('--repeat', action='append', default=[], metavar='GROUP=L1,L2',
                    help='labels that are repeats of the same state (repeatable)')
    ap.add_argument('--baseline', default=None, help='label to use as the baseline (default: first)')
    ap.add_argument('--out', default=None, help='also write the changed-word table as TSV')
    ap.add_argument('--json', action='store_true', help='machine-readable summary')
    ap.add_argument('--min-width', type=int, default=4, choices=(1, 2, 4),
                    help='report changed slots as bytes/u16/u32 (default 4)')
    ap.add_argument('--max-rows', type=int, default=200, help='cap printed rows (default 200)')
    args = ap.parse_args(argv)

    specs = parse_label_map(args.dump)
    paths = []
    for p in args.dumps:
        paths.append((None, p))
    paths = specs + paths
    if not paths:
        ap.error('give at least one dump')

    dumps = []
    for i, (lab, p) in enumerate(paths):
        if not os.path.exists(p):
            sys.exit('missing dump: %s' % p)
        label = lab or label_from_path(p) or ('S%d' % i)
        d = Dump(p, label)
        if d.magic != GXRM:
            sys.exit('%s: not a GXRM dump (%r)' % (p, d.magic))
        dumps.append(d)

    if args.baseline:
        idx = [i for i, d in enumerate(dumps) if d.label == args.baseline]
        if not idx:
            sys.exit('--baseline label %r not among %s' % (args.baseline, [d.label for d in dumps]))
        if idx[0] != 0:
            dumps.insert(0, dumps.pop(idx[0]))

    ramlit, lit_rows = load_ram_literals()
    settings = load_settings()
    mode_state = load_mode_state()
    plan = load_plan()

    intervals = common_intervals(dumps)
    compared, changed_addrs = diff_bytes(dumps, intervals)
    changed = set(changed_addrs)

    # noise floor: addresses that differ between repeats of the same state
    jitter = set()
    groups = []
    for spec in args.repeat:
        if '=' not in spec:
            sys.exit('--repeat needs GROUP=L1,L2')
        g, labs = spec.split('=', 1)
        labs = [x.strip() for x in labs.split(',') if x.strip()]
        members = [d for d in dumps if d.label in labs]
        if len(members) < 2:
            continue
        groups.append((g, [d.label for d in members]))
        total, jd = diff_bytes(members, common_intervals(members))
        jitter.update(jd)

    # group differing bytes into slots
    width = args.min_width
    slots = {}
    for a in changed_addrs:
        base = a & ~(width - 1)
        slots.setdefault(base, []).append(a)   # changed byte addresses
    slot_list = sorted(slots)

    annotated = []
    for base in slot_list:
        vals = []
        for d in dumps:
            if width == 4:
                vals.append(d.val32(base))
            elif width == 2:
                vals.append(d.val16(base))
            else:
                b = d.bytes_at(base, 1)
                vals.append(None if b is None else b[0])
        offs = [x - base for x in slots[base]]
        cls, guess, strength, ev, xref = annotate(base, offs, vals, dumps, ramlit,
                                                  settings, mode_state, jitter)
        annotated.append(dict(addr=base, width=width, values=vals, cls=cls,
                              guess=guess, strength=strength, evidence=ev,
                              xref=xref))

    # candidate readings: what does the candidate's dynamics say about its role?
    # (a differential cannot "resolve" a literal on its own -- the project rule is
    # two independent channels -- so the vocabulary is supports / not exercised /
    # check, never "resolved".)
    verdicts = []
    seen = set()
    single = len(dumps) < 2
    for rec in lit_rows:
        if rec['g9'] is None or rec['g9'] in seen:
            continue
        seen.add(rec['g9'])
        expect, why = ROLE_EXPECT.get(rec['role'], ('any', rec['role']))
        hit = None
        if not single:
            for an in annotated:
                a = an['addr']
                if a <= rec['g9'] < a + width:
                    hit = an
                    break
                if rec['role'] in ('row', 'page_base') and (a & ~7) == (rec['g9'] & ~7):
                    hit = an
                    break
        if single:
            reading, note = 'undetermined', 'one dump only: no dynamics'
        elif hit is None:
            if expect == 'stable_ok':
                reading, note = 'supports', 'role %s is a table/constant and the slot is stable' % rec['role']
            elif expect == 'stable_want':
                reading, note = 'not-exercised', 'role %s can be live state but did not move in these states' % rec['role']
            else:
                reading, note = 'stable', 'no stability expectation for role %s' % rec['role']
        else:
            if hit['cls'] in ('menu_state', 'menu_type') and rec['role'] in ('row', 'page_base'):
                reading, note = 'expected', 'menu row state/type byte moved (+2/+3 is the live byte)'
            elif expect == 'stable_want':
                reading, note = 'supports', 'role %s is live state and the slot moves' % rec['role']
            elif expect == 'stable_ok':
                reading, note = 'check', ('role %s is a table/constant but a structural field moved '
                                          '-- page rebuild or wrong candidate' % rec['role'])
            else:
                reading, note = 'moved', 'no stability expectation for role %s' % rec['role']
        verdicts.append(dict(rec=rec, verdict=reading, note=note,
                             slot=(hit['addr'] if hit else None),
                             cls=(hit['cls'] if hit else None)))

    stable_stats = stable_region_summary(dumps, intervals, changed)
    anchors = anchor_checks(dumps)

    # ------------------------------------------------------------ render text
    lines = []
    W = lines.append
    W('# GX9 multi-state RAM dump differential')
    W('')
    W('## 0. inputs')
    W('')
    W('| label | file | size | fmt | state | flags | tries | blocks | bytes |')
    W('|---|---|---:|---|---:|---|---:|---:|---:|')
    for d in dumps:
        try:
            shown = os.path.relpath(d.path, ROOT).replace('\\', '/')
        except ValueError:
            shown = d.path.replace('\\', '/')
        W('| %s | %s | %d | v%d%s | %s | %s | %s | %d | %d |' % (
            d.label, shown, d.size, d.ver,
            ' (truncated)' if d.truncated else '',
            '-' if d.state is None else d.state,
            '-' if d.state is None else ('deep' if d.deep else '') + ('repeat' if d.repeat else ''),
            '-' if d.tries is None else d.tries,
            len(d.blocks), d.total()))
    for d in dumps:
        if d.bad:
            W('')
            W('- **%s**: %s' % (d.label, '; '.join(d.bad)))
        if d.truncated:
            W('- **%s**: truncated file -- only %d of %d blocks used' % (
                d.label, len(d.blocks), d.count))
    W('')
    W('## 1. coverage')
    W('')
    W('| item | value |')
    W('|---|---:|')
    W('| dumps | %d |' % len(dumps))
    W('| comparable bytes (intersection) | %d |' % compared)
    W('| changed bytes | %d |' % len(changed_addrs))
    W('| stable bytes | %d (%.4f%%) |' % (compared - len(changed_addrs),
                                         100.0 * (compared - len(changed_addrs)) / compared if compared else 0))
    W('| changed slots (%d B) | %d |' % (width, len(annotated)))
    if jitter:
        W('| jitter bytes (same-state repeats) | %d |' % len(jitter))
    if plan and dumps[0].block_sig() == tuple((a, l) for a, l, _ in dumps[0].blocks):
        plan_bytes = sum(l for _, l, _ in dumps[0].blocks)
        W('| plan bytes (out/ramdump_plan.tsv) | %d |' % plan_bytes)
    W('')

    W('## 2. stable region (identical in every state) -> structural anchors')
    W('')
    W('| region | stable B | compared B | % | first addr |')
    W('|---|---:|---:|---:|---|')
    for k in sorted(stable_stats, key=lambda x: -stable_stats[x]['stable']):
        s = stable_stats[k]
        pct = 100.0 * s['stable'] / s['total'] if s['total'] else 0.0
        W('| %s | %d | %d | %.3f | %s |' % (
            k, s['stable'], s['total'], pct,
            hexs(s['first']) if s['first'] else '-'))
    W('')
    W('### 2.1 anchor re-checks')
    W('')
    W('| anchor | result | detail |')
    W('|---|---|---|')
    for a in anchors:
        W('| %s | %s | %s |' % (a['name'], 'PASS' if a['ok'] else 'FAIL', a['detail']))
    W('')

    W('## 3. changed region (state-related words)')
    W('')
    if not annotated:
        W('No differences.  Either the states did not differ, or the dumps are the same file.')
    else:
        W('| # | addr | region | values | class | most likely function | strength |')
        W('|---:|---|---|---|---|---|---|')
        for i, an in enumerate(annotated[:args.max_rows]):
            reg = region_of(an['addr'])
            W('| %d | %s | %s+%s | %s | %s | %s | %s |' % (
                i + 1, hexs(an['addr']), reg['short'],
                ('%#x' % reg['off']) if reg['off'] is not None else '-',
                fmt_values(an['values'], dumps), an['cls'], an['guess'], an['strength']))
        if len(annotated) > args.max_rows:
            W('')
            W('(%d more slots not shown; use --max-rows)' % (len(annotated) - args.max_rows))
        W('')
        W('### 3.1 evidence per slot')
        W('')
        for i, an in enumerate(annotated[:args.max_rows]):
            W('%d. `%s` [%s] %s -- %s' % (i + 1, hexs(an['addr']), an['strength'],
                                          an['guess'], an['evidence']))
        W('')
        by_cls = {}
        for an in annotated:
            by_cls.setdefault(an['cls'], []).append(an)
        W('### 3.2 by class')
        W('')
        W('| class | slots | bytes |')
        W('|---|---:|---:|')
        for k in sorted(by_cls, key=lambda x: -len(by_cls[x])):
            W('| %s | %d | %d |' % (k, len(by_cls[k]), len(by_cls[k]) * width))
        W('')

    W('## 4. cross-reference with the project tables')
    W('')
    n_cand = len(verdicts)
    touched = [v for v in verdicts if v['slot'] is not None]
    W('- candidates in out/ram_literals_final.tsv with a GX9 address: **%d** '
      '(%d distinct addresses; the table has one row per GX80 literal)' % (
          n_cand, len({v['rec']['g9'] for v in verdicts})))
    W('- of those, touched by a changed slot in this run: **%d**' % len(touched))
    for tag, label in (('supports', 'dynamics support the GX80 role'),
                       ('expected', 'the moved byte is the expected live byte'),
                       ('check', 'structural field moved -- check the candidate'),
                       ('not-exercised', 'live-state role, not exercised by these states'),
                       ('stable', 'stable, no role expectation'),
                       ('undetermined', 'undetermined')):
        n = len([v for v in verdicts if v['verdict'] == tag])
        W('- %s: **%d**' % (label, n))
    W('')
    if touched:
        W('| GX80 literal | role | GX9 candidate | slot | class | reading | why |')
        W('|---|---|---|---|---|---|---|')
        for v in touched[:args.max_rows]:
            r = v['rec']
            W('| %s | %s | %s | %s | %s | **%s** | %s |' % (
                hexs(r['g80']), r['role'], hexs(r['g9']),
                hexs(v['slot']) if v['slot'] else '-',
                v['cls'] or '-', v['verdict'], v['note']))
        W('')
    check = [v for v in verdicts if v['verdict'] == 'check']
    if check:
        W('### 4.1 candidates that need a second look')
        W('')
        for v in check[:args.max_rows]:
            W('- %s (%s) -> %s : %s' % (hexs(v['rec']['g80']), v['rec']['role'],
                                        hexs(v['rec']['g9']), v['note']))
        W('')
    if settings:
        hit_s = sorted({s['addr'] for an in annotated for s in an['xref']['settings']})
        W('- settings_final dst addresses touched: **%d**%s' % (
            len(hit_s), (' (' + ', '.join(hexs(a) for a in hit_s[:12]) + ')') if hit_s else ''))
    if mode_state:
        hit_m = sorted({m['addr'] for an in annotated for m in an['xref']['mode']})
        W('- mode_state.tsv addresses touched: **%d** of %d%s' % (
            len(hit_m), len(mode_state), (' (' + ', '.join(hexs(a) for a in hit_m) + ')') if hit_m else ''))
    W('')

    W('## 5. noise floor')
    W('')
    if not groups:
        W('No --repeat groups given.  Without two dumps of the SAME state there is no '
          'measured noise floor: every changed slot is only a *candidate* state word '
          '(the boot/mount event itself perturbs a few counters, see '
          'reports/diff-dump.md 5.4).')
    else:
        for g, labs in groups:
            W('- group `%s` (repeats: %s)' % (g, ', '.join(labs)))
        W('- jitter slots (differ between repeats of one state): **%d**' % len(
            [a for a in jitter if a in {an['addr'] for an in annotated}]))
        W('- these are excluded from "state-related" by construction')
    W('')

    W('## 6. caveats')
    W('')
    W('1. A differential is ONE dynamic channel.  It can confirm or falsify a candidate '
      'and bind a struct offset to an action; it cannot replace the static operand '
      'channel (out/ram_map.tsv).  The project rule "two independent channels" is '
      'unchanged.')
    W('2. All dumps share the sample point (inside the card-mount call).  That makes the '
      'mount-event noise cancel between states, but it also means the dump shows the '
      'camera *as the mount event sees it*, before the rest of the system is notified '
      '(reports/loader-hook.md 1.3).')
    W('3. Writing the dump file changes FAT/FS buffers in RAM before the first block is '
      'read.  The same operations happen in every state, so they cancel in the diff -- '
      'but a slot that tracks "files on card" will still move between the first and '
      'second dump of the same state (use --repeat to detect it).')
    W('4. A changed slot is not proof of "this GX80 literal": without a GX80 gold sample '
      'there is no value-equality test.  Strength grades are about the *evidence for the '
      'guess*, not about resolving a literal.')

    text = '\n'.join(lines) + '\n'

    if args.json:
        print(json.dumps(dict(
            dumps=[dict(label=d.label, path=d.path, size=d.size, ver=d.ver,
                        state=d.state, flags=d.flags, tries=d.tries,
                        blocks=len(d.blocks), bytes=d.total(),
                        truncated=d.truncated, bad=d.bad) for d in dumps],
            compared=compared, changed_bytes=len(changed_addrs),
            stable_bytes=compared - len(changed_addrs),
            jitter_bytes=len(jitter),
            slots=[dict(addr=hex(an['addr']), width=an['width'],
                        values=[None if v is None else hex(v) for v in an['values']],
                        cls=an['cls'], guess=an['guess'], strength=an['strength'],
                        evidence=an['evidence']) for an in annotated],
            anchors=anchors,
            candidates=dict(total=n_cand, touched=len(touched),
                            supports=len([v for v in verdicts if v['verdict'] == 'supports']),
                            expected=len([v for v in verdicts if v['verdict'] == 'expected']),
                            check=len([v for v in verdicts if v['verdict'] == 'check']),
                            not_exercised=len([v for v in verdicts if v['verdict'] == 'not-exercised']),
                            undetermined=len([v for v in verdicts if v['verdict'] == 'undetermined'])),
        ), indent=2, ensure_ascii=False))
    else:
        sys.stdout.write(text)

    if args.out:
        with open(args.out, 'w', encoding='utf-8') as f:
            f.write('addr\twidth\t%s\tclass\tguess\tstrength\tevidence\n' %
                    '\t'.join(d.label for d in dumps))
            for an in annotated:
                f.write('%s\t%d\t%s\t%s\t%s\t%s\t%s\n' % (
                    hexs(an['addr']), an['width'],
                    '\t'.join('-' if v is None else hex(v) for v in an['values']),
                    an['cls'], an['guess'], an['strength'], an['evidence']))
        sys.stderr.write('wrote %s (%d slots)\n' % (args.out, len(annotated)))

    return 0


if __name__ == '__main__':
    sys.exit(main())
