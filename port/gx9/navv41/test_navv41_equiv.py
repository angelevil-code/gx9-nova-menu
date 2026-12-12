#!/usr/bin/env python3
"""test_navv41_equiv.py -- "AWAY=0" is navv40, byte for byte, in fourteen scenarios.

navv39 = navv31 + the pass-flight key sampler (the AWAY mode is navv31's).  The delivery rests on one property:

    with AWAY at its OFF value (and every other switch exactly as the card spells it), the flight
    is navv31's -- the same framebuffer, the same log bytes, the same firmware patch words, the
    same CPU stores, the same card files, the same file-I/O counters.

WHAT THIS PROVES, scenario by scenario
  E1  REAL=0, page 9 (the probe flight)
  E2  REAL=0, page 0, keys (DOWN/UP/SET/SET/BACK)
  E3  REAL=0, Fn2 (releases the hold)
  E4  REAL=1, camera page 10
  E5  REAL=1, a level-2 commit of a whitelisted page-9 row (a:\\NAVW10.LOG included)
  E6  budget expiry (FRAMES=3) -- navv39 must keep navv31's budget on a non-AWAY card
  E7  SAFE refusal (a:\\GX9SAFE.TXT planted)
  E8  IDGATE refusal (a foreign funnel word)
  E9  install refusal (the funnel's neighbour is not what we analysed)
  E10 the LITERAL all-off card (AWAY=0 AWAYKEY=0 AWAYDOT=0 spelled, plus navv31's switches)
  E11 LUTHOOK=1 LUTSTR=4 + a:\\NOVALUT.BIN -- the LUT engine path, including a fired apply
  E12 LUTPROBE=1 + a:\\NOVALUT.BIN -- the observe-only path
  E13 OSDOFF=1 -- the OSD plane path
  E14 EXITWATCH=1 + Fn2 -- the watchdog task + the release

Every scenario compares: the framebuffer (0x384000 B x the whole FB window), the log with the one
PER-IMAGE value masked (gxld= is each image's own GXLD size word), every firmware patch word, the
whole-space store audit (address+size, PC excluded: the two payloads have different layouts), the
card file set, every OUTPUT card file (log masked the same way) and the file-I/O counters.

PLUS
  X1  AWAY=0 prints no `away=` token anywhere (and neither does any E-scenario)
  X2  the three AWAY keys are the ONLY difference in the recognised-key count (+3 vs navv31 on a
      card that spells all of them; +1 when only AWAY=0 is spelled).  navv39's KEYPOLL is a
      recognised key too, and a card that does NOT spell it (the equivalence cards) is navv31's
      flight exactly; a card that DOES spell it only differs in the cfg= count and still creates no
      task while AWAY=0 (test_navv41_kp.py K1)
  X3  with LUTHOOK=1 the two apply sites hold the SAME patch word in both payloads, the trampoline
      is the same shape, and firing the patched branch writes the SAME section bytes and yields the
      SAME relay counters
  X4  a direct hook_swap() call with AWAY=0 suppresses exactly like navv31 (r0=1, *idx unchanged)

usage: python port/gx9/navv41/test_navv41_equiv.py \
           --bin port/gx9/navv41/out/navv41.sealed.bin --parent out/GX9LDR_NAVV31.BIN \
           --parent-nm port/gx9/navv31/out/navanav.nm.txt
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

import navv41_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP  # noqa: E402

PASSES, FAILS = [], []
SAFE_PATH = b"a:\\GX9SAFE.TXT"
LUT_PATH = b"a:\\NOVALUT.BIN"
LUT_SITE_A = 0x0403F31E
LUT_SITE_A_ORIG = 0xFB37F7FF
LUT_SITE_B = 0x0403F7B6
LUT_SITE_B_ORIG = 0xB8EBF7FF
LUT_STUB = 0x03E9F0EC
LUT_IMG0 = 0x0738D028
LUT_IMG1 = 0x0739D888
SEC_OFF = 0x14E4
NEW_TOKENS = ("away=", "awaystate=", "awaysw=", "apass=", "asupp=", "awayent=", "awayex=",
              "awaybad=", "awaylut=", "awaylutw=", "awaydot=", "awaydots=", "awaykey=", "osdskip=")


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    """a navv19-era card: not one navv26/navv39-only key (keeps cfg= out of the comparison)."""
    base = dict(FRAMES=20, HOLD=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def mask_text(text: str, mask_cfg: bool = False) -> list:
    out = []
    for ln in text.replace("\r", "").splitlines():
        ln = re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", ln)
        # navv41: `awaycfg=` is THE one deliberate log addition -- an unconditional, read-only echo
        # of cfg.away (navv40 printed the AWAY state only inside the AWAY block, so the flight that
        # lost AWAY=1 was indistinguishable from an AWAY=0 card).  It is REMOVED (not masked) here
        # and nowhere else, so the remaining text must be navv40's byte for byte: every other byte
        # of the log, the frame, the patch words, the store audit, the card files and the I/O
        # counters are still compared exactly.
        ln = re.sub(r" awaycfg=\d+", "", ln)
        if mask_cfg:
            ln = re.sub(r"cfg=\d+", "cfg=#", ln)
        out.append(ln)
    return out


def mask_file(data: bytes, mask_cfg: bool = False) -> bytes:
    out = re.sub(rb"gxld=0x[0-9a-fA-F]+", b"gxld=#", bytes(data))
    out = re.sub(rb" awaycfg=\d+", b"", out)                  # the one navv41 addition
    if mask_cfg:
        out = re.sub(rb"cfg=\d+", b"cfg=#", out)
    return out


def fly(payload, cfg, keys=(), files=None, plant=None):
    m = H.Machine(payload, cfg)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    T.write_key(m, 0)
    for addr, word in (plant or {}).items():
        m.uc.mem_write(addr, struct.pack("<I", word))
    m.start_audit()
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    for w in keys:
        T.write_key(m, w)
        m.wrapper()
        T.write_key(m, 0)
        m.wrapper()
    return m


def store_audit(m):
    """the whole-space store audit without the PC (the two payloads have different layouts)."""
    return [(w[0], w[1]) for w in (m.audit or [])]


def site_words(m):
    return m.site_words()


def scenario(tag, nave, parent, ca, cb, keys=(), files=None, plant=None, mask_cfg=False):
    print("\n%s" % tag)
    a = fly(nave, ca, keys, files, plant)
    b = fly(parent, cb, keys, files, plant)
    fa, fb = a.fb_after(), b.fb_after()
    if fa != fb:
        dif = next((k for k in range(min(len(fa), len(fb))) if fa[k] != fb[k]), -1)
    else:
        dif = -1
    ck(fa == fb, "%s: E1 the framebuffer window is byte-identical" % tag,
       "" if fa == fb else "first diff at 0x%X" % dif)
    ck(len(fa) == (0x0A200000 - 0x09A00000), "%s: E1 the frame really was captured" % tag,
       "%d B" % len(fa))
    ck(a.writes == b.writes, "%s: E4 the mirror-window store audit is identical (%d stores)"
       % (tag, len(a.writes)), "" if a.writes == b.writes else "%d vs %d"
       % (len(a.writes), len(b.writes)))
    aa, ab = store_audit(a), store_audit(b)
    ck(aa == ab, "%s: E4 the whole-space store audit is identical (%d stores)" % (tag, len(aa)),
       "" if aa == ab else "%d vs %d stores; first diff at %s" % (
           len(aa), len(ab), next((i for i, (x, y) in enumerate(zip(aa, ab)) if x != y), "-")))
    wa, wb = site_words(a), site_words(b)
    ck(wa == wb, "%s: E3 every firmware patch word is identical" % tag,
       str({k: (hex(wa[k]), hex(wb[k])) for k in wa if wa[k] != wb[k]})[:160])
    ck(a.io == b.io, "%s: E5 the file-I/O counters are identical" % tag,
       str({k: v for k, v in a.io.items() if b.io.get(k) != v})[:160])
    ck(sorted(a.files) == sorted(b.files), "%s: E5 the card file set is identical" % tag,
       str(sorted(set(a.files) ^ set(b.files)))[:160])
    outs = [p for p in a.files if p in b.files and p != b"a:\\NOVAHOLD.CFG"]
    bad = [p for p in outs if mask_file(a.files[p], mask_cfg) != mask_file(b.files[p], mask_cfg)]
    ck(not bad, "%s: E5 every OUTPUT card file is byte-identical (log gxld= masked)" % tag,
       [p.decode() for p in bad])
    la, lb = mask_text(a.logtext(), mask_cfg), mask_text(b.logtext(), mask_cfg)
    if tag.startswith("E1"):
        # the RAW logs (before any masking): navv41 must carry the echo, navv40 must not
        ck("awaycfg=" in a.logtext() and "awaycfg=" not in b.logtext(),
           "X5: navv41 adds exactly ONE log token (awaycfg=); navv40 has none", "navv41 only")
        ck(la == lb, "X5: with that one token removed the log is navv40's, byte for byte")
    ck(la == lb, "%s: E2 the log is identical after masking gxld=" % tag,
       "" if la == lb else "first differing line: %r vs %r"
       % (next((x for x, y in zip(la, lb) if x != y), None),
          next((y for x, y in zip(la, lb) if x != y), None)))
    badtok = [t for t in NEW_TOKENS if t in a.logtext()]
    ck(not badtok, "%s: X1 no navv39-only log token is printed" % tag, str(badtok))
    return a, b


def cfg_count(text):
    mm = re.search(r"cfg=(\d+)", text)
    return int(mm.group(1)) if mm else -1


def section_bytes(m, img):
    return bytes(m.uc.mem_read(img + SEC_OFF, 0xB78))


def fire_apply(m, sec_addr, lr_ret):
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP)
    uc.reg_write(UC_ARM_REG_R0, sec_addr)
    uc.reg_write(UC_ARM_REG_LR, lr_ret)
    uc.emu_start(LUT_STUB | 1, lr_ret & ~1, count=2_000_000)
    return uc.reg_read(UC_ARM_REG_PC)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv41.sealed.bin"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV40.BIN"))
    ap.add_argument("--parent-nm", default=str(ROOT / "port" / "gx9" / "navv40" / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    nave = Path(a.bin).read_bytes()
    parent = Path(a.parent).read_bytes()
    ck(nave[:4] == b"GXLD" and parent[:4] == b"GXLD", "both images are GXLD payloads")
    ck(len(parent) > 260000, "the parent image is the released navv40 (%d B)" % len(parent))
    lutbin = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()
    ck(len(lutbin) == 2948, "the inverted NOVALUT.BIN is the 2948 B test table", len(lutbin))

    # ---- E1..E9: nine navv19-era flights (no navv26/navv39-only key on the card) -----------
    cfg = cfg_of()
    m1, _ = scenario("E1 REAL=0 probe (page 9)", nave, parent, cfg, cfg)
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

    print("\nE6 budget expiry (FRAMES=3) -- AWAY must not disturb the budget of a normal card")
    c = cfg_of(FRAMES=3, REAL=1, PAGE=9, SEL=6)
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
    c = cfg_of(IDGATE=1)
    a8, b8 = scenario("E8 IDGATE refusal", nave, parent, c, c, plant={H.FUNNEL: 0x11111111})
    ck(H.tok(a8, "verdict") == "REFUSE", "E8: a foreign site word is refused",
       H.tok(a8, "verdict"))
    ck(a8.u32(H.FUNNEL) == 0x11111111 and b8.u32(H.FUNNEL) == 0x11111111,
       "E8: and neither image writes over it")

    print("\nE9 install refusal (the funnel's neighbour is not what we analysed)")
    c = cfg_of(REAL=0)
    a9, b9 = scenario("E9 install refusal", nave, parent, c, c, plant={H.FUNNEL - 6: 0x00000000})
    ck(H.tok(a9, "verdict") == H.tok(b9, "verdict") == "REFUSE",
       "E9: both refuse the flight", "%s/%s" % (H.tok(a9, "verdict"), H.tok(b9, "verdict")))

    # ---- E10: the LITERAL all-off card -----------------------------------------------------
    print("\nE10 the LITERAL all-off card (navv31's ten switches + navv39's three)")
    off = dict(REAL=0, LUTHOOK=0, LUTPROBE=0, LUTSTR=0, SUBMIT_GUARD=0, GUARD_WIN=1,
               GUARD_MEASURE=0, PSTYLE_PROBE=0, PSTYLE_ITEM="0x001F", PSTYLE_VALUE="0x0000",
               UNINSTALL=0)
    ca = cfg_of(**off)
    a10, b10 = scenario("E10 all-off card", nave, parent, ca, ca, mask_cfg=True)
    ca3 = cfg_of(AWAY=0, AWAYKEY=0, AWAYDOT=0, **off)
    a10c, _ = scenario("E10b all-off + the three new keys", nave, parent, ca3, ca3, mask_cfg=True)
    na, nb = cfg_count(a10.logtext()), cfg_count(b10.logtext())
    ck(na == nb, "E10: without the three new keys the recognised-key count is navv31's",
       "%d vs %d" % (na, nb))
    ck(cfg_count(a10c.logtext()) == na + 3,
       "E10b: AWAY + AWAYKEY + AWAYDOT are exactly three more recognised keys",
       "%d vs %d" % (cfg_count(a10c.logtext()), na))

    # ---- E11/E12: the LUT paths ------------------------------------------------------------
    print("\nE11 LUTHOOK=1 LUTSTR=4 + NOVALUT.BIN -- the engine path (both apply sites)")
    c = cfg_of(LUTHOOK=1, LUTSTR=4)
    a11, b11 = scenario("E11 LUT engine", nave, parent, c, c, files={LUT_PATH: lutbin})
    ck(a11.u32(LUT_SITE_A) == b11.u32(LUT_SITE_A) != LUT_SITE_A_ORIG,
       "E11: both images patch apply site A with the same word", hex(a11.u32(LUT_SITE_A)))
    ck(a11.u32(LUT_SITE_B) == b11.u32(LUT_SITE_B) != LUT_SITE_B_ORIG,
       "E11: both images patch apply site B with the same word", hex(a11.u32(LUT_SITE_B)))
    wa8 = struct.unpack("<II", bytes(a11.uc.mem_read(LUT_STUB, 8)))
    wb8 = struct.unpack("<II", bytes(b11.uc.mem_read(LUT_STUB, 8)))
    ck(wa8[0] == wb8[0] == 0xF000F8DF,
       "E11: both trampolines are 'ldr.w pc,[pc,#0]'", "%08x/%08x" % (wa8[0], wb8[0]))
    ck(wa8[1] != wb8[1] and (wa8[1] & 1) and (wb8[1] & 1),
       "E11: each literal points into its OWN payload (Thumb), so the addresses differ",
       "%08x/%08x" % (wa8[1], wb8[1]))
    ck(section_bytes(a11, LUT_IMG0) == section_bytes(b11, LUT_IMG0) and
       section_bytes(a11, LUT_IMG1) == section_bytes(b11, LUT_IMG1),
       "E11: neither image wrote a LUT section byte of the card (LUT off until the menu says on)")
    for m in (a11, b11):
        m.uc.mem_write(0x0403E990, b"\x70\x47")            # the firmware apply stands in as bx lr
    fa = fire_apply(a11, LUT_IMG1 + SEC_OFF, 0x0403F322)
    fb = fire_apply(b11, LUT_IMG1 + SEC_OFF, 0x0403F322)
    ck(fa == fb == 0x0403F322, "E11: both relays return to 0x0403F322", "%x/%x" % (fa, fb))
    ck(section_bytes(a11, LUT_IMG1) == section_bytes(b11, LUT_IMG1),
       "E11: firing the patched branch writes identical section bytes")
    ck(H.tok(a11, "lutf") == H.tok(b11, "lutf") and H.tok(a11, "apbl") == H.tok(b11, "apbl"),
       "E11: the relay counters agree", "%s/%s vs %s/%s" % (H.tok(a11, "lutf"),
                                                            H.tok(a11, "apbl"),
                                                            H.tok(b11, "lutf"),
                                                            H.tok(b11, "apbl")))

    print("\nE12 LUTPROBE=1 + NOVALUT.BIN -- the observe-only path")
    c = cfg_of(LUTPROBE=1, LUTSTR=4)
    a12, b12 = scenario("E12 LUT probe", nave, parent, c, c, files={LUT_PATH: lutbin})
    ck(section_bytes(a12, LUT_IMG1) == section_bytes(b12, LUT_IMG1),
       "E12: neither image wrote the section (observer)")
    ck(H.tok(a12, "lutobs") == "1" and H.tok(b12, "lutobs") == "1",
       "E12: both logs say lutobs=1")

    # ---- E13/E14: the OSD plane and the watchdog -------------------------------------------
    print("\nE13 OSDOFF=1 -- the OSD plane path")
    c = cfg_of(OSDOFF=1)
    scenario("E13 OSDOFF", nave, parent, c, c, [T.M_SET, 0, T.M_BACK])

    print("\nE14 EXITWATCH=1 + Fn2 -- the watchdog task and the release")
    c = cfg_of(EXITWATCH=1)
    a14, b14 = scenario("E14 watchdog+Fn2", nave, parent, c, c, [T.M_BACK, 0])
    ck(len(a14.acre) == len(b14.acre) == 1, "E14: both created exactly one kernel task",
       "%d/%d" % (len(a14.acre), len(b14.acre)))
    ta = a14.acre[0]["words"] if a14.acre else ()
    tb = b14.acre[0]["words"] if b14.acre else ()
    ck(len(ta) == len(tb) == 6 and ta[0] == tb[0] == 2 and ta[1] == tb[1] == 0
       and ta[3] == tb[3] == 200 and ta[4] == tb[4] == 4096,
       "E14: the T_CTSK has the same shape (TA_ACT / exinf 0 / priority 200 / 4 KiB stack)",
       str([hex(x) for x in ta]))

    # ---- X4: a direct hook_swap() call with AWAY=0 suppresses like navv31 --------------------
    print("\nX4 hook_swap() with AWAY=0 suppresses exactly like navv31")
    msyms = H.load_syms(str(HERE / "out" / "navanav.nm.txt"))
    psyms = H.load_syms(a.parent_nm) if Path(a.parent_nm).exists() else None
    ck(psyms is not None, "X4: the parent's own symbol table is available (hook_swap moved)",
       a.parent_nm)
    for tag, blob, other, sy in (("navv41", nave, parent, msyms),
                                ("navv40", parent, nave, psyms)):
        m = fly(blob, cfg)
        rec = int(H.tok(m, "rec"), 16)
        surf = m.u32(rec + 0x04)
        scratch = H.H.STACK_TOP - 0x100
        m.uc.mem_write(scratch, struct.pack("<I", 0x5A5A5A5A))
        if sy is None:
            print("  [SKIP] %s: no symbol table, the direct hook_swap() call is not compared" % tag)
            continue
        r0 = H.call(m, sy, "hook_swap", surf, scratch)
        got = struct.unpack("<I", bytes(m.uc.mem_read(scratch, 4)))[0]
        ck(r0 == 1, "%s: hook_swap() returns 1 (suppress)" % tag, r0)
        ck(got == m.u16(rec + 0x0E) or (got & 0xFFFF) == m.u16(rec + 0x0E),
           "%s: it wrote the record's own index back (the freeze)" % tag,
           "0x%08X vs idx %d" % (got, m.u16(rec + 0x0E)))

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: with AWAY=0 a navv41 flight is the navv40 flight byte for byte "
          "(frame, log, patch words, stores, card files, I/O counters) in fourteen scenarios, and "
          "the three new keys cost nothing but cfg=." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
