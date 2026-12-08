#!/usr/bin/env python3
"""check_probe.py -- verify the GX9 probe payload artefact.

Asserts, from the actual files on disk:
  * GXLD header magic and the header size word == file size
  * entry symbol nova_entry is at payload_base + 8, Thumb bit set on the ELF symbol
  * _end < hole end (0xC40000) and <= slot_end
  * .data initialiser is inside the file image at its LMA (the upstream .data trick)
  * the two GX9 entry addresses are present as raw words (literal pool / const table)
  * the probe string is present, and no symbol is undefined
  * gx9_probe.h has no #error and exactly the expected number of entries
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

FAILS = []
PASSES = []


def check(ok: bool, what: str, detail: str = "") -> None:
    (PASSES if ok else FAILS).append((what, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))


def read_symbols(readelf_text: str) -> dict:
    syms = {}
    for line in readelf_text.splitlines():
        m = re.match(r"\s*\d+:\s+([0-9a-fA-F]+)\s+\d+\s+\w+\s+\w+\s+\w+\s+\d+\s+(\S+)", line)
        if m:
            syms[m.group(2)] = int(m.group(1), 16)
    return syms


def main() -> int:
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(here / "out/probe_payload.bin"))
    ap.add_argument("--elf", default=str(here / "out/probe_payload.elf"))
    ap.add_argument("--readelf", default=str(here / "out/probe.readelf.txt"))
    ap.add_argument("--nm", default=str(here / "out/probe.nm.txt"))
    ap.add_argument("--memplan", default=str(here.parent.parent.parent / "out/gx9_memplan.json"))
    ap.add_argument("--probe-header", default=str(here.parent / "sdk/gx9_probe.h"))
    ap.add_argument("--nohdr-readelf", default=str(here / "out/probe_nohdr.readelf.txt"))
    ap.add_argument("--nohdr-nm", default=str(here / "out/probe_nohdr.nm.txt"))
    a = ap.parse_args()

    memplan = json.loads(Path(a.memplan).read_text(encoding="utf-8"))
    layout = memplan["layout"]
    base = int(layout["payload_base"], 16)
    slot_end = int(layout["slot_end"], 16)
    hole_end = int(memplan.get("chosen", {}).get("hole_end", "0x00C40000"), 16)

    blob = Path(a.bin).read_bytes()
    readelf = Path(a.readelf).read_text(encoding="utf-8", errors="replace")
    nm = Path(a.nm).read_text(encoding="utf-8", errors="replace")
    syms = read_symbols(readelf)
    nm_syms = {}
    for line in nm.splitlines():
        parts = line.split()
        if len(parts) == 3:
            try:
                nm_syms[parts[2]] = int(parts[0], 16)
            except ValueError:
                pass

    size = len(blob)
    print(f"probe payload: {a.bin} ({size} B), base {base:#x}, slot_end {slot_end:#x}, hole_end {hole_end:#x}")

    check(size > 0, "binary is non-empty")
    check(size <= 0x100000, "binary <= 1 MiB loader limit", f"{size} B")
    check(blob[:4] == b"GXLD", "GXLD header magic at offset 0", blob[:4].hex())
    hdr_size = int.from_bytes(blob[4:8], "little")
    check(hdr_size == size, "header size word == file size", f"header {hdr_size}, file {size}")

    entry = syms.get("nova_entry")
    check(entry is not None, "nova_entry symbol present")
    if entry is not None:
        check(entry == base + 9, "nova_entry st_value == payload_base + 9 (Thumb)", f"{entry:#x}")
        check((entry & 1) == 1, "nova_entry Thumb bit set")
    check(nm_syms.get("nova_entry") == base + 8, "entry body starts at payload_base + 8", f"{nm_syms.get('nova_entry', 0):#x}")

    end = nm_syms.get("_end") or syms.get("_end")
    check(end is not None, "_end symbol present")
    if end is not None:
        check(end < hole_end, "_end < 0xC40000 (does not cross the hole)", f"{end:#x}")
        check(end <= slot_end, "_end <= slot_end (journal/stub/scratch preserved)", f"{end:#x}")

    data_load = nm_syms.get("__data_load")
    data_start = nm_syms.get("__data_start")
    data_end = nm_syms.get("__data_end")
    check(all(v is not None for v in (data_load, data_start, data_end)), ".data symbols present")
    if all(v is not None for v in (data_load, data_start, data_end)):
        check(data_load < data_start and data_start <= data_end, ".data LMA is inside the file image, VMA after it",
              f"LMA {data_load:#x} VMA {data_start:#x}..{data_end:#x}")
        off = data_load - base
        seed = int.from_bytes(blob[off:off + 4], "little") if off + 4 <= size else 0
        check(seed == 0x12345678, ".data initialiser is at its LMA inside the image", f"[{off:#x}] = {seed:#x}")

    check(b"\xe9\x9c\x07\x04" in blob, "GX9 sys_ticks address 0x04079CE9 present as a raw word")
    check(b"\x35\x2f\x1b\x04" in blob, "GX9 dly_tsk  address 0x041B2F35 present as a raw word")
    check(b"NOVA-GX9 payload probe" in blob, "probe tag string present (.rodata in the image)")

    undef = [ln for ln in nm.splitlines() if " U " in f" {ln} "]
    check(not undef, "no undefined symbols", ",".join(undef[:4]))

    # the second linker script (nova_gx9.ld, no header) must link the same object too
    nohdr_readelf = Path(a.nohdr_readelf)
    nohdr_nm = Path(a.nohdr_nm)
    check(nohdr_readelf.exists() and nohdr_nm.exists(), "nova_gx9.ld variant linked (no-header script)")
    if nohdr_readelf.exists() and nohdr_nm.exists():
        nsyms = read_symbols(nohdr_readelf.read_text(encoding="utf-8", errors="replace"))
        nentry = nsyms.get("nova_entry")
        check(nentry == base + 1, "no-header: nova_entry at payload_base + 1 (Thumb)", f"{nentry:#x}" if nentry else "missing")
        nnms = {}
        for line in nohdr_nm.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) == 3:
                try:
                    nnms[parts[2]] = int(parts[0], 16)
                except ValueError:
                    pass
        nend = nnms.get("_end")
        check(nend is not None and nend < hole_end, "no-header: _end < hole end", f"{nend:#x}" if nend else "missing")

    hdr = Path(a.probe_header).read_text(encoding="utf-8")
    check("#error" not in hdr, "gx9_probe.h contains no #error (resolved subset only)")
    fwx = len(re.findall(r"^GX9_(?:FWX|RAW)\(", hdr, re.M))
    check(fwx == 24, "gx9_probe.h declares all 24 resolved entries", f"{fwx}")

    print(f"\n  {len(PASSES)} passed, {len(FAILS)} failed")
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
