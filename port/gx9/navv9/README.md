# navv9 — NOVA-GX9 载荷（**navv7 + navv8** 的合并：SMP 发布 + 选择性静音，加上一整套 UX 修复）

本目录是**纯新增**产物：`port/gx9/navv7/`（SMP 发布 + `MUTEKEY=2`）与 `port/gx9/navv8/`（UX 修复）
两个兄弟版本的合并。`navv2/`…`navv8/`、`novahold/`、`novanav/`、`hookdraw/`、`repo/` 全部是**只读输入**；
`build_navv9.sh` 在构建前后各校验一次受保护目录清单（`out/protected-before.txt`，路径/大小/mtime，
`out*` 与 `__pycache__` 剪掉）与 **12 个 BIN 的 sha256**（9 个已发布 + navv6 + navv7 + navv8；`test_navv9_guard.py` 另钉住两个语言包，共 14 个哈希），
任一变化即拒绝出包。所以"没动 navv7/navv8 及以下"是**构建关卡**，不是承诺。

- 产物：`out/GX9LDR_NAVV9.BIN`（GXLD + **40 B GX9S 自校验尾**，**214,440 B**；裸包 **214,400 B**
  `9df85643…`；封尾 `1df755df…`；入口符号 `0x00A13008`，刷入的 stub 调 `base+9` 即 Thumb）
- 语言包：`out/NOVALANG_NAVV9.BIN`（**75,008 B**，`7a5365dd…`，navv8 的 86 词条版本，构建时钉哈希）
- 构建：`sh port/gx9/navv9/build_navv9.sh`（全离线，约 5 分钟，**PASS**；连续三次完整构建 `build-run1/2/3.log` 产物逐字节相同）
- 断言：**2102 条 / 13 组，0 failed**（navv7 是 1352，navv8 是 1842；并集下限 1640）
- 桌面卡：`GX9卡-navv9-全开`（`OSDOFF=1`、`MUTEKEY=2`）与 `GX9卡-navv9-只关屏`（`OSDOFF=1`、`MUTEKEY=0`），
  各含封尾 BIN + `NOVALANG.BIN` + `NOVAHOLD.CFG`（`check_card_cfg.py` PASS）+ `怎么用.txt`
- 逐像素证据：`out/navv9/navv8-nav-state.png`、`navv8-edit-state.png`、`navv8-nav-vs-edit-diff.png`
  （与 navv8 的 `out/navv8/*.png` **逐字节相同**，见 §3.4）

## 1. 合并了哪两项

navv7 与 navv8 都建立在 navv6 上，各做了一个产品级改进，但**互不相交**：

| 版本 | 基于 | 带来 | 缺 |
|---|---|---|---|
| **navv7** | navv6 | ① SMP 跨核 I-cache 广播（19 指令；5 类代码写全走 `IRQ_LOCK→写→广播`）② `MUTEKEY=2` 选择性静音（只吞 ↑↓←→/SET/BACK，保留快门/电源） | 没有 navv8 的 UX 修复 |
| **navv8** | navv6 | ① 页 1–5 行标题加 `*` + help 写明"仅预览 不改相机" ② 按 SET 进改值态有黄色边框 + `>` 光标 + 提示条按模式换词 ③ 删假时钟 `21:07`（改真页码 `1/9`）、删假键 `DISP Peek` ④ 中英一致 + 补 `Teal` | 没有 navv7 的 SMP 与选择性静音 |

**navv9 = navv7 的行为 + navv8 的界面**：

1. **界面侧整体采用 navv8**：`ui.c` / `ui.h` / `nav_pages_v8.c` / `nav_pages_v8.h` / `i18n_pack_v8.c` /
   `mklang_v8.py` / 语言包文本，逐字节（navv9 存 LF，navv8 原文件是 CRLF；编译器看到同一份文本）。
2. **navanav.c 是唯一的"手工合并"文件**：`navv7/navanav.c` + navv8 的 **10 个 navanav hunk**。
   构建时由 `check_navv9.py` 第 15 组从两个父版本**重建**并逐字节比对（不是"看起来对"）。
3. **底层侧整体保留 navv7**：`smp_sync.*`、`mute_key2.*`、`mute_key.c/h`、`osd_off.c`、`sites.h`、
   `run_protected_test.py`、`verify_mutekey_site.py` 逐字节来自 navv7；`nav_store_v4.*`、`plat_gx9.*`、
   `stub*/blob*`、链接脚本、`ui_i18n.c` 逐字节来自 navv6（navv7 也没动它们）。
4. navv8 的两个**真 bug 修复**随 `navanav.c` 一起进来：`nav_redraw_mode()` 的 `if (rhi > rlo)` band 守卫，
   和 `hints()` 自己先填底色（少了前者，提示条 band 里会多出 12,213 px 的行底；少了后者，toast 会盖在键帽图例上）。

## 2. 逐文件差异

| 文件 | navv9 里是什么 | 证据 |
|---|---|---|
| `navanav.c` | **navv7 的 1837 行 + navv8 的 10 个 hunk** = 1992 行（相对 navv7 +176/−21，相对 navv8 +131/−39） | `check_navv9.py` 15 组重建比对 |
| `ui.c` / `ui.h` | navv8 逐字节（LF 归一化） | 同上 |
| `nav_pages_v8.c/h` | navv8 逐字节（`*` 预览标记 + help + `Off→OFF` + `preview` 标志） | 同上；19/19b 组从 RAM 读回 |
| `i18n_pack_v8.c`、`mklang_v8.py`、`lang_extra_v8.txt`、`lang_zh_v8.txt` | navv8 逐字节（86 词条，75,008 B） | 同上 |
| `smp_sync.S/.c/.h` | navv7 新增，navv9 原样保留（19 条 ARM 指令的跨核广播 + `gx9_code_write()` 门） | 22 组逐字比对 19 个指令字 |
| `mute_key2.S/.c/.h` | navv7 新增，原样保留（站点 `0x041B5C2C`、thunk `0x03E9F0E4`、三态门、mask） | 22 组 + `test_navv9_mutekey.py` V1–V9 |
| `mute_key.c/h` | navv7 的 SMP-door 版本（`put_site` 走 `gx9_code_write`，不再自己 `p_poke8`） | 18 组（`p_poke8` 0 次、door 1 次） |
| `osd_off.c` | navv7 的 SMP-door 版本；`osd_off.h` 是 navv6 的 | 15/20 组 |
| `sites.h` | navv7 的槽位布局（+48 OSDOFF / +76 MUTEKEY=2 thunk） | 15 组 |
| `nav_store_v4.c/h`、`plat_gx9.c/h`、`ui_i18n.c`、`stub.S`、`stubv.S`、`blob.S`、`blobv.S`、`navanav.ld`、`osd_stub.ld`、`tools_dump_natmenu.py` | navv6 逐字节 | 15 组 |
| `verify_mutekey_site.py`、`run_protected_test.py` | navv7 的副本（逐字节） | 15 组 |
| `build_navv9.sh`、`check_navv9.py`、`test_navv9_mutekey.py`、`test_navv9_equiv.py`、`test_navv9_guard.py`、`mk_cards_navv9.py`、`README.md` | **新增** | — |
| `v8-edits.patch`、`v8-edits-ui.patch` | navv8 的合并配方，**原样带入**（15 组钉住哈希） | 15 组 |
| 未带入 | navv7 的 `nav_pages_v6.*` / `i18n_pack_v6.c` / `mklang_v6.py` / `lang_*_v6.txt` 被 navv8 的对应件替换（文件名保持 v8 的，因为内容就是 v8 的） | 15 组 |

## 3. 验证（全部离线，构建内跑，任一 FAIL 即失败）

| 套件 | 断言 | 覆盖 |
|---|---|---|
| `check_navv9.py`（静态，navv8 的 590 条 + navv7 的第 22 组） | **668** | 合并溯源（15 组）、navv8 的 UX 契约（19b）、navv7 的 19 条广播指令/门/站点（22 组）、P0、自校验、地址策略 |
| `verify_mutekey_site.py`（复跑） | 19 | MUTEKEY=1 站点证据 |
| `test_navv9_mutekey.py`（V1–V9，navv7 的套件） | **125** | SMP 广播计数、`MUTEKEY=2` 三态/清位/保留、四条退出路径 |
| `test_navv9_equiv.py`（E1–E5，基线改成 navv8） | **46** | `MUTEKEY=0/1` 与 navv8 字节等价（帧/阴影/日志） |
| navv8 的 `test_navv8_mutekey.py`（对 navv9 二进制） | **138** | MUTEKEY=0/1 的 navv6 契约仍成立 |
| navv8 的 `test_navv8_store.py` | 41 | `a:\NOVAUI.CFG` 保存闭环 |
| navv8 的 `test_navv8_pages.py` | **436** | 9 页/47 行/语言/提示条/像素矩形 |
| navv8 的 `test_navv8_edit.py` | **265** | EDIT 可见性（E2 已反向改写）、K4 |
| navv8 的 `test_navv8_ux.py` | **146** | U1–U10（预览标记、提示条、页码、toast、无假时钟/假键） |
| navv8 的 `test_navv8_seal.py` | 85 | 封尾/翻一位就拒绝/相机侧策略 |
| navv4 的 `test_navv4_osdoff.py` | 43 | OSDOFF 契约（真实 builder/applier） |
| navv4 的 `test_navv4_hooksafe.py` | 57 | P0 钩子恢复 |
| `test_navv9_guard.py` | **33** | 12 个 BIN + 2 个语言包（14 个哈希）+ 共享语言目录 + 受保护树清单 |
| **合计** | **2102** | **0 failed** |

### 3.1 `MUTEKEY=0` 与 navv8 逐字节等价（除 navv7 新增的 `smp*` 日志字段）

`test_navv9_equiv.py`（46 条，E1–E5）：

- **E1**：同一 CFG、同一按键序列后，`0x800000 B` 冻结帧**逐字节相同**；13 步按键 trace 的 CRC 每步相同。
- **E2**：`0x400 B` 显示阴影块逐字节相同。
- **E3**：navv8 写出的**每一个**日志字段值都相同（只排除 `gxld=`/`seal=` 两个"镜像自己的尺寸/尾"字段），
  新增字段恰好是六个 `smp*`：`smpcfg/actlr/smpbit/smpsync/smplock/smplocal`；
- **E4**：站点字节相同（`MUTEKEY=0`：两边都不碰 `0x041B4EE4`/`0x041B5C2C`；`MUTEKEY=1`：都写 `01 20 70 47` 再恢复）。
- **E5**：同一按键序列的选择/帧 trace 相同；`mute/mutel/keys/redraws/navbands/edits/sel` 终值相同。

`MUTEKEY=1` 也同样通过——所以 navv9 只有在显式要求 `MUTEKEY=2` / `SMPSYNC=0` 时才偏离 navv8。

### 3.2 `MUTEKEY=2` 的选择性仍然正确

`test_navv9_mutekey.py` V3/V4（对**真实固件字节**、stub 化的 builder）：

- 六个菜单键（UP/DOWN/PREV/NEXT/SET/BACK）对应的位被清掉；
- **快门半按形状的 bit、`KEY_AFAE`(0x400, AE-LOCK)、电源形状的位原样保留**；
- 我们自己读的 `0x062191A8` 一个字节都不写，按键解码照常（V4）；
- 四条退出路径（HOLD/KEY_BACK/帧耗尽/pixel-guard 回滚）都恢复 `0x041B5C2C` 的原 BL 并广播。

### 3.3 SMP 广播调用计数与 navv7 一致

`test_navv9_mutekey.py` V7（日志 + 代码计数器双重）：

| 场景 | 广播次数（安装） | IRQ_LOCK 配对 | 日志 |
|---|---|---|---|
| `MUTEKEY=0` | 2 | 2 | `smpsync=2 smplocal=0` |
| `MUTEKEY=1` | 3 | 3 | `smpsync=3 smplocal=0` |
| `MUTEKEY=2` | 4 | 4 | `smpsync=4 smplocal=0` |
| `OSDOFF=1 + MUTEKEY=2` | 6（stub/funnel/OSD stub/applier/thunk/BL） | 6 | 同 |
| 释放（同上） | 9（六个 + BL + applier + funnel） | 9 | 同 |
| `SMPSYNC=0` | 0 | 0 | `smpsync=0 smplocal=4`（回退可见） |

这与 navv7 构建时的 V7 数字**逐项相同**（2/3/4、6/9、0+4），因为门与调用点是同一份 `smp_sync.c`/`osd_off.c`/
`mute_key*.c`，只有 navanav.c 的界面部分换了。

### 3.4 NAV↔EDIT 逐像素差异仍在 `>200 且 <50%`，且只落在"锁定行 + 提示条"矩形内

`test_navv8_ux.py` U4（对 navv9 二进制）：

```
>>> NAV vs EDIT: 4430 pixels differ (1.28% of the screen)
[PASS] the change is bigger than noise (> 200 px)              (4430)
[PASS] ... and smaller than half the screen (< 50%)            (1.3%)
[PASS] the mode change writes NOTHING outside the locked row and the hint row  (0 outside)
[PASS] the preview card is untouched by entering EDIT
[PASS] the EDIT frame is drawn at the row's left border  (min x = 12)
[PASS] ... and at its right border  (max x = 479)
```

矩形分解：锁定行 2250 px + 提示条 2180 px = 4430（没有第三处）。`nav_redraw_mode()` 的
`if (rhi > rlo)` 守卫就是把"每 band 只画真正跨过该 band 的元素"钉死的那两个修复之一（navv8 README §5）。

**PNG 对照**：`out/navv9/navv8-nav-state.png`、`navv8-edit-state.png`、`navv8-nav-vs-edit-diff.png`
由同一个测试、同一个绘制路径生成（同时在仓库级 `out/navv8/` 留一份镜像）；与 navv8 的
`port/gx9/navv8/out/navv8/*.png` **sha256 逐字节相同**，即 navv9 的界面就是 navv8 的界面：

| PNG | sha256（navv9 生成 == navv8 原图） |
|---|---|
| `navv8-nav-state.png` | `97ffcc55a41adfdd7fb1a915e37ff63edddf0e90f93742c4a847e0547b59d6be` |
| `navv8-edit-state.png` | `fb43b6c566130c676fb27042f0905a092d524da2c3539904efc60659fc48efc9` |
| `navv8-nav-vs-edit-diff.png` | `1c62d9caf2883bfdc8d2d68168bd2bc00f3a5e0580dbc671882b4333698106b3` |

### 3.5 预览标记只加在该加的行（第 1 页四行无 `*`）

- `check_navv9.py` 19b：`page 0 preview=0`、`pages 1..8 preview=1`、**43/47 行**带预览 help；
- `test_navv8_ux.py` U1 从 **RAM 里的页表**读回同样的 43 行；U2 逐行读 help；
- U3 是**反证**：把 RAM 里 `PAGES[1].preview` 改成 0，星号消失（1013 px，全部落在行标题/卡片小标题），
  改回去 → 帧逐字节复原；把 `PAGES[0].preview` 改成 1，第 1 页四行**才**冒出星号 → 星号确实由该 bit 画；
- 第 1 页四行**不打星**，因为它们真的会写 `a:\NOVAUI.CFG` 或立刻改强调色——给它们打"仅预览"才是反向撒谎。

### 3.6 `21:07` / `DISP` / `Peek` 不在二进制里

`check_navv9.py` 与 `test_navv8_ux.py` 双重断言：`b"21:07"`、`b"DISP"`、`b"Peek"` 在 `navv9.bin` 中
**出现 0 次**（顶栏改印真页码，`DISP` 掩码 0x800 连按三次：0 个按键事件、0 个像素）。

### 3.7 断言总数与"并集"

navv7 = 1352，navv8 = 1842，任务下限 = 1352 + 288 = **1640**；navv9 = **2102**，且：

- **navv7 的 12 组全部在**：静态（升级为 668 条，含 navv7 的第 22 组）、site 19、mutekey 125、equiv 46、
  mutekey 138、store 41、pages 436（navv7 是 423，navv8 扩到 436）、edit 265（navv7 是 227，navv8 扩到 265）、
  seal 85、osdoff 43、hooksafe 57、guard 33（navv7 是 25）。
- **navv8 新增的 288 条全部在**：U1–U10 的 ux 146 条、19b/静态新增、pages/edit 的增量（436−423=13，265−227=38）
  以及 `test_navv9_equiv.py` 对 navv8 基线的改写。

## 4. 卡片

```
a:\GX9LDR.BIN      <- out/GX9LDR_NAVV9.BIN（封尾版，214,440 B）
a:\NOVALANG.BIN    <- out/NOVALANG_NAVV9.BIN（75,008 B，86 词条）
a:\NOVAHOLD.CFG    <- 见下
a:\怎么用.txt
```

| 卡 | OSDOFF | MUTEKEY | SMPSYNC | 用途 |
|---|---|---|---|---|
| `GX9卡-navv9-全开` | 1 | **2** | 1 | 关叠层 + 选择性静音（只吞方向/SET/BACK，快门/AE-LOCK/电源保留） |
| `GX9卡-navv9-只关屏` | 1 | **0** | 1 | 同样关叠层，但**一个键都不吞**，用来对照"选择性静音到底有没有生效" |

两张卡屏幕内容应当**完全一样**（navv9 的界面不随 MUTEKEY 变）；差别只在相机对按键的反应。
`怎么用.txt` 写明：哪些是真的/仅预览、九个页面、`smpsync/smpbit/actlr` 日志关键字，以及
**"没有 NOVAHOLD.LOG = install 阶段崩了 → 把 SMPSYNC=1 改成 0 重飞"** 的急救步骤。

## 5. 构建、测试与产物

```
sh port/gx9/navv9/build_navv9.sh
python port/gx9/navv9/mk_cards_navv9.py --force     # 两张桌面卡（PYTHONIOENCODING=utf-8）
```

产物（`out/build-info.txt` 为同一来源）：

- `out/GX9LDR_NAVV9.BIN`：封尾 **214,440 B**，`sha256=1df755dfcc1569a56ff0728730420c41d58b874c646cf2807cefa2c60972eae2`
  （裸包 **214,400 B**，`sha256=9df85643d51a1f9c023b4fa3e5d8aabc1a9331a876bcc0f205aac0785b2c8701`）；
  `kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1`；`verify` PASS；
  **两次独立链接 + 两次独立封尾逐字节相同**（构建里 `cmp`），并且**连续三次完整构建**（`out/build-run1/2/3.log`）产物相同。
- `out/NOVALANG_NAVV9.BIN`：**75,008 B**，`sha256=7a5365ddbfe3e0af16aaef0f54019302056936efe5754f8178d4f1df9c51fc1f`
  —— 与 navv8 的 `NOVALANG_NAVV8.BIN` **完全相同**（同一份 `mklang_v8.py` + 同一份 lang 文本）。
- 单板加载上限 1 MiB，本包 ~214 KB。
- 9 个已发布 BIN + navv6 + navv7 + navv8 的 sha256 **全部不变**（`test_navv9_guard.py`，33 条断言）。

## 6. 未证实边界（写清楚，不让读者误读）

1. **没有上机。** 本目录的任何"实机"字样都指 navv7 引用的**第三方报告**；navv9 既没有相机飞行记录，
   也没有 navv8/UX 的实机走查。所有"已验证"都是**离线（unicorn + 真实固件字节）与静态**。
2. **跨核广播是否真的广播**，只有真机日志能回答：`actlr=`/`smpbit=`（bit6）说明 ACTLR.SMP 是否使能，
   `smpsync=`/`smplocal=` 说明走了哪条路。若 `actlr=smpbit=0`，广播降级为本地语义（等于 navv6），不会崩。
3. **`0x062191F8` 记录首字的位布局不是我们测的**：第三方报告 + 我们的地址交叉验证；我们能证明的是
   "按 mask 清位、别位不动"，不能证明"bit3=UP"这类语义。
4. **发布者还有第二个调用点 `0x041B60E8`**，本钩子只覆盖 `0x041B5C2C` 之后那次发布（竞态窗口，非常态）。
5. **navv8 的 UX 是"代码 + 像素契约"**，不是用户实机反馈；`怎么用.txt` 里的"应该看到"是待验证的预期。
6. 共享校验器 `check_card_cfg.py` **本轮未改**（它的键表不含 `SMPSYNC`/`MUTE_MASK`，这是既有局限，navv7 的卡也一样）。
   所以本卡不写 `SMPSYNC`（payload 默认 1）；急救时手动加 `SMPSYNC=0` 是 payload 接受的键，但那个共享校验器会把它当"未知键"——
   是校验器旧，不是卡错。

## 7. 出处

- navv7 的两条改进（地址由我们在 `out/gx9_dec/03_program.bin` 逐字节复核；行为属第三方）：
  <https://github.com/FuchaZ/gx9-firmware-lab/issues/1>（DC-GX9 v1.5 / fw `0x0151`）。
- navv8 的 UX 审查：`reports/ux-review-2026-12-09.md`。
- 本目录的完整构建日志：`out/build-run1.log`、`out/build-run2.log`；静态报告：`out/build-info.txt`、
  `out/navanav.disasm.txt`、`out/navanav.readelf.txt`。
