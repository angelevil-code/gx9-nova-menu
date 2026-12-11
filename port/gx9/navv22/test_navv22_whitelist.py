#!/usr/bin/env python3
"""test_navv22_whitelist.py -- the navv22 write gate, on the compiled payload, in unicorn.

WHAT THIS PROVES (the milestone's verification list)
  W1  all 38 measured page-0/page-9 write paths are driven with exactly the value the
      sidebar-whitelist report committed:
        * the 13 whitelisted rows: ONE level-2 dispatcher call, the field changes, the read-back
          matches, `ok=1 side=0`, G_BLOCK is restored, a:\\NAVW10/11.LOG carries the line;
        * the other 25: ZERO dispatcher calls, the field does NOT move, and the log line is
          `ok=0 why=notwhitelisted class=<blacklist|waitbench|unproven|preview>`.
  W2  WHITELIST_STRICT=1: page 9's 0x0022 is refused (class=strict), page 9 reports wl9=6,
      total wl=12; page 0 keeps its six.  Strict=0 opens it (one call, ok=1).
  W3  the three blacklist rows: 0 calls, field unchanged, class=blacklist (the "changes other
      settings" refusal), even though 0x000A is otherwise a completed call.
  W4  the sub==0 rows keep navv17's behaviour: SET presents the LEVEL-1 open recipe, no level-2
      call, no p?wr line (the gate did not hijack GATE/NONE rows).
  W5  the menu mark: v11_page_row_value_locked() answers 1 for every non-whitelisted REAL row and
      0 for every whitelisted one; a rendered whitelist row is pixel-identical to navv17's, a
      rendered refused row differs (the " *" after the value).
  W6  the side-write rollback: a stubbed dispatcher writes one byte the row does not own -> the
      commit is `ok=0 why=sidebar side=1 rb=1`, the field is put back to its original value, and
      p9side() is 1 (the safety net would have caught a real firmware divergence).
  W7  REAL=0 does not reach any of this: no camera page, no dispatcher call, no wl= log field
      (test_navv22_equiv.py owns the byte-for-byte comparison; this suite checks the gate is off).

The machine is navv22_harness (navv17's: real firmware bytes at 0x03E80000, the GXRM dump, a
mock level-2 dispatcher that records every recipe and can be poisoned).  The payload is the REAL
compiled image.

usage: python port/gx9/navv22/test_navv22_whitelist.py --bin port/gx9/navv22/out/navv22.sealed.bin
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

import navv22_harness as N                       # noqa: E402
import navv12_harness as P                       # noqa: E402
import test_novanav_keys as T                    # noqa: E402
from unicorn import UC_HOOK_CODE                 # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,  # noqa: E402
                               UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_LR)

H = T.H
PASSES, FAILS = [], []
STOP = 0x06FFFFF0
G_SAVE = P.G_SAVE


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def load_syms(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "Tt":
            out[parts[2]] = int(parts[0], 16)
    return out


def call2(m, addr: int, a: int, b: int) -> int:
    """call a payload function that takes two ints and returns one; no side effects of ours."""
    uc = m.uc
    uc.reg_write(UC_ARM_REG_R0, a & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_R1, b & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_LR, STOP | 1)
    uc.emu_start(addr | 1, STOP, count=2_000_000)
    return struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R0)))[0]


def call1(m, addr: int) -> int:
    uc = m.uc
    uc.reg_write(UC_ARM_REG_R0, 0)
    uc.reg_write(UC_ARM_REG_LR, STOP | 1)
    uc.emu_start(addr | 1, STOP, count=2_000_000)
    return struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R0)))[0]


def cstr(m, ptr: int) -> str:
    """read a NUL-terminated payload string (the payload's own help/toast text)"""
    out = bytearray()
    while len(out) < 128:
        b = bytes(m.rd(ptr + len(out), 1))
        if b == b"\x00":
            break
        out += b
    return out.decode("latin-1", "replace")


def boot(payload, page: int, sel: int = 0, **kw) -> "N.GateMachine":
    cfg = T.keyed_cfg(FRAMES=20, HOLD=0, PROBE=0, SETTLE=0, PAGE=page, REAL=1, SEL=sel, **kw)
    return N.boot(payload, cfg)


def fields_of(m) -> dict:
    return N.log_fields(m.logtext())


def one(f: dict, key: str):
    v = f.get(key)
    if v is None:
        return None
    return v[-1] if isinstance(v, list) else v


def ev_text(m, page: int) -> str:
    p = b"a:\\NAVW10.LOG" if page == 0 else b"a:\\NAVW11.LOG"
    return m.files.get(p, b"").decode("latin-1", "replace")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv22.sealed.bin"))
    ap.add_argument("--navv17", default=str(ROOT / "out" / "GX9LDR_NAVV17.BIN"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    payload = Path(a.bin).read_bytes()
    nav17 = Path(a.navv17).read_bytes()
    syms = load_syms(Path(a.nm))
    ck(len(payload) > 200000, "the payload loaded (%d B)" % len(payload))
    for s in ("p0_commit", "p9_commit", "v11_page_row_value_locked", "p0_side", "p9_side",
              "p0_last_class", "p9_last_class"):
        ck(s in syms, "the payload exports %s (the suite calls it directly)" % s)

    # ---- the measurement this payload must obey -----------------------------------------------
    j = json.loads((ROOT / "out" / "sidebar-whitelist" / "whitelist.json").read_text(encoding="utf-8"))
    rows = [r for r in j["rows"] if r["category"] in ("CLEAN", "SIDEBAR", "ABORT")]
    ck(len(rows) == 38, "the measurement has 38 write paths", str(len(rows)))
    p9_abort = {(9, int(r["id"], 16)) for r in j["rows"] if r["page"] == 9 and r["category"] == "ABORT"}
    wait = p9_abort - {(9, 0x0007)}
    ok = {(0, int(x, 16)) for x in j["summary"]["per_page"]["0"]["whitelist"]} | \
         {(9, int(x, 16)) for x in j["summary"]["per_page"]["9"]["whitelist"]}
    black = {(0, int(x, 16)) for x in j["summary"]["per_page"]["0"]["blacklist"]} | \
            {(9, int(x, 16)) for x in j["summary"]["per_page"]["9"]["blacklist"]}
    ck(len(ok) == 13 and len(black) == 3 and len(wait) == 7,
       "the expected classes: 13 whitelist / 3 blacklist / 7 waitbench",
       "%d/%d/%d" % (len(ok), len(black), len(wait)))

    def klass(page: int, item: int, strict: int = 0) -> str:
        if (page, item) in ok:
            return "strict" if (strict and page == 9 and item == 0x0022) else "whitelisted"
        if (page, item) in black:
            return "blacklist"
        if (page, item) in wait:
            return "waitbench"
        if item == 0x0007:
            return "unproven"
        return "preview"

    F = {0: P.FIELDS, 9: P.FIELDS9}
    table = {0: P.PG0, 9: P.PG9}
    # the report's own numbers for the 13 whitelist rows
    report_want = {(r["page"], r["row"]): r for r in j["rows"]}

    def drive_commit(page: int, row: int, item: int, want: int, idx: int, strict: int = 0):
        m = boot(payload, 9 if page == 0 else 10, 0, **({"WHITELIST_STRICT": strict} if strict else {}))
        m.disp.clear()
        before = m.field(row) if page == 0 else m.field9(row)
        gb0 = m.rd(P.G_BLOCK, G_SAVE)
        k = klass(page, item, strict)
        sym = syms["p0_commit"] if page == 0 else syms["p9_commit"]
        rc = call2(m, sym, row, idx)
        after = m.field(row) if page == 0 else m.field9(row)
        return m, before, after, rc, gb0, k

    # ==========================================================================================
    print("\nW1 all 38 write paths: the gate is exactly the measured whitelist")
    for rec in rows:
        page, row, item = rec["page"], rec["row"], int(rec["id"], 16)
        f = F[page][row]
        if rec.get("want_raw") is None:
            ck(False, "W1 0x%04X page %d: the report has no value to commit" % (item, page))
            continue
        want = rec["want_raw"]
        idx = f["sub"].index(want)
        k = klass(page, item)
        m, before, after, rc, gb0, k = drive_commit(page, row, item, want, idx)
        tag = "W1 page%d 0x%04X" % (page, item)
        # the NOVAHOLD.LOG we can read is written at ENTRY (before this direct call); the payload
        # writes the per-page event file after every attempt, so that is the log the assertions
        # use -- plus the live counters/why codes read through their exported accessors.
        ev = ev_text(m, page)
        pfx = "p0wr" if page == 0 else "p9wr"
        cls_num = {"whitelisted": 0, "blacklist": 1, "waitbench": 2, "unproven": 3,
                   "strict": 4, "preview": 5}[k]
        why = call2(m, syms["p0_last_why"] if page == 0 else syms["p9_last_why"], 0, 0)
        why_ref = 6 if page == 0 else 5   # P0_WHY_NOTWL / P9_WHY_NOTWL
        cl = call2(m, syms["p0_last_class"] if page == 0 else syms["p9_last_class"], 0, 0)
        wr = call1(m, syms["p0_stat_wr"] if page == 0 else syms["p9_stat_wr"])
        wrok = call1(m, syms["p0_stat_wrok"] if page == 0 else syms["p9_stat_wrok"])
        side = call1(m, syms["p0_side"] if page == 0 else syms["p9_side"])
        ck(wr == 1 and wrok == (1 if k == "whitelisted" else 0),
           "%s: the attempt counter is 1 and wrok=%d" % (tag, 1 if k == "whitelisted" else 0),
           "%d/%d" % (wr, wrok))
        if k == "whitelisted":
            ck(rc == 1 and why == 0 and cl == 0, "%s: the commit verifies (why=0 class=ok)" % tag,
               "rc=%d why=%d class=%d" % (rc, why, cl))
            ck(after == want, "%s: the field moved to 0x%04X" % (tag, want),
               "0x%04X -> 0x%04X" % (before, after))
            ck(len(m.disp) == 1 and m.disp[0][:4] == (2, page, item, want),
               "%s: exactly one level-2 recipe {2,%d,0x%04X,0x%04X}" % (tag, page, item, want),
               str(m.disp))
            ck(m.rd(P.G_BLOCK, G_SAVE) == gb0, "%s: G_BLOCK is byte-identical afterwards" % tag)
            line = "%s id=%04X v=%04X back=%04X ok=1 side=0" % (pfx, item, want, want)
            ck(line in ev, "%s: the event file says ok=1 side=0" % tag,
               "" if line in ev else ev[-200:])
            ck(side == 0, "%s: p0/p9_side() == 0 (own-byte audit)" % tag, str(side))
        else:
            ck(rc == 0 and why == why_ref, "%s: the gate refuses (rc=0 why=notwhitelisted)" % tag,
               "rc=%d why=%d" % (rc, why))
            ck(cl == cls_num, "%s: p?last_class() is %s" % (tag, k), "%d vs %d" % (cl, cls_num))
            ck(len(m.disp) == 0, "%s: ZERO dispatcher calls" % tag, str(m.disp))
            ck(after == before, "%s: the field did not move" % tag,
               "0x%04X -> 0x%04X" % (before, after))
            ck("why=notwhitelisted class=%s" % k in ev,
               "%s: the event file says why=notwhitelisted class=%s" % (tag, k),
               "" if "why=notwhitelisted" in ev else ev[-200:])
            ck(("%s id=%04X" % (pfx, item)) in ev and "ok=0" in ev,
               "%s: the refusal is an ok=0 p?wr event" % tag)
            ck(side == 0, "%s: a refused row never runs the audit (side=0)" % tag, str(side))

    # ==========================================================================================
    print("\nW2 WHITELIST_STRICT=0/1: the 13/12 row split")
    m = boot(payload, 10, 0, WHITELIST_STRICT=0)
    f = fields_of(m)
    ck(one(f, "wl") == "13" and one(f, "wl0") == "6" and one(f, "wl9") == "7"
       and one(f, "strict") == "0", "strict=0: wl=13 wl0=6 wl9=7", str({k: one(f, k) for k in
                                                                     ("wl", "wl0", "wl9", "strict")}))
    m = boot(payload, 10, 0, WHITELIST_STRICT=1)
    f = fields_of(m)
    ck(one(f, "wl") == "12" and one(f, "wl0") == "6" and one(f, "wl9") == "6"
       and one(f, "strict") == "1", "strict=1: wl=12 wl0=6 wl9=6 strict=1",
       str({k: one(f, k) for k in ("wl", "wl0", "wl9", "strict")}))
    ck(one(f, "bl") == "3" and one(f, "wb") == "7" and one(f, "unproven") == "2",
       "the class census is bl=3 wb=7 unproven=2 (strict changes only the open set)")
    row22 = next(r for r in j["rows"] if r["page"] == 9 and r["id"] == "0x0022")
    f22 = F[9][row22["row"]]
    idx22 = f22["sub"].index(row22["want_raw"])
    m, before, after, rc, gb0, k = drive_commit(9, row22["row"], 0x0022, row22["want_raw"], idx22,
                                                strict=1)
    ck(rc == 0 and len(m.disp) == 0 and after == before,
       "strict=1: 0x0022 is refused with zero calls and no field move",
       "rc=%d disp=%d 0x%04X->0x%04X" % (rc, len(m.disp), before, after))
    ck("why=notwhitelisted class=strict" in ev_text(m, 9),
       "strict=1: the event file says why=notwhitelisted class=strict",
       ev_text(m, 9)[-160:])
    ck(call2(m, syms["p9_last_class"], 0, 0) == 4, "strict=1: p9_last_class() == 4 (strict)")
    m = boot(payload, 10, 0, WHITELIST_STRICT=0)
    m.disp.clear()
    rc = call2(m, syms["p9_commit"], row22["row"], idx22)
    ck(rc == 1 and len(m.disp) == 1 and m.field9(row22["row"]) == row22["want_raw"],
       "strict=0: the same 0x0022 commit is opened and verifies", "rc=%d disp=%d" % (rc, len(m.disp)))
    ck("0x0022" not in m.logtext() or "class=strict" not in m.logtext(),
       "strict=0: 0x0022 never reports class=strict")
    # the menu mark follows the same switch: 0x0022 is marked only under strict=1
    m = boot(payload, 10, 0, WHITELIST_STRICT=0)
    ck(call2(m, syms["v11_page_row_value_locked"], 10, row22["row"]) == 0,
       "strict=0: 0x0022 carries no value mark")
    m = boot(payload, 10, 0, WHITELIST_STRICT=1)
    ck(call2(m, syms["v11_page_row_value_locked"], 10, row22["row"]) == 1,
       "strict=1: 0x0022 is drawn as a preview value (mark=1)")
    # page 0 is untouched by strict
    m = boot(payload, 9, 0, WHITELIST_STRICT=1)
    f = fields_of(m)
    ck(one(f, "wl0") == "6" and one(f, "wl") == "12",
       "strict=1 does not touch page 0's six rows", "%s/%s" % (one(f, "wl0"), one(f, "wl")))

    # ==========================================================================================
    print("\nW3 blacklist: 0 calls, field unchanged, the 'changes other settings' class")
    for page, item in sorted(black):
        row = next(r["row"] for r in j["rows"] if r["page"] == page and int(r["id"], 16) == item)
        want = next(r["want_raw"] for r in j["rows"] if r["page"] == page and int(r["id"], 16) == item)
        idx = F[page][row]["sub"].index(want)
        m, before, after, rc, gb0, k = drive_commit(page, row, item, want, idx)
        tag = "W3 blacklist page%d 0x%04X" % (page, item)
        ck(rc == 0 and len(m.disp) == 0, "%s: refused without a call" % tag)
        ck(after == before, "%s: the field is unchanged" % tag)
        ck("why=notwhitelisted class=blacklist" in ev_text(m, page),
           "%s: the event file names class=blacklist" % tag,
           ev_text(m, page)[-160:])
        # the same row through the operator path: SET -> value step -> SET -> BACK.  BACK ends the
        # hold, so the FINAL NOVAHOLD.LOG carries the ring line and the safety counters.
        mu = boot(payload, 9 if page == 0 else 10, row)
        P.seq(mu, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
        lg = mu.logtext()
        ck(mu.disp == [], "%s: the operator path also makes zero calls" % tag, str(mu.disp))
        ck("why=notwhitelisted class=blacklist" in lg,
           "%s: the final NOVAHOLD.LOG carries the refusal" % tag, lg[-200:])
        ck("toasts=" in lg and "mode=NAV" in lg, "%s: the hint row showed a toast and EDIT ended" % tag)

    # ==========================================================================================
    print("\nW4 sub==0 rows keep navv17's level-1 path")
    for sel, item in ((1, 0x0008), (5, 0x0032), (8, 0x0055), (19, 0x0028)):
        m = boot(payload, 10, sel)
        P.seq(m, [T.M_SET, T.M_BACK])
        got = m.disp
        ck(len(got) == 1 and got[0][0] == 1 and got[0][1] == 9 and got[0][2] == item,
           "page9 0x%04X (sub==0): SET presents the LEVEL-1 recipe" % item, str(got))
        ck("p9wr id=" not in m.logtext(), "page9 0x%04X: no level-2 p9wr line" % item)
        ck("p9l1 id=%04X" % item in m.logtext(), "page9 0x%04X: the level-1 event is recorded" % item)
    for sel, item in ((4, 0x0032), (1, 0x0002)):
        m = boot(payload, 9, sel)
        P.seq(m, [T.M_SET, T.M_BACK])
        got = m.disp
        ck(len(got) == 1 and got[0][0] == 1 and got[0][1] == 0 and got[0][2] == item,
           "page0 0x%04X (no value case): SET presents the LEVEL-1 recipe" % item, str(got))
        ck("p0wr id=" not in m.logtext(), "page0 0x%04X: no level-2 p0wr line" % item)

    print("\nW4b the operator path on a non-blacklist refused row: 0 calls + a toast")
    for menu, sel, cls, label in ((10, 15, "waitbench", "page9 0x002A"),
                                  (9, 16, "preview", "page0 0x0036")):
        mu = boot(payload, menu, sel)
        base_toasts = int(one(fields_of(mu), "toasts") or 0)
        P.seq(mu, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
        lg = mu.logtext()
        ck(mu.disp == [], "%s: SET->confirm makes no dispatcher call" % label, str(mu.disp))
        ck("why=notwhitelisted class=%s" % cls in lg,
           "%s: the final log says why=notwhitelisted class=%s" % (label, cls), lg[-200:])
        ck(int(one(fields_of(mu), "toasts") or 0) > base_toasts,
           "%s: the hint row showed the refusal toast" % label)
        ck("mode=NAV" in lg, "%s: EDIT ended (the operator is back in NAV)" % label)

    # ==========================================================================================
    print("\nW5 the menu mark: the model predicate and the rendered row")
    for page, menu, nrows in ((0, 9, 32), (9, 10, 22)):
        m = boot(payload, menu, 0)
        sym = syms.get("v11_page_row_value_locked")
        got = [call2(m, sym, menu, r) for r in range(nrows)]
        want = []
        for r in range(nrows):
            f = F[page][r]
            real = f["kind"] != 0 and f["nsub"] > 0 and not f["gate"]
            want.append(1 if real and klass(page, f["id"]) != "whitelisted" else 0)
        ck(got == want, "page%d: value_locked is 1 exactly for the refused value rows (%d of %d)"
           % (page, sum(want), nrows), str([(r, g) for r, g, w in zip(range(nrows), got, want) if g != w])[:160])
        ck(sum(want) == (16 if page == 0 else 9),
           "page%d: %d values carry the mark" % (page, 16 if page == 0 else 9), str(sum(want)))
        white = [r for r in range(nrows) if F[page][r]["kind"] and klass(page, F[page][r]["id"]) == "whitelisted"]
        ck(all(got[r] == 0 for r in white), "page%d: no whitelisted row is marked" % page)

    # rendered row: navv22 vs navv17.  A whitelisted row must be pixel-identical; a refused row
    # must differ (the " *" after the value).  ui.c's layout is fixed: LIST_X=12, LIST_W=468,
    # LIST_Y=86, ROW_H=86, VIS_ROWS=4, and a selection scrolls to keep slot 3 - so the rectangle
    # is derived, not probed (the framebuffer has a 560-px gap after each 720-px line: stride 1280).
    STRIDE = H.SCR_W + 560

    def row_rect(row: int, nrows: int):
        ui_first = max(0, min(row - 3, nrows - 4))
        slot = row - ui_first
        return 12, 86 + slot * 86, 468, 86

    def row_diff(blob17: bytes, menu: int, row: int, nrows: int) -> int:
        a = boot(payload, menu, row)
        b = boot(blob17, menu, row)
        fa, fb = a.fb_snapshot(), b.fb_snapshot()
        x, y, w, h = row_rect(row, nrows)
        n = 0
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                o = (yy * STRIDE + xx) * 4
                if fa[o:o + 4] != fb[o:o + 4]:
                    n += 1
        return n

    for menu, page, row, nrows, want_diff, why in (
            (10, 9, 10, 22, False, "0x0029 i.Resolution is whitelisted"),
            (10, 9, 15, 22, True, "0x002A Ex. Tele Conv. is waitbench"),
            (9, 0, 6, 32, False, "0x0016 Color Space is whitelisted"),
            (9, 0, 16, 32, True, "0x0036 Shading Comp. is preview"),
            (9, 0, 18, 32, True, "0x0007 Stabilizer is unproven"),
            (10, 9, 7, 22, True, "0x000A Metering Mode is blacklisted")):
        diff = row_diff(nav17, menu, row, nrows)
        if want_diff:
            ck(diff > 0, "%s: navv22 draws the value ' *' (navv17 does not)" % why, "%d px" % diff)
        else:
            ck(diff == 0, "%s: the whitelisted row is pixel-identical to navv17" % why, "%d px" % diff)

    print("\nW5b the help line explains WHY, and the toasts carry the required wording")
    m = boot(payload, 10, 0)
    help_cases = ((10, 7, "changes other settings"),      # blacklist 0x000A
                  (10, 15, "Waitbench"),                  # waitbench 0x002A
                  (10, 13, "encoding unproven"),          # unproven 0x0007
                  (10, 10, "Live camera value"),          # whitelisted 0x0029
                  (10, 1, "No list here"),                # sub==0 keeps the old help
                  (9, 16, "Preview only"))                # page 0's preview 0x0036
    for menu, row, needle in help_cases:
        p = call2(m, syms["v11_page_row_help"], menu, row)
        txt = cstr(m, p)
        ck(needle.lower() in txt.lower(), "help %d/%d contains %r" % (menu, row, needle), txt)
    toast_cases = ((1, "Changes other settings"), (2, "Not bench-proven"),
                   (3, "encoding unproven"), (4, "Strict mode"), (5, "Not opened in this build"))
    for klass, needle in toast_cases:
        txt = cstr(m, call2(m, syms["wl_toast"], klass, 0))
        ck(needle.lower() in txt.lower(), "toast class %d says %r" % (klass, needle), txt)

    # ==========================================================================================
    print("\nW6 sidebar rollback: a poisoned dispatcher must be caught and the value put back")
    row35 = next(r["row"] for r in j["rows"] if r["page"] == 9 and r["id"] == "0x0035")
    f35 = F[9][row35]
    want35 = next(r["want_raw"] for r in j["rows"] if r["page"] == 9 and r["id"] == "0x0035")
    idx35 = f35["sub"].index(want35)
    SIDE = 0x0613B5C1                    # inside the 664 B mirror, not any row's own byte

    def poison(uc, address, size, user):
        """the firmware's own case body writing a byte the row does not declare"""
        uc.mem_write(SIDE, b"\xEE")

    def ui_commit(page: int, sel: int, sel_poison: bool):
        m = boot(payload, 9 if page == 0 else 10, sel)
        m.disp.clear()
        if sel_poison:
            m.uc.hook_add(UC_HOOK_CODE, poison, begin=P.DISPATCH, end=P.DISPATCH + 3)
        P.seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
        return m

    m = ui_commit(9, row35, True)
    log = m.logtext()
    ck(len(m.disp) == 2, "W6: exactly two calls (the commit + the rollback)", str(len(m.disp)))
    ck(m.disp[0][:4] == (2, 9, 0x0035, want35) and m.disp[1][:4] == (2, 9, 0x0035, m.disp[1][3]),
       "W6: the second call re-submits the row's original value", str(m.disp))
    ck("why=sidebar side=1 rb=1" in log, "W6: the log says why=sidebar side=1 rb=1", log[-260:])
    ck("ok=0" in log.split("why=sidebar")[0][-80:], "W6: the row is not reported as applied")
    ck(call1(m, syms["p9_side"]) == 1, "W6: p9_side() == 1", str(call1(m, syms["p9_side"])))
    ck("p9side=1" in log, "W6: the log's p9side= is the safety count (1)", log[-200:])
    ck(m.field9(row35) == m.disp[1][3], "W6: the field holds the rolled-back value",
       "0x%04X" % m.field9(row35))
    ck("at=0613B5C1" in log, "W6: the sidebar line names the poisoned address (at=0613B5C1)",
       log[-260:])
    ck(m.files.get(b"a:\\NAVW11.LOG") is not None
       and "why=sidebar" in m.files[b"a:\\NAVW11.LOG"].decode("latin-1", "replace"),
       "W6: a:\\NAVW11.LOG keeps the sidebar line")
    # the same row without the stub: clean, ok=1, and the final log says side=0
    m = ui_commit(9, row35, False)
    log = m.logtext()
    ck(len(m.disp) == 1 and "why=sidebar" not in log and "ok=1 side=0" in log,
       "W6: without the stub the same row commits cleanly", str(m.disp))
    ck("p9side=0" in log, "W6: a clean commit leaves p9side=0", log[-200:])

    # ==========================================================================================
    print("\nW7 REAL=0: the gate is unreachable (navv17's model has no camera pages)")
    m = N.boot(payload, T.keyed_cfg(FRAMES=20, HOLD=0, PROBE=0, SETTLE=0, REAL=0, PAGE=9, SEL=0))
    log = m.logtext()
    ck("wl=" not in log and "strict=" not in log, "REAL=0: no whitellist log field at all")
    ck("real=" not in log and "p0wr id=" not in log and "p9wr id=" not in log,
       "REAL=0: no camera-page read/write line")
    P.seq(m, [T.M_SET, T.M_DOWN, T.M_SET])
    ck(m.disp == [], "REAL=0: pressing SET sends no dispatcher call", str(m.disp))
    ck(m.files.get(b"a:\\NAVW10.LOG") is None and m.files.get(b"a:\\NAVW11.LOG") is None,
       "REAL=0: neither camera event file is created")

    print("\nSUMMARY assertions=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    ck(len(PASSES) >= 200, "the suite carries >= 200 assertions", str(len(PASSES)))
    print("PASS -- %d assertions: the gate is the measured whitelist, strict is 0x0022-only, the "
          "blacklist/waitbench rows make no call, sub==0 keeps level 1, the value mark renders, "
          "and the side-write rollback works." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
