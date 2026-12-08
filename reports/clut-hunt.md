# GX9 OSD 调色板（CLUT）猎杀报告

> 2026-12-06 · 角色：OSD 调色板猎手 · 只读输入：`out/gx9_dec/`、`out/ramdump/GX9RAM_full.BIN`、`out/ghidra/gx9/`
> 写出：`port/gx9/payload_recolor.c`、`port/gx9/test_recolor.py`、`out/GX9LDR_RECOLOR.BIN`、本文件。
> `repo/`、`build/gx9/tree`、台账、`CURRENT.md` 均未改。

---

## 0. 一句话结论

**外部情报（Venus Engine IV：`program+0xF600` / `eep_fix+0x4600` / 复制到 `0x7790B000` / 每项 16 位 `(Y<<8)|(Cb4<<4)|Cr4`）在 GX9 上整体不成立**：
`program+0xF600` 是 256×`FF`，`eep_fix+0x4600` 是 256×`00`，整个 9.9 MiB 的 program 里没有 `0x7790B000` 这个字面量，也没有任何 256 项的 16 位 YCbCr 结构。

**GX9 的 OSD/UI 调色板是 32 位 ARGB8888 表**，固件在开机时把它展开成渲染器的 **live palette**：

| 角色 | 地址（GX9 运行时） | 内容 |
|---|---|---|
| 源表 | `0x0467B88C` | 368 × `0xAARRGGBB`（描述符 `0x0467BE4C = {0, 0x0467B88C, 0x170, 0}`） |
| 展开器 | `0x041F89E8` | `for i in 0..255`：读源表，写 8 字节记录 |
| 记录格式 | — | `+0..+3 = 0`，`+4 = (A+3)>>2`（0..0x40，6 位无符号），`+5 = R`，`+6 = G`，`+7 = B` |
| live 表 | `0x06291CEC` | 256 × 8 B = `0x800`，止于 `0x062924EC` |
| 对象 | `0x062924EC` | 结构体；`+0x10` 回指 `0x06291CEC` |

两条**互相独立**的证据（详见 §2）：

1. **静态**：展开器代码的常量池就是 `0x0467B88C` / `0x06291CEC` / `0x062924EC`，循环长度 `0x100`，`dest = 0x062924EC - 0x800`；
2. **运行**：真机 RAM dump 的块 `0x0621A400` 在 `0x06291CEC` 处保存了 **256/256 条**与"源表前 256 项展开结果"逐字节相同的记录，且 `0x062924EC+0x10 = 0x06291CEC`。

载荷 [payload_recolor.c](nova-gx9/port/gx9/payload_recolor.c) 就是改这张 live 表（索引 1/2/3 → 红/绿/蓝），白名单 + 越界即返回，只写 RAM，日志写 `a:\GX9CLUT.LOG`，断电即回滚。离线 69/69 断言通过（[test_recolor.py](nova-gx9/port/gx9/test_recolor.py)）。

---

## 1. 外部情报逐条核对（GX9 V1.5 实测）

情报原文（`reports/scout-global.md` §1.4 / §5 借鉴 3）：iampaulc 的 "Hardware OSD CLUT Palette (`eep_fix` Mirror & Signed YCbCr)"，TZ6 实测。

| # | 情报断言 | GX9 实测 | 判定 |
|---|---|---|---|
| 1 | OSD CLUT 在 `program + 0xF600` | `out/gx9_dec/03_program.bin[0xF600:0xF700]` = **256 个 `FF`**（唯一字节值 `{255}`） | ❌ 不成立（是擦除填充） |
| 2 | 镜像在 `06_eep_fix.bin + 0x4600` | `out/gx9_dec/14_eep_fix.bin[0x4600:0x4700]` = **256 个 `00`**；整段 131072 B 只有 27916 B（21.3%）非零，是稀疏校准区 | ❌ 不成立 |
| 3 | 开机复制到 `0x7790B000..0x7790FFFF` | 全 program 中 `0x77900000..0x77910000` 的 32 位字**只有 1 个**：`0x4368F44` 处 `0x77900000`（某个设备基址条目）；**没有 `0x7790B000`**，也搜不到字节串 `00 b0 90 77` | ❌ 不成立 |
| 4 | 每项 16 位，`(Y<<8)|(Cb4<<4)|Cr4`，Cb4/Cr4 为 4 位有符号 | GX9 实际是 **32 位 `0xAARRGGBB`**，渲染器再展开成 8 字节记录（§2） | ❌ 格式不同 |
| 5 | 改调色板必须两边一起改（源 + 镜像） | GX9 只有**一处**源表，运行期由展开器生成 live 表；不存在 eep_fix 镜像 | ❌ 结构不同 |

**结论**：这条情报是别的机型（Venus Engine IV / TZ6）的经验，**地址、格式、镜像机制都不能迁移到 GX9**。本报告后续所有结论只建立在 GX9 自己的静态代码 + 真机 dump 上。

---

## 2. GX9 实际的调色板与证据链

### 2.1 源表（静态证据之一：描述符 + 内容）

```
GX9 运行时地址        0x0467B88C
program 文件偏移      0x7FB88C   （基址 0x03E80000，见 reports/table-match.md、gx9-mapping-status.md）
条目                  368 × u32 LE 0xAARRGGBB（描述符 count = 0x170）
描述符 0x0467BE4C     { 0x00000000, 0x0467B88C, 0x00000170, 0x00000000 }
```

前 8 条（`out/gx9_dec/03_program.bin` 0x7FB88C 起，已复核）：

```
idx0 0x00000000  透明黑
idx1 0xFF010101  近黑
idx2 0xFFFFFFFF  白
idx3 0xFFCE2D25  暗红
idx4 0xFFA0A0A0  中灰
idx5 0xFFE3E404  黄绿
idx6 0xFFFFB316  橙（UI 强调色）
idx7 0xFF1CD718  绿
```

这是一张 **UI 主题色表**（黑/白/灰 + 品牌强调色），不是照片 LUT：GX80 同位置 `0x6B40A8` 303 条，前 303 条在 GX9 只差 9 条（`reports/lvm-4k.md` §6），NOVA 的 `theme2.c` 也是按 `PAL_SRC + 4*idx` 使用它。

### 2.2 展开器（静态证据之二：代码常量池）

`out/gx9_dec/03_program.bin` 偏移 `0x3789E8`（GX9 运行时 `0x041F89E8`，Ghidra 归在 `FUN_041f8990` 内）反汇编：

```asm
041f89e8  push {r4,r5,r6,r7,lr}
041f89f4  ldr  r4, [pc, #0x50]      ; r4 = 0x062924EC   （对象/结构体）
041f89f8  ldr  r1, [pc, #0x48]      ; r1 = 0x0467B88C   （源表）
041f89fa  movw r3, #0x100           ; 256 项
041f8a0e  sub.w r0, r4, #0x800      ; r0 = 0x06291CEC   （live 表）
041f8a12  str  r5, [r0]             ; +0..+3 = 0
041f8a16  ldr  r7, [r1]             ; AARRGGBB
041f8a18  add.w r7, r6, r7, lsr #24 ; 3 + (A)
041f8a1c  lsrs r7, r7, #2           ; A6 = (A+3)>>2  （0..0x40）
041f8a1e  strb r7, [r0, #4]         ; +4 = A6
041f8a20  ldr  r7, [r1]             ; 重新取 AARRGGBB
041f8a22  lsrs r7, r7, #0x10        ; r7 = (AARRGGBB >> 16) = 0xAA_RR
041f8a24  strb r7, [r0, #5]         ; +5 = R
041f8a26  ldrh r7, [r1]             ; r7 = 低 16 位 = GG_BB
041f8a28  lsrs r7, r7, #8           ; +6 = G
041f8a2c  ldrb r7, [r1], #4         ; +7 = B，r1 += 4
041f8a32  adds r0, #8               ; 下一条记录（8 字节）
041f8a34  cmp  r2, r3  / blt        ; i < 0x100
041f8a38  ldr  r0, [pc, #0x10]      ; 0x06291CEC
041f8a3a  str  r0, [r4, #0x10]      ; object+0x10 = live 指针
041f8a40  ldr  r0, [pc, #0]         ; getter：返回 0x0467B88C
```

常量池逐字（`program` 0x378A44 起）：

```
0x378A44  8c b8 67 04   -> 0x0467B88C  (源表)
0x378A48  ec 24 29 06   -> 0x062924EC  (对象)
0x378A4C  ec 1c 29 06   -> 0x06291CEC  (live 表)
```

注：`(A+3)>>2` 对 A=0xFF 得到 **0x40**，即 6 位无符号 0..64（不是 0..63）。这一点被 dump 直接证实（不透明条目第 5 字节是 `40`），也是本载荷第一版编译时踩到的坑（见 §7）。

**这正是方法 2 要找的"长度 0x100 的复制循环"**：`ldr [r1], / str [r0],` 配对，循环 `0x100` 次，目标地址由 `r4 - 0x800` 给出；GX9 的真实目标地址是 **`0x06291CEC`**，不是情报里的 `0x7790B000`。

### 2.3 真机 RAM dump（独立证据之二：运行期副本）

`out/ramdump/GX9RAM_full.BIN` 的格式是 16 B 全局头 + 20 × `{addr,len,data}`（`port/gx9/payload_ramdump2.c`）。块 `0x0621A400`（len `0x78800`）的数据起点在文件 `0x6A8490`，因此：

```
live 表 0x06291CEC  -> dump 文件偏移 0x71FD7C
对象     0x062924EC  -> dump 文件偏移 0x72057C（+0x10 处是 0x06291CEC）
```

复核脚本（只读）：

```python
import struct
d = open('out/ramdump/GX9RAM_full.BIN','rb').read()
p = open('out/gx9_dec/03_program.bin','rb').read()

# 16 B 全局头 + 每块 8 B 头；找出块 0x0621A400 的数据起点
off, base = 16, None
for _ in range(struct.unpack_from('<I', d, 8)[0]):
    a, n = struct.unpack_from('<II', d, off); off += 8
    if a == 0x0621A400: base = off
    off += n
K = 0x0621A400 - base          # addr = file + K   (K = 0x5B71F70)

# 源表前 256 项 -> 固件记录的展开形式
src = [struct.unpack_from('<I', p, 0x7FB88C + 4*i)[0] for i in range(256)]
exp = b''.join(struct.pack('<II', 0,
      ((v >> 24) + 3) >> 2 | ((v >> 16) & 255) << 8
      | ((v >> 8) & 255) << 16 | (v & 255) << 24) for v in src)

print(d[0x06291CEC - K : 0x06291CEC - K + 2048] == exp)             # True
print(hex(struct.unpack_from('<I', d, 0x062924EC - K + 0x10)[0]))    # 0x6291cec
```

结果：

* **256/256 条记录逐字节相同**（不是抽样，是全表）；
* `0x062924EC + 0x10 == 0x06291CEC`；
* 该 dump 是**同一个 loader 钩子**在开机时写出的（`payload_ramdump2.c` 由 `a:\GX9LDR.BIN` 执行）→ 说明**载荷运行的时候 live 表已经建好了**。

### 2.4 为什么可以断定它是 OSD 用的调色板

* 表内容是 UI 主题色（黑/白/灰/品牌色），不是图像处理 LUT；描述符 `{0, ptr, count, 0}` 是固件的"颜色表"对象；
* 展开器把 ARGB 转成 **渲染器记录格式**（6 位 alpha + RGB 的 8 字节项）并挂在 `0x062924EC` 对象上，`+0x10` 是渲染器拿表的入口；
* 同一套表在 GX80 上被 NOVA 的 `theme2.c` 当作 `PAL_SRC` 使用（`PAL_THEME` 13 个索引），且 GX9 只差 9 条 → 这是固件原生 UI/OSD 的主题色表，不是 NOVA 自造。

**未闭合的一点**（诚实记录）：渲染器是**每帧从内存读** live 表，还是**开机一次性上传到显示控制器**，静态证据不能区分。两种情况下本载荷的处理不同，§6 给出可证伪判据。

---

## 3. 16 位 YCbCr CLUT 的结构搜索（阴性结果）

按任务给的方法，在 `03_program.bin`、`14_eep_fix.bin`、`17_osdover.bin`、`18_osddata.bin` 与 `GX9RAM_full.BIN` 里扫：

* 判据：N ∈ {256, 64, 32, 16} 个连续 16 位项（LE 与 BE 都试），高位（Y）非递减 ≥95%，
  低字节两个 4 位有符号色度 `|Cb4|,|Cr4| ≤ 2` 的项 ≥90%，且 Y 去重数 ≥0.7N。

| 文件 | N=256 | N=64 | N=32 | N=16 |
|---|---:|---:|---:|---:|
| `03_program.bin` | **0** | 80 | 100 | 192 |
| `14_eep_fix.bin` | **0** | **0** | **0** | **0** |
| `17_osdover.bin` | **0** | **0** | **0** | **0** |
| `18_osddata.bin` | **0** | **0** | **0** | **0** |
| `GX9RAM_full.BIN`（20 块） | **0** | **0** | **0** | **0** |

* **256 项：全零命中**——情报描述的"256 项、Y 单调、低 4 位小"的表在 GX9 上不存在；
* program 里 64/32/16 的命中是**电平/索引斜坡**：低字节恒 0、步长恒定（例：`0x0472C02C` 起是 `0x0000, 0x0100, 0x0200 … 0x0A00, 0x1000 …`，被 `0x04318EDC` 处的字面量引用），它们是"级别表"不是颜色表（无彩色、无描述符、无 palette 消费者）；
* eep_fix / osdover / osddata / RAM dump：**一条都没有**。

所以：**没有两条证据支持任何一个 16 位 YCbCr CLUT 是 OSD 调色板**。按铁律，不采、不猜，写"未找到"，并给出实际存在的 32 位表。

---

## 4. 载荷设计（`payload_recolor.c`）

### 4.1 写什么

只写 **live 表** `0x06291CEC` 的三个白名单记录（源表 `0x0467B88C` 一个字节都不写）：

| idx | 原色（源 ARGB） | 原记录（live `+4`） | 新色 | 新记录 |
|---:|---|---|---|---|
| 1 | `0xFF010101` 近黑 | `0x01010140` | 纯红 `0xFFFF0000` | `0x0000FF40` |
| 2 | `0xFFFFFFFF` 白 | `0xFFFFFF40` | 纯绿 `0xFF00FF00` | `0x00FF0040` |
| 3 | `0xFFCE2D25` 暗红 | `0x252DCE40` | 纯蓝 `0xFF0000FF` | `0xFF000040` |

每条记录两次 32 位写：`+0 := 0`（保持保留字），`+4 := A6|R<<8|G<<16|B<<24`（A6 固定 `0x40`）。

**为什么不写源表**：源表在 program 镜像里（`0x0467B88C = 0x03E80000 + 0x7FB88C`）。镜像确实是 DRAM 常驻（dump 在 `0x03E80100` 处能读到 program 的第 `0x100` 字节），但**该页是否可写没有实测证据**——只有一条证据，按铁律不写。写只读页会触发 data abort，风险不可接受。live 表则有两层证据（代码常量 + 真机 dump），且位于已被 dump 覆盖的普通 RAM 块内。

### 4.2 守护（任何一条不符 → 零写入 + REJECT）

| fail 位 | 条件 |
|---|---|
| `0x01` | idx 1 记录不符（`+0..+3` 非 0 或 `+4 ≠ 0x01010140`） |
| `0x02` | idx 2 记录不符（`+4 ≠ 0xFFFFFF40`） |
| `0x04` | idx 3 记录不符（`+4 ≠ 0x252DCE40`） |
| `0x08` | 对象 `0x062924EC+0x10 ≠ 0x06291CEC`（live 还没建/被别的状态改过） |
| `0x10` | 写后回读不等于新值 |
| 打不开日志 | 直接返回，不写任何内存 |

白名单：`allowed_idx()` 只认 `{1,2,3}`；`live_addr()` 再检查 `idx < 256`、地址落在 `[0x06291CEC, 0x062924EC)`、4 字节对齐、无回绕——否则返回 0，调用点视为失败。

### 4.3 日志（`a:\GX9CLUT.LOG`，离线实测输出）

```
GX9 OSD CLUT recolor v1 (RAM only)
LIVE 06291cec..062924ec n=100 stride=08
STRUCT 062924ec ptr=06291cec
PRE idx=001 live=00000000 rec=01010140
PRE idx=002 live=00000000 rec=ffffff40
PRE idx=003 live=00000000 rec=252dce40
WRITE idx=001 01010140->0000ff40
WRITE idx=002 ffffff40->00ff0040
WRITE idx=003 252dce40->ff000040
RESULT OK 03/03 fail=00000000
```

---

## 5. 构建、上机、回滚

### 5.1 构建（可复现，工具链 `tools/llvm`）

```bash
cd nova-gx9 && . tools/env.sh
cat > "$TEMP/recolor.ld" <<'EOF'
SECTIONS {
  . = 0x00A13000;  .hdr : { *(.hdr) }
  . = 0x00A13008;  .text : { *(.text*) } .rodata : { *(.rodata*) } .data : { *(.data*) }
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes*) *(.comment*) *(.bss*) *(.note*) }
}
EOF
clang --target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft \
      -O1 -fno-inline -ffreestanding -fno-builtin -nostdlib -fno-pic -mno-unaligned-access \
      -c port/gx9/payload_recolor.c -o "$TEMP/recolor.o"
ld.lld -T "$TEMP/recolor.ld" --entry=entry "$TEMP/recolor.o" -o "$TEMP/recolor.elf"
llvm-objcopy -O binary "$TEMP/recolor.elf" out/GX9LDR_RECOLOR.BIN
```

产物 [GX9LDR_RECOLOR.BIN](nova-gx9/out/GX9LDR_RECOLOR.BIN)：**1328 B**，前 8 字节 `47 58 4c 44 00 00 00 00`（`GXLD`+4×0），`entry` 在 `0x00A13008`（Thumb）。

### 5.2 上机

1. 把 `out/GX9LDR_RECOLOR.BIN` 复制到 SD 卡**根目录**，改名 **`GX9LDR.BIN`**（全大写，FAT32）；
2. 卡插回相机，正常开机（沿用已装好的 loader 钩子，不刷机）；
3. 开机完成后拔卡插电脑，确认根目录出现 **`GX9CLUT.LOG`**，最后一行应为 `RESULT OK 03/03 fail=00000000`；
4. 看屏幕（§6）。

### 5.3 回滚

* **断电即回滚**：载荷只改 RAM，重启后固件重新展开源表，live 表恢复原色；
* 想彻底停用：删除卡上的 `GX9LDR.BIN`（或改名），loader 找不到载荷就正常开机；
* 不触碰闪存，不需要回退包。

---

## 6. 真机预期现象与证伪判据

**预期（假设 live 表被渲染器持续读取）**：

* 原生 OSD/菜单里使用 **idx 1（近黑）** 的元素 → **红**；
* 使用 **idx 2（白）** 的文字/图标 → **绿**；
* 使用 **idx 3（暗红）** 的强调项 → **蓝**；
* 具体哪个控件用哪个索引没有静态绑定证据，所以现象可能是"部分菜单项/文字/图标变色"，也可能是整片。

**证伪判据（很重要）**：

| 观察 | 含义 | 下一步（不在本轮） |
|---|---|---|
| 菜单/OSD 出现红/绿/蓝 | live 表就是上屏调色板，第一枪打中 | 可继续做"逐索引映射表" |
| 日志 `RESULT OK` 但屏幕无变化 | live 表只被一次性上传到硬件，或渲染器不读它 | 需要证明源表页可写后改 `0x0467B88C`；或找显示控制器的 palette 上传点 |
| 日志 `RESULT REJECT fail=00000007` | 载荷运行时 live 表还没建（启动顺序与 dump 那次不同） | 时序问题：把钩子挪到显示初始化之后，或先写源表 |
| 日志 `REJECT fail=00000008` | 对象指针不符（固件版本/状态不同） | 重新取址，不猜 |

---

## 7. 离线验证（`test_recolor.py`）

不是 Python 重写逻辑，而是 **unicorn 直接执行 `out/GX9LDR_RECOLOR.BIN`**，把 20 个 dump 块灌进模拟内存，stub `fs_open/write/close`（记录写出的日志），`r0 = loader_status`，从 `0x00A13008|1` 跑。`python port/gx9/test_recolor.py` → **OK: 69/69 assertions passed**，覆盖：

1. **证据仍然成立**：源表 idx0..3 的 stock 值、描述符 `{0,0x0467B88C,0x170,0}`、dump 中 live 表 256/256 等于展开、对象 `+0x10` 指针、program 的 ARM 头；
2. **载荷常量与 C 源码一致**（从 `payload_recolor.c` 解析 `#define` 与 `TARGETS` 表，防止二进制/测试漂移）；
3. **happy path**：只有 idx 1/2/3 记录的 `+5..+7` 变化（`+4` alpha 本来就是 `0x40`，不变），其余 20 块**逐字节不变**；新记录等于 `{0, 0x40, R, G, B}`；
4. **日志**：头、live 窗口、对象指针、三条 PRE、三条 WRITE（原值→新值）、`RESULT OK 03/03`；
5. **拒绝路径**（零写入 + 正确 fail 位）：对象指针被改、保留字非 0、pre 值被改、live 表全 0（还没建）、打不开日志；
6. **白名单模型**：idx `-1/0/4/5/255/256/0x7FFFFFFF/0xFFFFFFFF` 全部拒绝；地址窗口边界（基址、基址前 8 B、跨尾、恰好等于 END）全部拒绝；
7. **二进制卫生**：`GXLD` 头、≤1 MiB、代码在 +8、除 `fs_*` 外**没有**任何固件代码地址被调用；除 `LIVE_BASE` 外**没有**任何 RAM 数据地址被 `movw/movt` 常量引用。

> 工具链坑（已记录）：第一版 `expand_src()` 里写了 `a6 & 0x3F`，clang 把它优化成 `ubfx #2,#6`，把不透明的 `0x40` 截成 0 → 三条记录全部 pre-check 失败（`REJECT fail=00000007`）。改成不掩码后通过。**`(A+3)>>2` 的值域是 0..0x40，不是 0..0x3F。**

---

## 8. 未闭合项与风险（按台账规则需登记）

| # | 项 | 为什么没闭合 | 影响 |
|---|---|---|---|
| 1 | live 表是"每帧读"还是"开机上传一次" | 静态只能看到展开器和对象，没有找到渲染器的读取点（`0x06291CEC` 只作为展开器字面量出现；对象指针在 RAM 里也只在 `0x062924EC+0x10` 出现一次） | 决定 §6 的现象，是本轮实验要回答的核心问题 |
| 2 | 源表页 `0x0467B88C` 是否可写 | 镜像确为 DRAM 常驻，但没有实测写读回 | 若需要"持久到重展开"的改色，必须先证明可写再改；本轮按铁律不写 |
| 3 | idx 1/2/3 具体对应哪些 OSD 控件 | 没有"索引→控件"的绑定证据 | 只影响"变哪一块"，不影响"表是否正确" |
| 4 | 368 项中 256..367 是否被别的路径使用 | 展开器只处理前 256 项 | 本载荷不碰它们 |

风险控制：全部写地址在 `[0x06291CEC, 0x062924EC)` 内；任何前置不符即零写入；不调用任何非 `fs_*` 固件函数；不改闪存、不改代码。

---

## 9. 复现清单（全部只读，除构建产物）

```bash
cd nova-gx9
# 1) 情报核对
python - <<'PY'
d=open('out/gx9_dec/03_program.bin','rb').read(); e=open('out/gx9_dec/14_eep_fix.bin','rb').read()
print(set(d[0xF600:0xF700]), set(e[0x4600:0x4700]))
PY
# 2) 源表 + 描述符
python - <<'PY'
import struct
d=open('out/gx9_dec/03_program.bin','rb').read()
print([hex(x) for x in struct.unpack_from('<4I',d,0x7FBE4C)])
print([hex(x) for x in struct.unpack_from('<8I',d,0x7FB88C)])
PY
# 3) 展开器反汇编
python - <<'PY'
from capstone import *
d=open('out/gx9_dec/03_program.bin','rb').read(); md=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
for i in md.disasm(d[0x3789E8:0x378A50],0x041F89E8): print(f'{i.address:08x}: {i.mnemonic:8s} {i.op_str}')
PY
# 4) 真机 dump 的 live 表 == 源表前 256 项展开
python port/gx9/test_recolor.py -v
```

关键文件：

* 载荷：[payload_recolor.c](nova-gx9/port/gx9/payload_recolor.c) · 产物：[GX9LDR_RECOLOR.BIN](nova-gx9/out/GX9LDR_RECOLOR.BIN)
* 离线测试：[test_recolor.py](nova-gx9/port/gx9/test_recolor.py)（69 断言）
* 输入：`out/gx9_dec/03_program.bin`、`out/ramdump/GX9RAM_full.BIN`、反编译 `out/ghidra/gx9/`
