# 浮窗画在 EGL 钩子里 —— GX9 路线研究（只读分析）

> 目的：判断"把浮窗画在 `eglSwapBuffers` 钩子里"（Luminol 在 S5 上的做法）在 GX9 上是否成立，
> 以及它是否比我们现在钩的"交换漏斗 `0x0480A442`"更安全。
>
> 输入（只读）：`out/gx9_dec/05_postboot1.bin`（base `0x047F0000`）、`out/gx9_dec/03_program.bin`
> （base `0x03E80000`）、`out/luminol/src/sdk/src/{s5_ui_render.c,s5_ui_mgr.c}`（上游实现，
> MIT）、工作区既有报告。**未上真机**，下文每条都标了证据等级。
>
> 复现：`python private/eglhook/scripts/probe_addrs.py`（全文见
> `private/eglhook/egl-layer-evidence.txt`）。capstone 5.0.7 / Thumb。

---

## 0. 一页结论

1. **`0x047F9E0C` 不是 `eglSwapBuffers`。** 它是 `eglCopyBuffers` 实现（`0x047F9CE6`）内部的一条
   `bl 0x0483DEC6`（`44 f0 5b f8`），即"把 surface 的图像拷到显示缓冲"的那一步。Muyky 把它叫"合成点"
   其实**很准**——它确实在每帧提交路径上，只是名字挂错了函数。
2. **真正的 `eglSwapBuffers` 在 `0x047F9C64`**（EGL 分发表 slot `0x04BC43F8` =
   `{fn 0x047F9C65, "eglSwapBuffers"}`）。但它在整个镜像里**一个 `bl` 调用者都没有**，分发表地址在
   36 个节里**没有任何字面量引用**、也没有 `add rX,pc` 型引用 ⇒ **相机每帧不走 `eglSwapBuffers`**。
   也就是说：**"钩 eglSwapBuffers"这条路线在 GX9 上会钩到一个每帧不执行的函数。**
3. **每帧真正的路是**：显示侧 6 个调用点 → `0x047F420A`（present 包装）→ **`0x0480A442`（我们钩的漏斗）**
   → `eglCopyBuffers(0x047F9CE6)`（内部在 `0x047F9E0C` 做 blit）→ `0x04809F10` flip ioctl(`0xE010`)。
   ⇒ 我们现钩的漏斗**已经在正确的位置上**；EGL 路线能给我们的东西是"**在 blit 的那一瞬**拿到
   `(dst, src)` 两个缓冲指针 + 已校验过的 surface"，而不是"更靠前/更明确的提交点"。
4. **Luminol 那套（在钩子里用 OpenVG 的 `vg*` 直接画进当前 surface）在 GX9 上结构上可行**：GX9 有
   OpenVG/DMP，而且相机 UI 本身就是重度 OpenVG 用户（`vgSeti 0x048D40D2` 有 **140 个 `bl` 调用点**）。
   但目前只逐条证实了 `vgSeti` / `vgSetfv` 两个入口，其余入口地址要靠下一轮扫描（脚本已备好）。
5. **同步（回答 lead 的三个问题）**：
   - `eglWaitClient` 在 GX9 上**存在但是空壳**（`0x047F8392`，`0x1C` 字节，不碰 GPU）；
   - 我们 payload 里当成 `eglWaitClient` 调的 **`0x047F83AE` 其实是 `eglReleaseThread`** 的入口
     （分发表 `0x04BC4380`），它走 `0x047F7024(rec, api)` 的 per-API 释放逻辑，**也不是 GPU 等待**；
   - ⇒ **"加一行 `eglWaitClient` 就修好卡死"这条路在 GX9 上不成立**：这个 API 层根本没有能排空队列的
     调用。真同步点在驱动命令层（`0x0483CBDA` 的 ioctl 分发 / `0x048654A2→0x04865316→0x04865636`
     这条 per-API 提交链）或其下的内核，**未证**，但可以给出决定性实验（§5.4）。
6. 额外发现（对"两次卡死"可能有解释力，未证）：漏斗入口**紧接着就要读 surface 图像做 blit**。
   我们在漏斗入口往"扫描缓冲"写像素时，写的如果是这次 blit 的**目标**，就是"写完立刻被覆盖"，
   并且与驱动对同一块内存的读写交错——这是**比 GPU 队列更可疑**的一处竞争面（§5.3）。

---

## 1. GX9 的 EGL 层

### 1.1 EGL 1.4 分发表：唯一能把"名字"对到"地址"的地方

`0x04BC4308 .. 0x04BC4428`，**36 个 slot，每 slot 8 字节 = `{fn(4B, Thumb 置位), name_ptr(4B)}`**。
前 33 个是 EGL 1.4（**slot 0 `eglGetError` 的 fn 字段是 `0x00000000`——空槽**，见 §1.3），后 3 个是
DMP 扩展。名字串集中在 `0x04B4C3xx..0x04B4C6xx`。下表从 `eglGetError` 的下一项开始列。

| slot | 实现地址 | 名字 | `bl` 调用者 |
|---|---|---|---|
| `0x04BC4310` | `0x047F6D80` | eglGetDisplay | 0 |
| `0x04BC4318` | `0x047F6D9C` | eglInitialize | 3 |
| `0x04BC4320` | `0x047F6DB6` | eglTerminate | 1 |
| `0x04BC4328` | `0x047F7128` | eglGetConfigs | 6 |
| `0x04BC4330` | `0x047F7272` | eglChooseConfig | 0 |
| `0x04BC4338` | `0x047F73C6` | eglGetConfigAttrib | 5 |
| **`0x04BC4340`** | **`0x047F79B2`** | **eglCreateWindowSurface** | 1（`0x04809F56`，显示侧建面） |
| `0x04BC4348` | `0x047F7CF2` | eglCreatePbufferSurface | 3 |
| `0x04BC4350` | `0x047F7EE4` | eglCreatePixmapSurface | 0 |
| `0x04BC4358` | `0x047F80F4` | eglDestroySurface | 0 |
| **`0x04BC4360`** | **`0x047F8104`** | **eglQuerySurface** | 8 |
| `0x04BC4368` | `0x047F818C` | eglBindAPI | 0 |
| `0x04BC4370` | `0x047F8350` | eglQueryAPI | 7 |
| **`0x04BC4378`** | **`0x047F8392`** | **eglWaitClient** | **0** |
| **`0x04BC4380`** | **`0x047F83AE`** | **eglReleaseThread** | **0** |
| `0x04BC4398` | `0x047F889A` | eglBindTexImage | 29 |
| `0x04BC43B0` | `0x047F8EBC` | eglCreateContext | 0 |
| `0x04BC43B8` | `0x047F8F6E` | eglDestroyContext | 3 |
| **`0x04BC43C0`** | **`0x047F93FA`** | **eglMakeCurrent** | 5 |
| `0x04BC43C8` | `0x047F9484` | eglGetCurrentContext | 9 |
| `0x04BC43D0` | `0x047F9902` | eglGetCurrentSurface | 3 |
| `0x04BC43E8` | `0x047F9A38` | eglWaitGL | 0 |
| `0x04BC43F0` | `0x047F9C3E` | eglWaitNative | 0 |
| **`0x04BC43F8`** | **`0x047F9C64`** | **eglSwapBuffers** | **0** |
| **`0x04BC4400`** | **`0x047F9CE6`** | **eglCopyBuffers** | **3**（`0x0480A450`=漏斗、`0x04815CFA`、`0x04815F4C`） |
| `0x04BC4408` | `0x047F9E48` | eglGetProcAddress | 0 |
| `0x04BC4410` | `0x047FA12E` | eglQueryDisplayDMP | 0 |
| `0x04BC4418` | `0x047FA1AC` | eglQueryFrameDMP | 0 |
| `0x04BC4420` | `0x047FA36E` | eglDumpReferenceColorBufferDMPX | 2 |

（表中省略的 6 项与 `eglSwapInterval`/`eglSurfaceAttrib`/`eglReleaseTexImage` 等，全文见
`egl-layer-evidence.txt` §1。）

**这张表的价值**：它是全镜像里唯一"名字 ↔ 地址"的权威对照。`sites.h` 里
`EGL_SWAP_BUFFERS 0x047F9CE6` 这条注释是**错的**（那是 `eglCopyBuffers`），错法与
`reports/firmware-map-2026-12-09.md §8-16` 已记录的"`{fn,name}` 之间错位一项"相同，但结论方向反了：
不是 `0x047F9CE6 = eglSwapBuffers`，而是 **`0x047F9CE6 = eglCopyBuffers`、`0x047F9C64 = eglSwapBuffers`**。

### 1.2 实现风格（写钩子必须知道的四件事）

1. **`EGLDisplay` 是小整数 1 / 2**，不是指针。所有 EGL 函数的开头都是
   `cmp r0,#1 / cmp r0,#2 / 否则 r0 = 0x3008`（`EGL_BAD_DISPLAY`）——`eglCreateWindowSurface`
   （`0x047F79C8`）、`eglQuerySurface`（`0x047F8116`）、`eglCopyBuffers`（`0x047F9D04`）都一样。
   ⇒ 我们可以**安全地猜 display id**，或用 `[0x07DF5BEC]`（漏斗里就是这么取的）。
2. **线程/错误记录由 `0x047F6D3E` 取**（37 个调用者，像 `eglGetTLS`）。返回记录布局：
   `+0x04` = 最后错误码，`+0x08` = **当前 API**（`0x30A0` ES / `0x30A1` OpenVG / `0x30A2` GL）。
   `eglSwapBuffers` 就是在 `[rec+8]` 上分支的（`0x047F9C8E` 起）。
3. **surface / context 的合法性检查是两个小函数**：`0x04822BBC(disp+0x18, surf)` 查 surface、
   `0x04822BD0` 查 context，返回布尔。
4. **被 nop 掉的调用**（重要，见 §1.3）。

### 1.3 观察：这一层里有若干 `nop.w` "空洞" + 一个空槽

`af f3 00 80`（`nop.w`）出现在明显"应该有一次调用"的位置，且后面紧跟 `movs rX, r0` + `beq`：

| 位置 | 形态 |
|---|---|
| `0x047F9CD2` | `ldr r0,[r0,#0x34]; cbz; nop.w`（eglSwapBuffers 末尾） |
| `0x047F9D34` | `mov r0,r5; nop.w; movs r5,r0; beq <0x300D>`（eglCopyBuffers 里查 surface） |
| `0x047F8148` | `mov r0,r8; nop.w; movs r6,r0; beq <0x300D>`（eglQuerySurface） |
| `0x047F705A` / `0x047F7068` | `mov r0,r7/r6; nop.w`（per-API 释放里） |

含义：这版固件**把若干校验/跟踪调用编译或改造成了空操作**，而 EGL 层仍然按"它们会返回一个对象"
来写。同一件事的另一处证据是分发表 slot 0：`{fn 0x00000000, name "eglGetError"}` —— **连
`eglGetError` 都是空槽**。
对我们的启示：**这一层的防御性比真正的 libEGL 弱**，不能假设"调 EGL API 一定安全/一定有副作用"。
反过来说，也正因为如此，**在 EGL 层附近插代码的"契约"很薄**——出问题时不会有断言拦住我们。

### 1.4 OpenVG：GX9 有，而且是相机 UI 的主力

- 字符串：`"OpenVG"` @ `0x047F7555`、`0x0495E07B`；`"vgDrawPath"` @ `0x04B4CC54`、`0x04B4CC9F`。
- **DMP 扩展名表** `0x04BC4818 .. 0x04BC4848`（7 项，`{fn,name}`）：
  `vgCreateImageDataDMP`(`0x04818368`) … `vgDrawPathDataDMP`(`0x048D552C`)、
  `vgCreateImageStandardDataDMP`(`0x048D55EA`)。⇒ GPU 是 **DMP**（和 S5 同族路线）。
- **标准 vg\* API 是静态链接的、没有名字表**，但入口形状极其统一（薄包装）：

  ```
  push {r4-r6,lr} ; mov r4,r0 ; mov r5,r1 ...
  bl   0x048D57B0          ; "取当前 VG context"（98 个调用者）
  cmp  r0,#0 ; beq .ret    ; 没有 context 就静默返回
  mov  r2,r5 ; mov r1,r4
  pop  {r4-r6,lr} ; b.w 0x0482AD5C   ; 尾调用实现
  ```

  用这个形状扫描 `0x048D3F00..0x048D5200` 得到 **30 个**入口（`python scripts/scan_vg.py`）。
  已逐条证实的两个（由固件自己的调用点常数确认）：

  | 入口 | 名字 | 证据 | 实现 |
  |---|---|---|---|
  | `0x048D40D2` | `vgSeti(type, value)` | `0x04809FC8` 调它、`type=0x1131`(`VG_SCISSORING`)、`value=0` | `0x0482AD5C` |
  | `0x048D40EE` | `vgSetfv(type, count, ptr)` | `0x04809FC2` 调它、`type=0x1121`(`VG_CLEAR_COLOR`)、`count=4` | `0x0482AD88` |
  | `0x048D57B0` | `vgGetCurrentContext()`（守卫） | 98 个调用者，全部 vg 入口的第一条 `bl` | — |

  `vgSeti` 140 个调用点、`vgSetf`-邻居 16 个、`vgSetfv` 18 个 ⇒ **相机自己在用 OpenVG 画 OSD**，
  不是"有个没人用的 OpenVG 库"。
- **注意**：`vgSeti/vgSetfv` 这些入口是"**失败即静默**"（没有 current context 时 `vgSeti` 什么都不做、
  `vgSetfv` 也不报错）。这对我们是**好事**：Luminol 式叠加最坏的失败模式是"画不上"，不是"崩"。

### 1.5 GLES / DMP 扩展

- GLES 的 OES 扩展名表在 `0x04BC4584` 起（88 项，`glBlendEquationSeparateOES` …），实现几乎都是
  `0x04817Bxx` 一带的**空桩**（`bl` 调用者普遍 0）。⇒ 相机不用 GLES 画 UI。
- 说明：相机每帧**不是** GLES 的 swap，而是 OpenVG 的 `eglCopyBuffers` + flip。

---

## 2. 每帧调用链

### 2.1 漏斗 `0x0480A442`（我们现在的钩子点）

```asm
0480a442  404a        ldr  r2,[pc,#0x100]   ; r2 = *(0x0480A544) = 0x07DF5BFC
0480a444  70b5        push {r4,r5,r6,lr}
0480a446  143a        subs r2,#0x14         ; r2 = 0x07DF5BE8  (显示状态块)
0480a448  0c46        mov  r4,r1            ; r4 = idxp (out 参数)
0480a44a  0546        mov  r5,r0            ; r5 = EGLSurface
0480a44c  0146        mov  r1,r0
0480a44e  5068        ldr  r0,[r2,#4]       ; r0 = 显示句柄 (1/2)
0480a450  eff749fc    bl   0x047F9CE6       ; ← eglCopyBuffers(dpy, surf, ...)
0480a454  2846        mov  r0,r5
0480a456  fff75bfd    bl   0x04809F10       ; ← flip: ioctl(cmd=0xE010) → 新 front idx
0480a45a  2060        str  r0,[r4]          ; *idxp = 新索引
0480a45c  0120        movs r0,#1
0480a45e  70bd        pop  {r4,r5,r6,pc}
```

- 唯一调用者 `0x047F4218`，在 present 包装 `0x047F420A` 里（`callers=1`，A 级）。
- present 包装有 **6 个调用点**：`0x047F2E46 / 0x047F2E5A / 0x047F3314 / 0x047F3328 /
  0x047F3454 / 0x047F3490`（全在显示侧 `0x047F2xxx/0x047F3xxx`）。
- 真机 ~24 fps：`reports/hw-flight-2026-12-06.md` 的 `frames=195 … held_ms=8023`（≈24.3 帧/秒）。
- `eglCopyBuffers` 的另外两个调用者 `0x04815CFA / 0x04815F4C` 在 `0x04815xxx`（和
  `eglMakeCurrent` 的 3 个调用点 `0x04815DB8/0x04815DFC/0x04815E86` 同一带，看着像 EGL
  建面/上下文启动路径，**未证是否每帧**）。

### 2.2 `eglCopyBuffers`（`0x047F9CE6`）内部：blit 就是 `0x047F9E0C`

按 `[rec+8]` 的当前 API 分三支（`0x047F9D52`）：

| API | 分支 | 前端处理 | 是否走到 blit |
|---|---|---|---|
| `0x30A0` ES | `0x047F9D6A` | `0x04822F44 / 0x04822F60` | 否 |
| **`0x30A1` OpenVG** | **`0x047F9DB8`** | **`0x0481C1E4 / 0x0481C1FC`** | **是** |
| `0x30A2` GL | `0x047F9E12` | `0x04822F44 / 0x04822F60` | 否 |

VG 分支的关键片段（这就是"合成点"）：

```asm
047f9de6  d5 f8 84 00     ldr.w r0,[r5,#0x84]   ; surface: 某标志/尺寸字段
047f9dee  00 92           str   r2,[sp]          ; 参数: 6 或 [surf+0x84]
047f9df0  e3 69           ldr   r3,[r4,#0x1c]   ; display: VG context
047f9df2  2a 46           mov   r2,r5            ; surface
047f9df4  20 68           ldr   r0,[r4]          ; display id
047f9df6  31 46           mov   r1,r6            ;
047f9df8  22 f0 00 fa     bl    #0x481C1FC       ; ← "per-API swap/lock"，返回 1 才继续
047f9dfc  01 28           cmp   r0,#1
047f9dfe  d6 d1           bne   #0x047F9DAE      ; 失败 → 0x3005 / 返回 0
047f9e00  d5 f8 84 00     ldr.w r0,[r5,#0x84]
047f9e04  10 aa           add   r2,sp,#0x40       ; r2 = &描述结构 {w?,h?,flag}
047f9e06  11 90           str   r0,[sp,#0x44]
047f9e08  e9 6e           ldr   r1,[r5,#0x6c]     ; ★ src = surface 的图像缓冲
047f9e0a  f0 68           ldr   r0,[r6,#0xc]      ; ★ dst = display 的缓冲
047f9e0c  44 f0 5b f8     bl    #0x483DEC6        ; ★★ Muyky 说的"合成点"就是这条 bl
047f9e10  05 e0           b     #0x047F9E1E
```

- `0x0483DEC6`：`push {r4,r5,r6,lr}` → 校验两个句柄（`0x0483E758` / `0x0483E7A0`）→
  尾调用 `0x0483DDEE`，后者对目标句柄依次下发驱动命令 `0x8221 / 0x8220 / 0x8421 / 0x8420`
  （`0x04818ADC` 通道）+ `0x04844FAA` 两个平面。⇒ 这是一条**图像拷贝命令序列**，方向是
  `[surf+0x6c] → [display+0xc]`（**未证方向**，见 §7-E2；依据是 `eglCopyBuffers` 的语义与
  "dst 来自 display、src 来自 surface" 的取值方式）。
- **重要推论（A 级，靠逻辑）**：blit 只存在于 **VG 分支**。真机上冻结画面有效 ⇒ 漏斗的
  `eglCopyBuffers` 确实执行到了 `bl` 之后 ⇒ **相机绑定的当前 API 是 `EGL_OPENVG_API`**。
  这同时说明：**GX9 的 OSD 是 OpenVG 画的，不是 GLES**。

### 2.3 flip

```asm
04809f10  1c b5        push {r2,r3,r4,lr}
04809f14  6a 46        mov  r2,sp
04809f16  01 46        mov  r1,r0
04809f18  60 68        ldr  r0,[r4,#4]
04809f1a  f0 f7 d9 fb  bl   #0x047FA6D0      ; surface → 驱动句柄
04809f1e  00 99        ldr  r1,[sp]
04809f22  20 68        ldr  r0,[r4]
04809f24  4e f2 10 02  movw r2,#0xE010       ; ★ flip 命令
04809f28  32 f0 57 fe  bl   #0x0483CBDA      ; DMP 命令分发（大 switch）
04809f2c  01 98        ldr  r0,[sp,#4]      ; ← 新 front index
```

`0x0483CBDA` 是一个**大 switch 的驱动命令网关**（同时处理 `0x8301 / 0x8200 / 0x309x / 0x8210 /
0x8420 …`）。所有 GPU/flip 的"完成"语义都在它下边，**不在 EGL API 层**（§5 展开）。

### 2.4 为什么 `eglSwapBuffers` 不在链上

- `0x047F9C64` 的静态 `bl` 调用者 = **0**（9 个节全扫，严格 Thumb-2 BL 解码）。
- 分发表地址 `0x04BC4310 / 0x04BC43F8` 在 36 个节里的 **u32 字面量出现次数 = 0**；
  `add rX,pc,#imm` 型引用 **= 0**（`probe_addrs.py` §5）。
- 整个镜像里 `"eglSwapBuffers"` 字符串**只出现 1 次**（就是分发表里那个 name）。没有 `libEGL`
  字符串 ⇒ 不是"按名字动态加载"的模型。
- ⇒ 结论：**RTOS 侧没有任何代码经 `eglSwapBuffers` 提交**。它要么是给外部（AP/Linux 侧）用的
  API 面，要么是历史残留。**未证**的残余可能：某处用 RAM 里的函数指针表调用（我们没法静态排除），
  但即便存在，也不是 UI 的每帧路径——因为 UI 每帧路径已经由漏斗的 24 fps 实测钉死了。

---

## 3. 两个钩子点对比（修正版）

| | 我们现在的漏斗 `0x0480A442` | `eglSwapBuffers` `0x047F9C64` | ★ `0x047F9E0C`（blit 那一瞬） |
|---|---|---|---|
| 每帧被调用？ | **是**（6 个显示侧入口 → 包装 → 漏斗；真机 24 fps 实测） | **否**（静态 0 调用者，分发表无人引用） | **是**（漏斗每帧必经，VG 分支） |
| 参数 | `r0 = EGLSurface`，`r1 = &idx`（栈上）；显示状态 `0x07DF5BE8` 可自行读 | `r0 = dpy(1/2)`，`r1 = surf`（但每帧不执行） | **`r0 = 目标缓冲`、`r1 = 源缓冲`、`r2 = &参数结构`**（3 字，含 `[surf+0x84]`；语义待定，见 §2.2） |
| 是否要自己管 back/front | 要（`S+0x10/+0x14` + `S+0x0e` 索引，`front_of 0x047F40E0`） | 不用（拿 surf，但仍要自己算缓冲） | **不用**：`(dst,src)` 现成 |
| 是否要自己找 surface 对象 | 要（`0x04822BBC(disp+0x18, surf)`） | 不用（`r1` 就是） | **不用**：已经过完 EGL 全部校验 |
| 是否需要冻结 | 否（`return 0` 放行） | 否 | 否 |
| 覆盖面 | **只覆盖主屏**（唯一调用者在 present 包装） | — | 覆盖 `eglCopyBuffers` 的 **3 个**调用者（含 `0x04815CFA/0x04815F4C`）⇒ 需按 surface 过滤 |
| 指令侵入 | 改 4 字节（`40 4a 70 b5`，唯一签名） | 改 4 字节 | 改 4 字节（把 `bl 0x0483DEC6` 换成 `b.w stub`，stub 里补一次原 `bl`） |
| 已真机验证 | 是（含两次卡死，根因未定） | 否 | 否 |
| 主要风险 | 与"即将发生的 blit/flip"抢同一块内存（§5.3）；要自己算几何 | 钩了等于没钩 | 覆盖面变大（需过滤）；钩在函数中段，依赖 `r4,r5,r6` 的上下文 |

**判断**：**不该换到 `eglSwapBuffers`**（那是个死地址）；**该评估的是 `0x047F9E0C`** ——
它把"缓冲指针 + 几何 + 已完成校验的 surface"一次性送到寄存器里，比漏斗省掉一大堆状态推断。
但它的覆盖面比漏斗大，必须加 surface 过滤。

---

## 4. "在 EGL 钩子里画"的三个最小方案

### 方案 A（推荐先做可行性验证）：在 `0x047F9E0C` 拦 blit

```asm
; 把 0x047F9E0C 的 `bl 0x0483DEC6`(4 字节) 换成 `b.w stub`
; stub 里：
;   push {r0-r3, lr}
;   ; r0 = dst, r1 = src, r2 = &描述
;   bl  overlay_paint(dst_or_src, r2)     ; 我们的浮窗，小块
;   pop  {r0-r3, lr}
;   ldr  pc, =0x0483DEC6|1                ; 补回原调用（或用 bl+pop 组合）
```

- **好处**：不需要自己解析 surface（`r5` 里就是）、不需要 `eglQuerySurface`、不需要猜
  `dpy`、垫在一个"已经通过所有 EGL 校验"的时刻。
- **画哪个缓冲**取决于方向（§7-E2）：画 `src`（surface 图像）= 走正常合成；画 `dst`（显示缓冲）
  = blit 之后才应该画，那就得钩 `0x047F9E10` 之后（blit 返回点）。
- **`eglQuerySurface` 不能给我们像素指针**：`0x047F8104` 只是把属性号转给 `0x04829E7A`，
  不返回缓冲地址（A 级）。**像素地址只能从对象字段拿**：`[surface+0x6c]`（图像）、
  `[surface+0x84]`（标志），显示侧缓冲是 `S+0x10 / S+0x14`（`reports/surface-hunt.md`）或
  平面登记表 `0x05F8D890 + 0x0c`。

### 方案 B（Luminol 同构）：在钩子里用 `vg*` 画进当前 surface

Luminol 在 S5 上就是这么做的（`out/luminol/src/sdk/src/s5_ui_render.c:1923`
`void s5_ui_render_overlay(uint32_t dpy, uint32_t surf)`，钩子装在
`out/luminol/src/sdk/src/s5_ui_mgr.c:2752` 的 `Entry #4C: eglSwapBuffers`）：

```
1. 校验：eglQueryAPI()==EGL_OPENVG_API；eglGetCurrentContext()!=0；
        eglGetCurrentSurface(EGL_DRAW)==surf   ← 三个前置条件
2. 保存 13 个 VG 标量状态 + VG_CLEAR_COLOR + 4 个矩阵
3. vgSeti(VG_MASKING,0) / VG_SCISSORING,0 / VG_BLEND_MODE=SRC_OVER / VG_FILL_RULE=NON_ZERO
4. 画（vgClear / vgSetPaint / vgDrawPath / vgDrawImage）
5. 逆序恢复全部状态
6. 返回，让固件自己做 copy+flip
```

GX9 上的对应物：

| Luminol 用的 | GX9 是否有 | 地址 |
|---|---|---|
| `eglQueryAPI` | ✅ | `0x047F8350`（7 调用者） |
| `eglGetCurrentContext` / `eglGetCurrentSurface` | ✅ | `0x047F9484` / `0x047F9902` |
| `eglQuerySurface(WIDTH/HEIGHT)` | ✅ | `0x047F8104` |
| `vgSeti` / `vgSetfv` | ✅ 已证 | `0x048D40D2` / `0x048D40EE` |
| `vgGeti/vgGetfv/vgSetf/vgGetMatrix/vgLoadIdentity/vgSetPaint/vgDrawPath/vgClear` | ❓ **未证** | 同一区块 `0x048D4002..0x048D41A8`（30 个入口已枚举，`scan_vg.py`） |
| `vgClear` 到整面 | ❓ | 待命名 |

- **成本**：把 `scan_vg.py` 的 30 个入口按 OpenVG 头文件顺序 + 调用点常数逐个命名（半天~一天）。
- **优点**：与 Luminol 完全同构、经验可迁移；不需要自己管 back/front/几何；状态保存恢复是成熟套路。
- **失败模式温和**：没有 current context 时 `vg*` 静默 no-op（§1.4）。
- **未知**：漏斗所在的那个线程/任务里**是不是真的有 current VG context**（Luminol 靠
  `eglGetCurrentContext` 自检；我们也可以在钩子里先查，查不到就跳过）。

### 方案 C：现状（漏斗入口写扫描缓冲，放行固件 flip）

- 优点：已验证能冻结/能显示（`navv58` 仿真 + 真机两次卡死说明确实执行了）。
- 缺点：要自己判断 back/front、几何变化；**而且写入点正好在"blit 之前"**（§5.3）。

### 4.4 可行性判断："只画一小块、不影响相机" 能做到吗？

**结构上能，而且比现在更干净**，理由：

1. 每帧路径是**固定**的（copy + flip），没有"决定要不要交换"的分支——漏斗内部**总是**先
   `eglCopyBuffers` 再 flip，返回 1。所以只要我们的绘制发生在"copy 之前"且画进**被 copy 的源**，
   就一定能上屏，且**不需要冻结**。
2. 画一小块 = 一次矩形/路径绘制，DMP 的 VG 命令是排队执行的，不影响相机功能（相机自己的 UI
   也是这么画的）。
3. **前提**是拿到正确的目标缓冲/几何——这正是方案 A 免费给的，而方案 C 要自己猜。

**但"更安全"目前只在纸面上**：EGL 层有两个不利因素：(a) §1.3 的 `nop.w` 空洞说明这层的
不变量没被断言保护；(b) 每帧"copy+flip"意味着**任何写进 dst 的东西都会被下一帧 copy 覆盖**，
而写进 src 就等于**和 GPU 抢 surface 图像**（§5）。

---

## 5. 同步：回答 lead 的三个问题

### 5.1 GX9 有没有 `eglWaitClient`？地址是什么？`eglw=` 是不是它？

**有，但是空壳；`eglw=` 不是它。**

```asm
; eglWaitClient  —— 分发表 0x04BC4378，实现 0x047F8392，全长 0x1C 字节
047f8392  10 b5        push {r4,lr}
047f8394  43 f2 38 04  movw r4,#0x3038        ; 0x3038 = EGL_NOT_INITIALIZED 兜底
047f8398  fe f7 d1 fc  bl   #0x047F6D3E        ; 取 TLS 记录
047f839c  28 b1        cbz  r0, .ret
047f839e  81 68        ldr  r1,[r0,#8]        ; r1 = 当前 API (0x30Ax)
047f83a0  43 f2 00 02  movw r2,#0x3000
047f83a4  42 60        str  r2,[r0,#4]        ; 清错误
047f83a6  08 46        mov  r0,r1             ; 返回值 = 当前 API（非 0 = "成功"）
047f83a8  10 bd        pop  {r4,pc}
```

- **它不碰 GPU、不等待、不 flush**；返回值是"当前 API 值"，非 0 恰好被当成 `EGL_TRUE`。
- 全镜像 `bl` 调用者 = **0** ⇒ 固件自己都不用。

**我们 payload 里调的 `0x047F83AE` 是分发表 `0x04BC4380` = `eglReleaseThread`**：

```asm
047f83ae  70 b5        push {r4,r5,r6,lr}
047f83b0  43 f2 00 05  movw r5,#0x3000
047f83b4  fe f7 c3 fc  bl   #0x047F6D3E
047f83b8  04 00        movs r4,r0
047f83ba  05 d0        beq  .ret
047f83bc  a1 68        ldr  r1,[r4,#8]        ; 当前 API
047f83be  fe f7 31 fe  bl   #0x047F7024        ; per-API 释放（不是等待）
047f83c2  a8 42        cmp  r0,r5
...
```

`0x047F7024(rec, api)` 会按 API 取 `[rec+0x24+api*4]` 的记录，再按 `[rec+8]` 走
`0x04822F44 / 0x04822F60`（ES/GL）或 `0x0481C1E4`（VG）一类"销毁/释放"路径，**没有任何
spin/flush/semaphore**（本次反汇编范围内，A 级）。

⚠️ **含义**：`navv58` 的"每次抑制都 `eglWaitClient` 排空了 GPU"这个**前提是错的**——
`st.eglw` 统计的是"调了一次 `eglReleaseThread`"。所以：
- 我们的抑制路径**从来没有排空过 GPU**；
- 如果"不排空就写 back buffer"确实是卡死的原因，那么**它一直在发生**（两次卡死并不矛盾）；
- 但**加一行 `eglWaitClient` 也修不好**——那个 API 在 GX9 上不存在等待语义。

### 5.2 在 CPU 写 back buffer 之前，是否必须排空 GPU 队列？同步点在哪？

静态证据能给到的结论：

- **EGL API 层没有任何可用同步点**：`eglWaitClient`（空壳）、`eglWaitGL`（`0x047F9A38`，
  `bl` 调用者 0）、`eglWaitNative`（`0x047F9C3E`，调用者 0）。三者都不是我们在漏斗里能用的栅栏。
- **同步语义在驱动命令层**：
  - flip 走 `0x04809F10 → 0x0483CBDA(cmd=0xE010)`（大 switch 网关）；
  - VG 的"per-API swap/lock"走 `0x0481C1FC → 0x048654A2 → 0x04865316(请求结构) →
    0x04865636(提交)`，其中 `0x0481C26A` / `0x048651F8` / `0x04865738` 是真正的下发点；
  - 这些函数里**没有可见的忙等**，同步更可能在内核/驱动内部（ioctl 阻塞）。
- ⇒ **"是否必须排空"目前是未证**，但可以确定的是：**排空的正确位置不在 EGL API 层**。
  如果将来要一个可靠栅栏，候选是 `0x0483CBDA` 命令网关里的某个"等待/同步"case，或
  `0x048654A2` 这条 per-API 提交链内部（都用 `probe_addrs.py` 的方式继续往下拆）。

### 5.3 我们的漏斗被调用时，GPU 对这一帧的合成是完成还是进行中？

**未证（无法只靠静态）**，但可以给出两个"半确定性"的推论：

1. **漏斗内部必须有人负责这个顺序**：漏斗在 `0x0480A450` 之后就调用 `eglCopyBuffers`，
   而它在 VG 分支里**读取 `[surface+0x6c]`（surface 图像）去拷贝**。如果 GPU 还在往那幅图里
   合成，拷贝就会读到脏数据——所以"这一帧的合成在 blit 之前完成"这件事，**必然由驱动保证**
   （`0x0481C1FC` 这条链是唯一的候选）。**但我们不知道它保证到什么程度**：是"拷贝命令排在
   渲染命令之后"（GPU 队列内有序，CPU 写仍可能插队），还是"CPU 忙等到 GPU 空闲"。
2. **我们写的缓冲可能就是 blit 的目标**：如果 §2.2 的方向判断成立（`surf 图像 → display 缓冲`），
   那我们在漏斗入口（blit 之前）往"扫描缓冲"写的像素，**正好是这次 blit 要覆盖的目标**——
   这比"和 GPU 抢 surface"更糟：写完立刻被覆盖，且与驱动对同一块内存的写入交错。
   反过来说，如果方向是反的（`display → surface`），我们写扫描缓冲就相对安全。
   **这就是 §7-E2 必须先用一个廉价实验钉死的原因。**

### 5.4 "加一行就能修好两次卡死" —— 我的判断

**不成立**（至少在"加 `eglWaitClient`"这个形式上）：

- 该 API 在 GX9 上是空壳（§5.1）；
- 我们一直在调的 `0x047F83AE` 也不是等待；
- 要"排空"，得找到驱动层的栅栏，**那是一段新代码 + 新风险**，不是一行。

**但 lead 的直觉方向是对的**：我们的抑制/放行路径**确实从来没有排过空**。所以下一步不是"加一行"，
而是**先证明到底有没有竞争**（下面两个实验都很便宜，且不改变现有逻辑）：

- **E1（不改钩子，只加观测）**：在漏斗入口写像素**之前**和**之后**各读回同一块区域并记 CRC，
  再在 present 包装 `0x047F4222`（返回点）读一次。若"入口写的值"在 funnel 返回时**已经变了**，
  就证明有别的写者（blit 或 GPU）在同一帧覆盖了我们 ⇒ 现在的写法本来就是错的，卡死另有其因。
- **E2（方向判定）**：在 `0x047F9E0C` 前后各存一次 `r0/r1`（`dst/src`）到日志，同时用
  `S+0x10/+0x14`（`reports/surface-hunt.md` 实测 `0x09DB0800 / 0x09A2C800`）比对：
  `dst` 等于哪一个？以及 blit 之后 `S+0x0e` 是否改变。一次飞行就能定方向。
- **E3（栅栏候选验证）**：在抑制分支里把 `0x047F83AE` 换成"读 `[surf+0x6c]` 前先调
  `0x0481C1FC(-,-,-,-)` 或 `0x0483CBDA(cmd=0x8200)`"，对比卡死复现率。**注意这仍是探索性写操作，
  应放在单独飞行、带看门狗。**

---

### 5.5 勘误：这个误标在工作区里至少还有三处

| 位置 | 现在写的 | 实测（本文 §1.1 / §5.1） |
|---|---|---|
| `private/strip/src/sites.h:51-53` | `EGL_SWAP_BUFFERS 0x047F9CE6`（注释称 `0x04BC4400` 的名字是 `eglSwapBuffers`）<br>`EGL_WAIT_CLIENT 0x047F83AE`（"排空 GPU 队列"） | `0x047F9CE6` = **eglCopyBuffers**（slot `0x04BC4400`，fn `0x047F9CE7`）<br>`0x047F9C64` = **eglSwapBuffers**（slot `0x04BC43F8`，fn `0x047F9C65`）<br>`0x047F83AE` = **eglReleaseThread**（slot `0x04BC4380`）<br>`eglWaitClient` = **`0x047F8392`**（slot `0x04BC4378`） |
| `reports/firmware-map-2026-12-09.md:1021` | `0x047F83AE = eglWaitClient / 排空 GPU 队列` | 同上。该报告 §3.1 与 §8-16 **已经**把 `0x047F9CE6`/`0x047F9C64` 改对了，只有这一行是漏改 |
| `private/fuchaz-1213/LUT-fuchuang.md:115,132,440` | "抑制路径在最后调 `eglWaitClient`…已排空" | 调的是 `eglReleaseThread`，它不排空。所以"读 back 之前要不要排空"这个问题**仍然成立**，但不能用这个调用回答 |

（按 `AGENTS.md §5.12`，本目录只写 `private/`；上面三处**没有动**，留给你决定。若要改，最小改动是把
`sites.h` 的两行名字改对，并把 `frame-hook.md:127` 的"能且必须调"降级为"调了但不是等待"。）

### 5.6 两个可检验的卡死假设（供下一轮飞行排队）

- **H1（写-覆盖竞争，置信中）**：漏斗入口 → blit 之间，我们写的缓冲可能正是 blit 的目标，
  于是"写入 → 被覆盖 → 再写"形成与驱动写同一块内存的交错。检验见 §5.4-E1/E2。
- **H2（误用 `eglReleaseThread`，置信低）**：`0x047F7024` 在参数满足时会走 per-API 释放分支
  （VG 分支见 `0x047F70C0` 起，会按 `[r5+8]` 的值调 `0x04822F44/0x04822F60` 一类销毁函数）。
  真机跑了几百帧没炸 ⇒ 更可能是**一直走 early-exit**，即这个调用连副作用都没有——那就意味着
  我们不但没排空，还一直在做一次"看起来像同步"的空转。检验：把 `eglw` 那一行换成"调用前后读
  `[rec+8]` 与错误码并记日志"，一次飞行即可定性。

---

## 6. 风险

1. **覆盖面变化**：`0x047F9E0C` 有 3 个调用者（漏斗 + `0x04815CFA/0x04815F4C`），不做 surface 过滤
   会在建面/特殊路径上也画一遍。
2. **中段钩子的寄存器契约**：`0x047F9E0C` 之后 `0x047F9E10` 立刻 `b 0x047F9E1E`，后者只用
   `r5`（surface）和 `r4`（TLS 记录）。stub 必须**原样保留 `r0-r3 / r4-r8 / sp`**，并补上原 `bl`
   的返回值（blit 的返回值在 `0x047F9E10` 之后**没有被用**，但仍应保留调用）。
3. **VG 状态污染**：方案 B 必须完整保存/恢复（Luminol 保存 13 个标量 + `VG_CLEAR_COLOR` + 4 矩阵）。
   少恢复一个 = 相机 OSD 颜色/裁剪错乱（"花屏"类症状）。
4. **没有断言保护**（§1.3）：EGL 层的 `nop.w` 空洞说明这一层不会替我们挡住非法状态。
5. **真机未跑**：本文所有结论来自静态反汇编 + 既有真机日志；任何"更安全"的说法都需要一次
   带看门狗的飞行来验证。
6. **公开面约束**：本目录属 `private/`，不得复制进 `gx9-nova-menu/`、`reports/`、`docs/`。

---

## 7. 未证清单（按"值得先做"排序）

| # | 未证的事 | 影响 | 怎么证 |
|---|---|---|---|
| **E2** | blit 方向：`[surf+0x6c] → [display+0xc]` 还是反过来 | 决定"该画 src 还是 dst"，是整个方案 A 的前提 | 一次飞行里打印 `0x047F9E08/0x047F9E0A` 的 `r0/r1`，与 `S+0x10/+0x14` 比对 |
| **E1** | 我们写的像素在同一帧内是否被覆盖 | 直接指向"两次卡死"的根因方向 | 入口写 → funnel 返回点读回比 CRC |
| E4 | 漏斗所在任务里是否有 current VG context | 决定方案 B 能不能用 | 在钩子里调 `0x047F9484`（eglGetCurrentContext）记日志 |
| E5 | `0x048D4002..0x048D41A8` 那 30 个 vg 入口的名字 | 方案 B 的工作量 | `scan_vg.py` + 调用点常数（`VG_*` 枚举）逐个对 |
| E6 | 驱动层的"完成/栅栏"在哪 | 决定能不能安全地 CPU 写 surface | 继续拆 `0x0483CBDA` 的 switch 与 `0x048654A2` 链 |
| E7 | `eglSwapBuffers` 是否还有 RAM 指针表的调用者 | 只影响"死地址"这个判断的强度 | RAM dump 里搜该地址；或真机在 `0x047F9C64` 下断点 |
| E8 | `0x07DF5BE8` 显示状态块的完整布局 | 想省掉"自己找 surface"时需要 | 结合 `reports/surface-hunt.md` 与 `RAM dump` |

---

## 8. 脚本（`private/eglhook/scripts/`）

全部只读（`fw.py` 以 `rb` 打开 `out/gx9_dec/*`，不写镜像）。基址用工作区既有结论
（`03_program 0x03E80000`、`05_postboot1 0x047F0000`），并**在自检里断言已知指令字**，
不匹配就拒绝运行而不是猜。

| 脚本 | 作用 |
|---|---|
| `fw.py` | 模块加载 / `u16,u32,cstr` / Thumb 反汇编 / **按编码扫 `bl` 找调用者**（自包含，规则同 `kit/callsites.py`）/ 自检 |
| `disasm.py` | 打印任意地址区间的线性反汇编，`--calls` 附带每个 `bl` 目标的调用者数量 |
| `scan_egl.py` | 扫出所有 `{fn,name}` 分发表（EGL / GLES / DMP），按表打印；`--callers ADDR` 列调用点 |
| `scan_vg.py` | 按"薄包装"形状枚举静态链接的 `vg*` 入口（入口 + 尾调用实现 + 调用者数） |
| `probe_addrs.py` | 一条命令复现本文全部地址结论（分发表、三个地址、调用图、表可达性、OpenVG 存在性）；输出见 `../egl-layer-evidence.txt` |

```bash
cd private/eglhook/scripts
python fw.py                                   # 基址自检
python probe_addrs.py > ../egl-layer-evidence.txt
python disasm.py 0x047F9CE6 0x162 --calls       # eglCopyBuffers 全文（含 0x047F9E0C）
python scan_egl.py --callers 0x047F420A         # 6 个 present 调用点
python scan_vg.py                               # 30 个 vg 入口
```

---

## 附：与 Luminol（S5）逐条对照

| 维度 | Luminol / S5 | GX9（本次结论） |
|---|---|---|
| 钩点 | `eglSwapBuffers`（`0x064C3CDA`，分发表项） | `eglSwapBuffers`（`0x047F9C64`）**每帧不执行**；实际提交点是漏斗 `0x0480A442` 内的 `eglCopyBuffers → blit(0x047F9E0C)` |
| 为什么能菜单实时预览 | 在 swap 前用 OpenVG 把浮窗画进**同一个 surface**，固件照常 present | 同理可行：画进 `[surf+0x6c]` 的图像，固件照常 copy+flip（方向待定，§7-E2） |
| 绘制原语 | 自带 `s5_ui_gfx_*`，底层 `vg*` | 可复用固件自带 `vg*`（`vgSeti/vgSetfv` 已证，其余 30 个入口待命名） |
| 上下文校验 | `eglQueryAPI==OPENVG`、`eglGetCurrentContext!=0`、`eglGetCurrentSurface(DRAW)==surf` | 同样的三个函数都有（`0x047F8350 / 0x047F9484 / 0x047F9902`） |
| 上下文丢失处理 | hook `eglDestroyContext` / `eglTerminate` | 同两个函数都有（`0x047F8F6E` / `0x047F6DB6`），可以做同样的失效清理 |
| 冻结依赖 | 无 | 无（`return 0` 放行即可） |
| 风险面 | VG 状态污染、跨帧句柄泄漏 | 同上 + 与 blit/flip 的内存竞争（本路线真正的新问题） |
