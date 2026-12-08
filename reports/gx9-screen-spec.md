# Panasonic Lumix DC-GX9 屏幕硬件参数核查（LCD / EVF）

> 核查日期：2026-12-06
> 对象：Panasonic Lumix DC-GX9（日本名 **DC-GX7MK3**）
> 对照：Panasonic Lumix DMC-GX80 / GX85（日本名 **GX7 Mark II**）、GX7（2013）
> 范围：只核查屏幕硬件（后置 LCD、EVF、面板/驱动 IC、时序/寄存器）；不涉及成像、对焦、视频。
> 证据分级：**官方**（松下规格页/新闻稿）、**权威评测**（DPReview / Imaging Resource / DC Watch）、**规格库/零售商**、**论坛/百科**、**本项目固件逆向 + 真机日志**。
> 来源编号 S1–S29、L1–L6 见 §8；每个数字后标编号。
> 原则：厂商 dots 口径、第三方实测、拆解/固件数据分开写；查不到的直接写"查不到"。

---

## 0. 结论速览

| 项目 | 厂商标称 | 换算 / 实测 | 置信度 |
|---|---|---|---|
| 后置 LCD 对角 | 3.0"（7.5 cm） | 官方产品图实测开窗对角 75.9 mm ≈ 3.0" | 高 |
| LCD 类型 | TFT LCD，触摸，上翻约 80°/下翻约 45° | — | 高（官方 + DPR） |
| LCD 标称 | 约 **1,240,000 dots**，标称 **3:2**，约 100% 视野 | — | 高（官方营销口径） |
| LCD 实际像素 | 官方不公布 | **最可能 864×480 = 414,720 px（= 1,244,160 dots）** | 中高（0.70–0.75，见 §2.4） |
| LCD 宽高比 | 官方写 3:2 | **物理显示区 3:2（实测）；像素网格 864×480 = 16:9** | 两者都高，但映射关系未解 |
| EVF 标称 | 约 **2,760,000 dots equivalent**，16:9，LCD，1.39×/0.7× | — | 高（官方） |
| EVF 实际像素 | 官方不公布 | **1280×720 = 921,600 px** | 高（Imaging Resource 明说） |
| EVF 对角 | 官方未公布 | 论坛称 0.39"（与 GX7/GX85 同款） | 低（论坛） |
| 面板型号 / 驱动 IC | — | **查不到** | — |
| 公开时序 / 分辨率寄存器 | — | **查不到**（官方手册不公开全文；公开固件社区无 GX9） | — |
| 本项目寄存器级记录 | — | 有：`0x047F2042` 写 864×480 / 720×480 / 1280×720；真机 `PL0 w=864 h=480` | 高（本项目实测） |

**一句话**：LCD 标称 1.24M dots 换算成实际像素是 **414,720 px（864×480）**，不是 720×480；EVF 标称 2.76M dots equivalent 换算成 **1280×720**。

---

## 1. 先厘清命名（否则"对照"会对照错）

| 名称 | 实际机型 | 年份 | 来源 |
|---|---|---|---|
| GX9 | **GX7 Mark III**（日本/部分市场叫法） | 2018 | S8（Wikipedia：known as DC-GX7MK3 in Japan）、S4 |
| GX80 / GX85 | **GX7 Mark II** | 2016 | S4（DC Watch 谱系：GX7 Mark II 2016 年 5 月）、S11 |
| GX7 | GX7（第一代） | 2013 | S9 |
| GX8 | GX8（GX9 官方前代） | 2015 | S8（Wikipedia infobox：Predecessor = GX8） |

- 所以用户列的"对照机型 GX7 Mark III"**就是 GX9 自己**，不能当独立对照。
- 真正有对照价值的是 **GX80/GX85（GX7 Mark II，1,040k dots 那代）** 和 **GX7（2013，2.76M dots EVF 的首发）**。
- GX9 官方前代是 GX8，但机身与定位最接近 GX80（S5 Imaging Resource："a followup to GX8 … body design more strongly reminiscent of the GX85"；S8："most readily compared to the GX80"）。

---

## 2. 后置 LCD

### 2.1 官方原文（营销口径）

S1（Panasonic 美国支持页，已抓取全文）原文：

> Monitor | 3.0" TFT LCD (3:2) (Approx. 1,240,000 dots) (field of view ratio about 100%) Touch screen

其他区域官方页一致：

- S2（Panasonic 土耳其）：`Monitör büyüklüğü 7,5 cm (3,0 inç) / 3:2 en-boy`；`Pikseller Yaklaşık 1.240.000 nokta`。
- S3（Panasonic 塞尔维亚）：`LCD са нагибом од 3,0 инча са 1.240.000 тачака`。
- S4（DC Watch，日文权威媒体）：`背面モニター 3型124万ドット`，并明确写 `104万ドットから124万ドットに精細化`。
- S22（idealo 规格库）：`Display-Seitenverhältnis 3:2`、`Bildpunkte Display 1.240.000`。
- S23（Danawa 韩国规格库）：`7.5cm (3.0 인치) / 3 : 2 화면비`、`약 124만 화소`。

**官方只给 dots，不给像素分辨率**。这是本节最关键的事实：松下从未公布 GX9 LCD 的"实际像素"。

补充（官方/权威评测）：约 100% 视野（S1）；触摸（S1）；上翻约 80°、下翻约 45°（S6 DPReview、S7 概述）；TFT（S1）。

### 2.2 "dots" 到底是什么（换算依据）

**结论：松下的 LCD "dot" = 1 个 RGB 子像素，3 dots = 1 个像素。**

这不是松下的官方定义文件，而是用松下自己的三组数字反推出来的，三组都精确等于 3.0：

| 器件 | 厂商标称 | 实际像素（第三方） | 比值 | 来源 |
|---|---|---|---|---|
| GX9 EVF | 2,760,000 dots equivalent | 1280×720 = 921,600 px | 2,764,800 / 921,600 = **3.0** | S1 + S5 |
| GX8 EVF（OLED） | 2,360,000 dots | 1024×768 = 786,432 px | 2,359,296 / 786,432 = **3.0** | S5（同一篇 IR 文里同时给两个数） |
| GX80/GX85 LCD | 1,040,000 dots | 720×480 = 345,600 px | 1,036,800 / 345,600 = **3.0** | S13（松下 GX85 新闻稿）+ S11（RCE Foto 列 720×480）+ S12（camspex 列 1,036,800 dot） |

- RGB 条纹 LCD 的"1 像素 = 3 个子像素"是行业通行定义，DPReview 论坛也有同样解释（S15："Each pixel comprises 3 dots, or subpixels, in order to render the r/g/b color channels"）。
- **RGBW 注意**：松下 G9 的 1,040K-dot、3:2、3.0" 屏明确写"pixel structure of RGB + White"（S21），即 W 子像素存在但不计入 dots；GX9 的面板是否 RGBW **查不到**。这不影响"3 个 RGB 子像素/像素"的换算，但提醒：dots 不是"全部子像素"的同义词。
- **EVF 要注意区别**：GX9 的 EVF 是 field-sequential（场序）LCD，同一时刻只显示 R/G/B 中的一种颜色，靠高速轮换合成彩色（S5 详细解释）。所以它的"2.76M dots equivalent"是**时间上的 3 场**，不是空间上的 3 个子像素；物理像素仍是 1280×720。
- 因此"1.24M dots"不能直接当像素数；必须 ÷3。

### 2.3 1.24M dots → 实际像素：候选与判定

若严格按 1,240,000 ÷ 3 = **413,333 px**；但厂商标的是"约"（Approx.），实际应取标准面板分辨率。

3× 恰好等于 **1,244,160**（414,720 px × 3）的常见整数解有三个：

| 候选分辨率 | 宽高比 | 像素数 | ×3 = dots | 是否有固件证据 |
|---|---|---|---|---|
| **864×480** | 16:9 | 414,720 | **1,244,160** | **有（本项目）** |
| 768×540 | 1.422 | 414,720 | 1,244,160 | 无 |
| 720×576 | 5:4 | 414,720 | 1,244,160 | 无（这是 PAL TV out 的尺寸，见 L1 模式表 case 3） |

**单靠 dots 数无法在三者中选**，必须看几何/固件证据。本项目的证据链（L1、L2）：

1. **固件几何函数** `0x047F2042`（postboot1，600 B，11 个调用者）的 13 模式表，case 0（LCD，dump 时 `[0x07DF53F4]=0`）写入：
   - `display = 864×480`
   - `image = 720×480`
   - `render = 1280×720`
   - 其它 case 分别对应 NTSC TV out 720×480、PAL TV out 720×576、HDMI 720p 1280×720、HDMI 1080p 1920×1080、2048×1080 —— 说明 **864×480 是 LCD 专属**，不是视频输出尺寸。
2. **真机日志**（L2，`out/hwlogs/20261206/L1-DISPHOLD.LOG`）：
   - `rec=0x07F98198 surf=0x0977A200 idx=1 idxflips=0 w=1280 h=720 stride=5120 front=0x09DB0800 back=0x09A2C800`
   - `PL0 out=0 sel=6 addr=0x19A2C800 sq=0x00000050 w=864 h=480`
   - 即：GPU 渲染面 1280×720、stride 5120、双缓冲；显示平面 PL0 实测 **864×480**。
3. **算术吻合**：864×480×3 = 1,244,160，与官方 1,240,000 只差 4,160（**0.33%**），正好是"约 1,240,000"的舍入。

**判定：最可能 864×480 = 414,720 px。**

反例校验：

- **720×480**（3:2，345,600 px）→ 1,036,800 dots = **1.04M**，这是 GX80/GX85 的数字，不是 GX9。若 GX9 用 720×480，则官方 1.24M、DC Watch 的"104万→124万"、固件 864 三处都要错，可能性低。
- **1280×720**（921,600 px）→ 2,764,800 dots = **2.76M**，这是 **EVF** 的数字，不是 LCD。网上（以及部分讨论）把 EVF 的 2.76M 套到 LCD 上，是常见混淆。
- **1,024×768**（786,432 px）→ 2,359,296 = 2.36M，这是 **GX8 的 OLED EVF**，也不是 GX9 LCD。

置信度分层：

- 作为**数字扫描 / plane 分辨率**：**0.95**（固件 + 真机日志 + 算术三方一致）。
- 作为**面板原生像素网格**：**0.70–0.75**（受 §2.4 的宽高比矛盾拖累；面板 datasheet 查不到）。

### 2.4 宽高比：官方 3:2 vs 像素网格 16:9（重点，未解矛盾）

三条独立事实：

1. **官方口径 = 3:2**：S1 `3.0" TFT LCD (3:2)`；S2 `3:2 en-boy`；S22 `3:2`；S23 `3:2`。
2. **像素/扫描网格 = 16:9**：864×480 = 1.8（L1、L2）。
3. **物理显示区实测 = 3:2、3.0"**（本报告实测，用 S25 官方产品图）：

   - 方法：1024×570 的官方背面图；以机身宽 124 mm（S1）标定——屏幕中线处机身宽 936 px；屏幕开窗（蓝色反光区）476×318 px。
   - 换算：124 mm ÷ 936 px = 0.1325 mm/px → 屏幕 **63.1 × 42.1 mm**，对角 **75.9 mm（= 2.99"）**，比例 **1.497 ≈ 3:2**。
   - 对照：3.0" 的 16:9 面板应为 66.4 × 37.4 mm，宽 66.4 mm 已超出 62–63 mm 的开窗，**物理上放不下**；3.0" 的 3:2 面板应为 62.4 × 41.6 mm，与实测吻合（±2%）。
   - 结论：**物理显示区就是 3.0"、3:2**，与官方一致。

**矛盾点**：864×480 的像素网格是 16:9，而物理屏是 3:2。两者要同时成立，只能二选一（均为推断，未证实）：

- **(a) 像素非方形**：像素约 72.2 × 86.7 µm（1.2:1），864 列 × 480 行铺在 3:2 玻璃上；
- **(b) 显示通路横向缩放**：864×480 被压到 720×480（0.833×），面板实际是 720×480。

本报告倾向 **(a)**：不需要额外 scaler，且与 1.24M 精确吻合；(b) 会让 1.24M 变成"处理分辨率"而非面板分辨率。

**但必须记下反证**：本项目 hw-flight-2026-12-06.md 的追加第 4 轮里，把 payload 填到 864 列（`PANELW=864`）后，操作者看到"整个屏幕小了一圈，特别是右侧"（L3）。这说明 `PL0 w=864` 是"平面宽度描述"，**不等于**"可见 864 px"；该实验削弱了 (a) 的确定性，是当前最大未决点（本项目自己的结论也是"`864` 只是平面宽度，真机可见范围要画面验证"，见 L3）。

> 给工程上的实用结论：**画图/移植按 864×480 的 16:9 网格处理**（这是固件/日志确定的部分）；但**不要假设 864 列 = 物理可见 864 px**，也不要假设像素是方形——这两点都还没有面板 datasheet 或像素级实测来定死。
>
> 对 NOVA 的直接含义：若 (a) 成立，1:1 画出的圆在屏上会是 1.2:1 的竖椭圆（需纵向补偿）；若 (b) 成立，864 平面被横向压到 720，NOVA 的 720 画布会整体变窄（需横向补偿）。两种情况下"看起来正常"的 UI 都需要一个约 1.2 的纵横比补偿；目前真机观察说"界面对"，但没有人量过屏幕上圆/方块的实际宽高比——这是移植前最值得做的一次目测/拍照验证。

### 2.5 触摸与机械

- 触摸：**是**（S1 `Touch screen`；S4、S7 同）。
- 触摸类型（电容/电阻）：官方规格未写；Danawa 写"정전기 방지 터치 패널"（防静电触摸面板，S23），不足以判定电容/电阻；**查不到**官方明确说法。
- 翻转：上翻约 80°、下翻约 45°（S6、S7）；官方只说 Tiltable（S1）。
- 视野：约 100%（S1）。

---

## 3. 取景器 EVF

### 3.1 官方原文

S1 原文：

> Viewfinder | Color LCD Live Viewfinder (16:9) (Approx. 2,760,000 dots equivalent) (field of view ratio about 100%) [Magnification approx. 1.39x, 0.7x (35 mm film camera equivalent), with 50 mm lens at infinity; -1.0 m-1] (with diopter adjustment -4.0 to +3.0 diopter)

- 类型：**Color LCD**（不是 OLED）。
- 宽高比：**16:9**（官方）。
- 标称：**约 2,760,000 dots equivalent**。
- 放大倍率：1.39×（0.7× 等效）。
- 视野：约 100%；屈光度 -4.0 ~ +3.0。
- 触摸：无（EVF 不触摸）。
- 面板对角：**官方未公布**（见 §3.4）。

### 3.2 实际像素：1280×720

S5（Imaging Resource，已抓取全文）明确写：

> "the GX9's EVF is what's commonly called a field-sequential type … resolution is still pretty high, **at 1,280 x 720 pixels**. But it's not as high as it would seem to be from the dot count figures, once compared to the **1,024 x 768 pixels** of the GX8's 4:3-aspect OLED viewfinder."

- GX9 EVF 实际像素：**1280×720 = 921,600 px**。
- 2,764,800 ÷ 921,600 = **3.0** → "2.76M dots equivalent" = 3 × 物理像素（三个颜色场）。
- 同文还解释了 field-sequential 的优缺点：每个像素位置都能显示全彩，但空间分辨率远低于 "equivalent" 数字，快速移动时可能有彩虹色撕裂（color tearing）。

### 3.3 为什么叫 "dots equivalent" 而不是 "dots"

- GX9 的 EVF 是 **field-sequential LCD**：同一时刻整块面板只显示 R/G/B 中的一种颜色，靠高速轮换（S5；S6 也提到 field sequential 的 color tearing）。
- 所以它的"2.76M dots"是**时间复用**的等效值：物理上 921,600 个像素，每个像素依次显示 3 种颜色 → 3 × 921,600 = 2,764,800 "dots equivalent"。
- 这与 LCD 的**空间** RGB 条纹（3 个子像素并排）不同，虽然都按 3× 计。
- 对照：GX8 是 2.36M-dot OLED（1024×768，S5），GX9 换成了 2.76M equivalent 的场序 LCD（S5、S7）。**不要把 GX9 的 EVF 说成 OLED**；S26（Frandroid）写 "viseur Oled" 是错的，官方写的是 Color LCD（S1），IR 也明确是 field-sequential LCD（S5）。

### 3.4 EVF 面板对角尺寸

- **官方查不到**：松下规格只给放大倍率（1.39×/0.7×）和视野，不给面板对角。
- 论坛口径（S16）：`0.39" is the same size as the one in the GX7/GX85/GX9` → **0.39 英寸**。
- 可信度：**低**（论坛，无官方/拆解佐证）。本报告只把它当参考，不当事实。

---

## 4. 标称 → 实际像素 换算总表

| 器件 | 厂商标称 | ÷3 后像素 | 实际分辨率 | 依据 | 可信度 |
|---|---|---|---|---|---|
| GX9 LCD | 1,240,000 dots | 413,333 | **864×480 = 414,720**（最可能） | S1 + L1 + L2 + 算术 | 中高 |
| GX9 LCD（备选） | 1,240,000 dots | 414,720 | 768×540 / 720×576（同 dots，无固件证据） | 算术 | 低 |
| GX9 LCD（常见误算） | 1,240,000 dots | — | 720×480 只有 1,036,800 = 1.04M | 算术 | 排除 |
| GX9 EVF | 2,760,000 dots equivalent | 921,600 | **1280×720** | S1 + S5 | 高 |
| GX8 EVF | 2,360,000 dots | 786,432 | **1024×768** | S5 | 高 |
| GX80/GX85 LCD | 1,040,000 dots | 345,600 | **720×480** | S13 + S11 + S12 | 中高 |
| GX7 LCD | 1,040,000 dots | 345,600 | 720×480（3:2） | S9 + 同代推 | 中 |

> 注意：表中 GX7 的 720×480 是由 1,040,000/3 与同代 GX80 面板推得，Wikipedia 只写 "3 inch (3:2), 1,040,000 dots"（S9），没有直接写 720×480。

---

## 5. 面板型号 / 驱动 IC：查不到

**结论：公开渠道查不到 GX9 LCD 的面板型号、驱动 IC 型号、触摸 IC 型号。**

已检索/排除的路径：

- **官方规格页**：只写 TFT LCD、尺寸、dots、触摸，不写面板/驱动型号（S1/S2/S3）。
- **eBay / 维修配件**：卖的是 "LCD Display Screen With Shell Unit"（屏 + 框总成，S29），listing 不写面板型号，也没有 datasheet。
- **中文拆机帖**：小红书"松下GX9更换显示屏，差点翻车"（S20）只讲排线、背光、双面胶，不涉及面板型号/分辨率/时序。
- **iFixit**：没有 GX9 的拆解指南（检索不到）。
- **本项目此前的检索**（L5）：公开世界没有 GX9 触摸 IC 资料；lfr 的 13 篇 GX9 文档也没有触摸面板/触摸 IC 内容；唯一可能写 IC 名的是 service manual 的 §11 Block Diagram / §12 Wiring Connection Diagram。
- **service manual 的零件表**：可能列 "LCD UNIT" 的松下零件号，但公开渠道没有完整零件表（见 §6.1）。

> 如果一定要拿到面板型号：走松下授权维修渠道买官方手册（§11/§12 + parts catalog），或拆机读屏排线/背面的丝印，再用丝印反查面板 datasheet。**不要从随机镜像站下载 PDF**（本项目此前的安全建议，L5）。

---

## 6. 官方维修手册 / 拆解 / 固件社区 / 寄存器

### 6.1 官方维修手册：存在，但公开拿不到全文

- **存在**：ManualsLib 收录了 GX9 的 Service Manual Supplement，封面 Order No. **DSC1803005RE**（S18）；本项目此前引用的是 **DSC1803005CE**（L5），可能是正刊/增刊的编号差异。
- **结构**（S18 封面 + S27 商业手册卖家的目录）：1 Safety Precautions、2 Warning、3 Service Navigation、4 Specifications、5 Location of Controls、6 Service Mode、7 Service Fixture & Tools、8 Disassembly and Assembly、9/10 Measurements and Adjustments、**11 Block Diagram**、**12 Wiring Connection Diagram**；商业版还含 schematics、circuit boards、exploded views、full parts catalog。
- **公开可见的片段**：
  - ManualsLib 有 "Power(1) Block Diagram" 页（S19，第 73 页），能看到 LCD 电源相关信号：`PW LCD3.15V`、`LCD3R15V CTL`、`LCD BLT`（背光）等。
  - 但这些页面在 ManualsLib 上是图片/JS 渲染，抓不到完整文字；Scribd 版本要登录（L5）；商业卖家要付费。
- **时序/分辨率寄存器**：**公开的手册片段里查不到**。没有找到任何公开页写 LCD 的 H/V total、porch、pixel clock 或分辨率寄存器。
- 结论：**手册存在，但"官方时序/寄存器"这一项 = 查不到**（需要购买/授权手册，或读板子）。

### 6.2 拆解

- 小红书换屏帖（S20）：机械拆装为主，提到排线必须插到位、背光故障，**没有**面板型号/分辨率/时序。
- eBay 屏总成（S29）：没有 datasheet。
- 没有找到 iFixit 或专业拆解站对 GX9 的显示子系统分析。
- 结论：**拆解层面查不到面板型号/时序**。

### 6.3 固件社区

- **公开世界没有 GX9 的固件逆向/魔改社区**：没有 CHDK / Magic Lantern 那种 Panasonic GX9 项目；检索到的 Panasonic 固件逆向项目都是老卡片机（FS42/FS6/FP2 等，MN103S），与 GX9 的 Venus 平台无关。
- 因此"固件社区记录 LCD 时序/寄存器"这一项：**公开 = 查不到**。
- **唯一有的，是本项目（NOVA-GX9）自己的逆向 + 真机日志**，见 §6.4。

### 6.4 本项目的寄存器级记录（唯一，非公开第三方复现）

| 证据 | 内容 | 来源 |
|---|---|---|
| 显示几何函数 | postboot1 `0x047F2042`：case 0（LCD）→ display 864×480、image 720×480、render 1280×720；13 个模式（TV out 720×480/720×576、HDMI 720p/1080p/2048） | L1 |
| 驱动命令 | `0xE010` 取/设前台索引、`0xE011`/`0xE012` 取双缓冲地址；mode 表项 `+0x18`/`+0x1C` 存 display w/h（864/480） | L1 |
| 真机 surface | `w=1280 h=720 stride=5120`，双缓冲 `front=0x09DB0800 back=0x09A2C800` | L2 |
| 真机 plane | `PL0 out=0 sel=6 addr=0x19A2C800 ... w=864 h=480` | L2 |
| 反证实验 | `PANELW=864` 填满右侧 144 px 后整屏"缩小"，说明 `864` 是平面宽度、不等于可见宽度 | L3 |

> 这正好覆盖用户问的 "864×480、720×480、1280×720" 三个值：**864×480 是 LCD plane，720×480 是 3:2 图像区（也是 GX80 面板尺寸），1280×720 是 GPU 渲染面 / HDMI 720p**。

---

## 7. 矛盾来源清单（不和稀泥）

| # | 说法 | 来源 | 类型 | 判断 / 为什么 |
|---|---|---|---|---|
| 1 | GX9 LCD = **1.04M dots** | S8 Wikipedia infobox | 百科 | **不可信**。与官方 1.24M（S1/S2/S3）、DC Watch（S4）、idealo（S22）全部冲突；很可能是从 GX85 的 infobox 抄过来的。同页正文又写 2.76M-dot EVF（与 GX9 一致），说明 infobox 的 LCD 行是错的。 |
| 2 | GX9 LCD = **800×600 px** | S10 RCE Foto | 零售商规格页 | **不可信**。800×600 是 4:3，且 800×600×3 = 1.44M，与 1.24M、3:2 都不符；同一家店的 GX80 页写 720×480（S11）反而是对的，说明这是数据库填错。 |
| 3 | GX9 LCD 其实是 **1.04M（同 G80）** | S28 DPReview 论坛网友 | 论坛 | **不可信**。纯猜测，无测量；与官方/DC Watch/固件 864 冲突。 |
| 4 | 1.24M dots = **720×480** | 网络常见换算 | 误算 | **错**。720×480×3 = 1,036,800 = 1.04M，不是 1.24M。1.24M 必须对应 414,720 px。 |
| 5 | 2.76M dots = **LCD 分辨率** | 部分讨论 | 混淆 | **错**。2.76M 是 EVF 的 "dots equivalent"，对应 1280×720；LCD 是 1.24M。 |
| 6 | GX9 EVF 是 **OLED** | S26 Frandroid | 媒体 | **错**。官方写 Color LCD（S1）；IR 明确是 field-sequential LCD（S5）。GX9 是"GX8 的 OLED 换成场序 LCD"，不是反过来。 |
| 7 | GX9 LCD **3:2** vs 像素网格 **16:9** | S1/S2/S22/S23 vs L1/L2 | 官方 vs 固件 | **两者都真，但层级不同**：3:2 是物理显示区（实测 75.9 mm 对角、1.497），16:9 是 864×480 像素网格。二者如何映射（非方形像素 vs 横向缩放）**没有公开资料**，是本次核查最大的未决点（§2.4）。 |
| 8 | GX9 EVF 的 **"2.76M 是实际 dots"** | S6 DPReview 的表述容易被误读 | 评测 | **表述易混**。DPR 的原意是"field sequential 不是同时显示所有 dots，所以是 2.76M equivalent，而不是像 GX8 那样 2.36M actual"；IR 把实际像素说清楚了：1280×720（S5）。 |

---

## 8. 数据 → 来源 → 可信度 总表

### 8.1 来源清单

> 获取方式说明：本报告直接抓取/下载的只有 S1、S4、S5、S8、S25（S18/S19 能打开但正文被 JS/截断，只拿到标题）。S2/S3/S6/S7/S9–S17/S22–S24/S26–S29 的引文来自搜索引擎索引摘要（部分页面 403、Cloudflare、需登录或为图片/JS 渲染）——凡此类，正文已标"摘要"或在表中注明，可信度按来源类型下调。

| 编号 | 来源（标题 + URL） | 类型 | 可信度 |
|---|---|---|---|
| S1 | Panasonic USA Support — "Features and Specifications - LUMIX G-Series - DC-GX9"，https://help.na.panasonic.com/answers/features-and-specifications-lumix-g-series-dc-gx9/ | 官方规格页（已抓取全文） | 高（营销口径） |
| S2 | Panasonic Türkiye — "Lumix G Fotoğraf Makineleri DC-GX9"，https://www.panasonic.com/tr/consumer/dijital-fotograf-akineleri-ve-video-kameralar/lumix-g-mikro-sistem-fotograf-makineleri/dc-gx9.html | 官方规格页（直连 403，引文来自搜索索引摘要） | 高（营销口径） |
| S3 | Panasonic Srbija — "LUMIX G фотоапарати DC-GX9K"，https://www.panasonic.com/rs/consumer/cameras-and-camcorders/lumix-g-compact-system-cameras/dc-gx9k.html | 官方规格页（摘要） | 高（营销口径） |
| S4 | DC Watch (Impress) — "パナソニック、チルト式ファインダー搭載のミラーレスカメラ「LUMIX GX7 Mark III」"，https://dc.watch.impress.co.jp/docs/news/1106301.html | 日文权威媒体（已抓取） | 高 |
| S5 | Imaging Resource — "Panasonic GX9 Review"，https://old.imaging-resource.com/PRODS/panasonic-gx9/panasonic-gx9A.HTM | 权威评测（已抓取） | 高（EVF 1280×720 的直接来源） |
| S6 | DPReview — "Panasonic Lumix DC-GX9 review"（LCD and Viewfinder 页），https://www.dpreview.com/reviews/panasonic-lumix-dc-gx9/3 | 权威评测（Cloudflare 403，引文来自搜索索引摘要） | 高（但表述易混） |
| S7 | DPReview — "Panasonic Lumix DC-GX9: Digital Photography Review"（overview / quick specs），https://www.dpreview.com/products/panasonic/slrs/panasonic_dcgx9/overview | 权威评测（摘要） | 高 |
| S8 | Wikipedia — "Panasonic Lumix DC-GX9"，https://en.wikipedia.org/wiki/Panasonic_Lumix_DC-GX9 | 百科（已抓取） | 低（LCD 1.04M 行错误） |
| S9 | Wikipedia — "Panasonic Lumix DMC-GX7"，https://en.wikipedia.org/wiki/Panasonic_Lumix_DMC-GX7 | 百科 | 中低（3:2、1,040,000 dots） |
| S10 | RCE Foto — "Panasonic Lumix DC-GX9"，https://www.rcefoto.com/en/store/milano-lainate/product/008DMLPA0000464001/ | 零售商规格页 | 低（800×600 明显错误） |
| S11 | RCE Foto — "Panasonic Lumix - GX80 / GX85"，https://www.rcefoto.com/at/store/salerno/produkt/016DMLPA0000430311/ | 零售商规格页 | 中低（720×480，与 camspex 一致） |
| S12 | camspex — "Comparison of the Panasonic Lumix GX80 (GX85) and ... GX8"，https://camspex.com/comparison.php?camera1=Panasonic+Lumix+DMC-GX80+%28GX85%29&camera2=Panasonic+Lumix+DMC-GX8-GX8 | 规格库 | 中低（1,036,800 dot） |
| S13 | Panasonic GX85 新闻稿（cdrinfo 转载）— "Panasonic LUMIX GX85 Packs High Image Quality In a Compact Body"，https://cdrinfo.com/Sections/News/Print.aspx?NewsId=45979 | 官方新闻稿转载 | 中高（2764K-dot equivalent、1040K-dot） |
| S14 | Tweakers — "Panasonic introduceert Lumix GX7-camera"，https://tweakers.net/nieuws/90526/panasonic-introduceert-lumix-gx7-camera.html | 媒体（引用松下 PR） | 中（"2,764,800 dots equivalent"） |
| S15 | DPReview Forums — "Display K20D vs. D300"，https://www.dpreview.com/forums/thread/2238262 | 论坛 | 中低（dots = 3 subpixels 的定义） |
| S16 | DPReview Forums — "The sequential field evf issue"，https://www.dpreview.com/forums/thread/4255168 | 论坛 | 低（0.39" 面板尺寸） |
| S17 | Best Mirrorless Blogs — "Panasonic announces the new Lumix GX85 (aka GX80 / GX7 II)"，https://bestmirrorlessblogs.com/news/panasonic-gx85-gx80-gx7-ii/ | 博客 | 中低（2,764k not native，3 RGB combined） |
| S18 | ManualsLib — "PANASONIC LUMIX DC-GX9 SERVICE MANUAL SUPPLEMENT Pdf Download"，https://www.manualslib.com/manual/4229465/Panasonic-Lumix-Dc-Gx9.html | 维修手册托管（封面 Order No. DSC1803005RE） | 中（证明手册存在） |
| S19 | ManualsLib — "Power(1) Block Diagram - Panasonic LUMIX DC-GX9KEG Service Manual [Page 73]"，https://www.manualslib.com/manual/3936322/Panasonic-Lumix-Dc-Gx9keg.html?page=73 | 维修手册页 | 中（可见 LCD 电源信号名） |
| S20 | 小红书 — "松下GX9更换显示屏，差点翻车"，https://www.xiaohongshu.com/discovery/item/6464c9850000000013010bd6 | 维修帖 | 低（只谈机械/排线） |
| S21 | Panasonic Malaysia 新闻稿 — "Outstanding Mobility ... LUMIX G9 ..."，https://www.panasonic.com/my/corporate/news/articles/outstanding-mobility-with-ultra-high-speed-af-and-fast-response-with-large-lvf-the-ultimate-photo-shooting-camera-lumix-g9-featuring-high-picture-quality-and-an-80-megapixel-high-resolution-mode.html | 官方新闻稿（G9 1,040K-dot 3:2、RGBW） | 中高（对照用） |
| S22 | idealo — "Panasonic Lumix DC-GX9 Body schwarz"，https://www.idealo.de/preisvergleich/OffersOfProduct/6017921_-lumix-dc-gx9-body-schwarz-panasonic.html | 比价/规格库 | 中低（3:2、1.240.000，转抄官方） |
| S23 | Danawa — "파나소닉 루믹스 DC-GX9 바디"，https://prod.danawa.com/info/?pcode=16569371 | 韩国规格库 | 中低（3:2、약 124만 화소） |
| S24 | PetaPixel — "Panasonic Lumix GX85 (GX80)"，https://petapixel.com/pixelmeter/panasonic-lumix-gx85-gx80/ | 规格库 | 中低（EVF 2.7648M dots、LCD 1.04M） |
| S25 | Imaging Resource 产品图 — GX9 背面，https://old.imaging-resource.com/PRODS/panasonic-gx9/Z-GX9-BACK.JPG | 官方产品图（本报告实测用） | 中（测量对象是产品图，非真机） |
| S26 | Frandroid — "Panasonic Lumix GX9"，https://www.frandroid.com/produits/appareils-photo/panasonic/1350617-panasonic-lumix-gx9 | 法国媒体规格页 | 低（写 "viseur Oled"，与官方 Color LCD 矛盾） |
| S27 | ServiceAndRepair（商业卖家）— "Panasonic Lumix DC GX9 GX9K GX9H GX9P 4K Camera Service Manual"，https://serviceandrepair.sellfy.store/p/czuy/ | 维修手册商业卖家 | 低-中（只用于证明手册目录结构；不下载） |
| S28 | DPReview 会员评论页 — "MaxHeadroom"，https://beta.dpreview.com/members/4268539604/comments | 论坛（具体帖未定位） | 低（"I think the resolution of the display is 1,04 (same as G80) not 1,24 million dots"，纯猜测） |
| S29 | eBay — "For Panasonic Lumix DC-GX9 GX9 LCD Display Screen With Shell Unit Parts (Silver)"，https://www.ebay.com/itm/354855348967 | 商品 listing | 低（只证明配件形态，listing 无面板型号/datasheet） |

### 8.2 本项目来源（非公开第三方，但属于实测/逆向）

| 编号 | 文件 | 内容 | 可信度 |
|---|---|---|---|
| L1 | [surface-hunt.md](surface-hunt.md) §0–§1.4（2026-12-06） | 面板/显示几何：864×480、image 720×480、render 1280×720；`0x047F2042` 反汇编；13 模式表；置信标注 | 高（反汇编 + 数据流 + dump 三方） |
| L2 | [../out/hwlogs/20261206/L1-DISPHOLD.LOG](../out/hwlogs/20261206/L1-DISPHOLD.LOG) | 真机日志：surface 1280×720 stride 5120、front/back、`PL0 w=864 h=480` | 高（真机原始日志） |
| L3 | [hw-flight-2026-12-06.md](hw-flight-2026-12-06.md) §2.3 + 追加 §L4 | "约 80%、右侧固件画面"现象；`PANELW=864` 反证"864 是平面宽度，不等于可见 864 px" | 高（操作者观察 + 日志） |
| L4 | [osd-publish.md](osd-publish.md) L465/L492 | 可见区按 864×480；G9 是 720×480，不要照抄 | 中高 |
| L5 | [info-scout.md](info-scout.md) §3 | 公开无 GX9 触摸 IC 资料；service manual `DSC1803005CE`；不要从随机镜像站下 PDF | 中高（检索结论） |
| L6 | [nova-display-port.md](nova-display-port.md) §3 | 项目按 864×480（左 720 用）设计 | 中高 |

### 8.3 逐项数据 → 来源 → 可信度

| 数据 | 数值 | 来源 | 可信度 |
|---|---|---|---|
| LCD 对角 | 3.0" / 7.5 cm | S1、S2 | 官方 |
| LCD 对角（实测） | 75.9 mm（≈2.99"） | S25 实测 | 中（±2%） |
| LCD 类型 | TFT LCD | S1 | 官方 |
| LCD 标称 dots | 约 1,240,000 | S1、S2、S3、S4、S22 | 官方（营销） |
| LCD 标称宽高比 | 3:2 | S1、S2、S22、S23 | 官方（营销） |
| LCD 物理宽高比（实测） | 1.497 ≈ 3:2 | S25 实测 | 中高 |
| LCD 像素网格 | 864×480（16:9） | L1、L2 | 高 |
| LCD 实际像素 | 864×480 = 414,720（最可能） | L1 + L2 + 算术 | 中高（面板原生 0.70–0.75） |
| LCD dots 换算 | 414,720 × 3 = 1,244,160 | 算术 | 高 |
| LCD 触摸 | 是 | S1 | 官方 |
| LCD 翻转 | 上 80°/下 45° | S6、S7 | 权威评测 |
| LCD 视野 | 约 100% | S1 | 官方 |
| EVF 类型 | Color LCD（field sequential） | S1、S5 | 官方 + 权威评测 |
| EVF 宽高比 | 16:9 | S1 | 官方 |
| EVF 标称 | 2,760,000 dots equivalent | S1、S4 | 官方 |
| EVF 实际像素 | 1280×720 = 921,600 | S5 | 高（权威评测明说） |
| EVF 放大倍率 | 1.39× / 0.7× | S1 | 官方 |
| EVF 视野/屈光度 | 100%；-4.0 ~ +3.0 | S1 | 官方 |
| EVF 眼点 | 17 mm | S5 | 权威评测 |
| EVF 面板对角 | 0.39" | S16 | 低（论坛） |
| EVF 触摸 | 无 | S1（未列触摸） | 官方默认 |
| LCD 面板型号 | 查不到 | — | — |
| LCD 驱动 IC | 查不到 | — | — |
| 触摸 IC | 查不到 | L5 | — |
| 官方手册 | 存在：DSC1803005RE/CE；含 §11/§12 | S18、S19、L5 | 中高 |
| 官方时序/寄存器 | 查不到（公开无全文） | S18、S19 | — |
| 拆解面板型号 | 查不到 | S20 | — |
| 固件社区寄存器 | 公开无；本项目有 | §6.4 | 高（本项目） |

---

## 9. 查不到清单（明确写出来，不编）

1. **LCD 面板型号**（如某型号 TFT）——查不到。
2. **LCD 驱动 IC 型号**——查不到。
3. **触摸 IC 型号**——查不到（公开零资料；本项目 L5 的阴性结论）。
4. **EVF 面板型号 / 官方对角尺寸**——查不到（0.39" 只有论坛口径）。
5. **官方维修手册的时序/分辨率寄存器内容**——查不到（手册存在，但公开只有封面/目录/图片页；无免费全文）。
6. **独立第三方对 LCD 的像素级测量**（显微镜/子像素照片）——查不到。
7. **公开固件社区对 GX9 显示寄存器的记录**——查不到（没有 CHDK/ML 类项目）。
8. **864×480 与物理 3:2 的映射方式**（非方形像素 or 横向缩放）——查不到（无 datasheet；L3 实验只说明"864 是平面宽度"）。

---

## 10. 如何把最后一环定死（建议，不是事实）

如果 lead 要把"864×480 是否面板原生"从 0.70 提到 0.95，三个可行实验：

1. **像素级拍照**：显示 1 px 棋盘格 / 竖线图案，用微距镜头拍屏幕，数 1 mm 内有多少像素列。若 864 列铺满 62.4 mm → 13.8 px/mm（72 µm/px），且像素是 1.2 高的长方形；若 720 列铺满 → 11.5 px/mm（87 µm 方形）。
2. **1:1 测试图**：在 864×480 plane 上画一条 1 px 竖线 + 一条 1 px 横线，拍屏幕看两条线是否等宽。非方形像素会让横竖线视觉宽度不同（1.2:1）。
3. **读面板时序寄存器**：如果 display controller 的 H/V total 可读（service 模式/USB 读），active width 是 864 还是 720 可直接判定；或买官方手册 §11/§12 + parts catalog 查面板零件号，再反查 datasheet。

---

## 11. 给 lead 的三句话摘要

1. **面板实际像素最可能是 864×480（414,720 像素；1,244,160 dots）**，不是 720×480——720×480 只能给出 1.04M，是 GX80/GX85 那代的口径。
2. **宽高比要分两层说**：官方规格和官方产品图实测都是 **3:2（3.0"，开窗对角 75.9 mm）**，但 **864×480 像素网格本身是 16:9**；若 864 是原生网格，像素就是非方形（约 1.2:1），公开资料没有面板 datasheet 能证实，这是唯一没定死的一环。
3. **依据是三重吻合**：1.24M ÷ 3 精确等于 864×480×3；GX9 固件显示几何函数 `0x047F2042` 把 LCD 写成 864×480（image 720×480 / render 1280×720）；真机日志 `PL0 w=864 h=480`、surface 1280×720 stride 5120——算术、反汇编、真机日志三条证据指向一致（前两条相互独立）。
