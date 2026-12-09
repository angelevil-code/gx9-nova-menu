# navv7 — NOVA-GX9 载荷（navv6 + 两条来自第三方实机验证的改进：SMP 代码发布、MUTEKEY=2 选择性静音）

本目录是**纯新增**产物：`port/gx9/navv6/` 的完整副本作为起点，只改本目录内的文件。`navv2/`…`navv6/`、
`novahold/`、`novanav/`、`hookdraw/`、`repo/`、`_todo.json`、`CURRENT.md`、`verify_all.sh` 全部是只读输入；
`build_navv7.sh` 在构建前后各校验一次受保护目录清单（`out/protected-before.txt`，含 navv2…navv6 全部源码，
路径/大小/mtime；`out*` 与 `__pycache__` 一律剪掉）与 **10 个 BIN 的 sha256**（9 个已发布 + navv6），任一变化即拒绝出包。

- 产物：`out/GX9LDR_NAVV7.BIN`（GXLD + **40 B GX9S 自校验尾**；入口符号 `0x00A13008`，刷入的 stub 调 `base+9`）
- 语言包：`out/NOVALANG_NAVV7.BIN`（68,168 B，与 navv6 的包逐字节相同）
- 构建：`sh port/gx9/navv7/build_navv7.sh`（全离线；约 12 分钟）
- 证据：`port/gx9/navv7/out/build-info.txt`、`navanav.disasm.txt`、`navanav.readelf.txt`、
  `history/`（无）、测试输出见构建日志

## 0. 一句话结论与「未证实」边界

| 改进 | 做了什么 | 我们证到了什么 | **没有证到什么** |
|---|---|---|---|
| 1. SMP 代码发布 | 每一次写代码字节（swap stub、funnel、OSDOFF stub/applier、MUTEKEY 站点）都走 `IRQ_LOCK … 写 … DCCMVAC+DSB+ICIALLUIS+ICIALLU+BPIALLIS+BPIALL+DSB/ISB … IRQ_RESTORE`，替代 navv6 的"只失效本核 I-cache"（`0x043269A0` 的末尾是 ICIALLU） | 指令序列、编码、调用次数、IRQ 锁配对全部在链接产物里逐条断言（`check_navv7.py` 3/4/10 组、`test_navv7_mutekey.py` V7），unicorn 下真二进制跑通 | **没有上机**。ICIALLUIS/BPIALLIS 是否真的广播、ACTLR.SMP 是否使能，只有真机日志 `actlr=`/`smpbit=` 能回答 |
| 2. MUTEKEY=2 | 把 0x041B5C2C 的 `bl 0x041B5150` 改写成 B.W → 8 字节 thunk → 我们的 handler：先调原 builder，再按 `MUTE_MASK` 清 `0x062191F8`（key+0x50 记录首字）的位，然后回 0x041B5C30 | 地址/字节/调用链全部从**我们自己的** `03_program.bin` 复核（V1）；安装、三态、四条退出路径、按位清/保留、我们自己的解码不受影响，全部在 unicorn 下断言 | **记录首字的位布局不是我们测的**。我们用假 state 调真实 builder 时它写出的是 0x80（依赖实机按键状态），所以"清哪一位吞哪个键"的语义只有第三方实机报告作依据；我们只证明了"按 mask 清位、别位不动" |

> 本目录的任何"实机验证"字样都指**第三方报告**；本项目没有 navv7 的相机飞行记录。地址是我们复核的，
> 行为结论是第三方的 —— README 里逐条分开写。

## 1. 改进 1（P0）：四核/SMP 的代码发布

### 1.1 问题

navv6 每次写完 4 字节代码后调用固件 `0x043269A0`（`gx9.h` 的 `icache_invalidate_all`）。我们复核了这个函数的
开头是 `str lr,[sp,#-4]!`（`04 e0 2d e5`），而它的最后一步是 **ICIALLU** —— 按 ARM 架构，ICIALLU 只作用于
**执行它的那个核**。GX9 是 Cortex-A7 SMP：swap funnel 的调用者、按键任务、显示 builder 都可能被调度到另一个核，
那个核的 I-cache 里可能还是旧的 `B.W` 或旧函数入口。

第三方的 DC-GX9 v1.5（fw `0x0151`）报告用的是 ARMv7-A 的标准 Inner-Shareable 广播（DCCMVAC + DSB +
ICIALLUIS + ICIALLU + BPIALLIS + BPIALL + DSB + ISB），并用我们的 `IRQ_LOCK`/`IRQ_RESTORE` 保护。

### 1.2 我们复核过的固件入口（全部来自 `out/gx9_dec/03_program.bin`，基址 0x03E80000）

| 地址 | 字节 | 含义 |
|---|---|---|
| `0x04326468` IRQ_LOCK | `00 30 0f e1 80 00 0c f1 b0 2f 10 ee …` | `mrs r3,apsr` / `cpsid i` / `mrc p15,0,r2,c0,c0,5`（MPIDR）/ 每 CPU 结构 / **`mov r0,r3`；`bx lr`** → 返回旧 CPSR |
| `0x041B1C30` IRQ_RESTORE | `80 00 0c f1 … 00 f0 21 e1 1e ff 2f e1` | `cpsid i` … **`msr cpsr_c,r0`；`bx lr`** → 参数 r0 就是 IRQ_LOCK 的返回值 |
| `0x043269A0` 旧的 icache 失效 | `04 e0 2d e5` … | navv6 用的那个；本地失效 |

两者都是 **ARM 态**（地址为偶数），所以从 Thumb 调用必须 `blx` 一个偶数地址（`gx9.h` 的写法就是如此）。

### 1.3 实现

- `smp_sync.S`：`gx9_icache_sync_smp(addr,len)`（ARM 态，19 条指令，逐条编码写在注释里）+ `gx9_actlr_read`
  （`mrc p15,0,r0,c1,c0,1`）+ 两个 Thumb 尾调用跳板（C 不能直接 `bl` 一个 ARM 符号）。
  逐字节编码：`e3c0201f e0801001 e281101f e3c1101f f57ff04f e1520001 2a000002 ee072f3a e2822020
  eafffffa f57ff04f e3b00000 ee070f11 ee070f15 ee070fd1 ee070fd5 f57ff04f f57ff06f e12fff1e`
  （DCCMVAC=`ee072f3a`，ICIALLUIS=`ee070f11`，ICIALLU=`ee070f15`，BPIALLIS=`ee070fd1`，BPIALL=`ee070fd5`）。
- `smp_sync.c/h`：唯一的代码写入口
  - `gx9_code_write(addr,bytes,len)`：`irq_lock()` → 逐字节 `p_poke8` → `gx9_icache_sync_smp` → `irq_restore()`；
  - `gx9_code_write_words(addr,words,n)`：对齐 32 位存储版本（给 8 字节 thunk 用，单次对齐写是 single-copy atomic）；
  - `gx9_code_sync(addr,len)`：只发布不写；
  - **保留一次固件 `0x043269A0` 调用**（在广播之后）：它是同一动作的本地那一半，也是 navv4 受保护的 H5 故障注入点
    （"写没落地"要能在 store 与回读之间注入），删掉它等于悄悄废掉一条 P0 用例；
  - `SMPSYNC=0` 回退到 navv6 的本地路径（`dcache_clean` + `icache_invalidate_all`），日志 `smplocal=` 可见；
  - 计数器：`smpsync=`（广播次数）、`smplock=`（IRQ 锁配对次数）、`smplocal=`（回退次数）。
- 调用点：`navanav.c`（swap stub、funnel、恢复/回滚）、`osd_off.c`（OSDOFF stub、applier、恢复）、
  `mute_key.c`（MUTEKEY=1 站点）、`mute_key2.c`（thunk + MUTEKEY=2 站点）。
- 每次 entry() 读一次 ACTLR 并写进卡片日志：`actlr=0x........`、`smpbit=`（bit6，Cortex-A7 的 SMP 位）。

### 1.4 证据（离线）

- `check_navv7.py` 第 3 组：19 条指令逐字比对 + ACTLR 函数 + 跳板字面量；第 4 组：`gx9_code_write` 里
  IRQ_LOCK/IRQ_RESTORE 常量、各调用点确实 `bl` 到门；第 10 组：两个入口地址保持偶数。
- `test_navv7_mutekey.py` V7：MUTEKEY=0/1/2 安装时分别 **2/3/4** 次广播、同样次数的 IRQ 锁；
  mode 2 的四次目标逐一断言（`0x03E9F098`、`0x0480A442`、`0x03E9F0E4`、`0x041B5C2C`）；`SMPSYNC=0` 时广播 0 次、
  `smplocal=4`、站点仍然被改写（回退可用）。
- `test_navv7_equiv.py`：MUTEKEY=0/1 与 navv6 帧缓冲、shadow 块、全部日志字段一致。

### 1.5 如果 ICIALLUIS 不被支持 / SMP 位没开：最坏会怎样、怎么检测

**最坏情况 A：CPU 不实现 ICIALLUIS/BPIALLIS（CP15 未分配操作）**
- 架构上 Cortex-A7 是 ARMv7-A，含这两条；真不实现时，MCR 触发 **UNDEFINED 异常**。
- 第一次广播发生在 `install()` 里（`gx9_code_write(STUB_SLOT,…)`），在卡片挂载回调上下文、IRQ 已关；
  异常 → 回调不返回 → 相机可能卡死/重启。此时：站点字节已经写下去了（`gx9_code_write` 先写后广播），
  但 RAM 断电即复原，**拔卡重上电即回原厂**。
- 检测：① 日志文件是否被更新 —— 第一次日志在 install() **之后**写，所以"没写日志 + 卡死"就是崩在首次广播之前的签名；
  ② 卡上 `NOVAHOLD.CFG` 写 `SMPSYNC=0` 重飞一次，走 navv6 的本地路径即可活（此时日志 `smplocal=N`、`smpsync=0`）；
  ③ 已知架构：A7 实现，正常不会走到这里。

**最坏情况 B：ICIALLUIS 存在，但 ACTLR.SMP=0（广播降级为本地）**
- 不会异常，只是**等于没广播**：回到 navv6 的语义 —— 另一个核可能还执行旧指令。
- 检测：日志 `actlr=`/`smpbit=` 是实机答案（bit6=0 即 SMP 未使能）。
- 后果按站点分开看（这是我们 P0 设计要保证的）：
  - swap funnel：残留的旧 `B.W` 仍指向**永不擦除**的 stub；`hook_swap` 的 `st.done` 门会让它 `return 0` 直通，
    即"少冻结一次"，不会崩；
  - OSDOFF applier：同理，stub 不擦除，`osd_vis_filter` 在未安装时直通；
  - MUTEKEY=1 的入口改写：旧 `movs r0,#1; bx lr` 仍指向"发布者直接返回 1"，语义不变；
  - MUTEKEY=2 的 BL：旧 BL 仍是原厂 `bl 0x041B5150`，最多少过滤一次，不崩。
- 也就是说 SMP 位没开时最坏是"改进 1 白做 + 偶尔少过滤一次"，不是崩溃；真正会崩的是 A（架构性 UNDEF）。

**离线测不到的部分**：unicorn 把 CP15 cache 维护当 no-op，所以离线只能证明"指令流正确、调用发生、
不会 UNDEF"，**不能证明跨核失效真的发生**。

## 2. 改进 2：`MUTEKEY=2` 选择性静音（只吞方向键/SET/BACK，保留快门/AE-LOCK/电源）

### 2.1 地址交叉验证（我们自己复算的）

| 事实 | 证据 |
|---|---|
| 站点 `0x041B5C2C` = `ff f7 90 fa` = `bl 0x041B5150` | 我们自己解码 T4：`(h1>>11)==0x1E`（11110 前缀），h2 高两位 `11`（BL），算出目标 `0x041B5150` |
| 站点前一条 `0x041B5C24` 是 `ldr r1,[pc,#0x2dc]`，其字面量在 `0x041B5F04` = **`0x062191A8`** | 从镜像读字面量 |
| `0x041B5C28` = `add.w r0,r1,#0x50` → **r0 = 0x062191F8**（= key+0x50，0x54 字节记录首字） | 指令 + 字面量 |
| 站点后 `0x041B5C30` = `ldr r0,[r4,#0x2c]`，`0x041B5C34` = `cbnz r0,…` | 反汇编 |
| 发布者 `0x041B4EE4`：`push {r4,r5,lr}`，`sub sp,#0x14`，收消息，**`memcpy(0x54, r5→缓冲)`**（`blx 0x041B1CB4`），发消息 `0xC1`（`bl 0x0421ACF4`） | 反汇编 |
| 发布者的调用点 `0x041B5CA0`：`bl 0x041B4EE4`，r0 也是 `0x062191F8` | 反汇编 |
| `ff f7 90 fa` 在 03_program.bin 中出现 **4 次**（`0x3FEF57C`、`0x3FFEC4E`、`0x0418DABC`、`0x041B5C2C`），**只有最后一个**解出 `0x041B5150` | 全镜像扫描 + 解码 |

结论：站点拿到的指针就是发布者稍后 `memcpy` 的那块记录；**在 builder 返回之后、发布之前**按位清，
   发布出去的 IPC 消息里就没有这些位，而我们的解码读的是另一个字 `0x062191A8`，不受影响。

### 2.2 机制（一次 4 字节站点 + 一次 8 字节 thunk，都可逆）

```
0x041B5C2C  ff f7 90 fa          bl 0x041B5150            ← 原厂
            <B.W → 0x03E9F0E4>   （安装时算出来，回读校验）
0x03E9F0E4  00 4b 18 47          ldr r3,[pc,#0] ; bx r3   ← thunk（loader 槽 padding +76）
            <gx9_mute2_entry|1>  本镜像的 handler 字面量（每次安装原地重写）
gx9_mute2_entry (Thumb, 36 B):
    push {r0-r3,r4,lr}            ; 保持 SP 8 字节对齐
    ldr  r4, =0x041B5151 ; blx r4 ; ← 用原参数调用原 builder（原指令的语义）
    mov  r4, r0                   ; 保存返回值
    ldr  r0, [sp]                 ; r0 = 调用者传进来的记录指针
    bl   gx9_mute2_clear          ; IRQ 锁内 RMW：[0x062191F8] &= ~mask（指针不符则拒绝）
    mov  r0, r4 ; pop {r1-r4,lr} ; add sp,#4
    ldr  r1, =0x041B5C30 ; bx r1  ; 回到 BL 的下一条，像 BL 刚返回一样
```

为什么**必须**在调用之后清：`0x041B5150` 自己会写这条记录（它的子函数在 `0x041B4FEC` 用 `strd r1,r7,[r0]`
写首字），清早了会被它覆盖。第三方结论与我们反汇编一致。

槽位共存：`OSDOFF=1` 的 28 字节跳板在 +48，MUTEKEY=2 的 thunk 固定在 +76，两套跳板互不覆盖；
`OSDOFF=1 + MUTEKEY=2` 的飞行在 `test_navv7_mutekey.py` V9 里验证（安装 6 次发布、释放后 9 次，
两个站点都回读恢复）。

### 2.3 `MUTE_MASK` 的语义

- 默认 = `KEY_UP | KEY_DOWN | KEY_PREV | KEY_NEXT | KEY_SET | KEY_BACK`（用 CFG 里已有的六个键值现算；
  `KEY_PREV/KEY_NEXT` 默认 0，所以默认 mask 是 `0x1098`）。
- **不含** `KEY_AFAE`（0x400，AE-LOCK，我们实测过）、不含快门位、不含电源位；卡片显式写 `MUTE_MASK=` 时以卡片为准
  （日志 `mutemask=` 打印实际生效值）。
- `MUTE_MASK=0` → 拒绝（`mute=0x48`），不装一个永远不过滤的钩子。
- `KEYADDR != 0x062191A8` → 拒绝（`mute=0x47`），理由与 MUTEKEY=1 相同：吞了相机的菜单键、自己又看不到键，
  操作员会两头落空。

### 2.4 失败关闭（三态 + 回读）

安装前逐项校验，任一不符 → **一个字节都不写**，日志写原因：
1. 记录字面量 `0x041B5F04 == 0x062191A8`；
2. 站点上下文三字 `0x0050F101 / 0x25006AE0 / 0xE02ABB90`（`ff f7 90 fa` 单字不唯一，必须带上下文）；
3. 被调函数 `0x041B5150` 仍是 `push.w {r4-r11,lr}`（`0x5FF0E92D`）；
4. 站点三态：`ORIG`（原厂 BL，且解码目标必须是 `0x041B5150`）/ `OUR_PATCH`（上一次飞行留下的我们的 B.W → **接管**，
   不拒绝）/ 其他（`OTHER` → 拒绝，`mutest=` 打出实际字）；
5. 8 字节 thunk 区：`0xFF` 或我们自己的 `00 4b 18 47`；
6. B.W 先编码再解码回验；
7. 写 thunk、写站点，各自**回读**；站点回读失败**无条件**恢复原 BL。
发布（release）：只有站点仍是**我们的** B.W 才写回原 BL；别人的字节绝不覆盖；thunk **永不擦除**
（另一个核可能还在执行旧 B.W，必须落在可执行字节上）。

状态码（`mute=`，0x4x 是日志码不是 errno）：`0x47` KEYADDR 不符、`0x48` 空 mask、`0x49` 站点不是分析的 BL、
`0x4A` 上下文变了、`0x4B` thunk 区不是我们的、`0x4C` 编码/回读失败、`0x4D` 回读失败（站点已恢复）、
`0x4E` 恢复失败、`0x4F` release 遇到别人的字节（不覆盖；`g.status` 在 release 里没有人读，可能被优化掉，
    可观测量是日志 `mutel=0`）。

### 2.5 日志字段（navv7 新增；MUTEKEY=0/1 时不打印 mute* 新字段，保持与 navv6 可比）

```
mutereq=0|1|2   mute=0|1|2|0x4x   mutest=<站点原 4 字节>   muteq=<回读>   mutel=<恢复>
mutemask=0x........ mute2f=<thunk 进入次数> mute2c=<真正清过位的次数> mute2s=<拒绝次数> mute2w=<站点写次数>
smpcfg=0|1 actlr=0x........ smpbit=0|1 smpsync=<广播次数> smplock=<IRQ 锁配对> smplocal=<回退次数>
```

### 2.6 局限（写清楚，不让读者误读）

1. **记录首字的位布局不是我们测的**。我们只知道 `0x062191F8 = key+0x50`、发布者会 `memcpy` 它。
   用假 state 调真实 builder 时它写出 `0x80`（依赖实机按键状态），所以"清 bit3/bit4/bit7/bit12 分别吞
   UP/DOWN/BACK/SET"这条语义**只有第三方实机报告作依据**。我们的断言只证明：给一个含这些位的字，
   我们清掉 mask 内的位、保留 mask 外的位。
2. **发布者还有第二个调用点 `0x041B60E8`**（另一条路径，r0 也是 `0x062191F8`）。本钩子只覆盖
   `0x041B5C2C` 之后那次发布；如果另一条路径恰好在"builder 写记录"和"我们清位"之间的窗口发布，
   那一次不会被过滤。这是竞态窗口，不是常态；要完全覆盖应改为在发布者入口过滤（navv7 没有这么做，
   因为任务要求按第三方站点做）。
3. **没有上机**：MUTEKEY=2 的整条路径（真的吞键、快门真的保留）没有相机飞行记录。

## 3. 与 navv6 的差异（逐文件）

| 文件 | 变化 |
|---|---|
| `smp_sync.S` / `smp_sync.c` / `smp_sync.h` | **新增**：SMP 广播 + 唯一代码写入口 + IRQ 锁 + 计数器 |
| `mute_key2.S` / `mute_key2.c` / `mute_key2.h` | **新增**：MUTEKEY=2（站点、thunk、handler、三态、mask） |
| `navanav.c` | 加 `MUTEKEY=2` 分支、`MUTE_MASK`/`SMPSYNC` 解析、ACTLR 读取、6 个 smp 日志字段、slot 门接受 thunk、所有代码写改走门、四条退出路径改用 `mute_release()` 分派；顶部注释加 J/K 两段 |
| `osd_off.c` | 两处代码写（stub/applier）与两处恢复改走 `gx9_code_sync`/`gx9_code_write`；其余不变 |
| `mute_key.c` | `put_site` 改走 `gx9_code_write`（字节存储形态不变，navv6 的"每字节写两次"断言仍成立） |
| `sites.h` | 槽位布局注释 + `STUB_SLOT_OSD/STUB_SLOT_THUNK`（+0..47 swap / +48..75 OSDOFF / +76..83 MUTEKEY=2 thunk / +84..103 0xFF） |
| `build_navv7.sh` | 从 `build_navv6.sh` 派生：父包 navv6、保护清单加 navv6、多编两个 `.S`/两个 `.c`、多跑 4 个测试 |
| `check_navv7.py` | 新写：123 条静态断言（两条改进 + navv6 产品面 + 红线 + 地址策略 + 栈预算） |
| `test_navv7_mutekey.py` | 新写：125 条断言（V1–V9） |
| `test_navv7_equiv.py` | 新写：46 条断言（MUTEKEY=0/1 与 navv6 等价） |
| `test_navv7_guard.py` | 新写：9 个已发布 BIN + navv6 的 sha256 与受保护树 |
| 其余（`ui.c`、`nav_pages_v6.c/h`、`nav_store_v4.c/h`、`i18n_pack_v6.c`、`plat_gx9.c/h`、`stub.S`、`stubv.S`、`blob.S`、`blobv.S`、`navanav.ld`、`osd_stub.ld`、`osd_off.h`…） | **与 navv6 逐字节相同**（`check_navv7.py` 第 7 组） |

行为差异只有两处，且都只在显式要求时生效：`SMPSYNC=1`（默认）改变的是"怎么发布"而不是"发布什么"；
`MUTEKEY=2` 是新值，0/1 仍是 navv6。

## 4. 构建、测试与产物

```
sh port/gx9/navv7/build_navv7.sh
```

构建内跑（全部离线，`set -eu`，任一 FAIL 即失败）：

| 套件 | 断言 |
|---|---|
| `check_navv7.py`（静态） | 123 |
| `verify_mutekey_site.py`（MUTEKEY=1 站点证据，复跑） | 19 |
| `test_navv7_mutekey.py`（V1–V9） | 125 |
| `test_navv7_equiv.py`（MUTEKEY=0/1 与 navv6 等价） | 46 |
| navv6 的 `test_navv6_mutekey.py`（T1–T6，对 navv7 二进制） | 138 |
| navv6 的 `test_navv6_store.py` | 41 |
| navv6 的 `test_navv6_pages.py` | 423 |
| navv6 的 `test_navv6_edit.py` | 227 |
| navv6 的 `test_navv6_seal.py` | 85 |
| navv4 的 `test_navv4_osdoff.py`（受保护只读） | 43 |
| navv4 的 `test_navv4_hooksafe.py`（受保护只读，P0 恢复） | 57 |
| `test_navv7_guard.py`（9 个已发布 BIN + navv6，573 个受保护文件） | 25 |

产物（本次构建，`out/build-info.txt` 为同一来源）：

- `out/GX9LDR_NAVV7.BIN`：**封尾版**，**213,496 B**，`sha256=a279e12867a87636cb8c765fed100ae90f1832b39a060d7413f303ad9e948125`
  （裸包 213,456 B，`sha256=606db1663a626cbac621792ea66faafde9666f1628efacedadd5a20177be4ee8`）；
  `kit/payload_seal.py seal --fw-ver 0x0151 --abi 1 --flags 1`；GXLD 头与入口 `0x00A13009` 不变；
  两次独立链接 + 两次独立封尾都逐字节相同（构建脚本里 `cmp`）。
- `out/NOVALANG_NAVV7.BIN`：68,168 B，`sha256=07651e3a6990128d7a52e67d1ffeb0e1551a9be62a22ec01282dfc834f07e32c`
  —— 与 navv6 的 `NOVALANG_NAVV6.BIN` **完全相同**。
- 单板加载上限 1 MiB，本包 ~213 KB。
- 9 个已发布 BIN（NOVAHOLD / NOVAHOLD_ZH / NOVAHOLD_PIN_ZH / NOVANAV / NOVANAV_EDIT / NAVV2..NAVV5）
  与 navv6 的 sha256 **全部不变**（`test_navv7_guard.py`，25 条断言）。

## 5. 卡片用法

```
a:\GX9LDR.BIN      <- out/GX9LDR_NAVV7.BIN
a:\NOVALANG.BIN    <- out/NOVALANG_NAVV7.BIN
a:\NOVAHOLD.CFG    <- 例：HOOK=1 / FRAMES=300 / HOLD=15000 / MUTEKEY=2 / SMPSYNC=1 / OSDOFF=1
a:\NOVAUI.CFG      <- 持久化设置（LANG_IDX/MENU_STYLE/S9_GUIDE/ACCENT）
```

- `MUTEKEY=0`（默认）：navv6，什么都不碰。
- `MUTEKEY=1`：全静音（navv5 行为，相机不处理任何按键，我们的菜单可用）。
- `MUTEKEY=2`：只吞 `MUTE_MASK` 的位（默认方向键/SET/BACK），快门/AE-LOCK/电源照常；我们的菜单照常。
- `MUTE_MASK=0x........`：显式指定要吞的位（`mutemask=` 会打印实际值）。
- `SMPSYNC=0`：回到 navv6 的本地 I-cache 失效（只在怀疑 ICIALLUIS 有问题时用）。
- 日志：`a:\NOVAHOLD.LOG`（沿用 novahold 的名字，旧套件要读）。

## 6. 出处

- 第三方（两条经验的来源）：<https://github.com/FuchaZ/gx9-firmware-lab/issues/1> —— DC-GX9 v1.5 / fw `0x0151`，
  9³ 硬件 3D LUT 与常驻 HUD 的实机报告。
- 我们自己的证据：`out/gx9_dec/03_program.bin`、`reports/swallow-study-2026-12-09.md`、
  `reports/hook-safety-2026-12-09.md`（G2.12/G4.9）、`port/gx9/navv6/README.md`。
- 两条经验的**地址**全部由我们在自己的镜像里复核（§1.2、§2.1）；**行为**结论属于第三方，本项目未上机。
