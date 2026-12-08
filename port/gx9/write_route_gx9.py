#!/usr/bin/env python3
"""write_route_gx9 -- one tool, one write primitive, four route names.

WHY THIS EXISTS
---------------
GX9 has exactly one USB write primitive (opcode 0x9C, a bare halfword store
with *zero* address checks: handler 0x053FB4AE, `strh` at 0x053FB4D8, ACK).
Everything else is a decision about *which* halfword to store and how to prove
it landed.  This tool picks the route, prints every frame before anything is
sent, and refuses to send a frame that is not on its own whitelist.

    --route=policy   Route B   service 0x83F1801A <- 01 00       (2 B, 1 write)
                     reports/policy-route.md 7.1.  Policy halfword == 1 makes
                     0x0402780E jump over the TOC ECDSA and the per-section
                     plaintext SHA-256, so the package no longer needs a valid
                     signature.  Reversible by power cycle (RAM only).
    --route=pubkey   Route A   service 0x84622BAA..0x84622BE9 <- 64 B key
                     reports/policy-route.md 6.1.  Replaces the trust anchor in
                     running RAM; our own private key must then sign the package.
                     Reversible by power cycle (RAM only).
    --route=padding  Stage 1   service 0x85370020 <- a5 5a -> ff ff  (2 B)
                     reports/installer-write-port.md 3.2.  A discardable FF pad
                     in postboot3, byte-identical to the one lfr round-tripped on
                     a real GX9 1.4 body.  This is how you prove 0x9C works on
                     *this* camera before aiming it at something that matters.
    --route=branch   Route C   NOT REACHABLE -- prints why, sends nothing.
                     Code 0x0402780E (`21 D0` -> `21 E0`) lives in flash; no
                     handler writes flash, so it cannot be armed from here.

DEFAULT IS --plan
-----------------
With no --apply/--restore the tool sends nothing: it builds every frame, prints
address / value / checksum / expected reply, and runs all offline guards.  The
only output is text (plus an optional --report JSON of the plan).

    --apply    needs --yes-i-understand, and --key for route=pubkey
    --restore  needs --yes-i-understand; writes the official value back
               (policy -> 00 00, pubkey -> the official point read from
               out/gx9_dec/03_program.bin, padding -> ff ff)

HARD GUARDS (all of them, every run)
------------------------------------
1. read-before-write: the 1 KiB block is read twice with 0x5C (stability), and
   *every* write address is read with 0x9B before the first write.  A read that
   fails, or a 0x9B value that disagrees with the 0x5C block, aborts with
   nothing written.
2. whitelist, enforced in the frame builder path and again immediately before
   the bulk OUT: policy {0x83F1801A}; pubkey 0x84622800..0x84622C40 with the
   actual writes confined to 0x84622BAA..0x84622BEA; padding {0x85370020}.
   0x70 and address 0x40000000 stay hard-refused (they froze real hardware).
3. ACK is NOT evidence.  A well-formed `08 00 ff 01 00 ...` only means the
   request was taken.  Success is decided by re-reading the 1 KiB block twice
   (exact byte compare against the expected image) plus 0x9B per halfword.
4. one write per address: the sent-address set is checked before every frame and
   no code path retries.  A transport error stops the run.
5. stop-now: on any failure the tool reports "已写 N/M", the addresses already
   written, and the exact --restore command; it does not write another frame
   unless --auto-rollback was asked for.

Block-drift rule: only the bytes *outside* the write slot must match the
official image.  A partially written slot is therefore not "drift" (that is
what --restore is for), while an owner-modified eep_fix/policy block is (it
must be dumped and accepted explicitly with --allow-block-drift + --dump-block).

0x48 WRITE MODE: NOT IMPLEMENTED, ON PURPOSE
--------------------------------------------
0x48 also writes: frame[4]=1, frame[5]=width, frame[6:10]=link address,
frame[10:14]=value, and it reads back with reply opcode 0x49.  It is capability
-equivalent to 0x9C but carries an extra service-flag gate, a different frame
layout and the risk of confusing the two address views.  This tool uses exactly
one primitive (0x9C, service view, bytes in target order) so that "what does a
GX9 accept" has one answer instead of two.  `assert_write_allowed` refuses every
opcode except 0x9C, so a 0x48 write can never leave this tool.

Nothing here writes flash, and no frame is sent by --plan.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))

import usb_read as u9              # noqa: E402  frame format / checksum / reply validators
import verify_signature as vs      # noqa: E402  P-256 on-curve check / link base

WRITE_OPCODE = 0x9C
ACK_OPCODE = 0x01
SERVICE_WINDOW = u9.RAM_SERVICE_BASE            # 0x80000000
BLOCK_LEN = u9.BLOCK_DATA_LEN                   # 1024
SHORT = u9.SHORT_FRAME_LEN                      # 16
PROGRAM_DEFAULT = Path(vs.DEFAULT_PROGRAM)
POSTBOOT3_DEFAULT = ROOT / "out" / "gx9_dec" / "07_postboot3.bin"
TARGETS_DEFAULT = HERE / "targets_gx9.json"

OFFICIAL_PUB_SHA256 = (
    "9f1c0f68e2bad2b265fae5b36d625bf9bc0a9e6c49302542fa4a1815730829d1"
)
ACK_BYTES = bytes.fromhex("0800ff01" + "00" * 12)


class Refused(Exception):
    """A guard said no.  Nothing was sent for this call."""


class ProtocolProblem(Exception):
    """The camera answered something other than the documented reply."""


# --------------------------------------------------------------- routes
@dataclass(frozen=True)
class Route:
    name: str
    title: str
    route_id: str                 # B / A / stage1 / C
    block_link: int               # link address of the containing 1 KiB block
    block_offset: int             # slot offset inside the block
    slot_len: int                 # bytes written (2 or 64)
    block_source: str             # "program" | "postboot3"
    block_file_offset: int        # offset of the block inside that file
    official_block_sha256: str
    official_bytes: bytes | None  # None => taken from the official block itself
    enable_bytes: bytes | None    # None => comes from --key
    whitelist: tuple[tuple[int, int], ...]   # [lo, hi) service addresses
    slot_span: tuple[int, int]               # tight [lo, hi) of the actual writes
    needs_key: bool = False
    note: str = ""

    @property
    def block_service(self) -> int:
        return self.block_link + SERVICE_WINDOW

    @property
    def slot_service(self) -> int:
        return self.block_service + self.block_offset


ROUTES: dict[str, Route] = {
    "policy": Route(
        name="policy",
        title="Route B - update-policy halfword",
        route_id="B",
        block_link=0x03F18000,
        block_offset=0x1A,
        slot_len=2,
        block_source="program",
        block_file_offset=0x98000,
        official_block_sha256=(
            "c71ef6f5f597efa38c6ffb9875121fcf19b78da40a10628a430aec41d1dbb502"),
        official_bytes=b"\x00\x00",
        enable_bytes=b"\x01\x00",
        whitelist=((0x83F1801A, 0x83F1801C),),
        slot_span=(0x83F1801A, 0x83F1801C),
        note="policy==1 skips TOC ECDSA and the per-section plaintext SHA-256; "
             "the package then needs no signature",
    ),
    "pubkey": Route(
        name="pubkey",
        title="Route A - P-256 trust anchor (64 B)",
        route_id="A",
        block_link=0x04622800,
        block_offset=0x3AA,
        slot_len=64,
        block_source="program",
        block_file_offset=0x7A2800,
        official_block_sha256=(
            "3a2845f62a7b0afeaba2bdac8d5ece1902f296b4219b193004c3dbcc398ff6cc"),
        official_bytes=None,
        enable_bytes=None,
        whitelist=((0x84622800, 0x84622C40),),
        slot_span=(0x84622BAA, 0x84622BEA),
        needs_key=True,
        note="replaces the key the update verifier reads at [0x04622BEC+0x58]; "
             "the package must then be signed with our own private key",
    ),
    "padding": Route(
        name="padding",
        title="Stage 1 - discardable postboot3 padding",
        route_id="stage1",
        block_link=0x05370000,
        block_offset=0x20,
        slot_len=2,
        block_source="postboot3",
        block_file_offset=0x000,
        official_block_sha256=(
            "1d9f0f5e299efe4b23c30e4316757bef6fc283acf8282dedf3acbacdf541f26f"),
        official_bytes=b"\xff\xff",
        enable_bytes=b"\xa5\x5a",
        whitelist=((0x85370020, 0x85370022),),
        slot_span=(0x85370020, 0x85370022),
        note="FF pad at the end of postboot3; same bytes lfr round-tripped on a "
             "real GX9 1.4 body.  Proves 0x9C + framing + byte order + readback",
    ),
}

BRANCH_TEXT = """\
Route C - code patch at 0x0402780E  (reports/policy-route.md 7.2)
  original bytes : 21 D0   (beq 0x04027854)
  patched bytes  : 21 E0   (b   0x04027854, unconditional)
  length         : 2 B

UNREACHABLE, NOT IMPLEMENTED.  Three independent reasons:
  1. 0x0402780E is code inside the `program` component (file offset 0x1A780E),
     not the eep_fix mirror; it is only writable by flashing `program`.
  2. No USB handler writes flash: the 8 service handlers' flash operations are
     all reads, the flash block driver 0x041FFECE is bounded to the flash window
     0x40000000..0x470BFFFF, and sector write 0x041FFD9A has zero references in
     postboot5 (reports/usb-handlers.md 291-321).  0x9C only stores into RAM.
  3. Writing 0x0402780E through 0x9C would target the running RAM image at
     0x8402780E, not flash -- and nothing says the updater re-reads that byte
     from RAM after a restart.

Registered only.  If a flash-write path ever appears, C is equivalent to B
(needs no key, no signature) and should be re-evaluated then.
This command sent 0 frames.
"""


# --------------------------------------------------------------- framing
def build_halfword_write(service_addr: int, data: bytes) -> bytes:
    """16-byte 0x9C frame: 08 00 ff 9c <addr LE32> <two bytes> 00*4 <sum> 00.

    Reuses usb_read's class-8 builder, which is where the checksum and the
    16-byte layout live.  `data` is in *target byte order*: it is copied into
    frame[8:10] unchanged, and handler 0x053FB4AE stores frame[8] at addr and
    frame[9] at addr+1 (`strh`).
    """
    data = bytes(data)
    if len(data) != 2:
        raise ValueError("a 0x9c write carries exactly two bytes")
    if not 0 <= service_addr <= 0xFFFFFFFF:
        raise ValueError("write address out of range")
    frame = u9._short_frame(WRITE_OPCODE,
                            service_addr.to_bytes(4, "little") + data)
    if frame[3] != WRITE_OPCODE or len(frame) != SHORT or frame[8:10] != data:
        raise AssertionError("internal error: 0x9c frame not built as expected")
    return bytes(frame)


def assert_write_allowed(frame: bytes, route_name: str) -> int:
    """The write gate.  Returns the target address or raises Refused.

    Checks, in order: opcode whitelist (0x9C only), frame shape, checksum,
    halfword alignment, service window, 0x70/0x40000000 denials, the route's
    address whitelist, and for pubkey the tight 64-byte slot span.
    """
    route = ROUTES.get(route_name)
    if route is None:
        raise Refused(f"REFUSED: unknown route {route_name!r}")
    if len(frame) < 4:
        raise Refused("REFUSED: frame too short")
    op = frame[3]
    if op == 0x70:
        raise Refused(f"REFUSED: opcode 0x70 - {u9.DENY_OPCODES[0x70]}")
    if op in (0x48, 0x4A):
        raise Refused(
            f"REFUSED: opcode {op:#04x} - the 0x48/0x4a write mode is deliberately "
            "not implemented; this tool writes only with 0x9c")
    if op != WRITE_OPCODE:
        raise Refused(
            f"REFUSED: opcode {op:#04x} is not the write opcode 0x9c "
            "(reads are asserted by usb_read.assert_read_only)")
    if len(frame) != SHORT:
        raise Refused("REFUSED: write frame length")
    if (frame[0], frame[1], frame[2]) != (u9.REQUEST_KIND, 0x00, 0xFF):
        raise Refused("REFUSED: write frame header")
    if frame[15] != 0x00:
        raise Refused("REFUSED: write frame terminator")
    if any(frame[10:14]):
        raise Refused("REFUSED: 0x9c payload past the halfword")
    if frame[-2] != u9.frame_checksum(frame):
        raise Refused("REFUSED: checksum")

    addr = int.from_bytes(frame[4:8], "little")
    if addr in u9.DENY_ADDRS:
        raise Refused(f"REFUSED: address {addr:#x} - {u9.DENY_ADDRS[addr]}")
    if addr < SERVICE_WINDOW:
        raise Refused(
            f"REFUSED: {addr:#010x} is below the service RAM window "
            f"({SERVICE_WINDOW:#x}); this tool has no flash write path")
    if addr % 2:
        raise Refused(f"REFUSED: {addr:#010x} is not halfword aligned")
    within = any(lo <= addr and addr + 2 <= hi for lo, hi in route.whitelist)
    if not within:
        spans = ", ".join(f"{lo:#010x}..{hi:#010x}" for lo, hi in route.whitelist)
        raise Refused(
            f"REFUSED: {addr:#010x} outside the {route.name} whitelist ({spans})")
    lo, hi = route.slot_span
    if not (lo <= addr and addr + 2 <= hi):
        raise Refused(
            f"REFUSED: {addr:#010x} outside the {route.name} write span "
            f"{lo:#010x}..{hi:#010x}")
    return addr


def classify_ack(reply: bytes) -> tuple[list, int | None]:
    """Strict classification of a 0x9C reply.  (fatal_problems, status).

    The documented ACK is `08 00 ff 01 00 .. 00`.  Anything else is fatal here
    (stop now) -- but even a perfect ACK proves nothing: the caller must still
    re-read the block (guard 3).
    """
    if len(reply) != SHORT:
        return [f"length {len(reply)} != {SHORT}"], None
    problems = []
    if reply[0] != u9.REQUEST_KIND:
        problems.append(f"class {reply[0]:#04x} != 0x08")
    if reply[2] != 0xFF:
        problems.append(f"complement {reply[2]:#04x} != 0xff")
    if reply[14] != u9.frame_checksum(reply) or reply[15] != 0x00:
        problems.append("checksum/terminator")
    if problems:
        return problems, None
    if reply[3] != ACK_OPCODE:
        return [f"reply opcode {reply[3]:#04x} is not the 0x01 ACK"], None
    if reply[4] != 0x00:
        return [f"camera refused the write, status {reply[4]:#04x}"], reply[4]
    return [], 0


def expected_short_reply(op: int, data: bytes = b"") -> bytes:
    f = bytearray(SHORT)
    f[0], f[2], f[3] = u9.REQUEST_KIND, 0xFF, op
    f[4:4 + len(data)] = data
    f[14] = u9.frame_checksum(f)
    return bytes(f)


# --------------------------------------------------------------- offline
def _slice(path: Path, off: int, length: int) -> bytes:
    with open(path, "rb") as fh:
        fh.seek(off)
        return fh.read(length)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_official_block(route: Route, program_path: Path,
                        postboot3_path: Path) -> bytes:
    """The 1 KiB reference block, straight off the decrypted image on disk."""
    source = program_path if route.block_source == "program" else postboot3_path
    block = _slice(Path(source), route.block_file_offset, BLOCK_LEN)
    if len(block) != BLOCK_LEN:
        raise Refused(
            f"offline image {source} is short: {len(block)} B at "
            f"{route.block_file_offset:#x}, need {BLOCK_LEN}")
    got = _sha(block)
    if got != route.official_block_sha256:
        raise Refused(
            f"offline {route.name} block sha256 {got} != documented official "
            f"{route.official_block_sha256}; the image is not the V1.5 block "
            "this route was derived against (no frame was built)")
    before = block[route.block_offset:route.block_offset + route.slot_len]
    if route.official_bytes is not None and before != route.official_bytes:
        raise Refused(
            f"offline slot {before.hex()} != documented official "
            f"{route.official_bytes.hex()} (no frame was built)")
    if route.name == "pubkey":
        if _sha(before) != OFFICIAL_PUB_SHA256:
            raise Refused(
                f"offline public key sha256 {_sha(before)} != {OFFICIAL_PUB_SHA256}")
        if not on_curve(before):
            raise Refused("offline public key is not a point on P-256")
    return block


def on_curve(key: bytes) -> bool:
    x = int.from_bytes(key[:32], "little")
    y = int.from_bytes(key[32:], "little")
    return vs.on_curve(x, y)


@lru_cache(maxsize=1)
def project_key() -> bytes:
    data = json.loads(TARGETS_DEFAULT.read_text(encoding="utf-8"))
    key = bytes.fromhex(data["project_key"]["public_key_le"])
    if len(key) != 64 or not on_curve(key):
        raise Refused("targets_gx9.json project_key is not a 64-byte P-256 point")
    return key


def load_key(path: str | Path) -> bytes:
    """Read a 64-byte P-256 public key: raw bytes, hex text, or JSON.

    JSON accepts {"public_key_le": hex} or {"x": hex, "y": hex}; hex text
    accepts '#' comments and any separators.  The point is checked here.
    """
    p = Path(path)
    if not p.exists():
        raise Refused(f"key file not found: {p}")
    raw = p.read_bytes()
    if len(raw) == 64:
        key = raw
    else:
        text = raw.decode("utf-8", "replace").strip()
        key = None
        if text.startswith("{"):
            try:
                doc = json.loads(text)
            except json.JSONDecodeError as exc:
                raise Refused(f"key file {p} is not valid JSON: {exc}")
            if not isinstance(doc, dict):
                raise Refused(f"key file {p} must hold a JSON object")
            if "public_key_le" in doc:
                try:
                    key = bytes.fromhex(str(doc["public_key_le"]).strip())
                except ValueError as exc:
                    raise Refused(f"public_key_le is not hex: {exc}")
            elif "x" in doc and "y" in doc:
                try:
                    key = (int(str(doc["x"]), 16).to_bytes(32, "little")
                           + int(str(doc["y"]), 16).to_bytes(32, "little"))
                except (ValueError, OverflowError) as exc:
                    raise Refused(f"x/y are not 256-bit hex integers: {exc}")
            else:
                raise Refused(f"key file {p} needs public_key_le, or x and y")
        else:
            digits = "".join(ch for ch in text if ch in "0123456789abcdefABCDEF")
            if len(digits) >= 128:
                key = bytes.fromhex(digits[:128])
        if key is None:
            raise Refused(f"key file {p} has no 64-byte public key")
    if len(key) != 64:
        raise Refused(f"key is {len(key)} B, expected 64 B")
    if not on_curve(key):
        raise Refused("key is not a point on P-256")
    return bytes(key)


def check_key(key: bytes, *, expect_fingerprint: str | None,
              allow_any_key: bool) -> dict:
    """Fingerprint gate for --route=pubkey --apply."""
    if len(key) != 64:
        raise Refused(f"key is {len(key)} B, expected 64 B")
    if not on_curve(key):
        raise Refused("key is not a point on P-256")
    fp = _sha(key)
    if fp == OFFICIAL_PUB_SHA256:
        raise Refused(
            "the supplied key is the official Panasonic key; writing it changes "
            "nothing.  Use --restore to put the official key back")
    expected = (expect_fingerprint or "").strip().lower().removeprefix("0x")
    if expected and expected != fp:
        raise Refused(
            f"key fingerprint {fp} != --expect-fingerprint {expected}")
    default_fp = None
    try:
        default_fp = _sha(project_key())
    except (Refused, OSError, KeyError, ValueError):
        default_fp = None
    if not expected and default_fp and fp != default_fp and not allow_any_key:
        raise Refused(
            f"key fingerprint {fp} is not the project key {default_fp}.\n"
            "  If this really is the intended key, pass "
            "--expect-fingerprint <sha256> (or --allow-any-key after checking "
            "it offline)")
    return {"sha256": fp, "expected": expected or default_fp,
            "is_project_key": bool(default_fp and fp == default_fp)}


# --------------------------------------------------------------- plan
@dataclass
class Step:
    op: int
    kind: str                 # "read" | "write"
    addr: int
    frame: bytes
    expected: str
    value: bytes | None = None
    note: str = ""

    @property
    def checksum(self) -> int:
        return self.frame[-2]


@dataclass
class Plan:
    route: str
    action: str               # "enable" | "restore"
    block_service: int
    block_offset: int
    slot_len: int
    data: bytes
    ref_block: bytes
    expected_block: bytes
    steps: list[Step] = field(default_factory=list)
    writes: list[Step] = field(default_factory=list)
    key_info: dict | None = None

    @property
    def route_spec(self) -> Route:
        return ROUTES[self.route]

    @property
    def total_frames(self) -> int:
        return len(self.steps)

    @property
    def read_frames(self) -> int:
        return sum(1 for s in self.steps if s.kind == "read")

    def rollback_command(self) -> str:
        return (f"python port/gx9/write_route_gx9.py --restore "
                f"--route={self.route} --yes-i-understand")


def _block_read_step(addr: int, sha: str, note: str = "") -> Step:
    frame = u9.build_block_read(addr)
    u9.assert_read_only(frame)
    return Step(op=0x5C, kind="read", addr=addr, frame=frame,
                expected=f"01 00 ff 05 + 1 KiB payload (sha256 {sha})", note=note)


def _halfword_read_step(addr: int, pair: bytes, note: str = "") -> Step:
    frame = u9.build_absolute_halfword_read(addr)
    u9.assert_read_only(frame)
    reply = expected_short_reply(0x36, pair)
    return Step(op=0x9B, kind="read", addr=addr, frame=frame,
                expected=f"{reply.hex()}  (value {pair.hex()})", note=note)


def _write_step(addr: int, pair: bytes, route: str) -> Step:
    frame = build_halfword_write(addr, pair)
    assert_write_allowed(frame, route)
    return Step(op=WRITE_OPCODE, kind="write", addr=addr, frame=frame,
                value=bytes(pair), expected=f"ACK {ACK_BYTES.hex()} (status 0)")


def build_plan(route_name: str, action: str, *, key: bytes | None = None,
               program_path: str | Path | None = None,
               postboot3_path: str | Path | None = None,
               expect_fingerprint: str | None = None,
               allow_any_key: bool = False) -> Plan:
    """Build and offline-check the whole frame sequence.  Sends nothing."""
    if route_name not in ROUTES:
        raise Refused(f"unknown route {route_name!r}")
    if action not in ("enable", "restore"):
        raise Refused(f"unknown action {action!r}")
    route = ROUTES[route_name]
    program_path = Path(program_path or PROGRAM_DEFAULT)
    postboot3_path = Path(postboot3_path or POSTBOOT3_DEFAULT)
    ref_block = load_official_block(route, program_path, postboot3_path)
    before = ref_block[route.block_offset:route.block_offset + route.slot_len]

    key_info = None
    if route.needs_key and action == "enable":
        if key is None:
            raise Refused(
                "--route=pubkey --apply needs --key <64-byte P-256 public key>")
        key_info = check_key(key, expect_fingerprint=expect_fingerprint,
                            allow_any_key=allow_any_key)
        data = bytes(key)
    elif route.needs_key:
        data = bytes(before)          # restore: the official point
    elif action == "enable":
        data = bytes(route.enable_bytes)
    else:
        data = bytes(before)          # restore: the official value
    if len(data) != route.slot_len:
        raise Refused(
            f"internal error: {len(data)} slot bytes for {route.slot_len}-byte slot")

    expected_block = (ref_block[:route.block_offset] + data
                      + ref_block[route.block_offset + route.slot_len:])
    lo, hi = route.slot_span
    steps: list[Step] = []
    writes: list[Step] = []
    steps.append(_block_read_step(route.block_service, _sha(ref_block),
                                  "pre-write stability read 1/2"))
    steps.append(_block_read_step(route.block_service, _sha(ref_block),
                                  "pre-write stability read 2/2"))
    for i in range(0, route.slot_len, 2):
        addr = route.slot_service + i
        # the pre-write read must equal the live 0x5c block; the official value
        # is what a stock camera answers, so that is what the plan shows.
        steps.append(_halfword_read_step(
            addr, ref_block[route.block_offset + i:route.block_offset + i + 2],
            "read-before-write guard (must equal the live 0x5c block)"))
    for i in range(0, route.slot_len, 2):
        addr = route.slot_service + i
        w = _write_step(addr, data[i:i + 2], route.name)
        writes.append(w)
        steps.append(w)
    steps.append(_block_read_step(route.block_service, _sha(expected_block),
                                  "readback 1/2"))
    steps.append(_block_read_step(route.block_service, _sha(expected_block),
                                  "readback 2/2"))
    for i in range(0, route.slot_len, 2):
        addr = route.slot_service + i
        steps.append(_halfword_read_step(addr, data[i:i + 2], "readback"))

    # offline invariants: every frame, every address, the right count
    for st in steps:
        if st.op == WRITE_OPCODE:
            assert_write_allowed(st.frame, route.name)
        else:
            u9.assert_read_only(st.frame)
        if st.frame[-2] != u9.frame_checksum(st.frame):
            raise Refused(f"internal error: bad checksum on step {st.addr:#x}")
    if len(writes) != route.slot_len // 2:
        raise Refused("internal error: write count != slot halfwords")
    for w in writes:
        if not (lo <= w.addr and w.addr + 2 <= hi):
            raise Refused(f"internal error: {w.addr:#x} outside the write span")
    if len({w.addr for w in writes}) != len(writes):
        raise Refused("internal error: duplicate write address")
    return Plan(route=route_name, action=action,
                block_service=route.block_service,
                block_offset=route.block_offset,
                slot_len=route.slot_len, data=data, ref_block=ref_block,
                expected_block=expected_block, steps=steps, writes=writes,
                key_info=key_info)


def print_plan(plan: Plan, mode: str) -> None:
    route = plan.route_spec
    print(f"mode        : {mode.upper()}"
          + ("  (no frame is sent)" if mode == "plan" else ""))
    print(f"route       : {plan.route}  [{route.route_id}] {route.title}")
    print(f"action      : {plan.action}"
          + ("  (write the route value)" if plan.action == "enable"
             else "  (write the official value back)"))
    print(f"target      : service {route.slot_service:#010x} .. "
          f"{route.slot_service + route.slot_len:#010x}  "
          f"<- {plan.data.hex()}  ({plan.slot_len} B / "
          f"{plan.slot_len // 2} halfword(s))")
    print(f"block       : service {plan.block_service:#010x} "
          f"(+{plan.block_offset:#x} inside the block)")
    print(f"link view   : block {route.block_link:#010x}  slot "
          f"{route.block_link + route.block_offset:#010x}  "
          f"(file offset {route.block_file_offset + route.block_offset:#x} in "
          f"{route.block_source})")
    print(f"source      : {route.block_source} {route.block_file_offset:#x} "
          f"sha256 {_sha(plan.ref_block)}")
    print(f"expected    : block sha256 {_sha(plan.expected_block)} after the write")
    if plan.key_info:
        print(f"key         : sha256 {plan.key_info['sha256']}"
              f"  ({'project key' if plan.key_info['is_project_key'] else 'non-project key'})")
    print(f"guards      : 0x5c x2 -> 0x9b per write address -> one 0x9c per address")
    print(f"              0x5c x2 + 0x9b readback; ACK is not evidence; no retry")
    print(f"frames      : {plan.total_frames} "
          f"(reads {plan.read_frames}, writes {len(plan.writes)})")
    print()
    for i, st in enumerate(plan.steps, 1):
        opname = {0x5C: "0x5c", 0x9B: "0x9b", 0x9C: "0x9c"}[st.op]
        kind = st.kind.upper()
        if st.op == 0x5C:
            brief = f"{st.frame[:12].hex()}..  len {len(st.frame)}"
        else:
            brief = st.frame.hex()
        value = f" <- {st.value.hex()}" if st.value is not None else ""
        note = f"  [{st.note}]" if st.note else ""
        print(f"  {i:03d} {kind:<5} {opname} {st.addr:#010x}{value}  "
              f"ck {st.checksum:#04x}  frame {brief}")
        print(f"       expect {st.expected}{note}")
    print()
    print(f"plan        : {len(plan.writes)} write(s), 0 frame sent.")
    if mode == "plan":
        if plan.action == "restore":
            print("to execute  : drop --plan and add --restore --yes-i-understand")
        else:
            print("to execute  : add --apply --yes-i-understand"
                  + (" --key <pubkey>" if route.needs_key else ""))


# --------------------------------------------------------------- transport
class CameraIO:
    """Reads through usb_read.exchange (which re-runs assert_read_only);
    writes repeat the same bulk sequence because usb_read refuses 0x9C by
    design.  The gate for writes is assert_write_allowed()."""

    def __init__(self, dev, route_name: str):
        self.dev = dev
        self.route = route_name
        self.block_reads = 0
        self.halfword_reads = 0
        self.writes = 0

    def _write_exchange(self, frame: bytes) -> bytes:
        dev = self.dev
        dev.ctrl_transfer(0x40, 0, 0, 0, None, timeout=u9.TIMEOUT_MS)
        written = dev.write(u9.EP_OUT, frame, timeout=u9.TIMEOUT_MS)
        if written != len(frame):
            raise ProtocolProblem(f"short bulk OUT: {written}/{len(frame)}")
        time.sleep(u9.SETTLE_S)
        dev.ctrl_transfer(0x40, 0, 0, 1, None, timeout=u9.TIMEOUT_MS)
        kind = bytes(dev.read(u9.EP_IN, 1, timeout=u9.TIMEOUT_MS))
        if len(kind) != 1 or kind[0] != frame[0]:
            raise ProtocolProblem(
                f"type byte {kind.hex()} != {frame[0]:#04x} after a 0x9c write")
        dev.ctrl_transfer(0x40, 0, 0, 1, None, timeout=u9.TIMEOUT_MS)
        return bytes(dev.read(u9.EP_IN, SHORT, timeout=u9.TIMEOUT_MS))

    def read_block(self, service_addr: int) -> bytes:
        reply = u9.exchange(self.dev, u9.build_block_read(service_addr))
        problems = u9.validate_block_reply(reply)
        if problems:
            raise ProtocolProblem(
                f"1 KiB read at {service_addr:#010x}: " + "; ".join(problems))
        self.block_reads += 1
        return reply[4:4 + BLOCK_LEN]

    def read_halfword(self, service_addr: int) -> bytes:
        reply = u9.exchange(self.dev,
                            u9.build_absolute_halfword_read(service_addr))
        problems, _value = u9.validate_short_reply(reply)
        if problems:
            raise ProtocolProblem(
                f"0x9b read at {service_addr:#010x}: " + "; ".join(problems))
        self.halfword_reads += 1
        return bytes(reply[4:6])

    def write_halfword(self, service_addr: int, data: bytes) -> int:
        frame = build_halfword_write(service_addr, data)
        assert_write_allowed(frame, self.route)
        reply = self._write_exchange(frame)
        fatal, status = classify_ack(reply)
        if fatal:
            raise ProtocolProblem("write not acknowledged: " + "; ".join(fatal))
        self.writes += 1
        return int(status or 0)


# --------------------------------------------------------------- execute
@dataclass
class ExecOptions:
    allow_block_drift: bool = False
    dump_block: str | None = None
    auto_rollback: bool = False


@dataclass
class ExecResult:
    plan: Plan
    ok: bool = False
    noop: bool = False
    writes_sent: int = 0
    block_before: bytes | None = None
    block_after: bytes | None = None
    order: str = "unknown"
    slot_before: bytes = b""
    slot_after: bytes = b""

    @property
    def rollback_command(self) -> str:
        return self.plan.rollback_command()


class WriteFailure(Exception):
    """A write run stopped after at least one frame may have been sent."""

    def __init__(self, reason: str, plan: Plan, written: int,
                 addresses: list[int]):
        super().__init__(reason)
        self.reason = reason
        self.plan = plan
        self.written = written
        self.total = len(plan.writes)
        self.addresses = list(addresses)

    def describe(self) -> str:
        lines = [
            f"FAIL: {self.reason}",
            f"  已写 {self.written}/{self.total} halfword write(s)"
            + (f" at {', '.join(hex(a) for a in self.addresses)}"
               if self.addresses else ""),
            f"  回滚命令: {self.plan.rollback_command()}",
            "  或直接断电: the change lives in RAM only, a power cycle restores "
            "the official value.",
        ]
        return "\n".join(lines)


def _order(raw: bytes, expected: bytes) -> str | None:
    memory = raw == expected
    swapped = raw == expected[::-1]
    if memory and swapped:
        return "ambiguous"
    if memory:
        return "memory"
    if swapped:
        return "swapped"
    return None


def _dump(path: str, block: bytes) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(block)
    print(f"    dumped the live 1 KiB block to {p}")


def _outside_diffs(plan: Plan, live: bytes) -> list[int]:
    off, ln = plan.block_offset, plan.slot_len
    return [i for i in range(BLOCK_LEN)
            if live[i] != plan.ref_block[i] and not (off <= i < off + ln)]


def _auto_rollback(plan: Plan, cam, before_block: bytes,
                   sent: list[Step]) -> bool:
    off = plan.block_offset
    print("    --auto-rollback: restoring the bytes already sent ...")
    for w in sent:
        i = w.addr - (plan.block_service + off)
        original = before_block[off + i:off + i + 2]
        if original == w.value:
            continue
        try:
            frame = build_halfword_write(w.addr, original)
            assert_write_allowed(frame, plan.route)
            cam.write_halfword(w.addr, original)
            print(f"      rollback {w.addr:#010x} <- {original.hex()}  ack ok")
        except Exception as exc:                     # noqa: BLE001 - best effort
            print(f"      rollback {w.addr:#010x} FAILED: {exc}")
            return False
    try:
        after = cam.read_block(plan.block_service)
    except Exception as exc:                         # noqa: BLE001
        print(f"      rollback verification read failed: {exc}")
        return False
    ok = after == before_block
    print(f"      rollback readback: {'restored to the pre-run block' if ok else 'BLOCK STILL DIFFERS'}")
    return ok


def _fail(plan: Plan, cam, opts: ExecOptions, reason: str, written: int,
          before_block: bytes, sent: list[Step]) -> WriteFailure:
    if opts.auto_rollback and sent:
        _auto_rollback(plan, cam, before_block, sent)
    return WriteFailure(reason, plan, written, [w.addr for w in sent])


def execute(plan: Plan, cam, opts: ExecOptions | None = None) -> ExecResult:
    """Run the plan with every hard guard.  Raises Refused / WriteFailure."""
    opts = opts or ExecOptions()
    route = plan.route_spec
    off, ln = plan.block_offset, plan.slot_len
    res = ExecResult(plan=plan)

    # guard 2 + 4, before the very first frame: the whole plan must be legal.
    # A mutated or hand-built plan cannot smuggle a bad address or a bad value
    # past this point, and nothing has been sent yet.
    if len(plan.writes) != plan.slot_len // 2:
        raise Refused(
            f"plan integrity: {len(plan.writes)} write(s) for a "
            f"{plan.slot_len}-byte slot; nothing sent")
    for i, w in enumerate(plan.writes):
        assert_write_allowed(w.frame, plan.route)
        want_addr = plan.block_service + plan.block_offset + 2 * i
        if w.addr != want_addr:
            raise Refused(
                f"plan integrity: write {i} targets {w.addr:#010x}, "
                f"expected {want_addr:#010x}; nothing sent")
        if w.value != plan.data[2 * i:2 * i + 2]:
            raise Refused(
                f"plan integrity: write {i} value {w.value.hex()} != "
                f"plan.data[{2 * i}:{2 * i + 2}] {plan.data[2 * i:2 * i + 2].hex()}; "
                "nothing sent")
        if w.frame[4:8] != w.addr.to_bytes(4, "little") or w.frame[8:10] != w.value:
            raise Refused(
                f"plan integrity: frame for write {i} does not encode its "
                "address/value; nothing sent")
    if len({w.addr for w in plan.writes}) != len(plan.writes):
        raise Refused("plan integrity: duplicate write address; nothing sent")

    # guard 1a: two block reads must agree
    try:
        b1 = cam.read_block(plan.block_service)
        b2 = cam.read_block(plan.block_service)
    except Exception as exc:                         # noqa: BLE001
        raise Refused(
            f"the 0x5c read of {plan.block_service:#010x} failed ({exc}); "
            "nothing written") from None
    if len(b1) != BLOCK_LEN or len(b2) != BLOCK_LEN:
        raise Refused("0x5c returned a block that is not 1024 B; nothing written")
    if b1 != b2:
        raise Refused(
            "the 1 KiB block changed between two 0x5c reads (unstable); "
            "nothing written")
    res.block_before = b1
    before = b1[off:off + ln]
    res.slot_before = before
    print(f"read       0x5c x2 {plan.block_service:#010x}  "
          f"sha256 {_sha(b1)}  (stable)")

    # block drift: only bytes OUTSIDE the slot are structural
    outside = _outside_diffs(plan, b1)
    if opts.dump_block:
        _dump(opts.dump_block, b1)
    if outside:
        first = ", ".join(hex(i) for i in outside[:8])
        msg = (f"{len(outside)} byte(s) outside the write slot differ from the "
               f"official block (first: {first})")
        if not opts.allow_block_drift:
            raise Refused(
                msg + ".\n  STOP: dump the block and review it by hand "
                "(reports/installer-write-port.md 3.3).  If the difference is a "
                "known owner byte, re-run with --allow-block-drift "
                "--dump-block <path>")
        if not opts.dump_block:
            raise Refused(
                "--allow-block-drift needs --dump-block <path> so the live "
                "block is captured before anything is written")
        print(f"block       DRIFT ACCEPTED: {msg}")
    else:
        print("block       official outside the slot (0 structural byte differs)")

    # requested state / official state
    if before == plan.data:
        res.ok = True
        res.noop = True
        res.slot_after = before
        res.block_after = b1
        print(f"slot        already {before.hex()} == requested; "
              f"0 write sent")
        return res
    if plan.action == "enable":
        if route.official_bytes is not None and before != route.official_bytes:
            raise Refused(
                f"slot holds {before.hex()}, expected official "
                f"{route.official_bytes.hex()}; run --restore first, then retry")
        if route.name == "pubkey" and _sha(before) != OFFICIAL_PUB_SHA256:
            raise Refused(
                f"slot holds a different key (sha256 {_sha(before)}); "
                "run --restore first, then retry")

    want = b1[:off] + plan.data + b1[off + ln:]

    # guard 1b: read every write address before the first write
    orders: set[str] = set()
    for w in plan.writes:
        # the live value (from the 0x5c block), NOT the value we are about to
        # write: this read must prove the address is readable and that the two
        # views agree *before* the slot is touched.
        live_pair = b1[w.addr - plan.block_service:w.addr - plan.block_service + 2]
        try:
            raw = cam.read_halfword(w.addr)
        except Exception as exc:                     # noqa: BLE001
            raise Refused(
                f"the 0x9b read of {w.addr:#010x} failed ({exc}); nothing "
                "written") from None
        order = _order(raw, live_pair)
        if order is None:
            raise Refused(
                f"0x9b read at {w.addr:#010x} = {raw.hex()} disagrees with the "
                f"0x5c block value {live_pair.hex()}; refusing to write")
        if order != "ambiguous":
            orders.add(order)
    if len(orders) > 1:
        raise Refused(
            f"inconsistent 0x9b byte order across the slot ({sorted(orders)}); "
            "refusing to write")
    res.order = orders.pop() if orders else "ambiguous"
    print(f"read       0x9b x{len(plan.writes)}  every write address readable "
          f"(byte order: {res.order})")

    # guard 4 + the writes themselves (each address exactly once)
    seen: set[int] = set()
    sent: list[Step] = []
    total = len(plan.writes)
    for idx, w in enumerate(plan.writes, 1):
        if w.addr in seen:
            raise Refused(
                f"duplicate write address {w.addr:#010x}; guard 4 allows one "
                "write per address")
        assert_write_allowed(w.frame, plan.route)
        seen.add(w.addr)
        sent.append(w)
        res.writes_sent = idx
        try:
            cam.write_halfword(w.addr, w.value)
        except Exception as exc:                     # noqa: BLE001 - stop now
            raise _fail(plan, cam, opts,
                        f"write {idx}/{total} at {w.addr:#010x} failed: {exc}",
                        idx, b1, sent) from None
        print(f"write      {idx:03d}/{total:03d} {w.addr:#010x} <- "
              f"{w.value.hex()}  ack ok (not evidence)")

    # guard 3: readback decides success
    try:
        v1 = cam.read_block(plan.block_service)
        v2 = cam.read_block(plan.block_service)
    except Exception as exc:                         # noqa: BLE001
        raise _fail(plan, cam, opts,
                    f"the readback 0x5c read failed ({exc})",
                    len(sent), b1, sent) from None
    if v1 != v2:
        raise _fail(plan, cam, opts,
                    "the block changed between the two readback reads",
                    len(sent), b1, sent)
    if v1 != want:
        diff = [i for i in range(BLOCK_LEN) if v1[i] != want[i]]
        raise _fail(plan, cam, opts,
                    f"readback mismatch: {len(diff)} byte(s) differ from the "
                    f"expected block (sha256 {_sha(v1)} != {_sha(want)})",
                    len(sent), b1, sent)
    for w in plan.writes:
        try:
            raw = cam.read_halfword(w.addr)
        except Exception as exc:                     # noqa: BLE001
            raise _fail(plan, cam, opts,
                        f"the readback 0x9b read of {w.addr:#010x} failed ({exc})",
                        len(sent), b1, sent) from None
        order = _order(raw, w.value)
        if order is None:
            raise _fail(plan, cam, opts,
                        f"readback 0x9b at {w.addr:#010x} = {raw.hex()} != "
                        f"{w.value.hex()}", len(sent), b1, sent)
    res.ok = True
    res.block_after = v1
    res.slot_after = v1[off:off + ln]
    print(f"verify     0x5c x2  sha256 {_sha(v1)}  == expected")
    print(f"verify     0x9b x{len(plan.writes)}  all halfwords match")
    print(f"OK          {len(sent)}/{total} write(s) proven by readback "
          f"(ACK was not trusted)")
    return res


# --------------------------------------------------------------- CLI
def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="write_route_gx9.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--route", choices=["policy", "pubkey", "padding", "branch"],
                   help="which route to arm (branch = unreachable, prints only)")
    p.add_argument("--plan", action="store_true",
                   help="print every frame and run all offline guards "
                        "(default; sends nothing).  Combine with --restore to "
                        "plan the rollback instead of the write")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true",
                   help="write the route value (needs --yes-i-understand)")
    g.add_argument("--restore", action="store_true",
                   help="write the official value back (needs --yes-i-understand)")
    p.add_argument("--yes-i-understand", dest="yes_i_understand",
                   action="store_true",
                   help="required for --apply/--restore; RAM only, no recovery path")
    p.add_argument("--key", metavar="PATH",
                   help="64-byte P-256 public key (raw, hex or JSON); "
                        "required for --route=pubkey --apply")
    p.add_argument("--expect-fingerprint", metavar="SHA256",
                   help="expected sha256 of the key (default: the project key)")
    p.add_argument("--allow-any-key", action="store_true",
                   help="skip the project-key fingerprint check (explicit intent)")
    p.add_argument("--program", metavar="PATH",
                   help=f"decrypted program image (default {PROGRAM_DEFAULT})")
    p.add_argument("--postboot3", metavar="PATH",
                   help=f"decrypted postboot3 component (default {POSTBOOT3_DEFAULT})")
    p.add_argument("--allow-block-drift", action="store_true",
                   help="accept bytes outside the slot that differ from V1.5 "
                        "(requires --dump-block)")
    p.add_argument("--dump-block", metavar="PATH",
                   help="write the live 1 KiB block here before any write")
    p.add_argument("--auto-rollback", action="store_true",
                   help="on failure, best-effort restore of the addresses "
                        "already sent (default: print the command only)")
    p.add_argument("--report", metavar="PATH",
                   help="write a JSON evidence report here")
    return p


def _report_json(plan: Plan, mode: str, result: dict) -> dict:
    return {
        "tool": "write_route_gx9",
        "route": plan.route,
        "route_id": plan.route_spec.route_id,
        "action": plan.action,
        "mode": mode,
        "block_service": hex(plan.block_service),
        "block_offset": hex(plan.block_offset),
        "slot_len": plan.slot_len,
        "data": plan.data.hex(),
        "ref_block_sha256": _sha(plan.ref_block),
        "expected_block_sha256": _sha(plan.expected_block),
        "key_sha256": (plan.key_info or {}).get("sha256"),
        "frames": [
            {"step": i, "kind": st.kind, "op": hex(st.op), "addr": hex(st.addr),
             "value": st.value.hex() if st.value else None,
             "checksum": hex(st.checksum), "expected": st.expected}
            for i, st in enumerate(plan.steps, 1)
        ],
        "result": result,
        "rollback": plan.rollback_command(),
    }


def _print_branch() -> int:
    print(BRANCH_TEXT)
    return 0


def _write_report(path: str, plan: Plan, mode: str, result: dict) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(_report_json(plan, mode, result),
                              ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv=None, camera_factory=None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.route is None:
        parser.print_help()
        print("\nREFUSED: --route is required "
              "(policy | pubkey | padding | branch).")
        return 2
    if args.route == "branch":
        if args.apply or args.restore:
            print("REFUSED: --route=branch is registered only; it cannot be "
                  "applied or restored.", file=sys.stderr)
            return 2
        return _print_branch()
    if args.plan and args.apply:
        print("REFUSED: --plan and --apply contradict each other "
              "(--plan --restore is allowed: it plans the rollback).",
              file=sys.stderr)
        return 2

    # --plan --restore is the only way to *see* the rollback frames without
    # sending them; a bare --restore is an action and needs --yes-i-understand.
    mode = ("plan" if args.plan
            else "apply" if args.apply
            else "restore" if args.restore
            else "plan")
    action = "restore" if args.restore else "enable"
    if args.key and args.route in ("policy", "padding"):
        print(f"note: --key is ignored for --route={args.route}")
    if args.key and action == "restore":
        print("note: --key is ignored for --restore (the official key comes "
              "from the program image)")
    if mode != "plan" and not args.yes_i_understand:
        print(f"REFUSED: --{mode} needs --yes-i-understand (guard 0/5).",
              file=sys.stderr)
        print("  the camera is not opened and no frame is sent.", file=sys.stderr)
        print(f"  plan first: python port/gx9/write_route_gx9.py "
              f"--route={args.route}", file=sys.stderr)
        return 2
    if args.allow_block_drift and not args.dump_block:
        print("REFUSED: --allow-block-drift needs --dump-block <path>.",
              file=sys.stderr)
        return 2

    try:
        key = load_key(args.key) if args.key else None
        plan = build_plan(
            args.route, action, key=key,
            program_path=args.program, postboot3_path=args.postboot3,
            expect_fingerprint=args.expect_fingerprint,
            allow_any_key=args.allow_any_key)
    except (Refused, OSError, ValueError, KeyError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2

    print_plan(plan, mode)
    result = {"ok": None, "noop": False, "writes_sent": 0}
    if mode == "plan":
        result["planned"] = True
        if args.report:
            _write_report(args.report, plan, mode, result)
        return 0

    if camera_factory is not None:
        cam = camera_factory(args.route)
    else:
        try:
            dev = u9.open_camera()
        except SystemExit as exc:
            print(f"REFUSED: {exc}", file=sys.stderr)
            return 2
        cam = CameraIO(dev, args.route)

    opts = ExecOptions(allow_block_drift=args.allow_block_drift,
                       dump_block=args.dump_block,
                       auto_rollback=args.auto_rollback)
    try:
        res = execute(plan, cam, opts)
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        print("  0 write frame was sent.", file=sys.stderr)
        result.update({"ok": False, "reason": str(exc)})
        if args.report:
            _write_report(args.report, plan, mode, result)
        return 2
    except WriteFailure as exc:
        print(exc.describe(), file=sys.stderr)
        result.update({"ok": False, "reason": exc.reason,
                       "written": exc.written, "total": exc.total,
                       "progress": f"已写 {exc.written}/{exc.total}",
                       "addresses": [hex(a) for a in exc.addresses]})
        if args.report:
            _write_report(args.report, plan, mode, result)
        return 1

    result.update({"ok": True, "noop": res.noop,
                   "writes_sent": res.writes_sent,
                   "progress": (f"0/{len(plan.writes)} (already in requested "
                                "state)" if res.noop
                                else f"{res.writes_sent}/{len(plan.writes)} verified"),
                   "block_before_sha256": _sha(res.block_before)
                   if res.block_before else None,
                   "block_after_sha256": _sha(res.block_after)
                   if res.block_after else None,
                   "slot_before": res.slot_before.hex(),
                   "slot_after": res.slot_after.hex(),
                   "byte_order": res.order})
    if args.report:
        _write_report(args.report, plan, mode, result)
    if res.noop:
        print("nothing to do: the slot already holds the requested value.")
    else:
        print(f"done: {res.writes_sent}/{len(plan.writes)} write(s) verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
