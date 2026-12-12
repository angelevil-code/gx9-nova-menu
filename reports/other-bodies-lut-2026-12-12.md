# 别的机型是怎么获得实时 LUT 的

> 2026-12-12 · 侦察 agent `other-bodies-lut`
> 只新建本文件；没有改代码、`_todo.json`、`CURRENT.md`、卡包。
> 证据级：**A** = 官方手册/源码/专利原文/本地逐字节复算；**B** = 厂商规格页/可靠媒体/第三方真机日志；**C** = 论坛、卖家、未验证自述。
> 抓取限制：Canon 规格页、DPReview 对自动抓取返回 403；这两处的句子取自搜索引擎返回的页面正文，引用保留原 URL，证据级降为 B。

---

## 0. 一页纸（三个结论）

1. **层**：量产相机的“实时 LUT”几乎都落在 **ISP 的色彩处理级**（demosaic 之后、gamma/JPEG/HEVC 编码之前），不是“拍完再套滤镜”。取景和拍照通常共用这一级；RAW 绕过它。另有少数“只上屏/上 HDMI”的 LUT（V-LogL View Assist、Monitor LUT、外接监视器），那是**输出级**，不写文件。
2. **“没硬件也做出来”的先例**：公开资料里**没有找到**“在相机 CPU 上逐像素算 729 点 3D LUT 还能实时取景”的成功案例。成功的“没有原生 LUT”案例都是**把已有的硬件 LUT 打开/喂表**：NOVA 在 GX80/GX85 上用 mode 7 写 729 节点（真机验证 live view + JPEG）；G9 2026 年的 RAM/永久解锁把 V-Log L 和“硬件 3D LUT View Assist”开出来（后者据 RAM hack 列表，B/C）。纯软件的只有 1D 曲线（CHDK，约 12 秒/张）和低分辨率显示 overlay（Magic Lantern）。
3. **给 GX9**：GX9 固件里同样有 `image+0x14E4` 的 729 节点 3D LUT section；现在 apply `0x0403E990` 只挂在 AVIO 显示链，拍照链在 `0x041C7E80` 重建 section。最可能成功的是**在拍照 builder 之后把 section 换成我们的表（4 B relay @ `0x041D0CC4`）**，或**走 Photo Style `0x0c` 的 custom LUT 指针**；不是再写一个 CPU LUT。显示链-only 的路线注定 JPEG 不带 look。

---

## 1. 机型表

### 1.1 松下（重点）

| 机型 | 原生 LUT? | 实现层 | 破解现状 | 对我们可借鉴 |
|---|---|---|---|---|
| **S9** | **是**。Real Time LUT；最多 39 个 LUT（S5II 是 10 个），可套任意 Photo Style，最多同时 2 个 LUT | **Photo Style 层 → ISP 色彩处理**；LUT 烘进 JPEG/HEIF 与视频，RAW 不烘；取景可见 | 无需破解。官方 LUMIX Lab 的 “Magic LUT” 还能从参考图生成 33 格 cube 再传回机身 | 证明“LUT 作为 Photo Style 的一个基样式”是可行产品形态；GX9 可模仿它的 base/opacity 语义。见 [S9 评测](https://www.dpreview.com/reviews/panasonic-s9-in-depth-review)、[S9 新闻稿](https://www.panasonic.com/uk/corporate/news/articles/panasonic-announces-new-lumix-s9-compact-full-frame-mirrorless-camera.html)、[S9 手册·RAW 处理](https://eww.pavc.panasonic.co.jp/dscoi/DC-S9/html/DC-S9_DVQP3138_eng/0105.html)、[LUMIX Lab Magic LUT](https://av.jpn.support.panasonic.com/support/global/cs/soft/lumix_lab/en/cts/a1.html) |
| **S5II / S5IIX** | **是**。10 个 LUT；`.cube` 2–33 点或 `.vlt`；默认 `Vlog_709` | **Photo Style 层 → ISP**。官方原话：LUT 不能应用到 RAW；拍 RAW 时“LUT 只用于取景和回放缩略图” | 无需破解。社区有 LUT 包；S5II 固件研究有 [Lightbulb](https://github.com/LoredCast/lightbulb)（RAM patch、NR/锐化/RAW 视频，**没有 LUT 功能**）和 [ShaoCI 的 UPD 容器/加密研究](https://github.com/ShaoCI-Hz/lumix-fullframe-reverse) | **最硬的“层”证据**：同一张表，JPEG/视频有、RAW 没有、取景有 —— 说明它在“编码前的渲染级”，不是 post。见 [S5II 手册·Photo Style](https://eww.pavc.panasonic.co.jp/dscoi/DC-S5M2/html/DC-S5M2_DVQP2839_eng/0069.html)、[LUT Library](https://eww.pavc.panasonic.co.jp/dscoi/DC-S5M2/html/DC-S5M2_DVQP2839_eng/0071.html) |
| **GH7** | **是**。Real Time LUT + LUT Library；ARRI LogC3 需 DMW-SFU3A | Photo Style 层 → ISP | 无需破解 | MFT 原生 RTL 的第二个证据；GX9 没有 LogC3 这条付费升级。见 [GH7 手册](https://eww.pavc.panasonic.co.jp/dscoi/DC-GH7/html/DC-GH7_DVQP3109_eng/0074.html)、[FDTimes GH7 LogC3 流程](http://www.fdtimes.com/pdfs/free/127FDTimes-Sept2024-150.pdf) |
| **G9 II** | **是**（2023 年后新机身） | Photo Style 层 → ISP | 无需破解 | 说明“原生 RTL”不是 MFT 全系，而是新处理器/新固件的产物；G9 一代没有。见 [RTL 支持机型列表](https://www.lumiluts.com/lumix-lut-not-working.html)、[G9II 手册 fw2.2](https://eww.pavc.panasonic.co.jp/dscoi/DC-G9M2/html/DC-G9M2_DVQP3016_spa/0162.html) |
| **G9（初代）** | **否**（无 RTL）。V-Log L 要买 DMW-SFU1 | **输出级**：V-LogL View Assist 把 LUT 只上监视器/HDMI，**不烘录**。2026 RAM hack 把“Hardware 3D LUT View Assist”开到所有 Photo Style | **有**：RAM hack（V-Log L + View Assist + Waveform；硬件 3D LUT View Assist in all Photo Styles）；永久解锁 [Clashiee/lumix-g9-vlog-unlock](https://github.com/Clashiee/lumix-g9-vlog-unlock)（fw2.7，NTSC 真机验证，只开 V-Log L/View Assist/Waveform） | **最接近 GX9 的同代 MFT**：证明确实存在硬件 3D LUT，且能被配置位/内存写打开；但 “View Assist” 只证明**显示级**，不证明拍照级。见 [slashcam G9 信息页](https://www.slashcam.de/info/Lumix-G9-Firmware-Hack--GH5-Features-freischalten-1302558.html)、[DMW-SFU1](https://store.panasonic.co.uk/v-log-l-upgrade-software-key-for-your-lumix-gh5-gh4-g9-fz2000-fz2500-dmw-sfu1gu) |
| **GH5 / GH5S** | **否**（无 RTL）。V-Log L 需付费升级（SFU1 系列） | **输出级**：V-LogL View Assist 读卡上的 `.vlt` LUT，只作用于监视器/HDMI（`LUT View Assist (Monitor)` / `(HDMI)`），不烘录 | GH5S 有 open gate hack（Yi Peng）；**未找到** LUT 破解 | “能自定义 .vlt 也只影响监看”的典型；对 GX9 的“显示-only”路线是下限参照。见 [GH5 fw2.3 说明](http://av.jpn.support.panasonic.com/share2/eww/en/dsc/fts/pdf/GH5_V23_ENG.pdf)、[GH5M2 手册·V-LogL View Assist](https://www.panasonic.com/content/dam/Panasonic/au/en/support_manual/lumix-cameras/DC-GH5M2-advanced-user-manual.pdf)、[open gate 汇总](https://www.slashcam.de/news/single/Aktuelle-Open-Gate-Hacks-im-Ueberblick---Welche-fun-20415.html) |
| **G95 / G100** | **否**（无 RTL/LUT 库）；V-Log L 预装 | 没有 3D LUT 导入；LUT 只能后期或外接（即使菜单里有 V-LogL View Assist，也只监看） | **未找到**破解 | “有 V-Log 但没有 LUT 管线”的现实样本：V-Log 本身不等于 LUT。见 [G95/G100 对比·V-Log L included](https://old.imaging-resource.com/cameras/panasonic/g95/vs/panasonic/g100/)、[RTL 支持列表](https://www.lumiluts.com/lumix-lut-not-working.html) |
| **G85 / G80** | **无原生 LUT**。注意：**上游 NOVA 只支持 GX80 / GX85 / GX7 Mark II，不含 G85/G80**；G85/G80 是同代 16MP Venus 的另一个机身，没有公开移植 | 同代 Venus；NOVA 在 GX80 上走的是 **ISP 3D LUT section**（G85/G80 的 section 布局未验证相同） | NOVA 上游给了：**300+ 内置 LUT + 用户 `.cube`（2–65 点）**、82 种胶片（每种是真 3D 表）、V-Log L、Cinelike D/V、L.Monochrome D、live preview；**真机验证 live view + JPEG** | **最重要的先例**：不是 CPU LUT，是把隐藏的硬件 3D LUT 打开（mode 7 + 729 节点 + 签名）。见下方 §2.1 与 `repo/` 交叉核对 |
| **GX7** | **否**（无 LUT、无 V-Log） | 老 Venus，没有可类比的 3D LUT 证据 | **未找到**任何 LUT/固件破解 | 说明“不是所有老 MFT 都值得走”；GX7 没有可复用的 LUT 结论。见 [DPR GX7 评测](https://www.dpreview.com/reviews/panasonic-lumix-dmc-gx7) |
| **GX8** | **否**（无 LUT、无 V-Log） | 同代 Venus；**有 service USB 固件解密研究**（从运行中的相机 RAM 取 AES key，解 v2.2） | [gavenomix/lumix-gx8-usb-service](https://github.com/gavenomix/lumix-gx8-usb-service)：只读研究，不解 LUT；上游还指向 flickering-star 的 GM1/GM5/**GX9** 工作 | 对 GX9 的直接意义：同代 GX8 能解固件 → GX9 固件可读、可反汇编；有固件才有“找 section/指针”的可能。见 [DPR GX8 评测](https://www.dpreview.com/reviews/panasonic-lumix-dmc-gx8) |
| **GX9** | **否**（无 V-Log、无 RTL） | 本地 NOVA 移植：GX9 固件同样有 **`image+0x14E4` 的 729 节点 3D LUT section**；apply `0x0403E990` **只在 AVIO 显示链**；拍照链 `0x041C7E80` 重建 section，只有 Photo Style `0x0c` 才有自定义 LUT 指针 | 本地：display 链地址/字段逐条复算（A）；拍照链**未接通**（待真机探针）；第三方 novax9 自述 capture（C 级）；flickering-star 有 GX9 固件解密 | 结论：GX9 的硬件 LUT 在；最可能成功的是“把拍照 builder 的 section 改成我们的表”或“走 PS `0x0c` 指针”，而不是再写一个 CPU LUT。见 `reports/lut-capture-2026-12-12.md:22-31,48-62,74` |

### 1.2 Canon / Sony / Nikon / Fuji

| 机型 | 原生 LUT? | 实现层 | 破解现状 | 对我们可借鉴 |
|---|---|---|---|---|
| **Canon EOS C70 / C300 III** | **是**：Look File，3D LUT（`.cube`，17 或 33 格） | **记录级**：Canon 规格写 “Custom LUTs can be applied directly to internal recordings via Look File function”；同一条 look 也用于 LCD/HDMI 监看 | 原生；C70 / C300 III 支持 | 证明 3D LUT 可以进“记录”而不只是监看；GX9 抓拍照链的目标形态就是这一级。见 [Canon C70 规格页](https://en.canon-cna.com/video-cameras/eos-c70/specifications/)（403，B）、[Newsshooter C70](https://www.newsshooter.com/2020/09/24/canon-eos-c70/)（403，B） |
| **Canon 5D3 / EOS M / R6（Magic Lantern）** | **否**（无 3D LUT） | **显示链 overlay**：zebra、false color、peaking 等，直接在 LiveView 的低分辨率预览图上做；另有 RAW video | ML 活跃：5D3、EOS M、R6 的 open gate/RAW；**没有** LUT 功能 | “改显示链”可以实时，但只适合低成本的逐像素判断；不适合 3×3×3 全表。见 [ML 功能表](https://wiki.magiclantern.fm/camera_help)、[open gate 汇总](https://www.slashcam.de/news/single/Aktuelle-Open-Gate-Hacks-im-Ueberblick---Welche-fun-20415.html) |
| **Canon PowerShot（CHDK）** | **否**：1D 曲线，不是 3D LUT | **机内 CPU 后处理**：CV/CVF 曲线应用到 RAW/JPEG；CVF 是为避免 RGB 曲线带来的偏色 | CHDK Custom Curves 可用；用户报告一张约 **12 秒** | **软件后处理的性能红线**：1D 都这么慢，729 点 3D 不可能在相机 CPU 上实时。见 [CHDK 手册](https://chdk.fandom.com/wiki/CHDK_1.5_User_Manual)、[CHDK 论坛实测](https://chdk.setepontos.com/d/932-custom-processing-for-jpeg-tone-curve-ca-/37) |
| **Canon Picture Style（所有 EOS）** | **否**：1D tone curve + 色彩参数，不是 3D LUT | 机内 JPEG/视频的 look 参数；官方 Picture Style Editor 存 `.PF2`，可含 RGB/La*b* gamma 曲线与特定颜色调整 | 原生；第三方 `.pf2` 可导入 | “把 LUT 烘成 PS 曲线”路线只对 1D 有效；需要跨通道色变的 film stock 做不了。见 [Canon PSE 手册](https://canon.jp/-/media/Project/Canon/CanonJP/Website/support/manual/eosd/soft-old/pse18-w-ja.pdf)、[ML 论坛·PF2 双曲线](https://www.magiclantern.fm/forum/index.php?topic=11269.0) |
| **Sony a7S III（fw 4.00+）** | **是**：16 个 User LUT | **Log shooting 管线**：LUT 可只做 preview，也可 **bake-in**（“LUT-Datei einbetten” 开/关） | 原生；无需破解 | 最新一代把“preview vs bake”做成显式开关；再次说明 LUT 在编码前。见 [slashcam fw4.00](https://www.slashcam.de/news/single/Sony-Alpha-7S-III-bekommt-neuen-Log-Aufnahmemodus--19262.html)、[Sony 官方·LUT 嵌入](https://support.sony.jp/electronics/support/e-mount-body-ilce-3000-series/articles/00301038) |
| **Sony FX3 / FX6 / FX9** | **是**：User 3D LUT / Monitor LUT | **监看/输出级**；部分机型可把 LUT 烘进记录或只写 metadata | 原生 | 专业机把 LUT 放输出级，和消费机 Photo Style 级不同；GX9 若只做输出级就落在这里。见 [Sony Monitor & Control·LUT 导入](https://helpguide.sony.net/promobile/mc/v1/en/contents/lut_import.html)、[FX6 手册·User 3D LUT](https://www.sony.com/electronics/support/res/manuals/5037/d0be68e8e24af46a3ba0ca1832a2fb41/50372179M.pdf) |
| **Sony 老 Alpha（a7 III 等）** | **否**：Picture Profile / S-Log，无用户 LUT | 固定 gamma/matrix；LUT 只能后期/外接 | 2026 Arcane Lantern open gate hack；**未找到** LUT hack | “有 S-Log 不等于有 LUT”；破解社区优先做 open gate，不做 LUT。见 [open gate 汇总](https://www.slashcam.de/news/single/Aktuelle-Open-Gate-Hacks-im-Ueberblick---Welche-fun-20415.html) |
| **Nikon Z8 / Z9 / Z6 III** | **否**：Custom Picture Control（1D 曲线 + 色彩参数），不是 3D LUT | 机内 JPEG/视频的 look 参数；可导入/导出 Picture Control | 2026 固件 hack（Z8/Z6III open gate/log）**没有** LUT | 与 Canon PS 同类：厂商给的是参数化 look，不是 3D LUT。见 [Nikon NPS·Picture Control Utility](https://nps.nikonimaging.com/technical_info/technical_solutions/picture_control_edition/picture_control_utility/)、[Nikon hack 汇总](https://www.slashcam.de/news/single/Aktuelle-Open-Gate-Hacks-im-Ueberblick---Welche-fun-20415.html) |
| **Fuji X 系列** | **否**：Film Simulation 固定；不能导入自定义 LUT | 固定 film sim 在 ISP 里烘进 JPEG/视频；F-Log View Assist 是**显示级** BT.709 预览（ON/OFF），不写文件 | **未找到** film sim / LUT 破解；社区的 “recipe” 只是 JPEG 参数集 | “固定 look 库 + 参数 recipe”是另一条产品路；它证明“机内 look”可以完全不给用户 3D 表。见 [Fuji F-Log View Assist 手册](https://app.fujifilm-dsc.com/en-int/manual/x-m5/x-m5_manual_ja_s_f.pdf)、[Fuji 官方·LUT 说明](https://digitalcamera-support-en.fujifilm.com/digitalcameraengpcdetail?aid=000008332&p=a065i00000975qpAAA&wd=) |

### 1.3 商业改装 / 外挂

| 方案 | 有 LUT? | 实现层 | 现状 | 对我们可借鉴 |
|---|---|---|---|---|
| **Atomos 监视器/录机** | **是**：`.cube` 3D LUT，8 个槽 | **HDMI/SDI 输出级**；可只监看，也可 **bake 进 ProRes/DNx 记录** | 商业现成 | 对 GX9 的“不改固件”方案：HDMI → LUT 监视器/录机；但相机自己的 JPEG 仍无 LUT。见 [Atomos LUT 支持](https://support.atomos.com/hc/en-us/articles/5457635084303-Settings-Menu-LUTs-tab)、[Sumo 规格·bake into recordings](https://www.atomos.com/tech-specs/sumo-19se/) |
| **Blackmagic Video Assist** | **是**：内置 3D LUT | 监看；可 bake 进记录；BRAW 时只写 metadata | 商业现成 | 同 Atomos；说明“输出级 LUT + 录机端烘焙”是成熟商业路径。见 [BMD 新闻稿](https://www.blackmagicdesign.com/api/print/to-pdf/media/print/release/20240412-14.pdf) |
| **Panasonic DMW-SFU1 / SFU3A** | **否**（卖的是 V-Log L / LogC3 功能位，不是 LUT 导入） | 固件功能位 | 官方付费；G9 已被 Clashiee 永久解锁 | 商业改装的第一类：卖“功能位”。GX9 没有对应的付费 LUT 项。见 [DMW-SFU1](https://store.panasonic.co.uk/v-log-l-upgrade-software-key-for-your-lumix-gh5-gh4-g9-fz2000-fz2500-dmw-sfu1gu) |
| **LUT 包 / LUMIX Lab** | 内容，不是相机能力 | App 生成/管理 33 格 cube，再传到机身 | 商业内容生态 | 说明“机身只负责喂表”，LUT 的生产可以外置。见 [LUMIX Lab Magic LUT](https://av.jpn.support.panasonic.com/support/global/cs/soft/lumix_lab/en/cts/a1.html) |

---

## 2. 三个通用问题

### 2.1 “实时 LUT”通常落在哪一层？

**结论：落在 ISP 的色彩处理级（demosaic 之后、gamma/JPEG/HEVC 编码之前），是一张 3D 表在硬件里做插值；不是拍照后处理，也不是先编码再套。**

硬件证据（任何品牌）：

- **Ambarella ISP 数据手册**把 “3D LUT color transform with gamma” 列进 image pipeline 特性（A12A55 / S5L33M）。[A12A55 datasheet](http://www.sunnywale.com/uploadfile/2018/0817/20180817042033363.pdf)（B）
- **US8223410** 专利文本：`a 3D-LUT is provided in an image processor and an imaging result is corrected by use of the 3D-LUT`；信号处理器从 **demosaic processor 13 到 gamma corrector 16**，3D-LUT 前后还有 2D LUT（19C/19D）。[US8223410](https://patents.google.com/patent/US8223410)（A，专利原文）
- **GX80 的寄存器级实证**：NOVA 写的 section 在 `image+0x14e4`，729 个节点 × `{Y,Cb,Cr}` 6-bit，index = `(iy*9+icb)*9+icr`；`sec+0x08` 的 mode 设 7 就是“自定义表”，`sec+0x04` 的 flags 决定 enable/绝对/差分。这不是 CPU 算的，是**把表交给 IP**。见 `repo/developer/src/lut3d.h:15-33`、`repo/developer/src/lut3d.c:59-78`、`repo/developer/src/feat.c:595-603`（A，本地源码）
- 通用 ISP 文档也把 3D LUT/CLUT 放在线性 RGB 的 color 级（如 CVITEK 17×17×17 CLUT）。[CVITEK ISP Tuning](https://doc.sophgo.com/cvitek-develop-docs/master/docs_latest_release/CV180x_CV181x/en/01.software/ISP/ISP_Tuning_Guide/build/html/5_Module_Function.html)（B）

**取景和拍照是否共用这一层？**

- **S5II 官方手册是最干净的证据**：Real Time LUT 是 Photo Style；LUT 用于“record pictures and videos”；同时“**LUT cannot be applied to RAW images**；拍 RAW 时 LUT 只用于 **live view** 和回放缩略图”。→ 同一张表，JPEG/视频有、RAW 没有、取景有。[S5II 手册·Photo Style](https://eww.pavc.panasonic.co.jp/dscoi/DC-S5M2/html/DC-S5M2_DVQP2839_eng/0069.html)（A）
- **GX80 的代码级证据**：LUT section 里 `sec+0x00` 是 unit（0 = live view/movie，1 = stills）；hook 跑在固件的**两个 image-processing task**里，每个 job 一次，改的是“硬件 push 前的 register image”。所以是**同一层、按 image type 分两个实例**，不是两套算法。见 `repo/developer/src/lut3d.h:15-24`、`repo/developer/src/feat.c:554-556`（A）
- **Canon C70**：Look File 的 `.cube` 同时用于 internal recording 和 LCD/HDMI 监看（Canon 规格原话）。[C70 规格](https://en.canon-cna.com/video-cameras/eos-c70/specifications/)（B，403）
- **Sony a7S III**：User LUT 可以只 preview，也可以 bake-in；开关叫 “LUT file embed”。[slashcam](https://www.slashcam.de/news/single/Sony-Alpha-7S-III-bekommt-neuen-Log-Aufnahmemodus--19262.html)（B）、[Sony 官方](https://support.sony.jp/electronics/support/e-mount-body-ilce-3000-series/articles/00301038)（A）

**但还有第二种“显示级 LUT”，不要混：**

- GH5 / G9 的 **V-LogL View Assist**：读卡上的 `.vlt`，只把 LUT 上监视器/HDMI；`LUT View Assist (Monitor)` 和 `(HDMI)` 是分开的开关。**不烘录**。[GH5M2 手册](https://www.panasonic.com/content/dam/Panasonic/au/en/support_manual/lumix-cameras/DC-GH5M2-advanced-user-manual.pdf)（A）
- Fuji 的 **F-Log View Assist**：只是把 F-Log 预览成 BT.709，ON/OFF。[Fuji 手册](https://app.fujifilm-dsc.com/en-int/manual/x-m5/x-m5_manual_ja_s_f.pdf)（A/B）
- Sony 专业机的 **Monitor LUT**：只作用于输出。[Sony Monitor & Control](https://helpguide.sony.net/promobile/mc/v1/en/contents/lut_import.html)（A）
- 外接 Atomos/Video Assist：HDMI 之后的输出级。[Atomos](https://support.atomos.com/hc/en-us/articles/5457635084303-Settings-Menu-LUTs-tab)（B）

**所以“要不要做两份”？**
- 如果目标是“取景和 JPEG 都带 look”：**一份表，但必须喂到 capture path 的那一级**。GX80 的做法是 hook 两个 image-processing task、按 unit 分别写；S5II 的做法是 Photo Style 级，取景和 JPEG 自然都拿到。
- 如果只改**显示 apply**（GX9 现在的 `0x0403E990` 在 AVIO 链），取景能变，**JPEG 不变** —— 本地 `reports/lut-capture-2026-12-12.md:22-31` 已经把这条链和拍照链分开证了。
- 如果只改**输出级**（V-LogL View Assist / HDMI / 外接），**文件永远不带**。

### 2.2 有没有“没有硬件 LUT 单元、但靠软件做出实时 LUT”的先例？

**结论：公开资料里没有找到“相机 CPU 逐像素算 729 点 3D LUT、还能实时取景/连拍”的成功案例。** 找到的“没有原生 LUT 但后来有”的案例，全部是下面五类之一：

| 类型 | 代表 | 靠什么 | 性能代价 |
|---|---|---|---|
| **A. 硬件 LUT 本来就在，只是没开放** | **NOVA / GX80**（最重要） | 写 `image+0x14e4` 的 729 节点表，mode=7，flags=0x07；签名变才重传；hook 在硬件 push 前改 register image | **≈0**：一次 ~3 KB 表拷贝；签名不变时固件直接跳过上传。真机验证 live view + JPEG（`repo/developer/docs/ENGINEERING-NOTES.md:319`） |
| **B. 付费功能位被打开** | **G9 V-Log L**（Clashiee，fw2.7） | service USB 写配置块：V-Log live gate `0x06140000=1`，dirty `0x081BFC68=1`，正常关机 flush 到 flash | 0（只是打开已有功能）；风险是永久写 flash、无官方回退 |
| **C. 纯软件 1D 曲线** | **CHDK Custom Curves** | 机内 CPU 把 CV/CVF 曲线应用到 RAW/JPEG；CVF 是为避免 RGB 曲线偏色 | **约 12 秒/张**（用户实测）—— 1D 都这样，3D 不可行 |
| **D. 显示链 overlay（不是 LUT）** | **Magic Lantern** | zebra / false color / peaking 直接在 LiveView 低分辨率预览图上算 | 低（低分辨率、逐像素阈值），但只能做“判断/染色”，不能做 3D 表 |
| **E. 外接硬件 LUT** | **Atomos / BMD Video Assist** | HDMI/SDI 后的 LUT 盒/录机；可 bake 进 ProRes/DNx | 相机 0；钱和体积在外设 |

补充：
- **G9 的“Hardware 3D LUT View Assist in all Photo Styles”** 是 RAM hack 的功能列表（slashcam 转述开发者）；据该列表，G9 的硬件 3D LUT 可以被配置位打开，但它叫 **View Assist**，只证明显示级，不证明拍照级。[slashcam G9](https://www.slashcam.de/info/Lumix-G9-Firmware-Hack--GH5-Features-freischalten-1302558.html)（B/C）
- **S5II 有第三方在跑自己的代码**（Lightbulb，RAM patch：NR/锐化/Open Gate/RAW 视频），但它**没有做 LUT**；这反过来说明“在 S5II 上改图像处理”是可行的，只是没人做 LUT。[Lightbulb](https://github.com/LoredCast/lightbulb)（B）
- **S5II/S9 的固件本身是加密的**：ShaoCI 的 UPD 容器研究显示机身数据分区为强对称加密 + ECDSA P-256；公开研究停在容器/加密/协议层，没有 LUT 函数级分析。[ShaoCI](https://github.com/ShaoCI-Hz/lumix-fullframe-reverse)（B）
- 手机/Android 上有 GPU 实时 LUT 的应用，但那是手机 SoC + GPU，不是相机机身；不能拿来当“相机 CPU 能实时 3D LUT”的证据（本轮未把它计入）。

**给“一台没有实时 LUT 的机身”的通用路径（按可行性）**：① 先查这颗 ISP 有没有隐藏的 3D LUT（GX80/GX9 有；G9 有 View Assist 级）→ 打开/喂表；② 没有 3D 表就走 Photo Style/参数化 look（1D 曲线 + 色彩，Canon/Nikon 已证明）；③ 再不行走 HDMI 外接 LUT 监视器/录机；④ 最后才是 RAW/后期。**纯软件 729 点 3D 在相机 CPU 上不在可行清单里。**

### 2.3 对 GX9 的启示：别人走过哪些路线，哪条最可能成功？

先对齐本地事实（A 级，来自 `reports/lut-capture-2026-12-12.md`）：
- GX9 固件同样有 `image+0x14E4` 的 section：729 节点、mode 7、flags 0x07、`+0xb70` 8 B 签名；比较器 `0x0423C628` 只比 bytes 0,1,2 和 `+4/+6` 两个 u16，**忽略 byte3**（`:119`、`:126`）。
- `apply 0x0403E990` 的**两个调用点都在 AVIO 输出任务**（通道 `0x23`/`0x22`）的显示 develop 链上（`:22-25`）。
- 拍照链 `0x04051C7E → 0x040513BC → 0x041D09C0 → 0x041C7E80` **重建** section：`unit=(kind!=0)`、`flags=样式表值`（mode 7 的固件值是 0x05）、`mode=样式码`；**只有 Photo Style `0x0c` 才有自定义 LUT 指针**（`:48-50`）。
- 最小改动建议是 **`0x041D0CC4` 的 4 B BL relay**：在 `0x041C7E80` 之后、`0x041D10BC` 之前改写 section，再用固件自己的 `0x0403E990(sec)` 推一次；**不要碰 `0x041C7E80`（HOT）**（`:71-80`）。

路线排序（按“最可能成功 × 代价”排）：

| 排名 | 路线 | 成功概率 | 代价 | 收益 | 依据/先例 |
|---|---|---|---|---|---|
| **1** | **拍照链 3D LUT section**：relay `0x041D0CC4`，在 builder 之后换表 + 用 `0x0403E990` 推；同时确认 unit 1/bank | **高**（机制已在 GX80 真机验证；GX9 只差拍照链接线） | 中：要写真机只读探针、找 `sec/unit`、处理 HOT 时序；不改 CPU 算法 | 取景 + JPEG 都带 look；≈0 运行时成本 | GX80 `repo/developer/src/lut3d.h:15-33`、`ENGINEERING-NOTES.md:319`；GX9 `reports/lut-capture:74-80` |
| **2** | **Photo Style `0x0c` 的 custom LUT 指针**：把某个 style record 指到我们的表（或复制一份 `0x0c` 记录），走固件自己的编码路径 | **中高**（取决于指针生命周期/引用计数） | 中低：先确认 record 结构和指针谁释放 | JPEG 自然带 look；不需要改编码器 | GX9 builder 只给 `0x0c` 指针（`reports/lut-capture:48-50`）；GX80 NOVA 把 Cinelike D/V、L.Monochrome D 加进相机 PS 菜单（`repo/docs/features.md:82-88`） |
| **3** | **1D tone curve + 色彩参数**（把 look 近似成 PS 曲线/饱和度/色相/WB） | **高**（Canon/Nikon/CHDK 都证明可行） | 低；但只能做“ tone + 简单色偏” | JPEG 直出有近似 look；对黑白/单色/简单胶片够用 | Canon PS `.PF2`、Nikon Picture Control、CHDK curves（见 §1.2） |
| **4** | **显示链-only LUT**（View Assist 式） | **确定**（GX9 现在就在这条链上） | 低 | 取景/HDMI 能看到；**JPEG 不带** | GH5/G9 的 V-LogL View Assist；GX9 `apply` 只在 AVIO（`reports/lut-capture:22-25`） |
| **5** | **V-Log/HLG gamma 合成** | 中（GX80 已合成 V-Log L 曲线） | 中；GX9 无 V-Log、无 10-bit，8-bit 4:2:0 的 log 视频要靠后期 LUT | 只对视频后期有意义；**不是机内实时 LUT** | GX80 `docs/features.md:82-88`；GX9 无 Log（[DPR GX9](https://www.dpreview.com/reviews/2007755188/panasonic-lumix-dc-gx9/)） |
| **6** | **外接 HDMI LUT 监视器/录机** | **确定**（商业现成） | 钱 + 体积；只影响外录/监看 | 相机 JPEG 不变；可作为演示/过渡 | Atomos / BMD（见 §1.3） |
| **7** | **RAW + 外部后期** | 确定 | 低 | **不是机身能力**；不满足“实时 LUT” | — |

**“别人有没有走别的路线成功的？”——有，但都不是“纯软件 3D LUT”：**
- **走 Photo Style / 参数化 look**：Canon Picture Style、Nikon Picture Control、Fuji Film Simulation —— 成功，但只能近似（1D 曲线 + 色彩参数），做不了 film stock 的跨通道色变。
- **走 V-Log/HLG 转换表**：GH5/G9 的 V-LogL View Assist、Fuji F-Log View Assist、Sony Monitor LUT —— 成功，但都是**显示级**，不写 JPEG/视频文件。
- **走外接**：Atomos / BMD Video Assist —— 成功，商业现成，但不是机身能力。
- **走“打开付费功能”**：G9 V-Log L（Clashiee）—— 成功，但那是打开已有功能，不是新写 LUT。
- **走“硬件 LUT 解锁”**：NOVA GX80 —— **目前唯一公开可复核的“没有原生 LUT 的机身获得实时 LUT（含 JPEG）”先例**；它的本质是硬件表 + register image，不是 CPU 算。
- **走“纯软件 3D LUT”**：**没找到成功案例**；CHDK 的 1D 曲线已经 12 秒/张，729 点 3D 不现实。

**给 GX9 的一句话建议**：先把 `0x041D0CC4` relay 做成只读探针 + 真机 dump（确认拍照那一路的 `sec/unit` 是否进 apply），再决定“relay 改写 section”还是“PS `0x0c` 指针”；**不要**在 GX9 上写逐像素 3D LUT，也不要把“显示链有变化”当成“JPEG 有 look”。

---

## 3. 未找到清单

1. **S5II/S9 的 Real Time LUT 函数/结构级公开分析**：只找到 UPD 容器/加密/协议研究（ShaoCI）和 RAM patch 项目（Lightbulb），没有 LUT 代码路径、表格式或调用图。
2. **G9/GH5/G95/G100 的自定义 `.cube` 导入或拍照 LUT**：只有 V-LogL View Assist（`.vlt`，显示/HDMI）；没有“LUT 进 JPEG/视频”的公开做法。
3. **GX7/GX8 的 LUT 工作**：GX8 只有 service USB 固件解密研究，没有 LUT；GX7 什么都没找到。
4. **G95/G100 的固件破解**：未找到。
5. **Fuji Film Simulation 破解 / 自定义 LUT 导入**：未找到；官方只给固定 film sim + F-Log View Assist（显示级）。
6. **Nikon 3D LUT 导入**：只有 Custom Picture Control（1D 曲线 + 色彩参数），不是 3D LUT。
7. **“无硬件 LUT、纯软件 729 点实时 LUT”的相机案例**：未找到。最接近的是 CHDK 1D 曲线（约 12 秒/张）和 ML 低分辨率 overlay。
8. **Canon ML/CHDK 的 3D LUT**：ML 只有 overlay + RAW video；CHDK 只有 1D CV/CVF 曲线。
9. **GX9 的公开 LUT 破解**：除本地 NOVA 移植和第三方 novax9 的 capture 自述（C 级）外，没有可独立复核的公开实现。
10. **Canon C70/C300 III 的完整 Look File 白皮书**：规格页/新闻页可访问性差（403），只拿到搜索引擎摘要；没有拿到 Canon 官方对“LUT 在 pipeline 哪一级、是否 33 格、是否影响 RAW”的完整原文。

---

## 4. 本地交叉核对（`repo/`，以本地源码为准）

**上游 NOVA 在 GX80/GX85 上到底给了什么**（这是本报告最重要的一条，直接回答“没有原生 LUT 的机身怎么补”）：

- **Real-Time LUT（菜单里叫 Live LUT）**：300+ 内置 LUT + 用户 `.cube`（2–65 点，相机内转换）+ 2 个内置 V-Log LUT；base 可选“相机样式”或“V-Log L”；有 opacity；有 live preview。`repo/README.md:76-77`、`repo/docs/features.md:59-70`（A）
- **82 种胶片**：每种是真正的 3D 色表，带 Film WB、强度、颗粒；RAW 不动。`repo/README.md:68-70`、`repo/docs/features.md:22-30`（A）
- **V-Log L**：真 V-Log L 曲线 + V-Gamut LUT；**Cinelike D/V** 和 **L.Monochrome D** 被加进相机自己的 Photo Style 菜单。`repo/README.md:78-80`、`repo/docs/features.md:82-88`（A）
- **实现层**：不是 CPU 逐像素，是 **ISP 3D LUT section** —— `image+0x14e4`，729 节点 × `{Y,Cb,Cr}` 6-bit，`sec+0x08=7`（custom），`sec+0x04` flags（0x07 绝对；0x05 只作用于 chroma，硬件实测），`+0xb70` 8 B 签名，签名不变固件不重传。`repo/developer/src/lut3d.h:15-33`、`repo/developer/src/lut3d.c:59-78`（A）
- **hook 位置**：固件的**两个 image-processing task**，每个 job 一次，在硬件 push 前改 register image；`feat_ip_edit` 依次做 WB、tone、chroma、LUT、grain。`repo/developer/src/feat.c:554-556`、`:595-603`（A）
- **真机结果**：3D LUT（flags 0x07）**已在相机上验证 live view 和 JPEG**；0x05 只改 chroma 是硬件行为。`repo/developer/docs/ENGINEERING-NOTES.md:319`（A）
- **重要修正**：上游 NOVA **只支持 GX80 / GX85 / GX7 Mark II**，**不支持 G85/G80**（G85/G80 是同代 16MP Venus 的另一个机身，没有公开移植）。`repo/README.md:9`（A）

**GX9 的本地现状**（与上面的“上游能力”对齐）：
- 同一 section 在 GX9 存在，字段/比较器逐条对上（`reports/lut-capture-2026-12-12.md:115-126`）。
- 但 apply 只在 AVIO 显示链；拍照链重建 section、不调用 apply（`:22-31`、`:48-50`）。
- 最小改动是 `0x041D0CC4` 的 4 B BL relay；不要碰 `0x041C7E80`（HOT）（`:71-80`）。
- 当前 JPEG 是否带 LUT 还没有一手真机结论：`LUTHOOK` 尚未真机验证（`CURRENT.md:83-84` 被报告引用）；“预览有、JPEG 没有”目前只有 novax9 的 C 级自述，而 FuchaZ 的 2B2 真机日志/照片（B 级）反而显示 JPEG 出 LUT（`reports/lut-capture:84-90`）。**这正是下一步要用 `reports/lut-jpeg-test-2026-12-12.md` 的判决实验去回答的。**

---

## 5. 主要来源（按主题）

- 松下官方手册：S5II [Photo Style](https://eww.pavc.panasonic.co.jp/dscoi/DC-S5M2/html/DC-S5M2_DVQP2839_eng/0069.html) / [LUT Library](https://eww.pavc.panasonic.co.jp/dscoi/DC-S5M2/html/DC-S5M2_DVQP2839_eng/0071.html)；S9 [RAW 处理](https://eww.pavc.panasonic.co.jp/dscoi/DC-S9/html/DC-S9_DVQP3138_eng/0105.html)；GH7 [RTL](https://eww.pavc.panasonic.co.jp/dscoi/DC-GH7/html/DC-GH7_DVQP3109_eng/0074.html)；GH5M2 [V-LogL View Assist](https://www.panasonic.com/content/dam/Panasonic/au/en/support_manual/lumix-cameras/DC-GH5M2-advanced-user-manual.pdf)
- 松下 LUT 生态：[LumiLUTs 支持机型/RAW 说明](https://www.lumiluts.com/lumix-lut-not-working.html)、[LUMIX Lab Magic LUT](https://av.jpn.support.panasonic.com/support/global/cs/soft/lumix_lab/en/cts/a1.html)
- 松下破解：[G9 V-Log 永久解锁](https://github.com/Clashiee/lumix-g9-vlog-unlock)、[slashcam G9 RAM hack](https://www.slashcam.de/info/Lumix-G9-Firmware-Hack--GH5-Features-freischalten-1302558.html)、[GH5-VLog-Unlock](https://github.com/RCBoater21/GH5-VLog-Unlock)、[GX8 service USB](https://github.com/gavenomix/lumix-gx8-usb-service)
- S5II/S9 固件研究：[Lightbulb](https://github.com/LoredCast/lightbulb)、[ShaoCI UPD/加密](https://github.com/ShaoCI-Hz/lumix-fullframe-reverse)
- GX80 NOVA：[GitHub](https://github.com/frxncyyy/nova)、[43rumors 介绍](https://www.43rumors.com/you-can-now-have-film-looks-real-time-luts-and-cinema-video-for-your-lumix-gx80/)
- Canon：[C70 规格](https://en.canon-cna.com/video-cameras/eos-c70/specifications/)、[Newsshooter C70](https://www.newsshooter.com/2020/09/24/canon-eos-c70/)、[Picture Style Editor](https://canon.jp/-/media/Project/Canon/CanonJP/Website/support/manual/eosd/soft-old/pse18-w-ja.pdf)、[Magic Lantern 功能](https://wiki.magiclantern.fm/camera_help)、[CHDK 手册](https://chdk.fandom.com/wiki/CHDK_1.5_User_Manual)
- Sony：[a7S III fw4.00](https://www.slashcam.de/news/single/Sony-Alpha-7S-III-bekommt-neuen-Log-Aufnahmemodus--19262.html)、[LUT 嵌入](https://support.sony.jp/electronics/support/e-mount-body-ilce-3000-series/articles/00301038)、[Monitor & Control](https://helpguide.sony.net/promobile/mc/v1/en/contents/lut_import.html)
- Nikon：[Picture Control Utility](https://nps.nikonimaging.com/technical_info/technical_solutions/picture_control_edition/picture_control_utility/)
- Fuji：[F-Log View Assist](https://app.fujifilm-dsc.com/en-int/manual/x-m5/x-m5_manual_ja_s_f.pdf)、[官方 LUT 说明](https://digitalcamera-support-en.fujifilm.com/digitalcameraengpcdetail?aid=000008332&p=a065i00000975qpAAA&wd=)
- 外接：[Atomos LUT](https://support.atomos.com/hc/en-us/articles/5457635084303-Settings-Menu-LUTs-tab)、[Sumo bake-in](https://www.atomos.com/tech-specs/sumo-19se/)、[BMD Video Assist](https://www.blackmagicdesign.com/api/print/to-pdf/media/print/release/20240412-14.pdf)
- 通用 ISP/专利：[US8223410](https://patents.google.com/patent/US8223410)、[Ambarella A12A55](http://www.sunnywale.com/uploadfile/2018/0817/20180817042033363.pdf)、[CVITEK 3D LUT](https://doc.sophgo.com/cvitek-develop-docs/master/docs_latest_release/CV180x_CV181x/en/01.software/ISP/ISP_Tuning_Guide/build/html/5_Module_Function.html)
