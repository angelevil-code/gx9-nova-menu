#!/usr/bin/env python3
"""test_navv4_osdoff.py -- the navv4 OSDOFF contract, run against the REAL GX9 firmware bytes.

Why this file exists
--------------------
OSDOFF=1 is not a menu value: it patches the display visibility applier (0x0407F9AA) so that the
camera's OSD plane (AF grid / four arrows) is switched off while our frozen frame stays up.  The
only way to prove "we changed v[8] and nothing else" offline is to run the real builder
(0x0406C2B2) -> our 28-byte trampoline at 0x03E9F0C8 -> the real applier against the real display
shadow block from A1-liveview.BIN.  That is what this suite does, with the navv4 payload's own
compiled install()/filter()/disarm() functions, not a Python model.

  O0  OSDOFF=0: booting navv4 leaves the applier bytes, the 28-byte trampoline area and the whole
      0x400-byte display shadow block of output 0 BYTE-IDENTICAL to a navv3 boot (which never had
      this feature).  Nothing is installed.
  O1  OSDOFF=1 + LCD (v[0]==0): after boot the applier is patched to 0x03E9F0C8, the OSD shadow
      word 0x05EE5DE4+0x1CC has bit0=0, and the UI plane mode (+0x190) and UI source (+0x120) are
      exactly what they were before.  The log says osdoff=1 osdarm=1 osd0=0x...0.
  O2  OSDOFF=1 + EVF/TV (v[0]==1): replaying a record with out!=0 through the patched entry does
      not modify v[8]; the filter called directly with v[8]=1 leaves it 1, and the output-1 shadow
      word at +0x1CC is unchanged.  v[4..6] and v[7] are untouched in both cases.
  O3  DISARM: the normal BACK release replays the saved firmware record back through the still
      patched applier (restoring +0x1CC bit0=1) and restores the applier prologue.  The 28-byte
      trampoline is deliberately NOT wiped (P0-1: a core may still hold the B.W in its I-cache):
      it stays the assembled blob, and the log says osdrel=0.
  O4  FAIL-CLOSED: if the 28-byte slot is not 0xFF and not our own trampoline (someone else's
      bytes), install() writes NOTHING and returns a status code; the applier stays original and
      the shadow block does not change.

usage: python port/gx9/navv4/test_navv4_osdoff.py [--bin out/GX9LDR_NAVV4.BIN]
                                                    [--navv3 out/GX9LDR_NAVV3.BIN]
                                                    [--readelf out/navanav.readelf.txt]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "novanav"))          # the proven harness (read-only)
sys.path.insert(0, str(ROOT / "out" / "osdplane"))        # the real-builder/applier harness (read-only)
import test_novanav_keys as T                             # noqa: E402
import test_applier_unicorn as A                          # noqa: E402
from unicorn import UC_HOOK_CODE                          # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_LR,
                               UC_ARM_REG_PC, UC_ARM_REG_SP)  # noqa: E402

H = T.H
ck = T.ck
kv = T.kv

PROG = ROOT / "out" / "gx9_dec" / "03_program.bin"
PROG_BASE = 0x03E80000
LOADER = ROOT / "out" / "loader_gx9.bin"
LD_SLOT = 0x03E9F000
RAMDUMP = ROOT / "out" / "ramdump" / "A1-liveview.BIN"

BZERO = 0x041B4CB8
PROBE_A = 0x0405F2E6
PROBE_B = 0x0405F2CC
BUILDER = 0x0406C2B2
APPLIER = 0x0407F9AA
APPLIER_ORIG = bytes.fromhex("10b5ceb0")
APPLIER_ORIG_W = 0xB0CEB510
STUBV = 0x03E9F0C8
STUBV_LEN = 28
STUBV_HOOK = 0x18
BLOCK = 0x05EE5DE4
BLOCK_SZ = 0x400
REG_UI, REG_UISRC, REG_OSD0 = 0x190, 0x120, 0x1CC
RET_MAGIC = 0x0000F00C
STACK_TOP = H.STACK_TOP

PAYLOAD = b""
NAVV3 = b""
SYMS: dict = {}


def u32(m, addr):
    return struct.unpack("<I", m.uc.mem_read(addr, 4))[0]


def rd(m, addr, n):
    return bytes(m.uc.mem_read(addr, n))


class OsdMachine(H.Machine):
    """H.Machine + the real program segment, the loader slot and the display shadow block.

    The base harness deliberately maps only the bytes the swap hook needs; OSDOFF also needs the
    visibility builder/applier (program segment 0x03E80000..0x047F0000), the loader-slot padding
    (0x03E9F0C8) and the display shadow block (0x05EE5DE4), which are planted here from the same
    firmware images the other offline tools use."""

    def __init__(self, payload, cfg, **kw):
        super().__init__(payload, cfg, **kw)
        uc = self.uc
        uc.mem_map(T.KEYPAGE, 0x1000)                # the measured key word page
        uc.mem_write(T.KEYBLK, struct.pack("<I", 0))
        uc.mem_map(0x00000000, 0x00100000)          # lock 0x13 words live at 0x00060000
        uc.mem_map(0x10000000, 0x00001000)          # lock release saves/restores this status word
        uc.mem_map(0x05E00000, 0x00100000)          # shadow block + mask cache
        uc.mem_write(0x05E00000, bytes(0x100000))
        # the dump covers 0x05EB0000..0x05F00000 (mask cache, UI mode, display block); the page
        # list at 0x05E00000 is not in the GXRM dump and is not read by the applier
        uc.mem_write(0x05EB0000,
                     A.load_gxrm_block(str(RAMDUMP), 0x05EB0000, 0x00050000))
        if not (RAMDUMP.read_bytes()[:4] == b"GXRM"):
            raise SystemExit(f"not a GXRM dump: {RAMDUMP}")
        uc.mem_write(PROG_BASE, PROG.read_bytes())
        uc.mem_write(LD_SLOT, LOADER.read_bytes())
        # the two panel probes are outside the logic under test (same two the offline tool stubs)
        uc.mem_write(PROBE_A, b"\x01\x20\x70\x47")   # movs r0,#1; bx lr
        uc.mem_write(PROBE_B, b"\x00\x20\x70\x47")   # movs r0,#0; bx lr
        uc.hook_add(UC_HOOK_CODE, self._osd_code, begin=BZERO, end=BZERO)

    def _osd_code(self, uc, address, size, user):
        if address == BZERO:                          # NEON memset: emulate the zeroing
            r0, r1 = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)
            if r1:
                uc.mem_write(r0, bytes(r1))
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        return

    def call(self, addr, args=()):
        uc = self.uc
        sp = STACK_TOP - 0x2000
        uc.reg_write(UC_ARM_REG_SP, sp)
        uc.reg_write(UC_ARM_REG_LR, RET_MAGIC | 1)
        for i, a in enumerate(args[:4]):
            uc.reg_write(UC_ARM_REG_R0 + i, a)
        uc.emu_start(addr | 1, RET_MAGIC, count=20_000_000)
        return uc.reg_read(UC_ARM_REG_R0)


def shadow0(m, out=0):
    return rd(m, BLOCK + out * 0x400, BLOCK_SZ)


def block_word(m, off, out=0):
    return u32(m, BLOCK + out * 0x400 + off)


def stubv_expected(m):
    """the payload's OWN 28-byte visibility trampoline with its run-time hook literal filled in.

    P0-1: after a release this blob must still be at 0x03E9F0C8.  The literal is osd_vis_filter|1,
    so the bytes that a stale B.W would execute are a valid call into this payload."""
    blob = bytearray(rd(m, SYMS["stubv_blob"][0], STUBV_LEN))
    blob[STUBV_HOOK:STUBV_HOOK + 4] = struct.pack("<I", SYMS["osd_vis_filter"][0] | 1)
    return bytes(blob)


def boot(payload, cfg):
    m = OsdMachine(payload, cfg)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        pc = m.uc.reg_read(UC_ARM_REG_PC)
        raise SystemExit(f"entry faulted: {m.error} at pc=0x{pc:08X}")
    return m


def release(m):
    T.write_key(m, 0)
    m.wrapper()
    T.write_key(m, T.M_BACK)
    m.wrapper()
    if m.error:
        raise SystemExit(f"release faulted: {m.error}")


# --------------------------------------------------------------------------- O0
def o0_osdoff0_is_v3(payload: bytes, navv3: bytes) -> None:
    print("O0: OSDOFF=0 leaves the applier, the trampoline area and the shadow block exactly as v3")
    cfg = T.cfgtxt(FRAMES=5, HOLD=0, PROBE=0, OSDOFF=0)
    m = boot(payload, cfg)
    m3 = boot(navv3, T.cfgtxt(FRAMES=5, HOLD=0, PROBE=0))
    ck(rd(m, APPLIER, 4) == APPLIER_ORIG, "navv4: applier prologue is still 10 B5 CE B0",
       rd(m, APPLIER, 4).hex())
    ck(rd(m3, APPLIER, 4) == APPLIER_ORIG, "navv3: applier prologue is still 10 B5 CE B0")
    ck(rd(m, STUBV, STUBV_LEN) == b"\xFF" * STUBV_LEN,
       "navv4: the 28-byte visibility trampoline area was never written")
    ck(shadow0(m) == shadow0(m3), "navv4 and navv3 leave the same 0x400-byte shadow block",
       f"{len(shadow0(m))} B")
    ck(kv(m.log(), "osdoff") == "0" and kv(m.log(), "osdarm") == "0",
       "the log says osdoff=0 osdarm=0", f"{kv(m.log(), 'osdoff')}/{kv(m.log(), 'osdarm')}")
    ck(kv(m.log(), "osdreq") == "0", "the log says osdreq=0", str(kv(m.log(), "osdreq")))
    ck(m.egl == 0, "the hold was not released during the snapshot", str(m.egl))


# --------------------------------------------------------------------------- O1
def o1_osdoff1_lcd(payload: bytes) -> None:
    print("O1: OSDOFF=1 + LCD -- +0x1CC bit0 clears, +0x190/+0x120 do not move, log names it")
    m = OsdMachine(payload, T.cfgtxt(FRAMES=100, HOLD=60000, PROBE=0, OSDOFF=1))
    T.write_key(m, 0)
    pre = shadow0(m)
    pre_ui, pre_src = block_word(m, REG_UI), block_word(m, REG_UISRC)
    m.entry()
    if m.error:
        raise SystemExit(f"entry faulted: {m.error}")
    ck(rd(m, APPLIER, 4) != APPLIER_ORIG, "the applier is patched", rd(m, APPLIER, 4).hex())
    ck(rd(m, STUBV, STUBV_LEN) != b"\xFF" * STUBV_LEN,
       "the 28-byte trampoline was written", rd(m, STUBV, 4).hex())
    osd0 = block_word(m, REG_OSD0)
    ck((osd0 & 1) == 0, "0x05EE5DE4+0x1CC bit0 is 0 (camera OSD plane off)",
       f"0x{osd0:08X}")
    ck(block_word(m, REG_UI) == pre_ui,
       "the UI plane mode +0x190 is unchanged", f"0x{pre_ui:08X}")
    ck(block_word(m, REG_UISRC) == pre_src,
       "the UI plane source +0x120 is unchanged", f"0x{pre_src:08X}")
    ck(shadow0(m)[:REG_OSD0] == pre[:REG_OSD0] and
       shadow0(m)[REG_OSD0 + 4:] == pre[REG_OSD0 + 4:],
       "the whole 0x400-byte block differs only inside the +0x1CC word")
    log = m.log()
    ck(kv(log, "osdoff") == "1" and kv(log, "osdarm") == "1",
       "the log says osdoff=1 osdarm=1", f"{kv(log, 'osdoff')}/{kv(log, 'osdarm')}")
    ck(kv(log, "osdreq") == "1", "the log says osdreq=1", str(kv(log, 'osdreq')))
    ck(kv(log, "osd0", ) == "0x%08X" % osd0, "the log's osd0= is the live +0x1CC word",
       f"{kv(log, 'osd0')} vs 0x{osd0:08X}")
    ck(kv(log, "osdst") == "0", "the log says osdst=0 (install/replay verified)",
       str(kv(log, "osdst")))
    ck(m.call(SYMS["osd_off_site_word"][0]) == APPLIER_ORIG_W,
       "install() read the original applier word (log osdsite=)",
       hex(m.call(SYMS["osd_off_site_word"][0])))
    ck(kv(log, "osdsite") == "0x%08X" % APPLIER_ORIG_W,
       "the log's osdsite= is that word", str(kv(log, "osdsite")))


# --------------------------------------------------------------------------- O2
def o2_evf_untouched(payload: bytes) -> None:
    print("O2: OSDOFF=1 + out!=0 (EVF/TV) -- v[8] is not modified; v[4..7] untouched")
    m = OsdMachine(payload, T.cfgtxt(FRAMES=100, HOLD=60000, PROBE=0, OSDOFF=1))
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit(f"entry faulted: {m.error}")
    filt = SYMS["osd_vis_filter"][0]
    # direct filter call: out=1, v8=1, v7=1, A/B/C = 1 -> only armed LCD writes v[8]
    buf = 0x00B80000
    m.uc.mem_write(buf, struct.pack("<11I", 1, 1, 1, 0, 1, 1, 1, 1, 1, 0, 2))
    m.call(filt, [buf])
    v = struct.unpack("<11I", rd(m, buf, 44))
    ck(v[8] == 1, "out=1: v[8] stays 1 (EVF/TV is not the OSD plane we own)", str(v[8]))
    ck(v[4:8] == (1, 1, 1, 1), "out=1: v[4..7] are untouched", str(v[4:8]))
    ck(v[9] == 0 and v[1:4] == (1, 1, 0), "out=1: v[1..3]/v[9] untouched", str(v[:10]))
    # ... and through the REAL applier: out=1 writes the second block; +0x1CC bit0 must not move
    before = block_word(m, REG_OSD0, out=1)
    rec = 0x00B80040
    m.uc.mem_write(rec, struct.pack("<11I", 1, 1, 1, 0, 0, 0, 0, 1, 1, 0, 2))
    m.call(APPLIER, [rec])
    after = block_word(m, REG_OSD0, out=1)
    # The applier itself sets bit0 from v[8]=1, so "unchanged" means "identical to the STOCK
    # applier fed the same record", not "identical before/after".  Our filter must not zero it.
    e = A.Emu()
    rbuf = A.STACK + A.STACK_SZ - 0x400
    e.uc.mem_write(rbuf, struct.pack("<11I", 1, 1, 1, 0, 0, 0, 0, 1, 1, 0, 2))
    e.call(A.APPLIER, [rbuf])
    stock = e.word(A.BLOCK_BASE + 0x400 + REG_OSD0)
    ck(after == stock, "out=1: the patched applier equals the STOCK applier for the same record",
       f"0x{after:08X} vs 0x{stock:08X}")
    ck((after & 1) == 1, "out=1: the firmware's own v[8]=1 leaves +0x1CC bit0=1 (we did not clear it)",
       f"0x{before:08X} -> 0x{after:08X}")
    # control: the same call with out=0 does clear the LCD word (so the stub really is active)
    rec0 = 0x00B80080
    m.uc.mem_write(rec0, struct.pack("<11I", 0, 1, 1, 0, 0, 0, 0, 1, 1, 0, 2))
    m.call(APPLIER, [rec0])
    ck((block_word(m, REG_OSD0) & 1) == 0, "control out=0: the LCD +0x1CC bit0 is 0",
       f"0x{block_word(m, REG_OSD0):08X}")


# --------------------------------------------------------------------------- O3
def o3_disarm_restores(payload: bytes) -> None:
    print("O3: BACK release disarms -- replay restores +0x1CC bit0=1, applier and slot restored")
    m = OsdMachine(payload, T.cfgtxt(FRAMES=100, HOLD=60000, PROBE=0, OSDOFF=1))
    T.write_key(m, 0)
    pre_osd = block_word(m, REG_OSD0)
    pre_ui, pre_src = block_word(m, REG_UI), block_word(m, REG_UISRC)
    m.entry()
    if m.error:
        raise SystemExit(f"entry faulted: {m.error}")
    ck((block_word(m, REG_OSD0) & 1) == 0, "armed: +0x1CC bit0 is 0 before release")
    release(m)
    ck(m.egl == 1, "BACK released the hold", f"egl={m.egl}")
    ck(block_word(m, REG_OSD0) == pre_osd,
       "disarmed: +0x1CC is back to its arm-time value", f"0x{block_word(m, REG_OSD0):08X}")
    ck((block_word(m, REG_OSD0) & 1) == (pre_osd & 1),
       "disarmed: +0x1CC bit0 is back", f"0x{block_word(m, REG_OSD0):08X}")
    ck(block_word(m, REG_UI) == pre_ui and block_word(m, REG_UISRC) == pre_src,
       "disarmed: UI plane/source are unchanged", f"0x{block_word(m, REG_UI):08X}")
    ck(rd(m, APPLIER, 4) == APPLIER_ORIG, "disarmed: applier prologue restored",
       rd(m, APPLIER, 4).hex())
    ck(rd(m, STUBV, STUBV_LEN) == stubv_expected(m),
       "disarmed: the trampoline is NOT wiped -- it still holds the assembled blob (executable)",
       rd(m, STUBV, 8).hex())
    ck(m.call(SYMS["osd_off_rel"][0]) == 0x00,
       "disarmed: osdrel=0 (the applier restore read back)",
       hex(m.call(SYMS["osd_off_rel"][0])))
    log = m.log()
    ck(kv(log, "osdoff") == "1" and kv(log, "osdarm") == "0",
       "final log: osdoff=1 (sticky) osdarm=0 (live)", f"{kv(log, 'osdoff')}/{kv(log, 'osdarm')}")
    ck(kv(log, "osd0") == "0x%08X" % block_word(m, REG_OSD0),
       "final log: osd0= is the restored word", f"{kv(log, 'osd0')}")
    ck(kv(log, "osdrel") == "0", "final log: osdrel=0 (the restore read back)",
       str(kv(log, "osdrel")))


# --------------------------------------------------------------------------- O4
def o4_fail_closed(payload: bytes) -> None:
    print("O4: fail-closed -- a dirty trampoline area makes install() write nothing")
    # Call the payload's install() directly: a full boot would be refused earlier by the SWAP
    # install (it owns the same 104-byte slot and requires it to be 0xFF), which is a different
    # check.  Here only the OSD installer runs, with its 28-byte area planted dirty.
    m = OsdMachine(payload, T.cfgtxt(FRAMES=5, HOLD=0, PROBE=0, OSDOFF=1))
    pre = shadow0(m)
    pre_osd = block_word(m, REG_OSD0)
    m.uc.mem_write(STUBV, b"\x00" * STUBV_LEN)
    r = m.call(SYMS["osd_off_install"][0])
    ck(r == 0x33, "install() returns OSD_WHY_SLOT (0x33)", hex(r))
    ck(rd(m, APPLIER, 4) == APPLIER_ORIG,
       "the applier was NOT patched", rd(m, APPLIER, 4).hex())
    ck(block_word(m, REG_OSD0) == pre_osd, "the shadow +0x1CC word did not change",
       f"0x{pre_osd:08X}")
    ck(shadow0(m) == pre, "the whole shadow block is unchanged (no bytes written to the OSD path)")
    ck(rd(m, STUBV, STUBV_LEN) == b"\x00" * STUBV_LEN,
       "the dirty trampoline area was not partially overwritten")
    ck(m.call(SYMS["osd_off_rel"][0]) == 0x42,
       "the site was not ours: osdrel=0x42 (nothing written over it)",
       hex(m.call(SYMS["osd_off_rel"][0])))
    ck(kv(m.log(), "osdoff") is None, "no log was written (install never touched the card)")


# --------------------------------------------------------------------------- main
def main() -> int:
    global PAYLOAD, NAVV3, SYMS
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NAVV4.BIN"))
    ap.add_argument("--navv3", default=str(ROOT / "out" / "GX9LDR_NAVV3.BIN"))
    ap.add_argument("--readelf", default=str(HERE / "out" / "navanav.readelf.txt"))
    args = ap.parse_args()

    PAYLOAD = Path(args.bin).read_bytes()
    if PAYLOAD[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)
    NAVV3 = Path(args.navv3).read_bytes()
    if NAVV3[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.navv3)
    T.SYMS = T.load_syms(Path(args.readelf))
    SYMS = T.SYMS
    for need in ("osd_vis_filter", "osd_off_install", "osd_off_disarm", "osd_off_shadow",
                 "osd_off_armed", "osd_off_slot_matches", "osd_off_site_word", "osd_off_rel",
                 "stubv_blob"):
        if need not in T.SYMS:
            raise SystemExit(f"symbol {need} missing from {args.readelf}")
    print(f"payload {len(PAYLOAD):,} B  v3 baseline {len(NAVV3):,} B")
    print(f"program {PROG}  shadow dump {RAMDUMP}\n")

    t0 = time.time()
    o0_osdoff0_is_v3(PAYLOAD, NAVV3)
    print()
    o1_osdoff1_lcd(PAYLOAD)
    print()
    o2_evf_untouched(PAYLOAD)
    print()
    o3_disarm_restores(PAYLOAD)
    print()
    o4_fail_closed(PAYLOAD)
    print()
    print(f"{H.CHECKS} checks, {H.FAILS} failed  ({time.time() - t0:.1f}s)")
    return 0 if H.FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
