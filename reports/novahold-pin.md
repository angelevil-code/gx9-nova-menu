# NOVAHOLD_PIN：NOVAHOLD + T147 planepin + 上游 disp.c 机制的 GX9 移植

> 生成：2026-12-07 · 角色 `t147-integrate` · 项目 NOVA-GX9（Panasonic Lumix DC-GX9，固件 v1.54）
> 交付：`port/gx9/novahold_pin/`（独立树）、`out/GX9LDR_NOVAHOLD_PIN_ZH.BIN`、
> `C:\Users\Administrator\Desktop\GX9卡-钉住实验\`、本报告。
> **未改**：`repo/`（只读）、`port/gx9/novahold/**`、`port/gx9/planepin/**`、`CURRENT.md`、`_todo.json`、
> `out/bench/card-*`、`out/GX9LDR_NOVAHOLD*.BIN`（下面 §7 有一条关于它们的、不是我造成的变更记录）。

---

## 0. 一页纸

| 问题 | 答复 |
|---|---|
| 集成做完了吗？ | **做完了，离线全绿**：产物 200,128 B / sha256 `1d4e7b87…`，**连跑两次同哈希**；静态 **208** 断言、unicorn **256** 断言全过；原 NOVAHOLD 的 133 静态 + 124 unicorn 在新二进制上 **123 条逐字通过**、1 条按 lead 新硬规则改写（§6.2）。 |
| 槽位协议定死了吗？ | **定死了**：104 B = 48 + 28 + 28 三段，**每段**要么全 `0xFF`、要么**逐字节**等于枚举的三个 stub 形态之一；唯一允许变化的是 4 字节 hook 字面量，且它必须是**奇数、落在 1 MiB 载荷窗口内**。"非 0xFF 就算我们的" 明确排除。清理**只在安装期**，释放路径一个字节都不擦（§3）。 |
| 上游 disp.c 移植了多少？ | 6 个机制里：**2 个完整移植**（`buf_copy` 两段式 hand-back、`disp_release_wait_ms=34`）、**2 个用 GX9 更优锚点等价实现**（swap pre/post → 两段式；`disp_setsrc` → setter 入口钩）、**1 个用已测替代品实现**（`SHADOW_D` → 平面表 `+0x0c`，只计数）、**1 个只写规格**（`vis_reapply`：需要 GX9 `builder` 的 ABI + LOCK13 的上下文字义，没测到就不写代码）。逐条见 §2/§4。 |
| `intact=28/29` 能靠 buf_copy 消掉吗？ | **不能，这点必须说清楚**：上游 `buf_copy` 只在**释放**时执行（把固件刚画好的帧还给 F，让固件拿回双缓冲时看到的是它自己的完整帧）。它解释不了**冻结期间** F 被改写。我按上游实现了它，但它改变的是"交还的干净度"，不是"冻结期的写保护"。冻结期写者仍未知，仍需只读探针（§5）。 |
| 上机第一步？ | 桌面卡包已做好，**所有会改变行为的机制全关**（`PIN=0 COPY=0`），只留 `SHADOW=1`（纯计数、PIN=0 时根本不跑）。这一步只验证"集成了但没启用"与真机已验证的 L6 行为一致。§8 有逐步预案与回退。 |

---

## 1. 上游 `repo/developer/src/disp.c` 机制清单（GX80 v1.2，19 KB，读完 347 行）

| # | 机制 | 上游实现（地址/常量） | 依赖 | 对我们意味着什么 |
|---|---|---|---|---|
| 1 | 交换漏斗前钩 | `SWAP_SITE 0x964408`，跳板 `disp_swap_tramp` → `disp_swap_pre`；`gui_in` 标记"GUI 任务正在漏斗内" | 漏斗原始 4 字节 `40 4a 70 b5`、字面量 `0x03c05bf0`、调用者 `0x972e5a` | 决定"这次交换吞掉还是放行" |
| 2 | 交换漏斗后钩 | `disp_swap_orig` 用 `bl` 进漏斗体，漏斗自己的 `pop {..,pc}` 回到跳板 → `disp_swap_post` | 需要跳板保留 return 路径 | **GX9 的 48 B stub 没有这条回程**（§4.2 的两段式替代） |
| 3 | 可见性 applier 钩 | `VIS_SITE 0x2b583c`（`bl 0x1b83a2`）→ `disp_vis_hook`，在 `policy_active()` 时把 `v[4..6]=0`，`v[7]` 从 `VIS_DMODE 0x01d761dc` 恢复；`v[1]==0` 时不动 | applier 记录布局 v[0..10]；`VIS_APPLY 0x1b83a3` | GX9 用 **applier 入口** `0x0407F9AA`（planepin，覆盖更全） |
| 4 | 平面源钉住 | `SRC_SITE0 0x970f78` / `SRC_SITE1 0x97249c`（两个 `bl 0xd027a`）→ `disp_src_tramp0/1` → `disp_setsrc`：`s[2] = F | 总线位` | `SET_SRC 0xd027b`；`s[2]` = 扫描输出地址 | GX9 用 **setter 入口** `0x0405F850`（planepin，覆盖静态调用面全部 2 个调用点 + 间接调用） |
| 5 | **`buf_copy(dst,src)`** | 释放后把"新 front 的可见部分"拷进 F（F 即将变回 GPU 的 back buffer），每行先 `DC_CLEAN_INV(src)` 再写、再 `dcache_clean(dst)`，最后 `DSB` | `OSD_STRIDE 5120`、可见宽 1280/720 | **已移植**（§4.2），GX9 是两段式 |
| 6 | **`disp_release_wait_ms = 34`** | 释放后先睡 34 ms（=2 个刷新），等新扫描地址在 vsync 上 latch，再写 F | `dly_tsk` | **已移植**为 `RELWAIT=34`（两段式的第 2 段） |
| 7 | `vis_reapply_all()` | 交还后立刻在 LOCK13 下用固件自己的缓存掩码重放可见性（`VIS_REAPPLY 0x2b57bb` = builder(out, mask, 1)） | `LOCK13_ACQ 0x2b5781` / `LOCK13_REL 0x2b5b21` 的 ABI | **只写规格**（§4.4）：GX9 的等价物是 `builder 0x0406C2B2(out, mask, 1)` + `LOCKA/LOCKR 0x0406C278/0x0406C6D6`，但 **LOCK13 的参数/上下文语义没在 GX9 上测过**，不猜 |
| 8 | `SHADOW_D` 检查 | `0x01d93640`（LCD 块 +0x120）与 F 比较，不相等记 `violations` | 该寄存器地址 | GX9 **无已解析对应物**（T147 §0 已裁 map REFUSE）。用**平面表记录 `0x05F8D890+0x0c`** 作替代（§4.3，只计数） |
| 9 | 状态机 + 看门狗 | `DISP_STOCK/FREEZING/OWN/RELEASING`、`rel_req`、`gui_in`、`dead`、handover、超时释放 | 多任务（GUI 任务 163、NOVA 任务、UI 锁） | 我们是**单任务载荷**：`verdict + frames/hold 预算 + rel_phase` 是其最小等价物；`dead/watchdog` 不适用（载荷停了钩子自然直通） |
| 10 | `hud_swap_begin/end`、`hud_buffer_lost/copied` | 在"即将显示的缓冲"里增量合成 NOVA 的 HUD，并在交还时维护所有权 | 上游 `hud.c` | **不适用**：我们的画面是一次性静态页（REPAIR 兜底），没有增量 HUD；用 `compose/REPAIR` 替代 |
| 11 | `disp_own()/disp_release(kind,app)` | 接管/交还的对外 API | `p_ticks`、`lcd_front`、`vis_reapply_all` | 等价物：`entry()` 的 install + 冻结预算；交还 = 两段式释放（§4.2） |

---

## 2. 我们实现了没有（逐条对照，lead 要的那张表）

| 上游机制 | GX9 移植状态 | 代码位置 | 离证据 | 缺什么 / 为什么 |
|---|---|---|---|---|
| 交换漏斗前钩（决定吞/放） | ✅ 已有（NOVAHOLD 原样） | `novahold_pin.c: hook_swap()` + `stub.S` @ `0x03E9F098` | unicorn S1/S4/S7 + 真机 L1–L6 | — |
| 交换漏斗后钩（post） | ✅ **两段式等价** | `hook_swap()` 的 `rel_phase 0/1/2` | T5/T6（8+10 断言） | GX9 的 48 B stub 没有"漏斗返回后回到我们"的回程；用**下一次交换**当 post（≥1 vsync，语义同 `disp_swap_post`） |
| `buf_copy` | ✅ **已实现**（`COPY=0/1`，默认 0） | `buf_copy_vis()` | **T6**：phase 1 真交换 → phase 2 先等 34 ms 再 `F ← 新 front`（只拷可见 864 列、逐行 `DC_CLEAN_INV`/`dcache_clean`/`DSB`）；断言"屏幕上那块没被碰、F 逐字节等于固件帧、NOVA 页已消失" | 与上游的差异：**拷贝发生在"新 front 已 latch、F 已是 back"之后**（同上游），但触发点是下一次交换调用而不是同一次调用的 post（无回程）。风险与上游相同：GUI 在 phase 1→2 之间已画进 F 的那一帧会被覆盖掉（丢 1 帧，下一次事件重画） |
| `disp_release_wait_ms=34` | ✅ **已实现**（`RELWAIT=`，默认 34） | `hook_swap()` phase 2 | T6：断言 `clock>=34` 才动 F | 只在 `COPY=1` 时生效（`COPY=0` 是原来的单段释放、行为逐字不变） |
| 可见性 applier 钩 | ✅ 已有（planepin 入口钩） | `planepin.c: pp_vis()` | planepin 101 + 本树 T2/T3（arm 后只写合格记录） | 与上游差异：上游钩 `bl` 调用点并要求 `v[1]!=0`；我们钩入口、只在 armed 时动、且 `v[7]` 恢复逻辑同上游（从固件自己的模式表取 1..3，取不到就不猜） |
| 平面源钉住 | ✅ 已有（planepin setter 入口） | `planepin.c: pp_src()` | planepin 101 + T2/T3 | 与上游差异：上游钩两个调用点；入口覆盖全部调用面（T147 §3.3 扫过：2 条 32-bit 分支 + 0 个字面量指针） |
| `SHADOW_D` 检查 | ⚠️ **替代品**（`SHADOW=0/1`，默认 1） | `shadow_check()`，读 `0x05F8D890+0x0c` | **T7**：源字正确 0 违例、改成另一块后 1 违例、`SHADOW=0` 全关 | GX9 没有已解析的 `0x01d93640`；平面表 `+0x0c` 是**已测**的"UI 平面从哪儿扫"的事实（planepin 的 D 组真 setter 跑到 memcpy 之后核对过）。只计数、不纠正 |
| `vis_reapply_all` | ❌ **只写规格**（不写代码） | — | — | 需要：①`LOCK13_ACQ/REL` 在 GX9 上的**参数与上下文语义**（`ctx` 是保存 PRIMASK 吗？释放路径会不会恢复错？）；②`builder 0x0406C2B2` 作为普通函数调用时对栈/锁的假设；③真机上"重放一次可见性"不闪屏的证据。**三者都没有，就不猜**。现状：交还时 disarm planepin，固件下一次可见性变更自然把我们改的字写回去（fail-open，最多一层 UI 属性晚一帧） |
| `LOCK13` | ❌ 只写规格 | — | — | 同上 |
| `hud_*`（增量合成/所有权） | ⚠️ 不适用，用 `compose/REPAIR` 替代 | `compose_band()` / `hash_fb_band()` | 原 NOVAHOLD 124 + repair 测试 | 上游是每帧增量画 HUD；我们是一张静态页，损坏用 band 级 REPAIR 修 |
| 状态机/看门狗 | ⚠️ 最小等价 | `verdict`、`st.rel_phase`、`frames/hold` 预算 | S1/S4/S8/T5/T6 | 单任务载荷没有"另一个任务死了"的概念；钩子只在 installed 时存在，载荷结束即失效 |

---

## 3. 槽位协议（集成的前提，定死）

### 3.1 事实

- 借用的 loader 槽填充：`0x03E9F098 .. 0x03E9F100`，**104 B**，上电后被固件留在 RAM 里（断电不清）。
- 三段固定布局，**正好铺满**：
  - `0x03E9F098 + 0x00 .. +0x30` NOVAHOLD 交换 stub 48 B，hook 字面量在 `+0x24`
  - `+0x30 .. +0x4C` planepin applier stub 28 B，字面量在 `+0x18`
  - `+0x4C .. +0x68` planepin setter stub 28 B，字面量在 `+0x18`

### 3.2 规则（install 期）

```
每个 48/28/28 段：  全 0xFF
                   或  逐字节 == 该段枚举的 stub 镜像（blob 来自本镜像的 .rodata，
                       只有一个 4 字节区间可不同：hook 字面量）
                       且 hook 字面量 & 1 == 1（Thumb）
                       且 0x00A13000 <= 字面量 < 0x00B13000（1 MiB 载荷镜像窗口）
任一不满足        -> REFUSE why=0x22，一个字节都不写
有已知 stub 残留  -> 先确认两个 planepin 入口都**未**被补丁（否则拒绝，绝不擦活跳板），
                    然后整段 104 B 擦成 0xFF 再装（cleaned=1）
```

**为什么不是 "非 0xFF 就算我们的"**：那样一个外来写入会被"清理"掉、一个被磨掉半个字的跳板会被复用，等于没有校验。**为什么不用擦除代替检查**：`0x03E9F0C8` 那 56 B 可能正被上一次飞行的 planepin 入口分支着。

### 3.3 释放路径（硬规则）

**释放绝不擦跳板**（`unhook`/`planepin_uninstall`/两处 entry 失败路径都已去掉 `wipe_stub`/`slot_fill`）。
理由：释放发生在**钩子内部**——调用我们的那次交换就是从跳板进来的，此刻擦字节 = 拆正在执行的代码。
机上证据：2026-12-06 DISPHOLD 上 4 条 unicorn 断言就是因此失败（lead 复核记录在 `reports/t147-visibility-applier.md` 末尾）。
后果：一次 PIN 飞行后槽里留下 48+28+28；**下一次安装**（本载荷）能识别并清理；**旧的 NOVAHOLD（未改）会 REFUSE 0x22** ——
所以上机预案里规定：飞过 PIN 之后，下一次必须飞 PIN 版（或接受一次 printf 式的 REFUSE 日志），见 §8。

### 3.4 释放时的 planepin

`FRAMES/HOLD` 耗尽 → `planepin_disarm()`（只清自己 .bss 里的 armed 位，**不写任何固件内存**）。
两个入口保持补丁、直通（fail-open）：固件下一次设平面源/可见性时，看到的是它自己的值。

---

## 4. 上游 disp.c → GX9 的移植细节

### 4.1 为什么不能照抄 pre/post 跳板

上游 `disp_swap_orig` 是 `bl` 进漏斗体：漏斗自己的 `pop {r4,r5,r6,pc}` 会回到跳板，于是 post 代码有地方跑。
GX9 的 48 B stub 在放行路径上是 `pop → replay → b.w <漏斗继续点>`，漏斗的 `pop {..,pc}` **直接回到固件调用者**，没有回程。
再加一个"漏斗返回点"钩需要**第二个站点 + 第二个近端跳板**，而 104 B 已经 48+28+28 用满（§3.1）。

### 4.2 两段式 hand-back（`COPY=1`）

```
第 N 次交换（预算耗尽）   phase 1：eglWaitClient  →  return 0（站点保持已补丁）
                          → 真漏斗执行：eglSwapBuffers + submit + 写 *idxp，屏幕换到固件帧
第 N+1 次交换（≥1 vsync） phase 2：等满 RELWAIT(34ms) → buf_copy(F, 新 front)
                          → unhook() → planepin_disarm() → *idxp = 当前 idx → return 1（吞掉这一帧）
                          → 写 final 日志
```

- **顺序与上游一致**：swap → wait → copy → reapply（reapply 见 §4.4，未实现）。
- **拷贝的是"可见部分"**：每行前 864 像素（`PANELW=864`），与我们的页面覆盖范围一致；逐行 `DC_CLEAN_INV(src)`（GPU 写过，先丢陈旧 CPU 行）→ 拷贝 → `dcache_clean(dst)` → `DSB`。
- `COPY=0`（默认）：完全走原来的单段释放，**行为与真机验证过的 L6 逐字一致**。

### 4.3 SHADOW 替代检查（`SHADOW=1`）

`shadow_check()` 读平面表 slot0 的源地址字 `[0x05F8D890+0x0c] & ~0x10000000`，与冻结 front 比较；
只增 `shadow=/shbad=/shlast=` 计数，**不写任何东西**。只在 `pin_armed` 时跑（否则这个字本来就不是我们的）。
GX9 的 `0x01d93640` 无解（map REFUSE），所以这是"能用已测事实做到的最好"，报告里标为**替代品**而不是移植。

### 4.4 只写规格的三件事（不写代码的理由）

| 项 | 需要先测到什么 | 现状风险 |
|---|---|---|
| `vis_reapply_all` | LOCK13 的 `(r0=13, r1=ctx)` 语义、`ctx` 是否保存/恢复中断状态、`builder(out, mask, 1)` 作为外部调用的栈/寄存器契约 | 写错 = 中断状态恢复错（卡死）或重放错（闪屏）。**不猜** |
| `LOCK13` | 同上 | 同上 |
| `SHADOW_D` 真地址 | GX9 的 LCD 块 +0x120 对应物（没有任何已解析地址/真机读数） | 用平面表替代；如要真 SHADOW_D，需要一次"按已知路径改平面源 → 全 RAM 扫出跟随变化的那一个字"的真机实验 |

---

## 5. `intact=28/29` 与 buf_copy 的关系（诚实结论）

- 上游 `buf_copy` 只在**释放**时执行；冻结期间它不跑。
- 因此 **`COPY=1` 不能减少冻结期的 `intact` 违例**；它保证的是"交还后固件拿到的 back buffer 是它自己的完整帧"，而不是"我们的页 + 固件增量"。
- 冻结期的写者仍未知（T147 §5 的结论不变）。下一步仍然是**只读探针**（NAVAHOLD 采样点加 `bad_frame/bad_band/bad_off`），而不是继续猜机制。
- 有一条**新的可测假设**：GX9 固件也许有"把 back buffer 可见部分拷到 front"的路径（上游对称机制的存在说明这类操作在 NOVA 的显示模型里是常态）。如果是它，`SHADOW`/`intact` 计数会与某次 `src`/`vis` 调用同步出现——这正是下一轮要看的。

---

## 6. 离线证据

### 6.1 构建与测试（全在本机跑过，命令见 §9）

| 项 | 结果 |
|---|---|
| 产物 | `out/GX9LDR_NOVAHOLD_PIN_ZH.BIN`，**200,128 B**，sha256 `1d4e7b87e9842bddd8963b25b90c8841a5f5c2167f760f868aaa377b42f7a53d` |
| 可复现 | **连跑两次构建，sha256 完全相同**（`1d4e7b87…` ×2） |
| GXLD 头 | size word == 文件长度（gap 0）；entry `0x00A13009`；`_end=0x00A76EC8`，距槽尾 `0xB33000` 还有 770,360 B |
| 槽位布局 | 48 @ `0x03E9F098` + 28 @ `0x03E9F0C8` + 28 @ `0x03E9F0E4` = 104，无缝隙 |
| 静态红线 `check_novahold_pin.py` | **208 checks, 0 failed**（= 原 NOVAHOLD 的 133 条逐字保留 + 75 条 T147/disp.c 扩展） |
| unicorn `test_novahold_pin_unicorn.py` | **256 checks, 0 failed**（原 124 场景全部在内：**123 条逐字相同**，1 条按新硬规则改写为 2 条 → 125；新增 T1–T7 共 **131** 条） |
| 复用原 NOVAHOLD 套件（PIN 默认 0） | repair / idxflip / zh_oracle / zh_diff **全 PASS**（用 `../novahold/` 的测试文件原样跑新二进制） |
| 原 NOVAHOLD 树本身 | `check_novahold.py` **133/0**、`test_novahold_unicorn.py` **124/0**（对当前 `out/GX9LDR_NOVAHOLD_ZH.BIN` 实跑，见 §7 的变更记录） |
| 原套件跑新二进制的差异 | **124 条中恰好 1 条失败**：`S8 front buffer is not pixels` 之后那条 "the stub slot was not written" —— 它断言的正是 lead 新硬规则禁止的"释放时擦跳板"。已改写为 2 条（跳板逐字节保留 + 形状仍是分析过的那个），见 §6.2 |

### 6.2 那 1 条改写（必须让 lead 知道）

- 旧断言：`m.rd(STUB_SLOT, 48) == 0xFF*48`，条件 `front_blank`（安装成功、画前像素守卫失败 → 失败退出）。
- 新硬规则："释放路径绝不擦跳板" —— 这条断言与它**直接冲突**，且 DISPHOLD 的真机/unicorn 证据表明旧行为是 bug。
- 新断言（T 组之外，就在 S8 里）：
  1. `post-install refusal: the 48 B stub is LEFT byte-for-byte in the slot`（字面量是奇数、其余字节等于镜像里的 blob）；
  2. `the leftover stub is still the analysed shape`（site/continuation 字面量仍是分析过的值）。
- 加上下一条测试证明"下一次安装会识别并清理它"（T4 第 2/3/4 例 + T5 结尾）。**其余 123 条未动。**

### 6.3 新增测试清单

| 组 | 断言数 | 证明了什么 |
|---|---:|---|
| S0（原 124 套件 + 1 条改写） | 125 | 冻结/上色/释放/负控/9 个 fail-closed 场景全部逐字保留；唯一改写见 §6.2 |
| T1 | 11 | `PIN=0`（卡包默认）：planepin 两个入口仍是固件原字、槽后 56 B 仍是 0xFF、状态数组**全零**、冻结/释放行为不变 |
| T2 | 22 | `PIN=1 ARM=0`（装了没 arm）：**走真 B.W→28 B stub→hook→replay→续点** 驱动两个入口，描述符/记录**逐字节不变**，r0/r1 恢复、SP 与重放的前导指令严格相符，固件窗口除两个站点和槽外零变化 |
| T3 | 22 | `PIN=1 ARM=1`：只改**合格**记录（`sel==6` 且地址是实测缓冲对 → 钉到 F；三层模式→0；UI 模式从固件模式表恢复 2）；`sel≠6`/`out==1`/外来地址/已钉住/`out>1` 全部零写并各自计数；释放后 disarm、同样调用零写 |
| T4 | 44 | 槽位协议：**4 种共存形态都能装**（全 FF / NOVAHOLD 48 残留 / planepin 56 残留 / 48+28+28 全残留，cleaned 正确）；**4 种近似拒绝**（0x00 填充 / 翻 1 字节 / 偶数字面量 / 窗口外字面量）→ REFUSE 0x22 且槽一个字节都没写 |
| T5 | 9 | 释放：站点恢复、**三段跳板逐字节保留**、armed→0、final 日志 arm=0；**同一槽交给下一次安装 → cleaned=1** |
| T6 | 18 | `COPY=1`：phase 1 真交换（egl+submit）、站点保持补丁、F 尚未被动；phase 2 等够 34 ms、只拷可见列、**屏幕那块没被碰**、F 逐字节等于固件帧、NOVA 页消失（"拷过去之后画面是固件的完整帧、不是我们的页"——这正是上游 `buf_copy` 的语义） |
| T7 | 5 | SHADOW 替代检查：源字正确→0 违例；改成另一块→1 违例；`SHADOW=0`→完全不跑 |
| 合计 | **256** | `256 checks, 0 failed` |

---

## 7. 风险

1. **`buf_copy` 的两段式与上游不同**：上游在**同一次**交换的 post 里做；我们在**下一次**交换做（无回程的必然结果）。多出的这段窗口里 GUI 可能已往 F 画了一帧，拷贝会覆盖掉那一帧（丢 1 帧，下一次事件重画）。上游同样会覆盖"post 之前的那一帧"，所以风险等级相同，但**窗口更长（~1 vsync）**。
2. **`SHADOW` 替代品不是真 SHADOW_D**：平面表 `+0x0c` 是"setter 提交后的记录"，不是硬件影子寄存器。若固件在某条路径上绕过 setter 直接改硬件，这个检查看不到。
3. **`vis_reapply` 没实现**：交还后，固件缓存里的可见性掩码可能仍是我们改过的（三层关）。它会在固件下一次可见性变更时被重写；如果那次变更一直不来（比如一直停在取景界面），UI 属性可能少一帧。**这是可接受的 fail-open**，但要在真机上观察。
4. **槽位协议的"逐字节"依赖 blob 稳定**：如果以后改 `stub.S`/`stub_pin.S`，旧飞行留下的 stub 就不再被识别 → 旧槽会被 REFUSE 0x22（安全但要多飞一次）。版本化规则：改 stub 必须同时改 `slot_scan` 的枚举（本树只有一份 blob 来源，构建时由 `blob.S`/`blob_pin.S` 自动 .incbin，风险低）。
5. **旧的 NOVAHOLD 不能识别 PIN 的残留**：飞过 PIN 之后如果误飞 `GX9LDR_NOVAHOLD_ZH.BIN`，会 REFUSE 0x22（日志会写明 why=0x22、槽里是什么）。这不是损坏，是**预期行为**；回退路径见 §8。
6. **真机未验证**：本报告所有数字都是离线的。钩子崩 = loader3 reset 相机（规则 11），所以第一飞必须是"全关"。
7. **live 树的并发修改（不是我）**：`port/gx9/novahold/novahold.c` 在 00:10、00:20 被改过两次（band 级 REPAIR `rep_bands`；`hash_fb_band` 前加 `DC_CLEAN_INV`），`out/GX9LDR_NOVAHOLD_ZH.BIN` 在 00:12、00:21 被重新构建过（`490cadac…` 那个"真机验证过"的产物在盘上已不存在）。我的树基于 **00:13 的快照 + 00:20 的 `hash_fb_band` 修正**（已同步），构建信息里记了快照哈希 `10279d6d…`。**这不影响我的产物**（独立目录、独立文件名），但 lead 需要知道基线产物被换过。
   本轮结束时的盘面：`out/GX9LDR_NOVAHOLD_ZH.BIN` 196,404 B / sha `7a5a43b3…`（00:21），`out/GX9LDR_NOVAHOLD.BIN` 177,320 B / sha `45d26d15…`（00:21）；对 00:21 的 ZH 产物实跑原套件 = **133/0 + 124/0**。
8. **`SHADOW_D` 与 `vis_reapply` 的"未实现"是刻意的**：lead 要求"缺的必须先定位或留空，不要猜"，本报告按此执行；两者都有明确的"需要什么才能定"清单（§4.4）。

---

## 8. 上机预案（先飞哪一步、失败怎么回退）

> 前提：相机当前不在线（CURRENT.md 00:03 横幅 + 本轮离线）。以下按"相机上线后"的顺序。

### 8.1 卡包（已做好）

`C:\Users\Administrator\Desktop\GX9卡-钉住实验\`
- `GX9LDR.BIN` = `out/GX9LDR_NOVAHOLD_PIN_ZH.BIN`（200,128 B，sha `1d4e7b87…`）
- `NOVALANG.BIN` = `out/cjk/NOVALANG.BIN`（62,728 B，sha `760a3751…`）
- `NOVAHOLD.CFG`（**328 B**，sha `6ba74175…`）：**所有会改变行为的机制关闭**（`PIN=0 COPY=0`），`RELWAIT=34` 只在 COPY=1 时才有意义，`SHADOW=1` 在 PIN=0 时根本不跑。

> **操作陷阱（本轮新发现，已写进卡里的注释）**：载荷的配置缓冲是 `char cfgbuf[512]`，`p_file_read(..., sizeof cfgbuf - 1)`，
> 所以 **CFG 超过 511 B 会被静默截断**（第一版卡包 651 B，unicorn 里 `cfg=2` 而不是 18 —— 后半段 key 全丢）。
> 当前卡包 328 B，18 个 key 全被识别（**在 unicorn 里用真卡文件跑过：`cfg=18 cfgfile=1 verdict=HOOKED pin=0 copy=0`**）。
> 以后往 CFG 里加 key 时务必量一下字节数。

### 8.2 飞行序列（每一飞只改一个变量）

| 飞 | CFG 关键项 | 看什么 | 通过判据 | 不过怎么办 |
|---|---|---|---|---|
| **F0（第一飞，全关）** | `PIN=0 COPY=0` | 日志 `verdict=HOOKED`、`pin=0 arm=0 ppinst=0 copy=0 relp=0`、`intact/repairs` 与 L6 同量级；屏幕与 L6 一致 | 冻结+中文页与 L6 无差别；日志新字段全 0 | 立即回退（§8.3） |
| **F1（PIN 装不 arm）** | `PIN=1 ARM=0` | `ppinst=1 arm=0`；`vis= src=` 有增长（钩子在跑）但 `visf=0 pinhit=0`；画面/日志 `intact` 与 F0 一致 | 钩子零写入、无异常 | 关 PIN 回 F0 |
| **F2（只开 applier 掩蔽）** | `PIN=1 ARM=1 VIS=1` | `visf=` 增长；画面只有我们的页、**无直方图/水平仪残影**；`intact` 是否改善 | 不黑屏、无残影 | `VIS=0` 再飞（只钉源） |
| **F3（只开平面钉住）** | `PIN=1 ARM=1 VIS=0` | `pinhit=` 增长；`shbad=` 是否长期 0；画面稳定 | 屏幕不闪、`shadow` 违例不持续增长 | 关 PIN 回 F0 |
| **F4（hand-back）** | `PIN=0 COPY=1 RELWAIT=34` | 释放后**屏幕不出现"我们的页+固件残影"的混合帧**；日志 `copies=1 relp=2` | 交还干净、无明显撕裂 | `COPY=0 RELWAIT=0` 回 F0 行为 |
| F5 | 组合 | 以上都过再组合 | — | 逐项回退 |

> F4 的判据要**人眼**看释放瞬间（FRAMES/HOLD 到期时）：如果看到一帧"半页 NOVA + 半帧固件"，就是 §7.1 的窗口问题，记录后把 `RELWAIT` 调大（例如 50）再飞。

### 8.3 回退（任何一飞失败）

1. **相机自己会恢复吗**：载荷异常 → loader3 reset → 正常重启；RAM 补丁全部丢失（`CURRENT.md` 已记录 0 次变砖）。
2. **回退到已验证产物**：换卡根为 `GX9LDR.BIN` = **从 `out/GX9LDR_NOVAHOLD_ZH.BIN` 重新导出**（注意：盘上当前的是 00:21 别人重建的 196,404 B，不是 `490cadac` 那个；若要严格回 L6 基线，需要 lead 提供 490cadac 的备份或允许重飞 L6 生成）。**不要**用本报告以外的"旧文件"直接覆盖。
3. **槽位残留**：如果 F1–F3 留在槽里的 48+28+28 让某次 NOVAHOLD_ZH 飞 REFUSE 0x22 —— 这**不是故障**；再飞一次 PIN 版即可（它 cleaned=1 自清）。**永远不要**手写槽位。
4. **日志怎么读**：`a:\NOVAHOLD.LOG`（truncate-write，最后一步覆盖），关键字段：`verdict=`、`why=0x`、`pin= arm= pinwhy= ppinst=`、`vis= visf= pinhit= pinfor=`、`copy= relp= copies=`、`shadow= shbad= shlast=`、`intact= repairs= rep_bands=`。

---

## 9. 复现

```bash
cd D:/deepseek-harness/default-workspace/nova-gx9
sh port/gx9/novahold_pin/build_novahold_pin.sh            # 构建 + 208 静态 + 256 unicorn + 复用原套件
python port/gx9/novahold_pin/test_novahold_pin_unicorn.py --bin out/GX9LDR_NOVAHOLD_PIN_ZH.BIN \
       --nm port/gx9/novahold_pin/out/novahold_pin.nm.txt  # 只跑 unicorn（约 35 s）
python port/gx9/novahold_pin/check_novahold_pin.py --elf port/gx9/novahold_pin/out/novahold_pin.elf \
       --bin out/GX9LDR_NOVAHOLD_PIN_ZH.BIN \
       --disasm port/gx9/novahold_pin/out/novahold_pin.disasm.txt \
       --su port/gx9/novahold_pin/out/novahold_pin.su    # 只跑静态
sha256sum out/GX9LDR_NOVAHOLD_PIN_ZH.BIN                 # 1d4e7b87e9842bddd8963b25b90c8841a5f5c2167f760f868aaa377b42f7a53d
```

---

## 10. 给 lead 的三句话摘要

1. **集成完成且离线全绿**：`out/GX9LDR_NOVAHOLD_PIN_ZH.BIN` 200,128 B / sha256 `1d4e7b87…`（两次构建同哈希），静态 **208** + unicorn **256** 断言全过；原 NOVAHOLD 的 133+124 里 **123 条逐字通过**，唯一 1 条（"释放时槽必须为空"）按你的新硬规则改写并在测试里证明了"残留由下一次安装逐字节识别后清理"。
2. **槽位协议定死**：104 B = 48+28+28，每段 0xFF **或** 逐字节等于枚举 stub（只有 hook 字面量可不同，且必须奇数、在 1 MiB 载荷窗口内）；清理只在安装期，释放路径绝不擦跳板；planepin 释放只 disarm、不 uninstall 擦除。
3. **上游 disp.c 移植了 buf_copy（两段式：先真交换、下一帧等 34 ms 再 `F←新front`、只拷可见 864 列）和 release wait，applier/平面源用我们更优的入口钩等价实现，SHADOW 用平面表 `+0x0c` 替代（只计数）；`vis_reapply` 与真 SHADOW_D 因 **LOCK13/builder 的 ABI 未测、GX9 无该地址** 只写规格不写代码** —— 别指望 buf_copy 消掉 `28/29`：它只在释放时跑，冻结期写者仍要靠只读探针定位。第一张卡已按"全关"做好（`PIN=0 COPY=0`），飞行序列与回退在 §8。**
