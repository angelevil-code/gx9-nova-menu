#!/usr/bin/env python3
"""test_pubkey_patch.py -- offline proof for port/gx9/pubkey_patch_gx9.py.

No camera, no USB stack, no network: a frame-loopback fake device
(04da:2370 stand-in) parses the frames the tool really builds, checks their
length/checksum/opcode layout, and answers with the reply shapes documented for
GX9 (reports/usb-handlers.md, reports/proto-adopt.md).

Positive paths
    1  --inspect (explicit and no-argument default) on the official state
    2  --apply (official -> our key) then --restore (back to official)
    3  --restore when the key is already official
Negative paths (the 4 the brief asks for, plus extras)
    4  wrong fingerprint on the camera      -> inspect exit 3, apply exit 2, 0 writes
    5  write readback disagrees            -> "已写入 4/32", 5 writes, restore fixes it
    6  out-of-window / 0x70 / 0x48-write / 0x9b frames -> all refused by the guard
    7  --apply without --yes-i-understand   -> exit 2, camera never opened
    8  --apply without --key                -> exit 2, camera never opened
    9  tampered program image (profile/pointer/tag/key) -> refused before the camera
   10  key-file parsing (hex, JSON, off-curve, short) and official-key rejection
   11  0x9C ACK classification
   12  0x9b readback rejected by the camera -> inspect FAIL, nothing written
   13  restore refuses when the readback view disagrees with the 1 KiB read

usage: PYTHONIOENCODING=utf-8 python port/gx9/test_pubkey_patch.py
       (also collectable by pytest: every test_* function is self-contained)
exit 0 = all pass, 1 = a check failed.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import itertools
import json
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pubkey_patch_gx9 as pk   # noqa: E402
import usb_read as u9          # noqa: E402
import verify_signature as vs  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="gx9_pubkey_test_"))
_counter = itertools.count()


def _rel(name: str, data: bytes | None = None) -> Path:
    path = TMP / f"{next(_counter):02d}_{name}"
    if data is not None:
        path.write_bytes(data)
    return path


def check(cond: bool, label: str) -> None:
    print(("  PASS  " if cond else "  FAIL  ") + label)
    if not cond:
        raise AssertionError(label)


# The official 64-byte point at program+0x7A2BAA (out/gx9_dec/03_program.bin);
# sha256 9f1c0f68..  -- see `python port/gx9/verify_signature.py`.
OFFICIAL_KEY = bytes.fromhex(
    "5457292f06fd79bfe31382149189bfda91c46a6835f603280c632239657e051e"
    "ac5ad377c683d244717cc7b6d34fca347d9c981a2d14e29db85c667020f58f51")

# A valid, publicly documented P-256 point (RFC 6979 A.2.5).  Only used as
# "our key" in tests; no private scalar is involved anywhere in this tool.
CUSTOM_KEY = (vs.RFC6979_PUB[0].to_bytes(32, "little")
              + vs.RFC6979_PUB[1].to_bytes(32, "little"))


def build_image(key: bytes = OFFICIAL_KEY, profile_len: int = 64,
                profile_ptr: int = pk.PUB_LINK,
                tag: int = pk.PROFILE_TAG) -> bytes:
    """Synthetic `program` image with the real key/profile layout.

    Only the key bytes, the profile fields and the two referenced strings are
    populated; the tool never looks at anything else in this image.
    """
    img = bytearray(0x7A3000)          # extends past the descriptor block end
    img[pk.PUB_OFF:pk.PUB_OFF + pk.KEY_LEN] = key
    base = pk.LINK_BASE
    struct.pack_into("<I", img, pk.PROFILE_OFF + 0x18, base + 0x7A2C80)
    struct.pack_into("<I", img, pk.PROFILE_OFF + 0x50, base + 0x7A2C90)
    struct.pack_into("<I", img, pk.PROFILE_OFF + 0x54, profile_len)
    struct.pack_into("<I", img, pk.PROFILE_OFF + 0x58, profile_ptr)
    struct.pack_into("<I", img, pk.PROFILE_OFF + 0x5C, tag)
    img[0x7A2C80:0x7A2C8A] = b"panasonic\x00"
    img[0x7A2C90:0x7A2C9B] = b"ecdsa-p256\x00"
    return bytes(img)


# --------------------------------------------------------------- fake device
class FakeCamera:
    """Frame-loopback stand-in for 04da:2370.

    It parses what the tool sends (never the other way round), keeps only the
    two 1 KiB blocks the tool may touch, and refuses any frame shape it does
    not recognise -- so a tool bug shows up as a test failure, not as a write.
    """

    def __init__(self, image: bytes, runtime_key: bytes | None = None):
        self.mem = {
            pk.BLOCK: bytearray(pk.image_block(image, pk.BLOCK)),
            pk.DESC_BLOCK: bytearray(pk.image_block(image, pk.DESC_BLOCK)),
        }
        if runtime_key is not None:
            self.mem[pk.BLOCK][pk.OFF:pk.OFF + pk.KEY_LEN] = runtime_key
        self.frames: list[bytes] = []
        self.writes: list[tuple[int, int]] = []
        self.pending: tuple | None = None
        self.ignore_write: set[int] = set()
        self.lie_about: dict[int, int] = {}
        self.reject_short = False

    # -- pyusb-shaped interface
    def ctrl_transfer(self, bm, req, value, index, data=None, timeout=None):
        return 0

    def write(self, endpoint, buffer, timeout=None):
        assert endpoint == u9.EP_OUT, f"wrong OUT endpoint {endpoint:#x}"
        frame = bytes(buffer)
        self.frames.append(frame)
        self._check_frame(frame)
        op = frame[3]
        if op == 0x5C:
            start = int.from_bytes(frame[4:8], "little")
            end = int.from_bytes(frame[8:12], "little")
            if not (start == 0 and end == 0) and start not in self.mem:
                raise AssertionError(f"0x5c read of {start:#x}, outside the fake")
            self.pending = ("block", start, end)
        elif op == 0x9C:
            addr = int.from_bytes(frame[4:8], "little")
            value = int.from_bytes(frame[8:10], "little")
            self.writes.append((addr, value))
            if addr not in self.ignore_write:
                self._poke(addr, value)
            self.pending = ("ack", None, None)
        elif op == 0x9B:
            self.pending = ("short", int.from_bytes(frame[4:8], "little"), None)
        elif op == 0x48:
            assert frame[4] == 0, "the tool sent a 0x48 WRITE frame"
            self.pending = ("word", int.from_bytes(frame[6:10], "little")
                            + pk.SERVICE_ADD, None)
        else:
            raise AssertionError(f"the tool sent opcode {op:#04x}")
        return len(frame)

    def read(self, endpoint, size, timeout=None):
        assert endpoint == u9.EP_IN, f"wrong IN endpoint {endpoint:#x}"
        kind, arg, extra = self.pending
        if size == 1:
            return bytes([0x01 if kind == "block" else 0x08])
        if kind == "block":
            data = bytes(1024) if arg == 0 and extra == 0 else bytes(self.mem[arg])
            rep = bytearray(1030)
            rep[0], rep[1], rep[2], rep[3] = 0x01, 0x00, 0xFF, 0x05
            rep[4:4 + 1024] = data
            rep[1028] = u9.frame_checksum(rep)
            rep[1029] = 0x00
            return bytes(rep)
        if kind == "ack":
            rep = bytearray(16)
            rep[0], rep[2], rep[3], rep[4] = 0x08, 0xFF, 0x01, 0x00
            rep[14] = u9.frame_checksum(rep)
            rep[15] = 0x00
            return bytes(rep)
        if kind in ("short", "word"):
            if self.reject_short:
                rep = bytearray(16)
                rep[0], rep[2], rep[3], rep[4] = 0x08, 0xFF, 0x01, 0x03
                rep[14] = u9.frame_checksum(rep)
                rep[15] = 0x00
                return bytes(rep)
            value = self.lie_about.get(arg, self._peek(arg))
            rep = bytearray(16)
            if kind == "short":       # 0x9b reply: data at [4:6]
                rep[0], rep[2], rep[3] = 0x08, 0xFF, 0x36
                rep[4] = value & 0xFF
                rep[5] = value >> 8
            else:                     # 0x48 reply: width at [4], data at [5:7]
                rep[0], rep[2], rep[3], rep[4] = 0x08, 0xFF, 0x49, 0x00
                rep[5] = value & 0xFF
                rep[6] = value >> 8
            rep[14] = u9.frame_checksum(rep)
            rep[15] = 0x00
            return bytes(rep)
        raise AssertionError(f"unexpected pending reply {kind!r}")

    # -- helpers
    @staticmethod
    def _check_frame(frame: bytes) -> None:
        if len(frame) == 16:
            assert frame[0] == 0x08 and frame[1] == 0x00 and frame[2] == 0xFF
            assert frame[15] == 0x00, "short frame terminator"
            assert frame[14] == u9.frame_checksum(frame), "short frame checksum"
        elif len(frame) == 1030:
            assert frame[0] == 0x01 and frame[1] == 0x00 and frame[2] == 0xFF
            assert frame[1029] == 0x00, "block frame terminator"
            assert frame[1028] == u9.frame_checksum(frame), "block frame checksum"
        else:
            raise AssertionError(f"unexpected frame length {len(frame)}")

    def _locate(self, addr: int) -> tuple[int, int]:
        for base in self.mem:
            if base <= addr < base + 1024:
                return base, addr - base
        raise AssertionError(f"the tool touched {addr:#010x}, outside the fake")

    def _peek(self, addr: int) -> int:
        base, off = self._locate(addr)
        return int.from_bytes(self.mem[base][off:off + 2], "little")

    def _poke(self, addr: int, value: int) -> None:
        base, off = self._locate(addr)
        self.mem[base][off:off + 2] = value.to_bytes(2, "little")

    def op_frames(self, op: int) -> list[bytes]:
        return [f for f in self.frames if f[3] == op]


def run_tool(argv, cam, program: Path, factory=None):
    out = io.StringIO()
    report: dict = {}
    factory = factory or (lambda: cam)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = pk.main(list(argv) + ["--program", str(program)],
                       camera_factory=factory, report=report)
    return code, out.getvalue(), report


def never_opened():
    raise AssertionError("the camera must not be opened for this invocation")


def _keyfile(key: bytes = CUSTOM_KEY, name: str = "custom.hex") -> Path:
    return _rel(name, key.hex().encode("ascii") + b"\n")


# ------------------------------------------------------------------- tests
def test_inspect_official_and_default_mode():
    image = build_image()
    program = _rel("program_official.bin", image)
    check(pk.DESC_BLOCK == pk.BLOCK + 1024,
          "descriptor block is the NEXT 1 KiB block (0x84622C00), not the key block")
    check(pk.DESC_SERVICE - pk.BLOCK == 0x440,
          "descriptor is +0x440 from the key block start (outside its 0x400)")
    for argv in (["--inspect"], []):
        cam = FakeCamera(image)
        code, out, report = run_tool(argv, cam, program)
        label = argv or ["(no args)"]
        check(code == 0, f"inspect exit 0 for {label}")
        check(report["mode"] == "inspect", f"{label} selects inspect")
        res = report["inspect"]
        check(res["official"] is True, "official state accepted")
        check(res["key_sha256"] == pk.OFFICIAL_PUB_SHA256, "key sha256 == 9f1c0f68..")
        check(res["descriptor"]["length"] == 64, "descriptor length field = 64")
        check(res["descriptor"]["pointer"] == pk.PUB_LINK,
              "descriptor pointer field = 0x04622BAA")
        check(res["descriptor"]["tag"] == pk.PROFILE_TAG, "descriptor tag = 0x30435944")
        check(res["descriptor_block_matches_image"], "descriptor block == program image")
        check(res["probe"]["service_ok"] and res["probe"]["link_ok"],
              "0x9b (service) and 0x48 (link) read the same first halfword")
        check(res["probe"]["expected_first_halfword"] == 0x5754, "first halfword 0x5754")
        check(not cam.op_frames(0x9C), "inspect sent no 0x9c frame")
        check(len(cam.op_frames(0x5C)) == 2, "inspect read exactly two 1 KiB blocks")
        check("state" in out and "official" in out, "state printed")


def test_apply_then_restore():
    image = build_image()
    program = _rel("program_apply.bin", image)
    key_file = _keyfile()
    cam = FakeCamera(image)
    code, out, report = run_tool(
        ["--apply", "--yes-i-understand", "--key", str(key_file)], cam, program)
    check(code == 0, "apply exit 0")
    check(cam.mem[pk.BLOCK][pk.OFF:pk.OFF + pk.KEY_LEN] == CUSTOM_KEY,
          "the 64 key bytes are now our key")
    writes = cam.op_frames(0x9C)
    check(len(writes) == pk.HALFWORDS, "exactly 32 x 0x9c halfword writes")
    addrs = [int.from_bytes(f[4:8], "little") for f in writes]
    check(addrs == [pk.PUB_SERVICE + i for i in range(0, pk.KEY_LEN, 2)],
          "writes cover 0x84622BAA..0x84622BE8 in order")
    check(b"".join(f[8:10] for f in writes) == CUSTOM_KEY,
          "every halfword carries the matching key byte pair")
    check(sum(1 for f in cam.frames if f[3] == 0x9B)
          >= pk.HALFWORDS + 1, "a 0x9b readback followed every write")
    check(report["apply"]["key_sha256"] == hashlib.sha256(CUSTOM_KEY).hexdigest(),
          "report carries our key fingerprint")
    check(cam.mem[pk.DESC_BLOCK] == bytearray(pk.image_block(image, pk.DESC_BLOCK)),
          "descriptor block untouched")
    check(len(cam.op_frames(0x5C)) == 4,
          "two block reads for inspect + two for the final verification")

    code, out, report = run_tool(["--restore"], cam, program)
    check(code == 0, "restore exit 0")
    check(cam.mem[pk.BLOCK][pk.OFF:pk.OFF + pk.KEY_LEN] == OFFICIAL_KEY,
          "official key is back")
    check(cam.mem[pk.BLOCK] == bytearray(pk.image_block(image, pk.BLOCK)),
          "the whole key block equals the program image again")
    check(len(cam.op_frames(0x9C)) == 2 * pk.HALFWORDS,
          "restore sent another 32 halfword writes")
    check(report["restore"]["key_sha256"] == pk.OFFICIAL_PUB_SHA256,
          "restore reports the official fingerprint")


def test_restore_already_official():
    image = build_image()
    program = _rel("program_restore_noop.bin", image)
    cam = FakeCamera(image)
    code, out, report = run_tool(["--restore"], cam, program)
    check(code == 0, "restore exit 0")
    check(report["restore"]["already_official"] is True, "already official reported")
    check(not cam.op_frames(0x9C), "no write sent when nothing needs restoring")


def test_negative_wrong_fingerprint():
    image = build_image()
    program = _rel("program_neg_fp.bin", image)
    key_file = _keyfile()
    cam = FakeCamera(image, runtime_key=CUSTOM_KEY)
    code, out, report = run_tool(["--inspect"], cam, program)
    check(code == 3, "inspect exit 3 for a non-official key")
    check(report["inspect"]["state"] == "custom", "state reported as custom")
    check(report["inspect"]["official"] is False, "official predicate is false")
    check(report["inspect"]["key_sha256"] != pk.OFFICIAL_PUB_SHA256,
          "fingerprint differs from 9f1c0f68..")
    check("FAIL" in out, "inspect says FAIL")

    cam2 = FakeCamera(image, runtime_key=CUSTOM_KEY)
    code, out, report = run_tool(
        ["--apply", "--yes-i-understand", "--key", str(key_file)], cam2, program)
    check(code == 2, "apply refused (guard 3/5) on a non-official camera")
    check(not cam2.op_frames(0x9C), "no 0x9c frame was sent")
    check("guard 3/5" in out, "the refusal names guard 3/5")


def test_negative_readback_mismatch():
    image = build_image()
    program = _rel("program_neg_readback.bin", image)
    key_file = _keyfile()
    cam = FakeCamera(image)
    bad_addr = pk.PUB_SERVICE + 8                      # the 5th halfword
    cam.lie_about[bad_addr] = int.from_bytes(OFFICIAL_KEY[8:10], "little")  # stale
    code, out, report = run_tool(
        ["--apply", "--yes-i-understand", "--key", str(key_file)], cam, program)
    check(code == 3, "apply exit 3 on a readback mismatch")
    check("已写入 4/32，可用 --restore 回滚" in out, "partial-write message is exact")
    check(report["apply"]["written_halfwords"] == 4, "4 halfwords confirmed before the stop")
    check(len(cam.op_frames(0x9C)) == 5, "the failing halfword was sent, then the tool stopped")
    check("readback mismatch" in report["apply"]["failed"], "failure reason recorded")
    check(cam.mem[pk.BLOCK][pk.OFF:pk.OFF + 8] == CUSTOM_KEY[:8],
          "the four confirmed halfwords landed")

    code, out, report = run_tool(["--restore"], cam, program)
    check(code == 0, "restore repairs the half-patched block")
    check(cam.mem[pk.BLOCK][pk.OFF:pk.OFF + pk.KEY_LEN] == OFFICIAL_KEY,
          "official key back after a partial apply")


def test_negative_write_window():
    bad = [0x84622800, 0x84622A00, 0x84622C3E, 0x84622C40, 0x84620000,
           0x40000000, 0x00000000, 0x84622BAB, 0x84622BEA, 0x84622BEC]
    for addr in bad:
        try:
            pk.assert_write_allowed(pk.build_write_halfword(addr, 0x1234))
        except pk.Refused as exc:
            check(True, f"write to {addr:#010x} refused ({str(exc)[:52]}..)")
        else:
            check(False, f"write to {addr:#010x} was NOT refused")

    try:
        pk.assert_write_allowed(bytes(u9._short_frame(0x70, b"\x00" * 6)))
    except pk.Refused as exc:
        check("0x70" in str(exc), "opcode 0x70 refused by name")
    else:
        check(False, "opcode 0x70 was NOT refused")

    frame = bytearray(u9.build_word_read(pk.PUB_LINK))
    frame[4] = 0x01                                     # is_write = 1
    frame[10:14] = (0x1234).to_bytes(4, "little")
    frame[14] = u9.frame_checksum(frame)
    try:
        pk.assert_write_allowed(bytes(frame))
    except pk.Refused:
        check(True, "0x48 write-shaped frame refused")
    else:
        check(False, "0x48 write-shaped frame was NOT refused")

    try:
        pk.assert_write_allowed(u9.build_absolute_halfword_read(pk.PUB_SERVICE))
    except pk.Refused:
        check(True, "0x9b read frame refused by the write guard")
    else:
        check(False, "0x9b read frame was NOT refused")

    for addr in (pk.KEY_LO, pk.KEY_HI - 2):
        check(pk.assert_write_allowed(pk.build_write_halfword(addr, 0xABCD)) == addr,
              f"first/last key halfword {addr:#010x} accepted")


def test_negative_missing_yes():
    image = build_image()
    program = _rel("program_neg_yes.bin", image)
    key_file = _keyfile()
    code, out, report = run_tool(["--apply", "--key", str(key_file)], None, program,
                                 factory=never_opened)
    check(code == 2, "--apply without --yes-i-understand exits 2")
    check("--yes-i-understand" in out, "the refusal names the missing flag")
    check("guard 1/5" in out, "guard 1/5 reported")

    # usb_read.open_camera() raises SystemExit; the tool must keep the message
    # but still honour the documented 0/2/3 exit-code contract.
    def no_camera():
        raise SystemExit("Device 04da:2370 not found.")

    cam_program = _rel("program_no_camera.bin", image)
    code, out, report = run_tool(["--inspect"], None, cam_program, factory=no_camera)
    check(code == 2, "missing camera exits 2 (not 1)")
    check("not found" in out, "usb_read's hint is preserved")


def test_negative_missing_key():
    image = build_image()
    program = _rel("program_neg_key.bin", image)
    code, out, report = run_tool(["--apply", "--yes-i-understand"], None, program,
                                 factory=never_opened)
    check(code == 2, "--apply without --key exits 2")
    check("--key" in out, "the refusal names --key")
    check("guard 2/5" in out, "guard 2/5 reported")


def test_negative_tampered_image():
    cases = {
        "profile length 32": build_image(profile_len=32),
        "descriptor pointer off by 2": build_image(profile_ptr=pk.PUB_LINK - 2),
        "profile tag zero": build_image(tag=0),
        "image carries our key": build_image(CUSTOM_KEY),
    }
    for label, image in cases.items():
        program = _rel("program_tampered.bin", image)
        code, out, report = run_tool(["--inspect"], None, program,
                                     factory=never_opened)
        check(code == 2, f"{label}: refused before the camera is opened")
        check("REFUSED" in out, f"{label}: reported as REFUSED")


def test_key_loader():
    hex_file = _rel("key.hex", CUSTOM_KEY.hex().encode() + b"\n")
    check(pk.load_public_key(hex_file) == CUSTOM_KEY, "hex key file parsed")
    j1 = _rel("key1.json", json.dumps({"public_key_le": CUSTOM_KEY.hex()}).encode())
    check(pk.load_public_key(j1) == CUSTOM_KEY, "JSON public_key_le parsed")
    x = int.from_bytes(CUSTOM_KEY[:32], "little")
    y = int.from_bytes(CUSTOM_KEY[32:], "little")
    j2 = _rel("key2.json", json.dumps({"x": f"{x:064x}", "y": f"{y:064x}"}).encode())
    check(pk.load_public_key(j2) == CUSTOM_KEY, "JSON x/y parsed")
    off_curve = _rel("offcurve.hex", b"01" * 64)
    try:
        pk.load_public_key(off_curve)
    except pk.Refused:
        check(True, "off-curve key refused")
    else:
        check(False, "off-curve key accepted")
    short = _rel("short.hex", b"ab" * 20)
    try:
        pk.load_public_key(short)
    except pk.Refused:
        check(True, "short key refused")
    else:
        check(False, "short key accepted")

    official_file = _rel("official.hex", OFFICIAL_KEY.hex().encode() + b"\n")
    image = build_image()
    program = _rel("program_neg_official_key.bin", image)
    cam = FakeCamera(image)
    code, out, report = run_tool(
        ["--apply", "--yes-i-understand", "--key", str(official_file)], cam, program)
    check(code == 2, "the official key as --key is refused")
    check(not cam.op_frames(0x9C), "nothing written")


def _ack(status: int = 0, opcode: int = 0x01, break_sum: bool = False) -> bytes:
    reply = bytearray(16)
    reply[0], reply[2], reply[3], reply[4] = 0x08, 0xFF, opcode, status
    reply[14] = u9.frame_checksum(reply)
    reply[15] = 0x00
    if break_sum:
        reply[14] ^= 0xFF
    return bytes(reply)


def test_write_ack_classification():
    fatal, status, warning = pk.validate_write_ack(_ack())
    check(not fatal and status == 0 and warning is None, "documented ACK accepted")
    fatal, status, warning = pk.validate_write_ack(_ack(status=0x03))
    check(bool(fatal) and "status 0x03" in fatal[0], "non-zero status is fatal")
    fatal, _, _ = pk.validate_write_ack(_ack(break_sum=True))
    check(bool(fatal) and any("checksum" in p for p in fatal), "bad checksum is fatal")
    fatal, _, warning = pk.validate_write_ack(_ack(opcode=0x49))
    check(not fatal and warning is not None, "unknown-but-framed opcode warns, readback decides")
    fatal, _, _ = pk.validate_write_ack(b"\x08\x00\xff\x01")
    check(bool(fatal), "short reply is fatal")


def test_negative_readback_rejected_by_camera():
    image = build_image()
    program = _rel("program_neg_9b.bin", image)
    key_file = _keyfile()
    cam = FakeCamera(image)
    cam.reject_short = True
    code, out, report = run_tool(["--inspect"], cam, program)
    check(code == 3, "inspect FAILs when 0x9b answers status 0x03")
    check("FAIL" in out, "failure printed")

    cam2 = FakeCamera(image)
    cam2.reject_short = True
    code, out, report = run_tool(
        ["--apply", "--yes-i-understand", "--key", str(key_file)], cam2, program)
    check(code == 3, "apply stops when the readback view is dead")
    check(not cam2.op_frames(0x9C), "no blind write was attempted")


def test_negative_restore_readback_disagrees():
    image = build_image()
    program = _rel("program_neg_restore.bin", image)
    cam = FakeCamera(image, runtime_key=CUSTOM_KEY)
    cam.lie_about[pk.PUB_SERVICE] = int.from_bytes(OFFICIAL_KEY[:2], "little")
    code, out, report = run_tool(["--restore"], cam, program)
    check(code == 2, "restore refuses when readback and the 1 KiB block disagree")
    check(not cam.op_frames(0x9C), "restore wrote nothing")


TESTS = [
    ("inspect (official, explicit + default)", test_inspect_official_and_default_mode),
    ("apply then restore", test_apply_then_restore),
    ("restore when already official", test_restore_already_official),
    ("NEG wrong fingerprint", test_negative_wrong_fingerprint),
    ("NEG readback mismatch", test_negative_readback_mismatch),
    ("NEG write window / 0x70 / 0x48-write / 0x9b", test_negative_write_window),
    ("NEG missing --yes-i-understand", test_negative_missing_yes),
    ("NEG missing --key", test_negative_missing_key),
    ("NEG tampered program image", test_negative_tampered_image),
    ("key file parsing", test_key_loader),
    ("0x9c ACK classification", test_write_ack_classification),
    ("NEG 0x9b rejected by the camera", test_negative_readback_rejected_by_camera),
    ("NEG restore readback disagreement", test_negative_restore_readback_disagrees),
]


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    failed: list[str] = []
    for name, fn in TESTS:
        print(f"\n=== {name} ===")
        try:
            fn()
        except AssertionError as exc:
            print(f"  FAIL  {exc}")
            failed.append(name)
        except Exception as exc:          # noqa: BLE001 - a crash is a failure
            import traceback
            traceback.print_exc()
            failed.append(f"{name} ({type(exc).__name__})")
    total = len(TESTS)
    print(f"\n{'FAILED' if failed else 'ALL PASS'}: {total - len(failed)}/{total} "
          "test groups, no camera was opened")
    if failed:
        print("failed: " + ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
