#!/usr/bin/env python3
"""predict_flight.py -- 用 unicorn 跑真载荷，预演「联合飞行」的 12 步，把预期日志/文件先算出来。

为什么要有这个脚本
------------------
联合卡上桌面前，必须知道每一步该在**日志**里留下什么数字 —— 否则用户插一次卡回来，
我们只能看着日志猜"这是不是正常"。这个脚本用**同一份 NOVAHOLD.CFG**、**同一份载荷**、
**同一串按键（真机实测掩码）**在 unicorn 里跑完 12 步，打印：

    每步之后的活状态（页/模式/选中行/值/强调色，直接从 RAM 符号读，不是从日志猜）
    安装日志 / 结束日志的关键字段
    退出时写出的 a:\\NOVAUI.CFG 逐字节内容
    第二次插卡（带 NOVAUI.CFG）的启动状态 —— 持久化的机器可判据

跑法（只读，不改任何源码）:
    python out/flight-2026-12-08/predict_flight.py
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "port" / "gx9" / "novanav"))
import test_novanav_keys as T          # noqa: E402

H = T.H

# 预演用的就是**桌面上那个卡包**（拷到卡上的原文件），仓库里的 out/ 只作退路：
# 这样"我们离线算出来的预期值"和"用户插卡上机的那三个文件"是同一份字节。
DESKTOP = Path("C:/Users/Administrator/Desktop/GX9卡-联合测试")
if (DESKTOP / "GX9LDR.BIN").exists():
    SRC = DESKTOP
    PAY = (SRC / "GX9LDR.BIN").read_bytes()
    CFG = (SRC / "NOVAHOLD.CFG").read_bytes()
    LANG = (SRC / "NOVALANG.BIN").read_bytes()
    ORIGIN = "desktop package"
else:
    SRC = ROOT / "out"
    PAY = (SRC / "GX9LDR_NAVV3.BIN").read_bytes()
    CFG = (ROOT / "out" / "flight-2026-12-08" / "NOVAHOLD.CFG").read_bytes()
    LANG = (SRC / "cjk" / "NOVALANG.BIN").read_bytes()
    ORIGIN = "out/ (desktop package missing)"

M_SET, M_UP, M_DOWN, M_LEFT, M_RIGHT, M_BACK = 0x1000, 0x08, 0x10, 0x40, 0x20, 0x80
CARDPATH = b"a:" + b"\\" + b"NOVAUI.CFG"


def word(m, name: str) -> int:
    return struct.unpack("<i", m.rd(T.SYMS[name][0], 4))[0]


def new_machine(extra: dict | None = None):
    m = T.machine(PAY, CFG)
    for k in (b"a:" + b"\\" + b"NOVAHOLD.CFG", b"a:" + b"\\\\" + b"NOVAHOLD.CFG"):
        m.files[k] = bytearray(CFG)
    for k in (b"a:" + b"\\" + b"NOVALANG.BIN", b"a:" + b"\\\\" + b"NOVALANG.BIN"):
        m.files[k] = bytearray(LANG)
    for k, v in (extra or {}).items():
        m.files[k] = bytearray(v)
    T.write_key(m, 0)
    m.entry()
    for _ in range(3):
        m.wrapper()
    return m


def press(m, mask: int) -> None:
    T.write_key(m, 0)
    m.wrapper()
    T.write_key(m, mask)
    m.wrapper()


def release(m) -> None:
    T.write_key(m, 0)
    m.wrapper()


FIELDS = ["verdict", "cfg", "cfgfile", "composed", "rerenders", "intact", "rep_bands",
          "page", "pages", "fullpage", "pagesw", "scrolls", "keyreads", "redraws", "navbands",
          "ui", "rows", "sel", "fullsel", "fullval", "tw",
          "mode", "val", "edits", "editbands", "keys", "keybad",
          "m_prev", "m_next", "m_set", "m_back", "held_ms", "frames", "suppressed"]


def show(tag: str, log: bytes) -> None:
    print(f"\n--- {tag} ---")
    txt = log.decode("latin1", "replace")
    print(f"  1st line: {txt.split(chr(10))[0]}")
    pairs = []
    for f in FIELDS:
        v = T.kv(log, f)
        if v is not None:
            pairs.append(f"{f}={v}")
    for i in range(0, len(pairs), 5):
        print("  " + "  ".join(pairs[i:i + 5]))


def state(m) -> str:
    return (f"page={word(m,'ui_page')} mode={'EDIT' if word(m,'nav_mode') else 'NAV'}"
            f" sel={word(m,'ui_nav_sel')} row={word(m,'nav_edit_row')}"
            f" v_accent={word(m,'v_accent')} v_lang={word(m,'v_lang')}")


def main() -> int:
    rf = ROOT / "port" / "gx9" / "navv3" / "out" / "navanav.readelf.txt"
    if rf.exists():
        T.SYMS = T.load_syms(rf)
    nkeys = len([l for l in CFG.split(b"\n") if b"=" in l and not l.strip().startswith(b"#")])
    print(f"source  : {ORIGIN}  ({SRC})")
    print(f"payload : {len(PAY):,} B  sha256 {__import__('hashlib').sha256(PAY).hexdigest()[:16]}")
    print(f"cfg     : {len(CFG)} B / {nkeys} KEY=VALUE lines  sha256 {__import__('hashlib').sha256(CFG).hexdigest()[:16]}")
    print(f"lang    : {len(LANG):,} B  sha256 {__import__('hashlib').sha256(LANG).hexdigest()[:16]}")

    # ==================== 第一次插卡：12 步主剧本 ====================
    print("\n==================== insertion #1: the 12-step script ====================")
    m = new_machine()
    print(f"entry error: {m.error!r}")
    print(f"t0 state   : {state(m)}")
    show("install log (when=install)", m.log())

    steps = [
        ("1  SET   enter EDIT on Accent colour (SEL=3)", M_SET),
        ("2  DOWN  accent 0->1 (Lumix yellow -> Leica red)", M_DOWN),
        ("3  SET   confirm (store dirty)", M_SET),
        ("4  LEFT  page 0 -> 3 (wrap)", M_LEFT),
        ("5  RIGHT page 3 -> 0 (wrap)", M_RIGHT),
        ("6  RIGHT page 0 -> 1 Image Quality", M_RIGHT),
        ("7  SET   enter EDIT on Aspect Ratio", M_SET),
        ("8  DOWN  4:3 -> 3:2", M_DOWN),
        ("9  SET   confirm (page 1: memory only)", M_SET),
        ("10 RIGHT page 1 -> 2 Exposure", M_RIGHT),
        ("11 RIGHT page 2 -> 3 Focus", M_RIGHT),
        ("12 Fn2   BACK in NAV -> release + save", M_BACK),
    ]
    print(f"\n  {'step':<48} live state after the press")
    print(f"  {'':<48} {state(m)}")
    for label, mask in steps:
        press(m, mask)
        print(f"  {label:<48} {state(m)}")
    release(m)

    final = m.log()
    show("final log (when=final)", final)
    print(f"\n  egl={m.egl}  error={m.error!r}")
    ui = m.files.get(CARDPATH)
    if ui is None:
        print("  !! NO a:\\NOVAUI.CFG was written")
        return 1
    print(f"\n  written a:\\NOVAUI.CFG  ({len(ui)} B):")
    for line in bytes(ui).decode("latin1").splitlines():
        print(f"      {line}")

    # ==================== 第二次插卡：带 NOVAUI.CFG 重插（持久化） ====================
    print("\n==================== insertion #2: card re-inserted with NOVAUI.CFG ====================")
    m2 = new_machine({CARDPATH: bytes(ui)})
    print(f"entry error: {m2.error!r}")
    print(f"t0 state   : {state(m2)}")
    show("install log", m2.log())
    press(m2, M_BACK)
    release(m2)
    show("final log after Fn2 only", m2.log())
    print(f"  egl={m2.egl}")
    ui2 = m2.files.get(CARDPATH)
    print(f"  NOVAUI.CFG unchanged by a clean exit: {bytes(ui2) == bytes(ui)}")

    # ==================== 第三次插卡：什么都不按，等 HOLD 自动退出 ====================
    print("\n==================== insertion #3: hands off, HOLD=60000 expires ====================")
    m4 = new_machine({CARDPATH: bytes(ui)})
    print(f"t0 state   : {state(m4)}")
    before = bytes(m4.files.get(CARDPATH))
    m4.clock += 61000                 # the payload's p_ticks() reads this
    m4.wrapper()                      # one suppressed exchange past the deadline
    m4.wrapper()
    print(f"  egl={m4.egl}  error={m4.error!r}")
    show("final log after the timeout", m4.log())
    after = bytes(m4.files.get(CARDPATH))
    print(f"  NOVAUI.CFG untouched by the timeout exit (store was clean): {after == before}")

    # ==================== 改值态下的左右键到底翻不翻页 ====================
    print("\n==================== probe: LEFT/RIGHT while in EDIT ====================")
    m3 = new_machine()
    print(f"  start      : {state(m3)}")
    press(m3, M_SET)
    print(f"  after SET  : {state(m3)}")
    press(m3, M_RIGHT)
    print(f"  after RIGHT: {state(m3)}")
    press(m3, M_SET)          # confirm on the page we landed on
    print(f"  after SET  : {state(m3)}")
    release(m3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
