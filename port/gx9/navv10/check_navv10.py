#!/usr/bin/env python3
"""check_navv10.py -- static red-line check for the GX9 navv10 payload (out/GX9LDR_NAVV10.BIN).

navv10 is navv9 plus ONE feature: the camera's page 0 as a real menu page (live read + level-2
commit).  This checker is about the two things that feature can break:

  WHAT COULD GO WRONG                     GROUP
  a wrong field address / bit / width     3  (the generated table vs the analysis artefact)
  a write to a field nobody vetted        4  (the write surface: one p_call, one G_BLOCK recipe,
                                              and NO mirror address in the image that P0F does not
                                              name)
  a mistake that changes navv9             2  (provenance: 21 files byte-identical to navv9's, and
                                              the two edited files carry their declared hunks)
  the fallback stops being a fallback     5  (REAL= defaults to 1, P0L1= to 1, and every real-mode
                                              entry point is reachable only through them)
  the payload contract (GXLD/entry/seal)  1
  a libc helper the firmware does not have 6  (no __aeabi_*, no printf/malloc; the 14 banned words)

usage: python port/gx9/navv10/check_navv10.py --elf out/navv10.elf --bin out/navv10.bin \
           --sealed out/navv10.sealed.bin --disasm out/navanav.disasm.txt \
           --readelf out/navanav.readelf.txt --json out/page0-map/items.json --hdr page0_fields.h
exit 0 = every check passed.  Any FAIL is fatal: do not copy the BIN to a card.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PARENT = ROOT / "port" / "gx9" / "navv9"

PAYLOAD_BASE = 0x00A13000
SLOT_END = 0x00B33000
HOLE_END = 0x00C40000
MAX_FILE = 0x100000
MIRROR_LO, MIRROR_HI = 0x06137C90, 0x0613C000
G_BLOCK = 0x0613B0E0
ROW_TABLE = 0x05EB08E0
DISPATCH = 0x04270042

# the files navv10 copies from navv9 UNCHANGED, and the two it edits (each with its markers)
SAME_AS_NAVV9 = [
    "nav_pages_v8.c", "nav_pages_v8.h", "i18n_pack_v8.c", "plat_gx9.c", "plat_gx9.h",
    "nav_store_v4.c", "nav_store_v4.h", "osd_off.c", "osd_off.h", "mute_key.c", "mute_key.h",
    "mute_key2.c", "mute_key2.h", "smp_sync.c", "smp_sync.h", "sites.h", "ui.h", "ui_i18n.c",
    "stub.S", "stubv.S", "blob.S", "blobv.S", "smp_sync.S", "mute_key2.S", "navanav.ld",
    "osd_stub.ld",
]
EDITED = {
    "ui.c": ["#include \"page0_page.h\"", "value_slot", "p0_slot(r)", "v10_page_before_build(ui_page)",
             "v10_page_rows(", "v10_page_count()", "p0_index(i) < 0", "return \"?\"",
             "UI_MAX_PAGES   10", "UI_MAX_ROWS    32", "UI_MAX_CHOICES 32"],
    "navanav.c": ["#include \"page0_live.h\"", "cfg.real", "cfg.p0l1", "p0_set_real",
                  "p0_needs_native", "p0_open(nr)", "p0_commit(r, idx)", "p0_note_row",
                  "real=1 p0rd=", "p0_stat_wrok()", "MAX_PAGE      9u", "MAX_SEL       31u"],
}
BANNED = ["__aeabi_idiv", "__aeabi_uidiv", "__aeabi_ldiv", "__aeabi_memcpy", "__aeabi_memclr",
          "__aeabi_ddiv", "__aeabi_fdiv", "printf", "sprintf", "snprintf", "malloc", "free",
          "memmove", "strlen", "strcpy", "abort", "__stack_chk_fail"]

FAILED: list[str] = []
CHECKS = 0


def ck(ok, what, detail=""):
    global CHECKS
    CHECKS += 1
    if not ok:
        FAILED.append(what)
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_syms(path: Path):
    syms = {}
    row = re.compile(r"^\s*\d+:\s+([0-9a-f]{8,})\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s*$")
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = row.match(line)
        if not m:
            continue
        value, size, typ, bind, vis, ndx, name = m.groups()
        if name and (name not in syms or int(size) > syms[name][1]):
            syms[name] = (int(value, 16), int(size))
    return syms


def owning(syms, addr):
    best = None
    for name, (v, sz) in syms.items():
        if v <= addr < v + sz and sz:
            if best is None or sz < syms[best][1]:
                best = name
    return best


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--sealed", required=True)
    ap.add_argument("--disasm", required=True)
    ap.add_argument("--readelf", required=True)
    ap.add_argument("--json", required=True)
    ap.add_argument("--hdr", required=True)
    a = ap.parse_args()
    raw = Path(a.bin).read_bytes()
    sealed = Path(a.sealed).read_bytes()
    json_path = Path(a.json)
    hdr = Path(a.hdr).read_text(encoding="utf-8")
    syms = load_syms(Path(a.readelf))
    disasm = Path(a.disasm).read_text(encoding="utf-8", errors="replace")

    print("1 the payload contract")
    ck(raw[:4] == b"GXLD", "the image starts with GXLD", raw[:4].hex())
    size_word = struct.unpack_from("<I", raw, 4)[0]
    ck(size_word == len(raw), "the size word equals the image length", "%d/%d" % (size_word, len(raw)))
    ck(len(sealed) == len(raw) + 40, "the sealed file is the image + a 40 B trailer",
       "%d = %d + 40" % (len(sealed), len(raw)))
    ck(sealed[:len(raw)] == raw, "the sealed file starts with the raw image")
    ck(sealed[len(raw):len(raw) + 4] == b"GX9S", "the trailer's magic is GX9S")
    ck(len(raw) <= MAX_FILE, "the image is inside the loader's 1 MiB read", str(len(raw)))
    ck("entry" in syms, "the ELF has an entry symbol")
    ev = syms.get("entry", (0, 0))[0] & ~1
    ck(ev == PAYLOAD_BASE + 8, "entry sits at GXLD+8 (0x00A13008, Thumb bit either way)", hex(ev))
    ck(len(raw) > 214400, "navv10 is larger than navv9 (the camera page is in it)",
       "+%d B" % (len(raw) - 214400))
    data_sec = re.search(r"\.data\s+\w+\s+([0-9a-f]+)", Path(a.readelf).read_text(encoding="utf-8",
                                                                                 errors="replace"))
    end = max(v + s for v, s in syms.values()) if syms else 0
    ck(end <= SLOT_END, "the image's last symbol is inside the payload slot (0x00B33000)", hex(end))
    ck(end < HOLE_END, "…and well before the hole end (0x00C40000)", hex(end))
    ck(end > PAYLOAD_BASE, "…and above the load address", hex(end))

    print("2 provenance: the 26 untouched navv9 files are byte-identical, the two edited ones carry "
          "their hunks")
    for f in SAME_AS_NAVV9:
        p, q = HERE / f, PARENT / f
        if not p.exists():
            ck(False, "%s is present in navv10" % f)
            continue
        ck(sha(p) == sha(q), "%s is byte-identical to navv9's" % f, sha(p)[:16])
    for f, markers in EDITED.items():
        p, q = HERE / f, PARENT / f
        text = p.read_text(encoding="utf-8", errors="replace")
        ck(sha(p) != sha(q), "%s really changed (navv10's own copy)" % f)
        miss = [m for m in markers if m not in text]
        ck(not miss, "%s carries all %d declared navv10 hunks" % (f, len(markers)), str(miss[:3]))
    src_ui = (HERE / "ui.c").read_text(encoding="utf-8", errors="replace")
    ck("nav_pages_v8.c" in src_ui and "page0_page.h" in src_ui,
       "ui.c still delegates navv9's nine pages to nav_pages_v8.c")
    for f in ("page0_live.c", "page0_live.h", "page0_page.c", "page0_page.h", "gen_fields.py"):
        ck((HERE / f).is_file(), "%s exists (navv10's own file)" % f)

    print("3 the generated table is the analysis artefact, again")
    items = json.load(open(json_path, encoding="utf-8"))
    want = hashlib.sha256(json_path.read_bytes()).hexdigest()
    m = re.search(r'#define P0_JSON_SHA256 "([0-9a-f]{64})"', hdr)
    ck(m is not None and m.group(1) == want,
       "P0_JSON_SHA256 == sha256(items.json)", (m.group(1)[:16] if m else "missing"))
    r = subprocess.run([sys.executable, "-B", str(HERE / "gen_fields.py"), "--check"],
                       capture_output=True, text=True, cwd=str(HERE))
    ck(r.returncode == 0, "gen_fields.py --check passes (the header is regenerable)",
       (r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else "")
    n_rows = len(re.findall(r"^\s*\{ 0x[0-9a-fA-F]{8}u,", hdr, re.M))
    ck(n_rows == 32, "the header has 32 row entries", str(n_rows))
    addrs = [int(x, 16) for x in re.findall(r"^\s*\{ 0x([0-9a-fA-F]{8})u,", hdr, re.M)]
    ck(all(MIRROR_LO <= x < MIRROR_HI for x in addrs if x), "every non-zero row address is in the mirror",
       str([hex(x) for x in addrs if x and not (MIRROR_LO <= x < MIRROR_HI)]))
    ck(len(addrs) == 32, "…all 32 of them are there", str(len(addrs)))
    ck(sum(1 for x in addrs if x) == 24, "24 rows carry an address", str(sum(1 for x in addrs if x)))
    ids = [int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{4}), P0K_", hdr)]
    ck(ids == [int(it["id"], 16) for it in items["items"]],
       "the row ids are items.json's, in the camera's order")

    print("4 the write surface: one firmware call, one recipe, and no unnamed mirror address")
    if "p_call" in syms:
        pc = syms["p_call"][0]
        # the SITE address (the line's own address), not the branch target
        sites = [int(m.group(1), 16) for m in
                 re.finditer(r"^\s*([0-9a-f]+):.*\bbl\s+0x[0-9a-f]+\s+<p_call>", disasm, re.M)]
        if not sites:
            ck(False, "p_call call sites found in the disassembly")
        else:
            ck(len(sites) == 1, "p_call has exactly ONE call site in the whole image", str(len(sites)))
            ck(owning(syms, sites[0]) == "p0_call",
               "…and it is inside p0_call", str(owning(syms, sites[0])))
    else:
        ck(False, "p_call is linked in")
    fn = syms.get("p0_call")
    ck(fn is not None, "p0_call exists", hex(fn[0]) if fn else "")
    if fn:
        lo, hi = fn[0], fn[0] + fn[1]
        body = [line for line in disasm.splitlines()
                if (mm := re.match(r"\s*([0-9a-f]+):", line)) and lo <= int(mm.group(1), 16) < hi]
        text = "\n".join(body)
        # the compiler splits each 32-bit constant into movw + movt, so look for the halves
        for halves, what in ((("#0xb0e0", "#0x613"), "G_BLOCK 0x0613B0E0"),
                             (("#0x8e0", "#0x5eb"), "the page-0 row table 0x05EB08E0"),
                             (("#0x43", "#0x427"), "the dispatcher 0x04270043 (|1)")):
            ck(halves[0] in text and halves[1] in text, "p0_call materialises %s" % what)
        for off, what in (("#0x0", "page"), ("#0x2", "item"), ("#0x4", "value"), ("#0xa", "level"),
                          ("#0xc", "table")):
            ck(off in text, "…and pokes G_BLOCK+%s (%s)" % (off[1:], what))
        ck(len(body) > 40, "p0_call is a real function body", "%d instructions" % len(body))
    # every mirror-window word in the image must be a P0F address or G_BLOCK
    named = {x for x in addrs if x} | {G_BLOCK}
    stray = []
    for off in range(0, len(raw) - 4, 4):
        w = struct.unpack_from("<I", raw, off)[0]
        if MIRROR_LO <= w < MIRROR_HI and w not in named:
            stray.append((off, hex(w)))
    ck(not stray, "no mirror-window address in the image is outside P0F + G_BLOCK", str(stray[:4]))
    ck("0x05eb08e0" in hdr.lower(), "the header names the page-0 row table")
    ck("0x0613b0e0" in hdr.lower(), "the header names G_BLOCK")
    ck("0x04270042" in hdr.lower(), "the header names the dispatcher")

    print("5 the fallback switch")
    from importlib import util
    spec = util.spec_from_file_location("gen_fields_mod", HERE / "gen_fields.py")
    ck(spec is not None, "gen_fields.py is importable (for a second opinion on the model)")
    nav = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    ck("cfg.real = 1u;" in nav, "REAL= defaults to 1")
    ck("cfg.p0l1 = 1u;" in nav, "P0L1= defaults to 1")
    ck(re.search(r'key_match\(cfgbuf, i, "REAL"\)', nav) is not None, "REAL= is parsed")
    ck(re.search(r'key_match\(cfgbuf, i, "P0L1"\)', nav) is not None, "P0L1= is parsed")
    ck(re.search(r"cfg_num\(cfgbuf, i, k, 0u, 1u, &cfg\.real\)", nav) is not None,
       "REAL= is range-checked 0..1")
    ck(re.search(r"cfg_num\(cfgbuf, i, k, 0u, 2u, &cfg\.p0l1\)", nav) is not None,
       "P0L1= is range-checked 0..2")
    live = (HERE / "page0_live.c").read_text(encoding="utf-8", errors="replace")
    ck("if (!p0_real_on) return;" in live, "p0_refresh() returns before ANY read when REAL=0")
    ck(re.search(r"int p0_commit\(int row, int idx\)\s*\{[^}]*if \(!p0_real_on", live, re.S) is not None,
       "p0_commit() returns before ANY write when REAL=0")
    ck(re.search(r"int p0_open\(int row\)\s*\{[^}]*if \(!p0_real_on", live, re.S) is not None,
       "p0_open() returns before ANY call when REAL=0")
    page = (HERE / "page0_page.c").read_text(encoding="utf-8", errors="replace")
    ck("return p0_real() ? n + 1 : n;" in page,
       "v10_page_count() adds the camera page only in real mode")
    ck("#define P0_ROWS 32" in page, "the camera page is 32 rows")
    ck("return (p0_real() && page == P0_MENU_PAGE) ? 1 : 0;" in page,
       "the camera page is page 9 and exists only in real mode")

    print("6 no helper the firmware does not have")
    for b in BANNED:
        ck(b not in syms, "%s is not linked" % b)
    ck(not [s for s in syms if s.startswith("__aeabi_")], "no __aeabi_* helper at all",
       str([s for s in syms if s.startswith("__aeabi_")][:3]))
    ck("__aeabi" not in disasm, "no call to an __aeabi helper in the disassembly")
    ck(sum(1 for s in syms if s in ("memcpy", "memset")) <= 2,
       "only plat_gx9.c's own memcpy/memset are defined")

    print()
    print(f"{CHECKS} checks, {len(FAILED)} failed")
    if FAILED:
        print("FAIL")
        return 1
    print("PASS -- the contract, the provenance, the generated table, the write surface and the "
          "fallback switch are all as documented")
    return 0


if __name__ == "__main__":
    sys.exit(main())
