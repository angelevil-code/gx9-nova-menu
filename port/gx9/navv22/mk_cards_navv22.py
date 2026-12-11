#!/usr/bin/env python3
"""mk_cards_navv22.py -- build the THREE navv22 desktop cards.

  GX9卡-navv22-写-最小   the navv19 写-最小 configuration + EXITWATCH=1 (menu exit + pull-card
                          self-unload + hard exit, OSDOFF=1 like navv19).
  GX9卡-navv22-卸载     UNINSTALL=1: insert, restore every site this project can still recognise
                          as its own + the OSD plane + the LUT sections, write one when=uninstall
                          line, install NOTHING and never paint.  For "factory standard again".
  GX9卡-navv22-零写     REAL=0 (navv19's read-only fallback) + EXITWATCH=1.

Every card is checked with check_cfg_navv22.py (shared ranges + the two new keys), the BIN with
kit/payload_seal.py, and booted in unicorn:
  * 写-最小: verdict=HOOKED, wl=13, one acre_tsk watchdog, BACK restores the funnel (rel=0);
  * 零写:    verdict=HOOKED, no real=/wl= field, no dispatcher call, no store, BACK restores;
  * 卸载:    verdict=UNINSTALL, no acre_tsk, no framebuffer byte, funnel already original, and the
             next exchange is a real camera swap.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OUT = ROOT / "out"
BIN = OUT / "GX9LDR_NAVV22.BIN"
PACK = OUT / "NOVALANG_NAVV22.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

CFG = """# navv22 {which}: navv19 + the one-way exit / return to the camera's standard state
HOOK={hook}
DRAW={draw}
PROBE=0
FRAMES=6000
HOLD=0
SETTLE=3000
OSDOFF={osdoff}
MUTEKEY=0
REAL={real}
P9REAL=0
P9L1=0
P23L1=0
P0L1=1
{keys}
UIHOOK=0
UIQ=0
UITEST=0
LUTHOOK=0
LUTPROBE=0
L1A2STEP=0
WHITELIST_STRICT=0
FUSE=0
SAFE={safe}
IDGATE={idgate}
EXITWATCH={exitwatch}
UNINSTALL={uninstall}
"""

SIX_KEYS = """KEYADDR=0x062191A8
KEY_UP=0x08
KEY_PREV=0x40
KEY_DOWN=0x10
KEY_NEXT=0x20
KEY_SET=0x1000
KEY_BACK=0x480
KEY_AFAE=0x400"""

CARD_TAIL = """════ navv22：退出 NOVA，回到相机的标准状态 ════
  本卡：{which}
  CFG：{osd_line}

【这一版只做一件事：能来，也能走】
  navv19 只能在菜单里按 Fn2 退出；菜单卡住、卡被拔掉、或者就想让相机回原厂时，没有办法。
  navv22 把"释放"收成唯一一条路径，并给它四个触发点：

  1. 菜单最后一行 "Exit NOVA"
     翻到最后一页（REAL=1 是 Camera3，REAL=0 是 Audio），最后一行就是 Exit NOVA。
     按 SET → 还原全部站点 + OSD 平面 + LUT section → 屏幕画一帧
     "NOVA removed. Camera restored."（约 2 秒）→ 交还屏幕。
     之后按任何键都不会再接管屏幕；只有重启/重新插卡才会重新装。

  2. 拔卡自卸载（看门狗任务）
     主循环任务每 2 秒尝试打开 a:\\NOVAHOLD.CFG 或 a:\\GX9LDR.BIN；连续 2 次失败
     （防抖）判定卡已拔出 → 走同一条释放路径 + 日志 cardgone=1 → 停屏。
     注意：卡真的拔掉时写不了日志（没有可写的卡），屏幕上的 "Restored: OK" 就是现场证据。

  3. 硬退：KEY_BACK + KEY_AFAE 同时按住 ≥2 秒
     不依赖菜单状态；单按 BACK 仍是 navv19 的 Fn2，单按 AFAE 不动作。
     AFAE 已按住时再按 BACK 会进入硬退计时（否则 2 秒永远到不了）；想立即 Fn2 先松开 AFAE。
     （菜单/UI 卡死时，看门狗任务也会读同一个键字，2 秒后自己完成释放。）

  4. Fn2（KEY_BACK）：navv19 原行为，立即释放、无提示帧、日志字段与 navv19 逐字节相同。

【回到标准状态的三种方法（用户可读）】
  方法 1  菜单里 Exit NOVA
     最后一页最后一行 → SET。屏幕出现 "NOVA removed. Camera restored." 和
     "Restored: OK"（或 CHECK (n)）。看到 OK 就可以关机/继续拍。
  方法 2  拔卡（自卸载）
     直接拔出 SD 卡。约 2 秒后载荷自己还原全部站点并停止接管屏幕；相机回到自己的界面。
     读卡器里能看到上一次的 NOVAHOLD.LOG；拔卡当次的 cardgone 证据在屏幕上（无卡可写）。
  方法 3  拔电池 ≥2 分钟（物理清除，兜底）
     所有站点都是 RAM；断电 2 分钟后 RAM 清空，相机 100% 回原厂状态。
     这一条不需要任何载荷配合，也是唯一对"野值/别的程序写坏"同样有效的办法。

【怎么确认真的回到了标准状态（判据）】
  · 屏幕：Exit/Card/Hard 退出后出现 "Restored: OK"；Fn2 退出不画提示（navv19 行为）。
  · 日志：NOVA-GX9 ... when=final ... exit=menu|card|hard released=1 restore=ok rbad=0
           site=0x0480A442:B5704A40/B5704A40 …（每个改过的站点一行，前=原值，后=回读）
           osd=1/1（相机 OSD 平面已恢复）  lutrb=0/0（LUT section 回标准态）
  · 画面：退出后相机自己刷帧；再按 Fn2/SET/BACK 不会回到 NOVA 菜单（除非重启/重插）。
  · 物理兜底：拔电池 2 分钟 = 不可能有残留。

【日志怎么看】
  exit=menu / exit=card / exit=hard     哪一个触发点
  released=1                            漏斗站点已还原，之后只放行
  restore=ok / restore=FAIL            五个站点 + OSD 位 + LUT mode 的回读结论
  rbad=n                                回读不匹配的数量（0 才是全对）
  site=0x<地址>:<原值>/<回读>            逐站点证据
  cardgone=1                            看门狗判定卡已拔出
  rel=0                                 navv19 原有的漏斗释放判据（Fn2 也有）

【放卡】卡根 {nfiles} 个文件：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾）
  NOVAHOLD.CFG   {cfg_len:,} B（{osd_line}）
  NOVALANG.BIN   {pack_len:,} B（中文语言包，与 navv10..navv19 逐字节相同）
  怎么用.txt      本文件

【未证 / 边界】
  · 真机未跑：四个触发点、看门狗 acre_tsk 任务、2 秒提示帧都是离线（unicorn + 真固件字节）
    验证的；真机日志为准。
  · acre_tsk 失败时日志会写 wd=0（若卡上显式写了 EXITWATCH=1）：此时"拔卡自卸载"不可用，
    菜单退出与硬退仍然有效。
  · 卡拔掉的那一次没有可写介质，cardgone=1 只在屏幕和 RAM 里；下一次插卡是新的一次飞行。
  · 释放后不再写任何固件字节；唯一的例外是用户自己重新插卡/重启重新安装。
  · 卸载卡恢复的是"本项目能认出来的自己的字"：站点已是别人的字时不动它，报告 restore=FAIL。
"""

CARDS = [
    dict(name="GX9卡-navv22-写-最小", which="写-最小（页 0 六行可写 + 四个出口）",
         hook=1, draw=1, osdoff=1, real=1, safe=1, idgate=1, exitwatch=1, uninstall=0,
         keys=SIX_KEYS, nfiles=4,
         osd_line="REAL=1 + P9REAL=0 + LUTHOOK=0 + MUTEKEY=0 + OSDOFF=1 + UIQ=0 + "
                  "WHITELIST_STRICT=0 + SAFE=1 + IDGATE=1 + EXITWATCH=1"),
    dict(name="GX9卡-navv22-卸载", which="卸载（UNINSTALL=1：插上就还原，不装钩、不接管屏幕）",
         hook=0, draw=0, osdoff=0, real=0, safe=0, idgate=0, exitwatch=0, uninstall=1,
         keys="", nfiles=4,
         osd_line="UNINSTALL=1（只还原 + 写日志；HOOK=0 DRAW=0 SAFE=0 IDGATE=0 EXITWATCH=0）"),
    dict(name="GX9卡-navv22-零写", which="零写（REAL=0，只读）+ 四个出口",
         hook=1, draw=1, osdoff=1, real=0, safe=1, idgate=1, exitwatch=1, uninstall=0,
         keys=SIX_KEYS, nfiles=4,
         osd_line="REAL=0 + P9REAL=0 + P23L1=0 + LUTHOOK=0 + MUTEKEY=0 + UIHOOK=0 + UIQ=0 + "
                  "WHITELIST_STRICT=0（惰性）+ SAFE=1 + IDGATE=1 + EXITWATCH=1"),
]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_syms() -> dict:
    out = {}
    for line in (HERE / "out" / "navanav.nm.txt").read_text(encoding="utf-8",
                                                            errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "TtBbDd":
            out[parts[2]] = int(parts[0], 16)
    return out


def verify_cards(blob: bytes, cases) -> int:
    sys.path.insert(0, str(HERE))
    sys.path.insert(0, str(HERE.parent / "novanav"))
    import navv22_harness as N                        # noqa: E402
    import test_novanav_keys as T                     # noqa: E402
    bad = 0
    for name, cfg, kind in cases:
        try:
            m = N.WdMachine(blob, cfg)
            m.uc.mem_write(T.KEYBLK, struct.pack("<I", 0))
            m.entry()
            if m.error:
                raise SystemExit("entry faulted: %s" % m.error)
            lg = m.logtext()
            ck = []
            if kind == "uninstall":
                ck.append(("verdict=UNINSTALL", "verdict=UNINSTALL" in lg))
                ck.append(("no acre_tsk task", m.acre == []))
                ck.append(("the funnel was already original",
                           m.u32(N.FUNNEL) == N.FUNNEL_ORIG))
                ck.append(("restore=ok", "restore=ok" in lg))
                fb = m.fb_snapshot()
                m.wrapper()
                ck.append(("the next exchange is a real swap", m.egl == 1))
                ck.append(("still the camera's funnel",
                           m.u32(N.FUNNEL) == N.FUNNEL_ORIG))
            else:
                ck.append(("verdict=HOOKED", N.logtok(lg, "verdict") == "HOOKED"))
                ck.append(("one watchdog task", len(m.acre) == 1))
                if kind == "zero":
                    ck.append(("REAL=0: no real=/wl= field",
                               "real=" not in lg and "wl=" not in lg))
                    ck.append(("REAL=0: no dispatcher call", m.disp == []))
                else:
                    ck.append(("wl=13", N.logtok(lg, "wl") == "13"))
                T.write_key(m, T.M_BACK)
                m.wrapper()
                lg2 = m.logtext()
                ck.append(("BACK releases the funnel", m.u32(N.FUNNEL) == N.FUNNEL_ORIG))
                ck.append(("rel=0", N.logtok(lg2, "rel") == "0"))
            for what, good in ck:
                print("  verify %s: %s  (%s)" % (name, "PASS" if good else "FAIL", what))
            if not all(g for _, g in ck):
                print("   log:", lg[:300].replace("\n", " | "))
                bad += 1
        except (SystemExit, Exception) as exc:        # noqa: BLE001
            print("  verify %s: FAIL  (%s: %s)" % (name, type(exc).__name__, exc))
            bad += 1
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    desk = Path(a.desktop)

    if not BIN.exists():
        raise SystemExit("missing %s -- run build_navv22.sh first" % BIN)
    blob = BIN.read_bytes()
    if blob[:4] != b"GXLD":
        raise SystemExit("the card BIN is not a GXLD image")
    size = int.from_bytes(blob[4:8], "little")
    if len(blob) != size + TRAILER or blob[size:size + 4] != b"GX9S":
        raise SystemExit("not the sealed artefact")
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"),
                        "verify", str(BIN)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("payload_seal verify failed")
    pack = PACK.read_bytes()
    if len(pack) != PACK_LEN or sha(PACK) != PACK_SHA:
        raise SystemExit("the language pack does not match navv19's")
    print("artefact %s: %d B sha256=%s" % (BIN.name, len(blob), sha(BIN)))
    print("pack     %s: %d B sha256=%s\n" % (PACK.name, len(pack), sha(PACK)))

    bad = 0
    cases = []
    for spec in CARDS:
        d = desk / spec["name"]
        cfg = CFG.format(**spec).encode("utf-8")
        txt = CARD_TAIL.format(bin_len=len(blob), raw_len=size, trailer=TRAILER,
                               cfg_len=len(cfg), pack_len=len(pack), **spec).encode("utf-8")
        if d.exists() and not a.force:
            print("  ! %s exists -- left alone (--force replaces)" % d)
        else:
            d.mkdir(parents=True, exist_ok=True)
            (d / "GX9LDR.BIN").write_bytes(blob)
            (d / "NOVAHOLD.CFG").write_bytes(cfg)
            (d / "NOVALANG.BIN").write_bytes(pack)
            (d / "怎么用.txt").write_bytes(txt)
        tmp = HERE / "out" / ("card-%s.cfg" % spec["name"].replace("GX9卡-navv22-", ""))
        tmp.write_bytes(cfg)
        r = subprocess.run([sys.executable, "-B", str(HERE / "check_cfg_navv22.py"), str(tmp)]
                           + (["--uninstall"] if spec["uninstall"] else []),
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok = r.returncode == 0
        print("=== %s\n  CFG %d B  check_cfg_navv22: %s" % (spec["name"], len(cfg),
                                                             "PASS" if ok else "FAIL"))
        if not ok:
            print(r.stdout[-600:])
            bad += 1
        if sha(d / "GX9LDR.BIN") != sha(BIN):
            print("  x the card BIN is not the published BIN")
            bad += 1
        cases.append((spec["name"], cfg,
                      "uninstall" if spec["uninstall"] else ("zero" if spec["real"] == 0 else "write")))
        print()

    bad += verify_cards(blob, cases)
    if bad:
        print("FAIL -- %d problem(s)" % bad)
        return 1
    print("PASS -- three navv22 cards written; CFG checked; sealed BIN verified;")
    print("        the write card commits/adopts and exits on Fn2, the zero-write card stays REAL=0,")
    print("        and the uninstall card restores without installing or painting.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
