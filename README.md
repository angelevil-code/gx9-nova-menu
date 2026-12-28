# FILMX

**给 Panasonic Lumix DC-GX9 的胶片 look：取景画面里看得见，拍出来的 JPEG 里也带着。一个钩子、十二个字节的固件改动、没有后台任务 —— 长按 Fn2 在十一支 look 与原厂之间切换，屏幕顶部常驻当前 look 的名字，Wi-Fi 照常可用；拔卡回原厂。**
*Film looks for the Panasonic Lumix DC-GX9 — in the live view and in the JPEG. One hook, twelve bytes of live code patched in RAM at boot, no background task: hold Fn2 to cycle nine looks plus stock, the current look's name stays at the top of the screen, and Wi-Fi keeps working. Pull the card to go back to stock.*

> **[中文](#中文) · [English](#english)**

> **并行队友**：`FuchaZ/gx9-firmware-lab` 是一位在本仓库代码树上**并行开发**的队友，
> 他的仓库放着分析与针对本仓库的补丁（`patches/gx9-nova-menu/`）。我们欢迎这些补丁被合入；
> 他的独立发现（例如 LUT 回放路径 `0x0403E07A` 与 DMB/DSB 完成栅栏）已经帮助我们修正过路线。
>
> **第三方项目免责**：本项目与 `FuchaZ/gx9-firmware-lab`、`Muyky/gx9-film-test`、`hoangphi01/novax9`、
> `Mujito123/NAJMAH-GX9` 等**没有任何合作或背书关系**。特别是 `Mujito123/NAJMAH-GX9` 使用了本项目的
> loader base 与头文件，但**作者自述从未上机**，且其 CC0 声明与 NOVA 的 MIT + Commons Clause 不兼容。
> 详见 [`docs/THIRD-PARTY.md`](docs/THIRD-PARTY.md)。**只从本仓库 releases 下载载荷。**
>
> 与 Panasonic、Leica、Ricoh、Kodak 无关联。**只在你自己拥有的机器上、自担风险使用。**
> Not affiliated with Panasonic, Leica, Ricoh or Kodak. **Use only on hardware you own, at your own risk.**
> 开始前先读救回手册 / Read [`reports/recovery.md`](reports/recovery.md) first.

---

## 2026-12-14 —— FILMX：现在能用的是什么（真机已验证）

**这不是"探索中"：一张卡、一个钩子、十二个字节的固件改动、无任务、零菜单，插上去就能天天拍。**

卡根放一个 **19,512 字节**的 `GX9LDR.BIN`（navv79）和十一支 look 表（`NOVALU0.BIN` … `NOVALU10.BIN`；9 号位没有文件 = 原厂）；
插卡开机，**取景和拍照都带胶片色**；**长按 Fn2 0.6 秒**切下一支，**短按完全归相机**；
**屏幕顶部中间常驻显示当前 look 的名字**（5×7 点阵放大 2 倍、透明底 + 深色描边、位置 `(384,58)` 97×16），**开机第一帧就显示**；
**选中的 look 跨软关机保持**（RAM `0x00B2F100`）；**Wi-Fi 可用，照片能传**；
不想要了就**长按到 `OFF` 或拔卡**；拔电池会清掉内存里的选择，回落到 `NOVAHOLD.CFG` 的 `LUTSEL0`（当前 0 = `PORTRA4`）。
12 字节改的是开机时装进 RAM 的运行代码（`0x0403F31E` 一条 `BL` + 8 B trampoline），**不写 flash、不刷固件包**，重启无卡即无痕；
**去掉任务之后 Wi-Fi 才恢复正常**，所以这一版没有 `acre_tsk` / `dly_tsk`、没有任务栈。

*In one line: an 19,512-byte payload on the card, one hook, twelve bytes of live code patched in RAM at boot, no task.
Live view and JPEG both get the look; hold Fn2 for 0.6 s to cycle nine looks and stock; the current look's name is drawn at the top center from the first frame; the choice survives a soft power-off; Wi-Fi works; pull the card to go back to stock. Nothing is written to flash.*

| 项 | 值 |
|---|---|
| 固件改动 | **一个钩子、十二个字节**（`0x0403F31E` 一条 `BL` + 8 B trampoline），**1 个站点**，不写 flash |
| 任务 | **无**（没有 `acre_tsk` / `dly_tsk` / 任务栈；这也是 Wi-Fi 恢复正常的原因） |
| 界面 | **零菜单 / 零按键接管**；只多一个顶部中间常驻的当前 look 名字（5×7 放大 2 倍、透明底 + 深色描边、`(384,58)` 97×16） |
| look | **十一支 + 原厂（循环）**：`PORTRA4` `PORTRA8` `UMAX400` `250D` `500T` `TRIX400` `LCLASSIC` `KDKCHRM` `XPROTEAL` `E100` `C800T` + `OFF`（槽 11 无文件 = 原厂） |
| 切换 | 长按 Fn2 ≥0.6 秒一次一支；按住不连切；短按零动作 |
| 持久化 | 选择存相机 RAM `0x00B2F100`（跨软关机保持）；拔电池清 → 回落到 `NOVAHOLD.CFG` 的 `LUTSEL0`（当前 0 = `PORTRA4`） |
| Wi-Fi | ✅ 可用，照片能传（因为去掉了那个任务） |
| 载荷 | navv79 · **19,512 B** · sha256 `78cd9ad110cff378…`（卡上改名 `GX9LDR.BIN`；下载与校验见 `docs/INSTALL.md`） |

### 三分钟上手

| 步 | 手上做什么 | 你会看到什么 |
|---|---|---|
| **1 · 卡上放什么** | 把 navv79 载荷（19,512 B，sha256 `78cd9ad110cff378…`）改名成 `GX9LDR.BIN`，和 `NOVAHOLD.CFG`、`NOVALU0.BIN` … `NOVALU10.BIN` 一起放在**卡根目录**（不要进 `DCIM`，不要建文件夹）；`FILMX.VER` 与 `NOVALU.TXT` 也一起放上更省心。 | 卡根**至少 11 个**（BIN + CFG + 十一支 look）就能跑；加上 `FILMX.VER` / `NOVALU.TXT` 更完整。`FILMX.VER` 里应写着 `payload navv79 19512 B sha256 78cd9ad110cff378` |
| **2 · 开机** | 安全弹出卡 → 插卡 → 开机 → 等 5–10 秒 | 默认第一支 `PORTRA4`；屏幕顶部中间立刻出现它的名字并常驻。取景整幅变色，菜单、回放、快门声一切照旧；Wi-Fi 可正常使用 |
| **3 · 长按切** | 按住 **Fn2** 不放，心里数 1 秒（≥0.6 秒），**名字一变就松** | 切到下一支，名字跟着换。按住不连切；要再切，松手再长按。**短按什么都不发生**（相机的 Fn2 功能照常） |
| **4 · 关机再开** | 正常关机 → 再开机 | 还是上次那一支。想回原厂：长按到 `OFF`，或直接**拔卡**；拔电池会回落 `LUTSEL0`（当前 `PORTRA4`） |

- 完整步骤 / 故障排查表 / 每支 look 的脾气：[`docs/FILMX-说明书.md`](docs/FILMX-说明书.md)（A4 双面打印）
- 安装与升级步骤：见 [`docs/INSTALL.md`](docs/INSTALL.md)（由另一项工作补齐；文件尚未出现时先按 `docs/FILMX-说明书.md` 第 2 节做）
- 只想塞口袋：[`docs/FILMX-快速卡.md`](docs/FILMX-快速卡.md)（A4 单页）
- 这一版怎么来的、离线断言：[`reports/navv79-2026-12-14.md`](reports/navv79-2026-12-14.md)
- 源码、CFG 每一项、状态字段含义：[`port/gx9/navv79/`](port/gx9/navv79/)

### 真机已验证（最终形态）

| # | 验收 | 结果 |
|---|---|---|
| 1 | 插卡就装上（一个钩子、12 字节，无任务） | ✅ 已验证 |
| 2 | 取景带 look | ✅ 已验证 |
| 3 | 拍照也带 look | ✅ 已验证 |
| 4 | 长按 Fn2 ≥0.6 秒切下一支；短按完全归相机 | ✅ 已验证 |
| 5 | 屏幕顶部中间常驻显示当前 look 名字，开机第一帧就显示 | ✅ 已验证 |
| 6 | 十一支 look + 原厂循环（含社区三支） | ✅ 已验证 |
| 7 | 选中的 look 跨软关机保持（RAM `0x00B2F100`） | ✅ 已验证 |
| 8 | Wi-Fi 可用，照片能传（去掉任务后） | ✅ 已验证 |
| 9 | 回原厂：切 `OFF` / 拔卡 / 拔电池回落 `LUTSEL0` | ✅ 已验证 |

**还没单独验证的**：回放/菜单里长按 Fn2 会不会切、名字在菜单/回放页的残留、长期帧率/发热影响。别把它们当成已验证。

### 诚实声明

- 这是**研究项目**，不是 Panasonic 官方产品；与 **Leica、Ricoh、Kodak 也没有任何关联、授权或背书**。
- look **不是实测扫描、不是官方 LUT**：0–5 号基于**公开的胶片数据手册**，用 **MIT 许可的光谱模拟引擎**
  [`JanLohse/spectral_film_lut`](https://github.com/JanLohse/spectral_film_lut) 生成 33³ 表，
  再拟合成相机认的 9³ 卡表，外面加一层我们自己写的"角色层"（对比 / 饱和 / 白平衡，每维 ≤ ±15%），
  让几支在相机上一眼能分开；配方在 [`recipes/`](recipes/)。6–8 号来自社区包（不打角色层）。
- 社区包 **8 支**（本卡收录 `LCLASSIC` / `KDKCHRM` / `XPROTEAL` 三支）来自 **novax9 社区贡献（@zctorbuildsthing）**，
  **MIT + Commons Clause**：**可用、可改、可分发，不可售卖**。上游：`hoangphi01/novax9` v0.2.1 的
  `luts/zctorbuildsthing/`；许可原文见 [`docs/THIRD-PARTY.md`](docs/THIRD-PARTY.md)。
- 只在 **GX9 固件 1.51 / 1.54** 上验证过。
- 12 字节固件改动仍然是**改固件**，风险自负：**先备份整张卡，重要拍摄前先试拍**，
  只在你自己拥有的机器上使用。

---

## 2026-12-13 进展 —— 第一次真的装上、也真的上屏，然后它死了

2026-12-12 20:33 的**青橙 look（取景 + 照片双端）已在真机成立**。12-13 解决的是另一半问题：
**它为什么活不下来**，以及**怎么让它在装上去之后不被自己弄死**。

| 今天真机上**新**验证到的（只有这两件） | 证据 |
|---|---|
| **`navv45` 第一次 `when=install` 成功**：`verdict=HOOKED t_install_ms=3775 … lutw=4 luton=1 lutf=2 apbl=2 awaylutsrc=2` | `out/hwlog-2026-12-13-navv45-install-ok.log` boot#1 行 |
| **青橙真的上屏了**（用户目视），不是只写了 section | 同上日志 + 目视；上屏后约 **1 秒整机复位**，之后每 ~2 s boot loop（日志没有 `when=final`） |

**现在该放哪张卡**：稳妥仍是 **navv36 + 青橙卡**（真机验证过、能干净退出）。**`navv50` 已在真机上站住**
（守卫 + 熔断 + 菜单同趟成立、活 136 s、boot#2 `fuse_kept1`），但它那趟暴露的**三处键位缺陷**只有
**`navv51`（终版）**修 —— 而 navv51 **本版未上机**。别把"离线全绿"当"能上机"：navv51 要等下一趟真机才算数。

**今天查清的六个真根因**（每条的"现象 → 根因 → 证据 → 怎么避免"见 [`docs/ROOT-CAUSES.md`](docs/ROOT-CAUSES.md)）：

1. **任务优先级 200/210 → 125/120**，让一段**从未被调度的死代码**第一次跑起来（navv36 一直"好"，是因为那两个任务从没执行过）。
2. **`NOVAHOLD.CFG` 超 511 字节被静默截断**，`AWAY=1` 被丢 ⇒ **LUT 整趟关闭**（navv40 `apbl=0`）。
3. **显示交换回调里做 SD 卡 I/O** ⇒ 画面冻结 / 相机卡死（12-12 20:15 那次安全事件）。
4. **任务与 `entry()` 共用无锁文件流** `g_stream` ⇒ 装完 ≈1 s 复位。
5. **上一趟飞行的补丁残留会打死下一次开机**（队友 **FuchaZ / gx9-nova-lab** 在同一台机器上先命名并给了补丁 `0017`）。
6. **复位后 RAM 不一定被清** ⇒ 残留会活到下一次开机（这也是我们**旧的熔断从来没生效**的另一半：
   计数器 `0x03E9F100` 在 `program` 段内，每次开机被镜像重写）。

**今天做出来的三个东西**（写这一段时全部离线；当晚 **navv50 已上机**，**navv51 仍未上机** —— 别把"离线全绿"当"已验证"）：

- **`navv47` 开机守卫**：`entry()` 第一件事，7 个站点**三态判定**（原厂 / 我们的残留 / 别人的），
  是我们的就写回原厂字并**回读**（`guard=1 stale=N`），是别人的就 `guard=2` **整趟拒绝、零字节写**。
- **`navv49` / `navv50` 熔断**：32 B 记录放在 **`0x00B2F000`**（loader 1 MiB 窗口之外、`program` 段之外），
  判据是"走到 `install()` 却没回来证明自己"，**连续 3 次**后第 4 次开机**零补丁零任务**；`NOVAFUSE.OK` 恢复。
  `navv50` = 熔断 + 守卫的并集（`fuse_boot` 比守卫还早）。
- **`navv48` 界面**：**864 全宽三列**的 Luminol 风视觉（`#undef SCR_W` + `#include` 受保护的 `repo/gfx.c`，
  `repo/` 零改动）+ **每一帧重读几何**（竞品 novax9 正是栽在"菜单开约 2 s 后相机把 864×480 切成 1280×720"）。

> **关于队友的贡献**：视觉（864 全宽 / 三列 / 纯黑+琥珀 / `gfx_wide.c` 的 `#undef SCR_W`）来自
> **并行队友 FuchaZ / gx9-nova-lab**，已在源码注释里署名。**但交互没有照抄** ——
> 我们保留自己真机验证过的那一套（UP/DOWN 移动、LEFT/RIGHT 翻页、SET 确认、Fn2 返回）；
> 队友的三级焦点状态机**没有**移植（第一版抄过，复制来的 6 个套件里有 129 条断言必须改才能过，已全部回退）。

**9³ 还是硬上限**：上传器 `0x0403E828` 里 8 条立即数 `{0x7D,0x64,0x64,0x50,0x64,0x50,0x50,0x40}` = 729，
每段被 `0x04046828` 钳死在 500 B = 125 节点 = `⌈9/2⌉³`，bank 只有 3 个寄存器、**没有维度字段** ⇒
**17³ / 33³ 走不通**（推导见 [`docs/LUT-PIPELINE.md`](docs/LUT-PIPELINE.md) §5.7）。
不能变宽，就改"729 个节点怎么算"：把点采样换成**最小二乘拟合**（`--fit`），48 条 look 的 17³ 全域 PSNR
**平均 41.75 → 43.10 dB（+1.35）**，最大 **+5.22**；入口门禁 `psnr9_fit ≥ 24 dB`（S-Log3 19.90 dB 被标红）。
**这是离线数值，不是本机收益**（相机真实空间是 YCbCr 9³，同一条 S-Log3 只 +0.71 dB）。

**English (short).** On 2026-12-13 the payload **installed on hardware for the first time**
(`when=install`, `luton=1 lutf=2 apbl=2 awaylutsrc=2`) and the **teal look really reached the panel** —
then the camera reset about one second later and boot-looped every ~2 s. Six root causes are now pinned down
(see [`docs/ROOT-CAUSES.md`](docs/ROOT-CAUSES.md)): a priority change (200/210 → 125/120) that made
never-scheduled code run for the first time; `NOVAHOLD.CFG` silently truncated at 511 B, dropping `AWAY=1`;
SD-card I/O inside the display swap callback; an unlocked file stream shared between the task context and
`entry()`; **last flight's patched site words in RAM killing the next boot** (named first by teammate
FuchaZ / gx9-nova-lab); and RAM surviving a reset. Three fixes were built: navv47 boot guard (7 sites,
three-state, restore + read-back, refuse with zero writes), navv49/navv50 RAM fuse at `0x00B2F000`
(`fail>=3`), and navv48's 864-wide three-column Luminol-style UI with per-frame geometry re-reads.
**navv50 then ran on hardware** (guard + fuse + menu in one flight, alive 136 s, `fuse_kept1` at boot#2),
and **navv51 is the final build** (`285,376 B / 563e7dc9…`): navv50 + navv48 + three key fixes
(single consumer, film-page keys, `SET` stays / Fn2 toggles) — **1,690 assertions, 1,688 green + 2 named
red, and none of navv51 has been on hardware yet**. **9³ really is the ceiling** (eight immediates = 729, 500 B clamp = `⌈9/2⌉³`, three bank
registers with no dimension field), so the gain comes from **least-squares fitting** the 729 nodes instead of
point-sampling them: +1.35 dB on average over 48 looks (offline, 17³ RGB PSNR). Credit for the visual design
goes to FuchaZ; the interaction is ours.

---

# 中文

2026-12-12 真机验证。插上 `GX9卡-LUT直通`（navv28，`AWAY=1 LUTHOOK=1 LUTSTR=4`，卡上是一张
**纯亮度反相**测试表）：**取景画面整幅反相；拍出来的 JPEG 也整幅反相**。把这张 JPEG 再做一次
逐通道反相，得到一张完全自然的室内照片。卡上日志的关键字段：

```
verdict=HOOKED away=1 awaystate=pass awaylut=1 lutcard=1 lutstr=4 lutf=1 apbl=1
```

| 相机直出的 JPEG（带反相测试 LUT） | 把同一张 JPEG 再反相一次 |
|---|---|
| <img src="docs/lut_on_1.png" width="420" alt="Camera JPEG with the inverting test LUT; the whole frame is inverted"> | <img src="docs/lut_on_1_inverted.png" width="420" alt="The same JPEG inverted once more; a natural indoor photo"> |

> 两张图是同一张照片。测试表是 `Y'=63−Y`、Cb/Cr 不变的**自逆**表，所以再做一次 `255−v` 就回到自然
> 照片（两图逐像素最大差 3/255，来源只是 JPEG 有损）。用反相表而不是一个“好看的 look”，是因为
> 任何曝光、白平衡、Photo Style 都做不出整幅反相 —— 结论不依赖主观判断，而且同一把尺子可以反复量。
> **它证明的是“LUT 真的作用到了取景和 JPEG”，不是“某个 look 的颜色被验证了”。**

## 真机验证到了什么（2026-12-12）

中午这一趟算真机验证的只有一件事：**navv28 + 反相测试表**。它证明了两件事，别的都没有
（当晚又多了两趟：navv34 的 Fn2 与 navv36 的柯达/R↔B，见下；20:33 的真 look 见再下一节）。

| 结论 | 判据 / 证据 |
|---|---|
| **取景带 LUT** | 用户目视整幅反相；日志 `away=1 awaystate=pass awaylut=1`。`AWAY=1` 是直通：钩子装着、LUT 生效，但界面不占屏，屏幕上是相机自己的实时取景 |
| **JPEG 带 LUT** | 同一场景拍出的 JPEG 整幅反相；把 `docs/lut_on_1.png` 再反相一次得到 `docs/lut_on_1_inverted.png`（白键键盘、黑镜头、蓝色小球），逐像素最大差 3/255 |
| **载荷与日志** | navv28 sealed `GX9LDR.BIN` 268,616 B / sha256 `3d3e56aa…3f67`（见 `reports/navv28-2026-12-12.md`）；卡上日志 1,530 B，[存档](docs/hwlogs/hwlog-2026-12-12-navv28-away-lut.log) |

**这次真机验证没有覆盖什么**（先读，免得把“能跑”当成“全都验过”）：

- 真机卡是 **navv28**；它的 Fn2 点按当时是坏的（navv31 才修好，navv33 把修复合入）。所以这次只证明
  “插卡即取景带 LUT + JPEG 带 LUT”，**没有**证明菜单切换、强度调节或正常退出。
- 只验了**反相测试表**。12 条胶片 look、8 个槽位、`LUTSTR` 各档、回放分流、RAW 全部只有离线证据。
- 没有证明任意 look 在真机上的颜色“正确”。反相表是数学上可判的表；强 look 在 9³ 下的过渡会变粗
  （见「已知限制」）。
- 卡上日志是**安装行**（`when=install`、`frames=0`），`lutf=1 apbl=1` 只是安装时刻的计数；navv28
  的直通分支不重写日志，所以**运行期 apply 了多少次、拍照链具体在哪一步消费了这张 section、与
  `0x041C7E80` 的先后关系，都仍未查清**（红队 #13）。

### 同一天傍晚：Fn2 与“2–3 秒上屏”也上了真机（navv34）

早上那张 navv28 的 Fn2 是坏的，所以上面只证到“取景 + JPEG 带 LUT”。傍晚换成 **navv34**
（`navv31` + 5 ms 快采样），直通模式下**点一下 Fn2 真的进了菜单**：

```
verdict=HOOKED ... when=final frames=401 suppressed=133 passed=268
away=1 awaystate=menu awaytap=1 awayseen=1 awayfn2=214 awaykp=5 awaykptask=1
lutcard=1 lutstr=4 lutstrp=100 lutf=995 apbl=995 apfix=0
```

| 字段 | 说明了什么 |
|---|---|
| `awaystate=menu` + `suppressed=133` | 我们的菜单真的占屏了 133 次交换（不是“画了又被固件盖掉”） |
| `awaytap=1` `awayfn2=214` | 抓到一次 214 ms 的点按；`awayseen=1` = 看到按下沿 |
| `lutf=995 apbl=995 apfix=0` | 这一趟走 dispatcher 路径，LUT 一直在被调用 |
| `awaykp=5 awaykptask=1` | 5 ms 快采样任务建起来了 |

**这一趟新增证明了什么**：直通下 Fn2 点按能进菜单；取景在 **2–3 秒**内带上 LUT（操作者记录，里程碑提交
`aacb9d7`）；按住 2 秒能干净退出。**仍然没有证明**：12 条 look 的颜色、8 槽位切换、在菜单里改强度、RAW。

日志原件是工作区的 `out/hwlog-2026-12-12-navv34-away-menu.log`（不在 git 里）；全文抄录在
[`docs/USAGE.md`](docs/USAGE.md) 的「证据附录」。

### 同一天晚上：navv36 又跑了两趟（柯达 2383 / 红蓝互换），并暴露三个真问题

`navv36` = `navv34`（Fn2 快采样）+ `navv35` 的五个 LUT 模块 + 看门狗无条件采样，`272,976 B / 8004795d…`。
两个 look 各跑一趟，都来自相机写回的 `NOVAHOLD.LOG`：

```
# 柯达 2383（低振幅表，平均偏差 3.2/255）
verdict=HOOKED when=final frames=3804 suppressed=1083 passed=2721 intact=135/135 panelw=864
lutcard=1 lutw=4 lutf=11644 lutflags=0x07 lutmode=7 t_install_ms=3944
ui=Looks rows=3 sel=1 ... awayent=4 awayex=4 awaybad=0 awaytap=8 awayseen=8 awayfn2=178

# 红蓝互换（R↔B），直通态 1200 帧不占屏
frames=1200 suppressed=0 passed=1200 lutf=4213 lutnonceon=1 lutflags=0x07
```

| 这一趟证明了 | 这一趟证明了（反面） |
|---|---|
| LUT 写进 section 的是**完整 Y+Cb+Cr**（`flags=0x07`），不是固件自家自定义 LUT 的 `0x05`（chroma-only） | **首启仍可能不加载**：第一次开机看不到、第二次才有 |
| 柯达这种"人眼几乎看不出"的表也上屏了（`lutf=11644`），说明不是只对反相表有效 | **采样任务仍没跑**：`awaykptask=1/235` 但两趟都是 `awaypoll=0 awayktlive=0`，navv36 的"无条件看门狗"没有生效 |
| R↔B 互换表在直通里正常运行（`lutf=4213`），换表→换 look 的链路是通的 | **mono 表首启满屏黑 + 相机不可用**：只读分析已排除几何失配与首启半初始化，表振幅过大是候选，未闭环（[`reports/blackbands-2026-12-12.md`](reports/blackbands-2026-12-12.md)） |

**当晚遇到的一条卡问题**：Windows 对这张卡报 **`OperationalStatus: Full Repair Needed`**（exFAT
文件系统需要修复），相机挂载它会**卡死**。这不是"首启不加载"的根因——卡在**机内格式化**、电脑侧
Healthy 之后，20:35 那趟**仍然**是"第一次开机没变化、第二次才变化"（当晚第 5 次）。它是一条独立的
卡卫生风险：**标准处理是机内格式化（松下官方也这么要求），拔卡前必须"安全弹出"**。详见
[`docs/KNOWN-ISSUES.md`](docs/KNOWN-ISSUES.md) §卡卫生。

### 同一天 20:33：真 look（青橙）取景 + JPEG 双端成立

中午那条里程碑用的是**反相测试表**——数学上可判，但它不是任何一个"真 look"。20:33 换成**青橙**
（`teal-orange`，卡上 `NOVALUT.BIN` sha256 `fd1daa9b…3937`）再上真机：**取景里看得到青橙，拍出来的
照片也带青橙**（操作者目视确认；这趟也是**第二次开机**才看到——第一次没变化，KI-01 的第 5 次复现）。
照片原件三张 3840×2160 在工作区 `out/teal-jpeg-photos/`
（`_1064253.JPG`…`_1064255.JPG`，不在 git 里）。卡上日志（工作区
`out/hwlog-2026-12-12-navv36-teal-jpeg.log`，20:35 落盘的 `when=final` 摘要）：

```
verdict=HOOKED-THEN-RELEASED ... frames=4069 ... ui=Looks rows=3 sel=2
lutsel=1 lutcard=1 lutf=18588 lutr=18574 apbl=18574 apfix=14 ... osdskip=1
```

`apbl=18574`（而不是中午那种 `apbl=1` 的安装行）说明这一趟是**运行期一直在写 LUT section**，不是只装了一次。
但这是**释放瞬间的 final 摘要**：`lutstr=0 lutstrp=0 lutstrset=5` 表示整趟调过 5 次强度、释放时停在 0%；
"看得到青橙"来自操作者 20:33 的目视 + 三张照片，不是从这行字段推的。全文日志见
[`docs/USAGE.md`](docs/USAGE.md) §12.1b。

⇒ **判断成功的标准（插卡 → 取景能看到 look → 拍出来也带）在真 look 上满足**。没证：12 条 look 的
颜色"准不准"（只有目视）、RAW、回放分流。

### 同一天 22:35：胶卷选择器上机 —— 界面成立，功能回归

`navv40`（`navv39` 的 12 格胶卷选择器 + `navv37/38` 合并）上机。**界面画出来了**（工作区
`out/hwlog-2026-12-12-navv40-film.log`）：

```
ui=Film rows=12 sel=8 ... lutsel=0 lutf=926 apbl=0 ... frames=85 held_ms=15455 cfg=30
```

`ui=Film rows=12` = 4×3 共 12 格真的出现在第 6 页；但 **`apbl=0`** —— LUT 一次都没写进 section，
画面不会变色。根因已定位（navv41）：卡上 `NOVAHOLD.CFG` 616 B 超过旧读缓冲 511 B，`AWAY=1` 落在
截断点之后被丢掉，整趟按 `AWAY=0` 跑。**⇒ 选择器界面做出来了，功能回归待修**；navv41 已按离线
证据修好（缓冲 2048 B + `cfgtrunc=1` 报警 + `HOLDMAX`），**真机未跑**。用法见
[`docs/USAGE.md`](docs/USAGE.md) §5A，问题状态见 [`docs/KNOWN-ISSUES.md`](docs/KNOWN-ISSUES.md) KI-02。

## 现在能做什么

| 能力 | 状态 |
|---|---|
| 插卡后取景画面带 LUT | ✅ 真机（navv28 / navv34 + 反相表；navv36 柯达 2383 与 R↔B 互换表；navv45 青橙，见下） |
| 换一张 `NOVALUT.BIN` 就换一种 look | ✅ 真机 2026-12-12 晚（navv36：柯达 / 红蓝互换两趟，`lutf` 各自增长） |
| 拍出的 JPEG 带 LUT | ✅ 真机（navv28，同一张反相表） |
| **真 look（青橙）取景 + JPEG 双端** | ✅ 真机 2026-12-12 20:33（`lutf=18588 apbl=18574`；照片在工作区，见上一节） |
| **`navv45`：第一次 `when=install` 成功，青橙真的上屏** | ✅ 真机 2026-12-13（`t_install_ms=3775 … lutw=4 luton=1 lutf=2 apbl=2 awaylutsrc=2`，用户目视上屏）；**≈1 s 后整机复位**，见 [`KI-06`](docs/KNOWN-ISSUES.md) |
| 胶卷选择器：4×3 十二格，方向键选、`SET` 换 look、记住 `LUTSEL` | ⚠️ **界面真机**（navv40 `ui=Film rows=12`），但该版 **LUT 没开（`apbl=0`）** —— 功能回归；navv41 的修法已被 navv45 真机证实（`cfg=47 awaycfg=1 apbl=2`），navv50 又证实 `lutf=8153 apbl=8153`。**864 全宽三列的新界面（navv48/navv51）离线，真机未跑** |
| **菜单：864 全宽三列界面 + 十二格胶卷选择器**（navv51 终版） | ⚠️ 菜单本身真机可用（navv34 点 Fn2 进、navv50 `awaystate=menu` 活 136 s）；**"864 三列 + 十二格"这个组合只有 🧪 离线**（`artifacts/navv51-ui.png` 是 unicorn 真实像素，`test_navv51_ui.py` 272 条），**navv51 未上机**。胶片页键位、`SET` 留页、Fn2 往返按 navv50 现场修进 navv51，见 [`docs/USAGE.md`](docs/USAGE.md) §4 |
| **按键：一次按下 = 一次事件**（单消费者；重复事件计入 `awaydup=`） | 🧪 离线（navv51：`test_navv43_fix.py` 111/111 + `M12`）；真机现场是 navv50 的"按一下跳两格"（双触发） |
| 开机守卫（防"上一趟的残留打死下一次开机"） | ✅ 真机 2026-12-13（navv50 `guard=0 stale=0` = 守卫跑过、没有残留要清）；清残留（`guard=1 stale=N`）与拒绝别人的字（`guard=2`，零字节写）是 🧪 离线断言（navv47 306 条） |
| 复位熔断（`fail>=3` 后零补丁、零任务） | ✅ 真机 2026-12-13（navv50 `fuse=ok`；boot#2 **`fuse_kept1`** ⇒ 32 B 记录跨复位保留，熔断的生死前提成立）；`fail>=3` 熔断路径本身仍是 🧪 离线（navv49 270 条，`NOVAFUSE.OK` 恢复） |
| 729 个节点"拟合"而不是"采样" | 🧪 离线（`--fit`：48 条 look 的 17³ 全域 PSNR 平均 **41.75 → 43.10 dB**，最大 +5.22；门禁 `psnr9_fit ≥ 24 dB`） |
| **OSD 全关**（整会话 `OSDOFF=1`，取景里没有相机图标） | ⚠️ 已决定改回整会话（上游 NOVA 在接管屏幕期间整段关相机叠层；队友 FuchaZ 在 GX9 上用整会话 `OSDOFF=1`）；**我们自己的卡还没上机**；代价见「已知限制」 |
| 按键事件队列（32 深环 + 只认 0→1 沿 + replay 8 扫描） | 🧪 上游 GX80 源码做法；环形队列本体**已在 navv50 真机跑起来**（`awayktlive=1`、`awayqpush=9 awayqpop=9 awayqdrop=0`）；navv51 的**单消费者去重**仍是 🧪 离线 |
| 菜单持有上限 | 🧪 自加的 60 s 上限已删（navv41 `HOLDMAX` 默认 30 min；上游本来就没有 idle 计时器）；真机未验 |
| `AWAY=1` 直通：钩子装着、界面不占屏、相机实时取景上屏 | ✅ 真机（`awaystate=pass`） |
| `.cube → NOVALUT.BIN` 转换器（2..65 点、DOMAIN、`--gamut`） | ✅ 离线可复算：自检 35 条；逐字节复现恒等表与已上机的反相表（用 `--serial` 复刻旧 serial） |
| 12 条胶片 look（`out/luts/`：`.cube` + `NOVALUT.BIN` + 预览） | 🧪 离线（工作区构建产物，不在 git 里） |
| 一张卡最多 8 个 LUT 槽位，菜单里当场切换 | 🧪 离线（navv32/navv33；**真机未验**） |
| 强度 `LUTSTR=0..4`（0/25/50/75/100%，4 = 卡表原样） | 🧪 离线（navv21；**在菜单里改强度真机未验**，卡上 `LUTSTR` 已随 navv28/navv34 上机） |
| 直通下点一下 Fn2 进菜单 | ✅ 真机（navv34 `awaystate=menu awaytap=1 awayfn2=214`；navv50 同趟活 136 s） |
| Fn2 一次回取景、再按一次回菜单 | 🧪 离线（navv51 `M12(3b)`：`menu → pass(awayex=1) → menu`）；navv50 真机 `awayex=0` 正是它当时没成立 |
| 按住 Fn2 约 2 秒 → `Restored: OK` 回原厂 | ✅ 真机（同一次飞行干净退出；navv22/navv33 另有 145 条离线断言托底） |
| 回放不二次上色（按调用者 LR 分流） | 🧪 离线（navv20） |
| 冷启动（装/换电池后）第一次开机 | ⚠️ **载荷可能不加载** —— 二次开机或热插卡即可。2026-12-13 读上游 GX80 源码：卡插入后先 **4000 ms 静默**、之后再碰文件系统（`CARD_SETTLE_MS`）；我们的 loader 没等这道闸门 ⇒ **很可能是没等够 4 秒**（推断，见 [`docs/KNOWN-ISSUES.md`](docs/KNOWN-ISSUES.md) KI-01）。卡文件系统 `Full Repair Needed` 是另一条独立风险（先机内格式化） |
| 不写 flash | ✅ 设计：载荷没有 flash 写入路径 |

**一张卡、一个载荷。** 各版并行，别混用：

| 载荷 | sealed | 一句话 | 上机？ |
|---|---:|---|---|
| **`navv34`** | 270,824 B / `ac918b7d…` | `navv31` + Fn2 5 ms 快采样；直通 LUT | ✅ 2026-12-12（取景反相、Fn2 进菜单、干净退出） |
| `navv35` | 271,364 B / `7856a7c0…` | `navv31` + 每趟开机换签名（治“第一次开机不生效”） | 🧪 离线，**未上机** |
| `navv36` | 272,976 B / `8004795d…` | `navv34` + `navv35` 五模块（每趟 nonce）+ 看门狗无条件采样 | ⚠️ 2026-12-12 晚两趟（柯达 / 红蓝）+ 20:33 青橙：LUT 上屏，但**首启与采样任务仍有缺口** |
| `navv39` | 277,772 B / `2c35f7fa…` | `navv36` + 胶卷选择器（4×3 十二格、`SET` 真换表、`LUTSEL` 持久化） | 🧪 离线，**未上机** |
| `navv40` | 280,708 B / `0be2099c…` | `navv39` + `navv37`（首启/调度/日志）+ `navv38`（菜单级 OSD/退出）合并 | ⚠️ 2026-12-12 22:35：**界面成立（`ui=Film rows=12`）、LUT 没开（`apbl=0`）** |
| `navv41` | 280,532 B / `baa90daa…` | `navv40` + CFG 截断/arm 条件/HOLDMAX 修复 | ⚠️ 12-13 现场：装完即复位、**没有 `when=install`**（crashhunt 的对象之一；原始日志未随仓库发布）。CFG 修法由 navv45 真机证实 |
| `navv42` | 281,964 B / `48e5df72…` | `navv41` + 32 深按键环 / 两个界面缺陷 | 🧪 离线（报告写明“真机未跑”） |
| `navv43` | 282,392 B / `613420bd…` | `navv42` + 两个 P0：胶卷 `SET` 的 SD 卡 I/O 移出交换回调、LUT 活性断言 | ⚠️ 12-13 现场：装完即复位（crashhunt 对象之一） |
| `navv44` | 282,400 B / `d8a83132…` | `navv43` + 只改一个函数体（二分用的单变量候选） | ⚠️ 12-13 现场：装完即复位（crashhunt 对象之一）；下一版的单行修法就是 navv45 |
| `navv45` | 282,444 B / `00aa087b…` | `navv44` + **一行**：看门狗 tick 挪到 `dly_tsk()` 之后 | ⚠️ **2026-12-13 真机**：第一次 `when=install` + 青橙上屏，**≈1 s 后复位** |
| `navv46` | 282,540 B / `2c42b814…` | `navv45` + AWAY 飞行看门狗**零文件 I/O**（`cardprobe=0`） | 🧪 离线，**未上机** |
| `navv47` | 283,748 B / `45bdac0b…` | `navv46` + **开机守卫**（7 站点三态 + 回读；别人的字整趟拒绝零写） | 🧪 离线（306 断言），**未上机** |
| `navv48` | 280,968 B / `8d3b50e2…` | `navv46` + **864 全宽三列**视觉（交互仍是 navv46 的） | 🧪 离线，见 `out/navv48-ui.png`（unicorn 真实像素），**未上机** |
| `navv49` | 285,536 B / `e5b5f193…` | `navv46` + **RAM 熔断**（`0x00B2F000`，`fail>=3` 熔断） | 🧪 离线（270 断言），**未上机** |
| `navv50` | 286,720 B / `91663184…` | **`navv49` + `navv47` 合并 = 安全半**（`fuse_boot` 先于守卫）；navv51 的安全部分就是它 | ⚠️ **2026-12-13 真机**：守卫 + 熔断 + 菜单同趟成立（`guard=0 stale=0 fuse=ok`，活 136 s；boot#2 `fuse_kept1`）；同趟暴露三处键位缺陷 |
| **`navv51`** | **285,376 B / `563e7dc9…`** | **终版** = `navv50`（守卫 + 熔断）+ `navv48`（864 全宽三列）+ **三处真机键位修复**（单消费者去重 / 胶片页键位 / `SET` 留页 + Fn2 往返）；`port/gx9/navv46..50` 的源文件一个字节没改 | 🧪 离线（**1,690 条断言：1,688 绿 + 2 条点名红**，`sh check51.sh`），**未上机** |
| `navv33` | 271,920 B / `9d098472…` | `navv32` 的 8 槽位 + `navv31` 的 Fn2 + `navv28` 直通 | 🧪 离线，**未上机** |

真机 LUT 结论来自六张卡：**navv28**（取景 + JPEG 双端）、**navv34**（Fn2 进菜单、2–3 秒上屏、干净退出）、
**navv36**（柯达 2383 / R↔B 互换 / 青橙三趟：真 look 两端成立）、**navv40**（胶卷选择器界面成立，
但该版 LUT 回归、`apbl=0`）、**navv45**（2026-12-13：第一次 `when=install` + 青橙上屏，≈1 s 后复位）、
**navv50**（2026-12-13：守卫 + 熔断 + 菜单同趟成立、活 136 s，boot#2 `fuse_kept1`；三处键位缺陷也在这趟暴露）。
`navv46 / navv47 / navv48 / navv49` 与**终版 `navv51`** 一次都**没上机**。

## 实时 LUT 怎么用

> **先记这一条，能省掉大半“卡坏了吧”的怀疑：冷启动第一次开机可能不生效。**
> GX9 开机早期的 loader 在文件系统完全就绪前读卡；这一趟读不利索（短读/坏块）时，载荷的 `GX9S`
> 自检会**静默返回** —— 卡上一个字节日志都没有，画面也不变（2026-12-12 早上 navv28 首次插卡就是
> 这一例，[`reports/away-install-bug-2026-12-12.md`](reports/away-install-bug-2026-12-12.md) §1.1）。
> **再开一次机一般就生效**（同机两次实测）；更省事的是**热插卡**（下面第 0 节）。
>
> 逐步操作、每个动作的预期现象、故障排查表、证据出处，都在 **[`docs/USAGE.md`](docs/USAGE.md)**；
> 本节是压缩版。

**证据标记**（全仓库同一套）：✅ 真机（日志/照片可查） · 🧪 离线（断言/仿真/真固件指令） · ⚠️ 未证。

### 0. 三种上卡方式（按推荐顺序）

| 方式 | 怎么做 | 多久出效果 | 证据 |
|---|---|---|---|
| **热插卡**（推荐，零风险） | **先不插卡**开机 → 等相机自己的界面出来 → **插入卡** | 约 3 秒（≤5 秒） | ✅ 真机 2026-12-07 canary：不插卡开机 → 插卡 → 卡上出现 `GX9TRIG.TXT`（[`reports/MORNING-CHECKLIST.md`](reports/MORNING-CHECKLIST.md) §J）；此后换包一直走热插 |
| **二次开机** | 卡在机内（关机后再插卡也行）→ 正常关机（电源开关）→ 再开机，**不拔电池** | 2–3 秒 | ✅ 真机 2026-12-12：navv34 卡，取景整幅反相（里程碑提交 `aacb9d7`；出现时刻的判定树见 [`reports/lut-boot-timing-2026-12-12.md`](reports/lut-boot-timing-2026-12-12.md) §6） |
| **冷启动第一次开机**（装/换电池后） | 卡在机内直接开机 | **可能完全不生效** | ⚠️ 已知问题，见「⚠️ 已知限制（务必先读）」 |

> 热插为什么行：载荷跑在**卡挂载回调**里，而相机运行中插卡会再触发一次挂载；那一刻文件系统早就
> 挂好、显示也初始化完了（[`reports/collab-2026-12-08.md`](reports/collab-2026-12-08.md) §2）。
> 冷启动那一趟 loader 跑在最前面，没有这个条件。

### 1. 做卡

一张“一条 look、插卡就拍”的卡，根目录 4 个文件（8.3 文件名，不要子目录）：

| 文件 | 大小 | 作用 |
|---|---:|---|
| `GX9LDR.BIN` | 270,824 B | navv34 sealed 载荷（2026-12-12 上机的那一版） |
| `NOVAHOLD.CFG` | ≤511 B | 开关：`AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 REAL=0 AWAYBOTH=1 AWAYLOG=1` |
| `NOVALUT.BIN` | 2,948 B | 你要用的 LUT（32 B 头 + 729 节点 × 4 B） |
| `NOVALANG.BIN` | 75,008 B | 中文语言包 |

> **载荷怎么选** —— 这几张卡都是 `AWAY=1` 直通，差别只在修了什么、有没有上过机：
>
> | 载荷 | 大小 | 多了什么 | 上过机？ |
> |---|---:|---|---|
> | **navv51（终版）** | 285,376 B | navv50 的守卫 + 熔断，加 864 全宽三列与三处键位修复 | 🧪 离线（1,690 条断言），**未上机** |
> | **navv50** | 286,720 B | 守卫 + 熔断 + 菜单（安全半；也是三处键位缺陷的现场） | ⚠️ 2026-12-13 真机，活 136 s |
> | **navv34** | 270,824 B | 直通 LUT + **Fn2 5 ms 快采样**（点按就进菜单）+ 长按 2 s 退出 | ✅ 2026-12-12：取景反相、Fn2 进菜单、干净退出 |
> | navv35 | 271,364 B | navv31 + **每趟开机换签名**（治“第一次开机不生效”）+ 右上角品红点 | 🧪 离线（门闸仿真 + unicorn），**未上机** |
> | navv33 | 271,920 B | navv32 的 **8 个槽位** + navv31 的 Fn2 | 🧪 离线，**未上机** |
>
> **多槽只在 navv33 里**，而且真机没验过；换 look 就换 `NOVALUT.BIN`（见第 3 节）。

**直接生成 navv34 的两张卡**（直通 + 无 LUT 对照，两张只差 `LUTHOOK` 一行）：

```sh
sh port/gx9/navv34/build_navv34.sh                  # 270,824 B；3,539 条断言
python port/gx9/navv34/mk_cards_navv34.py --force   # 桌面 GX9卡-navv34-反相 / GX9卡-navv34-反相-无LUT
```

**要复刻 2026-12-12 早上那份 JPEG 证据**（navv28 + 反相表，单 look；它的 Fn2 是坏的，只用来复现）：

```sh
python port/gx9/navv28/mk_cards_navv28.py --force   # GX9卡-LUT直通 / GX9卡-LUT直通-无LUT
```

### 2. 上卡（推荐热插）

1. 相机**不插卡**开机，等它自己进到取景界面（约 3 秒）。
2. 把卡插进卡槽。
3. **盯住取景画面**，等 3–5 秒。卡上是反相表的话，这一下应该**整幅变负片**（白纸变黑、黑字变白）；
   普通 look 的变化可能只有几个色阶，肉眼看不出，先读日志（第 5 节）。
4. 没变化就取卡看 `NOVAHOLD.LOG`：**日志也没有** ⇒ 这一趟载荷没跑，再插一次卡（热插可以重复做，
   不用关机）；**有日志** ⇒ 按第 5 节判读。

> 热插之后再取卡、再插，会**重新装一遍**；如果卡拔掉超过约 2–4 秒，看门狗会先走一次退出（第 4 节），
> 插回去再重新装——两种都正常。

### 3. 进菜单 / 换 look / 调强度 / 退出

**进菜单（真机已验证）：** 直通模式下**点一下 Fn2** —— 按下就生效，不用等松开。菜单占屏，页面停在
`Interface`；按 **←/→** 翻页，翻到 `Looks` 页（第 7 页）。

`Looks` 页三行（navv34；只有 navv33 才有第 4 行 `LUT slot`）：

| 行 | 值 | 做什么 |
|---|---|---|
| `LUT On/Off` | `OFF` / `ON` | 总开关；`ON` 才把卡表写进 LUT section |
| `LUT select` | `Identity` / `Card file` | `Identity` = 恒等表（等于没有 look）；`Card file` = 用卡上的 `NOVALUT.BIN` |
| `LUT strength` | `0%` / `25%` / `50%` / `75%` / `100%` | 强度；改完立刻写 section，回取景马上能看到 |

操作：**↑/↓ 选行** → `SET` 进改值态（黄框 + `>`）→ **↑/↓ 改值** → `SET` 确认 → **Fn2** 回取景。

> 菜单里改的强度会顺手存进卡上的 `NOVAUI.CFG`；**但下次开机，`NOVAHOLD.CFG` 的 `LUTSTR` 优先**
> （卡上写了 `LUTSTR=4` 就还是 100%）。要永久改强度 → 改 `NOVAHOLD.CFG`。

**换 look：** 一张卡一个 `NOVALUT.BIN`，换法只有一条 —— 把新的 `NOVALUT.BIN` 覆盖到卡根目录
（文件名和 2,948 B 长度不能改），然后“退出 → 换卡内容 → 重新上卡”。转换器默认用**内容哈希**当
serial，换表就换签名，固件才会重传；`--serial` 是给复刻老表用的，别拿它把新表钉成旧签名。

**退出（回原厂）：** **按住 Fn2 约 2 秒** → 屏幕显示 `Restored: OK`（约停 2 秒）→ 走唯一释放路径，
把**这一趟改过的站点**逐字节恢复原值（日志 `rel=0` + `rsite=`）。菜单卡住时用 **BACK + AF/AE 一起按住 2 秒**（硬退出）；四路退出见第 4 节。

### 4. 退出与彻底回原厂

**四条退出路径，走同一条释放路径**（`nova_release_run()`，navv22 起统一）：

| 触发 | 怎么做 | 证据 |
|---|---|---|
| 按住 Fn2 约 2 秒 | 直通或菜单里都行；直通里走的是硬退出路径（日志 `exit=hard`） | ✅ 真机 2026-12-12 |
| 菜单最后一行 `Exit NOVA` + `SET` | 在菜单里 | 🧪 离线（navv22 断言） |
| **BACK + AF/AE 一起按住 2 秒** | 硬退出，**菜单卡住也能用** | 🧪 离线（navv22 / navv31 断言） |
| 拔卡 | 看门狗每 2 秒探测一次，连续两次打不开卡上文件就当卡已拔出 | 🧪 离线（navv22）；真机未验 |

看到屏幕 `Restored: OK`（约停 2 秒）就是回到了原厂行为。

**彻底回原厂（连 RAM 也清干净）：**

1. 先走上面任意一条退出路径，看到 `Restored: OK`。
2. 用**电源开关**关机（不是拔电池）。
3. **拔电池 ≥2 分钟** —— GX9 关机不清 RAM，这一段等的是 RAM 掉电。
4. 取卡。
5. **不带卡开机** = 原厂相机。

> **热拔卡也会退出**（`EXITWATCH=1`，默认开）：约 2–4 秒后看门狗走释放路径，插回去会重新装一遍。
> 所以“换卡内容”其实是一次自动退出 + 自动重装；`EXITWATCH=0` 是回归测试开关，日常别关。

### 5. 日志判读（卡根 `NOVAHOLD.LOG`）

一张好卡在直通 + 菜单里时，`when=final` 那一行长这样（2026-12-12 navv34 真机，节选）：

```
verdict=HOOKED ... when=final frames=401 suppressed=133 passed=268
lutcard=1 lutstr=4 lutstrp=100 lutf=995 apbl=995 apfix=0 lutlive=1
away=1 awaystate=menu awaytap=1 awayseen=1 awayfn2=214 awaykp=5 awaykptask=1
```

| 字段 | 好值 | 含义 |
|---|---|---|
| `verdict=HOOKED` | — | 载荷装上了（`REFUSE why=0x…` 见 `reports/`） |
| `away=1 awaystate=` | `pass` / `menu` | `pass` = 直通看取景；`menu` = 我们的菜单正占屏 |
| `awaytap=` | ≥1 | Fn2 点按被抓到过；`awayfn2=` 是那一次按了多久（ms） |
| `lutcard=1` | 1 | `NOVALUT.BIN` 过了魔数/长度/CRC；`0` 看 `lutcardwhy`（`0x67` 缺失/打不开，`0x68` 头或 CRC 错，`0x69` 节点越界） |
| `lutstr=4` `lutstrp=100` | 4 / 100 | 卡表原样；**`LUTSTR=0` 是恒等表 = 没有 LUT（卡级陷阱）** |
| `lutf` / `apbl` | 在涨 | 固件调用 LUT apply 的次数（`apbl` = dispatcher 路径）；`apfix` 在涨说明走了 fixed-image 路径 |
| `luthook=1` | 1 | LUT 钩子装着 |
| `awaykp=5 awaykptask=1` | — | navv34 的 5 ms 快采样任务建起来了 |

> ⚠️ `lutflags=0x07` / `lutmode=7` 在 navv34 及更早是**编译期常量**，不能当“section 被写/被读”的
> 证据；navv35 起才打印真值（`lutflags/lutmode/lutunit/lutsig/lutshadow`）。

### 6. 不生效先查这四条

| 现象 | 先查 |
|---|---|
| 冷启动第一次开机没效果 | 二次开机或热插卡重来（第 0 节）—— 这不是卡坏了 |
| 热插了、画面还是没变 | 卡上没有 `NOVAHOLD.LOG` ⇒ 载荷没跑（重插/换卡）；有 ⇒ 按第 5 节 |
| 画面有效果，菜单按不出来 | 短按可能落在两次采样之间；再点一次；仍不行见「已知限制」 |
| 菜单里改了没反应 | 确认 `LUT On/Off=ON`、`LUT select=Card file`；`LUTSTR=0` 是恒等表 |

完整故障排查表（含“卡上一看就懂”的判据、每条的日志出处）在 **[`docs/USAGE.md`](docs/USAGE.md)**。

## 加你自己的 LUT

1. 准备一个标准 `.cube`：`LUT_3D_SIZE` 支持 **2..65**（33³ 最常见），`DOMAIN_MIN` / `DOMAIN_MAX`
   会被尊重。
2. 转成卡表：

   ```sh
   python tools/cube2novalut.py my.cube -o out/NOVALUT.BIN --title "my look"
   ```

3. 可选校验（项目里另一套 packer）：

   ```sh
   python tools/gen_lut_bin.py --inspect out/NOVALUT.BIN
   ```

4. 把 `out/NOVALUT.BIN` 覆盖卡根目录的 `a:\NOVALUT.BIN`。**文件名和 2,948 B 长度不能改**；
   一条 look 一个文件。

**它做了什么：**

- 把任意 2..65 点的 RGB `.cube` **重采样到固件的 9³ = 729 节点** YCbCr 表（8 个奇偶子格
  125/100/100/80/100/80/80/64），打包成 2,916 B，加 32 B 头/CRC，共 **2,948 B**。
- 默认 `--gamut auto`：普通 0..1 的 look 用 `delta`（恒等表精确、跨色域平滑）；含 0..1 之外的值或
  黑白表用 `extend`；`clip` 与 `tools/gen_lut_bin.py` 逐字节兼容。三种都实现了，见
  `python tools/cube2novalut.py --explain`。
- serial 默认是 **2916 B 节点内容的 SHA-256 前 4 字节**。换表 → serial 变 → 固件才会重传。
  **不要用 `--serial` 把新表钉成旧表的 serial**（固件会以为没变而跳过上传），除非你在复刻老表。
- `--title` 只写进侧车（`--meta` 的 JSON），BIN 里没有标题字段。
- 自检：`python tools/cube2novalut.py --selftest` → **35 条全过**，其中包含“逐字节复现现有两张表”：
  恒等表（与 `gen_lut_bin.py` 相同）和已上机的反相表（`sha256 6cbcb8ad…9408`）。复现老文件要显式
  给 `--serial`；默认 serial 是内容哈希，会动文件头那 4 个字节。

**9³ 是硬上限。** 固件格式就是 729 节点 6-bit，没有更大的表通道；33³ 源表每轴只保留 9/33 = 27%
采样。强 look 的中间过渡会比 33³ 粗 —— 每条 look 的预览图第 4 格（×4 放大）能看到这个差；
这是格式上限，不是转换器算错。

### 现成的 12 条 look

工作区 `out/luts/`（构建产物，不在 git 里）里有 12 条自己用公开数学生成的 look，每条带
`.cube`（33³）+ 转好的 `NOVALUT.BIN` + 预览图；**全部只有离线验证，没有上机**。

| id | 一句话 |
|---|---|
| `kodak-2383` | 印片正片感：抬黑、压高光、暖中间调，轻微加饱和 |
| `fuji-3510` | 偏青绿的冷调印片：中间调微绿，高光偏青，饱和略降 |
| `bleach-bypass` | 漂白旁路：去饱和到 42% + 强 S 曲线，高对比、冷高光 |
| `teal-orange` | 电影感青橙：暗部压青，高光推橙，中对比，饱和 +18% |
| `warm-vintage` | 暖黄褪色：抬黑 5.5%、低对比、整体偏黄，饱和 85% |
| `cool-cinema` | 青蓝电影调：整体偏蓝，暗部加青，低饱和，轻抬黑 |
| `mono-high-contrast` | 黑白高对比：Rec.709 亮度 → 强 S 曲线，色度严格归零 |
| `mono-soft` | 黑白柔和：亮度去色 + 轻抬黑 + 轻 S，适合人像 |
| `lifted-fade` | 褪色胶片：抬黑 8%、极低对比、轻微青绿阴影，低饱和 |
| `punchy` | 浓郁直出：中高对比 + 饱和 138%，保留一点高光滚降 |
| `portra-400` | 柔和暖调人像：轻抬黑、低对比、肤色偏暖、阴影微绿 |
| `cross-process` | 交叉冲洗：青暗部 + 黄高光、高对比，饱和 125% |

![12 条 look 的离线预览（合成测试图，不是真机照片）](docs/lut-looks-preview.png)

> 这些 look 是本仓库自己写的数学（tone curve / 通道增益 / split tone / 饱和度），不是厂商量测
> 数据；名字只描述风格。出卡：`python tools/mk_lut_cards.py --all`（12 张卡，每张一条 look），
> 或 `--looks kodak-2383,mono-high-contrast`。

## 其他能力：NOVA 菜单移植（仍然有用，但不再是主角）

这个仓库最早是为了把 NOVA 菜单搬到 GX9 上（中文、864×480 满屏、上下选行、改值并持久化、8 键位、
OSDOFF、真写相机设置的一部分）。它现在仍然可用，也仍然有独立价值；下面这些数字是**菜单线的历史基线**，
按 2026-12-11 的真机证据分档。LUT 线的状态见上面。

### 现在能做什么

**这一节是菜单线的历史基线**：纯菜单载荷停在 **`navv19`**，按 **2026-12-11** 的真机证据分档；
**现在用的菜单在 `navv51` 里**（864 三列 + 十二格，键位见 [`docs/USAGE.md`](docs/USAGE.md) §4；
真机跑过的最新一版是 `navv50`）。
**只有 10 项算"已验证"**（逐项判据、载荷和日志在「[硬件验证里程碑](#硬件验证里程碑)」）；
离线断言全绿不等于真机通过。

- **已经在真机上成立**：卡加载 / 满屏 864 / 9 页翻页 / 8 键 / 选行·进子项·改值·退出 /
  `OSDOFF` 可逆 / SMP 跨核发布 / 帧完整不卡 / level-0 驱动固件菜单引擎 / **`0x0016` 真写 + 回读**。
- **还没上机**：页 0 白名单的其余 5 行、页 0 的 16 条未开放写路径、页 9 写（白名单 7 行）、
  `MUTEKEY=2`、UI 任务队列、`WHITELIST_STRICT=1`、`L1A2STEP`、NAND 备份。
  （实时 LUT 已在 2026-12-12 用 navv28 + 反相表上机；傍晚 navv34 又上了 Fn2 进菜单与 2–3 秒上屏，见上。）
- **navv19 本身也未上机**：站点收养、每次提交落盘、每 200 帧重写 final 都只有离线证据。
- **界面能按，不等于这一行有效果**：页 1–9 的翻页 / 选行 / 改值今天都按过，但每一行的副作用
  （写 `NOVAUI.CFG`、改显示）不在那 10 项里；逐行状态见
  [`docs/CAPABILITY-MATRIX.md`](docs/CAPABILITY-MATRIX.md)。

### 硬件验证里程碑

2026-12-11 是这条路线第一次把 navv10 之后的离线模型整轮搬上真机，也是**第一次真的改动相机设置**。
所有判据都来自当天的插卡日志；原始文件存档在 [`docs/hwlogs/`](docs/hwlogs/)（当天的 4 份），
汇总见 [`reports/hw-verified-2026-12-11.md`](reports/hw-verified-2026-12-11.md)。

#### 一、真机已验证（10 项；navv18 卡 + 探针 v3 / 设置读取卡）

| # | 能力 | 判据（日志字段） | 载荷 |
|---:|---|---|---|
| 1 | 卡加载 / 日志落盘 | `done=1 ovf=0 logfail=0`（`flushes=5`） | 探针 v3 |
| 2 | 屏幕满屏接管（864 宽） | `panelw=864 composed=1` | navv18 |
| 3 | 9 页菜单 + 左右翻页 | `page=0 pages=9 pagesw=13`（冷启动）/ `page=9 pages=13 pagesw=6`（`REAL=1`） | navv18 |
| 4 | 8 键位 | `keys=66` / `keys=25`，`keyreads=800` / `346`，`keybad=0`，6 个键掩码 | navv18 |
| 5 | 上下选行 / 进子项 / 改值 / 退出 | `edits=4`、`sel=6 fullsel=6` | navv18 |
| 6 | **OSDOFF**：菜单里无对焦网格，`Fn2` 后恢复（可逆） | `osdreq=1 osdoff=1` + 用户目视恢复 | navv18 |
| 7 | **SMP 跨核代码发布** | `smpcfg=1 smpbit=1 actlr=0x00006040 smpsync=6 smplock=6` | navv18 |
| 8 | 帧完整性 / 不卡 | `intact=99/99 repairs=0`，单次 `held_ms=62350`；用户目视不卡 | navv18 |
| 9 | **驱动固件菜单引擎（level-0）** | `rd k=0/1/2 … level=1 ok=1`，3/3（`level1=3 ok=3`） | navset |
| 10 | **真写设置 + 回读确认** | `p0wr=4`、`p0wrok=4`、`p0side=0`；见下面 Color Space 的 4 行 | navv18 `REAL=1` |

#### 二、页 0 模型在硬件上 100% 对上

| 项 | 离线模型 | 真机 |
|---|---|---|
| 页注册表 | 11 页，其中 `state=4` 的 6 页 | `0x00→0x05EB08E0`、`0x09→0x05EB23C0`、`0x01→0x05EB0670`、`0x02→0x05EB3610`、`0x15→0x05EB9660`、`0x03→0x05EB3358`，逐项一致 |
| 页 0 行数 | 32 行 | 32 行（`ui=Camera rows=32`） |
| `sub==0` 的行 | 9 行 | `0x02 0x32 0x55 0x46 0x7C 0x47 0x53 0x84 0x13`，完全相同 |
| 页 9 行数 | 22 行 | 22 行 |
| `0x0007` 行 state | 2（相机灰显） | `st=2` |
| 每行的值个数 `nv` | 我们之前没建模 | 真机给出全部 32 行的 `nv` |

> 表指针的离线表在 [`reports/l2-commit-2026-12-09.md`](reports/l2-commit-2026-12-09.md) §7 与
> [`reports/firmware-map-2026-12-09.md`](reports/firmware-map-2026-12-09.md) §页注册表；
> 真机逐项一致见 [`reports/hw-verified-2026-12-11.md`](reports/hw-verified-2026-12-11.md) §3。

#### 三、第一次真写：Color Space

```
p0wr id=0016 v=0000 back=0000 ok=1 side=0
p0wr id=0016 v=0000 back=0000 ok=1 side=0
p0wr id=0016 v=0001 back=0001 ok=1 side=0   ← 改成 AdobeRGB，固件回读 1
p0wr id=0016 v=0000 back=0000 ok=1 side=0   ← 改回 sRGB，固件回读 0
```

判据是两条同时成立：`back == 请求值`（固件写完回读一致，不是"假成功"）+ `side=0`
（660 B 设置块与镜像窗口双快照比对，没有动别的字段）。这次 4 次提交 4 次成功
（`p0wr=4`、`p0wrok=4`、`p0side=0`）；`p9chg=2 03EAF09C:01:00;0613B5B4:01:00;` 是这一行自己的 2 字节
（eep 与镜像各 1），不是侧写。

> 日志存档：`docs/hwlogs/` 里 2026-12-11 的 4 份（`probe3` / `navv18-coldboot` / `navv18-write-final` /
> `navv18-write-navw10`）。`navset` 那次 level-0 的原始日志没有归档，判据以
> `reports/hw-verified-2026-12-11.md` §1 第 9 项为准；两个真机的具体 bug 见「红队与自我纠错」#10 / #11。

### 载荷演进

```
novahold → navv2 → navv3 → navv4 → navv5 → navv6 → navv9 → navv10（页0真读写）
         → navv11（页9）→ navv12（UI任务队列）→ navv13（实时LUT）
         → navv14（全功能 + 三行回读修复 + 红队 P0/P1）
         → navv15（熔断+安全+身份闸门）→ navv16（原子熔断）→ navv17（熔断退役）
         → navv18（白名单门控写）→ navv19（站点收养 + 写日志加固）
         → navv20（LUT 回放分流）→ navv21（强度）→ navv22（退出）→ navv26（总卡）
         → navv28（LUT 直通）→ navv31（Fn2）→ navv32（槽位）→ navv33（合并）
         → navv34（Fn2 快采样，已上机）→ navv35（每趟换签名，未上机）
```

| 载荷 | 相对上一版新增 | 产物 |
|---|---|---|
| `novahold` | 英文基线：冻结上屏 + NOVA 界面（随后有中文版 `NOVAHOLD_ZH`） | `artifacts/GX9LDR_NOVAHOLD_ZH.BIN` 196,404 B / `7a5a43b3…` |
| `navv2` | 改值 + 持久化（`NOVAUI.CFG`） | 201,172 B / `32310fd3…` |
| `navv3` | 4 页 + 强调色 | 204,448 B / `d8b45b77…` |
| `navv4` | 6 页 / 28 行 / 121 值；`OSDOFF`；修掉改值态误翻页与首次落盘默认值 | 207,792 B / `c73e051c…` |
| `navv5` | `MUTEKEY=1`（整条按键发布入口静音） | 208,780 B / `aeba46c0…` |
| `navv6` | 9 页 / 47 行 / 147 值；语言行改只读；`GX9S` 自校验尾 + CRC32 | 211,008 B / `3deaf5a6…`（构建产物，未随仓库发布） |
| `navv7`（并行分支） | SMP 跨核 I-cache 广播 + `MUTEKEY=2` 选择性静音 | 213,496 B / `a279e128…` |
| `navv8`（并行分支） | 六项 UX 修复（`*` 预览标记、改值态可见、删假时钟/假键…） | 211,952 B / `e539a16c…` |
| `navv9` | **产品版**：navv7 的 SMP + navv8 的界面的合并 | 214,440 B / `1df755df…` |
| `navv10` | navv9 + 相机页 0 真读真写（`Camera` 页） | 221,448 B / `8a390f05…` |
| `navv11` | + 相机页 9 真读真写（17 读 / 16 写路径）；相机页 2/3 明确降级为只预览 | 229,840 B / `08d1b7c0…` |
| `navv12` | + UI 任务队列（`ui_wake` / `UIHOOK` / `UIQ`）：level-2 提交可排进相机自己的 UI 任务 | 232,736 B / `f575485f…` |
| `navv13` | + 实时 3D LUT：钩 `0x0403F31E` 单点，729 节点 → 2916 B section，flags `0x07`、mode 7 | 236,668 B / `d5100dfe…` |
| `navv14` | navv13 + 页 0 回读判据修复（`0x07`/`0x36`/`0x7C`）+ `0x1A` 单调闸门 + 红队 P0/P1 处置（664 B 侧写审计、abort 变致命、像素守卫重试） | 238,820 B / `146fdc99…` |
| `navv15` | + 熔断 + 安全模式 + 身份闸门（IDGATE）：装前先核站点字 | 240,860 B / `ce622620…` |
| `navv16` | 原子熔断（双槽 + 账本） | 243,692 B / `95ff1a5f…` |
| `navv17` | **熔断退役**：这块 FAT 没有 fsync/rename，跨开机熔断做不可靠；改成纯 RAM 的迟到帧守卫 + 物理恢复（拔卡/删 BIN） | 239,712 B / `a559b7df…` |
| `navv18` | + **写入门控**：38 条实测写路径只开放 13 条白名单（页 0 六条 / 页 9 七条；`WHITELIST_STRICT=1` 时 12 条），非白名单按 SET 不调 dispatcher，侧写双保险 | 243,332 B / `effaaf29…` |
| `navv19` | navv18 + **站点收养**（上次没退出留下的自己的钩子字不再 REFUSE，改为收养 `cleaned=1`）+ **写日志加固**（每次提交返回前落盘一次、每 200 帧重写 final、成功 toast `Wrote OK`） | **243,680 B / `c737e1bd…`**（**navv19 未上机**） |

> `navv7` / `navv8` 是 navv6 上的两条并行分支，不是 navv6 的直接替代；navv9 把两者合在一起。
> `navsub` 是独立实验载荷（9,712 B / `88cbc4d0…`，202 条断言），验证“合成 `sub` 值表能否让
> `0x7C` 过 level-2 闸门”，**不在上面的产品链里**。
>
> **LUT 时代（navv20–navv35）不逐版本列表**：逐版报告见 `reports/navv20-2026-12-11.md` …
> `reports/navv35-2026-12-12.md`。三条并行的线，别混用：
> **navv34**（270,824 B / `ac918b7d…`，navv31 + Fn2 5 ms 快采样）**上过机**；
> **navv35**（271,364 B / `7856a7c0…`，navv31 + 每趟开机换签名）只有离线证据；
> **navv33**（271,920 B / `9d098472…`，navv32 的 8 槽位 + navv31 的 Fn2 + navv28 直通）也只有离线证据。
> 真机 LUT 结论来自 **navv28**（268,616 B / `3d3e56aa…`，取景 + JPEG 双端）与 **navv34**（Fn2 进菜单）。

### 它是怎么工作的

```
SD 卡                     闪存（一次性刷）                       RAM
┌──────────────┐   ┌─────────────────────────────┐   ┌────────────────────┐
│ GX9LDR.BIN   │   │ 0x0407D030 原: bl 0x0407C8EE │   │ 0x00A13000 载荷     │
│ (NOVA + 菜单)│   │            改: bl 0x03E9F000 │   │                    │
└──────────────┘   │ 0x03E9F000  152 B stub:     │   │                    │
                   │  fs_open→fs_read→校验魔数    │   │                    │
                   │  →清缓存→blx 载荷           │   │                    │
                   └─────────────────────────────┘   └────────────────────┘
                                  ↑ 卡插入时由固件自己的 loader 回调触发
```

1. **一次性**：刷一个自建固件包，只把 `0x0407D030` 的一条 `bl` 改成指向我们 152 B 的 stub。
   整包相对官方 Ver.1.5 只差 **4 处 / 189 B**，但其中**语义改动只有 5 B**——4 B 的 `bl` 加 1 B 版本字；
   另外 184 B 写在官方本来就是全 `FF` 的空洞里，没有覆盖任何原有字节。
   回滚就是在卡上放官方 1.51 刷回去（固件侧的版本门已静态证明是空转的）。
2. **每次插卡**：卡挂载回调进 stub → 读 `GX9LDR.BIN` → 校验 `GXLD` 魔数 → 载荷入口先过
   `GX9S` 40 B 自校验尾（长度 / ABI / 固件版本 / CRC32）→ 清缓存 → 跳进载荷。
   任何一步失败都**尾调用原函数**，相机行为与官方一致。
3. **显示接管**：载荷钩住 EGL 交换漏斗 `0x0480A442`，冻结上屏、按自己的内容合成，
   并写回调用者的 `*out`（索引语义保持）。退出时写回原 4 字节 + 清 I-cache。
4. **菜单**：navv9 的 9 页 / 47 行 / 147 值；navv10 把相机页 0 作为 `Camera` 页加进来；navv11 再追加
   相机页 9（真读写）和相机页 2/3（只预览）。读：`p_peek16/8/32(mirror+off)`；写：填 `G_BLOCK`
   （`0x0613B0E0`）→ `p_call(0x04270043)` `level=2` → 固件自己的 case 体 → **回读同一个字段**校验。
   **没有一处直接写字段**：位域由固件的 `bfi` 读-改-写；但“邻位一位不动”不是 6/6 都验过
   （`0x8D` 写 bit26 会把整字改成 `eep_fix` 的值，见 redteam 位域审计）。写失败就显示回读的真值，
   不假装成功。`0x1A` ISO Limit 有**单调闸门**：单发按设计不写；`L1A2STEP=1` 时先单字节 poke
   `0x0613B717=0x2B` 再提交，两份副本都回读一致才算成功。
   **navv18 起加了一道写入门控**：38 条实测写路径只有白名单 13 条（页 0 六条 + 页 9 七条）会走到
   dispatcher；其余行按 SET **不写 `G_BLOCK`、不调 dispatcher**，日志记
   `ok=0 why=notwhitelisted class=<blacklist|waitbench|unproven|preview>`，菜单在值后面标 `*` 并用
   help 说明原因。白名单行的每次提交仍跑 navv14 的 664 B 侧写审计，越界就立刻用原值回滚。
5. **提交证据不再等 Fn2**（navv19）：`p0_commit()` / `p9_commit()` 无论成功、白名单拒绝、侧写回滚、
   range/gate 还是 UI 任务超时，**返回前恰好落盘一次**写日志；成功 toast `Wrote OK`；每 200 个被抑制的
   exchange 重写一次 `NOVAHOLD.LOG` 的 `when=final` 汇总。这让"没按 Fn2 就关机"不再等于"日志全丢"。
6. **按键静音**（`MUTEKEY`）：`0` 关；`1` 把按键发布入口 `0x041B4EE4` 改成 `movs r0,#1; bx lr`
   （相机不再在每次按键时停帧）；`2` 选择性——只吞 ↑↓←→/SET/BACK，保留快门、AE-LOCK、电源。
7. **关叠层**（`OSDOFF=1`）：清 LCD 可见性字的 `v[8]`（`+0x1CC` bit0）。`v[7]` 是我们自己的帧，
   **碰它必黑屏**。
8. **实时 LUT**（navv13/14）：钩 `0x0403F31E` 这一条 `bl` 调用点（**不钩函数入口**），把 729 个节点
   按 NOVA 的 8 子格序打包成 **2916 B**，写进 GX9 的 LUT section（`image+0x14E4`），flags `0x07`、
   mode 7；`LUTHOOK=1` 时每次固件 push 都 relay 到固件自己的 `0x0403E990`。`LUTPROBE=1 LUTHOOK=0` 是零写探针。
9. **UI 任务队列**（navv12/14）：`UIHOOK=1 UIQ=1` 时页 0/9 的 level-2 提交排进相机自己的 UI 任务，
   用 `ui_wake` 投 `{0xC1,0xE8,0xE8004,0,0}`（固件 `0x03F6D638` 合成的块），1500 ms 超时失败；
   失败显示回读真值，不假装成功。
10. **所有代码写都走 SMP 门**（navv7 起）：`IRQ_LOCK → 写 → 跨核 I-cache 广播`（19 条指令），
    不再假设“另一个核没在执行这段”。

> **基线固件**：官方 **Ver.1.5**（2020-07-21），下载包 `GX9__V15.zip` 100,196,752 B，
> 解出的 `GX9__V15.bin` 102,538,240 B，sha256 `c08354c9…b801`；
> 头部版本字 `0x0151`（BCD，读作 1.5.1，社区也常说 “1.51”）。本项目所有改动都相对这个镜像。

### 放到相机上

> **这一节是菜单线（navv19）的历史做法。** 现在要试实时 LUT，直接看上面的
> 「实时 LUT 怎么用」。

> **第一次上机：先跑零写卡，再跑写卡：**
> `GX9卡-探针v3-安全` → `GX9卡-设置读取` → `GX9卡-navv19-零写` → `GX9卡-navv19-写-最小`。
> 前三张只读/零写，最后一张才可能改相机（也只写 RAM）。为什么是这个顺序、每张看哪几行日志，
> 见下一节「一次飞行能验证什么」。

1. 构建：`sh port/gx9/navv19/build_navv19.sh`，得到 `out/GX9LDR_NAVV19.BIN`
   （243,680 B，921 条断言全过）。改名为 `GX9LDR.BIN`，连同 `out/NOVALANG_NAVV19.BIN`
   （75,008 B，改名为 `NOVALANG.BIN`）和一份 `NOVAHOLD.CFG` 放到卡根。
   两张成品卡也可以直接用 `python port/gx9/navv19/mk_cards_navv19.py --force` 生成
   （`GX9卡-navv19-写-最小` / `GX9卡-navv19-零写`）。
2. 相机开机 → 插卡 → 约 5–8 秒后屏幕换成 NOVA 菜单。
   （冷启动第一次开机可能不加载，见「已知限制」；**热插或二次开机更稳**。）
3. **↑/↓** 选行，**MENU/SET** 进编辑、再按一次确认，**Fn2** / **AF-AE LOCK** 退出，**←/→** 翻页。
4. **退出用 Fn2**：释放钩子并写 final 日志；navv19 起即使不按，也每 200 帧重写一次 final。
   **关机不会卸载载荷** —— GX9 的电源开关是软开关，RAM 保留到拔电池；所以看完菜单先按 Fn2，
   别直接关机。要彻底清空：拔电池 ≥2 分钟。

> CFG 必须 **≤511 字节**（`p_file_read` 只读 `sizeof cfgbuf - 1`；超出会被截断），文件名用 8.3。各载荷的 CFG 文件名不同
> （`NOVAHOLD.CFG` / `NAVSET.CFG`），**不要改名**。`OSDOFF` / `MUTEKEY` / `UIHOOK` / `UIQ` /
> `LUTHOOK` / `LUTPROBE` / `L1A2STEP` 默认都是 0；要试就一次只开一个。`REAL` / `P9REAL` 默认 1，
> 但 navv19 的两张成品卡只开已验证的 `OSDOFF=1`，LUT / 静音 / 页 9 / UI 队列全 0；
> 写卡额外开 `REAL=1`，零写卡 `REAL=0`。
>
> **同一个开机里不要换版本**：先跑过 navv13+ 再插更早的卡，旧版会在主钩子 install 处
> fail-closed `REFUSE`（不写任何字节）。换版本先按 Fn2，再**拔电池 ≥2 分钟**（关机不清 RAM）。

### 一次飞行能验证什么

“一次飞行”= 插一张卡、按几步、取卡把日志拷回来。分工是固定的：**前几张只读/零写，回答“这台机器
现在是什么样”；最后一张才回答“我们真的能改它吗”。**

| 顺序 | 卡（载荷） | 它验证什么 | 判据（日志 / 屏幕） |
|---|---|---|---|
| ① | `GX9卡-探针v3-安全`（navprobe3，`MYMENU=0`） | 机器是干净的：四个补丁站点都是原值，My Menu 列表全空，页 0 行表和“固件会重建 My Menu”的调用边都在 | `presitcode=…:0` ×4；`mylist=FFFF/…(23)`；`mybuild=… ok=1`；`done=1 ovf=0 logfail=0` |
| ② | `GX9卡-设置读取`（navset，`L2SET=0`） | 固件自己的 level-0 读通道能被接住；页 0 行表形状对 | `rdsum n=3 level1=3 valnz=0 ok=3`；`row i=0 id=000C st=4 ty=1 sub=05EB0E98 nv=4`；没有 `l2write`，`done=1 l2set=0` |
| ③ | `GX9卡-navv19-零写`（`REAL=0`，其余全 0） | 载荷能装、能上屏、能翻页，而且**一个字节都不写**（`REAL=0` 与 navv18 的零写逐字节等价，再往上是 navv17） | `verdict=HOOKED…`；日志里**没有 `real=` / `wl=` 字段**；卡上不出现 `NAVW10.LOG`；`done=1 ovf=0 logfail=0` |
| ④ | `GX9卡-navv19-写-最小`（`REAL=1`，`P9REAL=0`，`LUTHOOK=0`，`MUTEKEY=0`，`OSDOFF=1`） | 页 0 真读 + **白名单真写 + 回读**；`OSDOFF` 可逆；SMP；侧写审计 | `p0rd n=24 map=22 unk=2 none=8`；Color Space → SET → 选到 AdobeRGB（`v=0001`）→ SET：`p0wr id=0016 v=0001 back=0001 ok=1 side=0`；`p0wr=4`、`p0wrok=4`、`p0side=0`；`p9chg=2` 是该行自己的 2 字节 |
| ⑤（可选） | `GX9卡-navv14-LUT探针`（`LUTPROBE=1 LUTHOOK=0 UIHOOK=0 UIQ=0`） | 只装 LUT 站点检查、不改画面；**只有要试 LUT 的人才需要**，而且它是 LUT 的第一张卡 | 探针只读；`LUT On/Off` 可进改值态但不装钩；判据见卡内 `怎么用.txt` 与 `reports/navv13-2026-12-09.md` §5 |

> ③ 的“0 dispatcher / 没有 `wl=`”来自 navv19 报告 §3 的 unicorn 卡校验；真机上自己核对 `done=1`
> 和卡上有没有 `NAVW10.LOG`。

**① 探针v3-安全（只读）**

- 不接管屏幕、不钩任何函数、不写一个字节；插卡后约 5–6 秒跑完，屏幕保持原样。
- 四样东西：补丁站点 `presitcode` 必须全是 `0`；`mylist` 23 项全是 `FFFF`；`p15` 是 23 个槽 + 活行
  `F7 00 04 01`；`mybuild=0413E9D2:0120F9F77AFE … ok=1`。
- 判据不对的含义：`presitcode` 有 `1` 说明**上一趟的补丁字活过了断电**（不该发生，先别飞第二张）；
  有 `2` 说明固件不是我们分析的那版。`mybuild ok=0` 说明“写 2 字节让固件自己拷行”的模型要重查。
- 日志用 `python port/gx9/navprobe3/parse_dump.py NOVAHOLD.LOG` 解析。

**② 设置读取（只读）**

- 用固件自己的 level-0 通道读三次，**一次 level-1 / level-2 都不调**，也不接管屏幕。
- 判据：三次读都以 `level=1` 收尾（`rdsum n=3 level1=3`），行表 32 行 + `0xFFFF` 终止，
  第 0 行是 `0C 00 04 01 98 0E EB 05`。
- **`val=0000` 是预期，不是失败**：level-0 写的是 `G_ITEM`（选中行），不是 `G_VAL`。
  `item_after=000C` 才是“读通了”的结构性证据。
- 如果三条读没有以 `level=1` 收尾：先看 `SETTLE`（默认 3000 ms）是不是太短、相机是不是在
  日志写完前重启了；日志是分步落盘的，重启前的部分还在卡上。
- 这一张证明的是“固件的读路径认我们”；它不证明写。

**③ navv19-零写（零写）**

- 同一份 navv19 BIN 只把 `REAL=0`：页 10 不加载，`p0_*` 第一行就 return，帧 / 日志 / 站点与 navv18 的
  零写逐字节等价（`test_navv19_equiv.py` 75 checks；navv18 的 `REAL=0` 又与 navv17 等价）。
- 判据：`verdict=HOOKED`（正常退出时 `HOOKED-THEN-RELEASED`）；日志里没有 `real=1` / `wl=` 段；
  卡上不出现 `NAVW10.LOG`；`done=1 ovf=0 logfail=0`。
- 如果这张卡都黑屏 / 重启：不要插写卡，先按 `reports/recovery.md` 处理。

**④ navv19-写-最小（唯一会改相机的一张，且只写 RAM）**

- 先看 `p0rd n=24 map=22 unk=2 none=8`：24 行读到真值，22 行能对上值（`0x001A` 的 `0x08` 显示
  AUTO 并计入 `map`），2 行只能显示 `?`（`0x0002` / `0x007C` 两个 GATE），8 行本来就没有字段。
- 再试一行写：光标停 **Color Space** → SET → ↓（sRGB→AdobeRGB）→ SET。屏幕应显示 AdobeRGB；
  日志出现 `p0wr id=0016 v=0001 back=0001 ok=1 side=0`；再改回 sRGB，得到 `v=0000` 的第二条。
  **navv18 起只有白名单 6 行能提交**：`0x0016 0x0029 0x0018 0x0090 0x0017 0x007E`。按别的行
  （例如老文档里的 `Aspect Ratio` `0x000C`）会显示“未开放”并记
  `ok=0 why=notwhitelisted class=…`——这是设计，不是 bug。
- 失败长这样：`p0wr … ok=0 why=back`，屏幕回到**回读到的真值**，提示条写“未生效”。这不是 bug，
  是设计——写不进去的行本来就该这样显示。
- **664 B 侧写审计**：每次 `p0_call` / `p9_call` 前后各快照 `0x03EAF000..+0x664` 与它的 RAM 镜像
  `0x0613B518..+0x664`；日志 `p9side=<计数> <地址:旧:新;…>`（最多列 16 项），以及 `p0x=` / `p9x=`
  表示“本页还有几行也被改了”。非 0 时屏幕提示 **“Other rows changed: reboot”**——只有拔电池才能
  复原 RAM 镜像（关机不清 RAM）。今天 `0x0016` 的提交 `side=0`。
- 同一趟还能看：翻到相机页 2/3/9 不黑屏不重启；按方向键时对焦点网格消失（`OSDOFF=1`）；
  日志里有 `smpsync=` / `smpbit=` / `seal=0`。**按键不卡要靠 `MUTEKEY=2`**，写-最小卡没开它，
  这一趟不验。

**一次飞行不能证明什么**

- 不能证明**白名单里其余 12 行**（页 0 另 5 行 + 页 9 7 行）在真机上也会成功——到 2026-12-11 只按过 `0x0016`。
- 不能证明页 0 那 16 条没开放的写路径真的写不进去：它们是**不开放**，不是被证伪。
- 不能证明 level-1 的屏幕交接时序安全（相机原生界面是否马上可见、释放冻结帧是否安全）。
- 不能证明 SMP 广播在真机双核下真的让另一个核失效——今天的 `smpbit=1 actlr=0x00006040 smpsync=6`
  只证明我们按设计发布了。
- 不能证明“关机后设置回到原样”：**关机不清 RAM**（软开关），载荷跨关机存活到拔电池；固件是否把
  设置块自行落盘**未验证**。
- 不能证明任意 look 的颜色在真机上都正确：2026-12-12 只验证了反相测试表；12 条 look、强度档、
  槽位切换都只有离线证据（见上）。

### 仓库结构

```
port/gx9/            载荷与工具（C + ARM 汇编 + Python 测试）
  novahold/          英文菜单载荷（基线）
  navv2/ … navv5/    改值+持久化 / 多页+强调色 / 6 页+OSDOFF / 按键静音
  navv6/ navv7/ navv8/  9 页菜单+自校验 / SMP+选择性静音 / UX 修复
  navv9/             产品版（navv7 的 SMP + navv8 的界面）
  navv10/            相机页 0 真读真写（生成式字段表 + 466 条断言）
  navv11/            相机页 9 真读真写 + 相机页 2/3 降级（636 条新增断言）
  navv12/            UI 任务队列（571 条新增断言）
  navv13/            实时 3D LUT（493 条断言；packer 与 NOVA 逐字节对拍）
  navv14/            navv13 + 页 0 回读修复 + 红队 P0/P1（702 条断言）
  navv15/            熔断 + 安全模式 + 身份闸门（862 条自有断言）
  navv16/            原子熔断（双槽 + 账本）
  navv17/            熔断退役（纯 RAM 迟到帧守卫 + 物理恢复）
  navv18/            白名单门控写（13 条开放；668 条既有断言）
  navv19/            navv18 + 站点收养 + 写日志加固（921 条断言）
  navv20/ … navv33/  LUT 线：回放分流 / 强度 / 退出 / 总卡 / 直通 / 槽位 / 合并（详见 reports/）
  navsub/            合成 sub 值表实验（202 条断言，非产品链）
  navprobe*/ navset/ 只读探针 / level-2 设置读写判决载荷
  nandbak/           出厂分区只读备份
  hookdraw/          诊断载荷（冻结 / 损坏定位 / 按键捕获）
  navlib/            菜单库（值存储、页面定义）
  nova_ui/           NOVA 界面移植 + 中文语言包
  cjk/               语言包打包器（mklang.py）
tools/               载荷与卡工具：.cube→NOVALUT 转换器、出卡、LUT 库验证
kit/                 固件容器工具（解密 / 重建 / 调用者扫描）+ 载荷封尾
tests/               跨模块测试（卡包端到端、文档数字一致性）
reports/             技术报告（固件地图、L2 提交、页 0/9 映射、红队、救回手册…）
docs/                文档索引 + 能力矩阵 + 质量方法（`docs/QUALITY.md`）+ **使用手册 `docs/USAGE.md`**
docs/hwlogs/         真机原始日志（2026-12-11 的 4 份 + 2026-12-12 LUT 的 1 份）
docs/lut_on_1*.png   2026-12-12 真机 LUT 证据照片（带 LUT / 再反相）
docs/lut-looks-preview.png  12 条 look 的离线预览（合成测试图）
artifacts/           已发布的载荷 + 语言包 + 示例 CFG
verify_all.sh        一条命令跑全部门禁
```

`docs/CAPABILITY-MATRIX.md` 不是手写的：`python docs/gen_capability.py` 从
`out/page0-map/items.json`、`port/gx9/navv10/README.md`、`nav_pages_v8.c`、
`port/gx9/navv19/whitelist.c` 生成，六个来源（含 `artifacts/GX9LDR_NAVV19.BIN` 与 navv19 报告的
尺寸/哈希/断言数、`docs/hwlogs/` 的真机写日志、navv18 报告的 13/3/7/2/13 分类）交叉核对不过就拒绝出文件。
它需要工作区里的 `out/page0-map/items.json`（仓库副本不含 `out/`）。

### 构建与验证

依赖：clang（ARM 目标）、Python 3、`unicorn` / `capstone`（纯离线断言）。

```sh
sh verify_all.sh                                    # 48 道门禁（46 项期望 PASS + 2 项 KNOWN）
sh port/gx9/navv34/build_navv34.sh                  # LUT 线 · 已上机（802 条自有 + 父套件 2,677 条）
sh port/gx9/navv33/build_navv33.sh                  # LUT 线 · 8 槽位（1,274+41 条自有 + 20 个父套件 2,608 条；未上机）
sh port/gx9/navv19/build_navv19.sh                  # 菜单线 navv19（921 条断言）
python tools/cube2novalut.py --selftest             # LUT 转换器 35 条
python docs/gen_capability.py --check               # 能力矩阵与来源一致（需工作区 out/）
```

当前：**48 道门禁**（35 道构建 + 11 道独立测试 + 2 道台账/回归；其中 `todo_gate` 与 `run_checks`
按设计以退出码 1 记 KNOWN）。navv12 新增 571 条、navv13 合计 493 条、navv14 自有 702 条、
navv19 五套 921 条、navsub 202 条、navv33 自有 1,274+41 条并有 20 个父套件 2,608 条。所有数字都能
在对应 `build_*.sh` 的输出和 `reports/` 里找到；`verify_all.sh` 现在是 **48 个 `run`**。

### 安全设计

- **只写 RAM**：载荷没有任何 flash 写入路径；`0x70` 写命令与 `0x40000000` 地址是红线。
- **失败必返回**：loader stub 三条失败分支全部落到同一出口，尾调用原函数；载荷自校验失败也直接返回。
- **改动可对账**：闪存只差 189 B / 4 处，其中只有 5 B 改语义，有逐字节 diff 报告可核对。
- **静音只动 4 字节**：`MUTEKEY=1/2` 只写按键入口那 4 个字节，站点不是预期字节（换了固件版本）
  就一个字节都不写；退出时只恢复自己的那 4 字节。
- **真写失败就说实话**：写完必回读；回读不等于请求值就显示回读的真值 +“未生效”，不重试、不假装。
- **侧写看得见**：每次固件调用前后快照 2×664 B 设置块，静默改动的字节进日志；别的行变了会在
  屏幕上提示重启（navv14）。
- **测试不吞异常**：navv14 起 `Fw.run()` 遇到 `UcError` 直接 abort 整个套件，不再把异常当返回值。
- **校验不过就放行**：显示钩子在几何/字节校验失败时立即放行，不当场“猜”。
- **写入门控**（navv18）：38 条实测写路径只开放 13 条白名单（页 0 六条 + 页 9 七条）；其余行按 SET
  一个字节都不提交，日志写清 `class`，不做“试一下看看”。
- **提交即落盘**（navv19）：每次提交返回前恰好写一次写日志，每 200 帧重写 `when=final`；不按 Fn2
  也不会把“写了什么”丢掉。
- **可卸载**：刷回官方固件包即清除全部改动（`reports/recovery.md` §4）。

### 我们与另一条技术路线的关系

同一台机器上还有一条独立路线 [`FuchaZ/gx9-firmware-lab`](https://github.com/FuchaZ/gx9-firmware-lab)
（热插卡 + 自建签名链），我们走卡载荷；两边的地址和字节结论交叉核对过，没有冲突。

- **借用**（都自己复核过）：① 把按键发布者入口 `0x041B4EE4` 改成 `movs r0,#1; bx lr`，相机就
  收不到键——这就是 navv5/navv9 的 `MUTEKEY`（`verify_sites.py` 22/22 PASS）；② AVIO 输出路径与
  结构确实存在。
- **纠正**（旧说法已撤回）：不要替换函数入口（这是通用风险，需要重放序言；不是“他们毁机的根因”）；
  LUT 槽是否激活要看 `avio+0x138` / channel，不是 `table[0]==0` 的通用门。
- **LUT packer 对拍**：我们的 packer 与 `repo/developer/src/lut3d.c` 的 `lut3d_pack()` **逐字节相同**
  （6 组表 × 2916 B），验证方式是**跨 packer 对拍**——同一张 729×3 源表分别喂给两家 packer、
  比 2916 B 输出，而不是拿打包后的 729×4 去比打包前的 729×3。
- **727/729 撤回**：旧说法“第三方轴主序 727/729 个节点不同”是**比错了阶段**（打包后 vs 打包前）。
  对方 `cube2novaluts.py` 的源序与 NOVA `cube.c:87` 的 `node_rgb()` 一致（`(iy*9+icb)*9+icr`）；
  我们已在公开 issue 更正，`test_lut3d_pack.py` 里的稻草人断言也已删除。
- **详情**：[`reports/fuchaz-latest-2026-12-09.md`](reports/fuchaz-latest-2026-12-09.md)、
  [`reports/navv13-2026-12-09.md`](reports/navv13-2026-12-09.md) §2、
  [`reports/reply6-to-them-2026-12-09.md`](reports/reply6-to-them-2026-12-09.md)。
  `reports/adopt-or-avoid-2026-12-09.md` 里旧的“规避”两条已撤回，仅作历史。

## ⚠️ 已知限制（务必先读）

这个项目现在的主线是**实时 LUT**，菜单移植是第二能力。真话表见
[`docs/CAPABILITY-MATRIX.md`](docs/CAPABILITY-MATRIX.md)（菜单每一行能不能真读、真写都列着）；
LUT 的真话见上面「真机验证到了什么」和下面这几行。

| 项 | 真实行为 |
|---|---|
| **LUT 的真机证据从反相表起步，现在包含一条真 look** | ✅ 2026-12-12：navv28 证到“取景 + JPEG 双端”（反相表）；navv34 证到“直通下点 Fn2 进菜单、2–3 秒上屏、干净退出”；navv36 证到“柯达 2383 与 R↔B 互换表也能上屏、换表即换 look”，**20:33 又证到青橙真 look 取景 + 照片双端成立**。✅ 2026-12-13 navv45 **第一次 `when=install` 成功**、青橙再次上屏（`luton=1 lutf=2 apbl=2 awaylutsrc=2`），但**约 1 秒后复位**（KI-06）。**❌ 但 look 的颜色准确性（除目视）、8 槽位切换、在菜单里改 `LUTSTR`、回放分流、RAW 都只有离线证据**（柯达表平均偏差仅 3.2/255，肉眼“看起来没变”不能当反证） |
| **冷启动第一次开机不保证加载** | ⚠️ 装/换电池后第一次开机，loader 在文件系统就绪前读卡；短读/坏块会让 `GX9S` 自检**静默返回**（`entry()` 唯一不写日志的提前返回）—— 卡上 0 字节日志、画面不变（2026-12-12 早上 navv28 首次插卡，[`reports/away-install-bug-2026-12-12.md`](reports/away-install-bug-2026-12-12.md) §1.1、[`reports/lut-boot-timing-2026-12-12.md`](reports/lut-boot-timing-2026-12-12.md) §4 M1）。**绕法**：二次开机（不拔电池）或热插卡（「实时 LUT 怎么用」第 0 节）。navv35 用“每趟开机换签名”从固件门闸侧修，🧪 离线、**未上机**。**2026-12-13 读上游源码后的修正（B）**：GX80 的做法是卡插入后先 **4000 ms 静默**（`CARD_SETTLE_MS`，`fw.c:102`）再碰文件系统，"重试"靠**每次 mount 都再进一次**而不是循环；我们的 loader stub 没有这道等待 ⇒ **"插卡后第一次开机不加载"很可能是没等够 4 秒**。12-12 晚 Windows 报的 `Full Repair Needed` 是**另一条独立风险**（相机挂载会卡死）；机内格式化、电脑侧 Healthy 之后**仍然**复现首启不加载（第 5 次）⇒ 坏文件系统**不是**这条的根因。**先机内格式化**（卡卫生），再按 4 s 等待 / 二次开机 / 热插判断 |
| **Fn2 短按采样不够稳** | ⚠️ 直通时相机自己的 UI 也读同一个键字，一次约 100 ms 的点按可能正好落在我们两次采样之间（该卡 ≈43 ms/帧、≈23 Hz）而**整次丢失**：2026-12-12 下午 navv31 卡上按了两次 Fn2 都没进菜单（`suppressed=0`，[`reports/navv34-2026-12-12.md`](reports/navv34-2026-12-12.md) §2.1 / §2.4）。navv34 加 5 ms 快采样任务后真机已能进（`awaytap=1`），但**只按出过一次、样本不够**。**2026-12-12 晚更正**：navv36 两趟真机里采样任务**一次都没跑**（`awaykptask=1/235`、`awayktlive=0`、`awaypoll=0`），所以快采样仍等于没生效，进菜单实际靠每帧一次的旧路径。**2026-12-13 定位到直接原因（A，navv40 那趟日志 `out/hwlog-2026-12-12-navv40-film.log`）**：我们的 `away_kp_press` 是**一个 latch，不是队列**；那趟 84 次交换 / 15.455 s（≈184 ms/次），两次点按挤在两次交换之间就只剩一个事件 —— 这就是"连按几次才翻页"。上游 GX80 的正解：**32 深环形队列 + 只认 0→1 沿 + 菜单期间把 `ks[0]/ks[1]` 清整字 + 短按 replay 8 个扫描周期**（`repo` 的 `fw.c`）；navv42（在建）的源码已按这个形状实现（离线，**真机未验**）。临时绕法：按慢一点、按住再松，或用方向键长按 |
| **`navv40` 的 LUT 回归（已定位，待真机）** | ⚠️ navv40 真机：胶卷选择器界面成立（`ui=Film rows=12`），但 **`apbl=0`**、画面不变色。根因（A）：卡上 `NOVAHOLD.CFG` **616 B** 超过旧读缓冲 **511 B**，`AWAY=1` 落在截断点之后被丢掉 ⇒ 整趟按 `AWAY=0` 跑、安装期 arm 没进。navv41 已修（缓冲 2048 B、超限打 `cfgtrunc=1`、arm 门 `AWAY\|LUTARM`、三档表回落、`HOLDMAX`），**离线 1104 条断言、真机未跑**。临时绕法：先用 navv36 卡；或把 CFG 删到 <511 B（保证 `AWAY=1` 在前 511 B 内） |
| **OSD 全关的代价** | ⚠️ 决定改回**整会话 `OSDOFF=1`**（上游 NOVA 在接管屏幕期间整段关相机叠层；队友 FuchaZ 在 GX9 上用整会话 `OSDOFF=1`，真机记录 `osd0=0x10001C40→0x10001C41`）：相机自己的**电池 / 快门 / 对焦框 / 水平仪 / 直方图**全部不显示（用户已同意）。**AWAY 直通 + `OSDOFF=1` 的旧卡走 `osdskip=1`，等于一次都没装过**；**我们自己的整会话卡还没上机**。若只想菜单里关，用 navv38 的 `OSDMENU=1`（菜单级）或 `OSDOFF=0` 回退。不要把"取景里没有相机图标"当故障 |
| **卡文件系统（exFAT）** | ⚠️ Windows 报 `OperationalStatus: Full Repair Needed` 的卡，相机挂载会**卡死**（写卡符号常转、画面冻结，拔电池恢复）。**标准处理：机内格式化**（松下官方也要求"PC 上格式化过的卡要在相机里重格"）；**拔卡前必须"安全弹出"**。这不是首启不加载的根因（格式化后仍复现），但会让每一次实验的变量不受控 |
| **菜单持有上限（旧 60 s）** | ✅ 旧版自加的 **60 s 自动退出已删**：上游 NOVA **没有 idle 计时器**（`menu.c`），只有一个 1.5 s 心跳看门狗；navv41 改 `HOLDMAX`（默认 1,800,000 ms = 30 min）作为 `HOLD=` 的上限。真机未验；旧卡上仍会按各自 CFG 的 `HOLD` 释放 |
| **崩溃 → 自动重启循环：必须同时拔电池和卡** | ⚠️ 反复重启会反复给 IBIS（防抖）上电，伴随**咔哒声/闷响**。另一条路线的 README（`Mujito123/NAJMAH-GX9`）明确警告：这种循环要**电池和 SD 一起拔**，否则可能损坏 IBIS 硬件。**这是对手的自述、没有实例（⚠️ C 级），但代价太高，按最坏情况处理**：先拔电池断电，再取卡；下次上电前两样都必须是空的。详见 [`docs/USAGE.md`](docs/USAGE.md) §11。**2026-12-13 补**：我们自己的 boot loop 有两条根因 —— 装完 ≈1 s 复位（KI-06：任务与 `entry()` 共用无锁文件流）与**上一趟残留打死下一次开机**（KI-07：navv47 开机守卫离线修好）；"熔断"以前从来没拦住（KI-08：计数器在 `program` 段内被重写） |
| **9³ = 729 节点是硬件上限，不是"我们没做 17³"** | ⚠️ 33³ `.cube` 必须重采样到 9³（每轴保留 9/33 = 27% 采样），强 look 的中间过渡会比 33³ 粗；**这是硬件上限**：上传器 `0x0403E828` 只有 8 条立即数（和 = 729）、`0x04046828` 每段钳死 500 B = 125 节点 = `⌈9/2⌉³`、bank 只有 3 个寄存器且没有维度字段 ⇒ **17³ / 33³ 走不通**（推导与分级见 [`docs/LUT-PIPELINE.md`](docs/LUT-PIPELINE.md) §5.7；"硅片里有没有未启用的更大配置"仍是 C，没证伪）。**能做的不是变宽，是改"729 个节点怎么算"**：最小二乘拟合（`--fit`）48 条 look 平均 **41.75 → 43.10 dB（+1.35）**、最大 +5.22；门禁 `psnr9_fit ≥ 24 dB`（S-Log3 19.90 dB 被标红）。**全部离线数值，不是本机收益** |
| **RAW 不带 LUT** | ⚠️ GX9 未做 RAW 实拍。同代松下 Real Time LUT（S9/S5II 这一代）的官方语义是“LUT 不能用于 RAW；RAW 时只作用于取景和回放缩略图”（S5II 手册；见 `reports/other-bodies-lut-2026-12-12.md`）。预期 GX9 同样 RAW 不带，**未证** |
| **回放不二次上色** | 🧪 离线：navv20 按调用者 LR 分流，回放路径（`LR=0x0403E07A`）把 section 的 flags/value/mode 清回 0，节点不写；下一次取景 apply 再写回。**真机未验** |
| **强 look 的色彩正确性** | ⚠️ 反相表是数学上可判的探针；它不证明任意 look 在真机上的肤色/高光/色域边界都符合预览。预览用的是从 `lut3d.h` 反推的插值模型，不是从固件读出的插值器 |
| **菜单中英混** | ⚠️ 语言包按版本各带一部分，**三份没有合并**：navv34 默认卡的旧包 75,008 B；胶卷卡的 80,736 B 包（共享 `zh.txt` + navv8 补充 + navv39 的 20 条 `胶片/移动/应用`，但**不含** LUT 行）；专门的 145 条包 95,744 B（含 `LUT 开关/选择/强度`）。所以胶卷卡上 `LUT On/Off` / `LUT select` / `LUT strength` 仍是英文。**屏上还剩 84 条英文**（82 条是符号/数值、2 条按设计不译；见 `reports/i18n-lut-2026-12-12.md` §0）。功能不受影响；修法是把三份包合并，未做 |
| **我们从不写闪存** | ✅ 载荷没有 flash 写入路径。四条退出路径（按住 Fn2 约 2 秒 / `Exit NOVA` 行 / BACK+AF/AE 按住 2 秒 / 拔卡看门狗）走同一条释放，看到 `Restored: OK` 即回原厂；拔电池 ≥2 分钟清 RAM，之后再不带卡开机即原厂。**注意 navv22 起拔卡约 2–4 秒后也会触发退出**（`EXITWATCH=1` 默认开） |
| **页 0 的写：只有白名单 6 行开放** | ✅ 38 条写路径逐条真调用 `p_call(0x04270043)` 实测：CLEAN **13** / SIDEBAR **3** / ABORT **22**。页 0 的 22 条里只有 **6 行**过门：`0x0016 0x0029 0x0018 0x0090 0x0017 0x007E`；其余 16 行按 SET **不写 `G_BLOCK`、不调 dispatcher**，日志记 `ok=0 why=notwhitelisted class=…`。**真机上只按过 `0x0016`** |
| **`0x000A` / `0x001A` 黑名单** | ⛔ 提交会静默改别的设置且写回撤不干净：`0x000A` 清零 `0x061381FA/FB/201`（3 B），`0x001A` 把 `0x03EAF066`/`0x0613B57E` 改成 `0x2B`（4 B）。navv18 起拒绝，toast "Changes other settings: not opened"；`L1A2STEP=1` 也不再放开 `0x001A` |
| **页 0 的另外 14 行** | ⚠️ 13 行 handler 尾部未建模（22 条 ABORT 里的页 0 部分）+ `0x0007` 值编码未证 → 拒绝类别 `preview` / `unproven`。菜单在值后面标 `*` 并用 help 说明原因；**拒绝不等于证明写不进去** |
| **`0x0007`（Stabilizer）** | ⚠️ 行 `state=2`（相机自己灰显），且值编码未证（写 1 回读 4、写 2 读回 5）→ 页 0 / 页 9 都不开放，**不计入“可写”** |
| **9 行 `sub==0`** | ⚠️ 只能打开原生菜单（level-1）：`0x02 0x32 0x55 0x46 0x7C 0x47 0x53 0x84 0x13`。`0x7C` 的回读已改真（`eep+0x88` bit9），但 `sub=0` 闸门仍在——SET **打开相机原生界面**，不是提交一行；`navsub` 只离线证明“合成 24 B sub 表能让闸门放行”。**交接时序未证实**，不回来就 Fn2（关机不清 RAM） |
| **页 0 的 8 个无字段行** | ⚠️ 显示 `?` + 行尾 `*`；SET 走 level-1 打开原生界面（`0x001F` 的 case 体是 no-op，也走原生） |
| **页 9 的写（`P9REAL=1`）** | ⚠️ 白名单 **7 行**（`0x0029 0x00A4 0x007E 0x0035 0x002D 0x0022 0x007F`），**未上机**；其余 9 条拒绝（1 黑名单 / 7 waitbench / 1 值编码未证）。`WHITELIST_STRICT=1` 时去掉 `0x0022` → 12 条，同样未上机 |
| **页 9 的读** | ✅（离线）17 行真读、16 条写路径；`0x0008` 有字段但 `sub==0` → `?` 只读；4 个 `sub==0` + 2 个 no-op 共 6 行走 level-1。**真机未读过** |
| **页 0/9 的离线闭环口径** | ⚠️ 16 次真固件调用在 unicorn 里只有 **8 次跑完**（另 8 次 abort）；**“16/16 闭环”已撤回，实际是 8/8 闭环**（闭环 = 跑完且回读一致）。`abort8` / `sidebar-whitelist` 把 22 条 ABORT 定性为模拟器侧（payload 指针为 0 / NEON `vpush`），不是固件拒绝 |
| **664 B `eep_fix` 整块回灌** | ⚠️ 部分行提交会让固件把 `0x03EAF000..+0x664` 整块回灌镜像：`0x007B=1` 改 **10 B**、`0x002A=1` 改 **21 B**（模拟器数）；红队在真机 dump 上量到 33–35 B 非原值，两套数字不能互搬（模拟器在 UI 收尾处 abort），机制同源。navv14 起 `p9side=`/`p0x=`/`p9x=` 记录并在越界时回滚；**今天 `0x0016` 的提交 `side=0`**，其余行未上机 |
| **`MUTEKEY=2`（选择性吞键）** | ⚠️ **代码就绪，未上机**：只吞 ↑↓←→/SET/BACK，保留快门 / AE-LOCK / 电源 |
| **UI 任务队列（`UIHOOK=1 UIQ=1`）** | ⚠️ **代码就绪，未上机**：UI 任务里跑 level-2 的完全安全性、1500 ms 超时行为都没有真机证据；卡顿时先把 `UIHOOK=0` |
| **`L1A2STEP=1`** | ⚠️ 未上机；navv18 起 `0x001A` 是黑名单，这个开关也不再能放开它 |
| **相机页 2/3（53 行）** | ⚠️ **只预览**：确认只改我们自己的 `.bss`，不写卡、不改相机；`P23L1=1` 时 SET 只发 level-1 打开原生界面 |
| **NOVA 页 2–9（43 行）** | ⚠️ **只改显示**，不写卡、不改相机；行尾 `*` + “仅预览”help |
| 语言行 / 页 1 其余 3 行 | ⚠️ 语言行只记录、不切换（卡上语言包只有中文）；页 1 的 3 行写 `NOVAUI.CFG`（2026-12-08 真机见过文件，**不在 2026-12-11 的 10 项里**） |
| **GX9 电源开关是软开关：关机不清 RAM** | ⚠️ 载荷跨“关机”存活，直到拔电池（≥2 分钟）。**看着菜单别直接关机：navv19 按 Fn2 退出，navv33/LUT 卡按住 Fn2 约 2 秒释放**；否则补丁留在 RAM，下次插新卡会被身份闸门拒绝（navv19 起，若站点是我们自己的钩子字 → 收养 `cleaned=1` 并继续；野值仍 `REFUSE why=0x35`） |
| 改值态 | ✅（离线逐像素）navv8 起有黄色边框 + `>` 光标 + 提示条 |
| 版本切换 | ⚠️ navv11/12 的 `slot_is_our_stub()` 不认 navv13 在槽里的 8 B 跳板：先跑过 navv13+ 再插旧卡会 fail-closed `REFUSE`（不写任何字节）；换版本先按 Fn2，再拔电池 ≥2 分钟 |
| **断电 / 设置是否落盘** | ⚠️ **未验证**：载荷不写 flash，但设置块在 RAM，固件是否自行落盘未知（按可能持久化对待）。真写只证明“固件接受并回读一致”，没证明断电后保留 |
| **菜单线的真机覆盖** | ⚠️ 只有「[硬件验证里程碑](#硬件验证里程碑)」里的 10 项；`navv19` 本身、页 9 写、`MUTEKEY=2`、UI 队列、`WHITELIST_STRICT=1`、`L1A2STEP`、NAND 备份都**未上机**。LUT 的覆盖见上面第一行 |
| 4 个 GX9 新增 id | ⚠️ `0x5B` / `0x90` / `0x8D` / `0x85` 没有名字；显示原始码，**不猜** |

> 旧文档里写的“页 1–5 只改显示”是 6 页时代的范围。navv6 起内容页已经扩到 8 页，
> 现在准确的说法是“NOVA 页 2–9（43 行）只改显示”；页 1 的 3 行写我们自己的 `NOVAUI.CFG`。
> 另外，旧版“navv4 及之后全部没上过真机”的说法在 2026-12-11 作废：**navv18 上机了 10 项**，
> 但除这 10 项以外的一切仍未上机。

## 红队与自我纠错

2026-12-09 有两轮独立红队。他们不看我写的摘要，只认字节、日志和复算脚本；下面是**被推翻的说法**，
不是成绩单。每条都保留“原说法 → 实际 → 现状”，因为删掉错误比假装没说过更有用。
2026-12-11 真机又添了三条（#10–#12）：两条是实验设计/工程错误，一条是判据泛化错误。
2026-12-12 再添一条（#13）：静态调用图把“没有写点”当成了“不可能”，被真机否证。

| # | 我们原来的说法 | 实际是什么 | 结论现状 |
|---|---|---|---|
| 1 | “`0x07` / `0x36` / `0x7C` 写不进去，离线证不了” | `0x07` / `0x36` **写成功了**，我们回读的是固件从存储值派生的字段：`0x07` 真值在 `eep+0x6A`（`mirror+0x38F2` 是 `1→4 / 2→5` 的生效码）、`0x36` 在 `eep+0x84` bit19；`0x7C` 的回读同样应看 `eep+0x88` bit9，但它的 `sub=0` 闸门仍在，SET 仍开原生屏 | navv14 把回读判据改到存储字段，派生值降级为 `eff=`（`eff=` 来源见 `test_navv14_row3.py`）；`0x7C` 仍不是可提交行；2026-12-11 真机只按过 `0x0016`，这三行仍未真机按过 |
| 2 | “`0x1A` 单发失败是 bug / 外设读导致写不进” | 是**单调闸门**：只有当前值 ≥ 请求值才写。11 份 dump 的当前值都是 `0x08`，8 个合法值全大于它，所以单发按设计不写 | navv14 单发报 `ok=0 why=monotonic` + “Clear ISO limit first”；`L1A2STEP=1` 时先单字节 poke `0x0613B717=0x2B` 再提交，双副本回读一致才算成功 |
| 3 | “`0x205C` 是 LUT 段” | `0x205C = 0x14E4 + 0xB78`，是紧邻 LUT 段的**另一块**；LUT section 指针就是 `image+0x14E4` | 已更正；`lut-debug` / `muyky-audit` 都按 `0x14E4` 重写 |
| 4 | “两个 packer 节点序不一致，727/729 个节点不同” | **比错了阶段**：拿打包后的 729×4 与打包前的 729×3 源序比。对方 `cube2novaluts.py` 的源序与 NOVA `cube.c:87 node_rgb()` 一致；我们的 packer 与 `repo/developer/src/lut3d.c` **逐字节相同（2916 B × 6 组表）**，验证方式是跨 packer 对拍 | 已对外撤回；`test_lut3d_pack.py` 的稻草人断言删除，只留站得住的四条 |
| 5 | “我们在自己的载荷上踩过 SMP I-cache 事故” | **不实**：我们在真机上没装过 navv7+ 的钩子；那是**静态审计 + 第三方经历**，不是我们的真机事故 | 已对外更正；结论（只本核失效 → 必须跨核广播）不变，修复在 navv7+；2026-12-11 navv18 真机确实执行了发布（`smpbit=1 smpsync=6`），但“另一核的旧指令真的失效”仍未直接验证 |
| 6 | “相机页 0 / 9 16/16 端到端闭环” | 16 次真固件调用在 unicorn 里**全部在 handler 返回前 abort**，测试的 `Fw.run()` 把 `UcError` 吞成了返回值。映射两个 MMIO 页后：8/16 跑完、8/16 仍 abort；跑完的 8/8 回读一致 | **“16/16”撤回，改为“8 跑完 / 8 abort / 8 闭环”**；navv14 让 abort 变致命 |
| 7 | “`0x7C` 已经能真写了” | 只修了**回读**；`sub=0` 闸门还在，SET 仍打开相机原生屏，不是可提交行 | 已更正；`navsub` 只离线证明“合成 sub 表能让闸门放行”，未上机 |
| 8 | “LUT 不是我们的需求，可以不做” | **错**：NOVA 的 Looks / Film 全建在 3D LUT 上，不做 LUT 就没有完整的 NOVA 菜单 | 已采纳；navv13 做成实时 LUT（钩单条 `bl` 调用点，不钩函数入口） |
| 9 | “`flags 0x05` 是对方颜色不对的根因，必须改 `0x07`” | bit1 是真实控制位（A 级），但“0x05 只出色度、0x07 完整”来自上游文档/第三方；上游代码自己写 `0x05`，Muyky 在 GX9 实机说 `0x05` 完整生效——**我们把他的证据引反了**，因果未定 | 已更正：`0x07` 是方向不是已证根因；先做纯亮度 A/B，再改生产 flags |
| 10 | “identity gate 的常量按 `0x2DE9F041` 写” | 固件 `0x04270042` 处的 4 字节是 `2D E9 F0 41`，按小端读应为 **`0x41F0E92D`**。写反的表现：三次 level-0 读取**一条都没发出去**（`why=0x31`）。更糟的是**离线测试的桩也写反了，所以全绿** | 已修；判据改为看 `item_after` 与 `level=1`；桩必须从固件字节取常量。真机第一次暴露 |
| 11 | “一张卡可以一次开三个新特性（`LUTHOOK` / `MUTEKEY` / `P9REAL`）” | 真机上 install 阶段就崩、没有日志。改成只开 `REAL=1` 的最小卡后一次通过。**实验设计错误**：一次改多个变量，失败无法归因 | 已定规则：**一张卡只改一个变量**；navv19 的写-最小卡 `P9REAL=0 LUTHOOK=0 MUTEKEY=0` |
| 12 | “`back == 请求值` 可作为所有页 0 写路径的判据” | `back` 读的是固件回读的字段：只有存储字段（如 `0x0016` → `mirror+0x9C` / `eep+0x9C`）才等于请求值；`0x7C` / `0x07` / `0x36` 早年回读的是**派生字段**（`mirror+0x38F2` 是 `1→4 / 2→5` 的生效码等）。今天的真写判据只对 `0x0016` 成立 | navv14 已把回读改到存储字段；白名单 13 行按“本行字段 + 侧写字节复原”判。这个坑和 #1 / #7 同源，今天换了个形式 |
| 13 | “拍照链的静态调用图里没有 bank 写点 ⇒ JPEG 不可能带我们的 look” | **真机否证**：同一张反相表，取景整幅反相，**JPEG 也反相**。安装行里 `lutf=1 apbl=1`，但 navv28 直通不重写日志，运行期计数不可得；具体是哪个消费者、与 `0x041C7E80` 的先后仍未查清 | 已撤回“JPEG 不可能”；静态调用图只能给“候选”，不能给“不可能”。见 `reports/lut-capture-2026-12-12.md` 的勘误（其中“apply 只跑一次”的推断也应按安装行口径收回） |

> 红队的完整报告：[`reports/redteam-navv11-2026-12-09.md`](reports/redteam-navv11-2026-12-09.md)
> （navv11 的 P0/P1/P2）、[`reports/redteam-claims-2026-12-09.md`](reports/redteam-claims-2026-12-09.md)
> （27 处过度表述，6 处 P0）。处置结果见 `CHANGELOG.md` 的 12-09 深夜段。

## 兼容与许可

- 目标机型：**DC-GX9（国行实测）**；同代 GX 系可能适用但**未验证**。
- 界面层来自 [NOVA](https://github.com/frxncyyy/nova)（Commons Clause），移植代码与产物
  **沿用同一许可**，见 [`LICENSE-NOVA.md`](LICENSE-NOVA.md)。**禁止商业售卖**。
- 仓库**不包含**官方固件镜像、固件解密密钥或 EEPROM/内存转储。

---

# English

On 2026-12-12 this was verified on hardware. With `GX9卡-LUT直通` (navv28, `AWAY=1 LUTHOOK=1 LUTSTR=4`)
and a **pure-luma inverting** test table on the card, **the live view was fully inverted and so was the
JPEG the camera wrote**. Invert that JPEG once more, channel by channel, and you get a completely
natural indoor photo. Key fields from the card log:

```
verdict=HOOKED away=1 awaystate=pass awaylut=1 lutcard=1 lutstr=4 lutf=1 apbl=1
```

| JPEG straight out of the camera (inverting test LUT) | The same JPEG, inverted once more |
|---|---|
| <img src="docs/lut_on_1.png" width="420" alt="Camera JPEG with the inverting test LUT; the whole frame is inverted"> | <img src="docs/lut_on_1_inverted.png" width="420" alt="The same JPEG inverted once more; a natural indoor photo"> |

> Both images are the same photo. The test table is `Y'=63−Y` with Cb/Cr unchanged — a **self-inverse**
> luma-only inversion — so one more `255−v` pass returns to a natural photo (max per-pixel difference
> 3/255, only JPEG loss). A luma inverter rather than a “nice look” is the point: no exposure, white
> balance or Photo Style can invert a whole frame, so the conclusion does not depend on taste, and the
> same ruler can be used again. **It proves the LUT reaches the live view and the JPEG; it does not
> validate the colour of any particular look.**

## Verified on hardware (2026-12-12)

Exactly one thing counts as hardware-verified: **navv28 + the inverting test table**. It proves two
things and nothing else.

| Claim | Criterion / evidence |
|---|---|
| **LUT in the live view** | The operator saw a fully inverted live view; log `away=1 awaystate=pass awaylut=1`. `AWAY=1` is pass-through: the hooks stay installed and the LUT is live, but our UI does not occupy the screen — the camera’s own live view is what the panel scans |
| **LUT in the JPEG** | The JPEG from the same scene is fully inverted; inverting `docs/lut_on_1.png` again gives `docs/lut_on_1_inverted.png` (white keyboard, black lens, blue balls), max per-pixel difference 3/255 |
| **Payload and log** | navv28 sealed `GX9LDR.BIN`, 268,616 B / sha256 `3d3e56aa…3f67` (see `reports/navv28-2026-12-12.md`); the 1,530 B card log is [archived](docs/hwlogs/hwlog-2026-12-12-navv28-away-lut.log) |

**What this flight did not cover** (read this before treating “it runs” as “everything is verified”):

- The hardware card was **navv28**, whose Fn2 tap was broken at the time (navv31 fixed it, navv33 merged
  the fix). This flight therefore proves “insert the card and the live view plus the JPEG carry the LUT”;
  it does **not** prove menu switching, strength adjustment or a clean exit.
- Only the **inverting test table** was verified. The 12 film looks, the 8 slots, the `LUTSTR` rungs, the
  playback split and RAW all have offline evidence only.
- It does not prove that an arbitrary look is colour-correct on hardware. The inverter is mathematically
  decidable; a strong look gets coarser transitions at 9³ (see “Known limitations”).
- The card log is the **install line** (`when=install`, `frames=0`); `lutf=1 apbl=1` is just the count at
  install time, and navv28's pass-through branch never rewrites the log. **How many times apply ran at
  runtime, which consumer in the capture chain read the section, and its order relative to `0x041C7E80`
  are all still unknown** (red-team #13).

### That evening: Fn2 and “effect in 2–3 s” also reached hardware (navv34)

The navv28 card from the morning had a broken Fn2 tap, so the above only proves “live view + JPEG carry
the LUT”. In the evening we switched to **navv34** (`navv31` + 5 ms fast sampling) and, in pass-through,
**tapping Fn2 really did open the menu**:

```
verdict=HOOKED ... when=final frames=401 suppressed=133 passed=268
away=1 awaystate=menu awaytap=1 awayseen=1 awayfn2=214 awaykp=5 awaykptask=1
lutcard=1 lutstr=4 lutstrp=100 lutf=995 apbl=995 apfix=0
```

| Field | What it shows |
|---|---|
| `awaystate=menu` + `suppressed=133` | our menu really owned the screen for 133 swaps (it was not “drawn and then painted over”) |
| `awaytap=1` `awayfn2=214` | one 214 ms tap was caught; `awayseen=1` = a press edge was seen |
| `lutf=995 apbl=995 apfix=0` | this flight took the dispatcher path; LUT apply kept being called |
| `awaykp=5 awaykptask=1` | the 5 ms fast-sampling task was created |

**What this flight adds**: in pass-through an Fn2 tap opens the menu; the live view carries the LUT within
**2–3 s** (operator’s record, milestone commit `aacb9d7`); holding 2 s exits cleanly. **What it still does
not prove**: the colours of the 12 looks, the 8-slot switch, changing strength in the menu, RAW.

The raw log is the workspace file `out/hwlog-2026-12-12-navv34-away-menu.log` (not in git); it is copied
in full into the “Evidence appendix” of [`docs/USAGE.md`](docs/USAGE.md).

### That same day, 20:33: a real look (teal-orange) in the live view **and** the JPEG

The noon milestone used a **luma-inverting test table** — mathematically decidable, but not any real look.
At 20:33 we repeated the flight with **teal-orange** (`NOVALUT.BIN` sha256 `fd1daa9b…3937`): **the live
view showed teal-orange and so did the photo** (operator’s visual confirmation; this was also a **second
boot** — the first boot showed nothing, the 5th reproduction of KI-01). Three 3840×2160 originals are
in the workspace `out/teal-jpeg-photos/`, not in git. Card log (`when=final` summary, workspace
`out/hwlog-2026-12-12-navv36-teal-jpeg.log`, written at 20:35):

```
verdict=HOOKED-THEN-RELEASED ... frames=4069 ... ui=Looks rows=3 sel=2
lutsel=1 lutcard=1 lutf=18588 lutr=18574 apbl=18574 apfix=14 ... osdskip=1
```

`apbl=18574` (not the `apbl=1` install-line value from noon) means the LUT section was being written
**during the whole session**. But this is the **final summary written at release**: `lutstr=0 lutstrp=0
lutstrset=5` means strength was adjusted five times during the session and left at 0% on release; “you can
see teal-orange” comes from the operator’s 20:33 visual check plus the three photos, not from this line.
Full log: [`docs/USAGE.md`](docs/USAGE.md) §12.1b.

⇒ **The success criterion (insert → see the look in the live view → the photo carries it) is met with a
real look.** Still not proven: colour accuracy of the 12 looks, RAW, playback.

### That same day, 22:35: the film picker reached hardware — UI works, the LUT regressed

`navv40` (navv39’s 12-cell film picker merged with navv37/38) ran on hardware. **The UI was real**
(workspace `out/hwlog-2026-12-12-navv40-film.log`):

```
ui=Film rows=12 sel=8 ... lutsel=0 lutf=926 apbl=0 ... frames=85 held_ms=15455 cfg=30
```

`ui=Film rows=12` = the 4×3 grid really drew on page 6. But **`apbl=0`** — the LUT section was never
written, so the picture could not change. Root cause (navv41): the card’s `NOVAHOLD.CFG` is 616 B, past
the old 511 B read buffer, so `AWAY=1` was truncated away and the whole flight ran as `AWAY=0`.
**⇒ The picker UI exists; the function is a regression awaiting hardware verification.** navv41 fixes it
offline (2048 B buffer, `cfgtrunc=1`, `HOLDMAX`), not yet on hardware. Usage: [`docs/USAGE.md`](docs/USAGE.md)
§5A; status: [`docs/KNOWN-ISSUES.md`](docs/KNOWN-ISSUES.md) KI-02.

## What works now

| Capability | Status |
|---|---|
| Live view carries the LUT after card insertion | ✅ hardware (navv28 / navv34 + inverting table; navv36 Kodak / R↔B; navv45 teal) |
| The JPEG carries the LUT | ✅ hardware (navv28, same inverting table) |
| **A real look (teal-orange) in the live view and the JPEG** | ✅ hardware, 2026-12-12 20:33 (`lutf=18588 apbl=18574`; photos in the workspace) |
| **`navv45`: the first successful `when=install`, and the teal look really reached the panel** | ✅ hardware 2026-12-13 (`t_install_ms=3775 … lutw=4 luton=1 lutf=2 apbl=2 awaylutsrc=2`, user-visible); **the camera reset ≈1 s later** — see [`KI-06`](docs/KNOWN-ISSUES.md) |
| Film picker: 4×3 twelve cells, arrows select, `SET` applies, `LUTSEL` remembered | ⚠️ **UI on hardware** (navv40 `ui=Film rows=12`), but that build’s **LUT was off (`apbl=0`)**; navv41’s fix is now confirmed on hardware by navv45 (`cfg=47 awaycfg=1 apbl=2`) and navv50 (`lutf=8153 apbl=8153`). The **864-wide three-column redesign (navv48/navv51) is offline only** |
| **Menu: 864-wide three-column layout + the twelve-cell film picker** (navv51, final) | ⚠️ the menu itself works on hardware (navv34 tap-to-open; navv50 `awaystate=menu` for 136 s); the **combination** is 🧪 offline (`artifacts/navv51-ui.png` = real unicorn pixels, `test_navv51_ui.py` 272 assertions) and **navv51 has not flown**. Film-page keys, `SET` staying and the Fn2 round-trip were fixed from the navv50 scene — see [`docs/USAGE.md`](docs/USAGE.md) §4 |
| **Keys: one press = one event** (single consumer; duplicates counted in `awaydup=`) | 🧪 offline (navv51: `test_navv43_fix.py` 111/111 + `M12`); the hardware scene was navv50’s “one press jumps two cells” |
| Boot guard against "the previous flight’s leftovers kill the next boot" | ✅ hardware 2026-12-13 (navv50 `guard=0 stale=0` = the guard ran and had nothing to restore); clearing leftovers (`guard=1 stale=N`) and refusing someone else’s bytes (`guard=2`, zero writes) are 🧪 offline (navv47, 306 assertions) |
| Reset fuse (`fail>=3` ⇒ no patches, no tasks) | ✅ hardware 2026-12-13 (navv50 `fuse=ok`; boot#2 **`fuse_kept1`** ⇒ the 32 B record survived the reset, which is the fuse’s make-or-break premise); the `fail>=3` path itself is still 🧪 offline (navv49, 270 assertions, `NOVAFUSE.OK` recovers) |
| Fitting the 729 nodes instead of point-sampling them | 🧪 offline (`--fit`: 48 looks, mean 17³ PSNR **41.75 → 43.10 dB**, max +5.22; entry gate `psnr9_fit ≥ 24 dB`) |
| **System OSD fully off** (whole session `OSDOFF=1`, no camera icons in the live view) | ⚠️ decided: upstream NOVA keeps the overlay planes off while it owns the screen, and teammate FuchaZ uses whole-session `OSDOFF=1` on GX9; **our own card has not run it yet**; cost below |
| Key event queue (32-deep ring + 0→1 edges only + replay 8 scans) | 🧪 upstream GX80 source solution; the ring itself **did run on navv50 hardware** (`awayktlive=1`, `awayqpush=9 awayqpop=9 awayqdrop=0`); navv51’s **single-consumer de-duplication** is still 🧪 offline |
| Menu hold limit | 🧪 the self-added 60 s cap is gone (navv41 `HOLDMAX` default 30 min; upstream has no idle timer); not hardware-verified |
| `AWAY=1` pass-through: hooks installed, UI off-screen, camera live view on the panel | ✅ hardware (`awaystate=pass`) |
| `.cube → NOVALUT.BIN` converter (2..65 points, DOMAIN, `--gamut`) | ✅ offline, re-computable: 35 self-tests; byte-exact reproduction of the identity table and the hardware-tested inverter (with `--serial`, to reproduce the old serial) |
| 12 film looks (`out/luts/`: `.cube` + `NOVALUT.BIN` + preview) | 🧪 offline (workspace build output, not in git) |
| Up to 8 LUT slots on one card, switched live in the menu | 🧪 offline (navv32/navv33; **never on hardware**) |
| Strength `LUTSTR=0..4` (0/25/50/75/100%, 4 = the card table untouched) | 🧪 offline (navv21; **changing it from the menu has never been on hardware**; the card-level `LUTSTR` did run with navv28/navv34) |
| Tap Fn2 once in pass-through to open the menu | ✅ hardware (navv34 `awaystate=menu awaytap=1 awayfn2=214`; navv50 stayed up 136 s) |
| Fn2 once back to the live view, tap again to return to the menu | 🧪 offline (navv51 `M12(3b)`: `menu → pass(awayex=1) → menu`); navv50’s hardware `awayex=0` is exactly why it did not hold |
| Hold Fn2 for about 2 s → `Restored: OK`, back to stock | ✅ hardware (clean exit on the same flight; 145 offline assertions from navv22/navv33 back it up) |
| No double colouring on playback (caller-LR split) | 🧪 offline (navv20) |
| First boot after a cold start (battery fitted/changed) | ⚠️ **the payload may not load** — boot a second time or hot-plug the card; see “Known limitations” |
| No flash writes | ✅ by design: the payload has no flash-write path |

**One card, one payload.** The versions run in parallel; do not mix them:

| Payload | Sealed | In one line | On hardware? |
|---|---:|---|---|
| **`navv34`** | 270,824 B / `ac918b7d…` | `navv31` + 5 ms fast Fn2 sampling; pass-through LUT | ✅ 2026-12-12 (inverted live view, Fn2 opened the menu, clean exit) |
| `navv35` | 271,364 B / `7856a7c0…` | `navv31` + a fresh signature every boot (fixes “first boot does nothing”) | 🧪 offline, **not on hardware** |
| `navv36` | 272,976 B / `8004795d…` | navv34 + navv35’s five modules + an unconditional watchdog sample | ⚠️ 2026-12-12 evening (Kodak / R↔B) + 20:33 teal-orange: LUT on screen, first-boot and sampler gaps remain |
| `navv39` | 277,772 B / `2c35f7fa…` | navv36 + the film picker (4×3 cells, `SET` really switches, `LUTSEL` persistence) | 🧪 offline, **not on hardware** |
| `navv40` | 280,708 B / `0be2099c…` | navv39 + the navv37/38 merge | ⚠️ 2026-12-12 22:35: **UI worked (`ui=Film rows=12`), LUT off (`apbl=0`)** |
| `navv41` | 280,532 B / `baa90daa…` | navv40 + the CFG truncation / arm / HOLDMAX fixes | ⚠️ on 12-13 it reset after install with **no `when=install`** (one of crashhunt’s subjects; the raw logs are not published). The CFG fix itself is confirmed by navv45 |
| `navv42` | 281,964 B / `48e5df72…` | navv41 + a 32-deep key ring / two UI defects | 🧪 offline (its report says “not on hardware”) |
| `navv43` | 282,392 B / `613420bd…` | navv42 + two P0s: the film-picker `SET` SD I/O moved out of the swap callback, LUT liveness assertions | ⚠️ on 12-13 it reset after install (one of crashhunt’s subjects) |
| `navv44` | 282,400 B / `d8a83132…` | navv43 + exactly one function body (the single-variable candidate for bisecting) | ⚠️ on 12-13 it reset after install; navv45’s one-line fix comes next |
| `navv45` | 282,444 B / `00aa087b…` | `navv44` + **one line**: the watchdog tick moved after `dly_tsk()` | ⚠️ **hardware 2026-12-13**: first `when=install` + teal on the panel, **reset ≈1 s later** |
| `navv46` | 282,540 B / `2c42b814…` | navv45 + **zero file I/O** in the AWAY watchdog (`cardprobe=0`) | 🧪 offline, **not on hardware** |
| `navv47` | 283,748 B / `45bdac0b…` | navv46 + **boot guard** (7 sites, three-state, read-back; someone else’s bytes ⇒ refuse with zero writes) | 🧪 offline (306 assertions), **not on hardware** |
| `navv48` | 280,968 B / `8d3b50e2…` | navv46 + the **864-wide three-column** look (interaction is still navv46’s) | 🧪 offline (`out/navv48-ui.png`, real unicorn pixels), **not on hardware** |
| `navv49` | 285,536 B / `e5b5f193…` | navv46 + the **RAM boot fuse** (`0x00B2F000`, `fail>=3`) | 🧪 offline (270 assertions), **not on hardware** |
| `navv50` | 286,720 B / `91663184…` | **`navv49` + `navv47` merged = the safety half** (`fuse_boot` first); navv51’s safety part is exactly this | ⚠️ **hardware 2026-12-13**: guard + fuse + menu all working in one flight (`guard=0 stale=0 fuse=ok`, alive 136 s; boot#2 `fuse_kept1`); the same flight exposed the three key defects |
| **`navv51`** | **285,376 B / `563e7dc9…`** | **Final**: `navv50` (guard + fuse) + `navv48` (864-wide three columns) + **three hardware-driven key fixes** (single consumer, grid keys, `SET` stays / Fn2 toggles); `navv46/47/48/49/50` are byte-identical | 🧪 offline (**1,690 assertions: 1,688 green + 2 named red**, `sh check51.sh`), **not on hardware** |
| `navv33` | 271,920 B / `9d098472…` | `navv32`’s 8 slots + `navv31`’s Fn2 + `navv28` pass-through | 🧪 offline, **not on hardware** |

The hardware LUT result comes from six cards: **navv28** (live view + JPEG), **navv34** (Fn2 opens the
menu, effect in 2–3 s, clean exit), **navv36** (Kodak 2383 / R↔B / teal-orange: a real look on both ends),
**navv40** (film-picker UI works, but that build’s LUT regressed, `apbl=0`), **navv45** (2026-12-13: the
first successful `when=install` plus the teal look on the panel, reset ≈1 s later) and **navv50**
(2026-12-13: guard + fuse + menu in one flight, alive 136 s, boot#2 `fuse_kept1`; the three key defects
also showed up there). **navv46 / navv47 / navv48 / navv49 and the final `navv51` have never been on
hardware.**

## Using the real-time LUT

> **Remember this one thing first; it saves most “the card must be broken” doubts: the first boot after a
> cold start may not take effect.** Early in the GX9’s boot the loader reads the card before the file
> system is fully ready; if that read comes up short (short read / bad block), the payload’s `GX9S`
> self-check **returns silently** — not one byte of log on the card, and the picture does not change
> (that is exactly what happened to navv28 on its first insertion on 2026-12-12,
> [`reports/away-install-bug-2026-12-12.md`](reports/away-install-bug-2026-12-12.md) §1.1).
> **A second boot normally works** (seen twice on the same body); **hot-plugging the card** is even less hassle (section 0 below).
>
> The step-by-step version — expected behaviour after every action, the troubleshooting table and the
> source of every claim — is **[`docs/USAGE.md`](docs/USAGE.md)**. This section is the condensed one.

**Evidence marks** (the same everywhere in this repo): ✅ hardware (a log or photo you can check) ·
🧪 offline (assertions / simulation / real firmware instructions) · ⚠️ unproven.

### 0. Three ways to get the card in (in order of preference)

| Way | How | Effect appears in | Evidence |
|---|---|---|---|
| **Hot-plug** (recommended, zero risk) | Power on **without a card** → wait for the camera’s own screen → **insert the card** | about 3 s (≤5 s) | ✅ hardware, 2026-12-07 canary: boot without a card → insert → `GX9TRIG.TXT` appears on the card ([`reports/MORNING-CHECKLIST.md`](reports/MORNING-CHECKLIST.md) §J); card swapping has used hot-plug ever since |
| **Second boot** | Card in the camera (inserting it after power-off is fine too) → power off with the power switch → power on again (do **not** pull the battery) | 2–3 s | ✅ hardware, 2026-12-12: the navv34 card inverted the whole live view (milestone commit `aacb9d7`; the decision tree for the appearance time is in [`reports/lut-boot-timing-2026-12-12.md`](reports/lut-boot-timing-2026-12-12.md) §6) |
| **First boot after a cold start** (battery fitted/changed) | Card already in, just power on | **may not take effect at all** | ⚠️ known issue, see “Known limitations (read this first)” |

> Why hot-plug works: the payload runs inside the **card-mount callback**, and inserting a card while the
> camera is running triggers the mount again. By then the file system is mounted and the display is
> already initialised ([`reports/collab-2026-12-08.md`](reports/collab-2026-12-08.md) §2). On a cold start
> the loader runs before any of that exists.

### 1. Build the card

A “one look, insert and shoot” card has four files in the card root (8.3 names, no subdirectories):

| File | Size | Role |
|---|---:|---|
| `GX9LDR.BIN` | 270,824 B | the navv34 sealed payload (the version that ran on hardware on 2026-12-12) |
| `NOVAHOLD.CFG` | ≤511 B | switches: `AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 REAL=0 AWAYBOTH=1 AWAYLOG=1` |
| `NOVALUT.BIN` | 2,948 B | the LUT you want (32 B header + 729 nodes × 4 B) |
| `NOVALANG.BIN` | 75,008 B | Chinese language pack |

> **Which payload?** All three cards are `AWAY=1` pass-through; they differ only in what was fixed and
> whether it has been on hardware:
>
> | Payload | Size | Adds | On hardware? |
> |---|---:|---|---|
> | **navv34** | 270,824 B | pass-through LUT + **5 ms fast Fn2 sampling** (a tap opens the menu) + hold 2 s to exit | ✅ 2026-12-12: inverted live view, Fn2 opened the menu, clean exit |
> | navv35 | 271,364 B | navv31 + **a fresh signature every boot** (fixes “first boot does nothing”) + a magenta corner dot | 🧪 offline (gate simulation + unicorn), **not on hardware** |
> | navv33 | 271,920 B | navv32’s **8 slots** + navv31’s Fn2 | 🧪 offline, **not on hardware** |
>
> **Only navv33 has slots**, and that path has never been on hardware; to change a look you change
> `NOVALUT.BIN` (section 3).

**Build the two navv34 cards** (pass-through + a no-LUT control; they differ only in one `LUTHOOK` line):

```sh
sh port/gx9/navv34/build_navv34.sh                  # 270,824 B; 3,539 assertions
python port/gx9/navv34/mk_cards_navv34.py --force   # desktop GX9卡-navv34-反相 / GX9卡-navv34-反相-无LUT
```

**To reproduce the JPEG evidence from the morning of 2026-12-12** (navv28 + the inverter, single look;
its Fn2 tap is broken, so use it only to reproduce that evidence):

```sh
python port/gx9/navv28/mk_cards_navv28.py --force   # GX9卡-LUT直通 / GX9卡-LUT直通-无LUT
```

### 2. Inserting the card (hot-plug preferred)

1. Power the camera on **with no card** and wait for its live view (about 3 s).
2. Insert the card.
3. **Watch the live view** for 3–5 s. With the inverter on the card the whole frame should turn into a
   negative (white paper goes black, black text goes white). A normal look may shift only a few levels
   and is not visible by eye, so read the log first (section 5).
4. No change? Take the card out and read `NOVAHOLD.LOG`: **no log at all** ⇒ the payload did not run this
   time, so insert the card again (hot-plug can be repeated without powering off); **a log exists** ⇒
   read it with section 5.

> Removing and re-inserting the card **installs again**; if the card stays out for more than about 2–4 s the
> watchdog takes the exit path first (section 4) and the next insert reinstalls — both are normal.

### 3. Menu / change look / strength / exit

**Opening the menu (verified on hardware):** in pass-through, **tap Fn2 once** — it acts on the press, you
do not have to wait for the release. The menu takes the screen and starts on the `Interface` page; press
**←/→** to page over to `Looks` (page 7).

The three `Looks` rows (navv34; only navv33 has the fourth row, `LUT slot`):

| Row | Values | What it does |
|---|---|---|
| `LUT On/Off` | `OFF` / `ON` | master switch; only `ON` writes the card table into the LUT section |
| `LUT select` | `Identity` / `Card file` | `Identity` = the identity table (no visible look); `Card file` = use `NOVALUT.BIN` from the card |
| `LUT strength` | `0%` / `25%` / `50%` / `75%` / `100%` | strength; it rewrites the section immediately, so the live view changes as you confirm |

Keys: **↑/↓ select a row** → `SET` enters edit mode (yellow frame + `>`) → **↑/↓ change the value** →
`SET` confirms → **Fn2** returns to the live view.

> A strength changed in the menu is also saved to `NOVAUI.CFG` on the card, **but on the next boot the
> `LUTSTR` in `NOVAHOLD.CFG` wins** (a card that spells `LUTSTR=4` is back at 100%). To change the
> strength permanently, edit `NOVAHOLD.CFG`.

**Changing the look:** one card holds one `NOVALUT.BIN`, and there is exactly one way to change it —
overwrite `NOVALUT.BIN` in the card root (keep the name and the 2,948 B length), then “exit → swap the
card contents → insert again”. The converter uses a **content hash** as the serial by default, so a new
table means a new signature and the firmware re-uploads it; `--serial` exists to reproduce an old table,
so do not use it to pin a new table to an old signature.

**Exit (back to stock):** **hold Fn2 for about 2 seconds** → `Restored: OK` shows for about 2 s → the
single release path restores every site this run changed, byte for byte (log `rel=0` + `rsite=`). If the menu hangs, **hold BACK + AF/AE
together for 2 s** (hard exit). All four exit triggers are in section 4.

### 4. Exiting and going back to stock

**Four exit triggers, one shared release path** (`nova_release_run()`, unified since navv22):

| Trigger | How | Evidence |
|---|---|---|
| Hold Fn2 for about 2 s | works in pass-through and in the menu; in pass-through it takes the hard-exit path (log `exit=hard`) | ✅ hardware, 2026-12-12 |
| `Exit NOVA` (last menu row) + `SET` | inside the menu | 🧪 offline (navv22 assertions) |
| **Hold BACK + AF/AE together for 2 s** | hard exit, **works even if the menu hangs** | 🧪 offline (navv22 / navv31 assertions) |
| Remove the card | the watchdog probes every 2 s; two failed opens in a row mean “card gone” | 🧪 offline (navv22); not on hardware |

The screen shows `Restored: OK` (for about 2 s) and the camera is back to stock behaviour.

**Back to stock completely (RAM included):**

1. Take any of the exit triggers above until `Restored: OK`.
2. Power off with the **power switch** (not by pulling the battery).
3. **Pull the battery for ≥2 minutes** — the GX9 does not clear RAM when switched off, so this is the step
   that actually drops RAM.
4. Remove the card.
5. Boot **without the card** = a stock camera.

> **Pulling the card while it runs also exits** (`EXITWATCH=1`, the default): about 2–4 s later the watchdog
> takes the same release path, and inserting the card again reinstalls the payload. So “swapping the card
> contents” is really an automatic exit + automatic reinstall; `EXITWATCH=0` is a regression-test switch,
> do not turn it off in daily use.

### 5. Reading the log (`NOVAHOLD.LOG` in the card root)

On a good card, in pass-through with the menu open, the `when=final` line looks like this (navv34 on
hardware, 2026-12-12, trimmed):

```
verdict=HOOKED ... when=final frames=401 suppressed=133 passed=268
lutcard=1 lutstr=4 lutstrp=100 lutf=995 apbl=995 apfix=0 lutlive=1
away=1 awaystate=menu awaytap=1 awayseen=1 awayfn2=214 awaykp=5 awaykptask=1
```

| Field | Good value | Meaning |
|---|---|---|
| `verdict=HOOKED` | — | the payload installed (`REFUSE why=0x…` is explained in `reports/`) |
| `away=1 awaystate=` | `pass` / `menu` | `pass` = pass-through live view; `menu` = our menu owns the screen |
| `awaytap=` | ≥1 | an Fn2 tap was seen; `awayfn2=` is how long that press lasted (ms) |
| `lutcard=1` | 1 | `NOVALUT.BIN` passed magic/length/CRC; on `0` check `lutcardwhy` (`0x67` missing/unopenable, `0x68` header or CRC wrong, `0x69` node out of range) |
| `lutstr=4` `lutstrp=100` | 4 / 100 | the card table untouched; **`LUTSTR=0` is the identity table = no LUT (a card-level trap)** |
| `lutf` / `apbl` | growing | how many times the firmware called LUT apply (`apbl` = the dispatcher path); a growing `apfix` means the fixed-image path |
| `luthook=1` | 1 | the LUT hook is installed |
| `awaykp=5 awaykptask=1` | — | navv34’s 5 ms fast sampler task was created |

> ⚠️ In navv34 and earlier, `lutflags=0x07` / `lutmode=7` are **compile-time constants**; they are not
> evidence that the section was written or read. navv35 is the first version that prints the real values
> (`lutflags/lutmode/lutunit/lutsig/lutshadow`).

### 6. Four things to check when nothing happens

| Symptom | Check first |
|---|---|
| Nothing on the first boot after a cold start | Boot again or hot-plug (section 0) — the card is not broken |
| Hot-plugged, still no change | No `NOVAHOLD.LOG` on the card ⇒ the payload did not run (re-insert / try another card); a log exists ⇒ section 5 |
| The look is there but the menu will not open | A short tap can fall between two samples; tap again; still nothing → see “Known limitations” |
| Changing something in the menu does nothing | Check `LUT On/Off=ON` and `LUT select=Card file`; `LUTSTR=0` is the identity table |

The full troubleshooting table (with “one look at the card and you know” criteria and the log behind every
row) is in **[`docs/USAGE.md`](docs/USAGE.md)**.

## Adding your own LUT

1. Prepare a standard `.cube`: `LUT_3D_SIZE` supports **2..65** (33³ is the common case), and
   `DOMAIN_MIN` / `DOMAIN_MAX` are honoured.
2. Convert it to the card table:

   ```sh
   python tools/cube2novalut.py my.cube -o out/NOVALUT.BIN --title "my look"
   ```

3. Optional cross-check with the project’s other packer:

   ```sh
   python tools/gen_lut_bin.py --inspect out/NOVALUT.BIN
   ```

4. Overwrite `a:\NOVALUT.BIN` in the card root with `out/NOVALUT.BIN`. **The filename and the 2,948 B
   length cannot change**; one look = one file.

**What it does:**

- Resamples any 2..65-point RGB `.cube` to the firmware’s **9³ = 729-node** YCbCr table (eight parity
  sub-lattices, 125/100/100/80/100/80/80/64), packs it into 2,916 B, and adds a 32 B header/CRC for
  **2,948 B** total.
- Default `--gamut auto`: ordinary 0..1 looks use `delta` (identity exact, smooth across the gamut
  border); cubes with values outside 0..1 or black-and-white tables use `extend`; `clip` is byte-compatible
  with `tools/gen_lut_bin.py`. All three are implemented — see `python tools/cube2novalut.py --explain`.
- `serial` defaults to the **first 4 bytes of SHA-256 over the 2,916 node bytes**. Change the table → the
  serial changes → the firmware reloads it. **Do not use `--serial` to pin a new table to an old serial**
  (the firmware will think nothing changed and skip the upload), unless you are reproducing a legacy file.
- `--title` goes into the sidecar JSON (`--meta`) only; the BIN has no title field.
- Self-test: `python tools/cube2novalut.py --selftest` → **35/35 pass**, including “byte-exact reproduction
  of both existing tables”: the identity table (same as `gen_lut_bin.py`) and the hardware-tested inverter
  (`sha256 6cbcb8ad…9408`). Reproducing a legacy file needs an explicit `--serial`; the default
  serial is the content hash and changes those 4 header bytes.

**9³ is a hard limit.** The firmware format is 729 6-bit nodes; there is no larger table path. A 33³ source
keeps only 9/33 = 27% of the samples per axis, so strong looks get coarser transitions than their 33³
source — panel 4 of each look’s preview (×4 zoom) shows the difference. That is the format limit, not a
converter error.

### The 12 ready-made looks

The workspace’s `out/luts/` (build output, not in git) has 12 looks generated from public maths; each has
a 33³ `.cube`, a converted `NOVALUT.BIN` and a preview. **All offline-verified, none on hardware.**

| id | In one line |
|---|---|
| `kodak-2383` | Print-film positive: lifted blacks, rolled highs, warm mids, slight saturation |
| `fuji-3510` | Cool cyan-green print: slightly green mids, cyan highs, a little less saturation |
| `bleach-bypass` | Bleach bypass: 42% desaturation + strong S-curve, high contrast, cool highs |
| `teal-orange` | Cinematic teal/orange: teal shadows, orange highs, medium contrast, +18% saturation |
| `warm-vintage` | Warm faded: 5.5% lifted blacks, low contrast, yellow cast, 85% saturation |
| `cool-cinema` | Cool blue cinema: blue overall, cyan shadows, low saturation, slight lift |
| `mono-high-contrast` | Hard black and white: Rec.709 luma → strong S-curve, chroma exactly zero |
| `mono-soft` | Soft black and white: luma desaturation + slight lift + gentle S, for portraits |
| `lifted-fade` | Faded film: 8% lifted blacks, very low contrast, faint green shadows, low saturation |
| `punchy` | Punchy straight-out-of-camera: medium-high contrast, 138% saturation, a little highlight roll-off |
| `portra-400` | Soft warm portrait: slight lift, low contrast, warm skin, greenish shadows |
| `cross-process` | Cross-process: cyan shadows + yellow highs, high contrast, 125% saturation |

![Offline preview of the 12 looks (synthetic test chart, not camera photos)](docs/lut-looks-preview.png)

> These looks are the repo’s own maths (tone curve / channel gains / split tone / saturation), not
> vendor-measured data; the names only describe a style. Build cards with
> `python tools/mk_lut_cards.py --all` (12 cards, one look each) or
> `--looks kodak-2383,mono-high-contrast`.

## Other capabilities: the NOVA menu port (still useful, no longer the headline)

This repository started as a port of the NOVA menu to the GX9 (Chinese UI, full-screen 864×480,
row navigation, values that persist, 8 keys, OSDOFF, and a subset of camera settings that really
change). It still works and still has value of its own; the numbers below are the **menu line’s
historical baseline**, split by the 2026-12-11 hardware evidence. The LUT line’s state is above.

### What works

**This section is the menu line’s historical baseline**: the standalone menu payload stops at **`navv19`**,
split by the **2026-12-11** hardware evidence. **The menu we actually ship now lives in `navv51`**
(864 three-column + twelve cells; key map in [`docs/USAGE.md`](docs/USAGE.md) §4; the newest build that has
flown is `navv50`). **Only the 10 items below count as "verified"** (criteria, payload and logs are in
[Hardware verification milestone](#hardware-verification-milestone)); green offline gates are not
a hardware pass.

- **Verified on hardware**: card load / full-screen 864 / 9-page paging / 8 keys / row select ·
  enter · edit · exit / `OSDOFF` reversible / SMP cross-core publish / intact frames / level-0
  driving the firmware menu engine / **`0x0016` real write + readback**.
- **Never on hardware**: the other 5 page-0 whitelist rows, the 16 page-0 write paths that are not
  opened, page-9 writes (7 whitelist rows), `MUTEKEY=2`, the UI-task queue, `WHITELIST_STRICT=1`,
  `L1A2STEP`, the NAND backup. (The real-time LUT went on hardware on 2026-12-12 with navv28 + the
  inverting table; in the evening navv34 added “Fn2 opens the menu” and “effect in 2–3 s”, see above.)
- **navv19 itself is not on hardware either**: site adoption, per-commit log save and the periodic
  `when=final` rewrite have offline evidence only.
- **A page that reacts is not a row that works**: paging / selection / editing on pages 1–9 were all
  exercised today, but each row's side effect (writing `NOVAUI.CFG`, changing the display) is not in
  those 10 items; per-row status is in [`docs/CAPABILITY-MATRIX.md`](docs/CAPABILITY-MATRIX.md).

### Hardware verification milestone

2026-12-11 is the first time this route took the whole offline model built since navv10 onto real
hardware, and the **first time a camera setting was actually changed**. Every criterion below comes
from that day's card logs; the raw files are archived in [`docs/hwlogs/`](docs/hwlogs/) (4 files from that day),
summarised in [`reports/hw-verified-2026-12-11.md`](reports/hw-verified-2026-12-11.md).

#### 1. Verified on hardware (10 items; navv18 + probe v3 / settings-read cards)

| # | Capability | Criterion (log field) | Payload |
|---:|---|---|---|
| 1 | Card load / log persistence | `done=1 ovf=0 logfail=0` (`flushes=5`) | probe v3 |
| 2 | Full-screen takeover (864 wide) | `panelw=864 composed=1` | navv18 |
| 3 | 9-page menu + left/right paging | `page=0 pages=9 pagesw=13` (cold boot) / `page=9 pages=13 pagesw=6` (`REAL=1`) | navv18 |
| 4 | 8 keys | `keys=66` / `keys=25`, `keyreads=800` / `346`, `keybad=0`, six key masks | navv18 |
| 5 | Select / enter / edit / exit | `edits=4`, `sel=6 fullsel=6` | navv18 |
| 6 | **OSDOFF**: no AF grid in the menu, back after `Fn2` (reversible) | `osdreq=1 osdoff=1` + operator confirms it comes back | navv18 |
| 7 | **SMP cross-core code publish** | `smpcfg=1 smpbit=1 actlr=0x00006040 smpsync=6 smplock=6` | navv18 |
| 8 | Frame integrity / no stutter | `intact=99/99 repairs=0`, one `held_ms=62350`; operator sees no stutter | navv18 |
| 9 | **Driving the firmware menu engine (level-0)** | `rd k=0/1/2 … level=1 ok=1`, 3/3 (`level1=3 ok=3`) | navset |
| 10 | **Real write + readback** | `p0wr=4`, `p0wrok=4`, `p0side=0`; see the four Color Space lines below | navv18 `REAL=1` |

#### 2. The page-0 model matches hardware 100%

| Item | Offline model | Hardware |
|---|---|---|
| Page registry | 11 pages, 6 of them `state=4` | `0x00→0x05EB08E0`, `0x09→0x05EB23C0`, `0x01→0x05EB0670`, `0x02→0x05EB3610`, `0x15→0x05EB9660`, `0x03→0x05EB3358` — all six match |
| Page-0 row count | 32 | 32 (`ui=Camera rows=32`) |
| `sub==0` rows | 9 | `0x02 0x32 0x55 0x46 0x7C 0x47 0x53 0x84 0x13`, identical |
| Page-9 row count | 22 | 22 |
| `0x0007` row state | 2 (camera greys it out) | `st=2` |
| Values per row `nv` | not modelled before | hardware gave `nv` for all 32 rows |

> The offline table pointers are in [`reports/l2-commit-2026-12-09.md`](reports/l2-commit-2026-12-09.md) §7
> and [`reports/firmware-map-2026-12-09.md`](reports/firmware-map-2026-12-09.md); the item-by-item
> hardware match is in [`reports/hw-verified-2026-12-11.md`](reports/hw-verified-2026-12-11.md) §3.

#### 3. The first real write: Color Space

```
p0wr id=0016 v=0000 back=0000 ok=1 side=0
p0wr id=0016 v=0000 back=0000 ok=1 side=0
p0wr id=0016 v=0001 back=0001 ok=1 side=0   ← changed to AdobeRGB, firmware reads back 1
p0wr id=0016 v=0000 back=0000 ok=1 side=0   ← back to sRGB, firmware reads back 0
```

Two criteria must hold together: `back == requested` (the firmware read back what it stored — not a
fake success) and `side=0` (a double snapshot of the 660 B settings block and its mirror window shows
no other field moved). This run: 4 of 4 commits succeeded (`p0wr=4`, `p0wrok=4`, `p0side=0`);
`p9chg=2 03EAF09C:01:00;0613B5B4:01:00;` is that row's own 2 bytes (one in eep, one in the mirror),
not a side write.

> Log archive: the 4 files from 2026-12-11 in `docs/hwlogs/` (`probe3` / `navv18-coldboot` / `navv18-write-final` /
> `navv18-write-navw10`). The raw log of the `navset` level-0 run was not archived; its criteria come
> from `reports/hw-verified-2026-12-11.md` §1 item 9. The two concrete hardware bugs are red-team
> rows #10 / #11 below.

### Payload lineage

```
novahold → navv2 → navv3 → navv4 → navv5 → navv6 → navv9 → navv10 (page-0 read/write)
         → navv11 (page 9) → navv12 (UI task queue) → navv13 (real-time LUT)
         → navv14 (full feature set + three-row readback fix + red-team P0/P1)
         → navv15 (fuse + safe mode + identity gate) → navv16 (atomic fuse)
         → navv17 (fuse retired) → navv18 (whitelist-gated writes)
         → navv19 (site adoption + write-log hardening)
         → navv20 (LUT playback split) → navv21 (strength) → navv22 (exit) → navv26 (combined)
         → navv28 (LUT pass-through) → navv31 (Fn2) → navv32 (slots) → navv33 (merged)
         → navv34 (fast Fn2 sampling; on hardware) → navv35 (per-boot signature; not on hardware)
```

| Payload | Added over the previous one | Artefact |
|---|---|---|
| `novahold` | English baseline: frozen presentation + NOVA UI (a Chinese variant `NOVAHOLD_ZH` followed) | `artifacts/GX9LDR_NOVAHOLD_ZH.BIN` 196,404 B / `7a5a43b3…` |
| `navv2` | value editing + persistence (`NOVAUI.CFG`) | 201,172 B / `32310fd3…` |
| `navv3` | 4 pages + accent colour | 204,448 B / `d8b45b77…` |
| `navv4` | 6 pages / 28 rows / 121 values; `OSDOFF`; fixes paging-while-editing and the first-save default | 207,792 B / `c73e051c…` |
| `navv5` | `MUTEKEY=1` (mute the camera's key publisher) | 208,780 B / `aeba46c0…` |
| `navv6` | 9 pages / 47 rows / 147 values; read-only Language row; `GX9S` self-check trailer + CRC32 | 211,008 B / `3deaf5a6…` (build output, not published in the repo) |
| `navv7` (branch) | SMP cross-core I-cache broadcast + `MUTEKEY=2` selective mute | 213,496 B / `a279e128…` |
| `navv8` (branch) | six UX fixes (`*` preview mark, visible edit mode, no fake clock/keys…) | 211,952 B / `e539a16c…` |
| `navv9` | **product build**: navv7's SMP + navv8's UI merged | 214,440 B / `1df755df…` |
| `navv10` | navv9 + camera page-0 real read/write (the `Camera` page) | 221,448 B / `8a390f05…` |
| `navv11` | + camera page 9 real read/write (17 read / 16 write paths); camera pages 2/3 explicitly downgraded to preview-only | 229,840 B / `08d1b7c0…` |
| `navv12` | + UI-task queue (`ui_wake` / `UIHOOK` / `UIQ`): level-2 commits can run in the camera's own UI task | 232,736 B / `f575485f…` |
| `navv13` | + real-time 3D LUT: single-site hook at `0x0403F31E`, 729 nodes → 2916 B section, flags `0x07`, mode 7 | 236,668 B / `d5100dfe…` |
| `navv14` | navv13 + page-0 readback fixes (`0x07`/`0x36`/`0x7C`) + `0x1A` monotonic gate + red-team P0/P1 (664 B side-write audit, fatal aborts, pixel-guard retry) | 238,820 B / `146fdc99…` |
| `navv15` | + fuse + safe mode + identity gate (IDGATE): check the site words before installing | 240,860 B / `ce622620…` |
| `navv16` | atomic fuse (two slots + ledger) | 243,692 B / `95ff1a5f…` |
| `navv17` | **fuse retired**: this FAT has no fsync/rename, so a cross-boot fuse cannot be made reliable; replaced by a RAM-only late-frame guard + physical recovery (pull the card / delete the BIN) | 239,712 B / `a559b7df…` |
| `navv18` | + **write gate**: of 38 measured write paths only 13 whitelist rows are opened (6 page 0 / 7 page 9; 12 with `WHITELIST_STRICT=1`); non-whitelisted rows never call the dispatcher, with a side-write double check | 243,332 B / `effaaf29…` |
| `navv19` | navv18 + **site adoption** (our own hook word left by a previous run is adopted, `cleaned=1`, instead of `REFUSE`) + **write-log hardening** (each commit saves exactly once before returning, the `when=final` summary is rewritten every 200 frames, success toast `Wrote OK`) | **243,680 B / `c737e1bd…`** (**navv19 has not run on hardware**) |

> `navv7` / `navv8` are two parallel branches off navv6, not replacements for it; navv9 merges both.
> `navsub` is a standalone experiment (9,712 B / `88cbc4d0…`, 202 assertions) testing whether a
> synthetic `sub` table can get `0x7C` through the level-2 gate; it is **not** in the product chain.
>
> **The LUT era (navv20–navv35) is not listed version by version**: see `reports/navv20-2026-12-11.md`
> … `reports/navv35-2026-12-12.md`. Three parallel lines; do not mix them:
> **navv34** (270,824 B / `ac918b7d…`, navv31 + 5 ms fast Fn2 sampling) **has been on hardware**;
> **navv35** (271,364 B / `7856a7c0…`, navv31 + a fresh signature every boot) is offline-only evidence;
> **navv33** (271,920 B / `9d098472…`, navv32’s 8 slots + navv31’s Fn2 + navv28 pass-through) is also
> offline-only. The hardware LUT result comes from **navv28** (268,616 B / `3d3e56aa…`, live view + JPEG)
> and **navv34** (Fn2 opens the menu).

### How it works

```
SD card                    flash (one-time flash)                  RAM
┌──────────────┐   ┌─────────────────────────────┐   ┌────────────────────┐
│ GX9LDR.BIN   │   │ 0x0407D030 was: bl 0x0407C8EE│   │ 0x00A13000 payload  │
│ (NOVA + menu)│   │          now: bl 0x03E9F000 │   │                    │
└──────────────┘   │ 0x03E9F000  152 B stub:     │   │                    │
                   │  fs_open→fs_read→check magic│   │                    │
                   │  →cache flush→blx payload   │   │                    │
                   └─────────────────────────────┘   └────────────────────┘
                                  ↑ runs from the firmware's own card-mount callback
```

1. **One-time**: flash a self-built firmware package that changes a single `bl` at `0x0407D030`
   to point at our 152 B stub. The whole image differs from stock Ver.1.5 by **4 places / 189 B**,
   but only **5 B are semantic** — the 4-byte `bl` plus a 1-byte version stamp; the other 184 B
   sit in holes that are all `FF` in the stock image and overwrite nothing. Rollback is flashing
   the official 1.51 from a card (the firmware-side version gate is statically proven to be a no-op).
2. **Every card insertion**: the card-mount callback enters the stub, which reads `GX9LDR.BIN`,
   checks the `GXLD` magic, and the payload entry then verifies the 40-byte `GX9S` trailer
   (length / ABI / firmware / CRC32) before flushing caches and branching in. **Any failure
   falls through to the original function** — the camera behaves exactly as stock.
3. **Display takeover**: the payload hooks the EGL swap funnel at `0x0480A442`, freezes the
   presentation, composites its own frame, and writes back through the caller's `*out`. On exit it
   restores the original 4 bytes and invalidates I-cache.
4. **Menu**: navv9's 9 pages / 47 rows / 147 values; navv10 adds camera page 0 as the `Camera` page;
   navv11 appends camera page 9 (real read/write) and camera pages 2/3 (preview only).
   Read: `p_peek16/8/32(mirror+off)`. Write: fill `G_BLOCK` (`0x0613B0E0`) → `p_call(0x04270043)`
   with `level=2` → the firmware's own case body → **read the field back**. Nothing writes a field
   directly: bitfields go through the firmware's `bfi` read-modify-write; but "neighbours never
   move" is not verified for all six (`0x8D` writing bit26 changes the whole word to the `eep_fix`
   value — see the red-team bitfield audit). A failed write shows the value that came back instead
   of pretending success. `0x1A` ISO Limit has a **monotonic gate**: a single shot does not write
   by design; with `L1A2STEP=1` the payload first pokes one byte `0x0613B717=0x2B`, then commits,
   and both copies must read back equal. **Since navv18 there is a write gate**: of the 38 measured
   write paths only 13 whitelist rows (6 page 0 + 7 page 9) reach the dispatcher; every other row
   **does not write `G_BLOCK` and does not call the dispatcher** when SET confirms, logging
   `ok=0 why=notwhitelisted class=<blacklist|waitbench|unproven|preview>` and marking the value with
   `*` plus a help line. Whitelisted commits still run navv14's 664 B side-write audit and roll back
   with the original value the moment it sees a side write.
5. **Commit evidence no longer waits for Fn2** (navv19): `p0_commit()` / `p9_commit()` save the
   write log **exactly once before returning** on success, whitelist refusal, side-write rollback,
   range/gate and UI-task timeout; the success toast is `Wrote OK`; every 200 suppressed exchanges
   rewrite the `when=final` summary in `NOVAHOLD.LOG`. "Powered off without pressing Fn2" no longer
   means "the log is gone".
6. **Key mute** (`MUTEKEY`): `0` off; `1` patches the key publisher entry `0x041B4EE4` to
   `movs r0,#1; bx lr` (the camera stops stalling on every key); `2` selective — only
   ↑↓←→/SET/BACK are swallowed, the shutter, AE-LOCK and power keys are kept.
7. **Overlay off** (`OSDOFF=1`): clears `v[8]` of the LCD visibility word (`+0x1CC` bit0).
   `v[7]` is our own frame — **touch it and the screen goes black**.
8. **Real-time LUT** (navv13/14): hooks the single `bl` call site at `0x0403F31E` (**not** a function
   entry), packs 729 nodes in NOVA's 8-sublattice order into **2916 B**, writes them into GX9's LUT
   section (`image+0x14E4`) with flags `0x07` and mode 7; with `LUTHOOK=1` the relay calls the
   firmware's own `0x0403E990` on every push. `LUTPROBE=1 LUTHOOK=0` is a zero-write probe.
9. **UI-task queue** (navv12/14): with `UIHOOK=1 UIQ=1`, page 0/9 level-2 commits are queued into the
   camera's own UI task; `ui_wake` sends `{0xC1,0xE8,0xE8004,0,0}` (the block the firmware builds at
   `0x03F6D638`). A 1500 ms timeout fails honestly and shows the value read back.
10. **Every code write goes through the SMP door** (since navv7): `IRQ_LOCK → write → cross-core
    I-cache broadcast` (19 instructions), instead of assuming the other core is not executing it.

> **Baseline firmware**: official **Ver.1.5** (2020-07-21). The download `GX9__V15.zip` is
> 100,196,752 bytes; the extracted `GX9__V15.bin` is 102,538,240 bytes, sha256 `c08354c9…b801`,
> with header version word `0x0151` (BCD — an internal 1.5.1 stamp, which the community also calls
> "1.51"). Every change here is a delta against that image.

### Putting it on the camera

> **This section is the menu line’s (navv19) historical procedure.** To try the real-time LUT today,
> go straight to [Using the real-time LUT](#using-the-real-time-lut).

> **First time on the camera: the zero-write card first, then the write card**:
> `probe v3 - safe` → `settings read` → `navv19 - zero write` → `navv19 - minimal write`.
> The first three are read-only / zero-write; only the last may change the camera (RAM only).

1. Build: `sh port/gx9/navv19/build_navv19.sh` → `out/GX9LDR_NAVV19.BIN` (243,680 B, 921 assertions).
   Rename it to `GX9LDR.BIN` and copy it, `out/NOVALANG_NAVV19.BIN` (75,008 B, rename to
   `NOVALANG.BIN`) and a `NOVAHOLD.CFG` to the card root. Ready-made cards can also be produced with
   `python port/gx9/navv19/mk_cards_navv19.py --force`
   (`GX9卡-navv19-写-最小` / `GX9卡-navv19-零写`).
2. Power on the camera, insert the card — about 5–8 seconds later the screen becomes the NOVA menu.
   (The first boot after a cold start may not load; see “Known limitations”. **A hot-plug or a second
   boot is more reliable.**)
3. **↑/↓** select a row, **MENU/SET** enters edit and confirms, **Fn2** / **AF-AE LOCK** exits,
   **←/→** flips pages.
4. **Exit with Fn2**: it releases the hooks and writes the final log; since navv19 the summary is also
   rewritten every 200 frames even if you do not. **Powering off does not unload the payload** — the
   GX9's power switch is a soft switch and RAM survives until the battery is pulled, so press Fn2
   before switching off. To clear everything: pull the battery for ≥ 2 minutes.

> The CFG must stay **≤511 bytes** (`p_file_read` only reads `sizeof cfgbuf - 1`; longer files are
> truncated). Filenames must be 8.3. Each
> payload has its own CFG name (`NOVAHOLD.CFG` / `NAVSET.CFG`) — **do not rename them**.
> `OSDOFF` / `MUTEKEY` / `UIHOOK` / `UIQ` / `LUTHOOK` / `LUTPROBE` / `L1A2STEP` default to 0;
> change one at a time. `REAL` / `P9REAL` default to 1, but the two navv19 cards only enable the
> verified `OSDOFF=1` and turn LUT / mute / page 9 / the UI queue off; the write card adds `REAL=1`,
> the zero-write card `REAL=0`.
>
> **Do not switch versions in one boot**: after running navv13+, inserting an older card makes the
> old payload fail-closed `REFUSE` at the main hook install (it writes nothing). Press Fn2 first and
> then **pull the battery for ≥ 2 minutes** (powering off does not clear RAM).

### What one flight can verify

A "flight" is one card insertion, a few button presses, and the logs copied back. The jobs are
fixed: **the early cards are read-only / zero-write and answer "what is this machine like right
now"; the last one answers "can we actually change it?"**

| Order | Card (payload) | What it verifies | Criteria (log / screen) |
|---|---|---|---|
| ① | `probe v3 - safe` (navprobe3, `MYMENU=0`) | the machine is clean: all four patch sites are original, the My Menu list is empty, the page-0 row table and the "firmware rebuilds My Menu" call edge exist | `presitcode=…:0` ×4; `mylist=FFFF/…(23)`; `mybuild=… ok=1`; `done=1 ovf=0 logfail=0` |
| ② | `settings read` (navset, `L2SET=0`) | the firmware's own level-0 read channel answers us; the page-0 row table has the expected shape | `rdsum n=3 level1=3 valnz=0 ok=3`; `row i=0 id=000C st=4 ty=1 sub=05EB0E98 nv=4`; no `l2write`, `done=1 l2set=0` |
| ③ | `navv19 - zero write` (`REAL=0`, everything else 0) | the payload installs, takes the screen and pages, and **writes not a single byte** (`REAL=0` is byte-identical to navv18's zero-write, which in turn matches navv17) | `verdict=HOOKED…`; **no `real=` / `wl=` field** in the log; no `NAVW10.LOG` on the card; `done=1 ovf=0 logfail=0` |
| ④ | `navv19 - minimal write` (`REAL=1`, `P9REAL=0`, `LUTHOOK=0`, `MUTEKEY=0`, `OSDOFF=1`) | page-0 real read + **whitelist real write + readback**; `OSDOFF` reversible; SMP; side-write audit | `p0rd n=24 map=22 unk=2 none=8`; Color Space → SET → pick AdobeRGB (`v=0001`) → SET: `p0wr id=0016 v=0001 back=0001 ok=1 side=0`; `p0wr=4`, `p0wrok=4`, `p0side=0`; `p9chg=2` is that row's own 2 bytes |
| ⑤ (optional) | `navv14 - LUT probe` (`LUTPROBE=1 LUTHOOK=0 UIHOOK=0 UIQ=0`) | checks the LUT site without changing the picture; **only needed if you want to try the LUT**, and it is the LUT's first card | probe is read-only; `LUT On/Off` enters edit but does not install the hook; criteria in the card's `怎么用.txt` and `reports/navv13-2026-12-09.md` §5 |

> Card ③'s "0 dispatcher / no `wl=`" comes from the unicorn card check in `reports/navv19-2026-12-11.md`
> §3; on hardware, check `done=1` and whether `NAVW10.LOG` exists.

**① probe v3 - safe (read-only)**

- Takes over nothing, hooks nothing, writes not a single byte; it finishes ≈5–6 s after insertion
  and the screen stays as it was.
- Four things to check: `presitcode` all `0`; `mylist` 23 × `FFFF`; `p15` is 23 empty slots + the
  active row `F7 00 04 01`; `mybuild=0413E9D2:0120F9F77AFE … ok=1`.
- Bad values mean: a `1` in `presitcode` means **a previous flight's patch word survived a power
  cycle** (should not happen — stop and investigate before card ②); a `2` means the firmware is not
  the version we analysed. `mybuild ok=0` means the "write 2 bytes, let the firmware copy the row"
  model needs re-checking.
- Parse with `python port/gx9/navprobe3/parse_dump.py NOVAHOLD.LOG`.

**② settings read (read-only)**

- Calls the firmware's level-0 channel three times, **without a single level-1 / level-2 call**, and
  does not take over the screen.
- Criteria: all three reads end with `level=1` (`rdsum n=3 level1=3`), the row table is 32 rows +
  `0xFFFF`, row 0 is `0C 00 04 01 98 0E EB 05`.
- **`val=0000` is expected, not a failure**: level-0 writes `G_ITEM` (the selected row), not
  `G_VAL`. `item_after=000C` is the structural proof that the read path answered.
- If the three reads do not end in `level=1`: check whether `SETTLE` (default 3000 ms) is too
  short, or whether the camera rebooted before the log was written; the log is flushed step by step.

**③ navv19 - zero write**

- The same navv19 BIN with only `REAL=0`: page 10 is not loaded, `p0_*` returns on its first line,
  and frames / log / sites are byte-identical to navv18's zero-write (`test_navv19_equiv.py`,
  75 checks; navv18's `REAL=0` in turn matches navv17).
- Criteria: `verdict=HOOKED` (or `HOOKED-THEN-RELEASED` on a clean exit); no `real=1` / `wl=`
  section in the log; no `NAVW10.LOG` on the card; `done=1 ovf=0 logfail=0`.
- If even this card black-screens or reboots, do not insert the write card; follow
  `reports/recovery.md`.

**④ navv19 - minimal write (the only card that may change the camera, and only in RAM)**

- First look for `p0rd n=24 map=22 unk=2 none=8`: 24 rows read real values, 22 map to a value
  (`0x001A`'s `0x08` shows AUTO and counts in `map`), 2 can only show `?` (`0x0002` / `0x007C`,
  the two GATEs), 8 have no field at all.
- Then try one write: cursor on **Color Space** → SET → pick AdobeRGB (`v=0001`) → SET. The screen
  should show AdobeRGB; the log should contain `p0wr id=0016 v=0001 back=0001 ok=1 side=0`; change it
  back to sRGB for a second line with `v=0000`. **Since navv18 only the six whitelist rows may
  commit**: `0x0016 0x0029 0x0018 0x0090 0x0017 0x007E`. Pressing another row (for example the old
  example `Aspect Ratio` `0x000C`) shows "not opened" and logs `ok=0 why=notwhitelisted class=…` —
  by design.
- A failure looks like `p0wr … ok=0 why=back`: the row shows the **value read back**, and the hint
  row says it did not take. That is by design — rows that cannot be written must say so.
- **664 B side-write audit**: before and after every `p0_call` / `p9_call`, the payload snapshots
  `0x03EAF000..+0x664` and its RAM mirror `0x0613B518..+0x664`; the log line `p9side=<count>
  <addr:old:new;…>` lists at most 16 items, and `p0x=` / `p9x=` count how many other rows also
  changed. If non-zero, the hint row says **"Other rows changed: reboot"** — only pulling the
  battery restores the RAM mirror (powering off does not clear RAM). Today's `0x0016` commit had
  `side=0`.
- The same flight also checks: paging to camera pages 2/3/9 without a black screen or reboot; the AF
  grid disappearing while pressing a direction key (`OSDOFF=1`); `smpsync=` / `smpbit=` / `seal=0` in
  the log. **Keys not stalling needs `MUTEKEY=2`**, which the minimal write card does not enable, so
  this flight does not test it.

**What one flight cannot prove**

- That the **other 12 whitelist rows** (5 on page 0, 7 on page 9) succeed on hardware too — only
  `0x0016` has been pressed as of 2026-12-11.
- That the 16 page-0 write paths left closed really cannot be written: they are **not opened**, not
  disproven.
- That the level-1 screen handover is safe in time.
- That the SMP broadcast really invalidated the other core — today's `smpbit=1 actlr=0x00006040
  smpsync=6` only proves we published as designed.
- That settings survive a power-off: **powering off does not clear RAM** (soft switch) and the
  payload lives until the battery is pulled; whether the firmware persists the settings block to NVM
  is **unverified**.
- That an arbitrary look is colour-correct on hardware: 2026-12-12 verified only the inverting test
  table; the 12 looks, the strength rungs and slot switching have offline evidence only (see above).

### Repository layout

```
port/gx9/            payloads and tooling (C + ARM asm + Python tests)
  novahold/          baseline English menu payload
  navv2/ … navv5/    edit+persist / pages+accent / 6 pages+OSDOFF / key mute
  navv6/ navv7/ navv8/  9-page menu+self-check / SMP+selective mute / UX fixes
  navv9/             product build (navv7's SMP + navv8's UI)
  navv10/            camera page-0 real read/write (generated field table + 466 assertions)
  navv11/            camera page-9 real read/write + pages 2/3 downgrade (636 new assertions)
  navv12/            UI-task queue (571 new assertions)
  navv13/            real-time 3D LUT (493 assertions; packer byte-compared with NOVA)
  navv14/            navv13 + page-0 readback fixes + red-team P0/P1 (702 assertions)
  navv15/            fuse + safe mode + identity gate (862 own assertions)
  navv16/            atomic fuse (two slots + ledger)
  navv17/            fuse retired (RAM-only late-frame guard + physical recovery)
  navv18/            whitelist-gated writes (13 rows open; 668 inherited assertions)
  navv19/            navv18 + site adoption + write-log hardening (921 assertions)
  navv20/ … navv33/  LUT line: playback split / strength / exit / combined / pass-through / slots / merge
  navsub/            synthetic sub-table experiment (202 assertions, not a product build)
  navprobe*/ navset/ read-only probe / level-2 settings read-write experiment
  nandbak/           read-only factory-partition backup
  hookdraw/          diagnostic payload (freeze / damage locator / key capture)
  navlib/            menu library (value store, page definitions)
  nova_ui/           NOVA UI port + Chinese language pack
  cjk/               language pack builder (mklang.py)
tools/                .cube→NOVALUT converter, card builder, LUT-library checks
kit/                 firmware container tools (decrypt / rebuild / call-site scanner) + payload sealing
tests/               cross-module tests (end-to-end card package, doc-number consistency)
reports/             technical reports (firmware map, L2 commit, page 0/9 map, red team, recovery)
docs/                document index + capability matrix + quality method (`docs/QUALITY.md`) + **the user manual `docs/USAGE.md`**
docs/hwlogs/         raw hardware logs (4 from 2026-12-11 + 1 LUT log from 2026-12-12)
docs/lut_on_1*.png   hardware LUT evidence photos (LUT on / re-inverted)
docs/lut-looks-preview.png  offline preview of the 12 looks (synthetic chart)
artifacts/           released payloads + language pack + example CFG
verify_all.sh        one command to run every gate
```

`docs/CAPABILITY-MATRIX.md` is not hand-written: `python docs/gen_capability.py` renders it from
`out/page0-map/items.json`, `port/gx9/navv10/README.md`, `nav_pages_v8.c` and
`port/gx9/navv19/whitelist.c`, and refuses to write if its six sources disagree — including
`artifacts/GX9LDR_NAVV19.BIN` vs the navv19 report (size/sha/assertions), the `docs/hwlogs/` write
log, and the navv18 report's 13/3/7/2/13 classification. It needs the workspace copy of
`out/page0-map/items.json` (the repo does not contain `out/`).

### Build and verify

Requires clang (ARM target), Python 3, and `unicorn` / `capstone` (offline assertions only).

```sh
sh verify_all.sh                                    # all 48 gates (46 expected PASS + 2 KNOWN)
sh port/gx9/navv34/build_navv34.sh                  # LUT line, on hardware (802 own + 20 parent suites, 2,677)
sh port/gx9/navv33/build_navv33.sh                  # LUT line, 8 slots (1,274+41 own + 20 parent suites, 2,608; not on hardware)
sh port/gx9/navv19/build_navv19.sh                  # menu line navv19 (921 assertions)
python tools/cube2novalut.py --selftest             # LUT converter, 35 checks
python docs/gen_capability.py --check               # matrix agrees with its sources (needs workspace out/)
```

Current state: **48 gates** (35 build + 11 independent tests + 2 ledger/regression; `todo_gate` and
`run_checks` are designed to exit 1 and count as KNOWN). navv12 added 571, navv13 totals 493,
navv14 has 702 own assertions, navv19's five suites total 921, navsub has 202, navv33 has 1,274+41 own
and 20 parent suites totalling 2,608. Every number is traceable to the corresponding `build_*.sh`
output and `reports/`; `verify_all.sh` now contains **48 `run` lines**.

### Safety design

- **RAM only**: the payload has no flash-write path at all. The `0x70` write command and the
  `0x40000000` address range are hard red lines.
- **Every failure returns**: all three failure branches of the loader stub land on the same exit
  that tail-calls the original function; a failed payload self-check returns immediately too.
- **The flash delta is auditable**: 4 places / 189 bytes, of which only 5 bytes change semantics,
  with a byte-by-byte diff report.
- **Mute touches 4 bytes only**: `MUTEKEY=1/2` writes just the key entry word, refuses to write
  anything at all if the site is not the expected bytes (different firmware), and on exit restores
  only its own bytes.
- **A failed write tells the truth**: every write is read back; if the value differs, the row shows
  the value that came back plus "did not take" — no retry, no pretending.
- **Side writes are visible**: every firmware call snapshots 2×664 B of the settings block; silent
  changes are logged, and the screen asks for a reboot when other rows changed (navv14).
- **Tests do not swallow exceptions**: since navv14, `Fw.run()` aborts the suite on `UcError`
  instead of returning it as a status string.
- **Bail out rather than guess**: the display hook passes the frame through whenever geometry or
  pixel checks fail.
- **Write gate** (navv18): of 38 measured write paths only 13 whitelist rows are opened (6 page 0 +
  7 page 9); every other row writes not a single byte on SET and logs the refusal class instead of
  "just trying it".
- **Commit = evidence** (navv19): each commit saves the write log exactly once before returning, and
  the `when=final` summary is rewritten every 200 frames — not pressing Fn2 does not lose what was
  written.
- **Uninstallable**: flashing the official firmware package removes every change
  (`reports/recovery.md` §4).

### Relationship to the other route

A second, independent route on the same body is
[`FuchaZ/gx9-firmware-lab`](https://github.com/FuchaZ/gx9-firmware-lab) (hot-insert + a self-built
signing chain); we use a card payload. The two sides cross-checked each other's addresses and
byte-level findings: no conflicts.

- **Borrowed** (each checked on our side): ① rewriting the key publisher entry `0x041B4EE4` to
  `movs r0,#1; bx lr` makes the camera stop receiving keys — this is navv5/navv9's `MUTEKEY`
  (`verify_sites.py` 22/22 PASS); ② the AVIO output path and its structures really exist.
- **Corrected** (old claims retracted): do not replace a function entry (general risk; replay the
  prologue if you must — it is not "the root cause of their brick"); whether a LUT slot is active
  depends on `avio+0x138` / channel, not on a universal `table[0]==0` gate.
- **LUT packer**: our packer is **byte-identical** to `repo/developer/src/lut3d.c`'s
  `lut3d_pack()` (6 tables × 2916 B). The verification is a **cross-packer comparison**: feed the
  same 729×3 source table to both packers and compare the 2916 B output — not post-pack 729×4
  against pre-pack 729×3.
- **727/729 retracted**: the old "727/729 nodes differ" claim compared the wrong stages. FuchaZ's
  `cube2novaluts.py` source order matches NOVA `cube.c:87 node_rgb()` (`(iy*9+icb)*9+icr`); we
  corrected it in the public issue, and the straw-man assertion in `test_lut3d_pack.py` is gone.
- Details: [`reports/fuchaz-latest-2026-12-09.md`](reports/fuchaz-latest-2026-12-09.md),
  [`reports/navv13-2026-12-09.md`](reports/navv13-2026-12-09.md) §2,
  [`reports/reply6-to-them-2026-12-09.md`](reports/reply6-to-them-2026-12-09.md).
  The two old "avoid" claims in `reports/adopt-or-avoid-2026-12-09.md` are retracted; that file is
  historical only.

## ⚠️ Known limitations (read this first)

This project’s main line is now the **real-time LUT**; the menu port is the second capability. The
truth table for the menu is [`docs/CAPABILITY-MATRIX.md`](docs/CAPABILITY-MATRIX.md) — it lists, row by
row, whether we can really read and really write it. The LUT truth is in “Verified on hardware” above
and in the first rows below.

| Item | Real behaviour |
|---|---|
| **The LUT hardware evidence starts with the inverter, and now includes a real look** | ✅ 2026-12-12: navv28 proved “live view + JPEG” with the inverting table; navv34 proved “tap Fn2 in pass-through opens the menu, effect in 2–3 s, clean exit”; navv36 proved the **teal-orange real look on both ends** at 20:33 (`apbl=18574`). **❌ The colours of the 12 looks, the 8-slot switch, changing `LUTSTR` from the menu, the playback split and RAW all have offline evidence only** |
| **The first boot after a cold start may not load the payload** | ⚠️ On the first boot after fitting/changing the battery the loader reads the card before the file system is ready; a short read or bad block makes the `GX9S` self-check **return silently** (the only early return in `entry()` that writes no log) — not one byte of log on the card, no change on screen (navv28’s first insertion on the morning of 2026-12-12, [`reports/away-install-bug-2026-12-12.md`](reports/away-install-bug-2026-12-12.md) §1.1, [`reports/lut-boot-timing-2026-12-12.md`](reports/lut-boot-timing-2026-12-12.md) §4 M1). **Workaround**: a second boot (no battery pull) or a hot-plug (section 0 of “Using the real-time LUT”). navv35 fixes the firmware-gate side with a fresh signature per boot — 🧪 offline, **not on hardware**. **2026-12-13 correction (B)**: GX80’s source waits **4000 ms of silence** after a card is inserted (`CARD_SETTLE_MS`, `fw.c:102`) before touching the file system, and “retries” by entering again on every mount rather than looping; our loader stub has no such wait ⇒ **“first boot after inserting the card does not load” is most likely “did not wait 4 seconds”**. The Windows `Full Repair Needed` report from 12-12 is a **separate** card-hygiene hazard (the camera hangs mounting such a card); after an in-camera format the first-boot skip **still** reproduced (5th time) ⇒ a bad file system is **not** its root cause |
| **Fn2 short-press sampling is not reliable yet** | ⚠️ In pass-through the camera’s own UI reads the same key word, so a ~100 ms tap can fall exactly between two of our samples (that card: ≈43 ms per swap, ≈23 Hz) and be **lost entirely**: on 2026-12-12 afternoon, two Fn2 presses on the navv31 card never opened the menu (`suppressed=0`, [`reports/navv34-2026-12-12.md`](reports/navv34-2026-12-12.md) §2.1 / §2.4). navv34 adds a 5 ms fast-sampling task and the menu now opens on hardware (`awaytap=1`), but **that is a single press, not enough samples**. **2026-12-13 root cause (A, from the navv40 log)**: our `away_kp_press` is **one latch, not a queue**; that flight had 84 exchanges in 15.455 s (≈184 ms each), so two taps between two exchanges collapse into one event — the field report “I have to press several times to turn one page”. Upstream GX80’s answer: **a 32-deep ring + 0→1 edges only + clear the whole `ks[0]/ks[1]` word while the menu is open + replay a short press for 8 scans** (repo `fw.c`); navv42 (in progress) implements that shape offline, **not on hardware**. Workaround: tap more slowly / press and release clearly, or hold a direction key |
| **`navv40` LUT regression (located, awaiting hardware)** | ⚠️ On hardware the film picker UI worked (`ui=Film rows=12`), but **`apbl=0`** and the picture did not change. Root cause (A): the card’s `NOVAHOLD.CFG` is **616 B**, past the old **511 B** read buffer, so `AWAY=1` was truncated away ⇒ the flight ran as `AWAY=0` and the install-time arm never ran. navv41 fixes it (2048 B buffer, `cfgtrunc=1`, arm gate `AWAY\|LUTARM`, three-tier table fallback, `HOLDMAX`), **1104 offline assertions, not on hardware**. Workaround: use a navv36 card, or trim the CFG below 511 B (keep `AWAY=1` inside the first 511 B) |
| **The cost of “OSD fully off”** | ⚠️ We are switching back to **whole-session `OSDOFF=1`** (upstream NOVA keeps the camera overlay planes off for the whole time it owns the screen; teammate FuchaZ uses whole-session `OSDOFF=1` on GX9, with a hardware record `osd0=0x10001C40→0x10001C41`). The camera’s **battery / shutter / focus frame / level gauge / histogram** are all gone (the user agreed). **Our own card has not run this yet**; if you only want it inside the menu, use navv38’s `OSDMENU=1`, or `OSDOFF=0` to revert. Do not treat “no camera icons in the live view” as a fault |
| **Card file system (exFAT)** | ⚠️ A card that Windows reports as `OperationalStatus: Full Repair Needed` **hangs the camera on mount** (write icon spinning, frozen picture; pull the battery). **Standard fix: format in the camera** (Panasonic also requires re-formatting a card formatted on a PC); **always “safely eject” before pulling the card**. This is not the root cause of the first-boot skip (it still reproduced after formatting), but it makes every experiment uncontrolled |
| **Menu hold limit (old 60 s)** | 🧪 The self-added **60 s auto-exit is gone**: upstream NOVA has **no idle timer** (`menu.c`), only a 1.5 s heartbeat watchdog; navv41 introduces `HOLDMAX` (default 1,800,000 ms = 30 min) as the ceiling for `HOLD=`. Not hardware-verified; old cards still release per their own `HOLD` |
| **Crash → automatic reboot loop: remove the battery and the card together** | ⚠️ Repeated reboots power the IBIS (stabiliser) again and again, with a **clicking / dull thud**. The other route’s README (`Mujito123/NAJMAH-GX9`) warns that such a loop needs **battery and SD removed together**, or the IBIS hardware may be damaged. **This is a competitor’s self-report with no known instance (⚠️ grade C), but the price is too high not to treat as the worst case**: pull the battery to cut power, then remove the card; both must be out before the next power-up. See [`docs/USAGE.md`](docs/USAGE.md) §11. **Update 2026-12-13**: our own boot loop has two root causes — a reset ≈1 s after install (KI-06: the task context and `entry()` share an unlocked file stream) and **the previous flight's leftovers killing the next boot** (KI-07: fixed offline by navv47's boot guard); the "fuse" never stopped it before (KI-08: the counter sat inside the `program` segment and was rewritten every boot) |
| **9³ = 729 nodes is the hardware ceiling, not "we skipped 17³"** | ⚠️ A 33³ `.cube` must be resampled to 9³ (9/33 = 27% of the samples per axis) and strong looks get coarser mid-tones. **This is a hardware limit**: the uploader `0x0403E828` has exactly eight immediates (sum = 729), `0x04046828` clamps every segment to 500 B = 125 nodes = `⌈9/2⌉³`, and a bank has three registers with no dimension field ⇒ **17³ / 33³ cannot be carried** (derivation and evidence levels in [`docs/LUT-PIPELINE.md`](docs/LUT-PIPELINE.md) §5.7; "does the silicon have an unused larger mode" is still C, not disproven). What we *can* do is change **how the 729 nodes are computed**: least-squares fitting (`--fit`) lifts 48 looks by **41.75 → 43.10 dB** on average (max +5.22), with a `psnr9_fit ≥ 24 dB` entry gate (S-Log3’s 19.90 dB is flagged). All of these are **offline numbers, not on-camera gains** |
| **RAW does not carry the LUT** | ⚠️ No RAW shot was taken on the GX9. The official semantics of Panasonic’s Real Time LUT on sibling bodies (the S9/S5II generation) is “LUT cannot be applied to RAW; in RAW mode it only applies to live view and playback thumbnails” (S5II manual; see `reports/other-bodies-lut-2026-12-12.md`). The GX9 is expected to behave the same; **unverified** |
| **Playback does not colour twice** | 🧪 offline: navv20 splits by caller LR; the playback path (`LR=0x0403E07A`) clears the section’s flags/value/mode to 0 without writing nodes, and the next live-view apply writes mode 7 back. **Not on hardware** |
| **Colour accuracy of strong looks** | ⚠️ The inverter is a mathematically decidable probe; it does not prove that an arbitrary look’s skin tones, highlights or gamut edges match the preview on hardware. The preview uses an interpolator model inferred from `lut3d.h`, not one read out of the firmware |
| **Mixed Chinese/English in the menu** | ⚠️ The language packs were never merged — **three partial packs**: navv34’s default old pack 75,008 B; the film card’s 80,736 B pack (shared `zh.txt` + navv8 extras + navv39’s 20 film strings, but **not** the LUT rows); and the dedicated 145-entry pack 95,744 B (contains `LUT 开关/选择/强度`). So on the film card `LUT On/Off` / `LUT select` / `LUT strength` are still English. **84 visible strings remain English** (82 symbols/numbers, 2 deliberately untranslated; `reports/i18n-lut-2026-12-12.md` §0). Function is unaffected; the fix is to merge the three packs, not done |
| **We never write flash** | ✅ The payload has no flash-write path. Four exit triggers (hold Fn2 ~2 s / the `Exit NOVA` row / BACK + AF/AE held 2 s / the card-gone watchdog) share one release path; `Restored: OK` means stock again. Pull the battery for ≥2 minutes to clear RAM; a later boot without the card is stock. **Since navv22, pulling the card also exits after about 2–4 s** (`EXITWATCH=1` by default) |
| **Page-0 writes: only 6 whitelist rows open** | ✅ All 38 write paths were really dispatched once: CLEAN **13** / SIDEBAR **3** / ABORT **22**. Of page 0's 22, only **6** pass the gate: `0x0016 0x0029 0x0018 0x0090 0x0017 0x007E`; the other 16 **do not write `G_BLOCK` and do not call the dispatcher** on SET, logging `ok=0 why=notwhitelisted class=…`. **Only `0x0016` has been pressed on hardware** |
| **`0x000A` / `0x001A` blacklist** | ⛔ Committing silently changes other settings and the write-back does not undo it: `0x000A` clears `0x061381FA/FB/201` (3 B), `0x001A` sets `0x03EAF066`/`0x0613B57E` to `0x2B` (4 B). Refused since navv18 with the toast "Changes other settings: not opened"; `L1A2STEP=1` no longer opens `0x001A` either |
| **The other 14 page-0 rows** | ⚠️ 13 rows have an unmodelled handler tail (page 0's share of the 22 ABORTs) + `0x0007`'s value encoding is unproven → refusal classes `preview` / `unproven`. The menu marks the value with `*` and explains in the help line; **refused is not the same as proven unwritable** |
| **`0x0007` (Stabilizer)** | ⚠️ Row `state=2` (the camera greys it out) and the value encoding is unproven (writing 1 reads back 4, writing 2 reads back 5) → not opened on page 0 or page 9, **not counted as "writable"** |
| **9 `sub==0` rows** | ⚠️ Only open the native menu (level-1): `0x02 0x32 0x55 0x46 0x7C 0x47 0x53 0x84 0x13`. `0x7C`'s readback is fixed (`eep+0x88` bit9) but the `sub=0` gate remains — SET **opens the camera's own UI**, it does not commit a row; `navsub` only proves offline that a synthetic 24 B sub table passes. **The handover timing is unproven**; press Fn2 if it does not come back (powering off does not clear RAM) |
| **Page 0's 8 field-less rows** | ⚠️ Show `?` + a trailing `*`; SET takes level-1 to the native UI (`0x001F`'s case body is a no-op and goes native too) |
| **Page-9 writes (`P9REAL=1`)** | ⚠️ **7 whitelist rows** (`0x0029 0x00A4 0x007E 0x0035 0x002D 0x0022 0x007F`), **never on hardware**; the other 9 are refused (1 blacklist / 7 waitbench / 1 unproven). `WHITELIST_STRICT=1` drops `0x0022` → 12 rows, also never on hardware |
| **Page-9 reads** | ✅ (offline) 17 rows read, 16 write paths; `0x0008` has a field but `sub==0` → `?`, read-only; 4 `sub==0` + 2 no-op rows (6) take level-1. **Never read on hardware** |
| **Offline closure wording for pages 0/9** | ⚠️ Of 16 real firmware calls only **8 complete** in unicorn (8 abort); **"16/16 closure" is retracted — the actual figure is 8/8 closure** (closure = completed and read back equal). `abort8` / `sidebar-whitelist` classify all 22 aborts as simulator-side (null payload pointer / NEON `vpush`), not firmware refusal |
| **664 B `eep_fix` block reload** | ⚠️ Some commits make the firmware reload `0x03EAF000..+0x664` wholesale into the mirror: `0x007B=1` changes **10 B**, `0x002A=1` changes **21 B** (simulator numbers); the red team measured 33–35 B of non-original bytes on a real dump — the two sets cannot be carried over (the simulator aborts at UI teardown), same mechanism. Since navv14 `p9side=`/`p0x=`/`p9x=` record it and roll back on a side write; **today's `0x0016` commit had `side=0`**, the rest has not been on hardware |
| **`MUTEKEY=2` (selective mute)** | ⚠️ **code ready, never on hardware**: only ↑↓←→/SET/BACK are swallowed; shutter / AE-LOCK / power are kept |
| **UI-task queue (`UIHOOK=1 UIQ=1`)** | ⚠️ **code ready, never on hardware**: level-2 inside the camera UI task and the 1500 ms timeout have no hardware evidence; on UI stutter, set `UIHOOK=0` first |
| **`L1A2STEP=1`** | ⚠️ never on hardware; since navv18 `0x001A` is blacklisted, so this switch cannot open it any more |
| **Camera pages 2/3 (53 rows)** | ⚠️ **preview only**: confirming only changes our own `.bss`, not even the card; with `P23L1=1` SET only sends level-1 to open the native UI |
| **NOVA pages 2–9 (43 rows)** | ⚠️ **display only**: no card write, no camera change; trailing `*` + "preview only" help |
| Language row / the other 3 rows on page 1 | ⚠️ the Language row records only, it does not switch the UI (the card's pack carries Chinese only); page 1's 3 rows write `NOVAUI.CFG` (the file was seen on hardware on 2026-12-08, **not part of the 2026-12-11 ten**) |
| **The GX9 power switch is a soft switch: powering off does not clear RAM** | ⚠️ The payload survives "power off" until the battery is pulled (≥ 2 minutes). **Do not switch off while looking at the menu — press Fn2 (navv19) or hold Fn2 for ~2 s (navv33/LUT cards) to release first**; otherwise the patches stay in RAM and the next new card is refused by the identity gate (since navv19, our own hook word is adopted with `cleaned=1` and the run continues; a wild value still `REFUSE why=0x35`) |
| Edit mode | ✅ (offline, pixel evidence) since navv8: yellow frame + `>` cursor + hint row |
| Version switching | ⚠️ navv11/12's `slot_is_our_stub()` does not recognise navv13's 8 B trampoline: running navv13+ first and then an older card fails closed with `REFUSE` (writes nothing). Press Fn2, then pull the battery for ≥ 2 minutes |
| **Power-off / settings persistence** | ⚠️ **unverified**: the payload does not write flash, but the settings block lives in RAM and the firmware may persist it (treat it as possibly persistent). The real write only proved "the firmware accepts it and reads back equal", not that it survives a power-off |
| **Menu-line hardware coverage** | ⚠️ Only the 10 items in [Hardware verification milestone](#hardware-verification-milestone); navv19 itself, page-9 writes, `MUTEKEY=2`, the UI queue, `WHITELIST_STRICT=1`, `L1A2STEP` and the NAND backup have **never been on hardware**. LUT coverage is the first row above |
| 4 GX9-only ids | ⚠️ `0x5B` / `0x90` / `0x8D` / `0x85` have no name; they show the raw code, **we do not invent one** |

> The old line "pages 1–5 are display only" was the 6-page era. Since navv6 the content pages grew
> to 8, so the accurate statement is "NOVA pages 2–9 (43 rows) are display only"; page 1's three
> rows write our own `NOVAUI.CFG`. The old "nothing from navv4 onward has been on a camera" is
> obsolete as of 2026-12-11: **navv18 ran on hardware, 10 items passed** — everything outside those
> 10 is still offline.

## Red team and self-correction

On 2026-12-09 there were two independent red-team rounds. They do not read my summaries — only
bytes, logs and re-computation scripts. Below are the **claims they overturned**, not a scorecard.
Each keeps "old claim → what was actually true → current status", because deleting a mistake is
worse than admitting it. Hardware added three more on 2026-12-11 (#10–#12): two engineering /
experiment-design errors and one criterion over-generalisation. Hardware added #13 on 2026-12-12:
a static call graph turned “no write site” into “impossible”, and the camera disproved it.

| # | What we used to say | What was actually true | Current status |
|---|---|---|---|
| 1 | "`0x07` / `0x36` / `0x7C` cannot be written; unprovable offline" | `0x07` / `0x36` **wrote successfully**; we read back fields the firmware derives from the stored value: `0x07` lives at `eep+0x6A` (`mirror+0x38F2` is the `1→4 / 2→5` effective code), `0x36` at `eep+0x84` bit19. `0x7C`'s readback should also use `eep+0x88` bit9, but its `sub=0` gate remains, so SET still opens the native UI | navv14 moves the readback to the stored field and demotes the derived value to `eff=` (see `test_navv14_row3.py`); `0x7C` is still not a commit row; on 2026-12-11 only `0x0016` was pressed, these three still have no hardware press |
| 2 | "`0x1A` single-shot failure is a bug / an external read blocks the write" | It is a **monotonic gate**: it writes only when the current value ≥ the requested value. All 11 dumps have `0x08`; all 8 legal values are greater, so a single shot does not write by design | navv14 reports `ok=0 why=monotonic` + "Clear ISO limit first"; with `L1A2STEP=1` it pokes one byte `0x0613B717=0x2B`, then commits, and both copies must read back equal |
| 3 | "`0x205C` is the LUT section" | `0x205C = 0x14E4 + 0xB78`, an adjacent block; the LUT section pointer is `image+0x14E4` | corrected; `lut-debug` / `muyky-audit` were rewritten around `0x14E4` |
| 4 | "the two packers disagree on node order; 727/729 nodes differ" | **We compared different stages**: post-pack 729×4 vs pre-pack 729×3 source order. FuchaZ's `cube2novaluts.py` source order matches NOVA `cube.c:87 node_rgb()`; our packer is **byte-identical** to `repo/developer/src/lut3d.c` (6 tables × 2916 B), verified by cross-packer comparison | retracted publicly; the straw-man assertion in `test_lut3d_pack.py` is gone |
| 5 | "we hit an SMP I-cache incident in our own payload" | **Not true**: we never installed the navv7+ hooks on hardware; it was **static audit + a third party's experience**, not our own hardware incident | corrected publicly; the conclusion (local-only invalidation → must broadcast) stands, the fix is in navv7+; on 2026-12-11 navv18 really published on hardware (`smpbit=1 smpsync=6`), but "the other core's stale instructions are really gone" is still not directly verified |
| 6 | "camera pages 0 / 9 closed the loop 16/16 end-to-end" | All 16 real firmware calls **abort before the handler returns** in unicorn; the test's `Fw.run()` swallowed `UcError` into a return value. With two MMIO pages mapped: 8/16 complete, 8/16 still abort; the 8 that complete all read back equal | **"16/16" retracted; "8 complete / 8 abort / 8 closure"**; navv14 makes aborts fatal |
| 7 | "`0x7C` can already really write" | only the **readback** was fixed; the `sub=0` gate remains, SET still opens the camera's native UI, so it is not a commit row | corrected; `navsub` only proves offline that a synthetic sub table passes the gate; never on hardware |
| 8 | "the LUT is not our requirement, we can skip it" | **Wrong**: NOVA's Looks / Film are built on the 3D LUT; without it the NOVA menu is incomplete | accepted; navv13 ships a real-time LUT (hooks a single `bl` call site, not a function entry) |
| 9 | "`flags 0x05` is the root cause of their wrong colours; must use `0x07`" | bit1 is a real control bit (grade A), but "0x05 is chroma-only, 0x07 is complete" comes from upstream docs / third parties; upstream code itself writes `0x05`, and Muyky says `0x05` works fully on a GX9 — **we quoted his evidence backwards**; causality is unproven | corrected: `0x07` is a direction, not a proven root cause; run a pure-luma A/B before changing production flags |
| 10 | "the identity-gate constant is `0x2DE9F041`" | The 4 bytes at `0x04270042` are `2D E9 F0 41`; read little-endian the constant must be **`0x41F0E92D`**. With the byte order reversed all three level-0 reads were never sent (`why=0x31`) — and worse, **the offline test's stub was reversed too, so the suite was green** | fixed; the criterion is now `item_after` + `level=1`, and stubs must take the constant from the firmware bytes. Hardware exposed it first |
| 11 | "one card may enable three new features at once (`LUTHOOK` / `MUTEKEY` / `P9REAL`)" | Hardware crashed at install with no log. Switching to a minimal card with only `REAL=1` passed first try. **Experiment-design error**: changing several variables at once makes the failure unattributable | rule adopted: **one card changes one variable**; the navv19 minimal-write card is `P9REAL=0 LUTHOOK=0 MUTEKEY=0` |
| 12 | "`back == requested` can be the criterion for every page-0 write path" | `back` is the field the firmware reads back: only a **stored** field (e.g. `0x0016` → `mirror+0x9C` / `eep+0x9C`) equals the request. `0x7C` / `0x07` / `0x36` used to be read back from **derived** fields (`mirror+0x38F2` is the `1→4 / 2→5` effective code, etc.), so today's write criterion holds for `0x0016` only | navv14 moved the readback to the stored fields; the 13 whitelist rows are judged by "this row's own bytes + side-write bytes restored". Same trap as #1 / #7, in a new form |
| 13 | “The capture chain’s static call graph contains no bank write site ⇒ the JPEG cannot carry our look” | **Disproved by hardware**: with the same inverting table the live view is fully inverted and **the JPEG is inverted too**. The install line shows `lutf=1 apbl=1`, but navv28’s pass-through branch never rewrites the log, so the runtime count is unavailable. Which consumer reads it, and in what order relative to `0x041C7E80`, is still unknown | “JPEG impossible” retracted; a static call graph can only offer candidates, never prove impossibility. See the errata in `reports/lut-capture-2026-12-12.md` — its “apply ran once” inference should also be withdrawn as an install-line reading |

> Full red-team reports: [`reports/redteam-navv11-2026-12-09.md`](reports/redteam-navv11-2026-12-09.md)
> (navv11 P0/P1/P2) and [`reports/redteam-claims-2026-12-09.md`](reports/redteam-claims-2026-12-09.md)
> (27 overclaims, 6 P0). Disposition is in the 12-09 late-night section of `CHANGELOG.md`.

## Compatibility and licence

- Target: **DC-GX9 (verified on the China-market unit)**. Other GX-series bodies may work but are
  **unverified**.
- UI layer from [NOVA](https://github.com/frxncyyy/nova) (Commons Clause); the port and its build
  outputs **carry the same licence**, see [`LICENSE-NOVA.md`](LICENSE-NOVA.md).
  **Commercial sale is not permitted.**
- This repository **does not contain** official firmware images, firmware decryption keys, or
  EEPROM/memory dumps.
