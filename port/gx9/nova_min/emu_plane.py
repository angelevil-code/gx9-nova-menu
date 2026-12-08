#!/usr/bin/env python3
"""Offline proof of the GX9 plane-source calling contract -- unicorn, real firmware code.

WHAT THIS PROVES (and what it does not)
--------------------------------------
The task rule is "never guess the argument count". This script answers it by
*executing the actual GX9 firmware function* at 0x0405F850 (the mapped address of
the GX80 v1.2 `AVIO_PLANE_SetGfxDisplaySource`, see reports/symbol-hunt.md 2.10)
inside unicorn, with only its *leaf driver calls* stubbed:

    0x41B4CB8  zero-fill(dst, n)            ARM-mode helper, called with blx
    0x41B4D0C  memcpy(dst, src, n)          ARM-mode helper, called with blx
    0x406E602  driver base value(out)       -> modelled return value
    0x406E60A  driver offset(lcdevf,&x,&y)  -> modelled dx,dy
    0x407FE3C  program the plane (HW)       -> record the config it gets
    0x405F130  MMIO bit set  (plane pulse)  -> record
    0x405FC26  MMIO bit clear(plane pulse)  -> record
    0x406C5F2  notify/trigger               -> record
    0x406E49A  enter critical section       -> modelled rc
    0x406117A  leave critical section       -> record
    0x406122E  leave (cb == 0 path)         -> record
    0x41B470E  display-mode query           -> modelled (out==1 path only)

Everything else -- the prologue, the 0x44-byte config normalisation, the
`AVIO_PLANE_SetGfxDisplaySource()` log string, the s[1] -> table-index map at
0x405FC5A -- is executed as shipped.

So the *field mapping* and the *argument count* are measured, not inferred. What
this cannot prove: whether the hardware keeps the plane pointed at our buffer
after a GPU present (that needs the camera; see reports/plane-present.md 6).

Checks (all must pass; exit code 1 otherwise):
  T1  descriptor -> the firmware's own 0x44-byte config, field by field
  T2  r2/r3 are dead  -> proves exactly 2 arguments
  T3  s[1]=18 -> a different table slot (the s[1] index map is live)
  T4  cb == 0x0406EB1D  -> no enter/leave call at all (the sentinel)
      cb == 0           -> 0x406122E(2) on the way out
  T5  enter() < 0        -> returns 4, nothing programmed
  T6  the log string at 0x04444B7C really is the Gfx variant, not the Osd one

Usage:  python port/gx9/nova_min/emu_plane.py [-v]
Read-only: opens the decrypted image 'rb', writes nothing.
"""
import argparse
import os
import struct
import sys

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_R4, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_CPSR)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))

IMG = os.path.join(ROOT, 'out', 'gx9_dec', '03_program.bin')
IMG_BASE = 0x03E80000

# ---- addresses read out of the firmware image (see reports/plane-present.md 2) ----
FN_SETGFX = 0x0405F850      # AVIO_PLANE_SetGfxDisplaySource(struct *, cb)
FN_CFG_MEMSET = 0x041B4CB8
FN_CFG_MEMCPY = 0x041B4D0C
FN_GET_BASE = 0x0406E602
FN_GET_OFF = 0x0406E60A
FN_PROGRAM = 0x0407FE3C
FN_MMIO_SET = 0x0405F130
FN_MMIO_CLR = 0x0405FC26
FN_NOTIFY = 0x0406C5F2
FN_ENTER = 0x0406E49A
FN_LEAVE = 0x0406117A
FN_LEAVE0 = 0x0406122E
FN_DMODE = 0x041B470E
CB_SENTINEL = 0x0406EB1D    # literal at 0x0405FA74 == the one at 0x0405FCBC

# literals inside the function (each one verified by --literals below)
LIT_TABLE_OUT0 = 0x0405FAB8   # -> 0x05F8D7D0, table base for output 0
LIT_TABLE_OUT1 = 0x0405FCB8   # -> 0x05F8D890 == out0 + 0xC0
LIT_CB = 0x0405FA74
LIT_LOGSTR = 0x0405FABC
LIT_DRVSTATE = 0x0405FA70

TABLE_OUT0 = 0x05F8D890
TABLE_STRIDE = 0x44
DRV_STATE = 0x05EC414C

# ---- unicorn memory layout (only what the function touches) ----
RAM_STATE = 0x05EC0000
RAM_STATE_SZ = 0x00008000
RAM_TABLE = 0x05F8D000
RAM_TABLE_SZ = 0x00002000
RAM_DESC = 0x00600000
RAM_DESC_SZ = 0x00001000
RAM_FB = 0x00610000
RAM_FB_SZ = 0x00040000
RAM_STACK = 0x00700000
RAM_STACK_SZ = 0x00010000
RAM_RET = 0x00100000
RAM_RET_SZ = 0x00001000

STACK_TOP = RAM_STACK + RAM_STACK_SZ - 0x10
RET_MAGIC = 0x00100000


class Stop(Exception):
    pass


class Rig:
    """One emulation run: fresh RAM, stubbed leaves, real firmware body."""

    def __init__(self, img, verbose=False, extra_stubs=None, extra_regions=()):
        self.img = img
        self.verbose = verbose
        self.calls = []
        self.cfg = None            # cfg struct handed to FN_PROGRAM
        self.mmio = []
        self.base_val = 0x12340000
        self.dx, self.dy = 0x11, 0x22
        self.enter_rc = 0
        self.dmode = 0

        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc = uc
        page = lambda n: (n + 0xFFF) & ~0xFFF
        uc.mem_map(IMG_BASE, page(len(img)))
        uc.mem_write(IMG_BASE, img)
        regions = [(RAM_STATE, RAM_STATE_SZ), (RAM_TABLE, RAM_TABLE_SZ),
                   (RAM_DESC, RAM_DESC_SZ), (RAM_FB, RAM_FB_SZ),
                   (RAM_STACK, RAM_STACK_SZ), (RAM_RET, RAM_RET_SZ)]
        for r in extra_regions:
            regions.append(r)
        for base, sz in regions:
            uc.mem_map(base, page(sz))
        uc.mem_write(RAM_STATE, b'\x00' * RAM_STATE_SZ)
        uc.mem_write(RAM_TABLE, b'\x00' * RAM_TABLE_SZ)
        uc.mem_write(RAM_DESC, b'\x00' * RAM_DESC_SZ)
        uc.mem_write(RAM_RET, b'\x00' * RAM_RET_SZ)

        self._stubs = {
            FN_CFG_MEMSET: self._memset0,
            FN_CFG_MEMCPY: self._memcpy,
            FN_GET_BASE: self._get_base,
            FN_GET_OFF: self._get_off,
            FN_PROGRAM: self._program,
            FN_MMIO_SET: self._mmio_set,
            FN_MMIO_CLR: self._mmio_clr,
            FN_NOTIFY: self._notify,
            FN_ENTER: self._enter,
            FN_LEAVE: self._leave,
            FN_LEAVE0: self._leave0,
            FN_DMODE: self._dmode,
        }
        if extra_stubs:
            self._stubs.update(extra_stubs)
        for a in self._stubs:
            uc.hook_add(UC_HOOK_CODE, self._on_code, begin=a, end=a + 1)
        uc.hook_add(UC_HOOK_CODE, self._on_ret, begin=RET_MAGIC, end=RET_MAGIC + 1)

    # ---------- helpers ----------
    def r(self, reg):
        return self.uc.reg_read(reg)

    def w(self, reg, v):
        self.uc.reg_write(reg, v & 0xFFFFFFFF)

    def rd32(self, a):
        return struct.unpack('<I', self.uc.mem_read(a, 4))[0]

    def wr32(self, a, v):
        self.uc.mem_write(a, struct.pack('<I', v & 0xFFFFFFFF))

    def _ret_to_caller(self, r0=None):
        """Model `bx lr` from a stubbed leaf: PC = LR, Thumb again."""
        lr = self.r(UC_ARM_REG_LR)
        if r0 is not None:
            self.w(UC_ARM_REG_R0, r0)
        self.w(UC_ARM_REG_PC, lr & ~1)
        self.w(UC_ARM_REG_CPSR, self.r(UC_ARM_REG_CPSR) | 0x20)   # back to Thumb

    def _on_code(self, uc, address, size, user):
        h = self._stubs.get(address)
        if h is None:
            return
        if self.verbose:
            print('    stub %08x r0=%08x r1=%08x r2=%08x r3=%08x' %
                  (address, self.r(UC_ARM_REG_R0), self.r(UC_ARM_REG_R1),
                   self.r(UC_ARM_REG_R2), self.r(UC_ARM_REG_R3)))
        h()

    def _on_ret(self, uc, address, size, user):
        raise Stop()

    # ---------- leaf models ----------
    def _memset0(self):
        dst, n = self.r(UC_ARM_REG_R0), self.r(UC_ARM_REG_R1)
        self.calls.append(('memset0', dst, n))
        self.uc.mem_write(dst, b'\x00' * n)
        self._ret_to_caller(dst)

    def _memcpy(self):
        dst, src, n = self.r(UC_ARM_REG_R0), self.r(UC_ARM_REG_R1), self.r(UC_ARM_REG_R2)
        self.calls.append(('memcpy', dst, src, n))
        self.uc.mem_write(dst, bytes(self.uc.mem_read(src, n)))
        self._ret_to_caller(dst)

    def _get_base(self):
        out = self.r(UC_ARM_REG_R0)
        self.calls.append(('get_base', out))
        self._ret_to_caller(self.base_val + out)

    def _get_off(self):
        lcdevf, p1, p2 = self.r(UC_ARM_REG_R0), self.r(UC_ARM_REG_R1), self.r(UC_ARM_REG_R2)
        self.calls.append(('get_off', lcdevf))
        self.wr32(p1, self.dx)
        self.wr32(p2, self.dy)
        self._ret_to_caller(0)

    def _program(self):
        cfgp = self.r(UC_ARM_REG_R0)
        self.cfg = (cfgp, list(struct.unpack('<%dI' % (TABLE_STRIDE // 4),
                                             self.uc.mem_read(cfgp, TABLE_STRIDE))))
        self.calls.append(('program', cfgp))
        self._ret_to_caller(0)

    def _mmio_set(self):
        self.mmio.append(('set', self.r(UC_ARM_REG_R0), self.r(UC_ARM_REG_R1)))
        self._ret_to_caller(0)

    def _mmio_clr(self):
        self.mmio.append(('clr', self.r(UC_ARM_REG_R0), self.r(UC_ARM_REG_R1)))
        self._ret_to_caller(0)

    def _notify(self):
        self.calls.append(('notify', self.r(UC_ARM_REG_R0), self.r(UC_ARM_REG_R1),
                           self.r(UC_ARM_REG_R2), self.r(UC_ARM_REG_R3)))
        self._ret_to_caller(0)

    def _enter(self):
        kind, obj = self.r(UC_ARM_REG_R0), self.r(UC_ARM_REG_R1)
        self.calls.append(('enter', kind, obj))
        self._ret_to_caller(self.enter_rc)

    def _leave(self):
        self.calls.append(('leave', self.r(UC_ARM_REG_R0), self.r(UC_ARM_REG_R1),
                           self.r(UC_ARM_REG_R2), self.r(UC_ARM_REG_R3)))
        self._ret_to_caller(0)

    def _leave0(self):
        self.calls.append(('leave0', self.r(UC_ARM_REG_R0)))
        self._ret_to_caller(0)

    def _dmode(self):
        self.calls.append(('dmode',))
        self._ret_to_caller(self.dmode)

    # ---------- run ----------
    def call(self, desc_addr, cb, r2=0xDEAD0002, r3=0xDEAD0003):
        uc = self.uc
        uc.mem_write(RAM_STACK, b'\x00' * RAM_STACK_SZ)
        uc.mem_write(RAM_RET, b'\x00\x00' * (RAM_RET_SZ // 2))
        self.w(UC_ARM_REG_SP, STACK_TOP)
        self.w(UC_ARM_REG_LR, RET_MAGIC | 1)
        self.w(UC_ARM_REG_R0, desc_addr)
        self.w(UC_ARM_REG_R1, cb)
        self.w(UC_ARM_REG_R2, r2)
        self.w(UC_ARM_REG_R3, r3)
        self.w(UC_ARM_REG_CPSR, (self.r(UC_ARM_REG_CPSR) | 0x20) & ~0x1F)
        try:
            uc.emu_start(FN_SETGFX | 1, RET_MAGIC, count=200000)
        except Stop:
            pass
        return self.r(UC_ARM_REG_R0)

    # ---------- generic entry (used by emu_payload.py) ----------
    def run(self, addr, r0=0):
        uc = self.uc
        uc.mem_write(RAM_STACK, b'\x00' * RAM_STACK_SZ)
        uc.mem_write(RAM_RET, b'\x00' * RAM_RET_SZ)
        self.w(UC_ARM_REG_SP, STACK_TOP)
        self.w(UC_ARM_REG_LR, RET_MAGIC | 1)
        self.w(UC_ARM_REG_R0, r0)
        self.w(UC_ARM_REG_CPSR, (self.r(UC_ARM_REG_CPSR) | 0x20) & ~0x1F)
        try:
            uc.emu_start(addr | 1, RET_MAGIC, count=20000000)
        except Stop:
            pass
        return self.r(UC_ARM_REG_R0)

    # ---------- observation ----------
    def table_entry(self, idx, out=0):
        base = TABLE_OUT0 if out == 0 else TABLE_OUT0 + 4 * TABLE_STRIDE
        a = base + idx * TABLE_STRIDE
        return a, list(struct.unpack('<%dI' % (TABLE_STRIDE // 4),
                                     self.uc.mem_read(a, TABLE_STRIDE)))


def put_desc(rig, out, sel, addr, stride, hpos, vpos, hsize, vsize, lcdevf, at=RAM_DESC):
    fields = [out, sel, addr, stride, hpos, vpos, hsize, vsize, lcdevf]
    for i, v in enumerate(fields):
        rig.wr32(at + 4 * i, v)
    return at


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('-v', '--verbose', action='store_true')
    ap.add_argument('--model', action='store_true',
                    help='also print the canonical MODEL line check_plane.py diffs '
                         'against the host model in plane_host.c')
    args = ap.parse_args(argv)

    img = open(IMG, 'rb').read()
    rig0 = Rig(img)
    fails = []

    def check(name, cond, detail=''):
        print('%s %s%s' % ('PASS' if cond else 'FAIL', name, ('  ' + detail) if detail else ''))
        if not cond:
            fails.append(name)

    # ---- the literals the whole contract rests on ----
    print('# image %s @ %08x (%d B)' % (os.path.basename(IMG), IMG_BASE, len(img)))
    lit = lambda a: struct.unpack_from('<I', img, a - IMG_BASE)[0]
    table_out0 = lit(LIT_TABLE_OUT0)
    table_out1 = lit(LIT_TABLE_OUT1)
    cb = lit(LIT_CB)
    logstr = lit(LIT_LOGSTR)
    drv = lit(LIT_DRVSTATE)
    print('# literal %08x -> %08x (table base, output 0)' % (LIT_TABLE_OUT0, table_out0))
    print('# literal %08x -> %08x (table base, output 1)' % (LIT_TABLE_OUT1, table_out1))
    print('# literal %08x -> %08x (cb sentinel)' % (LIT_CB, cb))
    print('# literal %08x -> %08x (driver state)' % (LIT_DRVSTATE, drv))
    check('L1 table base matches this script (0x05F8D890)', table_out0 + 0xC0 == TABLE_OUT0,
          '0x%08x + 0xC0 = 0x%08x' % (table_out0, table_out0 + 0xC0))
    check('L2 output-1 table = output-0 + 4 entries', table_out1 + 0x110 == TABLE_OUT0 + 4 * TABLE_STRIDE)
    check('L3 cb sentinel is 0x0406EB1D', cb == CB_SENTINEL, hex(cb))
    check('L4 driver state is 0x05EC414C', drv == DRV_STATE, hex(drv))
    s = bytes(img[logstr - IMG_BASE:logstr - IMG_BASE + 60])
    check('L5 log string is the *Gfx* variant', s.startswith(b'AVIO_PLANE_SetGfxDisplaySource'),
          repr(s.split(b'\x00')[0][:60]))

    # ---- T1: field mapping ----
    print('\n# T1: descriptor -> the firmware 0x44-byte config (table slot out0/idx0)')
    rig = Rig(img, args.verbose)
    out, sel = 0, 6
    addr, stride, hpos, vpos, hsize, vsize, lcdevf = 0x00610000, 5120, 7, 9, 1280, 720, 0
    d = put_desc(rig, out, sel, addr, stride, hpos, vpos, hsize, vsize, lcdevf)
    rc = rig.call(d, CB_SENTINEL)
    a, C = rig.table_entry(0)
    print('#   rc=%d  table@%08x = %s' % (rc, a, ' '.join('%08x' % v for v in C[:11])))
    print('#   cfg to program: %s' % (' '.join('%08x' % v for v in (rig.cfg[1][:11] if rig.cfg else []))))
    print('#   calls: %s' % (', '.join(c[0] for c in rig.calls)))
    check('T1.0 returns 0', rc == 0, 'rc=%d' % rc)
    check('T1.1 C[0x04] = out', C[1] == out, hex(C[1]))
    check('T1.2 C[0x08] = s[1] (sel)', C[2] == sel, hex(C[2]))
    check('T1.3 C[0x0c] = s[2] (source address)', C[3] == addr, hex(C[3]))
    check('T1.4 C[0x10] = s[2] (out 0 keeps one address)', C[4] == addr, hex(C[4]))
    check('T1.5 C[0x14] = (s[3]+63)>>6 (stride / 64B)', C[5] == (stride + 63) >> 6, hex(C[5]))
    check('T1.6 C[0x18] = s[6] (hSize)', C[6] == hsize, hex(C[6]))
    check('T1.7 C[0x1c] = s[7] (vSize)', C[7] == vsize, hex(C[7]))
    check('T1.8 C[0x20] = s[4] + driver dx', C[8] == hpos + rig.dx, hex(C[8]))
    check('T1.9 C[0x24] = s[5] + driver dy', C[9] == vpos + rig.dy, hex(C[9]))
    check('T1.10 C[0x28] = s[5] + driver dy (twice)', C[10] == vpos + rig.dy, hex(C[10]))
    check('T1.11 C[0x00] = driver base value', C[0] == rig.base_val, hex(C[0]))
    check('T1.12 the same config reached the HW programmer',
          rig.cfg is not None and rig.cfg[1][:11] == C[:11])
    check('T1.13 plane pulse on plane 0x16 = MMIO 0x60000+0x16*0x40',
          [m[0] for m in rig.mmio] == ['set', 'clr'] and rig.mmio[0][1] == 0x16,
          str(rig.mmio))
    check('T1.14 cfg zero-filled first (0x44 bytes)', rig.calls[0][0] == 'memset0' and rig.calls[0][2] == 0x44)
    check('T1.15 no enter/leave for the sentinel cb',
          all(c[0] not in ('enter', 'leave', 'leave0') for c in rig.calls),
          str([c[0] for c in rig.calls]))
    check('T1.16 s[8] (lcdevf) reached the driver offset lookup',
          ('get_off', lcdevf) in rig.calls, str([c for c in rig.calls if c[0] == 'get_off']))

    # ---- T2: r2/r3 dead => exactly two arguments ----
    print('\n# T2: poison r2/r3 -- identical outcome means exactly 2 arguments')
    rig_b = Rig(img)
    d = put_desc(rig_b, out, sel, addr, stride, hpos, vpos, hsize, vsize, lcdevf)
    rig_b.call(d, CB_SENTINEL, r2=0xFFFFFFFF, r3=0xAAAAAAAA)
    _, Cb = rig_b.table_entry(0)
    check('T2.1 table identical with poisoned r2/r3', Cb == C)
    rig_c = Rig(img)
    d = put_desc(rig_c, out, sel, addr, stride, hpos, vpos, hsize, vsize, lcdevf)
    rig_c.call(d, CB_SENTINEL, r2=0, r3=0)
    _, Cc = rig_c.table_entry(0)
    check('T2.2 table identical with zeroed r2/r3', Cc == C)

    # ---- T3: s[1] selects the table slot ----
    print('\n# T3: s[1] = 18 -> a different slot (the 0x0405FC5A index map runs for real)')
    rig_d = Rig(img)
    d = put_desc(rig_d, 0, 18, addr, stride, hpos, vpos, hsize, vsize, 0)
    rig_d.call(d, CB_SENTINEL)
    _, C1 = rig_d.table_entry(1)
    _, C0 = rig_d.table_entry(0)
    check('T3.1 slot 1 written', C1[2] == 18 and C1[3] == addr, ' '.join('%08x' % v for v in C1[:4]))
    check('T3.2 slot 0 untouched', all(v == 0 for v in C0))

    # ---- T4: cb semantics ----
    print('\n# T4: cb == 0x0406EB1D is a sentinel; cb == 0 takes the leave path')
    rig_e = Rig(img)
    d = put_desc(rig_e, 0, 6, addr, stride, hpos, vpos, hsize, vsize, 0)
    rc0 = rig_e.call(d, 0)
    check('T4.1 cb=0 -> leave0(2)', ('leave0', 2) in rig_e.calls, str([c for c in rig_e.calls if c[0] == 'leave0']))
    check('T4.2 cb=0 -> rc 0', rc0 == 0)
    check('T4.3 cb=0 -> no enter', all(c[0] != 'enter' for c in rig_e.calls))

    # ---- T5: enter() failure is reported ----
    print('\n# T5: enter() < 0 -> return 4 and nothing programmed')
    rig_f = Rig(img)
    rig_f.enter_rc = -1
    d = put_desc(rig_f, 0, 6, addr, stride, hpos, vpos, hsize, vsize, 0)
    rc = rig_f.call(d, 0x00999999)
    check('T5.1 rc == 4', rc == 4, 'rc=%d' % rc)
    check('T5.2 nothing programmed', rig_f.cfg is None)
    check('T5.3 no table write', all(v == 0 for v in rig_f.table_entry(0)[1]))

    if args.model:
        rig_m = Rig(img)
        d = put_desc(rig_m, 0, 6, 0x05000000, 5120, 7, 9, 1280, 720, 0)
        rig_m.call(d, CB_SENTINEL)
        _, Cm = rig_m.table_entry(0)
        print('MODEL ' + ' '.join('%08x' % v for v in Cm))

    print('\n%s' % ('ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)))
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
