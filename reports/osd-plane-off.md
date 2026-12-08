# 冻结期间关掉相机 OSD/叠层：`0x0407F9AA` 可见性 applier 的逐指令结论与最小风险方案

> 生成：2026-12-08 · 角色 `osd-research` · 项目 NOVA-GX9（Panasonic DC-GX9，固件 v1.54）
> 输入（只读）：`out/gx9_dec/03_program.bin`（base `0x03E80000`）、`05_postboot1.bin`（base `0x047F0000`）、
> `out/ramdump/*.BIN`（13 份真机 GXRM dump，其中 11 份含显示影子块）、`repo/developer/src/disp.{c,h}`（GX80 对照，只读）、
> `reports/t147-visibility-applier.md`、`reports/osd-publish.md`。
> 新增（仅这几处）：本文件、`port/gx9/osdplane/**`、`out/osdplane/**`（分析/仿真脚本）。
> **未改** `repo/`、`CURRENT.md`、`_todo.json`、`port/gx9/{novahold,navv2,navv3,hookdraw}/**`。
>
> 标注：**A = 指令级/字节级确认**（可逐条复跑）；**B = 强推断**（字节事实 + 结构同构，但缺消费侧证据）；
> **C = 猜测/未定位**（明确写"不能确定"）。

---

## 0. 一页纸

| 问题 | 答复 | 等级 |
|---|---|---|
| `0x0407F9AA` 是什么？ | **可见性总闸的最终写硬件路径**（applier）。符号级证据：它的调用者 builder 所在模块打印 `"AVIO_PLANE_SetVisibility(): skip output monw"`（串 `0x0406C714`，被 `0x0406C4AE` 的 `adr` 引用，位于 `AVIO_PLANE_SetVisibility = 0x0406C47C` 内）。 | **A** |
| 签名/返回值 | `int applier(const uint32_t *v)`，`v` = 调用者栈上 11×u32（`0x2C` B）；**读** `v[0..10]`，**写** `v[4..6]`（入口改值即生效）；返回常量 **`0xA8C`**。 | **A** |
| 它写哪？ | 四张子记录 → 4 个叶子：`0x04066622`（D）、`0x040661B8`（A/B/C）、`0x040664F8`（UI）、`0x040659AC`。A/B/C 落 `0x05EE5DE4 + idx*0x400 + {0x4c,0xac,0x10c}`，UI 模式落 `+0x190`；`idx = ldrh(0x043352EC + out*8)`（实测 out0→0、out1→1）。 | **A** |
| "模式 0 = 关"成立吗？ | **成立**，但只对 `v[4..6]` 这三层：模式 0 清 `0x01/0x10/0x20/0x40/0x80`；模式 1 置 `0x01|0x10`；模式 2 再加 `0x20`；模式 3 再加 `0x40|0x80`；`>3` 不写。**UI 平面（`v[7]`）的 0 不是"关叠层"，是"关掉我们自己的画面"**（见 §3.3）。 | **A** |
| 调用者怎么构造参数？ | `builder 0x0406C2B2(out, mask, force)` 在**栈上**建 `v[0..10]`：`v[4..6]` 来自 mask 的 bit0/1/2，`v[7]` 来自全局 `*(u32*)(0x05EC4144+out*4)`，`v[0]=out`；mask 由 15 B/输出的策略表 `0x05F8D794` **逐位与**得到（实测 `0x99` = dump 里 15 B 的 AND）。 | **A** |
| 能只关某一层吗？ | **能**：`v[4]/v[5]/v[6]` 是三个独立字，unicorn 实跑 `v[4]=0,v[5]=v[6]=1` 只清 A 的使能位。**但 UI 平面（`v[7]`）不能碰**，它就是扫描输出我们那块帧的平面。 | **A** |
| 这层管不管"对焦点网格/四箭头"？ | **不能确定**。它是**叠层 A/B/C 的使能**；网格/箭头是不是落在这三层，静态无法证明。给 5 个区分性实验（§5），第一个是只读日志，零风险。 | **C（不能确定）** |
| 最小风险实现 | 钩 `0x0407F9AA` 入口（4 字节 B.W → 28 B 近端 stub），armed 时把 `v[4..6]` 清零、其余原样直通；退出时 `disarm` 并用最后一次固件记录回放恢复。**绝不改 `v[7]`**。代码：`port/gx9/osdplane/`。 | 已编译+13 条 unicorn 断言 |
| 会不会连我们自己的画面一起关？ | 改 `v[4..6]` **不会**（我们的帧在 UI 平面，`+0x120 = 0x19DB0800`）；改 `v[7]` **会**（`v[7]=0` 时 `+0x190` 清 `0x01/0x100`，unicorn 实测 `0x1A1 → 0x0A0`）。 | **A** |
| `SET_OSDDSPMODE` 是什么？ | **不是函数**，是命令名表的条目 `{id=0, name_ptr=0x0472D80F}` @ `0x045566A0`（同组：`SET_OSDPC=1`、`SET_OSDMSG_ONE_SHOT=2`、`SET_OSDMSG=3`、`CLEAR_OSDMSG=4`、`SET_OSDMD=5`）。**没有找到实现体/调用者**（见 §10.2）。 | 表项 **A**；实现 **C（未定位）** |
| 备选"OSD 源改指空白缓冲" | 评估见 §7：`0x0405F50E` 确是 SetOsdDisplaySource，**不是每帧调用**；但 11 份 dump 里平面表只有 `sel=6`（Gfx）一条记录，**没有观测到独立 OSD 源**，无法证明网格/箭头走它 ⇒ 不实现。 | **B/C** |

---

## 1. 工具与可复现命令

```bash
# 反汇编任意地址（本报告所有 [O] 行都可用它复跑）
python out/osdplane/tdis.py 0x0407F9AA 0x240
# 调用者（按 BL 编码逐 2 字节扫，不失步）
python kit/callsites.py 0x0407F9AA
# 真机 RAM dump 读取（GXRM: 16 B 头 + {addr,len,data} 交错）
python out/osdplane/rampeek.py        # 库；见 §3.3 的读法
# 离线仿真：真 builder + 真 applier + 真叶子，13 条断言
python out/osdplane/test_applier_unicorn.py
# C 片段编译（本机 clang 不在 PATH，用仓库自带 LLVM）
tools/llvm/bin/clang.exe --target=armv7a-none-eabi -march=armv7a -mthumb \
    -c port/gx9/osdplane/osdplane.c -o /tmp/osdplane.o        # COMPILE-OK
```

RAM dump 事实：`out/ramdump/A1-liveview.BIN` 等 11 份都是 `GXRM` v1、20 个块；块 5 = `0x05EB0000+0x50000`（含 `0x05EC4140/0x05EE5DE4`），块 6 = `0x05F00000+0x100000`（含 `0x05F8D794`）。

---

## 2. `0x0407F9AA` 逐指令

### 2.1 函数头 + 4 个子记录（全部 `[A]`）

```
0x0407F9AA: 10 b5        push {r4,lr}
0x0407F9AC: ce b0        sub  sp,#0x138          ; ★ 不是 0x338（交换常量文档已更正）
0x0407F9AE: 04 46        mov  r4,r0              ; r4 = v（单指针参数）
0x0407F9B0: 98 21        movs r1,#0x98
0x0407F9B2: 68 46        mov  r0,sp
0x0407F9B4: 35 f1 80 e9  blx  #0x41B4CB8          ; bzero(sp,0x98)
0x0407F9B8: 48 21 / 26 a8 / 35 f1 7c e9           ; bzero(sp+0x98,0x48)
0x0407F9C0: 20 21 / 46 a8 / 35 f1 78 e9           ; bzero(sp+0x118,0x20)
0x0407F9C8: 38 21 / 38 a8 / 35 f1 74 e9           ; bzero(sp+0xE0,0x38)
0x0407F9D0: 00 20        movs r0,#0
0x0407F9D2: 01 90        str  r0,[sp,#4]
0x0407F9D4: 21 68        ldr  r1,[r4]            ; v[0]  -> [sp]      (out)
0x0407F9D6: 00 91        str  r1,[sp]
0x0407F9D8: 61 68        ldr  r1,[r4,#4]         ; v[1]  -> [sp,#8]
0x0407F9DA: 02 91        str  r1,[sp,#8]
0x0407F9DC: a1 68        ldr  r1,[r4,#8]         ; v[2]  -> [sp,#0xc]
0x0407F9DE: 03 91        str  r1,[sp,#0xc]
0x0407F9E0: e1 68        ldr  r1,[r4,#0xc]       ; v[3]  -> [sp,#0x10]
0x0407F9E2: 04 91        str  r1,[sp,#0x10]
0x0407F9E4: e1 68        ldr  r1,[r4,#0xc]
0x0407F9E6: 41 b3        cbz  r1,#0x407FA3A     ; v[3]==0 -> 冷块：把 [sp,#0x28]=1 再回 0x0407F9EA
...
0x0407F9F0: 21 68 / cd e9 26 10  strd r1,r0,[sp,#0x98]  ; 子记录 B: {out,0}   (0x98..)
0x0407F9F6: 21 69 / 28 91        ldr r1,[r4,#0x10]; str r1,[sp,#0xa0]  ; v[4]
0x0407F9FA: 61 69 / 29 91        ldr r1,[r4,#0x14]; str r1,[sp,#0xa4]  ; v[5]
0x0407F9FE: a1 69 / 2a 91        ldr r1,[r4,#0x18]; str r1,[sp,#0xa8]  ; v[6]
0x0407FA02: 21 68 / cd e9 46 10  strd r1,r0,[sp,#0x118] ; 子记录 C: {out,0}  (0x118..)
0x0407FA08: e1 69 / 48 91        ldr r1,[r4,#0x1c]; str r1,[sp,#0x120] ; v[7]
0x0407FA0C: 21 68 / cd e9 38 10  strd r1,r0,[sp,#0xe0]  ; 子记录 A: {out,0}  (0xE0..)
0x0407FA12: 20 6a / 3a 91        ldr r0,[r4,#0x20]; str r0,[sp,#0xe8]  ; v[8]
0x0407FA16: 60 6a / 3b 90        ldr r0,[r4,#0x24]; str r0,[sp,#0xec]  ; v[9]
0x0407FA1A: 38 a8        add  r0,sp,#0xe0
0x0407FA1C: e6 f7 01 fe  bl   #0x4066622          ; (A) {out,0,v8,v9}
0x0407FA20: 26 a8        add  r0,sp,#0x98
0x0407FA22: e6 f7 c9 fb  bl   #0x40661B8          ; (B) {out,0,v4,v5,v6}   ★ 三层模式
0x0407FA26: 46 a8        add  r0,sp,#0x118
0x0407FA28: e6 f7 66 fd  bl   #0x40664F8          ; (C) {out,0,v7}         ★ UI 模式
0x0407FA2C: 68 46        mov  r0,sp
0x0407FA2E: e5 f7 bd ff  bl   #0x40659AC          ; (D) {out,0,v1,v2,v3,0,v10}
0x0407FA32: 4e b0        add  sp,#0x138
0x0407FA34: 40 f6 8c 20  movw r0,#0xA8C           ; ★ 返回值 = 0xA8C（调用者不检查）
0x0407FA38: 10 bd        pop  {r4,pc}
```

- **签名**：`int applier(const uint32_t *v)`；`v[0..10]` 全部被读（`0x00..0x28`）。
- **侧写**：`cbz v[3]` 的冷块 `0x0407FA3A: 01 21 / 0a 91 / d4 e7`（`movs r1,#1; str r1,[sp,#0x28]; b 0x0407F9EA`）把子记录 D 的 `+0x28` 置 1；否则 `0x0407F9E8: 0a 90` 置 0。**这是 applier 唯一"自己决定"的字段**，其余全是搬运。
- **返回值 0xA8C 不参与控制流**（调用点 `0x0406C368` 之后直接 `strb`，没人读 r0）。

### 2.2 三个叠加层的叶子 `0x040661B8`（`[A]`）

```
0x040661BA: fc 4e        ldr  r6,[pc,#0x3f0]      ; 池 0x040665AC -> 0x043352EC（{u16 idx,u16 count} 表）
0x040661BE: fc 4d        ldr  r5,[pc,#0x3f0]      ; 池 0x040665B0 -> 0x05EE5DE4（显示影子块基址）
0x040661BC: 01 68        ldr  r1,[r0]            ; out
0x040661C0: 36 f8 31 10  ldrh.w r1,[r6,r1,lsl #3] ; idx
0x040661C8: 05 eb 84 21  add.w r1,r5,r4,lsl #10   ; block = 0x05EE5DE4 + idx*0x400
0x040661CC: ca 6c        ldr  r2,[r1,#0x4c]       ; A 影子字
0x040661D0: d1 f8 ac 20  ldr.w r2,[r1,#0xac]     ; B 影子字
0x040661D6: d1 f8 0c 21  ldr.w r2,[r1,#0x10c]    ; C 影子字
0x040661DC: 42 68        ldr  r2,[r0,#4]          ; 子命令（applier 传 0）
0x040661DE: 05 2a        cmp  r2,#5
0x040661E2: df e8 02 f0  tbb  [pc,r2]            ; cmd 0 -> 0x040661EC（模式逻辑）；1..3 -> 几何 bfi；4 -> 另一支
```

模式 0（**"关"的字节证据**，A）：

```
0x040661FE: 00 9a        ldr  r2,[sp]
0x04066200: 22 f0 01 02  bic  r2,r2,#0x01
0x04066204: 00 92        str  r2,[sp]
0x04066206: 00 9a        ldr  r2,[sp]
0x04066208: 22 f0 10 02  bic  r2,r2,#0x10
0x0406620C: 06 e0        b    #0x406621C
0x0406621E: 00 9a / 22 f0 20 02 / 00 92   bic #0x20
0x04066226: 00 9a / 22 f0 40 02 / 00 92   bic #0x40
0x0406622E: 00 9a / 22 f0 80 02 / 00 92   bic #0x80
```

模式 1：`0x0406620E: 00 9a / 42 f0 01 02  orr #0x01`，`0x04066216/18  orr #0x10`。
模式 2：`0x04066248..0x0406625E  orr #0x01|#0x10|#0x20`。
模式 3：`0x04066260..0x04066286  orr #0x01|#0x10|#0x20|#0x40|#0x80`。
越界（`r2>3`）：`0x040661FA: 1c d1  bne #0x4066236` → **跳过不写**。

写回（`[A]`）：

```
0x0406646A: 00 9a / ca 64           str  r2,[r1,#0x4c]     ; A
0x0406646E: 01 9a / c1 f8 ac 20     str.w r2,[r1,#0xac]    ; B
0x04066472: 02 9a / c1 f8 0c 21     str.w r2,[r1,#0x10c]   ; C
```

> cmd≠0 的另两条路（0x0407FE02 用 cmd 1/2/3，0x0408048C 用 cmd 4）只做几何 `bfi`（bit8..10、bit12..14）与 `+0x36c/+0x370/+0x374`，**不碰 0/0x10/0x20/0x40/0x80 这几个使能位**——所以"使能模式"只有 cmd 0 这一条路，而 cmd 0 的静态调用者只有 `0x0407FA1C`（即我们这个 applier）。`[A]`

### 2.3 UI 平面叶子 `0x040664F8`（`[A]`）

```
0x0406650C: d3 f8 90 11  ldr.w r1,[r3,#0x190]    ; 旧 UI 模式字
0x04066512: 41 68        ldr  r1,[r0,#4]          ; 子命令（applier 传 0）
0x04066520: 81 68        ldr  r1,[r0,#8]          ; 子模式 = v[7]
0x04066532: 21 f0 01 01 / 00 91                  bic #0x01      ; 模式 0：清使能
0x0406653A: 21 f0 80 71 / 00 91 (0x0406653C)      bic #0x100     ;          清第二使能
0x04066542: 41 f0 01 01 / 41 f4 80 71             orr #0x01|#0x100 ; 模式 1：开
0x040665F4: c3 f8 90 11  str.w r1,[r3,#0x190]
```

**结论（A）**：`v[7]=0` 清掉 `0x01` 和 `0x100` 两位；`v[7]=1` 置这两位。`0x01/0x100` 是 UI 平面的"使能对"。**`v[7]` 不是"相机 UI 叠层"，而是扫描输出我们那块帧的平面**——见 §3.3 的真机 RAM 证据。

---

## 3. 调用者与全局结构

### 3.1 `0x0406C368` 唯一性与参数构造（`[A]`）

- `python kit/callsites.py 0x0407F9AA` → **1 处**：`03_program.bin 0x0406C368`。与 T147 一致。
- `0x0406C368: 13 f0 1f fb  bl #0x0407F9AA`，下一条 `0x0406C36C: 0b f8 05 40  strb.w r4,[fp,r5]`（把 mask 写回缓存）。
- 参数 `v` 是 **builder 栈上的 11×u32**（`sub sp,#0x2c`；`0x0406C2D2: 68 46 / mov r0,sp`），不是全局：

```
0x0406C2B2: 2d e9 f0 4f  push.w {r4-r11,lr}
0x0406C2B6: df f8 54 b4  ldr.w fp,[pc,#0x454]   ; 池 0x0406C70C = 0x05EC4140（每输出 1 B 的"上次已应用 mask"）
0x0406C2BA: 05 46        mov  r5,r0             ; out
0x0406C2C0: 01 2a        cmp  r2,#1
0x0406C2C6: 1b f8 05 40  ldrb.w r4,[fp,r5]
0x0406C2CA: 02 d0        beq  #0x406C2D2        ; ★ force==1：直接用"缓存 mask"，r1 被忽略
0x0406C2CC: 8c 42        cmp  r4,r1             ; force!=1：和缓存比较
0x0406C2CE: 4f d0        beq  #0x406C370        ;   相同 -> 直接返回
0x0406C2D0: 0c 46        mov  r4,r1             ;   不同 -> 采用新 mask
0x0406C2D2: 68 46        mov  r0,sp             ; v 在栈上
0x0406C2BA/2E2: 00 90 / 02 20 / 00 26 / cd e9 09 60   ; v[0]=out, v[10]=2, v[9]=0
0x0406C2EA: 20 06        lsls r0,r4,#0x18       ; mask bit7
0x0406C2EC: 43 d5        bpl  #0x406C376        ;   bit7=0 -> 全零（显示全关）
0x0406C2EE: c4 f3 00 10  ubfx r0,r4,#4,#1        ; mask bit4 -> v[2] (PIC1)
0x0406C2F2: 4f f0 01 09  mov.w sb,#1
0x0406C2F6: cd e9 01 90  strd sb,r0,[sp,#4]      ; v[1]=1
0x0406C2FA: c4 f3 40 10  ubfx r0,r4,#5,#1        ; mask bit5 -> v[3] (PIC2)
0x0406C300: e0 07        lsls r0,r4,#0x1f       ; mask bit0
0x0406C304: a5 b9        cbnz r5,#0x406C330     ;   out!=0 -> v[4]=1
0x0406C306: f2 f7 ee ff  bl   #0x0405F2E6      ;   out==0：面板状态探测
0x0406C30A: 88 b1        cbz  r0,#0x406C330
0x0406C30C: 4f f0 01 08  mov.w r8,#1
0x0406C310: 04 96        str  r6,[sp,#0x10]     ; v[4]=0
0x0406C312: c4 f3 40 00  ubfx r0,r4,#1,#1        ; mask bit1 -> v[5]
0x0406C318: c4 f3 80 00  ubfx r0,r4,#2,#1        ; mask bit2 -> v[6]
0x0406C31E: 20 07        lsls r0,r4,#0x1c       ; mask bit3
0x0406C320: 11 d5        bpl  #0x406C346        ;   bit3=0 -> v[7]=0
0x0406C322: df f8 e8 a3  ldr.w sl,[pc,#0x3e8]   ; 同一池 -> 0x05EC4140
0x0406C326: 01 2d / 0a f1 04 0a  cmp r5,#1 / add.w sl,sl,#4   ; sl = 0x05EC4144
0x0406C34E: 5a f8 25 00  ldr.w r0,[sl,r5,lsl #2] ; v[7] = *(u32*)(0x05EC4144+out*4)
0x0406C352: 07 90        str  r0,[sp,#0x1c]
0x0406C366: 68 46        mov  r0,sp
0x0406C368: 13 f0 1f fb  bl   #0x0407F9AA
0x0406C36C: 0b f8 05 40  strb.w r4,[fp,r5]       ; 缓存 = 本次 mask
```

**纠正一条既有文档**（T147 §2.1 的 bullet 写反了）：`force==1` **不是**"r4=r1"，而是 **跳过比较、直接沿用缓存 mask**（`0x0406C2CA beq` 跳过 `0x0406C2D0 mov r4,r1`）。unicorn 实证：`builder(mask=0x99, force=1, cache=0)` 得到的是全零记录；`builder(mask=0x99, force=0, cache=0xFF)` 才应用 `0x99`。这解释了为什么 `0x0406C552`（`SetGfxDisplayArea`）会用 `force=1` 重新应用"当前缓存 mask"——它只改 UI 模式，不改可见性。

### 3.2 mask 从哪来：15 B 策略表逐位与（`[A]`）

```
0x0406C386: 70 b5        push {r4,r5,r6,lr}
0x0406C388: e1 4c        ldr  r4,[pc,#0x384]    ; 池 0x0406C710 = 0x05F8D794
0x0406C38A: c0 eb 00 13  rsb  r3,r0,r0,lsl #4  ; r3 = out*15
0x0406C38E: 19 19        adds r1,r3,r4          ; &table[out][0]
0x0406C394: ca 79        ldrb r2,[r1,#7]        ; 第 8 字节
0x0406C396: 55 f8 30 60  ldr.w r6,[r5,r0,lsl #3]  ; 0x05F8D794+0x20+out*8
0x0406C39A/9C: cbz/orr #0x10                    ; 非 0 -> |0x10 (PIC1)
0x0406C3A0..A8: ldr/ldr/cbz/orr #0x20            ; 非 0 -> |0x20 (PIC2)
0x0406C3AC..3E2: 14 次 ldrb/ands                 ; mask = AND(15 字节)
```

真机校验（`out/ramdump/A1-liveview.BIN`）：

| 读点 | 值 |
|---|---|
| `0x05F8D794` out0 15 B | `ff f9 ff bf ff ff ff ff ff ff ff 9f ff ff ff` |
| 逐位与 | `0x99` |
| `0x05EC4140`（mask 缓存） | `0x99` ✅ |
| `0x05EC4144`（UI 模式缓存，out0/out1） | `0x1 / 0x1` |

⇒ `mask=0x99` 解出来：bit7=1（master on）、bit4=1（PIC1）、bit0=1（A 想开）、bit3=1（UI 模式有效）；bit5/6=0（PIC2、B/C 关）。**这是"真机 liveview 状态下 A/B/C 应为关"的独立旁证**。

### 3.3 影子块：`0x05EE5DE4 + idx*0x400`（`[A]`）

`idx` 来自 `0x043352EC + out*8` 的 `u16`：静态表 out0→`0`、out1→`1`、out2→`2`、out3→`0`（`0x043352EC: 00 00 00 00 00 00 00 00 01 00 ...`）。

真机 dump 里 out0 块（`0x05EE5DE4`）的关键字：

| 偏移 | 值（A1-liveview） | 含义 | 等级 |
|---|---|---|---|
| `+0x04c` | `0x10001400` | 叠层 A 影子字；使能位 0/0x10/0x20/0x40/0x80 全 0 ⇒ **A 关** | A |
| `+0x0ac` | `0x10001400` | 叠层 B，关 | A |
| `+0x10c` | `0x10001400` | 叠层 C，关 | A |
| `+0x120` | `0x19DB0800` | **UI 平面源地址 = 0x09DB0800 = OSD1 = 我们的帧 F** | A |
| `+0x124` | `0x19DB0800` | 第二缓冲地址 | A |
| `+0x130` | `0x50` | 步长/64（`0x50*0x40=0x1400=5120` = 真机 stride） | A |
| `+0x134/+0x138` | `0x360 / 0x1E0` | 864×480 = 真机面板 | A |
| `+0x190` | `0x1A1` | UI 平面模式字（使能位 0x01/0x100 已置） | A |

`0x19DB0800` 在 dump 里只出现 4 次：块 `+0x120/+0x124` 和平面表 `0x05F8D89C/+0x8A0`。`M-menukey.BIN` 里同一组地址是 `0x19A2C800`（OSD0）——**这正是 swap 的两块前后缓冲在轮换**。

**⇒ UI 平面（v[7]）就是扫描输出我们画面的平面。关它 = 关我们自己。这与上游 GX80 `disp.h:12` 的模型一致（UI plane = plane D，显示 F；A/B/C = 在 UI 平面之上的颜色表叠层，直方图/水平仪等）。**

### 3.4 符号级确认：这就是 `AVIO_PLANE_SetVisibility` 家族（`[A]`）

固件保留了大量日志串（PC 相对 `adr`，所以按 u32 字面量搜不到）：

| 字符串 | 地址 | 引用它的 `adr` | 所在函数 | 判定 |
|---|---|---|---|---|
| `"AVIO_PLANE_SetVisibility(): skip output monw"` | `0x0406C714` | `0x0406C4AE` | **`0x0406C47C`** | = `AVIO_PLANE_SetVisibility` |
| `"AVIO_PLANE_SetGfxDisplayArea(output:%d, area_count:%d)"` | `0x0406C74C` | `0x0406C55E` | **`0x0406C552`** | = `AVIO_PLANE_SetGfxDisplayArea` |
| `"AVIO_PLANE_GetVisibility(): skip output monw"` | `0x0406C788` | `0x0406C63C` | `~0x0406C5F2` 之前 | = `AVIO_PLANE_GetVisibility` |
| `"AVIO_PLANE_SetVisibility AVIO_PLANE_SET_BLOCK_INIT visible"` | `0x041D1E94` | `0x041D1B4A` | LCD 序列 | SET_BLOCK 调用点 |
| `"… SET_BLOCK_INIT unvisible"` | `0x041D2310` | `0x041D2060` | LCD 序列 | SET_BLOCK 调用点 |

调用链（全部 `[A]`）：

```
0x0406C47C  AVIO_PLANE_SetVisibility(out=r0, layer=r1, value=r2, wait=r3, sync=[sp])
  ├─ 0x0405EF06(&out)                      ; 输出合法性检查（失败 -> 打 "skip output monw"）
  ├─ table[out*15 + layer] = value         ; 0x0406C4D8..0x0406C4E8（layer>0xd 夹到 0xe）
  ├─ 0x0406C386(out)                       ; AND(15 B) -> mask
  └─ 0x0406C528  builder(out, mask, 0)
        └─ 0x0406C368  bl 0x0407F9AA      ; ★ 我们的钩点
0x0406C552  AVIO_PLANE_SetGfxDisplayArea(out, mode)
  ├─ *(u32*)(0x05EC4144+out*4) = mode      ; 1/2/3/4
  └─ 0x0406C58E  builder(out, 0, force=1)  ; 用缓存 mask 重放
0x0406C5F2  wrapper(out, layer, value, wait)
  ├─ 0x040E8618(out) -> sync flag
  └─ 0x0406C612  bl 0x0406C47C
```

⇒ `0x0406C368` 不是"某个未知 wrapper"，它就是 **`AVIO_PLANE_SetVisibility` 内部的 apply 点**；钩 `0x0407F9AA` = 钩住可见性总闸的最终硬件写路径，与上游 NOVA 的 `VIS_SITE/VIS_APPLY` 同构。**这正是 lead 要找的"GX9 侧可见性总闸"。**

---

## 4. 「模式 0 = 关」的适用范围（重要）

| 字段 | 模式 0 的效果 | 证据 | 我们该不该碰 |
|---|---|---|---|
| `v[4]`（A） | 清 `0x01/0x10/0x20/0x40/0x80` → 关 | §2.2 + unicorn（`0x10001411 → 0x10001400`） | ✅ 冻结期间强制 0 |
| `v[5]`（B） | 同上 | 同上 | ✅ |
| `v[6]`（C） | 同上 | 同上 | ✅ |
| `v[7]`（UI 平面） | 清 `0x01/0x100` → **UI 平面关 = 我们的画面黑** | §2.3 + unicorn（`0x1A1 → 0x0A0`）+ §3.3 源地址 | ❌ **绝不碰** |
| `v[1]`/`v[2]`/`v[3]`（master/PIC1/PIC2） | — | §2.1 | ❌ 不碰（会把主画面关掉） |

**结论**：`v[4..6]=0` 是"只关三层叠层、保留 UI 平面（我们自己的合成内容）"的**精确**操作。上游 GX80 的 `disp_vis_hook` 做的正是同一件事（`v[4]=v[5]=v[6]=0`，并额外用 `VIS_DMODE` 兜底 `v[7]`）。GX9 上我建议**连 `v[7]` 兜底也不做**（见 §6 风险 3）。

---

## 5. 这层到底管不管"对焦点网格/四箭头"？

### 5.1 结论：**不能确定**（C），但排除法给出强假设（B）

- 已确认：`v[4..6]` 是三个独立叠层的**使能模式**；`0x05EE5DE4+0x4c/0xac/0x10c` 是它们的影子字。
- 已确认：UI 平面（`v[7]`）显示的是我们那块帧 F（`+0x120 = 0x19DB0800`）。
- 真机现象：冻结期间按键，相机在**我们画面之上**显示网格/箭头 ⇒ 这些像素**不在被冻结的 swap 帧里**，只能来自另一条扫描输出路径（叠层/另一个平面），或者来自"固件直接写 F 的像素"。
- 若是前者，候选就是 A/B/C（本块里唯一的三个叠层）；若是后者（GUI 任务直接写 F），关可见性**不会**让它们消失——只能靠 REPAIR 覆盖。
- 11 份含显示块的真机 dump 里 A/B/C 模式始终是 0（`0x10001400`），**没有抓到"网格出现时 A/B/C 被置 1"的那一刻**；因此不能把假设升级为事实。

### 5.2 区分性实验（按风险从低到高）

| # | 实验 | 只读？ | 判据 | 若成立说明 |
|---|---|---|---|---|
| **E1** | 钩 `0x0407F9AA` 入口，**只记录** `v[0..10]` + tick（不改任何值），冻结后按方向键召出网格 | ✅ 只读 | 网格出现前后是否出现新的 applier 调用；`v[4]/v[5]/v[6]` 是否从 0 变 1 | 有调用且模式变化 ⇒ 网格在 A/B/C（假设升级为 A）；**无调用** ⇒ 网格不走可见性路径（转 REPAIR/其他层） |
| **E2** | armed：只把 `v[4..6]` 清零（本模块），再按方向键 | ❌ 写寄存器（可立即 disarm/回放） | 网格消失、我们的画面还在 ⇒ 成功；网格还在 ⇒ 不是 A/B/C；**我们的画面也黑了** ⇒ 立即怀疑 `v[7]` 被固件自己关了（记录 `v[7]` 日志） | — |
| **E3** | 单层隔离：只清 `v[4]`，再只清 `v[5]`，再只清 `v[6]` | ❌ | 哪一层让网格/箭头消失 | 定位到具体层（A/B/C） |
| **E4** | 冻结期间读影子字 `0x05EE5DE4+idx*0x400+{0x4c,0xac,0x10c}` 前后对比 | ✅ 只读 | 网格出现时哪个字的 `0x01` 位被置 1 | 与 E1/E2 交叉验证 |
| **E5** | 平面表探针：读 `0x05F8D890 + slot*0x44`（slot 0..3）的 `{out,sel,addr,stride,w,h}` | ✅ 只读 | 按键后是否出现 `sel≠6` 的新记录/源地址 | 若出现 ⇒ 存在独立 OSD 平面，§7 的备选方案才成立 |

E1 的落地方式：在 `0x0407F9AA` 入口用**只读日志桩**（保存 r0/v 指针 → 拷 11 个字到日志环 → 原样重放 prologue → 跳 `0x0407F9AE`），零状态修改、可随时卸载；E1 不需要 arm。

---

## 6. 最小风险实现（已写码 + 离线验证）

### 6.1 方案

- **钩点**：`0x0407F9AA` 入口，4 字节 `10 b5 ce b0`（`push {r4,lr}; sub sp,#0x138`）→ `b.w` 到近端 28 B stub（`0x03E9F0C8`，loader 槽 padding）。
- **stub**：保存 `r0-r3,r12,lr` → `blx op_vis_filter` → 恢复 → 重放被顶掉的 4 字节 → `b.w 0x0407F9AE`。SP 保持 8 字节对齐（`push.w` 6 寄存器 = 24 B）。
- **C 函数 `op_vis_filter(v)`**：仅在 `installed && armed` 时：
  1. `v==NULL || (uintptr_t)v&3` → 不动，计数；
  2. `v[0] > 1`（非 LCD/TV 输出）→ 不动；
  3. `v[1]==0`（输出正在被关）→ 不动；
  4. 把 `v[0..10]` 存进 `saved_v[out]`（退出回放用）；
  5. `v[4]=v[5]=v[6]=0`；**不碰 `v[7]`**。
- **进入**：`op_install()`（字节校验→写 stub 字面量→`code_patch`→回读）→ `op_arm()`。
- **退出**：`op_disarm(replay)`：先 `armed=0`；若 `replay`，取固件锁 `0x13`（`0x0406C278/0x0406C6D6`），用保存的 11 字记录调一次 `0x0407F9AA`（此时入口 patched，stub 直通），释放锁。再 `op_uninstall()` 把 4 字节还原（只还原自己的 patch）。
- **失败即放弃**：`op_install` 有 6 个拒绝码（stub 不在 `0x03E9F0C8` / 入口 4 字节不符 / 续点 `0x0407F9AE` 不是 `04 46` / stub 字面量非 0 / B.W 超 ±16 MiB / 回读不符）；任何一条都**一个字节都不写**。运行时 `v[0]>1`、未对齐、`v[1]==0` 一律直通。

### 6.2 dcache / 一致性

- `v[]` 是**调用者自己的栈**，同一核读写；hook 只改这 11 个字，**不需要 dcache 清理**（固件紧接着就读它）。
- 影子字 `0x05EE5DE4+…` 由固件自己的叶子里写，本模块**不直接写**，不存在与显示 DMA 的 cache 竞争。
- 只有 **code patch 与 stub 字面量**需要 `op_plat_code_patch()`（写 + dcache clean + icache invalidate + dsb/isb）；README 写明这个契约。
- 不碰 flash、不碰 `0x70` 写命令、不碰 `0x40000000`。

### 6.3 三个风险（交付时要一起说）

1. **归属风险（最大）**：A/B/C 不一定就是网格/箭头所在的层。若网格是 GUI 任务直接画进 F 的，关可见性**看不到任何变化**（E1 会先告诉我们）。缓解：先做 E1 只读日志，确认有 applier 调用再 arm。
2. **"自己黑屏"风险**：`v[7]` 是 UI 平面（= 我们的帧）。本模块不碰它；但**固件自己**在屏幕转场时会临时关 UI 平面（上游 GX80 注释明确写了 "the firmware hides the UI plane at screen transitions"）。若冻结期间发生转场，我们可能黑屏而**不是我们改的**——需要日志记录 `v[7]` 与 `+0x190`。可选兜底（默认关闭）：`v[7]==0 && v[1]==1` 时用 `*(u32*)(0x05EC4144+out*4)`（1..3）恢复；**不建议默认开**，因为缓存可能是旧的。
3. **恢复/回放风险**：`op_disarm(1)` 会拿锁 13 回放**最后一次**固件记录；如果相机状态已变，可能瞬时显示旧状态（下一帧固件会纠正）。更保守的是 `op_disarm(0)`（只停过滤，让固件下次可见性变更自己恢复）。另一个风险是**代码 patch 残留**：若卸载时入口字节已不是我们的 B.W（别人改过），`op_uninstall` 拒绝还原——需要载荷的 journal 机制配合。

### 6.4 与"只放行一个完整帧再交还"的关系

上游的退出顺序是"停过滤 → 放行一个完整帧 → 交还"。本模块的 `op_disarm(replay)` 应放在**停过滤之后、放行那一帧之前**；这样交还的那一帧里 A/B/C 已按固件原值恢复，不会出现"交还后叠层还关着"的半状态。**具体顺序由 lead 的集成决定，本模块不主动调 swap。**

---

## 7. 备选方案：把 OSD 平面源改指空白缓冲（不实现）

### 7.1 已核实的部分（`[A]`）

| 事实 | 证据 |
|---|---|
| `AVIO_PLANE_SetOsdDisplaySource = 0x0405F50E` | 序言 `2d e9 f0 4f / af b0`；唯一 `bl` 调用者 `0x047F41D4`（`kit/callsites.py`）；函数自证日志串 `"AVIO_PLANE_SetOsdDisplaySource() out:%d layer:%d … addr:0x%08x"` @ `0x04444B1C` |
| 记录 `0x40` B（不是 Gfx 的 `0x44`） | `0x0405F51A: 40 21  movs r1,#0x40` + `0x0405F51E: 1c a8  add r0,sp,#0x70` + `0x0405F520: 55 f1 ca eb  blx 0x41B4CB8`（bzero 0x40） |
| 源地址在描述符 `+0x8`（`0x0405F52A: a3 68 ldr r3,[r4,#8]`） | 与 `osd-publish.md` 的 `s[2]` 一致 |
| **不是每帧调用** | 全固件只有 3 个静态调用点碰 SetGfx/SetOsd（`0x047F41D4`、`0x047F2032`、`0x047F328C`），全在显示模式建立/提交路径；`osd-publish.md` 亦独立得出同结论 |
| 平面表记录（Gfx，sel=6） | `0x05F8D890`：`{out=0, sel=6, addr=0x19DB0800, addr2=0x19DB0800, sq=0x50, w=0x360, h=0x1E0}`；dump 里与 `0x05EE5DE4+0x120` 一致 |

### 7.2 为什么现在不能推它（`[B/C]`）

- **11 份含显示块的 dump（含 menu / down / up / AE-lock）里，平面表 `0x05F8D890` 的 slot 1..3 全 0**；整个 1 MB 窗口里带 `0x19……` 的源地址只有 4 处（Gfx 的 `+0xc/+0x10` 与影子块 `+0x120/+0x124`）。**没有观测到独立的 OSD 平面源记录**——如果网格/箭头走 OSD 平面，它在我们抓的 11 份状态里没有被编程。
- 因此"改指空白缓冲"缺少**目标平面/目标槽位**的实证；sel 值（`0x12/0x13/0x14`?）与记录布局只能从 Gfx 的 `0x44` 外推，**不能在 GX9 上确认**。
- 空白缓冲必须是显示引擎能读的物理连续内存（尺寸 ≥ 864×480×bpp、对齐、格式匹配）。给错地址的后果是**显示 underflow/花屏**，比"多一层 OSD"更糟；而且相机可能等垂直同步（`0x047F41C6` 附近的 `bl 0x047F2440` 是同步点），把源改没可能导致提交路径卡住。
- 与"我们冻结的那块帧"的冲突：Gfx 平面源（sel=6）已被 planepin 钉住；OSD 平面是**另一条记录**，理论上不冲突——但在没有观测到该记录之前，无法证明。

**结论**：作为 E5 的实验分支保留（先只读探针找 OSD 平面记录），**不写进交付代码**。若 E5 能抓到 `sel≠6` 的记录与它的每帧/每次提交更新，再按"钩 `0x0405F50E` 入口改描述符 `+8`、卸载时写回原值"实现；风险与 planepin 的 P1 同级。

---

## 8. 离线验证（unicorn，真字节）

`python out/osdplane/test_applier_unicorn.py` → **13 assertions passed**。跑的是：真 builder `0x0406C2B2` → 真 applier `0x0407F9AA` → 4 个真叶子；只把 ARM NEON memset `0x041B4CB8` 用 Python 实现、两个面板探测 `0x0405F2E6/0x0405F2CC` 打桩（`movs r0,#0; bx lr`）。初始影子块取自 `A1-liveview.BIN`。

| 用例 | 结果（A/B/C/UI） | 断言 |
|---|---|---|
| stock | `10001400 / 10001400 / 10001400 / 000001A1` | 初始值 |
| `builder(mask=0x99, force=0, cache=0xFF)` | `10001411 / 10001400 / 10001400 / 000001A1` | mask bit0 → A 模式 1（置 `0x01|0x10`） |
| **`builder + hook v[4..6]=0`** | `10001400 / 10001400 / 10001400 / 000001A1` | **A/B/C 保持关、UI 平面不受影响** |
| `builder(mask=0x91)`（bit3=0） | `10001411 / 10001400 / 10001400 / **000000A0**` | **v[7]=0 清 UI 使能位（自己黑屏的风险证据）** |
| `builder(out=1, mask=0x99)` | `… / UI=00000101` | TV 输出路径 |
| `applier v4..6=(0,0,0) v7=1` | `10001400… / 000001A1` | 直调 |
| `applier v4=1,v5=v6=0` | `10001411 / 10001400 / 10001400` | **单层粒度** |
| `applier v7=2 / v7=3` | `000003A1 / 00000FA1` | UI 模式 2/3 的位语义 |

C 片段编译：`tools/llvm/bin/clang.exe --target=armv7a-none-eabi -march=armv7a -mthumb -c port/gx9/osdplane/osdplane.c -o /tmp/osdplane.o` → **COMPILE-OK**（3,732 B 对象）。stub 汇编后 `.stubv` = **28 B**（`0x1c`），字面量在 `+0x18`，与 `OP_STUB_LIT_OFF` 一致。

---

## 9. 证据总表（关键地址）

| # | 地址 | 字节 | 反汇编 | 结论 | 等级 |
|---|---|---|---|---|---|
| 1 | `0x0407F9AA` | `10 b5 ce b0 04 46` | `push {r4,lr}; sub sp,#0x138; mov r4,r0` | applier 入口；单指针参数 | A |
| 2 | `0x0407F9D4..FA18` | 见 §2.1 | `ldr [r4,#n]; str [sp,#m]` | 11 字段 → 4 子记录 | A |
| 3 | `0x0407FA22` | `e6 f7 c9 fb` | `bl 0x040661B8` | A/B/C 叶子 | A |
| 4 | `0x0407FA28` | `e6 f7 66 fd` | `bl 0x040664F8` | UI 叶子 | A |
| 5 | `0x0407FA34` | `40 f6 8c 20` | `movw r0,#0xA8C` | 返回值 0xA8C | A |
| 6 | `0x040661C8/CC` | `05 eb 84 21 ca 6c` | `add.w r1,r5,r4,lsl #10; ldr r2,[r1,#0x4c]` | 块基址 + A 字 | A |
| 7 | `0x04066200/08` | `22 f0 01 02 / 22 f0 10 02` | `bic #1 / bic #0x10` | 模式 0 清使能 | A |
| 8 | `0x0406620E/18` | `42 f0 01 02 / 42 f0 10 02` | `orr #1 / #0x10` | 模式 1 置使能 | A |
| 9 | `0x0406646A/70/7A` | `ca 64 / c1 f8 ac 20 / c1 f8 0c 21` | `str [r1,#0x4c] / #0xac / #0x10c` | 写回 | A |
| 10 | `0x0406653C/42` | `21 f0 80 71 / 41 f4 80 71` | `bic #0x100 / orr #0x100` | UI 使能对 | A |
| 11 | `0x040665F4` | `c3 f8 90 11` | `str.w r1,[r3,#0x190]` | UI 模式字落点 | A |
| 12 | `0x0406C2CA` | `02 d0` | `beq 0x406C2D2` | force==1 → 用缓存 mask | A |
| 13 | `0x0406C34E` | `5a f8 25 00` | `ldr.w r0,[sl,r5,lsl #2]` | v[7] 来自 `0x05EC4144` | A |
| 14 | `0x0406C368/36C` | `13 f0 1f fb / 0b f8 05 40` | `bl 0x0407F9AA; strb r4,[fp,r5]` | 唯一调用者 + mask 缓存 | A |
| 15 | `0x0406C388/38A` | `e1 4c / c0 eb 00 13` | `ldr r4,[pc,#0x384]; rsb r3,r0,r0,lsl #4` | 策略表 `0x05F8D794`、15 B/输出 | A |
| 16 | `0x0406C4AE` | `a6 a1`（adr r1,#0x264） | `adr r1,0x0406C714` | 函数 `0x0406C47C` = `AVIO_PLANE_SetVisibility` | A |
| 17 | `0x0406C55E` | `adr` | `0x0406C74C` | 函数 `0x0406C552` = `SetGfxDisplayArea` | A |
| 18 | `0x0406C714` | ASCII | `"AVIO_PLANE_SetVisibility(): skip output monw"` | 符号自证 | A |
| 19 | `0x045566A0` | `00 00 00 00 0f d8 72 04` | `{id=0, ptr=0x0472D80F}` | `SET_OSDDSPMODE` 表项 | A |
| 20 | `0x05EE5DE4+0x120` | `00 08 db 19` | — | UI 平面源 = `0x09DB0800` = F | A |
| 21 | `0x05F8D794`（dump） | `ff f9 … 9f ff ff ff` | — | AND = `0x99` = mask 缓存 | A |

---

## 10. 未定位 / 不能确定

1. **网格/四箭头属于哪个平面** —— 未定位（§5）。E1 是零风险第一刀。
2. **`SET_OSDDSPMODE` 的实现** —— 未定位。它只是 `{id=0,name}` 表项（`0x045566A0`），同组是 `SET_OSDPC/SET_OSDMSG/CLEAR_OSDMSG/SET_OSDMD`，看起来像**服务/调试命令组的 OSD 子命令**（id 0..5）；在 program/postboot 里没有找到按 id 分派的实现函数。它可能是一条可通过 USB/服务接口发送的命令，但**协议与入口未定位**，不作为方案。
3. **`v[8]`/`v[9]`/`v[10]` 语义** —— 仍只是"第二使能位/恒 0/常量 2"（T147 同结论），本方案不使用。
4. **A/B/C 三层的具体内容**（哪层画网格、哪层画箭头、哪层画水平仪）—— 未定位；E3 单层隔离可回答。
5. **影子块 `+0x4c` 高位的含义**（`0x10001400` 的 bit28/bit12/bit10）—— 未定位；不影响"模式 0 清使能位"的结论。

---

## 11. 给 lead 的三句话

1. **证据最强的是可见性方案**：`0x0406C47C`（`AVIO_PLANE_SetVisibility`）→ `0x0406C2B2`（builder）→ `0x0407F9AA`（applier）已经符号级+指令级闭环；applier 的 `v[4]/v[5]/v[6]` 是三个可独立关闭的叠层，`v[7]` 是**我们自己的 Gfx/UI 平面**（`+0x120 = 0x19DB0800`），绝不能碰。
2. **可落地的最小实现**已写：`port/gx9/osdplane/`（钩 `0x0407F9AA`，armed 时清零 `v[4..6]`，退出回放恢复，6 道 fail-closed），C 编译通过、13 条 unicorn 断言通过；**先用 E1 只读日志确认网格是否经过这个 applier，再 arm**。
3. **备选（OSD 源改空白）暂不推**：`0x0405F50E` 的身份已确认且不是每帧调用，但 11 份 dump 里没有独立 OSD 平面源记录；需要 E5 只读探针先抓到 `sel≠6` 的记录，否则改源地址是拿显示引擎赌。
