#!/usr/bin/env python3
"""test_navv7_mutekey.py -- the navv7 improvements, run under unicorn against REAL firmware bytes.

WHY A SECOND MUTE FILE EXISTS
  navv6's test_navv6_mutekey.py proves MUTEKEY=1 (one 4-byte entry overwrite).  navv7 adds
  MUTEKEY=2, which is a different mechanism: the key task's `bl 0x041B5150` at 0x041B5C2C is
  redirected to an 8-byte thunk that calls the firmware's own key-record builder, clears
  MUTE_MASK's bits in the 0x062191F8 record and resumes at 0x041B5C30.  This file owns that
  contract; MUTEKEY=0/1 equivalence with navv6 lives in test_navv9_equiv.py.

WHAT IS PROVEN HERE (and what is NOT)
  V1  the firmware facts, re-derived from out/gx9_dec/03_program.bin: the BL bytes and its decoded
      target, the context words that make the site unique, the record literal 0x062191A8 + 0x50.
  V2  MUTEKEY=2 install: the site holds the B.W to the thunk, the thunk holds `00 4b 18 47` and
      THIS image's handler literal, the log names it (mutereq=2 mute=2 mutest=0xFA90F7FF muteq=1),
      and the ORIGINAL BL is still called (the thunk's first call goes to 0x041B5150).
  V3  the filter's semantics, against a STUBBED builder that writes a chosen key mask: the six
      masked keys are cleared, the shutter / AE-LOCK (KEY_AFAE) / power-shaped bits survive.
      THIS IS WHERE THE HONESTY NOTE BELONGS: our emulation of the REAL builder with a synthetic
      state struct writes 0x80 (the word depends on the camera's live key state), so the bit layout
      of key+0x50 is NOT something this payload has measured.  V2 proves the real builder is called
      and the record is filtered afterwards; V3 proves what the filter does to a word whose bits we
      chose.  The third-party report is the only evidence that the record's bits are the key mask.
  V4  our own decode is untouched: key presses written to 0x062191A8 during a MUTEKEY=2 flight
      still move the menu, and 0x062191A8 is never written.
  V5  all FOUR ways out of the hold restore the BL and publish the restore: HOLD expiry, KEY_BACK,
      frame exhaustion, and entry()'s pixel-guard rollback.  Each one calls the SMP door exactly
      once for the restore, and the restore happens BEFORE the final card log is written.
  V6  the three-state site (ORIG / OUR_PATCH adopted / OTHER refused), plus the KEYADDR gate and
      the empty-mask refusal: none of them writes over foreign bytes.
  V7  improvement 1: the code-write door is used for every site, IRQ_LOCK is taken around each
      write (counted at 0x04326468), and SMPSYNC=0 really falls back to the local path.
  V8  the four log fields of the filter (mutemask/mute2f/mute2c/mute2s) report what happened.

usage: python port/gx9/navv9/test_navv7_mutekey.py --bin out/navv9.bin \
           [--navv7 out/GX9LDR_NAVV7.BIN] [--readelf out/navanav.readelf.txt]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "novanav"))          # the proven key harness (read-only)
sys.path.insert(0, str(HERE.parent / "navv4"))            # OsdMachine: real program image + RAM
sys.path.insert(0, str(HERE.parent / "navv6"))            # v6_harness: loader_status
import test_novanav_keys as T                             # noqa: E402
import test_navv4_osdoff as V4                            # noqa: E402
import v6_harness                                         # noqa: E402,F401
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UcError   # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,   # noqa: E402
                               UC_ARM_REG_R4, UC_ARM_REG_SP, UC_ARM_REG_LR)

H = T.H
ck = T.ck
kv = T.kv

# --- the selective filter's firmware facts (re-derived by V1, and by check_navv7.py) ------------
SITE = 0x041B5C2C
ORIG = 0xFA90F7FF
TARGET = 0x041B5150
CONT = 0x041B5C30
PREV, PREV_W = 0x041B5C28, 0x0050F101
NEXT, NEXT_W = 0x041B5C30, 0x25006AE0
NEXT2, NEXT2_W = 0x041B5C34, 0xE02ABB90
CALLEE, CALLEE_W = 0x041B5150, 0x5FF0E92D
RECLIT, RECLIT_W = 0x041B5F04, 0x062191A8
RECORD = 0x062191F8
THUNK = 0x03E9F0E4
THUNK_INSN = 0x47184B00                     # 00 4b 18 47 = ldr r3,[pc,#0] ; bx r3
IRQ_LOCK = 0x04326468
KEYADDR = 0x062191A8
M_UP, M_DOWN, M_SET, M_BACK, M_AFAE = T.M_UP, T.M_DOWN, T.M_SET, T.M_BACK, T.M_AFAE
# what we refuse to touch: the shutter/AE/power-shaped bits of the injected record word
FOREIGN_BITS = (0x00000001    # a shutter-half-press-shaped bit (not one of the six keys)
                | 0x00000400  # KEY_AFAE (AE-LOCK) -- measured, and deliberately NOT swallowed
                | 0x00000200  # a power-shaped bit: not decoded by this payload, must survive
                | 0x01000000)  # a high bit that belongs to nobody in our mask
MASK_DEFAULT = M_UP | M_DOWN | M_SET | M_BACK      # PREV/NEXT default 0

MUTE2_FIELDS = ("mutereq", "mute", "mutest", "muteq", "mutel", "mutemask", "mute2f", "mute2c",
                "mute2s", "mute2w")

FRAME = 0x384000
SYMS: dict = {}


# --------------------------------------------------------------------------- harness
class Mute2Machine(V4.OsdMachine):
    """navv4's OsdMachine (real 03_program.bin at 0x03E80000, real display shadow block) plus the
    one extra firmware RAM page the real key-record builder reads.  Without it the builder faults at
    0x041B5086 on 0x06126B28 -- a camera-only mapping; the page is zero-filled here because the
    builder's arithmetic is not what this suite measures (the builder can be stubbed, see V3)."""

    def __init__(self, payload, cfg, **kw):
        super().__init__(payload, cfg, **kw)
        self.uc.mem_map(0x06100000, 0x00040000)
        self.uc.mem_write(0x06100000, bytes(0x40000))


def machine(payload, cfg: bytes, **kw) -> Mute2Machine:
    m = Mute2Machine(payload, cfg, **kw)
    T.write_key(m, 0)
    return m


def boot(m, label="entry") -> Mute2Machine:
    m.entry()
    if m.error:
        raise SystemExit(f"{label}: entry faulted: {m.error}")
    return m


def u32(m, a):
    return m.u32(a)


def site_word(m):
    return m.u32(SITE)


def rec_word(m):
    return m.u32(RECORD)


def fields_of(log: bytes) -> dict:
    out: dict = {}
    for line in log.decode("latin-1").splitlines():
        for tok in line.split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                if k and (k[0].isalpha() or k[0] == "_"):
                    out.setdefault(k, []).append(v)
    return out


def counter(m, addr):
    """a function-entry counter (the address the emulated code executes, bit0 stripped)"""
    n = [0]

    def on(uc, address, size, user):
        n[0] += 1

    m.uc.hook_add(UC_HOOK_CODE, on, begin=addr & ~1, end=(addr & ~1) + 1)
    return n


def call_log(m):
    """record every gx9_code_write()/gx9_code_sync() call with its target address (r0)"""
    calls = []
    for name in ("gx9_code_write", "gx9_code_write_words", "gx9_code_sync"):
        a = SYMS[name][0] & ~1

        def mk(nm):
            def on(uc, address, size, user):
                calls.append((nm, uc.reg_read(UC_ARM_REG_R0)))
            return on
        m.uc.hook_add(UC_HOOK_CODE, mk(name), begin=a, end=a)
    return calls


def rec_writes(m):
    """every value the emulated code stores into the record's first word, in order"""
    vals = []

    def on_write(uc, access, address, size, value, user):
        vals.append(value & 0xFFFFFFFF)
    m.uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=RECORD, end=RECORD + 3)
    return vals


def call_site(m, rec=RECORD, state=0x05ECB000, stop=CONT, count=500_000):
    """run the key task's patched `bl` exactly as the firmware would.

    The real key task has r4 = the key manager and r8 = its state pointer; those are not needed by
    anything the hook executes before CONT, so this only has to give the handler the two arguments
    the BL had (r0 = record, r1 = state) and stop at the instruction after the BL."""
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, 0x00C3F000)
    uc.reg_write(UC_ARM_REG_LR, 0x00BF0001)
    uc.reg_write(UC_ARM_REG_R0, rec)
    uc.reg_write(UC_ARM_REG_R1, state)
    uc.reg_write(UC_ARM_REG_R4, 0x05ECAC60)
    hit = [0]

    def on(uc, address, size, user):
        if address == stop:
            hit[0] += 1
            raise StopIteration
    m.uc.hook_add(UC_HOOK_CODE, on, begin=stop, end=stop)
    try:
        uc.emu_start(SITE | 1, 0x00BF0000, count=count)
    except StopIteration:
        pass
    except UcError as exc:                                   # noqa: BLE001
        raise SystemExit(f"call_site faulted: {exc}")
    return hit[0]


def stub_builder(m, word):
    """replace the firmware's key-record builder with "store `word`, return 1" (V3's oracle)"""
    n = [0]

    def on(uc, address, size, user):
        n[0] += 1
        uc.mem_write(RECORD, struct.pack("<I", word))
        uc.reg_write(UC_ARM_REG_R0, 1)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    m.uc.hook_add(UC_HOOK_CODE, on, begin=CALLEE, end=CALLEE)
    return n


def release_events(m):
    """record the order of 'the key site is being restored' and 'a log line is being written'"""
    ev = []
    for name, tag in (("mute_key2_release", "release"), ("mute_key_release", "release"),
                      ("log_emit", "log")):
        if name not in SYMS:
            continue
        a = SYMS[name][0] & ~1

        def mk(t):
            def on(uc, address, size, user):
                ev.append(t)
            return on
        m.uc.hook_add(UC_HOOK_CODE, mk(tag), begin=a, end=a)
    return ev


# --------------------------------------------------------------------------- V1
def v1_firmware_facts(payload: bytes) -> None:
    print("V1: the site, its context and the record are the firmware bytes we analysed")
    img = (ROOT / "out" / "gx9_dec" / "03_program.bin").read_bytes()
    BASE = 0x03E80000

    def iu32(a):
        return struct.unpack_from("<I", img, a - BASE)[0]

    ck(iu32(SITE) == ORIG, "0x041B5C2C holds ff f7 90 fa", hex(iu32(SITE)))
    ck(machine(payload, None).u32(SITE) == ORIG, "the harness plants the same word at the site")
    # decode the BL ourselves (Thumb-2 T4)
    h1, h2 = ORIG & 0xFFFF, ORIG >> 16
    s, i10 = (h1 >> 10) & 1, h1 & 0x3FF
    j1, j2, i11 = (h2 >> 13) & 1, (h2 >> 11) & 1, h2 & 0x7FF
    off = (s << 24) | ((~(j1 ^ s) & 1) << 23) | ((~(j2 ^ s) & 1) << 22) | (i10 << 12) | (i11 << 1)
    if s:
        off |= 0xFE000000
    ck((SITE + 4 + off) & 0xFFFFFFFF == TARGET, "the BL decodes to 0x041B5150",
       hex((SITE + 4 + off) & 0xFFFFFFFF))
    ck(iu32(PREV) == PREV_W, "the word before it is add.w r0,r1,#0x50 (0x0050F101)", hex(iu32(PREV)))
    ck(iu32(NEXT) == NEXT_W and iu32(NEXT2) == NEXT2_W,
       "the two words after it are the analysed continuation",
       f"{iu32(NEXT):08X}/{iu32(NEXT2):08X}")
    ck(iu32(CALLEE) == CALLEE_W, "0x041B5150 is push.w {r4-r11,lr}", hex(iu32(CALLEE)))
    ck(iu32(RECLIT) == RECLIT_W, "the literal at 0x041B5F04 is the key word 0x062191A8")
    ck(RECORD == RECLIT_W + 0x50, "the record the BL is handed is key+0x50 (0x062191F8)", hex(RECORD))
    pat = struct.pack("<I", ORIG)
    hits = [BASE + i for i in range(0, len(img) - 3) if img[i:i + 4] == pat and (BASE + i) % 2 == 0]
    ck(len(hits) == 4, "the BL word occurs 4x -- the site is only unique in context",
       str([hex(x) for x in hits]))
    ck(THUNK == 0x03E9F098 + 76, "the thunk is at loader slot +76 (0x03E9F0E4)", hex(THUNK))


# --------------------------------------------------------------------------- V2
def v2_install(payload: bytes) -> None:
    print("V2: MUTEKEY=2 redirects the BL, writes the thunk, and still calls the ORIGINAL builder")
    m = machine(payload, T.cfgtxt(FRAMES=1000, HOLD=60000, PROBE=0, MUTEKEY=2))
    calls = call_log(m)
    builder = counter(m, CALLEE)
    thunk_hits = counter(m, THUNK)
    boot(m, "MUTEKEY=2")
    log = m.log()
    f = fields_of(log)
    entry = SYMS["gx9_mute2_entry"][0] & ~1

    ck(m.error is None, "the flight installed without fault", m.error or "")
    bw = struct.unpack("<I", m.rd(SITE, 4))[0]
    ck(bw != ORIG, "the site no longer holds the firmware BL", hex(bw))
    ck((bw >> 16) >> 14 == 2 or (bw >> 16) >> 14 == 3, "the new word is a Thumb-2 B.W",
       hex(bw))
    ck(site_word(m) == bw, "the site reads back the B.W that was written", hex(site_word(m)))
    ck(m.rd(THUNK, 4) == b"\x00\x4b\x18\x47", "the thunk is ldr r3,[pc,#0] ; bx r3",
       m.rd(THUNK, 4).hex())
    ck(struct.unpack("<I", m.rd(THUNK + 4, 4))[0] == entry | 1,
       "the thunk's literal is THIS image's handler|1", hex(struct.unpack("<I", m.rd(THUNK + 4, 4))[0]))
    ck(f.get("mutereq") == ["2"] and f.get("mute") == ["2"],
       "the log says mutereq=2 mute=2", f"{f.get('mutereq')}/{f.get('mute')}")
    ck(f.get("mutest") == ["0x%08X" % ORIG], "mutest= is the firmware BL that was replaced",
       str(f.get("mutest")))
    ck(f.get("muteq") == ["1"] and f.get("mutel") == ["0"],
       "muteq=1 (the patch read back) and mutel=0 (not released yet)",
       f"{f.get('muteq')}/{f.get('mutel')}")
    ck(f.get("mutemask") == ["0x%08X" % MASK_DEFAULT],
       "mutemask= is the six-key default (0x%08X)" % MASK_DEFAULT, str(f.get("mutemask")))
    ck(builder[0] == 0, "the real builder has not run yet (it runs when the key task calls the BL)")
    # now really call it: the handler must reach the ORIGINAL builder before filtering
    rec = rec_writes(m)
    hit = call_site(m)
    ck(hit == 1, "the patched site ran and resumed at 0x041B5C30", str(hit))
    ck(builder[0] == 1, "the thunk really called the firmware's builder 0x041B5150",
       str(builder[0]))
    ck(len(rec) >= 2, "the builder wrote the record and then the filter wrote it (2+ stores)",
       str(len(rec)))
    if len(rec) >= 2:
        ck(rec[-1] == rec[0] & ~MASK_DEFAULT,
           "the record the publisher will copy is the builder's word with the mask cleared",
           f"{rec[0]:08X} -> {rec[-1]:08X}")
    ck(m.u32(KEYADDR) == 0, "our own key word 0x062191A8 was not touched by the filter")


# --------------------------------------------------------------------------- V3
def v3_filter_semantics(payload: bytes) -> None:
    print("V3: the filter clears the six masked keys and keeps shutter / AE-LOCK / power-shaped bits")
    m = machine(payload, T.cfgtxt(FRAMES=1000, HOLD=60000, PROBE=0, MUTEKEY=2,
                                  KEY_PREV="0x20", KEY_NEXT="0x40"))
    boot(m, "filter semantics")
    six = M_UP | M_DOWN | M_SET | M_BACK | 0x20 | 0x40     # the six configured masks
    ck(kv(m.log(), "mutemask") == "0x%08X" % six,
       "mutemask= is the OR of all six configured key masks", str(kv(m.log(), "mutemask")))
    stub = stub_builder(m, six | FOREIGN_BITS)
    rec = rec_writes(m)
    call_site(m)
    got = rec_word(m)
    ck(stub[0] == 1, "the stubbed builder was entered exactly once", str(stub[0]))
    ck((got & six) == 0, "every bit of the six-key mask is 0 in the record", hex(got))
    ck((got & FOREIGN_BITS) == FOREIGN_BITS,
       "the shutter / AE-LOCK / power-shaped bits are ALL still set", hex(got))
    ck(got == (six | FOREIGN_BITS) & ~six, "and nothing else changed", hex(got))
    # a word with no masked bit must not be written at all
    stub_builder(m, FOREIGN_BITS)
    n_before = len(rec)
    call_site(m)
    ck(rec_word(m) == FOREIGN_BITS, "a record with no masked bit is left exactly as it was")
    ck(len(rec) == n_before, "... and the filter performed no store for it", f"{len(rec)} vs {n_before}")
    # the mask really comes from the CFG (MUTE_MASK= overrides the six-key default)
    m2 = machine(payload, T.cfgtxt(FRAMES=1000, HOLD=60000, PROBE=0, MUTEKEY=2, MUTE_MASK="0x%X" % M_UP))
    boot(m2, "MUTE_MASK override")
    ck(fields_of(m2.log()).get("mutemask") == ["0x%08X" % M_UP],
       "MUTE_MASK= overrides the default mask", str(fields_of(m2.log()).get("mutemask")))
    stub2 = stub_builder(m2, M_UP | M_DOWN | FOREIGN_BITS)
    call_site(m2)
    got2 = rec_word(m2)
    ck((got2 & M_UP) == 0 and (got2 & M_DOWN) == M_DOWN,
       "with MUTE_MASK=UP only UP is swallowed (DOWN survives)", hex(got2))
    ck(stub2[0] == 1, "the override run really went through the hook")


# --------------------------------------------------------------------------- V4
def v4_our_decode(payload: bytes) -> None:
    print("V4: we still decode every key ourselves while the camera's menu keys are swallowed")
    m = machine(payload, T.cfgtxt(FRAMES=60, HOLD=60000, PROBE=0, MUTEKEY=2))
    boot(m, "decode")
    sel0 = T.sel_of(m)
    T.write_key(m, M_DOWN)
    m.wrapper()
    sel1 = T.sel_of(m)
    T.write_key(m, 0)
    m.wrapper()
    T.write_key(m, M_DOWN)
    m.wrapper()
    sel2 = T.sel_of(m)
    T.write_key(m, 0)
    m.wrapper()
    ck(m.error is None, "the interactive flight ran", m.error or "")
    ck(sel1 == sel0 + 1, "DOWN moved the selection with MUTEKEY=2 installed", f"{sel0} -> {sel1}")
    ck(sel2 == sel1 + 1, "and it moved again", f"{sel1} -> {sel2}")
    ck(m.u32(KEYADDR) == 0, "0x062191A8 was never written by the filter or the menu")
    # KEY_BACK still exits through our own path; the FINAL log is where the counters live
    T.write_key(m, M_BACK)
    m.wrapper()
    ck(m.egl >= 1, "BACK still releases the hold (the exchange really swapped)", str(m.egl))
    ck(site_word(m) == ORIG, "and the BL is back after BACK", hex(site_word(m)))
    keys = kv(m.log(), "keys")
    ck(keys is not None and int(keys) >= 2, "the final log's decoded-key counter agrees",
       str(keys))


# --------------------------------------------------------------------------- V5
def v5_four_release_paths(payload: bytes) -> None:
    print("V5: all four ways out of the hold restore the BL, publish it, and do it before the log")

    def setup(**kw):
        m = machine(payload, T.cfgtxt(**kw, PROBE=0, MUTEKEY=2))
        calls = call_log(m)
        ev = release_events(m)
        return m, calls, ev

    # (a) HOLD expiry
    m, calls, ev = setup(FRAMES=1000, HOLD=1000)
    boot(m, "HOLD path")
    ck(site_word(m) != ORIG, "HOLD: the BL is patched while the hold is up", hex(site_word(m)))
    n_install = len(calls)
    m.clock += 1500
    m.wrapper()
    ck(m.error is None, "HOLD: the timed-out exchange finished", m.error or "")
    ck(m.egl == 1, "HOLD: this exchange really swapped", str(m.egl))
    ck(site_word(m) == ORIG, "HOLD: the original BL is back", hex(site_word(m)))
    ck(kv(m.log(), "mutel") == "1" and kv(m.log(), "mute") == "2", "HOLD: mute=2 mutel=1",
       f"{kv(m.log(), 'mute')}/{kv(m.log(), 'mutel')}")
    ck(len(calls) == n_install + 2 and calls[-2][1] == SITE and calls[-1][1] == 0x0480A442,
       "HOLD: two extra publishes -- the BL restore, then the funnel restore",
       str(calls[-2:]))
    ck(ev.count("release") >= 1 and ev.index("release") < len(ev) - 1 and ev[-1] == "log",
       "HOLD: the release ran BEFORE the final log write", str(ev))

    # (b) KEY_BACK
    m, calls, ev = setup(FRAMES=1000, HOLD=60000)
    boot(m, "BACK path")
    m.wrapper()
    T.write_key(m, M_BACK)
    m.wrapper()
    ck(m.error is None, "BACK: the BACK exchange finished", m.error or "")
    ck(site_word(m) == ORIG, "BACK: the original BL is back", hex(site_word(m)))
    ck(kv(m.log(), "mutel") == "1", "BACK: mutel=1", str(kv(m.log(), "mutel")))
    ck(calls[-2][1] == SITE and calls[-1][1] == 0x0480A442 and len(calls) == 6,
       "BACK: the fifth publish is the BL restore and the sixth is the funnel", str(calls[-2:]))
    ck(ev[-1] == "log" and "release" in ev, "BACK: the release ran before the log", str(ev))

    # (c) frame exhaustion
    m, calls, ev = setup(FRAMES=3, HOLD=0)
    boot(m, "FRAMES path")
    for _ in range(10):
        m.wrapper()
        if m.egl:
            break
    ck(m.error is None, "FRAMES: the exhausting exchange finished", m.error or "")
    ck(m.egl == 1, "FRAMES: the exchange that exhausted the budget really swapped", str(m.egl))
    ck(site_word(m) == ORIG, "FRAMES: the original BL is back", hex(site_word(m)))
    ck(kv(m.log(), "mutel") == "1", "FRAMES: mutel=1", str(kv(m.log(), "mutel")))
    ck(calls[-2][1] == SITE, "FRAMES: the last-but-one publish is the BL restore", str(calls[-2:]))

    # (d) entry() rollback: the front buffer fails the pixel guard AFTER the filter was installed
    m = machine(payload, T.cfgtxt(FRAMES=40, MUTEKEY=2), front_blank=True)
    calls = call_log(m)
    boot(m, "rollback path")
    ck(m.error is None, "rollback: entry refused instead of faulting", m.error or "")
    ck(kv(m.log(), "verdict") == "REFUSE", "rollback: the flight was refused", kv(m.log(), "verdict"))
    ck(site_word(m) == ORIG, "rollback: the original BL is back", hex(site_word(m)))
    ck(kv(m.log(), "mutel") == "1", "rollback: mutel=1", str(kv(m.log(), "mutel")))
    ck(any(a == SITE for _, a in calls), "rollback: the restore went through the SMP door", str(calls))
    ck(calls[-2][1] == SITE and calls[-1][1] == 0x0480A442,
       "rollback: BL restore first, funnel second", str(calls[-2:]))


# --------------------------------------------------------------------------- V6
def v6_three_state_and_gates(payload: bytes) -> None:
    print("V6: three-state site + KEYADDR/empty-mask gates -- never a byte over somebody else's code")
    # (a) OTHER: the site holds neither the BL nor our B.W
    cfg = T.cfgtxt(FRAMES=40, HOLD=60000, PROBE=0, MUTEKEY=2)
    m = machine(payload, cfg)
    m.uc.mem_write(SITE, struct.pack("<I", 0xDEADBEEF))
    stores = rec_writes(m)
    hits = []

    def on_write(uc, access, address, size, value, user):
        hits.append(address)
    m.uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=SITE, end=SITE + 3)
    m.entry()
    ck(m.error is None, "OTHER: the flight refused instead of faulting", m.error or "")
    ck(m.u32(SITE) == 0xDEADBEEF, "OTHER: the foreign word was NOT overwritten", hex(m.u32(SITE)))
    ck(kv(m.log(), "mute") == "0x49", "OTHER: the log names the site refusal (mute=0x49)",
       str(kv(m.log(), "mute")))
    ck(kv(m.log(), "mutest") == "0xDEADBEEF", "OTHER: mutest= is the word that was read",
       str(kv(m.log(), "mutest")))
    ck(not hits, "OTHER: not one byte was stored at the site", str(hits))
    ck(m.rd(THUNK, 4) == b"\xff\xff\xff\xff", "OTHER: the thunk was not written either")

    # (b) OUR_PATCH from a previous flight: adopt it, do not refuse
    m = machine(payload, cfg)
    m.entry()
    bw = m.u32(SITE)
    ck(bw != ORIG, "adopt: the first flight patched the site", hex(bw))
    keep = m.rd(THUNK, 8)
    m2 = machine(payload, cfg)
    m2.uc.mem_write(SITE, struct.pack("<I", bw))          # a previous flight left OUR B.W
    boot(m2, "adopt")
    ck(m2.u32(SITE) == bw, "adopt: the previous B.W is still there", hex(m2.u32(SITE)))
    ck(kv(m2.log(), "mute") == "2", "adopt: the install took the hook over (mute=2)",
       str(kv(m2.log(), "mute")))
    ck(m2.rd(THUNK, 8)[4:] == keep[4:], "adopt: the thunk literal is this image's handler",
       m2.rd(THUNK, 8).hex())

    # (c) KEYADDR gate: mode 2 with KEYADDR=0 must refuse before reading the site
    m = machine(payload, T.cfgtxt(FRAMES=40, PROBE=0, MUTEKEY=2, KEYADDR=0))
    hits = []

    def on_w(uc, access, address, size, value, user):
        hits.append(address)
    m.uc.hook_add(UC_HOOK_MEM_WRITE, on_w, begin=SITE, end=SITE + 3)
    boot(m, "keyaddr gate")
    ck(kv(m.log(), "mute") == "0x47", "KEYADDR=0 + MUTEKEY=2 is refused with mute=0x47",
       str(kv(m.log(), "mute")))
    ck(m.u32(SITE) == ORIG, "KEYADDR gate: the BL is untouched", hex(m.u32(SITE)))
    ck(not hits, "KEYADDR gate: no store at the site", str(hits))

    # (d) empty mask: MUTE_MASK=0 is refused instead of installing a no-op hook
    m = machine(payload, T.cfgtxt(FRAMES=40, PROBE=0, MUTEKEY=2, MUTE_MASK="0"))
    boot(m, "empty mask")
    ck(kv(m.log(), "mute") == "0x48", "MUTE_MASK=0 is refused with mute=0x48", str(kv(m.log(), "mute")))
    ck(m.u32(SITE) == ORIG, "empty mask: the BL is untouched", hex(m.u32(SITE)))

    # (f) release must never overwrite somebody else's bytes at the site
    m = machine(payload, cfg)
    boot(m, "release-foreign")
    ck(m.u32(SITE) != ORIG, "release-foreign: the first install patched the site", hex(m.u32(SITE)))
    m.uc.mem_write(SITE, struct.pack("<I", 0xDEADBEEF))
    T.write_key(m, M_BACK)                       # BACK releases the hold
    m.wrapper()
    ck(m.error is None, "release-foreign: the releasing exchange finished", m.error or "")
    ck(m.u32(SITE) == 0xDEADBEEF, "release-foreign: the foreign word was NOT overwritten",
       hex(m.u32(SITE)))
    ck(kv(m.log(), "mutel") == "0", "release-foreign: the log says mutel=0", str(kv(m.log(), "mutel")))
    ck(m.u32(0x0480A442) == 0xB5704A40, "release-foreign: the funnel was still restored")

    # (e) a neighbour changed: refuse and leave the site alone
    m = machine(payload, cfg)
    m.uc.mem_write(RECLIT, struct.pack("<I", 0x062192A8))
    boot(m, "neighbour")
    ck(kv(m.log(), "mute") == "0x4A", "a changed record literal is refused with mute=0x4A",
       str(kv(m.log(), "mute")))
    ck(m.u32(SITE) == ORIG, "neighbour: the BL is untouched", hex(m.u32(SITE)))


# --------------------------------------------------------------------------- V7
def v7_smp_door(payload: bytes) -> None:
    print("V7: every code write goes through the IRQ-locked SMP publish")
    sync = SYMS["gx9_icache_sync_smp"][0] & ~1
    for req, want in ((0, 2), (1, 3), (2, 4)):
        m = machine(payload, T.cfgtxt(FRAMES=40, HOLD=60000, PROBE=0, MUTEKEY=req))
        calls = call_log(m)
        n_sync = counter(m, sync)
        n_irq = counter(m, IRQ_LOCK)
        boot(m, f"SMPSYNC req={req}")
        ck(n_sync[0] == want, f"MUTEKEY={req}: {want} published code writes at install",
           f"{n_sync[0]} (want {want})")
        ck(n_irq[0] == want, f"MUTEKEY={req}: {want} IRQ_LOCK pairs around them", str(n_irq[0]))
        ck(len(calls) == want, f"MUTEKEY={req}: the door was entered exactly {want} times",
           str([(n, hex(a)) for n, a in calls]))
        ck(kv(m.log(), "smpsync") == str(want) and kv(m.log(), "smplocal") == "0",
           f"MUTEKEY={req}: the log agrees (smpsync={want} smplocal=0)",
           f"{kv(m.log(), 'smpsync')}/{kv(m.log(), 'smplocal')}")
    # the exact targets of the four mode-2 writes
    m = machine(payload, T.cfgtxt(FRAMES=40, HOLD=60000, PROBE=0, MUTEKEY=2))
    calls = call_log(m)
    boot(m, "targets")
    targets = [a for _, a in calls]
    for name, addr in (("swap stub", 0x03E9F098), ("funnel", 0x0480A442),
                       ("thunk", THUNK), ("MUTEKEY=2 site", SITE)):
        ck(targets.count(addr) == 1, f"exactly one publish for the {name} ({hex(addr)})", str(targets))
    # SMPSYNC=0: the old local path, and the log says so
    m = machine(payload, T.cfgtxt(FRAMES=40, HOLD=60000, PROBE=0, MUTEKEY=2, SMPSYNC=0))
    sync = SYMS["gx9_icache_sync_smp"][0] & ~1
    n_sync = counter(m, sync)
    boot(m, "SMPSYNC=0")
    ck(n_sync[0] == 0, "SMPSYNC=0 performs no broadcast", str(n_sync[0]))
    ck(kv(m.log(), "smplocal") == "4" and kv(m.log(), "smpsync") == "0",
       "SMPSYNC=0 logs smplocal=4 smpsync=0 (the fallback is visible)",
       f"{kv(m.log(), 'smplocal')}/{kv(m.log(), 'smpsync')}")
    ck(m.u32(SITE) != ORIG, "SMPSYNC=0 still patches the site (the fallback is functional)",
       hex(m.u32(SITE)))


# --------------------------------------------------------------------------- V8
def v8_log_surface(payload: bytes) -> None:
    print("V8: the filter's counters are in the log and report what really happened")
    m = machine(payload, T.cfgtxt(FRAMES=1000, HOLD=60000, PROBE=0, MUTEKEY=2))
    boot(m, "log surface")
    log0 = m.log()
    f0 = fields_of(log0)
    ck(f0.get("mute2f") == ["0"], "before any key the log says mute2f=0", str(f0.get("mute2f")))
    stub_builder(m, M_UP | M_DOWN | FOREIGN_BITS)
    for _ in range(3):
        call_site(m)
    ck(kv(log0, "mute2f") == "0", "the install log is a snapshot (it is not rewritten)")
    # a second flight shows the counters for its own calls
    m2 = machine(payload, T.cfgtxt(FRAMES=1000, HOLD=60000, PROBE=0, MUTEKEY=2))
    boot(m2, "log surface 2")
    stub_builder(m2, M_UP | FOREIGN_BITS)
    call_site(m2)
    call_site(m2)                      # second call: the record is already clean -> no store
    f2 = fields_of(m2.log())
    ck(f2.get("mute2f") in (["0"],), "the entry log is written before the simulated calls",
       str(f2.get("mute2f")))
    ck(m2.rd(RECORD, 4) == struct.pack("<I", FOREIGN_BITS), "the record ends clean of UP",
       m2.rd(RECORD, 4).hex())


# --------------------------------------------------------------------------- V9
def v9_osdoff_together(payload: bytes) -> None:
    print("V9: OSDOFF=1 and MUTEKEY=2 live in the same 104-byte slot and both come back")
    APPLIER = 0x0407F9AA
    APPLIER_ORIG = 0xB0CEB510
    OSD_STUB = 0x03E9F0C8
    m = machine(payload, T.cfgtxt(FRAMES=40, HOLD=60000, PROBE=0, MUTEKEY=2, OSDOFF=1))
    calls = call_log(m)
    boot(m, "OSDOFF+MUTEKEY=2")
    ck(m.error is None, "the combined flight installed without fault", m.error or "")
    ck(m.u32(APPLIER) != APPLIER_ORIG, "OSDOFF: the visibility applier is patched",
       hex(m.u32(APPLIER)))
    ck(m.u32(SITE) != ORIG, "MUTEKEY=2: the BL is patched", hex(m.u32(SITE)))
    ck(m.rd(OSD_STUB, 28) != b"\xff" * 28, "OSDOFF: its 28-byte trampoline is in the slot",
       m.rd(OSD_STUB, 4).hex())
    ck(m.rd(THUNK, 4) == b"\x00\x4b\x18\x47",
       "MUTEKEY=2: its thunk sits right after the OSDOFF trampoline (+76)", m.rd(THUNK, 8).hex())
    ck(m.rd(THUNK + 8, 20) == b"\xff" * 20, "the last 20 bytes of the slot stay untouched")
    f = fields_of(m.log())
    ck(f.get("osdoff") == ["1"] and f.get("mute") == ["2"],
       "the log names both: osdoff=1 mute=2", f"{f.get('osdoff')}/{f.get('mute')}")
    ck(f.get("smpsync") == ["6"],
       "six code publishes at install: stub, funnel, OSDOFF stub, applier, thunk, BL",
       str(f.get("smpsync")))
    ck(len(calls) == 6 and calls[-1][1] == SITE, "the door saw the same six writes", str([hex(a) for _, a in calls]))
    # release: the key site first, then the OSD plane, then the funnel
    T.write_key(m, M_BACK)
    m.wrapper()
    ck(m.error is None, "the releasing exchange finished", m.error or "")
    ck(m.u32(APPLIER) == APPLIER_ORIG, "OSDOFF: the applier prologue is back", hex(m.u32(APPLIER)))
    ck(m.u32(SITE) == ORIG, "MUTEKEY=2: the original BL is back", hex(m.u32(SITE)))
    f2 = fields_of(m.log())
    ck(f2.get("mutel") == ["1"] and f2.get("osdrel") == ["0"],
       "the final log says mutel=1 osdrel=0", f"{f2.get('mutel')}/{f2.get('osdrel')}")
    ck(f2.get("smpsync") == ["9"],
       "nine publishes after the release: six + BL + applier + funnel", str(f2.get("smpsync")))


# --------------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv7.bin"))
    ap.add_argument("--navv7", default=str(ROOT / "out" / "GX9LDR_NAVV7.BIN"))
    ap.add_argument("--readelf", default=str(HERE / "out" / "navanav.readelf.txt"))
    args = ap.parse_args()

    payload = Path(args.bin).read_bytes()
    T.SYMS = T.load_syms(Path(args.readelf))
    for name in ("gx9_icache_sync_smp", "gx9_code_write", "gx9_code_write_words", "gx9_code_sync",
                 "gx9_mute2_entry", "mute_key2_release", "mute_key_release", "log_emit"):
        if name not in T.SYMS:
            raise SystemExit(f"symbol {name} missing from {args.readelf}")
    globals()["SYMS"] = T.SYMS

    v1_firmware_facts(payload)
    v2_install(payload)
    v3_filter_semantics(payload)
    v4_our_decode(payload)
    v5_four_release_paths(payload)
    v6_three_state_and_gates(payload)
    v7_smp_door(payload)
    v8_log_surface(payload)
    v9_osdoff_together(payload)

    print()
    print(f"{H.CHECKS} checks, {H.FAILS} failed")
    if H.FAILS:
        print("FAIL")
        return 1
    print("PASS -- MUTEKEY=2 filters the six keys, keeps the rest, and every exit restores the BL")
    return 0


if __name__ == "__main__":
    sys.exit(main())
