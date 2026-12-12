#!/usr/bin/env python3
"""mk_cards_navv29.py -- the TWO navv29 desktop cards (one instrument, one all-off control).

  GX9卡-拍照LUT仪表   LUTINSTR=1 LUTHOOK=1 LUTSTR=4 REAL=0 (+ the INVERTED a:\\NOVALUT.BIN).
                       This is the measurement card: the three read-only probes count the LUT
                       consumer chain, the menu's "Snapshot" row (page 0, last row) writes
                       a:\\NAVINSTR.LOG, and the LUT engine feeds the inverted table into the
                       display chain so "does the photo carry the look?" can be judged from the
                       journal's unit=1 counters instead of from a JPEG guess.
                       OSDOFF is 0 ON PURPOSE: the instrument's three trampolines live in the
                       28-byte OSDOFF slot.
  GX9卡-navv29-全关     every new switch at its off value: LUTINSTR=0 keeps navv26's flight byte
                       for byte (the equivalence suite proves it; this script re-checks it in
                       unicorn against out/GX9LDR_NAVV26.BIN).

Each card gets GX9LDR.BIN / NOVAHOLD.CFG / NOVALANG.BIN / 怎么用.txt (8.3-safe names, no
subdirectories).  The instrument card also gets NOVALUT.BIN (2948 B, Y'=63-Y, Cb/Cr identity,
sha256 pinned below -- the file the JPEG experiment generated and verified).

Every CFG is validated by check_cfg_navv29.py with its profile, the BIN by kit/payload_seal.py,
and both cards are booted in unicorn.

usage: python port/gx9/navv29/mk_cards_navv29.py [--desktop DIR] [--force]
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OUT = ROOT / "out"
BIN = OUT / "GX9LDR_NAVV29.BIN"
PACK = OUT / "NOVALANG_NAVV29.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40
PARENT26 = OUT / "GX9LDR_NAVV26.BIN"
PARENT26_SHA = "3c1df6ae8d5dfca57e46846d3ebccebb22b7112c27f783aacdc09c4a385537f2"
LUT = OUT / "lut-jpeg-test" / "NOVALUT.BIN"
LUT_LEN = 2948
LUT_SHA = "6cbcb8adf831fc1e98487cf766de462169bf1311022e4171da099f599d189408"

# the key masks are the DEFAULT ones (KEY_BACK=0x80, KEY_AFAE=0x400): a single Fn2 press is
# navv19's plain release, and the 2 s hard exit really needs BOTH keys.  The navv26 main card uses
# KEY_BACK=0x480 (the union), which makes one Fn2 press look like the combo -- wrong for a card
# whose whole job is "press SET, shoot, press SET".
CFG = """# navv29 instrument card (see the txt)
HOOK=1
DRAW=1
PROBE=0
FRAMES={frames}
HOLD=0
SETTLE=3000
OSDOFF={osdoff}
MUTEKEY=0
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
KEY_BACK=0x80
KEY_AFAE=0x400
UIHOOK=0
UIQ=0
UITEST=0
LUTPROBE={lutprobe}
LUTHOOK={luthook}
LUTSTR={lutstr}
LUTINSTR={lutinstr}
SUBMIT_GUARD=0
GUARD_WIN=1
GUARD_MEASURE=0
PSTYLE_PROBE=0
PSTYLE_ITEM=0x001F
PSTYLE_VALUE=0x0000
EXITWATCH=1
UNINSTALL=0
FUSE=0
SAFE=1
IDGATE=1
"""

CARDS = [
    dict(name="GX9卡-拍照LUT仪表", profile="instr",
         which="仪表卡：只读计数 + 反相 LUT，回答“拍照时 LUT 段有没有被推给硬件”",
         real=0, p9real=0, osdoff=0, luthook=1, lutprobe=0, lutstr=4, lutinstr=1, frames=6000,
         lut=True,
         line="LUTINSTR=1 LUTHOOK=1 LUTSTR=4 REAL=0 OSDOFF=0（+ 反相 NOVALUT.BIN）"),
    dict(name="GX9卡-navv29-全关", profile="off",
         which="对照卡：LUTINSTR=0 == navv26 逐字节等价",
         real=0, p9real=0, osdoff=0, luthook=0, lutprobe=0, lutstr=0, lutinstr=0, frames=6000,
         lut=False,
         line="LUTINSTR=0 LUTHOOK=0 LUTPROBE=0 LUTSTR=0 REAL=0 SUBMIT_GUARD=0 "
              "PSTYLE_PROBE=0 UNINSTALL=0（SAFE=1 IDGATE=1 保持默认）"),
]

CARD_TAIL = """════ navv29：一台“只读”仪表 —— 拍照时 LUT 段到底有没有被推给硬件 ════
  本卡：{which}
  CFG：{line}

【这张卡回答什么问题】
  GX9 把 3D LUT 拆成“生产者”（0x041C7E80，每张照片都重建 section）和“消费者”
  （apply 0x0403E990 → committer → bank 0x040466C4 / staging 0x04046828）。静态分析证明
  消费者只挂在显示链上（拍照片的链在重建 section 之后没有任何推硬件的调用）。
  但静态看不见“运行时另一条路”——所以这卡装三个【只读】探针，只计数：
      ap_calls  = 0x0403E990 被调用次数（按 section 的 unit 分 ap_u0/ap_u1）
      up_calls  = 0x04046828 被调用次数（按描述符的 unit 分 up_u0/up_u1）
      bnk_calls = 0x040466C4 被调用次数（按描述符的 unit 分 bnk_u0/bnk_u1，记最后一次 r0/r1）
  关键：取景是 unit=0，拍照是 unit=1（0x041C7E80 把 record 的 kind 归一成 0/1）。
  所以要看的是 ap_u1 / up_u1 / bnk_u1 有没有动，不是总数 —— 显示链在持屏期间一直在跑，
  总数本来就会涨（真机日志 frames=410/27.4 s）。

【上机三步（照做，别跳）】
  1  插卡开机。菜单开在第 1 页（Interface）。屏幕是 NOVA 的冻结帧 + 菜单，不是实时取景。
  2  按 ↓ 到最后一行 “Snapshot”，按 SET —— 提示行出现 “Snap BEFORE written”。
     （第一次按 = 拍前，第二次 = 拍后，之后交替；提示行会说明刚写的是哪一个。）
  3  直接按快门拍一张（持屏期间相机照常拍；不要按 Fn2/不要退出菜单，那会还原全部钩子）。
     拍完再按一次 SET —— 提示行 “Snap AFTER written”。
  做完再按 Fn2（单按 = 退出并还原相机标准状态），或菜单最后一页 “Exit NOVA”。

【日志怎么看】
  卡根目录 a:\\NAVINSTR.LOG，每次快照一个块，每行都以 ph=before / ph=after 开头：
    ph=before v=1 sn=0 t=... inst=0x00000000 ap=.. up=.. bnk=.. apu0=.. apu1=.. upu0=..
    ph=before aplr n=.. lr0=0x........ ...            ← 出现过的 apply 返回地址
    ph=before ap lr=... sec=... unit=.. flags=.. ...  ← 最后一次 apply 看到的 section
    ph=before up r0=... unit=..                       ← 最后一次 staging 上传
    ph=before bnk r0=... r1=... unit=.. value=..      ← 最后一次 bank 控制字（unit 决定哪个 bank）
    ph=before img pool=0 idx=0 sec=0x... unit=.. ...  ← 三个池里的 section 头 + 签名
    ph=before stage +00 ........                       ← 0x05EEE9FC 起 64 B staging
  把“拍后”块和“拍前”块逐项相减，只看：
    · ap_u1 / up_u1 / bnk_u1 有没有增加；
    · aplr 里有没有出现新的（不在拍前列表里的）返回地址；
    · img 行里拍照池（pool=1）的 unit 是否变成 1。
  三种结果：
    A  三个 unit=1 计数全不动、aplr 没有新值
       → 拍照链完全没有推硬件。H4 成立：编码器不读这张表。
         “照片带 look”必须换路线：PS 0x0c 指针 / 编码前再注入，而不是指望 bank。
    B  任一 unit=1 计数增加（尤其 bnk_u1 / up_u1）
       → 有一条静态没找到的运行时路径真的把 stills 段推给了硬件（H2）。顺着 bnk 行里的
         r0/r1 与 aplr 的新 LR 找注入点——那就是照片带 look 的正确位置。
    C  unit=1 不动但 aplr 出现新 LR
       → 有新调用者，但它推的是 unit=0 的段（或还没走到推硬件）。把那一行原样贴回来。

【退出 / 回到相机标准状态】
  · Fn2 单按 = navv19 的退出（无提示帧）；菜单最后一页 “Exit NOVA” = 带提示帧 + 回读报告。
  · 成功标志：屏幕 “Restored: OK”；a:\\NOVAHOLD.LOG 里 exit=… released=1 restore=ok
    rbad=0，且 site= 行里三个探针地址都是 want==got。
  · 拔卡约 2 秒后看门狗也会还原。兜底：关机拔电池 ≥2 分钟（所有站点都在 RAM）。
  · 注意：退出会把 LUT 段一起还原，所以“拍前/拍后”必须同一次持屏内完成。

【本卡额外文件】
  {lutline}

【安全边界（明说）】
  · 只写 RAM：没有闪存写、没有 0x70、没有 0x40000000。三个探针除了自己的 4 字节分支字
    之外不写任何固件字节，分支字由释放路径原样写回并回读。
  · 真机未跑：本卡的结论来自真固件字节 + unicorn + 真机日志（navv26 totalcard）；
    上机先看 a:\\NOVAHOLD.LOG 的 verdict=/instr=/rel=，异常就关机拔电池 ≥2 分钟。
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
    import navv29_harness as H                       # noqa: E402
    parent = PARENT26.read_bytes()
    bad = 0
    for name, cfg, profile in cases:
        print("  -- %s" % name)
        checks = []
        try:
            files = {b"a:\\NOVALUT.BIN": LUT.read_bytes()} if profile == "instr" else {}
            m = H.boot(blob, cfg, files=files)
            log = m.logtext()
            tok = lambda k: H.H26.tok(m, k)                                   # noqa: E731
            checks.append(("verdict HOOKED", tok("verdict") == "HOOKED"))
            checks.append(("refuse=-", tok("refuse") in (None, "-")))
            checks.append(("acl_tsk: one watchdog task", len(m.acre) == 1))
            if profile == "instr":
                checks.append(("instr=1 instrst=0x00", tok("instr") == "1"
                               and tok("instrst") == "0x00"))
                checks.append(("three sites patched",
                               all(m.r32(x) != o for x, o in zip((0x0403E990, 0x04046828,
                                                                  0x040466C4),
                                                                  (0xB088B510, 0x43F0E92D,
                                                                   0x68028881)))))
                checks.append(("a:\\NAVINSTR.LOG exists with a ph=boot line",
                               b"a:\\NAVINSTR.LOG" in m.files
                               and m.files[b"a:\\NAVINSTR.LOG"].startswith(b"ph=boot")))
                checks.append(("the inverted LUT is loaded (lutcard=1 lutstr=4)",
                               tok("lutcard") == "1" and tok("lutstr") == "4"))
                checks.append(("no leftover word", tok("instrleft") == "0"))
                checks.append(("no camera write (REAL=0: no p0rd= line)",
                               "p0rd " not in log))
                checks.append(("OSDOFF is off (the slot is the instrument's)",
                               tok("osdoff") == "0"))
            else:
                b = H.boot(parent, cfg)
                def mask(t):
                    t = re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", t.replace("\r", ""))
                    return re.sub(r"cfg=\d+", "cfg=#", t)
                checks.append(("log == navv26 after masking gxld=/cfg=",
                               mask(log) == mask(b.logtext())))
                checks.append(("framebuffer == navv26", m.fb_snapshot() == b.fb_snapshot()))
                checks.append(("site words == navv26", m.site_words() == b.site_words()))
                checks.append(("store audit == navv26", m.writes == b.writes))
                checks.append(("no instrument journal", b"a:\\NAVINSTR.LOG" not in m.files))
                checks.append(("no instr token", "instr=" not in log))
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
        raise SystemExit("missing %s -- run build_navv29.sh first" % BIN)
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
    if not LUT.exists() or LUT.stat().st_size != LUT_LEN or sha(LUT) != LUT_SHA:
        raise SystemExit("missing/changed %s -- want %d B sha256 %s" % (LUT, LUT_LEN, LUT_SHA))
    print("artefact %s: %d B (raw %d + %d) sha256=%s" % (BIN.name, len(blob), size, TRAILER,
                                                         sha(BIN)))
    print("pack     %s: %d B sha256=%s" % (PACK.name, len(pack), sha(PACK)))
    print("LUT      %s: %d B sha256=%s (inverted Y'=63-Y)" % (LUT.name, LUT_LEN, LUT_SHA))
    print()

    bad = 0
    cases = []
    for spec in CARDS:
        d = desk / spec["name"]
        cfg = CFG.format(**spec).encode("utf-8")
        lutline = ("a:\\NOVALUT.BIN —— 反相 3D LUT（2948 B，Y'=63-Y、Cb/Cr 恒等）。"
                   "没有它 LUTHOOK=1 会报 lutcard=0 且不写 section。"
                   if spec["lut"] else
                   "（本卡不需要 NOVALUT.BIN：LUTINSTR=LUTHOOK=0，整卡 == navv26）")
        txt = CARD_TAIL.format(bin_len=len(blob), raw_len=size, trailer=TRAILER,
                               cfg_len=len(cfg), pack_len=len(pack),
                               lutline=lutline, **spec).encode("utf-8")
        if len(cfg) > 512:
            print("  x the CFG is %d B (the payload truncates over 512)" % len(cfg))
            bad += 1
            continue
        if d.exists() and not a.force:
            print("  ! %s already exists -- left alone (use --force to replace)" % d)
            continue
        d.mkdir(parents=True, exist_ok=True)
        (d / "GX9LDR.BIN").write_bytes(blob)
        (d / "NOVAHOLD.CFG").write_bytes(cfg)
        (d / "NOVALANG.BIN").write_bytes(pack)
        (d / "怎么用.txt").write_bytes(txt)
        if spec["lut"]:
            (d / "NOVALUT.BIN").write_bytes(LUT.read_bytes())
        print("=== %s" % spec["name"])
        print("  GX9LDR.BIN   %d B  sha256=%s" % (len(blob), sha(d / "GX9LDR.BIN")))
        print("  NOVAHOLD.CFG %d B  %s" % (len(cfg), spec["line"]))
        print("  NOVALANG.BIN %d B  sha256=%s" % (len(pack), sha(d / "NOVALANG.BIN")))
        if spec["lut"]:
            print("  NOVALUT.BIN  %d B  sha256=%s" % (LUT_LEN, sha(d / "NOVALUT.BIN")))
        print("  怎么用.txt    %d B" % len(txt))
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        for prof in (spec["profile"], None):
            args = [sys.executable, "-B", str(HERE / "check_cfg_navv29.py"),
                    str(d / "NOVAHOLD.CFG")]
            if prof:
                args += ["--profile", prof]
            r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=env)
            out = [ln for ln in r.stdout.splitlines() if ln.strip()]
            print("  check_cfg_navv29%s: %s  %s" % (" --profile %s" % prof if prof else "",
                                                    "PASS" if r.returncode == 0 else "FAIL",
                                                    out[-1] if out else ""))
            if r.returncode != 0:
                print(r.stdout, r.stderr)
                bad += 1
        if sha(d / "GX9LDR.BIN") != sha(BIN):
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV29.BIN")
            bad += 1
        cases.append((spec["name"], cfg, spec["profile"]))

    print("\nverifying the cards in unicorn (all-off is compared with the released navv26)")
    bad += verify_cards(blob, cases)
    print()
    if bad:
        print("CARD FAIL")
        return 1
    print("CARD PASS -- %d cards, one BIN, the instrument card carries the inverted LUT" % len(CARDS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
