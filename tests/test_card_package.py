#!/usr/bin/env python3
"""test_card_package.py -- 用桌面上**真实的卡包内容**在 unicorn 里跑一遍。

为什么需要它
------------
`navv2` / `navv3` 的构建门禁用的都是**测试自己的 CFG**（`T.cfgtxt(...)`），
而桌面上那个卡包是手工拼的：GX9LDR.BIN + NOVAHOLD.CFG + NOVALANG.BIN。
两者之间没有任何自动化检查 —— 一个拼错的键名、一个漏拷的语言包、一个不对的字节数，
都会直到真机上才发现，而真机每轮要用户插一次卡。

这个脚本把**桌面卡包本身**当成输入：
    读三个文件 → 用卡上的 CFG/语言包跑载荷 → 断言日志里出现预期字段
所以"包能跑"变成一条本地断言，而不是一次真机往返。

用法:
    python tests/test_card_package.py                     # 检查所有已知卡包
    python tests/test_card_package.py --dir "C:/.../GX9卡-v3多页"
"""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "port" / "gx9" / "novanav"))
import test_novanav_keys as T          # noqa: E402

H = T.H
DESKTOP = Path(os.path.expanduser("~")) / "Desktop"

# 桌面卡包 -> 期望（哪个产物、应该出现哪些日志字段）
PACKAGES = [
    ("GX9卡-编辑+保存", "out/GX9LDR_NAVV2.BIN",
     ("verdict=HOOKED", "composed=1", "mode=", "edits=", "keyaddr=0x062191A8")),
    ("GX9卡-v3多页", "out/GX9LDR_NAVV3.BIN",
     ("verdict=HOOKED", "composed=1", "page=", "pages=", "mode=", "edits=")),
    # 翻页试验包：同载荷、只把 KEY_PREV/KEY_NEXT 设成**预测的**左右键掩码
    ("GX9卡-v3翻页试验", "out/GX9LDR_NAVV3.BIN",
     ("verdict=HOOKED", "composed=1", "page=", "pages=", "m_prev=0x00000040", "m_next=0x00000020")),
]

FAILED: list[str] = []


def ck(ok, what, detail=""):
    print(f"  {'[PASS]' if ok else '[FAIL]'} {what}  {detail}")
    if not ok:
        FAILED.append(what)


def locate(dirname: str) -> Path:
    """卡包在桌面根或 GX9卡-归档 下都算（老卡被有意归档，回归仍要能跑）。"""
    for cand in (DESKTOP / dirname, DESKTOP / "GX9卡-归档" / dirname):
        if cand.is_dir():
            return cand
    return DESKTOP / dirname


def one(dirname: str, expect_bin: str, fields) -> None:
    d = locate(dirname)
    print(f"\n=== {dirname}")
    if not d.is_dir():
        ck(False, "卡包目录存在", str(d))
        return
    payload = (d / "GX9LDR.BIN").read_bytes()
    cfg = (d / "NOVAHOLD.CFG").read_bytes() if (d / "NOVAHOLD.CFG").exists() else b""
    pack = (d / "NOVALANG.BIN").read_bytes() if (d / "NOVALANG.BIN").exists() else b""

    # 1) 载荷与 out/ 里的产物逐字节相同
    want = (ROOT / expect_bin).read_bytes()
    ck(payload == want, f"GX9LDR.BIN == {expect_bin}",
       f"{len(payload):,} B" if payload == want else f"{len(payload):,} vs {len(want):,}")

    # 2) 语言包在 LANG_MAX 之内（超了整块拒载、界面变英文）
    ck(len(pack) <= 65536, "NOVALANG.BIN <= LANG_MAX 65,536", f"{len(pack):,} B")

    # 3) CFG 至少有一行 KEY=VALUE，且 KEYADDR 指向实测地址
    keys = [ln for ln in cfg.split(b"\n") if b"=" in ln and not ln.strip().startswith(b"#")]
    ck(len(keys) >= 8, "CFG 至少 8 个键", f"{len(keys)} 个")
    # the payload reads the CFG into a FIXED 512 B buffer and silently truncates beyond it --
    # a longer file means the last keys (KEYADDR among them) are never parsed and the menu goes
    # non-interactive with no error anywhere.  That is exactly how a comment broke this once.
    ck(len(cfg) < 512, "CFG < 512 B（载荷缓冲上限，超了会静默截断）", f"{len(cfg)} B")

    # 4) 用卡上的内容真的跑一遍
    m = T.machine(payload, cfg)
    m.files[b"a:" + b"\\" + b"NOVAHOLD.CFG"] = bytearray(cfg)
    m.files[b"a:" + b"\\\\" + b"NOVAHOLD.CFG"] = bytearray(cfg)
    if pack:
        m.files[b"a:" + b"\\" + b"NOVALANG.BIN"] = bytearray(pack)
        m.files[b"a:" + b"\\\\" + b"NOVALANG.BIN"] = bytearray(pack)
    T.write_key(m, 0)
    m.entry()
    for _ in range(9):
        m.wrapper()
    log = bytes(m.log()).decode("latin1", "replace")
    ck(m.error in (None, ""), "载荷运行无异常", str(m.error))
    for f in fields:
        ck(f in log, f"日志含 {f}")
    # 5) 退出键：卡包把 KEY_BACK 设成 0x480 = Fn2(0x80，推断) | AE-LOCK(0x400，实测)。
    #    解码是 press & mask，所以两个键都能退出；AE-LOCK 的位是真机量过的，
    #    这就是"Fn2 的位万一错了也不至于出不来"的保证。必须都不误触发 SET。
    for name, mask, want in (("Fn2", 0x80, True), ("AE-LOCK", 0x400, True),
                             ("MENU/SET", 0x1000, False)):
        m2 = T.machine(payload, cfg)
        m2.files[b"a:" + b"\\" + b"NOVAHOLD.CFG"] = bytearray(cfg)
        T.write_key(m2, 0)
        m2.entry()
        for _ in range(3):
            m2.wrapper()
        e0 = m2.egl
        T.write_key(m2, 0)
        m2.wrapper()
        T.write_key(m2, mask)
        m2.wrapper()
        ck((m2.egl > e0) == want, f"{name} {'能' if want else '不能'}退出（KEY_BACK=0x480）",
           f"egl {e0}->{m2.egl}")

    # 6) 端到端：**用卡上这个 CFG** 改一个值再退出，卡上必须出现 NOVAUI.CFG。
    #    前面 4) 只证明"能启动"，这一条证明"照 怎么用.txt 做真能存"。
    m4 = T.machine(payload, cfg)
    m4.files[b"a:" + b"\\" + b"NOVAHOLD.CFG"] = bytearray(cfg)
    if pack:
        m4.files[b"a:" + b"\\" + b"NOVALANG.BIN"] = bytearray(pack)
    T.write_key(m4, 0)
    m4.entry()
    for _ in range(3):
        m4.wrapper()

    def press(mm, mask):
        T.write_key(mm, 0)
        mm.wrapper()
        T.write_key(mm, mask)
        mm.wrapper()

    press(m4, 0x1000)      # SET: enter EDIT on the selected row
    press(m4, 0x10)        # DOWN: change the value
    press(m4, 0x1000)      # SET: confirm
    press(m4, 0x80)        # Fn2: BACK -> release, which must save first
    saved = m4.files.get(b"a:" + b"\\" + b"NOVAUI.CFG")
    ck(m4.egl >= 1, "改值后 Fn2 能退出", f"egl={m4.egl}")
    ck(saved is not None, "退出时把值写进了 a:\\NOVAUI.CFG")
    if saved:
        ck(b"LANG_IDX=2" in bytes(saved), "写的是改后的值（LANG_IDX=2）",
           bytes(saved)[:48].decode("latin1", "replace"))

    # 7) 如果这个包配了翻页键（KEY_NEXT != 0），按下去必须真的换页。
    #    这样"v3 翻页试验包"的翻页能力不是靠人眼，而是靠断言。
    kn = 0
    for ln in cfg.split(b"\n"):
        t = ln.strip()
        if t.upper().startswith(b"KEY_NEXT="):
            try:
                kn = int(t.split(b"=", 1)[1], 0)
            except ValueError:
                kn = 0
    if kn and "ui_page" in T.SYMS:
        m5 = T.machine(payload, cfg)
        m5.files[b"a:" + b"\\" + b"NOVAHOLD.CFG"] = bytearray(cfg)
        T.write_key(m5, 0)
        m5.entry()
        for _ in range(3):
            m5.wrapper()
        p0 = struct.unpack("<i", m5.rd(T.SYMS["ui_page"][0], 4))[0]
        T.write_key(m5, 0)
        m5.wrapper()
        T.write_key(m5, kn)
        m5.wrapper()
        p1 = struct.unpack("<i", m5.rd(T.SYMS["ui_page"][0], 4))[0]
        ck(p1 != p0, f"按 KEY_NEXT=0x{kn:02X} 真的换页", f"ui_page {p0}->{p1}")

    # 中文是否真的生效（English fallback 的 tw 是 2572，中文是 1694）
    tw = ""
    i = log.find("tw=")
    if i >= 0:
        tw = log[i + 3:i + 9].split()[0]
    ck(tw == "1694", "界面是中文（tw=1694）", f"tw={tw}")


def main() -> int:
    rf = ROOT / "port" / "gx9" / "navv3" / "out" / "navanav.readelf.txt"
    if rf.exists():
        T.SYMS = T.load_syms(rf)
    only = None
    if "--dir" in sys.argv:
        only = sys.argv[sys.argv.index("--dir") + 1]
    if not (ROOT / "out" / "GX9LDR_NAVV2.BIN").exists():
        raise SystemExit("缺少 out/GX9LDR_NAVV2.BIN —— 先跑 navv2 的构建")
    for dirname, binpath, fields in PACKAGES:
        if only and Path(only).name != dirname:
            continue
        one(dirname, binpath, fields)
    print()
    if FAILED:
        print(f"FAIL ({len(FAILED)} 项)")
        for f in FAILED:
            print(f"  - {f}")
        return 1
    print("PASS -- 桌面卡包与 out/ 产物一致，且用卡上的 CFG+语言包能跑出预期日志")
    return 0


if __name__ == "__main__":
    sys.exit(main())
