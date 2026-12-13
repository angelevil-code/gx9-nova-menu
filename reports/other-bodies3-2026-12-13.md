# 同族项目第三轮：四个卡点的外部成熟解法

> 2026-12-13 · 角色 `other-bodies3` · 项目 NOVA-GX9（Panasonic DC-GX9，MC282）
>
> **性质：只读研究。** 本文没有改 `port/gx9/**`、`repo/**`、`_todo.json`、`CURRENT.md`、卡包一个字节。
> 新增文件只有本报告 + `out/otherbodies3/**`（外部源码/文档/页面快照，供复核）。
>
> **证据级别**（沿用项目约定）：**A** = 我直接读到的源码/文档原文（可指到 `文件:行`）；
> **B** = 由原文机械推导（算术/格式换算）；**C** = 推断，必须上机验证；**未取到** = 尝试过但没拿到原文，不编。
>
> **与上一轮的关系**：`reports/other-bodies-answers-2026-12-13.md` 已覆盖 CHDK/ML/Luminol 的“从卡启动、按键队列、OSD 压层、菜单寿命、卡损坏”。
> 本轮是**再扩一圈**：新增 `wynnmod/lumen`（S5M2 热加载底座）、Luminol 的 `lut17`/`S5BootGuard`/按键分发表的**细节**、
> 富士 fujimod、奥林巴斯 fenykl、Sony OpenMemories，以及竞品 `hoangphi01/novax9` 的 `v0.1.3-fixfreeze` **今天被测试者打回**的原始记录。

---

## 0. 一页纸（先看三问三答）

| 问题 | 最值得抄的答案 | 来源 | 我们能落地的程度 |
|---|---|---|---|
| **载荷复位循环，怎么自动熔断、下次退回原厂？** | **两个松下同门项目都在 RAM 里放一个“连续失败计数器”，阈值都是 2，满 2 次就跳过加载、让机身原厂启动**；另外都有“开机按住 Playback 直接跳过”的硬件旁路。计数器**不写 SD、不写 NAND** | Luminol `S5BootGuard`（S5，MIT）＋ Lumen `consecutive_fail`（S5M2，无 LICENSE） | **能立刻做（卡侧 sentinel 兜底）＋ 需真机验（RAM 计数器地址）** |
| **实时 LUT 只有 9³（729 点），对数输入失真，别人怎么绕？** | **不在 9³ 表上硬提精度，而是“预览用 9³ 硬件、拍照用 17³/33³ 软件”双路**；Luminol 的 `lut17` 就是 17³(4,913 点)/33³(35,937 点) 软件四面体插值直出 JPEG，取景仍用相机 9³ 表；Lumen 则是 S5M2 的 ISP 原生 17³ cube（58,956 B） | Luminol `plugins/lut17.c`、`docs/plugins.md`；Lumen `ps_mgr_plugin.c`、`docs/148` | **需真机验（JPEG 路径 + CPU 预算）；Lumen 的 17³ 原生表 GX9 没有对应通道** |
| **按键被固件抢，怎么只消费自己要的键、其余透传？** | **不要改“生产者”（去抖锁存字），在“最后一个消费者”按 bit 级消费**：Luminol 的 `s5_key_dispatch_pkt()` 只清匹配到的边沿，剩余位原样留给机身；Lumen 激活时把四个 bank 全擦掉、只保留电源/模式拨盘的 `switches[0..15]`，并显式放行 S1；更稳的是**把功能注册成相机自己的 Fn 项**（Lumen 注入 `FN_ID=0x0130`），让用户绑定，而不是抢固定键 | Luminol `sdk_src/s5_key.c`；Lumen `s5m2_ui_mgr.h`、`s5m2_ui_fn.h`；ML `gui.c` | **能立刻做（我们已有“消费端”定位）；我们已证伪“写锁存字”路线** |
| **菜单 UI：全屏 + 三级焦点 + 卡片/缩略图** | **全屏 960×640 覆盖 + 左侧分类栏 + 右侧行组 + 子页**；三级焦点最完整的是 Luminol（L1 主轨 / L2 副轨 / LIST 列表），Lumen 是“返回键逐级退：子页→分类栏→取景器”。**四家都没有缩略图网格**；卡片只能算 Lumen 的“图标+摘要值+开关”行组 | Lumen `docs/150`、`docs/145`；Luminol `s5_ui_mgr.c`、`s5_ui_abi.h` | **能立刻做（布局照 Lumen，焦点照 Luminol）** |

**一句话**：熔断抄 **Luminol/Lumen 的“RAM 2 次计数器 + 跳过加载”**；17³/33³ 抄 **Luminol 的“预览 9³ 硬件 / 拍照 17³-33³ 软件”双路 + 抖动**；按键抄 **Luminol 的末级按 bit 消费 + Lumen 的 Fn 表注册**。

---

## 1. 熔断 / 自动退回原厂

### 1.1 先把四种“退回原厂”分开

我们说的“拔电池才能停”，在别人那里对应四种不同机制，不能混为一谈：

| 类型 | 做法 | 失败时的最坏结果 | 代表 |
|---|---|---|---|
| **A. 不装进机身** | 只刷一次极简 L1，L2/L3 全在卡上；卡拿走即原厂 | 死机/复位，但卡一拔就干净 | CHDK、ML、Luminol、Lumen |
| **B. 装但会自己撤销** | 关机/休眠前把补丁和设置**纯内存还原**，零 SD I/O | 只丢本次运行，不脏机身 | Luminol、Lumen |
| **C. 装了但加载前熔断** | 在 RAM 记“连续失败”，满 N 次就**跳过加载** | 自动回原厂（本次） | **Luminol、Lumen** |
| **D. 加载失败就从机身 flash 继续** | 卡上文件缺失/长度/CRC/读卡失败 → 等 N 秒 → 从已装 flash 启动 | 自动回原厂（本次） | 富士 `fujimod` |

我们 GX9 的现状是“A 有、B 部分有、C 没有”：卡拔了确实回原厂，但**复位循环发生在拔卡之前**，
用户看到的是“每 2 秒重启”，只能拔电池。所以本轮重点找 **C**，顺带看 **D**。

### 1.2 Luminol（S5）：RAM 里的 2 次计数器（最值得抄的核心）

**这是本轮最值钱的一条。** 它的全部状态只有四个 `u32`，放在**固定 DRAM 地址 `0x07202000`**：

```c
/* loader/s5_devkit_abi.h:41-42, 52-53, 63-65 */
#define S5_BOOT_GUARD_ADDR        S5_MM_BOOT_GUARD_BASE   /* 0x07202000 */
#define S5_PERSIST_LOG_ADDR       (S5_MM_BOOT_GUARD_BASE + 0x0040u)
#define S5_BOOT_GUARD_MAGIC       0x47423553u  /* "S5BG" */
#define S5_BOOT_GUARD_MAX_FAILS   2u
typedef struct {
    uint32_t magic;
    uint32_t consecutive_fail; /* incremented before entry, cleared to 0 after entry returns 0 */
    ...
} S5BootGuard;
```

加载器的判据与动作（**A 级**，`loader/s5_devkit_loader.c`）：

```c
/* 144-152：加载前检查——满 2 次直接进 safe_mode，不再读卡、不再执行模块 */
if (bg->magic == S5_BOOT_GUARD_MAGIC && bg->consecutive_fail >= S5_BOOT_GUARD_MAX_FAILS) {
    env->safe_mode = 1u;
    env->load_err  = S5_LOAD_ERR_SAFE_MODE;
    ldr_dcache_clean(S5_BOOT_ENV_ADDR, sizeof(S5BootstrapEnv));
    return;                       /* 让机身原厂继续启动 */
}

/* 222-230：CRC 通过后、跳进模块前，先自增并刷 D-Cache */
bg->consecutive_fail++;
bg->total_boots++;
bg->last_crc32 = crc;
ldr_dcache_clean(S5_BOOT_GUARD_ADDR, sizeof(S5BootGuard));

/* 238-246：模块入口返回 0 才清零 */
if (entry(env) == 0) {
    bg->consecutive_fail = 0u;
    ldr_dcache_clean(S5_BOOT_GUARD_ADDR, sizeof(S5BootGuard));
    env->loaded = 1u;
}
```

**人工旁路**：Luminol 文档给的是“**拔卡或注释 `LIST.TXT` 即可恢复**”（`docs/plugin-development.md:309`）；
Lumen 在此基础上加了“开机按住 **Playback** 直接跳过加载”（`RC_SAFE_KEY`，见 §1.3）。

**关键设计点（我们要学的不是代码，是这四条）**：
1. **计数器在 RAM，不在 SD/NAND**：零 I/O、零磨损；热复位保留，拔电池清零（正好给用户一个“重试”手段）。
2. **先自增再跳**：跳进去后死机/看门狗复位，计数已经落盘（D-Cache clean），下次开机必看到。
3. **清零放在“成功返回”**：只有模块启动流程走完才清零——这就是“失败”的判据。
4. **阈值 2**：第一次失败当偶发，第二次失败才熔断；给一次重试，不无限循环。

**它的边界（必须诚实写）**：`entry()` 返回 0 后清零；如果模块在**返回之后**才崩（比如我们的“装上钩子 1 秒后复位”），
这个计数器**抓不到**。所以照抄时清零点要后移（见 §1.9）。

- 来源：<https://github.com/LumiMod/Luminol>（`loader/s5_devkit_abi.h`、`loader/s5_devkit_loader.c`、`docs/plugin-development.md`）
- 许可：**MIT**（仓库 `LICENSE`，Copyright (c) 2026 LumiMod）→ 思路和实现细节都可借

### 1.3 Lumen（S5M2）：同款搬到 DRAM，另加受保护设置与引导链守卫

`wynnmod/lumen`（2026-12-12 新建）把 Luminol 的机制明确写进设计文档：

> “引入 Luminol 的**三层解耦 + 链式动态 Hook + SD 卡 A/B 双槽 KV + 崩溃熔断**架构……
> **2 次崩溃自动熔断 + 暖关机无损还原**：`S5BootGuard`（`0x07202000`）记录连续启动失败次数，
> 满 2 次自动置 `safe_mode = 1` 退回原厂；钩住 `dram_sleep` 在关机前纯内存撤销所有 Hook 并清零 `env->loaded`（零 SD I/O）”
> —— `docs/02-plugin-arch/137-…-借鉴Luminol与MP4Lite4K60示例.md:38`

它自己的实现（**A 级**，`mods/sd_loader/loader.c`）：

| 项 | Lumen 的值 | 行号 |
|---|---|---|
| 状态块地址 | `LMOD_STATE_VA = 0x102900000`（VA；对应 PA `0x402900000`，92 KiB Tier-2 DRAM） | `lmod_api.h:22`、`docs/140:141` |
| 失败计数偏移 | `struct lmod_state` 的 `+0x120` | `loader.c:76` |
| 阈值/动作 | `if (st->consecutive_fail >= 2u) { result = RC_SAFE_MODE; ... goto done_out; }` | `loader.c:435-437` |
| 自增点 | 跳 `lmod_entry` 之前 | `loader.c:518` |
| 清零点 | `rc == 0` 之后 | `loader.c:528` |
| 人工旁路 | 开机按住 Playback（`LMOD_KEY_PLAYBACK = 1<<0`，GPIO `0x0D15101C` bit7 active low）→ `RC_SAFE_KEY` | `loader.c:42`、`loader.c:425-431` |
| 干净关机 | `PRE_FLUSH/POWER_OFF` 里把 `done`/`consecutive_fail` 清零（不改 L1 二进制，按约定偏移回写） | `docs/140:59`、`core_main.c:1748-1751` |

#### 1.3.1 热加载与引导链守卫（它真正值得抄的第二块）

**热加载（A 级，`mods/sd_loader/loader.c:1-15`）**：
- 机身只刷一次 **4 KiB 的 L1 微加载器**：放在 `06+0x174040` 的空洞，用一条 `b` 覆盖 `DFS_Mount` 的公共出口（`06+0x4FE84C`，VA `0x11CF3484C`）；
- L1 从 **卡槽 1 的 `\LUMIX\LUMEN.LMD`** 读取（8.3 文件名；RTOS 解析器对 `.LMOD` 这类 4 字符扩展名返回 `0xA402`），槽 1 没有就回退槽 2；
- 校验 64 字节头 + CRC32 → 装进校验过的 slot → 调 `mod_main(&lmod_api)`；L2 Core 与 L3 插件全在卡上，`LIST.TXT` 控制启停，**增删功能不重刷**；
- Phase-2（二次挂载）只钉住常驻头和 CRC，**不重写代码/BSS**；`done/busy/calls/last_rc` 防重入；
- 所以“卡拿走 = 原厂”，和我们的目标一致；差别是它把“加载失败/崩溃”做成了显式状态（`RC_NO_MEDIA/NO_MODULE/CRC_BAD/RUN_FAIL/SAFE_KEY/SAFE_MODE`）。

**引导链守卫（A 级，`tools/guards/boot_guard.py:1-50`、`tools/guards/nand_boot_guard.py:1-30`、`docs/01-specs/127:88-128`）**：
它把“不可救的砖”定义成**引导链被覆盖**，并用两道只读门禁把它变成硬失败：

| 门禁 | 规则 | 违反时 |
|---|---|---|
| 打包期 `boot_guard.py` **R1** | 目录冻结：分区数/名字/`off/size/addrB/flags` 与官方包相同 | **拒绝打包（不写出任何文件）** |
| **R2** | `boot/loader2/loader3/storage` 必须仍为 0 字节且不在改动名单 | 拒绝打包 |
| **R3** | `program` 的存储表 + U-Boot + 内核 + DTB 与官方**逐字节相同** | 拒绝打包 |
| **R4** | `loader1` 只接受本版本 **optA 防砖桩**的 `h1`（真机包必须 optA） | 拒绝打包 |
| **R5** | 改动名单之外的分区，密文必须与官方逐字节相同 | 拒绝打包 |
| 刷入后 `nand_boot_guard.py` **B1** | `loader1` 的 4 份物理冗余块都等于包内载荷（真机模式必须等于 optA 桩） | 退出码 1，不能做冷启动验收 |
| **B2** | NAND 的 MBR 块与分区起始 LBA 刷前刷后一致 | 同上 |
| **B3** | `program` 的存储表/U-Boot/内核/DTB 逐字节未变 | 同上 |
| **B4** | 列出刷前刷后真正变化的分区；未声明变化只警告（不把运行期设置误判成事故） | 同上 |

→ **对我们的意义**：我们现在的“熔断”只覆盖**运行期**；如果将来要动 `loader1`/`program`（哪怕只是 policy），
这套“**打包期拒绝 + 刷后回读证明**”是现成的模板：门禁不过就不产出文件、刷完必须从 NAND 回读 B1–B3。
它和 §1.2 的运行期计数器是**两层**，不是替代关系。

#### 1.3.2 设置级熔断：运行期落盘 / 关机回退 / 开机条件恢复

和我们的“菜单改了相机设置”直接相关：

- 每个自定义设置登记 `custom_val / fallback_val / preserve_mask`，运行期在用户切换时**边沿触发**写 SD A/B KV（未变化零 I/O）；
- 关机 `PRE_FLUSH` 阶段：先 `pwroff_in_progress=1`，再把所有 `custom_val` **写回原厂 `fallback_val`**（`docs/142:73-79`）；
- 下次带卡开机：**仅当 `kv_val==1` 且当前值仍等于 `fallback_val`** 才恢复自定义值；如果用户在无卡时另选了别的原厂档位，**绝不覆盖**（`docs/142:66-67`）；
- 硬规则：**关机回调里禁止任何 SD 写**（`docs/142:87`）。

→ 这套“**运行期落盘、关机回退、开机条件恢复**”正好是我们“菜单改设置后相机行为变了/重启丢设置”的成熟答案。

- 来源：<https://github.com/wynnmod/lumen>（`docs/02-plugin-arch/137`、`140`、`142`，`mods/sd_loader/loader.c`、`core_main.c`、`s5m2_gset.h`）
- 许可：**仓库没有 LICENSE 文件**（jsdelivr 全量文件表 677 个文件里无 `LICENSE`/`COPYING`）→ 按“保留所有权利”对待，**只学思路，不复制代码**

### 1.4 富士 fujimod：加载失败 → 等 N 秒 → 从机身 flash 继续

`justjake/fujimod` 的 `fujimod-recovery` 把“退回原厂”做成**加载器的显式策略**（**A 级**，`crates/recovery/README.md`）：

> “With `--fallback-wait-seconds N` (at most 86,400) the loader also continues from the installed
> flash after a failed load (no file, a length or CRC mismatch, a read error, a card
> initialization failure) instead of halting.”（`:328-330`）

- 失败原因分得很细：**没文件 / 长度不对 / CRC 不对 / 读错误 / 卡初始化失败**，全都进 fallback；
- 还有**闪烁码诊断**：“two blinks for board setup, four for card initialization”（`:189`）——失败可诊断，不是黑屏；
- 诚实边界：README 自己写 “The fallback itself, a failed load restored from the installed flash, has run in the emulator only.”（`:351`）——**没上真机**，所以我们只借“策略”，不借“已验证”这四个字。

→ 对 GX9 的启发：我们的 loader 如果能在“卡上文件缺失/CRC 错/读失败”时**直接不装**，就已经消掉一大类 boot loop；
剩下“装成功但运行崩”的那类才需要 §1.2 的计数器。

- 来源：<https://github.com/justjake/fujimod>（`crates/recovery/README.md`）
- 许可：**GPLv2**（仓库 `LICENSE`）

### 1.5 奥林巴斯 fenykl：一次性 `.TST` 金丝雀

`atx/fenykl`（E-M10 II）的加载器有一个非常轻的“试飞”机制（**A 级**，`README.md:169-172`）：

> “On every such boot, if `FENYKL.TST` is in the card root and no USB cable is in, the loader reads it,
> **deletes it from the card and only then checks and runs it**. A test build copied there therefore runs
> exactly once; when it is missing or broken (bad header or checksum) the loader runs `FENYKL.BIN`
> instead, and the next boot runs `FENYKL.BIN` again.”

- **先删后跑**：哪怕这个测试包把相机跑挂，下次开机它已经不在了，自动回落到主包 `FENYKL.BIN`；
- 恢复：把 `FENYKL.BIN`/`FENYKL.TST` 从卡上删掉，相机就是原厂（`:155-156`）；
- 它的启动触发表里还有一行很关键：**“watchdog reset after a crash | no (expected, not yet measured on the camera)”**（`:160-166`）——
  作者明确说“崩溃后的看门狗复位不跑 payload”，这正是我们最想要的行为。

→ 对 GX9：**“一次性 canary 文件”是立刻能做的**：新构建命名为 `CANARY.BIN`，loader 读到就删、删成功才执行；
失败/半途复位后文件已不在，下一次自然回到稳定版 `GX9LDR.BIN`。零 RAM 地址风险，零固件改动。

- 来源：<https://github.com/atx/fenykl>
- 许可：**MIT**（仓库 `LICENSE`，Copyright (c) 2026 Josef Gajdusek）

### 1.6 ML / CHDK：根本不在机身里装（卡侧 bootflag）

这两家的“退回原厂”不是熔断，而是**从来没有持久化安装**：

- **ML**：`src/bootflags.c:212-260` 把 `"EOS_DEVELOP"` / `"BOOTDISK"` 写进卡的 FAT16/FAT32/exFAT **VBR**；
  exFAT 还要**重算 sector 11 校验和并同步备份 VBR（sector 12）**（`VBRChecksum()`/`exfat_sum()`，`:79-96`；调用 `:191-192`、`:252-253`）。
  相机固件看到卡上的 bootflag 才从卡启动；**卡拔掉就是原厂**。
- **CHDK**：卡侧 `DISKBOOT.BIN` 由 Canon 引导器按裸扇区读取，`loader/<机型>/main.c` 里 `check_compat()` 版本不符就 `blink()` 挂起等人拔电池——
  **“明确地失败”，而不是静默继续**（上一轮报告 §1.1 已详述）。

→ 这条对我们不是“照抄”，而是“确认方向”：我们已经有“卡拔即原厂”，缺的只是**卡还在时的失败自停**。

- 来源：ML <https://github.com/reticulatedpines/magiclantern_simplified>（GPLv2）；
  CHDK 镜像 <https://github.com/chasedson/chdk-film>（GPLv2；官方 CHDK 不在 GitHub，见 §6）

### 1.7 Sony OpenMemories：沙箱 App（反例，但值得记住）

Sony 的答案是**根本不碰引导链**：Tweak 是一个 PMCA（PlayMemories Camera Apps）Android App，
通过 USB 安装进相机的 App 沙箱，设置写 `Backup.bin`；卸载走相机自己的 “Application Management”，
**不会出现 boot loop**（`README.md` “How can I remove the app?”）。

→ 结论：**“能从卡加载并执行任意代码”本身就是 boot loop 风险的来源**；Sony 用“不给这个能力”换稳定。
我们不能退回 Sony 路线（我们要实时 LUT），但可以借它的**产品化边界**：功能只改设置/数据，不改启动路径。

- 来源：<https://github.com/ma1co/OpenMemories-Tweak>（仓库未见 LICENSE 文件）

### 1.8 对照表：计数器存哪 / 判据 / 几次 / 人工旁路

| 项目 | 计数器存哪 | 判据 | 几次触发 | 触发后动作 | 人工旁路 | 许可 |
|---|---|---|---|---|---|---|
| **Luminol S5** | **RAM `0x07202000`**（`S5BootGuard`，magic `"S5BG"`） | `magic` 有效且 `consecutive_fail >= 2` | **2** | `safe_mode=1`，不读卡不执行，机身原厂启动 | 拔卡 / 注释 `LIST.TXT` | MIT |
| **Lumen S5M2** | **DRAM `0x102900000+0x120`**（`lmod_state`） | 同上 | **2** | `RC_SAFE_MODE`，跳过加载 | 开机按住 **Playback** | 无 LICENSE |
| 富士 fujimod | 不需要计数器 | 文件缺失/长度/CRC/读卡/卡初始化失败 | 每次失败 | 等 `--fallback-wait-seconds N`（≤86400）后从机身 flash 启动 | 改卡/删文件 | GPLv2 |
| 奥林巴斯 fenykl | 卡上文件是否存在（`.TST` 先删） | 一次性 canary 已消费/损坏 | 1 次 | 回落到主 `FENYKL.BIN` | 删卡上文件 | MIT |
| ML / CHDK | 无（不装机身） | 卡侧 bootflag / 引导块 | — | 拔卡即原厂 | 拔卡 | GPLv2 |
| Sony OpenMemories | 无（沙箱 App） | — | — | 应用管理里卸载 | 卸载 App | 未见 LICENSE |
| **novax9（竞品）** | **无** | 无 | — | 无自动熔断；release/issue 要求“听异响/看重启循环 → 电池+卡一起拔，等 20 s，只装电池，重装正常 0.1.3” | 拔卡 | MIT + Commons Clause |

### 1.9 我们能抄的那一条（具体到 GX9）

**结论：抄 Luminol/Lumen 的 C 型熔断，但把“清零点”从“模块返回”后移到“稳定检查点”，并加一个卡侧 sentinel 兜底。**

#### 1.9.1 最小可用版（卡侧，立刻能做）

1. 在卡根放 `NOVASW.SAFE`（0 字节即可）：loader 在安装任何钩子**之前**检查它；存在 → 直接走原厂启动，并在屏幕打一行 `SKIP=SAFE_FILE`（不写卡）。
2. 新构建先叫 `CANARY.BIN`：loader 读到就**先删再校验再执行**（fenykl 式）；失败复位后文件已不在 → 自动回稳定版。
3. 这两条都不碰 RAM 地址、不碰固件，**今天就能上机**，且能覆盖“新包一装就复位”的场景。

#### 1.9.2 完整版（RAM 计数器，需真机验）

| 设计项 | 建议值 | 依据/注意 |
|---|---|---|
| **计数器存哪** | **固定 DRAM 地址**（候选：GX9 的空闲 DRAM 区；先用 navv 探针写 magic 读回，确认**热复位后仍在、软关机后仍在、拔电池后清零**） | Luminol `0x07202000`、Lumen `0x102900000`；**绝不写 SD**（我们 12-13 的复位根因就是安装路径与日志共用 `g_stream` 写卡，`CURRENT.md:7`）；**绝不写 NAND/EEPROM** |
| **结构** | `{u32 magic; u32 consecutive_fail; u32 last_stage; u32 total_boots;}`，magic 用 `"GX9G"` 之类 | Lumen 还多存 `last_rc/probe_rc/active_drive`，出问题能定位；我们至少存 `last_stage` |
| **自增点** | **跳进 payload 之前**（安装第一个钩子之前），自增后 `dcache clean` | Luminol `:227-230`；不 clean 的话复位会丢计数（B 级） |
| **清零点** | **稳定检查点**：安装完成后 3–5 s 的定时器回调里清；或“第一次成功出图/第一次成功关菜单”时清 | **这是与 Luminol/Lumen 唯一的实质差异**：我们的崩溃发生在安装后约 1 s（`CURRENT.md:5`），若照抄“entry 返回即清零”会抓不到 |
| **判据** | `magic` 有效且 `consecutive_fail >= 2` → **不装、原厂启动**，并记 `last_stage=SKIP` | 阈值 2 与两家一致 |
| **触发次数** | 第 1 次崩：允许重试；第 2 次崩：熔断 | 2 次 ≈ 我们 boot loop 的 6 秒，用户可感知但不至于拔电池 |
| **人工旁路** | 优先“卡上 `NOVASW.SAFE`”；若 loader 能在安装前读 GPIO，再加“开机按住 PLAY” | Lumen 是 Playback；Luminol 是拔卡/注释 `LIST.TXT` |
| **干净退出** | 正常关机/正常拔卡路径把 `consecutive_fail` 清 0（纯内存写，零 SD I/O） | Lumen `docs/140:59`；我们 `CURRENT.md:105` 已确认 GX9 软关机不清 RAM，所以“关机清零”必须显式做 |
| **诊断** | 屏幕打 `GX9G fail=N stage=…`，卡上日志只在**安全路径**写（安装路径禁止 I/O） | Lumen `CKLG/DKLG` 遥测、`RC_*` 错误码 |

#### 1.9.3 为什么不是“看门狗复位就不装”

fenykl 的触发表里“watchdog reset after a crash → no”看起来更省事，但那是**它的 loader 挂在按键/电源路径上**；
我们的 loader 是相机启动链的一部分，看门狗复位后仍会跑到。所以只能靠“计数器 + 跳过”实现同样的效果（C 级，需真机验）。

---

## 2. 大 LUT（17³ / 33³）

### 2.1 我们的硬边界（先把问题说准）

- GX9 的 LUT section 格式是 **9³ = 729 节点**（`reports/blackbands-2026-12-12.md:53,66`；`reports/cube-ingest-2026-12-12.md:71`），
  每节点 6-bit，`flags=0x07 mode=7`；我们把任意 `.cube` 重采样到 729 点后写 section；
- 显示参考类 look 的端到端误差平均 **1.4–2.5 / 255（PSNR 36–42 dB）**；
- **对数输入的 LUT 掉到 PSNR 19 dB** ——“这是 9³ 的硬边界，不是格式问题”（`cube-ingest:5-7`）；
- 我们试过的源网格有 13³ / 33³ / 65³（`cube-ingest:48`）。

结论：**在 729 点的表上做“更聪明的插值”救不了对数曲线**；必须换路径。

### 2.2 Luminol：预览 9³ 硬件 + 拍照 17³/33³ 软件（最值得抄）

`plugins/lut17.c` 开头把设计写得很清楚（**A 级**）：

```c
/* plugins/lut17.c:1-12
 * High-Precision 17^3 Direct-YCbCr SOOC JPEG LUT Plugin (lut17.s5p)
 * Key upgrades over legacy 9^3 6-bit 0xBEEF JPEG baking:
 *   1. True 17^3 (4,913-node) full 8-bit Direct-YCbCr->YCbCr tetrahedral interpolation
 *   3. Optional 2x2 Bayer ordered spatial dithering on the 4-bit tetrahedral remainder
 *   4. Zero-overhead LUT strength blending (0..100%) pre-baked into both 17^3 JPEG LUT
 *      and 9^3 0xBEEF Live View ISP table
 */
```

关键常量（**A 级**）：

| 项 | 值 | 行号 |
|---|---|---|
| 17³ 节点数 / 表大小 | 4,913 节点 / **19,652 B**（4 B/节点） | `lut17.c:36` |
| 33³ 节点数 / 表大小 | 35,937 节点 / **143,748 B** | `lut17.c:37` |
| S5L 容器总大小 | 17³ = 22,660 B；33³ = **146,756 B** | `lut17.c:38-39` |
| 运行期双份表 | `ycbcr[35,937]` + `ycbcr_raw[35,937]` = **287,496 B ≈ 281 KiB**，走 `api->heap_alloc()`；文档里的 “146.8 KiB” 指**单份** 33³ 容器（146,756 B，十进制） | `lut17.c:130-133`、`docs/plugins.md:81`（B 级换算） |
| 取景 | 仍然打包成 **9³ 0xBEEF 硬件 ISP 表**（729 槽的 octant 映射） | `lut17.c:423-427` |
| 防断层 | **4×4 Bayer 有序抖动 + 独立 2D 色度网格**；普通风格 ±0.625 LSB，V-Log 自动 ±1.50 LSB（文件头 `:9` 的 “2x2” 是旧文案，实现与文档都是 4×4，见 `:102-106,2172-2211`） | `docs/plugins.md:88`、`lut17.c:102-106` |

**它怎么“绕”9³**：不是把 9³ 变大，而是**按输出分流**——
- **取景/监看**：继续用相机自己的 9³ 硬件表（延迟零、不占 CPU）；
- **拍照 JPEG**：在 ISP 之后、编码之前，用 3 核 SMP + NEON 做 17³/33³ 四面体插值，**只对静态帧**（24MP ≈ 450 ms/张，`docs/plugins.md:81`）；
- 8-bit 输出的量化误差用抖动压掉（对数曲线最怕的 banding）。

**为什么这对我们可用**：我们的 LUT 现在是“section 一写，取景和 JPEG 都走 9³”；
如果能在 **JPEG 编码前**加一道软件 17³/33³（哪怕只对静态照片），就能做到“取景 9³、照片 33³”，
和 Luminol 的选择完全同构。代价是 CPU 和一次 JPEG 缓冲的读写——**需真机验**。

- 来源：<https://github.com/LumiMod/Luminol>（`plugins/lut17.c`、`docs/plugins.md:80-88`、`docs/reference/abi-v3.md:134`）
- 许可：**MIT**（可借实现细节）

### 2.3 Lumen：S5M2 的 ISP 原生 17³ cube（不是软件）

Lumen 的路线完全不同：S5M2 的 ISP 本身有 **“Path B” 3D LUT 通道**，原生吃 **17³ 三平面 cube**：

- 常量：`S1_CUBE_SIZE = 0xE64C`（**58,956 B**），从官方 S1M2E 固件提取，SHA-256 前缀校验（`mods/plugins/cinelike_a2/build_plugin.py:28-29,131-133`）；
- 算术：`58,956 / 4,913 = 12 B/节点`（三平面 × 4 B）——与文档“完整三平面 cube”一致（`docs/148:77`，B 级换算）；
- 注册：每个颜色记录一个 **32 位唯一缓存键**（A2 用 `0x10013`，LogC3 用 `0x10014`），避免和原厂 `0x1000C` 撞键（`docs/148:26-28,53,64`）；
- 没有软件插值：**ISP 直接消费 17³**，所以取景/拍照都是 17³。

→ 我们 GX9 **没有找到**对应的“Path B 原生 17³”通道（C 级：没逆向到，不等于不存在）；
所以 Lumen 这条只能借**格式与键位隔离**（表多大、怎么防撞键），不能直接搬“硬件 17³”。

- 来源：<https://github.com/wynnmod/lumen>（`mods/photo_style_mgr/ps_mgr_plugin.c`、`mods/plugins/cinelike_a2/build_plugin.py`、`docs/02-plugin-arch/148`）
- 许可：无 LICENSE（只学思路）

### 2.4 其他家

| 项目 | 大 LUT 做法 | 对我们的意义 |
|---|---|---|
| CHDK | 没有 3D LUT；只有 1D 曲线/RAW 直方图，上一轮已记录“12 秒/张”级代价 | 不可用 |
| ML | 没有通用 3D LUT；靠 `lut` 类模块/预览插件，非核心 | 不可用 |
| Sony / 富士 / 奥林巴斯 | 没有开放的 3D LUT 通道；Sony 只改设置，富士/奥林巴斯改色彩表 | 不可用 |
| **Luminol** | **17³/33³ 软件直出 + 9³ 硬件监看 + 抖动** | **可抄（首选）** |
| **Lumen** | **ISP 原生 17³（S5M2 专属）** | 只借格式/键位思路 |

### 2.5 我们能用哪条（按代价排序）

1. **立刻能做（离线、不碰相机）：先做“对数输入预线性化”的实验**。原理：9³ 的误差来自“格点间函数弯曲”，
   先把 log 曲线用一条 1D 曲线拉直，9³ 只需拟合平缓的残差。**前提**是现有 `NOVALUT.BIN` 格式能带 1D 段
   （需查 `lut3d_init`/`NOVALUT` 头；若不能，这条降级为研究项，C 级）。它不需要相机改动，失败也不伤卡。
2. **需真机验（首选大改）**：照 Luminol 做 **JPEG 前软件 17³/33³**；先用离线数据估 GX9 的 CPU 预算
   （20MP × 33³ 四面体 ≈ 每像素 ~4 次查表 + 插值；Luminol 24MP/3 核 ≈ 450 ms，GX9 若单核会明显更慢）。
3. **只作参考**：Lumen 的 ISP 17³——除非我们在 GX9 固件里找到同样的“三方平面 cube”通道（目前没有证据）。
4. **配套必做**：**抖动**。对数曲线 + 8-bit 输出，不做抖动一定 banding；Luminol 的 ±0.625/±1.50 LSB 是现成参数。

---

## 3. 按键消费 / 透传

### 3.1 我们的现状（上一轮已证伪“写锁存字”）

`reports/keyswallow-2026-12-08.md` 的 A 级结论：

- `0x062191A8` 是按键模块**内部去抖锁存字**，相机 UI **不读它**；UI 读的是 `key+0x50` 的 **0x54 字节按键记录**（`0x041B4EE4` memcpy 进消息发走）+ 直接读 raw ADC 的旁路；
- 在帧尾写 0 只活到下一次 `key_scan`，**没有消费者**，还会让我们自己“一次按键触发两次”；
- 唯一可能真挡住相机的写点是 `key+0x50` 记录、在消息发出前清前两个 word——但**消费端未定位**。

所以正确方向不是“改生产者”，而是**找到最后一个消费者，按 bit 消费**。三家都这么做，只是落点不同。

### 3.2 Luminol：末级分发表按 bit 清（推荐）

`sdk_src/s5_key.c` 的 `s5_key_dispatch_pkt(pkt)`（**A 级**）：

- 每个插件注册 `key_id` 或 `b0/b1/b2_mask` + `ev_mask`（PRESS/REPEAT/RELEASE/LONG_PRESS/SWITCH）+ `scope_mask`（只在某些屏幕生效）+ `priority`；
- 匹配后回调返回 `S5_KEY_CONSUME` → **只清掉这一次匹配到的边沿位**：`key_clear_pkt_masks()` / `key_clear_pkt_desc()`（`:822-834`）；
- 返回 `S5_KEY_CONSUME_ALL` → 整包吞掉（`:822-826`）；
- **最后看剩余位**：`rem_edge = pkt[1]|pkt[2]|…`，`return (consumed_any && rem_edge == 0u) ? 1 : 0;`（`:840-846`）——
  返回 0 时调用方把**原包（只剩没被清的位）**继续交给机身；
- 拨盘/模式杆/对焦杆是**单独读状态字**（`key_read_switches`，`:634-646`），只用于事件通知，不参与消费。

这套的妙处：**“消费”是减法，不是覆盖**；任何没被我们认领的键，天然透传。

- 来源：<https://github.com/LumiMod/Luminol>（`sdk_src/s5_key.c`）
- 许可：MIT

### 3.3 Lumen：全键擦除 + 白名单 + S1 显式透传；Fn 表注册而不抢键

**（a）菜单激活时“全擦 + 白名单”**（`mods/sd_loader/s5m2_ui_mgr.h:20-33`，A 级）：

```c
pkt->bank0.state = 0u; pkt->bank0.press = 0u; ...   /* bank0..3 全清 */
pkt->ctrl_dial_delta = 0; ... pkt->grip_dial_deltas[i] = 0u;
/* Preserve pkt->switches[0..15] (+0x30..+0x3F) so Power Switch & Mode Dial keep working! */
```

**（b）关闭/S1 时只放行 S1**（`s5m2_ui_mgr.h:191-193`）：

```c
if (close || (press & (S5M2_K0_SHUTTER_HALF | S5M2_K0_SHUTTER_FULL))) {
    pkt->bank0.press = pkt->bank0.state = press & S5M2_K0_SHUTTER_HALF;
    ...
    return 1;
}
```

→ 半按快门既关菜单，又把 S1 **显式还给固件**（`docs/145:46` 也写了“仅向固件透传 S1 的 press 与 state”）。

**（c）更稳的一条：把功能注册成相机自己的 Fn 项**（`docs/145:52`，A 级）：
把新条目 `FN_ID_S5M2DK_OSD = 0x0130` 插入**拷贝到 .bss 的** Fn 表（`fn_rec_menu` 索引 1、`fn_ui_tab`、`fn_ov_tab`），
通过 Core ABI `patch_bytes` 改写固件内 **39 处表指针**（关机自动还原），再挂 `VA_FN_EXEC_PRESS` 只截获绑定 `0x0130` 的按下事件。

→ 这才是“只消费自己要的键”的极致：**用户不绑，就一个键都不占**；相机自己的分发表负责把事件送到我们这。

- 来源：<https://github.com/wynnmod/lumen>（`mods/sd_loader/s5m2_ui_mgr.h`、`s5m2_ui_fn.h`、`docs/02-plugin-arch/145`）
- 许可：无 LICENSE（只学思路）

### 3.4 ML：`TASK_OVERRIDE` 接管事件循环 + `return 0` 吞 + `fake_simple_button` 重注入

- `src/gui.c:173`：`TASK_OVERRIDE(gui_main_task, ml_gui_main_task);` —— 整个 GUI 任务被替换；
- 新循环里先给 ML 处理：`if (handle_buttons(event) == 0) continue;`（`:143`）；
  `handle_buttons` 的注释就是 “**return 0 if you want to block this event**”（`:66`）；
- 放行前做两件事：`IS_FAKE(event) → event->arg = 0`（不把 ML 的 fake 标志漏给 Canon）、
  `event->type==0 && event->param<0` 的内部事件直接丢（`:150-160`）；
- 需要“替用户按键”时用 **重注入**：`fake_simple_button(bgmt_code)` 调 `GUI_Control(bgmt_code, 0, FAKE_BTN, 0)`（`src/gui-common.c:693-703`），
  并在 UI 锁定时直接放弃（`icu_uilock` 检查）。

→ 模式：**接管消费者 + 返回 0 表示消费 + 需要时伪造按键事件**。比 CHDK 的生产者改写安全，但要求你能替换整个任务。

### 3.5 CHDK：生产者侧重写 `physw_status`（强，但危险）

`core/kbd_common.c:200-220`（A 级）：

```c
long status = kbd_process();
if (status == 0) {                       /* 不拦截：原样放行 */
    physw_status[0] = kbd_new_state[0]; ...
} else {                                 /* 拦截：只覆盖 KEYS_MASK 里的位 */
    physw_status[0] = (kbd_new_state[0] & (~KEYS_MASK0)) | (kbd_mod_state[0] & KEYS_MASK0);
    physw_status[1] = (kbd_new_state[1] & (~KEYS_MASK1)) | (kbd_mod_state[1] & KEYS_MASK1);
    physw_status[2] = (kbd_new_state[2] & (~KEYS_MASK2)) | (kbd_mod_state[2] & KEYS_MASK2);
}
```

- alt 模式下 `KEYS_MASK` 全置位 → 相机看不到任何键；jogdial 另有 `jogdial_control(1)` 阻断（`:226-236`）；
- `kbd_process()` 里还有一整套 alt/脚本/USB 遥控状态机（`core/kbd_process.c:81-215`），复杂度很高。

→ 这是“最彻底”的方案，但它改的是**相机读键的源**；一旦掩码/时序错，轻则丢键、重则卡死。
我们的 keyswallow 已经证明 GX9 的锁存字不是消费点，**不建议走这条**。

### 3.6 对照表 + 推荐接入点

| 方案 | 落点 | 消费方式 | 透传保证 | 风险 | 我们能用吗 |
|---|---|---|---|---|---|
| **Luminol** | 最后一个分发表（`s5_key_dispatch_pkt`） | 按 bit 清匹配边沿 | 剩余位原样返回 0 | 需知道分发表/包格式 | **首选**：我们已有 `key+0x50` 记录 + 消息发送点（keyswallow §0 #4） |
| **Lumen** | OSD 主任务收键处（`s5m2_ui_mgr.h`） | 全擦 + `switches[0..15]` 白名单 + S1 显式放行 | 白名单/显式 S1 | 全擦期间其它键全丢（可接受，因为菜单是全屏模态） | 可抄“白名单 + S1 放行”两条规则 |
| **Lumen Fn 表** | 相机原生 Fn 分发表 | 注册 `FN_ID=0x0130`，只截获绑定事件 | 不绑就不占 | 要改 39 处表指针，但关机还原 | 只作参考（GX9 无同款表） |
| **ML** | `gui_main_task` | `return 0` 吞；`fake_simple_button` 重注入 | 未吞的事件继续走原函数 | 要替换整个任务 | 只作参考 |
| **CHDK** | `physw_status` 生产者 | 掩码覆盖整个键状态字 | 未掩码位透传 | 高（改源） | **不推荐**（已证伪同类路线） |

**给 GX9 的推荐接入点（按可行性）**：
1. **在 `key+0x50` 记录被 memcpy 进消息之前**（keyswallow 已定位 `0x041B4EE4`）挂一个“末级消费”钩子：
   读记录 → 判断我们菜单是否打开/是否是我们认领的键 → **只清对应 bit/word** → 让消息照常发出；
2. 菜单打开期间，只保留 **电源开关/模式拨盘** + **S1 半按**（照 Lumen 的白名单思想）；
3. 任何情况下**不回写、不恢复旧掩码**（keyswallow 的“恢复旧掩码 = 幻影按键”教训）。

---

## 4. 菜单 UI

### 4.1 Lumen：全屏 960×640 + 左分类栏 + 行组 + 子页（布局最完整）

**结构**（`docs/02-plugin-arch/150`，A 级）：

| 元素 | 规格 | 行号 |
|---|---|---|
| 可视区 | **960×640** 全屏覆盖 | `docs/150:77` |
| 顶栏 | **64 px** | `docs/150:77` |
| 左侧分类栏 | **216 px**，四个一级分类：画质 / 拍摄 / 显示 / 扩展 | `docs/150:77`、`:9-16` |
| 行 | 24 单位线图、分段轨道、计数、开关、**六行滚动**、遮罩弹窗 | `docs/150:77` |
| 字号/行距 | `34u` 页首、`28u` 栏标、`29u` 项名、`26u` 值；行距 **94 px**；开关 **58×30** 胶囊 | `docs/145:31` |
| 交互 | 上下键/拨轮/摇杆移动，`SET` 进入/确认，左右直接选分段/开关，返回**逐级退：子页 → 分类栏 → 取景器** | `docs/150:7` |
| 状态语义 | 右侧勾号 **只标“已应用”值**；浏览/取消不提交；焦点移到选中块时轮廓加粗 | `docs/150:7,87` |
| 主题 | 亮/深两套**纯灰阶**（R=G=B）：亮 `#FFFFFF/#121212/#EFEFEF`，深 `#232323/#F3F3F3/#161616`；文字对比 ≥4.5:1，焦点/图标 ≥3:1 | `docs/150:89-96` |
| 挂载模型 | 插件 `osd_register_page()` + `osd_mount()`；`INLINE` 展开行组、`SUBPAGE` 单入口进入后显示 `count` 行；最多 8 页/页 12 挂载/255 行 | `docs/150:26,48-58` |

**它怎么做到“不冻”**（这条对我们最直接）：
- 菜单不是每帧抢显示，而是**挂在相机自己的 OSD 任务/邮箱**上：按键只递增 `desired_gen` 并发一条非阻塞合并唤醒（`msg_id=0x000EE0FF`），
  OSD 主任务持 `VA_GMW_LOCK`、`GMW_RENDER_AND_SWAP`、`GMW_WAIT_LATCH(1)` 后才推进 `rendered_gen`（`docs/145:43`）；
- 渲染回调**不做 SD I/O**（`docs/150:78`）；
- 关闭时“双缓冲连续原厂重绘清理”（`close_clean_cnt >= 2`，`docs/145:43`）。

### 4.2 Luminol：真正的“三级焦点”（L1 主轨 / L2 副轨 / LIST 列表）

`sdk/include/common/s5_ui_abi.h`（A 级）：

```c
#define S5_UI_RAIL_ROWS_MAX 7u   /* 每级竖轨可见 7 行 */
#define S5_UI_FOCUS_L1      0u   /* Left primary vertical rail (一级菜单) */
#define S5_UI_FOCUS_L2      1u   /* Left secondary vertical rail (二级菜单) */
#define S5_UI_FOCUS_LIST    2u   /* Right content list (右侧条目列表) */
```

- 状态机在 `sdk_src/s5_ui_mgr.c:155-156`、`:986-990`：`L1 → L2 → LIST`，返回时逐级退；
- 另有 `s5_ui_get_rail_view()`（`:2949-2977`）把三级视图**只读**导出给渲染线程（“NEVER mutate nav/rail globals”）；
- 文本截断有专门处理：焦点项被 `...` 截断时按 `DISP` 看全文（`:1103-1125`）；
- 按键学习对话框 `s_key_learn_msg`（`:150`）——把“按一个键来绑定”做进 UI。

→ 这是四家里**唯一明确把“三级焦点”写成状态机的**；我们的菜单如果要做“分类→页→行”，直接照这个三态。

### 4.3 CHDK / ML：菜单怎么活下来

- **CHDK**：菜单画进自己的 OSD bitmap，靠 **guard 像素**检测被相机擦除：
  `core/gui_draw_8bit.c:29-51` 在 `bitmap_buffer[0/1]` 和 `frame_buffer[0/1]` 的首字节写 `GUARD_VAL`；
  `core/gui.c:2964-2967` 每轮 `gui_redraw()` 先 `draw_test_guard()`，发现被改就 `draw_set_guard()` + 强制全量重绘。
  重绘周期约 **80 ms**（`core_spytask` 20 ms × 每 4 轮，`core/gui.c:36` 注释）。
  → 思路：**不抢所有权，被擦了就重画**；代价是闪烁/撕裂，胜在简单、不碰合成器。
- **ML**：菜单是**盖在实时取景上的自绘层**，通过 `TASK_OVERRIDE` 接管事件循环；菜单没有自定义超时，
  但 `CONFIG_MENU_TIMEOUT_FIX` 每 **2 s** 调一次 `SetGUIRequestMode(GUIMODE_ML_MENU)`，
  因为“是 MPU 决定关掉底层 Canon 对话框，只能不停戳它”（`src/menu.c:4916-4927`）。
- **Lumen**：不抢平面，做进相机自己的 OSD/GMW 合成链（见 §4.1）；**Luminol** 同理（做进相机自己的 UI 页面，全屏黑底 + 遮罩；见上轮报告 §3.3）。

### 4.4 竞品 novax9 的翻车：`v0.1.3-fixfreeze` 今天仍被测试者打回

这是本轮最直接的“同题对照”，全部来自公开 issue/release（**A 级**）：

**（a）问题现象（#7，2026-12-12）**：打开胶片菜单约 **2 秒后**，菜单文字正常，但背后的实时取景变成**竖向白条 + 暗带**，
关菜单即恢复；后屏和 EVF 都有；每个 tab 都有（`issues/7`）。

**（b）根因（作者 12-12 17:47 的回复）**：
> “with certain lenses the camera switches the live-view resolution (**864x480 -> 1280x720**) a couple of seconds after the menu opens,
> and NOVAX9 was drawing the menu at the old geometry while the camera had moved to the new one — which shows as the white bars / banding.
> The ~2s delay is the camera reconfiguring after the menu opens. Same root as the AF half-press stretch (#1/#5) and the menu freeze (#9).”

**（c）测试者数据（#5）**：`L 864 480 -> D 1280 720`，状态字 `u` 始终 `1001` → **纯分辨率切换，不是模式切换**；
stride `s = e = 5120` → 缓冲始终 1280 宽，只有**有效宽高**在 864×480 ↔ 1280×720 之间切；
**拔卡（无 GX9LDR.BIN）后半按不再拉伸** → 作者结论：“NOVAX9 is causing it, not the camera”。

**（d）候选修复 `v0.1.3-fixfreeze`（12-12 17:25）**：
> “NOVAX9 was fighting the camera for the display every frame during that switch — which is what froze it.
> This build backs off and lets the camera own the display while the geometry is changing, then redraws once it settles.”

**（e）今天（2026-12-13 03:20Z）测试者 `kaweewattt` 的回复——仍不合格**：
1. **胶片菜单仍然冻**；
2. 半按不再冻，但**图像拉伸仍然发生**；
3. look 本身正常；
4. 新现象：在本来不触发拉伸的场景里，**降低曝光补偿**会触发拉伸。

→ 结论：**“让出显示所有权、等几何稳定后再重绘”方向对，但“何时算稳定、稳定后按哪套几何重绘”还没解决**。
（以下是 C 级判断：）他们现在缺的正是 Luminol/Lumen 那种**“在相机自己的 OSD 任务里、用相机给的 latch/swap 同步点重绘”**，而不是在自己的帧回调里抢。

**（f）对我们的直接教训**：
- 我们的“菜单冻/复位”很可能同源：**显示几何（分辨率/stride/平面指针）在相机切模式时会变**，我们的 overlay 如果缓存了一次几何、每帧重新指回去，就会和相机抢 descriptor；
- **先做“几何变化的检测 + 让出 + 重取”**，再谈菜单功能；novax9 的 `D 1280 720` 探针（把 latched 几何画在屏幕上）是低成本、可复制的诊断法；
- 他们的“卡拔掉就不拉伸”是**排除法金标准**：先证明“是我们造成的”，再改代码。

- 来源：<https://github.com/hoangphi01/novax9>（`releases/tag/v0.1.3-fixfreeze`、`issues/5`、`issues/7`）
- 许可：**MIT + Commons Clause**（“not for sale”）

### 4.5 值得抄的布局（给我们的菜单）

| 优先级 | 抄什么 | 从哪抄 | 怎么落到 GX9 |
|---|---|---|---|
| **P0** | **三级焦点状态机**：分类轨 → 页轨 → 行列表，返回逐级退 | Luminol `s5_ui_abi.h:41-43`、`s5_ui_mgr.c:986-990` | 我们现有“9 页/3 行”菜单加一个 `zone` 字段即可，无需新渲染 |
| **P0** | **全屏 960×640 + 顶栏 64 + 左栏 216 + 6 行滚动** 的比例 | Lumen `docs/150:77` | GX9 屏幕是 3:2 1040×?（按实际），按比例缩放；6 行滚动比一次画 9 页更稳 |
| **P1** | **勾号只标已应用值；浏览/取消不提交** | Lumen `docs/150:7` | 避免“翻页即改设置”的误操作 |
| **P1** | **纯灰阶双主题 + 对比度下限** | Lumen `docs/150:89-96` | 我们的 OSD 调色板已支持，直接两套常量 |
| **P2** | 卡片/缩略图 | 四家都没有 | **不要为“像手机”硬做**；Lumen 的“图标 + 摘要值 + 开关”行组已经够用 |
| **P2** | guard 像素重绘 | CHDK `gui_draw_8bit.c:29-51` | 如果我们的菜单仍会被相机擦掉，这是最便宜的兜底（80 ms 一次） |

---

## 5. 照抄清单（三档）

### A. 能立刻做（不改固件、不上真机也能先落一半）

1. **卡侧 `NOVASW.SAFE` 跳过哨兵**：loader 安装前检查，存在则原厂启动（§1.9.1）。零风险，今天可上机。
2. **`CANARY.BIN` 一次性试飞**：读到先删、删成功才校验执行；失败后自动回 `GX9LDR.BIN`（fenykl 式，§1.5）。
3. **安装路径零 SD I/O 的硬门禁**：把 `CURRENT.md:7` 的结论固化成代码审查项/断言（安装/钩子回调里禁止 `log_entry()`/`g_stream` 写）。
4. **菜单“几何探针”**：照 novax9 AFTEST，在屏幕角上打 `L w h / s / u`（当前宽高、stride、状态字），先确认我们是否也在 864×480 ↔ 1280×720 切换时用旧几何（§4.4）。
5. **`.cube` 转换器的“log 输入预线性化”实验**（离线，不改相机）：先确认 `NOVALUT` 格式能否带 1D 段；能，就先把 9³ 的对数误差降下来，再谈 17³。

### B. 需要真机验（有明确风险，必须有回滚）

6. **RAM 失败计数器**（Luminol/Lumen 式）：先探针确认 GX9 的“热复位/软关机/拔电池”对候选地址的影响，再上 `magic + fail>=2 → skip`；清零点放在安装后 3–5 s 的稳定检查点（§1.9.2）。
7. **开机按住 PLAY 跳过**：确认 loader 在安装前能不能读到 GPIO（Lumen 是 Playback；Luminol 用拔卡/注释 `LIST.TXT`）。
8. **末级按键消费钩子**：在 `key+0x50` 记录 memcpy 前清 bit（§3.6），先做“只清我们菜单用到的 4 个键”，其余透传；用“按住 A 键进菜单、B 键拍照”做回归。
9. **JPEG 前 17³/33³ 软件 LUT**：先离线测 GX9 的 CPU（20MP 单帧毫秒数），再决定 17³ 还是 33³；同步上 4×4 Bayer 抖动（§2.2）。
10. **菜单重绘改为“相机 OSD 同步点”**：不抢 descriptor；几何变化时让出，稳定后按新几何重画一次（Lumen `GMW_WAIT_LATCH` 思路；novax9 的 fixfreeze 证明“只让出、不同步”不够）。

### C. 只作参考（不准备落地，但别忘）

11. CHDK 的 `physw_status` 生产者重写（§3.5）——我们已证伪同类路线，不碰。
12. ML 的 `TASK_OVERRIDE` 整个 GUI 任务接管——GX9 的任务模型不同，成本过高。
13. Lumen 的 Fn 表注入（39 处指针）——GX9 没有同款 Fn 表，只借“注册而不抢键”的思想。
14. Lumen 的 ISP 原生 17³——GX9 未发现对应通道。
15. Sony 的沙箱 App 路线——与我们要的实时 LUT 冲突，只借“不碰启动链”的产品边界。
16. Lumen 的**打包期/刷后引导链守卫**（`boot_guard.py` R1–R5 + `nand_boot_guard.py` B1–B4）——我们目前只改卡、不刷 `loader1`/`program`；
    但一旦要动 policy 或 loader，这套“拒绝产出 + 回读证明”的模板要照抄（§1.3.1，无 LICENSE，重写不复制）。

### 许可注意（写进任何“抄代码”的 PR 描述）

| 项目 | 许可 | 能不能把代码放进我们的 payload |
|---|---|---|
| **Luminol** | **MIT** | **可以**（保留版权声明） |
| 奥林巴斯 fenykl | MIT | 可以（保留版权声明） |
| CHDK | GPLv2 | **不可以**（我们 payload 不分发，但也不要把 GPL 代码粘进来） |
| ML | GPLv2 | 不可以 |
| 富士 fujimod | GPLv2 | 不可以 |
| Fujihack | GPLv3 | 不可以 |
| Lightbulb | GPLv2（`LICENSE` 文本 Version 2） | 不可以 |
| **Lumen** | **无 LICENSE 文件** | **不可以**（默认保留所有权利；只学思路） |
| novax9 | MIT + Commons Clause | 可以（但 Commons Clause 禁止转售；我们不分发，仍需注明） |
| Sony OpenMemories | 未见 LICENSE | 不可以 |
| lumix-fullframe-reverse | CC BY-NC 4.0 | 不可以（NC） |
| lumix-s1m2-research | 未见 LICENSE | 不可以 |

---

## 6. 「未获取到」

| # | 想要但没拿到 | 我做了什么 | 影响 |
|---|---|---|---|
| 1 | **CHDK 官方仓库/主干** | GitHub `chdk/chdk` 404；`chdk.fandom.com` 直连超时（上一轮已记录）；本轮继续用镜像 `chasedson/chdk-film` | CHDK 结论只用于“未被该分支改动的基础机制”（`kbd_common.c`、`gui_draw_8bit.c`、`modules.c`），未逐文件对官方 trunk |
| 2 | **Lumen 的 LICENSE** | jsdelivr 全量文件表 677 项无 `LICENSE`/`COPYING`；GitHub 仓库页也无 License | 只能“学思路”，不能复制代码 |
| 3 | **Lumen `docs/02-plugin-arch/143`（S1M2E LogC3 管线）** | jsdelivr 路径 404（中文文件名编码问题），未重试成功 | 17³ 结论改用 `build_plugin.py` + `docs/148` + `lut17.c`，不影响主结论 |
| 4 | **GX9 是否有“原生 17³/33³ ISP 通道”** | 本轮只做外部项目，不碰 GX9 固件；没有找到公开证据 | 只能标 C 级；要靠我们自己的逆向确认 |
| 5 | **Sony OpenMemories 的 LICENSE** | `LICENSE` 404；README 无许可声明 | 不引用其代码 |
| 6 | **Siegfried82/lumix-s1m2-research 的 LICENSE** | `LICENSE` 404 | 只作生态索引，不作论据 |
| 7 | **novax9 的 #9（菜单冻结）正文** | 本轮只抓了 #5/#7；#9 在 release 说明里被引用 | 菜单冻结的根因用 #7 + #5 的交叉证据，足够 |
| 8 | **Luminol 在 GX9 同代 Venus 引擎上的验证** | 没有 GX9 的 Luminol 移植；S5 是不同 SoC | 所有“可迁移”均为机制级，不是代码级 |
| 9 | **松下官方对 GX9 “从卡启动/恢复”的说明** | 只找到格式化页（上一轮）；没有 bootloop 恢复官方文档 | 我们的恢复流程只能靠社区经验 + 自证 |

---

## 7. 本轮抓取与复核（URL / 本地文件）

| 项目 | URL | 本地参考（`out/otherbodies3/`） |
|---|---|---|
| Luminol | <https://github.com/LumiMod/Luminol> | `luminol/s5_devkit_abi.h`、`luminol/plugins/lut17.c`、`luminol/s5_ui_abi.h`；`../otherbodies/luminol/loader/s5_devkit_loader.c`、`sdk_src/s5_key.c`、`sdk_src/s5_ui_mgr.c` |
| Lumen | <https://github.com/wynnmod/lumen> | `mods/sd_loader/{loader.c,core_main.c,s5m2_ui_mgr.h,s5m2_ui_fn.h,s5m2_ui_menu.h}`、`mods/photo_style_mgr/ps_mgr_plugin.c`、`tools/guards/{boot_guard.py,nand_boot_guard.py}`、`docs/01-specs/127.md`、`docs/02-plugin-arch/{137,140,142,145,148,150}.md`、`docs/07-references/128.md`、`lumen_files.txt`（全量 677 文件清单） |
| ML | <https://github.com/reticulatedpines/magiclantern_simplified> | `../otherbodies/ml/src/{gui.c,gui-common.c,menu.c,bootflags.c}` |
| CHDK | <https://github.com/chasedson/chdk-film>（镜像） | `../otherbodies/chdk-src/core/{kbd_common.c,gui_draw_8bit.c,gui.c,modules.c}`、`platform/generic/wrappers.c` |
| fujimod | <https://github.com/justjake/fujimod> | `others/fujimod_recovery.md`（`crates/recovery/README.md`） |
| fenykl | <https://github.com/atx/fenykl> | `others/fenykl_README.md` |
| OpenMemories | <https://github.com/ma1co/OpenMemories-Tweak> | `others/openmemories_README.md` |
| Fujihack | <https://github.com/fujihack/fujihack> | `others/fujihack_README.md` |
| novax9 | <https://github.com/hoangphi01/novax9> | `novax9/{df63750b.html,0cacaf3b.html,issue5_digest.txt,issue7_digest.txt,rel_fixfreeze.txt}` |
| 松下生态索引 | — | 上轮 `reports/other-bodies-answers-2026-12-13.md` §7；本轮沿用 |

**复核方法**：所有引用都能在本地文件里用 `grep -n` 找到对应行；
算术（729/4,913/35,937、58,956/4,913=12 B）用 Python 复算过，不是手算。
本文没有运行任何外部项目的代码，也没有接触相机。

---

## 8. 一句话回答（给 lead 的汇报口径）

1. **熔断最值得抄的是 Luminol（S5，MIT）**：RAM 固定地址 `0x07202000` 放 `S5BootGuard`，
   **跳进模块前自增、模块返回成功才清零、满 2 次就 `safe_mode` 跳过加载**；人工旁路是拔卡/注释 `LIST.TXT`。
   Lumen（S5M2）把同一套搬到 DRAM `0x102900000+0x120`，阈值同样是 2，并额外做“开机按住 Playback 跳过”“关机回写原厂设置、零 SD I/O”。
   我们照抄时**把清零点从“模块返回”后移到“安装后 3–5 s 的稳定检查点”**，因为我们的崩溃发生在返回之后约 1 s。
2. **17³/33³ 别人怎么绕**：**不在 9³ 表上硬提精度，而是分流**——Luminol 的 `lut17` 取景继续用相机 9³ 硬件表，
   拍照 JPEG 在编码前用 3 核 NEON 做 **17³(4,913 点)/33³(35,937 点) 软件四面体**（24MP≈450 ms），
   并用 4×4 Bayer 抖动（±0.625 LSB，V-Log ±1.50 LSB）压 banding；Lumen 则是 S5M2 ISP 原生 17³ cube（58,956 B，三平面）。
   我们 GX9 没有原生的证据：**短期先做 log 预线性化实验（离线、零风险），中期首选 Luminol 的“JPEG 前软件 17³/33³”+抖动**。
3. **按键推荐做法**：**不要改生产者**（我们的 `0x062191A8` 已证伪），在**最后一个消费者**按 bit 消费：
   Luminol 的 `s5_key_dispatch_pkt()` 只清匹配到的边沿、剩余位返回 0 给机身；Lumen 在菜单激活时全擦四个 bank、
   只保留 `switches[0..15]`（电源/模式拨盘）并显式放行 S1，更稳的是把功能注册成相机自己的 Fn 项（`FN_ID=0x0130`）让用户绑定。
   我们的接入点：`key+0x50` 的 0x54 字节记录、在 `0x041B4EE4` memcpy 进消息之前做减法。
