#!/usr/bin/env python3
"""check_navv28.py -- the static half of the navv28 delivery.

navv28 = navv26 + AWAY.  The two properties that make it a delivery rather than an experiment:

    ONE FILE CHANGED.  Every .c/.h/.S in port/gx9/navv28 is byte-identical to navv26's copy except
    navanav.c -- the AWAY mode lives in the flight controller and nowhere else (section B).

    AWAY=0 IS NAVV26.  That is a runtime property (test_navv28_equiv.py, 181 checks); section D/E/H
    make it checkable in the source too: every AWAY path is gated on cfg.away, the log block is
    gated on cfg.away, and the pass-through branch contains no composition, no pixel guard, no
    EGL drain and no index write.

WHAT IT CHECKS
  A  the artefact        a sealed GXLD image (header, size word, 40 B GX9S trailer, entry 0x00a13008)
  B  the diff map        every file except navanav.c is byte-identical to navv26; navanav.c differs
  C  one implementation  the release pair, the LUT release, the OSD disarm, the UI release and the
                         funnel restore still have exactly one definition and one call site
  D  the CFG contract    AWAY / AWAYKEY / AWAYDOT are parsed, default OFF, and AWAYKEY is tested
                         BEFORE AWAY (key_match() is a prefix test: the other order silently
                         ignores the mask)
  E  the boot order      cfg -> UNINSTALL -> SAFE/IDGATE -> LUT tables -> install() -> AWAY arm ->
                         OSD skip -> LUT auto-arm -> (no paint)
  F  RAM                 _end below memplan slot_end 0x00B33000, .data inside its 8 KiB slot, and
                         the navv26 -> navv28 growth (text/bss) stays small
  G  the LUT modules     byte-identical to navv26's, the relay byte-identical to navv20's
  H  the AWAY structure  the pass branch really suppresses nothing (no compose / pix_guard /
                         EGL_WAIT_CLIENT / *idxp write between the gate and its return), the
                         compose retry never sleeps, the state latch is the only per-toggle work
  I  the log             the away= block is inside `if (cfg.away)`, so a navv26 card's log is
                         untouched

usage: python port/gx9/navv28/check_navv28.py --elf out/navv28.elf --bin out/navv28.bin \
         --sealed out/navv28.sealed.bin --nm out/navanav.nm.txt
exit 0 = every check passed.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
GX9 = HERE.parent
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PASSES, FAILS = [], []
SLOT_END = 0x00B33000          # port/gx9/nova_payload_gx9.ld (memplan slot_end)
DATA_SLOT = 0x2000             # ASSERT(.data <= 8 KiB)

# every source file the payload is built from; navanav.c is the ONE file AWAY was allowed to touch
SOURCES = (
    "lut3d_lite.c", "lut3d_lite.h", "lut_hook.c", "lut_hook.h", "lut_relay.S", "lut9.c", "lut9.h",
    "lut_str.c", "lut_str.h", "lut_cfg.c", "lut_cfg.h", "ui.c", "ui.h", "ui_i18n.c", "ui_queue.c",
    "ui_queue.h", "nav_pages_v8.c", "nav_pages_v8.h", "nav_store_v4.c", "nav_store_v4.h",
    "page0_live.c", "page0_live.h", "page0_page.c", "page0_page.h", "page9_live.c", "page9_live.h",
    "pages_v11.c", "pages_v11.h", "p23_page.c", "p23_page.h", "p23_fields.h", "page9_fields.h",
    "page0_fields.h", "submit_guard.c", "submit_guard.h", "whitelist.c", "whitelist.h",
    "idgate.c", "idgate.h", "cardgate.c", "cardgate.h", "eep_audit.c", "eep_audit.h",
    "mute_key.c", "mute_key.h", "mute_key2.c", "mute_key2.h", "mute_key2.S", "smp_sync.c",
    "smp_sync.h", "smp_sync.S", "osd_off.c", "osd_off.h", "plat_gx9.c", "plat_gx9.h", "sites.h",
    "i18n_pack_v8.c", "stub.S", "stubv.S", "blob.S", "blobv.S", "navanav.ld", "osd_stub.ld",
    "gen_fields.py", "test_lut_stubs.c",
)


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def norm(p):
    """one line-ending convention: this tree mixes CRLF/LF, and git-style merges rewrite them."""
    return Path(p).read_bytes().replace(b"\r\n", b"\n")


def nm_map(nm_path) -> dict:
    out = {}
    for line in Path(nm_path).read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3:
            out[parts[2]] = (parts[1], int(parts[0], 16))
    return out


def read(p) -> bytes:
    return Path(p).read_bytes()


def branch_body(text: str, start: str) -> str:
    """the text of one C block, for the structural AWAY checks (brace counting, no parser).
    `start` is the function's first line; the body is from its opening brace to the matching one."""
    k = text.index(start)
    i = text.index("{", k)
    depth, j = 0, i
    while j < len(text):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[i:j + 1]
        j += 1
    return text[i:]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", default=str(HERE / "out" / "navv28.elf"))
    ap.add_argument("--bin", default=str(HERE / "out" / "navv28.bin"))
    ap.add_argument("--sealed", default=str(HERE / "out" / "navv28.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    binp, sealed, nm = Path(a.bin), Path(a.sealed), Path(a.nm)
    raw = read(binp)
    blob = read(sealed)
    syms = nm_map(nm)
    src = (HERE / "navanav.c").read_text(encoding="utf-8").replace("\r\n", "\n")

    # ---- A the artefact ----------------------------------------------------------------------
    print("\nA the artefact")
    ck(raw[:4] == b"GXLD", "A: the image starts with GXLD")
    ck(struct.unpack_from("<I", raw, 4)[0] == len(raw), "A: the GXLD size word equals the file length",
       "%d/%d" % (struct.unpack_from("<I", raw, 4)[0], len(raw)))
    ck(blob[:len(raw)] == raw, "A: the sealed file is the image + trailer")
    ck(len(blob) == len(raw) + 40, "A: the trailer is exactly 40 B", len(blob) - len(raw))
    ck(blob[len(raw):len(raw) + 4] == b"GX9S", "A: the trailer magic is GX9S")
    ck(syms.get("entry", ("", 0))[1] == 0x00A13008,
       "A: the entry symbol is 0x00A13008", hex(syms.get("entry", ("", 0))[1]))
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify",
                        str(sealed)], capture_output=True, text=True,
                       env={"PYTHONIOENCODING": "utf-8", "PATH": "/usr/bin:/bin"})
    ck(r.returncode == 0, "A: kit/payload_seal.py verify accepts it", (r.stdout or "").strip()[-80:])

    # ---- B the diff map ----------------------------------------------------------------------
    print("\nB the diff map: navanav.c is the ONLY file navv28 changed")
    for name in SOURCES:
        mine, theirs = HERE / name, GX9 / "navv26" / name
        if not mine.exists():
            ck(False, "B: %s exists" % name)
            continue
        ok = theirs.exists() and norm(mine) == norm(theirs)
        ck(ok, "B: %-16s == navv26/%-16s" % (name, name),
           "" if ok else "sha %s vs %s" % (sha(mine)[:12], sha(theirs)[:12] if theirs.exists()
                                           else "-"))
    ck(norm(HERE / "navanav.c") != norm(GX9 / "navv26" / "navanav.c"),
       "B: navanav.c really is the changed file (the AWAY merge is not a no-op)")
    ck(norm(HERE / "navanav.c") != norm(GX9 / "navv19" / "navanav.c"),
       "B: and it is not simply a parent's copy")
    # the AWAY code exists only in navanav.c
    others = [f for f in SOURCES if (HERE / f).suffix in (".c", ".h", ".S")
              and "away_pass_state" in (HERE / f).read_text(encoding="utf-8", errors="replace")]
    ck(not others, "B: no other source file mentions away_pass_state", str(others))

    # ---- C one implementation ----------------------------------------------------------------
    print("\nC one implementation of every release step")
    ck(src.count("static void nova_release_run(u32 reason, u32 notice, u32 hold)") == 1,
       "C: nova_release_run() defined once")
    ck(src.count("static void nova_release_finish(void)") == 1,
       "C: nova_release_finish() defined once")
    for token, expect in (("lut3d_hook_release()", 1), ("osd_off_disarm(", 1)):
        ck(src.count(token) == expect, "C: %s appears %d time(s) in navanav.c" % (token, expect),
           src.count(token))
    ck(len(re.findall(r"^\s+ui_release\(\);", src, re.M)) == 1, "C: ui_release() called once")
    ck(len(re.findall(r"^\s+mute_release\(\);", src, re.M)) == 1, "C: mute_release() called once")
    for f in ("lut_hook.c", "osd_off.c", "ui_queue.c", "mute_key.c", "mute_key2.c"):
        t = (HERE / f).read_text(encoding="utf-8")
        ck("nova_release" not in t, "C: %s does not know the release pair (one owner)" % f)
    lh = (HERE / "lut_hook.c").read_text(encoding="utf-8")
    ck(lh.count("u32 lut3d_hook_release(void)") == 1, "C: one LUT release implementation")
    ck(lh.count("static u32 restore_sections(void)") == 1, "C: one section restore helper")
    # AWAY's exits all funnel into the SAME pair: count the call sites inside the AWAY branch
    aw = branch_body(src, "if (away_pass_state()) {")
    ck(aw.count("nova_release_run(") == 2,
       "C: the AWAY branch calls the one release path (2 sites: exit request + hold)", aw.count(
           "nova_release_run("))
    ck(aw.count("log_final();") == 2, "C: and writes the final log through log_final()")
    ck("nova_release_run" not in branch_body(src, "static u32 away_key_act(u32 kw)\n{"),
       "C: the toggle machine never releases by itself (it only sets st.exit_req)")

    # ---- D the CFG contract -------------------------------------------------------------------
    print("\nD the CFG contract (three new keys, all OFF by default)")
    for k in ("AWAY", "AWAYKEY", "AWAYDOT"):
        ck('key_match(cfgbuf, i, "%s")' % k in src, "D: CFG key %s is parsed" % k)
    for needle, label in (("cfg.away = 0u", "AWAY"), ("cfg.awaykey = 0u", "AWAYKEY"),
                          ("cfg.awaydot = 0u", "AWAYDOT")):
        ck(needle in src, "D: the %s default really is %s" % (label, 0))
    ck(src.index('key_match(cfgbuf, i, "AWAYKEY")') < src.index('key_match(cfgbuf, i, "AWAY")'),
       "D: AWAYKEY is tested BEFORE AWAY (key_match is a prefix test)")
    ck(src.index('key_match(cfgbuf, i, "AWAYDOT")') < src.index('key_match(cfgbuf, i, "AWAY")'),
       "D: AWAYDOT is tested BEFORE AWAY too")
    ck("if (cfg.awaykey) return cfg.awaykey;" in src,
       "D: a spelled AWAYKEY is used verbatim")
    ck("m = cfg.key_back & ~cfg.key_afae;" in src,
       "D: the derived mask removes the AF/AE bit (a half-press cannot open the menu)")
    ck("st.away_idle = (cfg.keyaddr && !(st.keyword & st.away_key)) ? 1u : 0u;" in src,
       "D: a key held at install is not a press (away_idle is seeded from the latched word)")
    # navv26's own switches are still parsed and still default off
    for k in ("LUTHOOK", "LUTPROBE", "LUTSTR", "SUBMIT_GUARD", "PSTYLE_PROBE", "EXITWATCH",
              "UNINSTALL", "SAFE", "IDGATE"):
        ck('key_match(cfgbuf, i, "%s")' % k in src, "D: navv26's %s key is still parsed" % k)

    # ---- E the boot order --------------------------------------------------------------------
    print("\nE the boot order: gates -> takeover -> AWAY arm -> OSD skip -> LUT auto-arm -> no paint")
    entry = src[src.index("int entry(u32 status)"):]
    order = [("if (cfg.uninstall) {", "UNINSTALL"),
             ("u32 gw = gate_eval();", "SAFE/IDGATE"),
             ("iw = install();", "the takeover"),
             ("if (cfg.away) {\n        st.away = 1u;", "the AWAY arm"),
             ("if (cfg.osdoff) {", "the OSD decision"),
             ("(void)lut3d_hook_install();", "the LUT hook"),
             ("if (cfg.draw && !cfg.away) {", "the paint step")]
    pos = [entry.find(t) for t, _ in order]
    ck(all(i >= 0 for i in pos), "E: every boot landmark exists",
       [lbl for (t, lbl), i in zip(order, pos) if i < 0])
    ck(all(i >= 0 for i in pos) and pos == sorted(pos),
       "E: they appear in the documented order", pos)
    ck(entry.index("st.verdict = V_HOOKED;") < entry.index("if (cfg.away) {\n        st.away = 1u;"),
       "E: AWAY is armed only AFTER the funnel is ours")
    ck(entry.index("if (cfg.away) {\n        st.away = 1u;") < entry.index("(void)lut3d_hook_install();"),
       "E: AWAY is armed BEFORE the LUT hook (so the auto-arm is logged in the same flight)")
    ck("if (cfg.away) {\n            /* navv28: an AWAY flight does NOT patch the OSD plane." in src,
       "E: the OSD skip is an explicit comment + branch")
    ck("st.osdskip = 1u;" in src and src.count("st.osdskip = 1u;") == 1,
       "E: osdskip is set exactly once")
    ck("if (cfg.away && !cfg.lutprobe && st.lutinst && lut3d_card_ok()) {" in src,
       "E: the LUT auto-arm needs AWAY + the engine + a mounted hook + a validated card table")
    ck("st.away_lutw = lut3d_menu_apply(1u, 1u);" in src,
       "E: it is ONE menu-apply call (the same path the Looks page uses)")

    # ---- F RAM -------------------------------------------------------------------------------
    print("\nF RAM: the .bss budget and the navv26 -> navv28 growth")
    bss_start = syms["__bss_start"][1]
    end = syms["_end"][1]
    bss = end - bss_start
    ck(end <= SLOT_END, "F: _end 0x%08X stays below memplan slot_end 0x%08X (headroom %d B)"
       % (end, SLOT_END, SLOT_END - end))
    # the build publishes llvm-size's answer next to the ELF; use it so the checker does not need
    # the LLVM directory on PATH (the build script sources tools/env.sh, a bare `python` does not).
    szp = HERE / "out" / "navanav.size.txt"
    size = szp.read_text(encoding="utf-8") if szp.exists() else ""
    m = re.search(r"(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", size)
    ck(bool(m), "F: llvm-size's section table is available", (size or "").strip()[-60:])
    p26 = GX9 / "navv26" / "out" / "navanav.size.txt"
    if m and p26.exists():
        text, data, bss_sz = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m26 = re.search(r"(\d+)\s+(\d+)\s+(\d+)", p26.read_text(encoding="utf-8"))
        if m26:
            t26, d26, b26 = (int(m26.group(1)), int(m26.group(2)), int(m26.group(3)))
            print("     navv26: text %d data %d bss %d" % (t26, d26, b26))
            print("     navv28: text %d data %d bss %d   (+%d / +%d / +%d)"
                  % (text, data, bss_sz, text - t26, data - d26, bss_sz - b26))
            ck(data == d26, "F: .data did not change at all (no new initialised global)", data)
            ck(data <= DATA_SLOT, "F: .data stays inside its 8 KiB slot", data)
            ck(bss_sz - b26 < 0x400, "F: the AWAY state costs less than 1 KiB of .bss",
               bss_sz - b26)
            ck(bss_sz - b26 > 0, "F: but it does cost something (the counters are real state)",
               bss_sz - b26)
            ck(text - t26 < 0x1200, "F: the AWAY code costs less than 4.5 KiB of .text",
               text - t26)
            ck(abs(bss_sz - bss) <= 8,
               "F: the section table and the symbol table agree on .bss (<=8 B padding)",
               "%d/%d" % (bss_sz, bss))

    # ---- G the LUT modules --------------------------------------------------------------------
    print("\nG the LUT modules (unchanged by the AWAY merge)")
    for f in ("lut_hook.c", "lut_hook.h", "lut3d_lite.c", "lut_relay.S", "lut9.c", "lut_str.c",
              "lut_cfg.c"):
        ck(norm(HERE / f) == norm(GX9 / "navv26" / f), "G: %s is byte-identical to navv26's" % f)
    ck(norm(HERE / "lut_relay.S") == norm(GX9 / "navv20" / "lut_relay.S"),
       "G: the relay is byte-identical to navv20's (and navv21's)")
    for f in ("lut9.c", "lut_str.c", "lut_cfg.c"):
        t = (HERE / f).read_text(encoding="utf-8")
        lits = [x for x in re.findall(r"0x[0-9A-Fa-f]{8}", t)
                if 0x01000000 <= int(x, 16) < 0x08000000]
        ck(not lits, "G: %s contains no firmware address literal" % f, str(lits[:3]))
    for s in ("lut3d_hook_install", "lut3d_hook_release", "lut3d_strength_set", "lut3d_relay",
              "lut3d_relay_frames", "lut3d_relay_writes", "g_lut3d_pack"):
        ck(s in syms, "G: %s is linked into the image" % s)
    ck(syms["LUT_SITE" if "LUT_SITE" in syms else "entry"][1] != 0, "G: the symbol table was read")

    # ---- H the AWAY structure -----------------------------------------------------------------
    print("\nH the AWAY structure: the pass branch suppresses nothing")
    ck(src.count("static u32 away_pass_state(void)") == 1, "H: away_pass_state() defined once")
    ck("return (cfg.away && st.away && !st.away_menu) ? 1u : 0u;" in src,
       "H: the pass state is AWAY && armed && not in the menu")
    for bad, why in (("compose(", "composition"), ("compose_band(", "band composition"),
                     ("pix_guard(", "the blocking pixel guard"),
                     ("EGL_WAIT_CLIENT", "the EGL drain"),
                     ("*idxp =", "the index write"), ("st.composed = 1u", "the composed latch"),
                     ("nav_toast", "a toast"), ("nav_render", "a render")):
        ck(bad not in aw, "H: the AWAY pass branch contains no %s (%s)" % (bad, why), bad)
    ck(aw.count("return 0u;") >= 1, "H: and it returns 0 (the exchange happens for real)")
    ck("st.away_pass++;" in aw and "st.frames++;" in aw,
       "H: the pass counters are incremented on the way out")
    ck("if (cfg.keyaddr) {" in aw, "H: the key word is read only when a KEYADDR is configured")
    ck("if (cfg.awaydot) away_dot_paint();" in aw, "H: the marker is the last thing before the exit")
    # the toggle machine never sleeps and never composes on its own
    ka = branch_body(src, "static u32 away_key_act(u32 kw)\n{")
    ck("dly_tsk" not in ka and "compose" not in ka, "H: away_key_act() never sleeps or paints")
    tm = branch_body(src, "static u32 away_try_menu(void)\n{")
    ck("pix_guard(" not in tm,
       "H: the menu composition does NOT call the blocking pix_guard() from the hook")
    ck("front_looks_like_pixels(r.front, r.stride)" in tm,
       "H: it takes ONE sample and retries on the next exchange (never in a hook)")
    ck("static u32 away_try_menu(void)" in src and "#define AWAY_MENU_TRIES 30u" in src,
       "H: the retry is bounded")
    ck("if (++st.away_want_n >= AWAY_MENU_TRIES)" in src, "H: and gives up after the bound")
    # the suppression itself: the guard the report promises
    ns = branch_body(src, "static u32 nova_suppress(u32 *idxp)\n{")
    ck("if (away_pass_state()) return 0u;" in ns,
       "H: nova_suppress() itself refuses to suppress in the pass state")
    ck("if (cfg.away) st.away_supp++;" in src,
       "H: the menu's suppressions are counted apart (asupp=)")
    # the budget/deadline immunity
    ck("if (!cfg.away && (st.frames > cfg.frames ||" in src,
       "H: FRAMES/HOLD are inert on an AWAY card")
    ck("if (st.armed && st.frames == 0u && !cfg.away &&" in src,
       "H: the 30 s first-frame deadline is inert on an AWAY card")
    ck("if (cfg.draw && !cfg.away) {" in src,
       "H: the install paint is skipped (AWAY paints nothing at boot)")
    # the menu state's key handling owns the toggle bits
    ck("u32 press = (kw & ~(st.away_key | cfg.key_back | cfg.key_afae)) & ~st.keyword;" in src,
       "H: the menu keys are decoded with the toggle bits, the BACK mask and the AF/AE bit removed")
    ck("cfg.key_back | cfg.key_afae" in src,
       "H: the AF/AE bit can never reach nav_key() (on hardware KEY_BACK contains it)")
    ck("if (act == AWAY_ACT_MENU_OFF) {" in src,
       "H: a tap in the menu is a state latch, not a release")

    # ---- I the log ----------------------------------------------------------------------------
    print("\nI the log: the away= block is gated on cfg.away")
    i = src.index('sb_s(&s, "\\naway=1");')
    j = src.rfind("if (cfg.away) {", 0, i)
    k = src.find("\n    }", i)
    ck(j > 0 and k > i, "I: the away= block is inside an if (cfg.away) { ... }")
    for tok in ("awaystate=", "awaysw=", "apass=", "asupp=", "awayent=", "awayex=", "awaybad=",
                "awaylut=", "awaylutw=", "awaydot=", "awaydots=", "awaykey=", "osdskip="):
        ck(tok in src, "I: the log carries %s" % tok)
    ck(src.count('sb_s(&s, "\\naway=1");') == 1, "I: away=1 is printed from exactly one place")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d static checks: one changed file, one release path, the three new keys, the "
          "boot order, the RAM budget, the untouched LUT modules and a pass branch that suppresses "
          "nothing." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
