#!/usr/bin/env python3
"""pubkey_patch_gx9 -- temporarily replace the GX9 update-verification P-256
public key in service RAM.

RAM only.  Nothing is written to flash by this tool, so a power cycle restores
the official key.  Port of repo/installer/project/gx80_pubkey_patch.py (GX80
v1.2, verified on real hardware) with the GX9 address map re-derived from the
decrypted V1.5 program image and re-checked byte for byte.

Default is read-only:  no arguments == --inspect (read the block, check the
official key fingerprint 9f1c0f68.., print the descriptor, write nothing).

    --inspect   read-only: 1 KiB blocks + descriptor + key fingerprint
    --apply     needs --yes-i-understand and --key; inspect must pass, then
                32 halfword writes with a readback after every one, then a
                whole-block readback plus fingerprint assertion
    --restore   write the official key back (taken from the program image on
                disk, no network) and verify

Address map (each step re-derived here; the numbers are not copied on faith):

    * `program` is linked at 0x03E80000 (verify_signature.GX9_LINK_BASE, the
      loader3 literal) and the service interface sees that image at
      link + 0x80000000, so 0x04622BAA -> 0x84622BAA.
    * the firmware's P-256 point is at program+0x7A2BAA:
          0x04622BAA - 0x03E80000 = 0x7A2BAA
      sha256 = 9f1c0f68e2ba... (re-derived: `python port/gx9/verify_signature.py`).
    * the 1 KiB block holding it starts at 0x84622BAA & ~0x3FF = 0x84622800,
      so the point sits at +0x3AA .. +0x3EA = 32 halfwords.
    * the key profile starts at 0x04622BEC (GX9_PROFILE_OFFSET); its +0x50
      pointer resolves to "ecdsa-p256", +0x54 = 0x40 (length), +0x58 =
      0x04622BAA (pointer to the point), +0x5C = 0x30435944 ("DYC0").
      The {length, pointer} pair is the descriptor at 0x04622C40.
    * *** 0x04622C40 is NOT in the key block. ***
          0x84622C40 - 0x84622800 = 0x440  > 0x3FF
      so the descriptor lives in the NEXT 1 KiB block, 0x84622C00, at +0x40.
      (The GX80 template could read key and descriptor from one block because
      its descriptor was at +0x114; GX9's arithmetic does not allow that.  A
      "+0x3C0 in the key block" would be 0x84622BC0, i.e. *inside* the 64 key
      bytes.)  The profile *base* 0x04622BEC does share the key block, at
      +0x3EC; the tool reads both blocks.
    * the only writable span is the 64-byte key:
          0x84622BAA .. 0x84622BEA  (32 x u16, inside 0x84622800..0x84622C40)

Hard prohibitions, checked on every single outbound frame:

    * opcode 0x70 (froze a real camera) and every opcode that is not the
      allow-listed 0x9C write or a usb_read read opcode;
    * address 0x40000000 (froze a real camera) and anything below the service
      window 0x80000000, i.e. there is no flash/refresh path at all;
    * any write outside the 64-byte key span (a supervisor-level `strh` to an
      unmapped address is not "safely rejected": it aborts the dispatcher);
    * 0x48 with is_write=1: the read opcode has a write mode and this tool
      never uses it.  The reads themselves go through usb_read.exchange
      unchanged, so usb_read.assert_read_only re-checks them.

USB layer: none is written here.  Reads call usb_read.exchange() as-is.  The
0x9C write is refused by usb_read on purpose, so write frames repeat the same
six-step bulk sequence with the same endpoints/settle/timeout constants
(u9.EP_OUT, u9.EP_IN, u9.SETTLE_S, u9.TIMEOUT_MS -- there is no DEFAULT_TIMEOUT
in this project; the constant is TIMEOUT_MS = 1500).

The 0x9C handler (0x053FB4AE) has no alignment, range, area or service-flag
check: addr = frame[4:8], value = frame[8:10], `strh`, then ACK(0x01).  The
per-write readback below is therefore the only thing standing between a typo
and a dead dispatcher.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
import time
from pathlib import Path

# Same directory.  `usb_read` owns the frame format/validators; `verify_signature`
# owns the pure-Python P-256 point check and the key-profile semantics.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import usb_read as u9            # noqa: E402
import verify_signature as vs    # noqa: E402

# ---------------------------------------------------------------- address map
LINK_BASE = vs.GX9_LINK_BASE                 # 0x03E80000
SERVICE_ADD = u9.RAM_SERVICE_BASE            # 0x80000000
PUB_OFF = vs.GX9_PROGRAM_OFFSET              # 0x7A2BAA (offset inside `program`)
PUB_LINK = LINK_BASE + PUB_OFF               # 0x04622BAA
KEY_LEN = 64                                 # one uncompressed P-256 point
PROFILE_OFF = vs.GX9_PROFILE_OFFSET          # 0x7A2BEC (GX9 key profile)
PROFILE_LINK = LINK_BASE + PROFILE_OFF       # 0x04622BEC
DESC_OFF = PROFILE_OFF + 0x54                # 0x7A2C40: profile+0x54 {len, ptr} pair
DESC_LINK = LINK_BASE + DESC_OFF             # 0x04622C40
PROFILE_TAG = 0x30435944                     # "DYC0", identical on G9/GX9/GX80

PUB_SERVICE = PUB_LINK + SERVICE_ADD         # 0x84622BAA
BLOCK = PUB_SERVICE & ~0x3FF                 # 0x84622800 (1 KiB block with the point)
OFF = PUB_SERVICE - BLOCK                    # 0x3AA
PROFILE_SERVICE = PROFILE_LINK + SERVICE_ADD  # 0x84622BEC (in BLOCK, +0x3EC)
PROFILE_BLK_OFF = PROFILE_SERVICE - BLOCK    # 0x3EC
DESC_SERVICE = DESC_LINK + SERVICE_ADD       # 0x84622C40
DESC_BLOCK = DESC_SERVICE & ~0x3FF           # 0x84622C00 == BLOCK + 1024
DESC_BLOCK_OFF = DESC_SERVICE - DESC_BLOCK   # 0x40

KEY_LO, KEY_HI = PUB_SERVICE, PUB_SERVICE + KEY_LEN        # 0x84622BAA..0x84622BEA
WRITE_LO, WRITE_HI = 0x84622800, 0x84622C40                # the span the brief allows
HALFWORDS = KEY_LEN // 2                                   # 32

# sha256 of the official 64-byte point, re-derived from out/gx9_dec/03_program.bin
# and independently confirmed by verify_signature.py (official UPD signature VALID).
OFFICIAL_PUB_SHA256 = (
    "9f1c0f68e2bad2b265fae5b36d625bf9bc0a9e6c49302542fa4a1815730829d1"
)
# sha256 of the whole official 1 KiB key block (reports/installer-write-port.md 2.3).
# Informational: the hard gate stays the 64-byte key fingerprint above.
OFFICIAL_KEY_BLOCK_SHA256 = (
    "3a2845f62a7b0afeaba2bdac8d5ece1902f296b4219b193004c3dbcc398ff6cc"
)

DEFAULT_PROGRAM = vs.DEFAULT_PROGRAM          # out/gx9_dec/03_program.bin
ACK_OPCODE = 0x01
WRITE_OPCODE = 0x9C

ADDRESS_MAP = {
    "link_base": hex(LINK_BASE),
    "service_add": hex(SERVICE_ADD),
    "pub_link": hex(PUB_LINK),
    "pub_service": hex(PUB_SERVICE),
    "key_block": hex(BLOCK),
    "key_block_offset": hex(OFF),
    "key_span": [hex(KEY_LO), hex(KEY_HI)],
    "halfwords": HALFWORDS,
    "descriptor_link": hex(DESC_LINK),
    "descriptor_service": hex(DESC_SERVICE),
    "descriptor_block": hex(DESC_BLOCK),
    "descriptor_block_offset": hex(DESC_BLOCK_OFF),
    "descriptor_from_key_block": hex(DESC_SERVICE - BLOCK),
    "profile_link": hex(PROFILE_LINK),
    "profile_block_offset": hex(PROFILE_BLK_OFF),
    "profile_tag": hex(PROFILE_TAG),
    "write_window": [hex(WRITE_LO), hex(WRITE_HI)],
    "official_pub_sha256": OFFICIAL_PUB_SHA256,
}


class PatchError(Exception):
    """Any condition that must stop the tool."""


class Refused(PatchError):
    """A guard said no; nothing was written for this call."""


class ProtocolProblem(PatchError):
    """The camera answered something other than the documented reply."""


# --------------------------------------------------------------------- guards
def build_write_halfword(addr: int, value: int) -> bytes:
    """16-byte 0x9C frame: 08 00 ff 9c <addr LE32> <value LE16> .. <sum> 00.

    Layout from the GX9 handler 0x053FB4AE (reports/usb-handlers.md 3.8) and
    byte-identical to gx80_policy_probe.packet().  Checksum/length come from
    usb_read._short_frame; usb_read deliberately has no public 0x9C builder.
    """
    if not 0 <= addr <= 0xFFFFFFFF:
        raise ValueError("write address out of range")
    if not 0 <= value <= 0xFFFF:
        raise ValueError("halfword value out of range")
    frame = u9._short_frame(WRITE_OPCODE, addr.to_bytes(4, "little") + value.to_bytes(2, "little"))
    if frame[3] != WRITE_OPCODE or len(frame) != u9.SHORT_FRAME_LEN:
        raise PatchError("internal error: 0x9c frame not built as expected")
    return bytes(frame)


def assert_write_allowed(frame: bytes) -> int:
    """The write whitelist.  Mirrors usb_read.assert_read_only's attitude.

    Returns the target address.  Raises Refused for anything that is not a
    0x9C halfword write inside the 64-byte key span.
    """
    if len(frame) < 4:
        raise Refused("REFUSED: frame too short")
    op = frame[3]

    # 0x70 froze a real camera; never emit it (same reason string as usb_read).
    if op == 0x70:
        raise Refused(f"REFUSED: opcode 0x70 - {u9.DENY_OPCODES[0x70]}")
    if op != WRITE_OPCODE:
        raise Refused(
            f"REFUSED: opcode {op:#04x} is not the whitelisted write opcode 0x9c "
            "(reads are asserted by usb_read.assert_read_only)")
    if len(frame) != u9.SHORT_FRAME_LEN:
        raise Refused("REFUSED: write frame length")
    if (frame[0], frame[1], frame[2]) != (u9.REQUEST_KIND, 0x00, 0xFF):
        raise Refused("REFUSED: write frame header")
    if frame[15] != 0x00:
        raise Refused("REFUSED: write frame terminator")
    if any(frame[10:14]):
        raise Refused("REFUSED: 0x9c payload past the halfword")

    addr = int.from_bytes(frame[4:8], "little")
    if addr in u9.DENY_ADDRS:
        raise Refused(f"REFUSED: address {addr:#x} - {u9.DENY_ADDRS[addr]}")
    if addr < u9.RAM_SERVICE_BASE:
        # Anything below the service window is the flash/refresh space.  There
        # is no path to it here, by construction, not by a flag.
        raise Refused(
            f"REFUSED: {addr:#x} is outside the service RAM window "
            f"({u9.RAM_SERVICE_BASE:#x}+); this tool has no flash write path")
    if addr % 2:
        raise Refused(f"REFUSED: {addr:#010x} is not halfword aligned")
    if not (WRITE_LO <= addr and addr + 2 <= WRITE_HI):
        raise Refused(
            f"REFUSED: {addr:#010x} outside the write window "
            f"{WRITE_LO:#010x}..{WRITE_HI:#010x}")
    if not (KEY_LO <= addr and addr + 2 <= KEY_HI):
        raise Refused(
            f"REFUSED: {addr:#010x} outside the 64-byte public-key span "
            f"{KEY_LO:#010x}..{KEY_HI:#010x}")
    if frame[-2] != u9.frame_checksum(frame):
        raise Refused("REFUSED: checksum")
    return addr


def validate_write_ack(reply: bytes) -> tuple[list, int | None, str | None]:
    """Classify a 0x9C reply.

    Returns (fatal_problems, status, warning).  Documented shape is
    `08 00 ff 01 00 .. 00` (reports/usb-handlers.md 4.4).  The per-halfword
    readback is the authoritative check, so an unknown-but-well-framed reply
    shape is reported as a warning and the write is still verified; a malformed
    frame or an explicit non-zero status stops the tool.
    """
    problems: list[str] = []
    if len(reply) != u9.SHORT_FRAME_LEN:
        return [f"length {len(reply)} != {u9.SHORT_FRAME_LEN}"], None, None
    if reply[0] != u9.REQUEST_KIND:
        problems.append(f"class {reply[0]:#04x} != 0x08")
    if reply[2] != 0xFF:
        problems.append(f"complement {reply[2]:#04x} != 0xff")
    if reply[14] != u9.frame_checksum(reply) or reply[15] != 0x00:
        problems.append("checksum/terminator")
    if problems:
        return problems, None, None
    if reply[3] != ACK_OPCODE:
        return [], None, (f"unexpected ACK opcode {reply[3]:#04x}; "
                          "relying on the halfword readback")
    if reply[4]:
        return [f"camera refused the write, status {reply[4]:#04x}"], reply[4], None
    return [], 0, None


# ------------------------------------------------------------------- image ---
def load_image(path: Path) -> bytes:
    if not path.exists():
        raise Refused(
            f"program image not found: {path}\n"
            "  pass --program <decoded program component> (default "
            f"{DEFAULT_PROGRAM})")
    image = path.read_bytes()
    if len(image) < PROFILE_OFF + 0x60:
        raise Refused(
            f"program image is {len(image):,} B, too short for the key profile "
            f"at {PROFILE_OFF:#x}")
    return image


def image_block(image: bytes, block_service: int) -> bytes:
    off = block_service - SERVICE_ADD - LINK_BASE
    if off < 0 or off + 1024 > len(image):
        raise Refused(f"block {block_service:#010x} lies outside the program image")
    return image[off:off + 1024]


def descriptor_fields(image: bytes) -> dict:
    length, pointer = struct.unpack_from("<II", image, DESC_OFF)
    tag = struct.unpack_from("<I", image, DESC_OFF + 8)[0]
    return {
        "length": length,
        "pointer": pointer,
        "tag": tag,
        "link": DESC_LINK,
        "service": DESC_SERVICE,
        "block": DESC_BLOCK,
        "block_offset": DESC_BLOCK_OFF,
    }


def validate_image(image: bytes) -> dict:
    """Image-side proof that this `program` is the official build.

    Reuses verify_signature.check_profile (same guard the UPD analysis uses:
    length 64 at +0x54, pointer at +0x58, "ecdsa-p256" at +0x50) plus the
    "DYC0" tag and the official key fingerprint.
    """
    try:
        profile = vs.check_profile(image, PROFILE_OFF, PUB_OFF, LINK_BASE)
    except vs.VerifyError as exc:
        raise Refused(f"image key profile is invalid: {exc}")
    desc = descriptor_fields(image)
    if desc["length"] != KEY_LEN:
        raise Refused(f"descriptor length {desc['length']} != {KEY_LEN}")
    if desc["pointer"] != PUB_LINK:
        raise Refused(f"descriptor pointer {desc['pointer']:#010x} != {PUB_LINK:#010x}")
    if desc["tag"] != PROFILE_TAG:
        raise Refused(f"descriptor tag {desc['tag']:#010x} != {PROFILE_TAG:#010x}")
    key = image[PUB_OFF:PUB_OFF + KEY_LEN]
    x = int.from_bytes(key[:32], "little")
    y = int.from_bytes(key[32:], "little")
    if not vs.on_curve(x, y):
        raise Refused("image public key is not a point on P-256")
    sha = hashlib.sha256(key).hexdigest()
    if sha != OFFICIAL_PUB_SHA256:
        raise Refused(
            f"image key sha256 {sha}\n  != official {OFFICIAL_PUB_SHA256}\n"
            "  this build must not be used as the restore source")
    return {"profile": profile, "descriptor": desc, "key_sha256": sha}


def load_public_key(path: Path) -> bytes:
    """Our P-256 public key: 64 bytes, x||y little-endian (the on-wire layout).

    Accepts a hex file (first line with >= 128 hex digits, '#' comments ok) or
    JSON with "public_key_le", or {"x": "...", "y": "..."} (also LE).
    The point is checked against the curve here, not on the camera.
    """
    if not path.exists():
        raise Refused(f"key file not found: {path}")
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    raw = None
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise Refused(f"key file {path} is not valid JSON: {exc}")
        if not isinstance(data, dict):
            raise Refused(f"key file {path} must hold a JSON object")
        if "public_key_le" in data:
            try:
                raw = bytes.fromhex(str(data["public_key_le"]).strip())
            except ValueError as exc:
                raise Refused(f"public_key_le is not hex: {exc}")
        elif "x" in data and "y" in data:
            try:
                raw = (int(str(data["x"]), 16).to_bytes(32, "little")
                       + int(str(data["y"]), 16).to_bytes(32, "little"))
            except (ValueError, OverflowError) as exc:
                raise Refused(f"x/y are not 256-bit hex integers: {exc}")
        else:
            raise Refused(f"key file {path} needs public_key_le, or x and y")
    else:
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            digits = re.sub(r"[^0-9a-fA-F]", "", line)
            if len(digits) >= 2 * KEY_LEN:
                raw = bytes.fromhex(digits[:2 * KEY_LEN])
                break
        if raw is None:
            raise Refused(
                f"key file {path} has no 128-hex-digit (64-byte) public key")
    if len(raw) != KEY_LEN:
        raise Refused(f"key is {len(raw)} B, expected {KEY_LEN} B")
    x = int.from_bytes(raw[:32], "little")
    y = int.from_bytes(raw[32:], "little")
    if not vs.on_curve(x, y):
        raise Refused("key is not a point on P-256")
    return raw


# ------------------------------------------------------------------ camera ---
class Camera:
    """Thin transport on top of usb_read; never builds frames itself.

    Reads: usb_read.exchange() verbatim (it re-runs assert_read_only).
    Writes: the same six bulk steps, because usb_read.exchange refuses 0x9C by
    design; the guard here is assert_write_allowed().
    """

    def __init__(self, dev):
        self.dev = dev
        self.block_reads = 0
        self.halfword_reads = 0
        self.writes = 0

    # -- transport
    def _io(self, frame: bytes) -> bytes:
        if frame[3] == WRITE_OPCODE:
            assert_write_allowed(frame)
            return self._write_exchange(frame)
        return u9.exchange(self.dev, frame)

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
        return bytes(dev.read(u9.EP_IN, u9.SHORT_FRAME_LEN, timeout=u9.TIMEOUT_MS))

    # -- operations
    def read_block(self, block_service: int) -> bytes:
        reply = self._io(u9.build_block_read(block_service))
        problems = u9.validate_block_reply(reply)
        if problems:
            raise ProtocolProblem(
                f"1 KiB read at {block_service:#010x}: " + "; ".join(problems))
        self.block_reads += 1
        return reply[4:4 + u9.BLOCK_DATA_LEN]

    def read_halfword(self, service_addr: int, view: str = "service") -> int:
        if view == "service":
            reply = self._io(u9.build_absolute_halfword_read(service_addr))
            problems, value = u9.validate_short_reply(reply)
        elif view == "link":
            link = service_addr - SERVICE_ADD
            reply = self._io(u9.build_word_read(link))
            problems, value = u9.validate_word_reply(reply)
        else:
            raise ValueError(f"unknown readback view {view!r}")
        if problems:
            raise ProtocolProblem(
                f"halfword read at {service_addr:#010x} ({view} view): "
                + "; ".join(problems))
        self.halfword_reads += 1
        return int(value)

    def write_halfword(self, service_addr: int, value: int) -> int | None:
        reply = self._io(build_write_halfword(service_addr, value))
        fatal, status, warning = validate_write_ack(reply)
        if fatal:
            raise ProtocolProblem("write not acknowledged: " + "; ".join(fatal))
        self.writes += 1
        if warning:
            print(f"    note: {warning}")
        return status


# ------------------------------------------------------------------ inspect ---
def inspect(cam: Camera, image: bytes, meta: dict, probe: bool = True,
            readback: str = "service") -> dict:
    ref = image_block(image, BLOCK)
    ref_desc = image_block(image, DESC_BLOCK)
    block = cam.read_block(BLOCK)
    dblock = cam.read_block(DESC_BLOCK)

    key = block[OFF:OFF + KEY_LEN]
    key_sha = hashlib.sha256(key).hexdigest()
    diffs = [i for i in range(1024) if block[i] != ref[i]]
    outside = [i for i in diffs if not (OFF <= i < OFF + KEY_LEN)]
    if not diffs:
        state = "official"
    elif not outside and dblock == ref_desc:
        state = "custom"
    else:
        state = "unknown"

    descriptor_ok = dblock == ref_desc
    official = (state == "official"
                and key_sha == OFFICIAL_PUB_SHA256
                and descriptor_ok)

    result = {
        "state": state,
        "official": official,
        "key_sha256": key_sha,
        "official_key_sha256": OFFICIAL_PUB_SHA256,
        "block_sha256": hashlib.sha256(block).hexdigest(),
        "official_block_sha256": OFFICIAL_KEY_BLOCK_SHA256,
        "block_matches_image": not diffs,
        "differing_offsets": [hex(d) for d in diffs[:16]],
        "differing_total": len(diffs),
        "descriptor": dict(meta["descriptor"]),
        "descriptor_block_matches_image": descriptor_ok,
        "profile": meta["profile"],
        "probe": None,
    }
    if probe:
        expect = int.from_bytes(image[PUB_OFF:PUB_OFF + 2], "little")
        service_value = cam.read_halfword(PUB_SERVICE, "service")
        link_value = cam.read_halfword(PUB_SERVICE, "link")
        result["probe"] = {
            "expected_first_halfword": expect,
            "service_0x9b": service_value,
            "link_0x48": link_value,
            "service_ok": service_value == expect,
            "link_ok": link_value == expect,
            "view": readback,
        }
    return result


def print_inspect(res: dict, args, meta: dict) -> None:
    d = res["descriptor"]
    print(f"program image : {args.program}")
    print(f"address map   : link {PUB_LINK:#010x} -> service {PUB_SERVICE:#010x}")
    print(f"                key block {BLOCK:#010x} +{OFF:#x}..+{OFF + KEY_LEN:#x} "
          f"({HALFWORDS} halfwords)")
    print(f"                profile   {PROFILE_LINK:#010x} -> block {BLOCK:#010x} "
          f"+{PROFILE_BLK_OFF:#x}")
    print(f"                descriptor {DESC_LINK:#010x} -> {DESC_SERVICE:#010x} = "
          f"block {DESC_BLOCK:#010x} +{DESC_BLOCK_OFF:#x}")
    print(f"                (the descriptor is NOT in the key block: it is "
          f"{DESC_SERVICE - BLOCK:#x} past its start)")
    print(f"state         : {res['state']}"
          + ("" if res["block_matches_image"]
             else f" ({res['differing_total']} byte(s) differ from the image, "
                  f"first {res['differing_offsets'][:4]})"))
    print(f"key sha256    : {res['key_sha256']}")
    print(f"                expected official {res['official_key_sha256']}")
    print(f"key block     : sha256 {res['block_sha256']}")
    print(f"                official V1.5 block {res['official_block_sha256']}")
    print(f"descriptor    : len {d['length']}, pointer {d['pointer']:#010x}, "
          f"tag {d['tag']:#010x} (\"DYC0\")")
    print(f"                block matches the program image: "
          f"{'yes' if res['descriptor_block_matches_image'] else 'NO'}")
    print(f"                algorithm {meta['profile'].get('profile_algorithm_string')!r}, "
          f"vendor {meta['profile'].get('profile_vendor_string')!r}")
    if res["probe"]:
        p = res["probe"]
        print(f"read-back     : 0x9b @{PUB_SERVICE:#010x} = {p['service_0x9b']:#06x} "
              f"{'ok' if p['service_ok'] else 'MISMATCH'}, "
              f"0x48 @{PUB_LINK:#010x} = {p['link_0x48']:#06x} "
              f"{'ok' if p['link_ok'] else 'MISMATCH'} "
              f"(expected {p['expected_first_halfword']:#06x})")
    if res["official"]:
        print("inspect       : PASS (official state; nothing was written)")
    else:
        print(f"inspect       : FAIL (not the official key/state; "
              f"state={res['state']}, fingerprint "
              f"{'matches' if res['key_sha256'] == OFFICIAL_PUB_SHA256 else 'differs'})")


# -------------------------------------------------------------------- apply ---
def apply_patch(cam: Camera, image: bytes, meta: dict, custom: bytes,
                args, summary: dict) -> int:
    if not args.yes_i_understand:
        print("REFUSED: --apply needs --yes-i-understand (guard 1/5).", file=sys.stderr)
        print("  read-only default:  python port/gx9/pubkey_patch_gx9.py --inspect",
              file=sys.stderr)
        print("  write the key:      python port/gx9/pubkey_patch_gx9.py --apply "
              "--yes-i-understand --key <64-byte P-256 pubkey>", file=sys.stderr)
        return 2
    print("guard 1/5 : --yes-i-understand given")
    if args.key is None:
        print("REFUSED: --apply needs --key <our P-256 public key> (guard 2/5).",
              file=sys.stderr)
        return 2
    if hashlib.sha256(custom).hexdigest() == OFFICIAL_PUB_SHA256:
        print("REFUSED: --key IS the official key; nothing to patch "
              "(use --restore to put the official key back).", file=sys.stderr)
        return 2
    print(f"guard 2/5 : key {args.key} ({len(custom)} B, "
          f"sha256 {hashlib.sha256(custom).hexdigest()[:16]}..)")

    try:
        before = inspect(cam, image, meta, probe=True, readback=args.readback)
    except ProtocolProblem as exc:
        print(f"FAIL: inspect could not complete: {exc}", file=sys.stderr)
        print("guard 3/5 : FAILED (nothing written)", file=sys.stderr)
        return 3
    summary["inspect_before"] = before
    if not before["official"]:
        print("guard 3/5 : FAILED -- the camera is not in the official state "
              f"(state={before['state']}, fingerprint "
              f"{before['key_sha256'][:16]}..).", file=sys.stderr)
        print("            --apply only runs from the official key; "
              "use --restore if it should be official.", file=sys.stderr)
        return 2
    need = "service_ok" if args.readback == "service" else "link_ok"
    if not before["probe"][need]:
        print(f"guard 3/5 : FAILED -- the {args.readback} readback view did not "
              "return the official first halfword; refusing to write blind.",
              file=sys.stderr)
        return 2
    print(f"guard 3/5 : inspect PASS (state official, fingerprint "
          f"{OFFICIAL_PUB_SHA256[:16]}.., descriptor block matches the image)")

    ref = image_block(image, BLOCK)
    want = ref[:OFF] + custom + ref[OFF + KEY_LEN:]
    written = 0
    try:
        # guard 4/5 -- one halfword at a time, readback after every write.
        for i in range(0, KEY_LEN, 2):
            addr = PUB_SERVICE + i
            value = int.from_bytes(custom[i:i + 2], "little")
            cam.write_halfword(addr, value)
            back = cam.read_halfword(addr, args.readback)
            if back != value:
                raise ProtocolProblem(
                    f"readback mismatch at +{i:#04x}: wrote {value:#06x}, "
                    f"read {back:#06x}")
            written += 1
            print(f"            write {written:2d}/{HALFWORDS}  {addr:#010x} = "
                  f"{value:#06x}  readback ok")
        print(f"guard 4/5 : {written}/{HALFWORDS} halfwords written and read back "
              f"through 0x9b ({args.readback} view)")

        # guard 5/5 -- whole block + fingerprint.
        after = cam.read_block(BLOCK)
        dblock_after = cam.read_block(DESC_BLOCK)
        if after != want:
            diff = [i for i in range(1024) if after[i] != want[i]]
            raise ProtocolProblem(
                f"final block mismatch: {len(diff)} offset(s) differ, first "
                f"+{diff[0]:#x}")
        if dblock_after != image_block(image, DESC_BLOCK):
            raise ProtocolProblem("the descriptor block changed during the patch")
        fp = hashlib.sha256(after[OFF:OFF + KEY_LEN]).hexdigest()
        if fp != hashlib.sha256(custom).hexdigest():
            raise ProtocolProblem("final fingerprint is not the key that was written")
        if fp == OFFICIAL_PUB_SHA256:
            raise ProtocolProblem("the block still carries the official key")
        print("full-block verification: OK (only the 64 key bytes differ)")
        print(f"guard 5/5 : fingerprint {fp}")
    except ProtocolProblem as exc:
        print(f"FAIL after {written}/{HALFWORDS} confirmed halfwords: {exc}",
              file=sys.stderr)
        print(f"已写入 {written}/32，可用 --restore 回滚", file=sys.stderr)
        print("  (the in-flight halfword may have landed; a power cycle also "
              "restores the official key -- this tool never touches flash)",
              file=sys.stderr)
        summary["apply"] = {"written_halfwords": written, "failed": str(exc),
                            "key_sha256": hashlib.sha256(custom).hexdigest()}
        return 3

    summary["apply"] = {"written_halfwords": written,
                        "key_sha256": hashlib.sha256(custom).hexdigest()}
    print(f"apply         : PASS ({written}/{HALFWORDS} halfwords; RAM only -- "
          "a power cycle restores the official key)")
    return 0


# ------------------------------------------------------------------ restore ---
def restore_official(cam: Camera, image: bytes, meta: dict, args,
                     summary: dict) -> int:
    official = image[PUB_OFF:PUB_OFF + KEY_LEN]
    ref = image_block(image, BLOCK)
    ref_desc = image_block(image, DESC_BLOCK)
    block = cam.read_block(BLOCK)
    dblock = cam.read_block(DESC_BLOCK)
    current = block[OFF:OFF + KEY_LEN]

    if current == official:
        outside = [i for i in range(1024)
                   if not (OFF <= i < OFF + KEY_LEN) and block[i] != ref[i]]
        print("restore       : already official; no writes sent")
        print(f"                descriptor block matches the image: "
              f"{'yes' if dblock == ref_desc else 'NO'}")
        if outside:
            print(f"                {len(outside)} other byte(s) differ from the "
                  "program image (inspect refuses in that state)")
        summary["restore"] = {"writes": 0, "already_official": True,
                              "other_differing_bytes": len(outside)}
        return 0

    # Coherence pre-check: the readback view must agree with the 1 KiB read
    # before any write, so a broken readback cannot leave a half-patched block.
    first = int.from_bytes(current[:2], "little")
    seen = cam.read_halfword(PUB_SERVICE, args.readback)
    if seen != first:
        print(f"REFUSED: {args.readback} readback returns {seen:#06x} but the "
              f"1 KiB block says {first:#06x}; refusing to write blind.",
              file=sys.stderr)
        return 2

    written = 0
    try:
        for i in range(0, KEY_LEN, 2):
            addr = PUB_SERVICE + i
            value = int.from_bytes(official[i:i + 2], "little")
            cam.write_halfword(addr, value)
            back = cam.read_halfword(addr, args.readback)
            if back != value:
                raise ProtocolProblem(
                    f"readback mismatch at +{i:#04x}: wrote {value:#06x}, "
                    f"read {back:#06x}")
            written += 1
            print(f"            write {written:2d}/{HALFWORDS}  {addr:#010x} = "
                  f"{value:#06x}  readback ok")
        after = cam.read_block(BLOCK)
        if after[OFF:OFF + KEY_LEN] != official:
            raise ProtocolProblem("the official key did not read back")
        fp = hashlib.sha256(after[OFF:OFF + KEY_LEN]).hexdigest()
        if fp != OFFICIAL_PUB_SHA256:
            raise ProtocolProblem(f"fingerprint {fp} != official "
                                  f"{OFFICIAL_PUB_SHA256}")
        outside = [i for i in range(1024)
                   if not (OFF <= i < OFF + KEY_LEN) and after[i] != ref[i]]
    except ProtocolProblem as exc:
        print(f"FAIL after {written}/{HALFWORDS} confirmed halfwords: {exc}",
              file=sys.stderr)
        print(f"已写入 {written}/32，可用 --restore 回滚", file=sys.stderr)
        summary["restore"] = {"written_halfwords": written, "failed": str(exc)}
        return 3

    print(f"restore       : PASS ({written}/{HALFWORDS} halfwords; fingerprint "
          f"{fp[:16]}.. = official)")
    if outside:
        print(f"                note: {len(outside)} byte(s) outside the key still "
              "differ from the program image")
    summary["restore"] = {"written_halfwords": written,
                          "already_official": False,
                          "key_sha256": fp,
                          "other_differing_bytes": len(outside)}
    return 0


# --------------------------------------------------------------------- main ---
def main(argv=None, camera_factory=None, report: dict | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="GX9 update-verification public key: RAM-only patch "
                    "(default is --inspect: read-only).",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--inspect", action="store_true",
                      help="read-only: key block, descriptor, official fingerprint "
                           "(default when no mode is given)")
    mode.add_argument("--apply", action="store_true",
                      help="write our key (needs --yes-i-understand and --key)")
    mode.add_argument("--restore", action="store_true",
                      help="write the official key back from the program image")
    ap.add_argument("--key", type=Path,
                    help="our P-256 public key: 64 B x||y little-endian, hex or JSON")
    ap.add_argument("--yes-i-understand", action="store_true",
                    help="required by --apply: a wrong halfword can hang the camera")
    ap.add_argument("--program", type=Path, default=DEFAULT_PROGRAM,
                    help=f"decoded `program` component (default: {DEFAULT_PROGRAM})")
    ap.add_argument("--readback", choices=("service", "link"), default="service",
                    help="halfword readback opcode: 0x9b at the service address "
                         "(default) or 0x48 at the link address")
    ap.add_argument("--no-probe", action="store_true",
                    help="inspect only: skip the 0x9b/0x48 cross-view probe")
    ap.add_argument("--log", type=Path, help="write the JSON summary to this path")
    args = ap.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

    selected = "apply" if args.apply else "restore" if args.restore else "inspect"
    summary: dict = report if report is not None else {}
    summary.update({"mode": selected,
                    "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "program": str(args.program),
                    "address_map": ADDRESS_MAP})

    # Everything below until the camera is opened must not touch the camera:
    # a refusal here (missing --yes, bad key, tampered image) sends no frame.
    try:
        if selected == "apply":
            if not args.yes_i_understand:
                print("REFUSED: --apply needs --yes-i-understand (guard 1/5).",
                      file=sys.stderr)
                print("  read-only default:  python port/gx9/pubkey_patch_gx9.py --inspect",
                      file=sys.stderr)
                return 2
            if args.key is None:
                print("REFUSED: --apply needs --key <our P-256 public key> "
                      "(guard 2/5).", file=sys.stderr)
                return 2
        image = load_image(args.program)
        meta = validate_image(image)
        custom = None
        if selected == "apply":
            custom = load_public_key(args.key)
            if hashlib.sha256(custom).hexdigest() == OFFICIAL_PUB_SHA256:
                print("REFUSED: --key IS the official key; nothing to patch "
                      "(use --restore).", file=sys.stderr)
                return 2
    except (PatchError, OSError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2

    summary.update({"image_key_sha256": meta["key_sha256"],
                    "descriptor": meta["descriptor"]})
    try:
        dev = (camera_factory or u9.open_camera)()
    except SystemExit as exc:
        # usb_read.open_camera() prints its hint and exits; keep the message but
        # normalise the code so the documented 0/2/3 contract holds.
        if isinstance(exc.code, str):
            print(exc.code, file=sys.stderr)
        return 2
    except PatchError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    cam = Camera(dev)
    try:
        if selected == "inspect":
            try:
                res = inspect(cam, image, meta, probe=not args.no_probe,
                              readback=args.readback)
            except ProtocolProblem as exc:
                print(f"FAIL: {exc}", file=sys.stderr)
                summary["inspect"] = {"failed": str(exc)}
                return 3
            summary["inspect"] = res
            print_inspect(res, args, meta)
            return 0 if res["official"] else 3
        if selected == "apply":
            return apply_patch(cam, image, meta, custom, args, summary)
        return restore_official(cam, image, meta, args, summary)
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    finally:
        summary["frames"] = {"block_reads": cam.block_reads,
                             "halfword_reads": cam.halfword_reads,
                             "writes": cam.writes}
        if args.log:
            try:
                args.log.write_text(json.dumps(summary, indent=1, ensure_ascii=False)
                                    + "\n", encoding="utf-8")
            except OSError as exc:
                print(f"warning: could not write --log {args.log}: {exc}",
                      file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
