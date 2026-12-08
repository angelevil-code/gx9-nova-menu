#!/usr/bin/env python3
"""usb_read -- minimal, read-only reader for the Panasonic Lumix service interface.

Written for the GX9 key recovery, after the protocol published by
flickering-star/lumix-firmware-research (GX9 native dispatcher) and the
read-only tool in gavenomix/lumix-gx8-usb-service, then cross-checked line by
line against HNGSeries/lumix-g97-reverse (2026-11-18).  The comparison table
and every "verified / not verified" claim live in reports/proto-adopt.md.

Read opcodes in this file (all six are read-only):

    0x5C  absolute 1 KiB block read       GX9: verified here + by lfr
    0x48  absolute halfword/word read     GX9: verified here (0x0634fcd4)
    0x38  stored-bank word read           GX9: REJECTS area 0x20 (status 03,
                                          reproduced by lfr emulation); kept
                                          only as a cross-check
    0x9B  absolute halfword read          lfr verified on GX9; NOT verified by us
    0x75  RAM-relative halfword read      lfr verified on GX9; NOT verified by us
    0x35  settings-shadow word read       lfr verified on GX9; NOT verified by us

The three "NOT verified by us" opcodes were built from the published frame
format and checked offline only (--selftest: length, checksum, operand
position, allow-list, deny-list).  Do not describe them as tested.

Two address views are in play (reports/gx9-target-fields.md section 1):

    link / runtime  = the address the firmware itself computes, e.g. 0x0634fcd4
    service         = link + 0x80000000, e.g. 0x8634fcd4

0x48 takes a link address (that is how 0x0634fcd4 was measured on real
hardware).  0x5C / 0x9B / 0x75 take service addresses.  0x75 can only address
an even service address: index n reads 0x80000000 + 2n, i.e. service
0x80000000 + L for a link address L, so the index for a link address is simply
L / 2 -- that is what --ram-word-at-link computes for you.

Opcode 0x9C (the write), 0x70 (froze a real camera) and address 0x40000000
(froze a real camera) are refused by name, and every frame is re-checked
(length, header, per-opcode operand shape, address window, checksum)
immediately before the bulk OUT.  There is no reset, no retry, no
configuration change.

Default is a dry run: frames are printed and NOT sent.  Add --send to talk to
the camera.

Typical use
-----------
    # 0) offline self-check, no camera needed
    python port/gx9/usb_read.py --selftest

    # 1) does the service interface dispatch at all? (reads no memory)
    python port/gx9/usb_read.py --probe --send

    # 2) read the 1 KiB block that holds the content key (1.5.1: key at block +0x2c4;
    #    the older "+0x284" offset is 16 zeros on this body -- see reports/gx9-key-runbook.md)
    python port/gx9/usb_read.py --block 0x84750000 --out out/gx9_block.bin --send

    # 3) extract and verify the key
    python port/gx9/key_from_block.py out/gx9_block.bin

    # 4) one halfword through a read opcode, printed as a frame only
    python port/gx9/usb_read.py --word 0x80208000          # 0x9B, expect fe 2b
    python port/gx9/usb_read.py --ram-word-at-link 0x0634fcd4   # 0x75, expect 0x04f40194

Requires: pyusb + libusb-package, and WinUSB bound to 04da:2370 (Zadig, once).
"""
from __future__ import annotations

import argparse
import os
import sys
import time

VID, PID = 0x04DA, 0x2370
EP_OUT, EP_IN = 0x01, 0x82
TIMEOUT_MS = 1500
SETTLE_S = 0.1

# Frame classes -> total frame bytes.  Class 0x01 is the only long frame this
# tool ever builds; the rest of the table is here so replies can be sanity
# checked, and so nobody has to guess.  Source: GX9 native size lookup
# 0x053fbf22 (lfr) == HNGSeries/lumix-g97-reverse CLASS_LEN, identical.
FRAME_LEN_BY_CLASS = {0x08: 16, 0x01: 1030, 0x02: 32774, 0x03: 8198,
                      0x04: 4102, 0x05: 106, 0x10: 262}

REQUEST_KIND = 0x08
BLOCK_KIND = 0x01
BLOCK_REPLY_STATUS = 0x05
BLOCK_FRAME_LEN = 1030
BLOCK_DATA_LEN = 1024
BLOCK_ADDR_LIMIT = 0xFFFFFC00
SHORT_FRAME_LEN = 16

# 0x38 (identify) still uses the GX8 tool's selector; GX9 answers area 0x20
# with a status-03 error (reports/info-scout.md section 4.1), so this path only
# exists to be able to reproduce that answer.
IDENTIFY_AREA = 0x20
IDENTIFY_FIRST, IDENTIFY_LAST = 0x3F80, 0x3F8F

# 0x35 settings-shadow reader: selectors proven on real GX9 by lfr are 0x10
# and 0x20.  Any other selector is refused (unknown bank = unknown effect).
SETTINGS_SELECTORS = (0x10, 0x20)

# 0x75 RAM-relative reader: service address = 0x80000000 + 2*index.  The GX9
# carries 1 GiB of LP-DDR2 in the service window 0x80000000..0xBFFFFFFF, so an
# index beyond that window is refused rather than sent.  This also makes
# 0x40000000 unreachable by construction.
RAM_SERVICE_BASE = 0x80000000
RAM_SERVICE_END = 0xC0000000
RAM_REL_MAX_INDEX = (RAM_SERVICE_END - RAM_SERVICE_BASE) // 2 - 1

READ_OPCODES = frozenset({0x35, 0x38, 0x48, 0x5C, 0x75, 0x9B})
OPCODE_LABEL = {
    0x35: "0x35 settings-shadow word read (unverified here)",
    0x38: "0x38 stored-bank word read (area 0x20; GX9 answers status 03)",
    0x48: "0x48 absolute halfword/word read",
    0x5C: "0x5C absolute 1 KiB block read",
    0x75: "0x75 RAM-relative halfword read (unverified here)",
    0x9B: "0x9B absolute halfword read (unverified here)",
}

WORD_REPLY_OPCODE = 0x49       # 0x48 reply
SHORT_REPLY_OPCODE = 0x36      # 0x9B / 0x75 / 0x35 reply
ERROR_REPLY_OPCODE = 0x01      # e.g. 0800ff010300... status 03


class Refused(SystemExit):
    pass


# ----------------------------------------------------------------- frames
def frame_checksum(frame: bytes) -> int:
    """Sum of every byte except byte[0] and the last two, low 8 bits."""
    return sum(frame[1:-2]) & 0xFF


def _short_frame(op: int, operands: bytes = b"") -> bytearray:
    """16-byte class-8 request: 08 00 ff <op> <operands> .. <sum> 00."""
    if len(operands) > 10:
        raise ValueError("operands do not fit a 16-byte class-8 frame")
    f = bytearray(SHORT_FRAME_LEN)
    f[0], f[1], f[2], f[3] = REQUEST_KIND, 0x00, 0xFF, op
    f[4:4 + len(operands)] = operands
    f[14] = frame_checksum(f)
    f[15] = 0x00
    return f


def build_block_read(addr: int) -> bytes:
    if addr % 1024 or not 0 <= addr < BLOCK_ADDR_LIMIT:
        raise ValueError(f"addr {addr:#x} must be 1024-aligned and < {BLOCK_ADDR_LIMIT:#x}")
    f = bytearray(BLOCK_FRAME_LEN)
    f[0], f[1], f[2], f[3] = BLOCK_KIND, 0x00, 0xFF, 0x5C
    f[4:8] = (addr).to_bytes(4, "little")
    f[8:12] = (addr + BLOCK_DATA_LEN).to_bytes(4, "little")
    f[1028] = frame_checksum(f)
    f[1029] = 0x00
    return bytes(f)


def build_block_probe_zero() -> bytes:
    """start == end == 0: a valid 0x5C request that reads no memory."""
    f = bytearray(BLOCK_FRAME_LEN)
    f[0], f[1], f[2], f[3] = BLOCK_KIND, 0x00, 0xFF, 0x5C
    f[1028] = frame_checksum(f)
    f[1029] = 0x00
    return bytes(f)


def build_settings_word_read(index: int) -> bytes:
    if not IDENTIFY_FIRST <= index <= IDENTIFY_LAST:
        raise ValueError("identify index outside range")
    f = bytearray(16)
    f[0], f[1], f[2], f[3] = REQUEST_KIND, 0x00, 0xFF, 0x38
    f[4] = index & 0xFF
    f[5] = (index >> 8) & 0xFF
    f[6] = IDENTIFY_AREA
    f[14] = frame_checksum(f)
    f[15] = 0x00
    return bytes(f)


def build_settings_shadow_read(index: int, selector: int = 0x10) -> bytes:
    """0x35 -- read one word from the settings RAM shadow (read-only).

    Layout (lfr GX9 wire evidence; identical in the G97 write-up):
        [4:6] = u16 LE word index, [6] = selector (0x10 or 0x20), [14] = sum.
    Reply: class 0x08, opcode 0x36, two data bytes at [4:6].
    NOT verified on our camera; 0x35 is the working replacement for the 0x38
    area-0x20 request that GX9 answers with an error.
    """
    if selector not in SETTINGS_SELECTORS:
        raise ValueError(f"selector {selector:#04x} not in {[hex(s) for s in SETTINGS_SELECTORS]}")
    if not 0 <= index <= 0xFFFF:
        raise ValueError("0x35 index must be u16")
    return bytes(_short_frame(0x35, index.to_bytes(2, "little") + bytes([selector])))


def build_absolute_halfword_read(addr: int) -> bytes:
    """0x9B -- absolute two-byte read at a service address (read-only).

    Layout: [4:8] = u32 LE byte address.  Reply: class 0x08, opcode 0x36,
    two data bytes at [4:6].  lfr read 0x80208000 -> fe2b on GX9; we have not.
    """
    if not 0 <= addr <= 0xFFFFFFFE:
        raise ValueError("address out of range")
    return bytes(_short_frame(0x9B, addr.to_bytes(4, "little")))


def ram_relative_index_for_link(link_addr: int) -> int:
    """link/runtime address -> 0x75 word index.

    0x75 reads service 0x80000000 + 2*index, and service = link + 0x80000000,
    so 2*index = link: the index of a link address is link/2.
    """
    if link_addr % 2:
        raise ValueError(f"link address {link_addr:#x} is odd; 0x75 only reads halfword cells")
    if link_addr + RAM_SERVICE_BASE >= RAM_SERVICE_END:
        raise ValueError(f"link address {link_addr:#x} maps outside the 1 GiB RAM window")
    return link_addr // 2


def build_ram_relative_read(index: int) -> bytes:
    """0x75 -- RAM-relative two-byte read: service address 0x80000000 + 2*index.

    Layout: [4:8] = u32 LE word index, [8:13] zero.  Reply: class 0x08,
    opcode 0x36, two data bytes at [4:6].  lfr checked nine indices on GX9
    (0..7 and 0x104000) against fresh block reads; we have not sent 0x75 yet.
    """
    if not 0 <= index <= RAM_REL_MAX_INDEX:
        raise ValueError(
            f"0x75 index {index:#x} outside 0..{RAM_REL_MAX_INDEX:#x} "
            f"(service window {RAM_SERVICE_BASE:#x}..{RAM_SERVICE_END:#x})")
    return bytes(_short_frame(0x75, index.to_bytes(4, "little")))


# Opcodes observed to FREEZE real hardware (reports/info-scout.md section 4).
# This tool must never emit them, and must refuse any frame that contains them.
DENY_OPCODES = {
    0x70: "freezes the camera (field report, never retry)",
    0x9C: "write opcode - this tool is read-only",
}
DENY_ADDRS = {
    0x40000000: "writing/reading this address froze the camera (never retry)",
}


def build_word_read(addr: int, wide: bool = False) -> bytes:
    """16-byte read of one u16/u32 cell via opcode 0x48 (read-only).

    Protocol taken from the published DC-G9 RAM tool (info/g9/g9_ram_tool.c):
      req[0]=0x08 req[1]=0 req[2]=0xff req[3]=0x48 req[4]=is_write req[5]=is_u32
      req[6:10]=address little-endian req[14]=checksum req[15]=0
    The reply echoes 0x08/0xff, carries opcode 0x49 in byte 3, the width in
    byte 4, and the value in bytes 5..8.  The address is a LINK/runtime address
    (0x0634fcd4 was measured on our camera), not a 0x80000000 service address.
    """
    if not 0 <= addr <= 0xFFFFFFFF:
        raise ValueError("address out of range")
    f = bytearray(16)
    f[0], f[1], f[2], f[3] = REQUEST_KIND, 0x00, 0xFF, 0x48
    f[4] = 0x00                     # read
    f[5] = 0x01 if wide else 0x00
    f[6:10] = addr.to_bytes(4, "little")
    f[14] = frame_checksum(f)
    f[15] = 0x00
    return bytes(f)


def validate_word_reply(reply: bytes, wide: bool = False) -> tuple[list, int]:
    """Return (problems, value) for an 0x48 reply."""
    problems = []
    if len(reply) != 16:
        return ["short reply"], 0
    if reply[0] != REQUEST_KIND or reply[2] != 0xFF or reply[3] != WORD_REPLY_OPCODE:
        problems.append(f"framing {reply[0]:#04x}/{reply[2]:#04x}/{reply[3]:#04x}")
    if reply[14] != frame_checksum(reply) or reply[15] != 0x00:
        problems.append("checksum/terminator")
    if reply[4] != (1 if wide else 0):
        problems.append(f"width byte {reply[4]}")
    value = reply[5] | (reply[6] << 8)
    if wide:
        value |= (reply[7] << 16) | (reply[8] << 24)
    return problems, value


def validate_short_reply(reply: bytes) -> tuple[list, int | None]:
    """Return (problems, value) for an 0x9B / 0x75 / 0x35 reply (opcode 0x36).

    A camera that rejects the request answers with opcode 0x01 and a status
    byte at [4] (0x38/area 0x20 gives 03), which is reported as a problem
    rather than as data.
    """
    problems = []
    if len(reply) != SHORT_FRAME_LEN:
        return [f"length {len(reply)} != {SHORT_FRAME_LEN}"], None
    if reply[0] != REQUEST_KIND:
        problems.append(f"class {reply[0]:#04x} != 0x08")
    if reply[2] != 0xFF:
        problems.append(f"complement {reply[2]:#04x} != 0xff")
    if reply[14] != frame_checksum(reply):
        problems.append("checksum mismatch")
    if reply[15] != 0x00:
        problems.append("terminator")
    if reply[3] == ERROR_REPLY_OPCODE:
        problems.append(f"camera rejected the request, status {reply[4]:#04x}")
        return problems, None
    if reply[3] != SHORT_REPLY_OPCODE:
        problems.append(f"reply opcode {reply[3]:#04x} != 0x36")
        return problems, None
    return problems, reply[4] | (reply[5] << 8)


def target_address(frame: bytes) -> int | None:
    """The memory address a frame would touch, when it has one."""
    if len(frame) < 4:
        return None
    op = frame[3]
    if op == 0x48 and len(frame) >= 10:
        return int.from_bytes(frame[6:10], "little")
    if op in (0x9B, 0x5C) and len(frame) >= 8:
        return int.from_bytes(frame[4:8], "little")
    if op == 0x75 and len(frame) >= 8:
        return RAM_SERVICE_BASE + 2 * int.from_bytes(frame[4:8], "little")
    return None


def assert_read_only(frame: bytes) -> None:
    if len(frame) < 4:
        raise Refused("REFUSED: frame too short")
    op = frame[3]
    if op in DENY_OPCODES:
        raise Refused(f"REFUSED: opcode {op:#04x} - {DENY_OPCODES[op]}")
    if op not in READ_OPCODES:
        raise Refused(f"REFUSED: opcode {op:#04x} is not an allow-listed read")
    if op == 0x5C:
        if len(frame) != BLOCK_FRAME_LEN:
            raise Refused("REFUSED: block frame length")
        if (frame[0], frame[1], frame[2]) != (BLOCK_KIND, 0x00, 0xFF):
            raise Refused("REFUSED: block frame header")
        start = int.from_bytes(frame[4:8], "little")
        end = int.from_bytes(frame[8:12], "little")
        if start == 0 and end == 0:
            pass                      # zero-length probe: reads nothing
        elif end != start + BLOCK_DATA_LEN or start % 1024:
            raise Refused(f"REFUSED: block window {start:#x}..{end:#x}")
        if frame[1029] != 0x00:
            raise Refused("REFUSED: block terminator")
    else:
        if len(frame) != SHORT_FRAME_LEN:
            raise Refused("REFUSED: short frame length")
        if (frame[0], frame[1], frame[2]) != (REQUEST_KIND, 0x00, 0xFF):
            raise Refused("REFUSED: short frame header")
        if frame[15] != 0x00:
            raise Refused("REFUSED: short frame terminator")
        if op == 0x48:
            # byte 4 is the read/write selector in the G9 protocol.  The write
            # opcode 0x9C is not the only way to write: 0x48 with byte4 == 1
            # and a value at [10:14] writes RAM under a read-shaped opcode.
            if frame[4] != 0x00:
                raise Refused("REFUSED: 0x48 read/write selector says WRITE")
            if frame[5] not in (0x00, 0x01):
                raise Refused("REFUSED: 0x48 width selector")
            if any(frame[10:14]):
                raise Refused("REFUSED: 0x48 write payload present")
        elif op == 0x38:
            if frame[6] != IDENTIFY_AREA:
                raise Refused("REFUSED: settings frame shape")
        elif op == 0x35:
            if frame[6] not in SETTINGS_SELECTORS:
                raise Refused(
                    f"REFUSED: 0x35 selector {frame[6]:#04x} (only 0x10/0x20 proven)")
            if any(frame[7:14]):
                raise Refused("REFUSED: 0x35 payload past the selector")
        elif op == 0x9B:
            if any(frame[8:14]):
                raise Refused("REFUSED: 0x9b payload past the address")
        elif op == 0x75:
            if any(frame[8:14]):
                raise Refused("REFUSED: 0x75 payload past the index")
            if int.from_bytes(frame[4:8], "little") > RAM_REL_MAX_INDEX:
                raise Refused(
                    f"REFUSED: 0x75 index outside {RAM_SERVICE_BASE:#x}..{RAM_SERVICE_END:#x}")
    addr = target_address(frame)
    if addr is not None and addr in DENY_ADDRS:
        raise Refused(f"REFUSED: address {addr:#x} - {DENY_ADDRS[addr]}")
    if frame[-2] != frame_checksum(frame):
        raise Refused("REFUSED: checksum")


# ----------------------------------------------------------------- self-test
def selftest(verbose: bool = True) -> int:
    """Offline proof that every frame this tool can build is well formed.

    Checks length, header, operand position, checksum, the allow/deny lists and
    the reply validators.  No camera, no USB stack.  Run with --selftest.
    """
    failures: list[str] = []
    checks = 0

    def check(cond: bool, label: str) -> None:
        nonlocal checks
        checks += 1
        if not cond:
            failures.append(label)
        elif verbose:
            print(f"  ok   {label}")

    def accept(fr: bytes, label: str) -> None:
        nonlocal checks
        checks += 1
        try:
            assert_read_only(fr)
        except (Refused, ValueError, SystemExit) as e:
            failures.append(f"{label} (was refused: {e})")
            return
        if verbose:
            print(f"  ok   {label}")

    def refuse(fn, label: str) -> None:
        nonlocal checks
        checks += 1
        try:
            fn()
        except (Refused, ValueError, SystemExit):
            if verbose:
                print(f"  ok   {label}")
            return
        failures.append(f"{label} (was NOT refused)")

    # -- 0x75: the exact request lfr published for index zero
    f75 = build_ram_relative_read(0)
    check(f75.hex() == "0800ff75000000000000000000007400",
          "0x75 index 0 == lfr capture 0800ff75000000000000000000007400")
    check(len(f75) == 16 and f75[0] == 0x08 and f75[2] == 0xFF,
          "0x75 frame is a 16-byte class-8 frame")
    check(f75[14] == 0x74 and f75[15] == 0x00, "0x75 checksum/terminator")
    check(int.from_bytes(f75[4:8], "little") == 0, "0x75 index at [4:8] LE")
    # link -> index: service = link + 0x80000000 and service = 0x80000000 + 2*index
    check(ram_relative_index_for_link(0x0634FCD4) == 0x031A7E6A,
          "0x75 index for the verified mode word link 0x0634fcd4 is 0x031a7e6a")
    check(RAM_SERVICE_BASE + 2 * ram_relative_index_for_link(0x0634FCD4) == 0x8634FCD4,
          "0x75 index 0x031a7e6a -> service 0x8634fcd4 (link + 0x80000000)")
    check(RAM_SERVICE_BASE + 2 * ram_relative_index_for_link(0x04750284) == 0x84750284,
          "0x75 index for the key block link 0x04750284 -> service 0x84750284")
    refuse(lambda: ram_relative_index_for_link(0x0634FCD5), "odd link address refused")

    # -- 0x9B
    f9b = build_absolute_halfword_read(0x80208000)
    check(len(f9b) == 16 and f9b[3] == 0x9B, "0x9b frame is 16 bytes, opcode 0x9b")
    check(int.from_bytes(f9b[4:8], "little") == 0x80208000, "0x9b address at [4:8] LE")
    check(f9b[14] == 0xBA, "0x9b @0x80208000 checksum is 0xba")
    check(f9b[14] == frame_checksum(f9b) and f9b[15] == 0, "0x9b checksum/terminator")

    # -- 0x35 (selectors 0x10 / 0x20)
    f35a = build_settings_shadow_read(0, 0x10)
    f35b = build_settings_shadow_read(0, 0x20)
    check(f35a[14] == 0x44 and f35b[14] == 0x54, "0x35 checksums 0x44 (sel 0x10) / 0x54 (sel 0x20)")
    check(f35a[4:7] == b"\x00\x00\x10", "0x35 layout [4:6]=index, [6]=selector")
    refuse(lambda: build_settings_shadow_read(0, 0x11), "0x35 selector 0x11 refused")

    # -- 0x48 / 0x5C unchanged, still well formed
    f48 = build_word_read(0x0634FCD4)
    check(len(f48) == 16 and f48[3] == 0x48 and f48[4] == 0, "0x48 read frame (byte4 == 0)")
    check(int.from_bytes(f48[6:10], "little") == 0x0634FCD4, "0x48 address at [6:10] LE")
    check(f48[14] == frame_checksum(f48), "0x48 checksum")
    f5c = build_block_read(0x84750000)
    check(len(f5c) == 1030 and f5c[:4] == b"\x01\x00\xff\x5c", "0x5c 1030-byte class-1 header")
    check(int.from_bytes(f5c[4:8], "little") == 0x84750000
          and int.from_bytes(f5c[8:12], "little") == 0x84750400, "0x5c start/end window")
    check(f5c[1028] == frame_checksum(f5c) and f5c[1029] == 0, "0x5c checksum/terminator")

    # -- everything above passes the gate
    for name, fr in (("0x5c", f5c), ("0x48", f48), ("0x38", build_settings_word_read(IDENTIFY_FIRST)),
                     ("0x9b", f9b), ("0x75", f75), ("0x35/0x10", f35a), ("0x35/0x20", f35b)):
        accept(fr, f"{name} frame accepted by assert_read_only")

    # -- red lines: names and addresses
    for op in (0x70, 0x9C):
        bad = bytearray(16)
        bad[0], bad[1], bad[2], bad[3] = 0x08, 0x00, 0xFF, op
        bad[14] = frame_checksum(bad)
        refuse(lambda bad=bytes(bad): assert_read_only(bad), f"opcode {op:#04x} refused")
    for fr, label in ((build_word_read(0x40000000), "0x48 @0x40000000"),
                      (build_absolute_halfword_read(0x40000000), "0x9b @0x40000000")):
        refuse(lambda fr=fr: assert_read_only(fr), f"{label} refused")
    check(target_address(build_ram_relative_read(RAM_REL_MAX_INDEX)) < RAM_SERVICE_END,
          "0x75 max index still inside the RAM window (0x40000000 unreachable)")

    # -- a write smuggled through the read opcode is refused
    sneaky = bytearray(build_word_read(0x0634FCD4))
    sneaky[4] = 0x01                       # is_write
    sneaky[10:12] = b"\x5a\xa5"
    sneaky[14] = frame_checksum(sneaky)
    refuse(lambda: assert_read_only(bytes(sneaky)), "0x48 with write selector refused")
    sneaky2 = bytearray(build_word_read(0x0634FCD4))
    sneaky2[10] = 0x01
    sneaky2[14] = frame_checksum(sneaky2)
    refuse(lambda: assert_read_only(bytes(sneaky2)), "0x48 with write payload refused")

    # -- tampering is caught
    bent = bytearray(f9b)
    bent[7] ^= 0x01
    refuse(lambda: assert_read_only(bytes(bent)), "0x9b with a bent address refused (checksum)")

    # -- reply validators
    good = bytearray(16)
    good[0], good[2], good[3] = 0x08, 0xFF, 0x36
    good[4], good[5] = 0x2B, 0xFE
    good[14] = frame_checksum(good)
    problems, value = validate_short_reply(bytes(good))
    check(not problems and value == 0xFE2B, "0x36 reply fe2b validates")
    bad_reply = bytearray(good)
    bad_reply[4] = 0x2C
    problems, _ = validate_short_reply(bytes(bad_reply))
    check(bool(problems), "0x36 reply with a bad checksum is rejected")
    err = bytearray(16)
    err[0], err[2], err[3], err[4] = 0x08, 0xFF, 0x01, 0x03
    err[14] = frame_checksum(err)
    problems, value = validate_short_reply(bytes(err))
    check(value is None and any("status 0x03" in p for p in problems),
          "status-03 error reply is reported as an error, not as data")

    # -- transport order / reply sizing, with a fake device (no USB stack)
    class _FakeDev:
        def __init__(self, frame, kind):
            self.ctrl, self.outs, self.frame, self.kind, self.n = [], [], frame, kind, 0
        def ctrl_transfer(self, rt, req, val, idx, data, timeout=None):
            self.ctrl.append((rt, req, val, idx)); return 0
        def write(self, ep, data, timeout=None):
            self.outs.append(bytes(data)); return len(data)
        def read(self, ep, size, timeout=None):
            self.n += 1
            return bytes([self.kind]) if self.n == 1 else self.frame

    reply16 = bytearray(16)
    reply16[0], reply16[2], reply16[3] = 0x08, 0xFF, 0x36
    reply16[4], reply16[5] = 0x2B, 0xFE
    reply16[14] = frame_checksum(reply16)
    fdev = _FakeDev(bytes(reply16), 0x08)
    frep = exchange(fdev, f9b)
    check(fdev.ctrl == [(0x40, 0, 0, 0), (0x40, 0, 0, 1), (0x40, 0, 0, 1)],
          "exchange() ctrl order: setup(0) -> OUT -> setup(1) -> 1 B -> setup(1) -> frame")
    check(fdev.outs == [f9b], "exchange() sends the frame unchanged on bulk OUT 0x01")
    check(validate_short_reply(frep)[1] == 0xFE2B, "exchange() reassembles a 16-byte 0x36 reply")
    blk = bytearray(BLOCK_FRAME_LEN)
    blk[0], blk[1], blk[2], blk[3] = BLOCK_KIND, 0x00, 0xFF, BLOCK_REPLY_STATUS
    blk[1028] = frame_checksum(blk)
    bdev = _FakeDev(bytes(blk), BLOCK_KIND)
    brep = exchange(bdev, f5c)
    check(len(brep) == BLOCK_FRAME_LEN and not validate_block_reply(brep),
          "exchange() reads a full 1030-byte block reply for 0x5C")

    print(f"\nselftest: {checks - len(failures)}/{checks} checks passed")
    if failures:
        for f in failures:
            print(f"  FAIL {f}")
        return 1
    print("all frames are offline-verified only; nothing was sent to a camera.")
    return 0


# ----------------------------------------------------------------- device
def open_camera():
    try:
        import usb.core
        import libusb_package
    except ImportError:
        raise SystemExit(
            "pyusb / libusb-package missing:\n"
            "  pip install pyusb libusb-package -i https://pypi.tuna.tsinghua.edu.cn/simple")
    backend = libusb_package.get_libusb1_backend()
    dev = usb.core.find(idVendor=VID, idProduct=PID, backend=backend)
    if dev is None:
        raise SystemExit(
            "Device 04da:2370 not found.\n"
            "  - is the camera in service mode? (P mode, hold PLAYBACK + AF/AE LOCK + RIGHT while switching on;\n"
            "    fallback for other bodies: DISP + AF/AE LOCK, see reports/hardware-runbook.md)\n"
            "  - is WinUSB bound to that interface? (Zadig > List All Devices > 04DA 2370 > WinUSB)")
    return dev


def exchange(dev, request: bytes) -> bytes:
    assert_read_only(request)
    size = BLOCK_FRAME_LEN if request[3] == 0x5C else SHORT_FRAME_LEN
    dev.ctrl_transfer(0x40, 0, 0, 0, None, timeout=TIMEOUT_MS)
    written = dev.write(EP_OUT, request, timeout=TIMEOUT_MS)
    if written != len(request):
        raise RuntimeError(f"short bulk OUT: {written}/{len(request)}")
    time.sleep(SETTLE_S)
    dev.ctrl_transfer(0x40, 0, 0, 1, None, timeout=TIMEOUT_MS)
    kind = bytes(dev.read(EP_IN, 1, timeout=TIMEOUT_MS))
    if len(kind) != 1 or kind[0] != request[0]:
        raise RuntimeError(f"type byte {kind.hex()} != {request[0]:#04x}")
    dev.ctrl_transfer(0x40, 0, 0, 1, None, timeout=TIMEOUT_MS)
    return bytes(dev.read(EP_IN, size, timeout=TIMEOUT_MS))


def validate_block_reply(reply: bytes) -> list:
    problems = []
    if len(reply) != BLOCK_FRAME_LEN:
        return [f"length {len(reply)} != {BLOCK_FRAME_LEN}"]
    if reply[0] != BLOCK_KIND:
        problems.append(f"byte[0] {reply[0]:#04x} != 0x01")
    if reply[1:3] != b"\x00\xff":
        problems.append(f"byte[1:3] {reply[1:3].hex()} != 00ff")
    if reply[3] != BLOCK_REPLY_STATUS:
        problems.append(f"byte[3] {reply[3]:#04x} != 0x05 (status)")
    if reply[1028] != frame_checksum(reply):
        problems.append("checksum mismatch")
    if reply[1029] != 0x00:
        problems.append("terminator")
    return problems


def list_devices():
    """Enumerate every USB device; tells us which mode the camera is in."""
    try:
        import usb.core
        import libusb_package
    except ImportError:
        raise SystemExit("pip install pyusb libusb-package")
    backend = libusb_package.get_libusb1_backend()
    found_panasonic = False
    for d in usb.core.find(find_all=True, backend=backend):
        vid, pid = d.idVendor, d.idProduct
        if vid != VID:
            continue
        found_panasonic = True
        try:
            prod = usb.util.get_string(d, d.iProduct) if hasattr(usb, "util") else None
        except Exception:
            prod = None
        tag = "  <-- SERVICE INTERFACE" if pid == PID else ""
        print(f"  Panasonic {vid:#06x}:{pid:#06x}  {prod or ''}{tag}")
    if not found_panasonic:
        print("  no Panasonic USB device at all -> cable/port/power problem, or camera is off")
        return 1
    return 0


# ----------------------------------------------------------------- main
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--selftest", action="store_true",
                   help="offline frame/checksum/deny-list self-check (no camera)")
    g.add_argument("--list", action="store_true", help="list every USB device (no camera access)")
    g.add_argument("--probe", action="store_true", help="zero-length 0x5C probe (reads no memory)")
    g.add_argument("--block", type=lambda x: int(x, 0), metavar="ADDR", help="0x5C 1 KiB read at ADDR")
    g.add_argument("--word", type=lambda x: int(x, 0), metavar="ADDR",
                   help="0x9B absolute halfword read at service ADDR (unverified here)")
    g.add_argument("--ram-word", type=lambda x: int(x, 0), metavar="INDEX",
                   help="0x75 RAM-relative halfword read, address 0x80000000+2*INDEX (unverified here)")
    g.add_argument("--ram-word-at-link", type=lambda x: int(x, 0), metavar="ADDR",
                   help="0x75 through a link/runtime address (service = 0x80000000 + ADDR)")
    g.add_argument("--settings", type=lambda x: int(x, 0), metavar="INDEX",
                   help="0x35 settings-shadow word read, needs --selector (unverified here)")
    g.add_argument("--identify", action="store_true",
                   help="0x38 settings word sweep (GX9 answers status 03)")
    p.add_argument("--selector", type=lambda x: int(x, 0), default=0x10, choices=list(SETTINGS_SELECTORS),
                   metavar="{0x10,0x20}", help="0x35 selector: 0x10 or 0x20 (default 0x10)")
    p.add_argument("--out", help="write the 1 KiB payload here (--block only)")
    p.add_argument("--send", action="store_true", help="actually talk to the camera (default: dry run)")
    a = p.parse_args(argv)

    if a.selftest:
        return selftest()
    if a.list:
        return list_devices()

    if a.block is not None:
        if a.block % 1024:
            raise SystemExit(
                f"address {a.block:#x} is not 1024-aligned; the 1 KiB block containing it "
                f"starts at {a.block & ~0x3FF:#x}")
        req = build_block_read(a.block)
        what = f"1 KiB block read at {a.block:#x}"
    elif a.word is not None:
        req = build_absolute_halfword_read(a.word)
        what = f"0x9B halfword read at service {a.word:#010x} [NOT verified on our body]"
    elif a.ram_word is not None:
        req = build_ram_relative_read(a.ram_word)
        what = (f"0x75 halfword read index {a.ram_word:#x} -> service "
                f"{RAM_SERVICE_BASE + 2 * a.ram_word:#010x} [NOT verified on our body]")
    elif a.ram_word_at_link is not None:
        idx = ram_relative_index_for_link(a.ram_word_at_link)
        req = build_ram_relative_read(idx)
        what = (f"0x75 halfword read of link {a.ram_word_at_link:#010x} -> index {idx:#x} "
                f"-> service {RAM_SERVICE_BASE + 2 * idx:#010x} [NOT verified on our body]")
    elif a.settings is not None:
        req = build_settings_shadow_read(a.settings, a.selector)
        what = (f"0x35 settings shadow read index {a.settings:#06x} selector "
                f"{a.selector:#04x} [NOT verified on our body]")
    elif a.probe:
        req = build_block_probe_zero()
        what = "zero-length 0x5C probe (no memory read)"
    else:
        req = build_settings_word_read(IDENTIFY_FIRST)
        what = "0x38 settings word read (area 0x20; GX9 rejects this selector)"

    assert_read_only(req)
    print(f"frame : {what}, {len(req)} bytes")
    print(f"       op {OPCODE_LABEL.get(req[3], hex(req[3]))}")
    print(f"       head {req[:16].hex()}  checksum {req[-2]:#04x}")
    addr = target_address(req)
    if addr is not None:
        print(f"       target address {addr:#010x}")

    if not a.send:
        print("dry run: nothing sent. add --send to talk to the camera.")
        return 0

    dev = open_camera()
    print(f"device: 04da:2370 found ({dev.idVendor:#06x}:{dev.idProduct:#06x})")
    if a.identify:
        for idx in range(IDENTIFY_FIRST, IDENTIFY_LAST + 1):
            try:
                rep = exchange(dev, build_settings_word_read(idx))
                print(f"  0x{idx:04x}: {rep.hex()}")
            except Exception as e:
                print(f"  0x{idx:04x}: FAIL {e}")
        return 0

    reply = exchange(dev, req)
    if req[3] == 0x5C:
        problems = validate_block_reply(reply)
        if a.probe:
            print(f"probe reply: {reply[:8].hex()} ... len {len(reply)}")
        if problems:
            print("FAIL: " + "; ".join(problems))
            return 2
        payload = reply[4:4 + BLOCK_DATA_LEN]
        print(f"payload: {payload[:16].hex()} ... sha256 "
              f"{__import__('hashlib').sha256(payload).hexdigest()[:16]}")
        if a.out:
            with open(a.out, "wb") as f:
                f.write(payload)
            print(f"wrote {a.out} ({len(payload)} bytes)")
        return 0

    problems, value = validate_short_reply(reply)
    print(f"reply : {reply.hex()}")
    if problems:
        print("FAIL: " + "; ".join(problems))
        return 2
    print(f"value : {value:#06x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
