#!/usr/bin/env python3
"""srv_ram.py -- read-only RAM reader for the Panasonic GX9 service interface.

Built *on top of* the existing, already verified `port/gx9/usb_read.py`
(it is imported, never modified).  This script adds only what a RAM-read
verification needs:

  * the link/runtime -> service address conversion, applied in one place
  * a fixed probe table (program head, loader stub + loader_status, hook site,
    version word, public key, Photo-Style table, payload base, fuse record,
    mode gate) with an expected value for each
  * `--receipt`: offline re-audit of the 2026-12-06 hardware capture
    (`out/bench/*/blk_*.bin`) against the decrypted firmware
  * a dry run that prints the exact frames it would send

Opcodes it can build: 0x5C (absolute 1 KiB block read) and 0x9B (absolute
halfword read).  It cannot build 0x9C (write) or 0x70 (freezes a real body);
`usb_read.assert_read_only()` is called on every frame immediately before the
bulk OUT, so a bug here still cannot put a write frame on the wire.

Address views (this is the whole point of 0x9B/0x5C being "absolute"):

    file offset  = link - 0x03E80000          (program component only)
    link/runtime = the address the firmware computes, e.g. 0x03E9F100
    service      = link + 0x80000000,          e.g. 0x83E9F100

0x5C/0x9B take the *service* address: the handler dereferences the 32-bit
operand directly, with no translation, no range check and no alignment check
(postboot5 0x053FB2F2 / 0x053FB4E0, disassembled in NOTES.md section 3).
A link address is not "off by a constant" that the handler corrects -- it is a
different address in the same space, and whether it is mapped there is unproven
(if it is not, the body faults).  So it is refused unless --allow-link-view is
given, and never recommended.

Usage
-----
    python private/servicemode/scripts/srv_ram.py --plan            # offline
    python private/servicemode/scripts/srv_ram.py --selftest        # offline
    python private/servicemode/scripts/srv_ram.py --receipt out/bench/20261206T224959
    python private/servicemode/scripts/srv_ram.py --modes           # USB enumerate only
    python private/servicemode/scripts/srv_ram.py --run --phases core,w9b,low --send
    python private/servicemode/scripts/srv_ram.py --run --phases gate --send   # last, optional

Phases (run in this order, stop after any surprise):
    core  inside the program image; every expected value is exact
    w9b   0x9B halfword reads, each cross-checked against a core block
    low   payload base + fuse record, below the program image
    gate  the 0x05ECE76C mode gate -- only page here with no proven read yet

Exit codes: 0 all probes as expected / 1 one or more probes unexpected /
2 refused or transport problem / 3 nothing sent (dry run).
"""
from __future__ import annotations

import argparse
import datetime
import glob
import hashlib
import importlib.util
import json
import os
import re
import struct
import sys

SERVICE_BASE = 0x80000000
SERVICE_END = 0xC0000000          # 1 GiB DDR window, same bound usb_read.py uses
PROGRAM_BASE = 0x03E80000
PROGRAM_LEN = 0x970000

# 0x38's stored-bank selector path is a known dead end on this body (status 03)
# and is deliberately absent from this tool.

PANASONIC_PIDS = {
    0x2370: "SERVICE interface (vendor bulk)  <-- the only mode that answers 0x5C/0x9B",
    0x2372: "mass-storage class (card reader mode)",
    0x2382: "PTP / WPD camera mode",
}


# --------------------------------------------------------------------- probes
class Probe:
    __slots__ = ("group", "name", "kind", "service", "expect", "note")

    def __init__(self, group, name, kind, service, expect=None, note=""):
        self.group = group
        self.name = name
        self.kind = kind          # "block" (0x5C) or "word" (0x9B)
        self.service = service
        self.expect = expect or {}
        self.note = note

    @property
    def link(self):
        return self.service - SERVICE_BASE


# Order inside each group is deliberately safest-first: a failure stops the
# group, and the groups themselves are ordered by how much is already proven.
PROBES = [
    # --- group "core": inside the program image, we have read these on the
    # real body on 2026-12-06 (out/bench/20261206T224959).  Expected values are
    # exact, so a wrong mapping cannot pass.
    Probe("core", "prog_head", "block", 0x83E80000,
          {"prog": (0x000000, 0x400), "why": "ARM reset stub `74 f0 9f e5`; patched bytes live elsewhere"},
          "program[0:0x400], byte-exact against the decrypted 1.51 image"),
    Probe("core", "loader", "block", 0x83E9F000,
          {"loader": True, "status": 0x100, "why": "stub 288 B + loader_status at +0x100"},
          "1.54 flash: 288 B stub == out/loader_gx9.bin, official image here is all 0xFF"),
    Probe("core", "hook", "block", 0x8407D000,
          {"hook": 0x30, "why": "bl 0x03E9F000 encoded 21 f6 e6 ff"},
          "differs from the official image by exactly 4 bytes at +0x30"),
    Probe("core", "version", "block", 0x83F60000,
          {"ver": 0x02, "want": (0x0154, 0x0151, 0x0153), "why": "0x0154 = our 1.54, 0x0151 = stock 1.51"},
          "the version halfword sits at +2 of this block"),
    Probe("core", "pubkey", "block", 0x84622800,
          {"prog": (0x7A2800, 0x400), "pubkey_off": 0x3AA,
           "pubkey_sha256": "9f1c0f68e2bad2b265fae5b36d625bf9bc0a9e6c49302542fa4a1815730829d1"},
          "64 B P-256 point at +0x3AA == program+0x7A2BAA"),
    Probe("core", "style", "block", 0x84684800,
          {"prog": (0x804800, 0x400), "why": "Photo-Style data block starts at +0x146"},
          "same block contains 0x04684946 (the style table head)"),

    # --- group "w9b": does 0x9B really read RAM?  Each of these can be checked
    # against a block read from the same run, so no value has to be assumed.
    Probe("w9b", "w_version", "word", 0x83F60002, {"from_block": "version"},
          "must equal version block[2:4]"),
    Probe("w9b", "w_hook", "word", 0x8407D030, {"want": 0xF621},
          "first halfword of the hook `bl`, must equal hook block[0x30:0x32]"),
    Probe("w9b", "w_style", "word", 0x84684946, {"want": 0x0000},
          "style table head; 0x0000 = plausible (table starts with zeros)"),
    # --- group "gate": the only page in this table that no proven read has
    # covered yet.  Run it last: a wrong guess costs one battery pull, not data.
    Probe("gate", "w_mode", "word", 0x85ECE76C, {"range": (0, 0x1000)},
          "mode gate the firmware uses to decide whether to re-upload a look; "
          "the page is mapped for the firmware itself, the physical alias is the open question"),

    # --- group "low": outside every component image we have personally read,
    # but inside the window lfr captured on a GX9 (0x80000000..0x83E84000).
    Probe("low", "payload", "block", 0x80A13000, {"magic": b"GXLD", "size_off": 0x04},
          "payload base; GXLD magic only when a card payload was loaded this boot"),
    Probe("low", "fuse", "block", 0x80B2F000, {"magic": b"NVF1"},
          "navv49+ fuse record (magic NVF1); zeros if the card payload is older"),
]

GROUPS = ("core", "w9b", "low", "gate")


# ------------------------------------------------------------------ utilities
def workspace_root() -> str:
    here = os.path.abspath(__file__)
    for _ in range(6):
        here = os.path.dirname(here)
        if os.path.isdir(os.path.join(here, "port", "gx9")):
            return here
    return os.getcwd()


ROOT = workspace_root()
PLAINTEXT = os.path.join(ROOT, "out", "gx9_dec", "03_program.bin")
LOADER = os.path.join(ROOT, "out", "loader_gx9.bin")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_usb_read(explicit: str | None):
    path = explicit or os.path.join(ROOT, "port", "gx9", "usb_read.py")
    if not os.path.exists(path):
        raise SystemExit(f"usb_read.py not found: {path}\n  pass --usb-read PATH")
    spec = importlib.util.spec_from_file_location("gx9_usb_read", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def plaintext() -> bytes | None:
    if os.path.exists(PLAINTEXT):
        with open(PLAINTEXT, "rb") as f:
            return f.read()
    return None


def service_of_link(link: int) -> int:
    return link + SERVICE_BASE


def check_service_addr(addr: int, allow_link: bool) -> None:
    if addr == 0x40000000:
        raise SystemExit("REFUSED: 0x40000000 froze a real body (lfr field report)")
    if not (SERVICE_BASE <= addr < SERVICE_END):
        if not allow_link:
            raise SystemExit(
                f"REFUSED: {addr:#010x} is not a service address.\n"
                f"  0x5C/0x9B dereference the operand directly; a link address would hit a\n"
                f"  different memory (or fault the body).  Service = link + 0x80000000\n"
                f"  -> {addr + SERVICE_BASE:#010x}.  Re-run with the service address.")
        if addr == 0 or addr % 2:
            raise SystemExit(f"REFUSED: {addr:#010x} is not a usable link-view address")
    if addr % 2:
        raise SystemExit(f"REFUSED: {addr:#010x} is odd; 0x9B/0x5C read 16-bit cells")


def build_frame(usb_read, probe: Probe, allow_link: bool) -> bytes:
    check_service_addr(probe.service, allow_link)
    if probe.kind == "block":
        if probe.service % 1024:
            raise SystemExit(f"REFUSED: block address {probe.service:#010x} is not 1024-aligned")
        return usb_read.build_block_read(probe.service)
    return usb_read.build_absolute_halfword_read(probe.service)


class RefusedReply(RuntimeError):
    """The body answered, but with the error form (opcode 0x01) instead of data."""


def send_block(usb_read, dev, addr: int) -> bytes:
    frame = usb_read.build_block_read(addr)
    usb_read.assert_read_only(frame)
    reply = usb_read.exchange(dev, frame)
    problems = usb_read.validate_block_reply(reply)
    if problems:
        raise RuntimeError("block reply invalid: " + "; ".join(problems))
    return reply[4:4 + usb_read.BLOCK_DATA_LEN]


def send_word(usb_read, dev, addr: int) -> int:
    frame = usb_read.build_absolute_halfword_read(addr)
    usb_read.assert_read_only(frame)
    reply = usb_read.exchange(dev, frame)
    if len(reply) == 16 and reply[3] == 0x01:
        # 0x9B answers 01 <status> when the byte at 0x089B86D0 is non-zero.
        # That is a refusal, not a broken transport: report it and keep going.
        raise RefusedReply(
            f"camera refused: reply opcode 0x01, status byte {reply[4]:#04x} "
            f"(service-flag gate at 0x089B86D0 -- see NOTES section 3.2)")
    problems, value = usb_read.validate_short_reply(reply)
    if problems:
        raise RuntimeError("word reply invalid: " + "; ".join(problems))
    return value


# -------------------------------------------------------------------- expect
def expected_for(probe: Probe, img: bytes | None) -> dict:
    """Resolve a probe's expected value into something printable/comparable."""
    e = dict(probe.expect)
    if "prog" in e and img is not None:
        off, n = e["prog"]
        chunk = img[off:off + n]
        e["sha256"] = sha256(chunk)
        e["bytes"] = chunk
    if e.get("loader") and os.path.exists(LOADER):
        with open(LOADER, "rb") as f:
            e["loader_bytes"] = f.read()
    if e.get("pubkey_sha256") and "bytes" in e:
        off = e.get("pubkey_off", 0)
        e["pubkey_actual"] = sha256(e["bytes"][off:off + 64])
    return e


def judge_block(probe: Probe, data: bytes, exp: dict) -> tuple[str, list[str]]:
    notes = []
    ok = True
    checked = False
    if "sha256" in exp:
        checked = True
        got = sha256(data)
        same = got == exp["sha256"]
        notes.append(f"sha256 {'MATCH' if same else 'DIFF'} {got[:16]} (expect {exp['sha256'][:16]})")
        if not same and "bytes" in exp:
            expb = exp["bytes"]
            diff = [i for i in range(min(len(data), len(expb))) if data[i] != expb[i]]
            notes.append(f"{len(diff)} differing byte(s), first: " +
                         ", ".join(f"+{d:#05x}" for d in diff[:8]))
        ok &= same
    if exp.get("loader"):
        checked = True
        ldr = exp.get("loader_bytes")
        if ldr:
            same = data[:len(ldr)] == ldr
            notes.append(f"stub {len(ldr)} B {'== out/loader_gx9.bin' if same else '!= out/loader_gx9.bin'}")
            ok &= same
    if "status" in exp:
        off = exp["status"]
        words = struct.unpack("<4I", data[off:off + 16])
        notes.append("loader_status open_rc=%#x bytes_read=%#x ret=%#x tries=%#x" % words)
        if exp.get("payload_size") is not None:
            same = words[1] == exp["payload_size"]
            notes.append(f"bytes_read {'==' if same else '!='} payload size {exp['payload_size']}")
            ok &= same
    if "hook" in exp:
        checked = True
        off = exp["hook"]
        raw = data[off:off + 4]
        notes.append(f"hook bytes {raw.hex()}")
        try:
            import capstone
            md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
            ins = next(md.disasm(raw, 0x0407D030), None)
            if ins is not None and ins.mnemonic in ("bl", "b.w"):
                notes.append(f"decodes as {ins.mnemonic} {ins.op_str}")
                same = ins.op_str == "#0x3e9f000"
                ok &= same
                notes.append("branch target " + ("OK" if same else "UNEXPECTED (stub missing?)"))
            else:
                notes.append("not a bl -> stub missing, or the body still runs the official 1.51 image")
                ok = False
        except ImportError:
            same = raw == bytes([0x21, 0xF6, 0xE6, 0xFF])
            notes.append("capstone missing; byte compare " + ("OK" if same else "DIFF"))
            ok &= same
    if "ver" in exp:
        checked = True
        off = exp["ver"]
        val = struct.unpack("<H", data[off:off + 2])[0]
        want = exp.get("want") or ()
        notes.append(f"version 0x{val:04x}" + (f" (known: {', '.join(hex(w) for w in want)})" if want else ""))
        if want:
            ok &= val in want
    if "magic" in exp:
        got = data[:len(exp["magic"])]
        same = got == exp["magic"]
        empty = all(b == 0 for b in data) or all(b == 0xFF for b in data)
        notes.append(f"magic {got!r} ({'MATCH' if same else 'absent'})")
        if same:
            checked = True
            if exp.get("size_off") is not None:
                size = struct.unpack("<I", data[exp["size_off"]:exp["size_off"] + 4])[0]
                notes.append(f"payload size field {size} ({size:#x})")
        elif empty:
            # a valid read of empty RAM is an observation, not a failure
            notes.append("block is empty (all 0x00/0xFF) -> nothing loaded here this boot")
            return "EMPTY", notes
        else:
            notes.append("block is neither the expected structure nor empty")
            return "NO-MAGIC", notes
    if all(b == 0 for b in data):
        notes.append("block is entirely zero")
    elif all(b == 0xFF for b in data):
        notes.append("block is entirely 0xFF")
    if not checked:
        return "UNKNOWN", notes + ["no expectation for this probe (missing plaintext?)"]
    return ("OK" if ok else "UNEXPECTED"), notes


def judge_word(probe: Probe, value: int, exp: dict, blocks: dict) -> tuple[str, list[str]]:
    notes = [f"value 0x{value:04x}"]
    important = False
    if "from_block" in exp:
        blk = blocks.get(exp["from_block"])
        if blk is None:
            notes.append("no reference block this run; cannot cross-check")
            return "UNKNOWN", notes
        ref_off = 0x02
        ref = struct.unpack("<H", blk[ref_off:ref_off + 2])[0]
        same = ref == value
        notes.append(f"block[{ref_off:#04x}] = 0x{ref:04x} -> {'MATCH' if same else 'DIFF'}")
        important = True
        return ("OK" if same else "UNEXPECTED"), notes
    if "want" in exp:
        same = value == exp["want"]
        notes.append(f"expect 0x{exp['want']:04x} -> {'MATCH' if same else 'DIFF'}")
        return ("OK" if same else "UNEXPECTED"), notes
    if "range" in exp:
        lo, hi = exp["range"]
        same = lo <= value <= hi
        notes.append(f"plausibility range {lo:#x}..{hi:#x} -> {'plausible' if same else 'implausible'}")
        return ("OK" if same else "UNEXPECTED"), notes
    return ("UNKNOWN" if not important else "OK"), notes


# ---------------------------------------------------------------- commands
def cmd_plan(_args) -> int:
    img = plaintext()
    print("srv_ram -- probe plan (offline; nothing is sent)\n")
    print(f"  workspace : {ROOT}")
    print(f"  plaintext : {PLAINTEXT} ({'present' if img else 'MISSING - expected values degrade to UNKNOWN'})")
    print(f"  usb_read  : {os.path.join(ROOT, 'port', 'gx9', 'usb_read.py')}\n")
    for group in GROUPS:
        print(f"[{group}]")
        for p in PROBES:
            if p.group != group:
                continue
            exp = expected_for(p, img)
            op = "0x5C block" if p.kind == "block" else "0x9B word "
            print(f"  {p.name:<12} {op}  service {p.service:#010x}  (link {p.link:#010x})")
            if p.note:
                print(f"  {'':<12} {p.note}")
            if "sha256" in exp:
                print(f"  {'':<12} expected sha256 {exp['sha256']}")
            if "want" in exp and isinstance(exp["want"], int):
                print(f"  {'':<12} expected value  {exp['want']:#06x}")
    print("\nrule: link -> service is +0x80000000; never pass a link address to 0x5C/0x9B.")
    return 0


def cmd_selftest(args) -> int:
    usb_read = load_usb_read(args.usb_read)
    failures = []

    def check(cond, label):
        print(("  PASS  " if cond else "  FAIL  ") + label)
        if not cond:
            failures.append(label)

    print("srv_ram --selftest (offline, no USB access)")
    img = plaintext()

    # 1. every block frame is 1030 B, correct header, checksum, target
    for p in PROBES:
        frame = build_frame(usb_read, p, allow_link=False)
        usb_read.assert_read_only(frame)
        if p.kind == "block":
            check(len(frame) == 1030 and frame[3] == 0x5C, f"{p.name}: 1030 B class-1 frame")
            check(int.from_bytes(frame[8:12], "little") == p.service + 1024,
                  f"{p.name}: window start..start+1024")
        else:
            check(len(frame) == 16 and frame[3] == 0x9B, f"{p.name}: 16 B class-8 frame")
        check(usb_read.target_address(frame) == p.service, f"{p.name}: operand is the service address")
        check(frame[-2] == usb_read.frame_checksum(frame), f"{p.name}: checksum")

    # 2. the tool cannot build a write, and the transport gate rejects one
    for name, frame in (("0x9c", bytes([0x08, 0x00, 0xFF, 0x9C] + [0] * 12)),
                        ("0x70", bytes([0x08, 0x00, 0xFF, 0x70] + [0] * 12))):
        try:
            usb_read.assert_read_only(frame)
            check(False, f"{name} refused by usb_read")
        except SystemExit:
            check(True, f"{name} refused by usb_read")

    # 3. a link address must be refused by *this* script
    p = Probe("x", "link_probe", "block", 0x03E80000)
    try:
        build_frame(usb_read, p, allow_link=False)
        check(False, "link address refused before sending")
    except SystemExit:
        check(True, "link address refused before sending")

    # 4. address arithmetic against the published table
    check(service_of_link(0x03E9F100) == 0x83E9F100, "loader_status 0x03E9F100 -> 0x83E9F100")
    check(service_of_link(0x00A13000) == 0x80A13000, "payload 0x00A13000 -> 0x80A13000")
    check(service_of_link(0x00B2F000) == 0x80B2F000, "fuse record 0x00B2F000 -> 0x80B2F000")
    check(service_of_link(0x05ECE76C) == 0x85ECE76C, "mode gate 0x05ECE76C -> 0x85ECE76C")
    check(0x04A13000 - 0x047F0000 < 0x440000,
          "0x04A13000 falls inside postboot1 (0x047F0000..0x04C30000), not the payload")

    # 5. expected values, when the plaintext is available
    if img is None:
        print("  SKIP  firmware plaintext missing; expected-value checks skipped")
    else:
        exp = expected_for(PROBES[0], img)
        check(exp["sha256"] == sha256(img[0:0x400]), "program head expectation computed")
        check(img[0:4] == bytes.fromhex("74f09fe5"), "program[0:4] is `74 f0 9f e5` (ldr pc,[pc,#0x74])")
        check(set(img[0x1F000:0x1F120]) == {0xFF}, "official 1.51 stub slot is all 0xFF")
        check(img[0x1FD030:0x1FD034] == bytes.fromhex("fff75dfc"), "official hook bytes are `ff f7 5d fc`")
        check(struct.unpack("<H", img[0xE0002:0xE0004])[0] == 0x0151, "official version is 0x0151")
        pk = expected_for(PROBES[4], img)
        check(pk["pubkey_actual"] == pk["pubkey_sha256"], "P-256 point at +0x2AA has the published sha256")
        ty = expected_for(PROBES[5], img)
        check(ty["sha256"] == sha256(img[0x804800:0x804C00]), "style block expectation computed")
        check(img[0x804946:0x80494E] == bytes(8), "style table head is 8 zero bytes")

    print("\n%d failure(s)" % len(failures))
    return 0 if not failures else 1


def cmd_receipt(args) -> int:
    """Offline audit of a bench_preflight run: proves the +0x80000000 mapping."""
    img = plaintext()
    if img is None:
        raise SystemExit("need out/gx9_dec/03_program.bin for the receipt audit")
    files = sorted(glob.glob(os.path.join(args.receipt, "blk_*.bin")))
    if not files:
        raise SystemExit(f"no blk_*.bin under {args.receipt}")
    print(f"srv_ram --receipt {args.receipt}\n")
    bad = 0
    for path in files:
        m = re.search(r"blk_(.+?)_0x([0-9A-Fa-f]+)\.bin$", os.path.basename(path))
        if not m:
            continue
        name, addr = m.group(1), int(m.group(2), 16)
        data = open(path, "rb").read()
        if len(data) != 1024:
            print(f"  {name:<8} {addr:#010x}: {len(data)} B -- not a 1 KiB block")
            bad += 1
            continue
        link = addr - SERVICE_BASE if addr >= SERVICE_BASE else addr
        within = PROGRAM_BASE <= link < PROGRAM_BASE + PROGRAM_LEN
        if not within:
            print(f"  {name:<8} {addr:#010x} (link {link:#010x}): outside the program image, nothing to compare")
            continue
        ref = img[link - PROGRAM_BASE:link - PROGRAM_BASE + 1024]
        diff = [i for i in range(1024) if data[i] != ref[i]]
        head = "identical to the decrypted image" if not diff else \
               f"{len(diff)} byte(s) differ, first at +" + ", ".join(f"{d:#05x}" for d in diff[:8])
        print(f"  {name:<8} {addr:#010x}: {head}")
        if diff in ([0x30, 0x31, 0x32, 0x33],):
            got = data[0x30:0x34].hex()
            print(f"  {'':<8} {'':<10}  +0x30..0x33 = {got}  (hook patch expected 21f6e6ff)")
            bad += 0 if got == "21f6e6ff" else 1
        if name == "loader":
            ldr = open(LOADER, "rb").read() if os.path.exists(LOADER) else b""
            same = data[:len(ldr)] == ldr
            print(f"  {'':<8} {'':<10}  first 288 B {'== out/loader_gx9.bin' if same else '!= out/loader_gx9.bin'}; "
                  f"official image there is all 0xFF -> {'LIVE RAM' if same else 'unexpected'}")
            bad += 0 if same else 1
        if name == "ver":
            val = struct.unpack("<H", data[2:4])[0]
            print(f"  {'':<8} {'':<10}  version 0x{val:04x} (official 0x0151)")
            bad += 0 if val != 0x0151 else 1
        if name == "policy":
            val = struct.unpack("<H", data[0x1A:0x1C])[0]
            print(f"  {'':<8} {'':<10}  policy halfword 0x{val:04x} (0x0000 = not bypassed)")
    print("\nverdict: " + ("mapping + live-RAM reads CONFIRMED by this capture"
                           if not bad else f"{bad} anomaly(ies)"))
    return 0 if not bad else 1


def cmd_modes(args) -> int:
    usb_read = load_usb_read(args.usb_read)
    try:
        import usb.core
        import libusb_package
    except ImportError:
        raise SystemExit("pip install pyusb libusb-package")
    backend = libusb_package.get_libusb1_backend()
    seen = False
    for d in usb.core.find(find_all=True, backend=backend):
        if d.idVendor != usb_read.VID:
            continue
        seen = True
        print(f"  {d.idVendor:#06x}:{d.idProduct:#06x}  {PANASONIC_PIDS.get(d.idProduct, 'unknown PID')}")
    if not seen:
        print("  no Panasonic USB device at all (camera off, cable, or normal-mode driver hidden from libusb)")
        return 1
    return 0


def cmd_read(args) -> int:
    usb_read = load_usb_read(args.usb_read)
    probe = next((p for p in PROBES if p.name == args.read), None)
    if probe is None:
        addr = int(args.read, 0)
        if not args.word and addr % 1024:
            block = addr & ~0x3FF
            print(f"note  : {addr:#010x} is not 1 KiB-aligned -> block {block:#010x}, target at +{addr - block:#x}")
            addr = block
        probe = Probe("adhoc", "adhoc", "word" if args.word else "block", addr)
    if args.word:
        probe.kind = "word"
    frame = build_frame(usb_read, probe, args.allow_link_view)
    print(f"frame : {probe.kind} read at service {probe.service:#010x} "
          f"(link {probe.link:#010x}), {len(frame)} B, op {frame[3]:#04x}")
    print(f"        head {frame[:16].hex()}  checksum {frame[-2]:#04x}")
    if not args.send:
        print("dry run: nothing sent (add --send)")
        return 3
    dev = usb_read.open_camera()
    if probe.kind == "block":
        data = send_block(usb_read, dev, probe.service)
        print(f"sha256 {sha256(data)}  head {data[:16].hex()}")
        if args.out_dir:
            os.makedirs(args.out_dir, exist_ok=True)
            path = os.path.join(args.out_dir, f"blk_{probe.name}_{probe.service:#010x}.bin")
            open(path, "wb").write(data)
            print(f"wrote {path}")
    else:
        print(f"value {send_word(usb_read, dev, probe.service):#06x}")
    return 0


def cmd_run(args) -> int:
    usb_read = load_usb_read(args.usb_read)
    groups = [g.strip() for g in args.phases.split(",") if g.strip()]
    unknown = [g for g in groups if g not in GROUPS]
    if unknown:
        raise SystemExit(f"unknown phase(s) {unknown}; choose from {GROUPS}")
    img = plaintext()
    stamp = datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
    out_dir = args.out_dir or os.path.join(ROOT, "private", "servicemode", "out", stamp)

    todo = [p for g in groups for p in PROBES if p.group == g]
    print(f"srv_ram --run  phases={','.join(groups)}  probes={len(todo)}  out={out_dir}")
    for p in todo:
        frame = build_frame(usb_read, p, args.allow_link_view)
        print(f"  {p.name:<12} {p.kind:<5} {p.service:#010x}  frame {len(frame)} B ok")
    if not args.send:
        print("dry run: nothing sent (add --send)")
        return 3

    os.makedirs(out_dir, exist_ok=True)
    dev = usb_read.open_camera()
    results, blocks = [], {}
    rc = 0
    for p in todo:
        exp = expected_for(p, img)
        try:
            if p.kind == "block":
                data = send_block(usb_read, dev, p.service)
                path = os.path.join(out_dir, f"blk_{p.name}_{p.service:#010x}.bin")
                open(path, "wb").write(data)
                blocks[p.name] = data
                status, notes = judge_block(p, data, exp)
            else:
                value = send_word(usb_read, dev, p.service)
                status, notes = judge_word(p, value, exp, blocks)
        except RefusedReply as exc:
            print(f"  {p.name:<12} REFUSED    {exc}")
            results.append({"probe": p.name, "service": p.service, "status": "REFUSED",
                            "notes": [str(exc)]})
            rc = max(rc, 1)
            continue                                     # the body is alive: try the next one
        except Exception as exc:                        # noqa: BLE001 - report, never retry
            print(f"  {p.name:<12} FAILED: {exc}")
            results.append({"probe": p.name, "service": p.service, "status": "FAILED",
                            "notes": [str(exc)]})
            rc = 2
            break                                        # stop the phase on any transport error
        print(f"  {p.name:<12} {status:<10} " + " | ".join(notes))
        results.append({"probe": p.name, "service": p.service, "status": status, "notes": notes})
        if status == "UNEXPECTED":
            rc = max(rc, 1)

    report = {
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "readonly": True,
        "phases": groups,
        "service_window": [SERVICE_BASE, SERVICE_END],
        "results": results,
    }
    with open(os.path.join(out_dir, "srv_ram.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    print(f"\nreport: {os.path.join(out_dir, 'srv_ram.json')}")
    return rc


# ---------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="print the probe plan (offline)")
    mode.add_argument("--selftest", action="store_true", help="offline frame/expectation checks")
    mode.add_argument("--receipt", metavar="DIR", help="offline audit of a bench_preflight capture")
    mode.add_argument("--modes", action="store_true", help="enumerate 04da PIDs (no reads)")
    mode.add_argument("--read", metavar="NAME|ADDR", help="one probe or one address")
    mode.add_argument("--run", action="store_true", help="run the ordered probe sequence")
    ap.add_argument("--word", action="store_true", help="with --read ADDR: use 0x9B instead of 0x5C")
    ap.add_argument("--phases", default="core", help="--run phases, default 'core'; e.g. core,w9b,low")
    ap.add_argument("--send", action="store_true", help="actually talk to the camera")
    ap.add_argument("--out-dir", default=None, help="where blocks/json are written")
    ap.add_argument("--usb-read", default=None, help="explicit path to port/gx9/usb_read.py")
    ap.add_argument("--allow-link-view", action="store_true",
                    help="allow an address below 0x80000000 (NOT recommended; unproven, may fault)")
    args = ap.parse_args(argv)

    if args.plan:
        return cmd_plan(args)
    if args.selftest:
        return cmd_selftest(args)
    if args.receipt:
        return cmd_receipt(args)
    if args.modes:
        return cmd_modes(args)
    if args.read:
        return cmd_read(args)
    return cmd_run(args)


if __name__ == "__main__":
    sys.exit(main())
