# GX9 memmode 适配报告（memmode → 0x0634fcd4 三态字）

> 交付物：`port/gx9/patches/memmode_gx9.patch`（unified diff，4 个文件，tree 相对路径，`-p1`）
> 验证树：`build/gx9/tree_memmode/`（= `build/gx9/tree` 的副本 + 补丁；主树与 `repo/` 均未改动）
> 对应台账：`_todo.json` **T49**（本轮按写权限未改台账，请 lead 关闭）
> 日期：2026-12-06
> 结论：源码里 **3 处行为代码 + 1 处地址常量 + 5 处注释 + 1 处生成器 fail-closed 标记**与本适配相关；
> 补丁在临时副本上**编译 + 全量链接通过**（`build.sh` release/test，唯一被屏蔽的是与本题无关的 `touch_scan` `#error`）。

---

## 0. 一页结论

| 问题 | 结论 |
|---|---|
| 找到几处 memmode 用法 | 行为代码 **3** 处：`fw.c:287 p_arena_free()`、`fw.c:440 fw_ready()`、`usbcam.c:597 ucam_start_raw()`；地址常量 **1** 处：`usbcam.h:263 UCAM_FW_MEMMODE`；注释 **5** 处；另外 `sdk/gx80.h:67` 有一条**生成器**的 `#error "gx9 unresolved: memmode_word"`（不是源码符号）。行号均为 repo/主树的**补丁前**行号，补丁后行号见 §3 |
| 有没有 `p_poke` 写 `0x3c5b1f4` | **没有**（全 `repo/developer` 只有读，无写）；字面量 `0x3c5b1f4` 在 `src/` 里只出现在 `fw.c` 两处代码 + `usbcam.h` 一处宏 |
| 关键改法 | 不比对 `0x18`，改成比对 GX9 三态字：取景 = `0x04f40194`（拍照）或 `0x05000194`（录像），回放 `0x05550194` 不算；"是否在录"仍由 `st_recording()` 负责 |
| 补丁编译 | `fw.c` / `fw.c -DNOVA_PAYLOAD` / `usbcam.c`（`-O2` 与 `-Oz`）全部 `rc=0`；全量 `build.sh` release+test `rc=0`、0 errors |
| `memmode_word` 该不该保留 | **不该作为符号保留**：`repo/developer/sdk/gx80.h` 里从来没有这个符号，它是 `port/gx9/gen_sdk_gx9.py:110` 自造的 fail-closed 标记。应升级为"地址 + 三态常量 + 谓词"；GX9 上**没有找到** `memmode_get` 的等价函数，目前只能读 RAM（固件自己也是这么做的） |

---

## 1. 证据

编号在下面的"依据"列里直接引用。

### E0 — GX80 侧的原始事实（本次独立复现，未推翻题设）

反汇编 `out/gx80_dec/03_program.bin`（基址 `0x20000`）：

```
002b7076: push {r4, lr}
002b7078: bl   #0x2f827e          ; pred()
002b707c: cbz  r0, #0x2b7082
002b707e: movs r0, #0x18          ; pred()!=0 -> 常量 0x18
002b7080: pop  {r4, pc}
002b7082: pop.w {r4, lr}
002b7086: b.w  #0x92a360          ; 否则 tail-call getter
```

`out/gx80_dec/05_postboot1.bin`（基址 `0x920000`）：

```
0092a360: ldr  r0, [pc, #0x164]   ; 字面量 @0x92a4c8 = 0x3c5b210
0092a362: subs r0, #0x20
0092a364: ldr  r0, [r0, #4]       ; -> 0x3c5b1f4
0092a366: bx   lr
```

即：`memmode_get = pred() ? 0x18 : *(u32*)0x3c5b1f4`。NOVA 里的 `== 0x18` 比的是**这条常量返回**（不是 RAM 值）。

### E1 — GX9 三态字（真机，4 轮独立采样 / 206 个快照）

数据：`out/ram_snap/fast{1,2,3,4}/sNNNN/0634fc00.bin`（1 KiB 块 @ `0x634fc00`，每轮都采）。
复算脚本与完整输出见 `build/gx9/tree_memmode/verify/evidence-mode-state.txt`。

| 地址 | 拍照 | 录像 | 回放 | 备注 |
|---|---|---|---|---|
| `0x634fcd4`（dword） | `0x04f40194` | `0x05000194` | `0x05550194` | 三态、可逆 |
| ├ 低半字 `0x634fcd4` | `0x0194` | `0x0194` | `0x0194` | **206/206 恒定** |
| └ 高半字 `0x634fcd6` | `0x04f4` | `0x0500` | `0x0555` | 唯一随拨盘变化的半字 |

206 个快照里各态的样本数：拍照 **132**、录像 **51**、回放 **23**；低半字 `0x0194` **206/206**。

逐轮相位切换（同一地址的跳变，全部可逆）：

| 轮次 | 跳变 | 含义 |
|---|---|---|
| fast4 | s0–17 `0x04f40194` → s18–33 `0x05000194` → s34–49 `0x04f40194` | 拍照→录像→拍照（操作员已确认屏幕出现 `25p` 录制字样） |
| fast1 | s0–17 `0x05000194` → s18–37 `0x05550194` | 录像→回放 |
| fast2 | s0–2 `0x05550194` → s3 `0x04f40194` → s4–20 `0x05000194` → s21–63 `0x04f40194` | 回放→拍照→录像→拍照 |
| fast3 | s0–53 `0x04f40194` | 全程拍照（对照组） |

### E2 — `0x634fcd4` 是结构 `0x634fcb8` 的 `+0x1c/+0x1e` 两个半字，固件分两次写

反汇编 GX9 program（基址 `0x03E80000`）。写模式记录的函数入口 `0x040ae800`（Ghidra 没切出这个函数边界，
所以 `out/ghidra/gx9_b3e8/040ae7e0.c` 只覆盖到 `0x40ae7fe`；下面是我自己反汇编的）：

```
040ae824: ldr   r5, [pc, #0xf8]      ; 字面量 @0x40ae920 = 0x634fcb8
...
040ae85e: strh  r0, [r5, #0x1c]      ; -> 0x634fcd4  （低半字 0x0194）
040ae862: strh.w r0, [r5, #0x188]
040ae868: strh  r0, [r5, #0x1e]      ; -> 0x634fcd6  （高半字 0x04f4/0x0500/0x0555）
040ae86c: str  r0, [r5, #0x20]
```

两个半字分别来自记录结构 `r4+0x110` / `r4+0x114`，**是两条独立的 16 位写入**。所以 32 位整字比对
等价于"同时比两个独立字段"。实测低半字 206/206 恒定，但它是被整块拷贝进来的配置字段，
改画质/录像格式等设置是否动它，尚未取样（见 §7 R2）。

> 这就是为什么补丁注释里写明"取景 = 拍照或录像"而不是只换成 `0x05000194`：
> 录像只是取景的一种，拍照档同样要放行（GX80 的单个 `0x18` 本来就覆盖两种拍摄档，见 E4）。

### E3 — 结构同形的 getter `0x40324c8` **不是**模式字（同形候选被真机否掉）

```
040324c8: ldr   r0, [pc, #0x1c8]     ; 字面量 @0x4032694 = 0x634fcb8
040324ca: subs  r0, #0x20
040324cc: ldr   r0, [r0, #4]         ; -> 0x634fc9c
040324ce: bx    lr
```

这条 getter 与 GX80 `0x92a360` 四条指令逐条同形（只差 PC 相对位移），`symbol-final.md` 因此把
`0x634fc9c` 列为 `memmode_word` 的最强候选 A。**真机否掉了它**：`0x634fc9c` 在 206 个快照里
**全部为 0**（拍照/录像/回放都不变）。如果按结构类比去读它，NOVA 会永远判定"非取景"。

### E4 — GX9 没有 `0x18` 这个表示（复核 + 新增块内验证）

- 既有结论（两轮独立字节级搜索）：GX9 里没有"录像档恒为 `0x18`"的字节。
- 本次复核 fast4：在 `0x634fc00` 块内，"16 轮录像全为 `0x18` 且 34 轮拍照从不 `0x18`"的字节 = **0 个**。
- GX80 侧语义：`usbcam.c:26`（补丁后 27）的 b24 注释明说 *movie recording keeps memory mode 0x18*，
  回放是 `0x23`。NOVA 的启动门（`fw.c:440`）与网页摄像头都要求 `0x18`，说明它在拍照档同样成立
  ——否则 NOVA 在拍照档永远起不来。故 GX80 的 `0x18` = **拍摄/取景态**（含拍照与录像），不是"是否在录"。

### E5 — 为什么选 `0x634fcd4` 而不是别的模式相关字

同块内还有 `0x634fdc0`（拍照/回放 `0x0140020`、录像 `0x00e0020`）、`0x634fdc4`（拍照/回放 `2`、录像 `1`）、
`0x634fe48`（拍照/回放 `0x12c`、录像 `0x31b`）等随拨盘变化的字，但 **`0x634fdc0`/`0x634fdc4`/`0x634fe48` 都把回放和拍照混在一起**
（fast1 s18 录像→回放时 `0x634fdc0` 从 `0x00e0020` 变回 `0x0140020`，正是拍照值），
无法回答"是否回放"。`0x634fcd4` 是我们测到的**唯一一个把三态全分开**的单字。

---

## 2. 源码里所有 memmode 相关用法（只读 `repo/developer` 得到，tree 行号相同）

搜索口径：`memmode`、`0x18`、`0x3c5b1f4`、`p_peek/p_poke`、`memory mode`。
结果：`src/` 下 **没有第二处** `memmode`，**没有** `p_poke` 写该地址。

| # | 位置（`repo/developer/…` = `build/gx9/tree/…`） | 语义 | 类型 |
|---|---|---|---|
| 1 | `src/fw.c:287` `p_arena_free()` | **"工作内存可用"** = 取景态（非回放）**且** 未在录制 → 同时用到"模式值"与"是否录像" | 行为代码 |
| 2 | `src/fw.c:440` `fw_ready()` | **"相机已在拍摄取景界面"**（启动门：`st_ui_app()==1` + 模式字） | 行为代码 |
| 3 | `src/usbcam.c:597` `ucam_start_raw()` | **"是否取景（非回放）"**，取 R1 工作区前的前置检查（与 #1 重复） | 行为代码 |
| 4 | `src/usbcam.h:263` `UCAM_FW_MEMMODE` | 地址常量 `0x03c5b1f4u` | 地址常量 |
| 5 | `src/fw.c:287` 行尾注释 | 解释 0x18 的含义 | 注释 |
| 6 | `src/fw.c:417` | 启动流程第 1 步："live-view memory mode 0x18" | 注释 |
| 7 | `src/usbcam.c:21` | MJPEG ring 只在 mode 0x18 可用的缘由 | 注释 |
| 8 | `src/usbcam.c:26` | b24：录像保持 0x18、回放是 0x23（历史 GX80 取证） | 注释 |
| 9 | `src/usbcam.h:268` `UCAM_ARENA` 注释 | "free in memory mode 0x18 only" | 注释 |
| 10 | `sdk/gx80.h:67`（`build/gx9/tree/`，生成物） | `#error "gx9 unresolved: memmode_word …"` — **生成器的 fail-closed 标记，不是符号** | 生成标记 |

不在 `src/`、但与 memmode 直接相关的只有 GX80 模拟器夹具（见 §9.4）：
`emu.py:59`、`test/boot/emu_boot.py:29`、`test/boot/emu_cfgrt.py:26`、`test/boot/emu_fsgate.py:20`、`test/boot/emu_warm.py:88`
（都写 `w32(0x03c5b1f4, 0x18)`）。

---

## 3. 逐处改法（补丁内容）

| # | 文件:行（补丁后） | 原文 | 改后 | 依据 |
|---|---|---|---|---|
| 1 | `src/fw.c:287-292` | `int p_arena_free(void) { return p_peek32(0x03c5b1f4) == 0x18 && !st_recording(); }` | 新增 `static int memmode_live(void)`：`w = p_peek32(memmode_word_addr); return w == MEMMODE_GX9_PHOTO \|\| w == MEMMODE_GX9_VIDEO;`；`p_arena_free() { return memmode_live() && !st_recording(); }` | E1/E2/E4：0x18 是"取景态"的 GX80 常量；GX9 拆成拍照/录像两态，回放要排除；未知态一律拒绝（fail-closed，绝不把工作内存交出去） |
| 2 | `src/fw.c:446` | `if (st_ui_app() != 1 \|\| p_peek32(0x03c5b1f4) != 0x18) return 0;` | `if (st_ui_app() != 1 \|\| !memmode_live()) return 0;` | E1/E4：启动门只要求"拍摄取景"，不区分拍照/录像 |
| 3 | `src/usbcam.c:598` | `if (p_peek32(UCAM_FW_MEMMODE) != 0x18 \|\| !p_arena_free()) return fail(UCAM_E_MEM);` | `if (!p_arena_free()) return fail(UCAM_E_MEM);` | 等价化简：原式 = `(mem==0x18) && (mem==0x18 && !rec)` = `p_arena_free()`。改后仍然只用 `p_arena_free()` 这一个门（不重复读、不重复维护两套常量） |
| 4 | `src/usbcam.h:263-265` | `#define UCAM_FW_MEMMODE 0x03c5b1f4u /* memory mode, 0x18 = recording-mode live view LIKELY */` | `#define UCAM_FW_MEMMODE 0x0634fcd4u` + 三态注释（回放 `0x05550194` / 拍照 `0x04f40194` / 录像 `0x05000194`，"no 0x18 byte on GX9"，标注 reference only） | E1/E4：地址与三态值都来自真机 |
| 5 | `sdk/gx80.h:67-72` | `#error "gx9 unresolved: memmode_word (gx80 0x3c5b1f4) -- union class REFUSE (ram): no GX9 equivalent"` | `static u32 const memmode_word_addr … = (u32)(0x0634fcd4);` + `#define MEMMODE_GX9_PLAYBACK/PHOTO/VIDEO` | E1/E2；按项目"fail-closed 条目必须升级为解析条目、不得降级为 stub"的规则处理 |
| 6 | `src/fw.c:422-423` | `… live-view memory mode 0x18, postboot1 resident …` | `… live-view mode word (GX9: still 0x04f40194 / movie 0x05000194, replay 0x05550194 excluded) …` | 文档与实际代码一致 |
| 7 | `src/usbcam.c:21-22` | `… free only in memory mode 0x18 (recording-mode live view …) …` | `… free only in shooting-mode live view, not recording (GX80 memory mode 0x18; GX9: mode word still 0x04f40194 / movie 0x05000194 …) …` | E1/E4 |
| 8 | `src/usbcam.c:27` | `b24 (owner's snapshots): …` | `b24 (owner's GX80 snapshots): …` | 该段是 GX80 取证，标注来源避免被当成 GX9 事实 |
| 9 | `src/usbcam.h:270` | `R1 work area, free in memory mode 0x18 only (system-api §2.4)` | `… free only in shooting-mode live view, not recording (GX80 memory mode 0x18; GX9 mode word -> p_arena_free())` | 同上 |

注：§2 的注释 #5 是 `fw.c:287` 的行尾注释，已随第 1 行一起替换（补丁里没有单独的一行）。

### 3.1 为什么不写成 `== 0x05000194`（题面示例）

`0x05000194` 只是**录像档**。GX80 的单个 `0x18` 同时覆盖拍照与录像（E4），NOVA 的启动门与网页摄像头
在拍照档也必须成立；若只认录像值，把拨盘放在拍照档就永远起不来。因此正确判断是**集合**：

```c
取景(live view)  <=>  w == 0x04f40194 (拍照)  ||  w == 0x05000194 (录像)
回放(playback)   <=>  w == 0x05550194          -> 不算取景
其他任何值                                     -> 不算取景（fail-closed）
```

### 3.2 "是否录像"不是这个字能回答的

`0x634fcd4` 回答的是**取景/回放**，不是**是否正在录制**。正在录制由
`st_recording()`（`gx80_state.h:115`，`S2+0x3d1` / `S2+0x8f7`）回答，NOVA 已有 `p_recording()`。
`p_arena_free()` 的语义正是两者的**与**，所以补丁保留 `&& !st_recording()`。

---

## 4. 补丁与验证

### 4.1 补丁

```
port/gx9/patches/memmode_gx9.patch          8,643 B   sha256 62f3e665f7d1d9fdc0aa8b332148492fa0c5cd6c718e6c57c1bf75453489aae6
  src/fw.c       3 hunks  +9 -3
  src/usbcam.c   2 hunks  +4 -3
  src/usbcam.h   1 hunk   +4 -2
  sdk/gx80.h     1 hunk   +6 -1
  路径：a/src/fw.c  b/src/fw.c …（tree 相对，-p1）
```

应用方式（补丁头里也写了）：

```bash
rm -rf build/gx9/tree_memmode && cp -r build/gx9/tree build/gx9/tree_memmode
cd build/gx9/tree_memmode && patch -p1 < ../../../port/gx9/patches/memmode_gx9.patch
```

`build/gx9/tree_memmode/` 就是这个结果；**主树 `build/gx9/tree/` 与 `repo/` 没动**
（复核：`build/gx9/tree/src/fw.c:287,440` 仍是原文，`tree/sdk/gx80.h` 仍是 1 条 `#error`）。

### 4.2 应用校验（见 `build/gx9/tree_memmode/verify/apply-check.txt`）

在 `build/gx9/tree` 的**全新副本**上 `patch -p1 --dry-run` → `rc=0`，正式 `patch -p1` → `rc=0`；
四个文件与 `tree_memmode` 的 sha256 逐一 `MATCH`（含 `sdk/gx80.h` 的 CRLF 保持，72 行不变）。

### 4.3 编译（clang 23.1.7，`tools/llvm`，与 `build.sh` 同一组 flags）

| 文件 | 命令要点 | 结果 |
|---|---|---|
| `src/usbcam.c` | `-O2`、`-Oz` | `rc=0`，无新警告 |
| `src/fw.c` | `-O2` | `rc=0`（仅剩 `unhook.h:33` 与 `lease_n` 两条**既有**警告） |
| `src/fw.c` | `-O2 -DNOVA_PAYLOAD` | `rc=0` |
| 全量 `build.sh 0x00a13000` | release + test | `rc=0`，`error:` 计数 **0**；`release: 601804 B NOVA.BIN, 603116 B payload` / `test: 606932 B NOVA.BIN, 608244 B payload` |

> 说明：`sdk/gx80.h:48` 还有一条**与本题无关**的 `#error "gx9 unresolved: touch_scan"`（另一个待办，
> `reports/STATUS-2026-12-05.md` 已登记）。它的存在会让任何 include 该头的文件无法编译，
> 因此全量编译是在 `tree_memmode` 内的一次性副本里把**仅这一行**屏蔽后跑的（该副本已删除，日志保留在
> `build/gx9/tree_memmode/verify/build-full.log`）。除 `touch_scan` 外没有屏蔽任何东西；
> `memmode_word` 的 `#error` 是被补丁真正解析掉的，不是屏蔽。

### 4.4 目标码复核（`verify/objdump-p_arena_free.txt`）

`memmode_live()` 被内联进 `p_arena_free`，编译结果就是补丁想要的语义：

```
p_arena_free:
  movw r0, #0xfcd4 ; movt r0, #0x634   ; r0 = 0x0634fcd4
  ldr  r0, [r0]                        ; w = p_peek32(0x0634fcd4)
  movw r1, #0x194  ; movt r1, #0x500   ; 0x05000194 (录像)
  cmp  r0, r1
  ittt ne
  movwne r1, #0x194 ; movtne r1, #0x4f4 ; 0x04f40194 (拍照)
  cmpne r0, r1
  bne  fail                            ; 其他值 -> 0（fail-closed）
  ...                                  ; 然后才读 st_recording()（0x1f5d499 / 0x1f5d9bf）
```

同时确认：GX80 的 `0x3c5b1f4` 已从 `fw.c` / `usbcam.h` 的代码里消失；`grep` 只剩注释里的历史说明。

---

## 5. 待真机 / 风险（每条都写清"没证据"的部分）

| id | 事项 | 现状 | 风险与处置 |
|---|---|---|---|
| R1 | 其他拨盘档位（P/A/S/M、iA、4K Photo、Custom…）的 `0x634fcd6` 取值未取样 | **待真机**。只测了"拍照档 / 录像档 / 回放"三态 | 若高半字按档位细分，补丁会 **fail-closed**（NOVA 不启动 / 网摄像头拒绝），**不会写错内存**。放开前必须逐档取样 |
| R2 | 低半字 `0x0194` 是配置记录拷贝（E2），改画质/录像格式等设置是否改变未测 | 206/206 恒定，但样本只覆盖拨盘切换 | 若它随设置变化，整字比对会误判"非取景"。更稳的备选是只比高半字 `0x634fcd6`（`0x04f4/0x0500/0x0555`）——同样要真机确认后再改，本补丁未采用 |
| R3 | `fw_ready()` 的另一半 `st_ui_app()`、`p_arena_free()` 的 `st_recording()` 仍是 GX80 地址 | `gx80_state.h` 整份未移植（`GX9_UNRESOLVED.tsv` 里是 L2 REFUSE） | memmode 修好 **不等于**启动门正确；这是比 memmode 更大的缺口，需另一条线映射 `ST_S2`/`ST_UI` |
| R4 | `p_arena_free()` 背后的 R1 工作区 `0x0c000000` 是 GX80 内存布局 | `usbcam.h:30` 的假设未在 GX9 验证 | GX9 内存表不同（`reports/gx9-memory-map.md`），网页摄像头的 NV16 ring 仍是 GX80 假设 |
| R5 | 模式字经 MMU/缓存别名读取在**NOVA 运行时**是否一致 | 只在 service 模式下经调试口读过 | 与所有 RAM 字面量共性问题；建议首次上机时同时打印 `p_peek32(0x0634fcd4)` 与拨盘状态 |
| R6 | `0x40ae800` 写模式记录的触发时机 | 反汇编确认它是"整块拷贝设置记录再更新模式记录" | 未做运行时断点；若它只在进菜单时刷新，取景/回放的即时切换是否立刻反映到该字，待真机确认（fast1/fast2 的跳变点与操作时刻吻合，倾向于是即时的） |

---

## 6. 问题 5：`memmode_word` 该不该在 GX9 上存在

### 6.1 先纠正一个前提：它从来不是 SDK 符号

`repo/developer/sdk/gx80.h` 里 **没有** `memmode_word`（已 grep 全文件）。这个名字是
`port/gx9/gen_sdk_gx9.py:110` 的 `EXTRA` 条目：

```python
dict(name="memmode_word", kind="data", addr=0x3C5B1F4, ret="u32", args="memmode_word_addr",
     ref="src/fw.c:287", note="current memory-mode word (0x18 = live view); NOT an entry point"),
```

它的唯一用途是：当 `0x3C5B1F4` 在 addrmap 里是 REFUSE 时，给生成的头文件**追加一条**
`#error "gx9 unresolved: memmode_word …"`，逼着移植者处理这个字面量。NOVA 源码里**没有任何地方**引用
`memmode_word` 这个名字（`fw.c` 是直接写 `p_peek32(0x03c5b1f4)`）。

**结论**：作为"符号"不必也不应存在；作为"fail-closed 标记"，一旦地址与语义有真机证据，就应该按项目规则
**升级为解析条目**——本补丁做的正是这件事（`memmode_word_addr` + 三态常量）。

### 6.2 有没有 GX9 的等价函数可调？

**没有找到**，四条独立检查都指向"只能读 RAM"：

1. **结构同形 getter 被真机否掉**：`0x40324c8`（与 GX80 `0x92a360` 逐指令同形）读 `0x634fc9c`，
   而它在 206 个真机快照里恒为 `0`（E3）。若改调它，NOVA 永远判定"非取景"。
2. **没有代码直接构造模式字地址**：全 image 扫 `movw/movt` 对 `0x634fcd4`/`0x634fcb8` 的组合 = 0 处；
   字节级也找不到 `0x634fcd4` 字面量。访问该结构只有通过 `0x634fcb8` 的基址 + 偏移。
3. **偏移访问只有写者**：`0x634fcb8` 这个字面量在 program 里出现 348 次（共 1147 条 PC 相对载入）；对它们做
   "载入后 40 条指令内访问 `+0x18/+0x1a/+0x1c/+0x1e/+0x20`"的扫描，命中 5 条，**全部在 `0x040ae800`
   这一个写函数里**（E2）。没找到读 `+0x1c/+0x1e` 的 getter。
4. 附带：全 image 有 34 处 `movs r0,#0x18`；对"前 12 字节内有 `bl`、后 10 字节内有返回"的 3 处候选
   （`0x4228b3c`、`0x4228bbe` 是除法常量，`0x42c16b6` 是普通分支）逐一看了上下文，**没有一处**是
   GX80 `memmode_get` 那种 `bl pred; cbz; movs r0,#0x18; pop` 形状。也就是说 GX9 连"返回 0x18 的
   等价函数"都没有。

而且读 RAM 正是**固件自己的做法**：`0x040ae800` 把设置记录整块拷进 `0x634fcb8` 结构，
模式就落在那两个半字里；没有任何访问器封装。以上 E0–E4 的每一条都可用
`build/gx9/tree_memmode/verify/disasm-evidence.py`（及 `--fields`）从原始镜像复算。

### 6.3 建议

| 建议 | 说明 |
|---|---|
| **不要**新增/保留 `memmode_word` 这个符号名 | 它不是 NOVA 或 SDK 的既有符号；留着只会让人以为 GX9 有个"内存模式字"可以照搬 |
| **保留**"地址 + 三态 + 谓词"这套契约 | `memmode_word_addr = 0x0634fcd4`、`MEMMODE_GX9_PHOTO/VIDEO/PLAYBACK`、`memmode_live()`（补丁已给）。这是目前唯一有真机证据的形态 |
| **不要**把"是否录像"塞进 memmode | 模式字只回答取景/回放；"是否在录"用 `st_recording()`/`p_recording()`。两者职责分开，`p_arena_free = memmode_live() && !st_recording()` |
| 将来若找到 GX9 的访问函数再切换 | 切换条件：函数返回值在拍照/录像/回放三态下有真机读数，且与 `0x634fcd4` 一致。目前没有候选 |
| 下一次真机实验的最小设计 | ① 逐个拨盘档位各停 10 s；② 在拍照档改一次画质、在录像档改一次录像格式；③ 每轮读 `0x634fc00`/`0x3eaf000` 两块、<1 s/轮。用来消掉 R1/R2 |

---

## 7. 下游要同步的地方（本补丁没动，但不同步会回退）

1. **`port/gx9/gen_sdk_gx9.py`（最关键）**：`sdk/gx80.h` 是生成物，下次 `build-tree.sh` 会重建。
   需要把 `EXTRA` 里的 `memmode_word` 改成显式映射，并在 `emit_strict` 的 `kind=="data"` 分支里
   额外输出三态宏；否则 `#error` 会回来。建议的最小改法：
   ```python
   # EXTRA entry
   dict(name="memmode_word", kind="data", addr=0x3C5B1F4, ret="u32", args="memmode_word_addr",
        gx9=0x634FCD4, via="on-camera mode diff", evidence="out/mode_state.tsv",
        ref="src/fw.c:287", note="GX9 three-state mode word (replay/photo/movie)"),
   # main(): 在 results[e["name"]] = resolve_entry(...) 之后
   if e.get("gx9") is not None:
       r.update(gx9=e["gx9"], via=e["via"], evidence=e["evidence"], reason="")
       r["validation"] = val.check(e["gx9"])
   # emit_strict(): kind=="data" and e["name"]=="memmode_word" 追加
   #   #define MEMMODE_GX9_PLAYBACK 0x05550194u / PHOTO 0x04f40194u / VIDEO 0x05000194u
   ```
2. **`repo/developer/src`**：同样的 4 文件改动要落到真正的源码仓（本轮按铁律只改 `build/gx9/tree_memmode`）。
   落地后源码里不再有 `0x03c5b1f4` 字面量，`port/gx9/rewrite_gx9.py` 的 REFUSE 记录自然消失。
3. **`port/gx9/rewrite_gx9.py` / `check_literals.py`**：`0x0634fcd4` 不在"v1.3 地址宇宙"里，
   不会触发字面量门禁；如果希望它也被门禁看住，需要把 `memmode_word_addr` 加进 NONADDR 白名单或
   地址目录（否则它只是一段被文档解释的裸地址）。
4. **GX80 模拟器夹具**（`emu.py:59`、`test/boot/emu_boot.py:29`、`emu_cfgrt.py:26`、`emu_fsgate.py:20`、
   `emu_warm.py:88`）：它们写的是 GX80 地址 `0x03c5b1f4 = 0x18`，对 GX80 模拟器仍然正确，**本轮不动**。
   等 GX9 模拟器/模拟 RAM 起来时，要改成写 `0x0634fcd4 = 0x04f40194`（或 `0x05000194`）——**待办**。
5. **文档**：`repo/developer/docs/ENGINEERING-NOTES.md:40,244,271,284` 仍写 "memory mode 0x18"，
   属 GX80 设计说明；GX9 分支需要一句 cross-reference（本轮未改，避免超出补丁范围）。

---

## 8. 复现命令

```bash
cd nova-gx9
# 1) 证据复算（脚本从 nova-gx9 根目录跑，读 out/ram_snap/）
python build/gx9/tree_memmode/verify/evidence-mode-state.py
# 2) 打补丁
rm -rf build/gx9/tree_memmode && cp -r build/gx9/tree build/gx9/tree_memmode
cd build/gx9/tree_memmode && patch -p1 < ../../../port/gx9/patches/memmode_gx9.patch
# 3) 编译（tools/llvm；CF 见 build.sh:43）
. ../../tools/env.sh
clang --target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft -O2 -ffreestanding \
      -fno-builtin -nostdlib -fno-unwind-tables -fno-asynchronous-unwind-tables -fno-pic \
      -mno-unaligned-access -ffunction-sections -fdata-sections -Isdk -Isrc -Wall \
      -Wno-misleading-indentation -Wno-parentheses -Wno-unused-function -DNOVA_FW=12 \
      -c src/usbcam.c -o /tmp/usbcam.o                                   # rc=0
clang ... -c src/fw.c -o /tmp/fw.o                                       # 需先屏蔽无关的 touch_scan #error
# 4) 目标码确认
llvm-objdump -d --no-show-raw-insn /tmp/fw.o | sed -n '/<p_arena_free>:/,/^$/p'
```

## 9. 附件

| 文件 | 内容 |
|---|---|
| `build/gx9/tree_memmode/verify/disasm-evidence.py` / `.txt` | E0/E2/E3/E4 的反汇编复算（GX80 memmode_get、GX9 getter、GX9 写者、movw/movt 全扫） |
| `build/gx9/tree_memmode/verify/disasm-fields.txt` | `--fields`：`0x634fcb8` 的 348 个池 / 1147 条载入 / 5 条字段访问（全在 `0x040ae824`） |
| `build/gx9/tree_memmode/verify/evidence-mode-state.py` / `.txt` | 206 快照复算脚本与输出：三态/半字/`0x634fc9c` + fast4 块内 0x18 字节检验 |
| `build/gx9/tree_memmode/verify/apply-check.txt` | 全新副本上的 dry-run / apply / sha256 校验 |
| `build/gx9/tree_memmode/verify/build-full.log` | release+test 全量构建日志（唯一屏蔽项 touch_scan） |
| `build/gx9/tree_memmode/verify/objdump-p_arena_free.txt` | `p_arena_free` 目标码 |
| `out/mode_state.tsv`、`out/ram_snap/fast{1,2,3,4}/` | 原始真机数据（只读引用） |
