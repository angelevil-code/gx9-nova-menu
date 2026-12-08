# T141 · 中日文字形集（zh 语言包）— `cjk-pack`

**结论（一页）**

| 项 | 结果 |
|---|---|
| 生成 | **166** 条字符串（Interface 页 + 常用菜单词），**320** 个不同 CJK 字符（318 个来自译文 + `@name 简体中文` 新增的“简/体”），6 个非空字形包 × 320 = **1,920** 个字形 |
| 文件 | `out/cjk/NOVALANG.BIN` = **436,436 B**；其中 zh 块 **436,384 B**（文本表 2,945 B，字形 blob 405,144 B） `[O] 实测` |
| 逐字形验证 | 独立 decoder 重解 1,920 个字形，与 PIL 直接光栅化逐像素比对：**1,920 / 1,920 全等，差异 0**；RLE 重编码也 **1,920 / 1,920** 字节相同 `[O]` |
| 预览 | `out/cjk/preview-zh.png`（720×620）：Interface 页 5 行 + 字形抽样条，全部由 BIN 里的 4-bit 字形绘制 `[O]` |
| 可安装性 | **还不够**：当前 GX9 payload 的语言 arena = **75,840 B**，zh 块是它的 **5.75 倍**；`i18n.c` 的 `size > al` 检查会拒绝加载并回退英文（`build/gx9/tree/src/i18n.c:87`） `[O] 实测` |
| 边界 | `repo/` 未改：391 个文件 sha256 全等（`.repo-sha256-before.txt`）；只写了 `port/gx9/cjk/`、`out/cjk/`、本报告 `[O]` |

> 一句话：**字形管线已经证明对了（0 差异），但 6 套 4-bit 字形包对 GX9 的 74 KB 语言 arena 来说大了一个数量级**；这不是编码错误，是 CJK 位图与现有 RAM 预算的结构性冲突（§5.3）。

---

## §0 只读与写域

- `repo/` 前后逐文件 sha256 对比：391 个文件全等，快照 `port/gx9/cjk/.repo-sha256-before.txt`。回归测试时 `import` 上游 `fontlib.py` 自动生成的 `repo/developer/gen/__pycache__/fontlib.cpython-314.pyc` **已删除**，最终哈希清单里没有它。
- 未改 `_todo.json`、`CURRENT.md`、任何既有 `reports/*.md`；本报告是唯一新增的 report。
- 写域：`port/gx9/cjk/`、`out/cjk/`、`reports/cjk-pack.md`。

## §1 回退链改动与字号/基线规则

### 1.1 改了哪一层

上游链（`repo/developer/gen/fontlib.py:38-48`）：**Barlow → Noto Sans（x-height 缩放）→ Symbols2**。本包在**Barlow 之后、Noto 之前**插入 CJK 分流（`port/gx9/cjk/fontlib.py:82`）：

```
Barlow 有自己的字形（has_glyph）      -> Barlow
字符落在 CJK 范围                    -> Noto Sans SC，nominal size，基线对齐 Barlow
其余且 Barlow 没有                    -> Noto Sans（sz = size*xb/xn）
Noto 仍没有                          -> Symbols2
```

**为什么在 Noto 之前**：`[O]` 这台机器没有 `/usr/share/fonts/noto/NotoSans-Medium.ttf`，若先走 Noto 会直接在 `ImageFont.truetype` 抛错；而且 Noto Sans（拉丁）本来就没有 CJK 字形，先试一次纯属浪费。**为什么用字符范围而不是 `has_glyph`**：`[O]` CJK Unified + Ext A + 标点/全角共 2 万多码位，逐字探测要渲染/比较 bitmap，慢且会把 `.notdef` 方框误当字形；范围判据是 O(1)（`port/gx9/cjk/fontlib.py:14`）。范围：`4E00–9FFF`、`3400–4DBF`、`3000–303F`、`FF00–FFEF`，另把 `20000–2FA1F` 也路由到 CJK 字体（没有字形就报错，不会掉进 Noto 路径）。

### 1.2 字体路径与失败方式

- `NOVA_CJK_FONT` 优先，默认 `C:\Windows\Fonts\Noto Sans SC (TrueType).otf`（`port/gx9/cjk/fontlib.py:12,19`）。
- 路径不存在 → `RuntimeError: CJK font not found: ...` 并终止构建，不产出空包。`[O]` 负测：`NOVA_CJK_FONT=/nonexistent/noto.otf python mklang.py out/cjk/_neg.bin` → 抛错，且 `out/cjk/_neg.bin` 不存在。
- 字符不在字体 cmap → `RuntimeError: CJK font ... has no glyph for U+XXXX ...`（`fontlib.py:75`）。`[O]` 负测：U+4DB6 `䶶`（Ext A 内的空位）触发该错误。
- cmap 用 `fontTools` 读一次并缓存（`fontlib.py:58-72`）；没有 fontTools 的机器退回 PIL `.notdef` 比较。**不会静默写 `w=0` 的假字形**。

### 1.3 字号与基线规则（选择依据 + 实测）

规则：**CJK 保持设计字号 `size` 不缩放；基线用 `yo = Barlow ascent − CJK ascent` 对齐**（`fontlib.py:92-95`）。advance 仍走 `adv16 = round(f.getlength(ch)*16)`（1/16 px），CJK 全角 advance 正好 = `size*16`。

| 字体 | size | Barlow asc | CJK asc | yo | 汉字字身框高（311 字，min/中位/max） | Barlow x-height | Barlow cap |
|---|---|---|---|---|---|---|---|
| F_XS | 13 | 13 | 16 | −3 | 6 / 13 / 15 px（0.46–1.15 em） | 7 (0.54 em) | 9 (0.69 em) |
| F_SM | 16 | 16 | 19 | −3 | 7 / 16 / 17 | 8 (0.50) | 11 (0.69) |
| F_MD | 20 | 20 | 24 | −4 | 9 / 20 / 20（1.00 em） | 10 (0.50) | 14 (0.70) |
| F_LG | 27 | 27 | 32 | −5 | 12 / 27 / 27 | 14 (0.52) | 19 (0.70) |
| F_ROW | 24 | 24 | 28 | −4 | 10 / 24 / 24 | 13 (0.54) | 18 (0.75) |
| F_S9L | 30 | — | 35 | 0（S9 4× 管线原样） | — | — | — |

> F_S9L 走 §1.4 的 4× 管线，不套用 `barlow_face()` 的 `yo`；表中 F_S9L 行只是名义 30 px 的度量，供对照。

理由：`[O]` 311 个汉字的字身框高度**中位数 1.00 em、最大 1.00 em**（简单字如“一/二”只有 0.42–0.46 em）。若照 Noto 分支按 x-height 缩放，CJK 会变成 ~0.50–0.54 em，比拉丁小写还小；按 cap height 对齐也只有 0.69–0.75 em。CJK 排版惯例是**字身框 ≈ 1 em**（汉字与假名按全角方格设计），所以不缩放。基线实测：F_ROW 24 px 时 `yo=-4`，汉字顶部在行顶下 3–19 px，底部最大 29 px，不超过 Barlow 的 24+5=29 px 行框；F_SM/MD 的底部也正好落在 ascent+descent 上。**“字身框高 ≈ size、基线取 Barlow ascent”** 就是本包采用并可复算的规则。

### 1.4 F_S9L（S9 大字体）也必须分流

上游 `S9L = ('F_S9L', NOTO, 30, 1.0, 16)`（`repo/developer/gen/fontlib.py:102`）在 Windows 上指向不存在的 Noto 路径，`s9_glyph()` 一进入就 `truetype` 失败。本包在 `s9_glyph()` 里对 CJK 先分流：用 Noto Sans SC 的 **4 倍尺寸渲染 + LANCZOS 下采样**，保留 S9 的 `xscale/track16` 管线（`port/gx9/cjk/fontlib.py:137-160`）；advance 仍是 `round(len/4*xscale*16)+track16`，实测 30 px + 1 px tracking = **496/16 = 31 px**。非 CJK 分支与上游逐行等价。

### 1.5 不回归的证明

- `[O]` 本地 copy vs 上游 `repo/developer/gen/fontlib.py`：191 个字符 × 7 个 Barlow 字体 = 1,337 次尝试，其中 **1,274 个字形**逐字段比对 **0 差异**；63 个跳过的是 `←↑→↓▲▶▼◀✓`（9 字符 × 7 字体），上游在这台机器上会去找缺失的 `/usr/share/fonts/noto/NotoSansSymbols2-Regular.ttf`，属于**上游原有路径**，本包没有改变。
- `[O]` `mklang.py` 的 `LANGS` 只追加 `zh`（`port/gx9/cjk/mklang.py:20`），`MOD` 改成本目录（`:18`），其余构建/排序/输出逻辑未动。

## §2 `lang/zh.txt` 覆盖范围与翻译原则

`[O]` 166 条，按来源分组（`port/gx9/cjk/make_zh.py` 里的 GROUPS）：

| 组 | 条数 | 说明 |
|---|---|---|
| Interface 页（`pages.c:227-235`） | 17 | Language / Menu style / S9 menu guide line / S9 selection colour / Accent colour + 说明文字 |
| 选项值（`pages.c:214-235`） | 7 | OFF/ON/Stock/S9 colours/Lumix yellow/Yellow (S9)/Amber |
| 页标题/设置页名（`pages.c:262-276`） | 13 | Video / Exposure / Focus / Overlays / Interface / Tools / About / Firmware / Shutter count / NOVA settings … |
| 常用菜单词 | 18 | On/Off/Delete/Cancel/Back/Select/Change/Load/Done/Add/Sorting/Reset/Display/Playback/Setup/Yes, go ahead/This cannot be undone./Auto save + reload |
| Lumix S9 菜单标签（`s9menu.c:303-396`） | 23 | Image Quality / Image Format / Focus/Shutter / Setting / Playback Mode / My Menu … |
| 相机菜单名（`s9names.inc`） | 88 | Card Format / Metering Mode / ISO Sensitivity / Photo Style / Shutter AF / Rec. File Format … |

**英文原文逐字一致的做法**：`make_zh.py` 不是手写 en 行，而是拿**本地复制的 `lang/en.txt`** 做解析——先精确匹配，再允许唯一子串匹配，匹配不到/多义就退出；重复 key 也退出。因此生成的 `zh.txt` 里英文行与上游 766 条源串逐字节相同，FNV-1a id 不会算错。`[O]` 构建报告 `STALE` 为 0；验证器再独立算一遍 id，确认 **166/166** 条 zh 译文都在 BIN 文本表里且内容一致。

**原则**：用相机/松下的既有中文术语（照片风格、常时预览、水平仪、拨盘设置、AF/AE 锁定保持、格式化存储卡…）；数字、单位、键名（MENU、DISP.、Fn、SET）、品牌（NOVA、Lumix、S9、Leica）与型号保持原样；**不做机翻式长句**；没把握的加 `=? `（本包 1 条：`=? 精确定点 AF 设置`，`lang/zh.txt:295`）。`@status partial` 符合上游 README 的 “labels / choices / titles only” 定义（`repo/developer/lang/README.txt:11-13`）。

**请求词表核对**（字符级，`[O]` 实测）：

| 词 | 覆盖 | 词 | 覆盖 |
|---|---|---|---|
| 设置 曝光 对焦 白平衡 快门 | ✅ | 感光度 测光 画质 格式 存储 | ✅ |
| 回放 删除 确认 取消 返回 选择 更改 自动 开 关 | ✅ | **光圈** | ❌ `en.txt` 无 aperture 源串 |
| **手动** | ❌ `en.txt` 只有 “S9 manual art” 一处 manual | | |

“光圈/手动”不是漏翻：`[O]` `grep -i "aperture\|manual" repo/developer/lang/en.txt` 只命中 `pages.c:528` 的 “S9 manual art”。mklang 的 id 是英文原文哈希，**凭空加词只会成为 STALE 被丢弃**，所以按“宁少宁准”不造串。`白平衡` 通过胶片白平衡说明条覆盖（`Apply each film's characteristic white balance shift...`）。

> 计数备注：`en.txt` 文件头写 “767 strings”，但实际非注释行是 **766**（`[O]` 逐行计数，无重复行）；mklang 报 166/766，是文件头文案与内容的 1 条偏差，与本任务无关。

## §3 逐字形验证（核心）

### 3.1 方法

`port/gx9/cjk/verify_glyphs.py` **不 import mklang/fontlib 的生成代码**，自己实现：

1. 解析 `NLNG` 目录（`code[4], off, size, name[32]`）和 `LBLK` 块（`nstr, npacks, textbytes` + id 表 + 文本池 + 各字体包）。结构与 `repo/developer/gen/mklang.py:8-14` 一致。
2. 每个包：`u32 n, u32 blobbytes` → `u16 cp[n]`（4 对齐）→ `glyph[n]`（12 B `<IbbBBHxx`）→ blob（4 对齐）。`[O]` `n=320`，cp 升序无重复。
3. 按 `gfx.c` 的 RLE 规则解码：`0x00-0x7F = (count-1)<<4 | value`（1..8 个相同非零值），`0x80|(count-1)` = 1..128 个 0（`repo/developer/src/gfx.c:148`）。**每个字形再编码回去，和 BIN 里的字节逐字节比**。
4. 独立用 PIL 重画：Barlow 包按 `size` 直接渲染，CJK 字用 Noto Sans SC 的 nominal size + `yo = Barlow ascent − CJK ascent`；F_S9L 包按 4× → LANCZOS 管线。量化统一 `round(p*15/255)`，比较 **(coverage, bx, by, w, h, adv16)** 六个字段。任何差异都打印 U+ 与字段，并以 exit 1 结束。

### 3.2 结果

| 字体包 | 字形数 | blob | 差异 |
|---|---|---|---|
| F_XS | 320 | 31,980 B | 0 |
| F_SM | 320 | 42,716 B | 0 |
| F_MD | 320 | 58,688 B | 0 |
| F_MDB | 0（上游策略：回退 F_MD） | 0 | — |
| F_LG | 320 | 88,178 B | 0 |
| F_ROW | 320 | 75,152 B | 0 |
| F_XL | 0（上游策略：回退 F_LG） | 0 | — |
| F_S9L | 320 | 108,430 B | 0 |
| **合计** | **1,920** | **405,144 B** | **0** |

`[O]` **TOTAL glyph comparisons 1920, mismatches 0 → ALL EQUAL**；RLE round-trip 1920/1920。抽样字符 49 个（含“设置语言界面菜单样式强调色开关删除取消…白平衡快门画质”），每个在 6 个非空包里都比过，全部相等。下表列 20 个（w×h，单位 px）：

| 字 | F_ROW 24 | F_S9L 30 | 字 | F_ROW 24 | F_S9L 30 |
|---|---|---|---|---|---|
| 设 | 24×24 | 29×28 | 置 | 24×22 | 29×27 |
| 语 | 24×23 | 29×28 | 言 | 24×24 | 28×29 |
| 界 | 24×23 | 30×28 | 面 | 24×22 | 28×27 |
| 菜 | 24×24 | 30×29 | 单 | 24×24 | 28×29 |
| 样 | 24×24 | 30×29 | 式 | 24×23 | 30×29 |
| 强 | 24×22 | 30×27 | 调 | 24×23 | 29×28 |
| 色 | 24×23 | 30×28 | 开 | 24×22 | 30×27 |
| 关 | 24×24 | 30×29 | 删 | 24×23 | 30×28 |
| 除 | 24×24 | 30×29 | 取 | 24×22 | 29×27 |
| 消 | 24×24 | 30×29 | 返 | 24×22 | 30×27 |

advance 对 6 个包是常量：F_XS 208、F_SM 256、F_MD 320、F_LG 432、F_ROW 384、F_S9L 496（1/16 px），即 13/16/20/27/24/31 px——CJK 全角步进与设计字号一致，S9 多 1 px tracking。

### 3.3 负测

- 字体缺失：`NOVA_CJK_FONT=/nonexistent/noto.otf` → `RuntimeError`，无输出文件（§1.2）。
- 字形缺失：U+4DB6 `䶶` → `RuntimeError: CJK font ... has no glyph for U+4DB6`。
- 字体文件/版权信息：`fontTools` 读 `name` 表，版权 `© 2014-2020 Adobe (http://www.adobe.com/)`，font version 2.002，30900 glyphs。

## §4 预览 PNG

`out/cjk/preview-zh.png`（720×620，`make_preview.py`）**不是用 PIL 直接排版**：CJK 像素来自 `NOVALANG.BIN` 的 zh 包，按 `gfx.c` 的 `text16()` 规则走（pen 以 1/16 px 累加，字形画在 `((pen+8)>>4)+bx, ytop+by`，颜色按 `coverage*17` 混合）；ASCII 来自 resident Barlow，和真机上 `cp < 0x100` 走字体资产的行为一致。画面含：

- 标题“界面” + 英文副题；
- Interface 页 5 行：语言=简体中文（`@name` 的字形，证明 Language 行能画自己的名字）、菜单样式=Lumix S9、S9 菜单辅助线=开（黄色高亮）、S9 选中颜色=黄色、强调色=黄色；
- 每行下面 1–2 行 16 px 说明文字（来自 `zh.txt` 的译文，中文断行）；
- 底部“预览：zh 中文”字形抽样条（从 BIN 解码的 24 px 字形）+ 统计行。

人眼可见：汉字笔画、全角标点、黄色开关值、16 px 小字都正常；`简体中文` 四字完整。文件 53,068 B，sha256 `8e671e3d…ae336d`。

## §5 接到真机还差什么

### 5.1 `repo/` 里要改哪几处

| 文件 | 改动 | 依据 |
|---|---|---|
| `repo/developer/gen/fontlib.py` | 合入本包 `fontlib.py` 的 CJK 分支（`is_cjk` / `cjk_font_path` / `cjk_face` / `barlow_face` / `s9_glyph`）；`CJK_FONT_DEFAULT` 改成构建机的 Noto Sans SC 路径或用 `NOVA_CJK_FONT` | `port/gx9/cjk/fontlib.py:12-160` |
| `repo/developer/gen/mklang.py` | `LANGS` 末尾加 `'zh'`；`chars` 并入 `@name` 的字符（否则 Language 行的“简体中文”不在 F_ROW 包里，`can_draw()` 会把名字退回英文 “Chinese”） | `port/gx9/cjk/mklang.py:20,64`；`repo/developer/src/i18n.c:118` |
| `repo/developer/lang/zh.txt` | 新增本包 `lang/zh.txt`（166 条） | `port/gx9/cjk/lang/zh.txt` |
| `repo/developer/src/i18n.c` | `LANGS[]` 追加 `{"zh","简体中文","Chinese"}`（索引 20）；`CAM[6]=CAM[7]=20`，让相机语言=中文时 Auto 选到 zh | `repo/developer/src/i18n.c:19,27` |
| `repo/developer/src/i18n.h` | `NOVA_LANG_MAX` 19 → 20 | `repo/developer/src/i18n.h:5` |
| `repo/developer/lang/README.txt`、`repo/docs/languages.md` | 删掉/改写 “Chinese … out of scope”“NOVA uses English for Chinese” | `repo/developer/lang/README.txt:36-37`、`repo/docs/languages.md:21` |
| `build/gx9/tree/src/i18n.c` + `port/gx9/patches/` | 若走 GX9 树而不是直接改 repo，要在补丁里加同样的 LANGS/CAM 改动（`build/gx9/tree` 是 rewrite 产物，直接改会被下次重建覆盖） | `port/gx9/patches/` |

### 5.2 载荷侧 i18n 如何加载 `NOVALANG.BIN`

`[O]` 机制已经存在，不需要新写渲染器：

1. `NOVALANG.BIN` 放卡根（`a:\NOVALANG.BIN`，`repo/developer/src/i18n.c:63`）。启动后 `i18n_init()/i18n_tick()` 按 `cfg.lang`（0=跟相机）或相机语言字节（`nm_language()`，`CAM[28]`）决定目标语言（`i18n.c:101,103`）。
2. `load(li)` 用 `p_fopen/p_fread/p_fseek` 读 `NLNG` 头 + 44 B 目录项，按 `code` 找到块，把**整块**读进 `arena()` 指向的空闲 RAM（`i18n.c:75-100`），再解析 `LBLK` 的 id 表、文本池和 8 个字形包；`size > arena` 直接失败（`r=-4`），`i18n_tick()` 只弹一条提示，**界面保持英文**（`i18n.c:103-109`）。
3. 绘制时 `tr()` 用英文原文的 FNV-1a 查 id（`i18n.c:39-47`），`i18n_glyph()` 用 `cp` 在对应字体的包里二分（`i18n.c:49-60`）；`cp<0x100` 永远走 resident 字体，所以 ASCII/数字/西文标点不进包。F_MDB/F_XL 没包时分别回退 F_MD/F_LG（`i18n.c:52-53`）。
4. `can_draw()` 只查 **F_ROW** 包（`i18n.c:113-118`），用于 Language 行的本地语言名——这就是 §5.1 里必须把 `@name` 字符打进包的原因。

### 5.3 真正的阻塞：RAM（必须显式处理，不能静默）

`[O]` 实测/计算：

- GX9 树的 arena 上界 `I18N_ARENA_END = 0x00b1d800`（`build/gx9/tree/src/i18n.c:66`，`port/gx9/patches/31-unhook-gx9.patch` 把 GX80 的 `0x90a800` 换成了它）。
- release 构建 `_end = 0x00b0afac`（`build/gx9-rewrite-build.log:21`）→ 对齐后 `0xb0afc0`，**arena = 0xb1d800 − 0xb0afc0 = 0x12840 = 75,840 B**。
- zh 块 **436,384 B** = arena 的 **5.75 倍**；`i18n.c` 的 `size > al` 会拒绝（`build/gx9/tree/src/i18n.c:87`）→ 真机上选中文仍然显示英文。
- 连 PC 模拟器也不行：`sim_arena = 160 KiB`（`build/gx9/tree/src/i18n.c:73`），436 KB 同样超。
- **[D] 推算**：连“只做 Interface 一页”也放不下——该页 17 条字符串就有 **145 个不同汉字**（`[O]` 统计），按本包 6 个字体 ≈ 1,363 B/字 ≈ **198 KB**，仍是 arena 的 2.6 倍。按当前 4-bit RLE 全六字体，arena 最多容纳约 **52 个不同汉字**（(75,840−约4.5 KB 固定开销)/约1,364 B/字 ≈ 52），连一页标题+说明都不够。

可行方向（按代价从低到高）：

1. **先测量真机 arena**：`_end` 与 journal 地址在 GX9 上要现场确认（相机当前离线，`[I]`）；但即便把 arena 推到 slot_end `0xB33000`，也只能多出 **88,064 B**（`0xB33000−0xB1D800`，且被 journal/fwdisp stub 占掉），总量 ~160 KB，仍 < 436 KB。
2. **按需加载/分包**：i18n.c 目前一次读整块；可改成只读当前屏幕用的字体包，或按 `F_x` 分文件/分段映射（需要改 `load()` 与 `i18n_glyph()` 的存储布局），这是最现实的软件方案。
3. **改字形编码**：`[O]` 用本包数据重编码估算，量化到 3 级（0/8/15）可省到 70%，1-bit 可省到 44%（192,827 B）——**仍远超 75,840 B**；要靠编码解决必须同时大幅减字或改解码器/换格式。
4. **减字体数**：F_MDB→F_MD、F_XL→F_LG 的回退已有；但 F_XS/F_SM/F_MD/F_LG/F_ROW/F_S9L 各自都要包，去掉任何一套都会有屏幕出方框。
5. **临时验证路径**：先把 `sim_arena` 或 payload arena 调大只做 PC 模拟器验证，**不要**在没有实测的情况下改真机内存上界。

### 5.4 许可

`out/cjk/OFL-NotoSansSC.txt`：Noto Sans SC 2.002，版权 `© 2014-2020 Adobe (http://www.adobe.com/)`，Noto 商标归 Google；正文是 SIL OFL 1.1 全文（与 `repo/developer/gen/fonts/OFL.txt` 的正文逐字节相同，只换了版权行/来源说明）。**分发 NOVALANG.BIN 时必须带上这个文件**（OFL 要求版权声明+许可随 Font Software/derivative 分发）；Barlow 仍用 `port/gx9/cjk/fonts/OFL.txt`。

### 5.5 上机前 checklist

- [ ] 合入 §5.1 的 7 处改动（或对应 GX9 补丁），构建 `NOVALANG.BIN`。
- [ ] 先解决 §5.3 的 arena/分包，至少让 `load()` 返回 0（`i18n_stats[0]` 增加、`i18n_last_error=0`）。
- [ ] 卡根放 `NOVALANG.BIN` + `OFL-NotoSansSC.txt`；Language 选“简体中文”，确认 Auto 跟相机中文也能选中。
- [ ] 真机看三处：Interface 页 5 行、S9 菜单标签、相机菜单名；重点看 13 px（F_XS）和 30 px（F_S9L）是否有截断/方框。
- [ ] 相机不在线，以上上机项全部未做 `[I]`。

## §6 复现与产物

```bash
export PYTHONIOENCODING=utf-8
cd /d/deepseek-harness/default-workspace/nova-gx9
python port/gx9/cjk/make_zh.py
python port/gx9/cjk/mklang.py out/cjk/NOVALANG.BIN
python port/gx9/cjk/verify_glyphs.py out/cjk/NOVALANG.BIN out/cjk/verify-glyphs.json
python port/gx9/cjk/make_preview.py
```

| 产物 | 大小 | sha256 |
|---|---|---|
| `out/cjk/NOVALANG.BIN` | 436,436 B | `fb027458…76fa2e4b` |
| `out/cjk/preview-zh.png` | 53,068 B | `8e671e3d…ae336d` |
| `out/cjk/verify-glyphs.json` | 1,256 B | `8bbe3189…482f2119` |
| `out/cjk/OFL-NotoSansSC.txt` | 5,389 B | `30a77450…a8bf862d` |
| `port/gx9/cjk/lang/zh.txt` | 7,030 B | `91159223…71c53da` |

构建报告（mklang 原样输出）：`zh 简体中文 partial 166 / 766 strings (21%) block 436384 B glyph packs {'F_XS': 320, 'F_SM': 320, 'F_MD': 320, 'F_LG': 320, 'F_ROW': 320, 'F_S9L': 320} uncertain 1`。
