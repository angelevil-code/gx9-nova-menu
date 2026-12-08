# 帮助文字中文化：F_SM 字形包 + 一个漏掉的上游翻译点（wrap_c）

> 生成：2026-12-06 · 角色：cjk-help（接 `reports/cjk-fit.md` §7 / `reports/cjk-pack.md`）
> 任务：把 Interface 页的 help 文字翻成中文，并证明它**真的进了像素**，不只是进了包。
> 标注：`[O]` 实测、`[D]` 推导。相机当前离线，本文所有结论都是离线（PC oracle + unicorn 载荷）证据。

---

## 0. 一页纸

| 项 | 结果 |
|---|---|
| 帮助文字 | **中文**，3 条，每条 2 行放下、无 `?`、无 `…` 截断；像素证据 `out/cjk/oracle-zh-help.png` |
| **关键修复** | 端口 `wrap_c` 漏了上游 `repo/developer/src/ui.c:165` 的 `s = tr(s);` —— **不补这行，加包+翻译全是白做**：译文进了包，屏幕上仍画英文 |
| 为什么之前测不出来 | 载荷和中文 oracle 都会在 `wrap_c` 里把整串切成片段再画，片段不是 FNV id → 两边**一起画英文**，`test_novahold_zh_oracle` 照样 PASS（"两边一起错"） |
| 字形包 | 5 套非空：`F_XS / F_SM / F_MD / F_LG / F_ROW`，各 **61 字形**；`F_MDB`/`F_XL` 按上游规则空（借用 F_MD/F_LG），**`F_S9L` 仍禁用** |
| zh 块 | **35,344 → 62,676 B**（+27,332 B，+77.3%）；文件 62,728 B |
| **真上限** | 不是 arena 75,840 B，而是 **`LANG_MAX = 64 KiB`**（`i18n_pack.c:36`，固定 `.bss`，超了整块拒载）：文件 62,728 ≤ **65,536 B**，余 **2,808 B** |
| 验证 | 语言层 **21/21**、逐字形 **305/305（0 差异）**、中文 oracle **345,600 px 0 差异**（页面/条带/864+ 三区域）、英文 NOVAHOLD **124 项**、中文 NOVAHOLD 全 PASS |

---

## 1. 根因：help 整串永远到不了 `tr()`

### 1.1 上游怎么做的

`repo/developer/src/ui.c:161-165`（`ui_wrap()`）：

```c
int ui_wrap(const font *f, const char *s, int x, int y, int w, int lh, u32 c, int centre, int maxlines)
{
    char line[96]; int n = 0, lines = 0;
    if (!s) return 0;
    s = tr(s);                            /* phase 4: wrap the translation, not the English */
```

`gfx.c` 的 `tr()` 是按**整串**做 FNV-1a 查表的（`gfx.c:178-186`）。所以上游的顺序是：**先翻译整串，再按空格断行**。

### 1.2 端口漏了这一行

`port/gx9/nova_ui/ui.c` / `port/gx9/novahold/ui.c` 的 `wrap_c` 自称是 `ui.c:161-179 ui_wrap()` 的转写，但**漏了 `s = tr(s);`**（转写时 i18n 还是英文桩，`tr()` 恒等，漏掉看不出来）。

后果链：

```
it->help（英文整串）→ wrap_c 按空格切片 → 每个片段 g_textb_c（片段）→ tr(片段) → 查不到 id → 画英文
```

所以即使 `F_SM` 有包、`zh.txt` 有译文，帮助行仍然是英文。**这是本轮第二个坑，且比字形包更隐蔽。**

### 1.3 怎么发现的（证据链）

1. `mklang` / `test_i18n_pack` / `verify_glyphs` 全部显示 3 条 help 已在包里且 16/16 字符串一致；
2. 用 `ui_oracle_zh.render_zh()` 渲染出图（`out/cjk/oracle-zh-help.png` 的前身）—— 预览面板里语言名是"语言"，但帮助区是 `Auto follows the camera's language. Translations c…`（英文）；
3. 因为 oracle 和载荷走同一份 `wrap_c` 逻辑，`test_novahold_zh_oracle.py` 当时是 **PASS** 的，PASS 的是"两边一起英文"；
4. 对照上游 `ui.c:165`，确认是端口漏行；
5. 修复后重渲染，帮助区变成"语言跟随相机 / 无语言包时用英文"（见 §2、`out/cjk/oracle-zh-help.png`）。

> 教训：像素 oracle 只能证明"载荷 == 模型"，证明不了"模型 == 目标"。本轮用"目标文案能不能在面板里被画出来"的独立截图补上了这一层。

### 1.4 修复（已获 lead 授权，与上游逐字一致）

| 文件 | 改动 |
|---|---|
| `port/gx9/novahold/ui.c` | `:29` 加 `#include "i18n.h"`；`:104` 加 `s = tr(s);  /* ui.c:165: wrap the translation, not the English */` |
| `port/gx9/nova_ui/ui.c` | 同上（两份文件在本轮之前逐字节相同，改动也相同） |
| `port/gx9/nova_ui/ui_oracle_zh.py` | `render_zh()` 里给 `O.Page.wrap_c` 打补丁：先 `tr(s)` 再调原函数（`:175-190`），**`ui_oracle.py` 未动** |

英文版载荷链接的是 `ui_i18n.c`（`tr()` 恒等），所以 `s = tr(s)` 对英文构建是 no-op，不影响 `build_novahold.sh` 的 124 项。

---

## 2. 译文（英文 → 中文，逐字对照）

`ITEMS[]` 有 **4 项，但只有 3 项有 help**：`Accent colour` 上游就没有帮助文字（`port/gx9/novahold/ui.c:82` 第 14 个字段是 `0`），所以是 **3 条，不是 4 条**。

帮助框：`PV_W - 28 = 188 px` 宽、`(PV_Y+PV_H-34-hy)/22 = 2` 行、行距 22 px；`ui_wrap()` **只在 ASCII 空格断行**，所以每条译文里放一个空格作为断行点（中文排版里这是唯一可行的断行方式，不改渲染逻辑）。

| # | 英文原文 | 中文译文 | 实际两行（像素宽度） |
|---|---|---|---|
| 1 | Auto follows the camera's language. Translations come from NOVALANG.BIN on the card; without it NOVA stays in English | **语言跟随相机 无语言包时用英文** | `语言跟随相机`（96/188 px）<br>`无语言包时用英文`（128/188 px） |
| 2 | Lumix S9: a short MENU press opens one S9-style menu for camera settings and NOVA; holding MENU still opens this NOVA menu | **短按 MENU 打开 S9 菜单 长按仍打开 NOVA 菜单** | `短按 MENU 打开 S9 菜单`（169/188 px）<br>`长按仍打开 NOVA 菜单`（157/188 px） |
| 3 | Soft keys at the bottom of the S9 menu (off = exact S9 row pitch) | **S9 菜单软键 关闭用原版行距** | `S9 菜单软键`（85/188 px）<br>`关闭用原版行距`（112/188 px） |

**预览面板帮助区现在是中文了吗？是。** `out/cjk/oracle-zh-help.png`（720×480，27,075 B，sha256 `afc02fa8…`）是独立 oracle 渲染的整页，选中行 0（Language）时帮助区正是上表第 1 条的两行。**载荷 framebuffer 与该图逐像素相同**（oracle 测试：`720x480 = 345,600 px identical`），所以这张图不是"示意图"，是载荷实际像素。

静态页 `SEL=0` 只画第 1 条；第 2、3 条用同一 `wrap_c` 路径、临时把 oracle 的 `SEL` 设为 1/2 渲染核对过，两行与上表一致（未另存交付物）。

> 逐字说明：`S9 菜单软键` 略去了英文的 "at the bottom"。这是预算取舍（`底部` 两字 = 约 2 KB），且软键在 S9 菜单里本来就在底部；行标签 "S9 菜单辅助线" 已经限定了上下文。

---

## 3. 预算：两个上限，本轮踩过一次

### 3.1 真正的上限是 64 KiB，不是 75,840 B

| 上限 | 出处 | 值 | 本轮 |
|---|---|---|---|
| 语言 arena（上游 `i18n.c` 路径） | `reports/cjk-fit.md` §1 | 75,840 B | 62,676 ≤ 75,840，余 13,164 B |
| **载荷固定缓冲 `LANG_MAX`** | `port/gx9/nova_ui/i18n_pack.c:36,40,103` | **64 KiB = 65,536 B（文件级）**；块 ≤ 65,484（52 B 头） | **文件 62,728 ≤ 65,536，余 2,808 B** |

`i18n_pack.c` 把**整个文件**读进 `static u8 langbuf[LANG_MAX]`；文件超过 64 KiB 时 `load()` 返回 `-4`、界面回英文（不是崩溃）。本轮第一版块 **68,188 B** 就是这样 `load()` 失败的 —— 当时 `test_i18n_pack.py` 的 10 项 FAIL 里 8 项是它，不是断言问题。压到 62,676 B 后 21/21 全过。

### 3.2 字数的成本不是 133.5 B/字

`cjk-fit.md` §1 的 133.5 B/字只是 **F_SM 一套**字形的成本。`mklang.py` 会把每个译文字符放进**所有启用的字号**（本轮 5 套），所以**每新增一个汉字 ≈ 1,000–1,300 B**（实测：66 字形时块 68,188 B，61 字形时 62,676 B —— 5 个字 = 5,512 B）。

### 3.3 最终数字

| 项 | 改前 | 改后 | 差 |
|---|---|---|---|
| zh 块 | 35,344 B | **62,676 B** | +27,332 B（+77.3%） |
| 文件 | 35,396 B | **62,728 B** | +27,332 B（余 2,808 B） |
| 字符串 | 13 / 766 | **16 / 766** | +3 条 help |
| 每套字形数 | 41 | **61** | +20 个汉字 |
| 非空字形包 | 4 套 | **5 套（+F_SM）** | F_MDB/F_XL 空（借用），F_S9L 仍禁用 |

为了压进 64 KiB，删掉了 5 个新字（自、底、部、则 等）—— 因此第 1 条用"语言跟随相机"而不是"自动跟随相机语言"，第 3 条略去"底部"。再长就会被 `g_textb_cfit` 截断，且截断用的 `…`（U+2026）不在包里，会画成 `?`。

---

## 4. 字形与包（`verify_glyphs.py` 实测）

```
F_XS    61 glyphs  blob   6243 B  pack total   7108 B  mismatches 0
F_SM    61 glyphs  blob   8350 B  pack total   9216 B  mismatches 0
F_MD    61 glyphs  blob  11466 B  pack total  12332 B  mismatches 0
F_MDB    0 glyphs  (upstream: borrows F_MD)          8 B
F_LG    61 glyphs  blob  17158 B  pack total  18024 B  mismatches 0
F_ROW   61 glyphs  blob  14667 B  pack total  15532 B  mismatches 0
F_XL     0 glyphs  (upstream: borrows F_LG)          8 B
F_S9L    0 glyphs  (disabled: this page never draws it)  8 B
```

- **F_SM：61 字形，blob 8,350 B，整包 9,216 B**（含 124 B cp 表 + 732 B 12 B/字形表）。
- 逐字形：**305 次比对（61×5），mismatches 0**；RLE 回编码 **305/305** 字节相同 `[O]`。
- 字形像素由独立 decoder 用 Noto Sans SC 重新光栅化后逐像素比对（`verify_glyphs.py`，不 import 生成代码）。

---

## 5. 验证（全部实跑，2026-12-06 23:3x）

| # | 命令 | 结果 |
|---|---|---|
| 1 | `python port/gx9/cjk/mklang.py out/cjk/NOVALANG.BIN` | `zh 16/766 strings block 62676 B glyph packs {F_XS/F_SM/F_MD/F_LG/F_ROW: 61}`；`1 languages, 62728 bytes` |
| 2 | `python port/gx9/cjk/verify_glyphs.py out/cjk/NOVALANG.BIN out/cjk/verify-glyphs.json` | **TOTAL 305, mismatches 0**；RLE 305/305；16/16 zh.txt 行一致 |
| 3 | `python port/gx9/nova_ui/test_i18n_pack.py` | **PASS (0 failures)**，21 项：load 成功（16 strings / 62,676 B，≤64 KiB）、3 条 tr 命中、F_ROW/F_SM/F_XS 有字形、F_S9L 无包返回 0、F_MDB 借用、无包全回英文 |
| 4 | `python port/gx9/novahold/test_novahold_zh_oracle.py` | **PASS**：`720x480 = 345,600 px identical; 720..863 untouched; 864+ untouched`；负控（无包）必须不匹配 → PASS |
| 5 | `sh port/gx9/novahold/build_novahold_zh.sh` | **PASS**：静态检查 + zh diff（中文包改变 **37,548 B** 像素）+ oracle（同上）+ REPAIR + idxflip；产物 196,412 B / sha256 `f2b4b915…` |
| 6 | `sh port/gx9/novahold/build_novahold.sh`（英文，因 ui.c 改动重建） | **PASS**：**124 checks, 0 failed**；产物 177,328 B / sha256 `08cad465…` |
| 7 | `sh port/gx9/nova_ui/build_ui_zh.sh`（ui.c 改动后重建 NOVAUI_ZH） | **PASS**：静态检查全过；产物 192,500 B / sha256 `fa5a5a93…` |

补充证据：

- `test_novahold_zh_diff.py`：中文包使画面变化 **37,548 B**（加 help 前 24,393 B；只有中文包但 help 英文时 28,551 B —— 差值正是帮助行）。
- `out/cjk/oracle-zh-help.png`：720×480 / 27,075 B / sha256 `afc02fa8…`；oracle 渲染，载荷逐像素相同。
- 3 条 help 的逐串检查（临时脚本，已删）：每条每个非 ASCII 字符都在对应字号包里；按 `ui_wrap` 逐字重放断行，3 条都恰好 2 行、无截断（见 §2 表）。
- `out/bench/card-*/NOVALANG.BIN` 未动：仍是 35,396 B / sha256 `fbefb33a…`（已知良好上机副本）。
- `repo/` 未改（近 3 小时无文件变更）。

---

## 6. 改了哪些文件

| 文件 | 性质 | 说明 |
|---|---|---|
| `port/gx9/cjk/mklang.py` | 授权改动 | `:78` 禁用列表从 `('F_SM','F_S9L')` 改为 `('F_S9L',)`；相邻注释同步（原文说 F_SM/F_LG 留英文，已过期） |
| `port/gx9/cjk/lang/zh.txt` | 授权改动 | `:45-58` 加 3 条帮助译文 + 预算/断行说明；头部注释改为"5 套字号都有包" |
| `out/cjk/NOVALANG.BIN` | 生成物 | 62,728 B / sha256 `760a3751…` |
| `out/cjk/verify-glyphs.json` | 生成物（证据） | 旧文件对应 4 套包时代的旧块，已按新包重建（305 对比） |
| `out/cjk/oracle-zh-help.png` | 新增（lead 要求） | 帮助区中文的像素证据 |
| `port/gx9/nova_ui/i18n_pack_host.c` | lead 授权 | `:127` 断言换成 F_S9L 无包；`:130` 新增 F_SM 有包必须非 0（只改期望，parser 逻辑未动） |
| `port/gx9/novahold/ui.c`、`port/gx9/nova_ui/ui.c` | lead 授权 | 补回上游 `ui.c:165` 的 `s = tr(s);` + `#include "i18n.h"` |
| `port/gx9/nova_ui/ui_oracle_zh.py` | lead 授权 | 给 `Page.wrap_c` 打补丁（先 tr 再 wrap），`ui_oracle.py` 未动 |
| `out/GX9LDR_NOVAHOLD.BIN`、`out/GX9LDR_NOVAHOLD_ZH.BIN`、`out/GX9LDR_NOVAUI_ZH.BIN` | 构建产物 | 因 ui.c 改动重建（后两者另有形状检查） |

---

## 7. 风险 / 未做

1. **真机未验证**（相机离线）：`out/cjk/oracle-zh-help.png` 是 PC oracle 渲染 + 载荷逐像素相同，但"真机屏幕上帮助行好不好看/有没有被面板裁掉"要 L3 重飞一次才能确认。上机需要：`out/GX9LDR_NOVAHOLD_ZH.BIN` + 新的 62,728 B `NOVALANG.BIN`（bench 里还是 35,396 B 旧包）。
2. **帮助区只有 188×2 行**：以后改文案超过两行，`g_textb_cfit` 会截断；截断的 `…`（U+2026）不在包里 → 画 `?`。要更长文案，先把 `…` 打进包或改断行规则。
3. **`make_zh.py` 会覆盖 `zh.txt`**：它是 zh.txt 的生成器，`GROUPS` 里没有 help 组；重跑 `python port/gx9/cjk/make_zh.py` 会丢掉这 3 条译文。本轮没改生成器（属逻辑），要在生成器里补 help 组才能持久化。
4. **`@name 简体中文` 的 4 个字**（简/体/中/文）也进 5 套包（约 4 KB）。当前静态页的语言名用 `ui.c` 的英文 `LANGS`，这 4 个字实际不画 —— 但它是上游 `can_draw()` 规则要求的（Language 行要能画本地语言名），**没动**。
5. **旧预览图过期**：`out/cjk/oracle-zh.png`、`out/cjk/preview-zh.png` 还是 4 套包时代的图；要刷新分别跑 `python port/gx9/nova_ui/ui_oracle_zh.py` / `python port/gx9/cjk/make_preview.py`。本轮只按要求产出了 `oracle-zh-help.png`。
6. **测试文案小瑕疵**：`test_novahold_zh_oracle.py:106` 的 ck 标签仍写 "strip == page background"，而期望已改为 "未动"（detail 行是对的）。属 lead 的测试文件，未改。
7. **条带填充 PANELW=0**（lead 已回退），与本轮无关；`build_novahold_zh.sh` 已按新期望跑过（720..863 未动）。

---

## 8. 复现

```bash
export PYTHONIOENCODING=utf-8
cd /d/deepseek-harness/default-workspace/nova-gx9
python port/gx9/cjk/mklang.py out/cjk/NOVALANG.BIN
python port/gx9/cjk/verify_glyphs.py out/cjk/NOVALANG.BIN out/cjk/verify-glyphs.json
python port/gx9/nova_ui/test_i18n_pack.py
python port/gx9/novahold/test_novahold_zh_oracle.py
sh port/gx9/novahold/build_novahold.sh
sh port/gx9/novahold/build_novahold_zh.sh
sh port/gx9/nova_ui/build_ui_zh.sh
python port/gx9/nova_ui/ui_oracle_zh.py          # 刷新 out/cjk/oracle-zh.png（可选）
```

---

## 9. 给 lead 的三句话摘要

1. **帮助文字已经是中文，并且证明进了像素**：3 条全在 F_SM 包里，`out/cjk/oracle-zh-help.png` 显示"语言跟随相机 / 无语言包时用英文"，载荷与该图 **345,600 px 0 差异**；块 62,676 B / 文件 62,728 B。
2. **真因不是字形包，是端口 `wrap_c` 漏了上游 `ui.c:165` 的 `s = tr(s);`** —— 不补这行，翻译永远进不了像素，而且载荷/oracle 会"两边一起英文"、测试照样 PASS；已按上游补回一行（+include），oracle 模型同步。
3. **真上限是 `LANG_MAX` 64 KiB 不是 75,840 B**（第一版 68,188 B 直接 load 失败），现在余 2,808 B；语言层 21/21、字形 305/305、英文 NOVAHOLD 124 项、中文 NOVAHOLD + NOVAUI_ZH 全 PASS，bench 旧包未动，真机待 L3 复飞。
