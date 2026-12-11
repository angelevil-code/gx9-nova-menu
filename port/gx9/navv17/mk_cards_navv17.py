#!/usr/bin/env python3
"""mk_cards_navv17.py -- build the TWO navv17 desktop cards (the fuse is cancelled).

  GX9卡-navv17-全功能   OSDOFF=1 MUTEKEY=2 REAL=1 P9REAL=1 UIHOOK=1 UIQ=1 LUTHOOK=1
                        FUSE=0 (RETIRED) SAFE=1 IDGATE=1
  GX9卡-navv17-零写     REAL=0 P9REAL=0 P23L1=0 UIHOOK=0 UIQ=0 LUTPROBE=0 LUTHOOK=0 MUTEKEY=0
                        FUSE=0 (RETIRED) SAFE=1 IDGATE=1  (the menu is drawn, no camera setting
                        is written)

WHY ONLY TWO CARDS: there is no fuse to test.  A "熔断测试" card would test a feature that does
not exist; what used to be the fuse-test card is now covered by test_navv17_no_fuse.py, which
plants 23 stale navv16 shapes and proves every one of them is inert.

Every card is validated with port/gx9/check_card_cfg.py, the BIN with kit/payload_seal.py verify,
and booted ONCE in unicorn with its own CFG.  The card text says exactly what recovery is:
menu does not appear -> pull the card, or delete/rename GX9LDR.BIN.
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
BIN = OUT / "GX9LDR_NAVV17.BIN"
PACK = OUT / "NOVALANG_NAVV17.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

CFG = """# navv17 {which}：navv17 取消跨开机崩溃熔断；FUSE 键仅为旧卡兼容，置 1 也不生效
HOOK=1
DRAW=1
PROBE=0
FRAMES=6000
HOLD=0
SETTLE=3000
OSDOFF={osdoff}
MUTEKEY={mutekey}
REAL={real}
P9REAL={p9real}
P9L1={p9l1}
P23L1={p23l1}
P0L1=1
KEYADDR=0x062191A8
KEY_UP=0x08
KEY_PREV=0x40
KEY_DOWN=0x10
KEY_NEXT=0x20
KEY_SET=0x1000
KEY_BACK=0x480
UIHOOK={uihook}
UIQ={uiq}
UITEST=0
LUTHOOK={luthook}
LUTPROBE={lutprobe}
L1A2STEP=0
# navv17：FUSE 已取消（保留键只为让旧卡不报未知）；SAFE/IDGATE 是只读闸门，默认开
FUSE=0
SAFE=1
IDGATE=1
"""

COMMON_TAIL = """\
════ navv17：取消跨开机崩溃熔断（FUSE）════
  本卡：{which}　　CFG：{osd_line}

【为什么没有熔断】
  navv15 的 64 B 单槽计数被一次写坏就永久拒绝；navv16 的双槽 + 账本又引入新的误锁
  （账本每次追加都是"截断+整文件重写"，掉电可能丢掉 RESET 行，让旧失败复活）。
  这块 FAT 没有 fsync、没有 rename，打开写入会截断整个文件 —— 在它上面做"跨开机计数"
  没有可靠的原语。三轮修补各开一个新洞，所以 navv17 直接取消它。
  完整论证见 reports/navv17-decision.md。

【菜单不出现怎么办（最重要）】
  1. 先关机、拔卡。没有卡， flashed loader 的 fs_open("a:\\GX9LDR.BIN") 会失败，
     相机自动走原厂固件路径 —— 相机不会变砖。
  2. 把卡插到电脑，把 GX9LDR.BIN 删除、或改名为 GX9LDR.OFF。再插卡开机就是原厂菜单。
  3. 没有电脑时：拔着卡开机也能用相机；回家再删。

【如果画面卡住 / 按键没反应】
  · Fn2 或 AF/AE LOCK 退出；本卡 HOLD=0（不按时间超时），FRAMES=6000 仍按帧数释放；
  · 直接拨电源关机；RAM 载荷断电即恢复；
  · 连电源键都不响应：拔电池 10 秒（RAM 与 I-cache 一起清空）。
  · 本版纯 RAM 的首帧期限：装钩后第一次显示回调若是 30 秒或更晚才来，载荷会恢复全部
    站点并让这一帧照常走，日志 late=1。它不能穿过一次重启（RAM 里没有东西能），
    所以"崩了会自己停"这件事本版不承诺；恢复就是上面第 1/2 条。

【卡上的闸门（只读，不会自己写文件）】
  · A:\\GX9SAFE.TXT：只要这个文件存在（内容随便），本卡就一个钩子都不装。
    日志 refuse=safefile why=0x32。想恢复：删掉这个文件。
  · IDGATE=1：固件版本字、机型串 "DC-GX9"、要打的站点原值任一不符 → refuse=idgate。
  · FUSE=0：本版没有 A:\\GX9BOOT.RUN / GX9FAIL.LOG / GX9FUSE.RESET，也不会读它们。
    navv16 留下的这些文件是死文件，删不删都不影响本版。

【放卡】卡根 {nfiles} 个文件：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾）
  NOVAHOLD.CFG   {cfg_len:,} B（{osd_line}）
  NOVALANG.BIN   {pack_len:,} B（中文语言包，与 navv10..navv16 逐字节相同）
  怎么用.txt      本文件

【未证实 / 安全边界】
  · 真机未跑：所有结论来自固件字节 + RAM dump + unicorn；navv17 没有真机飞行。
  · 本版不会因为卡上任何"计数/账本/复位"文件而拒绝；唯一会让本卡沉默的卡文件是
    人自己放的 GX9SAFE.TXT（以及 IDGATE 检查到的固件/站点不符，那是保护不是误锁）。
  · 卡上的 NOVAHOLD.LOG / NOVAUI.CFG 仍会被写（日志与设置）。它们不是安全决策的输入：
    日志没有任何读取方；设置文件解析失败就回默认值。掉电最多丢一条日志/一个设置值。
  · 换卡 = 换一份完全独立的配置；本版没有跨卡共享状态。
"""

CARDS = [
    dict(name="GX9卡-navv17-全功能", real=1, p9real=1, p9l1=1, p23l1=1, osdoff=1, mutekey=2,
         uihook=1, uiq=1, luthook=1, lutprobe=0, which="全功能", nfiles=4,
         osd_line="OSDOFF=1 + MUTEKEY=2 + REAL=1 + P9REAL=1 + UIHOOK=1 + UIQ=1 + LUTHOOK=1 + "
                  "FUSE=0(取消) + SAFE=1 + IDGATE=1"),
    dict(name="GX9卡-navv17-零写", real=0, p9real=0, p9l1=0, p23l1=0, osdoff=1, mutekey=0,
         uihook=0, uiq=0, luthook=0, lutprobe=0, which="零写（只读）", nfiles=4,
         osd_line="REAL=0 + P9REAL=0 + P23L1=0 + UIHOOK=0 + UIQ=0 + LUTHOOK=0 + MUTEKEY=0 + "
                  "FUSE=0(取消) + SAFE=1 + IDGATE=1"),
]

# ---- the 3D-LUT image window the full-function card's LUTHOOK=1 reads ---------------------------
LUT_WIN, LUT_WIN_LEN = 0x07380000, 0x00200000
LUT_IMG0, LUT_IMG1, LUT_STRIDE, LUT_SEC, LUT_SIG = 0x0738D028, 0x0739D888, 0x210C, 0x14E4, 0xB70


def _section_addr(kind, idx):
    return (LUT_IMG1 if kind else LUT_IMG0) + idx * LUT_STRIDE + LUT_SEC


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify_cards(blob: bytes, cases) -> int:
    sys.path.insert(0, str(HERE))
    import navv17_harness as N                     # noqa: E402
    import navv12_harness as P                     # noqa: E402
    import test_novanav_keys as T                  # noqa: E402
    syms = {}
    nm = HERE / "out" / "navanav.nm.txt"
    for line in nm.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "Tt":
            syms[parts[2]] = int(parts[0], 16)

    class FullCardMachine:
        @staticmethod
        def make(cfg):
            m = P.UiMachine(blob, cfg, syms=syms)
            uc = m.uc
            uc.mem_map(LUT_WIN, LUT_WIN_LEN)
            uc.mem_write(LUT_WIN, b"\x00" * LUT_WIN_LEN)
            for kind in (0, 1):
                for idx in (0, 1):
                    a = _section_addr(kind, idx)
                    uc.mem_write(a, struct.pack("<I", 0))
                    uc.mem_write(a + 4, struct.pack("<BH", 0x05, 0))
                    uc.mem_write(a + 8, struct.pack("<I", 0x0C))
                    uc.mem_write(a + LUT_SIG,
                                 bytes([0x01, 0x02, 0x03, 0x4C, 0x04, 0x58, 0x33, 0x4C]))
            return m

    bad = 0
    for name, cfg, want in cases:
        if want == "full":
            m = FullCardMachine.make(cfg)
            T.write_key(m, 0)
            m.entry()
            # UiMachine is not the fuse/IO machine; the absence of the files and of the log
            # fields is the proof here (the full I/O counter is asserted for the zero-write card).
            fuse_io = not any(p in m.files for p in
                              (N.FUSE_PATH, N.LOG_PATH, N.RESET_PATH, N.RESET_DONE_PATH))
        else:
            m = N.boot(blob, cfg)
            fuse_io = all(m._io(p) == {"open": 0, "read": 0, "write": 0, "close": 0, "remove": 0}
                          for p in (N.FUSE_PATH, N.LOG_PATH, N.RESET_PATH, N.RESET_DONE_PATH))
        la = m.logtext()
        base = (N.logtok(la, "verdict") == "HOOKED"
                and N.logtok(la, "refuse") == "-"
                and " fuse=" not in la
                and m.u32(N.FUNNEL) != N.FUNNEL_ORIG
                and fuse_io
                and not any(p in m.files for p in (N.FUSE_PATH, N.LOG_PATH, N.RESET_PATH)))
        if want == "readonly":
            ok = base and m.disp == [] and m.writes == []
        else:
            ok = base
        print(f"  verify {name}: {'PASS' if ok else 'FAIL'}  "
              f"(verdict={N.logtok(la,'verdict')} refuse={N.logtok(la,'refuse')} "
              f"disp={len(m.disp)} writes={len(m.writes)} fuse_io={'0' if fuse_io else 'NONZERO'})")
        if not ok:
            print("   log:", la[:260].replace("\n", " | "))
            bad += 1
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true", help="replace an existing card directory")
    a = ap.parse_args()
    desk = Path(a.desktop)

    if not BIN.exists():
        raise SystemExit(f"missing {BIN} -- run build_navv17.sh first")
    blob = BIN.read_bytes()
    if blob[:4] != b"GXLD":
        raise SystemExit("the card BIN is not a GXLD image")
    size = int.from_bytes(blob[4:8], "little")
    if len(blob) != size + TRAILER or blob[size:size + 4] != b"GX9S":
        raise SystemExit(f"not the sealed artefact: {len(blob)} B, size word {size}, "
                         f"trailer {blob[size:size + 4]!r}")
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify",
                        str(BIN)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("kit/payload_seal.py verify failed on the card BIN")
    pack = PACK.read_bytes()
    if len(pack) != PACK_LEN or sha(PACK) != PACK_SHA:
        raise SystemExit(f"the language pack is {len(pack)} B {sha(PACK)} -- want {PACK_LEN} B "
                         f"{PACK_SHA}")
    print(f"artefact {BIN.name}: {len(blob):,} B (raw {size:,} + {TRAILER}) sha256={sha(BIN)}")
    print(f"pack     {PACK.name}: {len(pack):,} B sha256={sha(PACK)}\n")

    bad = 0
    cases = []
    for spec in CARDS:
        d = desk / spec["name"]
        cfg = CFG.format(**spec).encode("utf-8")
        txt = COMMON_TAIL.format(bin_len=len(blob), raw_len=size, trailer=TRAILER,
                                 cfg_len=len(cfg), pack_len=len(pack), **spec).encode("utf-8")
        if len(cfg) > 512:
            print(f"  x the CFG is {len(cfg)} B (the payload truncates over 512)")
            bad += 1
            continue
        if d.exists() and not a.force:
            print(f"  ! {d} already exists -- left alone (use --force to replace)")
            continue
        d.mkdir(parents=True, exist_ok=True)
        (d / "GX9LDR.BIN").write_bytes(blob)
        (d / "NOVAHOLD.CFG").write_bytes(cfg)
        (d / "NOVALANG.BIN").write_bytes(pack)
        (d / "怎么用.txt").write_bytes(txt)
        print(f"=== {spec['name']}")
        print(f"  GX9LDR.BIN   {len(blob):,} B  sha256={sha(d / 'GX9LDR.BIN')}")
        print(f"  NOVAHOLD.CFG {len(cfg)} B  {spec['osd_line']}")
        print(f"  NOVALANG.BIN {len(pack):,} B  sha256={sha(d / 'NOVALANG.BIN')}")
        print(f"  怎么用.txt    {len(txt):,} B")
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        r = subprocess.run([sys.executable, "-B", str(ROOT / "port" / "gx9" / "check_card_cfg.py"),
                            str(d / "NOVAHOLD.CFG")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=env)
        out = r.stdout.splitlines()
        print(f"  check_card_cfg: {'PASS' if r.returncode == 0 else 'FAIL'}  "
              f"{[ln for ln in out if ln.strip()][-1] if out else ''}")
        if r.returncode != 0:
            print(r.stdout, r.stderr)
            bad += 1
        if sha(d / "GX9LDR.BIN") != sha(BIN):
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV17.BIN")
            bad += 1
        cases.append((spec["name"], cfg, "readonly" if "零写" in spec["name"] else "full"))
        print()

    bad += verify_cards(blob, cases)
    if bad:
        print(f"FAIL -- {bad} problem(s)")
        return 1
    print("PASS -- two navv17 cards written; CFG checker PASS; sealed BIN verified;")
    print("        every card flown once in unicorn with its own CFG; no fuse file is created.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
