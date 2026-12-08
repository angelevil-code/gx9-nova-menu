#!/usr/bin/env python3
"""GX9 display-memory analysis -- what are the two new dump windows, and is either a framebuffer?

Read-only. Input:  out/ramdump/GX9RAM3.BIN  (GXRM v1, 2 blocks: 0x07C00000 +4.5 MiB, 0x09000000 +10 MiB)
Outputs (only under out/display_cand/):
  structure.json     per-window / per-64KiB structure profile
  candidates.tsv     every image-ness candidate that survived the prefilter (sorted)
  scan.json          full scan parameters + top list
  *.png              renders of the top image-ness candidates and of reference structures

Method
  1. GXRM parse (16 B header + per-block `addr,len` + data, interleaved -- verified against
     port/gx9/analyze_ramdump.py:24-27 and payload_ramdump3.c:42-59).
  2. Structure profile: zero/0xFF/entropy per 64 KiB, 4 KiB page census, duplicate pages,
     pointer density, UI constant fills, lag-equality table (periodicity), template/jitter test,
     tile-reorder smoothness (16/32/64).
  3. Image-ness scan: for {720x480, 1280x720, 1920x1080} x {RGB565, ARGB8888, RGB888, YUYV, NV12}
     on every 4 KiB-aligned offset, prefilter by mean adjacent-byte step (prefix sums), then
     exact per-candidate metrics (horizontal/vertical neighbour correlation, row smoothness,
     edge density, luma spread) and a composite image-ness score.
  4. Render the top candidates to PNG so a human/vision check decides.

Usage:
  python port/gx9/analyze_display.py                 # full run
  python port/gx9/analyze_display.py --refs-only     # only the reference structure renders
"""
import argparse
import json
import math
import os
import struct
import sys
import zlib
from collections import Counter

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
DUMP = os.path.join(ROOT, 'out', 'ramdump', 'GX9RAM3.BIN')
OUTDIR = os.path.join(ROOT, 'out', 'display_cand')

ALIGN = 0x1000                     # candidate windows start on 4 KiB boundaries
SIZES = [(720, 480), (1280, 720), (1920, 1080)]
FORMATS = ['RGB565', 'ARGB8888', 'RGB888', 'YUYV', 'NV12']
BPP = {'RGB565': 2, 'ARGB8888': 4, 'RGB888': 3, 'YUYV': 2, 'NV12': 1}
# channel orders worth trying for the 24/32-bit formats (embedded order is usually B,G,R[,A])
ORDERS = {'ARGB8888': ['bgra', 'rgba'], 'RGB888': ['bgr', 'rgb']}
UI_CONSTANTS = [0x1F1F1F1F, 0x3F3F3F3F, 0x7F7F7F7F, 0x80808080, 0x0F0F0F0F,
                0x10101010, 0x20202020, 0xFF000000, 0x00FFFFFF, 0xFFFFFFFF]


# --------------------------------------------------------------------- dump
def parse_dump(path):
    raw = open(path, 'rb').read()
    if raw[:4] != b'GXRM':
        raise SystemExit('not a GXRM dump: %r' % raw[:4])
    ver, count, crc_field = struct.unpack_from('<III', raw, 4)
    off = 16
    blocks, hdrs = [], b''
    for _ in range(count):
        a, l = struct.unpack_from('<II', raw, off)
        off += 8
        hdrs += raw[off - 8:off]
        blocks.append((a, l, raw[off:off + l]))
        off += l
    return {
        'path': os.path.relpath(path, ROOT).replace('\\', '/'),
        'size': len(raw), 'ver': ver, 'count': count,
        'crc_field': crc_field, 'crc_recomputed': zlib.crc32(hdrs) & 0xFFFFFFFF,
        'consumed': off, 'blocks': blocks,
    }


# --------------------------------------------------------------------- basics
def entropy_from_counts(counts, n):
    p = np.asarray(counts, dtype=np.float64) / n
    p = p[p > 0]
    return float(-(p * np.log2(p)).sum())


def byte_entropy(chunk):
    counts = np.bincount(np.frombuffer(chunk, dtype=np.uint8), minlength=256)
    return entropy_from_counts(counts, len(chunk))


def eq_rate(b, lag):
    """fraction of positions where b[i] == b[i+lag] (exact bytes)."""
    if lag <= 0 or lag >= len(b):
        return None
    arr = np.frombuffer(b, dtype=np.uint8)
    return float(np.mean(arr[:-lag] == arr[lag:]))


def ptr_density(chunk, lo=0x03000000, hi=0x0B000000):
    n = len(chunk) // 4
    if n == 0:
        return 0.0, 0
    w = np.frombuffer(chunk[:n * 4], dtype='<u4')
    hit = int(np.count_nonzero((w >= lo) & (w < hi)))
    return hit / n, hit


def census_4k(chunk):
    n = len(chunk) // 4096
    if n == 0:
        return {}
    pages = np.frombuffer(chunk[:n * 4096], dtype=np.uint8).reshape(n, 4096)
    zero = np.count_nonzero(pages == 0, axis=1)
    ff = np.count_nonzero(pages == 0xFF, axis=1)
    # duplicate pages by content hash
    hashes = {}
    dup_groups = 0
    dup_extra = 0
    for i in range(n):
        h = zlib.crc32(pages[i].tobytes())
        if h in hashes:
            hashes[h] += 1
        else:
            hashes[h] = 1
    for v in hashes.values():
        if v > 1:
            dup_groups += 1
            dup_extra += v - 1
    return {
        'pages': n,
        'all_zero_pages': int(np.count_nonzero(zero == 4096)),
        'all_ff_pages': int(np.count_nonzero(ff == 4096)),
        'zero_pct_min': float(zero.min()) / 4096 * 100,
        'zero_pct_max': float(zero.max()) / 4096 * 100,
        'zero_pct_mean': float(zero.mean()) / 4096 * 100,
        'dup_page_groups': dup_groups,
        'dup_extra_pages': dup_extra,
    }


def window_map_64k(chunk, base):
    rows = []
    n = len(chunk) // 0x10000
    for i in range(n):
        c = chunk[i * 0x10000:(i + 1) * 0x10000]
        c_np = np.frombuffer(c, dtype=np.uint8)
        z = int(np.count_nonzero(c_np == 0)) / len(c)
        f = int(np.count_nonzero(c_np == 0xFF)) / len(c)
        rows.append({
            'addr': base + i * 0x10000,
            'zero_pct': round(z * 100, 2),
            'ff_pct': round(f * 100, 2),
            'distinct_bytes': int(len(np.unique(c_np))),
            'entropy': round(byte_entropy(c), 3),
        })
    return rows


def lag_table(chunk, lags):
    out = {}
    for lag in lags:
        r = eq_rate(chunk, lag)
        if r is not None:
            out['0x%X' % lag] = round(r * 100, 2)
    return out


def template_test(chunk, lag):
    """Quantify 'same template + per-read single-bit jitter' at `lag`.

    Returns pairwise byte-equality, xor-value histogram (single-bit masks dominate if the
    copies differ only by random bit flips) and the implied per-copy bit-error rate.
    """
    if lag <= 0 or lag >= len(chunk):
        return None
    a = np.frombuffer(chunk[:-lag], dtype=np.uint8)
    b = np.frombuffer(chunk[lag:], dtype=np.uint8)
    eq = a == b
    xor = np.bitwise_xor(a, b)
    vals, counts = np.unique(xor[~eq], return_counts=True)
    pairs = list(zip(vals.tolist(), counts.tolist()))
    top = sorted(pairs, key=lambda t: -t[1])[:10]
    single_bit = sum(c for v, c in pairs if v and (v & (v - 1)) == 0)
    return {
        'lag': lag,
        'eq_pct': round(float(eq.mean()) * 100, 3),
        'diff_bytes': int((~eq).sum()),
        'xor_top': [[hex(v), c] for v, c in top],
        'single_bit_frac_of_diffs': round(single_bit / max(1, int((~eq).sum())), 4),
        'bit_error_per_read': round((1 - math.sqrt(float(eq.mean()))), 4),
    }


# --------------------------------------------------------------------- formats
def luma(name, buf, off, W, H, pitch=None):
    """Return (H,W) float32 luma for `name` at byte offset (row pitch `pitch` pixels)."""
    pitch = pitch or W
    n = pitch * H
    if name == 'RGB565':
        need = n * 2
        if off + need > len(buf):
            return None
        v = np.frombuffer(buf, dtype='<u2', count=n, offset=off).astype(np.int32)
        r = (v >> 11) & 31
        g = (v >> 5) & 63
        b = v & 31
        L = r * (255 / 31) * 0.299 + g * (255 / 63) * 0.587 + b * (255 / 31) * 0.114
        return L.astype(np.float32).reshape(H, pitch)[:, :W], 'rgb565'
    if name in ('ARGB8888', 'RGB888'):
        ch = 4 if name == 'ARGB8888' else 3
        need = n * ch
        if off + need > len(buf):
            return None
        a = np.frombuffer(buf, dtype=np.uint8, count=need, offset=off).reshape(n, ch).astype(np.float32)
        if name == 'ARGB8888':
            # bgra: bytes are B,G,R,A ; rgba: R,G,B,A
            b, g, r = a[:, 0], a[:, 1], a[:, 2]
        else:
            b, g, r = a[:, 0], a[:, 1], a[:, 2]
        L = 0.299 * r + 0.587 * g + 0.114 * b
        return L.reshape(H, pitch)[:, :W], 'bgr' if name == 'RGB888' else 'bgra'
    if name == 'YUYV':
        need = n * 2
        if off + need > len(buf):
            return None
        a = np.frombuffer(buf, dtype=np.uint8, count=need, offset=off).reshape(n, 2)
        return a[:, 0].astype(np.float32).reshape(H, pitch)[:, :W], 'yuyv'
    if name == 'NV12':
        need = n
        if off + need > len(buf):
            return None
        return np.frombuffer(buf, dtype=np.uint8, count=n, offset=off).astype(np.float32).reshape(H, pitch)[:, :W], 'nv12y'
    return None


def luma_alt(name, buf, off, W, H, pitch=None):
    """Second channel order for 24/32-bit formats (R,G,B instead of B,G,R)."""
    if name not in ('ARGB8888', 'RGB888'):
        return None
    pitch = pitch or W
    ch = 4 if name == 'ARGB8888' else 3
    n = pitch * H
    if off + n * ch > len(buf):
        return None
    a = np.frombuffer(buf, dtype=np.uint8, count=n * ch, offset=off).reshape(n, ch).astype(np.float32)
    r, g, b = a[:, 0], a[:, 1], a[:, 2]
    return (0.299 * r + 0.587 * g + 0.114 * b).reshape(H, pitch)[:, :W]


def pair_corr(A, B):
    A = A.ravel().astype(np.float64)
    B = B.ravel().astype(np.float64)
    sa, sb = A.std(), B.std()
    if sa < 1e-6 or sb < 1e-6:
        return 0.0
    return float(((A - A.mean()) * (B - B.mean())).mean() / (sa * sb))


def metrics(L):
    hd = np.abs(np.diff(L, axis=1))
    vd = np.abs(np.diff(L, axis=0))
    hdiff = float(hd.mean())
    vdiff = float(vd.mean())
    ch = pair_corr(L[:, :-1], L[:, 1:])
    cv = pair_corr(L[:-1, :], L[1:, :])
    std = float(L.std())
    edge = float((hd > 24).mean())
    same_rows = int(np.count_nonzero(np.abs(np.diff(L, axis=0)).max(axis=1) == 0))
    distinct = int(np.unique(L.astype(np.int16)).size)
    med = float(np.median(L))
    content = float(np.mean(np.abs(L - med) > 4))
    score = max(0.0, ch) * max(0.0, cv) * (1.0 - min(hdiff, vdiff) / 128.0)
    if std < 3.0:
        score = 0.0
    # a blank / all-zero window is 'smooth' but not an image: penalise it
    score_adj = score * min(1.0, content / 0.15)
    if content < 0.02:
        score_adj = 0.0
    return {
        'hdiff': round(hdiff, 3), 'vdiff': round(vdiff, 3),
        'corr_h': round(ch, 4), 'corr_v': round(cv, 4),
        'edge_frac': round(edge, 4), 'luma_std': round(std, 3),
        'same_rows': same_rows, 'same_rows_frac': round(same_rows / max(1, L.shape[0] - 1), 3),
        'distinct_luma': distinct, 'content_frac': round(content, 4),
        'score': round(score, 4), 'score_adj': round(score_adj, 4),
    }


# --------------------------------------------------------------------- scan
def step_prefix(b, stride):
    arr = np.frombuffer(b, dtype=np.uint8)
    x = np.abs(arr[stride:].astype(np.int16) - arr[:-stride].astype(np.int16))
    return np.concatenate(([0], np.cumsum(x, dtype=np.int64)))


def prefilter_offsets(buf, L, prefix, stride, per_bin=6):
    """Return offsets to evaluate exactly: a spread over mean adjacent-step bins."""
    n = len(buf)
    if L >= n:
        return []
    offs = np.arange(0, n - L + 1, ALIGN)
    if len(offs) == 0:
        return []
    m = L - stride
    md = (prefix[offs + m] - prefix[offs]).astype(np.float64) / m
    bins = [(0, 2), (2, 6), (6, 12), (12, 24), (24, 48), (48, 96), (96, 1e9)]
    sel = []
    for lo, hi in bins:
        idx = np.nonzero((md >= lo) & (md < hi))[0]
        if len(idx) == 0:
            continue
        take = np.unique(np.linspace(0, len(idx) - 1, min(per_bin, len(idx))).round().astype(int))
        sel.extend(int(offs[idx[i]]) for i in take)
    return sorted(set(sel))


def combos():
    out = []
    for (W, H) in SIZES:
        for fmt in FORMATS:
            out.append((W, H, fmt, W))
    # GX80-family layout: 720 visible pixels on a 1280-pixel row pitch (disp.c OSD_STRIDE=5120 B)
    for fmt in ('RGB565', 'ARGB8888', 'RGB888'):
        out.append((720, 480, fmt, 1280))
    return out


def scan_window(buf, base, results, pref_cache, glob_stats):
    for (W, H, fmt, pitch) in combos():
        bpp = BPP[fmt]
        L = pitch * H * bpp
        if L > len(buf):
            continue
        if bpp not in pref_cache:
            pref_cache[bpp] = step_prefix(buf, bpp)
        offs = prefilter_offsets(buf, L, pref_cache[bpp], bpp)
        # global (every 4K offset) mean-step distribution for this geometry
        pref = pref_cache[bpp]
        alloffs = np.arange(0, len(buf) - L + 1, ALIGN)
        if len(alloffs):
            mm = L - bpp
            md = (pref[alloffs + mm] - pref[alloffs]).astype(np.float64) / mm
            glob_stats.append({
                'window': '0x%08X' % base, 'size': '%dx%d' % (W, H), 'fmt': fmt, 'pitch': pitch,
                'offsets': int(len(alloffs)),
                'step_min': round(float(md.min()), 2),
                'step_p01': round(float(np.percentile(md, 1)), 2),
                'step_p50': round(float(np.percentile(md, 50)), 2),
                'step_p99': round(float(np.percentile(md, 99)), 2),
                'frac_below_24': round(float(np.mean(md < 24)) * 100, 2),
            })
        for o in offs:
            got = luma(fmt, buf, o, W, H, pitch)
            if got is None:
                continue
            Lm, order = got
            m = metrics(Lm)
            m_order = order
            alt = luma_alt(fmt, buf, o, W, H, pitch)
            if alt is not None:
                m2 = metrics(alt)
                if m2['score_adj'] > m['score_adj']:
                    m, m_order = m2, ('rgba' if fmt == 'ARGB8888' else 'rgb')
            results.append({
                'window': '0x%08X' % base, 'addr': base + o,
                'size': '%dx%d' % (W, H), 'pitch': pitch,
                'fmt': fmt, 'order': m_order, 'bytes': L,
                **m,
            })


def top_candidates(results, n=12, min_gap=0x40000):
    results = sorted(results, key=lambda r: -r['score_adj'])
    picked = []
    for r in results:
        if r['score_adj'] <= 0:
            break
        if any(abs(r['addr'] - p['addr']) < min_gap for p in picked):
            continue
        picked.append(r)
        if len(picked) >= n:
            break
    return picked


# --------------------------------------------------------------------- render
def find_block(dump, addr, need):
    for a, l, b in dump['blocks']:
        if a <= addr and addr + need <= a + l:
            return b, addr - a
    return None


def render(fmt, buf, off, W, H, path, order=None, pitch=None):
    pitch = pitch or W
    n = pitch * H
    if fmt == 'RGB565':
        v = np.frombuffer(buf, dtype='<u2', count=n, offset=off).astype(np.int32)
        r = ((v >> 11) & 31) * 255 // 31
        g = ((v >> 5) & 63) * 255 // 63
        b = (v & 31) * 255 // 31
        img = np.stack([r, g, b], axis=1).astype(np.uint8).reshape(H, pitch, 3)[:, :W]
    elif fmt in ('ARGB8888', 'RGB888'):
        ch = 4 if fmt == 'ARGB8888' else 3
        a = np.frombuffer(buf, dtype=np.uint8, count=n * ch, offset=off).reshape(n, ch)
        if order is None:
            order = 'bgra' if fmt == 'ARGB8888' else 'bgr'
        if order in ('bgra', 'bgr'):
            img = np.stack([a[:, 2], a[:, 1], a[:, 0]], axis=1).reshape(H, pitch, 3)[:, :W]
        else:
            img = np.stack([a[:, 0], a[:, 1], a[:, 2]], axis=1).reshape(H, pitch, 3)[:, :W]
    elif fmt == 'YUYV':
        a = np.frombuffer(buf, dtype=np.uint8, count=n * 2, offset=off).reshape(n, 2)
        y = a[:, 0].astype(np.float32)
        u = np.repeat(a[0::2, 1].astype(np.float32), 2)[:n]
        v = np.repeat(a[1::2, 1].astype(np.float32), 2)[:n]
        r = y + 1.402 * (v - 128)
        g = y - 0.344 * (u - 128) - 0.714 * (v - 128)
        b = y + 1.772 * (u - 128)
        img = np.clip(np.stack([r, g, b], axis=1), 0, 255).astype(np.uint8).reshape(H, pitch, 3)[:, :W]
    elif fmt == 'NV12':
        img = np.frombuffer(buf, dtype=np.uint8, count=n, offset=off).reshape(H, pitch)[:, :W]
        img = np.stack([img, img, img], axis=-1)
    else:
        raise ValueError(fmt)
    Image.fromarray(img, 'RGB').save(path)




# --------------------------------------------------------------------- sections
import glob

SECTION_ANCHORS = [
    # (RAM addr, section file, section offset, note) -- byte-exact matches found by this script
    (0x07DF0000, '05_postboot1.bin', 0x35CCB8, 'font chunk directory (FONT/SIZE/CHAR/BITM/...)'),
    (0x07E00000, '05_postboot1.bin', 0x36CCB8, 'postboot1 continuation'),
    (0x09640000, '17_osdover.bin', 0x74AF3C, 'UTF-16 UI string table'),
    (0x09670000, '17_osdover.bin', 0x12ECEC, 'osdover chunk (1 MiB run)'),
]


def load_sections():
    out = {}
    for p in sorted(glob.glob(os.path.join(ROOT, 'out', 'gx9_dec', '*.bin'))):
        out[os.path.basename(p)] = open(p, 'rb').read()
    return out


def _probe(chunk):
    arr = np.frombuffer(chunk, dtype=np.uint8)
    for o in range(0, max(1, len(chunk) - 512), 256):
        w = arr[o:o + 512]
        if len(np.unique(w)) >= 48 and float(np.mean(w == 0)) < 0.5:
            return o, chunk[o:o + 512]
    return None


def section_scan(dump, secs):
    rows = []
    for a, l, b in dump['blocks']:
        for i in range(l // 0x10000):
            ch = b[i * 0x10000:(i + 1) * 0x10000]
            arr = np.frombuffer(ch, dtype=np.uint8)
            z = float(np.mean(arr == 0))
            row = {'addr': a + i * 0x10000, 'zero_pct': round(z * 100, 2)}
            if z >= 0.999:
                row.update(kind='ZERO')
                rows.append(row)
                continue
            pr = _probe(ch)
            best = None
            if pr:
                po, probe = pr
                for name, sec in secs.items():
                    j = sec.find(probe)
                    if j < 0 or j < po:
                        continue
                    so = j - po
                    if so + 0x10000 > len(sec):
                        continue
                    x = np.frombuffer(ch, dtype=np.uint8)
                    y = np.frombuffer(sec[so:so + 0x10000], dtype=np.uint8)
                    e = float(np.mean(x == y))
                    if best is None or e > best[2]:
                        best = (name, so, e)
            if best and best[2] >= 0.98:
                row.update(kind='SECTION', section=best[0], sec_off=best[1], eq_pct=round(best[2] * 100, 2))
            else:
                row.update(kind='OTHER', eq_pct=round(best[2] * 100, 2) if best else 0.0,
                           entropy=round(byte_entropy(bytes(ch)), 2))
            rows.append(row)
    return rows


def render_bpp_refs(dump):
    """The window-B head is table-like; also render it as 1 bpp and 4 bpp in case it is a packed bitmap."""
    loc = find_block(dump, 0x09000000, 1280 * 480 // 8)
    if not loc:
        return []
    buf, o = loc
    out = []
    bits = np.unpackbits(np.frombuffer(buf[o:o + 1280 * 480 // 8], dtype=np.uint8))
    p1 = os.path.join(OUTDIR, 'ref_09000000_1bpp_1280x480.png')
    Image.fromarray((bits.reshape(480, 1280) * 255).astype(np.uint8), 'L').save(p1)
    out.append(os.path.basename(p1))
    raw = np.frombuffer(buf[o:o + 1280 * 480 // 2], dtype=np.uint8)
    img = np.empty(len(raw) * 2, dtype=np.uint8)
    img[0::2] = (raw >> 4) * 17
    img[1::2] = (raw & 0x0F) * 17
    p2 = os.path.join(OUTDIR, 'ref_09000000_4bpp_1280x480.png')
    Image.fromarray(img.reshape(480, 1280), 'L').save(p2)
    out.append(os.path.basename(p2))
    return out


def verify_sections(dump, secs):
    out = []
    for addr, name, off, note in SECTION_ANCHORS:
        loc = find_block(dump, addr, 0x10000)
        if loc is None or name not in secs:
            continue
        buf, o = loc
        x = np.frombuffer(buf[o:o + 0x10000], dtype=np.uint8)
        y = np.frombuffer(secs[name][off:off + 0x10000], dtype=np.uint8)
        out.append({'addr': '0x%08X' % addr, 'section': name, 'sec_off': '0x%X' % off,
                    'eq_pct': round(float(np.mean(x == y)) * 100, 2), 'note': note})
    return out


OSD_TARGETS = [(0x094ACD00, 1280, 720), (0x094ACD00, 720, 480),
               (0x0979FCA8, 720, 480), (0x097DCB2C, 720, 480)]


# --------------------------------------------------------------------- profile
LAGS = [0x100, 0x400, 0x800, 0x1000, 0x2000, 0x4000, 0x8000, 0x10000, 0x20000,
        0x40000, 0x80000, 0x100000, 0x200000]


def tile_smoothness(buf, base, W, H, bpp, tiles=(16, 32, 64)):
    """Compare horizontal|vertical step under linear raster vs tile-reordered raster."""
    out = []
    L = W * H * bpp
    if L > len(buf):
        return out
    if bpp == 1:
        Lm = np.frombuffer(buf, dtype=np.uint8, count=W * H).astype(np.float32).reshape(H, W)
        base_metric = float((np.abs(np.diff(Lm, axis=1)).mean() + np.abs(np.diff(Lm, axis=0)).mean()) / 2)
        for T in tiles:
            if H % T or W % T:
                continue
            R = Lm.reshape(H // T, T, W // T, T).transpose(0, 2, 1, 3).reshape(H, W)
            m = float((np.abs(np.diff(R, axis=1)).mean() + np.abs(np.diff(R, axis=0)).mean()) / 2)
            out.append({'tile': T, 'linear_step': round(base_metric, 3),
                        'tiled_step': round(m, 3),
                        'improvement_pct': round((base_metric - m) / base_metric * 100, 2) if base_metric else 0})
    return out


def profile_window(base, buf):
    d = {
        'base': base, 'size': len(buf), 'size_h': '0x%X' % len(buf),
        'zero_pct': round(float(np.count_nonzero(np.frombuffer(buf, np.uint8) == 0)) / len(buf) * 100, 2),
        'ff_pct': round(float(np.count_nonzero(np.frombuffer(buf, np.uint8) == 0xFF)) / len(buf) * 100, 2),
        'entropy': round(byte_entropy(buf), 3),
        'ptr_density': None, 'ui_constants': {}, 'census_4k': census_4k(buf),
        'lag_pct': lag_table(buf, LAGS),
        'map_64k': window_map_64k(buf, base),
    }
    pd, pn = ptr_density(buf)
    d['ptr_density'] = round(pd * 100, 3)
    d['ptr_count'] = pn
    w = np.frombuffer(buf[:len(buf) // 4 * 4], dtype='<u4')
    for c in UI_CONSTANTS:
        cnt = int(np.count_nonzero(w == c))
        if cnt:
            d['ui_constants']['0x%08X' % c] = cnt
    # strongest periodicity
    best = max(((v, k) for k, v in d['lag_pct'].items()), default=(0, None))
    d['period_best'] = {'lag': best[1], 'eq_pct': best[0]}
    if best[1]:
        d['template_test'] = template_test(buf, int(best[1], 16))
    # 64 KiB page census for the 'are pages repeated' question
    n64 = len(buf) // 0x10000
    if n64:
        pages = np.frombuffer(buf[:n64 * 0x10000], dtype=np.uint8).reshape(n64, 0x10000)
        h = Counter(zlib.crc32(pages[i].tobytes()) for i in range(n64))
        d['census_64k'] = {'pages': n64, 'dup_groups': sum(1 for v in h.values() if v > 1),
                           'dup_extra': sum(v - 1 for v in h.values())}
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--refs-only', action='store_true')
    ap.add_argument('--jobs', type=int, default=1, help='ignored (kept for symmetry)')
    args = ap.parse_args()

    os.makedirs(OUTDIR, exist_ok=True)
    dump = parse_dump(DUMP)
    print('dump %s: %d B, ver=%d, blocks=%d, crc_field=0x%08X crc_calc=0x%08X'
          % (dump['path'], dump['size'], dump['ver'], dump['count'],
             dump['crc_field'], dump['crc_recomputed']))
    for a, l, _ in dump['blocks']:
        print('  block 0x%08X  len=0x%X (%d)' % (a, l, l))

    prof = {'dump': {k: v for k, v in dump.items() if k != 'blocks'},
            'blocks': [{'addr': a, 'len': l, 'len_h': '0x%X' % l} for a, l, _ in dump['blocks']],
            'windows': []}

    for a, l, b in dump['blocks']:
        print('\n== profiling 0x%08X (%d B) ==' % (a, l))
        p = profile_window(a, b)
        prof['windows'].append(p)
        print('   zero=%.2f%% ff=%.2f%% H=%.2f ptr=%.2f%% period=%s@%s%%'
              % (p['zero_pct'], p['ff_pct'], p['entropy'], p['ptr_density'],
                 p['period_best']['lag'], p['period_best']['eq_pct']))
        if p.get('template_test'):
            t = p['template_test']
            print('   template: eq=%.2f%% single-bit=%.0f%% of diffs (lag %s)'
                  % (t['eq_pct'], t['single_bit_frac_of_diffs'] * 100, hex(t['lag'])))
        print('   4K: all-zero=%d all-ff=%d dup-groups=%d'
              % (p['census_4k']['all_zero_pages'], p['census_4k']['all_ff_pages'],
                 p['census_4k']['dup_page_groups']))

    # ---- section identity (are these windows resident firmware sections?)
    secs = load_sections()
    anchors = verify_sections(dump, secs)
    secmap = section_scan(dump, secs)
    prof['section_anchors'] = anchors
    prof['section_map_64k'] = secmap
    print('\n== section identity ==')
    for r in anchors:
        print('   %s == %s +%s  eq=%.2f%%  (%s)'
              % (r['addr'], r['section'], r['sec_off'], r['eq_pct'], r['note']))
    kinds = Counter(r['kind'] for r in secmap)
    print('   64K chunk census:', dict(kinds))

    # reference structure renders (not scan candidates -- these are identified sub-structures)
    refs = []
    try:
        refs.append(('ref_07E00000_argb_720x480.png', '0x07E00000', 0x07E00000, 720, 480, 'ARGB8888', 'bgra'))
        refs.append(('ref_07E60000_rgb565_512x256.png', '0x07E60000', 0x07E60000, 512, 256, 'RGB565', 'rgb565'))
        refs.append(('ref_09000000_rgb565_720x480.png', '0x09000000', 0x09000000, 720, 480, 'RGB565', 'rgb565'))
        refs.append(('ref_09000000_gray_720x480.png', '0x09000000', 0x09000000, 720, 480, 'NV12', 'nv12y'))
    except Exception as e:  # noqa
        print('ref render setup failed:', e)
    blocks = {a: (l, b) for a, l, b in dump['blocks']}
    for name, label, addr, W, H, fmt, order in refs:
        blk = next(((a, l, b) for a, l, b in dump['blocks'] if a <= addr and addr + W * H * BPP[fmt] <= a + l), None)
        if not blk:
            continue
        a, l, b = blk
        try:
            render(fmt, b, addr - a, W, H, os.path.join(OUTDIR, name), order=order)
            print('   wrote', name)
        except Exception as e:  # noqa
            print('   ref render failed', name, e)
    bpp_refs = render_bpp_refs(dump)
    for n in bpp_refs:
        print('   wrote', n)
    prof['bpp_refs'] = bpp_refs

    for addr, W, H in OSD_TARGETS:
        loc = find_block(dump, addr, W * H * 4)
        if loc is None:
            continue
        buf, o = loc
        name = 'osd_%08X_%dx%d_argb.png' % (addr, W, H)
        try:
            render('ARGB8888', buf, o, W, H, os.path.join(OUTDIR, name), order='bgra')
            print('   wrote', name)
        except Exception as e:  # noqa
            print('   target render failed', name, e)
    if args.refs_only:
        json.dump(prof, open(os.path.join(OUTDIR, 'structure.json'), 'w'), indent=1)
        return 0

    # ---- image-ness scan
    print('\n== image-ness scan (%d geometries, 4K-aligned) ==' % len(combos()))
    results = []
    glob_stats = []
    pref_cache = {}
    for a, l, b in dump['blocks']:
        scan_window(b, a, results, pref_cache, glob_stats)
        pref_cache.clear()
    print('   evaluated %d candidate windows' % len(results))
    results.sort(key=lambda r: -r['score_adj'])
    with open(os.path.join(OUTDIR, 'candidates.tsv'), 'w', encoding='utf-8') as f:
        cols = ['window', 'addr', 'addr_hex', 'size', 'pitch', 'fmt', 'order', 'hdiff', 'vdiff',
                'corr_h', 'corr_v', 'edge_frac', 'luma_std', 'same_rows', 'same_rows_frac',
                'distinct_luma', 'content_frac', 'score', 'score_adj']
        f.write('\t'.join(cols) + '\n')
        for r in results:
            row = dict(r)
            row['addr_hex'] = '0x%08X' % r['addr']
            f.write('\t'.join(str(row.get(c, '')) for c in cols) + '\n')

    top = top_candidates(results, n=12)
    print('\n   top candidates:')
    for r in top:
        print('   %08X %-9s pitch=%-4d %-6s %-5s adj=%.3f raw=%.3f corr=%.2f/%.2f hdiff=%.1f std=%.0f content=%.2f'
              % (r['addr'], r['size'], r['pitch'], r['fmt'], r['order'], r['score_adj'],
                 r['score'], r['corr_h'], r['corr_v'], r['hdiff'], r['luma_std'], r['content_frac']))

    rendered = []
    for i, r in enumerate(top[:6]):
        W, H = (int(x) for x in r['size'].split('x'))
        loc = find_block(dump, r['addr'], r['pitch'] * H * BPP[r['fmt']])
        if loc is None:
            continue
        blk, off = loc
        name = 'cand%02d_%08X_%s_%s_p%d.png' % (i + 1, r['addr'], r['size'], r['fmt'], r['pitch'])
        try:
            render(r['fmt'], blk, off, W, H, os.path.join(OUTDIR, name), order=r['order'], pitch=r['pitch'])
            rendered.append(name)
            r['png'] = name
            print('   wrote', name)
        except Exception as e:  # noqa
            print('   render failed', name, e)

    # tile-reorder test on the strongest 32K-period region (0x07C00000 first 512x512 luma patch)
    print('\n== tile reorder test (0x07C00000, 512x512 luma patches) ==')
    a, l, b = dump['blocks'][0]
    tiles = []
    for fmt in ('NV12', 'RGB565'):
        for W, H in ((512, 512), (1024, 512)):
            r = tile_smoothness(b, a, W, H, BPP[fmt], tiles=(16, 32, 64))
            if r:
                tiles.append({'window': '0x%08X' % a, 'fmt': fmt, 'w': W, 'h': H, 'results': r})
                print('   %-6s %dx%d' % (fmt, W, H), r)

    scan = {
        'params': {'sizes': SIZES, 'formats': FORMATS, 'align': ALIGN,
                   'metric': ('score = max(0,corr_h)*max(0,corr_v)*(1-min(hdiff,vdiff)/128); std<3 -> 0; '
                              'score_adj = score*min(1,content_frac/0.15), 0 if content_frac<0.02'),
                   'evaluated': len(results)},
        'global_step': glob_stats,
        'top': top,
        'rendered': rendered,
        'tile_tests': tiles,
        'best_by_combo': {},
    }
    for (W, H, fmt, pitch) in combos():
        sub = [r for r in results if r['size'] == '%dx%d' % (W, H) and r['fmt'] == fmt and r['pitch'] == pitch]
        if sub:
            best = max(sub, key=lambda r: r['score_adj'])
            scan['best_by_combo']['%dx%d/%s/pitch%d' % (W, H, fmt, pitch)] = {
                'addr': '0x%08X' % best['addr'], 'score_adj': best['score_adj'],
                'score': best['score'], 'corr_h': best['corr_h'], 'corr_v': best['corr_v'],
                'hdiff': best['hdiff'], 'luma_std': best['luma_std'],
                'content_frac': best['content_frac'],
            }
    json.dump(scan, open(os.path.join(OUTDIR, 'scan.json'), 'w'), indent=1)
    json.dump(prof, open(os.path.join(OUTDIR, 'structure.json'), 'w'), indent=1)
    print('\nwrote', os.path.relpath(OUTDIR, ROOT))
    return 0


if __name__ == '__main__':
    sys.exit(main())
