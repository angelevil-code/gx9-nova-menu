#!/usr/bin/env python3
"""test_navv8_mutekey.py -- the navv5 MUTEKEY contract, run under unicorn against REAL firmware bytes.

What is being tested
--------------------
MUTEKEY=1 overwrites ONE 4-byte firmware function entry (0x041B4EE4, the key-record publisher) with
`movs r0,#1 ; bx lr`, so the camera stops freezing the display around every key press; MUTEKEY=0
must not touch -- or even read -- that site, and must be navv4 bit for bit.  The only way to prove
that offline is to run the payload's own compiled install()/release() against the real program image
(out/gx9_dec/03_program.bin, base 0x03E80000, planted here by navv4's OsdMachine) and to watch the
site with unicorn's memory hooks.

  T1  MUTEKEY=0 is navv4.  The same CFG run through navv5 and through out/GX9LDR_NAVV4.BIN produces
      the same 0x384000-byte frozen frame, the same 0x400-byte display shadow block, and the same
      value for EVERY log field navv4 writes.  The site is never READ (0 memory reads on its four
      bytes) and never written.  Spelled as `MUTEKEY=0` the only difference is cfg= (+1: one more
      parsed key) and the five new constant fields.
  T2  MUTEKEY=1 replaces the site with 01 20 70 47 and writes nothing else: the write hook over the
      publisher, the caller, the measured key word page and the camera's key-manager page sees byte
      stores at the site's four addresses only (twice: install + release).  Our own key decode is
      unaffected -- the same injected key sequence (NAV moves + SET EDIT + value step + confirm +
      BACK) yields the same selection trace, the same log counters and the same frame as MUTEKEY=0.
      navv6 note: T1's navv4 comparison is limited to everything OUTSIDE page 0's Language row and
      the preview card, and its log comparison ignores the fields the new page model owns (gxld=,
      tw=, val=/fullval= and the band hashes): navv6 deliberately changes that one row, so a
      byte-for-byte claim against navv4 would be false.  T1b compares the explicit-MUTEKEY=0 run
      against THIS binary's MUTEKEY=0 run and keeps the old "cfg= +1 and nothing else" claim
      exactly.
  T3  each of the FOUR ways out of the hold restores the original 4 bytes: HOLD expiry, KEY_BACK,
      frame exhaustion, and the entry() rollback when the front buffer fails the pixel guard.
  T4  refusing to patch: a site word that is not the firmware prologue (mute=0x41), a neighbour that
      is not the analysed continuation (0x42) and a caller that is not `bl site` + `cbz r0` (0x43)
      all leave the bytes EXACTLY as they were -- 0 stores in the whole publisher/caller window --
      and the flight still runs (verdict=HOOKED, page composed, exchanges suppressed).
  T5  MUTEKEY=1 with KEYADDR != 0x062191A8 is refused with mute=0x47 before the site is even read
      (0 reads, 0 writes), and everything else behaves exactly as it does with MUTEKEY=0, including
      our own key decode at the configured word.
  T6  after the release the site reads the original word again (mutel=1, mute=1 = it WAS installed,
      muteq=1, mutest=0xB085B530), a later exchange goes straight through the restored function, and
      a site that somebody else has overwritten is NEVER restored over (mutel=0).

usage: python port/gx9/navv5/test_navv5_mutekey.py [--bin out/GX9LDR_NAVV5.BIN]
                                                    [--navv4 out/GX9LDR_NAVV4.BIN]
                                                    [--readelf port/gx9/navv5/out/navanav.readelf.txt]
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
sys.path.insert(0, str(HERE.parent / "navv4"))            # OsdMachine: real program image + shadow
import test_novanav_keys as T                             # noqa: E402
import test_navv4_osdoff as V4                            # noqa: E402
import v8_harness                                        # noqa: E402,F401  (loader_status)
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE   # noqa: E402

H = T.H
ck = T.ck
kv = T.kv

# --- the site (mute_key.h; out/swallow-study/verify_sites.py K1/K4/K5 re-derive all of it) --------
MUTE_SITE = 0x041B4EE4
MUTE_ORIG = bytes.fromhex("30b585b0")      # push {r4,r5,lr}; sub sp,#0x14
MUTE_PATCH = bytes.fromhex("01207047")     # movs r0,#1; bx lr
MUTE_ORIG_W = 0xB085B530
MUTE_PATCH_W = 0x47702001
MUTE_PREV = 0x041B4EE2
MUTE_NEXT = 0x041B4EE8
MUTE_NEXT2 = 0x041B4EEC
MUTE_TAIL = 0x041B4F16
MUTE_CALLER = 0x041B5CA0
MUTE_CALLER_CBZ = 0x041B5CA4
MUTE_KEYADDR = 0x062191A8

# the windows the write audit watches (mute_key.h: "not the key word, not the key record, not the
# key task, not the busy latch").  All of them are mapped by OsdMachine/the base harness.
FUNC_LO, FUNC_HI = 0x041B4E00, 0x041B4F30          # the publisher itself
CALLER_LO, CALLER_HI = 0x041B5C80, 0x041B5CC0      # its caller (the key task)
KEYPAGE_LO, KEYPAGE_HI = 0x06219000, 0x06219FFF    # the measured key word + key record key+0x50
LATCH_LO, LATCH_HI = 0x05ECA000, 0x05ECBFFF        # the key manager + busy latch 0x05ECAC8C

FRAME = 0x384000                                   # one 720x480x4 framebuffer
M_UP, M_DOWN, M_SET, M_BACK = T.M_UP, T.M_DOWN, T.M_SET, T.M_BACK

NAVV4 = b""
PAYLOAD = b""
SYMS: dict = {}


# --------------------------------------------------------------------------- harness
class MuteMachine(V4.OsdMachine):
    """navv4's OsdMachine (real program image, real display shadow block, key page) plus nothing.

    OsdMachine already plants out/gx9_dec/03_program.bin at 0x03E80000, so 0x041B4EE4 carries the
    firmware's real prologue and neighbours; the payload's own install() reads and (only when it
    accepts) rewrites exactly those bytes."""

    def __init__(self, payload, cfg, **kw):
        super().__init__(payload, cfg, **kw)


def mute_machine(payload, cfg: bytes, **kw) -> MuteMachine:
    m = MuteMachine(payload, cfg, **kw)
    T.write_key(m, 0)
    return m


def boot(m, label="entry") -> MuteMachine:
    m.entry()
    if m.error:
        pc = m.uc.reg_read(31) if False else 0
        raise SystemExit(f"{label}: entry faulted: {m.error}")
    return m


def site_bytes(m) -> bytes:
    return m.rd(MUTE_SITE, 4)


def site_word(m) -> int:
    return m.u32(MUTE_SITE)


def audit(m, begin: int, end: int) -> dict:
    """count every byte the EMULATED code stores in [begin, end] (Python mem_write does not fire)"""
    hits: dict[int, int] = {}

    def on_write(uc, access, address, size, value, user):
        hits[address] = hits.get(address, 0) + 1

    m.uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=begin, end=end)
    return hits


def count_reads_range(m, begin: int, end: int):
    n = [0]

    def on_read(uc, access, address, size, value, user):
        n[0] += 1

    m.uc.hook_add(UC_HOOK_MEM_READ, on_read, begin=begin, end=end)
    return n


def fields_of(log: bytes) -> dict:
    """every key=value token of the card log, as {key: [every value in order]}.  A key that is logged
    twice (sel= appears on the page line and on the nav line) keeps both, so a comparison cannot hide
    a difference behind the first occurrence."""
    out: dict[str, list] = {}
    for line in log.decode("latin-1").splitlines():
        for tok in line.split():
            if "=" not in tok:
                continue
            k, v = tok.split("=", 1)
            if not k or not (k[0].isalpha() or k[0] == "_"):
                continue
            out.setdefault(k, []).append(v)
    return out


MUTE_FIELDS = ("mutereq", "mute", "mutest", "muteq", "mutel")


def mute_log_is_sane(log: bytes, req: int, mute: str, test: str, q: str, l: str) -> bool:
    return (kv(log, "mutereq") == str(req) and kv(log, "mute") == mute
            and kv(log, "mutest") == test and kv(log, "muteq") == q and kv(log, "mutel") == l)


# --------------------------------------------------------------------------- T1
# navv6's page model changed page 0 row 0 (the Language row), so this is the exact set of things
# that may differ from navv4 when MUTEKEY=0.  Everything else -- key decode, selection, counters,
# render paths, release -- must still be navv4's.
MODEL_FIELDS = ("gxld", "tw", "val", "fullval", "pages")
ROW0 = {"x": (12, 480), "y": (86, 172)}
HINT8 = {"x": (0, 720), "y": (444, 480)}      # ui_hints_box(): HINTS_Y0 444, 36 px tall
CLOCK8 = {"x": (640, 712), "y": (4, 36)}      # g_textb_r(&F_MDB, 696, 25, <page index>)
CARD = {"x": (492, 708), "y": (86, 438)}


def t1_mutekey0_is_navv6(payload: bytes, navv4: bytes) -> None:
    print("T1: MUTEKEY=0 is navv6 and, outside the Language row, navv4 -- no site access")
    cfg4 = T.cfgtxt(FRAMES=8, HOLD=0, PROBE=0)          # exactly navv4's CFG vocabulary

    m5 = mute_machine(payload, cfg4)
    m4 = mute_machine(navv4, cfg4)
    nread5 = count_reads_range(m5, MUTE_SITE, MUTE_SITE + 3)
    hits5 = audit(m5, FUNC_LO, FUNC_HI)
    boot(m5, "navv5")
    boot(m4, "navv4")

    # a real key sequence, so the render path and the release path both run
    for kw in (M_DOWN, 0, M_UP, 0, M_SET, 0, M_SET, 0, M_BACK):
        for m in (m5, m4):
            T.write_key(m, kw)
            m.wrapper()
    ck(m5.error is None and m4.error is None, "both flights finished without fault",
       f"{m5.error}/{m4.error}")

    f5, f4 = m5.rd(H.FB_A, FRAME), m4.rd(H.FB_A, FRAME)
    d = T.diff_px(f5, f4)
    # navv8: four documented rectangles differ from navv4's page, not two -- the Language row and
    # its card (navv6), and now the per-mode hint legend + the page position (navv8 H3/M2/M3).
    outside = [(x, y) for (x, y, _, _) in d if not T.inside_any(x, y, [ROW0, CARD, HINT8, CLOCK8])]
    ck(bool(d), f"the frozen frame differs from navv4 only inside the documented rectangles ({len(d)} px)")
    ck(not outside, "every differing pixel is inside row 0 / the card / the hint row / the page slot",
       str(outside[:3]))
    ck(V4.shadow0(m5) == V4.shadow0(m4),
       "the 0x400-byte display shadow block is byte-identical to navv4's", "0x400 B")

    l5, l4 = m5.log(), m4.log()
    ck(bool(l4) and bool(l5), "both flights wrote a card log")
    f5, f4 = fields_of(l5), fields_of(l4)
    # gxld= prints the GXLD size word of the image that is running, so it is the ONE field that must
    # differ (208460 B vs 207472 B: the MUTEKEY code) and it must differ exactly that way.
    size5, size4 = "0x%08X" % len(payload), "0x%08X" % len(navv4)
    ck(f5.get("gxld") == [size5] and f4.get("gxld") == [size4],
       "gxld= is each image's own size word", f"{size5}/{size4}")
    # band0 is an FNV over sampled pixels of band 0, which now holds the page position instead of the
    # literal 21:07 -- so it belongs to the "runtime state that legitimately differs" set.
    model = [k for k in f4
             if k in MODEL_FIELDS or k == "band0" or (k[:1] == "h" and k[1:].isdigit())]
    diff = [(k, f4[k], f5.get(k)) for k in f4
            if k not in model and f5.get(k) != f4[k]]
    ck(not diff, "every log field OUTSIDE the page-model set equals navv4's",
       f"{len(f4)} fields, {len(diff)} differ: {diff[:4]}")
    ck(all(k in f4 for k in ("tw", "pages", "val", "fullval")),
       "the page-model fields are present on both sides (the comparison is not vacuous)")

    ck(nread5[0] == 0, "MUTEKEY=0 never READS the site's four bytes", f"{nread5[0]} reads")
    ck(not hits5, "MUTEKEY=0 never writes into the publisher function", str(sorted(hits5)[:3]))
    ck(site_bytes(m5) == MUTE_ORIG, "the site still holds the firmware prologue 30 b5 85 b0",
       site_bytes(m5).hex())
    ck(all(k in f5 for k in MUTE_FIELDS), "navv5's log carries the five mute fields",
       ",".join(MUTE_FIELDS))
    ck(not any(k in f4 for k in MUTE_FIELDS), "navv4's log has none of them")
    ck(mute_log_is_sane(l5, 0, "0", "0x00000000", "0", "0"),
       "MUTEKEY=0 logs mutereq=0 mute=0 mutest=0x00000000 muteq=0 mutel=0",
       " ".join(f"{k}={kv(l5, k)}" for k in MUTE_FIELDS))

    # and spelled out: MUTEKEY=0 in the CFG is the same flight, plus one parsed CFG key
    print("T1b: an explicit MUTEKEY=0 line changes cfg= by one and nothing else")
    m5b = mute_machine(payload, cfg4 + b"MUTEKEY=0\n")
    boot(m5b, "navv5 MUTEKEY=0")
    for kw in (M_DOWN, 0, M_UP, 0, M_SET, 0, M_SET, 0, M_BACK):
        T.write_key(m5b, kw)
        m5b.wrapper()
    ck(m5b.error is None, "the explicit-MUTEKEY=0 flight finished without fault", m5b.error or "")
    ck(m5b.rd(H.FB_A, FRAME) == m5.rd(H.FB_A, FRAME),
       "its frame is byte-identical to THIS binary's MUTEKEY=0 run")
    ck(V4.shadow0(m5b) == V4.shadow0(m5), "its display shadow block is the same")
    l5b, f5b = m5b.log(), {}
    f5b = fields_of(l5b)
    f5a = fields_of(m5.log())
    diff = [(k, f5a[k], f5b.get(k)) for k in f5a if k != "cfg" and f5b.get(k) != f5a[k]]
    ck(not diff, "... and NOTHING else differs except cfg=", str(diff[:3]))
    ck(int(f5b["cfg"][0]) == int(f5a["cfg"][0]) + 1,
       "cfg= is MUTEKEY=0's + 1 (the MUTEKEY line was parsed)",
       f"{f5a['cfg'][0]} -> {f5b['cfg'][0]}")
    ck(mute_log_is_sane(l5b, 0, "0", "0x00000000", "0", "0"),
       "MUTEKEY=0 logs the five constant fields",
       " ".join(f"{k}={kv(l5b, k)}" for k in MUTE_FIELDS))


# --------------------------------------------------------------------------- T2
def t2_patch_and_decode(payload: bytes) -> None:
    print("T2: MUTEKEY=1 patches the site with 01 20 70 47 and our own key decode is unchanged")
    cfg0 = T.cfgtxt(FRAMES=40, HOLD=0, MUTEKEY=0)
    cfg1 = T.cfgtxt(FRAMES=40, HOLD=0, MUTEKEY=1)

    m0 = mute_machine(payload, cfg0)
    m1 = mute_machine(payload, cfg1)
    # audit every write while MUTEKEY=1: the publisher, its caller, the key word page and the key
    # manager page.  Only the site's four bytes may be stored to, and only by install()/release().
    # (The hooks fill their dicts DURING emulation, so the dicts are kept and merged afterwards.)
    hooksets = [audit(m1, lo, hi) for lo, hi in
                ((FUNC_LO, FUNC_HI), (CALLER_LO, CALLER_HI),
                 (KEYPAGE_LO, KEYPAGE_HI), (LATCH_LO, LATCH_HI))]

    boot(m0, "MUTEKEY=0")
    boot(m1, "MUTEKEY=1")

    ck(m1.error is None, "the MUTEKEY=1 flight installed without fault", m1.error or "")
    ck(site_bytes(m1) == MUTE_PATCH, "the site now reads 01 20 70 47", site_bytes(m1).hex())
    ck(site_word(m1) == MUTE_PATCH_W, "i.e. the word 0x47702001", hex(site_word(m1)))
    ck(site_bytes(m0) == MUTE_ORIG, "the MUTEKEY=0 machine still reads 30 b5 85 b0",
       site_bytes(m0).hex())
    ck(m0.rd(MUTE_PREV, 2) == m1.rd(MUTE_PREV, 2) and m0.u32(MUTE_NEXT) == m1.u32(MUTE_NEXT)
       and m0.u32(MUTE_NEXT2) == m1.u32(MUTE_NEXT2) and m0.u32(MUTE_TAIL) == m1.u32(MUTE_TAIL)
       and m0.u32(MUTE_CALLER) == m1.u32(MUTE_CALLER),
       "every neighbour the install checked is untouched (prev/next/next2/tail/caller)")

    l1 = m1.log()
    ck(mute_log_is_sane(l1, 1, "1", "0xB085B530", "1", "0"),
       "the install log says mutereq=1 mute=1 mutest=0xB085B530 muteq=1 mutel=0",
       " ".join(f"{k}={kv(l1, k)}" for k in MUTE_FIELDS))

    # the same injected key sequence on both machines: NAV moves, SET to EDIT, a value step, the
    # confirm, then BACK (which, in NAV, is the release).  Every step must agree.
    seq = [M_DOWN, 0, M_DOWN, 0, M_UP, 0, M_SET, 0, M_DOWN, 0, 0, M_SET, 0, M_BACK]
    trace0, trace1, frames_ok = [], [], True
    for i, kw in enumerate(seq):
        for m in (m0, m1):
            T.write_key(m, kw)
            m.wrapper()
        if m0.error or m1.error:
            frames_ok = False
            break
        trace0.append((T.sel_of(m0), struct.unpack("<I", m0.rd(SYMS["ui_nav_sel"][0], 4))[0]))
        trace1.append((T.sel_of(m1), struct.unpack("<I", m1.rd(SYMS["ui_nav_sel"][0], 4))[0]))
        if m0.rd(H.FB_A, FRAME) != m1.rd(H.FB_A, FRAME):
            frames_ok = False
    ck(not m0.error and not m1.error, "the whole key sequence ran on both machines",
       f"{m0.error}/{m1.error}")
    ck(trace0 == trace1, "the selection trace is identical with the camera's publisher muted",
       f"{len(trace0)} steps")
    ck(frames_ok, "the frame matched MUTEKEY=0 after EVERY exchange of the sequence")
    ck(kv(m0.log(), "keys") == kv(m1.log(), "keys")
       and kv(m0.log(), "redraws") == kv(m1.log(), "redraws")
       and kv(m0.log(), "navbands") == kv(m1.log(), "navbands")
       and kv(m0.log(), "edits") == kv(m1.log(), "edits")
       and kv(m0.log(), "editbands") == kv(m1.log(), "editbands"),
       "the key/render counters agree (keys/redraws/navbands/edits/editbands)",
       f"keys={kv(m1.log(), 'keys')} redraws={kv(m1.log(), 'redraws')} edits={kv(m1.log(), 'edits')}")
    ck(kv(m1.log(), "mute") == "1" and kv(m1.log(), "mutel") == "1",
       "the release ran at the end of the sequence (mute=1 mutel=1)",
       f"{kv(m1.log(), 'mute')}/{kv(m1.log(), 'mutel')}")
    ck(site_bytes(m1) == MUTE_ORIG, "and the site is the firmware's prologue again",
       site_bytes(m1).hex())

    # the write audit: install (4 stores) + release (4 stores), nothing else, nowhere else
    hits = {}
    for hs in hooksets:
        for a, n in hs.items():
            hits[a] = hits.get(a, 0) + n
    ck(set(hits) == {MUTE_SITE + i for i in range(4)},
       "the ONLY byte the payload ever stored to in that window is the site's four bytes",
       ",".join(f"0x{a:08X}" for a in sorted(hits)))
    ck(hits.get(MUTE_SITE) == 2, "each of the site's bytes was written twice (patch + restore)",
       f"count={hits.get(MUTE_SITE)}")
    ck(sum(hits.values()) == 8, "8 byte stores in total: 4 to patch, 4 to restore",
       str(sum(hits.values())))
    ck(not [a for a in hits if KEYPAGE_LO <= a <= KEYPAGE_HI],
       "the measured key word / key record were never written (read only)")
    ck(not [a for a in hits if LATCH_LO <= a <= LATCH_HI],
       "the key manager / busy latch 0x05ECAC8C were never written")
    ck(not [a for a in hits if CALLER_LO <= a <= CALLER_HI],
       "the key task's call site was never written (no hook, no trampoline)")


# --------------------------------------------------------------------------- T3
def t3_four_release_paths(payload: bytes) -> None:
    print("T3: all four ways out of the hold put the original 4 bytes back")

    # (a) HOLD expiry
    m = mute_machine(payload, T.cfgtxt(FRAMES=1000, HOLD=1000, MUTEKEY=1))
    boot(m, "HOLD path")
    ck(site_bytes(m) == MUTE_PATCH, "HOLD path: the site is patched while the hold is up")
    m.clock += 1500                                     # p_ticks() reads this
    m.wrapper()
    ck(m.error is None, "HOLD path: the timed-out exchange finished", m.error or "")
    ck(site_bytes(m) == MUTE_ORIG, "HOLD path: the original 4 bytes are back", site_bytes(m).hex())
    ck(m.egl == 1, "HOLD path: this exchange really swapped", str(m.egl))
    ck(kv(m.log(), "mutel") == "1" and kv(m.log(), "mute") == "1",
       "HOLD path: final log mute=1 mutel=1",
       f"{kv(m.log(), 'mute')}/{kv(m.log(), 'mutel')}")
    ck(b"verdict=HOOKED-THEN-RELEASED" in m.log(), "HOLD path: verdict says it was released")

    # (b) KEY_BACK
    m = mute_machine(payload, T.cfgtxt(FRAMES=1000, HOLD=60000, MUTEKEY=1))
    boot(m, "BACK path")
    m.wrapper()
    T.write_key(m, M_BACK)
    m.wrapper()
    ck(m.error is None, "BACK path: the BACK exchange finished", m.error or "")
    ck(site_bytes(m) == MUTE_ORIG, "BACK path: the original 4 bytes are back", site_bytes(m).hex())
    ck(m.egl == 1 and m.submit == 1, "BACK path: the exchange that saw BACK really swapped",
       f"egl={m.egl}")
    ck(kv(m.log(), "mutel") == "1" and kv(m.log(), "mute") == "1", "BACK path: mute=1 mutel=1",
       f"{kv(m.log(), 'mute')}/{kv(m.log(), 'mutel')}")

    # (c) frame exhaustion
    m = mute_machine(payload, T.cfgtxt(FRAMES=3, HOLD=0, MUTEKEY=1))
    boot(m, "FRAMES path")
    ck(site_bytes(m) == MUTE_PATCH, "FRAMES path: the site is patched while the hold is up")
    for i in range(10):
        m.wrapper()
        if m.egl:
            break
    ck(m.error is None, "FRAMES path: the exhausting exchange finished", m.error or "")
    ck(m.egl == 1, "FRAMES path: the exchange that exhausted the budget really swapped", str(m.egl))
    ck(site_bytes(m) == MUTE_ORIG, "FRAMES path: the original 4 bytes are back", site_bytes(m).hex())
    ck(kv(m.log(), "mutel") == "1" and kv(m.log(), "mute") == "1", "FRAMES path: mute=1 mutel=1",
       f"{kv(m.log(), 'mute')}/{kv(m.log(), 'mutel')}")

    # (d) entry() rollback: the front buffer fails the pixel guard AFTER the mute was installed
    m = mute_machine(payload, T.cfgtxt(FRAMES=40, MUTEKEY=1), front_blank=True)
    boot(m, "rollback path")
    ck(m.error is None, "rollback path: entry refused instead of faulting", m.error or "")
    ck(kv(m.log(), "verdict") == "REFUSE", "rollback path: the flight was refused",
       kv(m.log(), "verdict"))
    ck(kv(m.log(), "why") == "0x00000016", "rollback path: why=0x16 (the pixel guard)",
       str(kv(m.log(), "why")))
    ck(site_bytes(m) == MUTE_ORIG, "rollback path: the original 4 bytes are back",
       site_bytes(m).hex())
    ck(kv(m.log(), "mute") == "1" and kv(m.log(), "mutel") == "1",
       "rollback path: it WAS installed and it WAS put back (mute=1 mutel=1)",
       f"{kv(m.log(), 'mute')}/{kv(m.log(), 'mutel')}")
    ck(m.egl == 0, "rollback path: no exchange ran through a half-restored payload", str(m.egl))


# --------------------------------------------------------------------------- T4
def t4_refuse_on_mismatch(payload: bytes) -> None:
    print("T4: a site/neighbour/caller that is not what the study measured is refused, not written")

    def case(label: str, plant, want: str, want_test: str | None = None):
        m = mute_machine(payload, T.cfgtxt(FRAMES=40, HOLD=0, MUTEKEY=1))
        plant(m)
        before = (m.rd(FUNC_LO, FUNC_HI - FUNC_LO), m.rd(CALLER_LO, CALLER_HI - CALLER_LO))
        hits = {}
        for lo, hi in ((FUNC_LO, FUNC_HI), (CALLER_LO, CALLER_HI)):
            for a, n in audit(m, lo, hi).items():
                hits[a] = hits.get(a, 0) + n
        boot(m, label)
        ck(m.error is None, f"{label}: entry finished without fault", m.error or "")
        after = (m.rd(FUNC_LO, FUNC_HI - FUNC_LO), m.rd(CALLER_LO, CALLER_HI - CALLER_LO))
        ck(not hits, f"{label}: NOT ONE byte was stored in the publisher/caller window",
           ",".join(f"0x{a:08X}" for a in sorted(hits)[:4]))
        ck(before == after, f"{label}: the function bytes are exactly as they were")
        ck(kv(m.log(), "mute") == want, f"{label}: the log says mute={want}", str(kv(m.log(), "mute")))
        ck(kv(m.log(), "muteq") == "0", f"{label}: muteq=0 (nothing to read back)")
        if want_test is not None:
            ck(kv(m.log(), "mutest") == want_test, f"{label}: mutest={want_test} (what was read)",
               str(kv(m.log(), "mutest")))
        ck(kv(m.log(), "verdict") == "HOOKED",
           f"{label}: the flight continues (verdict=HOOKED)", kv(m.log(), "verdict"))
        ck(kv(m.log(), "composed") == "1", f"{label}: the page was still composed")
        m.wrapper()
        ck(m.error is None and m.egl == 0,
           f"{label}: exchanges are still suppressed afterwards", f"egl={m.egl}")

    case("site is not the prologue", lambda m: m.uc.mem_write(MUTE_SITE, b"\x00\x20\x70\x47"),
         "0x41", "0x47702000")                       # somebody else's 4-byte patch
    case("site is a different prologue", lambda m: m.uc.mem_write(MUTE_SITE, b"\x10\xb5\x85\xb0"),
         "0x41", "0xB085B510")
    case("previous halfword is not a return", lambda m: m.uc.mem_write(MUTE_PREV, b"\x00\xbf"),
         "0x42", None)
    case("the continuation moved", lambda m: m.uc.mem_write(MUTE_NEXT, b"\x05\x46\x01\x24"),
         "0x42", None)
    case("the function's tail moved", lambda m: m.uc.mem_write(MUTE_TAIL, b"\x65\xf0\xed\xff"),
         "0x42", None)
    case("the caller is not `bl site; cbz r0`",
         lambda m: m.uc.mem_write(MUTE_CALLER_CBZ, b"\x08\xb1"), "0x43", None)


# --------------------------------------------------------------------------- T5
def t5_keyaddr_gate(payload: bytes) -> None:
    print("T5: MUTEKEY=1 without the measured KEYADDR is refused before the site is touched")
    other = 0x06219200
    m = mute_machine(payload, T.cfgtxt(FRAMES=40, HOLD=0, MUTEKEY=1, KEYADDR="0x%08X" % other))
    nread = count_reads_range(m, MUTE_SITE, MUTE_SITE + 3)
    hits = audit(m, FUNC_LO, FUNC_HI)
    boot(m, "KEYADDR gate")
    ck(m.error is None, "entry finished without fault", m.error or "")
    ck(nread[0] == 0, "the site was not even READ (0 loads of its four bytes)", f"{nread[0]} reads")
    ck(not hits, "and nothing was written there", str(sorted(hits)[:3]))
    ck(site_bytes(m) == MUTE_ORIG, "the site still holds 30 b5 85 b0", site_bytes(m).hex())
    ck(kv(m.log(), "mute") == "0x47", "the log says mute=0x47", str(kv(m.log(), "mute")))
    ck(mute_log_is_sane(m.log(), 1, "0x47", "0x00000000", "0", "0"),
       "mutereq=1 mutest=0x00000000 muteq=0 mutel=0",
       " ".join(f"{k}={kv(m.log(), k)}" for k in MUTE_FIELDS))
    ck(kv(m.log(), "verdict") == "HOOKED", "the flight itself is unaffected", kv(m.log(), "verdict"))
    ck(kv(m.log(), "keyaddr") == "0x%08X" % other, "the configured key word is still in force",
       str(kv(m.log(), "keyaddr")))
    # ... and our own decode still works at that word
    before = T.sel_of(m)
    m.uc.mem_write(other, struct.pack("<I", M_DOWN))
    m.wrapper()
    ck(m.error is None, "the exchange with a key at the configured word finished", m.error or "")
    ck(T.sel_of(m) == before + 1, "the selection moved: the payload still decodes keys itself",
       f"{before} -> {T.sel_of(m)}")

    # KEYADDR=0 (the explicit off switch) is refused the same way and behaves like novahold
    m = mute_machine(payload, T.cfgtxt(FRAMES=4, HOLD=0, MUTEKEY=1, KEYADDR=0))
    nread = count_reads_range(m, KEYPAGE_LO, KEYPAGE_HI)
    boot(m, "KEYADDR=0 gate")
    ck(kv(m.log(), "mute") == "0x47", "KEYADDR=0 + MUTEKEY=1: mute=0x47",
       str(kv(m.log(), "mute")))
    ck(nread[0] == 0, "and not one load of any key word", f"{nread[0]} reads")
    ck(m.error is None and kv(m.log(), "verdict") == "HOOKED", "the flight still runs")


# --------------------------------------------------------------------------- T6
def t6_release_restores(payload: bytes) -> None:
    print("T6: after the release the site reads the original word again (mutel=1)")
    m = mute_machine(payload, T.cfgtxt(FRAMES=1000, HOLD=60000, MUTEKEY=1))
    hits = audit(m, MUTE_SITE - 8, MUTE_SITE + 8)
    boot(m, "T6")
    ck(site_word(m) == MUTE_PATCH_W, "installed: the site reads 0x47702001", hex(site_word(m)))
    m.wrapper()
    T.write_key(m, M_BACK)
    m.wrapper()
    ck(m.error is None, "the releasing exchange finished without fault", m.error or "")
    ck(site_bytes(m) == MUTE_ORIG, "the site reads 30 b5 85 b0 again", site_bytes(m).hex())
    ck(site_word(m) == MUTE_ORIG_W, "i.e. the original word 0xB085B530", hex(site_word(m)))
    log = m.log()
    ck(kv(log, "mutel") == "1", "the final log says mutel=1", str(kv(log, "mutel")))
    ck(kv(log, "mute") == "1", "mute stayed 1: it names what the flight installed",
       str(kv(log, "mute")))
    ck(kv(log, "muteq") == "1", "muteq=1: the patched word did read back", str(kv(log, "muteq")))
    ck(kv(log, "mutest") == "0xB085B530", "mutest=0xB085B530", str(kv(log, "mutest")))
    ck(sum(hits.values()) == 8, "exactly 8 byte stores at the site: 4 to patch, 4 to restore",
       str(sum(hits.values())))
    m.wrapper()
    ck(m.egl == 2, "a later exchange goes straight through the restored function", str(m.egl))
    ck(site_bytes(m) == MUTE_ORIG, "and the site is untouched by it", site_bytes(m).hex())

    print("T6b: someone else's bytes at the site are NEVER overwritten by the release")
    m = mute_machine(payload, T.cfgtxt(FRAMES=1000, HOLD=60000, MUTEKEY=1))
    boot(m, "T6b")
    ck(site_word(m) == MUTE_PATCH_W, "installed", hex(site_word(m)))
    m.uc.mem_write(MUTE_SITE, b"\xde\xad\xbe\xef")     # a foreign word appears mid-flight
    T.write_key(m, M_BACK)
    m.wrapper()
    ck(m.error is None, "the releasing exchange finished without fault", m.error or "")
    ck(site_bytes(m) == b"\xde\xad\xbe\xef", "the foreign bytes are still there (not restored over)",
       site_bytes(m).hex())
    ck(kv(m.log(), "mutel") == "0", "the log says mutel=0 (the restore did not happen)",
       str(kv(m.log(), "mutel")))
    ck(b"verdict=HOOKED-THEN-RELEASED" in m.log(), "the hold still ended normally")


# --------------------------------------------------------------------------- main
def main() -> int:
    global NAVV4, PAYLOAD, SYMS
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NAVV5.BIN"))
    ap.add_argument("--navv4", default=str(ROOT / "out" / "GX9LDR_NAVV4.BIN"))
    ap.add_argument("--readelf", default=str(HERE / "out" / "navanav.readelf.txt"))
    args = ap.parse_args()

    PAYLOAD = Path(args.bin).read_bytes()
    NAVV4 = Path(args.navv4).read_bytes()
    if PAYLOAD[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)
    if NAVV4[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.navv4)
    SYMS = T.load_syms(Path(args.readelf))
    T.SYMS = SYMS
    print(f"payload: {args.bin} ({len(PAYLOAD)} B)\nparent : {args.navv4} ({len(NAVV4)} B)\n"
          f"site   : 0x{MUTE_SITE:08X} key word 0x{MUTE_KEYADDR:08X}\n")

    t1_mutekey0_is_navv6(PAYLOAD, NAVV4)
    t2_patch_and_decode(PAYLOAD)
    t3_four_release_paths(PAYLOAD)
    t4_refuse_on_mismatch(PAYLOAD)
    t5_keyaddr_gate(PAYLOAD)
    t6_release_restores(PAYLOAD)

    print(f"\n{H.CHECKS} checks, {H.FAILS} failed")
    if H.FAILS:
        return 1
    print("MUTEKEY PASS: T1-T6 hold")
    return 0


if __name__ == "__main__":
    sys.exit(main())
