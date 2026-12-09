#!/usr/bin/env python3
"""test_payload_seal.py -- kit/payload_seal.py + the GX9S trailer contract.

Runs standalone (`python tests/test_payload_seal.py`, exit 0 = pass) and under pytest (each
test_* function raises on the first failed check).  Every assertion goes through ck() so the
standalone run can print and count all of them, and so a failure names itself.

What is covered
  * seal -> verify round trip, field by field, and the GXLD head staying byte-identical
  * the trailer is 40 B and is NOT counted by the GXLD size word
  * one flipped byte anywhere -> FAIL (not just "different")
  * truncation of image, of trailer, and a file shorter than the loader minimum -> FAIL
  * no trailer (old payload) -> rc 1, exit 1, and the message says so
  * fw_ver with and without flag bit0, ABI, unknown flags, fmt, reserved, pad
  * CRC boundaries: 12-byte (loader minimum) image and the largest legal image
  * seal refuses: non-GXLD, <12 B, wrong size word (with --fix-size as the repair), > 1 MiB cap,
    already-sealed input
  * strip/re-seal
  * fuse: 0/1/2/3, bump, reset, clear, malformed counter, missing card dir, fresh card
  * a real payload from out/ (if present) round-tripped and corrupted

usage: python tests/test_payload_seal.py [-k name]
"""
from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "kit" / "payload_seal.py"
sys.path.insert(0, str(ROOT))

from kit import payload_seal as P                      # noqa: E402

GXLD = b"GXLD"
CHECKS = 0
FAILS = 0
WORK = Path(tempfile.mkdtemp(prefix="payload-seal-"))


def ck(ok, what, detail=""):
    global CHECKS, FAILS
    CHECKS += 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILS += 1
        raise AssertionError(what if not detail else f"{what} ({detail})")
    return True


def eq(got, want, what):
    return ck(got == want, what, f"got {got!r}, want {want!r}")


def cli(*args, cwd=None):
    return subprocess.run([sys.executable, str(TOOL), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", cwd=cwd)


def image(body: bytes = b"\x01\x02\x03\x04" * 8, entry: int = 0x00A13009,
          size: int | None = None) -> bytes:
    n = 12 + len(body) if size is None else size
    return GXLD + struct.pack("<II", n, entry) + body


def sealed_bytes(img: bytes, **kw) -> bytes:
    return P.seal_bytes(img, **kw)[0]


def write(name: str, blob: bytes) -> Path:
    p = WORK / name
    p.write_bytes(blob)
    return p


def trailer_off(blob: bytes) -> int:
    return struct.unpack_from("<I", blob, 4)[0]


def patch(blob: bytes, off: int, data: bytes) -> bytes:
    return blob[:off] + data + blob[off + len(data):]


# ============================ round trip ====================================================
def test_roundtrip_fields():
    img = image()
    sealed, t = P.seal_bytes(img, fw_ver=0x0151, abi=1, flags=0)
    eq(len(sealed), len(img) + 40, "sealed file = image + 40 B trailer")
    eq(sealed[:8], img[:8], "GXLD magic and size word are byte-identical after seal")
    eq(struct.unpack_from("<I", sealed, 4)[0], len(img), "GXLD size word still counts image only")
    eq(sealed[trailer_off(sealed):trailer_off(sealed) + 4], b"GX9S", "trailer magic at the size word")
    tr = sealed[trailer_off(sealed):]
    magic, fmt, abi, fw, plen, crc, flags, r0, r1 = struct.unpack_from("<4sHHIIIIII", tr, 0)
    eq(fmt, 1, "fmt == 1")
    eq(abi, 1, "abi == 1")
    eq(fw, 0x0151, "fw_ver stamped")
    eq(plen, len(img), "payload_len == image length")
    eq(crc, zlib.crc32(img) & 0xFFFFFFFF, "crc32 == zlib.crc32(image)")
    eq((flags, r0, r1), (0, 0, 0), "flags/reserved zero by default")
    eq(tr[0x20:0x28], b"\0" * 8, "8-byte pad is zero")
    r = P.verify_bytes(sealed)
    eq(r.rc, 0, "verify_bytes: PASS")
    eq(len(tr), 40, "trailer object is 40 B")


def test_cli_roundtrip():
    img = image(b"hello-gx9" * 5)
    a, b = write("rt_in.bin", img), WORK / "rt_out.bin"
    p = cli("seal", a, b, "--fw-ver", "0x0151", "--abi", "1")
    eq(p.returncode, 0, "seal exit 0")
    eq(b.read_bytes(), sealed_bytes(img), "CLI seal == library seal (deterministic)")
    p = cli("verify", b)
    eq(p.returncode, 0, "verify exit 0")
    ck("MATCH" in p.stdout and "PASS" in p.stdout, "verify prints MATCH and PASS")
    p = cli("verify", b, "--json")
    import json
    j = json.loads(p.stdout)
    eq(j["rc"], 0, "verify --json rc 0")
    eq(j["trailer"]["payload_len"], len(img), "verify --json payload_len")


# ============================ corruption ====================================================
def test_flip_one_byte():
    img = image(bytes(range(64)))
    sealed = sealed_bytes(img)
    for off, name in ((9, "first code byte"), (len(img) // 2, "middle code byte"),
                      (len(img) - 1, "last code byte")):
        bad = bytearray(sealed)
        bad[off] ^= 0x01
        eq(P.verify_bytes(bytes(bad)).rc, P.PV_ERR_CRC, f"flip {name} -> CRC error")
    bad = bytearray(sealed)
    bad[len(sealed) - 40 + 0x10] ^= 0x01            # the CRC field itself
    eq(P.verify_bytes(bytes(bad)).rc, P.PV_ERR_CRC, "flip the stored CRC field -> CRC error")
    bad = bytearray(sealed)
    bad[trailer_off(sealed) + 0x14] ^= 0x04         # an undefined flag bit
    eq(P.verify_bytes(bytes(bad)).rc, P.PV_ERR_FLAGS, "flip a flag bit -> undefined flags")
    p = cli("verify", write("flip.bin", bytes(bad)))
    eq(p.returncode, 1, "CLI verify exit 1 on corruption")


def test_truncation():
    img = image(bytes(range(64)))
    sealed = sealed_bytes(img)
    for cut, name in ((1, "1 byte"), (10, "10 bytes"), (41, "trailer + 1 byte")):
        eq(P.verify_bytes(sealed[:-cut]).rc, P.PV_ERR_LENGTH,
           f"truncate {name} -> length error")
    eq(P.verify_bytes(sealed[:-40]).rc, P.PV_NO_TRAILER,
       "cut the whole trailer -> back to 'no trailer' (why the size word is the anchor)")
    eq(P.verify_bytes(sealed[:20]).rc, P.PV_ERR_LENGTH, "truncate into the image -> length error")
    eq(P.verify_bytes(sealed[:10]).rc, P.PV_ERR_ARG, "shorter than the 12 B loader minimum -> arg")
    p = cli("verify", write("trunc.bin", sealed[:-1]))
    eq(p.returncode, 1, "CLI verify exit 1 on truncation")


def test_no_trailer():
    img = image(bytes(range(32)))
    r = P.verify_bytes(img)
    eq(r.rc, P.PV_NO_TRAILER, "old-format image -> rc 1 (no trailer)")
    p = cli("verify", write("old.bin", img))
    eq(p.returncode, 1, "CLI verify exit 1 on an unsealed payload")
    ck("no trailer" in p.stdout.lower(), "CLI says 'no trailer'")
    # the trailer magic being destroyed is indistinguishable from "never sealed"
    sealed = sealed_bytes(img)
    bad = patch(sealed, trailer_off(sealed), b"GX9X")
    eq(P.verify_bytes(bad).rc, P.PV_NO_TRAILER, "destroyed trailer magic -> rc 1 (fail-closed note)")


def test_fw_abi_flags():
    img = image(bytes(range(16)))
    eq(P.verify_bytes(sealed_bytes(img, fw_ver=0x0152, flags=1)).rc, P.PV_ERR_FW_VER,
       "fw 0x0152 + flag bit0 vs expected 0x0151 -> fw error")
    eq(P.verify_bytes(sealed_bytes(img, fw_ver=0x0152, flags=0)).rc, 0,
       "fw 0x0152 without bit0 -> PASS (advisory)")
    eq(P.verify_bytes(sealed_bytes(img, fw_ver=0x0152, flags=1), expect_fw=0x0152).rc, 0,
       "fw 0x0152 + bit0 with expect_fw 0x0152 -> PASS")
    eq(P.verify_bytes(sealed_bytes(img, abi=2)).rc, P.PV_ERR_ABI, "abi 2 -> abi error")
    eq(P.verify_bytes(sealed_bytes(img, abi=2), expect_abi=2).rc, 0, "abi 2 expected -> PASS")
    eq(P.verify_bytes(sealed_bytes(img, flags=3)).rc, 0, "flags 0b11 (both defined) -> PASS")
    r = P.verify_bytes(sealed_bytes(img, flags=2))
    ck(r.trailer.flags & P.FLAG_READONLY, "flags bit1 survives and is visible to the caller")
    try:
        P.seal_bytes(img, flags=4)
        ck(False, "seal must refuse undefined flag bits")
    except ValueError as e:
        ck("outside the defined set" in str(e), "seal refuses undefined flag bits", str(e)[:60])


def test_format_reserved_pad():
    img = image(b"x" * 24)
    sealed = sealed_bytes(img)
    tr = trailer_off(sealed)
    eq(P.verify_bytes(patch(sealed, tr + 0x04, struct.pack("<H", 2))).rc, P.PV_ERR_FORMAT,
       "fmt=2 -> format error")
    eq(P.verify_bytes(patch(sealed, tr + 0x18, struct.pack("<I", 1))).rc, P.PV_ERR_RESERVED,
       "reserved0 != 0 -> reserved error")
    eq(P.verify_bytes(patch(sealed, tr + 0x1C, struct.pack("<I", 1))).rc, P.PV_ERR_RESERVED,
       "reserved1 != 0 -> reserved error")
    eq(P.verify_bytes(patch(sealed, tr + 0x20, b"\x01")).rc, P.PV_ERR_RESERVED,
       "pad byte != 0 -> reserved error")
    eq(P.verify_bytes(patch(sealed, tr + 0x0C, struct.pack("<I", len(img) - 1))).rc,
       P.PV_ERR_LENGTH, "trailer payload_len != header size word -> length error")


# ============================ boundaries ====================================================
def test_empty_and_max_payload():
    tiny = image(b"")                                   # 12 B: the loader's own minimum
    sealed = sealed_bytes(tiny)
    eq(len(sealed), 52, "12 B image seals to 52 B")
    eq(P.verify_bytes(sealed).rc, 0, "12 B image verifies (CRC over an empty body)")
    eq(cli("verify", write("tiny.bin", sealed)).returncode, 0, "CLI accepts the 12 B image")

    max_img = GXLD + struct.pack("<II", P.MAX_PAYLOAD, 0x00A13009)
    max_img += bytes((i * 31 + 7) & 0xFF for i in range(P.MAX_PAYLOAD - 12))
    eq(len(max_img), 0x100000 - 40, "maximum legal image is 1 MiB - 40")
    sealed = sealed_bytes(max_img)
    eq(len(sealed), 0x100000, "maximum sealed file is exactly the loader's 1 MiB")
    eq(P.verify_bytes(sealed).rc, 0, "maximum payload verifies")
    over = GXLD + struct.pack("<II", P.MAX_PAYLOAD + 1, 0x00A13009) + max_img[12:] + b"\0"
    try:
        P.seal_bytes(over)
        ck(False, "seal must refuse a payload that cannot fit with its trailer")
    except ValueError as e:
        ck("loader cap" in str(e), "seal refuses > 1 MiB (trailer would be cut off)",
           str(e)[:60])


def test_seal_refusals():
    for blob, what in ((b"XXXX" + b"\0" * 20, "non-GXLD magic"),
                       (b"GXLD", "4 bytes only"),
                       (GXLD + struct.pack("<II", 999, 0x00A13009) + b"\0" * 20,
                        "size word says 999")):
        try:
            P.seal_bytes(blob)
            ck(False, f"seal refuses {what}")
        except ValueError as e:
            ck(True, f"seal refuses {what}", str(e)[:50])
    img = image(b"z" * 40, size=0)                      # pre-size-field payload
    try:
        P.seal_bytes(img)
        ck(False, "seal refuses a zero size word")
    except ValueError as e:
        ck("--fix-size" in str(e), "seal tells the operator about --fix-size")
    sealed, _ = P.seal_bytes(img, fix_size=True)
    eq(struct.unpack_from("<I", sealed, 4)[0], len(img), "--fix-size writes the real length")
    eq(P.verify_bytes(sealed).rc, 0, "--fix-size payload verifies")
    already = sealed_bytes(image(b"q" * 12))
    try:
        P.seal_bytes(already)
        ck(False, "seal refuses an already-sealed file")
    except ValueError as e:
        ck("already" in str(e), "seal refuses an already-sealed file")


def test_strip():
    img = image(b"strip-me" * 4)
    sealed = sealed_bytes(img)
    a, b = write("strip_in.bin", sealed), WORK / "strip_out.bin"
    eq(cli("strip", a, b).returncode, 0, "strip exit 0")
    eq(b.read_bytes(), img, "strip restores the original image byte for byte")
    eq(P.locate_trailer(b.read_bytes()), None, "stripped file has no trailer")
    eq(cli("strip", write("plain.bin", img), WORK / "plain_out.bin").returncode, 0,
       "strip on an unsealed file is a no-op, exit 0")


# ============================ fuse =========================================================
def test_fuse_counts():
    card = WORK / "card"
    card.mkdir(exist_ok=True)
    counter = card / "NOVABAD.CNT"
    eq(cli("fuse", "--card", card).returncode, 0, "fresh card (no counter) -> may load")
    for n, want, why in ((0, 0, "0"), (1, 0, "1 failure is still allowed"),
                         (2, 3, "2 failures -> REFUSE"), (3, 3, "3 failures -> REFUSE")):
        counter.write_text(f"{n}\n")
        p = cli("fuse", "--card", card)
        eq(p.returncode, want, f"counter {n} -> exit {want}")
        if want == 3:
            blown = [ln for ln in p.stdout.splitlines() if "FUSE BLOWN" in ln]
            ck(bool(blown) and "refuse to load" in blown[0].lower(),
               f"counter {n} prints FUSE BLOWN + refuse", blown[0].strip()[:60] if blown else "")
            ck("NOVAHOLD.CFG" in p.stdout and "HOOK=0" in p.stdout,
               "refusal prints the manual HOOK=0 / delete-GX9LDR.BIN step")
    p = cli("fuse", "--card", card, "--bump")
    eq(p.returncode, 3, "bump from 3 stays blown")
    eq(counter.read_text(), "4\n", "bump wrote 4")
    counter.write_text("0\n")
    eq(cli("fuse", "--card", card, "--bump").returncode, 0, "bump 0 -> 1 still allowed")
    eq(counter.read_text(), "1\n", "bump wrote 1")
    eq(cli("fuse", "--card", card, "--bump").returncode, 3, "bump 1 -> 2 blows the fuse")
    eq(counter.read_text(), "2\n", "bump wrote 2")
    eq(cli("fuse", "--card", card, "--reset").returncode, 0, "reset exit 0")
    eq(counter.read_text(), "0\n", "reset wrote 0")
    eq(cli("fuse", "--card", card, "--bump", "--dry-run").returncode, 0, "dry-run bump allowed")
    eq(counter.read_text(), "0\n", "dry-run did not write")
    eq(cli("fuse", "--card", card, "--clear").returncode, 0, "clear exit 0")
    ck(not counter.exists(), "clear deleted the counter")
    eq(cli("fuse", "--card", card).returncode, 0, "fresh again -> may load")
    eq(cli("fuse", "--card", WORK / "nope").returncode, 1, "missing card dir -> exit 1")


def test_fuse_malformed():
    card = WORK / "card_bad"
    card.mkdir(exist_ok=True)
    (card / "NOVABAD.CNT").write_bytes(b"not-a-number\n")
    p = cli("fuse", "--card", card)
    eq(p.returncode, 3, "malformed counter -> REFUSE (fail closed)")
    ck("UNREADABLE" in p.stdout.upper(), "says the counter is unreadable")
    (card / "NOVABAD.CNT").write_bytes(b"")             # FAT sometimes leaves a 0-byte file
    eq(cli("fuse", "--card", card).returncode, 3, "empty counter -> REFUSE (fail closed)")
    # case-insensitive lookup: FAT is case-insensitive, the tool should be too
    (card / "NOVABAD.CNT").unlink()
    (card / "novabad.cnt").write_text("2\n")
    p = cli("fuse", "--card", card)
    eq(p.returncode, 3, "lower-case counter file is found and honoured")


# ============================ real payload =================================================
def test_real_payload():
    cands = ["GX9LDR_HOOKDRAW.BIN", "GX9LDR_NOVAHOLD.BIN", "GX9LDR_NAVV2.BIN"]
    for name in cands:
        p = ROOT / "out" / name
        if not p.exists():
            continue
        img = p.read_bytes()
        ck(img[:4] == GXLD, f"{name}: real GXLD image", f"{len(img)} B")
        eq(struct.unpack_from("<I", img, 4)[0], len(img), f"{name}: size word == file length")
        sealed = sealed_bytes(img)
        eq(len(sealed), len(img) + 40, f"{name}: sealed = image + 40")
        eq(P.verify_bytes(sealed).rc, 0, f"{name}: sealed copy verifies")
        bad = bytearray(sealed)
        bad[100] ^= 0x10
        eq(P.verify_bytes(bytes(bad)).rc, P.PV_ERR_CRC, f"{name}: bit flip in code -> CRC error")
        q = cli("verify", write(f"{name}.sealed", sealed))
        eq(q.returncode, 0, f"{name}: CLI verify of the sealed copy")
        return
    print("  [SKIP] no real payload found under out/ (synthetic cases above still ran)")


# ============================ runner ========================================================
TESTS = [test_roundtrip_fields, test_cli_roundtrip, test_flip_one_byte, test_truncation,
         test_no_trailer, test_fw_abi_flags, test_format_reserved_pad, test_empty_and_max_payload,
         test_seal_refusals, test_strip, test_fuse_counts, test_fuse_malformed, test_real_payload]


def main(argv) -> int:
    global FAILS
    only = argv[argv.index("-k") + 1] if "-k" in argv else None
    print(f"payload_seal tests  (work dir {WORK})")
    ran = 0
    for fn in TESTS:
        if only and only not in fn.__name__:
            continue
        print(f"\n== {fn.__name__} ==")
        ran += 1
        try:
            fn()
        except AssertionError:
            pass                                   # ck() already printed the failure
        except Exception as e:                     # noqa: BLE001
            FAILS += 1
            print(f"  [FAIL] {fn.__name__} raised {type(e).__name__}: {e}")
    print(f"\n{CHECKS - FAILS} / {CHECKS} assertions passed, {FAILS} failed, {ran} test functions")
    if FAILS:
        print(f"(work dir kept for inspection: {WORK})")
        return 1
    shutil.rmtree(WORK, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
