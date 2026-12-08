#!/usr/bin/env python3
"""rebuild_gx9 -- MC282 (DC-GX9 V1.5) UPD container rebuild: roundtrip proof + unsigned packaging.

This is the GX9 port of `repo/installer/gx80inst/rebuild.py` (which hard-codes
`MODEL=b"MC262"`, the GX80 AES-5 key and GX80's TOC layout).  Nothing here talks
to a camera, writes flash/EEPROM, or is claimed to be flashable: mode B produces
an **unsigned** container whose 64-byte ECDSA slot is left zero, exactly like the
upstream GX80 rebuild leaves it for `gx80_sign.py`.

Why this file exists
--------------------
Upstream rebuild only *patches* an existing package in place: it keeps every
untouched component's ciphertext and only re-encrypts the patched ones, so it
never has to derive the header/directory fields.  For GX9 we want to prove we
can build the container from plaintext alone, then use that to package edited
content.  Mode A is that proof: decrypt the official package, throw the ciphertext
away, rebuild every byte from plaintext, and compare bit-for-bit with the official
file (splicing only the ECDSA signature, which we cannot produce).

Container rules implemented here (all from `reports/upd-format.md`, verified on
`fw/GX9__V15.bin`; every one is re-checked at runtime, not assumed)
-------------------------------------------------------------------
Outer header, 0x000..0x03F (repeated verbatim at 0x2A0..0x2DF):

    0x000  "UPD\\0"
    0x004  u32 block/header size  = 0x200
    0x008  u32 format revision    = 0x200
    0x00C  char[16] model id      = "MC282" (NUL padded)
    0x01C  u16 build revision     = 0x0151
    0x01E  u16 firmware version   = 0x0151 (BCD 1.5.1)
    0x020  u32 container rev/toc  = 0x00010004
    0x024  u32 build stamp        = 0x06220841 (BCD MMDD+HHMM, inferred)
    0x02C  u32 hash mode          = 3 (SHA-256)
    0x034  u32 enc mode           = 3 (5-round AES-128-CBC, per-section IV)
    0x038  u32 payload offset     = 0x200
    0x03C  u32 payload length     = file_size - 0x200
    0x040  u32 CRC32              = crc32(file[0x200:])   <- outer only
    0x044  u32 data byte count    = file_size - data_start
    0x048..0x1FF  zero

    0x200  "panasonic\\0\\0\\0", zero padded to 0x220
    0x220  u8[64] ECDSA P-256 r||s   <- NOT reproducible; zeroed in mode B
    0x260..0x29F  zero

Inner "header continuation" at 0x2A0 (its 0x00..0x3F is a copy of the outer one):

    0x2E0  u32 first section payload_off (= data_start - 0x200)
    0x2E4  u32 total section bytes
    0x2E8  u32 record count
    0x2EC  directory: count * 0x5C, then zero padding to data_start (0x200 grid)

Directory record, 0x5C bytes:

    0x00 char[12] name (NUL padded)
    0x0C u32 payload_off  (file offset = payload_off + 0x200)
    0x10 u32 size         (plaintext size; the cipher is length preserving)
    0x14 u32 load_addr
    0x18 u32 type         (3 = 5-round AES-128-CBC ciphertext, 2 = stored as-is)
    0x1C u8[32] SHA-256 of the *plaintext*
    0x3C u8[16] CBC IV for this section (all zero for type 2)
    0x4C u8[16] reserved, zero

Section data is contiguous from data_start; original sections are all 0x200
aligned (so are their sizes), which this tool enforces for anything it packages.

Modes
-----
    roundtrip   official package -> decrypt -> rebuild from plaintext -> byte compare
    pack        plaintext directory -> unsigned UPD (signature slot zeroed)
    selftest    crypto known-answer vectors + fail-closed negative controls

Exit codes: 0 = success, 1 = usage/IO, 2 = FAIL-CLOSED (any mismatch).
The AES key is read from --key-file (default secrets/gx9_key.hex) and is never
printed or written to any artefact; only its SHA-256 fingerprint is shown.

Usage
-----
    python port/gx9/rebuild_gx9.py selftest
    python port/gx9/rebuild_gx9.py roundtrip --json out/gx9_pkg/roundtrip.json
    python port/gx9/rebuild_gx9.py pack --plain out/gx9_dec \
        --template fw/GX9__V15.bin --out out/gx9_pkg/gx9_unsigned.bin
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kit import aes5  # noqa: E402
from kit import upd as U  # noqa: E402

DEFAULT_BIN = ROOT / "fw" / "GX9__V15.bin"
DEFAULT_KEY_FILE = ROOT / "secrets" / "gx9_key.hex"
DEFAULT_DEC_DIR = ROOT / "out" / "gx9_dec"

TOC_OFF = U.TOC_OFF          # 0x2EC
REC = U.REC                  # 0x5C
BLOCK = U.BLOCK              # 0x200, payload base and alignment
INNER_OFF = U.INNER_OFF      # 0x2A0
SIG_OFF = 0x220
SIG_LEN = 0x40
ZEROS_64 = bytes(64)

ROUNDS = 5                   # reduced-round AES-128, encMode 3


class RebuildError(Exception):
    """Any mismatch or unsupported input.  Always maps to exit code 2."""


# --------------------------------------------------------------------------- key
def load_key(path: Path) -> bytes:
    try:
        raw = path.read_text(encoding="ascii").strip()
    except OSError as exc:
        raise SystemExit(f"cannot read key file {path}: {exc}")
    if raw.lower().startswith("0x"):
        raw = raw[2:]
    try:
        key = bytes.fromhex(raw)
    except ValueError:
        raise SystemExit(f"{path}: not hex")
    if len(key) != 16:
        raise SystemExit(f"{path}: key must be 32 hex chars / 16 bytes, got {len(key)}")
    return key


def key_fingerprint(key: bytes) -> str:
    """The public fingerprint (reports/upd-format.md 6.4).  Never the key itself."""
    return hashlib.sha256(key).hexdigest()


# ------------------------------------------------------- 5-round AES encrypt core
# Decryption already lives in kit/aes5.py (numpy, verified against the directory
# SHA-256 of all 27 encrypted sections).  Encryption has to exist for a rebuild;
# it is added here rather than in kit/aes5.py so that kernel stays untouched.
# 32-bit T-tables are the usual fast AES formulation and are derived from the same
# S-box the decryptor uses, so the two paths cannot drift apart.

def _rotr(word: int, n: int) -> int:
    return ((word >> n) | (word << (32 - n))) & 0xFFFFFFFF


def _make_te_tables():
    sb = aes5.SBOX
    te0 = [((aes5._mul(sb[x], 2) << 24) | (sb[x] << 16) | (sb[x] << 8) | aes5._mul(sb[x], 3))
           for x in range(256)]
    return te0, [_rotr(w, 8) for w in te0], [_rotr(w, 16) for w in te0], [_rotr(w, 24) for w in te0]


TE0, TE1, TE2, TE3 = _make_te_tables()


def _round_key_words(key: bytes, rounds: int) -> list:
    sched = aes5.expand_key(key, rounds)
    return list(struct.unpack(">%dI" % (4 * (rounds + 1)), sched))


def cbc_encrypt(data: bytes, key: bytes, iv: bytes, rounds: int = ROUNDS,
                chunk: int = 1 << 16) -> bytes:
    """CBC encryption (same round count / key schedule as kit.aes5 decryption).

    Equivalent to the upstream T-table codec in
    repo/installer/gx80inst/aes5.py::cbc(..., encrypt=True); selftest()
    cross-checks the two implementations when that file is present.
    """
    if len(data) % 16:
        raise RebuildError(f"cipher input length {len(data)} is not a multiple of 16")
    if len(iv) != 16:
        raise RebuildError("IV must be 16 bytes")
    rk = _round_key_words(key, rounds)
    t0, t1, t2, t3, box = TE0, TE1, TE2, TE3, aes5.SBOX
    out = bytearray()
    c0, c1, c2, c3 = struct.unpack(">4I", iv)
    for off in range(0, len(data), chunk):
        piece = data[off:off + chunk]
        n = len(piece) // 16
        words = struct.unpack(">%dI" % (4 * n), piece)
        enc = [0] * (4 * n)
        o = 0
        for i in range(0, 4 * n, 4):
            s0 = words[i] ^ c0 ^ rk[0]
            s1 = words[i + 1] ^ c1 ^ rk[1]
            s2 = words[i + 2] ^ c2 ^ rk[2]
            s3 = words[i + 3] ^ c3 ^ rk[3]
            k = 4
            for _ in range(rounds - 1):
                u0 = t0[s0 >> 24] ^ t1[(s1 >> 16) & 255] ^ t2[(s2 >> 8) & 255] ^ t3[s3 & 255] ^ rk[k]
                u1 = t0[s1 >> 24] ^ t1[(s2 >> 16) & 255] ^ t2[(s3 >> 8) & 255] ^ t3[s0 & 255] ^ rk[k + 1]
                u2 = t0[s2 >> 24] ^ t1[(s3 >> 16) & 255] ^ t2[(s0 >> 8) & 255] ^ t3[s1 & 255] ^ rk[k + 2]
                u3 = t0[s3 >> 24] ^ t1[(s0 >> 16) & 255] ^ t2[(s1 >> 8) & 255] ^ t3[s2 & 255] ^ rk[k + 3]
                s0, s1, s2, s3 = u0, u1, u2, u3
                k += 4
            c0 = ((box[s0 >> 24] << 24) | (box[(s1 >> 16) & 255] << 16)
                  | (box[(s2 >> 8) & 255] << 8) | box[s3 & 255]) ^ rk[k]
            c1 = ((box[s1 >> 24] << 24) | (box[(s2 >> 16) & 255] << 16)
                  | (box[(s3 >> 8) & 255] << 8) | box[s0 & 255]) ^ rk[k + 1]
            c2 = ((box[s2 >> 24] << 24) | (box[(s3 >> 16) & 255] << 16)
                  | (box[(s0 >> 8) & 255] << 8) | box[s1 & 255]) ^ rk[k + 2]
            c3 = ((box[s3 >> 24] << 24) | (box[(s0 >> 16) & 255] << 16)
                  | (box[(s1 >> 8) & 255] << 8) | box[s2 & 255]) ^ rk[k + 3]
            enc[o] = c0
            enc[o + 1] = c1
            enc[o + 2] = c2
            enc[o + 3] = c3
            o += 4
        out += struct.pack(">%dI" % (4 * n), *enc)
    return bytes(out)


def cbc_decrypt(data: bytes, key: bytes, iv: bytes, rounds: int = ROUNDS) -> bytes:
    return aes5.cbc_decrypt_fast(data, key, iv, rounds)


# --------------------------------------------------------------------- framing
def align_up(value: int, grid: int = BLOCK) -> int:
    return (value + grid - 1) // grid * grid


def data_start_for(record_count: int) -> int:
    """First section file offset: the TOC padded up to the 0x200 grid."""
    return align_up(TOC_OFF + record_count * REC, BLOCK)


def header_block(model: str, build_rev: int, fw_version: int, cont_rev: int,
                 build_stamp: int, hash_mode: int, enc_mode: int) -> bytes:
    """The 0x40-byte header prefix shared by the outer header and 0x2A0 copy.

    CRC at 0x40 and the length fields after it are *not* part of this block.
    """
    h = bytearray(0x40)
    h[0:4] = b"UPD\0"
    struct.pack_into("<I", h, 0x04, BLOCK)
    struct.pack_into("<I", h, 0x08, BLOCK)
    model_bytes = model.encode("ascii")[:16]
    if len(model_bytes) > 15:
        raise RebuildError("model id longer than 15 bytes")
    h[0x0C:0x0C + len(model_bytes)] = model_bytes
    struct.pack_into("<H", h, 0x1C, build_rev)
    struct.pack_into("<H", h, 0x1E, fw_version)
    struct.pack_into("<I", h, 0x20, cont_rev)
    struct.pack_into("<I", h, 0x24, build_stamp)
    struct.pack_into("<I", h, 0x2C, hash_mode)
    struct.pack_into("<I", h, 0x34, enc_mode)
    struct.pack_into("<I", h, 0x38, BLOCK)
    # 0x03C payload length is filled in by build_package
    return bytes(h)


def template_meta(img: U.UpdImage) -> dict:
    """Everything the builder needs from an existing package (no plaintext)."""
    d = img.data
    return {
        "model": img.model,
        "build_rev": img.build_rev,
        "fw_version": img.fw_version_bcd,
        "cont_rev": struct.unpack_from("<I", d, 0x20)[0],
        "build_stamp": struct.unpack_from("<I", d, 0x24)[0],
        "hash_mode": img.hash_mode,
        "enc_mode": img.enc_mode,
        "sections": [{"name": s.name, "load_addr": s.load_addr, "type": s.type,
                      "iv": s.iv, "size": s.size} for s in img.sections],
    }


def build_package(meta: dict, plains: dict, *, key: bytes | None = None,
                  signature: bytes | None = None, fresh_iv: bool = False,
                  rng=None) -> bytes:
    """Assemble a complete UPD from plaintext sections + template metadata.

    `plains` must contain every section name in `meta['sections']` (bytes).
    The result is deterministic except for `fresh_iv` / `signature`.  When the
    plaintext equals the official plaintext, the template IVs are reused and the
    official `signature` is passed in, the output is byte-identical to the
    official container.  With `signature=None` the differences are exactly the
    64-byte signature slot and the 4-byte CRC32 at 0x040 that covers it.
    """
    names = [s["name"] for s in meta["sections"]]
    missing = [n for n in names if n not in plains]
    if missing:
        raise RebuildError(f"plaintext missing for sections: {missing}")
    extra = [n for n in plains if n not in names]
    if extra:
        raise RebuildError(f"plaintext directory has unknown sections: {extra}")

    count = len(meta["sections"])
    start = data_start_for(count)
    first_rel = start - BLOCK

    # ---- validate + encrypt sections, laying them out contiguously
    records = []
    blobs = {}
    rel = first_rel
    for sec in meta["sections"]:
        plain = plains[sec["name"]]
        size = len(plain)
        if size % 0x10:
            raise RebuildError(f"{sec['name']}: size {size} is not a multiple of 16")
        if size % BLOCK:
            # Observed invariant for every official section; the camera writes by
            # 0x200 sectors, so refuse to emit anything else.
            raise RebuildError(f"{sec['name']}: size {size} is not 0x200 aligned")
        if size and sec["type"] == 3:
            if key is None:
                raise RebuildError(f"{sec['name']}: key required to encrypt type-3 section")
            iv = sec["iv"]
            if fresh_iv:
                if rng is None:
                    raise RebuildError("fresh_iv needs an RNG")
                iv = bytes(rng.getrandbits(8) for _ in range(16))
                if not any(iv):
                    iv = b"\x01" + bytes(15)
            cipher = cbc_encrypt(plain, key, iv)
        elif sec["type"] == 2:
            iv = bytes(16)
            cipher = plain
        else:
            raise RebuildError(f"{sec['name']}: unsupported type {sec['type']}")
        if len(cipher) != size:
            raise RebuildError(f"{sec['name']}: cipher length {len(cipher)} != plain {size}")
        blobs[sec["name"]] = cipher
        records.append((sec["name"], rel, size, sec["load_addr"], sec["type"],
                        hashlib.sha256(plain).digest(), iv))
        rel += size

    total_data = rel - first_rel
    toc_end = TOC_OFF + count * REC
    if toc_end > start:                       # directory must fit before the data area
        raise RebuildError("directory does not fit in the 0x200 grid before data")
    if start != align_up(toc_end, BLOCK):
        raise RebuildError("internal layout error")

    file_size = start + total_data
    out = bytearray(file_size)

    # ---- outer header
    head = header_block(meta["model"], meta["build_rev"], meta["fw_version"],
                        meta["cont_rev"], meta["build_stamp"],
                        meta["hash_mode"], meta["enc_mode"])
    out[0x00:0x40] = head
    struct.pack_into("<I", out, 0x3C, file_size - BLOCK)      # payload length
    # 0x044..0x047 stays ZERO: both official packages (MC282 and MC262) have
    # zero here.  reports/upd-format.md 2 calls 0x044 "data byte count", but the
    # bytes say otherwise -- the data byte count lives at 0x2E4 only.  Corrected
    # by the roundtrip regression (see reports/mc282-rebuild.md).
    # 0x048..0x1FF stay zero

    # ---- vendor marker + signature slot + reserved
    out[0x200:0x20C] = b"panasonic\0\0\0"          # 9 chars + 3 NULs = 12 bytes
    if signature is not None:
        if len(signature) != SIG_LEN:
            raise RebuildError("signature must be 64 bytes")
        out[SIG_OFF:SIG_OFF + SIG_LEN] = signature
    # out[0x260:0x2A0] stays zero

    # ---- inner header: byte-for-byte copy of 0x000..0x040 (payload length
    # included -- both copies carry it), then the continuation fields
    out[INNER_OFF:INNER_OFF + 0x40] = out[0:0x40]
    struct.pack_into("<I", out, 0x2E0, first_rel)
    struct.pack_into("<I", out, 0x2E4, total_data)
    struct.pack_into("<I", out, 0x2E8, count)

    # ---- directory
    for i, (name, off, size, load, typ, digest, iv) in enumerate(records):
        at = TOC_OFF + i * REC
        nb = name.encode("ascii")
        if len(nb) > 12:
            raise RebuildError(f"section name too long: {name}")
        rec = bytearray(REC)
        rec[0:len(nb)] = nb                                 # NUL padded
        struct.pack_into("<4I", rec, 0x0C, off, size, load, typ)
        rec[0x1C:0x3C] = digest
        rec[0x3C:0x4C] = iv
        # 0x4C..0x5C reserved, zero
        out[at:at + REC] = rec
    # padding TOC->data and inner header->TOC stay zero

    # ---- section data
    for name, off, size, *_ in records:
        at = BLOCK + off
        out[at:at + size] = blobs[name]

    # ---- outer CRC32 over file[0x200:]
    struct.pack_into("<I", out, 0x40, zlib.crc32(bytes(out[BLOCK:])) & 0xFFFFFFFF)
    return bytes(out)


# ------------------------------------------------------------------ plaintext IO
def read_plain_dir(directory: Path, names: list[str]) -> dict:
    """Load `<name>.bin` or `<NN>_<name>.bin` for each TOC name, fail-closed."""
    if not directory.is_dir():
        raise RebuildError(f"plaintext directory not found: {directory}")
    files = {p.name: p for p in directory.iterdir() if p.is_file()}
    plains = {}
    missing = []
    for idx, name in enumerate(names):
        cand = [f"{name}.bin", f"{idx:02d}_{name}.bin"]
        hit = next((files[c] for c in cand if c in files), None)
        if hit is None:
            missing.append(name)
            continue
        plains[name] = hit.read_bytes()
    if missing:
        raise RebuildError(f"plaintext files missing for: {missing}")
    return plains


def verify_container(blob: bytes, key: bytes, plains: dict) -> dict:
    """Independent check of a package we just built: parse it back, decrypt every
    section and compare both the directory SHA-256 and the actual bytes."""
    img = U.UpdImage("<built>", data=blob)
    ok, checks = img.verify()
    failed = [c for c in checks if not c[1]]
    if not img.record_count == len(plains):
        raise RebuildError("built package record count differs")
    per = []
    for sec in img.sections:
        got = img.decrypt_section(sec, key) if sec.encrypted else img.raw_bytes(sec)
        same = got == plains[sec.name]
        per.append({"name": sec.name, "type": sec.type, "size": sec.size,
                    "plaintext_equal": same, "sha256_equal": hashlib.sha256(got).digest() == sec.sha256})
        if not same:
            raise RebuildError(f"built package: {sec.name} plaintext differs after re-decrypt")
    if failed:
        raise RebuildError(f"built package: container invariants failed: {failed}")
    return {"checks": len(checks), "sections": per}


# ------------------------------------------------------------------ mode A
def mode_roundtrip(bin_path: Path, key: bytes, json_out: Path | None) -> int:
    t0 = time.time()
    img = U.UpdImage.open(str(bin_path))
    official_sha = hashlib.sha256(img.data).hexdigest()
    print(f"official : {bin_path}  {len(img.data):,} B  sha256 {official_sha}")
    print(f"model    : {img.model}  fw {img.fw_version}  hashMode={img.hash_mode} "
          f"encMode={img.enc_mode}  sections={img.record_count}")
    print(f"key      : fingerprint sha256 {key_fingerprint(key)} (value not shown)")

    ok, checks = img.verify()
    if not ok:
        raise RebuildError(f"official package fails its own invariants: {[c for c in checks if not c[1]]}")

    # ---- 1. decrypt everything, verifying the stored plaintext digests
    print("\n[1/4] decrypting 36 sections ...")
    plains = {}
    dec_rows = []
    for sec in img.sections:
        if sec.size == 0:
            plains[sec.name] = b""
            dec_rows.append({"name": sec.name, "type": sec.type, "size": 0,
                             "sha256_ok": hashlib.sha256(b"").digest() == sec.sha256})
            continue
        if sec.encrypted:
            plain = img.decrypt_section(sec, key)      # raises on digest mismatch
        else:
            plain = img.raw_bytes(sec)
            if hashlib.sha256(plain).digest() != sec.sha256:
                raise RebuildError(f"{sec.name}: plaintext section digest mismatch")
        if len(plain) != sec.size:
            raise RebuildError(f"{sec.name}: plaintext length mismatch")
        plains[sec.name] = plain
        dec_rows.append({"name": sec.name, "type": sec.type, "size": sec.size,
                         "sha256_ok": True})
    enc = sum(1 for s in img.sections if s.encrypted)
    print(f"      ok: {len(dec_rows)}/{img.record_count} sections, {enc} decrypted, "
          f"directory SHA-256 verified on every section")

    # ---- 2. rebuild from plaintext only, splicing the one field we cannot make
    print("[2/4] rebuilding container from plaintext (re-encrypt + digest + CRC) ...")
    meta = template_meta(img)
    # The CRC32 at 0x040 covers file[0x200:], i.e. it also covers the ECDSA
    # signature.  So the signature must be present before the CRC is computed --
    # a signer has to write r||s first and then fix 0x040 (see report).
    rebuilt = build_package(meta, plains, key=key, signature=img.signature)
    print(f"      rebuilt {len(rebuilt):,} B")

    # ---- 3. byte-compare against the official container
    print("[3/4] comparing with the official package, byte for byte ...")
    identical = rebuilt == img.data
    # An unsigned build (signature zero) can only differ in the signature and in
    # the CRC that depends on it; show that explicitly as an extra check.
    scratch = build_package(meta, plains, key=key, signature=None)
    uncounted = [i for i in range(len(scratch))
                 if i not in range(0x40, 0x44) and i not in range(SIG_OFF, SIG_OFF + SIG_LEN)
                 and scratch[i] != img.data[i]]

    # per-section evidence against the rebuilt-with-signature image
    sec_rows = []
    for i, sec in enumerate(img.sections):
        got = rebuilt[sec.file_off:sec.end]
        want = img.data[sec.file_off:sec.end]
        rec_off = TOC_OFF + i * REC
        rec_equal = rebuilt[rec_off:rec_off + REC] == img.data[rec_off:rec_off + REC]
        row = {"index": i, "name": sec.name, "type": sec.type, "size": sec.size,
               "plaintext_sha256_ok": dec_rows[i]["sha256_ok"],
               "directory_record_equal": rec_equal,
               "ciphertext_equal": got == want}
        sec_rows.append(row)

    # header / body field checks
    crc_calc = zlib.crc32(rebuilt[BLOCK:]) & 0xFFFFFFFF
    crc_field = struct.unpack_from("<I", rebuilt, 0x40)[0]
    field_checks = [
        ("outer+inner header 0x000..0x040", rebuilt[0:0x40] == img.data[0:0x40]),
        ("inner header copy 0x2A0..0x2E0", rebuilt[INNER_OFF:INNER_OFF + 0x40] == rebuilt[0:0x40]),
        ("vendor marker 0x200..0x220", rebuilt[0x200:0x220] == img.data[0x200:0x220]),
        ("payload length 0x03C", struct.unpack_from("<I", rebuilt, 0x3C)[0] == len(rebuilt) - BLOCK),
        ("0x044 is zero (both models; doc conflict)",
         struct.unpack_from("<I", rebuilt, 0x44)[0] == struct.unpack_from("<I", img.data, 0x44)[0] == 0),
        ("CRC32 0x040 = crc32(file[0x200:])", crc_field == crc_calc),
        ("first payload_off 0x2E0", struct.unpack_from("<I", rebuilt, 0x2E0)[0] == img.sections[0].payload_rel),
        ("total section bytes 0x2E4", struct.unpack_from("<I", rebuilt, 0x2E4)[0]
         == sum(s.size for s in img.sections) == len(rebuilt) - img.sections[0].file_off),
        ("record count 0x2E8", struct.unpack_from("<I", rebuilt, 0x2E8)[0] == img.record_count),
        ("TOC zero padding to data area", all(b == 0 for b in rebuilt[TOC_OFF + img.record_count * REC:
                                                                     img.sections[0].file_off])),
        ("whole file byte-identical", identical),
    ]

    sig_region_zero = scratch[SIG_OFF:SIG_OFF + SIG_LEN] == ZEROS_64
    unsigned_diff_confined = not uncounted

    n_sec_ok = sum(1 for r in sec_rows if r["ciphertext_equal"] and r["directory_record_equal"])
    n_dir_ok = sum(1 for r in sec_rows if r["directory_record_equal"])

    print("[4/4] independent re-parse of the rebuilt image ...")
    # Re-parse rebuilt (with signature) and decrypt again as a second pair of eyes.
    reparse = verify_container(rebuilt, key, plains)

    dur = time.time() - t0
    print("\n=== result ===")
    print(f"  sections identical      : {n_sec_ok}/{img.record_count}"
          f"  (directory records {n_dir_ok}/{img.record_count})")
    for label, good in field_checks:
        print(f"  {'PASS' if good else 'FAIL'}  {label}")
    print(f"  rebuilt sha256          : {hashlib.sha256(rebuilt).hexdigest()}")
    print(f"  official sha256         : {official_sha}")
    print(f"  unsigned build differs only at 0x040 CRC32 + 0x220..0x25F signature: "
          f"{unsigned_diff_confined} (signature slot zeroed: {sig_region_zero})")
    print(f"  independent re-parse    : {reparse['checks']} invariants, "
          f"{len(reparse['sections'])} sections re-decrypted")
    print(f"  elapsed                 : {dur:.1f}s")

    passed = (identical and all(good for _, good in field_checks) and n_sec_ok == img.record_count
              and n_dir_ok == img.record_count and unsigned_diff_confined
              and len(reparse["sections"]) == img.record_count)

    if json_out:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "tool": "port/gx9/rebuild_gx9.py",
            "mode": "roundtrip",
            "official": {"path": str(bin_path), "size": len(img.data), "sha256": official_sha},
            "model": img.model, "fw_version": img.fw_version,
            "hash_mode": img.hash_mode, "enc_mode": img.enc_mode,
            "key_fingerprint": key_fingerprint(key),
            "sections": sec_rows,
            "sections_identical": n_sec_ok,
            "directory_records_identical": n_dir_ok,
            "field_checks": [{"check": c, "ok": bool(g)} for c, g in field_checks],
            "rebuilt_sha256": hashlib.sha256(rebuilt).hexdigest(),
            "byte_identical": identical,
            "signature_region_zeroed": sig_region_zero,
            "unsigned_diff_confined_to_crc_and_signature": unsigned_diff_confined,
            "independent_reparse": {"invariants": reparse["checks"],
                                    "sections": reparse["sections"]},
            "elapsed_s": round(dur, 2),
            "passed": passed,
        }
        json_out.write_text(json.dumps(payload, indent=1), encoding="utf-8")
        print(f"  json                    : {json_out}")

    if not passed:
        raise RebuildError("roundtrip is NOT byte-identical")
    print("\nROUNDTRIP OK: rebuilt container is byte-identical to the official package.")
    return 0


# ------------------------------------------------------------------ mode B
def mode_pack(plain_dir: Path, template: Path, out_path: Path, key: bytes,
              fresh_iv: bool, label: str) -> int:
    import random
    t0 = time.time()
    img = U.UpdImage.open(str(template))
    meta = template_meta(img)
    names = [s["name"] for s in meta["sections"]]
    print(f"template : {template.name}  {img.model}  {img.record_count} sections")
    plains = read_plain_dir(plain_dir, names)
    changed = []
    for sec in img.sections:
        if len(plains[sec.name]) != sec.size:
            changed.append((sec.name, sec.size, len(plains[sec.name])))
    if changed:
        print(f"         sizes changed for {len(changed)} section(s): "
              f"{', '.join(f'{n} {a}->{b}' for n, a, b in changed)}")
    else:
        print("         all section sizes match the template")

    blob = build_package(meta, plains, key=key, signature=None,
                         fresh_iv=fresh_iv, rng=random.Random(0xC282))
    print(f"built    : {len(blob):,} B, signature slot zeroed (UNSIGNED)")

    report = verify_container(blob, key, plains)
    print(f"verified : {report['checks']} container invariants, "
          f"{len(report['sections'])}/{len(plains)} sections re-decrypted and byte-equal")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(blob)
    sha = hashlib.sha256(blob).hexdigest()
    manifest = {
        "tool": "port/gx9/rebuild_gx9.py",
        "mode": "pack",
        "artifact": out_path.name,
        "artifact_kind": "UPD container, UNSIGNED — verification artefact only",
        "signed": False,
        "flashable": False,
        "signature": "zeroed 64-byte ECDSA slot at 0x220; must be signed by the "
                     "vendor signing chain before it could ever be installed",
        "key_fingerprint": key_fingerprint(key),
        "template": {"path": str(template), "sha256": hashlib.sha256(img.data).hexdigest(),
                     "model": img.model},
        "plain_dir": str(plain_dir),
        "label": label,
        "size": len(blob),
        "sha256": sha,
        "fresh_iv": fresh_iv,
        "sections": [{"index": s.index, "name": s.name, "size": s.size, "type": s.type,
                      "load_addr": f"0x{s.load_addr:x}", "sha256": s.sha256.hex()}
                     for s in U.UpdImage("<built>", data=blob).sections],
        "size_changes": [{"name": n, "template": a, "packed": b} for n, a, b in changed],
        "elapsed_s": round(time.time() - t0, 2),
    }
    cache = out_path.with_suffix(out_path.suffix + ".json")
    cache.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"written  : {out_path}  sha256 {sha}")
    print(f"manifest : {cache}")
    print("WARNING  : unsigned intermediate. Not a flashable firmware. Do not put it on a camera.")
    return 0


# ------------------------------------------------------------------ selftest
def mode_selftest() -> int:
    failures = []

    def check(name, cond, detail=""):
        print(f"  {'PASS' if cond else 'FAIL'}  {name}{('  ' + detail) if detail else ''}")
        if not cond:
            failures.append(name)

    print("crypto known-answer tests")
    key10 = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    pt10 = bytes.fromhex("00112233445566778899aabbccddeeff")
    ct10 = bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")
    check("FIPS-197 AES-128 encrypt (10 rounds)", cbc_encrypt(pt10, key10, bytes(16), 10) == ct10)
    check("FIPS-197 AES-128 decrypt (10 rounds)", cbc_decrypt(ct10, key10, bytes(16), 10) == pt10)
    k5 = bytes.fromhex("350481b566d22d5b89dc46775e644622")     # public GM1 key (known vector)
    pt5 = bytes.fromhex("cd6a60a6c34c6893a76ad12db4d8bdf2")
    ct5 = bytes.fromhex("147069b0d8d7a35b439688d2b8e59278")
    check("5-round AES-128 encrypt KAT", cbc_encrypt(pt5, k5, bytes(16), 5) == ct5)
    check("5-round AES-128 decrypt KAT", cbc_decrypt(ct5, k5, bytes(16), 5) == pt5)
    check("kit.aes5 selftest", aes5.selftest(verbose=False))

    import random
    rnd = random.Random(0xC282)
    key = bytes(rnd.randrange(256) for _ in range(16))
    iv = bytes(rnd.randrange(256) for _ in range(16))
    blob = bytes(rnd.randrange(256) for _ in range(4096))
    ct = cbc_encrypt(blob, key, iv)
    check("CBC roundtrip (5 rounds, 4 KiB)", cbc_decrypt(ct, key, iv) == blob)
    check("CBC chaining (flip block 1 -> block 2 changes)",
          cbc_decrypt(ct[:16] + bytes([ct[16] ^ 1]) + ct[17:], key, iv)[16:32] != blob[16:32])

    up = ROOT / "repo" / "installer" / "gx80inst" / "aes5.py"
    if up.is_file():
        import importlib.util
        spec = importlib.util.spec_from_file_location("upstream_aes5", str(up))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        theirs = mod.cbc(blob, key, iv, encrypt=True)
        check("encrypt == upstream repo/installer/gx80inst/aes5.py", theirs == ct)
    else:
        print("  SKIP  upstream aes5.py not present")

    print("\nfail-closed negative controls (must be rejected)")
    img = U.UpdImage.open(str(DEFAULT_BIN))
    sec = next(s for s in img.sections if s.encrypted and s.size)
    key = load_key(DEFAULT_KEY_FILE)

    # 1) one flipped ciphertext bit must break the stored plaintext digest
    tampered = bytearray(img.data)
    tampered[sec.file_off + 17] ^= 0x01
    try:
        U.UpdImage("<tampered>", data=bytes(tampered)).decrypt_section(sec, key)
        check("tampered ciphertext detected", False, "decrypt_section accepted it")
    except U.UpdError:
        check("tampered ciphertext detected", True, "SHA-256 mismatch raised")

    # 2) a wrong IV must break the same digest
    wrong_iv = U.Section(sec.index, sec.name, sec.payload_rel, sec.size, sec.load_addr,
                         sec.type, sec.sha256, b"\x01" * 16, BLOCK)
    try:
        U.UpdImage("<bad iv>", data=img.data).decrypt_section(wrong_iv, key)
        check("wrong IV detected", False, "accepted a wrong IV")
    except U.UpdError:
        check("wrong IV detected", True)

    # 3) a wrong key must break it too
    try:
        U.UpdImage("<bad key>", data=img.data).decrypt_section(sec, bytes(16))
        check("wrong key detected", False)
    except U.UpdError:
        check("wrong key detected", True)

    if failures:
        print(f"\nSELFTEST FAILED: {failures}")
        return 2
    print("\nSELFTEST OK")
    return 0


# ------------------------------------------------------------------ main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    rt = sub.add_parser("roundtrip", help="decrypt -> rebuild -> compare with the official package")
    rt.add_argument("--bin", type=Path, default=DEFAULT_BIN)
    rt.add_argument("--key-file", type=Path, default=DEFAULT_KEY_FILE)
    rt.add_argument("--json", type=Path, default=None)

    pk = sub.add_parser("pack", help="pack a plaintext directory into an unsigned UPD")
    pk.add_argument("--plain", type=Path, default=DEFAULT_DEC_DIR)
    pk.add_argument("--template", type=Path, default=DEFAULT_BIN,
                    help="existing package whose directory metadata (names/load/type/IV) is reused")
    pk.add_argument("--out", type=Path, default=ROOT / "out" / "gx9_pkg" / "gx9_unsigned.bin")
    pk.add_argument("--key-file", type=Path, default=DEFAULT_KEY_FILE)
    pk.add_argument("--fresh-iv", action="store_true", help="randomise per-section CBC IVs")
    pk.add_argument("--label", default="unsigned verification build")

    sub.add_parser("selftest", help="crypto KATs + fail-closed negative controls")

    a = ap.parse_args(argv)
    try:
        if a.cmd == "selftest":
            return mode_selftest()
        key = load_key(a.key_file)
        if a.cmd == "roundtrip":
            return mode_roundtrip(a.bin, key, a.json)
        if a.cmd == "pack":
            return mode_pack(a.plain, a.template, a.out, key, a.fresh_iv, a.label)
        raise SystemExit(1)
    except RebuildError as exc:
        print(f"FAIL-CLOSED: {exc}", file=sys.stderr)
        return 2
    except U.UpdError as exc:
        print(f"FAIL-CLOSED (container): {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
