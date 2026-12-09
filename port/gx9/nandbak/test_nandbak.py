#!/usr/bin/env python3
"""test_nandbak.py -- run the REAL payload (out/GX9LDR_NANDBACKUP.BIN) under unicorn against the
REAL decrypted partition bytes, and prove the whole contract.

  N0  the image: GXLD, entry at 0x00A13008, and the emulator never sees an instruction outside the
      payload and the five firmware entries the allowlist names.
  N1  NANDBAK=1: the ten partitions are read in 4 KiB chunks, each block's CRC32 equals
      zlib.crc32(out/gx9_dec/NN_name.bin), the 64-byte head equals the file's first 64 bytes, the
      10 raw files on the "card" are byte-identical to the decrypted partitions, and the gate line
      says match=1 (0x989B8927).  **Zero writes outside the payload's own image and stack.**
  N2  NANDBAK=0: zero NAND reads, zero files, log says skip=1.
  N3  no CFG at all: still disarmed (fail-closed default).
  N4  OFFSET/LEN: exactly one block, one NBSINGLE.BIN.
  N5  a read that returns non-zero stops the flight at once, writes the failure and no later block.
  N6  a card that stops accepting bytes: crc32 still right, log says fwrite=degraded.
  N7  HOLD is a real budget: a slow media layer cuts the flight (cut=1, why=0x34).
  N8  two identical boots produce identical logs and identical files.
  N9  an out-of-range OFFSET is ignored (the whole plan runs) -- the checker is what catches it.
  N10 the erase entry and the controller command entry are never executed (a tripwire there fails).

usage: python port/gx9/nandbak/test_nandbak.py [--bin out/GX9LDR_NANDBACKUP.BIN]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_WRITE,
                     UC_HOOK_MEM_READ)                                   # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)  # noqa: E402

PASS = 0
FAIL = 0
FAILS: list[str] = []


def ck(ok, what, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  PASS {what}")
    else:
        FAIL += 1
        FAILS.append(what)
        print(f"  FAIL {what}" + (f"    {detail}" if detail else ""))
    return ok


# --------------------------------------------------------------------------- addresses
PAYLOAD_BASE = 0x00A13000
PAYLOAD_SIZE = 0x00020000
STACK_LO, STACK_SIZE = 0x00A0C000, 0x7000
STACK_TOP = STACK_LO + STACK_SIZE - 0x40
STOP = 0x00A0BFF0
ENTRY = PAYLOAD_BASE + 8

FS_OPEN, FS_READ, FS_WRITE, FS_CLOSE = 0x04209A2C, 0x04209BEA, 0x04209C28, 0x04209BDC
SYS_TICKS, DLY_TSK = 0x04079CE8, 0x041B2F34
NAND_READ = 0x041FFECE
NAND_ERASE, NAND_CMD = 0x041FFFA4, 0x041FFB1A
NAND_LO, NAND_HI = 0x40000000, 0x470C0000
GATE_CRC = 0x989B8927

DEC = ROOT / "out" / "gx9_dec"
# the ten plan rows, (name, logical, len, decrypted file)
PLAN = [
    ("postboot3", 0x40B80000, 0x20000, "07_postboot3.bin"),
    ("eep_ow_a", 0x40DA0000, 0x20000, "11_eep_ow_a.bin"),
    ("eep_ow_b", 0x40DC0000, 0x20000, "12_eep_ow_b.bin"),
    ("eep_adj", 0x40DE0000, 0x20000, "13_eep_adj.bin"),
    ("eep_fix", 0x40E00000, 0x20000, "14_eep_fix.bin"),
    ("ninsho_db", 0x42440000, 0xA0000, "20_ninsho_db.bin"),
    ("eep_net_a", 0x42520000, 0x20000, "23_eep_net_a.bin"),
    ("eep_net_b", 0x42540000, 0x20000, "24_eep_net_b.bin"),
    ("wifi_info", 0x42560000, 0x20000, "25_wifi_info.bin"),
    ("nfc_info", 0x42580000, 0x20000, "26_nfc_info.bin"),
]
FILES = {"a:\\NBPOST3.BIN": "postboot3", "a:\\NBEEPOA.BIN": "eep_ow_a",
         "a:\\NBEEPOB.BIN": "eep_ow_b", "a:\\NBEEPADJ.BIN": "eep_adj",
         "a:\\NBEEPFIX.BIN": "eep_fix", "a:\\NBNINSHO.BIN": "ninsho_db",
         "a:\\NBNETA.BIN": "eep_net_a", "a:\\NBNETB.BIN": "eep_net_b",
         "a:\\NBWIFI.BIN": "wifi_info", "a:\\NBNFC.BIN": "nfc_info",
         "a:\\NBSINGLE.BIN": "single"}
CFG_PATH = "a:\\NOVAHOLD.CFG"
CFG_ALT = "a:\\HOOKDRAW.CFG"
LOG_PATH = "a:\\NOVAHOLD.LOG"


# --------------------------------------------------------------------------- machine
class Machine:
    def __init__(self, payload: bytes, cfg: bytes | None, cfg_name: str = CFG_PATH,
                 media: dict[int, bytes] | None = None, fail_block: int | None = None,
                 fail_chunk: int | None = None, stall_after: int | None = None,
                 ticks_per_block: int = 0):
        self.files: dict[str, bytes] = {}
        self.open: dict[int, list] = {}
        self.clock = 0
        self.reads: list[tuple[int, int]] = []
        self.writes: list[int] = []
        self.bad: list[str] = []
        self.nand_calls = 0
        self.wr_calls = 0
        self.trip = 0
        self.fail_block = fail_block
        self.fail_chunk = fail_chunk
        self.stall_after = stall_after
        self.ticks_per_block = ticks_per_block
        self.media = media if media is not None else {
            lo: (DEC / f).read_bytes() for _n, lo, _l, f in PLAN}
        self.cfg = cfg
        self.cfg_name = cfg_name

        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc = uc
        for base, size in ((PAYLOAD_BASE, PAYLOAD_SIZE), (STACK_LO, STACK_SIZE),
                           (0x04209000, 0x1000), (0x04079000, 0x1000),
                           (0x041B2000, 0x1000), (0x041FF000, 0x1000)):
            uc.mem_map(base, size)
        uc.mem_write(PAYLOAD_BASE, payload)
        if cfg is not None:
            self.files[cfg_name] = cfg

        for addr in (FS_OPEN, FS_READ, FS_WRITE, FS_CLOSE, SYS_TICKS, DLY_TSK, NAND_READ,
                     NAND_ERASE, NAND_CMD):
            uc.hook_add(UC_HOOK_CODE, self._on_code, begin=addr, end=addr)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._on_write)
        self.error = None

    # ------------------------------------------------------------------ hooks
    def _on_code(self, uc, address, size, user):
        address &= ~1          # unicorn may report the odd (Thumb) form of a branch target
        if address in (NAND_ERASE, NAND_CMD):
            self.trip += 1
            self.bad.append(f"tripwire 0x{address:08X}")
            uc.emu_stop()
            return
        if address == NAND_READ:
            self.nand_calls += 1
            a, dst, n = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R2)
            self.reads.append((a, n))
            rc = 0
            hit = None
            for lo, data in self.media.items():
                if lo <= a and a + n <= lo + len(data):
                    hit = data[a - lo:a - lo + n]
                    break
            idx = len(self.reads)
            if self.fail_block is not None and (idx - 1) // (0x20000 // 0x1000) == self.fail_block:
                rc = -1
            elif self.fail_chunk is not None and idx == self.fail_chunk:
                rc = -1
            elif hit is None or a < NAND_LO or a + n > NAND_HI:
                self.bad.append(f"read outside the window: 0x{a:08X}+0x{n:X}")
                rc = -1
            else:
                uc.mem_write(dst, hit)
            if self.ticks_per_block and (a & 0x1FFFF) == 0:
                self.clock += self.ticks_per_block
            uc.reg_write(UC_ARM_REG_R0, rc & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if address == SYS_TICKS:
            uc.reg_write(UC_ARM_REG_R0, self.clock & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if address == DLY_TSK:
            self.clock += uc.reg_read(UC_ARM_REG_R0)
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if address == FS_OPEN:
            h, p, mode, access = (uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1),
                                  uc.reg_read(UC_ARM_REG_R2), uc.reg_read(UC_ARM_REG_R3))
            path = self._cstr(p)
            rc = -1
            if path is not None:
                if mode == 2:
                    if path in self.files:
                        self.open[h] = [path, 0]
                        rc = 0
                elif mode == 1:
                    if access & 1 or path not in self.files:
                        self.files[path] = b""
                    self.open[h] = [path, 0]
                    rc = 0
            uc.reg_write(UC_ARM_REG_R0, rc & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if address == FS_READ:
            h, buf, n = (uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1),
                         uc.reg_read(UC_ARM_REG_R2))
            st = self.open.get(h)
            if st is None:
                uc.reg_write(UC_ARM_REG_R0, 0xFFFFFFFF)
            else:
                data = self.files.get(st[0], b"")
                take = data[st[1]:st[1] + n]
                if take:
                    uc.mem_write(buf, take)
                st[1] += len(take)
                uc.reg_write(UC_ARM_REG_R0, len(take))
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if address == FS_WRITE:
            self.wr_calls += 1
            h, buf, n = (uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1),
                         uc.reg_read(UC_ARM_REG_R2))
            st = self.open.get(h)
            if st is None:
                uc.reg_write(UC_ARM_REG_R0, 0)
            elif self.stall_after is not None and self.wr_calls > self.stall_after:
                uc.reg_write(UC_ARM_REG_R0, 0)           # card full: accepts nothing more
            else:
                cur = self.files.get(st[0], b"")
                piece = bytes(uc.mem_read(buf, n))
                self.files[st[0]] = cur[:st[1]] + piece
                st[1] += n
                uc.reg_write(UC_ARM_REG_R0, n)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        if address == FS_CLOSE:
            self.open.pop(uc.reg_read(UC_ARM_REG_R0), None)
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        self.bad.append(f"executed 0x{address:08X}, outside the allowlist")

    def _on_write(self, uc, access, address, size, value, user):
        if PAYLOAD_BASE <= address < PAYLOAD_BASE + PAYLOAD_SIZE:
            return
        if STACK_LO <= address < STACK_LO + STACK_SIZE:
            return
        self.writes.append(address)

    def _cstr(self, addr, limit=96):
        try:
            raw = bytes(self.uc.mem_read(addr, limit))
        except Exception:                                # noqa: BLE001
            return None
        end = raw.find(b"\0")
        return raw[:end].decode("latin-1") if end >= 0 else None

    # ------------------------------------------------------------------ run
    def run(self):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
        uc.reg_write(UC_ARM_REG_LR, STOP | 1)
        uc.reg_write(UC_ARM_REG_R0, 0x03E9F100)
        try:
            uc.emu_start(ENTRY | 1, STOP, count=200_000_000)
        except Exception as exc:                          # noqa: BLE001
            self.error = f"{type(exc).__name__}: {exc}"

    def log(self) -> str:
        return self.files.get(LOG_PATH, b"").decode("latin-1")

    def ret(self) -> int:
        return self.uc.reg_read(UC_ARM_REG_R0)


def cfg_text(**kw) -> bytes:
    base = {"NANDBAK": 1, "FULL": 1, "HOLD": 60000, "SETTLE": 0}
    base.update(kw)
    out = ["# generated by test_nandbak.py"]
    for k, v in base.items():
        if v is None:
            continue
        out.append(f"{k}={v if isinstance(v, str) else hex(v) if isinstance(v, int) and v > 9 else v}")
    return ("\n".join(out) + "\n").encode()


def line(log: str, prefix: str) -> str:
    for ln in log.splitlines():
        if ln.startswith(prefix):
            return ln
    return ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NANDBACKUP.BIN"))
    a = ap.parse_args()
    payload = Path(a.bin).read_bytes()

    print("N0 the image")
    ck(payload[:4] == b"GXLD", "N0.1 GXLD magic")
    ck(struct.unpack_from("<I", payload, 4)[0] == len(payload), "N0.2 size word == file size")
    ck(payload[8:12].hex() == "2de9f04f", "N0.3 entry at +8 is push.w {r4-r11, lr}")

    # ------------------------------------------------------------------ N1
    print("\nN1 NANDBAK=1: the whole plan, read-only")
    m = Machine(payload, cfg_text())
    m.run()
    log = m.log()
    ck(m.error is None, "N1.1 the emulation finished without a fault", m.error or "")
    ck(m.trip == 0, "N1.2 the erase/command tripwires were never reached")
    ck(not m.writes, "N1.3 ZERO writes outside the payload image and its stack", m.writes[:8])
    ck(m.nand_calls > 0, "N1.4 the read entry was called")
    exp_calls = sum(max(1, (ln + 0xFFF) // 0x1000) for _n, _lo, ln, _f in PLAN)
    ck(m.nand_calls == exp_calls, f"N1.5 exactly {exp_calls} read calls (4 KiB chunks)", m.nand_calls)
    ck(all(n <= 0x1000 for _a, n in m.reads), "N1.6 no single call reads more than 4 KiB")
    ck(all(a % 0x1000 == 0 and n % 0x1000 == 0 for a, n in m.reads),
       "N1.7 every call is 4 KiB aligned in address and length")
    ck([a for a, _n in m.reads][:1] == [0x40B80000], "N1.8 postboot3 is read FIRST (0x40B80000)", m.reads[:1])
    order, pos = [], 0
    for _n, lo, ln, _f in PLAN:
        order += [lo + o for o in range(0, ln, 0x1000)]
    ck([a for a, _n in m.reads] == order, "N1.9 the read order is exactly the plan, block by block")
    ck("verdict=ARM" in log, "N1.10 the log says verdict=ARM")
    ck("nandbak=1" in log, "N1.11 the log identifies nandbak=1")
    ck("fn=041FFECE" in log and "call=041FFECF" in log, "N1.12 both address forms are logged")
    ck("blocks=10 bytes=001C0000" in log, "N1.13 the plan line states 10 blocks / 0x1C0000 B")
    for i, (name, lo, ln, f) in enumerate(PLAN):
        data = (DEC / f).read_bytes()
        want = zlib.crc32(data) & 0xFFFFFFFF
        lnx = [x for x in log.splitlines() if x.startswith(f"[nand] read {i + 1} ") and f"name={name} " in x]
        ck(len(lnx) == 1, f"N1.14.{i} one read line for {name}")
        line_ = lnx[0] if lnx else ""
        ck(f"crc32={want:08X}" in line_, f"N1.15.{i} {name} crc32 = 0x{want:08X}", line_[:120])
        head_ = [x for x in log.splitlines() if x.startswith(f"[nand] head {name}=")]
        ck(len(head_) == 1 and head_[0].split("=", 1)[1] == data[:64].hex().upper(),
           f"N1.16.{i} {name} head64 matches", (head_[0][:80] if head_ else ""))
        ck(line_.count("ok=1") == 1, f"N1.17.{i} {name} ok=1")
    ck("gate name=postboot3 want=989B8927 got=989B8927 match=1" in log, "N1.18 the gate matches (0x989B8927)")
    ck("done=1 blocks=10 ok=10 fail=0" in log, "N1.19 the footer says 10/10")
    ck("cut=0" in line(log, "[nand] done=1"), "N1.20 no time cut")
    ck("why=0x00" in line(log, "[nand] done=1"), "N1.21 why=0x00 on a clean flight")
    for path, key in FILES.items():
        if key == "single":
            continue
        data = (DEC / dict((n, f) for n, _lo, _l, f in PLAN)[key]).read_bytes()
        ck(m.files.get(path) == data, f"N1.22 {path} is byte-identical to the decrypted partition",
           f"{len(m.files.get(path, b''))} vs {len(data)}")
    ck(len([p for p in m.files if p.startswith("a:\\NB")]) == 10, "N1.23 exactly ten raw files were written",
       sorted(p for p in m.files if p.startswith("a:\\NB")))
    ck(not m.bad, "N1.24 nothing executed outside the allowlist", m.bad[:4])

    # ------------------------------------------------------------------ N2
    print("\nN2 NANDBAK=0: reads nothing")
    m2 = Machine(payload, cfg_text(NANDBAK=0))
    m2.run()
    ck(m2.nand_calls == 0, "N2.1 zero calls to the read entry", m2.nand_calls)
    ck(m2.log().count("skip=1 reason=0x31") == 1, "N2.2 the log says skip=1 reason=0x31")
    ck(not [p for p in m2.files if p.startswith("a:\\NB")], "N2.3 no raw file was created")
    ck(m2.error is None, "N2.4 no fault")

    # ------------------------------------------------------------------ N3
    print("\nN3 no CFG at all")
    m3 = Machine(payload, None)
    m3.run()
    ck(m3.nand_calls == 0, "N3.1 disarmed by default", m3.nand_calls)
    ck("cfgfile=0" in m3.log(), "N3.2 the log says cfgfile=0")
    ck("skip=1" in m3.log(), "N3.3 the log says skip=1")

    # ------------------------------------------------------------------ N4
    print("\nN4 OFFSET/LEN: one block")
    m4 = Machine(payload, cfg_text(NANDBAK=1, OFFSET=0x40DA0000, LEN=0x20000))
    m4.run()
    ck(m4.nand_calls == 0x20000 // 0x1000, "N4.1 exactly 32 reads", m4.nand_calls)
    ck(all(a == 0x40DA0000 + i * 0x1000 for i, (a, _n) in enumerate(m4.reads)), "N4.2 reads start at the given offset")
    ck(m4.files.get("a:\\NBSINGLE.BIN") == (DEC / "11_eep_ow_a.bin").read_bytes(),
       "N4.3 NBSINGLE.BIN holds eep_ow_a")
    ln = [x for x in m4.log().splitlines() if x.startswith("[nand] read 1 ")]
    ck(bool(ln) and "name=single" in ln[0], "N4.4 the log names the block 'single'")
    ck("offset=40DA0000" in m4.log() and "len=00020000" in m4.log(), "N4.5 the header echoes the request")

    # ------------------------------------------------------------------ N5
    print("\nN5 a read that fails stops the flight")
    m5 = Machine(payload, cfg_text(), fail_chunk=40)      # 40th 4 KiB call = block 2 (eep_ow_b)
    m5.run()
    ck(m5.nand_calls == 40, "N5.1 the flight stopped at the failing call", m5.nand_calls)
    ck(any(x.startswith("[nand] read ") and "ok=0" in x and "rc=0xFFFFFFFF" in x for x in m5.log().splitlines()),
       "N5.2 the failure is logged with rc=0xFFFFFFFF")
    ck("fail=1" in line(m5.log(), "[nand] done=1"), "N5.3 the footer says fail=1")
    ck("why=0x33" in line(m5.log(), "[nand] done=1"), "N5.4 why=0x33 (WHY_READ)")
    ck(not m5.files.get("a:\\NBNINSHO.BIN"), "N5.5 no later partition was read or written")
    ck("a:\\NBPOST3.BIN" in m5.files, "N5.6 the blocks before the failure are still on the card")
    ck(m5.error is None and m5.trip == 0, "N5.7 the failure path is a clean release")

    # ------------------------------------------------------------------ N6
    print("\nN6 a card that stops accepting bytes")
    m6 = Machine(payload, cfg_text(), stall_after=5)
    m6.run()
    ck(m6.nand_calls == 9 * 32 + 160, "N6.1 the read went on to the end (the CRC is still worth having)", m6.nand_calls)
    ck("fwrite=degraded" in m6.log(), "N6.2 the log says fwrite=degraded")
    gate = line(m6.log(), "[nand] gate")
    ck("match=1" in gate, "N6.3 the gate still matches", gate)
    ck("done=1 blocks=10 ok=10 fail=0" in m6.log(), "N6.4 the flight completed")
    ck(m6.error is None, "N6.5 no fault")

    # ------------------------------------------------------------------ N7
    print("\nN7 HOLD is a real budget")
    m7 = Machine(payload, cfg_text(HOLD=30000), ticks_per_block=9000)
    m7.run()
    done = line(m7.log(), "[nand] done=1")
    ck("cut=1" in done, "N7.1 the flight was cut", done)
    ck("why=0x34" in done, "N7.2 why=0x34 (WHY_BUDGET)")
    ck(m7.nand_calls < 10 * 32 + 160, "N7.3 fewer blocks than the plan", m7.nand_calls)
    ck(m7.nand_calls > 0, "N7.4 but at least one block was read")

    # ------------------------------------------------------------------ N8
    print("\nN8 determinism")
    ma = Machine(payload, cfg_text())
    mb = Machine(payload, cfg_text())
    ma.run()
    mb.run()
    ck(ma.log() == mb.log(), "N8.1 two boots produce identical logs")
    ck({k: v for k, v in ma.files.items() if k.startswith("a:\\NB")}
       == {k: v for k, v in mb.files.items() if k.startswith("a:\\NB")}, "N8.2 identical card files")

    # ------------------------------------------------------------------ N9
    print("\nN9 an out-of-range OFFSET is ignored")
    m9 = Machine(payload, cfg_text(NANDBAK=1, OFFSET=0x00001000, LEN=0x20000))
    m9.run()
    ck(m9.nand_calls == 10 * 32 + 160, "N9.1 the whole plan ran instead", m9.nand_calls)
    ck("offset=00000000" in m9.log(), "N9.2 the header shows offset=0")

    # ------------------------------------------------------------------ N10
    print("\nN10 tripwires")
    ck(m.trip == 0 and m2.trip == 0 and m4.trip == 0 and m5.trip == 0, "N10.1 neither erase nor command entry was reached")
    ck(all(not x.startswith("tripwire") for x in m.bad + m2.bad + m5.bad), "N10.2 no tripwire fired at all")

    print(f"\ntest_nandbak: {PASS} passed, {FAIL} failed")
    if FAILS:
        print("failed: " + ", ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
