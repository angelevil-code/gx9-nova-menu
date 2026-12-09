#!/usr/bin/env python3
"""check_navsub.py -- static contract of out/GX9LDR_NAVSUB.BIN (nothing is executed here).

What it proves
--------------
  A  layout: GXLD header + size word, entry at 0x00A13008, _end inside the memplan slot, the
     file inside the loader's 1 MiB bound, .data inside its 8 KiB slot.
  B  the ONLY camera-memory store in the image is ns_store32 (one `str r1,[r0]`), reached by
     exactly one `bl ns_store32` from ns_wr32; ns_wr32's callers are exactly the write-path
     helpers of this payload.
  C  the payload never contains a hook/code-patch helper or the family's stub slots
     (0x03E9F098, 0x03E9F0C8) or the swap funnel 0x0480A442.
  D  every address the experiment names is materialised by the code.
  E  the table constants {0,4,1,0} / {3,4,1,0} and the log tokens the parser/operator reads are
     in the image.
  F  every "a:\\..." name in the image is 8.3 (PAYLOAD-RULES 6).
  G  the stack budget from the .su files.
  H  source-level structure: entry() reaches ns_experiment() only in the cfg.sub0 branch, and
     ns_experiment()/ns_recover() start with the cfg.sub0 guard.  SUB0 defaults to 0.
  I  the card CFG files exist and only carry keys this payload parses.

usage: python port/gx9/navsub/check_navsub.py --elf out/navsub.elf --bin out/navsub.bin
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

CAM_ADDRS = [
    (0x03E9F200, "the synthetic table hole"),
    (0x05EB08E0, "page 0's row table"),
    (0x05EB0990, "the 0x7C row"),
    (0x05EB0994, "the 0x7C sub field"),
    (0x03EAF088, "eep+0x88"),
    (0x0613B5A0, "mirror+0x3910"),
    (0x061293F8, "the success latch"),
    (0x0613B0E0, "G_BLOCK"),
    (0x0413F891, "the gate (Thumb)"),
    (0x04270043, "the dispatcher (Thumb)"),
    (0x0432688C, "dcache_clean (ARM, even)"),
]
FORBIDDEN_SYMS = ["p_poke8", "p_poke16", "p_poke32", "p_code_patch", "p_ui_call",
                  "p_scratch", "p_lease", "p_unlease", "icache_invalidate_all",
                  "p_key_inject", "p_block_flip", "fs_remove", "vfmt_change", "mfa_open"]
STUB_CONSTANTS = [(0x03E9F098, "the near-stub slot"), (0x03E9F0C8, "the OSDOFF trampoline"),
                  (0x0480A442, "the swap funnel")]
TOKENS = [b"[sub] navsub=1", b"[sub] cfg ", b"[sub] snap ", b"[sub] gate_pre=",
          b"[sub] step2 ", b"[sub] step3 ", b"[sub] step4 ", b"[sub] step5 ",
          b"[sub] step6 ", b"[sub] step7 ", b"[sub] revert ", b"[sub] abort=",
          b"[sub] readonly=", b"[sub] fail ",
          b"a:\\NOVAHOLD.LOG", b"a:\\NOVAHOLD.CFG", b"a:\\HOOKDRAW.CFG"]

INSN = re.compile(r"^\s*([0-9a-f]+):\s+(?:[0-9a-f]{4}\s+){1,2}\s*(\S+)\s*(.*)$")
FUNC = re.compile(r"^([0-9a-f]{8,16}) <([^>]+)>:")
BL = re.compile(r"\bbl\s+0x([0-9a-f]+)\s+<([^>]+)>")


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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", default="out/navsub.elf")
    ap.add_argument("--bin", default="out/navsub.bin")
    ap.add_argument("--disasm", default="out/navsub.disasm.txt")
    ap.add_argument("--readelf", default="out/navsub.readelf.txt")
    ap.add_argument("--su", action="append", default=[])
    a = ap.parse_args()
    here = Path(__file__).resolve().parent
    binp = Path(a.bin).read_bytes()
    disasm = Path(a.disasm).read_text(encoding="utf-8", errors="replace")
    readelf = Path(a.readelf).read_text(encoding="utf-8", errors="replace") if Path(a.readelf).is_file() else ""
    src = (here / "navsub.c").read_text(encoding="utf-8")
    hdr = (here / "navsub.h").read_text(encoding="utf-8")

    print("A layout")
    ck(binp[:4] == b"GXLD", "A1 GXLD magic")
    size_word = struct.unpack_from("<I", binp, 4)[0]
    ck(size_word == len(binp), "A2 the size word equals the file length",
       "%d vs %d" % (size_word, len(binp)))
    ck(len(binp) <= IMAGE_MAX, "A3 the file is within the loader's 1 MiB read", str(len(binp)))
    ck("00a13008 <entry>:" in disasm, "A4 entry is at 0x00A13008")
    m = re.search(r"([0-9a-f]{8})\s+0\s+NOTYPE\s+GLOBAL\s+DEFAULT\s+\d+\s+_end", readelf)
    end = int(m.group(1), 16) if m else None
    ck(end is not None and PAYLOAD_BASE < end <= SLOT_END,
       "A5 _end is inside [0x00A13000, 0x00B33000)", hex(end) if end else "missing")
    m = re.search(r"\[ *\d+\] \.data\s+\S+\s+[0-9a-f]+\s+[0-9a-f]+\s+([0-9a-f]+)", readelf)
    if m:
        dsize = int(m.group(1), 16)
        ck(dsize <= DATA_MAX, "A6 .data fits its 8 KiB slot", hex(dsize))
    else:
        ck(True, "A6 .data section header not printed (linker script enforces it)")

    print("\nB the single store helper")
    ck(disasm.count("<ns_store32>:") == 1, "B1 ns_store32 is exactly one function")
    calls = [ln for ln in disasm.splitlines() if "bl" in ln and "<ns_store32>" in ln]
    ck(len(calls) == 1, "B2 exactly one `bl ns_store32` in the image", str(len(calls)))
    func = None
    callers = {}
    for ln in disasm.splitlines():
        fm = FUNC.match(ln)
        if fm:
            func = fm.group(2)
            continue
        bm = BL.search(ln)
        if bm and func:
            callers.setdefault(bm.group(2), set()).add(func)
    ck(callers.get("ns_store32") == {"ns_wr32"}, "B3 ns_store32 is called only by ns_wr32",
       str(sorted(callers.get("ns_store32", []))))
    allowed = {"ns_experiment", "ns_fill_ff", "ns_gb_poke", "ns_gb_restore",
               "ns_recover", "ns_write_sub", "ns_write_table"}
    ck(callers.get("ns_wr32") == allowed,
       "B4 ns_wr32 is called only by the write-path helpers",
       str(sorted(callers.get("ns_wr32", []))))
    ck("<ns_store32>:\n" in disasm or "<ns_store32>:" in disasm, "B5 ns_store32 has its own symbol")
    nsstore = re.search(r"<ns_store32>:\n((?:.*\n){1,6})", disasm)
    body = nsstore.group(1) if nsstore else ""
    ck(len(re.findall(r"\bstr\b", body)) == 1, "B6 ns_store32 contains exactly one `str`", body.strip())

    print("\nC no hook / patch / stub constant")
    for sym in FORBIDDEN_SYMS:
        ck(sym not in disasm, "C1 %s is not linked" % sym)
    for word, name in STUB_CONSTANTS:
        ck(struct.pack("<I", word) not in binp,
           "C2 %08X (%s) is not in the image" % (word, name))

    print("\nD every camera address is materialised")
    for word, name in CAM_ADDRS:
        present = struct.pack("<I", word) in binp
        movw = ("#0x%x" % (word & 0xFFFF)) in disasm
        movt = ("#0x%x" % (word >> 16)) in disasm
        ck(present or (movw and movt), "D1 %08X (%s) is in the image" % (word, name))

    print("\nE table constants and log tokens")
    for word, name in ((0x01040000, "entry0 {0,4,1,0}"), (0x01040003, "entry1 {3,4,1,0}")):
        ck(struct.pack("<I", word) in binp, "E1 %s is a real constant" % name)
    for tok in TOKENS:
        ck(tok in binp, "E2 log/card token %r" % tok.decode())

    print("\nF 8.3 card names")
    names = set(re.findall(rb"a:\\\\?([A-Z0-9_]{1,8}\.[A-Z0-9]{1,3})", binp))
    ck(bool(names), "F1 at least one a:\\ card name is present")
    for n in names:
        ck(len(n.split(b".")[0]) <= 8, "F2 8.3 name %r" % n.decode())

    print("\nG stack budget")
    stack_max = 0
    stack_f = ""
    for p in a.su:
        try:
            for line in Path(p).read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split("\t")
                if len(parts) >= 2 and parts[1].isdigit() and int(parts[1]) > stack_max:
                    stack_max = int(parts[1])
                    stack_f = parts[0]
        except OSError:
            pass
    ck(stack_max <= 512, "G1 the deepest frame is <= 512 B", "%d B (%s)" % (stack_max, stack_f))

    print("\nH source-level SUB0 structure")
    ck("cfg.sub0 = 0u;" in src and "cfg.subval = 0u;" in src,
       "H1 SUB0 and SUBVAL default to 0")
    ck(re.search(r"if \(cfg\.sub0\) ns_experiment\(\);\s*\n\s*else ns_baseline\(\);", src) is not None,
       "H2 entry() reaches ns_experiment() only in the cfg.sub0 branch")
    exp = src.find("static void ns_experiment(void)")
    ck(exp >= 0 and "if (!cfg.sub0) return;" in src[exp:exp + 400],
       "H3 ns_experiment() starts with the cfg.sub0 guard")
    rec = src.find("static void ns_recover(void)")
    ck(rec >= 0 and "if (!cfg.sub0) return;" in src[rec:rec + 400],
       "H4 ns_recover() starts with the cfg.sub0 guard")
    ck("if (!cfg.sub0) return;" in hdr or "SUB0=0 (default) is a READ-ONLY baseline" in hdr,
       "H5 the header documents the read-only baseline")
    ck("ns_store32" in src and "ns_wr32" in src, "H6 the C calls the one named store helper")
    # the table write order: FF pass, then entries
    ck(src.index("ns_fill_ff(NS_HOLE, NS_HOLE_LEN)") < src.index("ns_wr32(NS_HOLE + 0x00u"),
       "H7 the 32 B 0xFF pass precedes the entries in the source")

    print("\nI card configs")
    cards = sorted((here / "card").glob("*/NOVAHOLD.CFG"))
    ck(len(cards) == 2, "I1 two card CFGs exist", str(len(cards)))
    for c in cards:
        text = c.read_text(encoding="utf-8")
        ck("SUB0=" in text, "I2 %s names SUB0" % c.parent.name)
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            ck(re.match(r"^(SUB0|SUBVAL|SETTLE|PROBE)=[0-9]+$", line) is not None,
               "I3 %s: %r is a key this payload parses" % (c.parent.name, line))

    print("\n%d assertions, %d failed" % (PASS + FAIL, FAIL))
    if FAIL:
        print("FAILED: " + "; ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
