#!/usr/bin/env python3
"""test_write_route.py -- offline loopback proof for port/gx9/write_route_gx9.py.

No camera, no USB stack, no network.  A FakeCamera owns the 1 KiB blocks, gets
handed the frames the tool really built, and can be told to lie (ACK without
writing, disagreeing halfword view, drift, mid-run timeout, unstable block).

Coverage
    plan/apply/restore x policy  (Route B, 2 B)
    plan/apply/restore x pubkey  (Route A, 64 B = 32 halfwords)
    plan/apply/restore x padding (Stage 1, a5 5a -> ff ff)
    plan mode opens no camera and prints every frame with address/value/checksum
    noop when the slot already holds the requested value

Negative paths (17, every one must refuse *before* the offending frame)
    1  write address outside the policy whitelist      -> blocked before ANY frame
    2  write address outside the pubkey 64-byte span   -> blocked (inside the block window)
    3  write to address 0x40000000                     -> blocked
    4  opcode 0x70 frame                               -> blocked
    5  0x48 write-selector frame                       -> blocked (and by usb_read too)
    6  block unreadable (0x5c fails)                   -> nothing written
    7  0x9b view disagrees with the 0x5c block         -> nothing written
    8  block unstable between two 0x5c reads           -> nothing written
    9  block drift outside the slot                     -> refused unless dumped+accepted
    10 --allow-block-drift without --dump-block         -> refused
    11 ACK received but the value did not change        -> "已写 1/1" + rollback command
    12 mid-run transport failure                        -> "已写 3/32", stops immediately
    13 duplicate write address in a mutated plan        -> blocked before any frame
    14 pubkey fingerprint is not the project key        -> refused (override is explicit)
    15 key is not a point on P-256                      -> refused
    16 the official key passed to --apply                -> refused (use --restore)
    17 tampered offline program image                    -> refused before the camera
    plus: --apply without --yes-i-understand, --route=pubkey --apply without --key,
          --route=branch --apply, --route=branch itself (prints only)

usage: PYTHONIOENCODING=utf-8 python port/gx9/test_write_route.py
       (also collectable by pytest: every test_* function is self-contained)
exit 0 = all pass, 1 = a check failed.
"""
from __future__ import annotations

import contextlib
import functools
import hashlib
import io
import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usb_read as u9          # noqa: E402
import verify_signature as vs  # noqa: E402
import write_route_gx9 as wr   # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="gx9_write_route_test_"))
NEGATIVES: list[str] = []


def check(cond: bool, label: str) -> None:
    print(("  PASS  " if cond else "  FAIL  ") + label)
    if not cond:
        raise AssertionError(label)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def quiet(fn):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn()


def capture(fn):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = fn()
    return rc, out.getvalue(), err.getvalue()


def never(_route):
    raise AssertionError("the camera was opened (it must not be)")


def expect_refused(fn, label: str, needle: str | None = None) -> wr.Refused:
    NEGATIVES.append(label)
    try:
        fn()
    except wr.Refused as exc:
        text = str(exc)
        ok = needle is None or needle in text
        msg = f"{label}  -> {text.splitlines()[0]}"
        check(ok, msg if ok else f"{msg}  [missing {needle!r}]")
        return exc
    raise AssertionError(f"{label} (was NOT refused)")


def expect_usb_refused(fn, label: str, needle: str | None = None) -> None:
    """usb_read's Refused subclasses SystemExit, so it needs its own catcher."""
    NEGATIVES.append(label)
    try:
        fn()
    except SystemExit as exc:
        text = str(exc)
        ok = needle is None or needle in text
        msg = f"{label}  -> {text.splitlines()[0]}"
        check(ok, msg if ok else f"{msg}  [missing {needle!r}]")
        return
    raise AssertionError(f"{label} (was NOT refused)")


def expect_write_failure(fn, label: str) -> wr.WriteFailure:
    NEGATIVES.append(label)
    try:
        fn()
    except wr.WriteFailure as exc:
        print(f"  PASS  {label}  -> 已写 {exc.written}/{exc.total}")
        return exc
    raise AssertionError(f"{label} (no WriteFailure was raised)")


# --------------------------------------------------------------- fixtures
@functools.lru_cache(maxsize=None)
def ref_block(route: str) -> bytes:
    spec = wr.ROUTES[route]
    return wr.load_official_block(spec, wr.PROGRAM_DEFAULT, wr.POSTBOOT3_DEFAULT)


def block_addr(route: str) -> int:
    return wr.ROUTES[route].block_service


class FakeCamera:
    """Loopback stand-in for CameraIO.  Blocks are the only memory model."""

    def __init__(self, blocks: dict[int, bytes], *, ignore_writes: bool = False,
                 halfword_garbage: bool = False, fail_block_read: bool = False,
                 raise_on_write_index: int | None = None,
                 damage_slot_after_write: bool = False,
                 block_change_between_reads: bool = False):
        self.blocks = {a: bytearray(b) for a, b in blocks.items()}
        self.ignore_writes = ignore_writes
        self.halfword_garbage = halfword_garbage
        self.fail_block_read = fail_block_read
        self.raise_on_write_index = raise_on_write_index
        self.damage_slot_after_write = damage_slot_after_write
        self.block_change_between_reads = block_change_between_reads
        self.frames: list[tuple] = []
        self.n_blocks = 0
        self.n_writes = 0

    def read_block(self, addr: int) -> bytes:
        self.frames.append(("block", addr))
        if self.fail_block_read:
            raise wr.ProtocolProblem("0x5c: no reply")
        self.n_blocks += 1
        blk = self.blocks.get(addr)
        if blk is None:
            raise wr.ProtocolProblem(f"0x5c: no block at {addr:#x}")
        if self.block_change_between_reads and self.n_blocks == 2:
            blk = bytearray(blk)
            blk[0x10] ^= 0xFF
        return bytes(blk)

    def read_halfword(self, addr: int) -> bytes:
        self.frames.append(("halfword", addr))
        if self.halfword_garbage:
            return b"\xde\xad"
        base = addr & ~0x3FF
        off = addr - base
        blk = self.blocks.get(base)
        if blk is None:
            raise wr.ProtocolProblem(f"0x9b: no block at {base:#x}")
        return bytes(blk[off:off + 2])

    def write_halfword(self, addr: int, data: bytes) -> int:
        self.frames.append(("write", addr, bytes(data)))
        self.n_writes += 1
        if self.raise_on_write_index == self.n_writes:
            raise wr.ProtocolProblem("bulk IN timed out after the frame was sent")
        if self.ignore_writes:
            return 0
        base = addr & ~0x3FF
        off = addr - base
        self.blocks[base][off:off + 2] = bytes(data)
        if self.damage_slot_after_write:
            self.blocks[base][off] ^= 0x01
        return 0


def camera(route: str, **kw) -> FakeCamera:
    return FakeCamera({block_addr(route): ref_block(route)}, **kw)


def slot(route: str, cam: FakeCamera) -> bytes:
    spec = wr.ROUTES[route]
    blk = cam.blocks[spec.block_service]
    return bytes(blk[spec.block_offset:spec.block_offset + spec.slot_len])


def key_file(data: bytes, name: str) -> Path:
    p = TMP / name
    p.write_text(json.dumps({"public_key_le": data.hex()}), encoding="utf-8")
    return p


# --------------------------------------------------------------- positive
def test_plan_policy_prints_frames_and_opens_no_camera() -> None:
    rc, out, err = capture(lambda: wr.main(["--route=policy"],
                                           camera_factory=never))
    check(rc == 0, "policy plan exits 0")
    check("0800ff9c1a80f183010000000000aa00" in out,
          "the 0x9c frame is printed with address, value and checksum 0xaa")
    check("0800ff9b1a80f183000000000000a800" in out,
          "the 0x9b read-before-write frame is printed")
    check("0100ff5c0080f1830084f183" in out,
          "the 0x5c block frame is printed (start/end window)")
    check("1 write(s), 0 frame sent" in out, "plan states 0 frame sent")
    check(err == "", "plan writes nothing to stderr")


def test_plan_pubkey_is_32_writes_and_all_legal() -> None:
    plan = wr.build_plan("pubkey", "enable", key=wr.project_key())
    check(len(plan.writes) == 32, "pubkey plan has 32 halfword writes")
    check(len(plan.steps) == 100, "pubkey plan has 100 frames (reads 68)")
    check(plan.read_frames == 68, "68 read frames in the pubkey plan")
    lo, hi = wr.ROUTES["pubkey"].slot_span
    check(all(lo <= w.addr and w.addr + 2 <= hi for w in plan.writes),
          "every pubkey write is inside 0x84622BAA..0x84622BEA")
    check(all(w.checksum == u9.frame_checksum(w.frame) for w in plan.steps),
          "every planned frame has a valid checksum")
    check(plan.expected_block[0x3AA:0x3EA] == wr.project_key(),
          "the expected block carries the project key at +0x3AA")
    check(sha(plan.expected_block) ==
          "2814c6c380a6b43f5ef792a6bb13f74eff48e069af4458a00502e9689f451807",
          "expected pubkey block hash == the documented custom hash 2814c6c3")


def test_plan_padding_is_byte_identical_to_the_lfr_capture() -> None:
    plan = wr.build_plan("padding", "enable")
    frame = plan.writes[0].frame
    check(frame.hex() == "0800ff9c20003785a55a000000007600",
          "the Stage 1 write frame is byte-identical to the real GX9 lfr capture")
    check(plan.writes[0].checksum == 0x76, "checksum 0x76 (same as the capture)")
    check(wr.ROUTES["padding"].block_offset == 0x20, "the pad is at block +0x20")
    check(ref_block("padding")[0x20:0x22] == b"\xff\xff",
          "the offline postboot3 pad is FF FF")


def test_policy_apply_then_restore() -> None:
    cam = camera("policy")
    plan = wr.build_plan("policy", "enable")
    with contextlib.redirect_stdout(io.StringIO()):
        res = wr.execute(plan, cam)
    check(res.ok and not res.noop and res.writes_sent == 1,
          "policy apply writes 1/1 and verifies")
    check(slot("policy", cam) == b"\x01\x00", "policy slot is 01 00")
    check(sha(bytes(cam.blocks[block_addr("policy")])) ==
          "8a5680e0960c7c82c9be0cc18acb786159423383c662a4c89d61ea897d362321",
          "policy block hash == the documented enabled hash 8a5680e0")
    kinds = [f[0] for f in cam.frames]
    check(kinds == ["block", "block", "halfword", "write", "block", "block",
                    "halfword"],
          "frame order: 0x5c x2 -> 0x9b guard -> 0x9c -> 0x5c x2 -> 0x9b")
    with contextlib.redirect_stdout(io.StringIO()):
        res2 = wr.execute(wr.build_plan("policy", "restore"), cam)
    check(res2.ok and res2.writes_sent == 1, "policy restore writes 1/1")
    check(slot("policy", cam) == b"\x00\x00", "policy slot is back to 00 00")
    check(sha(bytes(cam.blocks[block_addr("policy")])) ==
          wr.ROUTES["policy"].official_block_sha256,
          "policy block hash is back to the official c71ef6f5")


def test_pubkey_apply_then_restore() -> None:
    cam = camera("pubkey")
    key = wr.project_key()
    plan = wr.build_plan("pubkey", "enable", key=key)
    with contextlib.redirect_stdout(io.StringIO()):
        res = wr.execute(plan, cam)
    check(res.ok and res.writes_sent == 32, "pubkey apply writes 32/32")
    check(slot("pubkey", cam) == key, "pubkey slot holds the project key")
    check(sha(bytes(cam.blocks[block_addr("pubkey")])) ==
          "2814c6c380a6b43f5ef792a6bb13f74eff48e069af4458a00502e9689f451807",
          "pubkey block hash == the documented custom hash 2814c6c3")
    with contextlib.redirect_stdout(io.StringIO()):
        res2 = wr.execute(wr.build_plan("pubkey", "restore"), cam)
    check(res2.ok and res2.writes_sent == 32, "pubkey restore writes 32/32")
    check(slot("pubkey", cam) == ref_block("pubkey")[0x3AA:0x3EA],
          "pubkey slot holds the official point again")
    check(slot("pubkey", cam).hex().startswith("5457292f06fd79bf"),
          "the restored point starts with the official 5457292f")


def test_padding_apply_then_restore() -> None:
    cam = camera("padding")
    with contextlib.redirect_stdout(io.StringIO()):
        res = wr.execute(wr.build_plan("padding", "enable"), cam)
    check(res.ok and res.writes_sent == 1, "padding apply writes 1/1")
    check(slot("padding", cam) == b"\xa5\x5a", "pad is a5 5a")
    with contextlib.redirect_stdout(io.StringIO()):
        res2 = wr.execute(wr.build_plan("padding", "restore"), cam)
    check(res2.ok and res2.writes_sent == 1, "padding restore writes 1/1")
    check(slot("padding", cam) == b"\xff\xff", "pad is FF FF again")
    check(sha(bytes(cam.blocks[block_addr("padding")])) ==
          wr.ROUTES["padding"].official_block_sha256,
          "postboot3 block hash is back to the official 1d9f0f5e")


def test_noop_when_slot_already_requested() -> None:
    cam = camera("policy")
    cam.blocks[block_addr("policy")][0x1A:0x1C] = b"\x01\x00"
    with contextlib.redirect_stdout(io.StringIO()):
        res = wr.execute(wr.build_plan("policy", "enable"), cam)
    check(res.ok and res.noop and res.writes_sent == 0,
          "policy apply on an already-enabled slot is a no-op")
    check(cam.n_writes == 0, "no write frame was sent")
    # restore on an official slot is a no-op too
    cam2 = camera("policy")
    with contextlib.redirect_stdout(io.StringIO()):
        res2 = wr.execute(wr.build_plan("policy", "restore"), cam2)
    check(res2.ok and res2.noop and cam2.n_writes == 0,
          "policy restore on an official slot is a no-op")


# --------------------------------------------------------------- negatives
def test_negative_bad_policy_address_blocked_before_any_frame() -> None:
    plan = wr.build_plan("policy", "enable")
    bad = replace(plan.writes[0], addr=0x83F1801C,
                  frame=wr.build_halfword_write(0x83F1801C, b"\x01\x00"))
    badplan = replace(plan, writes=[bad], steps=[])
    cam = camera("policy")
    expect_refused(lambda: wr.execute(badplan, cam),
                   "write address outside the policy whitelist is refused",
                   "outside the policy whitelist")
    check(cam.frames == [],
          "the bad address is blocked BEFORE any frame (read or write) is sent")


def test_negative_bad_pubkey_address_blocked() -> None:
    plan = wr.build_plan("pubkey", "enable", key=wr.project_key())
    # inside the block whitelist but outside the 64-byte slot (the profile base)
    bad = replace(plan.writes[0], addr=0x84622BEC,
                  frame=wr.build_halfword_write(0x84622BEC, b"\x01\x00"))
    cam = camera("pubkey")
    mutated = replace(plan, writes=[bad] + plan.writes[1:], steps=[])
    expect_refused(lambda: wr.execute(mutated, cam),
                   "write to the profile base (inside the block, outside the slot) "
                   "is refused", "outside the pubkey write span")
    check(cam.frames == [], "nothing was sent for the out-of-slot write")


def test_negative_hard_denied_addresses_and_opcodes() -> None:
    expect_refused(
        lambda: wr.assert_write_allowed(
            wr.build_halfword_write(0x40000000, b"\x00\x00"), "pubkey"),
        "address 0x40000000 is refused", "froze the camera")
    f70 = bytearray(16)
    f70[0], f70[2], f70[3] = 0x08, 0xFF, 0x70
    f70[14] = u9.frame_checksum(f70)
    expect_refused(lambda: wr.assert_write_allowed(bytes(f70), "policy"),
                   "opcode 0x70 is refused", "0x70")
    f48 = bytearray(16)
    f48[0], f48[2], f48[3], f48[4], f48[5] = 0x08, 0xFF, 0x48, 0x01, 0x00
    f48[6:10] = (0x04622BAA).to_bytes(4, "little")
    f48[10:12] = b"\x01\x00"
    f48[14] = u9.frame_checksum(f48)
    expect_refused(lambda: wr.assert_write_allowed(bytes(f48), "pubkey"),
                   "a 0x48 write-mode frame is refused", "0x48")
    expect_usb_refused(lambda: u9.assert_read_only(bytes(f48)),
                       "usb_read also refuses the 0x48 write selector")


def test_negative_block_unreadable() -> None:
    cam = camera("policy", fail_block_read=True)
    expect_refused(lambda: wr.execute(wr.build_plan("policy", "enable"), cam),
                   "unreadable 1 KiB block -> nothing written", "no reply")
    check(cam.n_writes == 0 and not any(f[0] == "write" for f in cam.frames),
          "no write frame was sent")


def test_negative_halfword_view_disagrees() -> None:
    cam = camera("policy", halfword_garbage=True)
    expect_refused(lambda: wr.execute(wr.build_plan("policy", "enable"), cam),
                   "0x9b value disagreeing with the 0x5c block stops the run",
                   "disagrees with the 0x5c block")
    check(cam.n_writes == 0, "nothing was written when the two read views disagree")


def test_negative_unstable_block() -> None:
    cam = camera("policy", block_change_between_reads=True)
    expect_refused(lambda: wr.execute(wr.build_plan("policy", "enable"), cam),
                   "a block that changes between two 0x5c reads is refused",
                   "unstable")
    check(cam.n_writes == 0, "nothing was written for an unstable block")


def test_negative_block_drift_needs_explicit_acceptance_and_dump() -> None:
    drifted = bytearray(ref_block("policy"))
    drifted[0x30] ^= 0xFF                       # owner byte outside the slot
    cam = FakeCamera({block_addr("policy"): bytes(drifted)})
    expect_refused(lambda: wr.execute(wr.build_plan("policy", "enable"), cam),
                   "bytes outside the slot differing from V1.5 are refused",
                   "outside the write slot differ")
    check(cam.n_writes == 0, "drift stopped the run before any write")
    expect_refused(
        lambda: wr.execute(wr.build_plan("policy", "enable"), cam,
                           wr.ExecOptions(allow_block_drift=True)),
        "--allow-block-drift without --dump-block is refused", "--dump-block")
    dump = TMP / "drift_block.bin"
    with contextlib.redirect_stdout(io.StringIO()):
        res = wr.execute(wr.build_plan("policy", "enable"), cam,
                         wr.ExecOptions(allow_block_drift=True,
                                        dump_block=str(dump)))
    check(res.ok and res.writes_sent == 1, "drift accepted -> the write proceeds")
    check(dump.exists() and dump.read_bytes() == bytes(drifted),
          "the live block was dumped exactly as read")
    check(slot("policy", cam) == b"\x01\x00", "the slot was written")


def test_negative_ack_but_value_unchanged() -> None:
    cam = camera("policy", ignore_writes=True)
    exc = expect_write_failure(
        lambda: wr.execute(wr.build_plan("policy", "enable"), cam),
        "an ACK without the value changing is a failure")
    check(exc.written == 1 and exc.total == 1, "reports 已写 1/1")
    check("已写 1/1" in exc.describe(), "the report contains '已写 N/M'")
    check("--restore --route=policy --yes-i-understand" in exc.describe(),
          "the report contains the exact rollback command")
    check("断电" in exc.describe(), "the report mentions the power-cycle fallback")
    check(cam.n_writes == 1, "the write was sent exactly once (no retry)")


def test_negative_partial_write_stops_at_the_failing_frame() -> None:
    cam = camera("pubkey", raise_on_write_index=3)
    exc = expect_write_failure(
        lambda: wr.execute(wr.build_plan("pubkey", "enable",
                                        key=wr.project_key()), cam),
        "a mid-run transport failure stops immediately")
    check(exc.written == 3 and exc.total == 32, "reports 已写 3/32")
    check(len(exc.addresses) == 3, "the three attempted addresses are listed")
    check("已写 3/32" in exc.describe(), "describe() carries 已写 3/32")
    check("--restore --route=pubkey --yes-i-understand" in exc.describe(),
          "rollback command names the pubkey route")
    check(cam.n_writes == 3, "exactly three frames were sent; no retry followed")


def test_negative_mutated_plan_is_refused_before_any_frame() -> None:
    plan = wr.build_plan("pubkey", "enable", key=wr.project_key())
    dup = replace(plan, writes=[plan.writes[0], plan.writes[0]],
                  steps=[])
    cam = camera("pubkey")
    expect_refused(lambda: wr.execute(dup, cam),
                   "a mutated plan with a duplicate/repeated write is refused",
                   "nothing sent")
    check(cam.frames == [], "no frame was sent for the mutated plan")


def test_negative_pubkey_fingerprint_mismatch() -> None:
    other = (vs.RFC6979_PUB[0].to_bytes(32, "little")
             + vs.RFC6979_PUB[1].to_bytes(32, "little"))
    expect_refused(
        lambda: wr.build_plan("pubkey", "enable", key=other),
        "a key that is not the project key is refused by fingerprint",
        "not the project key")
    plan = wr.build_plan("pubkey", "enable", key=other, allow_any_key=True)
    check(plan.data == other, "--allow-any-key accepts the key explicitly")
    fp = sha(other)
    plan2 = wr.build_plan("pubkey", "enable", key=other,
                          expect_fingerprint=fp)
    check(plan2.data == other, "--expect-fingerprint <sha256> accepts the key")
    expect_refused(
        lambda: wr.build_plan("pubkey", "enable", key=other,
                              expect_fingerprint="00" * 32),
        "a wrong --expect-fingerprint is refused", "expect-fingerprint")


def test_negative_bad_key_material() -> None:
    expect_refused(lambda: wr.build_plan("pubkey", "enable", key=b"\x00" * 64),
                   "an all-zero key is not a P-256 point",
                   "not a point on P-256")
    p = TMP / "short_key.bin"
    p.write_bytes(b"\x01" * 10)
    expect_refused(lambda: wr.load_key(p), "a 10-byte key file is refused",
                   "no 64-byte public key")
    expect_refused(
        lambda: wr.build_plan("pubkey", "enable", key=ref_block("pubkey")[0x3AA:0x3EA]),
        "the official key passed to --apply is refused (use --restore)",
        "official Panasonic key")


def test_negative_tampered_offline_image() -> None:
    img = bytearray(wr.PROGRAM_DEFAULT.read_bytes()[:0x98400])
    img[0x9801A:0x9801C] = b"\x07\x00"
    p = TMP / "tampered_program.bin"
    p.write_bytes(bytes(img))
    expect_refused(lambda: wr.build_plan("policy", "enable", program_path=p),
                   "a tampered program image is refused before the camera",
                   "not the V1.5 block")


def test_negative_apply_without_yes_or_key() -> None:
    calls: list[str] = []

    def factory(route):
        calls.append(route)
        raise AssertionError("camera opened")

    rc, out, err = capture(lambda: wr.main(["--route=policy", "--apply"],
                                           camera_factory=factory))
    check(rc == 2, "--apply without --yes-i-understand exits 2")
    check("--yes-i-understand" in err, "the refusal names --yes-i-understand")
    check(calls == [], "the camera was never opened")
    rc, out, err = capture(lambda: wr.main(
        ["--route=pubkey", "--apply", "--yes-i-understand"],
        camera_factory=factory))
    check(rc == 2, "--route=pubkey --apply without --key exits 2")
    check("--key" in err, "the refusal names --key")
    check(calls == [], "the camera was never opened")


def test_negative_branch_is_not_applicable() -> None:
    rc, out, err = capture(lambda: wr.main(["--route=branch"]))
    check(rc == 0, "--route=branch exits 0")
    check("UNREACHABLE, NOT IMPLEMENTED" in out, "branch prints the reason")
    check("0 frames" in out, "branch states that it sent 0 frames")
    rc, out, err = capture(lambda: wr.main(["--route=branch", "--apply"]))
    check(rc == 2, "--route=branch --apply is refused")


def test_auto_rollback_restores_the_partial_slot() -> None:
    cam = camera("pubkey", raise_on_write_index=3)
    plan = wr.build_plan("pubkey", "enable", key=wr.project_key())
    exc = expect_write_failure(
        lambda: wr.execute(plan, cam, wr.ExecOptions(auto_rollback=True)),
        "--auto-rollback restores the addresses already sent")
    check(exc.written == 3 and exc.total == 32, "still reports 已写 3/32")
    check(bytes(cam.blocks[block_addr("pubkey")]) == ref_block("pubkey"),
          "the block is byte-identical to the pre-run official block again")
    check(len(cam.frames) > 35, "the rollback used dedicated 0x9c frames")


# --------------------------------------------------------------- CLI
def test_cli_apply_success_and_failure_output() -> None:
    cam = camera("policy")
    rc, out, err = capture(lambda: wr.main(
        ["--route=policy", "--apply", "--yes-i-understand"],
        camera_factory=lambda r: cam))
    check(rc == 0 and "1/1 write(s) verified" in out,
          "CLI apply succeeds and reports 1/1 verified")
    check(cam.n_writes == 1, "the camera received exactly one write")
    cam = camera("policy", ignore_writes=True)
    rc, out, err = capture(lambda: wr.main(
        ["--route=policy", "--apply", "--yes-i-understand"],
        camera_factory=lambda r: cam))
    check(rc == 1, "CLI apply fails with exit 1 when the readback disagrees")
    check("已写 1/1" in err, "the CLI prints '已写 N/M' on failure")
    check("--restore --route=policy --yes-i-understand" in err,
          "the CLI prints the rollback command")


def test_cli_plan_restore_is_a_plan_not_a_write() -> None:
    rc, out, err = capture(lambda: wr.main(
        ["--route=pubkey", "--restore", "--plan"], camera_factory=never))
    check(rc == 0, "--plan --restore exits 0 without a camera")
    check("action      : restore" in out, "the plan shows the restore action")
    check("32 write(s), 0 frame sent" in out, "the restore plan is 32 writes, none sent")
    rc, out, err = capture(lambda: wr.main(
        ["--route=policy", "--plan", "--apply"], camera_factory=never))
    check(rc == 2 and "--plan" in err, "--plan --apply is refused as contradictory")


def test_cli_report_json() -> None:
    rp = TMP / "plan_report.json"
    rc, out, err = capture(lambda: wr.main(
        ["--route=policy", "--report", str(rp)], camera_factory=never))
    check(rc == 0 and rp.exists(), "plan --report writes a JSON file")
    doc = json.loads(rp.read_text(encoding="utf-8"))
    check(doc["route"] == "policy" and doc["mode"] == "plan",
          "the report names route and mode")
    check(len(doc["frames"]) == 7, "the report carries all 7 planned frames")
    check(doc["frames"][3]["op"] == "0x9c"
          and doc["frames"][3]["addr"] == "0x83f1801a",
          "the report identifies the write frame")


# --------------------------------------------------------------- runner
def main() -> int:
    tests = [(name, fn) for name, fn in sorted(globals().items())
             if name.startswith("test_") and callable(fn)]
    failed: list[str] = []
    for name, fn in tests:
        print(f"\n=== {name}")
        try:
            fn()
        except Exception as exc:                     # noqa: BLE001
            failed.append(name)
            print(f"  FAIL  {name}: {exc}")
    print(f"\nnegative paths exercised: {len(NEGATIVES)} "
          f"({len(set(NEGATIVES))} distinct)")
    if len(NEGATIVES) < 8:
        failed.append("fewer than 8 negative paths")
        print("  FAIL  fewer than 8 negative paths")
    print(f"\n{len(tests) - len(failed)}/{len(tests)} tests passed")
    if failed:
        print("FAILED: " + ", ".join(failed))
        return 1
    print("all write-route guards hold offline; no camera was contacted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
