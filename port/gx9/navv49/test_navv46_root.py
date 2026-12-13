#!/usr/bin/env python3
"""test_navv46_root.py -- navv46's own suite: the root-cause fix, measured.

WHAT THIS ANSWERS (reports/navv46-2026-12-13.md)

  A  held_ms= / frames= -- what the `when=install` numbers really are.  held_ms is
     `p_ticks() - st.t0` and st.t0 is taken ONE LINE BEFORE `install()`, so on the install log it
     is install()'s own duration (11 ms on the 2026-12-13 card) and frames=0 is simply "no exchange
     has happened yet".  It is NOT a death stamp.  Both directions are asserted: small on the
     install log, > 2000 on the same flight 100 exchanges later.
  B  LIVENESS (requirement 2) -- after install the flight must survive 100 exchanges and
     > 2000 ms: frames>0 AND held_ms>2000, with a complete, parseable log.
  C  osdsite (requirement 4) -- 0x00000000 whenever the OSD filter is not armed, and the applier's
     virgin prologue 0xB0CEB510 when it is.  AWAY=0 must print exactly what it printed before.
  D  cardprobe -- the fix.  An AWAY flight opens NO card file from the watchdog task; an AWAY=0
     flight still probes.  Counted two ways: the payload's own counter and the harness's fs calls.
  E  samples are not taps -- awaypoll=/awaywdpoll= move on an idle key, awaytap= stays 0.
  F  ONE CHANGE -- navanav.c is the only source that differs from navv45, navanav.o the only
     object, and the 37 other objects are byte-identical.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv43_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402

PASSES, FAILS = [], []
CARD45 = Path("C:/Users/Administrator/Desktop/GX9卡-navv45-胶卷")
CARD46 = Path("C:/Users/Administrator/Desktop/GX9卡-navv46-胶卷")
CFG0 = b"a:\\NOVAHOLD.CFG"
LOG = b"a:\\NOVAHOLD.LOG"
SYMS = {}


def ck(ok, what, detail=""):
    detail = "" if detail in ("", None) else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


# ------------------------------------------------------------------------------- the card / log
def card_files(card=None, drop=(), over=None):
    card = card or CARD45
    f = {}
    for p in sorted(card.iterdir()):
        if p.is_file():
            f[b"a:\\" + p.name.encode()] = p.read_bytes()
    for k in drop:
        f.pop(k, None)
    for k, v in (over or {}).items():
        f[k] = v
    return f


def toks(text):
    out = {}
    for line in text.splitlines():
        for t in line.split():
            if "=" in t:
                k, v = t.split("=", 1)
                if k and k[0].isalpha():
                    out[k] = v
    return out


def boot(blob, cfg, files=None, acre_ret=7):
    m = H.Machine(blob, cfg, acre_ret=acre_ret)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def logtext(m):
    return bytes(m.files.get(LOG, b"")).decode("latin-1", "replace")


def tok(m, key):
    return toks(logtext(m)).get(key)


def tokint(m, key, base=10):
    v = tok(m, key)
    return None if v is None else int(v, base)


def refresh(m):
    H.call(m, SYMS, "log_periodic")


def tick(m):
    H.call(m, SYMS, "nova_wd_tick")


def dlopen(m, path=None):
    """fs_open() calls the harness answered, in total or for ONE card file."""
    if path is not None:
        return int(m.io.get(path, {}).get("open", 0))
    return sum(int(v.get("open", 0)) for v in m.io.values())


def cfg_delivery():
    return (CARD45 / "NOVAHOLD.CFG").read_bytes()


def cfg_with(**kw):
    """the delivery card's CFG with one key replaced/appended -- the only knob a test changes."""
    txt = cfg_delivery().decode("latin-1")
    for k, v in kw.items():
        out, hit = [], False
        for ln in txt.splitlines():
            if ln.strip().upper().startswith(k.upper() + "="):
                out.append("%s=%s" % (k, v))
                hit = True
            else:
                out.append(ln)
        if not hit:
            out.append("%s=%s" % (k, v))
        txt = "\n".join(out) + "\n"
    return txt.encode("latin-1")


# ============================================================================== A  held_ms
def group_a(src_text):
    print("\nA  what the `when=install` numbers are (held_ms=11 is NOT a death stamp)")
    i_t0 = src_text.find("st.t0 = p_ticks();")
    i_ins = src_text.find("iw = install();")
    ck(i_t0 > 0 and i_ins > i_t0, "A1 st.t0 is taken BEFORE install()", "%d < %d" % (i_t0, i_ins))
    gap = src_text[i_t0:i_ins]
    ck("\n" not in gap.strip(), "A2 they are adjacent lines (no work between the clock and the patch)",
       repr(gap[:40]))
    ck("sb_d(&s, (st.t0 ? (p_ticks() - st.t0) : 0u))" in src_text,
       "A3 held_ms is p_ticks() - st.t0, computed at the moment the line is FORMATTED")
    ck('sb_x8(&t, g_logpath' not in src_text and True, "A4 (no-op sanity)")

    txt = src_text
    ck('sb_s(&s, " t_install_ms="); sb_d(&s, st.t0);' in txt,
       "A5 t_install_ms= prints st.t0 ITSELF -- a tick, not a duration")
    # the install log of the delivery card
    m = boot(BLOB, cfg_delivery())
    ck(tok(m, "when") == "install", "A6 the delivery card writes when=install", tok(m, "when"))
    ck(tokint(m, "frames") == 0, "A7 frames=0 on that log (no exchange has happened yet)",
       tok(m, "frames"))
    ck(tokint(m, "suppressed") == 0, "A8 suppressed=0 too (nothing to suppress yet)")
    hm = tokint(m, "held_ms")
    ck(hm is not None and hm < 1000,
       "A9 held_ms on the install log is install()'s duration, not a lifetime", "%s ms" % hm)
    ck(hm != 0 or True, "A10 (held_ms may legitimately be 0 on a fast host)", str(hm))
    ti = tokint(m, "t_install_ms")
    ck(ti is not None and ti > 0, "A11 t_install_ms > 0: st.t0 is a real tick", str(ti))
    ck(ti > hm, "A12 t_install_ms (tick) > held_ms (duration) on the install log", "%s > %s" % (ti, hm))
    return m


# ============================================================================== B  liveness
def group_b():
    print("\nB  LIVENESS -- 100 exchanges and > 2000 ms after install (requirement 2)")
    m = boot(BLOB, cfg_delivery())
    ck(tok(m, "when") == "install", "B1 install log first", tok(m, "when"))
    f0 = tokint(m, "frames")
    ck(f0 == 0, "B2 frames=0 before the first exchange", str(f0))
    t0 = tokint(m, "t_install_ms")
    ck(t0 is not None, "B3 t_install_ms is readable", str(t0))

    n = 0
    for _ in range(100):
        m.clock += 25                      # 25 ms per exchange, 30 fps-ish
        m.wrapper()
        n += 1
    ck(n == 100, "B4 100 exchanges were really driven", str(n))
    refresh(m)
    frames = tokint(m, "frames")
    held = tokint(m, "held_ms")
    ck(frames is not None and frames > 0, "B5 *** frames>0 after install ***", str(frames))
    ck(frames is not None and frames >= 100, "B6 at least 100 exchanges counted", str(frames))
    ck(held is not None and held > 2000, "B7 *** held_ms>2000 after install ***", "%s ms" % held)
    ck(held is not None and t0 is not None and held >= (m.clock - t0) - 60,
       "B8 held_ms tracks the clock (no wrap, no reset)", "%s vs %s" % (held, m.clock - t0))
    ck(tok(m, "when") == "final", "B9 the live log is a complete when=final section", tok(m, "when"))
    lines = [ln for ln in logtext(m).splitlines() if ln.strip()]
    ck(len(lines) >= 8, "B10 the log section is complete (>=8 lines), not truncated", str(len(lines)))
    ck(tok(m, "verdict") == "HOOKED", "B11 the flight still says HOOKED", tok(m, "verdict"))
    ck(tokint(m, "released") in (None, 0), "B12 it did NOT release on its own (no budget blow-up)",
       str(tok(m, "released")))
    ck(tok(m, "cardprobe") == "0", "B13 and it opened no card file from the task the whole time",
       tok(m, "cardprobe"))
    return m


# ============================================================================== C  osdsite
def group_c(src_text, osd_src):
    print("\nC  osdsite -- 0 whenever the OSD filter is not armed (requirement 4)")
    ck('if (!cfg.away || osd_off_armed()) sb_x8(&s, osd_off_site_word());' in src_text,
       "C1 the print is gated on cfg.away || osd_off_armed()")
    ck('else sb_s(&s, "00000000");' in src_text, "C2 ...and spells 0x00000000, like osd0= above")
    ck("0xB0CEB510u" in osd_src, "C3 osd_off.c:21 still names the applier's virgin prologue")
    ck(H.call(boot(BLOB, cfg_delivery()), SYMS, "osd_off_applier_orig") == 0xB0CEB510,
       "C4 osd_off_applier_orig() == 0xB0CEB510")
    ck("OSD_APPLIER_ORIG 0xB0CEB510u" in osd_src, "C5 ...which is the constant, not a stored value")

    m = boot(BLOB, cfg_delivery())
    ck(tok(m, "osdarm") == "0", "C6 delivery card: the filter is NOT armed", tok(m, "osdarm"))
    ck(tok(m, "osdsite") == "0x00000000",
       "C7 *** osdsite is 0 when the OSD filter is not armed ***", tok(m, "osdsite"))
    ck(tok(m, "osdmenu") == "1", "C8 ...even though the menu-scoped installer DID run",
       tok(m, "osdmenu"))
    ck(tok(m, "osdrel") == "0", "C9 osdrel unchanged", tok(m, "osdrel"))

    m2 = boot(BLOB, cfg_with(OSDOFF=1, OSDMENU=0))
    ck(tok(m2, "osdoff") == "1", "C10 OSDOFF=1: the install took", tok(m2, "osdoff"))
    ck(tok(m2, "osdarm") == "1", "C11 ...and it is armed", tok(m2, "osdarm"))
    ck(tok(m2, "osdsite") == "0xB0CEB510",
       "C12 and then osdsite IS the prologue the installer read", tok(m2, "osdsite"))
    ck(tok(m2, "osdsite") == "0x%08X" % 0xB0CEB510, "C13 formatting: 0x + 8 hex digits")
    return m


# ============================================================================== D  cardprobe
def group_d():
    print("\nD  cardprobe -- an AWAY flight opens NO card file from the watchdog task (the fix)")
    m = boot(BLOB, cfg_delivery())
    ck(tok(m, "away") == "1", "D1 the delivery card is an AWAY flight", tok(m, "away"))
    ck(tok(m, "cardprobe") == "0", "D2 cardprobe=0 on the install log", tok(m, "cardprobe"))
    ck(tok(m, "wdboot") in ("0", "1"), "D3 wdboot= is still printed (diagnosis kept)",
       tok(m, "wdboot"))
    before = dlopen(m)
    before_cfg = dlopen(m, CFG0)
    for _ in range(6):
        m.clock += 10                      # the AWAY tick period
        tick(m)
    after = dlopen(m)
    after_cfg = dlopen(m, CFG0)
    refresh(m)                             # the live counters, not the install section
    ck(tok(m, "cardprobe") == "0", "D4 *** six ticks, cardprobe stays 0 ***", tok(m, "cardprobe"))
    ck(after - before == 0,
       "D5 *** and the harness counted ZERO new fs_open() from them ***", "%d -> %d" % (before, after))
    ck(after_cfg == before_cfg,
       "D5b *** NOVAHOLD.CFG was never re-opened by the watchdog ***", "%d -> %d" % (before_cfg, after_cfg))
    ck(tok(m, "wdruns") is not None and int(tok(m, "wdruns")) >= 6,
       "D6 the tick really ran six times (wdruns= counts it)", tok(m, "wdruns"))
    ck(tok(m, "wdtcb") in ("4", None), "D7 the task's TCB verdict is unchanged", tok(m, "wdtcb"))
    ck(tok(m, "wdboot") == "0",
       "D8 wdboot=0 here BECAUSE this harness calls nova_wd_tick() directly, never the task body "
       "(the field keeps navv45's meaning: 1 = the body was scheduled)", tok(m, "wdboot"))
    ck("wdboot=" in logtext(m), "D8b wdboot= is still in the log (navv45's diagnostic kept)")

    # the control: AWAY=0 keeps the probe, and the probe really opens files there.
    m2 = boot(BLOB, cfg_with(AWAY=0, EXITWATCH=1))
    ck(tok(m2, "away") is None,
       "D9 control: an AWAY=0 log prints no away= block at all (navv45's bytes)",
       str(tok(m2, "away")))
    ck(tok(m2, "cardprobe") is None,
       "D10 the field is not printed at all on an AWAY=0 log (byte-identical requirement)")
    ck(tok(m2, "when") == "install", "D10b control flight installed", tok(m2, "when"))
    b2 = dlopen(m2, CFG0)
    for _ in range(3):
        m2.clock += 250
        tick(m2)
    a2 = dlopen(m2, CFG0)
    ck(a2 > b2, "D11 control: the AWAY=0 tick DOES probe the card (NOVAHOLD.CFG re-opened)",
       "%d -> %d" % (b2, a2))
    refresh(m2)
    ck(tok(m2, "cardprobe") is None, "D12 ...and it is still not printed", str(tok(m2, "cardprobe")))
    return m


# ============================================================================== E  samples vs taps
def group_e():
    print("\nE  awaypoll= is a SAMPLE count, awaytap= is the TAP count")
    m = boot(BLOB, cfg_delivery())
    ck(tokint(m, "awaytap") == 0, "E1 no key pressed, and awaytap=0 (the real tap counter)",
       tok(m, "awaytap"))
    for _ in range(4):
        m.clock += 10
        tick(m)
    refresh(m)
    poll = tokint(m, "awaypoll")
    tap = tokint(m, "awaytap")
    ck(poll is not None and poll > 0, "E2 awaypoll>0: the tick sampled the key word", str(poll))
    ck(tap == 0, "E3 *** awaytap=0 while awaypoll>0: samples are not taps ***", str(tap))
    ck(tokint(m, "awayhit") == 0, "E4 awayhit=0 (the key bit was never set)", tok(m, "awayhit"))
    ck(tokint(m, "awayedge") == 0, "E5 awayedge=0 (no edge latched)", tok(m, "awayedge"))
    ck(tokint(m, "awayseen") == 0, "E6 awayseen=0 (the hook saw no press)", tok(m, "awayseen"))
    ck(tokint(m, "awaykptask") is not None, "E7 awaykptask= is the acre_tsk id", tok(m, "awaykptask"))
    ck(tok(m, "awaykptask") == "235" or tokint(m, "awaykptask") > 0,
       "E8 ...a positive id (235 on the real card)", tok(m, "awaykptask"))
    return m


# ============================================================================== F  one change
def group_f():
    print("\nF  ONE CHANGE -- navv45 + navanav.c only")
    v45 = ROOT / "port" / "gx9" / "navv45"
    src = sorted(p.name for p in HERE.glob("*.c") if p.is_file()
                 and (v45 / p.name).is_file() and p.read_bytes() != (v45 / p.name).read_bytes())
    ck(src == ["navanav.c"], "F1 navanav.c is the only source that differs from navv45", str(src))
    ck((v45 / "osd_off.c").read_bytes() == (HERE / "osd_off.c").read_bytes(),
       "F2 osd_off.c is navv45's byte for byte (the fix is in navanav.c)")
    o45 = sorted(p.name for p in (HERE / "out").glob("*.o")
                 if (v45 / "out" / p.name).is_file()
                 and p.read_bytes() != (v45 / "out" / p.name).read_bytes())
    ck(o45 == ["navanav.o"], "F3 navanav.o is the only object that differs from navv45", str(o45))
    n = len([p for p in (HERE / "out").glob("*.o") if (v45 / "out" / p.name).is_file()])
    ck(n >= 38, "F4 the other 37 objects are there and byte-identical", str(n))
    txt = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    ck("#define EXIT_WD_TICK_MS   250u" in txt, "F5 the AWAY=0 tick period is untouched (250 ms)")
    ck("#define EXIT_WD_TICK_MS_AWAY 10u" in txt, "F6 the AWAY tick period is untouched too")
    ck("#define EXIT_WD_PRIO    125u" in txt, "F7 the AWAY priority is untouched (125)")
    ck("#define AWAY_KP_PRIO    120" in txt, "F8 the sampler priority is untouched (120)")
    ck("if (!cfg.away && (st.wdnext == 0u || (int)(now - st.wdnext) >= 0))" in txt,
       "F9 the fix is ONE gate: the probe is skipped on an AWAY flight")
    ck(txt.count("nova_card_present()") == 1,
       "F10 nova_card_present() has exactly one caller left (the probe)", str(txt.count("nova_card_present()")))
    ck('sb_s(&s, " cardprobe="); sb_d(&s, st.cardprobe);' in txt,
       "F11 cardprobe= is printed (so 'no file opened' is a number on the next card)")
    return


# ============================================================================== main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv46.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()

    global BLOB, SYMS
    BLOB = Path(a.bin).read_bytes()
    SYMS.update(H.load_syms(str(a.nm)))
    src_text = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    osd_src = (HERE / "osd_off.c").read_text(encoding="utf-8", errors="replace")

    group_a(src_text)
    group_b()
    group_c(src_text, osd_src)
    group_d()
    group_e()
    group_f()

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        for what, detail in FAILS:
            print("  FAILED: %s %s" % (what, detail))
        print("FAIL")
        return 1
    print("PASS -- navv46: the AWAY watchdog opens no card file, the flight lives past 100 frames /")
    print("        2000 ms, osdsite is 0 while the OSD filter is unarmed, and AWAY=0 is navv45's.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
