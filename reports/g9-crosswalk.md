# G9 同代机型挖掘报告（g9-crosswalk）

> 2026-12-05 · 目标：从 **DC-G9（MC471）V2.7** 的公开产物里榨出函数级信息，为 **GX9（MC282）V1.5** 的 NOVA 移植服务。
> 上游工作副本：`../nova-work/g9`（= GitHub `flwrgirl/lumix-g9-firmware` 快照，MIT）。
> 本文每个数字后面都写了地址 / 命令 / 文件；能复跑。

---

## 0. 一句话结论

| 问题 | 答案 |
|---|---|
| G9 解出来了吗？ | **解出来了**。官方 `G9___V27.zip`（81,685,592 B）下载即命中上游 pin 的 SHA-256；仓库公开了 G9 的 key，**49/49 节**明文全部命中容器目录里的 SHA-256。**因此没有走 `Rzbck/OpenGH5` 那条退路**——拿到明文后它已无必要。 |
| G9 链接基址？ | **`0x060A0000`（实测，不是猜）**。三条独立证据见 §3。 |
| G9 与 GX9 匹配率？ | **24,571 / 38,549 = 63.7%** 的 G9 函数能给出 GX9 对应（byte-exact 3,939 + token-exact 11,763 + 结构/顺序 8,869）；callee 图一致率 **92.2%**。 |
| 261 个地址经 G9 桥接能多定多少？ | **净增 0 个**。直接 GX80↔GX9 已定 **55 个**精确地址；经 G9 只能定 **37 个**，且这 37 个**全部**与直接法给出同一个 GX9 地址（37/37 一致）。桥接的价值是**交叉验证**，不是覆盖率。 |
| 为什么？ | 代码级 GX9 更接近 **GX80**（24.1% 函数地址屏蔽后逐字节相同）而不是 G9（13.8%）。G9 是同一代**源码**、但用不同工具链重编译（31% token 序列完全相同、callee 一致率最高），字节层面反而离得远。NOVA 那 261 个是几十字节的内核封装，字节不同就用不上。 |

**顺带更正（与 lead 的情报一致、我先独立测出来）**：GX9 的链接基址是 **`0x03E80000`**，不是 `0x04000000`。所有历史 GX9 地址要 **−0x180000**。

---

## 1. G9 明文：怎么拿到的，凭什么是真的

上游仓库 `docs/format.md` 直接公开了 G9 的 key 与算法（这是本项目此前缺 GX9 key 时没人料到的一点）：

```text
key: e30b70e1bdc61dacc7057545d85d0b1d
cipher: 5-round AES-128-CBC（标准 key schedule 截到 5 轮）
IV: UPD 目录记录 +0x3C，每节独立；不去 padding
key 位于 program 文件偏移 0x009C8F10（= CPU 0x06A68F10，基址 0x060A0000）
```

取固件（Panasonic 全球下载页 → 许可页 → `share2` 下的 zip；URL 由 GX9 同类 URL 规律定位并用 HEAD 的 `Content-Length` 对上）：

```bash
curl -sSL -o G9___V27.zip \
  https://av.jpn.support.panasonic.com/support/share2/eww/com/dsc/fts/zip/G9___V27.zip
sha256sum G9___V27.zip
# 5fd2f5c212b5101dd25171e53cdb435b450db1869cf86a00aebe238c7b84445d
```

| 对象 | 字节 | SHA-256 | 与上游 pin 比对 |
|---|---:|---|---|
| `out/g9/inputs/G9___V27.zip` | 81,685,592 | `5fd2f5c2…7b84445d` | **完全一致** |
| `out/g9/inputs/G9___V27.bin` | 81,952,256 | `93169587…9e7c3` | **完全一致** |

两级验证（两个互相独立的实现）：

```bash
# ① 上游解码器：逐节校验目录里的 SHA-256
python ../nova-work/g9/tools/decode_g9_v27.py out/g9/inputs/G9___V27.zip --out out/g9/decoded
# -> {"verified_components": 49, ...}   用时 6.9 s

# ② 本项目自己的 kit（upd.py + aes5.py，和 GX80/GM5/GM1 同一条代码路径）
python out/g9/kit_crosscheck.py
# -> 49/49 sections reproduce the directory SHA-256
# -> all_identical_to_g9_repo_decoder: True   （逐字节相同）
```

结论：**G9 明文可信**——不是"看起来像代码"，是逐节 SHA-256 命中 + 两套独立实现互证。明文在 `out/g9/decoded/`（49 个文件，`00_loader1.bin` … `48_hr_c_ddr.bin`）。

> 附带确认 key 的落点：`out/g9/decoded/03_program.bin[0x9c8f10:0x9c8f20] == e30b70e1…`；
> 同理 GX9 的 key 在 `out/gx9_dec/03_program.bin[0x8d02c4]`（只此一处；值见 `secrets/`，报告不写片段）。两者都在 program 段内，规律一致。

---

## 2. G9 的其余可复用事实（已落 `out/g9/g9_facts.json`）

- 49 节：`loader1/2/3`、`program`(11.5 MB)、`postboot1..5`、`osdover`、`osddata`、`dtb/zimage/rootfs1/rootfs2`、`apu0_*`、`ipu_*`、`rc_*`、`nr_*`、`hm_*`/`hr_*` 等；45 节加密、4 节明文。
- **postboot 模块图**（来自 `evidence/native-ui-probe.json`，我做了落地验证）：
  `postboot1 ROM_base 0x6BA0000`、`postboot2 0x7020000`、`postboot3 0x7760000`、`postboot4 0x7780000`、`postboot5 0x77A0000`。
  验证：`0x06baa33a − 0x6ba0000 = 0xa33a`，该处字节 `10b5044640680828` 反汇编为
  `push {r4,lr}` / `mov r4,r0` / `ldr r0,[r0,#4]` / `cmp r0,#8`——合法 Thumb 函数入口；
  `0x6bae078` → `push.w {r4..lr}` / `sub sp,#0x20` / … / `blx 0x63f725c`，而 `0x63f725c` 正是上游 evidence 里记录的 native 基本块之一。**模块基址可用。**
- 5 个现成 Ghidra 脚本：`G9SeedProgram.java`（种子 `0x060a0000/4/8c`、`0x0659c2ac`）、`G9ExportLoader.java`（导出 `functions.tsv` + C 反编译）、`G9PackProgram.java`、`G9SeedLoader.java`（loader3 基址 0、字面量池 `0x488..0x4f3`）、`G9RetryFunction.java`（重试超时函数 `0x0618013c`）。**改地址即可指向 GX9 明文复用。**

---

## 3. 链接基址实测（三次独立测量，同一套判据）

判据只有两条，且都在已知答案上校准过：

1. **启动桩字面量**：loader3 里 `ldr pc,[pc,#imm]` 加载的是启动跳转目标（绝对地址）。
2. **函数指针普查**：把图片按候选基址 B 解释，统计"字面量池里的 32 位字恰好等于 `B + 某函数起点`（含 Thumb 位 −1）"的个数。只有一个 B 能让成百上千个代码指针落到真函数头上。

### 3.1 先校准：GX80 已知 `0x20000`

```
loader3: 0x4c  ldr pc,[pc,#0x32c] -> 字面量 @0x380 = 0x00020000   ✔ 与已知基址一致
普查：   base 0x20000 -> 831 个函数指针 ； runner-up 0x40000 -> 142，0x0 -> 58
```

方法在"已知答案"上完全命中，才有资格去测别人。

### 3.2 G9 = `0x060A0000`

```
loader3: 0x70  ldr pc,[pc,#0x410] -> 字面量 @0x488 = 0x060A0000
普查：   base 0x60a0000 -> 958 ； 0x6000000 -> 102 ； 0x6200000 -> 95 ； 0x6400000 -> 94
program 自身向量: 0x0  ldr pc,[pc,#0x74] -> 字面量 @0x7c = 0x0659c2ac
        该地址 - 0x60a0000 = 0x4fc2ac，反汇编为 b/push {r4,r5}/vmrs/str —— 合法 ARM 启动代码；
        0x20 处 bl 的目标 = 0x4fc334，与 0x4fc2ac 恰好差 0x88。
```

旁证（上游独立做的工作，不是我先看的）：`G9SeedProgram.java` 的种子列表就是
`{0x060a0000, 0x060a0004, 0x060a008c, 0x0659c2ac}`；`G9SeedLoader.java` 注释原文
*"Indirect ARM branch to 0x060A0000 via literal 0x488"*。两条与我的测量互相独立且一致。

### 3.3 GX9 = `0x03E80000`（修正）

```
loader3: 0x6c  ldr pc,[pc,#0x41c] -> 字面量 @0x490 = 0x03E80000
普查：   base 0x3e80000 -> 835 ； 0x4000000 -> 55 ； 0x3f00000 -> 180 ； 0x3f80000 -> 66
program 向量: @0x7c = 0x04327cb4；- 0x3e80000 = 0x4a7cb4，反汇编与 G9 的 0x4fc2ac
        指令序列完全相同（b / push {r4,r5} / vmrs / str），且 0x20 的 bl 目标同样差 0x88。
```

另用 lead 提供的 4 个公开 GX9 地址复核（取各地址前 8 字节在 `out/gx9_dec/03_program.bin` 里唯一命中）：

| 符号 | GX9 地址 | −0x3E80000 | 8 字节片段 | 全文件出现次数 |
|---|---|---|---|---|
| open | `0x0409a0a5` | `0x21a0a5` | `e9ff4f81b093460c` | 1 |
| read | `0x03fef621` | `0x16f621` | `e9ff4f83b09b465f` | 1 |
| close | `0x04098137` | `0x218137` | `e9f34f81b007464f` | 1 |
| ECDSA | `0x0402b82a` | `0x1ab82a` | `70b5bab01d461346` | 1 |

> 影响：此前所有按 `0x04000000` 算出的 GX9 地址都偏大 `0x180000`（例：旧表 `fs_read 0x4389bea` → 真值 `0x04209bea`）。本报告的 GX9 地址一律用 `0x03E80000`。

复跑：
```bash
python out/g9/base_test.py out/g9/decoded/03_program.bin \
  --bases 0x6000000,0x6080000,0x60a0000,0x60c0000,0x6100000,0x6200000,0x6400000,0x0,0x80000
python out/g9/base_test.py out/gx9_dec/03_program.bin \
  --bases 0x3e80000,0x3f00000,0x3f80000,0x4000000,0x4080000,0x0
```

---

## 4. 三方函数级比对

方法全部复用 `kit/`，没有另写匹配器：

- `kit/mapgen.py`：Thumb-2 线性扫描定函数边界 → 位置无关 token 归一化哈希（屏蔽立即数/分支目标/字面量）→ `high`（两侧唯一哈希）与字符串补证。
- `kit/bindiff.py`：`masked_anchor`（**地址屏蔽后逐字节相同**）、`profile`（callee / 非指针字面量 / 助记符直方图）、`match`（结构传播）、`align_by_order`（锚点间定序对齐）。
- 驱动：`out/g9/xwalk.py`（缓存扫描结果，按 class 落 TSV）。

### 4.1 总体匹配率

| 源 → 目标 | 源函数数 | 匹配对 | 比例 | byte-exact | token-exact | 结构/顺序 | callee 全一致率 |
|---|---:|---:|---:|---:|---:|---:|---:|
| GX80 → G9 | 42,791 | 15,897 | 37.2% | 1,583 | 7,218 | 7,096 | 88.3%（5,202/5,893） |
| **G9 → GX9** | 38,549 | **24,571** | **63.7%** | 3,939 | 11,763 | 8,869 | **92.2%**（9,955/10,799） |
| GX80 → GX9 | 42,791 | 27,992 | 65.4% | 9,178 | 10,722 | 8,092 | 89.2%（6,753/7,567） |

- `byte-exact`：函数字节在屏蔽镜像内绝对地址后逐字节相同（两侧唯一）——最强。
- `token-exact`：归一化 token 序列相同（指令条数、操作数形态、寄存器都相同，只有立即数不同）→ **函数内偏移可保留**。
- 所有 exact 对 **size 全部相等**（三对合计 44,403 个 exact 对里，size 不同的为 **0**），所以 token-exact 派生地址是站得住的。
- callee 一致率 = 已映射函数里"源函数的已映射 callee 集合 ⊆ 目标函数 callee 集合"的比例（`out/g9/callee_consistency.json`）。

### 4.2 一个反直觉但关键的事实：GX9 更像 GX80，不像 G9

用"全量、不要求唯一"的地址屏蔽后字节哈希统计（`out/g9/shared_function_bytes.json`）：

| 配对 | 共享函数哈希 | 覆盖源函数 | 占比 |
|---|---:|---:|---:|
| **GX80 ↔ GX9** | 9,467 | 10,306 | **24.1%**（GX80 侧） |
| G9 ↔ GX9 | 4,288 | 5,307 | 13.8%（G9 侧） |
| GX80 ↔ G9 | 1,874 | 2,642 | 6.2% |

同时 G9↔GX9 的 **token-exact 占比最高**（11,763/38,549 = 30.5%，对比 GX80 的 25.1%）、callee 一致率也最高（92.2%）。

解释：G9 与 GX9 是**同一代源码**（指令形态几乎一样），但 G9 V2.7（2022 年发布）用**更新的工具链重编译**，寄存器分配/指令选择变了 → token 相同、字节不同；GX9 与 GX80 的编译设置更接近（甚至同源派生）→ 字节相同。**对"几十字节的内核封装"来说，字节相同才有用**，这正是桥接失效的原因。

复跑：
```bash
python out/g9/xwalk.py prep     # 三镜像扫描（各 70~80 s），缓存到 out/g9/cache
python out/g9/xwalk.py rate     # 三对全量映射 + callee/结构/顺序，产出 out/g9/*_to_*.tsv
python out/g9/xwalk.py bridge   # 261 地址桥接，产出 out/g9/nova261_bridge.tsv
python out/g9/spotcheck.py      # 逐指令抽检
python out/g9/oracle.py         # 字符串留出 oracle + G9 函数表
```

### 4.3 逐指令抽检（不是只看比例）

`python out/g9/spotcheck.py` 的输出（三个镜像同一函数的 token 序列）：

```
NOVA 0x29744   GX80 28 B / G9 28 B / GX9 28 B
  tokens gx80==g9: True   g9==gx9: True   gx80==gx9: True
  sha1(tokens)=7e7f70f89742   ← 与旧 addrmap 里 bytes_v13 的 high 证据一致
NOVA 0x2ce18   GX80 38 B / G9 38 B / GX9 38 B
  tokens 三对全 True，sha1=b9d3666e72fc
NOVA 0x33c68   GX80 38 B / GX9 38 B（G9 侧未被映射到）
  tokens gx80==gx9: True
```

即：这些函数在 GX9 上是**同一条指令序列、同样的长度**，只有立即数/地址不同 → 函数内偏移可以原样搬。

---

## 5. 261 个 `program_code` 地址：桥接结果（净增益 0，但有交叉验证价值）

地址清单来源：`repo/developer/tools/port13/addrmap_v12_v13.tsv` 里 `region == program_code` 的行，共 **261** 个（GX80 V1.3 链接地址，`0x20bb2..0x434350`；kind 分布 `ref 77 / call 56 / fninfo 43 / call|ref 24 / patch 11 / …`）。

| 路径 | 给出精确 GX9 地址 | 只能定到函数 | 完全未定 |
|---|---:|---:|---:|
| **直接 GX80→GX9**（本次新跑） | **55**（byte-exact 1 + token-exact 54） | 54（仅靠定序对齐，弱） | 152 |
| **经 G9 桥接**（GX80→G9→GX9） | **37** | 36 | 188 |
| 两条路径并集 | **55** | — | — |

- 37 个桥接地址与直接法给出的 GX9 地址 **37/37 完全相同**（`out/g9/nova261_stats.json`：`both resolved=37, same GX9 address=37`）。
- **桥接独有 = 0**（`bridge resolved but direct did not: 0`）。
- 对照旧表 `out/gx9_port/gx9_addrmap.tsv`：这 261 个里只有 13 high + 9 medium，39 REFUSE + 200 缺行；本次直接法提到 55 精确 + 54 函数级。

桥接仍有两处**非地址**收益：

1. **给弱匹配加独立确认**：直接法那 54 个"只能定到函数（定序对齐）"的地址里，有 **25** 个经 G9 路径指向**同一个** GX9 函数，**0** 个矛盾 → 这 25 个可以从"弱"升到"双路径一致"。
2. **给未定地址线索**：152 个直接法定不了的地址里，有 **15** 个能拿到 G9 侧函数（例：`0x000f97a4 → G9 0x06261e3e`、`0x002849e2 → G9 0x06272a70`、`0x0002e53c → G9 0x063f68b4`），可作为人工复核的候选，但**没有地址**，不进映射表。

**结论：G9 不是 GX80→GX9 的有效桥。** 想要覆盖率，得走"GX80 明文 ↔ GX9 明文"的反编译级比对（G9 的脚本/流程可以照抄）。

---

## 6. 上游 `g9` 仓库：哪些能用、哪些没用

### 能拿来用的

| 资产 | 位置 | 用途 |
|---|---|---|
| G9 明文 49 节（含 program 11.5 MB） | `out/g9/decoded/` | 任何 G9 侧分析；已验证 |
| G9 函数表 38,549 条（地址/大小/body hash/字符串引用） | `out/g9/g9_functions.tsv` | 函数级指纹库（上游没发布，这是本项目自己生成的） |
| G9↔GX9 映射 24,571 对 | `out/g9/g9_to_gx9.tsv` | 反查"G9 某函数在 GX9 是哪一段"；将来做 G9/GX9 共用 feature |
| GX80↔G9 / GX80↔GX9 映射 | `out/g9/gx80_to_g9.tsv`、`out/g9/gx80_to_gx9.tsv` | 同上；GX9 那份是 261 桥接的基础 |
| postboot 模块图（ROM base） | `out/g9/g9_facts.json` | 定位 postboot 代码（已验证两个入口） |
| 5 个 Ghidra 脚本 + analyzeHeadless 命令 | `../nova-work/g9/tools/ghidra/`、`docs/ghidra.md` | 换 base/seed 直接指向 GX9 明文复用 |
| key/cipher/容器规格文档 | `../nova-work/g9/docs/format.md` | 5 轮 AES 的**第二份**独立佐证 |

### 没用的（对本任务）

| 项 | 原因 |
|---|---|
| 用 G9 桥 261 地址 | 净增 0（§5）；G9 与 GX9 字节级差异太大 |
| 上游的反编译 C / 符号名 / 函数哈希 | **没有发布**。`docs/verification.md` 明确把反编译产物、Ghidra 库列入"keep these files local"并写进 `.gitignore`。只有 24,628 这个函数计数和 4 个手工种子地址。 |
| G9 的 ECDSA 公钥 / 签名链 | 与 GX9 移植无关（GX9 有自己的） |
| G9 的 rootfs/zimage/dtb 内容 | 与 program 段函数映射无关（那是 Linux APU 侧） |

---

## 7. 交付物清单（`out/g9/`）

| 文件 | 内容 |
|---|---|
| `inputs/G9___V27.zip`、`inputs/G9___V27.bin` | 官方包 + 解包 BIN（hash 均与上游 pin 一致） |
| `decoded/00_loader1.bin … 48_hr_c_ddr.bin` | 49 节明文（逐节 SHA-256 命中） |
| `g9_facts.json` | 机型/固件/hash/key/base/模块图 —— 机器可读总账 |
| `g9_functions.tsv` | 38,549 个函数（addr/size/body_hash/strings） |
| `g9_to_gx9.tsv`（24,571）、`gx80_to_gx9.tsv`（27,992）、`gx80_to_g9.tsv`（15,897） | 三方映射，每行带 class/evidence/size |
| `nova261_bridge.tsv` | 261 个地址逐条：GX80 函数、G9 函数、GX9 函数/地址、class、直接法结果 |
| `pair_rates.json`、`nova261_stats.json`、`callee_consistency.json`、`shared_function_bytes.json`、`oracle_precision.json`、`kit_crosscheck.json` | 所有数字的机读证据 |
| `xwalk.py`、`base_test.py`、`measure_base.py`、`literal_census.py`、`kit_crosscheck.py`、`oracle.py`、`spotcheck.py` | 可复跑脚本 |

---

## 8. 已知限制（写清楚，不粉饰）

1. **函数边界是推断的**：Thumb-2 线性扫描（`kit/mapgen.scan_functions`）在数据岛上会多切、也会误并。G9 切出 38,549 个，上游 Ghidra 只认 24,628 个。误并的实证：GX80 里 42,791 个"函数"中有 **9 个 >64 KB**（最大 1.33 MB，是被当成函数的连续数据块），它们会虚增 `structural`（定序对齐）计数。对 261 个地址的影响可忽略——只有 **1 个**（`0x60000`，落在 0x4d75c 的伪函数里）。两侧用**同一套**扫描，所以映射比较公平，但绝对数不能当"函数个数"引用。
2. **字符串 oracle 在这三对镜像上样本太小**：`out/g9/oracle_precision.json` 只有 30/39/21 个可检样本（因为镜像里通过字面量池引用字符串的函数极少，GX9 只有 185 个函数带字符串引用）。所以**没用** mapgen 的 hold-out 精度作为主证据，改用 callee 一致率 + 37/37 双路径一致 + 逐指令抽检。
3. **`structural`（定序对齐）是弱证据**：占 G9→GX9 的 8,844 条。它假设链接器保留函数顺序；本报告在所有"可用地址"的判定里**只用 byte-exact / token-exact**，定序对齐只用来给候选、并明确标注。
4. **token-exact 派生函数内地址的前提**：token 序列相同 ⇒ 指令长度序列相同 ⇒ 偏移可搬。本报告已验证所有 exact 对 size 完全相等；但若某函数内部有 inline 数据或 `adr` 跨越，仍需人工看一眼（本报告对 261 只用"地址落在函数内且该函数 exact"这一条）。
5. **G9 版本**：解的是 V2.7（上游唯一 pin 过的版本）。若换 G9 其它版本，key 可能不同（key 在 program 内，随版本变）。

---

## 9. 下一步建议（按性价比）

1. **放弃 G9 桥接，转"双明文反编译比对"**：现在 GX80 与 GX9 明文都在手上，用 G9 仓库那套 Ghidra 流程（`G9SeedProgram`/`G9ExportLoader` 改 base 为 `0x20000` / `0x03E80000`）导出两份 C，再做调用图 + 字符串 + 常量表比对。这是解决剩余 152 个未定地址的正路。
2. **先拿 25 个"双路径一致"的地址当校准集**：这 25 个同时被 GX80↔GX9 定序对齐和经 G9 的路径确认，可作为新判据的回归样本（真值已知、不花钱）。
3. **修正历史 GX9 地址**：所有按 `0x04000000` 写下的 GX9 地址一律 `−0x180000`；`reports/gx9-mapping-status.md` §3.5 那张表需要重算（`fs_read` 等 8 个）。
4. **G9 侧的现成收益**：`out/g9/g9_functions.tsv` + `g9_to_gx9.tsv` 已可当"G9↔GX9 函数指纹库"。若将来要出 G9 版 NOVA，这一步等于省掉最贵的对齐工作。
5. 想进一步压 G9 桥的极限（不建议）：可以试"跨代 token 匹配 + callee 传播"跑满 261，但按 §4.2 的字节差异，预期收益仍是个位数。

---

## 10. 证据索引（数字 → 出处）

| 结论 | 证据文件 | 复跑命令 |
|---|---|---|
| G9 包/BIN 与上游 pin 一致 | `g9_facts.json:source`；`sha256sum` 输出 | `sha256sum out/g9/inputs/G9___V27.*` |
| 49/49 节明文 | `kit_crosscheck.json`；上游 `decode_g9_v27.py` 输出 | `python out/g9/kit_crosscheck.py` |
| G9 base `0x060A0000` | §3.2 的三条证据 | `python out/g9/base_test.py out/g9/decoded/03_program.bin --bases …` |
| GX9 base `0x03E80000` | §3.3 | `python out/g9/base_test.py out/gx9_dec/03_program.bin --bases …` |
| 三对匹配率 | `pair_rates.json`、`*_to_*.tsv` | `python out/g9/xwalk.py rate` |
| callee 一致率 | `callee_consistency.json` | 见 `out/g9/xwalk.py` 同口径脚本 |
| 共享字节函数占比 | `shared_function_bytes.json` | 同上 |
| 261 桥接逐条 | `nova261_bridge.tsv`、`nova261_stats.json` | `python out/g9/xwalk.py bridge` |
| 逐指令抽检 | §4.3 输出 | `python out/g9/spotcheck.py` |
| G9 模块基址 | `g9_facts.json:module_map…`；上游 `evidence/native-ui-probe.json` | 见 §2 |
