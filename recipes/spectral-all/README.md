# spectral-all — 32 支胶片的生成管线（脚本与说明）

> **公开面只有生成脚本与说明**：本 `README.md`、`INDEX.md`、`build_spectral_all.py`、上游 MIT 许可证。
> 32 支的 `NOVALUT.BIN` 卡表不随仓库分发，用脚本自己生成。
> 真机未跑：所有结论都是**离线**结论（生成 / 拟合 / 渲染 / 度量），"未证"的地方见 §7。

## 0. 一句话

把 MIT 光谱胶片引擎 **`JanLohse/spectral_film_lut`** 支持的 **32 支胶片**（30 支彩色负片 + 2 支黑白）
全部算成 33³ `.cube`，再用 `tools/cube2novalut.py --fit` 转成 GX9 的 **2948 B `NOVALUT.BIN`** 卡表。
**32/32 支过 24 dB 闸门，0 支失败**。每支都有屏幕名（≤8 字符）、来源、参数、PSNR
与"和恒等表的偏移"，可以整套留着按需换。

## 1. 来源与许可（重要）

| 项 | 内容 |
|---|---|
| 引擎 | [JanLohse/spectral_film_lut](https://github.com/JanLohse/spectral_film_lut) — **MIT**，`Copyright (c) 2026 Jan Lohse`，commit `ab50bea7e67bece2156e3f3659af159991b05530` |
| 许可原文 | `LICENSE-spectral_film_lut.txt`（从引擎仓库原样复制，**再分发时必须带上**） |
| 胶片数据 | 引擎内置的 **Kodak / Fuji / Agfa 公开数据手册数字化**（特性曲线、光谱灵敏度、染料密度等） |
| 我们改了什么 | **没有改引擎代码**；只在外面加了统一的黑白点归一化、3×3×3 表平滑、`.cube` 写出和卡表转换 |

**对外口径（只能这么说）：**

> ✅ "基于公开的胶片数据手册，用 MIT 许可的光谱模拟引擎生成的近似。"
>
> ❌ "官方 LUT" / "实测扫描" / "柯达授权" / "官方胶片模拟"

## 2. 每支产物

```
<id>/
  ├─ NOVALUT.BIN            2948 B 卡表（magic NVLUTBIN / 729×9³ YCbCr / CRC / 内容 hash serial）
  ├─ <id>.cube              33³ 立方（35937 行）
  ├─ NOVALUT.BIN.meta.json  转换参数 + 拟合信息 + PSNR + 本库字段（屏幕名/ΔY/ΔC/checks）
  └─ 说明.txt               来源 / 参数 / PSNR / 与恒等的偏移 / 怎么用
```

库级文件：

```
metrics.json                 32 支逐支指标（PSNR / ΔY / ΔC / sha256 / checks ...）
library.json                 汇总：通过数、ΔY top3/bottom3、近重复对、屏幕名规则
INDEX.md                     一张表：屏幕名 / id / 品牌 / 型号 / ISO / 类型 / PSNR / ΔY / ΔC / 通过
verify.json                  独立复核结果（两个校验器 + sha256 + 断言 + 重跑一致性）
contact-sheet.png            32 支同一张测试图的效果拼图（可选，视觉索引）
LICENSE-spectral_film_lut.txt  MIT 原文
```

## 3. 命名

- 目录 / id：`<品牌>-<型号>-<ISO>[-<光型>][-bw]`，全小写、连字符、无空格。
  例：`kodak-portra400-400`、`kodak-5207-250d-250`、`fuji-pro160c-160`、`kodak-trix400-400-bw`。
- 屏幕名（≤8 字符，`[A-Z0-9]`）：唯一口径是工作区内的屏幕名表（未随仓库发布）；`INDEX.md` 与 `metrics.json`
  都有 `screen` 列/字段。**待确认：`kodak-5247ii-100`**（`LOOK-NAMES.md` 未覆盖 5247 II，本库暂用 `5247II`）。

## 4. 参数（32 支完全一致）

```
mode=full, print=None（数字反相扫描，不经印片）, inversion=True, inversion_gamma=3.0
input_colorspace=sRGB, output_gamut=Rec. 709, output_gamma=sRGB
exp_kelvin=6500, projector_kelvin=6500, exp_comp=0, tint=0
dye_inhibition=0.5, color_masking=0.5, push_pull=0, white_clip=on
采样：33³ 均匀 RGB 晶格
后处理（每支同一条，无逐片手调）：
  1) 色阶：黑点（引擎表角均值）→ 0.012，表最大值 → 0.975
  2) 3×3×3 可分离平滑 (1/4, 1/2, 1/4)，边界复制（只作用于表，抑制 9³ 承载不了的高频）
  3) 黑白片：三通道取均值 → 真灰阶（卡表 Cb=Cr=32）
卡表：tools/cube2novalut.py --fit --gamut auto（9³ 最小二乘，YCbCr 晶格）
```

**为什么不做逐片手调**：32 支逐片手调等于 32 个主观意见，不是库。统一的收尾让"差异只来自胶片数据"，
这也是它能当**基准库**用的原因。Vision3 250D/500T 那份带手工分离调色的版本在 `recipes/vision3/`，
口径不同，两者不要混用。

## 5. 验证（每支都过）

| # | 闸门 | 结果 |
|---|---|---|
| ① | `psnr9_fit ≥ 24 dB` | 32/32 过，0 失败（失败会标 FAIL，不隐藏） |
| ② | 从零重跑 BIN sha256 一致 | 见 `verify.json` 的 `repro` 段（第二次独立生成，逐支比对） |
| ③ | 两个校验器 `--inspect` 都过 | `tools/cube2novalut.py --inspect` + `tools/gen_lut_bin.py --inspect`（magic/CRC/serial） |
| ④ | 黑白片 Cb/Cr = 32 | Tri-X 400 / 5222 的卡表 Cb、Cr 全部 = 32（偏差 0） |
| ⑤ | 彩色片 ΔY > 0.5 | 全部满足（见 INDEX 的 ΔY 列） |

## 6. 怎么装到卡上

```
1) 选一支：把 <id>/NOVALUT.BIN 拷到 SD 卡根目录，文件名必须正好是 NOVALUT.BIN
   （卡上只有这一张表；要换片就换文件）
2) NOVAHOLD.CFG 里：LUTHOOK=1  LUTSTR=4
3) 菜单 Looks 页的 "LUT strength" 可 0/25/50/75/100% 调强度
4) 真机行为未验证（见 §7）
```

## 7. 限制与"未证"

1. **真机未跑**：没有在 GX9 上验证过任何一支；只保证 2948 B 格式、CRC、serial、9³ 表对源 cube 的
   psnr9 ≥ 24 dB。
2. **不是官方/实测**：数据是公开数据手册的数字化 + 物理模拟，和真实冲洗/扫描会有差异；老片
   （1950–1980）手册精度有限。
3. **9³ 承载不了高饱和**：卡表每轴只有 9 个点，强 look 在极端饱和区会有可见误差（p99 见 metrics）。
4. **引擎在 6500 K 下把日光/钨丝片都归一到中性**：所以 5219/5213/5277 等钨丝片的"暖"不会像
   实拍钨丝灯那样强；要更强暖调需要额外的 look op（本库刻意不做）。
5. **与 `recipes/vision3/` 的 250D/500T 不是同一份文件**：本库是统一口径（无手工分离调色），
   那两份是 hand-tuned 版本；同源、同引擎参数，但 ops 不同。
6. **屏幕名**：`5247II` 是暂定（表未覆盖），其余 31 个都来自工作区内的屏幕名表。

## 8. 复现

```bash
# 1) 引擎（MIT）。为保证可复现，钉住 commit；依赖装进当前环境或独立 venv
git clone https://github.com/JanLohse/spectral_film_lut engine
git -C engine checkout ab50bea7e67bece2156e3f3659af159991b05530
python -m pip install numpy scipy colour-science numba imageio pillow matplotlib networkx opencv-python

# 2) 从零生成 32 支（不读任何缓存；约 1–2 分钟）
python recipes/spectral-all/build_spectral_all.py --sfl-src engine/src

# 3) 独立复核（两个校验器 + 断言 + 与第二次生成的 sha256 比对）
python recipes/spectral-all/build_spectral_all.py --out .tmp_spectral32/repro --no-sheet --sfl-src engine/src
python verify_spectral_all.py --dir recipes/spectral-all --repro-dir .tmp_spectral32/repro

# 4) 单支重跑
python recipes/spectral-all/build_spectral_all.py --only kodak-portra400-400 --sfl-src engine/src
```

本机这次用的是 `.tmp_spectral32/`（scratch 目录，可能被清理）：`src/` = 引擎源码拷贝，`venv/` = 依赖。
引擎也可以直接 `pip install spectral_film_lut`，但 PyPI 版本未必等于 commit `ab50bea7…`，
跨版本重跑不保证 BIN 一致（本次 32/32 一致是在同一 commit 下验证的）。

`build_spectral_all.py` 只读 `out/luts/build/mklooks.py`、`out/luts/build/renderlib.py`、
`tools/cube2novalut.py`，**不写** `repo/`、`out/luts/`、`_todo.json`、`recipes/vision3/`。

<!-- VERIFY-BEGIN -->
## 9. 验证结果（`verify_spectral_all.py`，对交付文件独立复算）

| 闸门 | 结果 |
|---|---|
| ① psnr9_fit ≥ 24 dB | 32/32 |
| ② 从零重跑 BIN sha256 | 32/32 BIN 逐字节一致 |
| ③ 两个 `--inspect`（magic/CRC/serial） | 32/32 |
| ④ 黑白 Cb=Cr=32 | 2/2 |
| ⑤ 彩色 ΔY>0.5 | 30/30 |
| 近重复（ΔE76 < 1） | `kodak-5203-50d-50`/`kodak-5213-200t-200` 0.93 |

复核明细见 `verify.json`；`verify.json` 之外的目录不被本脚本写入。
<!-- VERIFY-END -->
