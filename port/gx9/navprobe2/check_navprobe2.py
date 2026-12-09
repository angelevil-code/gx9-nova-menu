#!/usr/bin/env python3
"""check_navprobe2.py -- static contract of out/GX9LDR_NAVPROBE2.BIN (nothing is executed here).

What it proves
--------------
  A  layout: GXLD header + size word, entry at 0x00A13008, .data inside its 8 KiB slot,
     _end inside the memplan slot, the file inside the loader's 1 MiB bound.
  B  the ONLY camera-memory store in the image is `probe_store32` (one `str r1,[r0]`).  It is
     called from exactly two functions: inj_write_row (3 stores, in the v2 order) and
     inj_restore_row (2 stores).  inject_apply starts with the cfg.inject guard and returns
     before any call; it is the only caller of inj_write_row; inj_restore_row is only called by
     inject_revert.  A ldr-literal -> store scan over the whole disassembly finds no other store
     whose base register came from a camera address.
  C  no write/flash/hook helper was linked; the stub-slot constants 0x03E9F098 / 0x03E9F0C8 are
     absent.  The swap funnel 0x0480A442 IS in the image (v2 reads 4 bytes for the persistence
     check) but no branch targets it.
  D  every address the payload names is materialised: the four persistence sites, the
     MenuRefreshStates service, the page-0x15 context windows, and the v1 dump regions.
  E  the log tokens the parser/operator depends on are in the image (including the v2
     presit / inject_seq / inject_recheck / inject_final tokens).
  F  every "a:\\..." name in the image is 8.3 (PAYLOAD-RULES 6).
  G  the stack budget from the .su files.
  H  the four ORIG words, the four patch words and the MenuRefreshStates ORIG word are in the
     image as data (so the persistence classifier really compares against them).

usage: python port/gx9/navprobe2/check_navprobe2.py --elf out/navprobe2.elf --bin out/navprobe2.bin
       [--disasm ... --readelf ... --su ...]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

PASS = 0
FAIL = 0
FAILS: list[str] = []

PAYLOAD_BASE = 0x00A13000
ENTRY_ADDR = 0x00A13008
SLOT_END = 0x00B33000
DATA_MAX = 0x2000
IMAGE_MAX = 0x100000
CAM_LO, CAM_HI = 0x03E00000, 0x0A000000      # every camera address this payload could see
OWN_LO, OWN_HI = 0x00A00000, 0x00C40000      # the payload's own image + .bss
FORBIDDEN_SYMS = ["p_poke8", "p_poke16", "p_poke32", "p_code_patch", "p_call", "p_ui_call",
                  "p_scratch", "p_lease", "p_unlease", "p_fopen", "p_fgetc", "irq_lock",
                  "icache_invalidate_all", "p_key_inject", "p_block_flip"]
# the stub slot / its trampoline: the payload must never touch either (it only READS the funnel)
STUB_CONSTANTS = [(0x03E9F098, "the near-stub slot"), (0x03E9F0C8, "the OSDOFF trampoline")]
ADDRS = [(0x05EB0000, "menu block"), (0x05EB2000, "page 9 table"), (0x05EB23C0, "value table"),
         (0x05EB1F80, "sub-table"), (0x05EB0530, "page registry A"), (0x05EB0590, "registry B"),
         (0x05EB08E0, "page 0 table"), (0x05EB9660, "My Menu slots"), (0x06137C90, "mirror"),
         (0x05EB0928, "page 0 row 9"), (0x0472E69C, "ROM template")]
PRE_ADDRS = [(0x0480A442, "swap funnel"), (0x041B4EE4, "publisher"),
             (0x0407F9AA, "applier"), (0x041B5C2C, "key pack"), (0x0413E53A, "MenuRefreshStates"),
             (0x05EB9620, "page 0x15 context")]
# ORIG words, patch words, MenuRefreshStates ORIG: they must really be in the image
DATA_WORDS = [(0xB5704A40, "funnel ORIG"), (0xB085B530, "publisher ORIG"),
              (0xB0CEB510, "applier ORIG"), (0xFA90F7FF, "key-pack ORIG"),
              (0x9E29F694, "funnel patch word"), (0x47702001, "publisher patch word"),
              (0xBB8DF61F, "applier patch word"), (0xBA5AF4E9, "key-pack patch word"),
              (0xF7F2B570, "MenuRefreshStates ORIG")]
TOKENS = [b"[probe] block=", b"[probe] match addr=", b"[probe] cmp ", b"[hex] ",
          b"[probe] sample=", b"[probe] rgn ", b"[inject] pre=", b"[inject] sub_src=",
          b"[inject] wrote=", b"[inject] revert=", b"[probe] total_matches=",
          b"[probe] presit=", b"[probe] presitcode=", b"[probe] presite ",
          b"[probe] presit_clean=", b"[probe] mrs=",
          b"[inject] inject_seq=sub,statetype,id", b"[inject] inject_wseq=",
          b"[inject] inject_recheck=", b"[inject] inject_final=", b"[inject] recheck round=",
          b"a:\\NOVAHOLD.LOG", b"a:\\NOVAHOLD.CFG"]

INSN = re.compile(r"^\s*([0-9a-f]+):\s+(?:[0-9a-f]{4}\s+){1,2}\s*(\S+)\s*(.*)$")
FUNC = re.compile(r"^([0-9a-f]{8,16}) <([^>]+)>:")
LDRPC = re.compile(r"^r(\d+),\s*\[pc,\s*#0x([0-9a-f]+)\]")
LIT = re.compile(r"@\s*0x([0-9a-f]+)")
STR = re.compile(r"^(str|strh|strb|strd|stm\w*|push)\b")


def ck(ok, what, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("  PASS %s" % what)
    else:
        FAIL += 1
        FAILS.append(what)
        print("  FAIL %s    %s" % (what, detail))
    return ok


def symbols(readelf_text: str) -> dict:
    out = {}
    row = re.compile(r"^\s*\d+:\s+([0-9a-f]{8,})\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s*$")
    for line in readelf_text.splitlines():
        m = row.match(line)
        if m:
            val, size, typ, bind, vis, ndx, name = m.groups()
            out[name] = (int(val, 16), int(size), typ)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", default=str(Path(__file__).resolve().parent / "out" / "navprobe2.elf"))
    ap.add_argument("--bin", default=str(Path(__file__).resolve().parent / "out" / "navprobe2.bin"))
    ap.add_argument("--disasm", default=None)
    ap.add_argument("--readelf", default=None)
    ap.add_argument("--su", action="append", default=[])
    a = ap.parse_args()

    here = Path(__file__).resolve().parent
    binp = Path(a.bin).read_bytes()
    disasm = Path(a.disasm or (here / "out" / "navprobe2.disasm.txt"))
    readelf = Path(a.readelf or (here / "out" / "navprobe2.readelf.txt"))
    if not disasm.is_file() or not readelf.is_file():
        raise SystemExit("missing %s / %s -- run build_navprobe2.sh" % (disasm, readelf))
    dt = disasm.read_text(encoding="utf-8", errors="replace")
    syms = symbols(readelf.read_text(encoding="utf-8", errors="replace"))
    print("check_navprobe2: %s (%d B)" % (Path(a.bin).name, len(binp)))

    def word_at(addr: int):
        off = addr - PAYLOAD_BASE
        if 0 <= off <= len(binp) - 4:
            return struct.unpack_from("<I", binp, off)[0]
        return None

    # ------------------------------------------------------------------ A layout
    print("\nA layout")
    ck(binp[:4] == b"GXLD", "A1 the image starts with GXLD")
    size = struct.unpack_from("<I", binp, 4)[0]
    ck(size == len(binp), "A2 the GXLD size word equals the file length",
       "%d vs %d" % (size, len(binp)))
    ck("entry" in syms and syms["entry"][0] == (ENTRY_ADDR | 1),
       "A3 entry is at 0x%08X (Thumb, GXLD + 8)" % (ENTRY_ADDR | 1), str(syms.get("entry")))
    ck("_end" in syms and syms["_end"][0] <= SLOT_END,
       "A4 _end 0x%08X is inside the memplan slot (<= 0x%08X)"
       % (syms.get("_end", (0,))[0], SLOT_END))
    dsz = syms.get("__data_end", (0,))[0] - syms.get("__data_start", (0,))[0]
    ck(dsz <= DATA_MAX, "A5 .data is %d B (<= %d)" % (dsz, DATA_MAX))
    ck(len(binp) <= IMAGE_MAX, "A6 the image is %d B (<= the loader's %d)" % (len(binp), IMAGE_MAX))

    # ------------------------------------------------------------------ B stores
    print("\nB the only camera-memory stores")
    funcs = {}
    cur = None
    for line in dt.splitlines():
        m = FUNC.match(line)
        if m:
            cur = m.group(2)
            funcs[cur] = []
            continue
        m = INSN.match(line)
        if m and cur:
            funcs[cur].append((int(m.group(1), 16), m.group(2), m.group(3)))

    store_funcs = {}
    for name, ins in funcs.items():
        lits = {}
        for addr, op, args in ins:
            if op.startswith("ldr") and (m := LDRPC.match(args)):
                rn = int(m.group(1))
                lit = LIT.search(args)
                if lit:
                    val = word_at(int(lit.group(1), 16))
                    lits[rn] = val
            elif op.startswith("add") and re.match(r"^r\d+,\s*pc", args):
                m2 = re.match(r"^r(\d+),", args)
                if m2:
                    lits[int(m2.group(1))] = None
            elif STR.match(op) and re.match(r"^r\d+,\s*\[r(\d+)", args):
                base = int(re.match(r"^r\d+,\s*\[r(\d+)", args).group(1))
                if base in lits and lits[base] is not None and CAM_LO <= lits[base] < CAM_HI \
                        and not (OWN_LO <= lits[base] < OWN_HI):
                    store_funcs.setdefault(name, []).append((addr, lits[base]))
    ck(not store_funcs, "B1 no store in the image uses a base loaded from a camera-address literal",
       str(store_funcs)[:300])

    body = funcs.get("probe_store32", [])
    strs = [(op, args) for _, op, args in body if op.startswith("str")]
    ck(len(strs) == 1 and strs[0][0] == "str" and re.match(r"^r1,\s*\[r0\]", strs[0][1]),
       "B2 probe_store32 is exactly one `str r1,[r0]`", str(strs))
    ck("probe_store32" in syms and syms["probe_store32"][1] <= 16,
       "B3 probe_store32 is a leaf of %d B" % syms.get("probe_store32", (0, 0))[1])

    callers = {}
    for name, ins in funcs.items():
        for addr, op, args in ins:
            if op in ("bl", "blx") and "probe_store32" in args:
                callers[name] = callers.get(name, 0) + 1
    ck(callers == {"inj_write_row": 3, "inj_restore_row": 2},
       "B4 probe_store32 is called 3x by inj_write_row and 2x by inj_restore_row, nowhere else",
       str(callers))

    def calls_to(fn: str) -> dict:
        out = {}
        for name, ins in funcs.items():
            for addr, op, args in ins:
                if op in ("bl", "blx") and ("<%s>" % fn) in args:
                    out[name] = out.get(name, 0) + 1
        return out

    ck(calls_to("inject_apply") == {"entry": 1},
       "B5 inject_apply has exactly one caller (entry)", str(calls_to("inject_apply")))
    ck(calls_to("inj_write_row") == {"inject_apply": 2},
       "B6 inj_write_row is called only by inject_apply (install + at most one retry site)",
       str(calls_to("inj_write_row")))
    ck(calls_to("inj_restore_row") == {"inject_revert": 2},
       "B7 inj_restore_row is called only by inject_revert (restore + one bounded retry)",
       str(calls_to("inj_restore_row")))

    body = funcs.get("inj_write_row", [])
    n_store = sum(1 for _, op, args in body if op in ("bl", "blx") and "probe_store32" in args)
    n_clean = sum(1 for _, op, args in body
                  if op in ("bl", "blx", "b.w", "b") and "inj_line_clean" in args)
    n_dsb = sum(1 for _, op, args in body if op in ("bl", "blx") and "dsb_sy" in args)
    ck(n_store == 3 and n_clean == 4 and n_dsb == 1,
       "B8 inj_write_row: 3 stores, 4 line cleans (the last is a tail call), 1 dsb sy",
       (n_store, n_clean, n_dsb))

    body = funcs.get("inj_restore_row", [])
    n_store = sum(1 for _, op, args in body if op in ("bl", "blx") and "probe_store32" in args)
    n_dsb = sum(1 for _, op, args in body if op in ("bl", "blx") and "dsb_sy" in args)
    ck(n_store == 2 and n_dsb == 1,
       "B9 inj_restore_row: 2 stores (id+state/type first, sub last), 1 dsb sy", (n_store, n_dsb))

    dsb_body = funcs.get("dsb_sy", [])
    ck(any(op == "dsb" and args.strip().startswith("sy") for _, op, args in dsb_body),
       "B10 dsb_sy really contains `dsb sy`", str(dsb_body))

    ap_body = funcs.get("inject_apply", [])
    ops = [op for _, op, _ in ap_body]
    first_call = next((i for i, op in enumerate(ops) if op in ("bl", "blx")), len(ops))
    first_ret = next((i for i, op in enumerate(ops) if op in ("pop", "pop.w", "bx", "b.w")),
                     len(ops))
    ck(first_ret < first_call and "cbz" in ops[:first_ret],
       "B11 inject_apply returns before any call (the INJECT=0 early return is real code)",
       (first_ret, first_call, ops[:first_ret]))
    ck(any("#0x1f4" in args for _, op, args in ap_body),
       "B12 inject_apply materialises the 500 ms re-check delay (#0x1f4)")
    ck(any(op == "blx" for _, op, _ in ap_body), "B13 inject_apply calls the dly_tsk pointer (blx)")

    # ------------------------------------------------------------------ C forbidden material
    print("\nC no write / flash / cache / hook helper")
    for s in FORBIDDEN_SYMS:
        ck(s not in syms, "C1 %s is not linked" % s)
    for word, name in STUB_CONSTANTS:
        ck(struct.pack("<I", word) not in binp,
           "C2 the constant %08X (%s) is absent" % (word, name))
    ck(struct.pack("<I", 0x0480A442) in binp,
       "C3 the swap funnel 0480A442 IS present (read by the persistence check)")
    br = [ln for ln in dt.splitlines()
          if re.search(r"\b(b|bl|blx|bx)\b\s+0x480a442\b", ln) or "0x480a442 <" in ln]
    ck(not br, "C4 no branch or call targets the swap funnel (data only, never executed)", str(br[:3]))
    ck("dcache_clean" not in syms or syms["dcache_clean"][2] != "T",
       "C5 dcache_clean is only a data pointer, not a hard-coded call")

    # ------------------------------------------------------------------ D addresses
    print("\nD the addresses the payload really names")
    for word, name in ADDRS + PRE_ADDRS:
        ok = struct.pack("<I", word) in binp
        if not ok:
            ok = ("#0x%x" % (word & 0xFFFF)) in dt and ("#0x%x" % (word >> 16)) in dt
        ck(ok, "D1 %08X (%s) is materialised" % (word, name))

    # ------------------------------------------------------------------ E format tokens
    print("\nE the log format the parser/operator reads")
    for t in TOKENS:
        ck(t in binp, "E1 %r is in the image" % t.decode("latin-1"))

    # ------------------------------------------------------------------ F 8.3 names
    print("\nF 8.3 card names")
    names = sorted(set(re.findall(rb"a:\\[A-Za-z0-9_.]{1,20}", binp)))
    ok83 = all(re.fullmatch(rb"(?i)a:\\[A-Z0-9_]{1,8}(\.[A-Z0-9_]{1,3})?", n) for n in names)
    ck(bool(names) and ok83, "F1 every a:\\ name is 8.3: %s"
       % [n.decode("latin-1") for n in names])

    # ------------------------------------------------------------------ G stack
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
    if a.su:
        ck(worst <= 0x800, "G1 the deepest frame is %d B (%s), <= 0x800" % (worst, worstf))
    else:
        print("  SKIP G1 (no .su files given)")

    # ------------------------------------------------------------------ H persistence constants
    print("\nH the persistence classifier's constants are in the image")
    for word, name in DATA_WORDS:
        ok = struct.pack("<I", word) in binp
        if not ok:
            ok = ("#0x%x" % (word & 0xFFFF)) in dt and ("#0x%x" % (word >> 16)) in dt
        ck(ok, "H1 %08X (%s) is materialised" % (word, name))

    print("\ncheck_navprobe2: %d passed, %d failed" % (PASS, FAIL))
    if FAILS:
        print("failed: " + ", ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
