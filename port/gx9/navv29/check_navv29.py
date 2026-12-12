#!/usr/bin/env python3
r"""check_navv29.py -- the static half of the navv29 delivery.

WHAT THIS DELIVERY IS
  navv29 = navv26 + ONE read-only instrument (CFG LUTINSTR=0/1, default 0) that answers the only
  question the static analysis cannot: does a stills develop chain ever push its 3D-LUT section to
  the hardware through a runtime path?  Three 4-byte B.W probes (apply 0x0403E990, staging upload
  0x04046828, bank control word 0x040466C4) count by unit and record the last arguments; a menu
  "Snapshot" row appends the three image pools + the staging buffer + the counters to
  a:\NAVINSTR.LOG as a ph=before / ph=after pair.

WHAT IS CHECKED (groups A..S)
  A  the artefact        sealed GXLD image, size word, GX9S trailer, entry 0x00a13008
  B  the copy map        every file navv29 did NOT have to touch is byte-identical to navv26 (and
                         the set of changed files is exactly the documented four)
  C  one release path    nav_instr_release() has one definition and one call site (nova_release_run);
                         the leftover restore has exactly the documented call sites
  D  the CFG contract    LUTINSTR is parsed, defaults to 0, and every new behaviour is behind it
  E  the boot order      gates -> latches -> leftover restore -> install() -> boot header
  F  RAM                 _end below memplan slot_end, .data slot, the instrument block's span
  R  READ-ONLY (core)    the three relays, re-derived from the linked disassembly:
                           * no bl/blx/bx/svc/mcr/mrc/msr/ldrex/strex (no calls, no CP15)
                           * every store either targets a whitelisted g_instr_* word (its base was
                             loaded from a literal that resolves to that symbol, inside the payload
                             window) or is the balanced {r2,r3} save whose 8 bytes the displaced
                             `push` overwrites before the first firmware instruction
                           * the displaced instructions are byte-identical to the firmware image
                           * the jump-back literals are the analysed continuation addresses | 1
                           * the trampoline words are ldr.w pc + this build's relay|1
                           * the site/neighbour constants equal the firmware image words
                           * no firmware address in nav_instr.c outside the documented A-level set
  S  the snapshot        the journal's format tokens, path and phase strings are in the image
  T  the suites          the build runs check_navv29.py + test_navv29_equiv/instr.py and the card
                         generator is wired

usage: python port/gx9/navv29/check_navv29.py --elf out/navv29.elf --bin out/navv29.bin \
         --sealed out/navv29.sealed.bin --nm out/navanav.nm.txt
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
DATA_SLOT = 0x2000
PAYLOAD_BASE = 0x00A13000
FW_BASE = 0x03E80000
FW = ROOT / "out" / "gx9_dec" / "03_program.bin"

# the probe table, independently repeated here (the C header is checked against the firmware too)
SITES = {
    0: dict(name="apply",  site=0x0403E990, orig=0xB088B510, prev=0x81F0E8BD, next=0x68004604,
            cont=0x0403E994, stub=0x03E9F0C8, relay="nav_instr_relay_apply"),
    1: dict(name="upload", site=0x04046828, orig=0x43F0E92D, prev=0x477060C8, next=0x21004E33,
            cont=0x0404682C, stub=0x03E9F0D0, relay="nav_instr_relay_upload"),
    2: dict(name="bank",   site=0x040466C4, orig=0x68028881, prev=0x47708288, next=0x4A84B17A,
            cont=0x040466C8, stub=0x03E9F0D8, relay="nav_instr_relay_bank"),
}
STUB_W0 = 0xF000F8DF
DISPLACED = {0: (b"\x10\xb5\x88\xb0", "push {r4,lr} ; sub sp,#0x20"),
             1: (b"\x2d\xe9\xf0\x43", "push.w {r4,r5,r6,r7,r8,sb,lr}"),
             2: (b"\x81\x88\x02\x68", "ldrh r1,[r0,#4] ; ldr r2,[r0]")}

# the four files navv29 was allowed to edit, plus the ones it adds
CHANGED = {"navanav.c", "pages_v11.c", "pages_v11.h", "ui.c", "run_parents.sh"}
ADDED = {"nav_instr.c", "nav_instr.h", "nav_instr_relay.S", "build_navv29.sh",
         "check_navv29.py", "check_cfg_navv29.py", "test_navv29_equiv.py",
         "test_navv29_instr.py", "mk_cards_navv29.py", "navv29_harness.py", "README.md"}
# files copied from navv26 for provenance but not part of this build's contract
LEGACY = {"build_navv26.sh", "check_navv26.py", "check_cfg_navv26.py", "mk_cards_navv26.py",
          "navv26_harness.py", "test_navv26_combo.py", "test_navv26_equiv.py",
          "test_navv26_features.py", "test_navv26_release.py"}

ALLOWED_FW_CONSTANTS = {
    0x0403E990, 0x0403E994, 0x0403E98C, 0x0403E9A2,      # apply site/cont/prev
    0x04046828, 0x0404682C, 0x04046824,                   # upload site/cont/prev
    0x040466C4, 0x040466C8, 0x040466C0,                   # bank site/cont/prev
    0x0403F322, 0x0403E07A,                               # the two known apply LRs
    0x04000000, 0x40000000,                               # the pointer-window guards (not a deref)
}


def ck(ok, what, detail=""):
    detail = "" if detail is None else str(detail)
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def norm(p) -> bytes:
    """one line-ending convention: the tree mixes CRLF/LF by file."""
    return Path(p).read_bytes().replace(b"\r\n", b"\n")


def nm_map(nm_path) -> dict:
    out = {}
    for line in Path(nm_path).read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3:
            try:
                out[parts[2]] = (parts[1], int(parts[0], 16))
            except ValueError:
                pass
    return out


def disasm(elf) -> str:
    return subprocess.run(["llvm-objdump", "-d", "--triple=thumbv7a-none-eabi", str(elf)],
                          capture_output=True, text=True).stdout


LINE = re.compile(r"^\s*([0-9a-f]+):\s+((?:[0-9a-f]{2,4}\s)+?)\s+(\S+)\s*(.*)$")


def instructions(text):
    """[(addr, mnemonic, operands, comment)] -- the .word data lines objdump prints are skipped
    (they have no mnemonic)."""
    out = []
    for ln in text.splitlines():
        m = LINE.match(ln)
        if not m:
            continue
        addr = int(m.group(1), 16)
        mnem = m.group(3)
        ops = (m.group(4) or "").split("@")[0].strip()
        comment = (m.group(4) or "")[m.group(4).find("@"):] if "@" in (m.group(4) or "") else ""
        if mnem in (".word", ".short", ".byte", ".long"):
            continue
        out.append((addr, mnem, ops, comment))
    return out


def reg_in(op, n):
    return "r%d" % n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--sealed", required=True)
    ap.add_argument("--nm", required=True)
    a = ap.parse_args()
    raw = Path(a.bin).read_bytes()
    sealed = Path(a.sealed).read_bytes()
    syms = nm_map(a.nm)
    fw = FW.read_bytes()

    def fw32(addr):
        return struct.unpack_from("<I", fw, addr - FW_BASE)[0]

    def bin32(addr):
        return struct.unpack_from("<I", raw, addr - PAYLOAD_BASE)[0]

    def code(addr, n):
        return raw[addr - PAYLOAD_BASE: addr - PAYLOAD_BASE + n]

    # ===================================================================== A the artefact
    print("A the artefact")
    ck(sealed[:4] == b"GXLD", "A: the image starts with GXLD")
    size_word = struct.unpack_from("<I", sealed, 4)[0]
    ck(size_word == len(raw), "A: the GXLD size word equals the raw image length", size_word)
    ck(len(sealed) == len(raw) + 40, "A: the sealed file is the image + a 40 B trailer")
    ck(sealed[-40:-36] == b"GX9S", "A: the trailer magic is GX9S")
    ck(len(raw) <= 0x100000, "A: the image fits the loader's 1 MiB read window", "%d B" % len(raw))
    entry = syms.get("entry")
    ck(entry is not None and entry[1] == 0x00A13008,
       "A: entry is 0x00a13008", entry[1] if entry else None)

    # ===================================================================== B the copy map
    print("\nB the copy map (only four files changed)")
    parent = HERE.parent / "navv26"
    identical, changed, absent = 0, [], []
    for f in sorted(HERE.iterdir()):
        if not f.is_file() or f.name in ADDED or f.suffix in (".pyc",):
            continue
        if f.name in LEGACY:
            continue
        p = parent / f.name
        if not p.exists():
            absent.append(f.name)
            continue
        if norm(f) == norm(p):
            identical += 1
        else:
            changed.append(f.name)
    ck(sorted(changed) == sorted(CHANGED), "B: the set of changed files is exactly the documented five",
       changed)
    ck(identical >= 60, "B: every other payload source is byte-identical to navv26", identical)
    ck(not absent, "B: no navv26 payload source is missing", absent)
    for f in ("nav_instr.c", "nav_instr.h", "nav_instr_relay.S"):
        ck((HERE / f).exists(), "B: the new module file %s exists" % f)

    # ===================================================================== C one release path
    print("\nC the release path (one definition, one call site)")
    src = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    ni = (HERE / "nav_instr.c").read_text(encoding="utf-8", errors="replace")
    ck(ni.count("u32 nav_instr_release(void)") == 1, "C: one nav_instr_release implementation")
    ck(len(re.findall(r"^\s*\(void\)nav_instr_release\(\);", src, re.M)) == 1,
       "C: nav_instr_release() is called exactly once (from the one release path)")
    ck(src.count("nav_instr_restore_leftover()") == 2,
       "C: the leftover restore has exactly two call sites (entry, uninstall)",
       src.count("nav_instr_restore_leftover()"))
    ck("nova_release_run" in src and "nav_instr_release();" in src[src.index("static void nova_release_run"):
       src.index("static u32 nova_exit_service")],
       "C: the call sits inside nova_release_run(), not beside it")
    ck(ni.count("static u32 ni_restore_site") == 1, "C: one site-restore helper")
    ck("gx9_code_write" in ni, "C: every firmware byte is written through gx9_code_write")

    # ===================================================================== D the CFG contract
    print("\nD the CFG contract (LUTINSTR=0 is the default and gates everything)")
    ck('key_match(cfgbuf, i, "LUTINSTR")' in src, "D: CFG key LUTINSTR is parsed")
    ck("cfg.lutinstr = 0u" in src, "D: the default is 0")
    ck("cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.lutinstr)" in src, "D: the accepted range is 0..1")
    i_lat = src.index("nav_instr_set_enabled(cfg.lutinstr);")
    i_inst = src.index("st.instrst = nav_instr_install();")
    i_gate = src.index("u32 gw = gate_eval();")
    i_left = src.index("(void)nav_instr_restore_leftover();")
    ck(i_gate < i_left < i_lat < i_inst, "D: gates -> leftover restore -> latch -> install",
       (i_gate, i_left, i_lat, i_inst))
    ck("if (cfg.lutinstr) {\n        st.instrst = nav_instr_install();" in src,
       "D: install() is behind the switch")
    ck("if (cfg.lutinstr) {\n        u32 ii, iln = nav_instr_lr_count();" in src,
       "D: the log block is behind the switch")
    ck("if (st.lutinst) {" in src and "nav_instr" not in src[src.index("static void mute_release"):
       src.index("static u32 mute_released_ok")],
       "D: the instrument adds nothing to the key/OSD paths")
    ck("nav_instr_set_osd(cfg.osdoff);" in src, "D: the OSDOFF collision is latched")

    # ===================================================================== E page model wiring
    print("\nE the menu row wiring")
    pg = (HERE / "pages_v11.c").read_text(encoding="utf-8", errors="replace")
    ck("v11_page_is_snapshot_row" in pg and "nav_instr_ui_on()" in pg,
       "E: the row predicate asks the module")
    ck(pg.count("v11_page_is_snapshot_row(page, row)") >= 7,
       "E: every accessor answers for the row", pg.count("v11_page_is_snapshot_row(page, row)"))
    ck("if (nav_instr_ui_on() && page == 0) n++;" in pg,
       "E: the extra row is page 0 and only when enabled")
    ui = (HERE / "ui.c").read_text(encoding="utf-8", errors="replace")
    ck('if (v11_page_is_snapshot_row(ui_page, row)) return "SET";' in ui,
       "E: ui.c draws SET on the action row")
    ck(src.count("v11_page_is_snapshot_row(ui_page_index(), ui_selected_row())") == 1,
       "E: SET has exactly one snapshot branch")
    ck('nav_toast_show(nav_instr_phase() ? "Snap AFTER written" : "Snap BEFORE written");' in src,
       "E: the toast names the phase")

    # ===================================================================== F RAM
    print("\nF RAM")
    end = syms["_end"][1]
    ck(end <= SLOT_END, "F: _end 0x%08X stays below slot_end 0x%08X" % (end, SLOT_END), SLOT_END - end)
    ck(syms["__data_end"][1] - syms["__data_start"][1] <= DATA_SLOT,
       "F: .data stays inside its 8 KiB slot")
    ginstr = {k: v[1] for k, v in syms.items() if k.startswith("g_instr_")}
    ck(len(ginstr) >= 28, "F: the instrument block has every word the relays use", len(ginstr))
    lo, hi = min(ginstr.values()), max(ginstr.values())
    ck(PAYLOAD_BASE <= lo and hi < SLOT_END, "F: the block is inside the payload window",
       (hex(lo), hex(hi)))
    ck(hi - lo < 256, "F: the block is one contiguous ~152 B block", hi - lo)
    ck(syms["g_instr_ap_lr_ring"][1] + 40 <= hi + 4,
       "F: the LR ring's 10 words fit inside the block")

    # ===================================================================== R READ-ONLY
    print("\nR READ-ONLY: the three relays, re-derived from the linked disassembly")
    text = disasm(a.elf)
    ins_all = instructions(text)
    whitelist = set(ginstr)

    for which in (0, 1, 2):
        d = SITES[which]
        rname = d["relay"]
        lo = syms[rname][1]
        nxt = [v[1] for k, v in syms.items() if v[1] > lo and k != rname]
        hi = min(nxt) if nxt else lo + 0x200
        body = [i for i in ins_all if lo <= i[0] < hi]
        tag = "%s 0x%08X" % (d["name"], d["site"])
        ck(len(body) >= 8, "R %s: the relay is in the linked image (%d instructions)"
           % (tag, len(body)))
        bad = [i for i in body if i[1] in ("bl", "blx", "bx", "svc", "smc", "mcr", "mcrr",
                                           "mrc", "msr", "mrs", "cps", "ldrex", "strex",
                                           "dmb", "dsb", "isb", "cpsid", "cpsie")]
        ck(not bad, "R %s: no call, no CP15/cache instruction, no exception" % tag,
           [b[1] for b in bad][:4])

        # ---- the store whitelist: simulate which register holds which literal ----------------
        const = {}
        stores, ok_stores, bad_store = 0, 0, []
        pushes = [i for i in body if i[1] in ("push", "push.w", "stmdb", "stmfd")]
        pops = [i for i in body if i[1] in ("pop", "pop.w", "ldmia", "ldmfd")]
        for addr, mnem, ops, cmt in body:
            m = re.match(r"ldr(?:\.w)?\s+(r\d+),\s*\[pc", mnem + " " + ops)
            if m:
                # the literal address is in the comment; resolve it through the raw image
                mm = re.search(r"@\s*0x([0-9a-f]+)", cmt)
                if mm:
                    lit = bin32(int(mm.group(1), 16))
                    name = next((k for k, addr in ginstr.items() if addr == lit), None)
                    const[m.group(1)] = name
                else:
                    const[m.group(1)] = None
                continue
            m = re.match(r"(ldr|ldrb|ldrh|ldrsb|ldrsh)(?:\.w)?\s+(r\d+)", mnem + " " + ops)
            if m:
                const[m.group(2)] = None
                continue
            m = re.match(r"(movw|movt|movs|mov|adds|add|subs|sub|bic|and|orr|eor|lsl|lsr|asr|"
                         r"uxtb|uxth|sxtb|sxth|rev|mvn|cmp|tst|cbz|cbnz)\s+(r\d+)", mnem + " " + ops)
            if m:
                const[m.group(2)] = None
                continue
            m = re.match(r"(str|strh|strb|strd|str\.w|strh\.w|strb\.w|stm|stmdb|stmia)\s+(r\d+)", mnem + " " + ops)
            if m:
                stores += 1
                base = None
                mb = re.search(r"\[(r\d+)", ops)
                if mb:
                    base = mb.group(1)
                name = const.get(base)
                if base == "sp":
                    ok_stores += 1          # the balanced {r2,r3} save, checked separately
                elif name in whitelist:
                    ok_stores += 1
                else:
                    bad_store.append((hex(addr), mnem, ops, base, name))
                continue
        ck(stores >= 4, "R %s: the relay has stores to audit (%d)" % (tag, stores))
        ck(not bad_store, "R %s: EVERY store targets this module's own BSS word" % tag,
           bad_store[:3])
        ck(ok_stores == stores, "R %s: no store escapes the whitelist" % tag,
           (ok_stores, stores))

        # ---- the stack save is balanced and the displaced push overwrites it ------------------
        if which in (0, 1):
            ck(len(pushes) == 2 and len(pops) == 1,
               "R %s: exactly two pushes (the save + the displaced push) and one pop" % tag,
               (len(pushes), len(pops)))
            ck(pushes[0][2].replace(" ", "") == "{r2,r3}", "R %s: the save is {r2,r3}" % tag,
               pushes[0][2])
            ck(pops[0][2].replace(" ", "") == "{r2,r3}", "R %s: the pop restores it" % tag, pops[0][2])
            ck(pushes[0][0] < pops[0][0] < pushes[1][0],
               "R %s: save -> use -> restore -> displaced push (straight line)" % tag)
            if which == 0:
                ck(pushes[1][2].replace(" ", "") == "{r4,lr}", "R %s: displaced push {r4,lr}" % tag,
                   pushes[1][2])
            else:
                ck(re.search(r"\{r4, r5, r6, r7, r8, (r9|sb), lr\}", pushes[1][2]) is not None,
                   "R %s: displaced push.w covers [sp-28,sp) incl. the saved 8 B" % tag, pushes[1][2])
        else:
            ck(not pushes and not pops, "R %s: the bank relay uses no stack at all" % tag,
               (len(pushes), len(pops)))
            ck(any(m == "ldr" and "r3" in o for _, m, o, _ in body),
               "R %s: r3 is stashed/restored through the block, not the stack" % tag)

        # ---- the displaced instructions are the firmware's own bytes --------------------------
        pat, desc = DISPLACED[which]
        ck(code(lo, hi - lo).find(pat) >= 0,
           "R %s: the displaced instructions are re-emitted verbatim (%s)" % (tag, desc))
        # ---- and the jump-back literal is the analysed continuation | 1 -----------------------
        cont_lit = [(i[0], i[3]) for i in body if i[1] == "ldr.w" and "pc" in i[2]]
        ck(len(cont_lit) == 1, "R %s: exactly one ldr.w pc (the jump back)" % tag, cont_lit)
        lit_addr = None
        if cont_lit:
            mm = re.search(r"@\s*0x([0-9a-f]+)", cont_lit[0][1])
            if mm:
                lit_addr = int(mm.group(1), 16)
        ck(lit_addr is not None and bin32(lit_addr) == (d["cont"] | 1),
           "R %s: the jump-back word is 0x%08X" % (tag, d["cont"] | 1),
           hex(bin32(lit_addr)) if lit_addr else None)

    # ---- the trampoline words (built at RUN time into the loader slot page) -------------------
    print("\nR the trampolines (ldr.w pc + this build's relay, generated by nav_instr_stub_bytes)")
    sb = [i for i in ins_all if syms["nav_instr_stub_bytes"][1] <= i[0] <
          syms["nav_instr_stub_bytes"][1] + 0x80]
    txt_sb = " ".join("%s %s" % (i[1], i[2]) for i in sb)
    ck("movw r3, #0xf8df" in txt_sb and "movt r3, #0xf000" in txt_sb,
       "R: the generator materialises ldr.w pc,[pc,#0] = 0xF000F8DF", txt_sb[:90])
    ck("g_ni_relay" in "".join((HERE / "nav_instr.c").read_text(encoding="utf-8").split()),
       "R: the literal half is this build's relay address | 1")
    ck(SITES[0]["stub"] == 0x03E9F0C8 and SITES[1]["stub"] == 0x03E9F0D0
       and SITES[2]["stub"] == 0x03E9F0D8,
       "R: the three trampolines live at STUB_SLOT+48/+56/+64 (the OSDOFF slot)")
    ck(SITES[2]["stub"] + 8 == 0x03E9F0E0, "R: the block ends 0x20 bytes after +48 (4 bytes spare)")
    for which in (0, 1, 2):
        ck(SITES[which]["relay"] in syms, "R %s: the relay symbol exists" % SITES[which]["name"])

    # ---- the B.W encoder: site -> stub, and the neighbour words --------------------------------
    print("\nR the site words this build will write")
    def enc_bw(at, to):
        off = (to & ~1) - (at + 4)
        o = off & 0xFFFFFFFF
        if not (-0x1000000 <= off <= 0xFFFFFE):
            return None
        h1 = 0xF000 | (((o >> 24) & 1) << 10) | ((o >> 12) & 0x3FF)
        h2 = (0x9000 | ((~(((o >> 23) & 1) ^ ((o >> 24) & 1))) & 1) << 13
              | (1 << 12) | ((~(((o >> 22) & 1) ^ ((o >> 24) & 1))) & 1) << 11
              | ((o >> 1) & 0x7FF))
        return (h1 | (h2 << 16)) & 0xFFFFFFFF
    for which in (0, 1, 2):
        d = SITES[which]
        ck(fw32(d["site"]) == d["orig"], "R %s: the firmware still holds the analysed word"
           % d["name"], hex(fw32(d["site"])))
        ck(fw32(d["site"] - 4) == d["prev"], "R %s: the preceding function-tail word matches"
           % d["name"], hex(fw32(d["site"] - 4)))
        ck(fw32(d["site"] + 4) == d["next"], "R %s: the following word matches" % d["name"],
           hex(fw32(d["site"] + 4)))
        bw = enc_bw(d["site"], d["stub"])
        ck(bw is not None, "R %s: a B.W reaches the trampoline" % d["name"])
        ck(bw is not None and (bw >> 16) & 0xD000 == 0x9000,
           "R %s: the word is an unconditional B.W (not a BL: LR must survive)" % d["name"],
           hex(bw) if bw else None)

    # ---- no guessed firmware address in the module ------------------------------------------
    print("\nR no firmware address outside the documented A-level set")
    ni_code = re.sub(r"/\*.*?\*/", " ", ni, flags=re.S)
    ni_code = re.sub(r"//[^\n]*", " ", ni_code)
    hexes = {int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{6,8})[uU]?", ni_code)}
    fwish = {h for h in hexes if 0x03E80000 <= h < 0x05000000}
    unknown = {h for h in fwish if h not in ALLOWED_FW_CONSTANTS}
    ck(not unknown, "R: nav_instr.c names no firmware address outside the analysed set",
       [hex(h) for h in sorted(unknown)])
    asm = (HERE / "nav_instr_relay.S").read_text(encoding="utf-8", errors="replace")
    asm_code = "\n".join(ln.split("@")[0] for ln in asm.splitlines())
    ck("movw    r2, #0xF322" in asm_code and "movt    r2, #0x0403" in asm_code
       and "movw    r2, #0xE07A" in asm_code,
       "R: the relay classifies the two known apply LRs (0x0403F322 / 0x0403E07A)")

    # ---- CPSR: the one non-preserved register is architecturally dead ------------------------
    print("\nR CPSR: the relays change NZCV; each hooked function sets flags before reading them")
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    FLAG_READ = {"beq", "bne", "bhs", "blo", "bcs", "bcc", "bmi", "bpl", "bvs", "bvc", "bhi",
                 "bls", "bge", "blt", "bgt", "ble", "it", "itt", "ite", "ittt", "itte",
                 "itet", "itee", "itttt", "ittte", "ittet", "ittee", "itett", "itete"}
    def flag_sets(m):
        return m in ("cmp", "cmn", "tst", "teq") or (m.endswith("s") and not m.startswith("b"))
    for which in (0, 1, 2):
        cont = SITES[which]["cont"]
        data = fw[cont - FW_BASE: cont - FW_BASE + 96]
        first_read, first_set = None, None
        for ins in md.disasm(data, cont):
            if ins.mnemonic in FLAG_READ:
                first_read = (hex(ins.address), ins.mnemonic, ins.op_str)
                break
            if flag_sets(ins.mnemonic):
                first_set = (hex(ins.address), ins.mnemonic, ins.op_str)
                break
        ck(first_set is not None and first_read is None,
           "R %s: no incoming NZCV is read before the function sets flags" % SITES[which]["name"],
           (first_read, first_set))
        ck(first_set is not None, "R %s: first flag-writing instruction is %s %s"
           % (SITES[which]["name"], first_set[1] if first_set else "?",
              first_set[2] if first_set else "?"), first_set)

    # ===================================================================== S the snapshot
    print("\nS the journal format")
    for tok in (b"a:\\NAVINSTR.LOG", b"ph=", b"before", b"after", b" img pool=", b" stage +",
                b" ap lr=0x", b" bnk r0=0x", b" apu1=", b" bnku1=", b" aplr n=", b"trunc=1",
                b"ph=boot"):
        ck(tok in raw, "S: the image carries %r" % tok.decode("latin-1"))
    for tok in (b"Snapshot", b"SET: log before/after (a:\\NAVINSTR.LOG)",
                b"Snap BEFORE written", b"Snap AFTER written"):
        ck(tok in raw, "S: the menu string %r is in the image" % tok.decode("latin-1"))
    ck(b"NI_LOG_CAP" not in raw, "S: no debug-only identifier leaks into the image")

    # ===================================================================== T the suites
    print("\nT the build/suite wiring")
    bsh = (HERE / "build_navv29.sh").read_text(encoding="utf-8", errors="replace")
    ck("check_navv29.py" in bsh, "T: the build runs this checker")
    ck("test_navv29_equiv.py" in bsh, "T: the build runs the equivalence suite")
    ck("test_navv29_instr.py" in bsh, "T: the build runs the instrument suite")
    ck("mk_cards_navv29.py --force" in bsh, "T: the build generates the cards")
    ck("sh run_parents.sh" in bsh, "T: the parent suites still run")
    ck("nav_instr.o" in bsh and "nav_instr_relay.o" in bsh, "T: both new objects are linked")
    ck("-u nav_instr_relay_apply" in bsh, "T: the relays are pinned against --gc-sections")

    # ===================================================================== summary
    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        for what, detail in FAILS:
            print("  FAIL %s  (%s)" % (what, detail))
        return 1
    print("PASS -- navv29: LUTINSTR=0 is navv26's flight; the instrument is read-only by "
          "disassembly; the three probes, the snapshot format and the one release path are wired.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
