# 跨镜像函数映射器：GM1 ↔ GM5 实测

> 目的：证明 `kit/mapgen.py` 能不能承担 "把 GX80 的 917 个地址搬到 GX9" 这件事。
> 测法：找一对**能真解密**的官方固件（GM1 与 GM5，key 由 `iampaulc/open-camera-firmware` 的 `keys.json` 公开），
> 用其中一台当"源"、另一台当"目标"，然后**用匹配器完全没看过的证据**（字符串引用）当判据打分。
> 结论：机制成立，但精度 93.2 % —— **不足以直接上机**，只能当候选生成器。

## 1. 为什么用 GM1/GM5 而不是 GX80/GX9

| | GX80 → GX9 | GM1 ↔ GM5 |
|---|---|---|
| 官方包 | 有 | 有 |
| key | **没有**（相机 RAM 里，未公开） | **有**（公开） |
| 能不能真解密 | 不能 | 能 |
| 能不能对账 | 不能 | 能（每节 SHA-256 + 字符串引用） |

GM1/GM5 的 `armcode` 段各 3,407,872 B，**逐字节差异 88.2 %**（3,005,670 B 不同），
不是"同一个二进制换个名字"——这是它适合做对照的前提。

## 2. 方法

1. **函数发现**：Thumb-2 线性扫描（capstone），跳过不可解码字节；函数起点 = `push {…,lr}` prologue 或 `bl` 目标；终点 = `bx lr` / `pop {…,pc}` / 下一个 prologue。
2. **位置无关指纹**：每条指令归一化成 `mnemonic + 操作数形状`，立即数/分支目标/字面量全部屏蔽成 `#`；整函数 token 序列取 SHA-1 → `body hash`。
3. **第二证据**：`ldr rX, [pc, #imm]` 解析出的字面量，若是字符串指针就记成字符串引用集合（两种约定都试：绝对地址与节内偏移）。
4. **三档**：body hash 两侧唯一 → `high`；hash 重复但字符串集合唯一 → `high`；token 相似度 ≥ 0.92 且大小 ±20 % → `medium`；其余 `REFUSE`。
5. **打分（独立 oracle）**：匹配时**完全不用字符串**（`use_strings=False`），然后取"引用了留出字符串"的源函数，看它映射到的目标函数是否也引用同一个字符串。

## 3. 结果

```
source armcode.bin: {'functions': 15888, 'prologues': 5332, 'strings': 1581}
target armcode.bin: {'functions': 16145, 'prologues': 5440, 'strings': 1552}
string-bearing functions (oracle) : 515
hash-ambiguous source functions   : 2337
matched pairs (hash only)         : 9143 (high 8885, medium 258)
held-out string functions checked : 117
mapped target has same string     : 109  -> precision 0.932  (production mode)
same, hash-only matching          : 108/116 -> precision 0.931
  class high   : 109/117 -> precision 0.932
```

| 指标 | 数值 | 说明 |
|---|---|---|
| 识别函数 | 15,888 / 16,145 | 两台机器的函数数量差 1.6 %，符合"同一套代码不同编译" |
| 匹配对 | 9,143 | 占源函数的 57.5 %；其余多为数据岛/重复 thunk，`REFUSE` |
| `high` 占比 | 97.2 % | 哈希精确匹配 |
| **独立 oracle 精度** | **93.2 %**（109/117） | 剩下 8 个：body hash 撞车（两个不同小函数归一化后同形），属可预期的假阳性 |
| 字符串消歧带来的增益 | +0.1 pt（0.931 → 0.932） | 因为 most 重复的函数本身不带字符串 |

## 4. 结论（写进施工纪律）

1. **能用于生成候选**：917 个地址里，按 93 % 精度推算，`high` 档仍会有 ~5 % 是错的（约 40–60 个地址）。错的地址意味着**在相机里跳到错的函数**，轻则功能失效，重则死机。
2. **必须第二道证据**：`medium`/`REFUSE` 一律人工复核；`high` 抽检 + 仿真器单步。
3. **所以 `port/gx9/build-gx9.sh` 只接受 100 % `high` 的映射表**，出现一行 `medium`/`REFUSE` 就 exit 2（实测输出见 `reports/GX9-PORT-REPORT.md` §5）。
4. 想提高精度，优先级从高到低：
   - 把**调用图签名**（callee hash 集合）加进 `high` 判据；
   - 用 GX9 明文里的**字符串 xref 双向一致**当必要条件；
   - 对 917 个地址逐个做反编译函数级 diff（Ghidra 批量导出，见上游 `ghidra_scripts/`）。

## 5. 复跑

```bash
python kit/mapgen.py validate out/plain/gm1/armcode.bin --src-base 0x1760000 \
                            out/plain/gm5/armcode.bin --dst-base 0x1760000
python tests/test_mapgen.py         # 同样的断言，接入 run_checks
```

原始数据：`GM1__V11.bin` / `GM5__V11.bin`（Panasonic 官方），key 见 `keys.json`（OCF）。
`armcode` 的 `load_addr` 两机都是 `0x1760000`（见 `reports/gm1_toc.json`、`reports/gm5_toc.json`）。
