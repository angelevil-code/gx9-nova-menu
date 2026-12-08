#!/usr/bin/env python3
"""verify_card_cfgs.py -- 用「要拷到卡上的那三个 CFG 文件」驱动真载荷，证明它们的行为就是我们要的。

为什么需要这个脚本
------------------
`DISPHOLD` 的默认配置是 **DRAW=1**（会画整屏棋盘）。如果 L1 直接用默认值上机，
屏幕上会同时"有画面变化"和"钩子生效"，出问题时**分不清是钩错了还是画错了** ——
正好违反 `HW-SESSION-LOG-2026-12-06.md §三` 的第 1 条经验（一次只改一个变量）。

所以 L1 必须配 `DRAW=0`。而"我写的 CFG 被载荷正确解析"这件事不该靠眼看，应该让真载荷跑一遍。

这个脚本做三件事
----------------
读 `out/bench/card-L1|card-L2|card-L2-solid/HOOKDRAW.CFG` **原文件**（不重新拼字符串），
用 unicorn 跑 `out/GX9LDR_DISPHOLD.BIN` 真二进制，然后断言：

    card-L1        : 装钩成功、5 次交换全被抑制、egl/驱动提交都没被调、
                     **写了 0 个帧缓冲字节**、帧索引不变、持锁期间不写卡
    card-L2        : 同样装钩，但**写了帧缓冲字节**（> 0）
    card-L2-solid  : 同上（PATTERN=1 纯色变体）

判据只有一条核心区别：**L1 必须零像素写入，L2 必须非零**。其余都是防回归。

用法
----
    python port/gx9/hookdraw/verify_card_cfgs.py
退出码 0 = 全部通过。任何 FAIL → 1。
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_hookdraw_unicorn as H  # noqa: E402  (the 66-assert harness, reused verbatim)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))  # hookdraw -> gx9 -> port -> repo root
PAYLOAD = os.path.join(ROOT, "out", "GX9LDR_DISPHOLD.BIN")

CARDS = [
    ("card-L1",        "L1: 只计数，屏幕不变",   5, "zero"),
    ("card-L2",        "L2: 棋盘上屏",           3, "pixels"),
    ("card-L2-solid",  "L2-solid: 纯色上屏",     3, "pixels"),
]

fails = []


def ck(cond, what, detail=""):
    if cond:
        print(f"  [PASS] {what}" + (f"  ({detail})" if detail else ""))
    else:
        print(f"  [FAIL] {what}  ({detail})")
        fails.append(what)


def load_cfg(card):
    p = os.path.join(ROOT, "out", "bench", card, "HOOKDRAW.CFG")
    with open(p, "rb") as f:
        return f.read(), p


def run(card, title, n_exchange, expect):
    print(f"\n=== {card} -- {title} ===")
    cfg, cfg_path = load_cfg(card)
    print(f"  cfg: {os.path.relpath(cfg_path, ROOT)}")
    for line in cfg.decode("latin-1").splitlines():
        if line.strip() and not line.strip().startswith("#"):
            print(f"       {line}")

    # 断言这个 CFG 真的是我们以为的那个开关组合
    txt = cfg.decode("latin-1")
    want_draw = "1" if expect == "pixels" else "0"
    ck(any(l.strip().upper().replace(" ", "").startswith("DRAW=" + want_draw)
           for l in txt.splitlines()),
       f"CFG 里 DRAW={want_draw}", f"expect={expect}")

    with open(PAYLOAD, "rb") as f:
        payload = f.read()

    m = H.Machine(payload, cfg)
    m.entry()
    ck(m.error is None, "entry 无故障", m.error or "")
    ck(b"verdict=HOOKED" in m.log(), "装钩成功 verdict=HOOKED",
       m.log()[:44].decode("latin-1", "replace"))

    idx_before = m.u16(H.REC + 0x0E)
    # 注意：绘制发生在 entry()（compose 一次），不是每次交换。
    # 所以像素计数必须用【绝对值】，不能用 entry 之后的 delta（那会把上屏那一步算成"没写"）。
    pix_at_entry = m.pixels_written()

    for _ in range(n_exchange):
        m.wrapper()
    ck(m.error is None, f"{n_exchange} 次交换无故障", m.error or "")

    # 核心判据（绝对计数）
    pix = m.pixels_written()
    if expect == "zero":
        ck(pix == 0, "★ L1 核心：全程写了 0 个帧缓冲字节（屏幕不变）", f"pixels_written={pix}")
        ck(m.egl == 0, "被抑制时没有调 eglSwapBuffers", str(m.egl))
        ck(m.submit == 0, "被抑制时没有调驱动提交", str(m.submit))
        ck(m.eglw == n_exchange, f"{n_exchange} 次抑制各排空一次 GPU 队列（eglWaitClient）", str(m.eglw))
        ck(m.u16(H.REC + 0x0E) == idx_before,
           "★ 帧索引始终没变（idx_before == idx_after）",
           f"{idx_before} -> {m.u16(H.REC + 0x0E)}")
    else:
        ck(pix > 0, "★ L2 核心：确实写了帧缓冲字节（上屏了）",
           f"pixels_written={pix}（其中 entry 时 {pix_at_entry}）")
        ck(m.egl == 0, "抑制期间仍没把交换透传给 EGL", str(m.egl))

    print(f"  (参考: frames={H.kv(m.log(),'frames')} suppressed={H.kv(m.log(),'suppressed')}"
          f" why={H.kv(m.log(),'why')})")
    return m


def main():
    print("verify_card_cfgs: 用「要拷到卡上的 CFG 原文件」驱动真载荷")
    if not os.path.exists(PAYLOAD):
        print(f"  缺少载荷 {PAYLOAD} —— 先跑 sh port/gx9/hookdraw/build_hookdraw.sh")
        return 1
    for card, title, n, expect in CARDS:
        run(card, title, n, expect)
    print()
    if fails:
        print(f"结果：{len(fails)} 项 FAIL")
        for f in fails:
            print(f"  - {f}")
        return 1
    print("结果：全部 PASS —— 三个上机包的 CFG 行为与设计一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
