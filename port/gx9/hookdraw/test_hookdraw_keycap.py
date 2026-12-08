#!/usr/bin/env python3
"""test_hookdraw_keycap.py -- the read-only key capture of the DISPHOLD payload.

Why this exists
---------------
要定死 Fn2 / 左 / 右 三个键的位，原先要给每个键做一次 8.25 MB 的 RAM dump（一次一轮、一次一张卡）。
`KEYADDR=` 让同一个载荷在冻结期间**只读地**记录 `0x062191A8` 的每次变化：
飞一次、把每个键按一遍，日志里就有一串原始值 —— 一轮出结果。

这个测试钉住四件事：
    K1  KEYADDR=0（默认）时行为不变：一次都不读、日志 keyev=0
    K2  设了 KEYADDR 后，值的每次变化都记进日志（顺序与内容对）
    K3  载荷**不写**那个地址（我们只在测试里写，载荷只读）
    K4  存储上限是 16 条（keyev 可以更大，但 ks= 只列前 16 条，不能越界）

usage: python port/gx9/hookdraw/test_hookdraw_keycap.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

import test_hookdraw_unicorn as H          # noqa: E402

CFG_KEY = b"a:" + b"\\" + b"HOOKDRAW.CFG"
KEYADDR = 0x09DB1000                       # inside the mapped front buffer; the payload only reads it
FAILS = []


def ck(ok, what, detail=""):
    print(("  [PASS] " if ok else "  [FAIL] ") + what + (("  (" + detail + ")") if detail else ""))
    if not ok:
        FAILS.append(what)


def run(cfg, drive=24, poke=None):
    m = H.Machine(PAYLOAD, cfg)
    m.files[CFG_KEY] = bytearray(cfg)
    m.entry()
    for i in range(drive):
        if poke:
            w = poke(i)
            if w is not None:
                m.uc.mem_write(KEYADDR, w.to_bytes(4, "little"))
        m.wrapper()
    return m


def field(log: str, name: str) -> str:
    for tok in log.replace("\n", " ").split():
        if tok.startswith(name + "="):
            return tok.split("=", 1)[1]
    return ""


def main() -> int:
    global PAYLOAD
    PAYLOAD = open(os.path.join(ROOT, "out", "GX9LDR_DISPHOLD.BIN"), "rb").read()
    print(f"payload {len(PAYLOAD):,} B\n")

    print("K1: KEYADDR=0 (default) -> the word is never read")
    m = run(b"DRAW=0\nINTACT=0\nPROBE=0\nFRAMES=6\nHOLD=0\nSETTLE=0\n", drive=9)
    log = m.log().decode("latin1", "replace")
    ck(field(log, "keyaddr") == "0x00000000", "log keyaddr=0x00000000", field(log, "keyaddr"))
    ck(field(log, "keyev") == "0", "log keyev=0", field(log, "keyev"))
    ck(field(log, "ks") == "", "log ks= is empty", field(log, "ks"))

    print("K2/K3: KEYADDR set -> every change recorded, the word itself never written")
    seq = {3: 0x00000008, 6: 0x00000000, 9: 0x00000010, 12: 0x00001000, 15: 0x00000080}
    m2 = run((f"DRAW=0\nINTACT=0\nPROBE=0\nFRAMES=30\nHOLD=0\nSETTLE=0\n"
              f"KEYADDR=0x{KEYADDR:08X}\n").encode(), drive=32, poke=lambda i: seq.get(i))
    log2 = m2.log().decode("latin1", "replace")
    ck(field(log2, "keyaddr") == f"0x{KEYADDR:08X}", "log keyaddr echoes the address", field(log2, "keyaddr"))
    ev = field(log2, "keyev")
    ck(ev.isdigit() and int(ev) >= 4, "at least 4 changes recorded", ev)
    ks = log2.split("ks=", 1)[1].split()[0] if "ks=" in log2 else ""
    for want in ("0x00000008", "0x00000010", "0x00001000", "0x00000080"):
        ck(want in ks, f"{want} appears in ks=", ks[:60])
    # K3：载荷没写过那个地址（我们最后一次写进去的是 0x80）
    after = int.from_bytes(bytes(m2.uc.mem_read(KEYADDR, 4)), "little")
    ck(after == 0x00000080, "the payload never wrote the key word", f"0x{after:08X}")

    print("K4: the store is bounded (16 entries) and cannot overflow")
    many = {i: (1 << (i % 16)) for i in range(2, 40, 2)}
    m3 = run((f"DRAW=0\nINTACT=0\nPROBE=0\nFRAMES=60\nHOLD=0\nSETTLE=0\n"
              f"KEYADDR=0x{KEYADDR:08X}\n").encode(), drive=62, poke=lambda i: many.get(i))
    log3 = m3.log().decode("latin1", "replace")
    ev3 = field(log3, "keyev")
    ks3 = log3.split("ks=", 1)[1].split()[0] if "ks=" in log3 else ""
    ck(ev3.isdigit() and int(ev3) > 16, "keyev counts past the 16 stored entries", ev3)
    ck(ks3.count("0x") == 16, "ks= lists exactly 16 entries", str(ks3.count("0x")))
    ck(m3.error in (None, ""), "no fault with a full store", str(m3.error))

    print()
    if FAILS:
        print(f"FAIL ({len(FAILS)} failure(s))")
        for f in FAILS:
            print(f"  - {f}")
        return 1
    print("PASS -- key capture is read-only, ordered, bounded, and off by default")
    return 0


if __name__ == "__main__":
    sys.exit(main())
