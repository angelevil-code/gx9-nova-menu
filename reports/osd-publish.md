# GX9「每帧发布 OSD」函数猎取 · `AVIO_PLANE_SetOsdDisplaySource` · 只读探针方案

> 2026-12-06 · 角色：osd-publish-hunt · 项目 NOVA-GX9
> 只读输入：`out/gx9_dec/{03_program,05_postboot1,06_postboot2,07,08,09}.bin`、
> `out/ghidra/gx9_b3e8/functions.tsv`（program @ `0x03E80000`）、
> `out/ghidra_pb/gx9_pb1/functions.tsv` + 5667 份反编译 C（postboot1 容器基址 `0x00C40000`）、
> `out/ramdump/*`、`out/surface_candidates.tsv`、`reports/plane-present.md`、`reports/nova-display-port.md`、
> `repo/developer/src/disp.c`（GX80 同代参考实现）。
> 写出：本文件、`port/gx9/osd_publish_xref.py`。**未改** `repo/`、`build/gx9/tree`、台账。
>
> 标注：`[O]` 直接观测（可逐字节/逐指令复核）；`[D]` 由观测机械推导；`[I]` 推断（施工前必须真机验证）。

---

## 0. 一页纸结论

| 问题 | 答复 | 等级 |
|---|---|---|
| **GX9 的"每帧发布"函数找到了吗？** | **按原三条判据：没有。判据 ③ 与"每帧"在 GX9 上互斥**——全固件只有 **3 个**调用点碰 `AVIO_PLANE_SetGfx/SetOsdDisplaySource`，全部在**显示模式建立 / 提交**路径里，没有任何每帧循环调用它们（§2.3）。 | `[O]` |
| 那 GX9 到底是谁在"发布"这一帧？ | **`0x047F32A0`（display commit，590 B）**：显示模块内部的提交枢纽，同时通向 SetGfx（经 `0x047F3164`）与 SetOsd（经 `0x047F2454→0x047F4138`）；调用链 `0x04878962`(UI 状态步) → `0x048782DE`(UI 更新) → `0x048E4B20` → **`0x047F32A0`**。（按反编译调用图，能到达两族的函数共 **18** 个：4 个事件驱动的模式设置函数 + 这条 UI 更新链的 13 个上游 + 它自己。） | `[O]`/`[D]` |
| `req[2]`（本帧 OSD 物理地址）怎么拿？ | **不从参数拿**：GX9 把它放在全局表里 —— `rec = [SCR_LCD+0x2C]`（`SCR_LCD = 0x07F98248`），本帧地址 `= (idx==1 ? [rec+0x10] : [rec+0x14]) & ~0x10000000`，`idx = [rec+0x0E]`。固件自己的取值函数是 **`0x047F40E0`**（`front_of`）。**这个地址在描述符里的偏移是 `+0x8`，与 G9 `req[2]` 同偏移。** | `[O]` |
| **`AVIO_PLANE_SetOsdDisplaySource` = ?** | **`0x0405F50E`**（struct\* + cb，与 SetGfx `0x0405F850` 同一模板；函数体自己打日志 `"AVIO_PLANE_SetOsdDisplaySource() out:%d layer:%d … addr:0x%08x"`）。**纠正** `plane-present.md §2.1` 的"`0x0405FBA8` 是 SetOsd 薄壳"：`0x0405FBA8` 是另一个**静默**的 5 参层地址设置器（§3.3）。 | `[O]` |
| **要不要再刷一次机？** | **只读探针：不用。** 轮询 `SCR_LCD` 链即可，纯 RAM 读、零像素写、零代码改（§5）。**挂钩子：要。** 站点 `0x0480A442` 的 4 字节 `b.w` 必须写进固件镜像（§6）。 | `[D]` |

> 一句话给主线程：**G9 的"钩 publish 读 `req[2]`"不能照抄到 GX9**——GX9 的发布路径不把地址当参数传，
> 但**根因反而更简单**：地址在 `SCR_LCD` 那张全局表里，读全局就能拿到，**第一轮探针不需要任何代码钩子**。

---

## 1. 口径：地址模型（这一步错了下面全错）

### 1.1 运行时基址（不是容器地址，也不是 Ghidra 的 `0x04000000`）

| 段 | 容器 base | **运行时 base** | size | 说明 |
|---|---|---|---|---|
| `program` | `0x00080000` | **`0x03E80000`** | `0x970000` | 运行时 = 容器 `+0x3E00000` |
| `postboot1` | `0x00C40000` | **`0x047F0000`** | `0x440000` | 运行时 = 容器 `+0x3BB0000`；与 program 首尾相接 |
| `postboot2` | `0x01080000` | `0x04C30000` | `0x740000` | |
| `postboot3/4/5` | … | `0x05370000/0x05390000/0x053B0000` | `0x20000/0x20000/0x1C0000` | |

- 六段**首尾严格相接**（`0x03E80000+0x970000=0x047F0000`，`+0x440000=0x04C30000`…），`[O]` 脚本 `--segments` 校验。
- **Ghidra 基址陷阱**：`out/ghidra/gx9/` 按 `0x04000000` 加载，**所有标签比真机高 `0x180000`**，本报告一律不用它。
  本报告用的是 `gx9_b3e8/`（program @ `0x03E80000`）与 `ghidra_pb/gx9_pb1/`（postboot1 @ 容器 `0x00C40000`，需 `+0x3BB0000`）。 `[O]`
- 代码**在 RAM 里执行**（运行时镜像 `0x03E80000..0x047F0000` 是 RAM，flash 在 `0x40000000..`），这一点对 §6 的"要不要刷机"很关键。

### 1.2 复现工具

```bash
python port/gx9/osd_publish_xref.py --hunt            # 本报告所有数字，一条命令
python port/gx9/osd_publish_xref.py --callers 0x0405F850
python port/gx9/osd_publish_xref.py --dis 0x0480A442 --len 0x40
python port/gx9/osd_publish_xref.py --str AVIO_PLANE
python port/gx9/osd_publish_xref.py --strref 0x04444B1C
```

`--callers` 扫的是 **BL / BLX / B.W 全族**（含 Thumb-2 两种半字相位；`0x047F2032` 就在 `2 mod 4`）。
这一点必须写下来：**只扫 BL 会漏掉 veneer**，而"callers=0"只有在"B.W 也扫了"时才有意义。 `[O]`

---

## 2. 三条判据逐条核对

### 2.1 判据 ①：被 display/AVIO 任务每帧调用（循环或定时器节奏）

GX9 的显示模块在 **postboot1 `0x047F0000` 起**（GX80 `repo/developer/src/disp.c` 的同构体）。逐层静态调用图 `[O]`：

```
0x04878962  UI 状态步 (314 B)            ← 3 个 UI 事件入口调用它（5 个站点）
   └ 0x048782DE  UI 更新 (458 B)          ← 上面这一层
        └ 0x048E4B20  18 B 包装          ← bl 0x047F32A0 后调 0x0487775E
             └ 0x047F32A0  display commit (590 B)      ★ 发布/提交枢纽
                  ├ 0x047F3164 (316 B) ── 每窗口 ──► SetGfx 0x0405F850
                  ├ 0x047F2454 (130 B) ─► 0x047F4138 (164 B) ─► SetOsd 0x0405F50E
                  ├ 0x047F2ED6 (104 B) ─► 0x0405FBA8（4 层地址，静默）
                  ├ 0x047F420A (26 B) ─► swap 漏斗 0x0480A442
                  └ 0x047F2F3E ─► 0x0480A3C6（信箱条填充）
```

另一条独立的"呈现"路径：**`0x047F2D44`**（`0x047F2D44..0x047F2E62`，Ghidra 没切出来的函数）把 `SCR_LCD`/`SCR_TV`
各 swap 一次（`0x047F2E46` / `0x047F2E5A`）。它**没有静态调用者**（无 BL/BLX/B.W、无字面量函数指针），
所以入口形态未定（任务入口 / 计算地址调用），`[I]` 待真机确认；但它不是"发布地址"的那一环，本轮不依赖它。

**判定**：`0x047F32A0` 是"UI 每次迭代提交一次"的枢纽（`[D]`：调用链静态闭合，上层是 UI 状态机）；
它不是 vsync 中断里的函数，静态也**没有**帧计数器可以对齐。**① = 部分满足**（"有循环/定时器节奏"这一条的
最强证据是 **swap 漏斗本身**：EGL swap 按定义每帧一次，见 §3.6）。

### 2.2 判据 ②：参数结构里某个偏移 = **本帧 OSD 物理地址**

三处**独立**证据都指向 **偏移 `+0x8`**（和 G9 `req[2]` 同偏移）：

| 证据 | 内容 | 等级 |
|---|---|---|
| G9 侧 | `req[2]`（= `+0x8`）是本帧 OSD 缓冲物理地址，CPU 别名 `\|0x80000000` | 外部情报 |
| SetOsd 侧 | 反编译 `FUN_00c44138`：`local_40 = *param_3` → 经"bus-handle→CPU 别名"归一化 → 写进 **`s[2]`（`+0x8`）** → 调 `func_0x004af50e`(=`0x0405F50E`)；而 `0x0405F50E` 打印的正是 `addr:0x%08x`（该值取自 `[r4+8]`，`0x0405F52A`） | `[O]` |
| SetGfx 侧 | 反编译 `FUN_00c43164`：`local_80 = base + offset*stride` 写进 **`s[2]`（`+0x8`）** → 调 `func_0x004af850`(=`0x0405F850`)；`plane-present.md §2.4` 的 9 字描述符里 `addr` 也正好是 `0x08` | `[O]` |

**但**：这个 `+0x8` 是 **SetOsd/SetGfx 自己的描述符**，不是某个"发布函数"的入参 —— 地址是**在发布函数内部算出来的**。
所以判据 ② 严格说不成立（"参数结构"指发布函数的参数），**功能上**成立（描述符就是那一帧的"req"）。

### 2.3 判据 ③：它后面会调 `SetOsdDisplaySource` / `SetGfxDisplaySource`

**这是决定性的负面证据。** 扫全 6 段、BL+BLX+B.W 全族 `[O]`：

| 目标 | 调用点数 | 站点 → 所在函数 | 性质 |
|---|---|---|---|
| `AVIO_PLANE_SetGfxDisplaySource` `0x0405F850` | **2** | `0x047F2032` → `0x047F1FCA`（120 B）<br>`0x047F328C` → `0x047F3164`（316 B） | 显示模式建立 / commit 的每窗口重设 |
| `AVIO_PLANE_SetOsdDisplaySource` `0x0405F50E` | **1** | `0x047F41D4` → `0x047F4138`（164 B） | 同上（commit 的 OSD 分支） |
| 静默层地址设置器 `0x0405FBA8` | **1** | `0x047F2F2E` → `0x047F2ED6`（104 B） | commit 的"4 层地址"分支 |
| 32 位字面量 `0x0405F850` / `|1` / `0x0405F50E` / `|1` | **0** | 全 6 段无一处 | 排除函数指针表调用 |
| `B.W` veneer 到上面三者 | **0** | 全 6 段 | 排除 thunk 隐藏调用者 |

**结论**：GX9 上不存在"每帧调用、且调用 plane 源设置 API"的函数。判据 ③ 在"每帧"前提下**无解**。
`0x047F32A0` 满足 ③（它下游确实调了两族），但它是"事件驱动提交"而不是"每帧"。

### 2.4 判定表

| 判据 | `0x047F32A0`（commit） | `0x0480A442`（swap 漏斗） | `0x047F2D44`（双输出呈现） |
|---|---|---|---|
| ① 每帧/循环节奏 | **部分**（UI 每迭代一次；非 vsync 中断）`[D]` | **强**（EGL swap = 每帧；GX80 同构体就是 NOVA 的每帧钩点）`[D]` | 未知（无静态调用者）`[I]` |
| ② 参数含本帧地址 | **部分**（下游描述符 `+0x8`；自身无参数）`[O]` | 否（`r0` = screen entry 指针，`r1` = `&idx`）`[O]` | 否 |
| ③ 调 plane API | **是**（SetGfx/SetOsd/层设置器全有）`[O]` | 否（走 `0x04809F10` 消息队列）`[O]` | 否（只 swap） |
| **三条全满足** | **否** | **否** | **否** |

> **所以本报告对"发布函数找到没有"的回答是：没有（按三条判据）。缺的是：一个"每帧 + 带地址参数 + 调 plane API"三者同体的函数，而 GX9 把这三件事拆成了三处**（地址在全局表、plane 设置只在模式/提交时做、每帧只 swap）。
> 这不是"没找到"，是"该形态在 GX9 上不存在"。下一步的探针方案按 GX9 的真实形态设计（§5）。

---

## 3. 函数与结构（逐个带证据）

### 3.1 `AVIO_PLANE_SetGfxDisplaySource = 0x0405F850`（既有结论，本轮复核）

| 项 | 值 | 证据 |
|---|---|---|
| 入口 | `0x0405F850` | `plane-present.md §2.1`（唯一序言 + 逐指令同构） |
| 自证日志串 | `0x04444B7C` = `"AVIO_PLANE_SetGfxDisplaySource(output:%d,lcdevf:%d,selPlane:%d,area.vSize:%d)"` | 字面量池 `0x0405FABC` 在 `0x0405F874` 被 `ldr`（本工具 `--strref`）`[O]` |
| 第二日志串 | `0x0405FC7C` = `"AVIO_PLANE_SetGfxDisplaySource() call eLdVOU_SetZomSource"` | ADR @ `0x0405FAD6` `[O]` |
| 签名 | `int f(struct *s, u32 cb)`；`s = 9 字` | `plane-present.md §2.2/§2.4`（毒化 r2/r3 实测） |
| `cb` 哨兵 | `0x0406EB1D`（两个真实调用者都传它） | 字面量 `0x047F305C` / `0x047F4398` 均 = `0x0406EB1D` `[O]` |
| 调用点 | `0x047F2032`、`0x047F328C` | §2.3 `[O]` |

### 3.2 `AVIO_PLANE_SetOsdDisplaySource = 0x0405F50E` ★ 本轮新结论

| 项 | 值 | 证据 |
|---|---|---|
| **入口** | **`0x0405F50E`**（`0x0405F50E..` 到 SetGfx 入口 `0x0405F850` 之前，≤ `0x342` B；Ghidra 未切分） | 序言 `2d e9 f0 4f; af b0`（`push.w {r4-r8,sb,sl,fp,lr}; sub sp,#0xbc`）`[O]` |
| 自证日志串 | `0x04444B1C` = `"AVIO_PLANE_SetOsdDisplaySource() out:%d layer:%d h:%3d v:%3d hsize:%4d visze:%4d, addr:0x%08x"` | 字面量池 `0x0405F630`（值 = `0x04444B1C`）在 **`0x0405F53A`** 被 `ldr`，该地址在 `0x0405F50E` 内 `[O]` |
| 第二日志串 | `0x0405FA78` = `"AVIO_PLANE_SetOsdDisplaySource() call eLdVOU_SetZomSource"` | ADR @ `0x0405F6E0`（同函数内）`[O]` |
| 签名 | `int f(struct *s, u32 cb)`，与 SetGfx **同模板**（`mov r4,r0; mov r6,r1`；`memset(cfg,0,0x40)`；`cb` 哨兵 `0x0406EB1D`） | `0x0405F514/0x0405F51A/0x0405F54A` `[O]` |
| 调 `eLdVOU_SetZomSource` | 是（与 SetGfx 一样） | 上面两条 ZomSource 串 `[O]` |
| 唯一调用点 | `0x047F41D4`（在 `0x047F4138` 内） | §2.3 `[O]` |

**`s` 的字段（`+0x8` = 本帧地址）** —— 由 `0x0405F50E` 自己的日志取值顺序（`0x0405F524..0x0405F53C`）与
`FUN_00c44138` 的赋值顺序**双向**对齐 `[O]`：

| 偏移 | 含义 | 证据 |
|---|---|---|
| `+0x00` | `out`（0/1） | 日志第 1 参 = `s[0]`；`ldrd r2,r3,[r4]` |
| `+0x04` | `layer` | 日志第 2 参 = `s[1]` |
| **`+0x08`** | **本帧缓冲地址（bus handle，bit28=句柄标志）** | 日志最后 1 参 = `s[2]`（`ldr r3,[r4,#8]` @ `0x0405F52A`）；`FUN_00c44138` 写的就是 `s[2]` |
| `+0x0C` | 行跨距（字节，`0x1400`） | `FUN_00c44138`: `s[3] = param_3[3]` = 记录 `+0xC` |
| `+0x10` | `h`（垂直位置） | 日志第 3 参 = `s[4]`（栈上 `[sp+0]`） |
| `+0x14` | `v` | 日志第 4 参 = `s[5]` |
| `+0x18` | `hsize` | 日志第 5 参 = `s[6]` |
| `+0x1C` | `vsize` | 日志第 6 参 = `s[7]`（`visze` 是固件拼写） |
| `+0x20` / `+0x24` | 缩放/裁切（`s[8]=geom[6]`、`s[9]=geom[7]`） | `FUN_00c44138` |
| `+0x28` | 输出有效标志（`FUN_00c42440()` 返回值） | `FUN_00c44138` 的 `local_20` |

### 3.3 `0x0405FBA8` 是谁？—— 静默的"层地址设置器"（纠正旧口径）

| 项 | 值 | 证据 |
|---|---|---|
| 入口 | `0x0405FBA8`（`..0x0405FBFE`，`0x56` B） | 序言 `push.w {r4-r8,sb,sl,fp,ip,lr}` @ `0x0405FBA8`；`bx lr` @ `0x0405FBFE` `[O]` |
| 实参 | **5 个**：`r0=out, r1=layer, r2=addr, r3=stride, [sp+0]=cb` | `0x0405FBB0/BB2/BB4`（`ldr r4,[sp,#0x28]` 取第 5 参）+ `FUN_00c42ed6` 的调用形态 `(out, local_3c[i], addr, stride, cb)` `[O]` |
| 实现 | 尾调 `0x0405F1BA`（`0x0405F1BA..0x0405F4E4`） | `0x0405FBDC bl 0x0405F1BA` `[O]` |
| `0x0405F1BA` 干什么 | 把 `(out, layer, addr, stride)` 归一化后写进 **`0x05F8D7C4+0xCC = 0x05F8D890`** 的平面表并编程硬件 | 字面量 `0x0405F568=0x05F8D7C4`、`0x0405F56C=0x05EC414C` `[O]` |
| **日志** | **没有**（该族一个日志串都不引用） | ADR/LDR-literal 全扫 `[O]` |
| 结论 | 它**不是** `SetOsdDisplaySource`；它只被 `FUN_00c42ed6`（commit 的 4 层地址分支）调用 1 次。旧报告 `plane-present.md §2.1` 的"`0x0405FBA8` 是 SetOsd 薄壳（尾调 `0x0405F1BA`）"这句**只对了一半**（尾调是真的，名字是错的）。 | `[O]` |

> 两个函数都做"平面源"，区别：`0x0405F50E` 是**结构化**入口（9 字描述符 + 自证日志，模式切换/OSD 分支用），
> `0x0405FBA8` 是**扁平**入口（out/layer/addr/stride，4 层循环用，无日志）。以后引用 `SetOsdDisplaySource`
> 请用 **`0x0405F50E`**。

### 3.4 发布/提交主链（`0x047F32A0` 及下游）

| 地址 | 大小 | 作用 | 证据 |
|---|---|---|---|
| `0x047F32A0` | 590 B | **display commit**：处理"需要呈现/需要设平面/需要重算几何"三组挂起标志，逐项调下面这些 | 反编译 `FUN_00c432a0` `[O]` |
| `0x047F3164` | 316 B | **Gfx 平面发布**：按窗口数循环，`local_80 = base + offset*stride` 填描述符 `+0x8` → **循环体内**调 SetGfx（`00c43164.c:82`）；`uStack_7c = 记录+0xC` 填描述符 `+0x0C`（stride） | 反编译 `FUN_00c43164`；`0x047F328C bl 0x0405F850` `[O]` |
| `0x047F2454` | 130 B | **OSD 几何归一化**：算 `(w/div, h/div)`、`stride=(w+0x3f)&~0x3f`，写输出记录 `+0x8/+0xA/+0xC`，再调 `0x047F4138` | 反编译 `FUN_00c42454` `[O]` |
| `0x047F4138` | 164 B | **OSD 描述符构造**：`addr = *param_3` 归一化 → `s[2]`；`s[0]=out, s[1]=layer`；调 **SetOsd** | 反编译 `FUN_00c44138`；`0x047F41D4 bl 0x0405F50E` `[O]` |
| `0x047F420A` | 26 B | **swap 包装**：`0x0480A442([rec+4], &idx)` 后 `rec+0xE = idx` | 反编译 `FUN_00c4420a` `[O]` |
| `0x0480A442` | 30 B | **swap 漏斗**（GX80 `0x964408` 的同构体）：`0x047F9CE6(state, surface)` + `0x04809F10(surface)` | 反编译 `FUN_00c5a442`；`plane-present.md §2.7` `[O]` |
| `0x047F2ED6` | 104 B | **层地址发布**：`addr_i = base + off_i*stride`，按 `count`（数组长度 4，运行时 ≤4）循环调 `0x0405FBA8` | 反编译 `FUN_00c42ed6`；`0x047F2F2E` `[O]` |
| `0x047F1FCA` | 120 B | **Gfx 平面"单窗口"入口**（模式建立/切换用）：`sel` 恒 6、`addr` 取自 `front_of` | 反编译 `FUN_00c41fca`；`0x047F2032` `[O]` |
| `0x047F2D44` | ~`0x11E` | **双输出呈现**：先做队列/等待，再对 `SCR_LCD`、`SCR_TV` 各 swap 一次；末 `[state+8]=1` | 反汇编 `0x047F2D44..0x047F2E62`；`0x047F2E46/2E56` 取 `0x07F982C8-0x80/-0x48` `[O]` |

### 3.5 `front_of`：固件自己的"本帧地址"取值函数 = `0x047F40E0`

```c
/* FUN_00c440e0  (runtime 0x047F40E0) — 反编译原文的语义 */
void front_of(u32 rec, u32 *out) {
    *out = (*(u16 *)(rec + 0x0e) == 1) ? *(u32 *)(rec + 0x10)
                                        : *(u32 *)(rec + 0x14);
}
```
调用者 4 处：`0x047F1FE2`(SetGfx 入口)、`0x047F2F02`(层设置器)、`0x047F319C`(Gfx 发布)、`0x047F3B98`。 `[O]`
**这就是 G9 `req[2]` 的 GX9 等价物**，且与 GX80 `disp.c:108 front_of(rec,idx)` 逐字同构 —— 同代同构，可信度高。

### 3.6 swap 漏斗的桩位（挂钩子时的落点）

| 项 | 值 | 证据 |
|---|---|---|
| 入口 | `0x0480A442` | `plane-present.md §2.7`（`40 4a 70 b5` 与 `disp.c` 的 `SWAP_ORIG` 逐字节一致） |
| 前 4 字节 | `40 4a 70 b5` = `ldr r2,[pc,#0x100]` + `push {r4,r5,r6,lr}` | `[O]` 本次复核 |
| 该字面量的值 | `u32@0x0480A544 = 0x07DF5BFC` | `[O]` 本次复核（与 `plane-present §2.7` 一致） |
| 位移后继续点 | `0x0480A446` | `[O]` |
| 前一条指令 | `0x0480A43E: bd e8 ff 81`（`pop.w {r0-r7,pc}` 之类的函数尾） | 作为结构性 cross-check |
| 参数 | `r0 = EGLSurface 句柄`，`r1 = int *idx_out`；返回恒 1 | `plane-present §2.7` |

---

## 4. `req[2]` 在 GX9 上怎么拿（全局链，不是参数）

### 4.1 链路

```
SCR_LCD (0x07F98248)                       ← 代码字面量 0x07F982C8 - 0x80（0x047F2E42 / 0x047F2E56）
  +0x2C ──► surface record  (RAM dump 实测 0x07F98198)
              +0x08 u16  w      = 0x0500 (1280)
              +0x0A u16  h      = 0x02D0 (720)
              +0x0C u16  stride = 0x1400 (5120 B)
              +0x0E u16  idx    = 0/1        ← 每次 swap 由 0x047F420A 写
              +0x10 u32  bufA   = 0x19DB0800 (bus handle)
              +0x14 u32  bufB   = 0x19A2C800 (bus handle)
```
- `SCR_TV = 0x07F98280`（`SCR_LCD+0x38`，与 GX80 `disp.c:33` 同间距）`[O]`。
- RAM dump 的数值见 `out/surface_candidates.tsv` 行 `07F98198`（`[O]`，另有两个独立通道交叉验证：plane 表
  `0x05F8D890+0x0C = 0x19A2C800`；GPU 侧记录 `0x07F98198+0x14` 同值）。
- 物理地址 = `handle & ~0x10000000` → 前台 `0x09DB0800`，后台 `0x09A2C800`；帧距 `0x384000 = 5120×720`。

### 4.2 本帧地址公式（探针直接抄这个）

```
rec   = [0x07F98248 + 0x2C]            /* 必须校验：4 对齐、0x07C00000..0x08000000 */
idx   = [rec + 0x0E] (u16)
addr  = (idx == 1 ? [rec + 0x10] : [rec + 0x14]) (u32)      /* bus handle */
phys  = addr & ~0x10000000
cpu   = phys | 0x80000000              /* G9 用过的非缓存别名；GX9 见 §7.2 的验证步骤 */
```

### 4.3 为什么不是从函数参数拿（避免下一轮又走回头路）

- swap 漏斗的参数是 `(surface, &idx)` —— 只有**索引**，没有地址；`[O]`
- 提交函数 `0x047F32A0` **无参数**（`void`），它从全局状态对象 `DAT_00c434a4` 取标志/几何；`[O]`
- 地址在 `0x047F3164` / `0x047F4138` **内部**由 `front_of(rec, idx)` 现算，然后才写进描述符 `+0x8`。`[O]`
  → 所以"钩 publish 读 req[2]"在 GX9 上要么改成"钩 swap 时读 `[rec+0x0E]` 再按公式算"，要么**干脆不钩**（§5）。

---

## 5. 探针方案 A（推荐）：**不改代码、不写像素**的轮询载荷

### 5.1 为什么轮询就够

- 帧缓冲地址**不是**每帧新分配的：两块缓冲 `0x09DB0800/0x09A2C800` 在**模式建立时**就固定，每帧只翻 `idx`。`[D]`
  （证据：`0x05F8D890+0x0C` 在平面表里长期是 `0x19A2C800`；`FUN_00c4420a` 只写 `rec+0x0E`。）
- 所以"这一帧用哪块"= 读一次 `[rec+0x0E]`。**不需要在发布函数里执行任何代码。**
- 60 个采样点、每点约 16 ms，就能看出 `idx` 是否按帧翻转、以及翻转频率（= 固件真实 present 频率）。`[D]`

### 5.2 采样地址表（每帧一行）

先把任务书里的 `req[0..3]` 映射到 GX9 的等价量（GX9 没有那个函数，只有这张表）：

| G9 `req[]` | GX9 等价量 | 为什么等价 |
|---|---|---|
| `req[0]` | `idx` = `[rec+0x0E]` | 决定这一帧用哪块缓冲 |
| `req[1]` | `w/h/stride` = `[rec+0x08/0x0A/0x0C]` | 这一帧的几何/跨距 |
| **`req[2]`** | **`idx==1 ? [rec+0x10] : [rec+0x14]`** | 这一帧的缓冲地址（bus handle；`& ~0x10000000` = 物理） |
| `req[3]` | `plane0` = `[0x05F8D890+0x0C]` | 交叉核对：平面表里固件认为的源 |

每帧写一行（约 77 B 文本），60 帧 ≈ 4.6 KB。每个采样的字段：

| 字段 | 地址 | 宽 | 意义 |
|---|---|---|---|
| `t` | `0x04079CE9` (`sys_ticks`) | u32 | 时间戳（ms，函数返回） |
| `rec` | `[0x07F98248+0x2C]` | u32 | surface record 指针（顺带验证稳定性） |
| `idx` | `rec+0x0E` | u16 | 本帧前台索引 |
| `w/h/st` | `rec+0x08/0x0A/0x0C` | u16×3 | 几何（应为 `0x500/0x2D0/0x1400`） |
| `A/B` | `rec+0x10/0x14` | u32×2 | 两块缓冲（bus handle） |
| `plane0` | `0x05F8D890+0x0C` | u32 | 平面表里的源地址（看 SetGfx 有没有在跑） |
| `sel` | `0x05F8D890+0x08` | u32 | 应为 6（图形/UI 平面） |

### 5.3 日志语义（遵守 `port/gx9/PAYLOAD-RULES.md` 第 8 条）

`fs_open(mode=1)` 每次都**截断**，所以**全程只开一次**：入口开 → 逐行写 → 最后关。
文件永远只反映"这一次运行"，不会出现"重开把前面 59 行冲掉"。
代价：载荷中途跑飞 → 文件可能为空/截断（只读探针可接受；不涉及写像素，无副作用）。

### 5.4 载荷清单（`port/gx9/payload_pubprobe.c`，本轮不落地，只给设计）

```c
/* GX9 OSD publish probe -- READ ONLY.  No pixel write, no code patch, no flash. */
typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;
typedef struct { u8 raw[0x20]; } fs_file;

#define FS_OPEN  0x04209A2Du
#define FS_WRITE 0x04209C29u
#define FS_CLOSE 0x04209BDDu
#define DLY_TSK  0x041B2F35u   /* uITRON dly_tsk == os_sleep_ms，1 单位 = 1 ms（|1 = Thumb） */
#define SYS_TICKS 0x04079CE9u  /* u32 sys_ticks(void)（函数指针，读的是时间不是内存） */

#define SCR_LCD  0x07F98248u
#define PLANE0   0x05F8D890u
#define REC_LO   0x07C00000u
#define REC_HI   0x08000000u
#define NSAMP    60u
#define LOG      "a:\\GX9PUB.LOG"

static int x_open (fs_file *f,const char *p,int m,int a){return ((int(*)(fs_file*,const char*,int,int))FS_OPEN)(f,p,m,a);}
static int x_write(fs_file *f,const void *b,u32 n){return ((int(*)(fs_file*,const void*,u32))FS_WRITE)(f,b,n);}
static int x_close(fs_file *f){return ((int(*)(fs_file*))FS_CLOSE)(f);}
static void dly(u32 ms){ ((void(*)(u32))DLY_TSK)(ms); }
static u32  ticks(void){ return ((u32(*)(void))SYS_TICKS)(); }
static u32  rd32(u32 a){ return *(volatile u32*)(void*)a; }
static u16  rd16(u32 a){ return *(volatile u16*)(void*)a; }

static const char hx[]="0123456789abcdef";
static char *hx8(char *p,u32 v){ for(int i=8;i-->0;){p[i]=hx[v&0xF];v>>=4;} return p+8; }

/* 一个采样 = 一行定长文本: "S tttttttt rec idx w h st A B pl\n" */
static char *one(char *p,u32 t,u32 rec,u32 idx,u32 w,u32 h,u32 st,u32 a,u32 b,u32 pl){
    p[0]='S'; p[1]=' '; p+=2;
    p=hx8(p,t);  *p++=' ';
    p=hx8(p,rec);*p++=' ';
    *p++=hx[idx&0xF]; *p++=' ';
    p=hx8(p,w);  *p++=' '; p=hx8(p,h); *p++=' ';
    p=hx8(p,st); *p++=' '; p=hx8(p,a); *p++=' ';
    p=hx8(p,b);  *p++=' '; p=hx8(p,pl); *p++='\n';
    return p;
}

int entry(u32 status)
{
    fs_file f; char line[96]; char *p;
    (void)status;
    if (x_open(&f, LOG, 1, 1) != 0) return 1;         /* mode 1 = truncate */

    p = line; *p++='B'; *p++=' ';                      /* banner + version */
    p = hx8(p, 0x47583950u);                            /* "GX9P" */
    *p++='\n'; x_write(&f, line, (u32)(p-line));

    /* 1) 等 UI 起来：surface record 合法（4 对齐 + 在窗口内 + stride 合理），最多 20 s */
    u32 rec = 0;
    for (u32 i = 0; i < 2000u; i++) {
        rec = rd32(SCR_LCD + 0x2Cu);
        if (rec >= REC_LO && rec < REC_HI && (rec & 3u) == 0) {
            u16 st = rd16(rec + 0x0Cu);
            if (st == 0x1400u || st == 0x1000u || st == 0x0900u) break;
        }
        rec = 0; dly(10);
    }
    p = line; *p++='R'; *p++=' '; p = hx8(p, rec);
    *p++='\n'; x_write(&f, line, (u32)(p-line));
    if (!rec) { x_close(&f); return 2; }                /* 失败也不写任何东西 */

    /* 2) 60 个采样，每个 ~16 ms */
    for (u32 n = 0; n < NSAMP; n++) {
        u32 r   = rd32(SCR_LCD + 0x2Cu);
        if (r != rec) {                                 /* record 换了：重新校验 */
            if (r < REC_LO || r >= REC_HI || (r & 3u)) break;
            rec = r;
        }
        p = one(line, ticks(), rec,
                rd16(rec + 0x0Eu), rd16(rec + 0x08u), rd16(rec + 0x0Au),
                rd16(rec + 0x0Cu), rd32(rec + 0x10u), rd32(rec + 0x14u),
                rd32(PLANE0 + 0x0Cu));
        x_write(&f, line, (u32)(p-line));
        dly(16);
    }
    p = line; *p++='E'; *p++='\n'; x_write(&f, line, 2);
    x_close(&f);
    return 0;
}
```

**门禁（上机前必须过）**：
1. `unicorn` 跑一遍 `entry()`（`PAYLOAD-RULES` 第 1 条），把 `fs_*`/`dly_tsk`/`rd32` 打桩；
2. 地址白名单：本载荷**只读** `0x04079CE8 / 0x05F8D890+0x0C / 0x07F98248+0x2C / [rec..rec+0x18]`；
3. 零写：源码里除 `fs_*` 的缓冲区外不得出现任何 `*(volatile …*) = …`；
4. 8.3 文件名 `GX9PUB.LOG`，加载上限 1 MiB。

### 5.5 读日志怎么判

| 观察 | 结论 |
|---|---|
| `rec` 恒为同一值、`idx` 在 0/1 间按 ~16 ms 翻转 | 双缓冲 present 每帧发生，`A/B` 就是 G9 的 `OSD0/OSD1` |
| `idx` 长时间不动（只在按键时翻） | UI 是"按需重绘"，写 overlay 要写**两块**或挂钩子 |
| `plane0` 恒 `0x19A2C800` | SetGfx 只在模式建立时跑（印证 §2.3） |
| `plane0` 每帧变 | 说明还有第三条我们没找到的源设置路径 → 回来重扫（把 `plane0` 前后的写者找出来） |
| `rec` = 0 或 stride 不是 `0x1400` | UI 还没起来 / 分辨率不同 → 延长等待或换判据 |

---

## 6. 探针方案 B：挂 code hook（**需要再刷一次机**）

只有在 §5 的日志证明"`idx` 不翻 / 我们要在发布**之前**那一瞬拿地址"时才做。

### 6.1 钩哪里

| 候选 | 优点 | 缺点 |
|---|---|---|
| **`0x0480A442`（swap 漏斗）★ 推荐** | 每帧必经；GX80 的 `disp.c` 就在同构位置（`0x964408`）挂钩，是**已验证过的形态**；只 4 字节 | 拿到的是 `(surface, &idx)`，地址要自己按 §4.2 算 |
| `0x047F32A0`（commit） | 能同时看到 SetGfx/SetOsd/层/swap 四件事 | 590 B，入口有多种路径，风险高；事件驱动不是每帧 |

### 6.2 站点、备份字节、trampoline（fail-closed）

```
站点     0x0480A442
备份     4 B: 40 4a 70 b5   (= ldr r2,[pc,#0x100] ; push {r4,r5,r6,lr})
语义     被位移的两条指令必须“重放”：
           r2 = 0x07DF5BFC            (字面量 u32@0x0480A544，必须现场核对)
           push {r4,r5,r6,lr}
继续     0x0480A446（原第 3 条指令，Thumb 位由 b.w 自带）
改后     4 B: <b.w tramp>          （F000 F000 型编码，enc_b() 与 disp.c 里同一套）
```

trampoline（放进空闲 RAM / stub 槽；`out/gx9_memplan.json` 的 `0x00B33000..0x00C40000`）：

```asm
swap_tramp:
    push {r0-r3, r12, lr}       @ 保存入参（r0=surface, r1=&idx）
    bl   pubhook_c              @ void pubhook_c(u32 surface, u32 *idxp)
    pop  {r0-r3, r12, lr}
    ldr  r2, =0x07DF5BFC        @ 位移指令 1 的等价物（硬编码，绝不能重放 pc 相对 ldr）
    push {r4, r5, r6, lr}       @ 位移指令 2
    ldr  r12, =0x0480A447       @ 继续点 | 1
    bx   r12
```

**fail-closed 清单（任一不符 → 一个字节都不写，写 `.LOG` 说明原因）**：
1. `u32@0x0480A442 == 0xB5704A40`（原始字节未被别的补丁动过）；
2. `u32@0x0480A544 == 0x07DF5BFC`（字面量未漂移；版本升级必查）；
3. `u16@0x0480A43E == 0xE8BD`（前一条是 `pop.w`，证明函数边界没变）；
4. trampoline 落点在白名单空闲区、4 对齐、且**不与现有 loader 钩子槽重叠**；
5. 打完先**回读** 4 字节，再 `icache_invalidate_all(0x043269A0)`，再回读一次；不符 → 恢复原 4 字节。

**这是写固件镜像（flash）**，与现有 1.53 的 loader 钩子同一条产线：**要重新打包、重签、再刷一次机**；
RAM-only 的 `0x9c` 通道改不了 flash 里的这 4 字节（除非走 §6.3）。

### 6.3 一条可能的"不刷机"旁路（`[I]`，未验证，不建议先做）

代码**在 RAM 里执行**（`0x03E80000..0x047F0000`、`0x047F0000..0x04C30000` 都是 RAM 镜像）。
理论上载荷可以：把 `b.w` 写进 RAM 的 `0x0480A442` → 写 trampoline → `dcache_clean` + `icache_invalidate_all`
（`0x0432688C` / `0x043269A0`，两个地址在 `plat_gx9.h` 里已解析）→ 生效到下次重启。
**但**：GX9 的 `p_code_patch` 移植是**未完成**状态（`plat_gx9.h` 明写 "p_code_patch … NOT PORTED"），
且这是"载荷改可执行代码"这一风险等级的新动作，**本轮不推荐**，只在 §5 探针给出"必须钩"的证据后再评估。

---

## 7. 拿到地址之后：怎么写一帧（下一步，不在本轮执行）

### 7.1 目标

在 `phys = (idx==1 ? [rec+0x10] : [rec+0x14]) & ~0x10000000` 上写 **32-bit RGBA**，行跨距 **5120 B（1280 px）**，
可见区按 GX9 实测 **864×480**（`surface_candidates.tsv` 的 scanout 尺寸；G9 是 720×480，**不要照抄**）。

### 7.2 三个必须先量、不能猜的量

| 量 | 怎么量 | 判据 |
|---|---|---|
| CPU 别名 | 先 `rd32(phys|0x80000000)` 与 `rd32(phys)` 各读一次已知内容 | 两者读到同一画面 → `\|0x80000000` 可用（G9 口径）；否则用物理地址直读 |
| 像素字节序 | 写 32×32 的 `0xFFFFFFFF`（序无关）确认"能看见"，再写 `0xFFFF0000` | 红 → `0xAARRGGBB`；蓝 → `0xAABBGGRR`（G9 是 `0xRRGGBBAA` 小端） |
| 可见宽 | 在 x=720 与 x=864 各写一条竖线 | 哪条看得见，面板就是哪个宽度 |

### 7.3 两种写法的取舍（这是本轮最重要的可执行结论）

| 写法 | 做法 | 适用 | 风险 |
|---|---|---|---|
| **A. 一块也不钩：写两块** | 一次性把同一图案写进 `A` 和 `B`（两块都写），让下一次 swap 无论翻到谁都显示我们的像素 | 只要 UI **不在那块区域重绘**，图案就稳住（双缓冲两块都有） | UI 重绘会覆盖 → 需要每帧重写 |
| **B. 钩 publish 每帧补画** | 在 swap 漏斗（或 commit）里每帧写当前 `front` | UI 每帧重绘也压得住（G9 的做法） | 要刷机（§6）；每帧写 864×480×4 ≈ 1.6 MB，注意带宽 |

**建议顺序**：先 A（零钩子、一帧实验）→ 屏幕出现色块 → 再决定要不要 B。
A 的实验本身就是 §5 探针的直接延续，**不需要再刷机**。

### 7.4 与 G9 的差异（写进下一轮报告的"预期现象"）

| 项 | G9 | GX9（本轮实测/推导） |
|---|---|---|
| 发布入口 | `AVIO_FB_PUBLISH 0x06418BB0`，`req[2]` | 无同名同形；地址在 `SCR_LCD` 链（§4） |
| 缓冲 | `0x0C9D9800/0x0CE89800`（各 4.9 MB） | `0x09DB0800/0x09A2C800`（各 `0x384000` = 3.6 MB） |
| stride | 1280 px | 1280 px（`0x1400`） |
| 可见区 | 720×480 | **864×480**（`+0x18/+0x1C`），720×480 是图像区 |
| 格式 | `0xRRGGBBAA`、alpha `0xE0` | **未测**（32bpp 已证，字节序未测） |

---

## 8. 复现

```bash
cd nova-gx9

python port/gx9/osd_publish_xref.py --segments          # 六段运行时基址 + 首尾相接校验
python port/gx9/osd_publish_xref.py --hunt              # 本报告 §2/§3/§4 的所有数字
python port/gx9/osd_publish_xref.py --strref 0x04444B1C # SetOsd 自证日志串 -> 0x0405F50E
python port/gx9/osd_publish_xref.py --strref 0x04444B7C # SetGfx 自证日志串 -> 0x0405F850
python port/gx9/osd_publish_xref.py --callers 0x0405F50E
python port/gx9/osd_publish_xref.py --dis 0x0480A442 --len 0x20
python port/gx9/osd_publish_xref.py --dis 0x0405F50E --len 0x60
```

反编译交叉核对（postboot1 容器基址 `0x00C40000`，运行时 = 容器 + `0x3BB0000`）：

```bash
sed -n '1,40p' out/ghidra_pb/gx9_pb1/00c44138.c   # OSD 描述符构造（addr -> s[2]）
sed -n '1,40p' out/ghidra_pb/gx9_pb1/00c43164.c   # Gfx 描述符构造（addr -> s[2]）
sed -n '1,40p' out/ghidra_pb/gx9_pb1/00c432a0.c   # display commit
sed -n '1,20p' out/ghidra_pb/gx9_pb1/00c440e0.c   # front_of
```

---

## 9. 诚实边界（未确认的是什么）

| # | 未确认 | 缺什么 / 怎么补 | 影响 |
|---|---|---|---|
| 1 | `0x047F32A0` 是否**严格每帧**被调 | 静态只能证明"UI 更新 → commit"；需要真机在 `0x047F32A0` 上打一次计数（§5 的探针只测 `idx`，测不到 commit 次数） | 只影响判据 ① 的强弱，不影响 §5 的可用性 |
| 2 | `0x047F2D44` 的入口形态 | 全 6 段无 BL/B.W/字面量函数指针；需要真机在 `0x047F2D44` 上打点，或找任务表 | 它是"双输出呈现"，不是地址发布，本轮不依赖 |
| 3 | `idx` 的翻转与**硬件锁存**是否同帧 | 探针只能读 RAM 里的 `idx`；硬件真正锁存可能在下一个 vsync（GX80 `disp.c` 注释也提到"new address latches at a vsync"） | 探针日志的 `idx` 可能比实际扫描**早 1 帧**；对"写两块"策略无影响 |
| 4 | 像素字节序 / 可见宽 | §7.2 的两个 32×32 实验 | 只影响第一帧的颜色和右边 144 px |
| 5 | `0x0405F50E` 的**函数名**是"原名"还是"我们用日志串起的名字" | 固件里它自己打印 `AVIO_PLANE_SetOsdDisplaySource()`，这是**厂内命名**的最强证据（不是我们起的） | 无 |
| 6 | `0x047F40E0` 的 `idx==1 -> +0x10` 关系在**其它显示模式**下是否仍成立 | 需要一次模式切换下的 dump（`TV/HDMI` 输出时 `SCR_TV` 的记录结构同构，但未验证） | 只影响 TV 输出分支 |

---

## 10. 与既有报告的关系（口径变更清单）

| 既有说法 | 本轮结论 | 处理 |
|---|---|---|
| `plane-present.md §2.1`："`0x0405FBA8` 是 `SetOsdDisplaySource` 的薄壳" | `0x0405FBA8` = **静默的 5 参层地址设置器**；`SetOsdDisplaySource` = **`0x0405F50E`**（自证日志） | **以本轮为准**；旧句保留了"尾调 `0x0405F1BA`"这一半正确信息 |
| `scout-progress2.md` 的"找 publish：每帧 + `+0x8` 是地址 + 调 plane API" | 该三合一形态在 GX9 **不存在**（plane API 只有 3 个调用点） | 三判据降级为"两处拼接"：地址在全局表、plane 设置在提交路径 |
| `nova-display-port.md §2.3`："`0x05F8D890+0x0C` 是 SHADOW_D 的功能替代" | 与本轮一致；但**它只在 SetGfx 跑时更新**，每帧真正变的是 `[SCR_LCD+0x2C]+0x0E` | 探针两个都读（§5.2），用日志区分 |
| `surface-hunt.md §5.3`："建议挂钩 swap 探针" | 本轮给出**不挂钩的替代**（轮询 `SCR_LCD`），并保留挂钩方案（§6） | 先做 §5，省一次刷机 |
