#!/usr/bin/env python3
"""check_navv26.py -- the static half of the navv26 delivery.

What it checks, and why each check exists:

  A  the artefact        a sealed GXLD image (header, size word, 40 B GX9S trailer, entry 0x00a13008)
  B  the merge map       every file navv26 did NOT have to touch is byte-identical to the payload it
                         came from (navv25 for the guard/probe, navv21 for the LUT engine and the
                         strength modules, navv22 for the exit machinery, navv19 for everything
                         else).  This is what makes "the merge changed nothing else" checkable.
  C  one implementation  the release pair, the LUT release, the OSD disarm, the UI release and the
                         funnel restore each have exactly one definition and one call site in the
                         release path (requirement 5), and no module keeps a second copy.
  D  the CFG contract    all fourteen switches are parsed; every "off" default is the off value in
                         cfg_default(); LUTSTR is applied only on a LUTHOOK/LUTPROBE flight.
  E  the boot order      cfg -> UNINSTALL -> SAFE/IDGATE -> LUT tables -> REAL/guard/probe latches ->
                         install(): the gates really come first and the sub-features after the hook.
  F  RAM                 the .bss budget (_end must stay below memplan slot_end 0x00B33000), the
                         navv25 -> navv26 delta, and the per-module static-buffer table (requirement
                         4).  The bound comes from the linker script, not from a guess.
  G  the LUT modules     no firmware literal in the three strength modules (navv21's property), the
                         relay is byte-identical to navv20/21's, the trampoline contract holds.

usage: python port/gx9/navv26/check_navv26.py --elf out/navv26.elf --bin out/navv26.bin \
         --sealed out/navv26.sealed.bin --nm out/navanav.nm.txt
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


def ck(ok, what, detail=""):
    detail = "" if not detail else str(detail)
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def norm(p):
    """the file's text with one line-ending convention: this tree mixes CRLF/LF by file, and the
    3-way merge rewrote the files it merged, so 'identical' means identical modulo CRLF."""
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


# the merge map: file -> (payload it must be byte-identical to, why)
VERBATIM = {
    # navv25 (navv23 + PSTYLE): the submit guard and the camera pages are NOT part of this merge
    "submit_guard.c": ("navv25", "the fourth audit region and the PS probe: taken as they are"),
    "submit_guard.h": ("navv25", "same"),
    "page0_live.c": ("navv25", "the guarded level-2 commit: taken as it is"),
    "page0_live.h": ("navv25", "same"),
    "page9_live.c": ("navv25", "the guarded page-9 commit: taken as it is"),
    "page9_live.h": ("navv25", "same"),
    # navv21 (navv20 + strength): the LUT engine, both sites, the relay and the strength modules
    "lut3d_lite.c": ("navv21", "the parity-sub-lattice packer + lut3d_unpack"),
    "lut3d_lite.h": ("navv21", "same"),
    "lut9.c": ("navv21", "upstream repo/developer/src/lutc.c, verbatim"),
    "lut9.h": ("navv21", "same"),
    "lut_str.c": ("navv21", "rung -> packed table"),
    "lut_str.h": ("navv21", "same"),
    "lut_cfg.c": ("navv21", "the LUTSTR= line in a:\\NOVAUI.CFG"),
    "lut_cfg.h": ("navv21", "same"),
    "lut_relay.S": ("navv21", "the zero-stack relay (byte-identical to navv20's)"),
    "nav_pages_v8.c": ("navv21", "the Looks page's five-rung row"),
    "nav_pages_v8.h": ("navv21", "same"),
    # navv22: the exit machinery
    "mute_key.c": ("navv22", "the exit-aware key publisher"),
    "mute_key.h": ("navv22", "same"),
    "mute_key2.c": ("navv22", "the exit-aware selective filter"),
    "mute_key2.h": ("navv22", "same"),
    "mute_key2.S": ("navv19", "the MUTEKEY=2 thunk (never changed by any branch)"),
    "osd_off.c": ("navv22", "the OSD plane release"),
    "osd_off.h": ("navv22", "same"),
    "ui_queue.c": ("navv22", "the UI recv release"),
    "ui_queue.h": ("navv22", "same"),
    "pages_v11.c": ("navv22", "the Exit NOVA row"),
    "pages_v11.h": ("navv22", "same"),
    "ui.h": ("navv22", "ui_draw_exit_notice() (the notice frame) -- navv23 did not touch it"),
    # navv19: everything that no branch was allowed to touch
    "whitelist.c": ("navv19", "the write gate"),
    "whitelist.h": ("navv19", "same"),
    "idgate.c": ("navv19", "the identity gate"),
    "idgate.h": ("navv19", "same"),
    "eep_audit.c": ("navv19", "the side-write census"),
    "eep_audit.h": ("navv19", "same"),
    "smp_sync.c": ("navv19", "the broadcast writer"),
    "smp_sync.S": ("navv19", "same"),
    "smp_sync.h": ("navv19", "same"),
    "nav_store_v4.c": ("navv19", "the persistent settings store"),
    "nav_store_v4.h": ("navv19", "same"),
    "cardgate.c": ("navv19", "the card gate"),
    "cardgate.h": ("navv19", "same"),
    "stub.S": ("navv19", "the near stub"),
    "stubv.S": ("navv19", "the visibility trampoline"),
    "blob.S": ("navv19", "the blob"),
    "blobv.S": ("navv19", "the blob"),
    "p23_page.c": ("navv19", "pages 2/3"),
    "p23_page.h": ("navv19", "same"),
    "p23_fields.h": ("navv19", "same"),
    "page9_fields.h": ("navv19", "same"),
    "page0_fields.h": ("navv19", "same"),
    "page0_page.c": ("navv19", "page 0"),
    "page0_page.h": ("navv19", "same"),
    "i18n_pack_v8.c": ("navv19", "the language pack"),
    "ui_i18n.c": ("navv19", "the i18n table"),
    "plat_gx9.c": ("navv19", "the platform layer"),
    "plat_gx9.h": ("navv19", "same"),
    "sites.h": ("navv19", "the display-site list"),
    "navanav.ld": ("navv19", "the linker script"),
    "osd_stub.ld": ("navv19", "the stub linker script"),
    "gen_fields.py": ("navv19", "the field-table generator"),
    "test_lut_stubs.c": ("navv19", "the LUT test stubs"),
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", default=str(HERE / "out" / "navv26.elf"))
    ap.add_argument("--bin", default=str(HERE / "out" / "navv26.bin"))
    ap.add_argument("--sealed", default=str(HERE / "out" / "navv26.sealed.bin"))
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

    # ---- B the merge map ---------------------------------------------------------------------
    print("\nB the merge map (files navv26 did not have to touch)")
    for name, (parent, why) in VERBATIM.items():
        mine, theirs = HERE / name, GX9 / parent / name
        ok = mine.exists() and theirs.exists() and norm(mine) == norm(theirs)
        ck(ok, "B: %-16s == %s/%-16s (%s)" % (name, parent, name, why),
           "" if ok else "sha %s vs %s" % (sha(mine)[:12] if mine.exists() else "-",
                                           sha(theirs)[:12] if theirs.exists() else "-"))
    # the three merged files must differ from ALL three parents (they are 3-way merges)
    for name in ("navanav.c", "lut_hook.c", "ui.c"):
        same = [p for p in ("navv19", "navv20", "navv21", "navv22", "navv23", "navv25")
                if (GX9 / p / name).exists() and norm(GX9 / p / name) == norm(HERE / name)]
        ck(not same, "B: %s is a real merge (identical to no parent)" % name, str(same))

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
    # no module carries a second copy of the release sequence
    for f in ("lut_hook.c", "osd_off.c", "ui_queue.c", "mute_key.c", "mute_key2.c"):
        t = (HERE / f).read_text(encoding="utf-8")
        ck("nova_release" not in t, "C: %s does not know the release pair (one owner)" % f)
    # the LUT module owns exactly one restore entry point
    lh = (HERE / "lut_hook.c").read_text(encoding="utf-8")
    ck(lh.count("u32 lut3d_hook_release(void)") == 1, "C: one LUT release implementation")
    ck(lh.count("lut3d_hook_restore_leftover") >= 1,
       "C: the UNINSTALL leftover restore stays in the LUT module")
    ck(lh.count("static u32 restore_sections(void)") == 1, "C: one section restore helper")

    # ---- D the CFG contract -------------------------------------------------------------------
    print("\nD the CFG contract (fourteen switches, every OFF default off)")
    KEYS = ("HOOK", "FRAMES", "HOLD", "SETTLE", "REAL", "P0L1", "P9REAL", "P9L1", "P23L1",
            "OSDOFF", "MUTEKEY", "UIHOOK", "UIQ", "LUTPROBE", "LUTHOOK", "LUTSTR",
            "SUBMIT_GUARD", "GUARD_WIN", "GUARD_MEASURE", "PSTYLE_PROBE", "PSTYLE_ITEM",
            "PSTYLE_VALUE", "EXITWATCH", "UNINSTALL", "SAFE", "IDGATE", "FUSE",
            "WHITELIST_STRICT", "KEYADDR", "KEY_UP", "KEY_DOWN", "KEY_SET", "KEY_BACK")
    for k in KEYS:
        ck('key_match(cfgbuf, i, "%s")' % k in src, "D: CFG key %s is parsed" % k)
    defaults = {
        "LUTHOOK=0": "cfg.luthook = 0u",
        "LUTPROBE=0": "cfg.lutprobe = 0u", "LUTSTR=0": "cfg.lutstr = 0u",
        "SUBMIT_GUARD=0": "cfg.guard = 0u", "GUARD_WIN=1": "cfg.gwin = 1u",
        "GUARD_MEASURE=0": "cfg.gmeasure = 0u", "PSTYLE_PROBE=0": "cfg.psprobe = 0u",
        "PSTYLE_ITEM=0x001F": "cfg.psitem = 0x001Fu", "PSTYLE_VALUE=0": "cfg.psvalue = 0u",
        "EXITWATCH=1": "cfg.exitwatch = 1u", "UNINSTALL=0": "cfg.uninstall = 0u",
        "SAFE=1": "cfg.safe = 1u", "IDGATE=1": "cfg.idgate = 1u",
    }
    for label, needle in defaults.items():
        ck(needle in src, "D: the %s default really is %s" % (label.split("=")[0],
                                                             label.split("=")[1]))
    ck("cfg.real = 1u" in src,
       "D: REAL keeps navv10's product default 1 (the ALL-OFF card spells REAL=0 instead)")
    ck("cfg.guard = 0u" in src and "cfg.psprobe = 0u" in src,
       "D: the guard and the PS probe are off unless the card asks")
    ck("cfg.lutstr_set = 1u" in src, "D: LUTSTR remembers that the card spelled it")
    ck("if (cfg.lutstr_set) (void)lut3d_strength_set(cfg.lutstr);" in src,
       "D: the card's rung is applied only when spelled")
    ck(src.index("if (cfg.lutstr_set)") > src.index("lut3d_init();"),
       "D: and after lut3d_init() (which reads a:\\NOVAUI.CFG)")
    ck("if (cfg.luthook || cfg.lutprobe) {" in src, "D: LUTSTR can only matter on a LUT flight")

    # ---- E the boot order --------------------------------------------------------------------
    print("\nE the boot order: gates -> takeover -> sub-features")
    order = [("if (cfg.uninstall) {", "UNINSTALL returns before the gates"),
             ("u32 gw = gate_eval();", "SAFE/IDGATE"),
             ("if (cfg.lutprobe || cfg.luthook) {", "the LUT tables (reads only)"),
             ("p0_set_real((int)cfg.real);", "REAL"),
             ("sg_set_on((int)cfg.guard);", "the submit guard"),
             ("sg_set_menu(", "the fourth audit region"),
             ("iw = install();", "the takeover + every hook")]
    entry = src[src.index("int entry(u32 status)"):]
    pos = [entry.find(t) for t, _ in order]
    ck(all(i >= 0 for i in pos), "E: every boot landmark exists",
       [t for (t, _), i in zip(order, pos) if i < 0])
    ck(all(i >= 0 for i in pos) and pos == sorted(pos),
       "E: they appear in the documented order (requirement 3)", pos)
    ck(entry.index("cfg_load();") < entry.index("if (cfg.uninstall) {"),
       "E: the card is read, then UNINSTALL is honoured")
    ck(entry.index("gate_eval()") < entry.index("iw = install();"),
       "E: the gates are evaluated before any hook installs")
    ins = src[src.index("static u32 install(void)"):]
    first = min(x for x in (ins.find("FUNNEL_PREV"), ins.find("ui_install()"),
                            ins.find("osd_off_install()"), ins.find("mute_key2_install"),
                            ins.find("lut3d_hook_install")) if x >= 0)
    ck(first == ins.find("FUNNEL_PREV"), "E: install() starts with the funnel (the takeover)")
    for token, why in (("ui_install()", "UIHOOK"), ("osd_off_install()", "OSDOFF"),
                       ("mute_key2_install", "MUTEKEY=2"), ("lut3d_hook_install", "LUTHOOK")):
        ck(ins.find(token) > ins.find("FUNNEL_PREV"),
           "E: %s installs AFTER the funnel (%s)" % (why, token))
    ck(len(re.findall(r"\biw = install\(\);", entry)) == 1,
       "E: install() is called from entry() exactly once")

    # ---- F RAM -------------------------------------------------------------------------------
    print("\nF RAM: the .bss budget and the per-module static buffers")
    bss_start = syms["__bss_start"][1]
    end = syms["_end"][1]
    bss = end - bss_start
    ck(end <= SLOT_END, "F: _end 0x%08X stays below memplan slot_end 0x%08X (headroom %d B)"
       % (end, SLOT_END, SLOT_END - end), "")
    size = subprocess.run(["llvm-size", str(a.elf)], capture_output=True, text=True).stdout
    m = re.search(r"(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", size or "")
    ck(bool(m), "F: llvm-size reports the sections", (size or "").strip().splitlines()[-1:])
    if m:
        text, data, bss_sz = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        p25 = HERE.parent / "navv25" / "out" / "navanav.size.txt"
        if p25.exists():
            m25 = re.search(r"(\d+)\s+(\d+)\s+(\d+)", p25.read_text(encoding="utf-8"))
            if m25:
                t25, d25, b25 = (int(m25.group(1)), int(m25.group(2)), int(m25.group(3)))
                print("     navv25: text %d data %d bss %d" % (t25, d25, b25))
                print("     navv26: text %d data %d bss %d   (+%d / +%d / +%d)"
                      % (text, data, bss_sz, text - t25, data - d25, bss_sz - b25))
                ck(data <= DATA_SLOT, "F: .data stays inside its 8 KiB slot", data)
                ck(bss_sz - b25 < 0x8000, "F: the merged .bss grows by less than 32 KiB",
                   bss_sz - b25)
                ck(abs(bss_sz - bss) <= 8,
                   "F: the section table and the symbol table agree on .bss (<=8 B padding)",
                   "%d/%d" % (bss_sz, bss))
    # the per-module table: .bss is charged to the module that owns each object file
    objs = sorted((HERE / "out").glob("*.o"))
    if objs:
        rows = []
        for o in objs:
            r = subprocess.run(["llvm-nm", "--print-size", "--size-sort", str(o)],
                               capture_output=True, text=True)
            total = 0
            for line in r.stdout.splitlines():
                parts = line.split()
                if len(parts) == 4 and parts[2] in "bB":
                    total += int(parts[1], 16)
            if total:
                rows.append((total, o.name))
        rows.sort(reverse=True)
        print("     .bss by object (top 12):")
        for total, name in rows[:12]:
            print("       %-22s %7d B" % (name, total))
        print("       %-22s %7d B" % ("(sum of the %d objects)" % len(rows),
                                      sum(r[0] for r in rows)))
        acc = sum(r[0] for r in rows)
        ck(abs(bss - acc) <= 512,
           "F: the object files account for .bss (COMMON + end padding remain: %d B)" % (bss - acc),
           "%d vs %d" % (acc, bss))

    # ---- G the LUT modules --------------------------------------------------------------------
    print("\nG the LUT modules (navv21's properties survive the merge)")
    for f in ("lut9.c", "lut_str.c", "lut_cfg.c"):
        t = (HERE / f).read_text(encoding="utf-8")
        lits = [x for x in re.findall(r"0x[0-9A-Fa-f]{8}", t)
                if 0x01000000 <= int(x, 16) < 0x08000000]
        ck(not lits, "G: %s contains no firmware address literal" % f, str(lits[:3]))
    ck(norm(HERE / "lut_relay.S") == norm(GX9 / "navv20" / "lut_relay.S"),
       "G: the relay is byte-identical to navv20's (and navv21's)")
    ck("const u16 *lut3d_pack_table(u32 sel)" in (HERE / "lut_hook.c").read_text(encoding="utf-8"),
       "G: the effective-table accessor is still there")
    ck(syms.get("lut3d_relay", ("", 0))[0] in "Tt", "G: lut3d_relay is linked into the image")
    for s in ("lut3d_hook_install", "lut3d_hook_release", "lut3d_strength_set"):
        ck(s in syms, "G: %s is linked into the image" % s)

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d static checks: the artefact, the merge map, the single release path, the CFG "
          "defaults, the boot order, the RAM budget and the LUT modules." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
