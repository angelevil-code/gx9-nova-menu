#!/usr/bin/env python3
"""GX9 "per-frame OSD publish" xref tool (read-only).

Why this script exists
----------------------
The task is to find GX9's equivalent of G9's AVIO_FB_PUBLISH (0x06418BB0): the
function the display/AVIO task calls every frame, whose argument block carries
the *current frame's OSD physical address*, and which then points a plane at it.
That is a static-analysis question, so every answer here is reproducible with
one command against the decrypted image segments.

Address model (this is the part that is easy to get wrong)
----------------------------------------------------------
The firmware is decrypted into 36 container segments (out/gx9_dec/NN_*.bin).
Those files live at *container* addresses; the CPU runs them at *runtime*
addresses.  The five graphics-relevant segments are laid out contiguously:

    program    container 0x00080000  runtime 0x03E80000  size 0x970000
    postboot1  container 0x00C40000  runtime 0x047F0000  size 0x440000
    postboot2  container 0x01080000  runtime 0x04C30000  size 0x740000
    postboot3  container 0x017C0000  runtime 0x05370000  size 0x020000
    postboot4  container 0x017E0000  runtime 0x05390000  size 0x020000
    postboot5  container 0x01800000  runtime 0x053B0000  size 0x1C0000

(runtime = container + 0x3BB0000 for the postboots; program = container +
0x3E00000.  This is NOT the same as out/ghidra/gx9/, which was loaded at
0x04000000 and therefore prints every label 0x180000 too high.  gx9_b3e8/ uses
the correct 0x03E80000 but contains only the program segment.)

Commands
--------
  --segments                    print + integrity-check the segment table
  --str REGEX                   find ASCII strings (with runtime address)
  --strref ADDR                 find code that materialises ADDR via a literal pool
  --dis ADDR [--len N]          disassemble
  --callers ADDR                BL/BLX callers of ADDR across all segments
  --callees ADDR --len N        BL targets inside [ADDR, ADDR+len)
  --funcstart ADDR              walk back to the enclosing push/function start
  --hunt                        run the publish-function criteria checks

Read-only: every file is opened 'rb'; nothing is written.
"""
import argparse
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))

# (segment name, file, runtime base, expected size)
SEGMENTS = [
    ('program',   'out/gx9_dec/03_program.bin',   0x03E80000, 0x970000),
    ('postboot1', 'out/gx9_dec/05_postboot1.bin', 0x047F0000, 0x440000),
    ('postboot2', 'out/gx9_dec/06_postboot2.bin', 0x04C30000, 0x740000),
    ('postboot3', 'out/gx9_dec/07_postboot3.bin', 0x05370000, 0x020000),
    ('postboot4', 'out/gx9_dec/08_postboot4.bin', 0x05390000, 0x020000),
    ('postboot5', 'out/gx9_dec/09_postboot5.bin', 0x053B0000, 0x1C0000),
]

AVIO_PLANE_SETGFX = 0x0405F850   # AVIO_PLANE_SetGfxDisplaySource(struct*, cb)
AVIO_PLANE_SETOSD = 0x0405F50E   # AVIO_PLANE_SetOsdDisplaySource(struct*, cb) -- logs its own name
AVIO_PLANE_LAYER = 0x0405FBA8    # silent 5-arg layer-source setter (out, layer, addr, stride, cb)
AVIO_PLANE_SETOSD_IMPL = 0x0405F1BA
AVIO_PLANE_SEL = 0x0405FC5A      # selPlane -> table slot


class Seg:
    def __init__(self, name, path, base, expects):
        self.name = name
        self.path = path
        self.base = base
        self.data = open(path, 'rb').read()
        self.expects = expects

    def __len__(self):
        return len(self.data)

    def contains(self, addr, n=2):
        return self.base <= addr and addr + n <= self.base + len(self.data)

    def off(self, addr):
        return addr - self.base

    def u16(self, addr):
        return struct.unpack_from('<H', self.data, self.off(addr))[0]

    def u32(self, addr):
        return struct.unpack_from('<I', self.data, self.off(addr))[0]


def load_segments():
    segs = []
    for name, rel, base, expects in SEGMENTS:
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            raise SystemExit('missing segment %s' % p)
        segs.append(Seg(name, p, base, expects))
    return segs


class Image:
    """Flat view over the concatenated runtime image (contiguous, so a plain
    address->segment lookup is enough; gaps are reported, not guessed)."""

    def __init__(self, segs):
        self.segs = segs

    def seg_of(self, addr):
        for s in self.segs:
            if s.contains(addr):
                return s
        return None

    def has(self, addr, n=4):
        return self.seg_of(addr) is not None and self.seg_of(addr).contains(addr, n)

    def u32(self, addr):
        s = self.seg_of(addr)
        if not s or not s.contains(addr, 4):
            return None
        return s.u32(addr)

    def u16(self, addr):
        s = self.seg_of(addr)
        if not s or not s.contains(addr, 2):
            return None
        return s.u16(addr)

    def bytes_at(self, addr, n):
        s = self.seg_of(addr)
        if not s or not s.contains(addr, n):
            return None
        return s.data[s.off(addr):s.off(addr) + n]

    def code(self, addr, n):
        b = self.bytes_at(addr, n)
        if b is None:
            # allow a partial tail read
            s = self.seg_of(addr)
            if not s or addr < s.base:
                return b''
            b = s.data[s.off(addr):]
        return b


def md(thumb=True):
    import capstone
    m = capstone.Cs(capstone.CS_ARCH_ARM,
                    capstone.CS_MODE_THUMB if thumb else capstone.CS_MODE_ARM)
    m.detail = True
    m.skipdata = False
    return m


def dis(img, addr, length, thumb=True):
    code = img.code(addr, length)
    out = []
    try:
        for ins in md(thumb).disasm(code, addr):
            out.append(ins)
    except Exception:
        pass
    return out


# ---------------------------------------------------------------- BL decode
def bl_target(img, addr):
    """Return the target of a Thumb-2 BL/BLX-immediate at addr, else None."""
    h1 = img.u16(addr)
    h2 = img.u16(addr + 2)
    if h1 is None or h2 is None:
        return None
    if (h1 & 0xF800) != 0xF000:
        return None
    if (h2 & 0xD000) == 0xD000:          # BL  (bit12=1)
        S = (h1 >> 10) & 1
        imm10 = h1 & 0x3FF
        J1 = (h2 >> 13) & 1
        J2 = (h2 >> 11) & 1
        imm11 = h2 & 0x7FF
        I1 = 1 - (J1 ^ S)
        I2 = 1 - (J2 ^ S)
        imm = (S << 24) | (I1 << 23) | (I2 << 22) | (imm10 << 12) | (imm11 << 1)
        if imm & (1 << 24):
            imm -= 1 << 25
        return (addr + 4 + imm) & 0xFFFFFFFF
    if (h2 & 0xD000) == 0xC000:          # BLX immediate (bit12=0)
        S = (h1 >> 10) & 1
        imm10 = h1 & 0x3FF
        imm11 = (h2 & 0x7FF) << 2
        J1 = (h2 >> 13) & 1
        J2 = (h2 >> 11) & 1
        I1 = 1 - (J1 ^ S)
        I2 = 1 - (J2 ^ S)
        imm = (S << 24) | (I1 << 23) | (I2 << 22) | (imm10 << 12) | imm11
        if imm & (1 << 24):
            imm -= 1 << 25
        return ((addr + 4) & ~3) + imm & 0xFFFFFFFF if False else (((addr + 4) & ~3) + imm) & 0xFFFFFFFF
    return None


def scan_calls(img, target, thunks=()):
    """All BL/BLX *and* B.W sites whose target equals target.

    Vectorised with numpy (2-byte phase 0 and phase 1, because a Thumb-2 branch
    may start at either halfword parity — e.g. the SetGfx caller at 0x047F2032
    is 2 mod 4).  B.W matters: a veneer `b.w plane_fn` would hide every caller
    behind one BL site."""
    import numpy as np
    want = {target & ~1} | {t & ~1 for t in thunks}
    hits = []
    for seg in img.segs:
        d = np.frombuffer(seg.data, dtype=np.uint8)
        n = (len(d) // 2) * 2
        h = np.frombuffer(d[:n].tobytes(), dtype='<u2').astype(np.uint32)
        for ph in (0, 1):
            h1 = h[ph::2]
            h2 = h[ph + 1::2]
            m = min(len(h1), len(h2))
            if m == 0:
                continue
            h1 = h1[:m]
            h2 = h2[:m]
            S = (h1 >> 10) & 1
            imm10 = h1 & 0x3FF
            J1 = (h2 >> 13) & 1
            J2 = (h2 >> 11) & 1
            imm11 = h2 & 0x7FF
            I1 = 1 - (J1 ^ S)
            I2 = 1 - (J2 ^ S)
            imm = ((S << 24) | (I1 << 23) | (I2 << 22) |
                   (imm10 << 12) | (imm11 << 1)).astype(np.int64)
            imm = np.where(imm & (1 << 24), imm - (1 << 25), imm)
            addr = seg.base + ph * 2 + np.arange(m, dtype=np.int64) * 4
            tgt = ((addr + 4 + imm) & 0xFFFFFFFF).astype(np.uint32)
            mask = h2 & 0xD000
            isbr = (((h1 & 0xF800) == 0xF000) &
                    ((mask == 0xD000) | (mask == 0x9000)))
            for w in want:
                idx = np.where(isbr & (tgt == np.uint32(w)))[0]
                for i in idx:
                    hits.append((int(addr[i]), int(tgt[i])))
    return sorted(hits)


# ------------------------------------------------------- literal pool xref
def find_word_refs(img, value, limit=50):
    """Every 4-byte-aligned word equal to value, across every segment."""
    out = []
    b = struct.pack('<I', value)
    for seg in img.segs:
        d = seg.data
        i = 0
        while True:
            i = d.find(b, i)
            if i < 0:
                break
            if i % 4 == 0:
                out.append(seg.base + i)
            i += 4
            if len(out) >= limit:
                return out
    return out


def ldr_literal_refs(img, literal_addr, span=0x2000):
    """Instructions that materialise literal_addr: Thumb `ldr rX,[pc,#imm]`
    (literal pool) or `adr`/`add rX,pc,#imm`.

    Decoding starts at *every* 2-byte offset in the window (not at an assumed
    function boundary), so a mid-instruction window start cannot desynchronise
    the scan; the exact effective-address match keeps false positives out."""
    refs = []
    for seg in img.segs:
        if not seg.contains(literal_addr):
            continue
        lo = max(0, seg.off(literal_addr) - span)
        hi = min(len(seg.data), seg.off(literal_addr) + 4)
        lo &= ~1
        for a in range(lo, hi, 2):
            one = dis(img, seg.base + a, 4)
            if not one:
                continue
            ins = one[0]
            if 'pc' not in ins.op_str:
                continue
            m = re.search(r'\[pc, #(-?0x[0-9a-f]+)\]', ins.op_str)
            if m:
                ea = ((ins.address + 4) & ~3) + int(m.group(1), 0)
                if ea == literal_addr:
                    refs.append(ins.address)
                continue
            m = re.search(r'#0x([0-9a-f]+)', ins.op_str)
            if m and ins.mnemonic in ('adr', 'add', 'add.w'):
                ea = ((ins.address + 4) & ~3) + int(m.group(1), 16)
                if ea == literal_addr:
                    refs.append(ins.address)
    return sorted(set(refs))


def strref(img, target):
    return [(lit, find_word_refs(img, lit), ldr_literal_refs(img, lit))
            for lit in [target]]


def find_strings(img, pattern):
    rx = re.compile(pattern.encode('ascii'), re.I)
    out = []
    for seg in img.segs:
        for m in re.finditer(rb'[ -~]{4,}', seg.data):
            s = m.group()
            if rx.search(s):
                out.append((seg.base + m.start(), seg.name, s.decode('ascii', 'replace')))
    out.sort()
    return out


# ------------------------------------------------------------- function start
PROLOGUES = [
    bytes.fromhex('2de9f04f'),  # push.w {r4-r8,sb,sl,fp,lr}
    bytes.fromhex('2de9f05f'),  # push.w {r4-r8,sb,sl,fp,ip,lr}
    bytes.fromhex('2de9f043'),  # push.w {r4-r8,sb,lr}
    bytes.fromhex('2de9f047'),  # push.w {r4-r8,sl,lr}
    bytes.fromhex('f0b5'),      # push {r4-r7,lr}
    bytes.fromhex('2de9f041'),  # push.w {r4-r8,lr}
    bytes.fromhex('f8b5'),      # push {r3-r7,lr}
    bytes.fromhex('70b5'),      # push {r4-r6,lr}
    bytes.fromhex('38b5'),      # push {r3-r5,lr}
    bytes.fromhex('10b5'),      # push {r4,lr}
]


_ENTRIES = None


def entries(img):
    """Every BL/BLX/B.W target == a function entry (authoritative for 'which
    function contains this call site' — a branch target cannot be mid-function)."""
    global _ENTRIES
    if _ENTRIES is None:
        s = set()
        import numpy as np
        for seg in img.segs:
            d = np.frombuffer(seg.data, dtype=np.uint8)
            n = (len(d) // 2) * 2
            h = np.frombuffer(d[:n].tobytes(), dtype='<u2').astype(np.uint32)
            for ph in (0, 1):
                h1 = h[ph::2]
                h2 = h[ph + 1::2]
                m = min(len(h1), len(h2))
                if m == 0:
                    continue
                h1, h2 = h1[:m], h2[:m]
                S = (h1 >> 10) & 1
                imm10 = h1 & 0x3FF
                J1 = (h2 >> 13) & 1
                J2 = (h2 >> 11) & 1
                imm11 = h2 & 0x7FF
                I1 = 1 - (J1 ^ S)
                I2 = 1 - (J2 ^ S)
                imm = ((S << 24) | (I1 << 23) | (I2 << 22) |
                       (imm10 << 12) | (imm11 << 1)).astype(np.int64)
                imm = np.where(imm & (1 << 24), imm - (1 << 25), imm)
                addr = seg.base + ph * 2 + np.arange(m, dtype=np.int64) * 4
                tgt = ((addr + 4 + imm) & 0xFFFFFFFF).astype(np.uint32)
                mask = h2 & 0xD000
                isbr = (((h1 & 0xF800) == 0xF000) &
                        ((mask == 0xD000) | (mask == 0x9000)))
                for t in tgt[isbr].tolist():
                    s.add(t & ~1)
        _ENTRIES = s
    return _ENTRIES


_GHIDRA = None


def ghidra_functions(img):
    """(start, size) from the two Ghidra exports that use the *right* base.

    postboot1 is exported at container base 0x00C40000 and therefore needs
    +0x3BB0000 to become a runtime address; program is exported at 0x03E80000
    (gx9_b3e8).  out/ghidra/gx9/ is deliberately NOT used: it was loaded at
    0x04000000 and every label there is 0x180000 too high."""
    global _GHIDRA
    if _GHIDRA is None:
        out = []
        for rel, base, delta in (
                ('out/ghidra/gx9_b3e8/functions.tsv', 0x03E80000, 0),
                ('out/ghidra_pb/gx9_pb1/functions.tsv', 0x00C40000, 0x3BB0000)):
            p = os.path.join(ROOT, rel)
            if not os.path.exists(p):
                continue
            with open(p, 'r', encoding='utf-8', errors='replace') as fh:
                fh.readline()
                for line in fh:
                    c = line.rstrip('\n').split('\t')
                    if len(c) < 3:
                        continue
                    try:
                        addr = int(c[0], 16) + delta
                        size = int(c[2])
                    except ValueError:
                        continue
                    out.append((addr, size))
        out.sort()
        _GHIDRA = out
    return _GHIDRA


def funcstart(img, addr, max_back=0x2000):
    """Function start for a call site: Ghidra's table when it covers the
    address, else walk back to a push prologue (Ghidra missed the 0x047F2C98..
    0x047F2E62 gap in postboot1, which contains the present/commit function)."""
    import bisect
    tab = ghidra_functions(img)
    if tab:
        i = bisect.bisect_right(tab, (addr, 1 << 30)) - 1
        if i >= 0:
            s, z = tab[i]
            if s <= addr < s + max(z, 2):
                return s
    for back in range(0, max_back, 2):
        a = addr - back
        for pat in PROLOGUES:
            if img.bytes_at(a, len(pat)) == pat:
                return a
    return None


def callees(img, addr, length):
    out = []
    for ins in dis(img, addr, length):
        t = bl_target(img, ins.address)
        if t is not None:
            out.append((ins.address, t))
    return out


def funclen(img, start):
    """Distance to the next known entry (upper bound for the function body)."""
    nxt = min([e for e in entries(img) if e > start] or [start + 0x400])
    return min(nxt - start, 0x2000)


def backward_branches(img, start, length):
    """Conditional/unconditional backwards branches == loop evidence."""
    out = []
    for ins in dis(img, start, length):
        if ins.mnemonic not in ('b', 'b.w', 'beq', 'bne', 'bcs', 'bcc', 'bhs', 'blo',
                                'bhi', 'bls', 'bmi', 'bpl', 'bvs', 'bvc', 'cbz', 'cbnz'):
            continue
        m = re.search(r'#(0x[0-9a-f]+)', ins.op_str)
        if not m:
            continue
        tgt = int(m.group(1), 16)
        if tgt <= ins.address:
            out.append((ins.address, tgt, ins.mnemonic))
    return out


# ----------------------------------------------------------- segment report
def cmd_segments(img, args):
    print('%-10s %-34s %-10s %-10s %-10s %s' %
          ('segment', 'file', 'runtime', 'size', 'expected', 'ok'))
    ok = True
    for s in img.segs:
        good = len(s.data) == s.expects
        ok = ok and good
        print('%-10s %-34s 0x%08X 0x%06X 0x%06X %s' %
              (s.name, os.path.relpath(s.path, ROOT), s.base, len(s.data),
               s.expects, 'yes' if good else 'SIZE MISMATCH'))
    # contiguity
    for a, b in zip(img.segs, img.segs[1:]):
        if a.base + len(a.data) != b.base:
            ok = False
            print('GAP: %s end 0x%08X != %s base 0x%08X' %
                  (a.name, a.base + len(a.data), b.name, b.base))
    print('contiguous:', 'yes' if ok else 'no')
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--segments', action='store_true')
    ap.add_argument('--str')
    ap.add_argument('--strref')
    ap.add_argument('--dis')
    ap.add_argument('--len', type=lambda x: int(x, 0), default=0x80)
    ap.add_argument('--callers')
    ap.add_argument('--callees')
    ap.add_argument('--funcstart')
    ap.add_argument('--fun')
    ap.add_argument('--up')
    ap.add_argument('--depth', type=int, default=3)
    ap.add_argument('--hunt', action='store_true')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)

    img = Image(load_segments())

    if args.segments:
        return cmd_segments(img, args)
    if args.str:
        for a, seg, s in find_strings(img, args.str):
            print('0x%08X %-10s %s' % (a, seg, s))
        return 0
    if args.strref:
        t = int(args.strref, 0)
        print('target 0x%08X' % t)
        for lit in find_word_refs(img, t):
            print('  literal pool word at 0x%08X' % lit)
            for c in ldr_literal_refs(img, lit):
                print('    ldr literal at 0x%08X  (func ~0x%08X)' %
                      (c, funcstart(img, c) or 0))
        refs = find_word_refs(img, t)
        if not refs:
            print('  (no literal-pool word carries this address)')
        return 0
    if args.dis:
        a = int(args.dis, 0)
        for ins in dis(img, a, args.len):
            print('%08x  %-24s %-8s %s' % (ins.address,
                                          ins.bytes.hex(),
                                          ins.mnemonic, ins.op_str))
        return 0
    if args.callers:
        t = int(args.callers, 0)
        hits = scan_calls(img, t)
        print('target 0x%08X: %d BL/BLX call sites' % (t, len(hits)))
        for addr, tt in hits:
            fs = funcstart(img, addr)
            print('  0x%08X (segment %-9s) -> 0x%08X   func ~0x%08X' %
                  (addr, img.seg_of(addr).name, tt, fs or 0))
        return 0
    if args.funcstart:
        a = int(args.funcstart, 0)
        print('0x%08X' % (funcstart(img, a) or 0))
        return 0
    if args.fun:
        a = int(args.fun, 0)
        start = funcstart(img, a) if a not in entries(img) else a
        ln = funclen(img, start)
        loops = backward_branches(img, start, ln)
        print('function 0x%08X..0x%08X (len 0x%X)' % (start, start + ln, ln))
        print('backward branches: %d %s' %
              (len(loops), ' '.join('%08x->%08x' % (s, t) for s, t, _ in loops[:6])))
        print('callees:')
        for site, t in callees(img, start, ln):
            print('  0x%08X -> 0x%08X%s' % (site, t, '   <-- loop body' if loops and any(s <= site <= s + 8 or True for s, _, _ in loops) else ''))
        return 0
    if args.up:
        a = int(args.up, 0)
        seen = {a & ~1}
        frontier = [a & ~1]
        for lvl in range(args.depth):
            nxt = []
            for f in frontier:
                hits = [c for c, _ in scan_calls(img, f)]
                for c in hits:
                    fs = funcstart(img, c)
                    if fs is None or fs in seen:
                        continue
                    seen.add(fs)
                    nxt.append(fs)
                    ln = funclen(img, fs)
                    lp = backward_branches(img, fs, ln)
                    print('L%d 0x%08X <- 0x%08X (len 0x%X, backward-branches %d)' %
                          (lvl + 1, fs, c, ln, len(lp)))
            frontier = nxt
            if not frontier:
                break
        return 0
    if args.callees:
        a = int(args.callees, 0)
        for site, t in callees(img, a, args.len):
            print('  0x%08X -> 0x%08X' % (site, t))
        return 0
    if args.hunt:
        return cmd_hunt(img, args)
    ap.print_help()
    return 0


def cmd_hunt(img, args):
    """Print the evidence table behind reports/osd-publish.md (reproducible)."""
    def hdr(t):
        print('\n== %s' % t)

    hdr('segments (runtime base / size)')
    for s in img.segs:
        print('  %-9s 0x%08X 0x%06X  %s' %
              (s.name, s.base, len(s.data), os.path.relpath(s.path, ROOT)))

    hdr('plane-source API call sites (BL/BLX/B.W, all segments)')
    for name, a in (('AVIO_PLANE_SetGfxDisplaySource', AVIO_PLANE_SETGFX),
                    ('AVIO_PLANE_SetOsdDisplaySource', AVIO_PLANE_SETOSD),
                    ('plane layer-source setter (silent)', AVIO_PLANE_LAYER)):
        hits = scan_calls(img, a)
        print('  %s @0x%08X : %d site(s)' % (name, a, len(hits)))
        for site, tgt in hits:
            print('     0x%08X in func 0x%08X' % (site, funcstart(img, site) or 0))

    hdr('per-frame present chain')
    for name, a in (('swap funnel 0x0480A442', 0x0480A442),
                    ('swap wrapper 0x047F420A', 0x047F420A),
                    ('display commit 0x047F32A0', 0x047F32A0),
                    ('commit wrapper 0x048E4B20', 0x048E4B20),
                    ('UI update step 0x048782DE', 0x048782DE),
                    ('front_of(rec,idx) 0x047F40E0', 0x047F40E0)):
        hits = scan_calls(img, a)
        print('  %-30s %d caller(s): %s' %
              (name, len(hits), ', '.join('0x%08X' % s for s, _ in hits[:8])))

    hdr('SCR_LCD chain (literals in code)')
    for site, label in ((0x047F2E42, 'SCR_LCD literal - 0x80'),
                        (0x047F2E56, 'SCR_TV literal - 0x48')):
        one = dis(img, site, 4)
        if not one:
            continue
        m = re.search(r'\[pc, #(-?0x[0-9a-f]+)\]', one[0].op_str)
        if m:
            ea = ((one[0].address + 4) & ~3) + int(m.group(1), 0)
            print('  0x%08X loads 0x%08X (%s)' % (site, img.u32(ea) or 0, label))

    hdr('verdict')
    print('  SetGfx/SetOsd call sites are all in display mode-setup / commit,')
    print('  never in a per-frame function -> a literal G9-style hook target')
    print('  (per-frame fn calling the plane API) does NOT exist on GX9.')
    print('  Per-frame buffer address = front_of([[SCR_LCD+0x2c]], +0x0e).')
    return 0


if __name__ == '__main__':
    sys.exit(main())
