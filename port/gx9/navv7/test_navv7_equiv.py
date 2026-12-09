#!/usr/bin/env python3
"""test_navv7_equiv.py -- MUTEKEY=0 and MUTEKEY=1 are navv6, byte for byte (except the new fields).

navv7 adds two mechanisms that must be INERT unless asked for:
  * MUTEKEY=2 / MUTE_MASK are new CFG keys; with the default MUTEKEY=0 nothing about the mute
    changes, and with MUTEKEY=1 the navv5 publisher overwrite is exactly navv6's;
  * the SMP publish replaces the local I-cache invalidate on every code write -- it must not change
    WHAT is written, only how it is published.

What "byte for byte" means here, and what it does not:
  E1  the frozen framebuffer is byte-identical to navv6's after the same flight;
  E2  the 0x400-byte display shadow block is byte-identical;
  E3  every log field navv6 writes has the same value, except gxld=/seal= (each image's own size
      word and trailer verdict) -- and the new fields are exactly the six smp* ones;
  E4  the site bytes are identical before and after the flight (MUTEKEY=0: untouched; MUTEKEY=1:
      patched with 01 20 70 47, then restored);
  E5  the same injected key sequence produces the same selection/frame trace on both binaries.

The BINARIES are necessarily different (navv7 is ~2.5 KB larger); "byte for byte" is about the
camera-visible state and the card log, not the payload file.

usage: python port/gx9/navv7/test_navv7_equiv.py --bin out/navv7.bin --navv6 out/GX9LDR_NAVV6.BIN \
           [--readelf out/navanav.readelf.txt]
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "novanav"))
sys.path.insert(0, str(HERE.parent / "navv4"))
sys.path.insert(0, str(HERE.parent / "navv6"))
import test_novanav_keys as T                             # noqa: E402
import test_navv4_osdoff as V4                            # noqa: E402
import v6_harness                                         # noqa: E402,F401

H = T.H
ck = T.ck
kv = H.kv

FUNNEL = 0x0480A442
MUTE1 = 0x041B4EE4
MUTE1_PATCH = 0x47702001
MUTE1_ORIG = 0xB085B530
FRAME_MAP = (0x09A00000, 0x00800000)
# the only log fields navv7 may add for MUTEKEY=0/1
NEW_FIELDS = {"smpcfg", "actlr", "smpbit", "smpsync", "smplock", "smplocal"}
# the fields that name each image, not the flight
IMAGE_FIELDS = {"gxld", "seal"}


def fields_of(log: bytes) -> dict:
    out: dict = {}
    for line in log.decode("latin-1").splitlines():
        for tok in line.split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                if k and (k[0].isalpha() or k[0] == "_"):
                    out.setdefault(k, []).append(v)
    return out


def boot(payload: bytes, cfg: bytes):
    m = V4.OsdMachine(payload, cfg)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit(f"entry faulted: {m.error}")
    return m


def diff_fields(a: dict, b: dict):
    """fields of `a` (navv6) whose value differs in `b` (navv7), plus the field-set difference"""
    diff = [(k, a[k], b.get(k)) for k in a if b.get(k) != a[k]]
    added = sorted(set(b) - set(a))
    missing = sorted(set(a) - set(b))
    return diff, added, missing


def run_equiv(payload7: bytes, payload6: bytes, mutekey: int) -> None:
    label = f"MUTEKEY={mutekey}"
    print(f"E: {label} -- navv7 vs navv6, same card CFG, same injected keys")
    kw = dict(FRAMES=40, HOLD=0, PROBE=0, MUTEKEY=mutekey)
    cfg = T.cfgtxt(**kw)
    m7 = boot(payload7, cfg)
    m6 = boot(payload6, cfg)

    # E1/E2: the camera-visible state
    ck(m7.rd(*FRAME_MAP) == m6.rd(*FRAME_MAP),
       f"{label}: the frozen framebuffer is byte-identical to navv6's",
       "0x800000 B")
    ck(V4.shadow0(m7) == V4.shadow0(m6),
       f"{label}: the 0x400-byte display shadow block is byte-identical")

    # E3: the log
    f7, f6 = fields_of(m7.log()), fields_of(m6.log())
    diff, added, missing = diff_fields(f6, f7)
    diff = [(k, a, b) for k, a, b in diff if k not in IMAGE_FIELDS]
    ck(not diff, f"{label}: every navv6 log field has the same value in navv7",
       str(diff[:4]))
    ck(not missing, f"{label}: navv7 does not drop any navv6 log field", str(missing))
    ck(set(added) <= NEW_FIELDS, f"{label}: the only new log fields are the six SMP ones",
       str(sorted(set(added) - NEW_FIELDS)))
    ck(added == sorted(NEW_FIELDS) or set(added) == NEW_FIELDS,
       f"{label}: all six SMP fields are present", str(sorted(added)))

    # E4: the site
    ck(m7.u32(FUNNEL) == m6.u32(FUNNEL), f"{label}: the swap funnel word is identical",
       hex(m7.u32(FUNNEL)))
    if mutekey == 0:
        ck(m7.u32(MUTE1) == MUTE1_ORIG and m6.u32(MUTE1) == MUTE1_ORIG,
           f"{label}: the publisher is untouched on both")
    else:
        ck(m7.u32(MUTE1) == MUTE1_PATCH and m6.u32(MUTE1) == MUTE1_PATCH,
           f"{label}: both patched the publisher with 01 20 70 47",
           hex(m7.u32(MUTE1)))
        for key in ("mutereq", "mute", "mutest", "muteq", "mutel"):
            ck(f7.get(key) == f6.get(key), f"{label}: {key}= is identical to navv6's",
               f"{f6.get(key)} vs {f7.get(key)}")
        ck(m7.u32(0x041B5C2C) == m6.u32(0x041B5C2C) == 0xFA90F7FF,
           f"{label}: the MUTEKEY=2 site was NOT touched (mode 2 is off)")

    # E5: the same key sequence on both.  The trace is a hash of the CAMERA-VISIBLE front buffer
    # after each exchange -- the payloads are different images, so a live variable's ADDRESS is not
    # comparable across them (ui_nav_sel moved by ~0x600 B); the pixels and the log are.
    trace7, trace6, frames_ok = [], [], True
    seq = [T.M_DOWN, 0, T.M_DOWN, 0, T.M_UP, 0, T.M_SET, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_BACK]
    for kwv in seq:
        for m in (m7, m6):
            T.write_key(m, kwv)
            m.wrapper()
        if m7.error or m6.error:
            frames_ok = False
            break
        trace7.append(zlib.crc32(m7.rd(H.FB_A, 0x384000)))
        trace6.append(zlib.crc32(m6.rd(H.FB_A, 0x384000)))
        if m7.rd(*FRAME_MAP) != m6.rd(*FRAME_MAP):
            frames_ok = False
    ck(not (m7.error or m6.error), f"{label}: the key sequence ran on both", f"{m7.error}/{m6.error}")
    ck(trace7 == trace6, f"{label}: the frozen-page hash trace is identical", f"{len(trace7)} steps")
    ck(frames_ok, f"{label}: the frame matched after EVERY exchange")
    f7b, f6b = fields_of(m7.log()), fields_of(m6.log())
    for key in ("mute", "mutel", "keys", "redraws", "navbands", "edits", "sel"):
        ck(f7b.get(key) == f6b.get(key), f"{label}: final {key}= is identical",
           f"{f6b.get(key)} vs {f7b.get(key)}")
    ck(m7.u32(FUNNEL) == m6.u32(FUNNEL) == 0xB5704A40,
       f"{label}: the funnel is restored on both", f"{hex(m7.u32(FUNNEL))}/{hex(m6.u32(FUNNEL))}")
    if mutekey == 1:
        ck(m7.u32(MUTE1) == m6.u32(MUTE1) == MUTE1_ORIG,
           f"{label}: the publisher is restored on both", hex(m7.u32(MUTE1)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv7.bin"))
    ap.add_argument("--navv6", default=str(ROOT / "out" / "GX9LDR_NAVV6.BIN"))
    ap.add_argument("--readelf", default=str(HERE / "out" / "navanav.readelf.txt"))
    args = ap.parse_args()

    payload7 = Path(args.bin).read_bytes()
    payload6 = Path(args.navv6).read_bytes()
    T.SYMS = T.load_syms(Path(args.readelf))
    ck(True, "both artefacts loaded", f"navv7 {len(payload7)} B, navv6 {len(payload6)} B")
    for mute in (0, 1):
        run_equiv(payload7, payload6, mute)
    print()
    print(f"{H.CHECKS} checks, {H.FAILS} failed")
    if H.FAILS:
        print("FAIL")
        return 1
    print("PASS -- MUTEKEY=0/1 are navv6 bit for bit outside the six new SMP fields")
    return 0


if __name__ == "__main__":
    sys.exit(main())
