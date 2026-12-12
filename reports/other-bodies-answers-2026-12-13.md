# 别家相机破解项目里"我们这五个坑"的成熟解法

> 2026-12-13 · 角色 `research-otherbodies2` · 项目 NOVA-GX9（Panasonic DC-GX9）
>
> **性质：只读研究。** 本文没有改 `port/gx9/**`、`repo/**`、`_todo.json`、`CURRENT.md`、卡包一个字节。
> 新增文件只有本报告 + `out/otherbodies/**`（外部源码/文档/页面快照，供复核）。
>
> **证据级别**（沿用项目约定）：**A** = 我直接读到的源码/文档原文（可指到 `文件:行`）；**B** = 由原文机械推导；
> **C** = 推断，必须上机验证；**未取到** = 我尝试过但没拿到原文，不编。
>
> **引用源说明（重要）**：
> - CHDK 官方源码在 Assembla SVN，本机到 `chdk.fandom.com` 直连超时（见 §7 抓取记录）。本文 CHDK 代码引用自 GitHub 上的 CHDK 现代分支镜像
>   [`chasedson/chdk-film`](https://github.com/chasedson/chdk-film)（`main`，9,561 文件，含 `core/kbd_process.c`、`core/kbd_common.c`、
>   `loader/<163 个机型>/`、`platform/*/platform_kbd.h`，布局与现代 CHDK 主干一致）。**结论只用到未被该分支改动的基础机制**，
>   但我没有逐文件比对它和官方 trunk 的差异 —— 引用时请注意这一点。
> - ML 引用自 [`reticulatedpines/magiclantern_simplified`](https://github.com/reticulatedpines/magiclantern_simplified) `dev`。
> - Luminol（松下 S5，跟我们是同门）引用自 [`LumiMod/Luminol`](https://github.com/LumiMod/Luminol) `main`（2026-12-10 有提交）。
>
> **许可一览（只学思路，代码要标许可）**：CHDK = **GPLv2**（`COPYING`）｜ML = **GPLv2**（源文件头 "version 2 or later"）｜
> Luminol = **MIT**（`LICENSE`，Copyright (c) 2026 LumiMod）。GPL 项目的代码**不能**粘进我们不分发的 payload；MIT 的可以借实现细节。

---

## 0. 一页纸

| # | 我们的坑 | 别家的答案（一句话） | 可迁移性 |
|---|---|---|---|
| 1 | 插卡后第一次开机不加载（第二次好） | CHDK/ML **根本不"在挂载事件里读卡"**：Canon 引导器按**裸扇区**读卡上引导块 → 装载器先跑；文件系统访问一律发生在 FS 就绪之后。**Luminol（松下 S5）把触发点从"挂载"改成"第一个按键/软键事件"，并带双盘符 + CRC + 失败计数安全模式**——这是我们能直接照抄的那一条 | **能（改触发点 + 幂等重试）** |
| 2 | 按键被相机 UI 抢走 / 单击丢 | 三家都不动"去抖锁存字"，都接**消费者**：CHDK 把固件读键函数包起来、用 `KEYS_MASK*` **改写固件要读的 `physw_status[]`**（alt 模式整片遮蔽）；ML **接管 `gui_main_task` 事件循环**，`return 0` 就把事件吞掉；Luminol 挂在 **4 个原生分发表 + 轮询闸门**上，按 bit 消费"匹配到的边沿"、其余透传 | **能（改落点，别改生产者状态字）** |
| 3 | 对焦框等 OSD 压在自制菜单上 | CHDK 不抢平面：**guard 像素 + 双 buffer 校验 + ~80 ms 重绘**（被相机擦掉就重画）；ML 在 DIGIC6+ **向硬件合成器申请自己的图层**，老机型才"借 Canon 对话框 + 关前缓冲"；Luminol 干脆**做进相机自己的 UI 页面**（960×640 全屏黑 + 遮罩） | **部分能（guard 重绘最便宜；独立图层看 GX9 显示栈）** |
| 4 | 自制菜单能挂多久（我们 60 s） | **60 s 是我们自己的 `HOLD=60000`**，不是相机的。三家都没有"自定义超时"：CHDK 靠 **`_LockMainPower()`** 压下相机省电策略；ML 在**显示被关**时关菜单，并用 `CONFIG_MENU_TIMEOUT_FIX` **每 2 s 重设一次 GUI 模式**把底层对话框"顶住"；Luminol 随相机 UI 生命周期，在 `eglTerminate` 钩子里干净关 | **能（防/顶/收三条路，见 §4）** |
| 5 | 卡文件系统/启动标志（exFAT `Full Repair Needed`、挂载卡死） | **exFAT 的 VBR 校验和**是硬约束：ML 改引导块后必须**重算 sector 11（并同步备份 VBR sector 12）**，跳过 byte 106/107/112；松下 FAT32 解析器对非 8.3 文件名直接返 `0xA402`；**松下官方：PC 上格式化过的卡必须回相机里再格式化一次**，格不了就换卡 | **能（机制 + 官方口径 + 处理流程）** |

**最值钱的三条（可直接立项）**：
1. **把装载触发点从"卡挂载事件"换成"开机后第一个按键/软键事件"**（Luminol 同款 + 我们自己的热插证据）——不需要改 flash、不需要用户拔插卡。
2. **给菜单加 ≤2 s 的"模式 keep-alive"**（ML 的 `CONFIG_MENU_TIMEOUT_FIX` 思路），并把 60 s 上限从 CFG 里拿掉。
3. **卡卫生写进安装指南第一步**：机内格式化 + 8.3 文件名 + PC 侧不做写入；判"卡坏"前先做只读备份与文件系统检查。

---

## 1. 开机从卡加载：CHDK / ML / Luminol 的机制，与"我们第一次失败"的解法

### 1.1 CHDK：引导器按裸扇区读 `DISKBOOT.BIN`，装载器在固件之前跑

CHDK 的"可引导 SD 卡"不是"挂载后读文件"，而是**Canon 引导器在文件系统挂载之前、按裸扇区把卡上引导块读进内存并跳过去执行**。卡上 `DISKBOOT.BIN` 就是这段代码，编译自 `loader/<机型>/entry.S + main.c`：

```asm
/* loader/g7x2/entry.S —— 引导器跳进来的入口，先立栈再进 my_restart */
    LDR     SP, =0x2000
    B       my_restart
```

`my_restart()`（`loader/g7x2/main.c`）做的事，顺序很清楚：

1. `check_compat()` —— 版本/机型校验（下节详述）；
2. `core_copy(blob_chdk_core → MEMISOSTART)` —— 把 CHDK 核心拷到安全地址；
3. 点灯（不同 DIGIC 用不同 GPIO 写法，`check_compat.c` 里的 `set_led()`）；
4. 调固件自己的 cache 例程，然后 `bx r0` 继续走固件启动流程。

- 源码：[`loader/g7x2/main.c`](https://github.com/chasedson/chdk-film/blob/main/loader/g7x2/main.c)、[`loader/g7x2/entry.S`](https://github.com/chasedson/chdk-film/blob/main/loader/g7x2/entry.S)（A）
- 结论：**CHDK 的"第一个读到卡"发生在 FS 之前、且只读引导区，完全不依赖 FAT 驱动是否就绪。**（A）

**失败时它怎么办：不重试，而是"明确地失败"。**

```c
/* loader/generic/check_compat.c —— 版本串比对，不匹配就 blink() 死循环点灯 */
void check_compat(void) {
    cam_pid = check_pid();                 /* P-ID 不匹配 → blink(cam_pid) */
    for (i=0; i<num_ver_sigs; i++)
        if (ver_cmp(ver_sigs[i].str, ver_sigs[i].fw_str)) return;
    blink(cam_pid);                        /* while(1) 闪 LED，等人拔电池 */
}
```

这点很关键：**CHDK 的设计是"错版本 → 闪烁挂起"（可诊断的失败），不是"静默继续"**。我们的载荷在 `navanav.c:3722-3723` 是"一个字节不写、静默返回"——两种哲学正好相反（见 §1.4）。

**卡侧引导标志：CHDK 让"相机固件自己写"，不自己拼扇区。**

```c
/* platform/generic/wrappers.c:165-176 */
void mark_filesystem_bootable()
{
#ifdef CAM_DRYOS_2_3_R47
    /* 2011 年后的 DryOS 没有 UpdateMBROnFlash，改成写 BOOTDISK/SCRIPT 签名的专用函数，
       且由固件自己处理 FAT32 卡上签名的正确偏移 */
    _MakeSDCardBootable(0);
#else
    _UpdateMBROnFlash(0, 0x40, "BOOTDISK");
#endif
}
```

`core/gui.c:798` 里就是 CHDK 菜单"把这张卡做成可引导"的那一下。**这就是"bootflag 类似物"最成熟的形态：调用相机自己的官方 API 去落标志，而不是我们手写 boot sector。**（A）

对我们最重要的两条事实：
- CHDK 官方 FAQ 说 "CHDK doesn't make any actual changes to your camera"（`doc/3_faq.txt` Q3）——**卡侧标志 + 卡上文件就是全部开关**，相机零持久改动。这正是我们已经采用的"拔卡即恢复"语义。（A）
- 卡侧标志的具体形态（`BOOTDISK` 写在 MBR/引导块、双分区布局中小 FAT16 放 `DISKBOOT.BIN`）在 CHDK wiki 的 [Prepare your SD card](https://chdk.fandom.com/wiki/Prepare_your_SD_card) / [Bootable SD card](https://chdk.fandom.com/wiki/Bootable_SD_card) 里；**本机到 fandom 直连超时，我没有拿到全文**，只从搜索摘要看到"在第一个分区引导块偏移 0x40 写入 `BOOTDISK`"与双分区要求——**这条按"未取到原文"处理，不当论据用**；源码侧的 `_UpdateMBROnFlash(0, 0x40, "BOOTDISK")` 才是 A 级证据。

### 1.2 Magic Lantern：相机侧 ROM bootflag + 卡侧 magic bytes，三种结局写死在设计里

ML 的开发文档把启动讲得比任何二手资料都清楚（`developer_guide/03_00_architecture.md`，A）：

> DryOS has functionality, disabled by default, to load and run code from a file named `autoexec.bin`.

1. **相机侧**：ROM/flash 里有一个 boot flag，默认关。开启方式是用官方"固件升级"流程跑一个 **FIR**，FIR 里只做"翻转 boot flag"这一件事——"This is the only direct persistent change we make."
2. **卡侧**：卡必须是 "boot disk"，即引导扇区里有几个 magic bytes（`contrib/make-bootable`，现由 `src/bootflags.c` 写：`EOS_DEVELOP` + `BOOTDISK`）。
3. **三种结局**（原文）：
   - 找不到 boot disk → **正常启动**（fail-open）；
   - 找到 boot disk 但没有 `autoexec.bin` → **相机挂起，故意如此**（"This is deliberate error handling… the camera will hang"）；
   - 找到 boot disk 且有 `autoexec.bin` → 拷到 `0x800000` 执行。

**对我们的意义**：
- ML 的"bootflag"是**相机侧持久位**，我们没有等价物，也不该去造（我们已改闪存 189 B，回不到零改动）。
- 但 ML 的**失败哲学**值得抄：**"卡在、载荷不在"要么 fail-open（CHDK：不加载就走原厂），要么明确挂起（ML：让你立刻发现）——绝不"静默当成功"**。
- ML 的 `autoexec.bin` 是**相机自己的引导器**在启动早期从卡根目录读走的（文档原话："If a boot disk is found, and autoexec.bin exists on the root of the filesystem, the contents are copied to address 0x800000"）——
  也就是说，**Canon 的引导器自己就有读 FAT 的能力**，不需要我们这种"挂载后再读"的钩子。这一点我们无法复制（我们是后挂钩子），但它解释了为什么两家都没有"首次挂载失败"这个问题。（A）

### 1.3 Luminol（松下 S5，同门最强参考）：**触发点不是挂载，是按键**

这是本次调研里跟我们处境最像、且解法最直接可抄的项目。它的 Stage-1 装载器（`loader/s5_devkit_loader.c`）文件头自己写了设计哲学：

```c
/* Ultra-Minimal Stage-1 Bootstrap Loader ...
 *   - ONLY wakes up on first physical button (0x06642F5C) or soft key (0x064759C6),
 *     verifies & loads A:\S5_DEVKIT.BIN (fallback B:\S5_DEVKIT.BIN), ...
 *   - Includes warm-reboot boot-loop breaker (0x07202000) & SD hot-insert retry. */
```

具体机制（全部 A 级，行号可查）：

| 机制 | 做法 | 位置 |
|---|---|---|
| **触发点** | 物理键闸门 `ldr_phys_key_boot()` / 软键分发 `ldr_soft_key_boot()`，**处理完透传给原厂**（`s5_fw_key_dispatch(ev)` / `return s5_fw_phys_key_gate()`） | `loader/s5_devkit_loader.c:257-270` |
| **幂等** | `env->loaded \|\| env->safe_mode` 直接返回；再叠一把原子锁 `__sync_lock_test_and_set` | `:130-141` |
| **双盘符** | `DEVKIT_PATHS[2] = { "A:\\S5_DK.BIN", "B:\\S5_DK.BIN" }`，A 失败继续试 B | `:18`, `:158-171` |
| **加载前校验** | magic / ABI 版本 / 载入地址 / payload 尺寸上限 / bss 尺寸 / 入口地址范围/对齐，**任一不过 → 记 `last_err` 继续**，不挂死 | `:180-196` |
| **读完整校验** | 分块 DMA 读 + **CRC32** 比对；读短了记 `S5_LOAD_ERR_IO`、CRC 错记 `S5_LOAD_ERR_BAD_CRC` | `:198-232` |
| **启动环断路器** | 固定 RAM 结构 `S5BootGuard`（`0x07202000`）记 `consecutive_fail`/`total_boots`/`last_crc32`；连续失败 ≥ `S5_BOOT_GUARD_MAX_FAILS` → **进 `safe_mode` 拒载**，相机保持原厂 | `:144-152`, `:227-232` |
| **8.3 硬约束** | 注释明写：松下 FAT32 解析器 `0x06678908` 对非 8.3 路径**返回 `0xA402`** | `:16-17` |

**这就是"第一次开机失败"的成熟解法**：把"读卡"从**挂载回调**（FS 可能还没登记卷）挪到**开机后第一个按键事件**（此时 FS 服务必然已初始化），并且**每次按键都可以重试**，天然绕开"只给一次机会"。

### 1.4 我们"第一次失败"的可能解法（按性价比排序）

**先对齐事实**（我们自己的报告，A 级）：
- 载荷钩子挂在**卡挂载事件**（`0x0407D030`，每次挂载回调一次）→ 回调里立刻 `fs_open("a:\GX9LDR.BIN")`（`reports/hotinsert-verify-2026-12-12.md` §0、`reports/coldboot-stub-2026-12-12.md` §4）。
- **热插必成**（12-07 canary 起就是标准流程）：因为热插时挂载事件发生在"相机已起完、FS 服务已初始化"之后。
- 冷启动失败、第二次开机成功 → 与"挂载事件抢在 FS 就绪前"完全同型（`[D]`）。

**解法清单**（全部零 flash 改动）：

| 优先级 | 解法 | 依据 | 成本/风险 | 判据 |
|---:|---|---|---|---|
| **P0** | **加第二个触发点：开机后第一个按键事件（或 UI 首个心跳）里再试一次装载**，挂载回调只负责"置待载标志" | Luminol 就是这么做的（`loader/s5_devkit_loader.c:257-270`） | 我们已有帧尾钩子，按键事件到来时 FS 必然就绪；**不需要用户拔插卡** | 冷启动（卡在位）+ 按任意键 → 卡上出现本次日志 |
| **P1** | **装载幂等 + 有界重试计数**（`tries` 现在是"进钩子次数"，不是"成功次数"）：改成 `loaded` 标志 + `fail_count`，失败不覆盖、成功后不再试 | Luminol 的 `env->loaded`/`probe_attempts`/CRC 校验表（同上） | 纯 payload 内部状态，不动 flash；我们已有 `loader_status`（`0x03E9F100`，32 B）可放 | 连续 3 次冷启动：要么第一次成，要么第一次失败第二次（同一趟内）成，日志可分辨 |
| **P2** | **双路径回退**：`a:\GX9LDR.BIN` 失败 → 试第二个名字（如 8.3 短名备用件） | Luminol A:/B: 双盘符（`:18`） | 卡上多一个文件；注意 8.3 | 人为改坏主文件 → 备用件仍能载入 |
| **P3** | **失败要"可诊断"，不要静默**：status 里写 `last_err`（NOT_FOUND / SHORT_READ / BAD_CRC），并在屏幕上留一个可读标记 | ML 的"故意挂起"、CHDK 的 `blink()` 都在解决"用户不知道为什么没生效" | 我们现在的 `navanav.c:3722-3723` 是静默返回，用户只看到"没效果" | 拔掉卡上文件 → status 明确记 NOT_FOUND，而不是 0 字节日志 |
| **不建议** | 在挂载回调里原地加重试循环（20×100 ms） | `reports/coldboot-stub-2026-12-12.md` §1.4：**要 18–22 B，而槽位只剩 0 B**，且越过 `+0x098` 会被载荷拒装 | —— | —— |
| **不建议** | 自写 boot sector / 造"我们的 bootflag" | ML 的卡侧 magic 必须配 **相机侧 ROM flag**；CHDK 的卡侧标志是**调固件 API** 写的。我们没有这两样，手写扇区只会把卡写成"文件系统损坏"（见 §5） | 高 | —— |

**一句话**：CHDK 的机制**一句话**是——"相机引导器在文件系统挂载之前，按裸扇区从卡的引导块读走 `DISKBOOT.BIN` 并跳执行；卡只要被（固件自己的 API）标成 boot disk 就行，相机零持久改动"。
**而我们的"第一次失败"不需要复制它的引导方式，只需要复制 Luminol 的"触发点 + 幂等 + 校验 + 安全模式"。**

### 1.5 Sony / 富士：同样是"不靠我们的钩子时机"

| 项目 | 做法（与"从卡加载"相关） | 对我们的意义 | 来源 |
|---|---|---|---|
| **Sony `Sony-PMCA-RE`**（OpenMemories 生态） | 走 **USB + 相机内的 Android/PlayMemories 子系统**装 `.apk`，**不是**从卡上引导自制固件 | 说明"从卡加载"不是唯一路；但我们的相机没有 Android 子系统，**不适用** | [ma1co/Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE)（3.1k★） |
| **富士 `fujihack/fujihack`（原 `petabyt/fujifilm`）** | 作者原话：往 SD 卡上放文件"**doesn't seem to do anything**"——富士老机型不认卡上文件，他们要**改固件**（打补丁） | 反证：**"卡上放文件就能跑"是 Canon/Panasonic 这类厂商的特性，不是通用能力**；我们的"卡侧载荷"路线能成立，本身是运气好 | [fujihack/fujihack](https://github.com/fujihack/fujihack)（原 `petabyt/fujifilm`，已改名） |
| **富士 FujiMod**（X70/EXR II 一代） | 二手报道称其提供"**SD 卡双启动不动原厂固件**"的一键包 | 与我们"拔卡即回原厂"同构；但它是**成品包**，没有公开"首次加载失败怎么办"的机制文档，**不能当论据** | [justjake/fujimod](https://github.com/justjake/fujimod)（二次来源：[stringers.io 报告](https://stringers.io/github/gh_justjake__fujimod.html)） |

**小结**：这四家里，**只有 CHDK/ML 是"引导器先跑"**（不经过我们的钩子时机），**只有 Luminol 是"后挂钩子 + 事件触发"**——而 Luminol 跟我们同为松下、同样的"后挂钩子"处境，所以**它的装载器才是我们该抄的那一份**。

---

## 2. 按键：队列 / 扫描频率 / 去抖 / 连发参数对照

### 2.1 对照表

| 维度 | **CHDK**（Canon） | **Magic Lantern**（Canon） | **Luminol**（Panasonic S5） | **我们（GX9）现状** |
|---|---|---|---|---|
| **接入点** | 包住固件的按键任务：`mykbd_task()` 里 `_SleepTask(physw_sleep_delay)` → `wrap_kbd_p1_f()` → 自己的 `my_kbd_read_keys()` → 再跳回固件 `kbd_p1_f_cont_my`（`platform/g7x2/kbd.c:57-71`） | **接管整个 GUI 任务**：`TASK_OVERRIDE(gui_main_task, ml_gui_main_task)`（`src/gui.c:173`），从相机消息队列取事件 | 挂 **4 个原生按键分发表 + 轮询闸门**：`MAIN 0x0663EB5A` / `REP 0x0663E87E` / `ALT 0x0663FE34` / `DIAL 0x0663E3A6` / `POLL_GATE 0x06642F5C`（`sdk/include/s5_key_abi.h:56-60`） | 帧尾钩子（EGL 交换点）；**没有**接按键任务（`reports/keyswallow-2026-12-08.md` §0） |
| **"队列"** | 无自家队列：三组状态字 `kbd_new_state[3]/kbd_prev_state[3]/kbd_mod_state[3]`（`platform/g7x2/kbd.c:7-9`） | 无自家队列：事件来自相机 `msg_queue`，ML 只做"消费/透传" | 事件按**包**处理（`pkt[]`：`trig/rep/rel` 三个标志字 + 3 个 bank 各 3 个字，另有 `pkt[19]` 参与"剩余边沿"判断），无自定义队列；远程注入有 **16 深 SPSC 环** | —— |
| **扫描频率** | **用固件自己的** `physw_sleep_delay`（`extern` 见 `include/lolevel.h:175`，值由机型给），CHDK 不设频率 | 用相机事件流（键按下/松开各一条消息），ML 不轮询按键 | 用相机 `uiTSK` 心跳（注释：**~100 Hz 即使空闲**，`sdk/src/s5_ui_mgr.c:33`） | 我们侧无独立扫描；相机 `key_scan` 每个 UI tick 至少跑一次 |
| **去抖** | **没有**。单击 = 两次快照的**释放边沿**：`prev & mask != 0 && new & mask == 0`（`core/kbd_common.c:415-416`）；去抖只出现在 USB 遥控输入（`DEBOUNCE_TIME 10`，`core/usb_remote.h:170`，单位源码未注明） | **没有自家去抖**；重复由 ML 自己合成（见下） | **边沿位**匹配（`key_edge_mask`，`sdk/src/s5_key.c:481-497`）；学习键时有 **180 ms 防误触守卫**（`s5_key.c:1047`） | 相机自己的去抖锁存字 `0x062191A8`（我们评估过：**它不是消费点**，写 0 只骗自己） |
| **连发（repeat）** | 自家合成：`KBD_INITIAL_DELAY 500` / `KBD_REPEAT_DELAY 175`（`include/camera.h:276-277`，单位 **ms**——`core/main.c:197-205` 用 `get_tick_count()%1000` 标定 1 秒，故 1 tick = 1 ms） | 自家合成：`keyrep_countdown = 4`，轮询间隔 `COERCE(100 + keyrep_countdown*5, 20, 100)` ms（`src/menu.c:5097`, `:5773`），到点用 `fake_simple_button(keyrepeat)` 重注入（`src/menu.c:5804`）；**DIGIC 6/7/8 上被 `#ifndef CONFIG_DIGIC_678X` 关掉**，注释写"find out why this doesn't work" | 不自己造 repeat：直接**消费相机已有的 `S5_KEY_EV_REPEAT` 事件**（`s5_key_abi.h:42`）；长按阈值 `S5_KEY_DEFAULT_LONG_PRESS_MS 500`（`:26`）；远程注入步进 **20 ms**、间隔 **60 ms**、上限 **5 min**（`:404-407`） | 无 |
| **"同一键相机也读"怎么解决** | **alt 模式整片遮蔽**：`physw_status[i] = (new & ~KEYS_MASKi) \| (mod & KEYS_MASKi)`（`core/kbd_common.c:217-219`）——**它改写的是固件马上就要读的那个数组** | **消费事件**：`handle_buttons()` 返回 0 → `continue`，事件不再进 Canon 的 `funcs[type]`（`src/gui.c:67-90`, `:141-146`） | **按 bit 外科手术**：`S5_KEY_CONSUME`（清掉匹配到的边沿位、其余透传）/ `S5_KEY_CONSUME_ALL`；返回值只在"**所有**边沿位都被消费掉"时才是 1（`s5_key_abi.h:29-31`，`s5_key.c:826-846`） | 我们评估过写 `0x062191A8`、清 `key+0x50` 记录两条路；后者"可能真挡住相机"，但消费端未定位（`reports/keyswallow-2026-12-08.md` §0 第 4 条） |

### 2.2 结论（三句话）

1. **没有人去改"去抖锁存字"**。CHDK 改的是**固件要读的状态数组**，ML 改的是**事件循环的返回值**，Luminol 改的是**分发函数的入参包**——三家都在"生产者→消费者"的**同一侧**动手，而不是在中间状态字上抹数据。（A）
2. **"队列深度"这个概念对我们没用**：三家的队列要么是相机自己的（ML/Luminol），要么根本没有（CHDK）。所以"加深队列"不是解法，**"换接入点"才是**。
3. **连发参数可以照抄 CHDK 的 500/175 ms**（最简单、单位已核实），或照抄 ML 的"4 次计数 + 20–100 ms 自适应间隔 + 重注入"；**但 Luminol 的做法更省事**：直接转发相机自己的 repeat 事件，不自己造。

---

## 3. OSD：各家怎么压、我们能用哪条

### 3.1 CHDK：不抢平面，**guard 像素 + 双 buffer + 定期重绘**

CHDK 的叠加是"画在相机缓冲上 + 每次相机擦屏后重画"，机制非常土但极稳：

```c
/* core/gui_draw_8bit.c:31-45（节选，#ifdef DRAW_ON_ACTIVE_BITMAP_BUFFER_ONLY 分支略）
   在两个（或活跃）buffer 的首字节写"守卫色" */
#define GUARD_VAL   COLOR_GREY_DK
void draw_set_guard() {
    *((unsigned char*)(bitmap_buffer[0])) = GUARD_VAL;
    *((unsigned char*)(bitmap_buffer[1])) = GUARD_VAL;
}
int draw_test_guard() {
    if (*((unsigned char*)(bitmap_buffer[active_bitmap_buffer])) != GUARD_VAL) return 0;  /* 被相机擦了 */
    ...
}
```

`core/gui.c:2964` 就是那句关键注释：**"Attempt to detect screen erase in <Alt> mode, redraw if needed"** —— 检测不到守卫色就强制整屏重画。

重绘节奏：`core_spytask` 循环 `msleep(20)`（`core/main.c:381`），`(cnt++ & 3) == 0` 时调 `gui_redraw()`（`core/main.c:317-318`）→ **约 80 ms 一次**，且在 `state_shooting_progress == PROCESSING` 时**跳过重绘**（拍摄期间不添乱）。RGBA 机型还要 `vid_bitmap_refresh()` 把叠加推上去（`core/main.c:326-328`）。

**要点**：CHDK 从来没有"夺走 OSD 平面"，它接受"相机随时会擦掉我的东西"，用 **~80 ms 的检测+重绘**把视觉上做成"压住了"。（A）

### 3.2 ML：新机型**向硬件合成器申请自己的图层**，老机型才"借对话框"

- DIGIC 6+：相机 GUI 由硬件合成器（Ximr/XCM，跑在 Zico 核上）合成。ML 的 `src/compositor.c` 直接 `_compositor_create_layer()` 分配 **自己的 MARV 图层**，分配失败才回落到 `CANON_GUI_LAYER_ID`（"everything falls back to non-compositing behaviour"）。
- 老机型：`menu_open()` 里 `piggyback_canon_menu(); canon_gui_disable_front_buffer(0);`（`src/menu.c:5694-5695`），`menu_close()` 里再 `close_canon_menu(); canon_gui_enable_front_buffer(0);`（`:5716-5718`）——**借 Canon 对话框的壳、把前缓冲关掉**，而不是往取景画面上硬画。
- 无论哪种，ML 都**不在相机自己的图层里抢像素**。

### 3.3 Luminol：干脆**做进相机自己的 UI 页面**

- 控制面板是相机原生菜单的一页（机身入口"设置 → 其他 → Luminol"），**全屏纯黑 `#000000`、可见区 960×640**，左侧纵向条 + 右侧列表每页 7 行（`docs/guides/plugin-development.md:45-53`）。
- 弹窗有 **72% 压暗遮罩**并"独占全部物理按键"（`:252`）；Toast 是 74% 压暗。
- 刷新分三级：L1 按键事件驱动（空闲 0 开销）、L2 `ui_invalidate()` 带 **50 ms 防抖**、L3 `S5_UI_FLAG_LIVE` 默认 **100 ms**/最快 50 ms（`:253`）。
- 相机睡/GPU 复位时会调 `eglTerminate (0x064C111C)`，Luminol 在那个点上**干净收掉自己的菜单**（`sdk/src/s5_ui_mgr.c:2732-2735`）——不是硬顶。

### 3.4 我们能用哪条（按代价排序）

| 优先级 | 做法 | 依据 | 代价 | 备注 |
|---:|---|---|---|---|
| **P0** | **guard 式"被擦即重画"**：在取景缓冲（两片 buffer 都算）固定位置写标记色，帧尾钩子里读回；不一致就整屏重画我们的菜单 | CHDK（`gui_draw_8bit.c:31-45`、`gui.c:2964`） | 只读一个字节 + 必要时重画；无 flash/无新钩子 | 我们已有帧尾钩子和双缓冲经验（`reports/osd-*.md`、`reports/lut-boot-timing-2026-12-12.md`）。**这是最像"我们能做到"的那条** |
| **P1** | **摸清"对焦框/OSD 是哪个平面/哪一层画的"**：若 GX9 的 EGL 显示栈允许额外一层（像 ML 的 compositor layer），就把菜单画到自己层；否则退回 P0 | ML `src/compositor.c` | 需要定位 EGL/合成器接口（我们已有 EGL 交换钩子，可作为起点） | `[I]` 未验证 GX9 是否有等价"输入图层"API |
| **P2** | **把菜单做成相机自己的"对话框/页面"**（Luminol 路线） | Luminol `plugin-development.md:45-53` | 需要接管相机 UI 栈的一页（相当于"真菜单注入"，我们已有 `navv*` 菜单注入经验） | 最干净、最不像"贴纸"，但工程量最大 |
| 不建议 | 试图"关掉相机 OSD 平面" | 我们没有找到任何一家的全局开关；ML 也只是"换图层/借壳" | —— | 我们自己的 `osd-plane-off` 探索同向 |

---

## 4. 菜单生命周期：有没有上限

### 4.1 先纠正一个事实：**60 s 是我们自己的**

`reports/ux-review-2026-12-09.md:72` 记着：v3 卡说明写"等 45 秒自动退出"，而**卡里的 CFG 实际是 `HOLD=60000`（60 秒）**。也就是说：**"被踢出"是 payload 自己的超时，不是相机的。**

### 4.2 ML：菜单**没有时间上限**，但有 4 个"关掉"的条件，其中一个正是"显示被关"

```c
/* src/menu.c:5819-5829 —— menu_task 的周期检查 */
if (sensor_cleaning ||
    initial_mode != shooting_mode ||          /* 相机工作模式变了 */
    gui_state == GUISTATE_MENUDISP ||         /* 相机自己弹了菜单 → 让位 */
    (!DISPLAY_IS_ON && CURRENT_GUI_MODE != GUIMODE_PLAY))   /* 显示被关 → 关菜单 */
{
    gui_stop_menu();
    continue;
}
```

**注意最后一条**：相机把显示关掉（省电/待机）时，ML **主动关菜单**，而不是硬撑。

### 4.3 ML 的"顶住"补丁：`CONFIG_MENU_TIMEOUT_FIX`

```c
/* src/menu.c:4916-4924 */
#if defined(CONFIG_MENU_TIMEOUT_FIX)
    // refresh Canon dialog before it times out (EOSM, 6D etc)
    // apparently it's the MPU that decides to turn off the underlying Canon dialog
    // so we have to keep poking it to stay awake
    static int last_refresh = 0;
    if (lv && should_run_polling_action(2000, &last_refresh))
        SetGUIRequestMode(GUIMODE_ML_MENU);
#endif
```

**这是"被踢出"最直接的解药**：底层对话框会被 MPU 超时关掉，ML 的应对是**每 2 s 重设一次 GUI 模式**（keep-alive），而不是延长某个计时器。

### 4.4 CHDK：菜单生命周期绑在 alt 模式上，靠**固件电源锁**压住省电

- 菜单是 alt 模式里的一个 GUI 处理器（`gui_handler menuGuiHandler = { GUI_MODE_MENU, gui_menu_draw, gui_menu_kbd_process, ... }`，`core/gui_menu.c:1095`）；alt 模式期间 `kbd_blocked=1`、按键遮蔽（`core/kbd_process.c:65-77`）。
- 省电/熄屏用**固件自己的锁**：

```c
/* platform/generic/wrappers.c:1182-1193 */
static int shutdown_disabled = 0;
void disable_shutdown() { if (!shutdown_disabled) { _LockMainPower();     shutdown_disabled = 1; } }
void enable_shutdown()  { if (shutdown_disabled)  { _UnlockMainPower();   shutdown_disabled = 0; } }
```

  调用点由配置决定（`core/conf.c:54-63`），菜单项是"Disable LCD off: Never / Alt / Script / Always"（`core/gui.c:2137`）。
  同一文件 `:1200` 的注释还留了个固件行为证据：**"every keyboard function call try to lock power again"** —— 相机每次键处理都会重新上锁，所以要关机得解锁 200 次。这条对我们的含义是：**"相机省电"是由固件锁计数器控制的，我们要压住它就该去碰这个锁，而不是延长我们自己的定时器。**
- 我在 `core/gui_menu.c` / `core/gui.c` 里 **grep 不到**任何基于时间的"菜单自动关闭"（只有测试版的 `OPT_EXPIRE_TEST`）——**CHDK 菜单本身没有超时**。（A，负结论基于 grep）

### 4.5 Luminol：菜单 = 相机原生页，没有自定义超时；睡眠时**干净收**

- 控制面板是相机 UI 的一页（`plugin-development.md:45-53`），生命周期跟相机自己的菜单一致；代码里只有 Toast 过期（`s5_ui_mgr.c:1447-1450`、`:3000-3020`），**没有"菜单 N 秒自动关"**。
- 相机进入睡眠/GPU 复位时，固件调 `eglTerminate`，Luminol 的钩子"**cleanly dismiss open menu**"（`s5_ui_mgr.c:2732-2735`）——把"被踢"变成"有序退出"。

### 4.6 结论：没有"无上限"的实现，只有三条路线

| 路线 | 做法 | 谁在用 | 我们的可行性 |
|---|---|---|---|
| **防**（不让相机进入关屏/关机） | 调固件的"主电源锁"或把自动关机时间设 0 | CHDK `_LockMainPower()` | **最值得先查**：GX9 固件里有没有等价的 `LockMainPower`/`SetAutoShutdownTime`（我们已有 `0x041B58A6` 按键任务、电源管理函数族可搜）`[C]` |
| **顶**（周期重设 UI 模式/重开对话框） | 每 ≤2 s 重设一次我们的 GUI 模式，或重发"进入菜单"请求 | ML `CONFIG_MENU_TIMEOUT_FIX` | **最容易落地**：我们已有菜单注入/刷新路径（`navv*`），加一个 ≤2 s 的 keep-alive 即可；风险是可能打断相机自己的对话框状态机 `[C]` |
| **收**（接 teardown 事件，干净关闭后重开） | 监听"显示关闭/模式切换/相机弹菜单"事件，按 ML 的 4 个条件主动关，再在恢复时重开 | ML `menu.c:5819-5829`、Luminol `eglTerminate` | **最安全**，但用户仍会觉得"被踢"——只是不再花屏/卡死 |

**建议顺序**：先把自家 `HOLD=60000` 的"自杀"去掉（P0，零风险）；再加"收"（P1，防花屏）；同时查"防"（P1，查固件电源锁）；最后才试"顶"（P2，需上机验证副作用）。

---

## 5. 卡损坏：官方与社区的处理流程

### 5.1 机制层：exFAT 的校验和是硬约束（这条最能解释"改一点就报坏"）

ML 的 `src/bootflags.c` 是全网少有的、**完整处理 exFAT 引导块**的公开代码（A）：

```c
/* src/bootflags.c:79-101 —— exFAT VBR 校验和：覆盖 sector 0..10，跳过 byte 106/107/112 */
static uint32_t VBRChecksum( unsigned char octets[], int NumberOfBytes) {
   uint32_t Checksum = 0;
   int Index;
   for (Index = 0; Index < NumberOfBytes; Index++) {
     if (Index != 106 && Index != 107 && Index != 112)  // skip 'volume flags' and 'percent in use'
	 Checksum = ((Checksum <<31) | (Checksum>> 1)) + (uint32_t) octets[Index];
   }
   return Checksum;
}

static void exfat_sum(uint32_t* buffer) // size: 12 sectors (0-11)
{
    int i=0;
    uint32_t sum;

    sum = VBRChecksum((unsigned char*)buffer, (512*11));

    // fill sector 11 with the checksum, repeated
    for(i=0; i<512; i+=4)
        buffer[(512*11+i)/4] = sum;
}
```

写引导块时它同时写**主 VBR 和备份 VBR（sector 12）并各自重算校验和**（`:185-192`）：

```c
int off1 = 130;
int off2 = 122;
memcpy( buffer + off1, (uint8_t*) "EOS_DEVELOP", 0xB );
memcpy( buffer + off2, (uint8_t*) "BOOTDISK", 0x8 );
memcpy( buffer + 512*12 + off1, (uint8_t*) "EOS_DEVELOP", 0xB );   /* 备份 VBR */
memcpy( buffer + 512*12 + off2, (uint8_t*) "BOOTDISK", 0x8 );
exfat_sum((uint32_t*)(buffer));
exfat_sum((uint32_t*)(buffer+512*12));
```

**对我们的直接含义**（`[D]`，机械推导）：
- 任何"往 exFAT 引导扇区/卷头写点什么"的操作（包括 Windows 的某些工具、我们自己的实验脚本），**只要没按上面的规则重算校验和**，exFAT 驱动就会判卷头损坏 → 要求"修复/格式化"。**"Full Repair Needed" 这类提示的机制入口就在这里。**
- 被跳过的 3 个字节正好是 **VolumeFlags（106/107，bit0 = Dirty）** 与 **PercentInUse（112）**——它们是**允许在不重算校验和的情况下变化**的字段。也就是说：**exFAT 规范本身就把"脏位"设计成可独立翻转**，卷被非正常卸载时置脏是预期行为；相机/Windows 见到脏位后是否弹"修复"，是各自策略。（规范行为 A；相机具体策略 `[C]`）
- FAT16/FAT32 的 magic 偏移不同：FAT16 `0x2b/0x40`、FAT32 `0x47/0x5c`（同文件 `:168-171`）。**顺手证明：不要拿 FAT32 的偏移去写 exFAT 卡。**

### 5.2 机制层：松下自己的解析器还有两条"卡卫生"硬约束

1. **文件名必须 8.3**：Luminol 装载器注释（`loader/s5_devkit_loader.c:16-17`）——"松下 FAT32 解析器 `0x06678908` 对任何非 8.3 路径在 SDHC FAT32 卡上返回 **`0xA402`**"。（A，针对 S5；GX9 是否同款解析器 **`[C]` 待验证**）
   → 我们卡上的长名文件（如 `NOVALANG_NAVV41.BIN`、`GX9LDR_NANDBACKUP.BIN`）**至少不要放进相机要读的路径**；相机侧路径一律 8.3。
2. **卡初始化失败会"整卡断电硬撞"**：Luminol 的 SD 驱动逆向（`docs/design/sd-driver-speed-analysis.md`，针对 S5 V2.90）给出：UHS-I 100 MHz 通信失败时外层会 `Sdd_PowerOff`（30 ms）后重试，**前 4 次仍按 SDR50 硬撞，第 5 次才退回 50 MHz**；UHS-II 上电延时 50 ms、断电 35 ms；槽位还有"5 秒空闲断电"任务，但使能字节默认 0（关闭）。
   → **"挂载卡死"在机制上是"卡协商失败 + 多次断电重试"**，不是玄学；慢卡/接触不良的卡会把这个窗口拉长。（A，S5 实测反汇编；GX9 未验证 `[C]`）

### 5.3 官方口径（松下）

- **松下官方支持页（明确列出 DC-GX9）**：<https://help.na.panasonic.com/answers/how-to-format-the-sd-card-on-a-lumix-camera/>
  原文（我抓取正文核对，A）："**If the card has been formatted on a PC or other equipment, format it on the camera again.**"
  "**If the card cannot be formatted, please try another card.**"
  "Do not turn the camera off during formatting."
  → 两条判据直接可用：**① PC 格式化过的卡必须回机内再格一次；② 机内都格不了 = 换卡。**
- GX9 说明书原文（第三方镜像）：[Formatting the card (initialisation)](https://www.manualslib.com/manual/1383315/Panasonic-Lumix-Dc-Gx9.html?page=34)（"Do not turn off the camera or perform other operations during formatting"）；PDF 镜像 [DC-GX9 Basic Owner's Manual](https://www.adorama.com/col/productManuals/IPCDMCGX9A.pdf)。**官方站点上的同名 PDF 我没能直连**，故标注为镜像。
- 欧洲支持页（法文，JS 渲染，只拿到壳，**正文未取到**，仅列 URL 备查）：<https://support-fr.panasonic.eu/app/answers/detail/a_id/15158>。

### 5.4 同族/社区一手经验（GX9 自己的）

| 来源 | 现象 | 处置 | 与我们的关系 |
|---|---|---|---|
| **JimiZhou**（国行 GX9 用户）[issue #2 12-11](https://github.com/hoangphi01/novax9/issues/2#issuecomment-7607708278) / [12-12 复现](https://github.com/hoangphi01/novax9/issues/2#issuecomment-7648802418) | **macOS 格式化的 exFAT 64 GB 卡**：loader 能起，但相机报**假"memory card full"**（还有 58 GB 且能写照片） | **机内重新格式化** → 错误消失、loader 正常 | **同品牌同机型、同 FS**：说明"PC 侧的 exFAT 布局 ≠ 相机期望的布局"，相机可能整卷判废 |
| **Muyky**（GX9 RAM-only 端口作者）[README](https://github.com/Muyky/gx9-film-test) | 快速使用第 1 条就写"先机内格式化 SD 卡（尤其 64 GB+，避免 macOS exFAT 格式化引发误报满卡）" | 机内格式化 | 三方口径一致 |
| **FuchaZ**（队友）[PROGRESS §15](https://github.com/FuchaZ/gx9-firmware-lab/blob/main/PROGRESS.md) | 只写出 `GX9E1.TXT`、E1B/E2 缺失；同轮首次插卡报"卡已满"、重插正常；之后间歇"重新插入 SD 卡"，**机内格式化后仍出现**；卡是 128 GB TF + 卡套 | 判为**写入/挂载异常**，停止在该卡上做结论；换好卡/卡套、清洁金手指、重分区 32 GB FAT32 | **最接近我们的现场**；他的纪律（"卡可疑就别在这张卡上做结论"）我们必须照做 |
| **我们自己的观察** | Windows 侧报 `Full Repair Needed`；相机挂载卡死；载荷日志 0 字节 | 停写卡、改 `AWAYLOG=0`、全量备份（16 GB / 2,054 文件在 `out/card-backup-2026-12-12/`） | **公开侧没有搜到同形态报告**（`reports/sweep-2026-12-12-night.md` §3 已核实），**这是我们的独有观察，不能写成"别人也这样"** |

### 5.5 标准处理流程（把上面拼成可执行）

**出现"卡文件系统可疑"（报错/假满/挂载卡死/首启不加载）时，按顺序做，别跳步：**

| 步 | 动作 | 为什么（依据） | 判据 |
|---:|---|---|---|
| **0** | **立刻停止一切写卡**（载荷侧 `AWAYLOG=0`、`WRITE=0`） | 我们的 T338：写日志与相机 FS 操作撞车是卡死第一嫌疑 | 不再出现"写卡符号常转" |
| **1** | **只读整卡镜像备份**（`dd`/Win32DiskImager/`out/card-backup-*` 同款） | 任何修复动作都会改变现场；备份是唯一"事后对拍"的机会 | 镜像哈希与卡一致、目录能列出 2,054 文件 |
| **2** | **PC 侧先只读检查**：`chkdsk`（**不带 `/f`**，只扫描不修）或 `fsck.exfat -n`；确认问题类别后，再决定要不要写 | exFAT 卷头校验和/脏位不一致 → 这里的报错就是 §5.1 的机制 | 能说清"是卷头/脏位/目录项哪一类"；**只读阶段不改卡** |
| **3** | **机内格式化**（相机菜单 `[Setup] → [Format]`） | **松下官方**：PC 格式化过的卡必须回机内再格；JimiZhou 的假"卡满"就是这么好的 | 格式化后立刻拍一张、关机再开、能正常认出卡 |
| **4** | **写 canary 验证**：连续 3 次"写小文件 → 拔卡 → PC 校验" | FuchaZ 的教训：只写出一部分文件 = 写入异常，不能据此下任何载荷结论 | 3 次全对 → 卡可用；有一次短读/缺文件 → 进第 5 步 |
| **5** | **换卡 / 换卡套 / 清洁金手指**；若必须用大卡，**重分区成 32 GB FAT32** 再试 | 官方："If the card cannot be formatted, please try another card."；FuchaZ 的下一步 | 新卡/新卡套上冷启动 + 热插都能加载 → 旧卡判"接触/介质"问题 |
| **6** | 仍不行 → **判卡坏，换卡**，并把该卡上的历史载荷结论全部标注"卡不受控" | 我们 CURRENT.md 的判断：今天之前所有"首启/卡死"实验都可能建在坏 FS 上 | —— |

**额外两条"卡卫生"红线（写进安装指南）**：
- 卡上给相机读的文件**一律 8.3 短名**（§5.2）。
- **绝不在 PC 上"修"我们卡上的 boot sector / magic**：我们不需要 boot flag（我们的 loader 是固件里的），乱写只会把 exFAT 校验和搞坏（§5.1）。

---

## 6. 照抄清单（按优先级）

> 每条写清：**抄什么 / 抄谁 / 落到哪 / 风险 / 许可**。P0 = 零风险且能直接解用户痛点；P2 = 需上机验证或有副作用。

### P0（本轮就能做，零 flash、零卡改动）

1. **把"装载触发点"从挂载事件扩到按键/软键事件**
   - 抄谁：Luminol `loader/s5_devkit_loader.c:257-270`（物理键闸门 + 软键分发，处理完透传原厂）。
   - 落到哪：payload 侧（`port/gx9/navanav/**`，具体文件由 owner 定）；挂载回调只置"待载"标志。
   - 风险：低（我们已有帧尾钩子；按键事件晚于 FS 就绪）。判据：冷启动 + 按任意键 → 日志出现。
2. **60 s 自杀超时先去掉**
   - 抄谁：ML 的"菜单没有时间上限" + CHDK 的"无超时"。
   - 落到哪：卡包 CFG `HOLD=60000` → 去掉或改成"仅作提示"。
   - 风险：零；用户抱怨"被踢出"直接消失一半。
3. **装载幂等 + 失败计数 + 可诊断 status**
   - 抄谁：Luminol `env->loaded` / `probe_attempts` / `last_err` / CRC（`:130-232`）；CHDK `check_compat` 的"明确失败"。
   - 落到哪：`loader_status`（`0x03E9F100`，32 B）+ payload 状态位；**不要**在挂载回调里原地重试（槽位 0 B）。
   - 风险：低。
4. **卡卫生写进安装指南第一屏**
   - 抄谁：松下官方（机内格式化 / 格不了就换卡）+ JimiZhou/Muyky/novax9 的"64 GB+ exFAT 尤其要机内格"。
   - 落到哪：`docs/`、卡包 `怎么用.txt`、README。
   - 风险：零。
5. **给菜单加"被擦即重画"的 guard 检测**
   - 抄谁：CHDK `core/gui_draw_8bit.c:31-45` + `core/gui.c:2964`（**两片 buffer 都要写守卫色**）。
   - 落到哪：菜单绘制路径（帧尾钩子里读回守卫字节）。
   - 风险：低；只在"相机重绘后"生效（这正是我们要的）。

### P1（要一点固件/上机工作）

6. **查 GX9 有没有等价的"主电源锁 / 自动关机时间"接口**，在菜单显示期间压住省电
   - 抄谁：CHDK `platform/generic/wrappers.c:1182-1193`（`_LockMainPower`/`_UnlockMainPower`，配置项 Never/Alt/Script/Always）。
   - 怎么做：在 `03_program.bin` 里搜电源管理函数族（与 `0x041B58A6` 按键任务、`SetGUIRequestMode` 同族的 UI/电源请求），先只读定位，再评估。
   - 风险：中（改电源状态可能影响关机流程）；必须能一键恢复。
7. **菜单 keep-alive：≤2 s 重设一次 GUI 模式**
   - 抄谁：ML `src/menu.c:4916-4924`（`should_run_polling_action(2000, ...)` + `SetGUIRequestMode(GUIMODE_ML_MENU)`）。
   - 怎么做：我们已有菜单注入/刷新路径，加一个 2 s 周期重设。
   - 风险：中（可能打断相机对话框状态机）；先在"菜单空闲"时试。
8. **接 teardown 事件，干净关闭**
   - 抄谁：ML `menu.c:5819-5829`（显示关/模式变/相机弹菜单/传感器清洁 → 关）、Luminol `s5_ui_mgr.c:2732-2735`（`eglTerminate` 钩子）。
   - 风险：低；收益是"不再花屏/卡死"，不是"不再被踢"。
9. **按键接入点重新评估：从"帧尾改写状态字"改为"消费者侧"**
   - 抄谁：CHDK 的 `physw_status` 遮蔽（`kbd_common.c:217-219`）、Luminol 的 4 分发点 + bit 级消费（`s5_key_abi.h:56-60`、`s5_key.c:826-846`）。
   - 怎么做：先**只读**定位 GX9 的按键分发函数（我们已知 `key_after()` 会把 `key+0x50` 的 0x54 B 记录 memcpy 进消息，`reports/keyswallow-2026-12-08.md` §0），再决定是在记录生成前遮蔽，还是接分发函数消费。
   - 风险：中高；必须保留"透传其余键"的语义（Luminol 的"只清匹配位"就是这个语义）。

### P2（研究项，先别动真机）

10. **摸 GX9 的显示合成层**：是否存在"第二个图层/后合成"接口（对应 ML `src/compositor.c` 的 dedicated layer）。若有，菜单就不再是"贴纸"。
11. **SD 驱动侧"卡协商"取证**：参照 Luminol 的 S5 方法（`docs/design/sd-driver-speed-analysis.md`），在 GX9 明文里找 `PowerOff`/`CardInit`/重试表，确认"挂载卡死"是否同型（多次断电重试）。
12. **bootflag 类似物**：结论是**不做**。CHDK 靠固件 API、ML 靠相机 ROM flag，我们两样都没有；手写扇区 = 自造"文件系统损坏"。

### 许可注意（写进任何"抄代码"的 PR 描述）

| 项目 | 许可 | 我们能做什么 |
|---|---|---|
| CHDK | GPLv2 | **只学思路**；代码不能进不分发的 payload。若要引用片段，必须在报告/源码里标注来源与许可，且不能与闭源分发混用 |
| Magic Lantern | GPLv2 | 同上 |
| Luminol | **MIT** | 可以借实现细节（如"只清匹配位、其余透传"的具体写法），保留版权声明即可 |

---

## 7. 复现与本地参考资料

抓取全部走 `curl` + GitHub API（`raw.githubusercontent.com` / `api.github.com` 可达；`chdk.fandom.com`、`grep.app` 直连超时，`help.na.panasonic.com` 可达）。所有落地文件在 `out/otherbodies/`：

| 路径 | 内容 | 来源 |
|---|---|---|
| `out/otherbodies/chdk-src/` | CHDK 分支工作树（`core/ include/ loader/ doc/ film-tools/` + 仅 `platform/{generic,g7x2}`；`.git` 已删以省空间，约 13 MB；重取方法见 `out/otherbodies/README.md`） | `github.com/chasedson/chdk-film` @ `main` |
| `out/otherbodies/chdk/` | `loader/g7x2_main.c`、`entry.S`、`check_compat.c`、`core/main.c`、`platform_g7x2_kbd.*`、`include/keyboard.h`、`include/kbd_common.h`、`doc_2_installation.txt`、`doc_3_faq.txt` | 同上（raw） |
| `out/otherbodies/ml/src/` | `bootflags.c`、`boot.h`、`gui.c`、`gui-common.c`、`compositor.c`、`menu.c`、`config-defines.h` | `magiclantern_simplified` @ `dev` |
| `out/otherbodies/ml/doc/architecture.md` | ML 开发者指南·架构（启动链权威说明） | 同上 |
| `out/otherbodies/luminol/` | `README.md`、`docs/{plugin-development,plugins,sd-driver-speed-analysis}.md`、`sdk_inc/s5_key_abi.h`、`sdk_src/{s5_key,s5_ui_mgr}.c`、`loader/s5_devkit_loader.c`、`LICENSE` | `LumiMod/Luminol` @ `main` |
| `out/otherbodies/panasonic_format_gx9.html` | 松下官方"如何格式化"页面快照（含 DC-GX9） | help.na.panasonic.com |
| `out/otherbodies/meta/*_tree.json` | 三个仓库的完整文件树（用于核对文件存在与路径） | GitHub API |
| `out/otherbodies/README.md` | 本目录用途、来源、重取命令、取不到的源 | 我自己 |

**没取到的（如实记录）**：
- `chdk.fandom.com`（CHDK wiki：`Prepare_your_SD_card` / `Bootable_SD_card`）—— 直连超时；只用搜索摘要，**未当论据**。
- `support-fr.panasonic.eu/.../a_id/15158` —— Oracle B2C 页面 JS 渲染，只拿到壳。
- CHDK 官方 SVN/官方 GitHub —— 未找到官方 GitHub 仓库（`chdk/chdk` 404），故以社区分支镜像引用，见文首说明。
- CHDK 的**相机侧 bootflag**（若存在）我没在源码里找到写入点；CHDK FAQ 的口径是"不改相机"，这与"卡侧标志由固件 API 写"一致。**如果后续有人要引"CHDK 也写相机 flash"，请先自证，我不认这条。**

---

## 8. 一句话回答（给 lead 的汇报口径）

1. **CHDK 开机加载机制一句话**：Canon 引导器在文件系统挂载**之前**，按裸扇区从卡的引导块读走 `DISKBOOT.BIN` 跳执行（`loader/*/entry.S` → `my_restart()` 拷贝核心再回固件），卡只要被**固件自己的 API**（`_MakeSDCardBootable` / `_UpdateMBROnFlash(0,0x40,"BOOTDISK")`）标成 boot disk 就行，**相机零持久改动**。
2. **按键参数对照结论**：三家都**不碰去抖锁存字**，都接"消费者"——CHDK 改写固件要读的 `physw_status[]`（`KEYS_MASK` 遮蔽）、ML 接管 `gui_main_task` 事件循环（`return 0` 吞事件）、Luminol 挂 4 个分发表按 bit 消费。连发参数可照抄 CHDK：**首延 500 ms / 间隔 175 ms**（1 tick = 1 ms 已核实）；ML 是 **4 次计数 + 20–100 ms 自适应 + 重注入**（DIGIC6/7 上被关掉）；Luminol 直接转发相机自己的 repeat 事件（长按阈值 500 ms，远程注入 20 ms 步进/60 ms 间隔/16 深队列）。
3. **卡损坏标准处理流程**：**停写 → 只读镜像备份 → PC 只读检查（chkdsk/fsck -n，看卷头/脏位）→ 机内格式化（松下官方：PC 格过的必须回机内再格）→ canary 写读验证 3 次 → 换卡/换卡套/重分区 32 GB FAT32 → 仍不行判卡坏**。机制根因是 **exFAT VBR 校验和（覆盖 sector 0-10、跳过 byte 106/107/112，备份 VBR 在 sector 12）**：任何写引导块的动作不重算校验和，就会被判"需要修复"——这正是 `Full Repair Needed` 的机制入口。
