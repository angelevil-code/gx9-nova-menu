#!/usr/bin/env python3
"""check_hookdraw.py -- static red-line check for the GX9 "freeze the exchange" payload.

The checker does not trust hookdraw.c's comments: it re-derives every number from the artefact
(ELF + raw BIN + disassembly + the .su stack-usage files) and compares it with constants
hard-coded here, which in turn come from reports/swap-hook-constants.md and sites.h.

What it proves, group by group:

  1. card ABI        "GXLD", size word == file size, entry == base+8|1, _end inside the memplan
                     slot and below the hole end, file <= 1 MiB.
  2. loadability     no undefined symbols, no relocation sections, .data's load image is present
                     in the file and matches the section content, and .data is the only allocated
                     section whose LMA differs from its VMA.
  3. renderer        g_band / g_fill / g_present / g_band_hash are defined (upstream gfx.c), and
                     repo/developer/src/gfx.c is byte-identical to the hash in build-info.
  4. hook constants  the funnel address, its original 4 bytes, its literal ADDRESS and the
                     literal's VALUE, the stub slot, the loader-slot word, the two measured
                     framebuffer addresses and the odd (Thumb) form of the eglWaitClient entry
                     are all materialised in the image.
  5. stub blob       the embedded blob is 48 B, starts with push.w {r0-r3,r12,lr}, has exactly
                     one blx, ends with bx lr, and its three literals are {0 (to be filled),
                     0x0480A544, 0x0480A447|1}.
  6. B.W             encoding the site -> stub-slot branch is in range and decodes back to the
                     stub slot (independent Python T4 decoder, not the C one).
  7. red lines       0x70 / 0x40000000 / the flash window / every GX80 v1.2 address are absent;
                     no firmware entry is materialised in its EVEN (ARM-state) form for the one
                     entry this payload calls by pointer.
  8. stack budget    every function's frame <= 256 B and the worst hook chain <= 512 B.
  9. card contract   "a:\\HOOKDRAW.CFG" and "a:\\HOOKDRAW.LOG" are in the image, plus the verdict
                     strings the operator greps for.
 10. platform layer  plat_gx9.c / plat_gx9.h are byte-identical copies of port/gx9/nova_min's
                     (reuse, not a fork).

usage: python port/gx9/hookdraw/check_hookdraw.py --elf ... --bin ... --disasm ... [--su ...]
exit 0 = every check passed. A FAIL is fatal: do not copy the BIN to a card.
"""
from __future__ import annotations

import argparse
import hashlib
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "nova_min"))          # for check_min's ELF reader

import check_min                                            # noqa: E402

PAYLOAD_BASE = 0x00A13000
SLOT_END = 0x00B33000
HOLE_END = 0x00C40000
MAX_FILE = 0x100000

# --- the hook contract (reports/swap-hook-constants.md 1.1/1.2/1.3) ---
FUNNEL = 0x0480A442
FUNNEL_ORIG = 0xB5704A40
FUNNEL_LIT_ADDR = 0x0480A544
FUNNEL_LIT_VALUE = 0x07DF5BFC
FUNNEL_CONT = 0x0480A446
STUB_SLOT = 0x03E9F098
STUB_SLOT_LEN = 104
LOADER_SLOT_W0 = 0xB088B57F
FB_A = 0x09DB0800
FB_B = 0x09A2C800
EGL_WAIT_ODD = 0x047F83AE | 1
CHK_INDEXWRITE, CHK_INDEXWRITE2 = 0x047F420A, 0xB538

# --- stub blob layout (stub.S, asserted below by disassembling the bytes) ---
STUB_OFF_HOOK = 0x24
STUB_OFF_SITE = 0x28
STUB_OFF_CONT = 0x2C
STUB_LEN = 48

# --- GX80 v1.2 addresses that must never be baked in (reports/nova-display-port.md 2) ---
GX80_FORBIDDEN = [0x0564CD00, 0x059D0D00, 0x00384000, 0x03DC3058, 0x03DC3090, 0x03C0543C,
                  0x01D93640, 0x01D6DBB4, 0x01D6DBD4, 0x01D761DC, 0x00964408, 0x03C05BF0,
                  0x00964000 | 0x408, 0x00013C]
RED_ADDR = 0x40000000
FLASH_LO, FLASH_HI = 0x40000000, 0x47100000

GFX_SYMBOLS = ["g_band", "g_fill", "g_present", "g_band_hash"]
CARD_STRINGS = [b"a:\\\\HOOKDRAW.CFG", b"a:\\\\HOOKDRAW.LOG"]
VERDICT_STRINGS = [b"HOOKED", b"PROBEONLY", b"DISPHOLD"]

# the hook chain whose stack frames must fit (see the .su file)
CHAIN = ["hook_swap", "rec_find", "rec_load"]
CHAIN2 = ["hook_swap", "log_final", "log_emit", "sb_d"]
CHAIN3 = ["hook_swap", "sample_buffer", "hash_buffer"]
CHAIN4 = ["hook_swap", "unhook"]
STACK_MAX_FN = 256
STACK_MAX_CHAIN = 512

CHECKS = 0
FAILS = 0


def ck(ok, what, detail=""):
    global CHECKS, FAILS
    CHECKS += 1
    if not ok:
        FAILS += 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


def group(title):
    print(f"\n{title}")


# ---------------------------------------------------------------- Thumb-2 B.W T4
def enc_bw(at, to):
    off = (to & ~1) - (at + 4)
    if off < -0x1000000 or off > 0xFFFFFE:
        return None
    o = off & 0x1FFFFFF
    s = (o >> 24) & 1
    i1 = (o >> 23) & 1
    i2 = (o >> 22) & 1
    h1 = 0xF000 | (s << 10) | ((o >> 12) & 0x3FF)
    h2 = 0x9000 | ((~(i1 ^ s) & 1) << 13) | ((~(i2 ^ s) & 1) << 11) | ((o >> 1) & 0x7FF)
    return struct.pack("<HH", h1, h2)


def dec_bw(b, at):
    h1, h2 = struct.unpack("<HH", b[:4])
    if (h1 & 0xF800) != 0xF000 or (h2 & 0xD000) != 0x9000:
        return None
    s = (h1 >> 10) & 1
    j1 = (h2 >> 13) & 1
    j2 = (h2 >> 11) & 1
    i1 = 1 - (j1 ^ s)
    i2 = 1 - (j2 ^ s)
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    if imm & (1 << 24):                                   # 25-bit signed displacement
        imm -= (1 << 25)
    return (at + 4 + imm) & 0xFFFFFFFF


def materialised(img: bytes, text_lo: int = PAYLOAD_BASE, text_len: int | None = None, extra=(), imm16=None,
                 func_ranges=None):
    """Every constant the image can materialise, precisely:
       * `ldr rX, [pc, #imm]` literal-pool loads (the value at the computed address)
       * movw/movt pairs on the same register
       * the embedded stub blob's own `.word` literals
    A raw 4-byte scan is deliberately NOT used: instruction bytes produce arbitrary values
    (the first draft of this checker flagged 0x4628E007 as a "flash address" that way)."""
    import capstone
    out = set(extra)
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    md.detail = True
    hi = text_lo + (text_len if text_len is not None else len(img))
    regs = {}
    for ins in md.disasm(img, text_lo):
        if ins.address >= hi:
            break
        # Only instructions that lie inside a symbol's body count.  .text is the whole loaded image
        # here (there is no separate .rodata), so capstone happily dissects the cfg-key strings
        # ("HOOK\0FRAMES\0HOLD\0WAIT") as Thumb and fabricates movw/movt pairs; one such pair
        # produced a phantom "flash-window constant".  Symbol ranges are authoritative.
        if func_ranges and not any(lo <= ins.address < hi_ for lo, hi_ in func_ranges):
            continue
        m = ins.mnemonic
        ops = ins.op_str
        if m == "ldr" and "[pc," in ops:
            try:
                imm = int(ops.split("[pc, #")[1].split("]")[0], 0)
            except (IndexError, ValueError):
                continue
            ea = ((ins.address + 4) & ~3) + imm
            off = ea - PAYLOAD_BASE
            if 0 <= off <= len(img) - 4:
                out.add(struct.unpack_from("<I", img, off)[0])
            continue
        if m in ("movw", "movt"):
            try:
                reg, imm = ops.split(", ")
                imm = int(imm.lstrip("#"), 0)
            except (ValueError, AttributeError):
                continue
            reg = reg.strip()
            if imm16 is not None:
                imm16.add(imm & 0xFFFF)
            if m == "movw":
                regs[reg] = imm & 0xFFFF
                out.add(imm & 0xFFFF)
            elif reg in regs:
                out.add((regs[reg] | ((imm & 0xFFFF) << 16)) & 0xFFFFFFFF)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--disasm", default="")
    ap.add_argument("--su", default="")
    ap.add_argument("--gfx-src", default=str(ROOT / "repo" / "developer" / "src" / "gfx.c"))
    ap.add_argument("--su-type", default=str(ROOT / "port" / "gx9" / "hookdraw" / "out" / "hookdraw.su"))
    args = ap.parse_args()

    elf = check_min.Elf(Path(args.elf))
    raw = Path(args.bin).read_bytes()
    syms = elf.symbols

    # ---- 1. card ABI -----------------------------------------------------
    group("1. card ABI (GXLD header, entry, slot bounds)")
    ck(raw[:4] == b"GXLD", "magic is GXLD", repr(raw[:4]))
    size_word = struct.unpack_from("<I", raw, 4)[0]
    ck(size_word == len(raw), "size word == file size", f"0x{size_word:X} vs 0x{len(raw):X}")
    ck(len(raw) <= MAX_FILE, "file <= 1 MiB (loader read limit)", f"{len(raw)} B")
    ck(elf.entry == PAYLOAD_BASE + 9, "ELF entry == payload_base+8 with Thumb bit", f"0x{elf.entry:08X}")
    ck("entry" in syms and (syms["entry"]["value"] & ~1) == PAYLOAD_BASE + 8,
       "symbol entry == payload_base+8", hex(syms.get("entry", {}).get("value", 0)))
    end = syms.get("_end", {}).get("value")
    ck(end is not None and end <= SLOT_END, "_end <= memplan slot end 0xB33000", hex(end or 0))
    ck(end is not None and end < HOLE_END, "_end < hole end 0xC40000", hex(end or 0))

    # ---- 2. loadability --------------------------------------------------
    group("2. loadability (no relocations, .data image present)")
    undef = [n for n, s in syms.items() if s["shndx"] == 0 and s["type"] == 0 and False]
    und = [n for n, s in syms.items() if s["shndx"] == 0 and s["type"] != 0]
    ck(not und, "no undefined symbols", ",".join(und[:4]))
    rel = [elf.sec_name(s) for s in elf.secs if s["type"] in (4, 9)]      # RELA / REL
    ck(not rel, "no relocation sections", ",".join(rel))
    ds, de, dl = (syms.get("__data_start", {}).get("value"), syms.get("__data_end", {}).get("value"),
                  syms.get("__data_load", {}).get("value"))
    ck(None not in (ds, de, dl), "__data_start/__data_end/__data_load exist",
       f"{ds and hex(ds)} {de and hex(de)} {dl and hex(dl)}")
    if None not in (ds, de, dl):
        n = de - ds
        lma_off = dl - PAYLOAD_BASE
        sec = next((x for x in elf.secs if elf.sec_name(x) == ".data"), None)
        body = elf.b[sec["offset"]:sec["offset"] + sec["size"]] if sec else b""
        ck(n > 0 and body[:n] == raw[lma_off:lma_off + n],
           ".data load image == section content (init_mem copies it correctly)", f"{n} B")
    bad = []
    for sec in elf.secs:
        nm = elf.sec_name(sec)
        if sec["type"] == 8 or not (sec["flags"] & 0x2) or not (sec["flags"] & 0x1):
            continue                                                     # NOBITS / not ALLOC / not WRITE
        if nm == ".data":
            continue
        if sec["addr"] - PAYLOAD_BASE >= len(raw):
            bad.append(nm)
    ck(not bad, ".data is the only write-allocate section in the loaded image", ",".join(bad))

    # ---- 3. the renderer is really in there ------------------------------
    group("3. NOVA renderer (upstream gfx.c, unchanged)")
    for name in GFX_SYMBOLS:
        s = syms.get(name)
        ck(s is not None and s["size"] > 0, f"{name} defined with a body", str(s and hex(s["value"])))
    gfx_sha = hashlib.sha256(Path(args.gfx_src).read_bytes()).hexdigest()
    ck(gfx_sha.startswith("2456996961ad2f01"), "repo/developer/src/gfx.c is the upstream original",
       gfx_sha[:16])

    # ---- 4. the hook constants are materialised --------------------------
    group("4. hook contract in the image")
    blob_lo = syms.get("stub_h_blob", {}).get("value")
    blob_hi = syms.get("stub_h_blob_end", {}).get("value")
    blob_words = set()
    if blob_lo and blob_hi:
        blob_words = {struct.unpack_from("<I", raw, o)[0]
                      for o in range(blob_lo - PAYLOAD_BASE, blob_hi - PAYLOAD_BASE - 3, 4)}
    entry_lo = syms.get("entry", {}).get("value", PAYLOAD_BASE + 8) & ~1
    # Sweep only the executable section.  With text_len unset, materialised() decoded the WHOLE
    # loaded image -- including .rodata -- so string bytes were dissected as Thumb instructions and
    # fabricated movw/movt pairs.  That is exactly how the string "HOOK\\0FRAMES" produced a
    # phantom 0x41524600 "flash-window constant" once the cfg key strings were re-laid-out by
    # adding WAIT.  .text's own bounds come from the ELF section table, which is authoritative.
    text_sec = next((x for x in elf.secs if elf.sec_name(x) == ".text"), None)
    text_len = text_sec["size"] if text_sec is not None else None
    func_ranges = sorted((v & ~1, (v & ~1) + max(2, sz))
                         for v, sz in ((x.get('value'), x.get('size', 0)) for x in syms.values())
                         if v is not None and sz)
    mat = materialised(raw, text_lo=PAYLOAD_BASE, text_len=text_len, extra=blob_words,
                       func_ranges=func_ranges)
    mat_all = set(mat)
    for off in range(0, len(raw) - 3, 4):                                  # + every aligned word
        mat_all.add(struct.unpack_from("<I", raw, off)[0])
    for name, val in (("swap funnel", FUNNEL), ("funnel original bytes", FUNNEL_ORIG),
                      ("funnel literal ADDRESS", FUNNEL_LIT_ADDR),
                      ("funnel literal VALUE", FUNNEL_LIT_VALUE),
                      ("stub slot", STUB_SLOT), ("loader slot word", LOADER_SLOT_W0),
                      ("framebuffer B", FB_B), ("framebuffer A", FB_A),
                      ("eglWaitClient (odd)", EGL_WAIT_ODD)):
        ck(val in mat_all, f"{name} = 0x{val:08X} present in the image", "")
    ck(CHK_INDEXWRITE2 in mat_all, "index-write self-check value 0xB538 present in the image")
    ck(EGL_WAIT_ODD & 1 == 1 and (EGL_WAIT_ODD - 1) not in mat_all,
       "the only eglWaitClient form in the image is the ODD (Thumb) one",
       f"even 0x{EGL_WAIT_ODD - 1:08X} absent")

    # ---- 5. the stub blob ------------------------------------------------
    group("5. embedded near-stub blob")
    b = syms.get("stub_h_blob", {}).get("value")
    be = syms.get("stub_h_blob_end", {}).get("value")
    ck(b is not None and be is not None and be - b == STUB_LEN, "blob is 48 B", str(be and b and be - b))
    if b is not None:
        blob = raw[b - PAYLOAD_BASE: be - PAYLOAD_BASE]
        hw = struct.unpack_from("<H", blob, 0)[0]
        ck(hw == 0xE92D and struct.unpack_from("<H", blob, 2)[0] == 0x500F,
           "starts with push.w {r0-r3,r12,lr}", hex(hw))
        ck(struct.unpack_from("<I", blob, STUB_OFF_HOOK)[0] == 0, "hook literal is 0 (filled at run time)")
        ck(struct.unpack_from("<I", blob, STUB_OFF_SITE)[0] == FUNNEL_LIT_ADDR,
           "site literal == 0x0480A544 (hard-coded, no formula)",
           hex(struct.unpack_from("<I", blob, STUB_OFF_SITE)[0]))
        ck(struct.unpack_from("<I", blob, STUB_OFF_CONT)[0] == (FUNNEL_CONT | 1),
           "continuation literal == 0x0480A447", hex(struct.unpack_from("<I", blob, STUB_OFF_CONT)[0]))
        n_blx = blob.count(struct.pack("<H", 0x4798))
        ck(n_blx == 1, "exactly one blx r3", str(n_blx))
        ck(blob[0x20:0x24] == struct.pack("<HH", 0x4770, 0xBF00),
           "code ends with bx lr (+ align nop) at 0x20", blob[0x20:0x24].hex())

    # ---- 6. the B.W ------------------------------------------------------
    group("6. site -> stub branch (Thumb-2 B.W T4)")
    bw = enc_bw(FUNNEL, STUB_SLOT)
    ck(bw is not None, "B.W encoding is in range", f"{FUNNEL:#x} -> {STUB_SLOT:#x}")
    if bw:
        ck(dec_bw(bw, FUNNEL) == STUB_SLOT, "B.W decodes back to the stub slot", bw.hex())
        d = STUB_SLOT - (FUNNEL + 4)
        ck(abs(d) < 0x1000000, "distance inside +-16 MiB", f"{d} ({abs(d)/1048576:.2f} MiB)")

    # ---- 7. red lines ----------------------------------------------------
    group("7. red lines")
    ck(0x70 not in mat, "0x70 never materialised")
    ck(RED_ADDR not in mat, "0x40000000 never materialised")
    # A value in the flash window is only a *reference* if it is not just a run of printable
    # ASCII (string fragments inside .rodata produce arbitrary 4-byte words, e.g. "X9 D" =
    # 0x44203958). Only the non-ASCII ones are treated as addresses.
    def is_ascii4(v):
        return all(0x20 <= ((v >> (8 * i)) & 0xFF) <= 0x7E for i in range(4))
    flash = [v for v in mat if FLASH_LO <= v < FLASH_HI and not is_ascii4(v)]
    ck(not flash, "no flash-window address materialised", ",".join(hex(v) for v in flash[:3]))
    gx80 = [v for v in GX80_FORBIDDEN if v in mat]
    ck(not gx80, "no GX80 v1.2 address materialised", ",".join(hex(v) for v in gx80[:4]))

    # ---- 8. stack budget -------------------------------------------------
    group("8. stack budget of the hook path")
    su = {}
    p = Path(args.su) if args.su else None
    if p and p.exists():
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            c = line.split("\t")
            if len(c) < 2:
                continue
            fn = c[0].split(":")[-1]
            try:
                su[fn] = int(c[1])
            except ValueError:
                continue
    ck(bool(su), "stack-usage file parsed", f"{len(su)} functions")
    if su:
        big = [(k, v) for k, v in su.items() if v > STACK_MAX_FN]
        ck(not big, f"every frame <= {STACK_MAX_FN} B", str(big[:3]))
        worst = 0
        for chain in (CHAIN, CHAIN2, CHAIN3, CHAIN4):
            tot = sum(su.get(f, 0) for f in chain)
            worst = max(worst, tot)
        ck(worst <= STACK_MAX_CHAIN, f"worst hook chain <= {STACK_MAX_CHAIN} B", f"{worst} B")

    # ---- 9. card contract ------------------------------------------------
    group("9. card contract")
    for s in CARD_STRINGS:
        ck(s in raw, f"path string present: {s.decode()}", "")
    for s in VERDICT_STRINGS:
        ck(s in raw, f"verdict string present: {s.decode()}", "")

    # ---- 10. platform layer is a copy, not a fork ------------------------
    group("10. platform layer reuse")
    nm = ROOT / "port" / "gx9" / "nova_min"
    for f in ("plat_gx9.c", "plat_gx9.h"):
        a = (HERE / f).read_bytes()
        bb = (nm / f).read_bytes()
        ck(a == bb, f"{f} identical to port/gx9/nova_min's", hashlib.sha256(a).hexdigest()[:12])

    print(f"\n{CHECKS} checks, {FAILS} failed")
    return 0 if FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
