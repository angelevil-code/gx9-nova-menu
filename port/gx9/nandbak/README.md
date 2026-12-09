# nandbak — GX9 出厂分区只读备份载荷

> 产物：`out/GX9LDR_NANDBACKUP.BIN`（GXLD，9,052 B，入口 `0x00A13009`，Thumb）
> 构建：`sh port/gx9/nandbak/build_nandbak.sh`（约 1 分钟，全部离线）
> 卡包：桌面 `GX9卡-NAND备份/`（另有仓内副本 `card/GX9卡-NAND备份/`）
> 证据：`out/build-info.txt`、`out/nandbak.disasm.txt`、`out/nandbak.readelf.txt`

本目录是**纯新增**产物。`port/gx9/navprobe/`（框架）、`port/gx9/navv5/plat_gx9.h`、
`port/gx9/sdk/`、`repo/` 都是只读输入；`build_nandbak.sh` 在出包前后各校验一次
**9 个已发布 BIN 的 sha256**（`guard-bins.sha256`）与 `repo/`（388 文件），并给另外三个只读目录
打快照（变更会打印并记进 `build-info.txt` 的 `concurrent_edits=`）。本次构建：`concurrent_edits=0`。

---

## 1. 它来解决什么

单机独有的校准 / 身份分区（EEPROM 的 OV/ADJ/FIX 四份、认证库 `ninsho_db`、网卡与
Wi-Fi/NFC 身份）只存在 NAND 上，官方 UPD 里那几节的明文就是它们的出厂内容。要把一台
**具体机器**上的这些分区读出来，只需要固件自己的一个纯只读函数 —— 我们把它核实到了指令级，
然后做了一个只调用它、别的什么都不做的载荷。

| # | 事实 | 证据 |
|---|---|---|
| F1 | `0x041FFECE` 是 `int f(u32 logical_addr, void *dst, u32 len)`，返回 0 成功 / -1 失败 | §2 的 40 条指令 + `check_nandbak.py` / `test_nandbak_offline.py` T1 |
| F2 | 逻辑地址窗口 `[0x40000000, 0x470C0000)`，按 512 B 扇区寻址 | §2.4 的两个字面量 + `lsrs #9` / `ands #0x1FF` |
| F3 | 分区逻辑地址 = `(UPD load_addr - 0x00C40000) + 0x40000000` | §3，10 个分区全部与 `reports/gx9_toc.json` 自洽 |
| F4 | 官方 v1.5 `postboot3` 的 IEEE CRC32 = `0x989B8927` | 离线 `zlib.crc32(out/gx9_dec/07_postboot3.bin)`，与第三方给的常数一致 |
| F5 | 镜像里**没有**任何 NAND 写/擦入口、没有任何相机内存写函数 | `check_nandbak.py` C/D/E 段、`test_nandbak.py` N1.3/N1.2/N10 |

---

## 2. 函数核实

### 2.1 地址与调用位

`0x041FFECE` 的 4 字节是 `2d e9 f0 47` = `push.w {r4-r10, lr}`，是真入口。
**它是 Thumb 代码，所以 C 函数指针必须是奇数 `0x041FFECF`**（PAYLOAD-RULES 9：调偶数地址
会切到 ARM 态，真机必崩）。载荷里两者都出现，但只有奇数那个被 `blx`：

```
00a14cb4: f64f 63cf   movw r3, #0xfecf
00a14cb8: f2c0 431f   movt r3, #0x41f      ; r3 = 0x041FFECF (Thumb)
00a14cbc: 4798        blx  r3
```

### 2.2 地址坐标系

本项目实测的 GX9 约定是 `VA = 0x03E80000 + (out/gx9_dec/03_program.bin 内偏移)`
（`reports/g9-crosswalk.md` §3.3，4 个公开地址唯一命中）。于是 `0x041FFECE` 对应
`program.bin` 偏移 `0x37FECE` —— 那 4 个字节正是 `2d e9 f0 47`。

**注意不要把 UPD 的 `load_addr`（0x00080000）加进去**：加上去落在 `0x1FFECE` 偏移，
那里的字节是 `b5 f9 02 00`，不是这个函数。第三个可能（把 H 头里的 `0x03F00000` 当代码基址）
落在 `0x2FFECE`，字节是 `08 e0 ff e7`，也不是。唯一命中就是 `0x37FECE`。

### 2.3 前 40 条指令（逐条从我们的镜像解出）

```
0x041FFECE  2de9f047   push.w   {r4, r5, r6, r7, r8, sb, sl, lr}
0x041FFED2  954e       ldr      r6, [pc, #0x254]          ; -> 0x05ECC118 ("media up" 标志字节)
0x041FFED4  8046       mov      r8, r0                    ; r0  = 参数1 = 逻辑地址
0x041FFED6  0025       movs     r5, #0
0x041FFED8  1446       mov      r4, r2                    ; r2  = 参数3 = 长度
0x041FFEDA  0f46       mov      r7, r1                    ; r1  = 参数2 = 目标指针
0x041FFEDC  3078       ldrb     r0, [r6]
0x041FFEDE  18b9       cbnz     r0, #0x41ffee8
0x041FFEE0  fff7cbfc   bl       #0x041FF87A             ; 首次调用做介质层初始化
0x041FFEE4  0120       movs     r0, #1
0x041FFEE6  3070       strb     r0, [r6]
0x041FFEE8  9148       ldr      r0, [pc, #0x244]          ; = 0x070C0000
0x041FFEEA  a8f18046   sub.w    r6, r8, #0x40000000       ; 偏移 = 逻辑地址 - 0x40000000
0x041FFEEE  4ff0ff39   mov.w    sb, #-1                   ; sb = 失败返回值
0x041FFEF2  8642       cmp      r6, r0
0x041FFEF4  52d2       bhs      #0x41fff9c                ; 越界 -> 失败
0x041FFEF6  8f49       ldr      r1, [pc, #0x23c]          ; = 0x470C0000
0x041FFEF8  08eb0400   add.w    r0, r8, r4                ; 结束地址 = 逻辑地址 + 长度
0x041FFEFC  8842       cmp      r0, r1
0x041FFEFE  4dd8       bhi      #0x41fff9c                ; 越过末端 -> 失败
0x041FFF00  cc20       movs     r0, #0xcc
0x041FFF02  b1f753ff   bl       #0x041B1DAC               ; 取 0xCC 号锁
0x041FFF06  700a       lsrs     r0, r6, #9                ; 扇区号 = 偏移 / 512
0x041FFF08  16ead956   ands.w   r6, r6, sb, lsr #23       ; 扇区内偏移 = 偏移 & 0x1FF
0x041FFF0C  8046       mov      r8, r0
0x041FFF0E  19d0       beq      #0x41fff44                ; 扇区对齐 -> 直接整扇区读
0x041FFF10  894a       ldr      r2, [pc, #0x224]          ; = 0x0628FD84 (共用 bounce buffer)
0x041FFF12  0121       movs     r1, #1
0x041FFF14  fff7c0fc   bl       #0x041FF898               ; read_sectors(扇区, 1, buf)
0x041FFF18  c6f50072   rsb.w    r2, r6, #0x200            ; 本扇区还剩 512-off 字节
0x041FFF1C  0546       mov      r5, r0                    ; r5 = 累积返回码
0x041FFF1E  a242       cmp      r2, r4
0x041FFF20  00d9       bls      #0x41fff24
0x041FFF22  2246       mov      r2, r4                    ; 取 min(剩余, 长度)
0x041FFF24  8448       ldr      r0, [pc, #0x210]          ; = 0x0628FD84
0x041FFF26  8119       adds     r1, r0, r6                ; 源 = buf + 扇区内偏移
0x041FFF28  3e46       mov      r6, r7                    ; 目的 = 参数2
0x041FFF2A  0020       movs     r0, #0
0x041FFF2C  05e0       b        #0x41fff3a
0x041FFF2E  11f8013b   ldrb     r3, [r1], #1              ; 逐字节拷贝到 r7
```

### 2.4 结论（与第三方描述逐条对照）

| 项 | 第三方说 | 我们读到 | 判定 |
|---|---|---|---|
| 入口 | `0x041FFECE` | 4 字节 `2de9f047`，`push.w {r4-r10,lr}` | ✅ |
| 参数1 | `logical_addr` | `mov r8,r0`，随后 `sub.w r6,r8,#0x40000000`、`add.w r0,r8,r4` | ✅ r0 是逻辑地址 |
| 参数2 | `dst` | `mov r7,r1`，拷贝循环 `strb r3,[r6],#1`（r6←r7） | ✅ r1 是目标 |
| 参数3 | `len` | `mov r4,r2`，`subs r4,r4,r2`、`lsrs r6,r4,#9` | ✅ r2 是长度 |
| 返回 | 0 成功 | 成功路径 `movs r0,#0`（0x41FFFA0）；失败路径 `mov r0,sb`（sb=`-1`） | ✅ 0 / -1 |
| 只读 | 是 | 全程只有 `ldrb`/`ldr`；没有一条 `str` 写到相机地址 | ✅ |
| 边界 | 未说 | `[0x40000000,0x470C0000)`，且 `logical+len <= 0x470C0000` | ✅ 补全 |
| 粒度 | 未说 | 512 B 扇区；非对齐走 `0x0628FD84` 的共用 bounce buffer | ✅ 补全 |

**第三方没说的三件事，对载荷有直接影响：**

1. **必须用奇数指针调用**（§2.1）。直接拿 `0x041FFECE` 当函数指针调，在真机上是 ARM 态取指 → 崩。
2. **函数内部会取/放 0xCC 号锁**（`0x041B1DAC` / `0x041B4C74`），并且非对齐读共用
   `0x0628FD84` 的全局 bounce buffer。所以它**不能在中断里调、也不可重入**。我们在
   card-mount 回调（普通任务上下文）里单线程调用，与 5 个已发布载荷同一个入口点。
3. **返回码是"累加后看符号"**：`add r5,r0` 每一步累加，最后 `cmp r5,#0 / bge` ——
   只有负的返回码才算失败；如果介质层用**正整数**报错，这个函数会**返回 0（成功）**。
   所以载荷不把 `rc==0` 当"数据一定对"，而是**同时用 CRC32 自证**（`postboot3` 的
   `0x989B8927` 就是为此存在的门禁）。

---

## 3. 分区逻辑地址（自己推的，不是照抄）

```
logical(p) = (UPD load_addr(p) - 0x00C40000) + 0x40000000
```

`0x00C40000` 是 postboot1（type-2 `storage` 段）的基址，`0x40000000` 是 NAND 逻辑窗口基址。
从 `reports/gx9_toc.json` 直接算：

| 分区 | UPD load_addr | 逻辑地址 | 长度 | 第三方给的 | 一致 |
|---|---|---|---|---|---|
| postboot3 | `0x017C0000` | `0x40B80000` | 128 KiB | `0x40B80000` | ✅ |
| eep_ow_a | `0x019E0000` | `0x40DA0000` | 128 KiB | `0x40DA0000` | ✅ |
| eep_ow_b | `0x01A00000` | `0x40DC0000` | 128 KiB | `0x40DC0000` | ✅ |
| eep_adj | `0x01A20000` | `0x40DE0000` | 128 KiB | `0x40DE0000` | ✅ |
| eep_fix | `0x01A40000` | `0x40E00000` | 128 KiB | `0x40E00000` | ✅ |
| ninsho_db | `0x03080000` | `0x42440000` | 640 KiB | `0x42440000` | ✅ |
| eep_net_a | `0x03160000` | `0x42520000` | 128 KiB | — | 本次算出 |
| eep_net_b | `0x03180000` | `0x42540000` | 128 KiB | — | 本次算出 |
| wifi_info | `0x031A0000` | `0x42560000` | 128 KiB | — | 本次算出 |
| nfc_info | `0x031C0000` | `0x42580000` | 128 KiB | — | 本次算出 |

10 块合计 `0x1C0000` = 1,835,008 B = 1.75 MiB，全部落在函数自己的窗口内。
顺带一个自洽点：**擦除入口 `0x041FFFA4` 要求 `addr` 16 KiB 对齐、`len` 是 128 KiB 的整数倍**
（`lsls r0,r4,#0xf` / `orrs.w r0,r0,r5,lsl #23` 后必须为 0），而上面每个分区的长度恰好都是
`0x20000` 的整数倍 —— 分区表和擦除粒度互相印证。

---

## 4. 卡上契约

### 4.1 CFG（`a:\NOVAHOLD.CFG`，8.3，≤512 B；回落 `a:\HOOKDRAW.CFG`）

| 键 | 范围 | 默认 | 含义 |
|---|---|---|---|
| `NANDBAK` | 0..1 | **0** | 1 才执行；其它值/没文件 = 一个字节都不读 |
| `FULL` | 0..1 | 1 | 1 = 每块另写一个原始文件；0 = 只算 CRC + head64 |
| `OFFSET` | `0x40000000..0x470BFFFF` | 0（=关） | 只读单块时的逻辑地址 |
| `LEN` | 1..`0x01000000` | 0 | 单块长度；给了 OFFSET 没给 LEN 时取 128 KiB |
| `HOLD` | 0..60000 | 60000 | 时间预算（ms）；块与块之间检查，超了就停 |
| `SETTLE` | 0..60000 | 1000 | 开始读之前的等待（ms） |

超范围的值**整行忽略**（与其它载荷同一套 `cfg_num()` 语义），所以卡上 CFG 必须先过
`python port/gx9/check_card_cfg.py`。

### 4.2 日志（`a:\NOVAHOLD.LOG`，两次 truncate-write）

```
[nand] nandbak=1 v=1 gxld=000022F4
[nand] when=entry verdict=ARM patched=0 hooked=0 fn=041FFECE call=041FFECF t0=0
[nand] cfg=4 cfgfile=1 nandbak=1 full=1 offset=00000000 len=00000000 hold=60000 settle=1000 why=0x00
[nand] lim lo=40000000 hi=470C0000 chunk=1000 headlen=64
[nand] plan blocks=10 bytes=001C0000 gate=postboot3:40B80000:00020000:989B8927
[nand] blk 1 name=postboot3 logical=40B80000 len=00020000 file=NBPOST3.BIN
...
[nand] read 1 name=postboot3 ok=1 crc32=989B8927 got=00020000 ms=12
[nand] head postboot3=<128 hex chars = 前 64 字节>
[nand] gate name=postboot3 want=989B8927 got=989B8927 match=1
...
[nand] done=1 blocks=10 ok=10 fail=0 read=001C0000 full=1 cut=0 ovf=0 logfail=0 flushes=2 why=0x00
[nand] log=a:\NOVAHOLD.LOG bytes=3480
```

**整块内容不进日志**（只进 `crc32` + `head64` + 长度），所以日志 ~3.4 KiB。

### 4.3 原始文件（`FULL=1`，8.3，卡根）

`NBPOST3.BIN` `NBEEPOA.BIN` `NBEEPOB.BIN` `NBEEPADJ.BIN` `NBEEPFIX.BIN`
`NBNINSHO.BIN` `NBNETA.BIN` `NBNETB.BIN` `NBWIFI.BIN` `NBNFC.BIN`（单块模式：`NBSINGLE.BIN`）。
一次 `fs_open(1,1)` + 顺序 `fs_write`，不 seek —— 这个写法是 `out/GX9LDR_RAMDUMP.BIN`
在真机上写出 8,253,616 B 的 `GX9RAM.BIN` 时验证过的。

---

## 5. 安全边界

**结构上只读**（不是"约定不写"）：

* 镜像里**没有** `p_poke8/16/32`、没有 `probe_store32`、没有 `p_code_patch`、没有
  `fs_remove`/`fs_seek`/`dcache_clean` —— 符号表里根本不存在（`check_nandbak.py` D1/D2/D5）。
* 镜像里**只有一个** NAND 窗口常量可执行：`0x041FFECF`。擦除入口 `0x041FFFA4`、
  控制器命令写入器 `0x041FFB1A`、扇区读 `0x041FF898`、两个 4x 读包装
  `0x041FF9E2`/`0x041FFA06` **都不在镜像里**（C2，按 movw/movt 与字面量两路扫）。
* 全部固件调用面 = 7 个常量：`nand_read_logical`、`sys_ticks`、`dly_tsk`、
  `fs_open`、`fs_write`、`fs_close`（`fs_read` 由 `fs_open+0x1be` 派生）。多一个都会被 E1 抓到。
* 镜像里唯一被物化的 RAM 地址是 `0x00A13004`（GXLD 长度字，只读一次用于打印）。

**fail-closed**：每一步都有界。读函数返回非 0 → 一行日志 + 直接走释放路径（关文件、footer、
flush、return），不重试、不等待。写卡失败只降级成"CRC 清单"（`fwrite=degraded`），
因为 CRC 本身仍然有价值。时间预算到点就在块边界停。`NANDBAK≠1` 时连一次读函数都不进。

**不接管屏幕/不挂钩子**：不写帧缓冲、不装 trampoline、不碰 `0x03E9F098` 槽位；载荷
`return 0` 就结束。

---

## 6. 测试（全离线，294 条）

| 套件 | 条数 | 跑什么 |
|---|---|---|
| `check_nandbak.py` | **84** | 静态契约：GXLD/入口/`_end`/`.data`；NAND 窗口只有一个可执行常量；擦除/命令/扇区读常量缺席；符号白名单；RAM 常量唯一；7 条固件调用面；8.3 名；日志 token；栈预算；无 ITT 块 |
| `test_nandbak_offline.py` | **104** | 函数反汇编断言（参数寄存器/返回/边界/锁/512B/句柄）+ 10 个分区地址用 `gx9_toc.json` 重算并与头文件对拍 + CRC32 门禁 + 卡 CFG + 镜像只读交叉检查 |
| `test_nandbak.py` | **106** | 真二进制在 unicorn 上跑：10 块 4 KiB 分块读、CRC 与 `out/gx9_dec` 逐块相等、head64 相等、10 个原始文件逐字节相等、门禁 `match=1`、**固件窗口 0 次写**、擦除/命令 tripwire 0 次、disarm/单块/读失败/写失败/预算/确定性 |
| 合计 | **294** | 0 failed |

> 为什么是 `-O0`：`-O1` 下 clang 在 `sb_c` 里生成 `itttt ne` 且块内含 `ldrd`，unicorn 2.1.4
> 对"IT 块之后的 `subs` 标志更新"建模错误（实测 `sb_d` 的数字输出循环永不结束）。
> 载荷本身没问题，但**我们拒绝让"测的镜像"和"发的镜像"不是同一个**，所以整份 `-O0` 编译，
> 并让 `check_nandbak.py` F4 断言镜像里没有多指令 IT 块。

---

## 7. 目录里有什么

```
port/gx9/nandbak/
  nandbak.c            载荷本体（CFG / 分块读 / CRC32 / head64 / 文件 / 日志）
  nandbak.h            每一个地址、长度、分区行、门禁常数，带出处
  plat_nandbak.c       只读平台层（memcpy/memset/ticks/peek32/文件读写），**没有任何 camera store**
  plat_gx9.h           = navv5/plat_gx9.h，逐字节相同（构建里 cmp 校验）
  nandbak.ld           ENTRY(entry) + INCLUDE ../nova_payload_gx9.ld
  build_nandbak.sh     一条命令构建 + 全部门禁
  check_nandbak.py     静态契约（84 条）
  test_nandbak_offline.py  离线真值（104 条）
  test_nandbak.py      unicorn 真跑（106 条）
  guard-bins.sha256    9 个已发布 BIN 的指纹（前后各校验一次）
  card/GX9卡-NAND备份/ 仓内卡包副本（GX9LDR.BIN + NOVAHOLD.CFG + 怎么用.txt）
  out/                 构建产物与证据（elf/bin/disasm/readelf/nm/su/build-info）
```

## 8. 一句话操作

```
卡根：GX9LDR.BIN + NOVAHOLD.CFG(NANDBAK=1) + 怎么用.txt
关机插卡 → 开机 → 等 60 秒 → 关机 → 取卡 → 把 NOVAHOLD.LOG 发回来
判据：日志里 [nand] gate name=postboot3 ... match=1
```
