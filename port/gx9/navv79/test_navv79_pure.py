#!/usr/bin/env python3
"""test_navv79_pure.py -- navv79's gate: navv78's no-task live-view plate, name table widened to 12.

WHAT NAVV79 ADDS (the name table only -- every other behaviour is navv78's)
  T79_NSLOT 10 -> 12, T79_NLOOK 9 -> 11, T79_OFFI 9 -> 11.  Slots 9/10 gain names: E100 (Kodak
  Ektachrome E100) and C800T (CineStill 800T); the factory word OFF moves to slot 11.  Slot 11 has
  no NOVALU11.BIN, so an eleven-file card treats slot 11 as the factory slot and shows OFF (through
  the `off` flag).  hold74.h's HOLD_LOOKS_MAX was already 12.  The suite's N section asserts the
  twelve-entry table, the three macros, the two new slots and slot 11 = OFF; L exercises
  LOOKS=12 with NOVALU0..10 and slot 11 as the factory.  The live-view paint output stays
  byte-identical to the previous product, navv78 (Q56-Q60 now compare out/GX9LDR_NAVV78.BIN).

WHAT navv78 ADDED (the suite's Q section, unchanged)
  The user, after navv77: "我按了 setmenu 后，进入菜单设置页面，咱们的 look 名字还是能显示出来".  navv78
  reads ONE u16 per exchange -- the firmware's own UI-screen cell 0x05EC0B4C -- and paints only
  while it is 0x1001 (rec live view).  The first exchange that reads anything else erases the
  rectangle the plate last painted, ONCE, with alpha=0 into BOTH buffers; while the value stays
  away the paint stores nothing.  TOASTGATE=0 removes the read and the erase (navv77 byte for byte).
  Q proves: the criterion is the STOCK IMAGE'S OWN (getter 0x041B2EB4, predicates 0x1001/0x3001,
  one literal, a real 1 KiB camera read-back = 0x1001); the value matrix (0x1001 paints; 0x2001 /
  0x3001 / 0x0000 / 0x1002 / 0xFFFF store nothing); the erase (exact rect, alpha=0, both buffers,
  outside untouched, once per leaving edge, never again while away); the first frame back repaints;
  exactly one u16 read per exchange (and ZERO with TOASTGATE=0); the telemetry carries the real
  value to the next boot's log; and screen=0x1001 is BYTE-IDENTICAL to navv77's (and navv78's)
  whole 1280x720 buffers (both 3.7 MiB buffers compared).

WHAT navv77 IS
  navv74 is the hardware-proven Wi-Fi fix: entry() may be called twice, so the 10 ms priority-125
  task is GONE and the long-press FSM runs inside the LUT apply relay (lut_relay.S, assembly,
  zero stack).  navv77 adds the name plate to THAT shape:
      * the plate module (toast79.c) is a C function the relay calls once per apply;
      * the relay detects a switch from the FSM's RAM (g_hold_cur / hold74_off()) -- there is no
        task to notify it from;
      * entry() publishes the boot look (factory => OFF), so the FIRST exchange after power-on
        paints the name;
      * TOASTBG 0/1/2, TOASTSCALE 1/2, TOASTFONT 5x7/3x5, TOASTPOS 1/2/3 are card keys;
      * the double-entry gate is in entry() (RAM magic, before init_mem()).

WHAT THIS SUITE PROVES (the lead's hard list plus the plate's four rules)
  Z  ZERO TASK   no acre_tsk / dly_tsk / hold68_task / g_stack / g_ct, in the source, the symbols,
                 the disassembly AND the literals of the image.
  H  HOOK        sites == 1, the firmware diff is EXACTLY the 12 hook bytes.
  R  RELAY       the relay calls toast79_frame inside push/pop, before the tail bx; one dsb sy and
                 exactly two pixel-store instructions in the paint.
  B  BOOT        the first exchange after entry paints the boot name (and OFF for the factory).
  S  SWITCH      a change of g_hold_cur is seen by the next exchange and paints the new name.
  M  MODE 1      a switch while the key is held stays dark; the release (g_hold_lvl -> 0) opens
                 the window; 100 frames after it paint nothing.
  G  PLATE       both buffers, the exact rect, the three TOASTBG word sets on the real paint, the
                 double-entry gate, and zero card I/O in the relay.
  N  NAMES       the twelve-entry table: 11 look names (0..10, E100 at 9, C800T at 10) + OFF at
                 11 through the off flag; out-of-range slots return NULL.
  L  LOOKS=12    NOVALU0..10 load and switch through all 11 look names; slot 11 (no NOVALU11.BIN)
                 is the factory flag and paints OFF.
  Q  GATE        60 assertions: the criterion from the stock image and from real hardware, the
                 value matrix, the erase-once contract, the cost, TOASTGATE=0, telemetry, and the
                 byte-equality with the previous build (navv78).

usage: python -B test_navv79_pure.py [--bin out/navv79.sealed.bin]
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "navv65"))

import test_navv65_pure as T65                                    # noqa: E402
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE             # noqa: E402
from unicorn.arm_const import UC_ARM_REG_PC                        # noqa: E402

BIN = HERE / "out" / "navv79.sealed.bin"
FLAT = ROOT / "out" / "GX9LDR_NAVV79.BIN"
NAV78 = ROOT / "out" / "GX9LDR_NAVV78.BIN"      # the previous build, for the byte-equality check
CFG = b"a:\\NOVAHOLD.CFG"
SEC = (0x0738E50C, 0x0739ED6C)
LUT_SITE, LUT_STUB = 0x0403F31E, 0x03E9F0EC
KEY_FN2 = 0x80
OSD0, OSD1 = 0x09A2C800, 0x09DB0800
UNC_MAP = 0x19A00000
OSD_STR, OSD_LEN = 5120, 0x384000
VIS_W, VIS_H = 864, 480
CAM_WORD = 0x203040FF
WHITE, BLACK = 0xFFFFFFFF, 0x000000FF
TRANSPARENT, PANEL = 0x00000000, 0x00000060
NAMES = ["PORTRA4", "PORTRA8", "UMAX400", "250D", "500T", "TRIX400",
         "LCLASSIC", "KDKCHRM", "XPROTEAL", "E100", "C800T", "OFF"]
NLOOK = 11                               # slots 0..10 can carry a look name
OFFI = 11                                # the table's factory word (NOT slot 11's name)
POS = {1: (432, 58), 2: (600, 404), 3: (120, 404)}
T79_STATE_WORDS = 24
T79_TILE_OFF = 0x60
SCREEN = 0x05EC0B4C          # the firmware's UI-screen u16 (its own getter 0x041B2EB4)
SCREEN_PAGE = 0x05EC0000
SCREEN_LIVE = 0x1001
PROG = ROOT / "out" / "gx9_dec" / "03_program.bin"     # stock 1.51 program (runtime 0x03E80000)
PROG_BASE = 0x03E80000
T79_ROW_WORDS, T79_H_MAX = 97, 16

CHECKS = FAILS = 0
FAILED: list[str] = []


def ck(ok, what, detail=""):
    global CHECKS, FAILS
    CHECKS += 1
    if ok:
        print("  [PASS] %s%s" % (what, ("  (" + detail + ")") if detail else ""))
    else:
        FAILS += 1
        FAILED.append(what)
        print("  [FAIL] %s%s" % (what, ("  (" + detail + ")") if detail else ""))


def section(title):
    print("\n" + "=" * 78 + "\n== " + title + "\n" + "=" * 78)


def look_files(upto=6):
    out = {}
    for i in range(upto):
        p = ROOT / "out" / "luts" / ["gold-200", "portra-400", "portra-800", "ektar-100",
                                     "velvia-50", "teal-orange", "classic-chrome",
                                     "kodak-2383", "eterna", "pro-400h", "acros-100",
                                     "mono-soft"][i] / "NOVALUT.BIN"
        if not p.is_file():
            return {}
        out[b"a:\\NOVALU%d.BIN" % i] = p.read_bytes()
    return out


SYMS: dict = {}


def load_syms(bin_path: Path):
    global SYMS
    SYMS = {}
    nm = HERE / "out" / "navanav.nm.txt"
    for ln in nm.read_text(encoding="utf-8", errors="replace").splitlines():
        p = ln.split()
        if len(p) == 3 and p[1] in "TtBbDdRr":
            SYMS[p[2]] = int(p[0], 16)
    return SYMS


class M79(T65.M):
    """the navv65 machine + the two OSD buffers modelled TWICE (the uncached alias mirrored),
    plus navv78's UI-screen page: the gate reads 0x05EC0B4C, so this machine maps it, plants the
    value, and records every read of it (pc, address, size) so "exactly one u16 per exchange" is
    a measurement, not a claim."""

    def __init__(self, cfg, files=None, plant=None, **kw):
        super().__init__(cfg, files, plant, **kw)
        uc = self.uc
        try:
            uc.mem_map(UNC_MAP, 0x00800000)
            uc.mem_write(UNC_MAP, bytes(0x00800000))
        except Exception:                                  # noqa: BLE001
            pass
        self.alias = []
        self.cam = struct.pack("<I", CAM_WORD) * (OSD_LEN // 4)
        uc.mem_write(OSD0, self.cam)
        uc.mem_write(OSD1, self.cam)
        self.snap0 = self.rd(OSD0, OSD_LEN)
        self.snap1 = self.rd(OSD1, OSD_LEN)
        self.snap_fb = self.rd(0x09A00000, 0x0A200000 - 0x09A00000)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._alias_write,
                    begin=UNC_MAP, end=UNC_MAP + 0x00800000 - 1)
        # navv78: the UI-screen cell.  Real firmware RAM; on a camera it is ordinary memory and
        # the stock getter 0x041B2EB4 reads it with a plain `ldrh`.
        try:
            uc.mem_map(SCREEN_PAGE, 0x1000)
            uc.mem_write(SCREEN_PAGE, bytes(0x1000))
        except Exception:                                  # noqa: BLE001
            pass
        self.scr_reads = []
        uc.hook_add(UC_HOOK_MEM_READ, self._scr_read, begin=SCREEN, end=SCREEN + 1)
        self.screen(SCREEN_LIVE)

    def _scr_read(self, uc, access, address, size, value, user):
        self.scr_reads.append((uc.reg_read(UC_ARM_REG_PC), address, size))

    def screen(self, value):
        self.uc.mem_write(SCREEN, struct.pack("<H", value & 0xFFFF))

    def screen_now(self):
        return struct.unpack("<H", self.rd(SCREEN, 2))[0]

    def _alias_write(self, uc, access, address, size, value, user):
        self.alias.append((uc.reg_read(UC_ARM_REG_PC), address, size, value & 0xFFFFFFFF))
        self.uc.mem_write(address - 0x10000000, struct.pack("<I", value & 0xFFFFFFFF))

    def t76(self):
        g = SYMS["g_t79"]
        w = struct.unpack("<%dI" % T79_STATE_WORDS, self.rd(g, 4 * T79_STATE_WORDS))
        return {"arm": w[0], "idx": w[1], "n": w[2], "tw": w[3], "th": w[4], "x": w[5],
                "y": w[6], "slot": w[7], "off": w[8], "mode": w[9], "font": w[10],
                "scale": w[11], "bg": w[12], "every": w[13], "ms": w[14], "pos": w[15],
                "notify": w[16], "frame": w[17], "px": w[18], "skip": w[19], "rel": w[20],
                "relarm": w[21], "gate": w[22], "on": w[23]}

    def tile(self, idx, row):
        g = SYMS["g_t79"] + T79_TILE_OFF
        return struct.unpack("<%dI" % T79_ROW_WORDS,
                             self.rd(g + idx * T79_H_MAX * T79_ROW_WORDS * 4
                                     + row * T79_ROW_WORDS * 4, T79_ROW_WORDS * 4))

    def rect_rows(self, base, x, y, tw, th):
        return [list(struct.unpack("<%dI" % tw, self.rd(base + (y + r) * OSD_STR + x * 4, tw * 4)))
                for r in range(th)]


def boot(cfg_extra=b"", looks=6, files=None, plant=None):
    T65.BIN = BIN                       # the machine loads THIS payload, not navv65's
    cfg = (b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLUTCYCLE=1\nLOOKS=%d\n" % looks) + cfg_extra
    f = look_files(looks) if files is None else files
    m = M79(cfg, f, plant)
    m.watch()
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def st(m, name):
    return T65.H43.call(m, SYMS, name)


def cstr(m, addr):
    out = bytearray()
    for i in range(12):
        b = m.rd(addr + i, 1)[0]
        if b == 0:
            break
        out.append(b)
    return out.decode("ascii", "replace")


def name_of(m, slot, off):
    p = T65.H43.call(m, SYMS, "toast79_name", slot, off)
    return cstr(m, p) if p else None


def fire(m):
    m.fire(SEC[0])


def set_key(m, word):
    m.uc.mem_write(0x062191A8, struct.pack("<I", word))


def set_cur(m, slot):
    m.uc.mem_write(SYMS["g_hold_cur"], struct.pack("<B", slot))


def set_lvl(m, lvl):
    m.uc.mem_write(SYMS["g_hold_lvl"], struct.pack("<B", lvl))


_FONT = {}


def glyph_tables():
    if not _FONT:
        src = (HERE / "font79.inc").read_text(encoding="utf-8")
        big_part, small_part = src.split("FONT3X5")
        big = re.findall(r"\{ ((?:0x[0-9A-F]{2}, ){4}0x[0-9A-F]{2}) \}", big_part)
        small = re.findall(r"\{ ((?:0x[0-9A-F]{2}, ){2}0x[0-9A-F]{2}) \}", small_part)
        _FONT[5] = [[int(x, 16) for x in r.split(", ")] for r in big]
        _FONT[3] = [[int(x, 16) for x in r.split(", ")] for r in small]
    return _FONT


CHARS = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

_BIN_BYTES = None


def bin_path_bytes():
    global _BIN_BYTES
    if _BIN_BYTES is None:
        _BIN_BYTES = BIN.read_bytes()
    return _BIN_BYTES


def expected_plate(name, font=5, scale=2, bg=1):
    gw, rows = {5: (5, 7), 3: (3, 5)}[font]
    cell = (gw + 1) * scale
    tw, th = 8 * cell + 1, rows * scale + 2
    fill = {1: BLACK, 0: TRANSPARENT, 2: PANEL}[bg]
    grid = [[fill] * tw for _ in range(th)]
    art = glyph_tables()[font]
    textw = (len(name) - 1) * cell + gw * scale
    x0 = 1 + ((tw - 2 - textw) >> 1)
    for i, ch in enumerate(name):
        cols = art[CHARS.index(ch)]
        for col in range(gw):
            for bit in range(rows):
                if (cols[col] >> bit) & 1 == 0:
                    continue
                for dy in range(scale):
                    for dx in range(scale):
                        grid[1 + bit * scale + dy][x0 + i * cell + col * scale + dx] = WHITE
    if bg != 1:
        for r in range(th):
            for c in range(tw):
                if grid[r][c] == WHITE:
                    continue
                near = any(0 <= r + dr < th and 0 <= c + dc < tw and grid[r + dr][c + dc] == WHITE
                           for dr in range(-scale, scale + 1) for dc in range(-scale, scale + 1))
                if near:
                    grid[r][c] = BLACK
    return tw, th, grid


# ===========================================================================
# Z -- ZERO TASK (the Wi-Fi fix), four independent ways
# ===========================================================================
def part_zero_task(bin_path: Path):
    section("Z  ZERO TASK: source, symbols, disassembly and literals")
    def strip_comments(t):
        t = re.sub(r"/\*.*?\*/", " ", t, flags=re.S)
        t = re.sub(r"//[^\n]*", " ", t)
        t = re.sub(r"@[^\n]*", " ", t)          # the assembly's comment character
        return t
    srcs = " ".join(strip_comments((HERE / n).read_text(encoding="utf-8"))
                    for n in ("navanav.c", "hold74.c", "toast79.c", "lut_relay.S", "plat_gx9.c"))
    ck("acre_tsk" not in srcs, "Z1 no acre_tsk in the sources")
    ck("dly_tsk" not in srcs, "Z2 no dly_tsk in the sources")
    ck("hold68_task" not in srcs and "hold68_start" not in srcs,
       "Z3 no task body of the old shape in the sources")
    ck("g_stack" not in srcs and "g_ct" not in srcs, "Z4 no task stack / TCB in the sources")
    ck("T_CTSK" not in srcs, "Z5 no T_CTSK (the uITRON task control block) anywhere")
    nm = (HERE / "out" / "navanav.nm.txt").read_text(encoding="utf-8", errors="replace")
    for s in ("acre_tsk", "dly_tsk", "hold68_task", "g_stack", "g_ct"):
        ck(s not in nm, "Z6.%s the linked image has no symbol %s" % (s, s))
    dis = (HERE / "out" / "navanav.disasm.txt").read_text(encoding="utf-8", errors="replace")
    for s in ("acre_tsk", "dly_tsk"):
        ck(s not in dis, "Z7.%s no call to %s in the disassembly" % (s, s))
    data = bin_path.read_bytes()
    for lit in (struct.pack("<I", 0x03FC2820), struct.pack("<I", 0x03FC2824)):
        ck(lit not in data, "Z8.%s the image carries no task-API address literal %s"
           % (lit.hex(), lit.hex()))
    m0 = boot()
    f = m0.fields()
    ck(f.get("task") == "none" and f.get("fsm") == "relay",
       "Z9 the log says task=none fsm=relay", "%s/%s" % (f.get("task"), f.get("fsm")))
    ck(m0.log().startswith(b"FILMX v1 "),
       "Z9b the log banner is the product name FILMX v1", m0.log()[:20].decode("latin1"))
    ck(b"NOVA-GX9" not in bin_path_bytes(), "Z9c the old NOVA-GX9 banner is gone from the image")
    ck("hold74_task" not in T65.__dict__ and "toast79_task" not in SYMS,
       "Z10 the toast has no task entry either")
    ck(len(bin_path.read_bytes()) < 20000, "Z11 the image stays far below the 1 MiB cap",
       str(len(bin_path.read_bytes())))


# ===========================================================================
# H -- the hook: one site, twelve bytes
# ===========================================================================
def part_hook(bin_path: Path):
    section("H  the one hook: sites == 1, firmware diff == 12 bytes")
    m = boot()
    f = m.fields()
    ck(m.error is None, "H1 entry() finished without a fault", str(m.error))
    ck(f.get("sites") == "1", "H2 sites == 1")
    fw = m.fw_diff()
    ck(len(fw) == 12 and set(fw) == set(range(LUT_SITE, LUT_SITE + 4)) |
       set(range(LUT_STUB, LUT_STUB + 8)),
       "H3 the firmware diff is EXACTLY the 4 B site + 8 B trampoline", str(len(fw)))
    ck(len(m.applies) == 0, "H4 entry did not call the firmware apply (nothing to apply yet)")


# ===========================================================================
# R -- the relay and the paint
# ===========================================================================
def part_relay():
    section("R  the relay calls the plate; the paint is two stores + one dsb")
    dis = (HERE / "out" / "navanav.disasm.txt").read_text(encoding="utf-8", errors="replace")
    body = dis.split("<lut3d_relay>:")[1].split("\n\n")[0] if "<lut3d_relay>:" in dis else ""
    ck(re.search(r"push\s+\{r0, lr\}", body) is not None, "R1 the relay saves r0/lr")
    ck(re.search(r"bl\s+0x[0-9a-f]+\s+<toast79_frame>", body) is not None,
       "R2 the relay calls toast79_frame")
    ck(re.search(r"pop(?:\.w)?\s+\{r0, lr\}", body) is not None, "R3 ... and restores them")
    ck(re.search(r"push\s+\{r0, lr\}[\s\S]*?bl\s+0x[0-9a-f]+\s+<toast79_frame>[\s\S]*?pop", body)
       is not None, "R4 in that order")
    ck(body.count("blx") == 0, "R5 no blx anywhere in the relay")
    fb = dis.split("<t79_paint>:")[1] if "<t79_paint>:" in dis else ""
    fb = fb.split("\n00")[0]
    frame_body = dis.split("<toast79_frame>:")[1].split("\n00")[0] if "<toast79_frame>:" in dis else ""
    ck(re.search(r"bl\s+0x[0-9a-f]+\s+<t79_paint>", frame_body) is not None,
       "R6b toast79_frame calls the paint (t79_paint)")
    ck(len(re.findall(r"\bdsb\s+sy", fb)) == 1, "R6 exactly ONE dsb sy in the paint")
    stores = re.findall(r"\bstr(?:\.w)?\s+r\d+, \[r\d+, r\d+, lsl #2\]", fb)
    ck(len(stores) == 2, "R7 exactly TWO pixel-store instructions (one per buffer)", str(stores))
    ck("p_file" not in fb and "p_peek" not in fb and "p_poke" not in fb and "fs_" not in fb,
       "R8 the paint does no card I/O and no geometry read")


# ===========================================================================
# B -- boot shows the name; S -- a switch is seen; M -- mode 1; G -- the plate
# ===========================================================================
def part_plate():
    section("B  boot publishes; the first exchange paints the boot name")
    m = boot()
    ts = m.t76()
    ck(ts["notify"] == 1 and ts["slot"] == 0 and ts["arm"] == 0xFFFFFFFF,
       "B1 entry published slot 0 and armed it permanently")
    ck((ts["tw"], ts["th"], ts["x"], ts["y"]) == (97, 16, 384, 58),
       "B2 the boot plate is 97x16 at (384,58): POS1 centre 432, scale 2, y 58",
       "%r" % ((ts["tw"], ts["th"], ts["x"], ts["y"]),))
    tw, th, tile = expected_plate("PORTRA4")
    ck([list(m.tile(ts["idx"], r))[:tw] for r in range(th)] == tile,
       "B3 the boot tile is PORTRA4's, centred, 2x2 blocks")
    n0 = len(m.alias)
    fire(m)
    ck(len(m.alias) - n0 == 2 * tw * th,
       "B4 the FIRST exchange after power-on paints it (3104 words)")
    ck(m.rect_rows(OSD0, ts["x"], ts["y"], tw, th) == tile, "B5 ... exactly, into OSD0")
    ck(m.rect_rows(OSD1, ts["x"], ts["y"], tw, th) == tile, "B6 ... and OSD1")
    ck(m.rd(OSD0, OSD_LEN) == m.rd(OSD1, OSD_LEN), "B7 the two buffers are byte-identical")

    section("N  the TWELVE-name table: eleven looks + the factory word, in the emulator")
    m = boot(files={})
    for i, nm in enumerate(NAMES[:NLOOK]):
        ck(name_of(m, i, 0) == nm, "N1.%d toast79_name(%d, 0) == %s" % (i, i, nm))
    ck(name_of(m, 0, 1) == "OFF" and name_of(m, 11, 1) == "OFF",
       "N2 the off flag ALWAYS returns OFF (slot 0 and slot 11 alike)")
    ck(name_of(m, 11, 0) is None, "N3 a LOADED slot 11 has no name (OFF is not slot 11's name)")
    ck(name_of(m, 12, 0) is None and name_of(m, 13, 0) is None,
       "N4 an out-of-range slot returns NULL, not a wild pointer")
    ck(len(NAMES) == 12 and len(set(NAMES)) == 12, "N5 the table is twelve distinct entries")
    ck(NAMES[OFFI] == "OFF" and OFFI == 11 and all(len(n) <= 8 for n in NAMES),
       "N6 the factory word sits at index 11 and every name is <= 8 chars")
    for i, n in enumerate(NAMES, 1):
        ck(n.encode() in bin_path_bytes(), "N7.%d the image carries the name %s" % (i, n))
    src = (HERE / "toast79.c").read_text(encoding="utf-8")
    ck("T79_NSLOT 12u" in src and "T79_NLOOK 11u" in src and "T79_OFFI  11u" in src,
       "N8 the source declares 12 entries, 11 look names and the OFF index explicitly")
    ck("if (off) return T79_NAMES[T79_OFFI];" in src,
       "N9 OFF is returned from the off FLAG, never from an index equality")
    ck("build79.sh re-derives" in src, "N10 the source names THIS gate (build79.sh re-derives)")
    ck(NAMES[9] == "E100" and name_of(m, 9, 0) == "E100",
       "N11 slot 9 is E100 (Kodak Ektachrome E100) in the table and the emulator")
    ck(NAMES[10] == "C800T" and name_of(m, 10, 0) == "C800T",
       "N12 slot 10 is C800T (CineStill 800T) in the table and the emulator")
    ck(NAMES[11] == "OFF" and name_of(m, 11, 1) == "OFF",
       "N13 slot 11 is the factory word OFF and shows it through the off flag")
    mtbl = re.search(r"T79_NAMES\[T79_NSLOT\]\s*=\s*\{(.*?)\};", src, re.S)
    tbl = re.findall(r'"([^"]*)"', mtbl.group(1)) if mtbl else []
    ck(tbl == NAMES, "N14 the source T79_NAMES table is exactly the 12 names in slot order")

    section("L  LOOKS=12 on the card: slots 0..10 load and switch, slot 11 is the factory")
    lf = look_files(11)
    if lf:
        m = boot(looks=12, files=lf)
        f0 = m.fields()
        ck(f0.get("looks") == "12", "L1 LOOKS=12 parsed")
        ck(f0.get("loaded") == "11", "L2 eleven look files loaded (NOVALU0..10)")
        ck(f0.get("toastpos") == "1" and f0.get("toast") == "2",
           "L3 the plate keys still come from the card")
        ts = m.t76()
        ck(ts["slot"] == 0 and ts["off"] == 0, "L4 the boot slot is 0, a look (not factory)")
        tw, th, tile = expected_plate("PORTRA4")
        ck([list(m.tile(ts["idx"], r))[:tw] for r in range(th)] == tile,
           "L5 boot paints PORTRA4")
        for slot in range(1, NLOOK):
            set_cur(m, slot)
            m.clock += 10
            fire(m)
            ts = m.t76()
            name = NAMES[slot]
            tw2, th2, tile2 = expected_plate(name)
            ck(ts["slot"] == slot and ts["off"] == 0,
               "L6.%d the FSM switch to slot %d publishes name #%d" % (slot, slot, slot))
            ck([list(m.tile(ts["idx"], r))[:tw2] for r in range(th2)] == tile2,
               "L7.%d the plate is %s" % (slot, name))
        set_cur(m, 11)                     # slot 11 has NO file ...
        m.uc.mem_write(SYMS["g_lut3d_factory"], struct.pack("<I", 1))   # ... what the FSM sets
        m.clock += 10
        fire(m)
        ts = m.t76()
        ck(ts["slot"] == 11 and ts["off"] == 1, "L8 slot 11 (no file) reports the factory flag")
        two, tho, t_o = expected_plate("OFF")
        ck([list(m.tile(ts["idx"], r))[:two] for r in range(tho)] == t_o,
           "L9 the factory slot paints OFF")
        ck(m.rect_rows(OSD0, ts["x"], ts["y"], two, tho) == t_o,
           "L10 ... and the relay paints it into OSD0")
    else:
        ck(False, "L-unit the look files are missing from out/luts")

    section("F  the factory slot shows OFF (boot and after a switch)")
    m = boot(files={})                            # no look files: slot 0 is the factory
    ts = m.t76()
    ck(ts["off"] == 1 and ts["slot"] == 0, "F1 a card with no look boots on the factory slot")
    tw, th, tile = expected_plate("OFF")
    fire(m)
    ck(m.rect_rows(OSD0, ts["x"], ts["y"], tw, th) == tile, "F2 the factory slot paints OFF")

    section("S  a switch is seen by the next exchange (no task, the FSM's RAM is the signal)")
    m = boot()
    fire(m)
    set_cur(m, 1)                                  # the relay FSM's live slot word
    n0 = len(m.alias)
    fire(m)
    ts = m.t76()
    ck(ts["slot"] == 1, "S1 the exchange after the slot change published slot 1")
    tw, th, tile = expected_plate("PORTRA8")
    ck(len(m.alias) - n0 == 2 * tw * th, "S2 ... and painted it once")
    ck(m.rect_rows(OSD0, ts["x"], ts["y"], tw, th) == tile, "S3 ... PORTRA8, cell for cell")
    n1 = len(m.alias)
    fire(m)
    ck(len(m.alias) - n1 == 2 * tw * th, "S4 a still slot keeps painting (ALWAYS mode)")

    section("M  TOAST=1: the window starts at the RELEASE, not at the switch")
    m = boot(b"TOAST=1\nTOASTMS=8000\n")
    fire(m)                                        # boot window armed (mode 1: now + 8000)
    set_key(m, KEY_FN2)                            # THE KEY: the FSM sets g_hold_lvl on its next run
    m.clock += 10
    fire(m)
    ck(m.rd(SYMS["g_hold_lvl"], 1)[0] == 1, "M0 the FSM saw the press (g_hold_lvl == 1)")
    set_cur(m, 1)                                  # the FSM's switch (as if LUTHOLD had passed)
    m.clock += 10
    fire(m)
    ts = m.t76()
    ck(ts["slot"] == 1 and ts["arm"] == 0,
       "M1 the switch published slot 1 and left the window DARK (key still down)")
    n0 = len(m.alias)
    for _ in range(20):
        m.clock += 10
        fire(m)
    ck(len(m.alias) == n0, "M2 20 exchanges with the key down paint ZERO pixels")
    set_key(m, 0)                                  # the finger comes up
    m.clock += 10
    fire(m)
    ts = m.t76()
    ck(ts["arm"] != 0, "M3 the release opened the window (arm = release + 8000)")
    n1 = len(m.alias)
    fire(m)
    ck(len(m.alias) - n1 == 2 * ts["tw"] * ts["th"], "M4 the next exchange paints the name")
    m.clock = ts["arm"] + 10
    n2 = len(m.alias)
    for _ in range(50):
        m.clock += 10
        fire(m)
    ck(len(m.alias) == n2, "M5 50 exchanges after the window paint nothing")

    section("G  TOASTBG / TOASTSCALE / TOASTPOS / TOASTEVERY / gate")
    m = boot(b"TOASTBG=0\n")
    ts = m.t76()
    rows = [list(m.tile(ts["idx"], r))[:ts["tw"]] for r in range(ts["th"])]
    ck(ts["bg"] == 0, "G1 TOASTBG=0 parses")
    ck(sum(1 for r in rows for v in r if v == TRANSPARENT) > 0, "G2 ... alpha=0 words present")
    ck(sum(1 for r in rows for v in r if v == BLACK) > 0, "G3 ... and the outline words")
    ck(sum(1 for r in rows for v in r if v not in (TRANSPARENT, BLACK, WHITE)) == 0,
       "G4 ... and only those three word kinds")
    m = boot(b"TOASTBG=2\n")
    ts = m.t76()
    rows = [list(m.tile(ts["idx"], r))[:ts["tw"]] for r in range(ts["th"])]
    ck(sum(1 for r in rows for v in r if v == PANEL) > 0, "G5 TOASTBG=2 carries alpha 0x60 words")
    m = boot(b"TOASTSCALE=1\n")
    ts = m.t76()
    ck((ts["tw"], ts["th"]) == (49, 9), "G6 TOASTSCALE=1 gives the 49x9 plate")
    m = boot(b"TOASTFONT=3x5\n")
    ts = m.t76()
    ck((ts["tw"], ts["th"]) == (65, 12), "G7 TOASTFONT=3x5 at scale 2 gives 65x12")
    for pos in (1, 2, 3):
        m = boot(b"TOASTPOS=%d\n" % pos)
        ts = m.t76()
        cx, y = POS[pos]
        ck((ts["x"], ts["y"]) == (cx - (ts["tw"] >> 1), y),
           "G8.%d TOASTPOS=%d puts the plate at (%d,%d)" % (pos, pos, ts["x"], ts["y"]))
        ck(ts["x"] + ts["tw"] <= VIS_W and ts["y"] + ts["th"] <= VIS_H,
           "G9.%d ... entirely inside the 864x480 window" % pos)
    m = boot(b"TOASTEVERY=2\n")
    fire(m)
    ts = m.t76()
    n0 = len(m.alias)
    for _ in range(10):
        m.clock += 10
        fire(m)
    ck(len(m.alias) - n0 == 5 * 2 * ts["tw"] * ts["th"],
       "G10 TOASTEVERY=2 paints every second exchange (10 -> 5)")
    m = boot(b"TOAST=3\n")
    fire(m)
    n0 = len(m.alias)
    for _ in range(10):
        fire(m)
    ck(len(m.alias) == n0 and m.t76()["notify"] == 0, "G11 TOAST=3 never publishes or paints")
    m = boot(b"TOASTBG=9\nTOASTPOS=9\nTOASTSCALE=9\nTOAST=9\n")
    ts = m.t76()
    ck((ts["bg"], ts["pos"], ts["scale"], ts["mode"]) == (1, 1, 2, 2),
       "G12 nonsense values fall back to solid/pos1/scale2/always")

    section("K  the double-entry gate (the Wi-Fi root cause)")
    m = boot()
    gate = m.rd(0x00B2F300, 8)
    ck(struct.unpack("<I", gate[:4])[0] == 0x3145564E, "K1 entry wrote the gate magic")
    ck(struct.unpack("<I", gate[4:])[0] == (~0x3145564E) & 0xFFFFFFFF,
       "K2 ... and its complement")
    io0 = {k: dict(v) for k, v in m.io.items()}
    fw0 = m.fw_diff()
    m.entry()
    ck(m.error is None, "K3 a second entry() runs without a fault")
    ck(m.fw_diff() == fw0, "K4 ... and writes no firmware byte")
    ck({k: dict(v) for k, v in m.io.items()} == io0, "K5 ... and does no card I/O")
    ck(m.rd(0x00B2F300, 8) == gate, "K6 ... the gate pair is unchanged")
    m2 = M79(b"LUTMODE=0\nLOOKS=6\n", look_files(6),
             {0x00B2F300: struct.pack("<II", 0x3145564E, (~0x3145564E) & 0xFFFFFFFF)})
    m2.watch()
    m2.entry()
    ck(m2.fw_diff() == [], "K7 a boot whose gate is already set writes no firmware at all")
    ck(m2.fb_after() == m2.snap_fb, "K8 ... and no pixel")



# ===========================================================================
# Q -- THE LIVE-VIEW GATE (navv78): the criterion, the value matrix, the one erase
# ===========================================================================
def _prog(addr, n=4):
    return PROG.read_bytes()[addr - PROG_BASE:addr - PROG_BASE + n]


def scr_last(m):
    return struct.unpack("<I", m.rd(SYMS["g_t79_scr"], 4))[0]


def erases(m):
    return struct.unpack("<I", m.rd(SYMS["g_t79_erase"], 4))[0]


def part_gate(bin_path: Path):
    section("Q  THE LIVE-VIEW GATE: one u16 read, one compare, one erase per leaving edge")

    # ---- Q1: the criterion is the FIRMWARE'S OWN, not a number we invented -------------------
    ck(_prog(0x041B2EB4, 6) == bytes.fromhex("1e4800887047"),
       "Q1 the stock image's getter at 0x041B2EB4 is `ldr r0,[pc,#0x78]; ldrh r0,[r0]; bx lr`")
    ck(_prog(0x041B2EBA, 18) == bytes.fromhex("1d49002041f201020988914200d101207047"),
       "Q2 a stock predicate at 0x041B2EBA compares that cell with 0x1001")
    ck(_prog(0x041B2ECC, 8) == bytes.fromhex("1849002043f20102"),
       "Q3 a sibling predicate at 0x041B2ECC compares it with 0x3001")
    ck(struct.unpack("<I", _prog(0x041B2F30))[0] == SCREEN,
       "Q4 the literal both predicates load is 0x05EC0B4C")
    ck(PROG.read_bytes().count(struct.pack("<I", SCREEN)) == 1,
       "Q5 the cell address occurs exactly ONCE in the 9,895,936 B program (its getter's literal)")
    ram = (ROOT / "out" / "ram_reads" / "05ec0800.bin").read_bytes()
    ck(struct.unpack_from("<H", ram, SCREEN - 0x05EC0800)[0] == SCREEN_LIVE,
       "Q6 a REAL camera 1 KiB read-back holds 0x1001 at 0x05EC0B4C")

    # ---- Q2: this payload's source and code ------------------------------------------------
    hdr = (HERE / "toast79.h").read_text(encoding="utf-8")
    src = (HERE / "toast79.c").read_text(encoding="utf-8")
    ck("#define T79_UI_SCREEN      0x05EC0B4Cu" in hdr, "Q7 toast79.h defines the cell")
    ck("#define T79_SCREEN_LIVE    0x1001u" in hdr, "Q8 ... and the one value that paints")
    ck("*(volatile const u16 *)T79_UI_SCREEN" in src, "Q9 toast79.c reads it as ONE u16 load")
    dis = (HERE / "out" / "navanav.disasm.txt").read_text(encoding="utf-8", errors="replace")
    fb = dis.split("<t79_paint>:")[1].split("\n00")[0]
    eb = dis.split("<t79_erase>:")[1].split("\n00")[0]
    ck(len(re.findall(r"\bldrh\b", fb)) == 1, "Q10 the paint issues exactly ONE u16 load")
    ck(len(re.findall(r"movw\s+r\d+, #0xb4c", fb)) == 1, "Q11 the cell address is materialised inline")
    gate_code = fb.split("ldrh", 1)[1]
    gate_code = gate_code[:gate_code.index("bne")]
    ck(len(re.findall(r"\bcmp\b", gate_code)) == 1,
       "Q12 exactly ONE compare between the read and the leaving branch")
    ck("<t79_leave>" in fb and len(re.findall(r"bl\s+0x[0-9a-f]+\s+<t79_leave>", fb)) == 1,
       "Q13 the only out-of-line path from the gate is t79_leave")
    ck(len(re.findall(r"\bdsb\s+sy", eb)) == 1, "Q14 the erase ends with exactly ONE dsb sy")
    ck(len(re.findall(r"\bstr(?:\.w)?\s+r\d+, \[r\d+(?:, r\d+, lsl #2\]|\], #4)", eb)) == 2,
       "Q15 ... and has exactly TWO pixel-store instructions (one per buffer)")
    ck("0x19a2" in eb and "0x384000" in eb,
       "Q16 the erase addresses the UNCACHED alias of both buffers (0x19A2C800 / +0x384000)")
    ck("p_file" not in eb and "p_peek" not in eb and "p_poke" not in eb and "fs_" not in eb,
       "Q17 the erase does no card I/O")

    TW, TH, TILE = expected_plate("PORTRA4")
    X, Y = 384, 58

    # ---- Q3: the value matrix -- 0x1001 paints, every other value stores nothing -------------
    for name, v, paints in (("live view", 0x1001, True),
                            ("menu", 0x2001, False),
                            ("playback", 0x3001, False),
                            ("zero", 0x0000, False),
                            ("neighbour", 0x1002, False),
                            ("all ones", 0xFFFF, False)):
        m = boot()
        m.screen(v)
        n0 = len(m.alias)
        fire(m)
        ts = m.t76()
        if paints:
            ck(len(m.alias) - n0 == 2 * TW * TH,
               "Q18.%s screen=0x%04X paints both buffers (%d stores)" % (name, v, 2 * TW * TH))
            ck(m.rect_rows(OSD0, X, Y, TW, TH) == TILE,
               "Q19.%s ... the exact plate, into OSD0" % name)
            ck(m.rect_rows(OSD1, X, Y, TW, TH) == TILE,
               "Q20.%s ... and OSD1" % name)
            ck(ts["on"] == 1 and ts["gate"] == 1, "Q21.%s ... and `on` is published" % name)
        else:
            ck(len(m.alias) == n0, "Q18.%s screen=0x%04X stores NOTHING" % (name, v))
            ck(ts["on"] == 0 and erases(m) == 0,
               "Q19.%s ... and owes no erase (nothing was ever painted)" % name)
            ck(scr_last(m) == v, "Q20.%s ... while the gate did read the value" % name)

    # ---- Q4: the leaving edge erases the rectangle ONCE, alpha=0, both buffers ---------------
    for name, v in (("menu", 0x2001), ("playback", 0x3001), ("zero", 0x0000)):
        m = boot()
        fire(m)                                        # painted in the live view
        ck(m.t76()["on"] == 1, "Q22.%s the live view painted (on == 1)" % name)
        before = m.rd(OSD0, OSD_LEN)
        m.screen(v)
        n1 = len(m.alias)
        fire(m)                                        # THE LEAVING EDGE
        ts = m.t76()
        ck(len(m.alias) - n1 == 2 * TW * TH,
           "Q23.%s leaving to 0x%04X erases exactly the rect, both buffers" % (name, v))
        ck(m.rect_rows(OSD0, X, Y, TW, TH) == [[TRANSPARENT] * TW for _ in range(TH)],
           "Q24.%s ... every erased word in OSD0 is alpha=0" % name)
        ck(m.rect_rows(OSD1, X, Y, TW, TH) == [[TRANSPARENT] * TW for _ in range(TH)],
           "Q25.%s ... and OSD1" % name)
        ck(erases(m) == 1 and ts["on"] == 0, "Q26.%s ... counted exactly once (erases=1, on=0)" % name)
        ck(scr_last(m) == v, "Q27.%s ... and the value it left on is recorded (0x%04X)" % (name, v))
        # outside the rect: not one byte may change (rule 4/5)
        after = m.rd(OSD0, OSD_LEN)
        bad = 0
        for r in range(0, 480):
            row = (Y + r) if r < TH else r
            if Y <= r < Y + TH:
                lo, hi = X * 4, (X + TW) * 4
                bad += sum(1 for i in range(0, lo) if before[r * OSD_STR + i] != after[r * OSD_STR + i])
                bad += sum(1 for i in range(hi, OSD_STR) if before[r * OSD_STR + i] != after[r * OSD_STR + i])
            else:
                bad += sum(1 for i in range(0, OSD_STR) if before[r * OSD_STR + i] != after[r * OSD_STR + i])
        ck(bad == 0, "Q28.%s ... and not one byte outside the rect changed (visible window)" % name)
        n2 = len(m.alias)
        for _ in range(5):
            fire(m)
        ck(len(m.alias) == n2 and erases(m) == 1,
           "Q29.%s five more frames store NOTHING and do NOT erase again" % name)
        ck(scr_last(m) == v, "Q30.%s ... the gate kept reading the same value" % name)

    # ---- Q5: back to the live view -- FIRST frame repaints ----------------------------------
    m = boot()
    fire(m)
    m.screen(0x2001)
    fire(m)
    m.screen(0x1001)
    n = len(m.alias)
    fire(m)
    ts = m.t76()
    ck(len(m.alias) - n == 2 * TW * TH,
       "Q31 the FIRST exchange back in the live view repaints both buffers")
    ck(m.rect_rows(OSD0, X, Y, TW, TH) == TILE and m.rect_rows(OSD1, X, Y, TW, TH) == TILE,
       "Q32 ... the full plate, cell for cell, in both buffers")
    ck(ts["on"] == 1 and erases(m) == 1, "Q33 ... on=1 again, and the erase count did not move")
    m.screen(0x3001)
    fire(m)
    ck(erases(m) == 2, "Q34 a SECOND leaving edge erases again (once per edge, not per flight)")

    # ---- Q6: the cost -- exactly one u16 read per exchange ----------------------------------
    m = boot()
    ck(len(m.scr_reads) == 1,
       "Q35 entry reads the cell once (the log's tscreen); the gate is not in entry")
    m.scr_reads.clear()
    fire(m)
    ck(len(m.scr_reads) == 1, "Q36 one live-view exchange reads it exactly once")
    ck(m.scr_reads[0][1] == SCREEN and m.scr_reads[0][2] == 2,
       "Q37 ... a single 2-byte read at 0x05EC0B4C", str(m.scr_reads[0]))
    m.scr_reads.clear()
    m.screen(0x2001)
    fire(m)
    ck(len(m.scr_reads) == 1, "Q38 the leaving edge reads it exactly once")
    m.scr_reads.clear()
    for _ in range(30):
        fire(m)
    ck(len(m.scr_reads) == 30, "Q39 30 menu exchanges -> exactly 30 reads (constant cost)")

    # ---- Q7: TOASTGATE=0 -- navv77's behaviour, no read, no erase ---------------------------
    m = boot(b"TOASTGATE=0\n")
    ck(m.t76()["gate"] == 0, "Q40 TOASTGATE=0 parses into gate=0")
    m.screen(0x2001)
    m.scr_reads.clear()
    n = len(m.alias)
    fire(m)
    ck(len(m.scr_reads) == 0, "Q41 TOASTGATE=0 never reads the criterion (not even once)")
    ck(len(m.alias) - n == 2 * TW * TH, "Q42 ... and paints in the menu: navv77's behaviour")
    ck(erases(m) == 0, "Q43 ... and never erases")
    ck(m.fields().get("tgate") == "0", "Q44 ... and the log says tgate=0")
    m = boot()
    ck(m.t76()["gate"] == 1 and m.fields().get("tgate") == "1",
       "Q45 TOASTGATE defaults to 1 (live-view only) and the log says so")
    f = m.fields()
    ck(re.fullmatch(r"0x[0-9A-F]{4}", f.get("tscreen", "")) is not None,
       "Q46 the log carries tscreen=0x%04X", f.get("tscreen"))

    # ---- Q8: the telemetry carries the criterion's real value to the NEXT boot's log ---------
    m = boot()
    fire(m)
    m.screen(0x2001)
    fire(m)                                             # erase
    for _ in range(150):
        fire(m)                                         # >= one periodic telemetry publish
    tel = m.rd(0x00B2F200, 32)
    ck(struct.unpack_from("<I", tel, 0)[0] == 0x3154564E, "Q47 the telemetry block is valid (NVT1)")
    ck(struct.unpack_from("<I", tel, 24)[0] == 0x2001,
       "Q48 ... +24 holds the last UI-screen value the gate read (0x2001)")
    ck(struct.unpack_from("<I", tel, 28)[0] == 1, "Q49 ... +28 holds the erase count (1)")
    cfg2 = b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLUTCYCLE=1\nLOOKS=6\n"
    T65.BIN = BIN
    m2 = M79(cfg2, look_files(6), {0x00B2F200: tel})
    m2.watch()
    m2.entry()
    f2 = m2.fields()
    ck(f2.get("tscr") == "0x2001", "Q50 the next boot logs tscr=0x2001 (the real criterion value)")
    ck(f2.get("terase") == "1", "Q51 ... and terase=1")

    # ---- Q9: the erase follows the rectangle, and refuses an out-of-window one --------------
    for pos, (cx, py) in sorted(POS.items()):
        m = boot(b"TOASTPOS=%d\n" % pos)
        fire(m)
        ts = m.t76()
        x = cx - (ts["tw"] >> 1)
        ck((ts["x"], ts["y"]) == (x, py), "Q52.%d TOASTPOS=%d places the plate at (%d,%d)"
           % (pos, pos, x, py))
        m.screen(0x2001)
        fire(m)
        ck(m.rect_rows(OSD0, x, py, TW, TH) == [[TRANSPARENT] * TW for _ in range(TH)],
           "Q53.%d ... and the erase uses THAT rectangle" % pos)
        ck(m.rd(OSD0 + (py - 1) * OSD_STR + x * 4, 4) == struct.pack("<I", CAM_WORD),
           "Q54.%d ... the row above is untouched" % pos)
    m = boot()
    fire(m)
    m.uc.mem_write(SYMS["g_t79"] + 5 * 4, struct.pack("<I", 900))    # published x = 900
    n = len(m.alias)
    m.screen(0x2001)
    fire(m)
    ck(len(m.alias) == n,
       "Q55 an out-of-window published rect erases NOTHING (the window rule covers the erase)")

    # ---- Q10: the live view is byte-identical to the previous build, navv78 -------------
    def painted_rect(payload, screen_value, extra=b""):
        T65.BIN = payload
        cfg = b"LUTMODE=0\nLUTSEL0=0\nLUTHOLD=600\nLUTCYCLE=1\nLOOKS=6\n" + extra
        mm = M79(cfg, look_files(6), None)
        mm.watch()
        mm.entry()
        mm.screen(screen_value)
        fire(mm)
        out = (mm.rect_rows(OSD0, X, Y, TW, TH), mm.rect_rows(OSD1, X, Y, TW, TH),
               mm.rd(OSD0, OSD_LEN), mm.rd(OSD1, OSD_LEN))
        T65.BIN = BIN
        return out

    if NAV78.is_file():
        r78 = painted_rect(NAV78, SCREEN_LIVE)
        r79 = painted_rect(BIN, SCREEN_LIVE)
        ck(r79[0] == r78[0], "Q56 screen=0x1001: OSD0 rectangle is byte-identical to navv78")
        ck(r79[1] == r78[1], "Q57 ... and OSD1")
        ck(r79[2] == r78[2] and r79[3] == r78[3],
           "Q58 ... and the WHOLE 1280x720 buffers are identical (3.7 MiB each)")
        r79off = painted_rect(BIN, 0x2001, b"TOASTGATE=0\n")
        ck(r79off[0] == r78[0] and r79off[1] == r78[1],
           "Q59 TOASTGATE=0 in the menu paints exactly what navv78 painted in the live view")
        ck(r79off[2] == r78[2] and r79off[3] == r78[3], "Q60 ... whole buffers again")
    else:
        ck(False, "Q56-60 navv78's flat artifact is missing (out/GX9LDR_NAVV78.BIN)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(BIN))
    a = ap.parse_args()
    bin_path = Path(a.bin)
    print("navv79 gate --", bin_path)
    if not bin_path.is_file():
        raise SystemExit("no image: %s" % bin_path)
    T65.BIN = bin_path
    load_syms(bin_path)
    part_zero_task(bin_path)
    part_hook(bin_path)
    part_relay()
    part_plate()
    part_gate(bin_path)
    print("\nSUMMARY checks=%d fails=%d" % (CHECKS, FAILS))
    if FAILED:
        print("FAILED:")
        for f in FAILED:
            print("  -", f)
        return 1
    print("PASS -- navv79: no-task firmware + the plate + the live-view gate, sites==1, 12 B,")
    print("12-name table (E100@9, C800T@10, OFF@11), LOOKS=12, and only 0x1001 paints.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
