# gx9-nova-menu


> **并行队友**：`FuchaZ/gx9-firmware-lab` 是一位在本仓库代码树上**并行开发**的队友，
> 他的仓库放着分析与针对本仓库的补丁（`patches/gx9-nova-menu/`）。我们欢迎这些补丁被合入；
> 他的独立发现（例如 LUT 回放路径 `0x0403E07A` 与 DMB/DSB 完成栅栏）已经帮助我们修正过路线。
>
> **第三方项目免责**：本项目与 `FuchaZ/gx9-firmware-lab`、`Muyky/gx9-film-test`、`hoangphi01/novax9`、
> `Mujito123/NAJMAH-GX9` 等**没有任何合作或背书关系**。特别是 `Mujito123/NAJMAH-GX9` 使用了本项目的
> loader base 与头文件，但**作者自述从未上机**，且其 CC0 声明与 NOVA 的 MIT + Commons Clause 不兼容。
> 详见 [`docs/THIRD-PARTY.md`](docs/THIRD-PARTY.md)。**只从本仓库 releases 下载载荷。**

> **[中文](#中文) · [English](#english)**

**在 Panasonic Lumix DC-GX9 上跑 NOVA 菜单 —— 卡上载荷、只碰 RAM、不写 flash。**
*Run the NOVA menu on a Panasonic Lumix DC-GX9 as a RAM-only SD-card payload — the payload never writes flash.*

> 与 Panasonic 无关联。**只在你自己拥有的机器上、自担风险使用。**
> Not affiliated with Panasonic. **Use only on hardware you own, at your own risk.**
> 开始前先读救回手册 / Read [`reports/recovery.md`](reports/recovery.md) first.

---

# 中文

把 NOVA 的界面接管到相机自己的屏幕上（864×480 面板，1:1 无缩放）：中文、上下选行、改值并持久化、
强调色、按键静音、关掉相机的 OSD 叠层。**2026-12-11：第一次在真机上把相机设置写成功**
（Color Space：sRGB → AdobeRGB → sRGB，四次提交 `back == 请求值`、`side=0`）；navv10 之后的离线模型
也在这次飞行里逐项对上（10 项，见「[硬件验证里程碑](#硬件验证里程碑)」）。当前载荷是 **navv19**
（navv18 + 站点收养 + 写日志加固），它本身还没上机。

载荷**没有 flash 写入路径**：代码从 SD 卡读进 RAM。**GX9 的电源开关是软开关 —— 关机不清 RAM**，
RAM 镜像会活到拔电池为止（见「已知限制」）；固件是否把设置块自行落盘**仍未验证**，
不要把"关机"当成回滚设置的保证。

## 现在能做什么

当前载荷是 **`navv19`**，按 **2026-12-11** 的真机证据分档：**只有 10 项算"已验证"**（逐项判据、载荷和
日志在「[硬件验证里程碑](#硬件验证里程碑)」）；离线断言全绿不等于真机通过。

- **已经在真机上成立**：卡加载 / 满屏 864 / 9 页翻页 / 8 键 / 选行·进子项·改值·退出 /
  `OSDOFF` 可逆 / SMP 跨核发布 / 帧完整不卡 / level-0 驱动固件菜单引擎 / **`0x0016` 真写 + 回读**。
- **还没上机**：页 0 白名单的其余 5 行、页 0 的 16 条未开放写路径、页 9 写（白名单 7 行）、
  实时 LUT、`MUTEKEY=2`、UI 任务队列、`WHITELIST_STRICT=1`、`L1A2STEP`、NAND 备份。
- **navv19 本身也未上机**：站点收养、每次提交落盘、每 200 帧重写 final 都只有离线证据。
- **界面能按，不等于这一行有效果**：页 1–9 的翻页 / 选行 / 改值今天都按过，但每一行的副作用
  （写 `NOVAUI.CFG`、改显示）不在那 10 项里；逐行状态见
  [`docs/CAPABILITY-MATRIX.md`](docs/CAPABILITY-MATRIX.md)。

## 硬件验证里程碑

2026-12-11 是这条路线第一次把 navv10 之后的离线模型整轮搬上真机，也是**第一次真的改动相机设置**。
所有判据都来自当天的插卡日志；原始文件存档在 [`docs/hwlogs/`](docs/hwlogs/)（4 份），
汇总见 [`reports/hw-verified-2026-12-11.md`](reports/hw-verified-2026-12-11.md)。

### 一、真机已验证（10 项；navv18 卡 + 探针 v3 / 设置读取卡）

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

### 二、页 0 模型在硬件上 100% 对上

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

### 三、第一次真写：Color Space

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

> 日志存档：`docs/hwlogs/` 的 4 份（`probe3` / `navv18-coldboot` / `navv18-write-final` /
> `navv18-write-navw10`）。`navset` 那次 level-0 的原始日志没有归档，判据以
> `reports/hw-verified-2026-12-11.md` §1 第 9 项为准；两个真机的具体 bug 见「红队与自我纠错」#10 / #11。

## 载荷演进

```
novahold → navv2 → navv3 → navv4 → navv5 → navv6 → navv9 → navv10（页0真读写）
         → navv11（页9）→ navv12（UI任务队列）→ navv13（实时LUT）
         → navv14（全功能 + 三行回读修复 + 红队 P0/P1）
         → navv15（熔断+安全+身份闸门）→ navv16（原子熔断）→ navv17（熔断退役）
         → navv18（白名单门控写）→ navv19（站点收养 + 写日志加固）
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

## 它是怎么工作的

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

## 放到相机上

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
3. **↑/↓** 选行，**MENU/SET** 进编辑、再按一次确认，**Fn2** / **AF-AE LOCK** 退出，**←/→** 翻页。
4. **退出用 Fn2**：释放钩子并写 final 日志；navv19 起即使不按，也每 200 帧重写一次 final。
   **关机不会卸载载荷** —— GX9 的电源开关是软开关，RAM 保留到拔电池；所以看完菜单先按 Fn2，
   别直接关机。要彻底清空：拔电池 ≥2 分钟。

> CFG 必须 ≤ 512 字节（固件会静默截断），文件名用 8.3。各载荷的 CFG 文件名不同
> （`NOVAHOLD.CFG` / `NAVSET.CFG`），**不要改名**。`OSDOFF` / `MUTEKEY` / `UIHOOK` / `UIQ` /
> `LUTHOOK` / `LUTPROBE` / `L1A2STEP` 默认都是 0；要试就一次只开一个。`REAL` / `P9REAL` 默认 1，
> 但 navv19 的两张成品卡只开已验证的 `OSDOFF=1`，LUT / 静音 / 页 9 / UI 队列全 0；
> 写卡额外开 `REAL=1`，零写卡 `REAL=0`。
>
> **同一个开机里不要换版本**：先跑过 navv13+ 再插更早的卡，旧版会在主钩子 install 处
> fail-closed `REFUSE`（不写任何字节）。换版本先按 Fn2，再**拔电池 ≥2 分钟**（关机不清 RAM）。

## 一次飞行能验证什么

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
- 不能证明 LUT 在 GX9 真机上的颜色正确：第三方有 JPEG 证据，我们只有字节级/unicorn 级证据。

## 仓库结构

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
  navsub/            合成 sub 值表实验（202 条断言，非产品链）
  navprobe*/ navset/ 只读探针 / level-2 设置读写判决载荷
  nandbak/           出厂分区只读备份
  hookdraw/          诊断载荷（冻结 / 损坏定位 / 按键捕获）
  navlib/            菜单库（值存储、页面定义）
  nova_ui/           NOVA 界面移植 + 中文语言包
  cjk/               语言包打包器（mklang.py）
kit/                 固件容器工具（解密 / 重建 / 调用者扫描）+ 载荷封尾
tests/               跨模块测试（卡包端到端、文档数字一致性）
reports/             技术报告（固件地图、L2 提交、页 0/9 映射、红队、救回手册…）
docs/                文档索引 + 能力矩阵 + 质量方法（`docs/QUALITY.md`）
docs/hwlogs/         真机原始日志（2026-12-11 的 4 份）
artifacts/           已发布的载荷 + 语言包 + 示例 CFG
verify_all.sh        一条命令跑全部门禁
```

`docs/CAPABILITY-MATRIX.md` 不是手写的：`python docs/gen_capability.py` 从
`out/page0-map/items.json`、`port/gx9/navv10/README.md`、`nav_pages_v8.c`、
`port/gx9/navv19/whitelist.c` 生成，六个来源（含 `artifacts/GX9LDR_NAVV19.BIN` 与 navv19 报告的
尺寸/哈希/断言数、`docs/hwlogs/` 的真机写日志、navv18 报告的 13/3/7/2/13 分类）交叉核对不过就拒绝出文件。
它需要工作区里的 `out/page0-map/items.json`（仓库副本不含 `out/`）。

## 构建与验证

依赖：clang（ARM 目标）、Python 3、`unicorn` / `capstone`（纯离线断言）。

```sh
sh verify_all.sh                                    # 35 道门禁（33 项期望 PASS + 2 项 KNOWN）
sh port/gx9/navv19/build_navv19.sh                  # 只构建 navv19（921 条断言）
sh port/gx9/navv14/build_navv14.sh                  # 只构建 navv14（702 条断言）
python docs/gen_capability.py --check               # 能力矩阵与来源一致（需工作区 out/）
```

当前：**35 道门禁**（22 道构建 + 11 道独立测试 + 2 道台账/回归；其中 `todo_gate` 与 `run_checks`
按设计以退出码 1 记 KNOWN）。navv12 新增 571 条、navv13 合计 493 条、navv14 自有 702 条、
navv19 五套 921 条（其中新增 253 条）、navsub 202 条。所有数字都能在对应 `build_*.sh` 的输出和
`reports/` 里找到；`verify_all.sh` 现在是 **35 个 `run`**。

## 安全设计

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

## 我们与另一条技术路线的关系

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

这份移植的定位是“**界面接管 + 一部分真的能改的相机设置**”。真话表见
[`docs/CAPABILITY-MATRIX.md`](docs/CAPABILITY-MATRIX.md)（每一行能不能真读、真写都列着）。

| 项 | 真实行为 |
|---|---|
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
| **LUT（`LUTHOOK=1`）** | ⚠️ **代码就绪，未上机**：`0x0403F31E` 单点钩在 GX9 1.5 上的实际效果、8 个奇偶子格角序（GX80 验证）只有离线/第三方证据；三行 LUT 菜单字符串**不在语言包里**（中文 UI 回落英文）；`LUT strength` 只预览 |
| **`MUTEKEY=2`（选择性吞键）** | ⚠️ **代码就绪，未上机**：只吞 ↑↓←→/SET/BACK，保留快门 / AE-LOCK / 电源 |
| **UI 任务队列（`UIHOOK=1 UIQ=1`）** | ⚠️ **代码就绪，未上机**：UI 任务里跑 level-2 的完全安全性、1500 ms 超时行为都没有真机证据；卡顿时先把 `UIHOOK=0` |
| **`L1A2STEP=1`** | ⚠️ 未上机；navv18 起 `0x001A` 是黑名单，这个开关也不再能放开它 |
| **相机页 2/3（53 行）** | ⚠️ **只预览**：确认只改我们自己的 `.bss`，不写卡、不改相机；`P23L1=1` 时 SET 只发 level-1 打开原生界面 |
| **NOVA 页 2–9（43 行）** | ⚠️ **只改显示**，不写卡、不改相机；行尾 `*` + “仅预览”help |
| 语言行 / 页 1 其余 3 行 | ⚠️ 语言行只记录、不切换（卡上语言包只有中文）；页 1 的 3 行写 `NOVAUI.CFG`（2026-12-08 真机见过文件，**不在 2026-12-11 的 10 项里**） |
| **GX9 电源开关是软开关：关机不清 RAM** | ⚠️ 载荷跨“关机”存活，直到拔电池（≥2 分钟）。**看着菜单别直接关机，先按 Fn2 释放**；否则补丁留在 RAM，下次插新卡会被身份闸门拒绝（navv19 起，若站点是我们自己的钩子字 → 收养 `cleaned=1` 并继续；野值仍 `REFUSE why=0x35`） |
| 改值态 | ✅（离线逐像素）navv8 起有黄色边框 + `>` 光标 + 提示条 |
| 版本切换 | ⚠️ navv11/12 的 `slot_is_our_stub()` 不认 navv13 在槽里的 8 B 跳板：先跑过 navv13+ 再插旧卡会 fail-closed `REFUSE`（不写任何字节）；换版本先按 Fn2，再拔电池 ≥2 分钟 |
| **断电 / 设置是否落盘** | ⚠️ **未验证**：载荷不写 flash，但设置块在 RAM，固件是否自行落盘未知（按可能持久化对待）。真写只证明“固件接受并回读一致”，没证明断电后保留 |
| **真机覆盖** | ⚠️ 只有「[硬件验证里程碑](#硬件验证里程碑)」里的 10 项；`navv19` 本身、页 9 写、LUT、`MUTEKEY=2`、UI 队列、`WHITELIST_STRICT=1`、`L1A2STEP`、NAND 备份都**未上机** |
| 4 个 GX9 新增 id | ⚠️ `0x5B` / `0x90` / `0x8D` / `0x85` 没有名字；显示原始码，**不猜** |

> 旧文档里写的“页 1–5 只改显示”是 6 页时代的范围。navv6 起内容页已经扩到 8 页，
> 现在准确的说法是“NOVA 页 2–9（43 行）只改显示”；页 1 的 3 行写我们自己的 `NOVAUI.CFG`。
> 另外，旧版“navv4 及之后全部没上过真机”的说法在 2026-12-11 作废：**navv18 上机了 10 项**，
> 但除这 10 项以外的一切仍未上机。

## 红队与自我纠错

2026-12-09 有两轮独立红队。他们不看我写的摘要，只认字节、日志和复算脚本；下面是**被推翻的说法**，
不是成绩单。每条都保留“原说法 → 实际 → 现状”，因为删掉错误比假装没说过更有用。
2026-12-11 真机又添了三条（#10–#12）：两条是实验设计/工程错误，一条是判据泛化错误。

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

This project takes over the camera's own display (864×480 panel, 1:1, no scaling) with the
[NOVA](https://github.com/frxncyyy/nova) UI: Chinese localization, row navigation, value editing
that persists, accent colours, key mute, and switching the camera's OSD overlay off.
**On 2026-12-11 the camera settings were written successfully for the first time** (Color Space:
sRGB → AdobeRGB → sRGB, four commits with `back == requested` and `side=0`), and the offline
model built since navv10 was checked item by item on hardware (10 items — see
[Hardware verification milestone](#hardware-verification-milestone)). The current payload is
**navv19** (navv18 + site adoption + write-log hardening); navv19 itself has not been on a camera.

The payload has **no flash-write path**: code is read from the SD card into RAM. **The GX9's power
switch is a soft switch — powering off does not clear RAM**, so the RAM image survives until the
battery is pulled (see "Known limitations"). Whether the camera firmware itself persists the
settings block to NVM is **still unverified**; do not treat "power off" as a rollback guarantee.

## What works

The current payload is **`navv19`**, and the state is split by the **2026-12-11** hardware
evidence: **only the 10 items count as "verified"** (criteria, payload and logs are in
[Hardware verification milestone](#hardware-verification-milestone)); green offline gates are not
a hardware pass.

- **Verified on hardware**: card load / full-screen 864 / 9-page paging / 8 keys / row select ·
  enter · edit · exit / `OSDOFF` reversible / SMP cross-core publish / intact frames / level-0
  driving the firmware menu engine / **`0x0016` real write + readback**.
- **Never on hardware**: the other 5 page-0 whitelist rows, the 16 page-0 write paths that are not
  opened, page-9 writes (7 whitelist rows), the real-time LUT, `MUTEKEY=2`, the UI-task queue,
  `WHITELIST_STRICT=1`, `L1A2STEP`, the NAND backup.
- **navv19 itself is not on hardware either**: site adoption, per-commit log save and the periodic
  `when=final` rewrite have offline evidence only.
- **A page that reacts is not a row that works**: paging / selection / editing on pages 1–9 were all
  exercised today, but each row's side effect (writing `NOVAUI.CFG`, changing the display) is not in
  those 10 items; per-row status is in [`docs/CAPABILITY-MATRIX.md`](docs/CAPABILITY-MATRIX.md).

## Hardware verification milestone

2026-12-11 is the first time this route took the whole offline model built since navv10 onto real
hardware, and the **first time a camera setting was actually changed**. Every criterion below comes
from that day's card logs; the raw files are archived in [`docs/hwlogs/`](docs/hwlogs/) (4 files),
summarised in [`reports/hw-verified-2026-12-11.md`](reports/hw-verified-2026-12-11.md).

### 1. Verified on hardware (10 items; navv18 + probe v3 / settings-read cards)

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

### 2. The page-0 model matches hardware 100%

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

### 3. The first real write: Color Space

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

> Log archive: the 4 files in `docs/hwlogs/` (`probe3` / `navv18-coldboot` / `navv18-write-final` /
> `navv18-write-navw10`). The raw log of the `navset` level-0 run was not archived; its criteria come
> from `reports/hw-verified-2026-12-11.md` §1 item 9. The two concrete hardware bugs are red-team
> rows #10 / #11 below.

## Payload lineage

```
novahold → navv2 → navv3 → navv4 → navv5 → navv6 → navv9 → navv10 (page-0 read/write)
         → navv11 (page 9) → navv12 (UI task queue) → navv13 (real-time LUT)
         → navv14 (full feature set + three-row readback fix + red-team P0/P1)
         → navv15 (fuse + safe mode + identity gate) → navv16 (atomic fuse)
         → navv17 (fuse retired) → navv18 (whitelist-gated writes)
         → navv19 (site adoption + write-log hardening)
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

## How it works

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

## Putting it on the camera

> **First time on the camera: the zero-write card first, then the write card**:
> `probe v3 - safe` → `settings read` → `navv19 - zero write` → `navv19 - minimal write`.
> The first three are read-only / zero-write; only the last may change the camera (RAM only).

1. Build: `sh port/gx9/navv19/build_navv19.sh` → `out/GX9LDR_NAVV19.BIN` (243,680 B, 921 assertions).
   Rename it to `GX9LDR.BIN` and copy it, `out/NOVALANG_NAVV19.BIN` (75,008 B, rename to
   `NOVALANG.BIN`) and a `NOVAHOLD.CFG` to the card root. Ready-made cards can also be produced with
   `python port/gx9/navv19/mk_cards_navv19.py --force`
   (`GX9卡-navv19-写-最小` / `GX9卡-navv19-零写`).
2. Power on the camera, insert the card — about 5–8 seconds later the screen becomes the NOVA menu.
3. **↑/↓** select a row, **MENU/SET** enters edit and confirms, **Fn2** / **AF-AE LOCK** exits,
   **←/→** flips pages.
4. **Exit with Fn2**: it releases the hooks and writes the final log; since navv19 the summary is also
   rewritten every 200 frames even if you do not. **Powering off does not unload the payload** — the
   GX9's power switch is a soft switch and RAM survives until the battery is pulled, so press Fn2
   before switching off. To clear everything: pull the battery for ≥ 2 minutes.

> The CFG must stay ≤ 512 bytes (the firmware truncates silently). Filenames must be 8.3. Each
> payload has its own CFG name (`NOVAHOLD.CFG` / `NAVSET.CFG`) — **do not rename them**.
> `OSDOFF` / `MUTEKEY` / `UIHOOK` / `UIQ` / `LUTHOOK` / `LUTPROBE` / `L1A2STEP` default to 0;
> change one at a time. `REAL` / `P9REAL` default to 1, but the two navv19 cards only enable the
> verified `OSDOFF=1` and turn LUT / mute / page 9 / the UI queue off; the write card adds `REAL=1`,
> the zero-write card `REAL=0`.
>
> **Do not switch versions in one boot**: after running navv13+, inserting an older card makes the
> old payload fail-closed `REFUSE` at the main hook install (it writes nothing). Press Fn2 first and
> then **pull the battery for ≥ 2 minutes** (powering off does not clear RAM).

## What one flight can verify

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
- That the LUT colours are correct on a GX9: a third party has JPEG evidence; we have byte-level /
  unicorn-level evidence only.

## Repository layout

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
  navsub/            synthetic sub-table experiment (202 assertions, not a product build)
  navprobe*/ navset/ read-only probe / level-2 settings read-write experiment
  nandbak/           read-only factory-partition backup
  hookdraw/          diagnostic payload (freeze / damage locator / key capture)
  navlib/            menu library (value store, page definitions)
  nova_ui/           NOVA UI port + Chinese language pack
  cjk/               language pack builder (mklang.py)
kit/                 firmware container tools (decrypt / rebuild / call-site scanner) + payload sealing
tests/               cross-module tests (end-to-end card package, doc-number consistency)
reports/             technical reports (firmware map, L2 commit, page 0/9 map, red team, recovery)
docs/                document index + capability matrix + quality method (`docs/QUALITY.md`)
docs/hwlogs/         raw hardware logs (4 files from 2026-12-11)
artifacts/           released payloads + language pack + example CFG
verify_all.sh        one command to run every gate
```

`docs/CAPABILITY-MATRIX.md` is not hand-written: `python docs/gen_capability.py` renders it from
`out/page0-map/items.json`, `port/gx9/navv10/README.md`, `nav_pages_v8.c` and
`port/gx9/navv19/whitelist.c`, and refuses to write if its six sources disagree — including
`artifacts/GX9LDR_NAVV19.BIN` vs the navv19 report (size/sha/assertions), the `docs/hwlogs/` write
log, and the navv18 report's 13/3/7/2/13 classification. It needs the workspace copy of
`out/page0-map/items.json` (the repo does not contain `out/`).

## Build and verify

Requires clang (ARM target), Python 3, and `unicorn` / `capstone` (offline assertions only).

```sh
sh verify_all.sh                                    # all 35 gates (33 expected PASS + 2 KNOWN)
sh port/gx9/navv19/build_navv19.sh                  # build navv19 only (921 assertions)
sh port/gx9/navv14/build_navv14.sh                  # build navv14 only (702 assertions)
python docs/gen_capability.py --check               # matrix agrees with its sources (needs workspace out/)
```

Current state: **35 gates** (22 build + 11 independent tests + 2 ledger/regression; `todo_gate` and
`run_checks` are designed to exit 1 and count as KNOWN). navv12 added 571, navv13 totals 493,
navv14 has 702 own assertions, navv19's five suites total 921 (253 new), navsub has 202. Every number
is traceable to the corresponding `build_*.sh` output and `reports/`; `verify_all.sh` now contains
**35 `run` lines**.

## Safety design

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

## Relationship to the other route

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

This port is "**display takeover + some camera settings that really change**". The truth table is
[`docs/CAPABILITY-MATRIX.md`](docs/CAPABILITY-MATRIX.md) — it lists, row by row, whether we can
really read and really write it.

| Item | Real behaviour |
|---|---|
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
| **LUT (`LUTHOOK=1`)** | ⚠️ **code ready, never on hardware**: the effect of the `0x0403F31E` single-site hook on GX9 1.5 and the 8 odd/even sublattice corner order (proven on GX80) have offline/third-party evidence only; the three LUT menu strings are **not in the language pack** (Chinese UI falls back to English); `LUT strength` is preview only |
| **`MUTEKEY=2` (selective mute)** | ⚠️ **code ready, never on hardware**: only ↑↓←→/SET/BACK are swallowed; shutter / AE-LOCK / power are kept |
| **UI-task queue (`UIHOOK=1 UIQ=1`)** | ⚠️ **code ready, never on hardware**: level-2 inside the camera UI task and the 1500 ms timeout have no hardware evidence; on UI stutter, set `UIHOOK=0` first |
| **`L1A2STEP=1`** | ⚠️ never on hardware; since navv18 `0x001A` is blacklisted, so this switch cannot open it any more |
| **Camera pages 2/3 (53 rows)** | ⚠️ **preview only**: confirming only changes our own `.bss`, not even the card; with `P23L1=1` SET only sends level-1 to open the native UI |
| **NOVA pages 2–9 (43 rows)** | ⚠️ **display only**: no card write, no camera change; trailing `*` + "preview only" help |
| Language row / the other 3 rows on page 1 | ⚠️ the Language row records only, it does not switch the UI (the card's pack carries Chinese only); page 1's 3 rows write `NOVAUI.CFG` (the file was seen on hardware on 2026-12-08, **not part of the 2026-12-11 ten**) |
| **The GX9 power switch is a soft switch: powering off does not clear RAM** | ⚠️ The payload survives "power off" until the battery is pulled (≥ 2 minutes). **Do not switch off while looking at the menu — press Fn2 to release first**; otherwise the patches stay in RAM and the next new card is refused by the identity gate (since navv19, our own hook word is adopted with `cleaned=1` and the run continues; a wild value still `REFUSE why=0x35`) |
| Edit mode | ✅ (offline, pixel evidence) since navv8: yellow frame + `>` cursor + hint row |
| Version switching | ⚠️ navv11/12's `slot_is_our_stub()` does not recognise navv13's 8 B trampoline: running navv13+ first and then an older card fails closed with `REFUSE` (writes nothing). Press Fn2, then pull the battery for ≥ 2 minutes |
| **Power-off / settings persistence** | ⚠️ **unverified**: the payload does not write flash, but the settings block lives in RAM and the firmware may persist it (treat it as possibly persistent). The real write only proved "the firmware accepts it and reads back equal", not that it survives a power-off |
| **Hardware coverage** | ⚠️ Only the 10 items in [Hardware verification milestone](#hardware-verification-milestone); navv19 itself, page-9 writes, the LUT, `MUTEKEY=2`, the UI queue, `WHITELIST_STRICT=1`, `L1A2STEP` and the NAND backup have **never been on hardware** |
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
experiment-design errors and one criterion over-generalisation.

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
