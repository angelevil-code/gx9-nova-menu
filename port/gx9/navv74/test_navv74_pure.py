#!/usr/bin/env python3
"""test_navv74_pure.py -- navv74's gate: ONE live-view hook, the long-press FSM inside the relay,
and NO KERNEL TASK ANYWHERE.

WHY THIS SUITE EXISTS (2026-12-14 hardware bisect)
--------------------------------------------------
Three cards, one variable:

    A  hook + 10 ms prio-125 task + section write    finder never loaded, then the camera froze
    C  hook + 10 ms task, no section write           the same failure
    B  hook only (NO acre_tsk at all)                Wi-Fi up, stable, no freeze

The task is the one different thing.  navv74 deletes it and moves the key FSM, the switch, the
selection store and the telemetry into the LUT apply relay, which the camera calls every frame.

WHAT THIS SUITE PROVES
  A  ARTIFACT     the sealed image verifies; NO acre_tsk / dly_tsk symbol, call target or literal;
                  the object set is the 14 build74.sh names; no direct section writer.
  S  SOURCE       one hook install; no task in any source; the key word is read exactly once (in
                  lut_relay.S); no fs call on the render path; the FSM's RAM is one module.
  B  BOOT         exactly 12 firmware bytes change; zero section bytes; zero key bytes; zero
                  pixels; log says sites=1 verdict=lut task=none fsm=relay.
  R  RELAY        the patched site paints the runtime section byte for byte (including a synthetic
                  pointer); the write-once fast path skips an identical frame; the relay's FSM is
                  present and constant-time (no push/pop/bl, no r4-r11, no sp).
  H  HOLD         100 relay frames at 30 fps: press + hold switches ONCE at the first frame whose
                  wall-clock age reaches 600 ms (frame 19 = 627 ms); 2 s of holding never repeats;
                  a short press does nothing; the switch paints the section on the SAME frame.
  G  GAP          5 s with NO relay call: no crash, key state resets on the next frame, a fresh
                  press works; a hold that spans the gap fires on the first frame after it.
  P  PRELOAD      LOOKS / LUTSEL / LUTSEL0 / LUTHOLD / missing and damaged slots / distinct sigs.
  D  PERSIST      the selection record is written (3 stores + 1 line clean), survives a soft
                  reboot, and is validated by the next entry; the factory slot still works.
  K  HOLDKEY      fn2 / afae / disp / custom / fallback.
  N  DIFF         symbol-level diff against navv68: the eight untouched objects are byte-identical;
                  every removed function is the task/FSM of navv68; the new ones are hold74's.
  C  CARD         the desktop card carries THIS build, the looks, and LUTMODE=0.

NOT CLAIMED: nothing here ran on a camera.  The hook/relay half is navv65's hardware-proven shape;
the FSM-in-relay half is offline only.  Every "the picture changes" statement is a bench question.

usage: python -B test_navv74_pure.py [--bin out/navv74.sealed.bin]
exit 0 = every assertion passed; SUMMARY counts them.
"""
from __future__ import annotations

import argparse
import re
import struct
import subprocess
import sys
import zlib
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "navv65"))
sys.path.insert(0, str(HERE))

import test_navv65_pure as T65                            # noqa: E402  (machine + section oracle)
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE       # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,   # noqa: E402
                               UC_ARM_REG_R0, UC_ARM_REG_SP)

# --------------------------------------------------------------------------- constants
BIN = HERE / "out" / "navv74.sealed.bin"
T65.BIN = BIN
FLAT = ROOT / "out" / "GX9LDR_NAVV74.BIN"
HERE_NM = HERE / "out" / "navanav.nm.txt"
HERE_DIS = HERE / "out" / "navanav.disasm.txt"
NAVV68 = HERE.parent / "navv68"

PAYLOAD_WIN = (0x00A13000, 0x00B13000)
PAYLOAD_MEM = (0x00A00000, 0x00C40000)

LUT_SITE = 0x0403F31E
LUT_SITE2 = 0x0403F7B6
LUT_SITE_ORIG = 0xFB37F7FF
LUT_SITE2_ORIG = 0xB8EBF7FF
LUT_SITE_CONT = 0x0403F322
LUT_ALT_LR = 0x0403E07A
LUT_STUB = 0x03E9F0EC
LUT_APPLY = 0x0403E990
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
SEL_MAGIC = 0x3153564E
KEY_FN2 = 0x80
ACRE_TSK = 0x03FC2820
DLY_TSK = 0x041B2F34
TICK_FN = 0x04079CE8
TICK_LIT = 0x04079CFC
TICK_CELL = 0x05ED1BF4
TICK_PAGE = 0x05ED1000
FRAME_MS = 33                       # ~30 fps, the premise of the new sampling rate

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


# --------------------------------------------------------------------------- source helpers
def load_syms() -> dict:
    out = {}
    for ln in HERE_NM.read_text(encoding="utf-8", errors="replace").splitlines():
        p = ln.split()
        if len(p) == 3 and p[1] in "TtBbDdRrWw":
            out[p[2]] = int(p[0], 16)
    return out


SYMS = load_syms()


def load_syms_at(nm_path: Path) -> dict:
    out = {}
    if not nm_path.is_file():
        return out
    for ln in nm_path.read_text(encoding="utf-8", errors="replace").splitlines():
        p = ln.split()
        if len(p) == 3 and p[1] in "TtBbDdRrWwUu":
            out[p[2]] = int(p[0], 16) if p[1] not in "Uu" else -1
    return out


def code_only(text: str) -> str:
    """strip // and /* */ comments (keeping string literals) -- assertions about code, not prose."""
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
    """the {...} body of one C function, by its declaration text."""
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


def asm_code_only(text: str) -> str:
    """strip an ARM assembler file down to instructions: @-comments (whole-line and trailing),
    // and /* */ -- the relay's header prose must never satisfy a code assertion."""
    out = []
    for raw in text.splitlines():
        line = raw
        # trailing/whole-line @ comment (the GX9 relay uses @; no string literals exist in it)
        at = line.find("@")
        if at >= 0:
            line = line[:at]
        out.append(line)
    txt = "\n".join(out)
    txt = re.sub(r"/\*.*?\*/", "", txt, flags=re.S)
    txt = re.sub(r"//[^\n]*", "", txt)
    return txt


def disasm_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


DIS = disasm_text(HERE_DIS)


def func_body_asm(name: str) -> str:
    """the disassembly lines of one function, WITHOUT the literal-pool dump after its last
    instruction is included as prose -- the pool is part of the section and is returned too."""
    lines = DIS.splitlines()
    start = None
    for i, l in enumerate(lines):
        if re.match(r"^[0-9a-f]+ <%s>:$" % re.escape(name), l.strip()):
            start = i
            break
    if start is None:
        return ""
    body = []
    for l in lines[start:]:
        if body and re.match(r"^[0-9a-f]+ <[^>]+>:$", l.strip()):
            break
        body.append(l)
    return "\n".join(body)


RELAY = func_body_asm("lut3d_relay")


def relay_insns() -> list[tuple[int, str]]:
    out = []
    for l in RELAY.splitlines():
        m = re.match(r"^\s*([0-9a-f]+):\s+(?:[0-9a-f ]+)\t(.*)$", l)
        if m:
            out.append((int(m.group(1), 16), m.group(2).strip()))
    return out


RELAY_INS = relay_insns()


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
    except Exception:                                      # noqa: BLE001
        return None


def tel_now(m):
    try:
        d = bytes(m.rd(TEL_RAM, 32))
    except Exception:                                      # noqa: BLE001
        return None
    if struct.unpack_from("<I", d, 0)[0] != TEL_MAGIC:
        return None
    return struct.unpack_from("<5I", d, 4)


def valid_look(data: bytes) -> bool:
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
class M74(T65.M):
    """navv65's machine + navv74's time base.

    The relay cannot call sys_ticks() (a `bl` would overwrite LR, which must survive for the tail
    call to apply), so it READS the counter cell sys_ticks() itself reads.  This machine therefore:
      * plants the real sys_ticks() bytes from out/gx9_dec/03_program.bin at 0x04079CE8 (so entry's
        fail-closed validation of the three words is checked against the actual firmware dump),
      * maps the counter cell's page and writes m.clock into it before every fire()."""

    def __init__(self, cfg, files=None, plant=None, **kw):
        super().__init__(cfg, files, plant, **kw)
        prog = T65.PROG.read_bytes()
        off = TICK_FN - T65.PROG_BASE
        self.uc.mem_write(TICK_FN, prog[off:off + 0x18])
        try:
            self.uc.mem_map(TICK_PAGE, 0x1000)
        except Exception:                                  # noqa: BLE001 -- already mapped
            pass
        self.uc.mem_write(TICK_PAGE, bytes(0x1000))
        self.uc.mem_write(TICK_CELL, struct.pack("<I", 0))
        # the planted sys_ticks words are the MODEL of the firmware, not a payload store: re-take
        # the snapshot so fw_diff() keeps meaning "what the payload changed".
        self.snap_fw = self.rd(FW0, FW1 - FW0)

    def tick_sync(self):
        self.uc.mem_write(TICK_CELL, struct.pack("<I", self.clock & 0xFFFFFFFF))

    def fire(self, sec, cont=LUT_SITE_CONT):
        self.tick_sync()
        super().fire(sec, cont)


def boot(cfg: bytes, files=None, plant=None):
    m = M74(cfg, files, plant)
    m.watch()
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def boot_hook(cfg_extra=b"", looks=12, files=None, **kw):
    cfg = (b"LUTMODE=0\nLUTHOLD=600\nLUTCYCLE=1\nLOOKS=%d\n" % looks) + cfg_extra
    f = look_files(looks) if files is None else files
    return boot(cfg, f, **kw)


def boot_ram(cfg, files=None, sel=None, tel=None):
    plant = {}
    if sel is not None:
        plant[SEL_RAM] = sel
    if tel is not None:
        plant[TEL_RAM] = tel
    return boot(cfg, files, plant=plant)


SER_ADDR = SYMS.get("g_lut3d_live_serial", 0)
FACT_ADDR = SYMS.get("g_lut3d_factory", 0)


def live_serial(m):
    return m.u32(SER_ADDR) if SER_ADDR else 0


def live_pack(m):
    return m.u32(SYMS["g_lut3d_live_pack"]) if "g_lut3d_live_pack" in SYMS else 0


def st(m, name):
    return T65.H43.call(m, SYMS, name)


def g8(m, name):
    """read a u8 global of the payload by symbol name."""
    return m.rd(SYMS[name], 1)[0]


def g32(m, name):
    """read a u32 global of the payload by symbol name."""
    return m.u32(SYMS[name])


def set_key(m, word: int):
    m.uc.mem_write(KEY_WORD, struct.pack("<I", word))


def frame(m, key=None, dt=FRAME_MS, sec=None):
    """ONE live-view apply: advance the wall clock, set the key word, run the patched site."""
    if key is not None:
        set_key(m, key)
    m.clock += dt
    m.fire(SEC[0] if sec is None else sec)


def press(m, word=KEY_FN2):
    set_key(m, word)
    m.clock += FRAME_MS
    m.fire(SEC[0])
    return m.clock


def release(m):
    frame(m, 0)


def fly(m, n, word=KEY_FN2, dt=FRAME_MS):
    for _ in range(n):
        frame(m, word, dt=dt)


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


def check_hook_bytes(m, tag, relay_addr):
    site = m.u32(LUT_SITE)
    stub = m.rd(LUT_STUB, 8)
    word = struct.unpack("<I", stub[0:4])[0]
    lit = struct.unpack("<I", stub[4:8])[0]
    ck(word == 0xF000F8DF, f"{tag} the trampoline is ldr.w pc,[pc,#0]")
    ck(lit == relay_addr | 1, f"{tag} its literal is lut3d_relay|1", hex(lit))
    w = site.to_bytes(4, "little")
    h1 = struct.unpack("<H", w[0:2])[0]
    h2 = struct.unpack("<H", w[2:4])[0]
    sbit = (h1 >> 10) & 1
    j1 = (h2 >> 13) & 1
    j2 = (h2 >> 11) & 1
    i1 = 1 ^ (j1 ^ sbit)
    i2 = 1 ^ (j2 ^ sbit)
    o = (sbit << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    if o & 0x01000000:
        o -= 0x02000000
    tgt = (LUT_SITE + 4 + o) & 0xFFFFFFFF
    ck(tgt == LUT_STUB, f"{tag} the site's BL really decodes to the trampoline", hex(tgt))


# ===========================================================================
# A -- the artifact
# ===========================================================================
def part_artifact(bin_path: Path):
    section("A  the artifact: hook + relay + no task, and no kernel-create call anywhere")
    data = bin_path.read_bytes()
    ck(data[:4] == b"GXLD", "A1 the file starts with the GXLD magic")
    ck(SYMS.get("entry") == 0x00A13010, "A1b entry is at base+0x10 (navv50's fall-through form)")
    size_word = struct.unpack_from("<I", data, 4)[0]
    ck(size_word == len(data) - 40, "A2 the size word counts the image, not the trailer")
    ck(len(data) <= 1048576, "A3 the file is inside the loader's 1 MiB cap", str(len(data)))
    ck(data[-40:-36] == b"GX9S", "A4 the trailer magic is GX9S")
    seal = ROOT / "kit" / "payload_seal.py"
    if seal.is_file():
        r = subprocess.run([sys.executable, "-B", str(seal), "verify", str(bin_path)],
                           capture_output=True, text=True)
        ck(r.returncode == 0, "A5 payload_seal.py verify accepts the image",
           (r.stdout + r.stderr).strip().splitlines()[-1] if (r.stdout or r.stderr) else "")
    else:
        ck(False, "A5 payload_seal.py exists")

    # ---- THE HARD ASSERTION: no acre_tsk, no dly_tsk, by symbol, by call target, by literal ----
    nm = HERE_NM.read_text(encoding="utf-8", errors="replace")
    sym_names = {ln.split()[2] for ln in nm.splitlines() if len(ln.split()) >= 3}
    ck("acre_tsk" not in sym_names, "A6 no acre_tsk symbol in the linked image")
    ck("dly_tsk" not in sym_names, "A7 no dly_tsk symbol in the linked image")
    ck(not any(s.startswith("hold68_") for s in sym_names),
       "A8 no hold68_* symbol survives (the task module is gone)")
    ck(not any(s in sym_names for s in ("g_task_id", "g_acre_rc", "g_stack", "g_ct")),
       "A9 no task TCB / stack / id object survives")
    ck(not re.search(r"\b(bl|blx)\b.*<acre_tsk>|\b(bl|blx)\b.*<dly_tsk>", DIS),
       "A10 no bl/blx to acre_tsk or dly_tsk in the linked disassembly")
    for i, (name, addr) in enumerate((("acre_tsk", ACRE_TSK), ("dly_tsk", DLY_TSK)), 1):
        pat = struct.pack("<I", addr)
        ck(data.count(pat) == 0 and data.count(struct.pack("<I", addr | 1)) == 0,
           f"A11.{i} the image carries no {name} literal (0x{addr:08X})")
    ck(struct.pack("<I", ACRE_TSK) not in data and struct.pack("<I", ACRE_TSK | 1) not in data,
       "A12 no kernel-task-create address appears even as data")

    srcs = sorted(p.name for p in HERE.glob("*.c"))
    ck(srcs == ["hold74.c", "lut3d_lite.c", "lut9.c", "lut_cfg.c", "lut_hook.c",
                "lut_str.c", "navanav.c", "plat_gx9.c", "sel68.c", "smp_sync.c", "tel68.c"],
       "A13 the directory holds exactly eleven C files", str(srcs))
    asm = sorted(p.name for p in HERE.glob("*.S"))
    ck(asm == ["lut_relay.S", "smp_sync.S"], "A14 exactly two assembly files: relay + smp", str(asm))
    ck(not (HERE / "hold68.c").exists() and not (HERE / "hold68.h").exists(),
       "A15 the navv68 task module is not in the tree")
    build = (HERE / "build74.sh").read_text(encoding="utf-8")
    for i, o in enumerate(["navanav.o", "hold74.o", "sel68.o", "tel68.o", "lut_hook.o", "lut_relay.o",
                           "lut3d_lite.o", "lut9.o", "lut_str.o", "lut_cfg.o", "smp_sync.o",
                           "smp_sync_asm.o", "plat_gx9.o", "payload_verify.o"], 1):
        ck(o in build, f"A16.{i:02d} build74.sh links {o}")
    ck("hold68.o" not in build and "hold68.c" not in build, "A17 the link has no hold68 object")
    ck("--no-undefined" in build, "A18 the link is --no-undefined")

    for i, s in enumerate(["hold74_config", "hold74_preload", "hold74_prepare", "hold74_start",
                           "lut3d_ram_init", "lut3d_look_preload", "lut3d_live_serial_prepare",
                           "lut3d_hook_install", "lut3d_relay", "sel68_load", "sel68_cell_word1",
                           "tel68_entry_read", "gx9_code_write", "guard_ro", "entry"], 1):
        ck(s in SYMS, f"A19.{i:02d} the image contains {s}")
    for i, s in enumerate(["hold68_task", "hold68_start", "hold68_tick", "hold68_arm",
                           "hold68_apply_slot", "hold68_switch_next", "hold68_task_id",
                           "hold68_acre_rc", "hold68_task_booted", "acre_tsk", "dly_tsk",
                           "lut3d_menu_apply", "lut3d_look_apply", "lut3d_apply_packed",
                           "lut3d_init", "nav_key", "hook_swap", "ui_redraw"], 1):
        ck(s not in SYMS, f"A20.{i:02d} the image does NOT contain {s}")
    ck(b"NAVV74" in data, "A21 the image carries the NAVV74 banner")
    for i, s in enumerate([b"NAVV68", b"NAVV65", b"NAVV50"], 1):
        ck(s not in data, f"A22.{i} the image does not carry the old banner {s!r}")
    for i, s in enumerate([b"a:\\NOVAHOLD.CFG", b"a:\\NOVAHOLD.LOG", b"a:\\NOVALU"], 1):
        ck(s in data, f"A23.{i} the image carries {s!r}")

    size_txt = (HERE / "out" / "navanav.size.txt").read_text(encoding="utf-8")
    last = [ln for ln in size_txt.splitlines() if "navv74.elf" in ln][-1]
    bss = int(last.split()[2])
    # 12 packs moved from navv68's hold68 into navv74's hold74: the same 35 KiB
    ck(bss > 12 * 2916, "A24 .bss holds the twelve preloaded packs (>= 35 KiB)", str(bss))


# ===========================================================================
# S -- the source
# ===========================================================================
def part_source():
    section("S  the source: one hook, zero tasks, the FSM in the relay")
    nav = (HERE / "navanav.c").read_text(encoding="utf-8")
    hold = (HERE / "hold74.c").read_text(encoding="utf-8")
    holdh = (HERE / "hold74.h").read_text(encoding="utf-8")
    relay = (HERE / "lut_relay.S").read_text(encoding="utf-8")
    navcode, holdcode = code_only(nav), code_only(hold)
    relaycode = asm_code_only(relay)
    hookcode = code_only((HERE / "lut_hook.c").read_text(encoding="utf-8"))

    ck(navcode.count("lut3d_hook_install()") == 1 and holdcode.count("lut3d_hook_install") == 0 and
       hookcode.count("u32 lut3d_hook_install(void)") == 1,
       "S1 exactly ONE call to lut3d_hook_install (entry, both look and factory)")
    ck("lut3d_site2_enable(0u)" in navcode, "S2 the second LUT site is explicitly disabled")
    ck("lut3d_fast_enable(1u)" in navcode, "S3 the relay's write-once fast path is ON")
    ck("lut3d_relay_config(1u, 0u)" in navcode, "S4 the relay runs as engine, not probe")
    ck("lut3d_set_nonce(1u)" in navcode, "S5 the per-flight nonce is armed")
    ck("lut3d_live_serial_prepare" in holdcode, "S6 the preload builds the nonce'd serials")
    ck("lut3d_live_commit" not in holdcode and "lut3d_live_start" not in holdcode and
       "lut3d_live_stop" not in holdcode,
       "S7 the render path uses none of the navv68 live-commit helpers")
    ck("0x0738D028" not in navcode and "0x0739D888" not in navcode and
       "0x0738D028" not in holdcode,
       "S8 no hard-coded LUT image base in the C")

    # ---- NO TASK: every spelling of the kernel task API is absent from the sources ----
    for i, w in enumerate(["acre_tsk", "dly_tsk", "slp_tsk", "wup_tsk", "T_CTSK", "HOLD_PRIO",
                           "HOLD_STACK", "itskpri", "stksz"], 1):
        ck(w not in navcode and w not in holdcode and w not in relaycode,
           f"S9.{i:02d} no '{w}' in navanav.c / hold74.c / lut_relay.S")
    ck("HOLD_TICK_MS" not in holdh and "10u" not in holdh.split("HOLD74_TEL_PERIOD")[0][-80:],
       "S10 hold74.h defines no 10 ms tick period for a task")

    # ---- the key word: one reader, in the relay, read-only ----
    for i, w in enumerate(["p_poke8", "p_poke16", "p_poke32"], 1):
        ck(w not in holdcode, f"S11.{i} hold74.c never writes memory through {w}")
    ck("0x062191A8" in relaycode and "0x062191A8" not in holdcode,
       "S12 the key word is read in the relay and nowhere else")
    ck(relaycode.count("0x062191A8") == 1, "S13 one load site for the key word")
    ck(not re.search(r"\bstr[bh]?\b.*0x062191A8", relaycode),
       "S14 the relay never stores to the key word")

    # ---- the relay's hard constraints, from the source ----
    for i, w in enumerate([r"\bpush\b", r"\bpop\b", r"\bsp\b", r"\br4\b", r"\br5\b", r"\br6\b",
                           r"\br7\b", r"\br8\b", r"\br9\b", r"\br10\b", r"\br11\b",
                           r"\bbl\b", r"\bblx\b"], 1):
        ck(not re.search(w, relaycode), f"S15.{i:02d} lut_relay.S contains no {w}")
    ck("ldrexb" in relaycode and "strexb" in relaycode,
       "S16 the switch claim is one LDREX/STREX pair (one action per press, even on two cores)")
    ck(relaycode.count("mcr     p15, 0, r1, c7, c10, 1") == 3,
       "S17 exactly three DCCMVAC sites: selection, telemetry, factory section")
    ck("dsb     sy" in relaycode, "S18 each clean is followed by DSB")
    ck("0x05ED1BF4" in relaycode, "S19 the relay reads the firmware tick cell")
    ck("0x05ED1BF4" in holdh and "0x04079CFC" in holdh,
       "S20 hold74.h documents the tick cell and the literal that proves it")
    ck("tick_ok" in holdcode and "HOLD_WHY_TICK" in holdcode,
       "S21 entry validates sys_ticks() and refuses the flight if it moved (fail closed)")

    # ---- the switch is a pointer swap, not a 2916-byte copy in the render path ----
    ck("g_lut3d_live_pack" in relaycode and "g_lut3d_live_serial" in relaycode,
       "S22 the relay copies from the live pack pointer")
    ck(relaycode.count("2916") == 0, "S23 the relay has no 2 916-byte copy at switch time")
    ck("g_lut3d_repaint" in relaycode, "S24 a switch forces one repaint (fast path cannot hide it)")

    # ---- hold_run order ----
    run = func_body(nav, "static void hold_run(void)")
    ck(run.index("hold74_preload") < run.index("hold74_prepare"),
       "S25 preload (card I/O) -> prepare (RAM + tick validation)")
    ck(run.index("hold74_prepare") < run.index("lut3d_hook_install"),
       "S26 the live source is set BEFORE the hook can run")
    ck(run.index("lut3d_hook_install") < run.index("hold74_start"),
       "S27 the FSM is armed only after the 12-byte hook is installed")
    ck("hold74_start" in run and "acre_tsk" not in run, "S28 hold_run never creates a task")
    ck("lut3d_init()" not in run, "S29 hold_run does not call lut3d_init() (no NOVALUT/NOVAUI read)")
    ck("lut3d_ram_init" in run, "S30 ... it calls the RAM-only initialiser")

    entry = func_body(nav, "int entry(u32 status)")
    idx = [entry.index(x) for x in ["payload_verify(gx", "init_mem();", "guard_ro();",
                                     "cfg_load();", "hold_run();", "log_entry();"]]
    ck(idx == sorted(idx), "S31 entry order: verify -> init_mem -> guard -> cfg -> hold -> log")
    ck("acre_tsk" not in entry, "S32 entry creates no task")
    guard = func_body(nav, "static void guard_ro(void)")
    for i, w in enumerate(["gx9_code_write", "p_poke", "p_file_write", "acre_tsk"], 1):
        ck(w not in guard, f"S33.{i} guard_ro() contains no '{w}'")
    ck("p_peek32(site)" in guard, "S34 the guard still READS each site")

    ck("LUTSEL0" in navcode and "LUTHOLD" in navcode and "LUTCYCLE" in navcode and
       "LOOKS" in navcode and "HOLDKEY" in navcode and "SELMIG" in navcode,
       "S35 every documented card key is parsed")
    ck("cfg.lutmode != 0u" in navcode and "0xE0u" in navcode,
       "S36 LUTMODE other than 0/2 is refused")
    ck("HOLD_KEY_FN2" in holdh and "0x00000080u" in holdh and
       "HOLD_KEY_AFAE" in holdh and "0x00000400u" in holdh and
       "HOLD_KEY_DISP" in holdh and "0x00000800u" in holdh,
       "S37 the three configurable masks are named (Fn2/AF-AE/DISP)")
    ck("g_hold_lvl" in holdh and "g_hold_consumed" in holdh and "g_hold_armed" in holdh,
       "S38 the FSM state is one documented RAM contract shared with the relay")
    ck("g_hold_consumed" in relaycode and "g_hold_lvl" in relaycode,
       "S39 the relay owns the level/consumed latch")
    ck("g_hold_cycle" in relaycode, "S40 LUTCYCLE gates the switch in the relay")


# ===========================================================================
# B -- the boots
# ===========================================================================
def part_boot(bin_path: Path):
    section("B  the boots: 12 firmware bytes, ZERO section bytes, ZERO tasks")
    m = boot_hook()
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
    ck(f.get("arm") == "0x00", "B14 hold74_prepare returned LUT_OK")
    ck(f.get("off") == "0", "B15 off=0 (a look slot: the hook is up)")
    ck(f.get("site") == "0x0403F31E", "B16 the log names LUT_SITE")
    ck(f.get("stub") == "0x03E9F0EC", "B17 the log names the trampoline slot")
    ck(f.get("task") == "none", "B18 the log says task=none")
    ck(f.get("fsm") == "relay", "B19 the log says fsm=relay")
    ck(f.get("tick") == "0x05ED1BF4", "B20 the log names the tick cell the relay reads")
    ck(f.get("when") == "install", "B21 one install line")
    ck(m.log().count(b"\n") == 1, "B22 exactly one log line")
    check_boot_surface(m, "B23")
    check_hook_bytes(m, "B24", SYMS["lut3d_relay"])
    ck(m.u32(LUT_SITE2) == LUT_SITE2_ORIG, "B25 LUT_SITE2 is factory (one site)")
    ck(len(m.fw_diff()) == 12, "B26 exactly 12 firmware bytes changed", str(len(m.fw_diff())))
    ck(sorted(m.fw_diff()) == sorted(list(range(LUT_STUB, LUT_STUB + 8)) +
                                     list(range(LUT_SITE, LUT_SITE + 4))),
       "B27 ... and they are exactly the site + trampoline")
    ck(st(m, "lut3d_relay_frames") == 0, "B28 no relay entry before a firmware apply")
    ck(m.sec(0) == bytes(SEC_LEN) and m.sec(1) == bytes(SEC_LEN),
       "B29 both sections are still zero before the first apply")
    ck(st(m, "hold74_frames") == 0 and st(m, "hold74_switches") == 0,
       "B30 the FSM has run zero frames at boot")
    ck(m.key_reads == 0, "B31 the key word is not read at boot")
    tel = tel_now(m)
    ck(tel is not None, "B32 boot leaves a valid telemetry block")
    ck(tel is not None and tel[0] == 0, "B33 ... with frames=0", str(tel))
    ck(sel_now(m) is None, "B34 no selection record at a first boot")

    # ---- LUTMODE=2: nothing
    m = boot(b"LUTMODE=2\nLOOKS=12\n", look_files())
    f = m.fields()
    ck(f.get("verdict") == "none", "B35 LUTMODE=2 reports none")
    ck(m.fw_diff() == [] and m.surface() == [], "B36 ... no firmware and no outside store")
    ck(m.key_reads == 0, "B37 ... no key read")
    ck(m.io.get(b"a:\\NOVALU0.BIN", {}).get("read", 0) == 0, "B38 ... no look preload")

    # ---- LUTMODE=1 and 3: refused (the direct-write modes are deleted)
    for mode in (1, 3):
        m = boot(b"LUTMODE=%d\nLOOKS=12\n" % mode, look_files())
        f = m.fields()
        ck(f.get("verdict") == "refuse", f"B39.{mode} LUTMODE={mode} is refused")
        ck(f.get("why") == "0xE0", f"B40.{mode} ... why=0xE0")
        ck(m.fw_diff() == [] and m.surface() == [], f"B41.{mode} ... writes nothing")

    # ---- no keys at all: LUTMODE defaults to 0 (the delivery shape)
    m = boot(b"# a card with no keys\n", look_files())
    f = m.fields()
    ck(f.get("lutmode") == "0", "B42 an absent LUTMODE defaults to 0 (hook shape)")
    ck(f.get("lutsel0") == "0", "B43 LUTSEL0 defaults to 0")
    ck(f.get("hold") == "600", "B44 LUTHOLD defaults to 600")
    ck(f.get("looks") == "12", "B45 LOOKS defaults to 12")
    ck(f.get("verdict") == "lut", "B46 ... and the hook is installed")

    # ---- no look files at all: every slot is FACTORY, not a refusal
    m = boot(b"LUTMODE=0\nLOOKS=3\n", {})
    f = m.fields()
    ck(f.get("verdict") == "off" and f.get("off") == "1",
       "B47 no look loaded -> verdict=off (factory)")
    ck(f.get("sites") == "1", "B48 ... sites=1 (B: hook stays installed)")
    ck(len(m.fw_diff()) == 12, "B49 ... the 12-byte hook is still installed")
    ck(st(m, "hold74_off") == 1, "B50 ... and the relay's factory flag is set")
    frame(m, 0)
    ck(struct.unpack_from("<I", m.sec(0), 4)[0] == 0,
       "B51 the factory slot's first apply writes flags 0")
    ck(st(m, "lut3d_relay_apfix") == 1, "B52 ... via the fixed-image path (apfix=1)")

    # ---- a foreign site word: fail-closed, nothing written
    m = boot(b"LUTMODE=0\nLOOKS=12\n", look_files(), plant={LUT_SITE: b"\x00\x00\x00\x00"})
    f = m.fields()
    ck(f.get("verdict") == "refuse", "B53 a foreign LUT_SITE -> verdict=refuse")
    ck(f.get("arm") == "0x61", "B54 arm=0x61 (LUT_WHY_SITE)", f.get("arm", ""))
    ck(f.get("why") == "0xE2", "B55 why=0xE2 (install refused)")
    ck(m.fw_diff() == [], "B56 ... and the firmware window is untouched")
    ck(f.get("task") == "none", "B57 ... and still no task")

    # ---- sys_ticks moved: entry refuses BEFORE installing the hook (fail closed)
    m = M74(b"LUTMODE=0\nLOOKS=12\n", look_files())
    m.uc.mem_write(TICK_LIT, struct.pack("<I", 0x12345678))
    m.snap_fw = m.rd(FW0, FW1 - FW0)
    m.watch()
    m.entry()
    f = m.fields()
    ck(f.get("verdict") == "refuse", "B58 a moved sys_ticks literal -> refuse")
    ck(f.get("arm") == "0x95", "B59 arm=0x95 (HOLD_WHY_TICK)", f.get("arm", ""))
    ck(f.get("why") == "0xE3", "B60 why=0xE3 (prepare refused)")
    ck(m.fw_diff() == [], "B61 ... and no hook is installed")

    # ---- LUTB=1 from an old card is ignored, not obeyed
    m = boot(b"LUTMODE=0\nLUTB=1\nLOOKS=12\n", look_files())
    f = m.fields()
    ck(f.get("lutbign") == "1", "B62 LUTB=1 is logged as ignored")
    ck(m.u32(LUT_SITE2) == LUT_SITE2_ORIG, "B63 ... and LUT_SITE2 stays factory")
    ck(f.get("sites") == "1", "B64 ... still exactly one site")

    # ---- a damaged look among good ones
    bad = bytearray(LOOK_BYTES[1])
    bad[40] ^= 0xFF
    files = look_files()
    files[b"a:\\NOVALU1.BIN"] = bytes(bad)
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLOOKS=3\n", files)
    f = m.fields()
    ck(f.get("loaded") == "2", "B65 a damaged slot is skipped (2 of 3)")
    ck(f.get("lookmask") == "0x0005", "B66 the mask keeps slots 0 and 2")


# ===========================================================================
# R -- the relay
# ===========================================================================
def part_relay():
    section("R  the relay: paints the section the hook was GIVEN, byte for byte")

    # ---- the relay's shape, from the linked disassembly ----
    ck(len(RELAY_INS) > 150, "R1 the relay is one function of >150 instructions",
       str(len(RELAY_INS)))
    for i, pat in enumerate([r"\bpush\b", r"\bpop\b", r"\bbl\b", r"\bblx\b", r"\br4\b", r"\br5\b",
                             r"\br6\b", r"\br7\b", r"\br8\b", r"\br9\b", r"\br10\b", r"\br11\b",
                             r"\bsp\b"]):
        hits = [ln for _a, ln in RELAY_INS if re.search(pat, ln)]
        ck(not hits, f"R2.{i:02d} the linked relay has no {pat}", str(hits[:2]))
    ck(any("ldrexb" in l for _a, l in RELAY_INS), "R3 the action claim uses LDREX")
    ck(any("strexb" in l for _a, l in RELAY_INS), "R4 ... and STREX")
    ck(sum(1 for _a, l in RELAY_INS if "mcr" in l and "c7, c10" in l) == 3,
       "R5 three DCCMVAC instructions in the relay")
    ck("0x05ed1bf4" in RELAY.lower(), "R6 the tick cell is in the relay's literal pool")
    ck("0x062191a8" in RELAY.lower(), "R7 the key word is in the relay's literal pool")
    ck("0x00b2f100" in RELAY.lower(), "R8 the selection cell is in the relay's literal pool")
    ck("0x00b2f200" in RELAY.lower(), "R9 the telemetry block is in the relay's literal pool")

    # ---- runtime ----
    m = boot_hook(looks=2)
    ck(st(m, "lut3d_relay_frames") == 0, "R10 no relay entry yet")
    fire = SEC[0]
    frame(m, 0)
    check_section(m, "R11", 0, LOOK_BYTES[0])
    ck(len(m.applies) == 1, "R12 exactly one apply for one fire")

    m = boot_hook(looks=2)
    frame(m, 0)
    ck(len(m.applies) == 1, "R13 exactly one apply for one fire")
    ck(m.applies[0][0] == SEC[0], "R14 apply got the SAME section pointer the hook got")
    ck(m.applies[0][1] == (LUT_SITE_CONT | 1),
       "R15 apply's LR is the live-view continuation", hex(m.applies[0][1]))
    ck(m.applies[0][0] == SEC[0], "R16 apply saw the runtime pointer")
    ck(st(m, "lut3d_relay_frames") == 1, "R17 frames=1")
    ck(st(m, "lut3d_relay_writes") == 1, "R18 writes=1")
    ck(st(m, "lut3d_relay_skips") == 0, "R19 skips=0")

    # the second identical frame takes the write-once fast path
    frame(m, 0)
    ck(len(m.applies) == 2, "R20 the second frame still calls apply")
    ck(st(m, "lut3d_relay_writes") == 1, "R21 ... but the relay wrote no node twice")
    ck(st(m, "lut3d_relay_skips") == 1, "R22 ... skips=1")
    ck(sec_is(m, 0, LOOK_BYTES[0]), "R23 ... and the section is still look 0")

    # the relay must paint WHATEVER r0 is -- a synthetic runtime section inside the image window
    m = boot_hook(looks=2)
    synth = LUT_IMG0_BASE + 0x3000                  # 4-aligned, inside IMG0, NOT 0x0738D028
    frame(m, 0, sec=synth)
    ck(m.rd(synth, SEC_LEN) == expected_section(LOOK_BYTES[0]),
       "R24 a synthetic runtime section pointer is painted byte for byte (no hard-coded base)")
    ck(m.applies and m.applies[0][0] == synth, "R25 apply got the synthetic pointer")
    ck(m.sec(0) == bytes(SEC_LEN), "R26 the hard-coded 0x0738D028 section was NOT touched")
    ck(m.rd(synth + NODE_OFF, NODES) == LOOK_BYTES[0][32:32 + NODES],
       "R27 the synthetic section carries the live look's nodes")

    # the fixed-image LR must leave flags/mode 0 (this build still carries the relay's branch)
    m = boot_hook(looks=2)
    frame(m, 0)
    m.fire_alt(SEC[0])
    ck(struct.unpack_from("<I", m.sec(0), 4)[0] == 0 and
       struct.unpack_from("<I", m.sec(0), 8)[0] == 0,
       "R28 the fixed-image path resets flags/mode to 0")
    ck(st(m, "lut3d_relay_apfix") == 1, "R29 apfix=1")
    ck(m.applies[-1][0] == SEC[0], "R30 ... and still forwards to apply with the same section")

    # the relay is entered on EVERY apply and does the FSM exactly once per entry
    m = boot_hook(looks=2)
    for i in range(10):
        frame(m, 0)
        ck(st(m, "hold74_frames") == i + 1, f"R31.{i} frames counter == {i + 1}")
    ck(m.key_reads == 10, "R32 one key-word read per relay entry", str(m.key_reads))


# ===========================================================================
# H -- the gesture, driven through the real relay
# ===========================================================================
def part_hold():
    section("H  100 relay frames: one switch at 600 ms, 2 s never repeats, short press is a no-op")

    # ---- 100 frames, key sequence: press at frame 0, hold; must switch ONCE ----
    m = boot_hook(looks=3)
    frame(m, 0)                                   # idle frame: level settles to 0
    ck(st(m, "hold74_hits") == 0 and st(m, "hold74_switches") == 0, "H1 idle frame does nothing")
    n0 = st(m, "lut3d_relay_writes")
    t0 = press(m)                                 # the press edge, at t0
    first_hit = None
    for i in range(1, 101):
        frame(m, KEY_FN2)
        if first_hit is None and st(m, "hold74_hits") == 1:
            first_hit = i
    ck(first_hit == 19, "H2 the first hit is frame 19 (19 x 33 = 627 ms >= 600)",
       str(first_hit))
    ck(st(m, "hold74_hits") == 1, "H3 100 held frames produce exactly ONE hit")
    ck(st(m, "hold74_switches") == 1, "H4 ... and exactly ONE switch")
    ck(st(m, "hold74_cur") == 1, "H5 ... to slot 1")
    ck(st(m, "hold74_keys") == 1, "H6 one press edge")
    ck(st(m, "hold74_releases") == 1, "H7 one release edge (the boot frame), none since")
    ck(st(m, "hold74_maxhold") >= 600, "H8 maxhold reached the threshold",
       str(st(m, "hold74_maxhold")))
    ck(sec_is(m, 0, LOOK_BYTES[1]), "H9 the switch painted look 1 on the SAME frame")
    ck(st(m, "lut3d_relay_writes") == n0 + 1, "H10 exactly one extra section write (the switch)",
       "%d -> %d" % (n0, st(m, "lut3d_relay_writes")))
    ck(sel_now(m) == 1, "H11 the selection record says slot 1")

    # ---- 2 s of holding: still one switch ----
    fly(m, 60)
    ck(st(m, "hold74_switches") == 1, "H12 2 s (60 more frames) does not switch again")
    ck(st(m, "hold74_hits") == 1, "H13 ... nor hit again")
    ck(sec_is(m, 0, LOOK_BYTES[1]), "H14 ... the section stays look 1")

    # ---- release, then a second hold: switches again, from a fresh edge ----
    release(m)
    ck(st(m, "hold74_releases") == 2 and g8(m, "g_hold_lvl") == 0,
       "H15 the release resets the level")
    frame(m, 0)
    ck(st(m, "hold74_keys") == 1, "H16 no key edge while idle")
    press(m)
    fly(m, 19)
    ck(st(m, "hold74_switches") == 2, "H17 a second hold switches again")
    ck(st(m, "hold74_cur") == 2, "H18 ... to slot 2")

    # ---- short press: nothing at all ----
    m = boot_hook(looks=3)
    frame(m, 0)
    before = m.sec(0)
    press(m)
    fly(m, 3)                                     # 3 x 33 = 99 ms < 600
    release(m)
    fly(m, 5, word=0)                             # idle after the release
    ck(st(m, "hold74_hits") == 0, "H19 a ~100 ms press records no hit")
    ck(st(m, "hold74_switches") == 0, "H20 ... and no switch")
    ck(st(m, "hold74_keys") == 1 and st(m, "hold74_releases") == 2,
       "H21 ... but both edges were seen")
    ck(m.sec(0) == before, "H22 ... and the section never changed")
    ck(st(m, "lut3d_relay_writes") == 1, "H23 ... the only write is the first paint")
    ck(sel_now(m) is None, "H24 ... and no selection record was written")
    ck(m.key_writes() == [], "H25 the key word was never written")

    # ---- 599 / 600 boundary in FRAMES: 18 frames = 594 ms is not enough, 19 is ----
    m = boot_hook(looks=2)
    frame(m, 0)
    press(m)
    fly(m, 18)
    ck(st(m, "hold74_hits") == 0, "H26 18 frames (594 ms) is not a long press")
    ck(st(m, "hold74_switches") == 0, "H27 ... no switch")
    frame(m, KEY_FN2)
    ck(st(m, "hold74_hits") == 1, "H28 frame 19 (627 ms) is a long press")
    ck(st(m, "hold74_switches") == 1, "H29 ... one switch")

    # ---- a key held at boot is ignored until release (the navv68 boot rule) ----
    m = boot_hook(looks=2)
    set_key(m, KEY_FN2)
    fly(m, 40)
    ck(st(m, "hold74_switches") == 0, "H30 a key held at boot is ignored")
    ck(st(m, "hold74_hits") == 0, "H31 ... no hit either")
    release(m)
    press(m)
    fly(m, 19)
    ck(st(m, "hold74_switches") == 1, "H32 ... and the next hold works")

    # ---- LUTCYCLE=0 counts, never switches ----
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLUTCYCLE=0\nLOOKS=3\n", look_files(3))
    frame(m, 0)
    press(m)
    fly(m, 25)
    ck(st(m, "hold74_hits") == 1, "H33 LUTCYCLE=0 counts the hit")
    ck(st(m, "hold74_switches") == 0, "H34 ... and does not switch")
    ck(st(m, "hold74_cur") == 0, "H35 ... the live look is unchanged")
    ck(st(m, "lut3d_relay_writes") == 1, "H36 ... one section write (the boot look)")

    # ---- the FSM is O(1) per frame: no branch on table content, no loop over slots ----
    ck(sum(1 for _a, l in RELAY_INS if re.search(r"subs\.w\s+r12, r12, #0x1", l)) == 1,
       "H37 exactly one counted loop in the relay (the 729-node copy)")

    # ---- twelve looks: eleven holds walk to slot 11, the twelfth wraps to 0 ----
    m = boot_hook(looks=12)
    frame(m, 0)
    seen = []
    for i in range(11):
        press(m)
        fly(m, 19)
        release(m)
        seen.append(st(m, "hold74_cur"))
    ck(st(m, "hold74_switches") == 11, "H38 eleven holds -> eleven switches")
    ck(seen == list(range(1, 12)), "H39 ... slots 1..11 in order", str(seen))
    press(m)
    fly(m, 19)
    ck(st(m, "hold74_cur") == 0, "H40 the twelfth hold wraps to slot 0")
    release(m)
    frame(m, 0)
    ck(sec_is(m, 0, LOOK_BYTES[0]), "H41 ... and the section is look 0 again")


# ===========================================================================
# G -- the camera stops applying
# ===========================================================================
def part_gap():
    section("G  the camera does not call apply for 5 s: no crash, the key state resets")

    # ---- press, then a 5 s gap, released during the gap: the next frame sees a release ----
    m = boot_hook(looks=2)
    frame(m, 0)
    press(m)
    fly(m, 18)
    ck(st(m, "hold74_hits") == 0, "G1 594 ms held, no hit yet")
    m.clock += 5000                                # NO fire: the camera is in a photo/menu path
    set_key(m, 0)
    m.fire(SEC[0])                                 # the first frame after the gap
    ck(m.error is None, "G2 the relay survives a 5 s gap", str(m.error))
    ck(st(m, "hold74_hits") == 0, "G3 the release won: no hit")
    ck(st(m, "hold74_switches") == 0, "G4 ... no switch")
    ck(g8(m, "g_hold_lvl") == 0, "G5 the level is back to 0")
    ck(g8(m, "g_hold_consumed") == 0, "G6 consumed is cleared for the next press")
    ck(st(m, "hold74_releases") == 2, "G7 two release edges (boot frame + the gap frame)")
    ck(st(m, "hold74_keys") == 1, "G8 ... and the press edge was still seen once")
    # a fresh press after the gap works normally
    press(m)
    fly(m, 19)
    ck(st(m, "hold74_switches") == 1, "G9 a fresh press after the gap switches")
    ck(st(m, "hold74_cur") == 1, "G10 ... to slot 1")

    # ---- a hold that SPANS the gap fires on the first frame after it (wall-clock ms) ----
    m = boot_hook(looks=2)
    frame(m, 0)
    press(m)
    fly(m, 5)
    m.clock += 5000
    m.fire(SEC[0])                                 # key still held
    ck(m.error is None, "G11 the relay survives a 5 s gap with the key held", str(m.error))
    ck(st(m, "hold74_hits") == 1, "G12 a hold that spans the gap fires on resume")
    ck(st(m, "hold74_switches") == 1, "G13 ... one switch")
    ck(st(m, "hold74_maxhold") >= 5000, "G14 ... maxhold records the real wall-clock hold",
       str(st(m, "hold74_maxhold")))

    # ---- 5 s of no frames while IDLE: nothing changes, nothing crashes ----
    m = boot_hook(looks=2)
    frame(m, 0)
    s0 = (st(m, "hold74_keys"), st(m, "hold74_switches"), st(m, "lut3d_relay_writes"))
    m.clock += 5000
    ck(m.error is None, "G15 nothing runs during the gap (no task exists to run)")
    ck((st(m, "hold74_keys"), st(m, "hold74_switches"), st(m, "lut3d_relay_writes")) == s0,
       "G16 ... and no counter moved")
    frame(m, 0)
    ck(m.error is None, "G17 the first frame after the idle gap runs")
    ck(st(m, "hold74_frames") == 2, "G18 ... and the frame counter moved by exactly one")
    ck(sec_is(m, 0, LOOK_BYTES[0]), "G19 ... the section still carries the boot look")

    # ---- telemetry: the block is valid and carries what the relay did ----
    m = boot_hook(looks=2)
    frame(m, 0)
    press(m)
    fly(m, 19)
    tel = tel_now(m)
    ck(tel is not None, "G20 the telemetry block is valid after a switch")
    if tel:
        ck(tel[0] >= 21, "G21 tasks= counts relay entries", str(tel[0]))
        ck(tel[1] == 1, "G22 keys= counts the press edge", str(tel[1]))
        ck(tel[2] == 1, "G23 sw= counts the switch", str(tel[2]))
        ck(tel[3] >= 600, "G24 holdms= is the longest hold", str(tel[3]))
        ck(tel[4] > 0, "G25 last= is the tick of the publish", str(tel[4]))
    # the block survives a soft power cycle and the next entry logs it
    m2 = boot_ram(b"LUTMODE=0\nLOOKS=2\n", look_files(2),
                  sel=bytes(m.rd(SEL_RAM, 8)), tel=bytes(m.rd(TEL_RAM, 32)))
    f2 = m2.fields()
    ck(f2.get("tasks") is not None, "G26 the next boot logs the previous flight's telemetry")
    ck(f2.get("keys") == "1" and f2.get("sw") == "1", "G27 ... keys=1 sw=1",
       str((f2.get("keys"), f2.get("sw"))))
    ck(f2.get("sel") == "1", "G28 ... and the RAM selection chose slot 1")


# ===========================================================================
# P -- preload and selection
# ===========================================================================
def part_preload():
    section("P  preload, selection and clamping")

    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=3\n", look_files())
    f = m.fields()
    ck(f.get("loaded") == "3", "P1 LOOKS=3 preloads three")
    ck(f.get("lookmask") == "0x0007", "P2 mask 0x0007")
    frame(m, 0)
    for _ in range(3):
        press(m)
        fly(m, 19)
        release(m)
    ck(st(m, "hold74_switches") == 3, "P3 three holds -> three switches")
    ck(st(m, "hold74_cur") == 0, "P4 ... wrapping back to 0")

    files = look_files()
    del files[b"a:\\NOVALU1.BIN"]
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=3\n", files)
    f = m.fields()
    ck(f.get("lookmask") == "0x0005", "P5 the mask records the hole")
    frame(m, 0)
    press(m)
    fly(m, 19)
    ck(st(m, "hold74_cur") == 1, "P6 the cycle ENTERS the missing slot as factory")
    ck(st(m, "hold74_off") == 1 and st(m, "hold74_sites") == 1, "P6b ... off=1 sites=1 (B)")
    ck(m.rd(FACT_ADDR, 1)[0] == 1, "P6d the relay's factory flag is set")
    release(m)
    press(m)
    fly(m, 19)
    ck(st(m, "hold74_cur") == 2, "P6e the next hold goes to the loaded slot 2")
    ck(m.rd(FACT_ADDR, 1)[0] == 0, "P6f ... and the factory flag is cleared")
    ck(sec_is(m, 0, LOOK_BYTES[2]), "P7 the section is look 2")

    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=3\n",
             {b"a:\\NOVALU0.BIN": LOOK_BYTES[0]})
    f = m.fields()
    ck(f.get("loaded") == "1", "P8 one look loaded")
    frame(m, 0)
    press(m)
    fly(m, 19)
    ck(st(m, "hold74_hits") == 1, "P9 the hit is counted")
    ck(st(m, "hold74_switches") == 1 and st(m, "hold74_off") == 1,
       "P10 ... the next slot is the factory slot")
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=1\n",
             {b"a:\\NOVALU0.BIN": LOOK_BYTES[0]})
    frame(m, 0)
    press(m)
    fly(m, 19)
    ck(st(m, "hold74_switches") == 0 and st(m, "hold74_nocycle") == 1,
       "P11 LOOKS=1 has no next slot (nocycle=1)")

    # ---- the twelve published signatures are distinct (the gate fires on every switch) ----
    m = boot_hook(looks=12)
    sigs = []
    for i in range(12):
        frame(m, 0)
        press(m)
        fly(m, 19)
        release(m)
        sigs.append(bytes(m.sec(0)[SIG_OFF:SIG_OFF + 8]))
    ck(len(set(sigs)) == 12, "P12 the twelve looks produce twelve distinct section signatures",
       str(len(set(sigs))))
    ck(st(m, "hold74_switches") == 12, "P13 twelve holds -> twelve switches")

    files = look_files()
    del files[b"a:\\NOVALU0.BIN"]
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=3\n", files)
    f = m.fields()
    ck(f.get("sel") == "0" and f.get("off") == "1",
       "P14 a missing boot slot is the FACTORY slot (not a fallback)")
    frame(m, 0)
    ck(struct.unpack_from("<I", m.sec(0), 4)[0] == 0, "P15 ... and flags are 0")

    m = boot(b"LUTMODE=0\nLUTSEL0=9\nLUTHOLD=600\nLOOKS=3\n", look_files(3))
    f = m.fields()
    ck(f.get("sel") == "0", "P16 an out-of-range LUTSEL0 falls back to 0")
    ck(f.get("lutsel0") == "9", "P17 ... the log echoes the card")
    frame(m, 0)
    check_section(m, "P18", 0, LOOK_BYTES[0])

    m = boot(b"LUTMODE=0\nLUTSEL=2\nLUTHOLD=600\nLOOKS=3\n", look_files(3))
    ck(m.fields().get("sel") == "2", "P19 old spelling LUTSEL=2 works")
    frame(m, 0)
    check_section(m, "P20", 0, LOOK_BYTES[2])

    m = boot(b"LUTMODE=0\nLUTSEL=2\nLUTSEL0=1\nLUTHOLD=600\nLOOKS=3\n", look_files(3))
    ck(m.fields().get("sel") == "1", "P21 LUTSEL0 wins over LUTSEL")
    frame(m, 0)
    check_section(m, "P22", 0, LOOK_BYTES[1])

    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=50\nLOOKS=2\n", look_files(2))
    f = m.fields()
    ck(f.get("hold") == "100", "P23 LUTHOLD=50 clamps to 100")
    ck(f.get("holdclamp") == "1", "P24 ... holdclamp=1")
    ck(st(m, "hold74_hold_ms") == 100, "P25 ... the runtime threshold is 100")
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=99999\nLOOKS=2\n", look_files(2))
    ck(m.fields().get("hold") == "10000", "P26 LUTHOLD=99999 clamps to 10000")

    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLOOKS=0\n", look_files(1))
    ck(m.fields().get("looks") == "1", "P27 LOOKS=0 becomes 1")
    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLOOKS=99\n", look_files())
    ck(m.fields().get("looks") == "12", "P28 LOOKS=99 becomes 12")

    m = boot(b"LUTMODE=7\nLOOKS=12\n", look_files())
    f = m.fields()
    ck(f.get("verdict") == "refuse" and f.get("why") == "0xE0",
       "P29 an unknown LUTMODE is refused with 0xE0")
    ck(m.fw_diff() == [] and m.surface() == [], "P30 ... and does nothing")

    m = boot(b"#" + b"x" * 3000 + b"\nLUTMODE=2\n", look_files())
    f = m.fields()
    ck(f.get("cfgclip") == "1", "P31 a >2 KiB CFG is reported clipped")
    ck(f.get("lutmode") == "0", "P32 ... its keys are ignored, default 0 wins")
    ck(f.get("verdict") == "lut", "P33 ... so the default hook still installs")

    m = boot(b"LUTMODE=0\nLUTSEL0=0\nLOOKS=12\n", {b"a:\\NOVALU0.BIN": b"x" * 2948})
    f = m.fields()
    ck(f.get("loaded") == "0" and f.get("verdict") == "off",
       "P34 a 2 948-byte fake is rejected -> the slot is factory")
    ck(m.log().count(b"\n") == 1, "P35 ... one log line, no retry storm")


# ===========================================================================
# D -- persistence and the factory slot
# ===========================================================================
def part_persist():
    section("D  the selection record (3 stores + 1 line clean) and the factory slot")

    def base(looks=12, extra=b""):
        return b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=%d\n" % looks + extra

    # ---- a valid RAM cell wins over CFG, with no card read ----
    m = boot_ram(base(), look_files(12), sel=sel_bytes(2))
    f = m.fields()
    ck(f.get("sel") == "2", "D1 a valid RAM selection wins over LUTSEL0")
    ck(f.get("selfile") == "1", "D2 ... logged as selfile=1")
    frame(m, 0)
    check_section(m, "D3", 0, LOOK_BYTES[2])

    # ---- a corrupt cell falls back to CFG ----
    for i, bad in enumerate([b"\0" * 8, b"NVS1\x05\x00\x00\x00",
                             bytes([0x4E, 0x56, 0x53, 0x31, 2, 0xFD, 0x00, 0xA5])], 1):
        m = boot_ram(base(3), look_files(3), sel=bad)
        f = m.fields()
        ck(f.get("sel") == "0" and f.get("selfile") == "0", f"D4.{i} a bad cell falls back to CFG")

    # ---- the switch writes the record, byte for byte, and the NEXT boot honours it ----
    m = boot_hook(looks=4)
    frame(m, 0)
    press(m)
    fly(m, 19)
    ck(sel_now(m) == 1, "D5 the first switch writes the record for slot 1")
    ck(bytes(m.rd(SEL_RAM, 8)) == sel_bytes(1), "D6 ... byte for byte (NVS1|slot|~slot|crc8|A5)")
    release(m)
    press(m)
    fly(m, 19)
    ck(sel_now(m) == 2, "D7 the second switch writes slot 2")
    soft = boot_ram(base(4), look_files(4), sel=bytes(m.rd(SEL_RAM, 8)))
    ck(soft.fields().get("sel") == "2", "D8 a soft power cycle boots on the saved slot")
    frame(soft, 0)
    check_section(soft, "D9", 0, LOOK_BYTES[2])

    # ---- the record is written in the safe order: magic 0 first, magic last ----
    # (we check the observable end state and the code: the relay's three stores)
    ck(len(re.findall(r"str\s+r1, \[r3\]", RELAY)) >= 2,
       "D10 the relay's record write has the invalidate + magic stores")
    ck("0x00b2f100" in RELAY.lower() and "0x3153" in RELAY.lower(),
       "D11 the record cell and the NVS1 word are in the relay")
    # the CRC is precomputed, not evaluated in the render path
    ck("sel68_cell_word1" in code_only((HERE / "hold74.c").read_text(encoding="utf-8")),
       "D12 the record words are precomputed at entry (no CRC loop in the relay)")
    ck(not re.search(r"eors|and.*0x80", RELAY), "D13 the relay evaluates no CRC polynomial")

    # ---- the DCCMVAC really executes on a switch frame, and only then ----
    sites = [a for a, l in RELAY_INS if "mcr" in l and "c7, c10" in l]
    ck(len(sites) == 3, "D14 three MCR sites in the relay", str(len(sites)))
    m = boot_hook(looks=2)
    frame(m, 0)
    counts = {a: 0 for a in sites}

    def on_code(uc, address, size, user):
        if address in counts:
            counts[address] += 1
    for a in sites:
        m.uc.hook_add(UC_HOOK_CODE, on_code, begin=a, end=a + 3)
    before = dict(counts)
    frame(m, 0)
    ck(counts == before, "D15 an idle frame performs no cache clean")
    press(m)
    fly(m, 18)                                  # 594 ms: not yet
    before = dict(counts)
    frame(m, KEY_FN2)                           # the switch frame
    fired = [a for a in sites if counts[a] > before[a]]
    ck(len(fired) == 2, "D16 the switch frame performs exactly TWO cleans (record + telemetry)",
       str(len(fired)))
    ck(all(counts[a] - before[a] == 1 for a in fired), "D17 ... one each")
    # a plain press frame cleans once (telemetry only)
    m2 = boot_hook(looks=2)
    frame(m2, 0)
    c2 = {a: 0 for a in sites}

    def on_code2(uc, address, size, user):
        if address in c2:
            c2[address] += 1
    for a in sites:
        m2.uc.hook_add(UC_HOOK_CODE, on_code2, begin=a, end=a + 3)
    press(m2)
    ck(sum(c2.values()) == 1, "D18 a press frame cleans once (the telemetry publish)",
       str(c2))

    # ---- the factory slot: relay writes flags/mode 0 on EVERY apply ----
    files = look_files(2)
    del files[b"a:\\NOVALU1.BIN"]
    m = boot(b"LUTMODE=0\nLUTSEL0=1\nLUTHOLD=600\nLOOKS=2\n", files)
    f = m.fields()
    ck(f.get("off") == "1", "D19 booting on a factory slot is off=1")
    frame(m, 0)
    ck(struct.unpack_from("<I", m.sec(0), 4)[0] == 0 and
       struct.unpack_from("<I", m.sec(0), 8)[0] == 0, "D20 the factory apply wrote flags/mode 0")
    frame(m, 0)
    ck(struct.unpack_from("<I", m.sec(0), 4)[0] == 0, "D21 ... and again on the next apply")
    press(m)
    fly(m, 19)
    ck(st(m, "hold74_cur") == 0, "D22 a hold leaves the factory slot for look 0")
    ck(sec_is(m, 0, LOOK_BYTES[0]), "D23 ... and the same frame paints look 0")

    # ---- battery pull: no cell -> CFG ----
    m = boot(base(3), look_files(3))
    ck(m.fields().get("sel") == "0", "D24 a first boot (no cell) uses LUTSEL0")
    ck(sel_now(m) is None, "D25 ... and writes no selection record by itself")


# ===========================================================================
# K -- HOLDKEY
# ===========================================================================
def part_holdkey():
    section("K  HOLDKEY: fn2 (default) / afae / disp / custom")

    def boot_key(key, looks=2, cfg_extra=b""):
        return boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=%d\nHOLDKEY=" % looks +
                    key + b"\n" + cfg_extra, look_files(looks))

    def hold_word(m, word, frames=19):
        frame(m, 0)
        press(m, word)
        fly(m, frames, word=word)

    for tag, extra in [("default", b""), ("fn2", b"HOLDKEY=fn2\n")]:
        m = boot(b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLOOKS=2\n" + extra, look_files(2))
        f = m.fields()
        ck(f.get("holdkey") == "fn2" and f.get("holdbits") == "0x00000080",
           f"K1 {tag}: holdkey=fn2 holdbits=0x80")
        hold_word(m, 0x400)
        ck(st(m, "hold74_switches") == 0, f"K2 {tag}: AF/AE alone does not switch")
        hold_word(m, 0x80)
        ck(st(m, "hold74_switches") == 1, f"K3 {tag}: Fn2 switches")

    m = boot_key(b"afae")
    f = m.fields()
    ck(f.get("holdkey") == "afae" and f.get("holdbits") == "0x00000400",
       "K4 HOLDKEY=afae -> holdbits=0x400")
    hold_word(m, 0x80)
    ck(st(m, "hold74_switches") == 0, "K5 afae: Fn2 alone does not switch")
    hold_word(m, 0x400)
    ck(st(m, "hold74_switches") == 1, "K6 afae: AF/AE switches")

    m = boot_key(b"disp")
    f = m.fields()
    ck(f.get("holdkey") == "disp" and f.get("holdbits") == "0x00000800",
       "K7 HOLDKEY=disp -> holdbits=0x800")
    hold_word(m, 0x400)
    ck(st(m, "hold74_switches") == 0, "K8 disp: AF/AE alone does not switch")
    hold_word(m, 0x800)
    ck(st(m, "hold74_switches") == 1, "K9 DISP switches")

    m = boot_key(b"0x8")
    f = m.fields()
    ck(f.get("holdkey") == "custom" and f.get("holdbits") == "0x00000008",
       "K10 HOLDKEY=0x8 -> custom 0x8")
    hold_word(m, 0x8)
    ck(st(m, "hold74_switches") == 1, "K11 the custom bit switches")
    ck(st(m, "hold74_key_bits") == 8, "K12 the runtime mask is 8")

    m = boot_key(b"nonsense")
    f = m.fields()
    ck(f.get("holdkey") == "fn2" and f.get("holdbits") == "0x00000080",
       "K13 an unknown HOLDKEY falls back to fn2")

    m = boot_key(b"fn2")
    hold_word(m, 0x480, frames=19)
    ck(st(m, "hold74_switches") == 1, "K14 Fn2+AF/AE held: one switch")
    fly(m, 60, word=0x480)
    ck(st(m, "hold74_switches") == 1, "K15 ... holding both does not repeat")

    for tag, key, word in [("fn2", b"fn2", 0x80), ("afae", b"afae", 0x400),
                           ("disp", b"disp", 0x800)]:
        m = boot_key(key)
        frame(m, 0)
        press(m, word)
        fly(m, 3, word=word)
        ck(st(m, "hold74_switches") == 0, f"K16.{tag} a ~100 ms press does not switch")

    files = look_files(5)
    m = boot(b"LUTMODE=0\nLUTSEL0=5\nLUTHOLD=600\nLOOKS=6\nHOLDKEY=afae\n", files)
    hold_word(m, 0x400)
    ck(st(m, "hold74_cur") == 0 and st(m, "hold74_sites") == 1,
       "K17 factory + afae: AF/AE reaches slot 0")


# ===========================================================================
# T -- no task, and the FSM's properties
# ===========================================================================
def part_notask():
    section("T  there is no task: no kernel object, no stack, no 10 ms anything")

    ck(SYMS.get("hold74_prepare", 0) > 0, "T1 hold74_prepare exists")
    for i, s in enumerate(["hold68_task", "hold68_start", "g_stack", "g_ct", "g_task_id",
                           "g_acre_rc", "acre_tsk", "dly_tsk", "slp_tsk"], 1):
        ck(s not in SYMS, f"T2.{i:02d} '{s}' is not in the image")
    # no 4 KiB task stack in .bss: navv68's g_stack was 4096 bytes; navv74's biggest .bss object
    # is a 2916-byte pack, so the section shrinks by roughly the stack
    size_txt = (HERE / "out" / "navanav.size.txt").read_text(encoding="utf-8")
    line = [ln for ln in size_txt.splitlines() if "navv74.elf" in ln][-1]
    bss = int(line.split()[2])
    s68 = (NAVV68 / "out" / "navanav.size.txt").read_text(encoding="utf-8")
    bss68 = int([ln for ln in s68.splitlines() if "navv68.elf" in ln][-1].split()[2])
    ck(bss <= bss68 - 4096, "T3 .bss dropped the 4 KiB task stack (and the dead commit buffer)",
       f"{bss68} -> {bss}")

    # ---- concurrency: the claim is an exclusive pair, one action per press ----
    m = boot_hook(looks=2)
    frame(m, 0)
    press(m)
    fly(m, 19)
    ck(st(m, "hold74_hits") == 1, "T4 one hit for one press")
    # a second relay entry at the SAME wall clock must not act again (consumed latch)
    set_key(m, KEY_FN2)
    m.fire(SEC[0])
    ck(st(m, "hold74_hits") == 1, "T5 a second entry while held does not act again")
    ck(st(m, "hold74_switches") == 1, "T6 ... nor switch")

    # ---- the level machine is edge driven ----
    m = boot_hook(looks=2)
    frame(m, 0)
    for _ in range(5):
        frame(m, KEY_FN2)
    ck(st(m, "hold74_keys") == 1, "T7 holding produces ONE edge, not one per frame")
    for _ in range(3):
        frame(m, 0)
    ck(st(m, "hold74_releases") == 2, "T8 releasing produces ONE edge (plus the boot frame)")
    ck(g8(m, "g_hold_lvl") == 0, "T9 the level is 0 after the release")

    # ---- u32 wrap safety: a hold that crosses the 2^32 ms wrap still measures correctly ----
    m = boot_hook(looks=2)
    frame(m, 0)
    m.clock = 0xFFFFFF00
    m.tick_sync()
    press(m)                                     # t0 = 0xFFFFFF21
    m.clock = 423 - (0x100000000 - 0xFFFFFF21)   # 423 ms after t0, across the wrap
    m.tick_sync()
    m.fire(SEC[0])
    ck(st(m, "hold74_hits") == 0, "T10 a wrapped clock does not produce a phantom hit")
    m.clock = 923 + 100                          # 923 ms after t0
    m.clock = 923 - (0x100000000 - 0xFFFFFF21)
    m.tick_sync()
    m.fire(SEC[0])
    ck(st(m, "hold74_hits") == 1, "T11 ... and the hold is measured across the wrap")
    ck(st(m, "hold74_switches") == 1, "T12 ... one switch")

    # ---- no card I/O, no pixels, no key writes from the render path ----
    m = boot_hook(looks=3)
    io0 = {k: dict(v) for k, v in m.io.items()}
    frame(m, 0)
    press(m)
    fly(m, 19)
    release(m)
    fly(m, 5, word=0)
    ck({k: dict(v) for k, v in m.io.items()} == io0,
       "T13 26 relay entries perform ZERO card I/O")
    ck(m.fb_after() == m.snap_fb, "T14 ... and write zero pixels")
    ck(m.key_writes() == [], "T15 ... and never write the key word")
    ck(m.log().count(b"\n") == 1, "T16 ... and write no log line")

    # ---- the relay's only outside stores are the LUT sections ----
    img = m.img_diff()
    ck(len(img) > 0 and all(IMG0 <= a < IMG1 for a in img),
       "T17 the relay's outside stores land only in the LUT image window")

    # ---- the FSM's RAM lives in the payload's .bss, not in firmware RAM ----
    for i, sym in enumerate(["g_hold_ms", "g_hold_mask", "g_hold_cur", "g_hold_lvl",
                             "g_hold_consumed", "g_hold_armed", "g_hold_frames"], 1):
        a = SYMS.get(sym)
        ck(a is not None and PAYLOAD_MEM[0] <= a < PAYLOAD_MEM[1],
           f"T18.{i:02d} {sym} is in the payload's own RAM", hex(a or 0))


# ===========================================================================
# N -- the diff against navv68
# ===========================================================================
def part_diff():
    section("N  navv68 -> navv74: the task is the only thing that left")
    a = load_syms_at(NAVV68 / "out" / "navanav.nm.txt")
    b = SYMS
    ck(bool(a), "N1 navv68's symbol table is available")
    if not a:
        return
    gone = {s for s in a if s not in b}
    new = {s for s in b if s not in a}

    # every hold68_* symbol is gone
    ck(not any(s.startswith("hold68_") for s in b), "N2 no hold68_* symbol remains")
    ck(sum(1 for s in gone if s.startswith("hold68_")) == 28,
       "N3 all 28 navv68 hold68_* symbols are gone", str(sum(1 for s in gone if s.startswith("hold68_"))))
    # the task's kernel objects are gone
    for i, s in enumerate(["g_task_id", "g_acre_rc", "g_stack", "g_ct", "g_booted",
                           "g_armed", "g_consumed", "g_lvl", "g_t0", "g_presses", "g_releases",
                           "g_hits", "g_switches", "g_swfail", "g_nocycle", "g_key_reads",
                           "g_pack", "g_serial"], 1):
        ck(s in gone, f"N4.{i:02d} navv68's '{s}' is gone from navv74")
    # the functions that moved into the relay are gone from C
    for i, s in enumerate(["hold68_tick", "hold68_apply_slot", "hold68_switch_next"], 1):
        ck(s in gone and s not in b, f"N5.{i} '{s}' moved into lut_relay.S")
    # the new symbols are the hold74 module + the live-source API
    for i, s in enumerate(["hold74_config", "hold74_preload", "hold74_prepare", "hold74_start",
                           "g_lut3d_live_pack", "g_lut3d_live_serial", "g_lut3d_repaint",
                           "lut3d_live_serial_prepare", "sel68_cell_word1"], 1):
        ck(s in new, f"N6.{i:02d} '{s}' is new in navv74")
    ck("lut3d_live_commit" in gone, "N7 navv68's 2 916-byte live_commit is not in the image")
    ck("lut3d_str_refresh" in gone, "N8 ... nor the strength refresh it pulled in")

    # the eight untouched objects are byte-identical to navv68's build
    same = ["lut3d_lite.o", "lut9.o", "lut_str.o", "lut_cfg.o", "plat_gx9.o",
            "smp_sync.o", "smp_sync_asm.o", "payload_verify.o"]
    for i, o in enumerate(same, 1):
        p, q = HERE / "out" / o, NAVV68 / "out" / o
        ck(p.is_file() and q.is_file() and p.read_bytes() == q.read_bytes(),
           f"N9.{i:02d} {o} is byte-identical to navv68's")

    # the changed C objects are exactly the ones this version edits
    changed = {"navanav.o", "hold74.o", "sel68.o", "lut_hook.o", "lut_relay.o"}
    for i, o in enumerate(sorted(changed), 1):
        p, q = HERE / "out" / o, NAVV68 / "out" / o
        ck(p.is_file() and (not q.is_file() or p.read_bytes() != q.read_bytes()),
           f"N10.{i} {o} is edited (or new) in navv74")

    # the relay grew by exactly the FSM + switch + persistence + telemetry
    dis68 = disasm_text(NAVV68 / "out" / "navanav.disasm.txt")

    def relay_len(text):
        lines = text.splitlines()
        st_i = None
        for i, l in enumerate(lines):
            if re.match(r"^[0-9a-f]+ <lut3d_relay>:$", l.strip()):
                st_i = i
                break
        if st_i is None:
            return 0
        n = 0
        for l in lines[st_i + 1:]:
            if re.match(r"^[0-9a-f]+ <[^>]+>:$", l.strip()):
                break
            if re.match(r"^\s*[0-9a-f]+:", l):
                n += 1
        return n
    n68, n74 = relay_len(dis68), len(RELAY_INS)
    ck(n74 > n68, "N11 the relay grew (the FSM moved in)", f"{n68} -> {n74} instructions")
    ck(n74 - n68 > 80, "N12 ... by more than 80 instructions (the whole FSM)", str(n74 - n68))

    # navv68's task body called dly_tsk; navv74's image has no such call
    ck("dly_tsk" not in b, "N13 navv74 has no dly_tsk")
    ck("acre_tsk" not in b, "N14 navv74 has no acre_tsk")


# ===========================================================================
# C -- the card
# ===========================================================================
def part_cards(bin_path: Path):
    section("C  the desktop card")
    src = bin_path.read_bytes()
    ck(FLAT.is_file(), "C1 out/GX9LDR_NAVV74.BIN exists")
    if FLAT.is_file():
        ck(FLAT.read_bytes() == src, "C2 the flat artifact is byte-identical to the build")
    import os
    card = Path(os.environ.get("GX9_DESKTOP", str(Path.home() / "Desktop"))) / "GX9卡-navv74-无任务"
    ck(card.is_dir(), "C3 the desktop card exists", str(card))
    if not card.is_dir():
        return
    ck((card / "GX9LDR.BIN").read_bytes() == src, "C4 the card's BIN is THIS build")

    cfg = (card / "NOVAHOLD.CFG").read_bytes()
    keys = {}
    for ln in cfg.decode("utf-8").splitlines():
        if ln.strip() and not ln.lstrip().startswith("#") and "=" in ln:
            k, v = ln.split("=", 1)
            keys[k.strip().upper()] = v.strip()
    ck(keys.get("LUTMODE") == "0", "C5 the card asks for LUTMODE=0 (one live-view hook)")
    ck(keys.get("LUTSEL0") == "0", "C6 LUTSEL0=0")
    ck(keys.get("LUTHOLD") == "600", "C7 LUTHOLD=600")
    ck(keys.get("LUTCYCLE") == "1", "C8 LUTCYCLE=1")
    ck(keys.get("HOLDKEY") == "fn2", "C9 HOLDKEY=fn2")
    ck("LUTAPPLY" not in keys, "C10 no LUTAPPLY key (direct apply is gone)")
    ck(len(cfg) <= 511, "C11 the CFG is inside the 511-byte discipline", str(len(cfg)))
    for i, k in enumerate(["LUTMODE", "LUTSEL0", "LUTHOLD", "LUTCYCLE", "LOOKS", "HOLDKEY"], 1):
        at = cfg.find((k + "=").encode())
        ck(0 <= at <= 511, f"C12.{i} {k}= starts at or before byte 511", str(at))
    ck(not (card / "NOVALUT.BIN").exists(), "C13 no single-table file")

    try:
        looks_n = int(keys.get("LOOKS", "0"))
    except ValueError:
        looks_n = 0
    present = [i for i in range(12) if (card / ("NOVALU%d.BIN" % i)).is_file()]
    ck(2 <= looks_n <= 12, "C14 LOOKS is in 2..12", str(looks_n))
    ck(present == list(range(len(present))) and len(present) in (looks_n - 1, looks_n),
       "C15 the card is contiguous: LOOKS-1 looks + factory, or all LOOKS looks", str(present))
    ck(all(i < looks_n for i in present), "C16 no file above LOOKS-1")
    card_looks = {}
    for i in present:
        p = card / ("NOVALU%d.BIN" % i)
        card_looks[i] = p.read_bytes()
        ck(valid_look(card_looks[i]), f"C17.{i:02d} NOVALU{i}.BIN is a valid NOVALUT file")
    ck((card / "NOVALU.TXT").is_file(), "C18 NOVALU.TXT describes the slots")
    ck((card / "怎么用-长按.txt").is_file(), "C19 the how-to is on the card")

    card_files = {b"a:\\NOVALU%d.BIN" % k: v for k, v in card_looks.items()}
    m = boot(cfg, card_files)
    f = m.fields()
    ck(f.get("lutmode") == "0" and f.get("verdict") == "lut", "C20 the card boots as LUTMODE=0")
    ck(f.get("sites") == "1", "C21 ... one site")
    ck(f.get("loaded") == str(len(present)), "C22 ... one loaded look per NOVALU file")
    ck(f.get("hold") == "600", "C23 ... LUTHOLD=600")
    ck(f.get("task") == "none" and f.get("fsm") == "relay", "C24 ... and no task, FSM in the relay")
    ck(f.get("looks") == str(looks_n) and f.get("off") == "0",
       "C25 ... LOOKS matches the card, boot look 0 (factory optional)")
    frame(m, 0)
    if 0 in card_looks:
        check_section(m, "C26", 0, card_looks[0])
    ck(m.io.get(b"a:\\NOVAUI.CFG", {}).get("write", 0) == 0, "C27 never writes NOVAUI.CFG")
    ck(m.io.get(b"a:\\NOVALUT.BIN", {}).get("write", 0) == 0, "C28 never writes NOVALUT.BIN")


# ===========================================================================
# main
# ===========================================================================
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(BIN))
    a = ap.parse_args()
    bin_path = Path(a.bin)
    if not bin_path.is_file():
        raise SystemExit("no image: %s (run build74.sh)" % bin_path)

    print("navv74 gate -- %s" % bin_path)
    part_artifact(bin_path)
    part_source()
    part_boot(bin_path)
    part_relay()
    part_hold()
    part_gap()
    part_preload()
    part_persist()
    part_holdkey()
    part_notask()
    part_diff()
    part_cards(bin_path)

    print("")
    print(f"SUMMARY checks={CHECKS} fails={FAILS}")
    if FAILS:
        for w in FAILED[:30]:
            print("  FAILED:", w)
        return 1
    print("PASS -- one live-view hook (12 firmware bytes), NO kernel task anywhere, the long-press "
          "FSM inside the apply relay: 100 frames switch once at 600 ms, 2 s never repeats, a "
          "short press is a no-op, a 5 s gap only delays a sample; the selection record survives "
          "a soft reboot; the eight untouched modules are byte-identical to navv68.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
