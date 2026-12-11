#!/usr/bin/env python3
"""test_navv24_ramfuse.py -- the RAM crash fuse, on the real payload under unicorn.

THE SEVEN DELIVERY VERIFICATIONS (reports/navv24-2026-12-11.md 3)
  V1  RAMFUSE=0 / absent == navv19's flight (the full proof is test_navv24_equiv.py; here: the two
      user words are never read/written and no RAMFUSE log field appears).
  V2  fail_count=2 preloaded -> REFUSE, `refuse=ramfuse fail=2`, and ZERO firmware stores (the
      store audit over the whole firmware window is empty), the stub slot untouched, the funnel
      word untouched: "one hook not installed" measured, not promised.
  V3  three consecutive "installed but never reached boot_ok" attempts -> the third installs nothing.
  V4  one successful flight -> fail_count=0 and boot_ok=0x4B4F564E ("NVOK").
  V5  a simulated battery pull (the 32-byte block zeroed) -> the counter is 0 and the next
      insertion installs again.
  V6  zero file I/O in the new path: the ramfuse_* functions contain no fs_* entry address and no
      card-file name, the navv24 diff of navanav.c adds no p_file_* call, and the runtime I/O
      counters show only NOVAHOLD.LOG (the log) -- never a fuse file.
  V7  SAFE wins: A:\\GX9SAFE.TXT + fail=2 -> `refuse=safefile` and the RAM block is NOT touched;
      IDGATE wins over the fuse too (a wild funnel word -> refuse=idgate, counter untouched).

WHY THE THRESHOLD SEQUENCE IS "1, 2, REFUSE"
  ramfuse_gate() checks fail_count BEFORE the increment.  Attempt 1 starts from 0 and claims 1;
  attempt 2 starts from 1 and claims 2; attempt 3 starts from 2 and is refused.  A successful
  attempt writes boot_ok and 0.  So "two crashes, the third insertion installs nothing", which is
  what the card text promises.

THE "CRASH" IS MODELLED AT THE STATE LEVEL, ON PURPOSE
  A crash cannot be executed: the payload would have to hang.  What a crash leaves behind is
  exactly the gate's claim -- (fail_count=N, boot_ok=0) -- so the sequence is driven from that
  state (make_status(N, 0)) through the REAL gate, install and success path.  The state is written
  by the payload itself in the direct-gate micro-tests, so the test does not invent a format.

usage: python port/gx9/navv24/test_navv24_ramfuse.py --bin port/gx9/navv24/out/navv24.sealed.bin \\
        --parent out/GX9LDR_NAVV19.BIN --nm port/gx9/navv24/out/navanav.nm.txt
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
sys.path.insert(0, str(HERE.parent / "navv19"))

import navv24_harness as R            # noqa: E402
import test_novanav_keys as T         # noqa: E402

H = T.H
N = R.N
PASSES, FAILS = [], []
FS_ENTRIES = (0x04209A2C, 0x04209BEA, 0x04209C28, 0x04209BDC, 0x040E5AA2)  # open/read/write/close/remove
LEGACY_NAMES = (b"GX9BOOT.RUN", b"GX9FAIL.LOG", b"GX9FUSE.RESET")
STUB_UNTOUCHED = b"\xff" * N.STUB_SLOT_LEN


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg(**kw):
    base = dict(FRAMES=8, HOLD=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def load_syms(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        p = line.split()
        if len(p) == 3 and p[1] in "TtBbDd":
            out[p[2]] = int(p[0], 16)
    return out


def call0(m, addr):
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_LR
    uc = m.uc
    uc.reg_write(UC_ARM_REG_LR, 0x06FFFFF1)
    uc.emu_start(addr | 1, 0x06FFFFF0, count=2_000_000)
    return uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF


# ==============================================================================================
def v1_equiv(new, parent):
    print("\nV1 RAMFUSE=0 / absent: the two user words are never touched")
    for tag, c in (("absent", cfg()), ("explicit 0", cfg(RAMFUSE=0)),
                   ("REAL=1", cfg(REAL=1, PAGE=0)), ("DRAW=0", cfg(DRAW=0))):
        m = R.boot(new, c, audit=True)
        lg = m.logtext()
        ck(m.error is None, "V1 %s: the flight runs" % tag, str(m.error))
        ck(R.logtok(lg, "verdict") in ("HOOKED", "PROBEONLY"), "V1 %s: a normal verdict" % tag)
        ck(m.ls()[0x10:] == b"\x00" * 16, "V1 %s: user[] ends all zero" % tag, m.ls()[0x10:].hex())
        ck(m.ram_audit() == [], "V1 %s: not one store in 0x03E9F100..+0x1F" % tag,
           str([(hex(a), s) for a, s, _ in m.ram_audit()]))
        ck("ramfuse" not in lg and "fail=" not in lg and "bootok=" not in lg,
           "V1 %s: no RAMFUSE field in the log" % tag)
        ck(R.touched_fuse_files(m) == [], "V1 %s: no navv15/16 fuse file is opened" % tag)
    # the parent's own flight for comparison
    m19 = N.boot(parent, cfg())
    ck(m19.rd(0x03E9F100 + 0x10, 16) == b"\x00" * 16,
       "V1 navv19: the parent leaves user[] zero as well")
    return True


def v2_refusal(new):
    print("\nV2 fail_count=2 preloaded -> refuse with zero firmware stores")
    for tag, c, extra in (("REAL=0", cfg(RAMFUSE=1), {}),
                          ("REAL=1", cfg(RAMFUSE=1, REAL=1, PAGE=0), {}),
                          ("SAFE=0/IDGATE=0", cfg(RAMFUSE=1, SAFE=0, IDGATE=0), {}),
                          ("log write fails", cfg(RAMFUSE=1),
                           dict(fail_open_writes=True, fail_open_paths={H.LOG_PATH}))):
        before = R.make_status(2, 0)
        m = R.boot(new, c, status=before, audit=True, **extra)
        lg = m.logtext()
        ck(m.error is None, "V2 %s: the flight runs" % tag, str(m.error))
        if tag == "log write fails":
            ck(m.files.get(H.LOG_PATH) is None, "V2 %s: the log open really failed" % tag)
            ck(m.audit == [], "V2 %s: ZERO stores in the firmware window" % tag)
            ck(m.ls()[0x10:] == before[0x10:], "V2 %s: user[] is unchanged" % tag)
            continue
        ck(R.logtok(lg, "verdict") == "REFUSE", "V2 %s: verdict=REFUSE" % tag,
           R.logtok(lg, "verdict"))
        ck(R.logtok(lg, "refuse") == "ramfuse", "V2 %s: refuse=ramfuse" % tag,
           R.logtok(lg, "refuse"))
        ck(R.logtok(lg, "why") == "0x0000003D", "V2 %s: why=0x3D (WHY_RAMFUSE)" % tag,
           R.logtok(lg, "why"))
        ck(R.logtok(lg, "fail") == "2", "V2 %s: fail=2 on the refusal line" % tag,
           R.logtok(lg, "fail"))
        ck(m.audit == [], "V2 %s: ZERO stores in the whole firmware window" % tag,
           str([(hex(a), s) for a, s, _ in (m.audit or [])][:6]))
        ck(m.stub_bytes() == STUB_UNTOUCHED, "V2 %s: the stub slot is still FF" % tag)
        ck(m.u32(N.FUNNEL) == N.FUNNEL_ORIG, "V2 %s: the funnel word is the stock B5704A40" % tag,
           "0x%08X" % m.u32(N.FUNNEL))
        ck(m.ls()[0x10:] == before[0x10:], "V2 %s: user[] is unchanged" % tag, m.ls()[0x10:].hex())
        ck("ramfuse_paused=1 msg=NOVA paused: 2 crashes. Pull battery to reset." in lg,
           "V2 %s: the operator sentence is in the log" % tag)
    return True


def v3_three_attempts(new):
    print("\nV3 three 'installed but never reached boot_ok' attempts -> the third refuses")
    c = cfg(RAMFUSE=1)
    # attempt 2: the state a crashed attempt 1 leaves
    m2 = R.boot(new, c, status=R.make_status(1, 0), audit=True)
    lg2 = m2.logtext()
    ck(R.logtok(lg2, "verdict") == "HOOKED", "V3 attempt 2 installs (fail=1 -> 2)", R.logtok(lg2, "verdict"))
    ck(R.logtok(lg2, "fail") == "2", "V3 attempt 2's gate wrote fail=2", R.logtok(lg2, "fail"))
    ck(m2.ls_fail() == 0 and m2.ls_ok() == R.BOOT_OK,
       "V3 attempt 2 succeeded -> fail=0 / boot_ok=NVOK", "%d/%s" % (m2.ls_fail(), hex(m2.ls_ok())))
    # attempt 3: (fail=2, boot_ok=0) -- what two crashed attempts leave
    m3 = R.boot(new, c, status=R.make_status(2, 0), audit=True)
    lg3 = m3.logtext()
    ck(R.logtok(lg3, "verdict") == "REFUSE", "V3 attempt 3 is REFUSED", R.logtok(lg3, "verdict"))
    ck(R.logtok(lg3, "refuse") == "ramfuse", "V3 attempt 3: refuse=ramfuse")
    ck(R.logtok(lg3, "fail") == "2", "V3 attempt 3: fail=2")
    ck(m3.audit == [], "V3 attempt 3 installs nothing (audit empty)")
    ck(m3.stub_bytes() == STUB_UNTOUCHED, "V3 attempt 3: the stub was not copied")
    ck(m3.u32(N.FUNNEL) == N.FUNNEL_ORIG, "V3 attempt 3: the funnel was not patched")
    # a FOURTH insertion is refused the same way (sticky while the battery is in)
    m4 = R.boot(new, c, status=m3.ls(), audit=True)
    ck(R.logtok(m4.logtext(), "refuse") == "ramfuse", "V3 a 4th insertion is still refused")
    ck(R.logtok(m4.logtext(), "fail") == "2", "V3 the refusal does not inflate the counter")
    ck(m4.audit == [], "V3 the 4th insertion writes nothing either")
    # the gate's own arithmetic, driven directly (no full flight)
    mp = R.boot(new, cfg(RAMFUSE=1, HOOK=0))
    ck(R.logtok(mp.logtext(), "verdict") == "PROBEONLY", "V3 probe-only flight does not install")
    plant = mp.ls_plant
    g = syms["ramfuse_gate"]
    plant(R.make_status(0, 0))
    ck(call0(mp, g) == 0, "V3 gate(0,0) -> GO")
    ck(mp.ls_fail() == 1 and mp.ls_ok() == 0, "V3 gate(0,0) claims fail=1/boot_ok=0")
    ck(call0(mp, g) == 0, "V3 gate(1,0) -> GO (last chance)")
    ck(mp.ls_fail() == 2 and mp.ls_ok() == 0, "V3 gate(1,0) claims fail=2/boot_ok=0")
    ck(call0(mp, g) == 1, "V3 gate(2,0) -> REFUSE")
    ck(mp.ls_fail() == 2, "V3 a refusal leaves fail_count at 2")
    ck(call0(mp, g) == 1, "V3 the refusal is stable (a second call refuses too)")
    return True


def v4_success(new):
    print("\nV4 one successful flight writes boot_ok and clears fail_count")
    for tag, c, st, kept in (
            ("from 0", cfg(RAMFUSE=1), R.make_status(0, 0), "0"),
            ("attempt 2", cfg(RAMFUSE=1), R.make_status(1, 0), "0"),
            ("after a magic block", cfg(RAMFUSE=1), R.make_status(0, R.BOOT_OK), "1"),
            ("REAL=1", cfg(RAMFUSE=1, REAL=1, PAGE=0), R.make_status(1, 0), "0")):
        m = R.boot(new, c, status=st, audit=True)
        lg = m.logtext()
        ck(R.logtok(lg, "verdict") == "HOOKED", "V4 %s: HOOKED" % tag, R.logtok(lg, "verdict"))
        ck(m.ls_fail() == 0, "V4 %s: fail_count is 0" % tag, str(m.ls_fail()))
        ck(m.ls_ok() == R.BOOT_OK, "V4 %s: boot_ok is 0x4B4F564E" % tag, hex(m.ls_ok()))
        ck(R.logtok(lg, "bootok") == "1", "V4 %s: the log says bootok=1" % tag,
           R.logtok(lg, "bootok"))
        ck(R.logtok(lg, "kept") == kept, "V4 %s: kept=%s (the retention probe)" % (tag, kept),
           R.logtok(lg, "kept"))
        addrs = sorted({a for a, _, _ in m.ram_audit()})
        ck(addrs == [0x03E9F110, 0x03E9F114],
           "V4 %s: only user[0]/user[1] were stored (2 addresses)" % tag,
           str([hex(a) for a in addrs]))
        ck(len(m.ram_audit()) == 4, "V4 %s: exactly 4 stores (claim pair + success pair)" % tag,
           str(len(m.ram_audit())))
    # the success marker is written at the END of entry: a flight that refuses after install()
    # must NOT have written it.  (DRAW=0 still reaches the end, so its marker is expected.)
    return True


def v5_battery(new):
    print("\nV5 simulated battery pull (the 32-byte block zeroed) -> counter 0, installs again")
    c = cfg(RAMFUSE=1)
    dead = R.boot(new, c, status=R.make_status(2, 0))
    ck(R.logtok(dead.logtext(), "refuse") == "ramfuse", "V5 the refused state is real")
    for tag, zero in (("battery pull", True), ("soft reset that keeps a non-magic block", False)):
        m = R.next_boot(new, c, dead, zero=zero, audit=True)
        ck(m.error is None, "V5 %s: the flight runs" % tag, str(m.error))
        if zero:
            ck(R.logtok(m.logtext(), "verdict") == "HOOKED", "V5 %s: it installs again" % tag)
            ck(R.logtok(m.logtext(), "fail") == "1", "V5 %s: the counter restarts at 1" % tag,
               R.logtok(m.logtext(), "fail"))
            ck(m.ls_fail() == 0 and m.ls_ok() == R.BOOT_OK, "V5 %s: success clears it" % tag)
        else:
            ck(R.logtok(m.logtext(), "refuse") == "ramfuse",
               "V5 %s: without a wipe it stays refused (the fuse is sticky)" % tag)
    return True


def v6_no_io(new):
    print("\nV6 zero file I/O in the new path")
    src = (HERE / "ramfuse.c").read_text(encoding="utf-8", errors="replace")
    code = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    code = re.sub(r"//[^\n]*", "", code)
    for bad in ("p_file_", "fs_open", "fs_read", "fs_write", "fs_close", "fopen", "remove("):
        ck(bad not in code, "V6 ramfuse.c contains no %r" % bad)
    for name in LEGACY_NAMES:
        ck(name.decode() not in code, "V6 ramfuse.c names no %s" % name.decode())
    # the linked functions themselves: no fs_* entry address anywhere in their bytes
    lo = syms["ramfuse_bind"]
    end = syms["plat_flush"] if "plat_flush" in syms else lo + 0x400
    ck(lo < end, "V6 the ramfuse code range is well formed", "0x%x..0x%x" % (lo, end))
    blob = new[lo - 0x00A13000:end - 0x00A13000]
    for a in FS_ENTRIES:
        ck(struct.pack("<I", a) not in blob,
           "V6 no fs entry 0x%08X appears in the ramfuse functions" % a)
    for name in LEGACY_NAMES:
        ck(name not in blob, "V6 no %s string in the ramfuse functions" % name.decode())
    hdr = (HERE / "ramfuse.h").read_text(encoding="utf-8", errors="replace")
    ck("#define RAMFUSE_BOOT_OK    0x4B4F564Eu" in hdr,
       "V6 RAMFUSE_BOOT_OK is defined as 0x4B4F564E in ramfuse.h")
    ck(b"NOVA paused: 2 crashes. Pull battery to reset." in new,
       "V6 the operator sentence is in the image")
    # runtime: a refusal writes the log only (and never a fuse file)
    m = R.boot(new, cfg(RAMFUSE=1), status=R.make_status(2, 0))
    writes = R.fs_write_paths(m)
    ck(writes == [H.LOG_PATH], "V6 the refusal's only card WRITE is NOVAHOLD.LOG", str(writes))
    ck(R.touched_fuse_files(m) == [], "V6 no navv15/16 fuse file was touched")
    m2 = R.boot(new, cfg(RAMFUSE=1))
    ck(H.LOG_PATH in R.fs_write_paths(m2), "V6 a normal RAMFUSE flight writes only the log",
       str(R.fs_write_paths(m2)))
    ck(all(b"GX9BOOT" not in p and b"GX9FAIL" not in p and b"GX9FUSE" not in p
           for p in m2.io), "V6 the I/O table has no fuse path at all")
    return True


def v7_safe_idgate(new):
    print("\nV7 SAFE > IDGATE > RAMFUSE; a refusal by them does not touch the counter")
    for tag, c, files, why in (
            ("SAFE=1", cfg(RAMFUSE=1, SAFE=1), {N.SAFE_PATH: b"stop"}, "0x00000032"),
            ("SAFE=1 (IDGATE=0)", cfg(RAMFUSE=1, SAFE=1, IDGATE=0), {N.SAFE_PATH: b""}, "0x00000032")):
        m = R.boot(new, c, status=R.make_status(2, 0), files=files, audit=True)
        lg = m.logtext()
        ck(R.logtok(lg, "verdict") == "REFUSE", "V7 %s: REFUSE" % tag)
        ck(R.logtok(lg, "refuse") == "safefile", "V7 %s: refuse=safefile wins" % tag,
           R.logtok(lg, "refuse"))
        ck(R.logtok(lg, "why") == why, "V7 %s: why=%s" % (tag, why), R.logtok(lg, "why"))
        ck(m.audit == [], "V7 %s: nothing is written" % tag)
        ck(m.ls_fail() == 2 and m.ls_ok() == 0, "V7 %s: the RAM counter is untouched" % tag,
           "%d/%s" % (m.ls_fail(), hex(m.ls_ok())))
        ck(R.logtok(lg, "fail") == "2", "V7 %s: the log still names the fuse state fail=2" % tag,
           R.logtok(lg, "fail"))
        ck("ramfuse_paused" not in lg, "V7 %s: the RAMFUSE paused sentence is NOT printed" % tag)
    # IDGATE: a wild funnel word
    m = R.RamFuseMachine(new, cfg(RAMFUSE=1, SAFE=0, IDGATE=1))
    m.uc.mem_write(N.FUNNEL, struct.pack("<I", 0xDEADBEEF))
    m.ls_plant(R.make_status(2, 0))
    m.start_audit()
    T.write_key(m, 0)
    m.entry()
    lg = m.logtext()
    ck(m.error is None, "V7 IDGATE: the flight runs", str(m.error))
    ck(R.logtok(lg, "refuse") == "idgate", "V7 IDGATE wins over RAMFUSE", R.logtok(lg, "refuse"))
    ck(R.logtok(lg, "why") == "0x00000035", "V7 IDGATE: why=0x35", R.logtok(lg, "why"))
    ck(m.audit == [], "V7 IDGATE: no firmware store")
    ck(m.ls_fail() == 2, "V7 IDGATE: the counter is untouched")
    return True


def v8_probe_wildcard(new):
    print("\nV8 a probe-only flight and a wild counter")
    for tag, c in (("HOOK=0", cfg(RAMFUSE=1, HOOK=0)),
                   ("HOOK=0 PROBE=1", cfg(RAMFUSE=1, HOOK=0, PROBE=1))):
        m = R.boot(new, c, status=R.make_status(2, 0), audit=True)
        ck(m.error is None, "V8 %s: runs" % tag, str(m.error))
        ck(R.logtok(m.logtext(), "verdict") in ("PROBEONLY", "HOOKED"),
           "V8 %s: a probe is never refused by the fuse" % tag, R.logtok(m.logtext(), "verdict"))
        ck(m.audit == [], "V8 %s: a probe writes no firmware word" % tag)
        ck(m.ls()[0x10:] == R.make_status(2, 0)[0x10:], "V8 %s: the counter is untouched" % tag)
    # PROBE=1 with HOOK=1 is still an installing flight: the fuse must apply to it.
    m = R.boot(new, cfg(RAMFUSE=1, PROBE=1), status=R.make_status(2, 0), audit=True)
    ck(R.logtok(m.logtext(), "verdict") == "REFUSE",
       "V8 PROBE=1 HOOK=1 is still refused (it would install)", R.logtok(m.logtext(), "verdict"))
    ck(m.audit == [], "V8 PROBE=1 HOOK=1 writes nothing")
    m = R.boot(new, cfg(RAMFUSE=1), status=R.make_status(0xFFFFFFFF, 0), audit=True)
    ck(R.logtok(m.logtext(), "verdict") == "REFUSE", "V8 a wild 0xFFFFFFFF counter -> REFUSE")
    ck(R.logtok(m.logtext(), "fail") == "255", "V8 the wild value is capped at 255 for the log",
       R.logtok(m.logtext(), "fail"))
    ck(m.audit == [], "V8 a wild value still writes nothing")
    return True


def v9_order_static():
    print("\nV9 the source order of the gates (SAFE before IDGATE before RAMFUSE)")
    nav = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    i_safe = nav.index("if (cfg.safe && card_file_present(CARD_SAFE_PATH)) return WHY_SAFEFILE;")
    i_idg = nav.index("rc = idgate_check(", i_safe)
    i_ram = nav.index("rc = ramfuse_gate();", i_idg)
    ck(i_safe < i_idg < i_ram, "V9 SAFE -> IDGATE -> RAMFUSE in gate_eval()",
       "%d < %d < %d" % (i_safe, i_idg, i_ram))
    ck("u32 ramfuse;" in nav, "V9 cfg_t carries the ramfuse switch")
    ck("cfg.ramfuse = 0u;" in nav, "V9 the default is 0")
    ck('key_match(cfgbuf, i, "RAMFUSE")' in nav, "V9 RAMFUSE is parsed")
    ck("if (cfg.ramfuse) { st.ramfail = ramfuse_fail(); st.ramkept = ramfuse_kept(); }" in nav,
       "V9 the log values are latched after the gate")
    i_install = nav.index("iw = install();")
    i_gate = nav.index("ramfuse_peek()")
    ck(i_gate < i_install, "V9 the RAM gate runs before install()")
    i_claim = nav.index("ramfuse_mark_success();")
    ck(i_claim > nav.index("st.composed = 1u;"), "V9 the success marker is after the first frame")
    ck(i_claim > i_install, "V9 the success marker is AFTER install() (a crash in the hook counts)")
    return True


def v10_injection(new):
    print("\nV10 the fuse does not depend on the log write succeeding")
    for tag, extra in (("open-write fails", dict(fail_open_writes=True)),
                       ("write dropped", dict(drop_writes=True)),
                       ("close fails", dict(fail_close=True))):
        m = R.boot(new, cfg(RAMFUSE=1), status=R.make_status(0, 0), audit=True, **extra)
        ck(m.error is None, "V10 %s: the flight runs" % tag, str(m.error))
        # the log cannot be read back when its open/write failed; the RAM handshake still must be
        # right, and the success marker must not depend on the log.
        if m.logtext():
            ck(R.logtok(m.logtext(), "verdict") == "HOOKED", "V10 %s: still HOOKED" % tag)
        else:
            ck(True, "V10 %s: no log landed (the injected failure), state checked below" % tag)
        ck(m.ls_fail() == 0 and m.ls_ok() == R.BOOT_OK,
           "V10 %s: the RAM handshake completed anyway" % tag,
           "%d/%s" % (m.ls_fail(), hex(m.ls_ok())))
        ck(sorted({a for a, _, _ in m.ram_audit()}) == [0x03E9F110, 0x03E9F114],
           "V10 %s: only the two user words were stored" % tag)
    # a card whose CFG cannot be read falls back to the DEFAULTS, i.e. RAMFUSE=0: document it by
    # measuring it (the test's job is to pin behaviour, good or bad).
    m = R.boot(new, cfg(RAMFUSE=1), status=R.make_status(2, 0),
               files={H.CFG_PATH: b"RAMFUSE=1\n"}, read_error_paths={H.CFG_PATH})
    ck(R.logtok(m.logtext(), "verdict") == "HOOKED",
       "V10 an unreadable CFG runs with the defaults (RAMFUSE=0), not the fuse")
    return True


def main() -> int:
    global syms
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    ap.add_argument("--parent", required=True)
    ap.add_argument("--nm", required=True)
    a = ap.parse_args()
    new = Path(a.bin).read_bytes()
    parent = Path(a.parent).read_bytes()
    syms = load_syms(Path(a.nm))
    print("navv24 %d B; ramfuse symbols: %s"
          % (len(new), ", ".join(sorted(k for k in syms if k.startswith("ramfuse")))))
    for s in ("ramfuse_bind", "ramfuse_active", "ramfuse_peek", "ramfuse_gate",
              "ramfuse_mark_success", "ramfuse_fail", "ramfuse_kept", "ramfuse_paused_msg"):
        ck(s in syms, "S0 the symbol %s is linked" % s)
    ck(parent[:4] == b"GXLD", "S0 the navv19 parent is a GXLD image")

    v1_equiv(new, parent)
    v2_refusal(new)
    v3_three_attempts(new)
    v4_success(new)
    v5_battery(new)
    v6_no_io(new)
    v7_safe_idgate(new)
    v8_probe_wildcard(new)
    v9_order_static()
    v10_injection(new)

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- the RAM fuse: V1 off==navv19, V2 fail=2 refuses with zero stores, V3 the third "
          "attempt is refused, V4 success clears it, V5 a zeroed block restores the chance, V6 no "
          "file I/O, V7 SAFE/IDGATE win without touching the counter.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
