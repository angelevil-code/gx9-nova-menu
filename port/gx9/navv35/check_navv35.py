#!/usr/bin/env python3
"""check_navv35.py -- the static half of the navv35 delivery.

navv35 = navv31 + the three LUT boot fixes in reports/lut-boot-timing-2026-12-12.md 5:

  F1  per-boot nonce signature (lut_hook.c / lut3d_lite.c, plus the first-LR latch in lut_relay.S)
  F3  runtime-truth log fields + an early boot beacon (navanav.c)
  F4  the AWAYDOT discriminator (navv31 code, no change -- checked here and exercised by
      test_navv35_lutboot.py)

The delivery rests on four properties this file checks without booting the image:

    SIX FILES CHANGED.  Every compiled source is byte-identical to navv31's except the six named in
    section B; the functions navv35 must not touch (the swap hook, the AWAY detector, the release
    path) are compared as whole function bodies, not as files.

    F1 CANNOT SILENTLY DISAPPEAR.  The shadow address is the analysed one, both units are read, the
    nonce comes from p_ticks(), ONLY the serial's low 24 bits are rewritten (the rung byte, byte 3
    'L' and u16@6 "3L" are preserved), and the comparison is the firmware's own field rule.

    F3 PRINTS THE SECTION, NOT A CONSTANT.  lutflags=/lutmode= come from lut3d_section_flags()/
    lut3d_section_mode(); the eight evidence fields exist; the boot beacon is written AFTER
    cfg_load and BEFORE the gates, gated on cfg.away so every AWAY=0 flight keeps navv31's writes.

    THE RELEASE PATH IS STILL ONE.  One definition of nova_release_run()/nova_release_finish()/
    restore_sections()/lut3d_hook_release(), and the functions around them are byte-identical to
    navv31's.

WHAT IT CHECKS
  A  the artefact          sealed GXLD, size word, 40 B GX9S trailer, entry 0x00a13008
  B  the diff map          exactly the six payload sources differ from navv31 (and the functions
                           that must NOT move are compared body for body)
  C  one release path      the definitions, the LUT restore, and the untouched AWAY calls
  D  F1 structure          shadow/nonce/nudge/compare in the source, and the symbols in the image
  E  F3 structure          truth reads, the new fields, the beacon, the token gating
  F  F4 structure          AWAYDOT parsed, painted only in the PASS branch, default 0
  G  the boot order        cfg_load -> beacon -> UNINSTALL -> gates -> lut3d_init -> install ->
                           AWAY arm -> OSD skip -> auto-arm -> Looks sync -> (no paint)
  H  RAM                   _end below memplan slot_end, .data unchanged, the growth is bounded
  I  the relay             still zero-stack / branch-free, and it carries the F3 first-LR latch

usage: python port/gx9/navv35/check_navv35.py --elf out/navv35.elf --bin out/navv35.bin \\
         --sealed out/navv35.sealed.bin --nm out/navanav.nm.txt [--disasm out/navanav.disasm.txt]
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
PARENT = GX9 / "navv31"                 # the baseline this directory was copied from
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PASSES, FAILS = [], []
SLOT_END = 0x00B33000          # port/gx9/nova_payload_gx9.ld (memplan slot_end)
DATA_SLOT = 0x2000             # ASSERT(.data <= 8 KiB)

# every compiled source of the payload (the files the linker consumes)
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
)
EXPECTED_CHANGED = ("lut3d_lite.c", "lut3d_lite.h", "lut_hook.c", "lut_hook.h", "lut_relay.S",
                    "navanav.c")

# functions navv35 MUST leave byte-identical to navv31 (the LUT fix is not allowed to touch them)
UNTOUCHED_FUNCS = (
    "u32 hook_swap(u32 surface, u32 *idxp)",
    "static void away_dot_paint(void)",
    "static void away_beacon_write(void)",
    "static u32 away_key_act(u32 kw)",
    "static u32 away_try_menu(void)",
    "static void nova_release_run(u32 reason, u32 notice, u32 hold)",
    "static void nova_release_finish(void)",
)


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def norm(p):
    """one line-ending convention: this tree mixes CRLF/LF."""
    return Path(p).read_bytes().replace(b"\r\n", b"\n")


def nm_map(nm_path) -> dict:
    out = {}
    for line in Path(nm_path).read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3:
            out[parts[2]] = (parts[1], int(parts[0], 16))
    return out


def strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def func_body(text: str, signature: str) -> str:
    """the text from a function DEFINITION (a prototype does not match) to its closing brace."""
    start = 0
    while True:
        k = text.index(signature, start)
        i = k + len(signature)
        while i < len(text) and text[i].isspace():
            i += 1
        if i < len(text) and text[i] == "{":
            break
        start = k + 1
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
    raise ValueError("unbalanced braces after %r" % signature)


def relay_block(disasm: str):
    """(mnemonics, lines) of <lut3d_relay>, from llvm-objdump -d output."""
    lines = disasm.splitlines()
    body, on = [], False
    for ln in lines:
        if re.search(r"<lut3d_relay>:", ln):
            on = True
            continue
        if on:
            if re.match(r"^[0-9a-f]+ <", ln) or not ln.strip():
                break
            m = re.match(r"^\s*[0-9a-f]+:\s+[0-9a-f ]+\s+([a-z][a-z0-9.]+)", ln)
            if m:
                body.append((m.group(1), ln))
    return body


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", default=str(HERE / "out" / "navv35.elf"))
    ap.add_argument("--bin", default=str(HERE / "out" / "navv35.bin"))
    ap.add_argument("--sealed", default=str(HERE / "out" / "navv35.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    ap.add_argument("--disasm", default=str(HERE / "out" / "navanav.disasm.txt"))
    a = ap.parse_args()
    binp, sealed, nm = Path(a.bin), Path(a.sealed), Path(a.nm)
    raw = binp.read_bytes()
    blob = sealed.read_bytes()
    syms = nm_map(nm)
    src = (HERE / "navanav.c").read_text(encoding="utf-8").replace("\r\n", "\n")
    p_src = (PARENT / "navanav.c").read_text(encoding="utf-8").replace("\r\n", "\n")
    src_nc = strip_comments(src)
    lut = (HERE / "lut_hook.c").read_text(encoding="utf-8").replace("\r\n", "\n")
    lut_nc = strip_comments(lut)
    lite_nc = strip_comments((HERE / "lut3d_lite.c").read_text(encoding="utf-8")
                             .replace("\r\n", "\n"))
    hdr_nc = strip_comments((HERE / "lut_hook.h").read_text(encoding="utf-8")
                            .replace("\r\n", "\n"))
    entry_pre = func_body(src_nc, "int entry(u32 status)")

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
                       env={"PYTHONIOENCODING": "utf-8"})
    ck(r.returncode == 0, "A: kit/payload_seal.py verify accepts it",
       (r.stdout or "").strip()[-80:])
    released = ROOT / "out" / "GX9LDR_NAVV31.BIN"
    ck(released.exists() and sha(PARENT / "out" / "navv31.sealed.bin") == sha(released),
       "A: port/gx9/navv31/out/navv31.sealed.bin still equals the released navv31 BIN")

    # ---- B the diff map ----------------------------------------------------------------------
    print("\nB the diff map: exactly six payload sources differ from navv31")
    for name in SOURCES:
        mine, theirs = HERE / name, PARENT / name
        same = theirs.exists() and norm(mine) == norm(theirs)
        if name in EXPECTED_CHANGED:
            ck(not same, "B: %-16s CHANGED (as documented)" % name,
               "sha %s vs %s" % (sha(mine)[:12], sha(theirs)[:12] if theirs.exists() else "-"))
        else:
            ck(same, "B: %-16s == navv31/%-16s" % (name, name),
               "" if same else "sha %s vs %s" % (sha(mine)[:12],
                                                 sha(theirs)[:12] if theirs.exists() else "-"))
    changed = sorted(f.name for f in HERE.iterdir() if f.suffix in (".c", ".h", ".S")
                     and (PARENT / f.name).exists() and norm(f) != norm(PARENT / f.name))
    ck(changed == sorted(EXPECTED_CHANGED),
       "B: the changed-source SET is exactly the six expected files", str(changed))
    for sig in UNTOUCHED_FUNCS:
        same = func_body(src, sig) == func_body(p_src, sig)
        ck(same, "B: %s is byte-identical to navv31 (the fix does not touch it)"
           % sig.split("(")[0].split()[-1], "" if same else "differs")

    # ---- C one release path ------------------------------------------------------------------
    print("\nC one implementation of every release step")
    ck(src_nc.count("static void nova_release_run(u32 reason, u32 notice, u32 hold)") == 1,
       "C: nova_release_run() defined once")
    ck(src_nc.count("static void nova_release_finish(void)") == 1,
       "C: nova_release_finish() defined once")
    lh_nc = lut_nc
    ck(lh_nc.count("static u32 restore_sections(void)") == 1,
       "C: restore_sections() defined once")
    ck(lh_nc.count("restore_sections();") == 2,
       "C: restore_sections() has exactly two call sites (the release and the no-patch branch)",
       lh_nc.count("restore_sections();"))
    ck(lh_nc.count("u32 lut3d_hook_release(void)") == 1,
       "C: lut3d_hook_release() defined once")
    ck(lh_nc.count("u32 lut3d_hook_restore_leftover(void)") == 1,
       "C: the UNINSTALL leftover restore is still one function")
    p_nc = strip_comments(p_src)
    ck(src_nc.count("nova_release_run(") == p_nc.count("nova_release_run("),
       "C: the number of nova_release_run() call sites is navv31's",
       "%d vs %d" % (src_nc.count("nova_release_run("), p_nc.count("nova_release_run(")))
    ck(src_nc.count("lut3d_hook_release()") == 1,
       "C: lut3d_hook_release() is called exactly once in navanav.c",
       src_nc.count("lut3d_hook_release()"))
    ck(src_nc.count("rbad") == p_nc.count("rbad"),
       "C: the release report's rbad= bookkeeping is unchanged",
       "%d vs %d" % (src_nc.count("rbad"), p_nc.count("rbad")))

    # ---- D F1 structure ----------------------------------------------------------------------
    print("\nD F1: the per-boot nonce signature")
    ck("#define LUT_SIG_SHADOW      0x06359738u" in hdr_nc or
       re.search(r"#define LUT_SIG_SHADOW\s+0x06359738u", hdr_nc) is not None,
       "D: LUT_SIG_SHADOW is the analysed address 0x06359738")
    ck("static u32 shadow_read(void)" in lut_nc, "D: shadow_read() exists")
    ck(re.search(r"for \(u = 0; u < 2u; u\+\+\)", lut_nc) is not None and
       "LUT_SIG_SHADOW + u * 8u" in lut_nc, "D: both units (unit*8 step) are read")
    ck("g_lut3d_shadow[u][i] = p_peek8(a + i);" in lut_nc,
       "D: the shadow is read with plain firmware-RAM loads (p_peek8)")
    ck("static u32 nonce_seed(void)" in lut_nc and "p_ticks()" in
       func_body(lut_nc, "static u32 nonce_seed(void)"),
       "D: the nonce seed is p_ticks()")
    ck("0x7FEB352Du" in lut_nc and "0x846CA68Bu" in lut_nc,
       "D: the seed is mixed with two integer multipliers (no division, freestanding)")
    nb = func_body(lut_nc, "static void lut3d_nonce_apply(u32 serial_in, u32 *serial_out)")
    ck("hi = serial_in & 0xFF000000u;" in nb,
       "D: the serial's HIGH byte (the rung/card encoding) is preserved")
    ck("*serial_out = hi | low;" in nb,
       "D: only the low 24 bits are replaced")
    ck("lut3d_sig_equal(cand, g_lut3d_shadow[u])" in nb,
       "D: the collision test uses the firmware's own compare rule")
    ck("low = (low + 1u) & 0x00FFFFFFu;" in nb,
       "D: a collision is escaped by nudging the low 24 bits by one")
    eq = func_body(lite_nc, "u32 lut3d_sig_equal(const u8 *a, const u8 *b)")
    for frag in ("a[0] != b[0]", "a[1] != b[1]", "a[2] != b[2]", "a[4] != b[4]", "a[5] != b[5]",
                 "a[6] != b[6]", "a[7] != b[7]"):
        ck(frag in eq, "D: the compare reads %s" % frag)
    ck("a[3]" not in eq, "D: byte 3 is NOT compared (the firmware ignores it)")
    sb = func_body(lite_nc, "void lut3d_sig_bytes(u8 *sig, u32 serial)")
    ck("sig[3] = 'L';" in sb, "D: byte 3 stays 'L'")
    ck("0x5800u | (serial >> 24)" in sb, "D: u16@4 keeps 0x5800|serial>>24")
    ck("sig[6] = 0x33u;" in sb and "sig[7] = 0x4Cu;" in sb, "D: u16@6 keeps the '3L' magic")
    ref = func_body(lut_nc, "static void lut3d_str_refresh(void)")
    ck("lut3d_nonce_apply(s, &g_lut3d_serial[1]);" in ref,
       "D: every rung refresh routes through the nonce (a strength change cannot drop it)")
    init = func_body(lut_nc, "void lut3d_init(void)")
    ck("if (g_lut3d_nonce_on) (void)shadow_read();" in init and
       init.index("(void)shadow_read();") < init.index("lut3d_str_refresh();"),
       "D: lut3d_init() reads the shadow (F1 armed) BEFORE the first serial is built")
    ck("if (!g_lut3d_nonce_on) { *serial_out = serial_in; return; }" in nb,
       "D: with F1 not armed, the serial is navv31's byte for byte (AWAY=0 equivalence)")
    ck("lut3d_set_nonce(cfg.away ? 1u : 0u);" in entry_pre,
       "D: entry() arms the nonce from cfg.away, before lut3d_init()")
    ck(entry_pre.index("lut3d_set_nonce(cfg.away ? 1u : 0u);") < entry_pre.index("lut3d_init();"),
       "D: the arming call comes before the tables are built")
    ck("g_lut3d_serial[0] = 0x4E564C31u;" in init,
       "D: the identity table's serial stays the fixed 'NVL1' (only the card table gets a nonce)")
    for name in ("lut3d_sig_equal", "lut3d_nonce_apply", "shadow_read", "nonce_seed",
                 "g_lut3d_lr_first", "lut3d_sig_bytes", "lut3d_section_flags",
                 "lut3d_section_unit", "lut3d_shadow_ok", "lut3d_nonce"):
        ck(name in syms, "D: the linked image exports %s" % name,
           hex(syms[name][1]) if name in syms else "-")
    keys_new = set(re.findall(r'key_match\(cfgbuf, i, "([A-Z0-9_]+)"\)', src_nc))
    keys_old = set(re.findall(r'key_match\(cfgbuf, i, "([A-Z0-9_]+)"\)', p_src.replace("\r\n", "\n")))
    ck(keys_new == keys_old, "D: navv35 adds NO CFG key (the parser's key set is navv31's)",
       str(sorted(keys_new ^ keys_old)))

    # ---- E F3 structure ----------------------------------------------------------------------
    print("\nE F3: truth logging and the boot beacon")
    ck("LUT3D_FLAGS_FULL" not in src_nc, "E: the log no longer prints the LUT3D_FLAGS_FULL constant")
    ck("LUT3D_MODE_CUSTOM" not in src_nc,
       "E: the log no longer prints the LUT3D_MODE_CUSTOM constant")
    logb = func_body(src_nc, "static void log_emit(u32 mode)")
    ck("lut3d_section_flags(1u)" in logb and "lut3d_section_mode(1u)" in logb,
       "E: lutflags=/lutmode= are reads of the kind-1 slot-0 section")
    for tok in (" lutunit=", " lutsig=0x", " lutshadow=0x", " lutshadowok=", " lutnonce=0x",
                " lutnstep=", " lutlr0=0x", " t_install_ms="):
        ck(tok in logb, "E: the log contains %s" % tok.strip())
    lutblk_start = logb.index("if (cfg.lutprobe || cfg.luthook)")
    awayblk_start = logb.index("if (cfg.away) {")
    lutsig_pos = logb.index(" lutsig=0x")
    ck(lutblk_start < lutsig_pos < awayblk_start,
       "E: the F1/F3 fields are inside the LUT block (only a LUT card prints them)")
    ck("lut3d_sig_bytes_of(lsel, sig);" in logb,
       "E: lutsig= is the signature of the SELECTED table (identity or card)")
    ck("lut3d_shadow_bytes(u, shd);" in logb, "E: lutshadow= is the per-UNIT shadow")
    beacon = func_body(src_nc, "static void boot_beacon_write(void)")
    ck("when=boot" in beacon, "E: the beacon line carries when=boot")
    ck("t_boot_ms=" in beacon, "E: the beacon carries the boot tick")
    ck("p_file_write(LOG_PATH, g_logbuf, n)" in beacon,
       "E: the beacon goes to the SAME log file (one shared static buffer)")
    ck(src_nc.count("boot_beacon_write();") == 1, "E: the beacon is written from exactly one place")
    ck("if (cfg.away && !cfg.uninstall) boot_beacon_write();" in src_nc,
       "E: the beacon is AWAY-only (AWAY=0 stays navv31 byte-for-byte) and never for UNINSTALL")

    # ---- F F4 structure ----------------------------------------------------------------------
    print("\nF F4: the AWAYDOT discriminator")
    dot = func_body(src_nc, "static void away_dot_paint(void)")
    ck(dot.count("AWAY_DOT_WORD") == 2, "F: the marker writes two words per row")
    ck("st.back" in dot, "F: it paints the back buffer the next swap scans")
    ck("SCR_W - 4u" in dot, "F: it is at the top-right corner (SCR_W - 4)")
    ck("for (y = 0; y < 2u; y++)" in dot, "F: two rows")
    ck("(u32)y * st.stride" in dot, "F: at the record's stride")
    ck("#define AWAY_DOT_WORD      0xFF00FFFFu" in src_nc or
       re.search(r"#define AWAY_DOT_WORD\s+0xFF00FFFFu", src_nc) is not None,
       "F: the marker word is opaque magenta 0xFF00FFFF")
    ck('key_match(cfgbuf, i, "AWAYDOT")' in src_nc, "F: AWAYDOT is parsed")
    ck("cfg.awaydot = 0u;" in src_nc, "F: AWAYDOT defaults to 0 (off)")
    ck(src_nc.count("if (cfg.awaydot) away_dot_paint();") == 1,
       "F: the paint has exactly one call site")
    passb = func_body(src_nc, "u32 hook_swap(u32 surface, u32 *idxp)")
    pi = passb.index("if (away_pass_state())")
    ci = passb.index("if (cfg.awaydot) away_dot_paint();")
    di = passb.index("if (cfg.awaylog && --st.logper")
    ck(pi < ci < di, "F: it is inside the AWAY pass branch (and before the log counter)")
    ck(src_nc.count("awaydot=") >= 1 and src_nc.count("awaydots=") >= 1,
       "F: the log reports awaydot= (requested) and awaydots= (paints)")

    # ---- G the boot order --------------------------------------------------------------------
    print("\nG the boot order: cfg_load -> beacon -> gates -> LUT -> install -> AWAY -> OSD skip")
    entry = func_body(src_nc, "int entry(u32 status)")
    order = [
        ("cfg_load();", "cfg_load"),
        ("if (cfg.away && !cfg.uninstall) boot_beacon_write();", "boot beacon"),
        ("if (cfg.uninstall)", "UNINSTALL"),
        ("if (cfg.fuse || cfg.safe || cfg.idgate)", "the gates"),
        ("lut3d_set_nonce(cfg.away ? 1u : 0u);", "F1 arming"),
        ("lut3d_init();", "lut3d_init"),
        ("iw = install();", "install()"),
        ("st.away = 1u;", "AWAY arm"),
        ("st.osdst = osd_off_install();", "the OSD install"),
        ("st.away_lutw = lut3d_menu_apply(1u, 1u);", "the LUT auto-arm"),
        ("v21_looks_sync();", "the Looks sync"),
        ("if (cfg.draw && !cfg.away)", "the paint"),
    ]
    pos, cur = [], 0
    for tok, _ in order:                 # sequential: several tokens also appear earlier in entry()
        i = entry.index(tok, cur)
        pos.append(i)
        cur = i
    ck(pos == sorted(pos), "G: the twelve boot steps are in the documented order",
       str([(order[i][1], hex(pos[i])) for i in range(len(order))]))
    ck(entry.index("dly_tsk(cfg.settle_ms);") > entry.index("lut3d_init();"),
       "G: the LUT tables are still prepared BEFORE the settle")
    ck(entry.index("iw = install();") < entry.index("st.away_lutw = lut3d_menu_apply(1u, 1u);"),
       "G: the auto-arm is still after install()")
    ck("st.osdskip = 1u;" in entry, "G: an AWAY flight still skips the OSD plane")

    # ---- H RAM -------------------------------------------------------------------------------
    print("\nH RAM: the slot budget and the growth vs navv31")
    bss_start = syms["__bss_start"][1]
    end = syms["_end"][1]
    bss = end - bss_start
    ck(end <= SLOT_END, "H: _end 0x%08X stays below memplan slot_end 0x%08X (headroom %d B)"
       % (end, SLOT_END, SLOT_END - end))
    size = (HERE / "out" / "navanav.size.txt").read_text(encoding="utf-8")
    psize = (PARENT / "out" / "navanav.size.txt").read_text(encoding="utf-8")
    m = re.search(r"(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", size)
    pm = re.search(r"(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", psize)
    text, data, bss_sz = int(m.group(1)), int(m.group(2)), int(m.group(3))
    t31, d31, b31 = int(pm.group(1)), int(pm.group(2)), int(pm.group(3))
    # llvm-size's "data" column is .data + .got; the GOT legitimately grows by one literal per new
    # symbol reference, so the .data SECTION is compared from the ELF section table instead.
    def data_sec(readelf):
        mm = re.search(r"\] \.data\s+\S+\s+[0-9a-f]+\s+[0-9a-f]+\s+([0-9a-f]+)", readelf)
        return int(mm.group(1), 16) if mm else -1

    d_now = data_sec((HERE / "out" / "navanav.readelf.txt").read_text(encoding="utf-8"))
    d_31 = data_sec((PARENT / "out" / "navanav.readelf.txt").read_text(encoding="utf-8"))
    print("     navv31: text %d (data col %d) .data %d bss %d" % (t31, d31, d_31, b31))
    print("     navv35: text %d (data col %d) .data %d bss %d   (+%d / +%d / +%d)"
          % (text, data, d_now, bss_sz, text - t31, d_now - d_31, bss_sz - b31))
    ck(d_now == d_31, "H: the .data SECTION did not change (no new initialised global)",
       "%d/%d" % (d_now, d_31))
    ck(d_now <= DATA_SLOT, "H: .data stays inside its 8 KiB slot", d_now)
    ck(0 < text - t31 < 0x800, "H: the fix costs <2 KiB of .text", text - t31)
    ck(0 < bss_sz - b31 < 0x100, "H: the new state is a few counters (<256 B)", bss_sz - b31)
    ck(abs(bss_sz - bss) <= 8, "H: the section table and the symbol table agree on .bss (<=8 B)",
       "%d/%d" % (bss_sz, bss))

    # ---- I the relay -------------------------------------------------------------------------
    print("\nI the relay: still zero-stack, and it now latches the first apply LR")
    disasm = Path(a.disasm).read_text(encoding="utf-8", errors="replace")
    body = relay_block(disasm)
    ck(len(body) > 40, "I: the relay disassembly was found (%d instructions)" % len(body))
    ops = [m for m, _ in body]
    ck(ops[:5] == ["ldr", "ldr", "cbnz", "bic", "str"],
       "I: the relay starts with the F3 first-LR latch (ldr/ldr/cbnz/bic/str)", str(ops[:6]))
    ck("push" not in ops and "pop" not in ops, "I: no push/pop")
    ck("bl" not in ops and "blx" not in ops, "I: no bl/blx")
    ck(not any(re.search(r"\b(sub|add)(s|\.w)?\s+sp\b", ln) for _, ln in body),
       "I: no stack pointer arithmetic")
    ck(syms.get("g_lut3d_lr_first", ("", 0))[1] != 0,
       "I: g_lut3d_lr_first is a linked symbol", hex(syms.get("g_lut3d_lr_first", ("", 0))[1]))
    ck(syms.get("lut3d_relay", ("", 0))[1] != 0, "I: lut3d_relay is linked",
       hex(syms.get("lut3d_relay", ("", 0))[1]))
    ck(syms.get("g_lut3d_serial", ("", 0))[1] != 0 and syms.get("g_lut3d_pack", ("", 0))[1] != 0,
       "I: the relay's data symbols are still exported")
    ck(len(blob) - len(raw) == 40 and len(raw) < 0x48000,
       "I: the image still fits the loader slot", "%d B" % len(raw))

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d static checks: the diff is the six expected files, F1/F3/F4 are structurally "
          "present, the functions that must not move are identical, the release path is still one "
          "path, and the payload still fits its slot." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
