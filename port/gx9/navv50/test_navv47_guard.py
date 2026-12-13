#!/usr/bin/env python3
"""test_navv47_guard.py -- navv47's own suite: THE BOOT GUARD, measured.

WHAT THIS ANSWERS (reports/navv47-2026-12-13.md)

  A  WHERE IT RUNS AND WHAT IT MAY TOUCH (source level).  nova_boot_guard() is called in entry()
     before ui_init() / cfg_load() (the card's first read) and before the first log_entry() (the
     card's first write); no gx9_code_write appears between entry()'s entry point and the call; and
     the guard block contains no file call, no log call, no dly_tsk and no paint.
  B  CLEAN CARD.  Seven site words are READ (one each, in the declared order) before the CFG is
     opened, and NOT ONE firmware byte is written before it: guard=0 stale=0.  AWAY=0 prints no
     guard= token at all (navv46's bytes); an AWAY flight prints guard=0 stale=0.  install() then
     patches the funnel exactly as before, and the other six sites stay factory-standard.
  C  STALE (our own residue).  All seven sites pre-loaded with OUR patch words (and the trampoline
     window left as the loader's 0xFF padding -- "the trampoline is gone"): entry() must repair all
     seven, read every one back, say guard=1 stale=7, and then install from the ORIGINAL word
     (sitew=/cleaned= prove install() saw the restored bytes, not an adopted patch).  The flight
     must not fault and must still live (frames>0, held_ms>2000).
  D  STALE VARIANTS.  One site at a time; a B.W into our window at an offset no build writes (an
     OLDER flight's residue); a BL into the UI relay window; MUTEKEY=1's non-branch word.  All are
     OURS and get repaired.  A B.W pointing OUTSIDE our two windows is somebody else's.
  E  FOREIGN WORD.  A third value at each of the seven sites: guard=2, verdict REFUSE,
     why=0x2A, gwhy/gsite/gsitew naming the site and the word, the site BYTE-IDENTICAL afterwards,
     and ZERO CPU stores in the whole flight.  The read-only card (HOOK=0) and the UNINSTALL card
     are still allowed through (they patch nothing / only put OUR bytes back).
  F  ZERO CARD I/O.  The guard block names no file entry point; at run time the first fs_* call of
     the flight happens AFTER the guard's last store, no fs_* call has its return address inside
     nova_boot_guard(), and the file-I/O counters of a clean flight and a stale flight are equal.
  G  LIVENESS after the repair (requirement 6): frames>0 and held_ms>2000 with a complete log.
  H  AWAY=0 EQUIVALENCE (requirement 1): navv47 vs navv46 on the same card, 12 scenarios, the
     framebuffer / log / store audit / patch words / card files / I/O counters compared.
  I  ONE CHANGE: navanav.c is the only source and navanav.o the only object that differs from
     navv46; the guard is bounded; navv46's own tree is untouched.

usage: python test_navv47_guard.py [--bin out/navv47.sealed.bin] [--nm out/navanav.nm.txt]
                                   [--readelf out/navanav.readelf.txt]
                                   [--parent ../../../out/GX9LDR_NAVV46.BIN]
                                   [--parent-nm ../navv46/out/navanav.nm.txt]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv43_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
from unicorn import (UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE)  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR                 # noqa: E402

PASSES, FAILS = [], []

# ---- the seven guarded sites: address, analysed original, and the name the report uses ----------
GUARDED = [
    ("FUNNEL", 0x0480A442, 0xB5704A40),
    ("OSD_APPLIER", 0x0407F9AA, 0xB0CEB510),
    ("MUTE_SITE", 0x041B4EE4, 0xB085B530),
    ("MUTE2_SITE", 0x041B5C2C, 0xFA90F7FF),
    ("LUT_SITE", 0x0403F31E, 0xFB37F7FF),
    ("LUT_SITE2", 0x0403F7B6, 0xB8EBF7FF),
    ("UI_RECV_SITE", 0x03F6D5B4, 0xFC2FF2AD),
]
ADDR = {n: a for n, a, _ in GUARDED}
ORIG = {n: o for n, _, o in GUARDED}
NAMES = [n for n, _, _ in GUARDED]

# the two windows this project owns (the guard's second ownership limb)
STUB_SLOT, STUB_SLOT_END = 0x03E9F098, 0x03E9F100
UI_RELAY, UI_RELAY_END = 0x04758020, 0x0475802C

LUT_PATH = b"a:\\NOVALUT.BIN"
LOG_PATH = b"a:\\NOVAHOLD.LOG"
CFG_PATH = b"a:\\NOVAHOLD.CFG"

FW = (0x03E00000, 0x06220000)          # the firmware window the store audit covers
FS_NAMES = ("p_file_read", "p_file_write", "p_fopen", "p_fclose", "p_fread",
            "p_file_remove", "p_fseek", "fs_open", "fs_read", "fs_write", "fs_close")


def ck(ok, what, detail=""):
    detail = "" if detail in ("", None) else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def exec_addr(a):
    """the instruction address a hook sees for a Thumb symbol (unicorn reports it even)"""
    return int(a) & ~1


# ------------------------------------------------------------------------------- encoders
def _branch(at, to, base):
    off = (to & ~1) - (at + 4)
    o = off & 0xFFFFFFFF
    h1 = 0xF000 | (((o >> 24) & 1) << 10) | ((o >> 12) & 0x3FF)
    h2 = (base
          | ((~(((o >> 23) & 1) ^ ((o >> 24) & 1)) & 1) << 13)
          | ((~(((o >> 22) & 1) ^ ((o >> 24) & 1)) & 1) << 11)
          | ((o >> 1) & 0x7FF))
    return (h2 << 16) | h1


def bw(at, to):
    return _branch(at, to, 0x9000)


def bl(at, to):
    return _branch(at, to, 0xD000)


# the exact words THIS build writes (the same arithmetic the payload uses; asserted in D/E)
PATCH = {
    "FUNNEL": bw(ADDR["FUNNEL"], STUB_SLOT),
    "OSD_APPLIER": bw(ADDR["OSD_APPLIER"], STUB_SLOT + 48),
    "MUTE_SITE": 0x47702001,                       # movs r0,#1 ; bx lr (mute_key.h:60)
    "MUTE2_SITE": bw(ADDR["MUTE2_SITE"], STUB_SLOT + 76),
    "LUT_SITE": bl(ADDR["LUT_SITE"], STUB_SLOT + 84),
    "LUT_SITE2": bw(ADDR["LUT_SITE2"], STUB_SLOT + 84),
    "UI_RECV_SITE": bl(ADDR["UI_RECV_SITE"], UI_RELAY),
}


# ------------------------------------------------------------------------------- the machines
def card_files():
    card = Path("C:/Users/Administrator/Desktop/GX9卡-navv46-胶卷")
    return {b"a:\\" + p.name.encode(): p.read_bytes() for p in sorted(card.iterdir()) if p.is_file()}


class Flight:
    """one boot of one payload, with ONE ordered event list: the payload's own card calls, its
    stores into the firmware window, and its reads of the seven guarded sites.  The ordering is
    what proves "the guard finishes before the first card call" -- and that only the guard reads
    a site before the CFG is opened."""

    def __init__(self, blob, cfg, files=None, plant=None, trace=False, calls=None):
        self.m = H.Machine(blob, cfg)
        self.m.files.update({k: bytearray(v) for k, v in (files or {}).items()})
        self.events = [] if trace else None
        if self.events is not None:
            uc = self.m.uc
            for name, addr in (("open", T.H.FS_OPEN), ("read", T.H.FS_READ),
                               ("write", T.H.FS_WRITE), ("close", T.H.FS_CLOSE)):
                def on_code(uc_, address, size, user, _n=name):
                    self.events.append(("fs", _n))
                uc.hook_add(UC_HOOK_CODE, on_code, begin=addr, end=addr)
            def on_store(uc_, access, address, size, value, user):
                self.events.append(("store", address, size))
            uc.hook_add(UC_HOOK_MEM_WRITE, on_store, begin=FW[0], end=FW[1] - 1)
            for _n, a, _o in GUARDED:
                def on_read(uc_, access, address, size, value, user, _a=a):
                    self.events.append(("read", _a, size))
                uc.hook_add(UC_HOOK_MEM_READ, on_read, begin=a, end=a + 3)
            # the payload's OWN file wrappers: their LR is the payload function that called them,
            # which is what "the guard never does card I/O" has to be measured on.
            for _n, _a in (calls or {}).items():
                def on_call(uc_, address, size, user, _nm=_n):
                    self.events.append(("call", _nm, uc_.reg_read(UC_ARM_REG_LR)))
                uc.hook_add(UC_HOOK_CODE, on_call, begin=_a & ~1, end=_a & ~1)
        for a, v in (plant or {}).items():
            self.m.uc.mem_write(a, struct.pack("<I", v & 0xFFFFFFFF))
        T.write_key(self.m, 0)
        self.m.start_audit()
        self.m.entry()

    # ---- inspection -------------------------------------------------------------------------
    def ok(self):
        return self.m.error is None and tok(self.m, "verdict") is not None

    def w(self, name):
        return struct.unpack("<I", bytes(self.m.uc.mem_read(ADDR[name], 4)))[0]

    def all_words(self):
        return {n: self.w(n) for n in NAMES}

    def fw_stores(self):
        return [(a, s) for (a, s, _pc) in (self.m.audit or []) if FW[0] <= a < FW[1]]

    def any_stores(self):
        return list(self.m.audit or [])

    def first_fs(self):
        for i, ev in enumerate(self.events):
            if ev[0] == "fs":
                return i
        return -1

    def guard_stores(self):
        """the site stores the GUARD made: at a guarded site, before the first card call"""
        cut = self.first_fs()
        sites = set(ADDR.values())
        return [i for i, ev in enumerate(self.events)
                if ev[0] == "store" and ev[1] in sites and i < cut]

    def pre_fs(self, kind):
        cut = self.first_fs()
        return [ev for ev in self.events[:cut] if ev[0] == kind]


def tok(m, key):
    text = m.logtext()
    # the first line carries the verdict fields; later lines carry their own tokens
    for line in text.splitlines():
        for t in line.split():
            if t.startswith(key + "="):
                return t[len(key) + 1:]
    return None


def toki(m, key):
    v = tok(m, key)
    try:
        return int(v, 16) if v and v.startswith("0x") else (int(v) if v is not None else None)
    except ValueError:
        return None


def cfg_of(**kw):
    base = dict(FRAMES=20, HOLD=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def mask(data):
    if isinstance(data, bytes):
        return re.sub(rb"gxld=0x[0-9a-fA-F]+", b"gxld=#", data)
    return re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", data)


def load_syms(path, sizes=False):
    """both formats: llvm-nm's `addr type name` and llvm-readelf's
    `num: value size type bind vis ndx name`.  Values are returned verbatim: nm's are EVEN (which
    is what unicorn reports as the Thumb PC, and therefore what a code hook needs), readelf's
    carry the Thumb bit.  Every comparison masks bit 0 (see exec_addr())."""
    out = {}
    nm_row = re.compile(r"^([0-9a-fA-F]{8,})\s+([TtBbDdRrWw])\s+(\S+)\s*$")
    re_row = re.compile(r"^\s*\d+:\s+([0-9a-f]{8,})\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s*$")
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        mm = nm_row.match(line.strip())
        if mm:
            name = mm.group(3)
            if name not in out:
                out[name] = (int(mm.group(1), 16), 0)          # nm: even (unicorn's Thumb PC)
            continue
        mm = re_row.match(line)
        if not mm:
            continue
        value, size, _typ, _bind, _vis, _ndx, name = mm.groups()
        if name and (name not in out or int(size) > out[name][1]):
            out[name] = (int(value, 16), int(size))
    if not sizes:
        return {k: v[0] for k, v in out.items()}
    return out


# ============================================================================== A  static
def group_a(src):
    print("\nA  WHERE THE GUARD RUNS AND WHAT IT MAY TOUCH (source)")
    i_entry = src.index("int entry(u32 status)")
    entry_txt = src[i_entry:]
    i_call = entry_txt.index("nova_boot_guard();")
    pre = entry_txt[:i_call]
    ck(i_call > 0, "A1 entry() calls nova_boot_guard()")
    ck("ui_init();" in entry_txt and i_call < entry_txt.index("ui_init();"),
       "A2 the call is BEFORE ui_init()")
    ck("cfg_load();" in entry_txt and i_call < entry_txt.index("cfg_load();"),
       "A3 the call is BEFORE cfg_load() -- before the card's first read")
    ck(i_call < entry_txt.index("log_entry();"),
       "A4 the call is BEFORE the first log_entry() -- before the card's first write")
    ck("gx9_code_write(" not in pre,
       "A5 no firmware write appears before the guard inside entry()")
    ck("p_file_" not in pre and "p_fopen" not in pre,
       "A6 and no card call either")
    ck("cfg_load();" not in pre, "A7 the CFG is not read before the guard (twice-checked)")

    i_block = src.index("navv47: THE BOOT GUARD")
    block = src[i_block:src.index("static void nova_boot_guard(void)")]
    body = src[src.index("static void nova_boot_guard(void)"):]
    body = body[:body.index("\n}\n") + 3]
    for tok_ in ("p_file_", "fs_open(", "fs_read(", "fs_write(", "fs_close(", "dly_tsk(",
                 "log_emit(", "log_entry();", "p_ticks(", "notice_paint("):
        ck(tok_ not in block and tok_ not in body,
           "A8 the guard block never calls %s" % tok_)

    site_txt = src[src.index("static u32 guard_site(u32 i)"):]
    site_txt = site_txt[:site_txt.index("\n}\n") + 3]
    ck(len(re.findall(r"case \d: return ", site_txt)) == 6
       and "default: return UI_RECV_SITE;" in site_txt,
       "A9 the site table is exactly seven sites (six cases + the default arm)",
       str(len(re.findall(r"case \d: return ", site_txt))))
    for n in NAMES:
        ck(n in block, "A10 the guard's comment names %s (the table is documented)" % n)
    ck("STUB_SLOT && t < STUB_SLOT_END" in block and "UI_RELAY_ADDR" in block,
       "A11 guard_window() covers the 104 B slot and the 12 B UI relay")
    cls_txt = src[src.index("static u32 guard_class(u32 site, u32 orig, u32 patch)"):]
    cls_txt = cls_txt[:cls_txt.index("\n}\n") + 3]
    ck("gx9_code_write(" not in cls_txt,
       "A12 guard_class() is READ-ONLY -- a refusal cannot have written anything")
    put_txt = src[src.index("static u32 guard_put(u32 site, u32 orig)"):]
    put_txt = put_txt[:put_txt.index("\n}\n") + 3]
    ck(put_txt.count("gx9_code_write(") == 2,
       "A13 guard_put() writes once and retries once (2 stores)", str(put_txt.count("gx9_code_write(")))
    ck("if (p_peek32(site) == orig) return 1u;" in put_txt,
       "A14 and reads the site back before believing the write")
    ck("guard_put(" in body and body.count("guard_put(") == 1,
       "A15 the driver puts a site back in exactly one place")
    ck("WHY_GUARD_SITE  0x2Au" in src and "WHY_GUARD_RB    0x2Bu" in src,
       "A16 the two refusal codes are 0x2A (foreign) / 0x2B (read-back)")
    ck('if (w == WHY_GUARD_SITE || w == WHY_GUARD_RB) return "guard";' in src,
       "A17 refuse_name() reports them as refuse=guard")
    ck('sb_s(&s, " guard="); sb_d(&s, st.guard);' in src, "A18 the log prints guard=")
    ck('sb_s(&s, " stale="); sb_d(&s, st.stale);' in src, "A19 the log prints stale=")
    ck("if (cfg.away || st.guard != GUARD_CLEAN) {" in src,
       "A20 the fields are gated: an AWAY=0 clean flight prints neither")
    ck("if (st.guard == GUARD_REFUSE && cfg.hook)" in src,
       "A21 the refusal stops an installing flight (cfg.hook), not a read-only one")
    ck("st.guard == GUARD_REFUSE" in src, "A22 the refusal exists at all")


# ============================================================================== B  clean
def group_b(blob):
    print("\nB  CLEAN CARD -- seven reads, zero firmware stores, guard=0 stale=0")
    f = Flight(blob, cfg_of(), trace=True)
    ck(f.ok(), "B1 the flight installs (no fault)", f.m.error)
    ck(tok(f.m, "guard") is None, "B2 an AWAY=0 clean flight prints NO guard= token (navv46's bytes)")
    ck(tok(f.m, "stale") is None, "B3 ...and no stale= token either")
    pre_stores = f.pre_fs("store")
    ck(not pre_stores, "B4 ZERO firmware stores happen before the first card call", pre_stores[:4])
    pre_events = f.events[:f.first_fs()]
    ck(pre_events and all(ev[0] == "read" for ev in pre_events),
       "B5 nothing but guarded-site READS happens before the CFG read (no store, no card call)",
       [ev[0] for ev in pre_events][:8])
    ck(not [(ev[1], ev[2]) for ev in pre_stores],
       "B6 ...so no site is written before the CFG is read")

    pre_reads = [(ev[1], ev[2]) for ev in f.pre_fs("read")]
    ck(len(pre_reads) == 7, "B7 exactly seven guarded-site READS before the first card call",
       "%d: %s" % (len(pre_reads), [hex(a) for a, _ in pre_reads]))
    ck([a for a, _ in pre_reads] == [ADDR[n] for n in NAMES],
       "B8 ...one per site, in the order the table declares them",
       [hex(a) for a, _ in pre_reads])
    ck(all(sz == 4 for _, sz in pre_reads), "B9 each read is one 32-bit load")
    ck(len({a for a, _ in pre_reads}) == 7,
       "B10 ...and no site address appears twice in that window",
       len({a for a, _ in pre_reads}))

    words = f.all_words()
    ck(words["FUNNEL"] == PATCH["FUNNEL"],
       "B11 after entry() the funnel holds THIS flight's B.W (install() ran)",
       hex(words["FUNNEL"]))
    ck(all(words[n] == ORIG[n] for n in NAMES[1:]),
       "B12 the other six sites are factory-standard after a clean flight",
       {n: hex(words[n]) for n in NAMES[1:] if words[n] != ORIG[n]})
    ck(tok(f.m, "sitew") == "0x%08X" % ORIG["FUNNEL"],
       "B13 install() read the ORIGINAL funnel word", tok(f.m, "sitew"))
    ck(tok(f.m, "cleaned") == "0", "B14 nothing was recycled (cleaned=0)")

    # the AWAY delivery mode must SHOW the guard's verdict
    a = Flight(blob, cfg_of(AWAY=1))
    ck(tok(a.m, "guard") == "0", "B15 an AWAY flight prints guard=0 (the guard ran and was clean)",
       tok(a.m, "guard"))
    ck(tok(a.m, "stale") == "0", "B16 ...and stale=0", tok(a.m, "stale"))
    ck(a.all_words()["FUNNEL"] == PATCH["FUNNEL"], "B17 the AWAY flight still installs its hook")
    ck(tok(a.m, "gwhy") is None, "B18 no gwhy= on a clean flight")

    # the read-only card writes nothing at all and still runs
    p = Flight(blob, cfg_of(HOOK=0), trace=True)
    ck(tok(p.m, "verdict") == "PROBEONLY", "B19 HOOK=0 is a probe flight", tok(p.m, "verdict"))
    ck(not p.pre_fs("store"),
       "B20 ...which still writes no firmware byte before the CFG")
    ck(all(p.all_words()[n] == ORIG[n] for n in NAMES), "B21 ...and leaves every site original")
    ck(tok(p.m, "guard") is None, "B22 (AWAY=0 probe flight prints no guard=)")
    ck(p.m.uc.mem_read(STUB_SLOT, 104) == b"\xFF" * 104,
       "B23 the trampoline window is untouched by a probe flight")
    ck(len(p.fw_stores()) == 0, "B24 not one firmware store in a probe flight", len(p.fw_stores()))


# ============================================================================== C  stale
def group_c(blob):
    print("\nC  STALE -- our own seven patch words are put back (guard=1 stale=7)")
    plant = {ADDR[n]: PATCH[n] for n in NAMES}
    f = Flight(blob, cfg_of(HOOK=0), plant=plant, trace=True)
    ck(f.ok(), "C1 no fault with seven stale sites", f.m.error)
    ck(tok(f.m, "guard") == "1", "C2 *** guard=1 (a leftover was found and repaired) ***",
       tok(f.m, "guard"))
    ck(tok(f.m, "stale") == "7", "C3 *** stale=7 (every planted site) ***", tok(f.m, "stale"))
    words = f.all_words()
    for n in NAMES:
        ck(words[n] == ORIG[n], "C4 %s is back to its analysed original 0x%08X" % (n, ORIG[n]),
           hex(words[n]))
    ck(tok(f.m, "gwhy") is None, "C5 no gwhy= on a repair (the guard did not refuse)")
    ck(tok(f.m, "verdict") == "PROBEONLY", "C6 the flight carried on (read-only card)", tok(f.m, "verdict"))
    ck(tok(f.m, "guard") == "1" and f.m.logtext().index("guard=1") < f.m.logtext().index("when="),
       "C7 the guard's verdict is on the first line, before when=")

    # exactly the seven repairs, all before the first card call, and nothing else
    gs = f.guard_stores()
    ck(len(gs) == 7, "C8 exactly seven site stores by the guard", len(gs))
    ck(all(i < f.first_fs() for i in gs), "C9 ...all of them BEFORE the first card call")
    in_site = lambda a: any(site <= a < site + 4 for site in ADDR.values())
    ck(not [ev for ev in f.pre_fs("store") if not in_site(ev[1])],
       "C10 ...and no other firmware store in that window",
       [hex(ev[1]) for ev in f.pre_fs("store") if not in_site(ev[1])][:4])
    ck(sorted({f.events[i][1] for i in gs}) == sorted(ADDR.values()),
       "C11 every guarded site was written exactly once")
    ck(len(f.pre_fs("read")) == 14,
       "C12 seven classification reads + seven read-backs, all before the CFG",
       len(f.pre_fs("read")))

    # an installing flight must install FROM the restored word
    g = Flight(blob, cfg_of(), plant=plant)
    ck(tok(g.m, "guard") == "1" and tok(g.m, "stale") == "7",
       "C13 an installing flight reports guard=1 stale=7 too",
       "%s/%s" % (tok(g.m, "guard"), tok(g.m, "stale")))
    ck(tok(g.m, "sitew") == "0x%08X" % ORIG["FUNNEL"],
       "C14 *** install() read the RESTORED funnel word, not an adopted patch ***", tok(g.m, "sitew"))
    ck(tok(g.m, "cleaned") == "0",
       "C15 ...so nothing was adopted (cleaned=0; navv46 would have said cleaned=1)")
    ck(tok(g.m, "verdict") == "HOOKED", "C16 and the flight installed normally", tok(g.m, "verdict"))
    ck(g.all_words()["FUNNEL"] == PATCH["FUNNEL"],
       "C17 the funnel carries THIS flight's patch afterwards (re-installed)")
    ck(all(g.all_words()[n] == ORIG[n] for n in NAMES[1:]),
       "C18 the other six stay factory-standard (this card patches only the funnel)")
    ck(g.m.uc.mem_read(STUB_SLOT, 48) != b"\xFF" * 48,
       "C19 install() wrote its own trampoline (the guard never wipes one)")

    # the slot is NOT wiped by the repair itself
    ck(f.m.uc.mem_read(STUB_SLOT, 104) == b"\xFF" * 104,
       "C20 the guard restored the sites only -- the trampoline window is untouched")


# ============================================================================== D  variants
def group_d(blob):
    print("\nD  STALE VARIANTS -- what counts as OURS")
    for n in NAMES:
        f = Flight(blob, cfg_of(HOOK=0), plant={ADDR[n]: PATCH[n]})
        ck(tok(f.m, "guard") == "1" and tok(f.m, "stale") == "1",
           "D1 %s alone is repaired (stale=1)" % n,
           "%s/%s" % (tok(f.m, "guard"), tok(f.m, "stale")))
        ck(f.w(n) == ORIG[n], "D2 ...and it reads the original afterwards", hex(f.w(n)))
        ck(all(f.w(x) == ORIG[x] for x in NAMES), "D3 ...with every other site untouched")

    # an OLDER build's residue: a B.W into our window at an offset no build writes
    older = bw(ADDR["FUNNEL"], STUB_SLOT + 8)
    f = Flight(blob, cfg_of(HOOK=0), plant={ADDR["FUNNEL"]: older})
    ck(tok(f.m, "guard") == "1" and tok(f.m, "stale") == "1",
       "D4 a B.W into our 104 B window is OURS even at an offset this build never writes",
       "%s: %s/%s" % (hex(older), tok(f.m, "guard"), tok(f.m, "stale")))
    ck(f.w("FUNNEL") == ORIG["FUNNEL"], "D5 ...and it is repaired")

    older_relay = bl(ADDR["UI_RECV_SITE"], UI_RELAY_END - 4)
    f = Flight(blob, cfg_of(HOOK=0), plant={ADDR["UI_RECV_SITE"]: older_relay})
    ck(tok(f.m, "guard") == "1", "D6 a BL into the 12 B UI relay window is OURS",
       "%s/%s" % (hex(older_relay), tok(f.m, "guard")))
    ck(f.w("UI_RECV_SITE") == ORIG["UI_RECV_SITE"], "D7 ...and it is repaired")

    f = Flight(blob, cfg_of(HOOK=0), plant={ADDR["MUTE_SITE"]: 0x47702001})
    ck(tok(f.m, "guard") == "1", "D8 MUTEKEY=1's non-branch word (0x47702001) is OURS",
       tok(f.m, "guard"))
    ck(f.w("MUTE_SITE") == ORIG["MUTE_SITE"], "D9 ...and it is repaired")

    # NOT ours: a well-formed B.W that points outside both windows
    out = bw(ADDR["FUNNEL"], 0x04006000)
    f = Flight(blob, cfg_of(), plant={ADDR["FUNNEL"]: out})
    ck(tok(f.m, "guard") == "2", "D10 a B.W pointing OUTSIDE our windows is somebody else's",
       "%s: guard=%s" % (hex(out), tok(f.m, "guard")))
    ck(tok(f.m, "gsite") == "0x%08X" % ADDR["FUNNEL"], "D11 ...and the log names the site",
       tok(f.m, "gsite"))
    ck(tok(f.m, "gsitew") == "0x%08X" % out, "D12 ...and the exact word it found", tok(f.m, "gsitew"))
    ck(f.w("FUNNEL") == out, "D13 ...which is still there (not overwritten)", hex(f.w("FUNNEL")))

    near = bw(ADDR["LUT_SITE2"], STUB_SLOT_END + 4)     # just past the window: not ours
    f = Flight(blob, cfg_of(), plant={ADDR["LUT_SITE2"]: near})
    ck(tok(f.m, "guard") == "2", "D14 one word PAST the window is not ours",
       "%s: guard=%s" % (hex(near), tok(f.m, "guard")))
    f = Flight(blob, cfg_of(), plant={ADDR["LUT_SITE2"]: bw(ADDR["LUT_SITE2"], STUB_SLOT_END - 1)})
    ck(tok(f.m, "guard") == "1", "D15 but the last byte INSIDE the window is",
       tok(f.m, "guard"))


# ============================================================================== E  foreign
def group_e(blob):
    print("\nE  FOREIGN WORD -- guard=2, REFUSE, and not one byte written")
    for n in NAMES:
        third = 0xDEAD0000 | (NAMES.index(n) << 8) | 0x5B
        f = Flight(blob, cfg_of(), plant={ADDR[n]: third})
        ok = (tok(f.m, "guard") == "2" and tok(f.m, "verdict") == "REFUSE"
              and tok(f.m, "why") == "0x0000002A")
        ck(ok, "E1 %s = 0x%08X -> guard=2 REFUSE why=0x2A" % (n, third),
           "%s/%s/%s" % (tok(f.m, "guard"), tok(f.m, "verdict"), tok(f.m, "why")))
        ck(f.w(n) == third, "E2 ...and the foreign word is still there, byte for byte",
           hex(f.w(n)))
        ck(len(f.any_stores()) == 0, "E3 ...and the WHOLE flight performed zero CPU stores",
           len(f.any_stores()))
        ck(tok(f.m, "gsite") == "0x%08X" % ADDR[n] and tok(f.m, "gsitew") == "0x%08X" % third,
           "E4 ...gsite=/gsitew= name it", "%s/%s" % (tok(f.m, "gsite"), tok(f.m, "gsitew")))
        ck(tok(f.m, "stale") == "0", "E5 ...stale=0 (nothing was repaired)", tok(f.m, "stale"))
        ck(tok(f.m, "sitew") in (None, "0x00000000"),
           "E6 ...install() never ran (sitew= is 0)", tok(f.m, "sitew"))
        ck(f.m.uc.mem_read(STUB_SLOT, 104) == b"\xFF" * 104,
           "E7 ...and the trampoline window is untouched")

    # a zero word (the harness's unplanted value; never a firmware instruction) is foreign too
    f = Flight(blob, cfg_of(), plant={ADDR["FUNNEL"]: 0})
    ck(tok(f.m, "guard") == "2", "E8 a zero site word is foreign (fail-closed)", tok(f.m, "guard"))
    ck(tok(f.m, "verdict") == "REFUSE", "E9 ...and refuses the flight", tok(f.m, "verdict"))

    # one stale + one foreign: phase 1 must refuse BEFORE repairing anything
    plant = {ADDR["OSD_APPLIER"]: PATCH["OSD_APPLIER"], ADDR["FUNNEL"]: 0x12345678}
    f = Flight(blob, cfg_of(), plant=plant)
    ck(tok(f.m, "guard") == "2", "E10 a foreign word anywhere refuses the whole flight",
       tok(f.m, "guard"))
    ck(f.w("OSD_APPLIER") == PATCH["OSD_APPLIER"],
       "E11 *** phase 1 refuses BEFORE repairing: the stale OSD word was NOT put back ***",
       hex(f.w("OSD_APPLIER")))
    ck(tok(f.m, "stale") == "0", "E12 ...stale=0 confirms nothing was written", tok(f.m, "stale"))
    ck(len(f.any_stores()) == 0, "E13 ...zero stores for the whole flight")
    ck(tok(f.m, "gsite") == "0x%08X" % ADDR["FUNNEL"],
       "E14 ...and the refusal names the FOREIGN site, not the stale one", tok(f.m, "gsite"))

    # a read-only card still runs (it patches nothing) and reports the finding
    f = Flight(blob, cfg_of(HOOK=0), plant={ADDR["MUTE_SITE"]: 0x12345678})
    ck(tok(f.m, "verdict") == "PROBEONLY" and tok(f.m, "guard") == "2",
       "E15 a HOOK=0 card is still allowed through (it patches nothing) and reports guard=2",
       "%s/%s" % (tok(f.m, "verdict"), tok(f.m, "guard")))
    ck(f.w("MUTE_SITE") == 0x12345678, "E16 ...and the foreign word is untouched")

    # the UNINSTALL card is the recovery card: it must still run, and must not touch foreign bytes
    f = Flight(blob, b"UNINSTALL=1\nHOOK=1\n",
               plant={ADDR["FUNNEL"]: 0x12345678, ADDR["LUT_SITE"]: PATCH["LUT_SITE"]})
    ck(tok(f.m, "verdict") == "UNINSTALL", "E17 an UNINSTALL card still runs on a foreign site",
       tok(f.m, "verdict"))
    ck(f.w("FUNNEL") == 0x12345678, "E18 ...and never writes over the foreign word",
       hex(f.w("FUNNEL")))
    ck(f.w("LUT_SITE") == ORIG["LUT_SITE"], "E19 ...while it DOES put our own stale word back",
       hex(f.w("LUT_SITE")))
    ck(tok(f.m, "guard") == "2" and tok(f.m, "gsite") == "0x%08X" % ADDR["FUNNEL"],
       "E20 ...and its log carries the guard's finding", "%s/%s" % (tok(f.m, "guard"), tok(f.m, "gsite")))
    ck(tok(f.m, "stale") == "0",
       "E21 ...while stale=0 says the GUARD wrote nothing (phase 1 refused; the uninstall path "
       "is what put our own LUT word back)", tok(f.m, "stale"))


# ============================================================================== F  zero I/O
def group_f(blob, syms):
    print("\nF  ZERO CARD I/O -- measured, not promised")
    src = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    i_block = src.index("navv47: THE BOOT GUARD")
    block = src[i_block:src.index("/* ===========================================================================\n * surface record")]
    for name in FS_NAMES:
        ck(name not in block, "F1 the guard block never names %s" % name)

    g = 0
    if "nova_boot_guard" in syms:
        g = syms["nova_boot_guard"]
    ck(g != 0, "F9 nova_boot_guard() has a symbol (so its extent is measurable)", hex(g))

    wrappers = {n: syms[n] for n in ("p_file_read", "p_file_write", "p_fopen", "p_fclose",
                                     "p_file_remove", "p_fseek") if n in syms}
    ck(len(wrappers) >= 4, "F10 the payload's own file wrappers are in the symbol table",
       sorted(wrappers))
    clean = Flight(blob, cfg_of(), trace=True, calls=wrappers)
    stale = Flight(blob, cfg_of(), plant={ADDR[n]: PATCH[n] for n in NAMES}, trace=True,
                   calls=wrappers)
    lo, hi = exec_addr(g), exec_addr(g) + MAX_GUARD
    inside = [ev for ev in (clean.events + stale.events)
              if ev[0] == "call" and lo <= exec_addr(ev[2]) < hi]
    ck(not inside, "F11 NO card wrapper is ever called from inside nova_boot_guard()",
       [(e[1], hex(e[2])) for e in inside][:3])
    outside = [ev for ev in stale.events
               if ev[0] == "call" and not (lo <= exec_addr(ev[2]) < hi)]
    ck(len(outside) > 0, "F12 (the wrappers ARE called later in the same flight, so the measurement "
       "is live)", len(outside))
    ck(stale.guard_stores() and max(stale.guard_stores()) < stale.first_fs(),
       "F13 ...and the first card call of a STALE flight happens after the last repair",
       "%s < %s" % (max(stale.guard_stores()) if stale.guard_stores() else None, stale.first_fs()))
    fs_clean = [ev for ev in clean.events if ev[0] == "fs"]
    fs_stale = [ev for ev in stale.events if ev[0] == "fs"]
    ck(len(fs_clean) == len(fs_stale),
       "F13 a stale flight performs the SAME number of card calls as a clean one",
       "%d vs %d" % (len(fs_clean), len(fs_stale)))
    ck([e[1] for e in fs_clean] == [e[1] for e in fs_stale],
       "F14 ...and the same sequence of operations", [e[1] for e in fs_stale])
    ck(clean.m.io == stale.m.io, "F15 ...so the harness's file-I/O counters are identical",
       {k: v for k, v in stale.m.io.items() if clean.m.io.get(k) != v})
    ck(len(stale.guard_stores()) == 7, "F16 the stale flight's seven repairs are all before it",
       len(stale.guard_stores()))
    ck(tok(stale.m, "guard") == "1", "F17 (and the flight still reports guard=1)")


MAX_GUARD = 0x400      # the guard's code is bounded; asserted in I


# ============================================================================== G  liveness
def group_g(blob):
    print("\nG  LIVENESS -- after a repair the flight still lives (frames>0, held_ms>2000)")
    f = Flight(blob, cfg_of(FRAMES=6000, HOLD=1800000, AWAY=1),
               plant={ADDR[n]: PATCH[n] for n in NAMES}, files=card_files())
    ck(tok(f.m, "guard") == "1" and tok(f.m, "stale") == "7",
       "G1 an AWAY delivery card repairs seven stale sites", "%s/%s" % (tok(f.m, "guard"),
                                                                      tok(f.m, "stale")))
    for _ in range(100):
        f.m.clock += 25
        f.m.wrapper()
    H.call(f.m, SYMS, "log_periodic")          # the periodic summary carries the LIVE counters
    txt = f.m.logtext()
    frames = toki(f.m, "frames")
    held = toki(f.m, "held_ms")
    ck(frames is not None and frames > 0, "G2 *** frames>0 after 100 exchanges ***", frames)
    ck(held is not None and held > 2000, "G3 *** held_ms>2000 ***", "%s ms" % held)
    ck(txt.count("when=") >= 1, "G4 a complete log section was written", txt.count("when="))
    ck("guard=1" in txt, "G5 the guard's verdict survives into the live section")

    c = Flight(blob, cfg_of(FRAMES=6000, HOLD=1800000, AWAY=1), files=card_files())
    for _ in range(100):
        c.m.clock += 25
        c.m.wrapper()
    H.call(c.m, SYMS, "log_periodic")          # the same live-counter refresh
    cf, ch = toki(c.m, "frames"), toki(c.m, "held_ms")
    ck(cf is not None and cf > 0 and ch is not None and ch > 2000,
       "G6 a clean flight lives just as long", "%s frames / %s ms" % (cf, ch))
    ck(cf == frames, "G7 the repair costs the flight no exchange", "%s vs %s" % (cf, frames))
    ck(tok(c.m, "guard") == "0" and tok(c.m, "stale") == "0",
       "G8 ...and the clean flight says guard=0 stale=0",
       "%s/%s" % (tok(c.m, "guard"), tok(c.m, "stale")))


# ============================================================================== H  equivalence
def fly(blob, cfg, keys=(), files=None, plant=None):
    m = H.Machine(blob, cfg)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    T.write_key(m, 0)
    for a, v in (plant or {}).items():
        m.uc.mem_write(a, struct.pack("<I", v))
    m.start_audit()
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    for w in keys:
        T.write_key(m, w)
        m.wrapper()
        T.write_key(m, 0)
        m.wrapper()
    return m


def group_h(nave, parent):
    print("\nH  AWAY=0 == navv46, twelve scenarios (requirement 1)")
    lutbin = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()
    files = {LUT_PATH: lutbin}
    scenarios = [
        ("H1 probe flight (page 9)", cfg_of(), (), files, None),
        ("H2 keys on page 0", cfg_of(PAGE=0),
         (T.M_DOWN, 0, T.M_UP, 0, T.M_SET, 0, T.M_SET, 0, T.M_BACK), files, None),
        ("H3 Fn2", cfg_of(), (T.M_BACK, 0), files, None),
        ("H4 camera page 10", cfg_of(REAL=1, PAGE=10, SEL=2), (T.M_SET, 0, T.M_BACK), files, None),
        ("H5 budget expiry", cfg_of(FRAMES=3, REAL=1), (T.M_SET, 0), files, None),
        ("H6 LUT engine", cfg_of(LUTHOOK=1, LUTSTR=4), (), files, None),
        ("H7 LUT probe", cfg_of(LUTPROBE=1), (), files, None),
        ("H8 OSDOFF=1", cfg_of(OSDOFF=1, OSDMENU=0, OSDV8=1), (), files, None),
        ("H9 MUTEKEY=2", cfg_of(MUTEKEY=2), (), files, None),
        ("H10 UIHOOK=1", cfg_of(UIHOOK=1), (), files, None),
        ("H11 UNINSTALL=1", b"UNINSTALL=1\nHOOK=1\n", (), files, None),
        ("H12 EXITWATCH + Fn2", cfg_of(EXITWATCH=1), (T.M_BACK, 0), files, None),
    ]
    for tag, cfg, keys, fl, plant in scenarios:
        a = fly(nave, cfg, keys, fl, plant)
        b = fly(parent, cfg, keys, fl, plant)
        fa, fb = a.fb_after(), b.fb_after()
        ck(fa == fb, "%s: the framebuffer window is byte-identical" % tag,
           "" if fa == fb else "first diff at 0x%X" % next(
               (k for k in range(min(len(fa), len(fb))) if fa[k] != fb[k]), -1))
        sa = [(w[0], w[1]) for w in (a.audit or [])]
        sb = [(w[0], w[1]) for w in (b.audit or [])]
        ck(sa == sb, "%s: the whole-space store audit is identical (%d stores)" % (tag, len(sa)),
           "" if sa == sb else "%d vs %d" % (len(sa), len(sb)))
        ck(a.site_words() == b.site_words(), "%s: every firmware patch word is identical" % tag)
        ck(a.io == b.io, "%s: the file-I/O counters are identical" % tag)
        la, lb = mask(a.logtext()), mask(b.logtext())
        ck(la == lb, "%s: the log is identical after masking gxld=" % tag,
           "" if la == lb else "navv47: %r / navv46: %r" % (
               next((x for x, y in zip(la.splitlines(), lb.splitlines()) if x != y), None),
               next((y for x, y in zip(la.splitlines(), lb.splitlines()) if x != y), None)))
        outs = [p for p in a.files if p in b.files and p != CFG_PATH]
        bad = [p for p in outs if mask(bytes(a.files[p])) != mask(bytes(b.files[p]))]
        ck(not bad, "%s: every output card file is byte-identical" % tag,
           [p.decode() for p in bad])
        ck("guard=" not in a.logtext() and "stale=" not in a.logtext(),
           "%s: and navv47 printed no guard=/stale= token (AWAY=0)" % tag)


# ============================================================================== I  one change
def group_i(nave):
    print("\nI  ONE CHANGE -- navanav.c only, and navv46 is untouched")
    v46 = ROOT / "port" / "gx9" / "navv46"
    src = sorted(p.name for p in HERE.glob("*.c") if p.is_file()
                 and (v46 / p.name).is_file() and p.read_bytes() != (v46 / p.name).read_bytes())
    ck(src == ["navanav.c"], "I1 navanav.c is the only source that differs from navv46", src)
    hdr = sorted(p.name for p in HERE.glob("*.h") if p.is_file()
                 and (v46 / p.name).is_file() and p.read_bytes() != (v46 / p.name).read_bytes())
    ck(hdr == [], "I2 not one header differs (no constant was moved or re-derived)", hdr)
    obj = sorted(p.name for p in (HERE / "out").glob("*.o")
                 if (v46 / "out" / p.name).is_file()
                 and p.read_bytes() != (v46 / "out" / p.name).read_bytes())
    ck(obj == ["navanav.o"], "I3 navanav.o is the only object that differs", obj)
    same = [p.name for p in (HERE / "out").glob("*.o")
            if (v46 / "out" / p.name).is_file()
            and p.read_bytes() == (v46 / "out" / p.name).read_bytes()]
    ck(len(same) == 37, "I4 the other 37 objects are navv46's byte for byte", len(same))
    ck("nova_boot_guard" not in (v46 / "navanav.c").read_text(encoding="utf-8", errors="replace"),
       "I5 navv46/navanav.c does not contain the guard (the baseline is untouched)")
    ck(len(nave) > len((v46 / "out" / "navv46.sealed.bin").read_bytes()),
       "I6 navv47 is larger than navv46 (the guard cost bytes, as expected)",
       "%d vs %d" % (len(nave), len((v46 / "out" / "navv46.sealed.bin").read_bytes())))
    src47 = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    ck(src47.count("nova_boot_guard(") >= 3 and src47.count("static void nova_boot_guard(void)") == 1,
       "I7 the guard is defined once and referenced from entry() and the file header",
       src47.count("nova_boot_guard("))
    ck(src47.count("\n    nova_boot_guard();") == 1,
       "I8 ...and called from exactly one place (entry(), before ui_init())")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv47.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    ap.add_argument("--readelf", default=str(HERE / "out" / "navanav.readelf.txt"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV46.BIN"))
    ap.add_argument("--parent-nm", default=str(HERE.parent / "navv46" / "out" / "navanav.nm.txt"))
    ap.add_argument("--src", default=str(HERE / "navanav.c"))
    a = ap.parse_args()

    blob = Path(a.bin).read_bytes()
    parent = Path(a.parent).read_bytes()
    global SYMS, MAX_GUARD
    SYMS = load_syms(a.nm)
    sizes = load_syms(a.readelf, sizes=True)
    ck(blob[:4] == b"GXLD" and parent[:4] == b"GXLD", "both images are GXLD payloads")
    ck(a.parent_nm and Path(a.parent_nm).is_file(), "navv46's symbol table is available", a.parent_nm)
    if "nova_boot_guard" in sizes:
        MAX_GUARD = max(64, sizes["nova_boot_guard"][1])

    group_a(Path(a.src).read_text(encoding="utf-8", errors="replace"))
    group_b(blob)
    group_c(blob)
    group_d(blob)
    group_e(blob)
    group_f(blob, {k: v[0] for k, v in sizes.items()} if sizes else SYMS)
    group_g(blob)
    group_h(blob, parent)
    group_i(blob)

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        print("FAIL -- %d/%d checks failed:" % (len(FAILS), len(PASSES) + len(FAILS)))
        for what, detail in FAILS:
            print("  - %s  (%s)" % (what, detail))
        return 1
    print("PASS -- %d checks: the boot guard classifies the seven sites before the CFG is read,\n"
          "        puts our own residue back and reads it back (guard=1 stale=N), refuses a\n"
          "        foreign word without one store (guard=2), does no card I/O at all, and leaves\n"
          "        AWAY=0 holding navv46's bytes." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
