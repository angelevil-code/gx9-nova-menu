# 让 NOVA 的画面稳定上屏：冻结交换（swap 抑制）钩

> 生成：2026-12-06 · 角色 `frame-hook` · 项目 NOVA-GX9
> 只读输入：`out/gx9_dec/{03_program,05_postboot1}.bin`、`reports/{HANDOVER-2026-12-06,docs-digest,swap-hook-constants,osd-publish,surface-hunt,nova-display-port,plane-present,loader-stub}.md`、
> `repo/developer/src/{disp.c,hud.h,gfx.c,gfx.h,plat.h}`、`port/gx9/{PAYLOAD-RULES.md,sdk/gx9.h,nova_payload_gx9.ld}`、`port/gx9/nova_min/{plat_gx9.c,plat_gx9.h,nvdraw.c}`、`out/loader_gx9.bin`、`out/ramdump/*`
> 写出（仅这几处）：`port/gx9/hookdraw/**`、`reports/frame-hook.md`、`out/GX9LDR_DISPHOLD.BIN`、`out/GX9LDR_HOOKDRAW.BIN`
> **未改** `repo/`、`CURRENT.md`、`_todo.json`、任何既有 `reports/*.md`、`port/gx9/nova_min/**`（只读+复制）。
> 标注：`[O]` 直接观测（可逐字节/逐指令复核）、`[D]` 机械推导、`[I]` 推断（须真机确认）。

---

## 0. 一页纸

| 问题 | 答复 |
|---|---|
| **钩哪个点** | **swap 漏斗 `0x0480A442`**（postboot1）。字节 `40 4a 70 b5` 在 4,456,448 B 的 postboot1 里**只出现 1 次**；12 字节签名也唯一 `[O]`。这是 GUI 侧**交换唯一入口**，`0x047F420A` 是它唯一的调用者 `[O]`。 |
| **怎么钩** | 漏斗前 4 字节换成 `b.w` → **近端 stub `0x03E9F098`**（我们自己的 loader 槽里 104 B 填充）→ 调 `hook_swap(surface, idxp)`：**抑制**时把 `*idxp` 写成记录里的现索引、`eglWaitClient()` 排空 GPU、**返回 1**（固件以为换过了），stub 直接 `movs r0,#1; bx lr` 不跑漏斗本体；**放行**时重放被位移的两条指令并从 `0x0480A446` 继续。 |
| **方向改过没有** | **改了。** 第一版是"每帧在 present 前合成我们的帧"，`docs-digest §2.1/§2.2` + `disp.c:73,166-177,286-305` 证明那条路不解决"固件每帧换缓冲"这个根因。现在的主线是**冻结交换**（= 上游 NOVA 在 GX80 真机上跑过的那套）。§2 写了改的原因。 |
| **产物** | `out/GX9LDR_DISPHOLD.BIN` = **8,580 B**，sha256 `43e2463b…`，`_end 0x00A377C0`，入口 `0x00A13009`；同一份字节也落成 `out/GX9LDR_HOOKDRAW.BIN`（本线任务书里的名字）。 |
| **验证到哪一步** | **52 项静态红线 + 66 项 unicorn 断言全过**（跑真二进制、并执行**真实固件字节**的 `0x047F420A` / `0x0480A442`）；含**负控**（关掉 gate 必须 FAIL）与 **4 条刻意破坏**（漏斗字节 / 字面量 / stub 填充 / 记录缓冲对）全部 fail-closed。`gfx.c` 原样，sha256 与昨天一致 `24569969…`。 |
| **`0x0480A442` vs `0x047F9CE7` 裁定** | **两个不同的函数，都在同一条每帧路径上。** EGL 名字表（`0x04BC43FC`）写的是 `{"eglSwapBuffers", 0x047F9CE7}` → 真名 `0x047F9CE6`；漏斗 `0x0480A442` 是**显示模块的交换包装**，在它体内 `0x0480A450` 调 `0x047F9CE6`。所以交接 §三.5 的"疑似不是 eglSwapBuffers"**在字面上对、在结论上误导**：它**不是** EGL 本体，但**是** A 线唯一正确的钩点（上游 GX80 钩的就是这个包装，`disp.c:11-14`）。 |
| **还差什么** | **A1 三件套的另外两件**：可见性 applier（`0x0406C368`→`0x0407F9AA`）与平面源写点（`0x0405F850` 一族）。缺它们时 **plane A（直方图/水平仪）会在冻结帧上复现**（`disp.c:220-227` 的已知失败模式）。本载荷**故意不钩**它们，因为 applier 编程的**记录布局 `v[0..10]` 在 GX9 上没测**，钩了就是猜。载荷改为**只读地把 4 个平面槽打进日志**（`PL0..PL3`），让真机日志自己回答"plane A 是否真的在"。 |

**一句话**：把"交换"变成空操作，屏幕就不再闪——这是上游在 GX80 上验证过的机制，本轮把它的 GX9 落点、字节证据、近端 stub、fail-closed 阶梯和离线验证全部做完了；**上机只剩插卡**。

---

## 1. 这次到底解决什么问题（先把话说准）

| 说法 | 对不对 | 为什么 |
|---|---|---|
| "固件每帧重画，把我们的像素盖掉" | **不准确** | 固件**每帧交换 front/back**；我们的像素画在 front 上，下一帧交换就把旧帧换上来。所以看到的是"闪"，不是"被覆盖" `[D]`（`docs-digest §2.2 A-a`、`disp.c` 的 front/back 语义） |
| "那就每帧在提交前再画一次" | **不必且更险** | 那要和 GPU 抢同一块缓冲（GPU 还没排空就在写），且在 GX80 上"只钩 present 类站点"漏过 frame-begin 的那次交换，上游为此修了三个 build `[O]`（`docs-digest §2.2 A-b`，`hud.h` 头注释） |
| "冻结交换" | **是这条** | 抑制时"不发交换 + `*idxp` 写回现索引 + 排空 GPU"，固件以为换过了；扫描输出地址从未改变 ⇒ 屏上永远是同一块 `[O]`（`disp.c:73,166-177`） |
| 旧 `GX9LDR_NOVADRAW.BIN` 的现象怎么解释 | 写两块缓冲能让"每一次交换后都是我们的"，但**交换本身没停**，只要有一块被固件重画（事件驱动）或 HOLD 到期，就又是"我们的/固件的"交替 | `[D]`；且 `HOLD` 默认 4,000 ms、`passes=140`，**观察窗口晚于 4 s 时看到的"消失"是载荷已退出**（观测伪影，见 §7.4） |

---

## 2. 我改了方案方向（以及为什么）

| 时点 | 方案 | 改的原因 |
|---|---|---|
| 第一版 | **每帧合成**：钩 swap 包装/中段，每次交换前把 NOVA 的帧画进"即将上台"的缓冲 | 只能保证"本帧是我们的"，**没有改变交换这件事本身**；而且必须在 GPU 排空之前写（否则被队列里的 GL 覆盖），要么被覆盖、要么晚一帧。根因判断错了 |
| 现在 | **冻结交换**：抑制时把交换变成空操作 | 根因是"每帧换缓冲"，不是"每帧重画"（`docs-digest §2.2 A-a`）。上游在 GX80 全量真机跑过这套（菜单/换片/HUD/LUT），`disp.c` 是完整实现不是设计稿 |

保留下来的可复用部分：载荷骨架（GXLD/entry/init_mem/日志）、表面记录读取与校验、fail-closed 安装阶梯、unicorn 框架、`plat_gx9.c`（逐字节复用 `nova_min` 的副本）、上游 `gfx.c` 原样渲染一帧。

---

## 3. 钩点证据链（每条都能一条命令复核）

复现：`python port/gx9/hookdraw/hook_evidence.py`（只读，打印下表全部字节与反汇编）。

### 3.1 swap 漏斗 = `0x0480A442`

| 事实 | 值 | 证据 |
|---|---|---|
| 入口字节 | `40 4a 70 b5 14 3a 0c 46 05 46 01 46 50 68 …` | `[O]` `05_postboot1.bin` off `0x1A442` |
| 与上游 `SWAP_ORIG` 比对 | `{40,4a,70,b5}` **逐字节一致** | `[O]` `repo/developer/src/disp.c:14` |
| **唯一性** | `40 4a 70 b5` 在 **4,456,448 B** 的 postboot1 里 **1 次**；12 字节签名也 **1 次** | `[O]` 本报告脚本；`reports/swap-hook-constants.md §1.1` 独立复核同结论 |
| 函数体（30 B） | `ldr r2,[pc,#0x100]` → `push {r4,r5,r6,lr}` → `subs r2,#0x14` →**`mov r4,r1`**→ `mov r5,r0` → `mov r1,r0` → `ldr r0,[r2,#4]` → `bl 0x047F9CE6` → `mov r0,r5` → `bl 0x04809F10` → `str r0,[r4]` → `movs r0,#1` → `pop {r4,r5,r6,pc}` | `[O]` capstone 5.0.7 |
| 调用约定 | `r0` = EGLSurface 句柄，`r1` = `int *idxp`（`mov r4,r1` 之后由 `str r0,[r4]` 写回），返回恒 `1`，只读写 `r4/r5/r6` | `[O]` 上面的指令序列 |
| **对 `docs-digest`/`swap-hook-constants` 的一处纠正** | 两份材料都把 `0x0480A448` 的 `0c 46` 读成 `mov r12,r0`；正确解码是 **`mov r4,r1`**（MOV T1：低 3 位 = Rd = 4，bit6..3 = Rm = 1；`mov r1,r0` 是 `01 46`，`mov ip,r0` 是 `84 46`） | `[O]` 手工编码 + capstone 双向确认。**这条不是细节**：`r4 = idxp` 正是"把出参指针存起来"的那一步，`str r0,[r4]` 依赖它，我的抑制分支也依赖 `r1 = idxp` |

### 3.2 交换字面量：**硬编码地址 + 写前回读**，不实现任何公式

| 地址 | 怎么来的 | 读到的 u32 | 判定 |
|---|---|---|---|
| **`0x0480A544`** | `site + 0x102` | **`0x07DF5BFC`** | ✅ 正确（载荷里就是这个常量） |
| `0x0480A546` | `site + 0x104` | `0x571007DF` | ❌ 错位 2 字节 |
| `0x0480A548` | `Align4(site+4)+0x100` | `0x07DF5710` | ❌ 公式算出来的位置是错的 |

载荷对 `u32@0x0480A544 == 0x07DF5BFC` 做**写前断言**，不符即 `verdict=REFUSE`、一个字节都不写（`PAYLOAD-RULES` 5）。stub 里重放被位移的 `ldr r2,[pc,#0x100]` 时也**不是硬编码值**，而是 `ldr r2,=0x0480A544; ldr r2,[r2]` —— 读固件自己的那个字（更忠实，且上面那条断言已经把它钉住）。

### 3.3 谁在每帧调它：调用图（全 6 段 BL/BLX/B.W 扫描）

```
0x04878962  UI 状态步 (314 B)           ← 3 个 UI 事件入口，5 个站点
  └ 0x048782DE  UI 更新 (458 B)
       └ 0x048E4B20 (18 B)  bl 0x047F32A0
            └ 0x047F32A0  display commit (590 B, 标志驱动的提交枢纽)
                 ├ 0x047F3164 → AVIO_PLANE_SetGfxDisplaySource 0x0405F850
                 ├ 0x047F2454 → 0x047F4138 → AVIO_PLANE_SetOsdDisplaySource 0x0405F50E
                 ├ 0x047F2ED6 → 0x0405FBA8（4 层地址）
                 └ 0x047F420A  **swap 包装 (26 B)**
                      └ 0x0480A442  **swap 漏斗**   ← 我钩这里
                           ├ 0x047F9CE6  eglSwapBuffers
                           └ 0x04809F10  驱动提交（cmd 0xE010 → 新前台索引）
```

| 事实 | 值 | 证据 |
|---|---|---|
| 漏斗的调用者 | **1 个**：`0x047F4218`（在 `0x047F420A` 内） | `[O]` `--callers 0x0480A442`（BL/BLX/B.W 全族） |
| `0x047F420A` 的调用者 | **6 个**：`0x047F3314/0x047F3328/0x047F3454/0x047F3490`（都在 commit 里）+ `0x047F2E46/0x047F2E5A`（在双输出呈现 `0x047F2D44` 里） | `[O]` 同上 |
| commit 的调用者 | **1 个**：`0x048E4B22` | `[O]` |
| `0x047F420A` 自检 | `u16@0x047F420A == 0xB538`（`push {r3,r4,r5,lr}`），与 `disp.c:325` 的 GX80 自检 `0x972e5a` 同构 | `[O]` |
| 频度 | **静态不可证**"多少 Hz"：commit 是标志驱动的，只有挂起标志说"该呈现了"才走 swap 分支（`047f3310 ldr r0,=…; adds r0,#0x80; bl 0x047f420a` 前面有 `ldrb/cbz`）。**但"所有 LCD 交换都经过漏斗"是可证的**（漏斗唯一调用者 → 包装的 6 个站点全部来自显示模块） | `[D]`；真机频度由载荷的 `probe flips=/n=` 与 `frames=/suppressed=/held_ms=` 直接测出来 |

> 任务书要求的"调用频度证据"：静态能给的是**拓扑**（唯一入口，无旁路），**数值**交给载荷自己测（§6 的日志字段），这比推断靠谱。

### 3.4 `0x0480A442` vs `0x047F9CE7` 的裁定（本轮最有价值的一条）

| 证据 | 内容 | 等级 |
|---|---|---|
| **EGL 名字表** | `0x04BC43F8` 起是 `{const char *name, void *fn}` 对：`0x04BC43FC → 0x04B4C559 ("eglSwapBuffers")`、`0x04BC4400 → 0x047F9CE7`。**所以 EGL 本体 = `0x047F9CE6`（Thumb）** | `[O]` |
| 漏斗体内 | `0x0480A450: bl 0x047F9CE6`（capstone 解码，目标精确命中） | `[O]` |
| 漏斗的下一个动作 | `0x0480A456: bl 0x04809F10`（驱动提交，cmd `0xE010`，返回新前台索引），然后 `str r0,[r4]` | `[O]` |
| 上游形态 | `disp.c:11-14` 的 `SWAP_SITE 0x964408` 字节就是 `40 4a 70 b5`，`disp.c` 在那里装 trampoline；`hud.h` 明说"钩 swap 漏斗而不是 present，因为它看到**每一次**缓冲交换" | `[O]`（源码） |

**裁定**：
1. **`0x047F9CE6` = eglSwapBuffers**（由固件自己的 EGL 名字表证明，不是靠字符串猜）。
2. **`0x0480A442` ≠ eglSwapBuffers**，它是显示模块的交换包装（"AVIO present"）：调 eglSwapBuffers → 调驱动提交 → 把索引交回。HANDOVER §三.5 的怀疑**在字面上成立**。
3. **但它是 A 线唯一正确的钩点**：`0x047F420A` 是唯一写 `rec+0x0e` 的地方，而它只经漏斗交换；钩 EGL 本体则要处理 3 个调用者（其中 2 个在显示初始化/拆除模块里），钩错了会在开机初始化阶段插一脚。
4. 结论：**"不是 eglSwapBuffers" 不是否定它的理由，而是它之所以好钩的理由**（30 B、边界清晰、字节唯一、单一调用者）。

---

## 4. 钩子上下文安全性（能不能在那一刻跑我们的代码）

| 问题 | 答复 | 证据 |
|---|---|---|
| 中断上下文？ | **不是**。漏斗 → `0x047F9CE6` → 消息队列请求/回复（`0x0483CBDA`，cmd `0xE010`，**有返回值** ⇒ 同步等待），ISR 里不能阻塞 ⇒ 这是**任务上下文** | `[D]`（`0x04809F10` 的反汇编：`movw r2,#0xe010; bl 0x483cbda; ldr r0,[sp,#4]`） |
| 哪个任务？ | GUI/UI 任务。上游 `disp.c:2` 同位置注明 "GUI task 163 has 5 KiB"（GX80） | `[O]`（源码）+ `[I]`（GX9 栈大小未测） |
| 栈够不够？ | `hook_swap` 帧 **64 B**，整条最深调用链（`hook_swap→sample_buffer→hash_buffer` / `→rec_find→rec_load` / `→unhook`）最坏 **140 B**（`-fstack-usage` 实测，静态红线第 8 组断言 ≤512 B）；stub 自己的帧 24 B | `[O]` `out/hookdraw.su` |
| 能不能调 `dcache_clean 0x0432688C` | **能**（ARM 模式，地址偶数不加 Thumb 位）。抑制路径只在"放行/卸载"时用它 | `[O]` `gx9.h`、昨天已真机验证的上屏载荷同款调用 |
| 能不能调 `os_sleep_ms 0x041B2F35` | **钩子里一次都不调**（睡眠会把 GUI 任务卡在交换点）。只有 `entry()` 在装载期调 `dly_tsk` | 源码 + 静态红线（钩子路径里没有 `dly_tsk` 引用） |
| 能不能调 `eglWaitClient 0x047F83AE` | **能且必须调**（上游抑制时就这么做：`disp.c:172`，把 GPU 队列排空，代替那次不发的交换）。`|1` 调用（`PAYLOAD-RULES` 9），静态红线断言镜像里**只有奇数形式** | `[O]` + `[D]` |
| 每个钩子入口做多少工作？ | **有界**：`rec_find`（≤2 次记录读，共 ~20 次 32 位读）+ `*idxp` 写 + 一次 `eglWaitClient` + 每 8 帧一次 8×64 指纹采样。**不写卡、不分配、不睡眠、不写像素** | 源码；unicorn 断言"holding 期间日志文件不变" |
| 重入？ | 不会。我们的钩子不调 EGL 交换、不调自身 | `[D]` |

---

## 5. 载荷行为（`port/gx9/hookdraw/`）

### 5.1 文件集

| 文件 | 作用 |
|---|---|
| `hookdraw.c` | 载荷本体：配置、记录读取/校验、近端 stub 安装/卸载、抑制钩、只读探针、日志 |
| `sites.h` | 每一个固件地址 + 它的证据（`[O]`/`[D]`）+ 为什么这么用 |
| `stub.S` | 48 B 近端 trampoline（抑制/放行两条路），**无重定位**，作为数据被载荷携带 |
| `blob.S` | 把 `stub.S` 的段镜像 `.incbin` 进镜像 |
| `hookdraw.ld` | `ENTRY(entry)` + `INCLUDE ../nova_payload_gx9.ld` |
| `plat_gx9.c` / `plat_gx9.h` | **逐字节复制** `port/gx9/nova_min/` 的同名文件（静态红线第 10 组断言 sha256 相同） |
| `build_hookdraw.sh` / `check_hookdraw.py` / `test_hookdraw_unicorn.py` | 一条命令构建 + 52 项静态红线 + 66 项 unicorn 断言 |
| `hook_evidence.py` | 本报告所有字节证据的一键复现 |

### 5.2 为什么必须有一个"近端 stub"（这条最不直观）

载荷在 `0x00A13000`，漏斗在 `0x0480A442`：**相距 62 MiB**，而 Thumb-2 `B.W`/`BL` 只有 **±16 MiB**。所以不能从站点直接跳进载荷。

选点：**`0x03E9F098`** —— 即我们自己的 loader 钩槽（`0x03E9F000`，1.53 版已装进相机）那 **256 B 代码窗的第 152..256 字节**。`reports/loader-stub.md` 写明"代码窗 256 B 里用了 152 B，余 104 B"，`out/loader_gx9.bin` 的 `0x98..0x100` 实测是 `0xFF` 填充 `[O]`。距离 `0x0480A442 - 0x03E9F098 = -9,876,398`（**9.42 MiB < 16 MiB**）`[D]`。
装之前逐个字节断言这 104 B 仍是 `0xFF`，不是就 `REFUSE`（`why=0x22`）。

> 副作用与约束：这段填充属于 loader stub 的同一页。**将来 loader stub 若长过 152 B，会和它冲突**——写在 `sites.h` 的注释里，两侧都属于本项目的 patch，改一侧要同步另一侧。

### 5.3 stub 的两条路（48 B，有界）

```
stub_h:
  push {r0-r3,r12,lr}      @ 24 B，保持 SP 8 字节对齐（AAPCS；C 侧可能用 ldrd/strd）
  ldr  r3, Lhook           @ 载荷填入 hook_swap|1（奇数，PAYLOAD-RULES 9）
  blx  r3                  @ hook_swap(r0=surface, r1=idxp) -> 1 抑制 / 0 放行
  cmp  r0,#0 ; bne Lsup
  pop  {r0-r3,r12,lr}      @ 放行：把入口寄存器原样还给固件
  ldr  r2, Lsite           @ 重放 #1：被位移的 ldr r2,[pc,#0x100]
  ldr  r2, [r2]            @   —— 读的是固件自己的那个字（0x0480A544）
  push {r4,r5,r6,lr}       @ 重放 #2
  ldr  r2, Lcont ; bx r2   @ 从 0x0480A447 继续（FUNNEL_CONT|1）
Lsup:
  pop  {r0-r3,r12,lr}
  movs r0,#1               @ 漏斗本来就恒返回 1 ⇒ 固件看不出区别
  bx   lr
  .word 0 (hook) ; .word 0x0480A544 ; .word 0x0480A447
```

### 5.4 `hook_swap` 的语义（= 上游 `disp_swap_pre` 的 GX9 版）

```
hook_swap(surface, idxp):
  rec = 由 surface 反查记录（SCR_LCD 或 SCR_TV 的 +0x2c，且 [rec+4] == surface）
  记录不成立            -> 返回 0（放行这一次交换；只计数，不写像素）
  预算到（frames/HOLD） -> 恢复站点原字节 + 写终态日志 + 返回 0（这一次交换真的发生 = 交还）
  否则：
      *idxp = rec+0x0e（现前台索引，不变）
      eglWaitClient()            # 排空 GPU，代替那次不发的交换
      每 8 帧：sample(front) == 我们画的那一帧的指纹？ -> intact=n/m
      返回 1                     # 抑制
```

`entry()` 的顺序是 **先装钩、再画**：先保证交换被冻结，再把 NOVA 的帧画进**正在被扫描**的 `front`（`idx==1 → +0x10`，否则 `+0x14`，`disp.c:114`）。这样"我们画的那一帧"一定是屏上那一帧。

### 5.5 fail-closed 阶梯（写前 9 条断言，写后 2 次回读）

| # | 断言 | 不符时 |
|---|---|---|
| 1 | 漏斗 4 字节 == `0xB5704A40` | `REFUSE why=0x21` |
| 2 | 漏斗前一条 `u16@0x0480A43E == 0xE8BD`（函数边界） | 同上 |
| 3 | `u32@0x0480A544 == 0x07DF5BFC`（字面量） | 同上 |
| 4 | `u16@0x047F420A == 0xB538`（它的唯一调用者还在） | 同上 |
| 5 | loader 槽首 8 字节 == `0xB088B57F`（1.53 钩还在） | `why=0x22` |
| 6 | 104 B stub 槽全 `0xFF` | `why=0x22` |
| 7 | 内嵌 stub 形状（48 B / `push.w` 开头 / 1 个 `blx` / 3 个字面量） | `why=0x24` |
| 8 | `enc_bw` 成功且 `dec_bw` 解回 stub 地址 | `why=0x25` |
| 9 | `hook_swap` 地址必须**奇数** | `why=0x28` |
| 写后 | stub 逐字节回读 / 站点回读 == 我们的 `B.W` | `why=0x26` / 恢复原字节 + `why=0x27` |

> 阶梯真的生效了两次：调试期它先后以 `why=0x25`（我的 C 解码器没做 25 位符号扩展）和 `why=0x26`（回读比较把"填入的 hook 字面量"当成差异）拒绝了安装。这两条都是**载荷自己抓到的 bug**，不是我看出来的。

### 5.6 配置（卡根 `a:\HOOKDRAW.CFG`，8.3 文件名，可选）

| 键 | 默认 | 含义 |
|---|---|---|
| `HOOK` | 1 | 1 = 装抑制钩；**0 = 只读飞行**（只跑探针、写日志、一个字节不改） |
| `FRAMES` | 300 | 抑制多少次交换后交还（任务书的最小实验用 `FRAMES=30`） |
| `HOLD` | 15000 | 或这么多毫秒后交还（0 = 只按帧数） |
| `SETTLE` | 3000 | 等显示起来 |
| `PROBE` | 1 | 只读探针：60 个采样点的 `idx` 翻转次数 + 缓冲 A/B 差异 + 4 个平面槽 |
| `DRAW` | 1 | 是否把 NOVA 的帧画进 `front`（否则只是冻结固件的画面） |
| `INTACT` | 1 | 是否每 8 帧核对"冻结的帧还是我们的" |
| `PATTERN` | 0 | 0 = 棋盘 + 两块纯色（与昨天真机见到的图案相同）；1 = 满屏品红（"是不是我们画的"一枪定死） |
| `INV` | 1 | 读缓冲前是否 `clean+invalidate`（用 `0x04326778`，map high） |

---

## 6. 验证（离线，全部可复跑）

### 6.1 一条命令

```bash
cd nova-gx9
sh port/gx9/hookdraw/build_hookdraw.sh          # 编译 → GXLD → 52 静态 → 66 unicorn → 交付
```

产物数字：

| 项 | 值 |
|---|---|
| 文件 | `out/GX9LDR_DISPHOLD.BIN`（= `out/GX9LDR_HOOKDRAW.BIN`，字节相同） |
| 大小 | **8,580 B**（`text 8,552 / data 28 / bss 140,769`；`_end 0x00A377C0`；槽上限 `0xB33000`） |
| sha256 | `43e2463ba545855591645b74e3e7385884cfa572e62a535daf694bc3a1386ff2` |
| `gfx.c` sha256 | `2456996961ad2f01d7a3b9b9d5dfbc007cc7aa81be046be5a4bb26b73a86b180`（**与昨天一致 = 原样未改**） |
| 入口 / 钩点 / stub | `0x00A13009` / `0x0480A442` / `0x03E9F098`（48 B） |

### 6.2 静态红线：52 项全过

| 组 | 断言 |
|---|---|
| 1 卡片 ABI（7） | `GXLD`、size 字 == 文件长、入口 `base+8+Thumb`、`_end ≤ 0xB33000` 且 `< 0xC40000`、≤ 1 MiB |
| 2 可加载性（4） | 0 未定义符号、0 重定位节、`__data_*` 在且加载源字节 == 节内容、`.data` 是唯一 LMA≠VMA 的可写节 |
| 3 NOVA 渲染器（5） | `g_band/g_fill/g_present/g_band_hash` 都有函数体；`gfx.c` hash == 上游原值 |
| 4 钩点契约（11） | 漏斗地址/原字节/字面量地址/字面量值/stub 槽/loader 槽字/两个实测缓冲/**奇数形式的 eglWaitClient**/自检值 `0xB538` 都在镜像里；镜像里**没有偶数形式的 eglWaitClient** |
| 5 stub 形状（7） | 48 B、`push.w {r0-r3,r12,lr}`、hook 字面量为 0（运行期填）、site 字面量 `0x0480A544`、续点 `0x0480A447`、恰好 1 个 `blx`、`bx lr` 收尾 |
| 6 B.W（3） | 可编码、**独立 Python 解码器解回 stub 槽**、距离 < 16 MiB（-9,876,398） |
| 7 红线（4） | 0x70 / 0x40000000 不出现；无 flash 窗口地址（排除 ASCII 串碎片）；无任何 GX80 v1.2 地址 |
| 8 栈预算（2） | 每函数帧 ≤256 B；最深钩子链 ≤512 B（实测 140 B） |
| 9 卡片契约（5） | `a:\HOOKDRAW.CFG`、`a:\HOOKDRAW.LOG`、三个 verdict 串 |
| 10 平台层复用（2） | `plat_gx9.c/.h` 与 `nova_min` 的副本 sha256 相同 |

### 6.3 unicorn：66 项断言，跑**真二进制 + 真固件字节**

模型：载荷槽 + **从 `05_postboot1.bin` 载入的真实** `0x047F420A`（26 B 包装）与 `0x0480A442`（30 B 漏斗）+ 显示状态 `0x07DF5BE8` + 表面记录 `0x07F98198` + 平面表 + 两个实测帧缓冲（8 MiB 哨兵图样）+ loader 槽；`eglSwapBuffers 0x047F9CE6` / 驱动提交 `0x04809F10` / `eglWaitClient 0x047F83AE` / cache 三个 / `fs_*` / `dly_tsk` / `sys_ticks` 打桩并计数。

| 场景 | 断言（要点） | 结果 |
|---|---|---|
| **A 抑制 3 次 + 交还**（`HOOK=1 FRAMES=3`） | 安装日志 `verdict=HOOKED why=0`；站点 4 字节 == **参考编码器**算出的 `B.W`（`94f6299e`）；stub 48 B 落在 `0x03E9F098`、hook 字面量 `0x00A13801`（奇数、指向 `hook_swap`）；**720×480 每个像素 == NOVA `g_present` 的输出**；另一块缓冲 + 守卫区一个字节没动；**3 次交换：`eglSwapBuffers` 0 次、驱动提交 0 次、`eglWaitClient` 3 次、记录索引 1→1 不变**；holding 期间**日志文件不变**（钩子不写卡）；第 4 次：站点恢复原字节、`eglSwapBuffers` 1 次、提交 1 次、记录索引变成提交答案 0；终态日志 `HOOKED-THEN-RELEASED frames=4 suppressed=3`；**站点与 stub 槽之外，固件窗口一个字节没变** | **28/28** |
| **B 负控**（`HOOK=0`） | `verdict=PROBEONLY`；站点未打补丁；帧缓冲零字节写入；**同一次调用必须真的走 `eglSwapBuffers`（1 次）且索引翻到 0** | **6/6** |
| **C 说不清就不抑制** | 钩已装，但记录不再指向实测缓冲对 → 该次交换**放行**（`eglSwapBuffers` 1、提交 1、索引由固件写），`suppressed=0`，**零像素写入** | **8/8** |
| **D 四条刻意破坏** | 漏斗字节漂移 / 字面量漂移 / stub 填充被占 / 记录缓冲对不符 → 各自 `REFUSE` 且 `why=0x21/0x21/0x22/0x14`，**站点未打补丁、stub 槽未写、帧缓冲零字节写入** | **24/24** |

Python oracle 独立重画同一幅画面（不改 C 实现）；顺带得到一个**跨报告交叉验证**：日志里 `band0=0xE55A3E46`，与 `reports/nova-display-port.md §5.4` 记录的上游 `gfx.c` band-0 哈希**逐位相同** ⇒ 渲染器确实是原样编进去的 `[O]`。

一段真实（unicorn）终态日志：

```
NOVA-GX9 DISPHOLD v1 gxld=0x00002184 when=final verdict=HOOKED-THEN-RELEASED why=0x00000000 cfg=5 …
rec=0x07F98198 surf=0x0977A200 idx=1 w=1280 h=720 stride=5120 front=0x09DB0800 back=0x09A2C800
frames=4 suppressed=3 passed=1 skip=0 eglw=3 intact=0/0 held_ms=0 band0=0xE55A3E46 mfb=0x09DB0800/0x09A2C800
probe=1 n=60 flips=0 dAB=0
PL0 out=0 sel=6 addr=0x19A2C800 sq=0x00000050 w=864 h=480
PL1..PL3 out=0 sel=0 addr=0x00000000 …
```

---

## 7. 上机验证步骤与判据（相机不在线，所以先写死"看什么"）

### 7.1 卡上放什么

```
a:\GX9LDR.BIN     = out/GX9LDR_DISPHOLD.BIN   （改名）
a:\HOOKDRAW.CFG   可选，见 §5.6（首次飞行建议 HOOK=0）
```

### 7.2 三飞顺序

| 飞次 | 配置 | 目的 | 屏上 | 日志判据 |
|---|---|---|---|---|
| **1** | `HOOK=0` | **零写入**：证明载荷在这台机上能读记录、能读平面表、能量频率 | 不变 | `verdict=PROBEONLY`、`rec=0x07F9…`、`idx=`、`flips=/n=`（≈n ⇒ 每帧都在交换）、`dAB>`0、`PL0 sel=6` |
| **2** | `FRAMES=30`（默认 DRAW=1） | **A2 最小判定**：冻结 30 次交换 | 我们的棋盘（或 `PATTERN=1` 的满屏品红）**静止不动**；30 帧内不黑屏 | `verdict=HOOKED-THEN-RELEASED`、`suppressed=30`、`passed=1`、`eglw=30`、`intact=…`（见 7.3） |
| **3** | `FRAMES=600 HOLD=15000` | 稳定观察（10 s+） | 同上，久一点；期间按一次键看是否仍冻结 | `held_ms` 与 `frames` 给出**真实交换频率**（这就是任务书要的"频度证据"） |

### 7.3 日志怎么读（判据）

| 字段 | 期望 | 不符合时说明什么 |
|---|---|---|
| `verdict=HOOKED` | 装上了 | `REFUSE why=0x21/0x22/0x24/0x25/0x26` ⇒ 固件版本/loader 槽/我的字节断言不符，**一个字节都没写** |
| `suppressed=30 passed=1` | 30 次被冻、第 31 次放行 | `suppressed=0` ⇒ 钩子没被调到（漏斗不是这条路径 / 记录不成立），看 `skip` 与 `why` |
| `eglw=30` | 每次抑制都排空了 GPU | `eglw<suppressed` ⇒ `0x047F83AE` 不是我们要的函数 ⇒ 停止 A 线，先重定位 |
| `intact=k/m` | `k==m`：冻结期间**没有别的硬件层往这块缓冲写** | `k<m` ⇒ 有第三方在写 `front`（GPU 队列未排空 / 另一条呈现路径），见 §8 处置 |
| `idx=` 在 holding 期间不变 | 扫描输出地址没动 | 变了说明还有第二条改索引的路（本次扫描没发现） |
| `probe flips/n` | 第 1 飞读到的"每秒几次交换" | `flips=0` ⇒ UI 是事件驱动的（按一次键再看） |
| `PL1..PL3` | 若 `sel=18/19/20` 的槽 `addr/w/h` 非 0 ⇒ **plane A/B/C 在用** | 这就是 §8 里"plane A 会复现"的**只读预判** |

### 7.4 必须排除的观测伪影（上一轮踩过的）

1. **HOLD 到期被当成"闪烁"**：`GX9LDR_NOVADRAW.BIN` 默认 `HOLD=4000`、`passes=140`，**4 秒后载荷就退出**；观察窗口晚于 4 s 时看到的是"载荷已退出"，不是抢帧。本载荷的 `FRAMES/HOLD` 与该现象无关（冻结期间不重画），但**判读旧载荷**时要记住这条。
2. **相机休眠/省电**：屏幕变暗不是我们的事。
3. **`intact` 只在 holding 期间采样**（每 8 帧一次），它不代表交还后的状态。

---

## 8. 风险、已知失败模式、回退

### 8.1 已知失败模式（照抄上游血泪，逐条给判据）

| 失败模式 | 现象 | 判据 / 处置 | 出处 |
|---|---|---|---|
| **只做交换抑制、不做可见性 applier** | 冻结的帧上**多出直方图/水平仪**（plane A 是 UI 平面之上的独立硬件层） | 本载荷**明确只做交换抑制**；日志 `PL1..PL3` 预判；处置见 §9 | `disp.c:220-227`，`docs-digest §2.4` |
| 交还时序 | 交还后一帧拼接/黑一下 | 本载荷的交还是"让**这一次**交换真的发生"（恢复原字节后返回 0），不做 `buf_copy`、不 sleep ⇒ 不存在"擦了 GPU 正在画的缓冲" | `disp.c:193-203` |
| 交还后立刻复用 F | 一帧 NOVA/固件拼接 | 本载荷交还后**不再写任何像素**（钩子已卸载）⇒ 不适用 | `disp.c:52` |
| 只钩 present 类站点 | frame-begin 的那次交换被漏掉 → glitch | 我们钩的是**漏斗**（唯一入口），不是 present 站点 | `hud.h`、`docs-digest §2.2 A-b` |
| **钩子内崩溃 = 相机重启** | 直接 reset | 钩子里只做有界工作（记录读 + 2 字节写 + 1 次 `eglWaitClient` + 每 8 帧一次指纹），不写卡/不睡眠/不分配；栈 140 B | `docs-digest §2.4`（`F7:411`） |
| 任务消失（我们不再被调） | 画面永远冻结 | 最坏情况：**画面停住但不黑、不崩**；按任意键触发一次交换即交还（`suppressed` 到预算）。**断电即恢复** | `[I]`，见 §8.2 |
| 自测不足 | 以为修好了 | 离线：52 静态 + 66 unicorn（含负控 + 4 条破坏）；真机：三飞 + 判据表 | 本报告 §6 |

### 8.2 风险表与回退

| 风险 | 等级 | 说明与缓解 |
|---|---|---|
| 写错地址 | 低 | 钩点字节**全 pb1 唯一** + 9 条写前断言 + 2 次回读；不符 ⇒ 一字节不写 |
| 近端 stub 槽被占 | 低 | 104 B 逐字节 `0xFF` 断言；历史上它属于我们自己的 loader patch |
| 抑制后 GUI 任务行为变化 | 中 | 固件以为交换成功（返回 1、索引不变），与我们昨天已真机验证的"继续重画"不同——这正是要观察的。**失败表现是"画面停住"**，不是崩溃 |
| `eglWaitClient` 在 GX9 上语义不同 | 中 | map `medium` / equivalents `ratio 1.0`；日志 `eglw` 直接暴露它是否被调；若真机上它阻塞，表现是 UI 卡顿（`suppressed` 增长很慢） |
| plane A 复现 | **中高（已知）** | 见 §9；`PL1..PL3` 预判 |
| 冻结期间相机自己换显示模式（进菜单/回放） | 中 | 记录会变（缓冲对不符）⇒ 钩子**自动放行**（§6.3 场景 C）；`skip` 计数上涨 |
| 断电/拔卡 | — | **只写 RAM**：4 字节代码 + 48 字节 stub + 一块帧缓冲 + 卡上一个日志。**断电即恢复**；拔卡即不装钩 |
| 变砖 | — | **不碰 flash、不碰 EEPROM、不碰 0x70/0x40000000、不上 UPD** |

---

## 9. 还差什么（A1 三件套的另外两件）

| # | 缺什么 | 为什么这轮不做 | 补上需要什么 |
|---|---|---|---|
| 1 | **可见性 applier 钩**（`0x0406C368 → 0x0407F9AA`，重放 wrapper `0x0406C2B2`，锁 13 `0x0406C278/0x0406C6D6`） | applier 编程的是记录 `v[0..10]`（out / master / PIC1 / PIC2 / **A / B / C** / UI 平面模式）。GX9 的**这个记录布局没测**，照 GX80 的偏移清 `v[4..6]` 就是猜（可能关掉 UI 平面 ⇒ 黑屏） | 真机只读：在 `0x0406C368` 处读一次 `r0` 指向的记录（需要一次性代码钩或 RAM dump 命中），把 11 个字打回来 |
| 2 | **平面源钉住**（`0x0405F850` 一族，GX9 的两个写点未定位；GX80 是 `0x970f78/0x97249c`） | 只有"接管并持续显示 NOVA 自己的画面"才需要；A2 的判据（静止）不需要 | 同上：`contract_scan.py --callers 0x405f850` 在 GX9 上目前只有 2 个站点（模式建立/提交），**没有每帧写点**——若真机上 `repoints>0`，说明还有第三条路，需要重扫 |
| 3 | **帧所有权对抗测试**（三方交错：固件 GUI 帧序列 / NOVA 任务 / 硬件模型）+ 负控 | 本轮做的是"真固件字节 + 单线程顺序调用"的 66 断言；上游 `emu_disp.py` 那种随机交错更有说服力 | 把 `test_hookdraw_unicorn.py` 的 Machine 扩成事件序列（在两次 wrapper 调用之间插"固件重画 back buffer"/"任务消失"/"记录换模式"），负控 = 关 gate 必须 FAIL |
| 4 | `FRAMES` 到期后"用户还能不能看到我们的画面" | 交还后固件立刻接管，属于产品形态问题（A1 之后） | A1 完整后再议 |

---

## 10. 复现

```bash
cd nova-gx9

sh port/gx9/hookdraw/build_hookdraw.sh                 # 构建 + 52 静态 + 66 unicorn + 交付
python port/gx9/hookdraw/hook_evidence.py              # 本报告所有字节证据（只读）
python port/gx9/hookdraw/check_hookdraw.py \
  --elf port/gx9/hookdraw/out/hookdraw.elf \
  --bin port/gx9/hookdraw/out/hookdraw.bin \
  --disasm port/gx9/hookdraw/out/hookdraw.disasm.txt \
  --su port/gx9/hookdraw/out/hookdraw.su
python port/gx9/hookdraw/test_hookdraw_unicorn.py --bin out/GX9LDR_DISPHOLD.BIN

port/gx9/hookdraw/out/build-info.txt                   # 尺寸/sha256/gfx.c hash/_end
port/gx9/hookdraw/out/hookdraw.disasm.txt              # 反汇编（含每个常量与 stub 内联字节）
port/gx9/hookdraw/out/hookdraw.su                      # 逐函数栈帧（栈预算断言的来源）
port/gx9/hookdraw/out/stubh.bin                        # 48 B 近端 stub（被 .incbin 进载荷）
```

| 结论 | 出处 |
|---|---|
| 漏斗字节/唯一性/字面量/续点/调用者 | `hook_evidence.py` §1-§3；`reports/swap-hook-constants.md §1.1-1.3` |
| EGL 本体 = `0x047F9CE6`（名字表） | `hook_evidence.py` §4；`out/gx9_dec/05_postboot1.bin` off `0x1EC43FC` |
| 抑制/交还/三件套的机制原意 | `repo/developer/src/disp.c:11-36,55-89,153-241`；`reports/docs-digest.md §2.1/§2.2/§2.4` |
| 每帧路径的调用图 | `reports/osd-publish.md §2.1/§3.4`（本轮复核：漏斗 1 个调用者、包装 6 个） |
| 表面记录字段与实测缓冲对 | `reports/surface-hunt.md §2.1-2.2`、`out/surface_candidates.tsv`、`reports/HANDOVER-2026-12-06.md §二` |
| 近端 stub 槽（104 B 填充） | `reports/loader-stub.md §0`、`out/loader_gx9.bin`（`0x98..0x100 = 0xFF`） |
| 载荷契约（GXLD/入口/r0/Thumb 位/只写 RAM/fail-closed/8.3/1 MiB/截断语义） | `port/gx9/PAYLOAD-RULES.md` 1-9 |
| 平台层复用 | `port/gx9/nova_min/plat_gx9.c`（逐字节副本，静态红线第 10 组） |
| 上游 `gfx.c` 原样 | sha256 `2456996961ad2f01…`；日志 `band0=0xE55A3E46` 与 `nova-display-port.md §5.4` 的 oracle 相同 |

---

## 11. 与既有口径的差异（如实记录，不改旧报告）

1. **交接 §四-1 的备选"或 commit `0x047F32A0`"应删掉**：commit 是标志驱动的提交枢纽，不是"每一次交换"的必经点；交换的唯一必经点是漏斗（本报告 §3.3 的调用图 + `docs-digest §2.2 A-b`）。
2. **交接 §三-5 的"疑点"正式结案**：`0x0480A442` 不是 eglSwapBuffers，但它是 A 线的正确钩点；判据是字节与调用关系，不是符号名。
3. **`docs-digest §2.3` / `swap-hook-constants §1.1` 把 `0c 46` 读成 `mov r12,r0`**：实际是 `mov r4,r1`（§3.1 最后一行）。不影响它们的结论，但影响"r4 = idxp"这条寄存器事实。
4. **`docs-digest §2.3` 的字面量取址公式不能用**（算出来是 `0x0480A548`，读 `0x07DF5710`）；本载荷按 `swap-hook-constants §1.2` 的处置：**硬编码 `0x0480A544` + 写前回读断言**。
5. **`reports/nova-display-port.md` 的"路 B 上屏"仍然成立**，但它只解释"像素怎么进内存"，不解释"为什么闪"；闪的根因是交换（本报告 §1）。
