#!/usr/bin/env python3
"""check_navv11.py -- static red-line check for the GX9 navv11 payload (out/GX9LDR_NAVV11.BIN).

navv11 is navv10 plus camera page 9 (live) and camera pages 2/3 (preview-only).  This checker is
about the things those additions can break:

  WHAT COULD GO WRONG                     GROUP
  a page-0 change (the 466 navv10 assertions) 2  (page0_live.c/h and page0_page.c/h are
                                              BYTE-IDENTICAL to navv10's; navv9's 26 files too)
  a wrong field address / bit / width     3  (the three generated tables vs the two analysis
                                              artefacts; page 0's table is navv10's field for field)
  a write to a field nobody vetted        4  (the write surface: exactly three p_call sites, each
                                              inside p0_call/p9_call/p23_open; no mirror address in
                                              the image that P0F/P9F/G_BLOCK does not name; the
                                              pages-2/3 header has no address member at all)
  the fallback stops being a fallback     5  (REAL/P9REAL/P0L1/P9L1/P23L1 defaults and ranges;
                                              every navv11 entry point early-returns)
  the payload contract (GXLD/entry/seal)  1
  a libc helper the firmware does not have 6  (no __aeabi_*, no printf/malloc)

usage: python port/gx9/navv11/check_navv11.py --elf out/navv11.elf --bin out/navv11.bin \
           --sealed out/navv11.sealed.bin --disasm out/navanav.disasm.txt \
           --readelf out/navanav.readelf.txt --json9 out/page-map-others/items.json \
           --hdr0 page0_fields.h --hdr9 page9_fields.h --hdr23 p23_fields.h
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
PARENT10 = ROOT / "port" / "gx9" / "navv10"
PARENT9 = ROOT / "port" / "gx9" / "navv9"

PAYLOAD_BASE = 0x00A13000
SLOT_END = 0x00B33000
HOLE_END = 0x00C40000
MAX_FILE = 0x100000
MIRROR_LO, MIRROR_HI = 0x06137C90, 0x0613C000
G_BLOCK = 0x0613B0E0
PG0_TABLE = 0x05EB08E0
PG9_TABLE = 0x05EB23C0
PG2_TABLE = 0x05EB3610
PG3_TABLE = 0x05EB3358
DISPATCH = 0x04270042
NAVV10_RAW_LEN = 221408

# navv11 copies these from navv10 UNCHANGED (navv9's files, plus navv10's page-0 machine)
SAME_AS_NAVV10 = [
    "nav_pages_v8.c", "nav_pages_v8.h", "i18n_pack_v8.c", "plat_gx9.c", "plat_gx9.h",
    "nav_store_v4.c", "nav_store_v4.h", "osd_off.c", "osd_off.h", "mute_key.c", "mute_key.h",
    "mute_key2.c", "mute_key2.h", "smp_sync.c", "smp_sync.h", "sites.h", "ui.h", "ui_i18n.c",
    "stub.S", "stubv.S", "blob.S", "blobv.S", "smp_sync.S", "mute_key2.S", "navanav.ld",
    "osd_stub.ld", "page0_live.c", "page0_live.h", "page0_page.c", "page0_page.h",
]
EDITED = {
    "ui.c": ["pages_v11.h", "page9_live.h", "p9_slot(r)", "UI_MAX_PAGES   13",
             "v11_page_is_p9(ui_page) && p9_index(i) < 0", "ui_val_other[p][r] = v11_page_row_current(p, r)"],
    "navanav.c": ["page9_live.h", "p23_page.h", "pages_v11.h", "cfg.p9real", "cfg.p9l1",
                  "cfg.p23l1", "p9_set_real", "p9_set_l1", "p23_set_l1", "p9_commit(r, idx)",
                  "p9_open(nr)", "p23_open(pg, nr)", "p9_note_row", "p9_stat_wrok()",
                  "p23_stat_l1()", "MAX_PAGE      12u"],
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
    ap.add_argument("--json9", required=True)
    ap.add_argument("--hdr0", required=True)
    ap.add_argument("--hdr9", required=True)
    ap.add_argument("--hdr23", required=True)
    a = ap.parse_args()
    raw = Path(a.bin).read_bytes()
    sealed = Path(a.sealed).read_bytes()
    json9_path = Path(a.json9)
    json9 = json.load(open(json9_path, encoding="utf-8"))
    hdr0 = Path(a.hdr0).read_text(encoding="utf-8")
    hdr9 = Path(a.hdr9).read_text(encoding="utf-8")
    hdr23 = Path(a.hdr23).read_text(encoding="utf-8")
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
    ck(len(raw) > NAVV10_RAW_LEN, "navv11 is larger than navv10 (the new pages are in it)",
       "+%d B" % (len(raw) - NAVV10_RAW_LEN))
    end = max((v + s for v, s in syms.values()), default=0)
    ck(end <= SLOT_END, "the last symbol is inside the payload slot (0x00B33000)", hex(end))
    ck(end < HOLE_END, "…and before the hole end (0x00C40000)", hex(end))
    ck(end > PAYLOAD_BASE, "…and above the load address", hex(end))

    print("2 provenance: page 0's machine and navv9's files are BYTE-IDENTICAL to navv10's")
    for f in SAME_AS_NAVV10:
        p, q = HERE / f, PARENT10 / f
        if not p.exists():
            ck(False, "%s is present in navv11" % f)
            continue
        ck(sha(p) == sha(q), "%s is byte-identical to navv10's" % f, sha(p)[:16])
    for f, markers in EDITED.items():
        p, q = HERE / f, PARENT10 / f
        text = p.read_text(encoding="utf-8", errors="replace")
        ck(sha(p) != sha(q), "%s really changed (navv11's own copy)" % f)
        miss = [m for m in markers if m not in text]
        ck(not miss, "%s carries all %d declared navv11 hunks" % (f, len(markers)), str(miss[:3]))
    src_ui = (HERE / "ui.c").read_text(encoding="utf-8", errors="replace")
    ck("nav_pages_v8.h" in src_ui and "pages_v11.h" in src_ui,
       "ui.c delegates navv9's nine pages through pages_v11 -> page0_page -> nav_pages_v8")
    for f in ("page9_live.c", "page9_live.h", "page9_fields.h", "pages_v11.c", "pages_v11.h",
              "p23_page.c", "p23_page.h", "p23_fields.h", "gen_fields.py"):
        ck((HERE / f).is_file(), "%s exists (navv11's own file)" % f)

    print("3 the generated tables are the analysis artefacts, again")
    want9 = hashlib.sha256(json9_path.read_bytes()).hexdigest()
    ck(("P9_JSON_SHA256 \"%s\"" % want9) in hdr9, "P9_JSON_SHA256 == sha256(page-map-others)")
    ck(("P23_JSON_SHA256 \"%s\"" % want9) in hdr23, "P23_JSON_SHA256 == sha256(page-map-others)")
    r = subprocess.run([sys.executable, "-B", str(HERE / "gen_fields.py"), "--check"],
                       capture_output=True, text=True, cwd=str(HERE))
    ck(r.returncode == 0, "gen_fields.py --check passes for all three headers",
       (r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else "")
    for hdr, n, name in ((hdr0, 32, "page0"), (hdr9, 22, "page9")):
        n_rows = len(re.findall(r"^\s*\{ 0x[0-9a-fA-F]{8}u,", hdr, re.M))
        ck(n_rows == n, "the %s header has %d row entries" % (name, n), str(n_rows))
        addrs = [int(x, 16) for x in re.findall(r"^\s*\{ 0x([0-9a-fA-F]{8})u,", hdr, re.M)]
        ck(all(MIRROR_LO <= x < MIRROR_HI for x in addrs if x),
           "%s: every non-zero row address is in the mirror" % name,
           str([hex(x) for x in addrs if x and not (MIRROR_LO <= x < MIRROR_HI)]))
        ck(sum(1 for x in addrs if x) == (24 if name == "page0" else 17),
           "%s: %d rows carry an address" % (name, 24 if name == "page0" else 17),
           str(sum(1 for x in addrs if x)))
    ids0 = [int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{4}), P0K_", hdr0)]
    items0 = json.load(open(ROOT / "out" / "page0-map" / "items.json", encoding="utf-8"))["items"]
    ck(ids0 == [int(it["id"], 16) for it in items0], "page 0's ids are items.json's, in camera order")
    ids9 = [int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{4}), P9K_", hdr9)]
    items9 = [it for it in json9["items"] if it["page"] == 9]
    ck(ids9 == [int(it["id"], 16) for it in items9], "page 9's ids are items.json's, in camera order")
    ck(ids9[:1] == [0x0023] and ids9[-1:] == [0x007F], "page 9's first/last row ids are 0x0023/0x007F",
       "%s..%s" % (hex(ids9[0]), hex(ids9[-1])))
    ck("0x05eb23c0" in hdr9.lower(), "the page-9 header names the row table 0x05EB23C0")
    ck("0x05eb3610" in hdr23.lower() and "0x05eb3358" in hdr23.lower(),
       "the pages-2/3 header names both row tables")
    ck("write_abs" not in hdr23 and "0x0613" not in hdr23,
       "the pages-2/3 header contains NO field address (preview only)")

    print("4 the write surface: three firmware calls, three recipes, no unnamed mirror address")
    if "p_call" in syms:
        sites = [int(m.group(1), 16) for m in
                 re.finditer(r"^\s*([0-9a-f]+):.*\bbl\s+0x[0-9a-f]+\s+<p_call>", disasm, re.M)]
        ck(len(sites) == 3, "p_call has exactly THREE call sites (page 0, page 9, pages 2/3)",
           str(len(sites)))
        owners = sorted(owning(syms, s) or "?" for s in sites)
        ck(owners == sorted(["p0_call", "p9_call", "p23_open"]),
           "…one each in p0_call, p9_call, p23_open", str(owners))
    else:
        ck(False, "p_call is linked in")
    for fn_name, halves, offs, min_len in (
            ("p0_call", (("#0xb0e0", "#0x613"), ("#0x8e0", "#0x5eb"), ("#0x43", "#0x427")), 5, 40),
            ("p9_call", (("#0xb0e0", "#0x613"), ("#0x3c0", "#0x5eb"), ("#0x43", "#0x427")), 5, 40),
            ("p23_open", (("#0xb0e0", "#0x613"), ("#0x610", "#0x5eb"), ("#0x43", "#0x427")), 5, 40)):
        fn = syms.get(fn_name)
        ck(fn is not None, "%s exists" % fn_name, hex(fn[0]) if fn else "")
        if not fn:
            continue
        lo, hi = fn[0], fn[0] + fn[1]
        body = [line for line in disasm.splitlines()
                if (mm := re.match(r"\s*([0-9a-f]+):", line)) and lo <= int(mm.group(1), 16) < hi]
        text = "\n".join(body)
        for pair, what in (halves[0], halves[1]):
            ck(pair[0] in text and pair[1] in text,
               "%s materialises %s" % (fn_name, what))
        for off in ("#0x0", "#0x2", "#0x4", "#0xa", "#0xc"):
            ck(off in text, "…and pokes G_BLOCK+%s" % off[1:])
        ck(len(body) > min_len, "%s is a real function body" % fn_name, "%d instructions" % len(body))
    # every mirror-window word in the image must be a P0F/P9F address or G_BLOCK
    addrs0 = [int(x, 16) for x in re.findall(r"^\s*\{ 0x([0-9a-fA-F]{8})u,", hdr0, re.M)]
    addrs9 = [int(x, 16) for x in re.findall(r"^\s*\{ 0x([0-9a-fA-F]{8})u,", hdr9, re.M)]
    named = {x for x in addrs0 + addrs9 if x} | {G_BLOCK}
    stray = []
    for off in range(0, len(raw) - 4, 4):
        w = struct.unpack_from("<I", raw, off)[0]
        if MIRROR_LO <= w < MIRROR_HI and w not in named:
            stray.append((off, hex(w)))
    ck(not stray, "no mirror-window address in the image is outside P0F/P9F + G_BLOCK",
       str(stray[:4]))
    ck("0x04270042" in hdr9.lower(), "the page-9 header names the dispatcher")

    print("5 the fallback switches")
    nav = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    ck("cfg.real = 1u;" in nav, "REAL= defaults to 1")
    ck("cfg.p0l1 = 1u;" in nav, "P0L1= defaults to 1")
    ck("cfg.p9real = 1u;" in nav, "P9REAL= defaults to 1")
    ck("cfg.p9l1 = 1u;" in nav, "P9L1= defaults to 1")
    ck("cfg.p23l1 = 1u;" in nav, "P23L1= defaults to 1")
    for key in ("REAL", "P0L1", "P9REAL", "P9L1", "P23L1"):
        ck(re.search(r'key_match\(cfgbuf, i, "%s"\)' % key, nav) is not None, "%s= is parsed" % key)
    for key, hi in (("REAL", 1), ("P0L1", 2), ("P9REAL", 1), ("P9L1", 2), ("P23L1", 1)):
        ck(re.search(r"cfg_num\(cfgbuf, i, k, 0u, %du, &cfg\.%s\)" % (hi, key.lower()), nav) is not None,
           "%s= is range-checked 0..%d" % (key, hi))
    live9 = (HERE / "page9_live.c").read_text(encoding="utf-8", errors="replace")
    ck("if (!p9_real_on) return;" in live9, "p9_refresh() returns before ANY read when P9REAL=0")
    ck(re.search(r"int p9_commit\(int row, int idx\)\s*\{[^}]*if \(!p9_real_on", live9, re.S) is not None,
       "p9_commit() returns before ANY write when P9REAL=0")
    ck(re.search(r"int p9_open\(int row\)\s*\{[^}]*if \(!p9_real_on", live9, re.S) is not None,
       "p9_open() returns before ANY call when P9REAL=0")
    p23 = (HERE / "p23_page.c").read_text(encoding="utf-8", errors="replace")
    ck(re.search(r"0xau,\s*2u", p23) is None,
       "p23_page.c never writes level 2 (there is no commit path on pages 2/3)")
    ck('p_poke8 (P23_GBLOCK + 0xau, 1u);' in p23, "p23_open() writes level 1, never level 2")
    ck("if (!p23_l1_on) return 0;" in p23, "P23L1=0 returns before ANY call")
    pages = (HERE / "pages_v11.c").read_text(encoding="utf-8", errors="replace")
    ck("return p0_real() ? n + 3 : n;" in pages,
       "v11_page_count() adds camera 9 + pages 2/3 only in real mode (9 + 1 + 3 = 13)")
    ck("v11_page_is_p9" in pages and "P9_MENU_PAGE" in pages,
       "page 10 is camera page 9 (P9_MENU_PAGE)")
    ck("P23_MENU_P2" in pages and "P23_MENU_P3" in pages,
       "pages 11/12 are camera pages 2/3")
    ck("return (P9_CAT(row) == P9_CAT_NONE) ? 1 : 0;" in pages,
       "page 9 marks exactly its no-field rows with ' *'")
    ck("if (!p9_real()) return P9_H_OFF;" in pages,
       "P9REAL=0 makes every page-9 row explain that it is read-only")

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
    print("PASS -- the contract, the provenance, the generated tables, the write surface and the "
          "fallback switches are all as documented")
    return 0


if __name__ == "__main__":
    sys.exit(main())
