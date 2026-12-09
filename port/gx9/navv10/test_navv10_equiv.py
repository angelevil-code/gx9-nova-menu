#!/usr/bin/env python3
"""test_navv10_equiv.py -- REAL=0 is navv9, byte for byte.

navv10's only product change is the camera page, and it is behind one CFG key (REAL=, default 1).
This suite proves the fallback is real: the same card CFG with REAL=0 on both binaries, the same
injected keys, and then a comparison of everything a camera or a reader can observe.

  E1  the frozen framebuffer (0x800000 B) is byte-identical after boot;
  E2  the 0x400-byte display shadow block of both outputs is byte-identical;
  E3  every log field navv9 writes has the same value, no field is added and none is missing --
      except `gxld` (each image's own size word), `seal` (its own trailer verdict) and `cfg` one
      more recognised key, because navv10 understands REAL= and navv9 ignores it.  Everything else
      must match, including page=/pages=/rows=/tw= (so the model and the drawn text are navv9's);
  E4  the two patched firmware words (the swap funnel, the MUTEKEY=2 site) are identical;
  E5  a 16-exchange key sequence produces the same frame hash after EVERY exchange, and the same
      final sel= / edits= / pagesw= / keys=;
  E6  the camera page really is absent: the log has no `real=` line, no p0rd/p0wr/p0l1 line, and
      a:\\NAVW10.LOG is not created;
  E7  the payload never even LOOKS at the camera: with REAL=0 no dispatcher call is made and not one
      CPU store lands in the mirror window.

usage: python port/gx9/navv10/test_navv10_equiv.py --bin out/navv10.bin --navv9 out/GX9LDR_NAVV9.BIN
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv10_harness as NH                        # noqa: E402
import test_novanav_keys as T                      # noqa: E402

H = NH.H
ck = T.ck

FRAME_MAP = (0x09A00000, 0x00800000)
BLOCK = 0x05EE5DE4            # the display shadow block navv4's OSDOFF reads
BLOCK_SZ = 0x400
MUTE1 = 0x041B4EE4
FUNNEL = 0x0480A442
# each image's own facts, and the one field navv10 legitimately counts differently
IMAGE_FIELDS = {"gxld", "seal"}
CFG_FIELD = "cfg"


def fields_of(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        for tok in line.split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                if k and (k[0].isalpha() or k[0] == "_"):
                    out.setdefault(k, []).append(v)
    return out


def boot(payload, cfg):
    m = NH.P0Machine(payload, cfg)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv10.bin"))
    ap.add_argument("--navv9", default=str(ROOT / "out" / "GX9LDR_NAVV9.BIN"))
    args = ap.parse_args()
    p10 = Path(args.bin).read_bytes()
    p9 = Path(args.navv9).read_bytes()
    ck(len(p10) > len(p9), "navv10 is the larger image (%d B vs navv9's %d B)" % (len(p10), len(p9)))

    # the card's CFG, with REAL=0.  navv9 does not know the key (it ignores unknown keys) -- that is
    # exactly the one difference E3 allows for.
    cfg = T.keyed_cfg(FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=0, SEL=0, REAL=0,
                      KEY_PREV=0x40, KEY_NEXT=0x20)
    m10 = boot(p10, cfg)
    m9 = boot(p9, cfg)
    ck(m10.error is None and m9.error is None, "both images booted", "%s/%s" % (m10.error, m9.error))

    print("E1/E2 the camera-visible state after one boot")
    ck(m10.rd(*FRAME_MAP) == m9.rd(*FRAME_MAP), "the frozen framebuffer is byte-identical",
       "0x800000 B")
    ck(m10.rd(BLOCK, BLOCK_SZ) == m9.rd(BLOCK, BLOCK_SZ),
       "the 0x400-byte display shadow block is byte-identical")

    print("E3 the log")
    f10, f9 = fields_of(m10.logtext()), fields_of(m9.logtext())
    diff = [(k, f9[k], f10.get(k)) for k in f9 if k not in IMAGE_FIELDS and k != CFG_FIELD
            and f10.get(k) != f9[k]]
    ck(not diff, "every navv9 log field has the same value in navv10 (except gxld/seal/cfg)",
       str(diff[:4]))
    added = sorted(set(f10) - set(f9))
    missing = sorted(set(f9) - set(f10))
    ck(not added, "navv10 adds NO log field in REAL=0", str(added))
    ck(not missing, "navv10 drops no navv9 log field", str(missing))
    ck(f10["gxld"] != f9["gxld"], "gxld= is each image's own size word (the one allowed difference)",
       "%s vs %s" % (f9["gxld"], f10["gxld"]))
    ck(int(f10["cfg"][0]) == int(f9["cfg"][0]) + 1,
       "cfg= is exactly one higher (navv10 understands REAL=, navv9 ignores it)",
       "%s vs %s" % (f9["cfg"], f10["cfg"]))
    ck(f10.get("pages") == f9.get("pages") == ["9"], "the model still has 9 pages", str(f10.get("pages")))
    ck(f10.get("ui") == f9.get("ui") == ["Interface"], "the page up is navv9's page 0",
       str(f10.get("ui")))
    ck(f10.get("rows") == f9.get("rows") == ["4"], "it still has 4 rows", str(f10.get("rows")))
    ck(f10.get("tw") == f9.get("tw"), "the text-width oracle aggregate is identical",
       "%s vs %s" % (f9.get("tw"), f10.get("tw")))

    print("E4 the patched firmware")
    ck(m10.u32(FUNNEL) == m9.u32(FUNNEL) != 0xB5704A40,
       "the swap funnel holds the identical B.W on both", hex(m10.u32(FUNNEL)))
    ck(m10.u32(MUTE1) == m9.u32(MUTE1), "the key-publisher word is identical on both",
       hex(m10.u32(MUTE1)))

    print("E5 a 16-exchange key sequence")
    # down, down, SET (enter EDIT), down (value step), SET (confirm, back to NAV), up, BACK (release).
    # Every step is a press edge followed by its release edge: the payload decodes edges, not levels.
    seq = [0, T.M_DOWN, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_UP, 0,
           T.M_BACK, 0]
    trace10, trace9, same = [], [], True
    for w in seq:
        for m in (m10, m9):
            T.write_key(m, w)
            m.wrapper()
        if m10.error or m9.error:
            same = False
            break
        a, b = m10.rd(*FRAME_MAP), m9.rd(*FRAME_MAP)
        trace10.append(zlib.crc32(a))
        trace9.append(zlib.crc32(b))
        if a != b:
            same = False
    ck(not (m10.error or m9.error), "the sequence ran on both", "%s/%s" % (m10.error, m9.error))
    ck(same, "the frame matched after EVERY exchange")
    ck(trace10 == trace9, "the per-exchange frame hash trace is identical", str(len(trace10)))
    f10, f9 = fields_of(m10.logtext()), fields_of(m9.logtext())
    for key in ("sel", "edits", "keys", "redraws", "navbands", "modebands", "hintbands", "toasts",
                "mode", "val", "pagesw", "scrolls", "page", "fullpage", "fullval"):
        ck(f10.get(key) == f9.get(key), "final %s= is identical" % key,
           "%s vs %s" % (f9.get(key), f10.get(key)))
    ck(m10.u32(FUNNEL) == m9.u32(FUNNEL) == 0xB5704A40, "the funnel is restored on both")

    print("E6 the camera page is absent, and so is its log")
    log = m10.logtext()
    ck("real=" not in log, "no real= line in the log")
    ck("p0rd" not in log and "p0wr" not in log and "p0l1" not in log,
       "no p0rd/p0wr/p0l1 line in the log")
    ck("Camera" not in log, "the camera page is not in the model (no ui=Camera)")
    ck(b"a:\\NAVW10.LOG" not in m10.files, "a:\\NAVW10.LOG was not created")
    ck(sorted(m10.files) == sorted(m9.files),
       "both flights wrote exactly the same files", str(sorted(m10.files)))

    print("E7 with REAL=0 the payload never touches the camera")
    m = boot(p10, cfg)
    T.write_key(m, T.M_SET)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    T.write_key(m, T.M_DOWN)
    m.wrapper()
    ck(not m.disp, "no dispatcher call at all", str(m.disp))
    ck(not m.l1 and not m.l2, "no level-1 and no level-2 call", "%d/%d" % (m.l1, m.l2))
    ck(not m.writes, "not one CPU store inside the mirror window", str(m.writes[:4]))

    print()
    print(f"{H.CHECKS} checks, {H.FAILS} failed")
    if H.FAILS:
        print("FAIL")
        return 1
    print("PASS -- REAL=0 is navv9: same pixels, same log (except gxld/seal/cfg), same patches, "
          "and not a single camera access")
    return 0


if __name__ == "__main__":
    sys.exit(main())
