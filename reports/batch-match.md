# GX9 批量函数匹配报告（261 个 `program_code` 地址）

> 2026-12-05 · 工具 `kit/fastmatch.py` · 产物 `out/batch_map.tsv`
> 复现：`python kit/fastmatch.py --validate 300 --known --batch`（约 20 秒，见 §9）

## 1. 结论

| 指标 | 数值 |
|---|---|
| 261 个 `program_code` 地址 | **high 57 / medium 14 / REFUSE 190** |
| 给出目标地址的比例 | 71/261 = 27.2% |
| 留出验证样本 | 300 对（Ghidra 交叉匹配 `class == exact`，种子 20261205），全部可用 |
| 召回率（找回已知正确对） | 231/300 = **77.0%** |
| 非 REFUSE 正确率 | 231/231 = **100%** |
| high 档正确率 | 204/204 = **100%**（门槛 95%，判据无需收紧） |
| medium 档错误率 | 0/27（27 个 medium 全部指向真值） |
| 手验 SDK 入口（9 个） | 6 个地址完全命中 + 1 个差 2 字节（`acre_tsk`，Ghidra 入口在 0x3FC2820）+ 2 个按规则拒答 |
| 目标唯一性 | 不同源函数抢同一目标的 6 对已整组降级为 REFUSE，成品里无跨源冲突 |

一句话：**261 个地址里 57 个拿到 high、14 个 medium、190 个按规矩 REFUSE；
留出验证的 high 正确率 100%，所以判据没有收紧。**

对照旧状态板（`reports/gx9-mapping-status.md` §1：「261 个 program_code 自动匹配覆盖 0」）：
本版按同一条 token+margin 规矩把覆盖做到 **71/261 = 27.2%**，且每个映射都带 ratio/margin 可供复核；
剩下的 190 个按规矩拒答，没有靠猜补数。

## 2. 前提修正：GX9 链接基址是 `0x03E80000`，不是 `0x04000000`

这一条改变了所有 GX9 地址（旧口径整体偏高 `0x180000`），本报告与 `out/batch_map.tsv` 的 `dst` 全部是新口径。
证据（本机实测，可复核）：公开 GX9 地址的前 8 字节在 `out/gx9_dec/03_program.bin` 里**唯一命中**，
且 `地址 − 文件偏移` 全部等于 `0x3E80000`。

| 公开地址 | 用途 | 文件偏移 | 前 8 字节 | 全镜像命中次数 |
|---|---|---|---|---:|
| 0x0409a0a5 | open | 0x21a0a5 | e9ff4f81b093460c | 1 |
| 0x03fef621 | read | 0x16f621 | e9ff4f83b09b465f | 1 |
| 0x04098137 | close | 0x218137 | e9f34f81b007464f | 1 |
| 0x0402b82a | ECDSA 验签 | 0x1ab82a | 70b5bab01d461346 | 1 |

旁证：启动桩字面量 `0x04327cb4` − `0x03E80000` = `0x4A7CB4`，落在镜像内（大小 `0x970000`）；
公开的验签旁路半字 `0x03f1801a` → 偏移 `0x9801a`，实测 `00 00`，与官方镜像一致。

复核命令：

```bash
python - <<'PY'
dd = open('out/gx9_dec/03_program.bin','rb').read()
for a in (0x0409a0a5, 0x03fef621, 0x04098137, 0x0402b82a):
    off = a - 0x03E80000
    print(hex(a), hex(off), dd[off:off+8].hex(), dd.count(dd[off:off+8]))
PY
```

## 3. 函数宇宙的更正：不要用线性扫描当函数表

早期把 `out/masked_anchors.json` 的 9,226 条「逐字节相同的函数」当真值集。**这个口径是错的**：
那些地址来自 `mapgen` 的线性 Thumb 扫描，数据区会被切成「函数」碎片——准确说法是
「9,226 个逐字节相同的**区域**」，不能当函数真值。
用 Ghidra 函数表复核（本报告独立复算）：

| 指标 | 数值 |
|---|---:|
| `masked_anchors.json` 条目 | 9,226 |
| 两端都在 Ghidra 函数表里的 | **428**（4.6%） |

上游 wrapper-hunt 的复核方向一致（±16 字节内仅 27/300，两端都对上的只有 3 条，92% 没有 BL 调用者）。
结论：那批锚点是「9,226 个逐字节相同的**区域**」，不能当函数真值。

本版起，函数宇宙与真值全部换成 Ghidra 表：

| 用途 | 文件 | 规模 | 基址 |
|---|---|---:|---|
| GX80 候选/源 | `out/ghidra/gx80/functions.json` | 21,216 | `0x00020000` |
| GX9 目标池 | `out/ghidra/gx9_b3e8/functions.json` | 21,971 | `0x03E80000` |
| 留出真值 | `out/ghidra/xmatch_gx80_gx9.tsv`（`class == exact`） | 5,937 对 | — |

## 4. 方法

### 4.1 函数体：按 Ghidra 的 `[addr, addr+size)` 解码

每个函数用 capstone（Thumb-2）从 `addr` 解到 `addr+size`，再用 `mapgen._norm` 归一化：
助记符 + 操作数形状，立即数 / 分支目标 / 字面量全部屏蔽（`#`）。GX9 侧 21,971 个函数体解码约 6 秒。

### 4.2 预筛：unigram 余弦 → bigram 重排 → top-40

1. 助记符 unigram 直方图（`collections.Counter`）向量归一化，与全部 GX9 函数算余弦，取前 1200（同分用长度差破平）；
2. 对前 1200 再算助记符 bigram 余弦，并优先「归一化 token 流完全相同」的候选，取前 40；
3. 对 40 个候选跑 `difflib.SequenceMatcher(None, src.tokens, dst.tokens, autojunk=False).ratio()`；
   `margin = 最佳 − 次佳`。

### 4.3 判定（不猜）

| 类别 | 条件 |
|---|---|
| `high` | `ratio ≥ 0.90` 且 `margin ≥ 0.20` |
| `medium` | `ratio ≥ 0.82` 且 `margin ≥ 0.12` |
| `REFUSE` | 其余全部；`dst` 写 `0x00000000`，但把最佳候选地址/ratio/margin 记进 `evidence` 供审计 |

### 4.4 源地址解析（v13 列）

| 情形 | 处理 | 261 个里的数量 |
|---|---|---:|
| 正好是 Ghidra 函数入口 | 直接用该函数 | 170 |
| 落在某个 Ghidra 函数体内 | 用所属函数（`fs_close` 就是这条救回来的） | 42 |
| 恰好贴着某个函数末尾（gap 0/2） | 从该地址向前解码到下一个 Ghidra 入口 | 6 |
| 其它（不在任何 Ghidra 函数里 / gap > 2） | **REFUSE** | 43 |

内部引用 vs 重切：对 28 个大偏移（> 0x40）地址做了对比（`--interior-compare`）：

```
[interior] addresses with delta > 0x40: 28
[interior] containing wins on ratio: 22
[interior] cut wins on ratio: 6
[interior] class containing=REFUSE cut=REFUSE: 22
[interior] class containing=high   cut=REFUSE: 3
[interior] class containing=high   cut=high  : 1
[interior] class containing=high   cut=medium: 2
[interior] containing gives the better class 5 times, worse 0 times
```
所以默认取所属函数，不对内部地址重切。

### 4.5 完整性：同一目标被多个源函数认领

同一 GX80 函数的多个上游引用共用一个目标是正常的；**不同**源函数抢同一个 GX9 目标则至少有一个是错的，
而 token 证据无法裁决归谁——整组降级为 REFUSE，并写进 `evidence`。本版因此拒答 6 对（涉及 2 个目标）。

## 5. 留出验证（300 对，先验证再信结果）

真值取 `out/ghidra/xmatch_gx80_gx9.tsv` 的 `class == exact`（5,937 对，body+size 相同），
按 `sorted(pairs)` + `random.Random(20261205)` 抽 300 对。匹配器不使用任何真值做种子。

口径：**命中** = 判为 high/medium 且 `dst` 正好是真值；`REFUSE` 不计命中，也不计错误。

| 指标 | 结果 |
|---|---|
| 抽样 / 可用 | 300 / 300 |
| 召回率（命中 / 可用） | 231/300 = **77.0%** |
| 正确率（命中 / 所有非 REFUSE） | 231/231 = **100%** |
| `high` | 204 个，**204 正确**（100%） |
| `medium` | 27 个，**27 正确**（错误率 0%） |
| `REFUSE` | 69 个：50 个「真值就是最佳候选，但 margin 不够」，19 个「最佳候选不是真值」 |
| 判定 | high 正确率 100% ≥ 95% → **PASS，判据不需要收紧** |

怎么读这 77%：

- **69 个 REFUSE 里 50 个的 top-1 其实是对的**，只是次佳咬得太紧（干净函数池里存在真实的近似副本），
  按「必须明显甩开次优」的规矩拒答。分类器是故意保守的：宁可拒答，不冒充。
- **19 个 top-1 不是真值**：同一份代码在镜像里有多份同构副本（编译器重复生成/ICF），token 层面无法区分。
- 内嵌字面量池也会让同一函数的 token 流不完全一致（数据被当指令解码的那几条），ratio 通常仍在 0.9 以上。

**局限（必须说清）**：`exact` 真值对仍是「逐字节相同」的 regime；261 个目标大多是重编译函数。
为此额外用 `--known` 回放了 `reports/gx9-mapping-status.md` §3.5 的 9 个手验入口（重编译 regime），见 §7。

## 6. 261 个地址的结果

分布：**high 57 / medium 14 / REFUSE 190**。

- high 里 41/57 的 ratio = 1.000（归一化 token 流完全相同）；
- medium 里 9/14 的 ratio = 1.000，其余在 0.824–0.997；
- 成品里没有两个不同源函数共用同一个 GX9 目标。

### 6.1 按 addrmap 的 `kind` 分布

| kind | high | medium | REFUSE | 合计 |
|---|---:|---:|---:|---:|
| `ref` | 15 | 2 | 60 | 77 |
| `call` | 10 | 7 | 39 | 56 |
| `fninfo` | 5 | 4 | 34 | 43 |
| `call|ref` | 11 | 0 | 13 | 24 |
| `patch|ref` | 4 | 0 | 8 | 12 |
| `patch` | 3 | 0 | 8 | 11 |
| `call|patch` | 1 | 1 | 8 | 10 |
| `table` | 0 | 0 | 9 | 9 |
| `call|table` | 3 | 0 | 4 | 7 |
| `call|patch|ref` | 4 | 0 | 2 | 6 |
| `patch|ref|table` | 1 | 0 | 3 | 4 |
| `call|fninfo` | 0 | 0 | 1 | 1 |
| `fninfo|ref` | 0 | 0 | 1 | 1 |
| **合计** | **57** | **14** | **190** | **261** |

### 6.2 REFUSE 的原因

| 原因 | 数量 |
|---|---:|
| ratio < 0.82 | 100 |
| 源地址不是 Ghidra 函数入口（gap > 2） | 43 |
| ratio ≥ 0.82 但 margin < 0.12 | 41 |
| 目标被多个不同源函数认领（整组拒答） | 6 |
| **合计** | **190** |

### 6.3 全部 high（57 个，按 v12 升序）

| # | v12（键） | v13（GX80 源） | GX9 目标 | ratio | margin | 源大小 | 目标大小 |
|---:|---|---|---|---:|---:|---:|---:|
| 1 | 0x00029744 | 0x00029744 | 0x0421aa90 | 1.000 | 0.263 | 0x1c | 0x1c |
| 2 | 0x0002cc70 | 0x0002cc70 | 0x03fc2820 | 1.000 | 0.276 | 0xc0 | 0xc0 |
| 3 | 0x0002ce18 | 0x0002ce18 | 0x0420a77c | 1.000 | 0.669 | 0x17e | 0x17e |
| 4 | 0x0002e53c | 0x0002e53c | 0x041b2f34 | 1.000 | 0.373 | 0x9a | 0x9a |
| 5 | 0x0002e680 | 0x0002e680 | 0x041fa040 | 1.000 | 0.347 | 0x6a | 0x6a |
| 6 | 0x0002e6f0 | 0x0002e6f0 | 0x041fa0b0 | 1.000 | 0.507 | 0x46 | 0x46 |
| 7 | 0x0002f144 | 0x0002f144 | 0x041e3480 | 0.979 | 0.619 | 0xf2 | 0xfc |
| 8 | 0x0002f244 | 0x0002f244 | 0x040b27d0 | 0.911 | 0.384 | 0x1a6 | 0x1b8 |
| 9 | 0x0002f8ac | 0x0002f8ac | 0x04200190 | 1.000 | 0.318 | 0x9a | 0x9a |
| 10 | 0x00031ccc | 0x00031ccc | 0x04326468 | 1.000 | 0.536 | 0x88 | 0x88 |
| 11 | 0x00031d60 | 0x00031d60 | 0x041b1c30 | 1.000 | 0.625 | 0x78 | 0x78 |
| 12 | 0x000325e8 | 0x000325e8 | 0x04079ce8 | 1.000 | 0.529 | 0x12 | 0x12 |
| 13 | 0x000a355c | 0x000a355c | 0x03f6d448 | 0.966 | 0.520 | 0x17a | 0x194 |
| 14 | 0x000be23e | 0x000be23e | 0x0400ea88 | 0.926 | 0.361 | 0x40 | 0x4a |
| 15 | 0x000be240 | 0x000be240 | 0x0400ea88 | 0.926 | 0.361 | 0x40 | 0x4a |
| 16 | 0x000d09aa | 0x000d09aa | 0x0406122e | 1.000 | 0.641 | 0x3e | 0x3e |
| 17 | 0x000d2002 | 0x000d2002 | 0x040708bc | 1.000 | 0.820 | 0x46a | 0x46a |
| 18 | 0x000d4fda | 0x000d4fda | 0x0406e49a | 1.000 | 0.794 | 0x58 | 0x58 |
| 19 | 0x000e36c6 | 0x000e36c6 | 0x0403b572 | 0.972 | 0.551 | 0x53e | 0x53c |
| 20 | 0x000e3762 | 0x000e3762 | 0x0403b572 | 0.972 | 0.551 | 0x53e | 0x53c |
| 21 | 0x000e3b52 | 0x000e3b52 | 0x0403b572 | 0.972 | 0.551 | 0x53e | 0x53c |
| 22 | 0x000e3b56 | 0x000e3b56 | 0x0403b572 | 0.972 | 0.551 | 0x53e | 0x53c |
| 23 | 0x000ef132 | 0x000ef132 | 0x04042afa | 1.000 | 0.852 | 0x138 | 0x138 |
| 24 | 0x000ef136 | 0x000ef136 | 0x04042afa | 1.000 | 0.852 | 0x138 | 0x138 |
| 25 | 0x000f7024 | 0x000f7024 | 0x0405056c | 1.000 | 0.739 | 0x50 | 0x50 |
| 26 | 0x000f9fb2 | 0x000f9fb2 | 0x0402fe72 | 0.921 | 0.550 | 0xba | 0xba |
| 27 | 0x000ffffe | 0x000ffffe | 0x04056f9c | 1.000 | 0.504 | 0x1406 | 0x1406 |
| 28 | 0x00100010 | 0x00100010 | 0x04056f9c | 1.000 | 0.504 | 0x1406 | 0x1406 |
| 29 | 0x00106122 | 0x00106122 | 0x040b7b0e | 0.905 | 0.522 | 0x34 | 0x2c |
| 30 | 0x001b83a2 | 0x001b842e | 0x0407f9aa | 1.000 | 0.615 | 0x96 | 0x96 |
| 31 | 0x002174ea | 0x0021756a | 0x041550a6 | 1.000 | 0.222 | 0x1a | 0x1a |
| 32 | 0x00243c2e | 0x00243cae | 0x0412c6de | 0.986 | 0.268 | 0xb2 | 0xb2 |
| 33 | 0x00282e7e | 0x00282f2a | 0x0419924e | 1.000 | 0.659 | 0x3a | 0x3a |
| 34 | 0x002b20b8 | 0x002b2164 | 0x041a60f8 | 1.000 | 0.273 | 0x10 | 0x10 |
| 35 | 0x002b453c | 0x002b45e8 | 0x041b2050 | 1.000 | 0.217 | 0x16 | 0x16 |
| 36 | 0x002b7ec8 | 0x002b7f74 | 0x0423825c | 1.000 | 0.615 | 0x1c | 0x1c |
| 37 | 0x002b8f1c | 0x002b8fc8 | 0x0421acf4 | 1.000 | 0.546 | 0x9a | 0x9a |
| 38 | 0x002b8fb6 | 0x002b9062 | 0x0421ad8e | 1.000 | 0.667 | 0x50 | 0x50 |
| 39 | 0x002b903e | 0x002b90ea | 0x0421ae16 | 1.000 | 0.546 | 0x5a | 0x5a |
| 40 | 0x002baaea | 0x002bab96 | 0x041796d0 | 1.000 | 0.747 | 0x146 | 0x146 |
| 41 | 0x002bac64 | 0x002bad10 | 0x0417984a | 1.000 | 0.625 | 0x3c | 0x3c |
| 42 | 0x002baf3a | 0x002bafe6 | 0x04179b28 | 1.000 | 0.478 | 0x22 | 0x22 |
| 43 | 0x002bcc90 | 0x002bcd3c | 0x0409f4a4 | 1.000 | 0.333 | 0x18 | 0x18 |
| 44 | 0x002bd114 | 0x002bd1c0 | 0x0426570a | 1.000 | 0.415 | 0x30 | 0x30 |
| 45 | 0x002c0586 | 0x002c0632 | 0x041ffdbe | 1.000 | 0.577 | 0x110 | 0x110 |
| 46 | 0x002c0696 | 0x002c0742 | 0x041ffece | 1.000 | 0.464 | 0xd6 | 0xd6 |
| 47 | 0x002c076c | 0x002c0818 | 0x041fffa4 | 1.000 | 0.593 | 0x50 | 0x50 |
| 48 | 0x002df15e | 0x002df20a | 0x0420e21a | 0.973 | 0.378 | 0x2e | 0x2c |
| 49 | 0x002df304 | 0x002df3b0 | 0x0420e3de | 1.000 | 0.514 | 0x2e | 0x2e |
| 50 | 0x002df332 | 0x002df3de | 0x0420e40c | 1.000 | 0.500 | 0x20 | 0x20 |
| 51 | 0x0031777c | 0x00317850 | 0x04209a2c | 0.945 | 0.566 | 0xdc | 0xde |
| 52 | 0x00317902 | 0x003179d6 | 0x04209c64 | 1.000 | 0.712 | 0x76 | 0x76 |
| 53 | 0x003858cc | 0x003859c8 | 0x04273788 | 1.000 | 0.286 | 0x5e | 0x5e |
| 54 | 0x0039ac40 | 0x0039ad3c | 0x042715ba | 1.000 | 0.400 | 0x10 | 0x10 |
| 55 | 0x0039dd80 | 0x0039de7c | 0x042b1650 | 0.932 | 0.378 | 0x62 | 0x60 |
| 56 | 0x003acfd8 | 0x003ad0d4 | 0x042ce770 | 0.932 | 0.405 | 0x62 | 0x70 |
| 57 | 0x00434250 | 0x00434350 | 0x043269a0 | 1.000 | 0.483 | 0x48 | 0x48 |

### 6.4 全部 medium（14 个，按 v12 升序）

| # | v12（键） | v13（GX80 源） | GX9 目标 | ratio | margin | 源大小 | 目标大小 |
|---:|---|---|---|---:|---:|---:|---:|
| 1 | 0x000be56e | 0x000be56e | 0x04011da6 | 0.903 | 0.183 | 0x30 | 0x2c |
| 2 | 0x0020aeb2 | 0x0020af32 | 0x0413580c | 1.000 | 0.176 | 0x40 | 0x40 |
| 3 | 0x002104ae | 0x0021052e | 0x041a0456 | 0.824 | 0.268 | 0x14 | 0x14 |
| 4 | 0x00247058 | 0x002470d8 | 0x0419c034 | 1.000 | 0.167 | 0x10 | 0x10 |
| 5 | 0x00280ea2 | 0x00280f4e | 0x041aef9a | 1.000 | 0.200 | 0xc | 0xc |
| 6 | 0x00292b34 | 0x00292be0 | 0x041a660a | 0.840 | 0.488 | 0x11a | 0x116 |
| 7 | 0x00292bdc | 0x00292c88 | 0x041a66ce | 1.000 | 0.143 | 0x1e | 0x1e |
| 8 | 0x0029411e | 0x002941ca | 0x041863da | 1.000 | 0.154 | 0x1e | 0x1e |
| 9 | 0x00294b0e | 0x00294bba | 0x041a7d1c | 0.878 | 0.278 | 0x2a | 0x38 |
| 10 | 0x002b04c8 | 0x002b0574 | 0x041b016a | 1.000 | 0.143 | 0xe | 0xe |
| 11 | 0x002d3634 | 0x002d36e0 | 0x0408967c | 0.897 | 0.473 | 0x3c | 0x3c |
| 12 | 0x002fb850 | 0x002fb8fc | 0x041f9e9c | 1.000 | 0.143 | 0xa | 0xa |
| 13 | 0x0031787a | 0x0031794e | 0x04209bdc | 1.000 | 0.200 | 0xe | 0xe |
| 14 | 0x003cd232 | 0x003cd32e | 0x042d8ffa | 1.000 | 0.179 | 0x36 | 0x36 |

## 7. 与既有手验结论的一致性

§3.5 的 9 个 SDK 入口：

| 符号 | v12 | v13 | 本表 class | 本表 dst | 手验 dst | 结论 |
|---|---|---|---|---|---|---|
| `fs_open` | 0x0031777c | 0x00317850 | high | 0x04209a2c | 0x04209a2c | ✅ 完全一致 |
| `fs_read` | 0x00317888 | 0x0031795c | REFUSE | 0x00000000 | 0x04209bea | REFUSE（margin 不足） |
| `fs_write` | 0x003178c6 | 0x0031799a | REFUSE | 0x00000000 | 0x04209c28 | REFUSE（margin 不足） |
| `fs_close` | 0x0031787a | 0x0031794e | medium | 0x04209bdc | 0x04209bdc | ✅ 完全一致 |
| `sys_ticks` | 0x000325e8 | 0x000325e8 | high | 0x04079ce8 | 0x04079ce8 | ✅ 完全一致 |
| `chg_pri` | 0x0002ce18 | 0x0002ce18 | high | 0x0420a77c | 0x0420a77c | ✅ 完全一致 |
| `indicator_set` | 0x00243c2e | 0x00243cae | high | 0x0412c6de | 0x0412c6de | ✅ 完全一致 |
| `acre_tsk` | 0x0002cc70 | 0x0002cc70 | high | 0x03fc2820 | 0x03fc281e | ≈ 差 +2 字节（以 Ghidra 入口为准） |
| `get_pri` | 0x0002e680 | 0x0002e680 | high | 0x041fa040 | 0x041fa040 | ✅ 完全一致 |

- 6 个完全一致；
- `acre_tsk` 落在 `0x3FC2820`，比手验的 `0x3FC281E` 晚 2 字节——`0x3FC281E` 不是 Ghidra 函数入口，
  很可能是旧扫描器边界口径留下的 2 字节偏差（和 `fs_close` 差 6 字节是同一类问题）；
- `fs_read` / `fs_write` 的 top-1 明明是对的（ratio 1.000），但 GX9 里存在只差一条 `bl` 的近似副本，
  margin 只有 0.055，按铁律拒答。手验结论仍以 §3.5 为准，本表不替它背书。
- 另外，§3.5 里标为「未定」的 `dly_tsk/os_sleep_ms`（`0x2e53c`）本表给出 `0x41b2f34`：
  两侧 Ghidra 函数体都是 `0x9a` 字节，ratio 1.000、margin 0.373，按规则属 high；
  它不在手验清单里，**建议人工抽检**后再写进 SDK 头。

## 8. pipeline 集成

`port/gx9/pipeline.py` 的 `stage_map`：

- 若 `out/batch_map.tsv` 存在，**只**采信它的 `high`/`medium`（`medium` 仍写 `medium`），其余写 `REFUSE`，
  并跳过线性扫描 + `mapgen.match`（那套口径会把数据碎片当函数，不能在批匹配拒答后把它们放回来）；
- 若该文件不存在，保留原来的 `mapgen.match` 回退路径（扫描仍用 `strict_close=True`）。

实测（全部 917 行 addrmap）：

```
$ python -c 'import sys; sys.path.insert(0,"port/gx9"); import pipeline; print(pipeline.stage_map("out/gx80_dec","out/gx9_dec","/tmp/test_port"))'
[2] batch matcher: 261 rows from out/batch_map.tsv
[3] mapping upstream addresses (batch matcher)
    57 high, 14 medium, 846 REFUSE -> /tmp/test_port/gx9_addrmap.tsv
```

57 + 14 = 71，与 `out/batch_map.tsv` 的 high+medium 完全一致；其余 656 行（非 `program_code` 区域）保持 REFUSE。

## 9. 复现

```bash
cd nova-gx9

# 1) 留出验证 + 9 个手验入口 + 261 个地址（无缓存，约 20 秒）
python kit/fastmatch.py --validate 300 --known --batch

#    复用已解码的 GX9 函数体（第二次起约 14 秒）
python kit/fastmatch.py --validate 300 --known --batch --cache /tmp/nova_fm_cache.pkl

# 2) interior 策略对比（§4.4 那张输出）
python kit/fastmatch.py --interior-compare --cache /tmp/nova_fm_cache.pkl

# 3) pipeline 联调（写 /tmp，不动 out/）
python -c 'import sys; sys.path.insert(0,"port/gx9"); import pipeline; print(pipeline.stage_map("out/gx80_dec","out/gx9_dec","/tmp/test_port"))'
```

抽样是确定性的：`sorted(xmatch exact 对)` + `random.Random(20261205).sample(pairs, 300)`。

## 10. 局限（说明，不是待办）

1. **留出集仍偏「相同代码」**：`exact` 对是 body+size 相同；261 个目标多为重编译。重编译 regime 只有 9 个手验样本做旁证。
2. **召回 77% 是故意的**：69 个拒答里 50 个 top-1 正确但 margin 不够；想提高覆盖需要第二信号（字符串引用、调用者图、SVC 号），
   而不是放松 margin。
3. **token 归一化屏蔽了立即数**，包括 `svc #imm` 的 ABI 号；只差 syscall 号的 wrapper 会得到相同 token 流，只能靠 margin 兜底。
4. **43 个源地址不在 Ghidra 函数表里**（gap > 2），本版直接 REFUSE；它们需要人工或 Ghidra 补建函数后才能定。
5. **不同源函数抢同一目标的 6 对被整组拒答**：这是保守选择，可能误伤其中本来正确的那个（如 ratio 1.000 的那个）。
6. 内嵌字面量池会被当指令解码，给 token 流引入噪声；同一函数在两侧的 ratio 可能不是 1.000。

---

数据来源：`out/batch_map.tsv`（261 行）、`out/ghidra/{gx80,gx9_b3e8}/functions.json`、
`out/ghidra/xmatch_gx80_gx9.tsv`（5,937 对 exact）、`repo/developer/tools/port13/addrmap_v12_v13.tsv`、
`reports/gx9-mapping-status.md` §3.5。
