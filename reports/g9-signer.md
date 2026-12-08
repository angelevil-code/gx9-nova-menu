# G9 签名/重建仓库精读与 GX9 可迁移性结论

> 对象：`flwrgirl/lumix-g9-firmware`（MIT，2026-11-11，11★）
> 本地：`info/github/flwrgirl__lumix-g9-firmware/`（tarball sha256 `abc12d156cbed51c8ba6a5d86bca94980709a9bea71a2ce2089295abf5aa7608`，93,705 B；`tree/` 为解包内容）
> 结论日期：2026-12-06
> 铁律遵守：全程只读；**没有生成任何可刷包、没有伪造签名**；除本报告与 `port/gx9/verify_signature.py`、`info/github/**` 外未改动任何文件（`repo/` 只读）。

---

## 0. 三问速答

| 问题 | 结论 | 证据等级 |
|---|---|---|
| **UPD 的 ECDSA 被签消息格式复现了吗？** | **复现了，并且已在 GX9 官方包上验过。** 被签消息 = `image[0x2A0 : 0x2A0 + count*0x5C + 0x4C)`（内层 UPD 头 + TOC 头 + 全部 TOC 记录，**不含 payload**），SHA-256，摘要按**小端整数**参与 ECDSA P-256 验算；签名 = `image[0x220:0x260]`，`r||s` 各 32 B **小端** | 观测 + 双实现互证（纯 Python / OpenSSL）+ 7 项负控 |
| **官方包能验过吗？** | **能。** `fw/GX9__V15.bin`（MC282，V1.5.1）验签 **PASS**：签名格式 `REPRODUCED`，两个独立后端一致，7/7 负控全部按预期被拒 | 观测（可复跑，退出码 0） |
| **容器重建能迁移到 GX9 吗？** | **加密/目录/CRC 这一半完全可迁移**（GX9 已实测 6/6 节字节级重加密一致）；**但"重建"不等于"可刷"**：改一个字节就要改 TOC 里的明文 SHA-256，而 TOC 被签名覆盖，没有私钥就签不出来 | 观测 + 推导 |

**一句话**：签名格式这项空白（`package_gx9.py` 里的 U4）现在**关闭**了；容器重建从"写死 MC262/GX80"降到"改 4 个常量"；真正剩下的硬约束只有**私钥**和**设备端后续门禁/恢复**。

> ⚠️ **一处口径更正**（影响后续所有文档）：项目里 `0x060A0000` 是 **G9** 的链接基址；**GX9 的链接基址是 `0x03E80000`**（service 模式别名 `0x83E80000`）。依据 `out/g9/g9_facts.json` 的 `link_bases.gx9`（loader3 字面量 `@0x490 = 0x03E80000`，835 个函数起点命中）与 flickering-star 公开的服务地址 `0x83e80000`。本报告的 GX9 公钥链接地址 `0x04622BAA` 就是在 `0x03E80000` 基址下算出来的，**在 `0x060A0000` 基址下不成立**。

---

## 1. 仓库精读：签名是怎么做的

### 1.1 被签消息的构造（核心）

`docs/authentication.md` + `tools/verify_update_signature.py` 给出的 G9 V2.7 事实：

| 项 | G9 V2.7 值 |
|---|---|
| 签名位置 | 文件 `0x220`，64 B |
| 被签区间 | `[0x2A0, 0x1488)`，4,584 B |
| 被签内容 | 内层 UPD 头 + TOC 头 + **全部 49 条 TOC 记录**（记录里嵌着每节的明文 SHA-256） |
| 摘要 | `SHA-256(被签区间)` = `c4292299398a8c9192d2e0991f36822feb62ec30f3016638cbf147a6a31b2a6b` |
| 公钥 | `program` 偏移 `0x887E62`（CPU `0x06927E62`），64 B |
| 密钥指纹 | `sha256(公钥)` = `3586201218ceed68666470175aea0f6011a22c0be265cff6aa5de7012d81d1a3` |
| 密钥档案 | 链接地址 `0x06927EA4`；`+0x54` = 长度 64，`+0x58` = 公钥指针 |
| 表示 | x / y / r / s 都是**小端 32 B**；摘要本身也按小端整数处理 |

**不是**"TOC 摘要的摘要"，**不是**整文件哈希，**不是**只哈希 TOC 记录：是把 `0x2A0` 起的**连续原字节**（含 `count` 字段、含每条记录里的 32 B 明文摘要）整体做一次 SHA-256，payload 区（`0x1600` 起）完全不在被签范围内。

原生反汇编也独立印证了这个长度：`authentication.md` §"Static path" 写 "The decoder hashes `count * 0x5C + 0x4C` bytes from inner offset `0xA0`"。内层基址 `0x200` 下偏移 `0xA0` = 文件 `0x2A0`，`count*0x5C + 0x4C` 正好等于 `0x2EC + count*0x5C - 0x2A0`。**公式与文件实测一致**。

### 1.2 ECDSA 参数与编码

* 曲线：**NIST P-256 / prime256v1 / secp256r1**，标准 `a = -3`，`b = 0x5AC635D8…2604B`，`n = 0xFFFFFFFF00000000…FC632551`。
* 磁盘上是**裸 64 B `r||s`（小端），不是 DER**。DER 只是给 OpenSSL 互操作时临时转的（`signature_der()`，把两个小端整数翻转成大端再包 `0x30/0x02`）。
* 公钥是**裸 64 B `x||y`（小端），无 0x04 前缀**。给 OpenSSL 时才拼 SPKI 头 `3059301306072a8648ce3d…03420004` + `x[::-1] + y[::-1]`。
* 摘要→标量：`e = int.from_bytes(digest, "little")`。这就是"Panasonic 与非标准字节序"的全部差异点；曲线与 SHA-256 本身都是标准的。

### 1.3 仓库的验证方法（可复用的部分）

`tools/verify_update_signature.py` 做了三层：

1. **纯 Python 点运算**（`point_add` / `point_multiply` / `verify_digest`），并跑 RFC 6979 A.2.5 的 P-256/SHA-256 公开样本向量自证；
2. **OpenSSL 独立后端**（`pkeyutl -verify` + `Prehashed`，摘要反转以还原整数约定），版本钉 3.5.5；
3. **负控**：改一节密文摘要 → 必须拒；改签名一位 → 必须拒；摘要字节序反 → 必须拒。

> 注意：仓库里 `verify_update_signature.py` 用 `PROGRAM_SHA256` / `KEY_SHA256` / `IMAGE_SHA256` **钉死样本**，只对那一份 G9 有效。它是"这一份样本的证明"，不是通用工具——通用化是我们这次做的工作（§3）。

`tools/emulate_update_signature.py` 再往上一步：用 Unicorn 在 Cortex-A7 上跑**原厂签名 wrapper**（`0x0652633E`），三组输入（原样 / 改摘要 / 改签名）返回 0/1/1，无指令补丁、无 return stub、无未映射访问（`evidence/native-signature-summary.json`）。这是"原厂代码亲口承认这个格式"的最强证据，但依赖 Unicorn，属于可选复现，我们没有移植。

### 1.4 原厂更新的其他门禁（比签名更多）

`docs/emulation.md` 的原生 decoder 12 组对照给出了错误码与额外闸门，这些对"真刷"同样是硬约束：

| 情形 | 原生返回 |
|---|---|
| 原样签名包 | 成功，49/49 明文摘要命中 |
| 外部 magic 错 / 截断 / **外层 CRC32 错** | `0x80000064` |
| 改签名（CRC 修好）/ 改 TOC 内摘要（CRC 修好） | `0x80000066` |
| 改首个 payload 字节（CRC 修好） | 走到明文哈希检查后拒，`0x80000066` |
| 重复头不一致 | `0x80000064` |
| zero-marker + 默认 allowance | `0x80000065` |
| 无签名小样本 + **显式 context allowance** | **成功**（跳过 ECDSA 与明文哈希） |

即：原厂 decoder 里确实存在一条"context allowance"分支，允许无签名输入；但 allowance 由策略字节（G9 `0x081C3444`，初值 1）与 boot info（G9 `0x06138000 + 0x1A`）联合控制，**仓库明确说这条通道没有在真机上验证过**。这正好解释了为什么我们的 NOVA 路线走"运行期补丁"而不是"造签名包"。

另外安装 job（G9 `0x0622CDA0`）在验签通过后仍会调用 bootstrap 编程服务，而**逻辑存储守卫**会拦截对保护区的写入 —— 这条与签名无关，是第二道墙。

---

## 2. 复现：G9 → GX9 → GX80 三机型同构验证

### 2.1 先证明工具与描述是真的

我们**自己的** G9 副本（`out/g9/inputs/G9___V27.bin`，sha256 `93169587…79e7c3`，与仓库钉的样本一致）直接跑仓库原版工具：

```
python tools/verify_update_signature.py …/G9___V27.bin …/decoded/03_program.bin
→ independent_math_valid: true
→ directory.SHA256 = c4292299…b2a6b   （与仓库 evidence/signature-summary.json 逐字符一致）
→ public_key.SHA256 = 35862012…d81d1a3（同上）
→ signature.SHA256 = c073c46e…28b5c8  （同上）
→ 三个负控全部 true
```

**仓库的结论在我们的独立副本上逐字复现**，说明：①样本是同一份；②描述与实现自洽；③不是作者环境特有的巧合。

### 2.2 找出 GX9 的公钥（本次新工作）

`sig` 位置同构，难点是公钥。做法（`port/gx9/verify_signature.py` 内 `find_public_key`）：

1. 在 `program` 明文里枚举所有"落在 `[base, base+len-64]` 的 4 字节小端字"当指针；
2. 取指针指向的 64 B，按"小端 x / 小端 y"判是否满足 `y² = x³ − 3x + b (mod p)`；
3. 随机 64 B 落在 P-256 上的概率 ≈ 2⁻²⁵⁰，所以命中即唯一；再要求"该指针前面 0x58 处是一个 `+0x54 == 64` 的密钥档案"。

结果：

* **GX9**：唯一命中 → 公钥在 `program` 偏移 **`0x7A2BAA`**，档案在 **`0x7A2BEC`**，指针 `0x04622BAA`（= `0x03E80000 + 0x7A2BAA`，service 别名 `0x84622BAA`）。
* 同一代码跑 **G9**：唯一命中 → `0x887E62` / `0x887EA4`，与仓库文档**完全一致**（这等于用未知机型的方法反证了已知机型，方法可信）。
* 同一代码跑 **GX80**：唯一命中 → `0x63B9D2`（`0x65B9D2`，base `0x20000`）。

> 实现细节：G9 的扫描会多出一个"在曲线上"的 64 B 窗口（`program+0x884ADC`）——那是**椭圆曲线点运算代码里的生成元/常量表**，本身也是合法曲线点。用"是否被密钥档案引用"这个条件就能把它筛掉。这点写进代码注释，避免后来人误判。

### 2.3 逐机型验签结果（同一份未改动的脚本）

| 机型 | 文件 | model | 记录数 | 被签区间 | 摘要 SHA-256 | 公钥位置 / 链接地址 | 公钥指纹前 8 | 结果 |
|---|---|---|---:|---|---|---|---|---|
| **GX9 V1.5.1** | `fw/GX9__V15.bin` | MC282 | 36 | `[0x2A0, 0xFDC)` 3388 B | `7862f96f377432bc84b1d0aec3686ced7556a6939e15afdf6495a711fb009079` | `program+0x7A2BAA` / `0x04622BAA` | `9f1c0f68` | **VALID**（2 后端 + 7/7 负控） |
| G9 V2.7 | `out/g9/inputs/G9___V27.bin` | MC471 | 49 | `[0x2A0, 0x1488)` 4584 B | `c4292299398a8c9192d2e0991f36822feb62ec30f3016638cbf147a6a31b2a6b` | `program+0x887E62` / `0x06927E62` | `35862012` | **VALID** |
| GX80 V1.3 | `fw/gx80_GX80_V13.bin` | MC262 | 25 | `[0x2A0, 0xBE8)` 2376 B | `e6c27deb991b40f13e2c1f197b73ed244ea2b84c567602cbae6bd7884dd1d515` | `program+0x63B9D2` / `0x65B9D2` | `1186b368` | **VALID** |

**同一段代码、同一个公式、零机型分支**，三个不同代/不同 SKU 的官方包全部验过 —— 这是"格式复现正确"最硬的证据：如果范围/字节序/曲线理解错一点，三个都不会同时过。

### 2.4 密钥档案结构（三机型逐字段相同）

以 GX9 `0x7A2BEC` 为例（G9 `0x887EA4`、GX80 同构）：

| 档案偏移 | GX9 值 | 含义 |
|---|---|---|
| `+0x08` | `0x0472DD13` → `"jp"` | 区域/发行地字符串指针 |
| `+0x18` | `0x0472DD09` → `"panasonic"` | 厂商标识指针 |
| `+0x50` | `0x0472DCFE` → `"ecdsa-p256"` | **算法标识指针**（与仓库文档一致的字符串，实测就在这里） |
| `+0x54` | `0x40` = 64 | 公钥长度 |
| `+0x58` | `0x04622BAA` | **公钥指针** |
| `+0x5C` | `0x30435944`（`"DYC0"`） | 标签/魔数，三机型相同 |

验证器把 `+0x50 == "ecdsa-p256"`、`+0x54 == 64`、`+0x58 == base+公钥偏移` 三条全当硬断言——比仓库只查后两条更严。

### 2.5 负控（为什么"验过"不是碰巧）

脚本内置 7 项，全部必须被拒（实测 7/7）：

| 负控 | 含义 |
|---|---|
| `toc_plaintext_hash_bit_flip_rejected` | TOC 里某节的明文 SHA-256 翻 1 bit |
| `signature_bit_flip_rejected` | 签名翻 1 bit |
| `wrong_digest_byte_order_rejected` | 摘要按大端整数解 |
| `range_extended_to_payload_start_rejected` | 把范围扩到首个 payload（G9 的 `0x1600`） |
| `range_extended_to_eof_rejected` | 把范围扩到文件尾 |
| `big_endian_key_rejected` | 公钥按大端解 |
| `generator_constant_as_key_rejected` | 拿 P-256 生成元当公钥 |

另外做了**文件级**负控（在 `build/` 临时目录做，随后已删除）：

| 篡改 | 结果 |
|---|---|
| 翻签名 1 bit + 修好 CRC32 | **FAIL（拒）** |
| 翻 TOC 内某节明文摘要 1 bit + 修好 CRC32 | **FAIL（拒）** |
| 翻一个 payload 字节 + 修好 CRC32 | **PASS（签名仍有效）** |

第三条不是漏洞，而是一条重要的**设计事实**：**ECDSA 只覆盖元数据（TOC），payload 的真实性靠 TOC 里的逐节明文 SHA-256 在解密后校验**；外层 CRC32（`0x40`，覆盖 `[0x200, EOF)`）是**非密码学**的，且**不在被签范围内**（可任意重算）。所以"改包"的完整链条是：

```
改 payload  →  解密后明文 SHA-256 变  →  必须改 TOC 里的 32 B  →  被签区间变  →  签名失效  →  无解（无私钥）
                                    └→  CRC32 可重算（无用）
```

---

## 3. 离线验证器 `port/gx9/verify_signature.py`

* 纯读：只 `read_bytes`，不写镜像、不连 USB、不做任何签名运算；`--report` 才写一个 JSON（且拒绝覆盖已存在文件）。
* 不依赖 AES key：`program` 明文直接读 `out/gx9_dec/03_program.bin`，并且**先用 TOC 里的 `program` 明文摘要校验它**（GX9 实测 `72f1c906…03c65c` 命中），把"我用的明文是不是官方的"这件事钉死。
* 双后端：`cryptography` 51.0.1（OpenSSL 后端，成熟上游）+ 纯 Python（改编自仓库 MIT 实现，带 RFC 6979 A.2.5 自证）；两者必须一致。
* 通用 CLI：`--expect-model` / `--link-base` / `--expect-key-offset`，因此同一份代码能跑 G9 / GX9 / GX80（§2.3 就是这么来的）。
* 退出码：0 = 格式复现且全部负控被拒；1 = 其它（含输入不是官方样本、CRC 不符、公钥档案不符）。

```bash
cd nova-gx9
python port/gx9/verify_signature.py --selftest-only        # RFC 6979 向量自证
python port/gx9/verify_signature.py                        # GX9 官方包，默认路径
python port/gx9/verify_signature.py --json                 # 完整 JSON（含区间/指纹/负控）
# 交叉验证其它机型（证明代码没有机型分支）
python port/gx9/verify_signature.py \
  --image out/g9/inputs/G9___V27.bin --program out/g9/decoded/03_program.bin \
  --expect-model MC471 --link-base 0x060a0000 --expect-key-offset 0x887e62
python port/gx9/verify_signature.py \
  --image fw/gx80_GX80_V13.bin --program out/gx80_dec/03_program.bin \
  --expect-model MC262 --link-base 0x20000 --expect-key-offset 0x63b9d2
```

GX9 实测输出：

```
signed message   : [0x2a0, 0xfdc) = 3388 B, 36 records
digest (SHA-256) : 7862f96f377432bc84b1d0aec3686ced7556a6939e15afdf6495a711fb009079
public key       : program+0x7a2baa (0x4622baa), sha256 9f1c0f68e2bad2b265fae5b36d625bf9bc0a9e6c49302542fa4a1815730829d1
pure python      : VALID
openssl backend  : VALID
negative controls: 7/7 rejected as required
verdict          : signature format REPRODUCED
```

依赖：`cryptography`（本次按 AGENTS.md 硬规则 4 用清华镜像装上，51.0.1）。纯 Python 后端零依赖，装上不装都能跑其中一条。

**限制（写进脚本 docstring，避免被当成"能刷"）**：验证通过只证明"我们复现的被签消息构造与官方一致"，**不证明**改包会被相机接受、不证明有私钥、不构成签名/刷机能力。

---

## 4. 容器重建：通用 vs 机型相关

### 4.1 仓库的重建做法（`tools/roundtrip_g9_v27.py` + `tools/cipher-codec/cbc.c`）

1. 先 `read_image()` 钉死输入 BIN 的 SHA-256 与外层 CRC32；
2. 对 49 条记录逐条：名字校验（12 B、`[A-Za-z0-9_]`）→ `relative + 0x200 == len(rebuilt)`（连续性）→ `flags ∈ {2,3}` 且 `+0x4C` 保留区全 0 → 读明文 → `sha256(明文)` 必须等于 TOC 里的 32 B → `flags==3` 时用 key+该条 IV 重新加密 → **必须与服务端原密文逐字节相等** → 重建 92 B 记录（名字/相对偏移/长度/目标/标志/摘要/IV/保留）也要逐字节相等；
3. `rebuilt = bytearray(image[:0x1600])` 起头，然后按顺序 append 每节存储字节；
4. 最后 `crc32(rebuilt[0x200:])` 写回 `0x40`；断言整镜像逐字节等于原文件（`matches_pinned_original_byte_for_byte: true`，81,952,256 B，49 节、45 节加密）；
5. **签名区原样保留**（重建的是"未改包"，所以不需要重新签名）。

编码器是 C（AES 轮函数 + CBC，可传 `rounds` 5/10），构建脚本钉 Zig 0.17.1；三组控制：NIST SP 800-38A 四块 CBC、公开的 5 轮 GM1 向量、跨流缓冲边界的链式自洽。

### 4.2 通用 / 机型相关清单

| 层面 | 是否通用 | G9（MC471） | **GX9（MC282）需要换成** | 依据 |
|---|---|---|---|---|
| 外层头 `0x40` CRC32（覆盖 `[0x200,EOF)`） | ✅ 通用 | 同 | 无需改（算法同、偏移同） | 三机型实测 CRC 全对 |
| `"panasonic"` 内层标记 @`0x200` | ✅ 通用 | 同 | 同 | 三机型实测 |
| 签名字段 @`0x220` 64 B | ✅ 通用 | 同 | 同（**格式已复现，但签不出来**） | §2 |
| 内层头 @`0x2A0`（64 B 复制外层头） | ✅ 通用 | 同 | 同 | 三机型实测 |
| 内层 `+0x40` 首个 payload_off | ✅ 通用（**值不同**） | `0x1400` | `0xE00` | 实测 |
| 内层 `+0x44` 数据区字节数 | ✅ 通用（**值不同**） | `0x4E26800` | `0x61C8C00` | 实测 |
| 内层 `+0x48` 记录数 | ✅ 通用（**值不同**） | 49 | **36** | 实测 |
| TOC 记录 92 B 布局（name/off/size/dest/flags/sha256/IV/reserved） | ✅ 通用 | 同 | 同（36/36 保留区全 0） | 实测 |
| 数据区起点 | ✅ 通用（**值不同**） | `0x1600` | **`0x1000`** | 实测 |
| 每节摘要 = **明文** SHA-256 | ✅ 通用 | 同 | 同（36/36 命中） | 实测 |
| AES 算法 | ✅ 通用 | AES-128-CBC **5 轮** | 同 | 实测 6/6 字节级往返 |
| **AES key** | ❌ 机型相关 | `e30b70e1…0b1d` | 项目已有：`secrets/gx9_key.hex`，指纹 `527bb069…31ac9b`（与 flickering-star 公布的 GX9 指纹一致） | 本地实测 |
| **公钥位置/档案** | ❌ 机型相关 | `program+0x887E62` | **`program+0x7A2BAA`**（档案 `0x7A2BEC`） | §2.2 |
| **链接基址** | ❌ 机型相关 | `0x060A0000` | **`0x03E80000`** | `out/g9/g9_facts.json` |
| 编码器实现 | ✅ 可换 | 仓库的 C（钉 Zig 0.17.1） | **不需要移植**：项目 `fw/lumix_aes.py` 已够用 | 实测 |
| 签名（重签改包） | ❌ **不可能** | 无私钥 | 无私钥 | §2.5 |

**结论**：GX9 的容器重建 = 把 G9 重建脚本里的 4 个常量换掉（`payload_start 0x1600→0x1000`、`count 49→36`、`KEY`、`MODEL`），其余逻辑逐行适用。加密那一半我们**已经用项目自己的 `fw/lumix_aes.py` 实测过**：

```
loader1 4096 B, loader2 32768 B, dram_sleep 6144 B, zboot 2048 B, dtb 4096 B, apu_inst 11264 B
→ 用 5 轮 CBC + 各自 IV 重加密，与原密文逐字节相同：6/6
→ 10 轮对照：不相同（证明 oracle 不是空转）
→ 错误 IV 对照：不相同
```

（仅测 ≤32 KiB 的小节，避免纯 Python AES 跑满 100 MB 的等待；`program`/`rootfs` 等大节算法相同、只是慢。）

### 4.3 但"重建 ≠ 可刷"——这是本次最重要的判断

* 现状的 `package_gx9.py` 输出的 `loader6.patched.bin` 是**明文 program 组件**，不是 UPD；
* 要做成 UPD，得：改 program → 重加密 → **改 TOC 里 program 的 32 B 明文摘要** → 重算 CRC32 → **重新签名**；
* 前四步都能做（§4.2 全绿），**最后一步做不了**：私钥不在我们手里，也不在任何公开仓库里；仓库作者同样明确写 "No signing key … is provided"；
* 而且即使某天签出来，还有 §1.4 的两道门：context allowance 策略字节、安装 job 的存储守卫。

所以工程路线上，**"造可刷包"应当继续判死**，NOVA 的正解仍是运行期补丁 + 现场回滚方案。**本次成果的价值是把"格式未知"从风险清单里划掉**（这样如果将来出现"原厂签名 + 运行期注入"的组合方案，我们能立刻判断哪些包是真的），而不是打开刷机通道。

---

## 5. 恢复方案：仓库没有提供

`docs/recovery.md` + `evidence/recovery-summary.json` 讲的是**密钥恢复**，不是**变砖恢复**：

* 内容：进 service 模式（`04DA:2370`）→ 只读命令 `0x5C`/`0x38`/`0x9B` → 从 RAM 镜像里扫出 16 B AES key → 用"loader3 完整 49152 B 的 SHA-256 = `be158aec…50f95`"当唯一判据接受 key；
* 明确边界（原文）："No accepted modified update, signature-enforcement bypass or **hard-brick recovery method** is demonstrated."

**GX9 的"无恢复方案"这一项没有任何改善**。任何写 flash 的动作仍然是不可逆赌博。

---

## 6. 还差什么（按可解性排序）

| # | 缺口 | 状态 | 下一步 |
|---|---|---|---|
| 1 | UPD 被签消息格式（原 `U4`） | ✅ **已关闭** | 把 `reports/gx9-target-fields.md` 的 U4 标 done；`package_gx9.py` 里 `signature_reason` 那句"format not reproduced"应改成"format reproduced, private key unavailable" |
| 2 | MC282 容器重建（`records()` 写死 MC262） | 🟡 **有解，未实现** | 按 §4.2 的 4 个常量改 `repo/installer/gx80inst/rebuild.py` **或**（更稳）在 `port/gx9/` 里写 GX9 版重建器，不碰 `repo/` |
| 3 | 改包重签名 | ❌ **不可解** | 无。除非拿到私钥（不可能）或证明设备端可被绕开（见 §1.4） |
| 4 | 设备端接受策略（allowance 字节、boot info、存储守卫） | 🔴 **未复现** | GX9 的这些地址与 G9 不同（G9 `0x081C3444` / `0x06138000+0x1A`），需要把 GX9 的 `signature_wrapper` / 策略采样点重新定位；可用仓库的 Unicorn 思路，但 GX9 需要自己的地址 |
| 5 | 变砖恢复 | 🔴 **无** | 无公开先例；只能靠"不写不可逆区"的工程约束 |

**能立刻做的两件小事**（都不涉及刷机）：
1. 把验证器接进 `port/gx9/verify.py` 的门禁，作为"官方样本完整性"的常驻检查（跑一次 < 1 s）；
2. 用 §2.2 的"曲线点扫描"给 GX9 的 **AES key 档案**也做一次交叉定位（`0x8D02BC`，`WZdHYAXg` 锚点，`reports/gx9-key-runbook.md` 已注明），两条独立路径互相印证 key 位置。

---

## 7. 证据索引

| 结论 | 出处 |
|---|---|
| 签名格式 / 被签区间 / 端序 / 公钥位置 | `info/github/flwrgirl__lumix-g9-firmware/tree/docs/authentication.md` |
| 参考实现（Python） | `…/tree/tools/verify_update_signature.py` |
| 原生 wrapper 三条控制 | `…/tree/evidence/native-signature-summary.json`、`…/tree/docs/authentication.md` §Control |
| 容器布局 / TOC 92 B / 5 轮 CBC / key 位置 | `…/tree/docs/format.md` |
| 未改包字节级重建 | `…/tree/docs/packaging.md`、`…/tree/tools/roundtrip_g9_v27.py`、`…/tree/evidence/roundtrip-summary.json` |
| 原生 decoder 12 组控制 / 错误码 / allowance 分支 | `…/tree/docs/emulation.md` |
| 恢复 = 读 key，不是变砖恢复 | `…/tree/docs/recovery.md`、`…/tree/evidence/recovery-summary.json` |
| GX9 链接基址 `0x03E80000` | `out/g9/g9_facts.json` → `link_bases.gx9` |
| GX9 AES key 指纹 `527bb069…` | `reports/gx9-key-runbook.md`、`fw/decrypt_upd.py` 常量 |
| G9 样本与我们副本同源 | `out/g9/g9_facts.json` → `source.matches_flwrgirl_pinned_sample: true` |
| 本次验签结果 | `port/gx9/verify_signature.py`（可复跑，退出码 0） |

## 8. 复现命令汇总

```bash
cd nova-gx9
# 1) 仓库工具在我们自己的 G9 副本上复现
(cd info/github/flwrgirl__lumix-g9-firmware/tree && \
   python tools/verify_update_signature.py \
     ../../../../out/g9/inputs/G9___V27.bin \
     ../../../../out/g9/decoded/03_program.bin)
# 2) GX9 官方包验签（本次主结论）
python port/gx9/verify_signature.py
# 3) 三机型同构（G9 / GX80）
python port/gx9/verify_signature.py --image fw/gx80_GX80_V13.bin \
  --program out/gx80_dec/03_program.bin --expect-model MC262 --link-base 0x20000 \
  --expect-key-offset 0x63b9d2
# 4) 5 轮 CBC 算法自检（GX9 的 6/6 字节级往返是一次性只读检查，见 §4.2，
#    用 fw/lumix_aes.cbc_encrypt 对 out/gx9_dec/*.bin 重加密后与原密文比对）
python fw/lumix_aes.py
```
