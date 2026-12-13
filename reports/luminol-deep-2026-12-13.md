# Luminol 深读：四块机制拆解与 GX9 可借清单

> **来源**：`LumiMod/Luminol`，`commit 292e96e3ca043db365a645f96f7a3e82d4d6d6c6`（2026-12-10），**MIT**。
> 本地只读副本：`out/luminol/src/`（183 文件，`.c` 55,474 行 + `.h` 27,202 行，5.6 MB）。
> **许可**：MIT，允许借实现细节；本文引用处均标注 `文件:行号`，落地时保留出处注释。
> **范围**：本文**只读** Luminol。没有改动我们任何代码、台账、卡包；唯一的写是本报告。
> **前提警告**：S5（MC801 / Venus，ARMv7-A + NEON）与 GX9（MC282，另一颗 ISP）不是同一硬件。
> 下文凡"需要 GX9 上验证"的，都标 **[待验]**；凡"由代码直接读出"的，标 **[码]**；凡"由我们仓库已有证据支撑"的，标 **[我]**。

---

## 0. 结论先行

**① 17³/33³ 根本不在硬件里 —— 这是一条纠正性结论，比"怎么借"更重要。**

Luminol 的取景硬件 LUT 和我们**一模一样，也是 9³（729 节点）× 6-bit**。
17³/33³ 是**纯 CPU 侧**在静态照片的 YUV 缓冲上做 NEON 四面体插值，然后交给硬件 JPEG 编码器，
24MP 一张约 **450 ms**。它的架构是"**9³ 给取景，33³ 给照片**"，两张表装在同一个 `.S5L` 文件里。
所以"它做到了 17³ 机内直出" ≠ "它有一块能吃 17³ 的硬件"。**我们缺的不是更大的硬件表，是照片路径上的 CPU 烘焙点。**

**② 熔断计数器在 RAM 里，16 字节，完全不碰 SD 卡 —— 这正好绕开了我们放弃熔断的那条死因。**

Luminol 的 `S5BootGuard` 是 `0x07202000` 处一个 16 B 结构体（magic + `consecutive_fail` + `total_boots` + `last_crc32`），
启动前置位、初始化成功后清零，连续 2 次失败则第 3 次启动进 `safe_mode` 不加载。
**它没有写文件、没有 fsync、没有 rename** —— 而我们 `navv17` 取消熔断的理由恰恰是"这个 FS 没有原子写"
（`port/gx9/navv48/cardgate.h:1-13` 原文）。**我们一直在找一个文件系统给不了的原语，而它压根没用文件系统。**

**③ 但它能这么干，是因为表放对了地方 —— 这是全文最可操作的一条。**

`0x07202000` 落在 `03_program.bin` **已装载 `.data` 终点之外**的尾洞里（`s5_memmap.h:19-20` 洞界 `0x070DD000`，
`.data` 终点 `0x070DC95C`），所以**镜像每次重装都不会覆盖它**。
而我们 navv24 的 `0x03E9F100` 在 `program` 段装载跨度**以内**，于是每次开机被镜像重写成 `00`，
计数永远归零 —— `reports/navv24-2026-12-11.md:179` 那张表就是这个结论。
**换算到 GX9：把计数器搬到 `program` 段装载终点（`0x03E80000 + 0x96F000 = 0x047F0000`）之外的空闲 DRAM，这条机制就活了。** [待验]

**最值得抄的三条**（详见 §5）：

| # | 抄什么 | 为什么 | 风险 |
|---|---|---|---|
| **1** | **RAM 熔断计数器 + "放在镜像装载范围之外"选址规则** | 它解开了我们已判死刑的功能，且零磨损、零 I/O、不可能撕裂 | 中：GX9 是否保留 DRAM、是否有可选洞，都要实测 |
| **2** | **`.S5L` 容器：一个文件同时装"9³ 取景表 + 大表"** | 我们 `LUT\*.cube` 与 `*.GX3` 现在是两套东西，缺"同一 LUT 的取景档与照片档"概念 | 低：纯 PC 端格式，可先只做工具链 |
| **3** | **"八分区尺寸 125/100/100/80/100/80/80/64"作为跨机型校验指纹** | 已实测 S5 的槽位空间与我们 `section+0x14E4` 的八分区尺寸**完全一致**（§1.4），可作为"这颗 ISP 是不是同族"的判据 | 低：纯分析手段 |

---

## ① 实时 3D LUT：17³ / 33³ 是怎么做到的

### 1.1 先纠正前提（关键）

任务里假设"它支持 17³/33³ 机内直出 ⇒ 硬件能吃 17³"。**代码和它自己的设计文档都否掉了这个假设。**

> 原厂 `AVIO_ReadLUTFile`（`0x067BE1BE`）→ `AVIO_ViewAssistSet`（`0x067BE50A`）→ SRAM 上传器（`0x065F3FEC` → `0x7C051E00`）
> **仅支持 `9³`（729 节点）× 6-bit RGB（`0..63`）** 的 8-octant 布局
> —— `docs/guides/photo-pipeline.md:213` **[码]**

也就是说：**S5 的硬件 3D-LUT 规格 = GX9 的 729 节点，同一个量级。**
Luminol 从来没有把 17³ 喂给 ISP，也做不到。

它的真实分工是：

| 画面 | 表规模 | 谁算 | 代码位置 |
|---|---|---|---|
| **取景 / 监看（Live View）** | **9³ × 6-bit = 729 节点** | **硬件**（SRAM 3D-LUT） | `sdk/include/common/s5_lv_lut.h:39-49` |
| **静态照片直出（SOOC JPEG）** | **17³ = 4,913 或 33³ = 35,937** | **CPU：3× Cortex-A7 + NEON** | `plugins/lut17.c:2153+` |

24MP / 33³ 的整张烘焙耗时：**约 450 ms/张**（`docs/user/plugins.md:81`）**[码]**。

> **对 GX9 的直接含义**：我们的 9³ 不是"落后"，而是**和 S5 同档**。想让"对数输入（V-Log）失真"变小，
> 唯一的路是**在照片路径上加一层 CPU 高精度烘焙**，不是去找更大的硬件表。
> 而 Luminol 的 450 ms 是 3 核 A7 跑出来的 —— GX9 也是 ARMv7-A + NEON（`clang --target=armv7a-none-eabi`，`reports/abort8-2026-12-11.md:153`）**[我]**，
> 同 ISA，但**核数/主频/内存带宽全未知，必须实测** **[待验]**。

### 1.2 硬件侧：每帧吃多少节点

**[码]** `sdk/include/common/s5_lv_lut.h`：

```c
#define S5_VA_LV_SLOT_PTRS        0x08A9D47Cu /* uint32_t[8]: Slot 1..4 0xBEEF pointers */
#define S5_LV_BEEF9_WORDS         1472u
#define S5_LV_BEEF9_BYTES         (S5_LV_BEEF9_WORDS * 2u) /* 2,944 B (32B aligned) */
```

- 硬件一次只认 **729 节点**，打包 **1,472 个 `u16` = 2,944 B**（载荷 1,458 `u16` = 2,916 B + 32 B 头/尾填充）。
- **不是每帧上传**：只在"状态变化"时把表的**指针**挂进 `slot_ptrs[1]` 再 `lv_lut_apply(1,1,1)`（`s5_lv_lut.h:173-182`），
  随后靠 `force_dirty` / `LCD|HDMI dirty` 触发一次 SRAM 重灌。**逐帧是硬件从 SRAM 直接读表。**

**"有没有按需分块"—— 没有，也不需要有。** 729 节点的表常驻 SRAM，分块没有意义。
真正需要分块的**不是 LUT，是照片的分条**：33³ 烘焙按 `S5PhotoSlice`（抽稀视图的余数相位）分条处理，
保证每个物理行**严格处理一次**、不重复叠染（`docs/guides/photo-pipeline.md:99-102`）**[码]**。

### 1.3 大表放在哪：不在 mmap、不在 DMA 缓冲、就是一块堆

**[码]** `plugins/lut17.c:116-133` 定义了整块载入缓冲：

```c
typedef struct {
    S5LHeader hdr;                          /*   64 B */
    uint16_t  beef9[S5L_BEEF9_WORDS];       /* +0x0040   2,944 B  9³ 取景表（原始） */
    uint32_t  ycbcr[S5L_YCBCR33_NODES];     /* +0x0BC0 143,748 B  33³ 活动表（已混强度） */
    uint32_t  ycbcr_raw[S5L_YCBCR33_NODES]; /* +0x23D44 143,748 B 33³ 原始表（100% 缓存） */
    uint8_t   tail_pad64[56];
    uint8_t   y17[S5L_YCBCR17_NODES];       /*  4,913 B 17³ 的 Y 专用表，L1 常驻 */
    uint8_t   tail_buf[IO_CHUNK_SIZE];      /*  4,096 B 流式 CRC 尾窗 */
} S5LLoadBuf;
```

**算账（脚本复算，非手算）**：

| 项 | 字节 | 说明 |
|---|---:|---|
| `sizeof(S5LLoadBuf)` | **299,569 B = 292.5 KiB** | 永远按 33³ 分配，即使用 17³ 的表 |
| 33³ 单份表 | 143,748 B = 140.4 KiB | 35,937 × `u32`（Y\|Cb<<8\|Cr<<16） |
| 17³ 单份表 | 19,652 B = 19.2 KiB | 4,913 × `u32` |
| 9³ 硬件表 | 2,944 B | 1,472 × `u16` |

**[码]** 分配方式（`plugins/lut17.c:1354`）：

```c
s_lut_buf = (S5LLoadBuf *)s_api->heap_alloc((uint32_t)sizeof(S5LLoadBuf), 64u);
```

即 **Tier-1 托管 DRAM 堆，64 B 对齐，一次分配、常驻**（`docs/reference/memory-map.md` 第三节）。
**没有 mmap** —— 它的文件 ABI 里根本没有 mmap（`sdk/include/s5_fs_abi.h` 只提供目录枚举 callback；
`s5_plugin_abi.h:57-63` 只有 `open/read/seek/close` 的流式接口），读大文件走 **4 KiB 分块流式**：

```c
#define IO_CHUNK_SIZE          4096u
/* plugins/lut17.c:1615 / 1866 用 s_lut_buf->tail_buf 做 4 KiB 滚动读 */
```

Stage-1 引导器的 DMA 弹跳缓冲是 **14 KiB**（`loader/s5_devkit_abi.h:37`），也是"分块读进 RAM、再 `ldr_copy_fast` 到目标"，
**不是把 SD 卡映射进地址空间**（`loader/s5_devkit_loader.c:194-204`）**[码]**。

> **时序账**：33³ 的 `.S5L` 是 146,756 B。S5 的 SD 读速实测 SDR50 约 40–45 MB/s
> （`docs/design/sd-driver-speed-analysis.md:130`）**[码]** ⇒ 一次装载约 **3–4 ms**。
> 所以"33³ 装不进/太慢"从来不是问题；**问题只在 RAM 和算力**。

### 1.4 表格式，以及它和我们 `section+0x14E4` 的同构性（本次最硬的发现）

#### 1.4.1 `.S5L` 容器（Luminol 自己定的格式）

**[码]** `tools/bake_s5l.py:3-22`（权威注释）+ `plugins/lut17.c:34-39`：

```
0x0000  64 B   S5LHeader: magic "S5L1" | ver | flags(bit0=9³, bit1=17³, bit2=33³)
               | crc32 | title[24] | reserved[23] | +0x3F photo_style
0x0040 2944 B  9³ 0xBEEF 打包表  {0xBEEF,1} + 729×2 u16
0x0BC0 19652 B 17³ 直连 YCbCr 表  4,913 × u32 = (Y | Cb<<8 | Cr<<16)
               索引 [cr_i*289 + cb_i*17 + y_i]  —— **Y 在最内层（连续 17 个）**
0x0BC0 143748 B 33³ 同上（33 版本时），索引 [cr_i*1089 + cb_i*33 + y_i]
```

17³ 总长 **22,660 B**，33³ 总长 **146,756 B**。**一份文件同时带"取景 9³"和"照片大表"** ——
这正是"取景看着像、拍出来也像"的工程保证。

#### 1.4.2 同构性：我做了实测

我们的表（`build/gx9/src/lut3d.h:15-24`、`lut3d.c:4-16`）**[我]**：

```
section image+0x14E4
  +0x000 u32 unit      +0x004 u8 flags      +0x006 u16 reg      +0x008 u32 mode(7=custom)
  +0x00c   729 节点 × {u16 a, u16 bc}
           8 个子格 at +0x00c/+0x200/+0x390/+0x520/+0x660/+0x7f0/+0x930/+0xa70
           **节点数 125,100,100,80,100,80,80,64**
  +0xb70 u8[8] 签名（固件靠它判断要不要重灌 729 节点）
```

**S5 侧 `BEEF9_SLOT_OFF[729]`（`plugins/lut17.c:427`）是"线性八分区序号 → 硬件槽号"的置换表。**
我复算了两件事（`python` 直接解表）：

```
count 729  min 0  max 728
is permutation of 0..728: True
slots [  0,125) -> 125  OK      slots [325,405) ->  80  OK
slots [125,225) -> 100  OK      slots [405,505) -> 100  OK
slots [225,325) -> 100  OK      slots [505,585) ->  80  OK
                                slots [585,665) ->  80  OK
                                slots [665,729) ->  64  OK
all octant blocks match GX9 sizes: True
```

**结论：S5 的 729 槽位空间，按 125/100/100/80/100/80/80/64 切成八段的尺寸，与我们的
`section+0x14E4` 完全一致。** 这不是巧合 —— 这是"按输入三元组奇偶性切 8 个八分区"这一族设计的必然尺寸
（偶数索引 5 个 × 奇数索引 4 个 ⇒ 5³=125、5²·4=100、5·4²=80、4³=64）。
两台的**节点排布语义同族，只是八分区的先后顺序与每节点的位打包不同**：

| 维度 | S5 `0xBEEF` | GX9 `section+0x14E4` |
|---|---|---|
| 节点数 | 729 | 729 |
| 每通道位宽 | 6 bit（0..63） | 6 bit（0..63） |
| 八分区尺寸 | 125/100/100/80/100/80/80/64 ✅实测一致 | 125/100/100/80/100/80/80/64 |
| 每节点打包 | `u16 r6 · b6<<6 · g4<<12` + `u16 g6>>4`（`lut17.c:490-520`） | `u16 a` + `u16 bc`（`lut3d.c:40-41`） |
| 通道语义 | **RGB**（表前是 RGB 域） | **Y / Cr / Cb**（表是 YCbCr 域） |
| 八分区顺序 | 固定置换表 `BEEF9_SLOT_OFF`（729 项硬编码） | `grp_order[8]={0,4,1,2,5,6,3,7}`（core,a-face,c-face,b-face,ac,ab,bc,corner） |
| 重灌触发 | 挂 `slot_ptrs[1]` 指针 + `force_dirty` | 8 字节签名变化 或 mode 变化 |
| 字节对齐 | 32 B | 4 B（`u16` 对） |

**能借的**：`BEEF9_SLOT_OFF` 那种"**把置换表当数据、不写死到代码逻辑里**"的做法，以及它**校验置换表的方法**：
`lut17.c:426` 注释写 "Verified ... 与原厂 `0x067BDF88` 经 `729/729` 全节点零差异核验" **[码]**。
我们 `lut3d.c:21-23` 已经把 `grp_order` 抽成表了，思路相同，这点我们不落后。

### 1.5 它怎么把 33³ 插进照片路径（GX9 要抄就抄这一段）

**[码]** `sdk/include/common/s5_photo_cdu.h:29-31`：

```c
#define S5_VA_CDU_ENC_CALL_A    0x0677A6E6u /* BL 0x068243C0 (Path A) */
#define S5_VA_CDU_ENC_CALL_B    0x06890D38u /* BL 0x068243C0 (Path B, primary still path) */
#define S5_VA_CDU_ENC_TARGET    0x068243C0u /* Stock CDU JPEG encoder entry */
```

**插的是"硬件 JPEG 编码器入口之前的那个 BL"** —— 编码器还没把 YUV 压成 JPEG，你的 NEON 循环就把
整块 Main YUV 原地改写完。要点全在"别叠两次"：

- 硬件会把同一张照片编两次（**估算 pass** 走无限码率占位，再走**正式 pass**），
  所以必须有 `8 槽跨通道 LRU + row0 指纹 + cfg_gen` 去重，否则 LUT 被叠 1.33×~2×
  （`docs/guides/photo-pipeline.md:69`、`s5_photo_cdu.h:20-28`）**[码]**。
- 它把这件事包成 Core 的"照片效果服务"，插件只注册 `process(ctx, S5PhotoPass*)`，
  完全不碰 CDU/DAG（`plugins/lut17.c:5628-5643`）**[码]**。

**这意味着 GX9 要抄 ①，前置条件不是"更大的表"，是"找到一个编码前的 YUV 改写点 + 一个能识别重复编码的办法"。**
Luminol 的 `photo-pipeline.md` 明确记载了它自己踩过的坑：**先挂 `07_postboot3 @ 0x877537A2` 是真机 0 命中**
（`docs/guides/core-engineering.md:237` 铁律 #10）**[码]**。我们如果去 GX9 上找照片点，**必须按同样方式证伪**，
不能只靠静态交叉引用。

### 1.6 GX9 落地：三档，按"代价/收益"排

| 档 | 做什么 | 需要多大内存 | 收益 | 风险 / 待验 |
|---|---|---:|---|---|
| **A（工具链，先做）** | PC 端把 `.cube` 生成为"9³ 取景表 + 17³/33³ 照片表"双档包，扩展我们的 `*.GX3` 头 | 0（PC 侧） | 让"同一 LUT 的取景档与照片档"成对存在，为 B/C 铺路 | 低。纯格式，可对拍现有 `cube2gx3.py` |
| **B（9³ 精修，不动硬件）** | 把 9³ 节点从"朴素点采样"改成"最小二乘拟合 33³ 目标"；并量化评估 6-bit 输出误差 | 0 | 同一硬件下直接降误差。**Luminol 没做这个**（它是点采样 + 抖动），属于我们的增量 | 低。全离线，`test/lut` 那套 ΔE 脚本可证 |
| **C（CPU 33³ 烘焙）** | 在 GX9 找编码前 YUV 点，NEON 四面体改写 | **17³ 单份 ≈ 31 KiB**（纯表 22.1 KiB + 4.9 KiB Y 表 + 4 KiB IO 窗）；**33³ 单份 ≈ 147 KiB**；**照抄双份 ≈ 292.5 KiB** | 真正解决"对数输入失真" | **高。** 见下 |

**C 档必须先回答的三个问题（缺一不可，全部 [待验]）**：

1. **GX9 有没有等价的"编码前 YUV 原地改写点"？** S5 的 `0x06890D38 / 0x0677A6E6` 是逆向出来的，
   GX9 未见对应物。`reports/firmware-map` 没有记录过照片编码点。
2. **GX9 有没有 ≥147 KiB（最好 300 KiB）连续可写 DRAM？** 我们现在 `payload_image` 已经 604,244 B，
   loader 上限 1 MiB（`out/gx9_memplan.json`）**[我]**，再加 292.5 KiB 的运行期堆是另一笔账。
   `kit/memplan.py` 能直接算，但它现在的 `monitor_gap` 只规划到 48 KiB。
3. **GX9 单帧有多少 ms 预算？** S5 是 450 ms@3 核 A7。GX9 核数/主频未知。

**诚实的判断**：C 档在 GX9 上**大概率不是这一轮能做的**（先要找到照片点，那本身是一个独立逆向任务）。
A 档+B 档现在就能做，且 B 档**收益/代价比最高**——因为我们今天的失真源有两个：
9³ 采样密度 **和** 6-bit 输出量化，B 档同时正面处理这两个。

### 1.7 附：它的两个"取景坑"，我们已经在同一条坑里（值得对照）

- **半按快门变色**：S5 半按 S1 时取景帧率 60→240 fps（DFD 对焦读出），**送进 AVIO 的上游画面本身就变了**，
  AVIO 那 26 个 3D-LUT/CSC/Gain 寄存器**零比特变化**。所以"半按切第二张表"消除不掉
  （`docs/guides/photo-pipeline.md:215`）**[码]**。我们 `hwlog-...-kodak.log` 里 `suppressed=1083`
  那一类现象，方向可能相同 **[待验]**。
- **回放双层 LUT**：回放/Auto Review 时若 Slot 1 还挂着自定义表，会对已经烘焙过的 JPEG **再叠一层**，
  并在缩放时反复 ON/OFF 抖动。它的处理是：`disp_mode==2` 时**强制恢复原厂 Slot 1 指针**并把
  `lv_lut_apply` 参数压成 `(0,0,0)`（`s5_lv_lut.h:277-333`）**[码]**。
  我们 `lut_hook.c` 有没有等价的"回放闸门" **[待验]** —— 这个成本极低（几行判断），建议直接比对。

---

## ② 熔断：连续异常重启 → 自动退回原厂

### 2.1 计数器存在哪？**RAM，16 字节，不在 SD/EEPROM/RTC**

**[码]** `sdk/include/s5_memmap.h:46-47`：

```c
#define S5_MM_BOOT_GUARD_BASE      0x07202000u
#define S5_MM_BOOT_GUARD_SIZE      0x00002000u /* 8 KiB: S5BootGuard (+0x00) & 4K Ring Log (+0x40) */
```

**[码]** `loader/s5_devkit_abi.h:52-53, 62-67`：

```c
#define S5_BOOT_GUARD_MAGIC       0x47423553u  /* "S5BG" */
#define S5_BOOT_GUARD_MAX_FAILS   2u

typedef struct {
    uint32_t magic;            /* S5_BOOT_GUARD_MAGIC */
    uint32_t consecutive_fail; /* incremented before entry, cleared to 0 after entry returns 0 */
    uint32_t total_boots;
    uint32_t last_crc32;
} S5BootGuard;
```

**就这 16 字节。** 没有文件、没有 EEPROM、没有 RTC RAM。紧邻的 `+0x40` 是 4 KiB 环形诊断日志（`"S5LG"`，
`sdk/src/s5_sdk_core.c:731-739`），也是纯 RAM。

### 2.2 怎么判断"异常重启"？**"表位在调用前，清零在成功后"**

完整状态机（**[码]** `loader/s5_devkit_loader.c`）：

```c
/* 144-152：进门前检查，够数就直接 safe_mode，连卡都不读 */
volatile S5BootGuard *bg = (volatile S5BootGuard *)(uintptr_t)S5_BOOT_GUARD_ADDR;
if (bg->magic == S5_BOOT_GUARD_MAGIC && bg->consecutive_fail >= S5_BOOT_GUARD_MAX_FAILS) {
    env->safe_mode = 1u;
    env->load_err  = S5_LOAD_ERR_SAFE_MODE;
    ...
    return;
}

/* 222-230：校验通过、要跳进 Core 之前，先把自己记一笔 */
if (bg->magic != S5_BOOT_GUARD_MAGIC) { bg->magic = MAGIC; bg->consecutive_fail = 0u; bg->total_boots = 0u; }
bg->consecutive_fail++;
bg->total_boots++;
bg->last_crc32 = crc;
ldr_dcache_clean(S5_BOOT_GUARD_ADDR, sizeof(S5BootGuard));

/* 238-247：Core 初始化成功返回 0 —— 才算"这次没出事"，清零 */
if (entry(env) == 0) {
    bg->consecutive_fail = 0u;
    ldr_dcache_clean(...);
    env->loaded = 1u;
    return;
}
```

**这就是"异常重启"的判据**，非常干净：
**我不是在数"复位了几次"，我是在数"有多少次走到了'即将跳进 Core'却没有走回来'成功'这一步"。**
中间任何形态的失败（返回非 0 / 卡死 / 看门狗复位 / 半路缺页）都等价，因为它**永远不会执行清零那句**。
不需要区分复位原因，不需要 RTC，不需要看门狗状态寄存器。

### 2.3 几次触发？**2 次失败 → 第 3 次启动进 safe_mode**

`MAX_FAILS = 2`。第 1 飞 `fail=1`（崩）、第 2 飞 `fail=2`（崩）、**第 3 飞进门前读到 `2 >= 2` ⇒ 不加载**。
用户文档口径一致："若新插件连续异常重启 2 次，Stage-1 自动进入 `safe_mode` 退回原厂"
（`docs/user/install-and-rescue.md:23`）**[码]**。

### 2.4 熔断后怎么让下次开机不加载？

**两个 flag，都在 RAM**：
- `S5BootstrapEnv::safe_mode`（`loader/s5_devkit_abi.h:76`，`env+0x0D`）—— 进门第一个判断就是它：
  `if (env->magic == S5_DK_ENV_MAGIC && (env->loaded || env->safe_mode)) return;`（`s5_devkit_loader.c:132`）
- 于是 Stage-1 **不读卡、不校验、不跳 Core**，按键照常透传原厂（它本来就是 passthrough 钩子），
  **相机以纯原厂状态启动**。

### 2.5 ★ 决定性的设计点：为什么这块 RAM 不会被镜像冲掉

这是**我认为本次最该抄、也最容易被抄错的一条**。

`0x07202000` 在 `03_program.bin` 的**尾部空洞**里：

- 尾洞区间 `0x070DD000..0x07266FFF`，共 1,576 KiB（`s5_memmap.h:19-20`）
- 而 `03_program.bin` 的 `.data` 终点是 **`0x070DC95C`**，还预留 1.7 KiB 护城河（`s5_memmap.h` 注释 / `docs/reference/memory-map.md`）
- ⇒ **BootGuard 在"镜像装载跨度之外"**。每次开机把镜像重装一遍，**只覆盖到 `0x070DC95C`，碰不到 `0x07202000`。**

它的文档也直接说了这层语义（`docs/guides/core-engineering.md:217`）**[码]**：

> 持久 RAM 环形黑匣子 `0x07202040`（4 KB, `"S5LG"`）：**崩溃/重启后不断电保留**，配合 `S5BootGuard`
> （连续异常重启 2 次自动进入 `safe_mode` 退回原厂）。

注意措辞是"**不断电**保留"——它没有说"掉电也保留"。这与我的结构推断一致：**块在段外所以不被镜像冲掉，
但它仍然是 DRAM，真断电就没了。** 这也正是它能"自动救你一次、但拔电池后从头来过"的原因。

对比我们 `navv24` 的结论（`reports/navv24-2026-12-11.md:174-181`）**[我]**：

| 事件 | DRAM | `program` 重装 | 我们的 `0x03E9F100`（在段内） |
|---|---|---|---|
| 同一次开机内换卡/重挂载 | 保留 | 否 | **保留** → 能累计 |
| 关机再开机（软开关） | 可能保留 | **是**（SoC 复位 → loader3） | **被重写为 00** |
| 拔电池 | 清零 | 是 | 00 |

**我们当初把计数器放在 `0x03E9F100`，它落在 `program` 段 0x03E80000..0x047F0000 的跨度正中间，所以必然被重装覆盖。**
Luminol 把它放在**段外**，所以能跨软开关存活。这一步之差就是"熔断有效"和"熔断等价于无效"的区别。

> **可复用规则（跨机型）**：任何"跨复位持久"的 RAM 数据，选址必须同时满足
> ①在镜像装载跨度之外 ②不在 BSS 清零范围 ③不被任何 loader 当临时缓冲。
> 选址前必须**把该机型所有 segment 的 `load..load+size` 列出来，取差值找洞**，不能凭"看起来是空的"。

### 2.6 对照我们自己：我们为什么取消了熔断，而它恰好绕开了那个死因

我们 `port/gx9/navv48/cardgate.h:1-13` 的原话 **[我]**：

> **WHY THERE IS NO FUSE ON THIS CARD ANY MORE**
> The A7 filesystem has **no fsync and no rename**, and `fs_open(mode=1)` **truncates the whole file**
> (PAYLOAD-RULES 8, measured on the real camera). navv15's 64 B counter could be destroyed by **ONE write** the payload
> itself detected and refused; navv16's dual-slot record + append-only ledger fixed that direction and introduced another
> (a torn ledger rewrite could resurrect the pre-reset failures and refuse a healthy card). **Every "small persistent
> counter" design on this FS has a false-lock direction, because the one atomic primitive it needs does not exist.**
> `reports/navv17-decision.md` has the analysis and the decision: **the feature is CANCELLED.**

**这段话每个字都对 —— 但它证明的是"文件系统不能当计数器"，不是"计数器不可行"。**
`reports/redteam-fuse2-2026-12-09.md` 把这条死因钉死了两次（撕裂→误锁 `H3e`、撕裂→清零 `H11/H13a`），
我复核后认为**那两轮红队的结论依然成立**：在 `fs_open(1)` 会 truncate 的 FS 上做账本，必然有一个方向错。

Luminol 的解法是**换介质**：
**它从来不写文件。** 于是"原子性"这个不可满足的需求直接消失了 —— RAM 的 16 B 结构体，
`dcache_clean` 之后就是原子的（单次 32 B 行写），没有撕裂窗口，没有磨损，没有 I/O 延迟。
**这是把"要求文件系统提供它没有的原语"改成"不向文件系统提要求"。**

### 2.7 它有两个洞（抄的时候必须补上）

**洞 1：清零太早 —— 拦不住"起来之后才崩"的循环。**

`consecutive_fail = 0` 发生在 `entry(env) == 0` 那一刻，而 `entry` 就是 `s5_devkit_main`，
它在**装完所有 Hook、发完 `[core_v3+ui] ready` 之后**才 `return 0`（`core/core_main.c:576`）**[码]**。
所以：

- 能拦：loader / Core 初始化 / 插件 `on_register` / `on_config_ready` 阶段的崩。
- **拦不住**：`ready` 之后再崩（例如插件在自己的定时任务里崩、或像我们 `navv45` 那样"上屏后被看门狗复位"）。

我们的复位循环正是后者：`when=install verdict=HOOKED` **之后**约 1 秒复位，然后每 ~2 秒循环
（`CURRENT.md` 2026-12-13 中午）**[我]**。**照抄它的清零时点，我们的循环照样拦不住。**

> **补法**：把清零点从"init 成功"下移到"**活过 N 秒**"。例如
> `if (uptime >= 30000) bg->consecutive_fail = 0;` 放在第一个心跳里；或者干脆**只在正常关机（`dram_sleep`）时清零**。
> 前者能拦住"起来就崩"，后者能拦住"任何非正常退出"，但代价是用户必须正常关机一次才"确认这版没问题"。
> 我建议**两个都做**：30 s 自清 + 正常关机自清。

**洞 2：`safe_mode` 一旦置位，代码里没有任何清除路径。**

全仓库 `safe_mode` 只有 3 处（`grep` 全量）：`s5_devkit_abi.h:76` 定义、`s5_devkit_loader.c:132/139` 判断、
`s5_devkit_loader.c:147` 置位。**没有一处清零。** 而 `core_hook_power_off()` 只清 `env->loaded`，
**不清 `safe_mode`**（`core/core_main.c:308-313`）**[码]**。因为正常关机走 `dram_sleep`（DRAM 自刷新），
`safe_mode` 会跟着活到下一次开机 ⇒ **熔断之后，正常开关机是回不来的，必须真断电（拔电池）**。

这与用户文档"拔卡或注释 `A:\MODS\LIST.TXT` 对应行即可恢复"（`docs/user/install-and-rescue.md:23`）**[码]** 不一致。
**我判定这是文档与实现不符，而不是有隐藏清除路径**（全量 `grep` 未见）。

> **补法**：给 safe_mode 加"连续 N 次（如 3 次）纯原厂正常启动后自动降级清除"，或提供
> "按住某键开机 = 强制清熔断"的入口（`plugins/netssh_inc/s5_ssh_debug.h:810-820` 已有 `bootguard reset` 命令，
> 但那是 SSH 路径，救不了没有网络的砖机）。

### 2.8 GX9 落地方案（这是我认为**最该立刻做**的一条）

**目标**：把 `GX9SAFE.TXT` 那种"事后人工救"升级为"自动退回原厂"。

**设计（最小可用版）**：

```
选址：一个 RAM 洞，必须在 0x047F0000（program 装载终点）之外，
      且不在任何 postboot1..5 的装载跨度里，且不被 loader3 当临时缓冲。
      —— 用 kit/memplan.py 的 occupied[] 求差集，不许凭感觉。
结构：struct { u32 magic; u32 fail; u32 boots; u32 last_crc; } 16 B（照抄 S5BootGuard）
位置：GX9LDR.BIN 的挂载钩子里，在"决定要不要 install"之前
置位：install() 前置位（在写任何日志之前！我们现在 entry 里日志很靠前）
清零：① 心跳跑到 30 s ② 正常关机钩子   —— 两处都要，见 §2.7 洞 1
行为：fail >= 2 ⇒ 本条 payload 整飞不装任何 site，只打一行日志然后 return
```

**必须先做的验证（都是一天内的实验，用我们已有的 canary 工具）** **[待验]**：

1. **DRAM 跨复位是否保留？** 我们有 `GX9LDR_CANARY.BIN` / `RAM2` / `RAM3` / `RAMDIFF` 这些现成载荷。
   做法：payload 在一个**段外洞**写 `0xDEADBEEF` + 递增计数，然后主动复位，再读回。
   若保留 ⇒ 机制成立；若不保留 ⇒ **这条路线当场死掉，不必再投入**（这是最省钱的生死判据）。
2. **`program` 是否真的每次重装？** 用同一 payload 在 `0x03E9F100`（段内）与一个段外洞各写一份计数，
   复位后对比：预期"段内归零、段外保留"。**这一条同时验证了 Luminol 的选址理论与我们的段表。**
3. **复位到"我们的 loader 能跑"之间隔多久**？若复位后根本不重进 `GX9LDR.BIN`，则计数器没人读。

**风险**：

- **中高**。核心不确定性是"GX9 的复位路径是否保留 DRAM"。这一步不验，其余全是空中楼阁。
- **低**：不写卡、不写 NAND ⇒ 不引入任何新的写坏风险，**与 `T338` 的"暂停写卡"决定完全兼容**。
  这一点很重要：**它把熔断从"需要写卡、已因 T338 停摆"变成"完全不写卡"**，等于解封。
- **低**：占 16 B，与 `cardgate`（只读 `GX9SAFE.TXT`）不冲突，可共存：
  `GX9SAFE.TXT` 是人工闸刀，RAM 计数器是自动闸刀。

---

## ③ 插件体系 + `LIST.TXT`

### 3.1 分发形态

**[码]** `sdk/include/s5_plugin_abi.h:10-24`：

```
A:\S5_DK.BIN        Stage-2 Core Runtime（服务注册表 + 调度器 + UI + 加载器）
A:\MODS\LIST.TXT    显式启动/挂钩/UI 顺序，每行一个文件名
A:\MODS\*.s5p       可重定位 S5P3 插件，导出 s5_plugin_entry()
```

**`*.s5p` 的二进制头（32 B）+ 载荷 + 重定位表**（`s5_plugin_abi.h:65-77`）：

```c
typedef struct {
    uint32_t magic;        /* "S5P3" */
    uint32_t abi_major;    /* 3 */
    uint32_t entry_off;    /* Thumb offset from load_base (|1) */
    uint32_t payload_size; /* 4-byte padded */
    uint32_t bss_size;
    uint32_t reloc_count;  /* R_ARM_ABS32 字节偏移的个数 */
    uint32_t crc32;        /* over payload + reloc table */
    uint32_t flags;
} S5PluginHeader;
```

**这是一个"手搓的 ELF 子集"**：只要 `R_ARM_ABS32` 一种重定位、CRC32 校验、`.bss` 显式清零、I-Cache SMP 同步。
不做符号解析，不导出任何全局符号 —— 插件之间**只能**通过 `ctx->query_service(fourcc, ver)` 打交道，
**Core 不分配也不导出句柄**（`s5_plugin_abi.h:111`）**[码]**。

### 3.2 生命周期：三段式

**[码]** `s5_plugin_abi.h:14-20`：

```
1. on_register(ctx)     纯 RAM 注册（UI/KV/Hooks/Services）。0 重型 I/O！
2. on_config_ready(ctx) KV 批量恢复完成后**只调一次**，重活丢这里
3. on_deinit(ctx, reason)  UNLOAD（热卸载，完整静默）vs POWER_OFF（快速拆 RAM）
```

`reason` 分成两种是刻意的：关机路径上**不许做慢操作**（`docs/guides/core-engineering.md:110-127`）**[码]**。
它的 Stage-1 也遵守同一纪律：`lut17` 把 `A:\LUT` 目录扫描**整个推迟到第一个心跳**
（`plugins/lut17.c:5594-5620` 注释：省掉启动关键路径上 ~37 ms SD I/O）**[码]**。

### 3.3 `LIST.TXT` 的语义（逐条）

**[码]** `sdk/src/s5_plugin_mgr.c:460-470` + `docs/user/plugins.md:19-25, 26-54`：

| 规则 | 实现 |
|---|---|
| 路径 | **只读** `A:\MODS\LIST.TXT`，失败退 `B:\MODS\LIST.TXT` |
| **严格白名单** | **从不自动扫描目录**。`LIST.TXT` 里没写的 `.s5p` **永不加载**（`s5_plugin_mgr.c:472-480`） |
| 停用 | 行首 `#`（解析时 `line[ls] != '#'`，`s5_plugin_mgr.c:511`） |
| 顺序 | **行序 = 加载序 = 钩子序 = 菜单标签序**（`s5_plugin_mgr.c:565-570` Pass 2 严格按 `idx` 顺序） |
| 容错 | 单行坏（含 `/ \ :` 或 `..`）跳过；**重名去重**（`s5_plugin_mgr.c:512-522`） |
| 内存 | **256 B 栈缓冲流式解析**，0 `.bss`、0 堆、**文件大小不受限**（`s5_plugin_mgr.c:483-486`） |
| 副作用 | 加载前先 `s5_kv_prune_disabled()`：**把不在表里的插件的持久化 KV 立刻删掉**（`s5_plugin_mgr.c:548-553`） |

**最后一条很值得学**：它把"停用插件"和"清理它的残留配置"绑定成一次原子动作，
不会留下"已经停用的插件还在偷偷影响相机"。

### 3.4 隔离：它做到什么、没做到什么

**做到了（4 个结构性手段）**：

| 手段 | 实现 |
|---|---|
| 地址空间隔离 | 3 段可合并竞技场共 **1,012 KiB**，**24 插件上限**，Best-Fit 合并分配（`s5_plugin_mgr.c:22-28, 63-96`） |
| 完整性 | 32 B 头校验 + payload 长度/bss 上界 + CRC32 + entry 必须在 payload 内且 Thumb（`s5_plugin_mgr.c` / `s5_devkit_loader.c:180-192` 同款校验） |
| 归属追踪 | `s5_plugin_find_owner_by_pc()`：任何回调指针按 PC 落段反查属主（`s5_plugin_mgr.c:592-600`），钩子/堆/调度/KV 全按属主记账 |
| 卸载回收 | `s5_heap_free_owner(slot)` 一键回收该插件全部堆块；`__builtin_memset` 抹掉代码段 + I-Cache 同步（`s5_plugin_mgr.c:440-450`） |

**没做到（重要，抄的时候别指望）**：

- **没有 MMU 隔离**：插件和 Core 同一地址空间、同一特权级。
- **没有 CPU 异常处理器兜底**：全仓库 `grep` 不到 data/prefetch abort handler、没有 panic 钩子
  （只有 `core_main.c:431` 一处**只读**的 DFSR/Fault-PC 遥测）。**插件一崩就是整机崩。**
- 所以它的"崩溃隔离"实际上**只有 §2 的熔断**这一层 —— 这也解释了为什么熔断在它那里是核心机制而非附属功能。

> **对照我们**：我们现在是"一个大载荷"，`navv45` 的复位来自"看门狗任务与 entry 日志共用同一个无锁文件流"
> （`CURRENT.md` 2026-12-13）。**这类问题在插件化之后依然会存在**，因为地址空间还是共享的。
> 拆插件带来的真正好处不是"崩了不影响别人"，而是：
> ①**改一个功能不用重刷整包**；②**能按行 A/B**（同一版 Core，只换一行 `LIST.TXT`）；
> ③**加载顺序 = 钩子顺序**变成可配置项，不用重编译。

### 3.5 我们能不能拆成"核心 + 插件"

**能，但收益和代价要说清**。

| | 现状（一个大载荷） | 拆成 Core + 插件 |
|---|---|---|
| 构建 | 一次编译一个 BIN（`payload_image` 604,244 B） | Core + N 个 `.s5p`，每个要自己的重定位表生成器 |
| 卡上 | 一个文件 | `MODS\LIST.TXT` + N 个文件（**FAT32 8.3 约束**：主名 ≤8、扩展名 ≤3 —— 注意 Luminol 用 `.s5p` 正好 3 字符） |
| 更新一个功能 | 重推 604 KB | 重推几 KB |
| A/B | 两套整包 | 改一行 `LIST.TXT` |
| 成本 | 0 | **重定位器 + 加载器 + 生命周期 + KV 属主 + 堆属主**，粗看 ≥2k 行 |
| 风险 | — | 引入"半加载"状态（部分插件成功、部分失败），比整包更难判定 |

**我的判断**：**不建议现在全面拆。** 建议先做**最小切片**：
把"最常改、最容易崩、最需要 A/B"的那一块（**LUT**）做成第一个"插件"，
用 Luminol 的同款纪律（CRC + `.bss` 清零 + `on_register` 零 I/O + 卸载可回收）跑通一次，
**验证重定位器与生命周期这两件事在 GX9 上成立**，再决定要不要搬其余 17 个。
理由：`reports/redteam-fuse2` 和 `abort8` 都说明我们最大的成本不在功能，在**判定"这次为什么崩"**；
插件化如果不能让判定更容易，就只是增加了变量。

---

## ④ 按键 / 菜单

### 4.1 抢键：三层结构，不是"一个钩子"

**[码]** `sdk/include/s5_key_abi.h:55-58`：

```c
#define S5_VA_KEY_POLL_GATE       0x06642F5Cu   /* 主物理轮询门 */
#define S5_VA_KEY_DISPATCH_MAIN   0x0663EB5Au
#define S5_VA_KEY_DISPATCH_REP    0x0663E87Eu
#define S5_VA_KEY_DISPATCH_ALT    0x0663FE34u
#define S5_VA_KEY_DISPATCH_DIAL   0x0663E3A6u
```

**为什么是 4 个分发器**：`docs/guides/core-engineering.md:230` 铁律 #3 说得很直接 ——
"只 Hook `0x064759C6` 就能拦实机按键"是**错的**：`0x064759C6` 只处理串口/脚本模拟键，
实机物理键走 `0x06642F5C`。而 `0x06642F5C` 之后有**4 条各自的派发路径**（主/重复/备用/拨盘），
**同一物理包会被多条路径看到** ⇒ 必须"防穿透"（anti-penetration），否则一次按键被处理 4 次。

它的解法（`sdk/src/s5_ui_mgr.c:2632-2633` 注释 + 实现）：
**四条分发器挂同一个 Pure-C 处理函数，用"本 tick 已消费"的序号把后到的全部挡掉**：

```c
/* s5_ui_mgr.c:2632 Shared 4-way Pure-C Anti-Penetration handler */
if (s_hud_blocked_seq == s_poll_seq) return 1;          /* 本 tick 已被吃，直接挡 */
...
if (s5_key_dispatch_pkt(pkt)) { s_last_consumed_seq = s_poll_seq; s_hud_blocked_seq = s_poll_seq; return 1; }
```

**这正好是我们 `swallow-study` / `keyswallow` 那条线的同题。** 我们 `mute_key.c` 现在是单点，
如果 GX9 也有多路径，就会漏（或被吃 4 次）**[待验]** —— 值得先确认 GX9 的按键派发是不是也是多路。

### 4.2 `CONSUME` 的语义：清位，不是丢包

**[码]** `s5_key_abi.h:29-31`：

```c
#define S5_KEY_PASS                0
#define S5_KEY_CONSUME             1 /* Clear matched key edge bits cleanly; passthrough remaining packet */
#define S5_KEY_CONSUME_ALL         2 /* Consume entire physical packet across all 4 native dispatchers */
```

**实现是"按位清"，不是"整包返回"**（`sdk/src/s5_key.c:526-573`）：

```c
int clr_press = ((matched_ev & S5_KEY_EV_PRESS)  != 0u);
int clr_rep   = ((matched_ev & (S5_KEY_EV_REPEAT | S5_KEY_EV_LONG_PRESS)) != 0u);
int clr_rel   = ((matched_ev & S5_KEY_EV_RELEASE) != 0u);
...
if (clr_press) pkt[1] &= ~m;   /* trig 位 */
if (clr_rep)   pkt[2] &= ~m;   /* rep 位 */
if (clr_rel)   pkt[3] &= ~m;   /* rel 位 */
```

**这个设计比"返回 true 吞掉整包"好在一个地方**：包是 `u32` 位图（`pkt[0..3]` = held/trig/rep/rel，
`pkt[4..7]`、`pkt[8..11]`、`pkt[19]` 共 4 个 bank，`s5_key_abi.h:47-52`）。
**只清自己那一位，其余按键继续走原厂** —— 所以"我抢了 Fn2，但不影响别人按 MENU"。
我们如果是整包吞，就会**连同一 tick 的其他键一起吃掉**，这正是"按键被相机固件吃掉"和
"按键吞掉相机操作"两种相反 bug 的共同来源 **[待验]**：我们现在的 `mute_key` 是整包还是清位？

### 4.3 菜单：**注入一个官方叶子项，然后自己画全屏**

**这个问题的答案是"两者都有"，而且分工很聪明。**

**入口：劫持一个已存在的官方菜单叶子项**（**[码]** `s5/src/s5_ui_mgr.c:15`）：

```
- 0x0685942A (Setup -> Others -> Online Manual -> "Luminol")
```

**实现**（`sdk/src/s5_ui_mgr.c:2322-2328`）：

```c
/* Entry #1: Setup -> Others -> Online Manual (0x0685942A: BL 0x068A35A6)
 * Returns cleanly to 0x0685942E -> 0x068598D0 -> auto commit_ui! */
static void ui_hook_online_manual(uint32_t mode, uint32_t flag) {
    (void)mode; (void)flag;
    s5_ui_open(S5_UI_PAGE_ROOT);
    /* Absorb any in-flight/bouncing SET/RIGHT from the native menu press that opened Luminol! */
    s_last_consumed_seq = s_poll_seq;
    s_open_guard_until_ms = g_ui_state.now_ms + 200u;
}
```

**它没有去动菜单树、没有加节点、没有改字符串表**（`s5_ui_mgr.c:2761` 注释：
"`S5_DK.BIN .rodata` UTF-16LE `"Luminol"` — **ZERO `20_osdover.bin` / `05_postboot1.bin` NAND patch**"）。
做法是：**把"设置→其他→联机说明书"这个没人用的叶子项，改指向自己的 UI**。
代价是要在 `S5_DK.BIN` 的 `.rodata` 里放自己的标题（内存里的字符串，不碰字库分区）。

**而 UI 本身是自己画的**：OpenVG 覆盖层，挂在 `eglSwapBuffers`（`0x064C3CDA`）之前合成
（`s5_ui_mgr.c:2752`），并用**原厂 FDL 矢量字库引擎**（`05_postboot1 @ 0x072A09B7`）避免自带字库
（`sdk/src/s5_ui_render.c:7-11`）**[码]**。

**所以：菜单 = 官方菜单里一个被劫持的入口 + 自绘全屏面板。**
它没有"注入官方菜单项列表"这件事（那要改菜单树/资源，风险高得多）。

> **对我们（GX9，Fn2 全屏自绘）的启示**：
> 我们已经是"自绘全屏 + 自己抢键"，比它更进一步。**但它这个入口做法值得抄一个变体**：
> 我们现在的进入方式如果只靠"Fn2 在取景态"，那么在**回放态 / 菜单态**就进不去；
> 如果 GX9 也有一个"联机说明书"之类的死叶子项，劫持它就能在**官方菜单内部**也开一个入口，
> 且**完全不用改菜单资源** —— 这是低成本、低风险的一条。

### 4.4 它的"打开后吸收弹跳键"细节

`s_open_guard_until_ms = now + 200ms` + 在 `intercept_phys_pkt` 里对该窗口内的 `CENTER/SET/RIGHT` 直接吞
（`s5_ui_mgr.c:2651-2657`）。**原因**：官方菜单项是靠 `SET`/`RIGHT` 确认的，那个边沿会在你打开的瞬间
继续派发，把你的第一屏直接跳过去。**我们 `navv34` 的 `awayent/awayex` 计数正常，但有没有这个 200 ms 吸收窗？**
如果没有，某些"打开就跳页"的偶发可能来自这里 **[待验]**。

---

## ⑤ 照抄清单（按优先级，含风险）

优先级 = 收益/代价比 × 与现有工作的契合度。**P0 是今天就能开、且能杀掉一条已判死功能的两项。**

| # | 抄什么 | 从哪抄 | GX9 落地点 | 风险 | 需 GX9 验证 |
|---|---|---|---|---|---|
| **P0-1** | **RAM 熔断计数器**（16 B：magic/fail/boots/crc） | `loader/s5_devkit_abi.h:62-67`；`s5_devkit_loader.c:144-152, 222-247` | `GX9LDR.BIN` 挂载钩子，install 前判 | **中高**：DRAM 跨复位是否保留是生死条件；不写卡，与 T338 不冲突 | **是（先做 §2.8 实验 1/2/3）** |
| **P0-2** | **"持久 RAM 必须放段外"的选址规则** | `s5_memmap.h:19-20` vs `.data` 终点 `0x070DC95C`；对照我们 `navv24:179` | 用 `kit/memplan.py` 求 `program`(0x03E80000..0x047F0000) 之外的空洞 | **低**：纯分析，无副作用 | **是**（段表要现算） |
| **P0-3** | **清零点下移**（init 成功 ≠ 安全）+ safe_mode 清除路径 | 反例：`core_main.c:576`（我们比它强的地方） | 30 s 心跳自清 + 正常关机自清 + "连 3 次原厂启动清熔断" | **低**：纯逻辑 | 否（设计层面即可定） |
| **P1-1** | **9³ 节点拟合替代点采样**（B 档） | 反向借鉴：`lut17.c:528-590` 只有点采样 | 改 `cube2gx3.py` / `cube.c` 的重采样 | **低**：全离线，`test/lut` 可证 ΔE | 否 |
| **P1-2** | **`.S5L` 式"双档同包"**（9³ + 大表 + CRC + 风格标签） | `tools/bake_s5l.py:3-22`；`lut17.c:34-39` | 扩 `*.GX3` 头（现有 16 B，`cube2gx3.py:14`） | **低**：PC 侧先做，不动相机 | 否 |
| **P1-3** | **回放闸门**（回放态强制还原原厂表 + 压 apply 参数） | `s5_lv_lut.h:277-333` | `lut_hook.c` 加 `disp_mode==2` 判断 | **低**：几行 | **是**（GX9 的回放态标志待查） |
| **P1-4** | **打开后 200 ms 吸收窗** | `s5_ui_mgr.c:2326, 2651-2657` | `ui.c` 开面板时置 `guard_until` | **低** | **是** |
| **P2-1** | **按键"清位不吞包"语义** | `s5_key.c:526-573`；`s5_key_abi.h:29-31` | `mute_key.c` 改成只清自己那一位 | **中**：改错会变成不拦 | **是**（GX9 是否多路派发） |
| **P2-2** | **八分区尺寸当同族指纹** | 本次 §1.4 实测（729 置换/八段计数） | 校验 GX9 表头的八分区尺寸，判定 ISP 是否同族 | **低** | 已可做（离线） |
| **P2-3** | **`LIST.TXT` 严格白名单 + 停用即清 KV** | `s5_plugin_mgr.c:460-553` | 若拆插件才需要 | **中**：要写重定位器 | 否（设计层） |
| **P2-4** | **四路防穿透 + tick 序号** | `s5_ui_mgr.c:2632-2700` | 若 GX9 多路派发 | **中** | **是** |
| **P3-1** | **CPU 33³ 烘焙**（C 档） | `lut17.c:2153+`、`s5_photo_cdu.h:29-31` | 需先找到 GX9 编码前 YUV 点 | **高**：前置逆向未做；内存 147–293 KiB 未落实 | **是（且不确定能否做）** |
| **P3-2** | **Core+插件拆分** | `s5_plugin_abi.h`、`s5_plugin_mgr.c` | 先只切 LUT 一块 | **高**：≥2k 行基础设施 | 否（工程量大） |

**明确不建议抄的**：

| 项 | 为什么不抄 |
|---|---|
| `spktr` 全光谱物理胶片引擎 | GPL 系思路（spektrafilm/agx-emulsion，`docs/ENGINEERING-NOTES.md:447` 我们已记过）；且算力需求远超 GX9 |
| `netssh` / `lumixlab` 跨核 CPU3 桥 | S5 有独立 CPU3 + Linux；GX9 无对应核 |
| `v_patch` 6K Open Gate | 纯 S5 传感器/码控逆向，与 GX9 无关 |
| 4×4 Bayer 抖动 | **它是 CPU 插值时的余数抖动；我们的插值在硬件里，插不上手。** 除非走 C 档 |
| `safe_mode` 的"永不清除"行为 | 那是 bug（§2.7 洞 2），照抄会把我们自己锁死 |

---

## ⑥ 附录

### 6.1 引用索引（本次读过的关键文件）

| 文件 | 行 | 内容 |
|---|---|---|
| `out/luminol/src/sdk/include/s5_memmap.h` | 19-53 | 尾洞 SSOT，BootGuard 选址 |
| `out/luminol/src/loader/s5_devkit_abi.h` | 48-108 | 魔数、`MAX_FAILS=2`、`S5BootGuard`、`S5BootstrapEnv`、32B 头 |
| `out/luminol/src/loader/s5_devkit_loader.c` | 130-254 | 完整引导 + 熔断状态机 |
| `out/luminol/src/core/core_main.c` | 270-380, 453-576 | 关机钩子（只清 loaded）、cold_reboot、init 结束 `return 0` |
| `out/luminol/src/sdk/include/common/s5_lv_lut.h` | 33-49, 173-333 | 9³ 硬件表、slot 指针、回放闸门状态机 |
| `out/luminol/src/plugins/lut17.c` | 34-39, 116-133, 215, 427, 479-590, 1354, 2153-2300, 5594-5643 | `.S5L` 常量、载入缓冲、置换表、9³ 打包、堆分配、四面体内核、注册 |
| `out/luminol/src/sdk/include/common/s5_photo_cdu.h` | 20-31 | CDU 两个 BL 调用点、去重必要性 |
| `out/luminol/src/sdk/include/s5_plugin_abi.h` | 10-24, 65-77, 107-111 | `S5P3` 头、三段生命周期、服务注册表 |
| `out/luminol/src/sdk/src/s5_plugin_mgr.c` | 22-28, 460-553, 592-600 | 竞技场、`LIST.TXT` 解析、属主反查 |
| `out/luminol/src/sdk/include/s5_key_abi.h` | 29-31, 47-58 | `CONSUME` 语义、4 分发器 |
| `out/luminol/src/sdk/src/s5_key.c` | 526-573 | 清位实现 |
| `out/luminol/src/sdk/src/s5_ui_mgr.c` | 2322-2328, 2632-2700, 2752 | 官方菜单叶子劫持、4 路防穿透、`eglSwapBuffers` |
| `out/luminol/src/docs/guides/photo-pipeline.md` | 69, 213, 215 | 硬件 9³ 规格、半按变色、去重 |
| `out/luminol/src/docs/user/plugins.md` | 19-25, 81 | `LIST.TXT` 语义、450 ms/张 |

### 6.2 我**没能**证实的事（不要当成结论）

1. **S5 的 6-bit 打包与我们的位序是否逐位一致** —— 只证到"八分区尺寸一致 + 都是 6-bit"。
   真要逐位对齐，得拿 S5 的原厂表做 729/729 差分（它做到了，见 `lut17.c:426` 注释）。
2. **GX9 的复位路径是否保留 DRAM** —— 无证据，且这是我们所有 [待验] 里的头号前提。
3. **GX9 是否有等价的照片编码前 YUV 改写点** —— 未查（本次只读 Luminol）。
4. **GX9 按键是否多路派发** —— 未查。
5. **`0x07202000` 在 S5 上是否真的跨"看门狗复位"存活** —— 它自己的文档写"**崩溃/重启后不断电保留**"
   （`docs/guides/core-engineering.md:217`），但**没有给出实机日志**；唯一的自动化验证是 QEMU（见下条）。
   我的判断基于"镜像装载跨度之外"这一结构事实 + `navv24` 的反例，**属于结构性推断，不是实机证据**。
   "崩溃/重启"具体指的是哪种复位（看门狗？软件 `hw_reboot`？`dram_sleep` 唤醒？）**无法从仓库判定**。
   这一条在 GX9 上必须自己实测（§2.8 实验 1），不能信文档。
6. **Luminol 的熔断是否被实机验证过** —— 只有 `tools/verify_qemu.py:11, 1383` 的 QEMU 用例
   （"Test 4: Boot-Loop Breaker @ 0x07202000 → 2 failures -> auto safe_mode=1"）。**是仿真验证，不是实机。**

### 6.3 一句话总结

**它比我们强的地方不是"更大的 LUT"，是"把持久状态从最不可靠的介质（这个 FS）搬到了最可靠的介质（不清的 DRAM）"，
以及"承认硬件只有 9³，于是把精度做在 CPU 侧并明说 450 ms"。**
两件事都指向同一个工程品味：**先确定硬件的真实边界，再决定哪一层承担精度。**
我们今天缺的正是这句话的 GX9 版本 —— 而 §2.8 那三个实验，一天内就能把边界补上。
