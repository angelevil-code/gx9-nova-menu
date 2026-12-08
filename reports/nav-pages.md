# NOVA-GX9 导航菜单：多页数据模块（`port/gx9/navlib/`）

- 任务：**nav-pages**（子代理），2026-12-08
- 范围：只写**页面数据模型**（标题 / 行标签 / 值列表 / 当前值 / 帮助文字）。不接任何固件调用，不改任何载荷。
- 上游依据：`repo/developer/src/pages.c`（NOVA 自己的菜单）、`i18n.c`（语言名）、`natmenu_table.inc`（GX80 v1.2 相机菜单的英文模型，`nm_s9_rows` / `nm_values`）。

**一句话结论：4 张页、17 行、76 个值，去重后 95 个英文串共 1194 字节（3 张新页占 604 字节）。**

---

## 1. 交付物

| 文件 | 字节 | 作用 |
|---|---|---|
| `port/gx9/navlib/nav_pages.h` | 3048 | 对外接口（8 个规定函数 + 4 个附加助手），`NAV_MAX_PAGES`、`nav_page_info` |
| `port/gx9/navlib/nav_pages.c` | 11091 | 4 页数据（纯 `static const` 表）+ 取值函数，**不含任何 libc / 固件依赖** |
| `port/gx9/navlib/test_nav_pages.c` | 11121 | 主机测试：契约 + 边界 + 字节统计 |
| `port/gx9/navlib/build_nav_pages.sh` | 2681 | 编两遍（默认 / `-DNAV_HELP_CAP=40`）并跑测试 |
| `reports/nav-pages.md` | 本文件 | 页×行×值对照表、来源行号、字节数、集成交接点 |

未改动（mtime 均早于本次会话开始的 2026-12-08 00:02）：`CURRENT.md`、`_todo.json`、`port/gx9/novanav/*`、`port/gx9/novahold/*`、`out/` 下 28 个 `*.BIN`。`repo/` 全程只读。

> 目录里另有两个不是我写的文件（`nav_store.c/.h`、`test_nav_store.c`，并行任务），我没有动它们；本模块与它们没有编译耦合。

---

## 2. 页面选择：做了什么、为什么

`nav_page_count() == 4`，**0 号是已经在 GX9 上跑通的 Interface**，1–3 是新增页：

| # | 页标题 | 标题来源 | 行数 | 值数 |
|---|---|---|---|---|
| 0 | `Interface` | `pages.c:274` `pg_disp` | 4 | 28 |
| 1 | `Image Quality` | `natmenu_table.inc:738`（相机 Photo > Image Quality 子标签） | 5 | 20 |
| 2 | `Exposure` | `pages.c:271` `pg_expo` | 4 | 15 |
| 3 | `Focus` | `pages.c:272` `pg_focus` | 4 | 13 |

选型理由：

1. **Image Quality** —— 标题就是上游相机菜单里真实存在的子标签名（`natmenu_table.inc:738`，`s9menu.c:303` 也用同一串），行从该子标签的真实行里取：`Aspect Ratio`(:580)、`Picture Quality`(:581)、`i.Dynamic Range`(:585)、`Long Shtr NR`(:587)，再补 NOVA 自己的降噪/质感行 `Texture (video / live)`(`pages.c:169`)。覆盖了"画幅比例 / 图像质量 / 降噪"三件事。
2. **Exposure** —— 用 NOVA 自己的页名（`pages.c:271`），行是相机真实曝光行：`Exposure Mode`、`Metering Mode`、`Shutter Type`（就是"快门模式"）、`Bracketing`。
3. **Focus** —— 用 NOVA 自己的页名（`pages.c:272`），行是相机 **Custom > Focus/Shutter** 子标签的行（`s9place.inc:8` 证明 NOVA 项本来就放在那个子标签）：`Focus Mode`、`AF/AE Lock`、`Focus/Shutter Priority`、`Pinpoint AF Setting`。第 2+3 两张页合起来就是任务里的"Exposure & Focus"，拆成两页是因为上游本来就是两个 tab 名，保留原文比自造一个 "Exposure & Focus" 更安全。

**被否掉的候选（都是真实的，只是装不进"每行 2–6 个值"）**：

| 候选行 | 上游值个数 | 为什么没进 |
|---|---|---|
| `Min. shutter speed`（`g9menu.h:39`，`G9P_MINSS`） | 44 | 超过 6 值预算，需要滚动/分页行类型 |
| `ISO Auto max. (photo)/(video)`（`g9menu.h:41-42`） | 23 | 同上（所以"ISO 上限"这一轮没做） |
| `ISO Limit Set`（`natmenu_table.inc:583` 行） | 8 | 同上 |
| `Photo Style`、`Rec Quality`、`Picture Size` | 8 / 20 / 24 | 同上；且 `Rec Quality` 的值全是纯图标（`text = 0`），违反"每个值非空" |
| `Focus Peaking`、`HDR` | 3 | 最后一个值是 `SET`（打开固件子屏），不是纯值列表，容易误读 |
| `Picture Quality`（全表 7 个） | 7 | **收，但裁到 5 个**：`FINE/STD./RAW+FINE/RAW+STD./RAW`，裁掉 `3D FINE`、`3D STD.`（`natmenu_table.inc:34-35`，GX80 3D 模式专用）——已在 `nav_pages.c` 的 `V_QUALITY` 注释里写明 |

---

## 3. 页 × 行 × 值对照表（含每个串的上游 file:line）

来源路径都相对 `repo/developer/src/`。值列表的**顺序就是菜单顺序**。`nav_page_row_current()` 的当前值：page 0 取 `ui.c:61` 的真默认（Language=1 `English`、Menu style=0、S9 guide=1、Accent=0）；page 1–3 一律 0（第一个值），因为本模块不读相机状态（见 §6④）。

#### Page 0 — `Interface`  (4 rows, 28 values)

来源：`pages.c:274`

| # | 行标签 | 来源 | 值列表（顺序即菜单顺序） | 值来源 | 帮助文字来源 |
|---|---|---|---|---|---|
| 0 | **Language** | `pages.c:227` | `Auto (camera)` · `English` · `Italian` · `German` · `French` · `Spanish` · `Portuguese` · `Dutch` · `Swedish` · `Danish` · `Norwegian` · `Finnish` · `Polish` · `Czech` · `Hungarian` · `Romanian` · `Turkish` · `Russian` · `Ukrainian` · `Greek` | `i18n.c`:19-24 | `pages.c:227` |
| 1 | **Menu style** | `pages.c:229` | `NOVA` · `Lumix S9` | `pages.c`:219 | `pages.c:229` |
| 2 | **S9 menu guide line** | `pages.c:230` | `OFF` · `ON` | `pages.c`:221 | `pages.c:230` |
| 3 | **Accent colour** | `pages.c:233` | `Lumix yellow` · `Leica red` · `Teal` · `Mono` | `pages.c`:216 | —（上游该行帮助为 0） |

#### Page 1 — `Image Quality`  (5 rows, 20 values)

来源：`natmenu_table.inc:738`

| # | 行标签 | 来源 | 值列表（顺序即菜单顺序） | 值来源 | 帮助文字来源 |
|---|---|---|---|---|---|
| 0 | **Aspect Ratio** | `natmenu_table.inc:580` | `4:3` · `3:2` · `16:9` · `1:1` | `natmenu_table.inc`:71-74 | —（相机行只有 help_sid，无英文正文） |
| 1 | **Picture Quality** | `natmenu_table.inc:581` | `FINE` · `STD.` · `RAW+FINE` · `RAW+STD.` · `RAW` | `natmenu_table.inc`:29-33 | —（同上） |
| 2 | **i.Dynamic Range** | `natmenu_table.inc:585` | `AUTO` · `HIGH` · `STANDARD` · `LOW` · `OFF` | `natmenu_table.inc`:87-91 | —（同上） |
| 3 | **Long Shtr NR** | `natmenu_table.inc:587` | `ON` · `OFF` | `natmenu_table.inc`:83-84 | —（同上） |
| 4 | **Texture (video / live)** | `pages.c:169` | `Off` · `Low` · `Standard` · `High` | `pages.c`:151 | `pages.c:169` |

#### Page 2 — `Exposure`  (4 rows, 15 values)

来源：`pages.c:271`

| # | 行标签 | 来源 | 值列表（顺序即菜单顺序） | 值来源 | 帮助文字来源 |
|---|---|---|---|---|---|
| 0 | **Exposure Mode** | `natmenu_table.inc:616` | `P` · `A` · `S` · `M` | `natmenu_table.inc`:115-118 | —（同上） |
| 1 | **Metering Mode** | `natmenu_table.inc:579` | `Multiple` · `Center Weighted` · `Spot` | `natmenu_table.inc`:68-70 | —（同上） |
| 2 | **Shutter Type** | `natmenu_table.inc:602` | `AUTO` · `MSHTR` · `ESHTR` | `natmenu_table.inc`:178-180 | —（同上） |
| 3 | **Bracketing** | `natmenu_table.inc:600` | `+/-` · `F` · `FOCUS` · `WB` · `OFF` | `natmenu_table.inc`:208-212 | —（同上） |

#### Page 3 — `Focus`  (4 rows, 13 values)

来源：`pages.c:272`

| # | 行标签 | 来源 | 值列表（顺序即菜单顺序） | 值来源 | 帮助文字来源 |
|---|---|---|---|---|---|
| 0 | **Focus Mode** | `natmenu_table.inc:594` | `AFS` · `AFF` · `AFC` · `MF` | `natmenu_table.inc`:152-155 | —（同上） |
| 1 | **AF/AE Lock** | `natmenu_table.inc:648` | `AE LOCK` · `AF LOCK` · `AF/AE LOCK` · `AF-ON` | `natmenu_table.inc`:311-314 | —（同上） |
| 2 | **Focus/Shutter Priority** | `natmenu_table.inc:647` | `FOCUS` · `RELEASE` | `natmenu_table.inc`:307-308 | —（同上） |
| 3 | **Pinpoint AF Setting** | `natmenu_table.inc:654` | `LONG` · `MID` · `SHORT` | `natmenu_table.inc`:363-365 | —（同上） |

**上手核对任意一行**：`sed -n '581p' repo/developer/src/natmenu_table.inc`，或用 `nav_pages.c` 里每行旁边的注释。

### 3.1 文案核对结果

用脚本把模块里的**每一条**字符串（标题、标签、值、帮助）按上表的 `file:line` 逐条比对源文件：

- 共 **101 条引用**（95 个不同串），**101 命中 / 0 缺失**；
- 逐串清单见下表 §3.2（每个串一条，顺序与模块一致）；反向也查了：`nav_pages.c` 里 105 处字符串字面量（95 个不同串；多出的 10 处 = 4 个页标题在 `nav_page_info` 表里各重复 1 次，加上 `OFF`/`ON`/`AUTO`/`FOCUS` 的数据重复），**没有一个是不在上表里的**（即没有自造文案）。

### 3.2 逐串清单（每个串一条，顺序与模块一致）

| 位置 | 串（帮助串截断显示） | 上游 file:line |
|---|---|---|
| P0 标题 | `Interface` | `pages.c:274` |
| P0 R0 行标签 | `Language` | `pages.c:227` |
| P0 R0 值 | `Auto (camera)` | `i18n.c:19` |
| P0 R0 值 | `English` | `i18n.c:19` |
| P0 R0 值 | `Italian` | `i18n.c:19` |
| P0 R0 值 | `German` | `i18n.c:19` |
| P0 R0 值 | `French` | `i18n.c:20` |
| P0 R0 值 | `Spanish` | `i18n.c:20` |
| P0 R0 值 | `Portuguese` | `i18n.c:20` |
| P0 R0 值 | `Dutch` | `i18n.c:20` |
| P0 R0 值 | `Swedish` | `i18n.c:21` |
| P0 R0 值 | `Danish` | `i18n.c:21` |
| P0 R0 值 | `Norwegian` | `i18n.c:21` |
| P0 R0 值 | `Finnish` | `i18n.c:21` |
| P0 R0 值 | `Polish` | `i18n.c:21` |
| P0 R0 值 | `Czech` | `i18n.c:22` |
| P0 R0 值 | `Hungarian` | `i18n.c:22` |
| P0 R0 值 | `Romanian` | `i18n.c:22` |
| P0 R0 值 | `Turkish` | `i18n.c:22` |
| P0 R0 值 | `Russian` | `i18n.c:23` |
| P0 R0 值 | `Ukrainian` | `i18n.c:23` |
| P0 R0 值 | `Greek` | `i18n.c:24` |
| P0 R0 帮助 | `Auto follows the camera's language. Translations come from…` | `pages.c:227` |
| P0 R1 行标签 | `Menu style` | `pages.c:229` |
| P0 R1 值 | `NOVA` | `pages.c:219` |
| P0 R1 值 | `Lumix S9` | `pages.c:219` |
| P0 R1 帮助 | `Lumix S9: a short MENU press opens one S9-style menu for c…` | `pages.c:229` |
| P0 R2 行标签 | `S9 menu guide line` | `pages.c:230` |
| P0 R2 值 | `OFF` | `pages.c:221` |
| P0 R2 值 | `ON` | `pages.c:221` |
| P0 R2 帮助 | `Soft keys at the bottom of the S9 menu (off = exact S9 row…` | `pages.c:230` |
| P0 R3 行标签 | `Accent colour` | `pages.c:233` |
| P0 R3 值 | `Lumix yellow` | `pages.c:216` |
| P0 R3 值 | `Leica red` | `pages.c:216` |
| P0 R3 值 | `Teal` | `pages.c:216` |
| P0 R3 值 | `Mono` | `pages.c:216` |
| P1 标题 | `Image Quality` | `natmenu_table.inc:738` |
| P1 R0 行标签 | `Aspect Ratio` | `natmenu_table.inc:580` |
| P1 R0 值 | `4:3` | `natmenu_table.inc:71` |
| P1 R0 值 | `3:2` | `natmenu_table.inc:72` |
| P1 R0 值 | `16:9` | `natmenu_table.inc:73` |
| P1 R0 值 | `1:1` | `natmenu_table.inc:74` |
| P1 R1 行标签 | `Picture Quality` | `natmenu_table.inc:581` |
| P1 R1 值 | `FINE` | `natmenu_table.inc:29` |
| P1 R1 值 | `STD.` | `natmenu_table.inc:30` |
| P1 R1 值 | `RAW+FINE` | `natmenu_table.inc:31` |
| P1 R1 值 | `RAW+STD.` | `natmenu_table.inc:32` |
| P1 R1 值 | `RAW` | `natmenu_table.inc:33` |
| P1 R2 行标签 | `i.Dynamic Range` | `natmenu_table.inc:585` |
| P1 R2 值 | `AUTO` | `natmenu_table.inc:87` |
| P1 R2 值 | `HIGH` | `natmenu_table.inc:88` |
| P1 R2 值 | `STANDARD` | `natmenu_table.inc:89` |
| P1 R2 值 | `LOW` | `natmenu_table.inc:90` |
| P1 R2 值 | `OFF` | `natmenu_table.inc:91` |
| P1 R3 行标签 | `Long Shtr NR` | `natmenu_table.inc:587` |
| P1 R3 值 | `ON` | `natmenu_table.inc:83` |
| P1 R3 值 | `OFF` | `natmenu_table.inc:84` |
| P1 R4 行标签 | `Texture (video / live)` | `pages.c:169` |
| P1 R4 值 | `Off` | `pages.c:151` |
| P1 R4 值 | `Low` | `pages.c:151` |
| P1 R4 值 | `Standard` | `pages.c:151` |
| P1 R4 值 | `High` | `pages.c:151` |
| P1 R4 帮助 | `Not film grain: less noise reduction, more detail, so the …` | `pages.c:169` |
| P2 标题 | `Exposure` | `pages.c:271` |
| P2 R0 行标签 | `Exposure Mode` | `natmenu_table.inc:616` |
| P2 R0 值 | `P` | `natmenu_table.inc:115` |
| P2 R0 值 | `A` | `natmenu_table.inc:116` |
| P2 R0 值 | `S` | `natmenu_table.inc:117` |
| P2 R0 值 | `M` | `natmenu_table.inc:118` |
| P2 R1 行标签 | `Metering Mode` | `natmenu_table.inc:579` |
| P2 R1 值 | `Multiple` | `natmenu_table.inc:68` |
| P2 R1 值 | `Center Weighted` | `natmenu_table.inc:69` |
| P2 R1 值 | `Spot` | `natmenu_table.inc:70` |
| P2 R2 行标签 | `Shutter Type` | `natmenu_table.inc:602` |
| P2 R2 值 | `AUTO` | `natmenu_table.inc:178` |
| P2 R2 值 | `MSHTR` | `natmenu_table.inc:179` |
| P2 R2 值 | `ESHTR` | `natmenu_table.inc:180` |
| P2 R3 行标签 | `Bracketing` | `natmenu_table.inc:600` |
| P2 R3 值 | `+/-` | `natmenu_table.inc:208` |
| P2 R3 值 | `F` | `natmenu_table.inc:209` |
| P2 R3 值 | `FOCUS` | `natmenu_table.inc:210` |
| P2 R3 值 | `WB` | `natmenu_table.inc:211` |
| P2 R3 值 | `OFF` | `natmenu_table.inc:212` |
| P3 标题 | `Focus` | `pages.c:272` |
| P3 R0 行标签 | `Focus Mode` | `natmenu_table.inc:594` |
| P3 R0 值 | `AFS` | `natmenu_table.inc:152` |
| P3 R0 值 | `AFF` | `natmenu_table.inc:153` |
| P3 R0 值 | `AFC` | `natmenu_table.inc:154` |
| P3 R0 值 | `MF` | `natmenu_table.inc:155` |
| P3 R1 行标签 | `AF/AE Lock` | `natmenu_table.inc:648` |
| P3 R1 值 | `AE LOCK` | `natmenu_table.inc:311` |
| P3 R1 值 | `AF LOCK` | `natmenu_table.inc:312` |
| P3 R1 值 | `AF/AE LOCK` | `natmenu_table.inc:313` |
| P3 R1 值 | `AF-ON` | `natmenu_table.inc:314` |
| P3 R2 行标签 | `Focus/Shutter Priority` | `natmenu_table.inc:647` |
| P3 R2 值 | `FOCUS` | `natmenu_table.inc:307` |
| P3 R2 值 | `RELEASE` | `natmenu_table.inc:308` |
| P3 R3 行标签 | `Pinpoint AF Setting` | `natmenu_table.inc:654` |
| P3 R3 值 | `LONG` | `natmenu_table.inc:363` |
| P3 R3 值 | `MID` | `natmenu_table.inc:364` |
| P3 R3 值 | `SHORT` | `natmenu_table.inc:365` |

---

## 4. 字符集、长度、字节数（语言包预算）

- 全部 95 个串都是**可打印 ASCII**（0x20–0x7E，脚本按字节断言），无 UTF-8、无控制字符。
- 标题/标签/值最长 **22 字节**（`Focus/Shutter Priority`、`Texture (video / live)`）；值本身最长 15 字节（`Center Weighted`）；标题最长 13 字节（`Image Quality`）。帮助文字最长 **146 字节**（`pages.c:169`，见 §7 的 40 字节开关）。
- 语言包按英文串做 FNV 查表（`i18n_pack.c:57-60`，`0x811c9dc5` / `0x01000193`，与 `i18n.c:30` 同一算法），**每个不同的串占 len+1 字节**（含结尾 NUL）。

| 页 | 标题 | 行 | 值 | 去重字节（该页首次出现的串，len+1） | 出现字节（含跨页重复） |
|---|---|---|---|---|---|
| 0 | `Interface` | 4 | 28 | 590 | 590 |
| 1 | `Image Quality` | 5 | 20 | 336 | 347 |
| 2 | `Exposure` | 4 | 15 | 126 | 135 |
| 3 | `Focus` | 4 | 13 | 142 | 148 |
| **合计** | | **17** | **76** | **1194**（95 串） | **1220** |
| 新页 1–3 | | 13 | 48 | **604** | 630 |

- 重复串只有 4 个：`OFF`×4、`ON`×2、`AUTO`×2、`FOCUS`×2，去重比全量省 **26 字节**（1220−1194）。
- 只算字符本体、不算 NUL：**1194 − 95 = 1099 字节**。
- **严格构建**（`-DNAV_HELP_CAP=40`，帮助串被裁成 0）：95→**91 串 / 740 字节**，其中新页 **457 字节**——即帮助文字值 **454 字节**（1194−740）。
- 语言包落地时，`lang/<code>.txt` 里要能给上表的串配翻译；缺一条就回落英文（FNV 查不到）。

---

## 5. 主机测试

```sh
cd port/gx9/navlib && ./build_nav_pages.sh
```

- 编译器探测顺序：`$CC` → `cc` → `gcc` → `clang` → Windows 上的 `C:/Program Files/LLVM/bin/clang.exe`（本机就是最后一个）；`-std=c99 -O2 -Wall -Wextra -Werror -pedantic`。
- 编**两遍**并各跑一遍：默认构建（带真实帮助段落）+ `-DNAV_HELP_CAP=40` 严格构建（所有串 ≤ 40 字节）。
- 额外验证过：`clang -std=c99 -Wall -Wextra -Werror -pedantic -Wshadow -Wstrict-prototypes -Wmissing-prototypes -Wconversion -c nav_pages.c` **零告警**（说明数据文件本身也干净、可换 ARM 编译器再编）。

断言（对应任务要求）：

| 要求 | 测试里的检查 |
|---|---|
| `nav_page_count() >= 3` | ✔ 并额外断言 `<= NAV_MAX_PAGES`、`nav_page_title(0) == "Interface"` |
| 每页 rows > 0 | ✔ 新页另外要求 3–5 行 |
| 每行 choices > 1 | ✔ 新页另外要求 2–6 个值；同一行内值不许重复 |
| 每个 value 非空 | ✔ 另外：可打印 ASCII、≤ 40 字节、`current` 命中列表 |
| 所有串 ≤ 40 | ✔ 标题/标签/值硬断言；帮助在 `-DNAV_HELP_CAP=40` 构建里也是 ≤ 40（默认构建允许到 256，见 §7） |
| 越界安全 | ✔ `page/row/idx` 取 -1、n、99 时返回 0/-1，不崩 |
| 总字节数 | ✔ 打印"去重字节 / 出现字节 / 每页 / 新页小计 / 最长串"，见 §4 |

实际输出（尾部）：

```
== byte budget ==
strings: 4 titles, 17 labels, 76 values, 4 help texts
distinct strings: 95, 1194 bytes including the NUL of each (len + 1)
every occurrence: 1220 bytes including NUL (a repeated string is counted each time)
  page 0 "Interface": 590 bytes distinct, 590 bytes of occurrences
  page 1 "Image Quality": 336 bytes distinct, 347 bytes of occurrences
  page 2 "Exposure": 126 bytes distinct, 135 bytes of occurrences
  page 3 "Focus": 142 bytes distinct, 148 bytes of occurrences
new pages (1..3): 604 bytes distinct, 630 bytes of occurrences
longest title/label/value: 22 bytes (limit 40)
longest help text: 146 bytes (cap 256)

== result: ok (0 failures) ==
...
strict build: every string of the module is <= 40 bytes
== result: ok (0 failures) ==
RESULT: ok -- both builds passed.
```

（`build_nav_pages.sh` 把可执行文件放在临时目录，跑完即删；`NAV_KEEP=1` 可保留并打印路径。）

---

## 6. 集成时要改哪里（一共 4 处，都还没动）

> 硬约束要求我不碰 `port/gx9/novanav/**`，所以下面只给坐标和最小改法。

**① 编译 + 链接** — `port/gx9/novanav/build_novanav.sh`
- 在 `:71`（`clang $CF -fstack-usage -c ui.c ...`）后面加一行：
  `clang $CF -fstack-usage -c ../navlib/nav_pages.c -o "$OUT/nav_pages.o"`
- 在 `:76` 的 `ld.lld ...` 参数里加 `"$OUT/nav_pages.o"`。
- `nav_pages.c` 不带 libc、不带 `plat.h`，ARM 工具链可直接编；全是 `static const`，**没有 `.data` / `.bss`**。
  已用载荷同一个目标预编过：`clang --target=armv7a-none-eabi -march=armv7a -mthumb -std=c99 -O2 -Wall -Wextra -Werror -c nav_pages.c`
  → `text 2594 B / data 0 / bss 0`（字符串全在 `.rodata`，随 text 计；不占 RAM）。

**② 页面内容换数据源** — `port/gx9/novanav/ui.c`
- `:61` `v_lang/v_style/v_guide/v_accent`、`:65` `LANGS[]`、`:76-88` `it_iface[]`、`:90` `PG` → 换成"当前页号 + `nav_page_*` 取值"。
- `:93 int ui_row_count(void) { return PG.n; }` → `return nav_page_rows(cur_page);`
- `:94 const char *ui_title(void) { return PG.title; }` → `return nav_page_title(cur_page);`
- `:166 row(i)` 里 `it->label` / 值文本 / `:202 caption(...)` 改成
  `nav_page_row_label(page, i)`、`nav_page_row_current_value(page, i)`、`nav_page_row_choices(page, i)`。
- 建议新增（`ui.h` 也要加声明）：`void ui_set_page(int p); int ui_page(void);`，并把 `:292/294/297` 里对 `PG.n` 的判断换成 `nav_page_rows(ui_page())`。

**③ 翻页键** — `port/gx9/novanav/novanav.c`
- `:507 nav_move()` 现在在两行边界夹住（`n = ui_row_count()`）。最省事的翻页法：`delta > 0` 且已在最后一行 → `ui_set_page((ui_page() + 1) % nav_page_count())`，反向同理，然后整套重排（`:439 compose()` 或现成的 RERENDER 路径；两行局部重绘 `:480 nav_redraw_rows()` 不够，整页要重排）。
- 想用独立键就在 `:522 nav_key()` 里加一对 mask（`cfg` 里目前只有 `key_up/down/back/set/afae`），`cfg_parse()`（`:1001` 附近）和日志行一起加。
- 注意 `ui_nav_sel`（`ui.c:57`）是"行号"，翻页后应重置为 0，否则会停在超出新页行数的位置。

**④ 当前值的来源（重要）** — 本模块的 `current` 对 page 0 是 `ui.c:61` 的真默认（1/0/1/0），对 1–3 页一律是 0（"还没读状态"）。并行任务刚加的 `port/gx9/navlib/nav_store.c` 才是持久化归属：接线时应该
`nav_page_row_current()` → 由 `nav_store_get()`/各页状态数组喂进来，而不是改 `nav_pages.c` 里的常量（那里只是显示默认值）。
**提醒一处口径不一致**：`ui.c:61` 的 `v_lang = 1`（English），而 `nav_store.h` 注释里 `LANG_IDX` 默认写 0（Auto）——合到一张页面前需要拍板。

---

## 7. 已知取舍 / 偏差（都留了改动点）

1. **帮助文字与"每串 ≤ 40 字节"的冲突。** 上游 `pages.c` 的帮助是整段话（最长 217 字节），压不到 40。做法：默认 `NAV_HELP_CAP=256` 保留真实帮助（本模块最长 146）；用 `-DNAV_HELP_CAP=40` 编译则超长的帮助一律返回 0，**整个模块所有串都 ≤ 40**（测试里断言）。`nav_pages.c` 顶部一处宏，报告 §4 给了两个构建的字节数。
2. **相机行没有英文帮助文字。** `natmenu_table.inc` 只给 `help_sid`（固件字符串 id），英文正文在固件里，不在源码里；所以 12 个相机行的 `help` 是 0（接口本来就允许 0）。4 条真帮助全部来自 `pages.c`。
3. **Page 0 的 `Language` 行保持 20 个值**（`i18n.c:19-24`），因为它是**已经上线**的 Interface 页，裁短会和现状不符；"每行 2–6 值"的规则只对新页强制（测试里分别断言：全局 choices>1，新页 2–6）。
4. **`Picture Quality` 只收 7 个值里的前 5 个**（裁掉 `3D FINE` / `3D STD.`，GX80 3D 专用），原因写在 `nav_pages.c` 的 `V_QUALITY` 上方注释。
5. **`Shutter Type` 的 `MSHTR` / `ESHTR`** 是固件图标串的英文文本（`nm_value.text`，S9 用词），相机屏上显示的是图标；换语言包时按这三串做键即可。
6. **`current` 是显示默认值**，不是相机真实状态（本模块不读状态，见 §6④）。
7. **"ISO 上限 / 最慢快门"没做**：值表 8–23 个，一行塞不下；等滚动行或子页类型再做（候选行与行号见 §2 的否决表）。

---

## 8. 给 lead 的三句话摘要

1. **4 张页（Interface + 新增 Image Quality / Exposure / Focus），共 17 行、76 个值，去重后 95 个英文串共 1194 字节（其中 3 张新页只占 604 字节）。**
2. 每一条文案都逐字取自上游（`pages.c` / `i18n.c` / `natmenu_table.inc`），101 处 `file:line` 全部核对命中、0 缺失；主机测试在默认构建和 `-DNAV_HELP_CAP=40` 严格构建下都 0 失败。
3. 模块是纯数据、不碰固件也不碰载荷，集成只有四处：加一个 `.o`、把 `ui.c` 的静态四行换成 `nav_page_*`、给翻页一个键、把"当前值"接到 `nav_store`（坐标见 §6）。
