# GX9 公钥写入工具：GX80 → GX9 移植对照（`port/gx9/pubkey_patch_gx9.py`）

> **一句话**：把 GX80 真机验证过的"32 次 `0x9c` 半字写换掉 RAM 里的验签公钥点"移植到 GX9；默认只读；写地址两层白名单；三条路径 + 4 条必测负向（外加 7 条）全部离线通过。
> **本轮没有连相机、没有向 04da:2370 发过任何一帧**——所有"通过"都来自帧回环假设备（`FakeCamera`）。
> 时间：2026-12-06。写入文件仅 3 个（见 §0）。

---

## 0. 交付物与铁律

| 文件 | 作用 |
|---|---|
| `port/gx9/pubkey_patch_gx9.py` | 工具本体：`--inspect`（默认）/`--apply`/`--restore` |
| `port/gx9/test_pubkey_patch.py` | 离线测试：13 组（3 正向 + 10 负向/单元），假设备帧回环 |
| `reports/pubkey-port.md` | 本文 |

- 未改 `repo/`；未改 `port/gx9/usb_read.py`、`verify_signature.py`；未改 `reports/INDEX.md` / `_todo.json`（台账登记由 lead 做）。
- 读路径**原样调用** `usb_read.exchange()`（它自己再跑一遍 `assert_read_only`）；写路径因 `usb_read` 按设计拒绝 `0x9c`，复用了同一组端点/时序常量（`u9.EP_OUT`、`u9.EP_IN`、`u9.SETTLE_S`、`u9.TIMEOUT_MS`），没有另写 USB 层。
- ⚠️ 术语校正：任务书写 `DEFAULT_TIMEOUT`，本项目中不存在这个名字；`usb_read.py:75` 的常量是 **`TIMEOUT_MS = 1500`**，工具用的就是它。

---

## 1. 地址映射：GX80 → GX9（每一行都写了推导）

GX9 侧全部从 `out/gx9_dec/03_program.bin` 现场重算；GX80 侧数值只来自 `repo/installer/project/gx80_pubkey_patch.py` 的注释（该工具的 v1.2 明文镜像不在本工作区，**未复算**，标注为"工具注释"）。

| 项 | GX80 v1.2（工具注释） | **GX9 V1.5（本轮重算）** | 推导 / 证据 |
|---|---|---|---|
| `program` 链接基址 | `0x00020000` | **`0x03E80000`** | `verify_signature.py:74` `GX9_LINK_BASE`（loader3 字面量）；`reports/gx9-key-runbook.md` 独立记录服务地址 `0x83E80000` |
| service 视图 | `link + 0x80000000` | 同 | `usb_read.RAM_SERVICE_BASE`；`reports/usb-handlers.md` §2 实测 `0x9b/0x9c/0x5c` 吃 service 地址 |
| 公钥点 link | `0x0065B8D2` | **`0x04622BAA`** | `= 0x03E80000 + 0x7A2BAA`；`verify_signature.py` 实测 program+`0x7A2BAA` 的 64 B 在 P-256 上，sha256 `9f1c0f68…` |
| 公钥点 service | `0x8065B8D2` | **`0x84622BAA`** | `0x04622BAA + 0x80000000` |
| 1 KiB 块 | `0x8065B800` | **`0x84622800`** | `0x84622BAA & ~0x3FF`；整块 sha256 `3a2845f6…`（与我方 `reports/installer-write-port.md` §2.3 独立重算一致） |
| 块内偏移 | `0xD2` | **`0x3AA`** | `0x84622BAA - 0x84622800`；偶数 → 半字对齐 |
| 半字数 | 32 | **32** | `64 B / 2` |
| 描述符 link | `0x0065B914`（`+0x58` → 点） | **`0x04622C40`**（`+0x04` → 点） | profile `0x04622BEC` 的 `+0x54 = 0x40`（长度）、`+0x58 = 0x04622BAA`（指针）；固件自己的三元组在 **`0x04622C3C` = `{0x0472DCFE, 0x40, 0x04622BAA}`**，与 `reports/installer-write-port.md` §2.3 记录逐字节相同 |
| 描述符 service | `0x8065B914` | **`0x84622C40`** | `+0x80000000` |
| 描述符所属 1 KiB 块 | 与公钥同一块（块内 `+0x114`） | **`0x84622C00` `+0x40`（另一个块）** | 见 §2 |
| 写入窗口 | 工具只写 PUB 起的 64 B，无窗口检查 | 白名单 `0x84622800..0x84622C40`；**实际只写 `0x84622BAA..0x84622BEA`** | 见 §3 |
| profile 基址 | （未用） | `0x04622BEC`，块内 `+0x3EC` | `verify_signature.py:76` `GX9_PROFILE_OFFSET`；`+0x18` → `"panasonic"`、`+0x50` → `"ecdsa-p256"`、`+0x5C` = `0x30435944`(`"DYC0"`) |

**本次独立复核（可复现）**：

```
python -c "p=open('out/gx9_dec/03_program.bin','rb').read();
           import hashlib; print(hashlib.sha256(p[0x7A2BAA:0x7A2BEA]).hexdigest());
           print(hex(0x84622C40-0x84622800))"
→ 9f1c0f68e2bad2b265fae5b36d625bf9bc0a9e6c49302542fa4a1815730829d1
→ 0x440
```

---

## 2. 必须纠正的一处推导：描述符 **不在** 公钥块里，也不是 `+0x3C0`

任务书写"描述符 `0x04622C40`（同块 `0x3C0`）"。按 1 KiB 块算，这句不成立：

```
0x84622C40 - 0x84622800 = 0x440   > 0x3FF      ← 已经超出公钥那个 1 KiB 块
0x84622C40 & ~0x3FF      = 0x84622C00 (+0x40)  ← 它自己的块是"下一块"
0x84622800 + 0x3C0       = 0x84622BC0          ← 这个位置在 64 B 公钥点内部（0x3AA..0x3EA）
```

也就是说：若照"同块 `+0x3C0`"去读，读到的会是**公钥字节本身**，不是描述符；若再拿它推写入地址，就会把密钥当结构体写。GX80 之所以能"一块搞定"，是因为它的描述符恰好落在 `+0x114`；GX9 的算术不允许。

工具实际做法（`pubkey_patch_gx9.py`）：

- 公钥块 `0x84622800`：`0x5C` 读 1 KiB，取 `+0x3AA..+0x3EA`；
- **描述符块 `0x84622C00`：另发一次 `0x5C`**，取 `+0x40`（len）/`+0x44`（ptr）/`+0x48`（tag）；
- profile 基址 `0x04622BEC` 确实与公钥同块（`+0x3EC`），这一段随公钥块一起被比对。

两处都只是**读**，`--inspect` 一共发 2 个 `0x5C`（测试里断言 `len(op_frames(0x5C)) == 2`）。

---

## 3. 守卫对照表（GX80 → GX9）

| 守卫 | GX80 `gx80_pubkey_patch.py` | **GX9 `pubkey_patch_gx9.py`** | 为什么 |
|---|---|---|---|
| 默认动作 | 三模式必选其一（`required=True`） | **不带参数 = `--inspect`** | 任务要求"默认只读"；手滑不带参数不会写 |
| 状态判定 | 整块 == 镜像 → official；== 镜像+我们的 key → custom；否则 UNKNOWN → 直接 return 3 | 同三态；但 `--inspect` **只有 official 才 exit 0**（custom/unknown 都 exit 3） | 让"inspect 通过"= "官方指纹匹配"，可直接当 apply 的闸门 |
| apply 前置 | 状态非 UNKNOWN 即可 | **五道闸**：① `--yes-i-understand` ② `--key` ③ inspect 必须 official + 公钥块与镜像一致 + 描述符块一致 ④ 每写一个半字回读 ⑤ 结尾整块回读 + 指纹断言 | 任务 ①–⑤ 逐条落地 |
| 交互确认 | 无 | `--yes-i-understand`（缺了在**开相机之前**就 exit 2） | 一个错地址不是"被拒"而是总线错误/挂死 |
| 密钥来源 | 默认 `keys/gx80_custom_p256.json`（私钥 `d` 派生公钥） | `--key` 必填，只收**公钥**（64 B `x‖y` LE；hex 或 JSON）；要求点在曲线上；若等于官方点直接拒绝 | 本工具不需要私钥 |
| 每写回读 | 无（只在结尾整块校验） | **每写 1 个半字就回读**：默认 `0x9b` 读同一 service 地址，`--readback link` 改用 `0x48` 读 link 地址 | `0x9c` handler 零检查，回读是唯一安全网 |
| 结尾校验 | 整块 == 期望块，且"只有 64 字节不同" | 同 + **描述符块未变** + 运行态公钥 sha256 == 写入的 key 且 ≠ 官方 | 加一条"没顺手改坏别处" |
| 指纹断言 | 只记录 official/custom 的 sha256 | **镜像侧 + 运行态侧都断**（`9f1c0f68…`） | 镜像侧挡住"拿被改过的 program 当 restore 源" |
| 写地址白名单 | 无（只写计算出的 PUB） | 两层：外层 `0x84622800..0x84622C40`；内层只允许 64 B 公钥跨度 `0x84622BAA..0x84622BEA`；再加半字对齐 | 任务要求"自己加地址白名单" |
| flash | 不写 flash | 不写 flash；**任何 `< 0x80000000` 的写地址按"flash/refresh 窗口"拒绝**，从构造上无路径 | 任务"硬禁止" |
| `0x70` / `0x40000000` | — | 按名字拒绝（直接复用 `u9.DENY_OPCODES` / `u9.DENY_ADDRS` 的理由字符串） | 冻结真机的两个已知雷 |
| `0x48` 写模式 | — | 写守卫拒绝任何 `0x48` 写形帧；工具只用 `0x48` 的**读**模式做交叉回读 | `reports/usb-handlers.md` §4.2 证实 `frame[4]=1` 就是写 |
| restore 前置 | 要求状态非 UNKNOWN（半写坏时反而 restore 不了） | **不要求 official 状态**：只要求镜像侧是官方 + 回读视图与 1 KiB 读一致；专为"写坏一半"设计 | 回滚必须比前进更容易 |
| 日志 | 总是写 `dumps/pubkey_patch_*.json` | `--log PATH` 可选，默认不落盘 | 默认只读不写文件 |

---

## 4. 三条路径的实际行为

| 路径 | 前置条件 | 发出的帧 | 退出码 |
|---|---|---|---|
| `--inspect`（默认） | 只有读 | `0x5C`×2（公钥块、描述符块）+ `0x9B`×1 + `0x48`×1（交叉视图；`--no-probe` 可省） | 0 = official；3 = 非 official/读失败；2 = 输入或守卫拒绝 |
| `--apply` | ①`--yes-i-understand` ②`--key` ③inspect official（含回读视图可用） | 3 的 inspect 帧 + `32×(0x9C + 0x9B回读)` + `0x5C`×2（结尾整块 + 描述符块） | 0 = 32/32 + 整块校验过；2 = 守卫拒绝（**0 写**）；3 = 中途失败（附"已写入 N/32"） |
| `--restore` | 镜像侧官方指纹 + 回读一致（不要求相机状态） | `0x5C`×2 + 1 次回读一致性探测 + `32×(0x9C + 0x9B)` + `0x5C`×1 | 0 = 官方 key 已回；2 = 拒绝（0 写）；3 = 中途失败 |

退出码 `1` 本工具不使用（沿用 `usb_read` 的 0/2/3 语义：3 = 硬件/协议层失败）。

### 4.1 `--inspect`（真 program 镜像 + 假设备，官方态）

```text
program image : out\gx9_dec\03_program.bin
address map   : link 0x04622baa -> service 0x84622baa
                key block 0x84622800 +0x3aa..+0x3ea (32 halfwords)
                profile   0x04622bec -> block 0x84622800 +0x3ec
                descriptor 0x04622c40 -> 0x84622c40 = block 0x84622c00 +0x40
                (the descriptor is NOT in the key block: it is 0x440 past its start)
state         : official
key sha256    : 9f1c0f68e2bad2b265fae5b36d625bf9bc0a9e6c49302542fa4a1815730829d1
                expected official 9f1c0f68e2bad2b265fae5b36d625bf9bc0a9e6c49302542fa4a1815730829d1
key block     : sha256 3a2845f62a7b0afeaba2bdac8d5ece1902f296b4219b193004c3dbcc398ff6cc
                official V1.5 block 3a2845f62a7b0afeaba2bdac8d5ece1902f296b4219b193004c3dbcc398ff6cc
descriptor    : len 64, pointer 0x04622baa, tag 0x30435944 ("DYC0")
                block matches the program image: yes
                algorithm 'ecdsa-p256', vendor 'panasonic'
read-back     : 0x9b @0x84622baa = 0x5754 ok, 0x48 @0x04622baa = 0x5754 ok (expected 0x5754)
inspect       : PASS (official state; nothing was written)
[exit 0 ]
frame types sent: [0x48, 0x5C, 0x9B]      ← 只有读 opcode，没有 0x9c
```

### 4.2 `--apply`（假设备，官方 → 我们的 key）

```text
guard 1/5 : --yes-i-understand given
guard 2/5 : key ...\gx9_custom.hex (64 B, sha256 0e3d380d15ee1ab5..)
guard 3/5 : inspect PASS (state official, fingerprint 9f1c0f68e2bad2b2.., descriptor block matches the image)
            write  1/32  0x84622baa = 0x9fb6  readback ok
            ...
            write 32/32  0x84622be8 = 0x7903  readback ok
guard 4/5 : 32/32 halfwords written and read back through 0x9b (service view)
full-block verification: OK (only the 64 key bytes differ)
guard 5/5 : fingerprint 0e3d380d15ee1ab50e5f2cd09ee85675480e9af811c038d65fdae401fcdf7d07
apply         : PASS (32/32 halfwords; RAM only -- a power cycle restores the official key)
[exit 0 ]
```

### 4.3 `--restore`（假设备，换回官方）

```text
            write  1/32  0x84622baa = 0x5754  readback ok
            ...
            write 32/32  0x84622be8 = 0x518f  readback ok
restore       : PASS (32/32 halfwords; fingerprint 9f1c0f68e2bad2b2.. = official)
[exit 0 ]
```
（已在官方态时：`restore : already official; no writes sent`，0 帧 `0x9c`。）

---

## 5. 帧与回复（全部复用 `usb_read` 的构造/校验）

| 用途 | 帧 | 回复 |
|---|---|---|
| 读 1 KiB 块 | `0x5C`，1030 B，`[4:8]=addr`、`[8:12]=addr+1024` | 1030 B，`01 00 ff 05 …`（`u9.validate_block_reply`） |
| 读半字（service） | `0x9B`，16 B，`[4:8]=service addr` | `08 00 ff 36 <u16> …`（`u9.validate_short_reply`） |
| 读半字（link，交叉验证） | `0x48`，`[4]=0`、`[5]=0`、`[6:10]=link addr` | `08 00 ff 49 00 <u16>`（`u9.validate_word_reply`） |
| **写半字** | `0x9C`，16 B，`[4:8]=service addr`、`[8:10]=value`、`[14]=sum`、`[15]=0` | 文档形态 `08 00 ff 01 00 …`（`reports/usb-handlers.md` §4.4 表；`0x053FA648` ACK(0x01)） |

写回复的处理（刻意分层，避免"ACK 形态没见过就把相机写坏一半"）：

- 长度/校验/类字节坏 → **fatal**（总线可能已错位）；
- `0x01` 且 status 字节非 0 → **fatal**（文档里的错误通道，例如 `0x35` 回 `03`）；
- 形态不认识的"好帧" → **告警一次，以半字回读为准**；
- 回读不符 → **立即停**，报"已写入 N/32，可用 `--restore` 回滚"。

---

## 6. 测试：13 组全绿（4 条必测负向 + 7 条附加）

命令：`python port/gx9/test_pubkey_patch.py`（也可 `python -m pytest port/gx9/test_pubkey_patch.py -q` → `13 passed`）。

### 6.1 三条正向

| 组 | 断言要点 |
|---|---|
| inspect（`--inspect` 与**不带参数**两种） | exit 0；state official；key sha256 = `9f1c0f68…`；描述符 len=64/ptr=`0x04622BAA`/tag=`0x30435944`；描述符块 == 镜像；`0x9b` 与 `0x48` 读到同一个首半字 `0x5754`；**0 个 `0x9c` 帧**；恰好 2 个 `0x5C` |
| apply → restore | 32 个 `0x9C`，地址 `0x84622BAA+2i` 顺序正确，载荷逐字节等于目标 key；每写都有 `0x9B` 回读；结尾 32/32；描述符块未被改；restore 后整块 == 镜像、再 32 个 `0x9C` |
| restore（已在官方态） | exit 0；`already official`；0 个 `0x9C` |

### 6.2 四条必测负向

| # | 场景 | 实际结果 |
|---|---|---|
| ① | **指纹不符**（相机块的 64 B 被换成我们的 key，其余同镜像） | `--inspect` exit 3、state `custom`、official=False、打印 FAIL；`--apply` exit 2（guard 3/5），**0 个 `0x9c` 帧** |
| ② | **写回读不一致**（第 5 个半字写下去，回读返回旧值） | exit 3；输出逐字包含 **`已写入 4/32，可用 --restore 回滚`**；只发了 5 个 `0x9C`；`report["apply"]["written_halfwords"] == 4`；随后 `--restore` 把半写块修回官方 |
| ③ | **地址越界**（10 个地址 + `0x70` + `0x48` 写形帧 + `0x9B` 读帧） | 全部 `Refused`：`0x84622800`（窗口内/公钥跨度外）、`0x84622A00`、`0x84622C3E`、`0x84622C40`、`0x84620000`、`0x40000000`、`0x00000000`、`0x84622BAB`（奇数）、`0x84622BEA`（尾后半字）、`0x84622BEC`（profile）；首/末半字 `0x84622BAA`/`0x84622BE8` 接受 |
| ④ | **未 `--yes-i-understand`** | exit 2；`guard 1/5`；**相机工厂根本没被调用**（`never_opened` 会抛异常），即 0 帧。同组还验了"没有相机时"：保留 `usb_read` 的提示、退出码归一为 2（不是 1） |

### 6.3 六条附加负向/单元（另含 1 条常量自检，跑在 inspect 组里）

| 组 | 结果 |
|---|---|
| 未 `--key` | exit 2、`guard 2/5`、相机未打开 |
| 镜像被改（profile len=32 / ptr 偏 2 / tag=0 / 镜像里换成我们的 key） | 4 种都在**开相机之前** exit 2（`validate_image` 复用 `verify_signature.check_profile` + 指纹） |
| key 文件解析 | hex / JSON `public_key_le` / JSON `x,y` 均可；非曲线点、长度不足拒绝；拿官方 key 当 `--key` 拒绝（0 写） |
| `0x9C` ACK 分类 | 文档 ACK 接受；status≠0 fatal；校验坏 fatal；未知好帧只告警；短回复 fatal |
| `0x9B` 被相机拒（status 03） | inspect exit 3；apply exit 3 且 **0 个 `0x9C`**（回读不可用就不盲写） |
| restore 回读与 1 KiB 读不一致 | exit 2，0 写 |
| 常量自检 | `DESC_BLOCK == BLOCK + 1024`、`DESC_SERVICE - BLOCK == 0x440` |

### 6.4 测试输出尾

```text
ALL PASS: 13/13 test groups, no camera was opened
13 passed in 25.13s          (pytest)
```

另外用**真实 `out/gx9_dec/03_program.bin` 的两个 1 KiB 块**喂假设备又跑了一遍 inspect/apply/restore：
inspect `PASS`、apply `32/32` + 整块校验 OK、restore 后 `block identical to image: True`。
这说明工具吃的是真镜像的描述符/公钥/块内容，而不是测试里编造的字节。

---

## 7. 真机执行前必须确认的 5 件事

> 前 4 件都能用**只读**手段先做（`--inspect`），第 5 件是操作准备。任何一条不满足，`--apply` 的 guard 3/5 会直接拒绝，不会写。

### ① 地址视图对得上：写用 service，读回也得在同一个视图看到同一个值

- 现状：`0x9c` 吃 service 地址（`0x84622BAA`），`0x9b` 也是 service；`0x48` 吃 **link** 地址（`0x04622BAA`，这一条我们真机验过 `0x48@0x0634FCD4`）。
- 怎么确认：`--inspect` 应打印
  `read-back : 0x9b @0x84622baa = 0x5754 ok, 0x48 @0x04622baa = 0x5754 ok (expected 0x5754)`。
- 不通过的后果：`0x9b` 回 status `03`（`usb_read` 文件头注明 `0x9b` 是"lfr 验过、我们没验"）→ 用 `--readback link`；但若 `0x48` 也读不到 `0x5754`，说明地址视图假设错了，**停**。

### ② 运行时那 1 KiB 块与 `program` 镜像逐字节相同，且该页在 MPU 下可写

- "official" 判定的定义就是"整块 == 镜像"。`--inspect` 必须 `state official`；只有 64 B 不同 → `custom`（拒绝）；其它差异 → `unknown`（拒绝）。
- 页权限**无法静态证明**：`0x9c` 的 handler 零检查（`reports/usb-handlers.md` §3.8），写只读页/未映射页的后果是 data abort、dispatcher 挂死（`0x70@0x40000000` 先例，需拔电池）。这条只能真机承担，所以工具用两层白名单把可写范围压到 64 B。

### ③ 验签**确实**从 `0x04622BAA` 取值（消费点还没追到）

- 已证：固件自己的 profile 指认 `0x04622BAA`（三元组 `{0x0472DCFE, 0x40, 0x04622BAA}`），镜像里 64 B 在 P-256 上、指纹 `9f1c0f68…`。
- 未证：verifier 读这个槽的**代码点**（`reports/usb-handlers.md` §5 第③条明确列为未追）。
- 建议：静态追到读取点；或用一个我们自己签的测试 UPD 在替换后跑验收（需要签名链，另立项）。在这条落实前，`--apply` 只能证明"键被换掉了"，不能证明"相机接受了我们的包"。

### ④ `0x9C` 的 ACK 形态 + 写后可见性（缓存/多核）

- 预期 ACK `08 00 ff 01 00 …`（GX9 handler 走 `0x053FA648` ACK(0x01)；GX80 真机同形）。形态不同只会告警，**回读才是判据**；回读不符立刻停。
- 写是同核 `strh`。若验签在**同一次开机、写之后、同核**执行 → 缓存自然一致。若验签在另一核、或它在写入前已缓存了这个槽 → 需要 cache maintenance 或重新上电，而**重新上电就等于恢复官方 key**，实验作废。真机前必须把"验签发生在写之后、同一会话内"确认下来。

### ⑤ 回滚路径真的可用（这是唯一的安全网）

- 断电即恢复（纯 RAM，不落 flash，无持久化）；`--restore` 从 `out/gx9_dec/03_program.bin` 取官方 64 B（不再联网）。
- restore 源的可信度已有证据：`python port/gx9/verify_signature.py` 报
  `model MC282 / 0151`、`outer CRC32 af368de2 OK`、`digest 7862f96f…`、`public key program+0x7a2baa (0x4622baa), sha256 9f1c0f68…`、`pure python VALID / openssl VALID / 负控 7/7`。
  该脚本同时用 TOC 里的明文 SHA-256 校验了 `03_program.bin`（不匹配会抛错）。
- 真机前要做的是**操作准备**：service 模式进入/退出（`reports/gx9-key-runbook.md` §1：P 档 + 按住 PLAYBACK + AF/AE LOCK + → 开机）、电量、拔电池方式；并先在相机上跑一次只读 `--inspect` + 一次"已经在官方态"的 `--restore`（走 `already official` 分支，0 写），确认工具链在这台机器上真的能读能连。

---

## 8. 边界与未验证项（不要当成已证）

1. **没有真机**：三条路径、13 组测试全部是帧回环假设备；`0x9C` 写路径在本项目里**从未**对真机执行过（GX80 是同构原语、不同机型）。
2. `0x9B` 是 lfr 在 GX9 上验证、**我们没有**（`usb_read.py` 文件头原话 "NOT verified by us"）。所以 apply 强制要求 `0x9B` probe 通过，否则拒绝；备选 `--readback link` 用 `0x48`（我们真机验过 `0x48` 读）。
3. 不做：签名链、UPD 重建、flash 写、`0x34` policy 写、`0x48` 写模式、`0x70`。
4. 本文不声称"相机一定接受用我们 key 签的包"——那需要另外的签名/验收工程。
5. `reports/INDEX.md`、`_todo.json`、`CURRENT.md` 未改动（只允许写 3 个文件）；台账登记请 lead 补。

---

## 9. 复现命令

```bash
cd nova-gx9

# 离线：官方 UPD 验签 + 公钥/指纹（只读，不联网）
python port/gx9/verify_signature.py

# 离线：13 组测试（不连相机）
python port/gx9/test_pubkey_patch.py
python -m pytest port/gx9/test_pubkey_patch.py -q

# 真机（第一枪永远只读）
python port/gx9/pubkey_patch_gx9.py --inspect

# 真机：换 key（需要 64 B 公钥文件，x||y little-endian，hex 或 JSON）
python port/gx9/pubkey_patch_gx9.py --apply --yes-i-understand --key <our_pubkey.hex>

# 真机：回滚
python port/gx9/pubkey_patch_gx9.py --restore
```

`--key` 文件格式（工具不生成、也不读私钥）：

```
# 128 个 hex 字符（64 B），或 JSON {"public_key_le": "<hex>"} / {"x": "...", "y": "..."}
5457292f06fd79bfe31382149189bfda91c46a6835f603280c632239657e051e...
```
