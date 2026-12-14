# vision3 —— 8 条 look（v2 = MIT 光谱引擎基底 + 角色层）

一条 = 一张 SD 卡（固件固定读 `a:\NOVALUT.BIN`）。**不是 Kodak 官方 LUT，也不是实测扫描**：
基底是 [`spectral_film_lut`](https://github.com/JanLohse/spectral_film_lut)（MIT）对 **Kodak 公开
数据手册**的模拟，上面再加一层**角色层**（我们自己加的对比/饱和/白平衡/分离调色，每维 ≤ ±15%），
让八支在相机上一眼能分开。仅作研究/个人试验用途。

| 目录（v2 交付） | 胶片 | 一句话 | psnr9_fit | 槽位 |
|---|---|---|---|---|
| `v2/portra-400/` | Kodak Portra 400 | 暖皮、低对比、阴影微品红 | **34.89 dB** | 槽 0 |
| `v2/portra-800/` | Kodak Portra 800 | 比 400 更暖、对比略高、高感"厚"感 | **34.60 dB** | 槽 1 |
| `v2/ultramax-400/` | Kodak UltraMax 400 | 消费片：饱和高、对比强、暖 | **33.70 dB** | 槽 2 |
| `v2/trix-400/` | Kodak Tri-X 400 | 经典黑白（纯灰，Cb/Cr 恒 = 32） | **42.21 dB** | 黑白位 |
| `v2/250d-5207/` | Kodak Vision3 250D | 日光电影负片：低对比、阴影微青 | **35.04 dB** | 已有 |
| `v2/500t-5219/` | Kodak Vision3 500T | 钨丝灯：暖、青阴影、品红高光 | **35.50 dB** | 已有 |
| `v2/gold-200/` | Kodak Gold 200 | 金黄暖调、中间调厚 | **33.84 dB** | 备用 |
| `v2/ektar-100/` | Kodak Ektar 100 | 极高饱和、偏冷、高对比 | **33.26 dB** | 备用 |

- **v1（纯引擎）完整保留**在 `recipes/vision3/<id>/` 做对照：六支彩色两两只差 1.1–4.6/255，
  相机上看不出区别，所以才有 v2。**两版的 Tri-X 卡表逐字节相同**（`60d139d4…`）。
- v2 两两距离（28 对）最小 **10.18/255**（`portra-800 | ultramax-400`），全部 ≥ 8 的闸门；
  见 `pairwise-v2.tsv`。`contact-sheet-v2.png` 是八支缩略总览（能一眼看出不同）。
- 逐支的「引擎基底 + 角色层 + 依据」都写在各自的 `说明.txt` 里。

## 装到卡上（两条命令）

```bat
:: 1) 把表写到卡根（X: 换成卡的盘符；卡插电脑，里层应有 DCIM\）
copy /Y recipes\vision3\v2\portra-400\NOVALUT.BIN  X:\NOVALUT.BIN

:: 2) 确认卡上的 NOVAHOLD.CFG 开着 LUT 钩子（标准装机自带这两行，没有才补）
findstr /C:"LUTHOOK=1" /C:"LUTSTR=4" X:\NOVAHOLD.CFG
```

- 第 1 条：**文件名必须正好是 `NOVALUT.BIN`**（固件里写死 `a:\NOVALUT.BIN`）；换 look 就是换这个文件。
- 第 2 条：两行都在就不用改；**不要整个重写 `NOVAHOLD.CFG`**（里面还有 KEYADDR / SAFE / IDGATE 等装机参数）。
- 换完安全弹出、插卡开机（没反应就关机再开一次）。菜单 `LUT strength` 可 0/25/50/75/100% 调强度。

## 选哪支

- 白天/日常人像 → `portra-400`；弱光/室内人像 → `portra-800`
- 街拍/浓色 → `ultramax-400`；金黄日系 → `gold-200`；风景高饱和 → `ektar-100`
- 电影感：日光 `250d-5207`；钨丝灯/夜戏 `500t-5219`
- 黑白 → `trix-400`（纯灰：729 个卡表节点 Cb/Cr 全部 = 32，渲染平均 Lab C* = 0.000）

## 复验

```bash
python tools/cube2novalut.py --inspect recipes/vision3/v2/trix-400/NOVALUT.BIN
python tools/gen_lut_bin.py  --inspect recipes/vision3/v2/portra-400/NOVALUT.BIN
sha256sum recipes/vision3/v2/*/NOVALUT.BIN
python recipes/vision3/build_character.py     # 28 对 < 8/255 时退出码 1
```

## 文件

```
recipes/vision3/
  NOTES.md                      来源 / 许可 / 参数 / 公式 / 验证 / 角色层(§12) / 声明
  README.md                     本文件
  build_vision3.py              v1 生成器：纯引擎 + 归一化 + 平滑
  build_character.py            v2 生成器：v1 基底 + 角色层（内置 ≥8/255 闸门）
  metrics.json / pairwise.tsv / contact-sheet.png         v1（对照）
  metrics-v2.json / pairwise-v2.tsv / contact-sheet-v2.png v2（交付）
  LICENSE-spectral_film_lut.txt 上游 MIT 许可证原文
  <id>/…                         v1（纯引擎，对照用）
  v2/<id>/NOVALUT.BIN            v2 卡表（2948 B）
  v2/<id>/NOVALUT.BIN.meta.json  侧车（标题 / sha256 / serial / 拟合参数）
  v2/<id>/<id>.cube              v2 33³ 源表（35937 行）
  v2/<id>/说明.txt               引擎基底 + 角色层逐条 + 依据 + psnr9 + 怎么用
  v2/<id>/preview.png            2×2 对比图
```

> **未上机**：以上都是离线结论（格式 / CRC / 拟合 PSNR / 渲染 / 节点距离），没有在 GX9 上跑过。
> **公开面只有生成脚本与说明**：本 `README.md`、`NOTES.md`、两个生成器、上游 MIT 许可证。
> `NOVALUT.BIN` 卡表 / `.cube` / 预览图不随仓库分发 —— 用脚本自己生成（依赖 MIT 许可的
> [`spectral_film_lut`](https://github.com/JanLohse/spectral_film_lut) 与它内置的公开数据手册数字化）。
