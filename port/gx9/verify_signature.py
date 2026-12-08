#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline, read-only verification of the Panasonic UPD update-directory signature.

Scope
-----
This tool only *verifies* the 64-byte ECDSA P-256 signature at file offset 0x220
of an official UPD image, using the public key embedded in the authenticated
`program` component. It never signs, never modifies an image, never talks to a
camera or USB, and never produces a flashable package.

What was reproduced (see reports/g9-signer.md)
----------------------------------------------
Panasonic convention, as published by the MIT-licensed project
`flwrgirl/lumix-g9-firmware` for the DC-G9 (MC471) and confirmed here on
DC-GX9 V1.5 (MC282):

* signature          := image[0x220 : 0x260]                 (64 B, r||s)
* signed message     := image[0x2A0 : 0x2EC + count*0x5C)    (inner UPD header
                        + TOC header + all TOC records; NOT the payload area)
* digest             := SHA-256(signed message)
* integer convention := little-endian x, y, r, s, and the digest is read as a
                        little-endian integer as well
* public key         := 64 B at (program component offset found via the
                        `ecdsa-p256` key profile: len=64 at profile+0x54,
                        pointer at profile+0x58)

Two independent implementations are run and must agree:

1. `cryptography` (OpenSSL-backed, mature upstream library) with Prehashed SHA-256;
2. a small pure-Python P-256 implementation adapted from the MIT-licensed
   `flwrgirl/lumix-g9-firmware` verifier, self-tested against the public
   RFC 6979 A.2.5 P-256/SHA-256 sample vector.

Exit code 0 = the official signature verified and every negative control was
rejected. Exit code 1 = anything else.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path

# ---------------------------------------------------------------- constants ---

P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
A = P - 3
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5
G = (GX, GY)

# Container layout, identical on G9 (MC471) and GX9 (MC282):
UPD_MAGIC_OFFSET = 0x000
UPD_CRC32_OFFSET = 0x040
UPD_INNER_MARKER = 0x200
UPD_SIGNATURE_OFFSET = 0x220
UPD_SIGNATURE_BYTES = 64
UPD_SIGNED_START = 0x2A0
UPD_COUNT_OFFSET = 0x2E8
UPD_TOC_OFFSET = 0x2EC
UPD_RECORD_BYTES = 0x5C
UPD_RECORD_NAME = 12
UPD_RECORD_DIGEST = 0x1C

# Discovery facts for DC-GX9 V1.5 (MC282), reproduced by discovery.
GX9_MODEL = "MC282"
GX9_LINK_BASE = 0x03E80000          # measured (g9_facts.json / loader3 literal)
GX9_PROGRAM_OFFSET = 0x7A2BAA       # 64 B P-256 public key inside `program`
GX9_PROFILE_OFFSET = 0x7A2BEC       # key profile; +0x54 len, +0x58 pointer

# Independent public test vector, RFC 6979 appendix A.2.5 (P-256, SHA-256,
# message "sample"). Used only to prove the pure-Python arithmetic is correct.
RFC6979_MSG = b"sample"
RFC6979_PUB = (
    0x60FED4BA255A9D31C961EB74C6356D68C049B8923B61FA6CE669622E60F29FB6,
    0x7903FE1008B8BC99A41AE9E95628BC64F2F1B20C2D7E9F5177A3C294D4462299,
)
RFC6979_RS = (
    0xEFD48B2AACB6A8FD1140DD9CD45E81D69D2C877B56AAF991C34D0EA84EAF3716,
    0xF7CB1C942D657C41D436C7A1B6E29F65F3E900DBB9AFF4064DC4AB2F843ACDA8,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_IMAGE = PROJECT_ROOT / "fw" / "GX9__V15.bin"
DEFAULT_PROGRAM = PROJECT_ROOT / "out" / "gx9_dec" / "03_program.bin"


class VerifyError(Exception):
    """Raised when the input cannot be verified or is not the expected shape."""


# ------------------------------------------------- pure-Python P-256 (MIT) ---
# Adapted from flwrgirl/lumix-g9-firmware tools/verify_update_signature.py
# (MIT). Kept dependency-free so the result can be re-derived on any host.


def _point_add(p, q):
    if p is None:
        return q
    if q is None:
        return p
    x1, y1 = p
    x2, y2 = q
    if x1 == x2 and (y1 + y2) % P == 0:
        return None
    if p == q:
        slope = (3 * x1 * x1 + A) * pow(2 * y1, -1, P) % P
    else:
        slope = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (slope * slope - x1 - x2) % P
    return x3, (slope * (x1 - x3) - y1) % P


def _point_mul(k, point):
    out = None
    while k:
        if k & 1:
            out = _point_add(out, point)
        point = _point_add(point, point)
        k >>= 1
    return out


def on_curve(x: int, y: int) -> bool:
    if not (0 <= x < P and 0 <= y < P):
        return False
    return (y * y - x * x * x - A * x - B) % P == 0


def verify_pure(digest: bytes, signature: bytes, key: bytes) -> bool:
    """Panasonic convention: x, y, r, s and the digest integer are little-endian."""
    if len(digest) != 32 or len(signature) != 64 or len(key) != 64:
        return False
    x = int.from_bytes(key[:32], "little")
    y = int.from_bytes(key[32:], "little")
    if not on_curve(x, y):
        return False
    r = int.from_bytes(signature[:32], "little")
    s = int.from_bytes(signature[32:], "little")
    if not (0 < r < N and 0 < s < N):
        return False
    e = int.from_bytes(digest, "little")
    w = pow(s, -1, N)
    point = _point_add(_point_mul(e * w % N, G), _point_mul(r * w % N, (x, y)))
    return point is not None and point[0] % N == r


def rfc6979_selftest() -> bool:
    """RFC 6979 A.2.5: verifies the pure-Python arithmetic against a public vector."""
    msg_digest = hashlib.sha256(RFC6979_MSG).digest()
    key = RFC6979_PUB[0].to_bytes(32, "little") + RFC6979_PUB[1].to_bytes(32, "little")
    sig = RFC6979_RS[0].to_bytes(32, "little") + RFC6979_RS[1].to_bytes(32, "little")
    # RFC 6979 uses the digest as a big-endian integer; verify_pure reads the
    # digest field as little-endian (Panasonic convention), so reverse it here
    # to present the identical integer.
    accepted = verify_pure(msg_digest[::-1], sig, key)
    flipped = bytes([msg_digest[0] ^ 1]) + msg_digest[1:]
    rejected = verify_pure(flipped[::-1], sig, key)
    return accepted and not rejected


# ------------------------------------------------ independent OpenSSL check ---


def verify_openssl(digest: bytes, signature: bytes, key: bytes) -> bool:
    """Verify with the mature OpenSSL-backed `cryptography` package.

    The raw G9/GX9 fields are little-endian; OpenSSL expects big-endian DER
    (r, s) and an affine point, and Prehashed() consumes our digest bytes
    directly, so the digest is byte-reversed to present the same integer.
    """
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import Prehashed
    except ImportError as exc:  # pragma: no cover - depends on host
        raise VerifyError(
            "the `cryptography` package is required for the independent backend; "
            "install it with: python -m pip install cryptography"
        ) from exc

    x = int.from_bytes(key[:32], "little")
    y = int.from_bytes(key[32:], "little")
    r = int.from_bytes(signature[:32], "little")
    s = int.from_bytes(signature[32:], "little")
    public_key = ec.EllipticCurvePublicNumbers(x, y, ec.SECP256R1()).public_key()
    der = der_encode(r, s)
    try:
        public_key.verify(der, digest[::-1], ec.ECDSA(Prehashed(hashes.SHA256())))
    except InvalidSignature:
        return False
    return True


def der_encode(r: int, s: int) -> bytes:
    def integer(value: int) -> bytes:
        raw = value.to_bytes(32, "big").lstrip(b"\x00") or b"\x00"
        if raw[0] & 0x80:
            raw = b"\x00" + raw
        return b"\x02" + bytes([len(raw)]) + raw

    body = integer(r) + integer(s)
    return b"\x30" + bytes([len(body)]) + body


# ---------------------------------------------------------- UPD container ----


def read_image(path: Path) -> bytes:
    if not path.is_file():
        raise VerifyError(f"image not found: {path}")
    image = path.read_bytes()
    if image[:4] != b"UPD\x00":
        raise VerifyError("not a Panasonic UPD image (magic UPD\\0 missing)")
    return image


def parse_outer_header(image: bytes) -> dict:
    if len(image) < 0x300:
        raise VerifyError("image shorter than the UPD header")
    model = image[0x00C:0x01C].split(b"\x00")[0].decode("ascii", "replace")
    crc_stored = struct.unpack_from("<I", image, UPD_CRC32_OFFSET)[0]
    crc_actual = zlib.crc32(image[UPD_INNER_MARKER:]) & 0xFFFFFFFF
    return {
        "model": model,
        "block_size": struct.unpack_from("<I", image, 0x004)[0],
        "version_bcd": f"{struct.unpack_from('<H', image, 0x01C)[0]:04x}",
        "total_payload_bytes": struct.unpack_from("<I", image, 0x03C)[0],
        "crc32_stored": f"{crc_stored:08x}",
        "crc32_actual": f"{crc_actual:08x}",
        "crc32_ok": crc_stored == crc_actual,
        "inner_marker": image[UPD_INNER_MARKER:UPD_INNER_MARKER + 10].rstrip(b"\x00").decode("ascii", "replace"),
    }


def parse_toc(image: bytes) -> tuple[int, int, list[dict]]:
    count = struct.unpack_from("<I", image, UPD_COUNT_OFFSET)[0]
    if not 0 < count < 4096:
        raise VerifyError(f"implausible TOC component count: {count}")
    end = UPD_TOC_OFFSET + count * UPD_RECORD_BYTES
    if end > len(image):
        raise VerifyError("TOC ends past EOF")
    records = []
    for index in range(count):
        entry = UPD_TOC_OFFSET + index * UPD_RECORD_BYTES
        name = image[entry:entry + UPD_RECORD_NAME].rstrip(b"\x00").decode("ascii", "replace")
        relative, size, destination, flags = struct.unpack_from("<IIII", image, entry + 12)
        records.append(
            {
                "index": index,
                "name": name,
                "stored_offset": relative + UPD_INNER_MARKER,
                "size": size,
                "destination": destination,
                "flags": flags,
                "plaintext_sha256": image[entry + UPD_RECORD_DIGEST:entry + UPD_RECORD_DIGEST + 32].hex(),
            }
        )
    return count, end, records


# ------------------------------------------------------- public key lookup ---


def find_public_key(program: bytes, base: int) -> tuple[int, bytes, int]:
    """Find the P-256 public key by scanning pointer-like words for on-curve data.

    A random 64-byte window lies on P-256 with probability ~2^-250, so an
    on-curve hit that is *also* referenced by a key profile (len=64 at +0x54,
    pointer at +0x58) is unambiguous.
    """
    length = len(program)
    words = struct.iter_unpack("<I", program[:length - (length % 4)])
    hits = []
    for position, (value,) in enumerate(words):
        if not (base <= value <= base + length - 64):
            continue
        offset = value - base
        window = program[offset:offset + 64]
        if on_curve(int.from_bytes(window[:32], "little"), int.from_bytes(window[32:], "little")):
            hits.append((position * 4, value, offset, window))
    profiled = [
        hit for hit in hits
        if hit[0] >= 0x58
        and struct.unpack_from("<I", program, hit[0] - 0x58 + 0x54)[0] == 64
    ]
    if len(profiled) != 1:
        raise VerifyError(
            f"public-key discovery is ambiguous: {len(hits)} on-curve pointers, "
            f"{len(profiled)} carrying a key profile"
        )
    pointer_position, pointer, offset, window = profiled[0]
    return offset, window, pointer_position - 0x58


def check_profile(program: bytes, profile_offset: int, key_offset: int, base: int) -> dict:
    """Validate the key profile around the public key.

    Observed layout (identical on G9 MC471, GX9 MC282 and GX80 MC262):
        +0x18  pointer -> "panasonic"
        +0x50  pointer -> "ecdsa-p256"
        +0x54  u32 64                   (public key length)
        +0x58  pointer -> the key
        +0x5C  0x30435944               ("DYC0" tag)
    """
    if profile_offset < 0 or profile_offset + 0x60 > len(program):
        raise VerifyError("key profile lies outside the program component")
    size = struct.unpack_from("<I", program, profile_offset + 0x54)[0]
    pointer = struct.unpack_from("<I", program, profile_offset + 0x58)[0]
    if size != 64 or pointer != base + key_offset:
        raise VerifyError("key profile fields disagree with the located public key")

    detail: dict = {"profile_offset": f"0x{profile_offset:x}", "profile_length_field": size,
                    "profile_pointer": f"0x{pointer:x}", "matches": True}

    def c_string(address: int) -> str | None:
        offset = address - base
        if not (0 <= offset < len(program)):
            return None
        raw = program[offset:offset + 32].split(b"\x00")[0]
        try:
            return raw.decode("ascii")
        except UnicodeDecodeError:
            return None

    name = c_string(struct.unpack_from("<I", program, profile_offset + 0x50)[0])
    vendor = c_string(struct.unpack_from("<I", program, profile_offset + 0x18)[0])
    tag = struct.unpack_from("<I", program, profile_offset + 0x5C)[0]
    if name != "ecdsa-p256":
        raise VerifyError(f"key profile algorithm string is {name!r}, expected 'ecdsa-p256'")
    detail.update({"profile_algorithm_string": name, "profile_vendor_string": vendor,
                   "profile_tag": f"0x{tag:08x}"})
    return detail


# ------------------------------------------------------------- verification ---


def build_signed_message(image: bytes) -> tuple[bytes, int, int]:
    count, end, _ = parse_toc(image)
    if not (UPD_SIGNED_START < end <= UPD_INNER_MARKER + 0x4000):
        raise VerifyError("signed range is implausible for a UPD container")
    return image[UPD_SIGNED_START:end], count, end


def analyse(image: bytes, program: bytes, image_path: str = "", expect_model: str = GX9_MODEL,
            link_base: int = GX9_LINK_BASE, expect_key_offset: int | None = GX9_PROGRAM_OFFSET) -> dict:
    header = parse_outer_header(image)
    count, signed_end, records = parse_toc(image)
    if header["model"] != expect_model:
        raise VerifyError(
            f"this build expects the model string {expect_model!r}, found {header['model']!r}; "
            "pass --expect-model to override"
        )
    if not header["crc32_ok"]:
        raise VerifyError("outer CRC32 mismatch: the image is truncated or has been edited")

    program_record = next((r for r in records if r["name"] == "program"), None)
    if program_record is None:
        raise VerifyError("TOC has no `program` component")
    program_digest = hashlib.sha256(program).hexdigest()
    if program_digest != program_record["plaintext_sha256"]:
        raise VerifyError(
            "the decoded `program` component does not match its authenticated TOC digest "
            f"(got {program_digest}, expected {program_record['plaintext_sha256']})"
        )

    key_offset, key, profile_offset = find_public_key(program, link_base)
    if expect_key_offset is not None and key_offset != expect_key_offset:
        raise VerifyError(
            f"public key located at 0x{key_offset:x}, expected 0x{expect_key_offset:x}"
        )
    profile = check_profile(program, profile_offset, key_offset, link_base)

    message, count, signed_end = build_signed_message(image)
    digest = hashlib.sha256(message).digest()
    signature = image[UPD_SIGNATURE_OFFSET:UPD_SIGNATURE_OFFSET + UPD_SIGNATURE_BYTES]
    if signature == bytes(UPD_SIGNATURE_BYTES):
        raise VerifyError("the signature field is all zeroes: unsigned image")

    pure = verify_pure(digest, signature, key)
    openssl = verify_openssl(digest, signature, key)

    # Negative controls: each of these MUST be rejected, which pins the
    # construction down to exactly one interpretation.
    first_record = UPD_TOC_OFFSET
    tampered = bytearray(message)
    tampered[first_record - UPD_SIGNED_START + UPD_RECORD_DIGEST] ^= 0x01
    tampered_digest = hashlib.sha256(bytes(tampered)).digest()
    wide_message = image[UPD_SIGNED_START:UPD_INNER_MARKER + 0x1400]
    whole_message = image[UPD_SIGNED_START:]
    bad_signature = bytes([signature[0] ^ 0x01]) + signature[1:]
    big_endian_key = b"".join(key[i:i + 32][::-1] for i in (0, 32))
    # A public P-256 generator constant is a valid curve point too; using it as
    # the key must fail, which shows the key choice is not incidental.
    generator_key = GX.to_bytes(32, "little") + GY.to_bytes(32, "little")

    controls = {
        "toc_plaintext_hash_bit_flip_rejected": not verify_pure(tampered_digest, signature, key),
        "signature_bit_flip_rejected": not verify_pure(digest, bad_signature, key),
        "wrong_digest_byte_order_rejected": not verify_pure(digest[::-1], signature, key),
        "range_extended_to_payload_start_rejected": not verify_pure(
            hashlib.sha256(wide_message).digest(), signature, key),
        "range_extended_to_eof_rejected": not verify_pure(
            hashlib.sha256(whole_message).digest(), signature, key),
        "big_endian_key_rejected": not verify_pure(digest, signature, big_endian_key),
        "generator_constant_as_key_rejected": not verify_pure(digest, signature, generator_key),
    }
    return {
        "scope": "mathematical verification of the official UPD signature; "
                 "not device acceptance, not signing, not flashing",
        "image": {
            "path": image_path,
            "bytes": len(image),
            "sha256": hashlib.sha256(image).hexdigest(),
            "model": header["model"],
            "version_bcd": header["version_bcd"],
            "outer_crc32": {"stored": header["crc32_stored"], "actual": header["crc32_actual"],
                            "ok": header["crc32_ok"]},
        },
        "signature": {
            "offset": f"0x{UPD_SIGNATURE_OFFSET:x}",
            "bytes": UPD_SIGNATURE_BYTES,
            "sha256": hashlib.sha256(signature).hexdigest(),
            "representation": "r||s, little-endian 32-byte integers",
        },
        "signed_message": {
            "start": f"0x{UPD_SIGNED_START:x}",
            "end_exclusive": f"0x{signed_end:x}",
            "bytes": signed_end - UPD_SIGNED_START,
            "composition": "inner UPD header + TOC header + all TOC records (payload excluded)",
            "component_count": count,
            "sha256": digest.hex(),
            "digest_as_integer": "little-endian",
        },
        "public_key": {
            "component": "program",
            "component_offset": f"0x{key_offset:x}",
            "linked_address": f"0x{link_base + key_offset:x}",
            "service_alias": f"0x{0x80000000 + link_base + key_offset:x}",
            "bytes": 64,
            "sha256": hashlib.sha256(key).hexdigest(),
            **profile,
            "curve_point_valid": True,
        },
        "program_component": {
            "decoded_bytes": len(program),
            "sha256": program_digest,
            "matches_toc_digest": True,
        },
        "verification": {
            "pure_python": pure,
            "openssl_backend": openssl,
            "backends_agree": pure == openssl,
            "rfc6979_selftest_passed": rfc6979_selftest(),
        },
        "controls": controls,
        "all_controls_passed": all(controls.values()),
        "signature_format_reproduced": bool(pure and openssl and all(controls.values())),
        "private_key_available": False,
        "modified_update_can_be_signed": False,
    }


# ------------------------------------------------------------------- CLI ----


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only verification of the Panasonic UPD ECDSA P-256 signature. "
                    "Never signs, never writes an image.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--image", type=Path, default=DEFAULT_IMAGE,
                        help=f"official UPD image (default: {DEFAULT_IMAGE})")
    parser.add_argument("--program", type=Path, default=DEFAULT_PROGRAM,
                        help=f"decoded `program` component (default: {DEFAULT_PROGRAM})")
    parser.add_argument("--report", type=Path,
                        help="write the JSON report to this NEW path (existing files are refused)")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("--expect-model", default=GX9_MODEL,
                        help=f"expected model string in the UPD header (default: {GX9_MODEL})")
    parser.add_argument("--link-base", type=lambda text: int(text, 0), default=GX9_LINK_BASE,
                        help=f"program linked base address (default: 0x{GX9_LINK_BASE:x})")
    parser.add_argument("--expect-key-offset", type=lambda text: int(text, 0) or None,
                        default=GX9_PROGRAM_OFFSET,
                        help="expected public-key offset in `program`; 0 disables the exact "
                             f"check (default: 0x{GX9_PROGRAM_OFFSET:x})")
    parser.add_argument("--selftest-only", action="store_true",
                        help="run the RFC 6979 A.2.5 arithmetic self-test and exit")
    args = parser.parse_args(argv)

    if args.selftest_only:
        ok = rfc6979_selftest()
        print(f"RFC 6979 A.2.5 P-256/SHA-256 self-test: {'PASS' if ok else 'FAIL'}")
        return 0 if ok else 1

    if args.report and args.report.exists():
        print(f"refusing to overwrite existing report: {args.report}", file=sys.stderr)
        return 1

    try:
        image = read_image(args.image)
        program = args.program.read_bytes()
        report = analyse(image, program, image_path=str(args.image),
                         expect_model=args.expect_model, link_base=args.link_base,
                         expect_key_offset=args.expect_key_offset)
    except (VerifyError, OSError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"image            : {args.image} ({len(image):,} B) "
              f"sha256 {report['image']['sha256']}")
        print(f"model / version  : {report['image']['model']} / {report['image']['version_bcd']}")
        print(f"outer CRC32      : {report['image']['outer_crc32']['stored']} OK")
        print(f"signed message   : [{report['signed_message']['start']}, "
              f"{report['signed_message']['end_exclusive']}) = "
              f"{report['signed_message']['bytes']} B, {report['signed_message']['component_count']} records")
        print(f"digest (SHA-256) : {report['signed_message']['sha256']}")
        print(f"public key       : program+{report['public_key']['component_offset']} "
              f"({report['public_key']['linked_address']}), sha256 {report['public_key']['sha256']}")
        print(f"pure python      : {'VALID' if report['verification']['pure_python'] else 'INVALID'}")
        print(f"openssl backend  : {'VALID' if report['verification']['openssl_backend'] else 'INVALID'}")
        print(f"negative controls: "
              f"{sum(report['controls'].values())}/{len(report['controls'])} rejected as required")
        verdict = "REPRODUCED" if report["signature_format_reproduced"] else "NOT REPRODUCED"
        print(f"\nverdict          : signature format {verdict}")
        print("limits           : verification only; no signing, no private key, "
              "no evidence that a modified package would be accepted by a camera")

    if args.report:
        args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                               encoding="utf-8")
        print(f"report written   : {args.report}")

    return 0 if report["signature_format_reproduced"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
