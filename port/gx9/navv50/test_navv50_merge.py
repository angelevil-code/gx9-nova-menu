#!/usr/bin/env python3
"""test_navv50_merge.py -- navv50 = navv47 (boot guard) + navv49 (RAM boot-attempt fuse), MERGED.

WHAT IS BEING PROVEN HERE (the merge contract, reports/navv50-2026-12-13.md)

  M0  THE MERGE IS REAL AND IS ONLY THE MERGE.  out/navv50.sealed.bin has a valid GX9S trailer;
      the linked image carries BOTH mechanisms (every fuse_* and every guard symbol); the object
      set is navv46's 37 objects + navanav.o (recompiled) + fuse.o (navv49); navv46/47/49 sources
      are untouched; the two branches' integration points are both present in navanav.c.

  M1  THE ORDERING, AS SOURCE ORDER.  In entry():
        fuse_boot(...) + `return (int)V_FUSE`
          < nova_boot_guard()
            < ui_init() < cfg_load()
              < guard refusal (`return (int)V_REFUSE`)
                < fuse_claim(...) < install()
      The four rules of the brief are properties of that order: the gate is the first
      behavioural action; the guard runs before install(); the claim is after the guard AND
      after the guard's refusal; a fused boot returns before the guard is ever called.

  M2  AWAY=0 IS STILL navv46's BYTE FOR BYTE (requirement 1).  Six card shapes, each boot of
      navv50 compared with navv46 on the SAME machine model: framebuffer, log bytes, card file
      set, card I/O counters and the whole-space store audit are identical.  This is also the
      "normal boot adds no card I/O" proof: the claim/prove paths are RAM-only and the guard does
      not touch the card, so the I/O dictionaries are EQUAL (not merely close).

  M3  THE FUSED STATE (requirement 2).  A valid fail=3 record + seven planted residues: entry
      returns V_FUSE, the whole-space store audit is EMPTY, zero tare_tsk calls, zero dly_tsk,
      not one framebuffer byte, no log file, the seven site words are UNCHANGED, and -- measured
      by a read hook -- the guard does not even READ a site (it never ran).  The only card file
      created is a:\\NOVAFUSE.TXT; the record is byte-identical.

  M4  THE INTERACTION (requirement 3).  Seven residues + fail=3 -> the 4th boot FUSES FIRST (no
      guard write, sites still the residues).  Drop a:\\NOVAFUSE.OK -> the 5th boot recovers,
      the guard repairs all seven (guard=1 stale=7), install() sees the RESTORED funnel word
      (sitew=FUNNEL_ORIG) and the flight installs; its own claim is fail=1.

  M5  THE CLAIM IS NOT CHARGED BY A GUARD REFUSAL (requirement 4).  For each of the seven sites,
      a foreign word makes the guard refuse: zero stores, verdict REFUSE, why=0x2A, and the record
      is BYTE-IDENTICAL (fail was 2 before and is 2 after) -- no claim, nothing to roll back.

  M6  THE GUARD STILL REPAIRS (the navv47 half).  Each site, one at a time, planted with OUR
      patch word: guard=1 stale=1, the original is back before the CFG is read, install sees the
      restored funnel word, and the flight lives.

  M7  PROOF CLEARS THE FUSE (requirement 5).  An AWAY=1 flight that lives 30 s and 120 exchanges
      clears fail to 0 (state=PROVEN) and logs fuse=ok; the normal AWAY=0 release proves too; the
      next boot is a normal flight.

  M8  RECOVERY (both documented paths) still works THROUGH the merged order: the token is
      consumed, the chord is honoured, and the recovered boot runs the guard then installs.

  M9  LOG FIELDS.  Both branches' tokens survive: guard=/stale=/gwhy=/gsite=/gsitew= (navv47) and
      fuse_kept/fuse_fail/fuse_try/fuse=ok/fuse=recovered (navv49); a clean AWAY=0 cold-record
      boot prints NONE of them (that is requirement 1's log half), while an AWAY flight prints
      guard=0 stale=0.

usage: python test_navv50_merge.py [--bin out/navv50.sealed.bin] [--parent .../GX9LDR_NAVV46.BIN]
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
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_R0                 # noqa: E402

PASSES, FAILS = [], []


def ck(ok, what, detail=""):
    detail = "" if detail in ("", None) else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


# ------------------------------------------------------------------ the two mechanisms' constants
PAYLOAD_BASE = 0x00A13000
LOADER_MAX = 0x00100000
PROGRAM_LO, PROGRAM_HI = 0x03E80000, 0x047F0000
SLOT_LO, SLOT_HI = 0x009F0000, 0x00B33000

FUSE_MAGIC = 0x3146564E
FUSE_RAM = 0x00B2F000
FUSE_CAN_WIN = 0x00B12000
FUSE_CAN_TAIL = 0x00B2E000
FUSE_CAN_MAGIC = 0x314E5643
FUSE_LIMIT = 3
FUSE_OK_MS = 30000
FUSE_OK_FRAMES = 120
ST_FREE, ST_CLAIMED, ST_PROVEN, ST_FUSED = 0, 1, 2, 3
V_REFUSE, V_HOOKED, V_PROBEONLY, V_UNINSTALL, V_FUSE = 0, 1, 2, 3, 4

TOKEN = b"a:\\NOVAFUSE.OK"
NOTICE = b"a:\\NOVAFUSE.TXT"
LOG_PATH = b"a:\\NOVAHOLD.LOG"
CFG_PATH = b"a:\\NOVAHOLD.CFG"

# the seven sites navv47 guards (address, analysed original) -- the same table the payload uses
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
SITES = [a for _, a, _ in GUARDED]
STUB_SLOT, STUB_SLOT_END = 0x03E9F098, 0x03E9F100
UI_RELAY, UI_RELAY_END = 0x04758020, 0x0475802C
FW = (0x03E00000, 0x06220000)


# ---------------------------------------------------------------------------- branch encoders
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


# the word THIS build writes at each guarded site (the same arithmetic the payload's encoders use)
PATCH = {
    "FUNNEL": bw(ADDR["FUNNEL"], STUB_SLOT),
    "OSD_APPLIER": bw(ADDR["OSD_APPLIER"], STUB_SLOT + 48),
    "MUTE_SITE": 0x47702001,
    "MUTE2_SITE": bw(ADDR["MUTE2_SITE"], STUB_SLOT + 76),
    "LUT_SITE": bl(ADDR["LUT_SITE"], STUB_SLOT + 84),
    "LUT_SITE2": bw(ADDR["LUT_SITE2"], STUB_SLOT + 84),
    "UI_RECV_SITE": bl(ADDR["UI_RECV_SITE"], UI_RELAY),
}


# -------------------------------------------------------------------------------- record helpers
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


# ----------------------------------------------------------------------------------- the machine
def cfg_of(**kw):
    base = dict(AWAY=0, HOOK=1, FRAMES=20, HOLD=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0)
    base.update(kw)
    return T.keyed_cfg(**base)


class Rig:
    """one emulated camera: payload + card + RAM, re-bootable the way the flashed loader re-boots
    it (write the sealed image back at the payload base, zero the boot-relative clock, entry()).
    One unified event list orders the guard's site stores against the flight's first card call."""

    def __init__(self, blob, cfg, files=None, sites=None, record=None):
        self.blob = blob
        self.m = H.Machine(blob, cfg)
        for p, d in (files or {}).items():
            self.m.files[p] = bytearray(d)
        if record is not None:
            self.m.uc.mem_write(FUSE_RAM, record)
        for name, word in (sites or {}).items():
            self.m.uc.mem_write(ADDR[name], struct.pack("<I", word & 0xFFFFFFFF))
        T.write_key(self.m, 0)
        self.m.start_audit()
        self.m.audit = []
        self.m.acre = []
        self.site_reads = []
        self.events = []
        self.dly = 0
        uc = self.m.uc
        for a in SITES:
            uc.hook_add(UC_HOOK_MEM_READ, self._on_read, begin=a, end=a + 3)
        for nm, fa in (("open", T.H.FS_OPEN), ("read", T.H.FS_READ),
                       ("write", T.H.FS_WRITE), ("close", T.H.FS_CLOSE)):
            uc.hook_add(UC_HOOK_CODE, self._on_fs, begin=fa & ~1, end=fa & ~1)
        uc.hook_add(UC_HOOK_CODE, self._on_dly, begin=H.H.DLY_TSK & ~1, end=H.H.DLY_TSK & ~1)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._on_store, begin=FW[0], end=FW[1] - 1)

    def _on_read(self, uc, access, address, size, value, user):
        self.site_reads.append((address, size))
        self.events.append(("read", address, size))

    def _on_fs(self, uc, address, size, user):
        self.events.append(("fs", address & ~1))

    def _on_dly(self, uc, address, size, user):
        self.dly += 1

    def _on_store(self, uc, access, address, size, value, user):
        self.events.append(("store", address, size))

    # ---- execution ---------------------------------------------------------------------------
    def entry(self):
        self.m.uc.mem_write(PAYLOAD_BASE, self.blob)     # what the flashed loader reads back
        self.m.clock = 0
        self.m.error = None
        self.m.audit = []
        self.m.acre = []
        self.site_reads = []
        self.events = []
        self.dly = 0
        self.m.entry()
        if self.m.error:
            raise SystemExit("entry faulted: %s" % self.m.error)
        return self

    def wrapper(self, ms=0):
        if ms:
            self.m.clock += ms
        self.m.wrapper()

    def r0(self):
        return self.m.uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF

    # ---- inspection --------------------------------------------------------------------------
    def log(self):
        return self.m.log()

    def logtext(self):
        return self.m.logtext()

    def u32(self, addr):
        return struct.unpack("<I", bytes(self.m.uc.mem_read(addr, 4)))[0]

    def site_words(self):
        return {n: self.u32(ADDR[n]) for n in NAMES}

    def byte_ok(self):
        return (self.m.uc.mem_read(ADDR["FUNNEL"], 4) ==
                struct.pack("<I", ORIG["FUNNEL"]))

    def outside(self):
        return self.m.outside_payload()

    def fb(self):
        return self.m.rd(H.H.FB_A, 0x384000)

    def first_fs(self):
        for i, ev in enumerate(self.events):
            if ev[0] == "fs":
                return i
        return len(self.events)

    def pre_fs_site_reads(self):
        cut = self.first_fs()
        return [ev for ev in self.events[:cut] if ev[0] == "read"]

    def guard_stores(self):
        cut = self.first_fs()
        return [ev for ev in self.events[:cut] if ev[0] == "store" and ev[1] in SITES]

    def io(self):
        return {p: dict(v) for p, v in self.m.io.items()}

    def files_set(self):
        return sorted(self.m.files)


def toklog(text, key):
    for line in text.splitlines():
        for t in line.split():
            if t.startswith(key + "="):
                return t[len(key) + 1:]
    return None


def iolog(text, key):
    v = toklog(text, key)
    try:
        return int(v, 16) if v and v.startswith("0x") else (int(v) if v is not None else None)
    except ValueError:
        return None


def toklog_last(text, key):
    """the LAST occurrence (the log accumulates one block per boot; the newest block wins)"""
    out = None
    for line in text.splitlines():
        for t in line.split():
            if t.startswith(key + "="):
                out = t[len(key) + 1:]
    return out


def tok_low(text, key):
    v = toklog(text, key)
    return v.lower() if v else v


def tok_low_last(text, key):
    v = toklog_last(text, key)
    return v.lower() if v else v


def last_main(text):
    """the newest boot's main log line (the file accumulates one block per boot)"""
    rows = [ln for ln in text.splitlines() if "verdict=" in ln]
    return rows[-1] if rows else ""


def mask_log(text):
    """the one field that MUST differ between two builds: the image size in gxld=0x..."""
    import re
    return re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", text)


def io_delta(after, before):
    out = {}
    for p in set(after) | set(before):
        a, b = after.get(p, {}), before.get(p, {})
        d = {k: a.get(k, 0) - b.get(k, 0) for k in ("open", "read", "write", "close", "remove")}
        if any(d.values()):
            out[p] = d
    return out


# ============================================================================ M0 build / merge
def group_build(blob, parent):
    print("\nM0 BUILD, PLACEMENT AND THE MERGE ITSELF")
    ck(len(blob) > 0, "M0 the sealed image exists and is non-empty", "%d B" % len(blob))
    gxld = struct.unpack_from("<I", blob, 4)[0]
    ck(gxld > 0x800, "M0 the GXLD size word is plausible", hex(gxld))
    ck(len(blob) == gxld + 40, "M0 the file is the GXLD image + the 40 B GX9S trailer")
    magic, fmt, abi, fw, plen, crc, flags, r0t, r1t = struct.unpack_from("<4sHHIIIIII", blob, gxld)
    ck(magic == b"GX9S", "M0 the trailer magic is GX9S", magic)
    ck(fmt == 1 and abi == 1, "M0 the trailer format/ABI are 1/1", "%d/%d" % (fmt, abi))
    ck(crc == (zlib.crc32(blob[:gxld]) & 0xFFFFFFFF), "M0 the trailer CRC32 covers the image")
    ck(plen == gxld and fw == 0x0151 and flags & 1 == 1 and r0t == 0 and r1t == 0,
       "M0 the trailer length/fw/flags/pad are the navv46 card's", "%d/%s" % (plen, hex(fw)))
    ck(len(blob) > len(parent), "M0 navv50 is larger than navv46 (both mechanisms cost bytes)",
       "%d vs %d" % (len(blob), len(parent)))

    syms = H.load_syms(str(HERE / "out" / "navanav.nm.txt"))
    for name in ("entry", "fuse_boot", "fuse_claim", "fuse_proven", "fuse_tick", "fuse_abort",
                 "fuse_recover", "fuse_notice", "fuse_crc32", "fuse_claim_fail"):
        ck(name in syms, "M0 the linked image carries navv49's %s" % name)
    for name in ("nova_boot_guard", "guard_class", "guard_window", "guard_put", "guard_site",
                 "guard_orig", "guard_patch", "dec_bl", "dec_bw"):
        ck(name in syms, "M0 the linked image carries navv47's %s" % name)
    psyms = H.load_syms(str(HERE.parent / "navv46" / "out" / "navanav.nm.txt"))
    ck("fuse_boot" not in psyms and "nova_boot_guard" not in psyms,
       "M0 navv46's image has NEITHER mechanism (the baseline is clean)")
    ck("fuse_boot" not in H.load_syms(str(HERE.parent / "navv47" / "out" / "navanav.nm.txt")),
       "M0 navv47's image has no fuse (the guard branch is untouched)")

    # object set: navv46's objects + navanav.o + fuse.o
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
    ck(diff == ["navanav.o"], "M0 the only SHARED object that differs from navv46 is navanav.o", str(diff))
    ck(new == ["fuse.o"], "M0 the only NEW object is fuse.o (navv49's module)", str(new))
    ck(same >= 35, "M0 every other object is navv46's, byte for byte", "%d identical" % same)

    # .bss stays below both canaries and the record (navv49's link-time asserts, re-read)
    bss_end = syms.get("__bss_end") or syms.get("_end")
    ck(bss_end is not None and bss_end <= FUSE_CAN_TAIL, "M0 .bss ends below canary B", hex(bss_end or 0))
    ck(bss_end is not None and bss_end < FUSE_RAM, "M0 .bss ends below the record")
    ck(FUSE_RAM >= PAYLOAD_BASE + LOADER_MAX, "M0 the record is above the loader's 1 MiB read window")
    ck(FUSE_RAM + 32 <= SLOT_HI, "M0 the record is inside the payload slot")
    ck(not (PROGRAM_LO <= FUSE_RAM < PROGRAM_HI), "M0 the record is outside the program segment")

    # the baseline trees are untouched by the merge
    src46 = (HERE.parent / "navv46" / "navanav.c").read_text(encoding="utf-8", errors="replace")
    src47 = (HERE.parent / "navv47" / "navanav.c").read_text(encoding="utf-8", errors="replace")
    src49 = (HERE.parent / "navv49" / "navanav.c").read_text(encoding="utf-8", errors="replace")
    ck("fuse_boot" not in src46 and "nova_boot_guard" not in src46,
       "M0 navv46/navanav.c has neither mechanism (the baseline was not edited)")
    ck("fuse_boot" not in src47, "M0 navv47/navanav.c has no fuse call (the branch was not edited)")
    ck("nova_boot_guard" not in src49, "M0 navv49/navanav.c has no guard (the branch was not edited)")
    ck("fuse_boot" in src49 and "NOVAFUSE.TXT" in src49,
       "M0 navv49's own source really is the fuse branch")
    ck("nova_boot_guard" in src47 and "guard_class" in src47,
       "M0 navv47's own source really is the guard branch")
    # the merge tree contains BOTH branches' additions
    src = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    ck("navv50 = navv47 + navv49, MERGED" in src, "M0 the merged source explains the merge")
    for s in ("fuse_boot(&g_fuse)", "fuse_recover(&g_fuse)", "fuse_claim(&g_fuse, st.t0)",
              "fuse_abort(&g_fuse)", "fuse_tick(st.armed, st.frames, st.last_hook)",
              "fuse_proven()", "fuse_notice(&g_fuse)", "nova_boot_guard()", "guard_class("):
        ck(s in src, "M0 the merged navanav.c integrates %s" % s)
    b50 = (HERE / "build50.sh").read_text(encoding="utf-8")
    ck("fuse.c" in b50 and "navanav.c" in b50, "M0 build50 recompiles both merged sources")
    ck("-u nova_boot_guard" in b50 and "-u guard_class" in b50,
       "M0 build50 keeps the guard symbols alive (the suites call them)")
    ld = (HERE / "navanav.ld").read_text(encoding="utf-8")
    ck("0x00B10000" in ld and "0x00B2E000" in ld,
       "M0 the linker script still pins .bss clear of navv49's canaries (0xB10000/0xB2E000)")
    ck("ASSERT(_end <= 0x00B10000" in ld and "ASSERT(_end <= 0x00B2E000" in ld,
       "M0 both link-time asserts are still ASSERT lines")


# ========================================================================= M1 ordering (source)
def group_order():
    print("\nM1 THE MERGED ORDER, AS SOURCE ORDER")
    src = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    i_entry = src.index("int entry(u32 status)")
    e = src[i_entry:]
    i_fuse_boot = e.index("fuse_boot(&g_fuse);")
    i_fuse_ret = e.index("return (int)V_FUSE;")
    i_guard = e.index("nova_boot_guard();")
    i_ui = e.index("ui_init();")
    i_cfg = e.index("cfg_load();")
    i_refuse = e.index("if (st.guard == GUARD_REFUSE && cfg.hook) {")
    i_claim = e.index("(void)fuse_claim(&g_fuse, st.t0);")
    i_install = e.index("iw = install();")
    ck(i_fuse_boot > 0, "M1 entry() calls fuse_boot()")
    ck(i_fuse_ret > i_fuse_boot, "M1 the fused return follows the gate read")
    ck(i_fuse_ret < i_guard, "M1 RULE 1+5: the fused return is BEFORE the guard -- a fused boot never runs it")
    ck(i_guard > i_fuse_ret and i_guard < i_ui, "M1 RULE 2: the guard runs after the gate and before ui_init()")
    ck(i_guard < i_cfg, "M1 RULE 2: the guard runs before cfg_load() -- before the card's first read")
    ck(i_refuse > i_cfg, "M1 the guard refusal happens after the card is read (it reports why= and guard=)")
    ck(i_refuse < i_claim, "M1 RULE 3: the guard refusal returns BEFORE the claim")
    ck(i_claim < i_install, "M1 RULE 3: the claim is immediately before install()")
    ck(i_refuse < i_install, "M1 RULE 3: the refusal can never reach install()")
    pre = e[:i_fuse_boot]
    ck("gx9_code_write(" not in pre, "M1 no firmware write precedes the fuse gate in entry()")
    ck("cfg_load();" not in pre and "p_file_" not in pre,
       "M1 no card read/write precedes the fuse gate inside entry()")
    pre_g = e[:i_guard]
    ck("gx9_code_write(" not in pre_g, "M1 no firmware write precedes the guard in entry()")
    ck("cfg_load();" not in pre_g, "M1 the CFG is not read before the guard")
    ck("log_entry();" not in pre_g, "M1 no log write precedes the guard")
    # the refusal's body: it logs, returns, does not touch the fuse or install
    body = e[i_refuse:e.index("/* navv15: THE GATES.")]
    ck("log_entry();" in body and "return (int)V_REFUSE;" in body,
       "M1 the guard refusal logs and returns V_REFUSE")
    ck("fuse_claim" not in body and "fuse_abort" not in body,
       "M1 ... and it performs NO fuse claim/abort (nothing was claimed)")
    # the two-phase guard: classification writes nothing
    gp = src[src.index("static u32 guard_class(u32 site, u32 orig, u32 patch)"):]
    gp = gp[:gp.index("\n}\n") + 3]
    ck("gx9_code_write(" not in gp, "M1 guard_class() is READ-ONLY -- a refusal cannot have written")
    gb = src[src.index("static void nova_boot_guard(void)"):]
    gb = gb[:gb.index("\n}\n") + 3]
    ck(gb.count("guard_put(") == 1, "M1 phase 2 calls guard_put() from exactly one place")
    ck("for (i = 0; i < GUARD_N; i++)" in gb, "M1 the guard loops the seven sites")
    ck("WHY_GUARD_SITE  0x2Au" in src and "WHY_GUARD_RB    0x2Bu" in src,
       "M1 the two guard refusal codes are 0x2A/0x2B")


# ============================================================ M2 AWAY=0 == navv46, byte for byte
SCENARIOS = [
    ("default", dict()),
    ("HOOK=0 probe-only", dict(HOOK=0)),
    ("DRAW=0", dict(DRAW=0)),
    ("PAGE=2 SEL=1", dict(PAGE=2, SEL=1)),
    ("MUTEKEY=2", dict(MUTEKEY=2)),
    ("OSDOFF=1", dict(OSDOFF=1)),
]


def group_equiv(blob, parent):
    print("\nM2 AWAY=0 IS STILL navv46's BYTE FOR BYTE (six card shapes)")
    for label, kw in SCENARIOS:
        cfg = cfg_of(**kw)
        a = Rig(blob, cfg)
        b = Rig(parent, cfg)
        a.entry()
        b.entry()
        fa, fb = a.fb(), b.fb()          # read each framebuffer ONCE (3.6 MB; never in a loop)
        ndiff = sum(1 for i in range(0, len(fa), 4) if fa[i:i + 4] != fb[i:i + 4])
        ck(fa == fb, "M2 %s: the framebuffer is byte-identical to navv46" % label,
           "%d px words differ" % ndiff)
        ck(mask_log(a.logtext()) == mask_log(b.logtext()),
           "M2 %s: the log is byte-identical to navv46 (gxld= masked: that field is the image size)"
           % label, (a.logtext().splitlines() or [""])[0][:90])
        ck(a.files_set() == b.files_set(), "M2 %s: the card file set is identical" % label,
           str(sorted(set(a.files_set()) ^ set(b.files_set()))))
        ck(a.io() == b.io(), "M2 %s: the card I/O counters are identical -- the claim adds NO card I/O"
           % label, str({k: v for k, v in a.io().items() if b.io().get(k) != v}))
        oa = [(x[0], x[1]) for x in a.outside()]
        ob = [(x[0], x[1]) for x in b.outside()]
        ck(oa == ob, "M2 %s: the whole-space store audit is identical (address+size; PC is code layout)"
           % label, "%d vs %d stores" % (len(oa), len(ob)))
        ck(a.u32(ADDR["FUNNEL"]) == b.u32(ADDR["FUNNEL"]),
           "M2 %s: the funnel word is identical" % label)
        ck(toklog(a.logtext(), "guard") is None and toklog(a.logtext(), "stale") is None,
           "M2 %s: no guard= token on a clean AWAY=0 flight (navv46's bytes)" % label)
        ck("fuse_kept" not in a.logtext() and "fuse_fail" not in a.logtext()
           and toklog(a.logtext(), "fuse") is None,
           "M2 %s: no fuse_* token on a cold-record AWAY=0 flight" % label)
        # a normal boot performs no fuse card I/O at all
        ck(TOKEN not in a.io() and NOTICE not in a.io(),
           "M2 %s: a normal boot never opens NOVAFUSE.OK/TXT" % label)
        # the guard read the seven sites before the CFG was opened; it wrote nothing before it
        ck(len(a.pre_fs_site_reads()) == 7,
           "M2 %s: the guard READ all seven sites before the first card call" % label,
           len(a.pre_fs_site_reads()))
        ck(not a.guard_stores(), "M2 %s: the guard wrote NO site on a clean card" % label)


def group_equiv_foreign(blob, parent):
    """the ONE deliberate divergence: a foreign funnel word is refused by the guard, earlier than
    navv46's idgate gate.  Same verdict, same bytes; only the log text differs -- navv47's R4."""
    print("\nM2b THE ONE DELIBERATE DIVERGENCE: a foreign funnel word is refused EARLIER")
    cfg = cfg_of()
    foreign = 0x11111111
    a = Rig(blob, cfg, sites={"FUNNEL": foreign})
    b = Rig(parent, cfg, sites={"FUNNEL": foreign})
    a.entry()
    b.entry()
    ck(a.r0() == V_REFUSE, "M2b navv50 returns REFUSE for the foreign funnel word", a.r0())
    ck(b.r0() == V_REFUSE, "M2b navv46 returns REFUSE too (the verdict is unchanged)", b.r0())
    ck(not a.outside(), "M2b navv50 refuses with ZERO CPU stores (the guard's phase 1)")
    ck(a.u32(ADDR["FUNNEL"]) == foreign, "M2b navv50 leaves the foreign word untouched")
    ck(toklog(a.logtext(), "guard") == "2" and tok_low(a.logtext(), "why") == "0x0000002a",
       "M2b navv50's log says guard=2 why=0x2A", str(toklog(a.logtext(), "why")))
    ck(tok_low(a.logtext(), "gsite") == "0x0480a442", "M2b ... naming the funnel site",
       str(toklog(a.logtext(), "gsite")))
    ck(a.log() != b.log(), "M2b the log TEXT differs by design (navv47's R4, the earlier refusal)")
    ck(a.u32(ADDR["FUNNEL"]) == b.u32(ADDR["FUNNEL"]),
       "M2b but the camera's bytes are identical to navv46's")


# ================================================================================= M3 fused state
def group_fused(blob):
    print("\nM3 THE FUSED STATE: nothing installs, nothing is written, the guard never runs")
    for label, cfg, sites, files in (
        ("AWAY=0 clean card", cfg_of(), None, None),
        ("AWAY=1 delivery card", cfg_of(AWAY=1), None, None),
        ("heavy card + 7 residues", cfg_of(OSDOFF=1, MUTEKEY=2, LUTHOOK=1),
         {n: PATCH[n] for n in NAMES}, None),
    ):
        before_fb = None
        rig = Rig(blob, cfg, files=files, sites=sites,
                  record=rec_pack(3, total=3, seq=7, state=ST_FUSED))
        before_fb_a = rig.m.rd(H.H.FB_A, 0x384000)
        before_fb_b = rig.m.rd(H.H.FB_B, 0x384000)
        before_rec = rec_read(rig.m)
        before_sites = rig.site_words() if sites else {n: ORIG[n] for n in NAMES}
        rig.entry()
        r = rec_read(rig.m)
        ck(rig.r0() == V_FUSE, "M3 %s: entry returns V_FUSE (4)" % label, rig.r0())
        ck(len(rig.m.audit) == 0, "M3 %s: the whole-space store audit is EMPTY" % label,
           "%d stores" % len(rig.m.audit))
        ck(len(rig.m.acre) == 0, "M3 %s: zero tare_tsk calls (no task)" % label)
        ck(rig.dly == 0, "M3 %s: zero dly_tsk calls (it cannot park anything)" % label)
        ck(rig.m.rd(H.H.FB_A, 0x384000) == before_fb_a and
           rig.m.rd(H.H.FB_B, 0x384000) == before_fb_b,
           "M3 %s: not one framebuffer byte changed (no paint)" % label)
        ck(rig.site_words() == before_sites, "M3 %s: the seven site words are unchanged" % label)
        ck(len(rig.site_reads) == 0, "M3 %s: the guard did not even READ a site -- it never ran" % label,
           len(rig.site_reads))
        ck(LOG_PATH not in rig.m.files, "M3 %s: no log file was written (the return precedes log_entry)" % label)
        ck(NOTICE in rig.m.files, "M3 %s: the one notice a:\\NOVAFUSE.TXT was written" % label)
        notice = bytes(rig.m.files[NOTICE])
        ck(b"FUSE n=3/3" in notice and b"NOVAFUSE.OK" in notice,
           "M3 %s: the notice names 3/3 and the recovery token" % label)
        ck(r["raw"] == before_rec["raw"], "M3 %s: the record is byte-identical (a fused boot does not touch it)"
           % label)
        ck(set(rig.m.files) - {NOTICE} == set(files or {}) | {CFG_PATH},
           "M3 %s: the ONLY new card file is the notice" % label,
           str(sorted(set(rig.m.files))))
        # a second fused boot is idempotent: identical notice means no write at all
        before_notice = bytes(rig.m.files[NOTICE])
        before_io = rig.io()
        rig.entry()
        ck(bytes(rig.m.files[NOTICE]) == before_notice,
           "M3 %s: the second fused boot leaves the notice unchanged" % label)
        delta = io_delta(rig.io(), before_io)
        ck(all(v.get("write", 0) == 0 for v in delta.values()) if delta else True,
           "M3 %s: ... and with an identical notice it performs no write at all" % label, str(delta))
        ck(rig.r0() == V_FUSE and len(rig.m.audit) == 0,
           "M3 %s: the second fused boot is still zero-store V_FUSE" % label)


# ============================================================================== M4 interaction
def group_interaction(blob):
    print("\nM4 THE INTERACTION: 7 residues + 3 failures -> 4th FUSES FIRST, then the token repairs")
    residues = {n: PATCH[n] for n in NAMES}
    rig = Rig(blob, cfg_of(), sites=residues, record=rec_pack(3, total=3, seq=7, state=ST_FUSED))
    rig.entry()
    ck(rig.r0() == V_FUSE, "M4 boot 4 returns V_FUSE, not HOOKED", rig.r0())
    ck(rig.site_words() == residues, "M4 boot 4 left all seven residues in place: the guard did NOT run")
    ck(len(rig.m.audit) == 0, "M4 boot 4 wrote ZERO firmware bytes", len(rig.m.audit))
    ck(len(rig.m.acre) == 0 and rig.dly == 0, "M4 boot 4 created no task and parked nothing")
    ck(len(rig.site_reads) == 0, "M4 boot 4 never read a site (the gate returned before the guard)")

    # the operator drops the token: the 5th boot must recover, REPAIR ALL SEVEN, then install
    notice_before = bytes(rig.m.files[NOTICE])
    rig.m.files[TOKEN] = bytearray(b"recover")
    rig.entry()
    words = rig.site_words()
    ck(rig.r0() == V_HOOKED, "M4 boot 5 installs (V_HOOKED) after the token cleared the fuse", rig.r0())
    ck(toklog(rig.logtext(), "guard") == "1", "M4 boot 5 logs guard=1",
       toklog(rig.logtext(), "guard"))
    ck(toklog(rig.logtext(), "stale") == "7", "M4 boot 5 logs stale=7 (all seven repaired)",
       toklog(rig.logtext(), "stale"))
    ck(toklog(rig.logtext(), "gwhy") is None and toklog(rig.logtext(), "gsite") is None,
       "M4 a repair is not a refusal: no gwhy=/gsite=")
    ck(tok_low(rig.logtext(), "sitew") == "0x%08x" % ORIG["FUNNEL"],
       "M4 install() saw the RESTORED funnel word (sitew=0xB5704A40)",
       toklog(rig.logtext(), "sitew"))
    ck(words["FUNNEL"] == PATCH["FUNNEL"],
       "M4 install() patched the funnel again after the repair", hex(words["FUNNEL"]))
    for n in NAMES[1:]:
        ck(words[n] == ORIG[n], "M4 %s is back to its analysed original" % n, hex(words[n]))
    repaired = {ev[1] for ev in rig.events if ev[0] == "store" and ev[1] in SITES}
    ck(repaired == set(SITES),
       "M4 all seven sites were repaired, and install re-patched the funnel", sorted(repaired))
    ck(len(rig.m.audit) > 7, "M4 the flight really wrote firmware (guard 7 + install)", len(rig.m.audit))
    ck(bytes(rig.m.files[TOKEN]) == b"", "M4 the token was consumed (truncated to 0 B)")
    ck(toklog(rig.logtext(), "fuse") == "recovered", "M4 the log says fuse=recovered",
       toklog(rig.logtext(), "fuse"))
    r = rec_read(rig.m)
    ck(r["crc_ok"] and r["fail"] == 1 and r["state"] == ST_CLAIMED,
       "M4 boot 5's own claim is fail=1 -- the recovery cleared the counter, then this flight claimed",
       "fail=%d state=%d" % (r["fail"], r["state"]))
    ck(bytes(rig.m.files[NOTICE]) == notice_before,
       "M4 boot 5 did not rewrite the notice (it is not fused)")
    # liveness: it really flies (frames advance)
    for _ in range(5):
        rig.wrapper(300)
    ck(toklog(rig.logtext(), "frames") is not None,
       "M4 boot 5 produced a log line with frames=", toklog(rig.logtext(), "frames"))
    # the next boot is a normal guard=0 flight
    rig.entry()
    ck(rig.r0() == V_HOOKED, "M4 boot 6 flies normally (the repaired camera boots)")
    ck(toklog_last(rig.logtext(), "guard") == "1" and toklog_last(rig.logtext(), "stale") == "1",
       "M4 boot 6 repairs the ONE funnel patch boot 5 left behind (a reset leaves it in RAM)",
       "%s/%s" % (toklog_last(rig.logtext(), "guard"), toklog_last(rig.logtext(), "stale")))
    ck(tok_low_last(rig.logtext(), "sitew") == "0x%08x" % ORIG["FUNNEL"],
       "M4 boot 6's install saw the restored funnel word again",
       toklog_last(rig.logtext(), "sitew"))
    ck(rec_read(rig.m)["fail"] == 2, "M4 boot 6's claim is fail=2", rec_read(rig.m)["fail"])


# ================================================================= M5 guard refusal never claims
def group_refusal(blob):
    print("\nM5 A GUARD REFUSAL IS NOT AN UNPROVEN BOOT: zero writes, fail NOT charged")
    rec = rec_pack(2, total=2, seq=5, state=ST_CLAIMED)
    for name in NAMES:
        rig = Rig(blob, cfg_of(), sites={name: 0x11111111}, record=rec)
        before = rec_read(rig.m)
        rig.entry()
        ck(rig.r0() == V_REFUSE, "M5 %s: a foreign word refuses the flight (V_REFUSE)" % name, rig.r0())
        ck(len(rig.m.audit) == 0, "M5 %s: the refusal wrote ZERO firmware bytes" % name,
           len(rig.m.audit))
        ck(rig.site_words()[name] == 0x11111111, "M5 %s: the foreign word is untouched" % name)
        ck(toklog(rig.logtext(), "guard") == "2" and toklog(rig.logtext(), "stale") == "0",
           "M5 %s: log guard=2 stale=0" % name)
        ck(tok_low(rig.logtext(), "gwhy") == "0x0000002a", "M5 %s: gwhy=0x2A (foreign)" % name,
           toklog(rig.logtext(), "gwhy"))
        ck(tok_low(rig.logtext(), "gsite") == "0x%08x" % ADDR[name], "M5 %s: gsite names the site" % name,
           toklog(rig.logtext(), "gsite"))
        ck(tok_low(rig.logtext(), "gsitew") == "0x11111111", "M5 %s: gsitew is the foreign word" % name)
        after = rec_read(rig.m)
        ck(after["raw"] == rec,
           "M5 %s: the record is BYTE-IDENTICAL -- the refusal never charged the fuse" % name,
           "fail %d->%d" % (before["fail"], after["fail"]))
        ck(toklog(rig.logtext(), "refuse") is None,
           "M5 %s: no refuse= token on a default card (navv46 prints it only for gate cards)" % name)

    # a gate-configured card names the guard in refuse= too (the shared refusal spelling)
    rig = Rig(blob, cfg_of(IDGATE=1), sites={"OSD_APPLIER": 0x11111111}, record=rec)
    rig.entry()
    ck(rig.r0() == V_REFUSE and toklog(rig.logtext(), "refuse") == "guard",
       "M5 a card that asks for a gate also sees refuse=guard", toklog(rig.logtext(), "refuse"))

    # repeated refusals can never fuse: fail stays 2 forever
    rig = Rig(blob, cfg_of(), sites={"FUNNEL": 0x11111111}, record=rec)
    for i in range(3):
        rig.entry()
    ck(rec_read(rig.m)["fail"] == 2,
       "M5 three more refusals do not advance fail (a refusing camera cannot fuse itself)",
       rec_read(rig.m)["fail"])
    ck(NOTICE not in rig.m.files, "M5 ... and no fuse notice was ever written")

    # HOOK=0: the read-only card is allowed through, the guard still reports the foreign word
    rig = Rig(blob, cfg_of(HOOK=0), sites={"OSD_APPLIER": 0x11111111}, record=rec)
    rig.entry()
    ck(rig.r0() == V_PROBEONLY, "M5 a HOOK=0 card with a foreign word still runs read-only", rig.r0())
    ck(toklog(rig.logtext(), "guard") == "2", "M5 ... and its log carries guard=2 (the evidence)")
    ck(rec_read(rig.m)["raw"] == rec,
       "M5 a HOOK=0 flight never claims the fuse (no install, no point of no return)")
    ck(len(rig.m.audit) == 0, "M5 ... and writes nothing")

    # UNINSTALL card: allowed through; only puts OUR bytes back, never the foreign one
    rig = Rig(blob, cfg_of(UNINSTALL=1), sites={"LUT_SITE": 0x11111111}, record=rec)
    rig.entry()
    ck(rig.r0() == V_UNINSTALL, "M5 an UNINSTALL card with a foreign word is still allowed", rig.r0())
    ck(toklog(rig.logtext(), "guard") == "2", "M5 the UNINSTALL log carries the guard's finding")
    ck(rig.site_words()["LUT_SITE"] == 0x11111111,
       "M5 the UNINSTALL card never writes the foreign word")


# =============================================================================== M6 guard repair
def group_repair(blob):
    print("\nM6 THE GUARD STILL REPAIRS, SITE BY SITE (navv47's half through the merge)")
    for name in NAMES:
        rig = Rig(blob, cfg_of(), sites={name: PATCH[name]}, record=rec_pack(0, total=0, seq=0,
                                                                             state=ST_PROVEN))
        rig.entry()
        ck(toklog(rig.logtext(), "guard") == "1", "M6 %s: guard=1" % name)
        ck(toklog(rig.logtext(), "stale") == "1", "M6 %s: stale=1" % name)
        ck(any(ev[0] == "store" and ev[1] == ADDR[name] for ev in rig.events),
           "M6 %s: the guard stored the restored bytes at this site" % name)
        if name == "FUNNEL":
            ck(tok_low(rig.logtext(), "sitew") == "0x%08x" % ORIG[name],
               "M6 FUNNEL: install saw the restored word (sitew=0xB5704A40)")
        else:
            ck(rig.site_words()[name] == ORIG[name], "M6 %s: back to the analysed original" % name)
        ck(rig.r0() == V_HOOKED, "M6 %s: the flight installs after the repair" % name)
    # an older build's residue: a B.W into our window at an offset no current build writes
    rig = Rig(blob, cfg_of(), sites={"FUNNEL": bw(ADDR["FUNNEL"], STUB_SLOT + 8)})
    rig.entry()
    ck(toklog(rig.logtext(), "guard") == "1" and rig.site_words()["FUNNEL"] == PATCH["FUNNEL"],
       "M6 an OLDER build's B.W into our window is repaired too (navv47's second ownership limb)")
    # a B.W OUTSIDE both windows is somebody else's
    rig = Rig(blob, cfg_of(), sites={"FUNNEL": bw(ADDR["FUNNEL"], 0x04000000)})
    rig.entry()
    ck(toklog(rig.logtext(), "guard") == "2" and len(rig.m.audit) == 0,
       "M6 a B.W OUTSIDE our two windows is refused, zero writes")


# ================================================================================== M7 the proof
def group_proof(blob):
    print("\nM7 PROOF CLEARS THE FUSE: 30 s AND 120 exchanges, or the normal release")
    rig = Rig(blob, cfg_of(AWAY=1), record=rec_pack(2, total=2, seq=4, state=ST_CLAIMED))
    rig.entry()
    ck(rec_read(rig.m)["fail"] == 3, "M7 the boot claims fail=3 (2 inherited + this one)",
       rec_read(rig.m)["fail"])
    for _ in range(FUSE_OK_FRAMES - 1):
        rig.wrapper(300)
    ck(rec_read(rig.m)["state"] == ST_CLAIMED, "M7 119 exchanges over 35 s is NOT enough")
    rig.wrapper(300)
    ck(rec_read(rig.m)["state"] == ST_CLAIMED, "M7 the 120th exchange's own tick is still unproven")
    rig.wrapper(300)
    r = rec_read(rig.m)
    ck(r["state"] == ST_PROVEN and r["fail"] == 0 and r["crc_ok"],
       "M7 the next tick sees 120 completed exchanges past 30 s and PROVES the flight",
       "state=%d fail=%d" % (r["state"], r["fail"]))
    seq = r["seq"]
    rig.wrapper(300)
    ck(rec_read(rig.m)["seq"] == seq, "M7 the proof is one-shot (later exchanges do not rewrite)")
    while "fuse=ok" not in rig.logtext() and rig.m.clock < 300000:
        rig.wrapper(300)
    ck("fuse=ok" in rig.logtext(), "M7 the liveness proof is logged as fuse=ok")
    # the next boot is a normal flight, and the positive proof tokens read correctly.  An AWAY
    # flight rotates its log file by the card's boot counter (navv37): boot 2 writes NOVAHOL1.LOG.
    rig.entry()
    ck(rig.r0() == V_HOOKED and rec_read(rig.m)["fail"] == 1,
       "M7 after the proof the next boot simply flies (its own claim is fail=1)")
    slot1 = bytes(rig.m.files.get(b"a:\\NOVAHOL1.LOG", b"")).decode("latin-1", "replace")
    last = last_main(slot1)
    ck("fuse_kept" in last and "fuse_fail" not in last and toklog_last(last, "fuse") is None,
       "M7 ... and its NEWEST log block has fuse_kept and no fuse_fail",
       [w for w in last.split() if w.startswith("fuse")][:4])
    g, st = toklog_last(last, "guard"), toklog_last(last, "stale")
    ck(g == "1" and st is not None and int(st) >= 1,
       "M7 ... and the new AWAY block repairs what the proven flight left in RAM (guard=1 stale=%s)"
       % st, "guard=%s stale=%s" % (g, st))
    ck(toklog_last(last, "sitew") == "0x%08X" % ORIG["FUNNEL"],
       "M7 ... install() then saw the restored funnel word (sitew=0xB5704A40)",
       toklog_last(last, "sitew"))

    # the normal AWAY=0 release proves immediately (navv49's release hook)
    rig = Rig(blob, cfg_of(), record=rec_pack(2, total=2, seq=4, state=ST_CLAIMED))
    rig.entry()
    for _ in range(70):
        rig.wrapper(300)
    r = rec_read(rig.m)
    ck(r["state"] == ST_PROVEN and r["fail"] == 0,
       "M7 an AWAY=0 flight that reaches its normal release is PROVEN",
       "state=%d" % r["state"])
    ck("when=final" in rig.logtext(), "M7 ... and the release really happened (when=final)")
    ck("fuse=ok" not in rig.logtext(),
       "M7 ... but no fuse=ok token (the release log stays navv46's byte for byte)")


# ================================================================================= M8 recovery
def group_recovery(blob):
    print("\nM8 RECOVERY THROUGH THE MERGED ORDER (token and Fn2+SET)")
    fused = rec_pack(3, total=3, seq=9, state=ST_FUSED)
    rig = Rig(blob, cfg_of(), files={TOKEN: b"recover"}, record=fused)
    rig.entry()
    ck(rig.r0() == V_HOOKED, "M8 the token clears the fuse and the boot installs", rig.r0())
    ck(bytes(rig.m.files[TOKEN]) == b"", "M8 the token is consumed")
    ck(toklog(rig.logtext(), "fuse") == "recovered", "M8 the log says fuse=recovered")
    ck(NOTICE not in rig.m.files, "M8 a recovered boot writes no notice")
    ck(rec_read(rig.m)["fail"] == 1, "M8 the recovered boot claims fail=1", rec_read(rig.m)["fail"])
    ck(toklog(rig.logtext(), "guard") is None,
       "M8 a clean recovered AWAY=0 boot prints no guard= token")
    # Fn2+SET at power-on
    rig = Rig(blob, cfg_of(), record=fused)
    T.write_key(rig.m, 0x1080)
    rig.entry()
    ck(rig.r0() == V_HOOKED, "M8 the Fn2+SET chord clears the fuse", rig.r0())
    ck(toklog(rig.logtext(), "fuse") == "recovered", "M8 the chord's recovery is logged")
    # one key alone does not recover
    for word, label in ((0x1000, "SET alone"), (0x0080, "Fn2 alone")):
        rig = Rig(blob, cfg_of(), record=fused)
        T.write_key(rig.m, word)
        rig.entry()
        ck(rig.r0() == V_FUSE, "M8 %s does NOT recover (the fuse holds)" % label, rig.r0())
    # a fused boot with a token AND a foreign site: recovery runs, then the guard refuses
    rig = Rig(blob, cfg_of(), files={TOKEN: b"ok"}, sites={"UI_RECV_SITE": 0x11111111},
              record=fused)
    rig.entry()
    ck(rig.r0() == V_REFUSE, "M8 token + foreign site: the guard refuses the recovered flight", rig.r0())
    ck(len(rig.m.audit) == 0, "M8 ... with zero stores")
    ck(toklog(rig.logtext(), "guard") == "2", "M8 ... and guard=2 in the log")


# ================================================================================ M9 log fields
def group_log(blob):
    print("\nM9 LOG FIELDS: both branches' tokens survive; a clean AWAY=0 flight prints none")
    src = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    for tok_ in ('" guard="', '" stale="', '" gwhy=0x"', '" gsite=0x"', '" gsitew=0x"',
                 '" fuse_kept"', '" fuse_fail"', '" fuse_try"', '" fuse=recovered"', '" fuse=ok"'):
        ck(tok_ in src, "M9 the merged log emitter contains %s" % tok_)
    # clean AWAY=0: none of them
    rig = Rig(blob, cfg_of())
    rig.entry()
    text = rig.logtext()
    for key in ("guard", "stale", "gwhy", "gsite", "gsitew"):
        ck(toklog(text, key) is None, "M9 a clean AWAY=0 first boot prints no %s" % key)
    for key in ("fuse_kept", "fuse_fail", "fuse_try", "fuse=ok", "fuse=recovered"):
        ck(key not in text, "M9 a clean AWAY=0 first boot prints no %s" % key)
    ck(toklog(text, "fuse") is None, "M9 a clean AWAY=0 first boot prints no fuse= token")
    # AWAY=1 clean: guard=0 stale=0 (the delivery mode always reports the guard ran)
    rig = Rig(blob, cfg_of(AWAY=1))
    rig.entry()
    ck(toklog(rig.logtext(), "guard") == "0", "M9 an AWAY=1 clean flight prints guard=0")
    ck(toklog(rig.logtext(), "stale") == "0", "M9 ... and stale=0")
    ck(toklog(rig.logtext(), "gwhy") is None, "M9 ... but no gwhy= (not a refusal)")
    # a repair + a fuse loop boot: the merged line carries BOTH branches' fields
    rig = Rig(blob, cfg_of(), sites={"MUTE2_SITE": PATCH["MUTE2_SITE"]},
              record=rec_pack(2, total=2, seq=4))
    rig.entry()
    t = rig.logtext()
    ck(toklog(t, "guard") == "1" and toklog(t, "stale") == "1",
       "M9 a repair flight shows guard=1 stale=1")
    ck("fuse_kept2" in t and "fuse_fail2" in t and "fuse_try3" in t,
       "M9 ... and the fuse fields in the SAME line (kept2/fail2/try3)",
       [w for w in t.split() if w.startswith("fuse")][:5])


# ================================================================================ M10 boundaries
def group_edges(blob):
    print("\nM10 EDGE CASES OF THE MERGED ORDER")
    # 1. the fused return is strictly before the guard: no site READ either
    rig = Rig(blob, cfg_of(), record=rec_pack(3, total=3, seq=7, state=ST_FUSED))
    rig.entry()
    ck(rig.r0() == V_FUSE and len(rig.site_reads) == 0,
       "M10 a fused boot performs no site read (the guard never ran)")
    ck(not any(ev[0] == "store" for ev in rig.events),
       "M10 ... and no firmware store at all", str([ev for ev in rig.events if ev[0] == "store"][:3]))
    # 2. the fused notice is the only card write
    ck(NOTICE in rig.m.files and LOG_PATH not in rig.m.files,
       "M10 the only fused card file is NOVAFUSE.TXT")
    ck(list(rig.m.acre) == [], "M10 the fused boot called tare_tsk zero times")
    # 3. a fused boot does not advance the record or the canaries
    before = dict(rec_read(rig.m))
    rig.entry()
    ck(rec_read(rig.m)["raw"] == before["raw"], "M10 a second fused boot leaves the record alone")
    ck(struct.unpack("<I", bytes(rig.m.uc.mem_read(FUSE_CAN_WIN, 4)))[0] == 0
       and struct.unpack("<I", bytes(rig.m.uc.mem_read(FUSE_CAN_TAIL, 4)))[0] == 0,
       "M10 the fused gate never reached the canary pokes (both still zero)")
    # 4. a dirty record (bad CRC) never fuses: the boot installs and repairs the record
    rig = Rig(blob, cfg_of(), record=rec_pack(3, total=3)[:28] + b"\0\0\0\0")
    rig.entry()
    ck(rig.r0() == V_HOOKED and rec_valid(rig.m),
       "M10 a damaged record reads as count 0: the boot installs and repairs it", rig.r0())
    ck(rec_read(rig.m)["fail"] == 1, "M10 ... with a fresh claim of 1")
    # 5. fuse=retired is still navv46's line (no double meaning)
    rig = Rig(blob, cfg_of(FUSE=1))
    rig.entry()
    ck("fuse=retired" in rig.logtext() and "fuse=ok" not in rig.logtext(),
       "M10 an old FUSE=1 card still logs fuse=retired (navv46 semantics)")
    # 6. the guard fields are independent of the fuse fields: a clean recovered boot has
    #    fuse=recovered but no guard= token, and a repair has guard= but no fuse=ok
    rig = Rig(blob, cfg_of(), files={TOKEN: b"x"},
              record=rec_pack(3, total=3, seq=9, state=ST_FUSED))
    rig.entry()
    ck("fuse=recovered" in rig.logtext() and toklog(rig.logtext(), "guard") is None,
       "M10 recovered-clean: fuse=recovered but no guard= token (fields are independent)")


# ========================================================================================== main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv50.sealed.bin"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV46.BIN"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    parent = Path(a.parent).read_bytes()

    group_build(blob, parent)
    group_order()
    group_equiv(blob, parent)
    group_equiv_foreign(blob, parent)
    group_fused(blob)
    group_interaction(blob)
    group_refusal(blob)
    group_repair(blob)
    group_proof(blob)
    group_recovery(blob)
    group_log(blob)
    group_edges(blob)

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        for what, _ in FAILS:
            print("  FAILED: %s" % what)
        return 1
    print("PASS -- navv50 merges the fuse and the boot guard in the enforced order: the gate is")
    print("        first, the guard repairs before the claim, a guard refusal charges nothing,")
    print("        and AWAY=0 is still navv46's bytes with the SAME card I/O counters.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
