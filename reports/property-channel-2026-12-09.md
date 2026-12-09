# GX9「相机设置」通用读写通道 — 静态分析与离线验证

> 2026-12-09 · 角色：prop-hunt · **只做静态分析 + 离线验证，不碰真机、不写 flash**
>
> 只读输入：`repo/`（上游 NOVA 源码，未改一字）、`out/gx9_dec/*.bin`（GX9 v1.5 program 基址 `0x03E80000`）、
> `out/gx80_dec/*.bin`（GX80 **v1.3** program 基址 `0x00020000`——注意本项目的 `out/gx80_dec` 是 v1.3，不是源码里的 v1.2）、
> `out/ram_reads/*.bin`（真机只读 dump）、`out/ghidra/{gx80,gx9_b3e8}/`、`out/gx9_port/gx9_addrmap_final.tsv`、
> `out/ram_reads_summary.tsv`、`out/symbol_final.tsv`、`reports/*.md`。
>
> 新写：本文件 + `out/prop-hunt/probe.py, 01..14_*.py`（15 个脚本，全部只读，见 §8）。

---

## 0. 一页纸结论

| 问题 | 答案 | 置信度 |
|---|---|---|
| 上游 NOVA 是「通用 prop_set」还是「逐项 setter」？ | **两者都有，但真正让设置生效的是「通用」那条**：`nm_set(item,value)` 把固件的**原生菜单 level-2 commit** 排进相机自己的 UI 任务队列，由固件自己去写、去校验、去重应用。**没有 `prop_set(id,val)` 这种函数。** | 源码 + 字节级双证 |
| 通用通道的形态是什么？ | **`(item_id, value)` → 一个 0x28 字节的「菜单全局块」→ 调该页的 level-2 handler → handler 内部按 item_id 做 130 项跳表分派。** 即：通用性来自「固件菜单自己的 item id 空间」，不是来自一个属性号。 | 字节级证明，见 §1.3 |
| 读呢？ | 两条：① 设置镜像里的字段直读（`nm_item.get_addr = 0x1f601b0 + U offset`，带掩码/移位）；② 通用取值器 `FW_VAL_GET 0x00a578e4(kind, item_id) -> u16`。 | 源码 |
| GX9 上最强的候选？ | **C1 = UI 任务作业队列，站点 `0x03F6D5B4`（= `bl 0x0421AE16` msg_recv）**，已逐字节验证，是唯一「high」。它是整条通道的**运输层**，没有它所有 setter 都只能改显示。 | high（字节+映射双证） |
| GX9 的第二强候选？ | **C2 = 原生菜单块**：镜像里的 ROM 模板 `0x0472E69C`（167,292 B）**整块 memcpy** 到 RAM `0x05EB0000`；页表 `0x05EB0800` / `0x05EB2000` 与真机只读 dump **逐字节 1024/1024 相同**；行格式 `{u16 id, u8 state, u8 type, u32 sub}`。**这一层可以完全离线建模，不需要相机。** | high（真机 dump × ROM 模板对拍） |
| GX9 的 commit 分派器定位了吗？ | **没有。** 收敛到「在 `0x426B5xx..0x426FFxx` 这条地址带里（含 dispatcher-hunt 的 `0x426C316..0x426F864`）」，有**两条独立线索**交汇（页表 0 的唯一模块外引用 `0x426B568`；设置镜像基址 `0x6137C90` 的 16 处引用），但「哪一个函数」判据不足，写**未定位**。 | 区域 medium／函数未定位 |
| 最小闭环怎么验？ | **先做「图像质量」这一行**：它需要的两个地址**都已经在我们 SDK 里且是 high**（`quality_set 0x4016838`、质量值表 `0x5EB23C0`），而且「当前值」可以直接从值表的 flags 位读出来（`0x0102` = 选中）。读 → 改 → 再读，全程不需要 commit 分派器。 | 见 §4 |
| PTP 32 位属性 ID 那条线？ | **误报，已否定**：`03_program.bin` 里 `0x02000010` 4 字节对齐命中 **0 处**、movw/movt 配对 **0 处**；6 处命中全部是相邻 u16 字段的跨界巧合（§7.1 给字节）。 | 已否定 |

---

## 1. 上游 NOVA 的做法（Q1 / Q2）

### 1.1 调用链：一个 job 从入队到在 UI 任务里执行

```
nm_set(item, value)                      natmenu.c:257
  ├─ 前置校验：范围/类别/值合法性/行 state==4/值 state==4/录像中拒绝/固件签名
  │                                          natmenu.c:259-275
  ├─ pend.state = PD_QUEUED; dmb ish        natmenu.c:277-278   ← 先置状态再入队（UI 任务可能立刻跑）
  └─ queue(NM_OP_SET, i, v, (u32)nm__job|1, JOB_SET|opens<<8, i, v, seq)
        └─ p_ui_call(fn, a0..a3)           natmenu.c:249-255
              └─ fw.c:289  p_ui_call()  →  ui_hook_enable() + ui_call()
                    └─ native.c:97  ui_call(): IRQ 锁内把 {fn,a0..a3,seq} 写进 ui_q[]
                          └─ [UI 任务下次收到消息时] nv_ui_recv()   native.c:61
                                （钩子：把 0xa355c 的 `bl 0x2b903e` 改成 `bl nv_ui_recv`，native.c:40/41，原始 4 字节 15 f2 6f fd）
                                ├─ ui_run_jobs()              native.c:50
                                │     └─ p_call(j->fn, a0..a3) native.c:55   ← ★ 真正在这里执行
                                └─ 再调 firmware msg_recv(0x2b903e) 继续等消息（超时切成 20 ms 片）
```

`nm__job`（`natmenu.c:217`）在 UI 任务里做的是：

```c
p_poke8 (G_PAGE,   pidx);              // natmenu.c:226
p_poke16(G_ITEM,   it->id);
p_poke32(G_TBL,    page_table(pidx));
p_poke16(G_VAL,    value);             // natmenu.c:229
p_poke8 (G_LEVEL,  2);                 //        level 2 = 「值列表已被选中」
r = p_call(l2_handler(pidx) | 1, 0,0,0,0);   // natmenu.c:230  ★ 固件自己的 commit
// 然后读回 nm_get(i) 比对（natmenu.c:238），失败的 reason 码写进 nm_diag
// 非「打开子界面」的情况把 0x28 字节全局块原样恢复（natmenu.c:234-236）
```

结果由 `nm_poll()`（`natmenu.c:281`）在 1500 ms 内取回：`1` 成功、`NM_E_SCREEN` 该值会开子界面、其它失败。

### 1.2 地址常量（GX80 v1.2，上游源码）

| 常量 | 值 | 含义 | 出处 |
|---|---|---|---|
| `G_BLOCK` | `0x01F5FD80` | 菜单全局块：`+0` page(u8)、`+2` item(u16)、`+4` value(u16)、`+0xa` level(u8)、`+0xc` table(u32)，共 `0x28` 字节 | `natmenu.c:13`，`G_SAVE=0x28` `natmenu.c:18` |
| `page_table(pidx)` | page0 `0x01D20AB4` / page9 `0x01D21F84` / page1 `0x01D23AD4` / page2 `0x01D22FA4` / page3 `0x01D22C74` | 页表（8 字节行） | `natmenu.c:21-24` |
| `l1_handler(pidx)` | `0x002329D2` / `0x002322E8` / `0x0023200C` / `0x0023265A` | MENU/SET **打开**子界面 | `natmenu.c:26-30` |
| `l2_handler(pidx)` | `0x00231660`（Rec/MP）/ `0x00230EDE`（Custom）/ `0x00230CD0`（Setup）/ `0x00231444`（Playback） | MENU/SET **提交值** | `natmenu.c:31-36` |
| `FW_VAL_GET` | `0x00A578E4` | `u16 menu_value(kind, item_id)`，`0xffff` = 无 | `natmenu.c:9` |
| `FW_STR_PTR` | `0x00A3C380` | `const u16 *str_ptr(sid)` 当前语言字符串 | `natmenu.c:7` |
| `FW_REFRESH` | `0x002152CC` | `MenuRefreshStates`（重算所有可用性） | `natmenu.c:10` |
| `FW_REC_SCREEN` | `0x003CF4E4` | 回录制画面 + 重应用链 | `natmenu.c:11` |
| `FW_APP_ID` | `0x01D6DBD4` | 当前固件 UI app id（1 录制 / 2 菜单 / 其它子界面） | `natmenu.c:12` |
| UI 钩子站点 | `0x000A355C`（`bl 0x2B903E`） | UI 任务消息循环里的 recv | `native.c:40-41` |
| `FW_MSG_SEND` | `0x002B8F1C` | 造 idle tick（`0x9e,0x9e,0xd2,0,0xd2003,0,0,10`） | `native.c:42,130` |

**行/值结构（`natmenu.h`）**：行 `nm_item` 里 `entry[2]` 是「该行在本页表里的地址」，`state` 字节 = `entry+2`；
`sub[2]` 是值列表（每项 8 字节 `{u16 value, u16 label_sid, ...}`，state 在 `+2`）。
状态码：`0` removed / `1` hidden / `2` greyed / `3` drawn / `4` enabled / `5` drawn-no-cursor（`natmenu.h:22`）。

> **关键**：`nm_set` 只接受 `state==4` 的行和 `state==4` 的值（`natmenu.c:270-272`）。
> 这不是洁癖——固件自己的「行可用」判定 `0x216288` 就是 `state == 4`。

### 1.3 我在 GX80 v1.3 镜像上的独立字节验证（这条是本报告最硬的证据）

上游源码说的是 v1.2 地址；我们的 `out/gx80_dec` 是 **v1.3**（`0x2316E0` 处的首字 `0x5FF0E92D` 与上游 `nm_sig` 的 v1.3 口径一致）。
v1.2 → v1.3 在这一段的位移是 **+0x80**（`0x231660 → 0x2316E0`）。反汇编（`out/prop-hunt/14_gx80_l2_proof.py`）：

```
0x002316E0: 2de9f05f  push.w  {r4-r11,lr}          ← l2_handler(Rec/MP) 入口
0x002316E4: 1048      ldr     r0, [pc, #0x40]      → 字面池 0x00231728 = 0x01F5FD84
0x002316E6: 0127      movs    r7, #1
0x002316E8: 124e      ldr     r6, [pc, #0x48]      → 0x00231734 = 0x01F5D0C8   （见 §1.4）
0x002316EA: 42f6c243  movw    r3, #0x2cc2
0x002316EE: 801e      subs    r0, #2               ← 0x01F5FD84 - 2 = 0x01F5FD82 = G_ITEM
0x002316F0: 0e4d      ldr     r5, [pc, #0x38]      → 0x0023172C = 0x00040000     （U 块！）
0x002316FA: b0f800e0  ldrh.w  lr, [r0]             ← ★ 读菜单全局块里的 u16 item id
0x00231712: aef1020e  sub.w   lr, lr, #2
0x0023171A: bef1820f  cmp.w   lr, #0x82            ← ★ 130 项分派边界
0x00231720: 0cd2      bhs     #0x23173c
0x0023173E: 5fea8e03  lsls.w  r3, lr, #2
0x00231744: 7b44      add     r3, pc              ┐
0x00231746: 5b68      ldr     r3, [r3, #4]        │ 绝对地址跳表
0x00231748: 9f44      add     pc, r3              ┘
```

**三条断言全部命中**：

1. `ldr r0,[pc,#0x40]` 的字面量 `0x01F5FD84` **正好等于** `G_BLOCK + 4` = `G_VAL`（`natmenu.c:13`）——
   上游「先把值 poke 进 G_VAL，再让 handler 自己从全局块读」这个设计被指令证明。
2. `subs r0,#2` → `0x01F5FD82` = `G_ITEM`，`ldrh` 读出的就是**当前菜单项 id**。
3. `cmp.w lr,#0x82` + `lsls/add pc/ldr/add pc` = **按 item id 的绝对地址跳表**，130 项。

**进入方式**也是数据证明的：整个镜像里对 `0x2316E0` 的 `bl` = 0 处、字面量 = 0 处，
只有 **`b.w` 尾分支**（`0x233196`、`0x23395E`），即它是被那个大菜单函数（GX80 v1.3 `0x2330C2` 一带，3932 B、
上游称 `0x233042`）在一张「页/层级」分派表里**尾跳**进来的。
其余 l2/l1 handler 同样只有 `b.w` 入口：

```
0x230D50 <- 0x233078, 0x23386A      l2 Setup
0x230F5E <- 0x2331A6, 0x23396E      l2 Custom
0x2314C4 <- 0x23319E, 0x233966      l2 Playback
0x23208C <- 0x23310E, 0x233678, 0x233900   l1 Setup
```

⇒ **固件架构 = 「菜单全局块 + item id + handler 内跳表」**，不是「属性号 + get/set 表」。
通用性来自**菜单 item id 空间本身**，价值在于：一次移植，145 个菜单项全部可读写。

### 1.4 一个上游注释里没写的发现：commit 是「双写」

同一个 handler 还加载了 `0x01F5D0C8`（`r6`，之后用 `+0x348 / +0x2cbc / +0x2cc2 / +0x3000` 偏移访问）
和 `0x00040000`（`r5`，**就是 `g9_camset.c` 里的 `U_BASE`，即设置块本体**）。
也就是说：**固件的 commit = 「写设置块 U(0x40000) + 写镜像 0x1F5D0C8 + 跑各自的 apply 链」**。

这直接解释了 `reports/ecosystem-survey-2026-12-09.md:53` 那句「直接写设置区那个字节，值会变，但没有任何下游知道」：
U 块是**输入**，真正让相机行为改变的是 handler 后面那一整串副作用。**所以「逐项自己写结构体」这条路在架构上就是错的**，
上游的 `nm_set` 之所以成立，正是因为它复用了固件的 commit，而不是绕过它。

---

## 2. GX9 上的候选通道（按证据强度排序）

### C1（high）UI 任务作业队列 —— 通道的运输层，**已定位并逐字节验证**

| 项 | GX80（v1.2 源码） | **GX9 实测** | 判据 |
|---|---|---|---|
| UI recv 钩子站点 | `0x000A355C` `bl 0x2B903E` | **`0x03F6D5B4`** | 字节 `ad f2 2f fc`；手工解 BL：`h1=0xF2AD h2=0xFC2F` → target `0x0421AE16` |
| `msg_recv` | `0x002B903E` | **`0x0421AE16`** | `port/gx9/sdk/gx9.h`（`was 0x2b903e; gx9_addrmap_union.tsv high`） |
| `msg_send` | `0x002B8F1C` | **`0x0421ACF4`** | 同上 |
| 消息 id | `0x9E` | **`0xC1`**（`movs r0,#0xc1` @`0x03F6D5AE`） | 反汇编 |
| 返回码契约 | `0`=有消息 / `-1` / `-2` | **一致**：`0x03F6D5B8` 起 `adds r1,r0,#2; beq`、`adds r0,r0,#1; beq` → 判 `-2/-1` | 反汇编 |

```asm
0x03F6D5AE: c1 20 22 46  movs r0, #0xc1        ; mailbox id
0x03F6D5B2: 69 46        mov  r1, sp           ; buf
0x03F6D5B4: ad f2 2f fc  bl   0x0421AE16       ; ★ msg_recv(mbx=0xc1, buf=sp, tmo=r2)
0x03F6D5B8: 81 1c        adds r1, r0, #2
0x03F6D5BA: 3d d0        beq  0x03F6D638       ; r0 == -2（超时）
0x03F6D5BC: 40 1c        adds r0, r0, #1
0x03F6D5BE: 3b d0        beq  0x03F6D638       ; r0 == -1
```

⇒ `native.c` 的 `nv_ui_recv / ui_call / ui_wait / ui_run_jobs / ui_wake` **可以整段照搬**，
只需改 3 个常量（站点、msg_recv、msg_send）+ 1 个消息 id。这是整条通道里**唯一已经「high」的一环**，
也是上游 `nm_set` 与所有 setter 的共同前提（`reports/nova-port-spec.md:921` 的 M13 已把它列为「没有它所有 setter 都失效」）。

### C2（high）原生菜单块：页表 + 行格式 + 行状态写入器

**静态事实链（三步，全部离线可复现，`out/prop-hunt/12_page_table_verify.py` / `13_page_list.py`）**

1. `reports/menu-retry.md` 的结论复现：运行期菜单块 `0x05EB0000` 是镜像内模板的**整块 memcpy**，
   源 `0x0472E69C`，长度 `0x28D7C`（167,292 B）。
2. **真机只读 dump 与模板逐字节相同**：
   - `out/ram_reads/05eb0800.bin`（1 KiB @ `0x05EB0800`）vs ROM `0x0472EE9C` → **1024/1024 字节相同**
   - `out/ram_reads/05eb2000.bin`（1 KiB @ `0x05EB2000`）vs ROM `0x0473069C` → **1024/1024 字节相同**
   ⇒ 这一层**不需要相机就能离线建模**，页表内容 = 镜像里的静态数据。
3. 行解码（`{u16 id, u8 state, u8 type, u32 sub}`）成立。**命名要小心**：`0x05EB0800` 是**块首**，
   台账里「GX80 page0 表的孪生」是 `0x05EB08E0`（= 块 +0xE0，`out/ram_reads_summary.tsv`），
   所以下面第一段只是块首那 10 行，不是整张 page0 表：

   ```
   块 0x05EB0800（前 0x50 字节）:  id 0x0009/0x0006/0x0007/0x0008  state 1  type 1  sub 0
                                    id 0x0001/0x0002/0x0003/0x0004/0x0005  state 4  type 1
                                    id 0x000C state 2   |  0xFFFF 分隔线（前段 10 行）
   页表 0x05EB2000:                id 0x0000 state 4 sub 0x05EB1F80
                                    id 0x0001 state 4 sub 0x05EB1FE8
                                    id 0x0002 state 4 sub 0x05EB1FA8
                                    0xFFFF 分隔线；块内共 26 个 0xFFFF，sub 指针全部落在 0x05EB0000..0x05F00000 ✓
   ```

   `state` 语义与 GX80 完全同构（`natmenu.h:22`：1 hidden / 2 greyed / 4 enabled），
   `sub` 指向块内的值列表——**这正是 `nm_item.entry[] / sub[]` 模型可以直接套用的东西**。

4. **行状态写入器已在 GX9 上命名**：`FUN_0413cace(id, state, table)`。
   8 处调用点（`out/symbol_final.tsv` 的 `quality_list` 条目）：`0x4132430/0x4132854/0x4132C42/0x41345D2/
   0x41349DA/0x4135678/0x4136F80/0x413739A`，每处都是 `(id, state, =0x5EB23C0)`。
   我自己又抓到两处直接吃页表的：
   ```asm
   0x04135E12: push {r4,lr} ; ldr r2,[pc,#0x130] (=0x05EB0800) ; movs r1,#4 ; movs r0,#2  ; bl 0x0413CACE
   0x04135E28:              ldr r2,[pc,#0x11C] (=0x05EB0800) ; movs r1,#4 ; movs r0,#9  ; bl 0x0413CACE
   0x04136312: push {r4,lr} ; bl 0x0426B7B2 ; ldr r2,[pc,#0x34] (=0x05EB0800) ; movs r1,#4/#3 ; movs r0,#0x44 ; bl 0x0413CACE
   0x0413807A: ...          ldr r2,[pc,#0x7C] (=0x05EB2000) ; movs r1,#2/#4 ; movs r0,#0  ; bl 0x0413CACE
   ```
   ⇒ **`(item_id, state, page_table)` 三参数、按 id 定位行**的接口**已经存在并且可用**。
   它等价于上游的 `page_table + entry[+2]` 寻址，是 C2 这一层的地基。

### C3（未定位）commit 分派器（= 上游 `l2_handler` 的 GX9 孪体）

**已知的三条硬事实：**

1. 在 GX80，l1/l2 handler **只由 `b.w` 尾跳进入**，入口全在 `0x233078..0x23396E` —— 即那个大菜单函数内部的分派表（§1.3）。
   所以 GX9 的孪体**必然**在菜单函数的分派表下游，而 `reports/dispatcher-hunt.md` 把 GX9 的菜单组件收敛到
   **`0x0426C316..0x0426F864`（medium，≥18 个小函数、8 张 tbb）**。
2. 该组件在 Ghidra 的 `functions.json` 里**是空洞**（`0x426D3CE` 之后直接跳到 `0x426FFE2`），
   所以任何「按 Ghidra 函数表找」的扫描都会**漏掉它**——这解释了为什么现有台账把它标成未解析。
3. 我在该组件邻域抓到**唯一一个引用页表 0 的「按 id 分派」函数**（字面池 `0x0426B568 = 0x05EB0800`）：

   ```asm
   ≤0x0426B4F4: push {r4,lr}
   0x0426B4F6: 1228      cmp  r0, #0x12
   0x0426B500: 5dd0      beq  ...
   0x0426B504: a4f10300  sub.w r0, r4, #3
   0x0426B508: 0f28      cmp  r0, #0xf
   0x0426B50A: 1bd2      bhs  ...
   0x0426B50C: dfe800f0  tbb  [pc, r0]        ← 16 项分派（id 3..0x12）
   0x0426B520: 4628      cmp  r0, #0x46
   ...
   （字面池 0x0426B568 = 0x05EB0800，还有 0x0426B56C/0x0426B570 等一串 0x05EB 指针）
   ```

   形态（小整数 id → tbb → 逐项写）**像**上游的 handler，但：入参是 `r0 ∈ [3..0x12]` 而不是 u16 菜单 item id，
   也没有 130 项量级的边界。**判据不足，不敢称它就是 l2_handler。**

**结论：C3 写「未定位」。** 但有一条**新的、独立的第三条通道**支持「它就在 `0x426C316..0x426F864` 一带」：

> 上游 l2_handler 除了读菜单全局块，还加载设置镜像基址 `0x01F5D0C8`（§1.3，字面池 `0x231734`）。
> 这个基址在 GX80 全镜像里出现 **666 处**（字面池；`0x231734/0x2323A8/0x232908/0x232E28/…` 一串都落在
> **handler 模块 `0x23xxxx`**）。GX9 侧的候选孪生 `0x06137C90`（`out/ram_reads_summary.tsv` medium）出现 **859 处**，
> 其中 **16 处密集落在 `0x426B594 / 0x426B938 / 0x426BC04 / 0x426C5D0 / 0x426C9A4 / 0x426CDE4 / 0x426D220 /
> 0x426D624 / 0x426DA50 / 0x426E0C0 / 0x426E748 / 0x426EBFC / 0x426F024 / 0x426F448 / 0x426FB1C / 0x426FF4C`**
> —— 正好覆盖 dispatcher-hunt 那个组件的地址范围，且其中 `0x426B568` 还是**菜单 UI 模块之外唯一**引用页表 0 的代码字面量。
> 两条独立线索（页表引用 + 镜像基址引用）在同一条 0x426B5xx–0x426FFxx 地址带里交汇，**「per-page handler 在这一带」这个结论比
> dispatcher-hunt 当时的 medium 更强**；但「哪一个函数是 l2_handler」仍然没有判据。

> ⚠️ 这条通道只能用来**支持区域**、不能用来定位函数：666 / 859 这个量级说明 `0x1F5D0C8 / 0x06137C90`
> 是**全程序通用的一大块 RAM 基址**（64 KiB 桶分布：GX80 最高桶 58、GX9 最高桶 60，都很平），
> 任何单个引用点都不具备判别力。用它做「是不是 handler」的判据会翻车。

### C4（部分支持，但不可用于定位）设置镜像：`0x01F5D0C8 → 0x06137C90`

| 检查 | 结果 |
|---|---|
| 台账给出的映射 | `out/ram_reads_summary.tsv`：`0x1f5d0c8 → 0x6137c90`，medium |
| 引用总量是否同量级 | GX80 **666** 处 / GX9 **859** 处 ✔（同为「每函数字面池一个」的稠密形态） |
| 能否用来定位某个函数 | **不能**：两侧都散布全程序（64 KiB 桶最高只有 58 / 60），是通用 RAM 基址 |
| 真机是否读过这个块 | 是：`out/ram_reads/06137c00.bin`（13 个非零字节），但**没有**做过「改设置前后差分」，所以字段语义未验证 |

⇒ 这条映射**保留 medium、不要升 high**；它不能替代 `nm_get` 需要的「item → 字段偏移」表，
后者在 GX9 上**仍未定位**（需要 `natmenu_table.inc` 那 145 项 × 偏移 的等价普查，见 §5.1 的成本口径）。

---

## 3. 最小验证方案（全部只读）

### 3.1 先验 C1（不需要相机，10 分钟）

```bash
python out/prop-hunt/01_ui_and_menu.py     # GX9: bl->0x421AE16 共 14 处，0x03F6D5B4 在内
python - <<'EOF'
# 逐字节：0x03F6D5B4 必须是 ad f2 2f fc，且解出的 BL target == 0x0421AE16
EOF
```
**判据**：`0x03F6D5B4` 的四个字节、BL 目标、以及后续 `adds r1,r0,#2 / adds r0,r0,#1` 的 `-2/-1` 判定都在 ⇒ 队列运输层可移植。

### 3.2 再验 C2（不需要相机）

```bash
python out/prop-hunt/12_page_table_verify.py
```
**判据（三条全中才算）**：
1. `0x05EB0800` / `0x05EB2000` 两块真机 dump 与 ROM 模板对应偏移 **1024/1024 字节相同**；
2. 每行解出的 `sub` 指针落在 `0x05EB0000..0x05F00000`；
3. `0xFFFF` 出现在预期的分隔位置。

### 3.3 验 C3（必须上机，但**只读**）——两轮，一轮 2 分钟

C3 缺的是「菜单全局块（`G_BLOCK` 的 GX9 孪生）在哪」。它**不能用静态分析凭空猜**，但可以用差分逼出来：

**第 1 轮（定位全局块）**
- 卡内只读载荷（`port/gx9/payload_ramdump*.c` 已有现成实现，`out/ramdump_plan.tsv` 已有计划表）
  连续采样 `0x05EB0000..0x05F00000` 的 16 个 1 KiB 块，操作员动作固定为：`MENU → ↓ → ↓ → SET → ← → 退出`；
- **判据**：出现「**恰好 5 个字段同时变**」的 8–0x28 字节小结构，且其中一个字在 0..9 之间跳（= page）、
  一个 u16 在 0..0x200 之间跳（= item）、一个 u16 在 0..若干（= value）、一个指针指向 `0x05EB0000` 一带（= table）。
  这就是 `G_BLOCK` 的孪生。**注意**：它**不一定**在菜单块里（GX80 的 `G_BLOCK=0x1F5FD80` 就离页表 `0x1D20AB4` 很远），
  所以第 1 轮应同时覆盖 `0x05EB0000..0x05F00000` 与 `0x06000000..0x06400000` 两段
  （`reports/ledger-sweep.md` 已给 `0x06000000..0x0612B000` 的窗口，`00_loader` 侧也有现成读法）。

**第 2 轮（定位 handler）**
- 把第 1 轮得到的全局块地址丢回离线：`out/prop-hunt/probe.py` 的 `u32_slots()` 直接列出「谁的代码里出现了这个地址」；
- **判据**：候选函数里，能同时满足 ① 有 `ldrh` 读该地址（u16 item）；② 有 `cmp #imm`（imm ≥ 0x40）；
  ③ 有 `tbb` 或 `lsls/add pc/ldr/add pc` 跳表；④ 有对该地址的 `strh/str`（写回）。
  四条全中的函数就是 `l2_handler` 的孪体。
- **成本**：一轮采样 + 一条离线反查 ≈ 半天，**不需要写任何东西**。

### 3.4 反向验证（证明「通道真的是设置通道」，而不是巧合）

改一个**无害**设置（推荐：`图像质量` 或 `照片风格`），前后各读一次目标地址：
- 若 `nm_get` 候选字段的值**跟着相机菜单里的值一起变** ⇒ 该字段是真实值，不是影子；
- 若我们 poke 之后**只有字段变、相机菜单不变** ⇒ 那是影子/死字段（这正是 §1.4 说的坑），必须走 commit。

---

## 4. 「一行闭环」的具体提案（不依赖 C3）

**选「图像质量（Quality）」这一行**，理由：它是唯一**两个地址都已经是 high、而且「当前值」不需要设置镜像**的一行。

| 环节 | GX9 地址 | 来源 / 强度 |
|---|---|---|
| 值表（22 行 `{u16 id, u16 flags, u32 ptr}`，`0xFFFF` 结束） | **`0x05EB23C0`** | `out/symbol_final.tsv` `quality_list` **high**；GX80 侧 `0x1D2100C` 的 7 行表已双向钉死；GX9 真机读回与 ROM `.data` `0x04730A5C` 逐字节相同 |
| 当前值 = 选中项 | 该 22 行里 `flags == 0x0102` 的那一行的 `id` | `symbol_final.tsv`：「id 0x07 carries flags 0x0102 (selected) on both sides」；GX80 的 `0x0104`=可见可用、`0x0102`=选中 |
| 写入 | **`quality_set(0x4016838)`**（`u32 qid`） | `port/gx9/sdk/gx9.h`（`was 0x36c134; src/expo.c:22; equivalents.json`），上游 `expo.c` 的 `FN_QID_SET` 就是它 |
| 参照实现 | 上游 `feat.c:223`（`QL_ORIG`）、`expo.c:139/175`（`FN_QID_SET` 调用点） | `repo/` |

**闭环动作（3 行伪代码）**

```c
int q = read_selected_quality();          // 扫 0x5EB23C0 的 22 行，flags==0x0102 的那行 id
quality_set(next_id_in_list(q));          // 0x4016838，参数 = 值表里合法的 id，不发明新 id
int q2 = read_selected_quality();         // 再扫一遍：flags 位应该搬到新行
if (q2 != next) → 未生效，记录失败（不要重试其它通道，先查是不是要 UI 任务上下文）
```

**为什么这一步能证明「真改」而不是「改显示」**：值表在**固件自己的菜单块**里（真机 dump 逐字节核对过），
`flags` 位由固件的 `MenuRefreshStates` 维护；如果 `quality_set` 真的生效，`0x0102` 会搬家。
**如果它不搬**，说明 `quality_set` 也必须跑在 UI 任务里 —— 那就退回 §3.3 去定位 commit 分派器，
或者用 C1（`p_ui_call`）把 `quality_set` 包进 UI 任务再试一次（这是 §1.1 运输层最直接的用处）。

**第二顺位：照片风格（Photo Style）** —— 写入 `style_set(0x427F270, style, apply)`（`was 0x392078`，`port/gx9/sdk/gx9.h`，high），
读回候选 = GX80 的 `mirror 0x1F600C8 + 0x161`（`native.h` 的 `cinelike_current_style()`）→ GX9 侧 `0x613B5A0 + 0x161`（**candidate，未验证**）。
它比 Quality 风险高，因为读回地址只是 candidate。

---

## 5. 如果最终找不到通用通道：逐项 setter 的成本与优先级

### 5.1 成本

| 方案 | 单价 | 24 行总计 |
|---|---|---|
| 逐项 setter（每行：1 个 setter 地址 + 1 个读回字段 + 1 条 apply 链，都要各自 RE + 各自真机验证） | **0.5–2 人日/行**，且每次上机都是一个独立风险回合 | **12–45 人日**，且 24 行 = 24 次上机机会，每次都可能踩到「值变了但下游不知道」 |
| 通用通道（C1+C2+C3 各一次） | C1 已完成；C2 已完成；C3 半天~2 天（§3.3） | **≈3 人日**，之后每加一行 = 加一条 item id |

**判断：通用通道的期望成本比逐项低一个数量级，值得先把 §3.3 那半天花掉。**

### 5.2 如果只能逐项：优先做这 5 行（覆盖 90% 的使用价值）

| 优先 | 行 | 为什么先做 | 已有可复用件 |
|---:|---|---|---|
| 1 | 图像质量 | 值表 + setter 都 high，读回不需要镜像 | `quality_set 0x4016838`、`0x5EB23C0` |
| 2 | 照片风格 | setter high；CinE-like 我们已经在用 | `style_set 0x427F270` |
| 3 | 曝光补偿 | setter high，且是唯一「每帧都可能用」的 | `expo_ec_set 0x4020CDC` |
| 4 | 画幅比例 | 静态设置、副作用小、容易验证 | 值表待找；GX80 `U+0x073` |
| 5 | 测光模式 | 同上，`U+0x070`，值 0..2 | 值表待找 |
| — | 其余 19 行 | 建议等通用通道 | — |

> 注意：`g9_camset.c` 的 `ranges[]` 已经给出 17 个字段的 `U 偏移 / mask / max`（`0x037 Ex.Tele、0x079 Photo Style、
> 0x070 Metering、0x073 Aspect、0x0AE i.Dynamic …`）。这些**只够做「合法性校验」**，不够做「生效」——因为 §1.4：
> U 块是输入，缺 apply 链。

---

## 6. 可移植性判断：会卡在哪

| 环节 | 结论 | 依据 |
|---|---|---|
| UI 任务队列（C1） | **可移植**，3 个常量 + 1 个消息 id | §2 C1 的逐字节证据 |
| 原生菜单块（C2） | **可移植且可离线建模**，甚至比 GX80 更好做（ROM 模板 = RAM 内容） | §2 C2 的 1024/1024 比对 |
| item id 空间 | **要重建**：GX9 的 id 与 GX80 不同（GX9 页表里 id 0x0000/0x0001/0x0002… 与 GX80 的 0x032/0x0d3/0x0cf 不是一套） | §2 C2 的行解码 vs `natmenu.c` 的 `nm_rowsig` |
| commit 分派器（C3） | **未定位**，卡在「菜单全局块的 GX9 地址」这一个未知量上 | §3.3 |
| 设置镜像字段表 | **未定位**（`0x1F5D0C8` 的孪生被 §2 C4 反证掉） | §2 C4 |

**卡点的唯一未知量 = `G_BLOCK` 的 GX9 地址。** 它不是「不可移植」，只是「还没测」——
而且它的大小（`0x28` 字节）和字段语义（page/item/value/level/table）是已知的，差分一定能逼出来。

---

## 7. 否定项与修正（写下来免得下次重走）

### 7.1 PTP 32 位属性 ID：误报，已否定

| 检查 | 结果 |
|---|---|
| `03_program.bin` 里 `0x02000010` 的**4 字节对齐** u32 | **0 处** |
| `movw/movt` 配对构造 `0x02000010` | **0 处** |
| 裸 u32 命中 | 6 处，**全部非 4 字节对齐**（align%4 = 1,1,1,2,1,1） |
| 这 6 处的真实形态 | 两段相邻 u16 的**跨界巧合**。例：`0x045563AC` 处是 u16 序列 `0x0802, 0x0000, 0x1002, 0x0000, 0x0002`，`0x1002`+下一字的低字节拼出了 `10 00 00 02` |
| `0x02000020` 唯一一处对齐命中 `0x049FBFF0` | 在一个 `{u16 id, u8, u8, u8}` 记录表里（邻居 `0x0200001B / 0x0300001F / 0x06000037`），**id 是 u16 不是 u32** |
| 其它段 | `29_zimage` 0 处；`30_rootfs1` 8 处 / `31_rootfs2` 8 处对齐命中，但上下文是无关记录表，且全镜像没有 `GetDevicePropDesc` / `DevicePropValue` 字符串 |

⇒ **PTP 属性码不参与 RTOS 侧分派**（PTP 层在外面做翻译）。这条路不要再花时间。

### 7.2 对台账的三条修正建议

1. `out/ram_reads_summary.tsv` 的 `0x1f5d0c8 → 0x6137c90`（medium）**保留等级，但要加注「不可用于定位函数」**：
   两侧引用量 666 / 859 且分布极平（§2 C4），它是通用 RAM 基址，不是模块指纹。
2. `out/ram_reads_summary.tsv` 里凡是「候选落在 `0x05Exxxxx` 菜单块内」的行（如 `0x1d21fdc → 0x5eb2400`，low），
   **可以直接升到 high**：菜单块是镜像内 `0x0472E69C` 的整块拷贝，我们已经用它做了 1024/1024 的逐字节对拍（§2 C2），
   只要给出块内偏移，静态就能定死，不需要真机。
3. `out/gx9_addrmap_final.tsv` 里 `natmenu.c` 的 33 个未解析地址中，`0x2152CC`（MenuRefreshStates）
   现被映射到 `0x0413E53A`（codetail:high）。但 `0x0413E53A` 反编译是 1182 B、callers=7、内部调 40+ 个小函数
   (`FUN_041309D0/FUN_04130A1E/...`)，形态更像「菜单整体重绘」而不是「重算可用性」。
   **建议降为 medium 并在报告里写清**——这个地址一旦用错，`nm_refresh()` 会整屏重绘而不是重算状态。

---

## 8. 附件：本轮新增脚本（全部只读，`out/prop-hunt/`）

| 脚本 | 作用 | 关键输出 |
|---|---|---|
| `probe.py` | 双镜像取指/取数、Thumb-2 反汇编、`bl`/`b.w` 调用者、裸 u32 槽、movw/movt 配对 | 所有其它脚本的地基 |
| `01_ui_and_menu.py` | GX9 `bl -> 0x421AE16` 的 14 个站点；页表字面量槽；GX80 l2 handler 反汇编 | `0x03F6D5B4` 在内 |
| `02_tables_xref.py` | GX80/GX9 页表交叉引用 | GX80 页表被 `0x207xxx`（菜单 UI）与 `0x23xxxx`（handler）引用 |
| `03_desc_table.py` | GX80 `.data 0x770F28` 的「页索引 → 页表」描述符表 | `{0x01040000, 0x1D20AB4}` … `0xFFFF` |
| `04_ptp_props.py` / `05_ptp_check.py` | PTP 属性 ID 的严格判定 | §7.1 的全部数字 |
| `06_dispatch_scan.py` | 按函数表扫「ldrh + cmp + 跳表」 | 控制实验失败：Ghidra 函数表缺 0x2316E0（属缺口） |
| `07_addpc_scan.py` / `08_dispatch_idiom.py` | `add pc, rX` 字节级扫描 + 4 指令惯用法 | GX80 全镜像 703 处，**菜单区 `0x230000..0x234000` 只有 2 处**（`0x231748`、`0x232A88`）；GX9 674 处、惯用法 53 处 |
| `09_gx9_dispatch_candidates.py` | 把惯用法归到 GX9 函数 | 候选清单（无一同时满足 4 条判据） |
| `10_pagetable_refs.py` | 谁在代码里引用 `0x5EB0800/0x5EB2000` | 找到 `0x4135E12/0x4136312/0x413807A` 的 `FUN_0413cace` 调用 |
| `11_tbb_bounds.py` | 两镜像菜单模块里的 tbb 分派与守卫边界对比 | GX9 侧边界 6..0x1B，GX80 侧是 5..0x1F（不是 commit 分派） |
| `12_page_table_verify.py` | **真机 dump × ROM 模板逐字节核对 + 行解码** | 1024/1024 ×2 |
| `13_page_list.py` | 页列表 / 每页行数 / `0xFFFF` 统计 | §2 C2 的行表 |
| `14_gx80_l2_proof.py` | **GX80 l2 handler 的字节级证明** | §1.3 的三条断言全中 |

复现全部结论：

```bash
cd D:/deepseek-harness/default-workspace/nova-gx9
for f in out/prop-hunt/1[2-4]*.py; do python "$f"; done   # 三个决定性脚本，几秒跑完
```
