#!/usr/bin/env python3
"""test_planepin_unicorn.py -- T147: run the REAL module and the REAL firmware bytes.

What is proved here, in the order the assertions run:

  A. anchor bytes: the two hook sites, their continuations, the applier's only caller, and
     the nine sites the live GX9 log printed in out/hwlogs/20261206/L3-zh-NOVAHOLD.LOG are
     all still exactly those bytes in out/gx9_dec/*.bin.  (The report's table is generated
     from the same words, so a firmware change cannot leave the table "plausible".)
  B. stub shape: the assembled 28-byte trampolines replay the displaced instructions, load
     the literal at +0x18 and branch to the analysed continuation -- decoded from the bytes,
     not from the source.
  C. pin hook: the compiled planepin_hook() rewrites descriptor field [8] before the setter
     body reads it, keeps every other entry register (r0/r1/lr/SP) intact, and does nothing
     for a foreign selector, a foreign buffer, a disabled arm or an unproven target.
  D. pin end-to-end: the REAL setter body 0x0405F850..0x0405F9xx (memset/memcpy implemented,
     other callees stubbed to 0) copies the pinned address into the plane-table record at
     0x05F8D890+0x0c.  The negative control (hook disarmed) copies the firmware's address.
  E. applier hook: the REAL builder 0x0406C2B2 builds v[0..10] from a visibility mask, the
     patched applier entry runs our hook, and the REAL applier body 0x0407F9AA hands the
     four sub-records out with the overlay modes zeroed and the UI mode restored.  The
     sub-records are the firmware's own argument marshalling, captured at the callee entry.
  F. semantics of "mode 0": the REAL sub-applier 0x040661B8 (self-contained, no calls) is
     run with the mode triple our hook produces {0,0,0} and with a control {1,1,1}; the
     layer shadow words at 0x05EE5DE4+out*0x400+{0x4c,0xac,0x10c} show the enable bits
     cleared only for mode 0.  This is why "force 0" means "layer off".
  G. fail-closed: a one-byte drift at either site, a wrong continuation, a taken stub slot,
     an arm() with an unproven buffer and a latch() on a malformed record all end with
     NOTHING patched and nothing written.

Run:  python port/gx9/planepin/test_planepin_unicorn.py
(the test builds nothing; run build_planepin.sh first -- it is part of the gate)
"""
import os
import struct
import sys

from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_MODE_THUMB, UC_HOOK_CODE)
from unicorn.arm_const import (UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_CPSR)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))

# ---------------------------------------------------------------- firmware ---
SEGS = {
    "program": (0x03E80000, os.path.join(ROOT, "out", "gx9_dec", "03_program.bin")),
    "pb1":     (0x047F0000, os.path.join(ROOT, "out", "gx9_dec", "05_postboot1.bin")),
}
IMG = os.path.join(HERE, "out", "planepin.bin")
SYM = os.path.join(HERE, "out", "planepin.sym")
STUBV = open(os.path.join(HERE, "out", "stubv.bin"), "rb").read()
STUBS = open(os.path.join(HERE, "out", "stubs.bin"), "rb").read()

# ------------------------------------------------- constants (must match planepin.h) ---
VIS_ENTRY, VIS_ORIG, VIS_CONT = 0x0407F9AA, 0xB0CEB510, 0x0407F9AE
SRC_ENTRY, SRC_ORIG, SRC_CONT = 0x0405F850, 0x4FF0E92D, 0x0405F854
BUILDER_CALL, BUILDER_W0 = 0x0406C368, 0xFB1FF013
BUILDER = 0x0406C2B2
VIS_BODY = 0x0407F9AA
SUB_D, SUB_B, SUB_C, SUB_A = 0x040659AC, 0x040661B8, 0x040664F8, 0x04066622
SEL_MAP_FN = 0x0405FC5A
PLANE_TAB = 0x05F8D890
PLANE_SLOT = 0x44
BLOCK_BASE, BLOCK_STRIDE = 0x05EE5DE4, 0x400
BLK_L0, BLK_L1, BLK_L2, BLK_UI = 0x04C, 0x0AC, 0x10C, 0x190
UI_MODE_TAB = 0x05EC4144
MASK_CACHE = 0x05EC4140        # u8 per output: the builder's "last applied mask" cache
SCR_LCD, REC_OFF = 0x07F98248, 0x2C
REC = 0x07F98198
FB_A, FB_B = 0x09DB0800, 0x09A2C800
STUB_V_BASE, STUB_S_BASE, STUB_LEN, STUB_HOOK_OFF = 0x03E9F0C8, 0x03E9F0E4, 28, 0x18
STUB_SLOT, STUB_SLOT_LEN = 0x03E9F098, 104
FW_DCACHE, FW_ICACHE = 0x0432688C, 0x043269A0
MODULE_BASE = 0x00A13000
STACK_TOP = 0x0A008000
RET_TRAP = 0x0F000000

# the nine probe rows of the live log, as (name, address, u32@site, u32@site+4)
LIVE_NINE = [
    ("SWAP",    0x0480A442, 0xB5704A40, 0x460C3A14),
    ("VISSITE", 0x0406C368, 0xFB1FF013, 0x4005F80B),
    ("VISFN",   0x0407F9AA, 0xB0CEB510, 0x21984604),
    ("LOCKA",   0x0406C278, 0x460DB570, 0x21C0F44F),
    ("LOCKR",   0x0406C6D6, 0xF44FB5F8, 0x680D22C0),
    ("EGLW",    0x047F83AE, 0xF243B570, 0xF7FE0500),
    ("PLANE",   0x0405F850, 0x4FF0E92D, 0x4604B0B5),
    ("DCACHE",  0x0432688C, 0xE92D4030, 0xE24DD00C),
    ("UITASK",  0x03F6D5B4, 0xFC2FF2AD, 0xD03D1C81),
]

PASS = []
FAIL = []
GROUP = {"name": "?", "counts": {}}


def ck(cond, what):
    (PASS if cond else FAIL).append(what)
    g = GROUP["name"]
    GROUP["counts"][g] = GROUP["counts"].get(g, 0) + 1
    if not cond:
        print("  [FAIL]", what)


def group(name):
    GROUP["name"] = name
    print(f"{name}")


def rd32(data, addr):
    return struct.unpack_from("<I", data, addr)[0]


# ------------------------------------------------------------------ machine ---
class Machine:
    """One emulated camera: the two code segments, the RAM the hooks touch, the module."""

    def __init__(self, load_module=True, sub_capture=True):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.seg = {}
        for name, (base, path) in SEGS.items():
            d = open(path, "rb").read()
            self.seg[name] = (base, d)
            size = (len(d) + 0xFFF) & ~0xFFF
            self.uc.mem_map(base, size)
            self.uc.mem_write(base, d)
        # RAM: the loader slot, the payload image, display/plane data, the two buffers,
        # the surface record, a scratch stack and the return trap.
        for base, size in (
            (0x00A13000, 0x20000),      # module image + .bss
            (0x00000000 + 0x03E9F000, 0x1000),   # loader slot + its 104 B padding
            (0x05E80000, 0x100000),     # 0x05EE5DE4 display blocks .. 0x05EC4144 tables
            (0x05F80000, 0x20000),      # plane table 0x05F8D890, mask cache 0x05F8D794
            (0x07F00000, 0x100000),     # screen table / surface record
            (0x09500000, 0x200000),     # framebuffer pair window (covers both)
            (0x09F00000, 0x10000),      # scratch
            (0x0A000000, 0x10000),      # stack
            (RET_TRAP, 0x1000),
        ):
            try:
                self.uc.mem_map(base, size)
            except Exception:
                pass
        # the borrowed padding really is 0xFF on a fresh camera
        self.uc.mem_write(STUB_SLOT, b"\xff" * STUB_SLOT_LEN)
        self.mem_write(STACK_TOP - 4, b"\x00\x00\x00\x00")
        self.uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
        self.sym = {}
        for ln in open(SYM, encoding="utf-8"):
            p = ln.split()
            if len(p) == 3:
                self.sym[p[2]] = int(p[0], 16)
        if load_module:
            self.uc.mem_write(MODULE_BASE, open(IMG, "rb").read())
        self.calls = {}
        self.stubs = {}
        self.capture = {}
        self.sub_capture = sub_capture
        self._hooked = set()
        self.uc.hook_add(UC_HOOK_CODE, self._code, begin=0, end=0xFFFFFFFF)

    # --- memory helpers ---
    def mem(self, addr, n):
        return bytes(self.uc.mem_read(addr, n))

    def mem_write(self, addr, b):
        self.uc.mem_write(addr, b)

    def w32(self, addr, v):
        self.uc.mem_write(addr, struct.pack("<I", v & 0xFFFFFFFF))

    def r32(self, addr):
        return struct.unpack("<I", self.mem(addr, 4))[0]

    # --- firmware callees we replace ---
    def stub(self, addr, fn):
        self.stubs[addr] = fn

    def _fake_ret(self, value=0, r1=None):
        uc = self.uc
        lr = uc.reg_read(UC_ARM_REG_LR)
        uc.reg_write(UC_ARM_REG_R0, value & 0xFFFFFFFF)
        if r1 is not None:
            uc.reg_write(UC_ARM_REG_R1, r1 & 0xFFFFFFFF)
        # unicorn derives the Thumb bit from the value written to PC, which is exactly
        # what a real bx/blx does: lr|1 => Thumb, lr even => ARM (the cache routines).
        uc.reg_write(UC_ARM_REG_PC, lr)

    def _code(self, uc, address, size, _ud):
        self.calls[address] = self.calls.get(address, 0) + 1
        if address in self.stubs:
            self.stubs[address](self)
            return
        if self.sub_capture and address in (SUB_D, SUB_B, SUB_C, SUB_A):
            self.capture[address] = uc.reg_read(UC_ARM_REG_R0)
            self._fake_ret()
            return
        if address in (FW_DCACHE, FW_ICACHE):
            self._fake_ret()             # ARM-mode cache maintenance: count and skip
            return
        if RET_TRAP <= address < RET_TRAP + 0x1000:
            uc.emu_stop()

    # --- calls ---
    def call(self, addr, args=(), timeout=2_000_000):
        uc = self.uc
        for i, a in enumerate(args):
            uc.reg_write([UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3][i], a & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_LR, RET_TRAP | 1)
        uc.reg_write(UC_ARM_REG_SP, STACK_TOP - 0x40)
        try:
            uc.emu_start((addr | 1) & 0xFFFFFFFF, RET_TRAP, count=timeout)
        except Exception as exc:                       # noqa: BLE001
            raise RuntimeError(f"emulation at 0x{addr:08X} failed: {exc}") from exc
        return uc.reg_read(UC_ARM_REG_R0)

    def run_between(self, start, stop_pc, timeout=2_000_000):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_LR, RET_TRAP | 1)
        uc.emu_start((start | 1) & 0xFFFFFFFF, stop_pc, count=timeout)

    def state(self):
        st = self.sym["pp_st"]
        return [self.r32(st + 4 * i) for i in range(32)]

    def install(self):
        return self.call(self.sym["planepin_install"])

    def arm(self, front, flags=1):
        return self.call(self.sym["planepin_arm"], (front, flags))


# ============================================================== A: anchors ====
def test_anchors():
    group("A. anchor bytes (the report table is machine-checked)")
    seg = {n: (b, d) for n, (b, path) in SEGS.items() for d in [open(path, "rb").read()]}

    def read(addr, n):
        for base, d in seg.values():
            if base <= addr < base + len(d):
                return d[addr - base:addr - base + n]
        return None

    for name, addr, w0, w1 in LIVE_NINE:
        got = read(addr, 8)
        ok = got is not None and rd32(got, 0) == w0 and rd32(got, 4) == w1
        if not ok:
            print(f"    {name} 0x{addr:08X}: image says {got.hex() if got else None}")
        ck(ok, f"A1 {name} 0x{addr:08X} == live-log 0x{w0:08X},0x{w1:08X}")
    # the two displaced prologues are exactly the branch's 4 bytes
    ck(rd32(read(VIS_ENTRY, 4), 0) == VIS_ORIG, f"A2 applier entry u32 == 0x{VIS_ORIG:08X} (push/sub)")
    ck(rd32(read(SRC_ENTRY, 4), 0) == SRC_ORIG, f"A3 setter entry u32 == 0x{SRC_ORIG:08X} (push.w)")
    ck(struct.unpack_from("<H", read(VIS_CONT, 2))[0] == 0x4604, "A4 applier continuation 0x0407F9AE == mov r4,r0")
    ck(struct.unpack_from("<H", read(SRC_CONT, 2))[0] == 0xB0B5, "A5 setter continuation 0x0405F854 == sub sp,#0xd4")
    ck(rd32(read(BUILDER_CALL, 4), 0) == BUILDER_W0, "A6 the applier's caller 0x0406C368 == bl 0x0407F9AA")
    # the selector->slot map the pin relies on: 6->0, 18->1, 19->2, 20->3
    m = read(SEL_MAP_FN, 0x1E)
    ck(m[:2] == b"\x01\x46", "A7 selector map fn starts with mov r1,r0")
    ck(b"\x06\x29" in m and b"\x12\x29" in m and b"\x13\x29" in m and b"\x14\x29" in m,
       "A8 selector map compares against 6 / 0x12 / 0x13 / 0x14")
    # the block base and the three layer offsets the applier sub-functions use
    lit = rd32(read(0x040665B0, 4), 0)
    ck(lit == BLOCK_BASE, f"A9 sub-applier B's block literal 0x{lit:08X} == 0x{BLOCK_BASE:08X}")
    ck(rd32(read(0x040665AC, 4), 0) == 0x043352EC, "A10 sub-applier B's per-output table 0x043352EC")
    # the plane table base the setter computes: 0x05F8D7D0 + 0xC0 == the probed slot
    ck(rd32(read(0x0405FAB8, 4), 0) + 0xC0 == PLANE_TAB, "A11 setter out==0 destination base + 0xC0 == 0x05F8D890")
    ck(rd32(read(0x0405FCB8, 4), 0) == PLANE_TAB, "A12 setter out==1 destination base == 0x05F8D890")


# ============================================================ B: stub shape ====
def test_stubs():
    group("B. the assembled trampolines")
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    md.detail = False
    for name, blob, base, cont, orig in (
        ("stubv", STUBV, STUB_V_BASE, VIS_CONT, VIS_ORIG),
        ("stubs", STUBS, STUB_S_BASE, SRC_CONT, SRC_ORIG),
    ):
        ck(len(blob) == STUB_LEN, f"B1 {name} is exactly {STUB_LEN} B (got {len(blob)})")
        ck(rd32(blob, 0x10) == orig, f"B2 {name} replays the displaced u32 0x{orig:08X}")
        ck(rd32(blob, STUB_HOOK_OFF) == 0, f"B3 {name} literal at +0x18 is the 0 placeholder")
        insns = [f"{i.mnemonic} {i.op_str}" for i in md.disasm(blob, base)]
        br = [i for i in md.disasm(blob[0x14:0x18], base + 0x14)]
        ck(bool(br) and br[0].mnemonic == "b.w", f"B4 {name} ends with a b.w at +0x14")
        ck(bool(br) and int(br[0].op_str.lstrip("#"), 16) == cont,
           f"B5 {name} b.w lands on 0x{cont:08X} (decoded {br[0].op_str if br else '?'})")
        ck("blx ip" in " ".join(insns), f"B6 {name} calls through ip (position of the hook is a literal)")
        ck(insns[1] in ("movs r1, #0", "movs r1, #1"), f"B7 {name} sets the which argument ({insns[1]})")
    ck(STUBV[4:6] != STUBS[4:6], "B8 the two stubs differ exactly in their which argument")
    ck(STUB_V_BASE + STUB_LEN == STUB_S_BASE, "B9 the two stubs are contiguous")
    ck(STUB_S_BASE + STUB_LEN == STUB_SLOT + STUB_SLOT_LEN, "B10 they end exactly at the slot end")
    ck(STUB_SLOT + 48 == STUB_V_BASE, "B11 they start exactly after NOVAHOLD's 48 B swap stub")


# ================================================================= C: hooks ====
def test_hook_pin_unit():
    group("C. the pin hook in isolation (real compiled code, real site bytes)")
    m = Machine()
    ck(m.install() == 0, "C1 install() == 0")
    st = m.state()
    ck(st[0] == 0x4E495050, "C2 state magic 'PPIN'")
    ck(st[15] == 1, "C3 PP_INSTALLED == 1")
    ck(m.r32(VIS_ENTRY) != VIS_ORIG and m.r32(SRC_ENTRY) != SRC_ORIG, "C4 both sites are patched")
    ck(m.r32(STUB_V_BASE + STUB_HOOK_OFF) & 1 == 1, "C5 the hook literal is odd (Thumb bit, rules 9)")
    ck(m.r32(STUB_V_BASE + STUB_HOOK_OFF) == (m.sym["planepin_hook"] | 1),
       "C6 the literal is planepin_hook|1")
    ck(m.calls.get(FW_DCACHE, 0) > 0 and m.calls.get(FW_ICACHE, 0) > 0,
       "C7 install() cleaned the D-cache and invalidated the I-cache")

    # --- a descriptor the firmware would hand to the setter
    s = 0x09F00000
    m.w32(s + 0, 0)              # out
    m.w32(s + 4, 6)             # sel = UI plane
    m.w32(s + 8, FB_A | 0x10000000)   # source = the other measured buffer, bus bit set
    m.w32(s + 0xC, 0x1400)
    m.w32(s + 0x18, 864)
    m.w32(s + 0x1C, 480)
    before = m.mem(s, 0x20)

    m.arm(FB_B, 1)
    sp0 = STACK_TOP - 0x40
    m.uc.reg_write(UC_ARM_REG_SP, sp0)
    m.uc.reg_write(UC_ARM_REG_R0, s)
    m.uc.reg_write(UC_ARM_REG_R1, 0x1234)
    m.uc.reg_write(UC_ARM_REG_LR, RET_TRAP | 1)
    m.run_between(SRC_ENTRY, SRC_CONT)
    ck(m.r32(s + 8) == (FB_B | 0x10000000), "C8 pin rewrote the source to F|bus (0x09A2C800|0x10000000)")
    ck(m.r32(s + 0xC) == 0x1400 and m.r32(s + 0x18) == 864 and m.r32(s + 0x1C) == 480,
       "C9 pin left every other descriptor field alone")
    ck(m.uc.reg_read(UC_ARM_REG_R0) == s and m.uc.reg_read(UC_ARM_REG_R1) == 0x1234,
       "C10 the stub restored r0/r1 for the firmware body")
    ck(m.uc.reg_read(UC_ARM_REG_SP) == sp0 - 36, "C11 the stub replayed push.w {r4-r11,lr} (SP == S-36)")
    ck(m.mem(sp0 - 36, 4) == b"\x00\x00\x00\x00", "C12 nothing else was pushed onto the firmware stack")
    ck(m.r32(s) == 0 and m.r32(s + 4) == 6, "C13 the descriptor's out/sel were not touched")

    # --- pass-through cases: every one of them must leave the descriptor byte-identical
    def try_passthrough(label, desc, armed_front, expect_no_write=True):
        mm = Machine()
        mm.install()
        mm.mem_write(s, desc)
        if armed_front is None:
            mm.arm(FB_B, 1)
            mm.call(mm.sym["planepin_disarm"])
        else:
            mm.arm(armed_front, 1)
        snap = mm.mem(s, 0x20)
        mm.uc.reg_write(UC_ARM_REG_SP, STACK_TOP - 0x40)
        mm.uc.reg_write(UC_ARM_REG_R0, s)
        mm.uc.reg_write(UC_ARM_REG_R1, 0)
        mm.uc.reg_write(UC_ARM_REG_LR, RET_TRAP | 1)
        mm.run_between(SRC_ENTRY, SRC_CONT)
        ck(mm.mem(s, 0x20) == snap, f"C14 {label}: descriptor untouched")

    def desc(sel=6, src=FB_A):
        return struct.pack("<8I", 0, sel, src, 0x1400, 0, 0, 864, 480)

    try_passthrough("sel=4 (not the gfx plane)", desc(sel=4), FB_B)
    try_passthrough("out=1 with the default flags (second output is opt-in)",
                    struct.pack("<8I", 1, 6, FB_A, 0x1400, 0, 0, 864, 480), FB_B)
    try_passthrough("source is a foreign buffer", desc(src=0x09123400), FB_B)
    try_passthrough("disarmed", desc(), None)

    mm1 = Machine()
    mm1.install()
    mm1.arm(FB_B, 3)                       # PP_FLAG_VIS_ON | PP_FLAG_PIN_OUT1
    mm1.mem_write(s, struct.pack("<8I", 1, 6, FB_A, 0x1400, 0, 0, 864, 480))
    mm1.uc.reg_write(UC_ARM_REG_SP, STACK_TOP - 0x40)
    mm1.uc.reg_write(UC_ARM_REG_R0, s)
    mm1.uc.reg_write(UC_ARM_REG_LR, RET_TRAP | 1)
    mm1.run_between(SRC_ENTRY, SRC_CONT)
    ck(mm1.r32(s + 8) == FB_B, "C14b with PP_FLAG_PIN_OUT1 the out=1 descriptor is pinned too")

    # arm() refuses anything but the measured pair, and then the hook is inert
    mm = Machine()
    mm.install()
    why = mm.arm(0x09123400, 1)
    ck(why == 1, f"C15 arm(foreign front) refused with PP_REF_ARM_FRONT (got {why})")
    ck(mm.state()[1] == 0, "C16 a refused arm leaves PP_ARMED == 0")
    mm.mem_write(s, desc())
    snap = mm.mem(s, 0x20)
    mm.uc.reg_write(UC_ARM_REG_SP, STACK_TOP - 0x40)
    mm.uc.reg_write(UC_ARM_REG_R0, s)
    mm.uc.reg_write(UC_ARM_REG_LR, RET_TRAP | 1)
    mm.run_between(SRC_ENTRY, SRC_CONT)
    ck(mm.mem(s, 0x20) == snap, "C17 after a refused arm the hook writes nothing")


# ========================================================== D: pin end-to-end ==
def test_pin_end_to_end():
    group("D. the pin reaches the plane-table record (real setter body)")
    for armed, want, label in ((True, FB_B | 0x10000000, "armed"), (False, FB_A | 0x10000000, "disarmed control")):
        m = Machine()
        m.install()

        def bzero(uc_m):
            # 0x041B4CB8 is ARM-mode `bzero(dst=r0, len=r1)` (mov r2,#0 then stores zeros)
            dst, n = uc_m.uc.reg_read(UC_ARM_REG_R0), uc_m.uc.reg_read(UC_ARM_REG_R1)
            uc_m.mem_write(dst, b"\x00" * n)
            uc_m._fake_ret(0)

        def memcpy(uc_m):
            dst, src, n = uc_m.uc.reg_read(UC_ARM_REG_R0), uc_m.uc.reg_read(UC_ARM_REG_R1), uc_m.uc.reg_read(UC_ARM_REG_R2)
            uc_m.mem_write(dst, uc_m.mem(src, n))
            uc_m._fake_ret(0)

        m.stub(0x041B4CB8, bzero)
        m.stub(0x041B4D0C, memcpy)
        for a in (0x0406E602, 0x0406E60A, 0x0407FE3C, 0x0408D25C, 0x0405F130,
                  0x0406C5F2, 0x0406C6B0, 0x0405FC26):
            m.stub(a, lambda mm: mm._fake_ret(0))
        # the display-state block the setter compares/updates (0x05EC414C + 0x10/0x14/0x1c)
        m.w32(0x05EC41E0, 0)
        s = 0x09F00000
        m.mem_write(s, struct.pack("<8I", 0, 6, FB_A | 0x10000000, 0x1400, 0, 0, 864, 480))
        m.mem_write(PLANE_TAB, b"\x00" * PLANE_SLOT)
        if armed:
            m.arm(FB_B, 1)
        m.uc.reg_write(UC_ARM_REG_R0, s)
        m.uc.reg_write(UC_ARM_REG_R1, 0)
        # enter at the PATCHED SITE so the stub, the hook and then the real body all run;
        # stop just after the record copy (the function's own memcpy into the plane table).
        m.run_between(SRC_ENTRY, 0x0405FB52)
        rec = m.mem(PLANE_TAB, PLANE_SLOT)
        got_out, got_sel, got_src = struct.unpack_from("<I", rec, 4)[0], struct.unpack_from("<I", rec, 8)[0], struct.unpack_from("<I", rec, 0xC)[0]
        ck(got_src == want, f"D1 {label}: record +0x0c == 0x{want:08X} (got 0x{got_src:08X})")
        ck(got_out == 0 and got_sel == 6, f"D2 {label}: record +0x04/+0x08 == out 0 / sel 6 (got {got_out}/{got_sel})")
        ck(struct.unpack_from("<I", rec, 0x14)[0] == (0x1400 + 0x3F) >> 6,
           f"D3 {label}: record +0x14 == stride/64 (the probe's sq=0x50)")
        ck(struct.unpack_from("<I", rec, 0x18)[0] == 864 and struct.unpack_from("<I", rec, 0x1C)[0] == 480,
           f"D4 {label}: record +0x18/+0x1c == 864/480")


# ====================================================== E: applier end-to-end ==
def test_applier_end_to_end():
    group("E. builder -> patched applier entry -> real applier body -> sub-records")

    def run_chain(armed, mask, ui_mode):
        m = Machine()
        m.install()
        def bzero(mm):
            mm.mem_write(mm.uc.reg_read(UC_ARM_REG_R0), b"\x00" * mm.uc.reg_read(UC_ARM_REG_R1))
            mm._fake_ret(0)
        m.stub(0x041B4CB8, bzero)
        m.stub(0x0405F2E6, lambda mm: mm._fake_ret(0))
        m.stub(0x0405F2CC, lambda mm: mm._fake_ret(0))
        m.w32(UI_MODE_TAB + 0, ui_mode)
        m.w32(UI_MODE_TAB + 4, ui_mode)
        # force=1 means "re-apply the CACHED combined mask" (the builder loads
        # [0x05F8D794+out] and skips the change test), so the cache must hold the mask.
        m.mem_write(MASK_CACHE, bytes([mask & 0xFF, mask & 0xFF]))
        if armed:
            m.arm(FB_B, 1)
        # builder(out=0, mask, force=1) -- the applier entry is patched, so this walks
        # through our stub + hook and then through the real applier body.
        m.call(BUILDER, (0, mask, 1))
        return m

    # bit7 = output on, bit4/bit5 = PIC1/PIC2, bit0/1/2 = the three overlay layers on,
    # bit3 clear => the builder produces v[7] == 0 (the case our UI guard exists for).
    mask = 0x80 | 0x10 | 0x20 | 0x01 | 0x02 | 0x04
    m = run_chain(armed=True, mask=mask, ui_mode=1)
    ck(SUB_B in m.capture, "E1 the real applier body called the layer sub-applier")
    if SUB_B in m.capture:
        p = m.capture[SUB_B]
        vals = [m.r32(p + 8), m.r32(p + 0xC), m.r32(p + 0x10)]
        ck(vals == [0, 0, 0], f"E2 the three layer modes handed to 0x040661B8 are 0 (got {vals})")
        ck(m.r32(p) == 0 and m.r32(p + 4) == 0, "E3 the sub-record keeps out=0 and cmd=0")
    ck(SUB_C in m.capture, "E4 the real applier body called the UI-plane sub-applier")
    if SUB_C in m.capture:
        ui = m.r32(m.capture[SUB_C] + 8)
        ck(ui == 1, f"E5 v[7]==0 was restored from the firmware's own mode table (got {ui})")
    ck(SUB_D in m.capture and SUB_A in m.capture, "E6 the other two sub-appliers were reached")
    ck(m.state()[6] == 1 and m.state()[7] == 1, "E7 counters: one vis force, one UI restore")

    # control: not armed -> the firmware's own modes reach the sub-applier untouched
    m2 = run_chain(armed=False, mask=mask, ui_mode=1)
    if SUB_B in m2.capture:
        p = m2.capture[SUB_B]
        vals = [m2.r32(p + 8), m2.r32(p + 0xC), m2.r32(p + 0x10)]
        ck(vals == [1, 1, 1], f"E8 control (disarmed): the mask's own modes reach it (got {vals})")
    if SUB_C in m2.capture:
        ck(m2.r32(m2.capture[SUB_C] + 8) == 0, "E9 control: v[7] stays 0 when the firmware says so")

    # UI mode table says 0 -> we must not invent a mode
    m3 = run_chain(armed=True, mask=mask, ui_mode=0)
    if SUB_C in m3.capture:
        ck(m3.r32(m3.capture[SUB_C] + 8) == 0, "E10 ui_mode table 0: counter not value (fail-closed)")
    ck(m3.state()[8] == 1, "E11 PP_VIS_UI_SKIPPED incremented instead of guessing")


# ======================================================= F: mode 0 semantics ====
def test_mode0_semantics():
    group("F. what mode 0 does in the real layer sub-applier (0x040661B8)")

    def run_modes(vals, out=0):
        m = Machine(sub_capture=False)     # we are calling the sub-applier, not capturing it
        block = BLOCK_BASE + out * BLOCK_STRIDE
        m.mem_write(block, b"\xff" * 0x400)          # every bit set: any clear is visible
        m.mem_write(block + 0x374, b"\x00" * 4)
        rec = 0x09F00000
        m.mem_write(rec, struct.pack("<5I", out, 0, vals[0], vals[1], vals[2]))
        sp = STACK_TOP - 0x40
        m.uc.reg_write(UC_ARM_REG_SP, sp)
        m.uc.reg_write(UC_ARM_REG_R0, rec)
        m.uc.reg_write(UC_ARM_REG_LR, RET_TRAP | 1)
        m.uc.emu_start(SUB_B | 1, RET_TRAP, count=200_000)
        return m, block

    m0, block0 = run_modes((0, 0, 0))
    for off, name in ((BLK_L0, "L0"), (BLK_L1, "L1"), (BLK_L2, "L2")):
        w = m0.r32(block0 + off)
        ck(w & 0x00B1 == 0, f"F1 mode 0 cleared the enable/attribute bits of {name} (word 0x{w:08X})")
    m1, block1 = run_modes((1, 1, 1))
    for off, name in ((BLK_L0, "L0"), (BLK_L1, "L1"), (BLK_L2, "L2")):
        w = m1.r32(block1 + off)
        ck(w & 0x0011 == 0x0011, f"F2 control mode 1 set both enable bits of {name} (word 0x{w:08X})")
    ck(m0.r32(block0 + BLK_L0) != m1.r32(block1 + BLK_L0), "F3 mode 0 and mode 1 really differ")
    # the UI plane word is a different offset and is not touched by the layer sub-applier
    ck(m0.r32(block0 + BLK_UI) == 0xFFFFFFFF, "F4 the layer sub-applier does not touch the UI-plane word")
    m2, block2 = run_modes((3, 3, 3))
    ck(m2.r32(block2 + BLK_L0) & 0x00B1 == 0x00B1, "F5 control mode 3 sets every attribute bit")


# =========================================================== G: fail-closed ====
def test_fail_closed():
    group("G. fail-closed")
    # G1: one byte of drift at the applier entry -> nothing patched, nothing written
    m = Machine()
    m.uc.mem_write(VIS_ENTRY, b"\x11\xb5\xce\xb0")
    why = m.install()
    ck(why == 3, f"G1 one byte of drift at the applier entry -> PP_REF_VIS_SITE (got {why})")
    ck(m.r32(SRC_ENTRY) == SRC_ORIG, "G2 the setter site was left untouched")
    ck(m.mem(STUB_SLOT, STUB_SLOT_LEN) == b"\xff" * STUB_SLOT_LEN, "G3 the stub padding is still 0xFF")

    # G4: wrong continuation
    m = Machine()
    m.uc.mem_write(VIS_CONT, b"\x00\x00")
    ck(m.install() == 3, "G4 wrong continuation -> PP_REF_VIS_SITE")

    # G5: someone else's bytes in the padding
    m = Machine()
    m.uc.mem_write(STUB_V_BASE, b"\xaa" * 8)
    why = m.install()
    ck(why == 7, f"G5 a foreign byte in the padding -> PP_REF_STUB_SLOT (got {why})")
    ck(m.r32(VIS_ENTRY) == VIS_ORIG and m.r32(SRC_ENTRY) == SRC_ORIG, "G6 no site was patched")

    # G7: our own leftover stubs from an earlier flight are cleaned, not refused
    m = Machine()
    m.uc.mem_write(STUB_V_BASE, STUBV)
    why = m.install()
    ck(why == 0, f"G7 our own leftover stub is self-healed (got {why})")
    ck(m.state()[16] == 1, "G8 PP_CLEANED == 1 after the self-heal")

    # G9: builder no longer calls the applier
    m = Machine()
    m.uc.mem_write(BUILDER_CALL, b"\x00\x00\x00\x00")
    ck(m.install() == 5, "G9 a changed builder call -> PP_REF_BUILDER")

    # G10: uninstall puts the firmware back exactly
    m = Machine()
    m.install()
    m.call(m.sym["planepin_uninstall"])
    ck(m.r32(VIS_ENTRY) == VIS_ORIG and m.r32(SRC_ENTRY) == SRC_ORIG, "G10 uninstall restored both sites")
    ck(m.mem(STUB_SLOT, STUB_SLOT_LEN) == b"\xff" * STUB_SLOT_LEN, "G11 uninstall wiped the padding to 0xFF")
    ck(m.state()[1] == 0, "G12 uninstall disarmed the hooks")

    # G13: latch() refuses a record that is not the measured 1280x720 pair
    m = Machine()
    m.w32(SCR_LCD + REC_OFF, REC)
    m.uc.mem_write(REC + 0x08, struct.pack("<HHH", 0x500, 0x2D0, 0))       # w, h, +0x0c stride
    m.uc.mem_write(REC + 0x0C, struct.pack("<IH", 0x1400, 0))              # stride, idx=0
    m.uc.mem_write(REC + 0x10, struct.pack("<II", FB_A, FB_B))
    ck(m.call(m.sym["planepin_latch"]) == 0 and m.state()[2] == FB_B,
       "G13 latch() reads idx=0 -> front = bufB = 0x09A2C800")
    m.uc.mem_write(REC + 0x10, struct.pack("<II", 0x09111111, 0x09222222))
    m.call(m.sym["planepin_disarm"])
    why = m.call(m.sym["planepin_latch"])
    ck(why == 2 and m.state()[1] == 0, f"G14 latch() on an unknown buffer pair refuses (why={why})")


def main():
    test_anchors()
    test_stubs()
    test_hook_pin_unit()
    test_pin_end_to_end()
    test_applier_end_to_end()
    test_mode0_semantics()
    test_fail_closed()
    print()
    for g, n in GROUP["counts"].items():
        print(f"  {n:3d}  {g}")
    print(f"{len(PASS)} assertions passed, {len(FAIL)} failed")
    if FAIL:
        for f in FAIL:
            print("  FAILED:", f)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
