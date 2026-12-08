#!/usr/bin/env python3
"""find_surface.py -- GX9 display-surface descriptor hunter (read-only).

Why this script exists
----------------------
Pixel-hunting failed because the framebuffers are NOT inside the dumped windows.
The display subsystem does keep descriptors in RAM, and the field offsets are
proven by disassembly (see reports/surface-hunt.md):

  Surface record S (created by sub_04809F30, 0x18 bytes):
      +0x00 u32  alloc handle           (return of 0x483D40E)
      +0x04 u32  surface id             (from 0x47F7CF2, the "EGLSurface")
      +0x08 u16  width                  (strh at 0x04809FD4)
      +0x0a u16  height                 (strh at 0x04809FDA)
      +0x0c u16  stride                 (0 at create; set to width*4 at 0x047F2418)
      +0x0e u16  front index 0/1        (strh at 0x04809FE6, cmd 0xE010)
      +0x10 u32  buffer A               (cmd 0xE012, bit28 = bus-handle flag)
      +0x14 u32  buffer B               (cmd 0xE011)

  Screen entry E:  E+0x2c -> S          (str at 0x047F241C)

  Plane-source input struct P (consumed by plane_set_source 0x0405F850):
      +0x00 mode, +0x04 plane id, +0x08 buffer, +0x0c stride,
      +0x10 bpp/format, +0x14 flags, +0x18 width, +0x1c height, +0x20 flag

  Plane registry record R (0x44 bytes, 0x05F8D890 + n*0x44; written by
  0x0405F850 after (stride+0x3f)>>6 etc.):
      +0x00 handle, +0x04 mode, +0x08 plane id, +0x0c buffer,
      +0x10 crop end, +0x14 (stride+63)>>6, +0x18 width, +0x1c height, +0x20 bpp

This script scans a GXRM dump for structures that satisfy those layouts and
writes a TSV.  It never writes to the dump; output defaults to stdout.

Usage:
  python port/gx9/find_surface.py                       # human report
  python port/gx9/find_surface.py --tsv out/surface_candidates.tsv
  python port/gx9/find_surface.py --dump out/ramdump/GX9RAM3.BIN \
                                  --dump out/ramdump/GX9RAM_full.BIN
"""
import argparse
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
DEFAULT_DUMPS = [os.path.join(ROOT, 'out', 'ramdump', 'GX9RAM3.BIN'),
                 os.path.join(ROOT, 'out', 'ramdump', 'GX9RAM_full.BIN')]

# ---- facts proven in reports/surface-hunt.md -------------------------------
BUF_FLAG = 0x10000000          # disp.c / gx9 swap path: bus-handle bit
DRAM_LO, DRAM_HI = 0x04000000, 0x0A000000
SURF_SIZE = 0x18
REG_SIZE = 0x44
REG_BASE = 0x05F8D890          # surface-record registry used by plane_set_source
REG_ALT = 0x05F8D7D0           # 0xC0 before REG_BASE: separate 0x44 record

GEOM_W = (320, 480, 640, 720, 800, 864, 960, 1024, 1280, 1440, 1920, 2048, 2560, 3840)
GEOM_H = (240, 270, 360, 400, 480, 540, 576, 600, 720, 768, 930, 1080, 1200, 2160)


# --------------------------------------------------------------------- dump
def parse_dump(path):
    """Return [(base, bytes)] from a GXRM v1 dump (addr/len interleaved)."""
    raw = open(path, 'rb').read()
    if raw[:4] != b'GXRM':
        raise SystemExit('not a GXRM dump: %s (%r)' % (path, raw[:4]))
    count = struct.unpack_from('<I', raw, 8)[0]
    off, blocks = 16, []
    for _ in range(count):
        addr, ln = struct.unpack_from('<II', raw, off)
        off += 8
        blocks.append((addr, raw[off:off + ln]))
        off += ln
    return blocks


def reader(blocks):
    def rd(addr, n):
        for a, d in blocks:
            if a <= addr and addr + n <= a + len(d):
                return d[addr - a:addr - a + n]
        return None
    return rd


# ------------------------------------------------------------------ helpers
def is_ptr(v):
    """Plausible DRAM pointer, with or without the bit28 bus-handle flag."""
    p = v & ~BUF_FLAG
    return (v & 0xF0000000) in (0x00000000, BUF_FLAG) and DRAM_LO <= p < DRAM_HI and (p & 3) == 0


def as_ptr(v):
    return v & ~BUF_FLAG


def signed16(v):
    return struct.unpack('<h', struct.pack('<H', v))[0]


# ------------------------------------------------------- surface records
def scan_surfaces(rd, limit):
    """Match the 0x18-byte surface-record layout."""
    hits = []
    # iterate over the dumped windows in 2-byte steps (u16 alignment)
    for base, data in limit:
        for off in range(0, len(data) - SURF_SIZE, 2):
            addr = base + off
            w, h, stride, idx = struct.unpack_from('<4H', data, off + 8)
            if not (GEOM_W[0] <= w <= GEOM_W[-1] and GEOM_H[0] <= h <= GEOM_H[-1]):
                continue
            if idx > 1:
                continue
            hint = any(abs(w - g) <= 8 for g in GEOM_W) and any(abs(h - g) <= 8 for g in GEOM_H)
            if not hint:
                continue
            ba, bb = struct.unpack_from('<II', data, off + 0x10)
            if not (is_ptr(ba) and is_ptr(bb)):
                continue
            a0, b0 = as_ptr(ba), as_ptr(bb)
            frame = stride * h if stride else 0
            geom = w * h * 4
            d = abs(a0 - b0)
            score = 0
            why = []
            if stride and abs(stride - w * 4) <= 8:
                score += 3; why.append('stride=w*4')
            if stride and any(abs(stride - w * bpp) <= 8 for bpp in (2, 3, 4)):
                score += 1
            if frame and d == frame:
                score += 4; why.append('bufB-bufA=stride*h')
            if geom and d == geom:
                score += 3; why.append('bufB-bufA=w*h*4')
            if d and (d % 0x1000) == 0 and 0x10000 <= d <= 0x1000000:
                score += 1; why.append('delta=0x%x' % d)
            hnd, sid = struct.unpack_from('<II', data, off)
            if hnd and hnd < 0x01000000:
                score += 1; why.append('handle')
            if is_ptr(sid):
                score += 1; why.append('sid=ptr')
            if score >= 5:
                hits.append(dict(kind='surface', addr=addr, w=w, h=h, stride=stride,
                                 idx=idx, bufA=ba, bufB=bb, score=score,
                                 why=','.join(why), extra=(hnd, sid)))
    return hits


# ------------------------------------------------- plane registry records
def scan_registry(rd, blocks):
    """Match the 0x44-byte plane registry record written by plane_set_source."""
    meta = {}
    for base, data in blocks:
        end = base + len(data)
        for regbase, tag in ((REG_BASE, 'reg'), (REG_ALT, 'regalt')):
            for n in range(4):
                a = regbase + n * REG_SIZE
                if not (base <= a and a + REG_SIZE <= end):
                    continue
                raw = rd(a, REG_SIZE)
                if raw is None or a in meta:
                    continue
                hnd, mode, pid, buf, crop = struct.unpack_from('<5I', raw, 0)
                stride64, w, h, bpp = struct.unpack_from('<4I', raw, 0x14)
                if not is_ptr(buf):
                    continue
                if not (GEOM_W[0] <= w <= GEOM_W[-1] and GEOM_H[0] <= h <= GEOM_H[-1]):
                    continue
                if not (1 <= stride64 <= 0x4000):
                    continue
                meta[a] = dict(kind='plane', addr=a, w=w, h=h, stride=stride64 * 64,
                               idx=0, bufA=buf, bufB=crop, score=6,
                               why='stride=(+0x14)<<6;plane_id=%d;slot=%d' % (pid, n),
                               extra=(hnd, mode))
    return list(meta.values())


# -------------------------------------------------------- mode / geometry
def fixed_rows(rd):
    """Rows whose addresses are proven by disassembly, still read from the dump.

    SCR_LCD = 0x07F98248 (screen entry; +0x2c -> S).  The two entries are 0x38
    apart, exactly like GX80's SCR_LCD/SCR_TV (disp.c:32-33).
    Entry 0 is the LCD screen entry used by the swap caller at 0x047F2E42
    (`ldr r0,=0x07F982C8; subs r0,#0x80`), entry 1 is SCR_TV (=+0x38).
    """
    out = []
    for name, a in (('SCR_LCD', 0x07F98248), ('SCR_TV', 0x07F98280)):
        raw = rd(a, 0x38)
        if raw is None:
            continue
        s_ptr = struct.unpack_from('<I', raw, 0x2c)[0]
        if not (DRAM_LO <= s_ptr < DRAM_HI):
            s_ptr = 0
        rec = rd(s_ptr, SURF_SIZE) if s_ptr else None
        if rec:
            w, h, stride, idx = struct.unpack_from('<4H', rec, 8)
            ba, bb = struct.unpack_from('<II', rec, 0x10)
            out.append(dict(kind='screen_entry', addr=a, w=w, h=h, stride=stride,
                            idx=idx, bufA=ba, bufB=bb, score=15,
                            why='%s+0x2c->%08X;disp=(%d,%d)' % (
                                name, s_ptr,
                                struct.unpack_from('<H', raw, 0x18)[0],
                                struct.unpack_from('<H', raw, 0x1c)[0]),
                            extra=(s_ptr, 0)))
        else:
            out.append(dict(kind='screen_entry', addr=a, w=0, h=0, stride=0, idx=0,
                            bufA=0, bufB=0, score=1, why=name + ' (no surface yet)',
                            extra=(0, 0)))
    return out


def report_mode_tables(rd):
    out = []
    a = 0x07F98248                       # mode table, 2 x 0x38, live dump
    for n in range(2):
        raw = rd(a + n * 0x38, 0x40)
        if not raw:
            break
        f = struct.unpack_from('<4f', raw, 0)
        rec = struct.unpack_from('<6I', raw, 0x18)
        rec2 = struct.unpack_from('<4I', raw, 0x30)
        out.append((a + n * 0x38, f, rec, rec2))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dump', action='append', default=None)
    ap.add_argument('--tsv', default=None)
    ap.add_argument('--min-score', type=int, default=5)
    args = ap.parse_args()

    paths = args.dump or DEFAULT_DUMPS
    blocks = []
    for p in paths:
        blocks += parse_dump(p)
    rd = reader(blocks)

    surf = scan_surfaces(rd, blocks)
    reg = scan_registry(rd, blocks)
    rows = surf + reg + fixed_rows(rd)
    rows.sort(key=lambda r: (-r['score'], r['addr']))

    lines = ['addr\tkind\tw\th\tstride\tidx\tbufA\tphysA\tbufB\tphysB\tbufB-bufA\tscore\tevidence']
    for r in rows:
        if r['score'] < args.min_score:
            continue
        pa, pb = as_ptr(r['bufA']), as_ptr(r['bufB'])
        lines.append('%08X\t%s\t%d\t%d\t%d\t%d\t%08X\t%08X\t%08X\t%08X\t0x%X\t%d\t%s' % (
            r['addr'], r['kind'], r['w'], r['h'], r['stride'], r['idx'],
            r['bufA'], pa, r['bufB'], pb, abs(pa - pb), r['score'], r['why']))

    text = '\n'.join(lines) + '\n'
    if args.tsv:
        open(args.tsv, 'w', encoding='utf-8', newline='\n').write(text)
        print('wrote %s (%d rows)' % (args.tsv, len(lines) - 1), file=sys.stderr)
    else:
        print(text)

    mt = report_mode_tables(rd)
    if mt:
        print('# mode table @0x07F98248 (w1,h1,w2,h2 @+0x18, render w,h @+0x30)', file=sys.stderr)
        for addr, f, rec, rec2 in mt:
            print('  %08X  scale=%.3f  disp=(%d,%d) image=(%d,%d) render=(%d,%d)' % (
                addr, f[0], rec[0], rec[1], rec[2], rec[3], rec2[0], rec2[1]), file=sys.stderr)


if __name__ == '__main__':
    main()
