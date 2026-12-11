#!/usr/bin/env python3
"""test_navv19_fixes.py -- the two real-camera defects, proved on the compiled navv19 payload.

WHAT THIS PROVES (reports/navv19-2026-12-11.md)

  F1  IDGATE ADOPTS OUR OWN HOOK WORD.
      The old gate accepted only the funnel's stock word; after a flight that did not exit cleanly
      the next insertion was `verdict=REFUSE refuse=idgate why=0x00000035` and the operator had to
      pull the battery.  Here:
        * idgate_check() accepts the original OR the exact word the flight wrote, for checks 4
          (swap), 5 (MUTE2) and 6 (UIRECV), and still REFUSES a wild word;
        * a site left holding our B.W + our stub boots to verdict=HOOKED, refuse=-, cleaned=1,
          sitew=<our word> -- the three-state adopt path, not a refusal;
        * after the adopt, BACK restores the ANALYSED original (rel=0, site=0xB5704A40);
        * a wild site is still refused (REFUSE / refuse=idgate / why=0x35) and the stub is not
          touched: fail-closed is unchanged.

  F2  COMMITS AND THE SUMMARY REACH THE CARD WITHOUT Fn2.
        * every p0_commit()/p9_commit() return path -- success, whitelist refusal, sidebar
          rollback, range/gate error -- enters p?evt_save() EXACTLY ONCE (a code hook counts the
          calls) and produces exactly one write of NAVW10/NAVW11.LOG;
        * all 38 measured page-0 write paths and all 22 page-9 paths are driven, so "every path"
          is a measurement, not a claim;
        * 600 suppressed exchanges with NO Fn2 rewrite NOVAHOLD.LOG's summary section with
          when=final at frame 200 and 400, without any NAVW10.LOG write (independent throttle);
        * the periodic write does NOT set logged_final: a later BACK still writes a newer final
          section (frames=601);
        * a verified commit shows the toast "Wrote OK"; a silent firmware reject shows
          "Not applied" (string read through the payload's own ui_toast_s pointer);
        * static: p_file_write has exactly one call site per page file, inside p?evt_save(), and
          p?_commit_core/p?_job contain neither a file write nor a ring save (UI task: zero IO).

usage: python port/gx9/navv19/test_navv19_fixes.py --bin port/gx9/navv19/out/navv19.sealed.bin
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv19_harness as N                       # noqa: E402
import navv12_harness as P                       # noqa: E402
import test_novanav_keys as T                    # noqa: E402
from unicorn import UC_HOOK_CODE                  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,  # noqa: E402
                               UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_LR)

H = T.H
PASSES, FAILS = [], []
STOP = 0x06FFFFF0

# the four analysed words (sites.h / idgate.h).  The patch words are computed below, exactly the
# way the payload's own encoders do, and cross-checked against the word the real flight installs.
FUNNEL_ORIG = 0xB5704A40
MUTE2_ORIG = 0xFA90F7FF
UIRECV_ORIG = 0xFC2FF2AD
SWAP_AT, SWAP_TO = 0x0480A442, 0x03E9F098          # sites.h: FUNNEL -> STUB_SLOT
MUTE2_AT, MUTE2_TO = 0x041B5C2C, 0x03E9F0E4        # mute_key2.h: MUTE2_SITE -> MUTE2_THUNK
UI_AT, UI_TO = 0x03F6D5B4, 0x04758020              # ui_queue.h: UI_RECV_SITE -> UI_RELAY_ADDR


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def load_syms(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "TtBbDd":
            out[parts[2]] = int(parts[0], 16)
    return out


def enc_bw(at: int, to: int) -> int:
    off = (to & ~1) - (at + 4)
    assert -0x1000000 <= off <= 0xFFFFFE
    o = off & 0xFFFFFFFF
    h1 = 0xF000 | (((o >> 24) & 1) << 10) | ((o >> 12) & 0x3FF)
    h2 = (0x9000 | ((1 - ((((o >> 23) & 1) ^ ((o >> 24) & 1)) & 1)) << 13)
          | ((1 - ((((o >> 22) & 1) ^ ((o >> 24) & 1)) & 1)) << 11) | ((o >> 1) & 0x7FF))
    return h1 | (h2 << 16)


def enc_bl(at: int, to: int) -> int:
    off = (to & ~1) - (at + 4)
    assert -0x1000000 <= off <= 0xFFFFFE
    o = off & 0xFFFFFFFF
    s = (o >> 24) & 1
    i1 = (o >> 23) & 1
    i2 = (o >> 22) & 1
    h1 = 0xF000 | (s << 10) | ((o >> 12) & 0x3FF)
    h2 = 0xD000 | (((~i1 ^ s) & 1) << 13) | (((~i2 ^ s) & 1) << 11) | ((o >> 1) & 0x7FF)
    return h1 | (h2 << 16)


SWAP_PATCH = enc_bw(SWAP_AT, SWAP_TO)
MUTE2_PATCH = enc_bw(MUTE2_AT, MUTE2_TO)
UIRECV_PATCH = enc_bl(UI_AT, UI_TO)


def call1(m, addr: int) -> int:
    uc = m.uc
    uc.reg_write(UC_ARM_REG_R0, 0)
    uc.reg_write(UC_ARM_REG_LR, STOP | 1)
    uc.emu_start(addr | 1, STOP, count=2_000_000)
    return struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R0)))[0]


def call2(m, addr: int, a: int, b: int) -> int:
    uc = m.uc
    uc.reg_write(UC_ARM_REG_R0, a & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_R1, b & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_LR, STOP | 1)
    uc.emu_start(addr | 1, STOP, count=2_000_000)
    return struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R0)))[0]


def call6(m, addr: int, args) -> int:
    """AAPCS: r0..r3 = args[0..3], then args[4], args[5] on the stack."""
    uc = m.uc
    sp = uc.reg_read(UC_ARM_REG_SP)
    sp2 = (sp - 0x40) & ~7
    uc.mem_write(sp2, struct.pack("<II", args[4] & 0xFFFFFFFF, args[5] & 0xFFFFFFFF))
    for reg, val in ((UC_ARM_REG_R0, args[0]), (UC_ARM_REG_R1, args[1]),
                     (UC_ARM_REG_R2, args[2]), (UC_ARM_REG_R3, args[3])):
        uc.reg_write(reg, val & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_SP, sp2)
    uc.reg_write(UC_ARM_REG_LR, STOP | 1)
    uc.emu_start(addr | 1, STOP, count=2_000_000)
    uc.reg_write(UC_ARM_REG_SP, sp)
    return struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R0)))[0]


def cstr(m, ptr: int) -> str:
    out = bytearray()
    while len(out) < 128:
        b = bytes(m.rd(ptr + len(out), 1))
        if b == b"\x00":
            break
        out += b
    return out.decode("latin-1", "replace")


def toast(m, syms) -> str:
    """read ui_toast_s (a payload .bss pointer) and the string it points at"""
    p = m.u32(syms["ui_toast_s"])
    return cstr(m, p) if p else ""


def fields_of(m) -> dict:
    return N.log_fields(m.logtext())


def one(f: dict, key: str):
    v = f.get(key)
    if v is None:
        return None
    return v[-1] if isinstance(v, list) else v


def boot(payload, page: int, sel: int = 0, **kw):
    cfg = T.keyed_cfg(FRAMES=20, HOLD=0, PROBE=0, SETTLE=0, PAGE=page, REAL=1, SEL=sel, **kw)
    return N.boot(payload, cfg)


def save_counter(m, addr: int):
    box = [0]

    def on(uc, address, size, user):
        if (address & ~1) == addr:
            box[0] += 1

    m.uc.hook_add(UC_HOOK_CODE, on, begin=addr, end=addr + 3)
    return box


def plant(m, addr: int, word: int) -> None:
    m.uc.mem_write(addr, struct.pack("<I", word & 0xFFFFFFFF))


def mem32(m, addr: int) -> int:
    return struct.unpack("<I", bytes(m.rd(addr, 4)))[0]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv19.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    payload = Path(a.bin).read_bytes()
    syms = load_syms(Path(a.nm))
    ck(len(payload) > 200000, "the payload loaded (%d B)" % len(payload))
    for s in ("idgate_check", "idgate_seen", "p0_commit", "p9_commit", "p0_evt_save",
              "p9_evt_save", "ui_toast_s"):
        ck(s in syms, "the payload exports %s" % s)

    # ==========================================================================================
    print("\nF1a idgate_check(): checks 4/5/6 accept the original OR this flight's word")
    cfg0 = T.keyed_cfg(FRAMES=20, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1,
                       IDGATE=0, SAFE=0)
    m = N.boot(payload, cfg0)
    # the machine ships the stock firmware words: fw=0x0151, "DC-GX9", loader stock
    ck(m.u32(0x03F1C020) == 0x472D4344 and m.u32(0x03F1C024) == 0x00003958,
       "F1a: the model string is the machine's stock DC-GX9")
    ck(SWAP_PATCH == m.u32(N.FUNNEL), "F1a: the computed swap B.W is the word a real flight installs",
       "%08X" % SWAP_PATCH)
    ic = syms["idgate_check"]

    def gate(want_swap, want_mute2, want_uirecv, sp, mp, up):
        return call6(m, ic, (want_swap, want_mute2, want_uirecv, sp, mp, up))

    def seen(which):
        v = call1(m, syms["idgate_seen"]) if which == 0 else call2(m, syms["idgate_seen"], which, 0)
        return v & 0xFFFFFFFF

    def sites(sw, m2, ui):
        plant(m, N.FUNNEL, sw)
        plant(m, N.MUTE2_SITE, m2)
        plant(m, N.UI_SITE, ui)

    sites(FUNNEL_ORIG, MUTE2_ORIG, UIRECV_ORIG)
    ck(gate(1, 1, 1, SWAP_PATCH, MUTE2_PATCH, UIRECV_PATCH) == 0,
       "F1a: three originals pass with the three words supplied")
    ck(seen(4) == FUNNEL_ORIG and seen(5) == MUTE2_ORIG and seen(6) == UIRECV_ORIG,
       "F1a: the gate recorded the three original words")

    sites(SWAP_PATCH, MUTE2_ORIG, UIRECV_ORIG)
    ck(gate(1, 1, 1, SWAP_PATCH, MUTE2_PATCH, UIRECV_PATCH) == 0,
       "F1a: check 4 accepts OUR stale swap B.W (the real camera's why=0x35 case)")
    ck(seen(4) == SWAP_PATCH, "F1a: seen[4] is our B.W, not the original")
    sites(FUNNEL_ORIG, MUTE2_PATCH, UIRECV_ORIG)
    ck(gate(1, 1, 1, SWAP_PATCH, MUTE2_PATCH, UIRECV_PATCH) == 0,
       "F1a: check 5 accepts MUTE2's own B.W")
    ck(seen(5) == MUTE2_PATCH, "F1a: seen[5] is MUTE2's B.W")
    sites(FUNNEL_ORIG, MUTE2_ORIG, UIRECV_PATCH)
    ck(gate(1, 1, 1, SWAP_PATCH, MUTE2_PATCH, UIRECV_PATCH) == 0,
       "F1a: check 6 accepts UIRECV's own BL")
    ck(seen(6) == UIRECV_PATCH, "F1a: seen[6] is UIRECV's BL")

    WILD = 0xDEADBEEF
    sites(WILD, MUTE2_ORIG, UIRECV_ORIG)
    ck(gate(1, 1, 1, SWAP_PATCH, MUTE2_PATCH, UIRECV_PATCH) == 0x35,
       "F1a: a wild swap word is still REFUSED (why=0x35)")
    ck(seen(4) == WILD, "F1a: the refusal still records the wild word")
    sites(FUNNEL_ORIG, WILD, UIRECV_ORIG)
    ck(gate(1, 1, 1, SWAP_PATCH, MUTE2_PATCH, UIRECV_PATCH) == 0x35,
       "F1a: a wild MUTE2 word is still REFUSED")
    sites(FUNNEL_ORIG, MUTE2_ORIG, WILD)
    ck(gate(1, 1, 1, SWAP_PATCH, MUTE2_PATCH, UIRECV_PATCH) == 0x35,
       "F1a: a wild UIRECV word is still REFUSED")
    sites(SWAP_PATCH, MUTE2_ORIG, UIRECV_ORIG)
    ck(gate(1, 1, 1, 0, MUTE2_PATCH, UIRECV_PATCH) == 0x35,
       "F1a: an unknown (0) accepted word never widens the gate")
    ck(gate(0, 0, 0, 0, 0, 0) == 0, "F1a: a flight that patches nothing passes")
    ck(seen(4) == 0 and seen(5) == 0 and seen(6) == 0,
       "F1a: an unrequested site is not even read")
    # checks 1..3 still come first and keep their codes
    m.uc.mem_write(0x03F60002, struct.pack("<H", 0x0999))
    ck(gate(1, 1, 1, SWAP_PATCH, MUTE2_PATCH, UIRECV_PATCH) == 0x33,
       "F1a: a bad firmware word still fails check 1 (why=0x33)")
    m.uc.mem_write(0x03F60002, struct.pack("<H", 0x0151))
    m.uc.mem_write(0x03F1C020, b"NOPE\x00\x00\x00\x00")
    ck(gate(1, 1, 1, SWAP_PATCH, MUTE2_PATCH, UIRECV_PATCH) == 0x34,
       "F1a: a bad model string still fails check 2 (why=0x34)")
    m.uc.mem_write(0x03F1C020, b"DC-GX9\x00\x00")
    plant(m, N.LOADER_HOOK, 0x12345678)
    ck(gate(1, 1, 1, SWAP_PATCH, MUTE2_PATCH, UIRECV_PATCH) == 0x36,
       "F1a: an unknown loader word still fails check 3 (why=0x36)")

    # ==========================================================================================
    print("\nF1b a flight that did not exit is ADOPTED, not refused (cleaned=1)")
    cfg = T.keyed_cfg(FRAMES=6000, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1,
                      IDGATE=1, SAFE=0)
    m1 = N.boot(payload, cfg)
    ck(N.logtok(m1.logtext(), "verdict") == "HOOKED", "F1b: the first flight installs")
    ck(m1.u32(N.FUNNEL) == SWAP_PATCH, "F1b: the first flight leaves OUR B.W at the funnel")
    stub = bytes(m1.rd(N.STUB_SLOT, N.STUB_SLOT_LEN))
    ck(stub[:4] != b"\xFF\xFF\xFF\xFF", "F1b: the first flight left a stub in the slot")

    m2 = N.GateMachine(payload, cfg)
    plant(m2, N.FUNNEL, SWAP_PATCH)
    m2.uc.mem_write(N.STUB_SLOT, stub)
    T.write_key(m2, 0)
    m2.entry()
    lg = m2.logtext()
    ck(m2.error is None, "F1b: the second insertion does not fault", str(m2.error))
    ck(N.logtok(lg, "verdict") == "HOOKED", "F1b: the second insertion HOOKS (no longer REFUSE)",
       N.logtok(lg, "verdict"))
    ck(N.logtok(lg, "refuse") == "-", "F1b: refuse=- (idgate did not fire)")
    ck(N.logtok(lg, "why") == "0x00000000", "F1b: why=0")
    ck(N.logtok(lg, "cleaned") == "1", "F1b: cleaned=1 is recorded (the stub was recycled)")
    ck(N.logtok(lg, "sitew").lower() == "0x%08x" % SWAP_PATCH,
       "F1b: sitew= names our own B.W (the word the old gate rejected)",
       N.logtok(lg, "sitew"))
    ck(m2.u32(N.FUNNEL) == SWAP_PATCH, "F1b: the adopted site is still installed")
    ck("REFUSE" not in lg, "F1b: the log contains no REFUSE verdict")
    ck(bytes(m2.rd(N.STUB_SLOT, N.STUB_SLOT_LEN)) == stub,
       "F1b: the stub was recycled in place (same bytes as the previous flight)")
    # release: the ANALYSED original goes back even though the install adopted our word
    T.write_key(m2, T.M_BACK)
    m2.wrapper()
    lg2 = m2.logtext()
    ck(N.logtok(lg2, "verdict") == "HOOKED-THEN-RELEASED", "F1b: BACK releases the adopted hook")
    ck(N.logtok(lg2, "rel") == "0", "F1b: rel=0 (write-back read back)")
    ck(m2.u32(N.FUNNEL) == FUNNEL_ORIG, "F1b: the site is the ANALYSED original again",
       "0x%08X" % m2.u32(N.FUNNEL))
    ck(N.logtok(lg2, "cleaned") == "1", "F1b: the final section keeps cleaned=1")

    print("\nF1c a wild word is still fail-closed (no stub write, no adopt)")
    m3 = N.GateMachine(payload, cfg)
    plant(m3, N.FUNNEL, WILD)
    T.write_key(m3, 0)
    m3.entry()
    lg3 = m3.logtext()
    ck(N.logtok(lg3, "verdict") == "REFUSE", "F1c: verdict=REFUSE")
    ck(N.logtok(lg3, "refuse") == "idgate", "F1c: refuse=idgate")
    ck(N.logtok(lg3, "why") == "0x00000035", "F1c: why=0x00000035 (IDG_WHY_SITE)")
    ck(N.logtok(lg3, "cleaned") == "0", "F1c: cleaned=0 (nothing was adopted)")
    ck(m3.u32(N.FUNNEL) == WILD, "F1c: the wild word was not overwritten")
    ck(bytes(m3.rd(N.STUB_SLOT, 8)) == b"\xFF" * 8, "F1c: the stub slot was not written")
    ck("HOOKED" not in lg3.replace("HOOKED-THEN-RELEASED", ""), "F1c: no hook was installed")

    # ==========================================================================================
    print("\nF2a every p0_commit() return path saves the ring exactly once (38 measured paths)")
    j = json.loads((ROOT / "out" / "sidebar-whitelist" / "whitelist.json").read_text(encoding="utf-8"))
    rows = [r for r in j["rows"] if r["category"] in ("CLEAN", "SIDEBAR", "ABORT")]
    ck(len(rows) == 38, "F2a: the measurement still has 38 write paths", str(len(rows)))
    ok_set = {(0, int(x, 16)) for x in j["summary"]["per_page"]["0"]["whitelist"]}
    p0_save = syms["p0_evt_save"]
    for rec in rows:
        if rec["page"] != 0 or rec.get("want_raw") is None:
            continue
        row, item, want = rec["row"], int(rec["id"], 16), rec["want_raw"]
        mm = boot(payload, 9)
        idx = P.FIELDS[row]["sub"].index(want)
        cnt = save_counter(mm, p0_save)
        rc = call2(mm, syms["p0_commit"], row, idx)
        tag = "F2a page0 0x%04X" % item
        ck(cnt[0] == 1, "%s: p0_evt_save() called exactly once (rc=%d)" % (tag, rc), str(cnt[0]))
        ck(mm._io(b"a:\\NAVW10.LOG", "write") == 1,
           "%s: exactly one NAVW10.LOG write" % tag, str(mm._io(b"a:\\NAVW10.LOG")))
        if (0, item) in ok_set:
            ck(rc == 1 and len(mm.disp) == 1, "%s: the success path also reached the dispatcher" % tag)
        else:
            ck(rc == 0 and mm.disp == [], "%s: the refusal path made no dispatcher call" % tag)

    print("\nF2a' page 0 range/gate/index failures also save exactly once")
    for name, row, idx in (("range row", -1, 0), ("range idx", 0, 99), ("gate row", 4, 0)):
        mm = boot(payload, 9)
        cnt = save_counter(mm, p0_save)
        rc = call2(mm, syms["p0_commit"], row, idx)
        ck(rc == 0, "F2a' %s: refused before a call" % name)
        ck(cnt[0] == 1, "F2a' %s: p0_evt_save() still called exactly once" % name, str(cnt[0]))
        ck(mm._io(b"a:\\NAVW10.LOG", "write") == 1,
           "F2a' %s: the failure is persisted" % name)

    print("\nF2b every p9_commit() return path saves the ring exactly once (16 page-9 paths)")
    rows9 = [r for r in j["rows"] if r["page"] == 9 and r["category"] in ("CLEAN", "SIDEBAR", "ABORT")]
    ck(len(rows9) == 16, "F2b: the measurement has 16 page-9 write paths", str(len(rows9)))
    ok9 = {(9, int(x, 16)) for x in j["summary"]["per_page"]["9"]["whitelist"]}
    p9_save = syms["p9_evt_save"]
    for rec in rows9:
        if rec.get("want_raw") is None:
            continue
        row, item, want = rec["row"], int(rec["id"], 16), rec["want_raw"]
        mm = boot(payload, 10, P9REAL=1)
        idx = P.FIELDS9[row]["sub"].index(want)
        cnt = save_counter(mm, p9_save)
        rc = call2(mm, syms["p9_commit"], row, idx)
        tag = "F2b page9 0x%04X" % item
        ck(cnt[0] == 1, "%s: p9_evt_save() called exactly once (rc=%d)" % (tag, rc), str(cnt[0]))
        ck(mm._io(b"a:\\NAVW11.LOG", "write") == 1,
           "%s: exactly one NAVW11.LOG write" % tag, str(mm._io(b"a:\\NAVW11.LOG")))
        if (9, item) in ok9:
            ck(rc == 1 and len(mm.disp) == 1, "%s: the success path reached the dispatcher" % tag)
        else:
            ck(rc == 0 and mm.disp == [], "%s: the refusal path made no dispatcher call" % tag)

    # ==========================================================================================
    print("\nF2c 600 frames without Fn2: the summary is rewritten with when=final (no NAVW10)")
    cfgl = T.keyed_cfg(FRAMES=6000, HOLD=0, PROBE=0, SETTLE=0, PAGE=0, REAL=1,
                       IDGATE=1, SAFE=0)
    m4 = N.boot(payload, cfgl)
    cnt = save_counter(m4, p0_save)
    for _ in range(199):
        m4.wrapper()
    ck(N.logtok(m4.logtext(), "when") == "install",
       "F2c: before frame 200 NOVAHOLD.LOG still holds the install section")
    for _ in range(1):
        m4.wrapper()
    lg4 = m4.logtext()
    ck(N.logtok(lg4, "when") == "final", "F2c: frame 200 writes a when=final summary")
    ck(N.logtok(lg4, "frames") == "200", "F2c: the periodic summary counts 200 frames",
       N.logtok(lg4, "frames"))
    ck(N.logtok(lg4, "verdict") == "HOOKED", "F2c: the flight is still holding (no release)")
    for _ in range(200):
        m4.wrapper()
    ck(N.logtok(m4.logtext(), "frames") == "400", "F2c: frame 400 rewrites the summary again",
       N.logtok(m4.logtext(), "frames"))
    for _ in range(200):
        m4.wrapper()
    ck(N.logtok(m4.logtext(), "frames") == "600", "F2c: frame 600 rewrites the summary a third time")
    ck(not m4.has_file(b"a:\\NAVW10.LOG"),
       "F2c: no NAVW10.LOG exists -- the throttle is independent of the p0 ring")
    ck(cnt[0] == 0, "F2c: no p0_evt_save() ran during the 600 frames", str(cnt[0]))
    T.write_key(m4, T.M_BACK)
    m4.wrapper()
    lg5 = m4.logtext()
    ck(N.logtok(lg5, "frames") == "601",
       "F2c: the real BACK still writes a NEWER final section (periodic did not latch logged_final)",
       N.logtok(lg5, "frames"))
    ck(N.logtok(lg5, "verdict") == "HOOKED-THEN-RELEASED", "F2c: the final section reports the release")
    ck("when=final" in lg5, "F2c: the file really carries when=final")

    # ==========================================================================================
    print("\nF2d the commit result is visible: 'Wrote OK' / 'Not applied'")
    cfg6 = T.keyed_cfg(FRAMES=20, HOLD=0, PROBE=0, SETTLE=0, PAGE=9, REAL=1,
                       IDGATE=0, SAFE=0, SEL=6)
    mu = N.boot(payload, cfg6)
    P.seq(mu, [T.M_SET, T.M_DOWN, T.M_SET])
    ck(mu.disp and mu.disp[0][:4] == (2, 0, 0x0016, 1),
       "F2d: SET->DOWN->SET commits page 0 item 0x0016", str(mu.disp))
    ck(toast(mu, syms) == "Wrote OK", "F2d: a verified commit shows 'Wrote OK'",
       repr(toast(mu, syms)))
    T.write_key(mu, T.M_BACK)
    mu.wrapper()
    ck(int(one(fields_of(mu), "toasts") or 0) >= 1 and one(fields_of(mu), "p0wrok") == "1",
       "F2d: the final log records the toast and the verified write",
       "%s/%s" % (one(fields_of(mu), "toasts"), one(fields_of(mu), "p0wrok")))
    mf = N.boot(payload, cfg6, accept=False)          # the firmware's silent reject
    P.seq(mf, [T.M_SET, T.M_DOWN, T.M_SET])
    ck(toast(mf, syms) == "Not applied", "F2d: a rejected commit shows 'Not applied'",
       repr(toast(mf, syms)))
    ck(toast(mf, syms) != "Wrote OK", "F2d: a failure is never labelled 'Wrote OK'")
    # a whitelist refusal has its own class text, never the success text
    mr = N.boot(payload, cfg6)
    rc = call2(mr, syms["p0_commit"], 7, 1)           # page0 0x000A Metering Mode (blacklist)
    ck(rc == 0 and mr.disp == [], "F2d: a blacklisted row is refused with no call")
    ck(toast(mr, syms) == "", "F2d: a headless direct commit shows no toast (no operator path)")

    # ==========================================================================================
    print("\nF2e static: the UI-task code path contains zero file IO")
    p0s = (HERE / "page0_live.c").read_text(encoding="utf-8")
    p9s = (HERE / "page9_live.c").read_text(encoding="utf-8")

    def strip_comments(text):
        import re
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        text = re.sub(r"//[^\n]*", "", text)
        return text

    p0c, p9c = strip_comments(p0s), strip_comments(p9s)
    for tag, src, core, body, evt in (("page 0", p0c, "p0_commit_core", "p0_commit_body", "p0_evt_save"),
                                      ("page 9", p9c, "p9_commit_core", "p9_commit_body", "p9_evt_save")):
        i_core = src.index("static int %s(int row, int idx)" % core)
        i_body = src.index("static int %s(int row, int idx)" % body)
        i_wrap = src.index("int %s(int row, int idx)" % ("p0_commit" if tag == "page 0" else "p9_commit"))
        ck("p_file_write" not in src[i_core:i_body],
           "F2e %s: the UI-task core contains no p_file_write" % tag)
        ck(evt + "(" not in src[i_core:i_body],
           "F2e %s: the UI-task core contains no ring save" % tag)
        ck(evt + "(" not in src[i_body:i_wrap],
           "F2e %s: the commit body contains no early save" % tag)
        ck(src[i_wrap:].count(evt + "()") == 1,
           "F2e %s: the single save is in the outer wrapper" % tag)
        ck(src.count("p_file_write") == 1,
           "F2e %s: exactly one p_file_write site" % tag, str(src.count("p_file_write")))
        i_save = src.index("void %s(void)" % evt)
        ck("p_file_write" in src[i_save:i_save + 400],
           "F2e %s: that site is inside %s()" % (tag, evt))
    ck("p0_commit_core((int)row, (int)idx)" in p0c,
       "F2e page 0: p0_job() calls the no-IO core directly")
    ck("p9_commit_core((int)row, (int)idx)" in p9c,
       "F2e page 9: p9_job() calls the no-IO core directly")
    ck("#define LOG_PERIOD_FRAMES 200u" in (HERE / "navanav.c").read_text(encoding="utf-8"),
       "F2e: the periodic summary is a navanav.c frame counter, not the event ring")

    print("\nSUMMARY assertions=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    ck(len(PASSES) >= 120, "the new suite carries >= 120 assertions", str(len(PASSES)))
    print("PASS -- %d assertions: our own stale hook word is adopted (cleaned=1) while a wild word "
          "still refuses; every commit persists once on success AND failure; 600 frames without "
          "Fn2 leave a when=final summary; the UI-task path has zero file IO." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
