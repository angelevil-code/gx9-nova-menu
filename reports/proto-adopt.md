# 吸收 `HNGSeries/lumix-g97-reverse` 的 USB 协议表（proto-adopt）

> 触发：`_todo.json` **T84**（并覆盖 **T55** 的清单扩展）。
> 对象：`https://codeload.github.com/HNGSeries/lumix-g97-reverse/tar.gz/refs/heads/main`
> → `info/github/HNGSeries__lumix-g97-reverse/`（tar.gz sha256 `a6b27b82cc0cee6548d1bc6db20c6995ad8d67f5577f263217d7f7451de9281a`，MIT，2026-11-18；README + 全部 11 个 `.py` 都读过（协议相关的 5 个逐行读，其余按需通读）。
> 对拍基准：`port/gx9/usb_read.py`（**改前**：`0x38`/`0x48`/`0x5C`）＋ 三份独立来源：
> `info/lfr/gx9-usb-native-protocol.md`（lfr 从 GX9 1.4 `postboot5` 解出的 256 条 opcode 分发表）,
> `info/lfr/gx9-memory-reads.md`（lfr 在**真机 GX9** 上的读实验）,
> `info/g9/g9_ram_tool.c`（G9 真机工具，我们 `0x48` 的来源）。

---

## 0. 结论摘要（先看这 8 条）

1. **新增 3 个只读 opcode：`0x9B`、`0x75`、`0x35`**（改后 `usb_read.py` 共 6 个只读 op）。
   三个都**不是**真机验证过的，全部标注 `[NOT verified on our body]`，见 §6 验证阶梯。
2. `0x5C` 块读、帧长表、校验公式、**每个 phase 前的 `ctrl(0x40,0,0,{0,1})`**：**逐条一致**，
   参数也对得上（`wValue=0`，`wIndex` 0/1，无数据相）。我们不用改。
3. `0x75`（RAM 相对字读）在 G97 仓库里**只有一句 docstring，没有一行实现**；
   真机证据来自 lfr（GX9 九点校验）。所以它**不能**记成"G97 验证过"。
4. 顺带查出一条**地址视图不变量**：`0x48` 吃 **link/runtime** 地址（`0x0634fcd4`，我们真机读过），
   `0x5C`/`0x9B`/`0x75` 吃 **service** 地址（`link + 0x80000000`）。三个新 opcode 的验证因此有了
   "拿同一个已知格子对三条路"的判据（§6.3）。
5. **`0x38`（我们现有的 identify 路径）在 GX9 上已知报错**：lfr 记录真机 `0x38 + selector 0x20 + index 0x3f80`
   回来的是错误帧 `0800ff01030000000000000000000300`（状态 `03`），其 emu 逐字节复现了这一条。
   我们保留它只为"能复现这条错"，**不是**可用读路径（我们自己**没有**发过 `--identify`）；可用替代是 `0x35`。
6. 修掉一个**只读性漏洞**：`0x48` 的 `[4]` 是读/写选择子。改前 `assert_read_only()` 只查 opcode，
   `0x48 + [4]=1 + 值在 [10:14]` 就是**一次 RAM 写**，却能通过闸门。现已硬拒。
7. 修掉一个**文档/示例错误**：模块 docstring 的 `--block 0x84750200` 不是 1024 对齐，
   照抄必然 `ValueError`。已改为 `0x84750000`（key 在块内 `+0x2c4`，见 §8 第 1 条）。
8. 离线自检 **43/43 通过**（`python port/gx9/usb_read.py --selftest`），**没有连任何相机**。

---

## 1. 它到底写了什么（逐文件清点，避免"README 当事实"）

| 文件 | 与本任务相关的声明 | 性质 |
|---|---|---|
| `README.md` | 传输/端点、16 B class-8 帧、`ctrl(0x40,0,0,{0,1})` 每 phase、回复=1 B 类型+整帧、`0x9b`/`0x5c`/`0x9c` 三条"Ops confirmed"、`0x70`+`0x40000000` 冻结、入口 `DISP+AF/AE LOCK` | 作者自述；部分真机（G97） |
| `lumix_native.py` | 帧长字典、通用帧布局、**`0x75`/`0x35`/`0x38` 的语义与操作数位置**（docstring 第 28–36 行）；实装只有 `read_block`/`read16`/`write16` | 前三条**只有注释** |
| `lumix_try.py` | 单条命令的 5 种握手变体；`0x9b` operands `pack('<I')`、`0x35` operands `pack('<H')+0x10` | 探测器；未声称成功 |
| `lumix_diag.py` | 握手矩阵 × 3 个 op（`0x9b` / `0x35` / `0x38`），其 `0x38` 操作数顺序与别人不同 | 探测器；**从未成功** |
| `lumix_pingtest.py` / `lumix_wordstress.py` / `lumix_drain_test.py` | 会话寿命实验：`0x5c` 卡死后用 `0x9b` 判活；`0x9b` 连读计数；抽干 `0x83` | 真机实验（G97） |
| `lumix_scan.py` | PID 表：`0x2372`=MSC、`0x2382`=PTP、`0x2370`=SERVICE | 枚举器 |
| `lumix_usb_probe.py` / `ptp_pcap_decode.py` | PTP 通道vendor opcode 探测 | G97 上 PTP 走不通（作者结论） |
| `pana_unpack.py` / `lumix_decrypt.py` | UPD 容器、分区表、AES oracle | **与 USB 协议无关**（本条只记结论：不进本轮） |

> 一句话：**它真正在真机上做过的只有 `0x5C` 块读、`0x9B` 半字读、`0x9C` 写**（README「Ops confirmed」）。
> `0x75` / `0x35` / `0x38` 是它从"GX9 笔记"抄来的**未实现声明**。这一条决定了 §4 的采纳等级。

---

## 2. 逐条对照

### 2.1 传输层与 phase 序列

| 项 | G97 声明 | 我们（改前） | 裁决 |
|---|---|---|---|
| VID:PID | `04da:2370` | 同 | 一致 |
| 接口 | vendor class `ff/a0/b0` | 未显式校验（靠 PID 认） | 一致（它更严，见 §2.6） |
| 端点 | bulk OUT `0x01`、bulk IN `0x82`、int IN `0x83` | `0x01`/`0x82`；**从不碰 `0x83`** | 一致（不碰 `0x83` 是对的，见 §4.3-E3） |
| OUT 前 | `ctrl(0x40, 0, 0, 0, None)` | `dev.ctrl_transfer(0x40, 0, 0, 0, None)` | **一致**（`bmRequestType=0x40, bRequest=0, wValue=0, wIndex=0`，无数据相） |
| IN 前 | `ctrl(0x40, 0, 0, 1, None)` **每一次** bulk IN 前 | 类型字节 1 次 + 整帧 1 次，各一次 | **一致** |
| 回复形态 | 先 1 B 类型（自带 `setup(1)`），再整帧（再一次 `setup(1)`） | 同 | 一致 |
| 帧内再 setup | README 说"每次 IN 前都要 setup(1)"，`lumix_native.cmd()` 却在 phase-2 只发一次 setup 然后循环读 | 我们：每次 `read()` 一次 setup，帧不跨 ctrl | **它自相矛盾**（§4.3-E2）；我们与 README + `g9_ram_tool.c` 一致，不改 |

> 结论：**顺序与参数都对得上，`wValue` 是 0（不是 area/index）——这点容易写错，我们没有写错。**

### 2.2 帧结构

| 项 | G97 | lfr（GX9 原生 size lookup `0x053fbf22`） | 我们 | 裁决 |
|---|---|---|---|---|
| 通用帧 | `[0]=class [1]=00 [2]=ff [3]=op [4..]=operands [L-2]=sum [L-1]=00` | 同 | 同 | 一致 |
| 帧长表 | `{08:16, 01:1030, 02:32774, 03:8198, 04:4102, 05:106, 10:262}` | **逐值相同** | 只建 16 / 1030 | 一致（我们把整表写进 `FRAME_LEN_BY_CLASS` 备查，**不建大帧**） |
| 校验 | `sum(frame[1:L-2]) & 0xff` | 同 | `sum(frame[1:-2]) & 0xFF` | 一致 |
| 终止字节 | `[L-1]=00` | 同 | 同 | 一致 |

### 2.3 opcode 全表（G97 有的 + 它没有但我们在用的）

"证据"列说明谁能证明它：**【我们·真机】= 我们自己在 GX9 1.5 上跑通；【lfr·真机】= lfr 在 GX9 1.4 真机；
【G97·真机】= G97 在 DC-G97 真机；【emu】= 原生模拟器；【仅文档】= 只有文字。**

| op | 类别 | 帧布局 | 回复 | G97 | 证据 | 我们（改前） | 裁决 | 采纳 |
|---|---|---|---|---|---|---|---|---|
| `0x35` | **读**：settings RAM shadow 取一字 | `[4:6]`=u16 index LE，`[6]`=selector（`0x10`/`0x20`） | class `08` op `0x36`，数据 `[4:6]` | 仅注释 + 探测器能构造 | 【lfr·真机】sel `0x10` 读到 word `0x4000`；sel `0x20` 读到 word `0xbff`（`0xc00` 被拒） | **无** | **我们缺** | ✅ 加 |
| `0x38` | 读：**装 bank 后**取一字 | 我们：`[4:6]`=index，`[6]`=area `0x20`；G97 diag：`[4]`=area | class `08` op `0x36`；错误时 op `01` + 状态 `03` | diag 里一种变体 | 【emu】area `0x20` → 零容量 → 越界拒绝，**回复 `0800ff0103…`**；有效 area 是 `0x10/0x11/0x21/0x22/0x30` | 有（identify 扫 `0x3f80..0x3f8f`） | **我们不同（且已知无效）** | 保留，仅用于复现错误 |
| `0x3A` | 读：报 area 清单与容量 | 未定型（只知道回复 op `0x3b`） | `0x3b` | 无 | 【emu】 | 无 | 我们缺，但**帧未定型** | ❌ 不加 |
| `0x3E` | 回显 | — | 原样回显 | 无 | 【lfr·真机】`0x3e` selector 2 只回显，**读不出东西** | 无 | 无价值 | ❌ |
| `0x48` | 读：绝对半字/字 | `[4]`=is_write **必须 0**，`[5]`=is_u32，`[6:10]`=addr LE | class `08` op `0x49`，宽度 `[4]`，值 `[5:9]` | **完全没有这条** | 【我们·真机】`0x0634fcd4` → `0x04f40194`/`0x05000194`/`0x05550194`；【emu】存在 | 有（已用） | **它缺**（不是它错） | 保持 |
| `0x4A` | 写 + ACK | — | — | 无 | 【emu】 | 无 | 写，**永不采纳** | ❌ |
| `0x5C` | 读：绝对 1 KiB 块 | 1030 B class `01`：`[4:8]`=start，`[8:12]`=start+1024 | class `01` op `05`，数据 `[4:1028]` | ✅ 真机 | 【我们·真机】+【lfr·真机】+【G97·真机】 | 有（主力） | **一致** | 保持 |
| `0x70` | 老机型 program 相对读 | — | — | 只作为**警告**出现 | 【lfr·真机】超时并**冻结** | 硬拒 | **一致（红线）** | ❌ 永久拒 |
| `0x75` | **读**：RAM 相对字 | `[4:8]`=u32 index LE，`[8:14]`=0；地址 =`0x80000000 + 2*index` | class `08` op `0x36`，数据 `[4:6]` | **仅注释**（无实现） | 【lfr·真机】9 点（index `0..7`、`0x104000`）与块读逐字相符 | **无** | **我们缺** | ✅ 加 |
| `0x9B` | **读**：绝对半字 | `[4:8]`=u32 addr LE | class `08` op `0x36`，数据 `[4:6]` | ✅ README「confirmed」 | 【G97·真机】`0x80208000`→`fe2b`；【lfr·真机】同址同值 + `0xb4000000` | **无** | **我们缺** | ✅ 加 |
| `0x9C` | **写**：绝对半字 | `[4:8]`=addr，`[8:10]`=data | ACK op `01` | ✅ 真机 | 【lfr·真机】一次写 + 完整还原 | 硬拒 | **一致（红线）** | ❌ 永不 |
| `0x34` | 写：settings shadow 一字 | — | — | 无 | 【emu】 | 无 | 写 | ❌ |
| `0x01` | （回复码）通用 ACK/状态 | — | `[4]`=状态 | ACK `0800ff01…` | 【lfr·真机+emu】`0x38/0x20` 回 `03`；【lfr·真机】`0x9C` 写 ACK | 解析 | 一致 | — |
| `0x36` | （回复码）三字读的回复 | — | 数据 `[4:6]` | 声明 | 【lfr·真机】【G97·真机】 | 新增解析 | 一致 | — |

> 统计：**G97 列了 6 条（`0x5c/0x9b/0x75/0x35/0x9c`，加上只在 diag 里试过的 `0x38`）**，其中 2 条是写类；
> **另有 6 条（`0x34/0x3a/0x3e/0x48/0x4a/0x70`）它完全没写** —— 所以"照它做表"会漏掉我们已经在用的 `0x48`。

### 2.4 红线复核（两条冻结线 + 写通道）

| 红线 | G97 | lfr | 我们 | 裁决 |
|---|---|---|---|---|
| op `0x70` | "warn op 0x70 … froze the camera" | 真机超时 + 冻结，需拔电池 | `DENY_OPCODES` 按名硬拒 | **三方一致**，红线成立 |
| addr `0x40000000` | "addresses 0x40000000 … froze the GX9" | 真机超时 + 冻结 | `DENY_ADDRS` 硬拒（`0x48`/`0x9B`/`0x5C`/`0x75` 都查） | **三方一致** |
| 写 `0x9C` | 它**在用**（RAM 写是它的目标） | 真机验证过一次写+还原 | 按名硬拒 | 我们更保守，**不改** |
| 大帧 class `02/03/04` | 表里有长度，但没发过 | "更大帧尝试失败" | 不建 | 一致（不碰） |

### 2.5 地址视图（这次新查出的不变量，写进工具了）

```
link / runtime  : 固件自己算的地址，如 0x0634fcd4（我们 0x48 真机读到的格子）
service         : link + 0x80000000，如 0x8634fcd4
```
- 依据：`reports/gx9-target-fields.md:40`（`服务地址 = 0x80000000 + 链接地址`）、
  `reports/parallel-work.md:118`（同一常数在 policy/key/pb1–pb5 上全部成立，5 个独立地址互证）。
- **`0x48` 吃 link 地址**（我们 `--read 0x0634fcd4` 直接出 `0x04f40194`）；
  **`0x5C`/`0x9B`/`0x75` 吃 service 地址**（lfr 的 `0x80208000`、我们读 key 的 `0x84750000`）。
- `0x75` 只能取**偶数** service 地址（`2*index`）。所以 link 地址 `L` 的 0x75 下标就是 **`L/2`**
  （因为 `0x80000000 + 2*(L/2) = 0x80000000 + L`）。`--ram-word-at-link L` 就是干这个的。
- G97 从未区分这两个视图（它只用 service 地址）——**这是它没写、我们补上的一条**。

### 2.6 我们不采纳的"它更好"三条（附理由）

| 它的做法 | 为什么不抄 |
|---|---|
| 端点靠遍历配置发现（`for intf in cfg`） | 我们硬编码 `0x01/0x82` 是**已验证**的；换端点发现等于改掉唯一验证过的 I/O 路径。跨机型移植时再说 |
| `dev.set_configuration()` | Windows/WinUSB 下已配置；多一次配置调用是多余的设备状态变更，收益 0 |
| 读循环里 `_read_n()` 重试 + 6 s 死线 | 它自己 README 说"半读/未应答的命令会挂死 dispatcher"；**重试正是把半读变成挂死的做法**。我们坚持"一次读、1.5 s 超时、失败就报" |

---

## 3. 采纳：`port/gx9/usb_read.py` 改了什么

### 3.1 三个新只读 opcode

| 新 CLI | opcode | 构造 | 防呆 |
|---|---|---|---|
| `--word ADDR` | `0x9B` | `[4:8]=addr LE` | 拒 `[8:14]≠0`；拒 `0x40000000`；拒坏校验 |
| `--ram-word INDEX` | `0x75` | `[4:8]=index LE` | index 必须落在 1 GiB 服务窗口 `0x80000000..0xBFFFFFFF` 内（`≤0x1FFFFFFF`）→ **按构造让 `0x40000000` 不可达** |
| `--ram-word-at-link ADDR` | `0x75` | `index = ADDR/2`（要求偶数、`ADDR+0x80000000 < 0xC0000000`） | 同上 |
| `--settings INDEX --selector 0x10|0x20` | `0x35` | `[4:6]=index LE`，`[6]=selector` | selector 只许 `0x10/0x20`；拒 `[7:14]≠0` |

未采纳的候选（**明确不写进工具**）：
- `0x3A`（报 area 清单）：回复码知道（`0x3b`），**请求帧字段没有任何来源**，加进去就是猜。
- `0x38 + area 0x22`（装 128 KiB bank 后取 policy 字）：lfr 只有 emu 结论、**从没在真机发过**，
  而且它会在相机侧触发一次 128 KiB flash-driver 读入服务缓冲——帧里 area 的位置还有两种互相冲突的写法（§4.3-E1）。
  **失败即未知，收益（读一个 policy 半字）不值这个风险**，故 fail-closed 不加。

### 3.2 只读闸门加固（这是改前的一个真漏洞）

`0x48` 的 `[4]` 是 `is_write`（来源 `info/g9/g9_ram_tool.c`：`req[4]=is_write … req[10:14]=write_val`）。
改前的 `assert_read_only()` 只查 `op in READ_OPCODES`，**不查 `[4]`** —— 也就是说
`0x48 + [4]=1 + 值在 [10:14]` 能通过闸门并被 `exchange()` 发出去，**这是一次 RAM 写**，绕过了 `0x9C` 的黑名单。
现在硬拒三种形态：`[4]≠0`（写选择子）、`[5]∉{0,1}`（宽度乱写）、`[10:14]≠0`（携带写值）。
自检里有两条专门打这个洞（"0x48 with write selector refused" / "…write payload refused"）。

### 3.3 顺带修的两处

- 模块 docstring 的 `--block 0x84750200` → **`0x84750000`**：`0x84750200 % 1024 == 512`，
  照抄会直接 `ValueError`（`main()` 会提示对齐到的块首，但文档示例本身就是错的）。key 在块内 `+0x2c4`（§8）。
- `list_devices()` 里一行死代码（`if not any(d.idProduct == PID for d in []): pass`）删除，行为不变。

### 3.4 离线自检（`--selftest`，43 项）

```
python port/gx9/usb_read.py --selftest      # 43/43 passed，不碰 USB 栈、不碰相机
```
覆盖：
1. **已知帧逐字节对拍**：`0x75` index 0 必须等于 lfr 公布的实拍请求
   `0800ff75000000000000000000007400`（这条是"我们的构造器与真机字节一致"的最硬证据）；
   `0x9B @0x80208000` 校验和 `0xba`；`0x35` sel `0x10`=`0x44`、sel `0x20`=`0x54`。
2. 长度/头/操作数位置：`0x5C` 1030 B、start/end 窗口、footprint；`0x48` 地址在 `[6:10]`。
3. **link→index 换算**：`0x0634fcd4 → 0x031a7e6a → 0x8634fcd4`；`0x04750284 → 0x84750284`（key 地址往返）。
4. 接收闸门：6 个合法 op 全过；`0x70`/`0x9C` 按名拒；`0x48`/`0x9B` @`0x40000000` 拒；
   `0x35` sel `0x11` 拒；`0x75` 越窗拒；改一个 bit（地址）后校验和拒；**`0x48` 写选择子/写载荷拒**。
5. 回复解析：`0x36` 回 `fe2b` 通过；改一个数据字节 → 校验失败被拒；
   **状态 `03` 错误回复被报成 error 而不是数据**（`0800ff0103…` 不会冒充成值）。
6. **传输顺序（假设备，不碰 USB 栈）**：`exchange()` 的 ctrl 序列必须是
   `[setup(wIndex=0), setup(wIndex=1), setup(wIndex=1)]`，OUT 帧逐字节原样，`0x36` 回复按 16 B 收、
   `0x5C` 回复按 1030 B 收。这条把"每 phase 前的 `ctrl(0x40,0,0,{0,1})`"从**读代码**变成**可回归**。

> 自检的定位：证明"**帧自身是合法的**"（长度、校验、字段位置、闸门），
> **不证明相机认它**。三个新 opcode 的真机状态仍然是"未验证"。

---

## 4. 四类裁决清单（汇总）

### 4.1 一致（不用改，共 10 条）
传输/端点、每 phase 的 ctrl 顺序与参数、类型字节+整帧两段回复、帧长字典、校验公式、终止字节、
`0x5C` 帧与回复、两条红线（`0x70` / `0x40000000`）、program 槽 `0x83e80000..0x847f0000`(`0x970000`)、
`0x9B @0x80208000 → fe2b` 跨机型不变量。

### 4.2 我们缺（已补 3 条）
`0x9B`（绝对半字读，GX9 两个来源真机）、`0x75`（RAM 相对读，lfr 真机 9 点）、
`0x35`（settings shadow 读，lfr 真机 2 个 selector）。

### 4.3 我们不同 / 它错（逐条给证据）

- **E1（它错/存疑）`0x38` 操作数顺序**：`lumix_diag.py:88` 用 `[4]=area 0x20, [5:7]=index`；
  我们（源自 GX8 公开工具；该工具在 **GX8** 上出过答复，在 GX9 上未验证）用 `[4:6]=index, [6]=area`。
  lfr 的兄弟命令 `0x35` 明确是 `index@[4:6], selector@[6]`，`0x38` 是同一族 handler；且 G97 这条**从未成功过**。
  → 判它**存疑**，我们不跟。两种写法都不改工具——`0x38` 的 area 语义在两份来源里就是没对齐。
- **E2（它自相矛盾）phase-2 是否每段 IN 都 setup(1)**：README 说"每次 IN 前都要"，`lumix_native.cmd()` 只发一次。
  我们与 README + `g9_ram_tool.c` 一致。对我们的 16 B 帧无实际差别（一次 `read(16)` 内不会有 ctrl）。
- **E3（它错，且被它自己证伪）抽干 `0x83` 能治挂死**：`lumix_drain_test.py` 的前提是"队列堵死 dispatcher"，
  它自己 README 写 0x83 抽干把寿命从 61 降到 **32**。→ **不要抄**。我们从不碰 `0x83`。
- **E4（它过度声明）`0x75`/`0x35` 不是它验证的**：README「Ops confirmed」只有 `0x9b/0x5c/0x9c`；
  `0x75`/`0x35` 只出现在 `lumix_native.py` 的 docstring，代码里没有 `read75`/`read35`。
  → 任何把它们写成"G97 验证"的表述都是错的；真实证据只到 lfr。
- **E5（它错，若外推到 GX9）"每会话 ~40–46 次读"**：那是 **G97（1.12）** 的表现；
  它自己就引用了 lfr 在 GX9 上的 ~1900 次/会话，而 lfr 后来一次 `0x35` 全量采集用了 **19,529** 次请求。
  → 这条**不能**当 GX9 事实，也别拿它解释我们"读得少"。
- **E6（机型差异，不是错）入口组合**：它说 G97 是 `DISP + AF/AE LOCK`，并说 `Playback+AF/AE LOCK` 那套只开
  "CAMERA INFO"、**不出 USB**。我们在 GX9 上恰恰是靠 `播放 + AF/AE LOCK + →` 进的 service。
  两者可以并存（差别就在那个 `→`）。→ runbook 里把 `DISP` 组合记为**回退**，见 §7。

### 4.4 它缺（它没写、但我们有的）
`0x48`（半字/字读，我们真机验证过）、`0x34`（写，永不采纳）、`0x4a`（写）、`0x3a`（area 清单）、
`0x3e`（回显）、以及"link vs service 两个地址视图"这一层。

---

## 5. 它作为**第二个独立来源**印证了什么（这才是它最大的价值)

1. `0x70` 与 `0x40000000` 会冻结——我们从事故里学到，它从 GX9 笔记里抄到，**两条独立来源互证**（§2.4）。
2. 我们有 `0x48` 的真机三态（`0x04f40194/0x05000194/0x05550194`），它有 `0x9B @0x80208000 → fe2b` 的
   **跨机型不变量**（GX9 与 G97 同值）——这给"链路活着"提供了一个**机型无关**的判据（§6.2 第 2 步就用它）。
3. 它说的 GX9 key 偏移 `0x8d0284`（image）→ `0x84750284`（service）与我们早期文档一致；
   而我们 1.5.1 实测 key 表在 `0x8d02bc`、key 在 `0x8d02c4`（`reports/gx9-key-runbook.md` 顶部更正），
   差 `0x40` —— 它自己也写"Both shifted with fw version"，**互证"偏移随版本漂移"**（但见 §8 第 1 条的文档不一致）。

---

## 6. 真机验证清单（按序，最省命令数、风险递增）

> 前置：相机进 service（`播放 + AF/AE LOCK + →`），`04da:2370` 在设备管理器里是 WinUSB（Code 28 消失）。
> 每次只发**一条**，记录**完整 16 字节回复**；任何一步超时就停下（拔电池 5 s），**不要重试同一条**。
> 预算：整条阶梯 8–10 条命令，远低于任何会话上限。

### 6.1 第 1 步：离线自检（0 条命令）
```bash
python port/gx9/usb_read.py --selftest        # 必须 43/43；失败就别接相机
python port/gx9/usb_read.py --list            # 只看枚举，不碰相机
```

### 6.2 第 2–3 步：活体判据（2 条）
```bash
python port/gx9/usb_read.py --probe --send                 # 零长度 0x5C：证明 dispatcher 在
python port/gx9/usb_read.py --word 0x80208000 --send       # 0x9B，跨机型不变量
```
**判据**：第 3 条若打印 `value : 0xfe2b`（LE `2b fe`）→
① `0x9B` 在我们这台 1.5 上**可用**；② 链路是真的活着（lfr 与 G97 两台机同址同值）。
若返回 `op 0x01` + 状态字节 → **opcode 存在但被拒**（记录状态值，别当失败重试）。
若超时 → 把这次真实回复（或"超时"）记进 `out/ram_snap/` 与本节，然后**回退到 `0x5C`**，本阶梯结束。

### 6.3 第 4–5 步：三条路读同一个已知格子（2 条，本轮最值钱）
我们已用 `0x48` 在 **link `0x0634fcd4`** 读到 `0x04f40194`（u32；低半字 `0x0194`，即 u16 读的值）。
用新 opcode 从 service 视图读同一格，三路必须**同值**：

```bash
python port/gx9/ram_probe.py --read 0x0634fcd4                 # 对照（0x48，u16）：应出 0x0194
python port/gx9/usb_read.py --word 0x8634fcd4 --send           # 0x9B @ service alias
python port/gx9/usb_read.py --ram-word-at-link 0x0634fcd4 --send  # 0x75，index 0x031a7e6a
```
**判据**：两条新命令都出 `value : 0x0194` → 一次实验同时钉死三件事：
`0x9B` 可用、`0x75` 可用、**"service = link + 0x80000000" 对数据地址也成立**（此前只在代码地址上互证过）。
若 `0x9B` 出 `0x0194` 而 `0x75` 不出 → `0x75` 在 1.5 上不可用（记录，工具里保留但标 unverified）。
若两条都不对但都不超时 → 记录真实回复，**不要猜下标**（说明 `0x75` 的换算或实现与 GX9 1.4 不同）。

> 可选加测（想复现 lfr 原坐标）：`--ram-word 0x104000 --send`，应得 `0xfe2b`。

### 6.4 第 6 步：`0x35` settings shadow（1–2 条）
```bash
python port/gx9/usb_read.py --settings 0x0000 --selector 0x10 --send
python port/gx9/usb_read.py --settings 0x0000 --selector 0x20 --send
```
**判据**：出现 `op 0x36` + 两字节数据 → `0x35` 可用（`0x38` 的可用替代找到了）。
注意：lfr 明确记 "selector `0x20` 的 word 0 **每次读都在变**" —— **值变化不算失败**，只看帧是否合法。
边界（可选，别先做）：`--settings 0x0bff --selector 0x20` 应成功；`--settings 0x0c00 --selector 0x20` 预期被拒。

### 6.5 第 7 步（可选、风险更高）：`0x38` 的对照实验
```bash
python port/gx9/usb_read.py --identify --send     # 16 条 0x38/area 0x20
```
**预期**：16 条全是 `0800ff0103…`（状态 `03`；lfr 真机见过、其 emu 逐字节复现）。**若出现真数据**，说明我们的
`0x38` 操作数顺序才是错的、G97 的顺序才对——那时再来改工具（本条就是为此留的钩子）。

### 6.6 失败回退（每步的出口）
| 现象 | 处理 |
|---|---|
| 某条超时 | 拔电池 5 s → 重新 `播放+AF/AE LOCK+→`；**同一条最多一次**，改用 `0x5C` 块读 |
| 设备管理器看不到 `04da:2370` | 先试回退入口（`DISP + AF/AE LOCK`，见 runbook §0）；再看 WinUSB 绑定 |
| 回复 op `0x01` + 状态 | opcode 存在但被拒：记状态值，**不当成可用**，不要换下标硬试 |
| 回复校验和数据都错 | 可能半读/失步：**停**，不要二次 `read()` 去"补"（这会挂死 dispatcher） |
| 相机按键无响应 | 已冻结：拔电池恢复，把"哪条命令触发的"写进 `reports/`，并加进黑名单 |

---

## 7. runbook 已同步的部分

`reports/hardware-runbook.md` 本轮加了两块：
1. **§0 进 service 与失败回退**：主入口仍是 `播放 + AF/AE LOCK + →`（我们实测）；
   回退 `DISP + AF/AE LOCK`（G97 的入口，机型不同，不作为首选）；再失败才查 WinUSB/枚举。
2. **§2 新 opcode 验证阶梯**：就是 §6 的 6.2–6.5（命令 + 判据 + 出口），并写清
   `0x9B`/`0x75`/`0x35` **未真机验证**，`0x38` 只用于复现 `03`。

---

## 8. 未完成 / 发现的文档不一致（要 lead 裁决或下轮做）

1. **key 偏移在同目录两份文档里不一致**（不属本任务授权写入的文件，未改）：
   `reports/gx9-key-runbook.md` 顶部更正说 1.5.1 的 key 在 `0x8d02c4`（表头 `0x8d02bc`，anchor `WZdHYAXg`），
   但同一份文件 §3 仍写"key 就在块内 `+0x284`（`0x84750284`）"。对 1.5.1，块 `0x84750000` 的 `+0x284`
   按顶部更正应是 16 个 0，真 key 在 `+0x2c4`。→ 已登记 `T91`，需统一（本轮 `usb_read.py` 注释只写"key 在 +0x2c4"）。
2. **`T55`**（`0x3a`/`0x9b`/`0x48` 新读命令真机验证）清单已扩到 `0x9B`/`0x75`/`0x35`，仍等相机。
3. **`0x38 + area 0x22`（读 policy 半字）**：帧字段有两种冲突写法，**故意不实现**（fail-closed）。
   要推进必须先取 GX9 1.4 `0x38` handler `0x053fba3e` 的字段解码（`reports/info-scout.md` §4 的 ⑤）。
4. **`0x3A`（area 清单）**：只知回复码 `0x3b`，请求帧无来源 → 不加。
5. **会话寿命**：G97 的 40–46、我们对 GX9 的 37 次块读、lfr 的 19,529 次，三者不在一个量级；
   "GX9 的会话上限"至今**没有**测过（scout §5.3 提的实验仍未做）。

---

## 9. 复现命令（本报告所有离线结论）

```bash
python port/gx9/usb_read.py --selftest                 # 43/43，离线
python port/gx9/usb_read.py --word 0x80208000          # dry run：打印帧，不发
python port/gx9/usb_read.py --ram-word-at-link 0x0634fcd4
python port/gx9/usb_read.py --settings 0 --selector 0x20
python -m py_compile port/gx9/usb_read.py              # 语法
```
所有 dry run 的输出里都带 `[NOT verified on our body]` 或 `unverified here` 字样——**这是故意的**。
