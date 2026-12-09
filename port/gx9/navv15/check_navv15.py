#!/usr/bin/env python3
"""check_navv15.py -- static checks of the navv15 artefact (no camera, no emulator).

navv15 = navv14 + the three gates reports/muyky-audit-2026-12-09.md 4.2 named as P0:
FUSE (A:\GX9BOOT.RUN crash counter), SAFE (A:\GX9SAFE.TXT) and IDGATE (firmware identity).
This file is navv14's binary checker -- every navv14 pin still has to hold, because navv15 does not
touch the row-3 fix -- PLUS the navv15 block at the end:

  * the five log spellings are in the linked image and are emitted only behind the switch;
  * the gate call site is BEFORE install()/lut3d_init()/nav_store_load_v4() in entry() (the
    "zero writes before the gates" property, checked on the source layout, not promised);
  * the file layout of A:\\GX9BOOT.RUN matches the Python test's struct, field for field;
  * the four table addresses (version word, model string, loader hook, three patch sites) are the
    ones the evidence pins, and the model string sits inside the program segment where it was found;
  * the defaults are 1/1/1 and the CFG keys are parsed with a 0..1 range.

usage: python port/gx9/navv15/check_navv15.py --elf E --bin RAW --sealed SEALED
                                               --disasm D --readelf R --nm N
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

PASSES, FAILS = [], []

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]          # the repository root (out/gx9_dec lives there)


def ck(ok, what, detail=""):
    if ok:
        PASSES.append(what)
        print("PASS", what)
    else:
        FAILS.append((what, detail))
        print("FAIL", what, "" if not detail else f"[{detail}]")


def load_syms(nm_text: str):
    syms = {}
    for line in nm_text.splitlines():
        m = re.match(r"^([0-9a-f]{8,})\s+([TtRrDdBb])\s+(\S+)$", line.strip())
        if m:
            syms.setdefault(m.group(3), []).append((int(m.group(1), 16), m.group(2)))
    return syms


def disasm_range(text: str, lo: int, hi: int):
    out = []
    for line in text.splitlines():
        m = re.match(r"^\s*([0-9a-f]+):\s+(?:[0-9a-f]{2}\s+)+\s*([a-z][a-z0-9_.]*)\s*(.*)$", line)
        if not m:
            m = re.match(r"^\s*([0-9a-f]+):\s+([0-9a-f ]+?)\s{2,}([a-z][a-z0-9_.]*)\s*(.*)$", line)
            if not m:
                continue
            a, mn, ops = int(m.group(1), 16), m.group(3), m.group(4)
        else:
            a, mn, ops = int(m.group(1), 16), m.group(2), m.group(3)
        if lo <= a < hi:
            out.append((a, mn, ops.strip()))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", type=Path)
    ap.add_argument("--bin", type=Path)
    ap.add_argument("--sealed", type=Path)
    ap.add_argument("--disasm", type=Path)
    ap.add_argument("--readelf", type=Path)
    ap.add_argument("--nm", type=Path)
    a = ap.parse_args()
    raw = a.bin.read_bytes()
    sealed = a.sealed.read_bytes()
    dis = a.disasm.read_text(encoding="utf-8", errors="replace") if a.disasm else ""
    syms = load_syms(a.nm.read_text(encoding="utf-8", errors="replace")) if a.nm else {}

    ck(raw[:4] == b"GXLD", "raw image starts with GXLD")
    size = struct.unpack_from("<I", raw, 4)[0]
    ck(size == len(raw), "GXLD size word == raw length", f"{size} vs {len(raw)}")
    ck(len(sealed) == len(raw) + 40, "sealed = raw + 40 B trailer", f"{len(sealed)} vs {len(raw) + 40}")
    ck(sealed[:len(raw)] == raw, "the trailer is appended, the image is untouched")
    ck(sealed[size:size + 4] == b"GX9S", "the trailer magic is GX9S")
    ck(struct.unpack_from("<H", sealed, size + 4)[0] == 1, "trailer fmt = 1")
    ck(struct.unpack_from("<H", sealed, size + 6)[0] == 1, "trailer abi = 1")
    ck(struct.unpack_from("<I", sealed, size + 8)[0] == 0x0151, "trailer fw_ver = 0x0151")
    ck(struct.unpack_from("<I", sealed, size + 12)[0] == len(raw), "trailer payload_len == raw length")

    entry = syms.get("entry", [(0, "")])[0][0]
    ck(entry == 0x00A13008, "entry symbol = 0x00A13008 (GXLD + 8)", hex(entry))

    for name in ("lut3d_pack", "lut3d_apply_packed", "lut3d_disable", "lut3d_probe",
                 "lut3d_menu_apply", "lut3d_hook_install", "lut3d_hook_release", "lut3d_relay",
                 "lut_hook_slot_matches", "lut3d_stub_bytes"):
        ck(name in syms and syms[name][0][0] != 0, f"symbol {name} exists")

    relay = syms.get("lut3d_relay", [(0, "")])[0][0]
    ck(0x00A13000 < relay < 0x00B13000, "lut3d_relay lives inside the payload's 1 MiB window", hex(relay))
    ck(relay & 1 == 0, "lut3d_relay is a Thumb function starting on an even address", hex(relay))

    inst = syms.get("lut3d_hook_install", [(0, "")])[0][0]
    rel = syms.get("lut3d_hook_release", [(0, "")])[0][0]
    ck(0x00A13000 < inst < 0x00B13000, "lut3d_hook_install is in the payload", hex(inst))
    ck(0x00A13000 < rel < 0x00B13000, "lut3d_hook_release is in the payload", hex(rel))

    # the relay body: integer only, no blocking/file-system call
    body = disasm_range(dis, relay, relay + 0x300) if dis else []
    mn = " ".join(x[1] for x in body)
    ck(len(body) > 5, "the relay's disassembly was found", str(len(body)))
    ck(not re.search(r"\b(v[a-z0-9.]+)\b", mn), "the relay has no VFP/NEON instruction", mn[:120])
    ck("bl" in mn or "blx" in mn, "the relay still calls the firmware apply (a call instruction exists)")
    bad_calls = ("0x4209a2c", "0x4209bea", "0x4209c28", "0x4209bdc", "0x41b2f34", "0x43269a0")
    ck(not any(b in " ".join(x[2] for x in body) for b in bad_calls),
       "the relay calls no fs_*/dly_tsk/icache-helper address")
    if dis:
        # the apply address is derived from LR (cont - 0x992); the wrong alias must be absent
        ck("0x8403e990" not in " ".join(x[2] for x in body).lower(),
           "the relay does not hard-code the service alias 0x8403E990")

    # install/release must go through the SMP door (gx9_code_write), not raw stores
    for nm_, addr in (("install", inst), ("release", rel)):
        b = disasm_range(dis, addr, addr + 0x400) if dis else []
        txt = " ".join(x[2] for x in b).lower()
        ck("gx9_code_write" in txt or any("bl" in x[1] for x in b),
           f"{nm_}() performs calls (the code-write door / encode helpers)", str(len(b)))

    # strings that make the card contract / log greppable
    for s in (b"lutprobe=", b"luthook=", b"lutflags=0x", b"lutmode=", b"lutk0i0",
              b"LUT On/Off", b"LUT select", b"LUT strength", b"NOVALUT.BIN"):
        ck(s in raw, f"image contains the string {s!r}")

    # the table bases / site / slot are materialised as movw/movt immediates, not literal words
    if dis:
        ck("#0xf31e" in dis and "#0xf0ec" in dis,
           "the BL site 0x0403F31E and the slot 0x03E9F0EC appear as movw immediates")
        ck("#0xd028" in dis and "#0xd888" in dis,
           "both image-table bases appear as movw immediates (0xD028 / 0xD888)")
        ck("#0x14e4" in dis, "the section offset 0x14E4 is materialised")

    # the wrong alias must never be materialised
    ck(struct.pack("<I", 0x8403F31E) not in raw, "the service alias 0x8403F31E is NOT in the image")

    # no helper division got linked in (the packer/relay are multiply-only; a uidiv call would
    # mean the compiler turned an index expression into a runtime divide)
    ck("__aeabi_uidiv" not in syms and "__aeabi_uidivmod" not in syms,
       "no 32-bit software division helper is linked")
    ck("__aeabi_fdiv" not in syms and "__aeabi_fmul" not in syms, "no soft-float helper is linked")

    # only sizes
    if a.readelf:
        sec = a.readelf.read_text(encoding="utf-8", errors="replace")
        ck(".text" in sec and ".bss" in sec, "the ELF has .text and .bss sections")

    # ---- ROW-3 (navv14): the read-back fix must be in the image AND in the sources ------------
    for s in (b"AUTO (not set)", b"Clear ISO limit first", b"L1A2STEP", b" p0_2step=",
              b"monotonic", b" eff=", b" e2="):
        ck(s in raw, f"row-3: image contains the string {s!r}")
    if dis:
        # the compiled helpers, not the constants: the compiler folds eep+0x84 into eep+0x6A+0x1A
        st = syms.get("p0_read_store", [(0, "")])[0][0]
        body = disasm_range(dis, st, st + 0x90) if st else []
        txt = " ".join((x[1] + " " + x[2]) for x in body)
        ck(len(body) > 5, "row-3: p0_read_store is in the disassembly", str(len(body)))
        ck("#0xf06a" in txt and "#0x3ea" in txt,
           "row-3: p0_read_store materialises eep (0x03EAF000+0x6A)")
        ck("#0x1a" in txt, "row-3: ...and reaches eep+0x84 (eep+0x6A + 0x1A)")
        ck("#0x1e" in txt, "row-3: ...and eep+0x88 (eep+0x6A + 0x1E)")
        ck("ubfx" in txt and "#0x13, #0x1" in txt, "row-3: 0x36's value is one ubfx of bit19")
        ck("ubfx" in txt and "#0x9, #0x1" in txt, "row-3: 0x7C's value is one ubfx of bit9")
        cs = syms.get("p0_commit_core", [(0, "")])[0][0]
        body = disasm_range(dis, cs, cs + 0x2e0) if cs else []
        txt = " ".join((x[1] + " " + x[2]) for x in body)
        ck(len(body) > 20, "row-3: p0_commit_core is in the disassembly", str(len(body)))
        ck("#0xb717" in txt and "#0x613" in txt,
           "row-3: p0_commit_core reads mirror+0x3A87 (0x0613B717)")
        ck("#0xf1ff" in txt and "#0x3ea" in txt, "row-3: ...and eep+0x1FF (the second copy)")
        ck("bhs" in txt, "row-3: ...and branches on current >= requested (the monotonic gate)")
        ck("movne r1, #0x2b" in txt and "p_poke8" in txt,
           "row-3: the two-step writes 0x2B through p_poke8")
        ck("p_poke16" not in txt, "row-3: p0_commit_core never calls p_poke16")

    # the linked sources: a silent revert of one of the six semantics fails the build gate
    here = Path(__file__).resolve().parent
    srcs = {n: (here / n).read_text(encoding="utf-8", errors="replace")
            for n in ("page0_live.c", "page0_live.h", "ui.c", "page0_page.c", "navanav.c")}
    live, hdr = srcs["page0_live.c"], srcs["page0_live.h"]
    for name, value in (("P0_RB_EEP6A", "0x03EAF06Au"), ("P0_RB_EEP84", "0x03EAF084u"),
                        ("P0_RB_EEP88", "0x03EAF088u"), ("P0_RB_1A_MIR", "0x0613B717u"),
                        ("P0_RB_1A_EEP", "0x03EAF1FFu")):
        ck(("#define %s" % name) in hdr and value in hdr, f"row-3: {name} is {value}")
    ck("#define P0_WHY_MONOTONIC 5u" in hdr, "row-3: P0_WHY_MONOTONIC is 5 (4 is navv13's uitimeout)")
    ck("#define P0_IDX_AUTO   (-2)" in hdr, "row-3: P0_IDX_AUTO is -2")
    ck("#define P0_LOG_CAP 1040" in hdr, "row-3: P0_LOG_CAP is 1040 (16 x 64 B lines + NUL)")
    ck("p_peek8(P0_RB_EEP6A)" in live, "row-3: 0x07 reads eep+0x6A")
    ck("(p_peek32(P0_RB_EEP84) >> 19) & 1u" in live, "row-3: 0x36 reads eep+0x84 bit19")
    ck("(p_peek32(P0_RB_EEP88) >> 9) & 1u" in live, "row-3: 0x7C reads eep+0x88 bit9")
    ck("p_peek8(P0_RB_EFF38F2)" in live and "(p_peek32(P0_RB_EFF3910) >> 9) & 1u" in live,
       "row-3: the derived mirror fields are still read (eff= only)")
    ck("p_poke8(P0_RB_1A_MIR, (u8)P0_1A_UNLOCK)" in live,
       "row-3: the two-step unlock is a ONE-byte store")
    ck("p_poke16(P0_RB_1A_MIR" not in live,
       "row-3: no 16-bit store to 0x0613B717 (it would also write 0x0613B718)")
    ck("back == want && second == want" in live, "row-3: 0x1A passes only when BOTH copies match")
    ck("P0_WHY_MONOTONIC" in live and '"monotonic"' in live, "row-3: why=monotonic is spelled")
    ck('return "AUTO";' in srcs["ui.c"], "row-3: ui.c draws AUTO")
    ck("p0_index(i) != P0_IDX_AUTO" in srcs["ui.c"], "row-3: ui_value_count() keeps AUTO editable")
    ck("P0_H_AUTO" in srcs["page0_page.c"] and "AUTO (not set)" in srcs["page0_page.c"],
       "row-3: page0_page.c explains the AUTO state")
    nav = srcs["navanav.c"]
    ck("cfg.l1a2step = 0u;" in nav, "row-3: L1A2STEP defaults to 0 (opt-in)")
    ck('key_match(cfgbuf, i, "L1A2STEP")' in nav, "row-3: L1A2STEP= is parsed")
    ck("cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.l1a2step)" in nav, "row-3: L1A2STEP is range-checked 0..1")
    ck("p0_set_two_step((int)cfg.l1a2step)" in nav, "row-3: L1A2STEP is latched at entry")
    ck('"Clear ISO limit first"' in nav, "row-3: the toast says 'Clear ISO limit first'")
    ck("p0_2step=" in nav, "row-3: the log carries p0_2step=")

    # ---- the red team's P0-1 / P1 items must be in the linked image too ------------------------
    for s in (b"p9side=", b" p9x=", b" p0x=", b"Other rows changed: reboot",
              b"pix=zero=", b" alpha_ok=", b" uniform="):
        ck(s in raw, f"red-team: image contains the string {s!r}")
    for sym in ("ea_begin", "ea_end", "ea_count", "ea_text", "p0_cross", "p9_cross",
                "pix_guard", "front_looks_like_pixels"):
        ck(sym in syms, f"red-team: symbol {sym} is linked")
    here2 = Path(__file__).resolve().parent
    ck((here2 / "eep_audit.h").is_file() and (here2 / "eep_audit.c").is_file(),
       "red-team: the audit module is part of the payload")
    audit = (here2 / "eep_audit.h").read_text(encoding="utf-8")
    ck("#define EA_BASE 0x03EAF000u" in audit, "red-team: the audit block starts at 0x03EAF000")
    ck("#define EA_MIR  0x0613B518u" in audit, "red-team: the RAM mirror base is 0x0613B518")
    ck("#define EA_LEN  0x664u" in audit, "red-team: the block is 664 B")
    ck("EA_LOG  16u" in audit, "red-team: the log names at most 16 bytes (the count is exact)")
    p0f = (here2 / "page0_fields.h").read_text(encoding="utf-8")
    p9f = (here2 / "page9_fields.h").read_text(encoding="utf-8")
    ck('"0", "0", "0", "0", "0"' not in p0f and '"0", "0", "0", "0", "0"' not in p9f,
       'red-team: no row ships five "0" labels any more')
    ck("p0_nm_18" not in p0f, "red-team: 0x07's fake name table is gone (raw codes are drawn)")
    navs = (here2 / "navanav.c").read_text(encoding="utf-8")
    ck("pix_guard(r.front, r.stride)" in navs, "red-team: the pixel guard retries (pix_guard)")
    ck("dly_tsk(PIX_RETRY_MS)" in navs, "red-team: ...every 200 ms")
    ck("PIX_RETRY_MAX_MS 15000u" in navs, "red-team: ...for 15 s")
    ck("pix_zero" in navs and "pix_alpha" in navs and "pix_tries" in navs,
       "red-team: the four counts + tries are printed on a refusal")

    # ==============================================================================================
    # NAVV15: the three gates.  Everything below is new in this version.
    # ==============================================================================================
    here3 = Path(__file__).resolve().parent
    nav15 = (here3 / "navanav.c").read_text(encoding="utf-8", errors="replace")
    fuseh = (here3 / "fuse.h").read_text(encoding="utf-8", errors="replace")
    fusec = (here3 / "fuse.c").read_text(encoding="utf-8", errors="replace")
    idgh = (here3 / "idgate.h").read_text(encoding="utf-8", errors="replace")
    idgc = (here3 / "idgate.c").read_text(encoding="utf-8", errors="replace")

    # ---- G1: the five log fields are real strings in the linked image --------------------------
    for s in (b" fuse=", b" boot=", b" fail=", b" stage=", b" refuse=",
              b"GX9BOOT.RUN", b"GX9SAFE.TXT", b"safefile", b"idgate"):
        ck(s in raw, f"gate: image contains the string {s!r}")
    # the magic is a NUMBER (0x46395847), not a text literal: the FS sees the four bytes the
    # packer writes, and a string constant would only add 5 bytes nobody reads.
    ck("f_wr32(p + 0x00, FUSE_MAGIC)" in fusec and "0x46395847u" in fuseh,
       "gate: the magic \"GX9F\" is packed as the u32 0x46395847")
    ck(b" fuse=" in raw and b"refuse=" in raw,
       "gate: the log fields are separate literal tokens (not a concatenated runtime string)")

    # ---- G2: the modules are linked, not dead code --------------------------------------------
    for sym in ("fuse_reset", "fuse_probe", "fuse_fail_limit_hit", "fuse_arm", "fuse_ready",
                "fuse_stage_force", "fuse_card_file_present", "idgate_check"):
        ck(sym in syms and syms[sym][0][0] != 0, f"gate: symbol {sym} is linked")
    for fn in ("fuse.c", "fuse.h", "idgate.c", "idgate.h"):
        ck((here3 / fn).is_file(), f"gate: {fn} is part of the payload sources")

    # ---- G3: the file layout is the one the Python tests pin ----------------------------------
    for frag in ("#define FUSE_LEN        64u", "#define FUSE_MAGIC      0x46395847u",
                 "#define FUSE_VERSION    1u", "#define FUSE_FAIL_LIMIT     3u",
                 "#define FUSE_STAGE_ARMED    1u", "#define FUSE_STAGE_READY    2u",
                 "#define FUSE_STAGE_REFUSED  3u", "#define FUSE_STAGE_SAFE     4u",
                 '#define FUSE_PATH       "a:\\\\GX9BOOT.RUN"',
                 '#define FUSE_SAFE_PATH  "a:\\\\GX9SAFE.TXT"'):
        ck(frag in fuseh, f"fuse.h carries {frag[:44]!r}")
    for frag in ("f_wr16(p + 0x04, FUSE_VERSION)", "f_wr16(p + 0x06, f_boot)",
                 "f_wr16(p + 0x08, f_fail)", "f_wr16(p + 0x0a, f_stage)",
                 "f_wr32(p + 0x0c, f_seq)", "f_wr32(p + 0x10, crc32_ieee(p, 0x10u))"):
        ck(frag in fusec, f"fuse.c packs {frag[:40]!r}")
    ck("crc32_ieee(p, 0x10u)" in fusec and "0xEDB88320u" in fusec,
       "fuse.c computes CRC-32/ISO-HDLC (poly 0xEDB88320) over +0x00..+0x0f")
    ck("f_stage == FUSE_STAGE_ARMED" in fusec and "f_fail++" in fusec,
       "fuse.c charges an ARMED-but-not-READY flight one failure")
    ck("f_stage == FUSE_STAGE_READY" in fusec and "f_fail = 0u" in fusec,
       "fuse.c clears the counter when the previous flight reached READY")
    ck("f_probe_rc == FUSE_RC_CORRUPT" in fusec and "FUSE_FAIL_LIMIT" in fusec,
       "fuse.c treats a corrupt file as fail_count = 3 (fail-closed)")
    ck("p_file_read(FUSE_PATH, got, FUSE_LEN)" in fusec,
       "fuse.c READS BACK every write instead of trusting the write() return")
    ck("if (got[i] != want[i])" in fusec, "fuse.c compares all 64 bytes of the read-back")
    ck("(n >= 0) ? 1u : 0u" in fusec,
       "fuse.c: SAFE is 'the file opens', its content is never read")

    # ---- G4: the identity gate's addresses and values are the evidence's ----------------------
    for frag in ("#define IDG_FWVER_ADDR   0x03F60002u", "#define IDG_FWVER_151    0x0151u",
                 "#define IDG_FWVER_154    0x0154u", "#define IDG_MODEL_ADDR   0x03F1C020u",
                 "#define IDG_MODEL_W0     0x472D4344u", "#define IDG_MODEL_W1     0x00003958u",
                 "#define IDG_LOADER_ADDR  0x0407D030u", "#define IDG_LOADER_STOCK 0xFC5DF7FFu",
                 "#define IDG_LOADER_HOOK  0xFFE6F621u",
                 "#define IDG_SWAP_ADDR    0x0480A442u", "#define IDG_SWAP_ORIG    0xB5704A40u",
                 "#define IDG_MUTE2_ADDR   0x041B5C2Cu", "#define IDG_MUTE2_ORIG   0xFA90F7FFu",
                 "#define IDG_UIRECV_ADDR  0x03F6D5B4u", "#define IDG_UIRECV_ORIG  0xFC2FF2ADu"):
        ck(frag in idgh, f"idgate.h carries {frag[:44]!r}")
    ck("(u32)p_peek16(IDG_FWVER_ADDR)" in idgc, "idgate.c reads the version word as a u16")
    ck("v != IDG_FWVER_151 && v != IDG_FWVER_154" in idgc,
       "idgate.c accepts exactly {0x0151, 0x0154} (the task's {0x51,0x54})")
    ck("v != IDG_MODEL_W0) return IDG_WHY_STR" in idgc and
       "v != IDG_MODEL_W1) return IDG_WHY_STR" in idgc,
       'idgate.c asserts all 8 bytes of "DC-GX9\\0\\0"')
    ck("v != IDG_LOADER_STOCK && v != IDG_LOADER_HOOK" in idgc,
       "idgate.c accepts the stock AND the 1.54 loader-hook word at 0x0407D030")
    ck("if (want_swap) {" in idgc and "if (want_mute2) {" in idgc and "if (want_uirecv) {" in idgc,
       "idgate.c checks ONLY the sites this flight will patch")
    # the model string really is at the address the gate reads (arithmetic, restated)
    ck(0x03E80000 + 0x9C020 == 0x03F1C020,
       "the program-segment offset 0x9C020 really is 0x03F1C020 (base 0x03E80000)")
    prog = (ROOT / "out" / "gx9_dec" / "03_program.bin")
    if prog.is_file():
        img = prog.read_bytes()
        ck(img.count(b"DC-GX9") == 1, "the PROGRAM segment carries 'DC-GX9' exactly once")
        ck(img[0x9C020:0x9C026] == b"DC-GX9",
           "it is at file offset 0x9C020 = address 0x03F1C020")
        ck(img[0x9C000:0x9C009] == b"Panasonic" and img[0x9C040:0x9C045] == b"GX9__",
           "the identity block is Panasonic / DC-GX9 / GX9__ at 0x03F1C000/C020/C040")
        ck(struct.unpack_from("<H", img, 0xE0002)[0] in (0x0151, 0x0154),
           "the version word at program offset 0xE0002 is 0x0151 (stock) or 0x0154 (ours)")
        ck(struct.unpack_from("<I", img, 0x1FD030)[0] == 0xFC5DF7FF,
           "the stock image really holds 0xFC5DF7FF (ff f7 5d fc) at 0x0407D030")
        for off, want, name in ((0x1FD030, 0xFC5DF7FF, "loader hook site"),
                                (0x335C2C, 0xFA90F7FF, "MUTEKEY=2 BL site 0x041B5C2C"),
                                (0xED5B4, 0xFC2FF2AD, "UI recv site 0x03F6D5B4")):
            ck(struct.unpack_from("<I", img, off)[0] == want,
               f"the stock image holds {want:#010x} at {name}")
        ck(struct.unpack_from("<I", ROOT.joinpath("out/gx9_dec/05_postboot1.bin").read_bytes(),
                              0x0480A442 - 0x047F0000)[0] == 0xB5704A40,
           "the postboot1 image holds 0xB5704A40 (40 4a 70 b5) at the swap funnel")
    else:
        ck(False, "the decoded program segment is available for the identity pins", str(prog))

    # ---- G5: defaults are 1/1/1 and the keys are parsed 0..1 ----------------------------------
    ck("cfg.fuse = 1u;" in nav15 and "cfg.safe = 1u;" in nav15 and "cfg.idgate = 1u;" in nav15,
       "gate: FUSE/SAFE/IDGATE default to 1 in cfg_default()")
    for key, field in (("FUSE", "fuse"), ("SAFE", "safe"), ("IDGATE", "idgate")):
        ck(f'key_match(cfgbuf, i, "{key}")' in nav15, f"gate: CFG {key}= is parsed")
        ck(f"cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.{field})" in nav15,
           f"gate: CFG {key}= is range-checked 0..1")

    # ---- G6: THE ORDER.  This is the structural half of "zero writes before the gates". --------
    e = nav15.index("int entry(u32 status)")
    body = nav15[e:]
    i_cfgload = body.index("cfg_load();")
    i_gate = body.index("gate_eval()")
    i_arm = body.index("fuse_arm()")
    i_install = body.index("install();")
    i_compose = body.index("compose(r.front, r.stride)")
    i_ready = body.index("fuse_ready()")
    ck(i_cfgload < i_gate, "order: the gates run after cfg_load() (the CFG decides whether they run)")
    ck(i_gate < i_install, "order: the gates run BEFORE install() (the first firmware write)")
    ck(i_gate < i_arm, "order: a refusal cannot reach fuse_arm()")
    ck(i_arm < i_install, "order: ARMED is written BEFORE the first stub byte")
    ck(i_install < i_compose < i_ready,
       "order: READY is written after the first composed frame, not after install()")
    between = body[i_cfgload:i_gate]
    for bad in ("gx9_code_write(", "p_poke8(", "p_poke16(", "p_poke32(", "compose(", "install()",
                "osd_off_install(", "mute_key2_install(", "ui_install(", "lut3d_hook_install("):
        ck(bad not in between, f"order: nothing between cfg_load() and the gates calls {bad}")
    ck("st.why = gw;" in body[i_gate - 400:i_gate + 200] and "return (int)V_REFUSE;" in body[i_gate - 200:i_gate + 400],
       "gate: the refusal sets why= and returns V_REFUSE from entry()")
    ck("if (cfg.fuse || cfg.safe || cfg.idgate)" in nav15,
       "gate: the whole gate block is behind the three switches (all 0 = navv14's path)")
    ck(nav15.count("if (cfg.fuse || cfg.safe || cfg.idgate)") == 2,
       "gate: exactly two guarded blocks -- the gates themselves and the log fields")

    # ---- G7: navv15 adds no new firmware write path -------------------------------------------
    parent = (here3.parent / "navv14" / "navanav.c")
    if parent.is_file():
        old = parent.read_text(encoding="utf-8", errors="replace")
        for tok in ("gx9_code_write(", "p_poke8(", "p_poke16(", "p_poke32("):
            ck(nav15.count(tok) == old.count(tok),
               f"gate: the number of {tok} call sites is unchanged from navv14 "
               f"({nav15.count(tok)} vs {old.count(tok)})")
        ck(nav15.count("install(") >= old.count("install("),
           "gate: no install path was removed")
    else:
        ck(False, "navv14's navanav.c is available to compare the write-path count")

    # ---- G8: the refusal vocabulary ----------------------------------------------------------
    for frag in ('return "fuse"', 'return "safefile"', 'return "idgate"', 'return "-"'):
        ck(frag in nav15, f"gate: refuse_name() can spell {frag[8:-1]!r}")
    for frag in ("#define WHY_FUSE      0x31u", "#define WHY_SAFEFILE  0x32u",
                 "#define WHY_IDG_FW    IDG_WHY_FW", "#define WHY_IDG_SITE  IDG_WHY_SITE"):
        ck(frag in nav15, f"gate: navanav.c defines {frag[:34]!r}")
    ck("#define IDG_WHY_FW       0x33u" in idgh and "#define IDG_WHY_STR      0x34u" in idgh
       and "#define IDG_WHY_SITE     0x35u" in idgh and "#define IDG_WHY_LOADER   0x36u" in idgh,
       "gate: the idgate why= codes are 0x33..0x36 (above every navv14 code)")

    print(f"\nSUMMARY passes={len(PASSES)} fails={len(FAILS)}")
    for w, d in FAILS:
        print("  FAILED:", w, d)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
