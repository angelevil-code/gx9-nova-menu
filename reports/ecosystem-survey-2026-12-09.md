# 相机固件改造生态调研（Canon ML/CHDK 之外）

日期：2026-12-09
范围：Nikon / Sony / Fujifilm / Olympus·OM System / Ricoh / Pentax / Sigma / 其它 Lumix 外挂 / 跨品牌方法论
目的：为 GX9 + NOVA 找**可迁移的通用思路**和**别人踩过的坑**，重点回答两个卡点：
1. 菜单行 → 底层设置的**通用属性 get/set** 有没有先例；
2. **关掉/降低相机自身 OSD/UI 层**有没有公开做法。

方法：GitHub 仓库原文（README / docs / 头文件）、项目官网、行业索引站、厂商文档镜像。所有 URL 于 2026-12-09 实测可达（少数站点返回 403 是 Cloudflare 拦机器人，页面本身存在）。标注约定：**【事实】**＝来源原文可查；**【推断】**＝我据事实外推，未在来源中明写。

---

## 0. 一页纸结论

- **通用属性接口不是新问题，别人已经做到了"表 + 通用 setter"的极致**：Sigma fp 的 fpSup 证明固件里存在 **263 条 `MenuItem*` 元数据注册表**，每条元数据就紧跟在它名字字符串后面；还有 **77 条 shell 命令 / ~65 个 `menu Set*` setter**，**不传参＝getter，传参＝setter**。这是本次调研里最可直接照搬的模型。
- **"菜单只改显示不改相机"这个坑，fpSup 用一句话说透了**：直接写"当前值"那个字节**不会传播**（值变了，没有下游知道），因为设置是**输出**不是输入；改**元数据表**才会让相机自己的重算函数产出你要的值，而且能撑过 record-start 重算。**我们菜单里"当前值是占位值"很可能就是只读了/写了转储点，而不是真正的属性对象。**
- **"关相机 UI 层"在别的品牌有 4 条公开证据**：Canon ML 的 Kill Canon GUI（基线）、Sony 的 clean-HDMI（一个 app 或**一个字节 poke** `bk.elf w 0x01070a47 00`）、Nikon D5100 的 clean HDMI 固件补丁、Olympus E-M1 III 的**实时取景叠层透明度 25/50/75%** 补丁。**但 Lumix 侧没有任何公开先例** —— 这块我们确实是在开荒，不是重复劳动。
- **"数据驱动菜单"有 2 个成熟范例**：fpSup（元数据注册表 + 通用访问器）、EPM2Mod（`data/specs/*.json` + 生成器 + 把新行**注入相机自己的 Custom Menu 表**）。后者尤其重要：**它不抢显示层，而是让相机自己把我们的行画出来**。
- 明确"无"的：**Panasonic 没有公开的完整属性 ID 表**（只有 PTP 层的 32-bit 厂商码片段）；**Lumix 没有关 OSD 层的公开做法**；**Nikon 没有运行时属性 get/set**（只有离线 Exif 位域表）。

---

## 1. 总表

| 生态 | 代表项目 | 加载方式 | 参数读写方式 | 显示接管方式 | 可借点 | URL |
|---|---|---|---|---|---|---|
| **Sigma fp** | fpSup | SD 卡 `AutoRun.txt` → 固件自带 debug shell，开机无条件执行；纯 RAM，拔电还原；**只支持 FW 5.02**（固定地址） | **`menu <Setter> [值]`，无参＝getter、带参＝setter**；`MenuItem*` 元数据注册表 263 条；`mem set` 任意 32-bit poke | `display text` 写 OSD 表面 + `display osd 1` present；`display osd 0` **关层**；层是**三缓冲轮替** | ★★★ 元数据注册表思路、getter/setter 约定、三缓冲坑、"改元数据不改值" | [repo](https://github.com/wjhrdy/fpSup) · [菜单元数据](https://github.com/wjhrdy/fpSup/blob/master/docs/MENU_MODIFICATION.md) · [UI](https://github.com/wjhrdy/fpSup/blob/master/projects/ui-sup.md) · [shell 能力](https://github.com/wjhrdy/fpSup/blob/master/docs/SHELL_CAPABILITIES.md) |
| **Olympus / OM** | EPM2Mod、oly_fw_analysis、om-c-firmware、E-M1-Miii | 改**官方固件镜像**（打字节补丁）→ SD 卡走相机自己的升级流程；EPM2Mod 另有 USB camera shell + 模拟器 | **没有运行时属性 API**；补丁是"地址+字节"spec（JSON），菜单行表、调色板表、ISO 列表都是**数据表** | 不接管：**把新行注入相机自己的 Custom Menu 表**；E-M1 III 可调**叠层透明度 25/50/75%** | ★★★ spec 化补丁 + 原生菜单注入 + 叠层 alpha | [EPM2Mod](https://github.com/cfu288/EPM2Mod) · [生成器](https://github.com/cfu288/EPM2Mod/blob/main/gen/README.md) · [oly_fw_analysis](https://github.com/fishcu/oly_fw_analysis) · [om-c-firmware](https://github.com/azqeurio/om-c-firmware) · [E-M1-Miii](https://github.com/dfeldt91-blip/E-M1-Miii) |
| **Fujifilm** | FujiHack、FujiMod | FujiHack：先打**固件补丁**开 USB 读写/执行，再从主机侧加载；FujiMod：自带 patch interpreter + 运行时适配层 | 公开的是 **RTOS API 头文件**（task/IO/screen/ptp）与结构体，**没有属性表**；固件内含 SQLite 3.6.22 | `ff_screen.h` 暴露 **OpenGL 三层缓冲**（layer1/2/3）与 `fuji_rst_rect(..., transparency)` | ★★ 分层缓冲的直接物证 + "脚本文件 `AUTO_ACT.SCR` 放了没用"的阴性结论 | [FujiHack](https://github.com/fujihack/fujihack) · [ff_screen.h](https://github.com/fujihack/fujihack/blob/master/src/ff_screen.h) · [NOTES](https://github.com/fujihack/fujihack/blob/master/etc/NOTES.md) · [FujiMod](https://github.com/justjake/fujimod) |
| **Nikon** | NikonHacker、nikon-fw-key-tool、NikonFirmwarePatch | **改官方 .bin 再刷**：下载官方固件 → Patcher → 输出拷到 SD → 去掉 `.patched` 后缀 → 机身菜单升级 | **无运行时 get/set**；设置以 **Exif MakerNotes 位域表**形式离线公开（ExifTool `NikonCustom`：Index1/Tag/Writable） | **clean HDMI / uncompressed video 是固件补丁任务之一**（D5100 等） | ★★ "clean HDMI＝关 OSD"的 Nikon 路径；补丁工具的输入输出纪律 | [nikon-firmware-tools](https://github.com/Blacka4ka/nikon-firmware-tools) · [PetaPixel 流程](https://petapixel.com/2013/04/09/nikon-hack-removes-the-recording-time-limit-on-the-d3100-d5100-and-d7000/) · [Expeed/替代固件](https://en.wikipedia.org/wiki/Expeed) · [key tool](https://github.com/WonderLantern/nikon-fw-key-tool) · [NikonFirmwarePatch](https://github.com/xinmiaozhao/NikonFirmwarePatch) |
| **Sony（PMCA/Android 世代）** | OpenMemories-Tweak、Sony-PMCA-RE、PMCA-HDMICam | **不刷机**：USB 装 Android app（PMCA），像官方应用商店那样 | **设置存在 `Backup.bin` 里，约 15 000 条**；telnet root 后可 dump 固件 | app 全屏接管（Android Activity）；**clean HDMI 可去掉叠加文字**；A5000 可 telnet 后 `bk.elf w 0x01070a47 00` 一个字节出 clean HDMI | ★★★ "设置是一个大文件/表"的实证；★★ "一个字节关 OSD" | [Tweak](https://github.com/ma1co/OpenMemories-Tweak) · [PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE) · [HDMICam](https://github.com/dired/PMCA-HDMICam) · [issue #70](https://github.com/ma1co/OpenMemories-Tweak/issues/70) |
| **Sony（新世代 Linux/RTOS）** | a7iv-feature-research、Sony-Alpha-Research、a6000-fw-decomp、fx30_fw | 服务模式 USB；α1 II 可**从 SD 卡加载原生扩展**（需内部改动） | 服务模式读写设置 + **change/readback/rollback 助手**（FX30 的 `menu_survey`） | **没有 KMS/DRM 接管、没有 plane disable 的公开记录** | ★★ "改前先 readback + rollback"的工程纪律 | [a7iv](https://github.com/leogenot/sony-a7iv-feature-research) · [Alpha-Research](https://github.com/Jimmy6Smiles/Sony-Alpha-Research) · [a6000](https://github.com/nicolvus/a6000-fw-decomp) · [fx30](https://github.com/OlliV/fx30_fw) |
| **Ricoh** | GRKit、gr3x-fw-hack、GR IV 研究 | **从卡跑，不刷固件**（GRKit）；GR IV 有 factory menu + `script/startup.ttl` 启动脚本 | 通过 **USB/MTP** 与 factory menu；无公开属性表 | 不做显示接管；改的是关机图、色彩、画幅 | ★★ "卡脚本 + factory menu"是消费机里最轻的载荷方式 | [GRKit 报道](https://mirrorlessworld.com/hacks.php) · [gr3x-fw-hack](https://github.com/hhornbacher/gr3x-fw-hack) · [GR IV](https://github.com/radium-wang/ricoh-gr4-firmware-analysis-and-feature-expansion) |
| **Pentax** | Pentax Firmware Hack、benro-polaris patcher | 解密 K20D/GX20/K-m/K7 固件；K-1 II/K-3 III 走容器+stage2 策略 | 无属性表；K 系列有 PTP/MSC 模式差异（PID 区分的坑） | 无 | ★ 多机身兼容时 **PID/模式判定的坑**（K-1 II 无 PTP 接口导致静默 fallback） | [Pentax Hack 帖](https://www.dpreview.com/forums/threads/pentax-firmware-hack.2629921/) · [patcher issue](https://github.com/ian-morgan99/benro-polaris-firmware-patcher/issues/179) |
| **Panasonic（我们这一侧）** | Lumix_S5、lfr、Yi Peng GH5S、iampaulc | 服务模式 USB（`04DA:2370`）RAM 补丁；**一次性最小引导 + 之后纯 SD 管理**（`PATCHES.BIN`/`LMLX` 协议 + CRC32 + 禁写区护栏）；GM1/GM5 已可解密 | **无公开完整属性表**；只有 PTP 厂商码片段（libmtp：`0x02000010` PhotoStyle、`0x02000020` ISO…）；Lumix_S5 有 ADDRESS_TABLE | **Yi Peng 在 GH5S 上从 Fn4 开实时取景菜单**（8 个 film look + 自定义 LUT） | ★★★ 卡载荷基座架构；★★ "外挂菜单在 Lumix 上可行"的先例 | [Lumix_S5](https://github.com/yis2014/Lumix_S5) · [S1M2](https://github.com/Siegfried82/lumix-s1m2-research) · [Yi Peng](https://github.com/d3n3m4/yipeng-gh5s) · [ptp.h](https://github.com/libmtp/libmtp/blob/master/src/ptp.h) |
| **Canon（基线，非目标）** | CHDK、Magic Lantern | 卡上 `autoexec.bin` / ML 的 bootdisk 标志 | **PROP_ 属性表**：`get_prop`/`set_prop`，PropertyCase wiki + dump 脚本；ML 有 `prop_request_change`/`prop_dump` | ML 的 **Kill Canon GUI**（50D）关掉 Canon 图形避免冲突 | 基线：证明了"属性表 + 通用 get/set"这条路走得通 | [PropertyCase](https://chdk.fandom.com/wiki/PropertyCase) · [UBASIC set/get_prop](https://chdk.fandom.com/wiki/UBASIC/TutorialScratchpad) · [ML prop_request_change](https://www.magiclantern.fm/forum/index.php?topic=2932.0) |
| **跨品牌索引/方法论** | mirrorlessworld、43addict、Guthmann | — | — | — | 索引站（**396 项目 / 233 机身**）+ 第三方字节级审计的写法 | [hacks 索引](https://mirrorlessworld.com/hacks.php) · [43addict MFT 综述](https://43addict.com/2026/11/09/the-golden-age-of-mft-modding-community-developers-are-unlocking-custom-firmware-for-om-system-olympus-and-panasonic-micro-four-thirds-cameras/) · [Guthmann 审计](https://michaelguthmann.de/en/unofficial-firmware-om-system-cameras) |

---

## 2. 分生态详述（URL + 一句话结论 + 能借什么）

### 2.1 Sigma fp / fpSup —— 本次调研的最高价值目标

**加载方式【事实】**：`AutoRun.txt` 放卡根目录，开机被固件自带 shell **无条件逐行执行、无确认步骤**；工具写进未用 RAM，纯 RAM，拔电池回原厂；**只支持 Ver 5.02**，因为补丁打固定地址，换版本地址上是别的东西。（[README](https://github.com/wjhrdy/fpSup)、[CineD](https://www.cined.com/sigma-fp-fpsup-mods-add-og4k-open-gate-lossless-cinemadng-gyroflow-data-raw-monitoring/)）—— 这几乎是 NOVA 的镜像：卡载荷 + 固定地址 + 版本绑定 + 拔电还原。

**参数读写【事实】**：
- shell 命令表在 ROM `0xc0bac14c`，**77 条**，`{name[0x14], handler}` stride 0x18；`mem set` 只检查 4 字节对齐、**无范围限制**，可打 SoC 外设寄存器。
- `menu [Setter] [value]`：**不传参＝getter，传参＝setter**，约 **65 个 `Set*`**，覆盖 ISO/快门/光圈/连拍/AE/AF。
- **`MenuItem*` 元数据注册表 `0xC0700000..0xC0760000`，263 条**：每个 `"MenuItemXxx\0"` 字符串后面**紧跟**它的参数（类型标记、枚举值→宽高映射表、错误字符串）。查任何菜单项＝**找字符串，读它后面**。

**最有价值的一条教训【事实】**（[MENU_MODIFICATION.md](https://github.com/wjhrdy/fpSup/blob/master/docs/MENU_MODIFICATION.md)）：
> 直接写"UI 设置区"里那个字节，**值会变，但没有任何下游知道**；要有菜单动作才跑转换。
> 改**元数据表**之后，主设置重算时读的就是我们改过的表，**撑得住 record-start**。

他们还纠正了自己的误读：先前把"扫 0~13 只有 3 有效"记成"状态相依行为 + 隐藏尺寸"，真相是**其余值都落到 `"Invalid MovSize"`，什么都没做**。→ **我们菜单里那些"显示改了、相机没动"的行，很可能就是打在了"被写的地方"而不是"产生值的地方"，或者打进了无效枚举分支。**

**显示【事实】**：`display text` 画进 OSD 表面，`display osd 1` 才 present；**层是三缓冲轮替，每步要重复三次**否则看到上一/上上帧；切模式会清层；要持久需要注册自己的 `DrawingObserver`（`FUN_c0528300`，**vtable `+0x1c` 返回 0 才不会被自动移除**）。（[ui-sup.md](https://github.com/wjhrdy/fpSup/blob/master/projects/ui-sup.md)）

**能借**：
1. 元数据注册表模型（见 §3.1）；
2. "无参 getter / 带参 setter"的统一约定，让菜单控件与 setter 一一对应，不用逐项写代码；
3. 三缓冲轮替 ×3 的刷法 —— 与 CHDK 的"两个 buffer 都刷"是同一类坑的不同深度；
4. **DrawingObserver + 生命周期返回值**：这是"我的图层凭什么活得比固件重绘久"的通用答案。

### 2.2 Olympus / OM System —— 工程化程度最高，且有"叠层 alpha"

**生态规模【事实】**：EPM2Mod 的 [landscape 页](https://github.com/cfu288/EPM2Mod)列出同代多个项目；`Ilia/pen-ep-mods` 是 E-P1/E-P2/E-P3 的移植。2026 年这一波还包括 `fishcu/oly_fw_analysis`（PEN-F 最深，覆盖 E-M1/E-M5/E-M10/E-P7/OM-3/OM-5）、`azqeurio/om-c-firmware`（"db firmware"，约两打机型）、`nivag8899/olympus-em1m3-research`（E-M1 III，路线到机内 3D LUT）。

**加载方式【事实】**：`om-c-firmware` **下载官方固件 → 校验和验证 → 改少量字节 → 放 SD 卡 → 相机用官方升级机制刷**。Guthmann 的第三方审计给出量化：OM-1 固件近 241 MB，光圈环补丁约 **1.5 KB**，SH2 帧率补丁 **434 字节**；并明确指出"**改动字节少 ≠ 风险小**"，因为改的字节在代码里做什么，外部无法验证。（[Guthmann](https://michaelguthmann.de/en/unofficial-firmware-om-system-cameras)）——这是**给"我们只改一点点"这类论证的一记反证**，写报告/决策时值得引用。

**数据驱动【事实】**：EPM2Mod 把每个功能拆成 `data/specs/*.json`（地址+字节+符号+构建 id）+ `gen/` 生成器 + CI 校验"提交的 spec 必须等于生成器产物"；`gen/README.md` 明确写了 `custom-menu-rows-3.json`＝"**Custom Menu 表 + 新增的四行**"、`lss-menu.json`＝"Lowest S/S Setting 行的列表与文本"。也就是说：**他们不是画一个自己的菜单，而是把行塞进相机自己的菜单表**，让相机的 UI 去渲染。（[gen/README](https://github.com/cfu288/EPM2Mod/blob/main/gen/README.md)）

**显示【事实】**：E-M1 III 的 Mod Builder 1.31 加了 **live-view 叠层透明度 25/50/75%**，并把调色板补丁扩展到 SCP 与主菜单界面（[报道](https://mirrorlessworld.com/news/311-olympus-e-m1-mark-iii-mod-builder-1-31-adds-rgb-)）。**这是"把相机自己的 UI 层调淡"而不是"抢 buffer"的直接先例。**

**能借**：
1. **spec 化补丁**：一张表（地址/原字节/新字节/符号/护栏）+ 一个通用 applier + 生成器 + CI，替掉"逐项写代码"；
2. **注入原生菜单表**：如果 GX9 的菜单也是数据表，新行可以直接进相机菜单，**彻底绕开 OSD 所有权战争**（这是我认为最值得评估的一条路线）；
3. **叠层 alpha**：证明相机 UI 层的透明度是可 patch 的参数，不是硬件常量。

### 2.3 Fujifilm —— 分层缓冲的物证 + 一个诚实的阴性结论

**FujiHack【事实】**：自称" loosely based on Magic Lantern"；产出包括**固件补丁（USB 上读/写/执行）**、**记录 Fujifilm RTOS API 的 C 头文件**、**POSIX/Graphics/IO over RTOS**、视频时长与按键重映射。（[README](https://github.com/fujihack/fujihack)）

**显示结构【事实】**：`ff_screen.h` 里 `struct OpenGLBuffers { dat1, dat2, layer1, layer2, layer3 }`，注释写"Fuji 似乎对用哪个 buffer 犹豫不决 —— 下面这段在 `MEM_OPENGL_BUFFERS` **重复了 3 次**"；`fuji_rst_config1(x)` 注释是"**Layer, or something**, typically 0xf"；`fuji_rst_rect(param1 /*screen layer?*/, param2 /*layer order?*/, ..., transparency)`。（[ff_screen.h](https://github.com/fujihack/fujihack/blob/master/src/ff_screen.h)）→ **"多层 + 层序 + 透明度"在日系 RTOS 相机上是通用结构，不是 GX9 特例【推断】**。

**阴性结论【事实】**：`etc/NOTES.md` 记录固件里有 `"A:\DCAA\auto_act.scr"` 引用，但**在卡上创建该文件没有反应**；还提到固件里有 `"OSD DEBUG MODE SCREEN SELECT"` 之类字符串，调用引用它的函数**什么也没发生**。（[NOTES.md](https://github.com/fujihack/fujihack/blob/master/etc/NOTES.md)）→ **"固件里有字符串/有代码路径" ≠ "可以从外部触发"**。这条对我们判断"某个隐藏菜单/OSD 开关能不能用"很有用。

另：固件内含 SQLite 3.6.22（`FFDB`）。**【推断】**更可能是影像数据库（FFDB＝Fujifilm Database）而非相机设置存储，不宜当成"设置表"证据。

**能借**：分层的结构体原型；`AUTO_ACT.SCR` 的教训（不要因为字符串存在就假设有脚本入口）；FujiMod 的"patch interpreter + 运行时适配"分层。

### 2.4 Nikon —— 补丁流最规范，但没有运行时属性接口

**加载方式【事实】**：下载官方固件 → NikonHacker 的 Firmware Patching Tool → 输出拷到 SD → **去掉 `.patched` 后缀** → 机身菜单按标准流程升级。（[PetaPixel](https://petapixel.com/2013/04/09/nikon-hack-removes-the-recording-time-limit-on-the-d3100-d5100-and-d7000/)、[nikon-firmware-tools](https://github.com/Blacka4ka/nikon-firmware-tools)）

**做了什么【事实】**：去 5 分钟录像限制；**Uncompressed video / Clean HDMI Output（D5100 等）**。（[Expeed · Alternative firmware](https://en.wikipedia.org/wiki/Expeed)）→ **Nikon 的"关 OSD"是固件补丁，不是运行时开关。**

**有没有"属性表/EEPROM 地址表"【事实/推断】**：
- **运行时**：没有公开的 `PROP_` 式 get/set。补丁是二进制改指令。
- **离线**：有非常完整的**设置位域表**——ExifTool 的 `NikonCustom` 把每个机型的自定义设置拆成 `Index1 / TagName / Writable / Values`（例如 D5100、D500、Z8 各一张）。这是**元数据规范**，不是可调用的 setter。（[ExifTool NikonCustom](https://exiftool.org/TagNames/NikonCustom.html)）**【推断】**它能告诉我们"某个设置项在逻辑上占几位、有哪些枚举值"，对反推固件里的 setter 是有用的**对照表**。

**新世代【事实】**：`nikon-fw-key-tool` 恢复 Nikon 沿用的 XOR keystream，**Z8/Z9 也能解密/重打包并通过校验和与头摘要**；`NikonFirmwarePatch` 从官方 `.bin` 生成打过补丁的 `.bin`，且**工具无法读取机身当前版本**，不接受已打补丁的输入。（[key tool](https://github.com/WonderLantern/nikon-fw-key-tool)、[NikonFirmwarePatch](https://github.com/xinmiaozhao/NikonFirmwarePatch)）→ **"工具读不到机身版本"是这类项目的通病，版本判定只能靠用户自报** —— 我们的版本绑定策略要显式防这个。

**能借**：①补丁工具的输入/输出纪律（只从原厂输入、绝不拿打过补丁的当输入、逐字节验未改区域）；②clean HDMI＝关 OSD 的又一条证据；③Exif 位域表可作为反推 setter 的对照。

### 2.5 Sony —— 分裂成两个世界，且两边都给不出"DRM 接管"

**PMCA/Android 世代【事实】**：`OpenMemories-Tweak` 通过 USB 安装 Android app，**不刷固件**；拿到 root 后可 telnet/adb、`dd if=/dev/nflasha` dump 约 500 MB 固件；**关键发现是设置存在一个叫 `Backup.bin` 的文件里**，"大约有 **15 000 条**设置项"。（[README](https://github.com/ma1co/OpenMemories-Tweak)）→ **这是"设置＝一个大表/大文件"的最强实证**：Sony 把可被隐藏/可被解锁的东西全放在一个可读写存储里，app 只是改它。

**显示【事实】**：
- `PMCA-HDMICam` 的整个存在理由就是**去掉 HDMI 输出上的叠加文字**（clean HDMI）。它不是覆盖，而是**跑一个相机 app**，由 app 决定输出什么。（[README](https://github.com/dired/PMCA-HDMICam)）
- 更狠的一条：A5000 上通过 telnet **写一个字节** `bk.elf w 0x01070a47 00` 就能得到 1080p clean HDMI（[issue #70](https://github.com/ma1co/OpenMemories-Tweak/issues/70)）。→ **"关 OSD"在 Sony 上是一个开关字节，不是一个渲染工程。**

**新世代【事实】**：a7 IV 走**服务模式 USB** 做出快门角显示（调节仍被 6.02 门住）；α1 II 能**从 SD 卡加载原生扩展**（但需内部改动）；FX30 的研究带 **"改设置 → readback → rollback"助手**；a6000 有反编译工程。（[a7iv](https://github.com/leogenot/sony-a7iv-feature-research)、[Alpha-Research](https://github.com/Jimmy6Smiles/Sony-Alpha-Research)、[fx30](https://github.com/OlliV/fx30_fw)、[a6000](https://github.com/nicolvus/a6000-fw-decomp)）

**KMS/DRM 接管？【阴性】**：**没有找到任何公开记录**说 Sony 相机用 KMS/DRM 平面接管，也没有 plane disable / alpha 的做法被写出来。Sony 的"接管"是靠**成为前台 Android app**，不是合成器层操作。**【推断】**新世代 Sony 是 Linux 但显示路径封闭，社区没走到那一层；这条路对我们没有现成答案。

**能借**：①`Backup.bin` 式"设置集中存储"的思路 —— 若 GX9 也有一个设置 blob，改它比改 RAM 变量持久且安全；②"一个字节关 OSD"作为**搜索目标**（去找 Lumix 的等价字节），而不是从零设计合成器；③readback/rollback 纪律。

### 2.6 Ricoh / Pentax / 其它 —— 轻量载荷与兼容性坑

**Ricoh【事实】**：`GRKit` 做 film look / XPan 画幅 / 日期印，**从卡跑、什么都不刷**，覆盖 GR III/IIIx/IV；`gr3x-fw-hack` 的目标是"**不改固件**跑自定义应用，类似 Magic Lantern"；GR IV 的研究记录了**固件格式、USB/MTP 能力、factory-menu 发现**，并用 `script/startup.ttl` 做关机图替换（步骤里要求验证后**删掉 `script/startup.ttl`、把 Script 设回 Disable**）。（[索引](https://mirrorlessworld.com/hacks.php)、[gr3x-fw-hack](https://github.com/hhornbacher/gr3x-fw-hack)、[GR IV](https://github.com/radium-wang/ricoh-gr4-firmware-analysis-and-feature-expansion)）
→ **`script/startup.ttl` 是"卡脚本载荷"在消费机上的干净样本**，而且作者强调了**用完要撤**。

**Pentax【事实】**：早期有 GX20/K20D/K-m/K7 的固件解密站；`benro-polaris-firmware-patcher` 的 issue 里记录了一个非常具体的坑：**K-1 II 在 MSC 模式下枚举成 `25fb:0182`（没有 PTP 接口）**，导致自动探测 0 台相机 + 静默 fallback，掩盖真实原因；且 loader 用机型名字串匹配、camlib 用精确串 + PID 判定，**两边可能对同一台机身得出不同结论**。（[Pentax Hack 帖](https://www.dpreview.com/forums/threads/pentax-firmware-hack.2629921/)、[issue #179](https://github.com/ian-morgan99/benro-polaris-firmware-patcher/issues/179)）
→ **"多机身/多固件时，识别逻辑分叉"是真实会咬人的 bug**，我们现在只做 GX9 不受影响，但一旦扩机型就会遇到。

**Sigma/Ricoh 共同点【推断】**：**"卡上放文件 → 固件某处读它 → 执行"** 是比"刷固件"低风险一个数量级的载荷方式，代价是**版本绑定 + 固定地址**。

### 2.7 其它 Lumix 外挂（NOVA / Magic Lumix 之外）

- **`yis2014/Lumix_S5`【事实】**：三层——①5 轮 AES-128-CBC 解全部 47 分区 + **换公钥自签**（RAM 里替换 ECDSA P-256 信任锚 `K2@0x86F53722`/`K3@0x86F537C0`，真机验过机身验签函数）；②**19 个半字的纯 RAM 补丁**解锁 6K/5.9K/无限录制，电源键热重启仍生效、拔电池还原；③**SD 卡模块化基座**：`SD:\LUMIX_ML\PATCHES.BIN`，`LMLX` 协议 + CRC32 + **禁写区护栏**，设计目标是"**一次最小化引导激活 + 后续永久免 USB、纯 SD 卡管理功能、拔卡即 100% 原厂**"。（[README](https://github.com/yis2014/Lumix_S5)）
  → **这就是我们想要的架构的成品**：一次性钩子 + 卡上功能档案（`profiles_v29.json` 里 19 个半字补丁被做成"功能档案"，可 `deploy --profile`）。**强烈建议对标它的 PATCHES.BIN 格式与护栏设计。**
- **`Siegfried82/lumix-s1m2-research`【事实】**：UPD 封装、编码检验、加载链、平台源码、**PTP/USB 与配置格式**，含 GH2 阳性对照与 Leica SL3 封装比较。（[repo](https://github.com/Siegfried82/lumix-s1m2-research)）
- **`d3n3m4/yipeng-gh5s`【事实/报道】**：GH5S 的 **Cinema Menu v4.9 从实时取景的 Fn4 打开**，含构图辅助线、图像调整、音频电平，8 个内置 film look + 自定义 LUT，五语言。（[repo](https://github.com/d3n3m4/yipeng-gh5s)、[索引](https://mirrorlessworld.com/hacks.php)）
  → **"在 Lumix 实时取景上开自己的菜单"已经有先例**，说明"菜单能显示"这步别人过了；但**没有资料说它如何与相机 UI 共存**（是否关层、是否抢 plane），这仍然空白。
- **`iampaulc/open-camera-firmware` + 各机型 tools【事实】**：per-model 解密工具链（见本地 prior-art 台账）。**【阴性】**未发现其公开"属性 ID 表"。
- **Panasonic 属性 ID【部分有】**：`libmtp` 的 `ptp.h` 里有一句极关键的注释——**"Panasonic does not have regular device properties, they use some 32bit values"**，随后是 `PTP_DPC_PANASONIC_PhotoStyle 0x02000010`、`ISO 0x02000020`、`ISO_Param 0x02000021`、`ISO_UpperLimit 0x02000022`。（[ptp.h](https://github.com/libmtp/libmtp/blob/master/src/ptp.h)）
  → **Lumix 的属性是 32-bit 厂商命名空间（0x02xxxxxx），不是标准 PTP DPC**。这是我们目前能找到的、最接近"Panasonic 属性 ID 表"的公开资料，但**只是 PTP 主机侧的一小撮，不是固件内部完整枚举**。**【阴性】没有找到类似 Canon `PROP_` 的完整 Panasonic 属性表。**

### 2.8 跨品牌通用套路：有没有人总结过

**有，但以"索引 + 单项目复盘"为主，缺一篇统一的方法论论文级综述。**

- `mirrorlessworld.com/hacks.php`：**396 个项目 / 233 台机身**的结构化索引（按系统分：Canon RF、固定镜头、Fuji G/X、Hasselblad X、L-Mount、Leica M、MFT、Nikon Z、Sony E），每条带"加载方式 / 是否需要内部改动 / 是否改设置 / 测试状态"。（[索引](https://mirrorlessworld.com/hacks.php)）→ **这是目前最好的"别人做过什么"总表**，建议纳入我们的定期巡检。
- `43addict` 的 MFT 综述：把 Olympus/OM 与 Panasonic 两条线的演进写成时间线（PTool → 加密锁死 → GM1/GM5 解密 → 2026 年多项目并发）。（[文章](https://43addict.com/2026/11/09/the-golden-age-of-mft-modding-community-developers-are-unlocking-custom-firmware-for-om-system-olympus-and-panasonic-micro-four-thirds-cameras/)）
- Guthmann 的**第三方字节级审计**：不看功能宣传，只看"改了哪些字节、多大、有没有校验、能不能回滚"，并给出"改动小 ≠ 风险小"的论证。（[文章](https://michaelguthmann.de/en/unofficial-firmware-om-system-cameras)）→ **这是我们对外/对内写风险评估可以直接套的模板。**
- 学术侧：检索到 "Magic Lantern as a Platform for Digital Photography Research"（EI 2024）与一篇讨论相机固件改造的学位论文，但**原文站点对自动化访问返回 403**，本次未能取得全文，只能确认存在。**【限制】**
- **"一张表 + 一个通用 setter"确实有人做过**：fpSup（元数据注册表 + `menu` 通用分发）、EPM2Mod（spec 表 + 生成器）、CHDK/ML（PROP 表 + 通用 get/set）。**但没有任何一个项目把它抽象成跨品牌的框架/论文**——大家都在各自机型上重造同一张表。**【推断】**这正是我们可以贡献的抽象层。

---

## 3. 专节 A：「通用属性接口」在各品牌的存在情况

判定标准：
- **有**＝公开资料里有"属性 ID/表 + 通用 get 与 set 入口"，且能指名到代码/文档；
- **部分**＝有表但无统一 get/set，或只有主机侧/离线表；
- **无**＝公开资料确认没有；
- **未知**＝没找到，但不能证明不存在。

| 品牌/生态 | 判定 | 证据（一句话） | 出处 |
|---|---|---|---|
| **Canon（基线）** | **有（最完整）** | `PROP_` 属性表 + `get_prop`/`set_prop`；ML 有 `prop_request_change`、`prop_dump`、`propvalues.c` 全局量；官方还警告"设非法值可能变砖" | [PropertyCase](https://chdk.fandom.com/wiki/PropertyCase)、[UBASIC](https://chdk.fandom.com/wiki/UBASIC/TutorialScratchpad)、[ML 讨论](https://www.magiclantern.fm/forum/index.php?topic=2932.0) |
| **Sigma fp** | **有（最像"表+通用 setter"）** | 263 条 `MenuItem*` 元数据注册表（名字串后紧跟参数）+ 77 条 shell 命令 + ~65 个 `menu Set*`，**无参=getter/带参=setter**；另有一条"属性对象链"（`+0x00` id / `+0x14` 当前值 / `+0x3C` 指向元数据） | [MENU_MODIFICATION](https://github.com/wjhrdy/fpSup/blob/master/docs/MENU_MODIFICATION.md)、[SHELL_CAPABILITIES](https://github.com/wjhrdy/fpSup/blob/master/docs/SHELL_CAPABILITIES.md) |
| **Sony（PMCA 世代）** | **部分（是"大表"不是"属性 API"）** | 设置集中在 `Backup.bin`，**约 15 000 条**；app 直接改文件；主机侧另有 PTP 控制 | [Tweak README](https://github.com/ma1co/OpenMemories-Tweak) |
| **Sony（新世代）** | **部分** | 服务模式可读写设置，FX30 项目提供 change/readback/rollback；无公开属性枚举 | [fx30_fw](https://github.com/OlliV/fx30_fw) |
| **Panasonic / Lumix** | **部分（只有 PTP 32-bit 厂商码）** | `ptp.h` 明说"Panasonic 没有标准 device properties，用 32-bit 值"：PhotoStyle `0x02000010`、ISO `0x02000020/21/22`；**未找到固件内部完整属性表** | [libmtp ptp.h](https://github.com/libmtp/libmtp/blob/master/src/ptp.h) |
| **Olympus / OM** | **部分（有表，无运行时 API）** | 补丁以"地址+字节"spec 表达；菜单行表、调色板表、ISO 列表都是数据表，但没有 get/set 框架 | [EPM2Mod gen](https://github.com/cfu288/EPM2Mod/blob/main/gen/README.md) |
| **Fujifilm** | **部分/未知** | 有 RTOS API 头文件与结构体（task/IO/screen/ptp），固件含 SQLite；**没有公开属性注册表** | [FujiHack](https://github.com/fujihack/fujihack) |
| **Nikon** | **无（运行时）；有（离线元数据）** | 运行时是二进制改指令；设置以 ExifTool `NikonCustom` 位域表（Index1/Tag/Writable/Values）离线公开 | [NikonCustom](https://exiftool.org/TagNames/NikonCustom.html) |
| **Ricoh** | **无/未知** | GR IV 走 USB/MTP + factory menu + `startup.ttl`，无属性表 | [GR IV](https://github.com/radium-wang/ricoh-gr4-firmware-analysis-and-feature-expansion) |
| **Pentax** | **无/未知** | 只有固件解密与 PTP/MSC 模式差异记录 | [Pentax Hack](https://www.dpreview.com/forums/threads/pentax-firmware-hack.2629921/) |

**给我们的结论**：
1. **"通用属性接口"在相机上是成熟范式，但在 Lumix 上没人公开做出来** —— 我们要么自己找（fpSup 式"字符串后读元数据"），要么用 PTP 层（`0x02xxxxxx`）绕开固件内部。
2. **fpSup 的方法最可移植**：它不依赖符号表、不依赖调试器，只需要**在固件里找 `MenuItem*` 字符串、读它后面的参数**。GX9 固件里是否存在同类字符串，是**一个可以直接用现有 dump 验证的假设**【推断】—— 这是我认为投入产出比最高的下一步验证。
3. **"无参数=getter"这个约定值得直接抄**：它让"菜单控件"和"底层 setter"天然一一对应，是我们从"逐项写代码"走向"一张表"的关键。

---

## 4. 专节 B：「关相机 OSD/UI 层」的公开做法

| 生态 | 判定 | 公开做法 | 机制层级 | 出处 |
|---|---|---|---|---|
| **Canon（基线）** | **有** | ML 的 **Kill Canon GUI**（50D）：关掉 Canon 图形元素以避免与 ML 图形冲突，之后 preview 干净 | 固件功能开关 | 本地已整理：[external-knowledge.md](external-knowledge.md) §1.3 |
| **Sony（PMCA）** | **有（两条）** | ① 跑一个 PMCA app（`PMCA-HDMICam`）让输出不带叠加；② A5000 telnet 后 **`bk.elf w 0x01070a47 00` 一个字节** → 1080p clean HDMI | app 层 / 单字节内存写 | [HDMICam](https://github.com/dired/PMCA-HDMICam)、[issue #70](https://github.com/ma1co/OpenMemories-Tweak/issues/70) |
| **Nikon** | **有** | NikonHacker 把 "Uncompressed video / **Clean HDMI Output**" 列为固件补丁任务（D5100 等） | 固件补丁 | [Expeed](https://en.wikipedia.org/wiki/Expeed) |
| **Olympus / OM** | **有（最接近"调层"而非"关层"）** | E-M1 III Mod Builder 1.31：**live-view 叠层透明度 25/50/75%**；调色板补丁覆盖 SCP 与主菜单 | 固件补丁（alpha/调色板参数） | [报道](https://mirrorlessworld.com/news/311-olympus-e-m1-mark-iii-mod-builder-1-31-adds-rgb-) |
| **Sigma fp** | **部分（只关自己的层）** | `display osd 0` 关掉**自己**的 OSD 层；切模式会清层；要持久需注册 `DrawingObserver`（vtable `+0x1c` 返回 0 才不被自动移除） | 自有图层生命周期 | [ui-sup](https://github.com/wjhrdy/fpSup/blob/master/projects/ui-sup.md) |
| **Fujifilm** | **部分/未知** | `fuji_rst_config1(x)`＝"Layer, or something"，`fuji_rst_rect(..., transparency)`；**没有公开"关相机 UI"的写法** | 光栅化层参数 | [ff_screen.h](https://github.com/fujihack/fujihack/blob/master/src/ff_screen.h) |
| **Panasonic / Lumix（我们）** | **无公开先例** | **没有任何公开资料记录"关/降 Lumix OSD 层"**；Yi Peng 只证明能在实时取景上开自己的菜单，未说明如何与相机 UI 共存 | — | [Yi Peng](https://github.com/d3n3m4/yipeng-gh5s) |

**模式提炼【推断】**：所有成功案例都指向同一个方向——**"让固件别画"比"抢 buffer / 防守像素"便宜一个数量级**。
- Sony 是**一个字节**；
- Olympus 是**一个 alpha 参数**（25/50/75%）；
- Nikon/Canon 是**一个功能开关**；
- 没有一个是靠"接管合成器"或"每帧清屏"赢的。

**对我们的直接含义**：
1. GX9 上值得优先找的是**"这层要不要画 / 画多淡"的那个参数**，而不是继续加钩子抢所有权。检索线索：AVIO 显示层里的 layer/plane enable、alpha/transparency、blend 配置；以及服务菜单里是否有 OSD 相关开关。
2. 找不到的话，**Olympus 的"降到 25%"** 是一个中间态：不必完全关掉（避免丢对焦框/水平仪），只要把我们盖住的区域压到看不清即可。
3. **"关自己那层"（fpSup 式）与"关相机那层"是两件事**，我们的 `display osd 0` 类接口只能解决前者 —— 别把两者混为一谈。

---

## 5. 如果只能借三样，借哪三样

### 第一样：fpSup 的「元数据注册表」思路 —— 直接打我们的"占位值"卡点

**借什么**：不要再去读写"当前值"那个变量；去**找 `MenuItem*` 元数据（值域 + 枚举→实际参数映射）**，改元数据让相机自己的重算函数产出我们要的值。配套借"无参=getter / 带参=setter"的约定。

**为什么是它**：
- 它是唯一一个**明确解释"为什么改了值却不生效"**并给出正确层级的公开资料（"设置是输出不是输入，但产生它的函数在我们手上"）；
- 它是纯固件侧、不依赖 Android/DRM，和 GX9 的形态最接近；
- 它的入口判据极简单（**字符串后紧跟参数**），**用我们现有 dump 就能验证假设是否成立**，不需要新硬件。

**落地第一步（建议）**：在 GX9 固件里搜 `MenuItem`/`Menu` 前缀字符串，统计"字符串后是否跟着类型标记 + 枚举→宽高/列表映射"。有 → 直接建表；没有 → 退到 PTP `0x02xxxxxx` 或 AVIO 参数。

### 第二样：Sony「一个字节关 OSD」+ Olympus「叠层 alpha」的证据链 —— 打我们的"关 UI 层"卡点

**借什么**：不是借代码，是借**搜索目标**：把"关 OSD 层"重新定义成"找那个 enable/alpha 参数"，而不是"设计一个合成器"。

**为什么是它**：
- 四个品牌、四条独立证据（单字节、alpha 百分比、功能开关、GUI kill），**全部是参数级改动**；
- Olympus 的 25/50/75% 提供了**不牺牲功能的部分关闭**方案，正好对应我们"不能全关（会丢对焦框/水平仪）"的约束；
- Lumix 侧**确认无公开先例**，所以这条不是抄，是**用别人的方向省掉试错**。

**落地第一步（建议）**：在 AVIO 显示层里定位 layer/plane 的 enable 与 alpha/blend 字段，做一个"把 UI 层 alpha 调到 0/25%"的最小实验；同时用服务菜单交叉验证是否有 OSD 开关。

### 第三样：EPM2Mod 的「spec 化补丁 + 注入原生菜单表」—— 打我们的"逐项写代码"卡点

**借什么**：①一张 JSON 表（地址/原字节/新字节/符号/护栏）+ 通用 applier + 生成器 + CI"提交的 spec 必须等于生成器产物"；②**把新行注入相机自己的菜单表**，而不是画我们自己的菜单。

**为什么是它**：
- 它是唯一一个把"加菜单行"做成**数据**而不是代码的公开项目（`custom-menu-rows-3.json`＝Custom Menu 表 + 新增四行）；
- **如果 GX9 的菜单也是数据表，这条路能一次性绕开 OSD 所有权战争**——相机自己画，我们不用抢 buffer、不用管三缓冲、不用管模式切换清层；
- spec + 生成器 + CI 的模式能直接压掉"每加一行就改一次 C 代码"的维护成本。

**落地第一步（建议）**：确认 GX9 菜单行是否为可写的表（行文本 + 图标 + 动作指针 + 可见性）；若是，做一个"最小新增行"实验（只加一行不可点的占位行，验证不崩）。

**备选（第四样，若前三样受阻）**：`yis2014/Lumix_S5` 的 **`PATCHES.BIN` / `LMLX` + CRC32 + 禁写区护栏 + 功能档案（profiles）** 架构。它和我们的"卡载荷 + 一次性钩子"几乎同构，且已经把"拔卡即 100% 原厂"做成了设计目标。**如果三样里必须换掉一样，我会用它换掉第三样**——因为它是"架构级"的复用，而 EPM2Mod 是"方法级"的复用。

---

## 6. 阴性结论清单（明确写"无"，同样有价值）

| 问题 | 结论 | 说明 |
|---|---|---|
| Lumix 有没有公开的"关 OSD/UI 层"做法？ | **无** | 检索 GitHub / 索引站 / 论坛，未见任何 Lumix 机型记录；Yi Peng 只到"能开自己的菜单" |
| Lumix 有没有类似 Canon `PROP_` 的完整属性 ID 表？ | **无（只有 PTP 片段）** | 仅 `libmtp` 的 `0x0200001x/0x0200002x` 厂商码；无固件内部枚举 |
| Nikon 有没有运行时属性 get/set？ | **无** | 补丁改指令；设置只在 Exif 位域表里离线可见 |
| Sony 有没有用 KMS/DRM 接管或 plane disable？ | **无公开记录** | Sony 的接管是"成为前台 Android app"；新世代没走到合成器层 |
| Fujifilm 有没有"卡上脚本"入口？ | **无（至少 `AUTO_ACT.SCR` 无效）** | 作者实测：卡上创建该文件无反应 |
| 有没有跨品牌统一的"固件改造方法论"论文/框架？ | **无（只有索引与单项目复盘）** | 学术侧检索到相关论文但原文 403，未能取得全文 |
| 有没有 GX9 专用的第三方外挂菜单（NOVA 之外）？ | **无** | 与本地 prior-art 台账一致；Magic Lumix 的 GX9 支持仍是传闻 |

---

## 7. 来源可信度与限制

- **A 级（原文/源码/头文件）**：fpSup 的 docs 与头文件、FujiHack 的 `ff_screen.h`/`NOTES.md`、EPM2Mod 的 `gen/README.md`、OpenMemories-Tweak README、libmtp `ptp.h`、ExifTool `NikonCustom`、各 repo README。
- **B 级（行业媒体/索引站）**：mirrorlessworld（396 项目索引，标注了"AI 辅助摘要"）、43addict、CineD、PetaPixel。
- **C 级（论坛/单一作者）**：Magic Lantern 论坛帖、Pentax Hack 帖、OpenMemories-Tweak issue #70。
- **限制**：
  1. 本次为**文献调研**，未运行任何被调研项目的代码，也未在 GX9 上验证任何假设；
  2. 多个站点对自动化访问返回 403（Cloudflare），相关结论依赖搜索摘要与仓库内引用，**未逐字核对原文**；
  3. `mirrorlessworld` 明示部分摘要由 AI 辅助生成，其"测试状态"字段**不可当作独立验证**；
  4. Panasonic 侧的"属性对象链"是**我从 fpSup 的结构外推**，**没有任何 Lumix 证据**，§3.1 的落地第一步就是去证伪它。

---

## 8. 一句话给 lead

**别再从零设计"关 OSD"和"通用 setter"了——Sigma fp 已经证明"元数据表 + 无参 getter/带参 setter"是可行范式，Olympus 证明了 UI 层 alpha 是可 patch 的参数，Sony 证明了关 OSD 可以只是一个字节。我们要做的是在 GX9 固件里找对应的那三处，而不是发明新架构。**
