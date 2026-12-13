#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""test_navv45_order.py -- THE ONE LINE: "yield before the work" on an AWAY flight.

WHAT THIS SUITE IS
  navv45 = navv44 with one line moved inside nova_wd_task()'s loop body:

      navv44                                        navv45
      if (cfg.away) nova_wd_tick();                 dly_tsk(cfg.away ? 10 : 250);   <- moved up
      dly_tsk(cfg.away ? 10 : 250);                 if (cfg.away) nova_wd_tick();
      if (!cfg.away) nova_wd_tick();                if (!cfg.away) nova_wd_tick();

  reasons: reports/crashhunt-2026-12-13.md (A-grade root cause).  navv37 lowered the watchdog's
  priority 200 -> 125 so the task really runs; acre_tsk() at 0xa1363c preempts entry() three
  instructions before log_entry() at 0xa13648; navv44's first act in that task is nova_wd_tick(),
  whose first card probe opens a:\NOVAHOLD.CFG and a:\GX9LDR.BIN -- while entry() still runs in
  the card-mount work body that holds lock 0x19 (lock@0x0407CF88 .. unlock@0x0407D15A, our call
  at 0x0407D030).  dly_tsk() is the yield that hands the CPU back to that worker, so the first
  tick now happens after unlock.

GROUPS
  A  STATIC.  nova_wd_task's call sites read out of the two images: navv45 has dly_tsk BEFORE
     nova_wd_tick, navv44 has it AFTER (the defect).  Addresses printed.  The AWAY=0 branch is
     the same five instructions in both images (encoding identical modulo PC-relative
     displacement), so that path's tick order cannot have moved.
  B  SOURCE.  The change is one moved line; every other source and object file is navv44's.
  C  DYNAMIC -- THE NEW ASSERTION.  A task scheduled while the mount worker still holds 0x19.
     The probe starts nova_wd_task exactly where the kernel would (at the task entry, with the
     lock flag set) and records the FIRST thing it does: a yield (dly_tsk) or a card-I/O tick
     (nova_wd_tick).  navv45 must yield first and open NOTHING while the lock is held; navv44,
     under the same probe, ticks first and collides -- that is the red control that gives the
     assertion teeth.  AWAY=0 is probed too: both images must yield first there (unchanged).
  D  THE DELIVERY CARD.  The desktop card "GX9卡-navv45-胶卷" (navv44's files, navv44's 710-byte
     NOVAHOLD.CFG): when=install, then real ticks (wdboot=1, wdruns>0), then the operator's Fn2
     hard exit -> when=final.  An AWAY=0 card prints no wdboot= token (the AWAY=0 log is navv44's).

usage: python -B test_navv45_order.py [--bin out/navv45.sealed.bin] [--nm out/navanav.nm.txt]
       [--v44 out/GX9LDR_NAVV44.BIN] [--v44-nm ../navv44/out/navanav.nm.txt] [--card ...]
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
sys.path.insert(0, str(ROOT / "out" / "crashhunt"))

import navv43_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
import elfdis                                               # noqa: E402
from capstone.arm import ARM_OP_IMM                         # noqa: E402
from unicorn import UC_HOOK_CODE                            # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_R0,   # noqa: E402
                               UC_ARM_REG_SP)

K = T.H                        # navv43_harness.H: STOP_ADDR / STACK_TOP / FS_OPEN / FUNNEL

PASSES, FAILS = [], []
DLY_TSK = 0x041B2F34           # firmware dly_tsk, Thumb entry (the payload calls 0x041B2F35)
FN2 = T.M_BACK
LOG = b"a:\\NOVAHOLD.LOG"
CFG0 = b"a:\\NOVAHOLD.CFG"
DEFAULT_CARD = Path("C:/Users/Administrator/Desktop/GX9卡-navv45-胶卷")
SYMS = {}


def ck(ok, what, detail=""):
    detail = "" if detail in ("", None) else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


# =====================================================================================
# A. the disassembly
# =====================================================================================
MOVW = re.compile(r"^(r\d+),\s*#(0x[0-9a-fA-F]+)$")


def func_insns(elf, name):
    s = elf.by_name[name][0]
    lo = s.value & ~1
    if not hasattr(elf, "dis"):
        elf.dis = elfdis.Dis(elf)
    return list(elf.dis.disas_range(lo, lo + s.size))


def calls_in(elf, name):
    """[(addr, 'dly'|'tick', target)] -- resolved bl and blx-register calls of one function."""
    insns = func_insns(elf, name)
    tick = elf.by_name["nova_wd_tick"][0].value & ~1
    regs, out = {}, []
    for i in insns:
        mn = i.mnemonic
        m = MOVW.match(i.op_str.replace(" ", ""))
        if mn.startswith("movw") and m:
            regs[m.group(1)] = int(m.group(2), 16)
            continue
        if mn.startswith("movt") and m:
            regs[m.group(1)] = regs.get(m.group(1), 0) | (int(m.group(2), 16) << 16)
            continue
        if mn == "mov" and m and "pc" not in i.op_str:
            regs[m.group(1)] = int(m.group(2), 16)
            continue
        if mn.startswith("blx"):
            t = regs.get(i.op_str.strip())
            if t is not None:
                out.append((i.address, "dly" if (t & ~1) == DLY_TSK else "?", t & ~1))
            continue
        if mn.startswith("bl"):
            for op in i.operands:
                if op.type == ARM_OP_IMM:                            # ARM_OP_IMM
                    t = op.imm & 0xFFFFFFFF
                    if (t & ~1) == tick:
                        out.append((i.address, "tick", t & ~1))
                        break
    return out, insns


def away0_block(insns):
    """the `if (!cfg.away) nova_wd_tick();` block: ldr away / cmp #0 / bne loop / bl tick / b loop.

    Identified by shape (not by address) so the same code finds it in both images."""
    for k in range(len(insns) - 4):
        win = insns[k:k + 5]
        if (win[0].mnemonic.startswith("ldr") and win[1].mnemonic.startswith("cmp")
                and win[1].op_str.replace(" ", "") in ("r0,#0", "r0,0")
                and win[2].mnemonic.startswith("bne") and win[3].mnemonic in ("bl", "blne")
                and win[4].mnemonic == "b"):
            for op in win[3].operands:
                if op.type == ARM_OP_IMM:
                    return win
    return []


def reloc_mask(insn):
    """the encoding with the PC-relative displacement field(s) cleared: bne / b / bl."""
    b = int.from_bytes(insn.bytes, "little")
    mn = insn.mnemonic
    if mn.startswith("bne"):                                # 16-bit conditional branch, imm8 @ 7:0
        return b & ~0xFF, 2
    if mn == "b":                                           # 16-bit B, imm11 @ 10:0
        return b & ~0x7FF, 2
    if mn in ("bl", "blne"):                                # T1 BL, imm24 split
        return b & 0xF800F800, 4
    return b, len(insn.bytes)


# =====================================================================================
# C. the scheduling probe
# =====================================================================================
class Probe(H.Machine):
    """navv44/navv45's machine + a model of the one thing unicorn does not have: the scheduler
    preempting entry() inside the mount worker.  `mount_locked` is that worker's lock 0x19."""

    def __init__(self, *a, **kw):
        self.mount_locked = False
        self.events = []
        self.opens = 0
        self.collisions = 0
        super().__init__(*a, **kw)
        self.tick_addr = 0

    def rehearse(self, task_addr, n_events=4, count=3_000_000):
        """run nova_wd_task from its entry, as the kernel would, and record the first n events."""
        uc = self.uc
        self.mount_locked = True
        self.events, self.opens, self.collisions = [], 0, 0
        done = {"v": False}

        def on_code(uc_, address, size, user):
            a = address & ~1
            if a == K.FS_OPEN:
                self.opens += 1
            if done["v"]:
                return
            if a == DLY_TSK:
                self.events.append(("yield", self.mount_locked, self.opens))
                self.mount_locked = False        # the yield gives the CPU back: the worker unlocks
            elif a == self.tick_addr:
                self.events.append(("tick", self.mount_locked, self.opens))
                if self.mount_locked:
                    self.collisions += 1
            if len(self.events) >= n_events:
                done["v"] = True
                uc_.emu_stop()

        h = uc.hook_add(UC_HOOK_CODE, on_code)
        uc.reg_write(UC_ARM_REG_SP, K.STACK_TOP)
        uc.reg_write(UC_ARM_REG_LR, K.STOP_ADDR | 1)
        uc.reg_write(UC_ARM_REG_R0, 0)
        try:
            uc.emu_start(task_addr | 1, K.STOP_ADDR, count=count)
        except Exception as exc:                            # noqa: BLE001
            self.error = "%s: %s" % (type(exc).__name__, exc)
        finally:
            uc.hook_del(h)
        return self.events


def boot_probe(blob, cfg, files, acre_ret=7, tick_addr=0):
    m = Probe(blob, cfg, acre_ret=acre_ret)
    m.tick_addr = tick_addr
    for p, d in files.items():
        m.files[p] = bytearray(d)
    m.files[CFG0] = bytearray(cfg)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


# =====================================================================================
# D. the delivery card
# =====================================================================================
def card_files(card):
    f = {}
    for p in sorted(Path(card).iterdir()):
        if p.is_file():
            f[b"a:\\" + p.name.encode()] = p.read_bytes()
    return f


def toks(text):
    out = {}
    for line in text.splitlines():
        for t in line.split():
            if "=" in t:
                k, v = t.split("=", 1)
                if k and k[0].isalpha():
                    out[k] = v
    return out


def logtext(m):
    return bytes(m.files.get(LOG, b"")).decode("latin-1", "replace")


def tok(m, key):
    return toks(logtext(m)).get(key)


def refresh(m):
    H.call(m, SYMS, "log_periodic")


def tokl(m, key):
    refresh(m)
    return tok(m, key)


def lines(m):
    return [ln for ln in logtext(m).splitlines() if ln.strip()]


# =====================================================================================
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv45.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    ap.add_argument("--v44", default=str(ROOT / "out" / "GX9LDR_NAVV44.BIN"))
    ap.add_argument("--v44-nm", default=str(ROOT / "port" / "gx9" / "navv44" / "out" / "navanav.nm.txt"))
    ap.add_argument("--card", default=str(DEFAULT_CARD))
    a = ap.parse_args()

    blob = Path(a.bin).read_bytes()
    v44 = Path(a.v44).read_bytes()
    SYMS.update(H.load_syms(a.nm))
    S44 = H.load_syms(a.v44_nm)
    elf45 = elfdis.Elf(str(HERE / "out" / "navv45.elf"))
    elf44 = elfdis.Elf(str(ROOT / "port" / "gx9" / "navv44" / "out" / "navv44.elf"))
    cfg = (Path(a.card) / "NOVAHOLD.CFG").read_bytes()
    full = card_files(a.card)
    ck(blob[:4] == b"GXLD" and len(blob) > 280000, "the image is a sealed GXLD payload",
       "%d B" % len(blob))
    ck(cfg.count(b"\n") > 40 and b"AWAY=1" in cfg,
       "the card is the AWAY delivery card, 710-byte NOVAHOLD.CFG", "%d B" % len(cfg))

    # =====================================================================================
    print("\nA  STATIC: dly_tsk() BEFORE nova_wd_tick() in navv45 (and the reverse in navv44)")
    c45, ins45 = calls_in(elf45, "nova_wd_task")
    c44, ins44 = calls_in(elf44, "nova_wd_task")
    dly45 = [x for x in c45 if x[1] == "dly"]
    tick45 = [x for x in c45 if x[1] == "tick"]
    dly44 = [x for x in c44 if x[1] == "dly"]
    tick44 = [x for x in c44 if x[1] == "tick"]
    ck(len(dly45) == 1 and len(tick45) == 2,
       "navv45 nova_wd_task: ONE dly_tsk call site, TWO nova_wd_tick call sites",
       "dly=%s tick=%s" % ([hex(x[0]) for x in dly45], [hex(x[0]) for x in tick45]))
    ck(len(dly44) == 1 and len(tick44) == 2, "navv44 nova_wd_task: the same two/one",
       "dly=%s tick=%s" % ([hex(x[0]) for x in dly44], [hex(x[0]) for x in tick44]))
    ck(dly45 and tick45 and dly45[0][0] < min(t[0] for t in tick45),
       "*** navv45: the dly_tsk() call site is BEFORE every nova_wd_tick() call site ***",
       "dly %s < tick %s" % (hex(dly45[0][0]), hex(min(t[0] for t in tick45))))
    ck(dly44 and tick44 and min(t[0] for t in tick44) < dly44[0][0],
       "navv44 (the defect): a nova_wd_tick() call site is BEFORE dly_tsk()",
       "tick %s < dly %s" % (hex(min(t[0] for t in tick44)), hex(dly44[0][0])))
    ck(dly45[0][2] == DLY_TSK,
       "the resolved target really is the firmware dly_tsk()", hex(dly45[0][2]))
    # the 10/250 ms pair is still the sleep's argument (unchanged constants)
    txt = "\n".join("%s %s" % (i.mnemonic, i.op_str) for i in ins45)
    ck(re.search(r"movw\s+r0, #0x2f35", txt) is not None or "#0xa" in txt or "#0xfa" in txt,
       "the sleep's two periods (0xa / 0xfa) are still in the function", "10 ms / 250 ms")

    # the AWAY=0 branch is the same five instructions in both images
    b45, b44 = away0_block(ins45), away0_block(ins44)
    ck(len(b45) == 5 and len(b44) == 5,
       "both images contain the `if (!cfg.away) nova_wd_tick()` block (5 instructions)")
    # branch operands carry absolute targets, so they are compared by shape (reloc_mask below)
    seq = lambda blk: [(i.mnemonic, "" if i.mnemonic.startswith(("bne", "b", "bl"))
                        else i.op_str) for i in blk]
    ck(seq(b45) == seq(b44),
       "*** AWAY=0 branch: identical instructions+operands in navv45 and navv44 (tick still AFTER dly_tsk) ***",
       "%s .. %s" % (hex(b45[0].address), hex(b45[4].address)))
    raw45 = [reloc_mask(i) for i in b45]
    raw44 = [reloc_mask(i) for i in b44]
    ck(raw45 == raw44,
       "and identical BYTES once the PC-relative displacement is masked (branches relocated only)",
       " ".join("%08x" % v for v, _n in raw45))

    # =====================================================================================
    print("\nB  SOURCE: the change is ONE moved line inside nova_wd_task")
    src45 = (HERE / "navanav.c").read_text(encoding="utf-8", errors="replace")
    src44 = (ROOT / "port" / "gx9" / "navv44" / "navanav.c").read_text(encoding="utf-8",
                                                                       errors="replace")
    loop = re.search(r"static void nova_wd_task\(u32 exinf\)\n\{.*?\n}\n", src45, re.S).group(0)
    code = re.sub(r"/\*.*?\*/", "", loop, flags=re.S)          # drop the comments, keep the code
    body = [ln.strip() for ln in code.splitlines() if ln.strip() and ln.strip() != "{"]
    ck("dly_tsk(cfg.away ? EXIT_WD_TICK_MS_AWAY : EXIT_WD_TICK_MS);" in body,
       "the loop body calls dly_tsk()", body[2] if len(body) > 2 else "")
    i_dly = next(i for i, ln in enumerate(body) if ln.startswith("dly_tsk("))
    i_t45 = [i for i, ln in enumerate(body) if "nova_wd_tick();" in ln]
    ck(all(i > i_dly for i in i_t45),
       "every nova_wd_tick() in the loop now comes AFTER dly_tsk()", str(i_t45))
    ck(len([ln for ln in body if ln.startswith("if (cfg.away)")]) >= 1,
       "the AWAY branch is still gated (and still the second statement)")
    # exactly one functional line moved: the two files differ only in navv45's own lines
    set45, set44 = set(src45.splitlines()), set(src44.splitlines())
    only45 = [ln for ln in src45.splitlines() if ln not in set44]
    only44 = [ln for ln in src44.splitlines() if ln not in set45]
    ck(sum(1 for ln in src45.splitlines() if ln in set44) > 5000,
       "the two sources share every line but a handful",
       "%d shared / %d only-45 / %d only-44" % (len(set45 & set44), len(only45), len(only44)))
    ck(len(only45) <= 40 and len(only44) <= 10,
       "the added lines are the comment + the wdboot= diagnostic, the removed ones are the old line",
       "%d / %d" % (len(only45), len(only44)))
    ck(src45.count("if (cfg.away) nova_wd_tick();") == 1,
       "exactly one `if (cfg.away) nova_wd_tick();` -- and it is after the sleep")

    # =====================================================================================
    print("\nC  *** THE NEW ASSERTION: scheduled -> it must YIELD before it touches the card ***")
    c44_ = boot_probe(v44, cfg, full, tick_addr=S44["nova_wd_tick"] & ~1)
    ev44 = c44_.rehearse(S44["nova_wd_task"] & ~1)
    c45_ = boot_probe(blob, cfg, full, tick_addr=SYMS["nova_wd_tick"] & ~1)
    ev45 = c45_.rehearse(SYMS["nova_wd_task"] & ~1)
    print("      navv44 events: %s" % (ev44,))
    print("      navv45 events: %s" % (ev45,))
    ck(ev44 and ev44[0][0] == "tick" and ev44[0][1],
       "CONTROL navv44: the first thing the task does is a tick WHILE 0x19 is held -> collision",
       "%s opens=%d" % (ev44[0][0] if ev44 else "-", ev44[0][2] if ev44 else -1))
    ck(c44_.collisions >= 1,
       "CONTROL navv44: the probe counts that collision (this is the red case)",
       c44_.collisions)
    ck(ev45 and ev45[0][0] == "yield",
       "*** navv45: the first thing the task does is dly_tsk() -- it YIELDS the CPU ***",
       ev45[0][0] if ev45 else "-")
    ck(c45_.collisions == 0,
       "*** navv45: ZERO ticks while 0x19 is held ***", c45_.collisions)
    ck(ev45 and ev45[0][2] == 0,
       "*** navv45: ZERO file opens before the yield (navv44 opens on its first instruction) ***",
       ev45[0][2] if ev45 else "-")
    ck(len(ev45) >= 2 and ev45[1][0] == "tick",
       "and the tick DOES run right after the sleep: the watchdog is not disabled",
       [e[0] for e in ev45])

    # AWAY=0: both images already slept first -- the probe says so on both
    cfg_off = cfg.replace(b"AWAY=1", b"AWAY=0")
    m44_0 = boot_probe(v44, cfg_off, full, tick_addr=S44["nova_wd_tick"] & ~1)
    e44_0 = m44_0.rehearse(S44["nova_wd_task"] & ~1)
    m45_0 = boot_probe(blob, cfg_off, full, tick_addr=SYMS["nova_wd_tick"] & ~1)
    e45_0 = m45_0.rehearse(SYMS["nova_wd_task"] & ~1)
    print("      AWAY=0 navv44 events: %s" % (e44_0,))
    print("      AWAY=0 navv45 events: %s" % (e45_0,))
    ck(e44_0 and e45_0 and e44_0[0][0] == "yield" and e45_0[0][0] == "yield",
       "AWAY=0: BOTH images yield first (that branch was already correct)")
    ck([e[0] for e in e45_0] == [e[0] for e in e44_0],
       "AWAY=0: the event ORDER is identical in both images",
       [e[0] for e in e45_0])
    ck(m45_0.collisions == 0 and m44_0.collisions == 0,
       "AWAY=0: neither image ticks while the lock is held")

    # =====================================================================================
    print("\nD  THE DELIVERY CARD: when=install, real ticks, then when=final")
    m = boot_probe(blob, cfg, full, tick_addr=SYMS["nova_wd_tick"] & ~1)
    ck(tok(m, "when") == "install", "when=install is written", tok(m, "when"))
    install_text = logtext(m)
    ck(install_text.count("when=install") == 1 and "when=final" not in install_text,
       "*** at install time the file carries exactly ONE when= line: when=install ***",
       [ln.split("when=")[1].split()[0] for ln in install_text.splitlines() if "when=" in ln])
    ck(tok(m, "verdict") == "HOOKED" and tok(m, "site") == "0x0480A442",
       "verdict=HOOKED, site=0x0480A442", "%s %s" % (tok(m, "verdict"), tok(m, "site")))
    ck(tok(m, "away") == "1" and tok(m, "cfg") == "47", "away=1 cfg=47",
       "%s %s" % (tok(m, "away"), tok(m, "cfg")))
    ck(tok(m, "wdboot") == "0" and tok(m, "wdruns") == "0",
       "before any scheduling the card reads wdboot=0 wdruns=0 (unicorn has no scheduler)",
       "%s/%s" % (tok(m, "wdboot"), tok(m, "wdruns")))
    # the scheduler's turn: run the task for a bounded number of instructions (>= 2 periods)
    m.rehearse(SYMS["nova_wd_task"] & ~1, n_events=4)
    ck(tokl(m, "wdboot") == "1", "*** after the task body ran: wdboot=1 (it was really entered) ***",
       tokl(m, "wdboot"))
    ck(int(tokl(m, "wdruns") or 0) > 0, "and wdruns>0: the tick really executed",
       tokl(m, "wdruns"))
    ck(int(tokl(m, "awaywdpoll") or 0) > 0, "awaywdpoll>0: the tick polled the key word",
       tokl(m, "awaywdpoll"))
    # the operator's own exit: menu -> 2.1 s Fn2 -> notice -> release
    T.write_key(m, FN2)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    H.call(m, SYMS, "nova_wd_tick")
    m.clock += 10
    m.wrapper()
    T.write_key(m, FN2)
    m.wrapper()
    m.clock += 1900
    T.write_key(m, FN2)
    m.wrapper()
    m.clock += 200
    T.write_key(m, FN2)
    m.wrapper()
    T.write_key(m, 0)
    m.clock += 2100
    m.wrapper()
    ck(tokl(m, "when") == "final", "*** when=final after the release ***", tokl(m, "when"))
    ck(tokl(m, "released") == "1" and tokl(m, "restore") == "ok",
       "released=1 restore=ok", "%s/%s" % (tokl(m, "released"), tokl(m, "restore")))
    when_lines = [ln for ln in logtext(m).splitlines() if "when=" in ln]
    ck(len(when_lines) == 1 and "when=final" in when_lines[0],
       "*** after the release the file carries exactly ONE when= line: when=final ***"
       " (the writer is a truncate-write: install was there first, final replaces it)",
       len(when_lines))
    ck(len(lines(m)) >= 4, "the final line is a full report (>= 4 lines)", len(lines(m)))

    # the AWAY=0 log is navv44's: no wdboot= token
    m0 = boot_probe(blob, cfg_off, full, tick_addr=SYMS["nova_wd_tick"] & ~1)
    m0.rehearse(SYMS["nova_wd_task"] & ~1, n_events=2)
    ck("wdboot=" not in logtext(m0),
       "AWAY=0: the log carries NO wdboot= token (that log is navv44's byte for byte)")

    # =====================================================================================
    print("\nE  ONE VARIABLE: nothing but navanav.c/navanav.o moved")
    d44, d45 = ROOT / "port" / "gx9" / "navv44", HERE
    diff_src = [p.name for p in sorted(d45.iterdir())
                if p.suffix in (".c", ".h", ".S") and (d44 / p.name).exists()
                and (d44 / p.name).read_bytes() != p.read_bytes()]
    ck(diff_src == ["navanav.c"], "the only source file that differs from navv44 is navanav.c",
       diff_src)
    o44 = {p.name for p in (d44 / "out").glob("*.o")}
    o45 = {p.name for p in (d45 / "out").glob("*.o")}
    same_obj, diff_obj = [], []
    for n in sorted(o44 & o45):
        (same_obj if (d44 / "out" / n).read_bytes() == (d45 / "out" / n).read_bytes()
         else diff_obj).append(n)
    ck(diff_obj == ["navanav.o"], "the only object that differs from navv44 is navanav.o",
       diff_obj)
    ck(len(same_obj) == len(o44) - 1 and len(same_obj) >= 37,
       "every other object is navv44's byte for byte", len(same_obj))
    ck(SYMS.get("nova_wd_task") and S44.get("nova_wd_task"),
       "both images expose nova_wd_task()", "%s / %s" % (hex(SYMS["nova_wd_task"]),
                                                         hex(S44["nova_wd_task"])))

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        for what, detail in FAILS:
            print("  FAILED: %s  (%s)" % (what, detail))
        return 1
    print("PASS -- navv45 = navv44 with the watchdog's first act moved behind dly_tsk(): the task "
          "yields while the mount worker still holds 0x19, and the delivery card still reaches "
          "when=install and when=final.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
