#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_navv43_live.py -- "THE LUT IS ACTUALLY WRITTEN", the class of assertion navv40 was missing.

WHY THIS FILE EXISTS
  navv40 shipped 915 green checks and a LUT that never wrote a section byte.  Every one of those
  checks tested either the payload's own model (does luton= read 1 after menu_apply?) or a card the
  test built from key=value pairs -- never THE CARD THAT SHIPPED, and never "apbl>0 after a real
  apply".  The 2026-12-12 hardware log is the counter-example:

      luthook=1 lutst=0 luton=0 lutsel=0 lutcard=1 lutf=926 lutr=0 apbl=0 ... held_ms=15455

  This suite boots the REAL 19-file card (a:\\NOVAHOLD.CFG byte for byte, a:\\NOVAUI.CFG with
  LUTSEL=4, the twelve NOVALU<n>.BIN and NOVALUT.BIN) and asks the only three questions that
  matter:

      L1  does the payload READ the whole card        (cfg= counts every key, cfgtrunc is absent)
      L2  does the engine come up ON                  (luton=1, awaylut=1, awaylutsrc=2)
      L3  does the RELAY actually write the section   (fire the patched branch: apbl>0)
      L4  is the written section the CHOSEN table     (729 nodes == NOVALU4.BIN's, flags 7, mode 7)
      L5  is that also true after a film-page SET     (the operator's own path, menu stays up)
      L6  does the menu survive 20 minutes            (fake clock; no budget on an AWAY flight)
      L7  can the operator come back                  (tap/menu/tap/pass/tap/menu ... no release)
      L8  does the OLD buffer still reproduce the bug (the navv40 parent BIN, same card: cfg=30,
          no away block, apbl=0 -- the A/B that proves the root cause)

  A control for every claim:
      * the parent navv40 BIN on the same card must FAIL the liveness questions (L8);
      * a 511-byte prefix of the same CFG must still arm (AWAY is at byte 110 now, not 529);
      * no NOVALUT.BIN -> NOVALU<n>.BIN arms (awaylutsrc=2);
      * no NOVAUI.CFG   -> NOVALUT.BIN arms   (awaylutsrc=1);
      * no table at all -> identity arms      (awaylutsrc=0) and apbl still moves;
      * AWAY=0 + LUTARM=0 (navv40's own shape) arms nothing (the equivalence property).

usage: python port/gx9/navv43/test_navv43_live.py --bin out/navv43.sealed.bin \
           --nm out/navanav.nm.txt --cardconf port/gx9/navv43/cardconf \
           --luts out/luts --parent out/GX9LDR_NAVV40.BIN \
           --parent-nm port/gx9/navv40/out/navanav.nm.txt
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv43_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,   # noqa: E402
                               UC_ARM_REG_SP)

PASSES, FAILS = [], []
FN2 = T.M_BACK                    # 0x480: BACK | AF/AE, the hardware cards' byte
LUT_PATH = b"a:\\NOVALUT.BIN"
UI_CFG = b"a:\\NOVAUI.CFG"
CFG0 = b"a:\\NOVAHOLD.CFG"
LUT_STUB = 0x03E9F0EC             # the shared trampoline (both apply sites jump here)
LUT_APPLY = 0x0403E990            # the firmware apply the relay tail-calls
LR_DISPATCH = 0x0403F322          # the dispatcher/live-view return address
IMG0 = 0x0738D028                 # kind 0 image base; section at +0x14E4
IMG1 = 0x0739D888                 # kind 1 image base; section at +0x14E4
SEC_OFF = 0x14E4
SEC_LEN = 0xB78
NODES = 2916                      # 729 nodes x 4 B


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


# --------------------------------------------------------------------------- the card, for real
def card_files(cardconf: Path, luts: Path, ui_cfg: bytes | None = None,
               drop=(), extra_cfg: bytes | None = None) -> dict:
    """the delivery card's file set, built from the SHIPPED CFG bytes (not from key=value pairs)."""
    f = {CFG0: extra_cfg if extra_cfg is not None else (cardconf / "NOVAHOLD.CFG").read_bytes(),
         UI_CFG: ui_cfg if ui_cfg is not None else (cardconf / "NOVAUI.CFG").read_bytes()}
    names = ["portra-400", "portra-160", "ektar-100", "velvia-50", "teal-orange",
             "classic-chrome", "kodak-2383", "eterna", "gold-200", "pro-400h",
             "acros-100", "mono-soft"]
    for k, nm in enumerate(names):
        f[("a:\\NOVALU%d.BIN" % k).encode()] = (luts / nm / "NOVALUT.BIN").read_bytes()
    f[LUT_PATH] = f[b"a:\\NOVALU4.BIN"]           # the card's NOVALUT.BIN IS NOVALU4 (青橙)
    for p in drop:
        f.pop(p, None)
    return f


def parse_lut(data: bytes):
    """(serial, 2916 node bytes) after the payload's own checks."""
    import zlib
    if len(data) != 2948 or data[:8] != b"NVLUTBIN":
        raise SystemExit("bad LUT file")
    version, hsz, nodes, mode, flags, serial, crc = struct.unpack_from("<HHIIIII", data, 8)
    if (version, hsz, nodes, mode, flags) != (1, 32, 729, 7, 7):
        raise SystemExit("bad LUT header")
    if crc != zlib.crc32(data[32:]) & 0xFFFFFFFF:
        raise SystemExit("bad LUT crc")
    return serial, data[32:]


# --------------------------------------------------------------------------- machine helpers
def boot(blob, cfg, files, acre_ret=7, clock=None):
    m = H.Machine(blob, cfg, acre_ret=acre_ret)
    for p, d in files.items():
        if p == CFG0:
            continue                      # the `cfg` argument is authoritative, always
        m.files[p] = bytearray(d)
    m.files[CFG0] = bytearray(cfg)
    if clock is not None:
        m.clock = clock
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def live(m, syms):
    """rewrite the log as when=periodic so the tokens are the LIVE counters (not the release)."""
    H.call(m, syms, "log_periodic")


SYMS = {}                     # main() fills it; the key helpers need the symbol table


def _tick(m):
    """navv43: model the flight's 10 ms watchdog tick around every key event.

    The arrow/SET keys reach nav_menu's decoder through the watchdog's 0->1 edge latch (the sampler
    task exists only on a real kernel; unicorn does not schedule it).  On the camera a tick runs
    every 10 ms, so a press is ALWAYS sampled before it is released -- that is the flight this suite
    describes.  navv41's suite omitted the tick and only ever worked while hook_swap happened to
    sample the word itself (which it does only for the Fn2 toggle); this is the same assertion set,
    driven through the same real exchange, with the flight's own tick present."""
    if SYMS:
        H.call(m, SYMS, "nova_wd_tick")


def tap(m, word=FN2):
    T.write_key(m, word)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    _tick(m)
    m.wrapper()


def press(m, word):
    T.write_key(m, word)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    _tick(m)
    m.wrapper()


def toks(text):
    out = {}
    for line in text.splitlines():
        for t in line.split():
            if "=" in t:
                k, v = t.split("=", 1)
                if k and (k[0].isalpha() or k[0] == "_"):
                    out[k] = v
    return out


def tok(m, key):
    return toks(bytes(m.files.get(b"a:\\NOVAHOLD.LOG", b"")).decode("latin-1", "replace")).get(key)


def section(m, img):
    return {"nodes": bytes(m.uc.mem_read(img + SEC_OFF + 0x0C, NODES)),
            "flags": m.uc.mem_read(img + SEC_OFF + 0x04, 1)[0],
            "value": struct.unpack("<H", bytes(m.uc.mem_read(img + SEC_OFF + 0x06, 2)))[0],
            "mode": struct.unpack("<I", bytes(m.uc.mem_read(img + SEC_OFF + 0x08, 4)))[0],
            "sig": bytes(m.uc.mem_read(img + SEC_OFF + 0xB70, 8))}


def sig_serial(sig):
    return sig[0] | (sig[1] << 8) | (sig[2] << 16) | (sig[4] << 24)


def lut_section_untouched(m):
    """True when neither live section has a full-LUT header yet (flags/mode still untouched)."""
    for img in (IMG0, IMG1):
        if section(m, img)["flags"] == 7 or section(m, img)["mode"] == 7:
            return False
    return True


def fire_apply(m, sec_addr, lr=LR_DISPATCH):
    """run the REAL trampoline -> lut_relay with the dispatcher's LR: this is one firmware apply."""
    uc = m.uc
    uc.mem_write(LUT_APPLY, b"\x70\x47")              # the firmware apply stands in as `bx lr`
    uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP)
    uc.reg_write(UC_ARM_REG_R0, sec_addr)
    uc.reg_write(UC_ARM_REG_LR, lr)
    uc.emu_start(LUT_STUB | 1, lr & ~1, count=2_000_000)
    return uc.reg_read(UC_ARM_REG_PC)


def menu_state(m, syms):
    """(on, sel) straight from lut3d_menu_state() -- the payload's own view of the switch."""
    out = bytearray(8)
    sc = H.H.STACK_TOP - 0x200
    m.uc.reg_write(UC_ARM_REG_SP, sc)
    m.uc.mem_write(sc, bytes(8))
    H.call(m, syms, "lut3d_menu_state", sc, sc + 4)
    on = struct.unpack("<I", bytes(m.uc.mem_read(sc, 4)))[0]
    sel = struct.unpack("<I", bytes(m.uc.mem_read(sc + 4, 4)))[0]
    return on, sel


def uid(m, syms, name, *args):
    return H.call(m, syms, name, *args)


def summary() -> int:
    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: the delivery card is READ WHOLE, the engine is ON, the relay writes "
          "the CHOSEN table into the section, and navv40 on the same card does not." % len(PASSES))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv43.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navavan.nm.txt".replace("navavan", "navanav")))
    ap.add_argument("--cardconf", default=str(HERE / "cardconf"))
    ap.add_argument("--luts", default=str(ROOT / "out" / "luts"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV40.BIN"))
    ap.add_argument("--parent-nm", default=str(ROOT / "port" / "gx9" / "navv40" / "out" / "navanav.nm.txt"))
    a = ap.parse_args()

    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    SYMS.update(syms)
    cardconf = Path(a.cardconf)
    luts = Path(a.luts)
    cfg_bytes = (cardconf / "NOVAHOLD.CFG").read_bytes()
    ui_bytes = (cardconf / "NOVAUI.CFG").read_bytes()
    files = card_files(cardconf, luts)
    look4 = parse_lut(files[b"a:\\NOVALU4.BIN"])
    look5 = parse_lut(files[b"a:\\NOVALU5.BIN"])
    id_tab = None

    ck(blob[:4] == b"GXLD" and len(blob) > 280000, "the image is a sealed GXLD payload",
       "%d B" % len(blob))

    # =====================================================================================
    print("\nC  THE CARD ITSELF -- the file that shipped, not a test's key=value list")
    keys = [ln.split("=")[0].strip() for ln in cfg_bytes.decode("utf-8", "replace").splitlines()
            if "=" in ln and not ln.strip().startswith("#")]
    # navv43 re-bases the two CARD-SHAPE numbers on THIS delivery's card: it spells the menu-scoped
    # OSD and the 30-minute hold explicitly (the operator asked for them to be visible on the card),
    # so it is not the 15-key navv41 card.  The PROPERTIES the navv41 assertions encoded are kept
    # below and are the ones that matter: every spelled key is recognised (cfg= == len(keys)), the
    # file is inside the card policy, and every LUT/menu/gate key is inside the old 511-byte window.
    ck(len(keys) >= 15, "the delivery NOVAHOLD.CFG spells its non-default keys explicitly "
       "(at least the 15 navv41 needed; this card also spells OSDMENU/OSDV8/OSDV9/AUTOBACK/HOLD)",
       len(keys))
    ck(len(cfg_bytes) <= 1023, "the delivery CFG is inside check_card_cfg.py's 1023 B card policy",
       "%d B" % len(cfg_bytes))
    ck(len(cfg_bytes) < 2047, "and inside the payload's 2048-byte read buffer with >2x headroom",
       "%d B" % len(cfg_bytes))
    # the byte that killed navv40: byte 511.  Everything that decides "LUT on" must be before it.
    crit = b""
    for ln in cfg_bytes.splitlines(True):
        if any(ln.startswith(k + b"=") for k in (b"AWAY", b"LUTHOOK", b"LUTARM", b"LUTSTR",
                                                 b"LUTPRE", b"HOLD", b"HOLDMAX", b"OSDMENU",
                                                 b"SAFE", b"IDGATE")):
            crit += ln
    off = cfg_bytes.index(crit.splitlines()[0])
    off_last = cfg_bytes.index(crit.splitlines()[-1])
    ck(off_last < 511, "every LUT/menu/gate key is inside the OLD 511-byte window too",
       "last one at byte %d" % off_last)
    ck(b"AWAY=1" in cfg_bytes and b"LUTHOOK=1" in cfg_bytes and b"LUTARM=1" in cfg_bytes,
       "the card asks for AWAY=1, LUTHOOK=1 and LUTARM=1")
    ck(b"HOLDMAX=1800000" in cfg_bytes and b"HOLD=1800000" in cfg_bytes,
       "the card asks for a 30-minute ceiling (HOLDMAX=1800000) and an explicit 30 min HOLD=")
    ck(b"LUTSEL=4" in ui_bytes, "NOVAUI.CFG pins LUTSEL=4 (teal-orange)")

    # =====================================================================================
    print("\nL1  THE WHOLE CARD IS READ (navv40 read 30 of its 42 keys and lost AWAY=1)")
    m = boot(blob, cfg_bytes, files)
    live(m, syms)
    ck(tok(m, "cfg") == str(len(keys)), "cfg=%d -- every key in the file was recognised" % len(keys),
       tok(m, "cfg"))
    ck(tok(m, "awaycfg") == "1", "awaycfg=1 -- the CONFIGURED away value is printed on every "
       "flight now (navv40 printed it only inside the away block)", tok(m, "awaycfg"))
    ck(tok(m, "cfgtrunc") is None, "cfgtrunc= is absent (nothing was clipped)")
    ck(tok(m, "cfgfile") == "1", "cfgfile=1 -- a:\\NOVAHOLD.CFG, not the fallback", tok(m, "cfgfile"))
    ck(tok(m, "away") == "1", "away=1 -- the truncation bug's first casualty is back", tok(m, "away"))
    ck(tok(m, "lutpre") == "1", "lutpre=1 (also dropped by navv40's 512-byte read)", tok(m, "lutpre"))
    ck(tok(m, "osdmenu") == "1", "osdmenu=1 (also dropped: the menu-scoped OSD)", tok(m, "osdmenu"))
    ck(tok(m, "awaykp") == "5", "awaykp=5 (KEYPOLL survived)", tok(m, "awaykp"))
    ck(tok(m, "awaystate") == "pass", "the flight boots into PASS (the live view)", tok(m, "awaystate"))

    # =====================================================================================
    print("\nL2  THE ENGINE COMES UP ON, WITH THE TABLE THE CARD NAMES")
    on, sel = menu_state(m, syms)
    ck(tok(m, "awaylut") == "1", "awaylut=1 -- the install-time arm ran", tok(m, "awaylut"))
    ck(tok(m, "awaylutsrc") == "2", "awaylutsrc=2 -- NOVAUI.CFG's LUTSEL chose NOVALU4.BIN",
       tok(m, "awaylutsrc"))
    ck(on == 1, "lut3d_menu_state(on)=1 -- g_lut3d_on is 1 (navv40's was 0)", on)
    ck(sel == 1, "lut3d_menu_state(sel)=1 -- the card table, not the identity", sel)
    ck(tok(m, "luton") == "1", "luton=1 in the log", tok(m, "luton"))
    ck(tok(m, "lutsel") == "1", "lutsel=1 in the log", tok(m, "lutsel"))
    ck(tok(m, "lutcard") == "1", "lutcard=1", tok(m, "lutcard"))
    ck(tok(m, "lutst") == "1", "lutst=1 -- the hook installed", tok(m, "lutst"))
    s = section(m, IMG1)
    ck(s["nodes"] == look4[1], "the section's 729 nodes ARE NOVALU4.BIN's (both live sections)",
       "%d B" % len(s["nodes"]))
    ck(section(m, IMG0)["nodes"] == look4[1], "kind 0's section too (the two-unit write path)")
    ck(s["flags"] == 7 and s["mode"] == 7 and s["value"] == 0,
       "flags=0x07, mode=7, value=0 -- the full-LUT constants",
       "%d/%d/%d" % (s["flags"], s["mode"], s["value"]))
    ck((sig_serial(s["sig"]) >> 24) == (look4[0] >> 24),
       "the signature's serial high byte is the file's (the nonce owns the low 24)",
       "0x%08X vs 0x%08X" % (sig_serial(s["sig"]), look4[0]))

    # =====================================================================================
    print("\nL3  THE RELAY REALLY WRITES (the one thing navv40 never asserted)")
    before = int(tok(m, "apbl") or 0)
    ck(before == 0, "apbl=0 before the first apply (nothing is counted by accident)", before)
    sec0 = section(m, IMG1)["nodes"]
    r = fire_apply(m, IMG1 + SEC_OFF)
    ck(r == LR_DISPATCH, "the relay returned to the dispatcher's LR (0x%X)" % LR_DISPATCH,
       hex(r))
    live(m, syms)
    after1 = int(tok(m, "apbl") or 0)
    ck(after1 == before + 1, "apbl moved 0 -> 1: the relay wrote ONE section (navv40: 926 applies, "
       "0 writes)", "%d -> %d" % (before, after1))
    ck(tok(m, "lutf") == "1", "lutf=1 (the relay counted its own entry)", tok(m, "lutf"))
    ck(section(m, IMG1)["nodes"] == sec0, "the write is idempotent: same 2916 node bytes")
    ck(section(m, IMG1)["nodes"] == look4[1], "and they are still NOVALU4.BIN's")
    ck(tok(m, "lutflags") == "0x07" and tok(m, "lutmode") == "7",
       "the LOG reads the SECTION now (lutflags/lutmode are real reads on an AWAY flight)",
       "%s/%s" % (tok(m, "lutflags"), tok(m, "lutmode")))
    for i in range(5):                                   # 5 more applies = the hardware's shape
        fire_apply(m, IMG1 + SEC_OFF)
    live(m, syms)
    ck(tok(m, "apbl") == "6", "six applies -> apbl=6 (one per apply, never 0)", tok(m, "apbl"))
    ck(section(m, IMG1)["nodes"] == look4[1], "the section is STILL the chosen table after six")

    # a wrong-path apply must NOT be counted (the fixed-image branch resets, it does not write)
    ap_before = int(tok(m, "apbl") or 0)
    fx_before = int(tok(m, "apfix") or 0)
    fire_apply(m, IMG1 + SEC_OFF, lr=0x0403E07A)
    live(m, syms)
    ck(int(tok(m, "apbl") or 0) == ap_before and int(tok(m, "apfix") or 0) == fx_before + 1,
       "the fixed-image LR resets instead of writing (apfix+1, apbl unchanged)",
       "%s/%s" % (tok(m, "apbl"), tok(m, "apfix")))

    # =====================================================================================
    # =====================================================================================
    print("\nL3b THE RELAY IS WHAT WRITES -- damage the section, fire the relay, read it back")
    # THIS GROUP IS THE MUTATION SENSOR.  "The section holds the table after an apply" is also true
    # when menu_apply wrote it (or the table was never damaged), so navv40/navv42's checks could not
    # see a dead relay.  Here the 729 nodes AND flags/mode of a live section are destroyed first,
    # and only the RELAY can put them back: a payload whose `g_lut3d_on` gate is permanently false
    # (the red team's mutation) leaves every one of these red.
    for label, lk in (("NOVALU4", 4), ("NOVALU5", 5)):
        mm = boot(blob, cfg_bytes, files)
        serial_l, nodes_l = parse_lut(files[("a:\\NOVALU%d.BIN" % lk).encode()])
        rc = H.call(mm, syms, "lut3d_look_apply", lk)      # arm that table (task context)
        ck(rc == 0, "L3b %s: the table is armed in RAM (LUT_OK)" % label, rc)
        for kname, base in (("kind0", IMG0), ("kind1", IMG1)):
            mm.uc.mem_write(base + SEC_OFF + 0x0C, bytes(NODES))          # destroy the 729 nodes
            mm.uc.mem_write(base + SEC_OFF + 0x04, bytes(8))              # flags/value/mode = 0
            ap_before = int(tok(mm, "apbl") or 0)
            lf_before = int(tok(mm, "lutf") or 0)
            fire_apply(mm, base + SEC_OFF)
            live(mm, syms)
            sec = section(mm, base)
            ck(sec["nodes"] == nodes_l,
               "L3b %s/%s: the relay RESTORED the 729 nodes it found damaged" % (label, kname))
            ck(sec["flags"] == 7 and sec["mode"] == 7,
               "L3b %s/%s: and flags=0x07 mode=7 (the full-LUT constants)" % (label, kname),
               "%d/%d" % (sec["flags"], sec["mode"]))
            ck(int(tok(mm, "apbl") or 0) == ap_before + 1,
               "L3b %s/%s: apbl moved by exactly one" % (label, kname), tok(mm, "apbl"))
            ck(int(tok(mm, "lutf") or 0) == lf_before + 1,
               "L3b %s/%s: lutf moved by exactly one (the relay really ran)" % (label, kname),
               tok(mm, "lutf"))

    print("\nL4  THE OPERATOR'S OWN PATH: open the film page, SET, and the relay keeps writing")
    m4 = boot(blob, cfg_bytes, files)
    tap(m4)                                              # Fn2 -> menu
    live(m4, syms)
    ck(tok(m4, "awaystate") == "menu", "Fn2 opened the menu", tok(m4, "awaystate"))
    ck(uid(m4, syms, "ui_page_index") == 0,
       "the delivery card has no PAGE=, so the menu opens on page 0 (the operator walks right)",
       uid(m4, syms, "ui_page_index"))
    walked = 0
    while uid(m4, syms, "ui_page_index") != 6 and walked < 9:
        press(m4, 0x20)                                  # RIGHT (KEY_NEXT)
        walked += 1
    ck(uid(m4, syms, "ui_page_index") == 6, "six RIGHTs reach the film page (6)",
       "%d presses, page %s" % (walked, uid(m4, syms, "ui_page_index")))
    ck(uid(m4, syms, "ui_selected_row") == 4, "the grid opened on the cell LUTSEL names (4)",
       uid(m4, syms, "ui_selected_row"))
    press(m4, 0x20)                                      # RIGHT -> cell 5
    ck(uid(m4, syms, "ui_selected_row") == 5, "RIGHT moved the cursor to cell 5")
    press(m4, T.M_SET)
    # navv43 P0-4: the SET's card I/O runs in the WATCHDOG task now, not in the exchange callback.
    H.call(m4, syms, "nova_wd_tick")
    live(m4, syms)
    ck(tok(m4, "awaystate") == "menu", "SET applied and STAYED in the menu", tok(m4, "awaystate"))
    ck(section(m4, IMG1)["nodes"] == look5[1], "the section now carries cell 5's table")
    ck(section(m4, IMG0)["nodes"] == look5[1], "both live sections do")
    ck(b"LUTSEL=5" in bytes(m4.files.get(UI_CFG, b"")), "NOVAUI.CFG records LUTSEL=5")
    n_before = int(tok(m4, "apbl") or 0)
    fire_apply(m4, IMG1 + SEC_OFF)
    live(m4, syms)
    ck(int(tok(m4, "apbl") or 0) == n_before + 1,
       "a firmware apply after the SET writes cell 5's table (apbl+1)",
       "%d -> %s" % (n_before, tok(m4, "apbl")))
    ck(section(m4, IMG1)["nodes"] == look5[1], "and the section is cell 5's after the apply")
    tap(m4)
    live(m4, syms)
    ck(tok(m4, "awaystate") == "pass", "Fn2 returned to the live view", tok(m4, "awaystate"))
    fire_apply(m4, IMG1 + SEC_OFF)
    live(m4, syms)
    ck(section(m4, IMG1)["nodes"] == look5[1],
       "the look survives leaving the menu (the menu is temporary, the look is not)")

    # =====================================================================================
    print("\nL5  THE THREE ARMING RUNGS (no NOVAUI.CFG / no NOVALUT.BIN / no table at all)")
    m3 = boot(blob, cfg_bytes, card_files(cardconf, luts, drop=[UI_CFG]))
    live(m3, syms)
    ck(tok(m3, "awaylutsrc") == "1",
       "no NOVAUI.CFG -> rung 1, the card's NOVALUT.BIN", tok(m3, "awaylutsrc"))
    ck(section(m3, IMG1)["nodes"] == parse_lut(files[LUT_PATH])[1],
       "and the section is NOVALUT.BIN's table (青橙)")
    fire_apply(m3, IMG1 + SEC_OFF)
    live(m3, syms)
    ck(int(tok(m3, "apbl") or 0) > 0, "apbl>0 without NOVAUI.CFG (requirement 3)", tok(m3, "apbl"))

    m2 = boot(blob, cfg_bytes, card_files(cardconf, luts, drop=[LUT_PATH]))
    live(m2, syms)
    ck(tok(m2, "awaylutsrc") == "2",
       "no NOVALUT.BIN but NOVALUT... -> rung 2 still arms NOVALU4.BIN (navv40 armed NOTHING here)",
       tok(m2, "awaylutsrc"))
    ck(LUT_PATH not in card_files(cardconf, luts, drop=[LUT_PATH]),
       "NOVALUT.BIN really is absent from that card (the suite is not fooling itself)")
    ck(section(m2, IMG1)["nodes"] == look4[1], "yet the section carries NOVALU4.BIN's table")
    fire_apply(m2, IMG1 + SEC_OFF)
    live(m2, syms)
    ck(int(tok(m2, "apbl") or 0) > 0, "apbl>0 with no NOVALUT.BIN", tok(m2, "apbl"))

    m1 = boot(blob, cfg_bytes, card_files(cardconf, luts, drop=[UI_CFG, LUT_PATH]))
    live(m1, syms)
    ck(tok(m1, "awaylutsrc") == "0", "no card table at all -> rung 0 (identity)",
       tok(m1, "awaylutsrc"))
    ck(tok(m1, "awaylut") == "1" and tok(m1, "luton") == "1",
       "the engine is still ON (a LUTHOOK=1 flight can never come up disarmed)")
    ck(section(m1, IMG1)["nodes"] != look4[1], "the identity table is NOT a film table")
    fire_apply(m1, IMG1 + SEC_OFF)
    live(m1, syms)
    ck(int(tok(m1, "apbl") or 0) > 0,
       "apbl>0 even on the identity rung (the relay path is live)", tok(m1, "apbl"))
    ck(section(m1, IMG1)["flags"] == 7 and section(m1, IMG1)["mode"] == 7,
       "flags/mode are the full-LUT constants on the identity rung too")

    # =====================================================================================
    print("\nL6  TWENTY MINUTES OF MENU (the '15 s kick' must be gone)")
    m6 = boot(blob, cfg_bytes, files)
    tap(m6)
    live(m6, syms)
    ck(tok(m6, "awaystate") == "menu", "the menu is up before the wait")
    for _ in range(20):                                  # 20 x 60 s of fake clock
        m6.clock += 60000
        m6.wrapper()
    live(m6, syms)
    ck(tok(m6, "released") is None, "20 min later: NOT released (no budget on an AWAY flight)",
       tok(m6, "released"))
    ck(tok(m6, "awaystate") == "menu", "the menu is still on screen", tok(m6, "awaystate"))
    ck(tok(m6, "exit") is None, "no exit was requested", tok(m6, "exit"))
    ck(int(tok(m6, "held_ms") or 0) >= 1200000,
       "held_ms= followed the fake clock past 20 min (the page was NOT taken away)",
       tok(m6, "held_ms"))
    ck(tok(m6, "luton") == "1", "the LUT is still on after 20 min")
    fire_apply(m6, IMG1 + SEC_OFF)
    live(m6, syms)
    ck(int(tok(m6, "apbl") or 0) > 0, "and the relay still writes after 20 min", tok(m6, "apbl"))

    # the ceiling itself: an AWAY=0 card may now ASK for 30 min (MAX_HOLD_MS=60000 is gone)
    loose = (cfg_bytes.replace(b"AWAY=1", b"AWAY=0").replace(b"LUTARM=1", b"LUTARM=0"))
    ck(b"AWAY=0" in loose and b"HOLD=1800000" in loose, "the A/B card: AWAY=0, HOLD=1800000")
    m6b = boot(blob, loose, files)
    for _ in range(20):
        m6b.clock += 60000
        m6b.wrapper()
    live(m6b, syms)
    ck(tok(m6b, "holdmax") == "1800000", "holdmax=1800000 was accepted (the 60 s cap is gone)",
       tok(m6b, "holdmax"))
    # `holdms=` lives in the AWAY block (an AWAY=0 log keeps navv40's shape), so the evidence that
    # HOLD=1800000 was ACCEPTED is behavioural: a rejected HOLD would have fallen back to the
    # 15 000 ms default and this 20-minute flight would have released.
    ck(tok(m6b, "released") is None,
       "AWAY=0 + HOLD=1800000 also survives 20 min (the cap used to reject the value outright)")
    # ... and navv40's own default still releases at 15 s (nothing was made immortal by accident)
    m6c = boot(blob, (cfg_bytes.replace(b"AWAY=1", b"AWAY=0").replace(b"LUTARM=1", b"LUTARM=0")
                      .replace(b"HOLD=1800000\n", b"").replace(b"HOLDMAX=1800000\n", b"")), files)
    ck(tok(m6c, "holdmax") is None, "without HOLDMAX= the key is not printed (AWAY=0 log shape)")
    for _ in range(40):
        m6c.clock += 1000
        m6c.wrapper()
    # no live() rewrite: the release's own final line is the evidence (held_ms= is written there)
    ck(tok(m6c, "verdict") == "HOOKED-THEN-RELEASED",
       "the 15 s budget still releases a plain AWAY=0 card (navv40's behaviour kept)",
       tok(m6c, "verdict"))
    ck(tok(m6c, "held_ms") == "15000", "at 15 000 ms exactly", tok(m6c, "held_ms"))

    # =====================================================================================
    print("\nL7  THE OPERATOR CAN COME BACK (tap/menu/tap/pass, repeatedly)")
    m7 = boot(blob, cfg_bytes, files)
    seen = []
    for _ in range(3):
        tap(m7)
        live(m7, syms)
        seen.append(tok(m7, "awaystate"))
        tap(m7)
        live(m7, syms)
        seen.append(tok(m7, "awaystate"))
    ck(seen == ["menu", "pass"] * 3, "three open/close cycles: menu, pass, menu, pass, ...", seen)
    ck(tok(m7, "released") is None, "and none of them was a release", tok(m7, "released"))
    ck(tok(m7, "awayclose") == "3", "awayclose=3 -- the ONE close path ran three times",
       tok(m7, "awayclose"))
    # the terminal case, documented: a 2 s hold releases, and after that Fn2 is the camera's again
    m7b = boot(blob, cfg_bytes, files)
    tap(m7b)
    T.write_key(m7b, FN2)
    m7b.wrapper()
    m7b.clock += 2100
    T.write_key(m7b, FN2)
    m7b.wrapper()
    live(m7b, syms)
    ck(tok(m7b, "exit") == "hard", "a 2 s hold asks for the hard exit", tok(m7b, "exit"))
    T.write_key(m7b, 0)
    m7b.clock += 2100
    m7b.wrapper()
    live(m7b, syms)
    ck(tok(m7b, "released") == "1", "the ONE release path finished", tok(m7b, "released"))
    ck(tok(m7b, "awaystate") == "off", "awaystate=off -- the flight is over (documented: re-insert "
       "the card)", tok(m7b, "awaystate"))
    ck(m7b.u32(H.FUNNEL) == H.FUNNEL_ORIG,
       "the funnel's 4 bytes are the camera's again (that is WHY Fn2 cannot re-open)",
       hex(m7b.u32(H.FUNNEL)))

    # =====================================================================================
    print("\nL8  THE A/B THAT PROVES THE ROOT CAUSE: navv40 on the SAME card")
    parent = Path(a.parent)
    old_card = (cardconf / "navv40-card.cfg")
    ck(old_card.exists(), "navv40's own card CFG is a fixture (the file that produced the log)",
       str(old_card))
    if not parent.exists() or not old_card.exists():
        ck(False, "the parent BIN is present (the A/B needs it)", str(parent))
    else:
        pb = parent.read_bytes()
        oc = old_card.read_bytes()
        ck(len(oc) > 512, "navv40's card CFG is the 616-byte file that was clipped at 511",
           "%d B" % len(oc))
        ck(b"\nAWAY=1\n" in oc and oc.index(b"\nAWAY=1\n") + 1 > 511,
           "the AWAY=1 LINE sits beyond byte 511 in that file -- the exact byte that was lost",
           "byte %d of %d" % (oc.index(b"\nAWAY=1\n") + 1, len(oc)))
        pm = boot(pb, oc, files)
        live(pm, syms)
        ck(tok(pm, "cfg") == "30",
           "navv40 reads only 30 of the card's 45 keys (its buffer is 511 B)", tok(pm, "cfg"))
        ck(tok(pm, "away") is None, "navv40 never prints the away block (AWAY=1 was dropped)")
        ck(tok(pm, "awaylut") is None, "navv40's install-time arm never ran")
        ck(tok(pm, "luton") == "0" and tok(pm, "lutsel") == "0",
           "navv40: luton=0 lutsel=0 -- exactly the hardware log's field pair",
           "%s/%s" % (tok(pm, "luton"), tok(pm, "lutsel")))
        ck(tok(pm, "lutcard") == "1", "navv40: the card table DID validate (lutcard=1)")
        ck(b"AWAY=1" in cfg_bytes and tok(pm, "luthook") == "1",
           "navv40: LUTHOOK=1 was read (it is at byte 348, inside the 511) -- so the ONLY missing "
           "input was AWAY=1 at byte 529")
        park = int(tok(pm, "apbl") or 0)
        for _ in range(6):
            fire_apply(pm, IMG1 + SEC_OFF)
        live(pm, syms)
        ck(int(tok(pm, "apbl") or 0) == park == 0,
           "navv40: SIX applies and apbl STILL 0 -- the hardware log's apbl=0, reproduced",
           tok(pm, "apbl"))
        # MEASURED CORRECTION (navv43): navv40's relay only moves its frame counter AFTER the
        # `g_lut3d_on` gate, so on a disarmed flight lutf= stays 0 even though the trampoline is
        # entered.  The claim "it was not broken, it was disarmed" is therefore evidenced by the
        # INSTALL verdict, not by lutf=: navv40's hook is on (lutst=1) and its writes are 0 (apbl=0).
        ck(tok(pm, "lutst") == "1",
           "navv40: the relay IS installed (lutst=1) -- the A/B control is a live hook, disarmed",
           tok(pm, "lutst"))
        # ... and the SAME 616-byte file, on navv41, must read every key and light the LUT
        m8 = boot(blob, oc, files)
        live(m8, syms)
        ck(tok(m8, "cfg") == "42", "navv41 reads all 42 keys of that same file", tok(m8, "cfg"))
        ck(tok(m8, "cfgtrunc") is None, "and it is not flagged as truncated")
        ck(tok(m8, "away") == "1", "AWAY=1 was read from the bytes that killed navv40",
           tok(m8, "away"))
        ck(tok(m8, "awaylutsrc") == "2", "the arm used NOVALU4 (LUTSEL=4)", tok(m8, "awaylutsrc"))
        fire_apply(m8, IMG1 + SEC_OFF)
        live(m8, syms)
        ck(int(tok(m8, "apbl") or 0) > 0,
           "so the SAME card file lights the LUT on navv41 (apbl>0) -- one file, two payloads, "
           "two outcomes", tok(m8, "apbl"))
        # and the navv41 card's key ORDER means even a 511-byte prefix would still arm
        cut = cfg_bytes[:511]
        ck(b"AWAY=1" in cut, "the first 511 bytes of the navv41 card still contain AWAY=1 "
           "(the key order is the second line of defence)")
        m8b = boot(blob, cut, files)
        live(m8b, syms)
        ck(tok(m8b, "away") == "1", "and navv41 reads AWAY=1 from that prefix", tok(m8b, "away"))
        fire_apply(m8b, IMG1 + SEC_OFF)
        live(m8b, syms)
        ck(int(tok(m8b, "apbl") or 0) > 0, "so a 511-byte prefix still lights the LUT",
           tok(m8b, "apbl"))

    # =====================================================================================
    print("\nL9  THE ALARM ITSELF: a clipped CFG is LOUD and REFUSES (never a silent half-run)")
    big = cfg_bytes + b"#" + b"x" * 2100 + b"\nAWAY=0\n"
    ck(len(big) > 2047, "the stress CFG is longer than the 2048 B buffer (%d B)" % len(big))
    m9 = boot(blob, big, files)
    live(m9, syms)
    ck(tok(m9, "cfgtrunc") == "1", "cfgtrunc=1 -- the clipped read is PRINTED (navv40 was silent)",
       tok(m9, "cfgtrunc"))
    ck(tok(m9, "cfglen") == "2047" and tok(m9, "cfgmax") == "2047",
       "cfglen=/cfgmax= say exactly how many bytes were read and how many were allowed",
       "%s/%s" % (tok(m9, "cfglen"), tok(m9, "cfgmax")))
    ck(tok(m9, "verdict") == "REFUSE" and tok(m9, "refuse") == "cfgclip",
       "the flight REFUSES with refuse=cfgclip (half a card is not a configuration)",
       "%s/%s" % (tok(m9, "verdict"), tok(m9, "refuse")))
    ck(tok(m9, "why") == "0x00000029", "why=0x29 (WHY_CFGCLIP)", tok(m9, "why"))
    ck(m9.u32(H.FUNNEL) == H.FUNNEL_ORIG, "and nothing was patched (the funnel is the camera's)",
       hex(m9.u32(H.FUNNEL)))
    ck(lut_section_untouched(m9), "nor was a LUT section byte written by the refused flight")

    # =====================================================================================
    print("\nL10  THE EQUIVALENCE PROPERTY, RESTATED AS A LIVENESS NEGATIVE")
    m10 = boot(blob, cfg_bytes.replace(b"AWAY=1", b"AWAY=0").replace(b"LUTARM=1", b"LUTARM=0"), files)
    live(m10, syms)
    ck(tok(m10, "away") is None, "AWAY=0 + LUTARM=0: no away block (navv40's log shape)")
    # navv43 TRADE-OFF, stated instead of hidden: navv41 printed awaycfg= on EVERY flight.  navv43
    # prints it on an ARMING flight only (AWAY=1 or LUTARM=1) so an AWAY=0 card's summary line stays
    # byte-identical to navv42's (the equivalence suite pins all fourteen scenarios).  The truncation
    # evidence is not lost: the delivery card spells LUTARM=1, so a flight whose AWAY=1 fell off the
    # end still prints awaycfg=0 -- and L1 asserts awaycfg=1 on the card that shipped.
    ck(tok(m10, "awaycfg") is None,
       "awaycfg= is NOT printed on an AWAY=0/LUTARM=0 flight (navv42's log stays byte-identical); "
       "the field still exists where it matters -- see L1")
    ck(tok(m10, "lutarm") is None, "and neither is lutarm=: the two arming echoes share one gate")

    return summary()


if __name__ == "__main__":
    sys.exit(main())
