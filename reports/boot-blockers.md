# 启动阻塞两项 — 键扫描字与 PC 工具 mailbox（NOVA-GX9）

> 任务：`reports/fwdisp-gx9.md` §5.4 / `_todo.json` **T71** 留下的两处 GX80 常量。
> 日期：2026-12-06 · 执行人：boot-blockers · 验证树：`build/gx9/tree_boot/`（`build/gx9/tree` 的副本）
> 只读输入：`repo/developer/src/fw.c`、`out/gx9_dec/03_program.bin`、`out/gx80_dec/03_program.bin`、
> `out/ram_candidates_v3.tsv`、`out/symbol_map.tsv`、`out/hook_sites.tsv`、
> `port/gx9/{loader_gx9.S,sdk/gx9.h}`、`reports/{loader-hook,loader-stub,fwdisp-gx9,nova-port-spec}.md`。
> 写出：`port/gx9/patches/34-boot-blockers.patch`、本文件；中间证据在 `build/gx9/tree_boot/.patchgen/`。
> `repo/` 与主树 `build/gx9/tree` **零改动**（§6.5）。

---

## 0. 一页纸

| 问题 | 结论 |
|---|---|
| `0x01FC88BC`（键扫描字） | GX80 上是 `ST_KS`（`gx80_state.h:37`，键任务每 ~10 ms 重写）。**读错不是"功能缺失"**：entry 会因 `K_DISP(0x800)` 返回 `-100`（NOVA 永不启动），未映射还会 data abort；地址里若是会变的固件数据，则表现为**随机/间歇不启动** |
| GX9 上它到底是谁 | **不是** v3 的 `0x621933C`。反汇编核对：同一个 BL 站点 `0x41B5C12` 的 `r0` 字面量是 **`0x062191A8`**；`key_scan 0x41B58A6` 在该地址上 `str r1,[r4]`（32 位）。`0x621933C` 是 key_scan 内部的**另一个结构**（GX80 `0x1FC89D8 = ST_KS+0x11C` 的孪体），不是键掩码（§3） |
| `0x062191A8` 的置信度 | 仍是 **candidate**（无 RAM 回读）。静态链比 v3 强（同调用点 + `key_scan` high 映射 + 字段布局），但**不抬 high**，用运行时探测兜住 |
| 怎么兜 | `key_word_probe()`：写哨兵 `0x80000000` → 等 ≥20 ms（两个键扫描周期）→ 被周期写者改写且两次采样都符合键掩码形态才算通过；等待循环里最多重试 4 次（键任务可能晚于 loader 启动）。失败 → `nova_boot.flags` bit1 = **功能禁用**，NOVA 正常启动；entry 在 GX9 上**不**用未验证地址做 `-100` 门（§4） |
| `0x3F140`（mailbox） | GX80 的 **monitor block**：`loader_status 0x3F100 + 0x40 = 0x3F140`，mailbox 在 `+0x40` = `0x3F180`；payload 独立运行时清 `0x3F140..0x3F1C0` 并写 `'DOOM'`。**读错不是功能缺失**：GX9 上 `0x3F140` 是 program 基址（`0x03E80000`）以下的低地址，写入要么 data abort（每次卡启动的载荷 entry 都崩、卡启动路径失效），要么篡改 128 B 未知固件 RAM |
| GX9 mailbox | **`0x03E9F140`**（block）/ **`0x03E9F180`**（mailbox）：`slot 0x03E9F000 + 0x100 = loader_status 0x03E9F100`，`+0x40` → block，`+0x40` → mailbox。机械推导，`_Static_assert` 钉死（§2） |
| 补丁 | `port/gx9/patches/34-boot-blockers.patch`（`a/src/fw.c`，**4 hunk**，12,619 B，sha256 `a3c3c841…`） |
| 编译 | `build/gx9/tree_boot`：**0 error / 10 warning**（全是上游既有）；release `NOVA.BIN` **602,548 B**、payload **603,964 B**、`_end 0x00B07DAC` / payload `0x00B081AC`；上限 `0x00B33000`，余量 `0x2B254` |
| 还要真机验什么 | ① `0x03E9F000` 那一带在运行期是否可写、mailbox 块是否落在 `FF` 空洞；② `0x062191A8` 是否就是 `key_scan` 的 `r0`、值是否随 DISP 变；③ 探测在真机上前 500 ms 内是否成功（`nova_boot.flags`）；④ 0x621933C 是否确实不随按键变化（反证） |

---

## 1. 源码语义与失败后果

### 1.1 `fw.c:602` — `0x01FC88BC & K_DISP`

**GX80 语义**（`repo/developer/src/fw.c`）：

```c
/* nova_entry(), 在建立任务之前 */
if ((*(volatile u32 *)0x01fc88bc) & K_DISP) return -100;   /* safe start: hold DISP. while the card mounts */
```

- `K_DISP = 0x800`（`src/plat.h:46`）。
- `0x01FC88BC` 是 `ST_KS`：`gx80_state.h:37` 注释 **"raw key-scan struct (task 14, rewritten every 10 ms by 0x164f82)"**。
  键任务把原始按键掩码写在 `[ST_KS]`（32 位）；NOVA 的 `key_after(u32 *ks)` 也读 `ks[0]`（`src/fw.c:199`），
  并在 `ks+0x26/0x2a` 读两个拨盘计数。
- 同一个字还有第二个消费者（`src/fw.c:487`，补丁后 554–562）：

```c
S.raw_keys_boot = p_peek32(0x01fc88bc);
if (S.raw_keys_boot & K_DISP) { … 持续 1 s … → nova_boot.safe = 1; stage = NB_SAFE; }
```

  即"开机时按住 DISP. 1 秒 = NOVA 留出（不进 hook、不装功能），只留 PC mailbox"。

**失败后果（GX9 上照抄 `0x01FC88BC`）**：

| 情形 | 后果 |
|---|---|
| 该地址未映射 | `nova_entry` 的**第一条**解引用就 data abort → 载荷每次卡启动都崩；loader 的 `loader_status.ret` 写不到，卡启动路径失败 |
| 该地址映射到别的固件数据 | 若该字恰好 bit 11（`0x800`）为 1 → `return -100`，**NOVA 永不启动**，且是"每次启动都返回 -100"的确定性失败 |
| 映射到会变的固件数据 | bit 11 随机为 1/0 → **间歇性不启动**（最坏的一类：看起来像卡/相机接触不良） |
| 等待循环里的读 | 同上；若值形态随机，可能 1 s 后误判 `NB_SAFE`，NOVA 留在外面只跑 mailbox |

所以这不是"安全启动功能缺失"，而是**启动阻塞**。而且 GX9 的 `0x01FC88BC` 位于 program 基址
`0x03E80000` 之下约 32 MB（`0x1EB7744`），既不是 GX9 的 RAM 窗口（`0x05000000..0x06500000`），也没有任何 GX9 证据支持它可读。

### 1.2 `fw.c:616` — `0x3F140..0x3F1C0` + `'DOOM'`

```c
/* nova_entry(), 仅当 first（冷启动/载荷重载）且 nova_standalone */
if (nova_standalone) {
    for (volatile u32 *q = (volatile u32 *)0x3f140; q < (volatile u32 *)0x3f1c0; q++) *q = 0;
    *(volatile u32 *)0x3f140 = 0x4d4f4f44u;   /* 'DOOM' LE */
}
```

- `nova_standalone = nova_is_payload`：**载荷构建（`-DNOVA_PAYLOAD`，即卡上的 `NOVA15.BIN`）为 1**，
  `NOVA.BIN`（PC 安装版）为 0。卡分发器加载的正是载荷 → **每次卡冷启动都会执行这段写**。
- `0x3F180` 是 `struct mailbox { req, done, cmd, a[4], ret; }`（`src/fw.c:414-416`），
  `mailbox_service()` 用它服务 PC 工具的 call(1)/file load(5)；`nova_inert_task` 也用它。
- `0x3F140` 是 **monitor block 的基址**（loader_status `0x3F100` + `0x40`），`0x3F180` 是 block + `0x40`；
  清 `0x3F140..0x3F1C0` 就是"payload 接管 monitor block"并留下 `'DOOM'` 标记。
  （`reports/nova-port-spec.md` §4.2 的地址表；GX80 侧这整块属于 loader 的 4 KiB 槽。）

**失败后果（GX9 上照抄 `0x3F140`）**：

| 情形 | 后果 |
|---|---|
| `0x3F140` 未映射 | 第一条 `str` 就 data abort，发生在 `acre_tsk` 之前 → **每次卡启动的载荷 entry 都崩**；loader 的 `str ret` 与尾调都到不了，卡启动不成立 |
| 恰好映射到别的 RAM | 把 128 B（`0x3F140..0x3F1C0`）清零并在 `0x3F140` 写 `'DOOM'` → 篡改未知固件数据，后果不可控 |
| 即使不崩 | PC 工具按 `0x3F180` 找 mailbox，也找不到（`NOVA.BIN` 模式不写这块，但载荷模式会写错地方） |

同样不是"功能缺失"：这是一条**无条件内存写**，在启动路径上。

---

## 2. `0x3E9F140` — 机械推导的证据链

### 2.1 GX80 的两个常量与关系（高置信）

| 项 | GX80 | 出处 |
|---|---|---|
| program 基址 | `0x00020000` | `out/gx80_dec/03_program.bin` 的链接基址 |
| loader 槽 | `0x3F000` = base + `0x1F000` | `reports/nova-port-spec.md` §4.2；`loader-hook.md` §2.3 |
| `loader_status` | **`0x3F100`** = 槽 + `0x100` | `gx80.h`（`{open_rc, bytes_read, ret, tries, user[4]}`）；`loader_v6_blob.bin` 末尾 32 B 全 0 |
| monitor block | **`0x3F140`** = `loader_status + 0x40` | `reports/nova-port-spec.md` §4.2（`fw.c` 原 `0x3f140`） |
| USB mailbox | **`0x3F180`** = block + `0x40` | `fw.c:416` `MB`；`nova-port-spec.md` §4.2 |
| 清零区 | `0x3F140..0x3F1C0` = block+0 .. block+0x80 | `fw.c` 原代码 |

### 2.2 GX9 的槽与 `loader_status`

| 项 | GX9 | 出处 / 验证 |
|---|---|---|
| program 基址 | `0x03E80000` | `out/gx9_dec/03_program.bin`；`reports/ram-accessor-v2.md` §1.1 |
| loader 槽 | **`0x03E9F000`** = base + `0x1F000` | `reports/loader-hook.md` §2.3；`port/gx9/loader_gx9.S:58` `SLOT_BASE 0x03E9F000` |
| `loader_status` | **`0x03E9F100`** = 槽 + `0x100` | `port/gx9/loader_gx9.S:59`；§1.4：代码+池 `.org 0x100` 后是 32 B 全 0 的 status（`:212-213`）；补丁 32 记录 `GX9_LOADER_SLOT/GX9_LOADER_STATUS` 并用 loader stub 的 `+0x120` 边界断言；本补丁再把 block 钉在 `status+0x40` |
| monitor block | **`0x03E9F140`** = `loader_status + 0x40` | 本补丁；§2.3 |
| USB mailbox | **`0x03E9F180`** = block + `0x40` | 本补丁；§2.3 |
| 清零区 | `0x03E9F140..0x03E9F1C0` | 本补丁（与 GX80 同 0x80 B） |

### 2.3 stub 池布局与不重叠

`port/gx9/loader_gx9.S` 的 288 B 镜像（`§1.4`）：

| 相对槽 | GX9 绝对地址 | 内容 |
|---|---|---|
| `+0x00..+0x63` | `0x03E9F000..0x03E9F063` | 100 B 指令 |
| `+0x64..+0x71` | `0x03E9F064..0x03E9F071` | `"a:\GX9LDR.BIN\0"` |
| `+0x74..+0x97` | `0x03E9F074..0x03E9F097` | 9 字文字池（6 个调用目标 + status/payload/magic） |
| `+0x98..+0xFF` | `0x03E9F098..0x03E9F0FF` | `FF` 填充 |
| `+0x100..+0x11F` | `0x03E9F100..0x03E9F11F` | **`loader_status`（32 B，全 0）** |
| `+0x120..+0x13F` | `0x03E9F120..0x03E9F13F` | 未被 stub 使用（32 B 间隔） |
| `+0x140..+0x1BF` | **`0x03E9F140..0x03E9F1BF`** | monitor block（本补丁的清零区，0x80 B） |
| `+0x1C0..` | `0x03E9F1C0..` | 槽内其余（本补丁不碰） |

三点结论：

1. **不覆盖正在执行的 loader**：块从 `+0x140` 起，stub 的代码+池到 `+0x97`、status 到 `+0x11F`，
   中间还有 `+0x120..+0x13F` 的 32 B 间隔。
2. **不覆盖 `loader_status`**：status 的末地址是 `0x03E9F11F`，块从 `0x03E9F140` 起。
3. **落在镜像的 `FF` 空洞里**：`out/gx9_dec/03_program.bin` 的文件偏移 `0x1F000..0x20000`（地址
   `0x03E9F000..0x03EA0000`，4 KiB）**逐字节全 `FF`**；GX80 的同一偏移（`0x3F000..0x40000`）也全 `FF`。
   复跑：

```python
g = open('out/gx9_dec/03_program.bin','rb').read()
d = open('out/gx80_dec/03_program.bin','rb').read()
assert g[0x1f000:0x20000] == b'\xff' * 0x1000   # GX9 槽 = 4 KiB FF
assert d[0x1f000:0x20000] == b'\xff' * 0x1000   # GX80 槽同形
```

### 2.4 置信度与边界

| 常量 | 值 | 等级 | 说明 |
|---|---|---|---|
| 槽基址 | `0x03E9F000` | high（静态） | 与 GX80 的 `base+0x1F000` 关系 + 同一 1 KiB 块哈希（`loader-hook.md` §2.3），且 4 KiB 全 `FF` |
| `loader_status` | `0x03E9F100` | medium-high | 这是**我们的 stub 自己**按 `槽+0x100` 关系写的（`loader_gx9.S`），不是官方结构；补丁 32 已把它记录为 loader 几何常量（`GX9_LOADER_STATUS`） |
| block / mailbox | `0x03E9F140` / `0x03E9F180` | **high（几何）** | 纯 `+0x40` 关系，两模型同一算式；本补丁用 3 条 `_Static_assert` 钉死 |
| 运行期可写 | — | **[D] 未证** | "`0x03E9F000` 一带是运行期可写 RAM"是所有 GX9 loader 补丁共同的前置假设（`loader-hook.md` §2.3），本补丁继承它；真机必须验（§7.1） |
| GX9 PC 工具约定 | — | **未定** | GX9 的 PC 工具体系还没建；`0x03E9F140` 是我们的保留块。没有工具用它时，写 `'DOOM'` 只是占位，无害 |

---

## 3. `0x621933C` 反汇编核对：为什么它不是键扫描字

### 3.1 "同一访问形态"应该长什么样

GX80 的访问链（`out/gx80_dec/03_program.bin`，基址 `0x00020000`）：

| 位置 | 指令 | 语义 |
|---|---|---|
| `0x1651D0` | `ldr r0,[pc,#0xc4]` → lit `@0x165298 = 0x01FC88BC` | 把 `ST_KS` 装进 `r0` |
| `0x1651D2` | `bl 0x164F7A` | 调 **key_scan**（high，`out/symbol_map.tsv`） |
| `0x164F7E` | `mov r4,r0` | key_scan 收到指针 |
| `0x16503A` | `str r1,[r4]` | **32 位**写键掩码到 `[ST_KS]` |
| `0x1651BC` / `0x16522A` / `0x165236` / `0x165248` | 多处 `ldr …,0x01FC88BC` | 同一字做 flag / 复制 struct |

GX9 的同一站点（`out/gx9_dec/03_program.bin`，基址 `0x03E80000`）：

| 位置 | 指令 | 语义 |
|---|---|---|
| `0x41B5C10` | `ldr r0,[pc,#0x2f0]` → lit `@0x41B5F04 = 0x062191A8` | 把 GX9 的对应字装进 `r0` |
| `0x41B5C12` | `bl 0x41B58A6` | 调 key_scan（`symbol_map` **high**：5/5 callee、同一 12+7 字状态复制尾、单调用者、位移站点） |
| `0x41B58AA` | `mov r4,r0` | key_scan 收到指针 |
| `0x41B59F0` | `str r1,[r4]` | **32 位**写键掩码到 `[0x062191A8]` |

再加上 NOVA 自己在 `key_after()` 里读 `ks[0]`、`ks[1]`，`key_tramp`（`tramp.S:6`）在
`0x41B5C12` 拿到的 `r0` 就是 `ks`——**正确的 GX9 键扫描基址是 `0x062191A8`**。

### 3.2 v3 候选的同偏移匹配是假对齐

`out/ram_candidates_v3.tsv:2` 的行：

```
0x1fc88bc  0x621933c  candidate  new  0x1651b2->0x41b5bf4
votes=1/1; align=0x78: F0x1651b2 `ldr r1,[pc,#0x6c]` (lit 0x1fc88bc)
               -> G0x41b5bf4 `ldr r1,[pc,#0x288]` (lit 0x621933c)
kind=literal,drel=0,portable; real=block 0x06219000 NOT in out/ram_reads (no readback)
```

逐条看 GX9 的 `+0x78`（`0x41B5C6C`）：

```asm
41b5c6c: ldr r1, [pc, #0x288]   ; lit @0x41b5ef8 = 0x0621933c
41b5c70: subs r1, #0x60         ; -> 0x062192dc (base + 0x134)
41b5c76: bl  0x41b5758          ; 另一个 callee
```

而 GX80 的 `+0x78`（`0x16522A`）是**复制 struct**：

```asm
16522a: ldr r1, [pc, #0x6c]     ; lit @0x165298 = 0x01fc88bc (base+0)
16522c: adds r1, #0x48          ; -> 0x01fc8904
16522e: add.w r0, r1, #0x40     ; -> 0x01fc8944
165232: blx  0x34fc4            ; memset/memcpy 0x40
```

两条指令虽然都是 `ldr r1,[pc,#imm]` + 字面量 + 立即数调整，但**逻辑站点不同**：GX9 在 `+0x78` 多了
一次 `bl 0x41b5758`（GX80 没有），所以函数的重编译让"同偏移"落在了不同的语义上。v3 的自动化规则
（同偏移、同助记符、同操作数形式）在这里失效。

### 3.3 `0x621933C` 真正是什么

1. 它是 **key_scan 内部另一个全局**：GX9 `0x41B58B0` `ldr r2,[pc,#0x200]` → lit `@0x41B5AB4 = 0x06219354`，
   `subs r2,#0x18` → **`0x0621933C`**；GX80 同位置 `0x164F84` `ldr r2,[pc,#0x2d4]` → lit `@0x16525C = 0x01FC89D8`。
   即 `0x621933C ↔ 0x1FC89D8`，而 `0x1FC89D8 = ST_KS + 0x11C`。
2. 它也是 accessor 里那个 `subs` 的来源：
   - GX80 `0x1651E8` lit `0x01FC89D8`，`subs #0x30` → `0x1FC89A8`，调 `0x164DC0`；
   - GX9 `0x41B5C42` lit `0x0621933C`，`subs #0x54` → `0x62192E8`，调 `0x41B56E6`。
   两者是同一逻辑的孪体，**字面量分别是 `ST_KS+0x11C` 和 `GX9 对应结构+0x194`，都不是键字本身**。
3. 因此 `0x621933C` 与 `0x062191A8` 相差 `0x194`，落在 key_scan 内部结构的另一处；把它当键字读，
   得到的不是按键掩码（真机应当表现为"按键时不变"）。

**结论：v3 的 `0x621933C` 是错误候选，未写进补丁。** 补丁里的 `_Static_assert(KEY_WORD_GX9 != 0x0621933C)`
就是防止以后有人"照着 v3 改回去"。

### 3.4 `0x062191A8` 的证据强度

| 证据 | 强度 |
|---|---|
| `0x1651D2`→`0x41B5C12` 位移站点（`out/hook_sites.tsv`，medium） | 站点唯一 |
| key_scan 函数映射 `0x164F82`→`0x41B58A6`（`out/symbol_map.tsv`，**high**） | 5/5 callee + 状态复制尾 + 单调用者 |
| 调用点 `r0` 字面量：`0x1FC88BC` → `0x062191A8` | 直接操作数 |
| key_scan 内 `str r1,[r4]`：`0x16503A` ↔ `0x41B59F0` | 同指令、同宽度（32 位）、同一字段 |
| `key_after()` 用 `ks[0]`、`ks[1]`、`ks+0x26/0x2a`；GX9 的 `r0` 就是 `ks` | 结构布局吻合 |
| **真机 RAM 回读** | **无**（`out/ram_reads` 37 块里没有 `0x06219000`；468 轮 live 采样也没覆盖） |

按铁律：**没有回读就不抬 high**。所以 `0x062191A8` 只作为 candidate 写进探测表，不作为常量信任（§4）。

---

## 4. 运行时探测 + fail-closed

### 4.1 设计（`src/fw.c`，`#if NOVA_FW == FWID_GX9_ID`）

```c
#define KEY_WORD_GX9    0x062191a8u   /* candidate */
#define KEY_PROBE_BAD   0x80000000u   /* 不在任何 K_* 掩码里，读侧按掩码会当"无按键" */
#define KEY_PROBE_TRIES 4
static u32 nova_key_word;             /* 0 = 未验证/禁用 */
static u32 key_probe_last; static u8 key_probe_tries;
```

`key_word_probe(a)`：

1. `v0 = *p; *p = 0x80000000`（哨兵）。
2. `dly_tsk(4) × 5` → ≥20 ms（键任务周期 ~10 ms，至少覆盖两个周期）。
3. 读 `v1`；**若仍等于哨兵** → 没有周期写者，恢复 `v0`，返回 0。
4. `dly_tsk(4)` 后再读 `v2`。
5. `v1`、`v2` 都必须满足 `key_mask_shape_ok()`：
   `!(v & 0x80000000) && !(v & ~0x0008BDFB)`。
   `0x0008BDFB` = 现有全部 `K_*` 位（`0x8BDF9`）+ 位 `0x02`（GX80 accessor 在同一字上
   `orr r0,#2` 的附属状态位，见 `0x1651FC`）。任何别的位 → 形态不合理 → 失败。
6. 通过 → 返回地址；失败 → 0（哨兵若被写者改掉则不回写，写者拥有该地址）。

**为什么用哨兵而不是"读一次看像不像"**：键字在"无按键"时就是 0，单看形态无法区分"真键字"
和"一块恰好为 0 的静态 RAM"。哨兵 + 周期改写证明的是"这个地址由固件的周期写者拥有"，
这比形态判断强一档；再叠加键掩码形态，才是"可用的候选"。

### 4.2 探测时机与重试

loader 可能在固件键任务起来之前就跑 `nova_entry`（注释原文："possibly long before the UI is up"），
所以探测**不在 entry 做一次就完**，而是在 `nova_task` 的等待循环里做：

```c
if (!nova_key_word && key_probe_tries < KEY_PROBE_TRIES &&
    (!key_probe_last || t - key_probe_last >= 120u)) {
    key_probe_last = t ? t : 1; key_probe_tries++;
    nova_key_word = key_word_probe(KEY_WORD_GX9);
    nova_boot.flags = (nova_boot.flags & ~3u) |
                      (nova_key_word ? 1u : (key_probe_tries >= KEY_PROBE_TRIES ? 2u : 0u));
}
S.raw_keys_boot = nova_key_word ? p_peek32(nova_key_word) : 0;
```

- 第 1 次在循环第一轮（紧接着任务启动），之后每 ≥120 ms 一次，最多 4 次（≈0.5 s 内）。
- 每次探测自身阻塞 ~24 ms（5×4 + 4），只在未验证时发生。
- 循环因 `fw_ready` 稳定 600 ms 而退出时，如果仍未验证：`flags bit1 = 2`（禁用）。

### 4.3 三个消费者与 fail-closed 语义

| 位置 | GX80（`#else`，原样） | GX9 |
|---|---|---|
| `nova_entry` 启动门 | `if (*(u32*)0x01FC88BC & K_DISP) return -100;` | **不门控**。未验证地址绝不能决定 `-100`；1 s DISP 保持由任务侧兜 |
| `nova_task` 等待循环 | `p_peek32(0x01FC88BC)` | 只有 `nova_key_word != 0` 才读；否则读 0（= 无按键） |
| `nova_boot.flags` | 只有 `fw<<8` | bit0=1 已验证；bit1=2 已禁用；0=还没验（前 ~0.5 s） |

**fail-closed 的具体含义**：

- 地址形态不合理 / 没有周期写者 / 写入的值不是键掩码 → **不读这个地址**，安全启动功能关闭，NOVA 正常启动。
- 错误地址**永远不会**导致 `-100` 或 `NB_SAFE`；最坏结果是"按住 DISP 不再能阻止 NOVA"（功能缺失），
  而不是"NOVA 永远不启动"（启动阻塞）。这正是两害相权。
- 代价：GX9 上"卡刚插进去的一瞬间就按住 DISP"不再在 entry 拦截；但任务启动后 1 s 的 DISP 保持仍然有效
  （探测成功后）。探测失败时这条通路整体关闭，是明确的降级。

### 4.4 残余风险

1. **假阳性**：某个错误地址既被周期写、又写出形态合法的掩码 → 探测通过。概率低（要求 10 ms 级写者 +
   值只在 `0x8BDFB` 位内），但不是 0。真机的 `0x41B58A6` 断点（`r0 == 0x062191A8`）是最终判据。
2. **位定义不同**：若 GX9 的键掩码用了 `0x0008BDFB` 之外的位，探测会失败 → 功能禁用。
   只有真机回读到实际位图后才允许放宽掩码；**禁止**为了"让它过"而放宽。
3. **探测写哨兵**：对候选地址有约 20–24 ms 的 `0x80000000` 扰动，读侧按 `K_*` 掩码看到的是"无按键"；
   每轮探测重复一次，最多 4 次。真键字在 10 ms 内被键任务改写回来。
4. **写错地址**：`0x062191A8` 若是别的结构，最多 4 次、每次 ≤20 ms 的哨兵写，然后恢复原值；
   地址在 GX9 RAM 窗口内且被固件自己当指针用过（`out/ram_reads` 无回读，但固件字面量存在），
   理论上映射存在。这个风险由"候选来自同一调用点"来约束。

---

## 5. 补丁 34

`port/gx9/patches/34-boot-blockers.patch`：`a/src/fw.c`，4 hunk，12,619 B，sha256 `a3c3c841…`。

| hunk | 行（原文件） | 内容 |
|---|---|---|
| 1 | `-413,7 +413,32` | monitor block / mailbox 几何宏（模型选择）+ 5 条 `_Static_assert` |
| 2 | `-476,21 +501,74` | 键字候选 + `key_word_probe()` + 两条 `_Static_assert`；`nova_task` 的 flags 初始化、120 ms×4 重试、按验证结果读取 |
| 3 | `-599,8 +677,14` | `nova_entry` 的 GX9 分支：**不**用未验证地址做 `-100` 门 |
| 4 | `-613,7 +697,7` | `0x3F140..0x3F1C0` + `'DOOM'` → `MB_BLOCK..MB_BLOCK_END` |

`_Static_assert` 清单（编译期门禁）：

```c
MB_BLOCK == MB_LOADER_STATUS + 0x40u        /* 两模型同一关系 */
MB_ADDR  == MB_BLOCK + 0x40u                /* mailbox = block + 0x40 */
MB_BLOCK >= MB_LOADER_STATUS + 0x20u        /* 不覆盖 loader_status */
/* GX9 only */
MB_BLOCK == 0x03E9F140u && MB_ADDR == 0x03E9F180u
MB_BLOCK_END <= 0x03EA0000u                 /* 留在 4 KiB FF 空洞内 */
KEY_WORD_GX9 ∈ [0x05000000, 0x06500000)     /* GX9 RAM 窗口 */
KEY_WORD_GX9 != 0x0621933C                  /* v3 误配，防止改回去 */
```

选择开关：`#if NOVA_FW == FWID_GX9_ID`。GX80（`-DFWID_MODEL=12`）走 `#else`，**原值原样**：
`0x01FC88BC`、`0x3F140`/`0x3F180`、entry 的 `-100` 门全部保留（§6.4 实测）。

---

## 6. 编译验证

### 6.1 流程（可复跑）

```bash
cd nova-gx9
rm -rf build/gx9/tree_boot                       # 可复跑：从主树重建副本（先备份 .patchgen）
cp -a build/gx9/tree build/gx9/tree_boot          # 副本；主树不动
sh port/gx9/apply_patches.sh build/gx9/tree_boot  # 全部补丁；20/30/31/32/33/pstyle 已在内，34 新应用
. tools/env.sh && export FW=12 OPT=-O2 KEEP=1
cd build/gx9/tree_boot && ./build.sh 0x00a13000
```

`apply_patches.sh` 输出：

```
  already  20-memmode-semantics.patch
  already  30-fwid-gx9.patch
  already  31-unhook-gx9.patch
  already  32-fwdisp-gx9.patch
  already  33-tcb-gx9.patch
  applied  34-boot-blockers.patch
  already  pstyle_romdesc_gx9.patch
apply_patches: 1 applied, tree=build/gx9/tree_boot
```

再跑一遍 → `0 applied`（幂等）。

### 6.2 结果

| 项 | 数值 |
|---|---|
| `error:` | **0** |
| `warning:` | **10**（与补丁前同一组上游 `unused-but-set`：`lease_n`、`fn_saved_u`、`was_open`、`as_any_t` 等；新代码 0 warning） |
| release `NOVA.BIN` | **602,548 B**（补丁前 602,364，+184） |
| release payload `GX80LDR_nova.BIN` | **603,964 B**（补丁前 603,764，+200） |
| release `_end` | **`0x00B07DAC`**（payload `0x00B081AC`） |
| test `NOVA.BIN` / payload | **607,668 B / 609,084 B** |
| test `_end` | **`0x00B099AC`**（payload `0x00B09FAC`） |
| 上界（memplan `slot_end`） | `0x00B33000`；余量 **`0x2B254`**（release）/ `0x2AE54`（payload） |

### 6.3 链接产物里的常量（不是源码字面，是机器码）

`llvm-objdump -d --triple=thumbv7a-none-eabi`（`out/novap.elf`、`out/nova.elf`）：

| 检查 | 结果 |
|---|---|
| 键字候选 | `nova_task` `+0xb6`：`movw r4,#0x91a8` / `movt r4,#0x621` = **`0x062191A8`** |
| 哨兵 | `mov.w r0,#0x80000000`，随后 `ldr r9,[r4]` / `str r0,[r4]` |
| 探测等待 | 连续 5 × `movs r0,#4` + `blx`（`dly_tsk|1 = 0x41B2F35`），再 1 次 `dly_tsk(4)` |
| 形态掩码 | `movw r1,#0x4204` + `movt r1,#0xfff7` → `0xFFF74204` = `~0x0008BDFB`；`orrs r0,r6`（v1\|v2）后 `tst r0,r1` |
| 重试计数 | `ldrb r2,[key_probe_tries]; cmp #3; bhi`（4 次后停），`subs t-last; cmp #0x78`（120 ms） |
| mailbox 清零 | `nova_entry +0x174`：`movw r0,#0xf140` / `movt r0,#0x3e9` → **`0x03E9F140`**；`add.w r3,r0,#0x80`；循环 `str r1,[r2],#4`；最后 `movw/movt r1,#0x4d4f4f44` → `str [r0]` |
| mailbox 结构 | `mailbox_service`：`movw r4,#0xf180` / `movt r4,#0x3e9` → **`0x03E9F180`** |
| 旧常量 | 没有 `movw #0x88bc` + `movt #0x1fc`（`0x01FC88BC`）、没有 `movw #0x933c` + `movt #0x621`（`0x0621933C`）、没有 `#0xf1c0`；`0xf140` 只以 `movw #0xf140` + `movt #0x3e9` 的 GX9 组合出现（旧的 GX80 `0x3F140` 没有 `movt #0x3e9` 配对） |

> 说明：常量以 `movw/movt` 编码，**不能**用"在 .BIN 里搜 4 字节"来判定；本报告用的是 ELF 反汇编。
> 反汇编证据在 `.patchgen/{payload_thumb_final.dis,release_thumb.dis}`。

### 6.4 GX80 回归（同一份源码）

`clang <CF> -DFWID_MODEL=12 -DNOVA_PAYLOAD -c src/fw.c`：

| 模型 | 键字 | mailbox | GX9 常量 |
|---|---|---|---|
| GX9（默认） | `0x062191A8` + 探测 | `0x03E9F140/0x03E9F180` | 有 |
| GX80（`-DFWID_MODEL=12`） | `0x01FC88BC`（`movw #0x88bc` + `movt #0x1fc`，入口/任务两处） | `0x3F140`（`movw #0xf140`，无 `0x3e9`） | **0**（无 `0x91a8`/`0x621`、无 `movt #0x3e9`） |

即 `#else` 分支逐字保留上游行为，GX9 常量不会漏进 GX80 构建。

### 6.5 只改该改的文件

Python 哈希比对 `build/gx9/tree/src` vs `build/gx9/tree_boot/src`：**84 个文件、名字集合相同，
只有 `fw.c` 不同**（`d99c6b37…` → `486cac44…`）。主树 `build/gx9/tree` 与 `repo/` 未被写。

> 工具坑：本机 MSYS 的 `diff.exe`（winuxcmd）输出的 unified diff **hunk 计数错误**
> （`@@ -475,6 @@` 却带 13 行旧上下文），`patch` 直接拒绝。补丁是用 Python `difflib` 生成、
> 并逐 hunk 校验 old/new 行数后写出的；`patch -p1 --dry-run` 与 `apply_patches.sh` 均通过。

---

## 7. 真机验证方法

### 7.1 mailbox（`0x03E9F140 / 0x03E9F180`）

准备：GX9 卡 = `GX9LDR.BIN`（分发器，链在 `0x00A13000`）+ `NOVA15.BIN`；能读 RAM 的调试通道
（优先用项目里的 `port/gx9/ram_probe.py`，或在 `nova_entry` 下断点单步）。

1. **写前基线**（卡刚插入、payload 还没跑时）：读 `0x03E9F140..0x03E9F1C0`，冷启动后应全 `FF`
   （若 RAM 保留了上次开机的值，则至少应与"上次 payload 写后"一致，而不是随机值）；读
   `0x03E9F100..0x03E9F11F`，应为 loader 刚写的 `{open_rc, bytes_read, ret=?, tries}`。
2. **入口观察**：断在 `nova_entry`（`out/nova.sym` 里的 `nova_entry`，本次构建 `0x00A13008`），
   单步过清零循环；确认 `r0/r1/r2` 走到 `0x03E9F140..0x03E9F1C0`，最后停在 `0x03E9F1C0`。
3. **写后回读**：`0x03E9F140 == 0x4D4F4F44`；`0x03E9F144..0x03E9F1BF == 0`；
   `0x03E9F180..0x03E9F19B`（mailbox 7 字）== 0。
4. **不误伤 loader**：`0x03E9F000..0x03E9F0FF` 的代码+池、`0x03E9F100..0x03E9F11F` 的 status
   在清零前后逐字节不变；loader 的 `ret` 应等于 `nova_entry` 返回的任务 id（>0）。
5. **失败判定**：若第 2 步 data abort，或第 1 步发现 `0x03E9F000` 一带不可读/不可写，说明
   "GX9 loader 槽是运行期可写 RAM"这个 [D] 假设不成立——问题不在 mailbox 常量，整条 SD 卡启动路线要重审。
6. **PC 工具**：当前没有 GX9 PC 工具；将来做时，约定就是 block `0x03E9F140`、mailbox `0x03E9F180`。

### 7.2 键扫描字（`0x062191A8`）

1. **静态断点（最硬）**：断在 `key_scan` 入口 `0x41B58A6`，`r0` 必须是 **`0x062191A8`**；
   再断在 `0x41B59F0`（`str r1,[r4]`），`r4 == 0x062191A8`，`r1` 是 32 位键掩码，约每 10 ms 一次。
   也可断在 `0x41B5C12`（`bl key_scan`），`r0` 同上。
2. **回读**：无按键时读 `0x062191A8`（u32），应为 0 或仅有 `0x0008BDFB` 内的位；
   按住 DISP. → bit `0x800` 置 1；松开 → 清 0。用 `ram_probe.py`：

```bash
python port/gx9/ram_probe.py --read 0x062191a8 --wide
python port/gx9/ram_probe.py --watch --interval 0.05 --seconds 20 \
    --addr 0x062191a8 --addr 0x0621933c
```

3. **反证 v3**：同样按住/松开 DISP，`0x0621933C` 应**不随按键变化**（它是 key_scan 内部结构，
   不是键字）。若它反而随按键变，说明第 3 章的反汇编判读有误——把真机值写回报告再改。
4. **拨盘**（顺带）：NOVA 的 `key_after()` 用 `ks+0x26/0x2a` 读两个拨盘计数。GX9 的 key_scan
   在 `r4` 上只看到 `strb`、没看到 GX80 那组 `strh [r4,#0x26/#0x2a]`，字段可能整体后移了 8 B。
   转拨盘时读 `0x062191A8+0x26/+0x2a` 与 `+0x2e/+0x32`，看哪一对在变——这会影响菜单拨盘，
   但**不影响启动**，本轮未改。
5. **探测结果**：读 `nova_boot`（`out/nova.sym` 里的全局，结构见 `src/fw.c:38`）的 `flags`：
   - `flags & 3 == 1`：探测通过（真机键字就是 `0x062191A8`）；
   - `flags & 3 == 2`：探测失败 → 安全启动功能已禁用（预期 fail-closed）；
   - `0`：还在前 ~0.5 s 的重试窗口内。
6. **行为验证**：
   - `flags&3==1` 时，按住 DISP. 插卡/开机：1 s 后 `nova_boot.stage == NB_SAFE (9)`、`safe == 1`，
     没有装任何 hook（NOVA 不出来）；
   - 不按键：正常进 `NB_RUNNING/READY`，`flags&3==1`；
   - `flags&3==2` 时按住 DISP.：NOVA 正常启动（这是设计好的降级，不是 bug）。
7. **探测失败时怎么办**：不要绕过探测。先抓 `0x41B58A6` 的 `r0` 与 `0x062191A8` 的回读值：
   - `r0` 不是 `0x062191A8` → 说明 GX9 版本/布局不同，按真机 `r0` 更新候选；
   - `r0` 是但它不被 10 ms 周期写 → 可能键任务在探测窗口内还没起，或该版本换了写者；
   - 值形态超出 `0x0008BDFB` → 按回读位图更新掩码（必须附回读证据）。
   改完重跑 §6，并在报告里记下真机值。

---

## 8. 残余与未证（如实）

| 项 | 状态 | 影响 |
|---|---|---|
| `0x03E9F000` 一带运行期可写 | **[D] 未上机** | 与所有 GX9 loader 补丁同一前置假设；不成立则整条卡启动路线不成立（不只是 mailbox） |
| GX9 PC 工具使用 `0x03E9F140/0x03E9F180` | **未定** | 没有 GX9 工具；写 `'DOOM'` 只是占位，无害 |
| `0x062191A8` 是运行期真键字 | **candidate（静态强）** | 由运行时探测兜住；真机断点/回读可定案 |
| GX9 键掩码位图 | 假定同 GX80 | 超出 `0x0008BDFB` 的位会让探测失败（功能禁用）；只有回读才能放宽 |
| 探测假阳性 | 低概率 | 错误地址同时满足"周期写 + 形态合法"才会发生；真机断点是终审 |
| 拨盘字段 `+0x26/+0x2a` 是否随 GX9 后移 | 观察，未改 | 只影响菜单拨盘，不影响启动；需真机回读确认 |
| GX9 邮箱/键字之外的 GX80 常量 | 不在本任务 | 仍按 `reports/fwdisp-gx9.md` §6 的清单逐条推进 |

> 本轮写域只有 `build/gx9/tree_boot/`、`port/gx9/patches/`、本报告；`_todo.json` 的 T71 未改状态
> （台账收口由 lead 做）。

---

## 9. 证据与文件

### 9.1 产物

| 文件 | 内容 | sha256 |
|---|---|---|
| `port/gx9/patches/34-boot-blockers.patch` | 12,619 B，1 文件 / 4 hunk | `a3c3c84181064af03e6e2e653add9ef85023dc33bd9cfe0aa52bb9d56d9f9252` |
| `build/gx9/tree_boot/src/fw.c` | 补丁后源码 | `486cac44e54d83e3053fb9351333e93a936f3a2d32d75858a434bb86ccda1b17` |
| `build/gx9/tree/src/fw.c`（对照，未改） | 补丁前源码 | `d99c6b3717adbd14612a410f735b5b48cb7cd02904d88b811aff776fb5398caa` |
| `reports/boot-blockers.md` | 本报告 | — |

### 9.2 `build/gx9/tree_boot/.patchgen/`

| 文件 | 内容 |
|---|---|
| `edit_fw.py` | 从补丁前 `fw.c` 生成补丁后 `fw.c`；每处替换断言"恰好 1 次" |
| `fw_final.diff` | Python `difflib` 生成的 unified diff（4 hunk，计数已校验） |
| `payload_thumb_final.dis` / `release_thumb.dis` | 链接后 ELF 的 Thumb 反汇编（常量与探测证据） |
| `fw_g80pay.o` / `fw_g80pay.dis` | `-DFWID_MODEL=12` 的 GX80 回归对象/反汇编 |
| `payload.dis` | 未加 `--triple=thumb` 的版本（含 `<unknown>`，仅作对照，不用于结论） |

### 9.3 只读证据

| 证据 | 内容 |
|---|---|
| `out/ram_candidates_v3.tsv:2` | v3 的 `0x1fc88bc→0x621933c`，`candidate`，`votes=1/1`，无回读 |
| `out/symbol_map.tsv:2` | `key_scan 0x164f82→0x41b58a6`，**high**（5/5 callee、单调用者、状态复制尾） |
| `out/hook_sites.tsv:2` | `key_site 0x001651d2→0x041b5c12`，medium（站点唯一） |
| `out/gx9_dec/03_program.bin` | 链接基址 `0x03E80000`；`0x1F000..0x20000` 全 `FF` |
| `out/gx80_dec/03_program.bin` | 链接基址 `0x00020000`；同偏移全 `FF` |
| `port/gx9/loader_gx9.S:58-59,212-213` | `SLOT_BASE 0x03E9F000`、`LOADER_STATUS 0x03E9F100`、`.org 0x100` + 32 B 0 |
| `reports/loader-hook.md` §2.3 | GX9 槽 = program + `0x1F000`，同一 FF 空洞 |
| `reports/nova-port-spec.md` §4.2 | GX80 `0x3F100/0x3F140/0x3F180/0x3F1C0` 的语义表 |
| `reports/fwdisp-gx9.md` §5.4 | 本任务的前置结论（两处常量仍在） |
| `src/gx80_state.h:37` | `ST_KS 0x01fc88bc`（task 14，每 10 ms 重写） |
| `src/tramp.S:6` | `key_tramp` 在 `0x41B5C12` 收到 `r0 = 固件键结构` |

### 9.4 真机待验 → 与 §7 对应

| # | 验什么 | 判据 |
|---|---|---|
| 1 | `0x03E9F140` 块可写、在 FF 空洞内 | 写前全 FF；写后 `'DOOM'`；loader stub/status 不变 |
| 2 | `0x062191A8` 是 key_scan 的 `r0` | 断点 `0x41B58A6` 的 `r0`；`0x41B59F0` 的 `r4` |
| 3 | 键掩码随 DISP 变 | 按住/松开 `0x800` 位 |
| 4 | 探测成功/失败可见 | `nova_boot.flags & 3` |
| 5 | 安全启动行为 | 按住 DISP 1 s → `stage == NB_SAFE`，无 hook |
| 6 | 0x621933C 反证 | 按键时该字不变 |

---

**一句话**：`0x3F140 → 0x03E9F140`（mailbox 同 +0x40 → `0x03E9F180`）是机械关系，补丁直接落地并用 5 条
`_Static_assert` 钉死；`0x01FC88BC` 的 GX9 键字经反汇编核对是 **`0x062191A8`**（v3 的 `0x621933C` 是
`key_scan` 内部结构，已拒绝），但仍只到 candidate，所以补丁改成 **运行时哨兵探测 + 形态校验 + 4 次重试 +
fail-closed**：地址不可信时安全启动功能关闭，NOVA 照常启动，绝不让错误地址把启动卡死。
