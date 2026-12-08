#!/usr/bin/env python3
"""test_hookdraw_damage.py -- the read-only damage locator in DISPHOLD, pinned down.

    python port/gx9/hookdraw/test_hookdraw_damage.py [--bin out/GX9LDR_DISPHOLD.BIN]

Why this test exists
--------------------
Hardware fact (2026-12-06, three flights): `intact=28/29 repairs=1` -- once in 29 samples the
frozen frame was NOT ours any more, and the camera's own OSD (AF brackets, level gauge,
histogram) is visible on top of our page, so the writer is almost certainly the UI/OSD task.
`REPAIR` repaints the page on the same tick, which destroys the evidence: we never learned
which band was hit, how many words, or when.

The locator in hookdraw.c is READ ONLY: compose() stores one FNV-1a per 48-row band of the page
it just wrote (st.hb[10], in `g_present`'s word format); the sample tick re-hashes the scan-out
buffer band by band BEFORE the REPAIR branch, then re-renders only the damaged bands into
band_buf (our own .bss -- never the framebuffer) to find the first differing word and count the
differing words.

Scenarios (all run the REAL binary under unicorn against the REAL funnel bytes, PAYLOAD-RULES 1)
---------
  1  three words in band 2, then the record flips -> the point damage is captured first, then the
                                   flip is visible as front_at_sampled != front_at_compose with
                                   front_moves=1 (and the framebuffer is byte-identical before and
                                   after every sample: REPAIR=0 proves the probe wrote nothing)
  2  the whole frame overwritten-> dmg_nb=10, dmg_n=345,600 with front_moves=0: same buffer, fully
                                   repainted -- a full flush is distinguishable from an OSD overlay
  3  REPAIR=1                   -> the fields are recorded from the DAMAGED frame even though the
                                   same tick repairs it (evidence captured before REPAIR)
  4  DMG=0                      -> the old 8x8 grid misses the same damage (intact=1/1): the
                                   negative control that shows why a per-band hash is needed
  5  damage appears later       -> dmg_at=16, dmg_from=8, dmg_ms: the sample tick gives a bounded
                                   window, not a guess
  6  DRAW=0                     -> no composed frame, no damage sampling (dmg_ev=0, intact=0/0)

exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

import test_hookdraw_unicorn as H            # noqa: E402  (the 66-assert harness, reused verbatim)

FRONT = H.FB_A                              # idx == 1 in the harness record
STRIDE = 5120
MAGENTA = H.osd_word(H.C_MAGENTA)           # 0xFF00FFFF: what compose(PATTERN=1) writes
BAND_WORDS = H.SCR_W * H.BAND_H             # 34,560

fails = []


def ck(ok: bool, what: str, detail: str = "") -> bool:
    print(("  [PASS] " if ok else "  [FAIL] ") + what + (("  (" + detail + ")") if detail else ""))
    if not ok:
        fails.append(what)
    return ok


def mkcfg(**kw) -> bytes:
    base = {
        "HOOK": 1, "DRAW": 1, "PATTERN": 1, "FRAMES": 12, "HOLD": 0, "SETTLE": 0,
        "PROBE": 0, "INTACT": 1, "INV": 1, "REPAIR": 0, "DMG": 1,
    }
    base.update(kw)
    return ("\n".join(f"{k}={v}" for k, v in base.items()) + "\n").encode()


def fields(m) -> dict:
    """all key=value tokens of the card log, last one wins"""
    out = {}
    for line in m.log().decode("latin-1").splitlines():
        for tok in line.split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                out[k] = v
    return out


def num(m, key: str):
    v = fields(m).get(key)
    if v is None:
        return None
    try:
        return int(v, 0)
    except ValueError:
        return None


def word(m, x: int, y: int) -> int:
    o = FRONT - H.FB_MAP[0] + y * STRIDE + x * 4
    return int.from_bytes(m.fb_after()[o:o + 4], "little")


def poke(m, x: int, y: int, value: int) -> None:
    m.uc.mem_write(FRONT + y * STRIDE + x * 4, struct.pack("<I", value))


def drive(m, n: int) -> None:
    for _ in range(n):
        m.wrapper()


def start(payload: bytes, cfg: bytes, clock: int = 0):
    m = H.Machine(payload, cfg)
    m.entry()
    m.clock = clock
    return m


# --------------------------------------------------------------------------- scenarios
def scenario_1(payload: bytes):
    print("scenario 1: three words in band 2, then the record flips to the other buffer")
    m = start(payload, mkcfg(FRAMES=20, REPAIR=0), clock=500)
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(word(m, 360, 240) == MAGENTA, "the front buffer holds the composed page",
       hex(word(m, 360, 240)))
    ck(num(m, "cfg") == 11, "all 11 config keys were parsed (no silent fallback)", str(num(m, "cfg")))

    for x, y, v in ((100, 100, 0xDEADBEEF), (101, 100, 0x11223344), (719, 143, 0xCAFEBABE)):
        poke(m, x, y, v)                                  # "the UI task draws over our page"
    before = m.fb_after()
    drive(m, 8)                                           # the sample tick is frames & 7 == 0
    ck(m.error is None, "the sample tick finished without fault", m.error or "")
    ck(m.fb_after() == before, "the locator wrote NOT ONE framebuffer byte (REPAIR=0, so a write would show)")

    # simulate the firmware exchanging buffers: idx 1 -> 0 makes the record's front FB_B.  The
    # page we painted is FB_A, so the next sample is looking at a buffer that was never ours.
    m.uc.mem_write(H.REC + 0x0E, struct.pack("<H", 0))
    drive(m, 8)                                           # frames 9..16, sample at 16
    drive(m, 5)                                           # frames 17..21 release (FRAMES=20)

    f = fields(m)
    ck(m.error is None, "the flipped samples finished without fault", m.error or "")
    ck(m.fb_after() == before, "still not one framebuffer byte written by the locator")
    ck(f.get("verdict") == "HOOKED-THEN-RELEASED", "the payload released normally",
       f.get("verdict", "?"))
    # ---- the point-damage fields must survive a later, much larger event ----
    ck(num(m, "dmg_n") == 3, "dmg_n=3 words differ (first event, not the later flip)", str(num(m, "dmg_n")))
    ck(num(m, "dmg_band") == 2, "dmg_band=2 (y 96..143)", str(num(m, "dmg_band")))
    ck(num(m, "dmg_nb") == 1, "dmg_nb=1 band failed the hash", str(num(m, "dmg_nb")))
    ck(num(m, "dmg_x") == 100 and num(m, "dmg_y") == 100, "first differing word is (100,100)",
       f"({num(m, 'dmg_x')},{num(m, 'dmg_y')})")
    ck(num(m, "dmg_got") == 0xDEADBEEF, "dmg_got is the measured word", f.get("dmg_got"))
    ck(num(m, "dmg_want") == MAGENTA, "dmg_want is the word we composed", f.get("dmg_want"))
    ck(num(m, "dmg_at") == 8, "dmg_at=8 (first sample tick)", str(num(m, "dmg_at")))
    ck(num(m, "dmg_from") == 0, "dmg_from=0 (last intact sample before it)", str(num(m, "dmg_from")))
    ck(num(m, "dmg_ms") == 500, "dmg_ms measures ms since the hook was installed",
       str(num(m, "dmg_ms")))
    ck(num(m, "dmg_ev") == 2, "dmg_ev=2 damaged samples (the flip is a second one)",
       str(num(m, "dmg_ev")))
    ck(num(m, "repairs") == 0, "REPAIR=0 left the damage in place (the control is real)",
       str(num(m, "repairs")))
    ck(f.get("intact") == "0/2", "intact=0/2 -- the band hash saw both samples",
       f.get("intact", "?"))
    # ---- buffer identity: the flip is provable from the log ----
    ck(num(m, "front_at_compose") == FRONT, "front_at_compose is the buffer we painted",
       f.get("front_at_compose"))
    ck(num(m, "front_at_sampled") == H.FB_B, "front_at_sampled is the OTHER buffer after the flip",
       f.get("front_at_sampled"))
    ck(num(m, "idx_at_sampled") == 0, "idx_at_sampled=0 after the flip", str(num(m, "idx_at_sampled")))
    ck(num(m, "front_moves") == 1, "front_moves=1 sample tick saw a different front",
       str(num(m, "front_moves")))
    ck(num(m, "dmg_front") == FRONT and num(m, "dmg_idx") == 1,
       "the first damaged tick still recorded FB_A/idx 1 (the point event)",
       f"{f.get('dmg_front')} idx={num(m, 'dmg_idx')}")
    ck(num(m, "idxflips") == 1, "idxflips=1 (the record's index moved once)",
       str(num(m, "idxflips")))
    ck(m.site() == H.FUNNEL_ORIG, "the funnel's original bytes are back after release", hex(m.site()))
    ranges = [(H.FUNNEL, H.FUNNEL + 4), (H.STUB_SLOT, H.STUB_SLOT + H.STUB_LEN)]
    d = H.diff_excluding(m.fw_after(), m.snap_fw, H.FW_MAP[0], ranges)
    ck(d is None, "no firmware byte outside the site and the stub slot changed",
       "" if d is None else f"0x{d[0]:X}")


def scenario_2(payload: bytes):
    print("scenario 2: the whole frame overwritten -- a full flush must look different from an OSD")
    m = start(payload, mkcfg(FRAMES=8, REPAIR=0), clock=250)
    ck(m.error is None, "entry finished without fault", m.error or "")
    for y in range(H.SCR_H):                              # flush the page columns of all 10 bands
        m.uc.mem_write(FRONT + y * STRIDE, b"\xA5" * (H.SCR_W * 4))
    before = m.fb_after()
    drive(m, 8)
    ck(m.fb_after() == before, "the locator merely read the flushed page (no write of its own)")
    drive(m, 1)                                           # frame 9 releases
    ck(num(m, "dmg_nb") == 10, "dmg_nb=10 -- every band is damaged", str(num(m, "dmg_nb")))
    ck(num(m, "dmg_n") == 10 * BAND_WORDS, "dmg_n=345,600 -- the whole page, not a few words",
       str(num(m, "dmg_n")))
    ck(num(m, "dmg_band") == 0 and num(m, "dmg_x") == 0 and num(m, "dmg_y") == 0,
       "the first bad word is the top-left of band 0",
       f"band={num(m, 'dmg_band')} ({num(m, 'dmg_x')},{num(m, 'dmg_y')})")
    ck(num(m, "dmg_got") == 0xA5A5A5A5, "dmg_got=0xA5A5A5A5", fields(m).get("dmg_got"))
    ck(num(m, "dmg_want") == MAGENTA, "dmg_want is still the composed magenta",
       fields(m).get("dmg_want"))
    ck(num(m, "front_at_compose") == FRONT and num(m, "front_at_sampled") == FRONT
       and num(m, "idx_at_sampled") == 1, "the front did NOT move (this is the same buffer)",
       f"compose={fields(m).get('front_at_compose')} sampled={fields(m).get('front_at_sampled')}")
    ck(num(m, "front_moves") == 0, "front_moves=0 -- a full repaint, not a buffer flip",
       str(num(m, "front_moves")))
    ck(num(m, "dmg_front") == FRONT and num(m, "dmg_idx") == 1,
       "the first damaged tick was still FB_A/idx 1", fields(m).get("dmg_front"))
    ck(word(m, 0, 0) == 0xA5A5A5A5, "REPAIR=0: the flush is still on the screen", hex(word(m, 0, 0)))


def scenario_3(payload: bytes):
    print("scenario 3: REPAIR=1 -- the evidence is recorded BEFORE the page is repainted")
    m = start(payload, mkcfg(FRAMES=8, REPAIR=1), clock=250)
    ck(m.error is None, "entry finished without fault", m.error or "")
    poke(m, 50, 60, 0x11111111)                           # band 1
    poke(m, 51, 60, 0x22222222)
    drive(m, 9)                                           # sample at 8 repairs, 9 releases
    ck(num(m, "repairs") == 1, "the sample tick repaired the page once", str(num(m, "repairs")))
    ck(num(m, "dmg_n") == 2, "dmg_n=2 is the PRE-repair measurement", str(num(m, "dmg_n")))
    ck(num(m, "dmg_band") == 1, "dmg_band=1", str(num(m, "dmg_band")))
    ck(num(m, "dmg_got") == 0x11111111, "dmg_got is the damaged word, not the repaired one",
       fields(m).get("dmg_got"))
    ck(num(m, "dmg_want") == MAGENTA, "dmg_want is the word we composed", fields(m).get("dmg_want"))
    ck(num(m, "dmg_at") == 8 and num(m, "dmg_ms") == 250, "timing recorded on the damaged tick",
       f"at={num(m, 'dmg_at')} ms={num(m, 'dmg_ms')}")
    ck(num(m, "front_moves") == 0, "the front never moved during the repair (front_moves=0)",
       str(num(m, "front_moves")))
    ck(word(m, 50, 60) == MAGENTA and word(m, 51, 60) == MAGENTA,
       "the repaired pixels are magenta again", hex(word(m, 50, 60)))


def scenario_4(payload: bytes):
    print("scenario 4: DMG=0 -- the old 8x8 grid misses exactly this damage (negative control)")
    m = start(payload, mkcfg(FRAMES=8, REPAIR=0, DMG=0), clock=250)
    ck(m.error is None, "entry finished without fault", m.error or "")
    poke(m, 100, 100, 0xDEADBEEF)                         # not on the 8x8 survey grid
    poke(m, 101, 100, 0x11223344)
    drive(m, 9)
    ck(num(m, "dmg_ev") == 0, "DMG=0: the locator never ran (dmg_ev=0)", str(num(m, "dmg_ev")))
    ck(num(m, "dmg_n") == 0, "DMG=0: no damage fields invented (dmg_n=0)", str(num(m, "dmg_n")))
    ck(fields(m).get("intact") == "1/1",
       "the legacy 8x8 grid says intact=1/1 -- it does not see the damage",
       fields(m).get("intact", "?"))
    ck(word(m, 100, 100) == 0xDEADBEEF, "and the damage is still there", hex(word(m, 100, 100)))


def scenario_5(payload: bytes):
    print("scenario 5: damage appears between samples -- dmg_from bounds WHEN")
    m = start(payload, mkcfg(FRAMES=20, REPAIR=0), clock=800)
    ck(m.error is None, "entry finished without fault", m.error or "")
    drive(m, 9)                                           # sample at 8: still intact
    ck(num(m, "dmg_ev") == 0, "no damage on the first sample tick", str(num(m, "dmg_ev")))
    poke(m, 10, 470, 0x55AA55AA)                          # band 9, after the clean sample
    drive(m, 12)                                          # frames 10..21: sample at 16, release 21
    ck(num(m, "dmg_at") == 16, "dmg_at=16 -- the first sample that saw it", str(num(m, "dmg_at")))
    ck(num(m, "dmg_from") == 8, "dmg_from=8 -- the last sample that did not",
       str(num(m, "dmg_from")))
    ck(num(m, "dmg_ms") == 800, "dmg_ms=800", str(num(m, "dmg_ms")))
    ck(fields(m).get("intact") == "1/2", "intact=1/2 (one clean, one damaged sample)",
       fields(m).get("intact", "?"))
    ck(num(m, "dmg_band") == 9 and num(m, "dmg_y") == 470, "band 9 / y=470 located",
       f"band={num(m, 'dmg_band')} y={num(m, 'dmg_y')}")


def scenario_6(payload: bytes):
    print("scenario 6: DRAW=0 -- no composed frame, no damage sampling")
    m = start(payload, mkcfg(FRAMES=8, DRAW=0), clock=0)
    ck(m.error is None, "entry finished without fault", m.error or "")
    drive(m, 9)
    ck(num(m, "dmg_ev") == 0, "dmg_ev=0", str(num(m, "dmg_ev")))
    ck(fields(m).get("intact") == "0/0", "intact=0/0 -- there was never a frame to sample",
       fields(m).get("intact", "?"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=os.path.join(ROOT, "out", "GX9LDR_DISPHOLD.BIN"))
    args = ap.parse_args()
    payload = open(args.bin, "rb").read()
    if payload[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)
    print(f"payload {args.bin} ({len(payload)} B); damage locator, {H.BANDS} bands x {BAND_WORDS} words\n")

    scenario_1(payload)
    print()
    scenario_2(payload)
    print()
    scenario_3(payload)
    print()
    scenario_4(payload)
    print()
    scenario_5(payload)
    print()
    scenario_6(payload)

    print()
    if fails:
        print(f"FAIL ({len(fails)})")
        for f in fails:
            print("  - " + f)
        return 1
    print("PASS -- damage is located read-only, band + first word + got/want + frame + ms, "
          "before REPAIR can hide it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
