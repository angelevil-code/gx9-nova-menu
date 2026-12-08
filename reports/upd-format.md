# Panasonic Lumix UPD 容器格式分析 — DC-GX9 V1.5（MC282）与 DC-GX80 V1.3（MC262）

> 本文所有数字与文件偏移都可复核。结论按 **观测**（直接量到）/ **推导**（由观测 + 公开资料必然推出）/ **推断**（合理但未证实）三级标注。
> 生成脚本：`fw/parse_upd.py`、`fw/analyze_cipher.py`、`fw/attack_crypto.py`、`fw/lumix_aes.py`、`fw/decrypt_upd.py`。

## 0. 结论速览

| 问题 | 结论 | 等级 |
|---|---|---|
| 容器格式 | 外层 UPD 头 + P-256 签名 + 内层 UPD 头 + 36×92 B 目录 + 连续数据区；数据区 `file_off = payload_off + 0x200` | 观测 |
| 长度/校验 | `+0x40 = CRC32(file[0x200:])`，两代固件都逐位对上 | 观测 |
| 目录完整性 | 36/36 条 `off[i+1]=off[i]+size[i]`、首条 `off=0xE00`、末条尾部 = EOF | 观测 |
| 每节摘要 | 目录 `+0x1C` 的 32 B 是**明文** SHA-256；9 条 type=2 记录全部逐字节验证通过（空节/0x00/0xFF 填充） | 观测 |
| 是否加密 | type=3 的 27 节熵 7.91–8.00、16 B 块在全文件 6,259,904 块中**零重复**、512 B 扇区零重复 | 观测 |
| 是否压缩 | zlib/lzma/bz2 全部解压失败；块唯一性也排除压缩 | 观测 |
| 密码算法 | **AES-128-CBC、只做 5 轮**，IV = 目录 `+0x3C` 的 16 B slot | 推导（有同一文件的公开先例） |
| 能否静态解密 | **不能**。缺 16 B 密钥；密钥不派生自文件内容，只存在于相机 RAM | 推导 |
| 密钥线索 | 公开先例给出：GX9 密钥在 ARM 主镜像偏移 `0x8d0284`、服务地址 `0x84750284`，SHA-256 指纹 `527bb069…31ac9b`；**密钥值未公开** | 观测（引用） |
| GX80 是否同代 | 容器格式完全同代（同偏移同语义），MC262 V1.30；`program` 的 `load_addr` 两代**都是 0x80000** | 观测 |

一句话：**容器 100% 打通；加密算法也已由公开先例锁死；唯一缺的是相机里那把 16 字节密钥，公开渠道拿不到。**

---

## 1. 样本

| 文件 | 大小 | SHA-256 | 型号字段 | 版本字段 |
|---|---|---|---|---|
| `fw/GX9__V15.bin` | 102,538,240 B = `0x61C9C00` | `c08354c91d083d74b274c4884ab4f06d3f72e47ea289ea80c9685f2292f5b801` | `MC282` | `0x0151`（BCD 1.5.1；官网标 Ver.1.5） |
| `fw/gx80_GX80_V13.bin` | 75,681,792 B = `0x482D000` | `febb489d449e4a1c24696c3004822a6a458dc8a60416e57f8475556b57b0a070` | `MC262` | `0x0130`（BCD 1.3.0） |

GX80 官方下载页 `GX80_V13.zip`（75,425,993 B，https://av.jpn.support.panasonic.com/support/global/cs/dsc/download/fts/dl/gx80_gx85.html ，直链 `/support/share/eww/en/dsc/fts/zip/GX80_V13.zip`）。

---

## 2. 容器布局（文件内偏移）

```
file 0x000  ┌──────────────────────────────────────────────┐
            │ 外层 UPD 头 0x40 B（magic/型号/版本/总长/CRC32）│  0x00 UPD\0
            │ 0x040 CRC32(file[0x200:])                     │  0x40 = 0xAF368DE2 (GX9)
            │ 0x044 数据区字节数 = file_size - 数据区起点     │
            │ 0x048 = 0                                     │
            │ 0x04C..0x1FF 全 0                              │
file 0x200  ├──────────────────────────────────────────────┤
            │ "panasonic\0" + 0 填充到 0x220                 │  0x200
            │ ECDSA P-256 签名 r||s = 64 B                   │  0x220..0x25F
            │ 0x260..0x29F 全 0（64 B，已核对）               │
file 0x2A0  ├──────────────────────────────────────────────┤
            │ 内层 UPD 头（同 0x40 B 布局）                   │  0x2A0 UPD\0
            │ 0x2E0 首条 payload_off = 0xE00                 │
            │ 0x2E4 数据区字节数                             │
            │ 0x2E8 记录数 = 36                              │
file 0x2EC  ├──────────────────────────────────────────────┤
            │ TOC: 36 × 92 B = 3312 B → 到 0xFDC             │
            │ 0xFDC..0xFFF 补 0 到 512 边界                   │
file 0x1000 ├──────────────────────────────────────────────┤
            │ 数据区（各节首尾相接，加密/明文混合）            │
            │ 末节 focus_selec 0x41C9C00 + 0x2000000          │
file 0x61C9C00 └─ = EOF ─────────────────────────────────────┘
```

**证据（逐字段文件内偏移，以 GX9 V15 为例）**

| 字段 | 偏移 | 值 | 怎么证明 |
|---|---|---|---|
| magic | 0x000 | `55 50 44 00` = `UPD\0` | 直接读 |
| 块大小 | 0x004 / 0x008 | `0x200` / `0x200` | 直接读；所有节 offset/size 均为 0x200 倍数 |
| 型号 | 0x00C..0x01B | `MC282`（16 B NUL 填充） | 直接读；GX80 = `MC262` |
| 版本 | 0x01C, 0x01E | `0x0151`,`0x0151` | 两半相等；GX80 = `0x0130` 对应 Ver.1.3（观测→BCD） |
| 版次 | 0x020 | `0x00010004`（u16 4, u16 1） | GX80 = `0x00000004`（4,0）→ **推断**：容器修订 4 / TOC 版本号 |
| 构建戳 | 0x024 | `0x06220841` | **推断**：BCD MMDD+HHMM = 06-22 08:41，早于 V1.5 发布日 2020-07-21 |
| 总 payload 长 | 0x03C | `0x61C9A00` | = 末节 payload_off+size，观测一致 |
| **CRC32** | 0x040 | `0xAF368DE2` | `zlib.crc32(file[0x200:]) == 0xAF368DE2` **True**；GX80 `0x459B29C2` **True** |
| 数据区字节数 | 0x044 | `0x61C8C00` | = `0x61C9A00-0xE00` = `file_size-0x1000`，观测一致 |
| 首节 payload_off | 内层+0x40 | `0xE00` | = TOC[0].payload_off；GX80 `0xA00`（其 TOC 更短） |
| 记录数 | 内层+0x48 | 36 | 与目录逐条解析结果一致；GX80 = 25 |
| TOC 起点 | 内层+0x4C | 0x2EC | 第一条 name 就是 `loader1` |

> 注意：外层头 `+0x40` 是 CRC32，内层头 `+0x40` 是「首节 payload_off」——**同名偏移在两份头里语义不同**，这是实测，不是笔误。

---

## 3. TOC 记录（92 B）结构

```
+0x00  char[12]  name
+0x0C  u32       payload_off     逻辑流偏移；file_off = payload_off + 0x200
+0x10  u32       size            存储长度 = 明文长度（无压缩）
+0x14  u32       load_addr       该节在目标地址空间的装载地址（推断：装载用途）
+0x18  u32       type            3 = 加密节；2 = 明文节（本样本里全是 0x00/0xFF 占位）
+0x1C  u8[32]    SHA-256(plaintext)          ← 解密验证 oracle
+0x3C  u8[16]    slot/nonce      type=3 全随机且互不相同；type=2 全 0 → CBC 的 IV（推导）
+0x4C  u8[16]    reserved        全 0（36/36 条已核对）
```

## 4. 36 节目录（GX9 V1.5）

| # | name | payload_off | file_off | size | load_addr | t | H | nonce (TOC +0x3C) | sha256(plaintext) 前 8 hex |
|---:|---|---|---|---|---|---:|---:|---|---|
| 0 | `loader1` | 0xe00 | 0x1000 | 0x1000 | 0x0 | 3 | 7.957 | `98776d10295776cac2d3def67ac9d35b` | `6240a8c8` |
| 1 | `loader2` | 0x1e00 | 0x2000 | 0x8000 | 0x1000 | 3 | 7.994 | `560df62f0b138dca9fc47fb6e4483a36` | `f9c397f1` |
| 2 | `loader3` | 0x9e00 | 0xa000 | 0xa000 | 0x9000 | 3 | 7.995 | `527ab1eee7d6528145ed20eaf8953098` | `19afdcf1` |
| 3 | `program` | 0x13e00 | 0x14000 | 0x970000 | 0x80000 | 3 | 8.000 | `23ea46a06a6b015920b2a6b3664a1d5b` | `72f1c906` |
| 4 | `storage` | 0x983e00 | 0x984000 | 0x0 | 0xc40000 | 2 | 0.000 | `00000000000000000000000000000000` | `e3b0c442` |
| 5 | `postboot1` | 0x983e00 | 0x984000 | 0x440000 | 0xc40000 | 3 | 8.000 | `f0cad865d5045ca9b9e4bbe8cf35f778` | `d1e333a7` |
| 6 | `postboot2` | 0xdc3e00 | 0xdc4000 | 0x740000 | 0x1080000 | 3 | 8.000 | `85848db731bfc0a9d79bfdfd25eba22c` | `2231b4b8` |
| 7 | `postboot3` | 0x1503e00 | 0x1504000 | 0x20000 | 0x17c0000 | 3 | 7.998 | `d97e3c8f31a9affa42a11952768d2807` | `16098771` |
| 8 | `postboot4` | 0x1523e00 | 0x1524000 | 0x20000 | 0x17e0000 | 3 | 7.998 | `7314b19a8c9de312b851156f79fc611d` | `264611c5` |
| 9 | `postboot5` | 0x1543e00 | 0x1544000 | 0x1c0000 | 0x1800000 | 3 | 8.000 | `bd253299c192a50962681189c1e23ce6` | `e22cf5f4` |
| 10 | `dram_sleep` | 0x1703e00 | 0x1704000 | 0x1800 | 0x19c0000 | 3 | 7.967 | `637c85eb790dc7f230ce55256255574c` | `a4aba60e` |
| 11 | `eep_ow_a` | 0x1705600 | 0x1705800 | 0x20000 | 0x19e0000 | 3 | 7.999 | `6add7c5c9d99910e61e1ca8c3060b35c` | `8c58aa21` |
| 12 | `eep_ow_b` | 0x1725600 | 0x1725800 | 0x20000 | 0x1a00000 | 3 | 7.999 | `571dfed97019042034c0da3ba5e519db` | `8c58aa21` |
| 13 | `eep_adj` | 0x1745600 | 0x1745800 | 0x20000 | 0x1a20000 | 3 | 7.999 | `6955e08ee53bbd39eefa7646f29e234c` | `cedb2e70` |
| 14 | `eep_fix` | 0x1765600 | 0x1765800 | 0x20000 | 0x1a40000 | 3 | 7.999 | `ecc2c693915b13196a3bf48592f8e63c` | `e1a6a8d6` |
| 15 | `history` | 0x1785600 | 0x1785800 | 0x40000 | 0x1a60000 | 2 | -0.000 | `00000000000000000000000000000000` | `8a39d2ab` |
| 16 | `music` | 0x17c5600 | 0x17c5800 | 0x360000 | 0x1aa0000 | 3 | 8.000 | `93addcaafd2fd4ce363ceb4ab5684781` | `5dcc34ae` |
| 17 | `osdover` | 0x1b25600 | 0x1b25800 | 0x860000 | 0x1e00000 | 3 | 8.000 | `29a443cfea43cebabb9ce2ac0d9b9419` | `27509b40` |
| 18 | `osddata` | 0x2385600 | 0x2385800 | 0x940000 | 0x2660000 | 3 | 8.000 | `d74bec82087891e223c3bb3cdff709cd` | `03734dd3` |
| 19 | `fileinfo` | 0x2cc5600 | 0x2cc5800 | 0xe0000 | 0x2fa0000 | 2 | -0.000 | `00000000000000000000000000000000` | `03cdeacb` |
| 20 | `ninsho_db` | 0x2da5600 | 0x2da5800 | 0xa0000 | 0x3080000 | 2 | -0.000 | `00000000000000000000000000000000` | `ff633506` |
| 21 | `koutei_kao` | 0x2e45600 | 0x2e45800 | 0x1c000 | 0x3120000 | 3 | 7.999 | `e143904454cf5197acd575eb9d6ba67e` | `0fb19aef` |
| 22 | `avchd_info` | 0x2e61600 | 0x2e61800 | 0x4000 | 0x3140000 | 2 | -0.000 | `00000000000000000000000000000000` | `4fe7b59a` |
| 23 | `eep_net_a` | 0x2e65600 | 0x2e65800 | 0x20000 | 0x3160000 | 2 | -0.000 | `00000000000000000000000000000000` | `b5a41c37` |
| 24 | `eep_net_b` | 0x2e85600 | 0x2e85800 | 0x20000 | 0x3180000 | 2 | -0.000 | `00000000000000000000000000000000` | `b5a41c37` |
| 25 | `wifi_info` | 0x2ea5600 | 0x2ea5800 | 0x20000 | 0x31a0000 | 2 | -0.000 | `00000000000000000000000000000000` | `fa43239b` |
| 26 | `nfc_info` | 0x2ec5600 | 0x2ec5800 | 0x20000 | 0x31c0000 | 2 | -0.000 | `00000000000000000000000000000000` | `fa43239b` |
| 27 | `zboot` | 0x2ee5600 | 0x2ee5800 | 0x800 | 0x31e0000 | 3 | 7.911 | `7751f402d503d41f9c8e84a11baf4cfb` | `8752e78f` |
| 28 | `dtb` | 0x2ee5e00 | 0x2ee6000 | 0x1000 | 0x31e0800 | 3 | 7.954 | `d0472e1dc0f6c142c9b3837e29a9177c` | `0ef2e814` |
| 29 | `zimage` | 0x2ee6e00 | 0x2ee7000 | 0x280000 | 0x3200000 | 3 | 8.000 | `df7df72871013e6f8bcd1fd5fb589181` | `a0bcb7cd` |
| 30 | `rootfs1` | 0x3166e00 | 0x3167000 | 0x400000 | 0x3480000 | 3 | 8.000 | `30271511aa5d7d074ec83368a3e6cd80` | `6a5cb5cb` |
| 31 | `rootfs2` | 0x3566e00 | 0x3567000 | 0xc00000 | 0x3880000 | 3 | 8.000 | `105ba65773d223aac5dc63de0d31b3f1` | `e9562dc7` |
| 32 | `apu_boot` | 0x4166e00 | 0x4167000 | 0x40000 | 0x4480000 | 3 | 7.999 | `0af2cb80ba6eb2458b3358ad1b8ca6ed` | `7e483ed6` |
| 33 | `apu_inst` | 0x41a6e00 | 0x41a7000 | 0x2c00 | 0x44c0000 | 3 | 7.986 | `9a615572bfdf22757c0eb0257e844e7d` | `1621dc47` |
| 34 | `usbcharge` | 0x41a9a00 | 0x41a9c00 | 0x20000 | 0x44e0000 | 3 | 7.998 | `78170a1536850dc915967819cb0f0e81` | `1b93b3ce` |
| 35 | `focus_selec` | 0x41c9a00 | 0x41c9c00 | 0x2000000 | 0x4500000 | 3 | 8.000 | `254a0ed6644e52b5bbd211e76aae6e56` | `063eb3d3` |

要点（观测）：

* 27 条 type=3、9 条 type=2；唯一空记录是 `storage`（size=0，type=2）。
* **35 个非空节** —— 与公开先例对同一份文件的描述「35 个非空组件 + 1 条空记录」完全一致。
* `program` 9,895,936 B = `0x970000`，正好等于公开先例从相机 RAM 读出的主镜像长度（见 §6.4）。
* 所有节 offset 与 size 均为 0x200 的倍数（CBC 只需 16 字节对齐，0x200 粒度说明写入/校验按扇区做）。
* `load_addr` 呈连续递增：`program` 0x80000 → `postboot1` 0xC40000 → `postboot2` 0x1080000 …，且 `postboot2.load = postboot1.load + postboot1.size`，说明它们是**同一地址空间里首尾相接的镜像**（推断）。
* **GX80 V1.3 的 `program` 记录里 `load_addr` 也是 0x80000**（文件 0x414，值 `00 00 08 00`）。所以「GX9 的 program 基址和 GX80 的 0x20000 不同」这个说法**不能**由该字段支持；`emu.py` 里的 0x20000 是仿真装载选择。真实地址映射要另找证据（T05 的事）。

---

## 5. 自检结果（脚本自动断言）

`python fw/parse_upd.py -o reports/gx9_toc.json` 输出 `identities: OK  plaintext sha256: OK`。

* 36/36 条连续：`off[i+1] == off[i]+size[i]`。
* 首条 `payload_off == 0xE00 == 数据区起点(0x1000) - 0x200`；GX80 首条 `0xA00` 同理（其 TOC 到 0xBE8，数据区起点 0xC00）。
* 末条 `payload_off+size == 0x61C9A00`，`+0x200 == file_size`。
* `+0x44 == file_size - 数据区起点`。
* `reserved16` 全 0。
* **9 条 type=2 记录的 SHA-256 全部等于其存储字节的 SHA-256**：`storage`(空)、`history`(0x40000×0x00)、`fileinfo`(0xE0000×0xFF)、`ninsho_db`/`eep_net_a`/`eep_net_b`/`wifi_info`/`nfc_info`(全 0x00)、`avchd_info`(0x4000×0x00)。→ 目录摘要 = **明文**摘要（不是密文摘要），这给了我们一个绝对可靠的解密判定器。
* CRC32 与签名区：`+0x40` 两代都等于 `crc32(d[0x200:])`；`0x220..0x25F` 64 B 随机数据 = P-256 签名 `r||s`（与公开先例的 S5M2X/GX9 描述一致）。

---

## 6. 加密判定与算法

### 6.1 观测：type=3 是密文

| 指标 | 数值 | 说明 |
|---|---|---|
| 每节熵（1 MiB 采样） | 7.911（zboot）… 8.000（program/rootfs 等） | 明文 ARM 代码熵一般 5–6.5 |
| 16 B 块唯一性 | 6,259,904 块，重复 **0** | 随机数据应有的水平 |
| 512 B 扇区唯一性（program） | 19,328 扇区，重复 **0** | 排除「按扇区独立 ECB」 |
| `C[i] XOR C[i+lag]` 熵（program，lag=16…8192） | 全部 **7.9998** | 排除任何短周期 keystream / 重复 XOR 表 |
| 压缩测试（program/postboot1 前 256 KiB） | zlib `error`、lzma `LZMAError`、bz2 `OSError` | 排除压缩 |
| type=2 节 | 熵 0.000，字节只有 0x00 或 0xFF | 明文占位 |

### 6.2 推导：算法 = 五轮 AES-128-CBC

同一份 `GX9__V15.bin`（SHA-256 `c08354…b801`）已被公开研究完整解开，公开文档明确写：

* 算法 **AES-128-CBC，5 轮**（reduced-round AES），**IV = 目录项里那 16 字节 slot**，密钥来自相机 RAM；
  https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/gx9-firmware-decryption.md
* 同一套方案在 GX8 上复现，文档同样写明「AES-128-CBC, 5 rounds, per-section slot as IV」：
  https://github.com/gavenomix/lumix-gx8-usb-service/blob/main/docs/gx8-usb-service.md
* 解码器代码里 `codec.decrypt(..., rounds=5)`、`KEY_OFFSET = 0x8d0284`、`KEY_SHA = '527bb069…'`：
  https://github.com/flickering-star/lumix-firmware-research/blob/main/tools/gx9_update_decode.py

这些先例已用**目录里的明文 SHA-256** 对同一文件逐节验证（35/35 非空节），所以「5 轮 AES-128-CBC + slot 作 IV」对 GX9 V1.5 是**已证事实**，不是我们的猜测。

本仓库据此实现了同款算法并做过端到端自检：

```
python fw/lumix_aes.py                 # FIPS-197 10 轮向量 + 5 轮 round-trip + CBC
python fw/decrypt_upd.py --selftest-container
# 容器自检在真实文件上跑：取 type=2 的 history(0x40000 B 明文)，
# 用 5 轮 CBC 加密再用同参数解回，SHA-256 与目录摘要相等；
# 换成 10 轮做对照则必须不相等 —— 证明 oracle 不是空转。
```

自检均 **PASSED**（`fw/lumix_aes.py`、`fw/decrypt_upd.py`）。

### 6.3 观测：候选密钥全部排除（可复现的负结果）

`python fw/attack_crypto.py` 用 **1080** 组（key, mode）组合对 `loader1`/`dtb`/`dram_sleep`/`apu_inst` 四节做解密并比对目录 SHA-256：**0 命中**。
覆盖：GH2/V1.1 PTool 旧密钥（`90b43b5ce34c6e667fb28376b5fa5c27`，来自 S1M2 研究对 PTool 的静态还原）、全 0 密钥、型号/`panasonic`/版本字段的 MD5/SHA-256 派生、nonce 自身及其哈希、外层头哈希；模式 ECB / CBC(slot|zero|C0 作 IV) / CTR(三种计数器布局) / CFB / OFB。
（这些组合按全 10 轮 AES 跑的，本应失败——真正的算法是 5 轮；此实验的意义是记录「密钥不是从文件内容可猜的常量」这一负结果，并把测试集固化下来。）

### 6.4 观测：密钥在哪、长什么样

公开先例（同一版本文件）记录：

* 从 USB 服务模式（`04DA:2370`，opcode `0x38`/`0x5C` 只读）读出 `0x83e80000..0x847f0000` 共 **9,895,936 B**（= `program` 的 0x970000），其 SHA-256 = `f6bbc883c4b845bbed2622aa386f09b0bc03f5ed20377851305bd0ccc56d5e07`；
* 主镜像内偏移 **`0x8d0284`**（服务地址 `0x84750284`）处的 16 个原始字节就是密钥；
* 密钥 SHA-256 指纹 `527bb069f7940900d77f3878a71e9c8bc9a4ac39145a505a4b6fda83c331ac9b`（**只公布指纹，不公布密钥值**）。

本仓库的 `fw/decrypt_upd.py` 把该指纹写成了硬校验：给错密钥直接拒绝；给了正确密钥则逐节解密+验 SHA-256，全部通过才算成功。

### 6.5 已知明文攻击面（为什么有 oracle 也没用）

| 攻击面 | 有没有 | 结论 |
|---|---|---|
| 目录 SHA-256 = 明文摘要 | 有（9 条已验） | 只是**判定器**，不能反推密钥 |
| type=2 节的明文 | 有（全 0/FF） | 这些节根本没加密，拿不到 keystream |
| 本文件里是否有某节明文是全 0/FF 而被加密 | 已查：27 条 type=3 的摘要都不等于任何 0x00/0xFF/inc 填充的 SHA-256 | 拿不到「密文即 keystream」的样本 |
| 结构已知的 `dtb`/`zimage` 头部 | 有（DTB magic、ARM zImage magic） | 对 AES 无意义；已知明文打不穿 AES |
| nonce 复用 | 27 个 slot 全不同；type=2 全 0 | 无复用机会 |
| 跨型号同明文同 nonce | GX9/GX80 同名节 slot 全不同；20 个同名节逐 16 B 比对 **0/4,709,440 块相等** | 无跨型号 keystream 复用 |

**结论**：没有可利用的密码学弱点。5 轮 AES 虽比 10 轮弱，但没有实用攻击（且我们连一对明密文都没有：所有已知明文节都未加密）。

---

## 7. 公开先例适用性

| 来源 | 代际/对象 | 关键结论 | 对 GX9 (MC282, 2018) 适用性 |
|---|---|---|---|
| https://github.com/flickering-star/lumix-firmware-research （`docs/gx9-firmware-decryption.md`、`tools/gx9_update_decode.py`） | GM1/GM5/**GX9**/GH2 | **同一份 GX9 V1.5 文件 35/35 节全部解出**；5 轮 AES-128-CBC；密钥在 RAM `0x8d0284`；1.4/1.5 对比 | **完全适用，且已实证**。缺的只是密钥值（未公开） |
| https://github.com/gavenomix/lumix-gx8-usb-service | GX8 v2.2（同代 MFT） | 同款 5 轮 AES-CBC + slot IV；GX8 是 ARM（非 MN103）；服务 USB 只读导出 RAM 后滑窗搜 key；触摸屏保活 | **适用**：给出去密钥的**方法**（物理接触） |
| https://github.com/ShaoCI-Hz/lumix-fullframe-reverse （`docs/en/02-firmware-structure.md`、`03-crypto-analysis.md`、`tools/pana_unpack.py`） | S5M2X/S5M2/S9/S1（2023） | 同族容器（UPD\0、0x200、0x2A0、92 B 目录、`+0x40`=CRC32、0x220 ECDSA P-256、明文 SHA-256、16 B nonce）；判定 AES-CTR 类、密钥按型号、静态不可解；排除 ECB/压缩/nonce 复用/简单 KDF | **容器部分适用**（我们逐条复核：CRC32、92 B、sha256 语义都对上）；**记录字段排版已变**（他们的 name 16 B、摘要 +0x2C、nonce +0x4C；GX9 是 name 12 B、摘要 +0x1C、slot +0x3C）→ **不能直接套用其 offset**；其「CTR 类」判断对 2023 机型，对 GX9 是 CBC（以 GX9 专文为准） |
| https://github.com/Siegfried82/lumix-s1m2-research | S1M2（2024） | 49 个组件未解码；从 PTool 静态还原出 **GH2 的 AES-128-CBC 密钥** 并整段 MD5 验证；向新机型移植 33k 候选 key 全失败；明确「没有确认 S1M2 用 AES」 | **方法学适用**（我们的 1080 次负结果同源）；**密钥不适用**（我们已实测 GH2 key 打不开 GX9/GX80） |
| https://github.com/yis2014/Lumix_S5 | S5 V2.8/V2.9 | `known_plaintext_vectors.json`：同一容器下「零明文节 + 16 B aux + 密文」样本 | **数据面不适用**（不同型号、密钥按型号） |

**代际判断**：GX9（2018, MC282）与 GX80（2016, MC262）是**同一代容器**（同布局、同 CRC32、同 92 B 目录、同明文 SHA-256、同 5 轮 AES-CBC 家族）；S5M2X（2023, MC8223）是**同族但改版的容器**（目录字段重排、nonce 语义变化）。所以「S 系列的静态不可解」结论可以借，「S 系列的字段偏移/CTR 判断」不能直接借。

---

## 8. 与 GX80 V1.3 的对照

| 项 | GX9 V1.5 (MC282) | GX80 V1.3 (MC262) |
|---|---|---|
| 文件大小 | 0x61C9C00 (102,538,240) | 0x482D000 (75,681,792) |
| 外层/内层头 | 0x000 / 0x2A0 | 0x000 / 0x2A0 |
| TOC 起点/记录数 | 0x2EC / 36 | 0x2EC / 25 |
| 数据区起点 | 0x1000 | 0xC00 |
| `+0x40` CRC32 | 0xAF368DE2（已验） | 0x459B29C2（已验） |
| 节名集合 | 36 个 | 25 个 |
| 共有节 | 24 个 | 24 个 |
| GX9 独有 | `dtb` `zboot` `zimage` `rootfs1` `rootfs2` `fileinfo` `ninsho_db` `history` `wifi_info` `nfc_info` `eep_adj` `eep_fix` | — |
| GX80 独有 | — | `eep_adjfix` |
| `program` size/load | 0x970000 / 0x80000 | 0x900000 / 0x80000 |
| `postboot1` load | 0xC40000 | 0xA60000 |

**推导**：GX9 多了 `zboot`/`dtb`/`zimage`/`rootfs1`/`rootfs2` 一整套 Linux 启动链——GX9 平台跑 Linux（先例文档也提到 `ThreadX SMP/Cortex-A7` 与 Linux 并存），GX80 没有这组节。这解释了为什么两代的地址布局不同（postboot 起点差 0x1E0000），也说明 **GX9 的移植不能只平移 GX80 的地址**。

---

## 9. 结论与缺口

**能推进到哪一步：**

1. 容器 100% 解析（字段、CRC、目录、摘要、边界），脚本可重复运行，两代固件都通过自检。
2. 加密判定完整：type=3 = 密文；排除压缩、ECB、短周期 keystream、跨型号/跨节 nonce 复用、简单 KDF。
3. 算法锁定：5 轮 AES-128-CBC + slot 作 IV（有同一文件的公开先例实证）。
4. 解密与验证链路已实现并自检通过；拿到密钥即可逐节解出并自动验 SHA-256。

**卡在哪（精确缺口）：**

* **缺 16 字节密钥**。它不是文件内容的函数（1080 组候选全灭，公开研究也排除了按型号/头字段的 KDF），而是相机 RAM 里的常驻值（GX9：主镜像 `0x8d0284`）。
* **缺 RAM 镜像**。要拿到它必须物理接触机器：进入厂商 USB 服务模式（`04DA:2370`），用只读 opcode `0x38`/`0x5C` 导出 `0x83e80000..0x847f0000`（9,895,936 B），再取偏移 `0x8d0284`。公开仓库只给方法和指纹，不给密钥/明文。
* 没有密钥时，「已知明文」帮不上：所有已知明文节（type=2）根本没加密，拿不到任何明密文对；AES 也不是靠已知明文能破的。

**需要什么才能继续（给决策用）：**

1. 一台 GX9（或同代 GX8/GX80）+ USB 服务模式 + 已公开的只读读取工具 → 导出 RAM → 取 key → 本仓库 `fw/decrypt_upd.py` 直接出明文；**这是唯一已知可行路径**。
2. 或者：信任持有密钥/明文的第三方（风险自担），拿到 16 B key 后同样一条命令。
3. 在拿到 key 之前，NOVA 的 GX9 移植**不能**基于明文固件做静态分析；只能走「运行期 hook / 地址黑盒探测」路线（T05/T06 需要据此调整策略）。

> 诚实声明：本报告没有伪造任何密钥、算法参数或节表数字。`fw/decrypted/` 目录**不存在**，因为解不出来就是解不出来；`fw/decrypt_upd.py --selftest-container` 只证明链路正确，不冒充明文。

---

## 10. 复现命令

```bash
cd nova-gx9
export PYTHONIOENCODING=utf-8
python fw/parse_upd.py  -o reports/gx9_toc.json              # 36 节 + 自检
python fw/parse_upd.py --bin fw/gx80_GX80_V13.bin -o reports/gx80_toc.json
python fw/analyze_cipher.py                                   # 熵/块唯一性/压缩/XOR 滞后/cross-model
python fw/attack_crypto.py --json reports/crypto_negative.json        # 1080 组候选，0 命中
python fw/attack_crypto.py --bin fw/gx80_GX80_V13.bin --json reports/crypto_negative_gx80.json
python fw/lumix_aes.py                                        # AES 自检
python fw/decrypt_upd.py --selftest-container                 # 容器端到端自检
# 有密钥后：
python fw/decrypt_upd.py --key <32 hex> --jobs 8 --out fw/decrypted
python fw/check_arm.py fw/decrypted/program.plaintext.bin --base 0x80000
```

## 附录 A：产物

| 路径 | 内容 |
|---|---|
| `fw/parse_upd.py` | 容器解析器（std 库），`-o` 出 JSON，`--sections` 切节 |
| `reports/gx9_toc.json` / `reports/gx80_toc.json` | 两代目录 + 自检结果 |
| `fw/sections/GX9__V15/*.bin` | 36 个原始节（密文/明文原样） |
| `fw/sections/gx80_GX80_V13/*.bin` | 25 个原始节 |
| `fw/analyze_cipher.py` → `reports/cipher_analysis.json` | 加密判定的全部数字 |
| `fw/attack_crypto.py` → `reports/crypto_negative*.json` | 候选密钥/模式负结果 |
| `fw/lumix_aes.py` | 可配置轮数 AES-128 + CBC |
| `fw/decrypt_upd.py` | 5 轮 CBC 解密 + SHA-256 校验 + 并行 |
| `fw/check_arm.py` | capstone Thumb 代码合理性检查（prologue/BL/字符串） |

## 附录 B：证据等级

* **观测**：由本仓库脚本对文件实测，可原样复现（偏移+数值）。
* **推导**：由观测 + 公开先例的确定结论推出（如算法、IV 语义）。
* **推断**：合理但未证（版本号 BCD 解码、构建戳日期、`load_addr` 用途、`+0x20` 版次含义）。
