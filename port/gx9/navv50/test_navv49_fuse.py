#!/usr/bin/env python3
"""test_navv49_fuse.py -- the boot-attempt fuse, measured on the REAL navv49 payload under unicorn.

WHAT IS BEING PROVEN (reports/fuse-2026-12-13.md 3)
  F1  BUILD AND PLACEMENT.  out/navv49.sealed.bin exists, the GX9S trailer verifies, the record
      address 0x00B2F000 is outside the payload's loader window (base + 1 MiB), outside the
      runtime program segment and below the slot end; the linked image's .bss stays clear of the
      two canaries.  Only navanav.o and fuse.o differ from navv46's object set.
  F2  THE RECORD.  32 B, magic/ver, crc32 (the C implementation == zlib's IEEE CRC32), the field
      offsets, and a Python encoder that both decodes the payload's own record and forges records
      for the gate tests.
  F3  THE GATE.  fail<3 flies, fail>=3 fuses; a damaged/absent record reads as "count 0" and can
      never fuse on its own; a valid record with fail=3 does fuse (that is the durability the
      card file could not provide).
  F4  THE LOOP.  Three boots that reach install() and never prove themselves are charged 1,2,3;
      the fourth boot installs NOTHING.  Measured by the whole-space store audit (EMPTY), the
      acre_tsk log (EMPTY), the site words (unchanged), the framebuffer (unchanged), the card
      writes (only a:\\NOVAFUSE.TXT, written once) and the return value (V_FUSE=4).
  F5  THE FUSED BOOT CANNOT RESET THE CAMERA, structurally: no install(), no paint, no task, no
      hook, no dly_tsk, no p_ticks loop -- for an AWAY=0 card, an AWAY=1 card and a card that asks
      for OSDOFF/MUTEKEY/LUTHOOK.
  F6  PROOF.  30 s AND 120 exchanges proves the flight and clears the counter; either one alone
      does not; a complete release proves it immediately (no log token, so the AWAY=0 equivalence
      log stays navv46's).
  F7  RECOVERY.  a:\\NOVAFUSE.OK (one-shot, consumed) or Fn2+SET at power-on; one key alone does
      not; an empty token does not.
  F8  TORN / DAMAGED.  a short record, a bad CRC, a zeroed magic all read as count 0; the next
      claim repairs the record; a crash loop with a torn record still fuses (the RAM count is not
      lost).
  F9  ROLLBACK.  an install() that refuses is NOT an unproven boot: repeated refusals never fuse.
  F10 THE DRAM EXPERIMENT.  The window canary (inside the loader read window) and the tail canary
      (outside it) are logged; the tail survives even a loader that zero-fills its whole 1 MiB
      buffer.

SIMULATION OF A RESET
  A real reset re-runs the flashed loader, which reads the payload FILE back to 0x00A13000; RAM
  outside the file's length is not touched (that is the premise the fuse rests on, and the tail
  canary measures it).  reboot() models exactly that: it re-writes the sealed image at the payload
  base, zeroes the emulated clock and calls entry() again on the SAME machine, so firmware patches,
  the record and the two canaries persist -- which is what the camera does.

usage: python port/gx9/navv49/test_navv49_fuse.py [--bin ...] [--parent ...]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv43_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
from unicorn import UC_HOOK_CODE                            # noqa: E402
from unicorn.arm_const import UC_ARM_REG_R0                 # noqa: E402

PASSES, FAILS = [], []


def ck(ok, what, detail=""):
    (PASSES if ok else FAILS).append(what)
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what,
                           ("  (%s)" % (detail,)) if detail else ""))
    return bool(ok)


# ---- the contract, restated here so a wrong header constant is caught --------------------------
FUSE_MAGIC = 0x3146564E
FUSE_LIMIT = 3
FUSE_OK_MS = 30000
FUSE_OK_FRAMES = 120
FUSE_RAM = 0x00B2F000
FUSE_CAN_WIN = 0x00B12000
FUSE_CAN_TAIL = 0x00B2E000
FUSE_CAN_MAGIC = 0x314E5643
PAYLOAD_BASE = 0x00A13000
LOADER_MAX = 0x00100000
PROGRAM_LO, PROGRAM_HI = 0x03E80000, 0x047F0000
SLOT_LO, SLOT_HI = 0x009F0000, 0x00B33000
ST_FREE, ST_CLAIMED, ST_PROVEN, ST_FUSED = 0, 1, 2, 3
V_FUSE = 4
TOKEN = b"a:\\NOVAFUSE.OK"
NOTICE = b"a:\\NOVAFUSE.TXT"
FS_ENTRIES = (0x04209A2C, 0x04209BEA, 0x04209C28, 0x04209BDC, 0x040E5AA2)

CFG_AWAY0 = b"AWAY=0\nHOOK=1\n"
CFG_AWAY1 = b"AWAY=1\nHOOK=1\n"
CFG_HEAVY = b"AWAY=0\nHOOK=1\nOSDOFF=1\nMUTEKEY=2\nLUTHOOK=1\n"


# --------------------------------------------------------------------------- record helpers
def rec_pack(fail, total=1, state=ST_CLAIMED, seq=1, claim_ms=0, flags=0, magic=FUSE_MAGIC):
    head = struct.pack("<7I", magic, fail & 0xFFFFFFFF, total & 0xFFFFFFFF,
                       state & 0xFFFFFFFF, seq & 0xFFFFFFFF,
                       claim_ms & 0xFFFFFFFF, flags & 0xFFFFFFFF)
    return head + struct.pack("<I", zlib.crc32(head) & 0xFFFFFFFF)


def rec_read(m):
    raw = bytes(m.uc.mem_read(FUSE_RAM, 32))
    magic, fail, total, state, seq, claim, flags, crc = struct.unpack("<8I", raw)
    return dict(raw=raw, magic=magic, fail=fail, total=total, state=state, seq=seq,
                claim_ms=claim, flags=flags, crc=crc,
                crc_ok=(magic == FUSE_MAGIC and crc == (zlib.crc32(raw[:28]) & 0xFFFFFFFF)))


def rec_valid(m):
    r = rec_read(m)
    return r["crc_ok"] and r["state"] <= ST_FUSED


def plant(m, fail, state=ST_CLAIMED, seq=1, total=1):
    m.uc.mem_write(FUSE_RAM, rec_pack(fail, total=total, state=state, seq=seq))


# --------------------------------------------------------------------------- boot helpers
def machine(bin_bytes, cfg=CFG_AWAY0, files=None):
    m = H.Machine(bin_bytes, cfg)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    T.write_key(m, 0)
    return m


def start(m, audit=True):
    if audit:
        m.start_audit()
        m.audit = []
    m.acre = []
    m.entry()
    return m


def reboot(m, bin_bytes, zero_fill=False):
    """the flashed loader reads the file again; RAM beyond the file is untouched (unless the test
    deliberately models a loader that zero-fills its whole 1 MiB buffer)."""
    if zero_fill:
        m.uc.mem_write(PAYLOAD_BASE, b"\0" * LOADER_MAX)
    m.uc.mem_write(PAYLOAD_BASE, bin_bytes)
    m.clock = 0
    m.error = None
    m.audit = []
    m.acre = []
    m.entry()
    return m


def r0(m):
    return m.uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF


def io_of(m, path):
    d = m.io.get(path)
    return dict(d) if d else {"open": 0, "read": 0, "write": 0, "close": 0, "remove": 0}


def io_sum(m):
    return {p: dict(v) for p, v in m.io.items()}


def io_delta(after, before):
    out = {}
    for p in set(after) | set(before):
        a, b = after.get(p, {}), before.get(p, {})
        d = {k: a.get(k, 0) - b.get(k, 0) for k in ("open", "read", "write", "close", "remove")}
        if any(d.values()):
            out[p] = d
    return out


def dly_hook(m):
    """count dly_tsk() calls made during the next run"""
    st = {"n": 0}

    def cb(uc, addr, size, user):
        st["n"] += 1
    m.uc.hook_add(UC_HOOK_CODE, cb, begin=H.H.DLY_TSK, end=H.H.DLY_TSK)
    return st


# =========================================================================== F1 build/placement
def group_build(bin_bytes, parent_bytes):
    print("\nF1 BUILD AND PLACEMENT")
    ck(len(bin_bytes) > 0, "F1 the sealed image exists and is non-empty", "%d B" % len(bin_bytes))
    gxld = struct.unpack_from("<I", bin_bytes, 4)[0]
    ck(gxld > 0x800, "F1 the GXLD size word is plausible", hex(gxld))
    ck(len(bin_bytes) == gxld + 40, "F1 the file is exactly the GXLD image + the 40 B GX9S trailer",
       "%d vs %d" % (len(bin_bytes), gxld + 40))
    magic, fmt, abi, fw, plen, crc, flags, r0t, r1t = struct.unpack_from("<4sHHIIIIII", bin_bytes, gxld)
    ck(magic == b"GX9S", "F1 the trailer magic is GX9S", magic)
    ck(fmt == 1, "F1 the trailer format is 1", fmt)
    ck(crc == (zlib.crc32(bin_bytes[:gxld]) & 0xFFFFFFFF),
       "F1 the trailer CRC32 covers the GXLD image", hex(crc))
    ck(plen == gxld, "F1 the trailer length is the image length", hex(plen))
    ck(fw == 0x0151, "F1 the trailer says firmware 0x0151 (the one card the sites were measured on)",
       hex(fw))
    ck(abi == 1, "F1 the trailer ABI is global-abi 1", abi)
    ck(flags & 1 == 1, "F1 FLAG_FW_EXACT is set (the card pins the firmware)", hex(flags))
    ck(r0t == 0 and r1t == 0, "F1 the trailer pad is zero", "%d/%d" % (r0t, r1t))

    # placement: the three proofs, re-derived independently of the C asserts
    ck(FUSE_RAM >= PAYLOAD_BASE + LOADER_MAX,
       "F1 the record is ABOVE the loader's whole 1 MiB read window",
       "0x%X >= 0x%X + 0x%X" % (FUSE_RAM, PAYLOAD_BASE, LOADER_MAX))
    ck(FUSE_RAM + 32 <= SLOT_HI, "F1 the record is inside the payload slot",
       "0x%X+32 <= 0x%X" % (FUSE_RAM, SLOT_HI))
    ck(not (PROGRAM_LO <= FUSE_RAM < PROGRAM_HI),
       "F1 the record is OUTSIDE the runtime program segment", "0x%X" % FUSE_RAM)
    ck(not (PROGRAM_LO <= FUSE_CAN_WIN < PROGRAM_HI) and not (PROGRAM_LO <= FUSE_CAN_TAIL < PROGRAM_HI),
       "F1 both canaries are outside the program segment too")
    ck(FUSE_CAN_WIN < PAYLOAD_BASE + LOADER_MAX, "F1 canary A is INSIDE the loader read window (the control)")
    ck(FUSE_CAN_TAIL >= PAYLOAD_BASE + LOADER_MAX, "F1 canary B is OUTSIDE it (the tail proof)")
    ck(FUSE_CAN_TAIL + 4 <= FUSE_RAM and FUSE_RAM + 32 <= SLOT_HI,
       "F1 canary B and the record do not overlap and both fit below slot_end")
    ck(PAYLOAD_BASE + len(bin_bytes) < FUSE_CAN_WIN - 0x1000,
       "F1 the sealed file itself ends well below canary A",
       "file end 0x%X" % (PAYLOAD_BASE + len(bin_bytes)))

    # only navanav.o + fuse.o may differ from navv46's object set
    p46 = HERE.parent / "navv46" / "out"
    same, diff, new = 0, [], []
    for o in sorted(HERE.glob("out/*.o")):
        po = p46 / o.name
        if not po.exists():
            new.append(o.name)
            continue
        if o.read_bytes() == po.read_bytes():
            same += 1
        else:
            diff.append(o.name)
    ck(diff == ["navanav.o"], "F1 the only SHARED object that differs is navanav.o", str(diff))
    ck(new == ["fuse.o"], "F1 the only NEW object is fuse.o", str(new))
    ck(same >= 35, "F1 every other object is navv46's, byte for byte", "%d identical" % same)

    # the linked layout keeps .bss away from the canaries
    syms = H.load_syms(str(HERE / "out" / "navanav.nm.txt"))
    bss_end = syms.get("__bss_end") or syms.get("_end")
    ck(bss_end is not None and bss_end <= FUSE_CAN_TAIL,
       "F1 the linked .bss ends below canary B (the link-time assert, re-checked)",
       hex(bss_end or 0))
    ck(bss_end is not None and bss_end < FUSE_RAM, "F1 .bss ends below the record")
    for name in ("entry", "fuse_boot", "fuse_claim", "fuse_proven", "fuse_tick", "fuse_abort",
                 "fuse_recover", "fuse_notice", "fuse_crc32", "fuse_claim_fail"):
        ck(name in syms, "F1 the symbol %s is in the linked image" % name)

    # the C CRC32 is zlib's
    ck((zlib.crc32(b"123456789") & 0xFFFFFFFF) == 0xCBF43926,
       "F1 reference: the IEEE CRC32 of '123456789' is 0xCBF43926 (the constant fuse.c targets)")

    # the build is genuinely a superset: navv46 must not contain the fuse symbols
    psyms = H.load_syms(str(p46 / "navanav.nm.txt"))
    ck("fuse_boot" not in psyms and "fuse_claim" not in psyms,
       "F1 navv46's image has no fuse symbol (navv49 is the first build with it)")
    ck(len(bin_bytes) > len(parent_bytes), "F1 navv49 is larger than navv46 (the new code is really there)",
       "%d vs %d B" % (len(bin_bytes), len(parent_bytes)))


# =========================================================================== F2 the record
def group_record(bin_bytes):
    print("\nF2 THE RECORD (32 B, magic + count + total + state + seq + claim + crc)")
    m = machine(bin_bytes)
    start(m, audit=False)
    r = rec_read(m)
    ck(r["magic"] == FUSE_MAGIC, "F2 the payload wrote the magic", hex(r["magic"]))
    ck(r["fail"] == 1, "F2 the first boot's claim wrote fail=1", r["fail"])
    ck(r["total"] == 1, "F2 ... and total=1", r["total"])
    ck(r["state"] == ST_CLAIMED, "F2 ... and state=CLAIMED", r["state"])
    ck(r["seq"] == 1, "F2 ... and seq=1", r["seq"])
    ck(r["claim_ms"] > 0, "F2 ... and claim_ms is the p_ticks() of the claim", r["claim_ms"])
    ck(r["flags"] == 0, "F2 flags are reserved/zero", r["flags"])
    ck(r["crc_ok"], "F2 the stored crc32 matches the record's own bytes", hex(r["crc"]))
    ck(len(r["raw"]) == 32, "F2 the record is 32 B")
    ck(struct.unpack_from("<I", r["raw"], 28)[0] == r["crc"], "F2 the crc lives at +28 (the header's assert)")
    ck(struct.unpack_from("<I", r["raw"], 4)[0] == r["fail"], "F2 fail lives at +4")
    ck(struct.unpack_from("<I", r["raw"], 8)[0] == r["total"], "F2 total lives at +8")
    ck(struct.unpack_from("<I", r["raw"], 12)[0] == r["state"], "F2 state lives at +12")
    ck(struct.unpack_from("<I", r["raw"], 16)[0] == r["seq"], "F2 seq lives at +16")
    ck(struct.unpack_from("<I", r["raw"], 20)[0] == r["claim_ms"], "F2 claim_ms lives at +20")
    # forged round-trip
    for fail in (0, 1, 2, 3, 7):
        b = rec_pack(fail, total=9, state=ST_PROVEN, seq=5, claim_ms=0x1234)
        magic, f2, t2, s2, q2, c2, fl2, cr2 = struct.unpack("<8I", b)
        ck(magic == FUSE_MAGIC and f2 == fail and t2 == 9 and s2 == ST_PROVEN and q2 == 5
           and c2 == 0x1234 and fl2 == 0 and cr2 == (zlib.crc32(b[:28]) & 0xFFFFFFFF),
           "F2 forge/redecode round-trip at fail=%d" % fail)
    # a flipped byte in the CRC itself
    b = bytearray(rec_pack(3))
    b[28] ^= 1
    ck(struct.unpack("<I", bytes(b[28:]))[0] != zlib.crc32(bytes(b[:28])) & 0xFFFFFFFF,
       "F2 flipping a crc byte makes the record invalid")
    # the record address is stable in the payload's own header view
    hdr = struct.unpack_from("<I", bin_bytes, 4)[0]
    ck(FUSE_RAM - PAYLOAD_BASE > hdr, "F2 the record is beyond the image the loader reads",
       "record +0x%X vs image +0x%X" % (FUSE_RAM - PAYLOAD_BASE, hdr))


# =========================================================================== F3 the gate
def group_gate(bin_bytes):
    print("\nF3 THE GATE (fail<3 flies, fail>=3 fuses, damaged reads as 0)")
    cases = [(0, False), (1, False), (2, False), (3, True), (4, True), (9, True)]
    for fail, want_fused in cases:
        m = machine(bin_bytes)
        plant(m, fail)
        start(m)
        fused = (len(m.audit) == 0 and NOTICE in m.files)
        ck(fused == want_fused, "F3 a planted record with fail=%d %s" % (fail, "FUSES" if want_fused else "flies"),
           "r0=0x%X audit=%d" % (r0(m), len(m.audit)))
        if want_fused:
            ck(rec_read(m)["fail"] == fail, "F3 ... and a fused boot does not touch the record")
        else:
            ck(rec_read(m)["fail"] == fail + 1, "F3 ... and the claim advanced the counter to %d" % (fail + 1))
    # damaged records can never fuse
    bad = [
        ("a zeroed record", b"\0" * 32),
        ("magic only", struct.pack("<I", FUSE_MAGIC) + b"\0" * 28),
        ("a bad crc", rec_pack(3)[:28] + b"\0\0\0\0"),
        ("a short/torn record", rec_pack(3)[:12]),
        ("a wild state word", rec_pack(3, state=0xEE) [:-4] +
         struct.pack("<I", zlib.crc32(rec_pack(3, state=0xEE)[:28]) & 0xFFFFFFFF)),
    ]
    for name, raw in bad:
        m = machine(bin_bytes)
        m.uc.mem_write(FUSE_RAM, raw)
        start(m)
        ck(NOTICE not in m.files and len(m.audit) > 0,
           "F3 %s reads as count 0 -> the boot INSTALLS, it never fuses on corruption" % name,
           "audit=%d" % len(m.audit))
        ck(rec_valid(m), "F3 ... and this boot's own claim repaired the record")
    # a valid fused record is durable even when the RAM is otherwise cold (the card was pulled):
    m = machine(bin_bytes)
    plant(m, 3, state=ST_FUSED, seq=7, total=3)
    start(m)
    ck(NOTICE in m.files and len(m.audit) == 0,
       "F3 a valid record with fail=3 keeps the fuse on a later boot (durability)")
    ck(rec_read(m)["seq"] == 7 and rec_read(m)["fail"] == 3,
       "F3 ... and the fused boot leaves the record exactly as it found it")


# =========================================================================== F4 the loop
def run_loop(m, bin_bytes, n=3):
    """boot 1..n each reaching install() and never proving itself; returns the per-boot records"""
    out = []
    for _ in range(n):
        reboot(m, bin_bytes)
        out.append(rec_read(m))
    return out


def group_loop(bin_bytes, parent_bytes):
    print("\nF4 THE LOOP: three unproven boots, the fourth installs NOTHING")
    m = machine(bin_bytes)
    m.start_audit()
    m.entry()
    seq = [rec_read(m)]
    logs = [m.logtext()]
    for _ in range(2):
        reboot(m, bin_bytes)
        seq.append(rec_read(m))
        logs.append(m.logtext())
    for i, r in enumerate(seq):
        ck(r["fail"] == i + 1, "F4 boot %d claimed fail=%d" % (i + 1, i + 1), r["fail"])
        ck(r["state"] == ST_CLAIMED, "F4 boot %d left state=CLAIMED (unproven)" % (i + 1))
    ck("fuse_kept1" in logs[1] and "fuse_fail1" in logs[1] and "fuse_try2" in logs[1],
       "F4 the second boot's log carries kept/fail/try",
       [w for w in logs[1].split() if w.startswith("fuse")][:6])
    ck("fuse_kept2" in logs[2] and "fuse_fail2" in logs[2] and "fuse_try3" in logs[2],
       "F4 the third boot's log carries kept2/fail2/try3",
       [w for w in logs[2].split() if w.startswith("fuse")][:6])
    ck("fuse_kept" not in logs[0], "F4 the first boot's log carries no kept token (cold record)")

    # ---- the fourth boot: FUSED.  Snapshot everything first.
    before_sites = m.site_words()
    before_fb_a = m.rd(H.H.FB_A, 0x384000)
    before_fb_b = m.rd(H.H.FB_B, 0x384000)
    before_log = m.log()
    before_files = sorted(m.files)
    before_io = io_sum(m)
    m.audit = []
    m.acre = []
    dl = dly_hook(m)
    reboot(m, bin_bytes)
    after = rec_read(m)
    ck(r0(m) == V_FUSE, "F4 boot 4 returns V_FUSE (4), not HOOKED/REFUSE", r0(m))
    ck(len(m.audit) == 0, "F4 boot 4 performed ZERO stores outside the payload window (store audit empty)",
       "%d stores" % len(m.audit))
    ck(m.writes == [], "F4 boot 4 wrote nothing in the mirror window", str(m.writes[:3]))
    ck(len(m.acre) == 0, "F4 boot 4 created ZERO kernel tasks", "acre=%d" % len(m.acre))
    ck(dl["n"] == 0, "F4 boot 4 called dly_tsk ZERO times (it cannot park the mount body)", dl["n"])
    ck(m.site_words() == before_sites, "F4 not one firmware site word changed", str(m.site_words()))
    ck(m.rd(H.H.FB_A, 0x384000) == before_fb_a and m.rd(H.H.FB_B, 0x384000) == before_fb_b,
       "F4 not one framebuffer byte changed (no paint, no compose)")
    ck(m.log() == before_log, "F4 boot 4 did not write a:\\NOVAHOLD.LOG (the crash log is preserved)")
    ck(after == seq[-1], "F4 boot 4 left the record byte-identical", str(after["raw"][:12].hex()))
    ck(NOTICE in m.files, "F4 boot 4 wrote the notice a:\\NOVAFUSE.TXT")
    notice = bytes(m.files[NOTICE])
    ck(b"FUSE n=3/3" in notice, "F4 the notice names 3/3", notice[:40])
    ck(b"STOCK" in notice, "F4 the notice says the camera is running stock firmware")
    ck(b"NOVAFUSE.OK" in notice, "F4 the notice names the recovery token")
    ck(b"Fn2+SET" in notice, "F4 the notice names the key chord")
    ck(set(m.files) - set(before_files) == {NOTICE},
       "F4 the ONLY new card file is the notice", str(sorted(set(m.files) - set(before_files))))
    delta = io_delta(io_sum(m), before_io)
    ck(delta == {NOTICE: {"open": 2, "read": 0, "write": 1, "close": 1, "remove": 0},
                 TOKEN: {"open": 1, "read": 0, "write": 0, "close": 0, "remove": 0}},
       "F4 boot 4's card I/O is exactly: read the token, read+write the notice", str(delta))

    # ---- the fifth boot: still fused, and now the notice is already correct -> ZERO writes
    before_io = io_sum(m)
    m.audit = []
    m.acre = []
    reboot(m, bin_bytes)
    ck(r0(m) == V_FUSE, "F4 boot 5 still returns V_FUSE")
    ck(len(m.audit) == 0 and len(m.acre) == 0, "F4 boot 5: still zero stores, zero tasks")
    delta = io_delta(io_sum(m), before_io)
    ck(delta.get(NOTICE, {}).get("write", 0) == 0,
       "F4 boot 5 did NOT rewrite the notice (idempotent fused boot)", str(delta))
    ck(rec_read(m) == after, "F4 boot 5 left the record untouched")

    # ---- a deleted notice is rewritten exactly once
    del m.files[NOTICE]
    m.audit = []
    reboot(m, bin_bytes)
    ck(NOTICE in m.files and bytes(m.files[NOTICE]) == notice,
       "F4 deleting the notice makes the next fused boot rewrite it, byte for byte")

    # ---- the fused boot of a parent (navv46) would have installed: the difference is the fuse
    p = machine(parent_bytes)
    start(p)
    ck(len(p.audit) > 0 and p.acre != [],
       "F4 control: navv46 on the same machine after one boot installs and creates its task")


# =========================================================================== F5 fused audit matrix
def group_fused_matrix(bin_bytes):
    print("\nF5 A FUSED BOOT CANNOT RESET THE CAMERA -- AWAY=0, AWAY=1 and a heavy card")
    for name, cfg in (("AWAY=0", CFG_AWAY0), ("AWAY=1", CFG_AWAY1), ("OSDOFF+MUTEKEY+LUT", CFG_HEAVY)):
        m = machine(bin_bytes, cfg)          # the harness plants the card CFG (a:\NOVAHOLD.CFG)
        m.uc.mem_write(FUSE_RAM, rec_pack(3, state=ST_FUSED, seq=9, total=3))
        cfg_before = bytes(m.files.get(b"a:\\NOVAHOLD.CFG", b""))
        before_io = io_sum(m)
        m.start_audit()
        m.audit = []
        m.acre = []
        dl = dly_hook(m)
        m.entry()
        ck(r0(m) == V_FUSE, "F5 [%s] the fused boot returns V_FUSE" % name, r0(m))
        ck(len(m.audit) == 0, "F5 [%s] store audit empty (zero firmware writes)" % name, len(m.audit))
        ck(len(m.acre) == 0, "F5 [%s] zero acre_tsk calls" % name)
        ck(dl["n"] == 0, "F5 [%s] zero dly_tsk calls (it cannot park the mount body)" % name)
        ck(m.files.get(b"a:\\NOVABOOT.DAT") is None,
           "F5 [%s] no boot-counter write in the fused state" % name)
        logs = [p for p in m.files if p.endswith(b".LOG")]
        ck(logs == [], "F5 [%s] no log file was created by the fused boot" % name, str(logs))
        ck(bytes(m.files.get(b"a:\\NOVAHOLD.CFG", b"")) == cfg_before,
           "F5 [%s] the card config is unchanged" % name)
        delta = io_delta(io_sum(m), before_io)
        ck(set(delta) <= {NOTICE, TOKEN},
           "F5 [%s] only the notice/token paths were touched" % name, str(sorted(delta)))
        ck(m.site_words()["funnel"] == 0xB5704A40 and m.site_words()["stub0"] == 0xFFFFFFFF,
           "F5 [%s] funnel original and stub slot still 0xFF" % name, str(m.site_words()))


# =========================================================================== F6 proof
def group_proof(bin_bytes):
    print("\nF6 PROOF: the 15 s menu release (AWAY=0), the 30 s/120-exchange window (AWAY=1)")
    # (a) an AWAY=0 flight ends by DESIGN at DEF_HOLD_MS=15000 with a complete release; that is the
    #     normal end of every non-AWAY flight and it must clear the counter immediately.
    m = machine(bin_bytes, CFG_AWAY0)
    start(m)
    for _ in range(60):
        m.clock += 300                      # 18 s
        m.wrapper()
    r = rec_read(m)
    ck(r["fail"] == 0 and r["state"] == ST_PROVEN and r["crc_ok"],
       "F6 an AWAY=0 flight that reaches its normal 15 s release is PROVEN",
       "fail=%d state=%d" % (r["fail"], r["state"]))
    ck("when=final" in m.logtext(), "F6 ... and the release really happened (when=final)")
    ck("fuse=ok" not in m.logtext(),
       "F6 ... but no fuse=ok token is printed (the release log must stay navv46's byte for byte)")

    # (b) AWAY=1 has NO hold budget, so the liveness window is the only proof there
    m = machine(bin_bytes, CFG_AWAY1)
    start(m)
    for _ in range(FUSE_OK_FRAMES + 10):
        m.clock += 300
        m.wrapper()
    r = rec_read(m)
    ck(r["fail"] == 0 and r["state"] == ST_PROVEN and r["crc_ok"],
       "F6 an AWAY=1 flight with 120+ exchanges over 30 s is PROVEN",
       "fail=%d state=%d" % (r["fail"], r["state"]))
    seq = r["seq"]
    for _ in range(5):
        m.clock += 300
        m.wrapper()
    ck(rec_read(m)["seq"] == seq, "F6 the proof is one-shot: later exchanges do not rewrite the record")

    # (c) the liveness proof is logged once the periodic summary fires (every 200 exchanges)
    while True:
        m.clock += 300
        m.wrapper()
        if "fuse=ok" in m.logtext() or m.clock > 200000:
            break
    ck("fuse=ok" in m.logtext(), "F6 the liveness proof appears in the log as fuse=ok")

    # (c2) the brief's T=60 s case: a flight that lives a full minute is unambiguously proven
    m = machine(bin_bytes, CFG_AWAY1)
    start(m)
    for _ in range(240):
        m.clock += 250                      # 60 s of a live AWAY flight
        m.wrapper()
    r = rec_read(m)
    ck(r["state"] == ST_PROVEN and r["fail"] == 0 and r["crc_ok"],
       "F6 a flight that lives a full 60 s is PROVEN (the brief's T=60 s case)",
       "state=%d fail=%d" % (r["state"], r["fail"]))

    # (d) time alone is not enough
    m = machine(bin_bytes, CFG_AWAY1)
    start(m)
    m.clock += FUSE_OK_MS + 1000
    m.wrapper()
    r = rec_read(m)
    ck(r["state"] == ST_CLAIMED and r["fail"] == 1,
       "F6 31 s but ONE exchange does NOT prove (the frame gate)", "state=%d" % r["state"])

    # (e) exchanges alone are not enough
    m = machine(bin_bytes, CFG_AWAY1)
    start(m)
    for _ in range(FUSE_OK_FRAMES + 5):
        m.wrapper()
    ck(rec_read(m)["state"] == ST_CLAIMED,
       "F6 125 exchanges in the same millisecond do NOT prove (the time gate)")

    # (f) one frame short / then the tick that sees 120 completed exchanges
    m = machine(bin_bytes, CFG_AWAY1)
    start(m)
    for _ in range(FUSE_OK_FRAMES - 1):
        m.clock += 400
        m.wrapper()
    ck(rec_read(m)["state"] == ST_CLAIMED, "F6 119 exchanges over 47 s do NOT prove (one frame short)")
    m.clock += 1000
    m.wrapper()
    ck(rec_read(m)["state"] == ST_CLAIMED,
       "F6 the 120th exchange is still unproven at its own tick (the counter is the COMPLETED count)")
    m.clock += 1000
    m.wrapper()
    ck(rec_read(m)["state"] == ST_PROVEN,
       "F6 the next tick, which sees 120 completed exchanges past 30 s, proves it")

    # (g) a clean release proves immediately (AWAY=0 Fn2)
    m = machine(bin_bytes, CFG_AWAY0)
    start(m)
    T.write_key(m, 0x80)
    m.wrapper()
    r = rec_read(m)
    ck(r["state"] == ST_PROVEN and r["fail"] == 0,
       "F6 a clean Fn2 release proves the flight immediately", "state=%d" % r["state"])

    # (h) after a proof, the next boot is clean and does not print a failure count
    reboot(m, bin_bytes)
    ck(rec_read(m)["fail"] == 1 and NOTICE not in m.files,
       "F6 after a proven flight the next boot simply flies again (fail=1 from its own claim)")
    ck("fuse_fail" not in m.logtext(), "F6 ... and its log has no fuse_fail token")
    ck("fuse_kept1" in m.logtext(), "F6 ... but it does prove the record survived (fuse_kept1)")


# =========================================================================== F7 recovery
def group_recovery(bin_bytes):
    print("\nF7 RECOVERY (a:\\NOVAFUSE.OK one-shot, or Fn2+SET at power-on)")
    def fused_machine():
        m = machine(bin_bytes)
        plant(m, 3, state=ST_FUSED, seq=9, total=3)
        return m

    # token
    m = fused_machine()
    m.files[TOKEN] = bytearray(b"recover")
    start(m)
    ck(NOTICE not in m.files, "F7 a fused boot with the token does not write a notice")
    ck(len(m.audit) > 0, "F7 ... it installs normally (store audit non-empty)", len(m.audit))
    ck(len(m.acre) == 1, "F7 ... and creates its one task again", len(m.acre))
    ck(bytes(m.files[TOKEN]) == b"", "F7 the token is consumed (truncated to 0 B)")
    r = rec_read(m)
    ck(r["fail"] == 1 and r["state"] == ST_CLAIMED, "F7 the counter is cleared and this boot claims 1",
       "fail=%d" % r["fail"])
    ck("fuse=recovered" in m.logtext(), "F7 the log says fuse=recovered")
    # next boot: no token, not fused
    before_io = io_sum(m)
    reboot(m, bin_bytes)
    ck(r0(m) != V_FUSE and NOTICE not in m.files, "F7 after recovery the next boot is a normal flight")
    ck(rec_read(m)["fail"] == 2, "F7 ... and it counts from the recovered state (fail=2)")

    # empty token is not a token
    m = fused_machine()
    m.files[TOKEN] = bytearray(b"")
    start(m)
    ck(NOTICE in m.files and len(m.audit) == 0, "F7 an EMPTY token does not recover (it is not a token)")

    # key chord
    for word, want, label in ((0x1080, True, "Fn2+SET (0x1080)"),
                              (0x1000, False, "SET alone"),
                              (0x0080, False, "Fn2 alone"),
                              (0x1010, False, "SET+DOWN"),
                              (0x0000, False, "no key")):
        m = fused_machine()
        T.write_key(m, word)
        start(m)
        rec = NOTICE not in m.files and len(m.audit) > 0
        ck(rec == want, "F7 the chord %s %s recovery" % (label, "does" if want else "does NOT"),
           "audit=%d" % len(m.audit))
        if want:
            ck("fuse=recovered" in m.logtext(), "F7 the chord's recovery is logged")

    # a token on a NON-fused boot costs nothing (it is not even opened: no card read on a normal
    # boot), so it survives until the first fuse needs it.  That is a documented one-shot bypass,
    # and the recovery boot consumes it so it cannot defuse the NEXT fuse.
    m = machine(bin_bytes)
    m.files[TOKEN] = bytearray(b"stale")
    before_io = io_sum(m)
    start(m)
    ck(bytes(m.files[TOKEN]) == b"stale", "F7 a token on a non-fused boot is not touched at all")
    ck(io_delta(io_sum(m), before_io).get(TOKEN) is None,
       "F7 ... not even opened: a normal boot performs zero fuse card I/O")
    plant(m, 3, state=ST_FUSED, seq=9, total=3)
    m.audit = []
    reboot(m, bin_bytes)
    ck(len(m.audit) > 0 and bytes(m.files[TOKEN]) == b"",
       "F7 ... the first fuse is cleared by it, and the token is consumed")
    plant(m, 3, state=ST_FUSED, seq=12, total=5)
    m.audit = []
    reboot(m, bin_bytes)
    ck(len(m.audit) == 0 and NOTICE in m.files,
       "F7 a second fuse is NOT defused by the consumed token")


# =========================================================================== F8 torn/damaged
def group_torn(bin_bytes):
    print("\nF8 TORN AND DAMAGED RECORDS")
    # a torn record during a loop: the count is kept, the record is repaired
    m = machine(bin_bytes)
    start(m)                                   # fail=1
    plant(m, 1, total=1)                       # simulate the record after boot 1
    reboot(m, bin_bytes)                       # fail=2
    ck(rec_read(m)["fail"] == 2, "F8 boot 2 charged fail=2")
    # tear it: the first 12 bytes only (a reset in the middle of the write)
    m.uc.mem_write(FUSE_RAM, rec_pack(2)[:12])
    reboot(m, bin_bytes)
    ck(rec_read(m)["fail"] == 1 and rec_valid(m),
       "F8 a torn record reads as count 0, so the loop restarts at 1 -- and the claim repaired it",
       rec_read(m)["fail"])
    # a bad-CRC record with fail=3 must NOT fuse (requirement: damage is not evidence)
    m.uc.mem_write(FUSE_RAM, rec_pack(3)[:28] + b"\x00\x00\x00\x00")
    m.audit = []
    reboot(m, bin_bytes)
    ck(len(m.audit) > 0 and NOTICE not in m.files,
       "F8 a bad-CRC fail=3 record does NOT fuse -- the boot installs", len(m.audit))
    # a zeroed record (the loader/firmware cleared the tail): no fuse, fresh count
    m.uc.mem_write(FUSE_RAM, b"\0" * 32)
    reboot(m, bin_bytes)
    ck(rec_read(m)["fail"] == 1, "F8 a zeroed record starts a fresh count", rec_read(m)["fail"])
    # the canaries are what tell the bench WHICH clear happened
    ck(rec_read(m)["crc_ok"], "F8 the repaired record's crc is valid")


# =========================================================================== F9 rollback
def group_rollback(bin_bytes):
    print("\nF9 ROLLBACK: an install() refusal is not an unproven boot")
    # a foreign funnel word makes install() refuse every time
    m = machine(bin_bytes)
    m.uc.mem_write(0x0480A442, struct.pack("<I", 0xDEADBEEF))
    m.uc.mem_write(0x0480A43A, struct.pack("<H", 0xE8BD))   # keep the neighbour check happy
    m.uc.mem_write(0x0480A544, struct.pack("<I", 0x07DF5BFC))
    for i in range(4):
        m.clock = 0
        m.error = None
        m.acre = []
        m.audit = []
        m.start_audit()
        m.entry()
        ck(r0(m) == 0 and m.acre == [], "F9 refusal boot %d installs nothing" % (i + 1))
        ck(not rec_valid(m), "F9 refusal boot %d rolled the claim back (record invalid again)" % (i + 1))
    # a valid record with fail=2 survives a refusing install unchanged
    m = machine(bin_bytes)
    plant(m, 2, total=2, seq=4)
    before = rec_read(m)
    m.uc.mem_write(0x0480A442, struct.pack("<I", 0xDEADBEEF))
    m.audit = []
    m.entry()
    after = rec_read(m)
    ck(after == before, "F9 a refusing install restores the exact pre-claim record (fail stays 2)",
       "fail %d->%d" % (before["fail"], after["fail"]))
    # probe-only and SAFE refusals never claim
    for label, cfg, files in (("HOOK=0 probe-only", b"AWAY=0\nHOOK=0\n", None),
                              ("SAFE refusal", b"AWAY=0\nHOOK=1\nSAFE=1\n", {b"a:\\GX9SAFE.TXT": b"x"}),
                              ("UNINSTALL card", b"AWAY=0\nHOOK=1\nUNINSTALL=1\n", None)):
        m = machine(bin_bytes, cfg, files)
        start(m)
        ck(not rec_valid(m), "F9 %s leaves no claim in the record" % label, r0(m))


# =========================================================================== F10 DRAM experiment
def group_dram(bin_bytes):
    print("\nF10 THE DRAM EXPERIMENT (window canary vs tail canary, tail record)")
    # normal loader: file bytes only -> both canaries survive, the record survives
    m = machine(bin_bytes)
    start(m)
    r1 = rec_read(m)
    reboot(m, bin_bytes)
    r2 = rec_read(m)
    ck(r2["crc_ok"] and r2["seq"] == r1["seq"] + 1,
       "F10 the record survived a loader reload (seq advanced from its own claim)", "%d" % r2["seq"])
    ck("fuse_kept1" in m.logtext(), "F10 the log says fuse_kept1 (the record was found)")
    ck(r2["flags"] == 3, "F10 both canaries were present at that boot (flags=3)", r2["flags"])
    # a loader that zero-fills its whole 1 MiB buffer: canary A dies, canary B and the record live
    m = machine(bin_bytes)
    start(m)
    ck(bytes(m.uc.mem_read(FUSE_CAN_WIN, 4)) == struct.pack("<I", FUSE_CAN_MAGIC),
       "F10 canary A was written inside the loader window")
    ck(bytes(m.uc.mem_read(FUSE_CAN_TAIL, 4)) == struct.pack("<I", FUSE_CAN_MAGIC),
       "F10 canary B was written outside it")
    reboot(m, bin_bytes, zero_fill=True)
    r = rec_read(m)
    ck(r["crc_ok"] and r["fail"] == 2,
       "F10 the record still counted (fail=2) through a zero-filling loader",
       "fail=%d" % r["fail"])
    ck(r["flags"] & 1 == 0, "F10 the record says canary A was cleared (flags bit0 = 0)", r["flags"])
    ck(r["flags"] & 2 == 2, "F10 ... and canary B survived (flags bit1 = 1)", r["flags"])
    ck("fuse_kept1" in m.logtext(), "F10 ... and the tail record was still found (fuse_kept1)")


# =========================================================================== F11 the fused card survives
def group_after_fuse(bin_bytes):
    print("\nF11 THE CARD'S OTHER FILES ARE NEVER TOUCHED BY A FUSED BOOT")
    m = machine(bin_bytes)
    for _ in range(3):
        reboot(m, bin_bytes)
    m.files[b"a:\\NOVAUI.CFG"] = bytearray(b"AWAY=0\nHOOK=1\n")
    m.files[b"a:\\GX9SAFE.TXT"] = bytearray(b"keep me")
    before = {p: bytes(d) for p, d in m.files.items()}
    before_io = io_sum(m)
    m.audit = []
    reboot(m, bin_bytes)
    after = {p: bytes(d) for p, d in m.files.items()}
    changed = {p for p in after if p in before and after[p] != before[p]}
    ck(changed == set(), "F11 no pre-existing card file changed", str(sorted(changed)))
    added = set(after) - set(before)
    ck(added <= {NOTICE}, "F11 the only added file is the notice", str(sorted(added)))
    delta = io_delta(io_sum(m), before_io)
    ck(all(p in (NOTICE, TOKEN) for p in delta), "F11 no other card path was touched", str(sorted(delta)))
    ck(m.files[b"a:\\GX9SAFE.TXT"] == b"keep me", "F11 an unrelated user file is intact")


# =========================================================================== F12 log tokens
def group_log_tokens(bin_bytes):
    print("\nF12 LOG TOKENS (only on events; a first boot prints navv46's line)")
    m = machine(bin_bytes)
    start(m)
    line = m.logtext().split("\n")[0]
    ck("fuse_kept" not in line and "fuse_fail" not in line and "fuse_try" not in line
       and "fuse=recovered" not in line and "fuse=ok" not in line,
       "F12 the first boot's install line has NO fuse token (the AWAY=0 equivalence depends on it)",
       line[:120])
    reboot(m, bin_bytes)
    line = m.logtext().split("\n")[0]
    ck("fuse_kept1" in line, "F12 the second boot's line says fuse_kept1", line[:140])
    # the exact token set on a loop boot
    for _ in range(2):
        reboot(m, bin_bytes)
    line = m.logtext().split("\n")[0]
    toks = [w for w in line.split() if w.startswith("fuse")]
    ck(toks == ["fuse_kept2", "fuse_fail2", "fuse_try3"],
       "F12 a loop boot prints exactly kept/fail/try", toks)
    # the retired FUSE= key keeps its own token and is not confused with the new fields
    m = machine(bin_bytes, b"AWAY=0\nHOOK=1\nFUSE=1\n")
    start(m)
    ck("fuse=retired" in m.logtext(), "F12 the retired CFG FUSE= still prints fuse=retired")
    ck("fuse_kept" not in m.logtext(), "F12 ... and it does not pretend to be the new mechanism")


# =========================================================================== F13 disassembly
def group_asm(bin_bytes):
    print("\nF13 THE RAM-ONLY FUNCTIONS CALL NO CARD ENTRY (source + linked image)")
    src = (HERE / "fuse.c").read_text(encoding="utf-8")
    # split source into functions by their signature lines
    def body(name):
        i = src.index("void %s(" % name) if ("void %s(" % name) in src else src.index("u32 %s(" % name)
        j = src.index("\n}\n", i)
        return src[i:j]
    for fn in ("fuse_boot", "fuse_claim", "fuse_proven", "fuse_tick", "fuse_abort"):
        b = body(fn)
        bad = [t for t in ("p_file_read", "p_file_write", "p_file_remove", "p_fopen", "fs_open",
                           "fs_read", "fs_write", "fs_close") if t in b]
        ck(not bad, "F13 %s's source contains no card call" % fn, str(bad))
    # the only card calls in the whole file are in the two fused-state functions
    readers = [t for t in ("p_file_read", "p_file_write") if t in src]
    ck(readers, "F13 the fuse module does use the card at all (recovery/notice)", str(readers))

    disasm = (HERE / "out" / "navanav.disasm.txt").read_text(encoding="utf-8", errors="replace")
    syms = H.load_syms(str(HERE / "out" / "navanav.nm.txt"))
    lines = disasm.splitlines()
    # map function -> its instruction lines
    cur, spans = None, {}
    for ln in lines:
        if " <" in ln and ln.rstrip().endswith(">:"):
            cur = ln.split("<", 1)[1].rstrip(">:").strip()
            spans[cur] = []
        elif cur:
            spans[cur].append(ln)
    CARD_CALLS = ("p_file_read", "p_file_write", "p_file_remove", "p_fopen", "fs_open",
                  "fs_read", "fs_write", "fs_close", "fs_remove")
    checked = 0
    for fn in ("fuse_boot", "fuse_claim", "fuse_proven", "fuse_tick", "fuse_abort", "fuse_crc32"):
        ls = spans.get(fn)
        ck(ls is not None, "F13 the disassembly has a body for %s" % fn)
        if not ls:
            continue
        txt = "\n".join(ls)
        hits = [t for t in CARD_CALLS if t in txt]
        ck(not hits, "F13 %s's machine code calls no card function" % fn, str(hits))
        checked += 1
    ck(checked >= 5, "F13 at least five RAM-only functions were checked in the linked image", checked)
    # fuse_recover/fuse_notice ARE allowed to call the card; that is the proof the check can fail
    cov = "\n".join(spans.get("fuse_recover", []))
    ck("p_file_read" in cov, "F13 fuse_recover's machine code DOES call p_file_read (the check discriminates)",
       [t for t in CARD_CALLS if t in cov])
    notice = "\n".join(spans.get("fuse_notice", []))
    ck("p_file_write" in notice, "F13 fuse_notice's machine code DOES call p_file_write")


# =========================================================================== F14 edges
def group_extra(bin_bytes, parent_bytes):
    print("\nF14 EDGE CASES: an unwritable card, an unreadable token, an empty card, the audit window")
    # (a) the notice write fails (write-protected / full card): the fused boot must still be safe
    m = machine(bin_bytes)
    plant(m, 3, state=ST_FUSED, seq=9, total=3)
    m.fail_open_writes = True
    m.fail_open_paths = {NOTICE}
    m.start_audit()
    m.audit = []
    m.acre = []
    m.dly = dly_hook(m)
    m.entry()
    ck(r0(m) == V_FUSE, "F14 a fused boot on a card whose notice cannot be written still returns V_FUSE",
       r0(m))
    ck(len(m.audit) == 0 and len(m.acre) == 0, "F14 ... with zero stores and zero tasks")
    ck(m.uc.reg_read(UC_ARM_REG_R0) == V_FUSE and m.error is None,
       "F14 ... and it did not fault", m.error)

    # (b) the token read errors (an I/O fault, not "absent"): still fused, still safe
    m = machine(bin_bytes)
    plant(m, 3, state=ST_FUSED, seq=9, total=3)
    m.read_error_paths = {TOKEN}
    m.start_audit()
    m.audit = []
    m.acre = []
    m.entry()
    ck(r0(m) == V_FUSE and len(m.audit) == 0, "F14 a read error on the token keeps the fuse (never a false clear)")

    # (c) an empty card: no CFG file at all
    m = H.Machine(bin_bytes, None)          # None = do not plant a CFG
    T.write_key(m, 0)
    plant(m, 3, state=ST_FUSED, seq=9, total=3)
    m.start_audit()
    m.audit = []
    m.acre = []
    m.entry()
    ck(r0(m) == V_FUSE and len(m.audit) == 0 and len(m.acre) == 0,
       "F14 a fused boot on a card with NO config file is still a stock boot")
    ck(len([p for p in m.files if p.endswith(b".LOG")]) == 0, "F14 ... and writes no log")

    # (d) the count is the authority, even if the state word disagrees
    m = machine(bin_bytes)
    plant(m, 3, state=ST_PROVEN, seq=2, total=2)
    start(m)
    ck(NOTICE in m.files and len(m.audit) == 0,
       "F14 fail=3 with state=PROVEN still fuses (the COUNT is the decision, not the label)")
    m = machine(bin_bytes)
    plant(m, 2, state=ST_PROVEN, seq=2, total=2)
    start(m)
    ck(NOTICE not in m.files and len(m.audit) > 0, "F14 fail=2 with state=PROVEN flies")

    # (e) the notice is byte-stable and ends with one newline
    m = machine(bin_bytes)
    plant(m, 3, state=ST_FUSED, seq=9, total=3)
    start(m)
    first = bytes(m.files[NOTICE])
    reboot(m, bin_bytes)
    ck(bytes(m.files[NOTICE]) == first, "F14 the notice is byte-stable across fused boots")
    ck(first.startswith(b"NOVA-GX9 FUSE n=3/3:"), "F14 the notice starts with the count", first[:30])
    ck(first.endswith(b"\n") and first.count(b"\n") == 2, "F14 the notice is two lines ending in \\n")
    ck(b"3/3" in first and b"NOVAFUSE.OK" in first, "F14 the notice carries count and recovery")

    # (f) the record/canary writes are outside EVERY audit range, which is why the equivalence
    #     store audit can stay identical
    ranges = ((0x00000000, 0x00100000), (0x03E00000, 0x06220000), (0x07D00000, 0x08000000),
              (0x09A00000, 0x0A200000), (0x10000000, 0x10001000))
    def audited(a):
        return any(lo <= a < hi for lo, hi in ranges)
    ck(not audited(FUSE_RAM) and not audited(FUSE_RAM + 31),
       "F14 the whole record lies outside the harness's store-audit ranges")
    ck(not audited(FUSE_CAN_WIN) and not audited(FUSE_CAN_TAIL),
       "F14 both canaries lie outside them too")
    m = machine(bin_bytes)
    m.start_audit()
    m.audit = []
    m.entry()
    hit = [w for w in (m.audit or []) if FUSE_RAM <= w[0] < FUSE_RAM + 32]
    ck(hit == [], "F14 a normal boot's audit has no entry at the record", hit[:3])
    ck(len(m.audit) > 100000, "F14 ... despite a very large audited flight", len(m.audit))

    # (g) the flight itself is still navv46's: same framebuffer on the same card
    a = machine(bin_bytes)
    b = machine(parent_bytes)
    start(a, audit=False)
    start(b, audit=False)
    ck(a.rd(H.H.FB_A, 0x384000) == b.rd(H.H.FB_A, 0x384000),
       "F14 navv49 and navv46 compose the SAME first frame on the same card")
    import re as _re
    mask = lambda t: _re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", t)
    ck(mask(a.logtext()) == mask(b.logtext()),
       "F14 ... and write the same install line (only the per-image gxld= size differs)")
    ck(a.site_words() == b.site_words(), "F14 ... and patch the same site words")

    # (h) a zeroed record after a fuse: the camera installs again (damage is not evidence)
    m = machine(bin_bytes)
    plant(m, 3, state=ST_FUSED, seq=9, total=3)
    start(m)
    m.uc.mem_write(FUSE_RAM, b"\0" * 32)
    m.audit = []
    reboot(m, bin_bytes)
    ck(len(m.audit) > 0, "F14 a wiped record (the DRAM was really cleared) lets the card fly again")
    ck(rec_read(m)["fail"] == 1, "F14 ... starting a fresh count at 1")


# =========================================================================== F15 source audit
def group_source():
    print("\nF15 THE SINGLE-VARIABLE AUDIT: what changed against navv46")
    p46 = HERE.parent / "navv46"
    ignore = {"out", "__pycache__", "cardconf"}
    mine = {p.relative_to(HERE).as_posix() for p in HERE.rglob("*")
            if p.is_file() and not any(part in ignore for part in p.parts)
            and not p.name.startswith("_smoke")}
    theirs = {p.relative_to(p46).as_posix() for p in p46.rglob("*")
              if p.is_file() and not any(part in ignore for part in p.parts)}
    same = {p for p in mine & theirs if (HERE / p).read_bytes() == (p46 / p).read_bytes()}
    changed = sorted((mine & theirs) - same)
    new = sorted(mine - theirs)
    gone = sorted(theirs - mine)
    ck(changed == ["README.md", "navanav.c", "navanav.ld"],
       "F15 the only EDITED files are README.md, navanav.c and navanav.ld", str(changed))
    ck(new == ["build49.sh", "check49.sh", "fuse.c", "fuse.h", "fusemap.py", "test_navv49_fuse.py"],
       "F15 the only NEW files are the two scripts, the fuse module, the map tool and its suite",
       str(new))
    ck(gone == [], "F15 nothing was deleted from the navv46 tree", str(gone))
    ck(len(same) > 60, "F15 every other file in the tree is byte-identical to navv46", "%d files" % len(same))
    ck((HERE / "navanav.c").read_bytes() != (p46 / "navanav.c").read_bytes(),
       "F15 navanav.c really carries the integration")
    src = (HERE / "navanav.c").read_text(encoding="utf-8")
    for call in ("fuse_boot(&g_fuse)", "fuse_recover(&g_fuse)", "fuse_claim(&g_fuse, st.t0)",
                 "fuse_abort(&g_fuse)", "fuse_tick(st.armed, st.frames, st.last_hook)",
                 "fuse_proven()", "fuse_notice(&g_fuse)"):
        ck(call in src, "F15 navanav.c integrates %s" % call)
    ck(src.count("fuse_") >= 12, "F15 the integration is the documented handful of call sites",
       src.count("fuse_"))
    ld = (HERE / "navanav.ld").read_text(encoding="utf-8")
    ck("ASSERT(_end <= 0x00B2E000" in ld, "F15 the linker script keeps .bss below the record")
    ck("ASSERT(_end <= 0x00B10000" in ld, "F15 the linker script keeps .bss below canary A")
    plat = (HERE / "plat_gx9.c").read_bytes()
    ck(plat == (p46 / "plat_gx9.c").read_bytes(), "F15 plat_gx9.c is untouched (no new I/O helper)")
    ck((HERE / "loader_gx9.S").exists() is False or
       (HERE / "loader_gx9.S").read_bytes() == (p46 / "loader_gx9.S").read_bytes(),
       "F15 the loader stub sources are untouched")


# =========================================================================== main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv49.sealed.bin"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV46.BIN"))
    a = ap.parse_args()
    bin_bytes = Path(a.bin).read_bytes()
    parent_bytes = Path(a.parent).read_bytes()

    group_build(bin_bytes, parent_bytes)
    group_record(bin_bytes)
    group_gate(bin_bytes)
    group_loop(bin_bytes, parent_bytes)
    group_fused_matrix(bin_bytes)
    group_proof(bin_bytes)
    group_recovery(bin_bytes)
    group_torn(bin_bytes)
    group_rollback(bin_bytes)
    group_dram(bin_bytes)
    group_after_fuse(bin_bytes)
    group_log_tokens(bin_bytes)
    group_asm(bin_bytes)
    group_extra(bin_bytes, parent_bytes)
    group_source()

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    for w in FAILS:
        print("  FAILED:", w)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: the fuse is a 32 B RAM handshake outside every load window; three "
          "unproven boots make the fourth install NOTHING (empty store audit, no task, no hook, "
          "not one framebuffer byte), a proved flight clears it, damage reads as count 0, and the "
          "only card write the fused state ever does is its notice." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
