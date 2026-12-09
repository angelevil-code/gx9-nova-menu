# `sub==0` 的 9 行能不能真正提交？—— 闸门语义 + 合成 sub 表可行性 + 最小实验

> 2026-12-09 · 子任务 `sub-zero-revive` · **纯离线**：没有连相机、没有写任何固件/RAM/卡。
> 只读输入：`out/gx9_dec/03_program.bin`（GX9 V1.5，基址 `0x03E80000`，sha256 `72f1c906…`）、
> `out/ramdump/*.BIN`（GXRM 稀疏 dump，共 12 份，其中 11 份含页 0 行表）、
> `out/ghidra/gx9_b3e8/functions.json` + 反编译、`out/menu-draw/refs.json`、既有报告
> `reports/page0-map-2026-12-09.md` / `l2-commit-2026-12-09.md` / `menu-draw-2026-12-09.md` / `menu-retry.md`。
> 新增：本报告 + `out/sub-zero-revive/`（7 个只读脚本，含一个 Unicorn 离线验证器）。
> 未改动：`port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、卡包。
> 证据等级：**A** = 指令/字节级（可复算）· **B** = 强推断（链路确定，但需真机或二选一）· **C** = 推断 · **未证** = 没有证据。

---

## 0. 一页纸（先看这张表）

| 问题 | 答案 | 等级 |
|---|---|---|
| `sub` 被闸门当成什么 | **“值表指针”**。level-2 时先 `lookup(页行表, item)` 取该行 `+4` 的 u32 作为 sub，再把 sub 当 `ushort*` 扫一张 8 B/项的值表 | **A** |
| 值表条目格式 | `{u16 value; u8 state; u8 type; u32 0}` 共 **8 B**；`state==4`（字节 `+2`）才可选；`value==0xFFFF` 是终止符 | **A** |
| 遍历终止/越界 | `0x0413C810` 只认 `0xFFFF` 终止符，**没有长度/上界检查**；找不到终止符就一路 `+8` 读下去，直到撞上未映射地址（真机=数据异常） | **A** |
| 9 行里几行是“值行” | **只有 2 行**：`0x02` Picture Size、`0x7C` 4K PHOTO 有读 `G_VAL` 的 case 体；`0x46/0x55` 是 action（不读值），`0x32/0x47/0x53/0x84/0x13` 是默认 no-op（不写） | **A** |
| 合成 sub 表可行吗 | **对 0x7C 可行（离线已证）**；对 0x02 技术可行但值语义是打包码，不建议首飞；对另外 7 行**没有意义**（case 体本来就不写） | **A（0x7C 门禁+case 体）/ B（0x02 值语义）** |
| 表要多大 | 3 项 = **24 B**（2 个值 + `0xFFFF` 终止项），8 字节对齐即可 | **A** |
| 放哪 | **首选 `0x03E9F200`**（program 段 FF 空洞，同一 1 MB 段里有 case 体实际写的设置块 `0x03EAF000`；同段的 `0x03E9F098` 是载荷的 stub 槽，设计为运行时写入/执行，真机未证）；`0x04757800` 可作次选；`0x00A13000+` 只保证“载荷自己调”的场景 | **B+（映射/可写）/ 未证（4 KB 页粒度权限）** |
| 改 `sub` 会被重算覆盖吗 | **不会**。整张菜单模型只在**启动期一次 memcpy** 从模板 `0x0472E69C` 拷来；运行期引用页 0 表的 64 个函数**只写 state(+2)**；页 0 表的 64 个引用者里唯一的 `+4` 写落在 `FUN_04138B9A`，写的是另一张表 `0x05EB6DA0`；通用 sub 写手 `0x0413CAEE` 在指令级只有 1 个调用点；11 份真机 dump 的页 0 表 sub 与模板**逐字节相同** | **A（负面证据 + 真机 dump）** |
| 改完怎么恢复 | 写回 `0x05EB0994 = 0` 即可；**即使不写回，重启也会被启动期 memcpy 还原**（这是 RAM-only 改动的天然回滚） | **A** |
| 最小实验 | 0x7C：表 `{0,4},{3,4},{FFFF}` → 写 `sub=0x03E9F200` → poke G_BLOCK（page 0/item 0x7C/value/level 2/table `0x05EB08E0`）→ `p_call(0x04270043)` → 读 `eep+0x88` bit9（**不是** mirror；mirror 会被刷新清掉） | **A（离线）/ B（真机）** |

**一句话**：闸门把 `sub` 当值表指针；合成一张 24 B、带 `0xFFFF` 终止符的值表就能让 `0x7C` 的 level-2 case 体真正执行——离线已用真固件字节证通；但 9 行里只有 2 行是“值行”，剩下 7 行不是 sub 能救的。

---

## 1. 闸门到底怎么用 `sub`（A 级反汇编）

### 1.1 调用链（从按键到闸门）

```
SET / navv 的写通道
  └─ poke G_BLOCK{+0 page=0, +2 item, +4 value, +0xA level=2, +0xC table=0x05EB08E0}
  └─ p_call(0x04270043)                    ◀ level-2 分派器 0x04270042
       └─ page 0 → 0x0426E066               ◀ 页 0 的 level-2 handler
            ├─ 0x0426E06E  bl 0x0413F8BE    ◀ 闸门包装（读 G_BLOCK 四个字段）
            │     └─ 0x0413F890(level, table, item, value)
            │          ├─ level==2: sub = 0x0413C7F2(table, item)
            │          └─ 0x0413C810(sub, value)  → 1 才放行
            ├─ 0x0426E074  bne 0x426E0C8    ◀ 闸门返回非 0 = 拒
            └─ 放行后：ip = item-2 → 跳表 0x0426E0D8 → case 体
```

`G_BLOCK` = `0x0613B0E0`，字段：`+0` page(u8) · `+2` item(u16) · `+4` value(u16) · `+0xA` level(u8) · `+0xC` table(u32)。
页 0 行表 = **`0x05EB08E0`**（32 行 + `0xFFFF`），行格式 `{u16 id; u8 state; u8 type; u32 sub}`。

### 1.2 `0x0413C7F2`：`lookup(table, key) -> u32 @ +4`

原始字节（`out/gx9_dec/03_program.bin`，偏移 = 地址 − `0x03E80000`）：

```asm
0413C7F2  0028        cmp     r0, #0
0413C7F4  05d0        beq     0x413C802            ; table==NULL → 返回 0
0413C7F6  4ff6ff73    movw    r3, #0xFFFF
0413C7FA  04e0        b       0x413C806
0413C7FC  8a42        cmp     r2, r1               ; *p == key ?
0413C7FE  01d1        bne     0x413C804
0413C800  4068        ldr     r0, [r0, #4]         ; ← 命中：返回 +4 的 u32
0413C802  7047        bx      lr
0413C804  0830        adds    r0, #8               ; 下一项（8 B/项）
0413C806  0288        ldrh    r2, [r0]
0413C808  9a42        cmp     r2, r3
0413C80A  f7d1        bne     0x413C7FC            ; *p != 0xFFFF → 继续
0413C80C  0020        movs    r0, #0               ; ← 终止符：返回 0
0413C80E  7047        bx      lr
```

语义：

```
lookup(table, key):
    if table == NULL: return 0
    p = table
    while *p != 0xFFFF:
        if *p == key: return *(u32*)(p+4)
        p += 8
    return 0
```

**关键点**：`sub` 就是行里 `+4` 的 u32，函数把它原样返回，不做任何校验、不加减基址、不当索引。所以它是一个**绝对地址**（32 位指针）。

### 1.3 `0x0413C810`：`available(table, value) -> state==4 ? 1 : 0`

```asm
0413C810  10b5        push    {r4, lr}
0413C812  0024        movs    r4, #0
0413C814  0028        cmp     r0, #0
0413C816  0bd0        beq     0x413C830            ; table==NULL → 返回 0
0413C818  4ff6ff73    movw    r3, #0xFFFF
0413C81C  0288        ldrh    r2, [r0]
0413C81E  9a42        cmp     r2, r3
0413C820  05d0        beq     0x413C82E            ; 0xFFFF → 返回 0
0413C822  8a42        cmp     r2, r1               ; *p == value ?
0413C824  05d1        bne     0x413C832            ; 不等 → p += 8
0413C826  8078        ldrb    r0, [r0, #2]         ; ← state 字节
0413C828  0428        cmp     r0, #4
0413C82A  00d1        bne     0x413C82E            ; state != 4 → 返回 0
0413C82C  0124        movs    r4, #1
0413C82E  2046        mov     r0, r4
0413C830  10bd        pop     {r4, pc}
0413C832  0830        adds    r0, #8
0413C834  f2e7        b       0x413C81C
```

语义：

```
available(table, value):
    if table == NULL: return 0
    p = table
    while *p != 0xFFFF:
        if *p == value:
            return (*(u8*)(p+2) == 4) ? 1 : 0     ; 找到就立刻返回，不再往下扫
        p += 8
    return 0
```

**终止符**：`u16 == 0xFFFF`（在条目 `+0`）。**越界**：没有长度参数、没有上界比较，也没有页边界检查——表里没有 `0xFFFF` 就会一直读下去，直到撞上未映射地址（真机上是 data abort）。离线反例见 §5.1 第 5 项。

### 1.4 `0x0413F890`：level 决定 `sub` 用不用

```asm
0413F890  70b5        push    {r4, r5, r6, lr}
0413F892  0124        movs    r4, #1
0413F894  1d46        mov     r5, r3               ; r5 = value
0413F896  0128        cmp     r0, #1
0413F898  0b46        mov     r3, r1               ; r3 = table
0413F89A  02d0        beq     0x413F8A2            ; level==1
0413F89C  0228        cmp     r0, #2
0413F89E  0cd1        bne     0x413F8BA            ; 其它 level → 直接返回 1
0413F8A0  02e0        b       0x413F8A8
0413F8A2  1146        mov     r1, r2               ; level==1: r1 = item
0413F8A4  1846        mov     r0, r3               ;          r0 = table
0413F8A6  04e0        b       0x413F8B2
0413F8A8  1146        mov     r1, r2               ; level==2: r1 = item
0413F8AA  1846        mov     r0, r3               ;          r0 = table
0413F8AC  fcf7a1ff    bl      0x413C7F2            ; sub = lookup(table, item)
0413F8B0  2946        mov     r1, r5               ; r1 = value
0413F8B2  fcf7adff    bl      0x413C810            ; available(sub, value)
0413F8B6  00b9        cbnz    r0, 0x413F8BA
0413F8B8  0024        movs    r4, #0
0413F8BA  2046        mov     r0, r4
0413F8BC  c2e7        b       0x413F844        ; epilogue: pop {r4,r5,r6,pc}
```

**三种 level 的精确语义**：

| level | 判定 | `sub` 用吗 |
|---:|---|---|
| 0（读当前值） | 直接 `return 1`（**不检查**） | 不用 |
| 1（打开原生界面） | `available(table, **item**)`：行本身在表里且 state==4 | **不用** |
| 2（提交） | `available(lookup(table, item), **value**)` | **用** |
| ≥3 | 直接 `return 1` | 不用 |

> 这也解释了为什么现有实现“按 SET 只能打开原生界面”：level-1 只查行 state（这些行都是 4），所以永远放行；level-2 要查 sub，sub==0 就必拒。
>
> 另一个容易忽略的点：**level-2 不检查行 state**（`lookup` 不看 `+2`，只看 id）。所以即使行被置灰（state 1/2/3），只要 sub 指向一张含该 value 且 state==4 的值表，level-2 仍然放行。

`0x0413F8BE` 包装层（A）：

```asm
0413F8BE  3248        ldr     r0, [pc, #0xc8]      ; lit@0413F988 = 0x0613B0E4 (G_VAL)
0413F8C0  70b5        push    {r4, r5, r6, lr}
0413F8C2  0024        movs    r4, #0
0413F8C4  0388        ldrh    r3, [r0]             ; value
0413F8C6  801e        subs    r0, r0, #2           ; 0x0613B0E2 (G_ITEM)
0413F8C8  0288        ldrh    r2, [r0]             ; item
0413F8CA  0a30        adds    r0, r0, #0xa         ; 0x0613B0EC (G_TBL)
0413F8CC  0168        ldr     r1, [r0]             ; table
0413F8CE  801e        subs    r0, r0, #2           ; 0x0613B0EA (G_LEVEL)
0413F8D0  0078        ldrb    r0, [r0]             ; level
0413F8D2  fff7ddff    bl      0x413F890
0413F8D6  10b9        cbnz    r0, 0x413F8DE
0413F8D8  65f041fe    bl      0x41A555E            ; ← 拒的时候调“失败副作用”
0413F8DC  0124        movs    r4, #1               ; ← r4 = 1
0413F8DE  2046        mov     r0, r4
0413F8E0  b0e7        b       0x413F844        ; pop {r4,r5,r6,pc} → 返回 1（= 拒）
```

### 1.5 失败路径：**静默成功**

```
0x0426E06E  bl 0x0413F8BE        ; 拒 → r0 = 1
0x0426E072  cmp r0, #0
0x0426E074  bne 0x426E0C8        ; r0 != 0 → 拒
0x0426E0C8  b   0x426E8B0
0x0426E8B0  b   0x426EA3A       ; ← pop {...,pc}，r0 仍是 1
```

`0x0426EA3A` 只有一条 `pop.w {r4,r5,r6,r7,r8,sb,sl,fp,ip,pc}`，**不做任何写入、不调 MenuRefreshStates**，返回 `r0=1`。分派器的调用方看到“成功”，所以表现为**静默成功**（按 SET 没反应、也没有错误提示）。

放行后的成功收尾 `0x0426E81A`：

```asm
0426E81A  bl 0x413E53A          ; MenuRefreshStates（~250 个 per-feature 更新器）
0426E81E  bl 0x41AFE5E          ; apply/刷新
0426E822  pop.w {...}
0426E826  movs r0, #1
0426E828  b.w  0x4265858        ; 置“菜单脏/结果”位
```

### 1.6 值表格式（用真机 dump 复核）

页 0 的 23 张非空值表逐项格式**完全一致**（`out/sub-zero-revive/dump_tables.py` 可复跑）：

```
条目 n:  +0 u16 value | +2 u8 state | +3 u8 type | +4 u32 (总为 0)      ; 8 B
终止项:  0xFFFF 00 00 00 00 00 00 00
```

实例（页 0 / `0x05EB1BD0` Self Timer，真机 `GX9RAM_full.BIN`）：

```
+00  01 00 04 01 00 00 00 00   {value=1, state=4, type=1, sub=0}
+08  02 00 04 01 00 00 00 00   {value=2, state=4, type=1, sub=0}
+10  03 00 04 01 00 00 00 00   {value=3, state=4, type=1, sub=0}
+18  FF FF 00 00 00 00 00 00   terminator
```

`state` 的其它取值：`1`=隐藏/不可用（例：Quality 的 `0006/0007`、i.Resolution 的 `0003`），`2/3`=可见但不可选（`0x0413C85C` 接受 2/3/4，`0x0413C88A` 只认 4）。**闸门只认 4**。

---

## 2. 9 行里只有 2 行是“值行”（A）

按 `reports/page0-map-2026-12-09.md` 的跳表与 case 体复核：

| id | 名称 | case 体 | case 体读 `G_VAL` 吗 | 合成 sub 能救吗 |
|---|---|---|---|---|
| `0x0002` | Picture Size | `0x0426E372` | **读**（`ldrh r1,[r4]` → setter `0x04016332`） | 技术可行；值是打包码（`[11:8]`=aspect），**首飞不建议** |
| `0x007C` | 4K PHOTO | `0x0426E92E` | **读**（`ldrh r0,[r4]`，分支 1/7，其余走 `0x0401E3A6`） | **可以，最小实验选它** |
| `0x0046` | Flash | `0x0426E786` | 不读；`bl 0x413F16C` 后尾跳 `0x42DE734`（UI） | 不行（action，没有值字段） |
| `0x0055` | Highlight Shadow | `0x0426E7A4` | 不读；`bl 0x413F16C` 后尾跳 `0x42A8C60`（UI） | 不行（action） |
| `0x0032` | Photo Style | `0x0426E814`（默认） | 不读 | 不行（no-op） |
| `0x0047` | Time Lapse Shot | `0x0426E814` | 不读 | 不行（no-op） |
| `0x0053` | Stop Motion Animation | `0x0426E814` | 不读 | 不行（no-op） |
| `0x0084` | Bracket | `0x0426E814` | 不读 | 不行（no-op） |
| `0x0013` | Multi Exp. | `0x0426E814` | 不读 | 不行（no-op） |

> 对照：`0x001F` Filter Settings 的 sub **不是** 0，但它也命中默认目标 `0x0426E814`，level-2 只做成功收尾、什么也不写——说明“过闸门”≠“有值可提交”。

**结论**：想让“9 行都真正可提交”这件事本身不成立：
- **2 行**（`0x02`/`0x7C`）是“值行”，合成 sub 有意义；
- **2 行**（`0x46`/`0x55`）是 action，正确行为就是打开原生界面（level-1，已实现）；
- **5 行**（`0x32/0x47/0x53/0x84/0x13`）是 no-op，没有可提交的字段（原生界面 level-1 才是它们的语义）。

---

## 3. 合成 sub 表：可行，但只对值行有意义

### 3.1 表要多大、长什么样

**24 B**（3 项 × 8 B），8 字节对齐：

`{0,4}` + `{3,4}`（用于“客观回读”实验，value=3 会写 eep bit9=1；**3 不是原厂枚举值**，只是“bit0=1 且不被 1/7 特判拦截”的测试值，原厂值域未证）：

```
00 00 04 01 00 00 00 00 | 03 00 04 01 00 00 00 00 | FF FF 00 00 00 00 00 00
```

`{1,4}` + `{7,4}`（case 体里仅有的两个“屏幕命令”值，见 §4 R6）：

```
01 00 04 01 00 00 00 00 | 07 00 04 01 00 00 00 00 | FF FF 00 00 00 00 00 00
```

规则：
1. `value` 必须是 **u16**、且等于 G_BLOCK 的 `+4`；
2. `state` 必须是 **4**（1/2/3 都会被拒）；
3. `type` 真机值表全部是 **1**，照抄；
4. `+4` 的 u32 真机值表全部是 **0**，照抄；
5. 最后一项必须 `0xFFFF` 起头，否则闸门会越界（§5.1 反例）；
6. 表基址 8 字节对齐（`+4` 的 u32 要 4 字节对齐；8 对齐最稳）。

### 3.2 放哪：三个候选的逐项对比

| | **A. `0x03E9F200`（推荐）** | **B. `0x04757800`** | **C. `0x00A13000+`（载荷镜像内）** |
|---|---|---|---|
| 所在 | program 段 `0x03E80000..0x047F0000` | 同左，尾部 | 载荷 TOC 空洞 `0x009F0000..0x00C40000` |
| 空洞大小 | 同一 FF 空洞 `0x03E80160..0x03EA0000`（130,720 B），`0x03E9F120..0x03EA0000` 有 3,822 B | `0x04757418..0x047F0000` 全 FF（625,640 B） | 载荷镜像 ~0x38000 B + .bss |
| 代码引用 | 0 LDR 字面量；3 个“分支”命中经函数边界+对齐复核全为数据误判 | 4 个 LDR 命中经复核 0 个真指针（3 个地址非对齐、1 个在数据区）；892 个分支命中复核后无真分支 | 固件里**至少 6 处真 LDR** 指向 `0x00A4xxxx..0x00AFxxxx`（`0x00A40013` 还是 Thumb 函数指针）⇒ 这个洞固件自己在用 |
| 可写证据 | **同 1 MB 段**：`0x03EAF000` 设置块被 case 体写（A 指令级；UI 任务上下文 B）；同段 `0x03E9F098` 是载荷 stub 槽（设计为运行时写入/执行，真机未证） | program RAM 可写（`0x03EAF000`/`0x03E9F098` 同段），但**该 4 KB 页**没有直接证据 | 载荷自己肯定可写 |
| 映射到 UI 任务的证据 | 同 1 MB 段被 UI 写（eep_fix）⇒ 若按 1 MB 段映射则必在；4 KB 页粒度**未证** | 只有 program RAM 可写的间接证据；该页没有直接写/读证据 | **未证**（载荷 hook 在显示/程序上下文跑；原生菜单任务是否映射同一地址没有证据） |
| 判定 | **首选** | 次选（表离任何结构最远） | 只在“载荷自己调 level-2”时保证；**不要**给原生菜单用 |

> 结论写死：**最小实验用 `0x03E9F200`**。`0x04757800` 作为“A 不行再换”的备份；`0x00A13000+` 不作为本次候选——固件自己的字面量已经指向那个洞（6 处真引用），它不是纯空闲区。

### 3.3 改 `sub` 会不会被谁重算覆盖？——**不会**（A 级负面证据 + 真机 dump）

**（1）整张菜单模型只在启动期拷一次（A）**

镜像头 `0x03E80100` 起是 16 B 一条的搬运表，第 0 条逐字节是：

```
0472E69C 05EB0000 00028D7C 03E800C8
 src       dst       len      memcpy
```

`0x03E800C8` 就是本段里的 memcpy（`subs r2,#0x10; itt hs; ldmhs/stmhs…`）。它把 ROM 模板 `0x0472E69C` 整块 0x28D7C 字节拷到 `0x05EB0000`——页 0 表 `0x05EB08E0`（偏移 0x8E0）就在里面。模板里的 `sub` 已经是预链接好的 `0x05EBxxxx` 绝对地址，这证明它是“整块镜像搬运”，不是逐字段构建。

**（2）运行期没有第二次拷贝（A，负面）**

- 全镜像 `ldr` 字面量扫描：引用模板 `0x0472E69C` 的 = **0**；引用搬运表 `0x03E80100` 的 = **0**；
- 页 0 表的引用：`out/menu-draw/refs.json` 里 **64 个函数**（23 个池字），全部落在 `0x0413xxxx` 的 per-feature 更新器家族；
- 这 64 个函数的反编译体里，对行指针的写只有三种，且都只写 **`+2` state 字节**：
  `FUN_0413CACE`（392 个调用者）、`FUN_0413CB08`（47 个）、`FUN_0413CB1E`（22 个）；
  逐文件扫描 `+4`/`+6` 赋值：**只有 1 处**，在 `FUN_04138B9A`，写的是另一张表 `0x05EB6DA0`（`{0,1,FFFF}` 的三项小表），不是页 0。
- **通用 sub 写手** `0x0413CAEE`（指令级只找到 1 个调用点）：

```asm
0413CAEE  10b5        push    {r4, lr}
0413CAF0  4ff6ff74    movw    r4, #0xFFFF
0413CAF4  04e0        b       0x413CB00
0413CAF6  8342        cmp     r3, r0          ; *p == id ?
0413CAF8  01d1        bne     0x413CAFE
0413CAFA  5160        str     r1, [r2, #4]    ; ← 把 sub 写进 (table, id) 的 +4
0413CAFC  10bd        pop     {r4, pc}
0413CAFE  0832        adds    r2, #8
0413CB00  1388        ldrh    r3, [r2]
0413CB02  a342        cmp     r3, r4
0413CB04  f7d1        bne     0x413CAF6
0413CB06  10bd        pop     {r4, pc}
```

  用 `bl`/`b.w` 指令级扫全镜像，目标 `0x0413CAEE` 只有 **1 个站点**：`0x04138BDC`（`b.w`，尾调用），其 `r2` 来自字面量 `0x05EB6DA0`。**没有任何调用点写页 0 表。**

**（3）真机 dump 直接对照（A）**

11 份含页 0 块的 GXRM dump（`GX9RAM.BIN`、`GX9RAM_full.BIN`、`A1/B1/B2/B3/B4/D/K/M/U`）逐项比较：

- 32 行 + 终止符的 `id/state/type` 与模板一致；
- **9 行 `sub==0`，0x7C 的 `sub==0`，其余行的 sub 与模板逐字节相同**；
- 这些 dump 覆盖了不同模式/操作（B1/B2/B3/B4 对应不同宽高比，D/K/M/U 对应按键动作），跨度足够说明“运行时不会重算 sub”。

复跑：`PYTHONIOENCODING=utf-8 python out/sub-zero-revive/dump_tables.py`。

**（4）页 0x15（My Menu）的重建不影响页 0（A）**

`MenuRefreshStates 0x0413E53A` 末尾调 `FUN_041386CC(1)`，后者按 `mirror+0x3D64` 的 23 项列表，在 6 张源页表（含页 0）里找行，**把 8 字节行整行拷进 `0x05EB9660` 的 My Menu 槽**——方向是“源页表 → My Menu”，只读页 0，不回写。所以即使 0x7C 被加进 My Menu，被拷走的也只是我们那个 sub 指针（仍然有效）；**没有任何路径把 My Menu 的 sub 写回页 0**。

**结论**：`0x05EB0994 = 0x03E9F200` 一旦写入，在本次开机内保持；重启后被启动期 memcpy 还原为 0。**这既是“不会被重算”的证明，也是天然的 fail-open 回滚。**

> 残余未知（**未证**）：只有 V1.5 一份镜像。若别的固件版本在别处重建页表/重算 sub，行为可能不同；没有第二版可对照。

### 3.4 写点、写序、恢复（fail-closed）

**写点**（页 0，0x7C 行 = 第 22 行，1-based 第 23 行）：

| 项 | 地址 | 原值 |
|---|---|---|
| 行基址 | `0x05EB08E0 + 22*8 = 0x05EB0990` | id=0x7C, state=4, type=1 |
| **sub 字段** | **`0x05EB0994`** | **`00 00 00 00`** |

**写序（核心是“先让表在任何部分写入状态下都安全”）**：

```
1) 0x03E9F200 起写 32 B 的 0xFF          ; 任意 u16 都是 0xFFFF ⇒ 即使后面只写了一半，扫描也立刻终止
2) 写 entry0 {v1,4,1,0}                   ; 8 B
3) 写 entry1 {v2,4,1,0}                   ; 8 B
4) 回读 0x03E9F200..+24，逐字节比对
5) (建议) dcache_clean(0x03E9F200, 24)    ; FW_DCACHE_CLEAN = 0x0432688C，是否必需未证（SMP/一致性）
6) 读 0x05EB0994（应为 0）→ 写 0x03E9F200 → 回读
7) (建议) dcache_clean(0x05EB0990, 8)
8) 用：poke G_BLOCK + p_call(0x04270043)，或直接 p_call(0x0413F891) 做纯读预检
9) 恢复：写 0x05EB0994 = 0 → 回读；再写 0x03E9F200 起 32 B 全 0xFF
10) 回读 eep+0x88 / mirror+0x3910 / 行表，确认与步骤 0 的快照一致
```

**失败即回滚**：载荷里保存原 sub（0）与 eep+0x88 原字；任何一步回读不符、或 dispatcher 调用超时，立即执行第 9 步；最坏情况重启（启动期 memcpy 还原）。

**恢复路径**（必须写进载荷的注释与退出路径）：

| 改动 | 恢复动作 | 兜底 |
|---|---|---|
| `0x05EB0994 = 0x03E9F200` | 写回 `0` | 重启 → 模板 memcpy 还原 |
| `0x03E9F200..+24` 表 | 写回 32 B `0xFF` | 重启 → program 段重新加载 |
| `eep+0x88` bit9（若用 value=3） | RMW 清回 0 | 重启 → 从 eep/设置块重新加载（未证是否一定） |

---

## 4. 风险清单

> 结论先行：**没有发现“改 sub 本身会碰闪存”的路径**；最大的真实风险是“表不完整导致闸门越界扫”和“0x7C 的设置位被相机自己保存/派生”。所有改动都在 RAM，重启即还原。

| # | 风险 | 等级 | 证据 | 缓解 |
|---|---|---|---|---|
| R1 | 表无 `0xFFFF`/被写坏 → `0x0413C810` 无界扫描 → 未映射读 → UI 任务 data abort（黑屏/死机） | **高** | A（反汇编无上界）+ 离线反例（§5.1-5） | 固定 24 B 表；先写 32 B `0xFF` 再写条目；回读比对；绝不把 sub 指向任意内存 |
| R2 | 表地址被固件/loader 复用/覆盖 | 中 | A（候选区无代码引用）；**4 KB 页权限未证** | 首选 `0x03E9F200`（同段有 stub/eep 的写证据）；用前回读表内容；每次 SET 前校验 |
| R3 | sub 被重算覆盖 | 低 | A（§3.3：唯一 sub 写手不写页 0；11 份 dump 逐字节相同） | 调 dispatcher 前回读 sub，不等于我们的表就中止 |
| R4 | 改 sub 后 0x7C 在 UI 里变成“值行”：左右键可能开始在 `{v1,v2}` 里翻值，显示/交互变化 | 中 | A（37 个 `0x0413C7F2` 调用者；`0x0413E384`/`0x0413E9E0` 等拿 G_TBL→sub 做 `0x0413C916/0x0413C938/0x0413C8F0` 取值导航） | 只在实验窗口内保留 sub；用完立刻写回 0；不要带着合成表正常浏览菜单 |
| R5 | `0x7C` case 体写 `eep+0x88` bit9（设置块）；相机若在菜单退出/关机时把 eep_fix 落盘，会**间接**改 EEPROM | 中 | A（`0x0401E3A6` 写 `0x03EAF088` + `0x0613B5A0`）；落盘路径**未证** | 首飞用 value=0（净变化为 0）；如用 value=3，读回后立刻把 bit9 清回 0；不要在实验后立刻关机/退菜单触发保存 |
| R6 | 把 `0x7C` 当“值行”理解错：case 体里 **1/7 是屏幕命令**（不写设置位），其余值才走 `0x0401E3A6` 写 bit9=value&1 | **高（语义）** | A（反汇编 `0x0426E92E`：`cmp #7`/`cmp #1` 分支到 `0x42E4C84/0x42E4CDA`；其余 `bl 0x0401E3A6`，后者 `bfi #9` 取 **bit0**） | 先明确实验目的：验证“闸门放行”用 value=0/3；验证“屏幕命令”用 value=1/7；两者判据不同 |
| R7 | mirror 回读不可作为成功判据 | **高（判据）** | A（离线执行：setter 把 mirror bit9 写 1 后，刷新链在 17 次写里把它清回 0；eep bit9 保留 1） | 判据用 `eep+0x88` bit9、或对 `0x41AFE5E`（成功收尾）vs `0x41A555E`（闸门拒）做**只读调用计数**；不要只看 mirror |
| R8 | 从非 UI 任务调 level-2 分派器 | 中 | B（l2-commit 判定“调用上下文=UI 任务”，未真机证） | 在按键/菜单 hook 上下文里调（与 navv 现有写通道一致）；不要从显示/中断上下文调 |
| R9 | SMP/cache：写表/写 sub 的核与读的核不一致，读到旧值 | 低-中 | B（GX9 有 SMP 同步代码；`FW_DCACHE_CLEAN=0x0432688C`） | 写后 `dcache_clean`；必要时用 navv7 的 SMP 广播 |
| R10 | value 不在表里 → 闸门仍拒（静默），误判“合成表没用” | 低 | A | G_BLOCK 的 value 必须逐字等于表里的 u16；先打日志 |
| R11 | 别的固件版本（非 V1.5）行为不同 | 低（只有 V1.5） | **未证** | 只对 V1.5 下结论；换固件重跑本报告脚本 |

**“变砖”评估**：唯一能导致死机的是 R1（越界扫）或 R8（错误上下文）；两者都只改 RAM，**断电重启即恢复**（启动 memcpy 还原页表）。**“变乱”**（设置被改/被保存）来自 R5，概率低但要在实验后核对 eep+0x88。

**不建议改闪存**：本方案不需要任何闪存改动；也不要把“合成表”写进 flash 空区——那会让“重启还原”这条兜底消失。

---

## 5. 最小实验

### 5.1 离线已验证（A，`out/sub-zero-revive/emu_sub0.py`）

用 Unicorn 直接跑**真固件字节**（program + `GX9RAM.BIN` 的 RAM 块），把合成表分别放在两个候选地址（`0x04757800` / `0x03E9F200`）、把 0x7C 行 `sub` 改成它，然后调真函数；分派器那组用**首选地址 `0x03E9F200`**。实测输出：

| # | 场景 | 结果 |
|---|---|---|
| 0 | 基线 | 行 `{id=0x7C,state=4,type=1,sub=0}`；mirror bit9=0，eep+0x88 bit9=0 |
| 1 | `0x0413F890(2, 0x05EB08E0, 0x7C, v)` | sub=0 → **0**；sub=synth, v=3 → **1**（`0x04757800` 与 `0x03E9F200` 两个地址都是 1）；v=0 → **1**；v=0x99 → **0**；level=1（v=0x7C）→ **1**；state=2 的条目 → **0** |
| 2 | `0x0413F8BE`（从 G_BLOCK 读） | sub=0 → **1（拒）**；sub=synth → **0（放行）** |
| 3 | `0x04270042` 真分派器 | sub=0：**0 次字段写**，无异常（静默成功）；sub=synth+v=3：`0x03EAF088` bit9 ← **1**、`0x0613B5A0` 先写 1 再被刷新链清 0（共 17 次字段写），随后在 `0x41AFE5E` 链上撞到未映射外设；sub=synth+v=0x99：0 次写（闸门拒）；sub=synth+v=0：eep/mirror 写 0，**仍进入 `0x41AFE5E` 链**（证明 case 体跑了） |
| 4 | state 字节 | state=2 → 闸门 **0（拒）** |
| 5 | 无终止符反例 | 把 2 项表放在映射区最后一页、查一个不在表里的值 → **Invalid memory read**（一路扫出边界） |

> 第 3 项里“撞到未映射外设”是**仿真器映射不全**（`0x10000000` 外设窗没铺开），不是相机行为；关键是**在撞之前 eep 位已经被写**，而且 `0x41AFE5E` 链被进入，证明 case 体确实执行了。
>
> 第 3 项同时发现一个重要事实：**`mirror+0x3910` bit9 是派生字段**，刷新链会把它清回 0；**回读判据必须用 `eep+0x88` bit9**（或调用计数）。

### 5.2 真机实验（一次只改一个变量，全部 RAM）

**准备（只读快照）**

```
读 0x05EB0990..+8         → 期望 {id 0x7C, state 4, type 1, sub 0}
读 0x05EB0994             → 期望 0
读 0x03EAF088             → 记下原字（bit9=0）
读 0x0613B5A0             → 记下原字（bit9=0）
读 0x0613B0E0..+0x2C      → G_BLOCK 原值
```

**E1 写表 + 写 sub（fail-closed 顺序）**

```
1. p_poke(0x03E9F200, 32×0xFF)              ; 先铺终止符
2. p_poke(0x03E9F200, entry0={v1,4,1,0})
3. p_poke(0x03E9F208, entry1={v2,4,1,0})
4. 回读 24 B 比对
5. dcache_clean(0x03E9F200, 24)            ; 可选
6. p_poke32(0x05EB0994, 0x03E9F200)
7. 回读 == 0x03E9F200
8. dcache_clean(0x05EB0990, 8)             ; 可选
```

**E2 纯读预检（不动相机状态）**

```
G_BLOCK = {page 0, item 0x7C, value 0, level 2, table 0x05EB08E0}
p_call(0x0413F891, r0=2, r1=0x05EB08E0, r2=0x7C, r3=0)   ; 直接调闸门
期望 r0 == 1（放行）；若 0 → 表没被看到（地址/缓存/写失败），立即恢复并停
```

**E3 安全提交（value=0，净变化为 0）**

```
G_BLOCK = {0, 0x7C, 0, 2, 0x05EB08E0}
p_call(0x04270043)
```

判据（二选一）：
- 只读调用计数：`0x41AFE5E`（成功收尾/apply）计数 +1 或 +2，且 `0x41A555E`（闸门拒的副作用）计数不变 → **闸门放行 + case 体执行**；
- 没有计数探针时，只能看 UI 是否发生一次菜单刷新（弱判据），**不建议**。

**E4 客观字段提交（value=3，可回读，随后立即还原）**

```
G_BLOCK = {0, 0x7C, 3, 2, 0x05EB08E0}
p_call(0x04270043)
读 0x03EAF088 → 期望 bit9 == 1
立即 RMW：把 0x03EAF088 bit9 清 0，回读 0
读 0x0613B5A0 → 大概率仍为 0（派生字段，不算失败）
```

**E5 原生菜单路径（探索项，未证）**

保持 sub 已改，打开相机 REC 菜单 → 4K PHOTO → 按 SET。
- 如果 SET 走 level-1：行为和 sub=0 时一样（打开原生界面），**不能据此判定合成表无效**；
- 如果原生界面确认时走 level-2 且 value 命中表：会看到 case 体的屏幕命令/字段变化；
- 原生界面到底传什么 value **未证**，所以这一项只作观察，不作通过判据。

**E6 恢复与复核**

```
p_poke32(0x05EB0994, 0)
回读 0x05EB0994 == 0
p_poke(0x03E9F200, 32×0xFF)
回读 eep+0x88 / mirror+0x3910 / 页 0 行 == 步骤 0 快照
重启 → 回读页 0 行 sub == 0（启动 memcpy 还原）
```

### 5.3 判据（PASS/FAIL 写死）

| 判据 | PASS | FAIL |
|---|---|---|
| E2 闸门预检 | `0x0413F890` 返回 **1**（改为合成表前是 0） | 仍 0 → 表地址/写入/缓存问题，恢复 |
| E3 安全提交 | `0x41AFE5E` 计数增加、`0x41A555E` 不变；或菜单刷新一次 | 两者都不动 → case 体没跑 |
| E4 客观提交 | `0x03EAF088` bit9 读回 **1**，清回后 0 | 读回仍 0 → 没写成功（或写到了别处） |
| E6 恢复 | sub 回 0；eep bit9 回 0；重启后行表 sub=0；相机正常 | 任一不符 → 断电重启，记录 |

**中止条件**：黑屏/卡死/异常发热 → 立即断电（只改了 RAM）；重启后先只读复核页 0 行与 eep 位，再决定是否重试。

---

## 6. 复现（只读脚本）

| 脚本 | 作用 |
|---|---|
| `out/sub-zero-revive/dis_gate.py` | 反汇编 `0x0413C7F2`/`0x0413C810`/`0x0413F890`/`0x0413F8BE` + 页 0 handler/失败路径/0x7C case 体 |
| `out/sub-zero-revive/dump_tables.py` | 页 0 行表 ROM 模板 vs 11 份真机 dump；23 张值表逐项；9 个 `sub==0` 行 |
| `out/sub-zero-revive/scan_refs.py` | 64 个页 0 表引用者 + `lookup`/`available`/`set_state`/`sub 写手` 的调用点统计 |
| `out/sub-zero-revive/scan_page0_writers.py` | 64 个引用者的 `+2/+4` 写点清单（人工复核用） |
| `out/sub-zero-revive/scan_holes.py` | 候选空洞的 LDR 字面量 / 分支目标扫描 |
| `out/sub-zero-revive/check_hole_branches.py` | 对“分支进入空洞”的命中逐条做函数边界+对齐复核（剔除数据误判） |
| `out/sub-zero-revive/emu_sub0.py` | Unicorn 离线验证：合成表 → 闸门 → 真分派器 → 字段写；无终止符反例 |

运行（全部只读，不写固件/RAM 镜像）：

```bash
cd nova-gx9
PYTHONIOENCODING=utf-8 python out/sub-zero-revive/dis_gate.py
PYTHONIOENCODING=utf-8 python out/sub-zero-revive/dump_tables.py
PYTHONIOENCODING=utf-8 python out/sub-zero-revive/scan_refs.py
PYTHONIOENCODING=utf-8 python out/sub-zero-revive/scan_page0_writers.py
PYTHONIOENCODING=utf-8 python out/sub-zero-revive/scan_holes.py
PYTHONIOENCODING=utf-8 python out/sub-zero-revive/check_hole_branches.py
PYTHONIOENCODING=utf-8 python out/sub-zero-revive/emu_sub0.py
```

---

## 7. 未证清单（写清楚，别当结论用）

1. **4 KB 页权限**：`0x03E9F200` 在 UI 任务里是否可读写，只有同 1 MB 段的间接证据（`0x03EAF000` 被 case 体写；`0x03E9F098` stub 槽的设计用途）；按 4 KB 页映射时该页权限**未证**（1 MB 段映射时必然可写）。
2. **`0x04757800` 的可写性**：program 段整体可写（多处间接证据），但该页没有直接写证据。
3. **`0x00A13000+` 在原生菜单任务里的可见性**：载荷 hook 在显示/程序上下文跑；菜单任务是否同一映射**未证**。且固件有 6 处真字面量指向 `0x00A4xxxx..0x00AFxxxx`，该洞**不是纯空闲区**。
4. **`0x7C` 两个“值”到底是什么**：case 体只对 **1** 和 **7** 分支（屏幕命令），其余值走 `0x0401E3A6` 写 bit9=value&1。GX80 模型里 4K PHOTO 是 `NM_K_SCREEN/NM_C_NATIVE`、`val_count=0`；GX9 没有可读的 4K 值列表。**“2 个值 = {1,7}”是本文的推断（B），不是原厂枚举。**
5. **`mirror+0x3910` bit9 被刷新链清回 0** 是离线仿真事实；真机是否同样由刷新链派生，**未证**（但离线用的就是真固件字节，概率高）。
6. **eep_fix 落盘路径**：`0x03EAF088` 是设置块里的 RAM 字；相机何时把它写进 EEPROM **未证**。所以“用 value=3 会不会持久化到闪存”**未证**，首飞建议 value=0。
7. **原生菜单 SET 走的是 level-1 还是 level-2**：**未证**。不要把“原生 SET 没变化”当成合成表失败。
8. **其它固件版本**：只有 V1.5；页表重建/sub 重算行为只在 V1.5 上做了负面证明。
9. **SMP/cache**：写后是否需要 `dcache_clean` 取决于总线一致性，**未证**；建议清一次。

---

## 附：关键地址速查

| 名称 | 地址 | 说明 |
|---|---|---|
| 页 0 行表 | `0x05EB08E0` | 32 行 + `0xFFFF`，8 B/行 |
| 0x7C 行 | `0x05EB0990` | `{7C 00 04 01 00 00 00 00}` |
| **0x7C 的 sub 字段** | **`0x05EB0994`** | 原值 0，改成合成表地址 |
| 菜单模型模板 | `0x0472E69C` | 启动 memcpy 源，长度 `0x28D7C` |
| 菜单模型运行区 | `0x05EB0000` | memcpy 目的 |
| 搬运表/memcpy | `0x03E80100` / `0x03E800C8` | 第 0 条：模板→运行区 |
| 推荐表地址 | `0x03E9F200` | program 段 FF 空洞，24 B |
| 备份表地址 | `0x04757800` | program 尾部 FF 空洞 |
| G_BLOCK | `0x0613B0E0` | page/item/value/level/table |
| 闸门（纯函数） | `0x0413F890`（Thumb `0x0413F891`） | `(level,table,item,value)` |
| 闸门包装 | `0x0413F8BE` | 从 G_BLOCK 读四字段 |
| lookup | `0x0413C7F2` | `(table,item) -> row+4` |
| available | `0x0413C810` | `(table,value) -> state==4` |
| level-2 分派器 | `0x04270042`（Thumb `0x04270043`） | page 0 → `0x0426E066` |
| 失败出口 | `0x0426EA3A` | `pop ...pc`，返回 1（静默成功） |
| 成功收尾 | `0x0426E81A` | MenuRefreshStates + apply |
| 0x7C case 体 | `0x0426E92E` | 1/7 屏幕命令；其余→`0x0401E3A6` |
| 0x7C setter | `0x0401E3A6` | 写 `0x03EAF088` 与 `0x0613B5A0` 的 bit9 |
| eep 设置块 | `0x03EAF000` | `+0x88` 是 0x7C 的位域字 |
| 设置镜像基址 | `0x06137C90` | `+0x3910` = `0x0613B5A0`（派生位域） |
| dcache_clean | `0x0432688C` | `(addr,len)`，是否需要未证 |

---

## 附：与既有报告的关系

- `reports/page0-map-2026-12-09.md` 的“9 行 sub==0 / 闸门”结论**成立**；本文补上：值表条目 8 B 的精确字段、`0xFFFF` 终止符、无界扫描、以及“9 行里只有 2 行是值行”。
- `reports/l2-commit-2026-12-09.md` 的 G_BLOCK 字段与 level 语义**成立**；本文补上 level-1 查的是 `item`、level-0/≥3 直接放行。
- `reports/menu-draw-2026-12-09.md` 的“页 0x15 每次重建”**成立**；本文确认重建方向是“源页表→My Menu”，**不回写页 0**。
- `reports/menu-retry.md` 的“启动期整块 memcpy”**成立**；本文用 `0x03E80100` 第 0 条记录逐字节复核，并补上“运行期无第二次拷贝”的负面证据。
- 本文**修正/补充** `page0-map` 对 0x7C 的一句“write_target = mirror+0x3910”：离线执行显示 mirror bit9 会被刷新链清回 0，**稳定落点是 `eep+0x88` bit9**（B+，离线仿真，真机未证）。
