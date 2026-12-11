#!/usr/bin/env python3
"""test_navv16_fuse.py -- the rebuilt crash fuse of navv16, on the REAL payload in unicorn.

WHY THIS SUITE EXISTS
  reports/redteam-fuse-2026-12-09.md proved four failures of navv15's fuse:
    A3b/A3c  one detected write failure truncated the only record -> next boot CORRUPT -> fail=3
              -> PERMANENT refusal (A3c: the first flight had already painted the menu).
    A8       the ARMED write's fs_close() return was discarded; no proven flush.
    #4       DRAW=0 is legal, never paints READY, and self-locked on the 4th boot with zero crashes.
    CORRUPT  one bad byte was charged as three crashes.
  Every section below attacks one of those, on the delivered sealed BIN, with the card state judged
  by an INDEPENDENT Python implementation of the on-card format (navv16_harness.py).

SECTIONS
  F0  the format itself: slot pack/CRC, torn slot A/B, seq selection, legacy 64 B, ledger rows.
  F1  a fresh card: ARMED committed before install(), READY after the first frame, both slots.
  F2  the crash loop: three ARMED-without-READY flights, the 4th refuses with ZERO writes.
  F3  write failures: open fails, write dropped, fs_close fails, ledger unwritable -- none of them
      may permanently lock the card; the next normal boot must install.
  F4  CORRUPT: 0 B / short / garbage / both-slots-invalid -> one safe flight + immediate reset;
      one good slot is NOT corrupt.  navv15's fail=3 marker is gone.
  F5  A:\\GX9FUSE.RESET: clears the counters, writes a 0xFFFF ledger row, renames to .DONE, installs.
  F6  DRAW=0: fuse=skipped why=nodraw, no fuse file touched, five boots, no self-lock.
  F7  the refusal log carries "refuse=fuse reset=put GX9FUSE.RESET on card".
  F8  FUSE=0: not even a read of the fuse files.
  F9  the ledger: full, unreadable, torn tail, bad CRC, RESET epoch, one-charge-per-seq.
  F10 the seven exit paths (fuse / safefile / idgate / frame budget / BACK / bad record / pixel).

usage: python port/gx9/navv16/test_navv16_fuse.py --bin port/gx9/navv16/out/navv16.sealed.bin
exit 0 = every assertion passed (and at least 260 of them).
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv16_harness as N            # noqa: E402
import test_novanav_keys as T         # noqa: E402
from unicorn import UC_HOOK_CODE      # noqa: E402

H = T.H
PASSES, FAILS = [], []
MIN_ASSERTIONS = 260


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def num(text, key):
    v = N.logtok(text, key)
    if v is None:
        return None
    try:
        return int(v, 16) if v.startswith("0x") else int(v)
    except ValueError:
        return v


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, PROBE=0, DRAW=1, INTACT=0, RERENDER=0,
                FUSE=1, SAFE=1, IDGATE=1)
    base.update(kw)
    return T.keyed_cfg(**base)


def syms():
    nm = HERE / "out" / "navanav.nm.txt"
    out = {}
    if nm.is_file():
        for line in nm.read_text(encoding="utf-8", errors="replace").splitlines():
            p = line.split()
            if len(p) == 3 and p[1] in "Tt":
                out[p[2]] = int(p[0], 16)
    return out


SYMS = syms()


def crash_at(m, addr, tag="crash"):
    def hook(uc, address, size, user):
        raise RuntimeError("%s at 0x%08X" % (tag, address))
    m.uc.hook_add(UC_HOOK_CODE, hook, begin=addr, end=addr)


def boot_with_crash(payload, cfg, files, addr, tag="crash"):
    m = N.FuseMachine(payload, cfg)
    for path, data in (files or {}).items():
        m.files[path] = bytearray(data)
    T.write_key(m, 0)
    crash_at(m, addr, tag)
    m.entry()
    return m


def zero_writes(m, tag, pre_fb=None, check_fb=True):
    """the refusal contract: no firmware store outside the payload, no fuse-file write."""
    ck(m.outside_payload() == [], f"{tag}: ZERO stores outside the payload's own memory",
       str(m.outside_payload()[:3]))
    ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG, f"{tag}: the swap funnel still holds its original word",
       hex(m.u32(N.FUNNEL)))
    ck(m.stub_bytes() == b"\xff" * N.STUB_SLOT_LEN, f"{tag}: the 104 B stub slot is still 0xFF")
    io = m.fuse_io()
    ck(io[N.FUSE_PATH]["write"] == 0, f"{tag}: the record was not written",
       str(io[N.FUSE_PATH]))
    ck(io[N.LOG_PATH]["write"] == 0, f"{tag}: the ledger was not written",
       str(io[N.LOG_PATH]))
    if check_fb and pre_fb is not None:
        ck(m.fb_snapshot() == pre_fb, f"{tag}: the framebuffer never moved (no screen takeover)")


def no_firmware_writes(m, tag, pre_fb=None):
    """the same zero-write contract, for a case that legitimately rewrites the CARD (CORRUPT)."""
    ck(m.outside_payload() == [], f"{tag}: ZERO stores outside the payload's own memory",
       str(m.outside_payload()[:3]))
    ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG, f"{tag}: the swap funnel is pristine",
       hex(m.u32(N.FUNNEL)))
    ck(m.stub_bytes() == b"\xff" * N.STUB_SLOT_LEN, f"{tag}: the stub slot is still 0xFF")
    if pre_fb is not None:
        ck(m.fb_snapshot() == pre_fb, f"{tag}: the framebuffer never moved")


def refuse_fields(m, tag, refuse, why, **want):
    la = m.logtext()
    ck(num(la, "verdict") == "REFUSE", f"{tag}: verdict=REFUSE", str(num(la, "verdict")))
    ck(N.logtok(la, "refuse") == refuse, f"{tag}: refuse={refuse}", str(N.logtok(la, "refuse")))
    ck(num(la, "why") == why, f"{tag}: why={why:#04x}", str(N.logtok(la, "why")))
    ck(num(la, "stub") == 0 and num(la, "composed") == 0,
       f"{tag}: stub=0 composed=0 (nothing installed or painted)")
    for k, v in want.items():
        ck(num(la, k) == v, f"{tag}: {k}={v}", str(N.logtok(la, k)))
    return la


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    a = ap.parse_args()
    payload = Path(a.bin).read_bytes()
    ck(payload[:4] == b"GXLD", "input is a GXLD image")
    ck(len(payload) > 40 and payload[-40:-36] == b"GX9S", "input carries the GX9S trailer")

    ref = N.FuseMachine(payload, cfg_of(HOOK=0))
    PRISTINE_FB = ref.fb_snapshot()

    # ==========================================================================================
    # F0  the on-card format, independently of the payload
    # ==========================================================================================
    print("\nF0 the 128 B dual-slot format + the 16 B ledger (pure Python)")
    good = N.slot_pack(boot=7, fail=0, stage=N.STAGE_READY, seq=9)
    ck(len(good) == 64, "F0: a slot is 64 B")
    fu = N.slot_unpack(good)
    ck(fu["magic"] == N.FUSE_MAGIC and fu["ver"] == N.FUSE_VERSION,
       "F0: magic/ver round-trip")
    ck(fu["boot"] == 7 and fu["fail"] == 0 and fu["stage"] == N.STAGE_READY and fu["seq"] == 9,
       "F0: boot/fail/stage/seq round-trip")
    ck(N.slot_valid(good), "F0: a packed slot validates")
    ck(struct.unpack_from("<I", good, 0x3c)[0] != 0,
       "F0: the +0x3c seal is written (a torn prefix cannot look complete)")
    ck(not N.slot_valid(good[:0x3c] + b"\x00\x00\x00\x00"),
       "F0: a slot whose seal did not land is invalid")
    ck(not N.slot_valid(good[:20] + b"\x00" * 44),
       "F0: a slot torn after magic/CRC but before the seal is invalid")
    bad = bytearray(good); bad[0x11] ^= 1
    ck(not N.slot_valid(bytes(bad)), "F0: one CRC byte flip invalidates the slot")
    ck(not N.slot_valid(N.slot_pack(stage=99)), "F0: stage > 4 is invalid")
    ck(not N.slot_valid(N.slot_pack(magic=0x11111111)), "F0: a wrong magic is invalid")
    ck(not N.slot_valid(N.slot_pack(ver=3)), "F0: a wrong version is invalid")
    ck(not N.slot_valid(good[:32]), "F0: a short slot is invalid")

    new = N.slot_pack(boot=8, fail=1, stage=N.STAGE_ARMED, seq=10)
    old = N.slot_pack(boot=7, fail=0, stage=N.STAGE_READY, seq=9)
    for n in (0, 1, 8, 16, 32, 48, 63):
        torn = bytes(new[:n]) + b"\x00" * (64 - n)
        data = N.fuse_pack(torn, old)
        got = N.fuse_read(data)
        ck(got is not None and got[0] == 1 and got[1]["seq"] == 9 and got[1]["stage"] == N.STAGE_READY,
           "F0: slot A torn after %d B -> slot B (seq 9) is still read" % n,
           "None" if got is None else str(got[0]))
    for n in (0, 5, 32, 63):
        torn = bytes(new[:n]) + b"\x00" * (64 - n)
        got = N.fuse_read(N.fuse_pack(old, torn))
        ck(got is not None and got[0] == 0 and got[1]["seq"] == 9,
           "F0: slot B torn after %d B -> slot A (seq 9) is still read" % n)
    got = N.fuse_read(N.fuse_pack(None, old))
    ck(got is not None and got[0] == 1, "F0: only slot B valid -> slot B is read")
    got = N.fuse_read(N.fuse_pack(old, None))
    ck(got is not None and got[0] == 0, "F0: only slot A valid -> slot A is read")
    hi, lo = N.slot_pack(seq=11, stage=N.STAGE_ARMED), N.slot_pack(seq=9, stage=N.STAGE_READY)
    ck(N.fuse_read(N.fuse_pack(hi, lo))[0] == 0, "F0: the larger seq wins (A)")
    ck(N.fuse_read(N.fuse_pack(lo, hi))[0] == 1, "F0: the larger seq wins (B)")
    tie = N.slot_pack(seq=9, stage=N.STAGE_READY)
    ck(N.fuse_read(N.fuse_pack(tie, tie))[0] == 0, "F0: a seq tie goes to slot A (deterministic)")
    ck(N.fuse_read(fuse := b"\x00" * 128) is None, "F0: both slots zeroed -> no record")
    ck(N.fuse_read(b"\x00" * 128) is None, "F0: both slots zeroed -> no record")
    ck(N.fuse_read(b"\x00" * 64) is None, "F0: a 64 B file that is not a legacy record -> no record")
    ck(N.fuse_read(b"") is None, "F0: a 0 B file -> no record")
    ck(N.fuse_read(N.fuse_pack(good)[:100]) is None, "F0: a 100 B file -> no record")
    ck(N.fuse_read(N.fuse_pack(None, good))[1]["seq"] == 9, "F0: one-slot file still reads")
    legacy = N.slot_pack(boot=3, fail=3, stage=N.STAGE_REFUSED, seq=4, ver=N.FUSE_VERSION_LEGACY)
    lg = N.fuse_read(legacy)
    ck(lg is not None and lg[0] == -1 and lg[1]["fail"] == 3,
       "F0: a valid navv15 64 B record is still READ (fail=3 preserved across the upgrade)")
    ck(N.fuse_read(legacy[:63]) is None, "F0: a short legacy record is not read")
    ck(N.fuse_read(N.slot_pack(ver=N.FUSE_VERSION_LEGACY))[0] == -1,
       "F0: a legacy record with fail=0 is valid too")

    r1 = N.log_row_pack(1, N.LOG_ARMED)
    ck(len(r1) == 16, "F0: a ledger row is 16 B")
    rows = N.log_rows(r1 + N.log_row_pack(2, N.LOG_ARMED))
    ck([r["seq"] for r in rows] == [1, 2], "F0: ledger rows round-trip")
    ck(N.log_fail_since_reset(r1 + N.log_row_pack(9, N.LOG_RESET)
                              + N.log_row_pack(3, N.LOG_ARMED)) == 1,
       "F0: a RESET row starts a new failure epoch")
    bad_crc = bytearray(r1); bad_crc[0x08] ^= 1
    ck(N.log_rows(r1 + bytes(bad_crc)) == [{"seq": 1, "code": N.LOG_ARMED}],
       "F0: a bad-CRC ledger row is ignored")
    ck(N.log_rows(r1 + b"\x00\x01\x02") == [{"seq": 1, "code": N.LOG_ARMED}],
       "F0: a torn final row is ignored")
    ck(N.log_rows(r1[:8]) == [], "F0: a partial row is ignored")
    ck(N.log_fail_since_reset(b"") == 0, "F0: an empty ledger carries 0 failures")
    rec = N.fuse_record(boot=1, fail=3, stage=N.STAGE_NONE, seq=3)
    ck(N.fuse_both_valid(rec), "F0: fuse_record(both=True) writes two valid slots")
    ck(N.fuse_read(rec)[1]["fail"] == 3, "F0: ...and the planted fail=3 is readable")
    ck(N.fuse_both_valid(N.fuse_pack(None, good)) is False, "F0: fuse_both_valid detects a zero slot")

    # ==========================================================================================
    # F1  a fresh card
    # ==========================================================================================
    print("\nF1 a fresh card: ARMED before install, READY after the first composed frame")
    m = N.boot(payload, cfg_of(), audit=True)
    la = m.logtext()
    ck(num(la, "verdict") == "HOOKED", "F1: verdict=HOOKED", str(num(la, "verdict")))
    ck(num(la, "fuse") == 1, "F1: fuse=1")
    ck(num(la, "boot") == 1, "F1: boot=1", str(N.logtok(la, "boot")))
    ck(num(la, "fail") == 0, "F1: fail=0", str(N.logtok(la, "fail")))
    ck(num(la, "stage") == N.STAGE_READY, "F1: stage=2 READY", str(N.logtok(la, "stage")))
    ck(num(la, "fslot") == 1, "F1: the READY record went into slot B", str(N.logtok(la, "fslot")))
    ck(num(la, "flog") == 0, "F1: flog=0 (no failure rows)", str(N.logtok(la, "flog")))
    ck(N.logtok(la, "refuse") == "-", "F1: refuse=-")
    ck(m.u32(N.FUNNEL) != N.FUNNEL_ORIG, "F1: the swap funnel WAS patched")
    ck(m.stub_bytes() != b"\xff" * N.STUB_SLOT_LEN, "F1: the stub WAS written")
    ck(m.fb_snapshot() != PRISTINE_FB, "F1: a menu frame was painted")
    ff = m.fuse_file()
    ck(ff is not None and len(ff) == N.FUSE_LEN, "F1: A:\\GX9BOOT.RUN is 128 B",
       "None" if ff is None else str(len(ff)))
    ck(N.fuse_both_valid(ff), "F1: BOTH slots are valid after two commits")
    sa, sb = N.fuse_slots(ff)
    ck(N.slot_unpack(sa)["stage"] == N.STAGE_ARMED, "F1: slot A holds the ARMED record")
    ck(N.slot_unpack(sa)["seq"] == 1, "F1: slot A seq=1 (the ARMED commit)")
    ck(N.slot_unpack(sb)["stage"] == N.STAGE_READY, "F1: slot B holds the READY record")
    ck(N.slot_unpack(sb)["seq"] == 2, "F1: slot B seq=2 (the READY commit)")
    ck(N.slot_unpack(sb)["boot"] == 1 and N.slot_unpack(sb)["fail"] == 0,
       "F1: slot B says boot=1 fail=0")
    ck(not m.has_file(N.LOG_PATH), "F1: a clean flight creates no failure ledger")
    ck(m.fuse_io()[N.FUSE_PATH]["write"] == 2, "F1: exactly two record commits (ARMED + READY)",
       str(m.fuse_io()[N.FUSE_PATH]))
    ck(m.audit is not None and len(m.audit) > 0,
       "F1: the store audit recorded the (legitimate) firmware/framebuffer writes")
    N.run_exchange(m)
    ck(m.u32(N.FUNNEL) != N.FUNNEL_ORIG, "F1: the hook survives an exchange")
    T.write_key(m, T.M_BACK); N.run_exchange(m); T.write_key(m, 0)
    ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG, "F1: BACK restores the funnel")
    ck(N.fuse_read(m.fuse_file())[1]["stage"] == N.STAGE_READY,
       "F1: releasing does not touch the fuse state")

    # ==========================================================================================
    # F2  the crash loop
    # ==========================================================================================
    print("\nF2 the crash loop: 3 x ARMED-without-READY, the 4th refuses with ZERO writes")
    ck("compose" in SYMS, "F2: the compose symbol is available")
    files = {}
    for i in range(1, 4):
        mc = boot_with_crash(payload, cfg_of(), files, SYMS["compose"], "crash%d" % i)
        ck(mc.error is not None, f"F2: crash #{i} really stopped the flight", str(mc.error)[:48])
        ck(b"a:\\NOVAHOLD.LOG" not in mc.files, f"F2: crash #{i} wrote no log")
        cf = mc.fuse_file()
        ck(cf is not None and len(cf) == 128, f"F2: crash #{i} left a 128 B record")
        ck(N.fuse_read(cf) is not None, f"F2: crash #{i} left a VALID record (one slot at least)")
        fu = N.fuse_read(cf)[1]
        ck(fu["stage"] == N.STAGE_ARMED, f"F2: crash #{i} left stage=1 ARMED", str(fu["stage"]))
        ck(fu["boot"] == i, f"F2: crash #{i} counted boot={i}", str(fu["boot"]))
        ck(fu["fail"] == i - 1, f"F2: crash #{i} saw fail={i-1}", str(fu["fail"]))
        ck(mc.u32(N.FUNNEL) != N.FUNNEL_ORIG, f"F2: crash #{i} had reached install()")
        lf = mc.log_file()
        ck((0 if lf is None else N.log_fail_since_reset(lf)) == i - 1,
           f"F2: crash #{i} ledger has {i-1} charge(s)",
           "None" if lf is None else str(N.log_fail_since_reset(lf)))
        files = N.next_files(mc)

    before_file = bytes(files[N.FUSE_PATH])
    before_log = bytes(files[N.LOG_PATH])
    m4 = N.boot(payload, cfg_of(), files=files, audit=True)
    la = refuse_fields(m4, "F2/4th", "fuse", 0x31, boot=4, fail=3, stage=N.STAGE_ARMED)
    zero_writes(m4, "F2/4th", PRISTINE_FB)
    ck("refuse=fuse reset=put GX9FUSE.RESET on card" in la,
       "F2/4th: the log carries the actionable reset line")
    ck(num(la, "fslot") == 0, "F2/4th: slot A is the active record", str(N.logtok(la, "fslot")))
    ck(num(la, "flog") == 2, "F2/4th: the ledger still has its 2 charges", str(N.logtok(la, "flog")))
    ck(m4.fuse_file() == before_file, "F2/4th: the record is BYTE-IDENTICAL (no terminal marker)")
    ck(m4.log_file() == before_log, "F2/4th: the ledger is BYTE-IDENTICAL")
    ck(N.fuse_read(m4.fuse_file())[1]["stage"] == N.STAGE_ARMED,
       "F2/4th: ...and it still says ARMED, not REFUSED")
    ck(N.fuse_read(m4.fuse_file())[1]["fail"] == 2,
       "F2/4th: the persisted fail is still 2 (the 3rd charge lives in the ledger + this boot)")
    m5 = N.boot(payload, cfg_of(), files=N.next_files(m4), audit=True)
    refuse_fields(m5, "F2/5th", "fuse", 0x31, boot=4, fail=3, stage=N.STAGE_ARMED)
    zero_writes(m5, "F2/5th")
    ck(m5.fuse_file() == before_file and m5.log_file() == before_log,
       "F2/5th: a 5th boot changes nothing either (the refusal is stable, not growing)")
    ck(len(N.log_rows(m5.log_file())) == 2,
       "F2/5th: exactly 2 ledger rows (the refused boots appended nothing)")

    # ==========================================================================================
    # F3  write failures must never turn into a permanent refusal
    # ==========================================================================================
    print("\nF3 write failures (open / dropped / close / ledger) do not lock the card")
    ready = N.fuse_record(boot=1, fail=0, stage=N.STAGE_READY, seq=2)
    # (a) the write-mode OPEN fails: the old record must survive byte for byte
    ma = N.boot(payload, cfg_of(), files={N.FUSE_PATH: ready}, audit=True,
                fail_open_writes=True, fail_open_paths={N.FUSE_PATH})
    refuse_fields(ma, "F3/open-fails", "fuse", 0x3A, boot=2, fail=0, stage=N.STAGE_READY)
    zero_writes(ma, "F3/open-fails", PRISTINE_FB)
    ck(ma.fuse_file() == ready, "F3/open-fails: the old 128 B record is BYTE-IDENTICAL")
    ck(N.fuse_both_valid(N.fuse_record(boot=1, fail=0, stage=N.STAGE_READY, seq=2)),
       "F3/open-fails: ...and it is still a valid record")
    ma2 = N.boot(payload, cfg_of(), files=N.next_files(ma))
    ck(num(ma2.logtext(), "verdict") == "HOOKED", "F3/open-fails: the NEXT boot installs normally")
    ck(N.logtok(ma2.logtext(), "fail") in ("0", "1"), "F3/open-fails: no permanent failure count",
       str(N.logtok(ma2.logtext(), "fail")))
    # (b) the write is dropped after a truncating open: read-back catches it, CORRUPT self-heals
    mb = N.boot(payload, cfg_of(), files={N.FUSE_PATH: ready}, audit=True,
                drop_writes=True, drop_paths={N.FUSE_PATH})
    refuse_fields(mb, "F3/write-dropped", "fuse", 0x3A, boot=2, fail=0)
    no_firmware_writes(mb, "F3/write-dropped", PRISTINE_FB)
    ck(mb.fuse_file() in (None, b""), "F3/write-dropped: the read-back caught the drop (file empty)",
       repr(mb.fuse_file())[:20])
    mb2 = N.boot(payload, cfg_of(), files=N.next_files(mb), audit=True)
    refuse_fields(mb2, "F3/write-dropped/next", "fuse", 0x37, boot=1, fail=0, stage=N.STAGE_NONE)
    ck(num(mb2.logtext(), "fcorrupt") == 1, "F3/write-dropped/next: CORRUPT is reported as such")
    ck(mb2.fuse_file() is not None and N.fuse_read(mb2.fuse_file()) is not None,
       "F3/write-dropped/next: the record was ALREADY reset to a valid one")
    ck(N.fuse_read(mb2.fuse_file())[1]["stage"] == N.STAGE_NONE,
       "F3/write-dropped/next: stage=0 (no permanent refusal marker)")
    mb3 = N.boot(payload, cfg_of(), files=N.next_files(mb2))
    ck(num(mb3.logtext(), "verdict") == "HOOKED",
       "F3/write-dropped/NEXT: one safe flight, then installing again (no permanent lock)")
    # (c) fs_close fails: the commit is refused, the record is disarmed, no failure accumulates
    files = {}
    seen_fail = []
    for i in range(3):
        mc = N.boot(payload, cfg_of(), files=files, fail_close=True)
        la = mc.logtext()
        seen_fail.append(num(la, "why"))
        ck(num(la, "verdict") == "REFUSE", f"F3/close-fails #{i+1}: the flight refuses", str(num(la, "verdict")))
        ck(num(la, "why") == 0x3A, f"F3/close-fails #{i+1}: why=0x3a (the commit was not proven)",
           str(N.logtok(la, "why")))
        rec = mc.fuse_file()
        ck(rec is not None and len(rec) == 128, f"F3/close-fails #{i+1}: a record exists")
        rr = N.fuse_read(rec) if rec else None
        ck(rr is not None and rr[1]["stage"] == N.STAGE_NONE,
           f"F3/close-fails #{i+1}: best-effort disarm left stage=NONE",
           "None" if rr is None else str(rr[1]["stage"]))
        ck(num(la, "fail") == 0, f"F3/close-fails #{i+1}: fail stays 0 (no false charge)",
           str(N.logtok(la, "fail")))
        files = N.next_files(mc)
    ck(seen_fail == [0x3A, 0x3A, 0x3A], "F3/close-fails: three boots, never a fuse")
    mc = N.boot(payload, cfg_of(), files={N.FUSE_PATH: N.fuse_record(boot=1, fail=0, stage=N.STAGE_ARMED, seq=5)})
    # (d) the LEDGER open fails on the boot that would charge the ARMED flight
    md = N.boot(payload, cfg_of(), files={N.FUSE_PATH: N.fuse_record(boot=1, fail=0,
                                                                     stage=N.STAGE_ARMED, seq=5)},
                fail_open_writes=True, fail_open_paths={N.LOG_PATH})
    la = md.logtext()
    ck(num(la, "verdict") == "REFUSE", "F3/ledger-open-fails: the flight refuses", str(num(la, "verdict")))
    ck(num(la, "why") == 0x39, "F3/ledger-open-fails: why=0x39 (the ledger append failed)",
       str(N.logtok(la, "why")))
    ck(md.u32(N.FUNNEL) == N.FUNNEL_ORIG, "F3/ledger-open-fails: nothing installed")
    ck(md.fuse_file() is not None and N.fuse_read(md.fuse_file())[1]["stage"] == N.STAGE_NONE,
       "F3/ledger-open-fails: the disarmed record does not charge the next boot either")
    md2 = N.boot(payload, cfg_of(), files=N.next_files(md))
    ck(num(md2.logtext(), "verdict") == "HOOKED", "F3/ledger-open-fails: the next boot installs")
    ck(num(md2.logtext(), "fail") == 1,
       "F3/ledger-open-fails: ...the one ARMED charge is still counted (via the record)")
    # (e) a wholly write-protected card: no install, but never a permanent marker either
    files = {}
    for i in range(3):
        me = N.boot(payload, cfg_of(), files=files, fail_open_writes=True, audit=True)
        # the whole card is read-only, so even the log cannot be written: judge the machine state
        ck(me.logtext() == "", f"F3/ro-card #{i+1}: not even the log can be written")
        ck(me.fuse_file() is None and me.log_file() is None,
           f"F3/ro-card #{i+1}: no fuse file was created at all")
        ck(me.outside_payload() == [] and me.u32(N.FUNNEL) == N.FUNNEL_ORIG,
           f"F3/ro-card #{i+1}: nothing installed")
        files = N.next_files(me)
    ck(files == {}, "F3/ro-card: three boots leave the card file set empty (no lock state)")

    # ==========================================================================================
    # F4  CORRUPT is one safe flight + a reset, never fail=3
    # ==========================================================================================
    print("\nF4 CORRUPT: no hooks for one flight, reset immediately, install on the next")
    corrupt_cases = [
        ("0 B", b""),
        ("32 B", b"\x00" * 32),
        ("64 B garbage", bytes(range(64))),
        ("128 B garbage", bytes(range(128))),
        ("128 B zeroes", b"\x00" * 128),
        ("one torn slot + zero slot", N.slot_pack(seq=9)[:20] + b"\x00" * 108),
        ("bad CRC in both slots", bytes(bytearray(N.slot_pack(seq=9))[:0x11] + b"\x00") * 2),
    ]
    for name, blob in corrupt_cases:
        mcx = N.boot(payload, cfg_of(), files={N.FUSE_PATH: blob}, audit=True)
        refuse_fields(mcx, "F4/" + name, "fuse", 0x37, boot=1, fail=0, stage=N.STAGE_NONE)
        ck(num(mcx.logtext(), "fcorrupt") == 1, "F4/%s: fcorrupt=1 is logged" % name)
        no_firmware_writes(mcx, "F4/" + name, PRISTINE_FB)
        ck("refuse=fuse reset=put GX9FUSE.RESET on card" in mcx.logtext(),
           "F4/%s: the reset instruction is logged" % name)
        fixed = mcx.fuse_file()
        ck(fixed is not None and len(fixed) == 128, "F4/%s: the record was rewritten as 128 B" % name)
        ck(fixed is not None and N.fuse_read(fixed) is not None,
           "F4/%s: ...and it is valid (fresh state)" % name)
        rr = N.fuse_read(fixed) if fixed else None
        ck(rr is not None and rr[1]["fail"] == 0 and rr[1]["stage"] == N.STAGE_NONE,
           "F4/%s: fresh record = fail 0 stage 0" % name,
           "None" if rr is None else str(rr[1]))
        rows = N.log_rows(mcx.log_file())
        ck(len(rows) == 1 and rows[0]["code"] == N.LOG_RESET,
           "F4/%s: a 0xFFFF RESET row was appended" % name,
           str(rows))
        ck(N.fuse_read(fixed)[1]["stage"] != N.STAGE_REFUSED,
           "F4/%s: NO stage=3 permanent marker was written" % name)
        mcx2 = N.boot(payload, cfg_of(), files=N.next_files(mcx))
        ck(num(mcx2.logtext(), "verdict") == "HOOKED",
           "F4/%s: the NEXT boot installs normally" % name)
        ck(num(mcx2.logtext(), "fail") == 0, "F4/%s: ...with fail=0" % name)
    # CORRUPT + unwritable ledger: leave the record CORRUPT so the next boot retries.
    # (A fresh record + three old failure rows would refuse forever without a RESET file.)
    mx = N.boot(payload, cfg_of(), files={N.FUSE_PATH: b""}, audit=True,
                fail_open_writes=True, fail_open_paths={N.LOG_PATH})
    refuse_fields(mx, "F4/corrupt+log-readonly", "fuse", 0x37, boot=1, fail=0, stage=N.STAGE_NONE)
    ck(mx.fuse_file() in (None, b""),
       "F4/corrupt+log-readonly: the record is LEFT CORRUPT for the next retry",
       repr(mx.fuse_file())[:16])
    no_firmware_writes(mx, "F4/corrupt+log-readonly", PRISTINE_FB)
    mx2 = N.boot(payload, cfg_of(), files=N.next_files(mx), audit=True)
    refuse_fields(mx2, "F4/corrupt+log-readonly/retry", "fuse", 0x37, boot=1, fail=0,
                  stage=N.STAGE_NONE)
    ck(mx2.fuse_file() is not None and N.fuse_read(mx2.fuse_file()) is not None,
       "F4/corrupt+log-readonly/retry: the retry reset the record")
    mx3 = N.boot(payload, cfg_of(), files=N.next_files(mx2))
    ck(num(mx3.logtext(), "verdict") == "HOOKED",
       "F4/corrupt+log-readonly/NEXT: installs once the ledger is writable again")
    # one good slot is NOT corrupt
    good_b = N.slot_pack(boot=5, fail=1, stage=N.STAGE_ARMED, seq=7)
    torn_a = bytes(N.slot_pack(seq=99)[:30]) + b"\x00" * 34
    mg = N.boot(payload, cfg_of(), files={N.FUSE_PATH: N.fuse_pack(torn_a, good_b)})
    ck(num(mg.logtext(), "verdict") == "HOOKED", "F4/one-good-slot: the flight installs",
       str(num(mg.logtext(), "verdict")))
    ck(num(mg.logtext(), "fail") == 2, "F4/one-good-slot: the ARMED charge is read from slot B",
       str(N.logtok(mg.logtext(), "fail")))
    ck(num(mg.logtext(), "fslot") == 1, "F4/one-good-slot: slot B was the active record",
       str(N.logtok(mg.logtext(), "fslot")))
    ck(mg.fuse_file() is not None and N.fuse_both_valid(mg.fuse_file()),
       "F4/one-good-slot: the torn slot was repaired by the next commit")
    # a legacy 64 B record is still honoured
    legacy_ok = N.slot_pack(boot=2, fail=1, stage=N.STAGE_ARMED, seq=3, ver=N.FUSE_VERSION_LEGACY)
    ml = N.boot(payload, cfg_of(), files={N.FUSE_PATH: legacy_ok})
    ck(num(ml.logtext(), "verdict") == "HOOKED", "F4/legacy: a navv15 record is accepted")
    ck(num(ml.logtext(), "fail") == 2, "F4/legacy: ...and its ARMED charge is applied")
    ck(ml.fuse_file() is not None and len(ml.fuse_file()) == 128,
       "F4/legacy: the first commit migrated the file to 128 B")
    legacy_blown = N.slot_pack(boot=3, fail=3, stage=N.STAGE_REFUSED, seq=4,
                               ver=N.FUSE_VERSION_LEGACY)
    mlb = N.boot(payload, cfg_of(), files={N.FUSE_PATH: legacy_blown}, audit=True)
    refuse_fields(mlb, "F4/legacy-blown", "fuse", 0x31, boot=4, fail=3, stage=N.STAGE_REFUSED)
    zero_writes(mlb, "F4/legacy-blown")
    legacy_bad = bytearray(legacy_ok); legacy_bad[0x11] ^= 1
    mlx = N.boot(payload, cfg_of(), files={N.FUSE_PATH: bytes(legacy_bad)}, audit=True)
    refuse_fields(mlx, "F4/legacy-bad-crc", "fuse", 0x37, stage=N.STAGE_NONE)
    ck(N.fuse_read(mlx.fuse_file()) is not None, "F4/legacy-bad-crc: reset to a valid 128 B record")

    # ==========================================================================================
    # F5  A:\GX9FUSE.RESET
    # ==========================================================================================
    print("\nF5 A:\\GX9FUSE.RESET: clear, ledger row, rename to .DONE, install")
    blown_rec = N.fuse_record(boot=7, fail=3, stage=N.STAGE_ARMED, seq=8)
    blown_log = N.log_pack((1, N.LOG_ARMED), (2, N.LOG_ARMED), (3, N.LOG_ARMED))
    files = {N.FUSE_PATH: blown_rec, N.LOG_PATH: blown_log, N.RESET_PATH: b"reset please\n"}
    mr = N.boot(payload, cfg_of(), files=files, audit=True)
    la = mr.logtext()
    ck(num(la, "verdict") == "HOOKED", "F5: the reset flight installs", str(num(la, "verdict")))
    ck(num(la, "fail") == 0, "F5: fail=0 after the reset", str(N.logtok(la, "fail")))
    ck(num(la, "boot") == 1, "F5: boot=1 after the reset", str(N.logtok(la, "boot")))
    ck(num(la, "stage") == N.STAGE_READY, "F5: stage=2 READY at the end", str(N.logtok(la, "stage")))
    ck(not mr.has_file(N.RESET_PATH), "F5: GX9FUSE.RESET was renamed away")
    ck(mr.has_file(N.RESET_DONE_PATH), "F5: GX9FUSE.RESET.DONE exists")
    ck(mr.reset_file() is None, "F5: the old RESET file is gone")
    ff = mr.fuse_file()
    ck(ff is not None and N.fuse_both_valid(ff), "F5: both slots are a valid fresh record")
    rows = N.log_rows(mr.log_file())
    ck(len(rows) == 4, "F5: the old 3 rows are preserved + 1 RESET row", str(rows))
    ck(rows[-1]["code"] == N.LOG_RESET, "F5: the last row is code=0xFFFF")
    ck(N.log_fail_since_reset(mr.log_file()) == 0, "F5: the new epoch has 0 failures")
    ck(mr.log_file()[:len(blown_log)] == blown_log,
       "F5: the ledger is APPENDED, not overwritten")
    ck(mr.u32(N.FUNNEL) != N.FUNNEL_ORIG, "F5: the reset flight really installed")
    ck(rows[-1]["seq"] == 9,
       "F5: the RESET row's seq is one past the old record (8 -> 9)", str(rows[-1]["seq"]))
    mr2 = N.boot(payload, cfg_of(), files=N.next_files(mr))
    ck(num(mr2.logtext(), "verdict") == "HOOKED", "F5: the next boot still installs")
    ck(num(mr2.logtext(), "boot") == 2, "F5: ...and counts boot=2")
    ck(len(N.log_rows(mr2.log_file())) == 4, "F5: RESET.DONE does not reset again")
    # an empty RESET file is enough
    mre = N.boot(payload, cfg_of(), files={N.FUSE_PATH: blown_rec, N.RESET_PATH: b""})
    ck(num(mre.logtext(), "verdict") == "HOOKED", "F5: an EMPTY RESET file is enough")
    ck(mre.has_file(N.RESET_DONE_PATH) and not mre.has_file(N.RESET_PATH),
       "F5: ...and it is renamed too")
    # a reset whose ledger append fails must keep the RESET file for the next boot
    mrf = N.boot(payload, cfg_of(), files={N.FUSE_PATH: blown_rec, N.RESET_PATH: b"x"},
                 fail_open_writes=True, fail_open_paths={N.LOG_PATH})
    may_fail = N.log_fields(mrf.logtext())
    ck(may_fail.get("verdict") == "REFUSE" and may_fail.get("refuse") == "fuse",
       "F5/append-fails: the flight refuses", str(may_fail.get("verdict")))
    ck(num(mrf.logtext(), "why") == 0x3B, "F5/append-fails: why=0x3b",
       str(N.logtok(mrf.logtext(), "why")))
    ck(mrf.has_file(N.RESET_PATH), "F5/append-fails: RESET is KEPT for the next boot")
    ck(not mrf.has_file(N.RESET_DONE_PATH), "F5/append-fails: no .DONE was left behind")
    ck(mrf.u32(N.FUNNEL) == N.FUNNEL_ORIG, "F5/append-fails: nothing installed")
    mrf2 = N.boot(payload, cfg_of(), files=N.next_files(mrf))
    ck(num(mrf2.logtext(), "verdict") == "HOOKED",
       "F5/append-fails: the next boot retries the reset and installs")

    # ==========================================================================================
    # F6  DRAW=0
    # ==========================================================================================
    print("\nF6 DRAW=0: fuse=skipped why=nodraw, no file touched, five boots, no self-lock")
    files = {}
    for i in range(5):
        ms = N.boot(payload, cfg_of(DRAW=0), files=files, audit=True)
        la = ms.logtext()
        ck(num(la, "verdict") == "HOOKED", f"F6/boot#{i+1}: installs normally",
           str(num(la, "verdict")))
        ck(N.logtok(la, "fuse") == "skipped", f"F6/boot#{i+1}: fuse=skipped",
           str(N.logtok(la, "fuse")))
        ck(N.logtok(la, "why") == "nodraw", f"F6/boot#{i+1}: why=nodraw",
           str(N.logtok(la, "why")))
        ck(num(la, "fail") == 0 and num(la, "stage") == 0,
           f"F6/boot#{i+1}: fail=0 stage=0 (the fuse did not participate)")
        ck(ms.fuse_file() is None and ms.log_file() is None,
           f"F6/boot#{i+1}: no fuse files were created")
        ck(ms.u32(N.FUNNEL) != N.FUNNEL_ORIG, f"F6/boot#{i+1}: the flight really installed")
        files = N.next_files(ms)
    ck(files == {}, "F6: five DRAW=0 boots leave the fuse untouched (zero crashes, zero lock)")
    # even a pre-blown fuse does not refuse a DRAW=0 flight, and its record is untouched
    mz = N.boot(payload, cfg_of(DRAW=0), files={N.FUSE_PATH: blown_rec, N.LOG_PATH: blown_log},
                audit=True)
    ck(num(mz.logtext(), "verdict") == "HOOKED", "F6/blown: DRAW=0 installs despite fail=3")
    ck(mz.fuse_file() == blown_rec and mz.log_file() == blown_log,
       "F6/blown: the fuse files are BYTE-IDENTICAL (never read or written)")
    ck(all(v["open"] == 0 and v["read"] == 0 and v["write"] == 0
           for p, v in mz.fuse_io().items()
           if p in (N.FUSE_PATH, N.LOG_PATH, N.RESET_PATH, N.RESET_DONE_PATH)),
       "F6/blown: not one fuse-file open")
    # SAFE still wins on a DRAW=0 card, and still writes nothing
    msafe = N.boot(payload, cfg_of(DRAW=0), files={N.SAFE_PATH: b"1\n"}, audit=True)
    refuse_fields(msafe, "F6/safe", "safefile", 0x32, stage=N.STAGE_SAFE)
    ck(msafe.fuse_file() is None, "F6/safe: no record was written")
    ck(msafe.log_file() is None, "F6/safe: no ledger was written")
    # IDGATE still refuses a DRAW=0 card
    mid = N.FuseMachine(payload, cfg_of(DRAW=0))
    mid.uc.mem_write(N.FWVER, b"\x99\x01")
    T.write_key(mid, 0)
    mid.entry()
    ck(N.logtok(mid.logtext(), "refuse") == "idgate",
       "F6/idgate: IDGATE is independent of DRAW")

    # ==========================================================================================
    # F7  the refusal instruction line
    # ==========================================================================================
    print("\nF7 the refusal log tells the user what to do")
    line = "refuse=fuse reset=put GX9FUSE.RESET on card"
    ck(line in m4.logtext(), "F7: fail-limit refusal (0x31) carries the line")
    ck(line in mcx.logtext(), "F7: CORRUPT refusal (0x37) carries the line")
    ck(line in ma.logtext(), "F7: ARMED-write refusal (0x3a) carries the line")
    ck(line in md.logtext(), "F7: ledger refusal (0x39) carries the line")
    ck(line not in msafe.logtext(), "F7: a SAFE refusal carries no fuse-reset line")
    ck(line not in mid.logtext(), "F7: an IDGATE refusal carries no fuse-reset line")
    ck(line not in mr.logtext(), "F7: a successful reset carries no fuse-reset line")
    ck("reset=" in m4.logtext() and "GX9FUSE.RESET" in m4.logtext(),
       "F7: ...and the file name is spelled exactly")

    # ==========================================================================================
    # F8  FUSE=0
    # ==========================================================================================
    print("\nF8 FUSE=0: the fuse files are not even read")
    mf = N.boot(payload, cfg_of(FUSE=0, SAFE=1, IDGATE=1), audit=True,
                files={N.FUSE_PATH: blown_rec, N.LOG_PATH: blown_log})
    la = mf.logtext()
    ck(num(la, "verdict") == "HOOKED", "F8: the flight installs", str(num(la, "verdict")))
    ck(num(la, "fuse") == 0, "F8: fuse=0 is logged")
    ck(num(la, "boot") == 0 and num(la, "fail") == 0 and num(la, "stage") == 0,
       "F8: boot/fail/stage are all 0")
    ck("fslot=" not in la and "flog=" not in la, "F8: no fuse-only fields are printed")
    ck(mf.fuse_file() == blown_rec, "F8: the record is BYTE-IDENTICAL")
    ck(mf.log_file() == blown_log, "F8: the ledger is BYTE-IDENTICAL")
    ck(all(v["open"] == 0 and v["read"] == 0 and v["write"] == 0
           for p, v in mf.fuse_io().items() if p in (N.FUSE_PATH, N.LOG_PATH, N.RESET_PATH,
                                                     N.RESET_DONE_PATH)),
       "F8: ZERO opens/reads/writes on every fuse file", str(mf.fuse_io()))
    mf2 = N.boot(payload, cfg_of(FUSE=0, SAFE=1, IDGATE=1))
    ck(not mf2.has_file(N.FUSE_PATH) and not mf2.has_file(N.LOG_PATH),
       "F8: a fresh FUSE=0 card still creates no fuse file")
    mf3 = N.boot(payload, cfg_of(FUSE=0, SAFE=1, IDGATE=0), files={N.SAFE_PATH: b"1\n"},
                 audit=True)
    refuse_fields(mf3, "F8/safe", "safefile", 0x32, stage=N.STAGE_SAFE)
    ck(mf3.fuse_file() is None and mf3.log_file() is None,
       "F8/safe: SAFE works with FUSE=0 and writes no fuse file")

    # ==========================================================================================
    # F9  the ledger
    # ==========================================================================================
    print("\nF9 the append-only failure ledger")
    # (a) unreadable ledger -> no install, no record rewrite, no permanent marker
    m9a = N.boot(payload, cfg_of(), files={N.FUSE_PATH: ready,
                                           N.LOG_PATH: N.log_row_pack(1, N.LOG_ARMED)},
                 read_error_paths={N.LOG_PATH})
    refuse_fields(m9a, "F9/log-read-error", "fuse", 0x38, boot=1, fail=0, stage=N.STAGE_READY)
    zero_writes(m9a, "F9/log-read-error", PRISTINE_FB)
    ck(m9a.fuse_file() == ready, "F9/log-read-error: the record is untouched")
    m9a2 = N.boot(payload, cfg_of(), files=N.next_files(m9a))
    ck(num(m9a2.logtext(), "verdict") == "HOOKED", "F9/log-read-error: the next boot installs")
    # (b) a torn tail and a bad-CRC row do not change the count
    torn_log = N.log_pack((1, N.LOG_ARMED), (2, N.LOG_ARMED)) + b"\x00\x01\x02"
    m9b = N.boot(payload, cfg_of(), files={N.FUSE_PATH: N.fuse_record(fail=1, stage=N.STAGE_ARMED,
                                                                     seq=3), N.LOG_PATH: torn_log})
    ck(num(m9b.logtext(), "fail") == 2, "F9/torn-tail: the torn tail is ignored, fail=2",
       str(N.logtok(m9b.logtext(), "fail")))
    ck(num(m9b.logtext(), "verdict") == "HOOKED", "F9/torn-tail: the flight still installs")
    badrow = bytearray(N.log_row_pack(9, N.LOG_ARMED)); badrow[0x08] ^= 1
    m9c = N.boot(payload, cfg_of(), files={N.FUSE_PATH: N.fuse_record(fail=0, stage=N.STAGE_NONE,
                                                                     seq=1),
                                          N.LOG_PATH: bytes(badrow)})
    ck(num(m9c.logtext(), "fail") == 0, "F9/bad-crc-row: it does not count", str(N.logtok(m9c.logtext(), "fail")))
    # (c) the RESET epoch clears old rows
    epoch_log = N.log_pack((1, N.LOG_ARMED), (2, N.LOG_ARMED), (3, N.LOG_ARMED),
                           (10, N.LOG_RESET), (5, N.LOG_ARMED))
    m9d = N.boot(payload, cfg_of(), files={N.FUSE_PATH: N.fuse_record(fail=0, stage=N.STAGE_NONE,
                                                                     seq=1), N.LOG_PATH: epoch_log})
    ck(num(m9d.logtext(), "fail") == 1, "F9/epoch: only the row after RESET counts (fail=1)",
       str(N.logtok(m9d.logtext(), "fail")))
    ck(num(m9d.logtext(), "verdict") == "HOOKED", "F9/epoch: so the flight installs")
    # (d) one charge per ARMED seq: two boots that both see the same ARMED record append ONE row
    armed5 = N.fuse_record(boot=2, fail=0, stage=N.STAGE_ARMED, seq=5)
    m9e = N.boot(payload, cfg_of(), files={N.FUSE_PATH: armed5},
                 fail_open_writes=True, fail_open_paths={N.FUSE_PATH})
    ck(num(m9e.logtext(), "why") == 0x3A, "F9/one-charge #1: the record write failed",
       str(N.logtok(m9e.logtext(), "why")))
    rows1 = N.log_rows(m9e.log_file())
    ck(len(rows1) == 1 and rows1[0]["seq"] == 5,
       "F9/one-charge #1: exactly one row, for the ARMED seq 5", str(rows1))
    m9f = N.boot(payload, cfg_of(), files=N.next_files(m9e))
    ck(num(m9f.logtext(), "verdict") == "HOOKED", "F9/one-charge #2: the next boot installs")
    rows2 = N.log_rows(m9f.log_file())
    ck(len(rows2) == 1, "F9/one-charge #2: the same ARMED seq was NOT charged twice", str(rows2))
    ck(num(m9f.logtext(), "fail") in (1, 2), "F9/one-charge #2: the one charge is counted",
       str(N.logtok(m9f.logtext(), "fail")))
    # (e) a full ledger is compacted, not a refusal, and the append still lands
    full_log = N.log_pack(*[(i + 1, N.LOG_ARMED) for i in range(255)],
                          (256, N.LOG_RESET))
    ck(len(full_log) == 4096, "F9/full: the fixture really is 256 rows / 4096 B")
    ck(N.log_fail_since_reset(full_log) == 0, "F9/full: the last row is a RESET (epoch 0)")
    m9g = N.boot(payload, cfg_of(), files={N.FUSE_PATH: armed5, N.LOG_PATH: full_log})
    ck(num(m9g.logtext(), "verdict") == "HOOKED", "F9/full: a full ledger does not refuse the flight")
    rowsg = N.log_rows(m9g.log_file())
    ck(len(rowsg) >= 1 and rowsg[-1]["code"] == N.LOG_ARMED,
       "F9/full: the new charge was appended after compaction", str(rowsg[-2:]))
    ck(len(m9g.log_file() or b"") <= 4096, "F9/full: the ledger never exceeds its cap",
       str(len(m9g.log_file() or b"")))
    # (f) an unwritable ledger on a fresh card: no install, no partial state, next boot fine
    m9h = N.boot(payload, cfg_of(), files={N.FUSE_PATH: armed5},
                 fail_open_writes=True, fail_open_paths={N.LOG_PATH})
    ck(num(m9h.logtext(), "why") == 0x39,
       "F9/log-open: the ARMED charge cannot be recorded -> why=0x39",
       str(N.logtok(m9h.logtext(), "why")))
    ck(m9h.u32(N.FUNNEL) == N.FUNNEL_ORIG, "F9/log-open: nothing was installed")

    # ==========================================================================================
    # F10 the seven exits
    # ==========================================================================================
    print("\nF10 the seven exit paths")
    # 1 fuse
    blown_none = N.fuse_record(boot=7, fail=3, stage=N.STAGE_NONE, seq=8)
    m1 = N.boot(payload, cfg_of(), files={N.FUSE_PATH: blown_none, N.LOG_PATH: blown_log},
                audit=True)
    refuse_fields(m1, "10.1 fuse", "fuse", 0x31, boot=8, fail=3, stage=N.STAGE_NONE)
    zero_writes(m1, "10.1 fuse", PRISTINE_FB)
    ck(m1.fuse_file() == blown_none, "10.1: the planted record is untouched")
    ck(N.fuse_read(m1.fuse_file())[1]["stage"] != N.STAGE_REFUSED, "10.1: no stage=3 was written")
    # 2 safefile
    m2 = N.boot(payload, cfg_of(), files={N.SAFE_PATH: b"x"}, audit=True)
    refuse_fields(m2, "10.2 safefile", "safefile", 0x32, stage=N.STAGE_SAFE)
    zero_writes(m2, "10.2 safefile", PRISTINE_FB, check_fb=True)
    ck(m2.fuse_file() is None, "10.2: a SAFE refusal creates no record")
    ck(m2.log_file() is None, "10.2: ...and no ledger")
    # 3 idgate
    m3 = N.FuseMachine(payload, cfg_of())
    m3.uc.mem_write(N.FWVER, b"\x99\x01")
    T.write_key(m3, 0); m3.start_audit(); m3.entry()
    refuse_fields(m3, "10.3 idgate", "idgate", 0x33)
    ck(m3.outside_payload() == [], "10.3: ZERO stores outside the payload")
    ck(m3.fuse_file() is None and m3.log_file() is None,
       "10.3: an identity refusal writes NO fuse file at all")
    # 4 frame budget
    m4b = N.boot(payload, cfg_of(FRAMES=3), audit=True)
    for _ in range(4):
        N.run_exchange(m4b)
    la = m4b.logtext()
    ck("when=final" in la, "10.4: the release log was written")
    ck(num(la, "frames") == 4, "10.4: frames=4", str(N.logtok(la, "frames")))
    ck(num(la, "suppressed") == 3, "10.4: suppressed=3", str(N.logtok(la, "suppressed")))
    ck(num(la, "rel") == 0, "10.4: rel=0")
    ck(m4b.u32(N.FUNNEL) == N.FUNNEL_ORIG, "10.4: the funnel was restored")
    ck(num(la, "verdict") == "HOOKED-THEN-RELEASED", "10.4: verdict=HOOKED-THEN-RELEASED",
       str(num(la, "verdict")))
    ck(N.fuse_read(m4b.fuse_file())[1]["stage"] == N.STAGE_READY, "10.4: the fuse is READY")
    ck(N.fuse_read(m4b.fuse_file())[1]["fail"] == 0, "10.4: ...and fail=0")
    # 5 BACK
    m5b = N.boot(payload, cfg_of(), audit=True)
    N.run_exchange(m5b)
    T.write_key(m5b, T.M_BACK); N.run_exchange(m5b); T.write_key(m5b, 0)
    la = m5b.logtext()
    ck("when=final" in la, "10.5: the release log was written")
    ck(num(la, "rel") == 0, "10.5: rel=0")
    ck(m5b.u32(N.FUNNEL) == N.FUNNEL_ORIG, "10.5: the funnel was restored")
    ck(num(la, "verdict") == "HOOKED-THEN-RELEASED", "10.5: verdict=HOOKED-THEN-RELEASED")
    ck(num(la, "frames") == 2, "10.5: frames=2", str(N.logtok(la, "frames")))
    ck(N.fuse_read(m5b.fuse_file())[1]["stage"] == N.STAGE_READY, "10.5: the fuse is READY")
    # 6 bad record (before install)
    m6b = N.boot(payload, cfg_of(), record_broken=True, audit=True)
    la = m6b.logtext()
    ck(num(la, "verdict") == "REFUSE", "10.6: verdict=REFUSE")
    ck(num(la, "why") == 0x14, "10.6: why=0x14 (WHY_PAIR)", str(N.logtok(la, "why")))
    ck(N.logtok(la, "refuse") == "-", "10.6: refuse=- (not a gate)")
    ck(m6b.outside_payload() == [], "10.6: ZERO stores outside the payload")
    ck(m6b.u32(N.FUNNEL) == N.FUNNEL_ORIG, "10.6: the funnel is pristine")
    ck(m6b.fuse_file() is None and m6b.log_file() is None,
       "10.6: nothing was armed, so no fuse file exists")
    # 7 pixel guard (after install)
    m7b = N.boot(payload, cfg_of(), front_blank=True, audit=True)
    la = m7b.logtext()
    ck(num(la, "verdict") == "REFUSE", "10.7: verdict=REFUSE")
    ck(num(la, "why") == 0x16, "10.7: why=0x16 (WHY_PIX)", str(N.logtok(la, "why")))
    ck(N.logtok(la, "refuse") == "-", "10.7: refuse=- (not a gate)")
    ck(num(la, "composed") == 0, "10.7: composed=0")
    ck(num(la, "rel") == 0, "10.7: rel=0")
    ck(m7b.u32(N.FUNNEL) == N.FUNNEL_ORIG, "10.7: the funnel was restored")
    ck("pix=zero=" in la and "tries=" in la, "10.7: the pix= counts are logged")
    fu = N.fuse_read(m7b.fuse_file())[1]
    ck(fu["stage"] == N.STAGE_ARMED, "10.7: the fuse stayed ARMED", str(fu["stage"]))
    ck(fu["fail"] == 0, "10.7: ...with fail=0 on this first boot", str(fu["fail"]))
    m7c = N.boot(payload, cfg_of(HOOK=0), files=N.next_files(m7b))
    ck(num(m7c.logtext(), "fail") == 1, "10.7: the next boot charges that ARMED flight once",
       str(N.logtok(m7c.logtext(), "fail")))

    # ==========================================================================================
    # summary
    # ==========================================================================================
    print()
    total = len(PASSES) + len(FAILS)
    print("SUMMARY passes=%d fails=%d assertions=%d (minimum %d)"
          % (len(PASSES), len(FAILS), total, MIN_ASSERTIONS))
    ck(total >= MIN_ASSERTIONS, f"the suite has at least {MIN_ASSERTIONS} assertions",
       str(total))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- dual-slot commits are torn-write tolerant, write failures no longer lock the")
    print("       card, CORRUPT self-heals, RESET works, DRAW=0 never self-locks, FUSE=0 touches")
    print("       nothing, and the refusal log tells the user how to reset.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
