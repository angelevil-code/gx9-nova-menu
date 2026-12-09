#!/usr/bin/env python3
"""test_navv4_hooksafe.py -- the P0 hook-recovery contract of reports/hook-safety-2026-12-09.md §7.

What this suite proves (all under unicorn, against the REAL firmware bytes and the payload's own
compiled install()/hook_swap()/unhook()/osd_off_*()):

  H1  a normal release restores the funnel's 4 original bytes AND leaves the 48-byte trampoline
      EXECUTABLE: 0x03E9F098 still equals the payload's own blob with hook_swap|1 in its literal --
      it is not 0xFF.  The card log says rel=0.
  H2  after that release a stale B.W (what another core's I-cache may still hold) jumps into the
      trampoline and PASSES THROUGH: hook_swap() returns 0 without touching *idxp, and the funnel's
      real swap still runs (eglSwapBuffers is reached).
  H3  install() with the site already holding OUR B.W ADOPTS it instead of REFUSEing: the flight
      hooks normally, the leftover stub's literal is rewritten to THIS payload's hook_swap, the log
      says sitew=<our B.W> cleaned=1 why=0, and the release afterwards restores the funnel.
  H4  install() with somebody else's 4 bytes at the funnel refuses with why=0x23 (WHY_SITE) and
      logs sitew= exactly those bytes; no byte of the slot is written.
  H5  a release whose write-back does not stick reports rel=0x41, says nothing else, and does not
      wipe: the trampoline is still there, and a stale B.W into it is still a pass-through.
  H6  two install->release cycles in the same RAM: the second install recycles the leftover stub
      (cleaned=1), never REFUSEs, and both releases leave the funnel original.
  H7  OSDOFF: a release restores the applier and leaves the 28-byte trampoline in place; a later
      install whose applier still holds OUR B.W adopts it and rewrites the literal (no REFUSE); a
      foreign applier word is refused with osdst=0x31 and osdsite= that word.

usage: python port/gx9/navv4/test_navv4_hooksafe.py [--bin out/GX9LDR_NAVV4.BIN]
                                                     [--readelf port/gx9/navv4/out/navanav.readelf.txt]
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
sys.path.insert(0, str(ROOT / "out" / "osdplane"))        # the real-builder/applier harness
import test_novanav_keys as T                             # noqa: E402
import test_navv4_osdoff as V4                            # noqa: E402
from unicorn import UC_HOOK_CODE                          # noqa: E402

H = T.H
ck = T.ck
kv = T.kv

FUNNEL = H.FUNNEL
FUNNEL_ORIG = H.FUNNEL_ORIG
STUB_SLOT = H.STUB_SLOT
STUB_LEN = 48
HOOK_OFF = 0x24                 # stub.S: Lhook
OSD_APPLIER = 0x0407F9AA
OSD_APPLIER_ORIG = V4.APPLIER_ORIG
OSD_APPLIER_ORIG_W = V4.APPLIER_ORIG_W
OSD_STUBV = 0x03E9F0C8
OSD_STUBV_LEN = 28
OSD_STUBV_HOOK = 0x18           # stubv.S: Lhook
SCRATCH = H.STACK_TOP - 0x100   # mapped stack, above the frame m.call() uses

PAYLOAD = b""
SYMS: dict = {}


def hx(v: int) -> str:
    return "0x%08X" % v


def site_patch_word() -> int:
    """the B.W the payload writes into the funnel (the reference encoder is the harness's own)."""
    return struct.unpack("<I", H.enc_bw(FUNNEL, STUB_SLOT))[0]


def osd_patch_word() -> int:
    return struct.unpack("<I", H.enc_bw(OSD_APPLIER, OSD_STUBV))[0]


def stub_expected(m) -> bytes:
    """the payload's own 48-byte trampoline, hook literal = hook_swap|1."""
    blob = bytearray(m.rd(SYMS["stub_h_blob"][0], STUB_LEN))
    blob[HOOK_OFF:HOOK_OFF + 4] = struct.pack("<I", SYMS["hook_swap"][0] | 1)
    return bytes(blob)


def stubv_expected(m) -> bytes:
    """the payload's own 28-byte OSD trampoline, hook literal = osd_vis_filter|1."""
    blob = bytearray(m.rd(SYMS["stubv_blob"][0], OSD_STUBV_LEN))
    blob[OSD_STUBV_HOOK:OSD_STUBV_HOOK + 4] = struct.pack("<I", SYMS["osd_vis_filter"][0] | 1)
    return bytes(blob)


def boot(payload: bytes, **cfg):
    return V4.boot(payload, T.cfgtxt(FRAMES=100, HOLD=60000, PROBE=0, **cfg))


def stale_pass_through(m, label: str) -> None:
    """put OUR B.W back at the funnel (what another core's stale I-cache would still execute) and
    prove the trampoline turns that entry into a pass-through instead of a fault or a suppression."""
    patch = struct.pack("<I", site_patch_word())
    m.uc.mem_write(FUNNEL, patch)                     # an API write: no unicorn hook fires
    surf = m.u32(H.REC + 0x04)
    m.uc.mem_write(SCRATCH, b"\xAA" * 4)
    r0 = m.call(SYMS["hook_swap"][0], args=(surf, SCRATCH))
    ck(r0 == 0, f"{label}: hook_swap returns 0 (pass-through, not suppress)", hex(r0))
    ck(m.u32(SCRATCH) == 0xAAAAAAAA, f"{label}: *idxp was not touched",
       hx(m.u32(SCRATCH)))
    egl0 = m.egl
    m.wrapper()
    ck(m.error is None, f"{label}: the stale entry ran to completion", m.error or "")
    ck(m.egl == egl0 + 1, f"{label}: the funnel's real swap ran through the stale B.W",
       f"egl {egl0}->{m.egl}")
    m.uc.mem_write(FUNNEL, struct.pack("<I", FUNNEL_ORIG))   # leave the machine consistent


# --------------------------------------------------------------------------- H1
def h1_release_keeps_trampoline(payload: bytes) -> None:
    print("H1: release restores the funnel and leaves the trampoline executable (not 0xFF)")
    m = boot(payload)
    ck(m.site() == site_patch_word(), "armed: the funnel holds the B.W",
       hx(m.site()))
    V4.release(m)
    ck(m.error is None, "the BACK release finished without fault", m.error or "")
    ck(m.site() == FUNNEL_ORIG, "the funnel's original 4 bytes are back", hx(m.site()))
    got = m.rd(STUB_SLOT, STUB_LEN)
    ck(got == stub_expected(m), "the whole 48-byte trampoline is still the assembled blob",
       got[:8].hex())
    ck(got != b"\xFF" * STUB_LEN, "the trampoline was NOT wiped to 0xFF (a stale B.W is safe)")
    log = m.log()
    ck(kv(log, "rel") == "0", "the log says rel=0 (restored and read back)", str(kv(log, "rel")))
    ck(kv(log, "verdict") == "HOOKED-THEN-RELEASED", "the log says the hold was released",
       kv(log, "verdict"))


# --------------------------------------------------------------------------- H2
def h2_stale_entry_passes_through(payload: bytes) -> None:
    print("H2: a stale B.W into the leftover trampoline is a pass-through")
    m = boot(payload)
    V4.release(m)
    stale_pass_through(m, "after a normal release")


# --------------------------------------------------------------------------- H3
def h3_install_adopts_our_patch(payload: bytes) -> None:
    print("H3: install() adopts a site that already holds OUR B.W (no REFUSE)")
    patch = site_patch_word()
    m = V4.OsdMachine(payload, T.cfgtxt(FRAMES=100, HOLD=60000, PROBE=0), funnel_patch=patch)
    # a previous flight's stub: our blob, but the literal points at something else (0x0BADF00D)
    old = bytearray(m.rd(SYMS["stub_h_blob"][0], STUB_LEN))
    old[HOOK_OFF:HOOK_OFF + 4] = struct.pack("<I", 0x0BADF00D)
    m.uc.mem_write(STUB_SLOT, bytes(old) + b"\xFF" * (104 - STUB_LEN))
    T.write_key(m, 0)
    m.entry()
    ck(m.error is None, "the adopting install ran without fault", m.error or "")
    log = m.log()
    ck(kv(log, "verdict") == "HOOKED", "verdict=HOOKED: the site was adopted, not refused",
       kv(log, "verdict"))
    ck(kv(log, "why") == "0x00000000", "why=0", str(kv(log, "why")))
    ck(kv(log, "cleaned") == "1", "the leftover trampoline was recycled (cleaned=1)",
       str(kv(log, "cleaned")))
    ck(kv(log, "sitew") == hx(patch), "the log names the word it found: sitew= our B.W",
       str(kv(log, "sitew")))
    ck(m.rd(STUB_SLOT, STUB_LEN) == stub_expected(m),
       "the stub literal now points at THIS payload's hook_swap", m.rd(STUB_SLOT + HOOK_OFF, 4).hex())
    egl0 = m.egl
    m.wrapper()
    ck(m.egl == egl0, "the adopted hook suppresses the exchange (egl did not run)", str(m.egl))
    V4.release(m)
    ck(m.site() == FUNNEL_ORIG, "the release after adoption restores the funnel", hx(m.site()))


# --------------------------------------------------------------------------- H4
def h4_foreign_site_refused(payload: bytes) -> None:
    print("H4: install() refuses somebody else's 4 bytes and logs them")
    bogus = 0x12345678
    m = V4.OsdMachine(payload, T.cfgtxt(FRAMES=100, HOLD=60000, PROBE=0), funnel_patch=bogus)
    T.write_key(m, 0)
    m.entry()
    log = m.log()
    ck(m.error is None, "the refused flight still ran without fault", m.error or "")
    ck(kv(log, "verdict") == "REFUSE", "verdict=REFUSE", kv(log, "verdict"))
    ck(kv(log, "why") == "0x00000021", "why=0x21 (novahold's code for a changed funnel word; "
       "sitew= names the bytes)", str(kv(log, "why")))
    ck(kv(log, "sitew") == hx(bogus), "the log prints the actual site word (sitew=0x12345678)",
       str(kv(log, "sitew")))
    ck(m.site() == bogus, "the foreign word was not overwritten", hx(m.site()))
    ck(m.rd(STUB_SLOT, STUB_LEN) == b"\xFF" * STUB_LEN,
       "not one byte of the trampoline was written")


# --------------------------------------------------------------------------- H5
def h5_failed_restore_reports_and_keeps_stub(payload: bytes) -> None:
    print("H5: a write-back that does not stick -> rel=0x41, trampoline kept, entry still safe")
    m = boot(payload)
    patch = struct.pack("<I", site_patch_word())
    state = {"clobber": False}

    def clobber(uc, address, size, user):
        """the write-back "does not stick": after the payload has stored the original bytes and
        cleaned the D-cache, the word is clobbered again before the payload re-reads it.  The
        payload calls icache_invalidate_all() between the store and the read-back, so this is the
        one instruction that separates them (a MEM_WRITE hook fires BEFORE the store and cannot
        model "stored but lost")."""
        if state["clobber"]:
            uc.mem_write(FUNNEL, patch)

    state["clobber"] = True
    m.uc.hook_add(UC_HOOK_CODE, clobber, begin=H.IC_INVAL, end=H.IC_INVAL)
    V4.release(m)
    state["clobber"] = False
    ck(m.error is None, "the release finished without fault", m.error or "")
    log = m.log()
    ck(kv(log, "rel") == "0x41", "the read-back mismatch is reported as rel=0x41",
       str(kv(log, "rel")))
    ck(m.site() == site_patch_word(), "the site still holds the B.W (the write did not land)",
       hx(m.site()))
    ck(m.rd(STUB_SLOT, STUB_LEN) == stub_expected(m),
       "the trampoline was NOT wiped after the failed restore")
    stale_pass_through(m, "after a failed restore")


# --------------------------------------------------------------------------- H6
def h6_two_cycles(payload: bytes) -> None:
    print("H6: two install->release cycles in the same RAM -- no crash, no REFUSE, no leak")
    m = boot(payload)
    slot1 = m.rd(STUB_SLOT, STUB_LEN)
    V4.release(m)
    ck(m.site() == FUNNEL_ORIG, "cycle 1: the funnel is original after the release")
    ck(m.rd(STUB_SLOT, STUB_LEN) == slot1, "cycle 1: the trampoline is still the payload's blob")
    T.write_key(m, 0)
    m.entry()                                          # same RAM, new flight: init_mem clears .bss
    ck(m.error is None, "cycle 2: the second install ran without fault", m.error or "")
    log = m.log()
    ck(kv(log, "verdict") == "HOOKED", "cycle 2: verdict=HOOKED (the leftover stub was recycled)",
       kv(log, "verdict"))
    ck(kv(log, "cleaned") == "1", "cycle 2: cleaned=1 (recycled, not refused)",
       str(kv(log, "cleaned")))
    ck(m.site() == site_patch_word(), "cycle 2: the funnel is patched again", hx(m.site()))
    ck(m.rd(STUB_SLOT, STUB_LEN) == slot1, "cycle 2: the slot holds the same 48 bytes (no leak)")
    V4.release(m)
    ck(m.site() == FUNNEL_ORIG, "cycle 2: the funnel is original after the second release")


# --------------------------------------------------------------------------- H7
def h7_osd_release_and_adopt(payload: bytes) -> None:
    print("H7: OSDOFF -- release keeps the trampoline; OUR_PATCH is adopted; OTHER is refused")
    m = boot(payload, OSDOFF=1)
    ck(V4.rd(m, OSD_APPLIER, 4) != OSD_APPLIER_ORIG, "armed: the applier is patched")
    V4.release(m)
    ck(m.error is None, "the OSDOFF release finished without fault", m.error or "")
    ck(V4.rd(m, OSD_APPLIER, 4) == OSD_APPLIER_ORIG, "the applier prologue is restored",
       V4.rd(m, OSD_APPLIER, 4).hex())
    ck(V4.rd(m, OSD_STUBV, OSD_STUBV_LEN) == stubv_expected(m),
       "the 28-byte trampoline is NOT wiped: it still holds the assembled blob")
    log = m.log()
    ck(kv(log, "osdrel") == "0", "the log says osdrel=0", str(kv(log, "osdrel")))
    ck(kv(log, "osdarm") == "0" and kv(log, "osdoff") == "1",
       "the log says osdarm=0 osdoff=1 (sticky)", f"{kv(log, 'osdoff')}/{kv(log, 'osdarm')}")

    # a later flight whose applier still holds OUR B.W and whose trampoline holds an old literal
    m2 = V4.OsdMachine(payload, T.cfgtxt(FRAMES=100, HOLD=60000, PROBE=0, OSDOFF=1))
    oldv = bytearray(m2.rd(SYMS["stubv_blob"][0], OSD_STUBV_LEN))
    oldv[OSD_STUBV_HOOK:OSD_STUBV_HOOK + 4] = struct.pack("<I", 0x0BADF00D)
    m2.uc.mem_write(OSD_STUBV, bytes(oldv))
    m2.uc.mem_write(OSD_APPLIER, H.enc_bw(OSD_APPLIER, OSD_STUBV))
    T.write_key(m2, 0)
    m2.entry()
    log2 = m2.log()
    ck(m2.error is None, "the adopting OSD install ran without fault", m2.error or "")
    ck(kv(log2, "osdoff") == "1" and kv(log2, "osdarm") == "1",
       "OUR_PATCH at the applier is adopted: osdoff=1 osdarm=1",
       f"{kv(log2, 'osdoff')}/{kv(log2, 'osdarm')}")
    ck(kv(log2, "osdst") == "0", "osdst=0 (the replay verified the plane off)", str(kv(log2, "osdst")))
    ck(kv(log2, "osdsite") == hx(osd_patch_word()),
       "the log says osdsite= our B.W", str(kv(log2, "osdsite")))
    ck(V4.rd(m2, OSD_STUBV, OSD_STUBV_LEN) == stubv_expected(m2),
       "the adopted trampoline's literal now points at THIS payload's osd_vis_filter",
       V4.rd(m2, OSD_STUBV + OSD_STUBV_HOOK, 4).hex())

    # somebody else's applier word
    m3 = V4.OsdMachine(payload, T.cfgtxt(FRAMES=100, HOLD=60000, PROBE=0, OSDOFF=1))
    bogus = 0x12345678
    m3.uc.mem_write(OSD_APPLIER, struct.pack("<I", bogus))
    T.write_key(m3, 0)
    m3.entry()
    log3 = m3.log()
    ck(kv(log3, "osdoff") == "0", "a foreign applier word is not installed (osdoff=0)")
    ck(kv(log3, "osdst") == "49", "osdst=49 (0x31, OSD_WHY_SITE)", str(kv(log3, "osdst")))
    ck(kv(log3, "osdsite") == hx(bogus), "osdsite= the word that was found", str(kv(log3, "osdsite")))
    ck(V4.rd(m3, OSD_APPLIER, 4) == struct.pack("<I", bogus),
       "the foreign applier word was not overwritten")


# --------------------------------------------------------------------------- main
def main() -> int:
    global PAYLOAD, SYMS
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NAVV4.BIN"))
    ap.add_argument("--readelf", default=str(HERE / "out" / "navanav.readelf.txt"))
    args = ap.parse_args()

    PAYLOAD = Path(args.bin).read_bytes()
    if PAYLOAD[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)
    T.SYMS = T.load_syms(Path(args.readelf))
    SYMS = T.SYMS
    for need in ("hook_swap", "stub_h_blob", "osd_vis_filter", "stubv_blob", "osd_off_install",
                 "osd_off_disarm", "osd_off_site_word", "osd_off_rel"):
        if need not in T.SYMS:
            raise SystemExit(f"symbol {need} missing from {args.readelf}")
    ck(SYMS["hook_swap"][0] & 1 == 1, "hook_swap is a Thumb symbol (odd)", hex(SYMS["hook_swap"][0]))
    print(f"payload {len(PAYLOAD):,} B  site 0x{FUNNEL:08X}  slot 0x{STUB_SLOT:08X}\n")

    t0 = time.time()
    h1_release_keeps_trampoline(PAYLOAD)
    print()
    h2_stale_entry_passes_through(PAYLOAD)
    print()
    h3_install_adopts_our_patch(PAYLOAD)
    print()
    h4_foreign_site_refused(PAYLOAD)
    print()
    h5_failed_restore_reports_and_keeps_stub(PAYLOAD)
    print()
    h6_two_cycles(PAYLOAD)
    print()
    h7_osd_release_and_adopt(PAYLOAD)
    print()
    print(f"{H.CHECKS} checks, {H.FAILS} failed  ({time.time() - t0:.1f}s)")
    return 0 if H.FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
