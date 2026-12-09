#!/usr/bin/env python3
"""test_navv12_equiv.py -- UIQ=0 (the default) is navv11, byte for byte, for everything you can see.

navv12's whole addition is behind three CFG keys that default to 0 (UIHOOK/UIQ/UITEST).  This suite
boots navv11's published image and navv12's image with the SAME card CFG and the SAME key sequence,
and compares:

  E1  the frozen framebuffer (0x800000 B) after the release;
  E2  the log text -- every field, in the same order, with the same values.  Only the two fields
      each image legitimately owns may differ: `gxld=` (its own GXLD size word) and `seal=`;
  E3  the firmware patch words: the swap funnel, the OSDOFF applier site, the MUTEKEY site and the
      UI recv site (UIHOOK=0 -> untouched);
  E4  the STORE AUDIT: every CPU store the payload made inside the 0x4800-byte mirror window, in
      order, with the same address/size/value;
  E5  the card file set (a:\\NOVAHOLD.LOG, NOVAUI.CFG, NAVW10.LOG / NAVW11.LOG ...);
  E6  the UI-specific evidence: no `uihook=` line, ui_queue's counters all 0, relay all FF.

Scenarios: default; REAL=0; page-9 commit; page-10 commit; OSDOFF=1 + MUTEKEY=2; P9REAL=0;
probe-only; and one card that SPELLS OUT UIHOOK=0 UIQ=0 UITEST=0 (the only legal difference then is
`cfg=`, because navv11 does not know the three keys).

usage: python port/gx9/navv12/test_navv12_equiv.py --bin out/navv12.bin --navv11 out/GX9LDR_NAVV11.BIN
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "navv11"))     # the parent harness, read-only

import navv11_harness as NH11                        # noqa: E402
import navv12_harness as NH12                        # noqa: E402
import test_novanav_keys as T                        # noqa: E402

H = NH12.H
ck = T.ck

FUNNEL = 0x0480A442
UI_SITE = 0x03F6D5B4
UI_RELAY = 0x04758020
MUTE1 = 0x041B4EE4
MUTE2 = 0x041B5C2C
OSD_SITE = 0x0407F9AA
KEYS = [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK]


def norm_log(text: str) -> str:
    """drop the two fields each image legitimately owns (its own size word and seal verdict)"""
    text = re.sub(r"gxld=0x[0-9A-Fa-f]+", "gxld=#", text)
    text = re.sub(r"seal=\d+", "seal=#", text)
    return text


def load_raw(path: Path) -> bytes:
    b = path.read_bytes()
    if b[:4] == b"GXLD":
        size = struct.unpack_from("<I", b, 4)[0]
        if len(b) > size and b[size:size + 4] == b"GX9S":
            return b[:size]
    return b


def boot(machine_cls, payload, cfg, **kw):
    m = machine_cls(payload, cfg, **kw)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def press(m, word):
    m.uc.mem_write(T.KEYBLK, struct.pack("<I", word))
    m.wrapper()
    m.uc.mem_write(T.KEYBLK, struct.pack("<I", 0))
    m.wrapper()


def seq(m, words):
    for w in words:
        press(m, w)


def words_at(m):
    return dict(
        funnel=m.u32(FUNNEL),
        ui_site=m.u32(UI_SITE),
        ui_relay=m.rd(UI_RELAY, 12),
        mute1=m.u32(MUTE1),
        mute2=m.u32(MUTE2),
        osd=m.u32(OSD_SITE),
    )


SCEN = [
    dict(name="default REAL=1", cfg=dict(FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=0, SEL=0,
                                         REAL=1), keys=[]),
    dict(name="REAL=0", cfg=dict(FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=0, SEL=0, REAL=0),
         keys=[T.M_SET, T.M_DOWN, T.M_SET]),
    dict(name="page-9 commit", cfg=dict(FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, SEL=0,
                                        REAL=1), keys=KEYS),
    dict(name="page-10 commit", cfg=dict(FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=10, SEL=3,
                                         REAL=1), keys=KEYS),
    dict(name="OSDOFF=1 MUTEKEY=2", cfg=dict(FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=0, SEL=0,
                                             REAL=1, OSDOFF=1, MUTEKEY=2), keys=[]),
    dict(name="P9REAL=0", cfg=dict(FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=10, SEL=1,
                                   REAL=1, P9REAL=0), keys=[T.M_SET, T.M_BACK]),
    dict(name="PROBE=1 HOOK=0", cfg=dict(HOOK=0, FRAMES=400, HOLD=0, PROBE=1, SETTLE=0, PAGE=0,
                                         SEL=0, REAL=1), keys=[]),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv12.bin"))
    ap.add_argument("--navv11", default=str(ROOT / "out" / "GX9LDR_NAVV11.BIN"))
    args = ap.parse_args()
    p12 = Path(args.bin).read_bytes()
    p11 = load_raw(Path(args.navv11))
    ck(p12[:4] == b"GXLD" and p11[:4] == b"GXLD", "both images start with GXLD")
    ck(len(p12) > len(p11), "navv12 is the larger image (%d B vs navv11's %d B)"
       % (len(p12), len(p11)))

    for sc in SCEN:
        print("\nE %s" % sc["name"])
        cfg = T.keyed_cfg(**sc["cfg"])
        m11 = boot(NH11.P11Machine, p11, cfg)
        m12 = boot(NH12.UiMachine, p12, cfg, syms={})
        seq(m11, sc["keys"])
        seq(m12, sc["keys"])
        # release both through the same path so both write their FINAL log
        press(m11, T.M_BACK)
        press(m12, T.M_BACK)

        ck(m11.fb_after() == m12.fb_after(), "E1 the framebuffer is byte-identical",
           "%d/%d B" % (len(m11.fb_after()), len(m12.fb_after())))
        l11, l12 = m11.logtext(), m12.logtext()
        ck(norm_log(l11) == norm_log(l12), "E2 the log is identical (gxld/seal normalised)")
        if norm_log(l11) != norm_log(l12):
            a = norm_log(l11).splitlines()
            b = norm_log(l12).splitlines()
            for i in range(min(len(a), len(b))):
                if a[i] != b[i]:
                    print("    navv11: %s\n    navv12: %s" % (a[i][:160], b[i][:160]))
                    break
        ck(m11.site() == m12.site(), "E3 the swap funnel word is identical",
           "%08X/%08X" % (m11.site(), m12.site()))
        w11, w12 = words_at(m11), words_at(m12)
        ck(w11 == w12, "E3 the six patch words are identical",
           str({k: (v if not isinstance(v, bytes) else v.hex()) for k, v in w12.items()}))
        ck(w12["ui_site"] == 0xFC2FF2AD, "E3 the UI recv site is the ORIGINAL word",
           hex(w12["ui_site"]))
        ck(w12["ui_relay"] == b"\xff" * 12, "E3 the UI relay is all FF (never written)")
        ck(m11.writes == m12.writes, "E4 the mirror store audit is identical (%d stores)" % len(m11.writes))
        if m11.writes != m12.writes:
            for i in range(min(len(m11.writes), len(m12.writes))):
                if m11.writes[i] != m12.writes[i]:
                    print("    first diff #%d: %s vs %s" % (i, m11.writes[i], m12.writes[i]))
                    break
        ck(sorted(m11.files) == sorted(m12.files), "E5 the card file set is identical",
           str(sorted(m12.files)))
        ck(len(m11.disp) == len(m12.disp), "E5 the dispatcher call count is identical",
           "%d/%d" % (len(m11.disp), len(m12.disp)))
        if m11.disp and m12.disp:
            ck(m11.disp == m12.disp, "E5 the dispatcher recipes are identical", str(m12.disp))
        ck("uihook=" not in l12, "E6 navv12's log has no UI field (all three keys are 0)")
        ck(m12.rd(UI_RELAY, 4) == b"\xff" * 4, "E6 the relay was not touched")
        ck(not m12.uim_wakes, "E6 no wake tick was posted")
        ck(not m12.uim_recv, "E6 nv_ui_recv was never called")

    print("\nE the card that SPELLS OUT the three keys off")
    base = dict(FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, SEL=0, REAL=1)
    m11 = boot(NH11.P11Machine, p11, T.keyed_cfg(**base))
    m12 = boot(NH12.UiMachine, p12,
               T.keyed_cfg(UIHOOK=0, UIQ=0, UITEST=0, **base))
    for m in (m11, m12):
        seq(m, KEYS)
        press(m, T.M_BACK)
    ck(m11.fb_after() == m12.fb_after(), "explicit 0s: the framebuffer is identical")
    l11, l12 = norm_log(m11.logtext()), norm_log(m12.logtext())
    ck(l11 != l12, "…and the logs differ ONLY because navv11 does not know the three keys")
    l11b = re.sub(r"cfg=\d+", "cfg=#", l11)
    l12b = re.sub(r"cfg=\d+", "cfg=#", l12)
    ck(l11b == l12b, "with cfg= normalised the logs are identical")
    ck("uihook=0" not in l12, "UIHOOK=0 does not add the UI line")
    ck(m12.u32(UI_SITE) == 0xFC2FF2AD and m12.rd(UI_RELAY, 12) == b"\xff" * 12,
       "UIHOOK=0 touched neither the site nor the relay")
    ck(m11.writes == m12.writes, "explicit 0s: the store audit is identical")

    print()
    print(f"{H.CHECKS} checks, {H.FAILS} failed")
    if H.FAILS:
        print("FAIL")
        return 1
    print("PASS -- UIHOOK=UIQ=UITEST=0 is navv11 byte for byte (frames, log, patch words, stores, "
          "files); the UI hook touches nothing unless asked")
    return 0


if __name__ == "__main__":
    sys.exit(main())
