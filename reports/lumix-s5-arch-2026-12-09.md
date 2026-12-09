# Panasonic Lumix S5「一次性最小引导 + 纯 SD 管理」架构研究

> 2026-12-09 · 研究 agent `lumix-s5-arch` · 纯外部研究，未改本仓库任何代码/台账/卡包
>
> 研究问题：线索里的 **`Panasonic/Lumix_S5` + `PATCHES.BIN`/`LMLX` + CRC32 + 禁写护栏 + 拔卡即原厂** 到底存不存在？架构是什么？我们 GX9（已改闪存 189 B / 4 处）能抄哪一条？
>
> 证据约定：`[文档]` = 项目文档原话；`[代码]` = 我逐行读过的源码；`[实测]` = 本仓库自己的真机/离线结论；`[推断]` = 我的判断。所有外部结论都带 URL，见 §6。**没有找到的东西一律写"未找到"，不补名字、不补格式。**

---

## 0. 结论（先看这 6 条）

1. **项目存在，但不叫 `Panasonic/Lumix_S5`。** 准确坐标是 **[`yis2014/Lumix_S5`](https://github.com/yis2014/Lumix_S5)**：98★、2026-11-19 创建、2026-11-25 最后提交、**无 LICENSE**、无 release、1 个 open issue、5 个 fork。`Panasonic/Lumix_S5` 与 `Panasonic/Lumix-S5` 在 GitHub API 上都是 **404**（2026-12-09 复核）。`LMLX` 作为项目名搜不到——它是文件 magic，不是仓库名。

2. **在 `yis2014/Lumix_S5` 里，"一次性最小引导 + 纯 SD 管理"是路线图，不是成品。** 文档白纸黑字：`INTEGRATION_ARCHITECTURE.md` 把"最小化持久化引导"标为 **"（规划中）"**，`sd_toolkit/README` 把机身侧 SD Loader 标为 **"待真机阶段 2 联调"**；仓库 361 个树项（含目录）里**没有任何机身侧读取 `PATCHES.BIN` 的代码**，提交停在 11-25。它真正在 S5 真机验证过的只有 **RAM 级 19 个半字**（6K/5.9K/无限录制），以及 RAM 级换公钥。

3. **把同一架构做到可交付程度的是 [`LumiMod/Luminol`](https://github.com/LumiMod/Luminol)**（MIT、279★、2026-12-09 仍在提交）：**Stage-1 引导仅 1,160 B**，只在**第一次按键**时加载 `A:\S5_DK.BIN`，`MODS\LIST.TXT` 显式白名单，连续 2 次失败熔断进 `safe_mode`，机身版本压到 **2.0**，让官方 **2.9 能走原生菜单一键刷回**。它有一套完整工具链 + QEMU `pvc03v` + CI，但仓库内没有公开的真机日志或二进制，"真机已刷"只能按文档口径引用（见 §7 第 5 条）。`LMLX` 只是同一思路的 PC 端格式设计。

4. **`PATCHES.BIN` 格式可以借，但不能直接当代码容器。** 它是 24 B 头 + 8 B/条（`VA, 原值, 新值`）的**半字补丁表**，CRC32 只覆盖条目，最多 256 条（2 KiB），没有 `load_addr/entry/bss`。无签名、无防降级；`fw_version` 在 PC 端只记录不比对，机身端校验器根本没实现。

5. **我们不可能"零闪存"**——189 B 已写进闪存，S5 这两个项目也都是"刷一次"。但**可以零新增闪存改动**拿到他们的安全语义：把校验/版本门/熔断放进 **SD 卡载荷入口**；坏包时载荷直接 `return`，我们的 stub 随后仍会 `pop r0..r6,lr` 尾调原函数 `0x0407C8EE` → **原厂路径**（`[实测] reports/loader-stub.md §1.1 第 11 步`）。

6. **最该先抄的一条：卡载荷自描述 + 载入前校验 + 连续失败熔断**（S5DK 32 B 头 + Luminol BootGuard 的**语义**，不是抄代码）。它 0 次刷机、直接覆盖痛点③（卡文件没校验/禁写护栏）和痛点②（坏包导致开机挂）。第二优先是"版本压低换官方菜单回滚"（要再刷 1 字节，需先离线验证 GX9 版本门）。

---

## 1. 项目定位

### 1.1 准确坐标

| 项 | `yis2014/Lumix_S5`（线索指向的"PATCHES.BIN/LMLX"项目） | `LumiMod/Luminol`（同架构的可交付实现，对照组） |
|---|---|---|
| URL | https://github.com/yis2014/Lumix_S5 | https://github.com/LumiMod/Luminol |
| 自述 | "LUMIX DC-S5 (`MC801` / `pvc03v`, FW 2.9) 固件研究与模块化工具箱" | "面向 DC-S5(D) 官方 V2.90 的功能增强套件，**仅需一次刷入底座固件，免刷机 SD 卡插件加载**" |
| 作者/组织 | `yis2014`（个人） | `LumiMod`（组织，另有 `Lumix_Tool`、`s5-update-bypass` 等） |
| 创建 / 最后提交 | 2026-11-19 / **2026-11-25 16:56Z**（之后无提交） | 2026-11-29 / **2026-12-09 08:38Z**（当天仍在提交） |
| 体量/社区 | 98★、5 fork、1 open issue、无 release | 279★、44 fork、26 open issue |
| LICENSE | **无**（仓库无 LICENSE 文件，API `license: null`） | **MIT** |
| 真机状态 | RAM 级 19 半字 + RAM 换公钥：真机验证；**持久化引导：未实现** | 文档给出完整真机部署/救砖流程；QEMU `pvc03v` + CI；未见公开真机日志或二进制 |

> `[代码]` 我用 GitHub Trees API 拉了 `yis2014/Lumix_S5` 全树（`truncated=false`，361 项）并逐项看过：`sd_toolkit/` 只有 PC 端 6 个 Python 文件 + 测试，没有机身侧实现；`lumix_ml/` 是 USB 服务模式工具；`integrations/` 是两个上游项目的镜像。

### 1.2 搜索过程（可复核）

- `web_search`：`"Lumix S5 firmware patch PATCHES.BIN LMLX"`、`"LMLX lumix firmware"`、`"Panasonic Lumix_S5 github firmware patch sd card"`、`"panasonic lumix firmware patch without flashing sd card bootstrap"`。第 1 条就直接命中 `yis2014/Lumix_S5` 的 README 摘要（"`LUMIX_ML\PATCHES.BIN`（`LMLX` 协议 + CRC32 + 禁写区护栏）……拔卡即 100% 原厂"），并同时带出 `LumiMod/Luminol`、`rileydeacon/s5-unlocker`、`kajeagentspi/gh7-unlocker`。
- GitHub API：`GET /repos/yis2014/Lumix_S5`（200）、`GET /repos/Panasonic/Lumix_S5`（**404**）、`GET /repos/Panasonic/Lumix-S5`（**404**）、`GET /search/repositories?q=Lumix_S5`（命中 `LumiMod/Luminol`、`yis2014/Lumix_S5`、`Lucas-Qh-Lai/lumix-s5-all-in-one`、`LoredCast/lightbulb`、`SYZ-0319/Lumix-S5-Tether`）。
- `GET /search/repositories?q=LMLX`：只有无关同名用户/博客，**没有任何 Lumix 项目**——证实 `LMLX` 是文件头 magic，不是项目名。
- `GET /search/repositories?q=PATCHES.BIN+panasonic`：0 条；说明这个格式没有被社区广泛复用，只此一家。

### 1.3 同一生态里的四个邻居（避免把功劳/风险记错人）

| 项目 | 定位 | 与本题关系 |
|---|---|---|
| [`LumiMod/Luminol`](https://github.com/LumiMod/Luminol) | S5/S5D 的"一次刷底座 + 纯 SD 插件"套件，MIT | 把线索描述的架构做到了**工具链可交付**（文档 + CI/QEMU + PC/SD 工具），比 yis2014 完整得多 |
| [`rileydeacon/s5-unlocker`](https://github.com/rileydeacon/s5-unlocker) | 纯 RAM 19 半字解锁（WebUSB/Android/macOS），电源键热重启存活、拔电池还原 | yis2014 的 RAM 解锁实现上游（README 致谢）；`profiles_v29.json` 与之同源属 `[推断]` |
| [`Lucas-Qh-Lai/lumix-s5-all-in-one`](https://github.com/Lucas-Qh-Lai/lumix-s5-all-in-one) | "Mode-A 薄底座"已真机刷入并启动，`A:\S5_MOD.BIN` 62,156 B 运行期热加载；但自述 **live SD hot-loading 仍待下一轮调试** | 证明"薄底座"在 S5 真机可行；也给出"官方 updater 可能重写 loader1/2/3"的警告 |
| [`LumiMod/Lumix_Tool`](https://github.com/USER-HFC/Lumix_Tool)、`s5-update-bypass` | 桌面工具 / RAM 策略解锁刷机 | Luminol 安装流程的上游工具 |

> `[文档]` Lucas-Qh-Lai 的风险披露值得单独记住：即使 `00..02_loader1..3.bin` 逐字节 0 差异，**松下官方 updater 仍可能擦写 loader1/2/3**；刷写中断仍可变砖；通道 4 救砖在 `program` 里，不是不可变 mask ROM。这条对"我们以为只改 program 就绝对安全"是反例。

### 1.4 活跃度与可复用性（法律上很关键）

- `yis2014/Lumix_S5` **没有 LICENSE**。按默认版权规则，代码不能直接复制进我们仓库（思想、格式、协议字段可以独立重写）。它的价值是**设计参考**，不是"拿来就用"。
- `LumiMod/Luminol` 是 **MIT**，可以复用代码，但必须保留版权与许可声明；它也有 `AGENTS.md`/AI review 规则，直接搬代码会带来维护负担。
- 两个项目都**没有公开 release 资产**（API `/releases` 返回空；Luminol 的 `releases/latest` 会重定向到 releases 列表页）。要用只能源码构建——这与我们"离线可复现"的要求相符，但也意味着没有官方二进制可对照。

---

## 2. 架构拆解

### 2.1 "最小引导"具体最小到什么程度

先纠正一个常见误读：**"最小"有三个不同维度，这三个项目各占一个。**

| 维度 | `yis2014/Lumix_S5`（计划） | `LumiMod/Luminol`（实装） | 我们 GX9（实装） |
|---|---|---|---|
| **闪存改动** | `program.bin` 明文偏移 `0xCD3722` 换 K2 公钥（64 B）+ 植入最小 SD Loader，5 轮 AES-128-CBC 重加密 + 自签，**整段 program 重刷**（密文全变） | **标准底座只改 `[03] program`**（README 原话）；Stage-1 Loader 1,160 B（`bss=0`、栈 104 B）@`0x070FA000` + Safe-Updater 门禁 8 KiB @`0x070F8000` + 2 个入口 trampoline；`20_osdover.bin` 0 改动；网络底座另加 `[30] rootfs1` 4 个桥接文件（46/48 分区 0 差异） | **189 B / 4 处**：stub 152 B @`0x03E9F000`、`loader_status` 32 B @`+0x100`、版本字 1 B @`0x03F60002`、钩子 4 B @`0x0407D030` |
| **触发时机** | 开机、SD 挂载完成后（计划） | **第一次软键 `0x064759C6` / 物理键 `0x06642F5C`**，不是开机 | **每次开机**，固件 loader 回调 `0x0407D030` |
| **卡上放什么** | `SD:\LUMIX_ML\PATCHES.BIN`（补丁表）→ 逐条写 RAM | `A:\S5_DK.BIN`（32 B 头 + 代码 + CRC）+ `MODS\*.s5p` + `MODS\LIST.TXT` | `a:\GX9LDR.BIN`（≤1 MiB，magic `GXLD`）+ `a:\NOVAHOLD.CFG` |
| **验证状态** | **未实现**；只有 RAM 换公钥真机验证 | 文档给出完整真机流程；QEMU `pvc03v` + CI；未见公开真机日志或二进制 | 真机多轮（loader/菜单/中文/导航） |

> `[文档]` yis2014 的"阶段 3"原文：*"在明文 `program.bin` 中替换 `K2` 公钥（偏移 `0xCD3722`）并植入最小化 SD Loader → 5 轮 AES-128-CBC 重加密 → 按正确顺序自签打包 → 刷入机身。完成后，日常新增/开关……只需用 `sd_toolkit` 读写 SD 卡，彻底脱离 USB 服务模式。"*（`INTEGRATION_ARCHITECTURE.md` §3.2）
>
> `[文档]` 同一份文档的架构图里，这条箭头写的是 **"最小化持久化引导（规划中）"**；`sd_toolkit/README` §一也写 **"机身侧 SD Loader（待真机阶段 2 联调）"**。**没有任何"已经改了几个字节"的真机记录。**

**所以对"最小到什么程度"的准确回答是：**

- **yis2014 的"最小"是"只换信任锚 + 一个 loader，功能全部外置"**，不是"只改几个字节"。它要重刷整个 program 分区、重加密、自签；代价是**换掉验签信任锚**（阶段 3 只写 K2，K3 是否仍能放行官方签名，文档没有真机证据）——保守按"官方签名不再可信、自签链要自己维护"评估。这是它最大的架构债，也是它至今没做的原因之一（文档自己把"回滚演练"列为前置）。
- **Luminol 的"最小"是"闪存里只留 1,160 B 无特性引导 + 8 KiB 门禁 + 两个 trampoline"**，所有 feature hook 都在 SD 模块里运行时安装（源码注释原话：*"ZERO hardcoded UI / EGL / LUT / Menu / JPEG hooks in NAND!"*）。它的引导**不在开机跑，而在第一次按键时跑**——开机路径 100% 原厂，这是它"拔卡即原厂 + 低变砖"的关键。
- **我们的"最小"是字节数最小（189 B）**，但把"读卡 + 跳载荷"放在了**开机必经路径**上，且校验只有 4 字节 magic。字节最少 ≠ 风险最小。

### 2.2 `PATCHES.BIN` 的格式（逐字段）

来源：`[代码]` [`sd_toolkit/patch_format.py`](https://github.com/yis2014/Lumix_S5/blob/main/sd_toolkit/patch_format.py)（我逐行读完 243 行）+ `[文档]` `sd_toolkit/README_交接与使用说明.md` §四。

固定路径：`SD:\LUMIX_ML\PATCHES.BIN`，小端。

**Header（24 B）**

| 偏移 | 长度 | 字段 | 值/含义 |
|---|---|---|---|
| `0x00` | 4 | `magic` | ASCII `"LMLX"`（`0x584C4D4C`） |
| `0x04` | 2 | `format_ver` | 固定 `0x0001` |
| `0x06` | 2 | `flags` | bit0=1 开 `BOOT.LOG` 诊断日志 |
| `0x08` | 4 | `fw_version` | 目标固件（V2.90 = `0x00000290`） |
| `0x0C` | 4 | `entry_count` | N ≤ **256** |
| `0x10` | 4 | `payload_crc32` | `zlib.crc32(entries_bytes)`，**只覆盖条目区** |
| `0x14` | 4 | `reserved` | 必须 0 |

**Entry（8 B × N）**

| 偏移 | 长度 | 字段 | 含义 |
|---|---|---|---|
| `+0x00` | 4 | `target_va` | 主核运行态 VA；输入 `0x8xxxxxxx` 会归一化成 `0x0xxxxxxx` |
| `+0x04` | 2 | `expected_orig` | **写入前必须匹配的原厂半字**（防版本错配/写偏） |
| `+0x06` | 2 | `new_val` | 要写入的新半字 |

**校验顺序（`decode_patches`）**：长度 ≥24 → magic → format_ver ==1 → count ≤256 → reserved ==0 → 文件长度 **严格等于** 24+8N → CRC32 → 逐条 `normalize → 2 字节对齐 → 安全窗口 → 禁写区 → u16 范围` → 重复地址冲突检测（完全相同则去重，值不同则报错）。

**设计边界（必须说清楚）**：

- **它是补丁表，不是可执行容器**：没有 `load_addr / entry_addr / bss_size / payload_size`，最多写 256 个半字（**512 B 数据**），不能装我们的 200 KB `GX9LDR.BIN`。
- **没有签名/没有 MAC**：CRC32 只能发现随机损坏，**不能防伪造**；任何能写卡的人都能构造合法 `PATCHES.BIN`。
- **没有防降级**：`fw_version` 只是记录。PC 端 `decode` 不拿它和相机比对；文档说机身 Loader 计划"逐项校验 Magic + 固件版本 + CRC32 + 原厂半字"，但**该 Loader 不存在**，所以这条校验目前只存在于设计里。
- **安全窗口很宽**：`[0x06280010, 0x0BFFFFFE]` 覆盖了 program 的绝大部分代码区，禁写区只硬编码 5 段。它防的是"手滑写错地址/版本错配"，**不是"防砖"**——恶意/错误补丁仍可写坏大多数代码地址。这点在 §4 的风险评估里会用上。

**内置功能档案（`profiles_v29.json`，`[代码]` 91 行）**

| id | 条目数 | 状态 | 内容 |
|---|---|---|---|
| `s5_v29_native_6k_59k_menu` | 18 半字 | **真机已验证（RAM 级）** | NTSC 白名单 + Master ROM-in-RAM 模板 + 活动模板 + 实时 UI 缓冲，换 6K Open Gate/5.9K |
| `s5_v29_unlimited_rec` | 1 半字 | **真机已验证（RAM 级）** | `0x068261B6: 0x4628 → 0x2000`（`movs r0,#0`）解除 15/30 分钟 |
| `s5_v29_opengate_6k` | 5 半字 | **已离线仿真 / 待 SD Loader 联调** | 5.9K 24p 描述符直改 6K Open Gate |

> 注意：前两个档案的"真机已验证"是**用 USB 服务模式直接写 RAM** 验证的，不是"插卡由 SD Loader 读到后生效"。第三个档案的状态自己就写了"待 SD Loader 联调"——这再次证明机身侧加载链没通。

### 2.3 加载路径：谁读、何时读、用什么 API

**yis2014 的计划（`[文档]` `sd_toolkit/README` §五）**

| 函数 | 主核 VA | 参数 |
|---|---|---|
| `FS_GetDriveHandle` | `0x065D3E76` | `(drive_idx, &drive_handle)`，0=槽1(`A:`)、1=槽2(`B:`) |
| `FS_Open` | `0x065D36AE` | `(drive_handle, &fd, path, access=0, disp=2, extra=0)`，path 不带盘符 |
| `FS_Read` | `0x065D376C` | `(fd, buf, size, &bytes_read, 0, 0)` |
| `FS_Write` | `0x065D380C` | 可用于写 `BOOT.LOG` |
| `FS_Close` | `0x065D3722` | `(fd, 0)` |

挂载完成候选切入点：
- **首选** `0x06470124` 之后：媒体挂载管理器调用 `0x065D3612` 成功并填充 `[r4+0x18..0x30]` 后，`[r4+0x04]` 直接持有 `drive_handle`，兼容双卡槽；
- 备选 `0x064D4472` 之后：卷信息读取 `0x065D3EAC` 之后（同模块检查 `CACHE.DAT`）。

计划中的机身侧流程：挂载后 → `FS_GetDriveHandle` → `FS_Open("LUMIX_ML\PATCHES.BIN")` → `FS_Read` 头/条目 → 校验 magic/fw/CRC/原值 → 逐条写 RAM → 无文件/校验失败则原厂启动。**这套流程没有一行机身代码。**

**Luminol 的实装（`[代码]` [`loader/s5_devkit_loader.c`](https://github.com/LumiMod/Luminol/blob/main/loader/s5_devkit_loader.c)）**

- Stage-1 @`0x070FA000`，1,160 B；触发点只有两个：软键派发 `0x064759C6`、物理按键门 `0x06642F5C`；
- 路径严格 8.3：`A:\S5_DK.BIN` → 失败再试 `B:\S5_DK.BIN`；源码注释明确"FAT32 解析器 `0x06678908` 对非 8.3 路径返回 `0xA402`"；
- 序列：`fs_parse_path → fs_open → fs_read(32 B 头) → 校验 magic/abi/load_addr/size/bss/entry 对齐 → 分块 `fs_read`（DMA bounce，cache clean/invalidate）→ CRC32 全 payload → 清 bss → I/D-Cache SMP 同步 → 调 `s5_devkit_main(env)` → 返回 0 才算 loaded`；
- 失败语义：CRC 失败 → 换下一个盘；头不合法 → 也换下一个盘（`continue`，不中止整个尝试）；两个盘都不行才记录错误；**在调用入口之前就把 `consecutive_fail++` 写进 BootGuard**（`0x07202000`），入口返回 0 才清零；
- 代价：每次唤醒重载（`dram_sleep` 唤醒 ~0.4 s 背景），所以它把 SD IPC 从 39 次降到 6 次（14 KiB DMA）来省时间。

**映射到我们的 `fs_open/fs_read`**

| 我们 | 地址 | 备注 |
|---|---|---|
| `fs_open` | `0x04209A2C` | 参数 `(fs_file*, path, mode=2, access=0)`，path `a:\GX9LDR.BIN` |
| `fs_read` | `0x04209BEA` | 固定读 `0x100000`（1 MiB）到 `0x00A13000` |
| `fs_close` | `0x04209BDC` | |
| 载荷入口 | `0x00A13009`（硬编码 `base+9`，**不读 +8 的 entry 字段**） | 这是容器设计的关键约束 |

> `[实测]` 我们和他们的差别不在 API，而在**时机**：他们在"按键"时读，我们在"开机"时读。越早读，卡/文件出错对开机的伤害越大；这也是我们 pain point ② 的根因之一。

### 2.4 "禁写护栏"怎么做的

**LMLX（PC 端，`[代码]`）**

1. 强制 2 字节对齐；
2. 安全窗口 `[0x06280010, 0x0BFFFFFE]`，拦截 `>= 0x0C000000` 的未映射黑洞（访问会 `err=121` USB 挂起）；
3. 硬编码 5 段禁写区：`0x06280000`（program 头）、`0x066C22B4`（memcpy）、`0x068F9A0C`（主核入口）、`0x07086400..FF`、`0x07086A00..FF`（活动浮点表）；
4. 每条 `expected_orig` 必须在写入前匹配（机身端计划校验，PC 端可用 `verify_against_program_bin()` 对解密后的 `program.bin` 离线复算）；
5. 多档案合并时地址冲突检测。

**Luminol（PC + 机身 + 流程，`[文档]`）**

- `safe-updater` v2.1：48 分区 + 23 硬锁分区 + 外层 CRC32 + `0x070F8000` 门禁哈希，`--strict` 不过就拒刷；
- 首次刷入前**强制备份 512 KiB 活体 EEPROM + 4 KiB `eep_act`**，生成带 SHA-256 的 manifest；`unlock-flash` 现场重算所有备份 SHA-256，不匹配就拒绝；
- 拦截 `MC801e.upd`（会跳过出厂校准保护）；FAT32 8.3 强校验；插件总内存必须装进 3 段竞技场；
- 运行时"字节守卫"（如 `flash.s5p` 的位掩码守卫：任何异常自动中止写入）+ 关机钩子逐字节还原原厂指令。

**我们的现状**：stub 只校验 `len>=12` 和 `"GXLD"` 4 字节；**没有 CRC、没有版本、没有原值校验、没有禁写区**。`NOVAHOLD.CFG` 也只有 key=value 解析，没有版本/范围/CRC 这类文件级校验（缺失时回退 `HOOKDRAW.CFG`，`[实测] reports/nova-hold.md`）。

> **直接回答"有没有只读模式开关"：没有。** LMLX 是 PC 端的声明式补丁表，机身侧（计划中）只按表写 RAM，不提供运行时"只读/禁止写"开关；防护全靠表本身的对齐/窗口/禁写区/原值校验。Luminol 也没有"只读开关"，它的等价物是 `safe_mode` + `LIST.TXT` 白名单 + 插件字节守卫 + 关机逐字节还原。两家的共同前提是：**运行期根本不写 flash/EEPROM**——所以"误写固件"的风险被移到一次性的安装流程（Luminol 用 48 分区门禁 + EEPROM 备份；yis2014 用自签 + 回滚演练）。

> 结论：他们两家的"护栏"层次不同——LMLX 是**低成本防手滑**（对齐/窗口/原值），Luminol 是**全流程防变砖**（备份/门禁/救砖卡）。我们目前两层都没有，但**最便宜、收益最大的是 `expected_orig` + 载荷 CRC**，不是签名。

### 2.5 "拔卡即原厂"怎么保证

必须分三层说，否则会自欺：

| 层次 | 含义 | yis2014 | Luminol | 我们 |
|---|---|---|---|---|
| **行为原厂** | 拔卡后相机功能/菜单回到原厂 | 设计目标（未实现） | **是**（所有功能在 `A:\S5_DK.BIN` + `MODS`） | **是**（stub 无卡/校验失败 → 尾调原函数） |
| **启动链原厂** | 开机路径不经过第三方代码 | **否**（计划在挂载后跑，仍在开机路径） | **是**（Stage-1 只在第一次按键时跑，开机不跑） | **否**（stub 在开机必经的 loader 回调里跑） |
| **字节原厂** | 闪存一个字节都没改 | **否**（要重刷 program） | **否**（program 被改，版本显示 2.0） | **否**（189 B 永久在） |

> `[文档]` README 原话：*"面向「一次最小化引导激活 + 后续永久免 USB、纯 SD 卡管理功能，拔卡即 100% 原厂」的架构形态"*——"架构形态"四个字很诚实：**这是目标形态，不是已交付**。
>
> Luminol 的"拔卡即原厂"也只到行为层：刷完底座后机身版本显示 **`Ver.2.0`**，救急时放官方 `S5___V29.bin`，靠 `2.9 > 2.0` **原生过版本验证**刷回。它没有、也不可能有"字节原厂"。

**对我们的直接含义**：我们的"拔卡即原厂"已经由 stub 的 fail-open 结构保证了（无卡 → 原厂）。真正没保证的是 **"卡在但文件坏/半截"**——那会进载荷并可能挂死。这是我们和 Luminol 的最大差距，也是 §5 第一步要补的。

### 2.6 失败与回滚

| 机制 | yis2014 | Luminol | 我们 |
|---|---|---|---|
| 看门狗/超时 | 无（设计里也没有） | 有：`S5BootGuard @0x07202000`，`MAX_FAILS=2`；入口调用前 `consecutive_fail++`，入口返回 0 才清零；连续失败 ≥2 → `safe_mode`，不再进 payload | 无 |
| 双份配置/回退盘 | 无 | 有：`A:` 失败试 `B:`；CRC 失败换盘 | 无（只读 `a:`） |
| 热重启熔断 | 无 | 有（warm reboot 计数器在 RAM，拔电池清零） | 只有 `tries++` 计数（`loader_status+0xC`），没人消费它 |
| 救回路径 | 未写（规划里只要求"先做官方回滚演练"；S5 官方 2.9 可走原厂菜单刷回，但他们的自签链一旦写入是否还能回官方，未验证） | ①官方 2.9 菜单一键（`2.9>2.0`）②通道 4 `MC801.upd` 盲刷（自拍计时 + AF-ON+PLAY） | `PLAYBACK+Q.MENU` 走 SD 更新回滚官方 1.51（任务书口径；我们的三键入口未改，`[实测] reports/firmware-map` §2.7） |
| 刷前备份 | 无强制 | **强制** 512 KiB EEPROM + manifest SHA-256 | 有能力（`0x5C` 服务读块），但流程未强制 |
| 离线验证 | 8 项单测（仅格式） | QEMU `pvc03v` 全链路 + Unicorn + CI | unicorn 回归 + 真机 |

> **双份配置**：两家都没有真正的 A/B 配置双份。Luminol 只有 `A:`/`B:` 两张卡的加载回退（同一份文件的两份拷贝，不是两份配置）；yis2014 无。
>
> `[文档]` Luminol 的熔断语义值得逐字看：*"若新插件连续异常重启 2 次，Stage-1 自动进入 `safe_mode` 退回原厂；拔卡或注释 `A:\MODS\LIST.TXT` 对应行即可恢复。"* 以及 *"内置 `0x0644F9BE (dram_sleep)` 关机自清理钩子，更新 SD 卡后正常关机再开机即可生效，无需拔电池。"*

---

## 3. 逐条对照表

> 列定义按任务要求：**他们的做法 | 我们的现状 | 能不能照做 | 代价 | 风险**。
> "照做"分三档：✅ 可直接做；🟡 要做改造/验证；❌ 不建议或条件不成立。

| # | 他们的做法 | 我们的现状 | 能不能照做 | 代价 | 风险 |
|---|---|---|---|---|---|
| 1 | **闪存只留最小引导**：Luminol 1,160 B Stage-1 + 8 KiB 门禁 + 2 trampoline；yis2014 计划换 K2 + loader | 189 B / 4 处：152 B stub + 32 B status + 1 B 版本 + 4 B hook | 🟡 **不需要照做**：我们字节数已经更小；要抄的是"引导里不要有 feature" | 0（现状已满足） | 我们的引导在**开机必经路径**，风险比他们高 |
| 2 | **卡载荷自描述**：32 B 头（magic/abi/load_addr/entry/payload_size/bss/crc32） | `GX9LDR.BIN` 只有 4 B magic + 长度≥12；入口硬编码 `base+9` | ✅ **能，且应做** | 中：载荷入口加 verifier；PC 端加打包器 | 低：坏包 fail-open 可做到零闪存改动（见 §4.1） |
| 3 | **逐条原值校验** `expected_orig`（LMLX） | 无；NOVA 仅在显示地址写入前做 2048 采样校验 | ✅ 能 | 低：一张 `(addr, orig, new)` 表 + 应用前 `ldrh` 比对 | 低；能防版本错配/写偏，防不了恶意 |
| 4 | **禁写区 + 对齐 + 黑洞拦截**（5 段硬编码 + `>=0x0C000000`） | 无 | ✅ 能 | 低：~50 行 C 的 `is_writable()` | 低；但"安全窗口"很宽，别误以为防砖 |
| 5 | **版本门/防错配**：LMLX `fw_version` + 计划机身端比对；Luminol 版本 0x0300/0x0200 设计 | 版本字 1.54，但载荷里没有"给哪个固件用"的字段 | ✅ 能 | 低：载荷头/trailer 加 `fw_ver` + `min_loader` | 低 |
| 6 | **显式白名单 `MODS\LIST.TXT`**（只加载列出的，`#` 注释停用，顺序=优先级） | 单一 `GX9LDR.BIN` + `NOVAHOLD.CFG`；没有"多模块"概念 | 🟡 部分能：可先做 `NOVAMODS.TXT` 白名单 | 中：要拆载荷/改 dispatcher | 中：拆模块会引入新的加载顺序问题 |
| 7 | **失败熔断 `safe_mode`**（连续 2 次失败 → 原厂） | 只有 `tries++`，没有消费者 | ✅ **能，零刷机**：在载荷入口读 `loader_status.tries`，`>=3 && boot_ok!=magic` 就 `return` | 低：~30 行 C | 低；代价是坏包时最多白耗 2 次开机 |
| 8 | **救回走官方菜单**（版本压到 2.0，`2.9>2.0`） | 依赖 `PLAYBACK+Q.MENU` 按键组合 | 🟡 **可能能**，但必须先验证 GX9 版本门 | 1 字节闪存（下次刷机顺手） | **中高**：若 GX9 updater 有额外反降级/最低版本限制，会白改；版本显示也会变 |
| 9 | **刷前强制备份 EEPROM + manifest** | 有 `0x5C` 读块能力，无强制流程 | ✅ 能（流程/脚本） | 低：一个 `backup_verify.py` + 卡包 README 步骤 | 低；不做才是风险 |
| 10 | **原子部署 + 时间戳备份 + manifest + 一键 revert**（`sd_manager.py`） | 手工拷卡；无备份/manifest | ✅ 能 | 低：~200 行 Python（可照抄思想，代码自己写） | 低 |
| 11 | **按键时延迟加载**（开机不跑第三方码） | 开机 loader 回调里加载 | 🟡 理论上能，但要重排 NOVA 的安装时机 | **高**：NOVA 的 UI hook 可能依赖早期 | 高：改错会破坏现有已验证的菜单 |
| 12 | **许可**：Luminol MIT / yis2014 无 license | 本项目自身许可本次未核实 | ✅ 只抄 MIT 的代码；yis2014 只抄思想/格式 | 低 | 法务：无 license 的代码不能复制 |

---

## 4. 三个关键问题的直接回答

### 4.1 把"189 字节"换成它的做法，能不能更小甚至零改动？

**直接结论：**

- **零改动（从今天起不再写闪存）→ 能。** 不是把 189 B 删掉（删不掉），而是**不需要为了安全再刷任何东西**：把校验/版本门/熔断放进 **SD 载荷**。我们的 stub 在 `blx payload` 返回后，会 `pop r0..r6,lr` 并尾调原函数 `0x0407C8EE`（`[实测] loader-stub.md §1.1 第 11 步`；`[代码] port/gx9/loader_gx9.S`）——**载荷提前 `return 0` 就等于原厂路径**。这是零闪存改动实现 fail-open 的结构性依据。
- **比 189 B 更小 → 不能，也没必要。** Luminol 的 1,160 B + 门禁 + trampoline 比我们大；yis2014 的计划是整段 program 重加密 + 换公钥，更大且不可逆。我们的 152 B stub 已经接近"读一个文件并跳过去"的最小实现。
- **把 189 B 改得更安全（下一次刷机）→ 能，且槽里有空间。** stub 窗口 256 B，实际用 152 B（100 B 指令 + 14 B 路径 + 36 B 字面量池 + 2 B 对齐），**还剩 104 B**（`0x03E9F098..0xFF`）。加"头部 CRC32 校验 + fw_ver 比对 + 失败计数判断"大约 50–70 B，塞得下；代价是**再刷一次 1.54**。

**三个选项的取舍：**

| 选项 | 改动 | 收益 | 代价/风险 | 建议 |
|---|---|---|---|---|
| **A. 载荷侧自校验 + 熔断** | 只改卡上 `GX9LDR.BIN` + PC 打包器 | 坏包/截断/版本错配 → 原厂；连续失败 → 安全模式；零刷机 | 低；需要一次 unicorn 回归 + 真机负向测试 | **先做这个** |
| **B. 用满 104 B 空槽** | 再刷一次 1.54（stub 加 CRC/版本/熔断） | 校验发生在跳转前，连"载荷第一条指令就坏"也挡得住 | 中：再刷一次闪存；需要重新验 189 B→新 delta | 下次计划刷机时顺手做 |
| **C. 抄 Luminol 1.1 KB 引导 + 按键触发** | 大改引导/时机 | 开机 100% 原厂 | 高：GX9 没有 QEMU 全链、没有通道 4 救砖证据；会动已验证的菜单路径 | 现在不做 |

> 一句话：**"更小"不是目标，"可失败、可回退、可解释"才是。** 我们已经在字节数上赢了，接下来要在"失败语义"上补齐。

### 4.2 `PATCHES.BIN` 能不能直接拿来当卡载荷容器？

**不能直接当"代码容器"，但能当"补丁段"或"元数据设计蓝本"。**

- **不能的原因（硬约束）**：条目是 8 B 的"半字写"，没有 `load_addr / entry / bss / payload_size`；最多 256 条 = **512 B 数据**；CRC 只覆盖条目；机身侧读取器不存在。我们的 `GX9LDR.BIN` 是 200 KB 级可执行镜像，入口 `base+9` 硬编码、固定读 1 MiB——LMLX 装不下也表达不了。
- **能借的四样**：`magic + format_ver + flags + fw_version + entry_count + payload_crc32 + reserved` 的头布局；`expected_orig`；严格长度/CRC/冲突校验顺序；`verify_against_program_bin()` 这种"构建时对原厂明文复算"的 CI 门禁。
- **推荐的容器形态（贴合我们 stub 的约束，零刷机）**：

```
GX9LDR.BIN
[0x0000] "GXLD"           4 B   ← stub 已校验
[0x0004] u32 flags        4 B   ← 空闲，stub 不读
[0x0008] 代码入口（stub 硬编码 base+9）...
[....] 代码/数据
[EOF-40] GX9PK trailer    40 B
    magic "GX9PK"(4) | fmt u16 | fw_ver u16 | flags u32 |
    payload_len u32 | crc32 u32 | abi u32 | reserved 16 B
```

  载荷入口第一件事：用 `loader_status->bytes_read`（stub 写在 `0x03E9F100+4`）拿到文件长度 → 读尾部 trailer → 校验 magic / `fw_ver` / `payload_len` / `crc32(payload[0..len-40])`。**任何一项失败 → 直接 `return 0`**（stub 尾调原厂）。成功后再写 `boot_ok`、清 `tries`、才 install hooks。
- **如果将来愿意再刷一次**：把 32 B 头放文件头（S5DK 式：`magic/abi/load_addr/entry/payload_size/bss/crc32`），stub 读头、校验、从 `entry` 跳——这能同时去掉"入口硬编码 base+9"和"固定读 1 MiB"两个技术债，但会改动 stub，属于选项 B。

### 4.3 还能直接抄什么（按性价比排序）

1. **载荷自校验 + 两次失败熔断**（零刷机）——见 §5。
2. **`expected_orig` 表 + 禁写区 guard**（零刷机，只改 NOVA 代码；构建时对 stock dump 复算）。
3. **PC 侧原子部署/备份/manifest/revert**（零刷机；`sd_manager.py` 的语义，代码自己写）。
4. **版本压低换官方菜单回滚**（1 字节，下次刷机；先离线验证版本门）。
5. **`MODS\LIST.TXT` 式白名单**（零刷机；先做单文件白名单，别急着拆模块）。
6. **刷前强制 EEPROM/闪存备份门禁**（流程 + 脚本；我们有 `0x5C` 能力）。
7. **不建议抄**：换 K2 公钥（会换掉验签信任锚，官方签名是否还能过未验证）、Luminol 1.1 KB 引导 + 按键触发（改动面太大）、`MC801e.upd`/通道 4 的具体实现（机型不同，且我们没有对应救砖证据）。

---

## 5. 建议：最值得先抄的一条 + 具体第一步

### 5.1 先抄哪一条

**"把失败变成可回退"——卡载荷自描述 + 载入前校验 + 连续失败熔断。**

理由：

- 它同时命中我们的痛点②（安装/卸载/救回不稳）和③（卡文件没校验/禁写护栏），且**不需要再碰闪存**；
- 它是 Luminol 和 LMLX 两套设计里**唯一"零成本、零授权风险、可离线验证"**的交集；
- 它把"卡在但文件坏"这个当前最危险的场景，变成"最多两次开机后回到原厂"；
- 它产出的 trailer/打包器，是后面做 `expected_orig`、白名单、版本门的共同底座。

### 5.2 具体第一步（建议 1–2 天，纯离线 + 一次真机负向测试）

1. **定格式**：新增 `port/gx9/pkg/gx9pkg.h`，定义 40 B trailer（`GX9PK` / fmt / fw_ver / flags / payload_len / crc32 / abi / reserved）。
2. **载荷入口 verifier**：新增 `port/gx9/pkg/verify.c`，在 `GX9LDR.BIN` 最前面（`base+8`）调用：
   - 从 `loader_status[1]`（`0x03E9F104`）取 `bytes_read`；
   - 读 EOF-40 trailer，校验 magic/`fw_ver==0x0154`/`payload_len`/CRC32；
   - 若 `loader_status[3] (tries) >= 3` 且 `loader_status[4] (boot_ok) != "GX9OK"` → **safe mode：直接 return 0**；
   - 全过 → 写 `boot_ok="GX9OK"`、`tries=0`，再进 NOVA 初始化。
3. **PC 打包器**：新增 `kit/mkpkg.py`（生成 trailer、CRC、自检、打印 manifest）与 `kit/deploy_card.py`（扫描可移动盘 → 校验 8.3 → `tmp + os.replace` 原子写 → 时间戳备份 → `manifest.json` 含 SHA-256 → `--revert` 删除）。
4. **负向测试（必须全过才上机）**：文件截断、翻 1 bit、改 `fw_ver`、删文件、连续两次坏包、好包正常加载。用现有 unicorn 回归跑，断言"坏包 → 原厂路径且不写任何 hook"。
5. **真机最小验证**：一张好卡 + 一张故意截断的卡，各开机一次，确认后者行为与原厂一致、`NOVAHOLD.LOG` 不产生或明确记录 refuse。

**验收标准**：删掉卡上文件开机 = 原厂；坏卡连续两次开机后第三次 = 原厂（safe mode）；好卡 = NOVA 正常；全程**零新增闪存写**。

### 5.3 第二步（下一次计划刷机时，1 字节）

- 先离线定位并验证 GX9 updater 的版本比较：更新主流程在 `0x04014F80`、policy 在 `0x03F1801A`、版本字在 `0x03F60002`，但"新版本 > 当前版本"的具体比较点尚未单独确认（`[实测] reports/firmware-map` §2.6）；确认没有额外反降级/最低版本限制后再动手；
- 若成立：把 `0x03F60002` 的 `0x0154` 改成 **`0x0150`**（1.50，低于官方 1.51），让官方 1.51 能走**原生菜单**刷回，去掉对 `PLAYBACK+Q.MENU` 的依赖；
- 验收：官方 1.51 菜单刷回成功一次（有日志），再刷回 1.54 + 新 stub；动手前先用 `0x5C` 服务读块把当前 189 B 区域读回并存档（`reports/gx9-key-runbook.md`），刷后再逐字节比对。

### 5.4 明确不做

- 不为了加 CRC 再刷一次 1.54——载荷侧能做，零风险；
- 不抄 yis2014 的换公钥持久化——它自己都没做，且会换掉验签信任锚（官方签名是否还能过，未验证）；
- 不复制 `yis2014/Lumix_S5` 的代码——**没有 LICENSE**；只独立重写格式与思想；
- 不把 `PATCHES.BIN` 直接当 `GX9LDR.BIN` 的容器——它装不下代码，只能做补丁段/设计蓝本。

---

## 6. 证据清单（外部 URL + 本仓库内部证据）

### 6.1 外部

| # | 来源 | 用途 |
|---|---|---|
| E1 | https://github.com/yis2014/Lumix_S5 | 项目主页、README、目录 |
| E2 | https://github.com/yis2014/Lumix_S5/blob/main/INTEGRATION_ARCHITECTURE.md | 三层架构、"最小化持久化引导（规划中）"、阶段 0–3、地址表 |
| E3 | https://github.com/yis2014/Lumix_S5/blob/main/sd_toolkit/README_交接与使用说明.md | 机身侧 Loader"待真机阶段 2 联调"、LMLX 头/条目/护栏、FS API、挂载候选点 |
| E4 | https://github.com/yis2014/Lumix_S5/blob/main/sd_toolkit/patch_format.py | 24 B 头 + 8 B 条目、CRC32、禁写区、`expected_orig`、`verify_against_program_bin` |
| E5 | https://github.com/yis2014/Lumix_S5/blob/main/sd_toolkit/sd_manager.py | 原子写、时间戳备份、manifest/SHA-256、revert、官方固件拷卡 |
| E6 | https://github.com/yis2014/Lumix_S5/blob/main/sd_toolkit/profiles_v29.json | 3 个档案、19 半字、状态（真机 RAM 级 / 待联调） |
| E7 | https://github.com/yis2014/Lumix_S5/blob/main/analysis/低地址Reset加载跳转CFG_20261119.md | `0x800003C4` 交接点、低地址启动链、无 NAND/AES |
| E8 | https://github.com/yis2014/Lumix_S5/blob/main/analysis/S5_持久化与扩展路线可行性_20261119.md | "持久化跳过验签：很低"、证据分层、停止条件 |
| E9 | https://github.com/LumiMod/Luminol | 套件：一次刷底座、SD 插件、safe_mode、MIT |
| E10 | https://github.com/LumiMod/Luminol/blob/main/docs/user/install-and-rescue.md | 版本 0x0300/0x0200、`2.9>2.0` 原生回滚、EEPROM 512 KiB 备份、safe_mode、通道 4、`MC801e.upd` 红线 |
| E11 | https://github.com/LumiMod/Luminol/blob/main/loader/s5_devkit_loader.c | Stage-1 触发点、A:/B: 8.3 路径、32 B 头、CRC、BootGuard（MAX_FAILS=2） |
| E12 | https://github.com/LumiMod/Luminol/blob/main/docs/reference/abi-v3.md | S5DK 32 B 头字段、S5P3 插件头、Stage-1 熔断语义 |
| E13 | https://github.com/LumiMod/Luminol/blob/main/docs/design/v3-architecture-rfc.md | Stage-1 1,160 B、8 KiB 门禁、内存布局、145 ms |
| E14 | https://github.com/LumiMod/Luminol/blob/main/README.md | "仅需一次刷入底座固件，免刷机 SD 卡插件加载"、分区差异、退回原厂 |
| E15 | https://github.com/Lucas-Qh-Lai/lumix-s5-all-in-one | 薄底座真机刷入、`S5_MOD.BIN` 62,156 B、官方 updater 可能重写 loader1/2/3 的警告 |
| E16 | https://github.com/rileydeacon/s5-unlocker | 纯 RAM 19 半字、拔电池还原 |

### 6.2 本仓库内部（只读引用，未改动）

- `reports/firmware-map-2026-12-09.md` §2.4：189 B / 4 处明细；§2.6 验签策略；§2.7 三键入口未改。
- `reports/loader-stub.md` §0/§1.1：stub 152 B、`tries++`、`blx base+9`、尾调 `0x0407C8EE`。
- `reports/firmware-delta-1.54.md`：program 段 9,895,936 B 只差 189 B。
- `reports/collab-2026-12-08.md` §1：stub 行为、`GXLD` 校验、硬编码入口。
- `reports/nova-hold.md`：`NOVAHOLD.CFG`/`HOOKDRAW.CFG` 回退逻辑。
- `port/gx9/loader_gx9.S`：stub 的寄存器契约与尾调设计。

---

## 7. 未找到 / 不确定（明确列出，避免下游引用幻觉）

1. **未找到**名为 `Panasonic/Lumix_S5` 或 `Panasonic/Lumix-S5` 的 GitHub 仓库（API 404）；线索里的名字实际是 `yis2014/Lumix_S5`。
2. **未找到**任何机身侧读取 `PATCHES.BIN` 的实现（yis2014 仓库、fork、issue 均无）；其"阶段 2/3"没有公开完成记录，提交停在 2026-11-25。
3. **未找到** `LMLX` 作为独立项目/库的任何仓库（搜索只命中无关同名用户）；它是文件 magic。
4. **未找到** yis2014 的 LICENSE 文件；按默认版权，不能复制其代码。
5. **不确定**：Luminol 底座的真机验证程度。文档给出完整真机部署/救砖流程，QEMU `pvc03v` + CI 有记录，但仓库内**没有公开真机日志、没有 release 二进制**；引用时应写"文档提供真机流程"，不要写成"已真机验证"。
6. **不确定**：GX9 updater 是否接受"当前版本 1.50 → 官方 1.51"；这需要按 §5.3 离线验证，不能仅凭 S5 的 `2.9>2.0` 类推。
7. **不确定**：我们 `loader_status` 的 32 B 在断电/暖重启后的保持语义（stub 每次开机写 `tries++`，但 `boot_ok` 字段是我们新增的）；上机前需确认该区域确实可写且不会被固件清零。
8. **未验证**：`PATCHES.BIN` 的 `fw_version` 在 S5 机身端是否真会强制比对——因为机身端 Loader 不存在，这条只能算设计意图。

---

## 8. 一句话给主线程

> **项目存在（`yis2014/Lumix_S5`），但"一次性最小引导"只是它的路线图；把同一架构做到工具链可交付的是 MIT 的 `LumiMod/Luminol`（1,160 B Stage-1 + 按键触发 + 32 B 头/CRC + 2 次失败熔断 + 版本 2.0 原生回滚）。我们不用再刷闪存：把"自描述 + 载入前校验 + 连续失败熔断"放进 `GX9LDR.BIN`，坏包直接 return，stub 会尾调原厂函数——这是当前性价比最高、风险最低的一步。**
