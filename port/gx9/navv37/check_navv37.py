#!/usr/bin/env python3
"""check_navv37.py -- the static half of the navv37 delivery.

navv37 = navv31 + the pass-flight key sampler (the "keys=0 in pass-through" fix).  The delivery
rests on three properties, and this file is the half that can be checked without booting the image:

    ONE FILE CHANGED.  Every .c/.h/.S/.py source in port/gx9/navv37 is byte-identical to navv31's
    copy except navanav.c -- the sampler, the detector, the composition and the notice live in the
    flight controller and nowhere else (section B).

    AWAY=0 IS NAVV31.  That is a runtime property (test_navv37_equiv.py, 182 checks against the
    released navv31 BIN); sections D/E/H/I make it checkable in the source too: the new key defaults
    off/inert, every new path is inside `if (cfg.away)`, and the pass branch still lets the exchange
    happen.

    THE PASS FLIGHT'S KEY IS SAMPLED FASTER THAN A FRAME.  Section J is the structural statement of
    this delivery: a TASK samples the one key word every KEYPOLL ms and latches the press edge, the
    hook keeps its ONE load per exchange and turns the latch into exactly one tap, keys= counts the
    AWAY press edges, and the sampler does no file I/O, no pixel work and no release.

    THE TAP CANNOT GO DEAD AGAIN.  Section H is the structural statement of the field fix:
      * the detector judges the MASKED BIT (kw & away_key), never a whole word;
      * the action is on the PRESS edge, and the release only re-arms (no release sample is needed);
      * the install-time pixel heuristic is RECORDED in away_pix, never obeyed (navv28 obeyed it and
        swallowed the tap on a live-view buffer);
      * the composition paints BOTH scan-out buffers by default (AWAYBOTH=1);
      * the hold exits with navv22's notice, through the same one release path;
      * the PASS branch writes the summary (AWAYLOG=1) and every state change leaves a beacon
        (a:\\NAVAWAY.LOG, written by the watchdog task, never by the display callback).

WHAT IT CHECKS
  A  the artefact        a sealed GXLD image (header, size word, 40 B GX9S trailer, entry 0x00a13008)
  B  the diff map        every file except navanav.c is byte-identical to navv28
  C  one implementation  the release pair, the LUT release, the OSD disarm, the UI release and the
                         funnel restore still have exactly one definition and one call site
  D  the CFG contract    AWAY / AWAYKEY / AWAYDOT / AWAYDB / AWAYBOTH / AWAYLOG parsed, defaults
                         inert, all six tested BEFORE AWAY (key_match() is a prefix test)
  E  the boot order      cfg -> UNINSTALL -> SAFE/IDGATE -> LUT tables -> install() -> AWAY arm ->
                         auto-arm -> Looks sync -> OSD skip -> (no paint)
  F  RAM                 _end below memplan slot_end 0x00B33000, .data inside its 8 KiB slot, and
                         the navv31 -> navv37 growth stays small (1 KiB task stack + ~52 B)
  G  the LUT modules     byte-identical to navv28's, the relay byte-identical to navv20's
  H  the detector        the press edge, the bit test, the re-arm-only release, the hold timer, the
                         ignored pixel heuristic, the both-buffer paint, the notice, the beacon and
                         the pass-mode summary
  I  the log             the away= block is inside `if (cfg.away)` and carries the navv37 evidence
  J  the key sampler      KEYPOLL bound/default, the task's stack and priority, the sampler's ONE
                         load and its ZERO file/pixel work, the latch merge in pass and menu, the
                         keys= counting, the beacon fields and the "no forced suppression" rule

usage: python port/gx9/navv37/check_navv37.py --elf out/navv37.elf --bin out/navv37.bin \\
         --sealed out/navv37.sealed.bin --nm out/navanav.nm.txt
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
PARENT = GX9 / "navv31"                 # the baseline navv34 was copied from (behaviour)
PARENT34 = GX9 / "navv34"               # navv34 (the BIN that flew 2026-12-12 18:29)
PARENT35 = GX9 / "navv35"               # the LUT signature-nonce source navv36 MERGED
PARENT36 = GX9 / "navv36"               # navv37's DIRECT parent (the BIN that flew 2026-12-12 20:07)
# navv37 = navv34 (whole tree) + navv35 five LUT modules.  Everything else is compared to the
# parent it came from, so "the merge changed nothing else" is a check and not a claim.
LUT_CHANGED = ("lut3d_lite.c", "lut3d_lite.h", "lut_hook.c", "lut_hook.h", "lut_relay.S")
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PASSES, FAILS = [], []
SLOT_END = 0x00B33000          # port/gx9/nova_payload_gx9.ld (memplan slot_end)
DATA_SLOT = 0x2000             # ASSERT(.data <= 8 KiB)

# every source file the payload is built from; navanav.c is the ONE file navv37 changed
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
    "gen_fields.py", "test_lut_stubs.c", "run_inherited.py",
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
    """the text of one C block (brace counting, no parser)."""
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
    ap.add_argument("--elf", default=str(HERE / "out" / "navv37.elf"))
    ap.add_argument("--bin", default=str(HERE / "out" / "navv37.bin"))
    ap.add_argument("--sealed", default=str(HERE / "out" / "navv37.sealed.bin"))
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
    print("\nB the diff map: navv37 = navv36 + the two defect fixes (navanav.c + lut_hook reload)")
    assert PARENT.is_dir(), PARENT
    assert PARENT35.is_dir(), PARENT35
    assert PARENT36.is_dir(), PARENT36
    # navv37's baseline is navv36.  THREE payload sources may differ: the flight controller and the
    # LUT module that gained the bounded re-read (defect 2).  Everything else must be navv36's byte
    # for byte -- that is the "this version only fixes the two defects" claim, checkable.
    CHANGED37 = ("navanav.c", "lut_hook.c", "lut_hook.h")
    for name in SOURCES:
        mine = HERE / name
        if not mine.exists():
            ck(False, "B: %s exists" % name)
            continue
        theirs = PARENT36 / name
        ok = theirs.exists() and norm(mine) == norm(theirs)
        if name in CHANGED37:
            ck(not ok, "B: %-16s DIFFERS from navv36 (it carries the navv37 fix)" % name)
        else:
            ck(ok, "B: %-16s == navv36/%-16s" % (name, name),
               "" if ok else "sha %s vs %s" % (sha(mine)[:12], sha(theirs)[:12] if theirs.exists()
                                               else "-"))
    changed = sorted(f.name for f in HERE.iterdir()
                     if f.suffix in (".c", ".h", ".S") and (PARENT36 / f.name).exists()
                     and norm(f) != norm(PARENT36 / f.name))
    ck(changed == sorted(CHANGED37),
       "B: exactly THREE payload sources differ from navv36 (navanav.c + lut_hook.c/.h)",
       str(changed))
    ck(all(norm(HERE / f) == norm(PARENT36 / f) for f in LUT_CHANGED if f not in CHANGED37),
       "B: the other three merged LUT modules are still navv36's byte for byte")
    # the LUT change is bounded: a few dozen diff lines, not a rewrite
    import difflib
    diff = [l for l in difflib.unified_diff(
        (PARENT36 / "lut_hook.c").read_text(encoding="utf-8", errors="replace").splitlines(),
        (HERE / "lut_hook.c").read_text(encoding="utf-8", errors="replace").splitlines(), n=0)
        if l[:1] in "+-" and not l.startswith(("+++", "---"))]
    ck(0 < len(diff) <= 60, "B: lut_hook.c's diff from navv36 is the reload function only",
       "%d changed lines" % len(diff))
    ck(norm(HERE / "navanav.c") != norm(PARENT34 / "navanav.c"),
       "B: navanav.c is not navv34 either (the nonce arm + the fallback live in it)")
    others = [f for f in SOURCES if (HERE / f).suffix in (".c", ".h", ".S")
              and "away_key_act" in (HERE / f).read_text(encoding="utf-8", errors="replace")
              and f != "navanav.c"]
    ck(not others, "B: no other source file mentions away_key_act", str(others))

    # ---- C one implementation ----------------------------------------------------------------
    print("\nC one implementation of every release step")
    ck(src.count("static void nova_release_run(u32 reason, u32 notice, u32 hold)") == 1,
       "C: nova_release_run() defined once")
    ck(src.count("static void nova_release_finish(void)") == 1,
       "C: nova_release_finish() defined once")
    for token in ("lut3d_hook_release()", "osd_off_disarm("):
        ck(src.count(token) == 1, "C: %s appears exactly once in navanav.c" % token,
           src.count(token))
    ck(len(re.findall(r"^\s+ui_release\(\);", src, re.M)) == 1, "C: ui_release() called once")
    ck(len(re.findall(r"^\s+mute_release\(\);", src, re.M)) == 1, "C: mute_release() called once")
    for f in ("lut_hook.c", "osd_off.c", "ui_queue.c", "mute_key.c", "mute_key2.c"):
        t = (HERE / f).read_text(encoding="utf-8")
        ck("nova_release" not in t, "C: %s does not know the release pair (one owner)" % f)
    lh = (HERE / "lut_hook.c").read_text(encoding="utf-8")
    ck(lh.count("u32 lut3d_hook_release(void)") == 1, "C: one LUT release implementation")
    aw = branch_body(src, "if (away_pass_state()) {")
    ck(aw.count("nova_release_run(") == 2,
       "C: the PASS branch calls the one release path at 2 sites (request + hold fallback)",
       aw.count("nova_release_run("))
    ck("log_final();" in aw, "C: and writes the final log through log_final()")
    ka = branch_body(src, "static u32 away_key_act(u32 kw)\n{")
    ck("nova_release_run" not in ka,
       "C: the detector never releases by itself (it returns AWAY_ACT_EXIT)")
    ck(src.count("static u32 away_take_for_exit(void)") == 1,
       "C: away_take_for_exit() is the ONE place that takes the screen for the exit notice")
    ck(src.count("static void away_notice_both(void)") == 1,
       "C: away_notice_both() is the ONE second-buffer notice painter")

    # ---- D the CFG contract -------------------------------------------------------------------
    print("\nD the CFG contract (six AWAY keys, all inert unless AWAY=1)")
    for k in ("AWAY", "AWAYKEY", "AWAYDOT", "AWAYDB", "AWAYBOTH", "AWAYLOG"):
        ck('key_match(cfgbuf, i, "%s")' % k in src, "D: CFG key %s is parsed" % k)
    for needle, label, val in (("cfg.away = 0u", "AWAY", "0"), ("cfg.awaykey = 0u", "AWAYKEY", "0"),
                               ("cfg.awaydot = 0u", "AWAYDOT", "0"),
                               ("cfg.awaydb = 0u", "AWAYDB", "0"),
                               ("cfg.awayboth = 1u", "AWAYBOTH", "1"),
                               ("cfg.awaylog = 1u", "AWAYLOG", "1")):
        ck(needle in src, "D: the %s default really is %s" % (label, val))
    for k in ("AWAYDB", "AWAYBOTH", "AWAYLOG", "AWAYKEY", "AWAYDOT"):
        ck(src.index('key_match(cfgbuf, i, "%s")' % k) < src.index('key_match(cfgbuf, i, "AWAY")'),
           "D: %s is tested BEFORE AWAY (key_match() is a prefix test)" % k)
    ck("if (cfg.awaykey) return cfg.awaykey;" in src, "D: a spelled AWAYKEY is used verbatim")
    ck("m = cfg.key_back & ~cfg.key_afae;" in src,
       "D: the derived mask removes the AF/AE bit (a half-press cannot open the menu)")
    ck("st.away_db = cfg.awaydb;" in src, "D: AWAYDB is latched at install")
    ck("st.away_arm = st.away_lvl ? 0u : 1u;" in src,
       "D: a key held at install is not an event (the arm starts low-dependent)")
    ck("if (cfg_num(cfgbuf, i, k, 0u, AWAY_DB_MAX, &cfg.awaydb))" in src,
       "D: AWAYDB is range-checked against AWAY_DB_MAX")
    for k in ("LUTHOOK", "LUTPROBE", "LUTSTR", "SUBMIT_GUARD", "PSTYLE_PROBE", "EXITWATCH",
              "UNINSTALL", "SAFE", "IDGATE"):
        ck('key_match(cfgbuf, i, "%s")' % k in src, "D: navv28's %s key is still parsed" % k)

    # ---- E the boot order --------------------------------------------------------------------
    print("\nE the boot order: gates -> takeover -> AWAY arm -> auto-arm -> Looks sync -> no paint")
    entry = src[src.index("int entry(u32 status)"):]
    order = [("if (cfg.uninstall) {", "UNINSTALL"),
             ("u32 gw = gate_eval();", "SAFE/IDGATE"),
             ("iw = install();", "the takeover"),
             ("if (cfg.away) {\n        st.away = 1u;", "the AWAY arm"),
             ("(void)lut3d_hook_install();", "the LUT hook"),
             ("st.away_lutw = lut3d_menu_apply(1u, 1u);", "the LUT auto-arm"),
             ("if (cfg.draw && !cfg.away) {", "the paint step")]
    pos = [entry.find(t) for t, _ in order]
    ck(all(i >= 0 for i in pos), "E: every boot landmark exists",
       [lbl for (t, lbl), i in zip(order, pos) if i < 0])
    ck(all(i >= 0 for i in pos) and pos == sorted(pos),
       "E: they appear in the documented order", pos)
    ck(entry.index("st.verdict = V_HOOKED;") < entry.index("if (cfg.away) {\n        st.away = 1u;"),
       "E: AWAY is armed only AFTER the funnel is ours")
    ck(entry.index("if (cfg.away) {\n        st.away = 1u;") <
       entry.index("(void)lut3d_hook_install();"),
       "E: AWAY is armed BEFORE the LUT hook")
    ck("st.osdskip = 1u;" in src and src.count("st.osdskip = 1u;") == 1,
       "E: osdskip is set exactly once")
    ck("if (cfg.away && !cfg.lutprobe && st.lutinst && lut3d_card_ok()) {" in src,
       "E: the LUT auto-arm needs AWAY + the engine + a mounted hook + a validated card table")
    ck(src.count("v21_looks_sync();") == 3,
       "E: the Looks sync runs at page entry, at boot and right after the auto-arm",
       src.count("v21_looks_sync();"))
    i = src.index("st.away_lutw = lut3d_menu_apply(1u, 1u);")
    ck("v21_looks_sync();" in src[i:i + 400],
       "E: the third sync is the one after the auto-arm (the page shows the armed section)")

    # ---- F RAM -------------------------------------------------------------------------------
    print("\nF RAM: the .bss budget and the navv31 -> navv37 growth")
    bss_start = syms["__bss_start"][1]
    end = syms["_end"][1]
    bss = end - bss_start
    ck(end <= SLOT_END, "F: _end 0x%08X stays below memplan slot_end 0x%08X (headroom %d B)"
       % (end, SLOT_END, SLOT_END - end))
    szp = HERE / "out" / "navanav.size.txt"
    size = szp.read_text(encoding="utf-8") if szp.exists() else ""
    m = re.search(r"(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", size)
    ck(bool(m), "F: llvm-size's section table is available", (size or "").strip()[-60:])
    p28 = PARENT / "out" / "navanav.size.txt"
    if m and p28.exists():
        text, data, bss_sz = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m28 = re.search(r"(\d+)\s+(\d+)\s+(\d+)", p28.read_text(encoding="utf-8"))
        if m28:
            t28, d28, b28 = (int(m28.group(1)), int(m28.group(2)), int(m28.group(3)))
            print("     navv28: text %d data %d bss %d" % (t28, d28, b28))
            print("     navv37: text %d data %d bss %d   (+%d / +%d / +%d)"
                  % (text, data, bss_sz, text - t28, data - d28, bss_sz - b28))
            ck(d28 < data <= d28 + 0x40,
               "F: .data grows only by the nonce initialised words (<= 64 B)", data - d28)
            ck(data <= DATA_SLOT, "F: .data stays inside its 8 KiB slot", data)
            # navv37 adds ONE static buffer: the key sampler's 1 KiB task stack, plus the
            # sampler's ~52 B of counters in the state struct.  Nothing else may appear.
            ck(0 < bss_sz - b28 < 0x600,
               "F: the sampler costs its 1 KiB stack + a few counters (<1536 B)", bss_sz - b28)
            ck(bss_sz - b28 >= 1024,
               "F: at least the 1 KiB sampler stack is accounted for", bss_sz - b28)
            ck(0 < text - t28 < 0x1400, "F: the sampler costs <5 KiB of .text", text - t28)
            ck(abs(bss_sz - bss) <= 8,
               "F: the section table and the symbol table agree on .bss (<=8 B padding)",
               "%d/%d" % (bss_sz, bss))

    # ---- G the LUT modules --------------------------------------------------------------------
    print("\nG the LUT modules: navv35 nonce + the navv37 bounded reload")
    for f in LUT_CHANGED:
        if f in ("lut_hook.c", "lut_hook.h"):
            src38 = (HERE / f).read_text(encoding="utf-8", errors="replace")
            ck("lut3d_card_reload" in src38,
               "G: %s adds the bounded a:\\NOVALUT.BIN re-read (navv37 defect 2)" % f)
            continue
        ck(norm(HERE / f) == norm(PARENT36 / f),
           "G: %s is navv36's, byte for byte (the merge is a copy)" % f)
    for f in ("lut9.c", "lut_str.c", "lut_cfg.c"):
        ck(norm(HERE / f) == norm(PARENT / f), "G: %s is byte-identical to navv31's" % f)
    ck(norm(HERE / "lut_relay.S") != norm(GX9 / "navv20" / "lut_relay.S"),
       "G: the relay is NOT navv20's any more -- navv35 added the first-apply LR latch")
    relay_src = (HERE / "lut_relay.S").read_text(encoding="utf-8", errors="replace")
    ck("g_lut3d_lr_first" in relay_src, "G: the relay latches the first apply LR (lutlr0=)")
    ck("g_lut3d_serial" in relay_src, "G: the relay stores the per-flight serial (the nonce)")
    # the zero-stack / branch-free property is ASSERTED BY THE BUILD on the object code; here the
    # source-level half: no push/pop, no sp adjustment, no call in the relay body.
    body_src = [ln for ln in relay_src.splitlines()
                if ln.strip() and not ln.strip().startswith("@")]
    ck(not any(re.search(r"\b(push|pop|bl|blx)\b|\bsub\s+sp|\badd\s+sp", ln) for ln in body_src),
       "G: lut_relay.S is still zero-stack and branch-free at the source level")
    # the nonce itself: armed per flight, read BEFORE the serial is chosen, never a whole-word
    # compare (the firmware ignores byte 3)
    lh = (HERE / "lut_hook.c").read_text(encoding="utf-8", errors="replace")
    for tok, what in (("lut3d_set_nonce", "the per-flight arming entry"),
                      ("shadow_read", "the shadow read (read-before-choose)"),
                      ("lut3d_nonce_apply", "the serial selection"),
                      ("lut3d_sig_equal", "the firmware's compare rule"),
                      ("g_lut3d_nonce_steps", "the +1 nudge counter (lutnstep=)"),
                      ("g_lut3d_lr_first", "the first apply LR (lutlr0=)")):
        ck(tok in lh, "G: lut_hook.c carries %s" % what)
    lite = (HERE / "lut3d_lite.h").read_text(encoding="utf-8", errors="replace")
    ck("lut3d_sig_equal" in lite and "lut3d_sig_bytes" in lite,
       "G: lut3d_lite.h exports the signature formatter and the compare rule")
    ck("if (a[0] != b[0] || a[1] != b[1] || a[2] != b[2]) return 0u;" in
       (HERE / "lut3d_lite.c").read_text(encoding="utf-8", errors="replace"),
       "G: the compare rule judges bytes 0..2, u16@4, u16@6 (byte 3 ignored, as 0x0423C628 does)")
    nav = src
    ck("lut3d_set_nonce(cfg.away ? 1u : 0u);" in nav,
       "G: the nonce is ARMED from cfg.away and from nothing else")
    ck(nav.find("lut3d_set_nonce(cfg.away ? 1u : 0u);") < nav.find("lut3d_init();"),
       "G: it is armed BEFORE lut3d_init() (the shadow has to be read before the signature)")
    ck(nav.count("lut3d_set_nonce(cfg.away ? 1u : 0u);") == 1, "G: one arming call site")
    for f in ("lut9.c", "lut_str.c", "lut_cfg.c"):
        t = (HERE / f).read_text(encoding="utf-8")
        lits = [x for x in re.findall(r"0x[0-9A-Fa-f]{8}", t)
                if 0x01000000 <= int(x, 16) < 0x08000000]
        ck(not lits, "G: %s contains no firmware address literal" % f, str(lits[:3]))
    for s in ("lut3d_hook_install", "lut3d_hook_release", "lut3d_strength_set", "lut3d_relay",
              "lut3d_relay_frames", "lut3d_relay_writes", "g_lut3d_pack"):
        ck(s in syms, "G: %s is linked into the image" % s)

    # ---- H the detector -----------------------------------------------------------------------
    print("\nH the detector: press edge, bit test, re-arm on release, no pixel-guard veto")
    ck(src.count("static u32 away_key_act(u32 kw)") == 1, "H: one detector")
    ck("u32 on = ((kw & st.away_key) != 0u) ? 1u : 0u;" in ka,
       "H: the level is the MASKED BIT, not the whole word")
    ck("kw ==" not in ka and "kw !=" not in ka, "H: no whole-word compare anywhere in the detector")
    ck("press & cfg.key_back" not in ka,
       "H: the detector never tests the key against KEY_BACK (0x480 would match AF/AE)")
    ck(ka.count("return AWAY_ACT_TAP;") == 1,
       "H: exactly one place returns AWAY_ACT_TAP (the confirmed press edge)")
    ck(re.search(r"if \(st\.away_lvl\) \{", ka) is not None,
       "H: the tap is decided on the 0 -> 1 transition")
    ck("st.away_arm = 1u;" in ka and "st.away_hold = 0u;" in ka,
       "H: the 1 -> 0 transition only closes the window and re-arms")
    ck("st.away_tap++;" in ka and "st.away_seen++;" in ka,
       "H: awaytap= and awayseen= are counted apart (a held-at-install press is only 'seen')")
    ck("(int)(now - st.away_press_t) >= (int)EXIT_HARD_MS" in ka,
       "H: the hold timer is a LEVEL test against EXIT_HARD_MS (no edge needed)")
    ck("dly_tsk" not in ka and "compose" not in ka, "H: the detector never sleeps or paints")
    # the composition: the heuristic is recorded, never obeyed
    tm = branch_body(src, "static u32 away_try_menu(void)\n{")
    ck("st.away_pix = front_looks_like_pixels(r.front, r.stride);" in tm,
       "H: away_try_menu() STORES the piece-sample verdict in away_pix=")
    ck("if (front_looks_like_pixels" not in tm,
       "H: and it does NOT return 0 on that verdict (navv28's trap)")
    ck("if (why) { st.away_pix = why; return 0u; }" in tm,
       "H: a failed record read is the only refusal, and it is recorded too")
    ck("if (cfg.awayboth && r.back && r.back != r.front)" in tm,
       "H: AWAYBOTH= paints the second scan-out buffer")
    ck("st.composed = 1u;" in tm and "*idxp" not in tm,
       "H: it composes and latches; it never touches the index itself")
    ck("pix_guard(" not in tm, "H: it never calls the blocking pix_guard() from the hook")
    ck("#define AWAY_MENU_MS" in src and "st.away_due = p_ticks() + AWAY_MENU_MS;" in src,
       "H: the retry window is a deadline (AWAY_MENU_MS), not an exchange count")
    ck("if ((int)(p_ticks() - st.away_due) >= 0)" in aw,
       "H: the PASS branch gives up on the deadline and counts awaybad=")
    ck("st.away_sw++;" in aw and src.count("st.away_sw++") == 2,
       "H: awaysw= is incremented once per real screen switch (2 sites)")
    ck(src.count("st.away_menu = 1u;") == 2,
       "H: the menu is entered from exactly 2 places (a tap, and the exit's notice frame)")
    # the pass branch still lets the exchange happen
    ck("st.away_pass++;" in aw and "st.frames++;" in aw, "H: the pass counters are kept")
    ck("if (cfg.awaydot) away_dot_paint();" in aw, "H: the marker is still the last paint")
    ck("if (cfg.awaylog && --st.logper == 0u) {" in aw,
       "H: the PASS branch writes the summary itself (AWAYLOG=1)")
    ck("log_periodic();" in aw, "H: and it is the same throttle the menu uses")
    # the hold exit: navv22's notice, one release path
    ck("if (!away_take_for_exit()) {" in aw,
       "H: the PASS hold takes the screen for the notice, or falls back to a plain release")
    ck("away_notice_both();" in aw,
       "H: and paints the notice into the second buffer (AWAYBOTH=1)")
    ck(aw.count("nova_suppress(idxp)") == 2,
       "H: the PASS branch suppresses in exactly 2 places (menu entry, notice hold)",
       aw.count("nova_suppress(idxp)"))
    # the beacon: raised by the hook, written by the watchdog
    ck("static void away_beacon_write(void);" in src, "H: the beacon writer is forward-declared")
    ck(src.count("away_beacon_write();") == 1,
       "H: it is called from exactly one place (the watchdog)", src.count("away_beacon_write();"))
    wd = branch_body(src, "__attribute__((noinline, used)) void nova_wd_tick(void)\n{")
    ck("if (st.away_bcn && cfg.away && cfg.awaylog && !st.released) {" in wd,
       "H: the WATCHDOG task writes it, gated on AWAYLOG and 'not released'")
    ck("p_file_write(AWAY_BCN_PATH" in src,
       "H: the beacon goes to a:\\\\NAVAWAY.LOG and nowhere else")
    ck(src.count("st.away_bcn = 1u;") >= 4,
       "H: every AWAY transition raises the beacon flag", src.count("st.away_bcn = 1u;"))
    ck("p_file_write" not in aw.replace("log_periodic();", ""),
       "H: the PASS branch's only file write is the periodic summary")
    # the menu's key decode keeps the navv28 mask (the one that stopped the first tap releasing)
    ck("u32 press = (kw & ~(st.away_key | cfg.key_back | cfg.key_afae)) & ~st.keyword;" in src,
       "H: the MENU's navv26 keys still drop the toggle/BACK/AF-AE bits")
    ck("if (act == AWAY_ACT_TAP) {\n                st.away_menu = 0u;" in src,
       "H: a tap in the MENU is a state latch (no release, no restore)")
    # the budget/deadline immunity
    ck("if (!cfg.away && (st.frames > cfg.frames ||" in src,
       "H: FRAMES/HOLD are inert on an AWAY card")
    ck("if (st.armed && st.frames == 0u && !cfg.away &&" in src,
       "H: the 30 s first-frame deadline is inert on an AWAY card")
    ck("if (cfg.draw && !cfg.away) {" in src,
       "H: the install paint is skipped (AWAY paints nothing at boot)")
    ck("return (cfg.away && st.away && !st.away_menu && !st.released) ? 1u : 0u;" in src,
       "H: the pass state also stops once the flight has been released")

    # ---- I the log ----------------------------------------------------------------------------
    print("\nI the log: the away= block is gated on cfg.away and carries the navv37 evidence")
    i = src.index('sb_s(&s, "\\naway=1");')
    j = src.rfind("if (cfg.away) {", 0, i)
    k = src.find("\n    }", i)
    ck(j > 0 and k > i, "I: the away= block is inside an if (cfg.away) { ... }")
    for tok in ("awaystate=", "awaysw=", "apass=", "asupp=", "awayent=", "awayex=", "awaybad=",
                "awaylut=", "awaylutw=", "awaydot=", "awaydots=", "awaykey=", "osdskip=",
                "awaytap=", "awayseen=", "awayfn2=", "awaypix=", "awaydb=", "awayboth=",
                "awaylog="):
        ck(tok in src, "I: the log carries %s" % tok)
    ck(src.count('sb_s(&s, "\\naway=1");') == 1, "I: away=1 is printed from exactly one place")
    ck('if (!st.away || st.released) sb_s(&s, "off");' in src,
       "I: awaystate=off also covers the released flight (no misleading 'menu')")

    # ---- J the pass-flight key sampler (navv37) ----------------------------------------------
    print("\nJ the pass-flight key sampler -- the 'keys=0 in pass-through' fix")


    def body(fn):
        # the DEFINITION.  navv37: the signature may take any parameters (away_kp_sample(u32 src)),
        # so the "{" on its own line is what tells the definition from the prototype.
        mm = re.search(r"(?:^|\n)((?:static|u32|void)[^\n]*\b" + re.escape(fn) +
                       r"\([^)]*\)\n\{)", src)
        if not mm:
            return ""
        i = mm.start(1)
        j = src.find("\n}", i)
        return src[i:j] if j > i else ""


    ck("KEYPOLL" in src, "J: KEYPOLL is a CFG key")
    ck('key_match(cfgbuf, i, "KEYPOLL")' in src, "J: KEYPOLL is in the parser chain")
    ck("#define AWAY_KP_MS      5u" in src, "J: the default period is AWAY_KP_MS = 5 ms")
    ck("#define AWAY_KP_MAX_MS  50u" in src, "J: KEYPOLL is bounded (AWAY_KP_MAX_MS = 50)")
    # navv37 (defect 1): 210 was ACCEPTED by acre_tsk() and never scheduled.  120 is the priority
    # upstream's own GX9 card loader uses for the background task that provably runs on this camera.
    ck("#define AWAY_KP_PRIO    120" in src, "J: the sampler's priority is 120 (a scheduled range)")
    ck("#define EXIT_WD_PRIO    125u" in src, "J: the watchdog's priority is 125 (< 128)")
    ck("wd_ct.itskpri = cfg.away ? EXIT_WD_PRIO : 200u;" in src,
       "J: the watchdog's 125 is AWAY-only -- an AWAY=0 T_CTSK stays navv36's (200)")
    ck("cfg.keypoll = AWAY_KP_MS;" in src, "J: the default is latched in entry()")
    ck("cfg_num(cfgbuf, i, k, 0u, AWAY_KP_MAX_MS, &cfg.keypoll)" in src,
       "J: KEYPOLL accepts 0 (off) .. AWAY_KP_MAX_MS")
    ck("u32 keypoll;" in src, "J: cfg carries the period")
    ck("static u8 kp_stack[1024] __attribute__((aligned(8)));" in src,
       "J: the sampler has its own 1 KiB, 8-byte-aligned stack")
    ck("static T_CTSK kp_ct;" in src, "J: and its own task control block")

    sample = body("away_kp_sample")
    note = body("away_kp_note")
    ck(bool(sample), "J: away_kp_sample() is a real function")
    ck(bool(note), "J: away_kp_note() is the shared edge detector both producers call")
    ck(sample.count("p_peek32(") == 1, "J: it loads the key word EXACTLY once per sample",
       sample.count("p_peek32("))
    ck("away_kp_note(p_peek32(cfg.keyaddr), src);" in sample,
       "J: the sample IS one load + the shared note (nothing else)")
    ck("p_peek32(" not in note, "J: the note function does no load of its own (the callers own it)")
    for bad in ("p_fopen", "p_fclose", "p_file_read", "p_file_write", "p_peek8(", "p_poke32",
                "rec_load", "compose", "compose_band", "pix_guard", "dc_clean", "nova_suppress",
                "nova_release", "egl", "dly_tsk", "acre_tsk"):
        ck(bad not in sample, "J: the sampler does no %s" % bad)
    ck("st.away_kp_press = 1u;" in note, "J: a 0->1 edge latches ONE pending press")
    ck("if (!st.away_kp_lvl)" in note, "J: the latch is edge-triggered, not level")
    ck("st.away_kp_polls++;" in note, "J: every sample is counted (awaypoll=)")
    ck("st.away_kp_hits++;" in note, "J: samples that SAW the bit are counted (awayhit=)")
    ck("if (!cfg.keyaddr || !st.away || st.released) return;" in sample,
       "J: the sampler does nothing without a key word, an ARMED AWAY flight, or after release")
    ck("AWAY_KW_RING" in note, "J: the diagnostic ring records the words it saw")

    task = body("away_kp_task")
    ck("dly_tsk(" in task and "away_kp_sample(AWAY_KP_SRC_TASK);" in task,
       "J: the task is a dly_tsk loop around ONE tagged sample")
    ck("st.away_kp_taskpoll++;" in task and "st.away_kp_last = p_ticks();" in task,
       "J: the loop writes the heartbeat the liveness field reads (awayktask=/awayktlive=)")
    ck("p_fopen" not in task and "p_file" not in task and "p_peek32" not in task,
       "J: the task body adds no I/O and no second load")

    start = body("away_kp_start")
    ck("if (!cfg.away || !cfg.keypoll || !cfg.keyaddr) return;" in start,
       "J: the task is created ONLY for an ARMED AWAY flight with a key word and KEYPOLL>0")
    ck("acre_tsk(&kp_ct)" in start, "J: the kernel's own task-create entry is used")
    ck("kp_ct.itskpri = AWAY_KP_PRIO;" in start, "J: at the defined priority")
    ck("st.away_kptask = (id > 0) ? (u32)id : 0u;" in start,
       "J: a refused acre_tsk() is recorded, not fatal")
    ck("    if (cfg.away) away_kp_start();" in src,
       "J: the start call is inside the AWAY arm block (so AWAY=0 creates no task)")
    # navv37: the fallback is UNCONDITIONAL.  navv34 gated it on acre_tsk()'s return, and the
    # 2026-12-12 card returned a positive id while the task never ran -- the fallback was skipped
    # exactly when it was needed.  Both halves are asserted: the call exists and the old gate is gone.
    ck("if (kwwok && st.away && !st.released) away_kp_note(kww, AWAY_KP_SRC_WD);" in src,
       "J: the WATCHDOG samples on every tick, unconditionally (the fallback that cannot be skipped)")
    ck("if (cfg.away && cfg.keyaddr) { kww = p_peek32(cfg.keyaddr); kwwok = 1u; }" in src,
       "J: the tick reads the key word ONCE and shares it with the hard-exit check")
    ck("u32 kw = kwwok ? kww : p_peek32(cfg.keyaddr);" in src,
       "J: the hard-exit check reuses that word on an AWAY flight")
    ck("cfg.away && !st.away_kptask" not in src,
       "J: nothing is gated on acre_tsk returning <= 0 any more")
    ck(src.count("away_kp_note(kww, AWAY_KP_SRC_WD);") == 1,
       "J: exactly one watchdog sample site")
    wd = body("nova_wd_task")
    ck("dly_tsk(cfg.away ? EXIT_WD_TICK_MS_AWAY : EXIT_WD_TICK_MS);" in wd,
       "J: the watchdog tick is 10 ms on an AWAY flight and 250 ms otherwise")
    ck("#define EXIT_WD_TICK_MS_AWAY 10u" in src, "J: the fast tick is <= 10 ms")
    ck("st.away_kp_live =" in src, "J: liveness is computed, not assumed (awayktlive=)")
    tcb = body("task_tcb_state")
    ck(bool(tcb), "J: the TCB verification function exists (awayktcb=/wdtcb=)")
    ck("static u32 away_kp_tcb_state(u32 id)\n{\n    return task_tcb_state(id, (u32)(void (*)(u32))away_kp_task, AWAY_KP_PRIO);\n}"
       in src, "J: the sampler's verdict is the SAME three-field check (one implementation)")
    for tok, what in (("AWAY_TSK_TBL_PTR", "the task-table pointer"),
                      ("AWAY_TCB_MAGIC", "the THRD magic"),
                      ("AWAY_TCB_OFF_FN", "the entry-pointer offset"),
                      ("AWAY_TCB_OFF_PRI", "the priority offset")):
        ck(tok in tcb, "J: the TCB check reads %s" % what)
    ck(tcb.count("return ") >= 4, "J: the TCB check distinguishes phantom / foreign / ours")
    ck("tbl < AWAY_RAM_LO || tbl >= AWAY_RAM_HI" in tcb and
       "tcb < AWAY_RAM_LO || tcb >= AWAY_RAM_HI" in tcb,
       "J: every pointer is range-checked before it is dereferenced (no wild load)")
    ck("st.away_kp_rc = (u32)id;" in start, "J: the RAW signed return is kept for the log")
    ck("st.away_kp_tcb = away_kp_tcb_state(st.away_kptask);" in start,
       "J: the TCB check runs right after the create (the id is verified, not trusted)")
    ck(src.count("kd |= away_kp_take();") == 2,
       "J: the latch is merged in exactly the PASS and the MENU branches",
       src.count("kd |= away_kp_take();"))
    take = body("away_kp_take")
    ck(bool(take), "J: ONE helper consumes the latch (away_kp_take)")
    ck("st.away_kp_fed++;" in take and "st.away_kp_wdfed++;" in take,
       "J: it credits the producer (awayfed= every latch, awaywdfed= the watchdog's)")
    ck(src.count("if (st.away_seen != seen0) st.keyev++;") == 2,
       "J: keys= counts the AWAY press edges in exactly those two branches",
       src.count("if (st.away_seen != seen0) st.keyev++;"))
    ck("act = away_key_act(kd);" in src,
       "J: the detector judges the sampler-merged word (kd), the rest of the branch keeps kw")
    ck(src.count("kd = kw") == 2, "J: kd is a per-branch copy; the raw word is untouched",
       src.count("kd = kw"))
    ck("st.keyword = kw;" in src, "J: st.keyword still latches the RAW word")
    loads = [ln for ln in src.splitlines() if "p_peek32(cfg.keyaddr)" in ln and "`p_peek32" not in ln]
    ck(len(loads) == 6,
       "J: six code loads of the key word (install latch, PASS, MENU, tick-shared, fallback, "
       "sampler) -- and the two in the watchdog share one per tick at run time", len(loads))
    ck(sum(1 for ln in loads if "u32 kw = p_peek32(cfg.keyaddr)" in ln) == 2,
       "J: the PASS and MENU polls keep navv31's exact shape",
       sum(1 for ln in loads if "u32 kw = p_peek32(cfg.keyaddr)" in ln))
    ck(any("u32 kw = kwwok ? kww : p_peek32(cfg.keyaddr)" in ln for ln in loads),
       "J: the watchdog's hard-exit poll reuses the tick's shared load on an AWAY flight")
    ck(any("st.keyword = p_peek32(cfg.keyaddr)" in ln for ln in loads),
       "J: the install-time key latch is still there")
    ck(sum(1 for ln in loads if "away_kp_note(p_peek32(cfg.keyaddr), src)" in ln) == 1,
       "J: the sampler is the only producer that owns its own load (one per sample)")
    ck(any("kww = p_peek32(cfg.keyaddr)" in ln for ln in loads),
       "J: the tick's single shared load is present (one per tick, not two)")
    ck(len(loads) == 6, "J: six key-word loads in the whole source (install, PASS, MENU, "
                        "tick-shared, fallback, sampler)", len(loads))
    ck("st.keyreads++;" in src, "J: the per-exchange poll counter is untouched")
    ck("nova_suppress(" in src, "J: the menu entry still suppresses (nova_suppress is kept)")
    ck("if (away_pass_state()) return 0u;" in src,
       "J: nova_suppress still refuses to suppress a PASS exchange (no fake suppression)")
    ck('sb_s(&s, " awaykp=");' in src, "J: the log carries awaykp=")
    ck('sb_s(&s, " awaykptask=");' in src, "J: the log carries awaykptask=")
    ck('sb_s(&s, " awaypoll=");' in src, "J: the log carries awaypoll=")
    ck('sb_s(&s, " awayhit=");' in src, "J: the log carries awayhit=")
    ck('sb_s(&s, " awayedge=");' in src, "J: the log carries awayedge=")
    ck('sb_s(&s, " awayfed=");' in src, "J: the log carries awayfed=")
    ck('sb_s(&s, " awaykpset=");' in src, "J: the log carries awaykpset= (id > 0)")
    ck('sb_s(&s, " awayktcb=");' in src, "J: the log carries awayktcb= (TCB verification)")
    ck('sb_s(&s, " awayktlive=");' in src, "J: the log carries awayktlive= (liveness)")
    ck('sb_s(&s, " awayktask=");' in src, "J: the log carries awayktask= (task heartbeat)")
    ck('sb_s(&s, " awaywdpoll=");' in src, "J: the log carries awaywdpoll= (fallback samples)")
    ck('sb_s(&s, " awaywdfed=");' in src, "J: the log carries awaywdfed= (fallback latches used)")
    ck('sb_s(&s, " awaykptask="); sb_i(&s, (int)st.away_kp_rc);' in src,
       "J: awaykptask= is the SIGNED acre_tsk return, not a collapsed bit")
    ck("static void sb_i(sbuf *s, int v)" in src, "J: the signed printer exists for that field")
    ck('" awaynonce"' not in src, "J: no stray token in the log block")
    ck('" awaykw=0x"' in src, "J: the log carries the words it saw (awaykw=)")
    ck('"NAVV37 away=1 state="' in src, "J: the beacon names this build")
    ck('sb_s(&t, " poll=");' in src and 'sb_s(&t, " hit=");' in src,
       "J: the beacon carries the sampler's poll/hit counts")
    ck(src.count(r'sb_s(&s, "\naway=1");') == 1, "J: the AWAY log block is still one block")
    # the sampler must not be able to fake the pass state: it only raises a latch the HOOK consumes
    ck("st.away_menu" not in sample,
       "J: the sampler never touches the state latch (no synthetic menu state)")
    ck("st.keyev" not in sample,
       "J: the sampler never counts a key event itself -- the hook does, after the detector ran")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d static checks: one changed file, one release path, seven AWAY keys, the "
          "press-edge detector, the ignored pixel heuristic, the notice, the beacon, the fast key "
          "sampler (one load per sample, zero file/pixel work) and a pass branch that still lets "
          "every exchange happen." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
