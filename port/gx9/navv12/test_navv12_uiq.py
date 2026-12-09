#!/usr/bin/env python3
"""test_navv12_uiq.py -- the navv12 UI-task queue, run against the REAL compiled payload.

The suite is behavioural, not a model: it boots out/navv12.bin on navv12_harness.UiMachine (the
navv11 machine + stubbed msg_recv/msg_send + a simulated UI task), and every assertion is about
what the payload's own code did.

  A  the relay and the BL are in the image, byte for byte (0xF534F3EA / df f8 04 c0 60 47 00 bf)
  B  UIHOOK=0: not one byte of the site is touched, no wake is sent, no new log field appears
  C  UIHOOK=1: the site is patched and read back, the relay is exact, ONE wake tick is posted and
     its 20-byte block equals what the firmware itself synthesises at 0x03F6D638
  D  refusals: a foreign site, a refused display hook and HOOK=0 install nothing and send nothing
  E  the queue: 8 fixed slots, FIFO, tickets, full=-2, unknown=-3, timeout=-1, release cancels,
     the head store happens under IRQ_LOCK, and an interrupt injected at the lock is not lost
  F  nv_ui_recv: jobs before AND after the firmware recv, same arguments, same return value,
     same buffer, no slicing (a -1 wait is one firmware call)
  G  UITEST: the no-op job really runs on the UI task's stack (uiself=1); the negative control
     (ui_run_jobs from the payload context) says uiself=0
  H  UIQ=1: page 0 and page 9 commits run in the UI task, exactly one recipe each, the field moves,
     G_BLOCK is restored, the ring's FILE is written only AFTER the wait
  I  release: the four exit paths restore the site through the SMP gate and read it back; a foreign
     site is never overwritten; the relay is deliberately left in place

usage: python port/gx9/navv12/test_navv12_uiq.py --bin out/navv12.bin --readelf out/navanav.readelf.txt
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

import navv12_harness as NH                        # noqa: E402
import test_novanav_keys as T                      # noqa: E402
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,  # noqa: E402
                               UC_ARM_REG_LR,
                               UC_ARM_REG_R3, UC_ARM_REG_SP)

H = NH.H
ck = T.ck

SITE = 0x03F6D5B4
SITE_ORIG = b"\xad\xf2\x2f\xfc"
RELAY = 0x04758020
RELAY_BYTES = bytes.fromhex("dff804c0604700bf")
IRQ_LOCK = 0x04326468
IRQ_RESTORE = 0x041B1C30
DISPATCH = 0x04270042
P0_LOG = b"a:\\NAVW10.LOG"
P9_LOG = b"a:\\NAVW11.LOG"
RETBUF = NH.UI_BUF + 0x20

FRAME_MAP = (0x09A00000, 0x00800000)
BLOCK = 0x05EE5DE4
BLOCK_SZ = 0x400


def load_syms(path: Path):
    out = {}
    row = re.compile(r"^\s*\d+:\s+([0-9a-f]{8,})\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s*$")
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = row.match(line)
        if not m:
            continue
        value, size, typ, bind, vis, ndx, name = m.groups()
        if name and (name not in out or int(size) > out[name][1]):
            out[name] = (int(value, 16), int(size))
    return out


def fields_of(text: str):
    out = {}
    for line in text.splitlines():
        for tok in line.split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                if k and (k[0].isalpha() or k[0] == "_"):
                    out.setdefault(k, []).append(v)
    return out


def one(f, key, idx=0):
    v = f.get(key)
    return v[idx] if v else None


def signed(v):
    return struct.unpack("<i", struct.pack("<I", v & 0xFFFFFFFF))[0]


def decode_bl(at, word):
    h1 = word & 0xFFFF
    h2 = (word >> 16) & 0xFFFF
    if (h1 & 0xF800) != 0xF000 or (h2 & 0xD000) != 0xD000:
        return None
    s = (h1 >> 10) & 1
    i1 = (~((h2 >> 13) & 1) & 1) ^ s
    i2 = (~((h2 >> 11) & 1) & 1) ^ s
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    if s:
        imm |= 0xFE000000
    return at + 4 + imm


class Suite:
    def __init__(self, payload, S):
        self.payload = payload
        self.S = S

    # ---- machines ---------------------------------------------------------------------------
    def boot(self, pump=False, ui_site=None, **kw):
        base = dict(FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=0, SEL=0, REAL=1)
        base.update(kw)
        cfg = T.keyed_cfg(**base)
        m = NH.UiMachine(self.payload, cfg, syms=self.S, ui_site=ui_site)
        T.write_key(m, 0)
        m.pump_enabled = pump
        m.entry()
        if m.error:
            raise SystemExit("entry faulted: %s" % m.error)
        return m

    def call(self, m, name, args=(), sp=None):
        a = self.S[name]
        return m.call_raw(a, [int(x) & 0xFFFFFFFF for x in args], sp=sp)

    def press(self, m, word):
        m.uc.mem_write(T.KEYBLK, struct.pack("<I", word))
        m.wrapper()
        m.uc.mem_write(T.KEYBLK, struct.pack("<I", 0))
        m.wrapper()

    def press_seq(self, m, words):
        for w in words:
            self.press(m, w)

    def log(self, m):
        return m.logtext()

    def f(self, m):
        return fields_of(self.log(m))

    def u(self, m, name):
        return self.u32(m, self.S[name])

    def u32(self, m, addr):
        return struct.unpack("<I", m.rd(addr, 4))[0]

    def ret_of(self, m):
        return signed(m.call_raw(self.S["ui_wait"], []))

    def get(self, m, name):
        """call a payload u32 getter (ui_wakes()/ui_jobs_run()/...): R0 is the value"""
        return self.call(m, name) & 0xFFFFFFFF

    # ---- static binary facts ----------------------------------------------------------------
    def test_static(self):
        raw = self.payload
        print("A the relay/BL facts are IN the image (not typed only in this file)")
        ck(RELAY_BYTES in raw, "the 8 relay instruction bytes are in the image", RELAY_BYTES.hex())
        ck(struct.pack("<I", SITE).hex() in raw.hex(),
           "the recv site 0x03F6D5B4 is a literal in the image")
        for s in (b"uihook=", b"uirecv=", b"uijobs=", b"uitest=", b"uiself=", b"uiq=",
                  b"uiwk=", b"uiwo="):
            ck(s in raw, "the log field %r is built into the image" % s.decode())
        # no 4-byte literal in the whole image points into the relay's 12 bytes
        hits = [i for i in range(0, len(raw) - 4, 4)
                if struct.unpack_from("<I", raw, i)[0] in (RELAY, RELAY + 4, RELAY + 8)]
        ck(not hits, "no existing literal points at the relay slot", str(hits[:4]))

    # ---- B: the off switch ------------------------------------------------------------------
    def test_off(self):
        print("B UIHOOK=0 UIQ=0 UITEST=0: navv11's flight, nothing read, nothing woken")
        m = self.boot()
        f = self.f(m)
        ck(m.rd(SITE, 4) == SITE_ORIG, "the recv site is byte-identical to the firmware", m.rd(SITE, 4).hex())
        ck(m.rd(RELAY, 12) == b"\xff" * 12, "the relay slot is still all FF")
        ck(not m.uim_wakes, "not one wake tick was posted")
        ck("uihook=" not in self.log(m), "no UI log field was added")
        ck(one(f, "uiq") is None, "uiq= is absent")
        ck(self.u(m, "ui_active") == 0, "ui_active is 0")
        ck(self.call(m, "ui_hook_active") == 0, "ui_hook_active() says 0")
        ck(signed(self.call(m, "ui_call", [self.S["ui_noop_job"] | 1])) == -1,
           "ui_call() refuses when the hook is not installed (-1)")
        ck(self.get(m, "ui_wakes") == 0, "ui_wakes()==0")
        ck(self.get(m, "ui_recv_calls") == 0, "ui_recv_calls()==0")
        ck(one(f, "verdict") == "HOOKED", "the display hook still armed normally", str(one(f, "verdict")))
        ck(m.rd(RELAY, 4) == b"\xff" * 4, "the relay was not even written")

    # ---- C: install -------------------------------------------------------------------------
    def test_install(self):
        print("C UIHOOK=1: hard-verified site, exact relay, one wake tick = the firmware's idle tick")
        m = self.boot(UIHOOK=1)
        f = self.f(m)
        w = self.u32(m, SITE)
        ck(w == 0xF534F3EA, "the site holds 0xF534F3EA (ea f3 34 f5)", hex(w))
        ck(m.rd(SITE, 4) == bytes.fromhex("eaf334f5"), "the 4 site bytes are ea f3 34 f5", m.rd(SITE, 4).hex())
        ck(decode_bl(SITE, w) == RELAY, "the BL decodes to the relay 0x04758020", hex(decode_bl(SITE, w) or 0))
        rel = m.rd(RELAY, 12)
        ck(rel[:8] == RELAY_BYTES, "the relay starts with df f8 04 c0 60 47 00 bf", rel[:8].hex())
        ck(rel[8:] == struct.pack("<I", self.S["nv_ui_recv"] | 1),
           "the relay's literal is nv_ui_recv|1", rel[8:].hex())
        ck(m.rd(RELAY + 12, 16) == b"\xff" * 16, "the 16 bytes after the relay are untouched FF")
        ck(one(f, "uihook") == "1", "the log says uihook=1", str(one(f, "uihook")))
        ck(one(f, "uiwk") == "1", "exactly one wake tick was posted at install", str(one(f, "uiwk")))
        ck(len(m.uim_wakes) == 1 and len(m.uim_blocks) == 1, "one msg_send call was observed",
           str(m.uim_wakes))
        ck(m.uim_wakes[0] == (0xC1, 0xC1, 0xE8, 0, 0xE8004, 0, 0, 10),
           "msg_send(0xC1,0xC1,0xE8,0,0xE8004,0,0,10)", str(m.uim_wakes[0]))
        blk = m.uim_blocks[0]
        ck(len(blk) == 20, "the wake block is 20 bytes", str(len(blk)))
        ck(struct.unpack("<5I", blk) == (0xC1, 0xE8, 0xE8004, 0, 0),
           "the wake block words are {0xC1,0xE8,0xE8004,0,0}", blk.hex())
        # the loop WRITES {0xC1,0xE8,literal,0,0}; its literal is at 0x03F6D70C (ldr r0,[pc,#0xc8])
        lit = self.u32(m, 0x03F6D70C)
        ck(struct.unpack("<5I", blk)[2] == lit, "the block's 3rd word is 0x03F6D638's own literal (0x03F6D70C)",
           "%08X vs %08X" % (struct.unpack("<5I", blk)[2], lit))
        ck(struct.unpack("<5I", blk)[3] == 0 and struct.unpack("<5I", blk)[4] == 0,
           "the block's last two words are 0 (the firmware's strd r0,r1)")
        # STRONGEST FORM: let the firmware's OWN idle-tick code write the 20 bytes, then compare.
        # 0x03F6D638 builds {0xC1,0xE8,0xE8004,0,0} into sp and branches to 0x03F6D5CA; we run it
        # with a scratch stack and read the 20 bytes back.
        SYN = NH.UI_BUF + 0x40
        m.uc.mem_write(SYN, b"\x00" * 32)
        m.uc.reg_write(UC_ARM_REG_SP, SYN)
        m.uc.reg_write(UC_ARM_REG_LR, H.STOP_ADDR | 1)
        m.uc.emu_start(0x03F6D638 | 1, 0x03F6D5CA, count=100)
        fw_syn = m.rd(SYN, 20)
        ck(fw_syn == blk, "the wake block is BYTE-FOR-BYTE what 0x03F6D638 synthesises", fw_syn.hex())
        ck(fw_syn != struct.pack("<5I", 0xC1, 0xE8, 0xE8003, 0, 0),
           "…and it is NOT the 0xE8003 the dispatch compare uses")
        ck(one(f, "uirecv") == "0" and one(f, "uijobs") == "0", "no recv/job happened yet")
        ck(one(f, "uitest") == "0" and one(f, "uiself") == "0", "UITEST was not requested")
        ck(one(f, "uiq") == "0", "UIQ is 0 (only the hook was requested)")
        ck(self.call(m, "ui_hook_active") == 1, "ui_hook_active() says 1")
        ck(self.call(m, "ui_install_rc") == 0, "ui_install_rc()==0")
        ck(self.u(m, "ui_active") == 1, "ui_active is 1")

    # ---- D: refusals ------------------------------------------------------------------------
    def test_refusals(self):
        print("D refusals install nothing, send nothing, and never refuse the flight")
        wrong = struct.pack("<I", 0x12345678)
        m = self.boot(UIHOOK=1, ui_site=(0x12345678, wrong))
        f = self.f(m)
        ck(m.rd(SITE, 4) == wrong, "a foreign site is left exactly as found", m.rd(SITE, 4).hex())
        ck(m.rd(RELAY, 12) == b"\xff" * 12, "the relay is not written when the site is foreign")
        ck(not m.uim_wakes, "no wake tick is posted on refusal")
        ck(one(f, "uihook") == "0x51", "the log says uihook=0x51 (site mismatch)", str(one(f, "uihook")))
        ck(one(f, "verdict") == "HOOKED", "the display hook still armed (not a REFUSE)", str(one(f, "verdict")))
        ck(one(f, "uiwk") == "0", "uiwk=0")
        ck(one(f, "uiq") == "0", "uiq=0")
        ck(self.u(m, "ui_active") == 0, "ui_active stays 0")
        ck(self.call(m, "ui_install_rc") == 0x51, "ui_install_rc()==0x51", hex(self.call(m, "ui_install_rc")))

        print("D2 a site mismatch with UIQ=1 falls back to navv11's direct commit")
        m = self.boot(UIHOOK=1, UIQ=1, PAGE=9, SEL=0, ui_site=(0x12345678, wrong))
        self.press_seq(m, [T.M_SET, T.M_DOWN, T.M_SET])
        f = self.f(m)
        ck(len(m.disp) == 1, "the direct commit still reached the dispatcher once", str(len(m.disp)))
        ck(m.disp and m.disp[0][:2] == (2, 0), "…with the page-0 recipe", str(m.disp))
        ck(m.field(0) == 0x0200, "…and the field moved (navv11's path)", hex(m.field(0)))
        ck(one(f, "uiq") == "0", "the log says uiq=0 (effective switch)")
        ck(one(f, "uihook") == "0x51", "uihook=0x51", str(one(f, "uihook")))
        ck(not m.uim_wakes, "no wake tick: the queue is never used")
        self.press_seq(m, [T.M_BACK])
        ck(m.rd(SITE, 4) == wrong, "release does not overwrite the foreign site", m.rd(SITE, 4).hex())

        print("D3 the display hook's own refusal (a foreign funnel word) keeps the UI hook off")
        cfg = T.keyed_cfg(FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=0, SEL=0, REAL=1, UIHOOK=1)
        m = NH.UiMachine(self.payload, cfg, syms=self.S, funnel_patch=0xE7F00000)
        T.write_key(m, 0)
        m.entry()
        f = self.f(m)
        ck(m.error is None, "entry did not fault", m.error or "")
        ck(one(f, "verdict") == "REFUSE", "the flight refused on the funnel word", str(one(f, "verdict")))
        ck(m.rd(SITE, 4) == SITE_ORIG, "the UI site is untouched")
        ck(m.rd(RELAY, 12) == b"\xff" * 12, "the relay is untouched")
        ck(not m.uim_wakes, "no wake tick on a refused flight")

        print("D4 HOOK=0 (probe-only) never installs the UI hook either")
        cfg = T.keyed_cfg(HOOK=0, FRAMES=400, HOLD=0, PROBE=1, SETTLE=0, PAGE=0, SEL=0,
                          REAL=1, UIHOOK=1)
        m = NH.UiMachine(self.payload, cfg, syms=self.S)
        T.write_key(m, 0)
        m.entry()
        f = self.f(m)
        ck(m.rd(SITE, 4) == SITE_ORIG, "the site is untouched in PROBEONLY")
        ck(m.rd(RELAY, 12) == b"\xff" * 12, "the relay is untouched in PROBEONLY")
        ck(not m.uim_wakes, "no wake tick in a probe-only flight")
        ck(one(f, "verdict") == "PROBEONLY", "the flight is PROBEONLY", str(one(f, "verdict")))
        ck(one(f, "uihook") == "0", "the log records uihook=0 (asked for, never installed)",
           str(one(f, "uihook")))

        print("D5 UITEST without UIHOOK: asked for, refused, nothing installed")
        m = self.boot(UIHOOK=0, UITEST=1)
        f = self.f(m)
        ck(one(f, "uihook") == "0", "uihook=0", str(one(f, "uihook")))
        ck(one(f, "uitest") == "2", "uitest=2 (could not run)", str(one(f, "uitest")))
        ck(one(f, "uiwk") == "0", "no wake tick")
        ck(m.rd(SITE, 4) == SITE_ORIG, "the site is untouched")

    # ---- E: queue ---------------------------------------------------------------------------
    def test_queue(self):
        print("E the queue: 8 fixed slots, FIFO, tickets, full/timeout, IRQ lock, interruption")
        m = self.boot(UIHOOK=1)
        fn = self.S["ui_noop_job"] | 1
        tickets = []
        for i in range(8):
            tickets.append(signed(self.call(m, "ui_call", [fn, i, 0, 0, 0])))
        ck(tickets == list(range(1, 9)), "8 ui_call()s return tickets 1..8", str(tickets))
        head, tail = m.uim_queue_state()
        ck(head == 8 and tail == 0, "head=8 tail=0 after 8 enqueues", "%d/%d" % (head, tail))
        r = signed(self.call(m, "ui_call", [fn, 99, 0, 0, 0]))
        ck(r == -2, "a full queue returns -2", str(r))
        head2, _ = m.uim_queue_state()
        ck(head2 == 8, "…and does not advance head", str(head2))
        ck(self.u(m, "ui_seq") == 8, "…and does not consume a ticket", str(self.u(m, "ui_seq")))
        self.call(m, "ui_run_jobs")
        ck(self.get(m, "ui_jobs_run") == 8, "8 jobs executed", str(self.get(m, "ui_jobs_run")))
        marks = [self.u32(m, self.S["ui_marks"] + 4 * i) for i in range(8)]
        ck(marks == list(range(8)), "the jobs ran in FIFO order (marks 0..7)", str(marks))
        head, tail = m.uim_queue_state()
        ck(head == tail == 8, "head==tail after the drain", "%d/%d" % (head, tail))
        # a consumed slot still answers its ticket
        m.uc.mem_write(RETBUF, struct.pack("<I", 0))
        r = signed(self.call(m, "ui_wait", [3, 10, RETBUF]))
        ck(r == 0, "ui_wait(ticket 3) returns done after the drain", str(r))
        ck(self.u32(m, RETBUF) == 0x5E1F, "…with the job's return value 0x5E1F", hex(self.u32(m, RETBUF)))
        r = signed(self.call(m, "ui_wait", [12345, 10, RETBUF]))
        ck(r == -3, "an unknown ticket returns -3", str(r))
        r = signed(self.call(m, "ui_wait", [0, 10, RETBUF]))
        ck(r == -3, "ticket 0 returns -3", str(r))

        print("E2 a producer wait times out and is counted")
        m2 = self.boot(UIHOOK=1)
        tk = signed(self.call(m2, "ui_call", [fn, 1, 0, 0, 0]))
        t0 = m2.clock
        r = signed(self.call(m2, "ui_wait", [tk, 25, RETBUF]))
        ck(r == -1, "ui_wait with no consumer returns -1", str(r))
        ck(m2.clock - t0 >= 25, "…after at least the requested 25 ms", str(m2.clock - t0))
        ck(self.get(m2, "ui_timeouts") == 1, "ui_timeouts()==1", str(self.get(m2, "ui_timeouts")))
        m2.uc.mem_write(self.S["ui_in_recv"], struct.pack("<I", 1))
        r = signed(self.call(m2, "ui_wait", [tk, 5, RETBUF]))
        ck(r == -2, "a wait from inside the UI task is refused (-2, deadlock guard)", str(r))
        m2.uc.mem_write(self.S["ui_in_recv"], struct.pack("<I", 0))
        self.call(m2, "ui_run_jobs")
        ck(self.get(m2, "ui_jobs_run") == 1, "the timed-out job still runs when the consumer comes")

        print("E3 ticket wrap and slot reuse")
        m3 = self.boot(UIHOOK=1)
        m3.uc.mem_write(self.S["ui_seq"], struct.pack("<I", 0x7FFFFFFE))
        t1 = signed(self.call(m3, "ui_call", [fn, 1, 0, 0, 0]))
        t2 = signed(self.call(m3, "ui_call", [fn, 2, 0, 0, 0]))
        ck(t1 == 0x7FFFFFFF, "the last ticket is 0x7FFFFFFF", hex(t1 & 0xFFFFFFFF))
        ck(t2 == 1, "the next ticket wraps to 1", str(t2))
        self.call(m3, "ui_run_jobs")
        marks = [self.u32(m3, self.S["ui_marks"] + 4 * i) for i in range(2)]
        ck(marks == [1, 2], "both wrapped tickets ran in order", str(marks))
        for i in range(20):
            tk = signed(self.call(m3, "ui_call", [fn, 100 + i, 0, 0, 0]))
            ck(tk > 0, "wrap session call %d enqueued" % i)
            self.call(m3, "ui_run_jobs")
        head, tail = m3.uim_queue_state()
        ck(head == tail, "20 enqueue/consume pairs leave head==tail", "%d/%d" % (head, tail))
        ck(self.get(m3, "ui_jobs_run") == 22, "22 jobs ran in the wrap session", str(self.get(m3, "ui_jobs_run")))

        print("E4 the head store happens under IRQ_LOCK, and an interrupt there is not lost")
        m4 = self.boot(UIHOOK=1)
        nest = [0]
        locks = [0]
        restores = [0]
        seen = []

        def lock_hook(uc, address, size, user):
            locks[0] += 1
            nest[0] += 1
            if locks[0] == 1:
                # a simulated higher-priority producer enqueues while the lock is held
                m4.uim_enqueue_mem(fn, 99, 0, 0, 0)

        def restore_hook(uc, address, size, user):
            restores[0] += 1
            nest[0] -= 1

        def head_hook(uc, access, address, size, value, user):
            seen.append((nest[0], value))

        m4.uc.hook_add(UC_HOOK_CODE, lock_hook, begin=IRQ_LOCK, end=IRQ_LOCK)
        m4.uc.hook_add(UC_HOOK_CODE, restore_hook, begin=IRQ_RESTORE, end=IRQ_RESTORE)
        m4.uc.hook_add(UC_HOOK_MEM_WRITE, head_hook, begin=self.S["ui_head"],
                       end=self.S["ui_head"] + 3)
        tk = signed(self.call(m4, "ui_call", [fn, 7, 0, 0, 0]))
        ck(tk == 2, "the producer's ticket is 2 (the interrupt took ticket 1)", str(tk))
        ck(locks[0] == 1 and restores[0] == 1, "irq_lock/irq_restore are paired around the enqueue",
           "%d/%d" % (locks[0], restores[0]))
        ck(nest[0] == 0, "the IRQ nesting is back to 0")
        # uc.mem_write() does not fire CPU write hooks, so the injected (Python) head store is not
        # in `seen`; the producer's own CPU store is, and it is the one under the lock.
        ck(seen == [(1, 2)], "the producer's head store was observed with IRQs locked", str(seen))
        ck(all(n > 0 for n, _ in seen), "EVERY CPU ui_head store happened with IRQs locked", str(seen))
        self.call(m4, "ui_run_jobs")
        marks = [self.u32(m4, self.S["ui_marks"] + 4 * i) for i in range(2)]
        ck(marks == [99, 7], "the interrupt's job runs before the producer's (FIFO)", str(marks))

        print("E5 release cancels queued jobs and refuses new ones")
        m5 = self.boot(UIHOOK=1)
        tk1 = signed(self.call(m5, "ui_call", [fn, 1, 0, 0, 0]))
        tk2 = signed(self.call(m5, "ui_call", [fn, 2, 0, 0, 0]))
        ck(tk1 == 1 and tk2 == 2, "two jobs queued", "%d/%d" % (tk1, tk2))
        self.call(m5, "ui_release")
        ck(self.u(m5, "ui_active") == 0, "release disarms the hook")
        ck(m5.rd(SITE, 4) == SITE_ORIG, "release restores the site", m5.rd(SITE, 4).hex())
        ck(self.call(m5, "ui_release_rc") == 0, "ui_release_rc()==0")
        ck(signed(self.call(m5, "ui_call", [fn, 3, 0, 0, 0])) == -1, "ui_call() after release is -1")
        head, tail = m5.uim_queue_state()
        ck(head == tail == 2, "the queue was drained by the release", "%d/%d" % (head, tail))
        base = self.S["uiq"]
        for i, seq in enumerate((tk1, tk2)):
            e = base + i * NH.UI_JOB_SZ
            got_seq, done, ret = struct.unpack("<III", m5.rd(e + 0x14, 12))
            ck(got_seq == seq and done == seq and ret == 0xFFFFFFFF,
               "slot %d is cancelled (done=seq, ret=FFFFFFFF)" % i,
               "%d/%d/%08X" % (got_seq, done, ret))
        n0 = len(m5.uim_wakes)
        self.call(m5, "ui_wake")
        ck(len(m5.uim_wakes) == n0, "ui_wake() after release posts nothing")

    # ---- F: nv_ui_recv ----------------------------------------------------------------------
    def test_recv(self):
        print("F nv_ui_recv runs jobs before AND after the firmware recv, and changes nothing")
        m = self.boot(UIHOOK=1)
        fn = self.S["ui_noop_job"] | 1
        seq = []

        def job_hook(uc, address, size, user):
            seq.append("job")

        m.uc.hook_add(UC_HOOK_CODE, job_hook, begin=self.S["ui_noop_job"] & ~1,
                      end=self.S["ui_noop_job"] & ~1)
        old_recv = m._uim_recv

        def recv_hook(uc, address, size, user):
            seq.append("recv")
            old_recv(uc, address, size, user)

        # replace the hook list: add ours after the existing one (it records and returns first)
        # simpler: wrap uim_recv bookkeeping by monkey-patching the bound method is not possible;
        # instead record the order through the existing list lengths.
        m.uim_marks_n = 0
        m.uim_recv.clear()
        self.call(m, "ui_call", [fn, 1, 0, 0, 0])
        before_jobs = self.get(m, "ui_jobs_run")
        r = m.ui_task(1)
        ck(r == 0, "nv_ui_recv returns the firmware recv's 0", str(r))
        ck(self.get(m, "ui_jobs_run") == before_jobs + 1, "the pre-queued job ran", str(self.get(m, "ui_jobs_run")))
        ck(len(m.uim_recv) == 1, "exactly ONE firmware recv call (no slicing)", str(len(m.uim_recv)))
        ck(m.uim_recv[0][0] == 0xC1, "the recv saw mailbox 0xC1", str(m.uim_recv[0]))
        ck(m.uim_recv[0][1] == -1, "the recv saw tmo=-1 unchanged", str(m.uim_recv[0]))
        ck(m.uim_recv[0][2] == 0, "the wake block made recv return 0", str(m.uim_recv[0]))

        print("F2 the before/after order, with a job injected INSIDE the firmware recv")
        m2 = self.boot(UIHOOK=1)

        def job2(uc, address, size, user):
            m2.uim_order.append("job")

        m2.uc.hook_add(UC_HOOK_CODE, job2, begin=self.S["ui_noop_job"] & ~1,
                       end=self.S["ui_noop_job"] & ~1)
        m2.uim_behaviour = lambda mm, mbx, buf, tmo: -1
        self.call(m2, "ui_call", [fn, 1, 0, 0, 0])
        m2.uim_order.clear()
        m2.ui_task(1)
        ck(m2.uim_order == ["job", "recv"], "a pre-queued job runs BEFORE msg_recv", str(m2.uim_order))
        m2.uim_behaviour = None
        m2.uim_inject = lambda mm: mm.uim_enqueue_mem(fn, 2, 0, 0, 0)
        m2.uim_order.clear()
        m2.ui_task(1)
        ck(m2.uim_order == ["recv", "job"], "a job injected during recv runs AFTER it", str(m2.uim_order))
        m2.uim_behaviour = None
        self.call(m2, "ui_call", [fn, 3, 0, 0, 0])
        m2.uim_inject = lambda mm: mm.uim_enqueue_mem(fn, 4, 0, 0, 0)
        m2.uim_order.clear()
        m2.ui_task(1)
        ck(m2.uim_order == ["job", "recv", "job"], "before and after in one call", str(m2.uim_order))
        m2.uim_inject = None

        print("F3 the return value and the buffer are the firmware's, untouched")
        m3 = self.boot(UIHOOK=1)
        m3.uc.mem_write(NH.UI_BUF, b"\x5a" * 20)
        m3.uim_behaviour = lambda mm, mbx, buf, tmo: -1
        r = m3.ui_task(1)
        ck(signed(r) == -1, "nv_ui_recv returns -1 unchanged", hex(r))
        ck(m3.rd(NH.UI_BUF, 20) == b"\x5a" * 20, "…and does not touch the 20-byte buffer")
        m3.uim_behaviour = lambda mm, mbx, buf, tmo: -2
        r = m3.ui_task(1)
        ck(signed(r) == -2, "nv_ui_recv returns -2 unchanged", hex(r))
        m3.uc.mem_write(NH.UI_BUF, b"\xa5" * 20)
        m3.uim_behaviour = None
        m3.uim_queue = []
        r = m3.ui_task(1)
        ck(signed(r) == -2, "an empty mailbox returns -2 in this harness", hex(r))
        ck(m3.rd(NH.UI_BUF, 20) == b"\xa5" * 20, "…with the buffer still untouched")
        blk = struct.pack("<5I", 0xC1, 0xE8, 0xE8004, 0, 0)

        def beh0(mm, mbx, buf, tmo):
            mm.uc.mem_write(buf, blk)
            return 0
        m3.uim_behaviour = beh0
        r = m3.ui_task(1)
        ck(signed(r) == 0, "nv_ui_recv returns 0 unchanged", hex(r))
        ck(m3.rd(NH.UI_BUF, 20) == blk, "…and the buffer is the firmware's 20 bytes")
        m3.uim_behaviour = None
        m3.ui_queue = []
        m3.uim_recv.clear()
        m3.ui_task(1)
        ck(m3.uim_recv and m3.uim_recv[-1][1] == -1, "a -1 timeout is passed through, not sliced",
           str(m3.uim_recv[-1:]))
        m3.uim_behaviour = lambda mm, mbx, buf, tmo: -1
        m3.ui_task(1)
        ck(m3.uim_recv[-1][1] == -1 and len(m3.uim_recv) >= 2,
           "a second -1 call still sees exactly -1 (one recv per entry)", str(m3.uim_recv[-1]))
        m3.uim_behaviour = None

        print("F4 the log counters follow nv_ui_recv and the jobs")
        m4 = self.boot(UIHOOK=1)
        m4.ui_task(3)
        ck(self.get(m4, "ui_recv_calls") == 3, "uirecv counts 3 nv_ui_recv entries", str(self.get(m4, "ui_recv_calls")))
        self.call(m4, "ui_call", [fn, 1, 0, 0, 0])
        m4.ui_task(1)
        ck(self.get(m4, "ui_jobs_run") == 1, "uijobs counts the one job", str(self.get(m4, "ui_jobs_run")))
        ck(self.get(m4, "ui_noop_self") == 1, "the no-op job saw the UI task's stack (uiself=1)")
        m4.uc.mem_write(RETBUF, b"\x00" * 4)
        r = signed(self.call(m4, "ui_wait", [1, 10, RETBUF]))
        ck(r == 0 and self.u32(m4, RETBUF) == 0x5E1F, "the consumer read the job's token", str(r))

        print("F5 negative control: a job run outside nv_ui_recv is NOT uiself")
        m5 = self.boot(UIHOOK=1)
        self.call(m5, "ui_call", [fn, 1, 0, 0, 0])
        self.call(m5, "ui_run_jobs")
        ck(self.get(m5, "ui_noop_self") == 0, "ui_run_jobs from the payload context leaves uiself=0",
           str(self.get(m5, "ui_noop_self")))

    # ---- G: UITEST --------------------------------------------------------------------------
    def test_selftest(self):
        print("G UITEST=1 with the UI task running: uitest=1 uiself=1")
        m = self.boot(UIHOOK=1, UITEST=1, pump=True)
        f = self.f(m)
        ck(one(f, "uitest") == "1", "uitest=1 (the no-op job completed)", str(one(f, "uitest")))
        ck(one(f, "uiself") == "1", "uiself=1 (it ran on the UI task's stack)", str(one(f, "uiself")))
        ck(self.get(m, "ui_noop_runs") == 1, "the no-op job ran exactly once", str(self.get(m, "ui_noop_runs")))
        ck(self.get(m, "ui_jobs_run") == 1, "uijobs=1", str(self.get(m, "ui_jobs_run")))
        ck(self.get(m, "ui_recv_calls") == 1, "uirecv=1", str(self.get(m, "ui_recv_calls")))
        ck(one(f, "uiwk") == "2", "two wakes: install + the selftest enqueue", str(one(f, "uiwk")))
        ck(self.get(m, "ui_test_rc") == 1, "ui_test_rc()==1")
        ck(self.get(m, "ui_test_self") == 1, "ui_test_self()==1")

        print("G2 UITEST=1 without the UI task: it times out and SAYS so")
        m2 = self.boot(UIHOOK=1, UITEST=1, pump=False)
        f2 = self.f(m2)
        ck(one(f2, "uitest") == "2", "uitest=2 (timeout)", str(one(f2, "uitest")))
        ck(one(f2, "uiself") == "0", "uiself=0", str(one(f2, "uiself")))
        ck(one(f2, "uiwo") == "1", "uiwo=1 (one producer timeout)", str(one(f2, "uiwo")))
        ck(self.get(m2, "ui_timeouts") == 1, "ui_timeouts()==1", str(self.get(m2, "ui_timeouts")))
        ck(self.get(m2, "ui_noop_runs") == 0, "the job never ran", str(self.get(m2, "ui_noop_runs")))
        ck(one(f2, "uijobs") == "0", "uijobs=0", str(one(f2, "uijobs")))

    # ---- H: UIQ=1 commits -------------------------------------------------------------------
    def test_uiq(self):
        print("H UIQ=1: the page-0 commit runs in the UI task, one recipe, file AFTER the wait")
        m = self.boot(UIHOOK=1, UIQ=1, PAGE=9, SEL=0, pump=True)
        gb0 = m.rd(NH.G_BLOCK, NH.G_SAVE)
        c0 = m.field(0)
        self.press_seq(m, [T.M_SET, T.M_DOWN, T.M_SET])
        f = self.f(m)
        ck(len(m.disp) == 1, "exactly one dispatcher call", str(len(m.disp)))
        ck(m.disp and m.disp[0] == (2, 0, 0x000C, 0x0200, 0x05EB08E0),
           "recipe {2,page 0,0x000C,0x0200,0x05EB08E0}", str(m.disp))
        ck(c0 != 0x0200 and m.field(0) == 0x0200, "the field moved to 0x0200", hex(m.field(0)))
        ck(m.disp_in_ui == [True], "the dispatcher was called INSIDE the simulated UI task",
           str(m.disp_in_ui))
        ck(m.disp_file_before == [False], "no page log file existed when the job dispatched",
           str(m.disp_file_before))
        ck(self.get(m, "ui_jobs_run") == 1, "uijobs=1", str(self.get(m, "ui_jobs_run")))
        ck(self.get(m, "ui_recv_calls") >= 1, "uirecv>=1", str(self.get(m, "ui_recv_calls")))
        ck(one(f, "uiq") == "1", "the log says uiq=1", str(one(f, "uiq")))
        ck(one(f, "uihook") == "1", "uihook=1", str(one(f, "uihook")))
        ck(P0_LOG in m.files, "a:\\NAVW10.LOG was written after the wait")
        ck(b"p0wr id=000C v=0200 back=0200 ok=1" in m.files.get(P0_LOG, b""),
           "…with the p0wr line", m.files.get(P0_LOG, b"")[:80].decode("latin-1"))
        ck(m.rd(NH.G_BLOCK, NH.G_SAVE) == gb0, "G_BLOCK is byte-identical after the flight")

        print("H2 UIQ=1 on camera page 9 (page 10)")
        m = self.boot(UIHOOK=1, UIQ=1, PAGE=10, SEL=3, pump=True)
        gb0 = m.rd(NH.G_BLOCK, NH.G_SAVE)
        self.press_seq(m, [T.M_SET, T.M_DOWN, T.M_SET])
        f = self.f(m)
        ck(len(m.disp) == 1 and m.disp[0] == (2, 9, 0x005B, 0x0001, 0x05EB23C0),
           "page-9 recipe through the UI task", str(m.disp))
        ck(m.field9(3) == 0x0001, "the page-9 field moved to 1", hex(m.field9(3)))
        ck(m.disp_in_ui == [True], "…inside the UI task", str(m.disp_in_ui))
        ck(m.rd(NH.G_BLOCK, NH.G_SAVE) == gb0, "G_BLOCK is byte-identical afterwards")
        ck(P9_LOG in m.files and b"p9wr id=005B v=0001 back=0001 ok=1" in m.files[P9_LOG],
           "a:\\NAVW11.LOG carries the p9wr line")
        ck(one(f, "uiq") == "1", "uiq=1")
        ck(self.get(m, "ui_jobs_run") == 1, "uijobs=1")

        print("H3 UIQ=1 with NO UI task: a FAILED commit (ok=0 why=uitimeout), never a fake success")
        m = self.boot(UIHOOK=1, UIQ=1, PAGE=9, SEL=0, pump=False)
        before = m.field(0)
        self.press_seq(m, [T.M_SET, T.M_DOWN, T.M_SET])
        ck(not m.disp, "the dispatcher was never called", str(m.disp))
        ck(m.field(0) == before, "the field did not move", hex(m.field(0)))
        ck(b"p0wr id=000C v=0200 back=0100 ok=0 why=uitimeout" in m.files.get(P0_LOG, b""),
           "the ring says ok=0 why=uitimeout", m.files.get(P0_LOG, b"").decode("latin-1")[-80:])
        ck(self.get(m, "ui_timeouts") == 1, "ui_timeouts()==1", str(self.get(m, "ui_timeouts")))
        ck(self.get(m, "ui_jobs_run") == 0, "uijobs=0", str(self.get(m, "ui_jobs_run")))
        ck(self.get(m, "ui_wakes") == 2, "two wakes (install + the failed enqueue)",
           str(self.get(m, "ui_wakes")))
        head, tail = m.uim_queue_state()
        ck(head - tail == 1, "the job is still queued after the timeout", "%d/%d" % (head, tail))
        self.press_seq(m, [T.M_BACK])
        head, tail = m.uim_queue_state()
        ck(head == tail, "…and the release cancels it", "%d/%d" % (head, tail))
        f = self.f(m)
        ck(one(f, "uiwo") == "1", "the FINAL log says uiwo=1", str(one(f, "uiwo")))
        ck(one(f, "uiwk") == "2", "the final log says uiwk=2", str(one(f, "uiwk")))
        ck(one(f, "uijobs") == "0", "the final log says uijobs=0", str(one(f, "uijobs")))
        ck(one(f, "uiq") == "1", "the final log says uiq=1", str(one(f, "uiq")))

        print("H4 UIQ=1 without a live hook falls back to navv11's direct commit")
        m = self.boot(UIHOOK=0, UIQ=1, PAGE=9, SEL=0)
        self.press_seq(m, [T.M_SET, T.M_DOWN, T.M_SET])
        f = self.f(m)
        ck(len(m.disp) == 1, "the direct commit reached the dispatcher once", str(len(m.disp)))
        ck(m.disp_in_ui == [False], "…from the payload context, not the UI task", str(m.disp_in_ui))
        ck(m.field(0) == 0x0200, "the field still moved", hex(m.field(0)))
        ck(one(f, "uiq") == "0", "the log says uiq=0 (effective)", str(one(f, "uiq")))
        ck(one(f, "uihook") == "0", "uihook=0")
        ck(not m.uim_wakes, "no wake tick")
        self.press_seq(m, [T.M_BACK])

    # ---- I: release -------------------------------------------------------------------------
    def test_release(self):
        print("I the release paths restore the site through the SMP gate and read it back")
        m = self.boot(UIHOOK=1, FRAMES=1)
        ck(m.rd(SITE, 4) == bytes.fromhex("eaf334f5"), "installed before the release")
        rel = m.rd(RELAY, 12)
        f_entry = self.f(m)
        sync_entry = int(one(f_entry, "smpsync") or 0)
        lock_entry = int(one(f_entry, "smplock") or 0)
        ck(sync_entry >= 2, "the install published through the SMP gate (smpsync>=2)",
           str(sync_entry))
        self.press_seq(m, [T.M_BACK])              # key back -> release
        ck(m.rd(SITE, 4) == SITE_ORIG, "the site is back to ad f2 2f fc", m.rd(SITE, 4).hex())
        ck(self.call(m, "ui_release_rc") == 0, "ui_release_rc()==0 (restored and read back)")
        ck(m.rd(RELAY, 12) == rel, "the relay is deliberately left in place (P0-1)")
        ck(self.call(m, "ui_hook_active") == 0, "ui_hook_active()==0 after the release")
        f = self.f(m)
        ck(one(f, "verdict") == "HOOKED-THEN-RELEASED", "the final log says HOOKED-THEN-RELEASED",
           str(one(f, "verdict")))
        ck(one(f, "uihook") == "1", "uihook=1 stays sticky in the final log")
        sync_final = int(one(f, "smpsync") or 0)
        lock_final = int(one(f, "smplock") or 0)
        ck(sync_final > sync_entry, "the release published the restore through the SMP gate",
           "%s -> %s" % (sync_entry, sync_final))
        ck(lock_final > lock_entry, "…under IRQ_LOCK/IRQ_RESTORE", "%s -> %s" % (lock_entry, lock_final))

        print("I2 the record re-read failure after install releases the UI hook too")
        cfg = T.keyed_cfg(FRAMES=400, HOLD=0, PROBE=0, SETTLE=0, PAGE=0, SEL=0, REAL=1, UIHOOK=1)
        m = NH.UiMachine(self.payload, cfg, syms=self.S)
        calls = [0]

        def rec_hook(uc, address, size, user):
            calls[0] += 1
            if calls[0] == 2:               # the re-read AFTER install(): make it fail
                uc.mem_write(H.SCR_REC, struct.pack("<I", H.REC))
                uc.mem_write(H.REC + 0x10, struct.pack("<II", 0x08000000 | 0x10000000,
                                                       0x08400000 | 0x10000000))

        m.uc.hook_add(UC_HOOK_CODE, rec_hook, begin=self.S["rec_load"] & ~1,
                      end=self.S["rec_load"] & ~1)
        T.write_key(m, 0)
        m.entry()
        f = self.f(m)
        ck(calls[0] >= 2, "the re-read really happened", str(calls[0]))
        ck(one(f, "verdict") == "REFUSE", "the flight refused after the install", str(one(f, "verdict")))
        ck(m.rd(SITE, 4) == SITE_ORIG, "the UI site was restored before returning", m.rd(SITE, 4).hex())
        ck(m.rd(RELAY, 12) != b"\xff" * 12, "the relay bytes stay (written, never wiped)", m.rd(RELAY, 4).hex())
        ck(self.call(m, "ui_release_rc") == 0, "ui_release_rc()==0", hex(self.call(m, "ui_release_rc")))

        print("I3 the pixel-guard failure after install releases the UI hook too")
        m = NH.UiMachine(self.payload, cfg, syms=self.S, front_blank=True)
        T.write_key(m, 0)
        m.entry()
        f = self.f(m)
        ck(one(f, "verdict") == "REFUSE", "the flight refused on the pixel guard", str(one(f, "verdict")))
        ck(m.rd(SITE, 4) == SITE_ORIG, "the UI site was restored", m.rd(SITE, 4).hex())
        ck(self.call(m, "ui_release_rc") == 0, "ui_release_rc()==0")

        print("I4 a site that no longer holds OUR BL is never overwritten on release")
        m = self.boot(UIHOOK=1, FRAMES=400)
        m.uc.mem_write(SITE, struct.pack("<I", 0xDEADBEEF))
        self.press_seq(m, [T.M_BACK])
        ck(self.u32(m, SITE) == 0xDEADBEEF, "the foreign word is left alone", hex(self.u32(m, SITE)))
        ck(self.call(m, "ui_release_rc") == 0x55, "ui_release_rc()==0x55 (not ours)",
           hex(self.call(m, "ui_release_rc")))
        ck(self.u(m, "ui_active") == 0, "the hook is disarmed regardless")

    # ---- J: log format ----------------------------------------------------------------------
    def test_log(self):
        print("J the documented log line")
        m = self.boot(UIHOOK=1, UIQ=1, PAGE=10, SEL=3, pump=True)
        self.press_seq(m, [T.M_SET, T.M_DOWN, T.M_SET, T.M_BACK])
        log = self.log(m)
        pat = (r"^uihook=1 uirecv=1 uijobs=1 uitest=0 uiself=0 uiq=1 uiwk=2 uiwo=0$")
        ck(re.search(pat, log, re.M) is not None, "the final line has the documented order/values",
           "\n".join(ln for ln in log.splitlines() if ln.startswith("uihook")))
        m3 = self.boot(UIHOOK=1, UIQ=0, PAGE=9, SEL=0)
        log3 = self.log(m3)
        ck(re.search(r"^uihook=1 uirecv=0 uijobs=0 uitest=0 uiself=0 uiq=0 uiwk=1 uiwo=0$",
                     log3, re.M) is not None, "hooking alone: uiwk=1, uiq=0")
        ck("uirecv=" in log3 and "uiwo=" in log3, "all eight field names are present")

    def run(self):
        self.test_static()
        self.test_off()
        self.test_install()
        self.test_refusals()
        self.test_queue()
        self.test_recv()
        self.test_selftest()
        self.test_uiq()
        self.test_release()
        self.test_log()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv12.bin"))
    ap.add_argument("--readelf", default=str(HERE / "out" / "navanav.readelf.txt"))
    args = ap.parse_args()
    payload = Path(args.bin).read_bytes()
    ck(len(payload) > 200000, "the payload loaded (%d B)" % len(payload))
    raw_syms = load_syms(Path(args.readelf))
    S = {name: v[0] for name, v in raw_syms.items()}
    for need in ("nv_ui_recv", "ui_call", "ui_wait", "ui_install", "ui_release", "ui_wake",
                 "ui_run_jobs", "ui_noop_job", "ui_selftest", "uiq", "ui_head", "ui_tail",
                 "ui_seq", "ui_active", "ui_in_recv", "ui_marks"):
        ck(need in S, "the payload exports %s" % need)
    suite = Suite(payload, S)
    suite.run()
    print()
    print(f"{H.CHECKS} checks, {H.FAILS} failed")
    if H.FAILS:
        print("FAIL")
        return 1
    print("PASS -- the UI-task queue installs, runs jobs in the UI task, wakes it, and restores "
          "the firmware's recv on every way out")
    return 0


if __name__ == "__main__":
    sys.exit(main())
