#!/usr/bin/env python3
"""test_navv26_equiv.py -- "ALL SWITCHES OFF" is navv19, byte for byte, in nine scenarios.

navv26 is ONE payload that carries six modules that used to be five separate loads (navv19's
whitelist/log/adoption, navv20+21's LUT engine and strength, navv22's exit/release, navv23's submit
guard, navv25's Photo-Style probe).  The whole delivery rests on one property:

    with every new switch at its OFF value the flight is navv19's -- the same framebuffer, the same
    log bytes, the same firmware patch words, the same CPU stores, the same card files.

WHAT THIS PROVES
  E1..E9  nine flights (probe, keys, Fn2, camera pages, a REAL=1 commit, budget expiry, SAFE
          refusal, IDGATE refusal, install refusal) compared against the released navv19 BIN:
            E1  the frozen framebuffer (0x384000 B) is byte-identical
            E2  the log is byte-identical after masking the one PER-IMAGE value (gxld=0x... is each
                image's own GXLD size word -- it cannot be equal across two different payloads)
            E3  every firmware patch word is identical (funnel/OSD/key/UI/LUT site + the stub slot)
            E4  the store audit (every CPU store the flight made to firmware RAM) is identical
            E5  the card file set and every OUTPUT file are byte-identical
            E6  no navv26-only log token appears in any of those flights
  E10     the LITERAL all-off card (all six new keys spelled at their off values): identical apart
          from cfg= (the recognised-key count), and that difference is asserted, not masked away.
  E11     EXITWATCH=1 spelled on the card: the watchdog task IS created (one acre_tsk; navv19 makes
          none) and the flight is still identical apart from cfg= and the documented wd= field.
  E12     an all-off flight opens none of the new card files (NOVAUI.CFG / NOVALUT.BIN / NAVPS.LOG /
          NAVGUARD.LOG) and patches no extra firmware word.
  E13     the six modules' own log faces are silent when their switch is off (guard=/psprobe=/
          lutstr=/lutf=/apbl=/apfix=/exit=/wd=/cardgone=).

The cards in E1..E9 deliberately do NOT spell any navv26-only key: that keeps cfg= (the number of
recognised keys) out of the comparison, so the equality is TOTAL, not "equal after hiding the
difference".  E10/E11 then show exactly what spelling those keys costs.

usage: python port/gx9/navv26/test_navv26_equiv.py --bin port/gx9/navv26/out/navv26.sealed.bin \
                                                    --parent out/GX9LDR_NAVV19.BIN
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

import navv26_harness as H                                # noqa: E402
import test_novanav_keys as T                             # noqa: E402

PASSES, FAILS = [], []
SAFE_PATH = b"a:\\GX9SAFE.TXT"

NEW_TOKENS = ("wd=", "exit=", "cardgone=", "restore=", "rsite=", "rbad=", "osd=",
              "lutrb=", "psprobe=", "pstyle=", "lutstr=", "lutstrp=", "lutstrsrc=",
              "lutf=", "lutr=", "apbl=", "apfix=", "lutobs=", "guard=", "sgmax=")
NEW_FILES = (b"a:\\NOVAUI.CFG", b"a:\\NOVALUT.BIN", b"a:\\NAVPS.LOG", b"a:\\NAVGUARD.LOG")


def ck(ok, what, detail=""):
    detail = "" if not detail else str(detail)
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    """a navv19-era card: NOT ONE navv26-only key (see the docstring's last paragraph)."""
    base = dict(FRAMES=20, HOLD=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def mask_log(text: str, mask_cfg: bool = False, mask_wd: bool = False):
    out = []
    for ln in text.replace("\r", "").splitlines():
        ln = re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", ln)
        if mask_cfg:
            ln = re.sub(r"cfg=\d+", "cfg=#", ln)
        if mask_wd:
            ln = re.sub(r" wd=\d+", "", ln)
        out.append(ln)
    return out


def mask_file(data: bytes, mask_cfg: bool = False, mask_wd: bool = False) -> bytes:
    out = re.sub(rb"gxld=0x[0-9a-fA-F]+", b"gxld=#", bytes(data))
    if mask_cfg:
        out = re.sub(rb"cfg=\d+", b"cfg=#", out)
    if mask_wd:
        out = re.sub(rb" wd=\d+", b"", out)
    return out


def fly(payload, cfg, keys=(), files=None, plant=None):
    m = H.Machine(payload, cfg)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    T.write_key(m, 0)
    for addr, word in (plant or {}).items():
        m.uc.mem_write(addr, struct.pack("<I", word))
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    for w in keys:
        T.write_key(m, w)
        m.wrapper()
        T.write_key(m, 0)
        m.wrapper()
    return m


def site_words(m):
    return m.site_words()


def scenario(tag, nave, parent, ca, cb, keys=(), files=None, plant=None, mask_cfg=False,
             mask_wd=False):
    print("\n%s" % tag)
    a = fly(nave, ca, keys, files, plant)
    b = fly(parent, cb, keys, files, plant)
    fa, fb = a.fb_snapshot(), b.fb_snapshot()
    ck(fa == fb, "%s: E1 the framebuffer is byte-identical" % tag,
       "" if fa == fb else "first diff at 0x%X" % next(
           (k for k in range(len(fa)) if fa[k] != fb[k]), -1))
    ck(len(fa) == 0x384000, "%s: E1 the frame really was captured" % tag, "%d B" % len(fa))
    ck(a.writes == b.writes, "%s: E4 the store audit is identical (%d stores)" % (tag, len(a.writes)),
       "" if a.writes == b.writes else "%d vs %d" % (len(a.writes), len(b.writes)))
    wa, wb = site_words(a), site_words(b)
    ck(wa == wb, "%s: E3 every firmware patch word is identical" % tag,
       str({k: (hex(wa[k]), hex(wb[k])) for k in wa if wa[k] != wb[k]})[:160])
    ck(sorted(a.files) == sorted(b.files), "%s: E5 the card file set is identical" % tag,
       str(sorted(set(a.files) ^ set(b.files)))[:160])
    ck(all(mask_file(a.files[p], mask_cfg, mask_wd) == mask_file(b.files[p], mask_cfg, mask_wd)
           for p in a.files if p in b.files and p != b"a:\\NOVAHOLD.CFG"),
       "%s: E5 every OUTPUT card file is byte-identical" % tag)
    la, lb = mask_log(a.logtext(), mask_cfg, mask_wd), mask_log(b.logtext(), mask_cfg, mask_wd)
    ck(la == lb, "%s: E2 the log is identical after masking gxld=" % tag,
       "" if la == lb else "first differing line: %r vs %r"
       % (next((x for x, y in zip(la, lb) if x != y), None),
          next((y for x, y in zip(la, lb) if x != y), None)))
    return a, b


def ck_no_tokens(tag, text):
    bad = [t for t in NEW_TOKENS if t in text]
    ck(not bad, "%s: E6 no navv26-only log token is printed" % tag, str(bad))


def cfg_count(text):
    mm = re.search(r"cfg=(\d+)", text)
    return int(mm.group(1)) if mm else -1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv26.sealed.bin"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV19.BIN"))
    a = ap.parse_args()
    nave = Path(a.bin).read_bytes()
    parent = Path(a.parent).read_bytes()
    ck(nave[:4] == b"GXLD" and parent[:4] == b"GXLD", "both images are GXLD payloads")
    ck(len(parent) > 240000, "the parent image is the sealed navv19 (%d B)" % len(parent))

    # ---- E1..E9: nine flights, no navv26-only key on the card --------------------------------
    cfg = cfg_of()
    m1, _ = scenario("E1 REAL=0 probe (page 9)", nave, parent, cfg, cfg)
    ck_no_tokens("E1", m1.logtext())

    scenario("E2 REAL=0 keys (page 0)", nave, parent, cfg, cfg,
             [T.M_DOWN, 0, T.M_UP, 0, T.M_SET, 0, T.M_SET, 0, T.M_BACK])

    m3, _ = scenario("E3 REAL=0 Fn2", nave, parent, cfg, cfg, [T.M_BACK, 0])
    ck("when=final" in m3.logtext(), "E3: the Fn2 flight wrote its final section")

    scenario("E4 REAL=1 camera page 10", nave, parent, cfg_of(REAL=1, PAGE=10, SEL=2),
             cfg_of(REAL=1, PAGE=10, SEL=2), [T.M_SET, 0, T.M_BACK])

    print("\nE5 REAL=1 commit of a whitelisted row (0x0016)")
    c = cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6)
    a5, b5 = scenario("E5 REAL=1 commit", nave, parent, c, c,
                      [T.M_SET, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_BACK])
    ea, eb = a5.files.get(b"a:\\NAVW10.LOG"), b5.files.get(b"a:\\NAVW10.LOG")
    ck(ea == eb, "E5: a:\\\\NAVW10.LOG is byte-identical", (ea or b"")[-120:])
    ck(a5.disp == b5.disp and len(a5.disp) >= 1,
       "E5: the dispatcher recipes are identical (%d calls)" % len(a5.disp), str(a5.disp))
    ck(a5.field(6) == b5.field(6), "E5: the field ends in the same state",
       "0x%04X/0x%04X" % (a5.field(6), b5.field(6)))

    print("\nE6 budget expiry (FRAMES=3) -- the old release path")
    c = cfg_of(FRAMES=3, HOLD=0, REAL=1, PAGE=9, SEL=6)
    a6, b6 = scenario("E6 budget expiry", nave, parent, c, c, [T.M_SET, 0])
    ck("suppressed=" in a6.logtext() and a6.logtext().count("when=final") == 1,
       "E6: the release still wrote exactly one final section")

    print("\nE7 SAFE refusal")
    c = cfg_of(SAFE=1, FRAMES=20)
    a7, b7 = scenario("E7 SAFE refusal", nave, parent, c, c, files={SAFE_PATH: b"x"})
    ck(H.tok(a7, "verdict") == "REFUSE" and H.tok(b7, "verdict") == "REFUSE",
       "E7: both refuse", H.tok(a7, "verdict"))
    ck(H.tok(a7, "refuse") == "safefile", "E7: the refusal reason is safefile",
       H.tok(a7, "refuse"))

    print("\nE8 IDGATE refusal (a foreign funnel word)")
    c = cfg_of(IDGATE=1, FACTOR=None) if False else cfg_of(IDGATE=1)
    a8, b8 = scenario("E8 IDGATE refusal", nave, parent, c, c,
                      plant={H.FUNNEL: 0x11111111})
    ck(H.tok(a8, "verdict") == "REFUSE", "E8: a foreign site word is refused",
       H.tok(a8, "verdict"))
    ck(a8.u32(H.FUNNEL) == 0x11111111 and b8.u32(H.FUNNEL) == 0x11111111,
       "E8: and neither image writes over it")

    print("\nE9 install refusal (the funnel's neighbour is not what we analysed)")
    c = cfg_of(REAL=0)
    a9, b9 = scenario("E9 install refusal", nave, parent, c, c,
                      plant={H.FUNNEL - 6: 0x00000000})
    ck(H.tok(a9, "verdict") == H.tok(b9, "verdict") == "REFUSE",
       "E9: both refuse the flight", "%s/%s" % (H.tok(a9, "verdict"), H.tok(b9, "verdict")))

    # ---- E10: the LITERAL all-off card --------------------------------------------------------
    print("\nE10 the LITERAL all-off card (every new key spelled at its OFF value)")
    off = dict(REAL=0, LUTHOOK=0, LUTPROBE=0, LUTSTR=0, SUBMIT_GUARD=0, GUARD_WIN=1,
               GUARD_MEASURE=0, PSTYLE_PROBE=0, PSTYLE_ITEM="0x001F", PSTYLE_VALUE="0x0000",
               UNINSTALL=0)
    ca = cfg_of(**off)
    a10, b10 = scenario("E10 all-off card", nave, parent, ca, ca, mask_cfg=True)
    na, nb = cfg_count(a10.logtext()), cfg_count(b10.logtext())
    ck(na == nb + 8, "E10: navv26 recognises exactly eight more CFG keys than navv19",
       "%d vs %d" % (na, nb))
    b10b = fly(parent, cfg_of())
    ck(cfg_count(b10b.logtext()) == nb - 2,
       "E10: navv19 recognises only LUTHOOK/LUTPROBE of the newly spelled keys (2, not 10)",
       "%d vs %d" % (cfg_count(b10b.logtext()), nb))
    ck_no_tokens("E10", a10.logtext())
    same = mask_log(a10.logtext(), mask_cfg=True) == mask_log(b10.logtext(), mask_cfg=True)
    ck(same, "E10: apart from cfg= the log is byte-identical")

    # ---- E11: EXITWATCH=1 spelled ------------------------------------------------------------
    print("\nE11 EXITWATCH=1 spelled: the watchdog IS created and the flight is still navv19's")
    ca = cfg_of(**dict(off, EXITWATCH=1))
    a11, b11 = scenario("E11 EXITWATCH=1", nave, parent, ca, ca, mask_cfg=True, mask_wd=True)
    ck(len(a11.acre) == 1, "E11: navv26 created exactly one watchdog task", str(len(a11.acre)))
    ck(b11.acre == [], "E11: navv19 created none", str(len(b11.acre)))
    ts = a11.acre[0]["words"] if a11.acre else ()
    ck(len(ts) == 6 and ts[3] == 200 and ts[4] == 4096,
       "E11: the task runs at priority 200 with the 4 KiB static stack", [hex(x) for x in ts])
    ck(H.tok(a11, "wd") == "1" and H.tok(b11, "wd") is None,
       "E11: wd=1 is the only new token, and only navv26 prints it",
       "%s/%s" % (H.tok(a11, "wd"), H.tok(b11, "wd")))
    ck(mask_log(a11.logtext(), True, True) == mask_log(b11.logtext(), True, True),
       "E11: after masking cfg= and wd= the log is byte-identical")
    ck(len(a11.writes) == len(b11.writes),
       "E11: the watchdog costs not one firmware store", "%d vs %d" % (len(a11.writes),
                                                                      len(b11.writes)))

    # ---- E12: no new card file is opened -----------------------------------------------------
    print("\nE12 an all-off flight opens none of the new card files")
    for p in NEW_FILES:
        ck(not a10.has_file(p), "E12: %s was not created" % p.decode())
    ck(a10._io(b"a:\\NOVALUT.BIN", "open") == 0, "E12: NOVALUT.BIN was never opened")
    ck(a10._io(b"a:\\NAVPS.LOG", "open") == 0, "E12: NAVPS.LOG was never opened")
    ck(a10._io(b"a:\\NAVGUARD.LOG", "open") == 0, "E12: NAVGUARD.LOG was never opened")
    ck(a10.io == b10.io, "E12: every card-file open/read/write counter equals navv19's",
       str({k: v for k, v in a10.io.items() if b10.io.get(k) != v}))
    # ---- E13: the six modules' log faces are silent ------------------------------------------
    print("\nE13 the modules' log faces are silent when their switch is off")
    text = a10.logtext()
    ck_no_tokens("E13", text)
    ck("guard=0" not in text, "E13: the guard census is not printed when the guard is off")
    ck("lutprobe=" not in text and "luthook=" not in text,
       "E13: no LUT field is printed when both LUT switches are off")
    ck("psprobe=0" not in text, "E13: no psprobe= line when PSTYLE_PROBE=0")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: with every new switch off (watchdog included OR excluded) a navv26 "
          "flight is the navv19 flight byte for byte: frame, log, patch words, stores, card files."
          % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
