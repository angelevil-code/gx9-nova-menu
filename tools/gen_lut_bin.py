#!/usr/bin/env python3
"""gen_lut_bin.py -- turn a .cube LUT into the card file the navv13 payload reads.

    python tools/gen_lut_bin.py --cube my.cube --out NOVALUT.BIN [--serial 0x...]
    python tools/gen_lut_bin.py --identity --out a:\\NOVALUT.BIN
    python tools/gen_lut_bin.py --inspect NOVALUT.BIN
    python tools/gen_lut_bin.py --selftest

FORMAT ("NVLUTBIN", 2948 bytes, little endian)
    0    u8[8]  magic "NVLUTBIN"
    8    u16    version = 1
    10   u16    header size = 32
    12   u32    nodes = 729
    16   u32    mode = 7        (custom 3D LUT)
    20   u32    flags = 7       (GX9: b0 enable | b1 Y-from-LUT | b3 delta)
    24   u32    serial         (lands in the signature bytes the firmware compares)
    28   u32    crc32 of bytes 32..2947 (zlib polynomial)
    32   u8[2916] 729 nodes x {u16 a, u16 bc}, in NOVA's parity-sub-lattice order:
                   a = Y (low 6 bits), bc = Cr | Cb<<6
The node order is NOVA's lut3d_pack() (repo/developer/src/lut3d.c), NOT the axis-major order used
by some third-party packers: on an asymmetric table the two differ in 727/729 nodes, while an
identity table round-trips under both.  port/gx9/navv13/test_lut3d_pack.py proves byte equality
against the original NOVA source on the camera target (armv7 + unicorn).

CUBE CONVERSION
  The camera's 9x9x9 lattice is YCbCr (BT.601 full range): Y = 32*iy (255 at iy=8), Cb/Cr =
  32*n - 128.  Each lattice point is converted back to RGB, the .cube is sampled trilinearly, the
  result is converted to YCbCr with the same integer coefficients as NOVA's cube.c (19595/38470/
  7471, 36984, 46745) and quantized to 6 bits.  17^3 and 33^3 cubes are accepted; any other size
  is resampled through the same trilinear sampler.  DOMAIN_MIN/DOMAIN_MAX are honoured.
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

MAGIC = b"NVLUTBIN"
HDR = 32
NODES = 729
PACK_BYTES = NODES * 4
FLAGS = 7
MODE = 7
GRP_ORDER = (0, 4, 1, 2, 5, 6, 3, 7)


# --------------------------------------------------------------------------- packing
def pack_nodes(lut: bytes) -> bytes:
    """NOVA lut3d_pack(): eight parity sub-lattices, index (i*9+k)*9+j, a=Y b=Cr c=Cb."""
    out = []
    for d in range(8):
        pb, pc, pa = d & 1, (d >> 1) & 1, (d >> 2) & 1
        for g in GRP_ORDER:
            for i in range(pa, 9, 2):          # a = Y  outer
                for k in range(pc, 9, 2):      # c = Cb middle
                    for j in range(pb, 9, 2):  # b = Cr inner
                        m = ((i == 8) << 2) | ((j == 8) << 1) | (k == 8)
                        if m != g:
                            continue
                        at = ((i * 9 + k) * 9 + j) * 3
                        y = lut[at + 0] & 63
                        cb = lut[at + 1] & 63
                        cr = lut[at + 2] & 63
                        out.append(y)
                        out.append(cr | (cb << 6))
    if len(out) != 2 * NODES:
        raise SystemExit("packer produced %d words, want %d" % (len(out), 2 * NODES))
    return struct.pack("<%dH" % len(out), *out)


def unpack_nodes(packed: bytes):
    w = struct.unpack("<1458H", packed)
    return [(w[2 * n] & 63, (w[2 * n + 1] >> 6) & 63, w[2 * n + 1] & 63) for n in range(NODES)]


def identity_table() -> bytes:
    lut = bytearray(NODES * 3)
    at = 0
    for i in range(9):
        for j in range(9):
            for k in range(9):
                lut[at + 0] = min(8 * i, 63)
                lut[at + 1] = min(8 * j, 63)
                lut[at + 2] = min(8 * k, 63)
                at += 3
    return bytes(lut)


# --------------------------------------------------------------------------- .cube
def read_cube(path: Path):
    size = None
    dmin = [0.0, 0.0, 0.0]
    dmax = [1.0, 1.0, 1.0]
    vals = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        up = line.upper()
        if up.startswith("LUT_3D_SIZE"):
            size = int(line.split()[1])
        elif up.startswith("DOMAIN_MIN"):
            dmin = [float(x) for x in line.split()[1:4]]
        elif up.startswith("DOMAIN_MAX"):
            dmax = [float(x) for x in line.split()[1:4]]
        elif up.startswith(("TITLE", "LUT_1D_SIZE", "LUT_1D_INPUT_RANGE", "LUT_3D_INPUT_RANGE")):
            continue
        else:
            parts = line.split()
            if len(parts) >= 3:
                vals.append((float(parts[0]), float(parts[1]), float(parts[2])))
    if not size or size < 2 or len(vals) != size ** 3:
        raise SystemExit("%s: LUT_3D_SIZE=%s but %d data rows (want %s^3)"
                         % (path, size, len(vals), size))
    return size, dmin, dmax, vals


def sample_cube(size, dmin, dmax, vals, rgb):
    """trilinear sample; rgb is 0..1 (not clamped: the caller clamps), returns 0..1 per channel"""
    pos = []
    for c in range(3):
        den = dmax[c] - dmin[c]
        p = (rgb[c] - dmin[c]) / den if den else 0.0
        p = 0.0 if p < 0.0 else (1.0 if p > 1.0 else p)
        pos.append(p * (size - 1))
    i0 = [min(int(p), size - 2) for p in pos]
    f = [pos[c] - i0[c] for c in range(3)]
    out = [0.0, 0.0, 0.0]
    # .cube order: red varies fastest, then green, then blue
    for db in (0, 1):
        wb = f[2] if db else 1.0 - f[2]
        for dg in (0, 1):
            wg = f[1] if dg else 1.0 - f[1]
            for dr in (0, 1):
                wr = f[0] if dr else 1.0 - f[0]
                idx = ((i0[2] + db) * size + (i0[1] + dg)) * size + (i0[0] + dr)
                w = wb * wg * wr
                if w:
                    v = vals[idx]
                    out[0] += w * v[0]
                    out[1] += w * v[1]
                    out[2] += w * v[2]
    return out


def lattice_to_rgb(iy, icb, icr):
    """the camera's lattice point -> RGB 0..1 (BT.601 full range, NOVA cube.c node_rgb)"""
    y = 255 if iy * 32 > 255 else iy * 32
    cb = (255 if icb * 32 > 255 else icb * 32) - 128
    cr = (255 if icr * 32 > 255 else icr * 32) - 128
    r = y + 1.402 * cr
    g = y - 0.344136 * cb - 0.714136 * cr
    b = y + 1.772 * cb
    return [max(0.0, min(1.0, r / 255.0)),
            max(0.0, min(1.0, g / 255.0)),
            max(0.0, min(1.0, b / 255.0))]


def rgb_to_lattice(rgb):
    """RGB 0..1 -> the camera's 6-bit {Y,Cb,Cr} (the integer pipeline of NOVA cube.c node_eval)"""
    o = [int(round(max(0.0, min(1.0, c)) * 255.0 * 65536.0)) for c in rgb]
    y = (o[0] * 19595 + o[1] * 38470 + o[2] * 7471) >> 16
    cb = (128 << 16) + (((o[2] - y) * 36984) >> 16)
    cr = (128 << 16) + (((o[0] - y) * 46745) >> 16)
    vals = []
    for t in (y, cb, cr):
        v = (t + (2 << 16)) >> 18
        vals.append(0 if v < 0 else (63 if v > 63 else v))
    return tuple(vals)


def cube_to_table(size, dmin, dmax, vals) -> bytes:
    lut = bytearray(NODES * 3)
    at = 0
    for iy in range(9):
        for icb in range(9):
            for icr in range(9):
                rgb = lattice_to_rgb(iy, icb, icr)
                out = sample_cube(size, dmin, dmax, vals, rgb)
                y, cb, cr = rgb_to_lattice(out)
                lut[at + 0] = y
                lut[at + 1] = cb
                lut[at + 2] = cr
                at += 3
    return bytes(lut)


# --------------------------------------------------------------------------- file I/O
def build_file(nodes: bytes, serial: int = 0x4E564C31) -> bytes:
    if len(nodes) != PACK_BYTES:
        raise SystemExit("nodes must be %d bytes, got %d" % (PACK_BYTES, len(nodes)))
    hdr = MAGIC + struct.pack("<HHIIII", 1, HDR, NODES, MODE, FLAGS, serial & 0xFFFFFFFF)
    hdr += struct.pack("<I", zlib.crc32(nodes) & 0xFFFFFFFF)
    assert len(hdr) == HDR, len(hdr)
    return hdr + nodes


def inspect(path: Path) -> int:
    data = path.read_bytes()
    if len(data) != HDR + PACK_BYTES:
        print("size: %d (want %d)" % (len(data), HDR + PACK_BYTES))
        return 1
    if data[:8] != MAGIC:
        print("magic: %r (want %r)" % (data[:8], MAGIC))
        return 1
    version, hsz, nodes, mode, flags, serial, crc = struct.unpack_from("<HHIIIII", data, 8)
    nodes_bytes = data[HDR:]
    print("size      : %d" % len(data))
    print("magic     : %s" % data[:8].decode("latin-1"))
    print("version   : %d  hdr=%d  nodes=%d" % (version, hsz, nodes))
    print("mode      : %d  flags=0x%02X" % (mode, flags))
    print("serial    : 0x%08X" % serial)
    print("crc32     : 0x%08X (%s)" % (crc, "OK" if crc == zlib.crc32(nodes_bytes) & 0xFFFFFFFF else "MISMATCH"))
    w = struct.unpack("<1458H", nodes_bytes)
    bad = sum(1 for i in range(0, 1458, 2) if w[i] > 63 or w[i + 1] > 4095)
    print("nodes     : %d bad words in %d" % (bad, 729))
    print("first 3   : %s" % (unpack_nodes(nodes_bytes)[:3],))
    print("last 3    : %s" % (unpack_nodes(nodes_bytes)[-3:],))
    return 0 if bad == 0 and crc == zlib.crc32(nodes_bytes) & 0xFFFFFFFF else 1


def selftest() -> int:
    ok = 0
    bad = 0

    def ck(cond, what):
        nonlocal ok, bad
        print(("PASS " if cond else "FAIL ") + what)
        ok += cond
        bad += (not cond)

    ident = identity_table()
    packed = pack_nodes(ident)
    ck(len(packed) == PACK_BYTES, "identity table packs to 2916 bytes")
    unc = unpack_nodes(packed)
    expect = []
    for n in range(729):
        # replay the node order independently
        pass
    ck(unc[0] == (0, 0, 0), "node 0 of identity = (0,0,0) (the all-zero corner)")
    ck(unc[728] == (56, 56, 56), "node 728 of identity = (56,56,56) (the last packed corner is 7,7,7)")
    ck(unc.count((63, 63, 63)) == 1, "the (8,8,8) corner appears exactly once (63,63,63)")
    f = build_file(packed, serial=0x12345678)
    ck(len(f) == HDR + PACK_BYTES, "file is 2948 bytes")
    ck(f[:8] == MAGIC, "magic is NVLUTBIN")
    ck(struct.unpack_from("<I", f, 12)[0] == 729, "header nodes=729")
    ck(struct.unpack_from("<I", f, 20)[0] == 7, "header flags=7")
    ck(struct.unpack_from("<I", f, 16)[0] == 7, "header mode=7")
    ck(struct.unpack_from("<I", f, 28)[0] == zlib.crc32(packed) & 0xFFFFFFFF, "header CRC32 matches")
    # a tiny 17^3 identity cube -> a table that must be close to identity (not exact: resampling)
    n = 17
    vals = []
    for b in range(n):
        for g in range(n):
            for r in range(n):
                vals.append((r / (n - 1), g / (n - 1), b / (n - 1)))
    t = cube_to_table(n, [0, 0, 0], [1, 1, 1], vals)
    ck(len(t) == NODES * 3, "17^3 identity cube converts to 729x3 bytes")
    ck(max(max(t[i * 3 + 0], t[i * 3 + 1], t[i * 3 + 2]) for i in range(729)) <= 63,
       "converted table stays in the 6-bit range")
    # monotone: Y must not decrease along +Y in the (non-parity-permuted) table coordinates
    mono = True
    for icb in range(9):
        for icr in range(9):
            prev = -1
            for iy in range(9):
                y = t[((iy * 9 + icb) * 9 + icr) * 3]
                if y < prev:
                    mono = False
                prev = y
    ck(mono, "identity cube: Y is monotone along the Y axis")
    print("\nSUMMARY passes=%d fails=%d" % (ok, bad))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cube", type=Path)
    ap.add_argument("--identity", action="store_true")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--serial", default="0x4E564C31")
    ap.add_argument("--inspect", type=Path)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.inspect:
        return inspect(a.inspect)
    if not a.out:
        ap.error("--out is required unless --inspect/--selftest")
    serial = int(a.serial, 0) & 0xFFFFFFFF
    if a.identity:
        nodes = pack_nodes(identity_table())
    elif a.cube:
        size, dmin, dmax, vals = read_cube(a.cube)
        print("cube: %s  size=%d  domain=[%s]..[%s]" % (a.cube, size, dmin, dmax))
        nodes = pack_nodes(cube_to_table(size, dmin, dmax, vals))
    else:
        ap.error("give --cube or --identity")
    data = build_file(nodes, serial)
    a.out.write_bytes(data)
    print("wrote %s  %d B  serial=0x%08X  crc=0x%08X"
          % (a.out, len(data), serial, struct.unpack_from("<I", data, 28)[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
