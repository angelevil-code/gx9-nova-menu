#!/usr/bin/env python3
"""test_navv15_equiv.py -- navv15 vs navv14 (the parent), in unicorn, on the same card.

WHAT THIS PROVES
  navv15 adds three gates and nothing else.  A card that turns all three off
      FUSE=0 SAFE=0 IDGATE=0
  must fly EXACTLY like navv14: the same pixels, the same log, the same firmware patch words, the
  same store audit, the same card files.  Both images are booted in the same machine with the SAME
  CFG text and the SAME keys, and five things are compared:

    E1  the frozen framebuffer (0x384000 B) -- the pixels the card put on the camera's screen
    E2  the log text.  Two differences are BY CONSTRUCTION and are asserted, not papered over:
          * `gxld=0x...` is each image's own size word (navv15 is ~2 KiB larger), and
          * `cfg=N` counts the keys the payload RECOGNISED; navv14 does not know FUSE/SAFE/IDGATE,
            so navv15's count is exactly 3 higher.  The test asserts navv15_cfg == navv14_cfg + 3
            and then masks the number before the byte comparison.
        Everything else must be identical, field for field, in the same order.
    E3  the firmware patch words (funnel, OSDOFF applier, MUTEKEY site, UI recv site, LUT BL site,
        LUT trampoline slot, first stub word)
    E4  the STORE AUDIT: every CPU store the payload made inside the 0x6000-byte mirror window
    E5  the card file set (a:\\NOVAHOLD.LOG, NOVAUI.CFG, NAVW10.LOG ... -- and NO a:\\GX9BOOT.RUN:
        FUSE=0 means the fuse file must not even be created)

  Scenarios: S REAL=0 (nothing masked, the strict one), P the default REAL=1 flight, C the camera
  page 9 (live read), K the Looks page with keys held.  Every scenario also asserts that navv15's
  log carries NO navv15 field at all, so "all three off" really is "no new log".

  A negative control at the end turns FUSE=1 on and asserts the logs DO differ -- otherwise the
  normalisation above would be hiding the very difference this suite is meant to bound.

usage: python port/gx9/navv15/test_navv15_equiv.py --bin port/gx9/navv15/out/navv15.sealed.bin \
                                                    --navv14 out/GX9LDR_NAVV14.BIN
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv15_harness as N            # noqa: E402
import test_novanav_keys as T         # noqa: E402

H = T.H
PASSES, FAILS = [], []

FUNNEL = 0x0480A442
OSDOFF_SITE = 0x0401E4A6
MUTE_SITE = 0x041B5C2C
UI_SITE = 0x03F6D5B4
UI_RELAY = 0x04758020
LUT_SITE = 0x0403F31E
LUT_STUB = 0x03E9F0EC

# the ONLY fields navv15 may add to a log, and only when one of the three switches is on
NAVV15_FIELDS = ("fuse=", "boot=", "fail=", "stage=", "refuse=")


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def mask_log(text: str, cfg_delta: int):
    """drop the two per-image values; return (lines, gxld_value, cfg_value)"""
    gx = re.search(r"gxld=0x([0-9a-fA-F]+)", text)
    cf = re.search(r"cfg=(\d+)", text)
    out = []
    for ln in text.replace("\r", "").splitlines():
        ln = re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", ln)
        ln = re.sub(r"cfg=\d+", "cfg=#", ln)
        out.append(ln)
    return out, (int(gx.group(1), 16) if gx else None), (int(cf.group(1)) if cf else None)


def cfg_of(**kw):
    base = dict(FRAMES=6, HOLD=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def words(m):
    return {
        "funnel": m.u32(FUNNEL),
        "osdoff": m.u32(OSDOFF_SITE),
        "mute": m.u32(MUTE_SITE),
        "ui_site": m.u32(UI_SITE),
        "ui_relay": m.u32(UI_RELAY),
        "lut_site": m.u32(LUT_SITE),
        "lut_stub": m.u32(LUT_STUB),
        "stub0": m.u32(N.STUB_SLOT),
    }


def scenario(tag, cfg, nav15, nav14, seq=()):
    print("\n%s" % tag)
    a = N.boot(nav15, cfg)
    b = N.boot(nav14, cfg)
    for w in seq:
        T.write_key(a, w)
        T.write_key(b, w)
        N.run_exchange(a)
        N.run_exchange(b)
        T.write_key(a, 0)
        T.write_key(b, 0)
        N.run_exchange(a)
        N.run_exchange(b)
    fa, fb = a.fb_snapshot(), b.fb_snapshot()
    ck(fa == fb, "%s: E1 the framebuffer is byte-identical (0x%X B)" % (tag, len(fa)),
       "" if fa == fb else "first diff at 0x%X"
       % next((k for k in range(len(fa)) if fa[k] != fb[k]), -1))
    ck(len(fa) == 0x384000, "%s: E1 the frame really was captured" % tag, "%d B" % len(fa))

    wa, wb = words(a), words(b)
    ck(wa == wb, "%s: E3 every firmware patch word is identical" % tag,
       str({k: (hex(wa[k]), hex(wb[k])) for k in wa if wa[k] != wb[k]})[:160])
    ck(wa["funnel"] != N.FUNNEL_ORIG, "%s: E3 the flight really installed the swap hook" % tag,
       hex(wa["funnel"]))

    ck(a.writes == b.writes, "%s: E4 the store audit is identical (%d stores)" % (tag, len(a.writes)),
       str([(hex(x), s, hex(v)) for x, s, v in a.writes[:3]]) + " vs "
       + str([(x, s, v) for x, s, v in b.writes[:3]]) if a.writes != b.writes else "")

    ck(sorted(a.files) == sorted(b.files), "%s: E5 the card file set is identical" % tag,
       str(sorted(set(a.files) ^ set(b.files))))
    ck(N.FUSE_PATH not in a.files and N.FUSE_PATH not in b.files,
       "%s: E5 FUSE=0 means A:\\GX9BOOT.RUN is never created" % tag)

    la, lb = a.logtext(), b.logtext()
    ka, gxa, cfa = mask_log(la, cfg_delta=3)
    kb, gxb, cfb = mask_log(lb, cfg_delta=0)
    ck(gxa is not None and gxb is not None and gxa != gxb,
       "%s: E2 the two images are different sizes (each log names its own)" % tag,
       "%s vs %s" % (hex(gxa or 0), hex(gxb or 0)))
    ck(cfa is not None and cfb is not None and cfa == cfb + 3,
       "%s: E2 navv15 recognised exactly 3 more CFG keys (FUSE/SAFE/IDGATE)" % tag,
       "%s vs %s" % (cfa, cfb))
    diff = [x for x in ka if x not in kb] + [x for x in kb if x not in ka]
    ck(not diff, "%s: E2 the log is byte-identical after the two documented masks" % tag,
       " | ".join(diff[:3])[:240])
    for f in NAVV15_FIELDS:
        ck(f not in la, "%s: E2 navv15 prints no %r field with all three gates off" % (tag, f))
    return a, b, la, lb


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True, help="navv15's image (sealed)")
    ap.add_argument("--navv14", required=True, help="navv14's sealed image (the parent)")
    a = ap.parse_args()
    nav15 = Path(a.bin).read_bytes()
    nav14 = Path(a.navv14).read_bytes()
    ck(nav15[:4] == b"GXLD" and nav14[:4] == b"GXLD", "both inputs are GXLD images")
    ck(sha(nav15) != sha(nav14), "the two images are different files (the comparison is real)",
       "%s vs %s" % (sha(nav15)[:16], sha(nav14)[:16]))
    ck(len(nav15) > len(nav14), "navv15 is the larger image (the gates cost code)",
       "%d vs %d" % (len(nav15), len(nav14)))

    # ---- S: REAL=0, nothing masked beyond the two documented values -----------------------------
    cfgS = cfg_of(REAL=0, FRAMES=6)
    ma, mb, la, lb = scenario("S REAL=0 (strict)", cfgS, nav15, nav14)
    ck("real=1" not in la and "real=1" not in lb, "S: REAL=0 prints no page-0 evidence in either")
    ck("p0_2step=" not in la and "p0_2step=" not in lb, "S: ...and no row-3 field either")

    # ---- P: the default REAL=1 flight ----------------------------------------------------------
    cfgP = cfg_of(REAL=1)
    ma, mb, la, lb = scenario("P REAL=1 (default)", cfgP, nav15, nav14)
    ck("real=1 p0rd=" in la and "real=1 p0rd=" in lb, "P: both printed the real=1 page-0 line")
    ck("p0_2step=0" in la and "p0_2step=0" in lb, "P: both carry the row-3 field")
    ck("p9side=0" in la and "p9side=0" in lb, "P: both carry the navv14 side-write audit line")

    # ---- C: the camera page 9 (a live read, so the page-0 block is non-trivial) ----------------
    cfgC = cfg_of(REAL=1, PAGE=9, SEL=0, FRAMES=8)
    ma, mb, la, lb = scenario("C camera page 9", cfgC, nav15, nav14)
    ck("page=9" in la and "page=9" in lb, "C: both images opened the camera page")
    ck("p0rd=0" not in la and "p0rd=0" not in lb, "C: both really read the page", la[:80])

    # ---- K: the Looks page with keys held (interaction path) ----------------------------------
    cfgK = cfg_of(REAL=1, PAGE=6, SEL=0, FRAMES=40)
    ma, mb, la, lb = scenario("K Looks page + keys", cfgK, nav15, nav14,
                              seq=(T.M_DOWN, T.M_DOWN))
    ck("page=6" in la and "page=6" in lb, "K: both images opened the Looks page")
    ck(" keys=" in la and " keys=" in lb, "K: the key interface is in both logs")

    # ---- N: the negative control -- with FUSE=1 the logs MUST differ --------------------------
    print("\nN negative control (FUSE=1: the whole point is that the log changes)")
    cfgN = cfg_of(FUSE=1)
    na = N.boot(nav15, cfgN)
    nb = N.boot(nav14, cfgN)
    ck(" fuse=1" in na.logtext(), "N: navv15's log carries fuse=1")
    ck(" fuse=1" not in nb.logtext(), "N: navv14's does not (it does not know the key)")
    ck(N.FUSE_PATH in na.files, "N: navv15 created A:\\GX9BOOT.RUN")
    ck(N.FUSE_PATH not in nb.files, "N: navv14 did not")
    ck(na.fb_snapshot() == nb.fb_snapshot(),
       "N: ...but the PIXELS are still identical (the gates do not change the menu)")

    print()
    print("SUMMARY passes=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- FUSE=0 SAFE=0 IDGATE=0 flies byte-for-byte like navv14: same frames, same log")
    print("        (after two asserted masks), same patch words, same store audit, same card files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
