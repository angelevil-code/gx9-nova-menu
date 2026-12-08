# GX9 surface 描述符猎取（panel 分辨率 · 字段偏移 · 候选）

> 2026-12-06 · NOVA-GX9 · 角色：surface 描述符猎手
> 只读输入：`out/ramdump/GX9RAM3.BIN`、`out/ramdump/GX9RAM_full.BIN`、`out/gx9_dec/*.bin`（31 段明文）、
> `out/ghidra/gx9_b3e8/functions.json`（program 基址 `0x03E80000`）、`out/ghidra_pb/gx9_pb1/functions.json`（postboot1 基址 `0x00C40000`）。
> 新增（仅三件）：`port/gx9/find_surface.py`、`out/surface_candidates.tsv`、本文件。
> **未改** `repo/`、`build/gx9/tree`、台账、任何既有产物。标注：`[O]` 直接观测、`[D]` 机械推导（反汇编/数据流）、`[I]` 推断。

---

## 0. 一页纸结论

| 问题 | 答案 | 置信 |
|---|---|---|
| GX9 面板原生分辨率 | **864 × 480**（16:9 TFT；`1240k dots` = 864×480×3 = 1,244,160，与官方规格数字逐位吻合） | 中高（0.80） |
| 显示子系统实际 scanout 尺寸 | **864 × 480**，从 **1280 × 720 × 4B** 的渲染面里按 **stride 5120** 取 | **高（0.95，反汇编+数据流+真机 dump 三方一致）** |
| `720 × 480` 是什么 | GX80 的面板尺寸，也是 GX9 的**3:2 取景图像区**（mode 表 `+0x20/+0x24`），**不是** GX9 的 scanout 尺寸 | 高 |
| 1240×930 OLED？ | **不成立**：全固件 36 段里没有 1240/930 的几何常量，也没有 OLED 相关路径。GX9 是 3.0" 1240k-dot TFT | 高（否定） |
| 帧缓冲在哪 | **物理 `0x09A2C800` 与 `0x09DB0800`**（差 `0x384000` = 1280×720×4），句柄形式 `0x19A2C800` / `0x19DB0800` | **高** |
| 为什么以前找不到 | 这两块**都在 dump 窗口外**：`GX9RAM3` 第二块是 `0x09000000 + 10 MiB`，止于 `0x09A00000`，**离 B 缓冲起点还差 0x2C800（182,272 B）** | **高（决定性解释）** |
| 描述符候选 | 3 个强候选（1 个 screen entry + 2 个 surface record）+ 1 个 plane 记录；另有 3 个明确排除项 | — |
| 最可信 | **`0x07F98198`（surface record）← `0x07F98248+0x2c`（SCR_LCD）**；旁证 `0x05F8D890`（plane 记录，指向同一缓冲） | **高** |

---

## 1. 面板分辨率：怎么定下来的

### 1.1 先用官方规格把数量级钉住

- 官方/零售规格：3.0" (7.5 cm)、**1240k dots**、3:2 aspect、TFT 触摸屏（[Panasonic DC-GX9 规格页](https://www.panasonic.com/tr/consumer/dijital-fotograf-akineleri-ve-video-kameralar/lumix-g-mikro-sistem-fotograf-makineleri/dc-gx9n.html)、[apotelyt GX9 LCD](https://apotelyt.com/camera-specs/panasonic-gx9-lcd-resolution)）。
- 同代 GX80/GX85 是 **1040k dots**，其面板是 **720×480**（`repo/developer/src/disp.c`、`reports/osd-hunt.md:§1.3`）。
  两条对照说明松下这里的 "dot" = **3 个子像素/像素**：
  - 720×480×3 = 1,036,800 ≈ **1040k**（GX80）✓
  - **864×480×3 = 1,244,160 ≈ 1240k**（GX9）✓
  - 720×480×3 只有 1040k，**解释不了 GX9 的 1240k**；而 864×480 是唯一能精确对上 1240k 的标准分辨率。
- `1240×930`、`1280×720` 当像素数都不成立：1280×720×3 = 2.76M（DPReview 读者也指出过这条换算错误，见 [DPReview 讨论](https://1.img-dpreview.com/reviews/panasonic-lumix-dc-gx9/8?comments=3#3)）。

### 1.2 固件里的显示几何函数（硬证据）

`FUN_00c42042` @ **`0x047F2042`**（postboot1，600 B，11 个 caller）按"显示输出模式"填写一个几何结构：

```asm
047f2046: movw r2, #0x360      ; 864
047f204a: strh r2, [r1, #4]
047f204c: movw r7, #0x1e0      ; 480
047f2050: strh r7, [r1, #6]
...
047f2086: movw r8, #0x500      ; 1280
047f208a: ...
047f20a2: tbb  [pc, r0]        ; 13 个输出模式
...
; case 0（默认 / mode word == 0，LCD）：
047f20b4: strh.w r8, [r1, #8]  ; +0x08 = 1280   render w
047f20b8: movw r0, #0x2d0      ; 720
047f20bc: strh r0, [r1, #0xa]  ; +0x0a = 720    render h
047f20be: movw r2, #0x360      ; 864
047f20c2: strh r2, [r1]        ; +0x00 = 864    display w
047f20c4: strh r7, [r1, #2]    ; +0x02 = 480    display h
047f20c6: strh r0, [r1, #4]    ; +0x04 = 720    image w
```

其余 case 与"外接输出"一一对应，正好解释这张表是什么 `[D]`：

| case | display (+0/+2) | image (+4/+6) | render (+8/+0xa) | 解释 |
|---|---|---|---|---|
| **0（live: `[0x07DF53F4]=0`）** | **864×480** | 720×480 | 1280×720 | **LCD** |
| 2 | 720×480 | 720×480 | 720×480 | NTSC TV out |
| 3 | 720×576 | 720×576 | 720×576 | PAL TV out |
| 6 | 1280×720 | — | 1280×720 | HDMI 720p |
| 7–9 | 1920×1080 | — | 1920×1080 | HDMI 1080p |
| 12 | 2048×1080 | — | 2048×1080 | 2048 输出 |

dump 时刻的模式字 `[0x07DF53F4] = 0`（`0x07DF53F0: ffffffff 00000000 …`）`[O]`，即相机当时就在 **case 0 = LCD**。
若 LCD 是 720×480，case 0 的 display 就该是 720×480（像 case 2 那样）；它不是。

### 1.3 数据流：display 尺寸 = 送进显示控制器的 plane 源尺寸

```
; (a) 写法一：把几何抄进 mode 表项  0x07F98248 + idx*0x38
047F2748  bl 0x47F2042            ; 填 sp 里的几何
047F2788  ldrh r6,[sp]    -> str [entry+0x18]   ; 864
047F278E  ldrh r6,[sp,#2] -> str [entry+0x1c]   ; 480
047F2794  ldrh r6,[sp,#4] -> str [entry+0x20]   ; 720
047F279A  ldrh r6,[sp,#6] -> str [entry+0x24]   ; 480

; (b) 同一条几何直接喂给 surface/plane
047F270A  r0 = [r5+0x24] (mode); r1 = sp+8; bl 0x47F2042   ; 864,480,720,480,1280,720 写进 sp+8..
047F2716  r2 = [sp+8] (=864)   r3 = [sp+0xa] (=480)
047F272A  bl 0x47F2396          ; 建 surface(1280,720) + 设 plane 源
047F23E4  mov r0, r7            ; r7 = [entry+0x30] = 1280
047F23E8  bl 0x4809F30          ; create_surface(1280, 720, rec)
047F2418  strh r0,[r5,#0xc]     ; stride = width*4 = 5120
047F241C  str  r5,[r4,#0x2c]    ; screen_entry+0x2c = surface record
047F2424  mov  r2, sl (=480) / mov r1, fp (=864)
047F2428  bl   0x47F1FCA        ; -> 0405F850 struct +0x18/+0x1c
```

而同一个 `0x047F2396` 用 mode 表 `+0x30/+0x34`（1280×720）去建 GPU 渲染面：

```asm
047f23b4: movw r2, #0xffc0           ; 64B 对齐掩码
047f23bc: ldrsh.w r0, [r6, #0xc]     ; [0x07DF53DC] = 4  (4 B/px)
047f23c0: ldr  r1, [r4, #0x30]       ; 1280
047f23c6: ands r1, r2                ; (1280*4+63) & ~63
047f23c8: sdiv r0, r1, r0            ; -> 1280
047f23d2: ldrh r0, [r4, #0x34]       ; 720
047f23d4: adds r0, r0, #7
047f23d6: bic  r0, r0, #7            ; -> 720
047f23e4: mov  r0, r7                ; w = 1280
047f23e6: mov  r2, r5                ; surface record
047f23e8: bl   0x4809F30             ; create_surface(1280, 720, rec)
```

**结论**：GX9 的 LCD 是 **864×480**；GPU 在 **1280×720×4B** 的面里画，显示控制器按 **stride 5120** 取 **864×480** 扫描输出。
`720×480` 是 3:2 取景图像区（也是 GX80 的面板尺寸），不是 GX9 的 scanout。

### 1.4 残留的不确定（必须说清）

官方文案写 "3:2 aspect"，而 864×480 = 16:9。两条口径互相冲突。我的判断：

- "3:2" 更像是**取景图像区**（720×480）或模块玻璃尺寸的写法；
- 固件的 **display 尺寸 864×480** 是显示控制器真正扫描的窗口，且与 `1240k dots` 的算术逐位吻合；
- 若最终证明面板是 720×480，那也只是"控制器 864→720 缩一刀"，**scanout 源窗口仍是 864**，不影响 §2 的任何字段偏移，只影响画图时的可见宽度。

**一枪定死的实验（§5-A）**：dump `0x09A2C800` 起 0x384000 B，按 `864×480 @ stride 5120` 和 `720×480 @ stride 5120` 各渲染一张。
864 能出完整 UI（右边 720..864 有内容、且没有横向重复/裁切）就是 864 面板；若 720 之后恒为黑/恒定填充，则面板 720。

---

## 2. 描述符字段偏移（全部有反汇编依据）

### 2.1 Surface record（表面记录，`0x18` B）——`sub_04809F30`

创建函数（postboot1 `+0x19F30`，本报告按 `0x047F0000` 口径写作 `0x04809F30`）：

```asm
04809f30: push.w {r4,r5,r6,r7,r8,sb,sl,lr}
04809f34: mov  sb, r0              ; param0 = width
04809f38: mov  sl, r1              ; param1 = height
04809f3a: mov  r4, r2              ; param2 = surface record *
...
04809fac: mov  r2, r5
04809fae: ldrd r0, r3, [r6, #4]    ; r6 = 0x07DF5BE8 (display state)
04809fb4: bl   0x481575e
...
04809fbc: movw r0, #0x1121         ; 请求 GPU 分配
04809fca: movw r0, #0x1131
04809fd0: strd r7, r5, [r4]        ; +0x00 = alloc handle, +0x04 = surface id
04809fd4: strh.w sb,  [r4, #8]     ; +0x08 u16 width
04809fda: strh.w sl,  [r4, #0xa]   ; +0x0a u16 height
04809fde: strh.w r8,  [r4, #0xc]   ; +0x0c u16 (创建时 0；后由 047F2418 写 stride)
04809fe2: bl   0x4809F10           ; 驱动命令 0xE010 -> 当前前台索引
04809fe6: strh  r0,   [r4, #0xe]   ; +0x0e u16 index 0/1
04809fea: bl   0x4809EF0           ; 驱动命令 0xE011 -> 缓冲地址
04809fee: str   r0,   [r4, #0x10]  ; +0x10 u32 buffer A
04809ff2: bl   0x4809ED0           ; 驱动命令 0xE012 -> 缓冲地址
04809ff6: str   r0,   [r4, #0x14]  ; +0x14 u32 buffer B
```

`+0x0c` 的 stride 由 `0x047F2418` 补写（`r0 = smulbb(1280, 4) = 5120`）：

```asm
047f2418: strh r0, [r5, #0xc]      ; surface+0x0c = stride = width*4
047f241c: str  r5, [r4, #0x2c]     ; screen_entry+0x2c = surface
```

| 偏移 | 类型 | 含义 | 依据 |
|---|---|---|---|
| `+0x00` | u32 | 分配句柄 | `strd r7,r5,[r4]` |
| `+0x04` | u32 | surface 句柄/对象（驱动返回；dump 里是 `0x0977A200`） | `strd r7,r5,[r4]` |
| `+0x08` | u16 | **width** | `strh.w sb,[r4,#8]` |
| `+0x0a` | u16 | **height** | `strh.w sl,[r4,#0xa]` |
| `+0x0c` | u16 | **stride（B）** = width×4 | `strh r0,[r5,#0xc]` @047F2418 |
| `+0x0e` | u16 | **前台索引 0/1** | `strh r0,[r4,#0xe]`（驱动 cmd `0xE010`） |
| `+0x10` | u32 | **buffer A**（bit28 = 总线句柄标志） | `str r0,[r4,#0x10]`（cmd `0xE011`） |
| `+0x14` | u32 | **buffer B**（同上） | `str r0,[r4,#0x14]`（cmd `0xE012`） |

**格式**：记录里没有独立 format 字段；`stride = width*4` 已经把 32 bpp 写死。GX80 侧同一条链的像素格式是 `0xRRGGBBAA`
（`repo/developer/src/emu.py:141`）。plane 记录里另有 `+0x20 = 0x20`（=32），与 32 bpp 一致 `[D]`。

### 2.2 屏幕表项（screen entry）——`SCR_LCD = 0x07F98248`

GX80 的 `SCR_LCD = 0x03DC3058`、`SCR_TV = +0x38`、`+0x2c → 记录 S`（`disp.c:32-33,104-111`）。
GX9 在 dump 里是同一套结构 `[O]`：

```
0x07F98248  SCR_LCD  (+0x38)  0x07F98280  SCR_TV
   +0x2c = 0x07F98198（dump 里 0x07F98274 这个字就是 0x07F98198）
```

代码侧（swap 调用者）：

```asm
047f2e42: ldr r0, [pc, #0x208]   ; [0x047F304C] = 0x07F982C8
047f2e44: subs r0, #0x80         ; -> 0x07F98248 = SCR_LCD
047f2e46: bl 0x47F420A
047f2e56: ldr r0, [pc, #0x1f4]   ; 0x07F982C8
047f2e58: subs r0, #0x48         ; -> 0x07F98280 = SCR_TV
```

### 2.3 swap 漏斗 `0x0480A442`（postboot1 `+0x1A442`）与调用者 `0x047F420A`

```asm
0480a442: ldr  r2, [pc, #0x100]   ; [0x0480A544] = 0x07DF5BFC
0480a444: push {r4,r5,r6,lr}
0480a446: subs r2, #0x14          ; r2 = 0x07DF5BE8 = 显示状态
0480a44a: mov  r5, r0             ; r0 = EGLSurface
0480a44e: ldr  r0, [r2, #4]       ; [状态+0x04] = 当前 surface id (=1)
0480a450: bl   0x047F9CE6
0480a454: mov  r0, r5
0480a456: bl   0x04809F10         ; cmd 0xE010 -> 新索引
0480a45a: str  r0, [r4]           ; *idxp = index
```

调用者：

```asm
047f420a: push {r3,r4,r5,lr}
047f420c: mov  r4, r0             ; r0 = screen entry
047f4214: ldr  r0, [r4, #0x2c]    ; -> surface record S
047f4216: ldr  r0, [r0, #4]       ; S+0x04 = surface id
047f4218: bl   0x0480A442
047f421e: ldr  r0, [sp]
047f4220: strh r0, [r1, #0xe]     ; S+0x0e = 新前台索引
```

这两段同时钉死了 **`S+0x04`（surface 句柄）** 与 **`S+0x0e`（索引）**，并且证明 `SCR+0x2c → S` 这条两跳链在 GX9 上原样存在。
注意 `0x0480A44E` 取的是 **显示状态 `0x07DF5BE8+0x04`（=1）**，不是表面记录的 `+0x04`——两处别混。

### 2.4 `plane_set_source 0x0405F850`（program `+0x1DF850`）

```asm
0405f856: mov  r4, r0             ; r4 = 输入结构
0405f86a: ldr  r1, [r4, #0x1c]    ; +0x1c h
0405f86e: ldr  r0, [r4, #4]       ; +0x04 plane id
0405f878: ldr  r3, [r4, #0x20]    ; +0x20 flag
0405f87a: ldr  r2, [r4]           ; +0x00 mode (0/1)
0405f89c: ldr  r0, [r4]           ; mode
0405f8a0: ldr  r0, [r4, #4]       ; id
0405f8a4: ldr  r0, [r4, #8]       ; +0x08 buffer address
0405f8a8: ldr  r0, [r4, #0xc]     ; +0x0c stride
0405f8aa: adds r0, #0x3f
0405f8ac: lsrs r0, r0, #6         ; (stride+63)>>6  -> 64B 单位
0405f8b0: ldr  r0, [r4, #0x18]    ; +0x18 width
0405f8b4: ldr  r0, [r4, #0x1c]    ; +0x1c height
0405f8b8: ldr  r0, [r4, #0x10]    ; +0x10 bpp/format
0405f8bc: ldr  r0, [r4, #0x14]    ; +0x14 flags
0405f8d6: ldrd r0,r1,[r4,#8]; add r0,r1     ; mode==1: buf + stride（YUV 平面紧邻）
0405f8e0: lsls r0, r0, #1                   ; mode==1: stride*2
0405f8e6: lsrs r0, r0, #1                   ; mode==1: height/2
0405f98c: ldr  r0, =0x05F8D7D0
0405f98e: movs r2, #0x44
0405f990: adds r0, #0xc0                    ; -> 0x05F8D890
0405f992: add.w r0, r0, r1, lsl #2          ; r1 = id*17 -> +id*0x44，写一条 0x44 B 记录
0405f998: blx  0x41B4D0C                    ; memcpy
```

即 `plane_set_source` 的输入结构：

| 偏移 | 含义 |
|---|---|
| `+0x00` | mode（0 = 单平面 / 1 = 双平面 YUV，宽度翻倍、高度减半） |
| `+0x04` | plane id（本次 = 6） |
| `+0x08` | **缓冲地址** |
| `+0x0c` | **stride** |
| `+0x10` | bpp/format（本次 = 0x20 = 32） |
| `+0x14` | flags（本次 = 1） |
| `+0x18` | **width** |
| `+0x1c` | **height** |
| `+0x20` | 0/1（与 `[显示状态+0xc]` 比对） |

它在 `0x05F8D890 + id*0x44` 写的记录，字段是 `{handle, mode, id, buffer, crop_end, (stride+63)>>6, width, height, bpp, …}`。
真机 dump 里 `0x05F8D890` 就是这套：`{8, 0, 6, 0x19A2C800, 0x19A2C800, 0x50, 0x360, 0x1E0, 0x20, …}` `[O]`
→ stride = `0x50 << 6` = **5120**，width = **864**，height = **480**，buffer = **0x19A2C800**。

> 这一条是"反汇编给偏移 → 回 dump 精确匹配"的决定性一步：`0x50` 这个值只有按"`(stride+0x3f)>>6`"解释才成立。

### 2.5 `avio_plane_colp_init 0x0405F3C8`（program `+0x1DF3C8`）——**不是** surface 描述符

```asm
0405f3c8: ...
0405f3e3: bl  0x041F89E8          ; 取 plane 对象
...
0405f3f6: ldr  r1, [iVar2, #8]    ; 3 个字段 +0x08/+0x0c/+0x0d
0405f3fa: ldr  ..., [iVar2, #0xc]
0405f400: ldr  ..., [iVar2, #0x10]
0405f40e: bl  0x0407F7F8          ; CLUT/gamma 展开（逐项 8 B，写 7 块影子）
```

它读的是 **CLUT 源**（颜色表）而不是几何；与 `reports/palette-consumer.md` 的结论一致：
`0x06291CEC` 的唯一读者、只做 YCbCr+6bit alpha 展开。**本报告不把它当 surface 描述符**（写"未确认"会更含糊，实际是"确认为调色板路径"）。

### 2.6 小结：两族描述符，互相独立

| 族 | 地址 | 谁写 | 谁读 |
|---|---|---|---|
| GPU surface record | `0x07F98198` / `0x07FB9720` | `sub_04809F30`（驱动 cmd `0xE011/0xE012` 取地址） | swap 调用者 `0x047F420A`、`disp` 任务 |
| 显示控制器 plane 记录 | `0x05F8D890` | `plane_set_source 0x0405F850` | AVIO/显示驱动 |

两族**指向同一块缓冲 `0x19A2C800`**，这是最有力的交叉验证 `[O]`。

---

## 3. 候选表（详见 `out/surface_candidates.tsv`）

复现：`python port/gx9/find_surface.py`（结构扫描 + 固定地址回读；只在 dump 里找，不改任何文件）。

| # | 地址 | 类型 | w×h | stride | idx | bufA / bufB（物理） | 差 | 分 | 判 |
|---:|---|---|---|---:|---:|---|---:|---:|---|
| 1 | `0x07F98248` | **screen entry `SCR_LCD`** | 1280×720 | 5120 | 1 | `0x09DB0800` / `0x09A2C800` | 0x384000 | 15 | **最可信入口**（`+0x2c → 0x07F98198`） |
| 2 | `0x07F98198` | **surface record S** | 1280×720 | 5120 | 1 | `0x09DB0800` / `0x09A2C800` | 0x384000 | 13 | **最可信描述符** |
| 3 | `0x07FB9720` | surface record 副本 | 1280×720 | 5120 | 1 | 同上 | 0x384000 | 13 | 模板（`0480A058` memcpy 0x18 B） |
| 4 | `0x05F8D890` | plane 记录（id 6） | 864×480 | 5120 | — | `0x09A2C800` | — | 6 | 交叉验证（同一缓冲） |
| 5 | `0x07F98280` | `SCR_TV`（`SCR_LCD+0x38`） | — | — | — | `+0x2c = 0` | — | 2 | 本 dump 无 TV 面 |
| 6 | `0x09843ED0` | vfmt 几何 | 1280×720 | 5120 | — | 无 | — | 0 | 排除（无缓冲） |
| 7 | `0x07DF5BE8` | 显示状态 | — | — | — | `+0x04 = 1`（surface id） | — | 1 | 排除（不是 surface） |
| 8 | `0x07F98360` | 总线地址表 | 640×360 | — | — | `0xD00xxxxx` | — | 0 | 排除（视频/解码 bus 表） |

字段解释（对 #2/#3）：

```
0x07F98198: 09777670 0977A200   ; +0x00 alloc handle, +0x04 surface id(指针)
0x07F981A0: 02D00500 00011400   ; +0x08 w=0x0500(1280) h=0x02D0(720)
                                ; +0x0c stride=0x1400(5120)  +0x0e idx=1
0x07F981A8: 19DB0800 19A2C800   ; +0x10 bufA=phys 0x09DB0800  +0x14 bufB=phys 0x09A2C800
```

`0x19DB0800 - 0x19A2C800 = 0x384000 = 1280*720*4 = 5120*720` —— 双缓冲严丝合缝。

---

## 4. 最可信的一个

**`SCR_LCD = 0x07F98248` + `surface record = 0x07F98198`**，理由四条：

1. **代码链路闭合**：`0x047F2E42`（`=0x07F982C8-0x80`）→ `0x047F420A` → `[r4+0x2c]` → `0x0480A442` → `*idxp` → `strh [S+0x0e]`。
   与 GX80 `disp.c` 的 `SCR_LCD/SCR_TV/+0x2c/S+0x0e` 逐项同构，且 `SCR_TV = SCR_LCD+0x38` 连间距都一样。
2. **dump 自身对得上**：`0x07F98274`（= `SCR_LCD+0x2c`）里存的就是 `0x07F98198`；`S+0x2c` 位置上的 `0x1400/0x0001` 正好是 `stride=5120 / idx=1`。
3. **两族描述符互证**：GPU 侧 `S+0x14 = 0x19A2C800`，显示控制器侧 plane 记录 `+0x0c = 0x19A2C800`，两条独立链路指同一块内存。
4. **几何自洽**：`+0x384000` 的帧距 = `stride(5120) × height(720)` = `w*h*4`；`stride = width*4` 由 `0x047F2418` 直接算出。

**缓冲（物理）**：前台 `0x09DB0800`（`S+0x10`，idx=1），后台 `0x09A2C800`（`S+0x14`）。
按 `disp.c` 的 `front = (idx==1 ? +0x10 : +0x14)`，当前前台 = **`0x09DB0800`**；但两块都在 dump 外，下一步两块都要。

---

## 5. 下一步：dump 哪里 / 做什么实验

### 5.1 为什么以前"找不到像素"

```
已 dump 窗口 B:  0x09000000 .. 0x09A00000   (10 MiB)
后台缓冲 B:      0x09A2C800 .. 0x09DB0800   (0x384000)
前台缓冲 A:      0x09DB0800 .. 0x0A134800   (0x384000)
                         ^
            0x09A00000 与 0x09A2C800 之间差 0x2C800 (182,272 B)
```

**两块帧缓冲都正好落在窗口外**，差距只有 182 KB。`osd-hunt` / `display-dump` 的像素扫描、平坦率、4 KiB 页哈希当然全负——
它们扫的那 10 MiB 里根本没有画面。

### 5.2 A. 立刻要做的 dump（7.25 MiB，一次拿全两帧）

用现成通道（`port/gx9/payload_ramdump*.c` + `usb_read.py`）：

```
块1: 0x09A00000  len 0x740000      # 覆盖 0x09A2C800..0x0A134800（两帧完整）
```

如果上界被 `0x0A000000` 卡住，就分两块：

```
块1: 0x09A00000  len 0x600000      # 0x09A2C800..0x09DB0800 + 一部分前台
块2: 0x0A000000  len 0x140000      # 前台尾部
```

拿到后按 `864×480 @ stride 5120 @ 32bpp` 渲染（先试 `BGRA` 再试 `RGBA`）：

```python
buf = dump[0x09A2C800-0x09A00000 : ...]
row = buf[y*5120 : y*5120+864*4]   # 每行只用前 3456 B
```

判据：
- 能出菜单/实时取景 → 描述符全对，**同时验证面板 864**；
- 若 720 之后恒为黑/恒定填充、且画面在 0..720 内重复 → 面板 720（此时只是控制器缩放）；
- 若整片噪声 → 句柄不是简单 `& ~0x10000000`，需要读 MMIO 里的实际搬移。

### 5.3 B. 如果 A 还不对，按顺序做

1. **读 plane 寄存器影子**（GX80 `SHADOW_D 0x01D93640` 的 GX9 对应物）：`plane_set_source` 的 `+0x10` 已经告诉我们 32 bpp，
   但控制器真正锁存的地址/stride 只有寄存器能证。先 `ldr` 扫描 `0x7C000000..0x7C100000` 区间的 MMIO 读值。
2. **swap 探针**：`0x0480A442` 挂 4 B trampoline（现成方案见 `reports/nova-minimal.md §3.3-B`），
   每帧记 `r0..r3` 与 `[SCR_LCD+0x2c]` 指向的 0x18 B 记录 —— 直接看"这一帧用的是哪块、stride 多少"。
3. **差分 dump**：同一场景前后各 dump 一次（A 方案窗口），比较两块缓冲的差异区域，
   能同时确定"哪块是前台"和"可见区到底多宽"（右边界是 864 还是 720）。
4. **改 `SCR_LCD+0x30` 的 render 宽**（1280→1024）做一次只读→写实验，看画面是否撕裂：
   若撕裂出现在 x=864 处，面板就是 864；出现在 720 处，面板就是 720。

### 5.4 不要做的事

- 不要再用 `0x384000` 当"帧尺寸字"去全库搜（`reports/osd-hunt.md:§3` 已证 0 命中）——帧尺寸永远不会以这个字出现在 RAM 里，
  它是**算出来的**（`stride × height`）。
- 不要相信 `0x0564CD00 / 0x059D0D00 / 0x03DC3058` 这些 GX80 字面量（全固件 0 次，`reports/osd-hunt.md:§2`）。

---

## 6. 复现

```bash
cd nova-gx9
# 结构扫描（不写文件时输出到 stdout）
python port/gx9/find_surface.py
# 落 TSV（脚本只会重写它自己那一张，不会覆盖本报告的表）
python port/gx9/find_surface.py --tsv out/surface_candidates_scan.tsv
# 只读验证：反汇编窗口
python - <<'PY'
import capstone,struct
pb=open('out/gx9_dec/05_postboot1.bin','rb').read(); base=0x047F0000
md=capstone.Cs(capstone.CS_ARCH_ARM,capstone.CS_MODE_THUMB)
for a,n in ((0x04809F30,40),(0x0480A442,8),(0x047F420A,16),(0x047F2418,8)):
    print('---',hex(a))
    for i in md.disasm(pb[a-base:a-base+n*4],a): print(f"{i.address:08x}: {i.mnemonic} {i.op_str}")
PY
```

---

## 7. 诚实边界

| 结论 | 置信 | 边界 |
|---|---|---|
| scanout = 864×480、stride 5120、双缓冲 `0x09A2C800/0x09DB0800` | 高 | 字段偏移有反汇编；数值有真机 dump；只差"画面"这一眼 |
| 面板原生 = 864×480 | 中高（0.80） | 官方文案写 3:2；若面板是 720×480，则 864 是控制器缩放源窗口（字段偏移不变） |
| `plane_set_source` 输入结构字段 | 高 | 只对"gfx display source"这条路径验证过；其它 plane id 复用同一结构 |
| `avio_plane_colp_init` 与 surface 无关 | 高 | 反汇编只读 CLUT 源；与 `palette-consumer.md` 独立结论一致 |
| `0x07FB9720` 是模板而非活动面 | 中 | 由 `0480A058` 的 memcpy 用法推断；它和 `0x07F98198` 字节完全相同，无法区分"哪份是正在用的" |
| `1240×930 OLED` 说法 | 否 | 全 36 段无 1240/930 常量；GX9 是 TFT |
