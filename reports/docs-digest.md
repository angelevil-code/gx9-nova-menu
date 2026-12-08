# 外部材料精读：GX9-nova 6 份文档 + HNG/G9/G81 旁证（台账 T80）

> 生成：2026-12-06 · 角色 `docs-digest` · **纯只读**：除本文件外未改任何文件，未上机。
> 标注：`[O]` 原文/字节直接读到 · `[D]` 机械推导 · `[I]` 推断。
> 路径简写：`F1..F7` = `nova-work/gx9-nova/GX9-nova-main/` 下的 6 份文档 + upstream `ENGINEERING-NOTES.md`（见 §1 表）；`R:` = 本项目既有报告。
> 纪律：他们的说法不当事实用。凡与本机实测（9 项真机能力 + 347/917 映射）冲突的，见 §6，不和稀泥。
> 我自己的复核命令全部写在附录 B，任何人可 60 秒重跑。

---

## 0. 一页纸

| 项 | 数 |
|---|---|
| 主读（本业，GX9-nova） | **6 份**：`README.md` / `STATUS.md` / `LESSONS.md` / `developer/docs/{GX9-PORT, GX9-RE-CHECKLIST, DESIGN}.md`，合计 **52,513 字符** |
| 加读（A 线主证据，upstream 文档，fork 里自带） | `developer/docs/ENGINEERING-NOTES.md` **48,570 字符** |
| 机制证据（源码/测试，不是文档） | `developer/src/disp.c`（347 行）、`developer/src/hud.h`（机制总述）、`info/github/zzwu29__nova-zh-cn/.../test/disp/emu_disp.py`（368 行） |
| 旁证 | `HNGSeries/lumix-g97-reverse`（README）、`g81-re.md`、G9（`lumix-g9-firmware-main/docs/{native-ui,components,ghidra,format,recovery}.md`）、flickering-star（`gx9-lumimod-reference.md`、`gm5-lcd-emulation.md`）、`open-camera-firmware`（README、`brands/lumix.mjs`、`keys.json`） |
| 总量级 | 主读 **5.3 万字符**；连旁证与源码约 **20 万字符** |

**最有价值 3 条（每条都能直接改我们的下一步）**

1. **A 线·接管方式被前人写死了：不是"每帧重画"，是"把交换变成空操作"。** NOVA 的做法 = 钩 **swap 漏斗**（交换唯一入口）→ 抑制时把 `*idxp` 写成记录里的现索引、调一次 `eglWaitClient`、返回 1 假装交换成功，扫描输出就永远停在 NOVA 的 F 上；再配 **可见性 applier 钩**（关 plane A/B/C、强制 UI 平面）和 **两个平面源写点**（把源地址钉在 F，保留 bit28）。`[O] F7:105-110,286-305` + `[O] disp.c:11-36,153-241`
2. **C 线·GX9 自己有一张 postboot 装载表，我已在明文里定位并逐条核对：** `program+0x7A2038`，5 条 × 16 B = `{flash 源, 运行地址, 运行地址, size}`，给出 pb1 `0x047F0000`/`0x0440000`、pb2 `0x04C30000`/`0x740000`、pb3/4 `0x05370000`/`0x05390000` 各 `0x20000`、pb5 `0x053B0000`/`0x1C0000`，与 TOC 大小逐字节吻合；另 `loader3` 文件偏移 `0x490` 存 `0x03E80000`（全文件唯一）。**基址/模块表新增两条独立证据。** `[O] 附录 B3/B4`
3. **B 线·没人把 NOVA 跑上 GX9，但 NOVA 在 GX80 上是全量真机的；UI 半边零固件地址。** GX9-nova 停在 Phase 0（卡 key，`F1:15-21,31-32`）；NOVA 上游在 GX80 1.2/1.3 上跑过菜单、换片、HUD、LUT（`F7:17-18,96-99`，`F3:81-84`）。代价是体积：M-Film 改版后 `NOVA.BIN` 264,828 → 360,352 B（+95.5 KB）、BSS +158 KB、`GX80LDR_nova.BIN` **直接链接失败**（`F6:64-66`）——这是 B 线真正的预算红线。

---

## 1. 逐份清单

| # | 文件（相对 `nova-work/gx9-nova/GX9-nova-main/`） | 是什么 | 关键结论（带行号） | 线 | 置信 |
|---|---|---|---|---|---|
| F1 | `STATUS.md`（4.2 KB） | fork 状态板 | 目标 GX9 MC282；**Phase 0，无硬件**；"Done" 里最有价值的是"**PC 模拟器能编能渲染 home 屏**"（`F1:19,23-29`）；阻塞在 GX9 AES key 未公开（`F1:20-21,31-32`） | B/C | 高（其自述） |
| F2 | `LESSONS.md`（4.1 KB） | 踩坑记录 | ①GX80 key 不通用、key 在 `program` 内 → 只能用机身取（`F2:14-19`）；②`port13` 只是重定位工具、跨机型不适用（`F2:21-28`）；③"GX9 绝对地址天生不同"（`F2:30-33`）；④模拟器构建脚本过期、靠 host stub 补符号（`F2:40-49`）；⑤解密链自检 = `eep_ow_a/b` 共享明文哈希（`F2:60-62`） | B/C | 高 |
| F3 | `README.md`（22.7 KB） | 面向用户的 NOVA 说明（fork 只改了开头的 GX9 进度段） | ①GX9 进度段 `F3:50-71`（与 F1 同）；②**NOVA 在作者自己的 GX80 EG 机身上 1.2/1.3 全量测过**（`F3:81-84,265-267`）；③机制大白话：卡上 `GX80LDR.BIN` 被相机拷进 RAM 运行、断电即清（`F3:187-193`）；④唯一危险时刻是首次准备（刷两次 firmware）（`F3:258-262`） | B/A | 高 |
| F4 | `developer/docs/GX9-PORT.md`（9.6 KB） | 移植笔记（容器/组件/key/社区） | ①UPD 容器与 GX80 相同，36 组件表 `F4:14-56`；②**"program loads at 0x80000 ⇒ linked base = 0x80000"（`F4:58-61`）＝错**，见 §6-①；③key 获取法（服务 USB 0x9b/0x9c 读 RAM）`F4:77-113`；④社区已全解 GX9 1.4/1.5、key 值未公开、1.4↔1.5 只差 8 组件 `F4:115-134`；⑤pb1..pb5 服务地址 `F4:125-126`（与我们**一致**，减 `0x80000000` 即运行时） | C | 高（除基址一句） |
| F5 | `developer/docs/GX9-RE-CHECKLIST.md`（3.6 KB） | 待重发现清单（模板） | ①**"portable-C 半边（renderer/menu/LUT/film DB/i18n）不需要任何重发现，原样能跑"**（`F5:3-7`）；②7 组：kernel API/loader 契约/**hook 站点 + trampoline ABI**（GX80 ~20 个）/RAM 图/原生菜单模型（~870 地址）/安装原语/版本指纹与 unhook（`F5:11-53`）；③攻击顺序 `F5:56-59` | A/B/C | 高（作为分类学） |
| F6 | `developer/docs/DESIGN.md`（8.3 KB） | M-Film 菜单改版设计稿 | ①**只在模拟器里测过，没上过相机**（`F6:3-4`）；②界面骨架：状态栏/键帽提示/设置页/预览卡/首页/片架/详情，56 px 行高（`F6:8-20`）；③触摸规则（`F6:24-38`）；④**体积代价**（`F6:63-66`：+95.5 KB 代码、+158 KB BSS、`_end 0x8ec558`、payload 版链接失败）；⑤单帧耗时（`F6:67-78`：设置页 0.61 ms、片架 1.05 ms；相机上 ~25 ms/帧 ⇒ 片架 35–43 ms） | B | 高 |
| F7 | `developer/docs/ENGINEERING-NOTES.md`（48.6 KB，upstream） | 开发者逐 build 笔记本（**A 线全部机制都在这里**） | ①显示所有权设计 `F7:105-110`；②菜单帧序列 4 个竞态 + render gate 修法 `F7:286-305`；③HUD/菜单机制表 `F7:311,328`；④真机 hook 表 + "任一 hook 内崩溃就重启"`F7:376-411`；⑤内存图/FAR/pool3/R1 arena `F7:255-284` | **A** | 高 |
| S1 | `developer/src/disp.c`（347 行） | 显示所有权的**完整实现**（不是设计稿） | 4 个补丁站点 + 抑制/释放/守卫逻辑，逐行见 §2 | **A** | 高（源码） |
| S2 | `developer/src/hud.h`（头注释） | HUD/合成机制总述 | ①"钩 **swap 漏斗**而不是 present，因为 frame-begin 的交换会绕过 `0x966d08`"（`S2:3-6`）；②在**每次真交换前**把元素合进 back buffer ⇒ 固件每帧自己带来我们的像素（`S2:6-12`）；③自己更新时直接写 front buffer（`S2:13-15`）；④**所有权守卫**：写前按 32-bit 哈希核对"这块是不是我们上次写的"，否则让位（`S2:15-17`）；⑤x/w 取 16 px 倍数是性能而非正确性（`S2:19-21`） | **A** | 高 |
| S3 | `zzwu29__nova-zh-cn/.../test/disp/emu_disp.py`（368 行） | 对抗性显示所有权测试 | 把"固件 GUI 帧序列 × NOVA 任务 × 硬件模型"三方随机交错，每一步都核对屏幕归属；硬件模型的三条事实：eglSwapBuffers 翻转后扫描跟随、`shadow == predicted front 12/12`、SetGfx/只改地址的写法都会改 plane-D 地址（`S3:1-30`） | A | 高 |
| X1 | `info/github/HNGSeries__lumix-g97-reverse/tree/README.md`（8.5 KB） | G97（MC3241）逆向 | ①`0x9b @0x80208000 → fe2b` 与 GX9 **相同**；program 也在 `0x83e80000..0x847f0000`（`X1:77-80`）；②**key 偏移不跨机型**：GX9 的 `0x8d0284` 在 G97 是代码、`0x05ed1c28` 是浮点表（`X1:92-96`）；③dispatcher 寿命 ~40–75 条命令/次上电（`X1:20-22,86-91,111-118`） | C | 高（G97 侧） |
| X2 | `nova-work/g81-re.md`（57 KB） | G81 30 分钟限制研究 | ①G80/G81/G85 官方镜像**逐字节相同**，差异在区域/NVRAM（`X2:24-33`）；②NVRAM dump 是 16-bit 字节交换的**明文** `plain[i]=raw[i^1]`（`X2:171-178`）；③**全 dump 任何字宽/端序都没有 1800**，29:59 是时间判定（`X2:24-28`）；④仍加密的 `03_program.bin` 熵 8.0 bit/byte ⇒ 他们那份材料不能反汇编（`X2:30-33`） | C/B | 高（但仅其材料） |
| X3 | `nova-work/lumix-g9-firmware-main/docs/{native-ui,components,ghidra,format,recovery}.md` | G9（MC471）2.7 | ①**G9 用"program 内的 5 条 postboot 装载表"定位模块**：表 `0x069272F0`、loader `0x062A54FC`、pb1 `0x06BA0000`…（`X3 native-ui:6-14`）；②program 基址 `0x060A0000`，**loader3 在 `0x70` 处的指令从字面量 `0x488` 取 PC**（`X3 recovery:26`、`ghidra:9`）；③"`0x8…` RAM 别名"与普通指针并存（`X3 native-ui:15-18`）；④49 组件全明文命中（`X3 components`） | C | 高 |
| X4 | `nova-work/lumix-firmware-research-main/docs/{gx9-lumimod-reference,gm5-lcd-emulation}.md` | flickering-star（GX9/GM5） | ①**GX9 的 126 个具名图形导出**：`eglSwapBuffers 0x047f9ce7`、`eglGetDisplay 0x047f6d9d`、`eglChooseConfig 0x047f73c7`、`eglQueryFrameDMP 0x047fa36f`、`vgDrawPathDataDMP 0x048d5581`（`X4a:33-40`）；②LumiMod(S5) 的渲染器把"画"与"地址"分开，但 **UI hook 是 S5 专属、不能直接用于 GX9**（`X4a:24-27,49-55`）；③GM5：**"完整 LCD 仿真仍是目标，不是已实现功能"**，只到 AVIO 60 B 帧/144 B 源配置/52 B 设备记录这一层，未取得物理 live-view 所有权（`X4b:1-10,60-70`） | A/B/C | 高 |
| X5 | `nova-work/open-camera-firmware-main/{README.md,brands/lumix.mjs,keys.json}` | 跨机型工具箱索引 | ①encMode 语义：1=MT19937 流、2=**已知 key 的 AES-128-CBC**、3=**5 轮 AES + ECDSA**（`X5 README` 术语表）；②encMode=2 的表只有 GH2/GF2/GF3/G3/GX1（`X5 lumix.mjs:8-17`）；③`keys.json` 里**没有 GX9**（本机实测，附录 B5） | C | 高 |
| X6 | `nova-work/ghidriff-main` | Ghidra 二进制 diff 工具 | 我们既有报告只在 `reports/prior-art.*` 里提到过它；本轮精读不产生新可用结论（工具类，非文档） | 无 | — |

---

## 2. A 线：怎么让上屏稳定（本节是全文重点）

### 2.1 机制拆成 5 个部件（GX80 的实现，逐行可核）

| # | 部件 | GX80 站点/函数 | 作用 | 证据 |
|---|---|---|---|---|
| 1 | **swap 漏斗**（交换唯一入口） | `0x964408`（原始字节 `40 4a 70 b5`，续点 `0x96440c`，字面量 `0x03c05bf0`） | 钩成 `b.w` trampoline：抑制时**不发交换** | `disp.c:11-14,55-89,322` |
| 2 | **可见性 applier** | 调用点 `0x2b583c`（`bl 0x1b83a2`）、本体 `0x1b83a3`、重放 wrapper `0x2b57ba`、锁 13 `0x2b5780/0x2b5b20` | 把记录 `v[0..10]` 编程进显示块；接管期间清 `v[4]/v[5]/v[6]`（关 plane A/B/C），必要时用 `VIS_DMODE` 补 UI 平面模式 | `disp.c:15-26,212-230` |
| 3 | **平面源写点 ×2** | `0x970f78`、`0x97249c`（都 `bl 0x0d027a` = `AVIO_PLANE_SetGfxDisplaySource(struct*, cb)`） | 在调用前把描述符 `s[2]` 改成 F，**保留 bit28** | `disp.c:18-22,231-241` |
| 4 | **交换后索引回写点** | `0x972e5a`（`push {r3,r4,r5,lr}`，之后 `strh` 新索引到记录 `+0x0e`） | 安装自检的锚；`disp_swap_post` 抢在固件回写前写入同一个值 | `disp.c:325,204-207` |
| 5 | **硬件影子寄存器** | `SHADOW_D 0x01d93640` | 每次 poll 核对"硬件当前的 UI 平面源 == F"，不等就判违约（并发现在交接后仍欺骗自己） | `disp.c:35,164,266-267,282-284` |

**抑制不等于不画**——这是最容易理解错的一条：

```
disp_swap_pre():  记录当前 front 索引 → *idxp = 该索引 (不换) → eglWaitClient() 排空 GPU → return 0
trampoline:       r0 == 0 ⇒ 直接返回 1（"交换成功"），原函数的 *idxp 已被我们写成同一个值
结果：            固件以为换过了，扫描输出地址从未改变 ⇒ 屏上永远是 F，不再闪
```

`[O] disp.c:73,166-177`。释放时相反：让**真正的**交换通过一次，`dly_tsk(34)`（=2 个刷新，新地址在 vsync 锁存），把固件 back buffer 的完整一帧 `buf_copy` 进 F（F 即将变成 back buffer），再 `vis_reapply_all()` 把固件自己的掩码原样还回去（`disp.c:193-203`；34 ms 的注释在 `disp.c:52`）。

### 2.2 三条可以直接改我们方案的硬结论

| # | 结论 | 反证/依据 | 对我们的意义 |
|---|---|---|---|
| A-a | **闪烁的根因是"每帧换缓冲"，不是"每帧重画"。** 固件每帧把 back/front 交换；NOVA 的像素画在 front 上，下一次交换就把旧帧换上来 → 我们看到的"抢帧闪烁"。 | `S2:13-15`（"固件从不往 front 渲染，所以不需要 repaint 请求"）+ `F7:289-292`（"NOVA 逐 band 画进**正在显示**的缓冲；GUI 任务可以在中途 present：要么半成品变 back buffer 被固件覆盖，要么固件帧被换上来"） | 我们交接里"绕过固件每帧重画"的表述应改成"**冻结交换 / 每次交换前合成**"；两条解法都不需要改固件渲染逻辑 |
| A-b | **必须钩 swap 漏斗，不能只钩 present 类站点。** GX80 上 frame-begin 的那次交换**绕过** `0x966d08`，只钩 present 就会漏帧 → 正是他们修了三个 build 的 glitch。 | `S2:3-6`（明说"moved from the present 0x966d08 to the swap funnel…which sees EVERY buffer exchange, including the frame-begin swap that bypassed 0x966d08"）+ `F7:105-109`（`0x973d88→0x966cf0→0x9720e4` 绕过旧钩） | 交接 §四-1 的备选"或 commit `0x047F32A0`"**建议删掉**：`0x047F32A0` 是"OSD 发布"类站点（`[I]` 我们尚未证明它在那次 frame-begin 交换的必经路径上，而漏斗是必经的） |
| A-c | **只抑制交换还不够，必须同时钩可见性 applier。** 否则 plane A（直方图/水平仪，在 UI 平面**之上**）会在我们帧上复现、或 UI 平面被固件在换屏时关掉。 | `disp.c:220-227`（清 `v[4..6]`；"若 UI 平面会一直是关的，记违约"）+ `F7:107`（"plane A 是 UI 平面之上的独立硬件层；固件在换屏时把 UI 平面藏起来"）+ `disp.c:136-138`（"掩码要持续到真正交还的那次交换，否则 plane A 会在我们冻结的帧上复现——长时间仿真才发现"） | 我们的待办里"接管/注入 plane"要按"交换 + 可见性 + 源地址"**三件套**立项，缺一件必然出现"闪一下/黑一下/多一层" |

### 2.3 这些站点在 GX9 上已经逐字节对上（本机复核，附录 B1/B2）

| 部件 | GX9 地址 | 我读到的字节 | 与 GX80 的关系 | 判定 |
|---|---|---|---|---|
| swap 漏斗 | `0x0480A442`（pb1 内偏移 `0x1A442`） | `40 4a 70 b5 14 3a 0c 46 05 46 01 46` | 与 `disp.c:14` 的 `SWAP_ORIG={40,4a,70,b5}` **完全一致**；`14 3a 0c 46` = `subs r2,#0x14; mov r12,r0`，与 `disp.c:12` 注释的续点序列一致；**全 4.4 MB pb1 里只出现 1 次** | `[O]` 就是同一函数 |
| swap 字面量 | `0x0480A544` = `0x07DF5BFC` | `fc 5b df 07` | GX80 是 `0x03c05bf0`。**注意取址公式**：`Align4(site+4)+0x100`；GX80 site 8 对齐所以等于 `site+0x104`，GX9 的 site 尾数 `0x442` ⇒ 实际在 `site+0x102`。照抄 `site+0x104` 会读到错位 2 字节 | `[O]` / `[D]` |
| 交换续点 | `0x0480A446`（Thumb 位 `0x0480A447`） | — | = `SWAP_SITE+4` | `[D]` |
| 交换后索引回写点 | `0x047F420A` | `38 b5 ...` | `disp.c:325` 的自检正是 `p_peek16(0x972e5a)==0xb538` ⇒ 这条自检可原样移植 | `[O]` |
| 可见性 applier 调用点 | `0x0406C368` | `13 f0 1f fb`（`bl`） | GX80 `02 f7 b1 fd`（`bl 0x1b83a2`）| `[O]` 是一条 bl |
| applier 本体 | `0x0407F9AA` | `10 b5 ce b0 04 46`（`push {r4,lr}; sub sp,#0x338; mov r4,r0`） | 单指针参数、大栈帧，符合"按记录编程" | `[O]` + `[D]` |
| 重放 wrapper | `0x0406C2B2` | `2d e9 f0 4f`（`push {r4-r11,lr}`） | 大 wrapper | `[O]` |
| lock13 取/放 | `0x0406C278` / `0x0406C6D6` | `70 b5 0d 46 4f f4 c0 21` / `f8 b5 4f f4 c0 22` | 都是"取锁 + 大立即数"，形态一致 | `[O]` + `[D]` |
| 平面源设置函数 | `0x0405F850` | `2d e9 f0 4f b5 b0 04 46 00 20 0e 46` | `r4=arg0, r6=arg1` ⇒ **两参数 `(struct*, cb)`**，与 `SET_SRC(struct*, cb)` 同形；`plane_gx9.h` 的 9 字描述符（`s[1]`=6、`s[2]`=addr）与本机制 `disp_setsrc` 的判据一致 | `[O]` + `[D]` |
| `eglWaitClient` 类 | `0x047F83AE` | `70 b5 43 f2 00 05 fe f7 c3 fc` | 小 wrapper（push/movw/bl），可直接当"排空 GPU"用 | `[O]` + `[I]` |
| **真正的** `eglSwapBuffers` | `0x047F9CE7` | `e9 f0 41 94 ...`（以 `bl` 开头 ⇒ 是个 thunk） | 来自 LumiMod 126 个具名导出（`X4a:33-40`） | `[O]` 引用 |

> **对交接 §三-5 的澄清（不是推翻，是补精确）**：`0x0480A442` 按符号名**不是** `eglSwapBuffers`（那是 `0x047F9CE7`），但它是 GUI 侧的**交换漏斗**——NOVA 要钩的正是这个漏斗，不是 EGL 本体。判断依据是**字节**（`SWAP_ORIG` 全 pb1 唯一 + 续点指令序列），与符号名无关。所以这一条**不是死路**，反而是 A 线唯一正确的钩点。

### 2.4 失败模式与验收判据（照抄他们的，能省我们几轮上机）

| 失败模式 | 现象 | 判据/修法 | 证据 |
|---|---|---|---|
| render vs swap 竞态 | 半边画面/闪回固件帧 | 每个 present 用 `hud_enter/leave` 括起来（`hud_inflight`）；先举 hold 再等无 present（Dekker + DMB，`present_quiet()` 1 ms 步进、≤200 ms）；每次渲染都过 gate | `F7:296-305` |
| hold 举起太晚 | 举起后仍有一次交换 | `hud_hold(1)` 必须等一次 present 完成，不能只看标志 | `F7:292-293` |
| 交还时序 | 我们擦的正是 GPU 在画的缓冲 / 相机菜单被提前 present | 交还 = 举 hold + 等 + 清两块 + 关 copy mode + 半按 + 一直举到固件回到拍摄屏（≤1.5 s）再放 | `F7:293-301` |
| 交还后立刻复用 F | 一帧 NOVA/固件拼接 | `dly_tsk(34)`（2 个刷新）后再 `buf_copy` | `disp.c:52,193-198` |
| 任务消失 | 冻结的帧上出现 plane A / 按键被吃 | 心跳超时 → 降级释放；key hook 1.5 s 内发现任务没了就**擦掉我们的像素**并释放 present | `disp.c:161-168,279-296`；`F7:409-411` |
| hook 内崩溃 | **直接重启相机**（loader3 在 abort 时 reset） | 每个 hook 的入口必须"只做有界工作"，写前验原字节 | `F7:411`；`disp.c:321-327` |
| 只钩 present | frame-begin 那次交换漏掉 → glitch | 见 A-b | `S2:3-6` |
| 自测不足 | 以为修好了 | 对抗测试 1000 次：旧码 **997/1000 失败**、新码 **0/1000**；另有"去掉 render gate 的负控"必须 FAIL（375/1618 band 写到屏外） | `F7:110,301-305` |

---

## 3. B 线：NOVA 的 UI 结构、字模、菜单、资源，以及"真机上跑过没有"

### 3.1 真机跑到了什么程度（直接回答任务里那句"有没有人把 NOVA 跑在真机上"）

| 机型 | 结论 | 证据 |
|---|---|---|
| **GX80 1.2 / 1.3** | **跑过，且是全量**：菜单、换片、HUD、LUT 都上过相机（作者原话"fully tested … on my own Lumix GX80 (region EG) running firmware 1.2 and 1.3"） | `F3:81-84,265-267`；`F7:17-18`（"Build 1 ran on the camera today (menu, film loading, HUD)"）；`F7:96-99`（1.3 上跑通安装器 + NOVA13 开机 + Gold 200） |
| **GX80 的 OSD 画字** | 真机验证过（"OSD drawing verified on camera (Doom)"） | `F7:311` |
| **GX9** | **没有**。GX9-nova 停在 Phase 0，连 `program` 都没解（卡 key）；我们才是走在最前面的 | `F1:15-21,31-32`；`F4:63-75`；`F5:11-14` |
| 其他 Lumix 机身的"界面注入" | LumiMod 在 **S5** 有 UI hook/回调表，但**明确不能挪用**到 GX9；GM5 的 LCD 仿真**尚未实现**物理所有权 | `X4a:49-55`；`X4b:1-10` |

> 结论：**B 线的接口层可以直接抄 NOVA（因为它真的在 GX80 上跑过），但没有任何人替我们验证过 GX9 的屏幕几何/触摸/字体度量。**

### 3.2 UI 结构 / 字模 / 菜单 / 资源（可复用清单）

| 主题 | 事实 | 证据 | 我们怎么用 |
|---|---|---|---|
| 页面模型 | `page` 结构 = `{标题, 图标, items[], N, side 面板}`；`TABS[]` 现为 8 页（Looks/Video/Exposure/Focus/Overlays/Interface/Tools/About），加页 = 加一行 | `pages.c:269-277` | B 线页面表照此写；我们屏幕 864×480 只用左 720（`R:nova-display-port.md §3.3`） |
| 绘制 | 10 条 band、每 band 48 行、`g_present` 转 `0xRRGGBBAA`、逐行 `dcache_clean`；band buffer 138 KiB | `R:nova-display-port.md §1.3`（引 `fw.c:354,369-391`） | 我们已有 `nvdraw.c` 同构，不必重写 |
| 字模 | Barlow / Barlow Condensed（OFL），**4-bit 抗锯齿 + 行内 RLE**（`0x00-0x7F`：`(n-1)<<4 或 v`，`0x80 或 (n-1)`：n 个 0），advance/kerning 单位 **1/16 px**；图标 Material Symbols（Apache-2.0，4-bit 打包 2 px/byte） | `gen/mkassets.py:1-20`；`gen/fontlib.py:1-6` | 直接复用（字体文件在 `gen/fonts/`，OFL 许可可分发）；**中日文字形不在里面** |
| 字号刻度 | `xs13 sm16 md20 mdb20 lg27 row24 xl50`；罐标 `lbig54 lname25 lsm13`；`F_SMALL/BODY/BOLD/TITLE` 就是 `sm/md/mdb/lg` | `F6:9-10`；`mkassets.py:9-14` | 照此定我们 B 线的排版常量 |
| 菜单引擎 | SC_PAGE/SC_HOME/SC_SHELF/SC_DETAIL；56 px 行（触摸）、5 行可见、预览卡、◂choice▸、滑块跟手、短滑行 | `F6:12-19,24-38` | 交互规格现成 |
| 多语言 | 字符串 id = **英文原文的 FNV-1a 32-bit 哈希**（改文案自动回落英文，无需 id 常量）；`lang/*.txt` 19 种语言；西里尔/希腊按语言从 `a:\\NOVALANG.BIN` 载入 | `gen/mkstrings.py:1-12`；`F7:54-59` | **这是中文/日文界面最直接的落地方式**（新增一个语言块即可），但中日文字形要自建 glyph pack |
| 原生菜单桥 | `natmenu_table.inc` 58 KB / **392 条 GX80 地址**，把整个原生菜单模型写死 | `R:nova-port-spec.md §M14`（引 `DEVELOPERS.md:186`） | **不能改地址复用**，GX9 需重建（他们自己也这么写：`F5:41-43`） |
| 资源占用 | HUD sprites 71.75 KiB；theme2 池 120 KiB（FAR）；journal 16 KiB；颗粒 ring 8.3 KiB | `F7:406`；`R:nova-port-spec.md §` 内存表 | B 线的内存预算上限参考 |

### 3.3 B 线的真实代价（必须写进台账）

| 项 | 数 | 证据 |
|---|---|---|
| M-Film 改版后代码 | 264,828 → **360,352 B**（+95.5 KB） | `F6:64` |
| BSS | **+158 KB**（5 张罐标 × 24 KB + 表） | `F6:65` |
| `_end` | `0x8ec558`（离 0x8f0000 断言 15 KB） | `F6:65` |
| SD-boot payload | **链接失败**（0x800000 起、上限 0x8b0000，原本只剩 55 KB 余量） | `F6:66` |
| 单帧耗时（仿真） | 设置页 0.61 ms / Live LUT 0.60 / Home 0.82 / 详情 0.85 / 片架 1.05 ms；按相机 ~25 ms/帧折算片架 35–43 ms | `F6:67-78` |

> 我们现在的载荷只有 6,292 B（`R:HANDOVER` §七）。上完整 UI 是**两三个数量级**的跃升——但注意 NOVA 是在**没有完整帧缓冲**的前提下用 138 KiB band buffer 换来的；GX9 有 8.25 MB 可用 RAM 与 5.4 MB 双帧缓冲，理论上不必 band 化。

---

## 4. C 线：跨机型地址映射与对照方法

### 4.1 四台机的基址口径（一张表消灭"load 字段 = 链接基址"这个坑）

| 机型 | 容器 `program` 的 load 字段 | 代码**链接基址** | service 别名 | 证据 |
|---|---|---|---|---|
| GX80 (MC262) | `0x80000` | **`0x20000`** | +0x80000000 | `R:parallel-work.md §2.2`（[测]） |
| **GX9 (MC282)** | `0x80000` | **`0x03E80000`** | `0x83E80000` | 我本机复核，见 §4.2 + 附录 B3/B4 |
| G9 (MC471) | — | **`0x060A0000`** | `0x8…` RAM 别名 | `X3 ghidra:9`、`recovery:26` |
| G97 (MC3241) | `0x80000` | 未解（只知道 RAM `0x83e80000..`） | `0x83E80000` | `X1:77-80`；`R:parallel-work.md §2.2` |

**方法（可复用，不依赖机型）**：
1. **loader3 字面量法**：G9 的 loader3 在 `0x70` 处从字面量 `0x488` 取 PC = `0x060A0000`（`X3 recovery:26`）。GX9 的 loader3 在**文件偏移 `0x490` 处**恰好存 `0x03E80000`，且**全文件唯一**（`0x488` 处是 ARM 代码 `mov r1,#1`，不是字面量 ⇒ 偏移会因 build 而移 8 字节，**必须按内容找，不能按偏移找**）。`[O]` 附录 B3
2. **program 内装载表法**：G9 的表在 `0x069272F0`（program+`0x8872F0`），GX9 在 program+`0x7A2038`——**位置完全不可移植，形状可移植**：5~6 条 × 16 B，`{flash 源, 运行址, 运行址, size}`，运行址连续、size 与 TOC 对齐。`[O]` 附录 B4 / `X3 native-ui:6-14`
3. **"program 末 == pb1 起"反解**：`program+size == postboot1` 在两代三机上成立（GX9：`0x03E80000+0x970000=0x047F0000`）；用它反推基址，比背常数可靠。`R:parallel-work.md §2.3`
4. **组件名而不是索引做映射**：GX9 36 件、G97 37 件、G9 49 件（`X3 components`），但 `loader1/2/3, program, postboot1..5, dram_sleep, eep_ow_a/b, osdover, osddata, …` 名字跨机型稳定。`[O]` 三份清单

### 4.2 我今天新取到的两条 GX9 证据（本次精读的直接产出）

**B3：`loader3` 字面量。** `out/gx9_dec/02_loader3.bin`：`+0x490 = 00 00 e8 03` = `0x03E80000`，唯一；`0x83E80000/0x047F0000/0x847F0000` 在 loader3 里**都不出现**。`[O]`
含义：基址现在有 **6 条独立证据**（4 地址唯一命中 + program_end==pb1 + GX9-PORT 的 pb 服务地址自洽 + loader3 字面量 + 装载表 + G9 方法互证）。

**B4：postboot 装载表。** `out/gx9_dec/03_program.bin` 偏移 `0x7A2038` 起，5 条 × 16 B：

| # | flash 源 | 运行地址 | size | 与 `F4:44-49` 的 TOC 大小对比 |
|---|---|---|---|---|
| 1 | `0x40000000` | `0x047F0000` | `0x0440000` | 4,456,448 ✅ |
| 2 | `0x40440000` | `0x04C30000` | `0x0740000` | 7,602,176 ✅ |
| 3 | `0x40B80000` | `0x05370000` | `0x020000` | 131,072 ✅ |
| 4 | `0x40BA0000` | `0x05390000` | `0x020000` | 131,072 ✅ |
| 5 | `0x40BC0000` | `0x053B0000` | `0x01C0000` | 1,835,008 ✅ |

自洽性：`0x40000000 + 0x440000 = 0x40440000`、`+0x740000 = 0x40B80000`、`+0x20000 = 0x40BA0000`、`+0x20000 = 0x40BC0000` —— 逐条首尾相接。表后 `0x7A2088` 是全 0 终止项，`0x7A2098` 起是两个 `0x04xxxxxx` 指针（`0x04209BDD`/`0x04209BEB`，落在文件 API 附近，`R:nova-display-port.md §2.1` 的 `fs_*` 就在 `0x04209A2C..0x04209C28`）——`[D]` 这一段是"装载器 + 文件 API 回调"的数据区；表前 `0x7A202C-0x7A2037` 是 SHA-256 的 K 常数尾巴（`0x90befffa`、`0xa4506ceb`、`0xbef9a3f7`、`0xc67178f2`，逐字核对）`[O]`。
**含义**：①pb1..pb5 的运行地址与大小被固件**自己写的表**钉死；②`0x40000000` 这一族是 **flash 侧地址**（与我们的红线"`0x40000000` 永不触碰"同一个区域，说明它确实是 flash 映射窗口，不能写）`[I]`。

### 4.3 别人做过的"OSD / plane 注入"盘点（回答任务里那句"有没有前人做过"）

| 谁 | 做到哪一步 | 能不能拿来用 | 证据 |
|---|---|---|---|
| **NOVA (GX80)** | 完整：present 合成 + 显示所有权（冻结交换）+ 平面源钉住 + 可见性掩码；OSD 画字真机验证 | **能**，A 线的唯一完整先例 | `F7:105-110,311,328`；`disp.c` |
| LumiMod (S5) | 有 UI hook/回调表、软件 OpenVG 渲染器；**地址与格式全是 S5 的** | 思路能借，代码不能 | `X4a:24-27,49-55` |
| flickering-star (GM5) | 复现原生 AVIO 平面链（60 B 帧/144 B 源配置/52 B 设备记录）、部分 OpenVG 绘制；**"完整 LCD 仿真是目标、不是已实现"**，未取得物理 live-view 所有权 | 只能当**规格参考**（字段语义） | `X4b:1-10,60-70` |
| GX9 侧（除我们） | 只有 key/容器/USB 层面的成果；没有任何显示注入的公开记录 | — | `F4:115-134`；`X1`；`X4a` |

> 一句话：**A 线没有可抄的第二条路，NOVA 的 disp.c 就是唯一完整先例；而它在 GX9 上的钩点今天已经被字节级验证存在。**

---

## 5. 可直接落地的动作（编号；"落到哪"都写了具体文件）

### A 线（优先，因为它是当前唯一卡住"画面稳定"的事）

**A1. 把"接管"实现成交换抑制三件套，而不是继续持续重绘。**
做什么：新建 `port/gx9/nova_min/disp_gx9.c`（或并入 `nvdraw.c`），照 `disp.c` 的结构落 4 个补丁站点 ——
① swap 漏斗 `0x0480A442`（`b.w` → tramp；抑制分支：`*idxp = *(u16*)(rec+0x0e)`、调 `0x047F83AE` 排空 GPU、返回 1）；
② 可见性 applier `0x0406C368` 处 `bl` → hook，清 `v[4]/v[5]/v[6]`（关 plane A/B/C）；
③ 两个平面源写点（`0x047F2032`/`0x047F328C`，注意 sibling 报告给的是 `0x970f78/0x97249c` 的 GX9 映射）把 `s[2]` 钉到 F 并保留 bit28；
④ 释放：`dly_tsk(34)` → `buf_copy(F, nf)` → `vis_reapply_all()`。
依据：`disp.c:11-36,153-241,193-203`；GX9 常量见 §2.3 与附录 B1/B2。
落到：`port/gx9/nova_min/disp_gx9.c` + 复用 `plane_gx9.h`（9 字描述符、`s[1]==6`、`s[2]` 已实测）；把本报告 §2.3 表搬进 `reports/nova-display-port.md §2.2`（该表原有的一行"swap 漏斗 `0x0480a442`"现在有字节证据，可把 class 从 high 升为"已字节复核"）。

**A2. 先做最小可判定的上机实验：只装 swap 抑制，不接 UI，N=30 帧。**
做什么：载荷读记录拿 front → 装 ① → 抑制 30 次交换 → 恢复。成功判据：屏上棋盘**静止**（不再闪）、30 帧内不出现黑屏、不出现 plane A 的直方图/水平仪。失败模式与处置照 §2.4 表。
依据：`disp.c:166-177`（抑制）；`disp.c:220-227`（plane A 复现是已知失败）；`S3:1-30`（"shadow == predicted front" 是硬件事实）。
落到：`port/gx9/nova_min/` 新增 `disp_test/`（仿 `plane_test.c` 的 self-test 结构）+ `out/GX9LDR_DISPHOLD.BIN`。

**A3. 把"硬件真的听我们的"变成可读数值（SHADOW 等价物）。**
做什么：GX9 无 `SHADOW_D 0x01d93640` 的对应物（map 里 REFUSE），改用**两条只读取值**：表面记录 `+0x10/+0x14` 与平面表 `0x05F8D890+0x0c`（`R:nova-display-port.md §2.3`）；每次 poll 比对，不一致就打印并放弃接管（不要硬撑）。GX80 的对应逻辑是 `disp.c:164,266-267,282-284`。
落到：`port/gx9/nova_min/check_nvdraw.py` 断言集 + 载荷日志字段（`held`, `shadow_ok`, `reapplies`）。

**A4. 给 A 线补一套"帧所有权"对抗测试。**
做什么：照 `emu_disp.py` 的三方交错（固件 GUI 帧序列 / NOVA 任务 / 硬件模型）+ 三种断言（NOVA 拥有 / 交还中 / 固件拥有），把我们现有 unicorn harness（342 断言）扩出显示场景；**必须带负控**（关掉 gate 要能 FAIL）。
依据：`S3:1-30`；`F7:110`（旧码 997/1000 失败、新码 0/1000）；`F7:301-305`（负控 375/1618 band 写到屏外）。
落到：`port/gx9/nova_min/test_disp_unicorn.py`（新）+ `tests/` 挂到现有门禁。

**A5. 接 UI 之后必须加"所有权守卫"，否则会盖掉固件像素。**
做什么：每个元素写前核对该矩形"要么全透明、要么仍是我们上次写的 32-bit 哈希"；否则让位。另：x/w 取 16 px 倍数（性能，不是正确性）。
依据：`hud.h:15-22`。
落到：`port/gx9/nova_min/ui_gx9.c`（未来）+ 写进 `port/gx9/PAYLOAD-RULES.md`（建议由 lead 加第 10 条）。

### B 线

**B1. UI 整块复用上游，先做"一页静态菜单"而不是完整 NOVA。**
做什么：把 `gfx.c`（0 固件地址）+ `pages.c` 的 page 结构 + 3 个页面（Interface/Tools/About）接进现有 `nvdraw.c`；屏幕只画左 720，右侧留给固件。
依据：`F5:3-7`（portable 半边零重发现）；`pages.c:269-277`；`R:nova-display-port.md §1.3`。
落到：`port/gx9/nova_min/`；先估体积（`F6:64-66` 的 +95.5 KB / +158 KB 是 M-Film 全量，三页远小于此）。

**B2. 中文/日文界面的唯一低成本路径 = FNV-1a 字符串 id + 语言块 + 自建 glyph pack。**
做什么：沿用 `mkstrings.py` 的机制（id = 英文原文哈希，无需常量）；中文块按 `NOVALANG.BIN` 的块格式加一块；**字形必须自建**（现有字体只覆盖拉丁/西里尔/希腊，19 语言列表见 `F7:54-59`），可用 Noto Sans CJK 子集化，注意 4-bit RLE 与 1/16 px 度量。
依据：`gen/mkstrings.py:1-12`；`gen/fontlib.py:1-6`；`F7:54-59`。
落到：`port/gx9/nova_min/gen/`（新）+ 台账新增一项"中日文字形集"。

**B3. 用 G9 的"原生字模/光栅器可执行"做交叉验证（可选，成本高但证据强）。**
做什么：G9 的原生字体初始化 `0x06BAE078` / 光栅器 `0x06BAE8D8` 能在 Unicorn+QEMU 里跑出与 QEMU 图形控制台**逐像素一致**的位图（`X3 native-ui:25-40`）。GX9 的对应物在 `osddata`/`osdover` 里（`[I]`）；若要做"我们画的字 vs 固件字模"的量化对比，这是现成方法。
落到：`reports/`（研究项），不进主线。

### C 线

**C1. 把装载表与 loader3 字面量写进映射表，新增 5 条 high。**
做什么：`out/gx9_port/gx9_addrmap_final.tsv` 增 5 行（pb1..pb5 运行地址，class=high，证据=`program+0x7A2038` 装载表 + `F4:44-49` TOC 大小 + 我本机核对）；另把"装载表"本身作为一条结构记录（`0x04622038` 运行时）。
依据：附录 B4；`R:parallel-work.md §2.3`。
落到：`out/gx9_port/gx9_addrmap_final.tsv` + `reports/gx9-mapping-status.md`（数字 347/917 → 建议 +5）。

**C2. 把"换机型先做三件事"固化成脚本/清单。**
三件事：①在 loader3 里按**内容**找 program 基址（G9 在 `0x488`、GX9 在 `0x490`）；②在 program 里按**形状**找 5~6 条 `{flash 源, 运行址, 运行址, size}` 装载表；③验 `program+size == pb1`。三件事互相独立，任一不同就说明基址或版本判断错了。
依据：§4.1 方法 1-3；`X3 native-ui:6-14`、`recovery:26`。
落到：`tools/`（新脚本）+ `reports/`（方法卡）。

**C3. 新机型第一步先判 encMode。**
做什么：`encMode=2` ⇒ 10 轮 AES + 可能公开 key（`X5 lumix.mjs:8-17` 表里只有 GH2/GF2/GF3/G3/GX1）；`encMode=3` ⇒ 5 轮 + ECDSA，key 只能从机身取（GX9/G97/G9 都是这一类）。`keys.json` 经核**没有 GX9**（附录 B5）。
落到：`reports/upd-format.md` 加一节"encMode 判定树"。

**C4. 别把 G97 的 USB 寿命当 GX9 的约束。**
G97 每次上电只能 ~40–75 条命令（`X1:20-22,86-91,111-118`），但 GX9 上 flickering-star 做到 ~1900 reads/session、我们也多次 MB 级 dump。C 线换机型时**重新测寿命**，不要预设上限。
落到：`reports/usb-handlers.md` 备注。

---

## 6. 明确不能用的 / 与实测冲突的（不和稀泥）

| # | 外部说法 | 出处 | 我们的实测 | 判定 |
|---|---|---|---|---|
| ① | "GX9 `program` loads at `0x00080000`（GX80: `0x20000`）"，并由此得 `linked = file_offset + 0x80000` | `F1:37`；`F4:58-61`；`F2:30-33`；`sdk/gx9.h` 的 `GX9_PROGRAM_DEST` | `load` 字段三机同为 `0x80000`（GX9/GX80/G97），**不是链接基址**；真基址 `0x03E80000`（4 地址唯一命中、`program_end==0x047F0000`、pb 服务地址自洽、loader3 字面量 `0x03E80000`、装载表、G9 方法互证） | **❌ 冲突，且量级 0x3E00000≈65 MB**。他们的换算式会把所有地址整体偏低，绝不能进我们的 `sdk/` |
| ② | "一切都卡在 GX9 AES key，离线无事可做" | `F1:20-21,31-32`；`F4:111-113` | 我们的 key 在 `secrets/gx9_key.hex`，`sha256(raw)=527bb069…31ac9b` 与公开指纹逐位相同，35/35 节 SHA 命中 | **对他们的项目成立，对我们不成立**。不要把这个阻塞写进我们的计划 |
| ③ | "key 在 fw 1.4 的 `program+0x8d0284`，我们的 1.5.1 会版本平移" | `F4:40-41,98-100` | 官方 1.5.1 包里 `program+0x8d0284` 那 16 B **全 0**（只是槽位）；我们手上的 key 取自 1.5 机身、指纹命中 ⇒ **未平移**（`[O]` 附录 B6） | **⚠️ 过度保守**。方法对、结论对我们的版本不适用 |
| ④ | "G81 的 `03_program.bin` 熵 8.0 bit/byte ⇒ 不能反汇编，这条路烧时间" | `X2:30-33` | GX9 的 `program` 解密后是明文字节码（我们已解 35/35 节、`out/gx9_dec/03_program.bin` 里 SHA-256 K 常数、ARM 指令、字符串都可见） | **⚠️ 只对他们的材料成立**（他们没拿到 G81 的 key）。不能外推成"Lumix 代码不可反汇编" |
| ⑤ | "dispatcher 每次上电只能 40–75 条命令，USB 路已耗尽" | `X1:111-118` | GX9：flickering-star ~1900 reads/session；我们多次 MB 级 dump（`R:HANDOVER` 一表：442 KB / 8.25 MB / 14.5 MB / 7.25 MB） | **⚠️ G97 专属**。别把约束带过来 |
| ⑥ | `sdk/gx9.h` 里的 GX9 入口地址 | `sdk/gx9.h:1-15`（"THIS FILE IS NOT USABLE YET… every firmware address below is a PLACEHOLDER marked TODO_GX9"） | — | **🚫 不可用**：它是待填空的清单，不是数据。任何人都不要从中 import 常量 |
| ⑦ | `natmenu_table.inc`（392 条地址）可"改地址"复用 | `R:nova-port-spec.md §M14`；他们自己也否（`F5:41-43`） | GX9 菜单结构不同 | **🚫 整表作废**，只能重建 |
| ⑧ | 我们交接 §三-5："`0x0480A442` 疑似不是 `eglSwapBuffers`" | `R:HANDOVER-2026-12-06.md:44` | 它确实**不是** EGL 本体（那是 `0x047F9CE7`，`X4a:37`），但它是**交换漏斗**：起始字节 `40 4a 70 b5` 与 `disp.c:14` 的 `SWAP_ORIG` 完全一致且全 pb1 唯一 | **✅ 澄清而非推翻**：这条不该记为"死路"，它是 A 线唯一正确的钩点 |
| ⑨ | 交接 §四-1 备选"或 commit `0x047F32A0`" | `R:HANDOVER-2026-12-06.md:49` | GX80 的教训：只钩 present 会漏掉 frame-begin 那次交换（`S2:3-6`、`F7:105-109`） | **⚠️ 建议删掉这个备选**，只留 swap 漏斗 |
| ⑩ | GX9 的 `eglSwapBuffers` 名字表 | `X4a:33-40`（126 个具名导出） | 与我们的 `0x047F9CE7` 字节相符（以 `bl` 开头的 thunk）；与 `0x0480A442` 是**两个不同函数** | ✅ 补充（解决命名歧义） |

**补充我们既有结论的两条（不是冲突，是增益）**：
- 交接 §二 的地址表可以加两行：`program 装载表 0x04622038`（5×16 B）、`SWAP_LIT 0x0480A544 = 0x07DF5BFC`。
- 交接 §二 的 `SCR_LCD 0x07F98248 / 记录 +0x10/+0x14 / +0x0e 索引 / stride 5120` 与 GX80 的 `disp.c:29-36,104-114` **字段布局完全同构**（含 `& ~0x10000000` 的 bit28 掩码）——`[D]` 我们的记录解析可以照 `rec_of()/front_of()` 直接写，不需要再逆向。

---

## 7. 我读不到的东西（边界，别当成"没有"）

1. **`map/` 目录不在公开仓库**：`F7:1-4` 明说 `out/b3/`、`tmp/…`、`map/…`、`live/…` 是原工作树路径、**不在本仓库**。所以 `map/display-ownership.md`、`map/native-overlays.md`、`map/g9-ports.md` 这些最细的文档我拿不到；A 线只能靠 `disp.c`/`hud.h` 源码 + `ENGINEERING-NOTES` 反推。已足够（源码比文档硬）。
2. **flickering-star 的 GX9 RAM dump 未公开**（`F4:120-122`）：他们公布的 GX9 图形名表来自本机 1.5 组件，dump 不给。我们的 `SCR_LCD` 候选仍只能靠自己的 dump。
3. **GX9-nova 的 `gx9n.tar.gz`（6.9 MB）未展开**：本报告只读了 `GX9-nova-main/` 目录树；`gx9n.tar.gz` 与 `GX9-nova-main` 的关系未核对（若它是另一个快照，可能有额外文档）`[I]`。
4. `ghidriff-main` 与 `open-camera-firmware` 的**大规模语料**（README 声称 128 机型 / 100 万反编译函数）**不在本地**：本地只有 `lib/utils.mjs` + `brands/*.mjs`（`open-camera-firmware`）与工具源码（`ghidriff`）。所以"跨 128 机型比对"这件事本轮无法评估，只能评估其 encMode 判定逻辑。
5. **本批材料里没有日文文档**：6 份 GX9-nova 文档、ENGINEERING-NOTES、G97/G81/G9/flickering-star 全是英文（G81 报告有德语痕迹，正文英文）；Panasonic 侧只有二进制 UPD，没有随包日文说明。所以任务里"日文关键材料给原文摘录 + 中文要点"这一条**本轮无对象**；日语内容要到 `gen/lang` 的多语言体系（`lang/*.txt`，19 种语言，不含日语）才出现，属 B 线待建项。

---

## 附录 A：原文关键摘录（带文件与行号）

**A-1 显示所有权（A 线核心，`F7 = developer/docs/ENGINEERING-NOTES.md`）**
```
105 | - **Display ownership (`src/disp.c`, `map/display-ownership.md`).** Root causes of the menu glitches: a second buffer
106 |   swap at frame begin (0x973d88 -> 0x966cf0 -> 0x9720e4) that bypassed the old hook at 0x966d08; plane A (live histogram,
107 |   level gauge) is a separate hardware layer above the UI plane; the firmware hides the UI plane at screen transitions.
108 |   New design: the swap funnel 0x964408 is frozen and the visibility applier at 0x2b583c is forced while NOVA owns the
109 |   screen; close hands back on one complete firmware frame. ...
110 |   Adversarial test `test/disp/emu_disp.py`: old code fails 997/1000 trials, new code 0/1000.
```

**A-2 菜单帧序列的 4 个竞态（`F7:286-305`，节选）**
```
289 | 1. *Render vs swap*: NOVA draws into the displayed buffer band by band (25–100 ms on the camera); the GUI task could
290 |    present in the middle: either the half-drawn buffer became the back buffer and was overdrawn by the firmware, or
291 |    (before the copy mode was "ready") a firmware frame of the camera screen / camera menu was swapped in — and with the
292 |    present held, the next NOVA redraw could be up to 1 s away. ...
296 | Fix: the tramp brackets every present with `hud_enter()`/`hud_leave()` (`hud_inflight`); NOVA raises the hold or the
297 | **render gate** first and then waits until no present runs (Dekker order with DMB; `present_quiet()` sleeps 1 ms
298 | steps, ≤ 200 ms). ...
```

**A-3 HUD 合成机制（`S2 = developer/src/hud.h:3-21`）**
```
 3 |  * Mechanism ("exclusive-rect compositing", map/native-overlays.md §1):
 4 |  *   1. Swap hook (night 4: moved from the present 0x966d08 to the swap funnel 0x964408 owned by disp.c, which sees
 5 |  *      EVERY buffer exchange, including the frame-begin swap that bypassed 0x966d08). Before each real swap,
 6 |  *      hud_swap_begin() waits for the GPU (eglWaitClient 0x98b31f), then copies every visible element sprite into the
 7 |  *      BACK buffer ...
13 |  *   2. Own updates. Between firmware frames hud_tick() (NOVA task) writes changed sprites straight into the FRONT
14 |  *      (displayed) buffer. The firmware never renders into the front buffer, ...
15 |  *   3. Ownership guard. NOVA only writes pixels it owns: before writing a rect in buffer b it checks that the rect is
16 |  *      either fully transparent or still holds exactly what NOVA wrote there last time (32-bit hash per element and
17 |  *      buffer). ...
```

**A-4 抑制/释放的确切语义（`S1 = developer/src/disp.c`）**
```
170 |         if (!go) {   /* frozen: no buffer exchange, index unchanged */
173 |             *idxp = r ? p_peek16(r + 0xe) : 0;
174 |             if (disp_sync_on) ((u32 (*)(void))EGL_WAIT_CLIENT)();   /* flush the GPU queue as the swap would have */
175 |             DS.suppressed[si]++; ...
198 |         if (nf && nf != F) { buf_copy(F, nf); hud_buffer_copied(F, nf); }  /* F becomes the back buffer: give it the frame */
 52 | volatile u32 disp_release_wait_ms = 34;   /* hand-back: sleep before reusing F (2 refreshes: the new address latches at a vsync) */
```

**A-5 装载表 / 基址（C 线；G9 文档 `X3`）**
```
X3 native-ui.md:6-14   The hash-verified main program contains a five-entry postboot load table at `0x069272F0`, used by
                       the loader at `0x062A54FC` … Each `LOAD` header provides initialized-data copy and BSS bounds. The
                       native loader uses the `0x8...` RAM alias while ordinary pointers use the lower alias.
X3 recovery.md:26      The verified loader3 instruction at `0x70` loads PC from the literal at `0x488`, whose value is `0x060A0000`.
```

**A-6 B 线 UI 与字模（`F6 = DESIGN.md`）**
```
 3 | Screenshots: `tmp/dayUI/shots/` (47 PNGs, including side-by-side comparisons ...). Tested in the simulator only. Nothing has run on the camera yet.
10 | | Barlow / Barlow Condensed scale xs13 sm16 md20 mdb20 lg27 xl50 num84, label art lbig54 lname25 lsm13 | ... Same 4-bit RLE format. Kerning and advances in 1/16 px.
19 | ... Screen change: a 220 ms fade-in of the new screen ... A band renderer cannot keep a snapshot of the old screen.
64 | - NOVA.BIN: 264,828 → 360,352 B (+95.5 KB).
65 | - BSS grew by +158 KB ... `_end` = 0x8ec558, which is 15 KB below the 0x8f0000 assert.
66 | - **GX80LDR_nova.BIN no longer links.** Base 0x800000, limit 0x8b0000 ...
```

**A-7 真机状态（`F3 = README.md`）**
```
81 | > **NOVA is pre-release software.** I have tested the current release (v1.0.0) in an emulator, in the PC simulator, and fully on my own **Lumix GX80 (region EG)** running firmware **1.2 and 1.3** ...
```

**A-8 A 线唯一完整先例的"能力"表（`F7:311,328`）**
```
311 | | Menu | Own menu (M-Film style, `DESIGN.md`) ... | CPU drawing into the camera's OSD buffers, band by band (138 KiB buffer); while open the firmware's present is held, and until it is, the HUD copies NOVA's frame into every frame the firmware presents | OSD drawing verified on camera (Doom); menu-frame copy emulated |
328 | | Overlays | **HUD**: every live-view overlay is a native-like element composited by the firmware's own present into free screen areas only ... | present hook 0x966d08 + ownership guard: NOVA never overwrites firmware pixels | compositor emulated with the real present path; never run on camera. |
```

---

## 附录 B：本机字节复核（全部只读，可重跑）

**B0 环境**：`cd /d/deepseek-harness/default-workspace/nova-gx9`，`export PYTHONIOENCODING=utf-8`。输入全在 `out/gx9_dec/`。

**B1 swap 漏斗 == `SWAP_ORIG`，且全 pb1 唯一**
```python
d=open('out/gx9_dec/05_postboot1.bin','rb').read(); P=0x047F0000
print(d[0x0480a442-P:0x0480a442-P+12].hex(' '))       # 40 4a 70 b5 14 3a 0c 46 05 46 01 46
print(d.count(bytes([0x40,0x4a,0x70,0xb5])))           # 1  ← 全 4.4 MB 唯一
```
⇒ `[O]` 与 `disp.c:14 SWAP_ORIG` 一致；`subs r2,#0x14` 与 `disp.c:12` 注释一致。

**B2 swap 字面量 / 回写点 / applier / SetGfx 签名**
```python
import struct
pb=open('out/gx9_dec/05_postboot1.bin','rb').read(); pr=open('out/gx9_dec/03_program.bin','rb').read()
site=0x0480a442; lit=((site+4)&~3)+0x100
print(hex(lit), hex(struct.unpack('<I', pb[lit-0x047F0000:lit-0x047F0000+4])[0]))   # 0x480a544 0x7df5bfc
print(pb[0x047f420a-0x047F0000:0x047f420a-0x047F0000+2].hex(' '))                 # 38 b5
for a,n in ((0x0406c368,4),(0x0407f9aa,6),(0x0406c2b2,4),(0x0405f850,10),(0x047f83ae,10)):
    base,buf=(0x047F0000,pb) if a>=0x047F0000 and a<0x04C30000 else (0x03E80000,pr)
    print(hex(a), buf[a-base:a-base+n].hex(' '))
```
实测输出：`0x480a544 0x7df5bfc`；`38 b5`；`13 f0 1f fb`；`10 b5 ce b0 04 46`；`2d e9 f0 4f`；`2d e9 f0 4f b5 b0 04 46 00 20`；`70 b5 43 f2 00 05 fe f7 c3 fc`。
⇒ `[O]` 与 §2.3 表逐项一致。**注意**：`0x480a544 = site+0x102`，不是 `site+0x104`（GX80 的 site 8 对齐才凑巧相等）。

**B3 loader3 里的 program 基址**
```python
d=open('out/gx9_dec/02_loader3.bin','rb').read()
print(d[0x488:0x49c].hex(' '))                      # e3a01001 | 00 00 e8 03 | ...
print(d.count(bytes.fromhex('0000e803')))           # 1
print(d.count(bytes.fromhex('0000e883')))           # 0  (没有 0x83E80000)
```
⇒ `[O]` `+0x490 = 0x03E80000`，唯一。

**B4 postboot 装载表**
```python
import struct
pr=open('out/gx9_dec/03_program.bin','rb').read()
for k in range(6):
    o=0x7a2038+0x10*k
    print(k, [hex(x) for x in struct.unpack('<4I', pr[o:o+16])])
```
实测：`(0x40000000,0x47f0000,0x47f0000,0x440000)` / `(0x40440000,0x4c30000,0x4c30000,0x740000)` / `(0x40b80000,0x5370000,0x5370000,0x20000)` / `(0x40ba0000,0x5390000,0x5390000,0x20000)` / `(0x40bc0000,0x53b0000,0x53b0000,0x1c0000)` / `(0,0,0,0)`。
⇒ `[O]` 与 §4.2 表一致；大小与 `F4:44-49` 的 TOC 完全吻合。

**B5 `open-camera-firmware` 的 key 目录里没有 GX9**
```python
import json; k=json.load(open('nova-work/open-camera-firmware-main/keys.json',encoding='utf-8'))
print(list(k))                                       # ['_comment','lumix'] —— 无 GX9/G9/GX80 条目
```
⇒ `[O]`（配合 `lumix.mjs:8-17` 只有 GH2/GF2/GF3/G3/GX1 五把 encMode=2 的 key）。

**B6 1.5.1 官方包里 key 槽为 0、policy 为 0**
```python
d=open('out/gx9_dec/03_program.bin','rb').read()
print(d[0x8d0284:0x8d0294].hex(), set(d[0x8d0284:0x8d0294])=={0})   # 16×00 True
print(d[0x9801a:0x9801c].hex())                                      # 0000
print(hex(0x03E80000+len(d)))                                        # 0x47f0000
```
⇒ `[O]` 支持 §6-③ 与"`program` 末 == pb1 起"。

---

## 附录 C：一句话交接给 lead

- **能立刻改方案的两条**：①A 线只钩 swap 漏斗 `0x0480A442`（字节已验），删掉"钩 commit `0x047F32A0`"的备选；②闪烁的根因是交换，不是重画，修法 = 抑制交换 + 可见性掩码 + 平面源钉住三件套，或者退一步用 "每次交换前合成进 back buffer + render gate"。
- **新证据两条**：`program+0x7A2038` postboot 装载表（5 条，pb1..pb5 全中）、`loader3+0x490 = 0x03E80000`。
- **不能碰的三样**：`sdk/gx9.h`（全 TODO）、`natmenu_table.inc`（GX80 专属 392 地址）、他们那句"`0x80000` 是链接基址"。
