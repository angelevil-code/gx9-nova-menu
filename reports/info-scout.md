# NOVA-GX9 · 外部信息侦察报告（info scout）

- 日期：2026-12-06
- 范围：同代 Panasonic 固件研究、Venus 模式字语义、触摸控制器、DC-GX9 service 命令表、NOVA 上游
- 方法：GitHub REST API（repos/commits/trees/search）+ `curl` 直取 raw 文件（本机 clone 会 early EOF）+ `web_search`；对已下载的 lfr 归档做离线 grep；**用我们自己的 `out/gx9_dec/` 明文做交叉核对**
- 只写：`reports/info-scout.md`、`info/`（新建）。`fw/`、`out/`、`repo/`、`secrets/` 只读
- 置信标注：**【已验证】**=可复跑/字节级核对过；**【仅有描述】**=对方文档自述、我们未复现；**【传闻】**=论坛/二手转述

> 一句话结论：**公开世界没有 GX9 的触摸 IC 资料，也没有任何人做过 GX9/G95/LX100 II 的 mod；但 GX9 的 service 命令表比我们以为的丰富得多（`0x34/0x35/0x38/0x3a/0x9b/0x9c/0x48`），而且我已经把 lfr 的 1.4 handler 地址在我们自己的 1.5 `postboot5` 里逐条对上了。**

---

## §0 摘要 + 与我们实测的对照

### 0.1 五条最有价值的发现

| # | 发现 | 价值 |
|---|---|---|
| 1 | **GX9 service 命令表比"只有 0x5C"宽**：`0x34`（写 settings shadow 字）、`0x35`（读 shadow 字）、`0x38`（选 bank 后读字）、`0x3a`（查 bank 清单）、`0x9b`（绝对半字读）、`0x9c`（绝对半字写）、以及 **`0x48/0x49`（半字/字读写，G9 已产品化）** | 我们不必再"盲扫 1 KiB 块"：单字快速读 + 官方写通道都有了 |
| 2 | **lfr 那次 `0x38` 失败是 selector 选错**：GX9 固定 bank 是 **area `0x22`**（64 Ki words），不是 `0x20`；`0x20` 容量报 0 → 必然报错（这条也能防止我们照抄同一个错） | 解释了对方踩的坑；area `0x22` 在 emulator 里已读到 word `0xc00d` |
| 3 | **lfr 的 1.4 handler 地址在我们 1.5 明文里能落位**：`postboot5` dest `0x1800000`，运行时缓存别名基址 **`0x053B0000`**（+`0x3BB0000`），service 别名 `0x853B0000`（+`0x80000000`）。10 个地址里 8 个前缀是标准 Thumb 函数序言（另 2 个是内联查表/被重排） | service 命令处理器、descriptor builder、frame size 表全部可定位到我们手上的 1.5 镜像 |
| 4 | **G9 有一份产品级的同类实现（2026-12-04）**：RAM-only 注入、含 C 源码 `g9_ram_tool.c` 用的正是 `0x48/0x49`，4 字节写 + 回读校验，cave `0x06A70000..0x06BA0000` | 可直接抄工程骨架（帧格式、期望值护栏、回读校验、限域） |
| 5 | **NOVA 上游没有 G9/GX9/GH5，也没有新 port13 工具**（HEAD `a9cc1b0`，v1.0.0 2026-12-02） | 别等上游；GX9 适配确实只能我们自己做完 |

### 0.2 与我们的实测对照（铁律：冲突以实测为准）

| 项 | 外部说法 | 我们的实测 | 判定 |
|---|---|---|---|
| GX9 program 基址 | lfr：`0x40000000` 经 block reader 发到 GX9 **当场冻结**，需拔电池恢复 | `0x03E80000` | **一致**（外部独立支持"GX9 不是 0x40000000 机器"）。**永不发 `0x40000000`** |
| 1 KiB 块读 | `0x5c`，1030 B 帧，地址@4..7、exclusive end@8..11、checksum@1028、terminator@1029，回复 `0x05` | 我们一直这么用 | **一致**，且字节级细节补齐 |
| `touch_scan` 相关常量 | 无任何外部资料提到 GX9 触摸 IC | 5 个常量（`0x6b0b/0x9c2e/0xce32/0x64c2/0x50c4`）在 GX9 全镜像 0 次 | **外部无数据**；我们的阴性结论仍是对触摸子系统唯一硬证据 |
| 模式字 `0x18` | lfr 的 `mode` 字段是**另一种东西**（服务寻址模式字节，必须=0），不是工作模式 | 我们观测 GX9 三态是 32 位字 `0x04f40194/0x05000194/0x05550194`，且都带低半字 `0x0194` | **语义冲突，不能混用**；详见 §2 |
| GX9 是否被 update 过 | lfr：owner 相机一直报 1.4；他们抓到的 5 个 postboot 与 1.4 逐字节吻合；1.5 复用了同一批 Linux 组件，所以"组件相同"不能证明升过级 | 我们手上是官方 `GX9__V15` 包、未上机 | 不冲突，但提醒：**别人测的"1.4 地址"要按 §4.3 的别名基址换算，不能直接当 1.5 的地址** |

---

## §1 同代 Panasonic 固件研究：还有谁在做、做到哪

### 1.1 `flickering-star/lumix-firmware-research`（lfr）— 唯一有 GX9 实测数据的库【已验证取件】

- URL：https://github.com/flickering-star/lumix-firmware-research
- HEAD 取件锚点：`645156c1f31f…`（2026-11-29T05:22:23Z）；GX9 测量文档末次改动 `7c43856b`（**2026-11-09**）
- 相比我们 12-05 的 prior-art，这次的重点不是"它存在"，而是**它现在带一个完整的更新器应用** `apps/lumix_updater/`（`protocol.py` / `models.py` / `camera.py` / `backup*.py`），也就是一份可读的、带模型 profile 与"只读白名单"的 service 协议实现。已取入 `info/lfr/`。
- 仍然**没有** GX9 的 model profile（`models.py` 只有 `DMC-GM1` / `DMC-GM1S` / `DMC-GM5`）
- 能怎么用：`protocol.py` 的帧构造/校验是现成的（比我们手搓可靠）；`models.py` 的"每机型 = ROM 页 + RAM 页 + 偏移"结构体，正是我们做 GX9 profile 该有的形状（见 §2.2）

### 1.2 `anthtogs/lumix-g9-ram-unlocker` — **本轮最大发现**（G9，2026-12-04，22★）【仅有描述，但代码可读】

- URL：https://github.com/anthtogs/lumix-g9-ram-unlocker
- 已下载：`info/g9/ARCHITECTURE.md`、`info/g9/g9_ram_tool.c`、`info/g9/inject_loader.sh`
- 是什么：DC-G9（固件 v2.7）的 **RAM-only** hack —— V-Log L、去录制时长限制、ALL-Intra 10-bit 422、机内 3D LUT、Magic Menu；USB 注入约 12 秒；**拔电即恢复原厂**；有 Web / macOS / Windows / Android 四种前端
- 为什么对我们关键（三条都是硬信息）：
  1. **它是同代（2017 Venus）同构问题的已完成解**：G9 也面对"怎么把一段代码塞进 RAM 并让它跑起来"，并且做成了产品
  2. **它给出了 G9 的 RAM 布局与 cave**：program `0x060A0000`、postboot1 `0x06BA0000`、postboot2 `0x07020000`、postboot5 `0x077A0000`；cave `0x06A70000..0x06BA0000`；零点击自动运行 stub 在 `0x06A70000`；脚本区 `0x06A80000`
  3. **它验证了两条我们迟早要踩的坑**：RAM 写后要 **flush D-cache（`0x064168A4`）/ invalidate I-cache（`0x0641698E`）** 才能执行；**吞按键事件后必须调用原生的 `clear_key_and_touch_busy_latch`（`0x064F7942`）**，否则 Playback/触摸会冻结（这条直接关系到我们的 `touch_scan` hook，见 §3.4）
- 能怎么用：`g9_ram_tool.c` 是 `0x48/0x49` 读写 opcode 的参考实现（§4.4）；`ARCHITECTURE.md` 的"安全不变量"（期望值护栏、限域、离线 Unicorn 验证 7 组）应当照抄进我们的 loader 设计
- 注意：G9 的地址/键与我们无关，**只抄方法，不抄地址**

### 1.3 `iampaulc/open-camera-firmware`（别名 `lumix-upd-toolkit`）— 仍是"encMode=3 只读"【已验证】

- URL：https://github.com/iampaulc/open-camera-firmware ｜ 58★ ｜ push 2026-12-04
- 事实：`lumix-upd-toolkit` 是**别名**（API 重定向到同一 repo id `1477894427`），不是新项目
- 它的 encMode=3 只读表里有 **GX80（25 分区）**、GM1、GM5、LF1、ZS60、SZ9 —— **没有 GX9 / G95 / LX100 II**
- `keys.json` 只有 `GM1`、`GM5` 两把 key（已取：`info/lfr/ocf-keys.json`）→ **没有任何公开的 GX9 key**（阴性证据，可写进报告反驳"别人已经解了 GX9"的说法）
- 能怎么用：`brands/lumix.mjs` 可当我们 UPD 解析的第二实现做交叉校验；encMode=3 解析路径与我们的容器认知一致（`panasonic@0x200`、ECDSA@0x220、`UPD@0x2A0`、92 B 目录项@0x2EC、条目含明文 SHA-256 与 IV）

### 1.4 2026-11/12 新出现、值得扫一眼的（都不含 GX9）

| 仓库 | 日期 | 星 | 价值 |
|---|---|---|---|
| `LoredCast/lightbulb` | 2026-12-05 | 10 | S5 II 自定义软件；全画幅，方法不迁移 |
| `qh7574/s1-emulator` | 2026-12-04 | 0 | QEMU 跑 S1；我们已有 GX8 模拟器（`gavenomix/lumix-gx8-emulator`）更贴近 |
| `joshmadison/lumix-lf1-firmware-research` | 2026-12-02 | 1 | LF1（Venus，encMode=3 同级）；可当"同容器、不同机型"的解析对照 |
| `nfstyas/lumix-s9-reverse` | 2026-12-05 | 0 | S9 固件提取 |
| `Better-Lumix/community` | 2026-12-03 | 3 | 社区文件/工具聚合 |
| `LumiMod/Lumix_Tool` | 2026-12-05 | 104 | 仍是 **S5 专用**（README 明写） |
| `Rzbck/OpenGH5` | — | — | 仍只有路线图，无产物（与 prior-art 一致） |

### 1.5 结论：**LX100 II / GX9 / G95 至今无人做过**

- 我用 GitHub 搜索按 `pushed_at` 排序扫了 40 个最近更新的 `lumix` 仓库（2026-12-02 ~ 12-05）：**没有任何 GX9 / G95 / LX100 II 的固件研究或 mod 仓库**
- 镜像世界 `mirrorlessworld.com/hacks.php?sys=mft` 至今把 GX9 归到"公开研究仓库覆盖 service USB / 更新验签"，即 lfr，没别家
- Magic Lumix 把 GX9 列在 to-do（prior-art §4.1，**【传闻】**，EOSHD 帖），2026-12 仍未见发布
- **含义**：GX9 的首发窗口还在我们手上；同时也意味着**没有旁证可抄**，只能靠我们自己的实测 + G9 的方法学

---

## §2 Venus 引擎的 memmode / 模式字语义

### 2.1 先说一个必须避免的命名撞车【已验证（源码级）】

lfr 的 `models.py` 里每机型都有 `mode=…, mode_offset=…`，看起来像"内存模式"，**但它不是**。`camera.py` 的用法是：

```python
if pages[spec['mode']][spec['mode_offset']] != 0:
    raise CameraError('Reconnect the camera in the standard service USB state')
```

即：**`mode` = "服务寻址模式字节"，正常必须为 0，非 0 表示相机不在标准 service USB 状态**（写操作前的守卫）。

- GM5：`0x702FF800 + 0x5D`；GM1：`0x7024AC00 + 0x2AD`；GM1S：`0x702EE000 + 0x389`
- **结论**：看到 lfr 的 "mode" 不要往 NOVA 的 `memmode_word` 上套。二者一个是"传输状态"，一个是"相机工作模式"。

### 2.2 但这里有一个真正有用的结构【仅有描述 + 可迁移】

GM 系列的 "mode 字节" 是 **RAM 页基址 + 机型相关偏移** 的单字节，且 **偏移随机型大幅变化**（0x5D / 0x2AD / 0x389）。这说明 Venus 的模式类状态：

- 不在固定地址，而是"**每机型一个 RAM 页 + 一个偏移**"；
- 值域是**小整数枚举**（GM 侧只判 `==0 / !=0`）；
- 找它的办法不是扫字节，而是**先用别的手段定位 RAM 页，再定偏移**。

我们现在的处境正好相反：我们知道 `0x634fcd4` 这个字在三种模式下的取值，但**不知道它所在页的语义**。lfr 的结构提示了一条更省事的路：**先找页，再找偏移**（页往往能从"同体 getter 家族"或初始化拷贝里认出来）。

### 2.3 G9 给了一个"模式字长什么样"的完整样本【仅有描述（作者自证）】

`info/g9/ARCHITECTURE.md#L85-L87` 给了 G9 v2.7 的两个已定位运行态：

| 全局 | 地址 | 类型 | 值域 |
|---|---|---|---|
| `ACTIVE_SCREEN_ID` | `0x081B6218` | `uint16_t` | `0x1001` Live View / `0x100C` Focus Bracketing / `0x1030` Q.Menu / `0x3001` Playback / `0x5001` Main Menu |
| `FSM_STATE_ADDR` | `0x081B6254` | `uint32_t` | `1` Live View / `2` Playback / `5` Post Focus Playback |

这解释了我们那个 `0x18` 的来路：**Venus 用"状态机枚举字"+"屏幕 ID"两个字共同描述工作模式**，NOVA 在 GX80 上只比较了其中一个（`0x18` = 24 = 某种状态/模式编号），并没有比较屏幕 ID。

**这直接给出 GX9 适配的两个候选写法**（都比重写 NOVA 的整段比较逻辑便宜）：
1. 找 GX9 的 `FSM_STATE_*` 字（值域应是 1/2/5 这类小枚举），用它替代 `0x18`；
2. 保留 `memmode_word` 的三态字，但把比较从"等于字面量"改成"查一张 GX9 自己的枚举表"。

### 2.4 我们那三个值：像指针，但证据指向"打包值"【我方推断，待真机】

观测：回放 `0x05550194` / 拍照 `0x04f40194` / 录像 `0x05000194`。三个字的**低半字完全相同（`0x0194`）**，只有高半字在变。

- 若真是"模式描述符指针"，三个不同模式指向三个不同结构体，**低 12 位同时相同是极小概率事件**；
- 更像是 **`(高半字=类别/状态, 低半字=0x0194 标志位)` 的打包字**，或三个相邻描述符页里偏移相同的一项；
- 另外注意：`0x04f40194` 这类地址**既不在 program（`0x03E80000..0x04870000`），也不在 postboot 运行时别名（`0x04C30000` 起）** 的常规区间里，直接当指针解引用会跑飞。

**建议判据**（真机，只读）：对 `0x634fcd4` 附近做 `0x5c` 读 1 KiB，看是"一个自洽结构体"还是"散落的字"；再切三次模式对比**相邻字节**是否一起变。若只有这一个字变 → 它是纯状态值，不是指针。

---

## §3 触摸控制器：GX9 是否换型

### 3.1 公开面：**没有任何来源给出 GX9 的触摸 IC 型号或初始化序列**【阴性结论，已验证检索】

- lfr 的 GX9 全部文档（`gx9-*`，13 篇）里没有一个字提到触摸面板/触摸 IC/触摸驱动
- 它发布的 `evidence/gx9-kernel-symbols.json`（已核）**只是 kallsyms 表的元数据**（表地址 `0xc0350f20`/`0xc036b410`/`0xc03b6190`、抓取区 `0x80200000..0x80800000`），**不含 26,938 条符号本体** → 想从 Linux 驱动名反推触摸 IC 这条路，公开数据是断的
- G9 的 `ARCHITECTURE.md` 只出现 "Touchscreen" 作为**行为**（吞事件会冻结它），没有任何 IC 信息
- 中文维修帖（小红书"GX9 更换显示屏"）只谈排线/背光，不涉及触摸 IC；eBay 上 GX9 的屏是 "LCD Display Screen With Shell Unit"，触摸层与屏一体，**拆机也读不到型号**
- 唯一可能写 IC 名的地方是 **service manual 的 §11 Block Diagram / §12 Wiring Connection Diagram**（见 3.2）

### 3.2 GX9 service manual：存在，但公开可得的只有目录层级【仅有描述】

- lfr 引用：**Panasonic service manual `DSC1803005CE`**，§6.1（第 33 页）给出临时 service 入口；托管在 Scribd（`panasonic-service-manual-gx9`），需登录
- 检索到一个二手站点声称托管该手册 PDF（TOC 含 "11 Block Diagram / 12 Wiring Connection Diagram"）。**我没有下载、没有打开**：域名不可信、非官方托管，风险大于收益
- 建议：若要拿 IC 型号，走 **Panasonic 授权维修渠道/购买官方手册**，或直接在板子上读丝印 —— 不要从随机镜像站下载 PDF

### 3.3 我们已有的证据仍然是最硬的【我方实测】

| 证据 | 内容 |
|---|---|
| 常量通道 | GX80 触摸初始化函数 `FUN_00370092` 对寄存器 `0x1c` 连写 15 个 2 字节值（含 `0x6b0b/0x9c2e/0xce32/0x64c2/0x50c4`）；这 5 个常量在 GX9 三个镜像里 **0 次出现** |
| 形状通道 | `touch_scan` 238 B（`tbb` 跳转表，状态字 `+0x14`，值 0..4）→ GX9 172 B（比较链，状态字 `+0x20`，值 0..3） |
| 调用位通道 | 唯一调用者的 GX9 孪生体在同一调用位改成 `FUN_041f8db4(rec,1)` —— 这条仍是 medium 的唯一支撑 |

**结论（可写进对外说法）**：GX9 的触摸**实现被重写了**（不是同一控制器、不是同一初始化序列、状态机形态也不同）。但"换了哪颗 IC"属于**公开数据无法回答**的问题；我们的 5 常量缺失是比任何传闻都强的证据。

### 3.4 但有一条**可直接用的行为学知识**，能救我们的 touch hook【仅有描述（G9 作者自证），高价值】

`info/g9/ARCHITECTURE.md#L63-L66`：

> 在 `FSM_EVENT_DISPATCH`（`0x063F299C`）层吞事件会绕过 Panasonic 的 post-dispatch 清理，**冻结 Playback/Touchscreen**；把 hook 移到叶子分发器 `0x063F2482`，并且**每次吞键都调用原生 `clear_key_and_touch_busy_latch`（`0x064F7942`）**，按键与触摸才能保持 100% 响应。

对我们的直接含义：

1. NOVA 的 `touch_tramp` 是"替换 `bl 0x3700f6`"（`reports/gate-fix.md`），**属于在消费点拦截**；如果 GX9 侧也有一个"touch busy latch"，拦截后不清它，就会出现"菜单能开、但触摸/回放卡死"
2. 上线前必须做的一件事：在 GX9 明文里找 `touch_scan`（`0x41f8db4`）**调用者链里是否有 busy-latch 清理**，并对照 G9 的 `clear_key_and_touch_busy_latch` 形态（读-改-写一个标志位）
3. 这条也是 `touch_scan` 从 medium 升 high 的一个**行为判据**：断点看到 `0x41f8db4` 每个扫描周期被调、返回 1 时触发与 GX80 相同的 msg，且 busy latch 被清 → 可升

---

## §4 DC-GX9 的 service 模式 / 命令表（本报告最实用的一节）

### 4.1 GX9 实测接受/拒绝表（对方在真机 GX9 fw1.4 上做的）【仅有描述（对方实测）；其中 `0x5c` 我们已独立复现】

| Op | 帧 | 语义 | GX9 实测结果 |
|---|---|---|---|
| `0x34` | 16 B class 8 | 写一个**有界字**到 settings RAM shadow | 原生 handler `0x053fbaf4`；emu 里 `0→1→0` 通过；**真机未发** |
| `0x35` | 16 B class 8 | 读一个**有界字**（shadow） | ✅ 校验有效，`0x36` 回复带稳定数据（真机） |
| `0x38` | 16 B class 8 | 选 bank 后读一个字 | ❌ selector `0x20` → 错误回复 status `03`；✅ **selector `0x22` 可用**（emu 已读 `0xc00d`，真机未发） |
| `0x3a` | 16 B | 报 area 标识与容量 | 回复 opcode `0x3b`；列出 `0x10/0x11/0x21/0x22/0x30` |
| `0x3e` | 任意 | — | 只回显请求，**无读取能力** |
| `0x48` | 16 B class 8 | **半字/字 读写**（带 read/write + 宽度选择位），回 `0x49` | GX9 dispatcher 里**存在**；emu 通过；某状态下被 service flag 挡；**真机未发** |
| `0x4a` | 16 B | 写 + ACK 相关路径 | emu 通过；真机未发 |
| `0x5c` | 1030 B class 1 | 绝对区间读，**必须正好 1024 B** | ✅ **可用**（真机，我们自己也在用） |
| `0x70` | — | 老机型 program-relative 读 | ⚠️ **超时 + 相机冻结，需拔电池恢复；不要试** |
| `0x75` | 16 B class 8 | RAM-relative 读：`0x80000000 + 2×index` | ✅ 9 个位置校验通过（真机） |
| `0x9b` | 16 B class 8 | **绝对半字读**，回 `0x36` | ✅ 真机验证（`0x80208000` 读回 `fe 2b`） |
| `0x9c` | 16 B class 8 | **绝对半字写** + ACK `0x01` | ✅ 真机验证一次（`0x85370020` 写 `a55a` 并完整还原） |

帧长表（原生 size lookup `0x053fbf22`）：class `0x08`=16 B、`0x01`=1,030 B、`0x02`=32,774 B、`0x03`=8,198 B、`0x04`=4,102 B、`0x05`=106 B、`0x10`=262 B。【仅有描述】——**别拿大帧去试**（对方记录"更大帧尝试失败"）。

### 4.2 精确帧格式（可直接照抄）

**读 1 KiB（`0x5c`）**——`info/lfr/protocol.py`：

```python
result = bytearray(1030)
result[:4] = b"\x01\x00\xff\x5c"          # class 1, seq 00/ff, op 0x5c
struct.pack_into("<II", result, 4, address, address + 1024)   # 地址, exclusive end
result[-2] = sum(result[1:-2]) & 255      # checksum @1028
result[-1] = 0                            # terminator @1029
```

回复：class `1`、op `05`、1024 B 数据自偏移 4 起、`checksum@1028`、`0@1029`。

**写半字（`0x9c`）**——`info/lfr/gx9-ram-write.md` 给了真机实发帧：

```
08 00 ff 9c | 20 00 37 85 | a5 5a | 00 00 00 00 | 76 00
             └ 0x85370020 ┘└ data ┘                └ck┘└0┘
成功 ACK: 08 00 ff 01 00 00 00 00 00 00 00 00 00 00 00 00
```

**USB 传输层**（`info/lfr/porting-to-other-models.md` + `gx9-usb-native-protocol.md`）：

- `VID:PID = 04da:2370`，config 1，interface/alt 0，端点 **bulk OUT `0x01` / bulk IN `0x82` / interrupt IN `0x83`**（高速 512 B 包，全速 64 B）
- 每次事务三段：`vendor setup 40 00 00 00 00 00 00 00` + OUT → `40 00 00 00 01 00 00 00`（index 1）+ 先读 **1 字节 response class** → 再 index 1 + 读整帧
- 这一步是 lfr 早期踩过的坑：把那 1 字节当成"帧不完整"是错的

### 4.3 我们已经把 lfr 的 1.4 handler 落到自己的 1.5 明文里了【已验证（地址映射 + Thumb 序言字节）】

推导（可复跑，见本节末命令）：

- `postboot1..5` 的运行时布局：dest + `0x3BB0000` = **缓存别名**；再加 `0x80000000` = **service 别名**（lfr 的 `0x847f0000/0x84c30000/0x85370000` 正好对上我们的 postboot1/2/3，且字节数完全一致：4,456,448 / 7,602,176 / 131,072）
- 于是 **GX9 `postboot5`（我们 `09_postboot5.bin`，1,835,008 B，dest `0x1800000`）的运行时缓存别名基址 = `0x053B0000`**

在 `out/gx9_dec/09_postboot5.bin` 上逐条核对 lfr 的 1.4 地址（偏移 = 地址 − `0x053B0000`）：

| lfr 地址（1.4） | 我们 1.5 的字节 | 判定 | 角色 |
|---|---|---|---|
| `0x053fbaf4` | `2d e9 f0 41` = `push.w {r4-r8,lr}` | ✅ 函数入口 | op `0x34` handler |
| `0x053fb9b6` | `f0 b5` = `push {r4-r7,lr}` | ✅ | op `0x35` handler |
| `0x053fba3e` | `f0 b5` | ✅ | op `0x38` handler |
| `0x053fa8d0` | `2d e9 f1 4f` = `push.w {r0-r11,lr}` | ✅ | op `0x3a` handler |
| `0x053fb4e0` | `b7 49 03 22 30 b5` | ✅（push 在 4 字节后） | op `0x9b` handler |
| `0x053fb4ae` | `c4 4a 00 21 10 b4` | ✅（push {r4}） | op `0x9c` handler |
| `0x053f8076` | `7c b5` = `push {r2-r6,lr}` | ✅ | 接收 wrapper（`USBMNT` 路由） |
| `0x054015a0` | `2d e9 ff 4f` = `push.w {r0-r11,lr}` | ✅ | 设备描述符构造器 |
| `0x053fbf22` | `04 28 16 d0 06 dc`（比较链） | ⚠️ 非入口，像内联的 size 查表 | frame class → 帧长 |
| `0x053fbd16` | `c6 49 09 89 61 29 5b d0` | ⚠️ 非典型序言（1.5 可能重排/被内联） | "第一级命令分发器" |

**含义**：`0x34/0x35/0x38/0x9b/0x9c` 五个 handler、接收 wrapper、descriptor builder 我们**现在就能在 Ghidra 里按地址切函数**（不用再满镜像找）。分发器 `0x053fbd16` 需要我们在 1.5 上重建（从 `0x053f8076` 的调用点往回收敛更快）。

复跑命令：

```bash
cd nova-gx9 && python - <<'PY'
d=open('out/gx9_dec/09_postboot5.bin','rb').read(); B=0x053B0000
for a in (0x053fbaf4,0x053fb9b6,0x053fba3e,0x053fa8d0,0x053fb4e0,0x053fb4ae):
    print(hex(a), d[a-B:a-B+4].hex(' '))
PY
# 期望：2d e9 f0 41 / f0 b5 / f0 b5 / 2d e9 f1 4f / b7 49 03 22 / c4 4a 00 21
```

### 4.4 G9 的 `0x48/0x49`：我们缺的"4 字节 + 回读"读写器，有现成 C 实现【仅有描述（代码可读，逻辑自洽）】

`info/g9/g9_ram_tool.c#L69-L110`：

```
req[0]=0x08  req[1]=0x00  req[2]=0xff  req[3]=0x48
req[4]=is_write(0/1)   req[5]=is_u32(0/1)
req[6..9]=addr(LE32)   req[10..13]=value(LE, u16 只用 10..11)
req[14]=checksum(req,16)  req[15]=0
reply: req[3]==0x49，带 readback 值（写操作也回读）
```

- G9 用它做 **1 万~2 万字级**的 payload 注入（`inject_loader.sh` + cave `0x06A70000..0x06BA0000`，每 4 B 一帧、逐帧回读校验）
- GX9 侧 `0x48` 在 dispatcher 里**存在**（`gx9-usb-native-protocol.md`：halfword/word access，回 `0x49`，含 read/write 与宽度选择位），且 emu 已跑通，但"某 service flag 非 0 时会挡下且不改 RAM"。**真机从未试过。**
- 能怎么用：**先只读**（`is_write=0`）打一发已知 RAM 字，若回 `0x49` 且值对 → 我们就白得一个 4 字节读写器，比 `0x9c` 快一倍且自带回读。

### 4.5 关于"写 flash / ADJ"：公开面是**明确的没有**

- lfr：`0x9c` 只是 RAM 写；"no flash writer established"；`0x34/0x35` 只改 shadow，"persistent commit is not established"
- G9 unlocker：全部 `Volatile DRAM Only`，作者把"绝不触碰 NAND/EEPROM/NVRAM"写成第一安全不变量
- GX9 的持久化路线在公开数据里只有两条：**改 UPD 目录半字（`0x03f1801a`，lfr 真机 roundtrip 过）** 与 **SD 卡 `MC282.upd` 路径**（prior-art A2 已记）
- 结论：**不要指望 service 模式给你 flash 写**。我们"SD 卡 loader"的路线是正确的，service 模式应该只当**读 + 临时 RAM 验证**工具

### 4.6 安全红线（外部踩过的坑，直接照抄）

1. **`0x40000000` 冻结 GX9**（lfr 真机）；`0x70` 超时并冻结（lfr 真机）→ 两条都别再试
2. **大帧别试**：class `0x02/0x03/0x04` 的请求对方记录为"物理尝试失败"
3. **`0x5c` 区间必须正好 1024 B 且对齐**（我们的实现已满足；`protocol.py` 甚至强制 `address & 1023 == 0`）
4. 写操作前必须**读回原值**并**写后回读**（lfr 与 G9 都是这么做的）；`0x9c` 的 ACK 本身不算证据

---

## §5 NOVA 上游：有没有新机型 / 新 port13

### 5.1 结论：**没有**【已验证】

- HEAD：`a9cc1b0e83dbb9e46ed2e8461c1ce703b6fa3fb1`，commit `2026-12-02T16:54:40Z`（author date `2026-11-24T08:55:54Z`）
- 提交信息：`Native NOVA Installer & Webcam apps, Remove NOVA, Film WB, firmware 1.3 status; docs and site updated`
- 最新 release：**`v1.0.0`**（published `2026-12-02T15:46:37Z`），发布说明里机型仍是 **DMC-GX80 / GX85 / GX7 Mark II**，固件 **1.2 / 1.3**
- README badge 同样是这三个机型；`docs/` 里**没有** G9/GX9/GH5/G85/G95 字样
- `developer/tools/port13/` 仍是 v1.2→v1.3 那套（`addrmap_v12_v13.tsv`、`bindiff2.py`、`mkmap.py` 等），**没有**新增跨机型工具
- 本地 `repo/` 快照已包含该 commit 的全部目录（`app/ installer/ site/ developer/ webcam`）→ 我们**没有漏掉上游任何东西**

### 5.2 但上游新增了两件对我们有用的事

1. **`docs/region-unlock.md` + 临时 service mode 的标准入口**：`P` 档 + 按住 `PLAYBACK + AF/AE LOCK + RIGHT` 开机；这也印证了 GX9 手册的 `Playback + AF/AE LOCK + Right`
2. **NOVA Installer 的"一次安装 + 之后纯卡"形态**已经产品化（Windows/macOS/Linux + Remove NOVA），这正是我们 GX9 loader 该怎么交付的模板（与 prior-art B7 `wonder-lantern-z30` 同构）

### 5.3 含义

- 上游**不会**替我们解决 GX9；`memmode_word` / `touch_scan` 这两个 `#error` 只能自己解
- 也别指望上游改 SDK 结构：`sdk/gx80.h` 里 43 条入口的形状已定，我们的 `gen_sdk_gx9.py` 继续对齐它就行

---

## §6 最值得马上试的 5 条（按性价比排序）

### ① 用 `0x38 + area 0x22` 读固定 bank（含先发 `0x3a` 查清单）——纯读，风险最低

- **做什么**：先发 `0x3a`（16 B，无条件字段）拿 area 清单，确认 `0x22` 存在且 65,536 words；再发 `0x38` + area `0x22` + index `0xc00d`，读 `0x03f1801a`（我们的更新策略半字，已知官方值应为 `0`）
- **判据**：`0x38` 回 `0x36` + 2 字节 `00 00`；`0x3a` 回 `0x3b` 且列出 `0x10/0x11/0x21/0x22/0x30`
- **收益**：一次拿到"固定 bank 可读"的证明，等于把 128 KiB 的 settings/driver 影子打开（lfr 说 `0x38` 会从 flash-driver `0x40e00000` 拉整个 128 KiB 到 service buffer `0x193d6800`）
- **风险**：低（读）。**但也别急**：lfr 明确说这个请求"尚未发到相机"，我们做第一发时应只发 `0x3a`
- 参考：`info/lfr/gx9-usb-native-protocol.md` 上半

### ② 用 `0x9b`（单字读）钉死 `memmode_word`——成本比 `0x5c` 低 1000 倍

- **做什么**：切三次模式（回放/拍照/录像），每态用 `0x9b` 读 `0x634fcd4`、`0x634fc9c` 及其**相邻 ±8 字**；同时读 `0x634fc00` 块内其它候选
- **判据**：三态下"只有一个字在变、邻居不动" → 确认是纯状态字（不是结构体指针）；若邻居一起变 → 是描述符指针，需要按 §2.4 换策略
- **收益**：`memmode_word` 从 REFUSE 到可定，直接解锁一条 `#error`
- **风险**：低（`0x9b` 真机已验证）
- 参考：§4.1、`info/lfr/gx9-memory-reads.md#L219`

### ③ 试一发 `0x48` 只读——可能白得 G9 同款的 4 字节读写器

- **做什么**：`08 00 ff 48 00 00 <addr LE32> …`（`is_write=0, is_u32=0`）打一个**已知正确值的 RAM 字**（例如 `0x05eb23c0` = `quality_list`，我们已经 high 定案，前 2 字节已知）
- **判据**：回复 `req[3]==0x49` 且值对我们的已知字节 → 成功；若回 `0x01`/错误 → 说明被 service flag 挡（lfr 记录过这种情形），换状态再试一次即可放弃
- **收益**：4 B/帧 + 自带回读，注入 21 KB 级 payload 的时间从"几乎不可行"变成"几分钟"
- **风险**：中低。**只发读**；一旦要通过它写，必须照 G9 的三条护栏：期望值比对、限域（只写已验证 cave）、写后回读
- 参考：`info/g9/g9_ram_tool.c#L69`、`info/lfr/gx9-usb-native-protocol.md#L84-L92`

### ④ 把 `touch_scan` 从"找函数"推进到"找 busy-latch 清理"

- **做什么**：在 GX9 明文里，从 `touch_scan = 0x041f8db4` 的唯一调用者 `0x3f793c6` 往回看，找"吞掉触摸事件后是否清某个 busy 标志"；对照 G9 的 `clear_key_and_touch_busy_latch`（`0x064F7942`）形态找 GX9 对应物
- **判据**：找到"读-改-写单字节标志"且被触摸/按键路径调用 → 我们的 `touch_tramp` 必须显式调用它（否则菜单能开、触摸卡死，这是 G9 作者踩过的坑）
- **收益**：把 `touch_scan` 的行为风险从"未知"降到"已知要清 latch"；这也是 medium→high 的行为证据之一
- **风险**：纯静态，无风险
- 参考：`info/g9/ARCHITECTURE.md#L63-L66`

### ⑤ 拿 GX9 **1.4** 官方包，把 lfr 的 256 条 opcode 路由"变成我们自己的"

- **做什么**：从 TousLesDrivers 的 1.4 存档（`GX9__V14.zip`，lfr 记录官方 URL 已 404）取回，用我们自己的 `kit/` 解密并校验（35 个非空组件 SHA-256 全对），然后把 `postboot5` 按 §4.3 的别名基址加载，用 Ghidra 从 `0x053f8076` / `0x054015a0` 收敛到分发器，导出"256 条 opcode → handler"
- **判据**：能复现 lfr 说的"`0x70` 冻结 / `0x38`+`0x20` 报错 / `0x48` 被 flag 挡"这三条**在我们的 1.4 镜像里**都可静态解释
- **收益**：命令表从此是我们自己的产物（不依赖别人的私有 capture），并且 1.4↔1.5 差分能直接告出 1.5 改了哪些 handler
- **风险**：低（纯离线）。注意：**别把 1.4 包和我们 1.5 包混装**
- 参考：`nova-work/lumix-firmware-research-main/docs/gx9-firmware-decryption.md#L41-L45`

### 明确不要做

- ❌ 发 `0x70`（真机冻结）｜❌ 碰 `0x40000000`（真机冻结）
- ❌ 发 class `0x02/0x03/0x04` 大帧
- ❌ 在 service 模式里找 "flash 写 / ADJ opcode"（公开数据里没有；两条独立路线都表明不存在或被 flag 挡）
- ❌ 把 lfr 的 `mode` 字段当 `memmode_word`（§2.1）
- ❌ 从 `greylikesnesting.com` 之类站点下 service manual PDF

---

## §7 已下载（`info/`，15 个文件，全部带 hash）

见 `info/SOURCES.md`（含每个文件的 sha256、上游 HEAD、许可与"有意未下载"清单）。要点：

| 目录 | 内容 |
|---|---|
| `info/lfr/` | `protocol.py`（帧构造参考实现）、`models.py`（机型 profile 结构）、`porting-to-other-models.md`（**opcode 表 + USB 端点 + 事务三段**）、`gx9-memory-reads.md`（**GX9 实测接受/拒绝表**）、`gx9-usb-native-protocol.md`（**handler 地址 + bank 语义 + 0x48/0x49**）、`gx9-ram-write.md`（**0x9c 真机帧**）、`gx9-flashing-research.md`、`gx9-usb-service.md`、`gm1-usb-service.md`（1 KiB 读的 dispatch 细节）、`ocf-keys.json`（阴性证据：只有 GM1/GM5） |
| `info/g9/` | `ARCHITECTURE.md`（G9 RAM 布局 / cache 维护 / touch busy latch / 安全不变量）、`g9_ram_tool.c`（**0x48/0x49 参考实现**）、`inject_loader.sh` |
| `info/nova/` | `UPSTREAM-AUDIT.md`（上游 commit/release 审计） |

---

## §8 没拿到 / 下一步侦察方向

1. **GX9 触摸 IC 型号**：公开数据为零。可行路径只有 (a) 官方 `DSC1803005CE` 手册 §11/§12，(b) 板级丝印，(c) lfr 那批 RAM capture 里若含触摸驱动的初始化写入（他们没发布 raw capture）。**建议：先按 §3.4 做行为学验证，别为 IC 型号卡住**
2. **`0x38`/`0x3a`/`0x48` 的精确请求字节**：lfr 只给了"字段含义"没给完整请求十六进制。**最稳的来源是我们自己**：按 §4.3 的 handler 地址反编译（`0x053fba3e` / `0x053fa8d0` 已可切函数）
3. **GX9 的 model profile**：`models.py` 的结构（`policy_rom/policy_ram/mode/key_page` + 偏移）可以照抄一个 `DMC-GX9` 条目 —— 我们已经有 key 页候选（`0x8d0284`，lfr 记录）与 policy（`0x03f1801a`），差的只是 RAM 页
4. **Magic Lumix 是否已做 GX9**：截至 2026-12-06 无新证据（**【传闻】**级别，EOSHD 帖未更新）。不必为它调整计划
5. **未探索**：`Better-Lumix/community`（2026-12-03）与 `mirrorlessworld` 的 GH5 map 页可能有新的 Venus 文档索引，本轮未展开（价值低于上面 5 条）
