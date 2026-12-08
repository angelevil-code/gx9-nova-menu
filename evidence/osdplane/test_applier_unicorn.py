#!/usr/bin/env python3
"""Offline verification of the GX9 display-visibility applier 0x0407F9AA.

Runs REAL firmware bytes under unicorn:
  builder 0x0406C2B2 (mask -> v[0..10])  ->  applier 0x0407F9AA  ->  leaves
  0x04066622 / 0x040661B8 / 0x040664F8 / 0x040659AC  (all real, no external bl)

Only the ARM NEON memset (0x041B4CB8) and two panel-state probes (0x0405F2E6,
0x0405F2CC) are intercepted, because they are outside the logic under test.

Observed writes: 0x05EE5DE4 + idx*0x400 + {0x4c,0xac,0x10c,0x190}
"""
import struct, os, sys
from unicorn import *
from unicorn.arm_const import *

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROG = os.path.join(ROOT, 'out', 'gx9_dec', '03_program.bin')
PROG_BASE = 0x03E80000
RAMDUMP = os.path.join(ROOT, 'out', 'ramdump', 'A1-liveview.BIN')

BZERO   = 0x041B4CB8
PROBE_A = 0x0405F2E6
PROBE_B = 0x0405F2CC
BUILDER = 0x0406C2B2
APPLIER = 0x0407F9AA
LEAVES  = [0x04066622, 0x040661B8, 0x040664F8, 0x040659AC]

STACK   = 0x00100000
STACK_SZ= 0x00020000
MASK_CACHE = 0x05EC4140
UIMODE     = 0x05EC4144
BLOCK_BASE = 0x05EE5DE4
BLOCK_SZ   = 0x00003000
RET_MAGIC  = 0x0000F00C

def load_gxrm_block(fn, addr, n):
    d = open(fn, 'rb').read()
    assert d[:4] == b'GXRM'
    count = struct.unpack('<I', d[8:12])[0]
    o = 16
    for _ in range(count):
        a, l = struct.unpack('<II', d[o:o+8]); o += 8
        if a <= addr and addr + n <= a + l:
            return d[o + (addr - a): o + (addr - a) + n]
        o += l
    raise SystemExit('block not in dump')

class Emu:
    def __init__(self):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.prog = open(PROG, 'rb').read()
        self.uc.mem_map(PROG_BASE, (len(self.prog) + 0xFFF) & ~0xFFF)
        self.uc.mem_write(PROG_BASE, self.prog)
        # panel-state probes: stub with "movs r0,#0; bx lr" (Thumb) inside the emulated copy
        self.uc.mem_write(PROBE_A, b'\x00\x20\x70\x47')
        self.uc.mem_write(PROBE_B, b'\x00\x20\x70\x47')
        self.uc.mem_map(STACK, STACK_SZ)
        # 0x05E00000..0x05F00000: mask cache, UI-mode cache, display block(s) -- from the real dump
        self.uc.mem_map(0x05E00000, 0x00100000)
        self.uc.mem_write(0x05EB0000, load_gxrm_block(RAMDUMP, 0x05EB0000, 0x00050000))
        self.block_lo = BLOCK_BASE & ~0xFFF
        self.block_img = load_gxrm_block(RAMDUMP, self.block_lo, BLOCK_SZ)
        self.uc.mem_write(self.block_lo, self.block_img)
        self.uc.hook_add(UC_HOOK_CODE, self.hook)
        self.probes = []
    def hook(self, uc, address, size, user):
        if address == BZERO:
            r0 = uc.reg_read(UC_ARM_REG_R0); r1 = uc.reg_read(UC_ARM_REG_R1)
            uc.mem_write(r0, b'\x00' * r1)
            lr = uc.reg_read(UC_ARM_REG_LR)
            uc.reg_write(UC_ARM_REG_PC, lr & ~1)
            uc.reg_write(UC_ARM_REG_CPSR, uc.reg_read(UC_ARM_REG_CPSR) | 0x20)
    def call(self, entry, args, timeout=200000):
        uc = self.uc
        sp = STACK + STACK_SZ - 0x100
        # return address on the caller stack (callee pushes {...,lr} then pops pc)
        uc.mem_write(sp, struct.pack('<I', RET_MAGIC))
        for i, a in enumerate(args[:4]):
            uc.reg_write(UC_ARM_REG_R0 + i, a)
        uc.reg_write(UC_ARM_REG_SP, sp)
        uc.reg_write(UC_ARM_REG_LR, RET_MAGIC)
        uc.reg_write(UC_ARM_REG_CPSR, 0x20)   # Thumb
        try:
            uc.emu_start(entry | 1, RET_MAGIC, timeout=timeout)
        except UcError as e:
            print('UC ERROR', e, 'pc=', hex(uc.reg_read(UC_ARM_REG_PC)))
            raise
        return uc.reg_read(UC_ARM_REG_R0)
    def word(self, addr):
        return struct.unpack('<I', self.uc.mem_read(addr, 4))[0]

def run_builder(mask, force=1, out=0, ui_mode=1, probe=0):
    e = Emu()
    e.uc.mem_write(MASK_CACHE, bytes([0, 0]))
    e.uc.mem_write(UIMODE + out * 4, struct.pack('<I', ui_mode))
    e._probe_ret = probe
    e.call(BUILDER, [out, mask, force])
    return e

def inspect(e, out=0, label=''):
    blk = BLOCK_BASE + out * 0x400
    vals = {k: e.word(blk + off) for k, off in
            (('A', 0x4c), ('B', 0xac), ('C', 0x10c), ('UI', 0x190))}
    print(f"{label:<28} A={vals['A']:08X} B={vals['B']:08X} C={vals['C']:08X} UI={vals['UI']:08X}")
    return vals

def make_builder(mask, force=0, out=0, ui_mode=1, cache=0xFF, force_modes=None):
    """Run the REAL builder with the mask cache pre-set to `cache`."""
    e = Emu()
    e.uc.mem_write(MASK_CACHE + out, bytes([cache]))
    e.uc.mem_write(UIMODE + out * 4, struct.pack('<I', ui_mode))
    e.seen = []
    if force_modes is not None:
        import struct as _s
        def h(uc, address, size, user):
            if address == APPLIER:
                v = uc.reg_read(UC_ARM_REG_R0)
                w = list(_s.unpack('<11I', uc.mem_read(v, 44)))
                e.seen.append(tuple(w))
                w[4] = w[5] = w[6] = 0
                uc.mem_write(v, _s.pack('<11I', *w))
        e.uc.hook_add(UC_HOOK_CODE, h)
    e.call(BUILDER, [out, mask, force])
    return e

if __name__ == '__main__':
    ok = 0
    def check(cond, msg):
        global ok
        assert cond, msg
        ok += 1

    base = Emu()
    check(base.word(BLOCK_BASE + 0x4c) == 0x10001400, 'stock A')
    check(base.word(BLOCK_BASE + 0x190) == 0x1A1, 'stock UI')
    print('stock block:', inspect(base, 0, 'stock'))

    # --- builder semantics -------------------------------------------------
    # force==0: cached mask != arg -> arg is applied and cached
    e = make_builder(0x99, force=0, cache=0xFF)
    check(e.word(MASK_CACHE) == 0x99, 'mask cache updated')
    check(e.word(BLOCK_BASE + 0x4c) == 0x10001411, 'mask bit0 -> A on (0x11)')
    check(e.word(BLOCK_BASE + 0x190) == 0x1A1, 'mask bit3 -> UI mode 1 (0x1A1, already on)')
    print('builder(mask=0x99,force=0):', inspect(e, 0, '  result'))

    # force==1: the mask argument is IGNORED, the cached mask is re-applied
    e = make_builder(0x00, force=1, cache=0x99)
    check(e.word(BLOCK_BASE + 0x4c) == 0x10001411, 'force=1 uses cached mask (A on)')
    check(e.word(MASK_CACHE) == 0x99, 'force=1 leaves cache alone')

    # --- the proposed hook: zero v[4..6] only ------------------------------
    e = make_builder(0x99, force=0, cache=0xFF, force_modes=True)
    print('builder + hook v4..6=0:', inspect(e, 0, '  result'))
    check(e.seen and e.seen[0][4] == 1, 'hook saw v[4]==1 before zeroing')
    check(e.word(BLOCK_BASE + 0x4c) == 0x10001400, 'A stays off after hook')
    check(e.word(BLOCK_BASE + 0xac) == 0x10001400, 'B stays off')
    check(e.word(BLOCK_BASE + 0x10c) == 0x10001400, 'C stays off')
    check(e.word(BLOCK_BASE + 0x190) == 0x1A1, 'UI plane survives the hook')

    # --- UI plane risk: v[7]=0 turns the plane that shows our frame off ----
    e = make_builder(0x91, force=0, cache=0xFF)   # bit3 clear -> v[7]=0
    print('builder(mask=0x91):', inspect(e, 0, '  result'))
    check(e.word(BLOCK_BASE + 0x190) == 0x0A0, 'v[7]=0 clears UI enable bits 0x01/0x100')

    # --- TV output (out=1) ------------------------------------------------
    e = make_builder(0x99, force=0, out=1, cache=0xFF)
    print('builder(out=1,mask=0x99):', inspect(e, 1, '  result'))

    print(f'\n{ok} assertions passed')
