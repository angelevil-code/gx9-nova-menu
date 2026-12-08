# fwdisp GX9 接线 + TCB 常量（NOVA-GX9）

> 任务：解决 `reports/tree-integrate.md` §8.1/§8.2 留下的两处"GX9 上装上也跑不起来"的卡点。
> 日期：2026-12-06 · 执行人：fwdisp-gx9 · 验证树：`build/gx9/tree_disp/`（`build/gx9/tree` 的副本）
> 只读输入：`repo/developer/src/{fwdisp.c,fwid.h,unhook.h,fw.c}`、`out/gx9_memplan.json`、
> `out/equivalents.json`、`out/gx9_dec/03_program.bin`、`out/gx80_dec/03_program.bin`、
> `reports/{loader-hook,loader-stub,ram-accessor,ram-accessor-v2}.md`、`port/gx9/{loader_gx9.S,sdk/gx9.h}`。
> 写出：`port/gx9/patches/32-fwdisp-gx9.patch`、`port/gx9/patches/33-tcb-gx9.patch`、本文件；
> 中间证据在 `build/gx9/tree_disp/.patchgen/`。`repo/` 与主树 `build/gx9/tree` **零改动**（见 §7.5）。

---

## 0. 一页纸

| 问题 | 结论 |
|---|---|
| fwdisp 是否接上 GX9 | **是（源码级）**：`fw=15` 分支、GX9 文件 API、GX9 载荷基址/入口/stub 位置全部接好；`-DNOVA_FW=12` 仍编 GX80 原路径。出卡还差 `fwdisp.ld` 的 3 处链接几何（§5.6，未放进补丁：本任务补丁只碰 `src/`） |
| 分发 stub 放哪 | **`0x00B1EF00`**（memplan `layout.stub`）。**不是** loader 槽 `0x03E9F000`——那个槽里的 288 B loader 正在执行、返回路径也在槽内（§2.3） |
| TCB 常量定了几个 | **5 个全定**（base / stride / max id / magic / task 偏移），其中 base、max id 有静态强证据；**0 个靠猜** |
| 编译 | `./build.sh 0x00a13000`：**0 error**，10 warning（全是上游既有 `unused-but-set`），release `NOVA.BIN` **602,364 B**、`_end 0x00B07BAC` |
| 新补丁只改该改的 | `tree` vs `tree_disp` 的 `src/` 84 个文件里只有 3 个不同：`fwdisp.c`、`fw.c`、`unhook.h`，与两个补丁的 `+++` 列表逐一对上（§7.4） |
| 还要真机的是什么 | ① `0x061FDC00` 在**运行时**是否就是 TCB 数组基址（有没有 boot 期重定位）；② 任务上限是否 237；③ 卡名 `GX9LDR.BIN`（loader 侧）与 `NOVA15.BIN`（我们的约定）；④ `fw.c` 里 `0x01FC88BC`（K_DISP）与 `0x3F140`（mailbox）仍是 GX80 地址（§6） |

---

## 1. 源码事实：fwdisp 为什么拒绝 fw=15，STUB_AT 是干什么的

`repo/developer/src/fwdisp.c`（88 行，版本无关的卡分发器）：

| 行 | 代码 | 语义 |
|---|---|---|
| 25-26 | `#define STUB_AT 0x0090ff00u` … `PAR_OFF 0xc0u` | 分发 stub 的落点；参数块在 `+0xc0` |
| 67-70 | `int fw = fwid_detect(); if (fw != 12 && fw != 13) return -199;` | **硬编码只认 GX80 v1.2/v1.3**；`fwid_detect()` 在 GX9 树里已经返回 15（补丁 30），于是第一个判断就退出，卡上什么都读不到 |
| 71-76 | `if (uh_run(fw) < 0) return 1;` + b18 注释 | 暖启动回滚：先恢复上一份 NOVA 的 hook |
| 77 | `const u32 *fs = fw == 12 ? FWID_FS_V12 : FWID_FS_V13;` | 只准备了两套 GX80 文件 API |
| 78-80 | `n = stub_end - stub_start; d = STUB_AT; 逐字节拷` | 把 176 B 的**位置无关** stub 拷到 `STUB_AT` |
| 81-85 | `p->fs_open/read/close = fs[i]|1; p->dst=0x800000; p->entry=0x800009; p->magic='GXLD'; p->path="a:\\NOVA12/13.BIN"` | 参数块；`\|1` = Thumb 位 |
| 86-87 | `cache_sync(...); return ((int(*)(disp_par*))(STUB_AT|1))(p);` | 清 D-cache/I-cache 后以参数块调用 stub |
| 30-61 | `fwdisp_stub`（naked asm） | `fs_open(path,2,0)` → 循环 `fs_read`（每块 ≤256 KiB，总 ≤1 MiB）→ `fs_close` → 校验 `[dst]=='GXLD'` → DCCMVAU 清到 PoU + ICIALLUIS/BPIALLIS → `entry(arg)`；错误码 `-200/-202/-203` |

**STUB_AT 为什么必须存在、且不能等于载荷地址**：分发器自己就住在载荷基址（GX80 `0x800000`）。
它要做的事是"把真正的 NOVA 文件读到自己的地址上"，一旦开始拷，`fwdisp_entry` 自己的代码就会被覆盖。
所以先把自己 176 B 的 `fwdisp_stub` + 48 B 的 `disp_par` 挪到**载荷窗口之外**的一块空闲 RAM，再从那里读文件、跳载荷。
GX80 选的是 `0x90FF00`（journal `0x90A800..0x90FF00` 之上、PC 工具窗口 `0x910000` 之下）。

---

## 2. GX9 的接线

### 2.1 GX9 的卡启动链（已有证据，本任务只接线）

```
安装器 hook  0x0407D030: bl 0x03E9F000        reports/loader-hook.md §2.2（~0.9）
loader stub  0x03E9F000..0x03E9F120 (288 B)   port/gx9/loader_gx9.S；57 项检查 reports/loader-stub.md
  loader_status 0x03E9F100
  开 a:\GX9LDR.BIN → 读 1 MiB 到 0x00A13000 → 校验 'GXLD' → 清 cache → blx 0x00A13009
         │
         ▼
  0x00A13000  本任务的"卡分发器"（GX9 版 fwdisp，GXLD 头 8 B + 代码，入口 +9）
         │  ① fwid_detect()==15   ② uh_run(15)   ③ 拷 stub 到 0x00B1EF00
         ▼
  0x00B1EF00  分发 stub（176 B）+ 参数 0xB1EFC0     memplan layout.stub
         │  开 a:\NOVA15.BIN → 读 1 MiB 到 0x00A13000 → 清 cache → blx 0x00A13009
         ▼
  0x00A13000  NOVA payload（out/GX80LDR_nova.BIN，603,764 B）→ nova_entry
```

### 2.2 补丁里的 GX9 常量

| 常量 | 值 | 出处 |
|---|---|---|
| `STUB_AT` | `0x00B1EF00` | `out/gx9_memplan.json` `layout.stub`；journal 是 `0x00B1D800..0x00B1EF00`，slot_end `0x00B33000`，NOVA `_end 0x00B07BAC` |
| 载荷基址 `GX9_PAYLOAD_BASE` | `0x00A13000` | memplan `layout.payload_base`；就是 loader stub 读文件的目标 |
| 载荷入口 `GX9_PAYLOAD_ENTRY` | `0x00A13009` | GXLD 头 8 B，`fwdisp_entry`/`nova_entry` 在 `+8`，Thumb 位 → `+9`；`loader_gx9.S` 的 `add.w r1,r6,#9` |
| 卡文件名 `GX9_PAYLOAD_PATH` | `a:\NOVA15.BIN` | **我们的约定**（GX80 是 NOVA12/NOVA13）；没有任何固件证据规定这个名字 |
| 文件 API `FWID_FS_GX9` | open `0x04209A2C` / read `0x04209BEA` / close `0x04209BDC` | `port/gx9/sdk/gx9.h`；`out/equivalents.json`（read 精确 62 B、close 精确 14 B、open 0.867 结构匹配）；`loader_gx9.S` 用同一组 |
| loader 槽 / loader_status | `0x03E9F000` / `0x03E9F100` | `reports/loader-hook.md` §2.3、`reports/loader-stub.md` §1；**只记录 + 断言，不当 stub 用** |

选择开关：`#if NOVA_FW == FWID_GX9_ID`（`FWID_GX9_ID=15` 由补丁 30 定义，GX9 树 `FWID_MODEL` 默认 15）。
GX80 树（`-DFWID_MODEL=12/13`）编出来还是原来的 `0x90FF00 / 0x800000 / FWID_FS_V12/V13` 路径。

### 2.3 为什么不把分发 stub 放进 loader 槽 `0x03E9F000`

这是本任务唯一一处**刻意偏离字面要求**的地方，理由是可执行性：

1. `0x03E9F000..0x03E9F120` 已经是安装器写进去的 **288 B loader**（`port/gx9/loader_gx9.S`），
   而分发器正是被它 `blx r1` 调起来的——**调用时 loader 还在执行**。
2. loader 在 `blx 0x00A13009` 之后还要跑：`0x03E9F056 str r0,[r4,#8]`、`0x03E9F058 add sp,#0x20`、
   `0x03E9F05A pop.w {r0-r6,lr}`、`0x03E9F05E ldr.w pc,<pool>`，字面量池 `0x03E9F064..0x03E9F097`
   （逐条见 `reports/loader-stub.md` §2）。
3. 分发 stub 是 176 B + 参数 48 B = `0x00..0xF0`，若写到 `0x03E9F000` 就**盖掉第 2 步的整个尾声**；
   载荷一返回，loader 就跳到被覆盖的字节上。换句话说：`dst` 是 `0xA13000`，而 loader 槽在 `0x3E9F000`，
   两者不重叠——但 **stub 的执行者（loader）住在里面**，这才是不能放的原因。
4. memplan 早就为分发 stub 留了 `0x00B1EF00`（`nova_gx9.ld` 注释、`out/gx9_memplan.json` `layout.stub`），
   它在载荷 1 MiB 读窗口 `0xA13000..0xB13000` 之外，也在 NOVA `_end` 之上。

补丁用三条 `_Static_assert` 把这件事钉死（`src/fwdisp.c` 57-62 行，补丁后行号）：

```c
_Static_assert(STUB_AT + PAR_OFF + 0x30u <= GX9_SLOT_END, ...);              /* 0xB1F000 <= 0xB33000 */
_Static_assert(STUB_AT >= GX9_PAYLOAD_BASE + 0x100000u, ...);                /* 0xB1EF00 >= 0xB13000 */
_Static_assert(STUB_AT + 0x100u <= GX9_LOADER_SLOT || STUB_AT >= GX9_LOADER_SLOT + 0x120u, ...);
```

如果以后真要把 loader 与分发器合并（分发 stub 取代 loader 槽），那要改的是 loader 的设计（参数得预烧进槽里，
`fwdisp_entry` 的"运行时写参数"就不再成立），不是改这个常量——本报告不把那条路当默认。

### 2.4 fw=15 分支的逻辑（补丁后 `fwdisp_entry`）

```
fw = fwid_detect()                          // GX9: 读 0x03F60030 / 0x0402842A / 0x041431B8 / 0x0425DDE0
if (fw != 15) return -199;                  // 未知固件：什么都不做（fail-closed）
if (uh_run(15) < 0) return 1;               // journal 里的 NOVA 任务还活着：不重装（卡重插/热插）
fs = FWID_FS_GX9; dst = 0xA13000; ent = 0xA13009; name = "a:\NOVA15.BIN";
copy 176 B stub -> 0xB1EF00; par @ 0xB1EFC0 = {fs_open|1, fs_read|1, fs_close|1, dst, 1 MiB,
                                                ent, arg(=loader_status 0x03E9F100), 'GXLD', name}
cache_sync(0xB1EF00, 0xF0);  return ((int(*)(disp_par*))(0xB1EF00|1))(par);
```

`uh_run(15)` 走补丁 31 的 GX9 分支（`UNHOOK_GX9_TAB`、16 站点）；其 `fw != FWID_GX9_ID` 守卫在 15 上放行。

---

## 3. TCB 常量

### 3.1 两处代码要 TCB 干什么

- `fw.c task_alive()`（源 `fw.c:572-577`）：卡重插时 loader 会把文件再拷一遍到 NOVA 的基址；如果上次的 NOVA 任务还活着，
  `nova_entry` 必须立刻返回（`return 1`），不能重新初始化 `.data/.bss`。判断方法就是"按 `task_id` 找到 TCB，
  看 `[TCB+0]=='THRD'` 且 `[TCB+0xD8]` 是本进程的 `nova_task`/`nova_inert_task`"。
- `unhook.h uh_journal_alive()`：暖启动时 journal 里记着"上一份 NOVA 的 TCB 地址 + 入口"；若这个任务还活着，
  `uh_run()` 返回 -1，**一个站点都不回滚**（否则会把正在跑的 NOVA 的 hook 撤掉）。

两者原来是 GX80 常量：`0x01D004B4 + (id-1)*0x144`、`id ≤ 219`、窗口 `0x01C00000..0x02000000`、
magic `0x54485244`、入口 `+0xD8`。GX9 上一旦指针落错，这层保护就是"静默失效"：读到的不是 TCB，magic 对不上 → 返回 0 →
于是**误判"旧 NOVA 已死"**，照常回滚/重装，可能把还活着的任务撤掉。

### 3.2 证据链（全部可复跑：`build/gx9/tree_disp/.patchgen/tcb_evidence.py`）

GX9 明文 `out/gx9_dec/03_program.bin`，链接基址 `0x03E80000`（GX80：`0x00020000`）。

**① 内核自己的两个全局 = TCB 数组基址 + 数组尾指针**

| | GX80 | GX9 |
|---|---|---|
| acre_tsk 里的 `iVar3 = DAT_x + id*0x144` | `DAT_0002DAB8` | `DAT_03FC2BE4` |
| 该全局在镜像里的初值 | **`0x01D004B4`** | **`0x061FDC00`** |
| 访问函数（Ghidra） | `FUN_0002d8f8`（232 B） | `FUN_03fc2a24`（232 B，逐指令同构） |
| 相邻全局（下游指针数组基址） | `DAT_0002DAC4 = 0x01D119E0` | `DAT_03FC2BF0 = 0x062107F4` |
| `(end-base)/0x144` | `0x1152C/0x144 = 219` | `0x12BF4/0x144 = 237` |

GX80 这一列给出的 **219** 正是 `fw.c` 里硬编码的上限——两个独立来源互相印证了"这个全局就是 TCB 数组基址、
相邻全局就是数组尾指针"的读法。GX9 用同一读法得到 base `0x061FDC00`、上限 237。
GX80 的 `0x01D119E0 = 0x01D004B4 + 219*0x144` 与 GX9 的 `0x062107F4 = 0x061FDC00 + 237*0x144` 都**整除**，不是巧合。

**② TCB 布局：`0x144` / `'THRD'@+0` / 入口`+0xD8`**

- `acre_tsk` 的寻址（两个镜像逐字节相同）：`add.w r0,r0,r7,lsl #4` → `add.w r0,r0,r7,lsl #6` →
  `add.w r4,r1,r0,lsl #2` → `sub.w r4,r4,#0x144`，即 `TCB(id) = base + (id + id<<4 + id<<6)<<2 - 0x144 = base + (id-1)*0x144`。
- 字段拷贝（同构）：`str r0,[r4,#0xd0]!`（tskatr）→ `+4` exinf → **`+8` task** → `+0xC` itskpri → `+0x10` stksz → `+0x14` stk。
  `r4` 基址是 `block+0xD0`，所以 `+8` 落在 **`block+0xD8`**；`T_CTSK`（`sdk/gx80.h:22`）= `{tskatr,exinf,task,itskpri,stksz,stk}`，
  `param_2[8]` 就是 `task`。GX9 `0x03FC2A52..0x03FC2A6E` 与 GX80 `0x0002D926..0x0002D942` 逐条一致。
- magic：TCB 写函数 GX9 `0x03FA3158`（GX80 孪体 `0x0003170C`）里
  `0x03FA31D0 ldr r0,[pc,#0x7c]` → `0x03FA3250`（`0x54485244`）→ `0x03FA31D2 str r0,[r4]`，即 **`[TCB+0]='THRD'`**。
  GX80 侧 `0x00031784 ldr r0,[pc,#0x7c]` → `0x00031804` → `0x00031786 str r0,[r4]`，同一形态。

**③ 佐证**

- `reports/ram-accessor.md` 用"同一访问函数内的有效地址对齐"独立推出 `0x1d004b4 → 0x61fdc00`（当时只是 candidate）；
  本报告从镜像初值得到同一个数，两条通道不共享假设。
- GX9 镜像里有 **357 个** 32 位字落在 `0x061F0000..0x06250000`（`.patchgen/tcb_evidence.log` 第 70 行），
  说明这是内核重度使用的 RAM 区，不是孤立常量。
- 独立映射的 `0x1FC88BC → 0x621933C`（`reports/ram-accessor-v2.md` §4，candidate）也落在同一片 RAM，互相不矛盾。

### 3.3 补丁装的常量

`src/unhook.h`（补丁 33，插在 `uh_target()` 与 `uh_journal_valid()` 之间，模型选择）：

```c
#if NOVA_FW == FWID_GX9_ID
#define TCB_BASE   0x061fdc00u
#define TCB_MAX    237u
#else
#define TCB_BASE   0x01d004b4u
#define TCB_MAX    219u
#endif
#define TCB_STRIDE 0x144u
#define TCB_MAGIC  0x54485244u            /* 'THRD' at TCB+0 */
#define TCB_TASK   0xd8u                  /* task entry address inside the TCB */
#define TCB_OF(id) (TCB_BASE + ((id) - 1u) * TCB_STRIDE)
```

三处消费者：

| 位置 | 原来 | 现在 |
|---|---|---|
| `fw.c:586-591 task_alive` | `0x01d004b4 + (id-1)*0x144`、`id-1>=219`、`0x54485244`、`0xd8/4` | `TCB_OF()`、`TCB_MAX`、`TCB_MAGIC`、`TCB_TASK/4` |
| `fw.c:625-627 nova_entry`（建 journal） | `id<=219`、`j->tcb = 0x01d004b4 + …` | `(u32)id <= TCB_MAX`、`j->tcb = TCB_OF(id)` |
| `unhook.h:142-150 uh_journal_alive` | 窗口 `0x01c00000..0x02000000`、magic、`0xd8/4` | `t ∈ [TCB_BASE, TCB_BASE+TCB_MAX*0x144)`、`t%0x144==0`、`t&3==0`，再查 magic + task_fn |

窗口测试比原来**更严**：GX80 的真实 TCB（`0x01D004B4 + k*0x144`，k=0..218）全部落在旧窗口
`0x01C00000..0x02000000` 内、且步长对齐，所以一个都不会被误拒；反过来，旧窗口里那些"4 字节对齐但不是 TCB"
的地址，现在会被 `t%0x144` 直接挡掉，不再被解引用。

### 3.4 置信度

| 常量 | 值 | 等级 | 说明 |
|---|---|---|---|
| 步长 `0x144` | 0x144 | **high** | 两个镜像 `acre_tsk` 逐指令相同，且 GX80 的既有 219 上限与之自洽 |
| magic `'THRD'@+0` | 0x54485244 | **high** | 写函数直接 `str` 到 `[r4]`，GX9/GX80 同构 |
| 入口 `+0xD8` | 0xD8 | **high** | 字段拷贝序列 + `T_CTSK` 定义双向对上 |
| 基址 | 0x061FDC00 | **high（静态）** | 镜像初值 + 数组尾指针整除 + 232 B 孪体 + 独立 RAM 通道；但**没有上机** |
| 任务上限 | 237 | **medium** | 由"尾指针−基址"整除得到；若 GX9 内核把指针数组搬到别处，这个数会变（用错了只会少记账/少认一个 id，不会误判活着） |

### 3.5 必须真机验证的部分（方法已写好，未上机）

1. **基址是否运行时重定位**：开机后（有若干任务在跑时）读 `0x061FDC00` 与 `0x062107F4`。
   - 期望 `[0x061FDC00] == 0x54485244`（第一个 TCB 的 magic），`[0x062107F4]` 落在同一片 RAM 且 `TCB_BASE+237*0x144`。
   - 更硬的取证：在 `acre_tsk` GX9 入口 `0x03FC2A24` 下断点，看 `r1 = [pc,#0x1b4]` 装进来的基址是不是 `0x061FDC00`，
     以及 `r4`（算出的 TCB）在 `str r0,[r4,#0xd8]` 时是否等于 `0x061FDC00+(id-1)*0x144`。
2. **237 是否真是上限**：读 `[0x03FC2BF0]`（应 `0x062107F4`）；`acre_tsk` 传一个 >237 的 id 应返回错误。
3. **GX9 上 NOVA 的 id 会不会超过 219**：如果会，GX80 的旧上限会让 `task_alive`/journal 失效；这也是本补丁把上限改 237 的理由之一。
4. **magic 是否对所有任务都写**（不止 `acre_tsk` 建的）：在 `0x03FA3158` 断点确认 NOVA 的 TCB 也会被写 `'THRD'`。
5. **卡名**：`a:\GX9LDR.BIN` 是 loader 的参数化宏（**无数值证据**，见 `loader_gx9.S` 顶部注释）；
   `a:\NOVA15.BIN` 是我们这边的约定。上机时两者必须和卡上实际文件名一致。

---

## 4. 两个补丁

| 补丁 | 文件 | 内容 | 前置 |
|---|---|---|---|
| `32-fwdisp-gx9.patch` | `src/fwdisp.c`（1 文件，2 hunk） | GX9 几何宏 + 3 条 `_Static_assert` + GX9 文件 API + `fw=15` 分支 + `dst/ent/name` 选择；GX80 路径原样留在 `#else` | 30（`FWID_GX9_ID`） |
| `33-tcb-gx9.patch` | `src/fw.c` + `src/unhook.h`（2 文件，3 hunk） | TCB 几何宏（模型选择）、`task_alive`、journal 的 `tcb`、`uh_journal_alive` 窗口 | 20（`fw.c` 上下文）、31（`unhook.h` 已合并 GX9） |

应用顺序由 `apply_patches.sh` 的文件名排序决定（`20 → 30 → 31 → 32 → 33 → pstyle`），**一次正向应用即可干净落地**：

```
$ sh port/gx9/apply_patches.sh build/gx9/tree_disp
  already  20-memmode-semantics.patch
  already  30-fwid-gx9.patch
  already  31-unhook-gx9.patch
  applied  32-fwdisp-gx9.patch
  applied  33-tcb-gx9.patch
  already  pstyle_romdesc_gx9.patch
apply_patches: 2 applied
```

**幂等性也测了**（第二遍全部 `already`，`0 applied`）。这一点不是自动成立的：`33` 起初把 TCB 块插在
`UH_POSTBOOT` 后面（落在 `31` 的 hunk 上下文里），导致 `31` 的反向探测失败、`apply_patches.sh` 对已打过补丁的树
报 `CONFLICT 31` 退出 3。现在 TCB 块放在 `uh_target()` 与 `uh_journal_valid()` 之间（`31` 的所有 hunk 之外），
第二遍重放是干净的 no-op。

---

## 5. 编译验证

### 5.1 主树（全部 6 个补丁）

```bash
cd nova-gx9 && . tools/env.sh && export FW=12 OPT=-O2
cd build/gx9/tree_disp && ./build.sh 0x00a13000
```

| 项 | 数值 |
|---|---|
| `error:` | **0** |
| `warning:` | **10**（全是上游既有 `unused-but-set-global/variable`：`lease_n`×4、`was_open`×2、`fn_saved_u`×2、`as_any_t`×2；没有一条来自新补丁） |
| release `NOVA.BIN` | **602,364 B** |
| release payload（`GX80LDR_nova.BIN`） | **603,764 B** |
| release `_end` | **`0x00B07BAC`**（payload `_end 0x00B081AC`） |
| test `NOVA.BIN` / payload | **607,484 B / 608,884 B** |
| test `_end` | **`0x00B097AC`**（payload `_end 0x00B09DAC`） |
| 上界 | `0x00B33000`（`nova_gx9.ld` ASSERT，余量 `0x2B454`） |

与 `reports/tree-integrate.md`（同一棵树、无 32/33）对比：`NOVA.BIN` +40 B、payload +40 B、两种 flavour 都是 +40 B，
`_end` 不变（代码段增长被对齐吸收）。40 B 就是 TCB 代码（`TCB_OF` 的 `mla`、更严的窗口判断）的代价。

### 5.2 字面量门禁

```
check_literals: 649 raw v1.2 literal(s) at 533 distinct address(es) remain   ← build/gx9/tree（补丁前）
check_literals: 648 raw v1.2 literal(s) at 533 distinct address(es) remain   ← tree_disp（+32/+33）
check_literals: REFUSED
```

−1 可逐条解释：`fw.c` 删掉 2 处 `0x01d004b4`（改成 `TCB_OF`），`unhook.h` 的 `#else`（GX80 分支）新增 1 处
`0x01d004b4` 宏定义，净 −1。门禁整体仍然 REFUSED 是预期的（树本身是 `NOT_FOR_DEVICE`），本任务不负责清 648 处。

### 5.3 分发器本身（主 build 不编 `fwdisp.c`，单独编）

`build.sh` 只在 `CARD=1` 时编 `fwdisp.c`（还会顺带触发 FW=13 的 mkv13 流程），所以这里用同一组 `CF` 单独编、并用
**GX9 链接基址**的链接脚本链一遍（脚本在 `.patchgen/fwdisp_gx9.ld`，见 §5.6）：

```
clang <build.sh CF> -Oz -c src/fwdisp.c        -> ok, 3824 B .o
ld.lld -T .patchgen/fwdisp_gx9.ld ...          -> ok, 14408 B .elf
llvm-objcopy -O binary                          -> 1292 B（< 2 KiB 的槽预留）
```

`llvm-nm`：`fwdisp_entry @ 0x00A13008`、`fwdisp_stub @ 0x00A130F8`、`fwdisp_stub_end @ 0x00A131A8`（**176 B**）、
`__end @ 0x00A1350C`（`<= 0x00A13800`，链接器 ASSERT 通过）。

二进制常量审计（`.patchgen/fwdisp_gx9.disasm.txt` 全文）：

| 检查项 | 结果 |
|---|---|
| GXLD 头 | `[+0]=0x444C5847`，`[+4]=0x50C`（1292） |
| 入口 | loader 调 `base+9 = 0x00A13009` → `fwdisp_entry` 在 `+8` ✓ |
| `STUB_AT` | 池字 `@0xA130E4 = 0x00B1EF00` ✓ |
| 载荷基址 | 池字 `@0xA130EC = 0x00A13000` ✓ |
| 载荷入口 | `add.w r6,r3,#9` → `0x00A13009` ✓ |
| 文件 API | 池里只有 `0x04209BDD`（`fs_close|1`）；`fs_read|1 = +0xE`（`add.w r7,r5,#0xe`）、`fs_open|1 = -0x1B0`（`sub.w r1,r5,#0x1b0`）——编译器做了常量合并，**三个地址都在**（`0x04209A2D / 0x04209BEB / 0x04209BDD`） |
| 卡名 | `"a:\NOVA15.BIN"`（14 B 含 NUL）在文件偏移 `0x45C` ✓ |
| GX80 常量残留 | `0x0090FF00`、`0x0031777C`、`0x800000` **均 0 命中** ✓ |
| 参数块写入 | `strd` 序列：`p+0x8=fs_close`、`p+0xC=dst`、`p+0x10=max`、`p+0x14=ent`、`p+0x0=fs_open`、`p+0x4=fs_read`、`p+0x18=arg`、`p+0x1C=magic`、`p+0x20..=path` ✓ |
| 调用 | `cache_sync(0xB1EF00, 0xF0)` 后 `r2 = 0xB1EF01; bx r2` ✓ |

### 5.4 同一份源码仍编 GX80 路径（回归）

`clang <CF> -DFWID_MODEL=12 -Oz -c src/fwdisp.c` → ok（走 `#else`，无 GX9 常量）。
`fw.c` 也用 `-DFWID_MODEL=12` 编一遍看汇编：

| 模型 | id 上限 | TCB 基址 |
|---|---|---|
| GX9（默认，`NOVA_FW=15`） | `cmp r0,#236`（id-1 ≤ 236 → id ≤ 237） | `movw r3,#55996; movt r3,#1567` = `0x061FDABC`，`mla …` 后 `ldr [r0,#324]` → `0x061FDC00+(id-1)*0x144` |
| GX80（`-DFWID_MODEL=12`） | `cmp r0,#218`（id ≤ 219） | `movw r3,#880; movt r3,#464` = `0x01D00370`，`ldr [r0,#324]` → `0x01D004B4+(id-1)*0x144` |

magic 比较两边都是 `movw #21060; movt #21576` = `0x54485244`。完整片段：`.patchgen/model_compare.txt`。

### 5.5 源级测试

```
python port/gx9/test_fwid.py    -> RESULT: PASS（GX9 指纹 4/4，任一字翻转即 inert，GX80 不误判）
python port/gx9/test_unhook.py  -> RESULT: PASS（16/16 GX9 原字可从明文重读，宽度一致）
```

### 5.6 出卡还差的一步：`fwdisp.ld` 的链接基址（**未放进补丁**）

补丁按任务约束只碰 `src/`。要真正产出 GX9 分发器，`repo/developer/fwdisp.ld` 还必须从 `0x800000` 改到
`0x00A13000`（3 处：`SECTIONS` 基址、`.hdr` 的长度表达式、2 KiB 的 ASSERT 上界）。已用这个改法链过并通过（§5.3），脚本副本在 `build/gx9/tree_disp/.patchgen/fwdisp_gx9.ld`：

```diff
-SECTIONS { . = 0x800000;
-  .hdr  : { LONG(0x444c5847) LONG(__end - 0x800000) }
+SECTIONS { . = 0x00A13000;
+  .hdr  : { LONG(0x444c5847) LONG(__end - 0x00A13000) }
-  ASSERT(__end <= 0x800800, "dispatcher larger than the 2 KiB reserved at the start of the NOVA payload")
+  ASSERT(__end <= 0x00A13800, "dispatcher larger than the 2 KiB reserved at the start of the GX9 payload")
```
（注释里的 `0x800000` 也顺手改成 `0x00A13000`，不影响功能。）

另外 `build.sh` 的 `CARD=1` 分支仍把产出命名成 `out/card/GX80LDR.BIN` 并去拉 `FW=13` 的 `NOVA12/13.BIN`——
那条路径是 GX80 的，GX9 的卡打包需要单独一步（不在本任务范围）。

---

## 6. 残余：`fw.c` 里还不是 TCB、但同样会挡住 GX9 的两处（本任务未改）

| 位置（补丁后行号） | 代码 | 问题 | 建议 |
|---|---|---|---|
| `fw.c:602` | `if ((*(volatile u32 *)0x01fc88bc) & K_DISP) return -100;` | GX80 的原始键扫描字；GX9 上这个地址的值未知，**若 `K_DISP(0x800)` 恰好为 1，`nova_entry` 直接返回 -100，NOVA 永不启动** | 候选 `0x01FC88BC → 0x621933C`（`reports/ram-accessor-v2.md` §4，candidate，单票、未回读）。要真机读一次再定，不能照搬 |
| `fw.c:616` | `for (q=0x3f140; q<0x3f1c0; q++) *q=0; *(0x3f140)=0x4d4f4f44u;`（standalone payload 的 PC 工具 mailbox） | GX80 的 loader_status 相对位置；GX9 的 loader_status 是 `0x03E9F100`，按同一 `+0x40` 关系应是 `0x03E9F140..0x03E9F1C0` | **不要猜**：这条是 PC 工具约定，GX9 的 PC 工具体系还没建；先明确要不要这条通路 |

这两处不属于"显示/TCB 接线"，也都有独立的证据线（RAM accessor / PC 工具），本轮**没有**顺手改——
改了就等于在没有 RAM 证据的情况下动启动路径。

另外：GX9 分发器是**机型专属**的（只读 GX9 指纹向量）；一张卡不能同时服务 GX80 与 GX9。
GX9 卡 = `GX9LDR.BIN`（本分发器，链在 `0x00A13000`）+ `NOVA15.BIN`。

---

## 7. 证据与文件

### 7.1 产物

| 文件 | 内容 | sha256（前 16） |
|---|---|---|
| `port/gx9/patches/32-fwdisp-gx9.patch` | 8,444 B，1 文件 / 2 hunk | `b4f5bc81c38adaa9` |
| `port/gx9/patches/33-tcb-gx9.patch` | 7,675 B，2 文件 / 3 hunk | `be85f381e87c1283` |
| `reports/fwdisp-gx9.md` | 本报告 | — |

### 7.2 验证树

`build/gx9/tree_disp/`：`build/gx9/tree` 的完整副本（7.1 MB 源码，84 个 `src/` 文件；另有 `out/` 与 `.patchgen/`，共 11 MB），`apply_patches.sh` 全部 6 个补丁落地。
`out/` 保留 release + test 两种 flavour 的 `NOVA.BIN` / payload / `nova.sym` / `nova_payload.sym`。

### 7.3 `.patchgen/`（中间证据，可复跑）

| 文件 | 内容 |
|---|---|
| `gen.py` | 从 `orig/`（补丁前）生成 `new/`（补丁后），每个替换都断言"恰好命中 1 次" |
| `tcb_evidence.py` / `.log` | §3.2 的全部数字与反汇编（两个镜像的全局、魔数、acre_tsk 字段拷贝、237/219 算术、357 指针） |
| `fwdisp_gx9.ld` / `.o` / `.elf` / `.bin` / `.log` | GX9 分发器的链接脚本、对象、ELF、1292 B 镜像、编译日志 |
| `fwdisp_gx9.disasm.txt` / `.nm.txt` | 分发器入口+池的逐条反汇编、符号表 |
| `fw_gx9.s` / `fw_gx80model.s` / `model_compare.txt` | `fw.c` 在 GX9/GX80 两个模型下的 TCB 代码 |
| `hash_compare.log` | `tree` vs `tree_disp` 的 84 个 `src/` 文件哈希比对：只有 3 个不同 |
| `diff_stat.log` | `git diff --stat`：`fw.c 11` / `fwdisp.c 56` / `unhook.h 31` |
| `literals.log` | 648 / 533、REFUSED |
| `.disp_build.log`（在 `tree_disp/` 根） | 完整 release+test 编译日志（0 error / 10 warning） |

### 7.4 "只改该改的文件"的证明

```
tree/src 84 files vs tree_disp/src 84 files：名字集合相同；内容不同 3 个：
  fw.c       d68f420ab6564aeb -> d99c6b3717adbd14
  fwdisp.c   3d6ff09eac42c055 -> b72c6f6d70abfa46
  unhook.h   d44e6f0aa656b509 -> d01560dbba132092
git diff --stat:
  build/gx9/{tree => tree_disp}/src/fw.c       | 11 +++---
  build/gx9/{tree => tree_disp}/src/fwdisp.c   | 56 ++++++++++++++++++--
  build/gx9/{tree => tree_disp}/src/unhook.h   | 31 ++++++++++++--
  3 files changed, 89 insertions(+), 9 deletions(-)
```

与两个补丁的 `+++` 列表**逐一对上**：32 → `fwdisp.c`；33 → `fw.c` + `unhook.h`。
没有第 4 个文件被改（`.orig/.rej` 也已清理）。

### 7.5 铁律核对

- `repo/`：`find repo -newermt "2026-12-06 09:35"` → **0 个文件**。
- 主树 `build/gx9/tree`：同一命令 → **0 个文件**（连 `out/` 都没产生）。
- 本任务只写：`build/gx9/tree_disp/**`、`port/gx9/patches/{32,33}`、`reports/fwdisp-gx9.md`。

---

## 8. 复跑

```bash
cd nova-gx9
. tools/env.sh
export FW=12 OPT=-O2

# 1) 从主树（已含 20/30/31/pstyle）复制一份验证树，重放全部补丁（含新的 32/33）
rm -rf build/gx9/tree_disp && cp -r build/gx9/tree build/gx9/tree_disp
sh port/gx9/apply_patches.sh build/gx9/tree_disp      # 期望：32/33 applied，其余 already

# 2) 编译
cd build/gx9/tree_disp && ./build.sh 0x00a13000
grep -c 'error:' .disp_build.log        # 重新构建时先 ./build.sh 0x00a13000 > .disp_build.log 2>&1；期望 0

# 3) 字面量门禁（预期 REFUSED，648/533）
cd ../.. && PYTHONIOENCODING=utf-8 python port/gx9/check_literals.py --tree build/gx9/tree_disp

# 4) TCB 证据重建（只读明文，输出应与 .patchgen/tcb_evidence.log 逐行一致）
PYTHONIOENCODING=utf-8 python build/gx9/tree_disp/.patchgen/tcb_evidence.py

# 5) 分发器（主 build 不编它）
cd build/gx9/tree_disp
CF="--target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft -O2 -ffreestanding -fno-builtin -nostdlib -fno-unwind-tables -fno-asynchronous-unwind-tables -fno-pic -mno-unaligned-access -ffunction-sections -fdata-sections -Isdk -Isrc -Wall -Wno-misleading-indentation -Wno-parentheses -Wno-unused-function -DNOVA_FW=12"
clang $CF -Oz -c src/fwdisp.c -o .patchgen/fwdisp_gx9.o
ld.lld -T .patchgen/fwdisp_gx9.ld .patchgen/fwdisp_gx9.o -o .patchgen/fwdisp_gx9.elf
llvm-objcopy -O binary .patchgen/fwdisp_gx9.elf .patchgen/fwdisp_gx9.bin   # 1292 B
```
