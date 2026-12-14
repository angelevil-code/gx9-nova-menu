# spectral-all — 32 支胶片卡表索引

> 生成物：`NOVALUT.BIN`（2948 B, 9³ YCbCr 卡表）、`<id>.cube`（33³）、`NOVALUT.BIN.meta.json`、`说明.txt`。
> 数据来源：JanLohse/spectral_film_lut（**MIT**）对 Kodak / Fuji / Agfa **公开数据手册**的数字化 + 光谱管线。**不是官方 LUT，也不是实测扫描。**
> 引擎参数全部相同：exp_kelvin 6500 / dye_inhibition 0.5 / color_masking 0.5 / push_pull 0；每支只做统一的黑白点归一化 + 3×3×3 表平滑。

## 汇总

| 项 | 值 |
|---|---|
| 总数 | 32 |
| 过 24 dB 闸门 | **32** |
| 失败 | 0 |
| 屏幕名规则 | `^[A-Z0-9]{1,8}$`，32/32 合规 |
| 最接近的一对 | `kodak-5203-50d-50` / `kodak-5213-200t-200`：ΔE76 0.93 |
| 近重复（ΔE76 < 1） | `kodak-5203-50d-50`/`kodak-5213-200t-200` 0.93 |

ΔY 最弱三支：`kodak-5277-320t-320` 11.34，`kodak-exr5248-100t-100` 12.38，`fuji-pro160s-160` 12.79

ΔY 最强三支：`kodak-5222-250-bw` 47.14，`kodak-trix400-400-bw` 41.44，`kodak-5247-16` 19.10

> **屏幕名待确认**：`kodak-5247ii-100` 未在工作区屏幕名表里覆盖，本库暂用 `5247II`，请确认后统一改名。

## 全部 32 支

| # | screen name (≤8) | id | 品牌 | 型号 | ISO | 类型 | 光型 | 分组 | PSNR fit | ΔY | ΔC | 通过 | 备注 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `P160` | `kodak-portra160-160` | Kodak | Kodak Portra 160 | 160 | 彩色 | — | Kodak 彩色负片 | 35.86 | 15.27 | 6.06 | ✅ |  |
| 2 | `PORTRA4` | `kodak-portra400-400` | Kodak | Kodak Portra 400 | 400 | 彩色 | — | Kodak 彩色负片 | 34.64 | 16.62 | 5.56 | ✅ |  |
| 3 | `PORTRA8` | `kodak-portra800-800` | Kodak | Kodak Portra 800 | 800 | 彩色 | — | Kodak 彩色负片 | 34.55 | 16.94 | 5.34 | ✅ |  |
| 4 | `UMAX400` | `kodak-ultramax400-400` | Kodak | Kodak Ultramax 400 | 400 | 彩色 | — | Kodak 彩色负片 | 34.67 | 16.51 | 5.13 | ✅ |  |
| 5 | `GOLD200` | `kodak-gold200-200` | Kodak | Kodak Gold 200 | 200 | 彩色 | — | Kodak 彩色负片 | 34.16 | 17.27 | 5.73 | ✅ |  |
| 6 | `EKTAR100` | `kodak-ektar100-100` | Kodak | Kodak Ektar 100 | 100 | 彩色 | — | Kodak 彩色负片 | 34.18 | 16.97 | 5.85 | ✅ |  |
| 7 | `VCIII` | `kodak-vericolor3-160` | Kodak | Kodak Vericolor III | 160 | 彩色 | — | Kodak 彩色负片 | 33.73 | 15.82 | 3.67 | ✅ |  |
| 8 | `AEROCLR` | `kodak-aerocolor-125` | Kodak | Kodak Aerocolor IV 2460 | 125 | 彩色 | — | Kodak 彩色负片 | 33.56 | 18.87 | 3.17 | ✅ |  |
| 9 | `5203` | `kodak-5203-50d-50` | Kodak | Kodak Vision3 50D 5203 | 50 | 彩色 | 日光 | Kodak 电影负片 | 35.57 | 14.64 | 2.98 | ✅ | 近重复 `kodak-5213-200t-200` ΔE76 0.93 |
| 10 | `5206` | `kodak-5206-200d-200` | Kodak | Kodak Verita 200D 5206 | 200 | 彩色 | 日光 | Kodak 电影负片 | 35.50 | 15.85 | 5.85 | ✅ |  |
| 11 | `250D` | `kodak-5207-250d-250` | Kodak | Kodak Vision3 250D 5207 | 250 | 彩色 | 日光 | Kodak 电影负片 | 34.79 | 15.47 | 3.05 | ✅ |  |
| 12 | `5213` | `kodak-5213-200t-200` | Kodak | Kodak Vision3 200T 5213 | 200 | 彩色 | 钨丝 | Kodak 电影负片 | 35.74 | 14.83 | 2.94 | ✅ | 近重复 `kodak-5203-50d-50` ΔE76 0.93 |
| 13 | `500T` | `kodak-5219-500t-500` | Kodak | Kodak Vision3 500T 5219 | 500 | 彩色 | 钨丝 | Kodak 电影负片 | 35.35 | 15.14 | 3.09 | ✅ |  |
| 14 | `5247` | `kodak-5247-16` | Kodak | Kodak 5247 | 16 | 彩色 | 日光 | Kodak 电影负片 | 34.14 | 19.10 | 5.67 | ✅ |  |
| 15 | `5247II` | `kodak-5247ii-100` | Kodak | Kodak 5247 II | 100 | 彩色 | 日光 | Kodak 电影负片 | 34.72 | 15.77 | 3.09 | ✅ | 屏幕名暂定 |
| 16 | `5248` | `kodak-5248-25` | Kodak | Kodak 5248 | 25 | 彩色 | 日光 | Kodak 电影负片 | 33.71 | 17.32 | 4.78 | ✅ |  |
| 17 | `5250` | `kodak-5250-50` | Kodak | Kodak 5250 | 50 | 彩色 | 日光 | Kodak 电影负片 | 33.91 | 19.09 | 6.07 | ✅ |  |
| 18 | `5277` | `kodak-5277-320t-320` | Kodak | Kodak Vision 320T 5277 | 320 | 彩色 | 钨丝 | Kodak 电影负片 | 35.40 | 11.34 | 2.80 | ✅ |  |
| 19 | `5293` | `kodak-5293-200t-250` | Kodak | Kodak EXR 200T 5293 | 250 | 彩色 | 钨丝 | Kodak 电影负片 | 35.32 | 13.69 | 3.97 | ✅ |  |
| 20 | `EXR5248` | `kodak-exr5248-100t-100` | Kodak | Kodak EXR 100T 5248 | 100 | 彩色 | 钨丝 | Kodak 电影负片 | 35.34 | 12.38 | 3.42 | ✅ |  |
| 21 | `C200` | `fuji-c200-200` | Fujifilm | Fuji C200 | 200 | 彩色 | — | Fuji | 34.62 | 13.75 | 5.27 | ✅ |  |
| 22 | `ETERNA` | `fuji-eterna500-500` | Fujifilm | Fuji Eterna 500 | 500 | 彩色 | 钨丝 | Fuji | 35.41 | 13.28 | 4.14 | ✅ |  |
| 23 | `ETRNVIV` | `fuji-eterna500vivid-500` | Fujifilm | Fuji Eterna 500 Vivid | 500 | 彩色 | 钨丝 | Fuji | 34.89 | 13.06 | 3.73 | ✅ |  |
| 24 | `NATURA` | `fuji-natura1600-1600` | Fujifilm | Fuji Natura 1600 | 1600 | 彩色 | — | Fuji | 33.86 | 16.42 | 4.16 | ✅ |  |
| 25 | `160C` | `fuji-pro160c-160` | Fujifilm | Fuji Pro 160C | 160 | 彩色 | — | Fuji | 34.78 | 12.97 | 6.59 | ✅ |  |
| 26 | `160S` | `fuji-pro160s-160` | Fujifilm | Fuji Pro 160S | 160 | 彩色 | — | Fuji | 35.84 | 12.79 | 7.25 | ✅ |  |
| 27 | `400H` | `fuji-pro400h-400` | Fujifilm | Fuji Pro 400H | 400 | 彩色 | — | Fuji | 35.07 | 14.58 | 8.73 | ✅ |  |
| 28 | `REALA` | `fuji-superiareala-100` | Fujifilm | Fuji Superia Reala | 100 | 彩色 | — | Fuji | 34.31 | 13.87 | 5.37 | ✅ |  |
| 29 | `SXTRA400` | `fuji-superiaxtra400-400` | Fujifilm | Fuji Superia X-Tra 400 | 400 | 彩色 | — | Fuji | 34.59 | 14.43 | 3.61 | ✅ |  |
| 30 | `VISTA` | `agfa-vista100-100` | Agfa | Agfa Vista 100 | 100 | 彩色 | — | Agfa | 34.43 | 13.89 | 5.24 | ✅ |  |
| 31 | `TRIX400` | `kodak-trix400-400-bw` | Kodak | Kodak Tri-X 400 | 400 | 黑白 | — | 黑白 | 42.04 | 41.44 | 0.00 | ✅ | Cb/Cr=32 |
| 32 | `5222` | `kodak-5222-250-bw` | Kodak | Kodak 5222 | 250 | 黑白 | — | 黑白 | 42.50 | 47.14 | 0.00 | ✅ | Cb/Cr=32 |

## 指标定义（8-bit 单位，17³ RGB 网格）

- **PSNR fit**：卡表（9³ YCbCr，最小二乘拟合）对源 33³ `.cube` 的 psnr9_all，闸门 ≥ 24 dB。
- **ΔY**：`mean |Y_out − Y_in|`（BT.601 Y），表示这条 look 对亮度曲线的改动强度。
- **ΔC**：中性轴（灰阶）上的 `mean sqrt((Cb−128)²+(Cr−128)²)`，表示色偏/色度改动强度；黑白片要求 < 2（本库全部为 0）。
- **mean_de76_vs_original / de76_vs_identity**：look 输出 vs 恒等表（原始图）在 17³ 网格上的平均 ΔE76。
- **近重复**：两支 look 的输出互相 ΔE76 < 1，说明数据/响应几乎相同（见备注）。
- **通过** = PSNR 闸门 + 两个校验器（magic/CRC/serial）+ 类型断言（彩色 ΔY>0.5 / 黑白 Cb=Cr=32）全过。

详见 `README.md`、`metrics.json`、`library.json`、`verify.json`。
