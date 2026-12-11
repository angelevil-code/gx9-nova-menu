# 别的品牌怎么改相机：能搬到 GX9 的具体做法

日期：2026-12-11 · 角色：`brand-sweep`（只读调研；未改代码、台账、卡包）
证据标注：**【事实】**＝来源原文/源码可指到；**【推断】**＝我据事实外推，未上机；**【未找到】**＝查过但没有，不编。

> **本文与已有 5 份报告的分工（避免重复）**
> - `ecosystem-survey-2026-12-09.md`：已经铺过 fpSup / EPM2Mod / Sony / Nikon / Fuji / Ricoh / Pentax 的“有什么”。
> - `borrow-ml-chdk-2026-12-09.md`：已经讲过 ML/CHDK 的 `prop_request_change` / `set_property_case` / OSD / boot flag。
> - `lumix-research-survey`、`web-sweep3`、`muyky-audit`：Lumix 侧与当日新增仓库。
>
> 本文只写它们**没有**的八块：① **fenykl**（Olympus E-M10 II，运行期模型和我们的“一次性持久改动 + 卡上二阶段 + 插件”最同构；它刷整份固件，我们只有 189 B 钩子）② **Sony FX30 的 BK4 事务护栏**（快照/白名单/读回/自动回滚）③ **libgphoto2 的 Panasonic 逐属性 PTP 通道**（`0x9402/0x9403/0x9108`）④ **厂商自带的“整机设置存卡/恢复”** ⑤ **fenykl 的一次性 `TST`（删了才跑）与双槽配置** ⑥ **Sony A7M3 的原生菜单页注入 + 机内 3D LUT** ⑦ **Pentax/Ricoh 的隐藏调试菜单** ⑧ **Luminol 的 RAM 失败计数 + `safe_mode`**（同品牌；本地 [lumix-s5-arch-2026-12-09.md](lumix-s5-arch-2026-12-09.md) 已详研，这里只抽它对我们“三版 FAT 熔断”的直接结论）。ML/CHDK 的通用 get/set 只在“新增的脏标记/按键语义”处引用，不重述。

---

## 0. 一页纸

| 痛点 | 这次找到几条可执行做法 | 最值得马上抄的一条 | 为什么是它 |
|---|---|---|---|
| **1. 大多数设置行不能安全写** | 4 条（提交护栏、逐属性 PTP、双槽日志、值白名单） | **给 `0x04270042` 包一层“读-改-写 + 掩码 diff + 快照回滚”**（FX30 已实机验证的同一套） | 不动反汇编、不改固件；能把“未知副作用”变成“检测到并撤回”，从而**安全地拿 32 行逐行做实验**，把能开的行从 6/32 扩出来 |
| **2. 必须 RAM 里跑、不能刷机** | 4 条（RAM 失败计数、TST 一次性、二阶段头/fail-open、冷/热启动恢复梯） | **Luminol 式“RAM 失败计数 + safe_mode”**（同品牌、零刷机、熔断状态不落 FAT；用 `loader_status.user[0]` 存失败计数，字段现成）；`GX9LDR.TST` 作为一次性测试载荷的补充 | 我们的卡上熔断路线栽在 FAT 标记；Luminol 把计数放 **RAM**：热重启保留、拔电池清零，连续 2–3 次异常就退回原厂，下一次启动不再进 payload |
| **3. 往厂商原生菜单里插项** | 4 条（现成空槽、原生行表注入、Button Function 表注入、隐藏调试菜单） | 短期：**先填 GX9 页 `0x15` 的 23 个现成 8 B 空槽**（不动指针/终止符）；中期：**EPM2Mod/fenykl 式表注入** | 本地 `menu-injection` 已在真机 dump 里找到 23 个空槽，`8 B` 就能让相机自己画一行；比 EPM2Mod/fenykl 的“追加行”风险低一个数量级 |

**一句话**：这轮最大的发现不是“又一个品牌”，而是 **fenykl**——它是“一次性持久改动 + 卡上二阶段 + 运行时插件”（注意：它刷的是整份改过的固件，不是 189 B 钩子；安装方式不能搬，但刷完之后的运行期技术全能搬），却已经把**原生菜单 tab、原生按键功能项、原生 Picture Mode 行、卡上 look 包、双槽配置、一次性测试载荷**全部做出来并实机验证；MIT 许可。它应该是接下来 2 周的第一参照物，而不是继续从零设计。

---

## 1. 技术清单表

| 品牌 | 项目 | 技术 | 与 GX9 的可比性 | 我们能抄的具体做法 | 落地难度 |
|---|---|---|---|---|---|
| Olympus | [**fenykl**](https://github.com/atx/fenykl)（E-M10 II） | 一次性固件 patch（整份改过的固件，官方升级流程刷入）+ 卡根 `FENYKL.BIN` 二阶段；插件 hook；**原生 Custom Menu 第 12 个 tab “L. Fenykl”**；**原生 Button Function 项 0x3BF**；**原生 Picture Mode 行**；`FENYKL.LKS` look 包；`CF0/CF1` 双槽配置；`FENYKL.TST` 一次性 | ★★★ 运行期架构同构（一次性持久改动 + 卡载荷 + hook + 菜单）；CPU/固件不同 | ①TST 删除后执行 ②双槽 seq+CRC ③原生 tab 重键 ④Button Function 表 ⑤Picture Mode enum 洞 ⑥look 包 | 中（菜单表要重新找） |
| Lumix（同品牌） | [**Luminol**](https://github.com/LumiMod/Luminol)（S5） | 1,160 B Stage-1（一次刷底座）+ 按键触发 `A:\S5_DK.BIN`；32 B 头/CRC + A/B 盘回退；**`S5BootGuard @0x07202000`：RAM 失败计数，MAX_FAILS=2 → safe_mode**；版本压到 2.0 换官方 2.9 回滚；MIT | ★★★ 同品牌、同类引导模型；但 S5 是 pvc03v，GX9 地址不同 | ①RAM 失败计数语义（`loader_status.user[0]` 可直接实现，需先测 RAM 保持） ②32 B 头/CRC ③A/B 盘回退 ④版本压低换官方回滚（需验证 GX9 版本门） | 低（只搬 BootGuard 语义）/高（整套引导） |
| Sony | [**fx30_fw**](https://github.com/OlliV/fx30_fw)（FX30 6.01） | BK4 设置容器写入：**白名单 + 单次最大改动 + 校验和 + 快照 + 读回 + 自动回滚**；**成对两字节写**；`no save ≠ 非持久`；boot loop 恢复梯 | ★★★ 都是“一个大设置块 + 整块回写”的坑 | ①提交护栏原样搬 ②“同一设置的两层表示必须成对写” ③回滚后差异判据（计数器区不计） ④冷启动验证 | 低-中 |
| Sony | [**Sony_A7M3**](https://github.com/robinshie/Sony_A7M3)（A7 III 4.04） | 在原生页里插入新分类（拍摄设置 1 第 14 页“创意外观”，保留原页 3 项）；机内 **3D LUT 405 节点**；配置代/CRC/双槽/dirty；126 个故障注入点；MIT | ★★ 菜单/色彩引擎参考；但它是持久刷机 | ①“复用原生页 + 插新分类”的对象模型 ②3D LUT 表格式与缓存刷新坑 ③配置事务与故障注入 ④“写表 ≠ ISP 生效”的验收纪律 | 高 |
| Olympus | [**EPM2Mod**](https://github.com/cfu288/EPM2Mod)（E-PM2） | 原生 Custom Menu **行表注入**（`{kind,text,setting,order,help,value_list,0}` + 子表 + 计数 + 行状态数组 + 10 处地址 load）；脚本 runner 的 build 校验/denylist/破坏性屏幕表；卡上 `EPM2LOOK.BIN` look 包；一次性设置 448 | ★★★ 行注入的数据模型最清楚；MN103 + 持久补丁 | ①先加“只读占位行”验证布局 ②行表/子表/计数/行状态要成套改 ③值只允许“实验室见过或机读到的” ④启动即清一次性标志 | 中-高 |
| Sony | [**OpenMemories / PMCA-RE**](https://github.com/ma1co/Sony-PMCA-RE) | USB 装 Android app 进 **Application List**（debug/release 证书都收）；**updater 模式跑自定义代码但“固件本身不动”**；service mode 跑代码；`Backup.bin` 约 15000 条设置 | ★★ 菜单/设置模型参考；GX9 无 Android app 平台 | ①“app 入口 = 原生菜单扩展点”的思路 ②“借用厂商 updater 分区执行、不写主固件” ③设置是“一个大文件/大表” | 低（思路）/不可搬（平台） |
| Canon | [**CHDK**](https://chdk.fandom.com/wiki/CHDK) | 卡 boot flag + `autoexec.bin`；`PROP_` 表；**ALT 模式键 + 半按快门时抑制 ALT**；DNG | ★★ 属性/按键语义；路线不可搬 | ①按键拦截时**半按快门立即让路** ②无效值会让下一次半按崩溃（A810 例） ③DNG 色彩矩阵 | 中 |
| Canon | [**Magic Lantern**](https://www.magiclantern.fm/) | `prop_request_change` 异步提交；**dirty 列表 + 正常关机时恢复 + 首次被拒重试**；按键 handler **返回 0=吞 / 1=放行**；`PROP_HANDLER` 推送读 | ★★★ 提交语义/按键语义最可直接抄 | ①写前存旧值、写后置 dirty、卸载/关机恢复 ②失败重试 ③**半按快门/ LV 键时退出自定义模式并放行** | 低 |
| Canon | [**Picture Style**](https://app.ssw.imaging-saas.canon/app/en/pse.html)（.PF2/.PF3） | 厂商允许从卡加载“照片风格”数据文件（色调曲线 + 色彩矩阵） | ★★ 色彩引擎“数据文件化”的官方先例 | 把 Photo Style 当数据表；卡上放 look 文件；原生菜单选 | 中 |
| Nikon | [**NCSET 保存/载入菜单设定**](https://chsv-origin-onlinemanual.nikonimglib.com/z50II/zh-cn-prc/09-06-33.html) | 整机菜单设置存卡（`NCSET***`），**仅同型号可载入**，文件名不能改；含 My Menu/最近设定 | ★★ 厂商级快照/恢复的完整样本 | 快照文件必须带**型号 + 文件名/序号**约束；不要跨机恢复 | 低（但 GX9 无此菜单） |
| Nikon | [**NikonCustom / NikonHacker**](https://exiftool.org/TagNames/NikonCustom.html) | 离线 Exif 位域表（Index/Tag/Writable）；固件补丁（clean HDMI 等） | ★ 只能做对照表 | 用位域表反推“一个设置占几位、有哪些合法值” | 低 |
| Fujifilm | [**FujiHack**](https://github.com/fujihack/fujihack) | 固件补丁开 USB 读写执行；**按键重映射**；`AUTO_ACT.SCR` 放卡上**无效** | ★ 按键重映射；无运行时设置 API | ①按键映射是表驱动 ②“固件里有字符串 ≠ 有外部入口”的阴性证据 | 高 |
| Ricoh | [**GR IV 研究**](https://github.com/radium-wang/ricoh-gr4-firmware-analysis-and-feature-expansion) / [**GRKit**](https://mirrorlessworld.com/hacks.php) / [**gr3x-fw-hack**](https://github.com/hhornbacher/gr3x-fw-hack) | 工厂菜单（Camera Mode Normal/Debug；Version 页限时按键序列进 `DevelopmentMenuController`）；factory script 换关机图；GRKit 卡上跑不刷机 | ★★ 隐藏原生菜单 + 卡脚本 | ①先找“已有但没显示”的工厂/调试菜单，比插行便宜 ②factory script 用完要撤 | 中 |
| Pentax | [**PK-Tether / DEVELOP.MOD**](https://www.dpreview.com/forums/thread/4010017/) | PC 端 USB 发命令开 **Camera debug mode** → 机身出现 **Development Menu**；K-5 时代也可用卡上 `DEVELOP.MOD` + `[OPEN_DEBUG_MENU]` 触发 | ★★ “不开刀、只开隐藏菜单”的先例 | ①USB 调试命令开原生调试菜单 ②卡标记开菜单（但只在旧机型验证） | 低（旧机型） |
| Sigma | [**fpSup**](https://github.com/wjhrdy/fpSup)（fp 5.02） | 卡根 `AutoRun.txt` 开机无条件跑固件自带 shell；纯 RAM，拔电还原；`menu [Setter] [value]`；**`menu dump/load/save/reset/factoryReset`**；`mem set` 无范围检查 | ★★★ 最像我们的卡载荷；有“整机设置 dump/load/save” | ①用厂商自己的 `menu save/load` 做快照/回滚 ②版本绑定 ③`prom write` 不碰 | 低（Sigma 专属）/思路可搬 |
| Panasonic | [**libgphoto2 / ptp2**](https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/ptp.h) | 厂商 PTP：`0x9402 GetProperty`、`0x9403 SetProperty`、`0x9108 ListProperty`；**30+ 个 `0x020000xx` 属性 ID**；gphoto2 已实现 ISO/快门/光圈/WB/AF 等 get/put | ★★★ 同一品牌、同一类属性通道 | **先测 GX9 的逐属性 set**：一条属性一次事务，固件自己校验；可作为 664B 整块提交的替代/对照 | 低（先测） |
| Panasonic | [**S1 Save/Restore**](https://eww.pavc.panasonic.co.jp/dscoi/DC-S1/GT_GD/DC-S1_DVQP1889ZG_full_tch.pdf) | 官方“保存/恢復相機設定”存卡（同代 S5 也有同类菜单），一张卡最多 10 份，**只能载入同机型** | ★★ 证明 Lumix 固件里有整机设置序列化 | 找 GX9 是否藏了同一套序列化/反序列化；没有就自己按同样格式做 | 中 |

---

## 2. 痛点 1：为什么“提交 A 却改了 B”，别人怎么解决

### 2.1 先换一个判断：不是“setter 有副作用”，更像“一个设置有多份表示 + 我们回写了旧块”

这轮看到的几个项目，都把“一个设置”当成**多份表示**，而不是一个变量：

- **FX30 的驱动模式**：同一逻辑设置存在**两张枚举表**里——`EXTERN_VAL_DRIVE_MODE_*`（属性 `0x02cf013b`）和 `DRIVE_MODE_*`（属性 `0x02cf02ae`）。源码注释原话：**“这两个字节必须成对写（同一设置的两层表示，缺一会被固件回退）”**。【事实】[fx30_burst.py](https://github.com/OlliV/fx30_fw/blob/main/tools/fx30_burst.py)
- **A7M3 的创意外观 LUT**：同一色彩有 **4 张表**（预览表 0、AdobeRGB 拍摄表 1、sRGB 拍摄表 2、两平面表 3）+ 选择字节 + 缓存刷新判断；只写源表不触发重打包，取景不更新。【事实】[native-3dlut.md](https://github.com/robinshie/Sony_A7M3/blob/main/docs/native-3dlut.md)
- **EPM2Mod 的菜单行**：同一行要同时存在于**行表 + 子表 + 计数 + 行状态数组 + 10 处地址 load + 页面注册表**里；少一处就错位/不显示。【事实】[NOTES.md §11](https://github.com/cfu288/EPM2Mod/blob/main/experiments/2026-11-17-auto-iso-min-shutter/NOTES.md)
- **FX30 的像素位移**：写属性字节只改“设置值”，**不改“菜单注册”**；菜单里仍然不出现条目。【事实】[pixel_shift README](https://github.com/OlliV/fx30_fw/blob/main/updates/pixel_shift_nonpersistent/README.md)

**对我们的直接含义【推断】**：664 B 块很可能不是“32 行 × 一个字段”，而是**同一批设置的 N 份表示**（当前值、影子/生效值、菜单可见性、每色彩空间副本、校验/计数）。固件整块回灌时，会把这些表示**重新归一/重算**；如果我们传进去的块带着**缓存旧值**，就会“提交 A 把 B 写回旧值”。所以第一件要排除的不是厂商 setter，而是**我们传的块是不是 live 快照**。

### 2.2 别人做过的“事务化设置”

**（a）FX30：快照 → 白名单 → 校验和 → 读回 → 自动回滚** 【事实】
`fx30_burst.py` 的写入流程是完整的“事务”：
1. 读 live BK4 容器，存快照（带 SHA-256）；
2. 补丁只允许命中**显式偏移**或**放行属性 ID**的字节，否则 `门禁拒绝`；单次改动超过上限也拒绝；
3. 写前先校验补丁后镜像的 bank checksum 自洽，否则不写；
4. `0x603/4` 写入 + `0x603/3` save；
5. 读回，逐字节 diff；目标字节没生效或校验不过 → **自动写回快照**；
6. 回滚后的判据不是“逐字节全等”，而是“校验和自洽 + 差异只落在 ≤16 字节的机身自写区（计数器/时间戳/bank 头）”——因为容器是“活”的。

源码：[fx30_burst.py](https://github.com/OlliV/fx30_fw/blob/main/tools/fx30_burst.py)。这段代码的价值不在 Sony 协议，而在**判据**：目标命中、白名单、最大改动、校验和、读回 diff、计数器区豁免、自动回滚。

**（b）fenykl：双槽 seq + CRC-32 的 A/B 提交** 【事实】
它的插件配置不是单文件，而是 `C:\FENYKL.CF0` / `CF1` 两个交替槽：
- 每份文件头 `fenykl-cfg 1 seq=N`，末行 `crc=...`；
- 载入时两份都读，**CRC 有效且 seq 更高者胜**；
- 保存时**先删另一个槽，再写，再 close**；写到一半掉电，未动的槽仍是上一代；
- 未知选项行原样保留（换 build 不丢配置）；
- 卡不在/见 USB 时关“卡 I/O 门”，只在 RAM 里脏着。

原文：[sdk/docs/config.md](https://github.com/atx/fenykl/blob/master/sdk/docs/config.md)。这正是可搬的 **A/B 双槽提交**（等价于“先写新份、校验后再切换”的 write-ahead 语义）：不是“写 664 B”，而是“先把可回滚的上一代留在另一个槽”。同一项目的原生菜单 tab 安装也是同一思路：9 处表写 + 全量 stock 校验 + 任一 word 被改就回滚（见 §4.1）——**设置/菜单这种多表结构，事务边界必须显式**。

**（c）ML：dirty 列表 + 正常关机恢复 + 首次被拒重试** 【事实】
ML 论坛原帖（a1ex）说得很直接：
> “It can - with prop_request_change. The problem of doing this is that those settings are permanent. So if you take the battery out in the middle of the operation, you end up with the setting changed.”

后来的实现不是卡上 dirty flag，而是：**内存里标 dirty → 正常关机 handler 在告诉 DryOS “可以关机”之前恢复 → 固件第一次不接受就重试**（可能在拍照中间被拒）。拔电池则保留改动。原帖（Wayback）：[ML forum #2932](https://web.archive.org/web/20250903154353/https://www.magiclantern.fm/forum/index.php?topic=2932.0)。
帖子还记录了**为什么 a1ex 不要卡上 dirty flag**：卡可能插到另一台相机；配置文件损坏会写入非法值；范围检查不够。这解释了我们卡上熔断路线为什么不可靠（不管哪一版，只要状态在卡上就**跨机、跨版本、可损坏**）。

**（d）厂商自己已经在做“整机设置快照/恢复”** 【事实】
- Nikon：`NCSET***` 文件存卡，**仅同型号可载入**，文件名不能改；含 My Menu、最近设定。[Nikon Z50II 手册](https://chsv-origin-onlinemanual.nikonimglib.com/z50II/zh-cn-prc/09-06-33.html)
- Panasonic S1（同代 S5 也有同类菜单）：`保存/恢復相機設定` 存卡，一张卡最多 10 份，**只能载入同机型**。[S1 手册 PDF](https://eww.pavc.panasonic.co.jp/dscoi/DC-S1/GT_GD/DC-S1_DVQP1889ZG_full_tch.pdf)
- Olympus/OM：OM Workspace “Customer Settings” 保存/载入；载入时**校验型号和序列号**。[OM System 说明](https://explore.omsystem.com/us/en/how-to-download-settings-in-your-camera)
- Canon：EOS Utility 可把设置存成 `.NIF` 再写回（仅部分机型）。[Canon 手册](https://cam.start.canon/zh/S003/manual/html/UG-04_Other_0060.html)
- **GX9 没有**：官方说明书里只有 `[存儲使用者設定]`（C1–C3 三组），没有 “Save/Restore Camera Setting”。【事实】[GX9 手册 PDF](https://eww.pavc.panasonic.co.jp/dscoi/DC-GX9/GC_GH_GN/DC-GX9_DVQP1479ZA_tch.pdf)

→ **GX9 缺的不是“写设置”，而是“厂商级的整机快照/回滚”**。这条路要么在固件里找隐藏的序列化例程，要么我们自己按 `CF0/CF1` 的方式补。

**（e）厂商调试/UART 命令：粒度天然更细，但不等于没有副作用** 【事实】
- Sigma fpSup：`menu [Setter] [value]` 一个 setter 一次；`mem set` 一个 32-bit 字一次；无范围检查。[SHELL_CAPABILITIES](https://github.com/wjhrdy/fpSup/blob/master/docs/SHELL_CAPABILITIES.md)
- Sony OpenMemories：telnet 后 `bk.elf w <addr> <byte>`，A5000 上一个字节关 clean HDMI。[issue #70](https://github.com/ma1co/OpenMemories-Tweak/issues/70)
- FujiHack：固件补丁开 USB 读/写/执行，主机侧一条命令一次。[FujiHack](https://github.com/fujihack/fujihack)
- Pentax PK-Tether：USB 命令切 Debug Mode，机身出现 Development Menu。[DPReview](https://www.dpreview.com/forums/thread/4010017/)

共同点：**命令粒度是“一条属性/一个字节”，不是整块**。但“粒度细”只说明接口形状，不保证底层不整块回写——FX30 的 BK4 就是“写一个属性、底层仍是 2.25 MB 容器 + 校验和”的例子。**【推断】** GX9 的服务模式/`0x5C` 也是同类通道，值得作为“独立第二通道”对照，但不能假定它绕开了 664 B 块。

### 2.3 四条可执行建议（按性价比排序）

**建议 1（马上做）：给 `0x04270042` 包一层“读-改-写 + 掩码 diff + 快照回滚”**
不要先改反汇编，先在调用层做：
1. 调用前**重新读 live 664 B**（不要用缓存块），复制成 candidate；
2. 只改目标字段；断言 `diff(candidate, live) == 目标字段的期望 mask`。**若 diff 多于目标字段，直接 abort**——这能立刻抓出“我们传了旧块”；
3. 记录 candidate + live 的 SHA-256，写“未提交”日志；
4. 调 `0x04270042`；
5. 读回，diff：只允许目标字段 + 已知易变区（计数器/时间戳）；
6. 出现 mask 外字节 → 写回调用前快照，再读回确认；
7. 把这次实验的“副作用指纹”（哪些字节会跟着动）记进一张**字段清单**；只有清单完整、且回滚可复现的行，才开放写。

验收：对 32 行逐行跑“dry-run（只算 diff 不提交）→ 真实提交 → 回读 → 回滚 → 再回读”；每行产出一条 `{row, allowed_mask, collateral[], rollback_ok, cold_boot_ok}`。**这一步不需要新的逆向，能直接把“敢开放的 6/32”变成一个可测量的数字。**

**建议 2（最便宜的新通道）：先测 GX9 的逐属性 PTP**
libgphoto2 已经证明松下有一套**按属性**的通道：
- `PTP_OC_PANASONIC_GetProperty 0x9402`、`SetProperty 0x9403`、`ListProperty 0x9108`；
- `ptp_panasonic_setdeviceproperty()` 的载荷就是 `propcode + size + value`，**一次一条属性**；
- `ptp.h` 里有 30+ 个 `PTP_DPC_PANASONIC_*`：PhotoStyle `0x02000010`、ISO `0x02000020/21/22`、快门 `0x02000030/31/32`、光圈 `0x02000040/41/42`、WB `0x02000050..55`、曝光 `0x02000060..62`、AFArea `0x02000070..73`、CameraMode `0x02000080..84` 等。

源码：[ptp.h](https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/ptp.h)、[ptp.c](https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/ptp.c)、[config.c](https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/config.c)。
**第一步（零代码）**：GX9 插 USB 进 PC 模式，跑 `gphoto2 --auto-detect`、`--list-all-config`、`--get-config iso`、`--set-config iso=...`，同时用我们的 L2 通道读回。**要验证三件事**：①是否暴露这些 vendor 属性；②`SetProperty` 是否一次只改目标；③它和 664 B 块是不是同一份存储（读回是否互相可见）。**【推断】** 如果成立，这是最值得试的“固件自己按单属性校验”写入路径，可能直接绕开整块回灌。

**建议 3（持久化侧）：用 fenykl 的 `CF0/CF1` 双槽做“我们自己的设置日志”**
不要动厂商 664 B 的存储格式，先给“我们的菜单配置/字段清单/未提交日志”用双槽：
- `NOVA.CF0` / `NOVA.CF1`：头 `seq=N`，尾 CRC-32；
- 载入两份，有效且 seq 高者胜；
- 保存：删旧槽 → 写 → close；掉电只丢最后一批；
- 未提交日志与配置分开：日志只记 `{row, pre_hash, expected_mask, post_hash, committed}`，**启动时不自动恢复**，只在菜单里给“上次写入未确认，查看/恢复”；
- 卡不在/插 USB 时关写门（fenykl 的 card gate 语义）。

原文：[config.md](https://github.com/atx/fenykl/blob/master/sdk/docs/config.md)。这比“卡上熔断文件”可靠，因为它不要求下次启动读一个“跳过”标记，而是**用另一份完好文件恢复**。

**建议 4（策略侧）：值白名单 + 破坏性操作 denylist + “运行后设置必须回到声明值”**
EPM2Mod 的脚本 runner 把“安全”做成了可执行规则：
- 脚本头校验和**用 build + variant 做种子**，不匹配不跑；
- 机内 **23 条命令前缀 denylist**（`flash`、`file rm`、`prm s` 等）无论校验和如何都拒绝；
- `script check` 拒绝**“实验室没见过、也没从这台相机读到过”的设置值**；
- 跑完要求“存储设置与声明一致、相机能干净重启”，否则判失败。

原文：[camera-scripts.md](https://github.com/cfu288/EPM2Mod/blob/main/docs/dev/camera-scripts.md)。
**抄法**：把 32 行做成一张表，字段包括 `row, setting_id, allowed_values[], collateral_mask, destructive(bool), verify()`；没有 `allowed_values` 的行一律只读；`destructive` 行永不开放；提交后跑 `verify()` + 冷启动。

### 2.4 明确不要抄的

- **不要**抄“卡上 dirty flag，下次启动自动恢复”（ML 论坛里被否的方案）：卡会换机、会损坏、会跨版本；自动应用非法值比不恢复更危险。
- **不要**抄“整块快照无条件自动回滚”：回滚本身也是一次整块写；先验证“回滚只恢复目标 + 已知易变区”，再自动化。
- **不要**在没有“值白名单”的情况下开放任何枚举行：CHDK 的 A810 例子就是 `set_prop(8,1)` 后 `shoot_half` 崩溃；值本身非法，和写入字节数无关。[CHDK 帖](https://chdk.setepontos.com/d/11551-canon-a810-crash-when-shoot_half-after-set_prop81-/7)

---

## 3. 痛点 2：不刷机的内存注入，别人怎么保证幂等/重启/崩溃恢复

### 3.1 先例矩阵：把“RAM-only”拆成三层

| 项目 | 持久改动 | 代码在哪跑 | 重启后 | 崩溃后 |
|---|---|---|---|---|
| Sigma fpSup | 无（AutoRun.txt 在卡） | 固件自带 shell，写入未用 RAM | 拔电即原厂；每次开机重跑 | 重开即原厂；`prom write` 才会碰非易失 |
| **fenykl** | **整份改过的固件（官方升级流程刷入；不是 189 B 钩子）** | **每次启动从卡根读 `FENYKL.BIN` 到 RAM** | 刷一次，之后只换卡上 payload | 删/改名卡上 `FENYKL.BIN` 即回原厂代码（payload 写过的设置/EEPROM 不会自动恢复）；`FENYKL.TST` 只跑一次 |
| **Luminol**（S5） | 1,160 B Stage-1（一次刷底座） | 按键触发 `A:\S5_DK.BIN` 到 RAM | 插件在卡上；版本 2.0 可被官方 2.9 覆盖 | `safe_mode`（RAM 计数 ≥2 退回原厂）；拔电池清计数 |
| CHDK | 无（boot flag 在卡 FAT 引导扇区） | 卡上 `autoexec.bin` | 拔卡即原厂 | 有标志无载荷会挂起（fail-stop） |
| ML | boot flag（相机侧，官方 FIR 拨） | 卡上 `autoexec.bin` | 拔卡仍可能挂起；需 DisableBootDisk | fail-stop，不是 fail-safe |
| Sony PMCA app | app 装在相机 | Android app，通常由用户在 Application List 启动（未找到自动启动的公开做法） | app 还在；设置保留 | 不随开机启动，crash 不影响开机 |
| Sony updater 模式 | **不写主固件** | 相机从**二级分区**启动自定义固件文件 | 重启回正常 | 官方 updater 可恢复；CXD90045/57 签名不可用 |
| EPM2Mod / A7M3 / FujiHack / Nikon | 持久固件补丁 | 改后的固件 | 一直在 | 需原厂固件/恢复卡 |
| Ricoh GRKit / GR IV | 无/卡脚本 | 卡上脚本/工厂脚本 | 拔卡即原厂 | 删脚本/设 Script Disable |

**结论【推断】**：真正“拔卡即原厂”的是这几类——**fpSup（纯 RAM + 卡脚本）**、**fenykl / Luminol（一次性引导 + 卡 payload）**、**CHDK（卡 boot flag + 卡 payload）**。我们是 **fenykl 的“运行期模型”同类**（一次性持久改动 + 卡上二阶段），但持久改动量级差很多：它是整份改过的固件，我们只有 189 B 钩子。**它的安装方式不可搬；能搬的是刷完之后的 TST/双槽/菜单表/look 包**。同品牌的 **Luminol** 则给了另一半：**RAM 失败计数 + safe_mode**（见 §3.2），和 fenykl 互补。

### 3.2 同品牌先例：Luminol 的 RAM 失败计数（熔断状态不落 FAT）

本地 [lumix-s5-arch-2026-12-09.md](lumix-s5-arch-2026-12-09.md) 已把 Luminol 拆过；这里只抽“它怎么处理崩溃循环”，因为这是我们三版熔断真正缺的那一块。

【事实】Luminol 的 Stage-1（1,160 B）在加载插件前做：
1. `S5BootGuard` 在 RAM `0x07202000`：`{magic, consecutive_fail, total_boots, last_crc32}`；
2. 如果 magic 有效且 `consecutive_fail >= 2` → **`safe_mode=1`，直接 return，不再进 payload**；
3. 否则正常读 `A:\S5_DK.BIN`（失败试 `B:`），CRC 过了才 `consecutive_fail++`；
4. 调 payload 入口；**入口返回 0 才清零**，非 0 或挂死就保留计数；
5. 下一次（热）重启再 +1，到 2 就 safe_mode；**拔电池冷启动清 RAM，计数归零**。

源码：[s5_devkit_loader.c](https://github.com/LumiMod/Luminol/blob/main/loader/s5_devkit_loader.c)（`S5_BOOT_GUARD_ADDR` 段、`consecutive_fail++`/清零逻辑）。文档：[install-and-rescue.md](https://github.com/LumiMod/Luminol/blob/main/docs/user/install-and-rescue.md)、[abi-v3.md](https://github.com/LumiMod/Luminol/blob/main/docs/reference/abi-v3.md)。

**为什么它比我们的 `.TRY/.DON` 强**：
- 我们的 `.TRY` 是“写一个卡上标记 → 下次启动读它 → 有就跳过”。它依赖 **FAT 写入落盘 + 下次读对 + 标记不陈旧**；任何一环坏了，要么不熔断，要么误熔断。
- Luminol 的状态在 **RAM**：本次启动内就能读到上一次的计数；热重启保留，拔电清空。它不需要下次启动去读 FAT。
- 它把“失败”定义成“payload 入口没返回 0”，而不是“文件存在/不存在”。这能覆盖“payload 跑起来但中途挂死”。

**对照我们自己的上一版**：[payload-integrity-2026-12-09.md](payload-integrity-2026-12-09.md) 的 `NOVABAD.CNT` 是“**PC 工具/人工 bump，相机侧不写**”（§6.2 明确写了原因：`fs_open(mode=1)` 会截断、错误路径不应再碰 FAT）。所以它不是强制联锁——真正的开机循环发生时，没有人去 PC 上 bump 计数。**这至少解释了 `NOVABAD.CNT` 这一版为什么“不可靠”：不是阈值不对，而是状态放在了需要人工/下一次读 FAT 的地方；如果另外两版也是卡上标记，根因相同。**

**我们这边更省事**：`loader_status` 已经在 RAM `0x03E9F100`，结构是 `{open_rc, bytes_read, ret, tries, user[4]}`（`port/gx9/sdk/gx9.h:19`）；stub 每次启动会 `tries++`（`port/gx9/loader_gx9.S:95`），`user[4]` 完全没用。**但 `tries` 数的是“所有启动”，不是“失败启动”**——直接拿它当失败计数，会把“载荷缺失/CRC 坏”的几次启动也算进去，等载荷后来变好时可能被误熔断。更稳的是用 `user[0]` 作 `fail_count`、`user[1]` 作 `boot_ok`：stub 不碰这两个字，语义和 Luminol 的 `consecutive_fail`/入口返回 0 清零完全一致，而且**零新增闪存**。详见 §3.6 建议 1。

**代价/边界【事实】**：
- 冷启动（拔电池）会清计数；如果坏状态也在 RAM，冷启动可能顺带修好；如果坏状态在设置/闪存，冷启动后还会再循环 2 次才 safe_mode。
- CRC 失败不计数（代码在 CRC 通过后才 `++`），所以“文件坏了”不会触发 safe_mode，但也不会执行；这和我们要的 fail-open 一致。
- 作者没有公开真机日志/二进制；这套语义来自源码 + 文档，本地报告也只按文档口径引用。**我们照抄语义，不抄 1,160 B 引导。**

### 3.3 fenykl 的 `FENYKL.TST`：一次性测试载荷的“删了才跑”

fenykl 的 loader 规则【事实】（[README](https://github.com/atx/fenykl/blob/master/README.md)、[sdk/README](https://github.com/atx/fenykl/blob/master/sdk/README.md)、[loader.S](https://github.com/atx/fenykl/blob/master/sdk/arch/em10ii/loader/loader.S)）：

1. 卡根有 `FENYKL.TST` 且没插 USB → 打开、读、close；
2. **先 `rpc_fremove` 删除，再用 `fileif_exists` 确认“确实不在了”**；
3. 只有确认删除成功，才做 header（magic/model/size）检查并执行；
4. **删不掉的 TST（只读属性/锁卡）永远不跑**；
5. TST 缺失/删除失败/header 坏 → 同一启动回退到 `FENYKL.BIN`；`FENYKL.BIN` 永不删除；
6. header 里带 **8 字节 model**，跨机型 payload 不跑；
7. 启动矩阵：电源开 → 跑；电池在开关已开时接入 → 跑；**按住 OK 进卡升级 → 不跑；插 USB → 不跑；关机插卡 → 不跑；看门狗复位 → 不跑（预期，未实测）**。

loader 源码里那行注释就是设计原则：
> `/* FENYKL.TST: never run it unless it is gone from the card */`

**为什么这能解决我们的问题**：我们之前想的是“写一个标记，下次启动看到就跳过”。fenykl 把它反过来：**执行前先删标记并确认删除**。崩溃发生在删除之后，下一次启动时标记已经不存在，天然不会再跑；不需要下一次正确读 FAT 来判断“该不该跳过”。**它把“状态”从“文件存在”变成了“删除成功”**，而删除成功是本次启动内可验证的。

**代价【事实】**：删除目录项不等于数据簇立刻落盘，崩溃可能留下 lost clusters；但不会重复执行。看门狗复位是否真的不跑 payload，作者标注“expected, not measured”；`FENYKL.BIN` 自己在启动时崩，继电器供电下可能 boot-loop，需要拔卡/关机。

### 3.4 EPM2Mod 的 setting 448：另一种“一次性 arm”

EPM2Mod 的卡脚本 runner 用**相机自己的设置位**做一次性 arm：
- USB 侧把 setting 448 写成 `2`；
- 开机后 runner **先把 448 重置为 1 并保存设置，然后才执行 step 1**；
- 原文：“The camera resets setting 448 to `1` and saves settings before executing step 1 so the next boot runs normally.”【事实】[camera-scripts.md](https://github.com/cfu288/EPM2Mod/blob/main/docs/dev/camera-scripts.md)

这和 fenykl TST 是同一语义的两种实现：**消费前先清除**。区别是 fenykl 用卡文件（不写相机设置），EPM2Mod 用相机设置（要写一次设置）。对我们：**能用卡文件就别用设置位**，因为写设置本身会经过 664 B 块，风险更高。

### 3.5 反例：Sony FX30 的“我没 save”仍然持久化了

这是这轮最值得贴在墙上的一条【事实】：
- FX30 的 `--apply` 只写 BK4 的 RAM 容器，**没有发 `0x603/3 save`**；读回也验过；
- 相机仍然 boot loop；
- 恢复文档原话：“no save is not a guarantee of non-persistence: the camera can sync the dirty BK4 container on shutdown/reboot even when no save was requested (observed 2026-11-04)”；
- 恢复过程：**OSS 镜头拖慢启动 + 立刻按 MODE 切 Movie 模式**，绕过 still/像素位移初始化；`--restore` 只写 RAM + **拔电池冷启动 ≥30 s**；**热重启会把 loop 带回来**（warm-boot 镜像）。
- 文档还给了恢复梯：拔卡/拔镜头/拔电池 → 播放键按住开机 → 按住 MENU 开机 → 无镜头无卡 → 抓 USB/service 窗口 → 官方固件重刷。

来源：[RECOVERY.md](https://github.com/OlliV/fx30_fw/blob/main/updates/pixel_shift_nonpersistent/RECOVERY.md)、[pixel_shift README](https://github.com/OlliV/fx30_fw/blob/main/updates/pixel_shift_nonpersistent/README.md)。

**对我们的直接含义【推断】**：
1. 我们现在的“RAM-only”只保证**代码**不落盘，不保证**我们调用的固件设置写**不落盘；Color Space 已真机验证，但别的字段未必。
2. 每次开放新行，验收必须是 **拔电池 ≥30 s 冷启动 + 再读回**，不能只 warm reboot。
3. 文档里要有“哪个模式能绕过出问题的初始化”的恢复梯；GX9 的候选是 Playback 开机、Movie 模式、拔卡、服务模式（需逐条实测，不能假设）。

### 3.6 四条可执行建议

**建议 1（首选，零刷机）：把失败计数放进 RAM，不进 FAT**
- 用 `loader_status.user[0]` 作 `fail_count`、`user[1]` 作 `boot_ok`（`loader_status` @ `0x03E9F100`；stub 只用前 4 个字，`user[4]` 空着）：
  - payload 入口先读 `fail_count`；若 `fail_count >= 3 && boot_ok != MAGIC` → 直接 `return 0`（stub 尾调原厂）；
  - 否则在 install hooks **之前** `fail_count++`，对 `loader_status` 做一次 `dcache_clean`；
  - 初始化完成、菜单第一帧画出后写 `boot_ok=MAGIC`、`fail_count=0`，再 clean 一次；
  - 中途挂死/崩溃则 fail_count 保留；热重启累加；到 3 就跳过。
- **不要直接拿 stub 的 `tries` 当失败计数**：它数的是所有启动（含载荷缺失/CRC 坏），会误熔断；`user[0]` 才是“载荷跑过几次没成功”。
- 成功判据要选“晚一点但确定”的点（菜单第一帧），不要用“payload 第一条指令执行了”。
- 冷启动会清 RAM，fail_count 归零；这是可接受的——冷启动本身就是一次“重新试”。
- 阈值取 3（比 Luminol 的 2 更保守，多给一次机会）；验收：故意让 payload 在 init 中挂死；热重启 3 次后应回原厂；拔电池后再给 3 次。
- **先做一次“RAM 保持性”测试**：写 `user[0]=0x12345678` → 热重启 → 读回。若被清零，说明这块 RAM 不是 warm 保留，改用另一个已知保留区，或退回 TST 方案；不要假设“RAM 一定保留”。

**建议 2（一次性测试载荷）：`GX9LDR.TST` 删了才跑**
- 仅用于“未知 payload 的第一次上机”，不是主崩溃保护；
- loader 读 TST → close → unlink → stat 确认不存在 → 才校验 header → 执行；删除失败不跑；
- 失败/缺失回退 `GX9LDR.BIN`；主载荷永不删除；
- 验收：截断/错 model/错 CRC 三版都回退；崩溃后下一启动不再跑 TST。

**建议 3（加载即校验 + fail-open 启动矩阵）**
- `GX9LDR.BIN` 加固定头：magic + `fw_version` + size + CRC32 + model；
- loader 在**任何 patch 之前**完成校验；失败跳回原回调；
- 照 fenykl 的表逐条实测启动原因：正常电源开 / 卡升级 / USB / 关机插卡 / 看门狗复位 / 拔电池再装；
- 结果写进卡包 README。

**建议 4（恢复梯 + 冷/热启动判据）**
照 FX30 的格式写 GX9 版：拔卡 → 拔电池 ≥30 s → 按住 Playback 开机 → 切 Movie → 服务模式读回/恢复 → 最后刷回原 189 B。每条写“期望看到什么/多久”，真机演练一次。**不要**把“拔卡即原厂”当成已证明——钩子在 flash 里，拔卡只保证载荷不跑。

### 3.7 明确不要抄的

- **不要**抄 ML 的 fail-stop（有 boot flag 无 `autoexec.bin` 会挂起）；我们要 fail-open。
- **不要**抄 CHDK 的“卡 FAT 引导扇区 boot flag”路线：那是 Canon bootloader 读的，Lumix 引导链不同；而且我们已经有 flash 钩子。
- **不要**抄 Sony updater 模式：CXD90045/57 之后签名不可用；GX9 的 UPD 也是签名验证的。
- **不要**把“看门狗复位后不跑”当已知；fenykl 自己都标了未实测。

---

## 4. 痛点 3：往厂商原生菜单里插项——这次终于有“真插进去”的样本

### 4.1 fenykl：原生 Custom Menu 第 12 个 tab（最完整的做法）

【事实】fenykl 在 E-M10 II 的 Custom Menu 里，A..K 之后插入 **“L. Fenykl”** 原生 tab：
- 相机的菜单代码自己画行、值列、选项列表、帮助弹窗、滚动（7 行/页）；**插件一个像素都不画**；
- 41 行（1 行信息 + 40 行选项）、6 页，实机跑过；
- 第 1 行是信息行 “Fenykl / Loaded”，RIGHT/OK 无效；
- 其余每行一个 cfg 选项（BOOL/ENUM），OK 打开原生选项列表，值存 `CF0/CF1`。

**它是怎么插的**（[sdk/docs/ui.md §7](https://github.com/atx/fenykl/blob/master/sdk/docs/ui.md)）：
1. **借一个“存在但本机永不显示”的 tab id**：`0x8F1`（Accessory Port 菜单的 tab C）。这个 id 已经在所有按 id 固定计数的表里有记录（tab record、tab→config 0x40、icons、row-id list 0x4D），所以不用“新建 id”，只要**改指向**；
2. 先**逐字校验所有 stock word**，任何一个不匹配就整个 install 拒绝（`ESTOCK`），一个字节都不写；
3. 按顺序改这些表（原文列 9 步，下面按逻辑拆成 10 个动作）：重键 row-style entry 79 → config 0x40 的 L1 表 → RIGHT/OK 表 → row-id list 0x4D → tab record → tab 列绿色行标 → letter list 的标题/帮助 → letter list 的 RIGHT/OK 记录 → 图标记录 → 最后才把 tab id 加进 Custom tab 列表（**最后一步才让它可见**）；
4. **写指针在前、写计数在后**，保证任何时刻计数不超过它背后的表；
5. 任何一次 store 发现该 word 已被改过 → **回滚整个 install**；
6. `fenykl_ui_remove` 逐条把 stock word 放回，**后装的先撤**；
7. 启动时每 100 ms 重试 install，赶在用户按 MENU 之前。

这套“**借未使用 id + 全量 stock 校验 + 最后才可见 + 失败回滚**”是原生菜单注入里最稳的工程范式。**对我们的含义【推断】**：GX9 共享固件里大概率也有“别的机型有、GX9 没显示”的 tab/行 id；先找这种 id，比新建表项便宜得多。

### 4.2 EPM2Mod：往现有菜单组表加一行（数据模型最清楚）

【事实】`NOTES.md §11` 给出了 E-PM2 Custom Menu E 组加一行 “Lowest S/S Setting” 的完整改动：
- 行记录结构：`{kind=4, text_id=1503, setting_id=653, order=11, help_id=1504, value_list=609, 0}`；
- item table 83 行 @ `0x7EBF1FE0`，10 处地址 load；
- child list 84 项 @ `0x7EE3CBF4`；
- constants：last index 82、count 83；
- **row-state array** 166 B（RAM 到 `0x606A31BD`）；
- 组 E 行数 13→14（`.data`）；
- 值列表 56 项 + value→text 表 + descriptor + page registry。

原文：[NOTES.md §11](https://github.com/cfu288/EPM2Mod/blob/main/experiments/2026-11-17-auto-iso-min-shutter/NOTES.md)、[gen/README](https://github.com/cfu288/EPM2Mod/blob/main/gen/README.md)。
**对我们的含义**：如果 GX9 的菜单也是这种“固定 stride 行记录 + item table + child list + 计数 + 行状态数组”，那么加一行的最小实验应该是：
1. 先加一行**指向一个现有只读设置**（不接我们自己的回调），验证行能显示、能进、能退出、不崩；
2. 再加一行指向一个现有可写设置（如 Color Space），验证值能改、能回读；
3. 最后才接我们自己的 handler。
**不要**第一步就加“打开 Nova 菜单”的行——那会把菜单布局问题和回调问题混在一起。

**但在 GX9 上，先别“加新行”**：本地 [menu-injection-2026-12-09.md](menu-injection-2026-12-09.md) §2.5 已在真机 dump 里找到页 `0x15` 的 **23 个现成 8 B 空槽**（`0x05EB9660..0x05EB9710`，`id=0,state=0`；页 `0x15` 很可能是 My Menu/预分配槽页，`NM_MY_MAX=23`，C 级推断）；行格式是 `{u16 id; u8 state; u8 type; u32 sub;}`。**填一个空槽 = 8 字节，不动指针、不动终止符**，比 EPM2Mod/fenykl 的“追加行”低一个数量级的风险。前提是相机运行时不重建该页（未验证）；第一步应做只读比对 + 1 字节 `state` 实验，再填 8 字节空槽。

### 4.3 Sony A7M3：复用原生页 + 原生控件（运行时对象模型）

【事实】A7M3 项目在 `MENU → 拍摄设置 1 → 第 14 页` 插入了与“创意风格”同级的 **“创意外观”** 页：
- 保留原页的防闪烁拍摄、人脸登记、登记人脸优先三项；
- 第一页开关 + 五项色彩调节，第二页锐度/锐度范围/清晰度 + “保存”；
- 保存确认框、完成/未完成提示、返回菜单立即刷新；
- 通过替换 `viewUnified6.so` 可写数据区的 3 个虚函数入口实现，复用原厂 `@V039` 布局与按键状态机；
- 配置有 generation/CRC/双槽/迁移，更新器 126 个故障注入点、原子替换、完整回读。

原文：[native-creative-look.md](https://github.com/robinshie/Sony_A7M3/blob/main/docs/native-creative-look.md)。
它是**持久刷机**（写 `/usr` 分区），路线不能搬；但“**复用/扩展一个原生页对象，复用原生控件/布局/按键状态机，只换数据源**”是运行时也能做的思路——前提是 GX9 的菜单对象模型可枚举、可 hook。**【推断】** 难度高于 EPM2Mod/fenykl 的数据表注入，优先级放后。

### 4.4 Sony PMCA：官方扩展点（GX9 不可搬，但模型值得记）

【事实】OpenMemories/PMCA-RE 通过 USB 把自定义 Android app 装进相机的 **Application List**：
- **debug 和 release 证书都被接受**，不需要 Sony 签名；
- app 在原生应用列表里出现，用户像官方 app 一样启动；
- 卸载 app 不会恢复它改过的设置；恢复出厂会删 app；
- 另有 **updater 模式**：相机从二级分区启动自定义固件文件，**“相机固件本身不动”**，只把升级流程当执行载体；
- service mode（senser）可在运行系统上执行代码。

来源：[Sony-PMCA-RE README](https://github.com/ma1co/Sony-PMCA-RE)、[OpenMemories-Tweak README](https://github.com/ma1co/OpenMemories-Tweak)。
**判定**：GX9 没有 Android app 平台，**不可搬**；但“官方扩展点 = 最干净的原生菜单入口”这个结论成立。若 GX9 有任何“官方插件/应用”残留（比如 LUT/自定义风格导入），优先找它。

### 4.5 隐藏调试菜单：比“插行”便宜一个数量级

- **Pentax**：PK-Tether 通过 USB 发 “Camera debug mode on”，机身重启后出现 **Development Menu**；K-5 时代也可用卡上 `DEVELOP.MOD` + `00077760.502`（内容 `[OPEN_DEBUG_MENU]`）触发。用完要 “debug mode off”。来源：[DPReview 步骤](https://www.dpreview.com/forums/thread/4010017/)、[法文论坛记录](https://www.chassimages.com/forum/index.php/topic,327049.msg8348026.html)
- **Ricoh GR IV**：Camera Mode Normal/Debug；Version 页在 Debug 下识别限时按键序列（Play→Play→DISP→MENU 或 Down→Left→Fn→MENU）进 `DevelopmentMenuController`；实机用“按住 ADJ./后拨轮 + 回放键开机”看到四段版本号。来源：[gr4-debug-mode-analysis.md](https://github.com/radium-wang/ricoh-gr4-firmware-analysis-and-feature-expansion/blob/main/docs/gr4-debug-mode-analysis.md)
- **GX9**：我们已经有服务菜单；**先把“已有但没显示”的项找出来/开放**，可能比插我们自己的行更快，也更原生。**【推断】** 服务菜单里的设置项往往和 664 B 块是同一套存储，仍然要走痛点 1 的提交护栏。

### 4.6 四条可执行建议

1. **先填 GX9 页 `0x15` 的现成空槽（8 B）**：本地 `menu-injection` 已给出 23 个空槽、行格式和 1 字节 `state` 实验；先只读比对，再填一个 `id=0,state=0` 的槽，验证相机自己画行/不重建。**这比“追加行/新建 tab”便宜得多，应该排第一。**
2. **再做菜单 census**：用现有 dump 找 ①文本 id 表 ②固定 stride 行记录 ③item table/child list ④计数与 row-state 数组 ⑤未使用 tab id/function id/enum 值。fenykl 的 `0x8F1` 和 `0x3BF` 说明“**复用已有但未用的 id**”比“新建 id”稳。
3. **只有空槽不够时，才上 EPM2Mod/fenykl 式表注入**：第一行只读、第二行写现有设置、第三行才接自己；原生 tab 按 fenykl 的“全量 stock 校验 → 指针先于计数 → 最后才加 tab id → 任一 word 变化就回滚”。
4. **同时评估“隐藏调试菜单”**：Pentax/Ricoh 证明厂商调试菜单可以不开刀就出现；GX9 的服务菜单如果已够用，不要为了“原生”而先做高风险的菜单表手术。

---

## 5. 补充线 A：LUT / 色彩引擎

### 5.1 fenykl 的 `FENYKL.LKS`：卡上 look 包 + 原生 Picture Mode 行

【事实】fenykl 的“Custom looks”是这次最完整的“卡上色彩包”样本：
- 卡根 `FENYKL.LKS` 文本文件，最多 10 个 look；每个 look 有 tone（blacks/shadows/midtones/highlights/whites/contrast）、colour（warmth/tint/saturation/6 轴 mix）、sharpness；
- 每个 look 变成 **原生 Picture Mode 列表**里的一行（值 `0x1C..0x25`，stock enum 之外），也在 SCP 的 Picture Mode 条里出现；
- 每个 look 的参数在选中时写入相机自己的处理表；切换/退出时**逐字节恢复原厂值**；
- 网页编辑器可导入 **`.cube` LUT / `.xmp` / `.costyle`**，拟合到 look 参数；
- 实机验证：菜单/SCP 行、选中后启动、每 look 子设置、静态照片/实时取景/视频的效果、逐字节恢复；
- 已知限制：大多数强度未标定；ISO LOW 时 tone 不生效；切 look 后实时取景可能保留上一 look 的 Cb/Cr/六轴/锐度/WB 微调，静态照片是对的；RAW 白平衡会带 look 的 warmth/tint。

来源：[sdk/docs/looks.md](https://github.com/atx/fenykl/blob/master/sdk/docs/looks.md)、[sdk/docs/pmode.md](https://github.com/atx/fenykl/blob/master/sdk/docs/pmode.md)。
**对我们的含义**：GX9 的 Photo Style 也是“每个 style 一组色彩表”。最可搬的不是“写 LUT 文件”，而是 **“卡上 look 包 + 原生 style 行 + 原厂表快照 + 逐字节恢复”** 这套生命周期。

### 5.2 Sony A7M3 的机内 3D LUT：格式与“写表 ≠ 生效”

【事实】A7M3 的机内 LUT：
- 三平面逻辑形状 **5×9×9 = 405 节点**，三分量在 `i, i+405, i+810`；
- 每节点小端 u32：`((c0&127)<<16)|((c1&127)<<8)|(c2&127)`；
- 两平面 9×9，第一分量置零，另两分量重复 5 次；
- 四个属性 `0x30004..0x30007`（每个属性 1280 B；前三张表各用前 1215 B，第四张 3 组 162 B）；
- 选择器 `group=(selector>>5)&3`、`number=selector&15`；静态拍摄按色彩空间选表 1/2，预览选表 0；
- **坑**：原厂刷新判断比较“选择字节 + 模式参数”，**不比较源表内容**；只改源表，打包输出仍是旧值。项目最后用“临时切换风格 + 300 ms 后恢复”的定时器强制刷新。

来源：[native-3dlut.md](https://github.com/robinshie/Sony_A7M3/blob/main/docs/native-3dlut.md)、[native-creative-look.md](https://github.com/robinshie/Sony_A7M3/blob/main/docs/native-creative-look.md)。
**对我们的含义**：如果 GX9 的 Photo Style 有“源表 + 打包表 + 选择字节 + 缓存”，只改源表很可能“读回对、画面不变”。验收必须在 **JPEG 像素**上做，不是读回表。

### 5.3 另外两个可对照的“官方色彩数据文件”

- **Canon Picture Style**：`.PF2` / `.PF3` 文件可从卡加载进相机，包含 tone curve + color matrix；官方 Picture Style Editor 生成。[Canon PSE](https://app.ssw.imaging-saas.canon/app/en/pse.html)
- **Nikon Custom Picture Control**：`.NP2/.NP3` 可从卡导入，官方/第三方可做“recipe”。这证明“色彩引擎 = 数据表 + 文件”在日系相机上是常态。[Nikon 说明](https://prod.dxp.nikoneurope.com/cs_CZ/learn-and-explore/magazine/tips-and-tricks/creating-your-own-presets-with-custom-picture-controls)
- **EPM2Mod**：卡上 `EPM2LOOK.BIN`，Loader 保留 stock bytes，按文件列出的 slot 写入，未列出的 slot 恢复 stock；一次 load 是“整个状态”。[stock-filters/design.md](https://github.com/cfu288/EPM2Mod/blob/main/experiments/2026-11-18-stock-filters/design.md)
- **CHDK DNG**：机内生成 DNG，带色彩矩阵；适合 RAW 工作流，不是“机内 look”。[CHDK DNG](https://chdk.fandom.com/wiki/DNG)

### 5.4 建议

1. **先做 Photo Style 表的只读 census**：每个 style 的表地址/长度/选择字节/是否有打包缓存；用“写入相同值”验证读回路径不改变任何东西。
2. **再做“单参数 no-op look”**：只改 tone curve 一个点，保持其余字节相同；拍 JPEG 对比；确认 ISP 真的用了新表。
3. **最后做卡上 look 包**：照 fenykl 的 `.LKS` 结构（文本、版本头、`end` 结束标记、最多 10 个、id 稳定），配一个原生 style 行；加载时保留原厂表快照，卸载时逐字节恢复。
4. **不要**先做 3D LUT 文件导入：GX9 没有 LUT UI，先证明“表能换 + 画面会变”，再谈格式。

---

## 6. 补充线 B：热键 / 选择性吞键

### 6.1 ML：返回 0=吞、1=放行；半按快门立即让路

【事实】`src/tweaks.c` 的 `handle_arrow_keys()`：
- 返回 `0` 表示消费，`1` 表示放行；
- 只有 `!gui_menu_shown()` 且 `liveview_display_idle()` 时才处理；
- **`BGMT_PRESS_HALFSHUTTER` 或 `BGMT_LV` 时：临时关闭自定义模式，`return 1` 放行**；
- 没有启用任何 shortcut 时直接 `return 1`；
- 只在 4:3 屏、非 zoom 模式下启用。

源码：[tweaks.c](https://hg.sr.ht/~ml/magic-lantern/raw/src/tweaks.c?rev=tip)。

### 6.2 CHDK：ALT 模式下，半按快门时抑制 ALT

【事实】CHDK 的 `kbd_set_alt_mode_key_mask()` 设置 ALT 键；平台 `kbd.c` 里有：
```c
if (!kbd_is_key_pressed(KEY_SHOOT_HALF))
    physw_status[alt_mode_key_reg] |= alt_mode_key_mask;
```
即**半按快门时不让 ALT 模式生效**，把按键让给相机。来源：[CHDK 论坛帖](https://chdk.setepontos.com/d/1545-option-to-use-another-button-to-toggle-between-chdk-and-camera-menu/29)、[CHDK wiki: Adding support](https://chdk.fandom.com/wiki/Adding_support_for_a_new_camera)。

### 6.3 fenykl：把功能做成“原生 Button Function 项”

【事实】fenykl 把 Screenshot 做成功能 ID `0x3BF`，插进相机自己的 Button Function 选择器（`MENU > Custom Menu B > Button Function > Fn1/Fn2/Fn3/REC/L-Fn`）：
- 相机每个模式规则里，凡是列 Preview 的地方都已经列了 `0x3BF`，所以 picker 在“会显示 Preview”的状态下自动提供它；
- 用户像选原厂功能一样选它；按下时回调插件；
- **固件也会收到这次按键**（不是吞掉），所以适合“加一个动作”，不适合“替换原厂动作”；
- 赋值是普通设置，拔电后仍在；没有插件时该按钮等于 Off。

来源：[sdk/docs/fnfunc.md](https://github.com/atx/fenykl/blob/master/sdk/docs/fnfunc.md)。
**对我们的含义**：如果 GX9 的 Button Function 表也有“已存在但无处理器”的功能 ID，插一个 “Nova Menu” 比 hook 全局按键更原生；但“吞键”仍要 ML/CHDK 的语义。

### 6.4 其他先例

- **FujiHack**：README 明确列 “button remapping”；说明按键映射是表驱动，可改。[FujiHack](https://github.com/fujihack/fujihack)
- **Yi Peng GH5S**：从实时取景 **Fn4** 打开自己的 Cinema Menu，证明 Lumix 上“Fn 键开自定义菜单”可行（但没说明如何与相机 UI 共存）。[repo](https://github.com/d3n3m4/yipeng-gh5s)
- **fenykl**：Screenshot 可绑 Fn1/Fn2/Fn3/REC/L-Fn；Fn3 实机验证，其他未跑。

### 6.5 建议设计

- **只在一个按键分发点拦截**；返回“已处理/未处理”，不要在每个 handler 里各自判断；
- **白名单吞键**：只吞 `Fn + 方向` 或长按组合；**快门半按/全按、电源、回放、MENU 永远放行**；
- **半按立即退出自定义模式**（ML 的 `temporarily disable` + CHDK 的 `!KEY_SHOOT_HALF` 双重保险）；
- 只在 live view idle 且菜单未打开时生效；进菜单/回放自动退出；
- 屏幕上给一个小指示（“N”图标），让用户知道当前在自定义模式，避免“按了没反应”；
- 超时自动退出（例如 5 s 无操作）。

---

## 7. 明确“不可搬”及原因

| 项目/技术 | 为什么不可搬 |
|---|---|
| **Sony PMCA app 安装** | GX9 没有 Android app 运行时/Application List；PMCA 的“原生菜单入口”不可用。 |
| **Sony updater 模式执行代码** | 依赖相机从二级分区启动自定义固件文件；CXD90045/57 之后签名不可用；GX9 的 UPD 也是签名验证。 |
| **Canon boot flag（`EOS_DEVELOP`/`BOOTDISK`）** | 写 FAT 引导扇区、由 Canon bootloader 读；Lumix 引导链不同；而且我们已经有 flash 钩子，回不到零持久。 |
| **ML 的 fail-stop 启动** | “有 boot flag 无 autoexec 就挂起”对我们是灾难；必须 fail-open。 |
| **Luminol 的 1,160 B Stage-1 / 按键触发 / 版本压低** | 同品牌但机型/地址不同；本地 `lumix-s5-arch` 评估改动面大、会动已验证的菜单路径。只搬 BootGuard 语义（RAM 计数 + safe_mode），不搬引导。 |
| **FujiHack / NikonHacker / EPM2Mod / A7M3 的固件补丁** | 都是持久刷机；CPU/RTOS/菜单引擎不同（MN103 vs ARM vs 我们的 SoC）。代码可读，不能直接跑。 |
| **PK-Tether 的 Debug Mode** | 只对 Pentax 旧机型（K-7/K-5/K-5 II/K-50 等）验证；Lumix 没有同一套 USB 命令。 |
| **`DEVELOP.MOD` + `[OPEN_DEBUG_MENU]`** | Pentax 服务固件的卡标记；不是通用机制。 |
| **Ricoh `startup.ttl` / factory script** | Ricoh 自己的工厂脚本接口；GX9 没有。 |
| **Sigma fpSup `AutoRun.txt`** | Sigma 固件自带 shell 的入口；GX9 没有同名入口，且只支持 fp 5.02。 |
| **Sony 3D LUT 文件导入** | GX9 没有 LUT UI/管线；可以借“表 + 选择字节 + 缓存”的模型，不能借 `.cube` 导入。 |
| **Nikon `NCSET` / Panasonic S1 `Save/Restore`** | 机型/固件功能门控；GX9 说明书里没有。 |
| **`alphahax`** | 见 §8：没有找到相机项目。 |

**许可注意**：fenykl、EPM2Mod、Sony_A7M3 都是 **MIT**，代码结构可以直接借鉴/改写（保留版权声明）；FX30 是 **CC BY-NC-SA 4.0**（非商业、相同方式共享），只能借思路，不要拷代码；CHDK/ML/FujiHack 是 **GPL**，粘代码会传染；Ricoh GR IV 是**非商业自定义许可**。我们如果只是“读思路、自己实现”，不受这些限制；一旦要复制代码，先看许可证。

---

## 8. 未找到 / 不确定（不编）

1. **【未找到】`alphahax`**：搜到的只有同名 JS 字母库和 Wii U 的 AlphaHax 主题，没有 Sony 相机项目。若 lead 指的是某个具体仓库，请给 URL，我再核。
2. **【未找到】Olympus “hardhack”**：没有叫这个名字的公开项目；同生态里真实存在的是 EPM2Mod、fenykl、oly_fw_analysis、om-c-firmware。
3. **【对照】“卡上标记 + 下次启动读它再跳过”**：我们自己的 `.TRY/.DON` 就是这个模式（[hole-dump.md](hole-dump.md)）；如果三版都走卡上标记，都会受 FAT 可靠性影响；**没有找到“保留 FAT 标记、下次读跳过”的成功相机项目**。别人用两种绕开方式：Luminol 把计数放 RAM（热重启保留、拔电清零，≥2 次进 safe_mode）；fenykl 把标记先删再跑（删不掉不跑）。结论：**主熔断用 RAM 计数，一次性测试用 TST**；不要再把“保留 FAT 标记”当主熔断。
4. **【未找到】跨品牌的“事务化设置”框架/论文**：每个项目都在自己手搓；FX30 的 `fx30_burst.py` 是目前最完整的一份“事务护栏”代码。
5. **【未找到】Lumix 原生菜单注入的公开先例**：Yi Peng 只到“Fn4 开自己的菜单”，没说如何进厂商菜单表；Lumix 侧仍是空白。
6. **【未找到】Nikon 运行时属性 get/set**：只有离线 Exif 位域表 + 固件补丁。
7. **【未验证】GX9 是否暴露 Panasonic PTP vendor 属性**：这是最便宜的一步，必须插 USB 跑 `gphoto2` 才知道；不要拿 libgphoto2 支持松下就推断 GX9 一定行。
8. **【未验证】GX9 是否有隐藏的“整机设置序列化”例程**：S1/S5 有 `Save/Restore`，GX9 说明书没有；可能在固件里但没 UI，需要字符串/交叉引用确认。
9. **【未验证】fenykl 的“看门狗复位不跑 payload”**：作者自己标“expected, not measured”；我们照抄时必须实测。
10. **【未验证】A7M3 的 3D LUT 写表是否真的被 ISP 采用**：项目自己说“写到备份内存 ≠ 拍摄时 ISP 选择/重载”；我们的验收必须看 JPEG 像素。

---

## 9. 来源可信度

- **A 级（源码/官方手册/仓库文档）**：fenykl 的 README/sdk docs/loader.S；FX30 的 `fx30_burst.py`/RECOVERY/pixel_shift README；EPM2Mod 的 NOTES/camera-scripts/design；A7M3 的 native-creative-look/native-3dlut；libgphoto2 的 `ptp.h`/`ptp.c`/`config.c`；Luminol 的 loader/abi 文档；Nikon/Panasonic/Canon/OM 官方手册；GX9 官方手册。
- **B 级（ML/CHDK 源码/论坛存档）**：ML `tweaks.c`、ML 论坛 Wayback、CHDK 论坛帖、CHDK wiki。
- **C 级（单一作者/论坛）**：PK-Tether 步骤、Ricoh GR IV 调试菜单、Sony PMCA README 自述。
- **限制**：①本文是文献/源码调研，没有运行任何被调研项目的代码，也没有在 GX9 上验证任何假设；②Cloudflare 导致 ML/CHDK 部分页面只能读 Wayback/搜索摘要；③fenykl/A7M3 的部分结论是作者自述，我未独立复算；④所有“建议”都标了【推断】，落地前要按 §2.3 的护栏先做 dry-run。

---

## 10. 一句话给 lead

**先抄 fenykl 的运行期技术 + Luminol 的熔断语义，不是先抄 ML/CHDK**：fenykl 用“一次性持久改动 + 卡上二阶段 + 插件”这套和我们同构的运行期架构（它是整份改过的固件，我们只需 189 B 钩子；安装方式不搬，只搬刷完后的技术），已经把**原生菜单 tab、原生按键功能项、原生 Picture Mode 行、卡上 look 包、双槽配置、一次性测试载荷**全部做出来并实机验证（MIT）。三条可以本周落地：① **Luminol 式 RAM 失败计数 + safe_mode**（零刷机，用 `loader_status.user[0]`，不碰 FAT）② **`GX9LDR.TST` 删了才跑**（一次性测试载荷）③ **`0x04270042` 外面的提交护栏**。前两条解决崩溃恢复，第三条把“6/32 行敢写”变成可逐行测量、可回滚的实验。菜单这条线，先填 GX9 页 `0x15` 的 23 个现成空槽（8 B/行），再谈 EPM2Mod/fenykl 式表注入。

---

## 附：本文引用的关键 URL

- fenykl：<https://github.com/atx/fenykl> · [UI](https://github.com/atx/fenykl/blob/master/sdk/docs/ui.md) · [config](https://github.com/atx/fenykl/blob/master/sdk/docs/config.md) · [looks](https://github.com/atx/fenykl/blob/master/sdk/docs/looks.md) · [fnfunc](https://github.com/atx/fenykl/blob/master/sdk/docs/fnfunc.md) · [pmode](https://github.com/atx/fenykl/blob/master/sdk/docs/pmode.md) · [loader.S](https://github.com/atx/fenykl/blob/master/sdk/arch/em10ii/loader/loader.S)
- Luminol：<https://github.com/LumiMod/Luminol> · [loader](https://github.com/LumiMod/Luminol/blob/main/loader/s5_devkit_loader.c) · [install/rescue](https://github.com/LumiMod/Luminol/blob/main/docs/user/install-and-rescue.md) · [abi-v3](https://github.com/LumiMod/Luminol/blob/main/docs/reference/abi-v3.md)
- FX30：<https://github.com/OlliV/fx30_fw> · [burst tool](https://github.com/OlliV/fx30_fw/blob/main/tools/fx30_burst.py) · [RECOVERY](https://github.com/OlliV/fx30_fw/blob/main/updates/pixel_shift_nonpersistent/RECOVERY.md) · [pixel_shift](https://github.com/OlliV/fx30_fw/blob/main/updates/pixel_shift_nonpersistent/README.md)
- EPM2Mod：<https://github.com/cfu288/EPM2Mod> · [NOTES](https://github.com/cfu288/EPM2Mod/blob/main/experiments/2026-11-17-auto-iso-min-shutter/NOTES.md) · [camera-scripts](https://github.com/cfu288/EPM2Mod/blob/main/docs/dev/camera-scripts.md) · [looks design](https://github.com/cfu288/EPM2Mod/blob/main/experiments/2026-11-18-stock-filters/design.md)
- Sony A7M3：<https://github.com/robinshie/Sony_A7M3> · [native look](https://github.com/robinshie/Sony_A7M3/blob/main/docs/native-creative-look.md) · [3D LUT](https://github.com/robinshie/Sony_A7M3/blob/main/docs/native-3dlut.md)
- Sony PMCA：<https://github.com/ma1co/Sony-PMCA-RE> · <https://github.com/ma1co/OpenMemories-Tweak>
- libgphoto2：<https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/ptp.h> · [ptp.c](https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/ptp.c) · [config.c](https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/config.c)
- ML：<https://web.archive.org/web/20250903154353/https://www.magiclantern.fm/forum/index.php?topic=2932.0> · <https://hg.sr.ht/~ml/magic-lantern/raw/src/tweaks.c?rev=tip>
- CHDK：[PropertyCase](https://chdk.fandom.com/wiki/PropertyCase) · [ALT 键](https://chdk.setepontos.com/d/1545-option-to-use-another-button-to-toggle-between-chdk-and-camera-menu/29) · [A810 崩溃](https://chdk.setepontos.com/d/11551-canon-a810-crash-when-shoot_half-after-set_prop81-/7) · [DNG](https://chdk.fandom.com/wiki/DNG)
- Nikon：[NCSET 手册](https://chsv-origin-onlinemanual.nikonimglib.com/z50II/zh-cn-prc/09-06-33.html) · [NikonCustom](https://exiftool.org/TagNames/NikonCustom.html)
- Panasonic：[S1 Save/Restore](https://eww.pavc.panasonic.co.jp/dscoi/DC-S1/GT_GD/DC-S1_DVQP1889ZG_full_tch.pdf) · [GX9 手册](https://eww.pavc.panasonic.co.jp/dscoi/DC-GX9/GC_GH_GN/DC-GX9_DVQP1479ZA_tch.pdf)
- Olympus/OM：[OM Workspace 设置](https://explore.omsystem.com/us/en/how-to-download-settings-in-your-camera) · [fenykl](https://github.com/atx/fenykl)
- Canon：[EOS Utility 设置文件](https://cam.start.canon/zh/S003/manual/html/UG-04_Other_0060.html) · [Picture Style Editor](https://app.ssw.imaging-saas.canon/app/en/pse.html)
- Pentax：[DPReview 步骤](https://www.dpreview.com/forums/thread/4010017/) · [法文论坛](https://www.chassimages.com/forum/index.php/topic,327049.msg8348026.html)
- Ricoh：[GR IV 调试菜单](https://github.com/radium-wang/ricoh-gr4-firmware-analysis-and-feature-expansion/blob/main/docs/gr4-debug-mode-analysis.md) · [GRKit/索引](https://mirrorlessworld.com/hacks.php)
- Fuji：[FujiHack](https://github.com/fujihack/fujihack) · [NOTES](https://github.com/fujihack/fujihack/blob/master/etc/NOTES.md)
- Sigma：[fpSup](https://github.com/wjhrdy/fpSup) · [shell](https://github.com/wjhrdy/fpSup/blob/master/docs/SHELL_CAPABILITIES.md) · [menu](https://github.com/wjhrdy/fpSup/blob/master/docs/MENU_MODIFICATION.md)
