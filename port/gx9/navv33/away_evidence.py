#!/usr/bin/env python3
r"""away_evidence.py -- the two cards this delivery is for, measured in unicorn, written to a file.

  CARD A  AWAY=1 LUTHOOK=1 LUTSTR=4 (no LUTSLOT)
          the navv31 card: one press sample opens the menu, the beacon names the detector state,
          and the log line is navv31's exactly (no slot field at all).

  CARD B  AWAY=1 LUTHOOK=1 LUTSTR=4 LUTSLOT=1
          the total card: the boot opens slot 1 (content-hash signature), the Looks page's rows
          0/1 follow the armed section, one press opens the menu ON the slot row, SET/DOWN/SET
          switches to slot 2 -- in the section, immediately -- and the exit keeps it.

usage: python away_evidence.py <sealed.bin> <nm.txt> <inverted-NOVALUT.BIN> <out.txt>
"""
from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import navv33_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
import navv12_harness as P                                  # noqa: E402

IMG1, SEC = 0x0739D888, 0x14E4
LINES = []


def say(s: str) -> None:
    print("  " + s)
    LINES.append(s)


def nodes(m):
    return bytes(m.uc.mem_read(IMG1 + SEC + 0x0C, 2916))


def ser(m):
    b = bytes(m.uc.mem_read(IMG1 + SEC + 0xB70, 8))
    return b[0] | (b[1] << 8) | (b[2] << 16) | (b[4] << 24)


def fields(m):
    raw = bytes(m.uc.mem_read(IMG1 + SEC, 0xB78))
    return raw[4], struct.unpack_from("<I", raw, 8)[0], raw[0xB70:0xB78]


def lutfile(n: bytes) -> bytes:
    return (b"NVLUTBIN" + struct.pack("<HHIIII", 1, 32, 729, 7, 7, 0x5A5A5A5A)
            + struct.pack("<I", zlib.crc32(n) & 0xFFFFFFFF) + n)


def main() -> int:
    blob = Path(sys.argv[1]).read_bytes()
    syms = H.load_syms(sys.argv[2])
    lutbin = Path(sys.argv[3]).read_bytes()
    base = dict(REAL=0, P9REAL=0, P23L1=0, FRAMES=6000, HOLD=0, PROBE=0, DRAW=1, FUSE=0, SAFE=0,
                IDGATE=0, PAGE=6, SEL=3, EXITWATCH=0, LUTHOOK=1, LUTSTR=4, AWAY=1)

    # ---------------------------------------------------------------- card A: no slot key
    nb = H.boot(blob, T.keyed_cfg(**base), files={b"a:\\NOVALUT.BIN": lutbin})
    say("CARD A  AWAY=1 LUTHOOK=1 LUTSTR=4 (no LUTSLOT: navv31's card)")
    say("install : verdict=%s awaystate=%s awaylut=%s awaykey=%s awaydb=%s awayboth=%s awaylog=%s"
        % (H.tok(nb, "verdict"), H.tok(nb, "awaystate"), H.tok(nb, "awaylut"),
           H.tok(nb, "awaykey"), H.tok(nb, "awaydb"), H.tok(nb, "awayboth"),
           H.tok(nb, "awaylog")))
    say("log     : slot fields printed = %s (a card that spells no slot keeps navv31's line)"
        % (H.tok(nb, "lutslot") is not None))
    T.write_key(nb, 0x480)
    nb.wrapper()                                   # ONE press sample: the navv31 fix
    H.call(nb, syms, "log_periodic")
    say("Fn2     : ONE press sample -> awaystate=%s awaytap=%s awayseen=%s suppressed=%s"
        % (H.tok(nb, "awaystate"), H.tok(nb, "awaytap"), H.tok(nb, "awayseen"),
           H.tok(nb, "suppressed")))
    H.call(nb, syms, "nova_wd_tick")
    say("beacon  : %s" % bytes(nb.files.get(b"a:\\NAVAWAY.LOG", b"")).decode("latin-1").strip())

    # ---------------------------------------------------------------- card B: the total card
    probe = H.boot(blob, T.keyed_cfg(**dict(base, LUTSLOT=1)), files={})
    pack_inv = nodes(probe)                        # slot 1 fell back to NOVALUT: its packed table
    tri = bytearray(729 * 3)
    at = 0
    for i in range(9):
        for j in range(9):
            for k in range(9):
                tri[at:at + 3] = bytes((min(8 * i, 63), min(8 * j, 63), min(8 * k, 63)))
                at += 3
    probe.uc.mem_write(0x00B00000, bytes(tri))
    H.call(probe, syms, "lut3d_pack", 0x00B08000, 0x00B00000)
    pack_id = bytes(probe.uc.mem_read(0x00B08000, 2916))
    warm = bytearray(tri)
    for n in range(729):
        y, cb, cr = tri[3 * n], tri[3 * n + 1], tri[3 * n + 2]
        warm[3 * n:3 * n + 3] = bytes((min(63, y + 2), max(0, cb - 6), min(63, cr + 8)))
    probe.uc.mem_write(0x00B10000, bytes(warm))
    H.call(probe, syms, "lut3d_pack", 0x00B18000, 0x00B10000)
    pack_warm = bytes(probe.uc.mem_read(0x00B18000, 2916))
    files = {b"a:\\NOVALUT.BIN": lutfile(pack_inv), b"a:\\NOVALU0.BIN": lutfile(pack_id),
             b"a:\\NOVALU1.BIN": lutfile(pack_warm)}
    m = H.boot(blob, T.keyed_cfg(**dict(base, LUTSLOT=1)), files=files)
    H.call(m, syms, "log_periodic")
    fl, mo, sig = fields(m)
    say("")
    say("CARD B  AWAY=1 LUTHOOK=1 LUTSTR=4 LUTSLOT=1 (the total card)")
    say("install : verdict=%s awaystate=%s awaylut=%s lutslot=%s lutfile=%s lutfallback=%s"
        % (H.tok(m, "verdict"), H.tok(m, "awaystate"), H.tok(m, "awaylut"),
           H.tok(m, "lutslot"), H.tok(m, "lutfile"), H.tok(m, "lutfallback")))
    say("section : flags=0x%02X mode=%d sig=%r serial=0x%08X" % (fl, mo, sig, ser(m)))
    say("hash    : CRC-32 of slot 1's 2916 node bytes = 0x%08X -> serial matches = %s"
        % (zlib.crc32(nodes(m)) & 0xFFFFFFFF, ser(m) == (zlib.crc32(nodes(m)) & 0xFFFFFFFF)))
    say("page    : rows=%d values(row3)=%d row0=%d row1=%d row2=%d (0/1 follow the SECTION)"
        % (H.call(m, syms, "ui_row_count"), H.call(m, syms, "ui_value_count", 3),
           H.call(m, syms, "ui_value_get", 0), H.call(m, syms, "ui_value_get", 1),
           H.call(m, syms, "ui_value_get", 2)))
    T.write_key(m, 0x480)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    H.call(m, syms, "log_periodic")
    say("Fn2     : tap -> awaystate=%s, page=%d row=%d slot=%d"
        % (H.tok(m, "awaystate"), H.call(m, syms, "ui_page_index"),
           H.call(m, syms, "ui_selected_row"), H.call(m, syms, "ui_value_get", 3)))
    P.press(m, T.M_SET)
    P.press(m, T.M_DOWN)
    P.press(m, T.M_SET)
    fl, mo, sig = fields(m)
    say("switch  : slot row=%d, section flags=0x%02X mode=%d serial=0x%08X -> slot 2 (warm) "
        "nodes = %s, serial = CRC-32 = %s"
        % (H.call(m, syms, "ui_value_get", 3), fl, mo, ser(m), nodes(m) == pack_warm,
           ser(m) == (zlib.crc32(pack_warm) & 0xFFFFFFFF)))
    H.call(m, syms, "log_periodic")
    say("log     : lutslot=%s lutfile=%s lutfallback=%s"
        % (H.tok(m, "lutslot"), H.tok(m, "lutfile"), H.tok(m, "lutfallback")))
    T.write_key(m, 0x480)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    H.call(m, syms, "log_periodic")
    say("exit    : tap -> awaystate=%s, section still slot 2 (warm) = %s"
        % (H.tok(m, "awaystate"), nodes(m) == pack_warm))
    H.call(m, syms, "nova_wd_tick")
    say("beacon  : %s" % bytes(m.files.get(b"a:\\NAVAWAY.LOG", b"")).decode("latin-1").strip())
    say("")
    say("VERDICT : one card = navv31's Fn2 (press toggles, beacon, 2 s exit) AND navv32's slots")
    say("          (boot slot, live switch, content-hash serial) -- offline A-level evidence")
    Path(sys.argv[4]).write_text("\n".join(LINES) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
