#!/usr/bin/env python3
"""emu_payload.py -- run the COMPILED GX9LDR_PLANE.BIN against the REAL firmware body.

This is the end-to-end offline proof of the whole route: no C is re-interpreted
here. The bytes of out/GX9LDR_PLANE.BIN are mapped at 0x00A13000 exactly as the
loader maps them, and unicorn starts at entry (base+8, Thumb) with r0 = the loader
status word. Everything the payload does then happens for real:

  * it reads the firmware's 0x44-byte plane config at 0x05F8D890 (we seed it with
    a live LCD/graphics entry, i.e. what the firmware publishes after boot);
  * it paints OUR buffer at 0x00A40000 through real stores;
  * it calls AVIO_PLANE_SetGfxDisplaySource -- and that call goes into the *real*
    firmware body at 0x0405F850 (only its leaf driver calls are stubbed, exactly
    like emu_plane.py), which normalises the descriptor and writes its own table;
  * it re-asserts during the hold and finally restores the original source;
  * it writes a:\\NOVAPLN.LOG through stubbed fs_* calls, so the log we assert on
    is the log the *compiled payload* produced, not one we imagined.

Asserted:
  E1  entry() returns 0
  E2  the firmware's config table ends up with the original source address
      (rollback through the real API, not by writing the table ourselves)
  E3  the firmware was entered exactly 1 + HOLD/REISSUE + 1 times
  E4  the log the payload wrote says verdict=OK / took=1 / rollback_ok=1 /
      reps=0, and carries the geometry it measured
  E5  our buffer's first word is the magenta OSD word, and the pixels are ours
  E6  nothing outside {payload image, its stack, our buffer, the plane table,
      the firmware image} is touched (unicorn faults would abort the run)

Usage:  python port/gx9/nova_min/emu_payload.py [--bin ../out/GX9LDR_PLANE.BIN]
Read-only on the filesystem.
"""
import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import emu_plane as E          # Rig + all the firmware-body stubs, reused as-is
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_CPSR)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
DEFAULT_BIN = os.path.join(ROOT, 'out', 'GX9LDR_PLANE.BIN')

PAYLOAD_BASE = 0x00A13000          # the loader's anchor (out/gx9_memplan.json)
PAYLOAD_END = 0x00B33000           # slot end
FB_BASE = 0x00A40000               # plane_gx9.h
FB_BYTES = 0x000D0000
TABLE = 0x05F8D890                 # live config, output 0, entry 0

DTSK = 0x041B2F34
DCACHE_CLEAN = 0x0432688C          # ARM mode: address is even, no Thumb bit
FS_OPEN = 0x04209A2C
FS_WRITE = 0x04209C28
FS_CLOSE = 0x04209BDC


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--bin', default=DEFAULT_BIN)
    ap.add_argument('--hold', type=int, default=15000, help='must match build_plane.sh --hold')
    ap.add_argument('--reissue', type=int, default=500, help='must match --reissue')
    ap.add_argument('--expect-refuse', type=int, default=None,
                    help='run a REFUSE scenario: seed this much of the table as zero')
    a = ap.parse_args(argv)

    img = open(E.IMG, 'rb').read()
    payload = open(a.bin, 'rb').read()
    if payload[:4] != b'GXLD':
        raise SystemExit('not a GXLD payload: %r' % payload[:4])
    size_word = struct.unpack_from('<I', payload, 4)[0]
    if size_word != len(payload):
        raise SystemExit('size word %d != file size %d' % (size_word, len(payload)))

    log = {'path': None, 'data': b''}
    counts = {'dly': 0, 'api': 0, 'clean': 0, 'fs_open': 0, 'fs_write': 0, 'fs_close': 0}

    def st_dly():
        counts['dly'] += 1
        rig._ret_to_caller(0)

    def st_clean():
        counts['clean'] += 1
        rig._ret_to_caller(None)

    def st_fs_open():
        path = rig.uc.mem_read(rig.r(UC_ARM_REG_R1), 32).split(b'\x00')[0]
        log['path'] = path.decode('latin-1')
        counts['fs_open'] += 1
        rig._ret_to_caller(0)          # 0 = ok

    def st_fs_write():
        p, n = rig.r(UC_ARM_REG_R1), rig.r(UC_ARM_REG_R2)
        log['data'] += bytes(rig.uc.mem_read(p, n))
        counts['fs_write'] += 1
        rig._ret_to_caller(n)

    def st_fs_close():
        counts['fs_close'] += 1
        rig._ret_to_caller(0)

    rig = E.Rig(img,
                extra_stubs={DTSK: st_dly, DCACHE_CLEAN: st_clean,
                             FS_OPEN: st_fs_open, FS_WRITE: st_fs_write,
                             FS_CLOSE: st_fs_close},
                extra_regions=[(PAYLOAD_BASE, PAYLOAD_END - PAYLOAD_BASE)])

    # count entries into the real firmware body (the payload must go through it)
    def on_api(uc, address, size, user):
        counts['api'] += 1
    rig.uc.hook_add(UC_HOOK_CODE, on_api, begin=E.FN_SETGFX, end=E.FN_SETGFX + 1)

    # --- the world the payload wakes up in -----------------------------------
    rig.uc.mem_write(PAYLOAD_BASE, payload)
    rig.uc.mem_write(FB_BASE, b'\x00' * FB_BYTES)
    rig.wr32(E.LIT_TABLE_OUT0, 0x05F8D7D0)       # the measured literal
    rig.uc.mem_write(E.RAM_STATE, b'\x00' * E.RAM_STATE_SZ)

    fails = []

    def check(name, ok, detail=''):
        print('%s %s%s' % ('PASS' if ok else 'FAIL', name, ('  ' + detail) if detail else ''))
        if not ok:
            fails.append(name)

    original = 0x05000000
    if a.expect_refuse is None:
        live = [0x1234_0000, 0, 6, original, original, (5120 + 63) >> 6, 1280, 720,
                0x11, 0x22, 0x22] + [0] * 6
        print('# seeded live LCD/graphics entry: addr=%#x stride=5120 hsize=1280 vsize=720'
              % original)
    else:
        live = [0] * 17
        print('# seeded EMPTY table (refusal scenario)')

    a_tbl = TABLE
    for i, v in enumerate(live):
        rig.wr32(a_tbl + 4 * i, v)

    rc = rig.run(PAYLOAD_BASE + 8, 0x03E9_F100)
    print('# entry() returned %d' % rc)
    print('# API entries=%d  sleeps=%d  clean=%d  fs_open=%d  fs_write=%d'
          % (counts['api'], counts['dly'], counts['clean'], counts['fs_open'], counts['fs_write']))

    table = [rig.rd32(a_tbl + 4 * i) for i in range(17)]
    print('# final table C[0..10] = %s' % ' '.join('%08x' % v for v in table[:11]))

    text = log['data'].decode('latin-1', 'replace')
    if text:
        print('# --- a:\\NOVAPLN.LOG written by the compiled payload ---')
        for ln in text.splitlines():
            print('#   ' + ln)

    if a.expect_refuse is not None:
        check('R1 entry() refuses (non-zero)', rc != 0, 'rc=%d' % rc)
        check('R2 the API was never entered', counts['api'] == 0, '%d' % counts['api'])
        check('R3 verdict=REFUSE in the payload log', 'verdict=REFUSE' in text)
        check('R4 the table was left untouched', all(v == 0 for v in table))
        print('\n%s' % ('ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)))
        return 0 if not fails else 1

    expect_calls = 1 + (a.hold + a.reissue - 1) // a.reissue + 1
    check('E1 entry() returns 0', rc == 0, 'rc=%d' % rc)
    check('E2 rollback restored the firmware source through the real API',
          table[E_C_ADDR := 3] == original, '%#x' % table[3])
    check('E3 firmware body entered %d times (1 + hold/reissue + 1)' % expect_calls,
          counts['api'] == expect_calls, '%d' % counts['api'])
    check('E4a log says verdict=OK', 'verdict=OK' in text)
    check('E4b log says took=1 (the firmware copied our descriptor)', 'took=1' in text)
    check('E4c log says rollback_ok=1', 'rollback_ok=1' in text)
    check('E4d log says repoints=0', 'repoints=0' in text)
    check('E4e log carries the measured geometry',
          'stride=5120' in text and 'hsize=1280' in text and 'lines=166' in text)
    check('E5 our buffer holds the magenta OSD word',
          rig.rd32(FB_BASE) == 0xFF00FFFF, '%08x' % rig.rd32(FB_BASE))
    check('E6 the cache was cleaned once over the painted span',
          counts['clean'] == 1, '%d cleans' % counts['clean'])
    check('E7 the log went to a:\\NOVAPLN.LOG', log['path'] == 'a:\\NOVAPLN.LOG', str(log['path']))

    print('\n%s' % ('ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)))
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
