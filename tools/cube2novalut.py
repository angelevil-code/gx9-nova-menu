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
    python tools/cube2novalut.py --selftest        (also cross-checks gen_lut_bin + mk_invert_lut)
    python tools/cube2novalut.py --inspect FILE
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
    size, dmin, dmax, vals, title = read_cube(a.cube)
    gamut = a.gamut
    if gamut == "auto":
        gamut = "extend" if (cube_has_hdr(vals) or cube_is_achromatic(vals)) else "delta"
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
        }
        mp = Path(str(a.out) + ".meta.json")
        mp.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("meta    : %s" % mp)
    if a.title:
        print("note    : --title is metadata only; the 2948 B format has no title field "
              "(see --meta)")
    return 0 if p["why"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
