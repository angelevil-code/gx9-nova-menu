"""upd -- Panasonic Lumix `UPD` firmware container (Venus Engine encMode=3).

Reverse-engineered from GX9__V15.bin / GX80_V13.bin / GX8__V22.bin / GM5__V11.bin
/ GM1__V11.bin.  Cross-checked field by field against the independent
implementation in `iampaulc/open-camera-firmware` (brands/lumix.mjs), which uses
the same offsets (`0x04` block size, `0x0c` model id, `0x2c` hash mode, `0x34`
enc mode, `0x38` payload offset, `0x3c` payload length, `0x2ec` TOC, 92-byte
records, `+0x200` shift).

File layout (all offsets are file offsets):

    0x000  UPD header copy          0x00 "UPD\\0", 0x0c model, 0x38/0x3c sizes
    0x200  'panasonic' marker       inner payload starts here
    0x209  .. 0x220                 zero
    0x220  ECDSA P-256 signature    64 bytes (authenticity, not encryption)
    0x2a0  inner UPD header         same field layout as 0x000
    0x2e8  u32 record count
    0x2ec  directory records        count * 0x5c bytes
    ...    section data             file_off = payload_off (0x200) + payload_rel

Directory record, 0x5c bytes:

    0x00  char[12] name
    0x0c  u32 payload_rel   (file offset = payload_rel + 0x200)
    0x10  u32 size          (plaintext size; the cipher is length preserving)
    0x14  u32 load_addr     (runtime load address seen by the camera)
    0x18  u32 type          (3 = encrypted, 2 = plaintext placeholder)
    0x1c  u8[32] sha256     SHA-256 of the *plaintext* section
    0x3c  u8[16] iv         CBC IV for this section
    0x4c  u8[16] reserved   zero

Invariants proved on every file in `tests/test_upd.py`:

    file_size      == payload_offset + payload_length
    payload_rel[0] == first_section_file_off - payload_offset
    payload_rel[i+1] == payload_rel[i] + size[i]
    payload_rel[-1] + size[-1] + payload_offset == file_size
    sha256(plaintext) == record digest      (checked on every type-2 section,
                                             which is stored in the clear)
"""

from __future__ import annotations

import hashlib
import os
import struct

BLOCK = 0x200
INNER_OFF = 0x2A0
TOC_OFF = 0x2EC
REC = 0x5C


class UpdError(Exception):
    pass


class Section:
    __slots__ = ("index", "name", "payload_rel", "size", "load_addr", "type",
                 "sha256", "iv", "file_off")

    def __init__(self, index, name, payload_rel, size, load_addr, type_, sha256, iv, payload_off):
        self.index = index
        self.name = name
        self.payload_rel = payload_rel
        self.size = size
        self.load_addr = load_addr
        self.type = type_
        self.sha256 = sha256
        self.iv = iv
        self.file_off = payload_off + payload_rel

    @property
    def encrypted(self):
        return self.type == 3

    @property
    def end(self):
        return self.file_off + self.size

    def __repr__(self):
        return (f"<Section {self.name} off={self.file_off:#x} size={self.size:#x} "
                f"load={self.load_addr:#x} type={self.type}>")


class UpdImage:
    """Parsed firmware package.  Use :meth:`open` and :meth:`verify`."""

    def __init__(self, path, data=None):
        self.path = path
        self.data = data if data is not None else open(path, "rb").read()
        self._parse()

    @classmethod
    def open(cls, path):
        return cls(path)

    # ---------------------------------------------------------------- parsing
    def _parse(self):
        d = self.data
        if len(d) < INNER_OFF or d[:4] != b"UPD\0":
            raise UpdError(f"{self.path}: not a UPD container")
        if d[BLOCK:BLOCK + 9] != b"panasonic":
            raise UpdError(f"{self.path}: 'panasonic' marker missing at 0x200")
        self.header_size = struct.unpack_from("<I", d, 0x04)[0]
        self.format_ver = struct.unpack_from("<I", d, 0x08)[0]
        self.model = d[0x0C:0x1C].split(b"\0")[0].decode("ascii", "replace")
        self.build_rev = struct.unpack_from("<H", d, 0x1C)[0]
        self.fw_version_bcd = struct.unpack_from("<H", d, 0x1E)[0]
        self.hash_mode = struct.unpack_from("<I", d, 0x2C)[0]
        self.enc_mode = struct.unpack_from("<I", d, 0x34)[0]
        self.payload_off = struct.unpack_from("<I", d, 0x38)[0]
        self.payload_len = struct.unpack_from("<I", d, 0x3C)[0]
        self.signature = d[0x220:0x260]
        self.record_count = struct.unpack_from("<I", d, INNER_OFF + 0x48)[0]
        if not 0 < self.record_count <= 64:
            raise UpdError(f"{self.path}: implausible record count {self.record_count}")
        self.sections = []
        for i in range(self.record_count):
            base = TOC_OFF + i * REC
            raw = d[base:base + REC]
            if len(raw) < REC:
                raise UpdError(f"{self.path}: truncated directory at record {i}")
            name = raw[0:12].split(b"\0")[0].decode("ascii", "replace")
            rel, size, load, type_ = struct.unpack_from("<4I", raw, 12)
            self.sections.append(Section(i, name, rel, size, load, type_,
                                         raw[28:60], raw[60:76], self.payload_off))
        self.toc_end = TOC_OFF + self.record_count * REC

    # ------------------------------------------------------------- accessors
    @property
    def fw_version(self):
        v = self.fw_version_bcd
        return f"{(v >> 8) & 0xFF}.{(v >> 4) & 0xF}{(v & 0xF) if (v & 0xF) else 0}"

    def by_name(self, name):
        for s in self.sections:
            if s.name == name:
                return s
        raise KeyError(name)

    def raw_bytes(self, section):
        blk = self.data[section.file_off:section.end]
        if len(blk) != section.size:
            raise UpdError(f"{section.name}: short read ({len(blk)} != {section.size})")
        return blk

    # ----------------------------------------------------------- verification
    def verify(self):
        """Return (ok, checks) where checks is a list of (id, ok, detail)."""
        checks = []

        def chk(cid, cond, detail):
            checks.append((cid, bool(cond), detail))

        chk("magic", self.data[:4] == b"UPD\0", "UPD\\0 at 0x000")
        chk("inner-magic", self.data[INNER_OFF:INNER_OFF + 4] == b"UPD\0", "inner UPD\\0 at 0x2a0")
        chk("payload-end", self.payload_off + self.payload_len == len(self.data),
            f"payload 0x{self.payload_off:x}+0x{self.payload_len:x} == file 0x{len(self.data):x}")
        import zlib
        crc_field = struct.unpack_from("<I", self.data, 0x40)[0]
        crc_calc = zlib.crc32(self.data[self.payload_off:]) & 0xFFFFFFFF
        chk("crc32-payload", crc_field == crc_calc,
            f"header 0x40 = 0x{crc_field:08x} == crc32(file[0x{self.payload_off:x}:])")
        chk("toc-fits", self.toc_end <= self.sections[0].file_off,
            f"toc ends 0x{self.toc_end:x} <= first data 0x{self.sections[0].file_off:x}")

        prev_end = None
        contiguous = True
        for s in self.sections:
            if s.type not in (2, 3):
                chk(f"type[{s.name}]", False, f"unexpected type {s.type}")
            if prev_end is not None and s.payload_rel != prev_end:
                contiguous = False
            prev_end = s.payload_rel + s.size
            if s.file_off + s.size > len(self.data):
                chk(f"bounds[{s.name}]", False, f"0x{s.end:x} past EOF")
        chk("contiguous", contiguous, "payload_rel[i+1] == payload_rel[i] + size[i] for all i")
        chk("first-offset", self.sections[0].payload_rel == self.sections[0].file_off - self.payload_off,
            "payload_rel[0] + payload_offset == first section file offset")
        chk("last-end", prev_end + self.payload_off == len(self.data),
            f"last payload end 0x{prev_end:x} + 0x{self.payload_off:x} == file size")

        # The plaintext sections give a free, absolute oracle for the directory
        # digests and for the file offsets.  Any mismatch means the model is wrong.
        for s in self.sections:
            if s.type == 2:
                h = hashlib.sha256(self.raw_bytes(s)).digest()
                chk(f"sha256[{s.name}]", h == s.sha256,
                    "plaintext section digests to the stored directory SHA-256")

        ok = all(c[1] for c in checks)
        return ok, checks

    # -------------------------------------------------------------- decrypt
    def decrypt_section(self, section, key, fast=True):
        if section.type != 3:
            return self.raw_bytes(section)
        if len(key) != 16:
            raise UpdError("key must be 16 bytes")
        try:
            from . import aes5 as _aes5  # package import
        except ImportError:              # script import (python kit/gx9info.py)
            import aes5 as _aes5
        blob = self.raw_bytes(section)
        ct = _aes5.cbc_decrypt_fast(blob, key, section.iv, 5) if fast else _aes5.cbc_decrypt(blob, key, section.iv, 5)
        got = hashlib.sha256(ct).digest()
        if got != section.sha256:
            raise UpdError(
                f"{section.name}: plaintext SHA-256 mismatch after decryption "
                f"({got.hex()[:16]} != {section.sha256.hex()[:16]}) -- wrong key?")
        return ct

    def decrypt_all(self, key, fast=True, progress=None):
        out = {}
        for s in self.sections:
            if s.size == 0:
                out[s.name] = b""
                continue
            if progress:
                progress(s)
            out[s.name] = self.decrypt_section(s, key, fast=fast) if s.encrypted else self.raw_bytes(s)
        return out


def summary(img):
    enc = sum(1 for s in img.sections if s.type == 3)
    plain = sum(1 for s in img.sections if s.type == 2)
    return {
        "file": os.path.basename(img.path),
        "size": len(img.data),
        "sha256": hashlib.sha256(img.data).hexdigest(),
        "model": img.model,
        "fw": img.fw_version,
        "hash_mode": img.hash_mode,
        "enc_mode": img.enc_mode,
        "sections": len(img.sections),
        "encrypted": enc,
        "plaintext": plain,
        "bytes": {s.name: s.size for s in img.sections},
    }
