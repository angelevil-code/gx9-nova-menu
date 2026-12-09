# navv10 — navv9 + 相机第 0 页的**真读真写**（M7）

本目录是**纯新增**产物：`port/gx9/navv9/`（以及 navv2…navv8、`novahold/`、`novanav/`、`hookdraw/`、`repo/`）
全部是**只读输入**。`build_navv10.sh` 在构建前后各校验一次受保护目录清单（`out/protected-before.txt`，
路径/大小/mtime，`out*` 与 `__pycache__` 剪掉）与 **13 个 BIN 的 sha256**（9 个已发布 + navv6/7/8/9），
`test_navv10_guard.py` 另钉住 **16 个 BIN + 2 个语言目录**。任一变化即拒绝出包。
所以"没动 navv9 及以下"是**构建关卡**，不是承诺。

- 产物：`out/GX9LDR_NAVV10.BIN`（GXLD + **40 B GX9S 自校验尾**，**221,448 B**；裸包 **221,408 B**
  `e821e860…`；封尾 `8a390f05…`；入口符号 `0x00A13008`）
- 语言包：`out/NOVALANG_NAVV10.BIN`（**75,008 B**，`7a5365dd…`，**就是 navv9 的那一份，逐字节相同**）
- 构建：`sh port/gx9/navv10/build_navv10.sh`（全离线；两次独立链接逐字节相同）
- 断言：**466 条**（6 组，0 failed）——见 §7
- 逐像素证据：`out/navv10/1-camera-page.png`（页打开时）、`2-edit-row.png`（SET 进改值态）、
  `3-after-write.png`（↓ SET 之后：行显示 3:2，相机字段 = `0x0200`）——
  由 `navv10_shot.py` 从**载荷自己画出的前缓冲**导出
- 桌面卡：`GX9卡-navv10-真读写`（`OSDOFF=1 MUTEKEY=2 REAL=1 P0L1=1`）与
  `GX9卡-navv10-对照`（同一份 BIN，只有 `REAL=0`），各含封尾 BIN + `NOVALANG.BIN` + `NOVAHOLD.CFG`
  （`check_card_cfg.py` **PASS**）+ `怎么用.txt`

---

## 0. 一页纸（数字先给）

| 问题 | 答案 |
|---|---|
| 相机第 0 页 32 行里，真读了**几行** | **24 行**（22 行对得上值表 → 显示索引；2 行有字段但无值表 → 显示「?」；8 行没有字段） |
| 真写了**几行** | **22 行**（`items.json` 里 sub 表非空且过 level-2 闸门的 22 行），走固件自己的 level-2 commit + 回读校验 |
| 9 个 `sub==0` 的行走哪条路 | **方案 A（level-1）**：`p_call(0x04270042)` 且 `level=1`，把 SET 交给固件自己的打开处理器 `0x0426F412`；默认 `P0L1=1` 还会**解除冻结把屏幕交还相机**。**方案 B（注入合成 sub 表）没做**，留 TODO（§5.3） |
| 8 个无字段行 | 6 个 level-2 no-op + 2 个 action 行：行标题带 `*`、help 写明「按 SET 打开相机自己的菜单」，SET 同样走 level-1 |
| 位域 6 项怎么保证不误伤别的位 | 我们**从不整字节写字段**：写走固件 case 体，固件自己用 `bfi` 读-改-写。真固件字节实测：`mirror+0x3904` 从 `F4000C0D` → 置 bit27 = `FC000C0D` → 置 bit25 = `FE000C0D` → 清 bit25 = `FC000C0D`，**其余位一位不动** |
| 回退开关 | `REAL=0` ⇒ 与 navv9 **逐字节等价**（帧 0x800000 B、每步哈希、日志字段、站点全部相同；只有 `gxld=`/`seal=`/`cfg=` 三个"镜像自身"字段不同） |
| 断言 | **466**（`check_navv10` 104 · `fields` 129 · `real` 76 · `live` 70 · `equiv` 42 · `guard` 45） |
| 真机跑过吗 | **没有**。19/22 行用**真固件字节**离线证通；3 行离线证不了（§6.2）；level-1 的屏幕交接**未证实** |

---

## 1. 这一版到底做了什么

navv9 的菜单是 9 页 / 47 行 / 147 值，其中第 2–9 页每行都带 `*`（仅预览，不改相机）。
navv10 在这 9 页**一字不改**的基础上**追加第 10 页 `Camera`**：就是**相机自己的第 0 页**
（行表 `0x05EB08E0`，32 行 + `0xFFFF`），行序与相机一致：

```
  #  id     行                       类别   我们做什么
  0  0x000C Aspect Ratio            REAL   读 mirror+0x48C（u16）· SET 写 level-2 + 回读
  1  0x0002 Picture Size            GATE   sub==0：读原始值（打包编码，对不上表）→「?」· SET→level-1
  2  0x0003 Quality                 REAL   读 mirror+0x484（u8）
  3  0x005B Item 0x005B             REAL   读 mirror+0x39AD（u8，无 GX80 名字 → 显示 0x00/0x01）
  4  0x0032 Photo Style             NONE   无字段 →「?」+ `*`· SET→level-1
  5  0x001F Filter Settings         NONE   有 3 值表但 case 体是 level-2 no-op →「?」+ `*`· SET→level-1
  6  0x0016 Color Space             REAL   读 mirror+0x3924（sRGB/AdobeRGB）
  7  0x000A Metering Mode           REAL   读 mirror+0x38F6
  8  0x0055 Highlight Shadow        NONE   action 行 →「?」+ `*`· SET→level-1
  9  0x0019 i.Dynamic               REAL   读 mirror+0x393E
 10  0x0029 i.Resolution            REAL   读 mirror+0x3928（值域与 GX80 差一档 → 显示 0x0006…）
 11  0x0046 Flash                   NONE   action 行 →「?」+ `*`· SET→level-1
 12  0x0018 Red-Eye Removal         REAL   读/写 mirror+0x3904 **bit 25**
 13  0x001A ISO Limit Set           REAL   读 mirror+0x3A87 —— 真机值 0x08 不在值表里 ⇒ **只读「?」**
 14  0x0090 Item 0x0090             REAL   读 mirror+0x3A86（32 值，显示 0x0000…）
 15  0x0017 Long Shtr NR            REAL   读/写 mirror+0x3904 **bit 27**
 16  0x0036 Shading Comp.           REAL   读/写 mirror+0x390C **bit 19**
 17  0x007E Diffraction Comp.       REAL   读/写 mirror+0x3910 **bit 11**
 18  0x0007 Stabilizer              REAL   读 mirror+0x38F2（值表里 OFF 的 state 不是 4）
 19  0x000E Ex. Tele Conv.          REAL   读 mirror+0x38D9
 20  0x0006 Digital Zoom            REAL   读 mirror+0x38F1
 21  0x0009 Burst Rate              REAL   读 mirror+0x388C
 22  0x007C 4K PHOTO                GATE   sub==0 + bit 9；读 bit →「?」· SET→level-1
 23  0x0012 Self Timer              REAL   读 mirror+0x38FE
 24  0x0047 Time Lapse Shot         NONE   no-op →「?」+ `*`· SET→level-1
 25  0x0053 Stop Motion Animation   NONE   no-op →「?」+ `*`· SET→level-1
 26  0x008D Item 0x008D             REAL   读/写 mirror+0x3908 **bit 26**
 27  0x0085 Item 0x0085             REAL   读 mirror+0x3A72
 28  0x004D Shutter Delay           REAL   读 mirror+0x39EA
 29  0x0084 Bracket                 NONE   no-op →「?」+ `*`· SET→level-1
 30  0x003C HDR                     REAL   读 mirror+0x39D1
 31  0x0013 Multi Exp.              NONE   no-op →「?」+ `*`· SET→level-1
```

三种类别（`P0_CAT()` 在 `page0_fields.h` 里由数据推导，**不是第二张表**）：

| 类别 | 行数 | 显示 | SET |
|---|---:|---|---|
| **REAL** | 22 | 相机真实值（反查值表得到索引；反查不到 →「?」） | 进改值态；确认 = level-2 commit + 回读校验 |
| **GATE** | 2 | 读原始值但**没有值表可对** →「?」 | level-1（固件的打开处理器） |
| **NONE** | 8 | 「?」+ 行尾 `*` | level-1 |

> 24 = 22 REAL + 2 GATE 是"有字段"的 24 行；`真读` 24 行、`真写` 22 行、`level-1` 10 行（9 个 sub==0 + 0x1F）。

### 1.1 为什么"追加第 10 页"而不是"改写第 1 页"

navv9 的第 1 页是 Interface，它那 4 行是 `nav_store_v4.c` 真正持久化到 `a:\\NOVAUI.CFG` 的设置
（语言 / 菜单样式 / S9 辅助线 / 强调色）。把相机页塞进第 1 页会移动**每一个**页索引——日志里的
`page=`、CFG 的 `PAGE=/SEL=/VALn`、以及 5 个 navv8 测试套件都依赖这些索引——还会让操作员丢掉
强调色那一行。追加则让每个旧索引保持原义，回退也简单：`REAL=0` 时这一页**根本不存在**（9 页）。

---

## 2. 读通道：字段地址**全部**由脚本从 `items.json` 生成

`gen_fields.py` → `page0_fields.h`（10,026 B，32 条）。生成器不是"顺手写个表"，它是 M7 的
第一道安全阀：

| 从哪来 | 字段 |
|---|---|
| `out/page0-map/items.json` | `id / write_kind / bit / width_bytes / write_abs / gate.sub_zero / evidence / sub_values / name` |
| `repo/developer/src/natmenu_table.inc` | **值名**，且仅在 GX80 的"原始值序列"与 GX9 的 `sub_values` **逐元素相同**、并且每个名字都非空时才采用；否则 `nm = 0`，运行时显示原始码 `0x04xx` |
| 生成器**拒绝**（exit 1） | C 级证据、未知 `write_kind`、缺 `write_abs`/`width`、位域缺 bit、地址不在镜像窗口、宽度不整除对齐、bit 越界、id 重复 |

- 一致性三重锁：①`page0_fields.h` 里写着 `P0_JSON_SHA256`（= items.json 的 sha256）；
  ②构建第一步跑 `gen_fields.py --check`，不逐字节相同就**不编译**；
  ③`test_navv10_fields.py` 用**独立解析器**分别读 items.json / natmenu_table.inc / 头文件，逐字段比对（129 条）。
- 静态锁：`check_navv10.py` 扫描整个镜像的 4 字节字，**任何落在镜像窗口 `0x06137C90..0x0613C000`
  的地址都必须是 `P0F[]` 里出现过的地址或 `G_BLOCK`**——"没写没读的字段"在二进制里不可能存在。

运行时（`p0_refresh()`，在 `page_build()` 里、**画之前**调用）：

```
u16/u8/bit = p_peek16/u8/32(mirror+off)   // 位域取 (word >> bit) & 1
idx = 在该行自己的 sub_values 里线性查找     // 找不到 = -1
```

`-1` 的后果是**三件事同时发生**：行显示 `?`、`ui_value_count()` 返回 0、SET 只说一句
「只读行」——**绝不猜**。真机 dump 里 `0x1A ISO Limit Set` 就是这种情况（回读 `0x08`，
值表 `{0x2B,0x0B,0x0E,0x11,0x14,0x17,0x1C,0x20}` 里没有 8）。

---

## 3. 写通道：只有一条路，而且是固件自己的路

```
G_BLOCK{+0 page=0, +2 item=id, +4 value=sub[idx], +0xa level=2, +0xc table=0x05EB08E0}
p_call(0x04270043, 0,0,0,0)          // 0x04270042 | Thumb
回读同一个字段 → 与请求值（位域按位）比较 → 相等才算成功
最后把 G_BLOCK 的 0x2C 字节**原样写回**（先存后调，调用期间固件可随意改）
```

**我们不直接写任何字段**。理由都是实测出来的，不是偏好：

1. 多数 case 体**双写**（`mirror+off` 与 `eep+off'`），只有固件知道第二个偏移
   （`items.json items[].writes[]` 每行 2–5 条 store，绝大多数落在我们从未计算的偏移上）；
2. 6 个位域项**共享 32 位字**（`0x18`/`0x17` 在 `mirror+0x3904`，`0x7E`/`0x7C` 在 `mirror+0x3910`），
   固件的 `bfi` 是唯一不会误伤邻位的读-改-写实现；
3. 任务允许的"回退路径"（`items.json` 指明 case 体不经过 L2 时直接写字段）**在页 0 不存在**
   ——24 个字段的写指令全部在某个 case 体内，而 case 体只能由 `0x0426E066` 的跳表进入。
   所以本版**没有**任何"直接写镜像字段"的代码（`check_navv10.py` 第 4 组：全镜像只有 1 处
   `p_call`，在 `p0_call` 里；镜像窗口里的地址只有 `P0F[]` + `G_BLOCK`）。

### 3.1 失败 = 说实话

| 情形 | 行为 | 日志 |
|---|---|---|
| 回读 == 请求 | 保持新值 | `p0wr id=000C v=0400 back=0400 ok=1` |
| 回读 != 请求 | **显示回读的真实值**（能对表就显示那一项，不能就「?」并变只读），提示条「未生效」 | `p0wr id=001A v=002B back=0008 ok=0 why=back` |
| 该行 sub 表为空（GATE） | 不发 level-2 调用（发了也是静默丢弃） | `why=gate`（只在真去调 level-2 时出现；正常走 level-1） |
| 请求索引不在值表里 | 不发调用 | `why=range` |
| 固件静默拒绝（闸门/前闸门 `0x04155EB4`） | 同"回读 != 请求" | `ok=0 why=back` |

**"不假装成功"的实现**：`p0_commit()` 失败时执行 `p0_idx[row] = p0_lookup(row, back)`——
把显示值设成**回读值**，而不是我们请求的值。`test_navv10_live.py` 的 FAIL 段用
`accept=False` 的模拟器验证：屏幕上停的是 `0x0100`（相机真实值），日志 `ok=0 why=back`。

### 3.2 闸门查的是**值**的 `state`，不是行的

`0x0413F810`（闸门）对 level-2 的逻辑是：`item → sub 指针`，再在 sub 表里找 `value` 且
`state==4`。真机 dump 里 `i.Resolution` 的 `0x0003` 是 `state=1`，所以
"写 0x0029 = 0x0003" 会被**静默拒绝**，而 `0x0006` 可以。这条不在 `items.json` 里
（它记录的是行的字段，不是运行期值状态），是本轮用真固件字节发现的，记在 §6.4。

---

## 4. `REAL=0/1`：回退开关（默认 1）

| 位置 | `REAL=0` 时 |
|---|---|
| `v10_page_count()` | 9（第 10 页不存在） |
| 9 个 `nav_page_*` 访问器 | 全部直接转给 navv9 的 `nav_page_*()`（`nav_pages_v8.c` 与 navv9 的**逐字节相同**） |
| `p0_refresh()` / `p0_commit()` / `p0_open()` | 第一行就 `return`，**一次 load、一次 store 都没有** |
| 日志 | **不增加任何字段**（`real=` 那一行整段不打印） |
| 卡 | 不创建 `a:\\NAVW10.LOG` |

`test_navv10_equiv.py`（42 条）在**同一份 CFG** 下把 navv10 与 navv9 并排跑：

- **E1** 冻结帧 `0x800000 B` 逐字节相同；**E2** 显示阴影块 `0x400 B` 相同；
- **E3** navv9 写的每个日志字段值都相同，**没有新增字段、没有缺字段**——只有
  `gxld=`（各自镜像大小字）、`seal=`（各自封尾判决）、`cfg=`（navv10 多认一个键 `REAL=`，
  所以 `cfg` 正好 +1）不同；`page=/pages=/rows=/tw=/ui=` 全部相同；
- **E4** 两个被补丁的固件字（swap 漏斗、MUTEKEY=2 站点）相同；
- **E5** 16 次交换的**每一步**帧哈希相同，终值 `sel/edits/keys/redraws/navbands/modebands/
  hintbands/toasts/mode/val/pagesw/scrolls/page/fullpage/fullval` 全部相同；
- **E6** 日志里没有 `real=`、没有 `p0rd/p0wr/p0l1`、没有 `ui=Camera`，卡上不出现 `NAVW10.LOG`，
  两次飞行写的文件**集合相同**；
- **E7** `REAL=0` 下按 SET/↓：**0 次 dispatcher 调用、0 次 level-1/2、镜像窗口里 0 次 CPU store**。

---

## 5. 不能真读写的行：明确降级

### 5.1 9 个 `sub==0` 的行 → 方案 A（level-1），已做

`0x02 / 0x32 / 0x46 / 0x47 / 0x53 / 0x55 / 0x7C / 0x84 / 0x13`（+ `0x1F`，no-op 但 sub≠0）。
它们按 SET 时：

```
p0_open(row):  poke G_BLOCK{page 0, item, value 0, level=1, table=0x05EB08E0}
               p_call(0x04270043)            ← 进固件的 level-1 打开处理器 0x0426F412
               （P0L1=1 默认）nav_key 返回 1 → 走 novahold 的释放路径：恢复漏斗 + 写日志
```

- `P0L1=0`：**只提示**，不调用、不释放（最保守）。
- `P0L1=1`（默认）：调用 + **把屏幕交还相机**——因为要让用户看到的是**相机的**界面，
  我们的冻结帧会盖住它。
- `P0L1=2`：调用但**继续冻结**（调试用）。

日志：`p0l1 id=0002 lv=1 rel=1 unver=1`（`unver=1` 明说"这条效果没法回读验证"）。

### 5.2 6 个 no-op + 2 个 action 行 → `*` 预览 + help

它们在相机里**本来就没有可写字段**（case 体是 `0x426E814` 的成功收尾，或只 `bl` 两下打开界面）。
navv10 把它们画成「?」+ 行尾 `*`（= 这一行的值不来自字段），help 写
`No value here: SET opens the camera's menu`，SET 也走 §5.1 的 level-1。
**不标"仅预览不改相机"**——它们确实会打开相机界面，那句 navv8 的文案在这里会变成新的假话。

### 5.3 方案 B（注入合成 sub 表）——**没做**，留 TODO

把行 `+4`（sub 指针）改成我们自己造的 RAM 表 `{u16 value; u8 state=4; u8 type=1; u32 0}` + `0xFFFF`，
level-2 闸门就会放行，`0x02`/`0x7C` 的 case 体也就能执行。**本版不做**，理由：

1. 要改**相机自己的 ROM 模板行表**（或它的运行期副本），影响面比"写一个字段"大一个数量级；
2. 合成表里 `state=4` 是我们伪造的——闸门本来是相机用来表达"这一项现在不可用"的，
   伪造它等于绕过相机的安全检查；
3. `0x02 Picture Size` 的值是**打包编码**（`[11:8]`=aspect 码），造表需要先把打包语义完全解开，
   而这一点在 `items.json` 里只到 B 级。

要做的话，最小可验证实验是：只对 `0x7C`（bit9 的 ON/OFF，语义最简单）注入一张 2 值表，
真机上先只读回读确认闸门放行，再决定是否写。

---

## 6. 证据（全部离线，脚本可复跑）

### 6.1 真固件字节下的写闭环：**19/22 行**

`test_navv10_real.py` 把 `out/gx9_dec/03_program.bin`（0x03E80000 装载）与真机 RAM dump
`out/ramdump/GX9RAM.BIN`（镜像 + G_BLOCK + 页 0 行表 + 全部值表）映射进裸 unicorn，
**直接调真的 `0x04270042`**，不用我们的载荷一个字节：

```
row  0 0x000C: 0100 -> 0200 through the real commit        （再写 0100 还原）
row  2 0x0003: 0000 -> 0001 …
…
19 rows are proven end-to-end against the real firmware bytes
```

### 6.2 证不了的 3 行（**未证实**，必须在真机上看）

| 行 | 现象（离线） | 原因 |
|---|---|---|
| `0x1A` ISO Limit Set | 写 `0x2B` 后回读仍 `0x08` | setter 链 `0x0401FB92 → b.w 0x040268F6` 走到模型没映射的外设区 |
| `0x36` Shading Comp. | 置 bit19 后回读 `0` | 链 `0x04022A22 → 0x04026B8A` 读外设状态后回退 |
| `0x07` Stabilizer | 写 `0x01` 后再被写回 `0x04` | 同上；且它的值表里 `0x0000`(OFF) 的 `state=1` |

三行的**共同点**：仿真里"写进去了又被改回来"（不是写不进去），说明固件在真实相机上还有后续
判断。`p0wr ... ok=0 why=back` 就是为这种情况准备的：屏幕上不会出现假值。

### 6.3 回读侧与真机 dump 的闭环

`test_navv10_real.py` A 组：把 24 个字段按 `page0_fields.h` 的地址读 `GX9RAM.BIN`，
逐行与 `items.json` 自己记录的 `live_values.GX9RAM` 比对——**24/24 相同**。
`test_navv10_live.py` 再验运行期：`Aspect Ratio` 读到 `0x0100`、`Quality` `0x0000`、
`i.Dynamic` `0x0005`、`i.Resolution` `0x0000`、`Red-Eye` bit25=0。

### 6.4 本轮新发现（写进 `items.json` 之外，但影响行为）

1. **闸门查的是"值"的 `state`**：`0x0029 + 0x0003`（state=1）被静默拒绝，`0x0029 + 0x0006`
   （state=4）成功。真机 dump 里 `i.Resolution` 的第一个值就是 state=1，`Stabilizer` 的
   `0x0000` 也是 state=1。
2. **`0x02` 的 `sub==0`** 已在 `page0-map` 记录；本轮补充：`0x7C` 的 bit9 在 dump 里是 0，
   而它的值表为空 ⇒ 无法映射 ⇒ 只能「?」。
3. **`table=0x05EB0800`（菜单块首）会被静默拒绝**（复现 navset 的结论），
   `table=0x05EB08E0` 才对——`test_navv10_real.py` D 组保留这条反例。

---

## 7. 测试（466 条，0 failed）

| 套件 | 断言 | 覆盖 |
|---|---:|---|
| `check_navv10.py` | **104** | 产物契约（GXLD/入口/封尾/尺寸/末符号）；**溯源**（26 个 navv9 文件逐字节相同、`ui.c`+`navanav.c` 各自带 11/12 处声明 hunk）；生成表三重锁；**写面**（全镜像仅 1 处 `p_call` 且在 `p0_call`、`p0_call` 里 G_BLOCK/行表/分派器常量与 5 个 poke 偏移、镜像窗口地址 ⊆ P0F+G_BLOCK）；回退开关（默认值/解析/范围/三个入口的早退/页数公式）；无 `__aeabi_*`/libc |
| `test_navv10_fields.py` | **129** | 头文件 ↔ `items.json` ↔ `natmenu_table.inc` 三方差分（形状/逐行字段/地址窗口与对齐/共享字位号/标签不臆造/值名仅在序列一致时采用/`P0_JSON_SHA256`/生成器可重放） |
| `test_navv10_real.py` | **76** | 真固件字节：19 行写→回读→还原；3 行"写不进去"的诚实断言；闸门拒绝（2 个 sub==0 / state≠4 / 错表 / 错值 / 越界 item / level 0 / level 1）；**位域 RMW**（`0x3904` bit25/27、`0x3910` bit11 vs bit9）；两次运行逐字节相同 |
| `test_navv10_live.py` | **70** | 真 dump + 模拟分派器跑**载荷**：页 9 存在（10 页、32 行、"Camera"）；24 读 / 21 对上 / 3 个「?」只读；SET-↓-SET 只发**一条** level-2 recipe 且字段真的动、日志 `ok=1`、G_BLOCK 逐字节复原、镜像窗口里除了 G_BLOCK 一个 store 都没有、`NAVW10.LOG` 同步落盘；位域只动一位；拒绝时字段不动 + `ok=0 why=back` + 显示回读值；5 个 level-1 行 + `P0L1=0/2`；PREV 到相机页并滚动；日志格式 |
| `test_navv10_equiv.py` | **42** | `REAL=0` vs navv9：帧/阴影/日志字段集与值/站点/16 步哈希/终值/无相机页痕迹/0 次调用 0 次 store |
| `test_navv10_guard.py` | **45** | 16 个 BIN + 2 个语言目录钉哈希；navv10 自己的产物（封尾 = 裸包+40、头不变、语言包 = navv9 的）；受保护源码清单 path/size/mtime |
| **合计** | **466** | 0 failed |

---

## 8. 明确"未证实"的部分（真机没有跑过）

1. **写会不会让相机重新取景/闪一下**：不确定。我们只写 RAM 的设置镜像 + 调固件 handler；
   固件在成功收尾会 `bl 0x413E53A / 0x41AFE5E`（菜单刷新），语义未定名。
2. **§6.2 的 3 行**（`0x1A`/`0x36`/`0x07`）真机上能不能写进去：**未知**。失败路径已经做好。
3. **level-1 的屏幕交接**：`P0L1=1` 会调固件打开处理器并立刻释放冻结帧。相机原生界面是否
   立刻可见、释放时序是否安全，**未验证**。若不回来 → Fn2 / 关机。
4. **`0x04155EB4` 前闸门**（"UI 忙/菜单未就绪"？）：C 级语义，未定名；失败表现为静默无操作，
   由回读捕获。
5. **值表的运行期状态**（§6.4）：真机上某些值可能被相机置为"不可用"，那时 SET 会走到
   `ok=0 why=back`；**这是设计**，不是 bug。
6. **4 个 GX9 新增 id**（`0x5B/0x90/0x8D/0x85`）的名字仍是 `Item 0x00NN`——`page0-map` 里没有名字，
   本版不猜（显示原始值码）。

---

## 9. 与 navv9 的逐文件差异

| 文件 | navv10 里是什么 | 证据 |
|---|---|---|
| `nav_pages_v8.c/h`、`i18n_pack_v8.c`、`plat_gx9.c/h`、`nav_store_v4.c/h`、`osd_off.c/h`、`mute_key.c/h`、`mute_key2.c/h`、`smp_sync.c/h`、`sites.h`、`ui.h`、`ui_i18n.c`、`stub*.S`、`blob*.S`、`smp_sync.S`、`mute_key2.S`、`navanav.ld`、`osd_stub.ld` | **navv9 逐字节** | `check_navv10.py` 第 2 组（26 个 sha256） |
| `ui.c` | navv9 的 + 4 处（页分发 `v10_page_*`、相机页槽位 `p0_slot`、`"?"` 显示、`ui_value_count` 的只读规则、`UI_MAX_*` 容量） | 同上（11 个标记）+ `test_navv10_live/equiv` 行为 |
| `navanav.c` | navv9 的 + 6 处（`REAL=`/`P0L1=`、`p0_set_real`、confirm 走 `p0_commit`、SET 走 `p0_open`、`p0_note_row`、`real=` 日志段、`MAX_PAGE/MAX_SEL`） | 同上（12 个标记） |
| `page0_fields.h` | **生成**（`gen_fields.py`） | 生成器 `--check` + `fields` 套件 |
| `page0_live.c/h` | **新**：读、反查、level-2 commit + 回读、level-1 打开、事件环、`NAVW10.LOG` | `live`/`real` 套件 |
| `page0_page.c/h` | **新**：相机页作为第 10 页 + 帮助文案 | `live` 套件（32 行/"Camera"/滚动） |
| `gen_fields.py`、`navv10_harness.py`、`navv10_shot.py`、`check_navv10.py`、`test_navv10_*.py`、`mk_cards_navv10.py`、`build_navv10.sh`、`README.md` | **新** | — |

`port/gx9/check_card_cfg.py` 有一处**追加**（2 行）：`"REAL": (0,1)`、`"P0L1": (0,2)`。
这个文件是**所有**载荷卡包的共享校验器，它必须认识 navv10 新增的两个键，否则合法卡会被判 FAIL。
不改任何既有键的范围。

---

## 10. 日志：三个字段组

主日志 `a:\NOVAHOLD.LOG`（navv9 的全部字段不变）新增，**只在 `REAL=1` 时出现**：

```
real=1 p0rd=24 p0map=21 p0unk=3 p0none=8 p0wr=1 p0wrok=1 p0l1=0
p0rd id=0002 v=012C idx=-1
p0rd id=001A v=0008 idx=-1
p0rd id=007C v=0000 idx=-1
p0rd n=24 map=21 unk=3 none=8
p0wr id=000C v=0200 back=0200 ok=1
p0l1 id=0002 lv=1 rel=1 unver=1
```

| 字段 | 含义 |
|---|---|
| `p0rd` | 进相机页时读了多少行；`v=` 原始值；`idx=` 显示索引（`-1` = 「?」只读） |
| `p0wr` | `v=` 写下去的值、`back=` 回读值、`ok=1/0`、`why=gate|back|range` |
| `p0l1` | 走了 level-1；`rel=1` = 已解除冻结把屏幕交还；`unver=1` = 效果无法回读验证 |
| `p0map/p0unk/p0none` | 21 行对上值表 / 3 行对不上 / 8 行无字段 |

另有一份 **`a:\NAVW10.LOG`**：**每次真写（或 level-1）之后**立刻把事件环落盘（≤ 800 B），
这样即使载荷在 hold 中间被断电/崩溃，卡上也留着"写了什么、回读是什么"。

---

## 11. 复跑

```bash
cd <workspace>
python port/gx9/navv10/gen_fields.py --dump          # 32 行模型（不写文件）
python port/gx9/navv10/gen_fields.py --check         # 头文件是否 == items.json 的产物
sh port/gx9/navv10/build_navv10.sh                   # 全量构建 + 466 条断言 + 封尾 + 落地
python port/gx9/navv10/mk_cards_navv10.py --force    # 两张桌面卡 + check_card_cfg
python port/gx9/navv10/test_navv10_real.py           # 只跑真固件写闭环（约 20 s）
python port/gx9/navv10/test_navv10_guard.py          # 只跑哈希守护
```

## 12. 风险与回滚

- **只写 RAM**（相机设置镜像 + G_BLOCK），不写任何非易失固件；**断电全部复原**。
- 每次真写都先读后写，只碰 `items.json` 里 A/B 级证据的字段；C 级/unknown **不写**（生成器直接拒绝）。
- 真写失败不改显示值、不重试。
- 回滚：用「对照」卡（`REAL=0`）——行为与 navv9 逐字节等价；或直接拔卡。
- 已知未证实项见 §8。**第一次上机建议**：只走 §"最小验证动线"的 5 步，先看日志里
  `p0rd n=24 map=21 unk=3 none=8` 与 `p0wr ... ok=1`，再决定要不要逐行试写。
