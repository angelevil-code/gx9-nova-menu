#!/usr/bin/env python3
"""mk_cards_navsub.py -- build the two desktop cards for the navsub experiment.

  card/GX9卡-sub表实验-安全/   SUB0=0 (read-only baseline: row/eep/hole/gate_pre, ZERO writes)
  card/GX9卡-sub表实验-提交/   SUB0=1 SUBVAL=0 (first flight: value 0, net change 0)

Each card gets GX9LDR.BIN (a byte copy of out/GX9LDR_NAVSUB.BIN), NOVAHOLD.CFG and 怎么用.txt;
NOVALANG.BIN is copied from an existing desktop card so the boot loader sees the same card shape
as every other payload.  The same two directories are mirrored to the Desktop.

The CFGs are validated with the shared checker: python port/gx9/check_card_cfg.py <cfg>
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BIN = ROOT / "out" / "GX9LDR_NAVSUB.BIN"
DESKTOP = Path.home() / "Desktop"
LANG_SRC = DESKTOP / "GX9卡-探针v3-安全" / "NOVALANG.BIN"
if not LANG_SRC.is_file():
    LANG_SRC = DESKTOP / "GX9卡-设置闭环" / "NOVALANG.BIN"

SAFE_CFG = """# NOVA-GX9 NAVSUB · 安全档（SUB0=0 只读基线，零写）
# 只读：页 0 的 0x7C 行、eep+0x88、mirror+0x3910、成功闩锁、表区、闸门预检。
# 本档对相机内存一个字节都不写（ns_store32 在 SUB0=0 时不可达，离线 unicorn 写钩子已证）。
PROBE=1
SUB0=0
SUBVAL=0
SETTLE=3000
"""

COMMIT_CFG = """# NOVA-GX9 NAVSUB · 提交档（SUB0=1 SUBVAL=0 首飞：表值 0，净变化 0）
# 七步：预检 -> 写表 -> 写 sub -> 再预检 -> 固件 level-2 提交 -> 读 eep bit9 -> 恢复。
PROBE=1
SUB0=1
SUBVAL=0
SETTLE=3000
"""

HOW_SAFE = """NOVA-GX9 NAVSUB —— 安全档（SUB0=0，只读基线）
================================================

一、这张卡上有什么（卡根目录，8.3 文件名）
------------------------------------------
  GX9LDR.BIN      = out/GX9LDR_NAVSUB.BIN 改名而来；唯一被替换的文件
  NOVAHOLD.CFG    本目录这份（PROBE=1 SUB0=0 SUBVAL=0 SETTLE=3000）
  NOVALANG.BIN    沿用以前那张卡的；本载荷不显示任何字
  跑完卡根会多出 NOVAHOLD.LOG —— 唯一产物。

二、怎么跑
----------
  1. 卡插进相机，开机，等相机正常起来（载荷在卡挂载回调里跑；settle 3 秒，屏幕保持原样）。
  2. 再等 3 秒，关机，取卡，把 NOVAHOLD.LOG 拷到电脑。
  3. 解析：python port/gx9/navsub/parse_navsub.py NOVAHOLD.LOG

三、这一档要看的四样东西（都是只读）
------------------------------------
  1) 页 0 的 0x7C 行还是原样：
       [sub] snap row=05EB0990:0104007C00000000 sub=00000000 ...
     行 = {id 0x7C, state 4, type 1, sub 0} 才是干净起点。
  2) eep+0x88 的 bit9 = 0（本实验的硬判据；mirror+0x3910 是派生字段，只做参考）：
       [sub] snap ... eep=03EAF088:071A0000 eep_bit9=0 ...
  3) 表区是 FF 空洞：
       [sub] hole_pre=03E9F200:FFFFFFFF,...（8 个 FFFFFFFF）
  4) 闸门预检必须为 0（改前是 0；若为 1 说明这行已经被别的路打开，提交档会直接 abort）：
       [sub] gate_pre=0 gate_pre3=0 expect=0
  最后一行应为：[sub] readonly=1 writes=0 done=1

四、判据与下一步
----------------
  * 只要 gate_pre=0、eep_bit9=0、表区 FF、行 sub=0：可以飞“提交档”。
  * gate_pre=1：先别飞提交档！把日志带回来（说明有别的路径已经让闸门放行）。
  * 本档零写：离线 unicorn 写钩子覆盖 0x03E00000..0x0A000000，SUB0=0 全程 0 写。
"""

HOW_COMMIT = """NOVA-GX9 NAVSUB —— 提交档（SUB0=1 SUBVAL=0，首飞：表值 0，净变化 0）
====================================================================

一、这张卡上有什么（卡根目录，8.3 文件名）
------------------------------------------
  GX9LDR.BIN      = out/GX9LDR_NAVSUB.BIN 改名而来
  NOVAHOLD.CFG    本目录这份（PROBE=1 SUB0=1 SUBVAL=0 SETTLE=3000）
  NOVALANG.BIN    沿用以前那张卡的
  跑完卡根会多出 NOVAHOLD.LOG。

二、它做什么（严格按 reports/sub-zero-revive-2026-12-09.md §3 的顺序，一步一日志）
-------------------------------------------------------------------------------
  1. 纯读预检 p_call(0x0413F891, 2, 0x05EB08E0, 0x7C, 0)  期望 0（gate_pre）
  2. 0x03E9F200 先写 32 B 0xFF，再写 24 B 表 {0,4},{3,4},{FFFF}；回读 24 B
  3. 0x05EB0994 = 0x03E9F200；回读
  4. 再预检，期望 1（gate_post）
  5. G_BLOCK {page 0,item 0x7C,value 0,level 2,table 0x05EB08E0} -> p_call(0x04270043)
     成功收尾 0x41AFE5E 会把闩锁 0x061293F8 置 1：调用前清 0，调用后读 1 = case 体真的跑了
     拒的副作用 0x41A555E 不应进入：调用前一步用同样的参数查过闸门=1，且行/表逐字节复核
  6. 读 0x03EAF088 bit9：value 0 -> 应保持 0（净变化 0）；随后立即复核
  7. 恢复：0x05EB0994 -> 0、表区 -> 32 B FF、eep/mirror 位回基线、G_BLOCK 复原；全部复核

三、怎么跑
----------
  1. 先跑“安全档”，确认 gate_pre=0、eep_bit9=0。
  2. 换这张卡，开机，等 8～10 秒（settle 3 秒 + 七步，约 1 秒内跑完）。
  3. 关机，取卡，拷 NOVAHOLD.LOG。
  4. 解析：python port/gx9/navsub/parse_navsub.py NOVAHOLD.LOG

四、PASS 判据（全部满足）
------------------------
  [sub] gate_pre=0 ...                改前闸门是关的
  [sub] step3 sub_wr=1 rb=1 sub=03E9F200
  [sub] step4 gate_post=1 expect=1
  [sub] step5 ... apply=00000001 rej=0 via=gate_equiv   success 收尾真的跑了、拒的路径没跑
  [sub] step6 ... bit9=0 expect=0 obj=1                 value 0 净变化为 0
  [sub] step7 row_ok=1 sub=00000000 hole_ff=1 eep_eq=1 mirror_eq=1 gb_eq=1
  [sub] abort=none done=1

  出现任一条即 FAIL，载荷会走恢复并记 abort=step_N：
  * abort=pre_row / pre_sub / pre_eep / pre_apply / hole_dirty  —— 预检拒绝，零写
  * abort=pre_ok —— 改前 gate_pre 已经是 1（别的路已经打开），实验主动放弃，零写
  * abort=step_2/3/4/5/6/7 —— 对应步骤失败，已写的都恢复；把日志带回来

五、第二飞（客观回读，可选）
----------------------------
  把 NOVAHOLD.CFG 改成 SUBVAL=1（其余不变）再跑一次：
    表值变成 3；case 体写 eep+0x88 bit9=1，期望
      [sub] step6 ... bit9=1 expect=1 obj=1 clear=1 rb=0
    随后载荷立即把 bit9 清回 0，step7 eep_eq=1。
  值 1/7 是屏幕命令分支（0x0426E92E 的 A 级反汇编），不写 bit9，所以不能拿 value=1 做客观回读。

六、安全边界
------------
  * 只改 RAM：0x03E9F200 表区、0x05EB0994 sub、eep/mirror 的 bit9、G_BLOCK（调用前后复原）。
  * 无 hook、不接管屏幕、不改代码、不写闪存；重启后启动期 memcpy 会把菜单模型还原。
  * 任何一步校验失败 -> 不继续 -> 恢复 -> abort=step_N。释放前 sub 与表区都已还原。
  * 相机黑屏/卡死：直接断电（只改了 RAM），重启后先只读复核页 0 行与 eep 位。
"""


def write_card(name: str, cfg: str, how: str, desktop: bool) -> None:
    local = HERE / "card" / name
    if local.exists():
        shutil.rmtree(local)
    local.mkdir(parents=True)
    (local / "GX9LDR.BIN").write_bytes(BIN.read_bytes())
    (local / "NOVAHOLD.CFG").write_text(cfg, encoding="utf-8")
    (local / "怎么用.txt").write_text(how, encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-B", str(ROOT / "port/gx9/check_card_cfg.py"),
                        str(local / "NOVAHOLD.CFG")], capture_output=True, text=True, env=env,
                        encoding="utf-8", errors="replace")
    print("  %-28s cfg-check: %s" % (name, "PASS" if r.returncode == 0 else "FAIL"))
    if r.returncode != 0:
        print(r.stdout)
        raise SystemExit("card CFG failed the shared checker")
    if desktop:
        dst = DESKTOP / name
        if dst.exists():
            shutil.rmtree(dst)
        dst.mkdir(parents=True)
        for f in local.iterdir():
            shutil.copy2(f, dst / f.name)
        if LANG_SRC.is_file():
            shutil.copy2(LANG_SRC, dst / "NOVALANG.BIN")
        print("  -> %s" % dst)


def main() -> int:
    if not BIN.is_file():
        raise SystemExit("missing %s -- build first" % BIN)
    sha = hashlib.sha256(BIN.read_bytes()).hexdigest()
    print("mk_cards_navsub: BIN %d B sha256 %s" % (BIN.stat().st_size, sha))
    write_card("GX9卡-sub表实验-安全", SAFE_CFG, HOW_SAFE, True)
    write_card("GX9卡-sub表实验-提交", COMMIT_CFG, HOW_COMMIT, True)
    print("mk_cards_navsub: PASS (two local cards + two Desktop cards)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
