# NOVA-GX9 · 字面量攻坚第二轮（A 分支）

> 生成器：`port/gx9/attack2.py all`（本文件与 `out/literals_attack2.tsv` 均为生成物，勿手改）。
> 只读输入：`build/gx9/rewrite_check.tsv`、`out/gx9_port/gx9_addrmap_final.tsv`、
> `out/{gx80_dec,gx9_dec,ghidra,g9}/**`、`out/settings_map_v2.tsv`；`ram` 区域不在本轮范围。

## 0. 一页纸

| 口径 | 数量 |
|---|---:|
| 门禁剩余（非 ram）站点 | 452 |
| 去重地址（v13） | 251 |
| **resolved（≥2 条独立证据且无冲突）** | **10** |
| candidate（单证据 / 通道冲突 / 同址碰撞） | 27 |
| open（本轮无候选达阈） | 214 |

| 区域 | 地址 | resolved | candidate | open |
|---|---:|---:|---:|---:|
| code | 138 | 10 | 25 | 103 |
| data | 31 | 0 | 2 | 29 |
| settings | 37 | 0 | 0 | 37 |
| postboot | 45 | 0 | 0 | 45 |


> resolved 拆分：**台账已有（快照过期）6 条**，**本轮真正新增 4 条**。
> ⚠ 另有 13 个站点 / 12 个地址**在当前台账下已经可 rewrite**，是 `rewrite_check.tsv` 快照过期（详见 §5b）；本轮的 251 个目标未剔除它们，但它们不需要新证据。

**一句话**：新手段里唯一稳定成立的是**三点链（m1）**与**邻锚定 delta（m4）**，两者都靠"预测 + 预测地址同址复核"凑到两条独立证据；**指令 token 近似检索（m2）**覆盖最广但单用精度不够，只能在同时有 reloc/caller 通道时用；**数据内容跨段检索（m3）**只救回 2 条（单证据，仍只能 candidate）。

## 1. 手段、判据与产出

| 手段 | 比较的是 | 覆盖地址数 | resolved | candidate | 判据 |
|---|---|---:|---:|---:|---|
| m1 三点链 | GX80→G9→GX9 两条腿都唯一，再用指令 token 对齐搬函数内偏移 | 16 | 4 | 12 | 两条腿任一多映射即放弃；对照集精确 39/40 |
| m2 指令 token 近似检索 | (insn.id, operand 类型) 5-gram 倒排 + difflib 相似度；独立通道 = BL/pool 字经台账换算后相等 | 14 | 2 | 12 | ratio≥0.90 且无同级对手（±0.02）才进候选 |
| m0 引用者孪生 | 反编译 C 里提到该地址的宿主函数（`out/ghidra/gx80/*.c`），看宿主是否已映射、再用孪生里的同形引用定位 | 3（全部自引用→0 可用） | 0 | 0 | 宿主未映射即不可用（见 §5 的覆盖数字） |
| m3 数据内容跨段检索 | GX80 数据字节 run 在 **GX9 全部 36 段**里的唯一 24B 匹配，再向前延伸 | 2 | 0 | 2 | 唯一且连续同字节 ≥32 |
| m4 邻锚定 delta | 按 v13 排序的已解地址做分段常数 delta 插值 | 7 | 6 | 1 | 左右锚点 delta 必须相等；留一法 10/10 |
| V 同址复核（验证器） | 在**预测地址本身**解 6 条指令：6/6 token 全等、地址类操作数经台账换算 0 冲突 | — | — | — | 与"整函数相似度"不同粒度，独立计一条 |

决策规则（fail-closed）：`channels = Σ方法独立通道 + (V ? 1 : 0)`；`channels ≥ 2` 且**候选地址唯一、无跨方法冲突、无同址碰撞** → `resolved`；`channels = 1` → `candidate`；否则 `open`。

## 2. 正例对照（把已解地址当"未知"重跑，可复算）

对照集 = 台账 `program_code` 且 `class ∈ {high, single}` 的地址。

**m2**：

| 判据 | n | 精确命中 | ±8B 内 | 精度 |
|---|---:|---:|---:|---:|
| ratio≥0.90（单通道） | 103 | 80 | 82 | 0.78 |
| ratio≥0.95（单通道） | 90 | 70 | 71 | 0.78 |
| reloc-operand≥1 且 0 冲突（单通道） | 59 | 43 | 43 | 0.73 |
| **m2 复合判决 resolved** | 51 | 46 | 46 | 0.90 |

→ 单靠相似度 ≤0.78，加上第二条独立通道后升到 0.90，这就是"单证据只能 candidate"的量化依据。

**m1（三点链）**：

| 腿的类别（GX80→G9 / G9→GX9） | n | 精确 | 精度 |
|---|---:|---:|---:|
| structural / structural | 7 | 7 | 1.00 |
| structural / token-exact | 1 | 1 | 1.00 |
| token-exact / byte-exact | 2 | 1 | 0.50 |
| token-exact / token-exact | 30 | 30 | 1.00 |
| **合计** | 40 | 39 | 0.97 |

**m4（邻锚定 delta）**：留一法 10 个可预测位置，精确 10/10。

交叉校验：m4 在目标集上 resolved 的 6 个 v13（`0x2d371c/20/24/30/34/38`）与上一轮 `reports/code-postboot-final.md` 判为 high 的"18 条指令逐条同一"块是**同一组地址**，但那条结论是逐字节比对得来的，m4 只用"邻锚点 delta + 同址窗口"，两条独立路径落点一致，可当 m4 的外部校验。
**m3（数据内容）**：31 个数据地址中 6 个在 GX9 某段找到 24B 前缀，2 个同时满足"唯一 + 连续 ≥32B + 前 64B 至少 12 种字节"（后者用来排除全零/页对齐这类无信息窗口）。

## 3. 正例（resolved）

### `0x2da914` → `0x40e5a64`（code，v12 `0x2da914`，1 处引用）

- 手段：`m1,m2`
- 证据：E1-seq(1.000); E2-reloc(2 agree); E5-local-align(46); M1-chain token-exact/token-exact; V-local-congruence
- 台账原判：`-`（原 gx9 `空`）→ 本轮新增
- 引用位置：src/cube.c:292

### `0x2fb77e` → `0x41f9d72`（code，v12 `0x2fb77e`，1 处引用）

- 手段：`m1,m2`
- 证据：E1-seq(0.994); E5-local-align(38); M1-chain structural/structural; V-local-congruence
- 台账原判：`-`（原 gx9 `空`）→ 本轮新增
- 引用位置：src/usbcam.h:206

### `0x2d371c` → `0x40896b8`（code，v12 `0x2d3670`，1 处引用）

- 手段：`m4`
- 证据：M4-delta 0x3db5f9c; ledger-agrees(gx9_addrmap_final, snapshot stale); V-local-congruence
- 台账原判：`high`（gx9 `0x040896b8`）→ **台账已有，快照过期**，本轮只是独立复核
- 引用位置：src/g9_night.c:40

## 4. 反例

### 反例 1：同址碰撞——`0x3af5b4` 与另一个地址都指向 `0x42d8ffa`

- 证据：E1-seq(0.941); E2-reloc(1 agree); E5-local-align(7) | collision: 2 targets claim 0x42d8ffa
- 为什么不能收：两个不同的 GX80 函数体在 GX9 里只剩一份实现时，token 相似度 0.941 + reloc 一致也**无法判断谁对应哪份**；fail-closed 下两条都降为 candidate，留给能拿到调用点/真机证据的人定夺。

### 反例 2：数据整表在 GX9 里不存在

- `0x59973c` 这类记录（stride 0x2a，本轮共 31 个数据地址）在 GX9 全部 36 个段里搜 24B 前缀：**25/31 完全 0 命中**。
- 0x66777777… 这种表头在 GX9 program 只命中一次（0x44cb4bc），后续字节全不同 → 不是"没找到"，是**这批表在 GX9 被重新生成**，按内容搬运必然错。

## 5. 剩下的为什么难（数字来自 `attack2.py probe`，可复算）

- **code**：138 个地址中 54 个落在 Ghidra 未识别区域（gap），84 个在函数内；函数内的这些，宿主函数在台账里 35 个是 REFUSE、3 个 medium、2 个已解 —— 也就是**引用者自己没解**，"引用者孪生倒推"这条路天然覆盖极低。
  另外：函数内地址里有 17/84 能在 GX9 找到任意 16B 原样子串 —— 字节层面基本不可对齐，这就是"整函数哈希/逐指令同一"命中率低的原因。
- **数据引用图（m0）**：反编译 C 里能追到引用者的目标只有 46/251，其中宿主函数已映射的仅 3 个，而"宿主是别的已解函数"的为 0 个 —— 0 条可倒推。这正是上一轮"literal-pool 归属"命中率 0 的同一堵墙：**引用者自己没解**。
- **postboot**：45 个地址里，pb1/multi-xmatch=1、pb1/no-xmatch=21、pb1/no-function=7、pb1/unique-xmatch=1、pb2/no-function=11、pb2/no-xmatch=4。即使函数级 xmatch 唯一，地址本身也多是**表项/补丁点**，不是函数入口，m1 的偏移搬运无意义（唯一 1 条还是 `tramp.S` 注释里的 GATE_ONLY 假阳性）。
- **settings**：37 个地址中 14 个在 `settings_map_v2` 里有块基址候选，其中 12 个候选地址确实以 32 位字形式出现在 GX9 program（说明块被引用），但**块内结构 0x3B0 vs GX80 0x1EE 已重排**，字段偏移不可沿用；要定单个字段只能真机单设置差分。

## 5b. 快照与台账不同步（**优先处理，不需要新证据**）

`build/gx9/rewrite_check.tsv` 是快照；用**当前** `out/gx9_port/gx9_addrmap_final.tsv` 在内存里重跑 `rewrite_gx9.Maps.resolve()`（不写任何文件），下面这些站点其实已经可 rewrite：

| v12 | v13 | 当前台账给出的 gx9 | 通道 | 引用位置 |
|---|---|---|---|---|
| `0x2d3670` | `0x2d371c` | `0x40896b8` | gx9_addrmap_final | src/g9_night.c:40 |
| `0x2d3674` | `0x2d3720` | `0x40896bc` | gx9_addrmap_final | src/g9_night.c:41 |
| `0x2d3678` | `0x2d3724` | `0x40896c0` | gx9_addrmap_final | src/g9_night.c:42 |
| `0x2d3684` | `0x2d3730` | `0x40896cc` | gx9_addrmap_final | src/g9_night.c:43 |
| `0x2d3688` | `0x2d3734` | `0x40896d0` | gx9_addrmap_final | src/g9_night.c:44 |
| `0x2d368c` | `0x2d3738` | `0x40896d4` | gx9_addrmap_final | src/g9_night.c:45 |
| `0x2d36c4` | `0x2d3770` | `0x4089714` | gx9_addrmap_final | src/g9_night.c:46 |
| `0x2d36c8` | `0x2d3774` | `0x4089718` | gx9_addrmap_final | src/g9_night.c:47 |
| `0x23200c` | `0x23208c` | `0x426eb4a` | gx9_addrmap_final | src/natmenu.c:28, src/natmenu.c:62 |
| `0x1651da` | `0x1651d2` | `0x41b5c12` | gx9_addrmap_final | src/tramp.S:6 |
| `0xe6842` | `0xe6842` | `0x403ee84` | gx9_addrmap_final | src/tramp.S:21 |
| `0x182408` | `0x182400` | `0x3f79462` | gx9_addrmap_final | src/tramp.S:51 |

共 **13 个站点 / 12 个地址**。也就是说重跑 `rewrite_gx9.py --check` 后门禁会直接少这一截——本轮的 attack 不应再把它们算作"待攻"。

## 6. 复算

```
cd nova-gx9
python port/gx9/attack2.py stats      # 目标盘点（区域/函数内/ gap）
python port/gx9/attack2.py m2 --eval  # m2 正例对照（精度表）
python port/gx9/attack2.py m1 --eval  # m1 三点链对照（按腿类别）
python port/gx9/attack2.py m4 --eval  # m4 留一法
python port/gx9/attack2.py all        # 全跑，重写 TSV + 本报告
```

## 7. 边界与交接

- 本轮**没有**修改 `repo/`、`build/gx9/tree`、`out/gx9_port/gx9_addrmap_final.tsv`；
  `out/literals_attack2.tsv` 只是提案，合流由 lead 决定。
- `resolved` 的 11 条建议 lead 优先复核；`candidate` 的 24 条请勿直接并表。
- 最值得继续的方向：**m1 三点链扩到 postboot/其它段**（G9 全解是现成的第三点，但只在 program 段跑过）+ **m2 的多拷贝消歧**（缺的是调用点证据，不是相似度）。
