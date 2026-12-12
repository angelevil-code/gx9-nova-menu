# GX9 寄存器镜像构造点 与 硬件推送链（U9 / U10）

- 日期：2026-12-12
- 输入：`out/gx9_dec/03_program.bin`（GX9 V1.51，基址 `0x03E80000`，9,895,936 字节，全镜像线性解码 4,417,325 条指令）
- 工具：`out/lut-capture/gx9dis.py` + 本轮新增只读脚本 `out/mirror-builder/*.py`
  （`scan_mirror.py` 常量/字面量/BL 全扫；`xref.py` 调用者反查；`reach2.py` BL 闭包；
  `bw_scan.py` 尾跳全扫；`addw_scan.py` `add.w #imm` 全扫；`fn.py` 单函数反汇编）
- 约束：只读取与分析；未改 `port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、卡包。
- 证据级别：**A** = 直接反汇编可证（地址+字节）；**B** = 由 A 级事实组成的推断；**C** = 猜/待真机。

---

## 0. 一句话结论

| 问题 | 结论 |
|---|---|
| **GX9 有没有"寄存器镜像 + 槽表"？** | **有，且步长与上游完全同值**：镜像池 `0x0738D028 + n*0x210C`（8 槽，kind 0）、`0x0739D888 + n*0x210C`（164 槽，kind 1/2/3 与 ≥9）、`0x074F0438`（单张，kind 8）。段内 `sec = image + 0x14E4` 与上游同偏移。**A** |
| **有没有上游 `0xF7024` 那种"(type,index) 单点造镜像"函数？** | **没有同形的单点构造器。** `0x0405056C` 只是**查表**（`base + idx*0x210C`），不构造。GX9 把"造镜像"拆成三件事：**整镜像克隆** `0x041BA9EC`（唯一 `memcpy(..., 0x210C)`）、**单镜像清零** `0x0403EBBE`→`0x0403EAAE`（写 `image+0x14E4=0`）、**每份 section 按 record 重建** `0x041C7E80`。**A（事实）/ B（"这就是等价物"）** |
| **谁把镜像推给硬件？** | **只有显示 apply 一条链**：`0x0403E990`(apply) → `0x0403E87E`(committer) → `0x0403E828`(8 子块描述符) → `0x04040D18` → **`0x04046828`**（729 节点整字搬进 staging `0x05EEE9FC`）；同时 `0x0403E990` → `0x04040D00` → **`0x040466C4`**（写 `0x7C028000/0x7C028004` 或 `0x7C028E00/0x7C028E02`）。**A** |
| **拍照链 `0x041C7E80` 之后有没有人把新 section 推 `0x7C028xxx`？** | **静态上没有。** 拍照链 BL 闭包（`0x04051BDC` 136 函数 / `0x041D09C0` 84 函数 / `0x041C7E80` 5 函数）里 **0 个** bank 写点、**0 个** `blx reg` 间接调用、**0 条** `b.w` 指向 apply/committer；上游三个写点也各只有 1 个调用者且都在 apply 内。**A（静态否定）** |
| **把 hook 挪到镜像构造点，取景和拍照会不会自动都带 look？** | **不会（按 GX9 现有结构）。** 拍照链在构造点之后还会被 `0x041C7E80` 重建 mode/flags，且重建后整条链**没有任何推硬件边**；取景侧的 look 能上硬件，是因为显示 apply 这个**独立任务**去读 section 并推 bank。GX80 那种"写生产者 ⇒ 两条通路自然都吃到"的前提在 GX9 不成立。**B（推理链）/ 需真机排除 H4** |

---

## 1. 方法与口径

本轮做的是**只读静态分析**，四类扫描：

1. **常量扫描**：全镜像 `movw` 立即数（`0x210C / 0x14E4 / 0xB70`）、`movt`（`0x7C02 / 0x0738 / 0x0739`）、
   pc 相对字面量池（`0x7C028000/0x7C028E00/0x7C028080/0x7C028E80/0x0738D028/0x0739D888/0x05ECE76C/0x06359738`）、
   `add.w/addw #0xB70/#0x14E4/...`。
2. **BL/BLX 调用点扫描**：全镜像 123,128 条调用（含 `blx #imm`）。
3. **尾跳扫描**：全镜像 113,972 条 PC 相对分支，检查是否有 `b.w` 直跳 apply/committer/upload（只有 1 条，是已知的 apply 第二入口）。
4. **调用闭包 + 间接调用检查**：用"BL 目标 ∪ 序言地址"做函数边界，BFS 求闭包；再对闭包内每个函数统计 `blx <reg>`。
5. **ARM 态复核**：`0x041B4D0C`、`0x041B1CB4` 是 **ARM 指令集**（由 `blx #imm` 切入），Thumb 反汇编会读错；本报告按 ARM 复核过，确认是 memcpy。

> 说明：`get_image` 的两个池基址（`0x0738D028`/`0x0739D888`）在 DRAM/BSS，不在本 program 段里；本轮只能证明"代码怎么算地址"，池内容要真机 dump。

---

## 2. U9：GX9 的镜像与构造点

### 2.1 `0x210C` 常量：全镜像只有 1 处 `movw`

全镜像 `movw` 立即数 `== 0x210C` 的**只有 1 条**：

```
0x041BAA20: 42 F2 0C 12   movw r2, #0x210C        ; 唯一的"整镜像尺寸"
```

它就在 **`0x041BA9EC`** 里，紧接着被用作 `memcpy` 的第三个参数（见 §2.4）。

`0x210C` 的另一种出现方式是 `get_image` 里的 `0x843*4`（`0x843 = 0x210C/4`）：

```
0x04050584: 40 F6 43 00   movw r0, #0x843
0x04050588: 41 43         muls r1, r0, r1
0x0405058A: 27 48         ldr  r0, [pc, #0x9C]   ; -> 0x04050628 = 0x0738D028
0x0405058C: 10 E0         b    #0x040505B0
0x040505B0: 00 EB 81 00   add.w r0, r0, r1, lsl #2   ; base + n*0x843*4 = base + n*0x210C
```

即 **GX9 的镜像步长就是 `0x210C`，与上游 GX80 同值**（A）。

另有一条 `0x2104`（= `0x14E4 + 0xC20`，镜像尾）出现在显示路径：

```
0x0403EFC0: 42 F2 04 10   movw r0, #0x2104
0x0403EFC4: 04 EB 0A 01   add.w r1, r4, sl        ; sl = 0x14D0, r4 = image
0x0403EFC8: 20 44         add  r0, r4              ; r0 = image + 0x2104
0x0403EFCA: 00 F0 FA FB   bl   #0x0403F7C2         ; 处理 image+0x2104 的 8B 效果块，回写 image+0x14D0 区
```

这与"`image+0x14E4` 起 0xC20 字节是 LUT section、`image+0x2104` 是紧邻的另一块"完全吻合（A）。

### 2.2 槽表：三组静态池，同一 `0x210C` 步长

`0x0405056C` 是 `(kind, index) → image*` 的分发器（28 个 BL 调用者，本报告不复述旧结论，只补全表结构）：

```
0x0405056C: 09 28         cmp  r0, #9
0x0405056E: 18 D2         bhs  #0x040505A2          ; kind >= 9 -> 164 槽池
0x04050570: DF E8 00 F0   tbb  [pc, r0]            ; 9 项跳转表（表在 0x04050574）
```

跳转表逐项解出（A）：

| kind | 代码 | 池基址 | 槽数/钳位 | 证据 |
|---|---|---|---|---|
| `0` | `0x0405057E` | **`0x0738D028`** | 8（`cmp r1,#8; blo; movs r1,#0`） | `0x0405057E: 08 29 00 D3 00 21`；字面量 `0x04050628 = 0x0738D028` |
| `1,2,3` | `0x040505A2` | **`0x0739D888`** | 164（`cmp r1,#0xA4; blo; movs r1,#0`） | `0x040505A2: A4 29 00 D3 00 21`；字面量 `0x04050630 = 0x0739D888` |
| `4,5,6,7` | `0x0405058E/92/96/9A` | 跳到 `0x0405B126 / 0x04269A6E / 0x0426A7EC / 0x0426A340` | — | 不是本 program 的 image 池 |
| `8` | `0x0405059E` | **`0x074F0438`** | 1 | 字面量 `0x0405062C = 0x074F0438` |
| `>=9`（含 AVIO 通道 0x22/0x23） | `0x040505A2` | `0x0739D888` | 164 | 同上 |

**结论**：GX9 的"镜像槽表"是**三组静态数组**，不是运行时分配；`0x0405056C` 只做
`base + clamp(index)*0x210C`，**不写任何字段**（A）。

### 2.3 `0x14E4` / `0xB70` 的命中点（含一处重要澄清）

全镜像 `movw == 0x14E4` 共 **5 处**：

| 地址 | 字节 | 上下文 | 归属 |
|---|---|---|---|
| `0x0403EB42` | `41 F2 E4 42` `movw r2,#0x14E4` | `str r0,[r1,r2]`（r0=0），前面 `0x0403EB1E: A1 F2 C4 71 subw r1,r1,#0x7C4` | **单镜像清零**：`image+0x14E4 = 0`（section 头字，unit=0） **A** |
| `0x0403F318` | `41 F2 E4 40` `20 44` | `add r0,r4` → `0x0403F31E: FF F7 37 FB bl #0x0403E990` | apply 第 1 入口，`sec = image+0x14E4` **A** |
| `0x0403F7AC` | `41 F2 E4 40` `20 44` | 之后 `BD E8 70 40` + `FF F7 EB B8 b.w #0x0403E990` | apply 第 2（尾跳）入口 **A** |
| `0x0405B3E4` | `41 F2 E4 40` `21 50` | 前有 `0x0405B3CE: A4 F2 C4 74 subw r4,r4,#0x7C4`，`str r1,[r4,r0]`（r1=1） | **单镜像初始化**：`image+0x14E4 = 1`（unit=1） **A** |
| `0x041C7E8C` | `41 F2 E4 40` `91 B0` | `4F F0 01 0B mov.w fp,#1`；`29 68 ldr r1,[r5]; 08 44 add r0,r1` | **拍照 section 重建**入口 **A** |

> 注意：`0x0403EAAE` 的函数体前半段以 `image+0x7C4` 为基址，但 `0x0403EB1E` 有 `subw r1,r1,#0x7C4`
> 把基址还原成 `image`，所以 `0x0403EB42` 写的确实是 `image+0x14E4`，不是 `image+0x20A8`。
> （这一点我本轮先误判过一次，复核 `subw` 后纠正；以字节为准。）

`0xB70`（签名偏移）在全镜像**没有** `movw`；唯一一处是 committer 里的 `add.w`：

```
0x0403E8A2: 04 F5 37 60   add.w r0, r4, #0xB70     ; r4 = sec
0x0403E8A6: 39 46         mov   r1, r7             ; 0x06359738 + unit*8
0x0403E8A8: 80 46         mov   r8, r0
0x0403E8AA: FD F1 BD FE   bl    #0x0423C628       ; 签名字比较器
```

另一处 `movw r0,#0xB70`（`0x0402F0D2`，`40 F6 70 30`）与 section 无关（另模块的长度/参数），
不作为证据。

### 2.4 唯一的"整镜像构造"：`0x041BA9EC`（clone live → still）

这是全镜像**唯一**把 `0x210C` 当拷贝长度用的函数，逐指令如下（A）：

```
0x041BA9EC: 2D E9 F0 47   push.w {r4,r5,r6,r7,r8,sb,sl,lr}
0x041BA9F0: 00 F1 D8 04   add.w  r4, r0, #0xD8          ; r0 = job record
0x041BA9F4: 00 20         movs   r0, #0
0x041BA9F6: 21 68         ldr    r1, [r4]               ; [job+0xD8] = index
0x041BA9F8: 95 F6 B8 FD   bl     #0x0405056C            ; get_image(0, idx)  -> r7
0x041BAA02: 01 20         movs   r0, #1
0x041BAA04: 95 F6 B2 FD   bl     #0x0405056C            ; get_image(1, [job+0x2E8]) -> sb
0x041BAA20: 42 F2 0C 12   movw   r2, #0x210C
0x041BAA24: 39 46         mov    r1, r7                 ; src  = image(kind 0)
0x041BAA26: 48 46         mov    r0, sb                 ; dst  = image(kind 1)
0x041BAA28: FA F7 70 E9   blx    #0x041B4D0C            ; memcpy(dst, src, 0x210C)  [ARM 态]
0x041BAA2C: 30 22         movs   r2, #0x30
0x041BAA2E: 29 46         mov    r1, r5
0x041BAA30: 40 46         mov    r0, r8
0x041BAA32: FA F7 6C E9   blx    #0x041B4D0C            ; 再拷 0x30 字节（r5/r8 来自 0x042050DC/0x042050CA，语义未定，B）
...
0x041BAA58: 84 F6 B1 F8   bl     #0x0403EBBE            ; 对 image(kind 1) 做单镜像初始化
```

`0x041B4D0C` 经 ARM 态复核是标准 memcpy（`push {r4-r8,lr}` + `ldm/stm` 32 字节块循环），
不是别的函数（A）。

**调用链**（全镜像 BL 反查，唯一）：

```
0x041D894E  (11 分支 tbb 调度器，case: r0=[r1+0xC]；本身无 BL 调用者，入口靠间接/表，C)
  -> 0x041D8970  bl #0x041BADCE      ; 把 0x3A0 字节消息拷进 0x293 步长的 job record
       -> 0x041BAF3E  bl #0x041BAFA6
            -> 0x041BAFC0  bl #0x041BA9EC   ; ← 整镜像克隆
```

`0x041BA9EC` 的语义（B）：**把 kind 0（8 槽池，取景/预览侧）的整面 0x210C 镜像拷进
kind 1（164 槽池，与 kind 2/3 及 AVIO 通道共用）的某个槽，再对副本做单镜像初始化，
然后按 job record 覆盖若干字段**。也就是说：
**它是 GX9 上"把一份镜像实体化出来"的唯一单点，但它不是 `(type,index)` 参数化构造器，
而且它的方向是 0→1（预览池→输出池）——"1 就是拍照"是推断，不是代码级事实（B）。**

### 2.5 单镜像初始化：`0x0403EBBE`（含 section 头清零）

`0x041BA9EC` 在克隆后调用 `0x0403EBBE(image1)`：

```
0x0403EBBE: 10 B5         push {r4,lr}
0x0403EBC2: 00 F5 00 50   add.w r0,r0,#0x2000
0x0403EBC8: C0 F8 00 11   str.w r1,[r0,#0x100]      ; image+0x2100 = 0（section 最后一个双字，sec+0xC1C）
0x0403EBD0: FF F7 BB FF   bl   #0x0403EB4A           ; 清 image+0x000..0x794 的一串字段
0x0403EBD8: FF F7 69 FF   bl   #0x0403EAAE           ; 清 image+0x7C4.. 与 image+0x1478/0x14D0/0x14E4
0x0403EBE2: FA E6         b    #0x0403E9DA           ; 缩放/系数收尾
```

其中 `0x0403EAAE` 在 `0x0403EB42-0x0403EB46` 写 `image+0x14E4 = 0`（A）；
`0x0403EB4A` 只写 `image+0..0x794`，**不碰 `image+0x14E4..0x14EC`**（A）。
所以克隆得到的 section：**节点区保留，unit 被清 0，flags/mode 保留**（B）。

另有 `0x0405B382`（入口 `0x0405B37E`，由 `0x0405B1CE` 调用）：先 `get_image(4, idx)` 取单图对象，
再写 `image+0x14D0=1`、`image+0x14D6=0x80` ... 最后 `0x0405B3E4: image+0x14E4 = 1`（unit=1）（A）。
这是"给 kind 4 的单图对象做初值"的路径，不是池镜像的构造器。

### 2.6 U9 结论

1. **槽表存在，基址/步长 = `0x0738D028`(8) / `0x0739D888`(164) / `0x074F0438`(1)，步长 `0x210C`**（A）。
2. **没有上游 `0xF7024(type,index)` 的等价单点**：没有第二个函数用 `0x210C` 做镜像尺寸/分配；
   `get_image` 只做索引，不构造（A）。
3. GX9 实际是**"静态池 + 三条写路径"**：
   - 整镜像克隆 `0x041BA9EC`（唯一 `memcpy 0x210C`，A）；
   - 单镜像清零 `0x0403EBBE`→`0x0403EAAE`（写 unit=0，A）；
   - 每 job 的 section 重建 `0x041C7E80`（A，旧报告已逐指令拆过，本轮复核成立）；
   - 外加 `0x0405B382` 对 kind 4 单图写 unit=1（A，但与池镜像无关）。
4. 因此"**把 hook 挪到 `0x041BA9EC`**"在结构上等于"往克隆后的副本里写一次"，
   **挡不住后面 `0x041C7E80` 的重建**（B，见 §4）。

---

## 3. U10：谁把镜像推给硬件

### 3.1 两组 bank 的写点（全镜像唯一）

`0x7C028000/0x7C028E00` 从不出现在字面量池里（`0x7C028E00` 全镜像 0 次，
`0x7C028000` 只有 `0x04046A20` 一处），因为代码用的是 **`0x7C028080 - 0x80` / `0x7C028E80 - 0x7E`**
这种"基址+偏移"形式。写点只有：

**（a）`0x040466C4`：控制字合成/写 bank**（唯一真正写 `+0/+2/+4` 的函数）

```
0x040466C4: 81 88         ldrh r1, [r0, #4]        ; descriptor.value
0x040466C6: 02 68         ldr  r2, [r0]            ; descriptor.unit
0x040466C8: 7A B1         cbz  r2, #0x040466EA     ; unit==0 分支
; ---- unit != 0 ----
0x040466CA: 84 4A         ldr  r2, [pc, #0x210]    ; lit 0x040468DC = 0x7C028E80
0x040466CC: 7E 3A         subs r2, #0x7E           ; -> 0x7C028E02
0x040466CE: 11 80         strh r1, [r2]            ; 0x7C028E02 = value
0x040466D0: 82 89         ldrh r2, [r0, #0xC]      ; bit1
0x040466D2: 01 89         ldrh r1, [r0, #8]        ; bit0
0x040466D4: 00 8A         ldrh r0, [r0, #0x10]     ; bit3
0x040466D6: 41 EA 42 02   orr.w r2, r1, r2, lsl #1
0x040466DA: 89 00         lsls r1, r1, #2
0x040466DC: 41 EA C0 00   orr.w r0, r1, r0, lsl #3
0x040466E0: 02 43         orrs r2, r0
0x040466E2: 7E 48         ldr  r0, [pc, #0x1F8]    ; lit 0x040468DC = 0x7C028E80
0x040466E4: 80 38         subs r0, #0x80           ; -> 0x7C028E00
0x040466E6: 02 80         strh r2, [r0]            ; 0x7C028E00 = bit1 | bit0<<1 | bit0<<2 | bit3<<3
; ---- unit == 0 ----
0x040466EA: 7D 4B         ldr  r3, [pc, #0x1F4]    ; lit 0x040468E0 = 0x7C028080
0x040466EC: 80 3B         subs r3, #0x80           ; -> 0x7C028000
0x040466EE: 99 80         strh r1, [r3, #4]        ; 0x7C028004 = value
...
0x04046702: 1A 80         strh r2, [r3]            ; 0x7C028000 = control
```

**（b）`0x04046706`：清 bank**

```
0x04046706: 76 49         ldr r1, [pc, #0x1D8]     ; 0x040468E0 = 0x7C028080
0x0404670A: 80 39         subs r1, #0x80           ; 0x7C028000
0x0404670C: 08 81         strh r0, [r1, #8]        ; 0x7C028008 = 0
0x0404670E: 73 49         ldr r1, [pc, #0x1CC]     ; 0x040468DC = 0x7C028E80
0x04046710: 7C 39         subs r1, #0x7C           ; 0x7C028E04
0x04046712: 08 80         strh r0, [r1]            ; 0x7C028E04 = 0
```

**（c）`0x04046828`：729 节点整字搬到 staging `0x05EEE9FC`**

```
0x04046828: 2D E9 F0 43   push.w {r4,r5,r6,r7,r8,sb,lr}
0x0404682C: 33 4E         ldr  r6, [pc, #0xCC]     ; lit 0x040468FC = 0x05EEE9FC
0x04046830: 4F F6 FF 77   movw r7, #0xFFFF
0x04046834: 40 F2 F4 1C   movw ip, #0x1F4           ; 500 = 125*4
0x04046838: 06 F1 80 08   add.w r8, r6, #0x80      ; 0x05EEEA7C
0x0404683C: 06 F1 40 0E   add.w lr, r6, #0x40      ; 0x05EEEA3C
0x04046840: 06 F5 81 59   add.w sb, r6, #0x1020    ; 0x05EEFA1C
```

它按 8 个子块（`0x0403E828` 生成的描述符：125/100/100/80/100/80/80/64，节点指针
`sec+0x0C/+0x200/+0x390/+0x520/+0x660/+0x7F0/+0x930/+0xA70`）把节点搬进 staging；
`0x040468D2` 每次 `[r0+0x18] += 8` 推进描述符。**写的是 staging，不是 MMIO**；
staging 由硬件/后续 DMA 消费（B）。

### 3.2 调用链：apply → committer → pack → upload

`0x0403E990`(apply) 先把 section 头打包成栈上描述符，再分三步：

```
0x0403E996: 00 68         ldr  r0, [r0]             ; sec[0] = unit
0x0403E99A: E0 88         ldrh r0, [r4, #6]         ; sec[6] = value
0x0403E9A0: 20 79         ldrb r0, [r4, #4] ...     ; sec[4] bits 0/1/3
0x0403E9C2: 02 F0 9D F9   bl   #0x04040D00          ; -> 0x040466C4 写 bank 控制字
0x0403E9C8: 02 F0 A0 F9   bl   #0x04040D0C          ; -> 0x04046706 清 bank
0x0403E9CE: FF F7 56 FF   bl   #0x0403E87E          ; committer
```

committer `0x0403E87E`（A）：

```
0x0403E89C: FE 48         ldr  r0, [pc, #0x3F8]     ; 0x0403EC98 = 0x06359738（签名影子 + unit*8）
0x0403E89E: 00 EB C5 07   add.w r7, r0, r5, lsl #3  ; r5 = unit
0x0403E8A2: 04 F5 37 60   add.w r0, r4, #0xB70      ; sec + 0xB70
0x0403E8AA: FD F1 BD FE   bl   #0x0423C628          ; 比较器：不同返回 1
0x0403E8B8: 73 F1 FC E9   blx  #0x041B1CB4          ; memcpy(影子, sec+0xB70, 8)  [ARM 态]
0x0403E8BE: F7 4A         ldr  r2, [pc, #0x3DC]     ; 0x0403EC9C = 0x05ECE76C（已编程 mode + unit*4）
0x0403E8C2: 52 F8 25 10   ldr.w r1, [r2, r5, lsl #2]
0x0403E8C6: 88 42         cmp  r0, r1
...
0x0403E966: FF F7 5F FF   bl   #0x0403E828          ; 8 子块描述符（125/100/100/80/100/80/80/64）
0x0403E986: 02 F0 C7 F9   bl   #0x04040D18          ; -> 0x04046828 搬 729 节点
```

`0x0403E828` 生成的正是 section 的 8 段布局（A）：

```
0x0403E82A: 7D 22         movs r2, #0x7D          ; 125
0x0403E82E: 41 60         str  r1, [r0, #4]       ; ptr = sec+0x0C
0x0403E834: 01 F5 FA 73   add.w r3, r1, #0x1F4     ; +0x1F4
0x0403E83A: 01 F5 61 73   add.w r3, r1, #0x384
0x0403E840: 01 F2 14 54   addw  r4, r1, #0x514
0x0403E84E: 01 F2 54 62   addw  r2, r1, #0x654
0x0403E854: 01 F2 E4 72   addw  r2, r1, #0x7E4
0x0403E85C: 01 F6 24 12   addw  r2, r1, #0x924
0x0403E862: 01 F6 64 21   addw  r1, r1, #0xA64
```

**apply 的两个入口**（全镜像分支扫描，A）：

```
0x0403F31E: FF F7 37 FB   bl    #0x0403E990     ; 入口 1（显示路径）
0x0403F7B6: FF F7 EB B8   b.w   #0x0403E990     ; 入口 2（尾跳，LR=0x0403E07A）
```

除这两条外，**没有**任何 `bl/blx/b.w` 指向 `0x0403E990`。

### 3.3 拍照链：`0x041C7E80` 之后没有人推 bank

拍照/出图链（旧报告已给，本轮复核 A）：

```
0x04051BDC (capture wrapper)
  -> 0x04051C7E  bl #0x040513BC   ; 构建 capture record（record[0]=image, record[4]=kind）
  -> 0x04051C86  bl #0x041D09C0   ; develop
       0x041D0CBE  bl #0x041C7E80 ; 重建 image+0x14E4 section
       0x041D0CC4  bl #0x041D10BC ; 按 sec+4 设强度
       0x041D0CCE  b.w #0x041C7DBA ; develop 尾
```

`0x041C7E80` 对 section 的写法（A）：

```
0x041C7E8C: 41 F2 E4 40   movw r0, #0x14E4
0x041C7E90: 91 B0         sub  sp, #0x44
0x041C7E96: 29 68         ldr  r1, [r5]            ; r5 = record, [r5] = image
0x041C7E98: 08 44         add  r0, r1              ; sec = image+0x14E4
0x041C7E9C: F2 B1         cbz  r2, #0x041C7EDC     ; r2 = record[4] = kind
0x041C7E9E: C0 F8 00 B0   str.w fp, [r0]           ; sec[0] = 1  (kind != 0)
...
0x041C7EDC: 01 60         str  r1, [r0]            ; sec[0] = 0  (kind == 0)
0x041C7EA2: 41 F2 E8 42   movw r2, #0x14E8         ; sec+4 flags
0x041C7EB4: 8A F8 00 10   strb.w r1, [sl]          ; sec[4] = 0（先清）
0x041C7EBC: 21 60         str  r1, [r4]            ; sec[8] = 0（先清，r4 = sec+8）
```

然后按 `record[0x2a]/[0x10]/[0x14]/[0x12]` 写样式码到 `sec[8]`；
只有 `record[0x18C] != 0`（Photo Style 0x0C 且 slot 表命中）时才写 729 节点（A）。
最后 `sec+6`/`sec+4` 由样式表 `0x0403F580`/`0x0403F59E` 写回（A）。

**负结果（本轮核心）**：

| 检查 | 结果 | 级别 |
|---|---|---|
| `0x041D09C0` 的 BL 闭包里有 bank 写点（`0x0403E990/0x04040D00/0x04046828/0x040466C4/0x04046706`） | **0**（闭包 84 个函数） | A |
| `0x0403E87E`（committer）在拍照链里 | **0**：全镜像唯一调用者是 `0x0403E9CE`（apply 内） | A |
| `0x04051BDC` 的 BL 闭包 | **0**（136 个函数） | A |
| `0x041C7E80` 的 BL 闭包 | **0**（5 个函数） | A |
| 上述闭包内的 `blx <reg>` 间接调用 | **0** | A |
| 全镜像 `b.w` 指向 apply/committer/upload/ctrlwrite | 只有 `0x0403F7B6 -> apply` 一条（显示侧已知入口） | A |
| 全镜像 4 字节字面量 == `0x0403E87F/0x04046829/0x040466C5/0x0403E991` | **0**（无函数指针表引用） | A |
| `0x05EEE9FC`（staging）的引用 | 只有 `0x040468FC` 一处（即 `0x04046828`） | A |
| `0x06359738`/`0x05ECE76C`（签名影子/已编程 mode）的引用 | 只有 committer 的 `0x0403EC98/0x0403EC9C` | A |

**结论**：**`0x041C7E80` 重建出新的 section 后，拍照链里没有任何函数把它推到
`0x7C028000/0x7C028E00`，也没有任何函数搬它的 729 节点到 staging。**
唯一的推硬件链是显示 apply（`0x0403F31E`/`0x0403F7B6` → `0x0403E990` → committer）。
（A，静态；运行时还有"另一个任务随后 apply 同一 slot"和"编码器直接读 section"两种可能，见 §5。）

### 3.4 另一个 `0x7C028002` 写者（不是 LUT commit）

`0x04046716` 会写 `0x7C028002`（bank0 控制字的高半字）8 次，并往 `0x7C024600..` 写数据块：

```
0x0404671A: 73 4E         ldr  r6, [pc, #0x1CC]     ; lit 0x040468E8 = 0x7C024604
0x0404671E: 70 4F         ldr  r7, [pc, #0x1C0]     ; lit 0x040468E0 = 0x7C028080
0x0404672C: 80 3F         subs r7, #0x80            ; 0x7C028000
0x04046744: 79 80         strh r1, [r7, #2]         ; 0x7C028002 = (1+2i) | bit<<4
```

调用者只有 `0x0409F124`（`0x0409F190`/`0x0409F1FE` 两处），而 `0x0409F124` **没有 BL 调用者**，
函数体里还有 `blx r0` 回调（`0x0409F162`）——它更像"寄存器序列器/回调执行器"，
不是 3D LUT section 的提交点。**结论：它写的是同一寄存器窗口的另一位段，
不能当作"把 section 推硬件"的证据；若要排除它对 bank 的副作用，需要真机看调用时机（C）。**

---

## 4. 把 hook 挪到"镜像构造点"，拍照会不会自动带 look？

### 4.1 三个候选注入点及覆盖

| 候选点 | 在取景链上？ | 在拍照链上？ | 写了之后会不会被覆盖？ | 能不能把 look 推到硬件？ |
|---|---|---|---|---|
| `0x041BA9EC`（整镜像克隆，A） | **否**（只有 `0x041D894E` 消息分支 → `0x041BADCE` 一条链）**B** | 是（clone 到 kind 1 镜像）**B** | **会**：clone 后 `0x0403EBBE` 清 unit；之后 `0x041C7E80` 重建 mode/flags **A** | **不能**：克隆点不在 apply 之前，克隆完也没有 apply **A** |
| `0x041C7E80` 尾部（section 重建，A） | 取决于该 develop 是否也服务取景（`0x04050C66` 统计路径也调 develop，**B**） | 是 **A** | 不会（它是最后一个写 section 的） | **取景：可能**（若同一 slot，随后的显示 apply 会读 section 推 unit 0，**B**）；**拍照：不能**（拍照链无 apply/committer）**A** |
| `0x041D0CC4`（现有 relay 位，A） | 否 | 是 | 不会（在 builder 与 `0x041D10BC` 之间） | 只能"把 section 写对"；推不推硬件取决于编码器/后续任务 **B** |

### 4.2 推理链（为什么"挪到构造点"不成立）

1. GX80 的模型是 **builder(`0xF7024`) 与 writer 在同一条 job 里**：`0xE6842` 的 `bl 0xF7024`
   造完镜像，紧接着固件自己把镜像写 ISP。所以在 builder 出口写 section，等于"两条通路都写"。
2. GX9 的模型是 **producer 与 consumer 分离**：
   - producer = `0x041C7E80`（每 job 重建 section）/ `0x041BA9EC`（整镜像克隆）；
   - consumer = `0x0403E990`（apply）→ `0x0403E87E` → `0x040466C4`/`0x04046828`；
   - **consumer 只被显示消息调用**（2 个入口，A）。
3. 拍照链在 producer 之后直接进 develop 尾（`0x041D0CCE b.w 0x041C7DBA`），
   闭包内既没有 consumer，也没有间接调用（A）。所以**在 producer 出口写的 section，
   对拍照来说只是"留在 RAM 里的一段数据"**，是否被编码器读取是另一个问题（H4）。
4. 更糟的是：`0x041BA9EC` 之后还有 `0x0403EBBE`（清 unit）和 `0x041C7E80`（重建 mode/flags），
   在克隆点写 look 会被后面两次覆盖（A：写点地址与顺序都在静态代码里）。
5. 因此：**"改注入点 ⇒ 取景和拍照自动都带 look"在 GX9 不成立**；
   GX9 上能自动带 look 的只有"取景 + 显示 apply"这一条，因为 consumer 在这条链上。

### 4.3 反证点（哪些观察会推翻 §4.2）

- **R1**：若真机 trace 显示拍照流程里 `0x0403E990` 被调用且 `sec[0]==1`（同一个 slot），
  则"consumer 只服务显示"被推翻，H2 成立，照片可以靠 bank 带 look。
- **R2**：若编码器在 `0x041D09C0` 之后直接读 `image+0x14E4`（而不是读 bank），
  则 §4.2 的"producer 出口写没用"被推翻——现有 `0x041D0CC4` relay 已经足够，不需要挪点。
- **R3**：若 `0x041BA9EC` 的克隆方向其实是"拍照→取景"（我把 dst/src 读反），
  则 §4.1 第一行结论要改；但这与 `0x041B4D0C` 的 memcpy 语义（r0=dst）冲突，
  且 committer 的同类调用（`0x0403E8B8` 写签名影子）支持 r0=dst，故概率低（A 级 memcpy 语义 + B 级方向）。
- **R4**：若存在未扫描到的间接跳转（`mov pc, rX` / `bx rX` / 运行时注册的回调）从拍照链进入
  apply/committer，则"闭包 0 命中"失效。本轮已排除 `blx reg`（0 个）与 4 字节函数指针字面量（0 个），
  但**运行时构造的函数表**无法静态排除（C）。

### 4.4 那现有方案（`0x041D0CC4` relay）对不对？

- 位置正确：`0x041D0CBE bl 0x041C7E80` → `0x041D0CC4 bl 0x041D10BC`，
  在 builder 之后、强度设置之前（A）。
- `0x041D10BC` 自己会读 `sec+4`：`0x041D10D4: 41 F2 E8 41 movw r1,#0x14E8; 0x041D10D8: 61 5C ldrb r1,[r4,r1]; 0x041D10DA: 07 29 cmp r1,#7`，
  `==7` 时把强度设成 `0x83`（`0x041D10F2: 83 25`），否则 `0x80`（`0x041D10DE`）。
  **这说明拍照 develop 链确实把 section 当成输入**（B，强旁证）。
- 所以：**"relay 写 section + 等编码器读"是当前唯一有静态支持的方案**；
  "挪到构造点"既不会让 producer 更多覆盖，也不会补上缺失的 consumer。

### 4.5 唯一值得考虑的"挪点"：`0x041C7E80` 尾部（而不是 `0x041BA9EC`）

如果目标只是"把注入点从两个变成一个"，`0x041C7E80` 尾部比 `0x041BA9EC` 更合适：

- `0x041C7E80` 是**每个 develop job 都会跑**的 section 唯一重建点（`0x041D0CBE` 无条件 `bl`，A）；
  若 0x04050C66 那条统计/预览路径也算取景（B），它同时覆盖取景与拍照两类 job。
- 它是**最后一个写 section 的函数**（闭包内只有 `0x03FC5D62`/`0x0403E828`/`0x0403F580`/`0x0403F59E`），
  在它出口写不会被覆盖（A）。
- 但即使挪到这里，**取景能带 look 仍是因为后面有显示 apply 去推 unit 0**；
  **拍照不会因此自动带 look**，因为拍照链里没有 apply/committer（A）。
  §4.2 的结论不变，只是"注入点数量"从 2 变 1。

换句话说：GX9 上可以做到"一个写入点覆盖两条 job 的 section"，但**做不到**"一个写入点覆盖两条 job 的硬件"。

---

## 5. 需要真机 dump 才能定的部分

| # | 要什么 | 在哪/怎么取 | 判据 |
|---|---|---|---|
| D1 | 拍照流程中 apply 是否被调用、`sec[0]` 是几 | 断点/relay 在 `0x0403E990` 入口，记录 `r0`、`[r0]`、`[r0+4]`、`[r0+6]`、`[r0+8]`、LR | 若出现 `unit==1` 的调用 → H2 成立（照片靠 bank）；若从不出现 → H2 排除 |
| D2 | 同一 slot 的 section 在 `0x041C7E80` 前/后的全量内容 | 在 `0x041D0CBE` 前后各 dump `image+0x14E4..+0x2104`（0xC20 字节） | 若 relay 写入的节点还在、mode/flags 对不对；确认没有别的函数二次改写 |
| D3 | `0x04046828` 是否在拍照流程里执行 | 断点 `0x04046828`，记录 `[r0]`(unit)、staging 内容 | 若拍照流程命中 → 有人推；不命中 → 静态结论成立 |
| D4 | `0x05EEE9FC` staging 的消费者 | 在拍照前后各 dump staging（至少 `+0x40/+0x80/+0x1020` 三段） | 若拍照期间 staging 被改成我们写的节点 → 编码器/ISP 读它 |
| D5 | 编码器读的是 section 还是 bank | 在 `0x041D09C0` 返回后、编码前，对 `image+0x14E4` 与 `0x7C028000/0x7C028E00` 下读断点（或用 MPU/观测点） | 决定 H1 vs H4 |
| D6 | 池 — kind 的真实语义 | dump `0x0738D028 + n*0x210C` 与 `0x0739D888 + n*0x210C` 的头 16 字节与 `+0x14E4` 段 | 确认 kind 0 = 取景、kind 1 = 拍照，以及 slot ↔ 场景映射 |
| D7 | `0x041BA9EC` 的触发频率与方向 | 断点 `0x041BA9EC` + 记录 `r0`（job record）、`[job+0xD8]`/`[job+0x2E8]`、以及 `get_image` 返回值 | 若每次拍照前触发一次 → 它是"拍照前 clone"；若只在模式切换时触发 → 它不是 per-shot |
| D8 | `0x040A8F1E` / `0x040A9264` 谁是拍照、谁是取景 | 在 AVIO 消息分发 `0x03F680E2`（7 个 case）处记录 case 号与图像种类 | 决定 develop 是否也服务取景（影响 §4.1 第二行） |

---

## 6. 复现命令

```bash
cd D:/deepseek-harness/default-workspace/nova-gx9
python out/mirror-builder/scan_mirror.py        # movw / 字面量 / BL / 序言 全扫 -> scan_mirror.json
python out/mirror-builder/xref.py 0x041BA9EC    # 调用者（唯一：0x041BAFC0）
python out/mirror-builder/xref.py 0x0403E87E 0x04040D18 0x04046828 0x040466C4
python out/mirror-builder/reach2.py             # BL 闭包 vs bank 写点
python out/mirror-builder/bw_scan.py            # 全镜像尾跳
python out/mirror-builder/addw_scan.py          # add.w #0xB70 / #0x14E4
python out/mirror-builder/fn.py 0x041BA9EC 0x0403E87E 0x04046828 0x041C7E80
python out/lut-capture/gx9dis.py r 0x0405056C 0x90
```

---

## 7. 证据索引（本轮新增/复核的 A 级锚点）

| 事实 | 地址 | 字节 |
|---|---|---|
| 唯一 `movw #0x210C` | `0x041BAA20` | `42 F2 0C 12` |
| 整镜像 `memcpy(dst,src,0x210C)` | `0x041BAA28` | `FA F7 70 E9` → `0x041B4D0C`（ARM） |
| clone 后单镜像初始化 | `0x041BAA58` | `84 F6 B1 F8` → `0x0403EBBE` |
| 单镜像清零写 `image+0x14E4=0` | `0x0403EB42/46` | `41 F2 E4 42` / `88 50` |
| 单镜像初始化写 `image+0x14E4=1` | `0x0405B3E4/3E8` | `41 F2 E4 40` / `21 50` |
| 槽表 kind0 基址 | `0x04050628` | `28 D0 38 07`（`0x0738D028`） |
| 槽表 kind>=9 基址 | `0x04050630` | `88 D8 39 07`（`0x0739D888`） |
| 槽表 stride | `0x04050584/88/B0` | `40 F6 43 00` / `41 43` / `00 EB 81 00` |
| apply 入口 1 | `0x0403F31E` | `FF F7 37 FB` |
| apply 入口 2 | `0x0403F7B6` | `FF F7 EB B8` |
| apply 写 bank 控制字 | `0x040466CA-0x04046702` | 见 §3.1 |
| 清 bank | `0x04046706-0x04046712` | 见 §3.1 |
| 729 节点 → staging | `0x04046828`，staging lit `0x040468FC` | `2D E9 F0 43` / `FC E9 EE 05`（`0x05EEE9FC`） |
| committer 签名比较 | `0x0403E8A2/AA` | `04 F5 37 60` / `FD F1 BD FE` |
| 拍照 section 重建 | `0x041C7E8C/9E/DC` | `41 F2 E4 40` / `C0 F8 00 B0` / `01 60` |
| 拍照读 `sec+4` 判 7 | `0x041D10D4-DA` | `41 F2 E8 41` / `61 5C` / `07 29` |

---

## 8. 与上游报告的差异（只列会影响决策的）

1. **上游"单点生产者"在 GX9 不存在。** GX9 的 `get_image` 是纯查表，不是 `0xF7024`
   那种"每次作业现造 0x210C 镜像"的构造器；整镜像实体化只有 `0x041BA9EC` 的克隆，
   且它只覆盖"预览镜像 → 拍照镜像"这一步（B）。
2. **GX9 的 consumer 不在拍照链上。** 上游 `0xE6842` 的 builder 调用与写硬件在同一链；
   GX9 的 apply/committer 只由显示消息触发（2 个入口，A）。这是"照片不带 look"最可能的
   结构性原因（H1），也是"挪 hook 到构造点"无效的根本原因。
3. **`0x0403EAAE` 的 `image+0x14E4` 写是"清零"，不是 section 构造**；`0x0405B382` 的
   `image+0x14E4=1` 是 kind 4 单图的 unit 设置，不是池镜像。两者都只能当"初值"，
   不能当"每 job 构造"。

---

## 9. 给主线的三句话

1. **GX9 有镜像槽表**（`0x0738D028×8` / `0x0739D888×164`，步长 `0x210C`，段偏移 `+0x14E4`），
   **但没有上游 `0xF7024` 那种 `(type,index)` 单点构造器**；最接近的整镜像单点是
   `0x041BA9EC`（`memcpy 0x210C`，A），section 单点是 `0x041C7E80`（A）。
2. **推硬件的函数是 `0x040466C4`（bank 控制字）与 `0x04046828`（729 节点 → staging
   `0x05EEE9FC`），由 `0x0403E87E` 统一驱动，只挂在显示 apply `0x0403E990` 上**（A）。
   拍照链在 `0x041C7E80` 之后**没有**任何推硬件调用（A，静态闭包 + 无间接调用）。
3. **把 hook 挪到"构造点"不会让拍照自动带 look**：克隆点会被 `0x041C7E80` 重建覆盖，
   builder 出口又缺 consumer。现有 `0x041D0CC4` relay 在位置上是正确的；照片能否带 look
   只剩 H1（编码器读 section）与 H2（另一任务 apply 同一 slot）两个运行时假设，
   用 §5 的 D1/D4/D5 一次真机 dump 就能分开。
