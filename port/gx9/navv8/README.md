# navv8 — NOVA-GX9 载荷（navv6 + 一批**用户可见的 UX 修复**：不再骗人、按了有反应）

本目录是**纯新增**产物：**封尾版 navv6**（`out/GX9LDR_NAVV6.BIN`，211,008 B，`3deaf5a6…`）的完整副本作为起点，
只改本目录内的文件。`navv2/ navv3/ navv4/ navv5/ **navv6/** novahold/ novanav/ hookdraw/ repo/` 全部是**只读输入**；
`build_navv8.sh` 在构建前后各校验一次受保护目录清单（`out/protected-before.txt`，**573 个文件**，
路径/大小/mtime，`out*` 与 `__pycache__` 已剪掉）、**10 个 BIN 的 sha256**（9 个已发布 + navv6），
任一变化即拒绝出包。所以"没动 navv6 及以下"是**构建关卡**，不是承诺。

- 产物：`out/GX9LDR_NAVV8.BIN`（GXLD + **40 B GX9S 自校验尾**，**211,952 B**；裸包 **211,912 B**
  `dc7de830…`；封尾 `e539a16c…`；入口符号 `0x00A13008`，刷入的 stub 调 `base+9` 即 Thumb）
- 语言包：`out/NOVALANG_NAVV8.BIN`（**75,008 B**，`7a5365dd…`；zh 块 74,956 B，86 条词条，navv6 是 69 条）
- 构建：`sh port/gx9/navv8/build_navv8.sh`（约 6 分钟，全离线，**PASS**）
- 断言：**1842 条 / 11 组**（navv6: 1555）
- 桌面卡：`GX9卡-navv8-9页全开`（OSDOFF=1）与 `GX9卡-navv8-9页只静音`（OSDOFF=0），
  各含封尾 BIN + `NOVAHOLD.CFG`（`check_card_cfg.py` PASS）+ 语言包 + `怎么用.txt`
- 逐像素证据：`out/navv8/navv8-nav-state.png`、`navv8-edit-state.png`、
  `navv8-nav-vs-edit-diff.png`（另有中英各一页的截图）

> 起点是**审查报告** `reports/ux-review-2026-12-09.md`。它最重要的一句：菜单有 28 行（当时），真正会改变
> 任何东西的只有 1 行，而**屏幕上看不出这个区别**；且按 SET 进出改值态**一个像素都不变**。

## 1. 六处修复（每条都有代码、测试与"为什么"）

| # | 修什么 | 代码 | 断言 |
|---|---|---|---|
| **H1** | 第 2–9 页的 **43 行**只是显示，却一直显示成"当前值"。现在：行标题后加 **` *`**、预览卡片小标题也加 `*`、每行 help 写 **"Preview only: does not change the camera"**（中文「仅预览 不改相机」）。**第 1 页四行不加**——它们真的会写卡 / 立刻变色，加了才是反向撒谎 | `nav_pages_v8.c`（`HELP_PREVIEW` + `nav_page_t.preview`）、`nav_pages_v8.h`（`nav_page_row_preview()`）、`ui.c`（`row()` 的星号 + `caption()` 的星号） | `test_navv8_ux.py` U1/U2/U3（43 行、逐行 help、**改一个 bit 就只改标签区和卡片小标题**）；`check_navv8.py` 19b；`test_navv8_pages.py` 全套（帧仍等于自有 oracle） |
| **H5** | 删掉预览行上那些"上游是真的、这里是假的"长帮助（质感 / 颗粒类型 / Film WB …）。给用户"上文件里比一张"的建议，而这个 build 根本不接画质 —— 和假值同一种骗 | `nav_pages_v8.c` 行表 | `check_navv8.py` 19b（四条原文必须不在行表里） |
| **H3** | 按 SET 进/出改值态**一个像素都不变**——而且 navv4 的测试把它钉成了断言。现在：锁定行画 **2 px 强调色边框 + 竖条 3→5 px + 左侧 `>` 光标**，底部提示条**按模式换词**。**navv4 那条断言被反向改写**：`test_navv8_edit.py` E2 现在断言"进 EDIT 必须画"，并给出像素数 | `ui.c`（`ui_edit_row` 镜像、`row()` 的编辑框、`hints()` 双词集）、`ui.h`、`navanav.c`（`nav_redraw_mode()`） | `test_navv8_ux.py` U4（**NAV vs EDIT 差异像素 4430 = 屏的 1.28%**，落在 >200 且 <50% 之间，两帧存 PNG）；E2/E3/E7；`check_navv8.py` 19b |
| **M1** | 删掉假键 **`DISP Peek`**。`nav_key()` 根本没有 DISP 分支，也没有卡设 `KEY_DISP`——一个按了绝不可能有反应的键帽 | `ui.c`（五词提示条 → 按模式的两套） | `test_navv8_ux.py` U8（DISP 掩码 0x800 连按三次：0 个按键事件、0 个像素）；`check_navv8.py`（`"DISP"`/`"Peek"` 不在镜像里） |
| **M2** | 提示条把"翻页"标成 `Select`。现在 **NAV = `^v 选择 / <> 翻页 / SET 修改 / Fn2 退出`**，**EDIT = `^v 改值 / SET 确认 / Fn2 取消`** | `ui.c`（`NAV_L[] / EDT_L[]`、`hint_n()`） | `test_navv8_ux.py` U5（提示条随**模式**变、不随选中行变）；`test_navv8_pages.py` P1（h9 必须变） |
| **M3** | 顶栏那个假时钟 `21:07`。现在打印**页码 `3/9`**（载荷自己唯一的真数字），同时补齐审查 L3 说的"根本没有页码" | `ui.c`（`page_index_text()` / `ui_put_u()`） | `test_navv8_ux.py` U7（换页该槽必变、同页重排字节不变、`"21:07"` 不在镜像里）；`check_navv8.py` h0 断言 |
| **L1/L2/L3** | 到头 / 绕回**静默**。现在底部提示条**闪一句**（约 1 秒，24 帧）：`已是第一行 / 已是最后一行 / 已是第一页 / 已是最后一页 / 列表首尾相接（每次 EDIT 只提示一次）/ 只读行` | `navanav.c`（`nav_toast_show/tick`、`nav_redraw_hints()`）、`ui.c`（`ui_draw_hints()/ui_hints_box()`） | `test_navv8_ux.py` U9/U9b；`test_navv8_pages.py` P3/P6/P7；`test_navv8_edit.py` E1/E5 |
| **M6** | 中文界面「长曝光降噪 = **开**」挨着「质感 = **Off**」。7 个值列表里的 `"Off"` 统一成 **`"OFF"`**（语言包里本来就有「关」） | `nav_pages_v8.c` | `test_navv8_ux.py` U1（逐个读 V_* 数组） |
| **L4** | 强调色列表里第 3 个是 `Teal`，而 `zh.txt` 译了菜单里根本没有的 `Amber`。补 `Teal=青色 / Mono=单色 / Leica red=徕卡红` | `lang_zh_v8.txt` | `check_navv8.py` 8（每个新 key 都要在目录+译文里）；`test_navv8_ux.py` U1 |

## 2. "预览"这件事到底以什么为准

**不是**手写一张"这些行是预览"的表，而是**从代码推**：

```
navanav.c  nav_confirm_edit():  if (ui_page_index() == 0 && ...) nav_store_commit(...)
```

只有第 0 页的确认会落到 `a:\NOVAUI.CFG`；第 1–8 页的值写完就只活在 `ui.c` 的 `ui_val_other[][]`（`.bss`），
拔卡即消失，相机一个字都没收到。所以：

- `nav_page_t.preview` 是**页级**标志（因为那道门就是页级的）：页 0 = 0，页 1–8 = 1。
- `nav_page_row_preview()` 是**行级**取值口，将来若某页混排，只改这一个函数。
- 第 0 页的 4 行**不**打星：其中 3 行真的往卡上写数字（`LANG_IDX/MENU_STYLE/S9_GUIDE`），
  1 行（强调色）真的立刻改画面。**给它们打"仅预览"才是新的谎言。**

`test_navv8_ux.py` U3 把这条钉在像素上：在 RAM 里把 `PAGES[1].preview` 改成 0，逼载荷重排一页，
**变化只出现在 4 个可见行的标签区和卡片小标题里**（改回去 → 帧**逐字节**复原）；
把 `PAGES[0].preview` 改成 1，则第 0 页四行**也**会冒出星号——证明星号确实是被那个 bit 画出来的。

## 3. 提示条与 toast

| 状态 | 提示条 |
|---|---|
| NAV | `^v 选择` `<> 翻页` `SET 修改` `Fn2 退出` |
| EDIT | `^v 改值` `SET 确认` `Fn2 取消` |
| 瞬时消息 | 一句居中文字（强调色），24 帧后自己消失并恢复上图 |

`ui_hints_box()` = `(0, 444, 720, 36)`，只落在 **band 9**，所以"重画提示条"= 一次 compose + 一个矩形 present。
`hints()` **自己先填底色**——和 `row()`/`preview()` 同一条契约：单独画一行 == 整页画那一行。
（少了这个填充，toast 会盖在键帽图例上，而不是替换它。）

## 4. 中文包（只加，不改共享文件）

`port/gx9/cjk/lang/zh.txt` 和 `en.txt` 是**受保护输入**（navv5/navv6 的构建按 sha256 钉死了它们生成的包）。
navv8 沿用 navv6 的做法：自己的英文键进 `lang_extra_v8.txt`，自己的中文进 `lang_zh_v8.txt`，
`mklang_v8.py` 在打包时合并。`check_navv8.py` 逐条校验"每个新 key 既在目录里、又有译文"。

新增 86−69 = 17 条词条：预览标记的 help、两套提示条 7 个词、6 条 toast、3 个强调色。
其中 `Select/Change/Cancel` 在 `en.txt` 里本来就有，但**从来没有中文**——这就是审查说的"中文菜单 + 全英文键位条"。

## 5. 两个必须一起看的"反证"

1. **`test_navv8_edit.py` E2 的断言被反向改写。** 原文：`entering EDIT wrote not one framebuffer byte`。
   现在：断言"进 EDIT 必须画"，并给出像素数与"只写在锁定行+提示条"的矩形证据。**留着原断言就等于留着缺陷。**
2. **`nav_redraw_mode()` 只画真正跨过该 band 的元素。** gfx.c 的 `g_fill/g_rrect` 是把矩形**夹到 band**、
   而不是丢弃——所以往存着提示条的 band 里画行(1)，会在 band buffer 里留下一块被夹扁的行，
   而本函数随后正好把那个矩形 present 出去。实测后果：提示条里多出 12,213 px 的 `U_ROW_SEL`，
   "确认后帧 == NAV 帧"差了 15,296 px。修法就是三个 `if (rhi > rlo)` 守卫。

## 6. 保留的 navv6 能力（一条没少）

9 页 / 47 行 / 147 值（`check_navv8.py` 19 从源码重算，`test_navv8_ux.py` U1 从 RAM 读回）、
OSDOFF、MUTEKEY、GX9S 自校验（seal/verify/翻转一位就拒绝）、navsafe 的 P0 钩子修复
（`test_navv4_hooksafe.py` H1-H7 与 `test_navv4_osdoff.py` O0-O4 对**这个**二进制跑，全 PASS）、
只读的「语言」行、`a:\NOVAUI.CFG` 的保存闭环。UI 侧唯一的行为改动是**看得见**与**说真话**。

## 7. 构建 / 测试

```sh
sh port/gx9/navv8/build_navv8.sh            # 编译 + 链接 + 封尾 + 语言包 + 11 组断言 + 受保护清单
python port/gx9/navv8/mk_v8_patch.py        # 改了 ui.c/ui.h/navanav.c 之后重生成 provenance 补丁
python port/gx9/navv8/mk_cards_navv8.py --force   # 两张桌面卡（需要 PYTHONIOENCODING=utf-8）
```

`navv8 = navv6 + v8-edits.patch + v8-edits-ui.patch` 由 `check_navv8.py` 第 15 组**重建并逐字节比对**；
其余源文件必须与 navv6 **逐字节相同**（逐个 sha256）。第 19 组另有一条：两版模型的
**47 行 label / 值列表 / 当前下标必须完全一致**（只允许 help 变）。

断言分布：`static-check 589 · site-evidence 19 · mutekey 138 · store 41 · pages 436 · edit 265 ·
ux 146 · seal 85 · osdoff 43 · hooksafe 57 · guard 23 = **1842**`。

## 8. 已知不在本目录范围内

- `tests/test_card_package.py` 仍要求三张 **v2/v3 老卡**（`GX9卡-编辑+保存`、`GX9卡-v3多页`、
  `GX9卡-v3翻页试验`）在桌面上；它们在本轮之前就已不在，与 navv8 无关，本目录未处理。
- `check_card_cfg.py` 的 `PAGE` 范围仍写 `0..5`（navv6 起实际是 `0..8`）；本卡用 `PAGE=0` 不受影响，
  但这是那个共享校验器的既存不准，改动它会波及旧卡。
- 相机 beep 不在载荷控制范围；"退出时写卡成功"永远无法当场告知，只能靠**下次插卡值还在**验证。
