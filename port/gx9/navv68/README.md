# navv68 v2 -- 钩子常驻（B）+ RAM 选择（dcache clean）+ RAM 遥测

> 真机：本版未跑。已跑过的是 navv65 LUTMODE=0 钩子+relay（真机柯达金）和上一版文件持久化
> （真机切换成功，但拍照后任务卡在 fs_write）。本版删掉任务 fs，并把原厂位改成 B（任务不再写
> 2 字节对齐的代码站点）。

## 红队两条 P0

- **P0-1**：`LUT_SITE=0x0403F31E` 是 2 字节对齐；任务里 4 次 `p_poke8` 恢复/重装站点，另一核可能
  取到半条 BL（中间态有 0xFF/UDF）。改成 **B：钩子 entry 装一次、常驻；原厂位只置
  `g_lut3d_factory=1`，relay 每个 apply 把活 section 的 flags/mode 写 0**。任务调用图里没有
  `gx9_code_write`（D47）。
- **P0-2**：RAM 选择/遥测只有 `p_poke32 + dsb`，DSB 不会把 dirty line 写回；软复位可能丢。
  两处都加 `plat_flush`（= dcache_clean）+ `dsb sy`（D33b/D33c/D46）。

## 交付

```
out/GX9LDR_NAVV68.BIN   15 272 B
sha256 46698a6e6f52042a5e23df38c60c9f04f3c093624841aa815bc643b5adb13ae2
payload_len 15232  crc32 0x538DC813  seal PASS
桌面卡  GX9卡-navv68-长按  当前 11 文件：BIN + 412 B CFG + 6 支 look + 用法 + NOVALU.TXT + GX9FS.VER
       当前 CFG：LOOKS=7 HOLDKEY=fn2 SELMIG=0；六支 look + 槽 6 原厂（B）
       代码仍支持原厂位：最后一位缺文件即可（B）
门禁    sh check68.sh -> SUMMARY checks=594 fails=0
```

## 形态

1. **一个取景钩子 + relay**（navv65 LUTMODE=0，真机验证）
   `LUT_SITE` 4 B BL + `0x03E9F0EC` 8 B trampoline = 12 B。relay 写钩子 r0 给的运行时 section，
   再 tail-call 相机 apply。`LUT_SITE2` 原厂；`LUTB=1` 忽略。
2. **长按换 look（纯 RAM）**
   任务读 `0x062191A8`（`HOLDKEY=fn2|afae|disp|0xmask`，默认 Fn2），按住 ≥600 ms 换 relay 的
   pack+serial；任务不写 section，下一帧 relay 写新表。短按零动作。
3. **选择跨关机保持（RAM）**
   固定 RAM `0x00B2F100`：8 B `"NVS1"|slot|~slot|CRC8|0xA5`。
   entry 读，合法优先于 CFG；切换时任务三笔 store + `plat_flush(8)` + `dsb`。
   软关机保留；拔电池清空回落 CFG。
   `SELMIG=1` 只用于一次性迁移旧 `a:\NOVASEL.DAT`（entry 读一次）；**交付卡默认 0**。
4. **原厂位 = B**
   最后一位 `NOVALU<LOOKS-1>.BIN` 缺失/读失败/表头坏 ⇒ 原厂：钩子仍装，`g_lut3d_factory=1`；
   relay 每个 apply 写 flags/mode=0（复用 fixed-image 路径）。任务零代码写。
   代价：`sites=1`、固件 12 B（不是 0 字节），画面原厂。
5. **RAM 遥测**
   固定 RAM `0x00B2F200`：`"NVT1"|tasks|keys|sw|holdms|last`；任务每 100 tick 和事件更新，
   写后 `plat_flush(32)`；entry 把上一趟写进 `NOVAHOLD.LOG`（`tasks= keys= sw= holdms= last=`），
   然后清空本趟。块无效 -> `pnone=1`。

## A 方案为什么删除

任务写 2 字节对齐站点无法原子：
- 全核关 IRQ：没有已解析的 GX9“停另一核”原语；
- 一次 32 位 store：站点只 2 字节对齐，不允许；
- 改页表 NX：GX9 MMU/页表/TLB 未解析。

三条都拒绝，退路就是 B。原厂位的 `sites=0` 不再追求。

## 状态字段

| 字段 | 含义 |
|---|---|
| `sites` | 本次是否装钩子：B 下 look/factory 都是 **1** |
| `off` | 1 = 原厂位（relay 关表），0 = look |
| `sel` | 当前槽 |
| `selfile` | 1 = 找到合法选择（RAM 或迁移） |
| `selbad` | 1 = 迁移文件存在但坏 |
| `selmig` | CFG SELMIG（迁移开关） |
| `tasks/keys/sw/holdms/last` | **上一趟** RAM 遥测；首启 `pnone=1` |

## CFG（当前卡 412 B；模板 403 B）

| 键 | 当前卡 | 含义 |
|---|---|---|
| `LUTMODE` | 0 | 0=钩子+relay+任务；2=不做；其它拒绝 |
| `LUTSEL0` | 0 | 开机初始槽；RAM 合法时以 RAM 为准 |
| `LUTSEL` | 0 | 旧拼写 |
| `LUTHOLD` | 600 | 长按阈值 ms |
| `LUTCYCLE` | 1 | 1=切；0=只计数 |
| `LOOKS` | 7 | 1..12；最后一位缺文件=原厂（当前卡槽 6 无文件） |
| `HOLDKEY` | fn2 | fn2/afae/disp/0x 掩码 |
| `SELMIG` | 0 | 1 仅用于一次性迁移旧 `NOVASEL.DAT` |

## 构建 / 门禁

```sh
cd port/gx9/navv68
sh build68.sh          # 11 本地 C + common/payload_verify.c + 2 S = 14 对象
python -B mk_cfg68.py --write
sh publish68.sh        # flat BIN + 桌面卡（保留现有 look/CFG）
sh check68.sh          # 594 条断言 + 卡/模板/树
```

`text 15040 / data 184 / bss 60400`；`entry=0xA13010`；`g_pack=0xA1766C`，`g_stack=0xA1FF70`。
链接断言 `_end <= 0x00B2F000`。

## 文件

| 文件 | 作用 |
|---|---|
| `navanav.c` | entry/守卫/CFG/日志（含 telemetry 上一趟） |
| `hold68.c/.h` | 预载、长按 FSM、任务、RAM 换表、原厂 flag |
| `sel68.c/.h` | RAM 选择单元（8 B，dcache clean）；迁移读文件在 entry |
| `tel68.c/.h` | RAM 遥测（32 B，dcache clean） |
| `lut_hook.c/.h` | 钩子 + RAM pack + `live_stop/start`（B：不写站点） |
| `lut_relay.S` | 零栈 relay + r0 捕获 + factory 分支 |
| `smp_sync.*` 等 | navv65 基线 |

## 硬保证（离线）

* look 位：1 站点、12 B；短按零动作；按住不连切；切换后逐字节。
* **任务零 fs**（D13/D22/D29–D33/D44/D45）；**任务零代码写**（D47）。
* **RAM 写后 dcache clean**（D33b/c、D46）。
* 选择：合法优先、软重启保持、RAM 清空回落 CFG（D1–D19）；迁移一次性（D23–D28）。
* 遥测：tasks/keys/sw/holdms/last 下一趟进日志（D34–D43）。
* 原厂 B：sites=1、fw12、relay 写 0/0（F5–F9）；回 look 正常（F10–F12）。

## 未证 / 风险

* 整包未上真机；`0x00B2F100/0x00B2F200` 真机可占用性；软关机是否总保留。
* B 的 relay 每帧写 flags0 对显示/功耗的影响。
* 原厂位第一次 apply 前 section 可能仍是旧值（极短一帧）。
* 长按期间相机仍执行一次原生功能；AF/AE 硬冲突。
* 首启不加载；采样分辨率；`LUTCYCLE=0` 不落盘。
