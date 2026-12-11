#!/usr/bin/env python3
"""navv12_harness.py -- the machine the navv12 suites run the REAL payload on.

Three layers, all of them read-only imports of suites that already exist:

  test_novahold_unicorn.Machine (H)   the payload's own frame: GXLD loading, the swap funnel and its
                                     wrapper bytes, the two framebuffers, the surface record, the
                                     key word, the card file system.
  test_navv4_osdoff.OsdMachine (V4)   H + the program segment at 0x03E80000 (the REAL firmware bytes
                                     the level-2 dispatcher lives in), the loader slot, the display
                                     shadow block and the GXRM hardware dump at 0x05EB0000.
  P12Machine (this file)              P11 + the camera UI task stubs (msg_recv/msg_send, 0x06137C00..0x0613C400 (planted from the
                                     same GXRM dump) + a MOCK dispatcher at 0x04270042.
                                     the ui_wait pause/pump).  navv11's model is kept as-is:
                                     navv12 only ADDS the UI transport; UIQ=0 must behave like navv11.



Why the dispatcher is mocked here and run for real in test_navv10_real.py: these suites ask "did the
PAYLOAD present the right recipe and do the right thing with the answer", so the mock records every
(level, page, item, value, table) the payload handed over, and can refuse on demand (the silent-reject
case the firmware really has).  test_navv10_real.py then runs the REAL 0x04270042 from the real image
and proves that a correct recipe moves the real field -- including the bitfield read-modify-write.

MOCK BEHAVIOUR (a model of the firmware, deliberately small):
  level 2 and the item has a field and its sub table contains the value -> store it (masking to the
      field width; bitfields set exactly that bit and leave the rest of the word alone, like `bfi`).
  level 2 and (sub table empty, or the value is not in the table, or accept=False) -> store NOTHING
      (this is the firmware's silent refusal: 0x0426E074 bne -> 0x426E8B0).
  level 1 -> count it, change nothing (the real handler opens a UI screen; a mock cannot draw it).
  the mock ALWAYS reads G_BLOCK before returning and records it, so the recipe can be asserted in
      order (page/item/value/level/table).
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / "novanav"))
sys.path.insert(0, str(HERE.parent / "navv4"))
sys.path.insert(0, str(HERE.parent / "navv6"))
sys.path.insert(0, str(ROOT / "out" / "osdplane"))

import test_novanav_keys as T                              # noqa: E402
import test_applier_unicorn as A                           # noqa: E402
import test_navv4_osdoff as V4                             # noqa: E402
import v6_harness                                          # noqa: E402,F401
#   ^ gives Machine the loader_status the flashed stub would have written.  Without it the payload's
#     own GX9S trailer check sees avail_len=0 and refuses -- correct production behaviour, useless
#     test run (v6_harness.py explains it; navv9's suites import it for the same reason).
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE        # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_LR, UC_ARM_REG_PC)  # noqa: E402

H = T.H
ck = T.ck

GX9RAM = ROOT / "out" / "ramdump" / "GX9RAM.BIN"
MIRROR = 0x06137C90
P0WIN = 0x06137000            # the mirror + G_BLOCK window this harness plants
P0WIN_LEN = 0x00006000        # .. 0x0613D000
G_BLOCK = 0x0613B0E0
G_PAGE, G_ITEM, G_VAL, G_LEVEL, G_TBL = (G_BLOCK + 0, G_BLOCK + 2, G_BLOCK + 4,
                                         G_BLOCK + 0xA, G_BLOCK + 0xC)
G_SAVE = 0x2C
PG0 = 0x05EB08E0
PG9 = 0x05EB23C0
PG2 = 0x05EB3610
PG3 = 0x05EB3358
DISPATCH = 0x04270042
CURSOR = 0x05EC1A94


# --------------------------------------------------------------------------- the generated model
def load_fields():
    """page0_fields.h -> [(id, kind, bit, width, addr, nsub, gate, label)] and the value tables.

    Parsed from the header the COMPILER sees (not from gen_fields.py), so every suite that uses this
    harness is checking the artefact in the image.  gen_fields.py's own --check proves the header is
    what items.json generates."""
    import re
    txt = (HERE / "page0_fields.h").read_text(encoding="utf-8")
    subs = {}
    for m in re.finditer(r"static const u16 (p0_sub_\d+)\[(\d+)\] = \{([^}]*)\};", txt):
        subs[m.group(1)] = [int(x, 16) for x in m.group(3).replace(" ", "").split(",") if x]
    names = {}
    for m in re.finditer(r'static const char \*const (p0_nm_\d+)\[(\d+)\] = \{([^}]*)\};', txt):
        names[m.group(1)] = [s.strip().strip('"') for s in m.group(3).split(",")]
    rows = []
    body = txt.split("static const p0_field P0F[P0_N] = {", 1)[1].split("};", 1)[0]
    for line in body.splitlines():
        line = line.split("/*", 1)[0]           # drop the trailing row comment
        line = re.sub(r"\s*,\s*", ",", line)     # the generator aligns the columns with spaces
        m = re.search(r"\{\s*0x([0-9a-fA-F]+)u,(\w+),(\w+),\"((?:[^\"\\]|\\.)*)\","
                      r"0x([0-9a-fA-F]+),(\w+),(\d+),(\d+),(\d+),(\d+),(\d+)\s*\}", line)
        if not m:
            continue
        sub = subs.get(m.group(2))
        nm = names.get(m.group(3))
        kind = {"P0K_NONE": 0, "P0K_D8": 1, "P0K_D16": 2, "P0K_BIT": 3}[m.group(6)]
        rows.append(dict(addr=int(m.group(1), 16), sub=sub, nm=nm, label=m.group(4),
                         id=int(m.group(5), 16), kind=kind, bit=int(m.group(7)),
                         width=int(m.group(8)), nsub=int(m.group(9)),
                         gate=int(m.group(10)), ev=int(m.group(11))))
    if len(rows) != 32:
        raise SystemExit("page0_fields.h parsed %d rows, want 32" % len(rows))
    return rows


FIELDS = load_fields()


def load_fields9():
    """page9_fields.h -> the same shape as FIELDS, for camera page 9 (22 rows).

    Parsed from the header the COMPILER sees, with the same regexes as page 0's -- the two generated
    tables have the same shape on purpose, so the test machine cannot "know" one better than the
    other."""
    import re
    txt = (HERE / "page9_fields.h").read_text(encoding="utf-8")
    subs = {}
    for m in re.finditer(r"static const u16 (p9_sub_\d+)\[(\d+)\] = \{([^}]*)\};", txt):
        subs[m.group(1)] = [int(x, 16) for x in m.group(3).replace(" ", "").split(",") if x]
    names = {}
    for m in re.finditer(r'static const char \*const (p9_nm_\d+)\[(\d+)\] = \{([^}]*)\};', txt):
        names[m.group(1)] = [s.strip().strip('"') for s in m.group(3).split(",")]
    rows = []
    body = txt.split("static const p9_field P9F[P9_N] = {", 1)[1].split("};", 1)[0]
    for line in body.splitlines():
        line = line.split("/*", 1)[0]
        line = re.sub(r"\s*,\s*", ",", line)
        m = re.search(r"\{\s*0x([0-9a-fA-F]+)u,(\w+),(\w+),\"((?:[^\"\\]|\\.)*)\","
                      r"0x([0-9a-fA-F]+),(\w+),(\d+),(\d+),(\d+),(\d+),(\d+)\s*\}", line)
        if not m:
            continue
        sub = subs.get(m.group(2))
        nm = names.get(m.group(3))
        kind = {"P9K_NONE": 0, "P9K_D8": 1, "P9K_D16": 2, "P9K_BIT": 3}[m.group(6)]
        rows.append(dict(addr=int(m.group(1), 16), sub=sub, nm=nm, label=m.group(4),
                         id=int(m.group(5), 16), kind=kind, bit=int(m.group(7)),
                         width=int(m.group(8)), nsub=int(m.group(9)),
                         gate=int(m.group(10)), ev=int(m.group(11))))
    if len(rows) != 22:
        raise SystemExit("page9_fields.h parsed %d rows, want 22" % len(rows))
    return rows


FIELDS9 = load_fields9()


def load_p23():
    """p23_fields.h -> {2: [(id,label)], 3: [(id,label)]}; the preview pages have no field."""
    import re
    txt = (HERE / "p23_fields.h").read_text(encoding="utf-8")
    out = {}
    for pg in (2, 3):
        body = txt.split("static const p23_item P%dF[P%d_N] = {" % (pg, pg), 1)[1].split("};", 1)[0]
        rows = []
        for m in re.finditer(r'\{\s*"((?:[^"\\]|\\.)*)"\s*,\s*0x([0-9a-fA-F]+)\s*\}', body):
            rows.append((int(m.group(2), 16), m.group(1)))
        out[pg] = rows
    if len(out[2]) != 32 or len(out[3]) != 21:
        raise SystemExit("p23_fields.h parsed %d/%d rows, want 32/21" % (len(out[2]), len(out[3])))
    return out


P23 = load_p23()


def field_addr(row: int) -> int:
    return FIELDS[row]["addr"]


def read_field(uc_or_m, row: int) -> int:
    """read the row's field the way the payload does (bit-extract for P0K_BIT)"""
    f = FIELDS[row]
    if f["kind"] == 0:
        return 0
    if f["kind"] == 1:
        return struct.unpack("<B", uc_or_m.rd(f["addr"], 1))[0]
    if f["kind"] == 2:
        return struct.unpack("<H", uc_or_m.rd(f["addr"], 2))[0]
    w = struct.unpack("<I", uc_or_m.rd(f["addr"], 4))[0]
    return (w >> f["bit"]) & 1


def write_field(m, row: int, value: int) -> None:
    """store a value the way the CAMERA's case body would: exactly that field / that one bit."""
    f = FIELDS[row]
    uc = m.uc
    if f["kind"] == 1:
        uc.mem_write(f["addr"], struct.pack("<B", value & 0xFF))
    elif f["kind"] == 2:
        uc.mem_write(f["addr"], struct.pack("<H", value & 0xFFFF))
    elif f["kind"] == 3:
        w = struct.unpack("<I", uc.mem_read(f["addr"], 4))[0]
        if value:
            w |= 1 << f["bit"]
        else:
            w &= ~(1 << f["bit"])
        uc.mem_write(f["addr"], struct.pack("<I", w))


def read_field9(m, row: int) -> int:
    """read page 9's field the way page9_live.c does"""
    f = FIELDS9[row]
    if f["kind"] == 0:
        return 0
    if f["kind"] == 1:
        return struct.unpack("<B", m.rd(f["addr"], 1))[0]
    if f["kind"] == 2:
        return struct.unpack("<H", m.rd(f["addr"], 2))[0]
    w = struct.unpack("<I", m.rd(f["addr"], 4))[0]
    return (w >> f["bit"]) & 1


def write_field9(m, row: int, value: int) -> None:
    """store page 9's field the way the CAMERA's case body would: exactly that field / that one bit."""
    f = FIELDS9[row]
    uc = m.uc
    if f["kind"] == 1:
        uc.mem_write(f["addr"], struct.pack("<B", value & 0xFF))
    elif f["kind"] == 2:
        uc.mem_write(f["addr"], struct.pack("<H", value & 0xFFFF))
    elif f["kind"] == 3:
        w = struct.unpack("<I", uc.mem_read(f["addr"], 4))[0]
        if value:
            w |= 1 << f["bit"]
        else:
            w &= ~(1 << f["bit"])
        uc.mem_write(f["addr"], struct.pack("<I", w))


def gxrm_window():
    """the GXRM hardware dump restricted to the mirror window, as [(addr, bytes)]"""
    out = []
    data = GX9RAM.read_bytes()
    if data[:4] != b"GXRM":
        raise SystemExit("not a GXRM dump: %s" % GX9RAM)
    off = 16
    while off + 8 <= len(data):
        addr, n = struct.unpack_from("<II", data, off)
        off += 8
        if addr + n > P0WIN and addr < P0WIN + P0WIN_LEN:
            lo = max(addr, P0WIN)
            hi = min(addr + n, P0WIN + P0WIN_LEN)
            out.append((lo, data[off + (lo - addr): off + (hi - addr)]))
        off += n
    return out


class P11Machine(V4.OsdMachine):
    """the navv9/navv10 payload + the mirror window + a mock level-2 dispatcher.

    accept      False = the firmware's silent refusal (nothing is written, "success" is returned)
    plant       {row: value} to plant in the fields before the run (after the GXRM dump)
    no_dump     True = the mirror window starts at 0 instead of the hardware dump's bytes
    """

    def __init__(self, payload, cfg, accept=True, plant=None, no_dump=False, **kw):
        super().__init__(payload, cfg, **kw)
        uc = self.uc
        uc.mem_map(P0WIN, P0WIN_LEN)
        uc.mem_write(P0WIN, bytes(P0WIN_LEN))
        if not no_dump:
            for a, b in gxrm_window():
                uc.mem_write(a, b)
        self.accept = accept
        self.disp = []             # (level, page, item, value, table) presented to the dispatcher
                                   # (NOT self.calls: the base Machine appends stub names there)
        self.l1 = 0
        self.l2 = 0
        self.writes = []           # (addr, size) of REAL payload stores in the mirror window
        self.gb_after_call = None
        for r, v in (plant or {}).items():
            write_field(self, r, v)
        self.gb0 = bytes(uc.mem_read(G_BLOCK, G_SAVE))
        uc.hook_add(UC_HOOK_CODE, self._mock_dispatch, begin=DISPATCH, end=DISPATCH + 3)
        # the write audit: every CPU store inside the mirror window.  uc.mem_write() does not fire
        # hooks, so the dump planting and the mock's own model writes are NOT in this list -- only
        # what the payload's compiled code stores.
        uc.hook_add(UC_HOOK_MEM_WRITE, self._on_mirror_write,
                    begin=P0WIN, end=P0WIN + P0WIN_LEN - 1)

    # ---- the mock firmware -------------------------------------------------------------------
    def _mock_dispatch(self, uc, address, size, user):
        page = uc.mem_read(G_PAGE, 1)[0]
        item = struct.unpack("<H", uc.mem_read(G_ITEM, 2))[0]
        value = struct.unpack("<H", uc.mem_read(G_VAL, 2))[0]
        level = uc.mem_read(G_LEVEL, 1)[0]
        table = struct.unpack("<I", uc.mem_read(G_TBL, 4))[0]
        self.disp.append((level, page, item, value, table))
        self.gb_after_call = bytes(uc.mem_read(G_BLOCK, G_SAVE))
        if level == 2:
            self.l2 += 1
            if self.accept and page == 0 and table == PG0:
                for row, f in enumerate(FIELDS):
                    if f["id"] != item or f["kind"] == 0 or not f["sub"]:
                        continue
                    if f["gate"] or value not in f["sub"]:
                        break
                    write_field(self, row, value & 1 if f["kind"] == 3 else value)
                    break
            elif self.accept and page == 9 and table == PG9:
                # navv11: page 9 shares the handler; the row table is the only difference
                for row, f in enumerate(FIELDS9):
                    if f["id"] != item or f["kind"] == 0 or not f["sub"]:
                        continue
                    if f["gate"] or value not in f["sub"]:
                        break
                    write_field9(self, row, value & 1 if f["kind"] == 3 else value)
                    break
            # pages 2/3: the real handler's default branch writes NOTHING; the mock is just as
            # honest, so a recipe that should never be sent cannot "succeed" here either.
        elif level == 1:
            self.l1 += 1
        # return: the dispatcher's return value is not a status (documented); the payload ignores it
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _on_mirror_write(self, uc, access, address, size, value, user):
        self.writes.append((address, size, value))

    # ---- convenience -------------------------------------------------------------------------
    def front_px(self):
        return self.rd(H.FB_A, 0x384000)

    def logtext(self) -> str:
        return self.log().decode("latin-1", "replace")

    def field(self, row: int) -> int:
        return read_field(self, row)

    def field9(self, row: int) -> int:
        return read_field9(self, row)


def boot(payload: bytes, cfg: bytes, **kw) -> P11Machine:
    m = P11Machine(payload, cfg, **kw)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def press(m, word: int):
    """one key press edge + the exchange that decodes it"""
    T.write_key(m, word)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()


def seq(m, words):
    """press a sequence; the key word returns to 0 between presses (a real release edge)"""
    for w in words:
        press(m, w)


def log_fields(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        for tok in line.split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                if k and (k[0].isalpha() or k[0] == "_"):
                    out.setdefault(k, []).append(v)
    return out


# ==================================================================================================
# navv12: the camera UI task.  The payload's hook rewrites the UI loop's msg_recv call; unicorn never
# runs that loop, so the suites drive it: nv_ui_recv() is called as a TASK with its own stack, and
# the firmware's msg_recv/msg_send are stubbed (the real ones enter ThreadX).  One more piece is
# needed for UIQ=1: the producer blocks in ui_wait(), and in reality the UI task runs meanwhile.  A
# nested uc.emu_start() from a hook is NOT supported by unicorn, so the producer is paused at
# ui_wait's entry, the UI task is run in a fresh emulation, and the producer's registers are put
# back and it resumes inside ui_wait -- it then finds the job done and returns without sleeping.
# ==================================================================================================
from unicorn.arm_const import (UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,  # noqa: E402
                               UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
                               UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
                               UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12,
                               UC_ARM_REG_SP)
from unicorn import UcError                                                 # noqa: E402

UI_MSG_RECV = 0x0421AE16
UI_MSG_SEND = 0x0421ACF4
UI_MAILBOX = 0xC1
UI_STACK_TOP = 0x00B7F000          # the simulated UI task's stack (payload stack is 0x00C3F000)
UI_BUF = 0x00BFF000                # the UI loop's 20-byte message buffer (sp, memset 0x14)
UI_JOB_SZ = 0x20                   # {fn, a[4], seq, done, ret}
UI_REGS = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
           UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
           UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR,
           UC_ARM_REG_PC]


class PauseUiWait(Exception):
    """raised from ui_wait's entry so the producer can be paused while the UI task runs"""


class UiMachine(P11Machine):
    """P11Machine + the UI task's msg_recv/msg_send stubs + the ui_wait pause/pump.

    ui_site: optional (word, bytes) to plant at 0x03F6D5B4 before boot (the fail-closed cases).
    syms:    name -> address from llvm-readelf (the suites pass their own table).
    """

    def __init__(self, payload, cfg, syms=None, ui_site=None, **kw):
        self._in_ui = False
        self.disp_in_ui = []           # per dispatcher call: did it happen during ui_task()?
        self.disp_file_before = []     # per dispatcher call: did a page log file already exist?
        super().__init__(payload, cfg, **kw)
        uc = self.uc
        self.syms = dict(syms or {})
        self.uim_wakes = []            # (a0..a7) of every msg_send the payload made
        self.uim_blocks = []           # the 20-byte block msg_send built, byte for byte
        self.uim_recv = []             # (mbx, tmo, ret) of every msg_recv the payload made
        self.uim_order = []            # "recv" per firmware recv (tests append "job")
        self.uim_queue = []            # blocks queued by msg_send, popped by msg_recv
        self.uim_behaviour = None      # callable(m, mbx, buf, tmo) -> int|None (None = default)
        self.uim_inject = None         # callable(m) run inside msg_recv, before it returns
        self.pump_enabled = False
        self.paused = None
        self._skip_pause = 0
        self._ui_buf_planted = False
        uc.mem_write(UI_BUF, bytes(64))
        if ui_site is not None:
            word, raw = ui_site
            uc.mem_write(0x03F6D5B4, raw)
            self.ui_site_planted = word
        else:
            self.ui_site_planted = None
        uc.hook_add(UC_HOOK_CODE, self._uim_send, begin=UI_MSG_SEND, end=UI_MSG_SEND)
        uc.hook_add(UC_HOOK_CODE, self._uim_recv, begin=UI_MSG_RECV, end=UI_MSG_RECV)
        w = self.syms.get("ui_wait")
        if w:
            uc.hook_add(UC_HOOK_CODE, self._uim_wait, begin=w & ~1, end=w & ~1)

    def _mock_dispatch(self, uc, address, size, user):
        self.disp_in_ui.append(self._in_ui)
        self.disp_file_before.append(b"a:\\NAVW10.LOG" in self.files
                                     or b"a:\\NAVW11.LOG" in self.files)
        return P11Machine._mock_dispatch(self, uc, address, size, user)

    # ---- firmware stubs ---------------------------------------------------------------------
    def _ret(self, uc, value):
        uc.reg_write(UC_ARM_REG_R0, value & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _uim_send(self, uc, address, size, user):
        a0, a1, a2, a3 = (uc.reg_read(UC_ARM_REG_R0 + i) for i in range(4))
        sp = uc.reg_read(UC_ARM_REG_SP)
        a4, a5, a6, a7 = struct.unpack("<4I", bytes(uc.mem_read(sp, 16)))
        # msg_send's block layout, re-derived from 0x0421AD4E: +0=a1, +4=a2, +8=a4, +0xC=a5,
        # +0x10=a3 (see build-info.txt / reports/navv12-2026-12-09.md).
        block = [a1, a2, a4, a5, a3]
        self.uim_wakes.append((a0, a1, a2, a3, a4, a5, a6, a7))
        self.uim_blocks.append(struct.pack("<5I", *block))
        self.uim_queue.append(struct.pack("<5I", *block))
        self._ret(uc, 0)

    def _uim_recv(self, uc, address, size, user):
        self.uim_order.append("recv")
        mbx = uc.reg_read(UC_ARM_REG_R0)
        buf = uc.reg_read(UC_ARM_REG_R1)
        tmo = struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R2)))[0]
        if self.uim_behaviour is not None:
            r = self.uim_behaviour(self, mbx, buf, tmo)
            if r is not None:
                self.uim_recv.append((mbx, tmo, r))
                self._ret(uc, r)
                return
        if self.uim_inject is not None:
            self.uim_inject(self)
        if self.uim_queue:
            blk = self.uim_queue.pop(0)
            uc.mem_write(buf, blk)
            self.uim_recv.append((mbx, tmo, 0))
            self._ret(uc, 0)
            return
        self.uim_recv.append((mbx, tmo, -2))
        self._ret(uc, -2)

    def _uim_wait(self, uc, address, size, user):
        if not self.pump_enabled or self._in_ui:
            return
        if self._skip_pause:
            self._skip_pause -= 1
            return
        saved = {reg: uc.reg_read(reg) for reg in UI_REGS}
        saved[UC_ARM_REG_PC] = address
        self.paused = saved
        raise PauseUiWait()

    # ---- execution --------------------------------------------------------------------------
    def call_raw(self, addr, args=(), sp=None, lr=None, count=40_000_000):
        sp = H.STACK_TOP if sp is None else sp
        lr = H.STOP_ADDR | 1 if lr is None else lr
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, sp)
        uc.reg_write(UC_ARM_REG_LR, lr)
        for i, a in enumerate(args[:4]):
            uc.reg_write(UC_ARM_REG_R0 + i, a & 0xFFFFFFFF)
        try:
            uc.emu_start(addr | 1, H.STOP_ADDR, count=count)
        except PauseUiWait:
            raise
        except UcError as exc:                                   # noqa: BLE001
            self.error = f"{type(exc).__name__}: {exc}"
        return uc.reg_read(UC_ARM_REG_R0)

    def ui_task(self, n=1):
        """run the UI task n times: nv_ui_recv(0xC1, UI_BUF, -1) on the UI task's own stack"""
        addr = self.syms.get("nv_ui_recv")
        if not addr:
            raise SystemExit("syms has no nv_ui_recv")
        r = None
        self._in_ui = True
        try:
            for _ in range(n):
                r = self.call_raw(addr, [UI_MAILBOX, UI_BUF, 0xFFFFFFFF], sp=UI_STACK_TOP)
        finally:
            self._in_ui = False
        return r

    def exec_pump(self, addr, args=(), sp=None, count=40_000_000):
        sp = H.STACK_TOP if sp is None else sp
        """run a payload function; whenever it enters ui_wait, run one UI task step first"""
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, sp)
        uc.reg_write(UC_ARM_REG_LR, H.STOP_ADDR | 1)
        for i, a in enumerate(args[:4]):
            uc.reg_write(UC_ARM_REG_R0 + i, a & 0xFFFFFFFF)
        pc = addr | 1
        while True:
            try:
                uc.emu_start(pc, H.STOP_ADDR, count=count)
                return uc.reg_read(UC_ARM_REG_R0)
            except PauseUiWait:
                saved = self.paused
                self.paused = None
                self.ui_task(1)
                for reg, val in saved.items():
                    uc.reg_write(reg, val)
                self._skip_pause = 1
                pc = saved[UC_ARM_REG_PC] | 1
            except UcError as exc:                               # noqa: BLE001
                self.error = f"{type(exc).__name__}: {exc}"
                return uc.reg_read(UC_ARM_REG_R0)

    def entry(self):
        # v6_harness patches Machine.entry to write loader_status before every entry; this class
        # replaces entry(), so it must do the same or the payload's GX9S check sees bytes_read=0.
        st = getattr(self, "loader_status", (0, getattr(self, "payload_len", 0), 0, 0))
        self.uc.mem_write(0x03E9F100, struct.pack("<4I", *st))
        return self.exec_pump(H.ENTRY | 1, [0x03E9F100])

    def wrapper(self, scr=H.SCR_LCD):
        return self.exec_pump(H.WRAPPER | 1, [scr])

    # ---- queue inspection / simulated interrupt ---------------------------------------------
    def sym(self, name):
        return self.syms[name]

    def u32mem(self, addr):
        return struct.unpack("<I", bytes(self.uc.mem_read(addr, 4)))[0]

    def uim_enqueue_mem(self, fn, a0=0, a1=0, a2=0, a3=0):
        """enqueue a job the way another producer (an interrupt handler / another task) would:
        a direct, atomic, word-sized write of the slot and then the head.  Bypasses ui_call() on
        purpose -- the tests that use it are about the CONSUMER and the head/tail invariant."""
        base = self.syms["uiq"]
        seqp = self.syms["ui_seq"]
        headp = self.syms["ui_head"]
        head = self.u32mem(headp)
        seq = (self.u32mem(seqp) % 0x7FFFFFFF) + 1
        self.uc.mem_write(seqp, struct.pack("<I", seq))
        e = base + (head & 7) * UI_JOB_SZ
        self.uc.mem_write(e, struct.pack("<5I", fn, a0, a1, a2, a3))
        self.uc.mem_write(e + 0x14, struct.pack("<II", seq, 0))
        self.uc.mem_write(headp, struct.pack("<I", head + 1))
        return seq

    def uim_queue_state(self):
        return (self.u32mem(self.syms["ui_head"]), self.u32mem(self.syms["ui_tail"]))


def boot_ui(payload, cfg, syms, **kw) -> UiMachine:
    """boot with the UI-task pump on (for UITEST=1 and for UIQ=1 commits)"""
    m = UiMachine(payload, cfg, syms=syms, **kw)
    T.write_key(m, 0)
    m.pump_enabled = True
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def boot_plain_ui(payload, cfg, syms, **kw) -> UiMachine:
    """boot without the pump (UIHOOK=0/UITEST=0 or the timeout cases)"""
    m = UiMachine(payload, cfg, syms=syms, **kw)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m
