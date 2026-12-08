# GX9 差分 dump 方案（4 状态 / 8 状态矩阵 / 2 状态最小版）

> 2026-12-06 · NOVA-GX9 · A 分支（全量移植）· 角色：差分实验设计
> 交付物：`port/gx9/payload_ramdiff.c`（载荷）、`port/gx9/diff_analyze.py`（分析器）、
> `out/GX9LDR_RAMDIFF.BIN`（载荷镜像）、本报告。
> **未改** `repo/`、`build/`、`_todo.json`、任何台账；未写闪存；载荷只读 RAM、只写卡。
> 标注：`[O]` 直接观测（可逐字节复核）；`[D]` 由观测机械推导；`[I]` 推断，施工前必须验证。

---

## 0. 一页纸结论

| 问题 | 结论 | 等级 |
|---|---|---|
| 差分能干什么 | 把"某个 GX9 槽位是常量表还是活状态字"这件事**用行为**判定出来；把设置块的**偏移**绑定到具体功能；给出全块的稳定锚点图 | [D] |
| 差分不能干什么 | **不能**把没有 GX9 地址的 333 条 refused 字面量变出地址；也**不能**单独把 candidate 升成 resolved（项目要求 A 静态 + B 结构双通道，差分为**第三**通道，是否补进口径由项目定） | [D] |
| 可触及上界 | 438 条 refused RAM 字面量里，**105 条**（7 resolved + 98 candidate）的 GX9 地址落在 13 个 dump 块内；其余 333 条没有 GX9 地址 | [O] |
| 主状态方案 | **4 个状态**：S1 拍摄 / S2 回放 / S3 菜单第 1 页 / S4 视频；每个相对 S1 只差**一步操作**。另留 S5–S8 给"单设置差分"（`settings_final.tsv` 的 14 条 NEED-HW） | [D] |
| 触发前提（关键） | 载荷在**卡挂载回调**里跑。要么相机支持"运行中插卡→再挂载"（方案 A，S1–S4 成立），要么只能"开机挂载"（方案 B，回放/菜单态不可达）。用 **T0 canary 实验（5 分钟、零风险）** 一次就能判定 | [I]→[O]（T0 之后） |
| 现有单快照能不能当基线 | **不能当"拍摄态"**：`0x634FCD4=0x04130194` 与 USB 实测的 photo `0x04F40194`、video `0x05000194`、playback `0x05550194` **都不等**；同时设置字 `0x3EAF000=0x010B0048`（video 值）而模式字 `0x634FDC0=0x00140020`（photo 值）——这是一份"启动过渡态"，正好说明为什么必须控制采样点 | [O]+[I] |
| 预期收益（4 状态） | 全量稳定/变化图（442,368 B）；**98 个 candidate 地址全部拿到行为读数**，其中 3–8 条"行为支持"；模式字 7/8 复现；设置字段 0–2 条（4 状态是模式级，不改单字段） | [I]，方法见 §6 |
| 最小可行版本（2 状态） | **S1 + S3（菜单）**：菜单族占 refused RAM 字面量的 **317/438 = 72.4%**，菜单活表块 320 KiB 占 dump 的 74%，且只需按一次 MENU（不需要卡里有照片）。若 T0 证明只能开机触发，则退为 **S1(P 档开机) + S4(视频档开机)** | [O] 数字 + [I] 取舍 |
| 载荷 | 1,540 B 代码（文件 1,548 B）；13 块计划与 `out/ramdump_plan.tsv` **逐字节相同**；Unicorn 真机镜像仿真 **59/59 项通过**（含无标记零操作、无 RAM 写、短写重试、写失败 `st=1`、trip 文件防重启循环） | [O] |

---

## 1. 先把话说明白：差分能做什么、不能做什么

项目已经证明：GX9 RAM 是**按区域重排**的（TCB `+0x44FD74C`、菜单页 0 `+0x418FE2C`、菜单页 9 `+0x419043C`，三个平移量互不相等），
438 条 refused RAM 字面量里只 resolved 7 条（`out/ram_literals_final.tsv`）。差分实验的价值必须放在这个现实里衡量。

### 1.1 差分的三种产出（都能指回证据）

| 产出 | 含义 | 用法 |
|---|---|---|
| **稳定区** | 所有状态逐字节相同 | 结构锚定：S9 菜单补丁、TCB 几何、设置块骨架可以放心按"常量"处理 |
| **变化区** | 状态间不同 | "状态相关字"：菜单选中位、模式字、UI 标志、回放/文件计数；每一处给"最可能功能 + 依据强度" |
| **对候选的读数** | 某条 candidate 的动力学是否符合它 GX80 角色的预期 | `supports`（支持）/ `expected`（变化的就是预期活字节）/ `check`（结构字段动了，要复核）/ `not-exercised`（这些状态没激活它） |

### 1.2 三条硬边界（写进分析器口径，防止别人拿它当"万能解"）

1. **没有 GX9 地址的字面量，差分碰不到。** 333 条 refuse 的 `gx9_candidate='-'`，差分只能证明"某地址在动"，没法把它和 GX80 的某条字面量连起来。
2. **差分不单独升级 resolved。** `reports/ramdump-analysis.md` §3 的 resolved = A（静态操作数）+ B（dump 结构）。差分是第三条通道（C，行为）。
   是否接受 A+C 由项目口径定；本方案的立场是：**A+C 记为"行为已确认（candidate+）"，不悄悄改成 resolved**。
3. **resolved 的现实上限仍是 35 条**（`reports/ramdump-analysis.md` §6.3：有 A 通道的只有 35 条）。差分不抬高这个上限，它提高的是"剩下 98 条 candidate 的可信度"和"设置块 22 个 dst 的语义"。

---

## 2. 触发前提：载荷什么时候能跑（这一节决定整个方案成不成立）

### 2.1 已知事实

- 载荷由闪存里的 loader stub 调起：`0x0407D030` 那条 `bl` 被改成 `bl 0x03E9F000`，stub 读 `a:\GX9LDR.BIN` → 校验 `GXLD` → 清 cache → `blx base+9`（r0 = `loader_status` `0x03E9F100`）→ **用原始参数尾调回原函数**（`reports/loader-hook.md` §1.5，`port/gx9/loader_gx9.S`）。
- 调用点语义：卡**挂载事件**线程里，"底层文件系统已可用、系统其余部分还没被告知卡就绪"的那一刻（`reports/loader-hook.md` §1.3）[O]/[D]。
- 上游 GX80 文档明确写"**started by loader v6 at every card mount**"，并且"**卡重新插入时 loader 会把 GX80LDR.BIN 再拷一遍**"（`repo/developer/docs/ENGINEERING-NOTES.md:42,67`）[O]（GX80 文档）→ 对 GX9 是 [I]。
- 我们已经有一份 442,488 B 的真机 dump（`out/ramdump/GX9RAM.BIN`），说明**这套载荷确实在真机上跑过、写卡成功、没把相机写死** [O]。

### 2.2 于是只有两种触发模型

| 模型 | 什么时候跑 | 能采到的状态 |
|---|---|---|
| **A · 运行中插卡** | 相机开着时插入卡 → 触发一次挂载 → loader → 载荷 | 用户当时的状态（回放/菜单/视频/任意），**这才是任务要的 4 状态** |
| **B · 只在开机挂载** | 每次开机、卡已在机内 | 只能采"跨掉电保持"的状态：**拨盘档位**（P/视频）、**持久化设置**（画质/WB/Ex.Tele…）。回放、菜单打开**不可达** |

### 2.3 T0 判据实验（5 分钟，零风险，必须先做）

载荷的 `STATE.TXT=0` 是**canary 模式**：只写一个 32 B 的 `a:\GX9TRIG.TXT`，**不读任何 RAM**，也不删标记。

| 步 | 操作 |
|---|---|
| 1 | PC：卡根目录放 `GX9LDR.BIN`（= `out/GX9LDR_RAMDIFF.BIN`）和 `STATE.TXT`，内容 `0` |
| 2 | 相机：**不插卡**开机，停在拍摄态 |
| 3 | 把卡**插进去**，等 5 秒 |
| 4 | 关机取卡，PC 上看有没有 `GX9TRIG.TXT` |

| 结果 | 结论 | 下一步 |
|---|---|---|
| 出现 `GX9TRIG.TXT`，且偏移 4 的 u32（tries）= 1 | **方案 A 成立**：运行中插卡会触发挂载 | 按 §3 采 S1–S4 |
| 没有文件 | 运行中插卡不触发 loader（或相机要求断电换卡） | **方案 B**：S1/S4 + S5–S8，按 §3.3 改操作清单 |
| 文件出现但相机重启/异常 | 挂载回调里跑载荷不被允许 | 停，改用方案 B 并把这条记成风险 |

`GX9TRIG.TXT` 的 32 字节是：`GXTC` | `tries` | `loader.open_rc` | `loader.bytes_read` | `loader.ret` | 标记文件长度 | 标记前 4 字节 | `RDF1`（全部小端 u32）[O，见 `payload_ramdiff.c` 第 2 步]。
`tries` 还能回答"这是本次上电的第几次挂载"。

> 为什么这个实验零风险：canary 分支不读 RAM、不建 `.BIN`、不删标记；唯一的写是把 32 B 写到一张普通卡上。就算触发不成立，也只是卡上多一个文本文件。

---

## 3. 状态设计

### 3.1 4 个主状态（方案 A，推荐）

每个状态相对 S1 **只差一步操作**，这样可以做单因子差分：`Δ(S1,Sx)` 只反映那一步。

| 状态 | 相机状态 | 用户操作（相对基准） | 预期被激活的东西（依据） |
|---|---|---|---|
| **S1** | 拍摄态（基准） | 开机 → 停在取景画面，稳定 ≥3 s，**不进菜单** | memmode/曝光模式字（`mode_state.tsv` 8 个地址）、设置块 `0x3EAF000` |
| **S2** | 回放态 | 按一次 **PLAY**，停在单张照片，≥3 s | 回放/文件/张数类工作字；`0x634FCD4` 预期变 `0x05550194`（`reports/hardware-runbook.md` §1 实测过该值）[O] |
| **S3** | 菜单态 | 按一次 **MENU** 打开菜单（第 1 页），光标停首项，≥3 s | 菜单活表 `0x5EB0000..0x5F00000`：被显示页的行、选中行的 `+2` 状态字节（`reports/ram-live-state.md` §2 实测 6 行 `0x0104→0x0102`）、UI 标志 `0x5EC2xxx` |
| **S4** | 视频态 | 拨盘到视频档（或按录像键进入视频待机），≥3 s | `mode_state.tsv` 的 7 个 photo≠video 字（`0x634FCD4/DC0/DC4/DC8/FE48`、`0x3EAF000/0F4`）[O] |

每个状态**采两遍**（第二遍 `STATE.TXT` 写成 `1R`/`2R`/`3R`/`4R`，载荷写 `GX9RAM<n>R.BIN`）——这是**噪声地板**：
同状态两份 dump 之间还在变的槽位，不是状态字，是抖动（计数器、时间戳、FS 缓存）。没有这两份，任何"变化"都只是候选。

### 3.2 可选 S5–S8：单设置差分（把 14 条 NEED-HW 做掉）

`out/settings_final.tsv` 有 **43 行**：8 high / 14 medium / 21 REFUSE，其中 **14 条** `triage=NEED-HW`，
每一条的"判据"栏都写着"需真机改某设置一档，差分 `0x3EAF000` 块"[O]。这些**不是模式级**能覆盖的，必须一条设置一个状态：

| 状态 | 操作（一步） | 目标字段（GX80 v12） |
|---|---|---|
| S5 | 画质 FINE → RAW（或 RAW+FINE） | `U+0x67` Quality（`0x40067`） |
| S6 | WB 切 Daylight / 自定义 5500K | `U+0x58` WB 状态字节（`0x40058`） |
| S7 | Ex.Tele Conv. 关 → 开一档 | `U+0x37`（`0x40037`） |
| S8 | 数码变焦 关 → 开一档 | `U+0x6B`（`0x4006B`） |

还剩 10 条 NEED-HW（iHandheld/iHDR `U+0x84`、FN_U `U+0xDF`、HDR `U+0x13C`、4K Live Cropping `U+0x1E6`、
夹号/文件号/每夹张数 `U+0x840..0x84A`、剩余张数 `U+0x1E04`、关机计数 `U+0x1FE4`），用后续轮次覆盖（最多 8 个状态/轮）。

> 方案 B（只能开机触发）下 **S5–S8 依然可用**：设置是持久化的，设好 → 关机 → 带标记开机，载荷采到的设置块里已经是新值。
> 这是方案 B 下唯一还能拿到的"字段级"收益，所以即使 T0 失败也不要放弃设置档。

### 3.3 两种方案的操作清单（用户照着做）

**方案 A（运行中插卡，四次关机取卡）**

```
对每个 n ∈ {1,2,3,4}：
  1. PC：把 STATE.TXT 的内容改成 n（第二遍改成 nR）
  2. 相机：关机、取卡、开机（无卡）
  3. 操作到状态 Sn（见表 3.1），停 3 秒
  4. 插卡，等 3–5 秒（载荷在挂载回调里写盘）
  5. 关机、取卡
  6. PC：确认出现 GX9RAM<n>.BIN（442,488 B）+ GX9RAM<n>.LOG（st=0）
```

**方案 B（只能开机挂载）**

```
对每个 n ∈ {1,4,5,6,7,8}：
  1. PC：卡里放 GX9LDR.BIN + STATE.TXT=n
  2. 相机：设定"掉电后仍保持"的状态（S1=P 档；S4=拨盘到视频；S5–S8=改一项设置）
  3. 关机 → 插卡 → 开机
  4. 等 5 秒（载荷在启动挂载时写盘）
  5. 关机取卡，PC 上确认文件
```
方案 B 采不到 S2/S3；这两状态只能等 A 成立，或改用 USB service 模式只读采样（`port/gx9/ram_watch.py`，18 KB/轮，见 `reports/ram-live-state.md`）。

---

## 4. 载荷：`out/GX9LDR_RAMDIFF.BIN`

### 4.1 协议（全部 8.3 文件名）

> **命名偏离说明**：任务示例是 `a:\GX9RAM_S<N>.BIN`（9 字符主名），**不是合法 8.3**。
> 本项目的 `GX9DUMP`/`GX9RAM.BIN` 都是按 8.3 设计的（`reports/ramdump.md` §8.1 特意写"8.3 合法"），
> 所以本载荷用 `GX9RAM<N>.BIN`（7 字符主名），语义等价、不会赌卡上 FAT 驱动支不支持 LFN。

| 卡上文件 | 作用 |
|---|---|
| `a:\STATE.TXT` | 标记 + 状态选择：`0`=canary；`1`..`8`=dump；`<n>R`=同状态第二遍；`<n>D`=深挖计划；`<n>P`=深挖+第二遍。**没有该文件 → 载荷只做一次只读 open，然后返回** |
| `a:\GX9RAM<n>[R|D|P].BIN` | 16 B 头 + 13 块（格式见 4.2） |
| `a:\GX9RAM<n>[R|D|P].RUN` | **trip 文件**：第一次读 RAM **之前**创建。若采样中途 abort（未映射页→重启），下次挂载看到它就立刻返回，**不会变成无限重启循环**。重跑 = PC 上删掉它 |
| `a:\GX9RAM<n>[R|D|P].LOG` | 成功时的一行结果：`GXRM2 st=<状态> fl=<标志> blk=13/13 byt=442368 try=<tries> st=0` |
| `a:\GX9RAM<n>[R|D|P].ERR` | 失败时的一行（写盘中断/空间不足）：同格式，`st=1`，`blk=<已完成>/13`。**成功才写 `.LOG`，失败写 `.ERR`**，避免截断把上一次结果冲掉 |
| `a:\GX9TRIG.TXT` | canary 记录（32 B），只在 `STATE.TXT=0` 时写 |

### 4.2 `.BIN` 格式（`GXRM` v1，与旧快照兼容）

```
+0   'G','X','R','M'          +4   version = 1 (u32)
+8   block_count = 13 (u32)   +12  meta (u32)
     meta = 0x53<<24 | state<<16 | flags<<8 | tries
            flags bit0 = DEEP 计划, bit1 = 第二遍
            meta == 0 表示"旧载荷的未标注 dump"（out/ramdump/GX9RAM.BIN 的 +12 就是 0）
+16  每块: addr u32 | len u32 | len 字节 RAM（块头与数据交错）
```

- 状态号同时写在**文件名**和 **meta** 里：文件可能被 PC 改名，meta 不会。
- 旧格式只差 `+12` 的含义（旧载荷写 0 且从不回填），`port/gx9/analyze_ramdump.py` 只打印该字段、不依赖它，所以新 dump 仍可被它解析（**仅限 13 块基础计划**）。
- 校验方式沿用分析脚本：把 13 个 8 B 块头拼起来做 CRC-32/IEEE。基础计划的常量是 `0xe4ba0bb7`（`reports/ramdump.md` §4.2）。

### 4.3 计划表（基础 13 块 = `out/ramdump_plan.tsv`，逐字节相同）

| # | 地址 | 大小 | 内容 | 依据 | 覆盖字面量 |
|---|---|---:|---|---|---:|
| 1 | `0x03EA2400` | 1 KiB | 设置 WB 行 | `settings_final.tsv` dst | 2 |
| 2 | `0x03EAF000` | 15 KiB | 设置影子（当前块） | `settings_final.tsv` 22 个 dst 的落点 | 12 |
| 3 | `0x03EB5800` | 1 KiB | 设置尾部（DCF 名块） | `settings_final.tsv` dst | 0 |
| 4 | `0x05EB0000` | 320 KiB | 菜单活表（页表/子表/值表） | `ramdump-analysis.md` §2.2、`ram-live-state.md` §2 | 68 |
| 5 | `0x0612B000` | 1 KiB | 设置镜像窗口 | 真机读回 | 4 |
| 6 | `0x06137C00` | 2 KiB | 设置镜像窗口 | 真机读回 | 9 |
| 7 | `0x0613B000` | 5 KiB | 设置镜像窗口 | 真机读回 | 23 |
| 8 | `0x061FDC00` | 75 KiB | TCB 数组（`THRD`, stride `0x144`） | 固件常量 `0x03FC2BE4` + dump 结构 | 1 |
| 9 | `0x06219000` | 1 KiB | key word 窗口 | `boot-blockers.md` §3 | 3 |
| 10 | `0x0621A000` | 1 KiB | key / 镜像窗口 | 真机读回 | 3 |
| 11 | `0x06293C00` | 1 KiB | 指针表窗口 | 真机读回 | 1 |
| 12 | `0x0634FC00` | 8 KiB | 模式结构（`mode_state.tsv` 8 个地址） | USB 实测 | 3 |
| 13 | `0x06352C00` | 1 KiB | 表窗口 | 真机读回 | 2 |
| | **合计** | **442,368 B** | → 文件 442,488 B | | **131** |

**关于"扩展区间"**：本方案 P0 **不扩**基础计划。理由不是省事，是证据：所有真机观测到的状态相关槽位
（`ram-live-state.md` 的 0x5EB*/0x5EC*、`mode_state.tsv` 的 0x634F*/0x3EAF*）**都已经落在上面 13 块内**；
扩出去没有观测支撑，只会增加 abort 风险和写卡时间。真正需要扩展的是"字面量覆盖"（不是"差分"）：
`ramdump-analysis.md` §6.1 的 #2/#3 两段（菜单上沿 `0x05F00000..0x06000000` 1 MiB、设置镜像前半 `0x06000000..0x0612B000` 1.17 MiB）
放进**可选 DEEP 计划**（`STATE.TXT` 带 `D`），共 2,715,648 B 数据 / 文件 2,715,768 B。这两段**没有读回证据**，属于"愿意赌一次 abort 才用"的开关。

### 4.4 失败行为（fail-safe，逐条对应铁律）

| 情况 | 载荷行为 | 卡上留下 |
|---|---|---|
| 没有 `STATE.TXT` | 立刻返回；**全程只有一次只读 open** | 无 |
| 标记内容不是 0–8 | 直接返回，什么都不写 | 无 |
| `.RUN` 已存在（同状态/同后缀试过） | 只读 open + close，返回 | 只读，零写 |
| `.BIN` 建不了（无卡/只读/满） | 返回，**不建 `.RUN`** → 下次挂载可安全重试（此时还没读 RAM） | 无 |
| 头写失败 | 关文件返回，不建 `.RUN` | 可能留下空 `.BIN`（下次覆盖） |
| `.RUN` 建不了 | 关 `.BIN` 返回，**不读 RAM** | 头 + 空 `.BIN` |
| 块读写失败/短写 | 短写自动续写；真失败就停，写 `.ERR`（`st=1`, `blk=<已完成>`） | `.BIN`（部分）+ `.RUN` + `.ERR` |
| 读未映射页 → CPU abort → 相机重启 | 载荷无法捕获；靠 `.RUN` 已存在，**下次挂载立即返回** | `.BIN`（部分）+ `.RUN` |

- RAM **只读**：仿真里用 Unicorn 的写钩子记录了全部 guest 内存写，**全部落在自己的栈区**（0x00200000..0x00210000），没有一次写到 RAM 数据区 [O]。
- 不碰 `0x70`、不碰 `0x40000000`、不写 flash/EEPROM；镜像里也没有这些常量 [O]。
- 不用 `fs_remove`：删除标记需要第 5 个 API，而"防重启循环"用 `.RUN` 文件就够了（只用 open/write/close）。副作用是标记会一直留在卡上——**这是有意的**，删标记由用户在 PC 上做。

### 4.5 构建与校验

```sh
. tools/env.sh
clang --target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -Os -ffreestanding \
      -fno-builtin -fno-stack-protector -fno-asynchronous-unwind-tables \
      -Wall -Wextra -c port/gx9/payload_ramdiff.c -o ramdiff.o
ld.lld -T port/gx9/payload_ramdump.ld ramdiff.o -o ramdiff.elf     # 基址 0x00A13008
llvm-objcopy -O binary ramdiff.elf ramdiff.raw
# 文件 = "GXLD" + 4 字节 0 + raw
```

| 校验 | 结果 |
|---|---|
| 镜像大小 | 代码 **1,540 B**，文件 **1,548 B**（`sha256 10d554d0…2d43a4`） |
| `entry` 位置 | `0x00A13008`（= 加载基址 + 8，loader 调 `base+9`）[O] |
| 计划表 | `PLAN_BASE` 与 `out/ramdump_plan.tsv` **13 行完全相同**；两张表在镜像里逐字节可查 [O] |
| 外部调用 | 全部 `blx rN`（地址由 `movw/movt` 合成），无裸 `bl` 远跳；无 `udiv/sdiv` [O] |
| 仿真测试 | **59/59 通过**（Unicorn 2.1.4，ARM/Thumb 互跳用 ARM trampoline 进入）[O] |

仿真覆盖（摘要，完整清单见运行日志）：
无标记零写；canary 只写 32 B；`3` 生成 442,488 B 且逐字节等于 RAM 模型；`.RUN` 先于第一次数据写；短写 1000 B 上限仍字节精确；
写失败 → `.ERR st=1` 且 `.LOG` 不存在；`.RUN` 存在时只读返回；`.BIN` 建不了时不建 `.RUN`；垃圾标记不写；`r0` 越界时不读状态区。

---

## 5. 分析器：`port/gx9/diff_analyze.py`

### 5.1 用法

```sh
cd nova-gx9
# 最基本的 4 状态 + 噪声地板
python port/gx9/diff_analyze.py \
    --dump S1=out/diff/GX9RAM1.BIN  --dump S1b=out/diff/GX9RAM1R.BIN \
    --dump S3=out/diff/GX9RAM3.BIN  --dump S3b=out/diff/GX9RAM3R.BIN \
    --repeat R1=S1,S1b --repeat R3=S3,S3b

# 机器可读 / 落表（默认不写任何文件）
python port/gx9/diff_analyze.py <dumps...> --json
python port/gx9/diff_analyze.py <dumps...> --out out/diff_20261206.tsv
```
标签规则：`--dump 标签=路径` 优先；否则 `GX9RAM<n>[R|D|P].BIN` 自动识别成 `S<n>`；旧快照可用 `--dump S0=out/ramdump/GX9RAM.BIN`。
**只有一份 dump 也能跑**（稳定区=全部，候选一律 `undetermined`），用来验格式。

### 5.2 输出结构

| 段 | 内容 |
|---|---|
| §0 inputs | 每份 dump 的大小/格式/状态/标志/tries/块数；截断、坏头会单独标 |
| §1 coverage | 交集可比较字节、变化字节、稳定比例、抖动字节数 |
| §2 stable | 按区域列稳定字节；**2.1 锚点复核**：TCB `THRD`×234/stride、菜单页 0 首行、页表行 id/type 不变、子表指针不变、设置影子可读、值表稳定 |
| §3 changed | 每个变化槽位一行：`addr / 区域+off / 各状态值 / class / 最可能功能 / 强度`；3.1 逐条证据；3.2 按类小计 |
| §4 cross-ref | 与 `ram_literals_final.tsv`/`settings_final.tsv`/`mode_state.tsv` 对齐：命中哪些候选/设置字段/模式字，以及每个候选的读数；4.1 需复核清单 |
| §5 noise floor | 同状态重复的抖动槽位（**排除出状态字**） |
| §6 caveats | 口径与边界（原样打印，避免读者误用） |

### 5.3 强度分级（fail-closed）

| 强度 | 判据（任一） |
|---|---|
| `high` | ① 地址命中 `settings_final.tsv` 的 dst；② 命中 `mode_state.tsv` 的模式字，且**观测值与表里的 photo/video 对上**；③ 菜单行 `+2` 状态字节出现 `0x04↔0x02`（`ram-live-state.md` 实测过的选中翻转）；④ 菜单行 sub 指针的所有状态值都落在菜单活表内 |
| `medium` | 结构谓词成立但**没有先验值可对**：菜单行签名合法、TCB 槽位、设置块内偏移、模式结构内偏移、`ram_literals` 候选命中 |
| `low` | 只有区域标签或值形状线索（低字节动/高字节不动、±1/±2 步进） |
| `jitter` | 同状态重复之间就不一致 → **不是状态字**，直接排除 |

> 强度的含义是"对**这个猜测**的证据强度"，不是"这条字面量 resolved 了"。

### 5.4 方法学验证（用真实快照 + 人工植入差异，**不是真机结果**）

拿 `out/ramdump/GX9RAM.BIN` 克隆 5 份，在已知槽位植入"photo/video/playback/菜单选中/抖动"5 类变化，
跑 `--repeat R1=S1,S1b`，得到的读数与植入完全一致 [O]：

| 植入 | 分析器读数 |
|---|---|
| `0x3EAF000`/`0x3EAF0F4` = photo↔video | `mode word` + `high`，并打印 `S1=photo … S4=video` |
| `0x634FCD4/FDC0/FDC4/FDC8/FE48` | `mode word: …` + `high`（7 个字的 photo/video 全对上） |
| `0x5EB08E0+2` 4→2 | `menu_state` + `high`（"0x04↔0x02 = 选中翻转"） |
| `0x5EB090C` sub 指针改到表内另一地址 | `menu_sub` + `high`（所有值都在 `0x5EB0000..0x5F00000`） |
| `0x5EC6D3C` 只在 S1/S1b 之间不同 | `jitter`，**被排除**在状态字之外 |
| 候选 `0x1D20AB4(page_base) → 0x5EB08E0` | 读数 `expected`（动的是预期活字节 `+2`） |
| 候选 `0x1D20ABC(row) → 0x5EB0908` | 读数 `check`（结构字段 sub 动了，需要复核） |

锚点复核同时通过：TCB `THRD` 234/234、页表行 id/type 764/764 不变、值表 2,116/2,116 行字节相同、设置影子可读。

---

## 6. 预期收益（估算方法与依据）

### 6.1 估算法（三步，都可复算）

**第 1 步：可触及上界。** 一条字面量能被差分"检验"，前提是它有 GX9 地址且该地址落在 dump 块内。
把 `out/ram_literals_final.tsv` 的 `gx9_candidate` 与 13 块区间求交 → **105 行**（7 resolved + 98 candidate）[O]。
其余 333 行 `gx9_candidate='-'`，差分无法触及（这是映射缺口，不是差分的锅）。

**第 2 步：这 4 个状态能激活哪些角色。**

| 角色 | 行数（438 总） | 其中在块内 | 4 状态是否激活 | 依据 |
|---|---:|---:|---|---|
| `row` 菜单行 | 150 | 46 | 只激活**被显示页的选中行**（`+2`） | `ram-live-state.md` §2：操作员按 ↓ 时只有光标经过的 6 行翻位 |
| `sub` 子表 | 99 | 30 | 子表**内容**可能随页/选中变化 | 同上（`0x5EB0xxx` 子表） |
| `page_base` 页基址 | 5 | 3 | 页基址本身不变，**首行 `+2` 会变** | `ramdump-analysis.md` §4.2 |
| `tcb` | 1 | 1 | 记录头 `THRD`/stride 不变，**槽内字段可能是活的**（本方案只把 `THRD`/stride 当锚点） | 本次仿真锚点 234/234 |
| `other` 设置/模式/其它 | 183 | 25 | **最可能被模式/回放激活** | `mode_state.tsv` 7/8 字 photo≠video |

**第 3 步：一条候选"行为确认"需要**：① 地址在块内；② 该状态对它产生**预期方向**的变化；③ 与 GX80 角色语义一致。
三条都满足才记 `supports`/`expected`；只满足 ① 的是 `not-exercised`（这些状态没碰它），不是失败。

### 6.2 估算表

| 目标 | 上界 | 4 状态（一轮 8 份 dump）预期 | 依据 |
|---|---:|---|---|
| 稳定/变化全图 | 442,368 B | 100% 覆盖 | 13 块交集（§5.1） |
| 结构锚点（TCB+菜单+设置） | 76,800 + 327,680 + 17,408 B | ≥99.9% 稳定 | 单快照里已 100%；状态只改选中行/模式字/UI 标志 |
| `mode_state` 模式字复现 | 8 | **7** | photo≠video 的 7 个；S1↔S4 |
| candidate 行为读数 | 98 个地址（98 行） | **98/98 全有读数**，其中 `supports/expected` 约 **3–8** | 25 条 `other` 最可能被激活；73 条结构角色大多应保持稳定（那本身也是读数） |
| 候选"需复核" | — | 0–3 | 结构字段（sub/id）真动了才会出现，动多半是页面重建，要人工看 |
| **新增 resolved** | 0（口径不变） | **0** | 差分是第三通道；项目 resolved 仍是 A+B（§1.2） |
| 设置字段（NEED-HW） | **14** | 4 状态 **0–2**；每加 1 个设置态 +1 | 4 状态是模式级，不改单字段（§3.2） |
| 设置字段（8 状态矩阵） | 14 | **8 / 轮**（两轮做完） | 每状态 1 次设置切换 |

### 6.3 一句话

**4 状态买不到"更多 resolved"**（上限 35 条不因差分而变），买到的是：
① 98 条 candidate 的行为读数与 3–8 条实质支持；② 442 KB 的稳定锚点图（S9 菜单/设置补丁直接用）；
③ 7 个模式字的第二份独立观测；④ 把"设置块偏移→功能"这件事从"猜"变成"改一档看谁动"的流水线（S5–S8，14 条 NEED-HW 的通道）。

---

## 7. 最小可行版本：只能做 2 个状态时选哪两个

### 7.1 推荐：**S1（拍摄态）+ S3（菜单第 1 页）**

| 理由 | 数字/证据 |
|---|---|
| 菜单族是字面量大头 | 438 条 refused RAM 字面量里，`src/natmenu_table.inc` 占 **308 条（70.3%）**，加 `src/natmenu.c` 及 natm 测试共 **317 条（72.4%）**（`build/gx9/rewrite_check.tsv` 按 file 分组，地址去重）[O] |
| 菜单块是 dump 大头 | `0x5EB0000..0x5F00000` = 320 KiB = 基础的 **74%**，也是唯一有双通道锚定的**菜单页**结构（页 0/页 9） |
| 操作最省 | S3 只需按一次 MENU；S2 需要卡里**有照片**才能停在回放，S4 要拨盘——S3 的前置条件最少 |
| 差值信息量最大 | 打开菜单 + 光标落位会改：显示页所有行的 `+2` 状态字节（实测 6 行 `0x0104→0x0102`）、页/选中相关 UI 字（`0x5EC2xxx`），同时**不动** 99.9% 的菜单块 → 稳定/变化两侧都有货 |
| 立即能用的产出 | 菜单行 `+2`/`+3` 语义、当前页的行集合、菜单块稳定锚点（NOVA 的 S9 菜单要写的就是这些） |

预期：98 个 candidate 地址全部拿到读数；`supports/expected` 集中在菜单行 state 字节与少量 `other`（约 2–5 条）；
菜单块 ≥99.9% 稳定；TCB/设置块作为对照锚点。

### 7.2 后备：如果 T0 证明只能开机触发 → **S1（P 档开机）+ S4（视频档开机）**

这时只有"跨掉电保持"的东西能当变量：拨盘档位、持久化设置。收益变成：
7 个 photo≠video 模式字的复现（`mode_state.tsv` 全表）+ 设置块 `0x3EAF000/0x0F4` 的确认；
回放/菜单两态**采不到**，只能等方案 A 或退回 USB 只读采样（`port/gx9/ram_watch.py`）。

---

## 8. 风险与边界

| 项 | 说明 | 缓解 |
|---|---|---|
| 运行中插卡不触发（T0 失败） | 回放/菜单态不可达 | 方案 B（§3.3）；或 USB service 只读采样 |
| 读未映射页 → 重启 | 基础 13 块 9 块有真机读回，4 块是结构/内核地址；DEEP 的 2 段无读回 | `.RUN` 先建后读，最坏"这次没采到"，不会循环；DEEP 只在愿意赌时用 |
| 挂载窗口污染 | 采样点在"卡挂载回调内部"，FS 缓存/挂载状态会变 | 所有状态走**同一采样点、同一套文件操作**，噪声对消；再用 `--repeat` 量化抖动 |
| 写 dump 改变卡内容 | 新增 `.BIN` 会改变"卡上文件数"，可能影响回放/菜单里的文件类槽位 | 同状态第二遍会暴露它（抖动）；分析器已把抖动排除 |
| 启动过渡态 | 现有快照 `0x634FCD4=0x04130194` 是三态之外的值 → 启动挂载采样不等于"拍摄态" | 这也是**优先方案 A**的理由；方案 B 下要把"过渡态"写进结论 |
| 单机无 GX80 金样 | 没有"同槽位值相等"的第二通道 | 差分只做行为判定；resolved 仍按 A+B |
| 状态不可复现 | 用户操作差异（菜单停在哪一项）会改变差值 | 操作清单固定到"第 1 页、光标首项、停 3 s"；分析器按行 id 报，不假设行序 |

---

## 9. 复现清单与产物

```sh
cd nova-gx9

# 1) 编载荷（产物 out/GX9LDR_RAMDIFF.BIN，1,548 B）
. tools/env.sh
clang --target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -Os -ffreestanding \
      -fno-builtin -fno-stack-protector -fno-asynchronous-unwind-tables \
      -Wall -Wextra -c port/gx9/payload_ramdiff.c -o /tmp/ramdiff.o
ld.lld -T port/gx9/payload_ramdump.ld /tmp/ramdiff.o -o /tmp/ramdiff.elf
llvm-objcopy -O binary /tmp/ramdiff.elf /tmp/ramdiff.raw
python -c "open('out/GX9LDR_RAMDIFF.BIN','wb').write(b'GXLD'+b'\0\0\0\0'+open('/tmp/ramdiff.raw','rb').read())"

# 2) 真机（先做 T0，见 §2.3；再按 §3.3）

# 3) 分析（PC）
python port/gx9/diff_analyze.py --dump S1=... --dump S1b=... --dump S3=... --repeat R1=S1,S1b

# 4) 旧快照单份也能跑（验格式）
python port/gx9/diff_analyze.py --dump S0=out/ramdump/GX9RAM.BIN
```

产物：

```
out/GX9LDR_RAMDIFF.BIN              1,548 B（8 B "GXLD" 头 + 1,540 B 代码）
port/gx9/payload_ramdiff.c          396 行（载荷源码 + 协议/失败行为注释）
port/gx9/diff_analyze.py            1,073 行（差分分析器）
reports/diff-dump.md                本文件
```

> 构建时用到的 `/tmp` 中间文件（`.o/.elf/.raw`）和 Unicorn 仿真脚本不随交付；仿真脚本可按 §9 的编译步骤 + 本文 §5.4 的描述复现（`unicorn 2.1.4`、`capstone 5.0.7` 已装）。

---

## 10. 证据索引

| 结论 | 证据 |
|---|---|
| 载荷入口 = base+8、r0=`loader_status`、`GXLD` 魔数、清 cache | `port/gx9/loader_gx9.S`、`reports/loader-hook.md` §1.5、`port/gx9/check_loader.py` |
| 载荷在"卡挂载事件、系统被告知卡就绪之前"跑 | `reports/loader-hook.md` §1.3（容器函数逐指令） |
| "每次挂载都跑 / 重新插卡会再跑" | `repo/developer/docs/ENGINEERING-NOTES.md:42,67`（GX80 文档，GX9 为 [I]） |
| 载荷能在真机写 432 KiB 卡 | `out/ramdump/GX9RAM.BIN`（442,488 B，13 块，0xe4ba0bb7） |
| 13 块计划与覆盖数 131 | `out/ramdump_plan.tsv`、`reports/ramdump.md` §3.2 |
| 438 = 7 resolved / 98 candidate / 333 refuse | `out/ram_literals_final.tsv`、`reports/ramdump-analysis.md` §4 |
| 门禁 689 处 / 438 去重地址；natmenu 308（70.3%） | `build/gx9/rewrite_check.tsv`（按 `file` 分组、地址去重） |
| 设置 43 行 / 14 条 NEED-HW / 22 个 dst | `out/settings_final.tsv` |
| 模式字 8 个、7 个 photo≠video | `out/mode_state.tsv` |
| 菜单行 `+2` 状态字节 0x04↔0x02、6 行翻转 | `reports/ram-live-state.md` §2 |
| 菜单活表 8 B 行结构、页 0/9 双通道锚定 | `reports/ramdump-analysis.md` §2.2、§4.1 |
| resolved 上限 35 条 | `reports/ramdump-analysis.md` §6.3 |
| 8.3 文件名是硬要求 | `reports/ramdump.md` §8.1（`GX9DUMP` 特意选 8.3） |
| 现有快照是启动过渡态 | 本次现场读取 `out/ramdump/GX9RAM.BIN`：`0x634FCD4=0x04130194`；`0x3EAF000=0x010B0048`、`0x3EAF0F4=0x001D4C4C`（video 值）；`0x634FDC0=0x00140020`（photo 值） |
