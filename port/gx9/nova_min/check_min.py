#!/usr/bin/env python3
"""check_min.py -- static red-line check for the NOVA-GX9 "min draw" payload (L1).

What it proves from the artefact alone (no camera needed):

  1. card ABI: "GXLD" magic, size word == file size, code at payload_base+8,
     entry symbol == base+8 (Thumb bit on the ELF entry point), <= 1 MiB.
  2. memory plan: _end <= memplan slot_end and < hole_end.
  3. no undefined symbols; no relocations were needed for a bare-metal load.
  4. the measured OSD0 / OSD1 addresses are in the image, exactly one framebuffer
     apart, and the compiled WRITE_MAP descriptors stay inside them.
  5. address policy: every 32-bit constant the code materialises (movw/movt/mov)
     or loads from a literal pool is either a resolved GX9 SDK entry (parsed from
     port/gx9/sdk/gx9.h), OSD0/OSD1, or inside our own payload slot.  Nothing in
     the GX80 v1.2 address space, nothing in the flash window.
  6. permanent red lines: the word 0x70 and the address 0x40000000 never appear.
  7. the same min.c compiled for the host passes out/min_selftest (write bounds,
     fail-closed refusal, fs-failure swallowing).

Usage (build_min.sh calls this):
    python check_min.py --elf out/min.elf --bin out/min.bin --disasm out/min.disasm.txt \
        --osd0 0x05C00000 [--dry-run] [--selftest out/min_selftest.exe]

Exit code 0 = every check passed.  Any FAIL is fatal: do not copy the BIN to a card.
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import subprocess
import sys
from pathlib import Path

# --- GX80 geometry, hard-coded here on purpose: the checker must not just repeat
# --- the header's own numbers.
OSD_W = 720
OSD_STRIDE = 5120
OSD_LINES = 720
OSD_FRAME = OSD_STRIDE * OSD_LINES           # 0x384000
BOX_ROWS = 48
BOX_ROW_BYTES = OSD_W * 4                    # 2880
BOX_BYTES = BOX_ROWS * BOX_ROW_BYTES         # 138240
BOX_SPAN = (BOX_ROWS - 1) * OSD_STRIDE + BOX_ROW_BYTES   # 243520

MAGIC = 0x444C5847                            # "GXLD" little-endian
GXLD = b"GXLD"
RED_WORD_70 = 0x70
RED_ADDR = 0x40000000
FLASH_LO, FLASH_HI = 0x40000000, 0x47100000   # USB flash-read window: never reference
DRY_RUN_OSD0 = 0x05C00000
GX80_OSD0 = 0x0564CD00

PASSES: list[tuple[str, str]] = []
FAILS: list[tuple[str, str]] = []


def check(ok: bool, what: str, detail: str = "") -> bool:
    (PASSES if ok else FAILS).append((what, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


# ---------------------------------------------------------------------------
# minimal ELF32 little-endian reader (no pyelftools on this box)
# ---------------------------------------------------------------------------
class Elf:
    def __init__(self, path: Path):
        self.b = path.read_bytes()
        if self.b[:4] != b"\x7fELF":
            raise ValueError("not an ELF file")
        if self.b[4] != 1 or self.b[5] != 1:
            raise ValueError("not ELF32 little-endian")
        self.machine = self.u16(18)
        self.entry = self.u32(24)
        shoff = self.u32(32)
        shentsize = self.u16(46)
        shnum = self.u16(48)
        shstrndx = self.u16(50)
        self.secs = []
        for i in range(shnum):
            off = shoff + i * shentsize
            self.secs.append({
                "name_off": self.u32(off),
                "type": self.u32(off + 4),
                "flags": self.u32(off + 8),
                "addr": self.u32(off + 12),
                "offset": self.u32(off + 16),
                "size": self.u32(off + 20),
                "link": self.u32(off + 24),
                "entsize": self.u32(off + 36),
            })
        self._name_strtab()
        self.symbols = self._symbols()

    def u16(self, o: int) -> int:
        return struct.unpack_from("<H", self.b, o)[0]

    def u32(self, o: int) -> int:
        return struct.unpack_from("<I", self.b, o)[0]

    def _name_strtab(self) -> None:
        # the section header string table index is at e_shstrndx (50)
        idx = self.u16(50)
        st = self.secs[idx]
        self.shstr = self.b[st["offset"]:st["offset"] + st["size"]]

    def sec_name(self, sec) -> str:
        n = sec["name_off"]
        end = self.shstr.find(b"\0", n)
        return self.shstr[n:end].decode("latin-1")

    def _symbols(self) -> dict:
        syms = {}
        for sec in self.secs:
            if sec["type"] != 2:            # SHT_SYMTAB
                continue
            strtab = self.secs[sec["link"]]
            strs = self.b[strtab["offset"]:strtab["offset"] + strtab["size"]]
            n = sec["size"] // 16
            for i in range(n):
                o = sec["offset"] + i * 16
                name_off = self.u32(o)
                value = self.u32(o + 4)
                size = self.u32(o + 8)
                info = self.b[o + 12]
                shndx = self.u16(o + 14)
                if name_off == 0:
                    continue
                end = strs.find(b"\0", name_off)
                name = strs[name_off:end].decode("latin-1")
                syms[name] = {"value": value, "size": size, "type": info & 0xF,
                              "bind": info >> 4, "shndx": shndx}
        return syms

    def vma_to_offset(self, vma: int):
        for sec in self.secs:
            if sec["type"] == 8 or not (sec["flags"] & 0x2):   # NOBITS / not ALLOC
                continue
            if sec["addr"] <= vma < sec["addr"] + sec["size"]:
                return sec["offset"] + (vma - sec["addr"])
        return None

    def read_u32(self, vma: int):
        off = self.vma_to_offset(vma)
        if off is None or off + 4 > len(self.b):
            return None
        return struct.unpack_from("<I", self.b, off)[0]

    def file_image_end_vma(self) -> int:
        end = 0
        for sec in self.secs:
            if sec["type"] == 8 or not (sec["flags"] & 0x2) or sec["size"] == 0:
                continue
            end = max(end, sec["addr"] + sec["size"])
        return end


RE_INSN = re.compile(r"^\s*([0-9a-fA-F]+):\s+((?:[0-9a-fA-F]{2,4}\s+)+)\s*(\S+)\s*(.*)$")


def candidates_from_disasm(text: str, elf: Elf) -> tuple[set, set, set]:
    """Return (immediates, literal-pool words, add-immediates) the code can use.

    clang folds e.g. fs_write into "fs_open + 0x1FC"; the add-immediates let the
    presence check accept that legal form without weakening the address policy.
    """
    imms, lits, addimms = set(), set(), set()
    regs: dict[str, dict] = {}
    for line in text.splitlines():
        m = RE_INSN.match(line)
        if not m:
            continue
        addr = int(m.group(1), 16)
        mnem = m.group(3).lower()
        ops = m.group(4)
        base = mnem.split(".")[0]

        if base in ("movw", "movt"):
            mm = re.match(r"\s*(r\d+)\s*,\s*#(0x[0-9a-fA-F]+)", ops)
            if not mm:
                continue
            r, v = mm.group(1), int(mm.group(2), 16)
            if base == "movw":
                regs[r] = {"lo": v}
            else:
                lo = regs.get(r, {}).get("lo")
                if lo is not None:
                    imms.add((v << 16) | lo)
                regs[r] = {}
        elif base in ("mov", "movs"):
            mm = re.match(r"\s*(r\d+)\s*,\s*#(0x[0-9a-fA-F]+)\s*$", ops)
            if mm:
                v = int(mm.group(2), 16)
                if v > 0xFFFF:
                    imms.add(v)
                regs[mm.group(1)] = {}
        elif base == "ldr":
            mm = re.search(r"\[pc,\s*#(-?0x[0-9a-fA-F]+)\]", ops)
            if mm:
                imm = int(mm.group(1), 16)
                target = ((addr + 4) & ~3) + imm
                w = elf.read_u32(target)
                if w is not None:
                    lits.add(w)
        elif base in ("add", "adds"):
            mm = re.search(r"#(0x[0-9a-fA-F]+)\s*$", ops)
            if mm:
                addimms.add(int(mm.group(1), 16))
    return imms, lits, addimms


def sdk_allow(path: Path) -> set:
    """Addresses the SDK header actually declares (comments stripped)."""
    text = path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    allow = set()
    for line in text.splitlines():
        vals = [int(x, 16) for x in re.findall(r"0x[0-9a-fA-F]+", line)]
        if not vals:
            continue
        if "FW(" in line:
            allow.update(v | 1 for v in vals)
        else:
            allow.update(vals)
    return allow


def gx80_blacklist(path: Path) -> set:
    """Every GX80 v1.2 address that appears in the address map (v12/v13 columns)."""
    out = set()
    if not path.exists():
        return out
    text = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not text:
        return out
    hdr = text[0].split("\t")
    try:
        i12, i13 = hdr.index("v12"), hdr.index("v13")
    except ValueError:
        return out
    for line in text[1:]:
        cols = line.split("\t")
        if len(cols) <= max(i12, i13):
            continue
        for i in (i12, i13):
            try:
                out.add(int(cols[i], 16))
            except ValueError:
                pass
    return out


def main() -> int:
    here = Path(__file__).resolve().parent
    root = here.parents[2]
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(here / "out/min.bin"))
    ap.add_argument("--elf", default=str(here / "out/min.elf"))
    ap.add_argument("--disasm", default=str(here / "out/min.disasm.txt"))
    ap.add_argument("--osd0", required=True, help="measured OSD0_BASE, e.g. 0x05C12345")
    ap.add_argument("--osd1", default=None)
    ap.add_argument("--dry-run", action="store_true", help="the OSD0 is the fake dry-run value")
    ap.add_argument("--selftest", default=str(here / "out/min_selftest.exe"))
    ap.add_argument("--require-selftest", action="store_true")
    ap.add_argument("--memplan", default=str(root / "out/gx9_memplan.json"))
    ap.add_argument("--sdk", default=str(root / "port/gx9/sdk/gx9.h"))
    ap.add_argument("--addrmap", default=str(root / "out/gx9_port/gx9_addrmap_final.tsv"))
    a = ap.parse_args()

    osd0 = int(a.osd0, 16)
    osd1 = int(a.osd1, 16) if a.osd1 else osd0 + OSD_FRAME
    binp, elfp = Path(a.bin), Path(a.elf)
    blob = binp.read_bytes()
    elf = Elf(elfp)

    memplan = json.loads(Path(a.memplan).read_text(encoding="utf-8"))
    base = int(memplan["layout"]["payload_base"], 16)
    slot_end = int(memplan["layout"]["slot_end"], 16)
    hole_end = int(memplan.get("chosen", {}).get("hole_end", "0x00C40000"), 16)

    print(f"min-draw payload: {binp} ({len(blob)} B), base {base:#x}, slot_end {slot_end:#x}")
    print(f"OSD0 {osd0:#x}, OSD1 {osd1:#x}, dry-run={a.dry_run}")

    # 1 card ABI ------------------------------------------------------------
    check(len(blob) > 0, "binary is non-empty")
    check(len(blob) <= 0x100000, "binary <= 1 MiB loader limit", f"{len(blob)} B")
    check(blob[:4] == GXLD, "GXLD magic at offset 0", blob[:4].hex())
    hdr_size = struct.unpack_from("<I", blob, 4)[0]
    check(hdr_size == len(blob), "header size word == file size", f"header {hdr_size}, file {len(blob)}")
    check(blob[8:12] not in (b"\x00\x00\x00\x00", b"\xff\xff\xff\xff"),
          "code at +8 is real code", blob[8:12].hex())
    raw_end = elf.file_image_end_vma()
    image_size = raw_end - base
    gap = len(blob) - image_size
    check(raw_end > base and 0 <= gap <= 3 and len(blob) % 4 == 0
          and ((image_size + 3) & ~3) == len(blob),
          "file is the image end padded to 4 bytes", f"image {image_size:#x}, gap {gap}")
    check(gap == 0 or blob[len(blob) - gap:].count(0) == gap,
          "header padding bytes are zero", "")

    # 2 ELF / memory plan ---------------------------------------------------
    check(elf.machine == 40, "ELF machine is ARM", str(elf.machine))
    check(elf.entry == base + 9, "ELF entry == payload_base + 9 (Thumb)", f"{elf.entry:#x}")
    e = elf.symbols.get("entry")
    check(e is not None, "symbol entry present")
    if e:
        check((e["value"] & ~1) == base + 8, "entry body at payload_base + 8", f"{e['value']:#x}")
        check(bool(e["value"] & 1), "entry symbol carries the Thumb bit", f"{e['value']:#x}")
        check(e["type"] == 2, "entry is a FUNC symbol", str(e["type"]))
        sec = elf.secs[e["shndx"]] if e["shndx"] < len(elf.secs) else None
        check(sec is not None and elf.sec_name(sec).startswith(".text"),
              "entry lives in .text", elf.sec_name(sec) if sec else "?")
    end = elf.symbols.get("_end")
    check(end is not None, "_end symbol present")
    if end:
        check(end["value"] <= slot_end, "_end <= memplan slot_end", f"{end['value']:#x}")
        check(end["value"] < hole_end, "_end < hole end", f"{end['value']:#x}")
    undef = [n for n, s in elf.symbols.items() if s["shndx"] == 0 and s["value"] == 0]
    check(not undef, "no undefined symbols", ",".join(undef[:4]))
    check(not any(sec["type"] in (4, 9) for sec in elf.secs),
          "no relocation sections (the loader applies none)", "")

    # 3 OSD addresses + compiled write map ---------------------------------
    def has_word(v: int) -> bool:
        pat = struct.pack("<I", v)
        return any(blob[i:i + 4] == pat for i in range(0, len(blob) - 3, 4))

    check((osd0 & 3) == 0, "OSD0 is word aligned", f"{osd0:#x}")
    check(0x04000000 <= osd0 < RED_ADDR, "OSD0 is in the GX9 RAM window", f"{osd0:#x}")
    check(osd1 == osd0 + OSD_FRAME, "OSD1 == OSD0 + 0x384000", f"{osd1:#x}")
    check(osd1 + OSD_FRAME <= RED_ADDR, "the two buffers stay below 0x40000000", "")
    check(has_word(osd0), "OSD0 present as a raw word (write map in .rodata)", f"{osd0:#x}")
    check(has_word(osd1), "OSD1 present as a raw word", f"{osd1:#x}")
    if a.dry_run:
        check(osd0 == DRY_RUN_OSD0, "dry-run uses the documented fake OSD0", f"{osd0:#x}")
        print("  NOTE: dry-run artefact -- never copy this BIN to a card")
    else:
        check(osd0 != DRY_RUN_OSD0, "real build does not use the dry-run fake", f"{osd0:#x}")
        check(osd0 != GX80_OSD0, "real build does not reuse the GX80 OSD0", f"{osd0:#x}")
    for label, b in (("OSD0", osd0), ("OSD1", osd1)):
        desc = struct.pack("<III", b, BOX_SPAN, BOX_BYTES)
        check(desc in blob, f"{label} write descriptor {{base, span, bytes}} in image",
              f"{b:#x}+{BOX_SPAN} ({BOX_BYTES} B stored)")
        check(BOX_SPAN <= OSD_FRAME, f"{label} span fits one framebuffer", f"{BOX_SPAN} <= {OSD_FRAME}")

    # 4 address policy ------------------------------------------------------
    allow = sdk_allow(Path(a.sdk)) | {osd0, osd1, MAGIC}
    gx80 = gx80_blacklist(Path(a.addrmap))
    disasm_path = Path(a.disasm)
    imms, lits, addimms = (set(), set(), set())
    if disasm_path.exists():
        imms, lits, addimms = candidates_from_disasm(
            disasm_path.read_text(encoding="utf-8", errors="replace"), elf)
        print(f"  address policy: {len(imms)} materialised immediates, {len(lits)} literal-pool words, "
              f"{len(addimms)} add immediates, {len(allow)} whitelisted SDK/own addresses")
        check(True, "disassembly parsed", "")
    else:
        check(False, "disassembly present (needed for the address policy)", str(disasm_path))

    need = {0x04209A2D, 0x04209C29, 0x04209BDD, 0x041B2F35, 0x0432688C}

    def present(v: int) -> bool:
        if v in imms or v in lits:
            return True
        # clang may fold fs_write/fs_close into fs_open+0x1FC/+0x1B0
        return any(0 < v - b <= 0x400 and (v - b) in addimms for b in imms)

    missing = [v for v in sorted(need) if not present(v)]
    check(not missing, "all five resolved SDK entries are present",
          ",".join(hex(v) for v in missing) if missing else "fs_open/write/close, dly_tsk, dcache_clean")

    bad_gx9, bad_gx80, bad_red = [], [], []
    for v in sorted(imms | lits):
        if v in allow:
            continue
        if base <= v < hole_end:                       # our own payload slot
            continue
        if v == RED_WORD_70:
            bad_red.append(("opcode 0x70", v))
            continue
        if v in (RED_ADDR, RED_ADDR + 1):
            bad_red.append(("address 0x40000000", v))
            continue
        if FLASH_LO <= v < FLASH_HI and v != MAGIC:
            bad_red.append(("flash window", v))
            continue
        if 0x04000000 <= v < 0x08000000:
            bad_gx9.append(v)
        elif 0x00010000 <= v < 0x04000000 and (v in gx80 or (v & ~1) in gx80):
            bad_gx80.append(v)
    check(not bad_gx9, "every GX9-window value is a resolved SDK entry / OSD address",
          ",".join(hex(v) for v in bad_gx9[:6]))
    check(not bad_gx80, "no GX80 v1.2 address in code or literal pools",
          ",".join(hex(v) for v in bad_gx80[:6]))
    check(not bad_red, "no flash-window / 0x40000000 / 0x70 constant",
          ",".join(f"{w} {hex(v)}" for w, v in bad_red[:4]))

    # exact red-line words anywhere in the image (reports/diff-dump.md)
    check(struct.pack("<I", RED_ADDR) not in blob, "image contains no 0x40000000 word", "")
    check(struct.pack("<I", RED_WORD_70) not in blob, "image contains no 0x00000070 word", "")

    # even a stale GX80 address sitting in a const table (never loaded by the code
    # path the disassembly shows) must be caught: scan aligned raw words against
    # the exact GX80 address map, which is a finite, specific value set.
    raw_hits = set()
    for off in range(8, len(blob) - 3, 4):
        v = struct.unpack_from("<I", blob, off)[0]
        if v in allow or base <= v < hole_end:
            continue
        if v in gx80 or (v & ~1) in gx80:
            raw_hits.add(v)
    check(not raw_hits, "no GX80 v1.2 address as any raw word in the image",
          ",".join(hex(v) for v in sorted(raw_hits)[:6]))

    # 5 host logic test -----------------------------------------------------
    st = Path(a.selftest)
    if st.exists():
        try:
            r = subprocess.run([str(st)], capture_output=True, text=True, timeout=120)
            out = (r.stdout or "") + (r.stderr or "")
            check(r.returncode == 0 and "SELFTEST PASS" in out,
                  "host selftest passes (write bounds + fail-closed + fs failure)",
                  f"exit {r.returncode}")
            for line in out.splitlines():
                if "checks," in line:
                    print(f"        {line.strip()}")
        except Exception as exc:  # noqa: BLE001 - report, never crash
            check(False, "host selftest ran", str(exc))
    else:
        msg = f"{st} not built"
        if a.require_selftest:
            check(False, "host selftest present", msg)
        else:
            print(f"  [SKIP] host selftest not present  ({msg})")

    print(f"\n  {len(PASSES)} passed, {len(FAILS)} failed")
    if FAILS:
        print("  CHECK FAILED -- do not copy the BIN to the card")
        return 1
    print("  CHECK PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
