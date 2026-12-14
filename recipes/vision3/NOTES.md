# Vision3 250D/500T + Portra 400/800 + UltraMax 400 + Tri-X 400 + Gold 200 + Ektar 100
## —— 全部由 MIT 光谱引擎对 Kodak 公开数据手册的模拟生成（来源、公式、验证）

> ### 版本（v1 / v2）
> - **v1 = 纯引擎**：`recipes/vision3/<id>/` —— `build_vision3.py`，引擎输出 + 归一化 + 平滑。
>   实测六支彩色 look 两两只差 **1.1–4.6/255**，相机上换卡几乎看不出差别。
> - **v2 = 引擎基底 + 角色层（交付用）**：`recipes/vision3/v2/<id>/` —— `build_character.py`，
>   在 v1 的基底上加一层温和、有公开依据的角色补偿，28 对两两距离 **≥ 10.18/255**。
>   v1 完整保留做对照；两版的 Tri-X 卡表**逐字节相同**。
> - v2 的具体参数、依据与复现见 **§12 角色层**。

> ### 声明（必读）
> 1. **这些 LUT 是「光谱胶片引擎 + 公开数据手册」的模拟产物**，不是 Kodak 官方 LUT，**也不是实测扫描**。
>    引擎是 [`spectral_film_lut`](https://github.com/JanLohse/spectral_film_lut)（**MIT**，© 2026 Jan Lohse，
>    commit `ab50bea7e67bece2156e3f3659af159991b05530`）；胶片数据是该工程从 **Kodak 公开数据手册**
>    （特性曲线 / 光谱灵敏度 / 染料密度 / 微粒度）数字化来的。
> 2. **只做研究用途**：个人试验、技术验证，**不用于商业发布**，不声称与原厂或任何厂商产品等价，
>    不把 Kodak / Portra / Vision3 / Tri-X 等商标当作我们的品牌使用（商标归其所有者）。
> 3. **公开面只放生成脚本与说明**（本文件 + `README.md` + 两个生成器 + 上游 MIT 许可证）；
>    `NOVALUT.BIN` 卡表、`.cube` 源表、预览图**不随仓库分发**，请用脚本自行生成。
> 4. **真机未跑**：所有结论都是离线结论（转换 / 拟合 / 渲染 / 度量），"未证"的地方见 §8。

## 0. 一句话

用户要的五支（Portra 400 / Portra 800 / UltraMax 400 / Vision3 250D / Vision3 500T）+ 经典黑白
**全部改用这个 MIT 光谱引擎重做**（不再用 novax9 的 NLUT，也不再用我们自己写的经验公式），
另加两支备用（Gold 200 / Ektar 100），共 **8 条 look**。每条都是 33³ `.cube` → 2948 B `NOVALUT.BIN`，
psnr9_fit **34.1–42.2 dB**（闸门 ≥24 dB），从零重跑 **8/8 sha256 逐字节一致**。

## 1. 为什么不用 novax9 的表了（证据留档）

| 证据 | 位置 | 内容 |
|---|---|---|
| 菜单清单 | `out/nlut-import/card-96x/manifest.tsv` 第 70/71 行 | Vision3 250D/500T 是 `kind=Recipe`，`nlut_idx/bin` **全空**（没有表数据） |
| 上游菜单 | `.tmp_novax9/menu96.json` `i=68/69` | `"kind":"Recipe"`，只有一句 `desc`，无参数字段 |
| 上游功能表 | novax9 `README.md:110` | `Colour recipes … planned` |
| 其余片种 | `NOVALUTS.BIN`（326 张 9³ 表） | Portra 400/800、UltraMax 400、Tri-X 确实有表，但**逐条出处不明**（`SOURCES.tsv` 只有 4 条能确认 MIT 归属），且上游是 `MIT + Commons Clause` |

所以按用户决定：**这 8 支一律用 MIT 引擎现算**，novax9 的表一条都不用。

## 2. 引擎与许可

- 引擎：[`JanLohse/spectral_film_lut`](https://github.com/JanLohse/spectral_film_lut) — MIT，
  `LICENSE` 原文已存 [`LICENSE-spectral_film_lut.txt`](LICENSE-spectral_film_lut.txt)；
  `pyproject.toml` 里 `license = "MIT"`；commit `ab50bea7e67bece2156e3f3659af159991b05530`（2026-12-10）。
- 胶片数据：`src/spectral_film_lut/data/negative_film/*.py`（Kodak 公开数据手册的数字化），
  本目录用到 `kodak_5207.py`、`kodak_5219.py`、`kodak_portra_400.py`、`kodak_portra_800.py`、
  `kodak_ultramax_400.py`、`kodak_gold_200.py`、`kodak_ektar_100.py` 和
  `bw_negative_film/kodak_trix_400.py`。
- 我们只做了三件事：**跑引擎**（同一套参数）、**加归一化/平滑**（§4）、**转成 2948 B 卡表**。
  没有改引擎代码，也没有用任何厂商的量测 LUT 数据。

## 3. 八支 look 与同一套引擎参数

| 目录 | 胶片 | ISO / 年 | 类别 | 槽位 |
|---|---|---|---|---|
| `portra-400/` | Kodak Portra 400 | 400 / 2010 | 彩色负片 | **槽 0** |
| `portra-800/` | Kodak Portra 800 | 800 / 1998 | 彩色负片 | **槽 1** |
| `ultramax-400/` | Kodak Ultramax 400 | 400 / 2007 | 彩色负片 | **槽 2** |
| `trix-400/` | Kodak Tri-X 400 | 400 / 2007 | **黑白负片** | 黑白位 |
| `250d-5207/` | Kodak Vision3 250D 5207 | 250 / 2009 | 电影负片 ECN-2 | 已有 |
| `500t-5219/` | Kodak Vision3 500T 5219 | 500 / 2009 | 电影负片 ECN-2 | 已有 |
| `gold-200/` | Kodak Gold 200 | 200 / 2007 | 彩色负片 | 备用 |
| `ektar-100/` | Kodak Ektar 100 | 100 / 2008 | 彩色负片 | 备用 |

**八支共用同一套引擎参数**（与 GUI 默认一致，只有输入/输出色彩空间按"相机 JPEG"改）：

```
输入 sRGB（IEC 61966-2-1 编码的相机 JPEG），输出 Rec. 709 + sRGB 编码
mode=full，print=None，inversion=True，inversion_gamma=3.0
exp_kelvin=6500 K，projector_kelvin=6500 K，exp_comp=0，tint=0
dye_inhibition=0.5，color_masking=0.5，push_pull=0，white_clip=开
33³ 均匀 RGB 晶格，无后置滤波
```

## 4. 我们加的三步（每支都一样，数字写进各自的 `说明.txt`）

1. **look ops**（4 支彩色照：`rolloff 0.02`；Tri-X：`grey(0.2126,0.7152,0.0722) + rolloff 0.02`；
   250D/500T 保留各自的分离调色/白平衡，见各自 `说明.txt`）；
2. **归一化**：`levels` 把这条链路的**表最大值**映到 0.975、中性轴黑点映到 0.012
   （用最大值而不是中性白 = 不硬截断饱和色，代价是中性白落在 0.87–0.93）；
3. **平滑**：33³ 表上 3×3×3 可分离核 (1/4, 1/2, 1/4)，边界复制（只动 LUT 表，不动图像；
   拟合 +1.5 dB）。

> 彩色照**没有**加任何自己想的暖调/冷调/分离调色：颜色全部来自引擎对数据手册的计算，
> 这样每支的差别才是"胶片自己的差别"，而不是我们调出来的。

## 5. 结果（全部离线实测）

| id | psnr9_fit (闸门 ≥24) | 点采样对照 | 实拍子集 | 灰轴 | 强度 /255 | 中性轴 黑→白 | serial | sha256 (前 16) |
|---|---|---|---|---|---|---|---|---|
| `portra-400` | **34.76** PASS | 32.03 | 33.87 | 42.4 | 13.6 | 0.006/0.024/0.006 → 0.925/0.864/0.891 | `0x171E308B` | `9ccfa40844f1ec69` |
| `portra-800` | **34.44** PASS | 31.87 | 33.22 | 41.6 | 14.5 | 0.007/0.019/0.011 → 0.911/0.846/0.877 | `0x57B99318` | `4563f8a17947dc14` |
| `ultramax-400` | **34.63** PASS | 31.90 | 33.38 | 40.8 | 14.0 | 0.007/0.018/0.011 → 0.907/0.850/0.874 | `0x9DD8C828` | `28fd27fdbfefc151` |
| `trix-400` | **42.21** PASS | 38.05 | 42.59 | 41.7 | 25.2 | 0.012 → **0.973**（纯灰） | `0xD90D5701` | `60d139d4457e9639` |
| `250d-5207` | **34.89** PASS | 32.53 | 33.45 | 41.8 | 13.2 | 0.010/0.013/0.016 → 0.875/0.873/0.841 | `0xE8FB60A0` | `33cf69ce98a834e2` |
| `500t-5219` | **35.40** PASS | 32.78 | 34.26 | 43.3 | 17.6 | 0.019/0.012/0.006 → 0.897/0.843/0.769 | `0x65929021` | `e1d10c98a56d920f` |
| `gold-200` | **34.13** PASS | 31.76 | 32.74 | 43.5 | 15.1 | 0.004/0.019/0.014 → 0.916/0.863/0.868 | `0x4E18AAE4` | `9e6052590eabf75b` |
| `ektar-100` | **34.08** PASS | 31.44 | 32.76 | 41.6 | 13.6 | 0.005/0.023/0.008 → 0.931/0.873/0.903 | `0x99BDFF33` | `fff77af0627e8534` |

- **强度** = 测试图上相对原图的平均绝对误差（8-bit，越大越重）。
- psnr9 是 17³ RGB 面上「卡表 vs 源 .cube」；门禁 24 dB。
- 完整 sha256 / serial / 拟合参数在 [`metrics.json`](metrics.json) 与各目录 `NOVALUT.BIN.meta.json`。

## 6. 黑白专项（Tri-X 400）

- **走的是黑白链路**：`kodak_trix_400.py` 的 `density_measure="bw"`，`film_conversion` 里
  `bw_inversion()` 把单通道密度反相成 XYZ（不是彩色的 `apd_to_xyz`）。
- **卡表 Cb/Cr 恒等于 32**：`delta_c_nodes_mean = 0.0`、`delta_c_nodes_max = 0`
  （729 个节点，6-bit 码单位），转换器自动选了 `gamut=extend`。
  **ΔC 定义**：`max(|Cb−32|, |Cr−32|)` 在 729 节点上的平均/最大值 —— 纯黑白应为 0。
- **渲染也是纯灰**：测试图上平均 Lab C* = **0.000**（0 = 完全无彩色）；
  逐 patch 检查 10 个色卡/肤色/灰阶块，C* 全部 = 0.0。
- 脚本里有硬断言：mono look 的 `delta_c_nodes_max != 0` 直接 `SystemExit`，不会产出带色的"黑白"表。

## 7. 验证（每条 look 都过）

| 检查 | 结果 |
|---|---|
| `tools/cube2novalut.py --inspect` | 8/8 OK（2948 B / magic `NVLUTBIN` / 版本 1 / CRC OK） |
| `tools/gen_lut_bin.py --inspect` | 8/8 OK（CRC 复核通过，serial 与文件一致） |
| psnr9_fit ≥ 24 dB | 8/8 PASS，最低 34.08 dB，最高 42.21 dB |
| **从零重跑 sha256** | **8/8 逐字节一致**（重算光谱表、重采样、重拟合，输出到临时目录比对） |
| 与原 49 条 look 不撞车 | 最近邻 8.3–12.2/255（阈值 5） |
| 250D/500T 回归 | 重跑后 sha256 不变（`33cf69ce…` / `e1d10c98…`） |

## 8. 已知特性与限制（照实写）

1. **六条彩色 look 之间差别不大**（节点平均距离 **1.1–4.6/255**，最近的一对
   `portra-800|ultramax-400 = 1.12/255`）。原因是引擎把每支片都归一化到同一个参考
   （`cid_to_xyz` 训练矩阵），同厂同工艺的负片在这条"反相扫描"链路里本来就只差一点；
   实测原图中性轴斜率只从 1.09（250D）到 1.21（Ektar）。**这是引擎的答案，不是我们调平的**；
   如果要更强区分，得换印片链路（print stage）或加自己的调色，那就不再是"纯引擎"了。
2. **中性轴有交叉（crossover）**：阴影 G 偏高（偏绿）、高光 G 偏低（偏品红），
   典型负片层间反差交叉。数字见下表，`说明.txt` 里也印了黑白点。
3. **白点不到 1.0**（0.87–0.93）：为了不硬截断饱和色（§4 第 2 步）。
4. **9³ 卡表对极端饱和色有损**：p99 误差 16–20/255 集中在立方体边缘；实拍子集 32.7–34.3 dB。
5. **真机未跑**：不知道固件的 LUT 强度/色彩管理会不会再改一版；只保证格式、CRC、psnr9。
6. 250D/500T 的"偏暖"是 look 选择（引擎在 6500 K 下把两支都归一到中性），已在各自 `说明.txt` 写明。

## 9. 怎么装、怎么选

见 [`README.md`](README.md)。一句话：一条 look = 一张卡，`NOVALUT.BIN` 放卡根；
日光/日常用 Portra 400，弱光人像用 Portra 800，街拍浓色用 UltraMax 400，黑白用 Tri-X 400，
电影感用 250D/500T，备用 Gold 200（金黄）与 Ektar 100（高饱和）。

## 10. 复现

```bash
python -m pip install numpy spectral_film_lut pillow     # 引擎 + 依赖（MIT）
python recipes/vision3/build_vision3.py                  # 8 支全量重建（约 15 min，主要花在 33³ 光谱计算）
python recipes/vision3/build_vision3.py --only trix-400  # 只重建一支（最快）
python tools/cube2novalut.py --inspect recipes/vision3/trix-400/NOVALUT.BIN
sha256sum recipes/vision3/*/NOVALUT.BIN
```

脚本只读 `out/luts/build/mklooks.py`（op 数学与文档串）和 `out/luts/build/renderlib.py`
（渲染/度量），**不写** `repo/`、`out/luts/`、`_todo.json`。

## 11. 文件

```
recipes/vision3/
  NOTES.md  README.md  metrics.json  pairwise.tsv  contact-sheet.png
  build_vision3.py  LICENSE-spectral_film_lut.txt
  <id>/{NOVALUT.BIN, NOVALUT.BIN.meta.json, <id>.cube, 说明.txt, preview.png}
```
（`pairwise.tsv` = 8 支两两节点距离；`contact-sheet.png` = 8 支缩略总览。）

## 12. 角色层（v2）：为什么加、加了什么、如何复现

### 12.1 为什么加

v1 是"纯引擎"输出，实测六条彩色 look 两两只差 **1.1–4.6/255**（最近 `portra-800 | ultramax-400
= 1.12`）。原因是引擎用 `cid_to_xyz` 把每支片归一到同一参考，同厂同工艺负片在这条反相扫描链路
里只剩下很小的曲线/色相差别。产品语义是"长按 Fn2 换一支、一眼看出区别"，所以加一层**角色层**：
基底保持物理可信，上面按每支**公开描述的性格**做温和调整，并在文档里明确写"不是纯引擎"。

### 12.2 加了什么（每维 ≤ ±15%，都在引擎 33³ 之后、归一化之前）

| look | 白平衡增益 | 对比 S 曲线 | 饱和 | 分离调色（阴影 / 高光，/1000） | 依据（公开说法） |
|---|---|---|---|---|---|
| `portra-400` | (1.005, 1, 0.990) | −0.07 | 0.94 | (2,−1,4) / (3,1,−3) | Kodak 公开描述 natural skin tones / warm；四支里最低反差 |
| `portra-800` | (1.018, 1, 0.978) | +0.02 | 1.00 | (3,0,−2) / (1,0,0) | 800 度人像片，比 400 更暖、低光可用 |
| `ultramax-400` | (1.030, 1, 0.955) | +0.11 | 1.15 | (−2,1,3) / (4,1,−5) | 消费级主力，公开卖点 versatile / vivid |
| `250d-5207` | (0.995, 1, 1.005) | −0.08 | 0.95 | (−3,2,4) / (5,2,−6) | daylight / wide latitude / highlight retention |
| `500t-5219` | (1.060, 1, 0.935) | +0.15 | 0.92 | (−7,2,9) / (7,−2,5) | 3200 K 钨丝灯平衡；暖 + 青阴影 + 品红高光 |
| `gold-200` | (1.050, 1, 0.925) | +0.02 | 1.06 | (−2,1,5) / (6,2,−8) | 名字即卖点：golden / warm |
| `ektar-100` | (0.985, 1, 1.010) | +0.15 | 1.15 | (0,0,4) / (1,1,−3) | finest grain / vivid colour；实拍偏冷、反差大 |
| `trix-400` | — | — | — | — | **不加任何角色参数**（纯黑白，ΔC 恒 0） |

所有参数都在 ±15% 以内（饱和 0.92–1.15、白平衡 ≤ 7%、S 曲线 −0.08…+0.15）。

### 12.3 结果（v2）

| id | psnr9_fit | serial | 强度 /255 | 与 v1 的距离 /255 | 渲染平均 C* |
|---|---|---|---|---|---|
| `portra-400` | **34.89** | `0xB9066905` | 14.3 | 5.22 | 16.28 |
| `portra-800` | **34.60** | `0xF1F07AB6` | 18.2 | 4.16 | 16.97 |
| `ultramax-400` | **33.70** | `0xF40B5DBB` | 19.2 | 10.30 | 18.96 |
| `250d-5207` | **35.04** | `0xE2A11BF7` | 11.4 | 5.71 | 15.45 |
| `500t-5219` | **35.50** | `0x00EFC330` | 16.5 | 5.82 | 15.25 |
| `gold-200` | **33.84** | `0x91BB7626` | 21.1 | 8.65 | 17.63 |
| `ektar-100` | **33.26** | `0x54F5720B` | 17.5 | 10.09 | 19.42 |
| `trix-400` | **42.21** | `0xD90D5701` | 25.3 | **0.00**（逐字节同 v1） | **0.000** |

- **两两距离（28 对，8-bit Y/Cb/Cr 节点平均欧氏距离）**：最小 **10.18**（`portra-800 | ultramax-400`），
  其次 11.54（`portra-800 | 500t-5219`）、12.10（`250d | 500t`）；全部 ≥ 8 的闸门。
  完整 28 行在 [`pairwise-v2.tsv`](pairwise-v2.tsv)。
- psnr9_fit 33.26–42.21 dB，全部 ≥ 24 dB。
- **Tri-X 不受影响**：v2 的卡表与 v1 **sha256 完全相同**（`60d139d4…`），
  ΔC（节点 Cb/Cr 偏离 32 的平均/最大值）= **0 / 0**，渲染平均 Lab C* = **0.000**。
- 从零重跑：8/8 BIN sha256 逐字节一致。

### 12.4 怎么复现

```bash
python recipes/vision3/build_vision3.py     # 先出 v1（同时把 33³ 引擎表缓存到 .tmp_vision3/raw）
python recipes/vision3/build_character.py   # 再出 v2（默认读缓存；没有缓存会自己调引擎算）
python recipes/vision3/build_character.py --only trix-400
```

`build_character.py` 的退出码：28 对最小距离 < 8/255 时返回 1（闸门内置）。

### 12.5 诚实的边界

- 角色层是**我们加的调色**，不是引擎输出、也不是厂商数据；`说明.txt` 每页都分段写成
  "0) 光谱胶片引擎（基底）" + "1) 角色层" + 依据。
- 这些参数只是"让一支片和邻居分得开"，不追求复刻该片的真实调色；**没有**用到任何厂商 LUT。
- 仍然是**研究用途**，不是官方 LUT、不是实测扫描（见文首声明）。
- 真机未跑：v2 的 psnr9、CRC、格式都过，但相机屏幕上的实际观感**未证**。
