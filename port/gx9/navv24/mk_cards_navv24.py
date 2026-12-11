#!/usr/bin/env python3
"""mk_cards_navv24.py -- build the TWO navv24 desktop cards.

  GX9卡-navv24-写-最小   RAMFUSE=1 REAL=1 (the navv19 写-最小 configuration, with the RAM fuse on)
  GX9卡-navv24-对照      RAMFUSE=0 (the control: navv19's flight, byte for byte)

The two cards differ in ONE line of NOVAHOLD.CFG.  That is the point: the 对照 card is the A/B
control for the fuse, so a bench session can put the same card body in the camera twice and only
change RAMFUSE.

Every card is validated with port/gx9/check_card_cfg.py (exit 0, six key masks present), the BIN
with kit/payload_seal.py verify, and the CFG is booted in unicorn:
  * 写-最小: verdict=HOOKED, ramfuse=1, bootok=1, fail=0, kept=0, user[0]=0/user[1]=0x4B4F564E;
  * 写-最小 with a preloaded fail_count=2: verdict=REFUSE, refuse=ramfuse, fail=2, ZERO stores in
    the firmware window, the paused sentence in the log;
  * 写-最小 after a simulated battery pull: HOOKED again, fail restarts at 1;
  * 对照: verdict=HOOKED, no RAMFUSE field at all, user[] still zeros.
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
BIN = OUT / "GX9LDR_NAVV24.BIN"
PACK = OUT / "NOVALANG_NAVV24.BIN"
PACK_LEN = 75008
PACK_SHA = "7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f"
TRAILER = 40

CFG = """# navv24 {which}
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
LUTPROBE=0
L1A2STEP=0
# 0 = 13 rows (page0 6 + page9 7); 1 = 12 rows (page9 drops 0x0022 Wind Cut)
WHITELIST_STRICT={strict}
FUSE=0
SAFE=1
IDGATE=1
RAMFUSE={ramfuse}
"""

# the six masks the task requires (and the four the shared checker insists on)
SIX_KEYS = ("KEY_UP=0x08", "KEY_PREV=0x40", "KEY_DOWN=0x10", "KEY_NEXT=0x20",
            "KEY_SET=0x1000", "KEY_BACK=0x480")

CARD_TAIL = """════ navv24：崩溃熔断搬进 RAM（loader_status），一个字节都不碰 FAT ════
  本卡：{which}　　CFG：{osd_line}

【为什么又做熔断（前三次怎么死的）】
  navv15（64 B 单槽）、navv16（双槽 + 追加账本）、navv17（取消）都要求"往卡上的 FAT 小文件
  做一次原子改写"。这块文件系统没有 fsync、没有 rename，fs_open(mode=1) 会截断整个文件
  （PAYLOAD-RULES 8，真机实测）。所以每一次都有一条"写坏就永久锁死"的方向：计数器被它要防的
  那次崩溃毁掉，卡从此被拒，只能拔电池 + 换卡。
  navv24 换的是**状态放哪**，不是算法：Luminol（S5，同品牌）把 consecutive_fail 放在 RAM
  0x07202000，MAX_FAILS=2 就回原厂。我们已经有现成的 32 B 槽：

      loader_status @ 0x03E9F100（闪存里的 loader stub 每次挂载都写 +0x00..+0x0F）
          +0x00 open_rc     stub 写
          +0x04 bytes_read  stub 写
          +0x08 ret         stub 写
          +0x0C tries       stub 写（数的是"所有启动"，不能当失败计数）
          +0x10 user[0]  ←  navv24 fail_count   （stub 从不碰）
          +0x14 user[1]  ←  navv24 boot_ok      （stub 从不碰）
          +0x18 user[2]、+0x1C user[3] 空着

【RAMFUSE 怎么工作（只有 RAM，零文件 IO）】
  装钩之前（SAFE、IDGATE 都过了之后）：
      fail_count >= 2                → 一个钩子都不装，日志 refuse=ramfuse fail=N
      boot_ok != 0x4B4F564E("NVOK")  → fail_count++（上一次装了但没跑到"成功"）
      然后把 boot_ok 清 0、fail_count 写成本次尝试号（1 或 2）——这就是本次"占用"标记
  成功（钩子已装 + 首帧已画完）：
      boot_ok = 0x4B4F564E，fail_count = 0
  于是：第 1 次崩（fail=1）→ 第 2 次崩（fail=2）→ **第 3 次插卡一个钩子都不装**。
  成功一次就把计数清零；拔电池（这 32 B 读回全 0）也清零，等于手动复位。
  整条路径不 open/read/write/remove 任何熔断文件——日志 NOVAHOLD.LOG 是唯一的卡写入。

【怎么从日志确认（NOVAHOLD.LOG，grep 这几个词）】
  refuse=ramfuse fail=2                 被熔断拒了；一个钩子都没装（stub=0 sitew=0）
  ramfuse_paused=1 msg=NOVA paused: 2 crashes. Pull battery to reset.
                                        同一句话也写在日志里（屏幕见下）
  ramfuse=1 fail=1 kept=0 bootok=0      本次是第 1 次尝试，还在装
  ramfuse=1 fail=2 kept=0 bootok=1      第 2 次尝试成功；RAM 现在是 boot_ok=NVOK、fail=0
  kept=1                                上电前 boot_ok 已经是 NVOK ⇒ **这块 RAM 确实保留了**
  kept=0                                上电前 boot_ok 不是 NVOK ⇒ 这块 RAM 被清过（见下）

【一个必须先知道的边界（真机未证）】
  0x03E9F100 在 `program` 段里面（运行时基址 0x03E80000，段内偏移 0x1F100），三级 loader 开机
  会把 program 段装进 RAM；1.54 的明文差分显示这 32 B 的内容就是**镜像里的内容**（我们这份是
  全 00）。所以"关机再开机（软开关）"很可能会把这块重新写成 00，和拔电池一样——那样的话，
  fail_count 跨不过一次重新开机，这个熔断**跨电源周期实际等价于无效**，只在"同一次开机内换了
  卡/重新挂载"时有效。
  本卡把这件事做成可测的：成功一次后（boot_ok=NVOK）关机再开机，看新日志的 kept=。
      kept=1 → RAM 保留了，熔断有效；
      kept=0 → RAM 被清了，熔断跨重启无效（此时不要指望它拦第三次）。
  这是本版最重要的一条"未证"，请不要在没有 kept=1 证据的情况下把它当保险。

【屏幕提示为什么没有】
  熔断判定发生在**任何钩子安装之前**（这正是"一个钩子都不装"的实现方式），所以那一刻payload
  还没有接管显示，无法在屏上画字；原厂 UI 会立刻覆盖。同一句话因此写进日志（msg=）。
  如果以后在"已接管之后"再判定，才可能上屏。

【放卡】卡根 {nfiles} 个文件：
  GX9LDR.BIN     {bin_len:,} B（封尾版 = 裸包 {raw_len:,} B + {trailer} B 自校验尾）
  NOVAHOLD.CFG   {cfg_len:,} B（{osd_line}）
  NOVALANG.BIN   {pack_len:,} B（中文语言包，与 navv10..navv19 逐字节相同）
  怎么用.txt      本文件

【门禁与优先级（都是只读）】
  SAFE=1    A:\\GX9SAFE.TXT 存在 → 零钩子启动，refuse=safefile。**优先于 RAMFUSE**，而且不动计数。
  IDGATE=1  固件版本字 / "DC-GX9" / 站点字（原值或本次飞行的钩子字）任一不符 → refuse=idgate，
            同样优先于 RAMFUSE、同样不动计数。
  RAMFUSE=1 上面两道都过了才看 fail_count；=0（默认）时那两个 user 字**不读也不写**，与 navv19 等价。

【菜单不出现 / 卡住怎么办（老办法仍然有效）】
  1. 先关机、拔卡。没有卡，flashed loader 的 fs_open("a:\\\\GX9LDR.BIN") 失败，相机走原厂路径。
  2. 卡插电脑：把 GX9LDR.BIN 删除或改名 GX9LDR.OFF，再插卡开机就是原厂菜单。
  3. 想彻底关掉熔断：把 NOVAHOLD.CFG 里的 RAMFUSE=1 改 0（或删掉这一行/整个文件，默认 0）。
  4. 被 refuse=ramfuse 拒了：拔电池 10 秒（这 32 B 清零），或换 RAMFUSE=0 的对照卡。

【本卡与对照卡（A/B）】
  写-最小 = RAMFUSE=1（本卡）；对照 = RAMFUSE=0（其余每一行完全相同）。
  对照卡就是 navv19 的行为；两张卡跑同一段流程，日志里"有没有 ramfuse 字段 / kept="就是答案。
"""

CARDS = [
    dict(name="GX9卡-navv24-写-最小", ramfuse=1, real=1, p9real=0, p9l1=0, p23l1=0, osdoff=1,
         mutekey=0, uihook=0, uiq=0, luthook=0, strict=0,
         which="写-最小 + RAMFUSE=1（页 0 六行可写）", which19="写-最小", nfiles=4,
         osd_line="RAMFUSE=1 + REAL=1 + P9REAL=0 + LUTHOOK=0 + MUTEKEY=0 + OSDOFF=1 + UIQ=0 + "
                  "WHITELIST_STRICT=0 + SAFE=1 + IDGATE=1"),
    dict(name="GX9卡-navv24-对照", ramfuse=0, real=1, p9real=0, p9l1=0, p23l1=0, osdoff=1,
         mutekey=0, uihook=0, uiq=0, luthook=0, strict=0,
         which="对照：RAMFUSE=0（与 navv19 逐字节等价）", which19="写-最小", nfiles=4,
         osd_line="RAMFUSE=0 + REAL=1 + P9REAL=0 + LUTHOOK=0 + MUTEKEY=0 + OSDOFF=1 + UIQ=0 + "
                  "WHITELIST_STRICT=0 + SAFE=1 + IDGATE=1"),
]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify_cards(blob: bytes, cases) -> int:
    sys.path.insert(0, str(HERE))
    import navv24_harness as R                        # noqa: E402
    import test_novanav_keys as T                     # noqa: E402

    bad = 0
    for name, cfg, want_fuse in cases:
        try:
            m = R.boot(blob, cfg, audit=True)
            if m.error:
                raise SystemExit("entry faulted: %s" % m.error)
            log = m.logtext()
            base = (R.logtok(log, "verdict") == "HOOKED" and R.logtok(log, "refuse") == "-")
            ck = [("verdict HOOKED, refuse=-", base)]
            if want_fuse:
                ck.append(("the log says ramfuse=1", R.logtok(log, "ramfuse") == "1"))
                ck.append(("bootok=1 (the success marker was written)", R.logtok(log, "bootok") == "1"))
                ck.append(("fail=1 on the first attempt", R.logtok(log, "fail") == "1"))
                ck.append(("kept=0 on a first-ever boot", R.logtok(log, "kept") == "0"))
                ck.append(("user[0]=0 / user[1]=NVOK after success",
                           m.ls_fail() == 0 and m.ls_ok() == R.BOOT_OK))
                ck.append(("only user[0]/user[1] were stored",
                           sorted({a for a, _, _ in m.ram_audit()}) == [0x03E9F110, 0x03E9F114]))
            else:
                ck.append(("no RAMFUSE field in the control log",
                           "ramfuse" not in log and "bootok=" not in log and "kept=" not in log))
                ck.append(("the control leaves user[] zeros", m.ls()[0x10:] == b"\x00" * 16))
                ck.append(("the control stores nothing in the block", m.ram_audit() == []))
            # every card is also checked against a preloaded fail=2 (fuse cards) / ignored (control)
            m2 = R.boot(blob, cfg, status=R.make_status(2, 0), audit=True)
            if want_fuse:
                l2 = m2.logtext()
                ck.append(("fail=2 -> refuse=ramfuse", R.logtok(l2, "refuse") == "ramfuse"))
                ck.append(("fail=2 -> fail=2 on the line", R.logtok(l2, "fail") == "2"))
                ck.append(("fail=2 -> zero firmware stores", m2.audit == []))
                ck.append(("fail=2 -> the paused sentence is in the log",
                           "NOVA paused: 2 crashes. Pull battery to reset." in l2))
                m3 = R.boot(blob, cfg, status=R.make_status(2, 0))
                m4 = R.next_boot(blob, cfg, m3, zero=True, audit=True)
                ck.append(("a zeroed block (battery pull) installs again",
                           R.logtok(m4.logtext(), "verdict") == "HOOKED"))
                ck.append(("after the pull the counter restarts at 1",
                           R.logtok(m4.logtext(), "fail") == "1"))
            for what, good in ck:
                print(f"  verify {name}: {'PASS' if good else 'FAIL'}  ({what})")
            if not all(g for _, g in ck):
                print("   log:", log[:300].replace("\\n", " | "))
                bad += 1
        except (SystemExit, Exception) as exc:            # noqa: BLE001
            print(f"  verify {name}: FAIL  ({type(exc).__name__}: {exc})")
            bad += 1
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--force", action="store_true", help="replace an existing card directory")
    a = ap.parse_args()
    desk = Path(a.desktop)

    if not BIN.exists():
        raise SystemExit(f"missing {BIN} -- run build_navv24.sh first")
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
    print(f"pack     {PACK.name}: {len(pack):,} B sha256={sha(PACK)}\\n")

    bad = 0
    cases = []
    for spec in CARDS:
        d = desk / spec["name"]
        cfg = CFG.format(**spec).encode("utf-8")
        txt = CARD_TAIL.format(bin_len=len(blob), raw_len=size, trailer=TRAILER,
                               cfg_len=len(cfg), pack_len=len(pack), **spec).encode("utf-8")
        if len(cfg) > 512:
            print(f"  x the CFG is {len(cfg)} B (the payload truncates over 512)")
            bad += 1
            continue
        missing = [k for k in SIX_KEYS if k.encode() not in cfg]
        print(f"  six key masks: {'PASS' if not missing else 'FAIL'}  "
              f"({', '.join(SIX_KEYS)})")
        if missing:
            bad += 1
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
            print("  x the card BIN does not hash equal to out/GX9LDR_NAVV24.BIN")
            bad += 1
        cases.append((spec["name"], cfg, spec["ramfuse"]))
        print()

    bad += verify_cards(blob, cases)
    if bad:
        print(f"FAIL -- {bad} problem(s)")
        return 1
    print("PASS -- two navv24 cards written; CFG checker PASS; sealed BIN verified;")
    print("        the RAMFUSE card succeeds/resets/refuses as designed; the control is navv19's.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
