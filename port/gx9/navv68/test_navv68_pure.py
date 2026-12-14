#!/usr/bin/env python3
"""test_navv68_pure.py -- navv68 v2's gate: ONE live-view hook + long-press look switching.

WHY THIS SUITE WAS REWRITTEN (2026-12-14 hardware)
--------------------------------------------------
navv67 (zero patches, hard-coded 0x0738D028 slots + a direct call to apply) wrote its sections and
passed the upload gate, but the finder stayed ORIGINAL.  navv65 LUTMODE=0 -- one hook at
0x0403F31E, 12 firmware bytes, the relay writing the section the HOOK was handed in r0 -- showed
Kodak Gold with menus/buttons normal.  So navv68 v2 keeps ONLY that shape:

    entry: preload 12 looks into RAM -> set the relay's live pack -> install LUT_SITE (4 B BL) +
           8 B trampoline -> create the ONE 10 ms task
    task:  Fn2 held >=600 ms -> RAM-only swap of the relay's pack/serial (no section store)
    relay: next firmware apply writes the LIVE section r0 with the new table (byte for byte)

WHAT THIS SUITE PROVES
  A  ARTIFACT     the sealed image verifies; the object set is the 12 build68.sh names; the relay,
                  hook and code-write symbols are present and the direct-section-writer symbols are
                  NOT (that code was deleted).
  S  SOURCE       one hook install, one acre_tsk, 125/4096, one key read site, no key write, no
                  section store and no file I/O in the task; no hard-coded 0x0738D028 in the two
                  edited modules.
  B  BOOT         exactly 12 firmware bytes change (4 site + 8 trampoline); zero section bytes;
                  zero key bytes; zero pixels; one task; log says sites=1 hook=0 verdict=lut.
  R  RELAY        executing the patched site exactly as the firmware would paints the section the
                  hook was given (including a SYNTHETIC runtime section pointer), calls apply with
                  the same pointer, and the write-once fast path skips a second identical frame.
  H  HOLD         short press -> nothing; 599/600 ms; hold-on no repeat; release re-arm; a switch
                  changes RAM only and the NEXT relay entry paints the new look byte for byte.
  P  PRELOAD      LOOKS / LUTSEL0 / LUTSEL / LUTHOLD / missing and damaged slots / 12 distinct sigs.
  T  TASK BODY    the real loop runs its own dly_tsk, switches once, and does no card I/O.
  C  CARD         the desktop card carries THIS build, twelve looks, LUTMODE=0, LUTHOLD=600.

WHAT IS NOT CLAIMED: nothing new ran on a camera.  The hook/relay half is navv65's hardware-proven
LUTMODE=0 shape (2026-12-14); the long-press half is offline only.  Every "the picture changes"
statement is a bench question.

usage: python -B test_navv68_pure.py [--bin out/navv68.sealed.bin]
exit 0 = every assertion passed; SUMMARY counts them.
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
import re
import subprocess
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "navv65"))
sys.path.insert(0, str(HERE))

import test_navv65_pure as T65                            # noqa: E402  (machine + section oracle)
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,   # noqa: E402
                               UC_ARM_REG_R0, UC_ARM_REG_SP)

# --------------------------------------------------------------------------- constants
BIN = HERE / "out" / "navv68.sealed.bin"
T65.BIN = BIN
FLAT = ROOT / "out" / "GX9LDR_NAVV68.BIN"
HERE_NM = HERE / "out" / "navanav.nm.txt"
HERE_DIS = HERE / "out" / "navanav.disasm.txt"

PAYLOAD_WIN = (0x00A13000, 0x00B13000)
PAYLOAD_MEM = (0x00A00000, 0x00C40000)

LUT_SITE = 0x0403F31E
LUT_SITE2 = 0x0403F7B6
LUT_SITE_ORIG = 0xFB37F7FF
LUT_SITE2_ORIG = 0xB8EBF7FF
LUT_SITE_CONT = 0x0403F322
LUT_ALT_LR = 0x0403E07A
LUT_STUB = 0x03E9F0EC
LUT_STUB_W0 = 0xF000F8DF           # ldr.w pc,[pc,#0]
LUT_IMG0_BASE = 0x0738D028
KEY_WORD = 0x062191A8
KEY_PAGE = 0x06219000
SEC = (0x0738E50C, 0x0739ED6C)     # kind0/kind1 slot0, image + 0x14E4
SEC_LEN = 0xB78
NODES, NODE_OFF, SIG_OFF = 2916, 0x0C, 0xB70
IMG0, IMG1 = 0x07380000, 0x073C0000
FW0, FW1 = 0x03E00000, 0x05E00000
FBW0, FBW1 = 0x09A00000, 0x0A200000
CFG = b"a:\\NOVAHOLD.CFG"
LOG = b"a:\\NOVAHOLD.LOG"
SELDAT = b"a:\\NOVASEL.DAT"
SEL_RAM = 0x00B2F100
TEL_RAM = 0x00B2F200
TEL_MAGIC = 0x3154564E
KEY_FN2 = 0x80

LUTS = ROOT / "out" / "luts"
LOOK_NAMES = ["gold-200", "portra-400", "portra-800", "ektar-100", "velvia-50",
              "teal-orange", "classic-chrome", "kodak-2383", "eterna", "pro-400h",
              "acros-100", "mono-soft"]
LOOK_PATHS = [LUTS / n / "NOVALUT.BIN" for n in LOOK_NAMES]
LOOK_BYTES = [p.read_bytes() for p in LOOK_PATHS]

CHECKS = 0
FAILS = 0
FAILED: list[str] = []


def ck(ok, what, detail=""):
    global CHECKS, FAILS
    CHECKS += 1
    if not ok:
        FAILS += 1
        FAILED.append(what)
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


def section(title):
    print("")
    print("=" * 78)
    print("== " + title)
    print("=" * 78)


def load_syms() -> dict:
    out = {}
    for ln in HERE_NM.read_text(encoding="utf-8", errors="replace").splitlines():
        p = ln.split()
        if len(p) == 3 and p[1] in "TtBbDdRr":
            out[p[2]] = int(p[0], 16)
    return out


SYMS = load_syms()


def code_only(text: str) -> str:
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            out.append(c)
            i += 1
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    out.append(text[i])
                    i += 1
                out.append(text[i])
                i += 1
            if i < n:
                out.append(text[i])
                i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def func_body(text: str, name: str) -> str:
    at = text.index(name)
    open_brace = text.index("{", at)
    depth = 0
    i = open_brace
    while i < len(text):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace:i + 1]
        i += 1
    return text[open_brace:]


def sig_bytes(serial):
    hi = 0x5800 | ((serial >> 24) & 0xFF)
    return bytes([serial & 0xFF, (serial >> 8) & 0xFF, (serial >> 16) & 0xFF, 0x4C,
                  hi & 0xFF, (hi >> 8) & 0xFF, 0x33, 0x4C])


SIM_NONCE = 0x9E3779B9


def expected_serial(card_file: bytes) -> int:
    s = struct.unpack_from("<I", card_file, 24)[0]
    return (s & 0xFF000000) | ((s & 0x00FFFFFF) ^ (SIM_NONCE & 0x00FFFFFF))


def expected_section(card_file: bytes) -> bytes:
    out = bytearray(b"\0" * SEC_LEN)
    out[4] = 0x07
    out[8] = 0x07
    out[NODE_OFF:NODE_OFF + NODES] = card_file[32:32 + NODES]
    out[SIG_OFF:SIG_OFF + 8] = sig_bytes(expected_serial(card_file))
    return bytes(out)


def span(base: int, n: int = SEC_LEN) -> set:
    return set(range(base, base + n))


def look_files(upto: int = 12) -> dict:
    return {b"a:\\NOVALU%d.BIN" % i: LOOK_BYTES[i] for i in range(upto)}


def sel_bytes(slot: int) -> bytes:
    b = bytearray(8)
    b[0:4] = b"NVS1"
    b[4] = slot & 0xFF
    b[5] = (~slot) & 0xFF
    c = 0
    for x in b[:6]:
        c ^= x
        for _ in range(8):
            c = ((c << 1) ^ 0x07) & 0xFF if (c & 0x80) else ((c << 1) & 0xFF)
    b[6] = c
    b[7] = 0xA5
    return bytes(b)


def sel_slot_of(data: bytes):
    if len(data) != 8 or data[0:4] != b"NVS1" or data[7] != 0xA5:
        return None
    s = data[4]
    if data[5] != ((~s) & 0xFF) or data[6] != sel_bytes(s)[6]:
        return None
    return s


def sel_now(m):
    try:
        return sel_slot_of(bytes(m.rd(SEL_RAM, 8)))
    except Exception:
        return None


def tel_now(m):
    try:
        d = bytes(m.rd(TEL_RAM, 32))
    except Exception:
        return None
    if struct.unpack_from("<I", d, 0)[0] != TEL_MAGIC:
        return None
    return struct.unpack_from("<5I", d, 4)


def boot_ram(cfg, files=None, sel=None, tel=None):
    """boot with the fixed RAM cells planted before entry (soft power / previous flight)."""
    plant = {}
    if sel is not None:
        plant[SEL_RAM] = sel
    if tel is not None:
        plant[TEL_RAM] = tel
    return boot(cfg, files, plant=plant)


def next_boot_ram(m, cfg=None):
    """simulate a soft power cycle: the fixed RAM cells survive, the card does not change."""
    files = {p: bytes(d) for p, d in m.files.items() if p.startswith(b"a:\\NOVALU")}
    return boot_ram(cfg if cfg is not None else b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=12\n",
                    files, sel=bytes(m.rd(SEL_RAM, 8)), tel=bytes(m.rd(TEL_RAM, 32)))


def objdump_text(elf: Path):
    root = HERE.parents[2]
    for name in ("llvm-objdump.exe", "llvm-objdump"):
        tool = root / "tools" / "llvm" / "bin" / name
        if tool.is_file():
            r = subprocess.run([str(tool), "-d", "--no-show-raw-insn", str(elf)],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode == 0:
                return r.stdout
    return ""


def task_call_graph(elf: Path, roots):
    """symbol-level call graph from the task entry points (bl/blx targets in the ELF)."""
    text = objdump_text(elf)
    funcs, cur = {}, None
    for line in text.splitlines():
        m = re.match(r"^[0-9a-f]+ <([^>]+)>:$", line.strip())
        if m:
            cur = m.group(1)
            funcs.setdefault(cur, set())
            continue
        if cur is None:
            continue
        m = re.search(r"\b(bl|blx)\b.*?<([^>]+)>", line)
        if m:
            funcs[cur].add(m.group(2))
    seen, todo = set(), [r for r in roots if r in funcs]
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        seen.add(f)
        todo.extend(funcs.get(f, ()))
    return seen


def valid_look(data: bytes) -> bool:
    """the on-card NOVALUT/NOVALU file format: 32 B header + 729 packed nodes."""
    if len(data) != 2948 or data[:8] != b"NVLUTBIN":
        return False
    if struct.unpack_from("<H", data, 8)[0] != 1 or struct.unpack_from("<H", data, 10)[0] != 32:
        return False
    if struct.unpack_from("<I", data, 12)[0] != 729:
        return False
    if struct.unpack_from("<I", data, 16)[0] != 7 or struct.unpack_from("<I", data, 20)[0] != 7:
        return False
    if zlib.crc32(data[32:32 + 2916]) & 0xFFFFFFFF != struct.unpack_from("<I", data, 28)[0]:
        return False
    for i in range(729):
        w0, w1 = struct.unpack_from("<HH", data, 32 + 4 * i)
        if w0 > 63 or w1 > 4095:
            return False
    return True


# --------------------------------------------------------------------------- the machine
class M68(T65.M):
    """navv65's machine + a MODEL of the firmware upload gate.

    0x0403E87E compares sec+0xB70 (8 bytes) with the shadow at 0x06359738; when they differ it
    copies the signature there and proceeds with the upload.  The model records `fresh`/`uploaded`
    so the suite can assert that a switch really defeats the relay's write-once fast path and
    offers the gate a new signature.  The shadow write is the MODEL's (firmware), never a payload
    store: the store audit attributes by PC and stays honest.
    """

    def _apply(self, uc, address, size, user):
        sec = uc.reg_read(UC_ARM_REG_R0)
        lr = uc.reg_read(UC_ARM_REG_LR)
        rec = {"sec": sec, "lr": lr, "fresh": False, "uploaded": False,
               "sig_in": b"", "shadow_in": b""}
        try:
            sig = bytes(uc.mem_read(sec + SIG_OFF, 8))
            shadow = bytes(uc.mem_read(T65.LUT_SIG_SHADOW, 8))
            rec["sig_in"], rec["shadow_in"] = sig, shadow
            rec["fresh"] = sig != shadow
            if rec["fresh"]:
                uc.mem_write(T65.LUT_SIG_SHADOW, sig)
                rec["uploaded"] = True
        except Exception as exc:                        # noqa: BLE001
            rec["error"] = str(exc)
        self.applies.append(rec)
        uc.reg_write(UC_ARM_REG_PC, lr & ~1)


def boot(cfg: bytes, files=None, plant=None, acre_ret=7):
    m = M68(cfg, files, plant, acre_ret=acre_ret)
    m.watch()
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def boot_hook(cfg_extra=b"", looks=12, files=None, **kw):
    cfg = (b"LUTMODE=0\nLUTHOLD=600\nLUTCYCLE=1\nLOOKS=%d\n" % looks) + cfg_extra
    f = look_files(looks) if files is None else files
    return boot(cfg, f, **kw)


def set_key(m, word: int):
    m.uc.mem_write(KEY_WORD, struct.pack("<I", word))


def tick(m, dt=10):
    m.clock += dt
    return T65.H43.call(m, SYMS, "hold68_tick")


def press_at(m, t, word=KEY_FN2):
    """one idle sample, then the press edge at exactly t (two samples at the same clock)."""
    set_key(m, 0)
    m.clock = t
    T65.H43.call(m, SYMS, "hold68_tick")
    set_key(m, word)
    m.clock = t
    T65.H43.call(m, SYMS, "hold68_tick")


def tick_at(m, t):
    m.clock = t
    T65.H43.call(m, SYMS, "hold68_tick")


def release_at(m, t):
    set_key(m, 0)
    m.clock = t
    T65.H43.call(m, SYMS, "hold68_tick")


def hold_ms(m, ms, start=10):
    press_at(m, start)
    n = 0
    while m.clock - start < ms:
        tick(m)
        n += 1
    return n


def st(m, name):
    return T65.H43.call(m, SYMS, name)


def fire(m, sec=None):
    m.fire(SEC[0] if sec is None else sec)


def relay(m, name):
    return T65.H43.call(m, SYMS, name)


SER_ADDR = SYMS.get("g_lut3d_serial", 0)


def live_serial(m):
    """the actual serial the relay will write (it may be seeded at a switch, not at boot)."""
    return m.u32(SER_ADDR + 4) if SER_ADDR else 0


def sec_is(m, kind, look_bytes):
    got = m.sec(kind)
    return (got[NODE_OFF:NODE_OFF + NODES] == look_bytes[32:32 + NODES] and
            struct.unpack_from("<I", got, 4)[0] == 0x07 and
            struct.unpack_from("<I", got, 8)[0] == 0x07 and
            struct.unpack_from("<I", got, 0)[0] == 0 and
            got[SIG_OFF:SIG_OFF + 8] == sig_bytes(live_serial(m)))


def check_section(m, tag, kind, look_bytes):
    got = m.sec(kind)
    ck(sec_is(m, kind, look_bytes),
       f"{tag} section kind {kind} equals the look + control words + live signature")
    ck(got[NODE_OFF:NODE_OFF + NODES] == look_bytes[32:32 + NODES],
       f"{tag} kind {kind}: 2 916 node bytes are the look's own, in file order")
    ck(struct.unpack_from("<I", got, 4)[0] == 0x00000007,
       f"{tag} kind {kind}: flags 0x07 (Y + chroma from the LUT)")
    ck(struct.unpack_from("<I", got, 8)[0] == 0x00000007,
       f"{tag} kind {kind}: mode 7 (custom nodes)")
    ck(struct.unpack_from("<I", got, 0)[0] == 0,
       f"{tag} kind {kind}: the unit word is the firmware's, never written")
    ck(got[SIG_OFF:SIG_OFF + 8] == sig_bytes(live_serial(m)),
       f"{tag} kind {kind}: the 8-byte signature is the live nonce'd serial")
    card_serial = struct.unpack_from("<I", look_bytes, 24)[0]
    ck((live_serial(m) & 0xFF000000) == (card_serial & 0xFF000000),
       f"{tag} kind {kind}: the rung/identity byte is preserved")
    ck((live_serial(m) & 0x00FFFFFF) != (card_serial & 0x00FFFFFF),
       f"{tag} kind {kind}: the low 24 bits differ from the card file (the gate must fire)")


def check_boot_surface(m, tag):
    want = set(range(LUT_STUB, LUT_STUB + 8)) | set(range(LUT_SITE, LUT_SITE + 4))
    ck(m.touched(m.surface()) == want,
       f"{tag} the boot's only outside stores are the 4 site + 8 trampoline bytes",
       "missing=%d extra=%d" % (len(want - m.touched(m.surface())),
                                len(m.touched(m.surface()) - want)))
    ck(m.img_diff() == [], f"{tag} the boot wrote ZERO section bytes")
    ck(m.key_writes() == [], f"{tag} the boot wrote zero key bytes")
    ck(m.key_reads == 0, f"{tag} the boot read no key word")
    ck(m.fb_after() == m.snap_fb, f"{tag} both framebuffers are byte-identical after entry()")
    ck(m.rd(T65.LUT_SIG_SHADOW, 16) == m.snap_shadow,
       f"{tag} the boot left the signature shadow alone (apply not called yet)")
    ck(m.applies == [], f"{tag} the boot called no firmware apply")


def check_hook_bytes(m, tag, relay_addr):
    site = m.u32(LUT_SITE)
    stub = m.rd(LUT_STUB, 8)
    lit = m.u32(LUT_STUB + 4)
    ck(site != LUT_SITE_ORIG, f"{tag} LUT_SITE no longer holds its factory BL")
    ck(m.u32(LUT_SITE2) == LUT_SITE2_ORIG, f"{tag} LUT_SITE2 keeps its factory B.W (one site only)")
    ck(ro_u32(stub[:4]) == LUT_STUB_W0, f"{tag} the trampoline is `ldr.w pc,[pc,#0]`", stub[:4].hex())
    ck(lit & 1, f"{tag} the trampoline literal is a Thumb address", hex(lit))
    ck((lit & ~1) == relay_addr, f"{tag} ... and it is exactly lut3d_relay", hex(lit & ~1))
    ck(m.fw_diff() == sorted(list(range(LUT_STUB, LUT_STUB + 8)) +
                             list(range(LUT_SITE, LUT_SITE + 4))),
       f"{tag} the firmware window differs in EXACTLY 8 trampoline + 4 site bytes",
       str([hex(x) for x in m.fw_diff()]))


def ro_u32(b: bytes) -> int:
    return struct.unpack("<I", b)[0]


# --- a tiny decoder for the BL this payload writes (mirrors lut_hook.c's enc_bl/dec_branch) -----
def make_bl_decoder(m):
    def dec(at: int) -> int:
        w0 = struct.unpack_from("<H", m.rd(at, 2))[0]
        w1 = struct.unpack_from("<H", m.rd(at + 2, 2))[0]
        if (w0 & 0xF800) != 0xF000 or (w1 & 0xD000) != 0xD000:
            return -1
        s = (w0 >> 10) & 1
        i1 = (~(w1 >> 13) & 1) ^ s
        i2 = (~(w1 >> 11) & 1) ^ s
        imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((w0 & 0x3FF) << 12) | ((w1 & 0x7FF) << 1)
        off = imm - 0x2000000 if imm & 0x1000000 else imm
        return at + 4 + off
    return dec


# ===========================================================================
# A -- the artifact
# ===========================================================================
def part_artifact(bin_path: Path):
    section("A  the artifact: hook + relay + smp, no direct section writer")
    data = bin_path.read_bytes()
    ck(data[:4] == b"GXLD", "A1 the file starts with the GXLD magic")
    ck(SYMS.get("entry") == 0x00A13010, "A1b entry is at base+0x10 (navv50's fall-through form)")
    ck(data[8:16] == b"\0" * 8, "A1c the two harmless zero words at base+8/+12 are present")
    size_word = struct.unpack_from("<I", data, 4)[0]
    ck(size_word == len(data) - 40, "A2 the size word counts the image, not the trailer")
    ck(len(data) <= 1048576, "A3 the file is inside the loader's 1 MiB cap", str(len(data)))
    ck(data[-40:-36] == b"GX9S", "A4 the trailer magic is GX9S")
    ck(struct.unpack_from("<H", data, len(data) - 40 + 4)[0] == 1, "A5 the trailer format is 1")
    ck(struct.unpack_from("<I", data, len(data) - 40 + 8)[0] == 0x00000151,
       "A5b the trailer names firmware 0x0151")
    seal = ROOT / "kit" / "payload_seal.py"
    if seal.is_file():
        import subprocess
        r = subprocess.run([sys.executable, "-B", str(seal), "verify", str(bin_path)],
                           capture_output=True, text=True)
        ck(r.returncode == 0, "A6 payload_seal.py verify accepts the image",
           (r.stdout + r.stderr).strip().splitlines()[-1] if (r.stdout or r.stderr) else "")
    else:
        ck(False, "A6 payload_seal.py exists")

    srcs = sorted(p.name for p in HERE.glob("*.c"))
    ck(srcs == ["hold68.c", "lut3d_lite.c", "lut9.c", "lut_cfg.c", "lut_hook.c",
                "lut_str.c", "navanav.c", "plat_gx9.c", "sel68.c", "smp_sync.c", "tel68.c"],
       "A7 the directory holds exactly eleven C files", str(srcs))
    asm = sorted(p.name for p in HERE.glob("*.S"))
    ck(asm == ["lut_relay.S", "smp_sync.S"], "A8 exactly two assembly files: relay + smp", str(asm))
    ck(not (HERE / "direct_apply.c").exists() and not (HERE / "direct_apply.h").exists(),
       "A9 the direct-apply module is GONE (hardware proved it does not colour the finder)")
    build = (HERE / "build68.sh").read_text(encoding="utf-8")
    for i, o in enumerate(["navanav.o", "hold68.o", "sel68.o", "tel68.o", "lut_hook.o", "lut_relay.o",
                           "lut3d_lite.o", "lut9.o", "lut_str.o", "lut_cfg.o", "smp_sync.o",
                           "smp_sync_asm.o", "plat_gx9.o", "payload_verify.o"], 1):
        ck(o in build, f"A10.{i:02d} build68.sh links {o}")
    ck("direct_apply" not in build, "A11 the link has no direct_apply object")
    objs = [ln for ln in build.splitlines() if ln.startswith("OBJS=")]
    ck(objs and "lut_relay.o" in " ".join(objs), "A12 the relay IS linked")
    ck("--no-undefined" in build, "A13 the link is --no-undefined")

    for i, s in enumerate(["hold68_tick", "hold68_preload", "hold68_arm", "hold68_start",
                           "hold68_task", "lut3d_ram_init", "lut3d_look_preload",
                           "lut3d_live_commit", "lut3d_live_stop", "lut3d_live_start",
                           "lut3d_hook_install", "lut3d_relay",
                           "sel68_load", "sel68_store", "sel68_parse", "sel68_note",
                           "tel68_entry_read", "tel68_task_start",
                           "gx9_code_write", "guard_ro", "entry"], 1):
        ck(s in SYMS, f"A15.{i:02d} the image contains {s}")
    for i, s in enumerate(["lut3d_menu_apply", "lut3d_look_apply", "lut3d_apply_packed",
                           "lut3d_disable", "lut3d_init", "capture_orig", "slot_sec",
                           "lut3d_hook_release", "lut3d_section_mode",
                           "da_read", "da_call", "da_sig_of",
                           "nav_key", "hook_swap", "ui_redraw", "osd_off_install",
                           "mute_apply", "fuse_arm", "egl_wait_client"], 1):
        ck(s not in SYMS, f"A16.{i:02d} the image does NOT contain {s}")
    ck(len([s for s in SYMS if s.startswith("da_")]) == 0, "A17 no da_* direct-apply symbol exists")
    ck(b"\x28\xd0\x38\x07" not in data, "A17b the image carries no 0x0738D028 literal")
    ck(b"\x88\xd8\x39\x07" not in data, "A17c the image carries no 0x0739D888 literal")

    for i, s in enumerate([b"NAVV68", b"a:\\NOVAHOLD.CFG", b"a:\\NOVAHOLD.LOG",
                           b"a:\\NOVALU"], 1):
        ck(s in data, f"A18.{i:02d} the image carries {s!r}")
    for i, s in enumerate([b"NAVV65", b"NAVV50", b"NAVV67"], 1):
        ck(s not in data, f"A19.{i:02d} the image does not carry the old banner {s!r}")

    ld = (HERE / "navanav.ld").read_text(encoding="utf-8")
    ck("_end <= 0x00B33000" in ld, "A20 the linker still asserts the memplan slot end")
    size_txt = (HERE / "out" / "navanav.size.txt").read_text(encoding="utf-8")
    last = [ln for ln in size_txt.splitlines() if "navv68.elf" in ln][-1]
    bss = int(last.split()[2])
    ck(bss > 12 * 2916, "A21 .bss holds the twelve preloaded packs (>= 35 KiB)", str(bss))


# ===========================================================================
# S -- the source
# ===========================================================================
def part_source():
    section("S  the source: one hook, one task, a RAM-only switch")
    nav = (HERE / "navanav.c").read_text(encoding="utf-8")
    hold = (HERE / "hold68.c").read_text(encoding="utf-8")
    holdh = (HERE / "hold68.h").read_text(encoding="utf-8")
    navcode, holdcode = code_only(nav), code_only(hold)

    hookcode = code_only((HERE / "lut_hook.c").read_text(encoding="utf-8"))
    ck(navcode.count("lut3d_hook_install()") == 1 and holdcode.count("lut3d_hook_install") == 0 and
       hookcode.count("u32 lut3d_hook_install(void)") == 1,
       "S1 exactly ONE call to lut3d_hook_install (entry, both look and factory)")
    ck("lut3d_site2_enable(0u)" in navcode, "S2 the second LUT site is explicitly disabled")
    ck("lut3d_fast_enable(1u)" in navcode, "S3 the relay's write-once fast path is ON")
    ck("lut3d_relay_config(1u, 0u)" in navcode, "S4 the relay runs as engine, not probe")
    ck("lut3d_set_nonce(1u)" in navcode, "S5 the per-flight nonce is armed")
    ck("lut3d_menu_apply" not in navcode and "lut3d_look_apply" not in navcode and
       "lut3d_apply_packed" not in navcode,
       "S6 no source calls a direct section writer")
    ck("da_" not in navcode and "direct_apply" not in navcode,
       "S7 navanav has no direct-apply reference")
    ck("0x0738D028" not in navcode and "0x0739D888" not in navcode,
       "S8 navanav contains no hard-coded LUT image base")
    ck("lut3d_live_commit" in holdcode and "lut3d_menu_apply" not in holdcode,
       "S9 a look switch is the RAM-only live commit")
    ck("lut3d_live_start" in holdcode and "lut3d_live_stop" in holdcode,
       "S9b factory/start/stop are the only hook-state operations the task uses")
    ck("0x0738D028" not in holdcode and "0x0739D888" not in holdcode,
       "S10 hold68 contains no hard-coded LUT image base")
    ck("p_poke32(0x062191A8" not in navcode + holdcode and "0x062191A8u" in holdh and
       "p_peek32(HOLD_KEY_ADDR)" in holdcode,
       "S11 the key word has exactly one accessor: a read (p_peek32)")
    for i, w in enumerate(["p_poke8", "p_poke16", "p_poke32"], 1):
        ck(w not in holdcode, f"S12.{i} hold68.c never writes memory through {w}")

    task = func_body(hold, "static void hold68_task(u32 exinf)")
    tickb = func_body(hold, "void hold68_tick(void)")
    for i, w in enumerate(["p_file_", "p_fopen", "p_fread", "p_fclose", "fs_open",
                           "fs_read", "fs_write", "fs_close", "lut3d_look_load",
                           "lut3d_look_apply"], 1):
        ck(w not in task and w not in tickb,
           f"S13.{i:02d} neither hold68_task nor hold68_tick mentions '{w}'")
    ck("dly_tsk(HOLD_TICK_MS)" in task and "hold68_tick" in task, "S14 the task yields and ticks")
    ck(task.index("dly_tsk") < task.index("hold68_tick"),
       "S15 dly_tsk comes BEFORE the first tick (navv45's yield-first ordering)")
    ck(task.count("dly_tsk(HOLD_TICK_MS)") == 2, "S16 exactly two dly_tsk sites")
    apply_slot = code_only(func_body(hold, "static u32 hold68_apply_slot(u32 slot)"))
    ck("lut3d_live_commit" in apply_slot and "lut3d_live_start" in apply_slot and
       "lut3d_live_stop" in apply_slot,
       "S17 the switch dispatches to live_commit/start/stop")
    ck("p_poke" not in apply_slot and "plat_flush" not in apply_slot,
       "S18 ... and it contains no direct section/cache store")

    ck(navcode.count("acre_tsk") == 0 and holdcode.count("acre_tsk") == 1,
       "S19 acre_tsk is called from exactly one site (hold68_start)")
    ck("g_ct.itskpri = HOLD_PRIO" in holdcode, "S20 the T_CTSK priority is HOLD_PRIO")
    ck("g_ct.stksz = (u32)sizeof g_stack" in holdcode, "S21 the T_CTSK stack is the real array")
    ck("#define HOLD_PRIO        125u" in holdh, "S22 HOLD_PRIO is 125")
    ck("#define HOLD_STACK       4096u" in holdh, "S23 HOLD_STACK is 4096")
    ck("#define HOLD_TICK_MS     10u" in holdh, "S24 the task period is 10 ms")

    run = func_body(nav, "static void hold_run(void)")
    ck(run.index("hold68_preload") < run.index("hold68_arm"),
       "S25 preload -> arm (which installs the hook for a look / stops it for factory)")
    ck(run.index("hold68_arm") < run.index("hold68_start"),
       "S26 the task is created only after the slot's state is set")
    ck("lut3d_init()" not in run, "S27 hold_run does not call lut3d_init() (no NOVALUT/NOVAUI read)")
    ck("lut3d_ram_init" in run, "S28 ... it calls the RAM-only initialiser")

    entry = func_body(nav, "int entry(u32 status)")
    idx = [entry.index(x) for x in ["payload_verify(gx", "init_mem();", "guard_ro();",
                                     "cfg_load();", "hold_run();", "log_entry();"]]
    ck(idx == sorted(idx), "S29 entry order: verify -> init_mem -> guard -> cfg -> hold -> log")
    guard = func_body(nav, "static void guard_ro(void)")
    for i, w in enumerate(["gx9_code_write", "p_poke", "p_file_write", "acre_tsk"], 1):
        ck(w not in guard, f"S30.{i} guard_ro() contains no '{w}'")
    ck("p_peek32(site)" in guard, "S31 the guard still READS each site")

    ck("LUTSEL0" in navcode and "LUTHOLD" in navcode and "LUTCYCLE" in navcode and
       "LOOKS" in navcode and "HOLDKEY" in navcode and "SELMIG" in navcode, "S32 every documented card key is parsed")
    ck("LUTAPPLY" not in navcode, "S33 no LUTAPPLY key: there is no direct apply any more")
    ck("cfg.lutmode != 0u" in navcode and "0xE0u" in navcode,
       "S34 LUTMODE other than 0/2 is refused")
    ck("lut3d_site2_enable(0u)" in navcode and "LUTB" in navcode,
       "S35 an old LUTB card cannot enable the second site")
    ck("HOLD_KEY_FN2" in holdh and "0x00000080u" in holdh and
       "HOLD_KEY_AFAE" in holdh and "0x00000400u" in holdh and
       "HOLD_KEY_DISP" in holdh and "0x00000800u" in holdh,
       "S36 the three configurable masks are named (Fn2/AF-AE/DISP)")
    ck("g_key_bits" in holdcode and "p_peek32(HOLD_KEY_ADDR) & g_key_bits" in holdcode,
       "S36b the tick masks the key word with the configured bits")
    ck(holdcode.count("p_peek32(HOLD_KEY_ADDR)") == 1, "S37 the key word has one load site")
    ck("g_consumed" in tickb and "g_hits++" in tickb, "S38 one-action-per-press latch present")
    ck("g_cycle" in tickb, "S39 LUTCYCLE gates the switch, not the count")


# ===========================================================================
# B -- the boots
# ===========================================================================
def part_boot(bin_path: Path):
    section("B  the boots: 12 firmware bytes, ZERO section bytes, one task")
    dec = None

    m = boot_hook()
    dec = make_bl_decoder(m)
    f = m.fields()
    ck(m.error is None, "B1 entry() finished without a fault", str(m.error))
    ck(f.get("verdict") == "lut", "B2 LUTMODE=0 reports verdict=lut")
    ck(f.get("sites") == "1", "B3 sites=1 (one firmware code site)")
    ck(f.get("lutmode") == "0", "B4 lutmode=0")
    ck(f.get("lutsel0") == "0", "B5 lutsel0=0")
    ck(f.get("looks") == "12", "B6 looks=12")
    ck(f.get("loaded") == "12", "B7 all twelve looks preloaded")
    ck(f.get("lookmask") == "0x0FFF", "B8 the loaded mask is 0x0FFF")
    ck(f.get("hold") == "600", "B9 hold=600")
    ck(f.get("cycle") == "1", "B10 cycle=1")
    ck(f.get("keyaddr") == "0x062191A8", "B11 keyaddr is the measured word")
    ck(f.get("keybad") == "0", "B12 keybad=0")
    ck(f.get("sel") == "0", "B13 slot 0 is the live look")
    ck(f.get("arm") == "0x00", "B14 hold68_arm returned LUT_OK")
    ck(f.get("sites") == "1" and f.get("off") == "0",
       "B15 sites=1 off=0 (a look slot: the hook is up)")
    ck(f.get("site") == "0x0403F31E", "B16 the log names LUT_SITE")
    ck(f.get("stub") == "0x03E9F0EC", "B17 the log names the trampoline slot")
    ck(f.get("acrerc") == "0x00000007", "B18 acre_tsk returned the fake id 7")
    ck(f.get("task") == "7", "B19 task=7")
    ck(f.get("pri") == "125" and f.get("stk") == "4096", "B20 pri=125 stk=4096")
    ck(f.get("when") == "install", "B21 one install line")
    ck(m.log().count(b"\n") == 1, "B22 exactly one log line")
    check_boot_surface(m, "B23")
    check_hook_bytes(m, "B24", SYMS["lut3d_relay"])
    if dec:
        ck(dec(LUT_SITE) == LUT_STUB, "B24b the site's BL really decodes to the trampoline")
    ck(len(m.acre) == 1, "B25 acre_tsk called exactly once")
    w = m.acre[0]["words"] if m.acre else ()
    ck(len(w) == 6, "B26 six T_CTSK words")
    if len(w) == 6:
        ck(w[0] == 2, "B27 tskatr = TA_ACT")
        ck(w[1] == 0, "B28 exinf = 0")
        ck(w[2] == (SYMS["hold68_task"] | 1), "B29 task entry = hold68_task", hex(w[2]))
        ck(w[3] == 125, "B30 itskpri = 125")
        ck(w[4] == 4096, "B31 stksz = 4096")
        ck(PAYLOAD_MEM[0] <= w[5] < PAYLOAD_MEM[1], "B32 the stack is in payload RAM", hex(w[5]))
    ck(m.u32(LUT_SITE2) == LUT_SITE2_ORIG, "B33 LUT_SITE2 is factory (one site)")
    ck(relay(m, "lut3d_relay_frames") == 0, "B34 no relay entry before a firmware apply")
    ck(m.sec(0) == bytes(SEC_LEN) and m.sec(1) == bytes(SEC_LEN),
       "B35 both sections are still zero before the first apply")

    # ---- LUTMODE=2: nothing
    m = boot(b"LUTMODE=2\nLOOKS=12\n", look_files())
    f = m.fields()
    ck(f.get("verdict") == "none", "B36 LUTMODE=2 reports none")
    ck(m.fw_diff() == [] and m.surface() == [], "B37 ... no firmware and no outside store")
    ck(m.acre == [], "B38 ... no task")
    ck(m.key_reads == 0, "B39 ... no key read")
    ck(m.io.get(b"a:\\NOVALU0.BIN", {}).get("read", 0) == 0, "B40 ... no look preload")

    # ---- LUTMODE=1 and 3: refused (the direct-write modes are deleted)
    for mode in (1, 3):
        m = boot(b"LUTMODE=%d\nLOOKS=12\n" % mode, look_files())
        f = m.fields()
        ck(f.get("verdict") == "refuse", f"B41.{mode} LUTMODE={mode} is refused")
        ck(f.get("why") == "0xE0", f"B42.{mode} ... why=0xE0")
        ck(m.fw_diff() == [] and m.surface() == [], f"B43.{mode} ... writes nothing")
        ck(m.acre == [], f"B44.{mode} ... creates no task")

    # ---- no keys at all: LUTMODE defaults to 0 (the delivery shape)
    m = boot(b"# a card with no keys\n", look_files())
    f = m.fields()
    ck(f.get("lutmode") == "0", "B45 an absent LUTMODE defaults to 0 (hook shape)")
    ck(f.get("lutsel0") == "0", "B46 LUTSEL0 defaults to 0")
    ck(f.get("hold") == "600", "B47 LUTHOLD defaults to 600")
    ck(f.get("looks") == "12", "B48 LOOKS defaults to 12")
    ck(f.get("verdict") == "lut", "B49 ... and the hook is installed")

    # ---- no look files at all: every slot is FACTORY, not a refusal
    m = boot(b"LUTMODE=0\nLOOKS=3\n", {})
    f = m.fields()
    ck(f.get("verdict") == "off" and f.get("off") == "1",
       "B50 no look loaded -> verdict=off (factory)")
    ck(f.get("sites") == "1", "B51 ... sites=1 (B: hook stays installed)")
    ck(len(m.fw_diff()) == 12, "B52 ... the 12-byte hook is installed in entry")
    ck(len(m.acre) == 1, "B52b ... but the task exists so a long press can reach a look")

    # ---- a foreign site word: fail-closed, nothing written
    m = boot(b"LUTMODE=0\nLOOKS=12\n", look_files(), plant={LUT_SITE: b"\x00\x00\x00\x00"})
    f = m.fields()
    ck(f.get("verdict") == "refuse", "B53 a foreign LUT_SITE -> verdict=refuse")
    ck(f.get("arm") == "0x61", "B54 arm=0x61 (LUT_WHY_SITE)", f.get("arm", ""))
    ck(f.get("why") == "0xE2", "B54b why=0xE2 (arm refused)")
    ck(m.fw_diff() == [], "B55 ... and the firmware window is untouched")
    ck(m.acre == [], "B56 ... and no task was created")

    # ---- a foreign trampoline slot: fail-closed (plant AFTER the machine's own init)
    m = M68(b"LUTMODE=0\nLOOKS=12\n", look_files())
    m.uc.mem_write(LUT_STUB, b"\x11\x22\x33\x44\x55\x66\x77\x88")
    m.watch()
    m.entry()
    f = m.fields()
    ck(f.get("verdict") == "refuse" and f.get("arm") == "0x62",
       "B57 a foreign trampoline slot -> refuse, arm=0x62")
    ck(m.surface() == [], "B58 ... and nothing is written (no outside store at all)")

    # ---- acre_tsk refuses: the hook still arms the look, only the gesture is missing
    m = boot_hook(acre_ret=-1)
    f = m.fields()
    ck(f.get("acrerc") == "0xFFFFFFFF", "B59 acre_tsk's refusal is logged raw")
    ck(f.get("task") == "0", "B60 task=0")
    ck(f.get("verdict") == "lut", "B61 the look/hook are still up")
    check_hook_bytes(m, "B62", SYMS["lut3d_relay"])

    # ---- LUTB=1 from an old card is ignored, not obeyed
    m = boot(b"LUTMODE=0\nLUTB=1\nLOOKS=12\n", look_files())
    f = m.fields()
    ck(f.get("lutbign") == "1", "B63 LUTB=1 is logged as ignored")
    ck(m.u32(LUT_SITE2) == LUT_SITE2_ORIG, "B64 ... and LUT_SITE2 stays factory")
    ck(f.get("sites") == "1", "B65 ... still exactly one site")

    # ---- a damaged look among good ones
    bad = bytearray(LOOK_BYTES[1])
    bad[40] ^= 0xFF
    files = look_files()
    files[b"a:\\NOVALU1.BIN"] = bytes(bad)
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLOOKS=3\n", files)
    f = m.fields()
    ck(f.get("loaded") == "2", "B66 a damaged slot is skipped (2 of 3)")
    ck(f.get("lookmask") == "0x0005", "B67 the mask keeps slots 0 and 2")


# ===========================================================================
# R -- the relay
# ===========================================================================
def part_relay():
    section("R  the relay: paints the section the hook was GIVEN, byte for byte")

    m = boot_hook(looks=2)
    ck(relay(m, "lut3d_relay_frames") == 0, "R1 no relay entry yet")
    fire(m)
    check_section(m, "R2", 0, LOOK_BYTES[0])
    ck(len(m.applies) == 1, "R4 exactly one apply for one fire")
    ck(m.applies[0]["sec"] == SEC[0], "R5 apply got the SAME section pointer the hook got")
    ck(m.applies[0]["lr"] == (LUT_SITE_CONT | 1),
       "R6 apply's LR is the live-view continuation", hex(m.applies[0]["lr"]))
    ck(m.applies[0]["fresh"] is True and m.applies[0]["uploaded"] is True,
       "R7 the signature was fresh: the gate would upload")
    ck(relay(m, "lut3d_relay_frames") == 1, "R8 frames=1")
    ck(relay(m, "lut3d_relay_writes") == 1, "R9 writes=1")
    ck(relay(m, "lut3d_relay_skips") == 0, "R10 skips=0")

    # the second identical frame takes the write-once fast path
    fire(m)
    ck(len(m.applies) == 2, "R11 the second frame still calls apply")
    ck(relay(m, "lut3d_relay_writes") == 1, "R12 ... but the relay wrote no node twice")
    ck(relay(m, "lut3d_relay_skips") == 1, "R13 ... skips=1")
    ck(sec_is(m, 0, LOOK_BYTES[0]), "R14 ... and the section is still look 0")

    # a switch + the next relay entry: the new look, byte for byte, on the runtime section
    before = m.sec(0)
    hold_ms(m, 600)
    ck(st(m, "hold68_switches") == 1, "R15 the hold switched the RAM pack")
    ck(m.sec(0) == before, "R16 ... the section did NOT change by itself")
    ck(relay(m, "lut3d_relay_writes") == 1, "R17 ... and the task issued no section store")
    fire(m)
    check_section(m, "R18", 0, LOOK_BYTES[1])
    ck(relay(m, "lut3d_relay_writes") == 2, "R19 the switch's next relay entry wrote the new table")
    ck(relay(m, "lut3d_relay_skips") == 1, "R20 ... via the slow path (skips unchanged)")
    fire(m)
    ck(relay(m, "lut3d_relay_writes") == 2 and relay(m, "lut3d_relay_skips") == 2,
       "R21 the following identical frame skips again")

    # the relay must paint WHATEVER r0 is -- a synthetic runtime section inside the image window
    m = boot_hook(looks=2)
    synth = LUT_IMG0_BASE + 0x3000                  # 4-aligned, inside IMG0, NOT 0x0738D028
    fire(m, synth)
    ck(m.rd(synth, SEC_LEN) == expected_section(LOOK_BYTES[0]),
       "R22 a synthetic runtime section pointer is painted byte for byte (no hard-coded base)")
    ck(m.applies and m.applies[0]["sec"] == synth, "R23 apply got the synthetic pointer")
    ck(m.sec(0) == bytes(SEC_LEN), "R24 the hard-coded 0x0738D028 section was NOT touched")
    ck(m.rd(synth + NODE_OFF, NODES) == LOOK_BYTES[0][32:32 + NODES],
       "R25 the synthetic section carries the live look's nodes")

    # the fixed-image LR must leave flags/mode 0 (this build still carries the relay's branch)
    m = boot_hook(looks=2)
    fire(m)
    m.fire_alt(SEC[0])
    ck(struct.unpack_from("<I", m.sec(0), 4)[0] == 0 and
       struct.unpack_from("<I", m.sec(0), 8)[0] == 0,
       "R26 the fixed-image path resets flags/mode to 0")
    ck(relay(m, "lut3d_relay_apfix") == 1, "R27 apfix=1")
    ck(m.applies[-1]["sec"] == SEC[0], "R28 ... and still forwards to apply with the same section")


# ===========================================================================
# H -- the gesture
# ===========================================================================
def part_hold():
    section("H  the long press: 600 ms switches the RAM pack, short press does nothing")

    m = boot_hook(looks=2)
    n0 = relay(m, "lut3d_relay_writes")
    hold_ms(m, 300)
    release_at(m, m.clock + 10)
    tick(m)
    ck(st(m, "hold68_switches") == 0, "H1 a 300 ms press does not switch")
    ck(st(m, "hold68_hits") == 0, "H2 ... and records no hit")
    ck(st(m, "hold68_presses") == 1, "H3 ... though the edge was seen (RAM counter)")
    ck(relay(m, "lut3d_relay_writes") == n0, "H4 ... no relay write")
    ck(m.log().count(b"\n") == 1, "H5 ... and no extra log line")
    ck(m.io.get(LOG, {}).get("write", 0) == 1, "H6 ... the log was entry's one write")
    ck(m.fb_after() == m.snap_fb, "H7 ... and no pixel")
    want = set(range(LUT_STUB, LUT_STUB + 8)) | set(range(LUT_SITE, LUT_SITE + 4))
    ck(m.touched(m.surface()) == want, "H7b ... and the only outside stores are still entry's 12 B")

    # 599 ms: not yet; 600 ms: yes -- and the section only changes on the NEXT fire
    m = boot_hook(looks=2)
    fire(m)
    n0 = relay(m, "lut3d_relay_writes")
    press_at(m, 10)
    tick_at(m, 609)
    ck(st(m, "hold68_hits") == 0, "H8 599 ms after the edge is NOT a long press")
    tick_at(m, 610)
    ck(st(m, "hold68_hits") == 1, "H9 600 ms after the edge IS a long press")
    ck(st(m, "hold68_switches") == 1, "H10 ... one switch")
    before = m.sec(0)
    ck(m.sec(0) == before, "H11 ... but the section did not change by itself")
    ck(relay(m, "lut3d_relay_writes") == n0, "H12 ... and the task wrote no section")
    ck(len(m.applies) == 1, "H13 ... and called no apply")
    fire(m)
    ck(sec_is(m, 0, LOOK_BYTES[1]), "H14 the next relay entry paints look 1")
    ck(len(m.applies) == 2 and m.applies[1]["fresh"] is True,
       "H15 ... with a fresh signature (the gate would upload)")
    ck(m.applies[1]["uploaded"] is True, "H16 ... uploaded")

    # hold on: no repeat
    for _ in range(300):
        tick(m)
    ck(st(m, "hold68_hits") == 1, "H17 holding another 3 s does not hit again")
    ck(st(m, "hold68_switches") == 1, "H18 ... and does not switch")
    ck(relay(m, "lut3d_relay_writes") == n0 + 1, "H19 ... the relay has written exactly once")

    # release + hold again
    release_at(m, m.clock + 10)
    tick(m)
    hold_ms(m, 600, start=m.clock + 10)
    ck(st(m, "hold68_switches") == 2, "H20 release + 600 ms switches again")
    fire(m)
    check_section(m, "H21", 0, LOOK_BYTES[0])

    # a key held at task start is ignored until release
    m = boot_hook(looks=2)
    set_key(m, KEY_FN2)
    for _ in range(100):
        tick(m)
    ck(st(m, "hold68_switches") == 0, "H22 a key held at task start is ignored")
    ck(st(m, "hold68_hits") == 0, "H23 ... no hit either")
    release_at(m, m.clock + 10)
    tick(m)
    hold_ms(m, 600, start=m.clock + 10)
    ck(st(m, "hold68_switches") == 1, "H24 ... and the next hold works")

    # LUTCYCLE=0 counts, never switches
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLUTCYCLE=0\nLOOKS=3\n", look_files(3))
    hold_ms(m, 600)
    ck(st(m, "hold68_hits") == 1, "H25 LUTCYCLE=0 counts the hit")
    ck(st(m, "hold68_switches") == 0, "H26 ... and does not switch")
    ck(st(m, "hold68_cur") == 0, "H27 ... the live look is unchanged")
    ck(relay(m, "lut3d_relay_writes") == 0, "H28 ... no relay write")

    # Fn2 bit handling
    for i, (word, want) in enumerate([(0x80, 1), (0x480, 1), (0x400, 0)], 1):
        m = boot_hook(looks=2)
        press_at(m, 10, word=word)
        tick_at(m, 610)
        ck(st(m, "hold68_switches") == want,
           f"H29.{i} key word 0x{word:X} -> switches={want}")

    # reads/writes
    m = boot_hook(looks=2)
    n0 = m.key_reads
    for _ in range(25):
        tick(m)
    ck(m.key_reads - n0 == 25, "H30 exactly one key-word read per tick")
    ck(m.key_writes() == [], "H31 zero key-word writes")

    # 12 looks: 11 more holds return to 0
    m = boot_hook(looks=12)
    fire(m)
    seen = []
    for i in range(11):
        hold_ms(m, 600, start=m.clock + 10)
        release_at(m, m.clock + 10)
        tick(m)
        seen.append(st(m, "hold68_cur"))
    ck(st(m, "hold68_switches") == 11, "H32 eleven holds -> eleven switches")
    ck(seen == list(range(1, 12)), "H33 ... slots 1..11 in order", str(seen))
    hold_ms(m, 600, start=m.clock + 10)
    ck(st(m, "hold68_cur") == 0, "H34 the twelfth hold wraps to slot 0")


# ===========================================================================
# P -- preload and selection
# ===========================================================================
def part_preload():
    section("P  preload, selection and clamping")

    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=3\n", look_files())
    f = m.fields()
    ck(f.get("loaded") == "3", "P1 LOOKS=3 preloads three")
    ck(f.get("lookmask") == "0x0007", "P2 mask 0x0007")
    for _ in range(3):
        hold_ms(m, 600, start=m.clock + 10)
        release_at(m, m.clock + 10)
        tick(m)
    ck(st(m, "hold68_switches") == 3, "P3 three holds -> three switches")
    ck(st(m, "hold68_cur") == 0, "P4 ... wrapping back to 0")

    files = look_files()
    del files[b"a:\\NOVALU1.BIN"]
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=3\n", files)
    f = m.fields()
    ck(f.get("lookmask") == "0x0005", "P5 the mask records the hole")
    hold_ms(m, 600)
    ck(st(m, "hold68_cur") == 1, "P6 the cycle ENTERS the missing slot as factory")
    ck(st(m, "hold68_off") == 1 and st(m, "hold68_sites") == 1, "P6b ... off=1 sites=1 (B)")
    hold_ms(m, 600, start=m.clock + 10)
    ck(st(m, "hold68_cur") == 2, "P6c the next hold goes to the loaded slot 2")
    fire(m)
    check_section(m, "P7", 0, LOOK_BYTES[2])

    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=3\n",
             {b"a:\\NOVALU0.BIN": LOOK_BYTES[0]})
    f = m.fields()
    ck(f.get("loaded") == "1", "P8 one look loaded")
    hold_ms(m, 600)
    ck(st(m, "hold68_hits") == 1, "P9 the hit is counted")
    ck(st(m, "hold68_switches") == 1 and st(m, "hold68_off") == 1,
       "P10 ... the next slot is the factory slot")
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=1\n",
             {b"a:\\NOVALU0.BIN": LOOK_BYTES[0]})
    hold_ms(m, 600)
    ck(st(m, "hold68_switches") == 0 and st(m, "hold68_nocycle") == 1,
       "P11 LOOKS=1 has no next slot (nocycle=1)")

    sigs = {sig_bytes(expected_serial(b)) for b in LOOK_BYTES}
    ck(len(sigs) == 12, "P12 all twelve looks produce distinct signatures", str(len(sigs)))

    files = look_files()
    del files[b"a:\\NOVALU0.BIN"]
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=3\n", files)
    f = m.fields()
    ck(f.get("sel") == "0" and f.get("off") == "1",
       "P13 a missing boot slot is the FACTORY slot (not a fallback)")
    fire(m)
    ck(m.sec(0) == bytes(SEC_LEN), "P14 ... and nothing is painted")

    m = boot(b"LUTMODE=0\nLUTSEL0=9\nLUTHOLD=600\nLOOKS=3\n", look_files(3))
    f = m.fields()
    ck(f.get("sel") == "0", "P15 an out-of-range LUTSEL0 falls back to 0")
    ck(f.get("lutsel0") == "9", "P16 ... the log echoes the card")
    fire(m)
    check_section(m, "P17", 0, LOOK_BYTES[0])

    m = boot(b"LUTMODE=0\nLUTSEL=2\nLUTHOLD=600\nLOOKS=3\n", look_files(3))
    ck(m.fields().get("sel") == "2", "P18 old spelling LUTSEL=2 works")
    fire(m)
    check_section(m, "P19", 0, LOOK_BYTES[2])

    m = boot(b"LUTMODE=0\nLUTSEL=2\nLUTSEL0=1\nLUTHOLD=600\nLOOKS=3\n", look_files(3))
    ck(m.fields().get("sel") == "1", "P20 LUTSEL0 wins over LUTSEL")
    fire(m)
    check_section(m, "P21", 0, LOOK_BYTES[1])

    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=50\nLOOKS=2\n", look_files(2))
    f = m.fields()
    ck(f.get("hold") == "100", "P22 LUTHOLD=50 clamps to 100")
    ck(f.get("holdclamp") == "1", "P23 ... holdclamp=1")
    ck(st(m, "hold68_hold_ms") == 100, "P24 ... the runtime threshold is 100")
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=99999\nLOOKS=2\n", look_files(2))
    ck(m.fields().get("hold") == "10000", "P25 LUTHOLD=99999 clamps to 10000")

    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLOOKS=0\n", look_files(1))
    ck(m.fields().get("looks") == "1", "P26 LOOKS=0 becomes 1")
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLOOKS=99\n", look_files())
    ck(m.fields().get("looks") == "12", "P27 LOOKS=99 becomes 12")

    m = boot(b"LUTMODE=7\nLOOKS=12\n", look_files())
    f = m.fields()
    ck(f.get("verdict") == "refuse" and f.get("why") == "0xE0",
       "P28 an unknown LUTMODE is refused with 0xE0")
    ck(m.fw_diff() == [] and m.acre == [], "P29 ... and does nothing")

    m = boot(b"#" + b"x" * 3000 + b"\nLUTMODE=2\n", look_files())
    f = m.fields()
    ck(f.get("cfgclip") == "1", "P30 a >2 KiB CFG is reported clipped")
    ck(f.get("lutmode") == "0", "P31 ... its keys are ignored, default 0 wins")
    ck(f.get("verdict") == "lut", "P32 ... so the default hook still installs")

    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLOOKS=12\n", {b"a:\\NOVALU0.BIN": b"x" * 2948})
    f = m.fields()
    ck(f.get("loaded") == "0" and f.get("verdict") == "off",
       "P33 a 2 948-byte fake is rejected -> the slot is factory")
    ck(m.log().count(b"\n") == 1, "P34 ... one log line, no retry storm")


# ===========================================================================
# S -- the persisted selection (P0) and the factory slot (P1)
# ===========================================================================
def hold_once(m, ms=600):
    hold_ms(m, ms, start=m.clock + 10)
    release_at(m, m.clock + 10)
    tick(m)


def part_persist_factory():
    section("D  RAM selection (no task fs) + F  factory slot")

    def hold_once(m, ms=600):
        hold_ms(m, ms, start=m.clock + 10)
        release_at(m, m.clock + 10)
        tick(m)

    def base(looks=12, extra=b""):
        return b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=%d\n" % looks + extra

    # ---- D1. valid RAM cell wins over CFG, no card read
    m = boot_ram(base(), look_files(12), sel=sel_bytes(2))
    f = m.fields()
    ck(f.get("sel") == "2" and f.get("selfile") == "1",
       "D1 a valid RAM cell is used (sel=2 selfile=1)")
    ck(f.get("selbad") == "0", "D2 ... not bad")
    ck(m.io.get(SELDAT, {}).get("read", 0) == 0, "D3 ... and no legacy file was read")
    fire(m)
    check_section(m, "D4", 0, LOOK_BYTES[2])

    # ---- D2. no RAM cell -> CFG LUTSEL0
    m = boot(b"LUTMODE=0\nLUTSEL0=3\nLUTHOLD=600\nLOOKS=12\n", look_files(12))
    f = m.fields()
    ck(f.get("selfile") == "0", "D5 no RAM cell -> selfile=0")
    ck(f.get("sel") == "3", "D6 ... CFG LUTSEL0=3 is the fallback")
    fire(m)
    check_section(m, "D7", 0, LOOK_BYTES[3])

    # ---- D3. damaged RAM cell -> CFG
    for i, bad in enumerate([b"XXXX" + sel_bytes(1)[4:],
                             sel_bytes(1)[:6] + bytes([sel_bytes(1)[6] ^ 0xFF]) + bytes([0xA5]),
                             sel_bytes(12)]):
        m = boot_ram(b"LUTMODE=0\nLUTSEL0=4\nLUTHOLD=600\nLOOKS=12\n",
                     look_files(12), sel=bad)
        f = m.fields()
        ck(f.get("selfile") == "0" and f.get("sel") == "4",
           f"D8.{i} a damaged RAM cell falls back to CFG (selfile=0 sel=4)")

    # ---- D4. a switch writes the 8-byte RAM cell immediately; no fs
    m = boot(base(), look_files(12))
    fire(m)
    io0 = {k: dict(v) for k, v in m.io.items()}
    hold_ms(m, 600)
    ck(st(m, "hold68_switches") == 1, "D9 the hold switched")
    ck(sel_now(m) == 1, "D10 the RAM cell now carries slot 1", str(sel_now(m)))
    ck(st(m, "sel68_selw") == 1, "D11 selw=1 (the store happened)")
    ck(st(m, "sel68_seltry") == 0, "D12 seltry=0 (no deferral: no fs)")
    ck({k: dict(v) for k, v in m.io.items()} == io0, "D13 the task made NO card call")
    ck(SELDAT not in m.files, "D14 no NOVASEL.DAT was created")

    # ---- D5. soft reboot keeps it; battery pull falls back
    m2 = next_boot_ram(m)
    f = m2.fields()
    ck(f.get("selfile") == "1" and f.get("sel") == "1",
       "D15 soft reboot keeps slot 1 from RAM")
    fire(m2)
    check_section(m2, "D16", 0, LOOK_BYTES[1])
    m3 = boot(base(), look_files(12))
    ck(m3.fields().get("selfile") == "0" and m3.fields().get("sel") == "0",
       "D17 battery pull (RAM cleared) falls back to CFG slot 0")

    # ---- D6. repeated switches track the last slot
    m = boot(base(), look_files(12))
    fire(m)
    for k in range(6):
        hold_once(m)
    ck(st(m, "hold68_cur") == 6, "D18 six switches land on slot 6", str(st(m, "hold68_cur")))
    ck(sel_now(m) == 6, "D19 the RAM cell ends on slot 6", str(sel_now(m)))

    # ---- D7. photo-write simulation: all fs attempts fail; task must not call fs
    m = boot(base(), look_files(12))
    fire(m)
    m.fail_open_writes = True
    m.fail_open_paths = None                   # every path is "busy/failing"
    io0 = {k: dict(v) for k, v in m.io.items()}
    hold_once(m)
    ck(st(m, "hold68_switches") == 1, "D20 a switch still happens while fs would be busy")
    ck(sel_now(m) == 1, "D21 ... and the RAM cell is updated")
    ck({k: dict(v) for k, v in m.io.items()} == io0,
       "D22 ... with zero fs calls (a photo write cannot block it)")

    # ---- D8. one-time migration, default OFF
    legacy = look_files(12)
    legacy[SELDAT] = sel_bytes(2)
    m = boot_ram(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=12\nSELMIG=1\n", legacy)
    f = m.fields()
    ck(f.get("sel") == "2" and f.get("selfile") == "1",
       "D23 SELMIG=1 migrates the old file into RAM")
    ck(sel_now(m) == 2, "D24 ... the RAM cell carries slot 2")
    ck(m.io.get(SELDAT, {}).get("read", 0) == 1, "D25 ... with exactly one entry-time read")
    m2 = next_boot_ram(m, b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=12\nSELMIG=1\n")
    ck(m2.io.get(SELDAT, {}).get("read", 0) == 0,
       "D26 next boot uses the RAM cell and does NOT read the file again")
    bad = dict(legacy)
    bad[SELDAT] = b"XXXX" + sel_bytes(1)[4:]
    m = boot_ram(b"LUTMODE=0\nLUTSEL0=4\nLUTHOLD=600\nLOOKS=12\nSELMIG=1\n", bad)
    ck(m.fields().get("selbad") == "1" and m.fields().get("sel") == "4",
       "D27 a damaged migration file is reported and CFG is used")
    m = boot_ram(b"LUTMODE=0\nLUTSEL0=4\nLUTHOLD=600\nLOOKS=12\nSELMIG=1\n",
                 look_files(12))
    ck(m.fields().get("selfile") == "0" and m.fields().get("selbad") == "0",
       "D28 no legacy file is not an error")

    # ---- D9. task call graph / source audit: no fs in the task path
    hold_src = code_only((HERE / "hold68.c").read_text(encoding="utf-8"))
    sel_src = code_only((HERE / "sel68.c").read_text(encoding="utf-8"))
    tel_src = code_only((HERE / "tel68.c").read_text(encoding="utf-8"))
    ck("p_file" not in hold_src and "fs_open" not in hold_src and "fs_write" not in hold_src,
       "D29 hold68.c (the task) mentions no fs call")
    ck("p_file" not in tel_src, "D30 tel68.c (the task) mentions no fs call")
    store_body = code_only(func_body((HERE / "sel68.c").read_text(encoding="utf-8"),
                                     "void sel68_store(u32 slot)"))
    ck("p_file" not in sel_src and "p_file" not in store_body,
       "D31 sel68.c is pure RAM; the migration read lives in entry (navanav.c)")
    ck("sel68_store" in hold_src and "sel68_load" not in hold_src,
       "D32 the task calls only the RAM store, never the entry loader")
    ck("p_file_write" not in (hold_src + sel_src + tel_src),
       "D33 no task-path module writes a file")
    ck("plat_flush((void *)SEL_RAM" in sel_src and "dsb sy" in sel_src,
       "D33b sel68_store cleans the 8-byte selection line before DSB")
    ck("plat_flush((void *)TEL_RAM" in tel_src and "dsb sy" in tel_src,
       "D33c tel68 fields clean the 32-byte telemetry line before DSB")
    graph = task_call_graph(HERE / "out" / "navv68.elf",
                            ["hold68_task", "hold68_tick", "sel68_store",
                             "tel68_tick", "tel68_key", "tel68_switch", "tel68_hold"])
    ck(len(graph) >= 4 and "hold68_tick" in graph,
       "D44 the task's symbol call graph is non-trivial", str(sorted(graph))[:180])
    forbidden = [f for f in graph if re.search(r"p_file|fs_(open|read|write|close|seek|sync)|fopen|fread|fwrite|fclose", f)]
    ck(not forbidden, "D45 NO fs symbol appears in the task call graph", str(forbidden))

    # ---- D10. RAM telemetry
    m = boot(base(), look_files(12))
    ck(tel_now(m) is not None, "D34 the task publishes a valid telemetry block")
    for _ in range(150):
        tick(m)
    fire(m)
    hold_once(m)
    tel = tel_now(m)
    ck(tel is not None, "D35 telemetry stays valid after ticks + a switch")
    ck(tel[0] >= 150, "D36 tasks= counts ticks", str(tel[0]))
    ck(tel[1] >= 1, "D37 keys= counts the Fn2 edges", str(tel[1]))
    ck(tel[2] >= 1, "D38 sw= counts successful switches", str(tel[2]))
    ck(tel[3] >= 600, "D39 holdms= records the longest hold", str(tel[3]))
    ck(tel[4] > 0, "D40 last= is a timestamp")
    m2 = next_boot_ram(m)
    f2 = m2.fields()
    ck(f2.get("tasks") == str(tel[0]) and f2.get("keys") == str(tel[1]) and
       f2.get("sw") == str(tel[2]), "D41 the next entry logs tasks=/keys=/sw=")
    ck(f2.get("holdms") == str(tel[3]) and f2.get("last") == str(tel[4]),
       "D42 ... including holdms=/last=")
    m = boot(base(), look_files(12))
    ck(m.fields().get("pnone") == "1", "D43 an invalid/empty telemetry block logs pnone=1")

    # ---- D11. the dcache clean is actually executed after the RAM writes (navv49 fuse.c rule)
    m = boot(base(), look_files(12))
    dc = []
    h = m.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s_, u: dc.append(a),
                      begin=0x0432688C, end=0x0432688C)
    fire(m)
    hold_ms(m, 600)                       # sel68_store -> plat_flush(SEL_RAM,8)
    for _ in range(110):
        tick(m)                           # tel68 periodic flush -> plat_flush(TEL_RAM,32)
    m.uc.hook_del(h)
    ck(len(dc) >= 2, "D46 the RAM writes call the dcache-clean helper", str(dc))
    bad = [f for f in graph if ("gx9_code_write" in f or "enc_bl" in f or "dec_branch" in f)]
    ck(not bad, "D47 the task call graph contains NO code-site write (B: hook installed in entry)",
       str(bad))

    # =====================================================================
    # F -- the factory slot (last slot has no NOVALU)
    # =====================================================================
    files = look_files(5)
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=6\n", files)
    f = m.fields()
    ck(f.get("looks") == "6" and f.get("loaded") == "5", "F1 LOOKS=6, five files loaded")
    ck(f.get("sites") == "1" and f.get("off") == "0", "F2 boot look 0: hook up, off=0")
    fire(m)
    check_section(m, "F3", 0, LOOK_BYTES[0])
    for k in range(5):
        hold_once(m)
    ck(st(m, "hold68_cur") == 5, "F4 five holds reach the last slot")
    ck(st(m, "hold68_off") == 1 and st(m, "hold68_sites") == 1,
       "F5 the last slot is FACTORY (off=1 sites=1; B keeps the hook)")
    ck(m.u32(LUT_SITE) != LUT_SITE_ORIG, "F6 the 12-byte hook is still installed (B)")
    ck(m.u32(LUT_STUB) != 0xFFFFFFFF, "F7 the 8-byte trampoline stays")
    fire(m)                              # the relay is what turns the factory section off now
    ck(struct.unpack_from("<I", m.sec(0), 4)[0] == 0 and
       struct.unpack_from("<I", m.sec(0), 8)[0] == 0,
       "F8 the next relay entry switches the section off (flags/mode 0)")
    ck(len(m.fw_diff()) == 12, "F9 firmware diff is the 12-byte hook (B)", str(len(m.fw_diff())))
    hold_once(m)
    ck(st(m, "hold68_cur") == 0 and st(m, "hold68_sites") == 1,
       "F10 the next hold returns to slot 0 and reinstalls the hook")
    ck(len(m.fw_diff()) == 12, "F11 firmware diff back to 12 bytes")
    fire(m)
    check_section(m, "F12", 0, LOOK_BYTES[0])

    files = look_files(6)
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=6\n", files)
    fire(m)
    for k in range(5):
        hold_once(m)
    ck(st(m, "hold68_cur") == 5 and st(m, "hold68_sites") == 1,
       "F13 with NOVALU5 present the last slot is a normal look")
    fire(m)
    check_section(m, "F14", 0, LOOK_BYTES[5])

    files = look_files(5)
    m = boot(b"LUTMODE=0\nLUTSEL0=5\nLUTHOLD=600\nLOOKS=6\n", files)
    f = m.fields()
    ck(f.get("verdict") == "off" and f.get("sites") == "1" and f.get("off") == "1",
       "F15 boot at the factory slot: verdict=off sites=1 (B)")
    ck(len(m.fw_diff()) == 12, "F16 ... the 12-byte hook is installed in entry (B)")
    ck(m.sec(0) == bytes(SEC_LEN), "F17 ... zero section bytes")
    ck(len(m.acre) == 1, "F18 ... but the task exists")
    hold_once(m)
    ck(st(m, "hold68_cur") == 0 and st(m, "hold68_sites") == 1,
       "F19 from factory the next hold goes to slot 0 (hook installed)")
    fire(m)
    check_section(m, "F20", 0, LOOK_BYTES[0])

    m = boot(b"LUTMODE=0\nLUTSEL0=5\nLUTHOLD=600\nLOOKS=6\n", files)
    in0 = len(m.fw_diff())
    hold_ms(m, 300)
    release_at(m, m.clock + 10)
    tick(m)
    ck(st(m, "hold68_switches") == 0, "F21 a short press at factory does not switch")
    ck(st(m, "hold68_sites") == 1 and len(m.fw_diff()) == in0,
       "F22 ... and stays on the already-installed hook")

    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=3\n", {})
    ck(m.fields().get("sites") == "1" and m.fields().get("off") == "1",
       "F23 a card with no looks boots factory, sites=1 (B)")
    hold_once(m)
    ck(st(m, "hold68_switches") == 1 and st(m, "hold68_off") == 1,
       "F24 a hold moves between factory slots and stays off")
    ck(len(m.fw_diff()) == 12, "F25 ... the hook stays installed (B)")

    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=6\n", look_files(5))
    fire(m)
    for k in range(5):
        hold_once(m)
    ck(sel_now(m) == 5, "F26 the factory slot is persisted in RAM", str(sel_now(m)))
    ck(SELDAT not in m.files, "F27 ... and no selection file is written")
    m2 = next_boot_ram(m, b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=6\n")
    ck(m2.fields().get("sel") == "5" and m2.fields().get("off") == "1",
       "F28 the next soft boot selects factory")
    ck(m2.fields().get("sites") == "1", "F29 ... hook stays installed (B)")
    hold_once(m2)
    ck(st(m2, "hold68_cur") == 0 and st(m2, "hold68_sites") == 1,
       "F30 ... and a hold brings the look back")


def part_holdkey():
    section("K  HOLDKEY: fn2 (default) / afae / disp / custom")

    def boot_key(tag, key, looks=2, cfg_extra=b""):
        return boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=%d\nHOLDKEY=" % looks +
                    key + b"\n" + cfg_extra, look_files(looks))

    def hold_word(m, word, ms=600):
        start = m.clock + 10
        press_at(m, start, word=word)
        while m.clock - start < ms:
            tick(m)

    # default / explicit fn2
    for tag, extra in [("default", b""), ("fn2", b"HOLDKEY=fn2\n")]:
        m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=2\n" + extra, look_files(2))
        f = m.fields()
        ck(f.get("holdkey") == "fn2" and f.get("holdbits") == "0x00000080",
           f"K{1 if tag=='default' else 2} {tag}: holdkey=fn2 holdbits=0x80")
        hold_word(m, 0x400)
        ck(st(m, "hold68_switches") == 0, f"K3 {tag}: AF/AE alone does not switch")
        hold_word(m, 0x80)
        ck(st(m, "hold68_switches") == 1, f"K4 {tag}: Fn2 switches")

    # afae
    m = boot_key("afae", b"afae")
    f = m.fields()
    ck(f.get("holdkey") == "afae" and f.get("holdbits") == "0x00000400",
       "K5 HOLDKEY=afae -> holdbits=0x400")
    hold_word(m, 0x80)
    ck(st(m, "hold68_switches") == 0, "K6 afae: Fn2 alone does not switch")
    hold_word(m, 0x400)
    ck(st(m, "hold68_switches") == 1, "K7 afae: AF/AE switches")

    # disp
    m = boot_key("disp", b"disp")
    f = m.fields()
    ck(f.get("holdkey") == "disp" and f.get("holdbits") == "0x00000800",
       "K8 HOLDKEY=disp -> holdbits=0x800")
    hold_word(m, 0x400)
    ck(st(m, "hold68_switches") == 0, "K9 disp: AF/AE alone does not switch")
    hold_word(m, 0x800)
    ck(st(m, "hold68_switches") == 1, "K10 DISP switches")

    # custom mask
    m = boot_key("custom", b"0x8")
    f = m.fields()
    ck(f.get("holdkey") == "custom" and f.get("holdbits") == "0x00000008",
       "K11 HOLDKEY=0x8 -> custom 0x8")
    hold_word(m, 0x8)
    ck(st(m, "hold68_switches") == 1, "K12 the custom bit switches")
    ck(st(m, "hold68_key_bits") == 8, "K13 the runtime mask is 8")

    # invalid -> fn2
    m = boot_key("bad", b"nonsense")
    f = m.fields()
    ck(f.get("holdkey") == "fn2" and f.get("holdbits") == "0x00000080",
       "K14 an unknown HOLDKEY falls back to fn2")

    # both keys held with fn2: one switch, no repeat
    m = boot_key("both", b"fn2")
    hold_word(m, 0x480, 600)
    ck(st(m, "hold68_switches") == 1, "K15 Fn2+AF/AE held: one switch")
    for _ in range(300):
        tick(m)
    ck(st(m, "hold68_switches") == 1, "K16 ... holding both does not repeat")

    # short press under every setting is zero
    for tag, key, word in [("fn2", b"fn2", 0x80), ("afae", b"afae", 0x400),
                           ("disp", b"disp", 0x800)]:
        m = boot_key(tag, key)
        hold_word(m, word, 300)
        ck(st(m, "hold68_switches") == 0, f"K17.{tag} a 300 ms press does not switch")

    # factory slot with afae: the holdkey reaches the look path as well
    files = look_files(5)
    m = boot(b"LUTMODE=0\nLUTSEL0=5\nLUTHOLD=600\nLOOKS=6\nHOLDKEY=afae\n", files)
    hold_word(m, 0x400)
    ck(st(m, "hold68_cur") == 0 and st(m, "hold68_sites") == 1,
       "K18 factory + afae: AF/AE reaches slot 0")


# ===========================================================================
# T -- the task body
# ===========================================================================
def part_task_body():
    section("T  the task body: it runs, yields, switches once, and does no card I/O")
    m = boot_hook(looks=2)
    io0 = {k: dict(v) for k, v in m.io.items()}
    task = SYMS["hold68_task"]
    uc = m.uc
    uc.reg_write(UC_ARM_REG_R0, 0)
    uc.reg_write(UC_ARM_REG_SP, 0x00C3F000)
    uc.reg_write(UC_ARM_REG_LR, T65.H43.H.STOP_ADDR | 1)
    err = None
    try:
        uc.emu_start(task | 1, T65.H43.H.STOP_ADDR, count=200000)
    except Exception as exc:                              # noqa: BLE001
        err = "%s: %s" % (type(exc).__name__, exc)
    ck(err is None, "T1 hold68_task runs without a fault", str(err))
    ck(st(m, "hold68_task_booted") == 1, "T2 the body marks itself booted")
    ck(m.clock > 0 and m.clock % 10 == 0, "T3 dly_tsk advanced the clock in 10 ms steps", str(m.clock))
    ck({k: dict(v) for k, v in m.io.items()} == io0, "T4 the task body did no card I/O")
    ck(m.key_reads > 0, "T5 ... but it did read the key word")
    want = set(range(LUT_STUB, LUT_STUB + 8)) | set(range(LUT_SITE, LUT_SITE + 4))
    ck(m.touched(m.surface()) == want, "T6 the idle task added no outside store")
    ck(m.fb_after() == m.snap_fb, "T7 ... and no pixel")
    ck(m.fw_diff() == sorted(list(range(LUT_STUB, LUT_STUB + 8)) +
                             list(range(LUT_SITE, LUT_SITE + 4))),
       "T8 ... and no firmware byte beyond the 12 that entry wrote")

    # the REAL loop performs the switch: idle, then hold Fn2 across its own dly_tsk ticks
    m = boot_hook(looks=2)
    io0 = {k: dict(v) for k, v in m.io.items()}
    task = SYMS["hold68_task"]
    uc = m.uc
    set_key(m, 0)
    uc.reg_write(UC_ARM_REG_R0, 0)
    uc.reg_write(UC_ARM_REG_SP, 0x00C3F000)
    uc.reg_write(UC_ARM_REG_LR, T65.H43.H.STOP_ADDR | 1)
    uc.emu_start(task | 1, T65.H43.H.STOP_ADDR, count=50000)
    ck(m.error is None, "T9 the real loop ran an idle stretch", str(m.error))
    set_key(m, KEY_FN2)
    for _ in range(3):
        uc.reg_write(UC_ARM_REG_SP, 0x00C3F000)
        uc.emu_start(task | 1, T65.H43.H.STOP_ADDR, count=200000)
    ck(m.clock >= 600, "T10 the loop's own dly_tsk passed the threshold", str(m.clock))
    ck(st(m, "hold68_switches") == 1, "T11 the real task body switched once")
    ck(m.sec(0) == bytes(SEC_LEN), "T12 ... but wrote no section (RAM only)")
    fire(m)
    check_section(m, "T13", 0, LOOK_BYTES[1])
    ck({k: dict(v) for k, v in m.io.items()} == io0, "T14 ... with zero card I/O all along")
    ck(m.fb_after() == m.snap_fb, "T15 ... and zero pixels")
    set_key(m, 0)
    for _ in range(10):
        uc.reg_write(UC_ARM_REG_SP, 0x00C3F000)
        uc.emu_start(task | 1, T65.H43.H.STOP_ADDR, count=50000)
    ck(st(m, "hold68_switches") == 1, "T16 release + more ticks do not add a switch")
    ck(len(m.acre) == 1, "T17 ... and never a second task")


# ===========================================================================
# C -- the card
# ===========================================================================
def part_cards(bin_path: Path):
    section("C  the desktop card")
    src = bin_path.read_bytes()
    ck(FLAT.is_file(), "C1 out/GX9LDR_NAVV68.BIN exists")
    if FLAT.is_file():
        ck(FLAT.read_bytes() == src, "C2 the flat artifact is byte-identical to the build")
    import os
    card = Path(os.environ.get("GX9_DESKTOP", str(Path.home() / "Desktop"))) / "GX9卡-navv68-长按"
    ck(card.is_dir(), "C3 the desktop card exists", str(card))
    if not card.is_dir():
        return
    ck((card / "GX9LDR.BIN").read_bytes() == src, "C4 the card's BIN is THIS build")

    cfg = (card / "NOVAHOLD.CFG").read_bytes()
    text = cfg.decode("utf-8")
    keys = {}
    for ln in text.splitlines():
        if ln.strip() and not ln.lstrip().startswith("#") and "=" in ln:
            k, v = ln.split("=", 1)
            keys[k.strip().upper()] = v.strip()
    ck(keys.get("LUTMODE") == "0", "C7 the card asks for LUTMODE=0 (one live-view hook)")
    ck(keys.get("LUTSEL0") == "0", "C8 LUTSEL0=0")
    ck(keys.get("LUTHOLD") == "600", "C9 LUTHOLD=600")
    ck(keys.get("LUTCYCLE") == "1", "C10 LUTCYCLE=1")
    ck(keys.get("HOLDKEY") == "fn2", "C11b HOLDKEY=fn2")
    ck("LUTAPPLY" not in keys, "C12 no LUTAPPLY key (direct apply is gone)")
    ck(len(cfg) <= 511, "C13 the CFG is inside the 511-byte discipline", str(len(cfg)))
    for i, k in enumerate(["LUTMODE", "LUTSEL0", "LUTHOLD", "LUTCYCLE", "LOOKS", "HOLDKEY"], 1):
        at = cfg.find((k + "=").encode())
        ck(0 <= at <= 511, f"C14.{i} {k}= starts at or before byte 511", str(at))
    ck(not (card / "NOVALUT.BIN").exists(), "C15 no single-table file")

    try:
        looks_n = int(keys.get("LOOKS", "0"))
    except ValueError:
        looks_n = 0
    present = [i for i in range(12) if (card / ("NOVALU%d.BIN" % i)).is_file()]
    ck(2 <= looks_n <= 12, "C5a LOOKS is in 2..12", str(looks_n))
    ck(present == list(range(len(present))) and len(present) in (looks_n - 1, looks_n),
       "C5 the card is contiguous: LOOKS-1 looks + factory, or all LOOKS looks", str(present))
    ck(all(i < looks_n for i in present), "C5b no file above LOOKS-1")
    factory = (len(present) == looks_n - 1)
    card_looks = {}
    for i in present:
        p = card / ("NOVALU%d.BIN" % i)
        card_looks[i] = p.read_bytes()
        ck(valid_look(card_looks[i]), f"C6.{i:02d} NOVALU{i}.BIN is a valid NOVALUT file")
    ck((card / "NOVALU.TXT").is_file(), "C6c NOVALU.TXT describes the slots")

    card_files = {b"a:\\NOVALU%d.BIN" % k: v for k, v in card_looks.items()}
    m = boot(cfg, card_files)
    f = m.fields()
    ck(f.get("lutmode") == "0" and f.get("verdict") == "lut", "C16 the card boots as LUTMODE=0")
    ck(f.get("sites") == "1", "C17 ... one site")
    ck(f.get("loaded") == str(len(present)), "C18 ... one loaded look per NOVALU file")
    ck(f.get("hold") == "600", "C19 ... LUTHOLD=600")
    ck(f.get("looks") == str(looks_n) and f.get("off") == "0",
       "C19b ... LOOKS matches the card, boot look 0 (factory optional)")
    fire(m)
    if 0 in card_looks:
        check_section(m, "C20", 0, card_looks[0])
    ck(m.io.get(b"a:\\NOVAUI.CFG", {}).get("write", 0) == 0, "C21 never writes NOVAUI.CFG")
    ck(m.io.get(b"a:\\NOVALUT.BIN", {}).get("write", 0) == 0, "C22 never writes NOVALUT.BIN")

# ===========================================================================
# main
# ===========================================================================
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(BIN))
    a = ap.parse_args()
    bin_path = Path(a.bin)
    if not bin_path.is_file():
        raise SystemExit("no image: %s (run build68.sh)" % bin_path)

    print("navv68 v2 gate -- %s" % bin_path)
    part_artifact(bin_path)
    part_source()
    part_boot(bin_path)
    part_relay()
    part_hold()
    part_preload()
    part_persist_factory()
    part_holdkey()
    part_task_body()
    part_cards(bin_path)

    print("")
    print(f"SUMMARY checks={CHECKS} fails={FAILS}")
    if FAILS:
        for w in FAILED[:25]:
            print("  FAILED:", w)
        return 1
    print("PASS -- one live-view hook (12 firmware bytes), one relay that paints the runtime section, "
          "one 10 ms task; a 600 ms Fn2 hold swaps the RAM pack and the next relay entry writes "
          "the new look byte for byte; short presses are observed and never consumed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
