# 平行工作：hoangphi01/GX9-nova（同一个目标）

> 2026-12-06 发现。**此前完全没覆盖**——它 2026-12-05 13:53 才建仓，在我上一轮 prior-art 扫描之后。
> 本地副本：`nova-work/gx9-nova/GX9-nova-main/`（codeload tar，7.15 MB）。

## 它是什么

上游 `frxncyyy/nova` 的一个 fork，**目标和我们完全相同**：把 NOVA 移植到 DC-GX9（MC282）。
比我方进度落后一个阶段：**Phase 0（纯静态分析），没碰硬件**，卡在 **GX9 的 AES-5 内容密钥**——
他们确认了密钥位置与指纹（`527bb069…`），但**没有那 16 字节**。

> 换句话说：**钥匙在我们手里**（从用户相机读出）。

## 交叉验证：他们的静态事实 vs 我们的实测

| 项 | 他们的说法 | 我们的结论 | 判定 |
|---|---|---|---|
| `program` 运行基址 | dest `0x00080000`；"运行镜像在 service `0x83e80000`" | **linked base `0x03E80000`** | ✅ **一致**（service 地址 = 0x80000000 + linked） |
| postboot1 起点 | service `0x847f0000` | 运行时 `0x047F0000` | ✅ 一致 |
| postboot2 | `0x84c30000` | `0x04C30000` | ✅ 一致 |
| postboot5 | `0x853b0000` | `0x053B0000`（`info-scout` 独立算出） | ✅ 一致 |
| 策略半字 | RAM `0x83f1801a` | link `0x03F1801A` | ✅ 一致 |
| AES key 位置 | image `0x8d0284` / RAM `0x84750284` | 块 `0x84750000` + `0x284`；image `0x8d0284` | ✅ 完全一致 |
| key 指纹 | `527bb069f794…ac9b` | 我们算的 key sha256 同值 | ✅ 一致 |
| 容器结构 | 36 组件、`0x5c` 记录、外层 CRC32、CBC IV@+0x3C | 同 | ✅ 一致 |
| 硬编码地址数量 | "~1,700 个"（含 `.inc` 表） | 我们 917 地址 / 1799 字面量出现 | ≈ 同一量级 |
| port13 能否复用 | "**不能**，只是重定位工具" | 我们**部分用了**（严谨 fail-closed + 多渠道），拿到 347/917 | ⚠️ **分歧**：方法可用，数据不可用 |

**结论：两套独立分析在同一批地址上完全吻合**，这比我们自己再验一遍更有说服力。

## 他们写的文档（值得读）

| 文件 | 价值 |
|---|---|
| `STATUS.md` | 他们的阶段与阻塞点；明确"没有 GX9 就无法再推进" |
| `LESSONS.md` | 他们的踩坑记录；**最有价值的一条**：PC 模拟器能编能跑（含修正后的 stub 做法） |
| `developer/docs/GX9-PORT.md` | 36 组件表（dest/size/加密标志）、UPD 字段逐项校验、key 获取思路 |
| `developer/sdk/gx9.h` | **骨架**（所有地址 TODO），但把"已知事实"写成了常量（基址/段起点/key 位置/policy/USB） |
| `developer/tools/gx9/gx9_findkey.py` | 指纹 + oracle 找 key（`eep_ow_a/b` 共享明文哈希做校验） |
| `developer/tools/gx9/gx9_updinfo.py` | UPD 检查器 |

## 我们可以立刻吸收的

1. **PC 模拟器**（已派 `sim-build`）：能真正"跑"我们改过的 C，而不只是编译过。
2. **key oracle 技巧**：`eep_ow_a`/`eep_ow_b` 明文哈希相同、IV 不同 → 解出来必须一致，是廉价正确性检查。
3. 他们的组件表（36 个 dest/size）可与我们的 TOC 对账。
4. 他们引用的 `HNGSeries/lumix-g97-reverse`（同代 SoC 逆向）——已派 `intel-mine` 去啃。

## 关于"要不要互通"

我们手上有他们缺的 key。但**那是用户相机的私密数据，不应外传**。
可以公开的、对他们有用的结论是：**linked base / postboot 起点 / policy / 组件表**这些我们已独立验证的事实。
要不要在 GitHub 上以 issue/PR 形式给他们这些（不含 key），由用户决定。
