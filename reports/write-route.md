# write-route — GX9 写入路线：先 B 后 A 的决策、统一工具、真机清单

> 2026-12-06 · 工程师 write-route-tool · 项目 NOVA-GX9
> 交付物：`port/gx9/write_route_gx9.py`（统一写入工具）、`port/gx9/test_write_route.py`（离线回环测试 26/26）、
> 本文件、`reports/hardware-runbook.md` §7（安装阶段）。
> 输入（只读）：`reports/policy-route.md`、`reports/installer-write-port.md`、`reports/usb-handlers.md`、
> `reports/write-emu.md`、`info/lfr/gx9-ram-write.md`、`port/gx9/usb_read.py`、`port/gx9/targets_gx9.json`、
> `out/gx9_dec/03_program.bin`、`out/gx9_dec/07_postboot3.bin`。
> 铁律：本轮**没有连相机、没有发一帧**；没改 `repo/`；只写了上面 4 个文件。
> 证据等级沿用项目惯例：`[O]` 直接观测/可复算，`[D]` 机械推导，`[I]` 推断。

---

## 0. 结论速览

| 问题 | 结论 |
|---|---|
| 先试哪条？ | **先 B（policy 半字 `01 00`，2 B），失败再 A（公钥 64 B）**。B 用 1 次写换一次"验签门被关掉"的判据；A 要 32 次写 + 一整套签名链先正确。 |
| 两条路线共同的底座 | 只有一个写原语：`0x9c`，`frame[4:8]`=service 地址、`frame[8:10]`=2 字节值，handler `0x053FB4AE` **零地址检查**，无异常恢复。写坏地址 = 挂死。 |
| 为什么不是 C | C（`0x0402780E` `21 D0`→`21 E0`）在 **flash 代码**里；GX9 的 USB handler 全部只读 flash，`0x9c` 只能写 RAM，所以 C **不可达**，只登记不实现。工具 `--route=branch` 会打印完整理由并发送 0 帧。 |
| B 的判据 | 写后回读：`0x9B @0x83F1801A = 01 00`，整块 sha256 `8a5680e0…362321`（官方 `c71ef6f5…bb502`）。 |
| A 的判据 | 写后回读：槽 64 B == 我们的公钥，整块 sha256 `2814c6c3…f451807`（官方 `3a2845f6…98ff6cc`）。 |
| 工具跑通了吗 | **plan / apply / restore 三条动作 × policy / pubkey 两条路线全部跑通**（假设备回环）；另加 Stage 1 padding 路线。`26/26` 测试通过，负向 **21 条**。 |
| 真机写入了吗 | **没有**。本轮全部离线：没有任何 `open_camera()` 调用（测试里 camera_factory 会被断言拦截）。 |
| B 生效的含义 | 包**不需要签名**，TOC 每节的明文 SHA-256 **也不需要与记录一致**；但外层 CRC32、容器结构、加密层、型号/版本门**仍然要过**。见 §5。 |

---

## 1. 三条路线对比

### 1.1 路线表（改哪里、写多少、要不要钥匙、保不保留验签）

| | **A 换公钥** | **B 策略半字** | **C 改门分支** |
|---|---|---|---|
| 运行期地址 | `0x04622BAA`（service `0x84622BAA`） | `0x03F1801A`（service `0x83F1801A`） | `0x0402780E`（service `0x8402780E`） |
| 所属 | `program` 运行镜像（RAM） | `eep_fix` 影子区 `0x03F00000` 的 policy 块（RAM） | `program` 的**代码段**（flash 里） |
| 写多少 | **64 B = 32 次半字写** | **2 B = 1 次半字写** | 2 B |
| 官方值 | 64 B 公钥（sha256 `9f1c0f68…29d1`） | `00 00` | `21 D0` |
| 目标值 | 我们的 P-256 公钥（sha256 `76d1a6ba…f821`） | `01 00`（必须**恰好 1**） | `21 E0` |
| 要不要私钥/重签 | **要**：TOC 摘要 + `0x220` 签名 + `0x40` CRC + 重加密 | **不要** | **不要** |
| 保留验签语义 | **是** | 否（关掉 ECDSA + 逐节明文 SHA） | 否（等价 B） |
| USB 可达性 | **可以**（RAM） | **可以**（RAM） | **不可达**（flash 代码；无 flash 写路径） |
| 可逆性 | RAM：断电即恢复 | RAM：断电即恢复 | 需要写 flash → 不可逆 |
| 判据 | 64 B 回读 + 块 `2814c6c3…` | 2 B 回读 + 块 `8a5680e0…` | 无法从本机验证 |
| 主要风险 | 私钥/签名链任一环错都表现为"包被拒"；32 帧窗口长 | 地址页是否可写（U1）；若落盘 = 永久关安全门 | 不可达 |

### 1.2 还有一个"自检路由"（不是安装路线）

| | **Stage 1 padding** |
|---|---|
| 地址 | `0x05370000` 块 + `0x20`（service `0x85370020`） |
| 写多少 | 2 B：`ff ff` → `a5 5a` → `ff ff` |
| 用途 | 证明这台机身的 `0x9c` 传输/组帧/字节序/回读全部成立（lfr 在真 GX9 1.4 上往返过；我们 1.5 的 `07_postboot3.bin` 与它逐字节相同） |
| 判据 | apply 后块 `4ef2bbcb…8159b59`，restore 后回到 `1d9f0f5e…541f26f` |
| 为什么值得先做 | 打的是 postboot3 尾部的 `FF` 填充，不改任何有效指令；失败也只丢 2 字节填充 |

### 1.3 `0x48` 写模式：能力等价，但本工具不用

事实（不推翻）：`0x48` 也能写——`frame[4]=1`、`frame[5]=宽度`、`frame[6:10]`=**link** 地址、`frame[10:14]`=值，回复 op `0x49`（带回读）。
它和 `0x9c` 的区别是：帧布局不同、多一层服务标志门、地址视图是 link 而不是 service。

**本工具刻意只用 `0x9c`**，理由三条：

1. 上游（GX80 安装器）用的就是 `0x9c`，逐字节同构；移植时只换地址和视图。
2. 两种地址视图 + 两种帧布局同时在手，最容易犯的是"把 link 当 service 发"——而这正好是挂死的那类错误。
3. 门做在函数里：`assert_write_allowed` 只接受 `0x9c`，`0x48`/`0x4a` 一律 `REFUSED`。测试里有一条专门构造的 `0x48` 写帧被拒。

`usb_read.assert_read_only` 仍然拒绝 `0x48` 的写选择子（工具的所有读帧都走它），两层门不重叠但同向。

---

## 2. 为什么先 B 后 A（决策理由）

### 2.1 七条理由

1. **可逆面小 32 倍。** B 是 1 帧、2 字节；A 是 32 帧、64 字节。原语零地址检查、无异常恢复，每多一帧就多一次"发出去就回不来"的暴露；B 的尝试成本是 A 的 1/32。
2. **不需要私钥，等于把两个未知数拆开。** A 同时要求：新公钥写对了 + TOC 摘要重算了 + 我们用私钥签对了 + CRC 重算了 + 重加密对了 + 设备接受我们的签名（V7，**从未验证过**）。任何一环错，现象都是"包被拒"，和"公钥根本没写进去"无法区分。B 直接关掉验签门——包能不能装进去只取决于容器/CRC/版本，于是"写通道是否生效"变成可单独判定的事实。
3. **判据是单一布尔门。** B 守的是 `0x0402780A ldrh` + `0x0402780E beq` 这一条（全镜像唯一读点，`reports/policy-route.md` §2.3 #5 / §3.1）；写后回读 `01 00` + 块哈希就闭环。A 的"正确值"依赖我们自己的 key 管理（指纹、曲线点、包内公钥一致性），判据面大得多。
4. **失败更便宜。** B 写坏只会得到 `02 00`（不放行，走正常验签）或回读不符；恢复 1 帧。A 写坏会得到一个未知公钥，验签必然失败，要再花 32 帧恢复。
5. **先验证"我们的包第一次被设备接受"。** B 之后的那次安装，是 GX9 上第一次用"内容被改过、签名无效"的包过验签门；它同时验证了容器/CRC/版本/更新器这一整条链。A 则必须先假设"我们的签名被接受"才有意义。
6. **B 的两个风险是"可测"的，不是"致命的"。** (a) `0x83F1801A` 的页是否可写（U1）——写后回读立刻知道；(b) 若启动时 `eep_fix` 重新装载 `0x03F00000` 会覆盖 RAM 写（U2）——但**更新器在本次会话里读的是当前 RAM 值**，这正是上游"RAM 写 + 相机立刻装"的两步走窗口，不影响这一次安装。
7. **A 仍是必需的退路，所以登记为 Stage 3 而不是删掉。** 如果 B 的地址不可写、或必须保留验签语义（相机别处还要签名有效）、或 policy 落盘的代价不可接受，A 是唯一保留"签名仍然必须有效"的路线。

### 2.2 一句话

> **B 用 2 字节买"验签门能不能被关掉"这个答案；A 用 64 字节买"信任锚能不能被换掉"这个答案。**
> 两个答案都值钱，但第一个更便宜、判据更硬、且不依赖任何我们还没验证过的东西（私钥、签名链、设备接受度）。

### 2.3 顺序为什么还夹一个 Stage 1

B 的地址 `0x83F1801A` 只有外部证据（lfr 在 1.4 的 native replay 里改过 policy，未记录是否经 USB `0x9c`）；
Stage 1 的 `0x85370020` 是**真 GX9 1.4 经 USB 写成功并完整还原**的地址。先用后者证明"这台机身的 `0x9c` 真的能写 RAM"，
再动 policy；否则 B 失败时你分不清是"policy 页不可写"还是"写原语根本不通"。

---

## 3. 工具：`port/gx9/write_route_gx9.py`

### 3.1 模式

| 模式 | 命令 | 行为 |
|---|---|---|
| **plan（默认）** | `--route=policy` / `--route=pubkey --key F` / `--route=padding` | 构建全部帧、跑全部离线守卫、打印地址/值/校验和/预期回复；**0 帧** |
| plan 回滚 | `--route=policy --restore --plan` | 打印回滚帧，不写 |
| apply | `--route=... --apply --yes-i-understand`（pubkey 另需 `--key`） | 真写 + 回读验证 |
| restore | `--route=... --restore --yes-i-understand` | 写回官方值 + 回读验证 |
| branch | `--route=branch` | 打印 C 不可达的全部理由，0 帧，exit 0 |

`--apply` / `--restore` 缺 `--yes-i-understand` → exit 2，**相机根本不打开**；
`--route=pubkey --apply` 缺 `--key` → exit 2。

### 3.2 守卫（全部硬性，代码在 `execute()` 与 `assert_write_allowed()`）

| # | 守卫 | 实现 |
|---|---|---|
| ① | 写前必须**成功读过同一地址** | 先 `0x5c` 读整块**两次**（必须相等），再对**每一个**写地址做一次 `0x9b`；任一读失败 → `REFUSED`，0 写 |
| ② | 地址白名单 | policy `{0x83F1801A}` 单点；pubkey 块窗 `0x84622800..0x84622C40` 且实际写只允许 `0x84622BAA..0x84622BEA`；padding `{0x85370020}`。`0x70`、`0x40000000`、`0x48`/`0x4a` 写模式、低于 service 窗口的地址一律拒 |
| ③ | ACK 不算证据，必须回读 | 写后 `0x5c` 再读两次（整块逐字节 == 期望块）+ 每个地址 `0x9b` 回读；ACK 只用来"发现非 ACK 就立刻停" |
| ④ | 每条写只发一次 | 发出地址集合 + 循环内不重试；传输异常 → 立即 `WriteFailure`，不再发下一帧 |
| ⑤ | 失败立刻停并打印"已写 N/M + 回滚命令" | `WriteFailure.describe()`：`已写 N/M`、已写地址、`--restore` 命令、断电提示 |
| 额外 | 计划完整性 | 写前（任何帧发出之前）校验：写数 == 槽半字数、地址 == 槽起点 + 2i、值 == `plan.data` 切片、帧内地址/值自洽、无重复地址。手工改过的 plan 过不去 |
| 额外 | 块漂移只认"槽外" | 槽外字节与 V1.5 不同 → 默认 `REFUSED`；只有 `--allow-block-drift --dump-block <path>` 才继续（半写坏的槽不算漂移，那是 `--restore` 的事） |
| 额外 | 离线镜像自校验 | 工具自己从 `03_program.bin` / `07_postboot3.bin` 取参考块并核对文档哈希；盘上镜像不对 → 连帧都不生成 |
| 额外 | key 指纹 | 默认要求项目公钥 `76d1a6ba…f821`；别的 key 必须显式 `--expect-fingerprint`/`--allow-any-key`；官方 key 传给 `--apply` 直接被拒（那是 `--restore`） |
| 额外 | 字节序 | 写方向按目标字节原序；回读 `0x9b` 允许 memory/swapped 两种解释，但**同一次运行内必须一致**，否则拒写 |

### 3.3 帧序列与数量

| 路线 | 序列 | 帧数 |
|---|---|---|
| policy | `0x5c ×2` → `0x9b ×1` → `0x9c ×1` → `0x5c ×2` → `0x9b ×1` | **7**（写 1） |
| padding | 同上 | **7**（写 1） |
| pubkey | `0x5c ×2` → `0x9b ×32` → `0x9c ×32` → `0x5c ×2` → `0x9b ×32` | **100**（写 32） |

写帧的实际字节（policy，地址 `0x83F1801A`，值 `01 00`，校验和 `0xaa`）：

```
08 00 ff 9c | 1a 80 f1 83 | 01 00 | 00 00 00 00 | aa 00
```

padding 写帧与 lfr 在真 GX9 1.4 上抓到的帧**逐字节相同**（离线测试固定了这一条）：

```
08 00 ff 9c | 20 00 37 85 | a5 5a | 00 00 00 00 | 76 00
```

### 3.4 失败输出长这样

```
FAIL: readback mismatch: 2 byte(s) differ from the expected block (sha256 … != …)
  已写 1/1 halfword write(s) at 0x83f1801a
  回滚命令: python port/gx9/write_route_gx9.py --restore --route=policy --yes-i-understand
  或直接断电: the change lives in RAM only, a power cycle restores the official value.
```

（这条文案由测试 `test_negative_ack_but_value_unchanged` 固定；另有 `已写 3/32` 的中途失败用例。）

### 3.5 证据输出

- `--dump-block out/xxx_before.bin`：写前把现场 1 KiB 块原样落盘（漂移场景**强制**要求）。
- `--report out/xxx.json`：帧清单（step/op/addr/value/checksum/expected）、前后块 sha256、`slot_before/after`、`byte_order`、`已写 N/M`、回滚命令。
- exit code：`0` 成功/plan/无操作，`1` 中途失败，`2` 守卫拒绝/用法错误。

### 3.6 复用关系

- 帧构造/校验/回复验证/deny 列表/读传输**全部来自 `port/gx9/usb_read.py`**（`_short_frame`、`frame_checksum`、
  `build_block_read`、`build_absolute_halfword_read`、`validate_block_reply`、`validate_short_reply`、
  `exchange`、`DENY_OPCODES`、`DENY_ADDRS`）。
- 0x9C 写传输照抄 `usb_read.exchange()` 的同一套六步 bulk 序列（因为 `usb_read.exchange` 按设计拒绝 0x9C），
  门换成 `assert_write_allowed()`。
- P-256 点在曲线检查用 `port/gx9/verify_signature.py` 的 `on_curve`。
- 没动 `repo/`，没有引入第三方依赖。

---

## 4. 真机执行清单

> 详细判据与回滚写在 `reports/hardware-runbook.md` §7。这里是要照着念的一页纸。
> **所有命令的默认结果都是"只打印、不发帧"；只有显式 `--apply`/`--restore` + `--yes-i-understand` 才会写。**

### Stage 0 离线自检（0 帧）

| 项 | 命令 | 通过判据 |
|---|---|---|
| 工具自检 | `python port/gx9/test_write_route.py` | `26/26 tests passed`，负向 21 条 |
| policy plan | `python port/gx9/write_route_gx9.py --route=policy` | 7 帧；官方块 `c71ef6f5…`、写后 `8a5680e0…` |
| padding plan | `python port/gx9/write_route_gx9.py --route=padding` | 7 帧；`1d9f0f5e…` → `4ef2bbcb…`；写帧 `…7600` |
| pubkey plan | `python port/gx9/write_route_gx9.py --route=pubkey --key <key>` | 100 帧（32 写）；`3a2845f6…` → `2814c6c3…` |

任一 hash 不符 = 盘上镜像不是这套地址的来源，**停**。

### Stage 1 reversible padding（7 帧，验证 `0x9c`）

```bash
python port/gx9/write_route_gx9.py --route=padding --apply --yes-i-understand \
    --dump-block out/gx9_pad_before.bin --report out/gx9_pad_apply.json
python port/gx9/write_route_gx9.py --route=padding --restore --yes-i-understand \
    --report out/gx9_pad_restore.json
```

判据：apply `1/1 verified`、`slot_after=a55a`；restore `1/1`、块哈希回到 `1d9f0f5e…`。失败 → 断电，停。

### Stage 2 Route B（7 帧，2 B）

前置：Stage 1 全绿；相机已弹出更新询问、**用户还没点 Yes**。

```bash
python port/gx9/write_route_gx9.py --route=policy --apply --yes-i-understand \
    --dump-block out/gx9_policy_before.bin --report out/gx9_policy_apply.json
```

判据：`1/1 verified`、`slot_after=0100`、块 `8a5680e0…`、`byte_order` 已记录。
**写成功后不要断电**，立刻完成那次安装。

### 失败 → 断电（Stage 2 与 Stage 3 之间）

- 任何 `0x9c` 超时/无回复：拔电池 5 s，重进 service；**不重试、不换地址**。
- Stage 2 回读不符（`01 00` 没写进去）→ 不要继续 Stage 2，按 Stage 3 评估，并记录这台机的结论。

### Stage 3 Route A（100 帧，64 B）

前置：Stage 2 失败（或必须保留验签语义）；key 指纹已人工核对；块 `3a2845f6…`。

```bash
python port/gx9/write_route_gx9.py --route=pubkey --apply --yes-i-understand \
    --key out/project_pub.json --dump-block out/gx9_key_before.bin \
    --report out/gx9_key_apply.json
```

判据：`32/32 verified`、槽 == 公钥、块 `2814c6c3…`。回滚：`--restore --route=pubkey --yes-i-understand` 或断电。

### 回滚命令速查

```bash
python port/gx9/write_route_gx9.py --restore --route=policy  --yes-i-understand
python port/gx9/write_route_gx9.py --restore --route=pubkey  --yes-i-understand
python port/gx9/write_route_gx9.py --restore --route=padding --yes-i-understand
```

> 真正的兜底永远是**断电**：改动只在 RAM，`0x9c` 不写 flash。

---

## 5. "如果 B 生效，包就不需要签名"是什么意思

### 5.1 被跳过的两段代码（不是"少一道检查"，是两段）

`0x0402780A ldrh r0,[r0,#0x1A]` 读出 policy 半字；`0x0402780E beq 0x04027854` 只有在**恰好等于 1** 时才跳：

```
04027808  ldr  r0,[pc,#0x1A8]   ; r0 = 0x03F18000
0402780A  ldrh r0,[r0,#0x1A]    ; policy 半字
0402780C  cmp  r0,#1
0402780E  beq  0x04027854       ; ==1 -> 跳
04027810  ...                   ; 否则：SHA-256(被签区间) + 拷公钥 0x04622BAA + ECDSA
04027854  movs r0,#0
04027856  str  r0,[sp,#0xF4]    ; 清「已验签」标志
```

被跳过的第一段是 `0x0402781A..0x04027852`：**TOC 的 SHA-256 + 从 `0x04622BAA` 取公钥 + P-256 验签**
（`0x0402B82A` 是核心，全镜像只有 `0x0402AFD2` 一个调用点）。

第二段在 `0x04027976`：`ldr r0,[sp,#0xF4]; cbz r0,0x040279F4` —— 标志被清 0，于是**每节的明文 SHA-256 与
TOC 记录 `+0x1C` 的比对被整体跳过**（`0x04027978..0x040279F2`）。

所以"包不需要签名"的准确含义是：

| 项 | B 生效后 |
|---|---|
| `0x220..0x25F` 的 64 B 签名 | **可以是任意值**（甚至全 0），不参与判定 |
| TOC 记录 `+0x1C` 的每节明文 SHA-256 | **可以与实际明文不一致**（比对被跳过）；建议照常重算以保持包自洽 |
| 外层 `0x40` 的 CRC32（覆盖 `[0x200, EOF)`） | **仍然必须正确** —— CRC 在验签之前/之外，改了任何字节都要重算 |
| 容器结构（`UPD\0` + `MC282` + 36 条记录 + IV/加密） | **仍然必须正确** —— 解析/解密是独立于签名的一条路 |
| 型号/版本门（`MC282`、版本比较、更新 type 4 的 identity） | **仍然要过** |
| 我们的私钥 | **不需要**（没有"用私钥签"这一步了） |

一句话：**B 关掉的是"签名与明文摘要"这两道门，不是"文件格式"这道门。** 包可以没有有效签名，
但仍然必须是结构正确、CRC 正确、能解密、版本可接受的 MC282 容器；一个乱改的字节流照样装不进去。

### 5.2 它同时还意味着什么

- **安全语义**：这次更新期间，"只有 Panasonic 签名的固件能装"这件事为假。RAM 写只在本次会话有效，
  重启即恢复；**如果**把 `01 00` 落到 `eep_fix+0x1801A`，这个门就是永久关掉的——本工具**刻意不做落盘**。
- **对 A 的影响**：A 反过来，要求包**必须**由"公钥槽里那把钥匙"对应的私钥签名，并且 TOC 摘要、签名、CRC
  的顺序不能反（先写 `0x220` 再算 `0x40`）。B 之后如果想回到正常验签语义，`--restore` 写回 `00 00` 即可。
- **对第一次安装的意义**：B 之后的那次安装是我们**第一次**让"内容被改过"的包过检。它成功 = 容器/CRC/
  更新器这条链在 GX9 上成立（这是 A 的前提）；它失败 = 问题在容器或版本门，而不是签名，省掉一整轮
  "是不是我们的签名不被接受"的排查。

---

## 6. 离线证据（都可复跑）

### 6.1 本轮重算的数字

```text
program = out/gx9_dec/03_program.bin  (9,895,936 B, link 0x03E80000)

policy 块  program[0x98000:0x98400]                sha256 c71ef6f5…bb502
policy 槽  program[0x9801A:0x9801C] = 00 00
写 01 00 后整块                                   sha256 8a5680e0e0960c7c82c9be0cc18acb786159423383c662a4c89d61ea897d362321
policy 写帧 0x83F1801A <- 0100                     0800ff9c1a80f183010000000000aa00

pubkey 块  program[0x7A2800:0x7A2C00]              sha256 3a2845f6…98ff6cc
官方公钥   program[0x7A2BAA:0x7A2BEA]              sha256 9f1c0f68…29d1（点 5457292f…f51）
项目公钥   targets_gx9.json project_key            sha256 76d1a6ba0bb28fe9db6eb40f5f0bbfcf40f0bd1b4eb8e8b6bc83d0584fd4f821
写项目公钥后整块                                  sha256 2814c6c3…f451807

padding 块 postboot3[0x000:0x400]                  sha256 1d9f0f5e…541f26f，+0x20 = ff ff
写 a5 5a 后整块                                   sha256 4ef2bbcb01aecb24037f625f4f1bec3548d608a4819d70378c121daad8159b59
padding 写帧                                      0800ff9c20003785a55a000000007600  ← 与 lfr 真机抓包逐字节相同
```

### 6.2 测试结果（本轮实跑）

```text
$ PYTHONIOENCODING=utf-8 python port/gx9/test_write_route.py
...
negative paths exercised: 21 (21 distinct)

26/26 tests passed
all write-route guards hold offline; no camera was contacted.

$ PYTHONIOENCODING=utf-8 python -m pytest port/gx9/test_write_route.py -q
26 passed
```

测试覆盖（节选）：

- **plan/apply/restore × policy / pubkey** 全部跑通（policy 写后块 `8a5680e0…`、A 写后 `2814c6c3…`、
  restore 后分别回到 `c71ef6f5…` / `3a2845f6…`）；另加 padding 往返。
- 帧顺序固定：policy `block, block, halfword, write, block, block, halfword`。
- **"写坏地址会在发出前被拦"**：手工把写帧改成 `0x83F1801C`（policy 白名单外）→ `REFUSED`，且
  `cam.frames == []`（**连一帧读都没发**，因为计划完整性检查在任何帧之前）。pubkey 的 `0x84622BEC`
  （块内、槽外，即 profile 基址）也被拒。
- `0x9c` 的 ACK 但值没变 → `WriteFailure`，`已写 1/1`、回滚命令、断电提示；只发了一次写。
- 中途超时（第 3 帧）→ `已写 3/32`，列出 3 个地址，`--auto-rollback` 时块逐字节回到官方值。
- 未读先写（`0x5c` 失败）→ 0 写；`0x9b` 与 `0x5c` 视图不一致 → 0 写；两次块读不相等 → 0 写；
  槽外漂移 → 默认拒，`--allow-block-drift` 无 `--dump-block` 也拒，两者都给才写并落盘 dump。
- pubkey 指纹不符 / 非曲线点 / 官方 key 传给 `--apply` → 全部拒；`--expect-fingerprint` 与
  `--allow-any-key` 才放行。
- `--apply` 无 `--yes-i-understand`、`--route=pubkey --apply` 无 `--key` → exit 2 且相机从未打开。
- `--route=branch` → exit 0，打印 `UNREACHABLE, NOT IMPLEMENTED` 与 0 帧；`branch --apply` → exit 2。
- 篡改的离线 `program` 镜像 → 连帧都不生成。

---

## 7. 限制与未决（不猜）

| # | 项 | 现状 | 影响 |
|---|---|---|---|
| U1 | `0x83F1801A` / `0x84622BAA` 所在页是否可写 | 静态不可判；`0x9c` handler 零检查、T92 仿真可写，但没有在这台 GX9 1.5 上真机写过 | B/A 都可能"ACK 但值不变"；工具的判据正是为此设计的（回读不符 = 不可写） |
| U2 | 启动时是否重新装载 `eep_fix` 覆盖 `0x03F00000` | 未证；`program+0x80000` 与 `14_eep_fix.bin` 逐字节相同 | 决定 B 是否只在本次会话有效（当前设计就是"不落盘"） |
| U4 | `0x9b` 在**我们**机身上的可用性/字节序 | lfr 在 GX9 上用过；我们没有。工具把"`0x9b` 与 `0x5c` 不一致"当硬失败 | 若 `0x9b` 不可用，工具会拒写（安全失败），需要先修读路径 |
| U5 | 一次会话的帧数上限 | 未知；policy 7 帧、pubkey 100 帧 | 若 100 帧超限，pubkey 需要拆会话（但拆会话就无法满足"写前读完 32 个地址"） |
| U6 | 变砖恢复 | **没有公开方案** | 这是 Stage 3 之后才碰 SD 包的原因；本工具不写 flash |
| U7 | B 落盘的后果 | 本工具只改 RAM；若有人改 `eep_fix+0x1801A` 且启动会重新装载，policy=1 就被持久化 | 持久化 = 永久关掉验签门；本工具**刻意不做**落盘 |

本轮**没有**做、也不该在本轮做：连相机、发帧、写 flash、生成可刷包。

---

## 8. 文件边界

| 文件 | 动作 |
|---|---|
| `port/gx9/write_route_gx9.py` | 新建（统一写入工具） |
| `port/gx9/test_write_route.py` | 新建（26 测试 / 21 负向） |
| `reports/write-route.md` | 新建（本文件） |
| `reports/hardware-runbook.md` | 更新（加 §7 安装阶段，原 §7 顺延为 §8） |
| `repo/` | **未改** |
| 相机 / USB | **未接触**（没有任何 `open_camera()` 调用；测试用假设备） |
