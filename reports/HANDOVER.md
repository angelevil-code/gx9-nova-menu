# HANDOVER · NOVA-GX9（给下一个接手的人，或明天的我）

> 写于 2026-12-06 10:12。目标：**10 分钟看懂现在能做/不能做，以及三条路怎么走、风险在哪。**
> 所有数字现场可复算；与本文件不一致的旧报告见 [INDEX.md](INDEX.md) §10（10 处冲突）。

---

## 0. 三十秒版

**分析层通了，构建层编译通了，但没有能进相机的二进制。**
GX9 明文已全解（36/36 节）、地址映射 **347/917**、SDK **43/43**、NOVA 树 **0 error**（release 602,548 B、`_end 0x00B07DAC`），
但字面量门禁还剩 **639 处 / 524 地址**，门禁拒绝 → `build-tree.sh` `exit 4` 并删掉 `tree/out`。
**上机一步未做，也没有变砖恢复方案。**

## 1. 现在能做 / 不能做

| ✅ 能做（离线） | ❌ 不能做（别承诺） |
|---|---|
| 复算容器不变量、解密、验证 key 指纹 | 产出"能进相机的 NOVA payload" |
| 重跑映射统计、门禁、验收台 | 打 UPD 包、签名、写卡刷机 |
| 重写源码树 + 应用 7 个补丁 + 编译到 0 error | 让 stock 安装器构建 GX9 包（`MC282` 直接抛错） |
| 生成安装配方并跑 35/35 校验 | 变砖恢复 |
| 用真机**只读**命令采 RAM（`0x38`/`0x48`/`0x5C`） | 用 `0x70`、碰地址 `0x40000000` |

## 2. 五分钟自检（确认环境没坏）

```bash
cd nova-gx9
python port/gx9/verify.py --no-suite          # 期望 3 PASS / 0 WARN / 3 FAIL / 2 SKIP
python port/gx9/check_literals.py --tree build/gx9/tree   # 期望 649 处 / 533 地址，REFUSED
grep -nE '^(release|test):' build/gx9-rewrite-build.log   # 期望 602,548 B / _end 00b07dac
python tests/todo_gate.py                     # 期望 73 条、open 9、退出码 1
```

两个"看起来像坏了其实正常"的现象：
1. **`0 error` + `exit 4` 同时出现**——编译成功、门禁拒绝，这是设计；
2. **日志里 `(limit 00910000)` 不适用于 GX9**——那是上游 build.sh 写死的 GX80 常量；GX9 的上界来自 `port/gx9/nova_gx9.ld` 的 `ASSERT`（`_end <= 0x00B33000`、`< 0x00C40000`）。

---

## 3. 下一步三条路

### A 路：继续离线收敛（最安全，不需要相机，建议先走）

**目标**：把 `program_code` 98 条 REFUSE、`postboot` 34 条、`data` 2 条里能靠结构证据救的救回来；把门禁往下压。

```bash
cd nova-gx9
python port/gx9/merge_map.py                 # 合并各通道 → out/gx9_port/gx9_addrmap_final.tsv
python port/gx9/rewrite_gx9.py --allow-partial
sh port/gx9/apply_patches.sh && sh port/gx9/build-tree.sh --tree build/gx9/tree
python port/gx9/check_literals.py --tree build/gx9/tree    # 看数字有没有降
python port/gx9/verify.py --no-suite
```

- **产出**：更新后的映射表、门禁数字、报告。
- **风险**：低。**唯一真风险是"为了降数字而放松判据"**——`anchor-propagate` 已证明：642 个锚点留出 270/270 正确，但和剩下 132 条的宿主几乎不相交。**数字不动是结论，不是失败。**
- **停止条件**：连续两轮所有通道都给不出第二条证据 → 写进 REFUSE 并停手。
- **先读**：[anchor-propagate.md](anchor-propagate.md)（为什么救不回来）、[code-final.md](code-final.md)（判据）。

### B 路：下一次真机会话（只读，风险可控，收益最大）

**目标**：把 422 条 `ram` REFUSE、画幅值↔档位、新读命令可用性补上。

```bash
cd nova-gx9
python port/gx9/usb_read.py --list                  # 期望看到 04da:2370（不碰相机）
python port/gx9/ram_probe.py --read 0x0634fcd4      # 先验 0x48 单字读（已知可用）
# 再按 reports/hardware-runbook.md 顺序：0x3a 查 area → 0x9b 单半字 → 0x48 字读
python port/gx9/ram_watch.py --watch out/ram_snap/new --blocks out/ram_blocks.txt --seconds 180
```

> `usb_read.py` 默认是 dry run，真读要加 `--send`；单块读 `--block <ADDR> --send --out <文件>`。

- **产出**：`out/ram_reads/`、`out/ram_snap/` 新批次 + 报告追加节。
- **风险**：
  - 🔴 **`0x70` 和 `0x40000000` 会冻结真机**——工具已硬拒绝，**不要绕过**；
  - 🟡 只读也不是零风险：坏帧/超时可能让相机卡住，拔电池可恢复（历史 2 轮均未发生）；
  - 🟡 相机状态（电量、卡、模式）会影响采样，必须记录。
- **停止条件**：任何一次帧校验失败 → 停，先修工具。
- **先读**：[hardware-runbook.md](hardware-runbook.md)、[ram-live-state.md](ram-live-state.md)（两轮方法与结果）。

### C 路：往"可刷"方向推（**高风险，现在不建议**）

**目标**：补齐真刷缺的 6 项——①UPD 被签消息格式 ②MC282 容器重建（5 轮 AES-CBC/slot + 目录/CRC）③GX9 RAM 公钥写入通道 ④真正的 NOVA payload ⑤恢复方案 ⑥真机只读确认 U1/U2/U3 + hook 0.9→0.99。

```bash
cd nova-gx9
python port/gx9/package_gx9.py --check-only   # 只校验、只打印，不写盘（35/35 + 17 条未验证）
python port/gx9/package_gx9.py --force        # 组装配方中间产物到 out/pkg（不签名、不刷）
```

- **产出**：`out/pkg/**`（**明确不可刷**）。
- **风险**：🔴 **GX9 没有任何公开的变砖恢复方案**。在没有恢复手段之前，任何"写"的动作都不应该做；本项目现有产物**不具备**写的能力，也不应该被扩展成那样。
- **停止条件**：恢复方案没有落地证据 → 这条路停在"C 路之前"。
- **先读**：[installer-package.md](installer-package.md) §6、[how-nova-install-works.md](how-nova-install-works.md)。

---

## 4. 最容易踩的五个坑

| # | 坑 | 正确做法 |
|---|---|---|
| 1 | 拿旧报告的数字干活（301/917、41/43、806 字面量、`0xB075AC`） | 先看 [INDEX.md](INDEX.md) §10，以现场产物为准 |
| 2 | 把 `340` 当成"门禁认可" | `340` = 有落点；`337` = high+medium 才是门禁级；`3` 个 `single` 不能用 |
| 3 | 去找 `port/gx9/patches/memmode_gx9.patch` | 不存在；实际是 `20-memmode-semantics.patch`（2,160 B） |
| 4 | 以为 `36/36` 和 `35/35` 矛盾 | 36 节里有 1 节 `size=0`；35 个非空节全命中 |
| 5 | 把 `(limit 00910000)` 当成 GX9 上限 | 真实约束是 `nova_gx9.ld` 的 `ASSERT`：`_end <= 0x00B33000` |

## 5. 文件地图（只列会用的）

| 路径 | 用途 |
|---|---|
| `reports/FINAL-REPORT.md` | 总账：里程碑、映射、7 个补丁、安装配方、两轮真机、还差什么、12 条自纠 |
| `reports/INDEX.md` | 62 份报告分类索引 + **对账差异**（先读 §10） |
| `CURRENT.md` | 状态板（60 行） |
| `out/gx9_port/gx9_addrmap_final.tsv` | 权威映射（917 行） |
| `out/gx9_sdk_report.json` | SDK 43/43 的逐条证据 |
| `out/gx9_memplan.json` | 选址唯一真源（链接脚本与 build-tree 都会校验它） |
| `port/gx9/patches/` | 7 个补丁；`apply_patches.sh` 重放 |
| `build/gx9-rewrite-build.log` | 最新构建事实（error 数、大小、`_end`） |
| `secrets/gx9_key.hex` | 16 B key，**不入库** |

## 6. 交接检查单（离开前打勾）

- [ ] `python tests/todo_gate.py` 的 open 条数没变多（当前 9）
- [ ] `python port/gx9/verify.py --no-suite` 的 FAIL 没变多（当前 3）
- [ ] 本文件 §1 的"能做/不能做"没有被新产物推翻
- [ ] 新增数字都写进了 `CURRENT.md` 头部或 `INDEX.md` §10
- [ ] 没有产生可上机二进制（`build/gx9/tree/out` 不存在）
