# GX9 写通道执行计划：把上游 GX80 安装器的写原语逐步映射到 GX9

> 2026-12-06 · 工程师 installer-write-port · 项目 NOVA-GX9 · 对应台账 `T93`
> 输入（只读）：`repo/installer/`（engine/policy/probe/rebuild/package/card/camera/flow/targets + `data/targets.json` + `project/*.py`）、
> `port/gx9/targets_gx9.json`、`port/gx9/usb_read.py`、`reports/loader-hook.md`、`reports/gx9-target-fields.md`、
> `reports/g9-signer.md`、`reports/info-scout.md`、`reports/hardware-runbook.md`、`reports/installer-package.md`、
> `info/lfr/gx9-ram-write.md`、`info/lfr/gx9-flashing-research.md`、`info/lfr/gx9-usb-native-protocol.md`、
> `out/gx9_dec/`、`fw/GX9__V15.bin`。
> **本报告只设计，不执行**：没有向任何相机发过帧，没有改 `repo/`，没有产出可刷包，只写本文件。
> **并行交付说明**：本轮期间三个相邻任务先后交付，本报告已对齐并引用：T88 `reports/usb-handlers.md`（11:30，handler 逐指令）、T89 `reports/mc282-rebuild.md`（11:34，整包往返）、T92 `reports/write-emu.md`（11:36，`0x9c` 动态仿真）。§1–§2 的其余结论仍是本轮独立得出。
> 证据标注沿用本项目惯例：`[O]` 直接观测、`[D]` 机械推导、`[I]` 推断；另加 `[O·外]` = 别人在真 GX9 上做过、我们没复现。

---

## 0. 一页纸结论

| 问题 | 结论 | 等级 |
|---|---|---|
| 上游到底用什么原语写公钥？ | **USB service 的半字写，opcode `0x9c`，64 B = 32 次半字写**，目标是运行中 RAM 里的 P-256 公钥槽（`0x80000000 + 0x65b8d2` / v1.3 `+0x65b9d2`）。不是整块写，不是 flash 写，不是通过 USB 调 updater。 | `[O]` `developer/INSTALLER.md:108-113`、`project/gx80_policy_probe.py:41-44`、`project/gx80_pubkey_patch.py:79-85` |
| 刷固件是谁做的？ | **相机自己的 UPD 更新器**，从 SD 卡上的"改过的官方包"刷；安装器只准备卡、写 RAM 钥匙、然后等用户在相机上按 Yes。 | `[O]` `camera.py:1-4`、`flow.py:741-867`、`INSTALLER.md:99-106` |
| 有没有"先写 RAM → 让 updater 以为公钥变了 → 再正常刷包"的两步走？ | **有，而且这是唯一路径。** 状态机 `stock →(写RAM公钥→刷key包)→ keyed →(刷loader6包，不再写RAM)→ installed`。第一次刷完，项目公钥已经落在 flash 的 program 里，所以第二次不需要 RAM 写。 | `[O]` `targets.py:173-182`、`flow.py:743`、`flow.py:812-819`、`data/targets.json` 的 `routes.tested` |
| GX9 能照搬吗？ | **流程能照搬，风险假设不能。** 协议层同构（我们的 `0x5c` 帧与上游逐字节相同）、写原语在 GX9 侧**已逐指令钉死**（`0x9c` 零前置条件、任意地址、`strh`，T88）、目标地址由固件自己的描述符指认、签名格式已复现、**整包重建本轮已逐字节通过**（拼回官方签名，`ROUNDTRIP OK`）；但 ①`0x9c` 在**我们的**机身上没发过 ②program 区的**页权限/MMU** 未证（handler 已无门禁） ③"我们签的包被真机接受"未验 ④**GX9 没有变砖恢复方案**。 | `[O]`/`[I]`/`[O·外]`，见 §2/§5 |
| 最小可行写入序列长什么样？ | **一条半字写原语 + 三层块哈希护栏**，按"可丢弃格子 →（可选）策略位 → 公钥槽"三级递进；前两级完全可逆，第三级断电即恢复，第四级（刷包）不可逆。 | §3 |
| 上游是"改包重刷"而不是写 RAM 吗？ | **两者都是，缺一不可**：RAM 写解决"谁的签名被接受"，改包重刷解决"改过的内容进 flash"。GX9 还有第二条腿——**策略位 `0x3f1801a` 置 1 可跳过 ECDSA**，别人已在真机 roundtrip 过并据此装过一个无签名的 1.4 候选包。 | `[O]`/`[O·外]`，见 §4 |

**一句话**：上游的写原语小得惊人——只有"写一个半字"这一个动作；真正的写入能力来自相机自己的更新器。GX9 缺的不是原语，而是"原语打在哪、打完谁来验证、错了怎么救"这三件事里的后两件。

---

## 1. 上游写流程逐步拆解（带 `文件:行号`）

### 1.1 先定性：上游只有两个写入口

| # | 写入口 | 实质 | 代码位置 |
|---|---|---|---|
| A | USB service **半字写** | 把 2 字节写进运行中 RAM（service 地址空间） | `repo/installer/project/gx80_policy_probe.py:41-44`（`write_word`）、`:15-23`（组帧） |
| B | **相机自己的 UPD 更新器** | 用户在相机上按 Yes，相机把 SD 卡上的包写进自身 flash | `repo/installer/gx80inst/flow.py:772-846`、`repo/installer/developer/INSTALLER.md:99-106` |

上游安装器**没有**第三种写能力，也**从不**自己写 flash：

> `repo/installer/gx80inst/camera.py:1-4`
> "…the only camera write the installer ever causes is running the existing gx80_pubkey_patch.py --apply (RAM only)… Flashing is done by the camera itself when the user presses Yes at the camera's own update prompt."

> `repo/installer/developer/INSTALLER.md:108-113`
> "For update 1 the engine writes the project's public key over it **in RAM only (32 halfword writes through opcode `0x9c`)**… A battery pull or a restart reloads the program from flash and removes it… After update 1 the key is in flash, so update 2 needs no RAM key."

**这条"不写 flash"在 GX9 侧有独立的固件自证**（T88，`reports/usb-handlers.md:291-321`）：8 个 service handler 的 flash 操作**全是读**；flash 块读驱动 `0x041FFECE` 把源地址限制在 `0x40000000..0x470BFFFF`；sector write `0x041FFD9A` 在 postboot5 里 **0 个引用**。也就是说，两代机型在"USB 只能改 RAM，固件只能由相机自己的更新器写"这件事上**完全一致**——这不是上游的保守选择，是协议能力的边界。

### 1.2 原语 A：USB service 半字写（`0x9c`）

**传输层**（`repo/installer/project/gx80_usb_probe.py`）：

| 项 | 值 | 行号 |
|---|---|---|
| VID:PID | `04da:2370`（service 模式专属 PID） | `gx80_usb_probe.py:28-29` |
| 端点 | bulk OUT `0x01` / bulk IN `0x82` / interrupt IN `0x83`（注释） | `gx80_usb_probe.py:5-8` |
| 每事务三段 | `ctrl(0x40,0,0,index=0)` → bulk OUT → `ctrl(0x40,0,0,index=1)` → 先读 **1 字节 response class** → 再 `ctrl(index=1)` → 读整帧 | `gx80_usb_probe.py:233-241` |
| 1 KiB 块读 | opcode `0x5c`，1030 B 帧，地址必须 1 KiB 对齐，`[4:8]=start [8:12]=start+1024`，`[-2]=sum(frame[1:-2])&0xff`，`[-1]=0`；回复 `01 00 ff 05` | `gx80_usb_probe.py:77-95` |
| 半字写 | opcode `0x9c`，16 B class-8 帧：`[0]=8 [2]=0xff [3]=0x9c [4:8]=地址 LE [8:10]=2 字节 [14]=sum([1:14])&0xff [15]=0` | `gx80_policy_probe.py:15-23` |
| 半字读 | opcode `0x9b`，回复 `08 00 ff 36`，值在 `[4:6]`（GX80 约定的**小端**；GX9 侧待 V4 复核） | `gx80_policy_probe.py:35-39` |
| 写成功 ACK | `08 00 ff 01 00…00`（16 B），**不等于写成功**，只代表请求被收下 | `gx80_policy_probe.py:12`、`:43-44` |

**实测帧**（`info/lfr/gx9-ram-write.md:35-46`，真 GX9 / fw1.4，写 `0xa5 0x5a` 到 `0x85370020`）：

```
08 00 ff 9c | 20 00 37 85 | a5 5a | 00 00 00 00 | 76 00
             └ 0x85370020 ┘└ 数据 ┘                └ck┘└0┘
成功 ACK: 08 00 ff 01 00 00 00 00 00 00 00 00 00 00 00 00
```

**两条重要语义（很多人会写错）**：

1. **`[8:10]` 的两个字节与内存中的字节顺序一致**——lfr 发 `a5 5a`，回读内存就是 `a5 5a`（块内偏移 `0x20`/`0x21`）。所以移植时**必须按"目标字节原序"发**，不能把半字当大端整数重新编码。上游 `gx80_pubkey_patch.py:83-85` 正是按目标字节原序发的（`int.from_bytes(chunk,"little")` 再 `to_bytes(2,"little")`），所以它是安全的。
2. **ACK 不算证据**（`info/lfr/gx9-ram-write.md:43-46`）。上游也是这么做的：写完必读回整块比对（`gx80_pubkey_patch.py:86-95`、`camera.py:177-180`）。

### 1.3 上游"写公钥"的完整时序（6 步，逐行）

| 步 | 动作 | 代码 |
|---|---|---|
| S1 | 打开 `04da:2370`，先用 **1 KiB 块读**读版本字判定固件 profile，再读 4 个"状态块"（key/hook/ldr/version）的 SHA-256 | `gx80inst/camera.py:109-144`（`collect_facts`）；`targets.py:100-104`（按版本字取 profile） |
| S2 | 分类相机状态：`stock / keyed / installed / unknown` | `gx80inst/targets.py:173-182` |
| S3 | 把要刷的包复制到 SD 卡根目录（只放包本身），flush + 校验 + 弹出 | `gx80inst/card.py:43-58`（`plan_files`，用 `prof["card_name"]`）、`:386-481`（`prepare`） |
| S4 | 让用户把卡插回相机、按 PLAYBACK 打开相机的更新询问；**此时先不回答** | `gx80inst/flow.py:772-786` |
| S5 | **写 RAM 公钥**（32 次 `0x9c`）：先读 1 KiB 块 → 必须 == `blocks.key.official`；算出 `want = before[:off] + pub + before[off+64:]` 且必须 == `blocks.key.custom`；才写 | `gx80inst/camera.py:147-185`（`ram_key_apply_builtin`）或 `project/gx80_pubkey_patch.py:83-85`；调用点 `flow.py:718-739`、`:812-819` |
| S6 | 用户在相机上选 Yes → 相机用自己的验签器（此时读的是被换过的 RAM 公钥）验包 → 刷 flash → 自动重启 | `gx80inst/flow.py:788-846`；`INSTALLER.md:101`（Update 1 行） |
| S7 | 刷后复核：重新读 4 个块，状态必须是包声明的 `result_state`；`installed` 还要查 SD loader 测试结果 | `gx80inst/flow.py:854-867`；`targets.py:185-192` |

第二次刷（Update 2）与第一次的差别只有一处：`need_key = (state == "stock")`（`flow.py:743`），所以 keyed 状态直接刷、**不再写 RAM**，还要求用户拔掉 USB（`flow.py:820-821`）。

### 1.4 前置条件清单（缺一不可）

| # | 前置条件 | 出处 |
|---|---|---|
| P1 | 相机在 **temporary service mode**（PLAYBACK + AF/AE LOCK + RIGHT 开机），设备枚举为 `04da:2370` | `flow.py:26-32`、`gx80_usb_probe.py:5-8` |
| P2 | 版本字命中受支持的 profile（GX80 `0x0120`/`0x0130`），否则一个版本相关地址都不读 | `targets.py:200-207`、`camera.py:117-126` |
| P3 | 状态块必须完全等于官方值，否则 `unknown` → 一行都不写 | `targets.py:248-260` |
| P4 | 电池满格（`battery.ok_codes`） | `flow.py:767-770` |
| P5 | **写之前整块哈希 == official**；写之后整块哈希 == custom；否则 STOP 且"nothing written" | `camera.py:164-179`、`gx80_pubkey_patch.py:60-85` |
| P6 | 相机已经显示更新询问（说明包已被相机识别/目录通过），但用户**还没选 Yes** | `flow.py:772-786` |
| P7 | 卡根目录只有包本身（其余移到 `GX80HOLD/`） | `card.py:405-419` |
| P8 | 写窗口：`gx80_policy_probe.py` 的 CLI 只允许写 `0x80049000..0x80055000`（= GX80 固定设置区 48 KiB @ link `0x49000`，`data/targets.json` 的 `calibration_ram`）；但 `write_word()` 本身**没有**窗口检查，公钥脚本正是绕过 CLI 直接调它 | `gx80_policy_probe.py:12-13`、`:52-54`；`data/targets.json#calibration_ram` |

> P8 是一条**反面教训**：护栏写在 CLI 里等于没有护栏。GX9 的写原语必须把窗口/白名单做进函数本身（我们的 `usb_read.py` 已经把 deny-list 做进 `assert_read_only()`，见 §2.2）。

### 1.5 第二步：那个"改过的官方包"是怎么来的

上游的包不是全新固件，而是**官方包 + 少量补丁 + 用项目私钥重签**：

| 动作 | 代码 |
|---|---|
| 解 UPD 目录、解密 `flags==3` 的组件（AES-5 CBC）、打补丁、把新明文 SHA-256 写回目录记录 `+0x1C`、重加密、重算 `0x40` 的 CRC32 | `gx80inst/rebuild.py:73-125` |
| 补丁配方只有两种可执行 action：`pubkey`（在 `program + 0x63b9d2` 写 64 B 项目公钥）与 `loader_json`（写 loader blob + 改一条 `bl`） | `gx80inst/package.py:169-186`；`data/targets.json` 的 `packages[].recipe` |
| 外层头版本 `+1`（比较官方件与刷过的件找出来的两字节） | `gx80inst/package.py:188-196` |
| 用项目私钥签 ECDSA P-256：被签消息 `file[0x2a0 : 0x2a0+0x4c+n*0x5c]`，SHA-256 按**小端整数**参与，签名 `r||s` 各 32 B **小端**放在 `0x220`，重算 `0x40` CRC | `project/gx80_sign.py:4-9`、`:42-50`、`:66-70`；`gx80inst/package.py:225-236` |
| 三个包：`key`（官方+项目公钥）、`loader6`（官方+公钥+loader）、`identical`（官方内容、项目签名，用来回滚） | `data/targets.json#packages`、`INSTALLER.md:115-124` |

### 1.6 状态机（这就是"两步走"的全部内容）

```
stock      key=official  hook=official  ldr=official
  │  [RAM 写公钥] + 刷 key 包
  ▼
keyed      key=custom    hook=official  ldr=official
  │  刷 loader6 包（不需要 RAM 写）
  ▼
installed  key=custom    hook=loader    ldr=loader
```

分类逻辑见 `targets.py:176-182`；"还剩几步"见 `flow.py:199-207`（`remaining()`）；路由见 `data/targets.json#routes`：
`tested = [key, loader6]`（默认，复刻 owner 的第 2、3 次刷机）、`direct = [loader6]`（一次刷完，**从未在相机上做过**）。

---

## 2. GX9 对应表

### 2.1 传输层：同构，已在我们机身上跑过（只读）

| 项 | 上游 GX80 | GX9 | 等级 |
|---|---|---|---|
| VID:PID | `04da:2370` | `04da:2370`（我们两轮只读会话实测） | `[O]` |
| 端点/事务 | OUT `0x01` / IN `0x82` / `0x83`，三段式 | 同（`port/gx9/usb_read.py:582-595` 的 `exchange()` 顺序与上游 `gx80_usb_probe.py:233-241` 一致） | `[O]` |
| 1 KiB 块读 `0x5c` | 用 | 用，且**我们真机验证过**（`out/ram_reads/` 37 个块） | `[O]` |
| 校验和 | `sum(frame[1:-2])&0xff` | 同（`usb_read.py:131-134`） | `[O]` |
| 1 KiB 块帧 | `01 00 ff 5c` + start/end | 我现场比对：上游 `read_packet(0x84750000)` 与 `usb_read.build_block_read(0x84750000)` **1030 B 逐字节相同** | `[O]` |
| service 地址视图 | `0x80000000 + link` | 同（`usb_read.py:25-34`） | `[O]` |
| 另一个地址视图 | — | `0x48` 吃 **link** 地址（我们真机验证 `0x0634fcd4=0x04f40194`） | `[O]` |

### 2.2 opcode / handler：写原语同一族，GX9 侧**已由 T88 逐指令钉死**

> `out/usb_handlers.tsv` 与 `reports/usb-handlers.md`（12-06 11:30，T88）本轮已产出，下面的 handler 地址与"有无前置检查"以它为准（本报告写初稿时它们还不存在，已对齐）。

| op | 语义 | handler（运行时） | 前置检查（1.5 静态） | 等级 |
|---|---|---|---|---|
| `0x34` | 有界半字写（settings shadow） | `0x053FBAF4` | **idx `< 0xC00`** + area 白名单（`0x10/0x11/0x21/0x22`）；`strh @0x053FBB50` | `[O]` 逐指令 |
| `0x35` | 有界半字读 | `0x053FB9B6` | 同上（无"基址==0"检查）；回复 2 B 低字节在前 | `[O]` |
| `0x38` | 选 bank 后读字 | `0x053FBA3E` | idx < capacity/2；area `0x20` 容量 0 → 回 `03` | `[O]` + 我们复现过错误回包 |
| `0x3a` | area 清单（回 `0x3b`） | `0x053FA8D0` | 无地址参数 | `[O]` |
| `0x48` | 半字/字 **读写**（带回读） | `0x053FAA50` | 只查**服务标志** `[0x089B86D0][0]==0` | `[O]` |
| `0x4a` | 半字/字 **写** + ACK | `0x053FA9E4` | 只查服务标志 | `[O]` |
| `0x9b` | 绝对半字读 | `0x053FB4E0` | 查服务标志（不查地址） | `[O]` |
| **`0x9c`** | **绝对半字写 + ACK** | **`0x053FB4AE`** | **零检查**：无范围、无白名单、不查服务标志、不查对齐 | `[O]` 逐指令 + **`[O·外]` 真机写成功一次并完整还原** |
| `0x5c` | 绝对 1 KiB 块读 | 未定位（T88 的 8 个 handler 不含它） | — | `[O]` 可用 / handler 仍未知 |
| `0x70` | 老机型 program-relative 读 | — | `0x40000000 + 2*idx`，踩 flash CFI 区 | **永久红线**（真机冻结） |

`0x9c` 的完整语义（20 条指令，`0x053FB4AE..0x053FB4DC`）：

```
addr = frame[4] | frame[5]<<8 | frame[6]<<16 | frame[7]<<24   // LE u32
val  = frame[8] | frame[9]<<8                                // LE u16
*(u16*)addr = val;                                           // 0x053FB4D8  strh r3,[r2]
ACK(0x01);                                                   // b.w 0x053FA648
```

- **`strh` 决定了 `[8:10]` 与内存字节同序**：`frame[8]` 落在 `addr`、`frame[9]` 落在 `addr+1`。这与 §1.2 的实测结论一致，也把"必须按目标字节原序发"从经验升级为**逐指令结论**。
- **动态仿真独立复现**（T92，`reports/write-emu.md:0`）：`0x9c` 整条路径执行 267 条指令、37 个比较，**没有一个比较的是地址**；写 `0x04622BAA` 在仿真里 `WROTE 0x04622baa <- 0xdead` 成功落盘；未映射地址的后果是 store 指令之后**永不产生回复帧**（没有异常恢复路径）。静态（T88）与动态（T92）两条独立路线结论一致。
- 它是 dispatcher 里**唯一零前置条件的写**；`0x48/0x4a` 至少有服务标志，`0x34` 有 6 KiB 上界。
- **没有地址检查 = 没有安全网**：非法地址不是被拒绝，而是总线错误/dispatcher 挂死（`0x70` 与 `0x40000000` 的冻结就是这么来的）。这条同时是能力和风险。

**flash 写：GX9 侧已有固件自证"没有"**——8 个 handler 的 flash 操作全是读；flash 块读驱动 `0x041FFECE` 入口把源地址限制在 **`0x40000000..0x470BFFFF`**；sector write `0x041FFD9A` 在 postboot5 全镜像 **0 引用**（`reports/usb-handlers.md:291-321`）。这与上游"安装器从不写 flash"（`camera.py:1-4`）在两侧同时成立。

- 其他地址：接收 wrapper `0x053F8076`、dispatcher `0x053FBD16`、rx wrapper `0x053FBEEE`、帧长查表 `0x053FBF22`、描述符构造 `0x054015A0`、postboot5 缓存别名基址 `0x053B0000`。
- **我们工具的红线**：`port/gx9/usb_read.py:238-244` 按名字拒绝 `0x9c`/`0x70` 与地址 `0x40000000`，并已堵掉"用 `0x48` 的写选择子夹带写"的漏洞（`usb_read.py:355-364`）；T88 的静态分析确认该漏洞**真的成立**（`frame[4]!=0` 就是写，`reports/usb-handlers.md:272-289`）。

### 2.3 信任公钥槽：地址有固件自己的指认，**handler 无门禁**，页权限未证

| 项 | GX80（v1.2 / v1.3） | **GX9 V1.5** | 等级 |
|---|---|---|---|
| 槽位 link | `0x0065b8d2` / `0x0065b9d2` | **`0x4622baa`** | `[O]` |
| 槽位 service | `0x8065b8d2` / `0x8065b9d2` | **`0x84622baa`** | `[D]` |
| 1 KiB 块 link / service | `0x65b800` / `0x8065b800` | **`0x4622800` / `0x84622800`** | `[O]`/`[D]` |
| 块内偏移 | `0x1d2` | **`0x3aa`**（偶数，半字对齐 OK） | `[O]` |
| 官方块 SHA-256 | v1.3 `2399a154…d37d` | **`3a2845f62a7b0afeaba2bdac8d5ece1902f296b4219b193004c3dbcc398ff6cc`** | `[O]` 本机重算 |
| custom 块 SHA-256 | v1.3 `272288e2…8832` | **`2814c6c380a6b43f5ef792a6bb13f74eff48e069af4458a00502e9689f451807`** | `[O]` 本机重算 |
| 真机 RAM 字节 == 明文 | 已证（owner dump 逐位对上） | **未证（U1）** | `[I]` |
| 该区**能不能被 `0x9c` 写到** | 已证（第 2 次刷机用过） | handler 侧：**零门禁、任意 32 位地址**（`[O]` 逐指令）；剩下只有页权限/MMU | `[O]` + `[I]` |
| 该区是 RAM 不是 flash | 是 | **是**（program 运行时镜像 `0x03E80000..0x047F0000`；flash 窗口另在 `0x40000000..0x470BFFFF`） | `[O]`（T88 §4.3(b)） |

**为什么说"固件自己的指认"**（`reports/gx9-target-fields.md:99-121`，我现场复算过）：

```
GX80 file 0x63ba64: {0x0075AFD0, 0x40, 0x0065B9D2}   ← 第三字段 = 密钥 link
GX9  file 0x7a2c3c: {0x0472DCFE, 0x40, 0x04622BAA}   ← 第三字段 = 密钥 link
0x04622BAA - 0x03E80000 = 0x7A2BAA                    ← 正是 64 B P-256 槽
```

我本轮复算（命令见 §6）：`sha256(program[0x7a2800:0x7a2c00]) = 3a2845f6…`；把 `0x7a2baa` 的 64 B 换成项目公钥后 `= 2814c6c3…`；槽位与项目公钥**都落在 P-256 上**。

### 2.4 包层：容器规则清楚，签名格式已复现，整包重建**本轮已逐字节通过**

| 项 | 上游 GX80 | GX9 | 等级 |
|---|---|---|---|
| 容器 | `UPD\0` + `MC262`，25 条 92 B 记录（V1.3） | `UPD\0` + **`MC282`**，36 条（27 加密 / 9 明文） | `[O]` |
| 加密 | AES-5（16 B 常量 key），per-record IV | **5 轮 AES-128-CBC**，per-section IV，key 在 `secrets/gx9_key.hex`（指纹 `527bb069…31ac9b`） | `[O]` |
| 明文摘要 | 目录 `+0x1C` 存明文 SHA-256 | 同 | `[O]` |
| 外层 CRC32 | `0x40` 覆盖 `[0x200, EOF)` | 同（`0xAF368DE2` 我现场验过） | `[O]` |
| 被签消息 | `[0x2a0, 0x2a0+0x4c+n*0x5c)`，SHA-256 → 小端整数 | **同公式**，`n=36` → `[0x2A0, 0xFDC)` 3388 B，摘要 `7862f96f…` | `[O]`（`port/gx9/verify_signature.py` 现场 PASS，双后端 + 7/7 负控） |
| 签名位置/编码 | `0x220`，`r||s` 各 32 B 小端 | 同 | `[O]` |
| 公钥槽（包内） | `program + 0x63b9d2` | **`program + 0x7a2baa`** | `[O]` |
| 外层头版本 `+1` | `0x1c` 等两字节 | 候选 `0x1c`/`0x2bc` `0x51→0x52` | `[I]`（`targets_gx9.json#header_bump`，未在 GX9 观测） |
| 整包重建 | `rebuild.py` 只改被补丁的组件，所以逐字节可复现 | `port/gx9/rebuild_gx9.py` 能从明文重建整包 + 拼回官方签名 → **本轮实测逐字节相同**（见下） | `[O]` |
| 卡上文件名 | `GX80_V12.bin`（`card_name`） | `targets_gx9.json#card_name = GX9__V15.bin`；而固件里的模板是 `a:\%s.upd`（→ `MC282.upd`）/`a:\%se.upd`（我现场在 `program+0xfc110` 读到） | **未知**（两说，需实测） |

**整包重建的现状（本轮现场重跑，143.4 s）**：

```
$ python port/gx9/rebuild_gx9.py roundtrip        # 离线；本调用不写 JSON、不碰相机
official : fw/GX9__V15.bin  102,538,240 B  sha256 c08354c9…b801
model    : MC282  fw 1.51  hashMode=3 encMode=3  sections=36
[1/4] 36/36 sections, 27 decrypted, directory SHA-256 verified on every section
[2/4] rebuilt 102,538,240 B
[4/4] sections identical: 36/36 (directory records 36/36)
      PASS ×11（含 "whole file byte-identical"、"CRC32 0x040 = crc32(file[0x200:])"）
      rebuilt sha256 == official sha256 == c08354c9…b801
      unsigned build differs only at 0x040 CRC32 + 0x220..0x25F signature
ROUNDTRIP OK: rebuilt container is byte-identical to the official package.
```

> T89 的正式报告是 `reports/mc282-rebuild.md`（同结论，且给出 `roundtrip.json` 的 `passed: true`、不签名重建恰好差 68 B = CRC 4 B + 签名 64 B、以及"`0x044` 不是数据区字节数"的口径修正）。我的重跑与它独立且一致。

要点：
- **逐字节可复现**（拼回官方签名后）。这证明"解密→改→重加密→写目录明文 SHA-256→算 CRC"这套我们全对，改包重刷的**容器那一半已就绪**。
- 还不能自证的是**签名那一半**：没有 Panasonic 私钥，所以 roundtrip 只能拼回官方签名；换成项目签名就走到"设备端是否接受"这个未验区间（V7）。
- 历史：本轮开始时 `out/gx9_pkg/roundtrip.log`（11:22）记的是 **fail-closed**（built `102,538,243 B`，多 3 B，`payload-end`/`crc32-payload`/`last-end` 三条不变量失败）；脚本 mtime 11:26 晚于该日志 → 3 B 的 bug 在日志之后被修掉。**11:30 T89 的重跑把同一路径覆盖成 PASS**（`rebuilt 102,538,240 B`），所以盘上已看不到 fail 版本；本报告引用的 fail 数字只作为"修复前的对照"，若要留回归样本应另存 `roundtrip-fail-1122.log`（现在没有了）。

### 2.5 hook / loader：与上游同构，地址已定

| 项 | 上游 GX80 v1.3 | GX9 V1.5 | 等级 |
|---|---|---|---|
| 被打补丁的那条 `bl` | `link 0x1A7F5C`（`ff f7 81 fc` = `bl 0x1A7862`）→ `bl 0x3F000` | **`link 0x0407D030`（file `0x1FD030`）**，`ff f7 5d fc` = `bl 0x0407C8EE` → `21 f6 e6 ff` = `bl 0x3E9F000` | `[O]` 字节 / `[D]` 编码 / 置信 0.9 |
| loader stub 槽 | `0x3F000`（GX80）+ `0x800000` payload | **`0x3E9F000`**（= link base + `0x1F000`，与 GX80 同相对偏移），288 B stub，slot 前 256 B 是 `FF`，哈希与 GX80 `blocks.ldr.official` **逐位相同** | `[O]` |
| stub 的 ABI | `GXLD` magic、`+8=入口`、payload ≤ 1 MiB | `payload base 0x00A13000`、`status 0x03E9F100`、`journal 0x00B1D800`、`slot_end 0x00B33000` | `[O]`（`reports/loader-hook.md:0`、`loader-stub.md`） |
| 那份"卡上有文件就执行"的代码 | 在 loader v6 blob 里，不在固件里 | 同上（stub 是我们要搬的 blob） | `[O]` |
| 运行时是否可写/未被占用 | 已证 | `0x3E9F100` 可写性 **U2 未证**；hook 调用点 `[I]` 0.9 | `[I]` |

### 2.6 状态判定：GX9 能直接沿用上游的"四块哈希"判据

| 状态块 | GX80 | GX9（block 地址 / 官方哈希） |
|---|---|---|
| `key` | `0x65b800` / `1d4da0c2…`（v1.2）、`2399a154…`（v1.3） | **`0x4622800` / `3a2845f6…`；custom `2814c6c3…`** |
| `hook` | `0x1a7c00` | `0x0407D000` / `14292f42…`；loader `03bdee43…` |
| `ldr` | `0x3f000`（256 B） | `0x3E9F000`（256 B）/ `3d6876a0…`；loader `f7b0f62c…` |
| `version` | `0xa0000` | `0x3F60000` / `6bcd98d1…` |

> 注意 `hook`/`ldr` 的 block 地址是 **link**，读的时候要加 `0x80000000`（`0x8407D000` / `0x83E9F000`）。`targets_gx9.json` 的 `blocks._comment` 已写明这个语义。

### 2.7 上游用得上、GX9 现在填不了的字段（安装器会 fail-closed，这是设计）

| 字段 | 上游 GX80 | GX9 | 后果 |
|---|---|---|---|
| `settings`（init_state / area_code / region_gate / pal_latch / hw_latch） | 5 个地址 | **全 `null`** | `decide()` 读不出区域/模式 → 拒绝 |
| `battery` | `0x1d7866c` | `null` | 电池判据失效 → 拒绝（fail-closed） |
| `areas` | 24 个区域码 | **空表** | `area_info()` 返回 `None` → "region code not named" → 拒绝 |
| `samples` | 11 个运行期稳定块 | **空** | 跳过交叉校验（不是通过） |
| `calibration_ram` | `0x49000`，49152 B | `null` | 备份只能走慢速逐字读 |
| `test_payload` | `payload_a.bin`，期望 `0x600dc0de` | `null` | loader 测试判据缺失 |

依据：`port/gx9/targets_gx9.json#field_evidence`、`reports/installer-package.md:343-348`、`reports/gx9-target-fields.md:331-343`。

### 2.8 逐步骤映射总表（本报告的核心）

| # | 上游步骤（`文件:行`） | GX9 对应物（地址 / opcode / 文件） | 前置条件 | 证据等级 |
|---|---|---|---|---|
| 1 | 打开 `04da:2370`（`gx80_usb_probe.py:151-197`） | 同 VID:PID；WinUSB 绑定；`usb_read.py:563-579` | service 模式（PLAYBACK+AF/AE LOCK+→） | **已证**（我们两轮只读） |
| 2 | 版本字 `0xa0002` 定 profile（`camera.py:123-126`） | **`0x3F60002` = `0x0151`**（`targets_gx9.json#version_word_addr`） | 1 KiB 块读 `0x83F60000` | **已证**（`[O]` 明文 + `[D]` 地址；真机未读该字） |
| 3 | 读 4 个状态块判 stock/keyed/installed（`targets.py:173-182`） | `0x84622800` / `0x8407D000` / `0x83E9F000` / `0x83F60000`（1 KiB 块读） | 上面的哈希表 | **推断**（哈希是 `[O]`，"RAM==明文"是 `[I]`，U1） |
| 4 | 卡准备：包放卡根、其余移走、flush+eject（`card.py:43-58`、`:386-481`） | 同；文件名 **`GX9__V15.bin` 还是 `MC282.upd` 未定** | 文件系统可写、DCIM 存在 | **未知**（文件名两说） |
| 5 | 相机出现更新询问（`flow.py:772-786`） | 同（PLAYBACK → 屏幕问是否更新） | 包已通过目录/模型/版本检查 | **推断**（GX9 的 prompt 未观测） |
| 6 | **RAM 写 32 个半字**（`camera.py:147-185` / `gx80_pubkey_patch.py:79-85`） | **`0x9c`，`0x84622baa + 0..62`，写项目公钥 64 B**；护栏块 `0x84622800` | 块 == `3a2845f6…`；`want` 哈希 == `2814c6c3…` | **原语：已证（handler 零门禁 + 外机真机写成功）/ 目标地址：已证 / 页权限：未证** |
| 7 | 用户按 Yes → 相机刷包（`flow.py:788-846`） | 同：相机 UPD 更新器读 SD 卡、验签、写 flash | RAM 公钥已换；包已签名（容器本轮已证可逐字节重建）；电池满 | **推断**（包可以造了，但没有任何一个是真机验过的；NOVA payload 仍缺失，`build-tree.sh` fail-closed） |
| 8 | 刷后复核四块（`flow.py:854-867`） | 同上 4 块 + `loader_status 0x83E9F100` | 相机自动重启完成 | **推断** |
| 9 | 第二次刷不需要 RAM（`flow.py:743`） | 同（key 已持久在 `program + 0x7a2baa`） | 第一步成功 | **推断** |
| 10 | 回滚：刷 `identical` 包（`flow.py:331-339`） | **无对应物**：GX9 没有公开恢复方案 | — | **未知/缺失** |

---

## 3. 最小可行写入序列（草案，不执行）

> 目的：用**最少的帧、最小的可逆面**，先把"我们这台 GX9 能不能被我们写"这件事证明掉，再决定要不要碰公钥与刷包。
> 全程只用一个写原语 `0x9c`，不用 `0x48` 写选择子、不用 `0x34`、不用任何 flash/updater 命令。

### 3.0 设计原则（从上游继承 + 补两条）

| # | 原则 | 来源 |
|---|---|---|
| D1 | 单一原语：半字写 `0x9c`，一次只写 2 字节，绝不批量/整块写 | `camera.py:147-152` |
| D2 | 写前必须"块哈希 == official"，写后必须"块哈希 == custom"；任一不符 → 不写 / 报错 | `camera.py:164-179` |
| D3 | 先读后写、写后回读；**ACK 不算证据** | `info/lfr/gx9-ram-write.md:43-46` |
| D4 | 每条写最多一次；失败 → 拔电池 5 s 重进 service，**不重试** | `reports/hardware-runbook.md:2-6` |
| D5 | 只写目标 64 B（或 2 B），不越界 | `gx80_pubkey_patch.py:83-85` |
| D6 | 可逆优先：先打可丢弃格子，再打策略位，最后打公钥 | 本报告 |
| D7 | 护栏做进函数，不做进 CLI（上游 P8 的教训） | `gx80_policy_probe.py:52-54` |
| D8 | 地址视图分开：`0x5c/0x9b/0x9c` 吃 **service**（link+`0x80000000`），`0x48` 吃 **link** | `hardware-runbook.md:73-74` |
| D9 | 字节序按"目标字节原序"发 `[8:10]`，不重编码（`0x9c` 的 `strh` 已证同序） | `info/lfr/gx9-ram-write.md:35-46`、`reports/usb-handlers.md:218-234` |
| D10 | **`0x9c` 是裸写**：地址正确性由我们负责；因此写前必须有"块哈希 + 目标字节 + 稳定性"三查，且**绝不试探未验证地址** | `reports/usb-handlers.md:250-271` |
| D11 | 不用 `0x48`/`0x4a` 的写模式：能力等价 `0x9c`，但多一层服务标志、且它们在我们的只读工具里本来就该被拒 | `reports/usb-handlers.md:272-289` |

### 3.1 Stage 0：离线（0 帧）

1. `python port/gx9/usb_read.py --selftest` → 必须 43/43。
2. `python port/gx9/verify_signature.py` → 必须 `signature format REPRODUCED`（GX9 官方包 PASS）。
3. 生成 Stage 1/3 要用的全部帧，**离线**过闸门（长度/头/操作数形状/地址窗/校验和），并打印：

```
before   = 现场 1 KiB 块（Stage 3 用官方哈希 3a2845f6… 校对）
want     = before[:0x3AA] + project_pub + before[0x3EA:]   → 期望 2814c6c3…
frames   = 32 × 0x9c，地址 0x84622baa+0,2,4,…,62
```

4. 判据：`sha256(want) == 2814c6c3…` 必须成立，否则**连帧都不许生成**（说明槽位/固件不是 V1.5）。

### 3.2 Stage 1：可丢弃格子往返（5–7 帧，完全可逆）

**目标格子**：lfr 用的 `postboot3` padding `0x85370020`（真 GX9 / fw1.4 验证过：写 `a5 5a` → 只改块内 `+0x20/+0x21` → 完整还原）。
**我们的对应**：`out/gx9_dec/07_postboot3.bin`（131,072 B；TOC `load_addr = 0x17C0000` → 缓存别名 `0x05370000` → service `0x85370000`，别名公式 `dest + 0x3BB0000` 见 `info-scout.md:232-236`）。

**本轮的一个好消息**：我们 V1.5 的 postboot3 与 lfr 1.4 的那一份**逐字节相同**——

```
sha256(out/gx9_dec/07_postboot3.bin)      = 16098771484d4724dd489583aa19c08c9d624596f4369781d983ba15aef8de37
lfr 1.4 postboot3（其文档钉的 hash）        = 16098771…de37                       ← 相同
sha256(postboot3[0x000:0x400])            = 1d9f0f5e299efe4b23c30e4316757bef6fc283acf8282dedf3acbacdf541f26f
lfr 1.4 实测 before 块（真机 0x85370000）   = 1d9f0f5e…f26f                       ← 相同
postboot3[0x20:0x22]                      = ff ff
```

所以 Stage 1 打的那 2 个字节在 1.5 上**大概率仍是 `FF` 填充**。但"组件相同 ≠ 运行期块相同"（初始化/缓存），**仍必须先读再写**。

| 帧 | 动作 | 判据 | 失败即停 |
|---|---|---|---|
| 1 | `0x5c` 读 `0x85370000` | 块哈希 == `1d9f0f5e…f26f`（本机自算，恰好也等于 lfr 1.4 实测值）且 `+0x20/+0x21 == ff ff` | 停 |
| 2 | `0x9b` 读 `0x85370020` | 记录完整 16 B 回复。注意 `ff ff` 是对称值，**这一步只证明 `0x9b` 通，不能定字节序** | 停（`0x36` 不通就退回只读工具） |
| 3 | `0x9c` 写原值 `ff ff`（同值写） | ACK `0800ff0100…` | 停 |
| 4 | `0x9c` 写 `a5 5a` | ACK | 停 |
| 5 | `0x5c` 重读块 **+** `0x9b` 读 `0x85370020` | 只有块内 `+0x20/+0x21` 变、其余 1022 B 不变；**且回复字节能定 `0x36` 的字节序**（回复 `a5 5a` ⇒ `[4]` 是低地址字节；回复 `5a a5` ⇒ 相反） | 立刻写回 |
| 6 | `0x9c` 写回 `ff ff` | ACK | — |
| 7 | `0x5c` 重读 | 块哈希**回到**帧 1 的值 | 报错并停 |

> 字节序的独立第二条证据见 V4：用已验证的 `0x48` 读 **link** `0x0634fcd4`（`0x0194`），再用 `0x9b` 读 **service** `0x8634fcd4`，两条命令的值必须一致。

**为什么这一步值**：它同时证明 ①我们的传输/组帧对 ②`0x9c` 在 1.5 上确实写 RAM ③字节序 ④往返可逆 ⑤护栏判据（块哈希）可用。风险几乎为零：打的是代码段末尾的 `FF` 填充，不改任何有效指令。

### 3.3 Stage 2（可选支线 B）：策略位 `0x83f1801a`

> GX9 特有。上游没有这个字段，但它是 GX9 最短的一次"有意义的写"，且**别人已在真机 roundtrip**（`info/lfr/gx9-flashing-research.md:16-28`）。

| 项 | 值 | 等级 |
|---|---|---|
| 地址 | service **`0x83f1801a`**（link `0x3F1801A` = `eep_fix + 0x1801a` = `program + 0x9801a`） | `[O]`/`[O·外]` |
| 块 | `0x83f18000`（1 KiB） | `[D]` |
| 官方值 | `00 00`（我现场核过 `program[0x9801a]` 与 `eep_fix[0x1801a]` 都是 `0000`） | `[O]` |
| 官方块哈希（明文） | `c71ef6f5f597efa38c6ffb9875121fcf19b78da40a10628a430aec41d1dbb502` | `[O]` 本机重算 |
| 写 1 | `0x9c` 写 `01 00`（低字节 `0→1`） | `[O·外]` |
| 验证 | `0x9b` 读回 + `0x5c` 整块哈希（只 `+0x1a` 变） | `[O·外]` 同法 |
| 回退 | `0x9c` 写回 `00 00`，块哈希回到原值；或断电 | `[O·外]` |
| 语义 | policy=1 → 目录/CRC/模型/版本仍查，**ECDSA 与逐节明文 SHA-256 被跳过**（"context allowance"） | `[I]`（原生仿真 + 外部研究，未单测真机签名分支） |

**一条必须纠正的口径**：**不能**用 `0x34`（"写 settings shadow"）去改 policy。T88 在 1.5 的 `0x34`/`0x35` 里读出硬上界 **`idx < 0xC00`**，而 policy 的索引是 `0xC00D` → 必然被拒（`reports/usb-handlers.md:360-372`）。lfr 的"用 `0x34/0x35` 在模拟器里改 policy `0→1→0`"是 **1.4** 的行为，在 1.5 上不成立（或至少冲突未解）。所以 1.5 上改 policy **只有一条路**：`0x9c` 绝对写 `0x83f1801a`。判定这处冲突用 V10 的一条只读 `0x35` 即可。

**必须注意的护栏差异**：GX9 的 `eep_fix` 块里可能有 owner 专属字节（lfr 记录"七处与官方默认不同"，`info/lfr/gx9-flashing-research.md:60-66`）。所以护栏不能只写"== `c71ef6f5…`"，必须是：

```
read block(0x83f18000) 两次，必须相等            # 稳定性
要求 [0x1a:0x1c] == 00 00                        # 目标字节是官方值
若块哈希 == c71ef6f5…  → 官方默认，继续
若块哈希 != c71ef6f5…  → STOP，先 dump 并人工确认（可能是 owner 专属字节）
```

**为什么不把 Stage 2 排在 Stage 3 之前作为"主路线"**：policy=1 会**永久性地拆掉验签这个安全门**（如果被写进 `eep_fix` 持久化），而公钥槽的改动是"换成我们的钥匙"，语义上更接近上游、也更可解释。Stage 2 只作为"验证写通道能改一个有意义的字段"的可选实验，以及"包还没签出来时的临时通路"。

### 3.4 Stage 3：公钥 64 B（32 帧，上游同构，RAM 内可逆）

```
块      service 0x84622800（1 KiB，1 KiB 对齐）
槽      service 0x84622baa .. 0x84622be9（64 B）
块内    +0x3AA .. +0x3E9
```

> 为什么不用 `0x48` 的 32-bit 写（16 帧就够，且自带回读）？见 D11：它多一层服务标志门、且它与我们现有的只读闸门语义冲突；本计划刻意选**与上游逐字节同构**的 `0x9c`，好处是"GX80 那份 32 半字写在 GX9 上怎么改"只需要换地址与视图。

| 帧 | 动作 | 判据 / 失败处理 |
|---|---|---|
| 1 | `0x5c` 读 `0x84622800` | `sha256 == 3a2845f6…` → 继续；`== 2814c6c3…` → **already in requested state，0 帧写**；其它 → STOP，打印差异偏移（照抄 `gx80_pubkey_patch.py:64-69` 的处置） |
| 2 | 本地算 `want = before[:0x3AA] + pub + before[0x3EA:]` | `sha256(want) != 2814c6c3…` → STOP（说明块不是预期官方块/槽位不对） |
| 3 | 32 × `0x9c`：`addr = 0x84622baa + i`，`payload = pub[i], pub[i+1]`（**原序**） | 每个 ACK 必须 `08 00 ff 01 00…`；任一非 ACK → **立即停，不重试**，跳帧 5 |
| 4 | `0x5c` 重读 `0x84622800` | 必须 `== want` 且 `sha256 == 2814c6c3…`；`0x9b` 读 `0x84622baa` 与 `pub[0:2]` 对照（顺序按 Stage 1 结论） |
| 5 | 不一致时回滚：32 × `0x9c` 把 `before[0x3AA:0x3EA]` 写回 | 重读块哈希必须回到 `3a2845f6…`；仍不符 → 停止一切操作、断电、记录 |
| 6（可选） | 不刷包，直接断电 | 断电即恢复官方公钥（RAM only）——**这是本阶段最好的"回退"** |

**失败矩阵**：

| 现象 | 含义 | 动作 |
|---|---|---|
| 第 1 帧块哈希既不是 official 也不是 custom | 固件不是 V1.5 / 槽位漂移 / RAM≠明文（U1 不成立） | **什么都不写**，回 §5 的 V1 |
| 某个 `0x9c` 无回复 / 相机挂死 | 该地址不可访问（页权限/总线错误）——**handler 不检查地址，所以这就是唯一会拦我们的地方** | 拔电池 5 s 重进；记录；**不换地址硬试** |
| ACK 正常但帧 4 块哈希不变 | "假成功"（写到 cache 别名/被忽略） | 停；这就是 V3 的答案"不可写" |
| 帧 4 只有部分 64 B 变 | 中途失败 | 用帧 5 回滚全部 64 B |
| 帧 4 变了但 `0x9b` 顺序相反 | 字节序假设错（Stage 1 本应先发现） | 回滚；把 Stage 1 的结论写回本报告 |

### 3.5 Stage 4：SD 包（0 个 USB 帧，相机自己刷，**不可逆**）

前置（缺一不可）：

1. 容器整包重建逐字节通过（**本轮已完成**，见 §2.4）。
2. 补丁配方确定并离线校验：`program + 0x7a2baa`（公钥）、`+0x1fd030`（hook）、`+0x1f000`（288 B stub）、`header_bump 0x1c/0x2bc`（未证，需 V7 定）。
3. 签名：被签区间 `[0x2A0, 0x2A0+36*0x5C+0x4C) = [0x2A0,0xFDC)`，SHA-256 → 小端整数 → P-256 签名（私钥 `repo/installer/project/keys/gx80_custom_p256.json`），`r||s` 小端写 `0x220`，**先签名再算 `0x40` CRC32**（CRC 覆盖签名，顺序不能反——`rebuild_gx9.py:479-483` 的注释也点了这条）。
4. 卡上文件名与目录布局（V6）。
5. 电池满、卡已 flush、用户已读风险声明。

**回退**：**没有**。GX9 无公开变砖恢复方案（`reports/loader-hook.md:389-398`、`reports/installer-package.md:328-332`、`reports/FINAL-REPORT.md` §4C）。这是 Stage 4 与 Stage 1–3 的本质区别，也是本计划把 Stage 4 单独隔离的原因。

### 3.6 三级递进与可逆性一览

| 阶段 | 写什么 | 帧数 | 可逆性 | 现在能做的前置 |
|---|---|---|---|---|
| 1 | `postboot3` padding `ff ff → a5 5a → ff ff` | 5–7 | **完全可逆** | 只缺"运行期块 == 明文块"的现场读数（帧 1；明文哈希已算好 `1d9f0f5e…`） |
| 2 | policy `00 00 → 01 00 → 00 00` | 4 | 可逆（勿持久化） | 需先 dump 该块并确认无 owner 专属字节冲突 |
| 3 | 公钥 64 B（32 帧） | 32–64 | **RAM 内可逆**（断电即恢复） | 需 V1/V2/V3 全绿 |
| 4 | 包（相机刷） | 0（USB） | **不可逆** | 需 §5 的 V4–V9 全绿 + 整包重建通过（已通过） |

### 3.7 伪代码（只描述，不执行；任何一行都不许在 `--send` 之外出现）

```python
# 与上游同一语义：块哈希护栏 -> 32 次半字写 -> 整块回读
block = usb_read.block_read(0x84622800)          # 0x5c
assert sha256(block) == OFFICIAL                  # 3a2845f6…
want = block[:0x3AA] + PROJECT_PUB + block[0x3EA:]
assert sha256(want) == CUSTOM                     # 2814c6c3…
for i in range(0, 64, 2):
    frame = short_frame(0x9C, service_addr + i, PROJECT_PUB[i:i+2])   # 原序两字节
    assert frame_checksum_ok(frame) and addr_in_allowlist(service_addr + i)
    ack = exchange(dev, frame)                    # 只发一次
    assert ack == bytes.fromhex("0800ff01" + "00" * 12)
after = usb_read.block_read(0x84622800)
assert after == want                              # 这才是"写对了"
```

白名单（D7）：`0x84622baa..0x84622bea` ∪ `0x83f1801a..0x83f1801c` ∪ `0x85370020..0x85370022`（仅 Stage 1/2/3 各自的开窗），其余地址由函数本身拒绝。

---

## 4. "改包重刷"路径对 GX9 的可移植性（与签名格式的衔接）

### 4.1 先纠正一个可能的误读

上游**不是**"纯改包重刷"，也**不是**"纯写 RAM"：

- RAM 写解决的是**"谁的签名会被接受"**（相机验签器读的是 RAM 里的公钥表，`INSTALLER.md:108-110`）。
- 改包重刷解决的是**"改过的内容怎么进 flash"**（相机自己的更新器，`INSTALLER.md:99-106`）。
- 两者是**串联**的：没有 RAM 写，第一个包就过不了验签；没有包，RAM 写也没有任何持久效果（断电即失）。

### 4.2 GX9 上"纯改包重刷"成立吗？——分三种情况

| 情况 | 需要什么 | 可行性 |
|---|---|---|
| **① 包用 Panasonic 原签名**（只改 payload 不改元数据） | 不能改 TOC 里的明文 SHA-256 → 改了 payload 就必然验签失败（`g9-signer.md:162-170` 的"设计事实"） | ❌ 不可能 |
| **② 包用项目私钥重签** | 相机必须先用项目公钥验签 → **必须先写 RAM 公钥**（本报告 Stage 3） | ✅ 可行，但**不是"纯重刷"** |
| **③ 包不签名 + policy=1** | 必须先写 policy 位（RAM 或持久化）；且策略位写进 `eep_fix` 会**永久**关掉验签 | ⚠️ 别人真机装成过（1.4 候选包），但等于永久拆掉安全门 |

**结论**：GX9 上不存在"不写 RAM、只重刷"的路径。要么写公钥（等价上游），要么写策略位（GX9 特有后门）。这与上游的结构完全一致——上游也必须先写 RAM 钥匙。

### 4.3 与"已复现的签名格式"怎么衔接

我们已经把 UPD 签名格式复现到**三机型零分支**（`reports/g9-signer.md:119-130`，我现场重跑 PASS）：

```
被签消息 = image[0x2A0 : 0x2A0 + n*0x5C + 0x4C)      # 内层头 + TOC 头 + 全部 TOC 记录，不含 payload
e        = SHA-256(被签消息) 按小端整数
sig      = image[0x220:0x260]  = r||s，各 32 B 小端
pubkey   = image 对应 program 槽的 64 B，x||y 小端
GX9: n=36, 区间 [0x2A0,0xFDC)=3388 B, 摘要 7862f96f…, 公钥 program+0x7a2baa
```

衔接点（都在现有代码里）：

1. **签名**：`repo/installer/project/gx80_sign.py` 的 `sign()`/`extent()` 对 GX9 同样成立（`extent()` 用 `file[0x2e8]` 的 count 算长度，正是 `0x2A0+0x4C+n*0x5C`）。私钥已有（`keys/gx80_custom_p256.json`），公钥就是 `targets_gx9.json#project_key.public_key_le`。
2. **写签名 + 顺序**：必须先写 `0x220` 的 64 B，**再**算 `0x40` 的 CRC32（CRC 覆盖签名区）。`rebuild_gx9.py` 的 `build_package(signature=...)` 已经按这个顺序做（`:359-398`）。
3. **容器**：`port/gx9/rebuild_gx9.py` 已实现 MC282 的头部/目录/IV/明文 SHA-256/重加密/CRC，并能拼回官方签名做逐字节比对（`mode_roundtrip`）——**本轮实测 `ROUNDTRIP OK`，整包逐字节相同**。剩下的是"把官方签名换成项目签名"这一步（格式已证，设备端未证）。
4. **补丁配方**：`port/gx9/targets_gx9.json#packages.loader6.recipe` 已经是安装器能读的 schema（`pubkey`/`hook`/`stub`/`version` 四类 action），`port/gx9/package_gx9.py` 验证过 35/35；直接把 `targets_gx9.json` 指给安装器（`GX80_TARGETS=`）就能被 schema 级消费。
5. **设备端门禁**（签名之外，必须另算）：目录/模型 `MC282`/版本比较/更新 type 4 的 identity 保留/fixed-bank 准备/逻辑存储守卫。`info/lfr/gx9-flashing-research.md:60-101` 已用原生代码把这几步跑通（含"policy 0 时同一个小样验签失败、policy 1 时通过"），但**没有一条是"我们签的包被真机接受"**。

### 4.4 一条必须写在最前面的差异

上游的回滚包 `identical`（官方内容 + 项目签名）之所以能用，是因为**项目公钥已经在 flash 里**。GX9 一旦刷了我们的包，理论上也可以用"官方内容 + 项目签名"的包回到官方内容；但 ①我们还没有一个被验证过的 GX9 包 ②GX9 没有公开的"刷失败怎么办"路径 ③官方 UPD 重刷这条路在 GX9 上也没人演练过。所以本计划把"回滚"标成**未知/缺失**，而不是"有 `identical` 包就行"。

---

## 5. 必须先在真机验证的事项（按顺序，前一条不过不做下一条）

> 全部为**只读或可逆**，直到 V7。每条都写清"判据 / 如果失败说明什么"。

| # | 待验 | 怎么做 | 判据 | 失败含义 |
|---|---|---|---|---|
| **V1** | 公钥块在 RAM 里 == 明文（U1） | `0x5c` 读 `0x84622800` 1 KiB | `sha256 == 3a2845f6…` | 块尾指针在运行期被改写 → 哈希护栏失效，Stage 3 不能用块哈希做护栏，要改用"槽位 64 B 比对 + 邻域抽样" |
| **V2** | `0x9c` 在**我们的** 1.5 上可用（原语存在性） | Stage 1 帧 1–7（`0x85370000` 的 `FF` 填充） | 块哈希 before==restored，且只有 `+0x20/+0x21` 变 | 写通道在我们机身上不可用 → 整个计划停在 Stage 0 |
| **V3** | **公钥槽所在 program 区可写**（最关键；handler 已证无门禁——T88 静态 + T92 仿真都确认，剩 MMU/页权限） | Stage 3 帧 1–6；建议直接 32 帧 + 块哈希护栏（2 字节试探也要读写各 1 次、信息量却不够） | 帧 4 块哈希 == `2814c6c3…` | 只改 cache 别名/被 MMU 挡 → "不可写"成立，GX9 改公钥路线**到此为止** |
| **V3b** | 地址视图：`0x84622BAA` 与 `0x04622BAA` 哪个能读回官方点 | 两条**只读** `0x9b`（各读 64 B 或几字节），与官方点 `9f1c0f68…` 比对（T88 §4.4①） | 至少一条命中 | 两条都不通 → `0x9b` 被服务标志挡/视图假设错；写之前必须先解决 |
| **V4** | `0x36` 短回复的字节序（`0x9b`/`0x75`/`0x35`） | 两条独立探针：①`0x48` 读 link `0x0634fcd4`（已证 `0x0194`）与 `0x9b` 读 service `0x8634fcd4` 对照；②Stage 1 帧 4 写 `a5 5a` 后帧 5 的 `0x9b` 回读 | 两条都与"内存字节序"一致 | 不一致 → 文档里"`0x9b` @`0x80208000` = `0xfe2b`"是内存字节序而不是回复字节序；**写方向（`0x9c` 的 `[8:10]`）也要按同一结论复核** |
| **V5** | 策略位可读、可写、可还原（可选支线） | Stage 2 帧 1–4（`0x9c` 绝对写 `0x83f1801a`；**不用** `0x34`，见 §3.3） | 整块只 `+0x1a` 变，还原后哈希回到原值 | 与 lfr 的 1.4 结论不符 → 策略位在 1.5 上换了位置/被固定，支线 B 作废 |
| **V6** | 卡上文件名与更新提示 | 把官方 `GX9__V15.bin` 原样放卡根，按 PLAYBACK 看是否出现更新询问（**选 No**） | 出现询问 | 不出现 → 试 `MC282.upd`；两者都不行 → SD 更新路径对 GX9 需要重做 |
| **V7** | 相机接受"我们签的包" | 只能在 Stage 3 成功之后；先用**未改内容、仅重签**的包（相当于上游 `identical`）做一次 | 相机走完更新并重启 | 被拒 → 记录错误码（`0x80000064`/`65`/`66` 一类），对照 `g9-signer.md:64-82` 的门禁表 |
| **V8** | 刷后公钥持久（RAM→flash） | 冷启动（拔电池 10 s）后 `0x5c` 读 `0x84622800` | `== 2814c6c3…`（keyed） | 不持久 → 每次刷都要重新写 RAM（上游 `direct` 路由那种形态） |
| **V9** | 失败后能否恢复 | **不要主动做**；先查有没有官方 UPD 重刷成功的先例 | 无 | 已知：**没有公开方案**（`reports/FINAL-REPORT.md` §4C） |
| **V10** | 1.5 的 `0x34/0x35` 到底能不能碰 policy（解 lfr 冲突） | **只读** `0x35`：`idx=0xC00D, area=0x22` | 回 2 字节 → 1.4 行为在 1.5 成立；回 `03`（1 字节）→ 1.5 已收紧，policy 只能走 `0x9c` | 回 `03` 时**不要**再试 `0x34`；T88 §4.5 的"解释 1"成立 |

补充两条**不建议**的验证（会白烧风险预算）：`0x48` 的写选择子（等价于 `0x9c` 但绕过我们的黑名单，没有新信息）、`0x34` 写任意 shadow（有界字，语义不清）。

---

## 6. 证据与复算（本轮我现场重算的数字）

### 6.1 我重算/复核过的（都可复跑）

```text
# GX9 公钥块（官方 / custom）
sha256(program[0x7a2800:0x7a2c00])                                  = 3a2845f62a7b0afe…98ff6cc
sha256(block[:0x3aa] + project_pub + block[0x3ea:])                = 2814c6c380a6b43f…9f451807
program[0x7a2c3c:0x7a2c48] = {0x0472DCFE, 0x40, 0x04622BAA}         # 同一张三字段描述符
slot 0x7a2baa..0x7a2bea 与项目公钥：都满足 y²=x³-3x+b (mod p)       = True/True

# GX80 v1.3 同法复核（证明方法没跑偏）
sha256(out/gx80_dec/03_program.bin[0x63b800:0x63bc00])             = 2399a154…d37d  == targets.json v1.3 key.official
sha256(block[:0x1d2] + project_pub + block[0x1d2+64:])             = 272288e2…8832  == targets.json v1.3 key.custom
sha256(out/gx80_dec/03_program.bin[0x1f000:0x1f100])               = 3d6876a0…4546  == 两版 blocks.ldr.official

# 签名格式（GX9 官方包）
python port/gx9/verify_signature.py
  → signed message [0x2a0, 0xfdc) = 3388 B, 36 records
  → pure python VALID / openssl VALID / negative controls 7/7
  → verdict: signature format REPRODUCED

# 策略位
program[0x9801a] = 00 00 ; eep_fix[0x1801a] = 00 00
sha256(program[0x98000:0x98400]) = c71ef6f5…
program[0x80000:0xa0000] == out/gx9_dec/14_eep_fix.bin (128 KiB)   = True

# SD 更新名模板（我现场读到的字符串）
# SD 更新名模板（我现场读到的字节；0x5c 就是 '\'）
program[0xfc110:0xfc11d] = 61 3a 5c 25 73 2e 75 70 64 00   = "a:\%s.upd"
program[0xfc11c:0xfc129] = 61 3a 5c 25 73 65 2e 75 70 64 00 = "a:\%se.upd"

# Stage 1 的可丢弃格子（我们 V1.5 与 lfr 1.4 逐字节相同 -> 大幅降低风险）
sha256(out/gx9_dec/07_postboot3.bin)        = 16098771484d4724…aef8de37   == lfr 1.4 组件 hash
sha256(postboot3[0x000:0x400])              = 1d9f0f5e299efe4b…541f26f   == lfr 1.4 真机 before 块 hash
postboot3[0x20:0x22]                        = ffff

# 帧同构
gx80 read_packet(0x84750000) == usb_read.build_block_read(0x84750000)     = True (1030 B)
gx80 packet(0x85370020, 0xa55a) 的 [4:8]/[8:10] 布局 == lfr 实测帧        = True
（注意：[8:10] 必须放目标字节原序；把 0xa55a 当 u16 重编码会得到 5a a5，即内存被交换）

# 写原语（T88 逐指令，本轮 11:30 交付）
0x9c handler 0x053FB4AE: addr=frame[4:8] LE, val=frame[8:10] LE, strh @0x053FB4D8, ACK
                         零范围检查 / 零白名单 / 不查服务标志 / 不查对齐
0x34/0x35 上界: idx < 0xC00（policy idx 0xC00D 被拒）
flash 读驱动窗口 0x40000000..0x470BFFFF；sector write 0x041FFD9A 在 postboot5 0 引用
```

### 6.2 与既有报告的差异（按 `reports/INDEX.md` §10 的规矩：不改旧报告，在此登记）

| ID | 指标 | 旧说法 | 本轮证据 | 以谁为准 |
|---|---|---|---|---|
| W1 | GX9 整包重建 | `reports/installer-package.md:310-315` "还没有 GX9 的 encrypt + ……实现" | `port/gx9/rebuild_gx9.py` **已实现** encrypt/目录/CRC/拼签名，并有 `roundtrip` 模式 | **已有实现**；旧报告已过期 |
| W2 | 整包重建是否通过 | `_todo.json` T89 标题"往返逐字节验证"；本轮开始时 `out/gx9_pkg/roundtrip.log`（11:22）fail-closed，多 3 B | **11:30 T89 重跑 PASS + 我在 11:33 独立重跑 PASS**：`rebuilt 102,538,240 B`、`whole file byte-identical`、sha256 == `c08354c9…`（138–143 s） | **通过**（T89 可关闭）；11:22 的 fail 记录已被同路径覆盖，只在 `reports/mc282-rebuild.md` 与本报告里留有数字 |
| W3 | `0x9c` 在 GX9 上的状态 | 我们的工具"按名字硬拒"（正确），但 `reports/info-scout.md:285` 又说"公开面没有 flash 写" | **`0x9c` 是 RAM 写，且真 GX9 上成功一次并完整还原**（`info/lfr/gx9-ram-write.md`）；flash 写确实没有 | 两者不矛盾，但**"GX9 不能写"是错的**：能写 RAM，不能写 flash |
| W4 | `usb_handlers.tsv` / `reports/usb-handlers.md` | 台账 T88 的验收物；我 11:29 查时**两者都不存在** | **11:30 起两者都在**（T88 并行交付）：`out/usb_handlers.tsv` 4,606 B、`reports/usb-handlers.md` 34,721 B；本报告 §2.2 已按它重写 | **以 T88 为准**；本报告初稿的"handler 未知"已被它取代 |
| W6 | `0x34` 能否改 policy | lfr：`0x34/0x35` 在原生 replay 里改 policy `0→1→0` | T88 静态：1.5 的 `0x34/0x35` 有 `idx < 0xC00` 硬上界，`0xC00D` 必被拒 | **1.5 上不能用 `0x34`**；用 V10 的一条只读 `0x35` 最终判定（可能是 1.4→1.5 收紧） |
| W5 | 恢复方案 | `installer-package.md:328-332` "没有公开恢复方案" | 我复核了 `reports/loader-hook.md:389-398`、`FINAL-REPORT.md` | 一致，**无变化** |

### 6.3 我在本轮后台重跑的一次 `roundtrip`

```bash
python port/gx9/rebuild_gx9.py roundtrip        # 离线；不写 JSON、不碰相机；143.4 s
```

结果：**`ROUNDTRIP OK: rebuilt container is byte-identical to the official package.`**
（`rebuilt 102,538,240 B`；`sections identical 36/36`；11/11 头/目录/CRC 断言 PASS；`unsigned build differs only at 0x040 CRC32 + 0x220..0x25F signature`。）
即：§2.4 引用的 11:22 日志已过期，当前代码整包可逐字节复现。此处结论是本轮**实跑**得出，不是引用。

### 6.4 台账关系

- `T93`（本交付）：`reports/installer-write-port.md` —— 本文件。
- `T88`（handler 表）：**本轮期间已由并行任务交付**（`reports/usb-handlers.md` + `out/usb_handlers.tsv`，11:30）；本报告 §2.2 已改用它，不再依赖"引用 + 字节核对"。
- `T89`（整包往返）：**已由并行任务交付并通过**（`reports/mc282-rebuild.md`，11:34；`out/gx9_pkg/roundtrip.json` `passed: true`），与本报告 §6.3 的独立重跑一致。
- `T92`（`0x9c`/`0x48` 写语义仿真）：**已由并行任务交付**（`reports/write-emu.md`，11:36）；本报告的 §2.2/§3.4/V3 已引用它作为"零地址检查"的动态第二证据。

> 按本任务"只写本文件"的边界，我**没有**改 `_todo.json`/`CURRENT.md`（这与工作区"收工必更台账"的常驻规则冲突，故意留给 lead：T93 的关闭动作应由 lead 在本轮汇总时做）。

---

## 7. 文件边界与红线复核

- 本报告是**唯一**被写的文件。`repo/` 未改（`sys.dont_write_bytecode` 已在相关脚本里设置；本轮没有在 `repo/` 下生成 `__pycache__`）。
- 未发任何 USB 帧；未读写相机；未生成可刷包（`out/pkg/` 原样，`README-NOT-FLASHABLE.txt` 仍成立）。
- 红线复核：`0x70` 与地址 `0x40000000` 仍为永久禁用（`usb_read.py:238-244`、`CURRENT.md` §五）；`0x9c` 在**只读工具**里按名字拒绝，本计划要求新的写工具时**必须**保留同样的 deny-list，并把白名单做进原语函数（D7）。
- 本计划的 Stage 3 是"改 RAM 里的信任公钥"，属于明确的高风险动作：只应在**已备份**（`calibration_ram` 目前 `null`，所以还备份不了）、**电池满**、**有放弃一切的心理准备**、并且 **V1/V2 已绿**的前提下进行；Stage 4 在 GX9 上**没有恢复方案**，本报告不建议在任何当前状态下执行。
