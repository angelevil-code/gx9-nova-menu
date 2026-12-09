#!/usr/bin/env python3
"""build_minimal.py -- derive the "4 semantic byte" GX9 package from the flashed 1.54 build.

What it does
------------
Takes ``out/gx9_pkg/step2b_real_loader.bin`` (the package the camera is currently
running, 4 diff spots / 189 B vs official 1.51) and reverts **only** the program
version word at runtime ``0x03F60002`` from ``0x0154`` back to the official
``0x0151``.  Everything else is left alone, including the UPD container header
version fields (``0x1C``/``0x1E``/``0x2BC``/``0x2BE`` = ``0x0154``): those are
*outside* the flashed ``program`` section and are the only version fields the
camera's update UI can see without decrypting the section (see report
``reports/flash-minimal-2026-12-09.md``).

The result is repacked with the project's existing packer
(``port/gx9/rebuild_gx9.py::build_package``), which is what produced step2b in
the first place.  No new container logic is introduced here:

  * every section is re-encrypted with its template IV (deterministic CBC),
  * each directory record stores ``SHA-256(plaintext)``,
  * the outer CRC32 at ``0x40`` covers ``file[0x200:]``,
  * the 64-byte ECDSA slot at ``0x220`` stays all-zero (unsigned gate).

Offline only
------------
This script never opens a USB device, never writes to a camera, never spawns a
process.  It reads two local files and writes one local file plus a JSON
manifest.  It refuses to overwrite the base package or the official image.

Usage
-----
    python port/gx9/pkg/build_minimal.py
    python port/gx9/pkg/build_minimal.py --unicorn      # also replay stub branches
    python port/gx9/pkg/build_minimal.py --out out/gx9_pkg/other_name.bin

Exit codes: 0 = built and every check passed, 1 = usage/IO, 2 = FAIL-CLOSED
(any precondition or postcondition mismatch; nothing is written).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kit import upd as U  # noqa: E402

# ---------------------------------------------------------------- constants
# Runtime base of the `program` section.  reports/firmware-delta-1.54.md and
# reports/loader-hook.md: file offset = VA - 0x03E80000; proven by the reset
# vector, four public addresses and the firmware's own descriptor table.
RUNTIME_BASE = 0x03E80000
VERSION_VA = 0x03F60002                 # runtime address of the version word
VERSION_OFF = VERSION_VA - RUNTIME_BASE  # 0x0E0002 inside the program section

DEFAULT_BASE = ROOT / "out" / "gx9_pkg" / "step2b_real_loader.bin"
DEFAULT_OFFICIAL = ROOT / "fw" / "GX9__V15.bin"
DEFAULT_KEY = ROOT / "secrets" / "gx9_key.hex"
DEFAULT_OUT = ROOT / "out" / "gx9_pkg" / "minimal_4byte.bin"

# Pinned identities (see reports/firmware-delta-1.54.md, out/gx9_pkg/*.json).
OFFICIAL_SHA256 = "c08354c91d083d74b274c4884ab4f06d3f72e47ea289ea80c9685f2292f5b801"
# The file actually on disk (the one the camera ran).  Its sidecar JSON still
# carries the *pre-bump* hash dee38e05...: the file was produced by
# rebuild_gx9.py pack (header 0x0151), then all four version u16s
# (0x1C/0x1E/0x2BC/0x2BE) were bumped to 0x0154 and the CRC at 0x40 was
# recomputed -- proved by reversing that exact patch (byte-for-byte -> dee38e05).
STEP2B_SHA256 = "71223fd1c0a144a38dc447d7710a244caa24a2a24136b71bbcfe031451d8380f"
STEP2B_SHA256_PREBUMP = "dee38e0587a592f29f641bbd1eb860bfe78a19decb1eb47f2efd5543616bfbd5"
OFFICIAL_PROGRAM_SHA256 = "72f1c9063ed462c6105f1f7ddfadef582d7c832a6aa394ce1e87a1790b03c65c"
STEP2B_PROGRAM_SHA256 = "1d9a2d77c815402468201cf4a4bb28a2a33aeb3e92a891dde23c2b4d91fa5e8b"
OFFICIAL_VERSION = 0x0151
STEP2B_VERSION = 0x0154
STEP2B_HEADER_VERSION = 0x0154

# The four diff runs of step2b vs official, program-file offsets (0x1000-aligned
# values are taken from reports/firmware-delta-1.54.md and re-proved at runtime).
EXPECTED_STEP2B_RUNS = [
    (0x1F000, 0x1F098, 152, "loader stub (FF cavity)"),
    (0x1F100, 0x1F120, 32, "loader_status zeros (FF cavity)"),
    (0xE0002, 0xE0003, 1, "program version word 0x0151 -> 0x0154"),
    (0x1FD030, 0x1FD034, 4, "card hook bl 0x0407C8EE -> bl 0x03E9F000"),
]

# After reverting the version word the expected program diff is these three runs
# (188 bytes; the report groups the first two as one "FF cavity" area).
EXPECTED_MINIMAL_RUNS = [
    (0x1F000, 0x1F098, 152, "loader stub"),
    (0x1F100, 0x1F120, 32, "loader_status"),
    (0x1FD030, 0x1FD034, 4, "card hook"),
]

SIG_OFF = 0x220
SIG_LEN = 0x40
CRC_OFF = 0x40
INNER = 0x2A0
INNER_PREFIX = 0x4C          # header 0x40 + first_off/total/count 0xC


class BuildError(Exception):
    """Any failed precondition/postcondition.  Maps to exit code 2 (nothing written)."""


# ------------------------------------------------------------------ helpers
def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_rebuild():
    """Import port/gx9/rebuild_gx9.py as a module (it is a script, not a package)."""
    path = ROOT / "port" / "gx9" / "rebuild_gx9.py"
    spec = importlib.util.spec_from_file_location("gx9_rebuild", path)
    if spec is None or spec.loader is None:
        raise BuildError(f"cannot import {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_key(path: Path) -> bytes:
    raw = path.read_text(encoding="ascii").strip()
    if raw.lower().startswith("0x"):
        raw = raw[2:]
    key = bytes.fromhex(raw)
    if len(key) != 16:
        raise BuildError(f"{path}: expected a 16-byte key")
    return key


def diff_runs(a: bytes, b: bytes, limit: int = 0) -> list[tuple[int, int, int]]:
    """Return [(start, end, length)] of maximal ranges where a != b (end exclusive)."""
    if len(a) != len(b):
        raise BuildError(f"size mismatch in diff: {len(a)} != {len(b)}")
    runs: list[tuple[int, int, int]] = []
    n = len(a)
    i = 0
    while i < n:
        if a[i] != b[i]:
            j = i + 1
            while j < n and a[j] != b[j]:
                j += 1
            runs.append((i, j, j - i))
            if limit and len(runs) > limit:
                raise BuildError(f"more than {limit} diff runs; refusing to keep scanning")
            i = j
        else:
            i += 1
    return runs


def summarize_runs(runs: list[tuple[int, int, int]]) -> list[dict]:
    return [{"start": f"0x{s:X}", "end": f"0x{e:X}", "len": n} for s, e, n in runs]


def decrypt_all(img: U.UpdImage, key: bytes) -> dict[str, bytes]:
    plains: dict[str, bytes] = {}
    for sec in img.sections:
        if sec.size == 0:
            plains[sec.name] = b""
        elif sec.encrypted:
            plains[sec.name] = img.decrypt_section(sec, key)
        else:
            plains[sec.name] = img.raw_bytes(sec)
    return plains


def signed_extent(blob: bytes, count: int) -> bytes:
    """The bytes covered by the ECDSA signature: image[0x2A0 : 0x2A0 + 0x4C + n*0x5C].

    reports/policy-route.md 4.3 / reports/flow-trace.md 2.3: the verifier hashes
    exactly this range and checks the 64-byte slot at 0x220 against it.  The
    digest is *computed at verify time*, not stored in the container, so for an
    unsigned (all-zero signature) package there is no stored field to "fix" --
    but it is the value a future signer would sign.
    """
    end = INNER + INNER_PREFIX + count * U.REC
    return blob[INNER:end]


# -------------------------------------------------------------- preconditions
def check_base(base_path: Path, official_path: Path, key: bytes):
    """Fail closed unless `base` is exactly the known step2b build."""
    base_img = U.UpdImage.open(str(base_path))
    official_img = U.UpdImage.open(str(official_path))

    checks = []

    def chk(name: str, cond: bool, detail: str = ""):
        checks.append((name, bool(cond), detail))
        if not cond:
            raise BuildError(f"precondition failed: {name} ({detail})")

    chk("official container sha256", sha256(official_img.data) == OFFICIAL_SHA256,
        sha256(official_img.data))
    chk("base container sha256 == step2b", sha256(base_img.data) == STEP2B_SHA256,
        sha256(base_img.data))
    chk("base model", base_img.model == "MC282", base_img.model)
    chk("base record count", base_img.record_count == 36, str(base_img.record_count))
    chk("official record count", official_img.record_count == 36, str(official_img.record_count))

    ok, _ = base_img.verify()
    chk("base container invariants", ok, "UpdImage.verify()")
    ok, _ = official_img.verify()
    chk("official container invariants", ok, "UpdImage.verify()")

    plains = decrypt_all(base_img, key)
    official_plains = decrypt_all(official_img, key)
    chk("base program sha256 == step2b", sha256(plains["program"]) == STEP2B_PROGRAM_SHA256,
        sha256(plains["program"]))
    chk("official program sha256", sha256(official_plains["program"]) == OFFICIAL_PROGRAM_SHA256,
        sha256(official_plains["program"]))

    # Version word location proof: 0x03F60002 -> 0xE0002 is inside a version block
    # that starts with two u16 words, and the official value there is exactly 0x0151.
    off = VERSION_OFF
    chk("version block layout (official)", official_plains["program"][off - 2:off + 2] == bytes.fromhex("51015101"),
        official_plains["program"][off - 2:off + 2].hex())
    chk("official version word", struct.unpack_from("<H", official_plains["program"], off)[0] == OFFICIAL_VERSION,
        hex(struct.unpack_from("<H", official_plains["program"], off)[0]))
    chk("base version word == 0x0154", struct.unpack_from("<H", plains["program"], off)[0] == STEP2B_VERSION,
        hex(struct.unpack_from("<H", plains["program"], off)[0]))
    chk("base version block", plains["program"][off - 2:off + 2] == bytes.fromhex("51015401"),
        plains["program"][off - 2:off + 2].hex())
    # cur (the only value the version gate reads) is 0x0000 in both images.
    chk("version gate cur @0x03F60012 == 0 (both)",
        plains["program"][0xE0012:0xE0014] == b"\x00\x00"
        and official_plains["program"][0xE0012:0xE0014] == b"\x00\x00",
        f"base={plains['program'][0xE0012:0xE0014].hex()} official={official_plains['program'][0xE0012:0xE0014].hex()}")

    # The base must be the 4-spot 189 B build and nothing else.
    runs = diff_runs(official_plains["program"], plains["program"])
    got = [(s, e, n) for s, e, n in runs]
    want = [(s, e, n) for s, e, n, _ in EXPECTED_STEP2B_RUNS]
    chk("base program diff == 4 runs / 189 B", got == want,
        f"got={[(hex(s), hex(e), n) for s, e, n in got]}")
    # exact bytes at the four spots
    chk("stub bytes", plains["program"][0x1F000:0x1F008].hex() == "7fb588b0214c224e",
        plains["program"][0x1F000:0x1F008].hex())
    chk("status is zeros", set(plains["program"][0x1F100:0x1F120]) == {0},
        f"{len(set(plains['program'][0x1F100:0x1F120]))} distinct")
    chk("hook bytes", plains["program"][0x1FD030:0x1FD034].hex() == "21f6e6ff",
        plains["program"][0x1FD030:0x1FD034].hex())
    chk("official FF cavity", set(official_plains["program"][0x1F000:0x1F120]) == {0xFF},
        "0x1F000..0x1F120 all FF")

    # Container metadata that must not move: header versions and sig slot.
    chk("base header build_rev/fw_version", (base_img.build_rev, base_img.fw_version_bcd) ==
        (STEP2B_HEADER_VERSION, STEP2B_HEADER_VERSION),
        f"{base_img.build_rev:#06x}/{base_img.fw_version_bcd:#06x}")
    chk("base signature slot is all zero", base_img.signature == bytes(SIG_LEN), "unsigned build")

    # Offset arithmetic shown in the report.
    prog_sec = base_img.by_name("program")
    print("locate   : version word")
    print(f"           runtime 0x{VERSION_VA:08X} - base 0x{RUNTIME_BASE:08X} "
          f"= program offset 0x{VERSION_OFF:X}")
    print(f"           program section file_off 0x{prog_sec.file_off:X} "
          f"+ 0x{VERSION_OFF:X} = container offset 0x{prog_sec.file_off + VERSION_OFF:X}")
    chk("container offset is inside the program section",
        prog_sec.file_off + VERSION_OFF < prog_sec.end,
        f"0x{prog_sec.file_off + VERSION_OFF:X} < 0x{prog_sec.end:X}")

    return base_img, official_img, plains, official_plains, checks


# ---------------------------------------------------------------- build step
def build_minimal(base_img, plains, key, rebuild_mod) -> bytes:
    """Revert one byte in program plaintext and repack with the project packer."""
    prog = bytearray(plains["program"])
    before = bytes(prog[VERSION_OFF:VERSION_OFF + 2])
    if before != b"\x54\x01":
        raise BuildError(f"unexpected version bytes at 0x{VERSION_OFF:X}: {before.hex()}")
    prog[VERSION_OFF] = 0x51                      # 0x0154 -> 0x0151 (low byte)
    after = bytes(prog[VERSION_OFF:VERSION_OFF + 2])
    if after != b"\x51\x01":
        raise BuildError(f"patch did not produce 0x0151: {after.hex()}")

    patched = dict(plains)
    patched["program"] = bytes(prog)

    # Template metadata comes from the BASE image, so the container header
    # (0x1C/0x1E/0x2BC/0x2BE) stays at 0x0154 by construction.  The signature
    # slot is left all-zero exactly like step2b.
    meta = rebuild_mod.template_meta(base_img)
    blob = rebuild_mod.build_package(meta, patched, key=key, signature=None)
    return blob, patched, (before, after)


# -------------------------------------------------------------- verification
def verify(built: bytes, base: bytes, patched: dict, base_plains: dict,
           official_plains: dict, official_bytes: bytes, key: bytes) -> dict:
    img = U.UpdImage("<minimal>", data=built)
    checks = []

    def chk(name: str, cond: bool, detail: str = ""):
        checks.append((name, bool(cond), detail))
        if not cond:
            raise BuildError(f"postcondition failed: {name} ({detail})")

    ok, why = img.verify()
    chk("container invariants (17 checks)", ok, str([c for c in why if not c[1]]))
    chk("record count == 36", img.record_count == 36, str(img.record_count))
    chk("model == MC282", img.model == "MC282", img.model)
    chk("header build_rev/fw_version kept at 0x0154",
        (img.build_rev, img.fw_version_bcd) == (0x0154, 0x0154),
        f"{img.build_rev:#06x}/{img.fw_version_bcd:#06x}")
    chk("inner header copy == outer header (0x2A0..0x2E0)",
        img.data[U.INNER_OFF:U.INNER_OFF + 0x40] == img.data[0:0x40], "byte copy")
    chk("signature slot all zero", img.signature == bytes(SIG_LEN), "unsigned gate")
    chk("payload length field", struct.unpack_from("<I", img.data, 0x3C)[0] + 0x200 == len(built),
        f"0x{len(built):X}")
    built_crc = struct.unpack_from("<I", img.data, CRC_OFF)[0]
    chk("outer CRC32 covers file[0x200:]",
        built_crc == zlib.crc32(built[0x200:]) & 0xFFFFFFFF, f"0x{built_crc:08x}")

    plains = decrypt_all(img, key)
    mismatched = [s.name for s in img.sections if plains[s.name] != patched[s.name]]
    chk("36 sections re-decrypt to the patched plaintexts", not mismatched, str(mismatched))

    # ---- version word is back to official
    v = struct.unpack_from("<H", plains["program"], VERSION_OFF)[0]
    chk("program version word == 0x0151", v == OFFICIAL_VERSION, hex(v))

    # ---- flash-image diff vs official: only the two hole areas + the hook
    prog_runs = diff_runs(official_plains["program"], plains["program"])
    want = [(s, e, n) for s, e, n, _ in EXPECTED_MINIMAL_RUNS]
    got = list(prog_runs)
    chk("program diff vs official == 3 runs / 188 B", got == want,
        f"got={[(hex(s), hex(e), n) for s, e, n in got]}")
    chk("version word no longer differs", not any(s <= VERSION_OFF < e for s, e, n in got),
        f"0x{VERSION_OFF:X}")
    chk("program total diff bytes == 188", sum(n for _, _, n in got) == 188,
        str(sum(n for _, _, n in got)))

    # ---- the other 35 sections are byte-identical to official
    differing_sections = []
    for sec in img.sections:
        if sec.name == "program":
            continue
        if plains[sec.name] != official_plains[sec.name]:
            differing_sections.append(sec.name)
    chk("35/35 non-program sections == official plaintext", not differing_sections,
        str(differing_sections))

    # ---- the only plaintext byte changed vs base is 0xE0002
    base_runs = diff_runs(base_plains["program"], plains["program"])
    chk("vs step2b: program plaintext differs by exactly 1 byte at 0xE0002",
        base_runs == [(VERSION_OFF, VERSION_OFF + 1, 1)],
        f"got={[(hex(s), hex(e), n) for s, e, n in base_runs]}")

    # ---- container-level diff vs step2b is limited to 3 known regions
    #   CRC32 0x40..0x44, program record digest 0x41C..0x43C, program ciphertext
    #   from the changed CBC block to the section end.  CBC chaining means the
    #   whole ciphertext tail must change even though one plaintext byte did.
    prog_sec = img.by_name("program")
    block = (prog_sec.file_off + (VERSION_OFF & ~0xF))      # 0xF4000
    record3 = U.TOC_OFF + 3 * U.REC                          # 0x400

    # outside the three regions the container must be byte-identical
    keep = [
        (0x00, 0x40), (0x44, record3 + 0x1C), (record3 + 0x3C, block), (prog_sec.end, len(built)),
    ]
    for s, e in keep:
        chk(f"container bytes 0x{s:X}..0x{e:X} unchanged vs step2b", built[s:e] == base[s:e], "byte equal")
    chk("CRC field changed", built[0x40:0x44] != base[0x40:0x44], "expected")
    chk("program record digest changed", built[record3 + 0x1C:record3 + 0x3C] != base[record3 + 0x1C:record3 + 0x3C], "expected")
    chk("program ciphertext first changed byte == 0x%X" % block,
        built[block - 1] == base[block - 1] and built[block] != base[block],
        "CBC block boundary")
    chk("all non-program section ciphertext == step2b", all(
        built[img.by_name(s.name).file_off:img.by_name(s.name).end] == base[s.file_off:s.end]
        for s in img.sections if s.name != "program"), "35 sections")

    # ---- directory digest really is SHA-256(new plaintext)
    rec = img.by_name("program")
    chk("program record digest == sha256(plaintext)",
        hashlib.sha256(plains["program"]).digest() == rec.sha256, rec.sha256.hex()[:16])

    # ---- signed extent (the bytes a signature would cover)
    ext_len = INNER_PREFIX + img.record_count * U.REC
    base_ext = signed_extent(base, img.record_count)
    built_ext = signed_extent(built, img.record_count)
    official_ext = signed_extent(official_bytes, img.record_count)
    chk("signed extent length == 0x4C + 36*0x5C = 3388", len(built_ext) == 3388 == ext_len,
        f"{len(built_ext)}")
    chk("signed extent: only TOC[3]+0x1C..0x3C differs from step2b", all(
        built_ext[a:b] == base_ext[a:b]
        for a, b in [(0, record3 + 0x1C - INNER), (record3 + 0x3C - INNER, len(built_ext))]
    ) and built_ext[record3 + 0x1C - INNER:record3 + 0x3C - INNER] != base_ext[record3 + 0x1C - INNER:record3 + 0x3C - INNER],
        "header/TOC otherwise untouched")

    return {
        "checks": checks,
        "plains_sha256": {s.name: sha256(plains[s.name]) for s in img.sections},
        "program_diff": summarize_runs(got),
        "program_diff_bytes": sum(n for _, _, n in got),
        "sections_equal_official": 35,
        "signed_extent": {
            "range": f"0x{INNER:X}..0x{INNER + ext_len:X}",
            "len": ext_len,
            "official_sha256": sha256(official_ext),
            "step2b_sha256": sha256(base_ext),
            "minimal_sha256": sha256(built_ext),
            "note": "SHA-256 of the signed message; not stored in the container because the signature slot is all-zero",
        },
        "container_diff_vs_step2b": {
            "crc32": [f"0x40", f"0x44"],
            "program_record_sha256": [f"0x{record3 + 0x1C:X}", f"0x{record3 + 0x3C:X}"],
            "program_ciphertext_tail": [f"0x{block:X}", f"0x{prog_sec.end:X}"],
        },
        "img": img,
        "plains": plains,
    }


# ---------------------------------------------------------- optional unicorn
def unicorn_check(base_plains: dict, minimal_plains: dict) -> list[dict]:
    """Replay the stub's four branches on both builds and require identical results.

    The case table and the runner are taken from the already-verified
    ``out/uninstall-arch/sim_stub_branches.py`` (imported as a module; not
    modified).  Both runs go through the exact same code path, so any difference
    would show up as a differing result dict.
    """
    path = ROOT / "out" / "uninstall-arch" / "sim_stub_branches.py"
    if not path.is_file():
        raise BuildError(f"unicorn helper not found: {path}")
    spec = importlib.util.spec_from_file_location("sim_stub_branches", path)
    if spec is None or spec.loader is None:
        raise BuildError(f"cannot import {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)                    # raises ImportError if unicorn is missing

    # Case table copied verbatim from sim_stub_branches.main() (kept in sync by hand).
    # name, fs_open rc, fs_read rc, file prefix, payload return, expected loader_status
    cases = [
        ("A 无卡/无文件（fs_open 失败）", -1, 0, b"", 0x42,
         {"open_rc": 0xFFFFFFFF, "bytes_read": 0, "ret": 0, "tries": 1}),
        ("B 短文件（read=8 < 12）", 0, 8, b"GXLD" + b"\x00" * 4, 0x42,
         {"open_rc": 0, "bytes_read": 8, "ret": 0, "tries": 1}),
        ("C magic 错", 0, 0x1000, b"XXXX" + b"\x00" * 0x0FFC, 0x42,
         {"open_rc": 0, "bytes_read": 0x1000, "ret": 0, "tries": 1}),
        ("D 成功：GXLD + payload", 0, 0x1000, b"GXLD" + b"\x00" * 0x0FFC, 0x42,
         {"open_rc": 0, "bytes_read": 0x1000, "ret": 0x42, "tries": 1}),
    ]
    out = []
    for name, open_rc, read_ret, data, payload_ret, expect in cases:
        base_stub = base_plains["program"][0x1F000:0x1F000 + mod.STUB_LEN]
        new_stub = minimal_plains["program"][0x1F000:0x1F000 + mod.STUB_LEN]
        assert base_stub == new_stub, "stub bytes must be untouched"
        r1 = mod.run_case(base_stub, name, open_rc, read_ret, data, payload_ret=payload_ret)
        r2 = mod.run_case(new_stub, name, open_rc, read_ret, data, payload_ret=payload_ret)
        same = {k: v for k, v in r1.items() if k != "case"} == {k: v for k, v in r2.items() if k != "case"}
        status_ok = r2["status"] == expect
        ok = r2["reached_tail"] and r2["regs_restored"] and status_ok and same and r2["error"] is None
        if name.startswith("D"):
            ok = ok and r2["payload_arg0_is_status"] and r2["payload_arg1"] == 0x00A13000 + 9
        res = {"case": name, "identical_to_step2b": same, "status_ok": status_ok,
               "expect": expect, "pass": ok, "result": r2}
        out.append(res)
        print(f"  [{'PASS' if ok else 'FAIL'}] {name:<26} tail={r2['reached_tail']} "
              f"regs_restored={r2['regs_restored']} status={r2['status']} identical={same}")
        if not ok:
            raise BuildError(f"unicorn branch failed or diverged: {name}: {r2}")
    return out


# -------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the 4-semantic-byte GX9 package (offline only).")
    ap.add_argument("--base", type=Path, default=DEFAULT_BASE)
    ap.add_argument("--official", type=Path, default=DEFAULT_OFFICIAL)
    ap.add_argument("--key-file", type=Path, default=DEFAULT_KEY)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--unicorn", action="store_true", help="also replay the stub's 4 branches with Unicorn")
    ap.add_argument("--json", type=Path, default=None, help="manifest path (default: <out>.json)")
    args = ap.parse_args(argv)

    try:
        out = args.out.resolve()
        base_path = args.base.resolve()
        official_path = args.official.resolve()
        if out in (base_path, official_path):
            raise BuildError("refusing to overwrite the base or official image")
        if out.exists() and out.stat().st_size == 0:
            raise BuildError(f"refusing to overwrite empty file {out}")

        key = load_key(args.key_file)
        rebuild_mod = load_rebuild()

        print("=" * 78)
        print("GX9 minimal package: revert program version word 0x0154 -> 0x0151")
        print("=" * 78)
        base_img, official_img, plains, official_plains, pre = check_base(base_path, official_path, key)
        print(f"base     : {base_path.name}  {len(base_img.data):,} B  sha256 {sha256(base_img.data)[:16]}...")
        print(f"official : {official_path.name}  {len(official_img.data):,} B  sha256 {sha256(official_img.data)[:16]}...")
        print(f"key      : sha256(fingerprint) {sha256(key)[:16]}... (value not shown)")

        blob, patched, (before, after) = build_minimal(base_img, plains, key, rebuild_mod)
        info = verify(blob, base_img.data, patched, plains, official_plains,
                      official_img.data, key)

        if args.unicorn:
            print("\nunicorn  : replaying the 4 stub branches on step2b and on minimal_4byte")
            uni = unicorn_check(plains, patched)
        else:
            uni = None

        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(blob)
        digest = sha256(blob)

        manifest = {
            "tool": "port/gx9/pkg/build_minimal.py",
            "mode": "minimal-variant",
            "artifact": out.name,
            "artifact_kind": "UPD container, UNSIGNED — offline verification artefact only",
            "signed": False,
            "flashable": False,
            "note": ("4 semantic bytes: 4-byte hook bl + 184 bytes inside official FF cavities; "
                     "the program version word is back to official 0x0151. The container header "
                     "version fields stay 0x0154 so a version-based UI prompt still sees an update."),
            "key_fingerprint": sha256(key),
            "base": {"path": str(args.base), "sha256": sha256(base_img.data),
                     "program_sha256": sha256(plains["program"])},
            "official": {"path": str(args.official), "sha256": OFFICIAL_SHA256,
                         "program_sha256": OFFICIAL_PROGRAM_SHA256},
            "version_word": {
                "runtime": f"0x{VERSION_VA:08X}",
                "program_offset": f"0x{VERSION_OFF:X}",
                "container_offset": f"0x{base_img.by_name('program').file_off + VERSION_OFF:X}",
                "before": before.hex(), "after": after.hex(),
            },
            "header": {"model": base_img.model, "record_count": base_img.record_count,
                       "build_rev": f"0x{base_img.build_rev:04X}",
                       "fw_version_bcd": f"0x{base_img.fw_version_bcd:04X}",
                       "signature": "all-zero (unsigned)"},
            "size": len(blob),
            "sha256": digest,
            "program_sha256": info["plains_sha256"]["program"],
            "flash_diff_vs_official": {
                "sections_differing": ["program"],
                "sections_equal": 35,
                "program_runs": info["program_diff"],
                "program_diff_bytes": info["program_diff_bytes"],
                "semantic_bytes": 4,
                "cavity_bytes": 184,
            },
            "container_diff_vs_step2b": info["container_diff_vs_step2b"],
            "signed_extent": info["signed_extent"],
            "sections": [{"index": s.index, "name": s.name, "size": s.size, "type": s.type,
                          "load_addr": f"0x{s.load_addr:x}", "sha256": s.sha256.hex()}
                         for s in info["img"].sections],
            "checks": [{"id": i, "name": n, "ok": o, "detail": d}
                       for i, (n, o, d) in enumerate(info["checks"], 1)],
            "unicorn": uni,
        }
        json_path = args.json or out.with_suffix(out.suffix + ".json")
        json_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

        print("\n" + "-" * 78)
        v = struct.unpack_from("<H", info["plains"]["program"], VERSION_OFF)[0]
        print(f"checks   : {len(info['checks'])} postconditions, all passed")
        print(f"flash    : 35/35 sections byte-identical to official 1.51; program = "
              f"{info['program_diff_bytes']} B in 3 runs (152 B stub + 32 B status + 4 B hook)")
        print(f"version  : program 0x03F60002 = 0x{v:04X} (official); "
              f"container header stays 0x{base_img.build_rev:04X}")
        print(f"written  : {out}")
        print(f"sha256   : {digest}")
        print(f"manifest : {json_path}")
        print("WARNING  : offline artefact only. Not signed, not tested on a camera, never flashed by this tool.")
        return 0
    except (BuildError, U.UpdError, OSError, ValueError) as exc:
        print(f"\nFAIL-CLOSED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
