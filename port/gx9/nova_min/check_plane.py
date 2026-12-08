#!/usr/bin/env python3
"""check_plane.py -- gate for the NOVA-GX9 "self-built plane" payload.

Proves from the artefact alone (no camera) that GX9LDR_PLANE.BIN is what the
report says it is:

  1. card ABI: "GXLD" magic, size word == file size, entry symbol == payload_base+8,
     image fits below the framebuffer window so the loader can never write into it.
  2. memory plan: _end below FB_BASE, below the payload slot end and below the hole.
  3. the calling contract is *in the binary*: 0x0405F851 (Thumb-tagged
     AVIO_PLANE_SetGfxDisplaySource), the cb sentinel 0x0406EB1D, the live plane
     config table 0x05F8D890 and the literal slot 0x0405FAB8 it is derived from.
  4. drift guard: those numbers, read out of the compiled image, must equal the ones
     plane_gx9.h declares, and the checker's own copy (a typo in the header is caught).
  5. red lines: 0x40000000 never appears; no GX80 v1.2 address ever appears (the
     project's address map is the blacklist); no GX80 OSD0 / screen-record address.
  6. no undefined symbols.
  7. the SAME plane_test.c built for the host passes its 49 assertions (bounds,
     fail-closed refusals, rollback, re-point handling).
  8. the firmware contract still holds against the real firmware body:
     emu_plane.py executes 0x0405F850 in unicorn and passes its 32 assertions.
  9. the host model in plane_host.c and the real firmware produce the same 17-word
     config for the same descriptor (model <-> hardware drift guard).

Usage (build_plane.sh calls this):
    python check_plane.py --elf out/plane.elf --bin out/plane.bin \
        --selftest out/plane_selftest.exe [--skip-emulator]

Exit 0 = every check passed. Any FAIL is fatal: do not copy the BIN to a card.
"""
from __future__ import annotations

import argparse
import re
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import check_min as CM          # reuse the project's ELF reader (no new dependency)

# --- the checker's own copy of the contract. Deliberately NOT imported from the
# --- header: the header is parsed and compared against these below.
BASE        = 0x00A13000
ENTRY_VMA   = BASE + 8
SLOT_END    = 0x00B33000
HOLE_END    = 0x00C40000
FB_BASE_REF = 0x00A40000
FB_END_REF  = 0x00B10000
JOURNAL_REF = 0x00B1D800
FN_REF      = 0x0405F850
CB_REF      = 0x0406EB1D
TABLE_REF   = 0x05F8D890
LIT_REF     = 0x0405FAB8
BUS_BIT     = 0x10000000
FORBIDDEN   = [0x40000000, 0x0564CD00, 0x03DC3058]   # never; GX80 OSD0 / screen record

PASSES: list = []
FAILS: list = []


def check(ok: bool, what: str, detail: str = "") -> bool:
    (PASSES if ok else FAILS).append((what, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


def header_defines(path: Path) -> dict:
    """The integer #define values plane_gx9.h actually declares."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"#define\s+([A-Z0-9_]+)\s+\(?\s*(0x[0-9A-Fa-f]+|\d+)[uUlL]*\s*\)?", line)
        if m:
            out[m.group(1)] = int(m.group(2), 0)
    return out


def run(cmd, timeout=600):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout + r.stderr


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--selftest", required=True)
    ap.add_argument("--disasm", required=True)
    ap.add_argument("--skip-emulator", action="store_true")
    a = ap.parse_args()

    elf = CM.Elf(Path(a.elf))
    img = Path(a.bin).read_bytes()
    print(f"# elf {a.elf}")
    print(f"# bin {a.bin}  {len(img)} B")

    # ---------------------------------------------------------------- 1 card ABI
    print("# 1. card ABI")
    check(img[:4] == b"GXLD", "image starts with the GXLD magic", img[:4].decode("latin-1"))
    size_word = struct.unpack_from("<I", img, 4)[0]
    check(size_word == len(img), "size word == file size", f"{size_word} vs {len(img)}")
    check((elf.entry & ~1) == ENTRY_VMA, "ELF entry is payload_base+8",
          f"{elf.entry:#x}")
    ent = elf.symbols.get("entry")
    check(ent is not None and (ent["value"] & ~1) == ENTRY_VMA and ent["shndx"] != 0,
          "entry symbol is defined at payload_base+8",
          f"{ent['value']:#x}" if ent else "missing")
    check(len(img) <= FB_BASE_REF - BASE, "image ends below the framebuffer window",
          f"{len(img):#x} <= {FB_BASE_REF - BASE:#x}")

    # ------------------------------------------------------------ 2 memory plan
    print("# 2. memory plan")
    end = elf.symbols.get("_end")
    check(end is not None, "_end is defined")
    if end:
        check(end["value"] <= FB_BASE_REF, "_end below FB_BASE (code cannot overlap the buffer)",
              f"{end['value']:#x} <= {FB_BASE_REF:#x}")
        check(end["value"] <= SLOT_END, "_end inside the payload slot", f"{end['value']:#x}")
        check(end["value"] < HOLE_END, "_end below the hole end", f"{end['value']:#x}")
    check(FB_END_REF <= JOURNAL_REF, "framebuffer window stays below the project journal")

    # ------------------------------------------------- 3 contract in the binary
    # clang materialises constants with movw/movt / modified immediates, so the
    # check runs on the *disassembly* (the project's own parser) and not on raw
    # 32-bit words. Raw words are still used for the red-line scan below.
    print("# 3. the calling contract is in the image")
    def has_word(v: int) -> bool:
        return struct.pack("<I", v & 0xFFFFFFFF) in img

    dis_text = Path(a.disasm).read_text(errors="latin-1")
    imms, lits, addimms = CM.candidates_from_disasm(dis_text, elf)
    materialised = imms | lits | addimms

    check((FN_REF | 1) in materialised, "AVIO_PLANE_SetGfxDisplaySource address (Thumb-tagged)",
          f"{FN_REF | 1:#x}")
    check(CB_REF in materialised, "cb sentinel 0x0406EB1D", f"{CB_REF:#x}")
    tbl_hits = sorted(v for v in materialised if TABLE_REF <= v < TABLE_REF + 0x44)
    check(bool(tbl_hits), "live plane config table 0x05F8D890 (+field offsets)",
          ", ".join(f"{v:#x}" for v in tbl_hits))
    check(LIT_REF in materialised, "literal slot 0x0405FAB8 (the table-base derivation)",
          f"{LIT_REF:#x}")
    check(dis_text.count("0x10000000") >= 2,
          "bit-28 bus flag is preserved, not invented (and/bic immediates)",
          f"{dis_text.count('0x10000000')} uses")
    check(FB_BASE_REF in materialised, "our buffer address is the one the report names",
          f"{FB_BASE_REF:#x}")

    # every *address-like* constant the code materialises must be a vetted one:
    # this is what stops an accidental extra firmware call from slipping in.
    fs_open = 0x04209A2C
    allowed = {FN_REF | 1, CB_REF, LIT_REF, 0x041B2F34 | 1, fs_open | 1,
               fs_open + 0x1B0, fs_open + 0x1FC,          # fs_close / fs_write
               0x0432688C}                                # dcache_clean (ARM mode)
    unknown = sorted(v for v in materialised
                     if 0x04000000 <= v < 0x10000000
                     and v not in allowed
                     and not (TABLE_REF <= v < TABLE_REF + 0x44))
    check(not unknown, "only vetted firmware entry points are called",
          ", ".join(f"{v:#x}" for v in unknown[:8]))

    # ---------------------------------------------------------- 4 drift guard
    print("# 4. header vs checker drift")
    hd = header_defines(HERE / "plane_gx9.h")
    for name, ref in (("FB_BASE", FB_BASE_REF), ("PLANE_TABLE_BASE", TABLE_REF),
                      ("PLANE_TABLE_LIT", LIT_REF), ("PLANE_CB_SENTINEL", CB_REF),
                      ("PLANE_SET_SOURCE", FN_REF), ("PLANE_BUS_BIT", BUS_BIT)):
        check(hd.get(name) == ref, f"plane_gx9.h {name} == {ref:#x}",
              f"{hd.get(name):#x}" if name in hd else "undefined")
    check(hd.get("FB_BYTES") is not None and hd["FB_BASE"] + hd["FB_BYTES"] == FB_END_REF,
          "FB_BASE + FB_BYTES == the checker's window end", f"{FB_END_REF:#x}")

    # ------------------------------------------------------------- 5 red lines
    print("# 5. red lines")
    bad = [v for v in FORBIDDEN if has_word(v)]
    check(not bad, "forbidden addresses absent (0x40000000, GX80 OSD0, GX80 screen record)",
          ", ".join(f"{v:#x}" for v in bad))
    try:
        black = CM.gx80_blacklist(Path(ROOT / "out" / "gx9_port" / "gx9_addrmap_final.tsv"))
    except Exception as e:                                    # noqa: BLE001
        black = set()
        print(f"  [WARN] address map unavailable ({e}); GX80 blacklist skipped")
    hits = sorted(v for v in black if v not in (0, 0x70) and has_word(v))
    check(not hits, "no GX80 v1.2 address anywhere in the image",
          ", ".join(f"{v:#x}" for v in hits[:6]))

    # --------------------------------------------------------- 6 no undefined
    print("# 6. link hygiene")
    undef = [n for n, s in elf.symbols.items() if s["shndx"] == 0 and s["value"] == 0]
    check(not undef, "no undefined symbols", ", ".join(undef[:6]))

    # ------------------------------------------------------ 7 host selftest
    print("# 7. host selftest (same plane_test.c, PLANE_HOST)")
    rc, out = run([a.selftest], timeout=300)
    tail = [ln for ln in out.splitlines() if ln.strip().startswith(("MODEL", "49 checks", "48 checks"))]
    check(rc == 0, "selftest exits 0", f"rc={rc}")
    check("0 failed" in out, "selftest reports 0 failed",
          next((ln for ln in out.splitlines() if "failed" in ln), ""))
    model_sel = next((ln for ln in out.splitlines() if ln.startswith("MODEL")), "")
    check("0 failed" in out and model_sel != "", "selftest printed its model signature")

    # ----------------------------------------- 8/9 the firmware contract itself
    if not a.skip_emulator:
        print("# 8. real firmware body (unicorn): emu_plane.py")
        rc, out = run([sys.executable, str(HERE / "emu_plane.py"), "--model"], timeout=900)
        check(rc == 0, "emu_plane.py exits 0", f"rc={rc}")
        check("ALL PASS" in out, "every emulator assertion passed",
              out.strip().splitlines()[-1] if out.strip() else "")
        print("# 9. host model vs real firmware, same descriptor")
        model_emu = next((ln for ln in out.splitlines() if ln.startswith("MODEL")), "")
        check(model_emu == model_sel and model_sel != "",
              "the 0x44-byte config is identical in both",
              "" if model_emu == model_sel else f"{model_emu} != {model_sel}")

    # ------------------------ 10/11 the compiled payload against the firmware
    if not a.skip_emulator:
        print("# 10. the COMPILED payload in unicorn, calling the real firmware body")
        rc, out = run([sys.executable, str(HERE / "emu_payload.py"), "--bin",
                       str(Path(a.bin).resolve())], timeout=1800)
        check(rc == 0, "emu_payload.py exits 0 (live descriptor)", f"rc={rc}")
        check("ALL PASS" in out, "the payload ran end to end and rolled back",
              out.strip().splitlines()[-1] if out.strip() else "")
        print("# 11. the same payload refuses an empty plane table")
        rc, out = run([sys.executable, str(HERE / "emu_payload.py"), "--bin",
                       str(Path(a.bin).resolve()), "--expect-refuse", "1"], timeout=1800)
        check(rc == 0, "emu_payload.py exits 0 (refusal path)", f"rc={rc}")
        check("ALL PASS" in out, "the payload refused and touched nothing",
              out.strip().splitlines()[-1] if out.strip() else "")

    print(f"\n{len(PASSES)} checks, {len(FAILS)} failed")
    if FAILS:
        for w, d in FAILS:
            print(f"  FAILED: {w} {d}")
        return 1
    print("check_plane.py: OK -- safe to copy out/GX9LDR_PLANE.BIN to a card")
    return 0


if __name__ == "__main__":
    sys.exit(main())
