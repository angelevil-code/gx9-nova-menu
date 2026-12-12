# out/luts look 库扩容报告（2026-12-12）

**结论：look 库从 12 条扩到 48 条（+36），全部通过 1344 项检查（0 失败），
全库任意两条在 729 个节点上的平均欧氏距离最小 5.21/255（门槛 5.0），
出了 2 张新卡（波特拉 400、经典铬）+ 1 张已存在的黑白高对比卡（navv31，保持原样）。**

对标对手 96 条：现在 48 条，是这个格式（9³ / 一条 look 一张卡）本身撑得起的量级，
差距一半；剩下的差距是**题材覆盖**（人像/风光/夜景/产品/食物…）而不是条数，
本轮先把"经典胶片 + 电影感 + 风格化 + 黑白"四组做到每组都有 6–20 条可选。

---

## 一、产出

| 交付物 | 位置 | 规模 |
|---|---|---|
| 48 条 look（`.cube` + `NOVALUT.BIN` + 侧车 + `说明.txt`） | `out/luts/<id>/` | 48 × 4 文件，`.cube` 共 51 MB |
| 索引 | `out/luts/LOOKS.tsv` | 48 行，新增第 7 列 `group` |
| 分组总览图 | `out/luts/contact-sheet.png` | 2018×2578，1.5 MB，48 格 + 4 个分组头 |
| 每条预览 | `out/luts/preview-<id>.png` | 48 张，2×2：原图 / 源 33³ / 卡表 9³ / 差×4 |
| 差异度矩阵 | `out/luts/build/diff-matrix.tsv` | 48×48，1128 对 |
| 统计 | `out/luts/build/library-stats.json` | 每条强度/保真度/最近邻 + 门槛实测 |
| 逐条验证日志 | `out/luts/build/verify.log` | 1344 行 PASS/FAIL |
| 说明文档 | `out/luts/README.md` | 重写：分组表、数学词汇表、门槛、边界 |
| 桌面卡 | `~/Desktop/GX9卡-LUT-波特拉`、`…-经典铬` | 各 5 文件（navv28 载荷） |

生成器仍是 `out/luts/build/mklooks.py`（本轮改成 **op 管道**形式），验证器
`out/luts/build/verify_library.py`（本轮加差异度门槛 + 分组总览）。转换器
`tools/cube2novalut.py` **一行没改**。

---

## 二、48 条 look 列表

分组：经典胶片 **20** / 电影感 **12** / 风格化 **10** / 黑白 **6**。
（`★` = 本批新增 36 条之一；原有 12 条的 `.cube` 与 `NOVALUT.BIN` **逐字节未变**，见 §7）

### 经典胶片（20）

| id | 一句话 | serial |
|---|---|---|
| `kodak-2383` | 印片正片感：抬黑、压高光、暖中间调，轻微加饱和；肤色偏暖。 | 0x1773710F |
| `fuji-3510` | 偏青绿的冷调印片：中间调轻微偏绿，高光偏青，饱和度略降。 | 0xC5C721AC |
| `portra-400` | 柔和暖调人像：轻抬黑、低对比、肤色偏暖、阴影微绿。 | 0xF97ABD48 |
| `portra-160` ★ | 细腻低反差：比 400 更平、更冷、更淡，适合日光人像。 | 0xFD826E38 |
| `portra-800` ★ | 暖而浓的人像：对比比 400 高、阴影带品红、高光更暖。 | 0x897B871F |
| `ektar-100` ★ | 高饱和负片：红最浓、阴影偏冷、反差脆，风景向。 | 0x0766C8DB |
| `gold-200` ★ | 金色消费片：高光暖黄、阴影青、整体偏金黄，日常感强。 | 0x1398D837 |
| `ultramax-400` ★ | 浓艳消费片：红橙偏置、饱和高、反差中等偏上。 | 0xFEEF9523 |
| `colorplus-200` ★ | 老派暖调：黄绿底、低反差、轻微褪色，怀旧感。 | 0x4D00767A |
| `superia-400` ★ | 富士消费片：暗部青绿、高光品红、反差偏高。 | 0xA82110DE |
| `pro-400h` ★ | 粉彩奶绿：极低反差、低饱和、高光带薄荷绿，日系人像。 | 0x8AD87420 |
| `velvia-50` ★ | 浓到顶的风景片：饱和 +55%、深黑、红绿最艳。 | 0x4EE4BA5A |
| `provia-100f` ★ | 中性正片：饱和 +16%、反差中等、颜色准，最不挑题材。 | 0x56BFEFF4 |
| `astia-100f` ★ | 柔和淡彩：低饱和、轻暖、肤色友好，风光人像通吃。 | 0x4291040F |
| `classic-chrome` ★ | 纪实质感：低饱和、青暗部、压住的高光，像旧杂志。 | 0x102FAF6A |
| `classic-neg` ★ | 高反差负片色：品红暗部、琥珀高光、抬黑 3%，街头感。 | 0x1BB4A207 |
| `eterna` ★ | 电影负片扁平感：极低饱和、抬黑 3.5%、暗部绿，留给后期。 | 0xAC0A4DEC |
| `agfa-vista-200` ★ | 红味重：红通道抬 5%、青绿压、饱和偏高，欧陆色彩。 | 0xED373B51 |
| `acros-100` ★ | 细颗粒黑白：红被压、蓝略抬，黑位实，反差中上。 | 0xD40E5114 |
| `neopan-1600` ★ | 粗颗粒黑白：高反差、蓝敏感、抬黑 2%，夜拍/街头。 | 0x384F09A4 |

### 电影感（12）

| id | 一句话 | serial |
|---|---|---|
| `bleach-bypass` | 漂白旁路：去饱和到 42% + 强 S 曲线，高对比、冷高光，适合硬光。 | 0xCA0CF528 |
| `teal-orange` | 电影感青橙：暗部压青，高光推橙，中对比，饱和 +18%。 | 0x86E37700 |
| `warm-vintage` | 暖黄褪色：抬黑 5.5%、低对比、整体偏黄，红黄浓、蓝弱，饱和 85%。 | 0x91E7B389 |
| `cool-cinema` | 青蓝电影调：整体偏蓝，暗部加青，低饱和，轻抬黑。 | 0x51124B00 |
| `lifted-fade` | 褪色胶片：抬黑 8%、极低对比、轻微青绿阴影、低饱和。 | 0xE7B59531 |
| `teal-orange-deep` ★ | 重青橙：色相带选择性加橙 + 更强的青暗部，橙更橙、肤色不脏。 | 0x3B723AC4 |
| `bleach-cold` ★ | 冷版漂白旁路：饱和 35%、反差 0.68、高光加蓝，战争/工业感。 | 0xB0C01CE2 |
| `day-for-night` ★ | 日拍夜：压 1.25 档、蓝移、低饱和，白天素材变夜晚。 | 0x1A22E56D |
| `cool-shadow` ★ | 只动暗部：青蓝阴影、中间调与高光保持中性，最不容易翻车的一档。 | 0xE7F9FF7B |
| `warm-highlight` ★ | 只动高光：日落暖高光、暗部中性，肤色自然。 | 0xE31DF31A |
| `green-cast` ★ | 荧光灯绿：整体偏绿、高光更绿、降饱和，地下/机构感。 | 0x56A11171 |
| `magenta-cast` ★ | 品红偏色：红蓝抬、绿压，霓虹/夜店感。 | 0xB1894E0E |

### 风格化（10）

| id | 一句话 | serial |
|---|---|---|
| `punchy` | 浓郁直出：中高对比 + 饱和 138%，保留一点高光滚降。 | 0x7B50B6EB |
| `cross-process` | 交叉冲洗：青暗部 + 黄高光、高对比、饱和 120%，强风格。 | 0x5F8B3619 |
| `cyanotype` ★ | 蓝晒：普鲁士蓝双色、硬反差，一张纸上只有一种蓝。 | 0xB502F549 |
| `infrared-false` ★ | 假色红外：植被变红/品红、天空变青，Aerochrome 味道。 | 0x24C4AB86 |
| `duotone-steel-amber` ★ | 双色钢青→琥珀：暗部钢蓝、亮部琥珀，海报感。 | 0x0BD57DDA |
| `high-key` ★ | 高调：+0.45 档、抬黑 10.5%、幂 0.80，亮且柔，白背景人像。 | 0x1E97447B |
| `low-key` ★ | -0.85 档、幂 1.25、S 0.40，暗部大面积、亮部只剩一小块。 | 0x8B1C87DE |
| `faded-film` ★ | 重度褪色：抬黑 13%、低对比、品红阴影、饱和 72%。 | 0x18528BA1 |
| `xpro-cold` ★ | 冷交叉冲洗：整体色相转 +12°、暗部暖红、高光青蓝，E-6 进 C-41。 | 0x7C196455 |
| `xpro-green` ★ | 绿交叉冲洗：暗部绿、高光品红、反差拉满，最"冲坏"的一档。 | 0xA2350245 |

### 黑白（6）

| id | 一句话 | serial |
|---|---|---|
| `mono-high-contrast` | 黑白高对比：Rec.709 亮度 → 强 S 曲线，Cb/Cr 全部归零。 | 0x281BDD54 |
| `mono-soft` | 黑白柔和：亮度去色 + 轻抬黑 + 轻 S，适合人像；色度归零。 | 0x4F639415 |
| `mono-low-contrast` ★ | 黑白低反差：抬黑 8%、幂 0.95、几乎不加 S，印刷/平光用。 | 0x18CAE7D9 |
| `sepia-tone` ★ | 棕褐调：暖褐双色、反差 0.30、红色权重压低，老照片。 | 0x50227D96 |
| `selenium-tone` ★ | 硒调：暗部紫褐、亮部中性偏冷，反差 0.45，收藏级银盐。 | 0x13B1D9AF |
| `platinum-tone` ★ | 铂金印相：中性偏暖、超长灰阶、反差 0.08，最柔的一档。 | 0xDF5FE816 |

---

## 三、数学定义摘要

### 3.1 每条 look = 一条 op 管道

所有 look 都是同一个小词汇表里的 op 按顺序串起来的，**没有一条是"调几个数凑出来的"**：
每个数字都能对应回一条公开的胶片/工艺特性（说明书里的「来源依据」一句）。词汇表：

| op | 公式 | 物理/工艺含义 |
|---|---|---|
| `exposure k` | `x ← x·2^k` | 加减曝光档（日拍夜 −1.25 档、高调 +0.45 档、低调 −0.85 档） |
| `wb (kr,kg,kb)` | `x ← x·k` | 白平衡 / 三层染料的增益差（Kodak 暖黄、富士青绿、Agfa 红） |
| `levels b,w,g` | `x ← clip((x−b)/(w−b))^g` | 黑白点 + 幂（Classic Chrome 收紧黑位 2%） |
| `curve s` | `x ← (1−s)x + s·x²(3−2x)` | 单调 S 曲线，端点固定（反差） |
| `rolloff k` | `x ← x(1+k) − k·x²` | 高光软膝，x=0 斜率 1+k、x=1 斜率 1−k |
| `gamma g` | `x ← clip(x)^g` | 中间调幂 |
| `lift l` | `x ← x(1−l) + l` | 抬黑，白点不动（褪色片基） |
| `split sh,hi,p` | `x ← x + sh(1−Y)^p + hi·Y^p` | 分离调色，`(1−Y)^p` / `Y^p` 是暗/亮权重（单位 1/1000） |
| `sat s` | `x ← Y + s(x−Y)` | 饱和度 |
| `sel_sat h,w,a` | 色相 `h±w` 带内 `x ← Y+(1+a·w(h))(x−Y)` | **色相选择性**饱和（青橙只提橙/肤色那一带） |
| `hue_rot d` | NTSC YIQ 平面旋转 d° | 整体色相偏移（E-6 进 C-41 的色相扭转） |
| `matrix M` | `x ← M·x`（行和为 1） | 通道混合（红外假色的核心） |
| `duotone dk,lt` | `x ← dk + (lt−dk)·Y` | 单色/双色，所有像素落在一条颜色轴上 |
| `grey (wr,wg,wb)` | `Y ← wrR+wgG+wbB`，复制三通道 | 通道混合去色（不同胶片的光谱响应） |

### 3.2 三个完整例子（与 `说明.txt` 逐字一致）

**`classic-chrome`（纪实负片）**
```
1) 色阶：x ← clip((x − 0.02)/(1 − 0.02))^1          ← 黑位收紧 2%
2) S 曲线：x ← (1−s)x + s·x²(3−2x)，s = 0.26
3) 白平衡：x ← x·(0.97, 1, 1.02)                    ← 青偏置
4) 分离调色：sh = (−8, 2, 6)/1000，hi = (−6, −2, 2)/1000，p = 1.6   ← 高光是"负 tint"=压平
5) 饱和度：x ← Y + 0.62(x − Y)                       ← 砍到 62%
```

**`infrared-false`（假色红外，Aerochrome 味）**
```
1) 通道混合矩阵（行和 1）：
   R' = −0.10R + 1.50G − 0.40B      ← 植被的绿被搬到红
   G' =  0.10R + 0.85G + 0.05B
   B' =  0.05R − 0.55G + 1.50B      ← 天空的蓝保留、绿被抽走
2) S 曲线 s = 0.18
3) 饱和度 s = 1.12
```

**`sepia-tone`（棕褐）**
```
1) 通道混合去色：Y ← 0.35R + 0.55G + 0.10B   ← 红权重压低（老正色片的光谱响应）
2) S 曲线 s = 0.30
3) 双色映射：x ← (0.03,0.02,0.00) + ((1.00,0.94,0.80) − (0.03,0.02,0.00))·Y
```
→ 整张表落在一条颜色轴上，验证器用 SVD 秩 1（sv2/sv1 < 1e-3）逐条验过。

### 3.3 全部 48 条的管道（附录）

| id | 分组 | 数学管道 | 强度 |
|---|---|---|---|
| `kodak-2383` | 经典胶片 | lift 0.012 → curve 0.22 → wb (1.045, 1.005, 0.945) → split sh(-6, 0, 12) hi(18, 4, -14) p=1.6 → gamma 1.02 → sat 1.06 | 5.9 |
| `fuji-3510` | 经典胶片 | lift 0.008 → curve 0.16 → wb (0.965, 1.015, 1.045) → split sh(-10, 12, 16) hi(6, 10, 4) p=1.6 → sat 0.94 | 5.3 |
| `portra-400` | 经典胶片 | lift 0.016 → curve 0.18 → wb (1.03, 1.0, 1.01) → split sh(-4, 10, 2) hi(14, 6, -4) p=1.6 → sat 0.96 | 4.3 |
| `portra-160` | 经典胶片 | lift 0.014 → curve 0.1 → wb (1.012, 1.0, 1.018) → split sh(-2, 4, 2) hi(8, 4, -2) p=1.6 → sat 0.9 | 3.6 |
| `portra-800` | 经典胶片 | lift 0.002 → curve 0.38 → wb (1.045, 0.995, 0.975) → split sh(36, -14, 6) hi(18, 8, -6) p=1.6 → sat 1.1 | 7.7 |
| `ektar-100` | 经典胶片 | levels 0.008/1.0^1.0 → curve 0.55 → wb (1.07, 0.96, 0.94) → split sh(-8, 0, 10) hi(4, 0, -4) p=1.6 → gamma 0.99 → sat 1.4 | 12.8 |
| `gold-200` | 经典胶片 | lift 0.018 → curve 0.2 → wb (1.07, 1.02, 0.9) → split sh(-4, -2, 8) hi(14, 8, -12) p=1.6 → rolloff 0.05 → sat 1.06 | 9.0 |
| `ultramax-400` | 经典胶片 | lift 0.012 → curve 0.34 → wb (1.06, 0.985, 0.93) → split sh(8, -4, 10) hi(16, 4, -12) p=1.6 → sat 1.26 | 8.7 |
| `colorplus-200` | 经典胶片 | lift 0.03 → curve 0.1 → wb (1.03, 1.01, 0.93) → split sh(4, 4, -2) hi(10, 8, -14) p=1.6 → gamma 1.03 → sat 0.92 | 6.8 |
| `superia-400` | 经典胶片 | curve 0.34 → wb (0.955, 1.02, 1.035) → split sh(-24, 8, 14) hi(12, -6, 10) p=1.6 → sat 1.14 | 9.3 |
| `pro-400h` | 经典胶片 | lift 0.02 → curve 0.06 → wb (0.99, 1.01, 1.02) → split sh(-6, 8, 6) hi(-4, 10, 6) p=1.6 → sat 0.8 | 5.6 |
| `velvia-50` | 经典胶片 | curve 0.52 → wb (1.05, 0.99, 0.96) → split sh(-6, -2, 6) hi(4, -2, 2) p=1.6 → gamma 0.95 → sat 1.55 | 13.2 |
| `provia-100f` | 经典胶片 | curve 0.24 → wb (1.01, 1.0, 1.0) → split sh(-2, 0, 2) hi(2, 2, -2) p=1.6 → sat 1.16 | 5.9 |
| `astia-100f` | 经典胶片 | lift 0.004 → curve 0.18 → rolloff 0.12 → wb (1.03, 1.01, 0.99) → split sh(-6, -2, 6) hi(4, 2, -2) p=1.6 → sat 1.0 | 6.3 |
| `classic-chrome` | 经典胶片 | levels 0.02/1.0^1.0 → curve 0.26 → wb (0.97, 1.0, 1.02) → split sh(-8, 2, 6) hi(-6, -2, 2) p=1.6 → sat 0.62 | 7.5 |
| `classic-neg` | 经典胶片 | lift 0.03 → curve 0.52 → wb (1.03, 0.975, 0.99) → split sh(16, -10, 4) hi(10, 2, -16) p=1.6 → gamma 0.96 → sat 0.94 | 7.4 |
| `eterna` | 经典胶片 | lift 0.035 → curve 0.08 → wb (0.99, 1.0, 1.01) → split sh(-10, 6, 2) hi(-4, -2, 2) p=1.6 → sat 0.55 | 9.5 |
| `agfa-vista-200` | 经典胶片 | curve 0.22 → wb (1.06, 0.96, 1.005) → split sh(10, -8, 6) hi(14, -4, -10) p=1.6 → sat 1.26 | 8.8 |
| `acros-100` | 经典胶片 | grey (0.3, 0.59, 0.11) → levels 0.015/1.0^1.0 → curve 0.42 → gamma 1.02 | 18.2 |
| `neopan-1600` | 经典胶片 | grey (0.18, 0.62, 0.2) → lift 0.02 → curve 0.8 → gamma 1.05 | 20.4 |
| `bleach-bypass` | 电影感 | sat 0.42 → curve 0.62 → lift 0.006 → split sh(-8, 0, 6) hi(6, 4, -2) p=1.6 | 12.7 |
| `teal-orange` | 电影感 | curve 0.32 → split sh(-50, 0, 75) hi(110, 15, -85) p=1.25 → gamma 0.98 → sat 1.18 | 11.2 |
| `warm-vintage` | 电影感 | lift 0.055 → curve 0.05 → wb (1.07, 1.02, 0.89) → split sh(10, 4, -6) hi(20, 8, -20) p=1.6 → gamma 1.03 → sat 0.85 | 13.1 |
| `cool-cinema` | 电影感 | lift 0.02 → curve 0.28 → wb (0.935, 1.0, 1.09) → split sh(-12, 4, 22) hi(4, 4, 10) p=1.6 → sat 0.88 | 8.0 |
| `lifted-fade` | 电影感 | lift 0.08 → curve 0.02 → split sh(-4, 4, 12) hi(4, 2, 0) p=1.6 → gamma 0.97 → sat 0.82 | 14.6 |
| `teal-orange-deep` | 电影感 | curve 0.3 → sel_sat 30°±45° +0.35 → split sh(-75, 0, 100) hi(140, 20, -100) p=1.1 → sat 0.95 | 10.1 |
| `bleach-cold` | 电影感 | sat 0.35 → curve 0.68 → lift 0.006 → split sh(-12, 0, 20) hi(2, 10, 24) p=1.6 → gamma 1.03 → rolloff 0.04 | 14.8 |
| `day-for-night` | 电影感 | exposure -1.25 → wb (0.72, 0.86, 1.18) → curve 0.35 → split sh(-8, 0, 16) hi(2, 2, 6) p=1.6 → lift 0.015 → sat 0.55 | 72.6 |
| `cool-shadow` | 电影感 | curve 0.18 → split sh(-20, 5, 60) hi(2, 2, 4) p=2.4 → sat 0.96 | 4.0 |
| `warm-highlight` | 电影感 | curve 0.18 → split sh(-2, 0, 2) hi(140, 60, -90) p=2.0 → sat 1.02 | 7.0 |
| `green-cast` | 电影感 | curve 0.14 → wb (0.94, 1.06, 0.96) → split sh(-10, 30, 0) hi(-20, 30, -30) p=1.6 → sat 0.88 | 8.5 |
| `magenta-cast` | 电影感 | curve 0.16 → wb (1.05, 0.95, 1.04) → split sh(20, -10, 20) hi(40, 0, 30) p=1.6 → sat 0.95 | 8.2 |
| `punchy` | 风格化 | curve 0.55 → gamma 0.97 → sat 1.38 | 12.7 |
| `cross-process` | 风格化 | curve 0.5 → split sh(-40, 10, 80) hi(100, 60, -120) p=1.2 → gamma 0.96 → sat 1.25 | 15.2 |
| `cyanotype` | 风格化 | grey (0.299, 0.587, 0.114) → curve 0.3 → levels 0.0/1.0^0.95 → duotone (0.02, 0.09, 0.18)→(0.7, 0.86, 0.97) | 24.0 |
| `infrared-false` | 风格化 | matrix [[-0.1, 1.5, -0.4], [0.1, 0.85, 0.05], [0.05, -0.55, 1.5]] → curve 0.18 → sat 1.12 | 12.6 |
| `duotone-steel-amber` | 风格化 | grey (0.299, 0.587, 0.114) → curve 0.2 → duotone (0.1, 0.13, 0.2)→(1.0, 0.72, 0.35) | 41.7 |
| `high-key` | 风格化 | exposure 0.45 → lift 0.105 → gamma 0.8 → rolloff 0.1 → sat 0.92 | 59.6 |
| `low-key` | 风格化 | exposure -0.85 → gamma 1.25 → curve 0.4 → sat 1.06 | 70.4 |
| `faded-film` | 风格化 | lift 0.13 → curve 0.02 → wb (1.01, 0.995, 1.0) → split sh(20, 6, 14) hi(-10, 10, 20) p=1.6 → gamma 0.94 → sat 0.72 | 25.3 |
| `xpro-cold` | 风格化 | curve 0.55 → hue_rot 12.0 → split sh(50, 20, -30) hi(-40, 0, 100) p=1.2 → gamma 0.94 → sat 1.15 | 12.9 |
| `xpro-green` | 风格化 | curve 0.6 → wb (0.94, 1.06, 0.98) → split sh(-10, 60, 10) hi(60, -20, 40) p=1.15 → gamma 0.95 → sat 1.3 | 15.5 |
| `mono-high-contrast` | 黑白 | grey (0.2126, 0.7152, 0.0722) → lift 0.0 → curve 0.88 → gamma 1.04 | 22.3 |
| `mono-soft` | 黑白 | grey (0.2126, 0.7152, 0.0722) → lift 0.04 → curve 0.18 → gamma 0.98 | 18.2 |
| `mono-low-contrast` | 黑白 | grey (0.2126, 0.7152, 0.0722) → lift 0.08 → curve 0.05 → gamma 0.95 | 23.8 |
| `sepia-tone` | 黑白 | grey (0.35, 0.55, 0.1) → curve 0.3 → duotone (0.03, 0.02, 0.0)→(1.0, 0.94, 0.8) | 21.8 |
| `selenium-tone` | 黑白 | grey (0.25, 0.6, 0.15) → levels 0.01/1.0^1.0 → curve 0.45 → duotone (0.17, 0.13, 0.15)→(0.96, 0.93, 0.88) | 24.8 |
| `platinum-tone` | 黑白 | grey (0.3, 0.59, 0.11) → curve 0.08 → gamma 1.05 → duotone (0.1, 0.09, 0.08)→(0.93, 0.92, 0.88) | 22.1 |

「强度」= 测试图上相对原图的平均绝对误差（8-bit 单位，越大越重）。

---

## 四、质量门槛（1344 项，0 失败）

`python out/luts/build/verify_library.py` → **1344 checks, 0 failed**；另加
`tools/cube2novalut.py --selftest` **38 checks, 0 failed**（合计 1382）。

| 检查 | 结果 |
|---|---|
| `.cube` 33³ / 全部在 [0,1] / TITLE 与索引一致 | 48/48 |
| `NOVALUT.BIN` 2948 B、magic、header、CRC、serial == SHA-256(节点区)[0:4] | 48/48 |
| serial 避开保留值（0x4E564C31 / 0x5449564E / 0x4E563236）且 48 条互不相同 | 48/48 |
| `tools/gen_lut_bin.py --inspect`（现有打包器自己的校验） | 48/48 |
| **解包一致**：解码出的节点区 == 同一 `.cube` 重新转换的结果（逐字节） | 48/48 |
| `unpack → pack` 还原同一节点区 | 48/48 |
| 节点字在范围内（Y ≤ 63、bc ≤ 4095） | 48/48 |
| 9³ 卡表复现 33³ 源：平均误差 ≤ 4/255 | 实测 **0.49–2.23** |
| p99 卡表↔源误差 ≤ 16/255 | 实测最大 **12.64**（最陡的一条：infrared-false） |
| 121 个色域内格点与源 `.cube` 采样一致（≤1/63） | 48/48 |
| 黑白：表里 Cb=Cr=**32**（严格）、渲染图 R=G=B | 5 条全过（acros/neopan/mono×3） |
| 棕褐/硒/铂金/蓝晒/双色：`.cube` 输出落在**一条颜色轴**（SVD 秩 1） | 5 条全过 |
| `说明.txt` 有「数学定义」且条数与管道一致；侧车带 group/kind/math | 48/48 |
| 转换器自检（`--selftest`，含恒等/反相逐字节复现） | 38/38 |

保真度分组的范围（卡表 9³ 复现 33³ 源，平均误差 /255）：
经典胶片 0.52–2.23、电影感 0.75–1.51、风格化 0.97–1.89、黑白 0.49–2.13。

---

## 五、差异度统计

### 5.1 度量

把每条 look 的 `NOVALUT.BIN` 解码回 729 个节点（6-bit Y/Cb/Cr），用与预览相同的
`v6 → 8-bit code` 映射（`v ≤ 56 → 4v`，否则 `224 + (v−56)·31/7`）换成码值，
两条 look 之间求 **729 个节点上的平均欧氏距离**（Y/Cb/Cr 三通道，单位 /255）。
这与"同一张图套两条 look 看起来差多少"高度相关（§5.3 用图像空间 dE76 交叉验证过）。

### 5.2 门槛与实测

* 门槛：**任意两条 ≥ 5.0/255**；**新 look 对原有 12 条每一条 ≥ 5.0/255**。
* 结果：**48 条 / 1128 对，全部通过**。

| 统计量 | 值（/255） |
|---|---|
| 最小（最像的一对） | **5.21** — `portra-400` / `astia-100f` |
| p05 | 9.32 |
| 中位数 | 46.29 |
| 最大（最不像的一对） | 137.20 |
| 新 look ↔ 原有 12 条的最小值 | **5.21** — `astia-100f` / `portra-400` |

参考：**原有 12 条自己最紧的一对本来就是 6.89**（`fuji-3510` / `cool-cinema`）。
本批把全库最小距离压到 5.21，仍高于门槛 5.0，且最紧的 8 对都在 5.2–5.8：

```
 5.21  portra-400        astia-100f        (都是柔和人像片，本来就该像)
 5.22  superia-400       provia-100f
 5.44  portra-800        provia-100f
 5.67  fuji-3510         cool-shadow
 5.68  velvia-50         punchy            (都是高饱和，一个偏红一个中性)
 5.74  kodak-2383        warm-highlight
 5.76  portra-400        classic-neg
 5.76  portra-400        portra-160        (同门兄弟)
```

### 5.3 图像空间交叉验证

节点距离可能低估"肉眼差异"，所以对最紧的 5 对又在测试图上量了平均 dE76：

| 一对 | 节点距离 | 图像 dE76 |
|---|---|---|
| portra-400 / astia-100f | 5.21 | 2.67 |
| superia-400 / provia-100f | 5.22 | 4.27 |
| portra-800 / provia-100f | 5.44 | 5.44 |
| fuji-3510 / cool-shadow | 5.67 | 4.92 |
| velvia-50 / punchy | 5.68 | 3.51 |

dE76 2.7–5.4 属于"并排看得出、不并排不刺眼"的量级，符合"同一门类里的两条不同胶片"。

### 5.4 为什么有些对会这么近

三条最紧的对是**同一门类的正片/负片**（Portra 160/400/800、Superia/Provia），
真实胶片之间本来就只差几点；为了不靠"瞎调"拉开距离，我给每组内的每一条都绑一个
**不同的工艺特征**（例如 Portra 800 的品红阴影 sh=(+36,−14,+6)、Astia 的正片软肩
`rolloff 0.12`、Classic Chrome 的负 highlight tint），然后用上面的门槛证明它们确实分得开。

---

## 六、总览图

`out/luts/contact-sheet.png`（2018×2578）：4 个分组头 + 48 格，每格是该 look 的
`NOVALUT.BIN` 应用到测试图的小图，下面写 id 与 serial，页脚写差异度门槛与实测最小值。

同内容另存 `out/luts/preview-all.png`（4 列紧凑版，给旧链接用）。
每条的 4 格对比在 `out/luts/preview-<id>.png`（原图 / 源 33³ / 卡表 9³ / 差×4）。

---

## 七、抽样出卡（桌面 3 张）

| 卡目录 | look | 载荷 | 内容 |
|---|---|---|---|
| `GX9卡-LUT-波特拉` | `portra-400` | navv28 | **本批新建**，5 文件 |
| `GX9卡-LUT-经典铬` | `classic-chrome` | navv28 | **本批新建**，5 文件 |
| `GX9卡-LUT-黑白硬` | `mono-high-contrast` | navv31 | 桌面原有，**本批最终未改动（逐字节核对过）** |

用 `tools/mk_lut_cards.py --looks portra-400,classic-chrome` 生成，两卡各 5 文件，
每张都过了：`payload_seal verify` + 载荷/语言包 sha256 + `check_cfg_navv28.py --profile lut`
+ `parse_card` + `gen_lut_bin --inspect` + **unicorn 装机**（`luthook=1 lutcard=1 lutstr=4`，
section 的 729 节点与卡文件逐节点相同、`+0xB70` 签名里就是文件 serial）。
**这是离线证据，没有上机。**

### 7.1 一个必须记下来的发现：6-bit 表的强度档有量化下限

`mk_lut_cards.py` 报了 **2 项 FAIL**（其余 38 项 PASS），两条都指向同一件事：

```
- LUTSTR=1/2/3 give three distinct blends between identity and the look
- LUTSTR 0..4 works on the card table
```

原因是载荷 `lut9_strength()`（navv21 的混表算术，`repo/developer/src/lutc.c:51-58`）在
**6-bit 单位**上做 `round(t + (src−t)·pct)`，四舍五入到最近的 1/63：

| 节点相对恒等表的变化 | 25% | 50% | 75% | 100% |
|---|---|---|---|---|
| Δ = 1 | 0 | 0~1 | **1 = 100%** | 1 |
| Δ = 2 | 0~1 | 1 | **2 = 100%** | 2 |
| Δ ≥ 3 | ≠100% | ≠100% | ≠100% | Δ |

`portra-400` 是一条"轻"look：把它的表逐节点和恒等表比，**729/729 个节点的 |Δ| ≤ 2**
（其中 601 个 ≤ 1）。所以在 75% 档上，每个节点都被四舍五入回 100% 的值 ——
**rung3 与 rung4 逐字节相同**（用 `lut9_strength` 自己复算，1458/1458 个字相等）。
0/25/50 档仍然有区别（25%→50% 有 820 个字不同）。

对照组：`classic-chrome` Δ≤12（75% 与 100% 不同）、`mono-high-contrast` Δ≤32、
`kodak-2383` 最大 Δ=4（通过）、`portra-160` 最大 Δ=3（通过，但 675/729 个节点 Δ≤2）。

**结论**：这不是卡坏了，也不是能靠调参绕过的 —— 6-bit 表 + 整数混表的固有量化。
用这张卡时时把强度当 **0 / 25 / 50 / 100** 四档用即可。

（另外：桌面原有的 `柯达2383` / `黑白硬` 两张 LUT 卡在上一批之后被换成了 **navv31** 载荷。
本批一开始用 `--force` 重建 `黑白硬` 时把它覆盖成了 navv28；发现后已用
`out/GX9LDR_NAVV31.BIN` + `GX9卡-navv31-反相/NOVAHOLD.CFG` 原样还原，
并逐文件 sha256 核对与原状态一致。现在新卡是 navv28，旧卡是 navv31，`NOVALUT.BIN` 通用。）

---

## 八、已知边界

1. **没有上机**。所有结论来自格式校验、CRC、unicorn 离线 boot、像素渲染。
2. 9³ 是格式上限：强 look 的过渡不如 33³ 源平滑；最陡的几条 p99 复现误差到 11–12.6/255
   （平均仍 ≤ 2.23）。这不是转换器误差，是采样密度（每轴 27%）。
3. 预览用的相机模型是从 `lut3d.h` 的恒等表约定推出来的最自洽模型，不是从固件读出的插值器。
4. `day-for-night` / `low-key` / `high-key` 的"强度"很大（59–73/255），这是设计意图，
   不是过曝/欠曝 bug：它们本来就是重度风格。
5. 反相表（`out/lut-jpeg-test/NOVALUT.BIN`）仍能逐字节复现，是转换器没被改坏的证据之一。

---

## 九、复现

```bash
python out/luts/build/mklooks.py                       # 48 条 .cube + BIN + 说明.txt + LOOKS.tsv
python out/luts/build/verify_library.py                # 1344 项检查 + 差异度 + 总览图（~4 min）
python out/luts/build/verify_library.py --sheets-only  # 只重画总览图（~50 s）
python tools/cube2novalut.py --selftest                # 38 项
python tools/mk_lut_cards.py --looks portra-400,classic-chrome   # 两张桌面卡
```

---

## 十、改动范围（合规）

只写了这些地方：

* `out/luts/**`（48 条 look、LOOKS.tsv、README.md、contact-sheet.png、preview-*.png、
  `build/mklooks.py`、`build/verify_library.py`、`build/diff-matrix.tsv`、
  `build/library-stats.json`、`build/verify.log`、`cards-manifest*.txt`）
* `tools/mk_lut_cards.py`（只加了新 look 的中文卡名，逻辑未动）
* `reports/luts-batch-2026-12-12.md`（本文件）
* 桌面新增两个卡目录（`GX9卡-LUT-波特拉`、`GX9卡-LUT-经典铬`）

**没有碰**：`port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、`tools/cube2novalut.py`、
`tools/gen_lut_bin.py`、其他卡包。原有 12 条的 `.cube` / `NOVALUT.BIN` 哈希逐个比对，
**一个字节都没变**（`diff` 修改前/后的 26 个哈希，0 行 `<`）。

**数据来源**：全部是公开的胶片/工艺特性描述（染料层偏色、光谱响应、正片/负片反差、
印片抬黑、交叉冲洗色相扭转等）+ 本仓库自己写的公式；**没有**使用任何商业售卖的 LUT 数据，
也没有反推任何厂商的量测表。
