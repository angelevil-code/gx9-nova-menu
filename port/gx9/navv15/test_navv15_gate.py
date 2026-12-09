#!/usr/bin/env python3
"""test_navv15_gate.py -- the three gates of navv15, on the REAL payload in unicorn.

WHAT THIS SUITE IS FOR
  navv15 adds exactly one promise that matters before a real flight: "a refusal installs nothing and
  writes nothing".  Every section below attacks that promise from a different side:

    G1  a fresh card                          -> boot=1, ARMED is persisted, hooks install, READY
    G2  the crash loop                        -> ARMED-not-READY costs a failure; 3 of them and the
                                                 4th boot refuses with ZERO writes
    G3  a corrupt/unusable A:\\GX9BOOT.RUN     -> treated as fail_count=3, refused, and the file is
                                                 repaired to stage=3
    G4  A:\\GX9SAFE.TXT                       -> zero hooks; SAFE wins over a blown fuse; SAFE=0
                                                 turns the file off; FUSE=0 keeps the file untouched
    G5  the identity gate                     -> version word / model string / loader hook / each
                                                 patch site; only the sites this flight patches
    G6  an unwritable card                    -> fail-closed BEFORE the first firmware write, both
                                                 when the open fails and when the write is silently
                                                 dropped (the read-back's whole reason to exist)
    G7  READY clears the counter              -> a good flight after two bad ones resets fail to 0
    G8  a probe-only flight (HOOK=0)          -> cannot brick anything, so it is never refused; it
                                                 still REPORTS the fuse state without writing
    G9  the defaults                          -> FUSE=1 SAFE=1 IDGATE=1 for a card that says nothing

  "ZERO WRITES" is not eyeballed.  For every refusal the suite asserts, together:
    * the funnel word is still its known original and the stub slot is still 0xFF-filled;
    * the mirror-window store audit (P11Machine.writes) is empty;
    * the ranged whole-region store audit (GateMachine.audit) recorded NOT ONE store outside the
      payload's own image/stack window -- no firmware code, no mirror, no surface record, no
      framebuffer;
    * the framebuffer bytes are unchanged from before entry();
    * the log says verdict=REFUSE, stub=0, composed=0, sitew=0x00000000.

usage: python port/gx9/navv15/test_navv15_gate.py --bin out/navv15.sealed.bin
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import hashlib
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv15_harness as N            # noqa: E402
import test_novanav_keys as T         # noqa: E402
from unicorn import UC_HOOK_CODE      # noqa: E402

H = T.H
PASSES, FAILS = [], []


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
    """the CFG every section starts from: explicit keys, no UI/OSD/mute/LUT side paths"""
    base = dict(FRAMES=6000, HOLD=0, PROBE=0, DRAW=1, INTACT=0, RERENDER=0,
                FUSE=1, SAFE=1, IDGATE=1)
    base.update(kw)
    return T.keyed_cfg(**base)


def syms():
    nm = HERE / "out" / "navanav.nm.txt"
    if not nm.is_file():
        return {}
    out = {}
    for line in nm.read_text(encoding="utf-8", errors="replace").splitlines():
        p = line.split()
        if len(p) == 3 and p[1] in "Tt":
            out[p[2]] = int(p[0], 16)
    return out


SYMS = syms()


def boot(payload, cfg, **kw):
    return N.boot(payload, cfg, **kw)


def crash_at(m, addr, tag="crash"):
    """stop the flight at an address, the way a hang would: entry() never returns, no log is
    written, and whatever the card file holds at that instant is what the next boot sees."""
    def hook(uc, address, size, user):
        raise RuntimeError("%s at 0x%08X" % (tag, address))
    m.uc.hook_add(UC_HOOK_CODE, hook, begin=addr, end=addr)


def refuse_case(tag, m, refuse, why, stage=None, boot_n=None, fail_n=None, pre_fb=None,
                pre_sites=None, expect_log=True):
    """one refusal, judged on the log AND on every observable side effect.

    pre_sites  the site words as they were BEFORE entry() -- required when the test itself planted
               a different original (the identity-gate cases); the assertion is then "the payload
               did not change them", not "they are the factory values".
    expect_log False for the wholly write-protected card: no card file can be written at all, not
               even the log, and that is a property worth asserting rather than avoiding."""
    la = m.logtext()
    if expect_log:
        ck(num(la, "verdict") == "REFUSE", f"{tag}: verdict=REFUSE", str(num(la, "verdict")))
        ck(N.logtok(la, "refuse") == refuse, f"{tag}: refuse={refuse}", str(N.logtok(la, "refuse")))
        ck(num(la, "why") == why, f"{tag}: why={why:#04x}", str(N.logtok(la, "why")))
        if stage is not None:
            ck(num(la, "stage") == stage, f"{tag}: stage={stage}", str(num(la, "stage")))
        if boot_n is not None:
            ck(num(la, "boot") == boot_n, f"{tag}: boot={boot_n}", str(num(la, "boot")))
        if fail_n is not None:
            ck(num(la, "fail") == fail_n, f"{tag}: fail={fail_n}", str(num(la, "fail")))
        ck(num(la, "stub") == 0 and num(la, "composed") == 0,
           f"{tag}: stub=0 composed=0 (nothing was installed or painted)")
        ck(num(la, "sitew") == 0, f"{tag}: sitew=0 (install() never read the funnel)")
    else:
        ck(la == "", f"{tag}: not even the log could be written (the whole card is read-only)",
           repr(la)[:30])
    # ---- zero writes, five independent ways -------------------------------------------------
    if pre_sites is not None:
        ck(m.site_words() == pre_sites, f"{tag}: every site word is exactly what it was before entry",
           str({k: (hex(pre_sites[k]), hex(v)) for k, v in m.site_words().items()
                if pre_sites[k] != v})[:160])
    else:
        ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG, f"{tag}: the swap funnel still holds its original word",
           hex(m.u32(N.FUNNEL)))
    ck(m.stub_bytes() == b"\xff" * N.STUB_SLOT_LEN, f"{tag}: the 104 B stub slot is still 0xFF")
    ck(m.u32(N.LOADER_SLOT) == H.LOADER_W0, f"{tag}: the loader slot is untouched")
    if pre_sites is None:
        ck(m.u32(N.MUTE2_SITE) == 0xFA90F7FF and m.u32(N.UI_SITE) == 0xFC2FF2AD,
           f"{tag}: the MUTEKEY=2 and UI-recv sites are untouched")
    ck(m.writes == [], f"{tag}: not one store into the mirror window", str(m.writes[:3]))
    ck(m.outside_payload() == [], f"{tag}: not one store outside the payload's own memory",
       str(m.outside_payload()[:3]))
    if pre_fb is not None:
        ck(m.fb_snapshot() == pre_fb, f"{tag}: the framebuffer is byte-identical (no screen takeover)")
    return la


def boot_with_crash(payload, cfg, files, addr, tag="crash"):
    """a flight that dies at `addr`: entry() never returns, no log is written, and the card file
    holds whatever had been persisted at that instant -- the power-loss model of G2."""
    m = N.GateMachine(payload, cfg)
    for path, data in (files or {}).items():
        m.files[path] = bytearray(data)
    T.write_key(m, 0)
    crash_at(m, addr, tag)
    m.entry()
    return m


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    a = ap.parse_args()
    payload = Path(a.bin).read_bytes()
    ck(payload[:4] == b"GXLD", "input is a GXLD image")
    ck(len(payload) > 40 and payload[-40:-36] == b"GX9S", "input carries the GX9S trailer")

    # a pristine reference machine, for "the framebuffer did not move" comparisons
    ref = N.GateMachine(payload, cfg_of(HOOK=0))
    PRISTINE_FB = ref.fb_snapshot()

    # ==========================================================================================
    # G1  a fresh card
    # ==========================================================================================
    print("\nG1 a fresh card: boot=1, ARMED -> install -> READY")
    m = boot(payload, cfg_of(), audit=True)
    la = m.logtext()
    ck(num(la, "verdict") == "HOOKED", "G1: verdict=HOOKED", str(num(la, "verdict")))
    ck(num(la, "fuse") == 1, "G1: fuse=1")
    ck(num(la, "boot") == 1, "G1: boot=1", str(N.logtok(la, "boot")))
    ck(num(la, "fail") == 0, "G1: fail=0", str(N.logtok(la, "fail")))
    ck(num(la, "stage") == N.STAGE_READY, "G1: stage=2 (READY) in the log", str(N.logtok(la, "stage")))
    ck(N.logtok(la, "refuse") == "-", "G1: refuse=- (no gate refused)")
    ck(m.u32(N.FUNNEL) != N.FUNNEL_ORIG, "G1: the funnel WAS patched (this flight installed)")
    ck(m.stub_bytes() != b"\xff" * N.STUB_SLOT_LEN, "G1: the stub WAS written")
    ck(m.u32(N.STUB_SLOT) != 0 and m.u32(N.STUB_SLOT) != 0xFFFFFFFF,
       "G1: the stub's first word is real code", hex(m.u32(N.STUB_SLOT)))
    ck(b"a:\\NOVAHOLD.LOG" in m.files, "G1: the card log was written")
    ck(m.fb_snapshot() != PRISTINE_FB, "G1: the framebuffer was painted (a menu frame exists)")

    ff = m.fuse_file()
    ck(ff is not None and len(ff) == N.FUSE_LEN, "G1: A:\\GX9BOOT.RUN exists and is 64 B",
       "None" if ff is None else str(len(ff)))
    ck(N.fuse_valid(ff), "G1: the file is a valid record (magic/ver/stage/CRC)")
    fu = N.fuse_unpack(ff)
    ck(fu["boot"] == 1, "G1: the card file says boot=1", str(fu["boot"]))
    ck(fu["fail"] == 0, "G1: the card file says fail=0", str(fu["fail"]))
    ck(fu["stage"] == N.STAGE_READY, "G1: the card file says stage=2 READY", str(fu["stage"]))
    ck(fu["seq"] == 2, "G1: seq=2 -- exactly the ARMED and READY writes", str(fu["seq"]))
    ck(ff[0x14:] == b"\x00" * (N.FUSE_LEN - 0x14), "G1: the reserved tail is zeroed")

    # one exchange, then BACK: the final log still says stage=2 and the counter is still clear
    N.run_exchange(m)
    ck(m.u32(N.FUNNEL) != N.FUNNEL_ORIG, "G1: the hook still holds after an exchange")
    T.write_key(m, T.M_BACK)
    N.run_exchange(m)
    T.write_key(m, 0)
    lf = m.logtext()
    ck("when=final" in lf, "G1: the release log was written")
    ck(num(lf, "stage") == N.STAGE_READY, "G1: ...and it still says stage=2")
    ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG, "G1: BACK restored the funnel's original word")
    ck(num(lf, "rel") == 0, "G1: rel=0 (the restore read back)")
    ck(N.fuse_unpack(m.fuse_file())["stage"] == N.STAGE_READY,
       "G1: releasing the hold does not touch the fuse state")

    # ==========================================================================================
    # G2  the crash loop: ARMED without READY costs a failure; three and the fuse blows
    # ==========================================================================================
    print("\nG2 the crash loop (power loss between ARMED and the first frame)")
    ck("compose" in SYMS, "G2: the compose symbol is available (the crash is planted there)")
    files = {}
    for i in range(1, 4):
        mc = boot_with_crash(payload, cfg_of(), files, SYMS["compose"], "crash%d" % i)
        ck(mc.error is not None, f"G2: crash #{i} really stopped the flight", str(mc.error)[:48])
        ck(b"a:\\NOVAHOLD.LOG" not in mc.files, f"G2: crash #{i} wrote no log (it died mid-flight)")
        cf = mc.fuse_file()
        ck(cf is not None and N.fuse_valid(cf), f"G2: crash #{i} left a VALID card file")
        fu = N.fuse_unpack(cf)
        ck(fu["stage"] == N.STAGE_ARMED, f"G2: crash #{i} left stage=1 ARMED", str(fu["stage"]))
        ck(fu["boot"] == i, f"G2: crash #{i} counted boot={i}", str(fu["boot"]))
        ck(fu["fail"] == i - 1, f"G2: crash #{i} saw fail={i-1}", str(fu["fail"]))
        ck(mc.u32(N.FUNNEL) != N.FUNNEL_ORIG, f"G2: crash #{i} had reached install()")
        files = N.next_files(mc)

    m4 = boot(payload, cfg_of(), files=files, audit=True)
    la = refuse_case("G2/4th", m4, "fuse", 0x31, stage=N.STAGE_REFUSED, boot_n=4, fail_n=3,
                     pre_fb=PRISTINE_FB)
    ck(m4.u32(N.FUNNEL) == N.FUNNEL_ORIG, "G2/4th: the 4th boot did NOT patch the funnel")
    fu4 = N.fuse_unpack(m4.fuse_file())
    ck(fu4["stage"] == N.STAGE_REFUSED, "G2/4th: the card file now says stage=3 REFUSED", str(fu4["stage"]))
    ck(fu4["fail"] == 3, "G2/4th: ...and fail=3", str(fu4["fail"]))
    ck(fu4["boot"] == 4, "G2/4th: ...and boot=4", str(fu4["boot"]))
    ck(N.fuse_valid(m4.fuse_file()), "G2/4th: ...with a recomputed CRC")
    # and it STAYS refused while the file says so
    m5 = boot(payload, cfg_of(), files=N.next_files(m4), audit=True)
    refuse_case("G2/5th", m5, "fuse", 0x31, stage=N.STAGE_REFUSED, boot_n=5, fail_n=3)

    # ==========================================================================================
    # G3  a corrupt file is fail_count=3, and gets repaired to stage=3
    # ==========================================================================================
    print("\nG3 A:\\GX9BOOT.RUN is present but unusable")
    good = N.fuse_pack(boot=7, fail=0, stage=N.STAGE_READY, seq=9)
    bad_crc = bytearray(good)
    bad_crc[0x11] ^= 0x01
    cases = [
        ("bad CRC", bytes(bad_crc)),
        ("bad magic", N.fuse_pack(magic=0x11111111)),
        ("bad version", N.fuse_pack(ver=2)),
        ("bad stage (99)", N.fuse_pack(stage=99)),
        ("short file (32 B)", good[:32]),
        ("all zeroes", b"\x00" * N.FUSE_LEN),
        ("random garbage", bytes(range(64))),
    ]
    for name, blob in cases:
        mc = boot(payload, cfg_of(), files={N.FUSE_PATH: blob}, audit=True)
        refuse_case("G3/" + name, mc, "fuse", 0x31, stage=N.STAGE_REFUSED, boot_n=1, fail_n=3,
                    pre_fb=PRISTINE_FB)
        cf = mc.fuse_file()
        ck(N.fuse_valid(cf), "G3/%s: the unusable file was rewritten as a valid record" % name)
        ck(N.fuse_unpack(cf)["stage"] == N.STAGE_REFUSED,
           "G3/%s: ...stage=3 REFUSED" % name)

    # ==========================================================================================
    # G4  A:\\GX9SAFE.TXT
    # ==========================================================================================
    print("\nG4 A:\\GX9SAFE.TXT (zero hooks, whatever else the card says)")
    for content, tag in ((b"1\n", "one byte"), (b"", "empty"), (b"any text at all", "text")):
        mc = boot(payload, cfg_of(), files={N.SAFE_PATH: content}, audit=True)
        refuse_case("G4/" + tag, mc, "safefile", 0x32, stage=N.STAGE_SAFE, boot_n=1, fail_n=0,
                    pre_fb=PRISTINE_FB)
        ck(mc.has_file(N.SAFE_PATH), "G4/%s: the SAFE file was not consumed" % tag)
    mc = boot(payload, cfg_of(SAFE=0), files={N.SAFE_PATH: b"1\n"})
    ck(num(mc.logtext(), "verdict") == "HOOKED", "G4: SAFE=0 makes the file irrelevant")
    ck(num(mc.logtext(), "refuse") == "-", "G4: SAFE=0 logs refuse=-")
    # priority: a blown fuse AND a safe file -> the human's file wins
    blown = N.fuse_pack(boot=9, fail=3, stage=N.STAGE_REFUSED, seq=9)
    mc = boot(payload, cfg_of(), files={N.SAFE_PATH: b"1\n", N.FUSE_PATH: blown}, audit=True)
    la = refuse_case("G4/priority", mc, "safefile", 0x32, stage=N.STAGE_SAFE, boot_n=10, fail_n=3)
    ck(mc.u32(N.FUNNEL) == N.FUNNEL_ORIG, "G4/priority: the fuse could not install anything either")
    # SAFE=1 FUSE=0: the file still refuses, and the fuse file is never touched
    mc = boot(payload, cfg_of(SAFE=1, FUSE=0, IDGATE=0), files={N.SAFE_PATH: b"1\n"}, audit=True)
    la = refuse_case("G4/nofuse", mc, "safefile", 0x32, stage=N.STAGE_SAFE, boot_n=0, fail_n=0,
                     pre_fb=PRISTINE_FB)
    ck(not mc.has_file(N.FUSE_PATH), "G4/nofuse: FUSE=0 means A:\\GX9BOOT.RUN is never created")
    ck(num(la, "fuse") == 0, "G4/nofuse: fuse=0 is logged")

    # ==========================================================================================
    # G5  the identity gate
    # ==========================================================================================
    print("\nG5 the identity gate (version word / model string / loader hook / patch sites)")

    def idg(tag, patches, expect, why=None, cfg=None):
        """one image-identity experiment: plant the bytes, boot once, judge."""
        m2 = N.GateMachine(payload, cfg or cfg_of())
        for addr, raw in patches.items():
            m2.uc.mem_write(addr, raw)
        T.write_key(m2, 0)
        pre = m2.site_words()
        m2.start_audit()
        m2.entry()
        if m2.error:
            raise SystemExit("entry faulted: %s" % m2.error)
        if expect == "ok":
            la = m2.logtext()
            ck(num(la, "verdict") == "HOOKED", f"G5/{tag}: still installs (verdict=HOOKED)",
               str(num(la, "verdict")))
            ck(num(la, "refuse") == "-", f"G5/{tag}: refuse=-")
        else:
            la = refuse_case("G5/" + tag, m2, "idgate", why, pre_fb=PRISTINE_FB, pre_sites=pre)
            ck(num(la, "stage") in (N.STAGE_NONE, N.STAGE_ARMED, N.STAGE_READY),
               f"G5/{tag}: stage is not a new terminal state (the fuse never armed)")
            ck(m2.fuse_file() is None, f"G5/{tag}: the identity refusal wrote no fuse file")
        return m2

    # the stock image passes (0x0151 and the stock loader word are what the harness plants)
    idg("stock", {}, "ok")
    idg("our-1.54-version", {N.FWVER: struct.pack("<H", 0x0154)}, "ok")
    idg("our-1.54-loader", {N.LOADER_HOOK: struct.pack("<I", 0xFFE6F621)}, "ok")
    idg("version-0x0152", {N.FWVER: struct.pack("<H", 0x0152)}, "refuse", 0x33)
    idg("version-0x0150", {N.FWVER: struct.pack("<H", 0x0150)}, "refuse", 0x33)
    idg("model-w0", {N.MODEL: struct.pack("<I", 0x472D4345)}, "refuse", 0x34)     # "DC-GX8"
    idg("model-w1", {N.MODEL + 4: struct.pack("<I", 0x00003959)}, "refuse", 0x34)  # "Y9\0\0"
    idg("loader-foreign", {N.LOADER_HOOK: struct.pack("<I", 0x12345678)}, "refuse", 0x36)
    idg("swap-word", {N.FUNNEL: struct.pack("<I", 0x00000000)}, "refuse", 0x35)
    idg("mute2-word", {N.MUTE2_SITE: struct.pack("<I", 0xFFFFFFFF)},
        "refuse", 0x35, cfg=cfg_of(MUTEKEY=2))
    idg("mute2-word-not-asked", {N.MUTE2_SITE: struct.pack("<I", 0xFFFFFFFF)},
        "ok", cfg=cfg_of(MUTEKEY=0))
    idg("uirecv-word", {N.UI_SITE: struct.pack("<I", 0xDEADBEEF)},
        "refuse", 0x35, cfg=cfg_of(UIHOOK=1))
    idg("uirecv-word-not-asked", {N.UI_SITE: struct.pack("<I", 0xDEADBEEF)},
        "ok", cfg=cfg_of(UIHOOK=0))
    # IDGATE=0 turns every one of them off (the sites are pristine here, so install() is happy)
    mc = N.GateMachine(payload, cfg_of(IDGATE=0))
    mc.uc.mem_write(N.FWVER, struct.pack("<H", 0x0199))
    mc.uc.mem_write(N.MODEL, b"XX-XXX\x00\x00")
    mc.uc.mem_write(N.LOADER_HOOK, struct.pack("<I", 0x12345678))
    T.write_key(mc, 0)
    mc.entry()
    ck(num(mc.logtext(), "verdict") == "HOOKED", "G5: IDGATE=0 accepts an unknown image")
    ck(num(mc.logtext(), "refuse") == "-", "G5: IDGATE=0 logs refuse=-")

    # ==========================================================================================
    # G6  the card cannot be written -> fail closed BEFORE any firmware write
    # ==========================================================================================
    print("\nG6 a card whose fuse file cannot be written")
    # (a) the fuse file's open fails, the REST of the card still works: the flight must refuse and
    #     still be able to say why (the log is a different file).
    mc = boot(payload, cfg_of(), audit=True, fail_open_writes=True,
              fail_open_paths={N.FUSE_PATH})
    la = refuse_case("G6/fuse-open-fails", mc, "fuse", 0x31, boot_n=1, fail_n=0,
                     pre_fb=PRISTINE_FB)
    ck(mc.u32(N.FUNNEL) == N.FUNNEL_ORIG,
       "G6/fuse-open-fails: the swap hook was NOT installed (fail-closed)")
    ck(num(la, "stage") == N.STAGE_ARMED,
       "G6/fuse-open-fails: stage=1 is what the flight TRIED to persist")
    ck(mc.fuse_file() is None, "G6/fuse-open-fails: the file was never created")
    # (b) the write "succeeds" and the bytes never land: only the read-back can see it
    mc = boot(payload, cfg_of(), audit=True, drop_writes=True)
    la = refuse_case("G6/write-dropped", mc, "fuse", 0x31, boot_n=1, fail_n=0,
                     pre_fb=PRISTINE_FB)
    ck(num(la, "stage") == N.STAGE_ARMED,
       "G6/write-dropped: stage=1 is what the flight TRIED to persist")
    ck(mc.fuse_file() in (None, b""),
       "G6/write-dropped: the file is empty -- the READ-BACK is what caught it",
       repr(mc.fuse_file())[:20])
    # (c) a wholly write-protected card: nothing can be written, not even the log.  The refusal is
    #     still observable from the machine state, and that is exactly the point.
    mc = boot(payload, cfg_of(), audit=True, fail_open_writes=True)
    refuse_case("G6/card-read-only", mc, None, None, pre_fb=PRISTINE_FB, expect_log=False)
    ck(mc.u32(N.FUNNEL) == N.FUNNEL_ORIG,
       "G6/card-read-only: no hook was installed on a card nothing can be written to")
    ck(mc.fuse_file() is None, "G6/card-read-only: no fuse file either")
    # (d) SAFE works on an unwritable card: it never needs to write
    mc = boot(payload, cfg_of(), files={N.SAFE_PATH: b"1\n"}, audit=True, fail_open_writes=True)
    la = refuse_case("G6/safe-on-ro", mc, "safefile", 0x32, stage=N.STAGE_SAFE,
                     pre_fb=PRISTINE_FB, expect_log=False)
    ck(True, "G6/safe-on-ro: SAFE needs no write, so a read-only card still refuses safely")

    # ==========================================================================================
    # G7  READY clears the counter
    # ==========================================================================================
    print("\nG7 stage=2 clears fail_count")
    # (a) the ARMED charge, observed where it is visible: a flight that arms and then refuses at the
    #     pixel guard never reaches READY, so the log still shows the charged counter.
    m7 = boot(payload, cfg_of(), files={N.FUSE_PATH: N.fuse_pack(boot=3, fail=1,
                                                                stage=N.STAGE_ARMED, seq=3)},
              front_blank=True)
    la = m7.logtext()
    ck(num(la, "why") == 0x16, "G7: the pixel guard refused the flight", str(N.logtok(la, "why")))
    ck(num(la, "boot") == 4, "G7: boot=4", str(N.logtok(la, "boot")))
    ck(num(la, "fail") == 2, "G7: the ARMED file charged one more failure (fail=1 -> 2)",
       str(N.logtok(la, "fail")))
    ck(num(la, "stage") == N.STAGE_ARMED, "G7: ...and the flight left ARMED behind")
    ck(N.fuse_unpack(m7.fuse_file())["fail"] == 2, "G7: the card file says fail=2")
    # (b) a successful flight from a READY record: the counter is cleared and STAYS cleared
    m7b = boot(payload, cfg_of(), files={N.FUSE_PATH: N.fuse_pack(boot=4, fail=2,
                                                                  stage=N.STAGE_READY, seq=4)})
    ck(num(m7b.logtext(), "fail") == 0, "G7: a READY record clears fail=2 at probe time",
       str(N.logtok(m7b.logtext(), "fail")))
    ck(N.fuse_unpack(m7b.fuse_file())["fail"] == 0, "G7: ...and the READY write leaves it 0")
    ck(N.fuse_unpack(m7b.fuse_file())["stage"] == N.STAGE_READY, "G7: stage=2")
    ck(N.fuse_unpack(m7b.fuse_file())["boot"] == 5, "G7: boot=5 persisted")
    m7c = boot(payload, cfg_of(), files=N.next_files(m7b))
    ck(num(m7c.logtext(), "boot") == 6, "G7: the next boot is boot=6")
    ck(num(m7c.logtext(), "fail") == 0, "G7: ...and still fail=0")
    ck(num(m7c.logtext(), "verdict") == "HOOKED", "G7: ...and installs normally")
    # (c) a READY record always clears, even one written with a wild counter
    m7d = boot(payload, cfg_of(), files={N.FUSE_PATH: N.fuse_pack(boot=1, fail=9,
                                                                  stage=N.STAGE_READY, seq=1)})
    ck(num(m7d.logtext(), "fail") == 0, "G7: a READY record clears fail=9 at probe time")
    # (d) a crash AFTER READY does not charge anything (the previous flight reached the menu)
    m7e = boot_with_crash(payload, cfg_of(), N.next_files(m7d), SYMS["compose"], "after-ready")
    ck(m7e.error is not None, "G7: the after-READY crash stopped the flight")
    ck(N.fuse_unpack(m7e.fuse_file())["fail"] == 0, "G7: ...and charged no failure")
    # (e) the limit is reached BEFORE installing: fail=2 + ARMED is already the third strike
    m7f = boot(payload, cfg_of(), files={N.FUSE_PATH: N.fuse_pack(boot=1, fail=2,
                                                                  stage=N.STAGE_ARMED, seq=1)},
               audit=True)
    refuse_case("G7/third-strike", m7f, "fuse", 0x31, stage=N.STAGE_REFUSED, boot_n=2, fail_n=3,
                pre_fb=PRISTINE_FB)

    # ==========================================================================================
    # G8  a probe-only flight is never refused
    # ==========================================================================================
    print("\nG8 HOOK=0 (probe only) cannot brick anything, so it is never refused")
    mc = boot(payload, cfg_of(HOOK=0), files={N.FUSE_PATH: blown}, audit=True)
    la = mc.logtext()
    ck(num(la, "verdict") == "PROBEONLY", "G8: a blown fuse does not block a probe flight",
       str(num(la, "verdict")))
    ck(num(la, "refuse") == "-", "G8: refuse=- (no gate verdict)")
    ck(num(la, "fail") == 3, "G8: the log still REPORTS fail=3", str(N.logtok(la, "fail")))
    ck(mc.fuse_file() == blown, "G8: ...and the file is byte-identical (a probe never writes it)")
    ck(mc.outside_payload() == [], "G8: the probe made no store outside the payload")
    mc = boot(payload, cfg_of(HOOK=0), files={N.SAFE_PATH: b"1\n"})
    ck(num(mc.logtext(), "verdict") == "PROBEONLY", "G8: a SAFE file does not block a probe flight")
    mc = boot(payload, cfg_of(HOOK=0))
    ck(not mc.has_file(N.FUSE_PATH), "G8: a probe flight does not create the fuse file")

    # ==========================================================================================
    # G9  the defaults
    # ==========================================================================================
    print("\nG9 the defaults: a card that spells nothing gets FUSE=1 SAFE=1 IDGATE=1")
    mc = boot(payload, T.cfgtxt(FRAMES=6000, HOLD=0))
    la = mc.logtext()
    ck(num(la, "fuse") == 1 and num(la, "boot") == 1 and num(la, "stage") == N.STAGE_READY,
       "G9: defaults are the gates ON", la[:60])
    ck(num(la, "verdict") == "HOOKED", "G9: ...and the flight installs on a known image")
    ck(mc.fuse_file() is not None, "G9: ...and the crash counter exists")
    mc = boot(payload, None)
    ck(num(mc.logtext(), "verdict") == "HOOKED", "G9: a card with NO CFG file at all still installs")
    ck(mc.fuse_file() is not None, "G9: ...and still gets a crash counter")
    ck(num(mc.logtext(), "fuse") == 1, "G9: ...with fuse=1")

    print()
    print("SUMMARY passes=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- every gate refuses with zero writes, the crash loop blows the fuse on the 4th")
    print("       boot, a corrupt/no-writable card fails closed, and READY clears the counter.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
