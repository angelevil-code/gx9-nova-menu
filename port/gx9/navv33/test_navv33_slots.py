#!/usr/bin/env python3
r"""test_navv32_slots.py -- navv32: LUTSLOT, measured on the real payload in unicorn.

WHAT IS PROVEN (README section 2, reports/navv32-2026-12-12.md)
  A  the module: the eight slot entry points exist and the flight boots them
  B  navv28's path is untouched when the card says nothing (no lutslot=/lutfile=/lutfallback=)
  C  all eight slots load their OWN file (default names slot 0 NOVALUT.BIN, 1..7 NOVALU0..6.BIN)
  D  the signature in slot mode is the CONTENT hash (CRC-32 of the 2916 node bytes): two tables
     that differ cannot keep the old section loaded
  E  a missing / short / corrupt slot file falls back to a:\NOVALUT.BIN, logs lutfallback=1, and
     the flight still installs and boots (no crash, no blank section)
  F  LUTNAME0..7 renames the slots; an invalid name is ignored (the default is used) and the
     payload never builds a path it did not validate
  G  the Looks page's "LUT slot" row: 8 values, the row shows the slot in force, SET->UP/DOWN->SET
     reloads IMMEDIATELY through the existing apply path -- section nodes and signature change
     without a reboot; a refused switch puts the row back
  H  LUTSTR + LUTSLOT: a slot switch keeps the strength rung (the mix is rebuilt on the new table);
     rung 4 = the card table byte for byte
  I  the release path is still the one path and is idempotent: after a slot switch, hold Fn2 2.1 s
     restores every site and the section mode, and a second lut3d_hook_release() is a no-op

usage: python port/gx9/navv32/test_navv32_slots.py \
           --bin port/gx9/navv32/out/navv32.sealed.bin --nm port/gx9/navv32/out/navanav.nm.txt
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(HERE))

import navv33_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
import navv12_harness as P                                  # noqa: E402   (P.press)
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_LR, UC_ARM_REG_SP  # noqa: E402

PASSES, FAILS = [], []
GROUPS = []

LUT_IMG0 = 0x0738D028
LUT_IMG1 = 0x0739D888
SEC_OFF = 0x14E4
NODE_OFF = 0x0C
SIG_OFF = 0xB70
NODES = 729
PACK_BYTES = 2916
LUT_APPLY = 0x0403E990
SITE_A = 0x0403F31E
SITE_A_ORIG = 0xFB37F7FF
SITE_B = 0x0403F7B6
SITE_B_ORIG = 0xB8EBF7FF
SCRATCH = 0x00B00000          # free payload-window RAM (the navv21 suite uses the same)
DEF = ["NOVALUT.BIN", "NOVALU0.BIN", "NOVALU1.BIN", "NOVALU2.BIN",
       "NOVALU3.BIN", "NOVALU4.BIN", "NOVALU5.BIN", "NOVALU6.BIN"]


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def group(name):
    GROUPS.append((name, len(PASSES), len(FAILS)))
    print("\n== %s" % name)


def gstat():
    """GROUPS[i] records the counts at the START of group i, so the work of group i-1 is the
    delta between GROUPS[i-1] and GROUPS[i] -- label the delta with the group it belongs to."""
    out, prev = [], (0, 0)
    for i, (name, p, f) in enumerate(GROUPS):
        label = GROUPS[i - 1][0] if i else "head"
        out.append("%s %d/%d" % (label, p - prev[0], f - prev[1]))
        prev = (p, f)
    out.append("%s %d/%d" % (GROUPS[-1][0] if GROUPS else "all",
                            len(PASSES) - prev[0], len(FAILS) - prev[1]))
    return "  ".join(out)


# --------------------------------------------------------------------------- tables and files
def identity729() -> bytes:
    out = bytearray(NODES * 3)
    at = 0
    for i in range(9):
        for j in range(9):
            for k in range(9):
                out[at + 0] = min(8 * i, 63)
                out[at + 1] = min(8 * j, 63)
                out[at + 2] = min(8 * k, 63)
                at += 3
    return bytes(out)


def invert729() -> bytes:
    src = identity729()
    out = bytearray(len(src))
    for n in range(NODES):
        out[3 * n + 0] = 63 - src[3 * n + 0]      # Y' = 63 - Y, chroma untouched
        out[3 * n + 1] = src[3 * n + 1]
        out[3 * n + 2] = src[3 * n + 2]
    return bytes(out)


def warm729() -> bytes:
    src = identity729()
    out = bytearray(len(src))
    for n in range(NODES):
        out[3 * n + 0] = min(63, src[3 * n + 0] + 2)   # a touch of lift
        out[3 * n + 1] = max(0, src[3 * n + 1] - 6)    # less blue
        out[3 * n + 2] = min(63, src[3 * n + 2] + 8)   # more red
    return bytes(out)


def seeded729(seed: int) -> bytes:
    """a deterministic asymmetric table: distinct per slot, and unlike identity/invert/warm."""
    out = bytearray(NODES * 3)
    s = seed & 0xFFFFFFFF
    at = 0
    for i in range(9):
        for j in range(9):
            for k in range(9):
                s = (s * 1103515245 + 12345) & 0xFFFFFFFF
                d = (s >> 19) & 0x1F
                out[at + 0] = max(0, min(63, 8 * i + (d - 16)))
                s = (s * 1103515245 + 12345) & 0xFFFFFFFF
                d = (s >> 19) & 0x1F
                out[at + 1] = max(0, min(63, 8 * j + (d - 16)))
                s = (s * 1103515245 + 12345) & 0xFFFFFFFF
                d = (s >> 19) & 0x1F
                out[at + 2] = max(0, min(63, 8 * k + (d - 16)))
                at += 3
    return bytes(out)


def lut_file(nodes: bytes, serial: int) -> bytes:
    if len(nodes) != PACK_BYTES:
        raise ValueError(len(nodes))
    hdr = b"NVLUTBIN" + struct.pack("<HHIIII", 1, 32, 729, 7, 7, serial & 0xFFFFFFFF)
    return hdr + struct.pack("<I", zlib.crc32(nodes) & 0xFFFFFFFF) + nodes


def cstr(m, addr: int) -> str:
    if not addr:
        return ""
    raw = bytes(m.uc.mem_read(addr, 32))
    return raw.split(b"\0", 1)[0].decode("latin-1")


# --------------------------------------------------------------------------- machine helpers
def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, PROBE=0, SETTLE=0, DRAW=1, INTACT=0, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0,
                EXITWATCH=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def boot(blob, syms, files, **kw):
    m = H.boot(blob, cfg_of(**kw), files={k: bytes(v) for k, v in files.items()})
    return m


def pack_payload(m, syms, table: bytes) -> bytes:
    """pack a 729x3 table with the PAYLOAD's own packer (no Python re-implementation)."""
    m.uc.mem_write(SCRATCH, table)
    H.call(m, syms, "lut3d_pack", SCRATCH + 0x8000, SCRATCH)
    return bytes(m.uc.mem_read(SCRATCH + 0x8000, PACK_BYTES))


def strength_pack(m, syms, card_packed: bytes, rung: int) -> bytes:
    """unpack -> lutc.c arithmetic (the payload's) -> pack: the table the engine must write."""
    m.uc.mem_write(SCRATCH + 0x10000, card_packed)
    H.call(m, syms, "lut3d_unpack", SCRATCH + 0x20000, SCRATCH + 0x10000)
    H.call(m, syms, "lut9_strength", SCRATCH + 0x20000, SCRATCH + 0x30000, rung * 25)
    H.call(m, syms, "lut3d_pack", SCRATCH + 0x40000, SCRATCH + 0x30000)
    return bytes(m.uc.mem_read(SCRATCH + 0x40000, PACK_BYTES))


def sec(m, img=LUT_IMG1):
    return bytes(m.uc.mem_read(img + SEC_OFF, 0xB78))


def nodes(m, img=LUT_IMG1):
    return bytes(m.uc.mem_read(img + SEC_OFF + NODE_OFF, PACK_BYTES))


def sig(m, img=LUT_IMG1):
    return bytes(m.uc.mem_read(img + SEC_OFF + SIG_OFF, 8))


def sig_serial(m, img=LUT_IMG1):
    s = sig(m, img)
    return s[0] | (s[1] << 8) | (s[2] << 16) | (s[4] << 24)


def fields(m, img=LUT_IMG1):
    raw = sec(m, img)
    return {"flags": raw[4], "value": struct.unpack_from("<H", raw, 6)[0],
            "mode": struct.unpack_from("<I", raw, 8)[0]}


def live(m, syms):
    H.call(m, syms, "log_periodic")
    return m


def tap(m):
    """one Fn2 tap = press + release (the away suite's own sequence)."""
    T.write_key(m, 0x80)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()


def hold(m, ms=2100):
    """navv33 (= navv31): the PRESS is the event, and the 2 s decision is a LEVEL decision.

    The press sample opens the menu (navv32 released only on the release sample and needed a
    second exchange), the level still being down after EXIT_HARD_MS is EXIT_HARD with navv22's
    notice, and the notice's own deadline is what finishes the release.
    """
    T.write_key(m, 0x80)
    m.wrapper()                                  # press edge -> the menu takes the screen
    m.clock += ms
    m.wrapper()                                  # still held -> EXIT_HARD + the notice
    m.clock += 2100
    m.wrapper()                                  # the notice deadline -> restore


def fire(m, site, sec_addr, lr_ret):
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP)
    uc.reg_write(UC_ARM_REG_R0, sec_addr)
    uc.reg_write(UC_ARM_REG_LR, lr_ret)
    uc.emu_start(site | 1, lr_ret & ~1, count=2_000_000)
    return uc.reg_read(UC_ARM_REG_PC)


def slot_file(m, syms):
    return cstr(m, H.call(m, syms, "lut3d_slot_file"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv32.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    inv = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()

    # ------------------------------------------------------------------ A the module
    group("A the module and the machine")
    for s in ("lut3d_slot", "lut3d_slot_set", "lut3d_slot_name", "lut3d_slot_config",
              "lut3d_slot_cfg", "lut3d_slot_fallback", "lut3d_slot_file", "lut3d_slot_serial",
              "lut3d_menu_apply", "lut3d_card_ok", "lut3d_strength", "lut3d_hook_release",
              "ui_value_get", "ui_value_count", "nav_page_row_preview"):
        ck(s in syms, "the payload exports %s" % s)
    ck(len(inv) == 2948, "the inverted test table is the 2948 B card file", len(inv))
    ck(inv[:8] == b"NVLUTBIN", "its magic is NVLUTBIN")
    inv_hdr_serial = struct.unpack_from("<I", inv, 24)[0]
    inv_crc = zlib.crc32(inv[32:]) & 0xFFFFFFFF
    ck(struct.unpack_from("<I", inv, 28)[0] == inv_crc, "its stored CRC matches its content")

    # pack every table through the payload once (the machine is reused as an oracle only)
    m0 = boot(blob, syms, {}, AWAY=1, LUTHOOK=0, LUTSTR=4)
    tables = {"inv": invert729(), "id": identity729(), "warm": warm729()}
    for n in range(5):
        tables["s%d" % n] = seeded729(0xA5A50000 + n * 0x101)
    packed = {k: pack_payload(m0, syms, v) for k, v in tables.items()}
    crcs = {k: zlib.crc32(v) & 0xFFFFFFFF for k, v in packed.items()}
    ck(len(set(packed[k] for k in packed)) == len(packed),
       "the test tables are pairwise different after packing", len(packed))
    ck(len(set(crcs.values())) == len(crcs), "and so are their content hashes",
       {k: hex(v) for k, v in crcs.items()})
    # the shipped inverted card must pack to the same bytes as our own builder
    ck(inv[32:] == packed["inv"], "the shipped NOVALUT.BIN is the payload packing of Y'=63-Y")

    # ------------------------------------------------------------------ B navv28's path
    group("B no LUTSLOT/LUTNAME = navv28's path (header serial, no new log token)")
    thin_file = lut_file(packed["inv"], inv_hdr_serial)
    m = boot(blob, syms, {b"a:\\NOVALUT.BIN": thin_file}, AWAY=1, LUTHOOK=1, LUTSTR=4)
    ck(m.error is None, "B: the flight booted", m.error or "")
    ck(H.tok(m, "verdict") == "HOOKED", "B: verdict=HOOKED", H.tok(m, "verdict"))
    ck(H.tok(m, "lutcard") == "1", "B: the card table is loaded", H.tok(m, "lutcard"))
    ck(H.tok(m, "lutslot") is None, "B: no lutslot= token", H.tok(m, "lutslot"))
    ck(H.tok(m, "lutfile") is None, "B: no lutfile= token", H.tok(m, "lutfile"))
    ck(H.tok(m, "lutfallback") is None, "B: no lutfallback= token", H.tok(m, "lutfallback"))
    ck(sig(m) == b"NVILTX3L", "B: the signature is the HEADER serial (navv28's bytes)", sig(m))
    ck(sig_serial(m) == inv_hdr_serial, "B: decoded serial = the file header's",
       hex(sig_serial(m)))
    ck(H.call(m, syms, "lut3d_slot") == 0, "B: the module reports slot 0")
    ck(H.call(m, syms, "lut3d_slot_cfg") == 0, "B: ... and says the card configured no slot")
    ck(H.call(m, syms, "lut3d_slot_fallback") == 0, "B: no fallback flag")
    ck(nodes(m) == packed["inv"], "B: the section holds the card table")

    # ------------------------------------------------------------------ C eight slots
    group("C eight slots, eight files, each loaded by name")
    all_files = {("a:\\" + DEF[n]).encode(): lut_file(packed[k], 0x1000 + n)
                 for n, k in enumerate(["inv", "id", "warm", "s0", "s1", "s2", "s3", "s4"])}
    slot_keys = ["inv", "id", "warm", "s0", "s1", "s2", "s3", "s4"]
    for n in range(8):
        m = boot(blob, syms, all_files, AWAY=1, LUTHOOK=1, LUTSTR=4, LUTSLOT=n)
        p = packed[slot_keys[n]]
        c = crcs[slot_keys[n]]
        ck(m.error is None, "C%d: booted without a fault" % n, m.error or "")
        ck(H.tok(m, "lutcard") == "1", "C%d: lutcard=1" % n)
        ck(H.tok(m, "lutslot") == str(n), "C%d: log lutslot=%d" % (n, n), H.tok(m, "lutslot"))
        ck(H.tok(m, "lutfile") == DEF[n], "C%d: log lutfile=%s" % (n, DEF[n]),
           H.tok(m, "lutfile"))
        ck(H.tok(m, "lutfallback") == "0", "C%d: no fallback" % n, H.tok(m, "lutfallback"))
        ck(nodes(m) == p, "C%d: the section holds slot %d's table" % (n, n))
        ck(nodes(m, LUT_IMG0) == p, "C%d: both known image slots were written" % n)
        ck(sig_serial(m) == c, "C%d: the signature is the CONTENT hash 0x%08X" % (n, c),
           "0x%08X" % sig_serial(m))
        ck(sig_serial(m, LUT_IMG0) == c, "C%d: kind0 carries the same serial" % n)
        ck(H.call(m, syms, "lut3d_slot") == n, "C%d: lut3d_slot()==%d" % (n, n))
        ck(slot_file(m, syms) == DEF[n], "C%d: lut3d_slot_file()==%s" % (n, DEF[n]),
           slot_file(m, syms))
        ck(H.call(m, syms, "lut3d_slot_serial") == c, "C%d: lut3d_slot_serial() matches" % n)
        ck(fields(m)["flags"] == 0x07 and fields(m)["mode"] == 7,
           "C%d: flags=0x07 mode=7" % n, "%d/%d" % (fields(m)["flags"], fields(m)["mode"]))

    # ------------------------------------------------------------------ D content hash
    group("D the signature is the content hash, not the header's stored serial")
    # give two different tables the SAME header serial: the loaded serials must still differ.
    same1 = lut_file(packed["id"], 0x5449564E)
    same2 = lut_file(packed["warm"], 0x5449564E)
    ck(struct.unpack_from("<I", same1, 24)[0] == struct.unpack_from("<I", same2, 24)[0],
       "D: the two files really carry the same header serial")
    m1 = boot(blob, syms, {b"a:\\NOVALUT.BIN": same1}, AWAY=1, LUTHOOK=1, LUTSTR=4, LUTSLOT=0)
    m2 = boot(blob, syms, {b"a:\\NOVALU0.BIN": same2}, AWAY=1, LUTHOOK=1, LUTSTR=4, LUTSLOT=1)
    ck(sig_serial(m1) != sig_serial(m2), "D: same header serial -> different content signatures",
       "0x%08X vs 0x%08X" % (sig_serial(m1), sig_serial(m2)))
    ck(sig_serial(m1) == crcs["id"] and sig_serial(m2) == crcs["warm"],
       "D: each signature equals its own table's CRC-32")
    ck(sig(m1) != sig(m2), "D: the 8 signature bytes differ (the firmware re-uploads)", sig(m1))
    # the same content in two slots -> the same serial (no needless re-upload)
    m3 = boot(blob, syms, {b"a:\\NOVALUT.BIN": same1}, AWAY=1, LUTHOOK=1, LUTSTR=4, LUTSLOT=0)
    ck(sig_serial(m3) == sig_serial(m1), "D: identical content in the slot -> identical serial")

    # ------------------------------------------------------------------ E fallback
    group("E a broken slot falls back to a:\\NOVALUT.BIN (lutfallback=1), never crashes")
    inv_file = lut_file(packed["inv"], inv_hdr_serial)
    inv_crc_serial = zlib.crc32(packed["inv"]) & 0xFFFFFFFF
    for n in range(1, 8):
        m = boot(blob, syms, {b"a:\\NOVALUT.BIN": inv_file}, AWAY=1, LUTHOOK=1, LUTSTR=4,
                 LUTSLOT=n)
        ck(m.error is None, "E%d: booted without a fault" % n, m.error or "")
        ck(H.tok(m, "lutcard") == "1", "E%d: lutcard=1 (the fallback worked)" % n)
        ck(H.tok(m, "lutslot") == str(n), "E%d: lutslot=%d stays the slot that was asked for"
           % (n, n), H.tok(m, "lutslot"))
        ck(H.tok(m, "lutfile") == "NOVALUT.BIN", "E%d: lutfile=NOVALUT.BIN" % n,
           H.tok(m, "lutfile"))
        ck(H.tok(m, "lutfallback") == "1", "E%d: lutfallback=1" % n, H.tok(m, "lutfallback"))
        ck(nodes(m) == packed["inv"], "E%d: the inverted fallback table is in the section" % n)
        ck(sig_serial(m) == inv_crc_serial, "E%d: the fallback is signed by ITS content hash" % n)
        ck(m.u32(SITE_A) != SITE_A_ORIG and m.u32(SITE_B) != SITE_B_ORIG,
           "E%d: the hook is still installed (a fallback is not a refusal)" % n)
        ck(H.tok(m, "verdict") == "HOOKED", "E%d: verdict=HOOKED" % n, H.tok(m, "verdict"))

    # short / corrupt / foreign files
    bad = {
        "short": inv_file[:100],
        "crc": inv_file[:28] + bytes([inv_file[28] ^ 0xFF]) + inv_file[29:],
        "magic": b"BOGUS123" + inv_file[8:],
        "zero": b"",
    }
    for name, data in bad.items():
        m = boot(blob, syms, {b"a:\\NOVALUT.BIN": inv_file, b"a:\\NOVALU1.BIN": data},
                 AWAY=1, LUTHOOK=1, LUTSTR=4, LUTSLOT=2)
        ck(H.tok(m, "lutcard") == "1" and H.tok(m, "lutfallback") == "1",
           "E-%s: a broken slot file falls back" % name,
           "%s/%s" % (H.tok(m, "lutcard"), H.tok(m, "lutfallback")))
        ck(nodes(m) == packed["inv"], "E-%s: the fallback table is loaded" % name)
        ck(m.error is None, "E-%s: no fault" % name, m.error or "")

    # nothing at all: no table is claimed, the hook still installs, the flight still boots
    m = boot(blob, syms, {}, AWAY=1, LUTHOOK=1, LUTSTR=4, LUTSLOT=5)
    ck(m.error is None, "E-none: booted without a LUT file", m.error or "")
    ck(H.tok(m, "lutcard") == "0", "E-none: lutcard=0", H.tok(m, "lutcard"))
    ck(H.tok(m, "lutcardwhy") == "0x67", "E-none: lutcardwhy=0x67 (file absent)",
       H.tok(m, "lutcardwhy"))
    ck(H.tok(m, "lutslot") == "5" and H.tok(m, "lutfile") == "NOVALUT.BIN",
       "E-none: the log still names the slot and the file it tried")
    ck(H.tok(m, "lutfallback") == "0",
       "E-none: lutfallback stays 0 -- there was no table to fall back TO (lutcardwhy says why)",
       H.tok(m, "lutfallback"))
    ck(H.tok(m, "verdict") == "HOOKED", "E-none: the hook installed anyway", H.tok(m, "verdict"))
    ck(fields(m)["flags"] == 0 and fields(m)["mode"] == 0,
       "E-none: no section was written", "%d/%d" % (fields(m)["flags"], fields(m)["mode"]))
    ck(m.u32(SITE_A) != SITE_A_ORIG, "E-none: the apply site is patched")

    # ------------------------------------------------------------------ F LUTNAME
    group("F LUTNAME0..7 renames the slots; a bad name is ignored")
    id_file = lut_file(packed["id"], 0x7777)
    m = boot(blob, syms, {b"a:\\IDENT.BIN": id_file}, AWAY=1, LUTHOOK=1, LUTSTR=4,
             LUTSLOT=0, LUTNAME0="IDENT.BIN")
    ck(H.tok(m, "lutfile") == "IDENT.BIN", "F: LUTNAME0=IDENT.BIN is opened",
       H.tok(m, "lutfile"))
    ck(nodes(m) == packed["id"], "F: the renamed file's table is loaded")
    ck(sig_serial(m) == crcs["id"], "F: signed by its content hash")
    ck(H.tok(m, "lutfallback") == "0", "F: no fallback")
    m = boot(blob, syms, {b"a:\\IDENT.BIN": id_file}, AWAY=1, LUTHOOK=1, LUTSTR=4,
             LUTSLOT=0, LUTNAME0="ident.bin")
    ck(H.tok(m, "lutfile") == "IDENT.BIN", "F: a lowercase name is upper-cased", H.tok(m, "lutfile"))
    ck(nodes(m) == packed["id"], "F: ... and still opens the file")
    # an invalid name is ignored: the slot keeps its default, and the card is still multi-LUT
    for badname in ("TOOLONGNAME.BIN", "NOEXT", "BAD\\PATH.BIN", "A.B.C", "X.BINN"):
        m = boot(blob, syms, {b"a:\\NOVALUT.BIN": inv_file}, AWAY=1, LUTHOOK=1, LUTSTR=4,
                 LUTSLOT=0, LUTNAME0=badname)
        ck(H.tok(m, "lutfile") == "NOVALUT.BIN",
           "F: invalid name %r is ignored -> the default is opened" % badname,
           H.tok(m, "lutfile"))
        ck(nodes(m) == packed["inv"], "F: ... and the default table is loaded", badname)
        ck(sig_serial(m) == inv_crc_serial,
           "F: ... with the content-hash serial (the card is still a slot card)", badname)
    # renaming a slot WITHOUT choosing a boot slot: the boot stays slot 0, the rename applies on
    # a menu switch to that slot
    m = boot(blob, syms, {b"a:\\NOVALUT.BIN": inv_file,
                          b"a:\\CUSTOM1.BIN": lut_file(packed["s0"], 0x9999)},
             AWAY=1, LUTHOOK=1, LUTSTR=4, LUTNAME1="CUSTOM1.BIN")
    ck(H.tok(m, "lutfile") == "NOVALUT.BIN", "F: LUTNAME1 alone boots slot 0's NOVALUT.BIN",
       H.tok(m, "lutfile"))
    ck(H.tok(m, "lutslot") == "0", "F: ... and lutslot=0")
    ck(sig_serial(m) == inv_crc_serial,
       "F: ... signed by the content hash (a renamed slot still makes this a slot card)")
    m = boot(blob, syms, {b"a:\\NOVALUT.BIN": inv_file,
                          b"a:\\CUSTOM1.BIN": lut_file(packed["s0"], 0x9999)},
             AWAY=1, LUTHOOK=1, LUTSTR=4, PAGE=6, SEL=3, LUTNAME1="CUSTOM1.BIN")
    tap(m)
    live(m, syms)
    P.press(m, T.M_SET)
    P.press(m, T.M_DOWN)
    P.press(m, T.M_SET)
    ck(H.call(m, syms, "ui_value_get", 3) == 1, "F: the menu moved to the renamed slot 1")
    live(m, syms)
    ck(H.tok(m, "lutfile") == "CUSTOM1.BIN", "F: the renamed file is opened", H.tok(m, "lutfile"))
    ck(nodes(m) == packed["s0"], "F: its table is in the section")
    ck(sig_serial(m) == crcs["s0"], "F: signed by its content hash")
    # LUTSLOT out of range is not a slot card at all: the payload rejects the value
    m = boot(blob, syms, {b"a:\\NOVALUT.BIN": inv_file}, AWAY=1, LUTHOOK=1, LUTSTR=4,
             LUTSLOT=8)
    ck(H.tok(m, "lutslot") is None and H.tok(m, "lutfile") is None,
       "F: LUTSLOT=8 is rejected by the parser (not a slot card)",
       "%s/%s" % (H.tok(m, "lutslot"), H.tok(m, "lutfile")))
    ck(sig_serial(m) == inv_hdr_serial, "F: ... so navv28's header serial is used",
       "0x%08X" % sig_serial(m))

    # ------------------------------------------------------------------ G the menu row
    group("G the Looks page's LUT slot row switches the table immediately")
    demo = {b"a:\\NOVALUT.BIN": lut_file(packed["inv"], 0x1111),
            b"a:\\NOVALU0.BIN": lut_file(packed["id"], 0x2222),
            b"a:\\NOVALU1.BIN": lut_file(packed["warm"], 0x3333)}
    m = boot(blob, syms, demo, AWAY=1, LUTHOOK=1, LUTSTR=4, LUTSLOT=0, PAGE=6, SEL=3)
    ck(H.call(m, syms, "ui_row_count") == 4, "G: the Looks page has four rows",
       H.call(m, syms, "ui_row_count"))
    ck(H.call(m, syms, "ui_value_count", 3) == 8, "G: the slot row has eight values")
    ck(H.call(m, syms, "ui_value_get", 3) == 0, "G: it opens on slot 0")
    ck(H.call(m, syms, "ui_value_count", 2) == 5, "G: the strength row is still there (5 values)")
    ck(H.call(m, syms, "nav_page_row_preview", 6, 3) == 0,
       "G: LUTHOOK=1 -> the slot row is NOT a preview")
    ck(nodes(m) == packed["inv"] and sig_serial(m) == crcs["inv"],
       "G: the section starts on slot 0's table")
    ck(H.tok(m, "awaystate") == "pass", "G: the card boots in pass-through", H.tok(m, "awaystate"))
    tap(m)
    live(m, syms)
    ck(H.tok(m, "awaystate") == "menu", "G: one Fn2 tap opens the menu",
       H.tok(m, "awaystate"))
    ck(H.call(m, syms, "ui_value_get", 0) == 1 and H.call(m, syms, "ui_value_get", 1) == 1,
       "G: the slot card's Looks page shows the ARMED state (On/Card), not navv28's stale OFF",
       "%d/%d" % (H.call(m, syms, "ui_value_get", 0), H.call(m, syms, "ui_value_get", 1)))
    ck(H.call(m, syms, "ui_page_index") == 6, "G: it opens on the Looks page")
    ck(H.call(m, syms, "ui_selected_row") == 3, "G: with the slot row selected")
    ck(H.call(m, syms, "ui_value_get", 3) == 0, "G: showing slot 0")
    # SET -> EDIT, DOWN -> slot 1, SET -> confirm
    P.press(m, T.M_SET)
    ck(H.call(m, syms, "ui_value_get", 3) == 0, "G: SET enters EDIT without changing the slot")
    P.press(m, T.M_DOWN)
    ck(H.call(m, syms, "ui_value_get", 3) == 1, "G: DOWN steps the row to slot 1")
    ck(nodes(m) == packed["inv"], "G: the section has NOT changed yet (not confirmed)")
    P.press(m, T.M_SET)
    ck(H.call(m, syms, "ui_value_get", 3) == 1, "G: the confirm keeps slot 1")
    ck(nodes(m) == packed["id"], "G: the identity table is in the section NOW (no reboot)")
    ck(sig_serial(m) == crcs["id"], "G: the signature is the identity table's content hash",
       "0x%08X" % sig_serial(m))
    live(m, syms)
    ck(H.tok(m, "lutslot") == "1" and H.tok(m, "lutfile") == "NOVALU0.BIN",
       "G: the log moved to slot 1 / NOVALU0.BIN",
       "%s/%s" % (H.tok(m, "lutslot"), H.tok(m, "lutfile")))
    ck(H.tok(m, "lutfallback") == "0", "G: no fallback", H.tok(m, "lutfallback"))
    ck(H.call(m, syms, "lut3d_slot") == 1, "G: the module's slot is 1")
    ck(fields(m)["flags"] == 0x07 and fields(m)["mode"] == 7, "G: the LUT is still switched on")
    # the relay, when the firmware applies, pushes the NEW table
    m.uc.mem_write(LUT_APPLY, b"\x70\x47")
    pc = fire(m, SITE_A, LUT_IMG1 + SEC_OFF, 0x0403F322)
    ck(pc == 0x0403F322, "G: firing the patched apply returns to 0x0403F322", hex(pc))
    ck(nodes(m) == packed["id"], "G: the relay wrote the switched table (not a stale one)")
    ck(H.call(m, syms, "lut3d_relay_writes") == 1, "G: one section write by the relay",
       H.call(m, syms, "lut3d_relay_writes"))
    # ... and on to slot 2 (warm)
    P.press(m, T.M_SET)
    P.press(m, T.M_DOWN)
    P.press(m, T.M_SET)
    ck(H.call(m, syms, "ui_value_get", 3) == 2, "G: the row moved to slot 2")
    ck(nodes(m) == packed["warm"], "G: the warm table is in the section")
    ck(sig_serial(m) == crcs["warm"], "G: with the warm table's content hash")
    # back to slot 0 with UP twice (the list wraps)
    P.press(m, T.M_SET)
    P.press(m, T.M_UP)
    P.press(m, T.M_UP)
    P.press(m, T.M_SET)
    ck(H.call(m, syms, "ui_value_get", 3) == 0, "G: UP twice from slot 2 lands on slot 0")
    ck(nodes(m) == packed["inv"], "G: the inverted table is back")
    ck(sig_serial(m) == crcs["inv"], "G: ... with its own content hash again")
    # a slot whose file is gone (slot 3 = NOVALU2.BIN is not on this card): the fallback is used
    # and the row stays where the operator put it
    P.press(m, T.M_SET)
    P.press(m, T.M_DOWN)
    P.press(m, T.M_DOWN)
    P.press(m, T.M_DOWN)
    P.press(m, T.M_SET)
    ck(H.call(m, syms, "ui_value_get", 3) == 3, "G: the row is now on slot 3 (missing file)")
    ck(nodes(m) == packed["inv"], "G: the fallback table is what the section carries")
    live(m, syms)
    ck(H.tok(m, "lutslot") == "3" and H.tok(m, "lutfile") == "NOVALUT.BIN"
       and H.tok(m, "lutfallback") == "1",
       "G: the log says slot 3 / NOVALUT.BIN / fallback=1",
       "%s/%s/%s" % (H.tok(m, "lutslot"), H.tok(m, "lutfile"), H.tok(m, "lutfallback")))
    ck(m.error is None, "G: the fallback did not fault the flight", m.error or "")

    # LUTHOOK=0: the row is a preview and a confirm writes nothing and reverts
    m2 = boot(blob, syms, demo, AWAY=1, LUTHOOK=0, LUTSTR=4, LUTSLOT=0, PAGE=6, SEL=3)
    ck(H.call(m2, syms, "nav_page_row_preview", 6, 3) == 1,
       "G: LUTHOOK=0 -> the slot row is a preview ('*')")
    before = sec(m2)
    P.press(m2, T.M_SET)
    P.press(m2, T.M_DOWN)
    P.press(m2, T.M_SET)
    ck(sec(m2) == before, "G: a preview confirm wrote no section byte")
    ck(H.call(m2, syms, "ui_value_get", 3) == 0, "G: the row went back to the slot in force")
    # LUTPROBE=1: same, by the probe's "must not write" rule
    m3 = boot(blob, syms, demo, AWAY=1, LUTPROBE=1, LUTHOOK=1, LUTSTR=4, LUTSLOT=0,
              PAGE=6, SEL=3)
    ck(H.call(m3, syms, "nav_page_row_preview", 6, 3) == 1,
       "G: LUTPROBE=1 keeps the slot row a preview")
    before = sec(m3)
    P.press(m3, T.M_SET)
    P.press(m3, T.M_DOWN)
    P.press(m3, T.M_SET)
    ck(sec(m3) == before, "G: the probe card wrote no section byte")
    ck(H.call(m3, syms, "ui_value_get", 3) == 0, "G: the probe's row went back too")

    # ------------------------------------------------------------------ H LUTSTR + LUTSLOT
    group("H LUTSTR + LUTSLOT: a switch keeps the strength rung")
    m = boot(blob, syms, demo, AWAY=1, LUTHOOK=1, LUTSTR=2, LUTSLOT=0, PAGE=6, SEL=3)
    want0 = strength_pack(m, syms, packed["inv"], 2)
    ck(nodes(m) == want0, "H: slot 0 at rung 2 is pack(lut9_strength(unpack(inv), 50))")
    ck(nodes(m) != packed["inv"], "H: ... and not the raw card table")
    ck(H.call(m, syms, "lut3d_strength") == 2, "H: the rung is 2")
    sets0 = H.call(m, syms, "lut3d_strength_sets")
    ck(sig_serial(m) == (crcs["inv"] & 0x00FFFFFF) | 0x4F000000,
       "H: the mixed table's serial carries the rung (0x4F...)",
       "0x%08X" % sig_serial(m))
    tap(m)
    P.press(m, T.M_SET)
    P.press(m, T.M_DOWN)
    P.press(m, T.M_SET)
    want1 = strength_pack(m, syms, packed["id"], 2)
    ck(H.call(m, syms, "ui_value_get", 3) == 1, "H: the menu moved to slot 1")
    ck(nodes(m) == want1, "H: the new table is mixed at the SAME rung 2")
    ck(want1 == packed["id"],
       "H: the identity table is a fixed point of the mix (pack(lut9_strength(id,50)) == id)")
    ck(H.call(m, syms, "lut3d_strength") == 2, "H: the engine still reports rung 2")
    ck(sig_serial(m) == (crcs["id"] & 0x00FFFFFF) | 0x4F000000,
       "H: the serial is the new content hash with the rung's top byte")
    live(m, syms)
    ck(H.tok(m, "lutstr") == "2" and H.tok(m, "lutstrp") == "50",
       "H: the log still says lutstr=2 lutstrp=50",
       "%s/%s" % (H.tok(m, "lutstr"), H.tok(m, "lutstrp")))
    ck(H.tok(m, "lutslot") == "1", "H: and lutslot=1", H.tok(m, "lutslot"))
    ck(b"a:\\NOVAUI.CFG" not in m.files,
       "H: a slot switch writes NO a:\\NOVAUI.CFG (the rung is the menu's to persist, not a switch)")
    ck(H.call(m, syms, "lut3d_strength_sets") == sets0,
       "H: no lut3d_strength_set() ran at the switch -- it rebuilds the mix, it does not change "
       "the rung", "%s -> %s" % (sets0, H.call(m, syms, "lut3d_strength_sets")))
    # a NON-identity table proves the mix really runs on the new table after a switch
    P.press(m, T.M_SET)
    P.press(m, T.M_DOWN)
    P.press(m, T.M_SET)
    want2 = strength_pack(m, syms, packed["warm"], 2)
    ck(H.call(m, syms, "ui_value_get", 3) == 2, "H: the menu moved on to slot 2 (warm)")
    ck(nodes(m) == want2, "H: the warm table is mixed at rung 2 as well")
    ck(nodes(m) != packed["warm"], "H: ... and it is NOT the raw warm table")
    ck(H.call(m, syms, "lut3d_strength") == 2, "H: the rung is STILL 2 after two switches")
    # rung 4 keeps the card table byte for byte (the LUTSTR=4 promise)
    m = boot(blob, syms, demo, AWAY=1, LUTHOOK=1, LUTSTR=4, LUTSLOT=1)
    ck(nodes(m) == packed["id"], "H: LUTSTR=4 + slot 1 = the file's table byte for byte")
    ck(sig_serial(m) == crcs["id"], "H: with the content-hash serial")
    # rung 0 is the identity mix: the LUT stays on but the pixels are unchanged
    m = boot(blob, syms, demo, AWAY=1, LUTHOOK=1, LUTSTR=0, LUTSLOT=2)
    id_packed = pack_payload(m, syms, identity729())
    ck(nodes(m) == id_packed, "H: LUTSTR=0 mixes to the identity table")
    ck(fields(m)["flags"] == 0x07 and fields(m)["mode"] == 7, "H: the LUT is still on")

    # ------------------------------------------------------------------ I the release path
    group("I the one release path, idempotent, after a slot switch")
    m = boot(blob, syms, demo, AWAY=1, LUTHOOK=1, LUTSTR=4, LUTSLOT=0, PAGE=6, SEL=3)
    tap(m)
    P.press(m, T.M_SET)
    P.press(m, T.M_DOWN)
    P.press(m, T.M_SET)
    ck(H.call(m, syms, "ui_value_get", 3) == 1 and nodes(m) == packed["id"],
       "I: the table was switched before the release")
    tap(m)                                      # back to pass-through
    live(m, syms)
    ck(H.tok(m, "awaystate") == "pass", "I: the second tap is back in pass-through",
       H.tok(m, "awaystate"))
    hold(m, 2100)
    live(m, syms)
    ck(H.tok(m, "exit") == "hard" and H.tok(m, "released") == "1",
       "I: holding Fn2 releases through the one path",
       "%s/%s" % (H.tok(m, "exit"), H.tok(m, "released")))
    ck(H.tok(m, "restore") == "ok", "I: restore=ok", H.tok(m, "restore"))
    ck(m.u32(SITE_A) == SITE_A_ORIG and m.u32(SITE_B) == SITE_B_ORIG,
       "I: both apply sites are back to the analysed words")
    ck(fields(m)["flags"] == 0 and fields(m)["mode"] == 0,
       "I: the section is back to the captured standard state")
    ck(H.call(m, syms, "lut3d_hook_active") == 0, "I: the hook reports inactive")
    ck(H.call(m, syms, "lut3d_hook_rel") == 0, "I: lutrel=OK", H.call(m, syms, "lut3d_hook_rel"))
    s_after = sec(m)
    r2 = H.call(m, syms, "lut3d_hook_release")
    ck(r2 == 0x73, "I: a SECOND release is LUT_REL_NONE (0x73)", hex(r2))
    ck(sec(m) == s_after, "I: ... and writes nothing")
    ck(m.u32(SITE_A) == SITE_A_ORIG, "I: ... and the site is still the original")
    ck(H.tok(m, "verdict") == "HOOKED-THEN-RELEASED", "I: the log says the flight was released",
       H.tok(m, "verdict"))
    # the slot module can still be asked after the release without touching a section
    ck(H.call(m, syms, "lut3d_slot") == 1, "I: the module remembers the slot (1)")
    ck(H.call(m, syms, "lut3d_slot_set", 2) == 0, "I: a slot load after the release still works")
    ck(sec(m) == s_after, "I: ... and still writes no section (the LUT is off)")

    # ------------------------------------------------------------------ summary
    print("\nSUMMARY passes=%d fails=%d" % (len(PASSES), len(FAILS)))
    print("groups: " + gstat())
    if FAILS:
        for w, d in FAILS[:30]:
            print("  FAILED:", w, d)
        print("FAIL")
        return 1
    if len(PASSES) < 260:
        print("FAIL -- only %d assertions (the delivery requires >= 260)" % len(PASSES))
        return 1
    print("PASS -- %d assertions: the eight slots load their own file, the signature is the "
          "content hash, a broken slot falls back, LUTNAME renames, the menu row switches the "
          "live section immediately, LUTSTR survives the switch, and the release path is still "
          "one idempotent path." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
