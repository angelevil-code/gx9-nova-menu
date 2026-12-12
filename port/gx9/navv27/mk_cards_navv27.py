#!/usr/bin/env python3
"""mk_cards_navv27.py -- the ONE desktop card for navv27: GX9卡-navv27-换风格.

  CFG   REAL=1 SUBMIT_GUARD=1 PSTYLE_SET=1 PSTYLE_STYLE=2 PSTYLE_VAR=1 PSTYLE_PUB=1
        PSTYLE_RESTORE=0, and every navv26 switch at its product value (the navv23/25 write
        configuration: P9REAL=1 P9L1=1 P23L1=1 OSDOFF=1 MUTEKEY=0 UIHOOK=0 UIQ=0
        WHITELIST_STRICT=0 SAFE=1 IDGATE=1 FUSE=0, LUT off, probe off, watchdog on).

The card is written only after the BIN passes:
  * the sealed-trailer check (kit/payload_seal.py verify),
  * check_cfg_navv27.py --profile style AND a plain syntax/range pass,
  * a unicorn boot of this very CFG: the psset= line must say pub=1 sync=eep:mir:eff=ok and the
    three sites must read 0x11/0x01 (index 2 -> code 0x11); a:\\NAVPS27.ORIG must hold 0x0B/0x01.

Files (8.3-safe names, no subdirectory, PAYLOAD-RULES 6): GX9LDR.BIN / NOVAHOLD.CFG /
NOVALANG.BIN / 怎么用.txt.

usage: python port/gx9/navv27/mk_cards_navv27.py [--desktop DIR] [--force]
"""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OUT = ROOT / "out"
BIN = OUT / "GX9LDR_NAVV27.BIN"
PACK = OUT / "NOVALANG_NAVV27.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40
CARD = "GX9卡-navv27-换风格"

CFG = """HOOK=1
DRAW=1
FRAMES=6000
SETTLE=3000
OSDOFF=1
MUTEKEY=0
REAL=1
KEYADDR=0x062191A8
KEY_UP=0x08
KEY_PREV=0x40
KEY_DOWN=0x10
KEY_NEXT=0x20
KEY_SET=0x1000
KEY_BACK=0x480
LUTHOOK=0
LUTPROBE=0
LUTSTR=0
SUBMIT_GUARD=1
GUARD_WIN=1
GUARD_MEASURE=0
PSTYLE_PROBE=0
PSTYLE_ITEM=0x001F
PSTYLE_VALUE=0x0000
UNINSTALL=0
SAFE=1
IDGATE=1
PSTYLE_SET=1
PSTYLE_STYLE=2
PSTYLE_VAR=1
PSTYLE_PUB=1
PSTYLE_RESTORE=0
"""

SIX_KEYS = ("KEY_UP=0x08", "KEY_PREV=0x40", "KEY_DOWN=0x10", "KEY_NEXT=0x20",
            "KEY_SET=0x1000", "KEY_BACK=0x480")

TAIL = """════ navv27：换 Photo Style（在第一张"真的能改风格"的卡）════
  本卡：REAL=1 SUBMIT_GUARD=1 PSTYLE_SET=1 → 写入 0x03EAF002=0x{style:02X} / 0x03EAF003=0x{var:02X}
  然后调固件发布器 0x0401E03E；读回三处（EEP / 664B RAM 镜像 / mirror+0x47C "生效"），
  三处一致才显示 "Style OK"，否则显示 "Style not applied" 并自动回滚。

【插卡前先知道这一条（重要，未证）】
  发布器 0x0401E03E 从我们（卡挂载回调）的上下文调用，在 unicorn 里能确认：
    · 三处字节确实被写进去了（EEP+2、RAM+2、mirror+0x47C 都变成请求值）；
    · 这个函数在离线模型里"不返回"——它进入固件的 ARM 模式 IRQ 锁/恢复例程
      （0x04326468 / 0x041B1C30：cpsid i、mrs、mrc p15、ldrex/strex），读硬件寄存器
      0x10000000（dump 模型没映射），最后跳到 dump 不带的 RAM 结构里。
  所以真机是否安全 = "未证"。如果你不想冒这个险：把 NOVAHOLD.CFG 里的
      PSTYLE_PUB=1  改成  PSTYLE_PUB=0
  这样只写两个字节，等固件下一次自己 republish（任何设置更改的 setter 尾部，共 130 个 b.w
  调用点）。日志会是 sync=eep:mir:eff=defer，代表"还没发布"，不是失败。

【上机判据（一句话）】
  屏幕出现 "Style OK"，且 a:\\NOVAHOLD.LOG 里有一行
      psset=0x{style:02X}/0x{var:02X} orig=0x.. pub=1 sync=eep:mir:eff=ok mask=ok rb=-
  同时 a:\\NAVPS27.LOG 有同样的行、a:\\NAVPS27.ORIG 存在（8 字节，原值 0x??/0x??）。

【怎么回滚】
  1  菜单最后一页（Camera3）倒数第二行 "Restore style" → SET。
  2  或把 CFG 改成 PSTYLE_RESTORE=1（PSTYLE_SET=0），插卡开机一次。
     它读 a:\\NAVPS27.ORIG 把原值写回去（跨重启有效）。
  3  兜底：关机拔电池 ≥2 分钟（所有站点都在 RAM；EEP 侧只改过 +2/+3）。
  4  万一发布器让相机卡住：直接拔卡/拔电池，再用第 2 条还原。

【文件】
  GX9LDR.BIN    {bin_len} B（sealed：{raw_len} B 镜像 + {trailer} B 尾）
  NOVAHOLD.CFG  {cfg_len} B（≤512 B）
  NOVALANG.BIN  {pack_len} B（navv19 的语言包，逐字节相同）
  怎么用.txt     本文件

【日常操作】
  NOVA 菜单：方向键翻页，Fn2 退出/释放，菜单最后一行 "Exit NOVA" 还原相机并退出。
  不想用了：拔卡约 2 秒后看门狗自动还原。
"""


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    desk = Path(a.desktop)

    if not BIN.exists():
        raise SystemExit("missing %s -- run build_navv27.sh first" % BIN)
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

    cfg = CFG.encode("utf-8")
    if len(cfg) > 512:
        raise SystemExit("the CFG is %d B (the payload truncates over 512)" % len(cfg))
    missing = [k for k in SIX_KEYS if k.encode() not in cfg]
    if missing:
        raise SystemExit("the CFG lost a measured key mask: %s" % missing)
    txt = TAIL.format(bin_len=len(blob), raw_len=size, trailer=TRAILER,
                      cfg_len=len(cfg), pack_len=len(pack), style=0x11, var=0x01).encode("utf-8")

    d = desk / CARD
    if d.exists() and not a.force:
        print("! %s already exists -- left alone (use --force to replace)" % d)
    else:
        d.mkdir(parents=True, exist_ok=True)
        (d / "GX9LDR.BIN").write_bytes(blob)
        (d / "NOVAHOLD.CFG").write_bytes(cfg)
        (d / "NOVALANG.BIN").write_bytes(pack)
        (d / "怎么用.txt").write_bytes(txt)
        print("=== %s" % CARD)
        print("  GX9LDR.BIN   %d B  sha256=%s" % (len(blob), sha(d / "GX9LDR.BIN")))
        print("  NOVAHOLD.CFG %d B" % len(cfg))
        print("  NOVALANG.BIN %d B  sha256=%s" % (len(pack), sha(d / "NOVALANG.BIN")))
        print("  怎么用.txt    %d B" % len(txt))

    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    bad = 0
    for prof in ("style", "main", None):
        args = [sys.executable, "-B", str(HERE / "check_cfg_navv27.py"), str(d / "NOVAHOLD.CFG")]
        if prof:
            args += ["--profile", prof]
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env)
        out = [ln for ln in r.stdout.splitlines() if ln.strip()]
        print("  check_cfg_navv27%s: %s  %s" % (" --profile %s" % prof if prof else "",
                                                "PASS" if r.returncode == 0 else "FAIL",
                                                out[-1] if out else ""))
        if r.returncode != 0:
            print(r.stdout, r.stderr)
            bad += 1
    if sha(d / "GX9LDR.BIN") != sha(BIN):
        print("  x the card BIN does not hash equal to out/GX9LDR_NAVV27.BIN")
        bad += 1

    print("\nverifying the card in unicorn (the publisher is the contract mock)")
    sys.path.insert(0, str(HERE))
    import navv27_harness as H                                  # noqa: E402
    import test_novanav_keys as T                               # noqa: E402
    card_cfg = (d / "NOVAHOLD.CFG").read_bytes()
    m = H.boot(blob, card_cfg)
    H.step(m, 4)                                  # run at frame 2; no budget release yet
    # the card holds FRAMES=6000, so the log file is not written yet -- read the payload's own
    # psset line buffer (exactly the line the log will carry).
    syms = H.load_syms(HERE / "out" / "navanav.nm.txt")
    line = bytes(m.uc.mem_read(syms["ps_line_buf"], 360)).split(b"\0")[0].decode("latin-1")
    checks = [
        ("verdict HOOKED", H.tok(m, "verdict") == "HOOKED"),
        ("psset=0x11/0x01", "psset=0x11/0x01" in line),
        ("orig=0x0b/0x01", "orig=0x0b/0x01" in line),
        ("pub=1", " pub=1 " in line),
        ("sync=eep:mir:eff=ok", "sync=eep:mir:eff=ok" in line),
        ("mask=ok", "mask=ok" in line),
        ("EEP+2/+3 = 0x11/0x01", m.eep_word() == b"\x11\x01"),
        ("RAM+2/+3 = 0x11/0x01", m.ram_word() == b"\x11\x01"),
        ("eff+0x47C/D = 0x11/0x01", m.eff_word() == b"\x11\x01"),
        ("one publisher entry", m.pub_stub_hits == 1),
        ("a:\\NAVPS27.ORIG saved", H.orig_file(m)[:4] == b"PS27" and H.orig_file(m)[4:6] == b"\x0b\x01"),
        ("a:\\NAVPS27.LOG written", b"psset=" in H.ps_log(m)),
        ("guard=1 in the summary", any("guard=1 win=1" in ln for ln in m.logtext().splitlines())),
        ("no psprobe= field", "psprobe=" not in m.logtext()),
        ("the LUT face is off", "lutprobe=" not in m.logtext()),
    ]
    for what, ok in checks:
        print("  %s %s" % ("PASS" if ok else "FAIL", what))
        if not ok:
            bad += 1
    print("  psset line: %s" % line)

    print()
    if bad:
        print("CARD FAIL")
        return 1
    print("CARD PASS -- %s: one card, one BIN, PSTYLE_SET=1 through the publisher mock" % CARD)
    return 0


if __name__ == "__main__":
    sys.exit(main())
