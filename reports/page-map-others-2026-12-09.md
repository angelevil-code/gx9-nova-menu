# GX9 页 9 / 页 2 / 页 3 菜单行 → 字段映射（照 `page0-map` 方法）

> 2026-12-09 · 子任务 `page-other-map` · **纯静态分析**：未连相机、未发一帧、未改任何载荷/构建输入。
> 只读输入：`out/gx9_dec/03_program.bin`（GX9 V1.5，base `0x03E80000`）、`out/ramdump/*.BIN`（11 份 `GXRM` 真机 dump）、
> `repo/developer/src/natmenu_table.inc`（GX80 v1.2 模型，**只作同 id 名称参考**）、`out/page0-map/items.json`（同 id 交叉核对）。
> 本轮新增：本报告 + `out/page-map-others/scan.py` + `out/page-map-others/items.json`。
> 未改动：`port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、卡包、其他报告。
> 证据等级：**A** = 指令/字节级（`scan.py --verify` 15 条断言可逐条复算）· **B** = 强推断（分支/深度 2/值被变换/模型同名）· **C** = 未解。

---

## 0. 一页纸

| 问题 | 答案 | 等级 |
|---|---|---|
| 三个页表确实是注册表给的吗 | 是。`0x05EB0530`(A) 与 `0x05EB0590`(B) 都给出 page 9→`0x05EB23C0`(22 行)、page 2→`0x05EB3610`(32 行)、page 3→`0x05EB3358`(21 行) | **A** |
| 页 9 的 level-2 commit | **`0x0426E066`，与页 0 同一个函数、同一张 163 项跳表 `0x0426E0D8`**（`target = 0x426E0D8 + u32(entry)`） | **A** |
| 页 2 的 level-2 commit | **`0x0426D514`**。**它不是 `cmp.w #N + lsls/add pc + ldr/add pc` 跳表**，而是 `cmp/bgt/beq` 二分链 + 一个 10 项 `tbb`（item `0xE1..0xEA`） | **A** |
| 页 3 的 level-2 commit | **`0x0426CD8E`**，同样是 `cmp/bgt` 二分链（item `0x213..0x237`） | **A** |
| 页 9 有多少行真的进 case 体 | **18/22**（4 行落默认 `0x426E814`：`0x23/0x1F/0x32/0x28`） | **A** |
| 页 2 有多少行真的进 case 体 | **8/32**；其余 **24 行全部落默认 `0x426D5D4` → `0x426D81C`（只刷 UI，不写任何字段）** | **A** |
| 页 3 有多少行真的进 case 体 | **5/21**；其余 **16 行落默认 `0x426CE46`（pop 返回）** | **A** |
| 解出字段 | 页 9 **17**（A 8 / B 9）· 页 2 **8**（A 6 / B 2）· 页 3 **5**（A 2 / B 3）；**C=0** | — |
| `sub==0` 行 | 页 9 **4**（其中 1 行有死 case 字段 `0x08`）· 页 2 **21**（1 行死 case 字段 `0xB8`）· 页 3 **11** | **A** |
| 位域（读-改-写） | 页 9 **5** 项 · 页 2 **1** 项 · 页 3 **1** 项 | **A** |
| 与页 0 同构吗 | 页 9：**同 handler/同跳表**；10 个同 id 行的字段/类型/等级**逐项相同**。页 2/3：**分派结构不同且只覆盖少数行**（见 §8） | **A** |
| 真机 dump 交叉验证 | 三页行表在 11 份 dump 里 **33/33** 份的 id/type/sub 与模板一致；页 9 的 11 个非位域字段回读值 **11/11 落在各自 sub 值表内** | **A** |
| `page 2 = 曝光`、`page 3 = 对焦` 成立吗 | **不成立**。页 2 的 14 个同 id 名称全部来自共享 id 空间：**4 个在 GX80 模型里是 Setup 页项**（Sensor Cleaning / Menu Information / Reset Wi-Fi Settings / Exposure Comp. Reset），**10 个是 Custom 页项**（Video Button / AF-AE Lock Hold / Focus-Release Priority / AF Assist Lamp / Dial Guide / Rec Area / MF Guide / Highlight / Fn Button Set / Monitor Disp. Style）——**没有一个曝光行**（Exposure Mode / Shutter Type / Bracketing 都不在页 2）。页 3 的 id `0x213..0x238` 超出 GX80 共享/播放 id 空间（GX80 播放项是 `0x001..0x01E` + `play=1`），按 `natmenu.h:79` 记作 Playback | **B**（模型） |
| 照 page0 的做法先做哪页 | **页 9**。见 §10 | — |

**一句话**：页 9 是“第二个页 0”（同一个已跑通的 commit 函数，只是行表不同），17/22 行能直接映射到字段；
页 2/3 的 commit 函数虽然找到了，但它们的**分派只认各自行表里的一小部分 id**（8/32、5/21），
大部分行按 SET 在 level-2 上会被闸门放行、却落进“只刷新 UI”的默认分支——这是本轮最重要的新情况（§8.2）。

---

## 1. 方法与口径（与 `page0-map` 的异同）

完全沿用 `out/page0-map/scan_cases.py` 的六步：页表 → 分派 → case 体 → 值表 → 闸门 → 真机回读。

| 步骤 | page0-map | 本轮（页 9/2/3） |
|---|---|---|
| 1 页表 | 注册表读 `0x05EB08E0` | 同法读 A/B 两张注册表，确认 9/2/3 的页表基址与行数（§2） |
| 2 分派 | `cmp.w #0xA3` + `lsls/add pc/ldr/add pc` **跳表** `0x0426E0D8` | 页 9 **同一张跳表**；页 2/3 **没有这种跳表**，是 `cmp/bgt` 二分链（页 2 另有一个 10 项 `tbb`）。映射用 **unicorn 直接跑真机器码**得到（闸门打桩返回 0），再用静态反汇编抽样核对 |
| 3 case 体 | Thumb 污点传播（寄存器“地址来源”），判据：写 `mirror+off` 的值是否带 `G_VAL` 污点 | 同一份 Tracer；页 2/3 的 case 入口寄存器值由 unicorn 在分派结束时**实测捕获**再翻译成符号状态（`r4=G_VAL`、`r2=eep+0x498` 等随路径不同，不能照抄页 0 的 seed） |
| 4 值表 | 行 `+4` → `{u16 value; u8 state; u8 type; u32 sub}`，`0xFFFF` 终止 | 同 |
| 5 闸门 | `0x0413F8BE → 0x0413F890(level,table,item,value)`；`sub==0` 被拒 | 同（三页的 handler 首条 `bl` 都是 `0x0413F8BE`） |
| 6 真机回读 | 11 份 `GXRM` dump | 同；另把三页行表与模板逐字节比对（§9） |

**两条实现口径**（影响结果解释）：

1. **“回读口 = 写入字段”**沿用 page0-map 的约定：`read_field` 填主写入字段，另在 `read_fields_all` 里给 case 体实际读过的字段。
2. **条件分支**：Tracer 遇到条件分支时先走线性落空路径、分支目标进队列；同一地址只处理一次。
   因此 case 体里 `cmp G_VAL,#1; beq ...; movs r0,#0` 这类形状会把污点清掉——这类项要么降为 **B**，要么由人工按指令复核（本轮只有 `0x7B` 一项，见 §3 备注）。

---

## 2. 页注册表确认（A）

`read_registry()` 从 ROM 模板 `0x0472E69C`（启动时整块 memcpy 到 RAM `0x05EB0000`）读两张注册表：

| 表 | 基址 | 行数 | 内容（page/table） |
|---|---:|---:|---|
| A | `0x05EB0530` | 11 | `0x0F`→`0x05EB07C0` · `0x05`→`0x05EB45B0` · `0x10`→`0x05EB07D0` · `0x13`→`0x05EB23A8` · `0x14`→`0x05EB2370` · `0x00`→`0x05EB08E0` · `0x09`→`0x05EB23C0` · `0x01`→`0x05EB0670` · `0x02`→`0x05EB3610` · `0x15`→`0x05EB9660` · `0x03`→`0x05EB3358` |
| B | `0x05EB0590` | 8 | `0x05`→`0x05EB45B0` · `0x0C`→`0x05EB2388` · `0x00`→`0x05EB08E0` · `0x09`→`0x05EB23C0` · `0x01`→`0x05EB0670` · `0x02`→`0x05EB3610` · `0x15`→`0x05EB9660` · `0x03`→`0x05EB3358` |

三页在 A、B 两张表里的表指针一致（B 表里 page 9 的 state=1，A 表 state=4——这是模式差异，不影响行表内容）。

| page | 行表基址 | 行数 | 注册表 A 的 state |
|---:|---|---:|---:|
| 9 | `0x05EB23C0` | 22 | 4 |
| 2 | `0x05EB3610` | 32 | 4 |
| 3 | `0x05EB3358` | 21 | 4 |

---

## 3. 页 9（22 行）—— 与页 0 共用 commit

`handler = 0x0426E066`；item 取 `ldrh.w ip,[G_ITEM]`、`sub #2`、`cmp.w #0xA3`，然后 `0x0426E0D8` 起 163 项相对跳表。
页 9 的 22 个行 id 全在 `0x02..0xA4` 内，**全部落在跳表范围**。

| # | id | 名称 | read_field | write_target | sub | 证据 | 备注 |
|---:|---|---|---|---|---|---|---|
| 1 | `0x0023` | Rec Format (B) | `none` | `none` | 0x05EB2478 (2 值) | **A** | 分派默认 |
| 2 | `0x0008` | Rec Quality (B) | `mirror+0x3988` | `mirror+0x3988` | `0x00000000` | **B** | case 0x0426E55C; **闸门拒(sub==0)**; 经 0x0426E55E; 写@0x040168CA; 双写 eep+0x100,eep+0x102,eep+0x1AE…; 回读 0x0020 |
| 3 | `0x007B` | Snap Movie (B) | `mirror+0x3A4D` | `mirror+0x3A4D` | 0x05EB1F48 (3 值) | **B** | case 0x0426E90C; 人工覆盖字段; 经 0x0426E918; 写@0x04022FCA; 回读∈值表 |
| 4 | `0x005B` | unknown | `mirror+0x39AD` | `mirror+0x39AD` | 0x05EB48F0 (2 值) | **A** | case 0x0426E7DE; 经 0x0426E7E0; 写@0x04021350; 双写 eep+0x125; 与页0同字段; 回读∈值表 |
| 5 | `0x0025` | Continuous AF (B) | `mirror+0x390C` | `mirror+0x390C` | 0x05EB1758 (2 值) | **B** | case 0x0426E582; bfi@3 RMW; 经 0x0426E584; 写@0x04022DC4; 回读 bit3=0x0 |
| 6 | `0x0032` | Photo Style (B) | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 7 | `0x001F` | Filter Settings (B) | `none` | `none` | 0x05EB53B8 (3 值) | **A** | 分派默认 |
| 8 | `0x000A` | Metering Mode (A) | `mirror+0x38F6` | `mirror+0x38F6` | 0x05EB1940 (3 值) | **A** | case 0x0426E3BC; 经 0x0426E3C0; 写@0x041A10C0; 双写 eep+0x6E; 与页0同字段; 回读∈值表 |
| 9 | `0x0055` | Highlight Shadow (B) | `unknown` | `none` | `0x00000000` | **B** | case 0x0426E7A4; **闸门拒(sub==0)**; 动作行 |
| 10 | `0x0019` | i.Dynamic (B) | `mirror+0x393E` | `mirror+0x393E` | 0x05EB5240 (5 值) | **B** | case 0x0426E4FC; 经 0x041A10A0; 写@0x040209BC; 与页0同字段; 回读∈值表 |
| 11 | `0x0029` | i.Resolution (B) | `mirror+0x3928` | `mirror+0x3928` | 0x05EB31B0 (5 值) | **A** | case 0x0426E5EC; 经 0x0426E5EE; 写@0x040207E8; 与页0同字段; 回读∈值表 |
| 12 | `0x00A4` | unknown | `mirror+0x38EF` | `mirror+0x38EF` | 0x05EB0B88 (8 值) | **B** | case 0x0426E4F4; 经 0x04023868; 写@0x04026C82; 双写 eep+0x200,eep+0x67,mirror+0x3A88; 回读∈值表 |
| 13 | `0x007E` | Diffraction Compensation (B) | `mirror+0x3910` | `mirror+0x3910` | 0x05EB3050 (2 值) | **B** | case 0x0426E65C; bfi@11 RMW; 经 0x0426E65E; 写@0x04022A7E; 与页0同字段; 回读 bit11=0x0 |
| 14 | `0x0007` | Stabilizer (A) | `mirror+0x38F2` | `mirror+0x38F2` | 0x05EB1AD0 (5 值) | **A** | case 0x0426E3AA; 经 0x0426E3AC; 写@0x04021A46; 与页0同字段; 回读∈值表 |
| 15 | `0x0035` | Flkr Decrease (B) | `mirror+0x398D` | `mirror+0x398D` | 0x05EB1810 (5 值) | **A** | case 0x0426E62E; 直接写; 写@0x0426E638; 双写 eep+0x105; 回读∈值表 |
| 16 | `0x002A` | Ex. Tele Conv. (B) | `mirror+0x390C` | `mirror+0x390C` | 0x05EB2528 (2 值) | **B** | case 0x0426E5E4; bfi@9 RMW; 经 0x0426E5E6; 写@0x0401EC86; 回读 bit9=0x0 |
| 17 | `0x0006` | Digital Zoom (A) | `mirror+0x38F1` | `mirror+0x38F1` | 0x05EB1A90 (3 值) | **A** | case 0x0426E416; 经 0x0426E418; 写@0x04022BC4; 双写 eep+0x69; 与页0同字段; 回读∈值表 |
| 18 | `0x002D` | Picture Mode (B) | `mirror+0x390C` | `mirror+0x390C` | 0x05EB1740 (2 值) | **B** | case 0x0426E5AA; bfi@4 RMW; 写@0x0426E5C0; 回读 bit4=0x0 |
| 19 | `0x0027` | Mic Level Disp. (B) | `mirror+0x390C` | `mirror+0x390C` | 0x05EB1770 (2 值) | **B** | case 0x0426E5DC; bfi@8 RMW; 人工覆盖字段; 经 0x0426E5DE; 写@0x04021E5A; 回读 bit8=0x1 |
| 20 | `0x0028` | Mic Level Adj. (B) | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 21 | `0x0022` | Wind Cut (B) | `mirror+0x3926` | `mirror+0x3926` | 0x05EB2490 (5 值) | **A** | case 0x0426E564; 经 0x0426E566; 写@0x04022972; 回读∈值表 |
| 22 | `0x007F` | Wind Noise Canceller (B) | `mirror+0x3A57` | `mirror+0x3A57` | 0x05EB24C0 (3 值) | **A** | case 0x0426E56C; 经 0x0426E56E; 写@0x040229BC; 回读∈值表 |

要点：

- `0x23/0x1F/0x32/0x28` 落默认 `0x426E814`（`sl=1` 直接成功收尾，不写设置）；其中 `0x23`、`0x1F` **有 sub 值表却无 case**，`0x32`、`0x28` 是 `sub==0`。
- `0x08`（Rec Quality）有 16 位字段 `mirror+0x3988`，但 **sub==0 → 闸门拒**，属于“有 case 体但走不到”的死代码——与页 0 的 `0x02` Picture Size 同型。
- `0x07` 的 `state=2`（非 4）：按 page0-map 的口径，`state==4` 才是可选行；这一行即使有字段也不会被选中。
- `0x55`（Highlight Shadow）是**动作行**：case 体不读 `G_VAL`，只调 `0x0413F16C`。
- 5 个位域项全部集中在 `mirror+0x390C`（bit3/4/8/9）与 `mirror+0x3910`（bit11），必须读-改-写（§7）。

---

## 4. 页 2（32 行）—— `0x0426D514` 只覆盖 8 行

`handler = 0x0426D514`；`push {r4,r5,r6,lr}` → `bl 0x0413F8BE`（闸门）→ `ldrh r0,[G_ITEM]`，然后**二分 cmp 链**：
`cmp #0xE0` / `cmp #0xCF` / `cmp #0xB6` … `cmp #0x100`，以及 `sub #0xE1; cmp #0xA; tbb` 处理 `0xE1..0xEA`。

**分派覆盖（unicorn 跑真机器码，item 取行表里每个 id）**：8 个行 id 有 case，24 个落默认 `0x426D5D4`。
（对照：level-1 打开 handler `0x0426EB4A` 用 `subs #0xB5; cmp #0x4D; tbb` 覆盖 `0xB5..0x102`——行 id 空间是连续的。）

| # | id | 名称 | read_field | write_target | sub | 证据 | 备注 |
|---:|---|---|---|---|---|---|---|
| 1 | `0x00ED` | Dial Guide (B) | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 2 | `0x00F1` | Video Button (B) | `mirror+0x3439` | `mirror+0x3439` | 0x05EB45F0 (3 值) | **A** | case 0x0426D690; 经 0x0426D802; 写@0x042A28B8; 回读∉值表 |
| 3 | `0x00C0` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 4 | `0x00C8` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 5 | `0x00C7` | unknown | `none` | `none` | 0x05EB42C8 (2 值) | **A** | 分派默认 |
| 6 | `0x00DC` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 7 | `0x00F0` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 8 | `0x00FC` | unknown | `mirror+0x3DEF` | `mirror+0x3DEF` | 0x05EB42F8 (2 值) | **B** | case 0x0426D5F6; 经 0x0426D600; 写@0x04020B84; 回读∈值表 |
| 9 | `0x00B8` | unknown | `mirror+0x3C9E` | `mirror+0x3C9E` | `0x00000000` | **A** | case 0x0426D63E; **闸门拒(sub==0)**; 直接写; 写@0x0426D6FC; 双写 eep+0x416; 回读 0x01 |
| 10 | `0x00B9` | Sensor Cleaning (B) | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 11 | `0x00E4` | Monitor Disp. Style (B) | `mirror+0x3C56` | `mirror+0x3C56` | 0x05EB4168 (2 值) | **A** | case 0x0426D798; 经 0x0426D79A; 写@0x0401EA58; 双写 eep+0x3CE; 回读∈值表 |
| 12 | `0x00B5` | unknown | `none` | `none` | 0x05EB3820 (13 值) | **A** | 分派默认 |
| 13 | `0x00C4` | Exposure Comp. Reset (B) | `none` | `none` | 0x05EB3820 (13 值) | **A** | 分派默认 |
| 14 | `0x00CD` | unknown | `mirror+0x3C4F` | `mirror+0x3C4F` | 0x05EB3940 (4 值) | **A** | case 0x0426D5DE; 经 0x0426D5E0; 写@0x041AAB52; 双写 eep+0x3C7,eep+0x3C8; 回读∈值表 |
| 15 | `0x00F3` | MF Guide (B) | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 16 | `0x00BF` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 17 | `0x00D5` | AF/AE Lock Hold (B) | `none` | `none` | 0x05EB39A8 (3 值) | **A** | 分派默认 |
| 18 | `0x00C1` | Reset Wi-Fi Settings (B) | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 19 | `0x00CA` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 20 | `0x00F6` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 21 | `0x00BC` | Menu Information (B) | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 22 | `0x00BD` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 23 | `0x00DF` | AF Assist Lamp (B) | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 24 | `0x00D8` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 25 | `0x00D7` | Focus/Release Priority (B) | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 26 | `0x00EE` | Rec Area (B) | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 27 | `0x00D1` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 28 | `0x00F8` | unknown | `mirror+0x454` | `mirror+0x454` | 0x05EB43E0 (2 值) | **A** | case 0x0426D692; 直接写; 写@0x0426D80C; 回读∈值表 |
| 29 | `0x00F9` | Highlight (B) | `mirror+0x37D4` | `mirror+0x37D4` | 0x05EB43F8 (2 值) | **A** | case 0x0426D812; 直接写; 写@0x0426D816; 回读∈值表 |
| 30 | `0x00FA` | Fn Button Set (B) | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 31 | `0x00EC` | unknown | `mirror+0x3D20` | `mirror+0x3D20` | 0x05EB43C8 (2 值) | **B** | case 0x0426D67A; bfi@31 RMW; 经 0x0426D7E0; 写@0x0401E788; 回读 bit31=0x0 |
| 32 | `0x00CB` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |

要点：

- 只有 `0xB8/0xCD/0xE4/0xEC/0xF1/0xF8/0xF9/0xFC` 这 8 个 id 在 handler 里有分支；其中 `0xB8` 是 `sub==0` 的死 case。
- **`0xB5`（13 值）、`0xC4`（13 值）、`0xC7`（2 值）、`0xD5`（3 值）这 4 个有值行在 level-2 上没有分支**：闸门会放行（sub 非 0、值合法），但 case 体不写任何字段，只 `b 0x426D81C`（`bl 0x413E53A; bl 0x41AFE5E` UI 刷新后返回 1）。
- `0xC4` 的 `state=1`（不可选）。
- 页身份：14 个同 id 名称按 GX80 模型的 `page_idx` 字段是 **4 个 Setup(2) + 10 个 Custom(1)**，再加 18 个 GX9 新 id——更像“设置/自定义混合页”，**不是曝光页**（曝光行 Exposure Mode/Shutter Type/Bracketing 一个都不在）。
- `0xF1` 的回读值 `0x00` 不在其 sub 值表 `{1,2,3}` 内（`in_sub=False`）——字段 `mirror+0x3439` 可能是“未设置/自动”的独立态，需要动态确认。

---

## 5. 页 3（21 行）—— `0x0426CD8E` 只覆盖 5 行

`handler = 0x0426CD8E`；`push {r4,lr}` → `bl 0x0413F8BE` → `ldrh r1,[G_ITEM]`，然后二分 cmp 链（`cmp #0x221` / `cmp #0x218` / `sub #0x213` …）。

**分派覆盖**：`0x215/0x21C/0x220/0x225/0x22F` 五个 id 有 case，其余 16 行落默认 `0x426CE46`（`pop {r4,lr}; movs r0,#1; b.w 0x4265858`）。
（对照：level-1 打开 handler `0x0426CF9C` 用 `subw #0x213; cmp #0x26; tbb` 覆盖 `0x213..0x239`。）

| # | id | 名称 | read_field | write_target | sub | 证据 | 备注 |
|---:|---|---|---|---|---|---|---|
| 1 | `0x0215` | unknown | `mirror+0x104D` | `mirror+0x104D` | 0x05EB3448 (3 值) | **A** | case 0x0426CE22; 直接写; 写@0x0426CE26 |
| 2 | `0x0224` | unknown | `none` | `none` | 0x05EB35F0 (3 值) | **A** | 分派默认 |
| 3 | `0x0213` | unknown | `none` | `none` | 0x05EB3560 (3 值) | **A** | 分派默认 |
| 4 | `0x0220` | unknown | `mirror+0x3D20` | `mirror+0x3D20` | 0x05EB3428 (3 值) | **B** | case 0x0426CE38; bfi@8 RMW; 经 0x0426CE38; 写@0x0426CD32; 回读 bit8=0x1 |
| 5 | `0x0221` | unknown | `none` | `none` | 0x05EB59B8 (2 值) | **A** | 分派默认 |
| 6 | `0x0225` | unknown | `mirror+0x2B44` | `mirror+0x2B44` | 0x05EB3580 (2 值) | **B** | case 0x0426CE58; 经 0x0426CE7C; 写@0x042F4318 |
| 7 | `0x022E` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 8 | `0x0231` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 9 | `0x0230` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 10 | `0x0238` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 11 | `0x022C` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 12 | `0x0222` | unknown | `none` | `none` | 0x05EB59D0 (2 值) | **A** | 分派默认 |
| 13 | `0x0218` | unknown | `none` | `none` | 0x05EB5968 (2 值) | **A** | 分派默认 |
| 14 | `0x0219` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 15 | `0x021B` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 16 | `0x0226` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 17 | `0x022A` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 18 | `0x0229` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |
| 19 | `0x021C` | unknown | `mirror+0x3C5B` | `mirror+0x3C5B` | 0x05EB3548 (2 值) | **B** | case 0x0426CE3E; 经 0x0426CE3E; 写@0x04271026; 双写 eep+0x3D3; 回读∈值表 |
| 20 | `0x022F` | unknown | `mirror+0x3D11` | `mirror+0x3D11` | 0x05EB35D8 (2 值) | **A** | case 0x0426CE80; 经 0x0426CE82; 写@0x04022E1A; 双写 eep+0x489; 回读∈值表 |
| 21 | `0x022D` | unknown | `none` | `none` | `0x00000000` | **A** | 分派默认; **闸门拒(sub==0)** |

要点：

- `0x215` 的 case `0x426CE22` 把 `G_VAL`（u8）写到 **`mirror+0x104D`**（`0x06138CDD`）；该地址不在 11 份 dump 的 mirror 窗口内（窗口是 `0x06137C00..0x06138400`），所以无真机回读。
- `0x225` 的 case 以尾调用 `b.w 0x42F42F4` 结束，真正写字段在 `0x42F430E..0x42F4318`：`strh r4,[0x0613A7D4]` = **`mirror+0x2B44`**（16 位）。
- `0x220` 是位域：`mirror+0x3D20` **bit8**；`0x21C` 写 `mirror+0x3C5B`；`0x22F` 写 `mirror+0x3D11`。
- **有值但无分支的 5 行**：`0x213/0x218/0x221/0x222/0x224`（sub 都非 0）——与页 2 同理，level-2 上不写字段。
- 页 3 的 21 个 id 全在 `0x213..0x238`，**不在 GX80 模型的共享 id 空间**（`natmenu.h:79` 注明播放页用独立 id 空间），因此本页名称全部 `unknown`；页身份按 `natmenu.h:79` 记作 **Playback（B）**。

---

## 6. 统计

### 6.1 三页总表

| page | 行数 | 解出字段 | A | B | C | `sub==0` | 其中“有字段但闸门拒” | 有 case 的行 | 落默认的行 | 位域 | 名称 A / B / unknown |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 9 | 22 | **17** | 8 | 9 | 0 | **4** | 1 | 18 | 4 | 5 | 3 / 17 / 2 |
| 2 | 32 | **8** | 6 | 2 | 0 | **21** | 1 | 8 | 24 | 1 | 0 / 14 / 18 |
| 3 | 21 | **5** | 2 | 3 | 0 | **11** | 0 | 5 | 16 | 1 | 0 / 0 / 21 |

> “解出字段”= `write_target` 不是 `none/unknown` 的行（含 1 行死 case：页 9 `0x08`、页 2 `0xB8`）。
> 因此**level-2 上真正可写**的字段：页 9 = 16、页 2 = 7、页 3 = 5。

### 6.2 `sub==0` 行清单（闸门直接拒）

- **页 9（4 行）**：`0x0008` `0x0032` `0x0055` `0x0028`
- **页 2（21 行）**：`0x00ED` `0x00C0` `0x00C8` `0x00DC` `0x00F0` `0x00B8` `0x00B9` `0x00F3` `0x00BF` `0x00C1` `0x00CA` `0x00F6` `0x00BC` `0x00BD` `0x00DF` `0x00D8` `0x00D7` `0x00EE` `0x00D1` `0x00FA` `0x00CB`
- **页 3（11 行）**：`0x022E` `0x0231` `0x0230` `0x0238` `0x022C` `0x0219` `0x021B` `0x0226` `0x022A` `0x0229` `0x022D`

判据（与 page0-map 同一条链）：`0x0413F8BE` → `0x0413F890(level=2, table, item, value)` → `0x0413C7F2(table,item)` 返回 **sub** → `0x0413C810(sub,value)`；
`0x0413C810` 第一句 `cmp r0,#0; beq 0x413C830`（返回 0）⇒ `sub==0` 时闸门返回 1 ⇒ handler 的 `bne` 分支直接返回，**case 体不会执行**。

### 6.3 落默认（handler 无该 item 分支）的行

- **页 9（4 行）**：`0x0023` `0x0032` `0x001F` `0x0028`
- **页 2（24 行）**：`0x00ED` `0x00C0` `0x00C8` `0x00C7` `0x00DC` `0x00F0` `0x00B9` `0x00B5` `0x00C4` `0x00F3` `0x00BF` `0x00D5` `0x00C1` `0x00CA` `0x00F6` `0x00BC` `0x00BD` `0x00DF` `0x00D8` `0x00D7` `0x00EE` `0x00D1` `0x00FA` `0x00CB`
- **页 3（16 行）**：`0x0224` `0x0213` `0x0221` `0x022E` `0x0231` `0x0230` `0x0238` `0x022C` `0x0222` `0x0218` `0x0219` `0x021B` `0x0226` `0x022A` `0x0229` `0x022D`

---

## 7. 位域（读-改-写）单列表

这些项**不能**整字写：必须先读回、`bfi` 改位、再写回；同一字里还住着别的项，整字覆盖会把兄弟项一起改掉。

| page | id | 名称 | 字段 | bit | case | 写指令 | via（setter/调用点） | 双写/派生 |
|---:|---|---|---|---:|---|---|---|---|
| 9 | `0x0025` | Continuous AF (B) | `mirror+0x390C` | 3 | `0x0426E582` | `0x04022DC4` | `0x0426E584` | — |
| 9 | `0x007E` | Diffraction Compensation (B) | `mirror+0x3910` | 11 | `0x0426E65C` | `0x04022A7E` | `0x0426E65E` | — |
| 9 | `0x002A` | Ex. Tele Conv. (B) | `mirror+0x390C` | 9 | `0x0426E5E4` | `0x0401EC86` | `0x0426E5E6` | — |
| 9 | `0x002D` | Picture Mode (B) | `mirror+0x390C` | 4 | `0x0426E5AA` | `0x0426E5C0` | — | — |
| 9 | `0x0027` | Mic Level Disp. (B) | `mirror+0x390C` | 8 | `0x0426E5DC` | `0x04021E5A` | `0x0426E5DE` | — |
| 2 | `0x00EC` | unknown | `mirror+0x3D20` | 31 | `0x0426D67A` | `0x0401E788` | `0x0426D7E0` | — |
| 3 | `0x0220` | unknown | `mirror+0x3D20` | 8 | `0x0426CE38` | `0x0426CD32` | `0x0426CE38` | — |

位域族：`mirror+0x390C` 上住着 **bit3=`0x25` / bit4=`0x2D` / bit8=`0x27` / bit9=`0x2A`** 四个页 9 项；
`mirror+0x3D20` 上住着 **bit8=`0x220`（页 3）/ bit31=`0xEC`（页 2）**。

---

## 8. 与 page0 的同构性对比

### 8.1 页 9：几乎完全同构

- **同一个 handler** `0x0426E066`，**同一张跳表** `0x0426E0D8`（163 项 / 92 个不同目标 / 默认 `0x426E814` ×72）——`scan.py --verify` 用 unicorn 复算 **163/163 一致**。
- 页 9 与页 0 的**同 id 行 10 个**（`0x06/0x07/0x0A/0x19/0x1F/0x29/0x32/0x55/0x5B/0x7E`），本轮结果与 `out/page0-map/items.json` **逐项相同**（字段、类型、等级）：

| id | 页 0 write_target | 页 9 write_target | 一致 |
|---|---|---|---|
| `0x0006` | `mirror+0x38F1` (direct8) | `mirror+0x38F1` (direct8) | ✅ |
| `0x0007` | `mirror+0x38F2` (direct8) | `mirror+0x38F2` (direct8) | ✅ |
| `0x000A` | `mirror+0x38F6` (direct8) | `mirror+0x38F6` (direct8) | ✅ |
| `0x0019` | `mirror+0x393E` (direct8) | `mirror+0x393E` (direct8) | ✅ |
| `0x001F` | `none` (noop(default)) | `none` (noop(default)) | ✅ |
| `0x0029` | `mirror+0x3928` (direct8) | `mirror+0x3928` (direct8) | ✅ |
| `0x0032` | `none` (noop(default)) | `none` (noop(default)) | ✅ |
| `0x0055` | `none` (action(no-value)) | `none` (action(no-value)) | ✅ |
| `0x005B` | `mirror+0x39AD` (direct8) | `mirror+0x39AD` (direct8) | ✅ |
| `0x007E` | `mirror+0x3910` (bitfield) | `mirror+0x3910` (bitfield) | ✅ |

⇒ 页 9 可以直接复用 page0-map 的结论与写法，**不需要新的动态验证**（同一段代码已经在页 0 上跑通）。

### 8.2 页 2/3：分派结构不同，且只覆盖少数行（本轮最重要的新情况）

| 维度 | 页 0/9 | 页 2 | 页 3 |
|---|---|---|---|
| 分派形态 | `cmp.w #0xA3` + `lsls/add pc/ldr/add pc` 绝对跳表 | `cmp/bgt/beq` 二分链 + 10 项 `tbb` | `cmp/bgt/beq` 二分链 |
| item 空间 | `0x02..0xA4`（163 项全覆盖） | `0xB6..0x101`（28 个不同目标） | `0x213..0x237`（9 个不同目标） |
| handler 覆盖本页行 | **32/32**（页 0）/ 18/22（页 9） | **8/32** | **5/21** |
| 覆盖不到的行的行为 | — | `b 0x426D5D4` → `0x426D81C`：`bl 0x413E53A; bl 0x41AFE5E` 刷 UI 后返回 1，**不写任何设置** | `pop {r4,lr}; movs r0,#1; b.w 0x4265858`，**不写任何设置** |

页 2 的 handler 覆盖的 28 个 id 里，**只有 8 个出现在页 2 行表**；
反过来，页 2 行表里的 **4 个有值行 `0xB5/0xC4/0xC7/0xD5` 在 handler 里没有分支**。
页 3 同理：有值行 `0x213/0x218/0x221/0x222/0x224` 没有分支。

**行 id 就是 item id，不是“id 空间错位”**：页 2 的 level-1（打开）handler `0x0426EB4A` 用 `subs #0xB5; cmp #0x4D; tbb`（78 项）按行 id 分派；
页 3 的 level-1 handler `0x0426CF9C` 用 `subw #0x213; cmp #0x26; tbb`（0x27 项）按行 id 分派。两页的 L1 覆盖范围与各自行表 id 逐一对上。

这不是“解错了”：`scan.py --verify` 用 unicorn 跑真机器码抽了 14 条分派断言（含 8 个页 2 行、5 个页 3 行、默认项），全部 PASS；
并且 8 个页 2 有分支的行里，`0xB8/0xBB/0xC3…` 这些 id 与页 2 行表的重合关系与静态 `cmp` 链逐条吻合。
**结论只到“level-2 这条路上没有分支”**；这些行的值是否经由“打开子屏 → 在子屏里提交”的另一条路写入，本轮没有追（见 §12）。

---

## 9. 真机 RAM dump 交叉验证

11 份 `GXRM` dump（`A1-liveview / B1-4x3 / B2-3x2 / B3-16x9 / B4-1x1 / D-downkey / GX9RAM / GX9RAM_full / K-aeflock / M-menukey / U-upkey`）。

**行表一致性**：把每份 dump 里 page 9/2/3 的行表按 `{u16 id; u8 state; u8 type; u32 sub}` 与模板逐行比 id/type/sub（state 会随运行变，不比）：

| page | 比对份数 | id/type/sub 一致 |
|---:|---:|---:|
| 9 | 11 | **11/11** |
| 2 | 11 | **11/11** |
| 3 | 11 | **11/11** |

**字段回读自洽性**（回读值是否落在该行自己的 sub 值表里）：

| page | 有 sub 值表的非位域字段 | 回读 ∈ 自己 sub 值表 | 备注 |
|---:|---:|---:|---|
| 9 | 11 | **11/11** | 位域 5 项另按 bit 回读（全部同一 dump 值） |
| 2 | 6 | **5/6** | `0x00F1` 回读值 ∉ 值表 |
| 3 | 2 | **2/2** | `0x215`/`0x225` 的字段在 mirror dump 窗口外（无回读） |

字段地址不在 dump 窗口时（mirror 窗口只有 `0x06137C00..0x06138400` + `0x0613B000..0x0613C400`），`items.json` 里就不给 `live_values`——**不猜**。

---

## 10. 照 `page0-map` 的做法，先做哪页：**页 9**

| 判据 | 页 9 | 页 2 | 页 3 |
|---|---:|---:|---:|
| 有 case 的行 | **18/22 (82%)** | 8/32 (25%) | 5/21 (24%) |
| 解出字段 | **17** | 8 | 5 |
| 其中 A 级 | **8** | 6 | 2 |
| `sub==0` 行（要另找通道） | **4** | 21 | 11 |
| 位域 RMW | 5（集中在 2 个字） | 1 | 1 |
| 需要的“新”验证 | **几乎为零**：handler/跳表/字段全部与页 0 同源，10/10 同 id 逐项吻合 | 要先解释“24 行无分支” | 要先解释“16 行无分支” |

**推荐顺序：页 9 → 页 3 → 页 2。** 理由：

1. **页 9 就是“第二个页 0”**：commit 函数、跳表、写字段的 setter 全部复用了页 0 已经真机跑通的那条链；
   本轮 17 个字段里有 8 个 A 级、5 个位域只需按 bit RMW，落地最小。
2. **页 2/3 的主要成本不在“找字段”，而在“解释为什么大多数行没有 commit 分支”**：
   页 2 的 32 行里 21 行 `sub==0`、24 行落默认；页 3 的 21 行里 11 行 `sub==0`、16 行落默认。
   在这条异常澄清之前，把它们写进载荷只能做到“按 SET 不写设置”，没有收益。
3. 页 3 比页 2 稍微值得先做：字段/行比例相近（5/21=24% vs 8/32=25%，但页 3 的 5 个 case 全部有效、`sub==0` 占比更低 52% vs 66%），
   且页 3 的 handler 覆盖的 5 个 id **全部**在页 3 行表里（页 2 的 handler 覆盖 28 个 id 却只有 8 个在本页）。

页 9 落地时的具体清单：

- **可直接写**（sub 非 0、闸门放行、A/B）：`0x5B/0x7B/0x25/0x0A/0x19/0x29/0xA4/0x7E/0x07/0x35/0x2A/0x06/0x2D/0x27/0x22/0x7F` 共 16 行。
- **要另找通道**：`0x08`（sub==0，有字段但闸门拒）、`0x32/0x28`（sub==0 且默认 noop）；`0x23/0x1F`（有值表但 handler 无 case）；`0x55`（动作行）。
- **位域必须 RMW**：`0x25(bit3) 0x2D(bit4) 0x27(bit8) 0x2A(bit9)` → `mirror+0x390C`；`0x7E(bit11)` → `mirror+0x3910`。

---

## 11. 复跑与断言

```bash
PYTHONIOENCODING=utf-8 python out/page-map-others/scan.py --verify   # 15 条 A 级断言，期望 15 PASS / 0 FAIL
PYTHONIOENCODING=utf-8 python out/page-map-others/scan.py            # 三页摘要表
PYTHONIOENCODING=utf-8 python out/page-map-others/scan.py --json     # 写 out/page-map-others/items.json
PYTHONIOENCODING=utf-8 python out/page-map-others/scan.py --disasm 0x0B8   # 单 item 的 case 体 + 事件
```

`--verify` 覆盖：注册表 A 11 行 + 三页表指针 / 三页行数 / 页 0/9 跳表 163·92·72 / 页 9 与页 0 同 handler /
闸门首指令 → `G_VAL` / 页 2/3 分派抽样 14 条（unicorn）/ 页 0/9 仿真 vs 跳表 163/163 / 真机 dump 行表 33/33。

---

## 12. 未解项与限制

1. **页 2/3 的“无分支行”怎么提交值**（最大缺口）：本轮只证明 level-2 handler 没有这些 item 的分支、默认路径不写字段；
   没有追“L1 case 打开的子屏/子页（`0x0F/0x05/0x10/0x13/0x14`）里是否另有一条提交路径”。
   要闭环需要动态：在真机上对 `0xB5/0xC4/0xC7/0xD5`（页 2）与 `0x213/0x218/0x221/0x222/0x224`（页 3）按 SET，观察 mirror 是否变化，或对 `0x0426D514/0x0426CD8E` 下断。
2. **页 3 的名称全 unknown**：`0x213..0x238` 不在 GX80 共享 id 空间；要拿到标题得解播放页的 title-sid 表（或真机 OSD 截图），本轮没有这条通道，**不编名称**。
3. **两项人工覆盖**：`0x27`（`mirror+0x390C` bit8，而非 UI 缓存 `menu@0x05EC7038`）、`0x7B`（`mirror+0x3A4D`，值经 `r0` 透传且 `==2` 分支不写）——理由写在 `scan.py: PRIMARY_OVERRIDE` 与 `items.json.override`。
4. Tracer 的**条件分支**只保证“线性落空路径”先行（page0 同款限制）：带 `cmp G_VAL` 的 case 体会降 B 或需人工复核；
   预索引写回（`ldr rX,[rY,#imm]!`）不建模（与 page0 同）。本轮被映射的项里没有命中后者的写。
5. `state==2/1` 的行（页 9 `0x07`、页 2 `0xC4`）按 page0 口径**不是可选行**；字段虽解出，UI 上选不中。

---

## 附录 A. 分派表（item → case）

### A.1 页 9（与页 0 同一张 163 项跳表，仅列页 9 用到的 id）

| id | idx | case | 默认? |
|---|---:|---|---|
| `0x0023` | 33 | `0x0426E814` | 是 |
| `0x0008` | 6 | `0x0426E55C` |  |
| `0x007B` | 121 | `0x0426E90C` |  |
| `0x005B` | 89 | `0x0426E7DE` |  |
| `0x0025` | 35 | `0x0426E582` |  |
| `0x0032` | 48 | `0x0426E814` | 是 |
| `0x001F` | 29 | `0x0426E814` | 是 |
| `0x000A` | 8 | `0x0426E3BC` |  |
| `0x0055` | 83 | `0x0426E7A4` |  |
| `0x0019` | 23 | `0x0426E4FC` |  |
| `0x0029` | 39 | `0x0426E5EC` |  |
| `0x00A4` | 162 | `0x0426E4F4` |  |
| `0x007E` | 124 | `0x0426E65C` |  |
| `0x0007` | 5 | `0x0426E3AA` |  |
| `0x0035` | 51 | `0x0426E62E` |  |
| `0x002A` | 40 | `0x0426E5E4` |  |
| `0x0006` | 4 | `0x0426E416` |  |
| `0x002D` | 43 | `0x0426E5AA` |  |
| `0x0027` | 37 | `0x0426E5DC` |  |
| `0x0028` | 38 | `0x0426E814` | 是 |
| `0x0022` | 32 | `0x0426E564` |  |
| `0x007F` | 125 | `0x0426E56C` |  |

### A.2 页 2（`0x0426D514`，unicorn 解码）

| 行 id | case | 说明 |
|---|---|---|
| `0x00ED` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00F1` | `0x0426D690` | 有分支 |
| `0x00C0` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00C8` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00C7` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00DC` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00F0` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00FC` | `0x0426D5F6` | 有分支 |
| `0x00B8` | `0x0426D63E` | 有分支 |
| `0x00B9` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00E4` | `0x0426D798` | 有分支 |
| `0x00B5` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00C4` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00CD` | `0x0426D5DE` | 有分支 |
| `0x00F3` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00BF` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00D5` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00C1` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00CA` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00F6` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00BC` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00BD` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00DF` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00D8` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00D7` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00EE` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00D1` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00F8` | `0x0426D692` | 有分支 |
| `0x00F9` | `0x0426D812` | 有分支 |
| `0x00FA` | `0x0426D5D4` | handler 无分支 → 默认 |
| `0x00EC` | `0x0426D67A` | 有分支 |
| `0x00CB` | `0x0426D5D4` | handler 无分支 → 默认 |

### A.3 页 3（`0x0426CD8E`，unicorn 解码）

| 行 id | case | 说明 |
|---|---|---|
| `0x0215` | `0x0426CE22` | 有分支 |
| `0x0224` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x0213` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x0220` | `0x0426CE38` | 有分支 |
| `0x0221` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x0225` | `0x0426CE58` | 有分支 |
| `0x022E` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x0231` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x0230` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x0238` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x022C` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x0222` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x0218` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x0219` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x021B` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x0226` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x022A` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x0229` | `0x0426CE46` | handler 无分支 → 默认 |
| `0x021C` | `0x0426CE3E` | 有分支 |
| `0x022F` | `0x0426CE80` | 有分支 |
| `0x022D` | `0x0426CE46` | handler 无分支 → 默认 |

## 附录 B. 文件清单

| 文件 | 作用 |
|---|---|
| `out/page-map-others/scan.py` | 可复跑扫描器（页 9 跳表 + 页 2/3 unicorn 分派 + Tracer + dump 回读） |
| `out/page-map-others/items.json` | 三页逐行结果（结构照 page0-map，`pages` 按页分组 + 扁平 `items`） |
| `reports/page-map-others-2026-12-09.md` | 本报告 |
