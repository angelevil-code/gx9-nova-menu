# GX9 设置区字段表与 `settings_ram` 43 条判定

> 2026-12-05 · NOVA-GX9 · 设置区工程师（subagent settings-block）
> 输入（只读）：`out/gx9_dec/`（GX9 V1.5 明文，program 基址 **0x03E80000**，装载 0x80000）、`out/gx80_dec/`（GX80 V1.3，基址 0x20000）、`out/data_map.tsv`、`out/gx9_port/gx9_addrmap_final.tsv`、`out/ghidra/gx80/*.c`、`out/ghidra/gx9_b3e8/functions.json`、`repo/developer/`（NOVA 源码）、`repo/installer/data/targets.json`、`out/ram_reads/`、`out/ram_snap/live/`。
> 只写了两个文件：本文件与 `out/settings_map.tsv`。
> 标注：`[O]` 直接观测（可逐字节复核）；`[D]` 由观测机械推导；`[I]` 推断（施工前必须验证）。

---

## 0. 一页纸结论

| 问题 | 结果 |
|---|---|
| 43 个 `settings_ram` 定下几个 | **2 个（high）**：`0x52F20 → 0x03EB5AA0`、`0x52F28 → 0x03EB5AA6`；其余 **41 个 REFUSE**（0 medium） |
| 设置区字段表 | **21 条**（GX9 侧地址、长度、字段、证据），见 §3 |
| 真机 RAM 交叉验证 | **0 / 43**。`0x40000/0x41000/0x42000` 三个"全非零"块被证伪为**高熵静态数据**，不是设置镜像；两条 high 的 GX9 地址不在已读回块范围内，无法用 RAM 复核 |
| 对任务前提的关键更正 | `program+0x80000..+0xE0002` **不是一段连续设置镜像**：它是 `eep_fix`(128 KiB) + `eep_net_a`(128 KiB，全 0xFF) + `eep_net_b`(128 KiB，全 0xFF) + 版本块（0xE0000 起，版本字在 **0xE0002**）；任务里"版本字在 +0x80002"不成立——GX9 的 `file 0x80002 = 0x0000`（GX80 同位置才是 0x0130） |

一句话：**GX9 的设置区里能钉死的只有 F 区搬过来的 DCF 名字串**；GX80 的 U 块（0x40000 那 18 KiB 用户设置）在 GX9 的镜像/已读 RAM 里既没有同构布局、也没有一条字面量引用，按铁律只能 REFUSE。

---

## 1. 口径与方法

1. **地址换算**：GX9 `链接地址 = 文件偏移 + 0x03E80000`；GX80 `链接地址 = 文件偏移 + 0x20000`；服务地址 = `0x80000000 + 链接地址`（与 `reports/gx9-target-fields.md` §1 一致）。
2. **"引用"指代码里的 `ldr rX,[pc,#imm]` 字面量加载**，且解出的字面量值**精确等于**目标地址。做法：capstone 线性 Thumb-2 扫描 `03_program.bin` 全 9.9 MB，跳过不可解码字节；命中后再看命中点落在哪个函数/是否数据体。
3. `high` = 两条独立证据；`medium` = 单条证据但可复核；`REFUSE` = 没有 GX9 侧地址证据。**不按"长得像"给地址。**
4. GX80 侧字段语义优先用 NOVA 源码里的具名常量（`g9_camset.c`、`g9_folder.c`、`gx80_state.h` 等），其次用 Ghidra 反编译 C；不自行发明字段名。
5. `out/ram_map.tsv` 里**没有 settings_ram 行**（423 行全是 `region=ram`）。43 条的 GX80 访问函数清单取自 `out/data_map.tsv`（同一套 v12 访问分析，43 行 settings_ram 齐全，含 `ldr` 引用点与函数名），字段语义再用 `out/ghidra/gx80/*.c` 与 `repo/developer/` 的具名常量交叉确认。

---

## 2. GX9 "设置区"实际结构（实测）

`program` 文件 0x80000 起逐段（每段都与 `out/gx9_dec/` 同名节逐字节比对过）：

| 文件区间 | GX9 链接区间 | 内容 | 证据 |
|---|---|---|---|
| `0x80000..0xA0000` | `0x3F00000..0x3F20000` | **`14_eep_fix`（128 KiB）** | `program[0x80000:0xA0000] == 14_eep_fix.bin`，diff=0；sha256 前 16 `e1a6a8d65902cdc8` `[O]` |
| `0xA0000..0xC0000` | `0x3F20000..0x3F40000` | `23_eep_net_a`（128 KiB，**全 0xFF**） | 该 128 KiB 只有字节 0xFF（unique={0xff}）`[O]` |
| `0xC0000..0xE0000` | `0x3F40000..0x3F60000` | `24_eep_net_b`（128 KiB，**全 0xFF**） | 同上（net_a/net_b 内容相同，都是空 EEPROM）`[O]` |
| `0xE0000..0xE0400` | `0x3F60000..0x3F60400` | 版本块（UPD 头，0x0151） | 块头 `51 01 51 01 22 06 41 08 8c 13 39 01 41 08 22 06 00 08` `[O]`；0xE0400 起已是代码/数据，不是版本头 |
| `0xE0400..` | `0x3F60400..` | program 代码/数据 | capstone 可连续解码 `[O]` |

段表（`reports/gx9_toc.json`）给出的**独立装载地址**：`eep_ow_a 0x19E0000`、`eep_ow_b 0x1A00000`、`eep_adj 0x1A20000`、`eep_fix 0x1A40000`、`eep_net_a 0x3160000`、`eep_net_b 0x3180000`，各 0x20000 `[O]`。

四个"独立组件"实际上是 **6 个 128 KiB 影子**，且两两同内容：

| 组件 | program 内影子 | 独立节装载 | 内容 |
|---|---|---|---|
| `eep_ow_a` | `file 0x20000` | `0x19E0000` | 3862/131072 非零，熵 0.36；`_PANA` 在 +0x15AA0 |
| `eep_ow_b` | `file 0x40000` | `0x1A00000` | 与 ow_a 逐字节相同 |
| `eep_adj` | `file 0x60000` | `0x1A20000` | **248/131072 非零**，熵 0.03（几乎全空） |
| `eep_fix` | `file 0x80000` | `0x1A40000` | 27916/131072 非零，熵 1.99（真正有结构） |
| `eep_net_a` | `file 0xA0000` | `0x3160000` | 全 0xFF |
| `eep_net_b` | `file 0xC0000` | `0x3180000` | 全 0xFF |

> 结论：**"设置区镜像"里真正有内容的只有 `eep_fix` 这 128 KiB**。它承担 GX80 "F 区/校准+固定区"的角色（识别块、策略块、校准表都在这里），但布局已重排（识别块 `+0x1C000` vs GX80 `+0xBD40`）`[D]`；它不是 GX80 U 块（用户设置）的直接继承。

### 2.1 GX80 侧对照（先把 U 块和 F 区钉死）

| 概念 | GX80 地址 | 证据 |
|---|---|---|
| **U 块（用户设置）基址** | `0x40000`，长 **0x4800**（18 KiB） | U+0x2 起 `"Pana"`；`g9_camset.c` 检查 `p_peek16(0x40002)==0x6150`、`p_peek16(0x40004)==0x616e`；`11_eep_ow_a.bin` 长 0x4800、头 `00 00 50 61 6e 61` `[O]` |
| U 块镜像 | `11_eep_ow_a` / `12_eep_ow_b`（各 0x4800，内容相同） | 同 sha256 `5ce16f745d5fb0ec…` `[O]` |
| 当前设置块 | `0x40010..0x401FD`（0x1EE） | `g9_camset.c:28` `cur_regions[0]={0x40010,0x1ee}` `[O]` |
| **F 区（校准/固定）** | `0x49000..0x55000`（0xC000） | `13_eep_adjfix.bin` 长 0xC000；识别块在 `0x54D40`=`0x49000+0xBD40`，eep_adjfix+0xBD40 正是 `Panasonic`/`DMC-GX80` `[O]` |
| DCF 后缀 `_PANA` | `0x52F20` = `0x49000+0x9F20` | eep_adjfix+0x9F20 逐字节 `_PANA`；`g9_rating.c:362/368` `[O]` |
| DCF 前缀 `PANA`/'P' | `0x52F28` = `0x49000+0x9F28` | eep_adjfix+0x9F28 起 `PANA`；`g9_rating.c:373` 检查首字节 `'P'` `[O]` |

### 2.2 已知锚点在 GX9 里的位置

| 锚点 | GX9 链接地址 | 证据 |
|---|---|---|
| 设置/固定区基址 `eep_fix` | `0x3F00000` | 与 `14_eep_fix` 逐字节相同；代码对 `0x3F00000` 有 **800** 条 ldr 字面量引用 `[O]` |
| 策略块 1 KiB | `0x3F18000` | `eep_fix+0x18000`；sha256 前 16 `c71ef6f5f597efa3`；与公开研究 `0x03F18000` 一致 `[O]` |
| 策略半字 | `0x3F1801A` | 值 **0x0000**（与 `reports/gx9-target-fields.md` §5.3 的"官方值 0"一致）`[O]` |
| 版本块副本 | `0x3F181E0` | `39 01 51 01 51 01 22 06 41 08…`，与 GX80 `file 0x34DE0` 同构 `[O]` |
| 识别块（48 B） | `0x3F1C000` | `Panasonic`(32 B) + `DC-GX9`(16 B)；48 B sha256 前 16 `94d23a09dc96bbeb` `[O]` |
| 产品码 | `0x3F1C040` | `"GX9__"` `[O]` |
| `LUMIX` 串 | `0x3F1C800` | `[O]` |
| 版本字 | `0x3F60002` | 半字 **0x0151**；`file 0xE0002` `[O]` |
| 版本块构建戳/常量 | `0x3F60004`/`0x3F60008` | 构建戳 `0x06220841`（日 `0x0622` 时 `0x0841`）/ 常量 `0x138c`，与 GX80 逐字段同构 `[O]` |
| `eep_ow_a` 内 DCF 后缀 | `0x3EB5AA0` | 逐字节 `_PANA`；**14 条** ldr 字面量引用 `[O]` |
| `eep_ow_a` 内 DCF 前缀 | `0x3EB5AA6` | 逐字节 `PANA`；**1 条** ldr 引用（0x41919D0）`[O]` |

> **版本字位置更正**：任务写"版本字 `0x0151` 在 `+0x80002`（file `0xe0002`）"——`+0x80002` 与 `file 0xe0002` 不是同一个偏移。实测 GX9 `file 0x80002 = 0x0000`（GX80 才是 `0x0130`）；GX9 的 `0x0151` 只在 `file 0xE0002`。另外 `0xE0002` 是版本字的偏移，不是"设置区结束"的块边界：版本块本身是 `0xE0000..0xE0400`。

---

## 3. GX9 设置区字段表（21 条）

> `program` 别名 = `+0x3E80000`；`独立节` 地址来自 `reports/gx9_toc.json`。`refs` = GX9 代码中精确命中该地址的 `ldr` 字面量数。

| # | GX9 地址 | 长度 | 字段 | 证据 |
|---|---|---|---|---|
| 1 | `0x03F00000` | 0x20000 | `eep_fix` 镜像基址（设置/固定区本体） | 与 `14_eep_fix.bin` diff=0；800 refs `[O]` |
| 2 | `0x03F00200` | — | 首非零数据（0x0..0x1FF 全 0；0x200 起 u16 表） | 首非零字节 0x200 `[O]` |
| 3 | `0x03F18000` | 0x400 | 策略 1 KiB 块（policy block） | `eep_fix+0x18000`，sha `c71ef6f5…`；LFR `0x03F18000` `[O]` |
| 4 | `0x03F1801A` | 2 | 策略半字 | 实测 `0x0000`；公开研究 policy halfword `[O]` |
| 5 | `0x03F181E0` | 0x20 | 版本块副本 | `39 01 51 01 51 01 22 06 41 08` + `8c 13` `[O]` |
| 6 | `0x03F1C000` | 0x30 | 机型识别块（厂商 32 B + 机型 16 B） | `Panasonic` / `DC-GX9`；sha `94d23a09…` `[O]` |
| 7 | `0x03F1C040` | 16 | 产品码 | `GX9__` `[O]` |
| 8 | `0x03F1C800` | 6 | `LUMIX` 串 | `[O]` |
| 9 | `0x03F20000` | 0x20000 | `eep_net_a` 影子（空） | 全 0xFF `[O]` |
| 10 | `0x03F40000` | 0x20000 | `eep_net_b` 影子（空） | 全 0xFF `[O]` |
| 11 | `0x03F60000` | 0x400 | 版本块/UPD 头 | `51 01 51 01 22 06 41 08 8c 13 39 01…` `[O]` |
| 12 | `0x03F60002` | 2 | `version_word` = **0x0151** | 实测；installer 口径 `[O]` |
| 13 | `0x03F60004` | 4 | 构建戳：日 `0x0622` + 时 `0x0841`（GX80 口径 `0x06220841`；原始 4 字节 `22 06 41 08`） | 与 UPD 头 `+0x24=0x06220841` 吻合 `[D]` |
| 14 | `0x03F60008` | 2 | 常量 `0x138c`（与 GX80 同字段） | GX80 `file 0x80000` 同位置也是 `8c 13` `[O]` |
| 15 | `0x03EA0000` | 0x20000 | `eep_ow_a` 影子基址 | 118 refs；`11_eep_ow_a.bin` sha256 前 16 `8c58aa21b619f18c` `[O]` |
| 16 | `0x03EB5AA0` | 5 | **DCF 文件夹后缀 `_PANA`** | 逐字节 `_PANA`；14 refs；写者 0x4016CFC/0x4025AB4 `[O]` |
| 17 | `0x03EB5AA6` | 4 | **DCF 文件前缀 `PANA`（首字符 'P'）** | 逐字节 `PANA`；写者 0x4016CFC；1 ref `[O]` |
| 18 | `0x19F5AA0` | 5 | 同上后缀（独立节 `eep_ow_a` 内） | `0x19E0000+0x15AA0` `[D]` |
| 19 | `0x19E0000` | 0x20000 | `eep_ow_a` 独立节装载地址 | TOC sec 11 `[O]` |
| 20 | `0x1A20000` | 0x20000 | `eep_adj` 独立节（几乎全空） | TOC sec 13；248/131072 非零 `[O]` |
| 21 | `0x1A40000` | 0x20000 | `eep_fix` 独立节装载地址 | TOC sec 14 `[O]` |

**这张表里没有一条是 GX80 U 块字段的 GX9 对应。** 这不是遗漏：§6 给出为什么 GX9 侧没有可指的证据。

---

## 4. 43 个 `settings_ram` 的判定

### 4.1 分组

| 组 | 数量 | 地址 | GX80 语义 |
|---|---|---|---|
| A U 块当前设置字段 | 9 | `40010 40037 40058 40067 4006b 40084 400df 4013c 401e6` | 设置值（菜单/画质/白平衡/Fn…） |
| B 上电/区域状态字 | 2 | `40426 40428` | initial-settings state / 区域码 |
| C 文件夹/温度字 | 6 | `40840 40844 40846 4084a 40a22 40a26` | 文件夹号/文件号/每夹张数；两个温度 |
| D C 自定义档块 | 7 | `40e10 41000 41010 41210 41610 42010 42210` | slot 体/区基址 |
| E 风格微调行 | 10 | `41c00 41c04 42600 42648 42690 426d8 42720 42768 427b0 42e00` | 风格/WB 行与 slot 标记 |
| F 白平衡行 | 4 | `44000 44040 44200 44240` | 各风格 WB |
| G 计数 | 2 | `41e04 41fe4` | 可拍张数、关机次数 |
| H 仿真器变量 | 1 | `47d50` | `emu.py` POOL3 `free`（不是相机字段） |
| I F 区名字串 | 2 | `52f20 52f28` | `_PANA` / `PANA` |

### 4.2 结果

| 类别 | 数量 | 地址 |
|---|---|---|
| `high` | **2** | `52f20 → 0x03EB5AA0`；`52f28 → 0x03EB5AA6` |
| `medium` | 0 | — |
| `REFUSE` | **41** | 其余全部 |

逐条内容见 `out/settings_map.tsv`（43 行 + 表头；每行 `v12 / dst / class / field / evidence`）。

### 4.3 两条 high 的证据链

**A. `0x52F20 → 0x03EB5AA0`（DCF 文件夹后缀）**

1. GX80 侧：`0x52F20 = 0x49000 + 0x9F20`，`13_eep_adjfix.bin+0x9F20` 逐字节 `_PANA`；`g9_rating.c:362/368` 连续读 5 字节作为文件夹后缀。`[O]`
2. GX9 侧字节：`program[0x35AA0]` = `5f 50 41 4e 41 00 50 41 4e 41 00 00 5f 41 4e 41 00`，即 `_PANA\0PANA\0\0_ANA\0`；`0x3EB5AA0 = 0x3EA0000 + 0x15AA0`。`[O]`
3. GX9 侧代码：`0x3EB5AA0` 有 14 条 `ldr` 字面量引用。`0x4016CFC` 的函数从配置块 `0x613B9C0+0x20 = 0x613B9E0` 重建这 18 字节名字块（在 `+0` 写 `_P`、`+6` 写 `P`…）；`0x4025AB4`（被 2 个函数调用）把 6 字节名字从同一配置源 `0x613B935+0xAB = 0x613B9E0` 写到 `0x3EB5AA0`，并镜像到 **`0x3EAF4C8`**（`0x3EAF000` 这块 live 设置区里的副本）。`[O]`
4. 两条独立证据：**逐字节字符串** + **代码写者/镜像**。故给 `high`。

**B. `0x52F28 → 0x03EB5AA6`（DCF 文件前缀）**

1. GX80：`0x52F28` 处是 `PANA`，`g9_rating.c:373` 只取首字节 `'P'` 作为 `%.1s` 前缀。`[O]`
2. GX9：`0x3EB5AA6` 起是 `PANA`——注意**不是** GX80 的 `+8`，GX9 里"PANA"紧跟 `_PANA\0` 之后（+6）。同一个 `0x4016CFC` 函数在 `+6` 写入 `'P'`（`0x4016D40..0x4016D46`）。`[O]`
3. 另有 1 条独立引用：`0x41919D0` 的 `ldr r1,[pc,#0x274]` 加载 `0x3EB5AA6`，随后用 `ldrh/bfi` 改写首字节。`[O]`
4. 两条证据同上，给 `high`。

> 施工提醒：**不能把 GX80 的 `+0x8` 偏移直接搬过来**（会落到 `PANA` 之后的 NUL 上）。必须用绝对地址 `0x3EB5AA6`；`0x52F20` 的 `+0` 恰好相同是巧合。

---

## 5. 真机 RAM 交叉验证（0 / 43）

### 5.1 `0x40000/0x41000/0x42000` 不是设置镜像（证伪）

| 块 | 非零 | 熵（1024 B） | 70 次 live 采样内变化 | 与 0x40000 相同字节 |
|---|---|---|---|---|
| `0x00040000` | 1024/1024 | **7.67** | **0 字节** | — |
| `0x00041000` | 1024/1024 | **7.66** | **0** | 4/1024（随机基线约 4） |
| `0x00042000` | 1024/1024 | **7.63** | **0** | 3/1024 |

- 三个块是**高熵、跨 70 个快照完全静止**的数据；没有任何 `Pana`/`GX9`/版本字/`_PANA` 结构。`[O]`
- 真正的设置结构（GX80 U 块）是低熵、有 `Pana` 头、有大量小值的——这三块不是它。
- 因此"全非零 ⇒ 设置镜像副本"的假设**不成立**；按偏移对字段 = 0 条。

### 5.2 已读回的 live 设置区线索（但不能定字段）

- `0x03EAF000` 块在 70 次采样中有 **1–3 字节**变化；`reports/ram-live-state.md` 记录 `0x03eaf0f4` 随菜单操作变化。`[O]`
- `0x3EAF4C8`（= `0x3EAF000 + 0x4C8`）是 §4.3 里那个 DCF 名字的镜像**目标**——说明 `0x3EAF000` 很可能就是 GX9 的 live 设置块。`[D]`
- 但本次只读了 5 个 1 KiB 块（`0x3EAF000`、`0x3EB0000`、`0x3EB1000`、`0x3EB2000`、`0x3EB3000`）；`0x3EAF4C8` 落在未读的 `0x3EAF400` 块里，没有字节可核。`[O]`
- `0x3EB5AA0` 在 `0x3EB0000+0x5AA0`，也不在已读块内。**两条 high 无法用 RAM 复核**——这是读取覆盖不足，不是映射失败。

### 5.3 结论

- 43 条里**能用真机 RAM 按偏移对上的：0 条**。
- 反证价值：3 个"疑似镜像"块被熵/静止性/结构三重证据排除，避免把随机数据当设置写坏。

---

## 6. 剩下 41 条为什么定不了（逐条理由，不是偷懒）

1. **GX9 固件根本不引用这些地址。** 精确字面量扫描：`0x40010` 0 条、`0x40426` 0 条、`0x40428` 0 条、`0x52F20` 0 条、`0x52F28` 0 条；`0x40000` 只有 1 条疑似（`0x4734FE0`，不在设置路径）。`0x40010` 本身 0 条 ldr 引用；另有 12 处原始 4 字节命中，全在 `0x86FE0..0x8E44A`（`eep_fix` 数据体内部），是数据字节，不是代码引用。`[O]`
2. **GX9 的 `0x40000` 不是 U 块。** GX80 U 块头是 `00 00 "Pana"`；GX9 `0x40000` RAM 是高熵随机（§5.1），`program` 里也没有第二份 `Pana` 头（全镜像只有 `0x9C000` 机型串里的 `Pana`）。`[O]`
3. **GX9 的设置镜像不是 U 块布局。** `eep_fix` 开头 0x200 字节全 0，随后是 u16 校准表；识别块在 `+0x1C000`（GX80 F 区在 `+0xBD40`）；`eep_ow_a` 128 KiB 但没有 `Pana` 头。布局没有可对齐的锚点。`[O]`
4. **GX9 的 `eep_adj` 几乎是空的。** 248/131072 非零，熵 0.03；`eep_net_a/b` 全 0xFF。除了 `eep_fix` 的 policy/version/identity，没有可当"字段"的数据。`[O]`
5. **GX80 的设置 copier 在 GX9 没被匹配出来。** `semantic_map.tsv`/`ram_accessor_map.tsv` 对 GX80 `0xC2978`（自定义档 copier）、`0xC2DB0`（默认档初始化）都是 REFUSE（score 0.580/0.393，低于阈值）；GX9 侧没有同构函数可反推 U 块基址。`[O]`
6. **`0x40426/0x40428` 是 installer 的 live 读点，不是镜像字段。** GX9 的 init/area 坐标属于 `targets.json` 任务；`port/gx9/targets_gx9.draft.json` 只有 identity `word_index=0xE000` 的 [I] 假定，没有 init/area 值。`[O]`
7. **有两个地址根本不是设置字段。** `0x47D50` 是 `emu.py:107` 的 host 仿真器内存池 `free` 计数（POOL3）；`0x40A22/0x40A26` 是温度传感器开尔文读数（`gx80_state.h:152-153`）。它们被 `settings_ram` 归类属于区域标注误差。`[O]`
8. **`0x41000` 不是独立字段。** `0xC2DB0` 的 `DAT_000c2f40=0x41000`，随后把 0x1ED 字节拷到 `0x41000+0x10=0x41010`；`0x41000` 只是 slot1 区头。`[O]`

---

## 7. 复算（可逐条重跑）

```python
import mmap, hashlib, struct, json
B = 0x03E80000
m = mmap.mmap(open('out/gx9_dec/03_program.bin','rb').fileno(), 0, access=mmap.ACCESS_READ)

# 1) 设置区结构：三块 + 版本块
for lo,hi,name in [(0x80000,0xA0000,'eep_fix'),(0xA0000,0xC0000,'net_a'),(0xC0000,0xE0000,'net_b')]:
    sec = open('out/gx9_dec/%s.bin' % {'eep_fix':'14_eep_fix','net_a':'23_eep_net_a','net_b':'24_eep_net_b'}[name],'rb').read()
    print(name, m[lo:hi] == sec, len(set(m[lo:hi])))
print('version', hex(struct.unpack('<H', m[0xe0002:0xe0004])[0]))         # 0x151
print('identity', m[0x9c000:0x9c030])                                      # Panasonic / DC-GX9

# 2) DCF 名字串
print('_PANA link', hex(0x3EA0000 + 0x15AA0), m[0x35AA0:0x35AB5])
# 3) 策略半字
print('policy', hex(struct.unpack('<H', m[0x9801a:0x9801c])[0]))           # 0
```

```python
# 4) ldr 字面量引用扫描（capstone Thumb-2 线性扫）
import re
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
targets = {0x3EB5AA0,0x3EB5AA6,0x3F00000,0x3F1C000,0x3F60002,0x40010,0x40426,0x40428,0x52F20,0x52F28}
hits = {t: [] for t in targets}; off = 0
while off < len(m)-1:
    got = False
    for insn in md.disasm(m[off:off+4], B+off):
        got = True
        if '[pc,' in insn.op_str:
            mo = re.search(r'\[pc, #(-?0x[0-9a-f]+|-?\d+)\]', insn.op_str)
            if mo:
                lit = (insn.address+4+int(mo.group(1),0)) & ~3
                if 0 <= lit-B <= len(m)-4:
                    v = int.from_bytes(m[lit-B:lit-B+4],'little')
                    if v in hits: hits[v].append(hex(insn.address))
        off += insn.size; break
    if not got: off += 2
print({hex(k):len(v) for k,v in hits.items()})
```

```python
# 5) 真机 RAM 三块的熵与静止性
import math, os
from collections import Counter
for b in ['00040000','00041000','00042000']:
    d = open('out/ram_reads/%s.bin'%b,'rb').read()
    c = Counter(d); print(b, 'H=%.2f' % -sum(v/1024*math.log2(v/1024) for v in c.values()))
snaps = sorted(os.listdir('out/ram_snap/live'))
print('snapshots', len(snaps), 'changed@0x40000',
      sum(1 for s in snaps[1:] if open('out/ram_snap/live/%s/00040000.bin'%s,'rb').read()
          != open('out/ram_snap/live/%s/00040000.bin'%snaps[0],'rb').read()))
```

---

## 8. 风险与下一步（给 lead）

| # | 事项 | 影响 | 怎么关 |
|---|---|---|---|
| S1 | `0x3EAF000` 是否就是 GX9 的 U 块基址 | 决定了 41 条里至少 A/C/D/E/F 组能否按偏移落位 | 读 `0x3EAF480..0x3EAF4FF`（含 `0x3EAF4C8` 的 6 字节名字镜像）与 `0x3EAF800` 附近；若结构与 GX80 U 块对齐，再谈偏移 |
| S2 | `0x3EB5AA0` 的读写时序 | 两条 high 是否在任意时刻都稳定 | 在开机稳定后读 `0x3EB0000..0x3EB5AFF`，确认 `_PANA`/`PANA`；该区已有 14 条代码引用，风险低 |
| S3 | GX9 的 copier 未识别 | GX80 `0xC2978`/`0xC2DB0` 在 GX9 的对应函数没匹配出来（semantic REFUSE） | 用 GX9 侧的 "18 字节名字块写者 + slot 遍历" 做结构指纹；或直接用 `0x3EAF000` 差分（改一个设置看哪个字节动） |
| S4 | `identity.area=0x20`/`word_index` | installer 机型校验可能读错块 | 真机按 area 0x20 读 `0xE000` 与 `0x1E000` 两个候选，看哪个偏移出 `Panasonic`（`gx9-target-fields.md` U3） |
| S5 | `0x40000` 高熵块的用途 | 可能是加密设置/密钥/随机池，别误写 | 只读比对多次上电/不同机器；在没有类型证据前不要把它当设置区 |

**判定口径的最后一句**：这 41 条 REFUSE 不是"没做完"，是"现有证据链到不了 GX9 地址"。任何一条要升级成 medium/high，必须至少补上 §8 里 S1/S3 之一的可复现证据，否则就是猜。
