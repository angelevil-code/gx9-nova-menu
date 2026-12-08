# 外部技术调研：Lumix 固件改造、帧所有权与「谁在写我的缓冲区」

> 项目：NOVA-GX9（Panasonic DC-GX9，官方 1.5 + 自建 1.51–1.54）
> 日期：2026-12-07 · 角色：`web-survey`（只做外部调研；不改代码、不改机制、不动工作区其它文件）
> 只读参考：`CURRENT.md` 顶部横幅、`reports/hw-flight-2026-12-06.md`、`reports/t147-visibility-applier.md`、`repo/`（NOVA GX80 上游 v1.0.0）
> 标注约定：**【事实】** = 外部资料/源码里能指到行；**【推断】** = 我把它映射到 GX9 的判断，**未上机**。
> 可信度：**A** = 官方规范/内核文档/可复现源码；**B** = 项目作者文档/可读代码/社区技术wiki；**C** = 论坛帖/二手转述/未独立验证。

---

## 0. 一页纸

1. **我们不是孤例，而且我们的上游就在 `repo/` 里**：NOVA（GX80/GX85/GX7 II）已经把「SD 卡载荷 + RAM-only + 自绘菜单画进 OSD buffer + 冻结交换漏斗 + 强制可见性 applier + 钉住平面源 + present 门控」做成了源码级实现。它当前那版 display-ownership 只在 Unicorn 里验过（0/1000 违规），**但它的 build 1 在真机跑过菜单**。**【事实】**
2. **同代 Venus 还有一份「RAM-only + 自绘菜单」的产品**：`anthtogs/lumix-g9-ram-unlocker`（DC-G9 v2.7，Magic Menu、USB 注入、拔电恢复）。它证明这条路线在 2017 代 Venus 上可行；它还踩过两个我们迟早要踩的坑（RAM 写完要 flush D-cache + invalidate I-cache；吞键要清 busy latch）。**【事实，作者自述 + 本工作区 info-scout 摘录】**
3. **「固件会盖掉你的 UI」是所有相机 mod 的通病，不是 GX9 特有**：CHDK 的公开结论是「overlay 是双缓冲的，固件会翻 buffer，我们刷错了那个」；它的 workaround 是**两个 buffer 都刷**。Magic Lantern 的解法更直接：**Kill Canon GUI**，把固件 GUI 关掉再画。**【事实】**
4. **「谁在写我的帧」在无调试器的 ARMv7 上，最精确的可移植手法是 MMU 只读页 + Data Abort 记录 FAR/PC**；硬件 watchpoint 次之（只对 CPU 核有效，抓不到 GPU/DMA，量产机还可能被 OS Lock/熔断挡住）。两者都属于「自己当调试器」，有 reset 风险，应该放在最后。**【事实（机制）/ 推断（风险排序）】**
5. **最便宜、最可能直接解释 `intact=28/29` 的两件事**：① 给采样点加「坏帧号 + 坏 band/偏移 + vis/src/shadow 计数」；② 审计 F 的缓存属性与别名（同物理地址两套映射属性不同 → ARM 明说 UNPREDICTABLE）。这两件都不改机制，先做。**【推断，依据见 §2、§5】**

---

## 1. 同类项目：谁真的改过相机固件 / 装过自定义 UI

### 1.1 总表（按与我们的相似度排）

| 项目 | 机型 / 平台 | 做法（外部资料里的事实） | 与我们的关系 | 可信度 |
|---|---|---|---|---|
| **NOVA**（[frxncyyy/nova](https://github.com/frxncyyy/nova)） | DMC-GX80 / GX85 / GX7 II，fw 1.2/1.3，ARMv7 | SD 卡载荷，RAM-only；自绘菜单**按 band 画进相机 OSD buffer**；菜单打开时冻结固件交换漏斗、强制可见性 applier、钉住平面源；关闭时交还一帧完整固件帧 | **我们的直接上游**（`repo/` 即 v1.0.0，MIT + Commons Clause）；同代 Venus（推断同族），设计可直接对照 | **A/B**（源码 + 作者文档） |
| [lumix-g9-ram-unlocker](https://github.com/anthtogs/lumix-g9-ram-unlocker) | DC-G9 v2.7 | 「100% temporary RAM-only」USB 注入；V-Log L、去录制时长、ALL-Intra 10-bit 422、自定义 3D LUT、**Magic Menu**；拔电恢复原厂 | 同代 Venus 的「RAM-only + 自绘菜单」产品；方法学（cave、回读校验、cache flush、busy latch）可抄 | **B**（作者自述 + 可读代码） |
| **Magic Lumix**（[EOSHD 帖](https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/)） | S9（Arm64）、GX80；GX9 支持为**论坛传闻**（to-do） | 声称用 **service menu 把固件临时放进 RAM**（不碰 boot ROM），开机从卡自动执行；自带 Magic Lumix 菜单；拔电池恢复；ESP32 可做持久化 | 同路线、更「产品化」的声称；**无源码、无第三方复现**，不可作为依据 | **C**（论坛） |
| [flickering-star/lumix-firmware-research](https://github.com/flickering-star/lumix-firmware-research)（lfr） | GM1/GM5/GX9 service | service USB 协议、更新验签、native emulation、GM5 语言解锁；据本工作区 `info-scout`，其研究目录还有 13 篇 GX9 实测文档 | GX9 service 协议的公开第二实现；GX9 无 mod | **B** |
| [gavenomix/lumix-gx8-emulator](https://github.com/gavenomix/lumix-gx8-emulator) | DMC-GX8 | PC 上跑**真固件**的模拟器 | 「无调试器」时的离线验证台 | **B** |
| [qh7574/s1-emulator](https://github.com/qh7574/s1-emulator) | LUMIX S1 | 基于 QEMU 的 S1 模拟器（S1 RTOS + Linux 研究机），WIP | 说明 S1 也有人逆向；不涉及 UI 覆盖 | **B** |
| [LumiMod/Lumix_Tool](https://github.com/LumiMod/Lumix_Tool) | LUMIX 系列（S5 系为主） | 三方离线工具箱：**SD 卡插件挂载**、6K 片门全开、不限时录制、JPEG 直出 LUT、自定义提示音、安全模式 | 证明「SD 卡插件」是 Lumix 上的既有生态；不涉及帧缓冲覆盖 | **B** |
| **PTool**（[GH1 维基](https://en.wikipedia.org/wiki/Panasonic_Lumix_DMC-GH1)、[GH2 帖](http://dev.dvinfo.net/forum/index.php?threads/gh2-finally-hacked.498122/)） | GH1/GH2（2009–2011） | Vitaliy Kiselev 的 PTool 改**官方固件包**再刷：去 30 分钟限制、加语言、PAL/NTSC、改码率 | 松下最早的大规模固件 patch；证明「松下固件可改」的历史 | **B/C** |
| **CHDK**（[Frame buffers](https://chdk.fandom.com/wiki/Frame_buffers)、[bitmap overlay 帖](https://chdk.setepontos.com/d/12788-display-bitmap-overlay/96)） | Canon PowerShot | 固件补丁 + 自绘 overlay；**overlay 本身是双缓冲的**，Digic 6 是 YUV+独立 alpha；CHDK 曾「刷错 buffer」，workaround 是**两个都刷** | 「固件会翻 buffer、会盖你的 UI」的最早公开教材 | **B** |
| **Magic Lantern**（[camera_help](https://wiki.magiclantern.fm/camera_help)） | Canon EOS | GPL 固件 addon；overlay；**Kill Canon GUI**（50D）关掉 Canon 图形以免和 ML 图形打架；Clear Overlays | 「抑制固件 GUI」而不是「防守像素」的先例 | **B** |
| [avm/nikon-firmware-tools](https://github.com/avm/nikon-firmware-tools)（NikonHacker 社区） | Nikon D5100/D7000 | 反汇编 + 在线 patch 工具改固件 | 另一家的「改固件」路径 | **B** |
| [OpenMemories](https://github.com/ma1co/OpenMemories-Framework) | Sony（Android 机型） | 给相机写 Android app | 有 OS 的机型的「自定义 UI」路线；GX9 无此层 | **B** |
| [fpSup](https://github.com/wjhrdy/fpSup) | Sigma fp | SD 卡 `AutoRun.txt` 跑 RAM patch；**固定地址、只支持 5.02**；拔电恢复 | 「RAM-only、可逆、版本绑定」的又一例 | **B** |

### 1.2 三个最值得读的（按相似度）

#### 1.2.1 NOVA：我们的直接上游，且它已经把「display ownership」写成模块

**【事实】** 上游 `developer/src/disp.c` 的机制（GX80 fw1.2 地址，**不是 GX9 地址**）：

- 冻结**交换漏斗**（pb1 `0x964408`）：钩子被调用时不再交换，而是把当前索引写回 `*idxp`、调 `eglWaitClient`（`0x98b31f`）排空 GPU 队列、**返回 1 假装成功**。
- 强制**可见性 applier**（`0x2b583c`）：把 `v[4]/v[5]/v[6]` 三个叠加层模式清零，必要时把 `v[7]` 的 UI 平面模式强制为非 0，保证「只有 UI 平面 + 画面」。
- **钉住平面源**：在 `0x970f78` / `0x97249c` 两个 `bl` 点替换 `AVIO_PLANE_SetGfxDisplaySource`，当 `sel==6` 且地址是 OSD0/OSD1 时，把描述符里的地址改成自己的 F。
- **每帧读回寄存器影子** `0x1d93640`（LCD 块 +0x120，UI 平面源地址），不等于 F 就记一次 `v_shadow` 违规。
- **释放协议**：交还时等 `34 ms`（约 2 个刷新，等新地址在 vsync latch）再把固件的新帧拷进 F；拷贝时先 `clean+invalidate` 源（GPU 写过），写完再 `clean` 目的。
- **补丁卫生**：所有代码补丁**只占一个 cache line**、先校验原字节、失败就拒绝；装完**invalidate 四个核的 I-cache**；任何一个钩子里出 fault，loader3 会 reset 相机。

**【事实】** 它的 `ENGINEERING-NOTES.md` 还记了三个很值钱的坑：

1. 旧的 present 钩子挂 `0x966d08`，但固件在**帧开始**还有一条 `0x973d88 -> 0x966cf0 -> 0x9720e4` 的第二次交换，**绕过了旧钩子** → 菜单偶尔闪一下固件画面。
2. 平面 A（实时直方图、水平仪）是**独立硬件层，叠在 UI 平面之上**；不是写进 UI 帧的像素。
3. 竞态修复：每次 present 用 `hud_enter()/hud_leave()` 夹住（`hud_inflight`），要 hold 或 render gate 时先置位、再用 **DMB 的 Dekker 顺序**等「没有 present 在跑」；对抗测试旧代码 **997/1000 失败**、新代码 **0/1000**；去掉 gate 的负控是 **375/1618 个 band 写到了不在屏上的 buffer**。

**【事实】** 但要注意版本：当前 `disp.c` 这套是 build 4 的设计，作者明说「emulation and PC simulator only; nothing here has run on the camera yet」。**真机跑过的是 build 1 的旧菜单**（菜单、胶片、HUD）。所以：**设计可信，硬件验证要打折**。

**【推断】** GX9 的站点地址与 GX80 不同，不能照抄；但「冻结 + 强制 applier + 钉源 + 影子读回 + present 门控 + 释放等 2 个刷新」这套**结构**是同一类 SoC 上已经被推演到源码级的解，正是 T147 的方向。

#### 1.2.2 G9 RAM unlocker：同代 Venus 的「RAM-only + 自绘菜单」产品

**【事实】** 仓库标题与自述：DC-G9 v2.7 的「100% temporary RAM-only」解锁器，WebUSB/macOS/Windows 前端，功能含 V-Log L、无限录制、ALL-Intra 10-bit 4:2:2、自定义 3D LUT 和 **Magic Menu**；拔电即恢复。

**【事实，本工作区 `info-scout` 对其 `ARCHITECTURE.md` 的摘录】** 它给了三个可直接迁移的工程点：

- RAM 写完必须 **flush D-cache + invalidate I-cache** 才能执行（它自己定位到了两个函数地址）；
- 吞按键后必须调用原生 `clear_key_and_touch_busy_latch`，否则 Playback/触摸冻结；
- 它用「期望值护栏 + 限域 + 回读校验 + 离线 Unicorn 验证」约束写入。

**【推断】** 这证明「同代 Venus 上跑自绘菜单」不是我们独有的险路；同时提醒我们：**菜单能显示 ≠ 输入/回放不会卡死**，busy latch 这类副作用要在 GX9 上单独查。

#### 1.2.3 CHDK：把「固件翻 buffer」这件事说透了

**【事实】** CHDK wiki 的 Frame buffers 页：overlay 是**双缓冲**的，第二个 buffer 紧跟在第一个后面；Digic 6 上是 YUV buffer + 独立的 8-bit opacity/alpha buffer。

**【事实】** CHDK 论坛的 bitmap overlay 帖里，作者对「画面鬼影/菜单残影」的诊断是：

> "What's likely happening (IMHO) is that we are refreshing the wrong buffer (because the firmware happens to flip them while we're trying)."

给的 workaround 是：换一个 `active_bitmap_buffer` 变量，或者**两个 buffer 都刷新**。还记录了「退出 Canon 菜单后，CHDK 菜单出现在 Canon 菜单的余影上」。

**【推断】** 这和我们的 `intact=28/29` 是同一类问题：**谁拥有当前扫描 buffer**。我们只冻结了交换、只守着一个 F；如果固件在某个事件里把前台切到另一个 buffer（或往另一个 buffer 画），我们的采样就可能读到「不是我们以为的那块」。CHDK 的「两个都刷」是最便宜的保险。

### 1.3 其它可借鉴的点（简）

- **Magic Lantern — Kill Canon GUI**：50D 上的选项，直译是「关掉 Canon 图形元素，避免和 ML 的 LiveView 图形冲突」；后来的帖子也说打开后「preview 完全干净」。**【事实】** 这说明「与其防写，不如让固件别画」在相机上是可行思路；但 GX9 的 UI 任务同时管对焦框/水平仪/直方图，全关会丢功能，只能「关我们盖住的那部分」。**【推断】**
- **PTool（GH1/GH2）**：改官方固件包再刷，不是运行时载荷。它证明松下的签名/校验在历史上被绕过，但和我们的 RAM 载荷不是同一层。**【事实】**
- **Sigma fpSup**：SD 卡 `AutoRun.txt` 驱动 RAM patch（CineD 报道它通过固件自带的 shell 执行），固定地址，只支持 5.02；删文件 + 拔电回原厂。**「版本绑定 + 固定地址」是这类项目的共同代价**。**【事实】**
- **Sony OpenMemories**：只对跑 Android 的老机型成立；GX80 是 RTOS（NOVA 文档里出现 µITRON 的池管理），GX9 同代推断同类，没有 Android 这一层。**【事实/推断】**
- **lfr 与 GX8 模拟器**：一个提供 GX9 service 协议的第二实现，一个提供「PC 上跑真固件」的离线台。它们不解决写者问题，但能降低「上机一次试错」的成本。**【事实】**

### 1.4 阴性结论（这次检索没找到的）

- **没有公开的 GX9 专用固件 mod / 自定义 UI 项目**：NOVA 的支持列表只有 GX80/GX85/GX7 II；Magic Lumix 把 GX9 列在 to-do（论坛传闻，2026-12 未见发布）；lfr 只做 service/验签，不做 UI。本工作区 `info-scout` 的 40 个最近 `lumix` 仓库扫描也得出同一结论。**【事实（检索阴性）】** 注意：阴性结论只能说明「本次没找到」，不能证明「不存在」。
- **没有公开项目专门做「劫持 eglSwapBuffers 但不真交换」**：公开的 eglSwapBuffers 钩子基本都是「画一点东西/截一帧，然后照常转发」。真正把「不交换 + 返回成功」做成机制的是 NOVA 的交换漏斗抑制（源码级），以及我们自己的 GX9 载荷。**【事实 + 推断】**
- **没有找到任何公开资料解释 GX9 上「固件 UI 任务写我们帧」的写者身份**。这正是本报告 §2 要补的方法论。

---

## 2. 「谁在写我的缓冲区」：手法与可移植性

### 2.0 先把「写」分成五类（否则会抓错人）

| 假设 | 现象 | 怎么区分 | 外部依据 |
|---|---|---|---|
| **H1 CPU 任务写像素** | F 的字节变了，扫描源仍是 F | MMU 只读页 / watchpoint / 坏点指纹 | §2.1、§2.2 |
| **H2 GPU/DMA 写像素** | F 的字节变了，CPU 侧没抓到 | watchpoint 抓不到；换 uncached 映射或比对 GPU 目标 | §2.1、§2.6 |
| **H3 扫描源被改走** | 屏上内容变了，但 F 的字节没变（或变的不是 F） | 读回平面源记录/寄存器影子 | §2.5 |
| **H4 上层 plane 叠加** | 屏上有 OSD，但 F 的字节没变 | 掩掉 A/B/C 层后消失 | §2.5、§3.4 |
| **H5 缓存/别名假象** | 采样读到的和内存不一致；REPAIR 后「恢复」 | clean/inv 顺序、两套映射属性 | §2.6、§5 |

**【推断】** 我们现在的 `intact=28/29` 只证明了「F 的某个 band 的 8×64 B 采样与合成结果不同」，**没有**证明是 H1。T147 §5 已经诚实地列出「是不是 GPU/plane/缓存假象」都未证实；这份报告的价值是把「怎么证实」补齐。

### 2.1 硬件 watchpoint（DBGWVR/DBGWCR）

**解决什么**：在不改程序的前提下，抓住「CPU 核写某个地址/范围」的那条指令，并拿到 PC。

**具体做法**：ARMv7-A 的调试架构给每个 watchpoint 一对寄存器 `DBGWVRn`（值）和 `DBGWCRn`（控制：使能、load/store 选择、字节选择 BAS、地址掩码 MASK、物理地址比较 PAC）。配好之后开 debug 异常；命中时异常入口读 PC/任务号，记下来，关掉 watchpoint，继续跑。

**能不能用**：**理论可以，工程上排最后**。原因：

- **只对 PE（处理器核）发出的访问有效**。GPU、显示 DMA、其他总线主控的写不会经过这个比较器 → **H2 抓不到**。
- Cortex-A7 这一档通常是 **6 个 breakpoint + 4 个 watchpoint**（具体以 SoC TRM 为准）；数量有限，一次只能盯很窄的范围（每个 watchpoint 最多 8 字节的字节掩码，或用 MASK 盯一个 2 的幂对齐区间）。
- 量产机常见 **OS Lock / 调试熔断 / secure 世界限制**；CP14 调试寄存器不一定让我们碰。
- 「无调试器」意味着**我们自己要当调试器**：装 debug 异常入口、保存现场、保证命中后能恢复。GX9 的 loader3 在 abort 时会 reset 相机（NOVA 文档明说「a fault inside any hook restarts the camera」），所以 handler 必须极简、可重入、不能死循环。

**需要什么条件**：确认 CP14 可写、调试异常没被锁；先在一个**可丢弃的 band** 上试；只开一个 watchpoint；命中后立刻关；准备「reset 也不影响相机」的流程。

**来源 / 可信度**：[ARM ARM DBGWCR/DBGWVR](https://support.arm.com/documentation/ddi0406/c/Debug-Architecture/The-Debug-Registers/Register-descriptions--in-register-order/DBGWCR--Watchpoint-Control-Registers)（A）；[Cortex-A7 6/4 的社区引用](https://reverseengineering.stackexchange.com/questions/30498/gdb-hardware-watchpoint-error-on-android)（B）；[TI E2E：用硬件 watchpoint 抓写、不改程序、能看到 offending instruction](https://e2e.ti.com/support/microcontrollers/arm-based-microcontrollers-group/arm-based-microcontrollers/f/arm-based-microcontrollers-forum/640732/rtos-tm4c1294ncpdt-how-to-use-mpu-to-debug-memory-issue/2363884)（B，厂商论坛）。

### 2.2 MMU 只读页 + Data Abort 记录（最精确的 CPU 写者定位）

**解决什么**：把「F 的某一页」在页表里改成只读，任何 CPU 写都会触发 **Data Abort**；在 handler 里读 `DFSR`（原因）和 `FAR`（出错地址），再从 `LR_abt` 反推**出错指令的地址**，就点名了写者。

**具体做法**：

1. 找到 F 的页表项（4 KB 小页或 1 MB 段，取决于固件怎么映射），把 `AP` 位改成「只读/privileged RO」；改完做 TLB 维护 + `DSB`/`ISB`。
2. 装一个最小 Data Abort handler：记录 `DFSR`、`FAR`、`LR_abt`、当前任务/时间；如果是我们预期的地址，就把 PTE 恢复、清掉 fault、返回继续执行；否则走原 handler（或安全复位）。
3. **分 band 轮转**：一次只保护一个 band，避免 1.6 MB 全只读导致 fault 风暴。
4. **把我们自己的写路径挪走**：compose/repair 先写影子 buffer，再在「窗口关闭」时 memcpy 进 F；否则会抓到我们自己。

**能不能用**：**能，但属于「抓捕飞行」，不是常态机制**。它只对 **CPU 写**有效（H2 无效）；需要接管 abort 向量；一次配置错误就可能 reset；但如果成功，它给的是**唯一的、可复现的 (PC, FAR, task) 证据**，比任何统计都硬。

**需要什么条件**：F 的页表项位置（可从固件页表或我们自己的映射找）；一个不会和固件 abort handler 打架的入口；restore 路径；最好先在 Unicorn 里跑通 handler 再上机。

**来源 / 可信度**：[ARM ARM Data Abort（FAR/DFSR，LR 由出错指令决定）](https://support.arm.com/documentation/ddi0406/c/System-Level-Architecture/The-System-Level-Programmers--Model/Exception-descriptions/Data-Abort-exception)（A）；**注意**：ARM/Thumb 状态下 `LR_abt` 的偏移不同（ARM 通常是「指令地址 + 8」，Thumb 要按状态核对），不要照抄一个常数。**【推断/需实测】**

### 2.3 MPU 区域保护 / A 系列的 AP 位

**解决什么**：区域级的「不许写」，比逐地址 watchpoint 粗，但覆盖面大。

**具体做法**：Cortex-M 用 MPU 配 region（RO/no-access），触发 MemManage fault；Cortex-A（GX9 这一类）**没有 MPU**，等价物就是 MMU 的 `AP` 位。学术上有人把 debug 设施（DebugMonitor + `FUNCTION=0x0111` 的 read/write 触发）当「轻量内存访问监控」用，思路和 MPU 一样。

**能不能用**：**对 GX9 来说，MPU 这条路不存在，直接用 §2.2 的 MMU AP**。TI 的论坛回答也提醒：能用 watchpoint 抓写、看 offending instruction，就不一定要改程序。

**需要什么条件**：同 §2.2；另外注意 A 系列的 domain/AP 语义和 TLB 维护。

**来源 / 可信度**：[TI E2E MPU 调试帖](https://e2e.ti.com/support/microcontrollers/arm-based-microcontrollers-group/arm-based-microcontrollers/f/arm-based-microcontrollers-forum/640732/rtos-tm4c1294ncpdt-how-to-use-mpu-to-debug-memory-issue/2363884)（B）；[IEEE：用调试设施做内存访问违规监控](https://ieeexplore.ieee.org/ielx8/6287639/10820123/11297978.pdf)（B，同行评议但平台是无人机 MCU）。

### 2.4 Dirty tracking（知道「哪块被改」，不一定要知道「谁」）

**解决什么**：用最小代价发现「哪块变了」，把 REPAIR 从「整帧重画」变成「只修脏带」。

**具体做法**：

- **影子副本 + 分带校验**：我们现在的 `intact` 就是它的雏形（每 8 帧采 8×64 B，10 秒共 29 个采样点）。把它扩成「整 band 轮转校验」，只比对变化带。
- **OS 里的成熟实现**：Linux fbdev 的 deferred I/O 把 framebuffer 的脏页挂到 pageref 上、周期性 writeback；DRM 的 plane 有 `prop_fb_damage_clips`（damaged regions）。这些不是裸机代码，但「脏矩形 + 只提交变化」的模型可以直接搬。

**能不能用**：**能，低风险**；但它是「补救的加强版」，不是「防」。如果要「防」，必须和 §2.5/§2.2 组合。

**需要什么条件**：采样预算（band 数 × 每带字节数）；正确的 `clean_inv`；band 边界与 stride 对齐。

**来源 / 可信度**：[Linux fbdev deferred-I/O 脏页跟踪 commit](https://android.googlesource.com/kernel/common/+/186b89659c4c67cccead52961eab0ca3b23951dc)（A）；[DRM KMS damage clips](https://docs.kernel.org/gpu/drm-kms.html)（A）。

### 2.5 扫描源与所有权状态（区分「像素被写」和「源被改走」）

**解决什么**：如果屏上花了、但 F 的字节没变，问题在扫描源或上层 plane；这时抓 CPU 写者是白费劲。

**具体做法**：

- 读回**平面源记录**：T147 已经给出 GX9 的链路——setter `0x0405F850` 把描述符复制到 `0x05F8D890 + idx*0x44` 的记录，地址字段在**记录 +0x0c**；每次采样读它，和 F 比。
- 读回**寄存器影子**：NOVA 在 GX80 上读 `0x1d93640`（LCD 块 +0x120）并计 `v_shadow`；GX9 需要自己找对应的影子字（可能在 `0x05EE5DE4 + out*0x400` 的显示影子块里）。
- 读回**可见性记录**：`v[4]/v[5]/v[6]` 是 A/B/C 三个叠加层的模式，`v[7]` 是 UI 平面模式；如果有非零值，说明上层 plane 还在叠。
- **计数**：`src_viol`、`shadow_viol`、`vis` 调用数，和坏点帧号一起记。

**能不能用**：**能，而且 planepin 已经有 90%**（P1 钉源、P2 掩层，101 条 Unicorn 断言）。缺的是「读回 + 计数 + 和采样关联」。

**需要什么条件**：记录/影子地址的字节级确认（T147 已做了一部分）；写入必须 fail-closed，不确定就不碰。

**来源 / 可信度**：[NOVA `disp.c`](https://raw.githubusercontent.com/frxncyyy/nova/main/developer/src/disp.c)（A，源码）；[NOVA ENGINEERING-NOTES](https://raw.githubusercontent.com/frxncyyy/nova/main/developer/docs/ENGINEERING-NOTES.md)（B，作者文档）；本工作区 `reports/t147-visibility-applier.md`（我方字节级核对）。

### 2.6 缓存一致性假象（可能根本不是「别人写」）

**解决什么**：排除「采样方法自己制造了差异」。

**具体做法**：

- 查 F 的两套映射属性：我们的载荷怎么映射 F、固件 UI 任务怎么映射同一物理地址；**同物理地址不同 cacheability → ARM 明确 UNPREDICTABLE**。
- 写后 `clean`、读前 `clean+invalidate`；**不要**对「有脏数据的行」只做 invalidate（会丢数据）。
- 用「写已知 pattern → clean → 读回 → 再 clean_inv → 再读」验证采样链。
- 如果可行，做一轮「F 临时 uncached」的飞行：如果 `28/29` 消失或变了，说明缓存/别名至少是共犯。

**能不能用**：**能，低风险，优先做**。它可能直接把 `1/29` 解释掉，也可能排除一类。

**需要什么条件**：页表；cache line 对齐；`DSB`/`ISB`；对 `0x0432688C`（DCACHE 函数）的行为有把握。

**来源 / 可信度**：[ARM ARM 内存访问限制（不同 cacheability → UNPREDICTABLE）](https://support.arm.com/documentation/ddi0406/c/Application-Level-Architecture/Application-Level-Memory-Model/Memory-types-and-attributes-and-the-memory-order-model/Memory-access-restrictions)（A）；[ARM「Caches and Self-Modifying Code」](https://developer.arm.com/community/arm-community-blogs/b/architectures-and-processors-blog/posts/caches-and-self-modifying-code)（A）；[NOVA `disp.c` 的 `buf_copy`：源 clean+inv、目的 clean](https://raw.githubusercontent.com/frxncyyy/nova/main/developer/src/disp.c)（A）。

### 2.7 双缓冲所有权交接（相机 overlay 的「标准坑」）

**解决什么**：固件在某个时刻翻到另一个 overlay buffer，而我们只维护了一个。

**具体做法**：

- 读**当前活动索引**（GX9：`SCR_LCD+0x2c` 的记录，`+0xe` 是 idx；`+0x10/+0x14` 是两个 buffer 地址）。
- **两个 buffer 都写同一帧**（CHDK 的 workaround）；或者只在「将要显示」的那个 buffer 上画，由 present 带出（NOVA 的 HUD 做法）。
- 释放/复用前等「地址已 latch」：NOVA 用 `34 ms ≈ 2 个刷新`。

**能不能用**：**能，成本中等**；它不能阻止真正的像素写，但能消掉「翻错 buffer」这一类，而且和 REPAIR 兼容。

**需要什么条件**：idx 字段可信；写双份的带宽预算（864×480×4 ≈ 1.66 MB/份）；临界区外做。

**来源 / 可信度**：[CHDK Frame buffers（双缓冲）](https://chdk.fandom.com/wiki/Frame_buffers)（B）；[CHDK 论坛「刷错 buffer」诊断与两个 workaround](https://chdk.setepontos.com/d/12788-display-bitmap-overlay/96)（B）；[NOVA `disp.c` 的 front/back 与 34 ms](https://raw.githubusercontent.com/frxncyyy/nova/main/developer/src/disp.c)（A）。

### 2.8 给我们项目的决策树（一次飞行就能砍掉大半）

```
采样发现坏点
├─ 1) 读 idx / 平面源记录 +0x0c / 影子字：变了吗？
│    ├─ 变了 → H3（源被改走）或 H4（上层 plane）→ 走 §2.5/§3.4，不用抓像素写者
│    └─ 没变 → 继续
├─ 2) 坏点是否固定在同一个 band/偏移？
│    ├─ 固定 → 像「某个固定写者/固定 OSD 元素」→ 用坏点指纹 + 关层实验
│    └─ 随机 → 像「整帧重绘/翻 buffer/缓存」→ 先做 §2.6 和 §2.7
├─ 3) F 是否 cacheable？和固件映射属性一致吗？
│    ├─ 不一致 → 先修映射/clean 顺序（§2.6）
│    └─ 一致 → 继续
├─ 4) 还是坏 → 才上「抓捕」：MMU 只读页（§2.2，首选）或 watchpoint（§2.1，备选）
└─ 5) 抓不到 → 说明是 GPU/DMA 或未钩到的 present 路径 → 回到 §3.4 枚举所有交换/提交点
```

---

## 3. 帧所有权与防撕裂：成熟系统怎么做，裸机怎么搬

### 3.1 DRM/KMS 的四条思想

**四问**：解决什么——多 buffer/plane 并存时，谁保证「正在显示的 buffer 不被改、不被提前复用」；具体做法——framebuffer 引用计数 + plane 提交 + atomic commit 等渲染完成 + flip 在 vblank 生效；我们能不能用——**思想能，代码不能直接搬**（GX9 没有 KMS）；需要什么条件——一个受控提交点、一个「还在扫描」的判据、一个 vsync/latch 等待。

**【事实】** Linux KMS 的模型：framebuffer 是「给 scanout 提供像素的抽象内存对象」，喂给 plane，plane 再喂给 CRTC 合成；framebuffer 的生命周期由**引用计数**管理；atomic commit 时驱动「必须等新 framebuffer 的 pending rendering 完成再执行 flip」，共享 dma-buf 还要等其他驱动；plane 有 `fb_damage_clips` 描述脏区。

**能搬的四条**：

1. **fb 是带引用的对象**：只要还可能被扫描，就不能被复用/释放。→ 我们的 F 在释放前必须等「新地址 latch」。
2. **plane 源是「提交」出来的**：不是随时改一个全局变量。→ 我们改平面源必须在一个受控的提交点（swap/vis applier），不能到处写。
3. **flip 要等渲染完成**：不是「写完就翻」。→ 我们的 compose/repair 写完后要有 `clean + DSB`，再允许 present。
4. **flip 在 vblank 生效**：硬件不是立即换地址。→ NOVA 的 34 ms 等待就是这个道理。

**来源 / 可信度**：[Kernel Mode Setting (KMS)](https://docs.kernel.org/gpu/drm-kms.html)（A）。

### 3.2 Android SurfaceFlinger / BufferQueue 的 acquire/release fence

**四问**：解决什么——生产者和消费者对同一块 buffer 的读写时序（谁在写、谁在读、何时可复用）；具体做法——`dequeue/queue/cancel` 都带 fence，release fence 表示消费完成，多缓冲吸收抖动；我们能不能用——**两句话能直接映射**：acquire ≈「present in-flight」，release ≈「34 ms 等待」，三缓冲 ≈ 影子 buffer；需要什么条件——能读到 present 的起止、能等到地址 latch。

**【事实】** Android 的 BufferQueue 是生产者/消费者模型：`dequeueBuffer`、`queueBuffer`、`cancelBuffer` 都带 fence；fence 表示「buffer 正在被写，合成器读之前必须等它 signaled」；消费者释放 buffer 时返回一个 release fence，「信号表示 buffer 不再被访问」。Android 的同步框架文档明确说：显示 buffer 时等 fence signaled；返回的 fence 在「不再显示」时 signaled。

**能搬的两条**：

- **acquire fence** ≈ 我们的「present in-flight」计数：GPU 还在画，不能翻/不能擦。
- **release fence** ≈ 我们的「34 ms / 2 个刷新」：前台还在扫描，不能复用。

**三缓冲**：Android 用多缓冲吸收生产/消费抖动；我们只有 OSD0/OSD1 两块，等价做法是**加一块影子 buffer**（我们自己的 RAM），在影子上 compose，再在安全窗口拷进 OSD。

**来源 / 可信度**：[Android BufferQueue and Gralloc](https://source.android.com/docs/core/graphics/arch-bq-gralloc)（A）；[Android 同步框架](https://source.android.com/docs/core/graphics/sync)（A）；[AOSP `BufferQueue.h` 的 releaseBuffer 注释](https://android.googlesource.com/platform/frameworks/native.git/+/refs/heads/main/libs/gui/BufferQueue.h)（A）。

### 3.3 裸机固件的四条规则（把上面的思想压成可执行的）

- **R1 单一提交点**：所有「改扫描源/翻页」的路径必须收敛到一个钩子；发现第二条就补钩或计数。NOVA 就是被「帧开始的第二次交换」咬过。
- **R2 只画将要显示的 buffer**：不要画正在扫描的 front。NOVA 的 HUD 是 `hud_swap_begin(back_of(...))`，在 present 前画进 back。
- **R3 复用前等 latch**：至少 1 个 vsync，保守 2 个；NOVA 用 34 ms。
- **R4 上层 plane 要么掩掉、要么别碰**：A/B/C 层是硬件叠加，不占我们的像素；如果它们盖住我们的菜单，就在 vis applier 里清零模式，而不是去擦像素。

### 3.4 NOVA `disp.c` 的 10 个可抄点（源码级事实）

| # | 做法 | 为什么 | 我们怎么用 |
|---|---|---|---|
| 1 | 交换漏斗里写回当前 idx、`eglWaitClient`、返回 1 | 冻结但不让 GPU 队列堆积 | 我们已经在做（`eglw`/`idxflips`） |
| 2 | 释放时等 34 ms 再复用 F | 新地址在 vsync latch | 我们的 settle 3 s 已覆盖 |
| 3 | 释放时把固件新帧 `buf_copy` 进 F | 交还时不能是半帧 | 我们释放路径可对照 |
| 4 | `buf_copy` 源 `clean+inv`、目的 `clean` | GPU/CPU 共享缓冲 | 检查我们的 compose/repair 是否每段都 clean |
| 5 | vis applier 里清 `v[4..6]`、必要时强制 `v[7]` | 关掉上层 plane、保住 UI 平面 | planepin P2 已实现 |
| 6 | 两个 `bl` 点钉平面源（`sel==6`） | 防止固件把源改回自己 | planepin P1 已实现 |
| 7 | 每帧读回 `SHADOW_D`，不等就计 `v_shadow` | 区分「源被改走」 | **我们缺这一步** |
| 8 | present 用 `hud_enter/leave` + DMB Dekker 等静默 | 防「渲染 vs 交换」竞态 | 我们没有 present 门控（冻结后交换不跑，但释放时有） |
| 9 | 补丁单 cache line + 原字节校验 + 四核 I-cache invalidate | 代码补丁安全 | 我们已有原字节校验；确认四核 |
| 10 | 钩子 fault → loader3 reset | 失败即复位，不装死 | 我们的 REFUSE/自愈文化一致 |

**来源 / 可信度**：[`disp.c`](https://raw.githubusercontent.com/frxncyyy/nova/main/developer/src/disp.c)（A）；[`ENGINEERING-NOTES.md`](https://raw.githubusercontent.com/frxncyyy/nova/main/developer/docs/ENGINEERING-NOTES.md)（B）。

### 3.5 CHDK 的教训（一句话）

**「overlay 是双缓冲的，固件会翻它；你只刷一个 buffer，就会刷到不在屏上的那个。」** 解法不是更用力地刷，而是**两个都刷**或**跟踪 active 索引**。**【事实】** 这直接支持我们做「双缓冲镜像」。

---

## 4. EGL/GPU 交换链抑制：有人做过吗？风险是什么？

### 4.1 已知的「hook eglSwapBuffers」项目

**四问**：解决什么——在不改 app/固件的前提下，接管「这一帧何时上屏」；具体做法——在 swap 入口做画/截/抑制，再决定是否转发；我们能不能用——**能，前提是钩全所有 swap/present 路径**；需要什么条件——交换漏斗的字节级定位、GPU 队列排空手段、释放协议。

**【事实】** 公开项目基本是两类：

- **在 swap 前画东西**：例如 [Android_hook_sf_draw_arm64](https://github.com/PShocker/Android_hook_sf_draw_arm64)（hook SurfaceFlinger 的 `eglSwapBuffers` 实现绘制，arm64 root 真机）、[SaltyNX](https://deepwiki.com/masagrator/SaltyNX/5.3-graphics-api-hooking)（Switch，经 `eglGetProcAddress` 拦 `eglSwapBuffers`）。
- **在 swap 时截帧/记录**：GLIntercept 之类转发所有 GL 调用并记录，包括 `SwapBuffers`。

**【事实】** 这些项目都是「画完/截完**照常转发**」；**没有**把「不交换 + 返回 `EGL_TRUE`」当成公开特性来文档化。真正把「不交换」做成机制的是 NOVA 的交换漏斗抑制（§4.2）和我们自己的载荷。**【推断】** 这意味着「不交换」的副作用没有现成的踩坑清单，只能自己推。

### 4.2 NOVA 的抑制实现（源码级）

**【事实】** 见 §1.2.1：被抑制的路径**不调用原交换**，而是：

1. 把当前索引写回 `*idxp`（让调用者以为交换成功）；
2. 调 `eglWaitClient`（`0x98b31f`）把 GPU 队列排空——**这一步很重要**，否则 GPU 命令越积越多；
3. 返回 1（原函数正常也返回 1）。

释放时走真实交换，并在 `disp_swap_post` 里等 34 ms 再复用 F。

**【事实】** NOVA 后来发现「帧开始还有一条第二次交换」绕过旧钩子——这是「抑制」最典型的失败模式：**你以为只有一个交换点**。

### 4.3 风险清单（按我们项目的相关性排）

| 风险 | 说明 | 外部依据 | 我们的状态 |
|---|---|---|---|
| **驱动内部 front/back 与记录 idx 不一致** | 我们冻结的是记录里的 idx；GPU 驱动可能按自己的状态把 F 当 back 继续画 → 像素被 GPU 写 | T147 §5 已列为「未证实」；NOVA 用「画 back、由 present 带出」避免 | **最可疑**，见 §2.8 H2 |
| **第二条 present/swap 路径** | 只钩一个漏斗，别的路径照常翻页 | NOVA 的 `0x973d88` 教训 | 我们只钩 `0x0480A442`，**未枚举** |
| **buffer age / 部分更新假设失效** | App 以为「swap 后 back 内容未定义」，我们却保留它；依赖 buffer age 的增量渲染会画错 | [EGL `eglSwapBuffers` 文档](https://registry.khronos.org/EGL/sdk/docs/man/html/eglSwapBuffers.xhtml)：ancillary 永远 undefined，color 除非 `EGL_BUFFER_PRESERVED` | 相机固件未必用 buffer age；风险中 |
| **fence/队列饥饿** | 消费者等一个永远不会来的 release fence | Android fence 语义（§3.2） | 相机不是 Android；风险低 |
| **失去 vsync 节奏** | 不交换 → 不阻塞 → 循环变快/功耗升高 | 通用 | 我们有 `eglWaitClient`，且固件自己的帧循环还在；风险低 |
| **看门狗/「显示未更新」检测** | 固件可能检测「多久没换帧」 | 未知 | 我们 10 s hold 没触发；风险低 |
| **释放时半帧** | 新地址未 latch 就复用 F | KMS「flip 在 vblank 生效」+ NOVA 34 ms | 我们 settle 3 s；风险低 |

### 4.4 结论

**【推断】** 「劫持交换漏斗但不真交换」在 GX80/GX9 这一类相机上是**可行且已有先例**的；它的难点不在 EGL 规范，而在**所有权账本**：

- 你冻结的 idx 和驱动内部的 front/back 是不是同一本账？
- 所有会改扫描源/翻页的路径，是否都被你数到？
- 释放时，你是否等到了「地址已 latch」？

这三问对应 §3.3 的 R1–R3；答不上来，「返回 1」就只是把问题藏起来。

---

## 5. 缓存一致性：ARMv7 上 dcache clean / icache invalidate 的常见坑

**四问（整节）**：解决什么——排除「缓存/别名造成的假坏帧」，并保证代码补丁真的生效；具体做法——SMC 标准序列、clean/invalidate 分工、统一映射属性、四核广播/停核；我们能不能用——**能，而且应该先做**（成本低、可能直接解释 1/29）；需要什么条件——F 的页表项、cache line 对齐、`DSB`/`ISB`、能确认四个核的状态。

### 5.1 自修改代码的标准序列（ARM ARM 原文顺序）

**【事实】** ARM ARM 给的 uniprocessor 自修改代码序列是：

1. **clean** D-cache（按 MVA，到 PoU）；
2. **DSB**（确保 clean 的数据对后续操作可见）；
3. **invalidate** I-cache（按 MVA，目标指令地址）；
4. **invalidate** 分支目标缓存（BTC）对应项；
5. **DSB**；
6. **ISB**。

**来源 / 可信度**：[ARM ARM「Ordering of cache and branch predictor maintenance operations」](https://support.arm.com/documentation/ddi0406/b/System-Level-Architecture/Common-Memory-System-Architecture-Features/Caches/Ordering-of-cache-and-branch-predictor-maintenance-operations)（A）。

### 5.2 clean / invalidate / clean+invalidate 的区别

**【事实】** ARM 的 D-cache 和 I-cache **不保证一致**：你写进内存的指令可能被 I-cache 里的旧内容盖住。要执行新指令，必须把数据**clean 到内存**，再把 I-cache **invalidate**，让取指重新从内存读。写缓冲要 drain，分支预测器要清。**【事实】** 这就是为什么 Linux 的 `__clear_cache` 做的是「clean D-cache + invalidate I-cache」。

**来源 / 可信度**：[ARM「Caches and Self-Modifying Code」](https://developer.arm.com/community/arm-community-blogs/b/architectures-and-processors-blog/posts/caches-and-self-modifying-code)（A）。

**对 DMA/GPU 共享缓冲**：CPU 写完 → `clean`（把 dirty 行写回，设备才能看到）；设备写完 → CPU 读前 `invalidate`（丢掉 CPU 的旧行，才能看到设备的新数据）。Linux DMA-API 文档的说法是：非一致设备的 `dma_map_*` 会按方向做 clean/invalidate，CPU 在 `dma_unmap_*` 前不该碰缓冲。**【事实】**

**来源 / 可信度**：[Linux DMA attributes](https://docs.kernel.org/core-api/dma-attributes.html)（A）。

### 5.3 「清了正在执行的代码」到底危险在哪

这是本次调研里最容易被误解的一条。**【事实 + 推断】** 分四点说：

1. **clean 正在执行的代码行，本身是允许的**。SMC 序列里就是「clean 你自己刚写的那行代码」，然后 invalidate I-cache。真正不能做的是**只 invalidate D-cache 不 clean**：那会把还没写回内存的 dirty 数据丢掉（包括我们刚 compose 的帧）。
2. **顺序反了会执行旧指令**：先 invalidate I-cache、后 clean D-cache，取指可能在 clean 之前发生 → 执行旧字节。正确顺序是 clean → DSB → invalidate I → DSB → ISB。
3. **多核才是真杀手**：你在核心 0 上改了代码、invalidate 了核心 0 的 I-cache，核心 1 可能还在执行旧代码；ARM 的 I-cache 不跨核一致。必须**让所有核 invalidate**，或者停住其他核/确认它们不在目标函数里。NOVA 的做法是「invalidate 四个核的 I-cache」。**【事实】**
4. **补丁要原子**：一条指令的修改必须落在**一个 cache line / 一个对齐字**里，不能出现「半个旧指令 + 半个新指令」被取指。NOVA 的所有补丁都限制在一个 cache line，并先校验原字节。**【事实】**

**来源 / 可信度**：[ARM ARM SMC 顺序](https://support.arm.com/documentation/ddi0406/b/System-Level-Architecture/Common-Memory-System-Architecture-Features/Caches/Ordering-of-cache-and-branch-predictor-maintenance-operations)（A）；[NOVA 的补丁卫生（单 cache line、原字节、四核 invalidate）](https://raw.githubusercontent.com/frxncyyy/nova/main/developer/DEVELOPERS.md)（B）；[SO 上关于「就地改代码要先确保其他线程已退出该块」的讨论](https://stackoverflow.com/revisions/39311052/2)（C，但论述与 ARM 文档一致）。

### 5.4 多核广播与 set/way

**【事实】** ARM Cortex-A 系列程序员指南：一个核可以把 TLB/缓存维护操作**广播**给 Inner Shareable 域里的其他核，但前提是处理器通过 `ACTLR.SMP` 位配置为参与 Inner Shareable 域；**只有 Inner Shareable 的操作会被广播**。`set/way` 形式是按 cache 的 set/way 编号操作、不对应一个虚拟地址范围，是粗粒度的；跨核同步不能指望它「顺手清掉别人的行」。

**能不能用**：我们的补丁/清理如果用 `set/way` 全清，会误伤其他任务、也不保证清到别的核；用 **MVA + 广播（或 IPI）** 更可控。**【推断】**

**来源 / 可信度**：[ARM Cortex-A 系列程序员指南「TLB and cache maintenance broadcast」](https://support.arm.com/documentation/den0013/0400/Multi-core-processors/TLB-and-cache-maintenance-broadcast)（A）。

### 5.5 同物理地址、不同缓存属性 = UNPREDICTABLE

**【事实】** ARM ARM 的「Memory access restrictions」明确：如果同一物理内存位置被标记为不同的 cacheability 属性（例如通过虚拟别名），行为是 **UNPREDICTABLE**；Shareable/Non-shareable、Device 的混用也一样。

**对我们意味着什么**：如果我们的载荷把 OSD0/OSD1 映射成 cacheable，而固件 UI 任务用的是 uncached/device 映射，那么「谁最后写、谁看到什么」就是未定义的——完全可能表现为「偶发 1/29 坏帧」，而且**修不好**，只能统一属性。**【推断，但机制是 ARM 明文】**

**来源 / 可信度**：[ARM ARM「Memory access restrictions」](https://support.arm.com/documentation/ddi0406/c/Application-Level-Architecture/Application-Level-Memory-Model/Memory-types-and-attributes-and-the-memory-order-model/Memory-access-restrictions)（A）。

### 5.6 我们项目的 5 个具体检查点

1. **F 的映射属性**：在固件页表里找 `0x09A2C800` / `0x09DB0800` 的 PTE，记下 TEX/CB/AP/XN；和我们的映射比。**【推断：地址来自 CURRENT.md】**
2. **compose 后的 clean 覆盖**：864×480 可见区、stride 5120 的行间空洞、band 边界是否都被 clean 到；漏一段就可能「屏上偶尔旧一帧」。
3. **采样前的 clean_inv**：`clean+invalidate` 会先把我们自己的 dirty 行写回。如果采样时还有未 clean 的 compose 数据，采样可能「自己修好」或「自己制造」差异。确认 compose → clean → 采样 的顺序。
4. **`0x0432688C` 的 DCACHE 函数语义**：它是 clean、invalidate 还是 clean+invalidate？作用范围是 MVA 还是 set/way？这决定我们能不能直接拿它做「读前清理」。**【推断：函数地址来自 hw-flight §3.2】**
5. **代码补丁**：确认每次 `p_code_patch` 后都做了 `clean D` → `DSB` → `invalidate I（四核）` → `DSB` → `ISB`；补丁是否都在一个 cache line 内。NOVA 的规则可以直接照抄。

---

## 6. 给我们项目的 5 条具体建议（按投入/收益排序）

> 排序原则：先做「投入小、收益大、风险低」的；下面 5 条已按 ROI 从高到低排。**3 和 4 可以互换**：如果更想先消掉最可疑的「翻错 buffer」，把 4 提前；3 的绝对收益更大（一次消三类），但多花约 2 天。

| # | 建议 | 投入 | 收益 | 风险 | ROI |
|---|---|---|---|---|---|
| 1 | 采样点加「损坏指纹」四字段，跑一次定位飞行 | **0.5 人日 + 1 次飞行** | 高：把 5 类假设砍到 1–2 类 | 极低（只加日志） | ★★★★★ |
| 2 | 缓存/别名审计（F 的 PTE、clean 顺序、DCACHE 函数语义） | **1 人日 + 1 次飞行** | 中高：可能直接解释 1/29 | 低 | ★★★★★ |
| 3 | 集成 planepin + 枚举全部 present/swap + 源影子读回 | **3–5 人日** | 高：消掉「源被改走/上层叠加/漏钩」 | 中（桩位冲突、临界区） | ★★★★ |
| 4 | 双缓冲镜像 + 活性索引跟随（CHDK 式「两个都刷」） | **2–3 人日** | 高：消掉「翻错 buffer」这一类 | 中（写双份、预算） | ★★★★ |
| 5 | MMU 只读页抓捕（watchpoint 备选） | **5–8 人日 + 多次飞行** | 唯一能「点名」CPU 写者 | 高（abort → reset） | ★★ |

### 建议 1：先加四字段，别猜

**做什么**：在 NOVAHOLD 的采样点加：`bad_frame`（第一次发现坏点的帧号）、`bad_band` / `bad_off`（坏在哪个 band、band 内第一个不同的 16 B 偏移）、`vis=` / `src=`（该帧前后 applier/setter 的调用计数）、`idx=` / `src_addr=`（当前前台索引与平面源记录 +0x0c 是否等于 F）。

**为什么**：T147 §5.1 已经提了前三项；外部对照是 NOVA 的 `v_shadow`/`v_srcpin` 计数器和 CHDK 的「刷错 buffer」诊断。没有这些字段，我们只能「发现坏了就重画」，永远不知道是谁。

**验收**：一次 10 s 飞行，日志能回答：坏点是否固定 band/offset；坏时 idx/源是否变；坏时 vis/src 是否异常增长。

**风险**：只读 `p_peek`/自增，不改写者行为；注意别在 LOCK13 临界区里做重活。

### 建议 2：缓存/别名审计，可能直接归零

**做什么**：按 §5.6 的 5 个检查点过一遍；重点确认 F 的两套映射属性是否一致、compose/repair 的 clean 覆盖、采样前 clean_inv 的顺序；如果可行，做一轮「F uncached」对照飞行。

**为什么**：ARM 明文说不同 cacheability 的别名是 UNPREDICTABLE；我们的 `intact` 采样本身就在 clean_inv，最容易自己制造/掩盖差异。NOVA 的 `buf_copy` 是「源 clean+inv、目的 clean」的正面样板。

**验收**：对照飞行里 `28/29` 消失、或坏点模式改变、或能解释「为什么每次都是某个 band」。

**风险**：改映射属性会影响性能；先用一个 band/一次飞行做 A/B，不要全局改。

### 建议 3：把 planepin 接进去，并把「所有提交点」数清楚

**做什么**：按 T147 §4.3 的顺序集成 P1/P2（先 NOVAHOLD，再 arm），补三样：① 每帧读回平面源记录 +0x0c / 影子字，和 F 比；② 静态 + 运行计数枚举所有 `bl` 到交换漏斗的调用者（NOVA 就是漏了帧开始那条）；③ 把 `vis`/`src` 违规计数接到建议 1 的日志里。

**为什么**：这是 T147 的既定方向，且 NOVA 已经用源码证明这套结构在 GX80 上成立；我们的 planepin 已有 101 条 Unicorn 断言，差的是集成和读回。

**验收**：一次 10 s 飞行 `src_viol=0`、`shadow_viol=0`；如果之前坏点总跟着 `src` 增长出现，现在应消失。

**风险**：桩位冲突（T147 §7 已列 A/B/C 三方案）；临界区里钩子必须有界（applier 在 LOCK13 关中断里跑）。

### 建议 4：双缓冲镜像，消掉「翻错 buffer」

**做什么**：每次 compose/repair 同时写 OSD0 和 OSD1（或至少在 idx 变化时把新 front 补成同一帧）；每个采样点先读 idx，再决定比对哪块；把「当前 front 不是我们最后写的那块」记成 `idx_mismatch` 计数。

**为什么**：CHDK 的公开结论就是「overlay 双缓冲、固件会翻、我们刷错了」；它的 workaround 是「两个都刷」。我们的 1/29 很可能就是这一类。

**验收**：人为在固件 UI 事件（半按、菜单、回放切换）时采样，任意 idx 都看到同一帧；`idx_mismatch` 不再伴随坏点。

**风险**：写双份约 3.3 MB/次；compose 时间翻倍；必须在临界区外做，避免卡住 UI 任务。

### 建议 5：都不行，再上 MMU 只读页抓捕

**做什么**：按 §2.2，选一个 band 的 PTE 改只读，装最小 Data Abort handler 记 `FAR/DFSR/LR/task`，命中一次就恢复并 disarm；我们自己的 compose/repair 先写影子再 memcpy，避免抓到自己。

**为什么**：这是唯一能给出「谁、哪条指令、哪个任务」的方法；watchpoint 只对 CPU 有效、数量少、还可能被熔断，所以只作备选。

**验收**：抓到至少一次 `(PC, FAR, task)`，并且能复现同一个写者。

**风险**：abort handler 写错 → loader3 reset；只读页会抓自己的写；必须先离线验证 handler。**不建议在没跑通 Unicorn 之前上机。**

---

## 附录 A：来源清单（URL / 类型 / 可信度 / 用途）

| # | 来源 | 类型 | 可信度 | 用途 |
|---|---|---|---|---|
| A1 | [NOVA 项目站](https://frxncyyy.github.io/nova/) | 项目官网 | B | NOVA 是什么、支持机型、RAM-only |
| A2 | [NOVA 仓库](https://github.com/frxncyyy/nova) | 源码 | A | `disp.c`、`DEVELOPERS.md`、`ENGINEERING-NOTES.md` |
| A3 | [NOVA `disp.c`](https://raw.githubusercontent.com/frxncyyy/nova/main/developer/src/disp.c) | 源码 | A | 交换抑制、vis applier、钉源、影子、34 ms、buf_copy |
| A4 | [NOVA `DEVELOPERS.md`](https://raw.githubusercontent.com/frxncyyy/nova/main/developer/DEVELOPERS.md) | 作者文档 | B | display ownership 总述、四核 I-cache、补丁卫生 |
| A5 | [NOVA `ENGINEERING-NOTES.md`](https://raw.githubusercontent.com/frxncyyy/nova/main/developer/docs/ENGINEERING-NOTES.md) | 作者笔记 | B | 第二次交换、plane A、997/1000 与 375/1618 |
| A6 | [G9 RAM unlocker](https://github.com/anthtogs/lumix-g9-ram-unlocker) | 源码/自述 | B | 同代 RAM-only + Magic Menu |
| A7 | [lfr](https://github.com/flickering-star/lumix-firmware-research) | 源码/文档 | B | GM1/GM5 service、验签、native emulation |
| A8 | [GX8 emulator](https://github.com/gavenomix/lumix-gx8-emulator) | 源码 | B | 离线跑真固件 |
| A8b | [S1 emulator](https://github.com/qh7574/s1-emulator) | 源码 | B | QEMU 跑 S1 RTOS/Linux |
| A8c | [LumiMod/Lumix_Tool](https://github.com/LumiMod/Lumix_Tool) | 源码 | B | SD 卡插件挂载生态（S5 系） |
| A9 | [Magic Lumix（EOSHD）](https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/) | 论坛 | C | S9/GX80 的 RAM 注入声称；未验证 |
| A10 | [PTool / GH1](https://en.wikipedia.org/wiki/Panasonic_Lumix_DMC-GH1) | 百科 | B | 松下早期固件 patch |
| A11 | [GH2 hacked（dvinfo）](http://dev.dvinfo.net/forum/index.php?threads/gh2-finally-hacked.498122/) | 论坛 | C | GH2 PTool 的实际功能 |
| A12 | [CHDK Frame buffers](https://chdk.fandom.com/wiki/Frame_buffers) | 社区 wiki | B | overlay 双缓冲、Digic6 YUV+alpha |
| A13 | [CHDK bitmap overlay 帖](https://chdk.setepontos.com/d/12788-display-bitmap-overlay/96) | 论坛 | B | 「刷错 buffer」诊断与两个 workaround |
| A14 | [ML camera_help](https://wiki.magiclantern.fm/camera_help) | 社区 wiki | B | Kill Canon GUI、Clear Overlays |
| A15 | [avm/nikon-firmware-tools](https://github.com/avm/nikon-firmware-tools) | 源码 | B | D5100/D7000 固件 patch |
| A16 | [OpenMemories Framework](https://github.com/ma1co/OpenMemories-Framework) | 源码 | B | Sony Android 自定义 app |
| A17 | [fpSup](https://github.com/wjhrdy/fpSup)；[CineD 报道](https://www.cined.com/sigma-fp-open-gate-hack-3k-32-cinemadng-12-bit-raw-full-sensor-readout/) | 源码 / 媒体 | B | Sigma fp RAM patch、版本绑定、AutoRun 流程 |
| A18 | [Panasonic GX9 官方下载页](https://av.jpn.support.panasonic.com/support/global/cs/dsc/download/index.html) | 厂商 | A | GX9 官方最后版本 1.5（2020-07-21） |
| A19 | [EGL `eglSwapBuffers`](https://registry.khronos.org/EGL/sdk/docs/man/html/eglSwapBuffers.xhtml) | 规范 | A | swap 后 back/ancillary 未定义 |
| A20 | [Linux KMS 文档](https://docs.kernel.org/gpu/drm-kms.html) | 内核文档 | A | fb/plane/atomic/等渲染完成/damage |
| A21 | [Android BufferQueue](https://source.android.com/docs/core/graphics/arch-bq-gralloc) | 官方文档 | A | 生产者/消费者、fence |
| A22 | [Android 同步框架](https://source.android.com/docs/core/graphics/sync) | 官方文档 | A | acquire/release fence |
| A23 | [AOSP `BufferQueue.h`](https://android.googlesource.com/platform/frameworks/native.git/+/refs/heads/main/libs/gui/BufferQueue.h) | 源码 | A | release fence 语义 |
| A24 | [ARM ARM SMC 顺序](https://support.arm.com/documentation/ddi0406/b/System-Level-Architecture/Common-Memory-System-Architecture-Features/Caches/Ordering-of-cache-and-branch-predictor-maintenance-operations) | 架构手册 | A | clean→DSB→inv I→DSB→ISB |
| A25 | [ARM「Caches and Self-Modifying Code」](https://developer.arm.com/community/arm-community-blogs/b/architectures-and-processors-blog/posts/caches-and-self-modifying-code) | 厂商博客 | A | D/I 不一致、clean+invalidate |
| A26 | [ARM ARM 内存访问限制](https://support.arm.com/documentation/ddi0406/c/Application-Level-Architecture/Application-Level-Memory-Model/Memory-types-and-attributes-and-the-memory-order-model/Memory-access-restrictions) | 架构手册 | A | 不同 cacheability → UNPREDICTABLE |
| A27 | [ARM DEN0013 广播](https://support.arm.com/documentation/den0013/0400/Multi-core-processors/TLB-and-cache-maintenance-broadcast) | 厂商指南 | A | SMP 位、Inner Shareable 广播 |
| A28 | [ARM ARM DBGWCR](https://support.arm.com/documentation/ddi0406/c/Debug-Architecture/The-Debug-Registers/Register-descriptions--in-register-order/DBGWCR--Watchpoint-Control-Registers) | 架构手册 | A | watchpoint 控制、MASK/BAS |
| A29 | [ARM ARM Data Abort](https://support.arm.com/documentation/ddi0406/c/System-Level-Architecture/The-System-Level-Programmers--Model/Exception-descriptions/Data-Abort-exception) | 架构手册 | A | FAR/DFSR/LR |
| A30 | [Cortex-A7 6/4 的社区引用](https://reverseengineering.stackexchange.com/questions/30498/gdb-hardware-watchpoint-error-on-android) | 社区问答 | B | A7 的 breakpoint/watchpoint 数量 |
| A31 | [TI E2E MPU/watchpoint 调试](https://e2e.ti.com/support/microcontrollers/arm-based-microcontrollers-group/arm-based-microcontrollers/f/arm-based-microcontrollers-forum/640732/rtos-tm4c1294ncpdt-how-to-use-mpu-to-debug-memory-issue/2363884) | 厂商论坛 | B | 用 watchpoint 抓写、看 offending instruction |
| A32 | [IEEE 调试设施做内存监控](https://ieeexplore.ieee.org/ielx8/6287639/10820123/11297978.pdf) | 论文 | B | DebugMonitor 当轻量保护 |
| A33 | [Linux fbdev deferred-I/O](https://android.googlesource.com/kernel/common/+/186b89659c4c67cccead52961eab0ca3b23951dc) | 内核 commit | A | 脏页跟踪 |
| A34 | [Linux DMA attributes](https://docs.kernel.org/core-api/dma-attributes.html) | 内核文档 | A | 非一致 DMA 的 clean/invalidate |
| A35 | [SO「就地改代码」讨论](https://stackoverflow.com/revisions/39311052/2) | 社区 | C | 多线程/多核执行旧代码的风险 |
| A36 | [Android_hook_sf_draw_arm64](https://github.com/PShocker/Android_hook_sf_draw_arm64) | 源码 | B | hook eglSwapBuffers 做绘制 |
| A37 | [SaltyNX 图形 hook](https://deepwiki.com/masagrator/SaltyNX/5.3-graphics-api-hooking) | 项目文档 | B | 经 eglGetProcAddress 拦 eglSwapBuffers |
| A38 | [GLIntercept 说明](https://geeks3d.com/forums/index.php/topic,1979.msg2235.html) | 论坛 | C | 转发并记录 GL/SwapBuffers |

> 说明：A12/A13/A14 的正文被 Cloudflare 拦，我使用的是搜索引擎返回的**页面摘要**（含原文句子），不能保证拿到全文；引用时已尽量短。A9 是论坛帖，**没有源码、没有第三方复现**，只作为「存在这种声称」记录，不作为技术依据。

---

## 附录 B：事实 vs 推断（关键断言对照）

| 断言 | 判定 | 依据 |
|---|---|---|
| NOVA 在 GX80 上用「冻结交换漏斗 + 强制 vis applier + 钉平面源」实现菜单期屏幕所有权 | **事实** | A3/A4/A5 |
| NOVA 当前 `disp.c` 这套设计只在模拟器验证，未上真机 | **事实** | A5（build 4 明说） |
| NOVA 的 build 1 在真机跑过菜单/胶片/HUD | **事实** | A5 |
| NOVA 发现「帧开始第二条交换绕过旧钩子」 | **事实** | A5 |
| G9 有 RAM-only + Magic Menu 的产品级 hack | **事实** | A6 + 本工作区 `info-scout` 摘录 |
| G9 的 RAM 写完要 flush D-cache + invalidate I-cache 才能执行 | **事实（作者自述）** | A6 + `info-scout` 摘录 |
| CHDK overlay 是双缓冲、固件会翻、workaround 是两个都刷 | **事实（社区）** | A12/A13 |
| ML 有 Kill Canon GUI 来避免和 LiveView 图形冲突 | **事实（社区）** | A14 |
| Magic Lumix 声称用 service menu 把固件放进 RAM、自带菜单、拔电恢复 | **事实（声称）** | A9 |
| Magic Lumix 的 GX9 支持 | **未验证** | A9 + 本工作区 `info-scout`（to-do） |
| GX9 没有公开的固件 mod / 自定义 UI 项目 | **事实（本次检索阴性）** | A1/A7 + `info-scout` 的 40 仓库扫描 |
| GX9 的 OSD0/OSD1 是双缓冲、idx 在记录 +0xe | **事实（我方实测）** | `CURRENT.md`、`hw-flight` |
| 我们的 1/29 是「CPU 任务写像素」 | **未证实** | T147 §5；本报告 §2.0 |
| 我们的 1/29 是「翻错 buffer」 | **推断（最可疑之一）** | CHDK 类比 + 我们只维护一个 F |
| 我们的 1/29 是「缓存别名」 | **推断（次可疑）** | ARM 的 UNPREDICTABLE 规则 + 我们采样做 clean_inv |
| 把 F 设只读能抓到写者 | **推断** | ARM Data Abort 机制；未在 GX9 上试 |
| watchpoint 抓不到 GPU/DMA | **事实（架构）** | A28（watchpoint 是 PE 内的地址比较器） |
| 「两个 buffer 都刷」能消掉翻错 buffer | **推断（有 CHDK 先例）** | A13 |

---

## 附录 C：不能当依据 / 需要打折的说法

1. **Magic Lumix 的「GX9 即将支持」**：论坛声称，无发布、无源码、无第三方复现；本工作区 `info-scout` 也标为 to-do。**不要把它当成「别人已经做了 GX9」的证据。**
2. **「S5M2X 的 /dev/exmem 任意物理写」**：本次检索能看到仓库摘要，但直接访问 404（可能已删除/私密）。**不作为依据**，也没有写进正文。
3. **NOVA 的 display ownership 是「模拟器验证」而非「真机验证」**：设计可抄，但不能说「已经在 GX80 上跑通」。真机跑通的是 build 1 的旧菜单。
4. **CHDK / ML wiki 的正文被 Cloudflare 拦**：引用的是搜索摘要；如果要在正式文档里引用原句，建议人工打开页面核对。
5. **「watchpoint 能抓 DMA」是错的**：调试架构的 watchpoint 只比较处理器核发出的访问；GPU/显示 DMA 的写不会触发。谁要这么用，先读 A28。
6. **「clean 正在执行的代码会把 CPU 搞崩」是误解**：真正的问题是「只 invalidate 不 clean 丢脏数据」「顺序反了执行旧指令」「别的核还在跑旧代码」「补丁跨 cache line」。见 §5.3。
7. **本报告所有「GX9 能不能用」的判断都是推断**：没有一条在 GX9 真机上验证过；上机前请按项目规则做 fail-closed 和离线验证。

---

## 末尾：给 lead 的三句话摘要

1. **同类项目证明这条路走得通，而且我们的上游就在 `repo/` 里**：NOVA（GX80）已经把「冻结交换漏斗 + 强制可见性 applier + 钉住平面源 + present 门控 + 释放等 2 个刷新」写成源码级实现；同代 G9 还有一份 RAM-only + Magic Menu 的产品，GX9 本身没有公开 mod——首发窗口还在我们手上。**【事实（含检索阴性）】**
2. **但没有任何公开项目解决「第三方往我们帧里写像素」**：CHDK 的结论是「固件会翻 buffer，两个都要刷」，NOVA 的结论是「别覆盖固件像素」；我们的 `28/29` 最可能是「翻错 buffer / 源被改走 / 缓存别名」之一，真凶要靠仪表和一次抓捕飞行，不能靠猜。**【事实 + 推断】**
3. **建议顺序**：先加四字段跑一轮（0.5 人日）→ 缓存/别名审计（1 人日）→ 集成 planepin + 枚举全部 present（3–5 人日）→ 双缓冲镜像（2–3 人日）→ 都不行再上 MMU 只读页抓捕（5–8 人日，有 reset 风险）；前两步不改机制，应该先做。**【推断】**
