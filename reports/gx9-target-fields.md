# GX9「安装目标字段」侦察报告

> 2026-12-05 · 侦察员 target-scout · 项目 NOVA-GX9
> 输入：`out/gx80_dec/03_program.bin`（GX80 **V1.3**，链接基址 `0x20000`）、`out/gx9_dec/03_program.bin`（GX9 **V1.5**，链接基址 **`0x03E80000`**）、`out/gx9_dec/` 其余 35 节、`reports/gx9_toc.json`、`out/gx9_memplan.json`、`repo/installer/data/targets.json`。
> 只读：除本文件外没有改动任何文件。所有二进制用 `mmap` 读。
> 标注：`[O]` 直接观测（可逐字节复核）；`[D]` 由观测机械推导；`[I]` 推断，施工前必须验证。

---

## 0. 一页纸结论

| targets.json 字段 | GX9 V1.5 建议值 | 证据等级 | 依据（详见章节） |
|---|---|---|---|
| `blocks.key.addr` | **`0x4622800`** | [O] | 含密钥的 1 KiB 对齐块；§2.4 |
| `blocks.key.len` | `1024` | [O] | 与 GX80 同 |
| `blocks.key.official` | **`3a2845f62a7b0afeaba2bdac8d5ece1902f296b4219b193004c3dbcc398ff6cc`** | [O] | `sha256(program[0x7a2800:0x7a2c00])` |
| `ram_key.key_addr` | **`0x4622baa`** | [O] | 64 B 槽位，固件自己的指针表就指向它；§2.3 |
| `packages[].recipe` `pubkey` | **`program + 0x7a2baa`** | [O] | 文件偏移；§2.4 |
| `version_word` | **`0x0151`** | [O] | §3 |
| `version_word_addr` | **`0x3F60002`** | [D] | file `0xe0002`；§3 |
| `identity.area` | `0x20` | [I] | 服务协议坐标假定不变 |
| `identity.word_index` | **`0xE000`** | [D] | 识别块在 area 内偏移 `0x1C000`；§4 |
| `identity.words` | `24` | [O] | 48 B 块 = 32 B 厂商 + 16 B 机型 |
| `identity.manufacturer` | `Panasonic` | [O] | §4 |
| `identity.models` | **`["DC-GX9"]`**（JP 见 `DC-GX7MK3`） | [D] | 固件识别串是 `DC-GX9`；§4 |
| `loader_status.addr` | `0x3f100`（可沿用，风险 [I]） | [I] | 无证据表明 GX9 loader 用它；§5 |
| `loader_status.payload_addr` | **`0x00A13000`** | [D] | `out/gx9_memplan.json` layout.payload_base；§5 |

一句话：**信任公钥找到了，而且不是靠"猜结构"——是 GX9 固件自己的 0x40 字节描述符直接指向它**（§2.3）。版本字 `0x0151`、机型串 `DC-GX9` 都拿到了硬证据。loader 的 `payload_addr=0x800000` 必须换，`0x3f100` 可沿用但未证。

---

## 1. 先更正基址：`0x03E80000`，不是 `0x04000000`

**规则**（本报告全部使用）：

```
文件偏移 = 链接地址 − 0x03E80000
链接地址 = 文件偏移 + 0x03E80000
服务地址 = 0x80000000 + 链接地址
```

三条独立证据：

1. **公开地址唯一命中**（lead 提供，本报告复算）[O]：4 个公开 GX9 地址按 `−0x3E80000` 换算后，目标处 8 字节序列在 `03_program.bin` 中**各只出现 1 次**：

   | 链接地址 | 文件偏移 | 命中的前 8 字节 |
   |---|---|---|
   | `0x0409a0a5` | `0x021a0a5` | `e9ff4f81b093460c` |
   | `0x03fef621` | `0x016f621` | `e9ff4f83b09b465f` |
   | `0x04098137` | `0x0218137` | `e9f34f81b007464f` |
   | `0x0402b82a` | `0x01ab82a` | `70b5bab01d461346` |

2. **复位向量自洽** [O]：程序文件 `0x00` 处是 ARM 复位桩 `74 f0 9f e5`（`ldr pc,[pc,#0x74]`），取 `file[0x7c] = 0x04327CB4`。按基址 `0x3E80000`：`0x04327CB4 − 0x3E80000 = 0x4A7CB4`，该处 ARM 反汇编是**合法启动链**：

   ```
   0x04327cb4: b     #0x4327ec8
   0x04327cb8: push  {r4, r5}
   0x04327cbc: vmrs  r0, fpscr
   0x04327cc4: vpush {d16..d31}
   0x04327ccc: bl    #0x4323f8c
   ```
   若按旧报告的 `0x04000000`，同一字面量落到 `0x327CB4`，ARM 反汇编是 `andsle/stmdahs/adcshs` 一类的乱码——复位后 CPU 处于 ARM 态，不可能是那里 [O]。

3. **固件自己的数据指针** [O]：§2.3 的描述符里存着 `0x04622baa`，按 `0x3E80000` 正好等于密钥槽的文件偏移 `0x7a2baa`；描述符三字段 `{dst, 0x40, src}` 与 GX80 完全同构。

> 附带影响：`reports/gx9-mapping-status.md` §2 的"链接基址 `0x04000000`"应更正为 `0x03E80000`；该报告举的"`0x327cb4` 是合法 Thumb 代码"是把 ARM 入口当 Thumb 反汇编造成的误判。

---

## 2. 任务 1：信任公钥——**找到，文件偏移 `0x7a2baa`**

### 2.1 GX80 侧先标定（证明方法本身没跑偏）

GX80 明文是 **V1.3**，`targets.json` v1.3 的 `ram_key.key_addr = 0x65b9d2`（v1.2 才是题目表里的 `0x65b8d2`；v1.2/v1.3 的槽位相差 `0x100`，但 `blocks.key.addr = 0x65b800` 两版相同）。

- 文件偏移 = `0x65b9d2 − 0x20000 = 0x63b9d2`。
- 该处 64 字节（`5db52a82…14134e5`）是一个 **P-256 公钥点**，坐标按 `x_le || y_le` 解读时满足 `y² ≡ x³ − 3x + b (mod p)` [O]。
  （这个编码不是猜的：`targets.json` 的 `project_key.public_key_le` = `a5178116…0284d` 用同一编码同样落在 P-256 上 [O]。）
- 1 KiB 块 `0x65b800..0x65bc00` 的 SHA-256 = `2399a1544122e6b6a74559289e4213d6fe8ddd156de6ed8acf1320681eaed37d`，与 `targets.json` v1.3 `blocks.key.official` **逐位相同** [O] ——说明"块地址 + 文件偏移 + 哈希"这套算法在本报告里是正确的。
- 该 1 KiB 块内、密钥前面是一张 **466 字节的表**（`0x63b800..0x63b9d2`），密钥紧跟其后，密钥前 2 字节是 `f3 30`；密钥后是 12 个 0，再往后是指针表，最后是一个三字段描述符：
  - `file 0x63ba64` → `{0x0075AFD0, 0x00000040, 0x0065B9D2}` [O]
  - **第三个字段 = 密钥的链接地址**。

### 2.2 直接用 GX80 的 64 字节去 GX9 全文搜索：**0 命中**

对 `out/gx9_dec/` 全部 35 个非空节（含 loader1-3、program、postboot1-5、osd* 等，共约 100 MB）用 `mmap.find` 搜：

| 搜索模式 | 命中 |
|---|---|
| 完整 64 B（原样） | **0** |
| 前 32 B / 后 32 B | 0 / 0 |
| 4 字节字反序、整段反序、x/y 互换、BE/LE 四种组合 | 0 |
| `04`/`00` 前缀的 65 B、33 B 压缩点（`02`/`03`+x） | 0 |
| 项目公钥 `a5178116…`（对照组，本不该出现） | **0（符合预期）** |

结论：**GX9 用的不是 GX80 那把签名公钥**——同一机型世代换了密钥。这不是搜索失败（对照组同样 0 命中，说明搜索本身工作正常）。

### 2.3 结构定位：GX9 固件自己把密钥指出来了

既然密钥不同，就找"同一张表、同一个槽位"：

1. **466 字节表逐字节相同** [O]：GX80 `file 0x63b800..0x63b9d2` 与 GX9 `file 0x7a29d8..0x7a2baa` **466/466 字节完全一致**；表前 1024 字节也 **1024/1024 完全一致**。即两代固件在这块数据上同源，槽位位置也相同：
   ```
   GX80: 表起点 0x63b800 (link 0x65b800)，密钥在 +0x1D2
   GX9 : 表起点 0x7a29d8 (link 0x46229d8)，密钥在 +0x1D2
   ```
2. **槽位内容是合法 P-256 点** [O]：GX9 `file 0x7a2baa` 的 64 字节
   `5457292f06fd79bfe31382149189bfda91c46a6835f603280c632239657e051eac5ad377c683d244717cc7b6d34fca347d9c981a2d14e29db85c667020f58f51`
   按 `x_le || y_le` 解读**落在 P-256 上**；它前面也是 `f3 30`，后面也是"补零 + 指针表"的同样布局。
3. **GX9 的描述符直接指向它** [O]（决定性）：
   ```
   GX80  file 0x63ba64: {0x0075AFD0, 0x40, 0x0065B9D2}   ← 第三个字段 = GX80 密钥
   GX9   file 0x7a2c3c: {0x0472DCFE, 0x40, 0x04622BAA}   ← 第三个字段 = GX9 密钥（link）
   0x04622BAA − 0x03E80000 = 0x7A2BAA                    ← 正是上面那个 64 B 槽位
   ```
   两代描述符的字段顺序、`0x40` 长度、后随的 MMIO 地址表都同构；**这不是"长得像"，是同一张表里的同一个字段**。

结论：GX9 V1.5 的信任公钥槽 = **file `0x7a2baa` / link `0x4622baa`** [O]。

### 2.4 GX9 取值（可直接写进 targets.json）

| 项 | 值 | 计算 |
|---|---|---|
| 密钥文件偏移 | `0x7a2baa` | 观测 |
| 密钥链接地址 | `0x4622baa` | `0x7a2baa + 0x3E80000` |
| 密钥服务地址 | `0x84622baa` | `0x80000000 + 0x4622baa` |
| **`blocks.key.addr`** | **`0x4622800`** | 含密钥的 1 KiB 对齐块：`0x7a2baa & ~0x3FF = 0x7a2800`，`+0x3E80000` |
| 密钥在块内偏移 | `0x3AA` | `0x7a2baa − 0x7a2800`（GX80 是 `0x1D2`，安装器的 `off = key_addr − base` 是动态算的，不写死） |
| 块服务地址 | `0x84622800` | `0x80000000 + 0x4622800` |
| **1 KiB SHA-256** | **`3a2845f62a7b0afeaba2bdac8d5ece1902f296b4219b193004c3dbcc398ff6cc`** | `sha256(program[0x7a2800:0x7a2c00])` |
| 打包补丁位置 | `program + 0x7a2baa` | 与 GX80 的 `program + 0x63b9d2` 同义（文件偏移） |

要点：

- **块起点只能取 `0x4622800`**：GX9 的表起点 `0x46229d8` 不是 1 KiB 对齐，安装器的块读必须 1 KiB 对齐，所以只能选"包含表尾+整个密钥"的那个对齐块。该块覆盖 link `0x4622800..0x4622bff`，密钥结束于 `0x4622bea`，完整在内 [O]。
- 写入内容用 `repo/installer/data/keys/gx80_custom_p256.json` 的 `public_key_le`（`a5178116…0284d`，64 B，同样是 `x_le||y_le`）[O]。
- 若安装器同时要"官方"和"custom"两个哈希，官方值即上表；custom 值要等实际打过补丁的明文算（补丁只改 64 B，把该块里 `0x3AA..0x3EA` 换成项目公钥后重算即可，方法确定）。

### 2.5 这一步的风险 / 待验证

1. **没有真机 RAM dump**：块哈希来自明文，未在 GX9 相机上复核（GX80 v1.2 的块哈希曾在真机 dump 上逐位对上，所以"文件里的块 = RAM 里的块"这个前提对 GX80 成立；GX9 属 [D]）。块尾指针表里的值（`0x05431C11`、`0x04B4A7C8` 等）若在运行期被改写，哈希会变；GX80 的同位指针在真机 dump 上是静态的，故倾向静态，但仍需 dump 确认。
2. **槽位偏移是 V1.5 的**：GX80 的槽位在 v1.2→v1.3 之间平移过 `0x100`。GX9 目前只有 V1.5 一份明文，换版本必须重做本节的"表尾+`f3 30`"定位。
3. **签名验证没做成**：我尝试用 GX80 的公钥验证 `fw/gx80_GX80_V13.bin` 在 `0x220` 的 64 B ECDSA 签名（P-256 验证器已自测通过），对 `d[0x260:]`、`d[0x2A0:]`、`d[0x1000:]`、"去掉签名区再 hash"等 100+ 种消息/编码组合**全部不通过**——说明 UPD 签名的被签消息不是这些简单区间（可能签的是解密后内容或另一种封装）。因此**本节的结论不依赖签名验证**，靠的是 §2.3 的指针表证据。这条留作后续（见 §8）。

---

## 3. 任务 2：版本字 = `0x0151`，链接地址 `0x3F60002`

### 3.1 GX80 对照（V1.3 明文）

`file 0x80002`（link `0xa0002`）= **`0x0130`** [O]，与 `targets.json` v1.3 `version_word=0x0130`、`version_word_addr=0xa0002` 对得上。块头 32 字节：

```
GX80 file 0x80000: 30 01 30 01 09 09 47 10 8c 13 28 01 47 10 09 09 00 08 00 00 ...
                   ^ver  ^ver  ^MMDD ^HHMM ^0x138c ^?   ^HHMM ^MMDD ^0x0800
```
UPD 头 `+0x24` 的构建戳是 `0x09091047`（09-09 10:47），与 `0x0909`/`0x1047` 两个半字吻合 [O]。

### 3.2 GX9 对照

同一相对位置（program 内 `+0x80002`）在 GX9 是**全 0**（`file 0x80000` 起 0x60 字节都是 0）——**版本块搬了位置**，不能直接搬地址。

在 GX9 里按"GX80 块头结构"找：

```
GX9 file 0xe0000: 51 01 51 01 22 06 41 08 8c 13 39 01 41 08 22 06 00 08 00 00 ...
                  ^ver  ^ver  ^MMDD ^HHMM ^0x138c ^?   ^HHMM ^MMDD ^0x0800
```

- `0x0151` 出现两次 [O]；UPD 头 `+0x1C` 也是 `0x0151`（337/337），`+0x24` 构建戳 `0x06220841`（06-22 08:41），与块里的 `0x0622`/`0x0841` 吻合 [O]。
- 字段顺序、`0x138c` 常量、`0x0800` 字段与 GX80 **逐字段同构** [O]。
- 另有第二个副本 `file 0x981e0`（`39 01 51 01 51 01 22 06 41 08 …`，对应 GX80 的 `file 0x34de0`/link `0x54de0`）——它是设置区内的副本，**不是** `targets.json` 用的那个主块 [D]。

### 3.3 取值

| 项 | 值 |
|---|---|
| `version_word` | **`0x0151`** |
| `version_word_addr` | **`0x3F60002`** = `file 0xe0002 + 0x3E80000` |
| 所在块 | `file 0xe0000`，link `0x3F60000`（安装器版本块可按 1 KiB 对齐读 `0x3F60000`） |

> 注意：GX9 里 `0x0151` 单字出现 364 次、`0x0150` 出现 546 次，**不能靠"搜 0x0151"定位**；上表是按"块头结构 + UPD 构建戳"锁定的。

---

## 4. 任务 3：机型识别串

### 4.1 先弄清 GX80 的 `identity` 到底读什么

安装器 `repo/installer/gx80inst/camera.py:102-107` 的 `words(area, index, count)` 是服务命令"按 area 逐字读"；`targets.json` 的 `identity` 是 `area=0x20, word_index=0x5ea0, words=24`。

- `0x5ea0` 字 = **`0xBD40` 字节**。
- GX80 的设置区节 `13_eep_adjfix.bin`（49152 B = `0xC000`，load `0x16a0000`）在 `0xBD40` 处正是识别块 [O]：
  ```
  0xBD40: "Panasonic" + 0x00*23
  0xBD60: "DMC-GX80" + 0x00*7   ← 48 B = 24 words 结束
  ```
- 程序明文里同一块在 `file 0x34d40`（link `0x54d40` = 设置区 RAM 基址 `0x49000` + `0xBD40`），且 `program[0x29000:0x35000]` 与 `13_eep_adjfix.bin` **逐字节相同** [O]。这正是 `targets.json` v1.3 `calibration_ram.addr = 0x49000` 的含义。
- 安装器期望的 48 B 布局：厂商 `ljust(32)` + 机型 `ljust(16)`（`camera.py:225`、`targets.py:159 parse_identity`）[O]。

### 4.2 GX9 的识别块

对 `out/gx9_dec/` 全部节搜 ASCII：

- `14_eep_fix.bin`（131072 B = `0x20000`，load `0x1a40000`）在 **`0x1C000`** 处 [O]：
  ```
  0x1C000: "Panasonic" + 0x00*23
  0x1C020: "DC-GX9"   + 0x00*10
  0x1C040: "GX9__"    + 0x00*11   ← 识别块之外的第 3 个字段
  ```
- `program[0x80000:0xA0000]` 与 `14_eep_fix.bin` **逐字节相同** [O] ——即 GX9 的"设置区 RAM 镜像"在 **link `0x3F00000`..`0x3F20000`**，识别块在 **link `0x3F1C000`**。
  （GX80 对应：`program[0x29000:0x35000]` ≡ `13_eep_adjfix.bin`，镜像基址 `0x49000`。）

### 4.3 取值与依据

| 字段 | 建议值 | 依据 |
|---|---|---|
| `area` | `0x20` | 服务协议坐标，同一颗 SoC/同一套设置区；GX9 的"设置区"仍是同一逻辑区 [I] |
| `word_index` | **`0xE000`** | 识别块在设置区镜像内偏移 `0x1C000`；`0x1C000/2 = 0xE000` [D] |
| `words` | `24` | 48 B（32 B 厂商 + 16 B 机型），与 GX80 相同 [O] |
| `manufacturer` | `Panasonic` | 固件串 [O] |
| `models` | **`["DC-GX9"]`** | 固件串是 `DC-GX9`（**不是** `DMC-GX9`）[O] |
| 可能追加 | `DC-GX7MK3`（JP） | 机型名表 `file 0x3daf98`（link `0x41baf98`）有 `GX9\0` 与 `GX7MK3\0` 两项 [O] |

要点与坑：

1. **`DMC-GX9` 在 GX9 明文里 0 命中**；`repo/installer/tests/test_flow.py:251` 里的 `b"DMC-GX9".ljust(16,...)` 是测试 mock，不是固件证据——写 targets 时别抄它。
2. `area=0x20` 是**假定**：GX9 把 GX80 的 `eep_adjfix` 拆成 `eep_adj`(0x1A20000)+`eep_fix`(0x1A40000) 两节。若相机服务端的 area 0x20 覆盖的是 `eep_adj+eep_fix` 两节（0x40000 B），则同一识别块的 `word_index` 应为 `0x1E000`（`0x20000+0x1C000` 字节 ÷2）。**两个候选**：
   - 首选 `word_index=0xE000`（area 0x20 = 设置区 RAM 镜像 `0x3F00000`，与 `eep_fix` 1:1）；
   - 备选 `word_index=0x1E000`（area 0x20 = `eep_adj`+`eep_fix` 拼接）。
   用一次真机"area 0x20 块读"即可判定（读 `0x3F00000` 起 0x20000 或按服务读，看哪个偏移出 `Panasonic`）。
3. 识别块的第三个串 `GX9__` 在 48 B 之外，不影响 `words=24`。

---

## 5. 任务 4：loader 相关

### 5.1 `loader_status.addr = 0x3f100` 能不能沿用？

**没有发现 GX9 侧对 `0x3f000..0x3f1ff` 的真实引用** [O]：

- 对 `loader1/2/3`（总长 `0..0x13000`，见 `gx9_toc.json`）搜 4 字节字面量 `0x0003F000/0x0003F100`：
  - `loader3 file 0x514a` 的 `0x0003F000` 命中经反汇编确认落在 Thumb 指令字节里（`00 f0 03 00`），**不是地址**；
  - `loader2/3` 的 `0x3F020/0x3F362/0x3FC1E` 等命中在 GX80 同位置也有，是同一段常量数据，**不是 GX9 特有引用**。
- `postboot5 file 0x12582` 的 `0x3F100` 命中反汇编为 `add.w r0, r0, #3`，**假阳性**。
- `0x3C000..0x40000` 在段表里没有任何节声明（`memplan.low_ram`），内容也没有指向它的真实指针。

**建议**：`loader_status.addr` 可以继续用 `0x3f100`（NOVA 自己的约定，GX80 同值），但这是 **[I]**：
- 正面：GX9 loader1-3 只声明到 `0x13000`；`0x3c000..0x40000` 无节、无引用。
- 风险：loader 可能把这段当栈/堆/临时区（段表证明不了"不用"）。`memplan` 已把它列为 **U2**；真机 RAM dump（跑一次 loader 后读 `0x3f000..0x3f1c0`，看是否被踩）即可关闭。

### 5.2 `payload_addr = 0x800000` 必须换

- GX9 `program` 占 `0x80000..0x9F0000`（`gx9_toc.json` section 3，size `0x970000`），**`0x800000` 落在 program 中段**，绝不能用 [O]。
- `out/gx9_memplan.json` 的 `layout` [D]：

  | 用途 | 地址 |
  |---|---|
  | 空洞 | `0x009F0000..0x00C40000` |
  | FAR 池 | `0x009F0000..0x00A12D00` |
  | **payload 基址（GXLD 头）** | **`0x00A13000`** |
  | NOVA.BIN | `0x00A1F000` |
  | journal / stub | `0x00B1D800` / `0x00B1EF00` |
  | 硬上界 | `0x00B33000` |

- 题目里说的"候选 `0x9F0000`"其实是**空洞起点/FAR 池起点**，不是 payload 锚点；payload 锚点按 memplan 取 `0x00A13000`，否则 FAR 池和 payload 头会重叠。**建议 `payload_addr = 0x00A13000`** [D]。

### 5.3 另一条更省事的路（lead 提示，供决策）

- `0x03F1801A` 是策略半字（`file 0x9801a`，官方值 **`0x0000`**，位于设置区镜像内偏移 `0x1801A`）[O]：公开研究称把它在 RAM 里置 1 后，改过的 UPD 目录在模拟器里不再走 ECDSA 验签。
- 如果这条在真机成立，**可以完全不改 §2 的 64 B 公钥**，直接绕过验签——比"改 RAM 公钥 + 重签名"少一大步。但这是公开研究的结论、本仓库未验证，按 [I] 处理，建议先用模拟器/真机只读验证再决定。

---

## 6. 任务 5（可选）：开机读 SD 卡文件的可疑路径——**部分命中**

**找到的东西**（全部是 ASCII 明文，`mmap` 搜索）：

| 链接地址 | 文件偏移 | 内容 | 说明 |
|---|---|---|---|
| **`0x03F7C110`** | `0x0fc110` | `a:\%s.upd` | **SD 卡更新文件名模板**，与 lead 给的 `a:\MC282.upd` 完全对应 [O] |
| `0x03F7C11C` | `0x0fc11c` | `a:\%se.upd` | 第二个模板（"e" 变体）[O] |
| `0x04077110` | `0x1f7110` | `MC282` | `%s` 的参数候选 1（旁边是 `o_%d.csv` 等调试串）[O] |
| `0x041B6170` | `0x336170` | `MC282` | `%s` 的参数候选 2 [O] |
| `0x03F7BF94` | `0x0fbf94` | 函数入口 | lead 给的"选择"点；反汇编是 `push {r4,r5,r6,r7,lr}`，真实函数 [O] |
| `0x04014F80` | `0x194f80` | 函数入口 | lead 给的 updater 入口；`push.w {r4..r11,lr}`，真实函数 [O] |
| `0x04055C70` 起 | `0x235c70` | `A:\DCIM\G_DW.TXT` / `HORI.TXT` / `G_UP.TXT` / `SEP_NG.TXT` / `SEP_OK.TXT` | SD 上 `DCIM` 目录文件读写的证据 [O] |
| `0x0419FA60` 起 | `0x39fa60` | `\PRIVATE\PANA_GRP\PAVC\LUMIX\…` | 存储卡私有目录串 [O] |

**没找到的东西（如实写）**：

- 明文里**没有**字面量 `MC282.upd`，也**没有** UTF-16 版本；文件名是 `a:\%s.upd` 用 `%s` 拼出来的 [O]。
- 对 `0x03F7C110`/`0x03F7C11C` 的 32 位指针直接搜索 **0 命中**；字符串紧邻处只找到一个指针 `0x03F7BF5D`（`file 0xfc128`）。说明调用方不是"`ldr rX,=字符串`"的简单形式（可能经基址+偏移的表，或字符串表被整体寻址）[O]。
- 没有 `GX80LDR.BIN` 之类名称；没有 zlib/文件系统挂载调用的明文符号。
- `A:\%s.upd` 这条路径比 hook 省事：**开机 updater 自己会去卡根目录找 `<机型>.upd`**，只要我们能把文件放上去并让它通过目录/版本检查。但它同样要过 §2/§5.3 的验签，所以顺序上仍建议先解决验签。

---

## 7. 复算方法（可逐条重跑）

```python
import mmap, hashlib, struct
B = 0x03E80000          # GX9 链接基址
f = open('out/gx9_dec/03_program.bin','rb'); m = mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ)

# 密钥
key_off = 0x7a2baa
assert m[key_off-2:key_off] == b'\xf3\x30'
key = m[key_off:key_off+64]
P256 = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
b    = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
x = int.from_bytes(key[:32],'little'); y = int.from_bytes(key[32:],'little')
assert (y*y - (x*x*x - 3*x + b)) % P256 == 0        # P-256 点

# 1 KiB 块
blk_off = key_off & ~0x3FF                          # 0x7a2800
print(hex(B+blk_off), hashlib.sha256(m[blk_off:blk_off+1024]).hexdigest())

# 版本字
print(hex(struct.unpack('<H', m[0xe0002:0xe0004])[0]))   # 0x0151

# 识别块
print(m[0x9c000:0x9c030])                            # Panasonic / DC-GX9
```

对照口径：GX80 用 `B=0x20000`，密钥 `0x63b9d2`，块 `0x63b800`，块哈希应为 `2399a154…`（与 targets v1.3 相同）——**这条必须先对上**，否则后面的换算不算数。

---

## 8. 未解问题 / 风险清单（给 lead 的决策输入）

| # | 问题 | 影响 | 怎么关 |
|---|---|---|---|
| U1 | GX9 块 `0x4622800` 的运行时字节是否与明文一致（块尾指针是否被改写） | 块哈希/回滚判定 | 真机 RAM dump 读 `0x84622800` 1 KiB，与明文比 |
| U2 | GX9 loader 是否使用 `0x3c000..0x40000`（尤其 `0x3f000`） | `loader_status.addr` 能否沿用 | 跑一次 loader 后 dump 该区；或仿真单步 |
| U3 | `identity.area` 是否仍为 `0x20`、`word_index` 是 `0xE000` 还是 `0x1E000` | 装机前机型校验可能误判 | 真机按 area 0x20 读一块，看哪个偏移出 `Panasonic` |
| U4 | UPD 的 ECDSA 被签消息格式未复现（GX80 也验不过） | 无法用签名反向证明公钥 | 找 Panasonic UPD 签名文档/更多样本；或直接用 §5.3 的旁路 |
| U5 | `0x03F1801A` 置 1 绕过验签只在公开研究的模拟器里成立 | 可能省掉改公钥一步 | 模拟器复现 + 真机只读验证 |
| U6 | `payload_addr` 取 `0xA13000` 依赖 memplan 的 TOC 假设（section size = loaded size） | payload 可能压到 program | 用明文 program 实际长度 `0x970000` 复核：`0x80000+0x970000=0x9F0000`，与空洞起点严格相邻，无重叠 [O] |

---

## 附：本次用到的关键偏移速查

| 含义 | 文件偏移 | 链接地址 | 服务地址 |
|---|---|---|---|
| GX9 密钥 64 B | `0x7a2baa` | `0x4622baa` | `0x84622baa` |
| GX9 密钥 1 KiB 块 | `0x7a2800` | `0x4622800` | `0x84622800` |
| GX9 表起点（466 B） | `0x7a29d8` | `0x46229d8` | `0x846229d8` |
| GX9 密钥描述符 | `0x7a2c3c` | `0x4622c3c` | `0x84622c3c` |
| GX9 版本字 | `0xe0002` | `0x3F60002` | `0x83F60002` |
| GX9 识别块（程序镜像） | `0x9c000` | `0x3F1C000` | `0x83F1C000` |
| GX9 识别块（eep_fix） | `0x1c000` | — | `0x81A5C000` |
| GX9 设置区镜像 | `0x80000` | `0x3F00000` | `0x83F00000` |
| GX9 验签旁路半字 | `0x9801a` | `0x3F1801A` | `0x83F1801A` |
| GX9 SD 更新名模板 | `0xfc110` | `0x3F7C110` | `0x83F7C110` |
| GX80 密钥（V1.3） | `0x63b9d2` | `0x65b9d2` | `0x8065b9d2` |

> `服务地址 = 0x80000000 + 链接地址`；这与 `targets.json` 的注释一致（"service address = 0x80000000 + linked"）。
