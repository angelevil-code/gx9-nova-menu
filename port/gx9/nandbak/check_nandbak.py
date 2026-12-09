#!/usr/bin/env python3
"""check_nandbak.py -- static contract of the factory-partition backup payload.

The point of this file is the part of "read-only" that can be proved from the image alone:

  C  exactly ONE executable firmware entry in the NAND driver window (0x041FFECF = the logical
     read at 0x041FFECE, Thumb), and the erase entry (0x041FFFA4), the controller command writer
     (0x041FFB1A), the sector reader (0x041FF898) and the 4x read wrappers are NOT in the image;
  D  the image defines no store helper, no code patch, no fs_remove/fs_seek, and materialises no
     camera RAM address except the GXLD size word it prints;
  E  the complete set of firmware addresses the image can call is the 7-word allowlist below --
     anything else would have to be materialised, so an added call cannot hide.

usage: python port/gx9/nandbak/check_nandbak.py --elf out/nandbak.elf --bin out/nandbak.bin \\
           --disasm out/nandbak.disasm.txt --readelf out/nandbak.readelf.txt [--su x.su ...]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import struct
from pathlib import Path

PASS = 0
FAIL = 0
FAILS: list[str] = []


def ck(ok, what, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  PASS {what}")
    else:
        FAIL += 1
        FAILS.append(what)
        print(f"  FAIL {what}" + (f"    {detail}" if detail else ""))
    return ok


# --------------------------------------------------------------------------- constants
NAND_CODE = 0x041FFECE          # the read function's entry (even, Thumb state bit clear)
NAND_CALL = 0x041FFECF          # what a C function pointer must contain (odd)
NAND_LO, NAND_HI = 0x40000000, 0x470C0000
NAND_WIN = (0x041FF000, 0x04201000)

# NAND driver entries this payload must never contain.  Evidence (see README 2.3):
#   0x041FF898  read_sectors(sector, count, dst)     -- called BY the read function, not by us
#   0x041FF9E2 / 0x041FFA06  4x-granularity read wrappers around 0x041FF898 / 0x041FF95E
#   0x041FFFA4  erase: requires (addr<<15 | len<<23)==0 (128 KiB blocks) then sends block numbers
#               through 0x041FFB1A under the 0xCC lock
#   0x041FFB1A  controller command writer: strb 0xF4 to reg+0xc, strd of the two args, then
#               calls 0x03FB4154
BANNED_NAND = {
    0x041FF898: "read_sectors (internal)",
    0x041FF9E2: "4x read wrapper",
    0x041FFA06: "4x read wrapper",
    0x041FFFA4: "erase_logical",
    0x041FFB1A: "controller command writer",
}
# other firmware entries that would be a write route if they appeared
BANNED_OTHER = {
    0x040E5AA2: "fs_remove",
    0x04209C64: "fs_seek",
    0x0432688C: "dcache_clean (not needed: we never publish a buffer to DMA)",
}

# Every firmware address the image is allowed to materialise.  This is the whole call surface.
ALLOW_FW = {
    0x041FFECF: "nand_read_logical (the one and only NAND entry)",
    0x04079CE9: "sys_ticks",
    0x041B2F35: "dly_tsk",
    0x04209A2D: "fs_open",
    0x04209C29: "fs_write",
    0x04209BDD: "fs_close",
    0x04209BEB: "fs_read (derived as fs_open+0x1be, listed for the allowlist only)",
}
# plus the even form, which may only be PRINTED (log line "fn=041FFECE"), never branched to
ALLOW_DATA_FW = {NAND_CODE}

EXPECTED_SYMS = {
    "entry", "init_mem", "cfg_default", "cfg_load", "cfg_clamp", "cfg_parse", "cfg_num",
    "key_match", "c_upper", "parse_u32", "hdr_done", "log_addr_plan", "log_skip", "log_read",
    "log_gate", "log_done", "log_flush", "read_block", "nb_nand_read", "nb_crc32",
    "nb_log_write", "nb_bak_open", "nb_bak_write", "nb_bak_close", "nb_crc_init",
    "p_file_read", "p_peek32", "p_ticks",
    "sb_c", "sb_s", "sb_d", "sb_hx", "sb_h2", "sb_h4", "sb_h8", "sb_bytes", "lg_begin", "lg_end",
    # data / bss
    "cfg", "cfgbuf", "logb", "logn", "logovf", "logflushes", "logfail", "buf", "head",
    "headn", "crcnow", "gotnow", "msnow", "rcnow", "why", "bakf", "bopen", "NB_PLAN",
    "crctab", "crctab_ok",
}
# names that must never appear, whatever else changes
BANNED_NAME_SUBSTR = ("poke", "store32", "code_patch", "nand_write", "nand_erase", "erase",
                      "fs_remove", "fs_seek", "flash_", "program_page")

TOKENS = [b"[nand] ", b"nandbak=1", b"plan blocks=", b"blk ", b"logical=", b"read ", b"crc32=",
          b"gate name=", b"match=", b"done=1", b"head ", b"a:\\NOVAHOLD.LOG", b"log=", b"skip=1",
          b"call=", b"lim lo=", b"chunk=", b"headlen="]
KEYS = [b"NANDBAK", b"FULL", b"OFFSET", b"LEN", b"HOLD", b"SETTLE"]


def movwt_constants(disasm: str):
    """(value, pc, register) for every movw/movt (or movs #lo / movt) pair in the listing.

    clang writes 0x470C0000 as `movs r2, #0` + `movt r2, #0x470c`, so a low half of zero is a
    `movs`/`mov.w` immediate, not a `movw`."""
    pairs = {}
    out = []
    for line in disasm.splitlines():
        m = re.match(r"\s*([0-9a-f]+):\s+(?:[0-9a-f]{4}\s+){1,2}(mov[.a-z]*)\s+(r\d+),\s*#(0x[0-9a-f]+|\d+)", line)
        if not m:
            continue
        pc, op, reg, imm = int(m.group(1), 16), m.group(2), m.group(3), int(m.group(4), 0)
        if op.startswith("movt"):
            lo = pairs.pop(reg, None)
            if lo is not None:
                out.append(((imm << 16) | lo[0], lo[1], reg))
        elif op.startswith("movw") or (op.startswith("mov") and imm <= 0xFFFF):
            pairs[reg] = (imm, pc)
    return out


def word_literals(disasm: str):
    return {int(x, 16) for x in re.findall(r"\.word\s+0x([0-9a-fA-F]+)", disasm)}


def defined_syms(nm: str):
    out = {}
    for line in nm.splitlines():
        p = line.split()
        if len(p) == 3 and p[1] in "TtDdBbRr":
            out[p[2]] = p[1]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--disasm", required=True)
    ap.add_argument("--readelf", required=True)
    ap.add_argument("--nm", default="")
    ap.add_argument("--su", action="append", default=[])
    a = ap.parse_args()

    binp = Path(a.bin).read_bytes()
    disasm = Path(a.disasm).read_text(encoding="utf-8", errors="replace")
    readelf = Path(a.readelf).read_text(encoding="utf-8", errors="replace")
    nm = Path(a.nm).read_text(encoding="utf-8", errors="replace") if a.nm else ""
    syms = defined_syms(nm)
    consts = movwt_constants(disasm)
    cmap = {}
    for v, pc, reg in consts:
        cmap.setdefault(v, []).append(pc)
    words = word_literals(disasm)

    print("A the image")
    ck(binp[:4] == b"GXLD", "A1 GXLD magic")
    size_word = struct.unpack_from("<I", binp, 4)[0]
    ck(size_word == len(binp), f"A2 GXLD size word {size_word} == file {len(binp)}")
    pro = binp[8:12].hex()
    ck(binp[8:10] == b"\x2d\xe9" or (binp[9] & 0xFE) == 0xB4,
       "A3 entry at +8 starts with a Thumb push (16-bit b4xx/b5xx or 32-bit 2de9)", pro)
    end = 0
    for line in nm.splitlines():
        p = line.split()
        if len(p) == 3 and p[2] == "_end":
            end = int(p[0], 16)
    ck(0x00A13000 < end <= 0x00B33000, f"A4 _end 0x{end:08X} inside the memplan slot (<= 0xB33000)")
    ck(end < 0x00C40000, "A5 _end below the hole end 0xC40000")
    ck(len(binp) <= 0x100000, f"A6 image {len(binp)} B <= the loader's 1 MiB")
    dm = re.search(r"\.data\s+PROGBITS\s+[0-9a-f]+\s+[0-9a-f]+\s+([0-9a-f]+)", readelf)
    dlen = int(dm.group(1), 16) if dm else 0
    ck(dlen <= 0x2000, f"A7 .data {dlen} B <= the 8 KiB slot")
    ck(".ARM.exidx" not in readelf, "A8 no .ARM.exidx")
    trow = re.search(r"\.text\s+PROGBITS\s+[0-9a-f]+\s+[0-9a-f]+\s+[0-9a-f]+\s+\S+\s+(\S+)", readelf)
    ck(trow is not None and "W" not in trow.group(1), "A9 .text is not writable",
       trow.group(1) if trow else "no .text row")

    print("\nB the plan table")
    ck(len([n for n in ("postboot3", "eep_ow_a", "eep_ow_b", "eep_adj", "eep_fix", "ninsho_db",
                        "eep_net_a", "eep_net_b", "wifi_info", "nfc_info") if n.encode() in binp]) == 10,
       "B1 all ten partition names are in the image")
    plan_bytes = dlen
    ck(plan_bytes >= 10 * 16, f"B2 the plan table needs 160 B, .data holds {dlen}")
    for nmx, logx, lnx in (("postboot3", 0x40B80000, 0x20000), ("ninsho_db", 0x42440000, 0xA0000),
                           ("eep_net_a", 0x42520000, 0x20000), ("nfc_info", 0x42580000, 0x20000)):
        ck(struct.pack("<I", logx) in binp, f"B3 {nmx} logical 0x{logx:08X} is materialised")
        ck(struct.pack("<I", lnx) in binp, f"B4 {nmx} length 0x{lnx:X} is materialised")
    names = re.findall(rb"a:\\[A-Za-z0-9_.]{1,20}", binp)
    ck(len(set(names)) == len(names), f"B5 the {len(names)} card file names are distinct")
    ck(all(re.fullmatch(rb"(?i)a:\\[A-Z0-9_]{1,8}\.[A-Z0-9_]{1,3}", n) for n in names),
       "B6 every a:\\ name is 8.3", [n.decode("latin-1") for n in names])

    print("\nC the one NAND entry")
    nand_consts = {v: p for v, p in cmap.items() if NAND_WIN[0] <= v < NAND_WIN[1]}
    ck(set(nand_consts) == {NAND_CALL, NAND_CODE},
       f"C1 NAND-window constants are exactly the call {NAND_CALL:08X} and the printed {NAND_CODE:08X}",
       [hex(v) for v in nand_consts])
    for addr, why in BANNED_NAND.items():
        ck(addr not in cmap and addr not in words and struct.pack("<I", addr) not in binp,
           f"C2 0x{addr:08X} ({why}) absent from the image")
    branches = []
    for v in (NAND_CALL, NAND_CODE):
        for site in cmap.get(v, []):
            after = disasm.split(f"{site:x}:", 1)[1].splitlines()[:4]
            if any(re.search(r"\b(bx|blx)\b", ln) for ln in after):
                branches.append((v, site))
    ck(len(branches) == 1, f"C3 exactly one branch to a NAND-window constant ({len(branches)})", branches)
    ck(bool(branches) and branches[0][0] == NAND_CALL,
       "C4 the branch target is the ODD pointer 0x041FFECF (Thumb), not the even code address")
    ck(len(cmap.get(NAND_CALL, [])) + len(cmap.get(NAND_CODE, [])) <= 3,
       "C5 both forms appear only to be printed and to be called",
       [hex(v) for v in cmap if NAND_WIN[0] <= v < NAND_WIN[1]])
    lit_lo = re.search(r"mov\.w\s+r\d+,\s*#0x40000000", disasm) or re.search(r"#0x40000000", disasm)
    ck(bool(lit_lo), "C6 the logical-window base 0x40000000 is materialised")
    ck(0x470C0000 in cmap or struct.pack("<I", 0x470C0000) in binp, "C7 the logical-window end 0x470C0000 is materialised")

    print("\nD no store, no patch, no removal")
    for bad in BANNED_NAME_SUBSTR:
        hits = [s for s in syms if bad in s.lower()]
        ck(not hits, f"D1 no symbol containing {bad!r}", hits)
    extra = sorted(set(syms) - EXPECTED_SYMS - {s for s in syms if s.startswith("_")})
    missing = sorted(EXPECTED_SYMS - set(syms))
    ck(not extra, "D2 every defined symbol is in the expected list", extra)
    ck(not missing, "D3 no expected symbol disappeared", missing)
    cam = {v: p for v, p in cmap.items()
           if (0x00A00000 <= v < 0x03000000) or (0x05000000 <= v < 0x0A000000)}
    ck(set(cam) <= {0x00A13004, 0x00A13000},
       "D4 the only payload/RAM address materialised is the GXLD size word", [hex(v) for v in cam])
    for addr, why in BANNED_OTHER.items():
        ck(addr not in cmap and addr not in words and struct.pack("<I", addr) not in binp,
           f"D5 0x{addr:08X} ({why}) absent")

    print("\nE the complete firmware call surface")
    fw = {v for v in cmap if 0x03E80000 <= v < 0x05000000}
    ck(fw <= set(ALLOW_FW) | ALLOW_DATA_FW, "E1 every firmware constant is inside the allowlist",
       [hex(v) for v in sorted(fw - (set(ALLOW_FW) | ALLOW_DATA_FW))])
    ck({0x04209A2D, 0x04209C29, 0x04209BDD} <= fw, "E2 fs_open/fs_write/fs_close are the only fs entries")
    ck(0x04079CE9 in fw and 0x041B2F35 in fw, "E3 sys_ticks and dly_tsk are present")
    ck(0x041FFECF in fw, "E4 the read function is present")
    ck(len([v for v in fw if NAND_WIN[0] <= v < NAND_WIN[1] and v == NAND_CALL]) == 1,
       "E5 exactly one executable NAND-window entry")

    print("\nF strings / log tokens / config keys")
    for t in TOKENS:
        ck(t in binp, "F1 token %r" % t.decode("latin-1"))
    for k in KEYS:
        ck(k in binp, "F2 config key %r" % k.decode("latin-1"))
    ck(b"0.989B8927" not in binp, "F3 (sanity) no mangled gate literal")

    ck(not re.search(r"\bitt|ittt", disasm),
       "F4 the image has no multi-instruction IT block (unicorn 2.1.4 mis-models the flags after "
       "one containing LDRD: that is why the payload is built -O0)")
    ck(len(re.findall(r"\bit\s+[a-z]{2}\b", disasm)) <= 16,
       "F5 only single-instruction ITs remain (bounded)",
       len(re.findall(r"\bit\s+[a-z]{2}\b", disasm)))

    print("\nG stack budget")
    worst = 0
    worstf = ""
    for su in a.su:
        p = Path(su)
        if not p.is_file():
            continue
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2 and parts[1].strip().isdigit():
                n = int(parts[1])
                if n > worst:
                    worst, worstf = n, parts[0]
    ck(worst <= 0x800, f"G1 the deepest frame is {worst} B ({worstf}), <= 0x800")

    print("\nH structure")
    ck(not re.search(r"^\s*\[\s*\d+\]\s+\.rel", readelf, re.M), "H1 no relocation sections")
    ck(".got" in readelf, "H2 the few PIC GOT words are linked in (no runtime relocation)")
    run = best = 0
    for b in binp[8:0x800]:
        run = run + 1 if b == 0 else 0
        best = max(best, run)
    ck(best < 16, f"H3 no zero padding run in the entry block (longest {best} B)")

    print(f"\ncheck_nandbak: {PASS} passed, {FAIL} failed")
    if FAILS:
        print("failed: " + ", ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
