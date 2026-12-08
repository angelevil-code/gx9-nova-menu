# GX9 USB 服务通道：postboot5 dispatcher 与 8 个 handler（只读分析）

> 2026-12-06 · 角色：usb-handlers · 任务：T88
> 只读输入：`out/gx9_dec/09_postboot5.bin`（1,835,008 B，运行时基址 `0x053B0000`）、
> `out/gx9_dec/03_program.bin`（基址 `0x03E80000`）、`out/gx9_dec/05_postboot1.bin`（基址 `0x047F0000`）、
> `out/lfr_anchors.tsv`、`reports/lfr-gx9-mining.md`、`reports/info-scout.md`、`info/lfr/gx9-usb-native-protocol.md`、
> `info/lfr/gx9-memory-reads.md`、`info/github/zzwu29__nova-zh-cn/tree/installer/project/{gx80_pubkey_patch,gx80_policy_probe,gx80_ram_patch}.py`、
> `info/github/HNGSeries__lumix-g97-reverse/tree/{README.md,lumix_native.py}`、`port/gx9/usb_read.py`。
> 写出：本文件、`out/usb_handlers.tsv`。**其它工程文件一字未改**；中间脚本只在 `D:/tmp/usb/`。
> **没有连相机、没有发任何 USB 命令**（包括读）；本报告全部结论来自离线静态反汇编 + 公开研究 + 本仓库已有的真机读数。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| 8 个 handler 定位几个 | **8/8**，且每个在整幅 postboot5 里**只有 1 个引用**（dispatcher 的 `b`/`b.w`），没有第二个入口 |
| dispatcher | `0x053FBD16`（文件偏移 `0x4BD16`，容器址 `0x0184BD16`）。**不是单层 switch**：两段 `tbb`（95 + 28 项）+ 26 条立即数比较链，共 **51 个不同目标** |
| opcode 从哪来 | `frame[3]`；rx wrapper `0x053FBEEE` 把它 `strh` 到 `[0x089B86D0+8]`，dispatcher 再从那里读回来 |
| **0x9c 有范围检查吗** | **完全没有**：无范围、无白名单、无对齐检查，**连 0x9b/0x48/0x4a 都有的"服务标志"门都没有**。地址 = `frame[4:8]` LE，直接 `strh` |
| 0x48 的 `is_write=1` 存在吗 | **存在**，`frame[4]` 就是它，`frame[5]` 是宽度（16/32 位）；写后**回读**同一地址并把数据回给主机（回复 opcode `0x49`） |
| 0x48 与 0x9c 的关系 | `0x48 = 0x9c + 宽度选择 + 回读 + 服务标志门`；`0x4a = 0x9c + 宽度选择 + 服务标志门`（`write_en=0` 时只 ACK）。三者写原语完全相同（绝对 `str`/`strh`），都没有地址范围检查 |
| 能写 flash 吗 | **不能**。8 个 handler 里没有任何"带地址参数的 flash 写"；唯一用到的 flash 驱动是**读**（`0x041FFECE`，自带 `[0x40000000,0x470C0000)` 边界）。本项目已知的 sector write `0x041FFD9A` 在 postboot5 里 **0 个引用** |
| 能写 RAM 公钥区吗 | **能，通道已在**。`0x04622BAA = program+0x7A2BAA`，落在 program 的 **RAM 镜像** `0x03E80000..0x047F0000` 内（不是 flash 窗口）；32 次 `0x9c` 半字写即可覆盖 64 B 点。同代 GX80 已用**同一条路**做过（`gx80_pubkey_patch.py`：32 次半字写、断电恢复、不写 flash） |
| 还差什么 | 3 个现场确认：① 地址视图（`0x9c` 走 service 视图 `0x84622BAA`，`0x48` 走 link 视图 `0x04622BAA`）；② 该页在 MPU 下可写；③ 验签是否每次从 `0x04622BAA` 取值（描述符在 `0x04622C40`，消费点未追）。**外加一条只读实验**：`0x35` 读 idx=`0xC00D`，判定 1.5 是否真的把 0x34 的上界收到 6 KiB（见 §4.5） |

---

## 1. 口径（三套地址，先钉死）

| 视图 | 换算 | 例（dispatcher） | 依据 |
|---|---|---|---|
| 文件偏移 | `runtime - 0x053B0000` | `0x4BD16` | 本报告所有 `xx.bin[off]` |
| 运行时 / 链接 | 基准 | `0x053FBD16` | `reports/info-scout.md` §lfr 锚点、`out/lfr_anchors.tsv:90` |
| **容器（UPD 段表）** | `runtime - 0x03BB0000` | `0x0184BD16` | `reports/postboot-match.md` §6.1：postboot1/2 的容器址与运行时址对同一站点恰好差常数 `+0x3BB0000`；`reports/gx9-memory-map.md` §1 段 9 `postboot5 load 0x01800000` → `+0x3BB0000 = 0x053B0000` ✔ |
| **service 视图** | `link + 0x80000000` | `0x853FBD16` | `port/gx9/usb_read.py` 头注释；`reports/g9-signer.md`（GX9 service 别名 `0x83E80000`）；G97 实测 program 在 `0x83e80000` |

> **重要**：`0x9b/0x9c/0x5c/0x75` 实测吃 **service 地址**（项目 `usb_read.py` 已按此工作；lfr 的 `0x9c` 成功案例是 `0x85370020`），
> `0x48` 实测吃 **link 地址**（`0x0634FCD4`，真机）。所以"写 `0x04622BAA`"这句话本身有歧义，见 §4.4。

---

## 2. dispatcher：`0x053FBD16`

### 2.1 调用链

```
USB 报告 → 0x053F8076 (接收 wrapper, 51 指令)
             ∧ len = [rep+8]，len==0x1F 时改走控制通道 0x053F80C4→0x053F7ECC
             │
             └─ bl 0x053FBEEE (rx, 23 指令)
                   opcode = frame[3]            ; ldrb r0,[r0,#3]
                   strh   opcode,[0x089B86D0+8] ; 写进服务状态字
                   memcpy(0x08AA7C08, frame, len)   ; 经 0x053EA84C → program 0x041B1CB4(memcpy)
                   bl 0x053FBD16 (dispatcher)   ; r0 = 0x08AA7C08（帧副本）
                   if [0x08AA7B68+2] != 3 → 挂起标志
```

- `0x053EA84C` 是 **ARM 态 veneer**（`blx` 到偶数地址），一条 `b 0x041B1CB4` = program 的 memcpy；`0x053EA844` 同理 → `0x041B4CB8` = memset。
- 复制目的地 `0x08AA7C08`，其后已知数据起点 `0x08AA81F0`（`0x78` handler 的字面量）→ 隐含 ~`0x5E8` B 上限（**推断，非官方常量**）。

### 2.2 结构（不是单层 switch）

```
r1 = *(0x053FC030) = 0x089B86D0         ; 服务状态结构
r1 = ldrh [r1+8]                         ; opcode
cmp r1,#0x61 ; beq ...                   ; 0x61 单独
bgt  → 0x7E / 0x7F..0xD3 的比较链
cmp r1,#0x5F ; bhs → default(0x53FBE36→0x53FA660)
tbb [pc,r1]        @0x053FBD26, 表基 0x053FBD2A, 95 项 (op 0x00..0x5E)
   ...
sub.w r1,#0x62 ; cmp #0x1C ; bhs default
tbb [pc,r1]        @0x053FBD98, 表基 0x053FBD9C, 28 项 (op 0x62..0x7D)
```

**tbb 语义（沿用 `reports/dispatcher-hunt.md` §1 的 unicorn 钉死口径）**：`table_base = tbb_addr + 4`（不做 4 字节对齐），
`target = table_base + 2 * entry`，entry 是**单字节**。本 dispatcher 恰好落在 2 mod 4 地址上，用 `Align4` 会算错。

**结果**：149 个 opcode 有明确目标，**51 个不同目标函数**；其余 opcode 落 `0x053FA660`（unknown → 回 1 字节 `0x03`）。
两条 default：`0x053FA660`（unknown，5 指令，直接 ACK 0x03）与 `0x053FA66C`（**通用转发器**，234 指令，`push.w {r3..sb,lr}`，
调用 `0x048B0900`（alloc）、`0x53EA844`（memset）、`0x048B0994`（strcpy），最后把命令塞进另一个任务的队列 —— 与 `info/lfr/gx9-usb-native-protocol.md` 的 "USBMNT 队列 / 事件 `0x000e8202`" 描述一致）。
另有 10 个 opcode（`0x00,0x01,0x3D,0x5B,0x67,0x69,0x6B..0x6E`）目标是 `0x053FBEEC = bx lr`，**不产生任何回复**。

完整 opcode→目标表见**附录 A**。

### 2.3 8 个 handler 在表里的位置（逐条可复核）

| opcode | dispatcher 里的落点 | 最终目标 | 复核 |
|---|---|---|---|
| 0x34 | tbb1[0x34]=`0x8C` → `0x53FBD2A+0x118 = 0x53FBE42` | `b 0x053FBAF4` | ✔ |
| 0x35 | tbb1[0x35]=`0x8E` → `0x53FBE46` | `b.w 0x053FB9B6` | ✔ |
| 0x38 | tbb1[0x38]=`0x8D` → `0x53FBE44` | `b 0x053FBA3E` | ✔ |
| 0x3a | tbb1[0x3a]=`0xDD` → `0x53FBEE4` | `b.w 0x053FA8D0` | ✔ |
| 0x48 | tbb1[0x48]=`0xD9` → `0x53FBEDC` | `b.w 0x053FAA50` | ✔ |
| 0x4a | tbb1[0x4a]=`0xDB` → `0x53FBEE0` | `b.w 0x053FA9E4` | ✔ |
| 0x9b | cmp 链 `cmp #0x9b; beq 0x53FBE78` | `b.w 0x053FB4E0` | ✔ |
| 0x9c | cmp 链 `cmp #0x9c; beq 0x53FBE7C` | `b.w 0x053FB4AE` | ✔ |

> 这 8 条同时是"`out/lfr_anchors.tsv` 的地址在 1.5 里对得上"的第二重证据：不靠 Ghidra 表，靠 dispatcher 自己的跳转目标。

---

## 3. 8 个 handler 逐个分析

公共事实：
- 参数基址 `r0 = 0x08AA7C08`（帧副本）；回复头 `R = 0x08AA7B68`，`R+2` 写 `3`、`R+4` 写 `2`（rx 用 `R+2==3` 判"有回复"）。
- 回复统一经 `0x053FA58C`（按 `r1` 选帧类；`r3` 是回复 opcode 字节）；"1 字节 ACK/状态"走 `0x053FA648`。
- 地址字段一律 **LE**：`addr = b[4] | b[5]<<8 | b[6]<<16 | b[7]<<24`（0x9b/0x9c）或 `b[6..9]`（0x48/0x4a）。
- **没有任何 handler 调用 ThreadX 内核 API**；被调的都是本组件回复器 + program/postboot1 的 flash/容量驱动（经 postboot1 的 `b.w` veneer）。

### 3.1 `0x34` @ `0x053FBAF4` — 有界半字写（设置影子）

```c
R[2]=3; R[4]=2;
idx  = frame[4] | frame[5]<<8;      // u16 字索引
val  = frame[6] | frame[7]<<8;      // u16 值
area = frame[8];
switch (area) {
  0x10: case 0x11: base = 0x03EA0000; break;   // A 影子（10/11 同一个）
  0x21:            base = 0x03EE0000; break;
  0x22:            base = 0x03F00000; break;
  0x60..0x63:      ACK(3); return;             // 明确拒绝
  default:         base = *(u32*)0x06126B28;   // "当前 bank" 指针
}
if (area is one of 0x10/0x11/0x21/0x22) selbank(area);   // 0x053FB98E(area,1)
if (idx >= 0xC00) { ACK(3); return; }                    // ← 1.5 的硬上界
if (base == 0)    { ACK(3); return; }
if (base + 2*idx == 0x03EB5C28) { ACK(0); return; }      // 唯一例外的保护地址
*(u16*)(base + 2*idx) = val;                             // ← 唯一写点 0x053FBB50
ACK(0);
```

- **范围检查：有**，但是"索引 <0xC00 + 基址白名单"，不是"地址范围"。
- 目标地址仍落在 program 镜像里（`0x03EA0000`=program+0x20000、`0x03F00000`=program+0x80000，与 `reports/lfr-gx9-mining.md` 的 eep 影子逐字节相同）——**这就是"program 段在 RAM 里且可写"的固件自证**（见 §4.3）。
- 依赖：`0x053FB98E`（→`0x053FA87A` area→索引，→`0x048B0508`→program `0x0426AEA4` 容量表）、`0x053FA648`。

### 3.2 `0x35` @ `0x053FB9B6` — 有界半字读

同 0x34 的 idx/area 解析，但 `area = frame[6]`（**不是 frame[8]**），且：
- 边界同上（`idx<0xC00`），**没有** "base==0" 检查；
- 读 `ldrh` @`0x053FBA0A`，回复 2 字节（低字节在前），帧类 8 / 回复 opcode `0x36`。

### 3.3 `0x38` @ `0x053FBA3E` — 整 bank 读（先装 bank 再读一个字）

```c
area = frame[6]; idx = frame[4] | frame[5]<<8;
switch (area) {
  0x10: src=0x40DA0000; break;   0x11: src=0x40DC0000; break;
  0x20: case 0x21: src=0x40DE0000; break;
  0x22: src=0x40E00000; break;
  default: size=0; → reject
}
size = bank_size(area);                    // 0x053FB98E → 0x048B0508 → 0x0426AEA4
flash_read(src, 0x193D6800, size);         // 0x048B08B8 → program 0x041FFECE
if (idx >= size/2) { ACK(3); return; }     // 上界 = 容量（字）
reply(2 字节 @0x193D6800 + 2*idx);
```

- **范围检查：有**（`idx < capacity/2`），而且 flash 读驱动自己还有一层 `[0x40000000,0x470C0000)` 边界（见 §4.3）。
- 只读：只把 flash 拷进 `0x193D6800`，不回写。
- 与我们实测一致：lfr 的"area 0x20 返回 `0800ff010300…`"= 容量 0 → 上界拒绝（`0x20` 在 `0x3a` 报的 5 个 area 里不存在）。
- 依赖：`0x053FB98E`、`0x048B08B8`（→`0x041FFECE`）、`0x053FA58C`、`0x053FA648`。

### 3.4 `0x3a` @ `0x053FA8D0` — area 元数据（无地址参数）

- `mode=frame[4]`：`0`=枚举（14 行 × 5 B `{id,size[4]}`，回复 opcode `0x3B`、长度 `0xFB`）；`1`=单 area（`area=frame[5]`，`>=6` 时 +1，回 6 B）；`2`=摘要（回 1 B `0x0D`）。
- 栈缓冲 `0x12C`，先 `memset`（`0x053EA844`→`0x041B4CB8`）。
- 依赖：`0x048B0508`（容量）、`0x053FA87A`（area→索引）、`0x053FA58C`。**只读。**

### 3.5 `0x48` @ `0x053FAA50` — 绝对 半字/字 读 **或** 写（带回读）

```c
R[2]=3; R[4]=2;
is_write = frame[4];            // ← 写选择子
width    = frame[5];            // 0=16-bit，非 0=32-bit
addr     = frame[6] | frame[7]<<8 | frame[8]<<16 | frame[9]<<24;   // LE u32
val      = frame[10] | frame[11]<<8 | frame[12]<<16 | frame[13]<<24;
if (is_write) {
    if (*(u8*)0x089B86D0 != 0) { ACK(1); return; }      // 服务标志门
    if (width) *(u32*)addr = val; else *(u16*)addr = val; // ← 写点，0x053FAA9E / 0x053FAAA2
} else {
    if (*(u8*)0x089B86D0 != 0) { ACK(1); return; }
    data = width ? *(u32*)addr : *(u16*)addr;            // 0x053FAABA / 0x053FAABE
}
reply(op=0x49, len=5, {width, data[0..3]});
```

- **范围检查：无**（只有服务标志）。
- **写模式存在**（`is_write=1`），并且**回读**同一地址把值回给主机（因此"写成功"可自证）。
- 注意：`frame[4]` 与 `frame[5]` 的语义在本机型上是"写/宽度"，与 0x9b/0x9c 的 `[4:8]=addr` 不同 —— **同一 opcode 家族两套操作数布局**，这是最容易写错的地方。

### 3.6 `0x4a` @ `0x053FA9E4` — 绝对 半字/字 写 + ACK

```c
write_en = frame[4];   // 0 → 只 ACK，不写
width    = frame[5];
addr     = frame[6..9] LE;  val = frame[10..13] LE;
if (*(u8*)0x089B86D0 != 0) { ACK(1); return; }
if (write_en) { width ? *(u32*)addr = val : *(u16*)addr = val; }  // 0x053FAA44 / 0x053FAA48
ACK(0);
```

- **范围检查：无**。与 0x48 的区别：**不回读**，`write_en=0` 时退化成 ping。
- 入口不是经典序言：首指令 `ldr r2,[pc,#0x3E8]`，`+8` 才是 `push {r4,r5,lr}`；合法性由"前驱 `0x053FA9E2` 是 `b`" + "dispatcher `b.w` 目标"保证。

### 3.7 `0x9b` @ `0x053FB4E0` — 绝对半字读

```c
addr = frame[4..7] LE;
if (*(u8*)0x089B86D0 != 0) { reply(1 B, 0x01); return; }   // 服务标志门
u16 v = *(u16*)addr;                     // 0x053FB524 ldrh
reply(class 8, op=0x36, len=2, v);       // 低字节在前
```

- **范围检查：无**（只有服务标志）。改一个**不存在的地址**的后果不是"被拒"，而是 data abort / dispatcher 挂死（`0x70@0x40000000` 就是活例）。

### 3.8 `0x9c` @ `0x053FB4AE` — 绝对半字写（**裸写**）

完整的 20 条指令（`0x053FB4AE..0x053FB4DC`）：

```c
R = 0x08AA7B68;
R[2]=3; R[4]=2;
u32 addr = frame[4] | frame[5]<<8 | frame[6]<<16 | frame[7]<<24;  // LE
u16 val  = frame[8] | frame[9]<<8;                                 // LE
*(u16*)addr = val;                                                 // 0x053FB4D8 strh r3,[r2]
ACK(0x01);                                                         // b.w 0x053FA648
```

- **没有任何检查**：没有 `cmp` 边界、没有 area 表、没有服务标志、没有对齐、没有地址视图转换。
- 它是整个 dispatcher 里**唯一一个"零前置条件"的写原语**；`0x48/0x4a` 至少还查服务标志，`0x34` 有 6 KiB 上界。
- 无函数调用（`calls = []`），只有末尾 `b.w` 到公共 ACK。

### 3.9 handler 位置摘要

| opcode | 运行时 | 文件偏移 | 容器址 | 入口形态 | 长度（字节，含尾部 b） |
|---|---|---|---|---|---|
| 0x34 | 0x053FBAF4 | 0x4BAF4 | 0x0184BAF4 | push.w 序言 | ~0x80 |
| 0x35 | 0x053FB9B6 | 0x4B9B6 | 0x0184B9B6 | push 序言 | ~0x88 |
| 0x38 | 0x053FBA3E | 0x4BA3E | 0x0184BA3E | push 序言 | ~0xB8 |
| 0x3a | 0x053FA8D0 | 0x4A8D0 | 0x0184A8D0 | push.w 序言 | ~0x114 |
| 0x48 | 0x053FAA50 | 0x4AA50 | 0x0184AA50 | push 序言 | ~0xB2 |
| 0x4a | 0x053FA9E4 | 0x4A9E4 | 0x0184A9E4 | 字面量入口（+8 push） | ~0x6E |
| 0x9b | 0x053FB4E0 | 0x4B4E0 | 0x0184B4E0 | 字面量入口（+4 push） | ~0x54 |
| 0x9c | 0x053FB4AE | 0x4B4AE | 0x0184B4AE | 字面量入口（+2 push） | 0x30（到 0x053FB4DC 的 b.w） |

---

## 4. 三问

### 4.1 `0x9c`（写半字）的 handler 是否接受任意地址？

**是，完全接受任意地址。**

| 检查项 | 0x9c | 0x9b | 0x48 | 0x4a | 0x34 |
|---|---|---|---|---|---|
| 地址范围 | **无** | 无 | 无 | 无 | 索引 <0xC00（不是地址范围） |
| 白名单 / area 表 | **无** | 无 | 无 | 无 | 有（4 个固定基址 + 1 个指针） |
| 服务标志 `[0x089B86D0]` | **不查** | 查 | 查 | 查 | 不查 |
| 对齐检查 | 无 | 无 | 无 | 无 | 天然对齐（idx*2） |
| 地址视图转换 | 无（原样解引用） | 无 | 无 | 无 | 无 |

上游也没有兜底：`0x053F8076`（接收 wrapper）只做 `len = [rep+8]` 与 `len==0x1F` 的分流；
`0x053FBEEE`（rx）只做 `memcpy` + 把 `frame[3]` 写进状态字；`0x053FBD16`（dispatcher）只按 opcode 分流。
**从 USB 帧到 `strh` 的整条链上，没有任何一处比较过这个 32 位地址。**

唯一的"隐含约束"是帧长：class-8 帧 16 字节；帧副本缓冲 `0x08AA7C08` 之后已知数据在 `0x08AA81F0`（≈1512 B，推断）。

**失败模式要写清**：非法地址不会被"安全拒绝"，而是触发总线错误/让 dispatcher 挂死（lfr 的 `0x70` + `0x40000000` 实测冻结，需要拔电池）。所以"任意地址"既是能力，也是风险。

### 4.2 `0x48` 的写模式是否存在？与 `0x9c` 什么关系？

**存在**，而且比 0x9c 更"好用"（带回读）：

- `frame[4] = is_write`（0=读，1=写）；`frame[5] = width`（0=16-bit，非 0=32-bit）；地址 `frame[6:10]`；值 `frame[10:14]`。
- 写：`0x053FAA9E str` / `0x053FAAA2 strh`；读：`0x053FAABA ldr` / `0x053FAABE ldrh`；回复 opcode `0x49`，5 字节 `{width, data[0..3]}`。
- 前置条件只有一个：服务标志 `[0x089B86D0][0] == 0`。

关系（同一族写原语，差别只在外围）：

```
0x9c = 绝对写(16)                                   ← 零前置
0x4a = 绝对写(16/32) + 宽度选择 + 服务标志门        ← write_en=0 时只 ACK
0x48 = 绝对写(16/32) + 宽度选择 + 服务标志门 + 回读  ← 写完立刻读回给主机
0x34 = 有界写(16)（索引 + 基址白名单，6 KiB 窗口）   ← 唯一"有边界"的写
```

**对本项目直接相关**：`port/gx9/usb_read.py` 把 `0x48` 当读 opcode 放行；T84 记录过"`0x48` 写选择子绕过黑名单"的漏洞。静态代码证实该漏洞成立：只要 `frame[4]!=0`，它就是写。现有工具必须按 `frame[4]==0` 硬拒绝（据 T84 已修，本报告只做静态确认）。

### 4.3 有没有"写 flash / RAM 公钥区"的可达路径？

**分两半回答：flash 不行，RAM 公钥区可行。**

#### (a) flash：不可达（8 个 handler 里没有带地址参数的 flash 写）

- 固件自己的 flash 读驱动 `0x041FFECE` 在入口就把源地址限制到 **[0x40000000, 0x470C0000)**（118 MB）：
  ```
  041ffeec  sub.w r6, r8, #0x40000000
  041ffef2  cmp   r6, r0            ; r0 = [0x04200130] = 0x070C0000
  041ffef4  bhs   fail
  041ffef8  add.w r0, r8, r4
  041ffefc  cmp   r0, r1            ; r1 = [0x04200134] = 0x470C0000
  041ffefe  bhi   fail
  ```
  → **flash 窗口 = `0x40000000..0x470BFFFF`**。这同时解释了红线 `0x70` 为什么一碰就冻：`0x70` 的算法就是 `0x40000000 + 2*index`（`mov.w r4,#0x40000000; ldrb r6,[r4,r1,lsl #1]`），index=0 正好踩在 flash 窗口基址/CFI 命令区。
- 8 个 handler 用到的 flash 操作**全是读**（`0x38` 经 `0x048B08B8`→`0x041FFECE`；`0x8e` 经 `0x048B08B4` 做两次读+比较）。
- 本项目已知的 sector write `0x041FFD9A` 在 postboot5 全镜像里**0 个引用**（`bl/b/b.w/blx` 全扫）。
- `0x28/0x2b/0xb0/0xb4` 调的 `0x048B0900/0924/0994` 经 veneer 落到 program `0x041F9168`（按索引的 NVM 操作）、`0x041E3480`（页表操作）、`0x0417ED60`（`strcpy`）——是"把命令塞进别的任务/写 NVM 页"，不是 USB 帧驱动的 flash 编程。
→ **想改 flash 里的任何字节（包括 flash 里的公钥副本，如果有），这 8 个 handler 给不了。**

#### (b) `0x04622BAA` 在哪：**program 的 RAM 镜像**，不是 flash

| 事实 | 证据 |
|---|---|
| `0x04622BAA = program + 0x7A2BAA` | `0x04622BAA - 0x03E80000 = 0x7A2BAA`；`reports/g9-signer.md` §"GX9 公钥链接地址"；该处 64 B 的 SHA-256 = `9f1c0f68…`（与 lfr 文档 POINT_SHA 一致） |
| 描述符 `(64, 0x04622BAA)` 在 `0x04622C40` | 本报告直接读镜像：`40 00 00 00 aa 2b 62 04` |
| program 运行时镜像范围 | `0x03E80000..0x047F0000`（`0x970000` B = 9.4 MB，与段表 `size 0x970000` 相同） |
| **它不是 flash** | flash 窗口是 `0x40000000..0x470C0000`（上面 §a 的固件自证）；`0x0462…` 差了一个数量级 |
| **它在 RAM 且可写** | ① 同代/GX9 同构的 G97 独立实测："Program image lives at `0x83e80000 .. 0x847f0000`"，且能从那里读出 Thumb-2 代码（`0x84750200`）；② GX9 固件自己的 `0x34` 直接写 `0x03EA0000`（=program+0x20000）、`0x71` 写 `0x03EAB822`、`0x72` 写 `0x03EB5C22` —— 设计上就把 program 段当可写影子；③ 段表把 4 份 eep 影子直接放在 program+0x20000/+0x40000/+0x60000/+0x80000，并与 `11/12/13/14_eep_*.bin` 逐字节相同（`reports/lfr-gx9-mining.md`） |

#### (c) 跨机型铁证：GX80 已经用**同一条路**做过

`info/github/zzwu29__nova-zh-cn/tree/installer/project/gx80_pubkey_patch.py`（本仓库上游，GX80 v1.2）：

```
"Temporarily replace the GX80 v1.2 update-verification public key in service RAM.
 ... Writing another point there makes the *unchanged* production path accept a
 directory signed with the matching private key. Nothing is written to flash by
 this tool; a power cycle restores the original key."
 --apply     guards, then 32 halfword writes, then full-block verification
```

- 用的就是 `0x9c`（`gx80_policy_probe.write_word` → `p[3]=0x9c`，`p[4:8]=addr LE`，`p[8:10]=value`，与 GX9 完全同构）；
- 地址也是"service 视图" `0x80000000 + link`（GX80 `PUB=0x0065B8D2` → `0x8065B8D2`）；
- `gx80_ram_patch.py` 用同一原语做整段 RAM 补丁（`write_word` 逐半字）。

→ **GX9 的 `0x04622BAA` 就是同一类目标**：32 次 `0x9c`（或 16 次 `0x48` 32-bit 写）即可覆盖 64 B 点。

#### (d) 结论

| 判断 | 结论 | 置信 |
|---|---|---|
| USB 侧存在"绝对写任意 32 位地址"的原语 | **是**（`0x9c` 无任何检查；`0x48/0x4a` 仅服务标志） | high（逐指令） |
| 该原语能覆盖 `0x04622BAA` 的 64 B | **是**（32 次半字，地址完全由帧决定） | high（逐指令） |
| `0x04622BAA` 是可写 RAM 而非 flash | **是**（flash 窗口另有其址；program 镜像在 RAM，且固件自己写同段数据） | medium-high（静态+G97 实测+固件自证；缺一次 GX9 本机读回） |
| 写了就能让改签名的包过验签 | **未证**（描述符在 `0x04622C40`，消费点没追到；见 §4.4-③） | unknown |
| 能持久化（掉电保留） | **不能**（RAM，掉电即恢复；与 GX80 工具语义一致） | medium-high |

### 4.4 如果要做写通道，还差什么

| # | 缺口 | 需要什么证据 / 怎么做 | 风险 |
|---|---|---|---|
| ① | **地址视图** | `0x9b/0x9c/0x5c` 吃 service 地址（项目实测 `0x9b@0x80208000`；lfr `0x9c@0x85370020` 成功）；`0x48` 吃 link 地址（`0x0634FCD4`）。→ 先做一次 **只读** 的 `0x9b` 回读：`0x84622BAA` 与 `0x04622BAA` 各读 64 B，与官方点 `9f1c0f68…` 比对（两次都安全，只读） | 低 |
| ② | **页权限（MPU/MMU）** | 静态无法判定。用 `0x9b` 确认可读 + `0x48` 对**一个已知可写影子**（如 `0x03EB5C22`）做一次写-读回-写回 的三步闭环，再外推到 `0x0462…` | 中（写错地址可能挂死，需拔电池） |
| ③ | **验签是否从 `0x04622BAA` 取值** | 追 `0x04027A9E → 0x04027AFE/0x0402AF82 → 0x0402B82A(ECDSA)` 的指针实参，确认它每轮从 `0x04622C40` 描述符（`(64, 0x04622BAA)`）取点，而不是从 flash 重拷一份。`reports/lfr-gx9-mining.md` §7 也把这条列为"下一步" | — |
| ④ | **1.5 的 `0x34` 上界收紧**（见 §4.5） | 一次 **只读** `0x35`：`idx=0xC00D, area=0x22`。若回 2 字节 → lfr 的"用 0x34 改 policy"在 1.5 仍成立（我读错）；若回 1 字节 `0x03` → 1.5 已收紧，policy 只能走 `0x9c` | 低 |
| ⑤ | **可恢复性** | 动手前先 `0x5c` 读 1 KiB 块（`0x04622B00` 起）留底；写后同法回读校验；随时可按同样 32 次半字写还原（GX80 工具的 `--apply/--restore` 结构） | 低 |

### 4.5 与 lfr 公开研究的一处**冲突**（必须记下来）

lfr 文档：*"The fixed bank is area `0x22`. The policy is its word index `0xc00d`, which corresponds to byte offset `0x1801a` and linked RAM address `0x03f1801a`. Native `0x34`/`0x35` controls change this simulated word `0 → 1 → 0`."*

但 **1.5 的 `0x34`/`0x35` 静态代码里有一条 `idx < 0xC00` 的硬上界**（`movw r0,#0xc00; cmp r5,r0; bhs reject`），`0xC00D ≥ 0xC00` → **必然被拒**。
两种解释：
1. **1.5 收紧了上界**（1.4 可能是 `0x10000`；lfr 的 native replay 是在 1.4 上做的）；
2. 我对 `idx` 的位宽/位置读错（已逐字节复核三遍：`frame[4]|frame[5]<<8`，`add.w r0,r4,r5,lsl #1`）。

**判定方法**：一次只读 `0x35`（`idx=0xC00D, area=0x22`）。回 2 字节 = 解释 2；回 `03` = 解释 1。
在判定之前，**不要**把"0x34 能改 policy"写进任何施工方案；1.5 上要改 `0x03F1801A` 只能用 `0x9c/0x48/0x4a`。

---

## 5. 与其他机型对照（GX80 / G97 / G9）

| 项 | GX80（同代，nova 上游） | G97（HNGSeries 独立逆向） | G9 | GX9（本报告） |
|---|---|---|---|---|
| 0x9b 包格式 | `[4:8]=LE addr`，回 2 字节 | 同，回 opcode `0x36` | 无 handler 级公开资料 | 同，回 opcode `0x36` ✔ |
| 0x9c 包格式 | `[4:8]=addr, [8:10]=val`，ACK `0800ff01…` | 同，ACK `0800ff01…` | — | 同，ACK 由 `0x053FA648` 发 ✔ |
| 0x9c 是否任意地址 | 客户端不加范围（`--allow-any` 才能越界）；工具按窗口自限 | 文档未给范围检查 | — | **handler 内零检查**（比 GX80 客户端假设更宽） |
| 0x48 写模式 | 未见文档 | 未见文档 | — | **存在**（frame[4]），本报告首次给出 |
| 0x70 + `0x40000000` | 未见 | 实测冻结，与 GX9 同 | — | `0x70` = 读 `0x40000000+2*idx`；冻结与 flash 窗口基址吻合 |
| program 在 RAM | `service = 0x80000000 + link`，pubkey 在 program 镜像内 | "Program image lives at `0x83e80000..0x847f0000`" | — | `0x03E80000..0x047F0000`，service 别名 `0x83E80000` |
| 改公钥的现成实现 | **有**：32 次 0x9c 半字写 + 断电恢复 | 无 | — | 本报告给出可复用的地址与步骤 |
| dispatcher 结构 | 未在本轮验证 | 有 dispatcher，但更脆（~9–46 次读就挂） | — | 两段 tbb + cmp 链，51 目标 |

**G9**：`info/g9/` 只有架构与工具（`g9_ram_tool.c` 等），**没有 handler 级地址/行为资料**，因此本轮**不能**对 G9 做同类对照——标记"未对照"，不猜。
（`reports/g9-crosswalk.md` 也只做了 program 段的字节级 crosswalk，没有 USB handler。）

**能在公开研究上站住的结论**：GX9 与 GX80/G97 的 `0x9b/0x9c` **语义与帧格式完全一致**；
且 4 个对外可见的回复 opcode 里 3 个恰好是"命令+1"（`0x48→0x49`、`0x3a→0x3b`、`0x8e→0x8f`），
`0x9b` 例外地复用 `0x36`（与 `0x35` 同一个"两字节读"回复码，lfr/G97 文档都记的是 `0x36`）——
这三条互相独立地印证了本报告的逐指令解读。

---

## 6. 对本项目现有工具/流程的影响

1. **`port/gx9/usb_read.py`**
   - `0x9c`/`0x70`/`0x40000000` 按名字拒绝：正确且必要（`0x9c` 零前置条件）。
   - `0x48` 作为读 opcode 放行时，**必须**要求 `frame[4]==0`；否则它就是写（本报告 §3.5 的 `cbz r4, read_path` 是硬证据）。
   - `0x35`/`0x38` 的 area 语义与 lfr 一致；`0x38@0x20` 会被容量 0 拒绝（回 `03`），与我们实测一致。
2. **红线解释更硬了**：`0x40000000` 是 NOR flash 窗口基址（固件自己的驱动把合法读源限制在 `[0x40000000,0x470C0000)`），`0x70` 的算法恰好是 `0x40000000+2*idx`。这不是"玄学地址"，是 flash 控制器/CFI 区。
3. **`0x34` 上界**：1.5 的 6 KiB 窗口会挡住 policy 半字（`0xC00D`）。任何"用 0x34 改 policy"的方案在 1.5 上都需要先做 §4.5 的只读判定。
4. **写公钥的施工面**：如果将来要做，模板已经有了（GX80 的 `--apply/--restore`）；GX9 只需换 O(地址/描述符) 与地址视图。**本轮不动手**（铁律：只读分析，不发写命令）。

---

## 7. 复现

全部结论可用 capstone（本机 5.0.7）+ 明文镜像复算，不需要 Ghidra：

```python
# 1) 基础：文件偏移 = runtime - 0x053B0000
d = open('out/gx9_dec/09_postboot5.bin','rb').read()
assert len(d) == 0x1C0000
for a in (0x053FBD16,0x053FBAF4,0x053FB9B6,0x053FBA3E,0x053FA8D0,
          0x053FAA50,0x053FA9E4,0x053FB4E0,0x053FB4AE):
    o = a - 0x053B0000
    print(hex(a), hex(o), d[o:o+4].hex())   # 0x34/35/38/3a/48 应是 push/push.w 字节

# 2) tbb 解码（本 dispatcher 的 tbb 落在 2 mod 4，不能 Align4）
tbb1 = [d[0x4BD2A+i] for i in range(0x5F)]      # 表基址 = tbb 指令地址+4
tgt  = lambda base, e: base + 2*e
print(hex(tgt(0x53FBD2A, tbb1[0x34])))          # 0x53fbe42 -> b 0x053fbaf4
# 0x9b / 0x9c 不在 tbb 里，走立即数比较链：
#   0x53fbde2  cmp r1,#0x9b ; beq 0x53fbe78 -> b.w 0x053fb4e0
#   0x53fbdf2  cmp r1,#0x9c ; beq 0x53fbe7c -> b.w 0x053fb4ae

# 3) 0x9c 的写点（无任何前置 cmp）
#   0x053FB4AE..0x053FB4DC 只有 20 条指令，最后一条是 b.w 0x053FA648
```

其它单点复核：

```bash
# flash 窗口（program 0x041FFECE 的入口守卫）
python - <<'PY'
import struct
p=open('out/gx9_dec/03_program.bin','rb').read()
B=0x03E80000
print(hex(struct.unpack('<I',p[0x04200130-B:0x04200134-B])[0]))  # 0x070c0000
print(hex(struct.unpack('<I',p[0x04200134-B:0x04200138-B])[0]))  # 0x470c0000
PY

# 公钥点
python - <<'PY'
import hashlib
p=open('out/gx9_dec/03_program.bin','rb').read()
o=0x04622BAA-0x03E80000
print(p[0x04622C40-0x03E80000:][:8].hex())          # 40 00 00 00 aa 2b 62 04
print(hashlib.sha256(p[o:o+64]).hexdigest())         # 9f1c0f68…
PY
```

---

## 8. 附录

### 附录 A：dispatcher 全部 opcode → 目标（51 个不同目标；`*` = 8 个 handler）

| 目标（runtime） | opcode 数 | opcode |
|---|---:|---|
| `0x053FA660`（unknown → 回 1B `0x03`） | 50 | `0x03-0x05,0x07,0x09-0x0F,0x11-0x14,0x16-0x1E,0x20-0x27,0x29,0x36,0x3B-0x3C,0x3F,0x43,0x49,0x4E-0x52,0x59,0x5D,0x6F,0x74,0x79-0x7A` |
| `0x053FA66C`（通用转发/USBMNT 队列） | 38 | `0x02,0x1F,0x2A,0x2C-0x2D,0x30-0x33,0x37,0x39,0x40-0x42,0x44-0x45,0x4C-0x4D,0x53-0x58,0x61-0x65,0x6A,0x7B,0x7F,0x83,0x8B,0x95,0xA0-0xA1,0xA9` |
| `0x053FBEEC`（`bx lr`，不回包） | 10 | `0x00-0x01,0x3D,0x5B,0x67,0x69,0x6B-0x6E` |
| **`0x053FBAF4`（0x34）*** | 1 | `0x34` |
| **`0x053FB9B6`（0x35）*** | 1 | `0x35` |
| **`0x053FBA3E`（0x38）*** | 1 | `0x38` |
| **`0x053FA8D0`（0x3a）*** | 1 | `0x3A` |
| **`0x053FAA50`（0x48）*** | 1 | `0x48` |
| **`0x053FA9E4`（0x4a）*** | 1 | `0x4A` |
| **`0x053FB4E0`（0x9b）*** | 1 | `0x9B` |
| **`0x053FB4AE`（0x9c）*** | 1 | `0x9C` |
| `0x053FB2F2` | 1 | `0x5C`（1 KiB 块读，lfr/项目都实测过） |
| `0x053FB5BC` | 1 | `0x70`（**读 `0x40000000+2*idx`**；冻结源） |
| `0x053FB644` `0x053FB63A` `0x053FB606` | 3 | `0x71` `0x72` `0x73`（`0x03EAB822` / `0x03EB5C22` 状态位） |
| `0x053FB56A` `0x053FB532` `0x053FB4A4` `0x053FB438` | 4 | `0x75` `0x76` `0x77` `0x78` |
| `0x053FAF7E` | 1 | `0x8E`（两次 flash 读 + 比较，回 `0x8F`） |
| `0x053FB214` `0x053FB12C` | 2 | `0x94` `0x96` |
| `0x053FB3C0` `0x053FB3E8` | 2 | `0x80` `0x92` |
| `0x053FB030` | 1 | `0x15` |
| `0x053FB06E` | 1 | `0xB4` |
| `0x053FB0CC` `0x053FB0DC` `0x053FB0EC` | 3 | `0x7E` `0x7D` `0x7C` |
| `0x053FB10C` | 1 | `0x08` |
| `0x053FB67C` | 1 | `0x5E` |
| `0x053FB6A6` `0x053FB6C8` | 2 | `0x2F` `0x2E` |
| `0x053FB6FE` | 2 | `0x66` `0x68` |
| `0x053FB76C` `0x053FB79E` `0x053FB7F6` | 3 | `0x5A` `0x47` `0x46` |
| `0x053FBB80` `0x053FBC24` `0x053FBCC8` `0x053FBCD2` | 4 | `0x2B` `0x28` `0x10` `0x06` |
| `0x053FBE48` | 1 | `0x3E`（先读 `[0x53F...]` 再选 `0x053FB906` 或 `0x053FB844`） |
| `0x053FACD6` `0x053FAF2C` `0x053FABE8` | 3 | `0xB0,0xB2` / `0xC0,0xC2` / `0xA2` |
| `0x053FAB84` `0x053FAB9E` `0x053FABB8` `0x053FABD2` `0x053FAB00` | 5 | `0xD3` `0xD2` `0xD1` `0xD0` `0x4B` |
| 未列（`0x5F-0x60,0x81-0x82,0x84-0x8A,0x8C-0x8D,0x8F-0x91,0x93,0x97-0x9A,0x9D-0x9F,0xA3-0xA8,0xAA-0xAF,0xB1,0xB3,0xB5-0xBF,0xC1,0xC3-0xCF,0xD4-0xFF`） | — | → default `0x053FA660` |

（`0x053FA66C` 的 38 个 opcode 里有 8 个经 `0x053FBEE8` 的 `b.w` 中转，resolve 后同一目标。）

### 附录 B：未定位 / 未证清单（不猜）

| # | 事项 | 状态 | 需要什么 |
|---|---|---|---|
| B1 | `0x48`/`0x4a` 的 `frame[4]` 到底是"写使能"还是"方向" | **已按代码定**（`cbz r4` 分支跳过写），但字段命名仍是解读 | 一次只读 `0x48`（`frame[4]=0`）与一次带恢复的写实验 |
| B2 | 服务标志 `[0x089B86D0][0]` 的语义 | 只知"非 0 时 0x48/0x4a/0x9b 拒绝、0x9c 不管" | 真机观察该字节在什么状态为 1（boot/升级/忙） |
| B3 | `0x053FA58C` 里 `r1` 类号与"回复 opcode"的完整映射 | 已证 `0x36/0x49/0x3b/0x8f` 四个（来自 handler 传参），其余类未逐类证 | 逐个类号反汇编 |
| B4 | 帧副本缓冲 `0x08AA7C08` 的真实容量 | 推断 ~`0x5E8`（下一已知数据 `0x08AA81F0`） | 真机/内存图 |
| B5 | `0x04622BAA` 的页权限（MPU/MMU） | **未证** | `0x9b` 读回 + 已知影子的写-读闭环 |
| B6 | ECDSA verifier 是否每次从 `0x04622BAA` 取点 | **未证**（描述符 `0x04622C40` 存在，消费点没追） | 追 `0x04027A9E→0x0402AFD2→0x0402B82A` 的实参 |
| B7 | 1.5 的 `0x34` 是否真的把上界收到 `0xC00`（与 lfr 1.4 冲突） | **未证** | 一次只读 `0x35`（idx=`0xC00D`, area=0x22） |
| B8 | G9 的同类 handler 地址/行为 | **无资料** | 拿到 G9 明文 postboot5 才能对照 |
| B9 | `0x193D6800`（0x38 的 bank 缓冲）归属 | 只知道是服务缓冲 | 追分配者 |
| B10 | 本报告所有地址的 Ghidra 表项 | **均无**（postboot5 不在现有 Ghidra 工程里） | 建 postboot5 的 Ghidra 工程后复核函数边界 |

### 附录 C：与本任务相关的既有产物（避免重复劳动）

- `out/lfr_anchors.tsv:90-97`：dispatcher + 8 handler 的 1.5 地址（本报告逐条复核通过）
- `reports/info-scout.md` §lfr 锚点：10 个 1.4 地址的"是否标准 Thumb 序言"表
- `reports/lfr-gx9-mining.md` §6 第 5 条：同一组地址的 verified 记录
- `info/lfr/gx9-usb-native-protocol.md`：行为层（哪些 opcode 读/写、area/容量、0x48/0x4a 的写路径）——本报告补的是**指令级证据**与**范围检查的有无**
- `info/lfr/gx9-memory-reads.md`：`0x9c` 在 `0x85370020` 的真机写成功记录（本报告据此定位"service 视图"）
- `port/gx9/usb_read.py`：现有只读工具（6 个只读 opcode；0x48 的写选择子问题见 T84）
