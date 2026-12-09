#!/usr/bin/env python3
"""test_navv11_equiv.py -- REAL=0 is navv10, byte for byte.

navv11's whole surface is behind one CFG key (REAL=, default 1): with REAL=0 the page model is
navv9's 9 pages, page 9/10/11/12 do not exist, every navv11 entry point is inert, and no navv11 log
field is printed.  This suite boots navv11 and navv10 with the SAME card CFG and the SAME injected
keys, and compares everything a camera or a reader can observe:

  E1  the frozen framebuffer (0x800000 B) is byte-identical after boot;
  E2  the 0x400-byte display shadow block is byte-identical;
  E3  every log field navv10 writes has the same value, no field added and none missing.  Only
      `gxld` (each image's own size word) and `seal` (its own trailer verdict) may differ;
  E4  the two patched firmware words (swap funnel, MUTEKEY=2 site) are identical;
  E5  a 16-exchange key sequence produces the same frame hash after EVERY exchange, and the same
      final sel= / edits= / pagesw= / keys= / mode= / val=;
  E6  the camera pages really are absent: no `real=`, no p9/p23 line, no ui=Camera*, and
      a:\\NAVW11.LOG is not created -- the file set is navv10's;
  E7  with REAL=0 the payload makes no dispatcher call and not one CPU store inside the mirror
      window, even when the operator presses SET on what used to be the camera page.

usage: python port/gx9/navv11/test_navv11_equiv.py --bin out/navv11.bin --navv10 out/GX9LDR_NAVV10.BIN
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv11_harness as NH                        # noqa: E402
import test_novanav_keys as T                      # noqa: E402

H = NH.H
ck = T.ck

FRAME_MAP = (0x09A00000, 0x00800000)
BLOCK = 0x05EE5DE4            # the display shadow block navv4's OSDOFF reads
BLOCK_SZ = 0x400
MUTE1 = 0x041B4EE4
FUNNEL = 0x0480A442
# each image's own facts; every other field (including cfg=) must be identical
IMAGE_FIELDS = {"gxld", "seal"}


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
    m = NH.P11Machine(payload, cfg)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv11.bin"))
    ap.add_argument("--navv10", default=str(ROOT / "out" / "GX9LDR_NAVV10.BIN"))
    args = ap.parse_args()
    p11 = Path(args.bin).read_bytes()
    n10 = Path(args.navv10).read_bytes()
    # navv10 may be the SEALED artefact: strip its 40-byte GX9S trailer for the raw comparison
    p10 = n10[:int.from_bytes(n10[4:8], "little")] if n10[:4] == b"GXLD" else n10
    ck(len(p11) > len(p10), "navv11 is the larger image (%d B vs navv10's %d B)"
       % (len(p11), len(p10)))
    ck(p11[:4] == b"GXLD" and p10[:4] == b"GXLD", "both payloads start with GXLD")

    # the card's CFG, with REAL=0.  No navv11-only key is present, so cfg= must be identical too.
    cfg = T.keyed_cfg(FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=0, SEL=0, REAL=0,
                      KEY_PREV=0x40, KEY_NEXT=0x20)
    m11 = boot(p11, cfg)
    m10 = boot(p10, cfg)
    ck(m11.error is None and m10.error is None, "both images booted",
       "%s/%s" % (m11.error, m10.error))

    print("E1/E2 the camera-visible state after one boot")
    ck(m11.rd(*FRAME_MAP) == m10.rd(*FRAME_MAP), "the frozen framebuffer is byte-identical",
       "0x800000 B")
    ck(m11.rd(BLOCK, BLOCK_SZ) == m10.rd(BLOCK, BLOCK_SZ),
       "the 0x400-byte display shadow block is byte-identical")

    print("E3 the log")
    f11, f10 = fields_of(m11.logtext()), fields_of(m10.logtext())
    diff = [(k, f10[k], f11.get(k)) for k in f10 if k not in IMAGE_FIELDS
            and f11.get(k) != f10[k]]
    ck(not diff, "every navv10 log field has the same value in navv11 (except gxld/seal)",
       str(diff[:4]))
    added = sorted(set(f11) - set(f10))
    missing = sorted(set(f10) - set(f11))
    ck(not added, "navv11 adds NO log field in REAL=0", str(added))
    ck(not missing, "navv11 drops no navv10 log field", str(missing))
    ck(f11["gxld"] != f10["gxld"], "gxld= is each image's own size word (the one allowed difference)",
       "%s vs %s" % (f10["gxld"], f11["gxld"]))
    ck(f11.get("cfg") == f10.get("cfg"), "cfg= is identical (the CFG has no navv11-only key)",
       "%s vs %s" % (f10.get("cfg"), f11.get("cfg")))
    ck(f11.get("pages") == f10.get("pages") == ["9"], "the model still has 9 pages",
       str(f11.get("pages")))
    ck(f11.get("ui") == f10.get("ui") == ["Interface"], "the page up is navv9's page 0",
       str(f11.get("ui")))
    ck(f11.get("rows") == f10.get("rows") == ["4"], "it still has 4 rows", str(f11.get("rows")))
    ck(f11.get("tw") == f10.get("tw"), "the text-width oracle aggregate is identical",
       "%s vs %s" % (f10.get("tw"), f11.get("tw")))

    print("E4 the patched firmware")
    ck(m11.u32(FUNNEL) == m10.u32(FUNNEL) != 0xB5704A40,
       "the swap funnel holds the identical B.W on both", hex(m11.u32(FUNNEL)))
    ck(m11.u32(MUTE1) == m10.u32(MUTE1), "the key-publisher word is identical on both",
       hex(m11.u32(MUTE1)))

    print("E5 a 16-exchange key sequence")
    seq = [0, T.M_DOWN, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_UP, 0,
           T.M_BACK, 0]
    trace11, trace10, same = [], [], True
    for w in seq:
        for m in (m11, m10):
            T.write_key(m, w)
            m.wrapper()
        if m11.error or m10.error:
            same = False
            break
        a, b = m11.rd(*FRAME_MAP), m10.rd(*FRAME_MAP)
        trace11.append(zlib.crc32(a))
        trace10.append(zlib.crc32(b))
        if a != b:
            same = False
    ck(not (m11.error or m10.error), "the sequence ran on both", "%s/%s" % (m11.error, m10.error))
    ck(same, "the frame matched after EVERY exchange")
    ck(trace11 == trace10, "the per-exchange frame hash trace is identical", str(len(trace11)))
    f11, f10 = fields_of(m11.logtext()), fields_of(m10.logtext())
    for key in ("sel", "edits", "keys", "redraws", "navbands", "modebands", "hintbands", "toasts",
                "mode", "val", "pagesw", "scrolls", "page", "fullpage", "fullval"):
        ck(f11.get(key) == f10.get(key), "final %s= is identical" % key,
           "%s vs %s" % (f10.get(key), f11.get(key)))
    ck(m11.u32(FUNNEL) == m10.u32(FUNNEL) == 0xB5704A40, "the funnel is restored on both")

    print("E6 the camera pages are absent, and so is their log")
    log = m11.logtext()
    ck("real=" not in log, "no real= line in the log")
    ck("p0rd" not in log and "p0wr" not in log and "p0l1" not in log,
       "no p0rd/p0wr/p0l1 line in the log")
    ck("p9rd" not in log and "p9wr" not in log and "p9l1" not in log,
       "no p9rd/p9wr/p9l1 line in the log")
    ck("p23l1" not in log, "no p23l1 line in the log")
    ck("ui=Camera" not in log, "no camera page in the model at all")
    ck(b"a:\\NAVW11.LOG" not in m11.files, "a:\\NAVW11.LOG was not created")
    ck(b"a:\\NAVW10.LOG" not in m11.files, "a:\\NAVW10.LOG was not created either")
    ck(sorted(m11.files) == sorted(m10.files),
       "both flights wrote exactly the same files", str(sorted(m11.files)))

    print("E7 with REAL=0 the payload never touches the camera")
    m = boot(p11, cfg)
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
    print("PASS -- REAL=0 is navv10: same pixels, same log (except gxld/seal), same patches, "
          "and not a single camera access")
    return 0


if __name__ == "__main__":
    sys.exit(main())
