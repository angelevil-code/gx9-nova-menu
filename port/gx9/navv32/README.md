# navv32 — navv28（LUT 直通）+ 多 LUT 槽位（`LUTSLOT`）

`navv32` 是 `port/gx9/navv28` 的**复制 + 一个特性**：AWAY 直通（navv28）原样保留，在它上面加
**一张卡里放多个 LUT、能当场切换**。navv28 及更早目录一个字节都没改（构建脚本前后各哈希一次
受保护树，见 §7）。

```
navv2 .. navv28   不动（构建时被哈希，前后不一致就拒绝发布）
navv32            = navv28 + LUTSLOT / LUTNAME0..7 + Looks 页第 4 行 "LUT slot"
```

## 1. 它解决什么

navv28 及以前只读**一个固定文件名** `a:\NOVALUT.BIN`：换 look 就得换卡、换文件。navv32 换成
"槽位"：

| CFG | 含义 |
|---|---|
| `LUTSLOT=0..7` | 这次开机打开第几个槽（默认 **0**） |
| `LUTNAME0..LUTNAME7` | 给 8 个槽改名（可选，8.3 文件名，写 `a:\NOVAHOLD.CFG`） |

默认文件名（不写 `LUTNAME` 时）：

| 槽 | 文件 | 槽 | 文件 |
|---|---|---|---|
| 0 | `NOVALUT.BIN` | 4 | `NOVALU3.BIN` |
| 1 | `NOVALU0.BIN` | 5 | `NOVALU4.BIN` |
| 2 | `NOVALU1.BIN` | 6 | `NOVALU5.BIN` |
| 3 | `NOVALU2.BIN` | 7 | `NOVALU6.BIN` |

（题目给的默认名列表有 9 个名字、槽位只有 8 个：槽 0 用 `NOVALUT.BIN`，槽 1..7 依次用
`NOVALU0..NOVALU6.BIN`；`NOVALU7.BIN` 本版没有槽位使用，留作以后第 9 槽。）

**卡上一个 `LUTSLOT`/`LUTNAME` 都不写 = navv28 的旧路径**（只读 `NOVALUT.BIN`，用文件头里的
serial，日志不多一个字段，也没有"回落"这回事）。这是逐字节等价的条件，见 §6。

## 2. 开机行为

1. `cfg_load()` 读 CFG；`LUTSLOT`/`LUTNAME<n>` 只在 `LUTHOOK=1` 或 `LUTPROBE=1` 的卡上生效
   （没有 LUT 引擎时载荷根本不打开任何 LUT 文件）。
2. 槽名/槽号在 `lut3d_init()` **之前**交给模块，`lut3d_init()` 打开该槽的文件。
3. 文件按 navv13 的格式校验：`NVLUTBIN` 魔数、version 1、header 32、729 节点、mode 7、flags 7、
   CRC-32 与 2916 个节点字节一致、每个节点字在范围内。
4. 失败就回落到 `a:\NOVALUT.BIN`（固定名，不再递归）；回落成功算"有表"，日志写
   `lutfallback=1`。回落也失败 = 没有表：`lutcard=0 lutcardwhy=0x67/0x68/0x69`，一个 section
   字节都不写，钩子照常安装，菜单选槽会提示 `No LUT file` 并把行退回去。

日志（`a:\NOVAHOLD.LOG`，只在 LUT 段出现；`when=install` 与 `when=final` 都有）：

```
lutslot=<实际请求的槽 0..7>
lutfile=<实际读到的文件名，回落时是 NOVALUT.BIN>
lutfallback=<0/1，1 = 该槽失败、用的是 NOVALUT.BIN 的表>
```

例：卡上 `LUTSLOT=1`、只有 `NOVALUT.BIN` →

```
lutcard=1 lutslot=1 lutfile=NOVALUT.BIN lutfallback=1
```

## 3. 签名：内容哈希，不是文件头里的 serial

固件用 section `+0xB70` 的 8 字节签名判断"这张表要不要重新上传"。以前 serial 来自文件头
（`+0x18`）——两张不同的表完全可能带着同一个头 serial（本项目自带的生成器默认 serial 就是固定
值），换槽后固件可能**不重传**，画面还是旧 look。

navv32 在**多 LUT 模式**下把 serial 定成**内容哈希**：

```
serial = CRC-32(2916 个节点字节)      // 文件格式本来就带这个 CRC，解析时重算并比对
```

即"内容哈希的前 4 字节"（CRC-32 本身是 4 字节）；内容不同 → 签名不同 → 固件重传。同一张表复制到
两个槽 → 同一个 serial（不必要地重传也不会发生）。

- 槽模式（写了 `LUTSLOT` 或任一 `LUTNAME`）：一律用内容哈希。
- navv28 模式（两个键都不写）：用文件头的 serial，**与 navv28 逐字节一致**。
- 与 `LUTSTR` 组合：rung 4 = 卡表原样（serial = 内容哈希）；rung 0..3 = 混合表，
  serial = `(内容哈希 & 0xFFFFFF) | ((0x4D+rung) << 24)`（navv21 的规则不变）。**换槽不改
  rung**，混合按新表重算。

## 4. 菜单：Looks 页第 4 行 `LUT slot`

Looks 页（第 7 页）现在是 4 行：`LUT On/Off` / `LUT select` / `LUT strength` / **`LUT slot`**。
`LUT slot` 有 8 个值 `Slot 0`..`Slot 7`，打开时显示模块当前槽。

操作（不重启）：

```
Fn2 点一下  -> 菜单占屏（AWAY 直通卡）
翻到 Looks -> 选 "LUT slot"
SET         -> 进入编辑
UP/DOWN     -> 选 0..7
SET         -> 立即重载：读文件 -> 校验 -> 按 LUTSTR 重算混合表 -> 走原有 lut3d_menu_apply()
               -> 两个已知 image section 的 729 节点 + 签名当场换掉
Fn2 再点    -> 回取景，看新 look
```

- `LUTHOOK=1 LUTPROBE=0` 时该行是**真功能**；`LUTHOOK=0` 或 `LUTPROBE=1` 时带 `*` 预览标记，
  确认不写 section，值退回原槽（和 `LUT strength` 行同一套判定）。
- 换槽**不会**把 LUT 打开/关掉：引擎的 On/Card 状态是权威；LUT 关着时换槽只准备表。
- 文件缺失但回落成功：行停在你选的槽，屏幕提示 `Missing slot: NOVALUT`，日志
  `lutfallback=1`；**不崩、不黑、不写坏 section**。
- 槽文件彻底没有：提示 `No LUT file`，行退回，section 原样。
- 只有**多 LUT 卡**会在菜单里把 `LUT On/Off`/`LUT select` 两行同步成引擎的真实状态（AWAY 卡在
  装机时直接 `lut3d_menu_apply(1,1)`，navv28 的页面会显示过时的 OFF/Identity）；navv28 模式
  的卡保持 navv28 的显示与字节。

## 5. 实现（只有 5 个文件相对 navv28 变了）

| 文件 | 变化 |
|---|---|
| `navanav.c` | CFG 键 `LUTSLOT`/`LUTNAME0..7` + 名字校验；开机把槽名/槽号交给模块；日志三字段（仅槽卡）；Looks 第 4 行 handler `v32_looks_slot()`；槽卡菜单状态同步 |
| `lut_hook.c` | 槽状态、8 个默认名、`name_ok()`、`path_of()`、`parse_card_at()`（唯一一次 `p_file_read`）、`load_slot()`（回落）、`lut3d_slot_*` API、内容哈希 serial、`lut3d_init()` 双路径 |
| `lut_hook.h` | 槽 API + `LUT_SLOTS`/`LUT_SLOT_NAME`/`LUT_WHY_SLOTNUM` |
| `nav_pages_v8.c` | `V_LUT_SLOT[]`、`R_LOOKS` 第 4 行、Looks 4 行、预览规则含 row 3 |
| `nav_pages_v8.h` | 注释（`nav_page_set_lut_live` 也管槽行） |

其余（`lut3d_lite` / `lut9` / `lut_str` / `lut_cfg` / `lut_relay.S` / 渲染 / 相机页 / 守卫 …）
与 navv28 **逐字节相同**（`check_navv32.py` B/G 段逐文件比对）。

`lut3d_slot_set()` 不写 section：它只"读文件 + 校验 + 重算表"，写入仍由 `lut3d_menu_apply()`
（navv13 起唯一的 apply 路径）完成——没有新钩子、没有新固件地址、没有第二条释放路径。

## 6. 与 navv28 的逐字节等价（条件与证据）

**条件**：CFG 里不写 `LUTSLOT`，也不写任何 `LUTNAME<n>`。

`test_navv32_equiv.py` 拿**两个真 BIN**（`out/GX9LDR_NAVV28.BIN` vs 本版 `out/navv32.sealed.bin`）
在 unicorn 里跑 15 个场景，每个场景比对：

- framebuffer（8 MiB 窗口）、整空间 store 审计（地址+宽度，PC 除外，两个载荷布局不同）
- 日志（只屏蔽每镜像不同的 `gxld=`）、**且确认没有 `lutslot=`/`lutfile=`/`lutfallback=`**
- 全部固件补丁字、两个 LUT section 镜像（各 0xB78）、卡文件集合与每个输出卡文件、文件 I/O 计数
- `cfg=` 识别键数不变（X2）

场景：AWAY+LUT（rung 4/2、无文件）、AWAY 无引擎、AWAY 两次点 Fn2、AWAY+LUTPROBE、
AWAY=0+LUT、REAL=1 相机页/提交、SAFE/IDGATE 拒绝、EXITWATCH+Fn2、预算到期、全关卡、安装拒绝。
**242 条断言全过**。

## 7. 构建与验证

```sh
sh port/gx9/navv32/build_navv32.sh            # 发布构建：跑全部测试 + 父套件
PARENTS=0 sh port/gx9/navv32/build_navv32.sh  # 迭代构建（跳过 2200+ 父断言）
```

产物：`out/GX9LDR_NAVV32.BIN`（sealed GXLD，270460 B）、`out/NOVALANG_NAVV32.BIN`（navv19 的
包，逐字节相同）、桌面卡 `GX9卡-多LUT`。

断言数（本版新增）：

| 套件 | 断言 | 内容 |
|---|---|---|
| `check_navv32.py` | **196** | 产物、5 文件 diff 图、唯一释放路径、CFG 契约、boot 顺序、RAM、LUT 模块逐字节、槽结构、日志门、Looks 页 |
| `test_navv32_equiv.py` | **242** | 15 场景 × 两真 BIN 逐字节等价 |
| `test_navv32_slots.py` | **332** | 8 槽加载、内容哈希签名、缺失/损坏回落、LUTNAME、菜单即时切换、LUTSTR 组合、释放幂等 |
| `mk_cards_navv32.py` | 24 | 卡 CFG（multi/no-profile）+ 3 张表 + 3 槽 + 菜单切换 |
| `run_parents.sh` | **2920** | navv19..navv28 原始套件（22 个，未改一文件）在 navv32 BIN 上，0 失败 |

合计本版自有断言 **≥ 770**（不含父套件）。父套件在本 BIN 上 **22 个套件 / 2920 条断言 / 0 失败**。

## 8. 桌面卡 `GX9卡-多LUT`

```
GX9LDR.BIN   270460 B   navv32 sealed
NOVAHOLD.CFG    509 B   AWAY=1 LUTHOOK=1 LUTSTR=4 LUTSLOT=0 PAGE=6 SEL=3
NOVALUT.BIN    2948 B   slot 0  反相表（Y'=63-Y）        content=0xE24E30EC
NOVALU0.BIN    2948 B   slot 1  恒等表（什么都不改）      content=0xB67FBA24
NOVALU1.BIN    2948 B   slot 2  暖色表（Cr+8 Cb-6 Y+2）  content=0xA8CF981E
NOVALANG.BIN  75008 B   navv19 的语言包
怎么做.txt              卡内说明
```

开机是 slot 0（反相）；点 Fn2 菜单直接停在 Looks 的 `LUT slot` 行（`PAGE=6 SEL=3`），
SET/UP/DOWN/SET 在 0/1/2 之间切换；三张表的 729 节点与内容哈希签名逐字节不同。
把 `NOVALU0.BIN` 删掉再选 slot 1，就是"回落"演示：画面回反相、日志 `lutfallback=1`、不崩。

## 9. 边界与未证

- **真机未跑**（本轮只在 unicorn 与静态层验证）。"取景里切换后立即可见"、"FAT 上 8.3 文件名
  大小写/长名行为"、"固件确实因签名变化而重传"三条属于**未证**；后者与本项目 navv13 的
  signature 机制同一个假设（reports/lut-audit-2026-12-09.md）。
- 槽号**不持久化**到 `a:\NOVAUI.CFG`：重启回到 CFG 的 `LUTSLOT`（强度 `LUTSTR` 仍持久化，
  和 navv21 一样）。这是有意的：卡上的 `LUTSLOT` 才是"这张卡从哪个 look 开始"。
- `LUTNAME` 必须是 8.3（1..8 基本名 + `.` + 1..3 扩展名，字母数字/`_`/`-`）；非法名被忽略
  （槽用默认名），载荷绝不拿未校验的名字拼路径。
- 8 个槽是上限；`NOVALU7.BIN` 这个名字本版没有默认槽位使用。
- 菜单里 `LUT On/Off`/`LUT select` 的真实状态同步只对**多 LUT 卡**生效（见 §4 末），navv28
  卡的旧显示口径保持不变以免破坏逐字节等价。

## 10. 许可/来源

全部代码在本仓库内，沿用项目既有约定（freestanding、无 libc、无堆、定点、只读卡文件）；
LUT 表格式、`lut9.c` 算术与 `lut_relay.S` 均来自 navv13..navv28 的既有实现，未引入第三方代码。
