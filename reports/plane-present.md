# NOVA-GX9 · 自建上屏（plane 接口）：契约、最小方案、预期现象与风险

> 生成：2026-12-06 · 只写 `port/gx9/nova_min/**`、本文件、`out/GX9LDR_PLANE.BIN`
> 未改 `repo/`、`build/gx9/tree`、台账。全部数字现场重算，命令与输出见 §7。
> 前置：`reports/nova-minimal.md` §3.3-C 把这条路记为"Plan C：不推荐但技术上可行"。本轮把它从"可行"推到**可执行**。

---

## 0. 一句话结论

| 问题 | 答复 |
|---|---|
| **契约搞清没有？** | **搞清了**。`plane_set_source` = `AVIO_PLANE_SetGfxDisplaySource(struct*, u32 cb)`，**2 个参数**（不是猜的：r2/r3 毒化测试证明它不读），返回 `0` = 成功。描述符 **9 个字**，字段逐个实测（§2.4）。附带把 `swap` 漏斗也测了（§2.7）。 |
| **方案能不能落地？** | **能**。`out/GX9LDR_PLANE.BIN`（6,204 B，sha256 `07f096a2…`）已构建；**不碰任何帧缓冲地址**；37 项门禁全绿，其中包含"把编译出来的 ARM 载荷放进 unicorn，让它真的调进固件那个函数 32 次"的端到端测试。 |
| **预期现象** | 开机正常；约 4 s 后屏幕上部出现 **166 行纯品红**（下面是 64×64 品红/白棋盘）；15 s 后回滚成原 UI；卡根出现 `a:\NOVAPLN.LOG`。 |
| **风险** | 写坏描述符 → 花屏/黑屏（**RAM only，断电必恢复**；且载荷自带回滚、固件下一次显示模式切换也会重设）；不改代码、不写 flash，**不可能变砖**。 |
| **唯一没证的** | 我们设完平面源后，**GPU present 会不会把平面基址改回去**。离线证不了（需要真机）。载荷已经把这条做成**可测量字段**：`repoints=N`（§6 情形 b）。 |

---

## 1. 交付物清单

| 文件 | 作用 |
|---|---|
| `port/gx9/nova_min/plane_gx9.h` | 契约常量 + 9 字描述符 + 选址/红线 + 编译期断言（**唯一需要看懂的头文件**） |
| `port/gx9/nova_min/plane_test.c` | 载荷本体（设备/宿主同一份源码，`-DPLANE_HOST` 切宿主） |
| `port/gx9/nova_min/plane_host.[ch]` | 宿主模型：三块内存 + 固件 API 的 **0x44 字节配置模型** |
| `port/gx9/nova_min/plane_selftest.c` | 宿主 50 项断言（含回滚、拒绝路径、repoint 计数） |
| `port/gx9/nova_min/emu_plane.py` | **契约证明器**：在 unicorn 里执行**真实固件函数体**，32 项断言 |
| `port/gx9/nova_min/emu_payload.py` | **端到端**：执行 `out/GX9LDR_PLANE.BIN` 的机器码，调进真实固件函数体 |
| `port/gx9/nova_min/contract_scan.py` | 反汇编/BL 调用者扫描工具（本报告所有静态结论的来源） |
| `port/gx9/nova_min/bl_probe.py` | BL 扫描器自检（"0 个调用者"必须有意义，先证明扫描器能找到别的调用者） |
| `port/gx9/nova_min/build_plane.sh` | 一条命令：编译→链接→GXLD→宿主测→门禁→`out/GX9LDR_PLANE.BIN` |
| `port/gx9/nova_min/check_plane.py` | 门禁 37 项（ABI/内存图/契约在二进制里/漂移/红线/复跑两个仿真器） |
| `out/GX9LDR_PLANE.BIN` | **上机产物**（`a:\GX9LDR.BIN` 改名拷到卡根即可） |
| `port/gx9/nova_min/out/plane/` | 构建证据：`.elf/.disasm.txt/.nm.txt/.readelf.txt`、`plane_selftest.log`、`emu_plane.log`、`emu_payload.log`、`emu_payload_refuse.log` |

复跑：

```sh
sh port/gx9/nova_min/build_plane.sh --out port/gx9/nova_min/out/plane   # 全流程
python port/gx9/nova_min/emu_plane.py                                   # 契约 32 断言
python port/gx9/nova_min/emu_payload.py                                 # 端到端
python port/gx9/nova_min/emu_payload.py --expect-refuse 1               # 拒绝路径
```

---

## 2. 契约（逐条有证据，不是"看注释猜的"）

### 2.1 函数身份：这个地址真的是"设 Gfx 平面源"那个函数

| 证据 | 内容 |
|---|---|
| 映射来源 | `reports/symbol-hunt.md` §2.10：GX80 v1.2 `0x000D027A` = `SET_SRC`（`repo/developer/src/disp.c:22`）→ GX9 `0x0405F850`，证据 = 唯一序言 + 逐指令同构 + postboot 恰好两次调用。 |
| **本条新证据（原报告没有）** | 函数体内嵌着**它自己的日志格式串**：`0x0405F874` 取字面量 `0x0405FABC` → `0x04444B7C` = `"AVIO_PLANE_SetGfxDisplaySource(output:%d,lcdevf:%d,selPlane:%d,area.vSize:%d)"`。同一段代码隔壁 `0x0405FC7C` 是**兄弟函数** `"AVIO_PLANE_SetOsdDisplaySource()…"` —— 也就是"Gfx / Osd 两个近亲函数"这个歧义**被字符串消掉了**（`emu_plane.py` 断言 `L5`）。 |
| 兄弟函数在哪 | `0x0405FBA8` 是 `SetOsdDisplaySource` 的薄壳（尾调 `0x0405F1BA`）。两者是同一模板的两份实例，**只有字符串能区分**，所以这条必须写下来。 |

### 2.2 参数个数 = **2**（这条不允许猜，所以用实验证）

`r0` = 描述符指针，`r1` = `cb`。证明方法（`emu_plane.py` T2）：把 `r2/r3` 分别填 `(0xDEAD0002,0xDEAD0003)`、`(0xFFFFFFFF,0xAAAAAAAA)`、`(0,0)` 三组跑真实函数体，
**固件写出的 0x44 字节配置三次逐字相同** → 函数从不读 r2/r3。函数序言 `push.w {r4-r8,sb,sl,fp,lr}; sub sp,#0xD4` 之后只 `mov r4,r0 / mov r6,r1`。

### 2.3 返回值与 `cb` 语义

| 事实 | 证据 |
|---|---|
| 成功返回 `0`（`[sp+0xCC]` 初始化为 0） | `0x0405F85E` 初始化、`0x0405FB9C` 读回 |
| `cb == 0x0406EB1D` 是**哨兵**：既不进也不出临界区 | 进场 `0x0405F882..886` 比较后 `beq` 跳过 `0x406E49A`；出场 `0x0405FB8A..98` 比较后跳过 `0x406117A`。**两个真实调用者传的都是它**（`0x47F202E` / `0x47F3282` 的字面量都指向 `0x0406EB1D`） |
| `cb == 0`：走另一条出场路径 `0x406122E(2)` | `0x0405FBA0`；`emu_plane.py` T4 |
| 其它 `cb`：先 `0x406E49A(7, cb)`；返回负数 → 函数返回 **4** 且什么都编程 | `0x0405F888..898`；T5 |
| **我们用哨兵** | 与固件自己完全一致，不引入它没做过的加锁动作 |

### 2.4 描述符 = 9 个字（实测映射）

| 我们的 `struct` | 偏移 | 固件写进 0x44 配置的位置 | 实测变换 | 含义 |
|---|---|---|---|---|
| `out` | 0x00 | `C[0x04]` | 直传 | 输出 0/1 |
| `sel` | 0x04 | `C[0x08]` | 直传 | 平面选择子；**6 = 图形/UI 平面**（→表槽 0） |
| `addr` | 0x08 | `C[0x0c]` | 直传（bit28 由调用者带） | 源地址 |
| `stride` | 0x0c | `C[0x14]` | `(s[3]+0x3F)>>6` | **行跨距**（64 B 单位），不是缓冲大小 |
| `hpos` | 0x10 | `C[0x20]` | `+ 驱动 dx` | 平面窗口水平位置 |
| `vpos` | 0x14 | `C[0x24]`、`C[0x28]` | `+ 驱动 dy`（写两次） | 垂直位置 |
| `hsize` | 0x18 | `C[0x18]` | 直传 | 窗口宽 |
| `vsize` | 0x1c | `C[0x1c]` | 输出 1 时 `>>1`（隔行） | **窗口高** |
| `lcdevf` | 0x20 | 不进表 | 作 `0x406E60A` 的入参 | 驱动偏移查询（0 = 主 LCD） |

- `C[0x10] = s[2]`（输出 0）/ `s[2]+s[3]`（输出 1，第二场）
- `C[0x00] = 0x406E602(out)` 的返回值（驱动基值，**不由调用者给**）
- `C[0x38]=0x2D, C[0x3C]=0, C[0x40]=1` 是函数自己写的固定尾巴（`0x0405F90C..912`）
- 断言：`emu_plane.py` T1.0…T1.16（17 条），其中 T1.12 还核对了"交给硬件编程器 `0x0407FE3C` 的配置"与写回表里的**逐字相同**。

**`stride` 为什么是行跨距**（这条最容易搞错，写清推理链）：`C[0x14]=(s[3]+63)>>6`；GX80 的 1280×720×4 OSD 跨距是 5120 = `0x50×64`（`repo/developer/sdk` / `emu.py:139-148`）；输出 1 时 `C[0x14]<<1` 同时 `C[0x1c]>>1`（隔行两场，同奇偶行间距翻倍、场高减半）、`C[0x10]=s[2]+s[3]`（第二场起点）。三者只有"行跨距"这一种解释能同时成立。

### 2.5 描述符**不必长寿**：函数会把它抄进固件自己的表

```
0x0405F850  AVIO_PLANE_SetGfxDisplaySource(struct *s, u32 cb)
  memset(sp+0x14, 0x44)                       ; 局部配置
  按 §2.4 归一化 s[*] → C[0..0x40]
  0x407FE3C(C)                                ; 真正编程硬件
  0x405F130(0x16, ctx) ; 0x405FC26(0x16, ctx) ; 平面脉冲：MMIO 0x60000+0x16*0x40 = 0x60580 置位/清位
  memcpy(table + idx*0x44, C, 0x44)           ; ← 抄进固件表
  return 0
```

| 项 | 值 | 证据 |
|---|---|---|
| 表基址（输出 0） | `0x05F8D890` = 字面量 `0x0405FAB8` 的值 `0x05F8D7D0` + `0xC0` | `0x0405F98C`/`0x0405F990`；`emu_plane.py` L1 |
| 表基址（输出 1） | `0x05F8D9A0` = 上者 + `0x110`（=4 槽×0x44） | 字面量 `0x0405FCB8` = `0x05F8D890`，`+0x110`；L2 |
| 每槽 | `0x44` 字节 / 17 字 | 两处 `memcpy(...,0x44)` |
| `sel → 槽` | `6→0`、`18→1`、`19→2`、`20→3`、其它 `→0`（执行**固件自己的** `0x0405FC5A`） | T3 |
| 驱动状态区 | `0x05EC414C`（字面量 `0x0405FA70`），函数读 `[+0xc]`/写 `[+0x14]`/`[+0x1c]` | L4、`0x0405F91E..93C` |

> 这一条是方案能"只用栈上的描述符"的原因；也是**回滚**能实现的原因：把原表项反推回一个描述符再调一次即可。

### 2.6 现有调用者：**只有两处**，都在显示模式建立/切换上

静态 BL 扫描（`contract_scan.py --callers 0x405f850`，扫描器自检见 `bl_probe.py`：`ui_redraw` 能找到 453 个调用者、`memset` 623 个，所以"0 个"是有意义的 0）：

| 段 | 调用点 | 上下文 |
|---|---|---|
| `program`（`0x3E80000` 起） | **0 处** | — |
| `postboot1`（`0x47F0000` 起） | `0x47F2032`、`0x47F328C` | 都是"显示模式建立 / 显示切换后重新指向"。`0x47F1FCA` 那个函数从对象 `[r5+0x28]` 决定 `out`（0 或 1），`sel` 恒为 6，`addr` 来自 `0x47F40E0(obj->0x2c, &local)`，`size` 来自第 3 个入参，`h/v` 来自栈参数 |
| 32 位字面量 `0x0405F850|1` | **36 个明文段里一次都没有** | 所以连"通过函数指针表调用"都需要运行时算地址，可能性低（但静态不能证否，如实记录） |

**这条是本方案最关键的一条静态证据**：固件改变图形平面源**只走这两条路**（模式建立时），没有"每帧重设"的调用者。推论（**假设，需真机证伪**）：我们一次性设置的源会保持到下一次显示模式切换。它的上界同样要说清：如果 GPU present 直接写平面基址寄存器（不经这个 API），静态扫描看不见 → §6 情形 b。

### 2.7 顺带把 `swap` 漏斗的契约也测了（本方案不用它）

| 项 | 实测 |
|---|---|
| 地址 | `0x0480A442`（`push {r4,r5,r6,lr}` 之前 4 字节 = `40 4a 70 b5`，与 `disp.c` 的 `SWAP_ORIG` 逐字节一致 → GX9 上这个桩位成立） |
| 参数 | **2 个**：`r0` = EGL surface 句柄，`r1` = `int *idx_out` |
| 返回 | 恒 `1`；`*idx_out` = 缓冲区索引（`0x4809F10` 的返回值，函数内 `str r0,[r4]`） |
| 前置 | `ldr r2,[pc,#0x100]` 取字面量 `0x480A544` = `0x07DF5BFC`，`subs #0x14` 后 `ldr r0,[r2,#4]`（= `0x07DF5BEC`）取 EGL 状态句柄 |
| 内部 | `0x47F9CE6(surface, state)` 然后在 `0x4809F10` 里用消息 id `0xE010`/`0x3028` 走 EGL/AVIO 队列 |
| 调用者 | 只有 `0x47F4218`（present 路径）—— 所以它是**每帧**入口 |
| **本方案是否需要** | **不需要**。我们不拦截、不抑制、不复制任何帧；只在显示模式级改一次源。若真机证明 present 会覆盖源（`repoints>0`），下一步才需要在这个桩位挂钩（届时用的是上表这套契约）。 |

### 2.8 与 v1.2 NOVA 的独立交叉：`disp.c` 的说法逐条对上

| `repo/developer/src/disp.c` | 本轮的实测 | 一致？ |
|---|---|---|
| `disp_setsrc(s, cb, site)` 钩住 `SET_SRC` | 同一函数，2 参 | ✅ |
| `s[0] <= 1`（输出 0/1） | `C[0x04]=s[0]`，且函数按 0/1 分两条路 | ✅ |
| `s[1] == 6` | 固件两个调用者都写 6；`6→`表槽 0；日志叫 `selPlane` | ✅ |
| `s[2] & 0x10000000` 是"总线句柄位"，要保留 | 我们**照抄实时表里的这一位**，不自己发明 | ✅ |
| 改可见性要持 13 号锁 | `lock13_acquire 0x0406C278` / `release 0x0406C6D6` 存在（本方案不改可见性，不用） | ✅ |
| `SHADOW_D`（寄存器影子）+0x120 = UI 平面源 | GX9 对应地址仍是 REFUSE，本方案**不需要**它 | — |

---

## 3. 最小可行方案

### 3.1 为什么不"放一整帧"

`reports/nova-minimal.md` §3.3-C 算过：720×480×4 = 1,382,400 B，1280×720×4 = 3,686,400 B，而载荷槽从 `_end` 到 journal 只有约 1 MiB。
本轮实测：`_end = 0x00A14840`，可用到 `0x00B1D800`（journal）= 0x108FC0 ≈ **1.04 MiB**，确实塞不下 3.6 MiB 的实时帧。

**于是把"必须一整帧"这个前提证明掉**：这个 API 的 `vSize` 是**平面窗口高度**，不是"整屏必然"。既然固件自己就用它建不同尺寸的窗口（OSD/画中画/不同模式），
我们就可以：**源地址 = 我们的缓冲，stride/hSize 照抄实时表，vSize 缩到我们缓冲装得下的行数**。硬件只会去取 `vSize × stride` 字节——正是我们填满的那段。

### 3.2 选址（为什么这块 RAM 一定是我们的）

| 项 | 值 | 理由 |
|---|---|---|
| 缓冲 | `0x00A40000 .. 0x00B10000`（832 KiB） | 在载荷自己的 memplan 槽 `0xA13000..0xB33000` 内；loader 只写"文件长度"（本文件 6,204 B → 只到 `0xA14840`），**碰不到** 0xA40000；journal/stub 在 `0xB1D800`/`0xB1EF00`，在我们上界之外（`check_plane.py` 断言） |
| 已知冲突 | `reports/gx9-memory-map.md` 把 `0xA1F000` 留给 NOVA.BIN 安装区 | 本载荷**不装** NOVA.BIN；将来若装，必须把 `FB_BASE` 挪走（头文件里写明了） |
| 为什么不用 0x06400000 以上 | 那是探索性空闲区，没有"属主"证据；槽内窗口有 memplan 白纸黑字 | 风险优先 |

### 3.3 描述符取值：**全部来自实时表，只换源地址**

```
读 0x05F8D890 的实时表项（固件开机建立 UI 平面时写的）：
  C[0x04] must be 0（输出 0 = LCD）   C[0x08] must be 6（图形平面）
  stride = C[0x14] * 64     hsize = C[0x18]     vsize = C[0x1c]
  addr   = C[0x0c]          （bit28 原样带走）
行数 = min(vsize, 832 KiB / stride)，要求 >= 32 行
描述符：{ out=0, sel=6, addr=FB_BASE|(C[0x0c]&0x10000000),
          stride, hpos=0, vpos=0, hsize, vsize=行数, lcdevf=0 }
调用：plane_set_source(&desc, 0x0406EB1D)
```

**没有一个几何数字是常量**（除了"窗口至少 32 行"这个安全阈值）。`hpos/vpos` 取 0：函数会给它们加驱动自己的 dx/dy（实测 `C[0x20]=s[4]+dx`、`C[0x24]=C[0x28]=s[5]+dy`）；
固件自己传的 h/v 无法从表里反解（dx/dy 混在一起），所以取 0 是"最接近"的中性值，代价最多是画面平移 dx/dy 像素——对"看到自己的内存"这个判据无影响。

### 3.4 时序（`entry()` 的七个阶段，失败即返回）

```
0. 版本闸：读 0x0405FAB8，必须 == 0x05F8D7D0（+0xC0 == 表基址）。
   → 固件不是我们测的那版就 REFUSE(8)，一个字节都不写。
1. 等实时表（最多 8 s，250 ms 轮询：卡挂载回调时机早，必须给显示初始化留时间）：out==0 && sel==6 && 几何合理。
   → 超时 REFUSE(1/2)；日志同时记 shape_out1 / tbl0_addr / tbl1_addr（用来判断屏在哪个输出）
2. 算行数/跨度；< 32 行 → REFUSE(4)
3. 填图（顶端 64 行纯品红 0xFF00FFFF，其余 64×64 品红/白棋盘）+ dcache_clean(0x0432688C, ARM) 一次
4. 调 plane_set_source（1 次）：took = 表里的源地址是否变成我们的
   → 返回非 0 → REFUSE(5)（此时还没回滚：什么都没改）
5. 保持 15 s：每 500 ms 读一次表 —— 若源地址不再是我们的，计 repoints++ 并记 last_repoint，
   然后**再调一次**把它压回来（idempotent，等价于 v1.2 NOVA 的 disp_setsrc 钉住）
6. 回滚：用表里原值反推描述符，再调一次（原 addr/stride/hsize/vsize 精确还原；h/v 取 0）
   rollback_ok = 表里源地址是否回到原值；rc2 != 0 → REFUSE(6)；rollback_ok==0 → REFUSE(7)
7. 写 a:\NOVAPLN.LOG（25 行，见 §4.1 样例）
```

### 3.5 回滚（三层，全部 fail-closed）

| 层 | 条件 | 行为 |
|---|---|---|
| 编译期 | 缓冲与载荷镜像/ journal 重叠；描述符不是 9 字；表不在 RAM | `_Static_assert` 直接编译失败 |
| 运行期-拒绝 | 版本闸/表框/几何/行数/调用返回 | **一次调用都不发**，只写日志 |
| 运行期-回滚 | 保持期结束 / 中途 rc≠0 | 再调一次把原源地址写回；`rollback_ok` 写进日志 |
| 兜底 | 掉电 | 全部改动在 RAM；重启即复原。**不写 flash/EEPROM、不加 code patch、不碰 0x70/0x40000000** |

---

## 4. 静态/离线证据（37 项门禁，逐项可复跑）

`sh port/gx9/nova_min/build_plane.sh` 的 `check_plane.py` 输出（节选，完整见 `out/plane/`）：

```
# 1. card ABI            GXLD / size word == file size / ELF entry == 0xa13009 / 6,204 B
# 2. memory plan         _end 0x00A14840 <= FB_BASE 0x00A40000 ; < slot 0xB33000 ; < hole 0xC40000
# 3. contract in binary  0x0405F851, 0x0406EB1D, 0x05F8D890(+0xC), 0x0405FAB8, 0x10000000×4, 0x00A40000
                        "only vetted firmware entry points are called"
# 4. header drift        plane_gx9.h 的 6 个常量 == 检查器自己的副本
# 5. red lines           no 0x40000000 ; no GX80 OSD0/屏幕记录 ; 整图无任何 GX80 v1.2 地址
# 6. link hygiene        no undefined symbols
# 7. host selftest       50 checks, 0 failed
# 8. emu_plane.py        real firmware body: ALL PASS (32 assertions)
# 9. model vs firmware   同一描述符，0x44 字节配置逐字相同
# 10. emu_payload.py     编译后的 BIN 端到端：ALL PASS（调进真实函数体 32 次）
# 11. emu_payload.py     空表 → REFUSE，API 0 次进入，表未被写
37 checks, 0 failed
```

### 4.1 最有说服力的那份日志（`emu_payload.py`，编译后的载荷自己写的）

```
# entry() returned 0
# API entries=32  sleeps=30  clean=1  fs_open=1  fs_write=1
# final table C[0..10] = 12340000 00000000 00000006 05000000 05000000 00000050 00000500 000002d0 00000011 00000022 00000022
#   NOVA-GX9 plane-present (self-built plane)
#   verdict=OK
#   why=0x00000000
#   shape=0
#   shape_out1=1
#   tbl0_addr=0x05000000
#   tbl1_addr=0x00000000
#   waited_ms=0
#   fb=0x00A40000
#   lines=166
#   stride=5120
#   hsize=1280
#   vsize=720
#   span=0x000CF800
#   fb_ck=0x008B285D
#   calls=32
#   reissues=30
#   repoints=0
#   took=1
#   rc=0
#   rollback=1
#   rc2=0
#   rollback_ok=1
#   status=0x03E9F100
```

注意 `final table C[8]=0x11, C[9]=0x22`：这是回滚时我们把 `hpos/vpos=0` 再交给函数、函数又加了驱动 dx/dy 的结果——**源地址（C[3]）精确还原**，
位置最多差原 `hpos/vpos`。这一行是"回滚是有损但可接受"的量化证明，不是文字承诺。

---

## 5. 预期现象（判据，按出现顺序）

| # | 现象 | 判据 |
|---|---|---|
| 1 | 开机 → 正常进实时取景 | 不黑屏、不卡住（载荷只在卡挂载回调里跑，不装 patch） |
| 2 | 约 4 s 后**屏幕上部约 166 行变纯品红**（stride 5120 时；实际行数见日志 `lines=`），其下接 64×64 品红/白棋盘 | 出现 = **我们的内存正在被扫描输出** |
| 3 | 15 s 后**自动恢复原 UI** | 回滚生效 |
| 4 | 卡根多出 `a:\NOVAPLN.LOG` | 见 §4.1 字段；`verdict=OK` / `took=1` / `rollback_ok=1` |
| 5 | `repoints=0` | 固件在保持期**没有**改回源地址（静态证据的正面确认） |
| 6 | `repoints>0`（尤其 `last_repoint=0x05xxxxxx`） | present/GPU 把源改回去了 → 见 §6-b，这条路要升级到"每帧钉住" |
| 7 | 若 `verdict=REFUSE`：看 `why` 与 `shape_out1`/`tbl1_addr` | §6-a 分诊表 |

颜色说明：OSD 字序是 `0xRRGGBBAA`（`repo/developer/src/gfx.c:g_to_osd`），品红 = `0xFF00FFFF`。
若 Gfx 平面实际是别的字节序，颜色会变成"另一种纯色 + 双色方块"，**形状判据仍然成立**（所以图案用两种高对比色，而不是只用一个颜色）。

---

## 6. 若失败，下一步查什么（按现象分诊）

| 现象 | 最可能原因 | 动作（都已备好工具/常量） |
|---|---|---|
| **a.** 屏幕完全没变化，日志 `verdict=REFUSE why=1/2` | 实时表里没有 (out=0, sel=6) 的项：屏可能挂在**输出 1**，或表还没建立 | 看日志 `shape_out1` 与 `tbl1_addr`：若 `tbl1_addr` 是 `0x05xxxxxx` 且 `shape_out1=0`，说明屏在**输出 1**（电视/HDMI 面板路径）。切过去要三处改动（本版没做，因为离线只能靠模型验证，不想把未测的逆变换带上机）：① `shape_problem()` 改为 `shape_problem_out(PLANE_OUT_TV)`；② `entry()` 里 `c_orig[]` 改用已备好的 `cfg_read1()`（表基址 `PLANE_TABLE_OUT1`）；③ 描述符与回滚都要先做固件那条 out=1 的**逆变换**（函数对 out=1 会 `C[0x14]<<=1`、`C[0x1c]>>=1`、`C[0x10]=addr+stride`，所以传参要 `stride/2`、`vsize*2`）。若两表全空，说明调用时机太早 → 加大 `PLANE_WAIT_MS` |
| **b.** 日志 `verdict=OK took=1`，但屏幕**没变**或**闪一下又回去** | GPU present 每次都会写平面基址（静态扫描看不见的路） | ① 看 `repoints`：>0 已证明；② 升级方案：在 `0x0480A442` 挂 `b.w` trampoline（§2.7 的契约已备），每次 present 后重新钉住源；③ 或走可见性 applier（`0x0406C368`）把 UI 平面关掉再换源。**②③ 都需要 code patch，必须单独评审 + journal 回滚** |
| **c.** 屏幕全黑/花屏，且 15 s 后仍不恢复 | 平面窗口高度太小被硬件拒绝（underrun），或描述符语义有偏差 | 加 `--hold 5000` 缩短暴露时间；下次把 `vsize` 用实时值（需要更大缓冲：挪 FB 到 0x06400000 以上的空闲区，或把 `FB_BYTES` 提到槽上限）；再不行换 `sel=18/19/20`（OSD 平面）做对照实验——**断电重启一定恢复** |
| **d.** 出现棋盘但斜纹/错位/重复 | 表里的 `stride` 不是当前模式的真实跨距 | 交叉验证：日志里的 `stride` 与 `0x384000/720=5120`、pb1 `0x47F2046` 的 `movw #0x360`(864)/`movw #0x1e0`(480) 两个候选比对；把 `--hold` 内的日志改成记录每次读到的 `C[0x14]` |
| **e.** 相机停在开机画面不动 | 载荷阻塞太久（默认 15 s） | `sh build_plane.sh --hold 3000` 重编（日志仍会写） |
| **f.** 没有日志文件 | 卡写保护/写失败（错误被静默吞掉，这是刻意设计） | 先跑现成的 `payload_ramdump.c` 确认卡写链路；或看 `GX9OK.TXT` 是否还能生成 |
| **g.** 开机就报错/不进系统 | 载荷抛异常（不该发生：所有访问都是直读直写 + 长度自检） | 拔卡即恢复（loader 只在有 `a:\GX9LDR.BIN` 时进载荷） |

---

## 7. 风险（含"写坏描述符会黑屏"）

| 风险 | 触发 | 后果 | 缓解 / 可恢复性 |
|---|---|---|---|
| 描述符语义有偏 → 平面读到非法区域 | 我们对字段的理解错 | 花屏或黑屏；固件 UI 被我们的画面顶掉 | 只换源地址、几何全抄实时表；15 s 后回滚；**RAM only，断电恢复**；下一次显示模式切换固件也会重设 |
| 平面窗口高度 < 面板 → underrun | 我们缩短 `vsize` | 黑屏 / 只显示我们那条带 | `PLANE_MIN_LINES=32` 下限；回滚；断电恢复 |
| 我们的缓冲被后续装载覆盖 | 将来 payload 变大或装 NOVA.BIN | 平面指向被改写区域 → 花屏 | `check_plane.py` 断言 `_end <= 0xA40000` 且文件 ≤ 0x2D000；头文件写明与 `0xA1F000` 的冲突 |
| 固件版本不同 → 表基址漂移 | 相机刷了别的固件 | 我们会写到错误的 RAM | 版本闸 `literal_ok()`：`0x0405FAB8` 必须是 `0x05F8D7D0`，否则 REFUSE 且零写入 |
| 32 次调用与固件渲染竞争 | 保持期反复钉住 | 闪/撕裂，最多影响观感 | 500 ms 间隔、幂等；不改变可恢复性 |
| 载荷阻塞开机 | 15 s 保持 | 开机慢 | `--hold/--reissue` 可调；日志里 `waited_ms` 记录实际等待 |
| 写 flash / 变砖 | — | — | **不做**：只用 `fs_*` 写卡根一个日志文件；无 UPD、无 code patch、无 EEPROM |

---

## 8. 复用与"为什么不自研"（AGENTS.md 规则 1）

| 要做的事 | 复用什么 | 许可 | 不自研的理由 |
|---|---|---|---|
| 执行真实固件函数体做契约证明 | **unicorn 2.1.4** + **capstone 5.0.7** | BSD-3 / BSD-3 | 自己写 ARM 解释器没有任何好处；项目已在用（`out/sim`、`test_nvdraw_unicorn.py`） |
| ELF 读取 | 项目自己的 `check_min.py:Elf`（import 复用） | 本项目 | 不重复造 30 行 ELF 解析器，且两者口径一致 |
| 反汇编/调用者扫描 | 项目 `contract_scan.py`（新，~120 行）+ `bl_probe.py` 自检 | 本项目 | BL 扫描必须先自证能找到已知调用者，否则"0 个调用者"没有意义 |
| 载荷链接/memplan 断言 | `port/gx9/nova_payload_gx9.ld` | 本项目 | 锚点、`_end` 上界、1 MiB 上限都在里面，绕开它等于绕开 fail-closed |
| v1.2 的平面源语义 | `repo/developer/src/disp.c`（NOVA 上游） | MIT + Commons Clause（只在 `repo/` 读，不复制代码） | 作为**独立交叉证据**（§2.8），不是抄实现 |

---

## 9. 待办（登记给 lead；本轮按"只写报告"的约束未改台账）

| # | 事项 | 为什么这轮不做 | 建议台账 |
|---|---|---|---|
| 1 | **真机跑一次** `a:\GX9LDR.BIN = out/GX9LDR_PLANE.BIN`，回读 `a:\NOVAPLN.LOG` | 需要相机与操作员 | 建议新登记，与 T109 同批（都要插卡） |
| 2 | 若 `repoints>0`：在 `0x0480A442` 挂 trampoline 每帧钉住源 | 需 code patch（要单独评审 + journal 回滚），且要先有 1 的结论 | 建议新登记 |
| 3 | 若 `shape_out1=0`：把输出切到 1 | 先等 1 的真机日志 | 1 的子项 |
| 4 | 用实时表里的 `C[0x14]/C[0x18]/C[0x1c]` 反推 GX9 屏参数，回填 `reports/gx9-memory-map.md` | 需真机值 | 1 的子项 |
| 5 | 把"plane 表就是屏幕几何的权威来源"写进 `CURRENT.md` 已解析清单 | 等真机确认 | 1 之后 |

---

## 10. 证据索引（每条结论 → 出处）

| 结论 | 出处 / 复跑命令 |
|---|---|
| `0x0405F850` 是 **Gfx**（不是 Osd） | `emu_plane.py` L5（字符串 `0x04444B7C`）；`contract_scan.py --words 0x405fabc --count 1` |
| 9 字描述符 + 字段映射 | `emu_plane.py` T1.0–T1.16；`plane_gx9.h` §FIELD MAP |
| 参数 = 2（r2/r3 不读） | `emu_plane.py` T2.1/T2.2 |
| 哨兵 `cb=0x0406EB1D` | `emu_plane.py` T1.15/T4；`contract_scan.py --dis 0x405f874 --len 0x20` |
| 表 `0x05F8D890` / 槽 0x44 / sel→槽 | `emu_plane.py` L1/L2/T3；`contract_scan.py --dis 0x405f8f0 --len 0x30` |
| 只有 2 个静态调用者 | `contract_scan.py --callers 0x405f850`；扫描器自检 `bl_probe.py` |
| 没有 `0x0405F850` 的 32 位字面量 | `python -c` 搜 `out/gx9_dec/*.bin`（§7 命令见 `reports/nova-minimal.md` §8 同款写法） |
| swap 漏斗契约 | `contract_scan.py --dis 0x480a442 --len 0x20`；字面量 `0x480A544`；调用者 `0x47F4218` |
| payload ABI/内存图/契约在二进制里 | `check_plane.py` §1–§6（37 项） |
| 逻辑正确（拒绝/回滚/repoint） | `plane_selftest.c` 50 项（`out/plane/plane_selftest.log`） |
| 编译后的载荷真能跑 | `emu_payload.py`（`out/plane/emu_payload.log`、`emu_payload_refuse.log`） |
| 构建参数与哈希 | `out/plane/build-info.txt` |
