# Lumix 固件研究仓库调研（2026-12-09）

> 研究对象：`flickering-star/lumix-firmware-research`（重点）+ `frxncyyy/nova` 的 GX9 相关讨论。
> 方法：GitHub API + `raw.githubusercontent.com` 按需取文件，**未 clone**；只新建本报告，未改仓库代码/台账/卡包。
> 说明：地址级逐条核验已经由 [`lfr-gx9-mining.md`](lfr-gx9-mining.md)（163 条锚点：73 verified / 85 partial / 5 refuted）和 [`menu-injection-2026-12-09.md`](menu-injection-2026-12-09.md) 做过。本报告不重复逐地址判定，重点回答四个问题：**这个仓库到底有没有 GX9、有没有能直接用的东西、上游 NOVA 对 GX9 什么态度、对我们三个重点怎么落地**。

---

## 0. 一句话结论

**有，而且比 README 的自我定位多得多。** `lumix-firmware-research` 的 tree 里 **301 / 1287 个文件路径含 `gx9`**（23%），覆盖 GX9 1.4/1.5 的 UPD 结构、解密/签名、policy、settings 服务、USB 读写、启动 scatter、SD LUT 插件 loader/hook/cache，甚至 Dual I.S. 2 的协处理器研究。但它**不是 GX9 自定义固件**：作者明确说 unmaintained、代码是 chatbot 写的、没有 GX9 AHX/flash writer/整机备份，GX9 只做 policy + LUT 两类 delta。

**能直接用的东西是有的**，按价值排序：UPD 结构与认证的独立复算材料、GX9 settings 服务映射（0x34/0x35/0x37/0x38/0x3e）、USB 绝对半字读写 0x9b/0x9c + 1 KiB 块读 0x5c 的协议、flash 读 API 家族（0x041FFECA/0x041FFECE）与固定库 128 KiB 路径、SD 插件 hook/loader/cache 的可靠性写法、启动 scatter 的 0x05EB0000 数据块。**不能直接拿**：它的地址常量（1.4/1.5 混用）、它的 app（GX9 只做 policy+LUT）、它的 GM 式 EEPROM 文本解析器（不能直接用于 GX9）、它的 Linux/APU 研究。

**上游 NOVA 对 GX9 的态度：没有支持、没有计划、issue 也没回；但 README 明确邀请社区自己移植，并说“开始所需的一切都在仓库里”。** issue #10（"gx9 please"）只有 3 条 +1，issue #5（"Any plan to support gx9?"）只有 1 条 +1，均无 maintainer 回复；6 个 PR、6 个 commit 里没有 GX9。真正有价值的是它代码里的 `nm_set` / `natmenu` / `unhook` 三套模型——那才是我们“设置生效 / 菜单注入 / 可靠性”的正解参考。

---

## 1. `flickering-star/lumix-firmware-research` 是什么

### 1.1 定位与活跃度

- 仓库：[github.com/flickering-star/lumix-firmware-research](https://github.com/flickering-star/lumix-firmware-research)
- 自述：*"Unmaintained Lumix firmware research: GM1/GM5 service USB, update authentication, native emulation and a tested GM5 language unlock. No contributions or support."*
- 2026-10-26 创建，2026-12-06 最后 push，2026-12-09 仍有元数据更新；14★ / 3 forks；Python；**无 license**；约 12.2 MB / 1287 个文件。
- 最新 release：[updater-v0.2.16](https://github.com/flickering-star/lumix-firmware-research/releases/tag/updater-v0.2.16)，提交信息就是 *"Release updater 0.2.16 with GX9 plugin delivery and previous GM5 LUT target"*（[commit bc774f25](https://github.com/flickering-star/lumix-firmware-research/commit/bc774f25)）。2026-12-06 还有一次大整理：*"Organize research source and replace progress logs with current guides"*（[commit f7fe83c5](https://github.com/flickering-star/lumix-firmware-research/commit/f7fe83c5)）。
- README 开头有一段很重要的自曝（[README.md#L3-L6](https://github.com/flickering-star/lumix-firmware-research/blob/main/README.md#L3-L6)）：

  > **AI slop warning:** All original project code was written by a chatbot.
  > Flashing Panasonic cameras is risky because recovery options are limited.
  > No independent GM1/GM5 processor-ROM recovery procedure is validated here;
  > a bad update can leave a camera unusable.

  这句话决定了用法：**把它当“第二来源/假设集/证据回执”，不要当生产代码直接跑。**

### 1.2 支持机型（官方口径）

[`docs/models/README.md`](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/models/README.md) 的兼容表：

| 机型 | 公开 app profile | 资料入口 | 说明 |
| --- | --- | --- | --- |
| GM1 | `0110`, `0111` | [gm1.md](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/models/gm1.md) | updater、LUT、语言；GM 系有 AHX 恢复路线 |
| GM1S | `0106` | [gm1s.md](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/models/gm1s.md) | 独立布局；无经审核的官方更新源，用本机备份 |
| GM5 | `0110`, `0111` | [gm5.md](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/models/gm5.md) | updater + AHX 恢复；23-cell 实验被排除 |
| **GX9 / 日版 GX7MK3** | **新 app 候选仍私有** | [gx9.md](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/models/gx9.md) | **只做 1.5；policy 1；无 AHX；无 flash writer** |
| GH2 | 无 GM app profile | [gh2.md](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/models/gh2.md) | 研究参考，不是安装目标 |

**没有 GX85 / GX80。** 我用 tree 精确统计：`gx85`、`gx80` 路径各 **0** 条；`gx9` 路径 **303** 条（301 个文件）。所以“Lumix 系列（不只 GX9）”这个说法要修正：它是 **GM 系为主、GX9 为辅、附带 GH2/TZ6/FZ30 参考**，恰好不含 GX85/GX80。

[`docs/models/README.md`](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/models/README.md) 还有一句很适合我们移植时引用：

> Displayed versions and a shared USB ID do not establish compatible layouts. Function offsets, keys, settings banks, backing pools and update policy must be established independently.

[`docs/development/porting.md`](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/development/porting.md) 说得更直接：

> A matching UI, displayed version or USB PID is not evidence that addresses, layouts or core ownership match.

这正好解释了我们为什么不能把 GX80 NOVA 的地址表直接套到 GX9。

### 1.3 质量与可信度：证据很硬，结论要复核

**优点：**

- `research/evidence/` 下的 JSON 不是“我试了可以”，而是带 **输入 SHA-256、native 指令数、调用次数、负控制、限制** 的回执。例如 [`gx9-update-authentication.json`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/firmware/gx9-update-authentication.json) 明确列了原始包/改一字节/改签名/漏描述符等正负控制。
- `docs/guides`、`docs/models`、`docs/reference`、`research/evidence` 分层清楚；`tools/run.py` 有工具目录和兼容启动器。
- 对“未建立/未验证”的边界写得比较诚实：没有 GX9 AHX、没有完整 USB flash 流程、没有完整模拟器、没有 Dual I.S. 2 升级。

**缺点/风险：**

- **代码是 AI 写的、仓库 unmaintained、无 license**。README 自己这么说，不是我在黑它。
- **1.4/1.5 地址混用**。`docs/reference/firmware/authentication.md`、`apps/lumix_updater/gx9.py` 等以 1.5 为主；`research/evidence/firmware/gx9-update-route-controls.json`、`gx9-policy-persistence.json` 的 `program_sha256` 却是 1.4（`1ea24a84...`）。我们的 [`lfr-gx9-mining.md`](lfr-gx9-mining.md) 已经量过：163 条里 19 条不是 1.5 精确入口/值，5 条直接对不上。
- 2026-12-06 的目录重构后，部分文档里的路径/行号已过期；旧脚本仍按扁平树假设写死路径。
- `docs/guides/known-issues.md` 自己列的 GX9 问题（Quick Menu flicker、power-cycle 间歇激活）说明他们的 GX9 交付也不是“稳定”。

**用法建议：** 把它的每个地址/常量当“待复核的候选”，用我们自己的 1.5 明文 + Ghidra 复算；把它的每段解释当“假设”，用真机只读 dump 验证。不要直接 `python tools/run.py ...` 跑它的一堆脚本——很多脚本需要私有输入，且部分只对 1.4 成立。

---

## 2. GX9 内容清单：哪些和我们重合、哪些互补

### 2.1 UPD 结构 / 解密 / 认证（重合，但可以互相验算）

**他们的 GX9 口径**（[`docs/models/gx9.md`](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/models/gx9.md)）：

- 只针对 **GX9 / 日版 GX7MK3 firmware 1.5**；日版文件名 `GX7M3V15.bin`，全球版 `GX9__V15.bin`；两者 startup 都用 `MC282.upd`。
- 修改更新用 **policy 1**，与 GM 相反。live service 地址 `83f1801a`，对应 `eep_fix + 1801a` 与 `program + 9801a`。**program shadow 和 stored fixed bank 都要管**，native bank reload 会把只改 program 的 policy 覆盖回去。
- 官方包 **36 条目录记录、35 条非空**；显式包含 `loader1/2/3`、postboot 组件、Linux 组件、EEPROM/default banks。
- **"The GM raw-NOR/AHX layout is not a GX9 profile. No GX9 AHX route is established."**（同页）

**具体结构**（[`apps/lumix_updater/gx9.py`](https://github.com/flickering-star/lumix-firmware-research/blob/main/apps/lumix_updater/gx9.py#L79-L90)）：

```python
raw[:4] == b'UPD\0'
raw[12:24].rstrip(b'\0') == b'MC282'
len(raw) == 102_538_240
crc32(raw[512:]) == u32 at 0x40
u32 at 0x2e8 == 36
record i at 0x2ec + i*92
struct.unpack('<12s4I32s16s16s')
# name, relative_offset, size, destination, flags, sha256(plaintext), iv, unused
component_offset = relative_offset + 512
flags == 3 -> AES-128-CBC with five rounds; flags == 2 -> plaintext
```

**认证**（[`docs/reference/firmware/authentication.md`](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/reference/firmware/authentication.md)）：

- 签名在文件 `0x220`；被签范围从 `0x2a0` 起：`0x4c + 36 × 0x5c = 3,388` 字节，到 `0xfdc`（exclusive）。
- 曲线 **NIST P-256**；公钥点/签名整数按 **little-endian** 存储；native verifier 还把 SHA-256 输出当 little-endian 整数，所以 OpenSSL 复算要反转 32 字节 digest。
- native 路径：`0x040275da` hash 被签范围 → `0x04027830` 调 SHA-256 wrapper `0x0402ca74` → `0x0402784a` 调签名 wrapper `0x0402af82` → `0x0402afd2` 调 ECDSA `0x0402b82a` → 成功检查点 `0x04027858`。
- policy 半字 `0x03f1801a` 也被测试；官方/运行时为 0 时走签名路径。AES key 被 scatter copy 到 `0x05ed1c28`。
- 1.4/1.5 公钥描述符不同：1.4 是 `0x04622bac → 0x04622b6a`，1.5 是 **`0x04622c40 → 0x04622baa`**；公钥 64 字节 SHA-256 都是 `9f1c0f68...`。我们的 [`lfr-gx9-mining.md`](lfr-gx9-mining.md) 已经独立复算过这个 1.5 新址。

**能用来做什么：**

1. 交叉验证我们的 UPD parser/decryptor：36 条记录、92 字节、`relative+512`、flags 3/2、SHA-256 明文、CBC IV，这些常量可以直接对。
2. 交叉验证我们的签名理解：被签范围 3388 字节、little-endian、P-256、公钥点 SHA，这些是独立的第二来源。
3. 用它的组件表核对我们的 `03_program.bin` 等组件哈希；`gx9-v15-decoded.json` 里 35 个非空组件的 plaintext SHA-256 是一份现成对照表。
4. 理解 policy 1 的持久化：他们明确说“USB policy 改的是 live RAM，不保证断电后仍在”；持久化必须同时动 program shadow 和 `eep_fix`。

**注意：**

- `gx9_update_auth_verify.py` 的 `PROGRAM_SHA`、`BASE`、`POINT`、`REFERENCE` 全是 **1.4**；直接在 1.5 上跑会失败/对不上，必须先按我们 `lfr-gx9-mining.md` 的 1.5 新址改。
- 同一仓库里 GX9 AES key 槽出现两个写法：`gx9_update_decode.py` / `gx9-v15-decoded.json` 用 `program+0x8D0284`（服务 `0x84750284`），而 `apps/lumix_updater/models.py` 的 DMC-GX9 profile 用 `key_page=0x84750000, key_offset=0x2c4`（服务 `0x847502C4`）。两者不可能同时是同一个 16 字节 key 的同一份；要么是双副本，要么是常量错位。**抄 key 偏移前必须用 16 字节 SHA-256 复核。**
- 仓库不提供 key、不提供官方固件、不提供整机备份。

### 2.2 EEPROM / 出厂校准 / NAND（部分互补，关键在“第二来源”的边界）

**GM 侧（不是 GX9）：**

[`docs/reference/firmware/eeprom.md`](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/reference/firmware/eeprom.md) 讲的是 **GM service 文本导出**，不是整片 flash：

| 文件/区域 | words | 代表字节 |
| --- | --- | --- |
| `GM1U.TXT`，area `0x10` / UPDATE | 2000 | 16,384 |
| `GM1F.TXT`，area `0x20` / FIX ADJUST | 4000 | 32,768 |

- 这是 **48 KiB**，既不是完整 384 KiB GM settings/data tail，也不是完整 32 MiB recovery image；没有独立 checksum/footer；相机导入校验是另一个问题。
- `research/scripts/firmware/eeprom_inspect.py` 能解析这种 `EEPROM DATA INFORMATION` 文本，但它只认 **GM 式的文本格式**：area `0x10`/`0x20`、type ROM、16-word 行、count 必须是 16 的倍数且 ≤ `0x10000`。**GX9 的 area `0x10` 是 16,385 words（不是 16 的倍数），会被它拒绝；area `0x21/0x22` 也不支持。**
- [`docs/guides/backup-recovery.md`](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/guides/backup-recovery.md) 明确写：32 MiB GM backup 是 GM 功能，**不是 GX9 backup procedure**。

**GX9 侧（真正有用的）：**

[`research/code/firmware/decompiled/gx9_native_service_settings.c`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/firmware/decompiled/gx9_native_service_settings.c) 给出了完整的 settings 服务映射：

| area | 目标 shadow | 说明 |
| --- | --- | --- |
| `0x10` / `0x11` | `0x03EA0000` | USER live shadow；A 的实时设置 |
| `0x21` | `0x03EE0000` | adjustment shadow |
| `0x22` | `0x03F00000` | fixed shadow；policy 就在 `0x03F1801A` |
| `0x60`–`0x63` | — | 直接拒绝 |
| 其他 | `0x06126B28` | 3072 words 的 fallback buffer |

- opcode **`0x34`**：写一个 halfword 到选定 shadow；`0x35`：读一个 halfword。**`0x34` handler 只写 RAM shadow，不调用任何 raw-storage writer / settings-commit**（源码注释原话："No raw-storage writer or settings-commit call occurs in this handler."）。
- **注意写边界有分歧：** 我们自己的 [`usb-handlers.md`](usb-handlers.md) 静态分析看到 `0x34` 写路径有 `idx < 0xC00` 的硬上界；LFR 的 research C 写的是 area `0x10/0x11/0x21/0x22` 按 capacity、其他 3072。两者至少有一个不完整；**先用 `0x35` 读、`0x38` 读确认目标索引在可读范围，再写**，不要假设 LFR 的 capacity 一定适用于 `0x34`。
- **读边界也别信单一静态结论：** 我们 `usb-handlers.md` 说 `0x35` 也是 `idx < 0xC00`，但 [`gx9.py`](https://github.com/flickering-star/lumix-firmware-research/blob/main/apps/lumix_updater/gx9.py#L21-L25) 的 shadow policy read 用的就是 `0x35` + index `0xC00D` + area `0x22`（字节 `08 00 ff 35 0d c0 22 00`），而且它要过 app 的 policy 校验；[`gx9-buffer-reads.json`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/usb/gx9-buffer-reads.json) 的 area `0x10` 也实读到 16,385 words（最高采样 `0x4000`）。所以 **`0x35` 不受 `0xC00` 限制**；以实测/容量为准。
- 有一个受保护地址 **`0x03EB5C28`**：`0x34` 会**跳过写入但仍回 success ACK**。不要把 ACK 当写入成功。
- [`gx9-usb-settings-static.json`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/usb/gx9-usb-settings-static.json) 独立确认：`0x10/0x11 → 0x03EA0000`、`0x21 → 0x03EE0000`、`0x22 → 0x03F00000`、fallback `0x06126B28` 3072 words、protected `0x03EB5C28` 跳过但 ACK、**shadow write 不触发 flash program / bank commit**。
- [`gx9-buffer-reads.json`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/usb/gx9-buffer-reads.json) 的实测：area `0x10` 完整 **16,385 words = 32,770 B**；area `0x20` 完整 **3,072 words = 6,144 B**（`0..0xbff` accepted，`0xc00` rejected）；area `0x20` 的 index 0 在两次读之间会变（说明它不是稳定快照）。
- 另外 opcode **`0x38`** 是“stored-bank read view”（10/11/20/21/22 走原始存储读 API），**`0x3E`** 是 bank-block read（1 KiB/8 KiB 两条路，1 KiB 只 copy selector 0/1/2）。这两个是比 `0x35` 更接近“存储里的值”的读法。
- 补一条我们自己的静态确认（[`usb-handlers.md`](usb-handlers.md)）：`0x38` 的 stored-bank 读把 area `0x10→0x40DA0000`、`0x11→0x40DC0000`、`0x20/0x21→0x40DE0000`、`0x22→0x40E00000`，再经 `0x041FFECE` 拷到 RAM `0x193D6800`。所以这几个 bank 有**可读路径**；但没有公开的备份格式/校验/恢复流程，读出来只是原始字节，不等于可安全回写。
- **未找到 GX9 的完整 EEPROM 文本导出格式、完整校准分区备份流程、整片 NAND dump 流程。** GX9 侧能确认的是 `eep_fix` 固定库（128 KiB）和几个 settings shadow，不是“整片 128 MiB NAND”。

**NAND / flash 容量：**

- [`gx9-buffer-reads.json`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/usb/gx9-buffer-reads.json) 的 `manual_flash_labels`：手册 `DSC1803005CE` / `IP6001`，page 66 写 **NOR FLASH ROM/1G-bit**，page 68 写 **NAND FLASH ROM/1G-bit**，容量 **134,217,728 B = 128 MiB**；`flash_type_conflict_resolved: false`，`cpu_address_map_established: false`。**NOR/NAND 的手册自相矛盾，别把“1G-bit”直接当已知 NAND 几何。**
- rootfs 里有 `/dev/mtd0..3`、`/dev/mtdblock0..3`，kernel cmdline `root=/dev/mtdblock0 slram=slram0,0x93100000,+0x00400000,slram1,0x93500000,+0x00900000`；这是 Linux 侧 MTD/slram，不是 ThreadX 的 NAND 分区表。仓库**没有**公开 MTD 分区大小/标签表。

**flash 读 API 家族（第二来源的关键）：**

- 文档/证据写的是 **`0x041FFECA`**：`gx9-policy-persistence.json` 用它把 **128 KiB fixed bank** 从 `0x40E00000` 读到 `0x03F00000`，256 个 512 B sector（扇区 `0x7000..0x70FF`），native entry `0x0426AD4E`，bank_id 3，虚拟 flash source `0x40E00000`。**1.5 的真入口是 `0x0426AD3E`（`10 b5` = `push {r4,lr}`）；文档地址 `0x0426AD4E` 在它 +0x10，落在函数内部。**
- 文档/证据写 sector 写 wrapper 是 **`0x041FFD96`**（`gx9-update-route-controls.json` 的 `sector_wrapper`）。
- 我们自己的 1.5 明文（[`lfr-gx9-mining.md`](lfr-gx9-mining.md)）已经修正：真正的 Thumb 入口是 **`0x041FFECE`**（`push {r4-r10,lr}` = `2d e9 f0 47`）和 **`0x041FFD9A`**（`push {r4,r5,r6,lr}` = `70 b5`）；文档地址 `0x041FFECA`/`0x041FFD96` 正好是入口前 4 字节的上一条 ARM 指令。**我这次又用 `out/gx9_dec/03_program.bin` 复核了一遍，字节完全对得上：**

  ```text
  0x041FFECA: 00 20 82 e5  2d e9 f0 47 ...   # 前 4B 是 ARM 指令，+4 才是 Thumb 入口
  0x041FFECE: 2d e9 f0 47 ...               # push {r4-r10, lr}
  0x041FFD96: 20 46 86 e6  70 b5 ...        # +4 才是入口
  0x041FFD9A: 70 b5 ...                     # push {r4-r6, lr}
  ```

  **结论：** 第三方给我们的 `0x041FFECE` 不是孤证。LFR 的 `0x041FFECA` + fixed-bank 128 KiB 路径是**独立的第二来源**，但它的地址偏 4 字节；我们自己的 1.5 明文把入口钉到 `0x041FFECE`。两者合起来是强旁证。**但这仍然只是 flash 窗口读**（我们 `reports/usb-handlers.md` 记录该驱动入口把源地址限制在 `0x40000000..0x470C0000`，约 118 MB），**不是“任意 NAND 页/坏块级读”**；它能否读整片 128 MiB、能否读校准区，仓库没有证明。

**第二来源的结论（重要）：**

- ✅ 有：`0x041FFECA`（文档）↔ `0x041FFECE`（1.5 真入口）的 flash 读 API 家族、fixed bank 128 KiB 路径、sector 写 wrapper `0x041FFD96/0x041FFD9A`。
- ✅ 有：不依赖 NAND 函数的替代读法——`0x35`/`0x38`/`0x3E`/`0x5C`。
- ❌ 没有：GX9 完整 EEPROM/校准分区备份流程；整片 NAND dump；`0x041FFECE` 的逐字节语义文档（它只被证明用于 fixed bank / flash 窗口读）。
- ⚠️ 注意：`0x041FFECE` 的源地址边界 `0x40000000..0x470C0000` 意味着它读的是**映射到该窗口的 flash 内容**；“NAND 逻辑读”这个叫法可以，但不要外推成“任意 NAND 地址”。

### 2.3 设置 / 菜单结构（设置强、菜单弱）

**设置：强。** 见 §2.2 的 area 映射 + opcode `0x34/0x35/0x37/0x38/0x3E`。另外 [`docs/reference/usb/commands.md`](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/reference/usb/commands.md#L216-L222) 给了 GX9 的字段级说明：

| opcode | 请求 | 回复 | 语义 |
| --- | --- | --- | --- |
| `0x34` | LE16 word index f4；LE16 value f6；area f8 | `01/status00` 或 `03` | 写 settings RAM shadow；area `0x10/0x11` user、`0x21/0x22` fixed；`0x60..0x63` 拒绝；`0x03EB5C28` 跳过但成功 |
| `0x35` | LE16 word index f4；area f6 | `36/LE16` 或 `01/03` | 读 settings RAM shadow；同样的 area 规则 |
| `0x37` | 无参数 | 延迟回复 | 请求 **deferred action 7**；GX9 consumer 把消息留在 `0x05EC7004`，调 `0x0409F4A4`，**不提供 save completion** |
| `0x38` | LE16 word index f4；area f6 | `36/LE16` 或 `01/03` | stored-bank read view（10/11/20/21/22）；其他 area 0 words |
| `0x3E` | f1 page；f4 view 0/1/2 | `05/class01` 或 `class03` | bank-block read；1 KiB 路只 copy 0/1/2；8 KiB 路 copy 整个 base |
| `0x5C` | LE32 start f4；LE32 end f8；f12 copy width | `05/class01` 固定 1024 B | 读 CPU 地址区间；f12=0 按 word，非 0 按 halfword；本地循环没有 1 KiB 请求上限 |

**菜单：弱，只有“数据块”线索，没有表模型。**

- [`gx9-filesystem-inventory.json`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/firmware/gx9-filesystem-inventory.json) 的 GX9 rootfs1 里有 **`/etc/menuxml/MC282_allmenu.xml`，195,122 B**。这是 Linux 侧菜单 XML 的文件清单，**内容没有公开**；它可以作为“菜单标签/ID 对照”的线索，但不是 ThreadX 的 `0x05EB0000` 菜单表。
- [`gx9-update-route-controls.json`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/firmware/gx9-update-route-controls.json#L378-L383) 的 `startup_scatter` 给了 **`0x5EB0000`** 这个块：`source 0x472E65C → destination 0x5EB0000, bytes 167292, helper 0x3E800C8, destination_sha256 8a3abc...`。这是 **1.4** 的 program（`program_sha256` 是 `1ea24a84...`）。
- 我们的 [`menu-injection-2026-12-09.md`](menu-injection-2026-12-09.md) 已经证明：1.5 的同一条记录是 **`0x0472E69C → 0x05EB0000`**，长度/helper 相同，源地址 **+0x40**；页 `0x15` = `0x05EB9660` 有 23 个全零空槽 + `{F7,4,1,0}` + 终止符，正好是 My Menu 的 23 个预分配槽。**这个信息是 LFR 没给的，是我们自己的。**
- LFR **没有** GX9 的页表基址、行 ID 空间、值表指针、`MenuRefreshStates` 地址、注入工具。它只给了“启动时 0x5EB0000 整块从 program 模板 memcpy”这一条关键事实。

**所以：菜单结构不要向 LFR 要；向它要的是“0x05EB0000 是 initialized data、开机被 scatter 重写”这个约束。** 表语义用我们自己的 `menu-injection` + 上游 NOVA 的 `natmenu` 模型。

### 2.4 NOVA / 自定义固件注入与 hook（互补，而且是最接近我们的东西）

LFR **没有** NOVA 集成、没有任意代码注入、没有 flash writer。但它有一套 **GX9 1.5 的 SD LUT 插件框架**，是我们“卡载荷 + 一次性钩子”最接近的公开参考：

1. **Hook 写法**（[`gx9_plugin_hook.S`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/patches/gx9-luts/gx9_plugin_hook.S)）：
   - `push.w {r0-r12,lr}`；`mrs r0,apsr`；`push {r0,r1}`；调 bootstrap；恢复 APSR；`pop.w {r0-r12,lr}`；`ldr.w pc,.Loriginal` 尾跳原函数（`0x03F78571`）。
   - 注释明确："No boot routine is moved or replaced. Its final transfer invokes the original function with its original inputs/LR."
   - 另有 [`gx9_plugin_fixed_hook.S`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/patches/gx9-luts/gx9_plugin_fixed_hook.S)：固定入口、不依赖配置，作为激活失败时的 fallback。

2. **跨核 I-cache**（[`gx9_plugin_cache.c`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/patches/gx9-luts/gx9_plugin_cache.c#L26-L38)）：
   - 范围按 64 B 对齐（原生 helper 的循环不保证对齐，首尾 partial line 也要算）。
   - 先 `dsb sy`；调原生 `0x0432688C(address,bytes)`；再 `dsb sy`；调原生 `0x043269A0()`；然后 `mcr p15,0,r0,c7,c1,0`（ICIALLUIS）+ `dsb sy` + `isb sy`。
   - 注释："Other cores must not execute/publish this image before the completion barrier; this does not stop peers or quiesce their DMA." 这句很重要：**ICIALLUIS 只保证 instruction cache 失效，不保证别的核不在跑旧代码，也不保证 DMA 停了。**
   - 我复核了 1.5 明文：`0x0432688C` = `30 40 2d e9`（`push.w {r4,r5,lr}`），`0x043269A0` = `04 e0 2d e5`（`str lr,[sp,#-4]!`），都是合法 Thumb 入口。

3. **Payload 自校验**（[`gx9_native_plugin_loader.c`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/patches/gx9-luts/gx9_native_plugin_loader.c)）：
   - 64 字节头：magic `0x53395847`（`GX9SD001`）+ `0x31303044`、version 2、header size 64、payload bytes、entry offset、flags、CRC32、reserved。
   - 检查：flags ≤ 1；payload ≥ (flags ? 2 : 4)；entry ≤ payload - (flags ? 2 : 4)；entry 对齐；reserved 全 0；目标地址对齐；staging/workspace/loader/API 互不 overlap；ABI/profile/flags 对；只读 open（`0x0401`，不 create/truncate/append）；CRC32 通过后才 `code_sync` + 进入；**进入前关闭文件**（"Never leave a file open across it"）。
   - 这是“载荷自校验”的现成清单，可以直接照抄检查项。

4. **native 文件/驱动绑定**（[`gx9_plugin_platform.c`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/patches/gx9-luts/gx9_plugin_platform.c)）：
   - native 文件 API：`0x040EBB49`(parse) / `0x0409A0A5`(open) / `0x03FEF621`(read) / `0x04098137`(close)。
   - `0x040EBC85`(card_present) / `0x04177B0F`(drive ready) / `0x04179D07`(prepare)；drive `0x18DCD3D8`。
   - layout guards：`0x04027808`、`0x040279B4`、`0x04200494` 三个字面量必须匹配，否则拒绝。
   - 这组文件 API 已由我们 [`lfr-gx9-mining.md`](lfr-gx9-mining.md) 在 1.5 Ghidra 里逐条命中（parse 0x040EBB48 80 B、open 0x0409A0A4 402 B、read 0x03FEF620 220 B、close 0x04098136 318 B）。

5. **policy 切换的 cache 写法**（[`gx9_policy_toggle_plugin.c`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/patches/gx9-luts/gx9_policy_toggle_plugin.c)）：
   - 写 `0x03F1801A` 后 `dsb sy; mcr p15,0,<addr>,c7,c10,1; dsb sy`（DCCMVAC，clean D-cache line by MVA）。
   - 前置检查：`0x04027808 == 0x8B40486A`、`0x040279B4 == 0x03F18000`、`0x04200494 == 0x1651F240`；不匹配就拒绝。
   - 这只是一个 emulator 集成测试，不是持久化方案。

6. **交付边界**：0.2.16 同时有 baked 和 SD plugin；**SD plugin 推荐**，但 baked Quick Menu 会 flicker，两种交付都可能 power-cycle 后间歇激活失败；没有自动迁移；没有 flash writer / plugin installer 暴露给用户。

**结论：** LFR 的插件框架不是“通用注入”，是 LUT 专用的；但它的 **hook 寄存器保存、64 B I-cache 对齐、ICIALLUIS、64 字节头 + CRC + overlap 检查、只读 open、进入前 close、layout guards** 这些写法是通用的，可以逐条搬到我们的 GX9 载荷里。**不要照抄它的 ABI 和地址**（那是它的 target/1.5 语境）。BPIALLIS 在上游 NOVA 的 `unhook`/`tramp.S` 里，见 §4.4 B。

### 2.5 已知坑清单（他们写的 + 我读出来的）

**他们自己写的（[`docs/guides/known-issues.md`](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/guides/known-issues.md)）：**

- Recording-limit removal **已撤回**：超过 30 分钟录像被报告损坏；保留原生限制。
- GM1 LUT：Import/No LUT 后有短暂彩线；opacity cache 有开销。
- GM5 cache / 23-cell 实验：**排除**在发布 payload 之外。
- 实验性 GM exFAT import：没有确认修复；后来的实验路线把相机冻住。
- 65:24：实验性；GM5 Medium/Large playback 几何仍不对。
- **GX9 baked LUT：Quick Menu 切换在 LCD/EVF 上 flicker，包括 11 个 stock style；plugin 推荐。**
- **GX9 activation：两种交付都可能 power-cycle 后间歇激活失败；plugin 不是确认的修复。**
- **GX9 startup UPD：GX7MK3 的 UP chord 是机主确认的；global GX9 chord 仍未独立确认。**
- USB firmware flashing：**没有完整的物理验证 host procedure**。
- Faster SCSI E2 backup：实际 512 B GM5 读超时。
- Dual I.S. 2：没有验证过的 GX9 升级。
- Full camera/LCD emulator：没有实现。
- Whole-firmware C rebuild：没有完成；reviewed routines 与自动 pseudocode 有差异。

**我读出来的（协议/版本层面，补充）：**

- **同仓库混 1.4/1.5**：`gx9-update-route-controls.json`/`gx9-policy-persistence.json` 的 program 是 1.4；`gx9.py`/`gx9.md` 是 1.5。1.5 的 scatter 源有 **+0x40** 漂移；key 槽也有 `0x8D0284` vs `0x847502C4` 的 +0x40 差异（哪个是 1.5 需要复核）。直接抄 1.4 偏移会错。
- **`0x70` legacy program read 会冻机**：`gx9-buffer-reads.json` 的 `legacy_program_read` 记录 request `0800ff70000000000000000000006f00` → timeout / libusb -7 / 0 字节，机主报告 frozen，后来恢复重连。**不要发这个 opcode。**
- **`0x5C` 两字节 trial 不会 copy**：header 变成 success，但请求字节和剩余 payload 不变；要 1024 B source 才会真正 copy。
- **`0x34` 的 ACK 不等于写入**：`0x03EB5C28` 被跳过但仍 success。
- **`0x37` 没有 save completion**：GX9 consumer 只 retain message + 调 `0x0409F4A4`；不能靠它判断保存完成。
- **`0x3E` 1 KiB 路只 copy selector 0/1/2**；其他 selector 可能让 payload 保持原样。
- **`0x9B` 非 0 mode 会拒绝**；`0x9C` 是 direct addressed halfword store，不走 legacy alternate-memory helper。
- **`eeprom_inspect.py` 只支持 GM 式文本**：area 0x10/0x20、16-word 行、count 必须是 16 的倍数；GX9 的 area 0x10 是 16,385 words（非 16 倍数）会被拒，area 0x21/0x22 也不支持。
- **Linux/APU 的 26,938 个内核符号不适用 ThreadX**：`gx9-kernel-symbols.json`/`gx9-linux-runtime.json` 是 Linux 3.18.18；不要拿 `_stext`/`mtd_read`/`kallsyms` 当 NOVA 地址。我们的 `lfr-gx9-mining.md` 已把 41 条 Linux/APU 锚点单独隔离。
- **`MC282_allmenu.xml` 是 Linux rootfs 的菜单 XML**，不是 ThreadX 的 `0x05EB0000` 表；别混。
- **`gx9_update_auth_verify.py` 只对 1.4 有效**；`gx9_policy_persistence_verify.py` 也是 1.4 program 的 native 控制。1.5 要改地址/哈希。
- **AI 代码 + 无 license + unmaintained**：不要把它当依赖库；引用结论时保留 URL 和哈希。

---

## 3. 有哪些值得我们直接拿来用的东西

### 3.1 一张表：能直接用 / 需要改造 / 不要用

| 东西 | 位置 | 判断 | 怎么用 |
| --- | --- | --- | --- |
| UPD 结构常量（102,538,240 / 36×92 / flags 3/2 / `relative+512` / CRC@0x40 / SHA-256 明文 / CBC IV） | [`gx9.py#L79-L90`](https://github.com/flickering-star/lumix-firmware-research/blob/main/apps/lumix_updater/gx9.py#L79-L90) | **可直接用** | 对照我们的 parser/decryptor；把 35 个组件的 plaintext SHA-256 当回归基线 |
| 认证被签范围（0x2A0..0xFDC，3388 B）、签名@0x220、P-256 little-endian、公钥点 SHA | [`authentication.md`](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/reference/firmware/authentication.md) | **可直接用** | 独立复算我们的签名验证；注意 1.5 公钥描述符在 `0x04622C40 → 0x04622BAA` |
| GX9 policy 半字 `0x03F1801A` / `0x83F1801A`、program+eep_fix 双份、bank reload 覆盖 program-only | [`gx9.md`](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/models/gx9.md) | **可直接用** | 解释为什么只改 program 的 policy 不持久；做持久化必须两边都改 |
| settings 服务映射（area 0x10/0x11 → 0x03EA0000；0x21 → 0x03EE0000；0x22 → 0x03F00000；fallback 0x06126B28 3072 words；protected 0x03EB5C28） | [`gx9_native_service_settings.c`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/firmware/decompiled/gx9_native_service_settings.c#L27-L76) | **可直接用** | 做“设置真的生效”的底层地图；先读后写，永远 readback |
| opcode `0x34/0x35/0x37/0x38/0x3E` 字段语义 | [`commands.md#L216-L222`](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/reference/usb/commands.md#L216-L222) | **可直接用** | 0x34 写 shadow、0x37 请求 save、0x38 读 stored view、0x3E 读 bank block |
| USB 绝对半字读/写 `0x9B/0x9C` + 1 KiB 块读 `0x5C` 的帧/校验和 | [`opcodes.md#L92-L93`](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/reference/usb/opcodes.md#L92-L93)、[`protocol.py`](https://github.com/flickering-star/lumix-firmware-research/blob/main/apps/lumix_updater/protocol.py) | **协议可直接用；菜单写入需真机验证** | 菜单行快速注入/回读；`checksum = sum(data[1:-2]) & 0xFF` |
| flash 读 API 家族 `0x041FFECA/0x041FFECE`、写 wrapper `0x041FFD96/0x041FFD9A`、fixed bank `0x40E00000→0x03F00000` 256×512 B | [`gx9-policy-persistence.json`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/firmware/gx9-policy-persistence.json) + 我们的 `lfr-gx9-mining.md` | **第二来源/需复核** | 证明 `0x041FFECE` 是 1.5 真入口；只用于 fixed bank/窗口读，不要外推整片 NAND |
| 启动 scatter `0x472E65C→0x5EB0000, 0x28D7C, 0x3E800C8` | [`gx9-update-route-controls.json#L378-L383`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/firmware/gx9-update-route-controls.json#L378-L383) | **可直接用（1.4），1.5 需 +0x40** | 证明 0x05EB0000 是 initialized data；1.5 模板在 `0x0472E69C`，页 0x15 模板在 `program+0x8B7CFC` |
| SD 插件 hook/loader/cache 写法 | [`gx9-luts/`](https://github.com/flickering-star/lumix-firmware-research/tree/main/research/code/patches/gx9-luts) | **可移植的模式** | 抄寄存器保存/尾跳、64 B 对齐、ICIALLUIS/BPIALLIS、64 B 头+CRC+overlap、只读 open、进入前 close、layout guards |
| native 文件 API 四件套 `0x040EBB49/0x0409A0A5/0x03FEF621/0x04098137` | [`gx9_plugin_platform.c`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/patches/gx9-luts/gx9_plugin_platform.c) | **可直接用（1.5 已由我们 Ghidra 命中）** | 卡载荷读文件；配合 `0x040EBC85/0x04177B0F/0x04179D07` |
| 上游 NOVA `nm_set` / `natmenu` | [`natmenu.h#L5-L8`](https://github.com/frxncyyy/nova/blob/main/developer/src/natmenu.h#L5-L8)、[`#L112`](https://github.com/frxncyyy/nova/blob/main/developer/src/natmenu.h#L112) | **可直接用的模型** | 排 job 给 UI task、固件自己 level-2 commit、readback/timeout/reason codes |
| 上游 NOVA `unhook` 日志式恢复 | [`unhook.h#L4-L19`](https://github.com/frxncyyy/nova/blob/main/developer/src/unhook.h#L4-L19) | **可直接用的模型** | journal + 静态表 + verify-before-restore + ICIALLUIS/BPIALLIS |
| 上游 NOVA `GX80LDR.BIN` 卡调度器 | [`port13/README.md`](https://github.com/frxncyyy/nova/blob/main/developer/tools/port13/README.md) | **可借鉴的架构** | 4 个字判版本 → 载入匹配 payload → magic → cache sync → 未知固件保持 inert |
| `gx9_update_decode.py` / `gx9_update_auth_verify.py` / `gx9_policy_persistence_verify.py` | [`research/scripts/firmware/`](https://github.com/flickering-star/lumix-firmware-research/tree/main/research/scripts/firmware) | **需改造** | 要私有 key/RAM/官方包；多数 pin 1.4；1.5 上先改地址/哈希 |
| `eeprom_inspect.py` | [`eeprom_inspect.py`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/scripts/firmware/eeprom_inspect.py) | **只支持 GM 式文本** | 别直接喂 GX9；可以借它的格式校验/字段模型 |
| Linux/APU 的 26,938 个内核符号、41 条 Linux 锚点 | `gx9-kernel-symbols.json`、`gx9-linux-runtime.json` | **不要用** | 不属于 ThreadX；我们的 `lfr-gx9-mining.md` 已隔离 |
| GX9 AHX / 整机 32 MiB 备份 / USB flash writer | 文档明确没有 | **不要用** | GX9 没有 AHX 路线；GM 的 32 MiB backup 不是 GX9 备份 |

### 3.2 最值得先落地的三组数据

#### A. UPD + 认证：拿它做“独立复算”，不要拿它当实现

把 [`gx9-v15-decoded.json`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/firmware/gx9-v15-decoded.json) 的 35 个非空组件 plaintext SHA-256 当回归表，逐条比我们 `out/gx9_dec/*.plaintext.bin`。如果全对，说明我们的解密/解析与它是同一套；如果有差异，先查 1.4/1.5 还是 flags 3/2 的路径。被签范围 3388 B 和 `0x220` 签名位置可以用来独立复算我们的 ECDSA 验证。

#### B. settings 服务 + 0x9B/0x9C/0x5C：拿它做“快速实验通道”

在不动 flash、不改卡包的前提下，可以做：

1. 用 `0x5C` 读 `0x85EB9600` 起 1024 B（服务地址 = `0x05EB9600 + 0x80000000`），确认页 0x15 的 24 行。**注意地址别名：先用已知 policy 页验证 `0x83F1801A` ↔ `0x03F1801A` 是同一处；如果 `0x85...` 不通，再试 `0x05...`，不要在未确认别名前写。**
2. 用 `0x9B` 逐 halfword 读 `0x85EB9660`，和我们 dump 对比。
3. 用 `0x9C` 写 8 字节行（4 个 halfword），写前先 `0x9B` 读、写后 `0x9B`/`0x5C` 回读；菜单关闭时写，避免半行状态被渲染。
4. 用 `0x34` 写 settings shadow（area 0x10/0x11），`0x37` 请求 save，`0x38` 读 stored view；**每一步都 readback，不信 ACK**。
5. 用 `0x35` area 0x20/0x22 读 fixed/fallback，作为 NAND 函数之外的独立校准读法。

#### C. 启动 scatter：拿它做“菜单注入的持久化边界”

LFR 的证据（1.4）和我们的 `menu-injection`（1.5）合起来给出一个硬约束：

- `0x05EB0000` 不是“普通 RAM”，是 **startup scatter 的 initialized data 目的地**；每次冷启动都会从 program 模板整块 memcpy 过来（`0x03E800C8`）。
- 1.5 的模板是 `0x0472E69C`，不是 1.4 的 `0x0472E65C`；**+0x40**。
- 页 0x15 在块内偏移 `0x9660`，所以 1.5 的模板地址是 `program + 0x8AE69C + 0x9660 = program + 0x8B7CFC`。
- 我用 `out/gx9_dec/03_program.bin` 验证：在 `0x0472E69C + 0x9660` 读到 **23 个全零行 + `{F7,4,1,0}`**；在 1.4 的 `0x0472E65C + 0x9660` 读到的是别的页（`0x0380..0x0383` 等）。**所以 1.5 必须用 +0x40 的模板地址。**
- 结论：**只在 RAM 里写 0x05EB9660，断电/冷启动必丢**；要持久化，要么在 scatter 之后每次重新注入（hook），要么改 program 模板 `0x8B7CFC` 并重建 UPD（policy 1，重算 SHA-256/CRC/签名，风险高）。

这条对“行注入”是决定性的：**先决定是 volatile（每次启动注入）还是 baked（改模板）**，不要混。

### 3.3 脚本怎么用（以及不要怎么用）

| 脚本 | 能做什么 | 限制 |
| --- | --- | --- |
| [`gx9_update_decode.py`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/scripts/firmware/gx9_update_decode.py) | 用本地 16 B key 或 pinned ARM RAM 解 36 个组件，逐个 SHA-256 校验；输出 JSON/plaintext | 需要私有 key/RAM；`key_source_image_offset=0x8D0284` 与 `models.py` 的 `0x2C4` 有冲突；不要把它输出的 key/plaintext 提交 |
| [`gx9_update_auth_verify.py`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/scripts/firmware/gx9_update_auth_verify.py) | OpenSSL 独立复算 P-256；`--native` 用 Unicorn 跑 native parser 到 `0x04027858` | **pin 1.4**（`PROGRAM_SHA`/`BASE`/`POINT`/`REFERENCE`）；1.5 要改；需要官方包 |
| [`gx9_policy_persistence_verify.py`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/scripts/firmware/gx9_policy_persistence_verify.py) | 模拟 NAND controller，验证 fixed bank reload / 256 sector 写 / policy 覆盖 | 也是 1.4 program；controller 是模拟的，不是物理 flash |
| [`eeprom_inspect.py`](https://github.com/flickering-star/lumix-firmware-research/blob/main/research/scripts/firmware/eeprom_inspect.py) | 解析/比较 GM `EEPROM DATA INFORMATION` 文本/zip | 只支持 GM 式 area 0x10/0x20、16-word 行、count 16 的倍数；GX9 的 16,385 words/area 0x21/0x22 不支持 |
| [`tools/run.py`](https://github.com/flickering-star/lumix-firmware-research/blob/main/tools/run.py) | 工具目录/兼容启动器 | 需要 clone 仓库和私有输入；我们没 clone，未运行 |

---

## 4. `frxncyyy/nova` 的 GX9 讨论与上游态度

### 4.1 issue #10 / #5：只有 +1，没有 maintainer 回复

- **#10 "gx9 please"**（2026-12-05，open）：[github.com/frxncyyy/nova/issues/10](https://github.com/frxncyyy/nova/issues/10)
  - 正文：`Request to adapt gx9🙏`
  - 3 条评论：
    - `astambl`：`adding one more GX9 to the request! :)`
    - `Muyky`：`+1`
    - `stedio`：`+1 please`
  - **没有 maintainer `frxncyyy` 的回复。**
- **#5 "Any plan to support gx9?"**（2026-12-04，open）：[github.com/frxncyyy/nova/issues/5](https://github.com/frxncyyy/nova/issues/5)
  - 正文：`Awesome work for old lumix models. I wonder would you support the gx9 model in the near future? Thanks!`
  - 1 条评论 `lmsccc`：`This is a fantastic project, and I really hope it can support the GX9. It would be amazing if it could!`
  - **没有 maintainer 回复。**

我抓取了该仓库 19 个 issue/PR 条目（其中 6 个是 PR）的全部 25 条评论：**`frxncyyy` 本人一条都没回**。所以“上游对 GX9 的态度”不能从 issue 里读——只能从 README/代码读。

### 4.2 上游的实际态度：不支持、不计划、但明确邀请你移植

- 仓库自述只支持 **GX80 / GX85 / GX7 Mark II，firmware 1.2 / 1.3**（[README](https://github.com/frxncyyy/nova/blob/main/README.md#L9-L12)、[FAQ](https://github.com/frxncyyy/nova/blob/main/site/faq.html)）。
- 6 个 PR（#7 #8 #11 #12 #16 #18）里没有 GX9；6 个 commit 里也没有 GX9；最新 commit 是 2026-11-24，之后没有 GX9 动作。
- 但 README 末尾有一段非常明确的邀请（[README.md#L309-L312](https://github.com/frxncyyy/nova/blob/main/README.md#L309-L312)）：

  > NOVA was designed and tested for the **Lumix DMC-GX80** and its regional twins, the **GX85** and the **GX7 Mark II**.
  > It is not meant for other models as it is. If you would like to bring NOVA to another Panasonic camera, please do:
  > I would be more than happy to see someone take that on, and everything you need to start is in this repository.

  **翻译：不做，但你们自己 port，我欢迎，仓库里工具都给你。** 这是“无计划、无支持、无反对”的开源态度；不是“以后会做”。

### 4.3 别的 issue 里能学到的“机型差异”坑

虽然没有 GX9，但 GX85/GX7M2 的 issue 把“同系列不同机型”的坑暴露得很清楚：

- **#1 / #11：卡文件名必须精确匹配机型。** 安装器一开始不管检测到什么机型都写 `GX80_V13.bin`，结果 GX85 相机根本不提示更新；修复是写 `GX85_Vxx.bin`。用户报告：[#1](https://github.com/frxncyyy/nova/issues/1)、PR [#11](https://github.com/frxncyyy/nova/pull/11)。
- **#2：loader 文件名也要按机型换。** GX7MK2 上把 `GX80LDR.bin` 换成 `GX7M2LDR.bin` 才能进 NOVA 菜单；否则只看到 "Nova Started" 但打不开菜单。
- **#8：日版 GX7MK2 的卡命名不同**（PR #8）。
- **#19：GX7 MK II 不能更新**（2026-12-08，open，0 评论）。
- 这些坑说明：**移植不是只改地址**。卡文件名、loader 名、区域 tag、启动 chord、模型检测，任何一项不对都会“看起来启动了但没生效”。GX9 侧对应的就是 `GX9__V15.bin` / `GX7M3V15.bin` / `MC282.upd` / `MC282` token；LFR 的 [`update-formats.md`](https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/guides/update-formats.md) 已经把这张表列出来了。

### 4.4 比 issue 更有用的：上游代码里的 `nm_set` / `natmenu` / `unhook`

这三套东西不在 issue 里，但在代码里，而且正好对应我们的三个重点。

#### A. `nm_set`：设置真的生效的正解

[`developer/src/natmenu.h`](https://github.com/frxncyyy/nova/blob/main/developer/src/natmenu.h#L5-L8) 开头就把模型说清楚了：

> Contexts: `nm_get` / `nm_available` / `nm_value_*` / `nm_string` are plain memory reads or pure firmware lookups -> any task.
> `nm_set` / `nm_open_native` / `nm_action` / `nm_refresh` / `nm_close_native` **queue work for the camera's UI task (`p_ui_call`)** and return a ticket (>0) or an `NM_E_*` error (<0). The change is visible to `nm_get` once the UI task has run the job (normally within ~30 ms).

[`natmenu.c`](https://github.com/frxncyyy/nova/blob/main/developer/src/natmenu.c#L207-L251) 的 job 细节：

- job 在 UI task 消息循环的顶层跑（GX80 hook 在 `0xa355c`，两条 message 之间），**不在 menu handler 里**，所以不会和固件菜单重入。
- 保存 menu globals `G_BLOCK 0x01F5FD80` 的 `0x28` 字节（page/item/value/level/table）。
- 设 `page=it->page_idx[0]`、`item=it->id`、`value=v`、`level=2`、`table=page_table(pidx)`，调 `l2_handler(pidx)|1`（固件自己的 level-2 commit）。
- 如果 commit 打开了固件 screen（app id 变化），**不恢复 globals**，让 screen 自己保存的 context 用；否则恢复 `0x28` 字节。
- commit 后 `nm_get` 读回；值不一致 → `NM_R_NOTAKE`；1.5 s 没跑 → `NM_R_TIMEOUT`；队列满 → `NM_R_QFULL`；hook 不可装 → `NM_R_NOHOOK`。
- `nm_set` 前置检查：item 在表内、class 是 PLAIN/APPLY、value 在值表、page_table 存在、**row state == 4**、value state == 4、不在录像、`nm_init()` 固件签名通过。
- `nm_init()` 的签名检查有一个非常重要的细节（[natmenu.c#L56-L57](https://github.com/frxncyyy/nova/blob/main/developer/src/natmenu.c#L56-L57)）：**不能把行 state（+2）算进签名**，因为 `MenuRefreshStates 0x2152CC` 每次开菜单都会重写它（Playback row 0 从 4→1，Photo Style 从 4→2）。旧版本就是因为把整个 row word 算进签名，模拟器过、真机一开菜单就失败。
- `NM_MY_MAX 23`（[natmenu.h#L120](https://github.com/frxncyyy/nova/blob/main/developer/src/natmenu.h#L120)）和 GX9 页 0x15 的 23 个空槽一致——这也是我们判断页 0x15 = My Menu 的一个旁证。

**对我们的意义：** 我们现在的菜单“只改显示”，缺的就是这一步：**把 value 写进相机自己的 menu globals，再调相机自己的 level-2 handler，让固件自己 commit + 自己刷新状态**；不是我们自己拼结构体。GX9 的地址不同，但 job 的形状、保存/恢复、readback、timeout、state==4 这些规则可以直接搬。

#### B. `unhook`：钩子恢复的成熟写法

[`developer/src/unhook.h`](https://github.com/frxncyyy/nova/blob/main/developer/src/unhook.h#L4-L19) 开头：

> The power switch does not clear RAM: every patch NOVA made in the firmware image (program, postboot1/2/5) survives a power-switch restart while NOVA's task does not, and the firmware's tasks keep branching into NOVA's old code... `uh_run()` undoes it, while the old code is still intact.

具体机制：

1. **运行时 journal**（`NJ_AT 0x0090A800`，24 B/entry，magic `'NVJ1'`）：记录每次 `p_code_patch`/`p_poke*` 的 `{addr,len,orig,mine}`。
2. **静态表**（`unhook_tab.inc`）：覆盖没有 journal 的旧 build。
3. **replay 规则**：newest first；**只有当前 site 仍然等于 `mine` 才恢复 `orig`**；如果被别人改过，跳过。这是“verify-before-restore”，防止把别人的补丁覆盖掉。
4. **如果 journal 里的 NOVA task 还活着，什么都不做**（防止 card 重新插入时把正在跑的 NOVA 拆了）。
5. 每个 site：在固件全局中断锁（`0x31CCC`/`0x31D60`）下，一次 aligned word store（或两个 halfword，高 half 先写）；然后 **D-cache clean to PoU**（`mcr p15,0,p,c7,c11,1`），再 **I-cache + branch predictor invalidate on all cores（inner shareable）**：`ICIALLUIS` + `BPIALLIS` + `dsb` + `isb`。
6. journal 失效后，下一次启动重新开始。

[`developer/src/tramp.S`](https://github.com/frxncyyy/nova/blob/main/developer/src/tramp.S) 里的 `nv_icache_all` 就是 `ICIALLUIS` + `BPIALLIS` + `dsb` + `isb`。

**对我们的意义：** 钩子恢复和跨核 I-cache 这两块，上游已经有一套跑了多个 build 的实现；载荷自校验则用 LFR 的 loader 清单。我们不需要重新发明 journal 格式，但可以照抄它的**规则**：记录 orig/mine、只恢复仍等于 mine 的 site、活任务不拆、中断锁、D-cache clean to PoU、ICIALLUIS+BPIALLIS、静态表兜底。

#### C. `GX80LDR.BIN`：多版本卡载荷的调度器

[`developer/tools/port13/README.md`](https://github.com/frxncyyy/nova/blob/main/developer/tools/port13/README.md)：

- `GX80LDR.BIN` 是 568 B 的卡调度器；启动时读 4 个 program word 判断 v1.2/v1.3；载入匹配的 `NOVA12.BIN`/`NOVA13.BIN`；检查 payload magic；sync caches；启动。
- 未知固件、文件缺失 → **什么都不启动，相机保持 stock**；错误选择也无害，因为 payload 自己会识别固件并 `NB_WRONGFW`（no hook/no patch/no file/no drawing）。
- 这是“版本检测 → 载入 → magic → cache sync → 启动”的标准流程，可以直接作为我们 GX9 卡载荷的架构参考：**先识别 1.5，再装 hook；任何一步失败就保持 stock。**
- **注意：** port13 是 **GX80 同机型 v1.2→v1.3** 的机械重写，不是新机型移植；NOVA 没有专门的“新机型移植指南”。可借鉴的是它的方法论：**每个固件字面量都要有证据、未决就拒绝（`REFUSE`/exit 2）、同机型版本都要有静态检查 + 测试矩阵**。真要上 GX9，`gx80_state.h`、全部硬编码地址、`nm_init` 签名、loader/卡文件名、启动 chord 都要重建，不是跑一遍 `mkv13.py` 就行。

---

## 5. 对我们三个重点的具体建议

### 5.1 让菜单里的设置真的生效

**结论：把“写显示值”换成“排 job 给相机 UI 任务，让固件自己 level-2 commit”，再用 readback 判定成功。** 这是上游 `nm_set` 的模型，也是 LFR settings 服务给我们的底层地图。

**落地步骤（GX9）：**

1. **找 UI task 的 job 注入点。**
   - GX80 是 `p_ui_call` + UI task message loop hook `0xa355c`。
   - GX9 需要找对应的 UI task（ThreadX）消息循环；可以用 ThreadX 的版本串/任务表（`ThreadX SMP/Cortex-A7/RVDS ...`）做线索，**不要用 `gx9-kernel-symbols`**——那是 Linux kallsyms，不在 ThreadX 里。
   - 先做只读验证：在 hook 里只打印/记录，不改任何状态；确认 job 在 UI task 顶层跑、不在 menu handler 里重入。

2. **建 GX9 的 `nm_items` 表。**
   - 从 `0x05EB0000` 页表读 page 0/9/1/2/3 的行：`{u16 id, u8 state, u8 type, u32 sub}`；`sub` 指向值表。
   - 为每个 item 记录：`id`、`page_idx`、`class`（PLAIN/APPLY/NATIVE/ACTION）、`get_mode`（FIELD/MAP/PB1）、值表。
   - 不要凭 GX80 的 id 表硬套；GX9 的 Setup/Playback id 空间和 GX80 不一样（我们的 `menu-injection` 已量过）。

3. **实现 job：**
   - 保存 menu globals（GX9 的 G_BLOCK 地址要自己找；GX80 是 `0x01F5FD80`，0x28 B）。
   - 设 page/item/value/level=2/table。
   - 调该 page 的 level-2 handler（GX80 是 `l2_handler(pidx)|1`，其中 page 0/9 共用；GX9 要自己找 0/9/1/2/3 各页的 handler）。
   - 如果 app id 变了（打开了 screen），不恢复 globals；否则恢复。
   - `nm_get` readback；不一致 → `NM_R_NOTAKE`；1.5 s 超时 → `NM_R_TIMEOUT`。
   - 前置：row state == 4、value state == 4、不在录像、固件签名通过。
   - 签名检查**排除 row state（+2）**，因为相机会在每次开菜单时重写它。

4. **对不在菜单表里的设置，走 service 通道：**
   - `0x34` 写 area `0x10/0x11`（user shadow），word index 从 `0x35`/`0x38` 读当前值。
   - `0x37` 请求 deferred save action 7；**它没有 completion**，不要等 ACK 就认为保存成功。
   - `0x38` 读 stored view / `0x35` 读 shadow 做 readback；**断电再读**才算持久化验证。
   - 不要写 `0x03EB5C28`（会被跳过但回 success）。
   - 不要轻易写 area `0x21/0x22`（fixed/adjust）；如果必须写，先做完整备份和恢复预案。

5. **持久化边界：**
   - GX9 policy 1：USB 改的是 live RAM，不保证断电后仍在；要持久化必须同时动 `program` shadow 和 `eep_fix`，并走 fixed bank 写路径。
   - 没有 GX9 整机备份/恢复之前，**不要做持久化写入**；先做 RAM-only，断电即恢复，符合我们现在的安全边界。

6. **观测：**
   - 做一个 `nm_diag` 类似的 ring：`{t, op, item, value, reason, fwret, readback}`，通过 USB 读出来。
   - 每个设置操作返回明确 reason：`NOHOOK/QFULL/TIMEOUT/NOTAKE/ROW/VSTATE/REC/SCREEN`；不要 silent success。
   - 真机测试矩阵：读当前 → set → readback → 开/关菜单 → 断电 → 读；每一步记录。

### 5.2 把行注入相机自己的菜单表

**结论：先用 0x9B/0x9C/0x5C 做 RAM-only 注入实验；页 0x15 的 23 个空槽是最佳目标；但必须处理 `MenuRefreshStates` 的 state 重写，否则会“注入了但一开菜单就没了/flicker”。**

**落地步骤：**

1. **只读确认页 0x15。**
   - `0x5C` 读 `0x85EB9600` 起 1024 B；`0x9B` 逐 halfword 读 `0x85EB9660` 起 192 B。
   - 预期：23× `{0,0,0,0}` + `{F7,4,1,0}` + `FFFF` 终止符（我们的 `menu-injection` 已证）。
   - 和 `out/ramdump`/`0x05EB0000` 模板对比；1.5 模板在 `program+0x8B7CFC`。

2. **写一行（RAM-only）：**
   - 行 8 B：`u16 id`、`u8 state`、`u8 type`、`u32 sub`。
   - `state=4`（enabled）、`type=1`、`sub=0` 或有效值表指针。
   - 用 `0x9C` 写 4 个 halfword；建议顺序：先写 `sub` 的两个 halfword，再写 `+2` 的 `state/type` halfword，**最后写 `+0` 的 `id` halfword**。id 最后落，行在 id 写入前不会被当成有效行；不要先写 id。
   - 菜单关闭时写；写后 `0x9B`/`0x5C` 回读，逐字节比对。
   - 不要动 `F7` 行和 `FFFF` 终止符；不要搬页表。页 0x15 只有 **1 处**代码字面量引用（页 0 是 11 处），所以填空槽比搬页安全得多。

3. **处理 `MenuRefreshStates`：**
   - GX80 的 `MenuRefreshStates 0x2152CC` 每次开菜单都会重写 row state（+2）；`nm_init` 因此不把 +2 算进签名。
   - GX9 很可能有对应函数（在 `FUN_0413071C` 一类“进菜单按模式重设页 id”的路径里；我们的 `menu-injection` 已提到）。**在注入前先找到它，只读 hook 记录它改了哪些行。**
   - 如果它会把我们注入的行 state 改回 0/1，或者把 id 清掉，就必须在它之后重新注入（hook 它的返回点），或者临时抑制它对页 0x15 的写入（风险高，不推荐）。
   - 不处理这一条，就可能出现 LFR 说的那种 “Quick Menu flicker / intermittent activation”。

4. **持久化（二选一，不要混）：**
   - **Volatile（推荐先做）**：一次性 hook 在 scatter 之后/ThreadX 启动后，从卡上的行定义重新注入；断电即恢复；不改 flash；风险最低。
   - **Baked（高风险）**：改 `program+0x8B7CFC` 的模板，重建 UPD（policy 1：更新组件 SHA-256、目录哈希、UPD CRC、header version；policy 1 路线绕过 ECDSA，但物理写入未验证），需要完整备份和恢复能力。LFR 的 `gx9.py` 只做 policy/LUT 两类 delta，不暴露通用 patch；我们要自己补。
   - **卡载荷**：payload 从 SD 读行定义，用 `0x9C`/直接内存写注入；仍然需要 hook 在每次启动后跑；好处是改行不用重烧固件。

5. **验证：**
   - 冷启动、热重启、断电再开；菜单开/关 10 次；页 0/9/1/2/3 不受影响；终止符完好；`F7` 行不变；USB 断开/重连；卡取出再插入。
   - 每次注入记录：目标地址、原 8 B、新 8 B、readback、菜单打开后的 state、是否被 refresh 改回。
   - 如果只在模拟器/PC 模拟过，**不要宣布成功**；LFR 的教训就是“模拟器过、真机一开菜单就挂”。

### 5.3 可靠性：钩子恢复 / 跨核 I-cache / 载荷自校验

**结论：把上游 `unhook` 的 journal + verify-before-restore + BPIALLIS/全核 I-cache，和 LFR 的 64 B 对齐 + ICIALLUIS + 64 B 头/CRC/overlap 检查，合并成我们自己的载荷规范。**

**钩子安装：**

1. 读原字节，校验预期指令字（layout guards）。不匹配 → 拒绝，不 patch。
2. 在固件全局中断锁下写；一次 aligned word store，或两个 halfword 高半先写。
3. D-cache clean to PoU；I-cache + BPI invalidate on all cores；`dsb`/`isb`。
4. Hook stub：`push {r0-r12,lr}` + 保存 APSR；调用 payload；恢复；`ldr.w pc, .Loriginal` 尾跳原函数。不移动/替换原函数。
5. 另做一个 “fixed entry” fallback：不依赖配置/卡文件，激活失败时还能走。
6. 记录 journal `{addr,len,orig,mine}` 到 payload 镜像之外。

**钩子恢复：**

1. newest-first replay；只有当前 site 仍等于 `mine` 才写 `orig`；否则跳过（verify-before-restore）。
2. 如果 journal 里的 payload task 还活着，什么都不做。
3. 没有 journal 的旧 build 用静态表兜底。
4. 每个 site：中断锁 + aligned store + D-cache clean to PoU + ICIALLUIS/BPIALLIS + DSB/ISB。
5. 失效 journal；下次启动重新开始。
6. 注意：GX80 的电源开关**不清 RAM**，旧补丁会活过断电；GX9 是否一样要实测。**每次加载新 payload 前先恢复旧补丁**，否则新旧代码混在一起。

**跨核 I-cache：**

1. 范围按 64 B 对齐，包含首尾 partial line。
2. 先 `dsb sy`；调原生 cache helper（GX9 1.5：`0x0432688C`，然后 `0x043269A0`）；再 `dsb sy`；`ICIALLUIS` + `BPIALLIS` + `dsb sy` + `isb sy`。
3. `ICIALLUIS` 是 inner-shareable；GX9 是 Cortex-A7 多核（device tree 有 CPU3），同簇内够用；如果有 outer-shareable 需求，另做 `ICIALLU`。
4. **不要假设 ICIALLUIS 会让别的核停下来**；LFR 明确说“does not stop peers or quiesce their DMA”。如果别的核可能在跑旧代码，先做 mailbox/停止/握手，再发布新代码。
5. 如果 Linux/APU 侧也能映射这段内存，考虑 outer-shareable 维护或不让 Linux 映射；不要只做 local cache。

**载荷自校验：**

1. 64 B 头：magic `GX9SD001`、version、header size、flags、payload bytes、entry offset、CRC32、reserved 全 0。
2. 检查：payload/entry 边界、entry 对齐、flags ≤ 1、reserved 全 0、ABI/profile、staging/workspace/loader/API 不 overlap、目标地址对齐。
3. 分块读入；CRC32 通过才 `code_sync`；**进入前关闭文件**，不要把 open fd 带进 takeover。
4. 固件指纹：读 guard pages/关键函数字，确认 1.5 profile；不匹配 → 不装 hook、不 patch、保持 stock。
5. 失败路径：任何一步失败都回到 stock；不要“部分 hook 已装、payload 没起来”。

**观测/测试：**

- ring log：job/op/item/value/reason/fwret/readback；USB 可读。
- 超时/队列满/no-hook/not-taken/screen-opened 都要有 reason。
- 测试矩阵：冷启动、热重启、电源开关、卡取出/插入、菜单开/关、录像开始/停止、USB 连接/断开、连续加载两次 payload、卸载后 stock 行为。
- 只在模拟器过不算；至少一次真机只读 + 一次真机 RAM-only + 一次断电恢复。

### 5.4 优先级建议

| 优先级 | 做什么 | 为什么 |
| --- | --- | --- |
| P0 | `nm_set` job queue + readback + reason codes | 直接解决“只改显示”；风险低（RAM-only） |
| P0 | `0x9B/0x9C/0x5C` 读页 0x15 + 写一行 + 回读 | 最快验证“行注入”可行；不改 flash |
| P1 | 找 GX9 的 `MenuRefreshStates` 等价函数，做只读 hook | 决定注入的行能不能活过菜单打开；不解决就会 flicker/消失 |
| P1 | 把 hook/loader 规范化成 journal + ICIALLUIS/BPIALLIS + 64 B 头/CRC | 为任何持久化/多版本载荷打底 |
| P2 | 每次启动从卡载荷重新注入页 0x15 | volatile 持久化；不改 flash；可回滚 |
| P3 | 改 `program+0x8B7CFC` 模板 + 重建 UPD（policy 1） | 真正 baked；需要完整备份/恢复/签名处理，风险最高 |

---

## 6. 未找到 / 不确定

- **GX9 的 NAND/MTD 分区表**：未找到。只有 UPD 组件几何、rootfs 的 `/dev/mtd0..3` 节点、slram 区域；没有 MTD 分区大小/标签。
- **GX9 的 EEPROM/出厂校准完整备份流程**：未找到。GM 的 48 KiB 文本导出不是 GX9；GX9 只有 settings shadow/`eep_fix`；32 MiB GM backup 不适用。
- **`0x041FFECE` 的逐字节语义**：未找到官方文档；只证明它是 flash 窗口读/fixed bank 读，不证明任意 NAND 页/整片 128 MiB。
- **GX9 菜单表模型/注入工具**：未找到。LFR 只有 `0x05EB0000` 的 scatter 事实和 `MC282_allmenu.xml` 文件清单；没有行 ID/页表/refresh 函数。
- **GX9 `MenuRefreshStates` 地址**：未找到。GX80 是 `0x2152CC`；GX9 要自己找。
- **NOVA 的 GX9 计划/尝试**：未找到。issue #10/#5 无 maintainer 回复；无 GX9 PR/commit。
- **GX85/GX80 资料**：没有（0 路径）。
- **GX9 AHX / USB flash writer / 独立 ROM 恢复**：文档明确没有。
- **1.4 vs 1.5 常量一致性**：不保证。`gx9_update_auth_verify.py`/`gx9_policy_persistence_verify.py` 是 1.4；`gx9.py`/`gx9.md` 是 1.5；key 槽有 `0x8D0284` vs `0x847502C4` 的不一致。用前必须复核。
- **物理验证**：LFR 的 GX9 结论大多是离线/模拟器/只读 USB；没有完整物理 flash 写入验证。别把“emulator 过”当“真机过”。

---

## 附录 A：本报告引用的关键 URL

**LFR：**

- 仓库：<https://github.com/flickering-star/lumix-firmware-research>
- 模型索引：<https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/models/README.md>
- GX9 模型页：<https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/models/gx9.md>
- UPD/认证：<https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/reference/firmware/authentication.md>
- EEPROM：<https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/reference/firmware/eeprom.md>
- 已知问题：<https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/guides/known-issues.md>
- 备份/恢复：<https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/guides/backup-recovery.md>
- 更新格式：<https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/guides/update-formats.md>
- GX9 app 代码：<https://github.com/flickering-star/lumix-firmware-research/blob/main/apps/lumix_updater/gx9.py>
- GX9 模型常量：<https://github.com/flickering-star/lumix-firmware-research/blob/main/apps/lumix_updater/models.py>
- settings 服务 C：<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/firmware/decompiled/gx9_native_service_settings.c>
- 插件 cache：<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/patches/gx9-luts/gx9_plugin_cache.c>
- 插件 hook：<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/patches/gx9-luts/gx9_plugin_hook.S>
- 插件 loader：<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/patches/gx9-luts/gx9_native_plugin_loader.c>
- 插件 platform：<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/patches/gx9-luts/gx9_plugin_platform.c>
- policy 切换：<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/code/patches/gx9-luts/gx9_policy_toggle_plugin.c>
- USB opcode 表：<https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/reference/usb/opcodes.md>
- USB 命令字段：<https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/reference/usb/commands.md>
- 持久化证据：<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/firmware/gx9-policy-persistence.json>
- 路由/启动 scatter 证据：<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/firmware/gx9-update-route-controls.json>
- settings 静态证据：<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/usb/gx9-usb-settings-static.json>
- buffer 读/容量证据：<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/usb/gx9-buffer-reads.json>
- filesystem 清单：<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/firmware/gx9-filesystem-inventory.json>
- v15 解码组件表：<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/firmware/gx9-v15-decoded.json>
- 认证证据：<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/evidence/firmware/gx9-update-authentication.json>

**NOVA：**

- 仓库：<https://github.com/frxncyyy/nova>
- README（移植邀请）：<https://github.com/frxncyyy/nova/blob/main/README.md#L307-L312>
- issue #10：<https://github.com/frxncyyy/nova/issues/10>
- issue #5：<https://github.com/frxncyyy/nova/issues/5>
- issue #2（GX7M2 loader 名）：<https://github.com/frxncyyy/nova/issues/2>
- issue #1（GX85 卡文件名）：<https://github.com/frxncyyy/nova/issues/1>
- PR #11（GX85 文件名修复）：<https://github.com/frxncyyy/nova/pull/11>
- natmenu.h：<https://github.com/frxncyyy/nova/blob/main/developer/src/natmenu.h>
- natmenu.c：<https://github.com/frxncyyy/nova/blob/main/developer/src/natmenu.c>
- unhook.h：<https://github.com/frxncyyy/nova/blob/main/developer/src/unhook.h>
- tramp.S：<https://github.com/frxncyyy/nova/blob/main/developer/src/tramp.S>
- port13 README：<https://github.com/frxncyyy/nova/blob/main/developer/tools/port13/README.md>
- DEVELOPERS：<https://github.com/frxncyyy/nova/blob/main/developer/DEVELOPERS.md>

**我们自己的相关报告：**

- [`lfr-gx9-mining.md`](lfr-gx9-mining.md) — 163 条锚点逐地址核验
- [`menu-injection-2026-12-09.md`](menu-injection-2026-12-09.md) — 页 0x15/0x05EB0000 菜单表与注入实验
- [`reply-to-muyky-2026-12-09.md`](reply-to-muyky-2026-12-09.md) — 第三方 `0x041FFECE` 的入口复核
- [`usb-handlers.md`](usb-handlers.md) — flash 读驱动边界 `0x40000000..0x470C0000`

---

## 附录 B：关键常量速查

| 项 | 值 |
| --- | --- |
| GX9 UPD token | `MC282` |
| GX9 UPD 文件名 | `GX9__V15.bin`（全球）/ `GX7M3V15.bin`（日版） |
| GX9 startup 文件 | `MC282.upd` |
| UPD 总长 | `102,538,240` B |
| UPD 内层头 | `0x2A0` 起，`0x4C + 36×0x5C = 3,388` B，到 `0xFDC` |
| UPD 签名 | `0x220`，64 B，P-256 little-endian |
| UPD 目录记录数/步长 | `0x2E8` = 36；`0x2EC + i*92` |
| UPD 记录格式 | `<12s4I32s16s16s`；组件偏移 = relative + 512 |
| policy 半字 | `0x03F1801A`（服务 `0x83F1801A`；= `eep_fix+0x1801A` = `program+0x9801A`） |
| settings 服务 opcode | `0x34` 写 / `0x35` 读 / `0x37` deferred save / `0x38` stored read / `0x3E` bank block / `0x5C` 1 KiB 区间读 |
| 绝对半字 | `0x9B` 读 / `0x9C` 写（`08 00 ff 9b/9c` + LE32 addr [+ LE16 value]；checksum = `sum(data[1:-2]) & 0xFF`） |
| flash fixed bank | `0x40E00000 → 0x03F00000`，256×512 B = 128 KiB，扇区 `0x7000..0x70FF` |
| fixed bank 装载入口（1.5） | `0x0426AD3E`（`10 b5` = `push {r4,lr}`）；文档 `0x0426AD4E` 在它 +0x10 |
| settings handler（1.5） | `0x34` → `0x053FBAF4`；`0x35` → `0x053FB9B6`；dispatcher `0x053FBD16` |
| flash 读入口（1.5） | `0x041FFECE`（`2d e9 f0 47`）；文档 `0x041FFECA` 是前 4 B |
| flash 写 wrapper（1.5） | `0x041FFD9A`（`70 b5`）；文档 `0x041FFD96` 是前 4 B |
| 启动 scatter（1.4） | `0x0472E65C → 0x05EB0000`，`0x28D7C`，helper `0x03E800C8`，dest sha `8a3abc...` |
| 启动 scatter（1.5） | `0x0472E69C → 0x05EB0000`，`0x28D7C`，helper `0x03E800C8`（+0x40） |
| 页 0x15 | `0x05EB9660`，23 个空槽 + `{F7,4,1,0}` + `FFFF` 终止符；My Menu 容量 23 |
| 1.5 页 0x15 模板 | `program + 0x8B7CFC`（= `0x0472E69C + 0x9660 - 0x03E80000`） |
| 1.5 program 模板前 167,292 B SHA-256 | `6afbd70eb632d8b0f9994f457a339f7691a972f9f98c58ed86657791ef2632da`（本地计算，供复核） |
| NOVA `nm_set` | `p_ui_call` 排队 → UI task 顶层跑 → 固件 level-2 commit → readback；~30 ms 可见，1.5 s 超时 |
| NOVA `G_BLOCK` | GX80 `0x01F5FD80`，保存 `0x28` B |
| NOVA `MenuRefreshStates` | GX80 `0x2152CC`，每次开菜单重写 row state（+2）；签名不能包含 +2 |
| NOVA `NM_MY_MAX` | 23 |
| NOVA unhook journal | `0x0090A800`，24 B/entry，magic `'NVJ1'`；D-cache clean to PoU + ICIALLUIS + BPIALLIS |

---

*报告完。*
