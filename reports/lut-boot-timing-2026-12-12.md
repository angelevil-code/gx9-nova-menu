# 实时 LUT 为什么要"重新开机 / 等几秒"才出现在取景

> 2026-12-12 · agent `lut-boot-timing` · **只读分析 + 离线仿真，本轮没有上机**
> 分级：**A** = 逐指令/逐字节复算，或脚本可复现；**B** = 由 A 直接推出（含同一台机的真机先例）；
> **C** = 未证，只能给判据。凡"A 级"都带命令或脚本路径，可自己重跑。

---

## 0. 一页纸

| 问题 | 结论 | 级 |
|---|---|---|
| 是不是"相机在开机头 3 秒就把 LUT 配置锁存了，我们 SETTLE=3000 之后写 section 只影响下一次配置"？ | **不是。** `0x0403E990`（apply）每次调用都**现读** section 的 `unit/value/flags/mode`，不缓存、不查 CRC；真机日志里 install 后 8.4 秒 apply 了 **450 次（≈53/s）**。relay 只要在跑，改 section 下一帧就能上屏（除非被 §3.3 的门闸/路径丢弃）。 | **A** |
| 那"第一次开机取景看不出变化"最可能是什么？ | **第一次开机那一趟，LUT 没有被"消费"**，按可能性：<br>① **这一趟载荷没跑到 / 没跑完 install**（最可能；同一天早上 navv28 首次插卡"零日志、不反相"是同机先例）；<br>② 会话走的是 **fixed-image 那条 apply**（LR=`0x0403E07A`），relay 每帧把 section **主动清零**（`apfix` 会涨）；<br>③ **签名门闸**判"没变化"，450 次写全部被丢弃（`lutf=450` 但画面不动）。 | ①**B**<br>②A(机制)/C(现场)<br>③A(机制)/C(现场) |
| 第二次开机"等几秒后出现"是什么？ | 两个可能，§6 用**出现时刻**分开：<br>① **install 的正常时间轴**：`SETTLE=3000` + 记录轮询 + probe + 装钩 + 第一次 apply ⇒ **开机后约 4–6 秒**（A）；<br>② **相机自己的显示初始化消费了上一趟留在 RAM 的 section**（H1b）⇒ 预览一出来就有，**< 2–3 秒**（B/C）。日志的 `held_ms=8406` 是 install 后第 **200** 帧（≈24 fps）写的周期摘要，不是"等待时间"。 | A / B(C) |
| 柯达 look 本身一眼能看出来吗？ | **不能。** 卡上 9³ 表对恒等表的平均偏差 **3.2/255**（Y 最大 2/64≈8/255，色度最大 4/64≈16/255）；反相表是 **47.8/255**。用反相卡校准过眼睛的人，第一次看柯达说"没有变化"很正常。 | **A** |
| 怎么修？ | ① **签名每趟开机变一次**（nonce）→ 强制首帧重传（唯一能从我们这侧打破"固件以为已加载"的办法）；<br>② **section 写入提前到 SETTLE 之前**（新键 `LUTPRE`）→ 让相机自己的显示初始化也能吃到我们的表；<br>③ **日志别打印常量**：现在 `lutflags=/lutmode=` 是编译期常量，必须改成 section 真值 + shadow 真值；<br>④ 下机**先看日志再关机**。 | **B** |

**一句话**：3 秒延迟不是"锁存"，而是"载荷还没装完"；真正会让"日志说 apply 了 450 次、画面却不动"的，是固件侧那道**签名/模式门闸**（本轮用真固件指令在 unicorn 里逐条复现了）。第一次开机与第二次开机的差别，只可能来自"这一趟有没有装上"或"这一趟是否被门/路径丢弃"——下一趟按 §6 的判定树一步就能分开。

---

## 1. 现场事实与已知数

### 1.1 这次真机留下的唯一一行日志（用户提供）

```
verdict=HOOKED rel=0 suppressed=0 frames=200 passed=200 held_ms=8406
keys=0 lutcard=1 lutf=450 apbl=450 lutflags=0x07 lutmode=7 lutstr=4 lutlive=1
```

拆开看（字段定义 `port/gx9/navv31/navanav.c:2904-2936`）：

| 字段 | 值 | 说明 |
|---|---|---|
| `verdict=HOOKED` | — | 安装成功，swap 漏斗 + 两个 LUT 站点都已打上 |
| `frames=200 passed=200` | 200 | AWAY 直通放行了 200 次交换；`suppressed=0` = 一次都没抢屏 |
| `held_ms=8406` | 8.4 s | 从 `t0`（install 前）到写这一行的时间；200 帧 ÷ 8.4 s ≈ **24 fps**，正好是 `LOG_PERIOD_FRAMES=200` 的周期摘要（navv31 新增：直通里每 200 帧在显示回调里重写一次日志，`navanav.c:2261-2266`） |
| `lutf=450 apbl=450` | 450 | relay 进入 450 次、其中 dispatcher 路径写 section **450 次**；`apfix` 没出现在这段引用里（**若 `apfix=0`**，则 450 次全是 dispatcher，没有 fixed-image 调用） |
| `lutflags=0x07 lutmode=7` | — | ⚠ **这是编译期常量**（`navanav.c:2929-2931`：`sb_s(" lutflags=0x"); sb_x2(&s, LUT3D_FLAGS_FULL)`），**不是 section 的实时值**。这张卡的日志无法证明"section 真的被固件读了" |
| `keys=0` | 0 | 整场一个按键都没检测到（用户按过 Fn2）→ 是另一个问题（T317 ②），与本报告无关，但说明 Fn2 那条路径这次根本没跑 |
| `lutcard=1 lutstr=4 lutlive=1` | — | 卡表解析成功、强度 100%、LUT 行是活控件 |

> **这张卡已经无法回溯第一趟**：`log_entry()`/`log_periodic()` 都是**截断写**（`p_file_write` 用 open(mode=1)），第二趟第 200 帧的摘要已经把第一趟的 install 行覆盖了。所以"第一次开机有没有装上"只能下一趟重新做（§6）。

**注意 `lutr=` 与 `apbl=` 是同一个计数器**（`lut3d_relay_writes()`），450 次只证明"relay 写了 section"，**不证明"固件把 section 推给了显示块"**——这中间的闸门见 §3.3 H3。

### 1.2 对照：同一天 navv28 的真机日志（`out/hwlog-2026-12-12-navv28-away-lut.log`）

```
verdict=HOOKED ... when=install ... lutf=1 apbl=1 ... away=1 awaystate=pass awaylut=1 ...
```

这是 **install 行**（写于 install 末尾），`lutf=1` 说明 install 结束时至少已经 apply 过一次——和 navv31 的 450 次是同一条每帧路径。**navv28 的 LUT 相关 11 个源文件与 navv31 逐字节相同**（§3.2），所以"navv28 第一次就反相、navv31 要第二次"不可能由 LUT 代码差异解释。

### 1.3 卡包（桌面 `GX9卡-LUT-柯达2383`）

| 文件 | 值 |
|---|---|
| `GX9LDR.BIN` | 269 936 B（= `out/GX9LDR_NAVV31.BIN`） |
| `NOVAHOLD.CFG` | 486 B；`AWAY=1 LUTHOOK=1 LUTSTR=4 AWAYBOTH=1 AWAYLOG=1` |
| `NOVALUT.BIN` | 2 948 B；serial **0x1773710F**；CRC 自校验通过（`parse_card()` 逐项校验） |

**look 强度（A，本轮用项目自己的 packer 解的卡表）**：

| 表 | 对恒等表的平均偏差（8 bit 折算） | 最大 Y 偏差 | 备注 |
|---|---|---|---|
| **kodak-2383（这次装的）** | **3.24 / 255** | 2/64 ≈ 8/255 | 暖调 + 轻抬黑位，**很轻** |
| teal-orange | 5.92 / 255 | 4/64 | 也偏轻 |
| mono-high-contrast | 53.9 / 255 | 18/64 | 一眼可见 |
| **反相（navv28 上午用的）** | **47.8 / 255** | 63/64 | 整幅负片，不可能看错 |

> 复算命令见 §9.2。**"第一次开机没反相"这句话本身是预期错位**：这张卡装的是柯达表，本来就不该反相；而柯达的可见变化只有反相卡的 1/15。

---

## 2. 时序图（文字版）

代码顺序来自 `port/gx9/navv31/navanav.c` 的 `entry()`；"第一次写 section"和"apply 被调用"的顺序在本轮 unicorn 里用真 BIN + 真卡文件复现（§9.1，`payload_timeline.py`）。

```
t≈0        载荷从卡挂载回调进入 entry()
           payload_verify（GX9S 自检；**唯一一条不写日志的提前返回**——另一条“静默”是日志写盘失败被吞，见 `reports/away-install-bug-2026-12-12.md` §2.2）
           init_mem → ui_init → cfg_load → SAFE/IDGATE 门
           lut3d_init()
             ├─ 读 a:\NOVALUT.BIN、校验 CRC/节点、按 LUTSTR=4 建档
             ├─ 读 a:\NOVAUI.CFG 的强度档（卡上 LUTSTR=4 覆盖）
             └─ capture_orig()：**只读**四个 section 槽的原值（为释放/还原）
           ── 此刻 section 一个字节都没写（仿真实测：首次写发生在最后一步）──

t≈0        dly_tsk(cfg.settle_ms)            SETTLE 默认 3000 ms（navanav.c:364/3339/3834）

t≈3.0 s    rec_load(RO_SCR_LCD) 轮询          每 250 ms 一次，最多 WAIT=10 s；多花的记在 waited=
t≈3.x      probe_run()                        只读：present 率、A/B 差、九个站点
t≈3.x      t0 = p_ticks(); install()          打 swap 漏斗 0x0480A442（第一处固件写）
t≈3.x      LUT 两个站点：0x0403F31E（BL）/ 0x0403F7B6（B.W）→ 跳板 0x03E9F0EC
t≈3.x      lut3d_hook_install()               打站点 + 写跳板 + 逐字节回读
t≈3.x      lut3d_menu_apply(1,1)              ★ **第一次写 section**
                                             仿真：pc=0xa229e2，kind0 0x0738E50C / kind1 0x0739ED6C
                                             flags=7 value=0 mode=7 sig=0f71734c1758334c（=卡 serial）
t≈3.x      （AWAY：不画首帧；st.composed=0；OSD 故意跳过）
t≈3.x+     直通分支每帧：relay 把**同一份** 2916+24 字节重写进 section，再尾调 apply 0x0403E990
           ★ 固件门闸 0x0403E87E 决定这一次要不要真正上传（§3.3 H3）
t≈8.4 s    第 200 次交换：log_periodic() 写卡（navv31 新增；在显示回调里做文件 I/O）
```

**三个可以直接下结论的点**：

1. **在 `lut3d_menu_apply()` 之前，section 没有被写过**（A；仿真里两个 section 的首次写都落在 `pc=0xa229e2`，即 `lut3d_menu_apply` 内）。
2. **最早可能被显示链消费的时刻 = install 完成后的第一次 apply**，也就是开机后约 4–6 秒（3 s SETTLE + 轮询 + probe + 装钩）。在这之前屏幕上不可能有我们的 LUT。
3. 之后的每一次 apply 都重写**同样的字节**（§9.1：200 次 apply 后 section 与 install 时逐字节相同），**我们这侧不存在"晚一点才生效"**；生效与否完全在固件门闸。

---

## 3. 逐条回答任务

### 3.1 任务 1：安装时机 vs 显示管线 —— "3 秒内锁存"不成立（A）

**显示链不是一次性锁存**，三条独立证据：

1. **apply 每次现读 section**（`out/gx9_dec/03_program.bin`、基址 `0x03E80000`，capstone 逐条）：
   ```
   0x0403E990  push {r4,lr}; sub sp,#0x20; mov r4,r0
   0x0403E996  ldr  r0,[r0]        ; unit      ← 从传进来的 section 指针现读
   0x0403E99A  ldrh r0,[r4,#6]     ; value
   0x0403E9A0  ldrb r0,[r4,#4]     ; flags（bit0/1/3）
   0x0403E9CE  bl   0x0403E87E     ; 变化检测 → 上传
   ```
   没有缓存、没有 CRC、没有"影子副本"参与字段判断（影子只用于"变没变"的签名比较）。
2. **真机数据**：本次日志 `lutf=450` / `held_ms=8406`，即 install 后 8.4 秒里 apply 了 450 次（≈53/s）——apply 是**每帧**在跑的，不是开机初始化一次。
3. **同机先例**：12-12 上午 navv28（同一套 LUT 代码、同样 3 秒 SETTLE）在**会话中途**把取景整幅反相，并且 JPEG 也带 look（`reports/navv31-2026-12-12.md` §1）。如果显示链在 3 秒时已经锁存，这次不可能生效。

**所以**：`SETTLE=3000` 只决定"我们什么时候开始写"，不决定"写了有没有用"。它带来的是**时间下限**（4–6 秒），不是**锁存窗口**。

### 3.2 任务 2：navv28 vs navv31 —— LUT 代码逐字节相同，差异不在首帧时序（A）

**11 个 LUT 相关文件 md5 全同**（`port/gx9/navv28` vs `navv31`）：

```
lut_hook.c 7a906a61…  lut_hook.h cd0b814b…  lut3d_lite.c 802d8467…  lut3d_lite.h d2c53858…
lut_cfg.c  cdcca7e0…  lut_cfg.h  36b6a7ec…  lut_str.c    6d406734…  lut_str.h   fc5b383e…
lut_relay.S ebae4fea…  lut9.c c804e3d8…  lut9.h 824c78f8…
```

两版**只差 `navanav.c` 一个文件**（19 个 hunk / 551 行），逐条看新代码对首帧的影响：

| navv31 新增 | 会不会推迟首帧 LUT？ | 依据 |
|---|---|---|
| `AWAYBOTH=1`（两块扫描缓冲都画） | **不会** | 只在 `away_try_menu()` 里，**点按 Fn2 才执行**；本次 `keys=0`，一次都没进 |
| `away_try_menu()` 改成"像素体检只记录不服从" | **不会** | 同上，只在点按路径 |
| `AWAYDB=0` 去抖、按下沿判定 | **不会** | 只在 `away_key_act()`，只在点按路径 |
| `AWAYLOG=1` 周期摘要 + `a:\NAVAWAY.LOG` 信标 | **不会**（但有个小代价） | 摘要写在**第 200 次交换**（≈8.4 s），远在 install 之后；信标由看门狗任务写，不在显示回调；摘要本身在显示回调里做一次 open/write/close（几 ms），每 8.4 s 一次，与首帧无关 |
| `v21_looks_sync()` 现在读 `lut3d_section_mode(1)` | **不会** | 只读，且在 `menu_apply` 之后 |
| AWAY 自动武装 `lut3d_menu_apply(1,1)` | 与 navv28 **同一位置、同一调用** | `navanav.c:3984`；navv28 相同 |

**结论**：navv28 与 navv31 的 LUT 首帧时序**没有可检出的差异**。现场"navv28 第一次就反相、navv31 要第二次"只能由**这一趟的载荷有没有装上/有没有被消费**解释，不能由版本差异解释。

> 顺带说明：`AWAYLOG=1` 在显示回调里写卡是 navv31 唯一新增的 I/O；它不是本次问题的原因，但违反"钩子不得阻塞"的纪律（几 ms 的 FAT 写），建议长期改成"置标志、由看门狗写"。

### 3.3 任务 3：H1 / H2 / H3 三个候选

#### H1：上一次留下的 section 还在 RAM（"GX9 关机不清 RAM"）

**要分两个版本看，结论不同**：

| H1 版本 | 结论 | 理由 |
|---|---|---|
| **H1a "相机在开机前 3 秒把 LUT 配置锁存，我们的写只影响下一次配置"** | **否掉（A）** | §3.1：apply 每帧现读；450 次/8.4 s；navv28 会话中途生效 |
| **H1b "相机自己的显示初始化会消费上一次留在 RAM 里的 section"** | **成立且重要（B）** | apply 的宿主函数 `0x0403F2xx` 是 image 描述符的初始化/更新路径（它先把 `r4+0x14E4` 的 section 指针装进 r0，再 `bl apply`）。软关机不清 RAM（项目真机铁律），所以**第二趟开机时，相机可能在我们的载荷还没装（<3 s）时就已经把上一趟写好的表上传并显示**——这正好解释"关机几秒再开机，等几秒后 look 出现"，且出现得比 install 更早。 |

**H1b 的证据边界**：`0x05ECE76C`（模式表）、`0x06359738`（影子签名）、`0x0738D028/0x0739D888`（section 池）都在**已装载段的最高端之后**——按 `reports/gx9_toc.json` 的段大小算：program `0x03E80000+0x970000`→`0x047F0000`、postboot1→`0x04C30000`、postboot2→`0x05370000`、postboot3/4 各 `0x20000`→`0x053B0000`、postboot5 `0x1C0000`→**`0x05570000`（最高装载端）**；三个记账地址都 ≥`0x05EC…`，**loader 重装这些段不会覆盖它们**（A，地址/大小可复算）。这是"能跨软关机存活"的必要条件（B）。它们是否真的存活、显示块是否真的在开机时消费 section，**只能靠下一次上机的日志/画面判**（C）。

#### H2：section 只在特定 job/路径下被消费，两趟的 job 序列不同

**部分成立**：apply 有**两个**入口，relay 对它们的行为**相反**（A）：

| 入口 | LR | relay 行为 |
|---|---|---|
| dispatcher / live view | `0x0403F322` | **写我们的表**（flags=7/mode=7/729 节点/签名） |
| fixed image（尾跳） | `0x0403E07A` | **把 section 清成 factory**（flags=0/mode=0），D-cache clean，再转 apply |

也就是说，**如果某一趟的取景链走的是 fixed-image 入口，relay 会每帧主动把我们的表清零**——画面永远没有 look，而日志里 `lutf` 照样涨、`apbl` 不涨、`apfix` 涨。引用里 `apbl=450`、`lutf=450`（`apfix` 未出现在这段引用里；若它是 0）说明**这一趟（第二趟）走的是 dispatcher**；第一趟没有日志，无法排除 H2。

**判据**：下一次第一趟的日志里看 `apbl` 与 `apfix` 的比例。`apfix>0` 就是 H2 坐实。

#### H3：签名/CRC 让固件只在"变化"时重传 —— 第一次写时固件还没准备好

**机制成立，而且本轮用真固件指令逐条复现了（A）**；但"第一次写时没准备好"这个说法不对——真正的问题是**"固件以为已经加载过"**。

固件门闸 `0x0403E87E`（apply 在 `0x0403E9CE` 调它）的真实行为（反汇编 + unicorn，见 §9.3）：

```
1. mode（section+8）必须 == 7；否则直接返回，不上传。
2. 每 unit（section+0 的 0/1）有两份"已加载"记账：
     - 模式表 0x05ECE76C[unit]     （本轮勘误：老文档写的 0x06357F08 是另一个函数的表）
     - 影子签名 0x06359738[unit*8]
3. 若 mode ≠ 0 且 mode != 模式表[unit]：把 mode 写进表，然后**跳过"变没变"检查**，强制上传一次。
4. 若 mode == 模式表[unit]：只有 section+0xB70 的 8 字节签名
   ≠ 影子签名 时才 memcpy + 置"已变更"→上传；相等则**直接返回，不上传**。
```

unicorn 里跑真固件指令的结果（`out/lut-boot-timing/gate_sim.log`）：

| 场景 | 结果 |
|---|---|
| 开机后第一帧：模式表=0，签名=影子 | **UPLOAD**（强制，签名不参与） |
| 之后每帧：模式表=7，签名=影子 | **return，不上传** ← **"写了但没生效"的窗口** |
| 安装写了**新** serial（签名≠影子） | **UPLOAD** |
| 软关机后：模式表=7、影子都还在，签名=影子 | **return，不上传** ← 如果显示块被复位而记账没被复位，就是**整场无 LUT、且日志说 apply 了 450 次** |
| `mode=0`（关） | return，不上传 |

**我们的写法为什么逃不出这个窗口**：卡表的 serial 是固定的（`NOVALUT.BIN` 头里的 0x1773710F，强度 4 = 逐字节不变，`lut_str.c:33-37`），relay 每帧写的是**同一个签名**。所以一旦固件的记账是"这张表已加载"，我们再写 450 次、4500 次都一样被丢弃。**这是本轮最有价值的可执行结论**：必须让签名在每趟安装时变一次（§5 F1）。

### 3.4 任务 4：unicorn 复现"安装后立刻 vs 安装后 N 帧"

**脚本**：`out/lut-boot-timing/payload_timeline.py`（真 `navv31.sealed.bin` + 真卡 CFG/NOVALUT）。
**原始输出**：`out/lut-boot-timing/payload_timeline.log`。

```
entry() order: lut3d_init -> dly_tsk(...) -> install -> lut3d_hook_install -> lut3d_menu_apply -> log_entry
first write into the LUT section: sec0 @0x738e518 pc=0xa229e2 ; sec1 @0x739ed78 pc=0xa229e2
kind0/slot0  flags=7 value=0 mode=7 sig=0f71734c1758334c nodes[0:4]=0100000000001000
kind1/slot0  flags=7 value=0 mode=7 sig=0f71734c1758334c nodes[0:4]=0100000000001000
apply #1 via site A (0x0403F31E) -> relay tail-called apply: True | section changed: False
after 200 applies: section byte-identical to the install-time bytes: True
signature 0f71734c1758334c -> serial 0x1773710F (card file serial 0x1773710F)
```

**结论（A）**：

1. **安装后立刻**和**安装后 200 帧**，我们写进 section 的字节**完全一样**——没有"渐变/晚生效"，也没有"写坏的窗口"。
2. 安装后的第一次 apply 就已经把最终表写进去了；**如果固件要上传，第一次 apply 就会上传**。因此"第一次开机看不到、第二次开机看到"不可能由我们的写入时序造成，只能在固件侧（门闸/路径）或"这一趟没装上"。

---

## 4. 最可能的机制（排序 + 证据等级）

### M1（**最可能**，B）：第一次开机那一趟没有把 LUT 装到"被消费"的状态

**为什么排第一**：

- 一旦 relay 在跑，apply 每帧都被调用（A），门闸在"mode≠0 且 mode≠模式表[unit]"时**强制上传一次**（A）——所以正常装上并跑到 install 的会话，**要么第一次 apply 就亮，要么落在下面三种"整场不亮"的状态之一**。要让整场都不亮，只有三种状态：**没装上**、**走 fixed-image 被清零**、**门闸判"已加载"**。
- **同机先例**：12-12 早上 navv28 首次插卡，卡上 **0 字节日志、画面不反相**；报告 `reports/away-install-bug-2026-12-12.md` 的结论就是"载荷没走到 `log_entry`/安装链中途死了"（B）。同一天、同一台机、同一张卡流程，navv31 第一次开机完全可能是同一类。
- `GX9S` 自检失败是**唯一不写日志的静默返回**（`navanav.c:3722-3723`；读到坏/短的 `GX9LDR.BIN` 就 `return 0`，一个字节不写、一个字节不改）。第一次开机读卡偶发短读/坏块，第二次正常——完全符合"重新开机就好"。
- 时间窗也对得上：install 完成在开机后 4–6 秒；如果用户在第一次开机时看的是前几秒，或者那一趟根本没装完，结论就是"没有变化"。

**证据等级**：机制 B（有同机先例 + 代码时间轴）；**归因 C**（没有第一趟的日志，无法直接证明）。

### M2（次可能，A 机制 / C 现场）：签名门闸把 450 次写入全部丢弃

如果第一趟其实装上了、`lutf>0`，那么画面不动的唯一解释就是门闸：模式表=7 且签名=影子（§3.3 H3）。**这需要三个 RAM 记账（模式表、影子、section）在软关机后都还在，而显示块的 LUT 被复位**——软关机不清 RAM 是项目铁律（B），但"显示块被复位"没有直接证据（C）。

**为什么值得排在第二**：它是**唯一能让"日志健康、画面不动"成立的机制**，而且指令级可复现（A）。第二趟能亮，只需要开机时显示初始化把模式表写成 ≠7（强制上传一次）——这也解释"为什么有时重开就好、有时要开两次"。

### M3（并列，A 机制 / C 现场）：这一趟走了 fixed-image 入口，relay 每帧清零

看第一趟日志的 `apfix=` 即可排除/坐实。

### M4（放大器，A）：柯达 look 太轻

即使一切正常，柯达 2383 对恒等表的平均偏差也只有 **3.2/255**（反相是 47.8/255）。"第一次开机没反相"这句话本身就是预期错位——**这张卡本来就不该反相**。人眼在 3 英寸屏、室内光下，很容易把它当成"没变化"。

---

## 5. 修复方向

> 纪律：**一张卡只改一个变量**。下面每条都建议先用新的 CFG 键做成实验卡，离线验证后再改默认。

### F1（根修，建议优先做）：签名每趟开机变一次，强制首帧重传

**做什么**：`lut3d_init()` 解析完卡表后，**读一次固件影子 `0x06359738[unit*8]` 的 8 字节**，把 `g_lut3d_serial[1]` 的低 24 bit 调成"与影子在比较位上一定不同"的值（影子等于本表签名时翻转 bit0；读不到/地址异常时退化为异或 1）。保留：

- byte 3 = `'L'`（不参与比较，但保持格式）
- `u16@4 = 0x5800 | (serial>>24)`（高 8 bit 是固件比较位之一，**不能乱改**）
- `u16@6 = "3L"`（比较位，**不能动**）
- 只有 bytes 0..2（serial 低 24 bit）可以安全变化。

**为什么有效**：门闸的比较只看 bytes 0..2 + u16@4 + u16@6；签名一变，`0x0423C628` 返回 1 → `r6=1` → 上传。**先读影子再定 nonce**，所以不依赖"每趟 nonce 一定不同"这种概率假设：只要影子还是上一趟的值，新签名就必然与它不同 ⇒ 即使模式表=7，**第一次 apply 也一定重传**。`0x06359738` 是固定 RAM 地址（4 对齐、在 `0x04000000..0x40000000` 窗口内），载荷读它和读 section/键字同类，安全。

**风险与边界**：

- 签名在固件里只是"变没变"的 token（`reports/lut-audit-2026-12-09.md`、`reports/firmware-map-2026-12-09.md` §6.3），navv32/33 的槽模式已经用"内容哈希"当签名，说明换签名是设计内行为；
- 菜单/日志里展示的 serial 会带上 nonce，`lut3d_sig_serial()` 解码不受影响；
- identity 表（sel=0）建议保持固定 `"NVL1"`，只对卡表加 nonce；
- 与"强度档 0..3"的 serial 编码（0x4D+rung）可以叠加：`(0x4D+rung)<<24` 不动，只动低 24 bit。

### F2：把 section 写入提前到 `dly_tsk(SETTLE)` 之前（新键 `LUTPRE=1` 先做实验）

**做什么**：在 `lut3d_init()` + 强度设置之后、`dly_tsk(cfg.settle_ms)` 之前，对 `cfg.away && cfg.luthook && !cfg.lutprobe && lut3d_card_ok()` 的卡调用一次 `lut3d_menu_apply(1,1)`；`lut3d_hook_install()` 之后那次保留（幂等）。

**为什么有效**：

- 如果相机自己的显示初始化（H1b）在 3 秒内就会调用 apply，那么它读到的已经是我们的表（mode=7），且此时模式表大概率是 0 → **强制上传**，LUT 从第一帧起就在；
- 即使 H1b 不成立，也把"可见"的时间从 4–6 秒提前到 3 秒左右。

**风险**：如果之后 `install()`/`pix_guard()` 拒绝，section 已经写了，需要在这两条拒绝路径上调用 `restore_sections()`（现在只有 `nova_release_run()` 会还原）；否则违背"拒绝即零写"的纪律。用 `LUTPRE=1` 做实验卡可以先不动默认路径。

### F3：日志可观测性（不改行为，先做）

现在的日志**无法回答"section 到底被消费了没有"**：

| 现状 | 建议 |
|---|---|
| `lutflags=/lutmode=` 是编译期常量 | 改成 `peek32(section)` 的**真值** |
| 没有签名/影子 | 加 `lutsig=0x… lutshadow=0x…`（`unit` 也打印） |
| 没有 apply 路径归属 | 已有 `apbl=`（dispatcher）和 `apfix=`（fixed-image），保留并加 `first_lr=`（第一次 apply 的 LR） |
| 不知道 install 的绝对时刻 | 加 `t_install_ms=p_ticks()-t_boot`、`settle=`、`waited=`（已有） |
| 第一趟静默失败无痕迹 | 在 `init_mem()`/`cfg_load()` 之后、**任何门和安装之前**先写一行 boot beacon（或复用 `a:\NAVAWAY.LOG`），证明"这一趟载荷跑到了"；`GX9S` 自检失败那种更早的静默返回只能靠 loader stub 的 canary，另开一项 |

**最小实现**：在 `log_entry()` 里把上面 4 个真值字段打印出来（不改变任何行为），下一趟一行日志就能分辨 M1/M2/M3。

### F4：给用户一个"载荷在跑"的一眼判据

卡上已有 `AWAYDOT=1`（右上角 2×2 品红标记，每帧画一次，`navv31` 既有功能，不需要改代码）。做一张 `AWAYDOT=1` 的对照卡：

- **有品红点但没 look** ⇒ 载荷在跑、LUT 被门闸/路径丢弃（M2/M3）；
- **连点都没有** ⇒ 载荷没装上（M1）；
- 点有了、look 也有了 ⇒ 正常。

### F5：如果 M3 坐实（fixed-image 清零）

在 relay 里对 fixed-image 路径**只记录、不清零**（或只在 `g_lut3d_frames` 低于阈值时清零），并加一条日志说明"这一帧是 fixed-image 路径"。这是行为改变，必须先用一张卡验证"不清零是否会影响固定图/回放"。

---

## 6. 用户下次上机怎么一眼确认（按顺序做，10 分钟）

**准备**：用桌面已做好的 `GX9卡-navv31-反相`（同一张 navv31 卡，只把 `NOVALUT.BIN` 换成反相表；反相不可能看错）。

### 步骤

1. **插卡 → 开机 → 什么都别按，等 20 秒**，盯住取景。
2. 看 look 出现的**时刻**：
   - **< 2 秒就整幅反相** ⇒ 相机自己的显示初始化消费了上一趟留下的 section（**H1b 成立**，LUT 在载荷装之前就亮了）。
   - **4–6 秒后反相** ⇒ 正常的 install 时间轴（M1 那一趟没问题，问题只在第一次）。
   - **20 秒都不反相** ⇒ 这一趟真的没消费，进第 3 步。
3. **按电源开关关机（不要热拔卡！）**，再取卡读 `a:\NOVAHOLD.LOG`。`EXITWATCH` 默认开（`navanav.c:3410`），热拔卡会触发"卡消失"释放路径，把 section 还回去、日志也会被改写——**那就把下一趟要比较的状态破坏了**。`when=install` 是安装行、`when=final` 是第 200 帧的周期摘要（同一个格式，字段一样）；两者的判读完全相同：

| 日志现象 | 结论 | 下一步 |
|---|---|---|
| **没有日志 / 只有旧日志** | 载荷没跑到 install（M1，自检失败或安装链中途死） | 记下卡上 `GX9LDR.BIN` 的 sha256；换一张卡重试；若复现，查卡/读卡 |
| `verdict=REFUSE why=0x…` | 被闸门拒绝（SAFE/IDGATE/记录超时/install 失败） | 按 `why` 查报告 |
| `lutf=0`（或很小） | apply 没被调用 / 只被调了几次 | 看 `apfix=` |
| `lutf>0`、`apfix>0`、`apbl≈0` | 走的是 fixed-image 路径，relay 每帧清零（M3） | 记下 `lutlrn=`（LUTPROBE 卡才打印） |
| `lutf>0`、`apfix=0`、`apbl>0`，画面仍不反相 | **签名门闸丢弃**（M2）——`lutflags/lutmode` 是常量，别信它们 | 等修复（F1），或同会话里进菜单切一次 LUT 强度（见第 5 步） |
| `lutf>0` 且画面反相 | 一切正常；第一次看不到只是没等到/没看出来 | 回柯达卡 |

4. **关机 → 重开一次**，重复第 2–3 步，比较两趟的 `waited=`、`lutf=`、`apfix=`。第一趟坏、第二趟好 = M1/M2 的分界就在这两个字段里。
5. **同会话内做一次"强制变化"**（不需要改卡）：进菜单 → Looks 页 → 把 **LUT strength** 从 100% 切到 0% 再切回 100%。
   - 强度 0..3 会改变 serial 高字节（`lut_str.c`），**签名一定变** → 固件必须重传；
   - **画面跟着变** ⇒ 门闸/路径都通，之前的"没变化"是**没等到或看不出来**（M4）；
   - **画面完全不变** ⇒ 写路径本身没被消费（M2/M3），这是最硬的现场证据。
6. 回到 `GX9卡-LUT-柯达2383`：正常应该"4–6 秒后出现轻微暖调"。**不要拿它跟反相卡比"有没有变化"**——两者强度差 15 倍（§1.3）。

### 一句话版

插反相卡 → 等 20 秒 → 看画面 → **按电源开关关机**（别热拔卡）→ 取卡看日志（`when=install` 或 `final` 都行）。画面不反就把 `lutf/apfix/verdict` 三个字段抄下来，这三个数就能把 M1/M2/M3 分开。

---

## 7. 给 lead 的优先级建议

1. **先做 F3（日志真值）**：零行为变化，下一趟就能定位，不必再猜。
2. **F1（签名 nonce）**：唯一能从我们这侧打破"固件以为已加载"的修法，改动小（`lut_hook.c` 里 serial 生成 + 一处异或），建议先做成 `LUTNONCE=1` 实验卡。
3. **F2（LUTPRE=1）**：如果 H1b 成立，这是让"第一帧就有 look"的唯一办法；与 F1 独立，可分开验证。
4. **F4（AWAYDOT 对照卡）**：给用户的一眼判据，零代码。
5. 不要把 `SETTLE=3000` 当成根因去调小：它只影响 install 时刻，调小反而可能在显示记录就绪前触发 `rec_load` 轮询（`waited` 涨），并不会让 LUT 更早上屏——**除非同时把 section 写入提前（F2）**。

---

## 8. 未证清单（真机才能回答）

| # | 未证 | 怎么证 | 影响 |
|---|---|---|---|
| 1 | 第一次开机那一趟到底有没有跑到 install | 第一趟后**先别关机**，读 `NOVAHOLD.LOG`（install 行或 final 摘要都行） | M1 vs M2/M3 |
| 2 | 软关机后 `0x05ECE76C`（模式表）和 `0x06359738`（影子）是否保留 | 两趟日志的 `apbl/apfix` + 同会话切强度（F3 的 `lutshadow=`） | H3 是否成立 |
| 3 | 显示块在开机时是否消费上一趟的 section（H1b） | 反相卡开机后 look 出现时刻（<2 s = 是） | F2 的价值 |
| 4 | 相机自己的显示初始化在 3 秒内是否已经调用过 apply | 第一趟日志 `lutf` 在 install 行是否已经 >0 | H1b 的直接证据 |
| 5 | 柯达 look 在真机屏上的可见度 | 同会话切强度 0/100% | M4 的权重 |
| 6 | fixed-image 路径在取景里出现的条件 | `apfix=` 与 `apbl=` 的比例；`LUTPROBE=1` 卡的 `lutlrn=` | M3 |

---

## 9. 附录：复现与地址

### 9.1 `out/lut-boot-timing/payload_timeline.py`（A）

用项目自己的 `navv31_harness` 在 unicorn 里跑**真 BIN + 真卡文件**，记录 `entry()` 的调用顺序、section 首次写的 PC、install 后的 section 内容，以及"安装后 0 帧 vs 200 帧"的字节比较。输出见 `out/lut-boot-timing/payload_timeline.log`。

> 说明：这台机器把 `dly_tsk` 当空操作（仿真不等真实时间），所以日志里 `dly_tsk(0)` 的**参数没有意义**，有意义的是它在 `lut3d_init` 与 `install` 之间的**位置**。墙钟时间按源码的 `SETTLE=3000/WAIT=10000/POLL=250` 推。

```bash
cd D:/deepseek-harness/default-workspace/nova-gx9
python out/lut-boot-timing/payload_timeline.py
```

### 9.2 look 强度复算（A）

```bash
python - <<'EOF'
import sys; sys.path.insert(0,'tools')
import importlib.util, numpy as np
spec=importlib.util.spec_from_file_location('c2n','tools/cube2novalut.py')
m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
def dev(p):
    d=open(p,'rb').read(); nodes=m.unpack(d[32:32+2916])
    iy=np.array([n[0] for n in nodes]); icb=np.array([n[1] for n in nodes]); icr=np.array([n[2] for n in nodes])
    Y=np.array([n[3] for n in nodes]); Cb=np.array([n[4] for n in nodes]); Cr=np.array([n[5] for n in nodes])
    dY=np.abs(Y-np.minimum(8*iy,63)); dCb=np.abs(Cb-np.minimum(8*icb,63)); dCr=np.abs(Cr-np.minimum(8*icr,63))
    print(p, 'Y/Cb/Cr mean dev =', round(dY.mean(),2), round(dCb.mean(),2), round(dCr.mean(),2),
          '-> 8bit approx', round((dY.mean()+dCb.mean()+dCr.mean())/3*255/63,2))
dev('out/luts/kodak-2383/NOVALUT.BIN'); dev('out/lut-jpeg-test/NOVALUT.BIN')
EOF
```

结果：kodak **3.24/255**；反相 **47.8/255**；mono-high-contrast 53.9/255。

### 9.3 `out/lut-boot-timing/gate_sim.py`（A）

用 `out/gx9_dec/03_program.bin`（运行时基址 `0x03E80000`）在 unicorn 里**直接执行真固件的门闸函数 `0x0403E87E`**，观察它是否走到上传描述符 `0x0403E828`。输出见 `out/lut-boot-timing/gate_sim.log`。

```bash
python out/lut-boot-timing/gate_sim.py
```

**本轮对老文档的一处勘误（A）**：门闸用的每-unit 模式表是 **`0x05ECE76C`**（`0x0403E8BE ldr r2,[pc,#0x3dc]` → 字面量 `0x0403EC9C = 0x05ECE76C`），
不是 `reports/firmware-map-2026-12-09.md:933` 写的 `0x06357F08`——后者是 `0x0403EE68` 分发器用的**另一张** 8 槽表（`reports/firmware-map-2026-12-09.md:891/1111`）。

### 9.4 地址与字段速查

| 项 | 值 | 来源 |
|---|---|---|
| apply | `0x0403E990`（Thumb） | 反汇编 |
| 门闸 | `0x0403E87E`，上传描述符 `0x0403E828`，返回 `0x0403E98C/0x0403E98A` | 反汇编 |
| 签名比较 | `0x0423C628`：byte0..2 + u16@4 + u16@6，任一不同返回 1 | 反汇编 |
| 模式表（每 unit） | **`0x05ECE76C`**（+unit*4） | 本轮勘误，A |
| 影子签名（每 unit） | `0x06359738`（+unit*8） | 反汇编 |
| dispatcher 入口 | `0x0403F31E` `bl apply`，LR=`0x0403F322` | 反汇编 |
| fixed-image 入口 | `0x0403F7B6` `b.w apply`，LR=`0x0403E07A` | 反汇编 |
| section 槽（kind0/1 slot0） | `0x0738E50C` / `0x0739ED6C`（= `0x0738D028`/`0x0739D888` + `0x14E4`） | 反汇编 + 仿真 |
| section 布局 | `+0` unit(u32)、`+4` flags、`+6` value、`+8` mode、`+0xC` 729×4B 节点、`+0xB70` 8B 签名 | `lut3d_lite.h` |
| 跳板 | `0x03E9F0EC`（relay 在 `lut_relay.S`） | 源码 |
| 卡表 serial | `0x1773710F`（签名 bytes `0f 71 73 4c 17 58 33 4c`） | 仿真 + 卡文件 |
| `SETTLE` 默认 | 3000 ms；`WAIT` 默认 10000 ms；`POLL` 250 ms；`LOG_PERIOD_FRAMES` 200 | `navanav.c:364/385/386/369` |
| 日志常量（**不可信**） | `lutflags=0x07`/`lutmode=7` 是编译期 `LUT3D_FLAGS_FULL`/`LUT3D_MODE_CUSTOM` | `navanav.c:2929-2931` |

### 9.5 本轮用到的工具与产物

| 产物 | 说明 |
|---|---|
| `out/lut-boot-timing/payload_timeline.py` / `.log` | navv31 时序 + section 稳定性（unicorn，真 BIN/真卡） |
| `out/lut-boot-timing/gate_sim.py` / `.log` | 真固件门闸指令级仿真（unicorn，真固件段） |
| 本报告 | `reports/lut-boot-timing-2026-12-12.md` |

**只读声明**：本轮没有修改 `port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、`kit/` 或任何卡包；`port/gx9/navv31/__pycache__` 下多出的 `navv31_harness.cpython-314.pyc` 是导入缓存，不是源码修改。
