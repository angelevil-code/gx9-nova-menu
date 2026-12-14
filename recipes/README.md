# recipes —— look 是怎么算出来的（生成脚本与说明）

这里放**把一支胶片变成 2948 B 卡表**的那套脚本，**不放卡表本身**。

`NOVALUT.BIN`（相机认的 729 节点 / 9³ 表）由这些脚本在你自己的机器上生成；成品表不随仓库分发 ——
基底是公开胶片数据手册的数字化，脚本是我们自己的。

| 目录 | 是什么 | 入口 |
|---|---|---|
| [`vision3/`](vision3/) | 六支成品的配方：MIT 光谱引擎基底 + 一层"角色层"（对比 / 饱和 / 白平衡 / 分离调色，每维 ≤ ±15%，让几支在相机上一眼能分开） | `build_vision3.py`（纯引擎基底，对照用）· `build_character.py`（角色层，内置"任意两支至少差 8/255"的闸门） |
| [`spectral-all/`](spectral-all/) | 32 支胶片的批量库（30 支彩色 + 2 支黑白），32/32 过 24 dB 闸门 | `build_spectral_all.py` |

## 依赖

- 上游引擎 [`JanLohse/spectral_film_lut`](https://github.com/JanLohse/spectral_film_lut) —— **MIT**，
  `Copyright (c) 2026 Jan Lohse`，commit `ab50bea7e67bece2156e3f3659af159991b05530`。
  许可证原文在两个子目录里各存一份（`LICENSE-spectral_film_lut.txt`）—— **再分发必须带上**。
- Python 3 + `numpy`；`33³ .cube → 2948 B 卡表` 用本仓库的 [`tools/cube2novalut.py`](../tools/cube2novalut.py) `--fit`。
- 两个生成器还会读工作区里的 `out/luts/build/mklooks.py` 与 `renderlib.py`（渲染 / 配方库，
  `out/` 不进仓库）。

## 两步

```sh
# 1) 算 33³ 立方（脚本自己去调上游引擎；--raw-dir 是它的缓存目录，--out 是产物目录）
python recipes/vision3/build_character.py --raw-dir out/raw --out out/vision3 --only portra-400

# 2) 拟合成相机认的 9³ 卡表（2948 B，magic NVLUTBIN + CRC32）
python tools/cube2novalut.py out/vision3/portra-400/portra-400.cube -o NOVALU0.BIN --fit --meta
```

- `build_*` 脚本生成时会**自己调用** `cube2novalut.py --fit`；上面第 2 步只是把同一步单独跑一次、方便核对。
- 脚本用 `ROOT = HERE.parents[1]` 推导仓库根，所以它们必须待在**仓库根下第二层**
  （`recipes/<名字>/`）。挪到别处（例如 `tools/xxx/`）会让 `ROOT` 指错。
- **发布版与工作区版的差别只有字符串**：把 `private/…` 这样的内部路径改成 `recipes/…`、
  把内部表名改成"屏幕名表（未随仓库发布）"，共 31 处，**逻辑、行数、参数一字未动**
  （`python -m py_compile` 通过；两侧的差可用 `diff` 逐行核对）。
- **不能在干净克隆里一条命令跑完**：两个生成器依赖工作区里的 `out/luts/build/`（渲染与配方库）
  和 `.tmp_*` 缓存，`out/` 不进仓库。这里给的是"我们怎么算的"的完整过程，不是一键复现包；
  要复算六支卡表，见 `reports/` 里对应的构建记录。
- 我们的卡表会在 serial 的最高字节留 `'G'`（0x47）当标记，`python tools/tag_lut.py --check <file>`
  能看出来 —— 这一位固件不比较、也不在 CRC 覆盖范围内，所以不改变画面。

## 口径（只能这么说）

> ✅ "基于公开的胶片数据手册，用 MIT 许可的光谱模拟引擎生成的近似，外面加了我们自己的角色层。"
>
> ❌ "官方 LUT" / "实测扫描" / "柯达或松下授权" / "官方胶片模拟"
