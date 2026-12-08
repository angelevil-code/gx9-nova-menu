# v3：多页面 + 强调色（navv3）

> 2026-12-08 01:35 · 离线全绿 · **未上真机**

## 一句话

`out/GX9LDR_NAVV3.BIN` = **204,448 B / sha256 `d8b45b77…`**，目录 `port/gx9/navv3/`（从 `navv2/` 复制）。
两条新能力：页面模型接 `navlib/nav_pages.c`（4 页 / 17 行 / 76 值，翻页键 **CFG 可配、默认关**），
强调色**真的换色**（`pages.c:254-255` 的 4 色表）。`KEY_PREV/KEY_NEXT=0` 时**逐像素等于 navv2**。

## 产物与目录

| 项 | 值 |
|---|---|
| 产物 | `out/GX9LDR_NAVV3.BIN` **204,448 B** |
| sha256 | `d8b45b77439355fcc8f71f92a618d0b4f929420b567aaa1ae661ce69a6ad6b36`（两次完整构建同哈希） |
| `_end` | `0x00A78BD4`（槽末 0xB33000，余 762,924 B） |
| 新目录 | `port/gx9/navv3/`（源 + 测试 + 门禁 + `v3-edits.patch` + `make_v3_patch.py`） |
| 构建 | `sh port/gx9/navv3/build_navv3.sh` 一条命令跑完全部门禁 |

`port/gx9/navv3/` 里与 navv2 不同的只有三个源文件（`ui.c` / `ui.h` / `navanav.c`），
其余是逐字节拷贝：`plat_gx9.*`、`sites.h`、`stub.S`、`blob.S`、`ui_i18n.c`（checker 第 15 组断言）。

## A. 多页面

| # | 位置 | 改动 |
|---|---|---|
| 1 | `ui.c` | 页面模型改成**由 `nav_page_*` 驱动**：`page_build()` 把 `nav_page_title/rows/row_label/row_choices/row_value/row_help/row_current` 填成渲染器认识的 `item[]`。`ui.c` 不再保存任何菜单文案，页 0 的 4 行/值/帮助原样来自 nav_pages.c（图标是数据模型没有的字段，按 `pages.c:227-233` 保留 4 个常量） |
| 2 | `ui.c` | 值存储：页 0 仍是 `v_lang/v_style/v_guide/v_accent`（nav_store 与 EDIT 依赖它们），页 1..3 用 `.bss` 里的 `ui_val_other[][]`，初值来自 `nav_page_row_current()` |
| 3 | `ui.c` | **滚动窗口**：一屏放 4 行（86..430），页 1 有 5 行 → 窗口按 `menu.c:138-150 list_show()` 滚动，`ui_row_box()` 按槽位返回矩形；窗口滚动时 `ui_set_selected_row()` 返回 1，调用方必须整页 compose（两行局部重绘表达不了"所有行都挪了"） |
| 4 | `ui.c`/`ui.h` | 新接口：`ui_init` / `ui_page_count` / `ui_page_index` / `ui_set_page` / `ui_page_next` / `ui_page_prev` / `ui_accent_index`；选择**按页记忆**（`menu.c:72` 的 frame.sel 语义），翻页往返后选中行与画面都回到原样 |
| 5 | `navanav.c` | CFG **`KEY_PREV` / `KEY_NEXT`**（默认 **0 = 关闭**，因为 GX9 的左右键掩码**没实测**）、**`PAGE=`**（起始页，测试的整页 oracle 旋钮）。翻页只在 NAV 生效（EDIT 里按翻页键不动，避免把正在编辑的行藏起来） |
| 6 | `navanav.c` | 翻页/滚动 = **整页 compose**，与两行重绘分开计数；`nav_confirm_edit()` **只在页 0 落卡**（页 1..3 的行号不是设置项，误写会把 S9_GUIDE 之类改坏） |
| 7 | `navanav.c` | 日志新增 `page=`（当前页）/ `pages=`（总页数）/ `pagesw=`（翻页次数）/ `scrolls=`（滚动次数）/ `fullpage=`（band 哈希属于哪一页）/ `m_prev=0x` / `m_next=0x` |

## B. 强调色真的生效

`ui.c` 里写死的 `U_ACCENT = RGB(255,196,0)` 换成表：

```c
static const u32 ACC_RGB[4] = {           /* pages.c:254-255 theme_changed() 的 acc[] 原样 */
    RGB(255,196,0), RGB(226,36,44), RGB(40,200,190), RGB(236,236,240) };
```

取值就是 **`ui_value_get(3)`**（页 0 第 4 行 "Accent colour"；页 1..3 的第 3 行是相机行，所以查表钉在
拥有这个设置的页 0 上，`ui_accent_index()` 负责这件事）。生效点：选中行左侧竖条、选中行数值、箭头、
预览卡片图标、卡片里 5 项列表的高亮项。**布局、字号、字形一律不动**；`acct[]`（accent_text）没有链接，
因为本页从不在强调色填充上印字。

## 证明链（不是"看起来对"）

`check_navanav.py` 第 15 组用**补丁逐字节**验证，navv3 在 navv2 的两跳后再加一跳：

```
nova_ui/ui.c          --ui-edits.patch(4)--------> navv2/ui.c
nova_ui/ui.h          --ui-h-edits.patch(1)------> navv2/ui.h
novanav/navanav.c     --novanav-edits.patch(10)---> navanav/navanav.c
                      --v2-store-edits.patch(5)---> navv2/navanav.c
navv2/{ui.c,ui.h,navanav.c} --v3-edits.patch-----> navv3/{ui.c,ui.h,navanav.c}
```

* 每一跳都是"基线 + 补丁 == 目标文件"的**逐字节相等**（严格上下文匹配，不容错）。
* 每个文件的 **hunk 数被断言**：`ui.c` **11**、`ui.h` **3**、`navanav.c` **15**；多一个静默 hunk 立刻 FAIL。
* `v3-edits.patch` 是多文件 unified diff，checker 断言它**只碰这三个文件**。补丁由
  `python port/gx9/navv3/make_v3_patch.py` 生成（`--check` 可验是否过期）——本机的 `diff`
  （WinuxCmd 1.2.1）在含空行的 hunk 上会写出"行数与实际不符"的补丁，所以用 difflib 生成。

## 门禁（一条命令）

```
sh port/gx9/navv3/build_navv3.sh
  265 checks, 0 failed        静态：ABI/可加载性/渲染器/字体/页面/两套行值接口/页面模型调用/
                              四条强调色字/钩子常量/stub/B.W/地址纪律/Thumb/0x70/0x40000000/
                              栈预算（新增翻页链）/卡契约/三跳证明链/键+编辑+页面接口
  385 checks, 0 failed        交互 + EDIT：v2 的 K1-K8/K10 + E0-E12 原套，跑在新二进制上
  PASS (5 场景)               持久化：nav_store 四设置（v2 套件，改指向 v3 二进制）
  169 checks, 0 failed        v3 契约 P1-P5（新）
  124 checks, 0 failed        novahold 三套回归，KEYADDR=0
  PASS -- 204448 B, sha256 d8b45b77…
```

另外两道确定性门禁：
* 构建脚本内部用**同一批 .o 二次链接**，`cmp` 逐字节相等；
* 整个脚本**跑两次**，产物同为 `d8b45b77…`（本次最后一次改动后的两次完整构建也相同，产物时间 01:29 与 01:32）。

## P1-P5 证据（`test_navv3_pages.py`）

| 断言 | 做法 | 结果 |
|---|---|---|
| **P1** `KEY_PREV/NEXT=0` == navv2 | 同一份 CFG 同时喂 `GX9LDR_NAVV2.BIN` 与 v3：安装帧、背缓冲、10 条 band 哈希、`ui=/rows=/sel=/tw=` 全等；再跑一串交互（下/下/上/SET/下/SET/上/BACK），**每一步**比较整帧；另测显式 `KEY_PREV=0 KEY_NEXT=0` 和 `KEYADDR=0` 静态页 | 全 PASS，逐字节相同 |
| **P2** `KEY_NEXT=<mask>` → 页 1 | `ui_page` 从 RAM 读为 1；整帧 == 载荷自己 `PAGE=1` 的整页合成；`compose` 恰好多进 1 次、`nav_redraw_rows` 0 次；顶栏/列表/卡片都有变化像素；释放日志 `page=1 pages=4 ui=Image Quality rows=5 fullpage=1 pagesw=1` | 全 PASS |
| **P3** 翻 4 页再回页 0 | NEXT 1→2→3→回 0，每页 == `PAGE=n` oracle；**绕一圈后整帧与最初逐字节相同**；PREV 反向再绕 8 次仍相同；选中行按页记忆；页 1 第 5 行滚动后 == `PAGE=1 SEL=4` oracle，且走 compose 不走两行重绘 | 全 PASS |
| **P4** ACCENT 0→1 只改强调色矩形 | 真键盘：选第 4 行 → SET → DOWN（黄→Leica 红），整帧 == `VAL3=1` 整页 oracle；**3,923 个变化像素全部落在 row(3)∪卡片内，矩形外 0 个**；其中 **368 个恰好是旧强调色→新强调色**（含 3×60 px 竖条整块）；4 个强调色是 4 张不同的图；页 1 也用同一强调色 | 全 PASS |
| **P5** 页 1-3 中文、无 `?` | ①语言包对 4 个页标题 + 17 个行标签**全部有译文**（FNV 命中），且每个字符在它被绘制的字号里都有字形（F_LG 标题 / F_ROW 列表 / F_XS 卡片小标题）→ `gfx.c:qmark()` 兜底**在数学上不可达**；②载荷真的在画：带包/不带包的帧不同，**标题带和每一个可见行的标签带**都有变化像素（最小 671、最大 2,767 px/处）；③`tw=` 随包变化；④页 1 第 5 行滚动可见后同样成立；⑤页 0 不受影响 | 全 PASS |

渲染证据（载荷自己的帧缓冲直接导 PNG，不是美术稿）：
`port/gx9/navv3/out/navv3-page{0..3}-{en,zh}.png` 与 `navv3-page0-accent1-zh.png`。
中文页 1（滚到第 5 行"质感"）：标题「图像质量」、行「图像品质 / 智能动态 / 长曝光降噪 / 质感（视频/实时）」、
值为 FINE / AUTO / 开 / Off，卡片与帮助文字全中文。

## 卡包

`桌面\GX9卡-v3多页\`：

| 文件 | 大小 | 说明 |
|---|---|---|
| `GX9LDR.BIN` | 204,448 B | = `out/GX9LDR_NAVV3.BIN`（sha `d8b45b77…`，与产物逐字节相同） |
| `NOVALANG.BIN` | 36,928 B | = `out/cjk/NOVALANG.BIN`（原样，未重打） |
| `NOVAHOLD.CFG` | 462 B | `HOLD=60000 FRAMES=6000`，测过的四个键掩码，**`KEY_PREV=0 KEY_NEXT=0`** |
| `怎么用.txt` | — | 三轮操作 + 怎么打开翻页键 + 已知小瑕疵 |

CFG 里翻页默认 **0（关）**。开启方法：把实测到的左/右掩码写进 `KEY_PREV` / `KEY_NEXT`
（16 进制）。掩码没实测前的快速验证：临时 `KEY_NEXT=0xFFFFFFFF`，任意键按下都会翻页 →
说明翻页通道通了，再换回单个掩码或 0。

## 真机上按什么、看到什么

1. **插卡 10 秒** → 和 v2 一模一样的满屏中文「界面」页（4 行：语言 / 菜单样式 / S9 菜单辅助线 / 强调色）。
2. **上/下** → 选中行移动（只重画两行，和 v2 一致）；**MENU/SET** 进编辑，**上/下**改值，**SET** 确认，**Fn2** 退出（v2 手感不变）。
3. **选到第 4 行「强调色」→ SET → 下** → 竖条、数值、右侧卡片的图标与高亮项**当场**从 Lumix 黄变 Leica 红；再按变青、变单色。SET 确认 → Fn2 退出 → 卡上 `NOVAUI.CFG` 出现 `ACCENT=`，再插卡颜色还在。
4. **开了翻页键后按右** → 标题变「图像质量」，5 行（画幅比例 / 图像品质 / 智能动态 / 长曝光降噪 / 质感），一屏 4 行，选到第 5 行整页上滚一行；再按右 →「曝光」→「对焦」→ 回到「界面」（循环），左键反向。
5. **日志** `NOVAHOLD.LOG` 里的实测样例：
   `nav keyaddr=0x062191A8 keybad=0 keys=2 sel=0 fullsel=0 fullval=0 page=1 pages=4 fullpage=1 pagesw=1 scrolls=0 keyreads=4 redraws=0 navbands=0 mode=NAV val=0 edits=0 editbands=0 … m_prev=0x00000040 m_next=0x00000020`

## 还没做 / 已知问题（都不影响本轮验收）

1. **左右键掩码未实测** —— 硬事实：只有 UP/DOWN/SET(MENU)/Fn2/AF-AE 有实测值。所以翻页键默认关，
   这既是"回归基线"也是 fail-closed：不去猜一个会在别的键上触发的掩码。
2. **卡片 5 项小列表里的 `?`**（v2 就有，不是本版引入）：语言包把"值"的译文只打进 `F_MD/F_LG`
   （`cjk/lang/zh.txt` 的 `@font F_MD F_LG` 段），而卡片小列表用 `F_SM` 画。
   对全模型 4 页 17 行的 76 个值做了穷举核对：**只有 1 条会命中**——页 0 第 4 行的
   "Lumix yellow" → "Lumix 黄色"（`黄`/`色` 不在 F_SM），卡片小列表里显示成 "Lumix ??"；
   该行的列表值（F_MDB）与大值（F_LG）都正常。**页标题与行标签不受影响**（P5 的范围）。
   修法：值段加上 `F_SM` 重打 `NOVALANG.BIN`（会改变那份已交付产物的字节，留给 lead 决定）。
3. **页面 1-3 的值只改内存**：不落卡、不写相机（和 v2 的四个设置"改的是显示"一致）。
4. **未上真机**：全部结论来自 unicorn 上跑真产物 + 静态检查。
5. 页 1 的 5 行用**滚动窗口**而不是压缩行高：`menu.c:138-150` 的 `list_show` 模型，
   行高 86 不变（不碰已验证的版式）。

## 给 lead 的三句话摘要

1. **产物 `out/GX9LDR_NAVV3.BIN` 204,448 B（sha256 `d8b45b77…`），943 条断言全绿（265 静态 + 385 交互/EDIT + 169 页/强调色 + 124 novahold 回归，另 5 个持久化场景），两次完整构建同一哈希。**
2. 多页面走 `navlib/nav_pages.c` 数据（4 页/17 行/76 值），翻页键 `KEY_PREV/KEY_NEXT` 可配且默认 0 时**逐像素等于 navv2**（P1 每一步都比过），翻页/滚动/编辑分别走 compose / compose / 两行+卡片，日志有 `page=/pages=/pagesw=/scrolls=/fullpage=`。
3. 强调色改成 `pages.c:254-255` 的 4 色表并由 `ui_value_get(3)` 选择：真键盘改一次色，3,923 个变化像素**全部**在 row(3)∪卡片内、矩形外 0 个，竖条整块换色；卡包已放桌面 `GX9卡-v3多页\`（翻页默认关，开法写在 `怎么用.txt`），**待真机验证**。
