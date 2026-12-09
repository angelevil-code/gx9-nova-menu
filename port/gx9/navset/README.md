# navset — GX9 原生设置闭环载荷（读旧值 → 写新值 → 再读 → 还原）

> 产物：`out/GX9LDR_NAVSET.BIN`（GXLD，**10,188 B**，入口 `0x00A13009`，Thumb，`_end=0x00A19AC0`）
> 构建：`sh port/gx9/navset/build_navset.sh`（约 20 秒，全部离线）
> 证据：`port/gx9/navset/out/build-info.txt`、`navset.disasm.txt`、`navset.readelf.txt`、
> `navset-readonly-unicorn.log`、`navset-loop-unicorn.log`
> 报告：`reports/navset-2026-12-09.md`
> 卡：`card/GX9卡-设置读取/`（`L2SET=0`）与 `card/GX9卡-设置闭环/`（`L2SET=1`），
> 桌面上同名两份（`GX9LDR.BIN` 已放好）

本目录是**纯新增**产物。`build_navset.sh` 只写本目录的 `out/` 与 `out/GX9LDR_NAVSET.BIN`，
并在构建前后各校验一次 **9 个已发布 BIN 的 sha256**（navv6 的清单）和 `repo/`；
`navprobe`、`navprobe2`、`navv2..navv8`、`novahold`、`novanav`、`hookdraw` 只被快照+报告，
不被本载荷读取，也不被修改。

---

## 1. 它解决什么

`reports/l2-commit-2026-12-09.md` 把 GX9 的 **level-2 commit 分派器**静态挖到了函数级：
`p_call(0x04270043,0,0,0,0)` 读 `G_BLOCK`（`0x0613B0E0`）的 level，level=2 时按 page 走
`tbb`，page 0 落到 `0x0426E066`，item `0x0C`（Aspect Ratio）的 case 体把新值交给
`0x040163CE`，后者写 `mirror+0x48C`。那份报告**一次真机都没跑过**。

本载荷是 M7 的判决性实验：

1. **只读**：dump `G_BLOCK`、dump 页 0 行表、做 3 次 level-0 读；
2. **闭环**（只在 `L2SET=1` 时）：读 Aspect Ratio 当前值 → 从值表里挑另一个 state=4 的值 →
   用 level=2 写进去 → 回读 → 还原 → 给 `l2ok=0/1`。

一个页、一个 item、最多 3 次 level-2 调用。除此之外什么都不写。

---

## 2. 调用配方（严格按这个顺序）

```c
/* 读：level 0 */
p_poke8 (0x0613B0E0, page);        /* 0                                  */
p_poke16(0x0613B0E2, item);        /* 要读的 item（固件会用光标覆盖它，见 §4） */
p_poke16(0x0613B0E4, 0);           /* value=0（level 0 不读它）            */
p_poke8 (0x0613B0EA, 0);           /* level=0                            */
p_poke32(0x0613B0EC, 0x05EB08E0);  /* ★ 页 0 行表，不是 0x05EB0800        */
p_call  (0x04270043, 0, 0, 0, 0);
/* -> G_LEVEL 变 1，G_ITEM = 固件选中的行；G_VAL 不动（§4） */

/* 写：level 2 */
p_poke8 (0x0613B0E0, 0);           /* page 0                             */
p_poke16(0x0613B0E2, 0x000C);      /* Aspect Ratio                       */
p_poke16(0x0613B0E4, v1);          /* 新值                               */
p_poke8 (0x0613B0EA, 2);           /* ★ 必须 2；0 会冲掉 value，1 会开子界面 */
p_poke32(0x0613B0EC, 0x05EB08E0);  /* ★ 页 0 行表                         */
p_call  (0x04270043, 0, 0, 0, 0);
```

| 常量 | 值 | 证据 |
|---|---|---|
| G_BLOCK | `0x0613B0E0`，长 **0x2C**（不是 GX80 的 0x28） | A（`0x42A4728` 的 memcpy，`0x0413F8BE` 连读四字段） |
| page / item / value / level / table | `+0 / +2 / +4 / +A / +C` | A |
| 分派器 | `0x04270042`（调用 `0x04270043`） | A（level 三分支 + 两张 tbb） |
| page 0 行表 | `0x05EB08E0`（32 行 + `0xFFFF`） | A（真机 dump 256 B 逐字节相同） |
| Aspect Ratio 行 | `id=0x0C, state=4, type=1, sub=0x05EB0E98`，4 个值 `0x100/0x200/0x300/0x400` 全 state=4 | A（手工解真机 dump） |
| page 0 的 level-2 函数 | `0x0426E066`；item 0x0C case = `0x0426E364` → `0x040163CE` | A 地址 / B+ 语义 |
| 回读字段 | `0x0613811C` = `mirror+0x48C`；写者 `0x040163CE`（`strh r5,[r2,#0x48c]`），读者 `0x04016332` | A |
| 该字段真机值 | `0x0100`（= 4:3，合法 value id） | A（`out/ramdump/GX9RAM.BIN`） |

**逐条硬约束**（不看会静默失败）：

1. `table` 必须是**该页行表**（page 0 = `0x05EB08E0`）。填 `0x05EB0800` → 闸门扫不到 item → **静默无效**。
   （真分派器 under unicorn 已复现：表填 `0x05EB0800` 时 `0x0613811C` 保持 `0x0100`，`R8`。）
2. 写必须 `level=2`；level=0 会冲掉 value（本载荷的读路径就用 0，写路径用 2）。
3. item 超范围 / case 未实现 → **静默"成功"**，所以必须回读。
4. 返回值无意义（收尾 `pop.w; b.w 0x426570A`）。
5. page 1/4/5/6/7/8 没有 level-2 路径；本载荷只用 page 0。
6. 固件自己在 UI 任务里调它（`0x427044E`），进门有前置闸门 `0x04155EB4`；那个闸门失败时
   也是静默无操作 → 回读会给出 `l2back take=0`。

---

## 3. 判据

### 3.1 只读部分（永远执行，`L2SET=0/1` 都一样）

| # | 判据 | 日志 |
|---|---|---|
| R1 | 3 次 level-0 调用后 `G_LEVEL` 都由 0 变 1 | `[set] rd ... level=1 ok=1` |
| R2 | `G_VAL` **不变**（本载荷的读路径不产生数值，见 §4） | `val=0000 nz=0` |
| R3 | `G_ITEM` 变成固件自己选的行（光标或首个可用行） | `item_after=000C cursor=FFFF` |
| R4 | 页 0 行表 32 行 + 终止符，第 0 行 = `0C 00 04 01 98 0E EB 05` | `[set] row i=0 id=000C ... nv=4` |

`[set] rdsum n=3 level1=3 valnz=0 ok=3` 是这一段的汇总。**`level1=3` 就是"读通了"的结构性证据**；
`valnz` 是我特意保留的对照量（见 §4），不是判据。

### 3.2 闭环部分（`L2SET=1`）

| # | 步骤 | 判据 | 日志行 |
|---|---|---|---|
| A | 读 v0 | `v0` ∈ 值表的 state-4 值 | `[set] l2read item=000C v0=0100 src=mirror+48C addr=0613811C n4=4` |
| B | 写 v1 | 固件接受：回读 `v1p == v1` | `[set] l2write item=000C v1=0200 ... level=2 table=05EB08E0` + `[set] l2back item=000C v1p=0200 ... take=1` |
| C | 还原 | 回读 `v0p == v0`（不成功重试一次） | `[set] l2restore item=000C v0p=0100 try=1 ok=1` |
| D | 总结 | `l2ok = B && C` | `[set] l2ok=1 take=1 restore=1 calls=2 attempted=1` |

失败时**不会中途 return**：写完 v1 一定尝试还原（最多 2 次），然后照常 `restore_gblock`、
写 footer、返回。`done=1` 永远会出现。

---

## 4. 重要纠正：level 0 **不写 G_VAL**，它写 G_ITEM

任务给的已知里写「level 0 → 把该 item 的当前值写进 G_VAL」。**这条与固件不符**，本轮有两条独立证据：

**(a) 反汇编（A）**：`0x04270050` 的 `r4 = mirror + 0x3452 = 0x0613B0E2 = G_ITEM`（不是报告里写的
`0x0613B0E4`）。level 0 落到 `0x0427006C`，page 0 调 `0x0413EE8C`；后者：

```
0413EE8C  ldr  r4, =0x0613B0EC   ; G_TBL
0413EE92  subs r4, #2            ; r4 = 0x0613B0EA (G_LEVEL)
0413EE94  ldrb r0, [r4]          ; level
0413EE98  ldr  r1, =0x05EC1A94   ; 菜单页上下文
0413EE9A  adds r0, r4, #2        ; 0x0613B0EC
0413EE9C  ldr  r0, [r0]          ; G_TBL 的值
0413EE9E  ldrh r1, [r1, #2]      ; 0x05EC1A96 = 光标 item id
0413EEA0  bl   0x0413C938        ; (table, id)：校验该行，返回 id（找不到就返回首个可用行）
0413EEA4  sub.w r1, r4, #8       ; 0x0613B0E2 ← **G_ITEM**
0413EEA8  strh r0, [r1]          ; G_ITEM = 选中的行 id
0413EEB2  movs r0, #1
0413EEB4  strb r0, [r4]          ; G_LEVEL = 1
```

`G_VAL`（0xE4）在这条路径里一次都没被写。

**(b) 用真固件字节在 unicorn 里跑真分派器（本目录 `test_navset_unicorn.py` 的 R 段）**：

```
R2 level 0 writes G_ITEM = the cursor id 0x0019 (not the poked 0x03)
R3 level 0 leaves G_VAL untouched (0x5555)
R4 level 0 sets G_LEVEL = 1
R5 with cursor 0xFFFF the level-0 branch picks the first enabled row (0x0C)
```

**影响**：`[set] rd ... val=...` 这一列不能当"当前值"用。载荷因此把两件事分开记录：
`val`（G_VAL）和 `item_after`（G_ITEM），并在闭环里改用下面的回读字段。

### 4.1 为什么闭环的回读用 `mirror+0x48C`

item 0x0C 的 case 体（`0x0426E364`）只做一件事：

```
0426E364  ldr  r0, =0x06137C90      ; mirror
0426E366  ldrh r1, [r4]             ; r4 = G_VAL
0426E368  ldrb.w r0, [r0, #0x47c]   ; 模式字节
0426E36C  bl   0x040163CE           ; setter
```

`0x040163CE` 的第一批指令里就有 `strh.w r5, [r2, #0x48c]`（`r2 = mirror`，`r5 = 新值`）；
`0x04016332`（另一个 item 的 setter）读同一个 `+0x48C`。真机 RAM dump 里 `0x0613811C = 0x0100`，
正好是 Aspect Ratio 的合法值。所以 **`0x0613811C` 是固件自己在提交时写的字段**，用它做
`v0 / v1' / v0p` 比任何间接推断都强，而且不需要打开子界面。

真分派器下的复现（R 段，仍为仿真、非真机）：

```
R7  level 2 (item 0x0C, value 0x200, table 0x05EB08E0) moves 0x0613811C 0x100 -> 0x200
R8  table=0x05EB0800 (menu block head, not the row table) is silently refused: 0x100
R9  value 0x0999 (not in the row's table) is silently refused: 0x100
R10 item 0x0200 is out of the dispatcher's range: silent, 0x100
R11 writing 0x100 back with the same recipe restores 0x0613811C to 0x100
```

---

## 5. 日志格式（脚本可 grep）

```
[set] navset=1 v=1 gxld=00002710
[set] when=entry t0=0 l2set=0 settle=3000
[set] cfg=3 cfgfile=1 probe=1 l2set=0 settle=3000 why=0x00
[set] addr_gblock=0613B0E0/0000002C
[set] addr_page0=05EB08E0/00000100
[set] addr_mirror=06137C90 asp_off=0000048C asp_addr=0613811C
[set] addr_dispatch=04270042 prologue=2DE9F041
[set] addr_cursor=05EC1A94 off=00000002
[set] gblock pre=0613B0E0 len=0000002C
[hex] 0613B0E0: <32 B>            （0x2C = 两行）
[hex] 0613B100: <12 B>
[set] gb pre page=00 item=0000 value=0000 level=0 table=00000000
[set] gate dispatch=04270042 want=2DE9F041 got=2DE9F041 match=1
[set] page0=05EB08E0 len=00000100 rows=32
[hex] 05EB08E0: <8 行 × 32 B>
[set] row i=00 id=000C st=4 ty=1 sub=05EB0E98 nv=4      （32 行）
[set] page0_done rows=32 term=1
[set] rd k=0 item=000C pre_val=0000 pre_item=0000 pre_lv=0 val=0000 item_after=000C
      level=1 table=05EB08E0 nz=0 ok=1 cursor=FFFF     （三条）
[set] rdsum n=3 level1=3 valnz=0 ok=3
[set] l2 off=1 l2set=0 note=no_level2_call              （L2SET=0）
[set] l2read item=000C v0=0100 src=mirror+48C addr=0613811C n4=4     （L2SET=1）
[set] l2try item=000C v1=0200 page=00 level=2 table=05EB08E0
[set] l2write item=000C v1=0200 page=00 item_field=000C value_field=0200 level=2 table=05EB08E0
[set] l2back item=000C v1p=0200 src=mirror+48C lv0val=0000 lv0item=000C lv0lv=1 take=1
[set] l2restore item=000C v0p=0100 try=1 ok=1
[set] l2ok=1 take=1 restore=1 calls=2 attempted=1
[set] gblock_restore ok=1 same=44/44
[set] gblock_restore ok=1 same=44/44 skipped=1 note=no_poke   （固件身份/页表闸门失败时：一次都没 poke，就不写回）
[set] footer gblock_restore=1 same=44 ovf=0 logfail=0 flushes=9 why=0x00
[set] log=a:\NAVSET.LOG bytes=4269
[set] done=1 l2set=1 l2ok=1
```

* `l2skip`（闸门拒绝）：`[set] l2 skip=1 reason=row_state code=0x41 why=0x33` —
  reason 只有 `row_missing` / `row_state` / `sub` / `v0_not_state4` / `no_other_value` / `log_not_writable`。
* 失败时 `l2ok=0`，但 `l2restore` 和 `done=1` 一定在。
* 日志写入是 truncate-write（PAYLOAD-RULES 8）：每次 `fs_open(mode=1,1)` 截断后从第 0 字节重写
  整份日志，所以**崩在写盘中间时，文件仍是完整日志的前缀**（除非崩在截断后、第一个字节前）。

---

## 6. 离线测试（212 条，0 failed）

| 套件 | 条数 | 跑什么 |
|---|---|---|
| `check_navset.py` | **85** | 静态：GXLD/入口/`_end`/`.data`；**写面只有 recipe()**（3 个 poke 各 1 条 store，调用者只有 recipe；recipe 的 5 个 poke 顺序 = page@0/item@2/value@4/level@A/table@C）；`p_call` 只在 `menu_call`，且 `menu_call` 物化 `0x04270043`；`recipe` 的三个调用者；**全镜像没有第二处"字面量基址 → store"**；禁止符号 20 个；显示/帧缓冲常量 5 个；地址 8 个；日志 token 22 个；8.3；栈；**H 段：`closed_loop` 的第一个分支是 `cfg.l2set` 早退，`commit_value` 只有 3 个调用点且都在 `closed_loop`，`entry→closed_loop` 唯一** |
| `test_navset_unicorn.py` | **127** | 真二进制 + 真机 RAM dump：N0 镜像；N1 `L2SET=0`（3 次 level-0、**0 次 level-1/2**、写审计 4 个 recipe × 5 poke、日志/表/G_BLOCK 逐字节、`l2ok=0`）；N2 显式 0；N3 光标语义；N4 闭环 happy（调用序列 `0,0,0,2,0,2`、`l2ok=1`、字段回 `0x100`、G_BLOCK 还原）；N5 静默拒绝；N6 v0 闸门；N7 行状态闸门；N8 固件身份闸门（0 次调用）；N9 还原重试；N10 还原两次失败仍走完；N11 CFG 回退/缺失；N12 确定性；N13 35 次 store 全审计；N14 页表终止符闸门（0 次调用、why=0x35）；**R1–R11 用真固件分派器字节**验证 G_ITEM/G_VAL 与 `mirror+0x48C` 的四个闸门 |
| 合计 | **212** | 0 failed |

关键几条（摘自实际输出）：

```
N1.3  ZERO level-1 and level-2 calls
N1.16 camera-side write audit: 4 recipes, each page1,item2,value2,level1,table4
N1.18 the three READ table pokes are the row table 0x05EB08E0 (not 0x05EB0800)
N4.1  call sequence is read x3, write v1, level-0 re-read, restore
N4.7  [set] l2ok=1
N9.1  three level-2 calls (write, restore, retry)
N10.5 the flight still ends with done=1
R8    table=0x05EB0800 ... silently refused: field stays 0x100
```

---

## 7. 安全边界

**`L2SET=0`（默认，只读卡）**

* 代码结构：`entry()` 只在 `cfg.l2set` 为真时调 `closed_loop()`；`closed_loop()` 第一句又是
  `if (!cfg.l2set) return;`（`check_navset.py` H1/H2/H3/H4 从反汇编钉死；unicorn 计数器证明
  0 次 level-1/2）。
* 载荷自己的 store 只有 `recipe()` 的 5 个 poke × 3 次读 + 退出前 1 次 G_BLOCK 还原，
  全部在 `0x0613B0E0..+0x2B`（N1.16/N1.17）。
* 不写闪存、不接管屏幕、不装钩子：镜像里没有 `0x0480A442` / `0x03E9F098` / `0x03E9F0C8` /
  两个帧缓冲地址，也没有 `p_code_patch` / `p_ui_call` / `dcache_clean` / `irq_lock`。

**`L2SET=1`（闭环卡）**

* 只 page 0、只 item 0x0C；最多 **3 次** level-2 调用（写 v1 + 还原 v0 + 一次重试）。
* 每次 level-2 之前先 `l2read`/`l2try` 并刷盘；写完立刻 `l2write` 刷盘；回读后 `l2back` 刷盘。
* 不管成功失败都 `restore_gblock()` 把 G_BLOCK 的 5 个字段还原并回读（`same=44/44`）。
* **未接管屏幕**：没有 hook、没有 framebuffer 写、没有 OSD 常量。level-0/level-2 分支自己会调
  固件的菜单刷新（`0x426570A`），那是固件的行为，不是本载荷画的。

**最坏后果**（详见报告 §7）：level-2 调用若在**我们这个非 UI 任务上下文**里崩（data abort /
未定义指令），loader 的 abort 处理会**重启相机**；本载荷不写闪存，所以不会变砖；最坏是
"固件写设置写到一半 + 相机重启"，设置区可能停在旧值或出现不一致（未证实），以及**还原没跑完**
导致 Aspect Ratio 停在 v1（日志会留下 v0，可手动改回）。日志因为每步刷盘，最坏丢失最后一刷。

---

## 8. 卡包

| 卡 | CFG | 行为 |
|---|---|---|
| `card/GX9卡-设置读取/` | `PROBE=1 L2SET=0 SETTLE=3000` | 只做 §3.1；日志一定没有 `[set] l2write` |
| `card/GX9卡-设置闭环/` | `PROBE=1 L2SET=1 SETTLE=3000` | §3.1 + §3.2；Aspect Ratio 短暂 0x100→0x200→0x100 |

两张卡的 CFG 都过了 `python port/gx9/check_card_cfg.py`（见构建输出）。
桌面上同名两份已放好（`GX9LDR.BIN` = `out/GX9LDR_NAVSET.BIN`，sha256 相同）。
卡根目录只需要 `GX9LDR.BIN` + `NAVSET.CFG`；跑完多一个 `NAVSET.LOG`。

---

## 9. 复现

```bash
sh port/gx9/navset/build_navset.sh              # 编译 + 双链接 + 85 静/127 动 + 两张 CFG 校验
python port/gx9/navset/check_navset.py --elf port/gx9/navset/out/navset.elf \
  --bin port/gx9/navset/out/navset.bin --disasm port/gx9/navset/out/navset.disasm.txt \
  --readelf port/gx9/navset/out/navset.readelf.txt \
  --su port/gx9/navset/out/navset.su --su port/gx9/navset/out/plat_navset.su
python port/gx9/navset/test_navset_unicorn.py --bin out/GX9LDR_NAVSET.BIN
```

样例日志：`out/navset-readonly-unicorn.log`（`L2SET=0`，3 条 `rd` 全 `level=1`）、
`out/navset-loop-unicorn.log`（`l2ok=1`）。

---

## 10. 未证实 / 不在本载荷范围内

（完整清单见报告 §8）

1. **真机一次都没跑过。** 全部结论来自静态分析 + 本目录的 unicorn 仿真。
2. 「从卡挂载回调里调菜单分派器」是**未证实**的上下文；固件自己的调用点在 UI 任务（`0x427044E`）。
3. level-0 分支的固件副作用（`0x413E1A0` 写 `0x03EAF000` 的 eeprom 影子、`0x426570A` 刷新）
   在真机上是否安全，未验证。
4. `0x04155EB4` 前置闸门的语义仍未知（C 级猜测：UI 忙/菜单未就绪）；失败时只是静默无操作，
   本载荷用回读判据兜住。
5. `l2ok=1` 证明的是**固件的 level-2 路径真的把 `mirror+0x48C` 改了**；它是否立刻持久化到
   NAND、断电后是否保留，本载荷没有验证（没有写闪存、没有重启测试）。
6. item 0x0C 之外**没有做闭环**：其它 item 的"当前值"字段未知，写进去就无法安全还原，
   所以载荷宁可 `l2 skip` 也不猜。

---

## 11. 对约束的对账

* 只新建：`port/gx9/navset/**`、`out/GX9LDR_NAVSET.BIN`、`reports/navset-2026-12-09.md`、
  桌面两张卡。未改 `navprobe` / `navprobe2` / `navv2..navv8` / `repo/` / `_todo.json` /
  `CURRENT.md` / 其它卡包。
* **一处共享检查器的必要小改**：`port/gx9/check_card_cfg.py` 增加 `"L2SET": (0, 1)`，
  并把键名正则从 `[A-Z_]+` 放宽到 `[A-Z_][A-Z0-9_]*`（`L2SET` 含数字，否则 CFG 根本解析不了）。
  两处都是**向后兼容的加法**：现有 8 张卡的 CFG 仍按原范围校验。
* 9 个已发布 BIN 的 sha256 前后一致（`out/build-info.txt` 的
  `protected_bins_before/after`，构建脚本前后各校验一次，任一变化拒绝出包）。
