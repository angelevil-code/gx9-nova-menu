# GX9 安装包配方（installer-package）

> 项目 NOVA-GX9 · 2026-12-06 · 交付物：`port/gx9/targets_gx9.json`、`port/gx9/package_gx9.py`、`out/pkg/**`、本报告
> 输入只读：`repo/installer/`、`fw/GX9__V15.bin`、`out/gx9_dec/03_program.bin`、`out/loader_gx9.bin`、`reports/gx9_toc.json`、`reports/*.md`
> **结论先行：这不是可刷包。** 本文定义的是一份完整的「包配方 + 可复算校验 + 待签名中间产物」，不是能进相机的固件。

---

## 0. 一页纸结论

| 问题 | 结论 | 依据 |
|---|---|---|
| `packages[].recipe` 六类 action 是否齐全 | **是**：`pubkey / hook / stub / version / fwid / payload` 各恰好一次 | `port/gx9/targets_gx9.json`；脚本 C02 |
| 安装器能否读取该文件 | **能**：`gx80inst.targets.Targets.load()` 通过（格式 1、包哈希、result_state、routes、blocks 全部合法） | 脚本 C04；§5 |
| 安装器能否用它构建 GX9 包 | **不能，且必须不能**：stock engine 只实现 `pubkey` + `loader_json`；`recipe_patches()` 在 `hook` 处抛 `unknown recipe step`，`rebuild.records()` 在 `MC282` 处抛 `Unexpected model` | §1.2、§5 |
| 校验项通过数 | **35 / 35 硬校验通过**（另有 17 条未验证项，逐条列出） | 脚本输出；§3、§7 |
| `out/pkg/` 里有什么 | 打补丁后的 **program 组件** + 等价 loader JSON + manifest/patches/README/CHECKSUMS；**没有 UPD、没有签名、没有 CRC 更新** | §4 |
| 真刷还缺什么 | ① UPD 被签消息格式（U4）② MC282 容器重建（5 轮 AES-CBC/slot + 目录/CRC）③ GX9 RAM 公钥写入通道 ④ 真正的 NOVA payload ⑤ 恢复方案 ⑥ 真机只读确认 U1/U2/U3 + hook 0.9→0.99 | §6 |

一句话：**配方层和校验层已经闭环；构建层与上机层一步都没做，也不应该由本脚本做。**

---

## 1. recipe 的字段语义（安装器实际怎么读）

### 1.1 `data/targets.json` 顶层与 `firmware[]`

`gx80inst/targets.py:42` 的 `Targets.validate()` 是唯一的 schema 门禁，它检查：

| 字段 | 语义 | validate 检查 | GX9 取值 |
|---|---|---|---|
| `format` | 数据格式版本 | 必须 `1` | `1` |
| `usb` | 相机 service 模式 VID:PID | 不检查（相机打开时才用） | `04da:2370`（runbook §0） |
| `version_word_addr` | 版本字的 link 地址 | 不检查 | `0x3F60002` |
| `project_key.public_key_le` | 项目 P-256 公钥，128 hex（`x_le\|\|y_le`） | 必须 128 hex | `a5178116…0284d` |
| `known_unsupported` | 已知不支持的版本字 | 不能与 supported 重复 | `[]` |
| `firmware[]` | 每个受支持版本一条 | 版本字不得重复 | 一条 `gx9-v1.5` |

`firmware[]` 内字段：

| 字段 | 语义 / 被谁用 | GX9 情况 |
|---|---|---|
| `id` / `label` | 选择与显示 | `gx9-v1.5` / `1.5` |
| `version_word` | **识别**固件（`Targets.profile()` 按它匹配），不是补丁目标 | `0x0151` [O] |
| `official_package` | 官方包名/哈希/大小/搜索路径；`find_official()` 用 | `GX9__V15.bin`，102,538,240 B，`c08354…` |
| `identity` | 机型校验：`area`、`word_index`、`words`、`manufacturer`、`models` | 字符串 [O]；`area/word_index` [I]/[D] |
| `settings` / `battery` / `areas` | 相机决策与菜单/区域判断 | **GX9 未定位，null/空**（不猜） |
| `blocks` | 1 KiB RAM 块 SHA-256：`key/hook/ldr/version`，用于 `classify_state()` 判 stock/keyed/installed | 已从明文算出，运行时稳定性 U1 |
| `samples` | 运行期不变块的 SHA-256 抽样 | **空**（无 GX9 RAM dump） |
| `loader_status` | loader 状态块地址与 payload 基址 | `0x3E9F100` / `0x00A13000` [O] |
| `test_payload` | loader 自检 payload 与期望值 | **无 GX9 版本** |
| `card_name` | 卡上固件文件名 | `GX9__V15.bin` |
| `header_bump` | **外层 UPD 头**版本字节 +1（不是版本字补丁） | `0x1C/0x2BC: 0x51→0x52` |
| `packages` | 包定义（见 1.2） | `loader6` + `official_source` |
| `routes` / `default_route` / `restore_package` | 安装路线/默认/回滚包 | 已给，但 `loader6` 不可用 |
| `ram_key` | RAM 写入项目公钥的地址（`tool`/`key_addr`/`block`） | `0x4622baa`，工具未移植 |
| `unrestricted` / `calibration_ram` | 只读区域指标 / 设置区 RAM 锚点 | 未验证 / null |

> 校验点：`Targets.validate()` **不检查 recipe 的 kind**（`targets.py:42-81` 只校验包哈希/状态/路由/块/样本）。所以“文件能被读取”与“能构建”是两件事——这正是下面 §5 要分开证明的。

### 1.2 `packages[].recipe` 的两种**可执行** action

stock 安装器的 `recipe_patches()`（`gx80inst/package.py:169-186`）只认两种 kind：

| kind | 参数 | 执行语义（组件内偏移） |
|---|---|---|
| `pubkey` | `component`, `offset` | 在 `offset` 写入 `project_key.public_key_le` 的 **64 B**；不检查现值 |
| `loader_json` | `path`, `component`, `link_base` | 读 loader JSON：`blob` 写到 `blob_addr - link_base`；每个 hook 的 `new` 写到 `addr - link_base`；`old` **构建时不校验** |
| 其他 | — | `raise InstallerError("unknown recipe step …")`，**fail-closed** |

对应的 loader JSON（`repo/installer/project/loader/loader_v6_final.json`）：

| 字段 | 语义 |
|---|---|
| `blob_addr` | stub 的 **link** 地址 |
| `blob` | stub 字节（hex） |
| `hooks[].addr` | 被 hook 指令的 **link** 地址 |
| `hooks[].old` / `new` | 原/新指令字节（`old` 仅记录） |
| `load_addr` / `max_len` | payload 装载地址/上限（loader 自己用，构建器不读） |

GX9 同构值：`blob_addr=0x3E9F000`、`addr=0x0407D030`、`link_base=0x3E80000` → 落到 `program+0x1F000` 与 `program+0x1FD030`。也就是说，**现有引擎用 `loader_json` 就能表达 stub + hook**（`engine_recipe` 已写入目标文件）；缺的不是词汇，是 MC282 容器支持。

### 1.3 stock 构建流水线

```
recipe_patches()                 # 只做字节替换，组件内偏移
  → rebuild.rebuild()            # flags==3 组件解密 → 打补丁 → 写目录 record+0x1C 的新明文 SHA-256
                                 # → 重加密（CBC，只从首个改动块开始，链回原密文）→ 0x40 CRC32
  → bump_header()                # 0x1C / 0x2BC 单字节 +1
  → _sign_in_process()           # 项目私钥 ECDSA P-256，签名写 0x220..0x25F，重算 CRC
  → 写 out
```

依据：`package.py:199-236`、`rebuild.py:73-130`。`verify_package()`（`package.py:48-76`）反向检查 size / sha256 / `UPD\0` + `MC262` / 0x40 CRC32 / 项目公钥签名。

### 1.4 版本字 vs 外层头版本

- `version_word`（`0x0151`）是**固件身份**，决定安装器选哪条 profile；它本身不是“要改的字节”。
- `header_bump` 改的是 **UPD 外层头** `0x1C`/`0x2BC`（GX80 v1.2: `0x20→0x21`，v1.3: `0x30→0x31`；GX9 观测值 `0x51`，约定 +1 到 `0x52`）。相机显示版本仍来自 program，不受影响（GX80 已证）。
- 所以 `version` action 在 GX9 里定义为：**断言 program 0xE0002=0x0151 + 记录外层头 bump**；中间产物只断言、不 bump（bump 属于未来的签名容器构建）。

### 1.5 结论：六类 action 只有 2 类有 stock 执行器

| action | stock 引擎 | GX9 由谁执行 |
|---|---|---|
| `pubkey` | ✅ `recipe_patches` | 两者皆可 |
| `hook` / `stub` | ❌ 但可用 `loader_json` 表达 | `package_gx9.py`；`engine_recipe` 给出等价写法 |
| `version` / `fwid` / `payload` | ❌ 无对应 kind | `package_gx9.py`（断言/ABI 校验） |

因此 `targets_gx9.json` 里同时保留：
- `recipe`：六类 GX9 语义（权威、自描述）；
- `engine_recipe`：stock 引擎今天就能跑的 `pubkey + loader_json` 两步（供未来扩展/对照）。

---

## 2. 六类 action → GX9 具体改动

地址换算（`reports/gx9-target-fields.md §1`）：**文件偏移 = link − `0x03E80000`**；服务地址 = `0x80000000 + link`。

| kind | 目标（file / link） | 改前 → 改后 | 证据 | verified |
|---|---|---|---|---|
| `pubkey` | `0x7a2baa` / `0x04622baa` | `5457292f…f58f51`（官方 P-256）→ `a5178116…0284d`（项目） | §2.3–2.4：固件自己的描述符 `{0x0472DCFE, 0x40, 0x04622BAA}` 指向该槽；466 B 表与 GX80 逐字节相同 | ✅ |
| `hook` | `0x1fd030` / `0x0407D030` | `ff f7 5d fc`（`bl 0x0407C8EE`）→ `21 f6 e6 ff`（`bl 0x3E9F000`） | `loader-hook.md`：4 条结构证据，置信 ~0.9；编码器复现 GX80 `97f68ef8/97f650f8`；`out/loader_analysis/bl_encode_check.json` | ⚠️ 0.9 |
| `stub` | `0x1f000` / `0x3E9F000` | `FF × 288` → `out/loader_gx9.bin`（288 B） | `loader-stub.md`：57 项 PASS；槽 256 B 哈希 `3d6876a0…` 与 GX80 `blocks.ldr.official` **逐位相同** | ✅ |
| `version` | `0xe0002` / `0x3F60002` | 断言 `0x0151`；外层头 `0x1C/0x2BC: 0x51→0x52`（仅记录） | `gx9-target-fields.md §3.2`：版本块头与 GX80 同构，UPD 构建戳 `0x06220841` 吻合 | ✅（bump ⚠️） |
| `fwid` | 容器 `0x0c`；身份 `0x9c000` | `UPD\0` + `MC282` + 36 条目录；`Panasonic` / `DC-GX9` | `gx9_toc.json`；`gx9-target-fields.md §4.2` | ✅ |
| `payload` | 基址 `0x00A13000` | magic `GXLD`@+0，size@+4，入口 @+8（Thumb +1）；≤1 MiB | `loader-stub.md §1.3`：stub 读 1 MiB、`cmp "GXLD"`、`blx base+9`；池 `+0x8C=0x03E9F100`、`+0x90=0x00A13000`、`+0x94=0x444C5847` | ⚠️ ABI ✅ / 文件缺失 |

### 2.1 三处必须纠正的“出题口径”

1. **机型串的文件偏移是 `0x9c000`，不是 `0x1c000`。**
   `0x03F1C000 − 0x03E80000 = 0x9C000`（program 内）。`0x1c000` 是 **`14_eep_fix.bin` 节内**的同一块（服务地址 `0x81A5C000`）。任务书把 link 与 file 混在了一起；脚本 C26/C27 同时验证两个位置，证明它们是同一段 48 B。
2. **`out/loader_gx9.bin` 是 loader stub，不是 payload。**
   288 B，链接 `0x03E9F000`，写进 `program+0x1F000`。文件里的 `GXLD` 在 `+0x94`，是 stub 用来比较 payload 头的**字面量**（`0x444C5847`），不是 payload 头。真正的 payload 应放在 `0x00A13000`，`+0` 是 `GXLD`、`+8` 是入口代码；本仓库只有 2100 B 的 probe（`reports/payload-build.md`），**不是 NOVA payload**。
3. **`loader_status` 是 `0x3E9F100`，不是 draft 的 `0x3f100`。**
   重汇编 stub 的字面量池 `+0x8C = 0x03E9F100`（`loader-stub.md §1.3`）。`0x3f100` 是 GX80 的值，GX9 若沿用会写错地址。

### 2.2 官方容器是加密的

`fw/GX9__V15.bin` 的 36 节里 **27 节 AES 加密**（5 轮 AES-128-CBC，per-section slot 作 IV；`reports/upd-format.md §6.2`），`out/gx9_dec/03_program.bin` 是解密后的组件。所以：

- 文中所有 `file 0x…` 都是 **program 组件内偏移**，不是 UPD 内偏移；
- 脚本用 `reports/gx9_toc.json` 的 `sha256_plaintext` 把“官方 UPD → 解密组件”绑死（C05–C08）；
- 打补丁只能在明文组件上做，**没有**把组件塞回 UPD —— 那需要重加密、目录 SHA、CRC，属于“真刷前缺什么”的第 2 项。

---

## 3. 校验项清单（35 项，全部 PASS）

运行：`python port/gx9/package_gx9.py --check-only`（只读）或 `--force`（写 `out/pkg/`）。任何一项硬校验失败 → **exit 2，不产出**（已用坏 recipe 实测，见 §3.9）。

### 3.1 配方与证据完整性（C01–C04）

| # | 校验 | 期望 | 结果 |
|---|---|---|---|
| C01 | recipe JSON、`format`、项目公钥长度 | `format=1`，128 hex | PASS |
| C02 | 六类 action 各恰好一次 | pubkey/hook/stub/version/fwid/payload | PASS |
| C03 | 每个 action 与每个目标字段都带非空 `evidence` + 布尔 `verified` | 39 条 `field_evidence` 全合规 | PASS |
| C04 | 安装器 `Targets.load()` 读取 | accepted | PASS |

### 3.2 官方包与组件溯源（C05–C09）

| # | 校验 | 期望 | 结果 |
|---|---|---|---|
| C05 | 官方 UPD 字节 = `gx9_toc.json` | 102,538,240 B / `c08354…` | PASS |
| C06 | UPD 头：`UPD\0` + `MC282` + `0x0151`@0x1C/0x2BC + 36 条目录 | 全部吻合 | PASS |
| C07 | TOC `program` 记录 | index=3, size=0x970000, load=0x80000, plaintext `72f1c9…` | PASS |
| C08 | 解密组件哈希 = TOC 明文哈希 | `72f1c906…` | PASS |
| C09 | 组件长度 | `0x970000` | PASS |

### 3.3 公钥（C10–C13）

| # | 校验 | 期望 | 结果 |
|---|---|---|---|
| C10 | 槽现值 = 记录值 | `5457292f…f58f51` | PASS |
| C11 | 1 KiB 块哈希 | `3a2845f6…` | PASS |
| C12 | 描述符 | `(0x0472DCFE, 0x40, 0x04622BAA)` | PASS |
| C13 | 官方/项目公钥都是 P-256 点 | both on curve | PASS |

### 3.4 hook（C14–C16）

| # | 校验 | 期望 | 结果 |
|---|---|---|---|
| C14 | 站点原字节 + 反汇编 | `fff75dfc` = `bl 0x0407C8EE` | PASS |
| C15 | 新编码 + 编码器复现 GX80 | `21f6e6ff` = `bl 0x3E9F000`；`97f68ef8/97f650f8` | PASS |
| C16 | Thumb BL 可达性 | `-0x1DE034`，±16 MiB 内 | PASS |

### 3.5 stub（C17–C21）

| # | 校验 | 期望 | 结果 |
|---|---|---|---|
| C17 | 槽 288 B 全 `FF` | 是 | PASS |
| C18 | 槽 256 B 哈希 = GX80 `ldr.official` | `3d6876a0…` | PASS |
| C19 | stub 大小/哈希 | 288 B / `aab8795b…` | PASS |
| C20 | `GXLD` ×1、路径 ×1、池常量（`0x0407C8EF`/`0x03E9F100`/`0x00A13000`/`0x444C5847`） | 全部一致 | PASS |
| C21 | 尾部布局 `+0x98..FF=FF`、`+0x100..11F=0` | 是 | PASS |

### 3.6 版本 / fwid / 身份（C22–C27）

| # | 校验 | 期望 | 结果 |
|---|---|---|---|
| C22 | 版本字 | `0x0151` | PASS |
| C23 | 版本 1 KiB 块哈希 | `6bcd98d1…` | PASS |
| C24 | 外层头 `0x51` + bump 记录 +1 | `0x1C/0x2BC` | PASS |
| C25 | fwid 型号 | `MC282` | PASS |
| C26 | `Panasonic` / `DC-GX9` @program 0x9C000 | 48 B 精确匹配 | PASS |
| C27 | eep_fix 0x1C000 同一识别块 | 哈希 + 48 B 都匹配 | PASS |

### 3.7 payload ABI（C28–C30）

| # | 校验 | 期望 | 结果 |
|---|---|---|---|
| C28 | stub 入口约定 | `add.w r1,r6,#9` + `blx r1` | PASS |
| C29 | probe payload：`GXLD`@0、size@+4、+8 是代码 | 2100 B，size 字=2100 | PASS |
| C30 | probe ELF 入口 | `0xA13009` = base+8+1 | PASS |

> 注意：C29/C30 用的是 **probe payload（ABI 自测向量）**，不是 NOVA payload。真正的 payload 仍然缺失（§7）。

### 3.8 组装与守卫（C31–C35）

| # | 校验 | 期望 | 结果 |
|---|---|---|---|
| C31 | 组装后组件哈希/大小 = recipe | `06912bb1…` / 9,895,936 B | PASS |
| C32 | 三个补丁在组件内且不重叠；四个块地址与 `link_base` 自洽 | 是 | PASS |
| C33 | 中间产物不是 UPD | 头 4 B = `74 f0 9f e5`，非 `UPD\0` | PASS |
| C34 | 项目私钥导出公钥 = recipe | 是 | PASS |
| C35 | package 明确 `signed=false` / `flashable=false` / “NOT a UPD” | 是 | PASS |

### 3.9 fail-closed 实测

把 recipe 的 `pubkey.current_hex` 改成 `00`×64 再跑：

```
[FAIL] C10 公钥槽现值与官方记录一致
[FAIL] C13 官方槽与项目公钥都是合法 P-256 点
硬校验失败，未写出任何产物（exit 2）。
exit=2
no output (good)
```

`out/pkg` 不存在、也没有半成品 → 符合“任何一项不匹配就 exit 2，不产出”。

---

## 4. `out/pkg/` 产物说明

`out/pkg/` 是**中间产物目录**，不是安装包。目录里刻意**没有** UPD 容器、签名、CRC；官方 UPD 留在 `fw/`，只把哈希钉进 manifest（避免在交付目录里放一份“能刷的官方固件”被误用）。

| 文件 | 大小 | SHA-256 | 说明 |
|---|---:|---|---|
| `03_program.loader6.patched.bin` | 9,895,936 | `06912bb1e255d93124f06a7d06d2b3f2acacba68a77b95bb2423b9d5747d19f0` | program 组件：公钥 + hook + stub 已写入；**不是 UPD，相机不能直接吃** |
| `loader_gx9.json` | 1,002 | `b5bd900c47e17ee37ce8c725a4a6d63978cf39c232d39ae0249ce248f3668bc3` | 与 `loader_v6_final.json` 同构：`blob_addr=0x3E9F000`、`blob=stub`、`hook 0x0407D030`、`load_addr=0x00A13000`、`max_len=1 MiB` |
| `manifest.json` | 18,074 | `9176f3a92984522f4b324e4b493affe7127507c2501d04b52d69eb16a3893d32` | 35 条校验、17 条未验证、补丁表、源码哈希、下一步；`flashable:false`、`signed:false` |
| `patches.tsv` | 570 | `29cbe577dec56fcca7f45cd942bd3e59fb8f5504628d7d2823b8e6f8a0b6a5a1` | 六类 action 的人类可读表（write/assert/abi） |
| `README-NOT-FLASHABLE.txt` | 1,492 | `9882adafaee39728d77bde5ec3cc5e8aed40b498d4d880ee01c4e5535960f40f` | 大字警告：没有 UPD/签名/CRC，别拷进相机 |
| `CHECKSUMS.txt` | 433 | `fe1ce57c87b325d7b4a1e7fe1b46259f410a56de0f033a690f82e5fdb7395a04` | 本目录其他文件的 sha256 |

复现性：连续两次 `--force` 运行，`manifest.json` 与 `CHECKSUMS.txt` 哈希不变（无时间戳、无随机数）。

`patches.tsv` 内容：

```
kind     mode    offset    link        size  before                       after
pubkey   write   0x7a2baa  0x04622baa  64    5457292f…f58f51              a5178116…0284d
hook     write   0x1fd030  0x0407D030  4     fff75dfc                     21f6e6ff
stub     write   0x1f000   0x3E9F000   288   sha256:c49fd3…               sha256:aab879…
version  assert  0xe0002   0x3F60002   2     0x0151                       0x0151
fwid     assert  0x0c      -           5     MC282                        MC282
payload  abi     -         -           -     GXLD@+0, size@+4, entry@+8   no artifact
```

---

## 5. 安装器实际读这个文件会发生什么

**能读**（`Targets.load` 通过），**不能构建**，且失败点都是 fail-closed。用安装器自己的代码实测：

```text
profile: gx9-v1.5 1.5 0x0151
loader6 verify refused:  InstallerError package 03_program.loader6.patched.bin failed verification:
                         not a GX80 (MC262) update package; outer CRC32 does not match
official_source verify refused: InstallerError package GX9__V15.bin failed verification:
                         not a GX80 (MC262) update package
recipe_patches refused:  InstallerError unknown recipe step 'hook'
records refused:         ValueError Unexpected model or UPD marker
```

**路径注意**：GX9 目标把 `project_key.path` 与 `engine_recipe.path` 写成相对**工作区根**（`repo/installer/project/keys/…`、`out/pkg/loader_gx9.json`）。stock 安装器的默认 `repo_root()` 是 `repo/installer/project`（`paths.py:12`），所以用 GX9 目标时要 `GX80_REPO=<nova-gx9 绝对路径>`；`GX80_TARGETS=…/targets_gx9.json` 指定目标文件本身。这两条只影响包/密钥文件定位，不影响 `Targets.load()`。

解释：

1. `verify_package` 的 `MODEL_CODE = b"MC262"` 写死（`package.py:18`），GX9 是 `MC282` → 拒绝。
2. `recipe_patches` 只认 `pubkey`/`loader_json`（`package.py:169-186`），遇到 `hook` → 拒绝。
3. `rebuild.records` 的 `MODEL = b"MC262"` 写死（`rebuild.py:20`）→ 拒绝。

这三条都不是 bug，是**期望的拒绝**：在签名格式与 MC282 重建没解决前，安装器不应该把 GX9 包当成可构建目标。`targets_gx9.json` 的 `engine_executable:false`、`flashable:false` 已显式标注。

---

## 6. 真正刷机前还缺什么

> 以下每一条都是**阻断级**；本脚本只做到“组装 + 校验”，没有任何一条被绕过。

### 6.1 签名（U4）——最硬的一条

- UPD 的 `0x220..0x25F` 是 64 B ECDSA P-256 签名，但**被签消息的确切编码没有复现**：`reports/gx9-target-fields.md §2.5` 记录了对 GX80 官方包 100+ 种区间/编码组合的验证，**全部不通过**。
- 项目私钥 `d` 在本地、能导出公钥（C34），但 `gx80_sign.extent()` 对 GX9 只是“猜测的 extent”；没有正确的被签消息，签出来的包一定过不了相机验签。
- 出路：找 Panasonic UPD 签名文档/更多样本；或在模拟器里把验签函数跑通、反推 extent；或走 `0x03F1801A` 验签旁路（公开研究、本仓库未验证，U5）。

### 6.2 MC282 容器重建

- stock `rebuild.py` 用 **GX80 的 AES-5 key**（`83fb5e…`，16 B）与 GX80 的码流；GX9 是 **5 轮 AES-128-CBC、per-section slot 作 IV**（`reports/upd-format.md §6.2`，35/35 节已验证）。
- GX9 的 16 B key 在本地 `secrets/gx9_key.hex`，指纹 `527bb069…31ac9b` 与公开指纹一致 → **重加密在材料上可行**，但还没有 GX9 的 encrypt + `record+0x1C` 明文 SHA-256 + `0x40` CRC32 + header bump 的实现。`fw/decrypt_upd.py` 只有解密方向。
- 需要：给 `gx80inst.rebuild` 加 MC282 分支（或独立 `gx9_build.py`），并用“官方包解→重加密→逐字节相同”做自测（GX80 的 bit-identical 自测是这个模式的先例）。

### 6.3 GX9 RAM 公钥写入通道

- GX80 的路线是：先把项目公钥写进**运行中的 RAM**（`ram_key.key_addr`），让相机用项目公钥验第一个包；包里的 `program` 再持久化公钥。
- GX9 的对应地址是 `0x4622baa`（C12），但 `ram_key.tool=builtin` 的写入实现是 GX80 专用；GX9 的 USB service 通道（`04da:2370`、WinUSB、opcode `0x5c/0x38/0x9b`）只有**只读**证据（`reports/gx9-key-runbook.md`），**没有写入验证**。
- 需要：GX9 的 RAM 写原语 + 写入后读回校验 + 失败恢复；在真机上先用只读/可逆步骤验证。

### 6.4 真正的 NOVA payload

- 目前只有 2100 B 的 **probe payload**（`port/gx9/probe_payload/out/probe_payload.bin`），它证明 ABI（`GXLD`、size、入口 `0xA13009`），**不是 NOVA**。
- `reports/FINAL-REPORT.md §3`：完整 NOVA 还卡在 **19 个映射 + 992 处字面量**；`build-tree.sh` 的 fail-closed 会拒绝出二进制。
- 需要：补齐映射 → 按 `nova_payload_gx9.ld` 链接到 `0x00A13000`，`+0=GXLD`、`+8=入口`、≤1 MiB，然后用 C29/C30 同款检查验收。

### 6.5 恢复方案

- `reports/FINAL-REPORT.md §4C`：**GX9 没有公开的变砖恢复方案**。
- 官方 UPD 理论上可重刷，但仍受①签名/验签②service 通道③相机是否还肯进 update 模式限制；`official_source` 只是官方文件，不是经过演练的恢复包。
- 需要：设置区/校准区备份（`calibration_ram` 目前 null）、service 模式进入/退出演练、失败后“拔电池→官方 UPD 重刷”路径的实测、以及明确“变砖谁负责”的边界。

### 6.6 真机只读确认（U1/U2/U3 + hook）

| # | 未决 | 关法 |
|---|---|---|
| U1 | `0x4622800` 块运行期是否与明文一致 | 真机读 1 KiB，与 `3a2845…` 比 |
| U2 | `0x3E9F100` 是否可写/未被 loader 占用 | 跑一次 loader 后 dump `0x3E9F000..0x3E9F200` |
| U3 | `identity.area=0x20`、`word_index=0xE000` 还是 `0x1E000` | 真机 area 0x20 块读，看哪个偏移出 `Panasonic` |
| hook | 0.9 → 0.99 | 模拟器在 `0x0407D030` 下断点，确认时机与 `r0..r6` 参数 |

### 6.7 安装器相机档案（非包配方，但 `check` 需要）

`settings`、`battery`、`areas`、`samples`、`test_payload` 在 GX9 上**没有定位**，本文件把它们置空/置 null 并标 `verified:false`。后果：安装器对真 GX9 的 `check` 会安全拒绝（例如 `area_info()` 返回 None → “region code not named”），而不是读错地址。要真正支持 GX9，还需要一次 GX9 的区域表/电池/设置区普查 + 至少一份 RAM dump（用来填 `samples` 与验证块哈希）。

---

## 7. 未验证项清单（17 条，与 manifest 一致）

| # | id | 项 | 为什么未验证 |
|---|---|---|---|
| 1 | `action:hook` | hook 站点选择 | 字节/编码 [O]/[D]，但调用点置信 0.9，未在 GX9 执行 |
| 2 | `action:version.bump` | 外层头 `0x51→0x52` | 旧字节 [O]；+1 是从 GX80 约定推导，未在 GX9 验证 |
| 3 | `action:payload` | payload ABI/文件 | ABI [O]；真正 payload 缺失 |
| 4 | `field:identity.area` | `area=0x20` | [I]，服务协议坐标假定 |
| 5 | `field:identity.word_index` | `0xE000` | [D]，与 `0x1E000` 二选一未定（U3） |
| 6 | `field:header_bump` | bump 约定 | 同 #2 |
| 7 | `field:settings` | 设置区地址 | GX9 未定位，全部 null |
| 8 | `field:battery` | 电池码地址 | 未定位；语义借自 GX80 |
| 9 | `field:areas` | 区域/机型表 | GX9 未普查；空表 → 安全拒绝 |
| 10 | `field:samples` | 运行期样本块 | 无 GX9 RAM dump |
| 11 | `field:test_payload` | loader 自检 | 无 GX9 版本 |
| 12 | `field:unrestricted` | init_state/PAL latch | 借自 GX80 |
| 13 | `field:calibration_ram` | 设置区 RAM 锚点 | GX9 拆分 eep_adj/eep_fix，未定 |
| 14 | `payload:artifact` | 真正的 NOVA payload | 只有 probe（2100 B） |
| 15 | `signing` | UPD ECDSA 签名 | 被签消息格式未复现（U4） |
| 16 | `engine-mc282` | MC282 容器重建 | stock `rebuild.py` 写死 MC262 + GX80 AES-5 |
| 17 | `recovery` | 变砖恢复 | GX9 无公开/验证过的恢复路径 |

---

## 8. 复现、证据索引与文件边界

### 8.1 复现命令

```bash
cd nova-gx9

# 只校验，不写任何东西
python port/gx9/package_gx9.py --check-only

# 校验 + 写 out/pkg（已存在时需 --force）
python port/gx9/package_gx9.py --force
```

脚本只读：`fw/GX9__V15.bin`、`out/gx9_dec/03_program.bin`、`out/gx9_dec/14_eep_fix.bin`、`out/loader_gx9.bin`、`reports/gx9_toc.json`、`port/gx9/targets_gx9.json`、`repo/installer/project/keys/gx80_custom_p256.json`、`port/gx9/probe_payload/out/probe_payload.{bin,elf}`。只写：`out/pkg/**`。不改 `repo/`，不碰相机/卡。

### 8.2 证据文件

| 内容 | 文件 |
|---|---|
| 链接基址、公钥、版本字、身份、loader 字段 | `reports/gx9-target-fields.md` |
| hook 站点、stub 槽、可达性 | `reports/loader-hook.md` |
| 288 B stub 全貌、57 项检查 | `reports/loader-stub.md` |
| UPD 容器/加密/目录/CRC/签名 | `reports/upd-format.md` |
| 官方包 sha/size/36 节目录/每节明文哈希 | `reports/gx9_toc.json` |
| probe payload 2100 B / 入口 0xA13009 | `reports/payload-build.md` |
| GX9 key/Service USB/恢复现状 | `reports/gx9-key-runbook.md`、`reports/FINAL-REPORT.md §4` |
| 安装器 recipe 语义 | `repo/installer/gx80inst/package.py:169-186`、`repo/installer/gx80inst/targets.py:42-81`、`repo/installer/gx80inst/rebuild.py:19-130`、`repo/installer/project/loader/loader_v6_final.json` |

### 8.3 写文件边界

本次只写：

- `port/gx9/targets_gx9.json`
- `port/gx9/package_gx9.py`
- `out/pkg/**`（6 个文件，见 §4）
- `reports/installer-package.md`（本文件）

未改 `repo/`、`fw/`、`out/gx9_dec/`、`out/loader_gx9.bin`、`port/gx9/` 下其他文件。

---

## 9. 最后再强调一次

**`out/pkg/` 不是可刷包。** 它没有 UPD 容器、没有 ECDSA 签名、没有 CRC/目录更新；`03_program.loader6.patched.bin` 是解密组件，相机不认。真要上机，先按 §6 的阻断项逐条关闭，并在真机上用只读步骤确认 U1/U2/U3 与 hook，再谈写。

本脚本的设计目标就是：**证据不全 → fail-closed；能组装 → 也只产出到“待签名”为止。**
