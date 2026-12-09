# navv6 — NOVA-GX9 载荷（P0 修复后的 navv5 + 3 个新菜单页 + 只读的「语言」行 + 载荷自校验）

本目录是**纯新增**产物：**P0 修复后的** `port/gx9/navv5/`（2026-12-09 navsafe）的完整副本作为起点，只改本目录内的文件（外加把 navv6 自己的
中文词条放进本目录的 `lang_zh_v6.txt`，见 §3.3）。`navv2/`、`navv3/`、`navv4/`、`navv5/`、`novahold/`、
`novanav/`、`hookdraw/`、`repo/` 全部是只读输入；`build_navv6.sh` 在构建前后各校验一次受保护目录清单
（`out/protected-before.txt`，533 个 navv2/navv3/navv4/novahold/novanav/hookdraw/repo 文件 + navv5 的
全部源码，路径/大小/mtime）、**9 个 BIN 的 sha256**（7 个已发布 + navv4 + navv5），任一变化即拒绝出包。
清单**剪掉任何 `out*` 目录与 `__pycache__`**（navv4 踩过的坑：`out/` 与 `out_zh/` 会让构建在整套
`verify_all.sh` 里产生顺序依赖）。

- 产物：`out/GX9LDR_NAVV6.BIN`（GXLD + **40 B GX9S 自校验尾**，211,008 B；裸包 210,968 B；入口符号
  `0x00A13008`，刷入的 stub 调 `base+9` 即 Thumb）
- 语言包：`out/NOVALANG_NAVV6.BIN`（68,168 B，navv6 的 zh 块 68,116 B）
- 构建：`sh port/gx9/navv6/build_navv6.sh`（约 5 分钟，全部离线）
- 证据：`port/gx9/navv6/out/build-info.txt`、`navanav.disasm.txt`、`navanav.readelf.txt`、
  `out/mutekey/verify_site.{json,out}`

## 1. 与 navv5 的差异（三条：页面、语言行、载荷自校验）

| # | 差异 | 代码 | 测试 |
|---|---|---|---|
| H | 菜单从 **6 页 / 28 行 / 121 值** 扩到 **9 页 / 47 行 / 147 值**：新增 Looks、Operation、Audio 三页，并在 Image Quality / Exposure / Focus 各加行 | `nav_pages_v6.c/.h`（从 navv5 的 `nav_pages_v4.c/.h` 改名并扩写；每个新行都有 `文件:行号`） | `test_navv6_pages.py` P2/P3/P6（新页可达、行号不越界、值列表长度）+ `check_navv6.py` group 6/19（模型 9/47/147 由源码重算） |
| I | 第 1 页第 1 行「语言」改为**只读展示**：值列表只剩语言包真正带的那一项（中文），SET 不再进入 EDIT，帮助文本写明"只带简体中文，其他语言需另配 NOVALANG.BIN" | `nav_pages_v6.c`、`ui.c`、`navanav.c`（`nav_enter_edit()` 对 <2 值的行直接返回） | `test_navv6_pages.py` P7（语言行新语义）+ `test_navv6_edit.py` E1/E5（SET 无效）+ `test_navv6_store.py` S7（不写盘）+ `check_navv6.py` group 19 |
| J | **载荷自校验（navv6 新增）**：`entry()` 做的第一件事，是校验 `kit/payload_seal.py` 追加的 40 B GX9S 尾（fmt / abi / fw_ver / payload_len / crc32 / flags），失败直接回原厂路径。发布产物 `out/GX9LDR_NAVV6.BIN` 是**封尾版**（裸包 210,968 B + 40 B = 211,008 B），GXLD 头不动 | `navanav.c`（entry 开头）、`build_navv6.sh`（编译 `../common/payload_verify.c` + 链接 + seal/verify） | `test_navv6_seal.py` S0–S9 / R1–R8 + `check_navv6.py` group 21 |

### 1.1 自校验策略（写死，不让读者猜）

| `payload_verify()` 返回值 | 含义 | 行为 |
|---|---|---|
| `0` | 封尾完好：CRC / ABI / 固件版本 / 长度 / flags 全对 | 正常运行；日志 `seal=0` |
| `1`（无尾）**且** `bytes_read == GXLD size word` | 真正的老格式：文件正好在 size 字处结束 | 正常运行（老格式兼容）；日志 `seal=1` |
| 其他（`-1..-10`，或 `1` 但还有多余字节） | CRC / 截断 / magic / fmt / ABI / 固件 / flags 不符，或尾被打坏后留下垃圾 | `return 0` → stub `.Ldone` → 原厂 `0x0407C8EE`；不写卡、不写日志、不改一个字节 RAM |

无签名：尾 magic 被打坏时无法与"老格式"区分（无签名方案的诚实边界，
`reports/payload-integrity-2026-12-09.md` §9），所以"老格式"只接受**正好在 size 字结束**的文件；
带 40 B 垃圾的封尾文件一律拒绝。


其余一切（OSDOFF、MUTEKEY、键位、hook、卡片契约、日志文件名、存储语义、帧缓冲策略）与 navv5
**逐字节相同**：`check_navv6.py` 第 15 组逐个文件比对 navv6 与 navv5 的 sha256，并把
`navv6/navanav.c` 从 `navv5/navanav.c + v6-edits.patch` 重建后逐字节比对（严格上下文，无 fuzz）。

## 2. 扩页明细（每个新项都有出处）

页/行/值总表：

| # | 页面 | 标题出处 | 行 | 值 |
|---|---|---|---|---|
| 0 | Interface | `pages.c:274` | 4 | 9 |
| 1 | Image Quality | `natmenu_table.inc:738` | 6 | 22 |
| 2 | Exposure | `pages.c:271` | 5 | 17 |
| 3 | Focus | `pages.c:272` | 6 | 17 |
| 4 | Video | `pages.c:270` | 8 | 27 |
| 5 | Overlays | `pages.c:273` | 3 | 18 |
| 6 | **Looks** | `pages.c:269` | **7** | **17** |
| 7 | **Operation** | `natmenu_table.inc:749` | **5** | **10** |
| 8 | **Audio** | `natmenu_table.inc:745` | **3** | **10** |
| | **合计** | | **47** | **147** |

### 2.1 新增的三页

#### 页 6 `Looks` — NOVA 自己的 Looks 标签（`pages.c:269` `pg_looks`）

行、帮助文字都来自 `pages.c:152-173` 的 `it_looks[]`；值是 `pages.c` 自己的数组，逐字节复制。

| # | 行标签 | 行出处 | 值列表 | 值出处 |
|---|---|---|---|---|
| 0 | `Cinelike D / V in Photo Style` | `pages.c:154` | OFF · ON | `pages.c:221` `ONOFF2` |
| 1 | `L.Monochrome D in Photo Style` | `pages.c:155` | OFF · ON | `pages.c:221` |
| 2 | `Grain (photos)` | `pages.c:167` | Film default · Off · Low · Standard · High | `pages.c:149` `GRAINS` |
| 3 | `Grain type` | `pages.c:168` | Lumix · Rough | `pages.c:150` `GTYPE` |
| 4 | `Film WB` | `pages.c:161` | OFF · ON | `pages.c:221` |
| 5 | `Look colour` | `pages.c:171` | OFF · ON | `pages.c:221` |
| 6 | `Apply instantly` | `pages.c:172` | OFF · ON | `pages.c:221` |

#### 页 7 `Operation` — 相机 Custom > Operation 子标签（`natmenu_table.inc:749`，行 83..89）

| # | 行标签 | 行出处 | 值列表 | 值出处 |
|---|---|---|---|---|
| 0 | `Q.MENU Settings` | `natmenu_table.inc:661` | P · C | `:370-371`（item 115） |
| 1 | `Touch Scroll` | `natmenu_table.inc:663` | H · L | `:353-354`（item 105） |
| 2 | `Video Button` | `natmenu_table.inc:666` | ON · OFF | `:345-346`（item 100） |
| 3 | `Menu Guide` | `natmenu_table.inc:667` | ON · OFF | `:366-367`（item 113） |
| 4 | `Constant Preview` | `natmenu_table.inc:669` | ON · OFF | `:355-356`（item 106） |

未收的两行：`Touch Settings`（`:662`）、`Fn Button Set`（`:664`）是打开固件子屏、没有值列表，表达不了。

#### 页 8 `Audio` — 相机 Video > Audio 子标签（`natmenu_table.inc:745`，行 55..58）

| # | 行标签 | 行出处 | 值列表 | 值出处 |
|---|---|---|---|---|
| 0 | `Sound Rec Level Disp.` | `natmenu_table.inc:633` | ON · OFF | `:121-122`（item 23） |
| 1 | `Wind Noise Canceller` | `natmenu_table.inc:635` | HIGH · STANDARD · OFF | `:200-202`（item 48） |
| 2 | `Wind Cut` | `natmenu_table.inc:636` | AUTO · HIGH · STANDARD · LOW · OFF | `:108-112`（item 19） |

未收的 `Sound Rec Level Adj.`（`:634`）有 19 个值，超过本菜单"每行 2–6 值"的行预算。

### 2.2 加在已有页面上的四行

| 页 | 行标签 | 行出处 | 值列表 | 值出处 | 为什么放这页 |
|---|---|---|---|---|---|
| 1 Image Quality | `Vignetting Comp.` | `natmenu_table.inc:588` | ON · OFF | `:169-170`（item 31） | 它就是相机 Photo > Image Quality 子标签（`:738`）的第 10 行 |
| 2 Exposure | `Exposure comp. in M` | `pages.c:208` | OFF · ON | `pages.c:221` | NOVA 自己的 Exposure 标签（`pages.c:271`）的第一行 |
| 3 Focus | `AF/AE Lock Hold` | `natmenu_table.inc:649` | ON · OFF | `:305-306`（item 83） | 相机 Custom > Focus/Shutter 子标签（`:748`） |
| 3 Focus | `AF+MF` | `natmenu_table.inc:650` | ON · OFF | `:303-304`（item 82） | 同上 |

四行都**追加在页尾**，navv5 原有行的下标（0..3 / 0..4 / 0..3）保持不变，navv5 的 EDIT/存储测试语义不变。
相机行沿用 navv5 的规则：上游只有 `help_sid`、没有英文帮助正文，所以 `help = 0`；NOVA 自己的
`Exposure comp. in M` 带 `pages.c:208` 的英文帮助。

### 2.3 中文标签

新增页标题、全部 19 个新行标签、新值/帮助都有中文；见 §3.3 关于这些中文放在哪里的说明。
`test_navv6_pages.py` P5 与 `check_navv6.py` group 6 断言：**每个新页标题与行标签都有翻译，且每个
译文字符在它实际绘制的字号（F_LG / F_ROW / F_XS）里都有字形**——即不可能落到 `'?'` 兜底。

## 3. 语言行修复：方案 A（只读展示）

### 3.1 原来的问题（用户实测）

navv5 的「语言」行是 `pages.c:227` 的 20 项列表（`i18n.c:19-24` 的英文名）。但载荷加载语言包的方式是
`i18n_pack.c`：`a:\NOVAUI.CFG` 里的 `LANG=xx` 选块，没有就取**文件里的第一块**；随包的
`NOVALANG.BIN` 只有一块（zh）。这一行只把 `LANG_IDX` 写进 `a:\NOVAUI.CFG`，没有任何代码在切换时
重新加载语言包——所以**选「French」屏幕不会变法语**，用户被误导。

### 3.2 现在的语义

- 值列表 = `{ "Chinese" }`（唯一实际可绘制的一项；`navv6` 的产品串，见下）；
- 帮助文本 = `Read-only. This build's pack carries Chinese (Simplified) only; another language needs its
  own NOVALANG.BIN block`（短句，能放进卡片的三行）；
- 选中它 SET **不进入 EDIT**：`navanav.c` 的 `nav_enter_edit()` 对 `ui_value_count(row) < 2` 直接返回，
  不画 EDIT 条、不产生 confirm、不写卡；
- `LANG_IDX` 仍然持久化，但恒为 0（行内唯一值）；旧卡上的 `LANG_IDX=3` 因超出该行列表而被忽略
  （`test_navv6_store.py` S3 断言），不会再出现"存了 3、界面还是中文"的错位；
- 测试断言"选择后的界面语言与语言包内容一致"：`test_navv6_pages.py` P7 断言行内值的中文译名
  `简体中文` 与包目录项 `@code zh` / `@name 简体中文` 一致，且带包时 SET 前后帧**逐像素相同**（没有
  假切换）；`check_navv6.py` group 19 从源码断言值列表只有一项、帮助文本与 EDIT 闸门存在。

`"Chinese"` 是**唯一**不是上游英文副本的串：上游 `i18n.c` 的 `LANGS[]` 根本没有中文（到希腊语为止），
而本移植的语言包在自己的 `zh.txt:13-14` 声明 `@code zh / @name 简体中文`。它在
`lang_extra.txt` 里进入本构建的英文目录，被译成 `简体中文`；值本身只用一个短词，因为预览卡片用
27 px 的 F_LG 在一个 216 px 宽的卡片里画它（`"Chinese (Simplified)"` 会溢出卡片）。

### 3.3 中文词条放在哪里（与任务书的一处有意偏差，理由具体）

任务书写的是"中文标签追加到 `port/gx9/cjk/lang/zh.txt`（追加即可，别改已有行）"。实际做的时候发现
这条与另一条硬约束冲突：

- `port/gx9/navv5/build_navv5.sh:179-185` 每次构建都会用共享的 `zh.txt` 重新生成
  `NOVALANG.BIN`，并要求 sha256 **等于** `dfa9ce19…`（49,584 B，navv5 当时"MUTEKEY 不加任何字符串"的
  证据）；
- 只要往共享 `zh.txt` 追加任何一条会被 mklang 采用的词条，navv5 的构建就会在最后一步 **FAIL**
  （`verify_all.sh` 的 navv5 一项会红），而 navv5 是**绝对不可修改**的受保护目录。

所以 navv6 保持共享 `zh.txt` **逐字节不变**（136 行，sha256
`48afc87e…`，等于 navv5 构建时消费的那一份；可用 `python port/gx9/cjk/mklang.py` 复算，
navv5 的包仍是 49,584 B / `dfa9ce19…`），把 navv6 自己的中文行放在
`port/gx9/navv6/lang_zh_v6.txt`（同样是"`English` 行 + `= 中文`"的追加格式，含 `@font` 分段），
由 `mklang_v6.py` 在生成语言包时与共享 `zh.txt` 合并。效果与"追加到 zh.txt"完全相同（同一个包、
同样的 FNV 查表），但不动 navv5 的输入。`check_navv6.py` group 6 用同一个 sha256 把这条钉死。

另外，`mklang.py` 只翻译"英文目录里有"的词条（不在 `en.txt` 的会被当 STALE 丢掉）。新菜单里
`AF+MF`、`Touch Scroll`、`Video Button`、`Menu Guide` 是相机菜单真串、但 NOVA 的 `en.txt` 从不需要
它们，所以 navv6 用 `lang_extra.txt` 给本构建补英文目录（同样不改共享 `en.txt`）——`mklang_v6.py`
的 `english()` 做合并。

## 4. 语言包与 128 KiB 上限

navv6 的 zh 块 **68,116 B**（49,532 B 基础 + 18,584 B 新词条/字形），超过共享
`port/gx9/nova_ui/i18n_pack.c` 的 64 KiB `LANG_MAX`。因此 navv6 自带
`i18n_pack_v6.c`：**只**把 `LANG_MAX` 抬到 128 KiB，其余逐字节等于共享文件
（`check_navv6.py` group 19 用"去掉新增注释头、把 LANG_MAX 换回 64 KiB 后与共享文件比较"来断言）。
共享文件保持 64 KiB，navv4/navv5 不受影响。`mklang_v6.py` 里也用同一个 128 KiB 上限。

RAM 上：`.bss` 只多 64 KiB，构建报告 `_end=0x00A8A5DC`，离 memplan slot end `0xB33000` 还有
690,724 B 余量，链接脚本的断言也照旧成立。

## 5. 保留的 navv5 能力（全部照旧）

| 能力 | 证据 |
|---|---|
| `OSDOFF=0/1` | `test_navv4_osdoff.py` O0–O4（38 条）跑在 **本 BIN** 上，0 failed |
| `MUTEKEY=0/1` | `test_navv6_mutekey.py` T1–T6（138 条）跑在 **本 BIN** 上，0 failed；T1 的 navv4 对照改成"只允许 Language 行/卡片不同"（见 §7） |
| 翻页 | `test_navv6_pages.py` P2/P3/P6：9 页逐页 = 自己的整页 oracle，末页 NEXT 回 0，18 次翻页后逐字节回到第一帧 |
| 改值 / EDIT | `test_navv6_edit.py` E2/E3/E5/E7：SET 锁行、UP/DOWN 环、SET 确认、BACK 取消、页面键在 EDIT 中被忽略 |
| 持久化 | `test_navv6_store.py` S1–S8：写盘/回读/无卡默认值/损坏文件/外来键保留；只读语言行 SET→SET 不写盘 |
| 退出 | MUTEKEY/OSDOFF 的 4 条退出路径、EDIT 取消后退出、BACK 释放，均在上述套件里逐条构造 |
| `MUTEKEY=0 && OSDOFF=0` ≈ navv4 | `check_navv6.py` group 6/10/18 复算；`test_navv6_edit.py` K4 断言与 novahold 的帧只差 Language 行/卡片，其余共享日志字段一致 |

## 6. 构建链与自洽性

`v6-edits.patch`（**8 个 hunk / 1 个文件**）是 navanav.c 的唯一"差异来源"，
`check_navv6.py` 用严格上下文（无 fuzz）把它应用到 `navv5/navanav.c` 后与 `navv6/navanav.c` 逐字节比较：

```
navv5/navanav.c --v6-edits.patch(8)--> navv6/navanav.c
其余 16 个交互层源文件               == navv5 的同名文件（sha256 逐个比对）
nav_pages_v6.c/h                     替换 navv5 的 nav_pages_v4.c/h（模型本身是交付物）
ui.c / ui.h                          页面 0 的值/上限/TW 列表/注释
i18n_pack_v6.c                       共享 loader + 注释头 + 128 KiB 上限
mklang_v6.py / lang_extra.txt / lang_zh_v6.txt   语言包构建
```

`tools_dump_natmenu.py` 是选行时用的只读分析脚本（把 `natmenu_table.inc` 的每个 S9 行、它对应的
`nm_items[]` 和值列表按行号打出来），不参与构建。

`build_navv6.sh` 步骤：

1. 9 个受保护 BIN 的 sha256 + 受保护源码清单（前后各一次）+ 父产物 `GX9LDR_NAVV5.BIN` sha256 校验
2. 汇编 swap stub（48 B）和 visibility trampoline（28 B，链接在 `0x03E9F0C8`）
3. 编译上游 `gfx.c/assets.c`（哈希不变）、平台层、`i18n_pack_v6.c`、`ui.c`、`navanav.c`、
   `nav_pages_v6.c`、`nav_store_v4.c`、`osd_off.c`、`mute_key.c`、两个 blob，以及
   `../common/payload_verify.c`（`-DPAYLOAD_VERIFY_NO_SELFTEST`，+670 B 左右）
4. 链接 `0x00A13000`，GXLD 尺寸校验，第二次独立链接要求逐字节相同；
   `kit/payload_seal.py seal … --fw-ver 0x0151 --abi 1 --flags 1` 封尾，`verify` 必须 PASS，
   再封一次要求逐字节相同（trailer 无时钟、无随机）
5. `mklang_v6.py` 生成 `NOVALANG.BIN`，sha256/长度与脚本里的钉值一致
6. `check_navv6.py`（19 组）+ `verify_mutekey_site.py`（19 条，站点证据从本次镜像重推）
7. `test_navv6_mutekey.py` / `test_navv6_store.py` / `test_navv6_pages.py` / `test_navv6_edit.py` /
   `test_navv6_seal.py` + navv4 的 OSDOFF **和 P0 hooksafe** 套件（全部跑在**本 BIN** 上；
   navv4 的两个套件经 `run_protected_test.py` 运行，不改它们一个字节）
8. 复制到 `out/GX9LDR_NAVV6.BIN` 与 `out/NOVALANG_NAVV6.BIN`，写 `out/build-info.txt`，再校验一次
   受保护清单与 9 个 BIN

## 7. 测试（全部离线：unicorn + 静态）— 合计 1555 条断言

| 套件 | 条数 | 内容 |
|---|---|---|
| `check_navv6.py` | **499** | navv5 的 18 组静态红线（ABI / 可加载性 / 渲染器 / 字体 / hook / stub / B.W / 地址政策 / Thumb / 红线 / 栈预算 / 卡片契约 / 键接口 / OSDOFF / MUTEKEY…）+ 第 6 组的新页串与"20 个死语言名必须消失" + 第 19 组的模型 9/47/147、只读行、包上限 |
| `verify_mutekey_site.py` | 19 | 从本次构建用的镜像重新推导站点每一字节（S1–S9） |
| `test_navv6_mutekey.py` | 138 | T1–T6：MUTEKEY=0/1、安装闸门、4 条退出路径、拒绝场景、KEYADDR、释放 |
| `test_navv6_store.py` | 41 | S1–S8（含只读行的 S7：SET→SET 不写盘） |
| `test_navv6_pages.py` | 423 | P1–P7：页模型、9 页、强调色、中文包、新页边界、只读语言行 |
| `test_navv6_edit.py` | 227 | K1–K4 + E0–E8：EDIT 语义、取消、页面键模式门、只读行、内容页只改内存 |
| `test_navv6_seal.py` | 85 | S0–S9（封尾/校验/翻字节/截断/去尾）+ R1–R8（封尾跑、翻字节拒、老格式跑、垃圾尾拒、ABI/固件/短读拒） |
| `../navv4/test_navv4_osdoff.py` | 43 | OSDOFF O0–O4（真 builder/applier） |
| `../navv4/test_navv4_hooksafe.py` | 57 | P0 H1–H7：不擦 trampoline、陈旧 B.W 放行、收养 OUR_PATCH、外来站点拒绝、回读失败上报、两轮回收、OSDOFF 收养 |
| `test_navv6_guard.py` | 23 | 7 个已发布 BIN + navv4/navv5 的 sha256；共享 zh.txt/en.txt；受保护源码清单（out* 已剪） |
| **合计** | **1555** | 0 failed |

**跑在 unicorn 上的套件为什么先 `import v6_harness`**：共享的 `port/gx9/novahold/test_novahold_unicorn.py`
造 `Machine` 时给 `entry()` 的 `r0=loader_status` 是**全 0**（那时还没有封尾），而 navv6 的入口要读
`bytes_read`。`v6_harness.py` 在每次 `entry()` 前把 `{open_rc, bytes_read, ret, tries}` 写成真正映射进去的
镜像长度——这正是刷进闪存的 stub 会写的内容（`loader_gx9.S:118`），所以测试验的就是相机上的那条路。
navv4 的两个只读套件由 `run_protected_test.py` 先导入它再 `runpy` 执行，navv4 目录一个字节都不动。
**新加套件跑 navv6 时也要先 `import v6_harness`**，否则 `bytes_read=0` 会被入口按 `PV_ERR_ARG` 正确拒绝。

**T1 的改动要说明**：navv5 的 T1 断言"MUTEKEY=0 与 navv4 逐字节相同"。navv6 有意改了第 1 页第 1 行，
所以逐字节相同已不可能。navv6 的 T1 保留全部可测部分：帧差异**只**允许落在 Language 行带与预览卡内；
日志字段除页面模型自己的 `gxld`、`tw`、`val`、`fullval`、`pages` 与覆盖这两个矩形的 band hash 外，必须
与 navv4 一致；站点仍 0 读 0 写；5 个 mute 字段仍是常量。T1b 改为与**本 BIN 的** MUTEKEY=0 相比，仍是
"只多一行 cfg= +1"。其余 T2–T6 不变。

## 8. 已知边界（novahold 回归没有跑）

novahold 的三个验收套件（124 条）里，S1/S5 的像素 oracle 是**旧的第 1 页**（含 20 项语言列表），
navv6 有意改了那一行，所以它们的逐像素/band-hash/tw 断言必然不成立（实测 9 条失败，全部集中在这一行
及覆盖它的 band）。navv6 没有把这条粉饰成"通过"，而是用 `test_navv6_edit.py` 的 K4 证明：
**除 Language 行与预览卡外，本 BIN 与 novahold 逐像素相同**，共享日志字段（除 `tw`）一致，band hash
只在覆盖这两个矩形的 h2..h7 上不同。其余 navahold 契约（KEYADDR=0 不读键、帧冻结、释放、损坏修复、
索引翻转）由 K1–K3 与 OSDOFF/MUTEKEY 套件覆盖。

## 9. 卡片用法 / 真机建议

```
a:\GX9LDR.BIN          = out/GX9LDR_NAVV6.BIN
a:\NOVALANG.BIN        = out/NOVALANG_NAVV6.BIN   (68,168 B)
a:\NOVAHOLD.CFG        = 与 navv5 同一张卡同一份文件（OSDOFF=1 / MUTEKEY=1 可选）
```

- 建议顺序：先 `OSDOFF=0 MUTEKEY=0` 跑一遍 navv5 已验证的动线（翻页 / 改值 / 退出），确认 9 页都能翻、
  新页行数正确；再单独开 `OSDOFF=1`，最后开 `MUTEKEY=1`。
- 语言行现在只显示"Chinese"（中文界面显示"简体中文"）。这是**真话**：随包的 `NOVALANG.BIN`
  （`out/NOVALANG_NAVV6.BIN`，`@code zh`）只带这一块。要换成别的语言，需要一份含对应语言块的
  `NOVALANG.BIN`，**并重建本行**——它不是运行时开关。已知边界（方案 A 的代价）：如果有人只换卡上的
  语言包、不重建载荷，这一行仍会显示构建时写入的值（测试保证的是"与随包语言包一致"，不是"与任意
  卡上语言包一致"）。
- 退回：把卡上的 `a:\GX9LDR.BIN` 换回 `out/GX9LDR_NAVV5.BIN`（同一 loader 契约，无需其它改动），
  `a:\NOVALANG.BIN` 换回 navv5 的包；或断电重启（载荷不写 flash，只在 RAM 里工作）。

## 10. 发布面未被改动的证据

- **7 个已发布 BIN**（NOVAHOLD / NOVAHOLD_ZH / NOVAHOLD_PIN_ZH / NOVANAV / NOVANAV_EDIT / NAVV2 / NAVV3）
  + **navv4 / navv5**：sha256 与构建前后一致（构建日志打印 9 个值），mtime 均早于本次工作开始；
  navv4/navv5 的 sha256 还分别等于 navv5/navv6 构建脚本里钉死的那两个值
  （`ee57f176…` / `5c6cc188…`）。
- navv2/navv3/navv4/novahold/novanav/hookdraw/repo 的 503 文件清单与 navv5 构建时的
  `protected-before.txt` **完全相同**（路径/大小/mtime 全等）。
- 共享 `port/gx9/cjk/lang/zh.txt`（136 行）与 `en.txt` 逐字节未动；navv5 的 `mklang.py` 复算仍是
  49,584 B / `dfa9ce19…`（即 navv5 的构建闸门仍然绿）。
- `_todo.json`、`CURRENT.md`、`verify_all.sh`、桌面卡包：未改。
