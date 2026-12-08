#!/usr/bin/env python3
"""fault_modes.py -- 把 12 步剧本里的某一个键"弄坏"，看看结束日志变成什么样。

为什么
------
判定表 §6 说"如果结束日志长这样，就说明哪个键没生效"。那句话必须是**跑出来的**，
不能是"我推的"。这个脚本对每种故障跑一遍同样的 12 步（只把某个掩码置 0，
等价于真机上那一键的位没被识别），打印 (pagesw, page, ui, edits, keys, cfg) 和卡上文件。

跑法（只读）:
    python out/flight-2026-12-08/fault_modes.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "port" / "gx9" / "novanav"))
import test_novanav_keys as T          # noqa: E402

DESKTOP = Path("C:/Users/Administrator/Desktop/GX9卡-联合测试")
PAY = (DESKTOP / "GX9LDR.BIN").read_bytes()
CFG = (DESKTOP / "NOVAHOLD.CFG").read_bytes()
LANG = (DESKTOP / "NOVALANG.BIN").read_bytes()
CARDPATH = b"a:" + b"\\" + b"NOVAUI.CFG"

M_SET, M_DOWN, M_LEFT, M_RIGHT, M_BACK = 0x1000, 0x10, 0x40, 0x20, 0x80
STEPS = [M_SET, M_DOWN, M_SET, M_LEFT, M_RIGHT, M_RIGHT, M_SET, M_DOWN, M_SET,
         M_RIGHT, M_RIGHT, M_BACK]


def cfg_with(**kw) -> bytes:
    out = []
    for line in CFG.decode("ascii").splitlines():
        k = line.split("=", 1)[0].strip() if "=" in line else ""
        out.append(f"{k}={kw[k]}" if k in kw else line)
    return ("\n".join(out) + "\n").encode("ascii")


def run(cfg: bytes):
    m = T.machine(PAY, cfg)
    for k in (b"a:" + b"\\" + b"NOVAHOLD.CFG", b"a:" + b"\\\\" + b"NOVAHOLD.CFG"):
        m.files[k] = bytearray(cfg)
    for k in (b"a:" + b"\\" + b"NOVALANG.BIN", b"a:" + b"\\\\" + b"NOVALANG.BIN"):
        m.files[k] = bytearray(LANG)
    T.write_key(m, 0)
    m.entry()
    for _ in range(3):
        m.wrapper()
    for mask in STEPS:
        T.write_key(m, 0)
        m.wrapper()
        T.write_key(m, mask)
        m.wrapper()
    T.write_key(m, 0)
    m.wrapper()
    log = m.log()
    ui = m.files.get(CARDPATH)
    return {
        "cfg": T.kv(log, "cfg"), "when": "final" if b"when=final" in log else "install",
        "verdict": T.kv(log, "verdict"), "pagesw": T.kv(log, "pagesw"),
        "page": T.kv(log, "page"), "ui": T.kv(log, "ui").strip() if T.kv(log, "ui") else "?",
        "edits": T.kv(log, "edits"), "keys": T.kv(log, "keys"),
        "file": (bytes(ui).decode("latin1").replace("\n", " ").strip() if ui else "—"),
        "egl": m.egl,
    }


def main() -> int:
    cases = [
        ("全部正常（预期表）", {}, None),
        ("← 没被识别 (KEY_PREV=0)", {"KEY_PREV": "0"}, None),
        ("→ 没被识别 (KEY_NEXT=0)", {"KEY_NEXT": "0"}, None),
        ("SET 没被识别 (KEY_SET=0)", {"KEY_SET": "0"}, None),
        ("↓ 没被识别 (KEY_DOWN=0)", {"KEY_DOWN": "0"}, None),
        ("Fn2+AE-LOCK 都没被识别 (KEY_BACK=0)", {"KEY_BACK": "0"}, None),
        ("CFG 被截断到 220 B", {}, "trunc"),
    ]
    print(f"{'case':<34} {'cfg':>4} {'when':>7} {'pagesw':>6} {'page':>4} {'ui':<14} {'edits':>5} {'keys':>4}  NOVAUI.CFG")
    print("-" * 128)
    for name, kw, special in cases:
        cfg = cfg_with(**kw) if kw else CFG
        if special == "trunc":
            cfg = CFG[:220]                       # 512 B 缓冲之外的另一类截断：最后几行没了
        r = run(cfg)
        print(f"{name:<34} {r['cfg']:>4} {r['when']:>7} {r['pagesw']:>6} {r['page']:>4} "
              f"{r['ui']:<14} {r['edits']:>5} {r['keys']:>4}  {r['file']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
