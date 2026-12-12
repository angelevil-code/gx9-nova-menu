# 从 `.cube` 到卡上的 `NOVALUT.BIN`：转换器 + 12 条现成 look + 两张试用卡

> 2026-12-12 · 交付 `tools/cube2novalut.py`、`out/luts/`、`tools/mk_lut_cards.py`
> 证据等级沿用项目口径：**A** = 逐字节/逐节点复算且脚本可复现；**B** = 由 A 直接推出；
> **未证** = 没做过。本报告**没有任何一条**来自真机。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| 转换器能精确复现现有两张表吗？ | **能。** 恒等 `.cube`（33³）→ 与 `gen_lut_bin.py --identity` **逐字节相同**；反相 `.cube`（33³，HDR）→ 与已上机的 `out/lut-jpeg-test/NOVALUT.BIN` **逐字节相同**（sha256 `6cbcb8ad…89408`）。两者都要求 `--serial` 显式给老表的 serial，否则只有 24..27 这 4 个字节不同（见 §4）。 |
| 做了几条 look？ | **12 条**：`kodak-2383` / `fuji-3510` / `bleach-bypass` / `teal-orange` / `warm-vintage` / `cool-cinema` / `mono-high-contrast` / `mono-soft` / `lifted-fade` / `punchy` / `portra-400` / `cross-process`。每条 `.cube` + `NOVALUT.BIN` + 说明 + 对比图。 |
| 用户怎么换 look？ | 现成卡在桌面：`GX9卡-LUT-柯达2383`、`GX9卡-LUT-黑白硬`（各 5 个文件，拷到 SD 卡根目录即可；取景画面直接变）。其余 10 条一条命令出卡：`python tools/mk_lut_cards.py --all`。载荷只认固定文件名 `a:\NOVALUT.BIN`，**一条 look 一张卡**，同卡不能多选；强度用菜单 `LUT strength` 0/25/50/75/100% 现场调。 |
| 表到底多大？ | **729 节点 = 9³**，不是 33³，也没有更大的路径。上游 `lut3d.h:23` `LUT3D_NODES 729`；载荷 `parse_card()` 硬性要求 `nodes == 729`、长度 2948 B。33³ `.cube` 必须重采样到 9³。 |
| 验证了多少条？ | **333 条**（转换器自检 38 + 库验证 295），0 失败。另有出卡工具 40 条（含 unicorn 启动、逐节点比对、签名 serial 比对、LUTSTR 0..4 扫描），0 失败；`--all` 批量路径另跑过 12 张卡共 76 条检查（临时目录，已删）。 |
| 上机了吗？ | **没有。** 12 条 look / 两张卡全部只有离线证据。反相卡 `GX9卡-LUT直通` 是已真机验证的同一载荷、同一格式，本库只换表。 |

---

## 1. 交付物

| 路径 | 内容 |
|---|---|
| `tools/cube2novalut.py` | `.cube → NOVALUT.BIN` 转换器；`--selftest` 38 条、`--inspect`、`--explain` |
| `tools/mk_lut_cards.py` | 一条 look → 一张卡；`--looks id,...` / `--all`；含 unicorn 离线验收 |
| `out/luts/<id>/<id>.cube` | 33³ 标准 `.cube`（TITLE / DOMAIN_MIN/MAX 齐全） |
| `out/luts/<id>/NOVALUT.BIN` | 2948 B 卡表，serial = 表内容 SHA-256 前 4 字节 |
| `out/luts/<id>/说明.txt` | 一句话 + 参数 + 用法 |
| `out/luts/preview-<id>.png` | 2×2 对比：原图 / 源 33³ / 卡表 9³ / 卡表与源差 ×4 |
| `out/luts/preview-all.png` | 12 条 contact sheet |
| `out/luts/LOOKS.tsv`、`README.md`、`cards-manifest.txt` | 索引、用法、桌面卡清单 |
| `out/luts/_tests/{identity,invert}.cube` | 两张参考 fixture（恒等 / 反相 HDR） |
| `out/luts/build/{mklooks,mkfixtures,renderlib,verify_library}.py` | 生成与验证代码（可重跑） |
| `out/luts/build/verify.log`、`library-stats.json` | 295 条逐条记录 + 每条 look 指标 |
| 桌面 `GX9卡-LUT-柯达2383`、`GX9卡-LUT-黑白硬` | 两张试用卡（每张 5 个文件） |

没有改 `port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、`verify_all.sh`、任何已有卡目录；
新增写入只有 `tools/cube2novalut.py`、`tools/mk_lut_cards.py`、`out/luts/**`、
`reports/lut-library-2026-12-12.md` 和上面两张新卡。

---

## 2. 表格式与“就是 9³”的证据

### 2.1 文件格式（2948 B，逐字段）

| off | size | 值 | 依据 |
|---|---|---|---|
| 0 | 8 | `"NVLUTBIN"` | `navv28/lut_hook.h:64-71` |
| 8 | 2 | version = 1 | `lut_hook.c:283` |
| 10 | 2 | header size = 32 | `lut_hook.c:284` |
| 12 | 4 | nodes = 729 | `lut3d_lite.h:47`、`lut_hook.c:287` |
| 16 | 4 | mode = 7（custom） | `lut_hook.c:288` |
| 20 | 4 | flags = 7（b0|b1|b2） | `lut_hook.c:289`、`lut3d_lite.c:110` |
| 24 | 4 | serial → section `+0xB70` 签名 | `lut3d_lite.c:79-97` |
| 28 | 4 | crc32(bytes[32:2948]) | `lut_hook.c:290-292` |
| 32 | 2916 | 729 × {u16 Y, u16 Cr\|Cb<<6} | `lut3d_lite.c:15-47` |

`parse_card()`（`navv28/lut_hook.c:279-299`）对 magic/version/hdr/nodes/mode/flags/CRC 任何一项
不符返回 `0x68`，节点越界返回 `0x69`。转换器的 `--inspect` 与 `parse()` 逐条复刻这些判据，
`gen_lut_bin.py --inspect` 也会接受本库所有 BIN（12/12）。

### 2.2 为什么只能是 9³

* 上游 `repo/developer/src/lut3d.h:16-24`：**729 entries × 3 bytes {Y,Cb,Cr}，每个 0..63**；
  `LUT3D_PACKED_U16 = 2 × 729` → 2916 B。
* pack 是 8 个奇偶子格：125/100/100/80/100/80/80/64 = 729，组顺序 `{0,4,1,2,5,6,3,7}`
  （上游 `lut3d.c:23-47`，`navv28/lut3d_lite.c` 逐字节 port）。
* 载荷侧没有“更大表”的代码路径：`parse_card()` 只接受 `nodes == 729`，`lut3d_apply_packed()`
  只写 729 个 u16；`lutc.c` 的强度混合也写死 729。
* **结论**：`.cube` 不论 33³ 还是 65³，都必须三线性重采样到 9³。9³ 每轴只有 9 个采样，
  强 look 的中间过渡一定比 33³ 源表粗 —— 这是格式上限，不是转换误差。

---

## 3. 转换器：坐标系，以及 604/729 的坑

### 3.1 相机侧不是 RGB 立方

`lut3d.h:18-19` 的恒等表约定：每个轴的输入是 8-bit code `32*n`（n=8 时 255），
Y 和 Cb/Cr 都一样；chroma 中性 = n=4 = code 128；恒等 entry = `{8*iy, 8*icb, 8*icr}` 截到 63。
把 729 个格子点反算成 RGB 后，**608 个落在 RGB 色域之外**，最远 226.8/255：

```
(Y=255, Cb=0, Cr=0)  ->  RGB = (75.5, 390.2, 28.2)
(Y=0,   Cb=0, Cr=255)->  RGB = (257.7, -91.1, 0)
```

标准 `.cube` 只定义 RGB [0,1]³。色域外怎么取值，决定了转换器的全部差异。实测三种：

| 模式 | 语义 | 恒等 33³ → 9³ 的结果 |
|---|---|---|
| `clip` | 位置夹到立方体边界，取边界 LUT 值（`gen_lut_bin.py` 的行为） | **604/729 个节点对不上**恒等表 |
| `delta` | 越界点 = 未夹颜色 + (LUT(夹后) − 夹后) | **729/729 精确**；默认 |
| `extend` | 位置与值都线性外推，允许 .cube 值超出 0..1（HDR） | **729/729 精确** |

`clip` 下恒等表都对不上不是“转换器坏了”：那是把 YCbCr 表硬塞进 RGB 立方体的必然损失；
`gen_lut_bin.py` 的注释也承认只处理 17³/33³ 的采样。要逐字节兼容 `gen_lut_bin.py` 就用
`--gamut clip`，要恒等精确就用默认 `delta`。

### 3.2 量化与实现

输出用 NOVA `cube.c` 的整数算术（与 `gen_lut_bin.py` 相同）：
`Y=(19595R+38470G+7471B)>>16`、`Cb=128+(B−Y)·36984>>16`、`Cr=128+(R−Y)·46745>>16`，
再 `v6 = clamp((t + 2<<16) >> 18, 0, 63)`（即 round(code/4)）。
`--selftest` 用 8 张随机表比对 `gen_lut_bin.pack_nodes()`，并用随机 `.cube` 比对
`gen_lut_bin.cube_to_table()`，均逐字节一致。

### 3.3 serial 与 title

* `serial = SHA-256(2916 B packed)[0:4]`（小端）。改一个节点 → serial 变（实测
  `0x1773710F → 0x9A8338BB`），这正是固件重新加载表的条件（`lut3d.h:29-32`）。
  与 0 / `0x4E564C31` / `0x5449564E` / `0x4E563236` 撞车时确定性地异或一次，避开“跳过上传”。
* 2948 B 格式**没有 title 字段**（32 B 头全部占满）。`--title` 只写侧车
  `NOVALUT.BIN.meta.json` 并打印；往 BIN 里塞标题会让 `parse_card()` 以 `0x68` 拒收。

---

## 4. 精确复现现有两张表（A 级）

### 4.1 恒等表

```
$ python tools/cube2novalut.py out/luts/_tests/identity.cube \
      -o identity.bin --gamut delta --serial 0x4E564C31
$ python tools/gen_lut_bin.py --identity --out identity.gen.bin --serial 0x4E564C31
$ cmp identity.bin identity.gen.bin   ->  identical
```

结果：2948 B，crc32 `0xB67FBA24`，sha256
`ea6f3da56aab9b00458c6ae060522a55a2c06a79b70c60a27365221f06f275f9`，
与 `gen_lut_bin.py --identity` **逐字节相同**（含 serial 与 CRC）。

### 4.2 反相表（已上机的那张）

```
$ python tools/cube2novalut.py out/luts/_tests/invert.cube \
      -o invert.bin --gamut extend --serial 0x5449564E
$ cmp invert.bin out/lut-jpeg-test/NOVALUT.BIN   ->  identical
```

结果：2948 B，sha256 `6cbcb8adf831fc1e98487cf766de462169bf1311022e4171da099f599d189408`
（= `port/gx9/navv28/mk_cards_navv28.py` 里钉住的 `LUT_SHA`，也就是 navv28 已真机测试卡上的那张表），
与 `out/lut-jpeg-test/NOVALUT.BIN` **逐字节相同**。

反相 `.cube` 本身是 HDR 的（值域 **−0.7838 … 1.7602**）：YCbCr 域的 `Y'=63−Y` 搬到 RGB 后，
一部分输出必然在色域外；只有 `extend` 能 729/729 复现。这个 fixture 由
`out/luts/build/mkfixtures.py` 生成，可重跑。

### 4.3 serial 的差异要说明白

不传 `--serial` 时，两张表只有 **字节 24..27** 不同（默认内容是哈希）：

```
invert 默认 serial 0xEC5D4FC7 vs 老文件 0x5449564E
$ cmp -l inv-default.bin out/lut-jpeg-test/NOVALUT.BIN
  25 307 116 / 26 117 126 / 27 135 111 / 28 354 124    # 4 个字节，正是 serial
```

节点区（32..2947）与 CRC 完全相同。要“逐字节”复刻老表就带 `--serial`；要“换表必变签名”
就用默认哈希。这两个要求在同一个文件里不可能同时满足，所以转换器把选择留给调用者。

---

## 5. 12 条现成 look

全部是**本仓库自己写的数学**（tone curve + 通道增益 + split tone + 饱和度），
没有使用任何厂商量测 LUT 数据；名字只描述意图。生成器 `out/luts/build/mklooks.py`，
每条 33³ = 35937 个采样点。

| id | 一句话 | BIN sha256（前 16） | serial | gamut | 强度 mean/ΔE76 | 9³ vs 33³ mean/p99 |
|---|---|---|---|---|---|---|
| `kodak-2383` | 抬黑、压高光、暖中间调 | `5e235c88b187004c` | 0x1773710F | delta | 5.95 / 5.08 | 1.21 / 4.17 |
| `fuji-3510` | 青绿冷调印片 | `f1b492d432d02d23` | 0xC5C721AC | delta | 5.31 / 3.73 | 1.06 / 3.69 |
| `bleach-bypass` | 去饱和 42% + 高对比 | `3c00c7f42380b2ec` | 0xCA0CF528 | delta | 12.73 / 9.89 | 1.12 / 3.35 |
| `teal-orange` | 青暗部 + 橙高光 | `fd1daa9b40fad5f4` | 0x86E37700 | delta | 11.22 / 10.85 | 1.48 / 6.01 |
| `warm-vintage` | 暖黄褪色、抬黑 5.5% | `7cac19cd893f5268` | 0x91E7B389 | delta | 13.10 / 11.72 | 1.06 / 3.80 |
| `cool-cinema` | 青蓝低饱和 | `a1633268e1d5559e` | 0x51124B00 | delta | 7.95 / 7.55 | 1.14 / 4.67 |
| `mono-high-contrast` | 黑白强 S，色度严格 32 | `9259b5299c6a9ab8` | 0x281BDD54 | extend | 22.25 / 19.18 | 0.66 / 1.96 |
| `mono-soft` | 黑白柔和抬黑 | `8625e6115a5fee51` | 0x4F639415 | extend | 18.20 / 17.58 | 0.59 / 1.18 |
| `lifted-fade` | 抬黑 8%、低对比 | `6e2e882e82511891` | 0xE7B59531 | delta | 14.57 / 7.65 | 0.75 / 2.95 |
| `punchy` | 对比 + 饱和 138% | `f9d02e9c0749d9c0` | 0x7B50B6EB | delta | 12.66 / 8.88 | 1.83 / 10.29 |
| `portra-400` | 柔和暖调人像 | `99cfe7fb6f872991` | 0xF97ABD48 | delta | 4.26 / 1.99 | 0.91 / 3.07 |
| `cross-process` | 青暗部 + 黄高光 | `f36453d257f0298c` | 0x5F8B3619 | delta | 15.16 / 14.41 | 1.42 / 6.64 |

* `强度` = 原图 → 源 `.cube` 的平均绝对误差（0..255）/ CIEDE2000 平均。
* `9³ vs 33³` = 卡表渲染 vs 源 `.cube` 渲染（同一张 1400×900 测试图）的平均 / p99 误差。
  最强 look 平均 1.8/255、p99 10.3/255 —— 9³ 的固有代价，肉眼在过渡带上能看出来（预览第 4 格）。
* 两条 mono：全表 729 个节点的 Cb、Cr **恰好都是 32**，渲染图 R=G=B（逐像素相等），
  满足“黑白靠 chroma 归零”的要求，并且用的是 `extend` —— `delta` 会在色域外节点留下色度残差
  （这正是 auto 判定“全灰 → extend”的原因）。

---

## 6. 验证：333 条，0 失败

### 6.1 `tools/cube2novalut.py --selftest`（38 条）

覆盖：打包顺序（729 个点、8 子格 125/100/100/80/100/80/80/64）、与 `gen_lut_bin` /
`mk_invert_lut` 两个独立实现逐字节一致、8 张随机表、随机 `.cube` 的 clip 模式逐字节一致、
恒等 33³（delta/extend 精确、clip 604 个已知差异）、反相 33³（extend 精确 + 与已发布
NOVALUT.BIN 逐字节）、文件六个头字段 + CRC + serial、改 1 bit 换签名、写→读 729 节点、
`f(x)=x²` 的 33³→9³ 插值误差（最大 **0.0622/255**，远小于 1/63）、DOMAIN_MIN/MAX、
`LUT_3D_SIZE` 2 与 65 接受 / 1 与 66 拒绝、608 个色域外格点统计。

### 6.2 `out/luts/build/verify_library.py`（295 条）

每条 look 23–25 条：`.cube` 可解析 / 33³ / 值在 0..1 / TITLE 对得上；BIN 2948 B / magic /
`parse_card` 六判据 / serial 是内容哈希且非保留值 / 节点范围；`gen_lut_bin.py --inspect`
接受；解码节点区 == 重新转换（逐字节）；`unpack → pack` 还原；渲染强度 > 0；9³ vs 33³
平均 ≤ 4/255、p99 ≤ 12/255；**121 个在色域内的 9³ 节点与源 .cube 在该点的直接采样差 ≤ 1/63**；mono 色度 == 32 且渲染 R=G=B；侧车 sha/serial；说明文件；
预览图生成。全局：12 条 serial 互不相同、12 个 BIN 互不相同、contact sheet、转换器自检也过。

### 6.3 额外的“改一个节点”测试（A 级）

取 `kodak-2383.cube`，只把**一个**节点的一个通道 +0.2 再转：
节点区变、serial 变（`0x1773710F → 0x9A8338BB`）、CRC 变 —— 满足“换表必变签名”。

### 6.4 现有 packer 的接受度

12/12 个 look 的 BIN 都被 `python tools/gen_lut_bin.py --inspect` 接受（exit 0），
并且 `mk_invert_lut.parse()` 的六判据全 ok。两张桌面卡的 BIN 也各自通过。

---

## 7. 预览怎么做的（不是拿 33³ 直接画）

`out/luts/build/renderlib.py`：

1. 合成测试图 1400×900：24 色卡（公开 ColorChecker sRGB 值）、12 级灰阶、色相/饱和 ramp、
   8 级肤色条、程序化风景（天空/太阳/山/水/前景 + 几个彩色物体）。
2. **源**：在 33³ `.cube` 上做标准 RGB 三线性插值。
3. **卡表**：按相机的 YCbCr 路径 —— RGB→BT.601 全范围 YCbCr → 9³ 表三线性插值
   （节点位置 0,32,…,224,255）→ RGB。节点值→8-bit code 用恒等表精确的分段映射
   （`v≤56 → 4v`，`63 → 255`）。
4. 第 4 格是 `|卡表 − 源| × 4` 的灰度图，用来直观看 9³ 降采样丢了什么。
5. 恒等自检：把恒等表喂进卡表渲染路径，输出与原图**逐像素相同**（0/255），
   说明渲染路径本身没有系统误差。

---

## 8. 换 look 的两种用法

### 8.1 现成卡（2026-12-12 已做，桌面）

| 卡 | look | 应该看到什么 |
|---|---|---|
| `GX9卡-LUT-柯达2383` | kodak-2383 | 取景画面偏暖、黑位微抬、高光柔一点（印片感） |
| `GX9卡-LUT-黑白硬` | mono-high-contrast | 取景画面**直接变黑白**，对比很强 |

两张卡各 5 个文件：`GX9LDR.BIN`（= `out/GX9LDR_NAVV28.BIN`，sha256 `3d3e56aa…3f67`）、
`NOVAHOLD.CFG`（`AWAY=1 LUTHOOK=1 LUTSTR=4 REAL=0`，509 B）、`NOVALUT.BIN`（本 look）、
`NOVALANG.BIN`（navv19 语言包）、`怎么做.txt`。操作：拷到 SD 卡根目录 → 开机 → 取景即 look；
点 Fn2 进菜单看 Looks 页 / 调强度；按住 Fn2 约 2 秒退出。

### 8.2 其余 10 条 / 自己出卡

```bash
python tools/mk_lut_cards.py --all                       # 12 张卡到桌面
python tools/mk_lut_cards.py --looks punchy,teal-orange  # 只要这两条
python tools/mk_lut_cards.py --all --no-unicorn          # 跳过离线 boot 测试
```

`mk_lut_cards.py` 写卡前会校验：载荷 sealed（`kit/payload_seal.py verify`）+ sha256、
语言包 sha256、CFG 过 `check_cfg_navv28.py --profile lut`、`NOVALUT.BIN` 过 `parse_card`
和 `gen_lut_bin --inspect`；除非 `--no-unicorn`，还会在 navv28 的 unicorn 环境里 boot 这张卡，
断言 `luthook=1 / lutst=1 / lutcard=1 / lutstr=4 / away=1 / awaystate=pass`，并逐节点比对
section 的 729 个节点与卡文件、比对 `+0xB70` 签名里的 serial。本次两张卡：**40 条，0 失败**；其中一次 `LUTSTR` 扫描证明这条 look 的强度档真的能调：0 = 恒等表、4 = 卡表逐字节、1/2/3 是三个互不相同的混合表。

### 8.3 能不能一张卡放多个 look？

**不能。** 载荷只打开固定路径 `a:\NOVALUT.BIN`（`navv28/lut_hook.h:67`），
`lut3d_menu_apply()` 只写“identity 表”或“这张卡表”（`lut_hook.c:341-360`），
菜单的 `LUT select` 是 identity/Card file 二选一（`nav_pages_v8.c:335`），
没有索引文件、没有第 N 张表的读取路径。所以方案就是**一条 look 一张卡**（或换 SD 卡上的
`NOVALUT.BIN`）。`mk_lut_cards.py --all` 一次生成 12 张。

### 8.4 强度档

`LUTSTR` 0..4 = 0/25/50/75/100%，对**任意 look** 都有效（navv21 的 `lutc.c` 混合：
identity + rung/4 ×(card − identity)，4 = 卡表原样）。卡上写死 `LUTSTR=4`，
装机时它会**覆盖** `a:\NOVAUI.CFG` 里上次存的档位（`navanav.c:3541-3543`）；菜单里改的强度
本轮有效并会存盘，但下次装机仍被 CFG 拉回 4。想固定别的档就改卡上 `NOVAHOLD.CFG` 的
`LUTSTR=0..4`（0 = 恒等 = 等于没 LUT）。

---

## 9. 未证 / 限制（别越界解读）

1. **没有上机。** 12 条 look、两张卡都只有离线证据：格式、CRC、unicorn boot、渲染。
   反相卡（`GX9卡-LUT直通`）已真机验证“取景画面按 section 里的表变化”，
   本库是同一载荷、同一格式、只换 2916 B 表内容 —— 但**这不能替代**这两张卡自己的上机。
2. **预览的插值模型是推出来的，不是读出来的。** 9³ 节点位置 0..224,255 与
   “节点值 63 → 255”的映射，是从 `lut3d.h` 的恒等表约定 + 恒等表能精确复现反推的；
   固件真实插值器（三线性/四面体、code 映射）没有在真机上测过。
3. **9³ 是硬上限。** 强 look（punchy/bleach）在平滑渐变上会有可见的段差/色带风险；
   预览 p99 10.3/255 已经能看出来。要更细只能改固件/格式，本任务没做。
4. **look 是风格近似，不是胶片测量。** 名字（Kodak 2383 / Fuji 3510 / Portra 400）只描述
   意图；没有任何厂商 LUT 数据，也没有做胶片实拍比对。
5. **色域外语义是工程选择。** `delta` 是默认；如果真机上强 look 的肤色/高光边界表现不对，
   第一件事是试 `--gamut clip`（与老 packer 一致）或 `--gamut extend`，再判断是语义问题
   还是固件插值问题。

---

## 10. 复现命令

```bash
# 转换器自检（38 条）
python tools/cube2novalut.py --selftest

# 两张参考 fixture（恒等 / 反相 HDR）
python out/luts/build/mkfixtures.py
python tools/cube2novalut.py out/luts/_tests/identity.cube -o /tmp/i.bin \
    --gamut delta  --serial 0x4E564C31
python tools/gen_lut_bin.py --identity --out /tmp/ig.bin --serial 0x4E564C31
cmp /tmp/i.bin /tmp/ig.bin
python tools/cube2novalut.py out/luts/_tests/invert.cube -o /tmp/n.bin \
    --gamut extend --serial 0x5449564E
cmp /tmp/n.bin out/lut-jpeg-test/NOVALUT.BIN

# 12 条 look + 295 条验证 + 12 张预览
python out/luts/build/mklooks.py
python out/luts/build/verify_library.py

# 两张试用卡（桌面）
python tools/mk_lut_cards.py --looks kodak-2383,mono-high-contrast --force
```

## 11. 附录：桌面卡文件哈希

见 `out/luts/cards-manifest.txt`。摘要：

| 卡 | GX9LDR.BIN | NOVAHOLD.CFG | NOVALUT.BIN |
|---|---|---|---|
| `GX9卡-LUT-柯达2383` | `3d3e56aa…3f67` | `5bb12e81…b883`（509 B） | `5e235c88…c802`（serial 0x1773710F） |
| `GX9卡-LUT-黑白硬` | `3d3e56aa…3f67` | `5bb12e81…b883`（509 B） | `9259b529…9773`（serial 0x281BDD54） |

两张卡的 CFG / 载荷 / 语言包逐字节相同，唯一差别是 `NOVALUT.BIN`（这正是“换风格”的最小变量）。
