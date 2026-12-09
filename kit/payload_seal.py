#!/usr/bin/env python3
"""payload_seal -- self-describing trailer + pre-load verification + failure fuse for GX9 payloads.

WHY THIS EXISTS
    The GX9 SD-boot stub (`port/gx9/loader_gx9.S`, the byte-for-byte GX80 v6 sequence) checks
    exactly two things before it hands control to the card image:

        bytes_read >= 12                     (loader_gx9.S: cmp r5,#0xC)
        word[0] == "GXLD"                    (loader_gx9.S: ldr r0,[r6]; cmp)

    Everything else in `GX9LDR.BIN` is executed unverified: a bit flip in the code, a truncated
    copy, a payload built for another firmware/ABI -- all of it runs.  The stub cannot be changed
    cheaply (it is flashed into a 0x1F000 slot), but the *payload* runs first and can refuse
    itself: the payload entry is reached by `blx`, so a plain `return` lands on the stub's
    `.Ldone`, which restores the caller's registers and tail-branches to the original firmware
    callee 0x0407C8EE.  "Detect a problem and return" is therefore the stock firmware path with
    zero flash writes.

    This file is the packaging half; `port/gx9/common/payload_verify.c` is the in-payload half.
    Both implement the same 40-byte trailer and the same verdict codes.

BORROWED
    Modelled on LumiMod/Luminol (MIT): a tiny stage-1 that defers the card payload, an explicit
    on-card allow list, a consecutive-failure fuse into safe_mode, and "back up EEPROM / gate the
    safe updater on the first flash".  We adopt the *structure* (self-describing payload, verify
    before load, N-strikes fuse, human-readable escape hatch) and none of its code.  The fuse is
    deliberately a card file that only a PC-side tool writes (see FUSE below): the payload never
    writes the card, so a bad payload cannot make the counter worse.

TRAILER FORMAT (appended AFTER the image; the GXLD `size` word at +4 keeps counting only the image,
so the flashed stub -- which knows nothing about trailers -- sees an unchanged file prefix)

    off  size  field
    0x00   4   magic        "GX9S"
    0x04   2   fmt          u16 = 1                    trailer format version
    0x06   2   abi          u16 = payload ABI          (1 = r0=loader_status*, entry at +8, Thumb)
    0x08   4   fw_ver       u32 = firmware version word this payload was built against
                                                        (GX9 V1.5 = 0x0151, reports/loader-hook.md)
    0x0C   4   payload_len  u32 = the GXLD size word at +4 (the image length, trailer NOT included)
    0x10   4   crc32        u32 = CRC-32/IEEE over payload[0 .. payload_len)   (zlib.crc32)
    0x14   4   flags        u32 = bit0 exact-firmware requirement, bit1 read-only mode
    0x18   4   reserved     u32 = 0
    0x1C   4   reserved     u32 = 0
    0x20   8   pad          zero fill to the 40-byte trailer

    NOTE ON 40 vs 32: the brief says "append a 40-byte trailer" but its field table ends at 0x20
    (32 B).  Both readings are satisfied here: every field sits at the offset in the table and the
    trailer is 40 bytes, the last 8 being zero pad.  `verify` fails closed if the pad is non-zero
    (PV_ERR_RESERVED).  If 32 bytes turns out to be the real intent, change TRAILER_SIZE to 32 and
    drop the pad check in both this file and payload_verify.c -- the field offsets do not move.

CRC-32
    Standard reflected IEEE polynomial 0xEDB88320, init 0xFFFFFFFF, final xor 0xFFFFFFFF; identical
    to `zlib.crc32` and to the nibble-table loop in payload_verify.c.  Known-answer vector used by
    both test suites: crc32(b"123456789") == 0xCBF43926.

COMMANDS
    seal   <in.bin> <out.bin> --fw-ver 0x0151 --abi 1 [--flags N] [--fix-size]
    verify <bin> [--expect-fw 0x0151] [--expect-abi 1] [--json]
    strip  <in.bin> <out.bin>                 (drop a trailer so a payload can be re-sealed)
    fuse   --card <dir> [--limit 2] [--bump] [--reset] [--clear] [--dry-run]

EXIT CODES
    verify : 0 = PASS, 1 = FAIL (including "no trailer" -- old-format payloads are a finding, not
             a shrug), 2 = usage error (argparse).
    seal   : 0 = wrote the file, 1 = refused (bad magic / size word / too big / already sealed).
    fuse   : 0 = payload may be loaded, 3 = REFUSE (2+ consecutive failures, or an unreadable
             counter -- fail closed), 1 = card/IO/usage problem.

FUSE (why the camera does not write the counter)
    A payload that fails to install is exactly the payload you do not want writing to the card --
    one more failure mode (a half-written FAT entry) on top of the one you are already in.  So the
    counter `NOVABAD.CNT` (ASCII decimal + "\n") is bumped by the PC-side installer or by hand at
    the bench, and the camera only ever *reads* the two files it already reads (NOVAHOLD.CFG /
    GX9LDR.BIN).  Consequence, stated plainly: this is an operator discipline, not an enforced
    interlock -- the card-side `HOOK=0` edit below is the part the camera actually honours.

    at 2 consecutive failures:  python kit/payload_seal.py fuse --card <card>
      -> prints "FUSE BLOWN ... refuse to load" and exits 3
    clear it:                   python kit/payload_seal.py fuse --card <card> --reset
    or manually:                delete NOVABAD.CNT
    and for the next flight:    set HOOK=0 in NOVAHOLD.CFG (or delete GX9LDR.BIN)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
import zlib
from dataclasses import dataclass, asdict

# --- protocol constants (must match port/gx9/common/payload_verify.h) -------------------------
GXLD_MAGIC = b"GXLD"
SEAL_MAGIC = b"GX9S"
TRAILER_SIZE = 40           # 0x00..0x1F fields + 8 zero pad; see the note in the docstring
TRAILER_FIELDS_SIZE = 0x20  # what the field table actually describes
FMT = 1

FLAG_FW_EXACT = 1 << 0      # trailer.fw_ver must equal the running firmware version word
FLAG_READONLY = 1 << 1      # payload declares it performs no flash writes
FLAG_KNOWN = FLAG_FW_EXACT | FLAG_READONLY

LOADER_MAX = 0x100000       # loader_gx9.S PAYLOAD_MAX: fs_read() is capped at 1 MiB
MAX_PAYLOAD = LOADER_MAX - TRAILER_SIZE   # 0xFFFFD8; anything larger loses the trailer to the cap
MIN_PAYLOAD = 12            # loader_gx9.S: cmp r5,#0xC
DEFAULT_FW_VER = 0x0151     # GX9 V1.5 version word (reports/loader-hook.md: 0x0151 @ 0x3F60002)
DEFAULT_ABI = 1

# verdict codes -- the negative values are the in-payload return values of payload_verify()
PV_OK = 0
PV_NO_TRAILER = 1
PV_ERR_ARG = -1
PV_ERR_MAGIC = -2
PV_ERR_LENGTH = -3
PV_ERR_CRC = -4
PV_ERR_FORMAT = -5
PV_ERR_ABI = -6
PV_ERR_FW_VER = -7
PV_ERR_FLAGS = -8
PV_ERR_TOO_BIG = -9
PV_ERR_RESERVED = -10

PV_TEXT = {
    PV_OK: "PASS",
    PV_NO_TRAILER: "no trailer (old format)",
    PV_ERR_ARG: "bad argument / image shorter than 12 bytes",
    PV_ERR_MAGIC: "not a GXLD image",
    PV_ERR_LENGTH: "length mismatch (header size word / trailer payload_len / file length)",
    PV_ERR_CRC: "CRC-32 mismatch (image corrupted or truncated mid-payload)",
    PV_ERR_FORMAT: "unsupported trailer format version",
    PV_ERR_ABI: "payload ABI mismatch",
    PV_ERR_FW_VER: "firmware version mismatch (trailer demands an exact match)",
    PV_ERR_FLAGS: "unknown flag bits set (fail closed)",
    PV_ERR_TOO_BIG: "image larger than the loader's 1 MiB read window",
    PV_ERR_RESERVED: "reserved / pad field is not zero",
}

FUSE_NAME = "NOVABAD.CNT"
FUSE_LIMIT = 2
FUSE_EXIT_BLOWN = 3


# ============================ trailer ========================================================
@dataclass
class Trailer:
    fmt: int = FMT
    abi: int = DEFAULT_ABI
    fw_ver: int = DEFAULT_FW_VER
    payload_len: int = 0
    crc: int = 0
    flags: int = 0
    reserved0: int = 0
    reserved1: int = 0
    pad: bytes = b"\0" * 8

    def pack(self) -> bytes:
        body = struct.pack("<4sHHIIIIII", SEAL_MAGIC, self.fmt, self.abi, self.fw_ver,
                           self.payload_len, self.crc, self.flags, self.reserved0, self.reserved1)
        pad = self.pad
        if len(pad) != 8:
            pad = (pad + b"\0" * 8)[:8]
        out = body + pad
        assert len(out) == TRAILER_SIZE, len(out)
        return out

    @classmethod
    def unpack(cls, blob: bytes) -> "Trailer":
        if len(blob) != TRAILER_SIZE:
            raise ValueError("trailer must be %d bytes, got %d" % (TRAILER_SIZE, len(blob)))
        magic, fmt, abi, fw, plen, crc, flags, r0, r1 = struct.unpack_from("<4sHHIIIIII", blob, 0)
        if magic != SEAL_MAGIC:
            raise ValueError("bad trailer magic %r" % (magic,))
        return cls(fmt=fmt, abi=abi, fw_ver=fw, payload_len=plen, crc=crc, flags=flags,
                   reserved0=r0, reserved1=r1, pad=blob[TRAILER_FIELDS_SIZE:])


@dataclass
class Report:
    """Everything verify_bytes() learned, whether it passed or not."""
    rc: int
    file_len: int
    header_magic: bytes = b""
    header_size: int = 0
    trailer: Trailer | None = None
    crc_calc: int | None = None
    expect_fw: int = DEFAULT_FW_VER
    expect_abi: int = DEFAULT_ABI
    note: str = ""

    @property
    def ok(self) -> bool:
        return self.rc == PV_OK

    def as_dict(self) -> dict:
        d = {
            "rc": self.rc,
            "verdict": "PASS" if self.ok else "FAIL",
            "reason": PV_TEXT.get(self.rc, "unknown %d" % self.rc),
            "file_len": self.file_len,
            "header_magic": self.header_magic.decode("latin-1"),
            "header_size": self.header_size,
            "trailer": asdict(self.trailer) if self.trailer else None,
            "crc_calc": self.crc_calc,
            "expect_fw": self.expect_fw,
            "expect_abi": self.expect_abi,
            "note": self.note,
        }
        if d["trailer"]:
            d["trailer"]["pad"] = d["trailer"]["pad"].hex()
            d["trailer"]["flags_fw_exact"] = bool(self.trailer.flags & FLAG_FW_EXACT)
            d["trailer"]["flags_readonly"] = bool(self.trailer.flags & FLAG_READONLY)
            d["trailer"]["flags_unknown"] = self.trailer.flags & ~FLAG_KNOWN
        return d


def locate_trailer(blob: bytes) -> tuple[int, Trailer] | None:
    """Return (offset, Trailer) when a trailer sits where the GXLD size word says it must.

    This is the only accepted location: `header_size + 40 == len(blob)` and "GX9S" at
    `header_size`.  Anything else is not a trailer we will act on (see verify_bytes)."""
    if len(blob) < MIN_PAYLOAD + TRAILER_SIZE:
        return None
    hdr = struct.unpack_from("<I", blob, 4)[0]
    if hdr < MIN_PAYLOAD or hdr + TRAILER_SIZE != len(blob):
        return None
    if blob[hdr:hdr + 4] != SEAL_MAGIC:
        return None
    try:
        return hdr, Trailer.unpack(blob[hdr:hdr + TRAILER_SIZE])
    except ValueError:
        return None


def trailer_at_end(blob: bytes) -> Trailer | None:
    """Convenience for tests/UI: the trailer object, or None."""
    hit = locate_trailer(blob)
    return hit[1] if hit else None


def seal_bytes(image: bytes, fw_ver: int = DEFAULT_FW_VER, abi: int = DEFAULT_ABI,
               flags: int = 0, fmt: int = FMT, fix_size: bool = False) -> tuple[bytes, Trailer]:
    """Append a trailer to `image`.  Raises ValueError with an operator-readable message."""
    if len(image) < MIN_PAYLOAD:
        raise ValueError("image is %d B; the loader rejects anything < %d B (cmp r5,#0xC)"
                         % (len(image), MIN_PAYLOAD))
    if image[:4] != GXLD_MAGIC:
        raise ValueError("image does not start with GXLD (got %r); refusing to seal" % (image[:4],))
    if locate_trailer(image) is not None:
        raise ValueError("input already ends with a GX9S trailer; run `strip` first")
    header_size = struct.unpack_from("<I", image, 4)[0]
    if fix_size:
        if header_size != len(image):
            image = image[:4] + struct.pack("<I", len(image)) + image[8:]
            header_size = len(image)
    elif header_size != len(image):
        raise ValueError(
            "GXLD size word at +4 is %d but the file is %d B.  A payload must declare its own "
            "length (the navv* linker script pads to it).  Re-link it, or pass --fix-size to "
            "write %d into +4 (entry at +8 is untouched)."
            % (header_size, len(image), len(image)))
    if len(image) + TRAILER_SIZE > LOADER_MAX:
        raise ValueError("image %d B + trailer %d B > loader cap %d B (0x%X): the trailer would "
                         "never be read" % (len(image), TRAILER_SIZE, LOADER_MAX, LOADER_MAX))
    if flags & ~FLAG_KNOWN:
        raise ValueError("flags 0x%X has bits outside the defined set 0x%X; the in-payload "
                         "verifier fails closed on unknown bits" % (flags, FLAG_KNOWN))
    t = Trailer(fmt=fmt, abi=abi, fw_ver=fw_ver, payload_len=len(image),
                crc=zlib.crc32(image) & 0xFFFFFFFF, flags=flags)
    return image + t.pack(), t


def verify_bytes(blob: bytes, expect_fw: int = DEFAULT_FW_VER,
                 expect_abi: int = DEFAULT_ABI) -> Report:
    """The Python twin of payload_verify().  Same checks, same order, same return codes.

    Where the trailer is looked for matters.  The obvious "last 40 bytes" rule has a hole: cut a
    sealed file short and the trailer is gone, so the file reads as an unsealed one -- a truncation
    would be downgraded from FAIL to "no trailer, policy decides".  The GXLD size word at +4 is the
    defence: it says how long the image is, and it survives truncation whenever the head does.  So
    a sealed payload's trailer must sit at exactly `header_size`, and the file must be exactly
    `header_size + 40` bytes.  Consequences, all intended:

        header_size == file_len            -> old-format image, no trailer        rc = 1
        header_size  < file_len < +40      -> trailer truncated, or junk appended rc = -3
        header_size > file_len             -> image truncated                     rc = -3
        header_size  < 12                  -> pre-size-field image, no trailer    rc = 1
    """
    r = Report(rc=PV_OK, file_len=len(blob), expect_fw=expect_fw, expect_abi=expect_abi)
    if len(blob) < MIN_PAYLOAD:
        r.rc = PV_ERR_ARG
        r.note = "file is %d B, loader minimum is %d B" % (len(blob), MIN_PAYLOAD)
        return r
    r.header_magic = blob[:4]
    r.header_size = struct.unpack_from("<I", blob, 4)[0]
    if r.header_magic != GXLD_MAGIC:
        r.rc = PV_ERR_MAGIC
        return r
    if len(blob) > LOADER_MAX:
        r.rc = PV_ERR_TOO_BIG
        r.note = ("file is %d B but the loader's fs_read() stops at %d B; the trailer would never "
                  "be read" % (len(blob), LOADER_MAX))
        return r

    hdr = r.header_size
    if hdr < MIN_PAYLOAD:
        r.rc = PV_NO_TRAILER
        r.note = ("GXLD size word is %d (< %d): a pre-size-field payload.  It will run unverified; "
                  "`seal --fix-size` writes the real length before sealing." % (hdr, MIN_PAYLOAD))
        return r
    if hdr > len(blob):
        r.rc = PV_ERR_LENGTH
        r.note = ("image truncated: the GXLD size word says %d B, only %d B were read"
                  % (hdr, len(blob)))
        return r
    if hdr == len(blob):
        r.rc = PV_NO_TRAILER
        r.note = ("%d B image with no trailer (exact size, old format).  It will run unverified.  "
                  "A payload that requires sealing must treat this as a failure: the stub cannot "
                  "tell an unsealed payload from a sealed one whose trailer was destroyed."
                  % hdr)
        return r
    if hdr + TRAILER_SIZE != len(blob):
        r.rc = PV_ERR_LENGTH
        if len(blob) < hdr + TRAILER_SIZE:
            r.note = ("%d B file but header size %d + trailer %d need %d: the trailer is %d B "
                      "short" % (len(blob), hdr, TRAILER_SIZE, hdr + TRAILER_SIZE,
                                 hdr + TRAILER_SIZE - len(blob)))
        else:
            r.note = ("%d B file but header size %d + trailer %d = %d: there are %d B after the "
                      "trailer" % (len(blob), hdr, TRAILER_SIZE, hdr + TRAILER_SIZE,
                                   len(blob) - hdr - TRAILER_SIZE))
        return r
    if blob[hdr:hdr + 4] != SEAL_MAGIC:
        r.rc = PV_NO_TRAILER
        r.note = ("%d B after the image do not start with GX9S: old-format payload with trailing "
                  "bytes, or a corrupted trailer magic (indistinguishable without a signature)"
                  % TRAILER_SIZE)
        return r
    t = Trailer.unpack(blob[hdr:hdr + TRAILER_SIZE])
    r.trailer = t
    r.crc_calc = zlib.crc32(blob[:hdr]) & 0xFFFFFFFF

    # The order below is the contract; payload_verify() checks the same way so a PC verdict and a
    # camera verdict can be compared field by field.  A trailer that declares a different payload
    # length is structurally broken, so that check sits with the location checks, not with policy.
    # Cheap structural checks before the only O(n) step (the CRC).
    if t.payload_len != hdr:
        r.rc = PV_ERR_LENGTH
        r.note = "trailer payload_len %d != GXLD size word %d" % (t.payload_len, hdr)
        return r
    if t.fmt != FMT:
        r.rc = PV_ERR_FORMAT
        return r
    if t.reserved0 or t.reserved1 or any(t.pad):
        r.rc = PV_ERR_RESERVED
        return r
    if t.abi != expect_abi:
        r.rc = PV_ERR_ABI
        r.note = "trailer abi %d != expected %d" % (t.abi, expect_abi)
        return r
    if t.flags & ~FLAG_KNOWN:
        r.rc = PV_ERR_FLAGS
        r.note = "flag bits 0x%X are undefined" % (t.flags & ~FLAG_KNOWN)
        return r
    if (t.flags & FLAG_FW_EXACT) and t.fw_ver != expect_fw:
        r.rc = PV_ERR_FW_VER
        r.note = "trailer demands fw_ver 0x%04X (bit0 set), running/expected is 0x%04X" % (
            t.fw_ver, expect_fw)
        return r
    if r.crc_calc != t.crc:
        r.rc = PV_ERR_CRC
        r.note = "trailer crc 0x%08X, computed 0x%08X over %d B" % (t.crc, r.crc_calc, hdr)
        return r
    return r


# ============================ CLI plumbing ==================================================
def _hex(s: str) -> int:
    return int(s, 0)


def _read(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def _write(path: str, blob: bytes) -> None:
    with open(path, "wb") as f:
        f.write(blob)


def _fail(msg: str, code: int = 1) -> int:
    print("payload_seal: FAIL: %s" % msg, file=sys.stderr)
    return code


def cmd_seal(a) -> int:
    try:
        image = _read(a.input)
    except OSError as e:
        return _fail("cannot read %s: %s" % (a.input, e))
    try:
        sealed, t = seal_bytes(image, fw_ver=a.fw_ver, abi=a.abi, flags=a.flags,
                               fmt=a.fmt, fix_size=a.fix_size)
    except ValueError as e:
        return _fail(str(e))
    try:
        _write(a.output, sealed)
    except OSError as e:
        return _fail("cannot write %s: %s" % (a.output, e))
    print("sealed %s -> %s" % (a.input, a.output))
    print("  image     : %d B   (GXLD size word; the trailer is not counted)" % t.payload_len)
    meaning = []
    if t.flags & FLAG_FW_EXACT:
        meaning.append("fw-exact")
    if t.flags & FLAG_READONLY:
        meaning.append("read-only")
    print("  trailer   : %d B   fmt=%d abi=%d fw_ver=0x%04X flags=0x%X%s"
          % (TRAILER_SIZE, t.fmt, t.abi, t.fw_ver, t.flags,
             (" (%s)" % ",".join(meaning)) if meaning else ""))
    print("  crc32     : 0x%08X" % t.crc)
    print("  file      : %d B   (loader cap %d B, %d B headroom)"
          % (len(sealed), LOADER_MAX, LOADER_MAX - len(sealed)))
    return 0


def cmd_verify(a) -> int:
    try:
        blob = _read(a.bin)
    except OSError as e:
        return _fail("cannot read %s: %s" % (a.bin, e))
    r = verify_bytes(blob, expect_fw=a.expect_fw, expect_abi=a.expect_abi)
    if a.json:
        print(json.dumps(r.as_dict(), indent=2, sort_keys=True))
    else:
        print("payload: %s  (%d B)" % (a.bin, r.file_len))
        print("  header magic   : %s%s" % (r.header_magic.decode("latin-1"),
                                           "" if r.header_magic == GXLD_MAGIC else "  <-- not GXLD"))
        print("  header size +4 : %d" % r.header_size)
        t = r.trailer
        if t is None:
            print("  trailer        : NONE")
            print("  reason         : %s" % PV_TEXT.get(r.rc, r.rc))
        else:
            print("  trailer magic  : %s" % SEAL_MAGIC.decode())
            print("  fmt            : %d%s" % (t.fmt, "" if t.fmt == FMT else "  <-- unsupported"))
            print("  abi            : %d%s" % (t.abi, "" if t.abi == r.expect_abi else
                                               "  <-- expected %d" % r.expect_abi))
            print("  fw_ver         : 0x%04X%s" % (t.fw_ver,
                                                   "" if t.fw_ver == r.expect_fw else
                                                   "  (expected 0x%04X; only enforced if bit0)" %
                                                   r.expect_fw))
            print("  payload_len    : %d%s" % (t.payload_len, "" if t.payload_len == r.header_size
                                               else "  <-- header size word %d" % r.header_size))
            print("  crc32          : 0x%08X%s" % (t.crc, "" if r.crc_calc is None else
                                                   "   computed 0x%08X  %s" %
                                                   (r.crc_calc, "MATCH" if r.crc_calc == t.crc
                                                    else "MISMATCH")))
            print("  flags          : 0x%08X   fw_exact=%d read-only=%d"
                  % (t.flags, 1 if t.flags & FLAG_FW_EXACT else 0,
                     1 if t.flags & FLAG_READONLY else 0))
            print("  reserved       : 0x%08X 0x%08X  pad=%s"
                  % (t.reserved0, t.reserved1, t.pad.hex()))
        if r.note:
            print("  note           : %s" % r.note)
        print("verdict: %s  rc=%d (%s)" % ("PASS" if r.ok else "FAIL", r.rc,
                                           PV_TEXT.get(r.rc, "?")))
    return 0 if r.ok else 1


def cmd_strip(a) -> int:
    try:
        blob = _read(a.input)
    except OSError as e:
        return _fail("cannot read %s: %s" % (a.input, e))
    hit = locate_trailer(blob)
    if hit is None:
        _write(a.output, blob)
        print("no trailer in %s; copied %d B unchanged to %s" % (a.input, len(blob), a.output))
        return 0
    off, t = hit
    try:
        _write(a.output, blob[:off])
    except OSError as e:
        return _fail("cannot write %s: %s" % (a.output, e))
    print("stripped %d B trailer: %s -> %s (%d B)"
          % (TRAILER_SIZE, a.input, a.output, off))
    return 0


# ============================ fuse ==========================================================
FUSE_RE = re.compile(r"\A[0-9]{1,9}\Z")


def _find_counter(card: str) -> str:
    """FAT is case-insensitive: accept NOVABAD.CNT in any case, prefer the exact spelling."""
    exact = os.path.join(card, FUSE_NAME)
    if os.path.exists(exact):
        return exact
    try:
        for name in os.listdir(card):
            if name.upper() == FUSE_NAME:
                return os.path.join(card, name)
    except OSError:
        pass
    return exact


def _read_counter(path: str) -> tuple[int | None, str]:
    """Return (count, reason).  count is None when the file is malformed or unreadable."""
    if not os.path.exists(path):
        return 0, "no counter file (fresh card)"
    try:
        raw = _read(path)
    except OSError as e:
        return None, "cannot read %s: %s" % (path, e)
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        return None, "counter is not ASCII (%r)" % (raw[:16],)
    text = text.strip()
    if not FUSE_RE.match(text):
        return None, "counter is not a plain decimal number (%r)" % (raw[:16],)
    return int(text), ""


def _write_counter(path: str, n: int) -> None:
    """Atomic-ish: write NOVABAD.TMP (8.3-safe) then replace, so a pulled card never sees a
    half-written counter."""
    tmp = os.path.join(os.path.dirname(path) or ".", "NOVABAD.TMP")
    with open(tmp, "w", encoding="ascii", newline="\n") as f:
        f.write("%d\n" % n)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _fuse_help(card: str) -> None:
    print("  clear the counter : python kit/payload_seal.py fuse --card %s --reset" % card)
    print("  or delete         : %s" % os.path.join(card, FUSE_NAME))
    print("  next flight       : set HOOK=0 in %s, or delete %s"
          % (os.path.join(card, "NOVAHOLD.CFG"), os.path.join(card, "GX9LDR.BIN")))
    print("  why manual        : the payload never writes the card; the counter is bumped by the")
    print("                      PC-side installer or by hand at the bench (design note, top of file)")


def cmd_fuse(a) -> int:
    card = os.path.abspath(a.card)
    if not os.path.isdir(card):
        return _fail("--card %s is not a directory" % card)
    path = _find_counter(card)
    count, why = _read_counter(path)

    if a.clear:
        if os.path.exists(path):
            if a.dry_run:
                print("[dry-run] would delete %s" % path)
            else:
                try:
                    os.remove(path)
                except OSError as e:
                    return _fail("cannot delete %s: %s" % (path, e))
                print("deleted %s" % path)
        else:
            print("no counter file to delete (%s)" % path)
        return 0
    if a.reset:
        if a.dry_run:
            print("[dry-run] would write 0 to %s" % path)
        else:
            try:
                _write_counter(path, 0)
            except OSError as e:
                return _fail("cannot write %s: %s (card write-protected?)" % (path, e))
            print("reset %s -> 0" % path)
        return 0
    if a.bump:
        if count is None:
            print("REFUSE: %s" % why)
            print("FUSE BLOWN: counter unreadable -> fail closed (exit %d)" % FUSE_EXIT_BLOWN)
            _fuse_help(card)
            return FUSE_EXIT_BLOWN
        new = count + 1
        if a.dry_run:
            print("[dry-run] would write %d (was %d) to %s" % (new, count, path))
        else:
            try:
                _write_counter(path, new)
            except OSError as e:
                return _fail("cannot write %s: %s (card write-protected?)" % (path, e))
            print("recorded failure #%d in %s (was %d)" % (new, path, count))
        count = new

    if count is None:
        print("counter : UNREADABLE (%s)" % why)
        print("FUSE BLOWN: cannot prove this card is safe -> refuse to load (exit %d)"
              % FUSE_EXIT_BLOWN)
        _fuse_help(card)
        return FUSE_EXIT_BLOWN

    print("counter : %d (%s)" % (count, path))
    print("limit   : %d consecutive failures" % a.limit)
    if count >= a.limit:
        print("FUSE BLOWN: %d failure(s) >= limit %d -> REFUSE TO LOAD the payload (exit %d)"
              % (count, a.limit, FUSE_EXIT_BLOWN))
        _fuse_help(card)
        return FUSE_EXIT_BLOWN
    print("verdict : may load (%d attempt(s) left before the fuse blows)"
          % (a.limit - count))
    return 0


# ============================ main ==========================================================
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="payload_seal.py", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("seal", help="append a GX9S trailer")
    s.add_argument("input")
    s.add_argument("output")
    s.add_argument("--fw-ver", type=_hex, default=DEFAULT_FW_VER,
                   help="firmware version word, e.g. 0x0151 (default 0x0151 = GX9 V1.5)")
    s.add_argument("--abi", type=_hex, default=DEFAULT_ABI, help="payload ABI (default 1)")
    s.add_argument("--flags", type=_hex, default=0,
                   help="bit0 exact fw match, bit1 read-only (default 0)")
    s.add_argument("--fmt", type=_hex, default=FMT, help="trailer format version (default 1)")
    s.add_argument("--fix-size", action="store_true",
                   help="rewrite an incorrect GXLD size word at +4 to the real file length")
    s.set_defaults(func=cmd_seal)

    v = sub.add_parser("verify", help="check a payload against its trailer")
    v.add_argument("bin")
    v.add_argument("--expect-fw", type=_hex, default=DEFAULT_FW_VER,
                   help="running firmware word, checked when flags bit0 is set (default 0x0151)")
    v.add_argument("--expect-abi", type=_hex, default=DEFAULT_ABI)
    v.add_argument("--json", action="store_true")
    v.set_defaults(func=cmd_verify)

    t = sub.add_parser("strip", help="remove a trailer (re-seal helper)")
    t.add_argument("input")
    t.add_argument("output")
    t.set_defaults(func=cmd_strip)

    f = sub.add_parser("fuse", help="consecutive-failure counter on the card")
    f.add_argument("--card", required=True, help="card root directory (holds NOVABAD.CNT)")
    f.add_argument("--limit", type=int, default=FUSE_LIMIT,
                   help="failures before refusing to load (default 2)")
    act = f.add_mutually_exclusive_group()
    act.add_argument("--bump", action="store_true", help="increment, then decide")
    act.add_argument("--reset", action="store_true", help="write 0")
    act.add_argument("--clear", action="store_true", help="delete the counter file")
    f.add_argument("--dry-run", action="store_true")
    f.set_defaults(func=cmd_fuse)
    return p


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
