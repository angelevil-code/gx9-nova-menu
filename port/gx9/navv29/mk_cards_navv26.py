#!/usr/bin/env python3
"""mk_cards_navv26.py -- the TWO navv26 desktop cards (one main card, one all-off control).

  GX9卡-navv26-总卡    REAL=1 SUBMIT_GUARD=1 LUTHOOK=0 and every other navv26 switch at its
                       default.  This is the card: the submit guard is armed, the LUT engine and
                       the PS probe are off, the watchdog is on, the exit path is available.
                       (The write configuration is navv23/navv25's product card: P9REAL=1 P9L1=1
                       P23L1=1 OSDOFF=1 MUTEKEY=0 UIHOOK=0 UIQ=0 WHITELIST_STRICT=0 SAFE=1
                       IDGATE=1 FUSE=0.)
  GX9卡-navv26-全关    the task's all-off list: REAL=0 LUTHOOK=0 LUTPROBE=0 LUTSTR=0
                       SUBMIT_GUARD=0 PSTYLE_PROBE=0 UNINSTALL=0 GUARD_MEASURE=0.  This is the card
                       that is navv19 byte for byte (the equivalence suite proves it; this script
                       re-checks it in unicorn against out/GX9LDR_NAVV19.BIN).

Each card gets GX9LDR.BIN / NOVAHOLD.CFG / NOVALANG.BIN / 怎么用.txt (8.3-safe names, no
subdirectories -- PAYLOAD-RULES 6).  Every CFG is validated by check_cfg_navv26.py with its
profile, the BIN by kit/payload_seal.py, and both cards are booted in unicorn.

usage: python port/gx9/navv26/mk_cards_navv26.py [--desktop DIR] [--force]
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
BIN = OUT / "GX9LDR_NAVV26.BIN"
PACK = OUT / "NOVALANG_NAVV26.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

CFG = """# navv26: every switch is OFF unless this file sets it
HOOK=1
DRAW=1
PROBE=0
FRAMES={frames}
HOLD=0
SETTLE=3000
OSDOFF={osdoff}
MUTEKEY={mutekey}
REAL={real}
P9REAL={p9real}
P9L1=1
P23L1=1
P0L1=1
KEYADDR=0x062191A8
KEY_UP=0x08
KEY_PREV=0x40
KEY_DOWN=0x10
KEY_NEXT=0x20
KEY_SET=0x1000
KEY_BACK=0x480
UIHOOK={uihook}
UIQ=0
UITEST=0
LUTPROBE={lutprobe}
LUTHOOK={luthook}
LUTSTR={lutstr}
L1A2STEP=0
WHITELIST_STRICT={strict}
SUBMIT_GUARD={guard}
GUARD_WIN=1
GUARD_MEASURE={measure}
PSTYLE_PROBE={psprobe}
PSTYLE_ITEM=0x001F
PSTYLE_VALUE=0x0000
UNINSTALL={uninstall}
FUSE=0
SAFE={safe}
IDGATE={idgate}
"""

SIX_KEYS = ("KEY_UP=0x08", "KEY_PREV=0x40", "KEY_DOWN=0x10", "KEY_NEXT=0x20",
            "KEY_SET=0x1000", "KEY_BACK=0x480")

CARDS = [
    dict(name="GX9卡-navv26-总卡", profile="main", which="主卡：一张卡跑全部功能，新功能默认关闭",
         real=1, p9real=1, osdoff=1, mutekey=0, uihook=0, strict=0, guard=1, measure=0,
         luthook=0, lutprobe=0, lutstr=0, psprobe=0, exitwatch=1, uninstall=0, safe=1, idgate=1,
         frames=6000,
         line="REAL=1 SUBMIT_GUARD=1 LUTHOOK=0 LUTPROBE=0 LUTSTR=0 PSTYLE_PROBE=0 PSTYLE_ITEM=0x001F "
              "PSTYLE_VALUE=0x0000 UNINSTALL=0 GUARD_WIN=1 GUARD_MEASURE=0 "
              "（EXITWATCH 不拼写 = 默认 1 = 看门狗开）"),
    dict(name="GX9卡-navv26-全关", profile="off", which="对照卡：全部新开关关闭 == navv19",
         # SAFE/IDGATE stay at navv19's product defaults (1): "all off" means every NEW switch off,
         # it is not a licence to disable the two existing read-only gates.
         real=0, p9real=0, osdoff=0, mutekey=0, uihook=0, strict=0, guard=0, measure=0,
         luthook=0, lutprobe=0, lutstr=0, psprobe=0, exitwatch=1, uninstall=0, safe=1, idgate=1,
         frames=6000,
         line="REAL=0 LUTHOOK=0 LUTPROBE=0 LUTSTR=0 SUBMIT_GUARD=0 PSTYLE_PROBE=0 UNINSTALL=0 "
              "GUARD_MEASURE=0（SAFE=1 IDGATE=1 保持默认；EXITWATCH 不拼写 = 默认 1）"
              "（与 navv19 逐字节等价）"),
]

CARD_TAIL = """════ navv26：一张卡 + CFG 开关（把 navv19/20/21/22/23/25 合进一个载荷）════
  本卡：{which}
  CFG：{line}

【先说结论：以后不用按功能换卡了】
  navv26 把六个载荷的能力合成一个 BIN。每项功能都是 a:\\NOVAHOLD.CFG 里的一个键，
  默认值 = 不启用。想试哪个功能，就改那一行；不想用就写 0（或整行删掉，默认就是 0）。

  ┌──────────────┬──────────┬────────────────────────────────────────────────────┐
  │ CFG 键       │ 默认     │ 打开后发生什么                                     │
  ├──────────────┼──────────┼────────────────────────────────────────────────────┤
  │ REAL         │ 1        │ 1 = 真写相机设置（页面 0/9 的提交）；0 = 只读         │
  │ IDGATE       │ 1        │ 装钩前核对固件身份/站点字，野值一个字节都不写         │
  │ SAFE         │ 1        │ 卡上存在 a:\\GX9SAFE.TXT 时拒绝飞行                  │
  │ LUTHOOK      │ 0        │ 1 = 3D LUT 引擎：两个 apply 分支都装钩，按 LR 分流    │
  │ LUTPROBE     │ 0        │ 1 = 只观察：装同一个钩子，一个 section 字节都不写     │
  │ LUTSTR       │ 0        │ 强度档 0..4（0=恒等 4=卡表 2=50%）；只管引擎那张表   │
  │ SUBMIT_GUARD │ 0        │ 1 = 每次提交读-改-写+掩码 diff，越界当场回滚          │
  │ GUARD_WIN    │ 1        │ 1 = 审计 0x06137C90+0x4740（含 664 B 镜像）；0=字面   │
  │ GUARD_MEASURE│ 0        │ 1 = 逐行测量 41 行（会真的改设置，实验台专用）        │
  │ PSTYLE_PROBE │ 0        │ 1 = 用 0x001F 做两次受护栏空提交，请固件重算 PS 派生表│
  │ PSTYLE_ITEM  │ 0x001F   │ 探针提交的 item（0x0032 是负对照）                   │
  │ PSTYLE_VALUE │ 0x0000   │ 探针提交的 value（0x001F 的合法值 0/1/2）            │
  │ EXITWATCH    │ 1        │ 1 = 拔卡自卸载看门狗（默认开；0 只给回归测试用）      │
  │ UNINSTALL    │ 0        │ 1 = 插卡只还原、不装钩、不接管屏幕（卸载卡）          │
  └──────────────┴──────────┴────────────────────────────────────────────────────┘

【退出 / 回到相机标准状态（navv22）】
  四个触发点，都走同一条释放路径：
    1 菜单最后一页最后一行 「Exit NOVA」 按 SET —— 屏幕出现
       "NOVA removed. Camera restored." / "Restored: OK"，约 2 秒后相机自己刷帧。
    2 直接拔卡 —— 看门狗约 2 秒后还原全部站点并停止接管屏幕。
    3 同时按住 Fn2(BACK) + AF/AE 键 ≥2 秒 —— 不依赖菜单。
    4 Fn2 单按 —— navv19 的老行为（无提示帧）。
  成功判据：屏幕 Restored: OK；日志 exit=… released=1 restore=ok rbad=0，
  每行 site=<addr>:<want>/<got> 的 want==got、osd=1/1、lutrb=…/…、rel=0。
  兜底：关机拔电池 ≥2 分钟（所有站点都在 RAM，100% 回原厂）。

【本卡怎么用】
  1  先关机、拔卡。
  2  把本目录里的四个文件（GX9LDR.BIN / NOVAHOLD.CFG / NOVALANG.BIN / 怎么用.txt）
     拷到卡的根目录（不要放进子目录；8.3 文件名）。
  3  插卡开机。菜单是 NOVA 菜单，方向键翻页，Fn2 退出/释放。
  4  想换功能：拔卡插电脑，改 NOVAHOLD.CFG 里对应的那一行，插回去开机。

【LUT 引擎（LUTHOOK/上 LUTSTR）额外需要】
  a:\\NOVALUT.BIN —— 729 节点的 3D LUT 表（2948 B，magic NVLUTBIN）。卡上没有这个文件时，
  引擎会报 lutcard=0，强度行显示 "No card LUT"，不会写 section。
  {lutlineno}

【组合开关的验证（报告里逐条列了断言数）】
  · 全关 == navv19：帧 / 日志 / 站点字 / store audit / 卡文件逐字节（多场景）
  · 单开：LUTHOOK / LUTPROBE / LUTSTR / EXITWATCH / UNINSTALL / SUBMIT_GUARD / PSTYLE_PROBE
  · 组合：SUBMIT_GUARD=1+REAL=1、LUTHOOK=1+LUTSTR=2、PSTYLE_PROBE=1+SUBMIT_GUARD=1

【安全边界（明说）】
  · 只写 RAM：没有闪存写、没有 0x70、没有 0x40000000。
  · 真机未跑：本卡的所有结论来自真固件字节 + 真 dispatcher(0x04270042) + unicorn。
    上机先看 a:\\NOVAHOLD.LOG 的 verdict=/refuse=/rel=，异常就关机拔电池 ≥2 分钟。
  · 派生表/设置区的回滚都是 RAM 写回，不是撤销固件已经排队的 EEPROM 写。
"""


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
    import navv26_harness as H                       # noqa: E402
    import re                                        # noqa: F401
    parent = (OUT / "GX9LDR_NAVV19.BIN").read_bytes()
    bad = 0
    for name, cfg, profile in cases:
        print("  -- %s" % name)
        checks = []
        try:
            m = H.boot(blob, cfg)
            log = m.logtext()
            tok = lambda k: H.tok(m, k)                                       # noqa: E731
            checks.append(("verdict HOOKED", tok("verdict") == "HOOKED"))
            checks.append(("refuse=-", tok("refuse") in (None, "-")))
            checks.append(("acl_tsk: one watchdog task (EXITWATCH default)", len(m.acre) == 1))
            checks.append(("no LUT field (LUTHOOK=LUTPROBE=0)", "lutprobe=" not in log))
            checks.append(("no psprobe= field", "psprobe=" not in log))
            checks.append(("no wd= token (EXITWATCH not spelled)", "wd=" not in log))
            checks.append(("no exit= token", "exit=" not in log))
            if profile == "main":
                checks.append(("guard=1 in the summary",
                               any("guard=1 win=1" in ln for ln in log.splitlines())))
                checks.append(("REAL=1: the camera page model is live", tok("real") != "0"))
                checks.append(("the six key masks are latched",
                               all(tok(k) is not None for k in ("m_up", "m_down", "m_set",
                                                                "m_back"))))
            else:
                # the all-off card must BE navv19.  cfg= is the one per-image value (navv19
                # cannot count the six keys it does not know); gxld= is each image's own size.
                b = H.boot(parent, cfg)
                def mask(t):
                    import re as _re
                    t = _re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", t.replace("\r", ""))
                    return _re.sub(r"cfg=\d+", "cfg=#", t)
                checks.append(("log == navv19 after masking gxld=/cfg=",
                               mask(log) == mask(b.logtext())))
                checks.append(("framebuffer == navv19", m.fb_snapshot() == b.fb_snapshot()))
                checks.append(("site words == navv19", m.site_words() == b.site_words()))
                checks.append(("store audit == navv19", m.writes == b.writes))
                def mfile(data):
                    import re as _re
                    out = _re.sub(rb"gxld=0x[0-9a-fA-F]+", b"gxld=#", bytes(data))
                    out = _re.sub(rb"cfg=\d+", b"cfg=#", out)
                    return _re.sub(rb" wd=\d+", b"", out)
                checks.append(("card files == navv19 (masking gxld=/cfg=)",
                               sorted(m.files) == sorted(b.files) and
                               all(mfile(m.files[p]) == mfile(b.files[p])
                                   for p in m.files if p != b"a:\\NOVAHOLD.CFG")))
        except (SystemExit, Exception) as exc:                            # noqa: BLE001
            checks.append(("boots", False))
            print("     x %s: %s" % (type(exc).__name__, exc))
        for what, ok in checks:
            print("     %s %s" % ("PASS" if ok else "FAIL", what))
        if not all(ok for _, ok in checks):
            bad += 1
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true", help="replace an existing card directory")
    a = ap.parse_args()
    desk = Path(a.desktop)

    if not BIN.exists():
        raise SystemExit("missing %s -- run build_navv26.sh first" % BIN)
    blob = BIN.read_bytes()
    if blob[:4] != b"GXLD":
        raise SystemExit("the card BIN is not a GXLD image")
    size = int.from_bytes(blob[4:8], "little")
    if len(blob) != size + TRAILER or blob[size:size + 4] != b"GX9S":
        raise SystemExit("not the sealed artefact: %d B, size word %d, trailer %r"
                         % (len(blob), size, blob[size:size + 4]))
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify",
                        str(BIN)], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("kit/payload_seal.py verify failed on the card BIN")
    pack = PACK.read_bytes()
    if len(pack) != PACK_LEN or sha(PACK) != PACK_SHA:
        raise SystemExit("the language pack is %d B %s -- want %d B %s"
                         % (len(pack), sha(PACK), PACK_LEN, PACK_SHA))
    print("artefact %s: %d B (raw %d + %d) sha256=%s" % (BIN.name, len(blob), size, TRAILER,
                                                         sha(BIN)))
    print("pack     %s: %d B sha256=%s\n" % (PACK.name, len(pack), sha(PACK)))

    bad = 0
    cases = []
    for spec in CARDS:
        d = desk / spec["name"]
        cfg = CFG.format(**spec).encode("utf-8")
        txt = CARD_TAIL.format(bin_len=len(blob), raw_len=size, trailer=TRAILER,
                               cfg_len=len(cfg), pack_len=len(pack),
                               lutlineno="（主卡 LUTHOOK=0，不需要它；要试 LUT 就放这个文件并把 "
                                         "LUTHOOK 写成 1、LUTSTR 写 0..4）", **spec).encode("utf-8")
        if len(cfg) > 512:
            print("  x the CFG is %d B (the payload truncates over 512)" % len(cfg))
            bad += 1
            continue
        missing = [k for k in SIX_KEYS if k.encode() not in cfg]
        print("  six key masks: %s  (%s)" % ("PASS" if not missing else "FAIL",
                                             ", ".join(SIX_KEYS)))
        if missing:
            bad += 1
        if d.exists() and not a.force:
            print("  ! %s already exists -- left alone (use --force to replace)" % d)
            continue
        d.mkdir(parents=True, exist_ok=True)
        (d / "GX9LDR.BIN").write_bytes(blob)
        (d / "NOVAHOLD.CFG").write_bytes(cfg)
        (d / "NOVALANG.BIN").write_bytes(pack)
        (d / "怎么用.txt").write_bytes(txt)
        print("=== %s" % spec["name"])
        print("  GX9LDR.BIN   %d B  sha256=%s" % (len(blob), sha(d / "GX9LDR.BIN")))
        print("  NOVAHOLD.CFG %d B  %s" % (len(cfg), spec["line"]))
        print("  NOVALANG.BIN %d B  sha256=%s" % (len(pack), sha(d / "NOVALANG.BIN")))
        print("  怎么用.txt    %d B" % len(txt))
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        for prof in (spec["profile"], None):
            args = [sys.executable, "-B", str(HERE / "check_cfg_navv26.py"),
                    str(d / "NOVAHOLD.CFG")]
            if prof:
                args += ["--profile", prof]
            r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=env)
            out = [ln for ln in r.stdout.splitlines() if ln.strip()]
            print("  check_cfg_navv26%s: %s  %s" % (" --profile %s" % prof if prof else "",
                                                    "PASS" if r.returncode == 0 else "FAIL",
                                                    out[-1] if out else ""))
            if r.returncode != 0:
                print(r.stdout, r.stderr)
                bad += 1
        if sha(d / "GX9LDR.BIN") != sha(BIN):
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV26.BIN")
            bad += 1
        cases.append((spec["name"], cfg, spec["profile"]))

    print("\nverifying the cards in unicorn (all-off is compared with the released navv19)")
    bad += verify_cards(blob, cases)
    print()
    if bad:
        print("CARD FAIL")
        return 1
    print("CARD PASS -- %d cards, one BIN, every switch defaulting to OFF" % len(CARDS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
