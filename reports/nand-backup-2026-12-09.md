# GX9 出厂分区只读备份载荷（nandbak）— 2026-12-09

> **结论先行**
>
> | 问题 | 答案 |
> |---|---|
> | `0x041FFECE` 的签名 | `int f(u32 logical_addr /*r0*/, void *dst /*r1*/, u32 len /*r2*/)`，返回 **0 成功 / -1 失败**。第三方的顺序与返回语义**完全正确**；我们补了三条他们没说的（须用**奇数**指针 `0x041FFECF`、内部取 0xCC 锁且共用 bounce buffer、返回码是"累加后看符号"——正整数错误会被当成成功）。 |
> | 分区逻辑地址 | `logical = (UPD load_addr - 0x00C40000) + 0x40000000`，从 `reports/gx9_toc.json` 逐条重算。第三方给的 6 个**全部复现**；另外 4 个（eep_net_a/b、wifi_info、nfc_info）本次算出。 |
> | `postboot3` 的 CRC32 | **`0x989B8927`，与第三方给的一致**（`zlib.crc32(out/gx9_dec/07_postboot3.bin)`，131,072 B）。机上同块同算法必须再得到这个值，日志里是 `gate ... match=1`。 |
> | 产物 | `out/GX9LDR_NANDBACKUP.BIN`，**9,052 B**，sha256 **`e168d5486dc09e588d85073095f3aec74ff6ef8c79abb33050e9c64b813da055`** |
> | 断言数 | **294** 条（静态 84 + 离线真值 104 + unicorn 真跑 106），0 failed |
> | 最坏后果 | **只读范围内：最坏是相机在开机回调里卡住/复位（断电即恢复），或卡上写出 11 个错误内容的数据文件。不可能写 NAND/EEPROM 或相机内存——镜像里没有这类入口。** 详见 §6。 |
>
> 交付：`port/gx9/nandbak/`（源码 + `build_nandbak.sh` + `README.md`）、`out/GX9LDR_NANDBACKUP.BIN`、
> 桌面 `GX9卡-NAND备份/`（CFG 过 `check_card_cfg.py` PASS）、本报告。

---

## 0. 一句话做法

固件里那个逻辑读函数只做一件事：把"逻辑地址"翻成"512 B 扇区号 + 扇区内偏移"，取 0xCC 锁，
按扇区读，再拷到调用者的缓冲区。所以载荷只需要：读卡上的 CFG → 对 10 个分区各调它一次
（分 4 KiB 块）→ 边读边算 IEEE CRC32、留前 64 字节 → 可选写原始文件 → 写日志 → 返回。
**不装钩子、不接管屏幕、不写任何相机内存。**

---

## 1. 函数签名核实（`0x041FFECE`）

### 1.1 为什么是 `program.bin` 偏移 `0x37FECE`

本项目实测的 GX9 约定是 `VA = 0x03E80000 + (out/gx9_dec/03_program.bin 内偏移)`
（`reports/g9-crosswalk.md` §3.3：loader3 里 `ldr pc,[pc,#0x41c]` 的字面量就是 `0x03E80000`，
且 4 个公开地址在该基址下唯一命中）。三种候选只有一种落地：

| 候选偏移 | 字节 | 是函数入口吗 |
|---|---|---|
| `0x37FECE`（VA=`0x03E80000`+偏移） | `2d e9 f0 47` | **是**（`push.w {r4-r10,lr}`） |
| `0x1FFECE`（VA=`0x04000000`+偏移） | `2a 90 20 6c` | 否（数据） |
| `0x2FFECE`（VA=`0x03F00000`+偏移） | `08 e0 ff e7` | 否（数据） |

**注意 UPD 的 `load_addr=0x00080000` 不参与这个加法。** 加上去会落到 `0x17FECE`，那里是
`b5 f9 02 00`，也不是函数。这正是"不要照抄地址、要自己定坐标系"的价值。

### 1.2 调用位：代码在偶数，指针必须奇数

`0x041FFECE` 是 Thumb 代码（`push.w` 是 Thumb-2）。C 函数指针必须写 **`0x041FFECF`**
（PAYLOAD-RULES 9：调偶数地址 → `bx` 切 ARM 态 → 真机崩）。载荷里两者都出现，
只有奇数那个进 `blx`：

```
00a14cb4: f64f 63cf   movw r3, #0xfecf
00a14cb8: f2c0 431f   movt r3, #0x41f      ; r3 = 0x041FFECF
00a14cbc: 4798        blx  r3
```

### 1.3 前 40 条指令（反汇编自我们自己的解密镜像）

```
0x041FFECE  2de9f047   push.w   {r4, r5, r6, r7, r8, sb, sl, lr}
0x041FFED2  954e       ldr      r6, [pc, #0x254]        ; -> 0x05ECC118 ("media up")
0x041FFED4  8046       mov      r8, r0                  ; 参数1 = 逻辑地址
0x041FFED6  0025       movs     r5, #0
0x041FFED8  1446       mov      r4, r2                  ; 参数3 = 长度
0x041FFEDA  0f46       mov      r7, r1                  ; 参数2 = 目标
0x041FFEDC  3078       ldrb     r0, [r6]
0x041FFEDE  18b9       cbnz     r0, #0x41ffee8
0x041FFEE0  fff7cbfc   bl       #0x041FF87A             ; 介质层初始化（一次性）
0x041FFEE4  0120       movs     r0, #1
0x041FFEE6  3070       strb     r0, [r6]
0x041FFEE8  9148       ldr      r0, [pc, #0x244]        ; = 0x070C0000
0x041FFEEA  a8f18046   sub.w    r6, r8, #0x40000000     ; 偏移 = logical - 0x40000000
0x041FFEEE  4ff0ff39   mov.w    sb, #-1                 ; 失败返回值
0x041FFEF2  8642       cmp      r6, r0
0x041FFEF4  52d2       bhs      #0x41fff9c              ; 越界 -> -1
0x041FFEF6  8f49       ldr      r1, [pc, #0x23c]        ; = 0x470C0000
0x041FFEF8  08eb0400   add.w    r0, r8, r4              ; logical + len
0x041FFEFC  8842       cmp      r0, r1
0x041FFEFE  4dd8       bhi      #0x41fff9c              ; 越界 -> -1
0x041FFF00  cc20       movs     r0, #0xcc
0x041FFF02  b1f753ff   bl       #0x041B1DAC             ; 取 0xCC 锁
0x041FFF06  700a       lsrs     r0, r6, #9              ; 扇区号 = 偏移 >> 9
0x041FFF08  16ead956   ands.w   r6, r6, sb, lsr #23     ; 扇区内偏移 = 偏移 & 0x1FF
0x041FFF0C  8046       mov      r8, r0
0x041FFF0E  19d0       beq      #0x41fff44              ; 对齐 -> 整扇区直读
0x041FFF10  894a       ldr      r2, [pc, #0x224]        ; = 0x0628FD84 (bounce buffer)
0x041FFF12  0121       movs     r1, #1
0x041FFF14  fff7c0fc   bl       #0x041FF898             ; read_sectors(扇区,1,buf)
0x041FFF18  c6f50072   rsb.w    r2, r6, #0x200          ; 512 - 偏移
0x041FFF1C  0546       mov      r5, r0                  ; 累积返回码
0x041FFF1E  a242       cmp      r2, r4
0x041FFF20  00d9       bls      #0x41fff24
0x041FFF22  2246       mov      r2, r4
0x041FFF24  8448       ldr      r0, [pc, #0x210]        ; = 0x0628FD84
0x041FFF26  8119       adds     r1, r0, r6              ; 源 = buf + 偏移
0x041FFF28  3e46       mov      r6, r7                  ; 目的 = 参数2
0x041FFF2A  0020       movs     r0, #0
0x041FFF2C  05e0       b        #0x41fff3a
0x041FFF2E  11f8013b   ldrb     r3, [r1], #1            ; *dst++ = *src++
```

尾部（同一次反汇编）：

```
0x041FFF92  cc20       movs  r0, #0xcc
0x041FFF94  b4f76efe   bl    #0x041B4C74       ; 放 0xCC 锁（两条出口都走）
0x041FFF98  002d       cmp   r5, #0
0x041FFF9A  01da       bge   #0x41fffa0
0x041FFF9C  4846       mov   r0, sb            ; -> -1
0x041FFF9E  19e5       b     #0x41ff9d4       ; 共用 epilogue: pop.w {r4-r10,pc}
0x041FFFA0  0020       movs  r0, #0        ; -> 0
0x041FFFA2  17e5       b     #0x41ff9d4
```

### 1.4 与第三方描述的差异

| 项 | 判定 |
|---|---|
| `r0 = logical_addr` | ✅ 确认 |
| `r1 = dst` | ✅ 确认（拷贝循环的基址来自 r7←r1） |
| `r2 = len` | ✅ 确认 |
| 返回 0 = 成功 | ✅ 确认；失败是 **-1**（`mov r0, sb`，`sb=-1`） |
| "纯只读" | ✅ 确认：函数体里没有一条 `str` 写到调用者以外的地址 |

**三条补充（第三方没提，影响怎么调）：**

1. **必须用 `0x041FFECF` 调**（奇数 / Thumb）。
2. **函数内部取 0xCC 锁**（`0x041B1DAC` / `0x041B4C74`），非对齐读共用全局 bounce buffer
   `0x0628FD84` ⇒ **不可重入、不能在中断上下文调**。我们在 card-mount 回调（普通任务）里单线程调。
3. **返回码语义有坑**：每一步 `add r5, r0` 累加，最后 `cmp r5,#0; bge` —— 只有**负**返回码
   才算失败。若介质层用正整数报错，本函数会返回 0（成功）。所以载荷**不把 rc==0 当数据正确**，
   而是用 `postboot3` 的 CRC32 门禁 + 每块 CRC 自证。

另外，函数**不检查 `logical+len` 的 32 位溢出**；载荷每次只传 4 KiB，不构成问题。

---

## 2. 分区逻辑地址（自己推）

```
logical(p) = (UPD load_addr(p) - 0x00C40000) + 0x40000000
```
`0x00C40000` = postboot1（type-2 `storage`）基址；`0x40000000` = NAND 逻辑窗口基址。

| 分区 | UPD `load_addr` | 逻辑地址 | 长度 | 第三方给 | 一致 |
|---|---|---|---|---|---|
| postboot3 | `0x017C0000` | `0x40B80000` | `0x00020000` | `0x40B80000` | ✅ |
| eep_ow_a | `0x019E0000` | `0x40DA0000` | `0x00020000` | `0x40DA0000` | ✅ |
| eep_ow_b | `0x01A00000` | `0x40DC0000` | `0x00020000` | `0x40DC0000` | ✅ |
| eep_adj | `0x01A20000` | `0x40DE0000` | `0x00020000` | `0x40DE0000` | ✅ |
| eep_fix | `0x01A40000` | `0x40E00000` | `0x00020000` | `0x40E00000` | ✅ |
| ninsho_db | `0x03080000` | `0x42440000` | `0x000A0000` | `0x42440000` | ✅ |
| eep_net_a | `0x03160000` | `0x42520000` | `0x00020000` | — | 本次算出 |
| eep_net_b | `0x03180000` | `0x42540000` | `0x00020000` | — | 本次算出 |
| wifi_info | `0x031A0000` | `0x42560000` | `0x00020000` | — | 本次算出 |
| nfc_info | `0x031C0000` | `0x42580000` | `0x00020000` | — | 本次算出 |

合计 `0x1C0000` = 1,835,008 B。全部落在函数自己的窗口 `[0x40000000,0x470C0000)` 内，
且每个长度都是 128 KiB（`0x20000`）的整数倍 —— 与擦除入口 `0x041FFFA4` 要求的
`addr≪15 | len≪23 == 0` 粒度自洽。

---

## 3. 载荷设计

* **CFG**：`NANDBAK`（默认 **0**）、`FULL`（默认 1）、`OFFSET`/`LEN`（单块）、`HOLD`、`SETTLE`。
  超范围整行忽略；卡上 CFG 必须过 `check_card_cfg.py`。
* **日志**：两次 truncate-write（头 + 结果）。每块只写 `name/logical/len/crc32/got/ms` 和
  **前 64 字节**（128 hex 字符），不写整块 ⇒ 日志 ~3.4 KiB。
* **原始文件**：`FULL=1` 时每块一个 8.3 文件名（`NBPOST3.BIN` … `NBNFC.BIN`），
  一次 `fs_open(1,1)` + 顺序 `fs_write`。**fs_* 支持写**，这条路径在真机上有先例
  （`out/GX9LDR_RAMDUMP.BIN` 写出 8,253,616 B 的 `GX9RAM.BIN`）。
* **fail-closed**：读返回非 0 → 一行日志 + 释放路径（关文件/footer/flush/return）；
  写卡失败 → 降级为 CRC 清单（`fwrite=degraded`）；预算到点 → 块边界停。
* **只读结构**：镜像里没有 `p_poke*`/`probe_store32`/`p_code_patch`，没有擦除
  （`0x041FFFA4`）、没有控制器命令写入器（`0x041FFB1A`）、没有 `fs_remove`/`fs_seek`；
  固件调用面 = 7 个常量，多一个就红。

> **编译选项 `-O0` 不是性能选择，是"测的镜像 = 发的镜像"**：`-O1` 下 clang 会在 `sb_c` 生成
> `itttt ne`（块内含 `ldrd`），unicorn 2.1.4 对 IT 块之后的 `subs` 标志更新建模错误，实测让
> `sb_d` 的数字输出循环永不结束。载荷本身没问题，但我们拒绝让测试对象和交付对象不是同一个
> 二进制，所以整份 `-O0`，并让静态检查断言镜像里没有多指令 IT 块。

---

## 4. 测试：294 条断言，0 failed

| 套件 | 条数 | 覆盖 |
|---|---|---|
| `check_nandbak.py` | **84** | 镜像布局（GXLD/入口/`_end`/`.data`/`.text` 不可写/无 `.exidx`/无重定位）；计划表 10 行全部物化；NAND 窗口**只有一个可执行常量** `0x041FFECF`；擦除/命令/扇区读/4x 包装**缺席**；符号白名单（无 `poke`/`store32`/`code_patch`/`erase`/`fs_remove`/`fs_seek`…）；唯一 RAM 常量 `0x00A13004`；7 条固件调用面；8.3 名；日志 token；栈 88 B ≤ 0x800；无多指令 IT 块 |
| `test_nandbak_offline.py` | **104** | T1 函数反汇编 24 条断言（参数寄存器/返回/两个边界字面量/512B 算术/锁/句柄/epilogue）；T2 用 `gx9_toc.json` **重算** 10 个地址并与 `nandbak.h` 对拍、与第三方 6 值对拍、长度与 `out/gx9_dec` 文件大小对拍；T3 CRC32（`0x989B8927`、标准校验值、下一块不同、半块不同）；T4 卡 CFG（解析/范围/默认值/`check_card_cfg.py` PASS）；T5 镜像只读交叉检查 |
| `test_nandbak.py` | **106** | N1 真二进制 unicorn 真跑：448 次 4 KiB 调用、10 块 CRC 与 `out/gx9_dec` 逐块相等、head64 相等、10 个原始文件**逐字节相等**、门禁 `match=1`、**固件窗口 0 次写**、擦除/命令 tripwire 0 次；N2 disarm 0 读；N3 无 CFG 仍 disarm；N4 单块；N5 读失败即刻停（`why=0x33`）；N6 写卡失败降级但仍出 CRC；N7 预算切块（`cut=1`/`why=0x34`）；N8 确定性；N9 越界 OFFSET 被忽略；N10 tripwire |

关键数字：**NAND 读调用 448 次**（9×32 + 160），全部 4 KiB 对齐；`postboot3` CRC = `0x989B8927`；
10 个卡上文件与解密分区逐字节相同。

---

## 5. 产物与卡包

```
out/GX9LDR_NANDBACKUP.BIN   9,052 B
  sha256 e168d5486dc09e588d85073095f3aec74ff6ef8c79abb33050e9c64b813da055
  entry 0x00A13009 (GXLD+8, Thumb)     _end 0x00A18AD0
  text 8,870 B / data 180 B / bss 14,000 B    最深栈帧 88 B
```

桌面 `GX9卡-NAND备份/`：

| 文件 | 大小 | 校验 |
|---|---|---|
| `GX9LDR.BIN` | 9,052 B | sha256 与 `out/GX9LDR_NANDBACKUP.BIN` 相同 |
| `NOVAHOLD.CFG` | 426 B | `python port/gx9/check_card_cfg.py` → **PASS**（`NANDBAK=1 FULL=1 HOLD=60000 SETTLE=1000`） |
| `怎么用.txt` | 2,555 B | 只读说明 / 步骤 / 判据 / 万一 |

仓内副本在 `port/gx9/nandbak/card/GX9卡-NAND备份/`（同一组文件）。

**受保护面**：9 个已发布 BIN 的 sha256 构建前后**逐字节一致**（`guard-bins.sha256` 二次比对）；
`repo/` 388 文件快照一致；`port/gx9/navprobe`、`navv5`、`sdk` 快照一致，`concurrent_edits=0`。
未触碰 `_todo.json`、`CURRENT.md`、`port/gx9/navv*`、`repo/`、任何其它卡包。

> 唯一一处"改到共享文件"：`port/gx9/check_card_cfg.py` 的键表增加了 4 个 nandbak 键
> （`NANDBAK`/`FULL`/`OFFSET`/`LEN`），并把 `NANDBAK` 加进"探测型载荷"判定（这类载荷不交互，
> 不需要键位映射）。这是纯追加，每个新载荷都这么加；已回归：navv4/navv5 的老卡仍然 PASS。

---

## 6. 这个载荷最坏能造成什么后果

**先说结论：不可能写 NAND/EEPROM，也不可能写相机内存 —— 这不是"我们小心"，是镜像里没有这类入口。**

结构性证据（`check_nandbak.py`，可复跑）：

1. 镜像里 NAND 窗口只有一个可执行常量 `0x041FFECF`（读）。擦除 `0x041FFFA4`、
   控制器命令写入器 `0x041FFB1A`、扇区读 `0x041FF898`、两个 4x 读包装 **都不存在**。
   擦除是唯一能把 NAND 置入 program/erase 模式的路径，它不在镜像里。
2. 镜像里没有任何 camera store（`p_poke*`/`probe_store32` 符号不存在），也没有 `p_code_patch`。
   unicorn 侧对"载荷镜像 + 栈以外"的任何写都记账：**0 次**。
3. 固件调用面被钉成 7 个常量（读 + 5 个 fs/时间 + 派生 fs_read），多一个 E1 就红。

那么**真实的最坏情况**只有下面这些，按严重度排：

| # | 场景 | 后果 | 可恢复性 |
|---|---|---|---|
| 1 | 函数内部的 0xCC 锁在开机回调里拿不到（例如某个任务长期持锁） | 相机**停在开机阶段** | 拔电池即恢复；无残留 |
| 2 | 介质层在读到坏块时自身异常（data abort） | 相机复位（loader3 的 abort 路径就是 reset） | 自动重启；无残留 |
| 3 | 分区地址在**非 v1.5/非 GX9** 的机器上指向别处 | 备份到错的数据，`gate match=0` | 只读；无残留 |
| 4 | 卡写满/写保护 | `fwrite=degraded`，只出 CRC 清单 | 换卡重跑 |
| 5 | 卡上已有同名 `NB*.BIN` | 被覆盖（仅卡上文件） | 自己的卡 |

**唯一可能致命的假设**是"这台机器确实是 DC-GX9 v1.5"。如果机型不符，最坏也只是读到错误数据
或读函数不存在（跳进非法地址 → 复位）。**任何情况下都不会有"写坏 NAND"这一类后果**，
因为镜像里根本没有那条指令路径。

副作用面：屏幕完全不动（不挂钩子、不写帧缓冲），相机设置不动（不调 `quality_set`/`style_set` 之类），
唯一的持久化动作是**往 SD 卡写 11 个文件**。

---

## 7. 复跑

```bash
sh port/gx9/nandbak/build_nandbak.sh          # 构建 + 三道门禁（294 条）
python port/gx9/nandbak/test_nandbak.py --bin out/GX9LDR_NANDBACKUP.BIN
python port/gx9/check_card_cfg.py "$HOME/Desktop/GX9卡-NAND备份/NOVAHOLD.CFG"
```

机上判据（把 `NOVAHOLD.LOG` 拿回来先看这两行）：

```
[nand] gate name=postboot3 want=989B8927 got=XXXXXXXX match=1
[nand] done=1 blocks=10 ok=10 fail=0 read=001C0000 full=1 cut=0 ... why=0x00
```

`match=1` 才说明这次飞行读到的内容与官方 v1.5 的该分区**逐字节一致**，
也才说明逻辑地址换算和读函数用法都对了。
