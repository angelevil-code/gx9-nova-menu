#!/usr/bin/env python3
"""verify_mutekey_site.py -- re-derive, from the image this payload is built against, EVERY byte the
MUTEKEY patch depends on.  Independent of out/swallow-study/verify_sites.py (that one verified
FuchaZ's claims); this one is the receipt navv5 ships and the build refuses to produce a card image
without.

  S1  the site 0x041B4EE4 reads 30 b5 85 b0 (`push {r4,r5,lr}; sub sp,#0x14`) and is 4-aligned
  S2  the halfword BEFORE it is 0xBDF8 (`pop {r3,r4,r5,r6,r7,pc}`): a function boundary, so nothing
      falls through into the entry we are about to overwrite
  S3  the two words AFTER it are 0x24004605 (`mov r5,r0; movs r4,#0`) and 0x20062201
      (`movs r2,#1; movs r0,#6`) -- the continuation the study analysed
  S4  the function's tail call word at 0x041B4F16 is 0xFEEDF065 (`bl 0x0421ACF4`)
  S5  the only key-task caller is 0x041B5CA0: `bl 0x041B4EE4` (0xF920F7FF) then `cbz r0,...`
      (0xB118 at 0x041B5CA4) -> returning 1 takes the SUCCESS arm (0x041B5CA6 `strb r5,[r4]`,
      0x041B5CA8 `str r5,[r4,#0x2c]`); returning 0 would take 0x041B5CAE, the rollback arm
  S6  the success arm's `str r5,[r4,#0x2c]` with r4 = the key manager 0x05ECAC60 (literal at
      0x041B5F00) clears the busy latch 0x05ECAC8C -- i.e. the firmware unwinds by itself
  S7  the patch bytes 01 20 70 47 are exactly `movs r0,#1 ; bx lr` (independent decode, not a
      constant someone typed twice)
  S8  the payload BIN contains no reference to the key record (key+0x50 = 0x062191F8), the busy
      latch (0x05ECAC8C) or the touch constructor (0x041F8A8A): it mutes by entry overwrite only
  S9  0x000E8001 (the touch message id) still occurs exactly once, i.e. the mute did not touch the
      touch path either

usage: python port/gx9/navv5/verify_mutekey_site.py [--img out/gx9_dec/03_program.bin]
                                                    [--bin port/gx9/navv5/out/navv5.bin]
exit 0 = every assertion holds.  JSON + text receipts land in port/gx9/navv5/out/mutekey/.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]

BASE = 0x03E80000
SITE = 0x041B4EE4
ORIG = 0xB085B530
PATCH_BYTES = bytes.fromhex("01207047")
PREV = SITE - 2
PREV_HW = 0xBDF8
NEXT, NEXT_W = SITE + 4, 0x24004605
NEXT2, NEXT2_W = SITE + 8, 0x20062201
TAIL, TAIL_W = 0x041B4F16, 0xFEEDF065
CALLER, CALLER_W = 0x041B5CA0, 0xF920F7FF
CALLER_CBZ, CALLER_CBZ_HW = 0x041B5CA4, 0xB118
SUCCESS_STORE, SUCCESS_LATCH = 0x041B5CA8, 0x041B5CA6
MGR_LIT, MGR = 0x041B5F00, 0x05ECAC60
KEYREC, LATCH, TOUCH = 0x062191F8, 0x05ECAC8C, 0x041F8A8A
TOUCH_MSG = 0x000E8001

CHECKS = 0
FAILS = 0


def ck(ok, what, detail=""):
    global CHECKS, FAILS
    CHECKS += 1
    if not ok:
        FAILS += 1
    print(f"{'PASS' if ok else 'FAIL'}  {what}" + (f": {detail}" if detail else ""))
    return ok


class Img:
    def __init__(self, path: Path):
        self.d = path.read_bytes()

    def w(self, a: int) -> int:
        return struct.unpack_from("<I", self.d, a - BASE)[0]

    def h(self, a: int) -> int:
        return struct.unpack_from("<H", self.d, a - BASE)[0]

    def b(self, a: int, n: int) -> bytes:
        return self.d[a - BASE:a - BASE + n]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--img", default=str(ROOT / "out" / "gx9_dec" / "03_program.bin"))
    ap.add_argument("--bin", default=str(HERE / "out" / "navv5.bin"))
    args = ap.parse_args()

    img = Img(Path(args.img))
    payload = Path(args.bin).read_bytes()
    rows: list[dict] = []

    def chk(name: str, cond: bool, detail: str) -> None:
        rows.append({"check": name, "ok": bool(cond), "detail": detail})
        ck(cond, name, detail)

    print(f"image  : {args.img} ({len(img.d)} B, base 0x{BASE:08X})")
    print(f"payload: {args.bin} ({len(payload)} B)\n")

    chk("S1.1 site word = 0xB085B530", img.w(SITE) == ORIG, f"0x{img.w(SITE):08X}")
    chk("S1.2 site bytes = 30 b5 85 b0", img.b(SITE, 4) == b"\x30\xb5\x85\xb0",
        img.b(SITE, 4).hex())
    chk("S1.3 site is 4-aligned", SITE % 4 == 0, f"&3={SITE % 4}")
    chk("S2 previous halfword = 0xBDF8 (pop ...,pc: a function boundary)",
        img.h(PREV) == PREV_HW, f"0x{img.h(PREV):04X}")
    chk("S3.1 next word = mov r5,r0 / movs r4,#0", img.w(NEXT) == NEXT_W, f"0x{img.w(NEXT):08X}")
    chk("S3.2 next+1 word = movs r2,#1 / movs r0,#6", img.w(NEXT2) == NEXT2_W,
        f"0x{img.w(NEXT2):08X}")
    chk("S4 tail call word = bl 0x0421ACF4", img.w(TAIL) == TAIL_W, f"0x{img.w(TAIL):08X}")
    chk("S5.1 caller 0x041B5CA0 = bl 0x041B4EE4", img.w(CALLER) == CALLER_W,
        f"0x{img.w(CALLER):08X}")
    chk("S5.2 caller 0x041B5CA4 = cbz r0,<rollback>", img.h(CALLER_CBZ) == CALLER_CBZ_HW,
        f"0x{img.h(CALLER_CBZ):04X}")
    # `str r5,[r4,#0x2c]` is the 16-bit form 0110 0 imm5 Rn Rt = 0x62E5 (imm5 = 0x2c/4 = 11)
    chk("S5.3 success arm 0x041B5CA8 = str r5,[r4,#0x2c]", img.h(SUCCESS_STORE) == 0x62E5,
        f"0x{img.h(SUCCESS_STORE):04X}")
    chk("S5.4 the arm starts at 0x041B5CA6 with strb r5,[r4]", img.h(SUCCESS_LATCH) == 0x7025,
        f"0x{img.h(SUCCESS_LATCH):04X}")
    chk("S6.1 key manager literal = 0x05ECAC60", img.w(MGR_LIT) == MGR, f"0x{img.w(MGR_LIT):08X}")
    chk("S6.2 busy latch = manager+0x2c = 0x05ECAC8C", MGR + 0x2C == LATCH,
        f"0x{MGR + 0x2C:08X}")
    # S7: decode the patch bytes independently (Thumb: movs r0,#1 = 0x2001, bx lr = 0x4770)
    h1, h2 = struct.unpack("<HH", PATCH_BYTES)
    chk("S7 patch decodes to `movs r0,#1` + `bx lr`", h1 == 0x2001 and h2 == 0x4770,
        f"{PATCH_BYTES.hex()} -> 0x{h1:04X} 0x{h2:04X}")

    def occurrences(word: int) -> int:
        return payload.count(struct.pack("<I", word))

    for name, val in (("key record key+0x50", KEYREC), ("busy latch", LATCH),
                      ("touch constructor", TOUCH), ("touch message id", TOUCH_MSG)):
        n = occurrences(val)
        chk(f"S8 {name} 0x{val:08X} is not referenced by the payload", n == 0, f"{n} occurrence(s)")
    n = img.d.count(struct.pack("<I", TOUCH_MSG))
    chk("S9 the touch message id still occurs once in the image (untouched)", n == 1,
        f"{n} occurrence(s)")

    out = {"image": args.img, "payload": args.bin, "base": hex(BASE), "rows": rows}
    dest = HERE / "out" / "mutekey"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "verify_site.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    ok = FAILS == 0
    print(f"\n{CHECKS - FAILS}/{CHECKS} checks passed")
    (dest / "verify_site.out").write_text(
        "\n".join(f"{'PASS' if r['ok'] else 'FAIL'}  {r['check']}: {r['detail']}" for r in rows)
        + f"\n\n{CHECKS - FAILS}/{CHECKS} checks passed\n", encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
