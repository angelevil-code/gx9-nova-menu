#!/usr/bin/env python3
"""navv10_shot.py -- how the camera page actually looks: the payload's own framebuffer, as PNG.

Runs the SAME machine as the suite (real payload, hardware RAM dump, mock dispatcher) and writes
the front buffer the camera would scan out, cropped to the 864x480 plane the panel shows.  Three
states:

  1-camera-page.png      the page as it opens (32 rows, row 0 selected, Aspect Ratio = 4:3)
  2-edit-row.png         SET on row 0 -- the yellow frame, the thick rail and the ">" cursor
  3-after-write.png      after DOWN + SET: the row shows 3:2 and the camera field holds 0x0200

usage: python port/gx9/navv10/navv10_shot.py [--bin ...] [--out ...]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv10_harness as NH                        # noqa: E402
import test_novanav_keys as T                      # noqa: E402

import numpy as np                                 # noqa: E402
from PIL import Image                              # noqa: E402

PLANE_W, PLANE_H, STRIDE = 864, 480, 5120


def shot(m, path: Path) -> None:
    """the front buffer the scan-out reads, cropped to the panel plane, BGRX -> PNG"""
    front = m.front()                                  # the surface record's front buffer
    fb = m.rd(front, STRIDE * PLANE_H)
    # gfx.c g_present writes (c << 8) | a with c = 0x00RRGGBB: the little-endian bytes of a pixel are
    # [A][B][G][R], so decode the u32 and re-lay it out as RGBA.
    w = np.frombuffer(fb, dtype="<u4").reshape(PLANE_H, STRIDE // 4)[:, :PLANE_W]
    rgba = np.stack([(w >> 24) & 255, (w >> 16) & 255, (w >> 8) & 255, w & 255], axis=-1)
    img = Image.fromarray(rgba.astype("uint8"), "RGBA")
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    print(f"  {path}  {PLANE_W}x{PLANE_H}  {path.stat().st_size:,} B")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv10.bin"))
    ap.add_argument("--out", default=str(ROOT / "out" / "navv10"))
    a = ap.parse_args()
    payload = Path(a.bin).read_bytes()
    out = Path(a.out)
    cfg = T.keyed_cfg(FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1, SEL=0)
    m = NH.boot(payload, cfg)
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    print("camera page (row 0 = Aspect Ratio, the dump's 0x0100 = 4:3)")
    shot(m, out / "1-camera-page.png")
    NH.seq(m, [T.M_SET])
    print("EDIT: SET on row 0")
    shot(m, out / "2-edit-row.png")
    NH.seq(m, [T.M_DOWN, T.M_SET])
    print("after DOWN + SET: the field is 0x%04X, the log says ok=1" % NH.read_field(m, 0))
    shot(m, out / "3-after-write.png")
    log = m.logtext()
    print("\n".join(l for l in log.splitlines() if l.startswith("p0")))
    NH.seq(m, [T.M_BACK])
    return 0


if __name__ == "__main__":
    sys.exit(main())
