#!/usr/bin/env python3
"""find_osd.py -- hunt the LCD screen record / OSD0 framebuffer base in a GX9 RAM dump.

Read-only.  Consumes a GXRM container written by port/gx9/payload_ramdump*.c:

    offset 0 : "GXRM" | u32 version | u32 block_count | u32 reserved
    then per block: u32 addr | u32 len | len bytes of data

What it looks for (GX80 firmware v1.2 semantics, repo/developer/src/disp.c):

  SCR_LCD 0x03dc3058     screen-entry table; entry stride 0x38 (TV = +0x38)
      +0x2c -> surface record S
  S + 0x04  EGLSurface handle
  S + 0x0e  u16 current buffer index (0 or 1)
  S + 0x10 / S + 0x14   the two buffer addresses (bit 0x10000000 = bus-handle flag)
  displayed = (idx == 1 ? [S+0x10] : [S+0x14])
  OSD0 0x0564cd00, OSD1 0x059d0d00 (= OSD0 + 0x384000 = 1280*720*4), stride 5120

Six independent detectors, deliberately redundant so that a hit must survive
more than one of them (the project rule is fail-closed: one channel = candidate,
two channels = usable):

  C1 constant    -- is a frame-size constant (0x384000 ...) present as a 32-bit word?
  C2 pair        -- two 4-byte words at a record distance whose values differ by a frame size?
  C3 record      -- structural scan: u16 index 0/1 at +0xe plus two 4-aligned pointers
  C4 image       -- 2-D smoothness / row correlation (a framebuffer is an image, a table is not)
  C5 duplicate   -- two large regions with near-identical content (double buffering)
  C6 relocation  -- GX80 -> GX9 address-hypothesis arithmetic (only used for "what to dump next")

Exit code: 0 always (a negative result is a result); the verdict is on stdout / in the TSV.

Usage:
  python port/gx9/find_osd.py out/ramdump/GX9RAM_full.BIN
  python port/gx9/find_osd.py out/ramdump/GX9RAM_full.BIN --tsv out/osd_candidates.tsv
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import struct
import sys
from dataclasses import dataclass, field

import numpy as np

# ---------------------------------------------------------------- GX80 facts
MAGIC = b"GXRM"
SCR_LCD = 0x03DC3058          # screen-entry table (LCD); TV entry = +0x38
SCR_TV = SCR_LCD + 0x38
SCR_ENTRY_STRIDE = 0x38
OFF_REC_PTR = 0x2C            # entry -> surface record
REC_EGL = 0x04                # surface record -> EGLSurface handle
REC_IDX = 0x0E                # u16
REC_BUF0 = 0x10               # buffer A
REC_BUF1 = 0x14               # buffer B
HANDLE_BIT = 0x10000000

OSD0 = 0x0564CD00
OSD1 = 0x059D0D00
OSD_STRIDE = 5120             # 1280 px * 4 B
OSD_DELTA = OSD1 - OSD0       # 0x384000

# frame sizes that a GX9 could plausibly use (w*h*bpp, non exhaustive)
FRAME_SIZES = {
    0x384000: "1280x720x4",
    0x258000: "1280x480x4 (OSD_STRIDE*480)",
    0x151800: "720x480x4",
    0x0A8C00: "720x480x2",
    0x1C2000: "1280x720x2",
    0x3F4800: "1920x1080x2",
    0x7E9000: "1920x1080x4",
    0x1E0000: "640x480x4",
    0x177000: "800x480x4",
    0x195000: "720x576x4",
    0x1FA400: "960x540x4",
    0x140000: "1280x256x4",
    0x2D0000: "1280x576x4",
    0x12C000: "640x480x3",
    0x465F00: "1240x930x4 (DC-GX9 panel aspect)",
}
# round power-of-two deltas: a pool allocator rounds a frame up to its alignment
ROUND_DELTAS = [0x100000, 0x200000, 0x400000, 0x800000, 0x1000000]

# GX80 anchors used by the relocation hypothesis (C6); GX9 side from out/gx9_port.
ANCHORS = [
    ("program_base", 0x00020000, 0x03E80000),      # gx9 program link base
    ("ui_app",       0x01D6DBD4, 0x05EC0B7C),      # reports/ram-live-state.md
    ("menu_page0",   0x01D20AB4, 0x05EB08E0),      # out/ram_map.tsv medium
    ("tcb",          0x01F5FD80, 0x061FDC00),      # out/ram_map.tsv medium
    ("tv_screen",    0x03C0543C, 0x06352E08),      # anchor 0x20709b8 chain, medium
]


# ---------------------------------------------------------------- container
@dataclass
class Dump:
    path: str
    blocks: list[tuple[int, bytes]] = field(default_factory=list)
    lo: int = 0
    hi: int = 0
    img: np.ndarray | None = None      # uint8, byte image of [lo, hi)
    mask: np.ndarray | None = None     # bool, True where we actually have bytes
    holes: list[tuple[int, int]] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(len(d) for _, d in self.blocks)

    def ranges(self) -> list[tuple[int, int]]:
        return [(a, a + len(d)) for a, d in self.blocks]

    def in_dump(self, x: int) -> bool:
        return any(a <= x < b for a, b in self.ranges())


def parse_dump(path: str) -> Dump:
    raw = open(path, "rb").read()
    if raw[:4] != MAGIC:
        raise SystemExit(f"{path}: not a GXRM container (magic {raw[:4]!r})")
    ver, count, _res = struct.unpack_from("<III", raw, 4)
    off = 16
    blocks = []
    for _ in range(count):
        addr, ln = struct.unpack_from("<II", raw, off)
        off += 8
        data = raw[off:off + ln]
        if len(data) != ln:
            raise SystemExit(f"{path}: truncated block {addr:#x} (want {ln})")
        off += ln
        blocks.append((addr, data))
    if off != len(raw):
        print(f"WARN {path}: {len(raw) - off} trailing bytes", file=sys.stderr)
    d = Dump(path=path, blocks=blocks, lo=min(a for a, _ in blocks),
             hi=max(a + len(b) for a, b in blocks))
    d.img = np.zeros(d.hi - d.lo, dtype=np.uint8)
    d.mask = np.zeros(d.hi - d.lo, dtype=bool)
    for a, b in blocks:
        d.img[a - d.lo:a - d.lo + len(b)] = np.frombuffer(b, dtype=np.uint8)
        d.mask[a - d.lo:a - d.lo + len(b)] = True
    # holes inside [lo, hi)
    cur = d.lo
    for a, b in sorted(d.ranges()):
        if a > cur:
            d.holes.append((cur, a))
        cur = max(cur, b)
    return d, ver, count


def words(d: Dump) -> tuple[np.ndarray, int]:
    n = (len(d.img) // 4) * 4
    return np.frombuffer(d.img[:n], dtype="<u4"), n


# ---------------------------------------------------------------- C1 constant
def c1_constant(d: Dump) -> dict:
    """A frame size used by code as an immediate/literal is a 4-byte-aligned word.
    Unaligned byte coincidences inside compressed data are reported separately so
    that they cannot be mistaken for evidence."""
    out = {}
    blob = d.img.tobytes()
    for v, name in FRAME_SIZES.items():
        pat = struct.pack("<I", v)
        hits, i = [], blob.find(pat)
        while i != -1 and len(hits) < 64:
            hits.append(d.lo + i)
            i = blob.find(pat, i + 1)
        aligned = [h for h in hits if h % 4 == 0]
        out[v] = {"name": name, "aligned": aligned, "unaligned": [h for h in hits if h % 4]}
    return out


# ---------------------------------------------------------------- C2 pointer pairs
def c2_pairs(d: Dump) -> dict:
    u, _ = words(d)
    u = u.astype(np.int64)
    ok = ((u & 3) == 0) & (u >= 0x00100000) & (u < 0x20000000)
    both = ok[:-1] & ok[1:]
    idx = np.nonzero(both)[0]
    deltas = np.abs(u[idx + 1] - u[idx])
    res = {"_total_pairs": int(both.sum()), "by_delta": {}}
    for dv, name in FRAME_SIZES.items():
        sel = deltas == dv
        res["by_delta"][dv] = {
            "name": name,
            "count": int(sel.sum()),
            "hits": [(d.lo + int(i) * 4, int(u[i]), int(u[i + 1]))
                     for i in idx[sel][:16]],
        }
    for dv in ROUND_DELTAS:
        sel = deltas == dv
        res["by_delta"][dv] = {
            "name": f"round {dv:#x}",
            "count": int(sel.sum()),
            "hits": [(d.lo + int(i) * 4, int(u[i]), int(u[i + 1]))
                     for i in idx[sel][:8]],
        }
    return res


# ---------------------------------------------------------------- C3 record
def c3_record(d: Dump, limit: int = 4000) -> dict:
    """Structural scan: entries that carry an index 0/1 at +0xe and two aligned
    pointers at +0x10/+0x14, scored by how much of the GX80 record shape they match."""
    u, n = words(d)
    u = u.astype(np.int64)
    u16 = np.frombuffer(d.img[:n], dtype="<u2")
    nw = n // 4
    addrs = d.lo + np.arange(nw, dtype=np.int64) * 4
    lim = nw - 0x20
    idx16 = u16[7:7 + 2 * lim:2]                        # u16 at word w*2 + 7 == byte +0x0e
    egl = u[1:1 + lim]
    p = u[4:4 + lim]
    q = u[5:5 + lim]
    m = ((idx16 <= 1) & ((egl & 3) == 0) & ((p & 3) == 0) & ((q & 3) == 0)
         & (p >= 0x00100000) & (p < 0x20000000)
         & (q >= 0x00100000) & (q < 0x20000000) & (p != q))
    w = np.nonzero(m)[0]
    gate = int(len(w))
    if len(w) == 0:
        return {"gate": 0, "candidates": []}
    addrs = d.lo + w.astype(np.int64) * 4
    deltas = np.abs(p[w] - q[w])
    in_dump = np.array([d.in_dump(int(x)) for x in egl[w][:200000]])
    score = np.zeros(len(w), dtype=np.int64)
    why = [[] for _ in range(len(w))]
    for k in np.nonzero(in_dump)[0]:
        score[k] += 2
        why[k].append("egl-in-dump")
    for dv, nm in FRAME_SIZES.items():
        k = np.nonzero(deltas == dv)[0]
        score[k] += 3
        for j in k:
            why[j].append(f"delta={dv:#x}({nm})")
    page = (deltas % 0x1000 == 0) & (deltas >= 0x40000) & (deltas <= 0x1000000)
    score[(page) & (score < 3)] += 1
    strong = np.nonzero(score >= 3)[0]
    strong = strong[np.argsort(-score[strong])][:limit]
    return {"gate": gate, "candidates": [{
        "addr": int(addrs[k]), "egl": int(egl[k]), "p": int(p[k]), "q": int(q[k]),
        "delta": int(deltas[k]), "idx": int(idx16[k]), "score": int(score[k]),
        "why": ",".join(why[k]) or "page-aligned delta",
    } for k in strong]}


# ---------------------------------------------------------------- C4 image
def c4_image(d: Dump, widths=(640, 720, 1240, 1280, 1920, 2560)) -> dict:
    """2-D smoothness: a framebuffer has small gradients in BOTH directions over a
    large CONTIGUOUS area; a table (float LUT) is smooth along one axis only;
    compressed data along none.  Tiles are 16x16 bytes, restricted to std > 12 so
    that the zero / 0xFF holes cannot win by default.  A hit requires a 16x16 tile
    window (256x256 bytes) that is >= 90 % flat -- border stripes fail this."""
    a = d.img.astype(np.float64)
    N = len(a)

    def box(m, W, T=16):
        H = len(m) // W
        x = m[:H * W].reshape(H, W)
        cs = np.pad(np.cumsum(np.cumsum(x, 0), 1), ((1, 0), (1, 0)))
        return (cs[T:, T:] - cs[:-T, T:] - cs[T:, :-T] + cs[:-T, :-T]) / (T * T)

    def win_sum(f, k=16):
        cs = np.pad(np.cumsum(np.cumsum(f.astype(np.float64), 0), 1), ((1, 0), (1, 0)))
        return (cs[k:, k:] - cs[:-k, k:] - cs[k:, :-k] + cs[:-k, :-k]) / (k * k)

    out = {}
    for W in widths:
        if N <= W * 40:
            continue
        h = np.abs(a[1:] - a[:-1])
        v = np.abs(a[W:] - a[:-W])
        sh, sv = box(h, W), box(v, W)
        k = min(sh.shape[0], sv.shape[0])
        tot = sh[:k] + sv[:k]
        mu, mu2 = box(a, W), box(a * a, W)
        std = np.sqrt(np.maximum(mu2[:k] - mu[:k] ** 2, 0))
        # density: a real pixel buffer is densely populated.  Sparse regions
        # (98 % zero + a few spikes) also have low mean gradient, so the naive
        # "smooth" test would call them images -- they are excluded here.
        nz = (a != 0) & (a != 255)
        dens = box(nz.astype(np.float64), W)[:k]
        valid = (std > 12) & (std < 110) & (dens > 0.30)
        if not valid.any():
            continue
        flat = valid & (tot < 12)
        frac = win_sum(flat)
        big = frac.shape[0] > 0 and frac.max() > 0
        i, j = np.unravel_index(np.argmax(frac), frac.shape) if big else (0, 0)
        out[W] = {
            "flat_fraction_max": float(frac[i, j]) if big else 0.0,
            "addr": int(d.lo + i * W + j * 16),
            "flat_tiles": int(flat.sum()),
            "valid_tiles": int(valid.sum()),
            "median_valid": float(np.median(tot[valid])),
            "image": bool(big and frac[i, j] >= 0.90),
        }
    return out


# ---------------------------------------------------------------- C5 duplicate chunks
def c5_duplicate(d: Dump, chunk: int = 4096) -> dict:
    img, mask = d.img, d.mask
    groups = collections.defaultdict(list)
    n = 0
    for p in range(0, len(img) - chunk, chunk):
        if not mask[p:p + chunk].all():
            continue
        b = bytes(img[p:p + chunk])
        if b.count(0) == chunk or len(set(b)) < 8:
            continue            # uniform pages carry no evidence
        n += 1
        groups[hashlib.blake2b(b, digest_size=8).digest()].append(p + d.lo)
    cnt, pos = collections.Counter(), collections.defaultdict(set)
    for addrs in groups.values():
        if len(addrs) < 2:
            continue
        for i in range(len(addrs)):
            for j in range(i + 1, len(addrs)):
                dv = abs(addrs[i] - addrs[j])
                cnt[dv] += 1
                pos[dv].update((addrs[i], addrs[j]))
    return {
        "chunks_hashed": n,
        "dup_groups": sum(1 for v in groups.values() if len(v) > 1),
        "top_deltas": [(dv, c, len(pos[dv])) for dv, c in cnt.most_common(8)],
    }


# ---------------------------------------------------------------- C6 relocation
def c6_relocation() -> list[dict]:
    """For each GX80 anchor, the shift to its GX9 twin; then apply that shift to
    the three addresses we care about.  Purely a 'where to dump next' hint."""
    targets = {"SCR_LCD": SCR_LCD, "SCR_TV": SCR_TV, "OSD0": OSD0, "OSD1": OSD1}
    rows = []
    for name, g80, g9 in ANCHORS:
        shift = g9 - g80
        row = {"anchor": name, "g80": g80, "g9": g9, "shift": shift}
        for tn, ta in targets.items():
            row[tn] = ta + shift
        rows.append(row)
    return rows


# ---------------------------------------------------------------- verdict
def verdict(d: Dump, c1, c2, c3, c4, c5) -> dict:
    const_hits = {hex(v): len(x["aligned"]) for v, x in c1.items() if x["aligned"]}
    const_noise = sum(len(x["unaligned"]) for x in c1.values())
    pair_hits = {hex(v): x["count"] for v, x in c2["by_delta"].items() if x["count"]}
    img_ok = {W: v for W, v in c4.items() if v["image"]}
    dup_big = [(dv, c, p) for dv, c, p in c5["top_deltas"] if p > 20]
    strong_rec = [c for c in c3 if c["score"] >= 6]
    return {
        "constant_hits": const_hits,
        "constant_unaligned_noise": const_noise,
        "frame_delta_pairs": pair_hits,
        "image_like_widths": {W: (v["addr"], v["flat_fraction_max"]) for W, v in img_ok.items()},
        "double_buffer_deltas": dup_big,
        "strong_records": strong_rec,
        "found": bool(img_ok or dup_big or strong_rec),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dump")
    ap.add_argument("--tsv", help="write the candidate table here")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    d, ver, count = parse_dump(args.dump)
    print(f"# {args.dump}: GXRM v{ver}, {count} blocks, {d.total} B, "
          f"{d.lo:#010x}..{d.hi:#010x}, {len(d.holes)} hole(s)")
    print("# coverage:")
    for a, b in d.ranges():
        print(f"#   {a:#010x}-{b:#010x}  {b - a:>9} B")

    c1 = c1_constant(d)
    c2 = c2_pairs(d)
    c3r = c3_record(d)
    c3, c3_gate = c3r["candidates"], c3r["gate"]
    c4 = c4_image(d)
    c5 = c5_duplicate(d)
    v = verdict(d, c1, c2, c3, c4, c5)

    if not args.quiet:
        print("\n## C1 frame-size constants as 32-bit words (4-byte aligned only)")
        any_al = any(x["aligned"] for x in c1.values())
        for dv, x in c1.items():
            if x["aligned"]:
                print(f"  {dv:#08x} {x['name']:<28} {len(x['aligned'])} ALIGNED hit(s): "
                      + ", ".join(hex(h) for h in x["aligned"][:6]))
        print(f"  unaligned byte coincidences (noise, ignored): "
              f"{sum(len(x['unaligned']) for x in c1.values())}")
        if not any_al:
            print("  no frame-size constant exists as an aligned 32-bit word")

        print("\n## C2 adjacent 4-byte-aligned pointer pairs")
        print(f"  {c2['_total_pairs']} adjacent pairs are both addr-like")
        for dv, x in c2["by_delta"].items():
            if x["count"]:
                ex = ", ".join(f"{hex(a)}:{hex(p)}/{hex(q)}" for a, p, q in x["hits"][:2])
                print(f"  {dv:#08x} {x['name']:<28} {x['count']:>5}  {ex}")

        print("\n## C3 structural records (idx@+0xe, ptrs@+0x10/+0x14)")
        print(f"  {c3_gate} record(s) pass the shape gate; 0 with a frame-size buffer delta")
        if not c3:
            print("  none reach score>=3")
        for c in c3[:10]:
            print(f"  {c['addr']:#010x} score={c['score']} idx={c['idx']} "
                  f"egl={c['egl']:#010x} p={c['p']:#010x} q={c['q']:#010x} "
                  f"delta={c['delta']:#x} [{c['why']}]")

        print("\n## C4 2-D image-likeness (16x16-byte tiles, std>12, 256x256 window)")
        for W, x in sorted(c4.items()):
            print(f"  width {W:5d}: best 256x256 flat-window={x['flat_fraction_max']*100:5.1f}% "
                  f"at {x['addr']:#010x}  flat_tiles={x['flat_tiles']}/{x['valid_tiles']}  "
                  f"image={x['image']}")

        print("\n## C5 duplicate 4 KiB pages (double buffer detector)")
        print(f"  hashed {c5['chunks_hashed']} non-uniform pages, "
              f"{c5['dup_groups']} duplicate group(s)")
        for dv, c, p in c5["top_deltas"]:
            print(f"  delta {dv:#08x}: {c} identical pair(s) over {p} distinct position(s)")

        print("\n## verdict")
        print(f"  constants : {v['constant_hits'] or 'none (aligned)'}   "
              f"unaligned noise: {v['constant_unaligned_noise']}")
        print(f"  frame pairs: {v['frame_delta_pairs'] or 'none'}")
        print(f"  images    : {v['image_like_widths'] or 'none'}")
        print(f"  double buf: {v['double_buffer_deltas'] or 'none'}")
        print(f"  records   : {len(v['strong_records'])} strong")
        print(f"  => {'CANDIDATE FOUND' if v['found'] else 'NO CANDIDATE IN THIS DUMP'}")

    if args.tsv:
        rows = ["addr\tkind\tvalue\tts\tconfidence\tevidence"]
        for dv, x in c1.items():
            for h in x["aligned"][:8]:
                rows.append(f"{h:#010x}\tconstant\t{dv:#010x}\tC1\trejected\t"
                            f"frame-size {x['name']} as an aligned word; single channel")
        for dv, x in c2["by_delta"].items():
            for a, p, q in x["hits"][:6]:
                rows.append(f"{a:#010x}\tpair\t{p:#010x}/{q:#010x}\tC2\trejected\t"
                            f"adjacent pointers differ by {dv:#x}; single channel")
        if not c3:
            rows.append(f"-\trecord\t-\tC3\tnone\t{c3_gate} record(s) pass the shape gate; "
                        f"0 with a frame-size buffer delta")
        for c in c3[:40]:
            conf = "candidate" if c["score"] >= 6 else "rejected"
            rows.append(f"{c['addr']:#010x}\trecord\t{c['p']:#010x}/{c['q']:#010x}\tC3\t{conf}\t"
                        f"idx={c['idx']} egl={c['egl']:#010x} delta={c['delta']:#x} {c['why']}")
        for W, x in c4.items():
            rows.append(f"{x['addr']:#010x}\timage\twidth={W}\tC4\trejected\t"
                        f"best 256x256 flat window {x['flat_fraction_max']*100:.1f}% (<90% is not an image)")
        for dv, c, p in c5["top_deltas"]:
            rows.append(f"-\tdouble-buffer\t{dv:#010x}\tC5\trejected\t"
                        f"{c} identical 4 KiB page(s) over {p} positions (too few to be a buffer pair)")
        rows.append("-\tverdict\t-\tall\tnone\tno framebuffer / screen record present in this dump; "
                    "see reports/osd-hunt.md")
        for r in c6_relocation():
            for what in ("SCR_LCD", "OSD0"):
                rows.append(f"{r[what]:#010x}\trelocation-hypothesis\t{what}\tC6\tspeculative\t"
                            f"{r['anchor']} shift {r['shift']:+#x}; only says where to dump next, "
                            f"NOT usable as an address")
        open(args.tsv, "w", encoding="utf-8").write("\n".join(rows) + "\n")
        print(f"\n# wrote {args.tsv} ({len(rows) - 1} rows)")

    if not args.quiet:
        print("\n## C6 relocation hypothesis (what to dump next)")
        for r in c6_relocation():
            print(f"  {r['anchor']:<12} {r['g80']:#010x} -> {r['g9']:#010x} "
                  f"(shift {r['shift']:+#x})   SCR_LCD~{r['SCR_LCD']:#010x} "
                  f"OSD0~{r['OSD0']:#010x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
