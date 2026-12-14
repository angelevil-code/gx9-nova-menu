#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""filmx_patch_firmware.py -- build the FILMX loader package from YOUR official GX9 1.51.

WHAT IT DOES (offline only; no USB, no camera, no network)
----------------------------------------------------------
Input : an unmodified official Panasonic DC-GX9 V1.5 firmware file
        (`GX9__V15.bin`, 102,538,240 bytes,
        sha256 c08354c91d083d74b274c4884ab4f06d3f72e47ea289ea80c9685f2292f5b801).
Output: a card-root firmware package (same size) that adds the FILMX loader to
        the GX9 1.51 firmware.  It is byte-for-byte the package we flashed
        (sha256 71223fd1c0a144a38dc447d7710a244caa24a2a24136b71bbcfe031451d8380f).

The four changes inside the `program` section (189 bytes total):
  1. program+0x1F000 (runtime 0x03E9F000)  152 B  FF cavity -> loader stub
  2. program+0x1F100 (runtime 0x03E9F100)   32 B  FF cavity -> 0x00 (loader status)
  3. program+0xE0002 (runtime 0x03F60002)    1 B  0x51 -> 0x54 (version word, 1.51 -> 1.54)
  4. program+0x1FD030 (runtime 0x0407D030)   4 B  bl 0x0407C8EE -> bl 0x03E9F000 (hook)
The container is then re-sealed the way the original loader package was:
  - only the `program` ciphertext is re-encrypted (5-round AES-128-CBC, same IV),
  - its directory record gets the new plaintext SHA-256,
  - the 64-byte ECDSA slot is zeroed (unsigned package, accepted only while the
    update-policy halfword is set in camera RAM -- that is the separate USB step),
  - the four container version halfwords (0x1C/0x1E/0x2BC/0x2BE) become 0x0154,
  - the outer CRC32 at 0x40 is recomputed and the file is checked from disk.

WHY A KEY IS NEEDED
-------------------
The `program` section is encrypted with Panasonic's 5-round AES-128-CBC using a
16-byte key that is not derivable from the firmware file (it lives in the
camera RAM).  This tool therefore needs a 16-byte key file (32 hex chars) and
verifies its public SHA-256 fingerprint before using it:
    527bb069f7940900d77f3878a71e9c8bc9a4ac39145a505a4b6fda83c331ac9b
The key is NEVER embedded in this file and NEVER printed.  You must obtain the
key file from the FILMX project together with the installer (or extract it
from your own camera following reports/gx9-key-runbook.md -- read-only).

NOT DISTRIBUTED
---------------
This tool contains no Panasonic firmware bytes.  It only contains the 152-byte
FILMX loader stub (our own code) and container/crypto logic.  You supply the
official firmware from Panasonic.

USAGE
-----
    python tools/filmx_patch_firmware.py <official GX9__V15.bin> \
        --key-file gx9_key.hex \
        --out FILMX/GX9__V15.bin \
        --emit-program FILMX/03_program.bin

    # optional exact read-back check after flashing (three 1 KiB service reads):
    python tools/filmx_patch_firmware.py --verify-blocks \
        --version-block version.bin --hook-block hook.bin --stub-block stub.bin

Exit codes: 0 = success, 1 = usage/IO, 2 = refused / verification failed
            (nothing is written on any failure).
"""
from __future__ import annotations

import argparse
import hashlib
import os
import struct
import sys
import zlib
from pathlib import Path

# ------------------------------------------------------------------ constants
BLOCK = 0x200
INNER_OFF = 0x2A0
TOC_OFF = 0x2EC
REC = 0x5C
SIG_OFF = 0x220
SIG_LEN = 0x40
CRC_OFF = 0x40
VERSION_OLD = 0x0151
VERSION_NEW = 0x0154
ROUNDS = 5

OFFICIAL_SHA256 = "c08354c91d083d74b274c4884ab4f06d3f72e47ea289ea80c9685f2292f5b801"
OFFICIAL_SIZE = 102538240
OFFICIAL_MODEL = "MC282"
OFFICIAL_PROGRAM_SHA256 = "72f1c9063ed462c6105f1f7ddfadef582d7c832a6aa394ce1e87a1790b03c65c"
OUTPUT_SHA256 = "71223fd1c0a144a38dc447d7710a244caa24a2a24136b71bbcfe031451d8380f"
OUTPUT_PROGRAM_SHA256 = "1d9a2d77c815402468201cf4a4bb28a2a33aeb3e92a891dde23c2b4d91fa5e8b"
LOADER_FULL_SHA256 = "aab8795b41cff717f3a14187a926147986fae9ea5ea66c025bfa5db75b93fadf"
LOADER_152_SHA256 = "dd7572944cb999e4cfc883f17150bc8fbc95876dd90ec624a93d0abdb17c2beb"
KEY_FINGERPRINT = "527bb069f7940900d77f3878a71e9c8bc9a4ac39145a505a4b6fda83c331ac9b"

# Runtime base of the `program` section (0x03E80000).  Addresses in the docs are
# runtime addresses; program-relative offset = runtime - 0x03E80000.
PROGRAM_RUNTIME_BASE = 0x03E80000

# program-relative offsets and the exact expected bytes
STUB_OFF, STUB_LEN = 0x1F000, 152
STATUS_OFF, STATUS_LEN = 0x1F100, 32
VERSION_OFF = 0xE0002
HOOK_OFF, HOOK_LEN = 0x1FD030, 4
HOOK_OLD = bytes.fromhex("fff75dfc")   # bl 0x0407C8EE
HOOK_NEW = bytes.fromhex("21f6e6ff")   # bl 0x03E9F000
VERSION_BLOCK_OLD = bytes.fromhex("51015101")
VERSION_BLOCK_NEW = bytes.fromhex("51015401")

# The 152-byte FILMX loader stub (out/loader_gx9.bin[0:152]).  Our own code.
LOADER_152 = bytes.fromhex(
    "7fb588b0214c224ee0680130e06068460ff2500102220023164da8472060d8b968"
    "4631464ff48012134b9847606005466846124b98470c2d0edb3068154988420ad"
    "1304629460e4b98470e4b984706f1090120468847a06008b0bde87f40dff828f0"
    "00bf613a5c4758394c44522e42494e0000bf2d9a2004eb9b2004dd9b20048c68"
    "3204a0693204efc8070400f1e9030030a10047584c44"
)
assert len(LOADER_152) == STUB_LEN and \
    hashlib.sha256(LOADER_152).hexdigest() == LOADER_152_SHA256

# --------------------------------------------------------------- AES-5 (5 rounds)
# Same scheme as kit/aes5.py + port/gx9/rebuild_gx9.py (encMode 3): AES-128 with
# only 5 rounds, CBC, per-section IV, no padding.  Kept self-contained so this
# script runs without the rest of the repository.
SBOX = bytes([
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
])
INV_SBOX = bytearray(256)
for _i, _v in enumerate(SBOX):
    INV_SBOX[_v] = _i
INV_SBOX = bytes(INV_SBOX)
RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36]
INV_SHIFT_PERM = [0] * 16
for _c in range(4):
    for _r in range(4):
        INV_SHIFT_PERM[_r + 4 * _c] = _r + 4 * ((_c - _r) % 4)


def _xt(a):
    a <<= 1
    return (a ^ 0x1B) & 0xFF if a & 0x100 else a


def _mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xt(a)
        b >>= 1
    return r


MUL9 = bytes(_mul(i, 9) for i in range(256))
MUL11 = bytes(_mul(i, 11) for i in range(256))
MUL13 = bytes(_mul(i, 13) for i in range(256))
MUL14 = bytes(_mul(i, 14) for i in range(256))


def expand_key(key: bytes, rounds: int = ROUNDS) -> bytes:
    if len(key) != 16:
        raise ValueError("key must be 16 bytes")
    w = [list(key[i:i + 4]) for i in range(0, 16, 4)]
    for i in range(4, 4 * (rounds + 1)):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = t[1:] + t[:1]
            t = [SBOX[x] for x in t]
            t[0] ^= RCON[i // 4 - 1]
        w.append([w[i - 4][j] ^ t[j] for j in range(4)])
    out = bytearray()
    for rk in range(rounds + 1):
        for c in range(4):
            out.extend(w[4 * rk + c])
    return bytes(out)


def _decrypt_block(block: bytes, rk: bytes, rounds: int = ROUNDS) -> bytes:
    s = [block[i] ^ rk[rounds * 16 + i] for i in range(16)]
    for rnd in range(rounds - 1, 0, -1):
        s = [INV_SBOX[s[INV_SHIFT_PERM[i]]] ^ rk[rnd * 16 + i] for i in range(16)]
        out = [0] * 16
        for c in range(4):
            a0, a1, a2, a3 = s[4 * c], s[4 * c + 1], s[4 * c + 2], s[4 * c + 3]
            out[4 * c + 0] = MUL14[a0] ^ MUL11[a1] ^ MUL13[a2] ^ MUL9[a3]
            out[4 * c + 1] = MUL9[a0] ^ MUL14[a1] ^ MUL11[a2] ^ MUL13[a3]
            out[4 * c + 2] = MUL13[a0] ^ MUL9[a1] ^ MUL14[a2] ^ MUL11[a3]
            out[4 * c + 3] = MUL11[a0] ^ MUL13[a1] ^ MUL9[a2] ^ MUL14[a3]
        s = out
    s = [INV_SBOX[s[INV_SHIFT_PERM[i]]] ^ rk[i] for i in range(16)]
    return bytes(s)


def cbc_decrypt(data: bytes, key: bytes, iv: bytes, rounds: int = ROUNDS) -> bytes:
    rk = expand_key(key, rounds)
    out = bytearray()
    prev = iv
    n = len(data) - len(data) % 16
    for i in range(0, n, 16):
        blk = data[i:i + 16]
        p = _decrypt_block(blk, rk, rounds)
        out.extend(a ^ b for a, b in zip(p, prev))
        prev = blk
    return bytes(out)


def _rotr(word: int, n: int) -> int:
    return ((word >> n) | (word << (32 - n))) & 0xFFFFFFFF


def _make_te_tables():
    te0 = [((_mul(SBOX[x], 2) << 24) | (SBOX[x] << 16) | (SBOX[x] << 8) | _mul(SBOX[x], 3))
           for x in range(256)]
    return te0, [_rotr(w, 8) for w in te0], [_rotr(w, 16) for w in te0], [_rotr(w, 24) for w in te0]


TE0, TE1, TE2, TE3 = _make_te_tables()


def cbc_encrypt(data: bytes, key: bytes, iv: bytes, rounds: int = ROUNDS) -> bytes:
    if len(data) % 16:
        raise ValueError(f"cipher input length {len(data)} is not a multiple of 16")
    if len(iv) != 16:
        raise ValueError("IV must be 16 bytes")
    sched = expand_key(key, rounds)
    rk = list(struct.unpack(">%dI" % (4 * (rounds + 1)), sched))
    t0, t1, t2, t3, box = TE0, TE1, TE2, TE3, SBOX
    n = len(data) // 16
    words = struct.unpack(">%dI" % (4 * n), data)
    enc = [0] * (4 * n)
    c0, c1, c2, c3 = struct.unpack(">4I", iv)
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
        enc[i] = c0
        enc[i + 1] = c1
        enc[i + 2] = c2
        enc[i + 3] = c3
    return struct.pack(">%dI" % (4 * n), *enc)


# ------------------------------------------------------------------ UPD parsing
class PatchError(Exception):
    """Any refused input / failed check.  Maps to exit code 2."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _cstr(raw: bytes) -> str:
    return raw.split(b"\0", 1)[0].decode("ascii", "replace")


class Section:
    __slots__ = ("index", "name", "rel", "size", "load", "type", "digest", "iv", "file_off", "data")

    def __init__(self, index, raw_rec, payload_off, data):
        self.index = index
        self.name = _cstr(raw_rec[0:12])
        self.rel, self.size, self.load, self.type = struct.unpack_from("<4I", raw_rec, 12)
        self.digest = raw_rec[28:60]
        self.iv = raw_rec[60:76]
        self.file_off = payload_off + self.rel
        self.data = data


class UpdFile:
    """Minimal read-only view of a MC282 UPD container (same layout as kit/upd.py)."""

    def __init__(self, data: bytes, label: str = "<mem>"):
        self.data = data
        self.label = label
        self._parse()

    def _parse(self):
        d = self.data
        if len(d) < INNER_OFF or d[:4] != b"UPD\x00":
            raise PatchError(f"{self.label}: 不是 Panasonic UPD 固件文件（开头不是 UPD 魔数）")
        if d[0x200:0x209] != b"panasonic":
            raise PatchError(f"{self.label}: UPD 容器缺少 0x200 处的 panasonic 标记")
        self.model = _cstr(d[0x0C:0x1C])
        self.build_rev = struct.unpack_from("<H", d, 0x1C)[0]
        self.fw_version = struct.unpack_from("<H", d, 0x1E)[0]
        self.cont_rev = struct.unpack_from("<I", d, 0x20)[0]
        self.build_stamp = struct.unpack_from("<I", d, 0x24)[0]
        self.hash_mode = struct.unpack_from("<I", d, 0x2C)[0]
        self.enc_mode = struct.unpack_from("<I", d, 0x34)[0]
        self.payload_off = struct.unpack_from("<I", d, 0x38)[0]
        self.payload_len = struct.unpack_from("<I", d, 0x3C)[0]
        self.signature = d[SIG_OFF:SIG_OFF + SIG_LEN]
        self.record_count = struct.unpack_from("<I", d, INNER_OFF + 0x48)[0]
        if not 0 < self.record_count <= 64:
            raise PatchError(f"{self.label}: 目录记录数不合理 ({self.record_count})")
        self.sections = []
        for i in range(self.record_count):
            base = TOC_OFF + i * REC
            raw = d[base:base + REC]
            if len(raw) < REC:
                raise PatchError(f"{self.label}: TOC 在第 {i} 条记录处被截断")
            sec = Section(i, raw, self.payload_off, raw)
            if sec.file_off + sec.size > len(d) or sec.file_off < self.payload_off:
                raise PatchError(f"{self.label}: 段 {sec.name} 超出文件范围")
            self.sections.append(sec)
        self.toc_end = TOC_OFF + self.record_count * REC

    def by_name(self, name: str) -> Section:
        for s in self.sections:
            if s.name == name:
                return s
        raise PatchError(f"{self.label}: 找不到 {name} 段")

    def raw_section(self, sec: Section) -> bytes:
        return self.data[sec.file_off:sec.file_off + sec.size]

    def verify_container(self) -> None:
        d = self.data
        if d[INNER_OFF:INNER_OFF + 4] != b"UPD\x00":
            raise PatchError(f"{self.label}: 内层 UPD 头损坏")
        if self.payload_off + self.payload_len != len(d):
            raise PatchError(f"{self.label}: payload 长度与文件大小不符")
        crc_stored = struct.unpack_from("<I", d, CRC_OFF)[0]
        crc_calc = zlib.crc32(d[self.payload_off:]) & 0xFFFFFFFF
        if crc_stored != crc_calc:
            raise PatchError(f"{self.label}: CRC32 不符 (0x{crc_stored:08x} != 0x{crc_calc:08x})")
        prev_end = None
        for s in self.sections:
            if s.type not in (2, 3):
                raise PatchError(f"{self.label}: 段 {s.name} 类型 {s.type} 不受支持")
            if prev_end is not None and s.rel != prev_end:
                raise PatchError(f"{self.label}: 段表不连续 (在 {s.name})")
            prev_end = s.rel + s.size
        if prev_end is None or prev_end + self.payload_off != len(d):
            raise PatchError(f"{self.label}: 段表末尾与文件末尾不符")
        if self.toc_end > self.sections[0].file_off:
            raise PatchError(f"{self.label}: 目录区与数据区重叠")


def decrypt_section(raw: bytes, key: bytes, iv: bytes) -> bytes:
    return cbc_decrypt(raw, key, iv, ROUNDS)


def encrypt_section(plain: bytes, key: bytes, iv: bytes) -> bytes:
    return cbc_encrypt(plain, key, iv, ROUNDS)


def diff_runs(a: bytes, b: bytes):
    """Maximal (start, end, length) ranges where a != b (end exclusive)."""
    runs = []
    n = min(len(a), len(b))
    i = 0
    while i < n:
        if a[i] != b[i]:
            j = i + 1
            while j < n and a[j] != b[j]:
                j += 1
            runs.append((i, j, j - i))
            i = j
        else:
            i += 1
    if len(a) != len(b):
        runs.append((n, max(len(a), len(b)), abs(len(a) - len(b))))
    return runs


# ---------------------------------------------------------------- key / loader
def load_key_bytes(text: str, source: str) -> bytes:
    raw = text.strip()
    if raw.lower().startswith("0x"):
        raw = raw[2:]
    raw = "".join(raw.split())
    try:
        key = bytes.fromhex(raw)
    except ValueError:
        raise PatchError(f"key file {source}: 不是十六进制文本")
    if len(key) != 16:
        raise PatchError(f"key file {source}: 需要 16 字节 (32 个十六进制字符)，实际 {len(key)} 字节")
    fp = hashlib.sha256(key).hexdigest()
    if fp != KEY_FINGERPRINT:
        raise PatchError(
            f"key file {source}: SHA-256 指纹不对\n"
            f"  期望 {KEY_FINGERPRINT}\n"
            f"  实际 {fp}\n"
            "这不是 GX9 的固件钥匙（或文件损坏）。工具不会使用错误的钥匙。")
    return key


def resolve_key(args) -> tuple[bytes, str]:
    if args.key_file:
        p = Path(args.key_file)
        try:
            return load_key_bytes(p.read_text(encoding="ascii"), str(p)), str(p)
        except OSError as exc:
            raise PatchError(f"读不了钥匙文件 {p}: {exc}")
    env = os.environ.get("FILMX_GX9_KEY")
    if env:
        return load_key_bytes(env, "环境变量 FILMX_GX9_KEY"), "env:FILMX_GX9_KEY"
    here = Path(__file__).resolve().parent
    candidates = [
        here / "gx9_key.hex",
        here.parent / "secrets" / "gx9_key.hex",
        Path.cwd() / "gx9_key.hex",
        Path.cwd() / "secrets" / "gx9_key.hex",
    ]
    for p in candidates:
        if p.is_file():
            try:
                return load_key_bytes(p.read_text(encoding="ascii"), str(p)), str(p)
            except OSError as exc:
                raise PatchError(f"读不了钥匙文件 {p}: {exc}")
    raise PatchError(
        "找不到 16 字节的 GX9 固件钥匙文件。\n"
        "  - 用 --key-file <路径> 指定（32 个十六进制字符），或设置环境变量 FILMX_GX9_KEY，或\n"
        "    把 gx9_key.hex 放在脚本旁边 / 仓库的 secrets/gx9_key.hex。\n"
        f"  - 钥匙的 SHA-256 指纹必须是 {KEY_FINGERPRINT}。\n"
        "  - 钥匙不随公开源码分发；请向 FILMX 项目索取（与安装包同渠道），\n"
        "    或按 reports/gx9-key-runbook.md 从你自己的相机只读提取。\n"
        "  - 本工具不会从官方固件里“猜”钥匙：那把钥匙不在固件文件里。")


def resolve_loader(args) -> tuple[bytes, str]:
    """Return the 152-byte stub; cross-check out/loader_gx9.bin when present."""
    here = Path(__file__).resolve().parent
    path = Path(args.loader) if args.loader else here.parent / "out" / "loader_gx9.bin"
    if path.is_file():
        data = path.read_bytes()
        if len(data) != 288:
            raise PatchError(f"loader 文件 {path}: 应为 288 字节，实际 {len(data)}")
        if sha256(data) != LOADER_FULL_SHA256:
            raise PatchError(
                f"loader 文件 {path}: sha256 与已知的 FILMX loader 不一致\n"
                f"  期望 {LOADER_FULL_SHA256}\n"
                f"  实际 {sha256(data)}")
        if data[:STUB_LEN] != LOADER_152:
            raise PatchError(f"loader 文件 {path}: 前 152 字节与内置副本不一致")
        if set(data[0x98:0x100]) != {0xFF} or set(data[0x100:0x120]) != {0}:
            raise PatchError(f"loader 文件 {path}: 0x98..0xFF 应全 FF、0x100..0x11F 应全 00")
        return data[:STUB_LEN], f"{path} (288 B, sha256 {LOADER_FULL_SHA256[:16]}...)"
    return LOADER_152, "内置副本 (152 B, sha256 " + LOADER_152_SHA256[:16] + "...)"


# --------------------------------------------------------------------- fitting
def diagnose_bad_input(data: bytes, label: str) -> str:
    actual = sha256(data)
    lines = [f"输入文件不是官方 GX9 1.51 固件（sha256 不匹配）。", f"  文件: {label}",
             f"  大小: {len(data):,} B", f"  实际 sha256: {actual}",
             f"  要求 sha256: {OFFICIAL_SHA256}"]
    if len(data) >= 0x40 and data[:4] == b"UPD\x00":
        model = _cstr(data[0x0C:0x1C])
        rev = struct.unpack_from("<H", data, 0x1C)[0]
        ver = struct.unpack_from("<H", data, 0x1E)[0]
        lines.append(f"  容器型号: {model}   容器版本字: 0x{rev:04X} / 0x{ver:04X}")
        if actual == OUTPUT_SHA256:
            lines.append("  这是已经打好 FILMX loader 的 1.54 包（就是我们刷进相机的那一份）。")
            lines.append("  它本身不需要再打补丁；请从松下官网重新下载官方 1.51 作为输入。")
        elif model != OFFICIAL_MODEL:
            lines.append(f"  这是 {model} 的固件，不是 DC-GX9（{OFFICIAL_MODEL}）。本工具只支持 DC-GX9 1.51。")
        elif rev != VERSION_OLD:
            bcd = f"{(rev >> 8) & 0xFF}.{(rev >> 4) & 0xF}{rev & 0xF}"
            lines.append(f"  这个包的版本是 {bcd} (0x{rev:04X})，不是官方 1.51 (0x0151)。")
            lines.append("  本工具只在官方 1.51 上验证过；其它版本请勿使用本工具，也不会被接受。")
        else:
            lines.append("  头部看起来是 1.51，但文件内容与官方下载件不一致（可能下载损坏、改过或来自别的地区）。")
    elif len(data) >= 0x40:
        lines.append("  开头不是 UPD 容器（不是松下的 .bin 固件包）。")
    return "\n".join(lines)


def patch(data: bytes, key: bytes, loader: bytes, label: str) -> tuple[bytes, dict, bytes]:
    actual = sha256(data)
    if actual != OFFICIAL_SHA256:
        raise PatchError(diagnose_bad_input(data, label))
    if len(data) != OFFICIAL_SIZE:
        raise PatchError(f"{label}: 文件大小 {len(data):,} B != 官方 {OFFICIAL_SIZE:,} B")
    img = UpdFile(data, label)
    if img.model != OFFICIAL_MODEL:
        raise PatchError(f"{label}: 型号字段 {img.model!r} != {OFFICIAL_MODEL!r}")
    if img.record_count != 36:
        raise PatchError(f"{label}: 目录记录数 {img.record_count} != 36")
    if (img.build_rev, img.fw_version) != (VERSION_OLD, VERSION_OLD):
        raise PatchError(f"{label}: 头部版本 0x{img.build_rev:04X}/0x{img.fw_version:04X} 不是官方 1.51")
    if img.hash_mode != 3 or img.enc_mode != 3:
        raise PatchError(f"{label}: hash/enc mode 不是 3/3")
    img.verify_container()

    prog_sec = img.by_name("program")
    if prog_sec.type != 3 or prog_sec.size != 9895936:
        raise PatchError(f"{label}: program 段类型/大小不符")
    official_prog_cipher = img.raw_section(prog_sec)
    print("[1/5] 解密 program 段（9,895,936 B，AES-128-CBC 5 轮）...")
    official_prog = decrypt_section(official_prog_cipher, key, prog_sec.iv)
    if sha256(official_prog) != OFFICIAL_PROGRAM_SHA256:
        raise PatchError(
            f"{label}: program 明文 SHA-256 不符（钥匙或文件不对）\n"
            f"  期望 {OFFICIAL_PROGRAM_SHA256}\n"
            f"  实际 {sha256(official_prog)}")
    if sha256(official_prog) != prog_sec.digest.hex():
        raise PatchError("program 段明文与目录记录的 SHA-256 不一致")

    # ---- the four patches, each with a strict precondition
    prog = bytearray(official_prog)
    if prog[STUB_OFF:STUB_OFF + STUB_LEN] != b"\xff" * STUB_LEN:
        raise PatchError("官方 program 的 loader 槽位不是全 FF，拒绝打补丁")
    if prog[STATUS_OFF:STATUS_OFF + STATUS_LEN] != b"\xff" * STATUS_LEN:
        raise PatchError("官方 program 的 loader_status 区不是全 FF，拒绝打补丁")
    if prog[VERSION_OFF - 2:VERSION_OFF + 2] != VERSION_BLOCK_OLD:
        raise PatchError("官方 program 的版本块不是 51 01 51 01，拒绝打补丁")
    if prog[HOOK_OFF:HOOK_OFF + HOOK_LEN] != HOOK_OLD:
        raise PatchError("官方 program 的钩子字节不是 ff f7 5d fc，拒绝打补丁")

    prog[STUB_OFF:STUB_OFF + STUB_LEN] = loader
    prog[STATUS_OFF:STATUS_OFF + STATUS_LEN] = b"\x00" * STATUS_LEN
    prog[VERSION_OFF:VERSION_OFF + 2] = VERSION_BLOCK_NEW[2:4]
    prog[HOOK_OFF:HOOK_OFF + HOOK_LEN] = HOOK_NEW
    prog = bytes(prog)
    if prog[VERSION_OFF - 2:VERSION_OFF + 2] != VERSION_BLOCK_NEW:
        raise PatchError("内部错误：版本块补丁后不是 51 01 54 01")
    if sha256(prog) != OUTPUT_PROGRAM_SHA256:
        raise PatchError(
            "补丁后的 program 明文 SHA-256 与已刷入版本不一致\n"
            f"  期望 {OUTPUT_PROGRAM_SHA256}\n"
            f"  实际 {sha256(prog)}")
    runs = diff_runs(official_prog, prog)
    want_runs = [(STUB_OFF, STUB_OFF + STUB_LEN, STUB_LEN),
                 (STATUS_OFF, STATUS_OFF + STATUS_LEN, STATUS_LEN),
                 (VERSION_OFF, VERSION_OFF + 1, 1),
                 (HOOK_OFF, HOOK_OFF + HOOK_LEN, HOOK_LEN)]
    if runs != want_runs or sum(n for _, _, n in runs) != 189:
        raise PatchError(f"内部错误：program 差异不是预期的 4 处 189 B: {runs}")

    # ---- re-seal the container (copy everything, touch only what must change)
    print("[2/5] 重新加密 program 段并封包（其余 35 段原样保留）...")
    new_cipher = encrypt_section(prog, key, prog_sec.iv)
    if len(new_cipher) != prog_sec.size:
        raise PatchError("内部错误：密文长度变了")
    out = bytearray(data)
    out[prog_sec.file_off:prog_sec.file_off + prog_sec.size] = new_cipher
    rec_base = TOC_OFF + prog_sec.index * REC
    out[rec_base + 0x1C:rec_base + 0x3C] = hashlib.sha256(prog).digest()
    for off in (0x1C, 0x1E, INNER_OFF + 0x1C, INNER_OFF + 0x1E):
        struct.pack_into("<H", out, off, VERSION_NEW)
    out[SIG_OFF:SIG_OFF + SIG_LEN] = b"\x00" * SIG_LEN
    struct.pack_into("<I", out, CRC_OFF, zlib.crc32(bytes(out[BLOCK:])) & 0xFFFFFFFF)
    out = bytes(out)

    # ---- self-check: re-open, decrypt back, compare
    print("[3/5] 重新解析输出并解密回来逐字节自检...")
    img2 = UpdFile(out, "<output>")
    img2.verify_container()
    if (img2.model, img2.record_count) != (OFFICIAL_MODEL, 36):
        raise PatchError("自检失败：输出容器型号/记录数变了")
    if (img2.build_rev, img2.fw_version) != (VERSION_NEW, VERSION_NEW):
        raise PatchError("自检失败：输出头部版本不是 0x0154")
    if img2.signature != b"\x00" * SIG_LEN:
        raise PatchError("自检失败：输出签名槽不是全零")
    prog2_sec = img2.by_name("program")
    prog2 = decrypt_section(img2.raw_section(prog2_sec), key, prog2_sec.iv)
    if prog2 != prog:
        raise PatchError("自检失败：输出 program 解密回来与预期明文不一致")
    if hashlib.sha256(prog2).digest() != prog2_sec.digest:
        raise PatchError("自检失败：输出 program 目录 SHA-256 不一致")
    runs2 = diff_runs(official_prog, prog2)
    if runs2 != want_runs:
        raise PatchError(f"自检失败：与官方相比的差异不是 4 处 {runs2}")
    # every non-program record / ciphertext must be byte-identical to the input
    for s, s2 in zip(img.sections, img2.sections):
        if s.name == "program":
            continue
        if s.name != s2.name or (s.rel, s.size, s.load, s.type, s.digest, s.iv) != \
                (s2.rel, s2.size, s2.load, s2.type, s2.digest, s2.iv):
            raise PatchError(f"自检失败：非 program 段 {s.name} 的目录记录变了")
        if img.raw_section(s) != img2.raw_section(s2):
            raise PatchError(f"自检失败：非 program 段 {s.name} 的密文变了")
    # header / directory regions that may change; everything else must be identical
    allowed_regions = [
        (CRC_OFF, CRC_OFF + 4),
        (rec_base + 0x1C, rec_base + 0x3C),
        (SIG_OFF, SIG_OFF + SIG_LEN),
        (0x1C, 0x20),
        (INNER_OFF + 0x1C, INNER_OFF + 0x20),
        (prog_sec.file_off, prog_sec.file_off + prog_sec.size),
    ]
    allowed_regions.sort()
    cursor = 0
    bad_at = None
    for lo, hi in allowed_regions:
        if data[cursor:lo] != out[cursor:lo]:
            bad_at = next(i for i in range(cursor, lo) if data[i] != out[i])
            break
        cursor = max(cursor, hi)
    if bad_at is None and data[cursor:] != out[cursor:]:
        bad_at = next(i for i in range(cursor, len(data)) if data[i] != out[i])
    if bad_at is not None:
        raise PatchError(f"自检失败：容器里有预期之外的字节被改动 (offset 0x{bad_at:X})")

    print("[4/5] 核对输出身份...")
    digest = sha256(out)
    if digest != OUTPUT_SHA256:
        raise PatchError(
            "自检失败：输出文件 SHA-256 与已刷入的 FILMX loader 包不一致\n"
            f"  期望 {OUTPUT_SHA256}\n"
            f"  实际 {digest}")
    print("[5/5] 全部检查通过。")

    info = {
        "input_sha256": actual,
        "output_sha256": digest,
        "output_size": len(out),
        "program_sha256": sha256(prog),
        "header_version": "0x0154",
        "signed": False,
        "program_diffs": [
            {"program_off": f"0x{STUB_OFF:X}", "runtime": f"0x{PROGRAM_RUNTIME_BASE + STUB_OFF:08X}",
             "len": STUB_LEN, "what": "loader stub"},
            {"program_off": f"0x{STATUS_OFF:X}", "runtime": f"0x{PROGRAM_RUNTIME_BASE + STATUS_OFF:08X}",
             "len": STATUS_LEN, "what": "loader_status = 0x00"},
            {"program_off": f"0x{VERSION_OFF:X}", "runtime": f"0x{PROGRAM_RUNTIME_BASE + VERSION_OFF:08X}",
             "len": 1, "what": "version word 0x51 -> 0x54"},
            {"program_off": f"0x{HOOK_OFF:X}", "runtime": f"0x{PROGRAM_RUNTIME_BASE + HOOK_OFF:08X}",
             "len": HOOK_LEN, "what": "hook bl 0x0407C8EE -> bl 0x03E9F000"},
        ],
        "diff_bytes": 189,
    }
    return out, info, official_prog


# ------------------------------------------------------------- verify blocks
def verify_blocks(args) -> int:
    def read_block(path, name):
        try:
            b = Path(path).read_bytes()
        except OSError as exc:
            raise PatchError(f"读不了 {name} 块文件 {path}: {exc}")
        if len(b) != 1024:
            raise PatchError(f"{name} 块文件 {path} 应为 1024 字节（0x5C 一次 1 KiB 读），实际 {len(b)}")
        return b

    loader, _ = resolve_loader(argparse.Namespace(loader=getattr(args, "loader", None)))
    ok = True
    ver = read_block(args.version_block, "version")
    hook = read_block(args.hook_block, "hook")
    stub = read_block(args.stub_block, "stub")

    print("读回校验（service 模式 1 KiB 块）")
    v = ver[0:4]
    if v == VERSION_BLOCK_NEW:
        print(f"  [OK]   版本块 0x83F60000: {v.hex()}  (= 版本文 0x0154，补丁已写入)")
    elif v == VERSION_BLOCK_OLD:
        print(f"  [FAIL] 版本块 0x83F60000: {v.hex()}  (仍是官方 0x0151 —— loader 固件没有刷进去)")
        ok = False
    else:
        print(f"  [FAIL] 版本块 0x83F60000: {v.hex()}  (既不是 51015401 也不是官方 51015101)")
        ok = False

    h = hook[0x30:0x34]
    if h == HOOK_NEW:
        print(f"  [OK]   钩子块 0x8407D000 +0x30: {h.hex()}  (= bl 0x03E9F000)")
    elif h == HOOK_OLD:
        print(f"  [FAIL] 钩子块 0x8407D000 +0x30: {h.hex()}  (仍是官方 ff f7 5d fc —— loader 不在)")
        ok = False
    else:
        print(f"  [FAIL] 钩子块 0x8407D000 +0x30: {h.hex()}  (不是 21 f6 e6 ff 也不是官方值)")
        ok = False

    s = stub[0:STUB_LEN]
    if s == loader and set(stub[0x98:0x100]) == {0xFF}:
        print(f"  [OK]   stub 块 0x83E9F000: 前 152 字节 = FILMX loader，0x98..0xFF 仍是 104 个 FF")
        print(f"         loader_status 0x100..0x11F = {stub[0x100:0x104].hex()}... (运行期会变，不判对错)")
    elif set(stub[0:STUB_LEN]) == {0xFF}:
        print("  [FAIL] stub 块 0x83E9F000 前 152 字节全是 FF —— 没有 loader")
        ok = False
    else:
        print("  [FAIL] stub 块 0x83E9F000 前 152 字节与 FILMX loader 不一致")
        ok = False

    print("\n结果: " + ("全部通过 —— loader 已在相机里。" if ok else "未通过 —— 见上面 [FAIL] 行。"))
    if not ok:
        print("如果相机还能正常取景/拍照：不要继续折腾，按 docs/INSTALL.md 的“出问题怎么办”处理。")
    return 0 if ok else 2


# ----------------------------------------------------------------------- main
def main(argv=None) -> int:
    # keep redirected logs UTF-8 on Windows; a real console already uses its own encoding
    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(
        description="Build the FILMX loader firmware package from YOUR official GX9 1.51 (offline).",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", nargs="?", help="官方 GX9__V15.bin (Panasonic 1.51, 未修改)")
    ap.add_argument("--out", "-o", help="输出固件路径；卡上请叫 GX9__V15.bin")
    ap.add_argument("--key-file", help="16 字节钥匙的 hex 文件（默认找 secrets/gx9_key.hex 等）")
    ap.add_argument("--loader", help="FILMX loader 文件（默认 out/loader_gx9.bin；没有则用内置 152 B）")
    ap.add_argument("--emit-program", metavar="PATH",
                    help="同时把解密后的官方 program 段写到 PATH（给端口写 policy 的 usb 工具用；勿外传）")
    ap.add_argument("--json", metavar="PATH", help="把结果写成 JSON（含输入/输出 sha256）")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的输出文件")
    ap.add_argument("--verify-blocks", action="store_true",
                    help="不构建；校验刷完后的三块 service 读回 (version/hook/stub)")
    ap.add_argument("--version-block", help="--verify-blocks: 0x83F60000 的 1 KiB 读回文件")
    ap.add_argument("--hook-block", help="--verify-blocks: 0x8407D000 的 1 KiB 读回文件")
    ap.add_argument("--stub-block", help="--verify-blocks: 0x83E9F000 的 1 KiB 读回文件")
    args = ap.parse_args(argv)

    try:
        if args.verify_blocks:
            for name in ("version_block", "hook_block", "stub_block"):
                if not getattr(args, name):
                    raise PatchError(f"--verify-blocks 需要 --{name.replace('_', '-')} 参数")
            return verify_blocks(args)
        if not args.input:
            ap.print_help()
            return 1
        inp = Path(args.input)
        if not inp.is_file():
            raise PatchError(f"找不到输入文件: {inp}")
        if args.out:
            out_path = Path(args.out)
        else:
            out_path = Path.cwd() / "GX9__V15.bin"
            if out_path.resolve() == inp.resolve():
                out_path = Path.cwd() / "GX9__V15_FILMX.bin"
        if out_path.resolve() == inp.resolve():
            raise PatchError("输出路径不能和输入文件相同（不会覆盖你的官方固件）")
        if out_path.exists() and not args.force:
            raise PatchError(f"输出文件已存在: {out_path}（确认要覆盖请加 --force）")
        if args.emit_program:
            ep = Path(args.emit_program)
            if ep.resolve() == inp.resolve() or ep.resolve() == out_path.resolve():
                raise PatchError("--emit-program 路径不能和输入/输出文件相同")
            if ep.exists() and not args.force:
                raise PatchError(f"--emit-program 目标已存在: {ep}（确认要覆盖请加 --force）")

        data = inp.read_bytes()
        print("FILMX firmware installer (offline) — 从官方 GX9 1.51 生成 loader 刷机包")
        print(f"输入   : {inp}")
        print(f"大小   : {len(data):,} B")
        print(f"sha256 : {sha256(data)}")
        key, key_src = resolve_key(args)
        print(f"钥匙   : {key_src}（sha256 指纹 {KEY_FINGERPRINT[:16]}...，匹配）")
        loader, loader_src = resolve_loader(args)
        print(f"loader : 152 B，来源 {loader_src}")

        out, info, official_prog = patch(data, key, loader, str(inp))

        # write output only after every check passed
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_path.with_name(out_path.name + ".tmp")
        tmp.write_bytes(out)
        if tmp.stat().st_size != len(out) or sha256(tmp.read_bytes()) != OUTPUT_SHA256:
            tmp.unlink(missing_ok=True)
            raise PatchError("写盘后校验失败，输出已删除")
        os.replace(tmp, out_path)
        if args.emit_program:
            ep = Path(args.emit_program)
            ep.parent.mkdir(parents=True, exist_ok=True)
            # official program plaintext is Panasonic code; it stays on the user's own disk
            ep.write_bytes(official_prog)
            print(f"program : 已写出 {ep}（{len(official_prog):,} B，仅供本机写 policy 用，勿分发）")
        if args.json:
            import json
            Path(args.json).parent.mkdir(parents=True, exist_ok=True)
            Path(args.json).write_text(
                json.dumps({"tool": "tools/filmx_patch_firmware.py", **info,
                            "key_fingerprint": KEY_FINGERPRINT,
                            "loader": {"sha256_152": LOADER_152_SHA256,
                                       "full_288_sha256": LOADER_FULL_SHA256},
                            "input": str(inp), "output": str(out_path)},
                           ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

        print("")
        print("=" * 72)
        print("完成。输出文件信息：")
        print(f"  路径   : {out_path}")
        print(f"  大小   : {len(out):,} B")
        print(f"  sha256 : {OUTPUT_SHA256}")
        print("  与当初刷进相机的那一份 FILMX loader 包 逐字节一致。")
        print("")
        print("放到 SD 卡前请注意：")
        print("  - 卡根只放这一个固件文件，文件名必须是 GX9__V15.bin，不要有别的 .bin / .upd；")
        print("  - 刷这个包还需要在 service 模式下做那一步 policy 写入（见 docs/INSTALL.md 第 1 步）；")
        print("  - 这个包不是松下官方签名的；不按 docs/INSTALL.md 的流程单独放进相机会被拒绝/不弹更新。")
        return 0
    except PatchError as exc:
        sys.stdout.flush()
        print(f"\n[拒绝/失败] {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        sys.stdout.flush()
        print(f"\n[IO 错误] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
