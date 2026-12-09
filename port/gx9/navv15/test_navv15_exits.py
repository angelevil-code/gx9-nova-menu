#!/usr/bin/env python3
"""test_navv15_exits.py -- the seven ways a navv15 flight can end, each with its own evidence.

WHY A SEPARATE SUITE
  navv15's gates are only useful if they compose with the exits navv14 already had.  A flight can
  end in exactly seven ways, and each one has to leave the camera and the card in a state the next
  boot can account for:

    1  fuse          the counter says stop            -> no install at all
    2  safefile      A:\\GX9SAFE.TXT is on the card    -> no install at all
    3  idgate        the image is not the one we know -> no install at all
    4  frame budget  FRAMES/HOLD exhausted            -> release (the hook is given back)
    5  BACK          the operator asks out            -> release (the hook is given back)
    6  bad record    the scan-out record is not ours  -> REFUSE before install()
    7  pixel guard   the front buffer is not pixels   -> REFUSE after install(), hook given back

  For 1-3 the assertions are navv15's contract: NOT ONE firmware store, and the fuse file is either
  untouched (idgate) or marked with the terminal stage (fuse / safefile).
  For 4-7 the assertions are navv14's contract, restated: the funnel is back to its original word,
  rel=0, and the ONLY firmware bytes the flight ever touched are the 104-byte stub slot (0xFF fill
  would be a lie -- install() wrote it) and the four funnel bytes.  That is checked by taking the
  store audit's address set, not by trusting the log.

usage: python port/gx9/navv15/test_navv15_exits.py --bin out/navv15.sealed.bin
exit 0 = all seven exits verified.
"""
from __future__ import annotations

import argparse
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

# the only firmware bytes a normal install/release may touch: the 104-byte stub slot + the funnel
STUB_RANGE = (N.STUB_SLOT, N.STUB_SLOT + N.STUB_SLOT_LEN)
FUNNEL_RANGE = (N.FUNNEL, N.FUNNEL + 4)


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def num(text, key):
    v = N.logtok(text, key)
    if v is None:
        return None
    try:
        return int(v, 16) if v.startswith("0x") else int(v)
    except ValueError:
        return v


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, PROBE=0, DRAW=1, INTACT=0, RERENDER=0,
                FUSE=1, SAFE=1, IDGATE=1)
    base.update(kw)
    return T.keyed_cfg(**base)


def audit(payload, cfg, **kw):
    return N.boot(payload, cfg, audit=True, **kw)


def code_writes_outside(m):
    """Firmware CODE bytes written outside the stub slot / the funnel.

    The audit also sees three legitimate kinds of store on a successful flight and this helper
    deliberately ignores them: the framebuffer (compose paints it), the surface record's front
    index (hook_swap writes the SAME value back -- that is the mechanism), and the firmware's own
    IRQ-lock words in low RAM (gx9_code_write calls irq_lock).  What must never appear is a store
    to a firmware CODE address other than the two sites this payload owns."""
    bad = []
    for addr, size, pc in m.audit or []:
        if not (0x03E00000 <= addr < 0x05F00000):
            continue
        if STUB_RANGE[0] <= addr < STUB_RANGE[1]:
            continue
        if FUNNEL_RANGE[0] <= addr < FUNNEL_RANGE[1]:
            continue
        bad.append((addr, size, pc))
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    a = ap.parse_args()
    payload = Path(a.bin).read_bytes()
    ck(payload[:4] == b"GXLD", "input is a GXLD image")
    ref = N.GateMachine(payload, cfg_of(HOOK=0))
    PRISTINE_FB = ref.fb_snapshot()

    print("\nEXIT 1 fuse: fail_count >= 3 on A:\\GX9BOOT.RUN")
    blown = N.fuse_pack(boot=5, fail=3, stage=N.STAGE_REFUSED, seq=5)
    m = audit(payload, cfg_of(), files={N.FUSE_PATH: blown})
    la = m.logtext()
    ck(num(la, "verdict") == "REFUSE" and N.logtok(la, "refuse") == "fuse",
       "1: verdict=REFUSE refuse=fuse", la[:60])
    ck(num(la, "why") == 0x31, "1: why=0x31", str(N.logtok(la, "why")))
    ck(m.outside_payload() == [], "1: ZERO stores outside the payload", str(m.outside_payload()[:2]))
    ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG and m.stub_bytes() == b"\xff" * N.STUB_SLOT_LEN,
       "1: funnel and stub slot are pristine")
    ck(m.fb_snapshot() == PRISTINE_FB, "1: the framebuffer never moved")
    ck(N.fuse_unpack(m.fuse_file())["stage"] == N.STAGE_REFUSED,
       "1: the card file is marked stage=3")

    print("\nEXIT 2 safefile: A:\\GX9SAFE.TXT")
    m = audit(payload, cfg_of(), files={N.SAFE_PATH: b"x"})
    la = m.logtext()
    ck(num(la, "verdict") == "REFUSE" and N.logtok(la, "refuse") == "safefile",
       "2: verdict=REFUSE refuse=safefile", la[:60])
    ck(num(la, "why") == 0x32, "2: why=0x32", str(N.logtok(la, "why")))
    ck(m.outside_payload() == [], "2: ZERO stores outside the payload")
    ck(m.fb_snapshot() == PRISTINE_FB, "2: the framebuffer never moved")
    ck(N.fuse_unpack(m.fuse_file())["stage"] == N.STAGE_SAFE, "2: the card file is marked stage=4")

    print("\nEXIT 3 idgate: the image is not the one we know")
    m = N.GateMachine(payload, cfg_of())
    m.uc.mem_write(N.FWVER, b"\x99\x01")
    T.write_key(m, 0)
    m.start_audit()
    m.entry()
    la = m.logtext()
    ck(num(la, "verdict") == "REFUSE" and N.logtok(la, "refuse") == "idgate",
       "3: verdict=REFUSE refuse=idgate", la[:60])
    ck(num(la, "why") == 0x33, "3: why=0x33 (the version word)", str(N.logtok(la, "why")))
    ck(m.outside_payload() == [], "3: ZERO stores outside the payload")
    ck(m.fuse_file() is None, "3: the identity refusal wrote no card file")
    ck(m.fb_snapshot() == PRISTINE_FB, "3: the framebuffer never moved")

    print("\nEXIT 4 frame budget: FRAMES exhausted")
    m = audit(payload, cfg_of(FRAMES=3))
    for _ in range(4):
        N.run_exchange(m)
    la = m.logtext()
    ck("when=final" in la, "4: the release log was written", la[:40])
    ck(num(la, "frames") == 4, "4: frames=4 (the 4th exchange crossed the budget of 3)",
       str(N.logtok(la, "frames")))
    ck(num(la, "suppressed") == 3, "4: suppressed=3", str(N.logtok(la, "suppressed")))
    ck(num(la, "rel") == 0, "4: rel=0 (the funnel was restored and read back)")
    ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG, "4: the funnel really holds its original word")
    ck(num(la, "verdict") == "HOOKED-THEN-RELEASED", "4: verdict=HOOKED-THEN-RELEASED",
       str(num(la, "verdict")))
    ck(code_writes_outside(m) == [], "4: the only firmware code bytes written are the stub + funnel",
       str(code_writes_outside(m)[:3]))
    ck(m.writes == [], "4: not one settings store (the mirror window audit is empty)")
    ck(m.fb_snapshot() != PRISTINE_FB, "4: the menu frame was really painted")
    ck(N.fuse_unpack(m.fuse_file())["stage"] == N.STAGE_READY,
       "4: the fuse is READY (the menu frame was drawn)")
    ck(N.fuse_unpack(m.fuse_file())["fail"] == 0, "4: ...and the counter is clear")

    print("\nEXIT 5 BACK: the operator asks out")
    m = audit(payload, cfg_of(FRAMES=6000))
    N.run_exchange(m)
    T.write_key(m, T.M_BACK)
    N.run_exchange(m)
    T.write_key(m, 0)
    la = m.logtext()
    ck("when=final" in la, "5: the release log was written")
    ck(num(la, "rel") == 0, "5: rel=0 (the funnel was restored and read back)")
    ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG, "5: the funnel really holds its original word")
    ck(num(la, "verdict") == "HOOKED-THEN-RELEASED", "5: verdict=HOOKED-THEN-RELEASED",
       str(num(la, "verdict")))
    ck(num(la, "frames") == 2, "5: frames=2 (the press is the 2nd exchange)",
       str(N.logtok(la, "frames")))
    ck(code_writes_outside(m) == [], "5: the only firmware code bytes written are the stub + funnel")
    ck(m.writes == [], "5: not one settings store (the mirror window audit is empty)")
    ck(N.fuse_unpack(m.fuse_file())["stage"] == N.STAGE_READY, "5: the fuse is READY")
    # BACK with KEY_BACK=0 is not a key: no release, no second log
    # KEY_BACK=0x0: the BACK bit becomes "no key" -- keyed_cfg pins 0x80, so patch the text
    cfg_no_back = cfg_of().replace(b"KEY_BACK=0x80", b"KEY_BACK=0x0")
    assert b"KEY_BACK=0x0\n" in cfg_no_back
    m2 = audit(payload, cfg_no_back)
    N.run_exchange(m2)
    T.write_key(m2, T.M_BACK)
    N.run_exchange(m2)
    ck(m2.u32(N.FUNNEL) != N.FUNNEL_ORIG, "5: with KEY_BACK=0 the BACK bit releases nothing")
    ck("when=final" not in m2.logtext(), "5: ...and no release log was written")

    print("\nEXIT 6 bad record: the scan-out record is not the measured pair")
    m = audit(payload, cfg_of(), record_broken=True)
    la = m.logtext()
    ck(num(la, "verdict") == "REFUSE", "6: verdict=REFUSE", str(num(la, "verdict")))
    ck(num(la, "why") == 0x14, "6: why=0x14 (WHY_PAIR: the buffers are not FB_A/FB_B)",
       str(N.logtok(la, "why")))
    ck(N.logtok(la, "refuse") == "-", "6: refuse=- (not a gate refusal)")
    ck(num(la, "stub") == 0 and num(la, "sitew") == 0,
       "6: stub=0 sitew=0 -- install() was never reached")
    ck(m.outside_payload() == [], "6: ZERO stores outside the payload")
    ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG, "6: the funnel is pristine")
    ck(not m.has_file(N.FUSE_PATH), "6: nothing was armed, so no fuse file was written")
    ck(m.fb_snapshot() == PRISTINE_FB, "6: the framebuffer never moved")

    print("\nEXIT 7 pixel guard: the front buffer does not look like pixels")
    m = audit(payload, cfg_of(), front_blank=True)
    la = m.logtext()
    ck(num(la, "verdict") == "REFUSE", "7: verdict=REFUSE", str(num(la, "verdict")))
    ck(num(la, "why") == 0x16, "7: why=0x16 (WHY_PIX)", str(N.logtok(la, "why")))
    ck(N.logtok(la, "refuse") == "-", "7: refuse=- (not a gate refusal)")
    ck(num(la, "composed") == 0, "7: composed=0 (no menu frame)")
    ck(num(la, "rel") == 0, "7: rel=0 (the funnel was restored)")
    ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG, "7: the funnel really holds its original word")
    ck("pix=zero=" in la and "alpha_ok=" in la and "uniform=" in la and "tries=" in la,
       "7: the four pix= counts and tries= are logged")
    ck("pix=zero=2048" in la, "7: ...with zero=2048: the whole frame was blank", la[-80:])
    ck(code_writes_outside(m) == [],
       "7: the only firmware code bytes written are the stub + funnel",
       str(code_writes_outside(m)[:3]))
    ck(m.writes == [], "7: not one settings store (the mirror window audit is empty)")
    fu = N.fuse_unpack(m.fuse_file())
    ck(fu["stage"] == N.STAGE_ARMED, "7: the fuse stayed ARMED (no frame was ever drawn)", str(fu["stage"]))
    ck(fu["fail"] == 0, "7: ...with fail=0 on this first boot", str(fu["fail"]))

    # the next boot charges that ARMED flight exactly once (the contract the fuse exists for)
    m7b = N.boot(payload, cfg_of(HOOK=0), files=N.next_files(m))
    ck(num(m7b.logtext(), "fail") == 1, "7: the next boot reads fail=1 (one armed/no-frame flight)",
       str(N.logtok(m7b.logtext(), "fail")))

    print()
    print("SUMMARY passes=%d fails=%d" % (len(PASSES), len(FAILS)))
    print("exits covered: 1 fuse / 2 safefile / 3 idgate / 4 frame budget / 5 BACK / 6 bad record / 7 pixel guard")
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- all seven exits verified: gates refuse with zero stores, releases give the")
    print("       funnel back, and the fuse's ARMED/READY bookkeeping matches each one.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
