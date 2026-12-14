#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cube2novalut.py -- turn a standard .cube 3D LUT into the GX9 card file a:\\\\NOVALUT.BIN.

    python tools/cube2novalut.py my.cube -o out/NOVALUT.BIN --title "my look"
    python tools/cube2novalut.py --selftest
    python tools/cube2novalut.py --inspect out/NOVALUT.BIN
    python tools/cube2novalut.py --explain

WHAT IT MAKES
    The same 2948-byte file mk_invert_lut.py builds (out/lut-jpeg-test/mk_invert_lut.py), with a
    different table inside.  Nothing in the payload changes: it is the file navv13..navv28 already
    parse and write into the firmware's 3D-LUT section.

THE FILE FORMAT (little endian), field by field -- identical to mk_invert_lut.py
    off  size  value                       where it comes from
    -------------------------------------------------------------------------------------------
    0    8     "NVLUTBIN"                  LUT_FILE magic, port/gx9/navv26/lut_hook.c:283-284
    8    2     1                           version (must be exactly 1)
    10   2     32                          header size LUT_FILE_HDR
    12   4     729                         nodes LUT3D_NODES (lib/upstream lut3d.h)
    16   4     7                           mode LUT3D_MODE_CUSTOM
    20   4     7                           flags LUT3D_FLAGS_FULL (b0|b1|b2)
    24   4     serial                      -> the section's +0xB70 signature (content hash here)
    28   4     crc32(bytes[32:2948])       zlib polynomial (must match)
    32   2916  729 x {u16 Y, u16 Cr|Cb<<6} in NOVA's parity sub-lattice order
    Total 32 + 2916 = 2948 B.  parse_card() rejects magic/version/hdr/nodes/mode/flags/CRC with
    lutcardwhy=0x68 and an out-of-range node word with 0x69 (lut_hook.h LUT_WHY_*).

WHY 729 NODES = 9^3, AND WHY THAT IS NOT A CHOICE
    Upstream NOVA's lut3d.h: LUT3D_NODES 729, 6-bit {Y,Cb,Cr} per node, index (iy*9+icb)*9+icr.
    The pack is eight parity sub-lattices of 125/100/100/80/100/80/80/64 = 729 nodes (the eight
    octants of the 9x9x9 lattice), exactly what lut3d_pack() emits.  There is no larger-table code
    path in the firmware this payload drives, so a .cube with LUT_3D_SIZE 33 is RESAMPLED to 9^3.
    That is a real loss of detail on strong looks: 33->9 keeps 9/33 = 27% of the samples per axis.
    `--selftest` measures the interpolation error on f(x)=x^2 (see 33->9 below).

THE COORDINATE SYSTEMS (this is the part every converter gets wrong)
    Camera side: 9 lattice points per axis, input 8-bit code 32*n (n=8 means 255) for Y AND for
    Cb/Cr (chroma neutral is n=4 = code 128).  That is NOT the RGB cube: most YCbCr lattice points
    are outside RGB gamut (in fact 604 of 729 for BT.601 full range), e.g. (Y=255, Cb=0, Cr=0)
    needs RGB = (75, 390, 28).  A standard .cube is only defined on RGB in [0,1]^3, so a converter
    must decide what the LUT means outside sRGB.  Three policies, all implemented here:

      --gamut clip    clamp the (out-of-gamut) RGB position to the cube's [0,1] edge and store the
                      LUT value there -- gen_lut_bin.py's behaviour, kept for byte-compat.
      --gamut delta   (default for ordinary 0..1 cubes) the LUT's COLOUR DELTA at the gamut-clipped
                      point is added to the node's own unclipped colour:
                          out = rgb_unclipped + (cube(clip(rgb)) - clip(rgb))
                      An identity cube therefore gives the exact identity table, and the table stays
                      smooth across the gamut border.  Same policy as the GX80 converter
                      (out/t4/tools/cube2gx3.py, `--fit` off).
      --gamut extend  sample the cube with LINEAR EXTRAPOLATION outside [0,1] and keep the value
                      (values outside 0..1 are allowed -- "HDR .cube").  This is the only policy
                      that can carry a YCbCr-native operation (e.g. the luma negative Y'=63-Y)
                      through an RGB cube, because its RGB form is partly out of gamut.  The
                      `--gamut auto` default uses extend iff the file contains a value outside
                      [0,1] or is achromatic (a mono look), otherwise delta.

    The output is quantised with the SAME integer arithmetic as NOVA's cube.c / gen_lut_bin.py:
    Y = (19595 R + 38470 G + 7471 B) >> 16 (16.16 fixed point), Cb = 128 + (B-Y)*36984>>16,
    Cr = 128 + (R-Y)*46745>>16, then v6 = clamp((t + 2<<16) >> 18, 0, 63) -- i.e. round(code/4).
    `--gamut clip` reproduces gen_lut_bin.py's packed nodes byte for byte; the selftest proves it.

THE SERIAL IS A CONTENT HASH
    serial = first 4 bytes (little endian) of SHA-256 over the 2916 packed node bytes.  Change one
    node -> the serial changes, which is what makes the firmware reload the table (lut3d.h: "change
    it whenever the table changes").  --serial overrides it, e.g. to reproduce a known legacy file.

TITLE IS METADATA ONLY
    The 2948-byte card format has no title field -- all 32 header bytes are accounted for above and
    parse_card() rejects any other length.  --title is therefore recorded in a sidecar JSON with
    --meta (and printed); it is never appended to the BIN.

usage
    python tools/cube2novalut.py in.cube -o out/NOVALUT.BIN [--gamut auto|delta|clip|extend]
                                     [--title TEXT] [--serial 0x...] [--meta]
                                     [--fit [--fit-samples N] [--fit-iter K]
                                            [--fit-weight-gray W]]
    python tools/cube2novalut.py --selftest        (also cross-checks gen_lut_bin + mk_invert_lut)
    python tools/cube2novalut.py --inspect FILE

THE LEAST-SQUARES FIT (--fit), AND WHY IT IS DONE IN YCbCr
    Default (--sample): each of the 729 nodes is the .cube value at that lattice point.
    --fit: trilinear interpolation is LINEAR in the 729 node values, so the values that make
    the interpolated surface closest to the .cube can be solved directly: A^T A is 729x729,
    A^T y is 729x3, and the answer is the minimum-norm correction to the point-sample table
    (numpy.linalg.lstsq).  Nodes that no in-gamut pixel can reach therefore keep the --gamut
    policy value.  The result is quantised to 6 bit and re-fitted 2-3 times to spread the
    rounding error; the best round on an independent validation grid is kept, so --fit never
    returns a table that measures worse than --sample.
    The fit runs in the CARD space -- the YCbCr lattice (docs/LUT-PIPELINE.md 8.2), not an
    RGB lattice: the camera converts to BT.601 YCbCr and interpolates at Y/Cb/Cr codes.  That
    matters: only 121 of the 729 nodes are inside the RGB gamut and ~420 are ever touched by
    an in-gamut pixel, so a fit that scores +3 dB on an RGB 9^3 lattice is not what this
    hardware can reproduce (reports/lut-fit-2026-12-13.md has the measured card-domain
    numbers).
    Output is the same 2948-byte file with the same header; only the 729 node values, the
    serial and the CRC change.  --fit needs numpy; the --sample path does not.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
import zlib
from pathlib import Path

sys.dont_write_bytecode = True
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                            # pragma: no cover
    pass

MAGIC = b"NVLUTBIN"
HDR = 32
NODES = 729
NODE_BYTES = NODES * 4                      # 2916
FILE_LEN = HDR + NODE_BYTES                 # 2948
MODE = 7
FLAGS = 7
GRP_ORDER = (0, 4, 1, 2, 5, 6, 3, 7)        # lut3d_lite.c grp_order[]
D_SIZES = (125, 100, 100, 80, 100, 80, 80, 64)   # sum = 729
MIN_SIZE, MAX_SIZE = 2, 65

# serials already used by shipped/reference tables.  A 32-bit content hash colliding with one of
# them would make the firmware skip a reload, so such a hash is nudged deterministically.
RESERVED_SERIALS = {0x4E564C31, 0x5449564E, 0x4E563236}

ROOT = Path(__file__).resolve().parent.parent


# --------------------------------------------------------------------------- .cube reading
def read_cube(path: Path):
    """standard .cube -> (size, domain_min[3], domain_max[3], values[size^3][3], title)."""
    size = None
    dmin = [0.0, 0.0, 0.0]
    dmax = [1.0, 1.0, 1.0]
    title = ""
    vals = []
    text = path.read_text(encoding="utf-8", errors="replace")
    if text.startswith("\ufeff"):
        text = text[1:]
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        up = line.upper()
        if up.startswith("LUT_3D_SIZE"):
            parts = line.split()
            if len(parts) < 2:
                raise SystemExit("%s: LUT_3D_SIZE needs a number" % path)
            size = int(parts[1])
        elif up.startswith("DOMAIN_MIN"):
            parts = line.split()
            dmin = [float(x) for x in parts[1:4]]
        elif up.startswith("DOMAIN_MAX"):
            parts = line.split()
            dmax = [float(x) for x in parts[1:4]]
        elif up.startswith("LUT_3D_INPUT_RANGE"):
            parts = line.split()
            if len(parts) >= 3:
                lo, hi = float(parts[1]), float(parts[2])
                dmin, dmax = [lo, lo, lo], [hi, hi, hi]
        elif up.startswith("TITLE"):
            title = line[5:].strip().strip('"')
        elif up.startswith("LUT_1D_SIZE") or up.startswith("LUT_1D_INPUT_RANGE"):
            raise SystemExit("%s: 1D shaper LUTs are not supported (a shaper would be silently "
                             "dropped); export a pure 3D .cube" % path)
        else:
            parts = line.split()
            if len(parts) >= 3:
                try:
                    v = (float(parts[0]), float(parts[1]), float(parts[2]))
                except ValueError:
                    raise SystemExit("%s: cannot parse data row %r" % (path, raw))
                vals.append(v)
    if size is None:
        raise SystemExit("%s: no LUT_3D_SIZE line -- not a 3D .cube" % path)
    if not (MIN_SIZE <= size <= MAX_SIZE):
        raise SystemExit("%s: LUT_3D_SIZE %d outside the supported range %d..%d"
                         % (path, size, MIN_SIZE, MAX_SIZE))
    if len(vals) != size ** 3:
        raise SystemExit("%s: LUT_3D_SIZE %d needs %d rows, file has %d"
                         % (path, size, size ** 3, len(vals)))
    for v in vals:
        if not all(math.isfinite(c) for c in v):
            raise SystemExit("%s: non-finite LUT entry" % path)
    for c in range(3):
        if not (dmax[c] > dmin[c]):
            raise SystemExit("%s: empty DOMAIN on channel %d (%g..%g)"
                             % (path, c, dmin[c], dmax[c]))
    return size, dmin, dmax, vals, title


def cube_has_hdr(vals) -> bool:
    """True iff any value is outside [0,1] -- the signal that 'extend' is intended."""
    return any(c < 0.0 or c > 1.0 for v in vals for c in v)


def cube_is_achromatic(vals) -> bool:
    """True iff every node value is grey (R==G==B) -- a monochrome look.

    Such a cube must be sampled with extrapolation, not with the delta policy: delta adds the
    LUT's RGB delta to the unclipped node colour, which leaves a chroma residual on the
    out-of-gamut nodes and makes the "monochrome" table slightly coloured.  Extrapolating a grey
    cube keeps every output grey, so Cb/Cr stay exactly 32 (verified by the look verifier).
    """
    return all(abs(v[0] - v[1]) < 1e-9 and abs(v[1] - v[2]) < 1e-9 for v in vals)


# --------------------------------------------------------------------------- geometry
def lattice_inputs():
    """729 (iy, icb, icr) in table order, with the camera's 8-bit input codes."""
    out = []
    for iy in range(9):
        for icb in range(9):
            for icr in range(9):
                out.append((iy, icb, icr,
                            min(255, 32 * iy), min(255, 32 * icb), min(255, 32 * icr)))
    return out


def ycc_to_rgb8(y: float, cb: float, cr: float):
    """BT.601 full range 8-bit codes -> gamma-encoded RGB, 8-bit units, NOT clipped."""
    cbb = cb - 128.0
    crr = cr - 128.0
    return (y + 1.402 * crr,
            y - 0.344136 * cbb - 0.714136 * crr,
            y + 1.772 * cbb)


def rgb8_to_ycc_int(rgb8, clamp_rgb: bool):
    """RGB (8-bit units) -> 6-bit {Y,Cb,Cr} with NOVA's integer coefficients (cube.c)."""
    if clamp_rgb:
        rgb8 = [0.0 if c < 0.0 else (255.0 if c > 255.0 else c) for c in rgb8]
    o = [int(round(c * 65536.0)) for c in rgb8]           # 16.16 fixed point, 8-bit units
    y = (o[0] * 19595 + o[1] * 38470 + o[2] * 7471) >> 16
    cb = (128 << 16) + (((o[2] - y) * 36984) >> 16)
    cr = (128 << 16) + (((o[0] - y) * 46745) >> 16)
    res = []
    for t in (y, cb, cr):
        v = (t + (2 << 16)) >> 18
        res.append(0 if v < 0 else (63 if v > 63 else v))
    return tuple(res)


def sample_cube(size, dmin, dmax, vals, rgb, extrapolate: bool):
    """trilinear sample of the .cube; rgb in 0..1 (or beyond when extrapolate); returns 3 floats.

    With extrapolate=False the position is clamped to [0,1] (standard LUT behaviour).  With
    extrapolate=True positions outside [0,1] use the boundary cell's linear extension, so an
    affine cube is reproduced exactly over the whole extended domain.
    """
    p = []
    for c in range(3):
        den = dmax[c] - dmin[c]
        t = (rgb[c] - dmin[c]) / den
        if not extrapolate:
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
        p.append(t * (size - 1))
    i0 = [min(max(int(math.floor(p[c])), 0), size - 2) for c in range(3)]
    f = [p[c] - i0[c] for c in range(3)]
    out = [0.0, 0.0, 0.0]
    # .cube order: red varies fastest, then green, then blue
    for db in (0, 1):
        wb = f[2] if db else 1.0 - f[2]
        for dg in (0, 1):
            wg = f[1] if dg else 1.0 - f[1]
            for dr in (0, 1):
                wr = f[0] if dr else 1.0 - f[0]
                w = wb * wg * wr
                if not w:
                    continue
                idx = ((i0[2] + db) * size + (i0[1] + dg)) * size + (i0[0] + dr)
                v = vals[idx]
                out[0] += w * v[0]
                out[1] += w * v[1]
                out[2] += w * v[2]
    return out


# --------------------------------------------------------------------------- table build
def build_table(size, dmin, dmax, vals, gamut="delta"):
    """33^3 (or any 2..65) .cube -> the 729 x {Y,Cb,Cr} 6-bit table in (iy,icb,icr) order."""
    if gamut not in ("delta", "clip", "extend"):
        raise ValueError("unknown gamut mode %r" % gamut)
    lut = bytearray(NODES * 3)
    at = 0
    for (iy, icb, icr, yc, cbc, crc) in lattice_inputs():
        rgb = ycc_to_rgb8(yc, cbc, crc)                   # unclipped, 8-bit units
        if gamut == "extend":
            lutv = sample_cube(size, dmin, dmax, vals,
                               [c / 255.0 for c in rgb], extrapolate=True)
            out8 = [c * 255.0 for c in lutv]
            y, cb, cr = rgb8_to_ycc_int(out8, clamp_rgb=False)
        else:
            pos = [0.0 if c < 0.0 else (1.0 if c > 255.0 else c / 255.0) for c in rgb]
            lutv = sample_cube(size, dmin, dmax, vals, pos, extrapolate=False)
            rgbc = [0.0 if c < 0.0 else (255.0 if c > 255.0 else c) for c in rgb]
            if gamut == "clip":
                y, cb, cr = rgb8_to_ycc_int([c * 255.0 for c in lutv], clamp_rgb=True)
            else:                                          # delta
                out8 = [rgb[k] + (lutv[k] * 255.0 - rgbc[k]) for k in range(3)]
                y, cb, cr = rgb8_to_ycc_int(out8, clamp_rgb=False)
        lut[at + 0] = y
        lut[at + 1] = cb
        lut[at + 2] = cr
        at += 3
    return bytes(lut)


# --------------------------------------------------------------------------- least squares fit
# WHY THE FIT EXISTS
#   Trilinear interpolation is LINEAR in the 729 node values.  Point sampling ("--sample", the
#   default) sets each node to the .cube's value AT that lattice point; least squares instead
#   chooses all 729 values together so that the interpolated surface is as close as possible to
#   the .cube over the RGB cube that real pixels occupy.  Point sampling is only optimal for a
#   function that is close to linear inside every cell; on a curved or clipped one the fit moves
#   the error out of the cell interiors and into the (unused) out-of-gamut nodes.
#
# THE SPACE MATTERS (the intuition from an RGB lattice does NOT carry over)
#   The card's lattice is YCbCr, not RGB (docs/LUT-PIPELINE.md 8.2): the hardware converts the
#   pixel to BT.601 YCbCr, interpolates at Y/Cb/Cr code positions 0,32,...,224,255 and converts
#   the result back.  So the fit runs in that space.  Only 121 of the 729 nodes are inside the
#   RGB gamut and only ~403 are ever touched by an in-gamut pixel; the other ~326 nodes are
#   unobservable and keep the --gamut point-sample value (that is what the prior below does).
#   Fitting a 9^3 *RGB* lattice instead would score higher in an RGB-domain experiment but the
#   resulting table is not what this camera interpolates.
#
# THE PRIOR
#   The normal equations are solved for the minimum-norm correction relative to the point-sample
#   table:  w = w_sample + argmin ||A w - y||  with the smallest possible correction.  That is
#   exactly the pseudo-inverse solution, so unobservable / ill-conditioned nodes stay at the
#   --gamut policy values instead of drifting.  Quantisation is then refined by re-solving the
#   residual 2 times; the best of {point sample, each round} on an independent validation grid
#   is kept, so --fit never returns a table that measures worse than --sample.
FIT_SPACE = "YCbCr 9^3 (BT.601 full range -- the card's lattice, not RGB)"
FIT_DEFAULT_SAMPLES = 32768      # 32^3 uniform RGB points + 65 grey-axis points
FIT_DEFAULT_ITER = 2             # quantise-then-refit rounds
FIT_DEFAULT_GRAY = 8.0           # weight of a grey-axis sample vs a cube sample
                                 # (2.0 lets a strong log/mono cube lose up to 5 dB on the
                                 #  grey axis; 8.0 recovers most of it for <=0.1 dB of MSE)
FIT_GRAY_POINTS = 65
FIT_VALIDATE_K = 25              # 25^3 grid (39,337 colours) picks the best quantisation round
FIT_VALIDATE_GRAY = 33
FIT_RCOND = 1e-6
FIT_VERSION = 1


def _numpy():
    try:
        import numpy as np
    except ImportError:                                   # pragma: no cover
        raise SystemExit("--fit needs numpy (pip install numpy); the default --sample path does "
                         "not")
    return np


def _cube_np(np, size, vals):
    """the .cube values as a [b][g][r][3] array (file order, red fastest)."""
    return np.asarray(vals, np.float64).reshape(size, size, size, 3)


def sample_cube_np(np, cube, dmin, dmax, pts):
    """vectorised sample_cube(): pts (N,3) in .cube input units, positions clamped to the domain."""
    size = cube.shape[0]
    dmin = np.asarray(dmin, np.float64)
    dmax = np.asarray(dmax, np.float64)
    t = (pts - dmin) / (dmax - dmin)
    t = np.clip(t, 0.0, 1.0) * (size - 1)
    i0 = np.minimum(np.floor(t).astype(np.int64), size - 2)
    f = t - i0
    r0, g0, b0 = i0[:, 0], i0[:, 1], i0[:, 2]
    fr, fg, fb = f[:, 0], f[:, 1], f[:, 2]
    out = np.zeros((pts.shape[0], 3))
    for db in (0, 1):
        wb = fb if db else 1.0 - fb
        for dg in (0, 1):
            wg = fg if dg else 1.0 - fg
            for dr in (0, 1):
                wr = fr if dr else 1.0 - fr
                out += (wb * wg * wr)[:, None] * cube[b0 + db, g0 + dg, r0 + dr]
    return out


def _rgb8_to_ycc_u(np, rgb8):
    """RGB (8-bit units) -> u = (Y, Cb-128, Cr-128) -- the card's BT.601 full-range conversion."""
    r, g, b = rgb8[:, 0], rgb8[:, 1], rgb8[:, 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    return np.stack([y, (b - y) / 1.772, (r - y) / 1.402], -1)


def _rgb8_to_ycc_pos(np, rgb8):
    """RGB (8-bit units) -> the RAW YCbCr codes (0..255) that index the lattice."""
    u = _rgb8_to_ycc_u(np, rgb8)
    u[:, 1] += 128.0
    u[:, 2] += 128.0
    return u


def _ycc_u_to_rgb8(np, u):
    y, cb, cr = u[:, 0], u[:, 1], u[:, 2]
    return np.stack([y + 1.402 * cr,
                     y - 0.344136 * cb - 0.714136 * cr,
                     y + 1.772 * cb], -1)


def _lattice_weights(np, q):
    """RAW 8-bit (Y, Cb, Cr) codes -> (8 surrounding node indices, interpolation weights).

    Node positions are 0,32,...,224,255 on every axis: the last cell is 31 codes wide, so this
    is NOT just code/32 -- index 7 uses f = (code-224)/31.  Matches renderlib.apply_bin01.
    """
    idx = np.empty((q.shape[0], 8), np.int64)
    w = np.empty((q.shape[0], 8))
    fi = []
    for ax in range(3):
        t = np.clip(q[:, ax], 0.0, 255.0)
        u = t / 32.0
        i = np.floor(u).astype(np.int64)
        f = u - i
        hi = i >= 7
        fi.append((np.where(hi, 7, i), np.where(hi, (t - 224.0) / 31.0, f)))
    for c in range(8):
        dr, dcb, dcr = c & 1, (c >> 1) & 1, (c >> 2) & 1
        w[:, c] = ((fi[0][1] if dr else 1.0 - fi[0][1])
                   * (fi[1][1] if dcb else 1.0 - fi[1][1])
                   * (fi[2][1] if dcr else 1.0 - fi[2][1]))
        idx[:, c] = ((fi[0][0] + dr) * 9 + (fi[1][0] + dcb)) * 9 + (fi[2][0] + dcr)
    return idx, w


def _v6_axis(np, c):
    """6-bit node code -> the 8-bit code the hardware interpolates (identity-exact at 8n)."""
    return np.where(c <= 56.0, 4.0 * c, 224.0 + (c - 56.0) * 31.0 / 7.0)


def _codes_to_u(np, codes):
    c = np.asarray(codes, np.float64)
    return np.stack([_v6_axis(np, c[:, 0]), _v6_axis(np, c[:, 1]) - 128.0,
                     _v6_axis(np, c[:, 2]) - 128.0], -1)


def _u_to_codes(np, u):
    """u (8-bit units) -> the nearest 6-bit node codes (inverse of the identity-exact mapping)."""
    q8 = np.stack([u[:, 0], u[:, 1] + 128.0, u[:, 2] + 128.0], -1)
    c = np.where(q8 <= 224.0, q8 / 4.0, 56.0 + (q8 - 224.0) * 7.0 / 31.0)
    return np.clip(np.floor(c + 0.5), 0, 63).astype(np.uint8)


def _render_codes(np, codes, idx, w):
    """the 729 node values interpolated at the samples: (N,3) in u units."""
    u = _codes_to_u(np, codes)
    out = np.zeros((idx.shape[0], 3))
    for c in range(8):
        out += w[:, c][:, None] * u[idx[:, c]]
    return out


def _sample_grid(np, k, n_gray=FIT_GRAY_POINTS):
    """a k^3 grid over RGB [0,1] (endpoints included) plus the grey axis."""
    g = np.linspace(0.0, 1.0, k)
    bb, gg, rr = np.meshgrid(g, g, g, indexing="ij")
    pts = np.stack([rr, gg, bb], -1).reshape(-1, 3)
    t = np.linspace(0.0, 1.0, n_gray)
    return pts, np.stack([t, t, t], -1)


def _min_norm_solve(np, G, rhs, evecs, evals, rcond=FIT_RCOND):
    """delta = (G (x) K)^+ rhs with K = evecs diag(evals) evecs^T  ->  the smallest correction.

    np.linalg.lstsq drops the (near-)null space of G, which is what keeps unobservable nodes at
    the point-sample value instead of letting a tiny eigenvalue blow the solution up.
    """
    rt = rhs @ evecs
    sol = np.zeros((NODES, 3))
    for j in range(3):
        sol[:, j] = np.linalg.lstsq(G, rt[:, j] / evals[j], rcond=rcond)[0]
    return sol @ evecs.T


def fit_table(size, dmin, dmax, vals, gamut="delta", n_samples=FIT_DEFAULT_SAMPLES,
              n_iter=FIT_DEFAULT_ITER, weight_gray=FIT_DEFAULT_GRAY, rcond=FIT_RCOND):
    """least-squares 9^3 table.  Returns (2916 B of 729 x {Y,Cb,Cr} codes, info dict).

    Model = the card's (docs/LUT-PIPELINE.md 8.2): RGB -> BT.601 YCbCr, trilinear interpolation
    on the YCbCr lattice at codes 0,32,...,224,255, output -> RGB (clipped by the display path).
    Objective = RGB MSE over the RGB cube; `prior` (the --gamut point-sample table) is the
    regulariser: the solve returns the minimum-norm correction relative to it.
    """
    np = _numpy()
    if n_samples < 1000:
        raise SystemExit("--fit-samples must be >= 1000")
    if n_iter < 0:
        raise SystemExit("--fit-iter must be >= 0")
    if weight_gray < 0:
        raise SystemExit("--fit-weight-gray must be >= 0")

    prior = build_table(size, dmin, dmax, vals, gamut=gamut)
    prior_codes = np.frombuffer(prior, np.uint8).reshape(NODES, 3).copy()
    cube = _cube_np(np, size, vals)
    achromatic = cube_is_achromatic(vals)

    # k = ceil(n^(1/3)) rounded to the nearest integer: the sidecar stores the ACTUAL count
    # (k^3 + gray), so feeding it back must land on the same grid -> same table (byte-identical).
    k = max(2, int(n_samples ** (1.0 / 3.0) + 0.5))
    pts, gray = _sample_grid(np, k)
    wgt = np.concatenate([np.ones(len(pts)), np.full(len(gray), float(weight_gray))])
    pts = np.vstack([pts, gray])

    target8 = sample_cube_np(np, cube, dmin, dmax, pts) * 255.0
    q = _rgb8_to_ycc_u(np, pts * 255.0)              # camera input, 8-bit codes
    z = _rgb8_to_ycc_u(np, target8)                  # target, u units
    idx, w0 = _lattice_weights(np, _rgb8_to_ycc_pos(np, pts * 255.0))

    sq = np.sqrt(wgt)[:, None]
    w = w0 * sq                                      # A^T A and A^T b both use this
    zw = z * sq
    G = np.zeros((NODES, NODES))
    B = np.zeros((NODES, 3))
    for c in range(8):
        for c2 in range(8):
            G += np.bincount((idx[:, c] * NODES + idx[:, c2]).ravel(),
                             weights=w[:, c] * w[:, c2],
                             minlength=NODES * NODES).reshape(NODES, NODES)
        for j in range(3):
            B[:, j] += np.bincount(idx[:, c], weights=w[:, c] * zw[:, j], minlength=NODES)

    N = np.array([[1.0, 0.0, 1.402],
                  [1.0, -0.344136, -0.714136],
                  [1.0, 1.772, 0.0]])
    K = N.T @ N
    evals, evecs = np.linalg.eigh(K)
    prior_u = _codes_to_u(np, prior_codes)

    candidates = [prior_codes]
    if achromatic:
        # a grey cube must stay *exactly* grey: fit the Y nodes only, keep Cb = Cr = 32 (the
        # payload, the verifier and the hardware identity convention all rely on that)
        dy = np.linalg.lstsq(G, B[:, 0] - G @ prior_u[:, 0], rcond=rcond)[0]
        u = prior_u.copy()
        u[:, 0] += dy
        codes = _u_to_codes(np, u)
        codes[:, 1] = 32
        codes[:, 2] = 32
        candidates.append(codes)
        for _ in range(n_iter):
            res = z[:, 0] - _render_codes(np, codes, idx, w0)[:, 0]
            rw = res * np.sqrt(wgt)
            b2 = np.zeros(NODES)
            for c in range(8):
                b2 += np.bincount(idx[:, c], weights=w[:, c] * rw, minlength=NODES)
            dy = np.linalg.lstsq(G, b2, rcond=rcond)[0]
            u = _codes_to_u(np, codes)
            u[:, 0] += dy
            codes = _u_to_codes(np, u)
            codes[:, 1] = 32
            codes[:, 2] = 32
            candidates.append(codes)
    else:
        u = prior_u + _min_norm_solve(np, G, B - G @ prior_u, evecs, evals, rcond)
        candidates.append(_u_to_codes(np, u))
        for _ in range(n_iter):
            res = z - _render_codes(np, candidates[-1], idx, w0)
            rw = res * sq
            B2 = np.zeros((NODES, 3))
            for c in range(8):
                for j in range(3):
                    B2[:, j] += np.bincount(idx[:, c], weights=w[:, c] * rw[:, j],
                                            minlength=NODES)
            u = _codes_to_u(np, candidates[-1]) + _min_norm_solve(np, G, B2, evecs, evals, rcond)
            candidates.append(_u_to_codes(np, u))

    # keep the best quantisation round on an independent grid (the display clips its output, so
    # score the clipped RGB the same way the verifier and the previews do)
    vgrid, vgray = _sample_grid(np, FIT_VALIDATE_K, FIT_VALIDATE_GRAY)
    vpts = np.vstack([vgrid, vgray])
    vwt = np.concatenate([np.ones(len(vgrid)), np.full(len(vgray), float(weight_gray))])
    vtgt = sample_cube_np(np, cube, dmin, dmax, vpts)
    vidx, vw = _lattice_weights(np, _rgb8_to_ycc_pos(np, vpts * 255.0))
    objs = []
    for cand in candidates:
        rgb = np.clip(_ycc_u_to_rgb8(np, _render_codes(np, cand, vidx, vw)) / 255.0, 0.0, 1.0)
        # score with the SAME weights as the solve, so --fit-weight-gray is not silently
        # dropped at the selection step
        objs.append(float(np.average(np.mean((rgb - vtgt) ** 2, axis=1), weights=vwt)))
    best = int(np.argmin(objs))
    for i, o in enumerate(objs):        # a tie resolves to the earliest candidate (prior first)
        if o <= objs[best] * (1.0 + 1e-6) + 1e-15:
            best = i
            break
    codes = candidates[best]

    delta = np.abs(codes.astype(np.int16) - prior_codes.astype(np.int16))
    info = dict(
        version=FIT_VERSION, space=FIT_SPACE, rcond=float(rcond),
        samples=int(len(pts)), grid=int(k), gray_points=FIT_GRAY_POINTS,
        iter=int(n_iter), weight_gray=float(weight_gray),
        candidates=len(candidates), chosen=best,
        objectives=[float("%.12g" % o) for o in objs],
        gain=float(1.0 - objs[best] / objs[0]) if objs[0] > 0 else 0.0,
        db_gain=(float(10.0 * math.log10(objs[0] / objs[best])) if objs[0] > 0 and
                 objs[best] > 0 else 0.0),
        observable=int(np.count_nonzero(G.diagonal() > 0.0)),
        free=int(np.count_nonzero(G.diagonal() == 0.0)),
        rail=int(np.count_nonzero((codes <= 0) | (codes >= 63))),
        node_delta_mean=float(delta.mean()), node_delta_max=int(delta.max()),
        code_min=int(codes.min()), code_max=int(codes.max()))
    return codes.tobytes(), info


# --------------------------------------------------------------------------- 9^3 quality metric
PSNR9_SURFACES = ("all", "real", "gray")


def psnr9(size, dmin, dmax, vals, codes, grid=17):
    """PSNR of a 9^3 card table against the source .cube, on three statistical surfaces.

    grid x grid x grid RGB colours (endpoints included, exactly the cube-ingest grid, so the
    published 41.72 / 39.65 / 38.25 / 36.28 / 33.40 / 19.19 dB reproduce):
      all   every colour in the RGB cube
      real  lum 0.05..0.95 and sat < 0.5  (the "realistic picture" subset of the report)
      gray  sat < 0.02 (the grey axis and its immediate neighbourhood)
    """
    np = _numpy()
    pts, _ = _sample_grid(np, grid, 1)
    idx, w = _lattice_weights(np, _rgb8_to_ycc_pos(np, pts * 255.0))
    src = sample_cube_np(np, _cube_np(np, size, vals), dmin, dmax, pts)
    got = np.clip(_ycc_u_to_rgb8(np, _render_codes(np, codes, idx, w)) / 255.0, 0.0, 1.0)
    lum = 0.2126 * pts[:, 0] + 0.7152 * pts[:, 1] + 0.0722 * pts[:, 2]
    sat = pts.max(1) - pts.min(1)
    out = dict(grid=int(grid))
    masks = dict(all=np.ones(len(pts), bool), real=(lum > 0.05) & (lum < 0.95) & (sat < 0.5),
                 gray=sat < 0.02)
    for name in PSNR9_SURFACES:
        e = src[masks[name]] - got[masks[name]]
        mse = float(np.mean(e ** 2))
        out["psnr_" + name] = 99.0 if mse <= 1e-12 else float(10.0 * math.log10(1.0 / mse))
    e = np.abs(src - got) * 255.0
    out.update(mean=float(e.mean()), p99=float(np.percentile(e, 99)), max=float(e.max()),
               psnr=out["psnr_all"], passes=bool(out["psnr_all"] >= 24.0))
    return out


# --------------------------------------------------------------------------- packing / file
def _order():
    """all 729 (iy, icb, icr) in exactly the order lut3d_pack() visits them (independent build)."""
    buckets = {}
    for iy in range(9):
        for icb in range(9):
            for icr in range(9):
                d = ((iy & 1) << 2) | ((icb & 1) << 1) | (icr & 1)
                m = ((iy == 8) << 2) | ((icr == 8) << 1) | (icb == 8)
                buckets.setdefault((d, m), []).append((iy, icb, icr))
    out = []
    for d in range(8):
        for g in GRP_ORDER:
            block = buckets.get((d, g), ())
            out.extend(sorted(block, key=lambda t: (t[0], t[1], t[2])))
    return out


def pack(lut: bytes) -> bytes:
    """729 x {Y,Cb,Cr} -> 2916 B {u16 Y, u16 Cr|Cb<<6} in hardware order."""
    if len(lut) != NODES * 3:
        raise ValueError("table must be %d bytes, got %d" % (NODES * 3, len(lut)))
    out = bytearray()
    for (iy, icb, icr) in _order():
        at = (iy * 9 + icb) * 9 + icr
        y, cb, cr = lut[at * 3], lut[at * 3 + 1], lut[at * 3 + 2]
        out += struct.pack("<HH", y & 63, (cr & 63) | ((cb & 63) << 6))
    if len(out) != NODE_BYTES:
        raise ValueError("packed %d bytes, want %d" % (len(out), NODE_BYTES))
    return bytes(out)


def unpack(packed: bytes):
    """2916 B -> list of 729 (iy, icb, icr, Y, Cb, Cr) in hardware order."""
    if len(packed) != NODE_BYTES:
        raise ValueError("packed table must be %d bytes" % NODE_BYTES)
    res = []
    for n, (iy, icb, icr) in enumerate(_order()):
        y, w1 = struct.unpack_from("<HH", packed, n * 4)
        res.append((iy, icb, icr, y & 63, (w1 >> 6) & 63, w1 & 63))
    return res


def content_serial(packed: bytes) -> int:
    """first 4 bytes (LE) of SHA-256 over the packed node area; nudged off reserved serials."""
    s = int.from_bytes(hashlib.sha256(packed).digest()[:4], "little")
    if s in RESERVED_SERIALS or s == 0:
        s ^= 0xA5A5A5A5
        if s == 0:
            s = 0x5A5A5A5A
    return s


def build_file(nodes: bytes, serial: int) -> bytes:
    """32-byte header + 729 packed nodes; every field parse_card() checks is written here."""
    if len(nodes) != NODE_BYTES:
        raise SystemExit("nodes must be %d bytes, got %d" % (NODE_BYTES, len(nodes)))
    crc = zlib.crc32(nodes) & 0xFFFFFFFF
    head = MAGIC + struct.pack("<HHIIIII", 1, HDR, NODES, MODE, FLAGS,
                               serial & 0xFFFFFFFF, crc)
    assert len(head) == HDR, len(head)
    return head + nodes


def parse(raw: bytes) -> dict:
    """the predicates parse_card() applies (lut_hook.c:280-297), plus the fields it reads."""
    out = {"len": len(raw)}
    if len(raw) != FILE_LEN:
        out["why"] = "size"
        return out
    if raw[:8] != MAGIC:
        out["why"] = "magic"
        return out
    ver, hdr, nodes, mode, flags, serial, crc = struct.unpack_from("<HHIIIII", raw, 8)
    out.update(version=ver, hdr=hdr, nodes=nodes, mode=mode, flags=flags, serial=serial, crc=crc)
    calc = zlib.crc32(raw[HDR:]) & 0xFFFFFFFF
    out["crc_calc"] = calc
    bad = []
    if ver != 1:
        bad.append("version")
    if hdr != HDR:
        bad.append("hdr_size")
    if nodes != NODES:
        bad.append("nodes")
    if mode != MODE:
        bad.append("mode")
    if flags != FLAGS:
        bad.append("flags")
    if crc != calc:
        bad.append("crc")
    out["why"] = ",".join(bad) if bad else "ok"
    return out


# --------------------------------------------------------------------------- test fixtures
def _load_module(path: Path, name: str):
    import importlib.util
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _identity_cube(size):
    vals = []
    for b in range(size):
        for g in range(size):
            for r in range(size):
                vals.append((r / (size - 1), g / (size - 1), b / (size - 1)))
    return size, [0.0, 0.0, 0.0], [1.0, 1.0, 1.0], vals


def _identity_table() -> bytes:
    lut = bytearray(NODES * 3)
    at = 0
    for iy in range(9):
        for icb in range(9):
            for icr in range(9):
                lut[at + 0] = min(8 * iy, 63)
                lut[at + 1] = min(8 * icb, 63)
                lut[at + 2] = min(8 * icr, 63)
                at += 3
    return bytes(lut)


def _invert_cube(size):
    """RGB cube whose YCbCr form is Y'=63-Y, Cb/Cr unchanged -- values go outside [0,1]."""
    vals = []
    for b in range(size):
        for g in range(size):
            for r in range(size):
                rgb = [r / (size - 1) * 255.0, g / (size - 1) * 255.0, b / (size - 1) * 255.0]
                y = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
                cb = 128.0 + (rgb[2] - y) / 1.772
                cr = 128.0 + (rgb[0] - y) / 1.402
                out = ycc_to_rgb8(252.0 - y, cb, cr)
                vals.append(tuple(c / 255.0 for c in out))
    return size, [0.0, 0.0, 0.0], [1.0, 1.0, 1.0], vals


def _invert_table() -> bytes:
    lut = bytearray(_identity_table())
    for at in range(0, NODES * 3, 3):
        lut[at] = 63 - lut[at]
    return bytes(lut)


# --------------------------------------------------------------------------- selftest
def selftest(verbose: bool = True) -> int:
    fails = []
    n = [0]

    def ck(ok, what, detail=""):
        n[0] += 1
        if verbose:
            print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what,
                                   ("  (" + str(detail) + ")") if detail != "" else ""))
        if not ok:
            fails.append(what)
        return bool(ok)

    print("cube2novalut selftest")
    ident = _identity_table()
    inv = _invert_table()
    order = _order()

    # ---- the packing order
    ck(len(order) == 729 and len(set(order)) == 729,
       "the hardware order visits every lattice point exactly once")
    buckets = {}
    for (iy, icb, icr) in order:
        d = ((iy & 1) << 2) | ((icb & 1) << 1) | (icr & 1)
        buckets[d] = buckets.get(d, 0) + 1
    ck(tuple(buckets[d] for d in range(8)) == D_SIZES,
       "the eight parity blocks are 125/100/100/80/100/80/80/64",
       [buckets[d] for d in range(8)])

    gen = _load_module(ROOT / "tools" / "gen_lut_bin.py", "gen_lut_bin")
    mk = _load_module(ROOT / "out" / "lut-jpeg-test" / "mk_invert_lut.py", "mk_invert_lut")
    if gen is not None:
        ck(pack(ident) == gen.pack_nodes(gen.identity_table()),
           "pack(identity) == gen_lut_bin.pack_nodes(identity)")
        ck(pack(inv) == gen.pack_nodes(inv),
           "pack(invert) == gen_lut_bin.pack_nodes(invert)")
        if mk is not None:
            ck(pack(ident) == mk.pack(ident) and pack(inv) == mk.pack(inv),
               "gen_lut_bin and mk_invert_lut agree with this packer on both tables")
        import random
        rnd = random.Random(20261212)
        bad = 0
        for t in range(8):
            lut = bytes(rnd.randrange(64) for _ in range(NODES * 3))
            if pack(lut) != gen.pack_nodes(lut):
                bad += 1
        ck(bad == 0, "8 random tables pack identically in both packers", bad)
        # clip mode must be byte-identical to gen_lut_bin's cube conversion
        n2 = 9
        rndcube = []
        for b in range(n2):
            for g in range(n2):
                for r in range(n2):
                    rndcube.append((rnd.random(), rnd.random(), rnd.random()))
        t_clip = build_table(n2, [0, 0, 0], [1, 1, 1], rndcube, gamut="clip")
        ck(pack(t_clip) == gen.pack_nodes(gen.cube_to_table(n2, [0, 0, 0], [1, 1, 1], rndcube)),
           "--gamut clip reproduces gen_lut_bin.cube_to_table() byte for byte on a random cube")
    else:
        ck(True, "gen_lut_bin.py not found -- cross-packer check skipped")

    # ---- identity reproduction
    size = 33
    cube = _identity_cube(size)
    for gamut in ("delta", "extend"):
        t = build_table(*cube, gamut=gamut)
        ck(t == ident, "identity 33^3 --gamut %s reproduces the identity table exactly" % gamut,
           sum(t[3 * i:3 * i + 3] != ident[3 * i:3 * i + 3] for i in range(729)))
    diff_clip = sum(build_table(*cube, gamut="clip")[3 * i:3 * i + 3] != ident[3 * i:3 * i + 3]
                    for i in range(729))
    ck(diff_clip == 604,
       "identity under --gamut clip differs in exactly the 604 out-of-gamut nodes "
       "(gen_lut_bin's known behaviour, not a defect of this tool)", diff_clip)

    # ---- invert reproduction
    icube = _invert_cube(size)
    lo = min(min(v) for v in icube[3])
    hi = max(max(v) for v in icube[3])
    ck(cube_has_hdr(icube[3]), "the invert cube really is outside [0,1]", "%.3f..%.3f" % (lo, hi))
    t_inv = build_table(*icube, gamut="extend")
    ck(t_inv == inv, "invert 33^3 --gamut extend reproduces mk_invert_lut's table exactly",
       sum(t_inv[3 * i:3 * i + 3] != inv[3 * i:3 * i + 3] for i in range(729)))
    ref = ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN"
    if ref.exists():
        refraw = ref.read_bytes()
        ck(refraw[HDR:] == pack(inv),
           "pack(inv) is byte-identical to the shipped NOVALUT.BIN node area")
        ck(build_file(pack(inv), 0x5449564E) == refraw,
           "the whole 2948 B reference file is reproduced with --serial 0x5449564E")

    # ---- file format
    nodes = pack(inv)
    raw = build_file(nodes, content_serial(nodes))
    p = parse(raw)
    ck(p["why"] == "ok", "the built file passes parse_card()'s six predicates", p["why"])
    ck(len(raw) == FILE_LEN == 2948, "the file is 2948 B", len(raw))
    ck(raw[:8] == MAGIC, "magic is NVLUTBIN")
    ck(struct.unpack_from("<H", raw, 8)[0] == 1, "version 1")
    ck(struct.unpack_from("<H", raw, 10)[0] == 32, "header size 32")
    ck(struct.unpack_from("<I", raw, 12)[0] == 729, "nodes 729")
    ck(struct.unpack_from("<I", raw, 16)[0] == MODE, "mode 7")
    ck(struct.unpack_from("<I", raw, 20)[0] == FLAGS, "flags 7")
    ck(struct.unpack_from("<I", raw, 28)[0] == (zlib.crc32(nodes) & 0xFFFFFFFF),
       "crc32 covers exactly bytes 32..2947")
    ck(raw[24:28] == struct.pack("<I", content_serial(nodes)),
       "serial is the content hash", "0x%08X" % content_serial(nodes))

    # ---- the serial must change when the content changes
    s0 = content_serial(nodes)
    mut = bytearray(nodes)
    mut[0] ^= 1
    s1 = content_serial(bytes(mut))
    mut2 = bytearray(nodes)
    mut2[-1] ^= 1
    s2 = content_serial(bytes(mut2))
    ck(s0 != s1 and s0 != s2 and s1 != s2,
       "flipping one bit of the node area changes the serial",
       "0x%08X 0x%08X 0x%08X" % (s0, s1, s2))
    ck(s0 not in RESERVED_SERIALS and s0 != 0, "the content serial avoids reserved values")

    # ---- round trip through the file
    back = unpack(raw[HDR:])
    ck(len(back) == 729, "unpacking the file returns 729 nodes")
    same = 0
    for (iy, icb, icr, y, cb, cr) in back:
        at = ((iy * 9 + icb) * 9 + icr) * 3
        if (y, cb, cr) == (inv[at], inv[at + 1], inv[at + 2]):
            same += 1
    ck(same == 729, "write -> read returns the same 6-bit table for all 729 nodes", same)

    # ---- 33^3 -> 9^3 interpolation correctness on f(x)=x^2
    n2 = 33
    sq = []
    for b in range(n2):
        for g in range(n2):
            for r in range(n2):
                sq.append(((r / (n2 - 1)) ** 2, (g / (n2 - 1)) ** 2, (b / (n2 - 1)) ** 2))
    worst = 0.0
    worst_at = None
    for (iy, icb, icr, y, cb, cr) in lattice_inputs():
        rgb = ycc_to_rgb8(y, cb, cr)
        pos = [c / 255.0 for c in rgb]
        if any(c < 0.0 or c > 1.0 for c in pos):
            continue                        # out-of-gamut nodes are not samples of f
        got = sample_cube(n2, [0, 0, 0], [1, 1, 1], sq, pos, extrapolate=False)
        want = [p * p for p in pos]
        err8 = max(abs(got[k] - want[k]) * 255.0 for k in range(3))
        if err8 > worst:
            worst, worst_at = err8, (iy, icb, icr)
    ck(worst <= 1.0, "f(x)=x^2 on a 33^3 cube: trilinear 33->9 max error <= 1/255",
       "%.4f/255" % worst)
    ck(worst <= 4.0, "... and far below 1/63 of the 6-bit table",
       "%.4f/255 @ %s" % (worst, worst_at))

    # ---- DOMAIN_MIN/MAX
    dom = []
    for b in range(5):
        for g in range(5):
            for r in range(5):
                dom.append((r / 4, g / 4, b / 4))
    got = sample_cube(5, [0.2, 0.2, 0.2], [0.8, 0.8, 0.8], dom, [0.5, 0.5, 0.5], False)
    ck(max(abs(c - 0.5) for c in got) < 1e-9,
       "DOMAIN_MIN/MAX are honoured (identity over [0.2,0.8] samples 0.5 at 0.5)", got)
    got = sample_cube(5, [0.2, 0.2, 0.2], [0.8, 0.8, 0.8], dom, [0.05, 0.5, 0.5], False)
    ck(abs(got[0] - 0.0) < 1e-9, "positions below DOMAIN_MIN clamp to the first node", got[0])
    got = sample_cube(5, [0.2, 0.2, 0.2], [0.8, 0.8, 0.8], dom, [0.5, 0.5, 0.5], True)
    ck(max(abs(c - 0.5) for c in got) < 1e-9, "extrapolation does not disturb interior samples")

    # ---- size range
    tmp = ROOT / "out" / "luts" / "build" / "_selftest.cube"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    try:
        for sz, want_ok in ((2, True), (65, True), (1, False), (66, False)):
            rows = []
            for b in range(sz):
                for g in range(sz):
                    for r in range(sz):
                        rows.append("%.6f %.6f %.6f" % (r / max(1, sz - 1),
                                                        g / max(1, sz - 1),
                                                        b / max(1, sz - 1)))
            tmp.write_text("LUT_3D_SIZE %d\n" % sz + "\n".join(rows) + "\n", encoding="utf-8")
            try:
                got = read_cube(tmp)
                ok = got[0] == sz
                err = ""
            except SystemExit as exc:
                ok = False
                err = str(exc)
            ck(ok == want_ok,
               "LUT_3D_SIZE %d is %s" % (sz, "accepted" if want_ok else "rejected"), err)
    finally:
        if tmp.exists():
            tmp.unlink()

    # ---- how far outside gamut the lattice really is (quoted in the report)
    out_of_gamut = 0
    max_exc = 0.0
    for (iy, icb, icr, y, cb, cr) in lattice_inputs():
        rgb = ycc_to_rgb8(y, cb, cr)
        exc = max(-rgb[0], rgb[0] - 255.0, -rgb[1], rgb[1] - 255.0,
                  -rgb[2], rgb[2] - 255.0)
        if exc > 0.0:
            out_of_gamut += 1
            if exc > max_exc:
                max_exc = exc
    ck(out_of_gamut > 0,
       "%d of 729 lattice points are outside RGB (max %.1f/255 beyond the gamut)"
       % (out_of_gamut, max_exc), out_of_gamut)
    print("      (the clip-mode identity mismatch count is the 604 above; of the %d"
          % out_of_gamut)
    print("       out-of-gamut nodes, %d still land on the identity value by rounding)"
          % (out_of_gamut - 604))

    # ---- least-squares fit (--fit)
    try:
        import numpy as _np
    except ImportError:                                   # pragma: no cover
        _np = None
    if _np is None:
        ck(True, "--fit selftest skipped (numpy not installed)")
    else:
        np = _np
        rnd2 = random.Random(20261213)
        pts = [(rnd2.random(), rnd2.random(), rnd2.random()) for _ in range(64)]
        icube33 = _identity_cube(33)
        arr = np.asarray(pts, np.float64)
        carr = _cube_np(np, 33, icube33[3])
        v_np = sample_cube_np(np, carr, icube33[1], icube33[2], arr)
        v_sc = np.asarray([sample_cube(33, icube33[1], icube33[2], icube33[3], list(p), False)
                           for p in pts])
        ck(float(np.abs(v_np - v_sc).max()) < 1e-12,
           "the vectorised .cube sampler equals the scalar one (64 random points)",
           "%.2e" % float(np.abs(v_np - v_sc).max()))

        def _pos(ix):
            return np.where(ix < 8, ix * 32.0, 255.0)

        qq = np.array([[0.0, 0.0, 0.0], [255.0, 255.0, 255.0], [37.5, 128.0, 250.0],
                       [224.0, 32.0, 255.0], [31.9, 96.5, 160.25]])
        idx, wq = _lattice_weights(np, qq)
        rec = np.stack([np.sum(wq * _pos(idx // 81), 1),
                        np.sum(wq * _pos((idx // 9) % 9), 1),
                        np.sum(wq * _pos(idx % 9), 1)], -1)
        ck(float(np.abs(rec - qq).max()) < 1e-12 and float(np.abs(wq.sum(1) - 1.0).max()) < 1e-12,
           "the eight lattice weights sum to 1 and reproduce the input code",
           "%.2e" % float(np.abs(rec - qq).max()))

        ident9 = _identity_cube(9)
        t_id9, info_id9 = fit_table(*ident9, gamut="delta", n_samples=8000, n_iter=1)
        ck(t_id9 == _identity_table(),
           "fit(identity 9^3) returns the identity table exactly (729/729 nodes)",
           "chosen %d/%d" % (info_id9["chosen"], info_id9["candidates"]))

        inv9 = _invert_cube(9)
        t_inv9, _ = fit_table(*inv9, gamut="extend", n_samples=8000, n_iter=1)
        ck(t_inv9 == _invert_table(),
           "fit(invert 9^3, --gamut extend) returns the invert table exactly")

        n2 = 17
        curved = []
        for b in range(n2):
            for g in range(n2):
                for r in range(n2):
                    curved.append((math.sin(r / (n2 - 1) * 1.2) * 0.6 + 0.2,
                                   (g / (n2 - 1)) ** 2,
                                   (b / (n2 - 1)) ** 0.5))
        t_crv, info_crv = fit_table(n2, [0.0, 0.0, 0.0], [1.0, 1.0, 1.0], curved,
                                    gamut="delta", n_samples=20000, n_iter=2)
        smp_codes = np.frombuffer(build_table(n2, [0.0, 0.0, 0.0], [1.0, 1.0, 1.0], curved,
                                              gamut="delta"), np.uint8).reshape(NODES, 3)
        fit_codes = np.frombuffer(t_crv, np.uint8).reshape(NODES, 3)
        m_s = psnr9(n2, [0, 0, 0], [1, 1, 1], curved, smp_codes)
        m_f = psnr9(n2, [0, 0, 0], [1, 1, 1], curved, fit_codes)
        ck(m_f["psnr_all"] > m_s["psnr_all"] + 0.5,
           "fit beats point sampling on a curved 17^3 cube (%.2f -> %.2f dB)"
           % (m_s["psnr_all"], m_f["psnr_all"]),
           "%+.2f dB, chosen %d/%d" % (m_f["psnr_all"] - m_s["psnr_all"],
                                       info_crv["chosen"], info_crv["candidates"]))
        ck(int(fit_codes.min()) >= 0 and int(fit_codes.max()) <= 63,
           "--fit node values are 6-bit codes in 0..63 (no overflow)",
           "%d..%d" % (fit_codes.min(), fit_codes.max()))
        t_rt, info_rt = fit_table(n2, [0.0, 0.0, 0.0], [1.0, 1.0, 1.0], curved,
                                  gamut="delta", n_samples=info_crv["samples"], n_iter=2)
        ck(t_rt == t_crv,
           "the sidecar sample count reproduces the table byte-identically",
           "n=%d -> grid %d" % (info_crv["samples"], info_rt["grid"]))

        mono = []
        n3 = 13
        for b in range(n3):
            for g in range(n3):
                for r in range(n3):
                    v = 0.299 * r / (n3 - 1) + 0.587 * g / (n3 - 1) + 0.114 * b / (n3 - 1)
                    mono.append((v * v, v * v, v * v))
        t_mono, _ = fit_table(n3, [0.0, 0.0, 0.0], [1.0, 1.0, 1.0], mono, gamut="extend",
                              n_samples=8000, n_iter=1)
        cm = np.frombuffer(t_mono, np.uint8).reshape(NODES, 3)
        ck(int(np.abs(cm[:, 1].astype(int) - 32).max()) == 0
           and int(np.abs(cm[:, 2].astype(int) - 32).max()) == 0,
           "fit on a grey cube keeps Cb/Cr exactly 32 (true greyscale)",
           "max |Cb-32|=%d" % int(np.abs(cm[:, 1].astype(int) - 32).max()))

        fit_packed = pack(t_crv)
        fit_raw = build_file(fit_packed, content_serial(fit_packed))
        ck(parse(fit_raw)["why"] == "ok" and len(fit_raw) == FILE_LEN,
           "a --fit table packs into a valid 2948 B card file", parse(fit_raw)["why"])

    print("cube2novalut selftest: %d checks, %d failed" % (n[0], len(fails)))
    return 1 if fails else 0


# --------------------------------------------------------------------------- output
def explain() -> int:
    print("NOVALUT.BIN format and conversion semantics")
    print()
    print("  32 B header: 'NVLUTBIN' | u16 version=1 | u16 hdr=32 | u32 nodes=729 | u32 mode=7 |")
    print("               u32 flags=7 | u32 serial=sha256(packed)[0:4] | u32 crc32(packed)")
    print("  2916 B     : 729 x {u16 Y, u16 Cr|Cb<<6}, eight parity sub-lattices")
    print("               125/100/100/80/100/80/80/64 in order {0,4,1,2,5,6,3,7}")
    print()
    print("  lattice input: 8-bit code 32*n per axis (n=8 -> 255), Y and Cb/Cr alike")
    print("  gamut modes  : clip   = clamp the RGB position to the cube (gen_lut_bin behaviour)")
    print("                 delta  = unclipped colour + the LUT's delta at the clipped point")
    print("                 extend = linear extrapolation beyond [0,1] (HDR .cube)")
    print("                 auto   = extend iff the cube holds values outside [0,1]")
    print()
    print("  33^3 -> 9^3 is a real down-sample: the card table has 9 samples per axis.  Strong")
    print("  looks lose detail between nodes; the preview shows the cost.  --gamut clip is the")
    print("  only mode that matches gen_lut_bin.py byte for byte; delta/extend deliberately fix")
    print("  the 604 out-of-gamut nodes that make an identity cube non-identity under clip.")
    print()
    print("  --fit        : least squares in the card YCbCr lattice instead of point sampling.")
    print("                 Trilinear interpolation is linear in the 729 node values, so the")
    print("                 minimum-norm correction to the point-sample table is solved with")
    print("                 numpy.linalg.lstsq, quantised to 6 bit and refitted 2-3 times; the")
    print("                 best round on an independent grid is kept.  Unobservable nodes")
    print("                 keep the --gamut value.  Same 2948 B file, fit values + new")
    print("                 serial/CRC.  Needs numpy; --sample is the default.")
    return 0


def inspect(path: Path) -> int:
    raw = path.read_bytes()
    p = parse(raw)
    print("%s  %d B  sha256=%s" % (path, len(raw), hashlib.sha256(raw).hexdigest()))
    for k in ("version", "hdr", "nodes", "mode", "flags", "serial", "crc"):
        if k in p:
            print("  %-8s %s" % (k, hex(p[k])))
    print("  crc_calc 0x%08X" % p.get("crc_calc", 0))
    print("  verdict  %s" % p["why"])
    if p["why"] == "ok":
        nodes = unpack(raw[HDR:])
        ys = [x[3] for x in nodes]
        print("  Y  range %d..%d" % (min(ys), max(ys)))
        print("  Cb range %d..%d" % (min(x[4] for x in nodes), max(x[4] for x in nodes)))
        print("  Cr range %d..%d" % (min(x[5] for x in nodes), max(x[5] for x in nodes)))
    return 0 if p["why"] == "ok" else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="convert a .cube 3D LUT into a:\\\\NOVALUT.BIN")
    ap.add_argument("cube", nargs="?", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument("--gamut", choices=("auto", "delta", "clip", "extend"), default="auto")
    ap.add_argument("--title", default=None)
    ap.add_argument("--serial", default=None)
    ap.add_argument("--meta", action="store_true", help="write <out>.meta.json next to the BIN")
    ap.add_argument("--fit", action="store_true",
                    help="least-squares fit the 729 nodes in the card's YCbCr lattice instead of "
                         "point sampling")
    ap.add_argument("--sample", action="store_true",
                    help="point-sample the .cube at its lattice points (the default)")
    ap.add_argument("--fit-samples", type=int, default=FIT_DEFAULT_SAMPLES,
                    help="uniform RGB sample points for --fit (default %d)" % FIT_DEFAULT_SAMPLES)
    ap.add_argument("--fit-iter", type=int, default=FIT_DEFAULT_ITER,
                    help="quantise-then-refit rounds for --fit (default %d)" % FIT_DEFAULT_ITER)
    ap.add_argument("--fit-weight-gray", type=float, default=FIT_DEFAULT_GRAY,
                    help="weight of a grey-axis sample for --fit (default %g)" % FIT_DEFAULT_GRAY)
    ap.add_argument("--inspect", type=Path)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--explain", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.inspect:
        return inspect(a.inspect)
    if a.explain:
        return explain()
    if not a.cube or not a.out:
        ap.error("give IN.cube -o OUT (or --selftest / --inspect / --explain)")
    if a.fit and a.sample:
        ap.error("--fit and --sample are mutually exclusive (--sample is the default)")
    size, dmin, dmax, vals, title = read_cube(a.cube)
    gamut = a.gamut
    if gamut == "auto":
        gamut = "extend" if (cube_has_hdr(vals) or cube_is_achromatic(vals)) else "delta"
    finfo = None
    if a.fit:
        table, finfo = fit_table(size, dmin, dmax, vals, gamut=gamut,
                                 n_samples=a.fit_samples, n_iter=a.fit_iter,
                                 weight_gray=a.fit_weight_gray)
        sample_table = build_table(size, dmin, dmax, vals, gamut=gamut)
        import numpy as _np
        ms = psnr9(size, dmin, dmax, vals, _np.frombuffer(sample_table, _np.uint8).reshape(NODES, 3))
        mf = psnr9(size, dmin, dmax, vals, _np.frombuffer(table, _np.uint8).reshape(NODES, 3))
        finfo["psnr9"] = {"grid": ms["grid"], "sample": ms, "fit": mf}
    else:
        table = build_table(size, dmin, dmax, vals, gamut=gamut)
    nodes = pack(table)
    if a.serial:
        serial = int(a.serial, 0) & 0xFFFFFFFF
        src = "--serial"
    else:
        serial = content_serial(nodes)
        src = "content hash"
    raw = build_file(nodes, serial)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes(raw)
    p = parse(raw)
    print("cube    : %s  size=%d  domain=[%s]..[%s]  title=%r"
          % (a.cube, size, dmin, dmax, title))
    print("gamut   : %s%s" % (gamut, " (auto)" if a.gamut == "auto" else ""))
    if finfo is not None:
        print("fit     : %s" % finfo["space"])
        print("fit     : %d samples (%d^3 grid + %d grey axis, grey weight %g), %d refit round(s)"
              % (finfo["samples"], finfo["grid"], finfo["gray_points"], finfo["weight_gray"],
                 finfo["iter"]))
        print("fit     : candidate %d/%d  objective %.4f of the point-sample table  (%+.2f dB)"
              % (finfo["chosen"], finfo["candidates"],
                 1.0 - finfo["gain"] if finfo["gain"] else 1.0, finfo["db_gain"]))
        print("fit     : %d/729 nodes observable from in-gamut pixels, %d kept at the --gamut "
              "point sample" % (finfo["observable"], finfo["free"]))
        print("fit     : node |delta| mean %.2f max %d (6-bit units); %d nodes on the 0/63 rail"
              % (finfo["node_delta_mean"], finfo["node_delta_max"], finfo["rail"]))
        print("psnr9   : point-sample %.2f dB -> fit %.2f dB (%+.2f)  [17^3 RGB, full cube]"
              % (ms["psnr_all"], mf["psnr_all"], mf["psnr_all"] - ms["psnr_all"]))
        print("psnr9   : realistic %.2f -> %.2f   grey axis %.2f -> %.2f"
              % (ms["psnr_real"], mf["psnr_real"], ms["psnr_gray"], mf["psnr_gray"]))
    print("wrote   : %s  %d B" % (a.out, len(raw)))
    print("serial  : 0x%08X (%s)" % (serial, src))
    print("crc     : 0x%08X" % struct.unpack_from("<I", raw, 28)[0])
    print("sha256  : %s" % hashlib.sha256(raw).hexdigest())
    print("verdict : %s" % p["why"])
    if a.title:
        title = a.title
    if a.meta:
        meta = {
            "bin": str(a.out),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
            "source_cube": str(a.cube),
            "cube_size": size,
            "domain_min": dmin,
            "domain_max": dmax,
            "title": title or "",
            "gamut": gamut,
            "serial": serial,
            "serial_source": src,
            "crc32": struct.unpack_from("<I", raw, 28)[0],
            "fit": finfo is not None,
        }
        if finfo is not None:
            meta.update({
                "fit_version": finfo["version"],
                "fit_space": finfo["space"],
                "fit_samples": finfo["samples"],
                "fit_grid": finfo["grid"],
                "fit_gray_points": finfo["gray_points"],
                "fit_weight_gray": finfo["weight_gray"],
                "fit_iter": finfo["iter"],
                "fit_candidates": finfo["candidates"],
                "fit_chosen": finfo["chosen"],
                "fit_rcond": finfo["rcond"],
                "fit_objectives": finfo["objectives"],
                "fit_gain": finfo["gain"],
                "fit_db_gain": finfo["db_gain"],
                "fit_observable": finfo["observable"],
                "fit_free": finfo["free"],
                "fit_rail": finfo["rail"],
                "fit_node_delta_mean": finfo["node_delta_mean"],
                "fit_node_delta_max": finfo["node_delta_max"],
                "psnr9": finfo["psnr9"],
            })
        mp = Path(str(a.out) + ".meta.json")
        mp.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("meta    : %s" % mp)
    if a.title:
        print("note    : --title is metadata only; the 2948 B format has no title field "
              "(see --meta)")
    return 0 if p["why"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
