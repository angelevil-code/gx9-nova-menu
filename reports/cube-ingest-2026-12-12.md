# 真实世界 .cube 导入验证（2026-12-12）

**结论先行**：6 条**别人做的**真实 .cube（5 个上游仓库，13³ / 33³ / 65³，MIT / CC0-1.0 / GPL-3.0-only）
全部转换成功；每条都通过载荷自己的 `parse_card` 校验，并且在 navv28 unicorn 载荷里启动后
`lutcard=1`、729 个节点与文件逐字对上、`+0xB70` 签名串带的就是文件 serial。
显示参考类 look 的 9³ 端到端误差平均 **1.4–2.5 / 255**（PSNR 36–42 dB）；
对数输入的 LUT 掉到 **PSNR 19 dB**，这是 9³ 的硬边界，不是格式问题。
7 类"转不了"的输入全部**明确报错**，没有静默降级。

> **本报告全部是离线证据。没有任何一台相机被用来验证这些表。**
> unicorn 是仓库里跑 navv28 载荷的模拟器，它证明"载荷会接受并写入这张表"，
> 不证明"相机上显示成什么样"。上机是另一件事，本报告不做这个声明。

---

## 1. 我们拿了哪些真实 .cube

规则：上游仓库必须带明确的 MIT / Apache-2.0 / CC0-1.0 / GPL-3.0 许可文件；商业售卖的 LUT 包一律不收。
每个文件用 sha256 固定；许可原文随包放在 `out/cube-ingest/third-party/<provider>/LICENSE.txt`。
机器可读清单：`out/cube-ingest/third-party/SOURCES.json`；人读版：`SOURCES.md`。

| 本地名 | 网格 | 上游 | 许可 | 上游路径 |
|---|---|---|---|---|
| `film-luts-velvia-50` | 13³ | [YahiaAngelo/Film-Luts](https://github.com/YahiaAngelo/Film-Luts) | MIT | `luts/colorslide/fuji_velvia_50.cube` |
| `film-luts-tri-x-400` | 13³ | 同上 | MIT | `luts/bw/kodak_tri-x_400.cube` |
| `haldclut-kodachrome-64` | 33³ | [scernst13/HaldCLUT-Cube-Files](https://github.com/scernst13/HaldCLUT-Cube-Files) | CC0-1.0 | `Kodak Converted/Kodak Kodachrome 64 Generic.cube` |
| `remotion-film` | 33³ | [remotion-dev/remotion](https://www.remotion.dev/docs/luts/film) | MIT | `remotion.media/luts/film.cube` |
| `lumix-vlog-koda5219` | 33³ | [changyun233/Lumix-V-log-LUTs](https://github.com/changyun233/Lumix-V-log-LUTs) | MIT | `luts/booz_kodak5219/koda5219.cube` |
| `nikon-fwpatch-f-65` | 65³ | [XinmiaoZhao/NikonFirmwarePatch](https://github.com/XinmiaoZhao/NikonFirmwarePatch) | GPL-3.0-only | `luts/RWG_Log3G10_F_v1_65.cube` |

几个值得单独说的点：

- **不是我们造的**：这 6 条都不是 `out/luts/` 那 12 条自产 look。文件头分别是 G'MIC、LUT Lab、
  Remotion、LUTCalc、固件项目自己的生成器，语法习惯（小数位数、TITLE/DOMAIN 有无、注释风格）各不相同，
  正好检验解析器的宽容度。真实世界也确实"脏"：`lumix` 那条仓库名写 V-Log，
  文件头却是 S-Log3/S-Gamut3.cine —— 我们以文件头为准，并且把这件事写进清单。
- **完整性与上游独立对账**：Nikon 那条上游 README 自己公布了 sha256
  `2862a0c6…f93da`，我们下载后逐字节一致 —— 这条不是"我们说是就是"。
- **许可分档**：MIT ×4、CC0 ×1、GPL-3.0-only ×1。GPL 那条随包附了 GPL 全文，
  但它**嵌进闭源产品会传染**，商业包要法务先过；报告里按事实标注，不当成"随便用"。
- **Remotion 的许可要说明白**：仓库整体是自定义 Remotion License，但
  [LUT 文档页](https://www.remotion.dev/docs/luts/film)单独写 "License: MIT"，我们按该页标注收录。

### 关于 17³

**没有找到可再分发的 17³ 真实 LUT。** 实际探到的分布：G'MIC 胶片集导出 13³、
LUT Lab 导出 33³、相机厂与固件项目 33³ / 65³、HaldCLUT 转 cube 也是 33³。
所以尺寸覆盖是 **13³ / 33³ / 65³** —— 13³ 比 17³ 更小，对 9³ 而言是更苛刻的小尺寸路径。
17³ 在这个包里只作为**稠密误差网格**出现（4913 个采样色），不是一条真实文件。
不硬凑一条自己造的 17³ 来"满足清单"，这是这一节唯一诚实的写法。

---

## 2. 能不能转：逐条结果

转换命令就是用户会敲的那条：
`python tools/cube2novalut.py <file>.cube -o NOVALUT.BIN --gamut auto --title <slug> --meta`

| # | 源 | 网格 | 解析 | `--gamut auto` 选的策略 | 输出 | serial | 载荷自检 |
|---|---|---|---|---|---|---|---|
| 1 | velvia-50 | 13³ | 2197 行 ✔ | delta | 2948 B | `0x6E92319B` | `parse_card=ok`，unicorn `lutcard=1` |
| 2 | tri-x-400 | 13³ | 2197 行 ✔ | **extend**（全灰表，自动识别） | 2948 B | `0x34D01D3E` | `parse_card=ok`，unicorn `lutcard=1` |
| 3 | kodachrome-64 | 33³ | 35937 行 ✔ | delta | 2948 B | `0xB12A324D` | `parse_card=ok`，unicorn `lutcard=1` |
| 4 | remotion-film | 33³ | 35937 行 ✔ | delta | 2948 B | `0x1E0EF42A` | `parse_card=ok`，unicorn `lutcard=1` |
| 5 | lumix-koda5219 | 33³ | 35937 行 ✔ | delta | 2948 B | `0x1F7E49B6` | `parse_card=ok`，unicorn `lutcard=1` |
| 6 | nikon-f-65 | 65³ | 274625 行 ✔ | delta | 2948 B | `0xBD6CA0B6` | `parse_card=ok`，unicorn `lutcard=1` |

"载荷自检"是两层，都在 `convert/<slug>/verify.json` 里有原始字段：

1. **`parse_card` 谓词**（载荷 `lut_hook.c:280-297` 的同一套判据）：magic `NVLUTBIN`、version=1、
   hdr_size=32、nodes=729、mode=7、flags=7、CRC32 与 `zlib.crc32(bytes[32:])` 相等。
   另外用 `tools/gen_lut_bin.py --inspect` 做了第二个独立读取器，也接受。
2. **navv28 unicorn 载荷实跑**：把 `NOVALUT.BIN` 塞进卡镜像启动载荷，读回 LUT section：
   `verdict=HOOKED`、`awaylut=1`、`luthook=1`、`lutst=1`、**`lutcard=1`**、`lutstr=4`、
   section `flags=7 mode=7`、**729 个节点与文件逐字相等**、`+0xB70` 的 serial 与文件 serial 相同、
   签名串形状 `L*3L` 成立。载荷 sha256 也核对过（`3d3e56a…`）。

这两层证明的是"文件合法、载荷会照单全收"，**不是"相机拍出来对"**。

---

## 3. 误差有多大

两个数要分开看，混在一起就会把量化误差当成重采样损失。

### 3.1 729 个格点上的误差（量化）

每个格点的输入是 6-bit YCbCr 格子（`32n` 码值），输出也存成 6-bit。
`--gamut auto` 的 delta/extend 策略会先把源 .cube 在该格点的颜色算出来，
再量化成 6-bit —— 所以这一层的误差**只有量化**，没有重采样。

| 源 | 网格内格点（121 个）平均 / 最大 | 色域外格点（608 个） |
|---|---|---|
| velvia-50 | 2.66 / 5.20 | 6-bit 字装不下，误差到 51 |
| tri-x-400 | 1.01 / 4.61 | 同上 |
| kodachrome-64 | 2.66 / 5.15 | 同上（最大 30.0） |
| remotion-film | 2.85 / 5.73 | 同上（最大 7.7） |
| lumix-koda5219 | 2.93 / 5.25 | 同上（最大 53.4） |
| nikon-f-65 | 2.14 / 4.76 | 同上（最大 42.0） |

单位都是 8-bit 码值（0..255）。**121 个格点在 RGB 色域内，608 个在色域外** ——
色域外的格点本来就需要 RGB<0 或 >255，6-bit 的 Y/Cb/Cr 字装不下，
它们的"误差"是格式的物理上限，不是转换器算错。顺带一提：转换器文档里写的是 604 个，
我们用同一套 `lattice_inputs()` 实测是 608，差 4 个（判据取整不同），量级一致，不影响结论。

**读法**：色域内 ~1–3 码值就是 6-bit 量化底噪（一步 4 码），这部分无法再小，
除非固件换更大的字宽 —— 那是格式改动，不是导入功能能解决的。

### 3.2 端到端（17³ = 4913 个色，全部在色域内）

这才是用户真正看到的东西：源 .cube 用自己的网格做三线性，vs 我们的 9³ 表按相机的
BT.601 YCbCr 格子走一遍。测试图是 `out/luts/build/renderlib.py` 里同一张合成标准卡
（24 色卡 + 灰阶 + 饱和扫色 + 8 级肤色 + 程序化风景）。

| 源 | 网格 | 平均 | p99 | 最大 | PSNR | 平均 ΔE76 |
|---|---|---|---|---|---|---|
| remotion-film | 33³ | **1.44** | 7.46 | 16.19 | **41.72 dB** | 1.37 |
| film-luts-velvia-50 | 13³ | **1.71** | 10.83 | 18.70 | **39.65 dB** | 1.20 |
| film-luts-tri-x-400 | 13³ | 2.26 | 10.39 | 14.13 | 38.25 dB | 0.87 |
| haldclut-kodachrome-64 | 33³ | 2.52 | 14.34 | 30.67 | 36.28 dB | 1.95 |
| nikon-fwpatch-f-65 | 65³ | 3.21 | 21.10 | 42.98 | 33.40 dB | 3.50 |
| lumix-vlog-koda5219 | 33³ | **14.46** | 135.12 | **206.02** | **19.19 dB** | 11.77 |

**读法**：误差大小**不取决于源网格大小**，取决于 LUT 曲线的非线性程度。
平滑的胶片 look（Remotion、Velvia）9³ 足够，平均 1.4–1.7 码值，肉眼基本看不出；
Kodachrome 这种高饱和印片在饱和端 p99 到 14 码值；两条 **log 输入**的 LUT 明显更差
（Lumix 19.2 dB、Nikon 33.4 dB）。
同一条曲线如果导出成 13³，误差不会比 33³ 更差——它自己的插值本来就粗，9³ 与它的采样密度接近；
而 65³ 的高频细节被 9³ 抹掉得更多，所以 Nikon（65³）比 Velvia（13³）差（3.21 vs 1.71）——
不过它同时也是 log 空间，两个因素叠在一起。

### 3.3 预览图

每张 4 格：**原图 | 源 .cube 自己的网格 | 我们的 9³（走相机 YCbCr 格子）| 差 ×4**。
`out/cube-ingest/preview/<slug>.png`。

![Velvia 50：平滑 look，9³ 几乎与源一致](../out/cube-ingest/preview/film-luts-velvia-50.png)

![Lumix S-Log3 LUT（仓库名 V-Log）：9³ 撑不住对数曲线，出现彩虹色带](../out/cube-ingest/preview/lumix-vlog-koda5219.png)

全部 6 张的一览：`out/cube-ingest/preview/all.png`。

第二张的彩虹色带就是 4.1 节要说的"强非线性"的直观样子；注意它同时也演示了
"log LUT 喂 sRGB 画面"本身的语义错误（左上 vs 右上的整体亮度差）。

---

## 4. 诚实边界

### 4.1 9³ 会明显失真的类型（两个真实例子）

1. **对数输入 / 高动态范围压缩类 LUT** —— `lumix-vlog-koda5219`
   （文件头：Sony Venice **S-Log3 / S-Gamut3.cine** → Kodak 5219 印片，LUTCalc v4.03 生成）。
   注意仓库名写的是 "V-Log"，但文件自己的头注是 S-Log3 —— 真实世界的元数据就是这么乱，
   我们记录时以文件头为准。
   PSNR **19.19 dB**，最大误差 **206/255**，预览里出现彩虹色带（色带 = 9 个采样点之间的线性插值
   跨过了对数曲线的强拐点）。原因很简单：S-Log3 在 0..1 内的斜率变化极大，
   9 个点/轴撑不住这种曲率；33³ 的 35937 个节点只留下 729 个（**保留 2.0%**）。
   同类：V-Log、LogC、HLG 的机内还原 LUT。
2. **饱和端强压缩 / 大范围色相旋转** —— `haldclut-kodachrome-64`（p99 14.34，最大 30.67）。
   再叠加格式的物理上限：729 个格点里 **608 个在 RGB 色域外**，
   饱和色永远要经过 6-bit YCbCr 的量化，源头给 65³ 也救不回来。
   `nikon-fwpatch-f-65` 同样落在这类（PSNR 33.4 dB，最大 42.98）。

**一句话判据**：这个 LUT 在 sRGB 立方体里"拐得越急"，9³ 丢得越多。
想把 log LUT 用好，正确做法是**在后期先 log→显示变换，再套 9³**，
而不是把 log LUT 直接塞进相机取景链路。

### 4.2 转不了的输入（逐条实测，不是推测）

| 文件 | 类型 | 许可 | 结果 |
|---|---|---|---|
| `ocio-iridas-1d.cube` | 真实（OCIO 测试件） | Apache-2.0 | ✘ `1D shaper LUTs are not supported … export a pure 3D .cube` |
| `ocio-resolve-1d3d.cube` | 真实（Resolve 1D+3D） | Apache-2.0 | ✘ 同上 |
| `colour-3d-with-shaper.cube` | 真实（colour 测试件） | BSD-3-Clause | ✘ 同上 |
| `synthetic-66-identity.cube` | 合成 | — | ✘ `LUT_3D_SIZE 66 outside the supported range 2..65` |
| `synthetic-truncated-33.cube` | 合成（截断下载） | — | ✘ `needs 35937 rows, file has 19996` |
| `synthetic-reversed-domain.cube` | 合成 | — | ✘ `empty DOMAIN on channel 0 (0..0)` |
| `synthetic-minimal.3dl` | 合成（.3dl 格式） | — | ✘ `no LUT_3D_SIZE line -- not a 3D .cube` |

明细（退出码 + 原始报错）：`out/cube-ingest/unsupported/results.json`。

**为什么 shaper 必须拒绝而不是忽略**：1D shaper 是"先做一条一维曲线，再查三维表"的两段式
LUT（Resolve 导出常见）。我们的格式只有一张三维表，若把 shaper 丢掉而只取三维段，
画面会**静默错掉**（暗部整体偏移，而且看起来很"正常"）。所以宁可报错。
用户解法：在 Resolve 里导出时选 "No shaper / 33×33×33"，或把 shaper 烘焙进三维表。

### 4.3 其它边界（写清楚，别让用户踩）

- **非 .cube 格式**：`.3dl` / `.spi3d` / `.clf` / HaldCLUT PNG 一律不收，先自行转成 .cube。
- **非 3D**：纯 1D LUT 拒绝；1D+3D 组合拒绝（见上）。
- **>65 点**：拒绝（实测 66³）；2..65 点都支持。
- **输入色彩空间不做转换**：转换器不知道这个 LUT 是定义在 sRGB、Rec.709 还是 V-Log 上，
  它只按 .cube 的数字算。**喂错空间是用户最常犯的错**（4.1 的 Lumix 就是活例子）。
- **HDR / 负值 .cube**（值域超出 0..1）：`--gamut auto` 会走 `extend`，能转；
  但相机侧 6-bit 会 clamp，超出部分显示不出来。本批 6 条真实文件都是 0..1，没有实测外部 HDR 文件。
- **DOMAIN_MIN/MAX 非 0..1**：工具支持（按域重标定），但本批样本也都是 0..1，属于"代码支持、未用真实文件验证"。
- **9³ 就是硬上限**：上游 `lut3d.h` 的 `LUT3D_NODES=729`，没有更大表的代码路径。
  想要 33³ 就得改固件数据结构，不是转换器能绕过的。

### 4.4 本报告没做到的

- **没上机**（任务约束）。所有"能接受"的证据止步于载荷模拟器与格式校验。
- **没找到可再分发的 17³**，已在上文说明；不拿自造件充数。
- **预览用的是合成标准卡**，不是真实照片素材。色卡/肤色/饱和扫色足够暴露 LUT 形状，
  但真实场景的观感仍需人眼在相机上看。
- **ARRI / Leica / 相机厂官方 LUT 没收录**：要么无明确许可，要么是商业分发件。
  如果哪天拿到明确再分发授权，流程不变，加一条 `SOURCES.json` 条目即可。

---

## 5. 怎么复现

```bash
cd D:/deepseek-harness/default-workspace/nova-gx9

# 1) 拉取 6 条第三方 .cube（幂等，已存在就跳过）+ 许可文件 + 生成 SOURCES.json
python out/cube-ingest/tools/fetch_sources.py
python out/cube-ingest/tools/make_sources_md.py   # SOURCES.json -> SOURCES.md（人读版）

# 2) 逐条转换 + 格式自检 + 载荷自检 + 误差 + 预览图
python out/cube-ingest/tools/verify_ingest.py

# 3) "转不了"的 7 个用例（真实 3 个 + 合成 4 个）
python out/cube-ingest/tools/negative_tests.py
```

单条重跑：`python out/cube-ingest/tools/verify_ingest.py --only remotion-film`
（加 `--no-unicorn` 跳过载荷模拟器，约快 3 倍）。

---

## 6. 文件清单

```
out/cube-ingest/
  怎么用自己的LUT.txt            用户导入流程（9 行，含标题）
  third-party/
    SOURCES.json / SOURCES.md    来源 URL + 许可 + sha256（机器 / 人读）
    film-luts/                   2 条 13³ + MIT 全文
    haldclut-cc0/                1 条 33³ + CC0 全文
    remotion-mit/                1 条 33³ + LICENSE
    lumix-vlog-mit/              1 条 33³ + MIT 全文
    nikon-fwpatch-gpl3/          1 条 65³ + GPL-3.0 全文
  convert/<slug>/
    NOVALUT.BIN                  2948 B 卡表
    NOVALUT.BIN.meta.json        标题/sha256/serial/gamut 侧车
    verify.json                  全部证据（parse_card / unicorn / 节点 / 稠密 / 哈希）
  convert/index.json             6 条汇总
  preview/<slug>.png             4 格对比图（原图 | 源 | 9³ | 差×4）
  unsupported/
    results.json                 7 个"转不了"用例的退出码与原始报错
    samples/                     3 个真实样本（Apache-2.0 / BSD-3，可再分发）
    _synthetic/                  4 个合成触发件
  tools/                         fetch_sources / make_sources_md / verify_ingest /
                                 negative_tests / contact_sheet
```

---

## 7. 对外可以说 / 不可以说

**可以**（有本报告的实测支撑）：

- "我们吃真实世界的 .cube：MIT/CC0/GPL 的第三方胶片 look、摄影机 33³ 的 log LUT、
  固件项目 65³ 的模型表都转过，格式自检与载荷自检都过。"
- "9³ 重采样在平滑 look 上平均误差 ~1.5/255（PSNR ~40 dB），日常看不出。"
- "我们不会把 shaper / 1D / >65 点的文件当成功：这些会被明确拒绝并告诉你原因。"

**不可以**：

- 不可以说"任意 .cube 都支持、都不失真"——4.1 两个例子摆在那里。
- 不可以说"已上机验证"——本报告没有任何相机证据。
- 不可以说"log LUT 直接丢进相机就能用"——语义上就是错的，转换器也没法修。
