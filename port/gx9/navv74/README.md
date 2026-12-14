# navv74 -- 无任务：钩子常驻 + 长按逻辑搬进 LUT relay

> 真机：**本版未跑**。真机硬证据是 2026-12-14 的三卡二分：A（钩子+10ms 任务+写 section）❌、
> C（钩子+任务、不写 section）❌、B（只有钩子、不建任务）✅。navv74 = B 的形态 + 把 A/C 里
> 那个任务做的事全部搬进 relay。钩子/relay 半段是 navv65 LUTMODE=0（真机验证过出画面）。

## 一句话

**整个二进制没有 `acre_tsk`、没有 `dly_tsk`、没有任务栈、没有 10 ms。** 读键字、长按 FSM、切表、
选择落盘、遥测都在 `lut3d_relay` 里，每次相机 apply 跑一次。

## 交付

```
out/GX9LDR_NAVV74.BIN   15 728 B
sha256 bbed3c4847675daf757119ea12d57be303f213aa95a3e84ed410a3d78e2cf15b
门禁   sh check74.sh   -> 590 条断言 0 失败 + 三重 acre_tsk/dly_tsk 检查
桌面卡 GX9卡-navv74-无任务  9 文件：BIN + 419 B CFG + 5 支 look + 槽 5 原厂 + NOVALU.TXT + 用法
```

## 形态

| 层 | 位置 | 做什么 | 约束 |
|---|---|---|---|
| 钩子 | `LUT_SITE` 4 B BL + `0x03E9F0EC` 8 B 跳板 | 进 relay | 固件 12 字节，一个站点 |
| relay | `lut_relay.S` `lut3d_relay` | **键 FSM**（读 `0x062191A8`、600 ms、一次一动作）→ 切 live pack 指针 → 选择落盘 → 遥测 → 写活 section → `bx` apply | 零栈、无 `bl`、只用 r0-r3/r12、常数时间 |
| entry | `navanav.c` `hold_run` | 预载 12 支 look、校验 `sys_ticks`、置 live 指针、装钩子、arm FSM | 唯一的卡 I/O、唯一的 C |
| 数据 | `hold74.c` | 12 支 pack / 指针 / nonce serial / 选择记录字 | relay 按符号名读写 |

## 时间基准

relay 不能 `bl`（LR 必须原样交给 apply 的尾调用），所以不调 `sys_ticks()`，而是**直接读**
`sys_ticks()` 自己读的那个毫秒计数单元 `0x05ED1BF4`（从 0x04079CE8 的反汇编推出：
`ldr r1,[pc,#0xc]` → 字面量 `0x05ED1BF4`）。entry 先校验那三条指令字，固件一动就**拒绝装钩子**
（fail closed，why=0xE3）。

## 采样语义（必须读）

```
原来：任务 10 ms 一次，永远在采。
现在：每次 apply 一次（取景约 30 fps ≈ 33 ms）。
```

- 600 ms 门限还有 ~18 个采样点，手感不变。
- **相机不调 apply 的时候（拍照写卡 / 回放 / 菜单）采不到键**：那段时间开始又结束的长按不会被看到；
  跨过空窗一直按着的话，恢复后的第一帧按**墙钟**判定并切一次（不是按帧数）。
- 松开后下一帧状态复位（`lvl=0 consumed=0`），下次进取景再按正常。

## 开关一条 look 的开销（relay 里，实测指令数）

| 帧型 | 执行指令数 | 说明 |
|---|---|---|
| 空闲帧 | **114** | FSM 读键 + 快路径跳过 section 重写 |
| 按下帧 | 155 | 多一次遥测发布 |
| **切换帧** | **3 142** | 其中 2 916 条是 729 节点 copy（切表后必须重画）；FSM+切表+落盘+遥测 ≈ 112 条 |
| 切换后帧 | 118 | 快路径 |

- **切表本身不是 memcpy**：switch = 2 个指针 store + factory 标志 + `g_lut3d_repaint`，
  没有 2 916 B 拷贝；2 916 B 是 relayer 每帧本来就要做的 section 写入（fast path 会跳过）。
- 选择落盘：3 笔 store + **1 条 DCCMVAC + DSB**（8 B 正好一条 cache line），只在切换帧发生。
- 遥测：按下/松开/切换 + 每 100 帧发布一次，32 B + 1 条 DCCMVAC + DSB。
- 结论：每帧 +114 条指令的量级对 30 fps 无影响；切换帧多 2 916 条（次毫秒级）。DSB 的真实延迟
  未测（**未证**）。如果真的卡帧，用户建议的"pending 标志、下一帧再落盘"是现成退路（本版未用）。

## 并发

relay 可能被两个核各进一次：长按动作先用 `LDREX/STREX` **认领** `g_hold_consumed`，
一个 press 只可能有一个核执行切换；输的那个核这一帧什么都不做（下一帧 consumed 已置位）。

## 门禁（`sh check74.sh`）

1. 重新 build，`out/GX9LDR_NAVV74.BIN` == sealed；
2. `test_navv74_pure.py` 590 条断言；
3. **硬断言**：`acre_tsk` / `dly_tsk` 在符号表、反汇编调用、二进制字面量里都是 0；
4. relay：无 push/pop/bl/blx/r4-r11/sp；有 LDREX/STREX、tick 单元、键字、0x00B2F100/0x00B2F200、3 条 DCCMVAC；
   空闲帧执行指令数有界（<300）；
5. 桌面卡（BIN/CFG/look/原厂位）；
6. CFG 模板；
7. 源码树：11 C + 2 asm；navv68 的 8 个未改对象**逐字节相同**；hold68.* 不存在。

## 与 navv68 的差异

- 删除：`hold68_task` / `hold68_start`（acre_tsk）/ `hold68_tick` / `hold68_apply_slot` /
  `hold68_switch_next` / 全部 `hold68_*` 访问器 / 任务栈 / TCB / `g_pack`（改名搬走）/ `g_serial`。
- 死代码跟着掉：`lut3d_live_commit` + `lut3d_str_refresh`（切表不再需要 2 916 B 拷贝）。
- 新增：`hold74_*`、`g_hold_*`、`g_lut3d_live_pack/live_serial/repaint`、`lut3d_live_serial_prepare`、
  `sel68_cell_word1`。
- 未改：`lut3d_lite` / `lut9` / `lut_str` / `lut_cfg` / `plat_gx9` / `smp_sync` / `payload_verify`
  （8 个 .o 与 navv68 逐字节相同）。

## 未证清单

- 真机未跑：Wi-Fi / 取景 / 卡死是否真的随任务消失而恢复（这是本版唯一要证的事）。
- `0x05ED1BF4` 是 1 kHz 的 ms 计数：来自 `sys_ticks` 反汇编（同一函数 navv68 也在用）；单位未在
  真机上用秒表核过。
- DSB/DCCMVAC 在取景路径里的真实延迟。
- 两个核是否都会进 relay；两核数据 cache 是否一致（LDREX/STREX 已按"会"处理，monitor 是否全局未证）。
  最坏情况是"一次长按跳两格"；计数可能偶发丢 1（遥测）。
