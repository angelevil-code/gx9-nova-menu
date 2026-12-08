# 台账清扫报告（ledger-sweep）— 9 条 open 项的离线结论

> 2026-12-07 00:25 · 执行者：子 agent `ledger-sweep`（只读 `repo/`，**未改 `_todo.json`**）
> 起点：`python tests/todo_gate.py` → open = **T65 T109 T142 T143 T144 T145 T149 T150 T151**（9 条，与任务描述一致）
> 所有结论只基于工作区已有产物 + 本次新写的可复现脚本；每条都给命令。脚本一律放在 `out/sweep/`，
> 只读输入是 `out/gx9_dec/`、`out/ghidra/`、`out/gx9_port/`、`out/equiv_batch/`、`build/gx9/tree*`。

## 0. 一页纸

| 项 | 判定 | 一句话 | 能否 `--done` |
|---|---|---|---|
| **T65** 画幅字↔档位 | 需上机 | 5+2 个地址在**任何已解密段里都没有绝对字面量**（唯一命中是代码字节巧合），静态无法枚举取值；位置复核仍在 | ❌ 留 open |
| **T109** RAM dump 20 块 | **离线可收** | 载荷 20/20 块 + 真机 20 块 dump **已经在工作区**（`out/ramdump/GX9RAM_full.BIN`），20/20 与 plan 全等、大小公式精确；只剩 `analyze_ramdump.py:261` 的 `assert 13` 是旧的 | ✅ 建议关 |
| **T142** postboot 载入表进 map | **离线可收** | 5 条记录 size 5/5、src 连续 4/4；新增审计：**39/39 已定 postboot 行全部落在本表窗口内，0 越界**；`loadtable:high` 已并入 map 两行基址 | ✅ 建议关 |
| **T143** expo.c LVM 组 5 站点 | 4/5 可离线，剩 1 站点无解 | 4 个站点已按镜像字节移植（patch 44，`verify_t57.py` PASS、11/12 site match）；`0x00280a00` 的宿主函数不在 261 依赖集里 → 无 GX9 孪生可指 | ⚠️ 建议**改口径**后关/或留 |
| **T144** WTAB_LO/HI | **离线可收** | **WTAB_LO=0x04a23e98 / WTAB_HI=0x04a262e0，哨兵值 0x76**：62/62 kind 组同序、387 条×24 B、`fw_ok()` 5 条门在镜像上全 true；补丁已编译 0 error | ✅ 建议关 |
| **T145** 4K 时序 mode 9→4 | **离线可收** | mode=4 的正确性**不依赖 T58**：同一张表写进 slot 33 的 driver 是 `0x40000024`，而 `verify_t58.py` 复算出 GX80 mode 9 ↔ GX9 mode 4（12/12 对，0 对保值）；patch 45 + 一致性检查 PASS | ✅ 建议关 |
| **T149** 56 条非函数入口 | **离线可收（定性）** | 分类复核为 35 exact / 24 patch-site / 30 空洞 / 2 边界；**24 个 patch site 里 19 个的宿主函数根本不在 map 里**（3 个宿主是 REFUSE，1 个是 override 非地址，1 个给出 6 指令窗口候选）→ 静态方法无效的**根因**是宿主函数未解，不是 patch-site 判据 | ✅ 建议关 |
| **T150** 多对一 + 3 candidate | **离线可收** | ICF 判据落地：`0x0403b572` 3 行**全保留**（三源逐条同构）；`0x040b1c70` 确认 1 行、降级 1 行；`0x042d8ffa`/`0x042de734` 的 9 行**源两两不同 → 不是 ICF**，全部建议降 candidate；3 条 code candidate **0 条可升**（严格同构 0.52–0.54、逐字节相同 1–3 条） | ✅ 建议关（附 delta） |
| **T151** 8 条 RAM 三角候选 | 需上机 | 真机 20 块 dump **已经有了**，8 个候选地址全部在 dump 覆盖内；身份仍差一次“状态变化前后对比”。本轮给出 8 个字基线值 | ❌ 留 open |

**可以直接关**：T109、T142、T144、T145、T149、T150（**6 条**）。
**T143** 建议按“4/5 已搬、剩 1 站点需宿主函数”改口径后关，或保留但把 blocker 缩到 1 条。
**必须上机**：T65、T151（两条都能用**同一次** 20 块 dump 顺带推进）。

---

## T109 — 扩展 RAM dump 到 20 块 7.87 MiB

**结论：离线可收。** 载荷和真机 dump 都已在工作区；缺的只是“20 块版”的解析核验（旧解析器硬编码 13 块）。

**证据**

```bash
cd D:/deepseek-harness/default-workspace/nova-gx9
export PYTHONIOENCODING=utf-8
python out/sweep/t109_ram_dump_check.py
```

输出（`out/sweep/t109_check.log`）：

```
payload out/GX9LDR_RAM2.BIN: 360 B
plan: 20 blocks, 8253440 B = 7.87 MiB
dump out/ramdump/GX9RAM_full.BIN: 8253616 B, magic b'GXRM', v1, count 20, parsed to 8253616
  20-byte (addr,len) pairs present in the payload binary: 20/20
  dump blocks identical to the plan: 20/20
  file size == 16 + 8*20 + sum(len) = 8253616: True

7 new ranges versus the 13-block run (GX9RAM.BIN): 7
   0x03e00000 .. 0x03ea2400  (664576 B)
   0x05c00000 .. 0x05eb0000  (2818048 B)
   0x05f00000 .. 0x06000000  (1048576 B)
   0x06000000 .. 0x0612b000  (1224704 B)
   0x0613c400 .. 0x061fdc00  (792576 B)
   0x0621a400 .. 0x06292c00  (493568 B)
   0x06294000 .. 0x0634fc00  (769024 B)
```

- 定义 20 块的源：`port/gx9/payload_ramdump2.c:19-40`（`PLAN[]`，20 条，合计 8,253,440 B = **7.87 MiB**，与台账标题一致）。
- 载荷：`out/GX9LDR_RAM2.BIN`（360 B）里 20/20 个 `(addr,len)` 8 字节对逐字节存在。
- 真机产物：`out/ramdump/GX9RAM_full.BIN`（8,253,616 B，`count=20`），块表与 plan **20/20 全等**，文件长 = `16 + 8*20 + 8253440` 精确成立。
- 旧 13 块版：`port/gx9/payload_ramdump.c`、`out/ramdump/GX9RAM.BIN`（442,488 B，count=13）→ 新增正好 7 个区间。

**唯一遗留（不影响结论）**：`port/gx9/analyze_ramdump.py:261` 仍写 `assert len(dump['blocks']) == 13`，
所以旧解析器打不开 20 块 dump；解析逻辑本身是块数通用的（本报告脚本用同一格式解析成功）。修法：把断言改成
`>= 13` 或用 `--expect 20`。

**建议的 `--done` 证据串**
`out/sweep/t109_ram_dump_check.py + out/sweep/t109_check.log：out/GX9LDR_RAM2.BIN 360 B 载荷含 20/20 个 (addr,len) 对，out/ramdump/GX9RAM_full.BIN 20 块与 payload_ramdump2.c 的 PLAN 20/20 全等、大小 16+8*20+8253440=8253616 精确，7 个新区间已列出；仅 analyze_ramdump.py:261 的 assert 13 待改`

---

## T142 — 把 `program+0x7A2038` 的 postboot 装载表（5 条记录）纳入地址映射证据

**结论：离线可收。** 原报告的五条记录复核通过，并**新增一条独立审计**：39 条已定 postboot 行全部落在本表推出的窗口内。

**证据**

```bash
python out/sweep/t142_loadtable.py
```

```
table @ 0x4622038: 5 records
  rec1: src=0x40000000 run=0x047f0000 size=0x440000
  rec2: src=0x40440000 run=0x04c30000 size=0x740000
  rec3: src=0x40b80000 run=0x05370000 size=0x20000
  rec4: src=0x40ba0000 run=0x05390000 size=0x20000
  rec5: src=0x40bc0000 run=0x053b0000 size=0x1c0000
size 5/5 equal to decrypted section length: 5/5
src[i+1]==src[i]+size[i]: 4/4
run==run2 for all 5: True
determined postboot rows inside their window: 39/39  per region
  {'postboot1': {'inside': 36, 'outside': 0}, 'postboot2': {'inside': 3, 'outside': 0}}
  violations []
```

- 输入：`out/gx9_dec/03_program.bin` off `0x7A2038`；`out/gx9_dec/05..09_postboot*.bin` 文件长度。
- 窗口（本表推出）：pb1 `0x047f0000..0x04c30000`、pb2 `0x04c30000..0x05370000`、pb3 `0x05370000..0x05390000`、
  pb4 `0x05390000..0x053b0000`、pb5 `0x053b0000..0x05570000`。
- **39/39** 条 `class∈{high,medium}` 的 postboot 行都落在自己 region 的窗口内，0 越界
  → 这是对 postboot 桶“绝对地址”的独立交叉验证（Ghidra 的 pb1/pb2 基址就是 run 地址，基址错一条就会整桶越界）。
- 已把 `loadtable:high` 通道并入 map 的两行基址（`out/gx9_port/gx9_addrmap_final.tsv:423,482`），
  用 `python out/sweep/merge_t142_delta.py out/sweep/t142_delta.tsv --write` 可复现；diff 只有 2 行；
  **M2 计数不变**（`python port/gx9/verify.py --no-suite` → `M2 343/917`，与改前相同；344 是旧基线，见 §附注）。
- 三块“无依赖行”的区间（pb3/pb4/pb5）只作为窗口证据写进 `out/sweep/t142_delta.tsv` 的 `class=info` 行，
  **不进 917 分母**（避免虚增）。

**建议的 `--done` 证据串**
`out/sweep/t142_loadtable.py + out/sweep/t142_loadtable.json：program+0x7A2038 五条记录 size 5/5 与解密节长度全等、src[i+1]==src[i]+size[i] 4/4、run==run2 5/5；新增审计 39/39 已定 postboot 行落在本表窗口内 0 越界；loadtable:high 已并入 map 两行基址（M2 计数不变 343/917）`

---

## T143 — expo.c LVM 组仍有 5 个 GX80 v1.2 站点未搬

**结论：4/5 可离线搬完并验证；第 5 个站点离线无解。** 组仍 fail-closed（这是**正确**状态），blocker 从 5 条缩到 1 条。

**证据 A — 4 个站点按镜像字节移植（patch 44）**

新补丁 `port/gx9/patches/44-expo-pfw-gx9-sites.patch.proposed`（`.proposed`，`apply_patches.sh` 不会自动取）：

| 站点（原 GX80） | 改为 GX9 | 依据（从 `out/gx9_dec/03_program.bin` 读） |
|---|---|---|
| `0x006b5a28` val `{0x21}` | `0x0467d014` orig `0x1f` → val `0x21` | 镜像 `0x0467d014=0x1f`(=31)，写 33 |
| `0x006b5a2c` | `0x0467d018` orig `0x1e` → val `0x18` | 镜像 `0x0467d018=0x1e`(=30)，写 24 |
| `0x04682a3c` orig `0x0a` | orig 改 `0x0b` | 镜像 `0x04682a3c=0x0b`（GX80 v1.2 是 0x0a） |
| `0x04682a44` orig `94 97 6b 00` | orig 改 `b8 1c 68 04` | 镜像 `0x04682a44=0x04681cb8` |
| `c24_set`/`c24_fw_raw` 的 `p_peek32(0x04682a48)!=0x0a` | `!=0x0b` | 镜像 `0x04682a48=0x0b` |

验证（把 44 打到 `build/gx9/tree_cfg` 后跑项目自带验收，跑完**已还原**）：

```bash
cd build/gx9/tree_cfg
patch -p1 --dry-run < ../../../port/gx9/patches/44-expo-pfw-gx9-sites.patch.proposed   # checking file src/expo.c
patch -p1          < ../../../port/gx9/patches/44-expo-pfw-gx9-sites.patch.proposed
cd ../.. && python out/config-fixes/verify_t57.py                                     # PASS, 11/12
cd build/gx9/tree_cfg && patch -p1 -R --silent < ../../../port/gx9/patches/44-expo-pfw-gx9-sites.patch.proposed
```

`out/sweep/t143_verify_t57_ported.log` 关键行：

```
kind   n   address          expected (orig)        image now              verdict
code   2   0x00280a00  0b20                  -                     NOT A GX9 SECTION (still v1.2)
data   4   0x0467d014  1f000000              1f000000              match
data   4   0x0467d018  1e000000              1e000000              match
...（其余 9 条全 match）
4) apply the sites that match, in table order (the c24_set() order), to a copy:
   11/12 sites would be written; 1 blocked by the unported sites above
   slot 33 after = ('0x9', '0x18', '0x95e', '0x3', '0x1', '0x40000024')
   expected      = ('0x9', '0x18', '0x95e', '0x3', '0x1', '0x40000024')
   slot 35 before/after = 0x4000000a ... UNCHANGED
PASS: slot 33 sites verified against the image; slot 35 and every readout row untouched
```

**证据 B — 第 5 个站点 `0x00280a00` 为什么搬不了**

`{ 0x00280a00, 2, 1, {0x0b,0x20}, {0x0d,0x20} }` 是 GX80 v1.2 的 **2 字节代码补丁**（把一个“camera id”返回值 0x0b 改成 0x0d）。
- 它的宿主函数 = GX80 v1.3 `0x002809b2`（316 B，`push {r4-r7,lr}` + `tbb [pc,ip]` 7 路分发），
  但 **该函数不在 map 里**（不是 NOVA 的 261 个依赖地址之一，压根没有行）→ 没有可用的 GX9 孪生地址。
- 直接证据：
  ```bash
  python - <<'PY'
  import json,bisect
  f=json.load(open('out/ghidra/gx80/functions.json'))['functions']
  e=[x for x in f if int(x['addr'],16)==0x2809b2][0]; print(e['addr'],e['size'])
  PY
  # 0x002809b2 316  →  out/gx9_port/gx9_addrmap_final.tsv 中查不到 v12/v13 = 0x2809b2 的行
  ```
- 而 v1.2 → v1.3 这一行本身已经变过：v1.2 的 `0x280a00` 是 `movs r0,#0xb`，v1.3 同址是 `movs r0,#0`（字节 `0b 20` → `00 20`），
  所以连“GX80 v1.3 的对应站点”都不是同一个常数 → 不能靠逐版本对齐搬。
- **需要什么才能定**：① 先把这个 316 B 函数解出来（它不在 261 里，需要额外通道：调用边/字符串/或真机差分）；
  ② 或真机差分：改档位时观察该返回值如何被消费。**都不要硬猜**——写错 2 字节就是代码补丁。

**建议的 `--done` 证据串（若 lead 接受“4/5 已搬 + 1 条明确的 blocker”）**
`port/gx9/patches/44-expo-pfw-gx9-sites.patch.proposed + out/sweep/t143_verify_t57_ported.log：4 个站点按 GX9 镜像字节移植（0x0467d014=0x1f→0x21、0x0467d018=0x1e→0x18、0x04682a3c stock 0x0b、0x04682a44 stock 0x04681cb8、终结检查 0x0b），verify_t57.py PASS 11/12；剩 0x00280a00 宿主 0x002809b2 不在 map 且 v1.2→v1.3 常数已变（0x0b→0x00），无 GX9 孪生可指，需新通道或真机差分`

---

## T144 — theme2 `fw_ok()` 门：WTAB_LO / WTAB_HI

**结论：离线可收。定位成功，且 `fw_ok()` 的 5 条检查在镜像上全部为真。**

| 量 | GX80 v1.3（`repo/developer/src/theme2.c`） | **GX9 V1.5（本次定位）** |
|---|---|---|
| WTAB_LO | `0x00b24218`，首 u32 = 9 | **`0x04a23e98`**，首 u32 = 9 |
| WTAB_HI | `0x00b260d8`，u32 = 0x6e | **`0x04a262e0`**，u32 = **0x76** |
| 记录 | 328 × 24 B，62 个 kind 组，末组 kind 0x6d | 387 × 24 B，**62/62 组同序** + 7 个 GX9 新组（kind 110..116，各 7 条） |
| 哨兵 | 紧邻下一张表的首 kind = 0x6e | 下一张表首 kind = **0x76**（kind 编号整体 +8，因为新增 0x6e..0x74 七组） |

**证据**

```bash
python out/sweep/t144_widget_table.py     # 约 1 秒
```

```
GX80 table 0xb24218..0xb260d8: 328 recs, first kind 9, last kind 109, 62 groups, peek32(HI)=0x6e
GX9  table 0x4a23e98..0x4a262e0: 387 recs, first kind 9, last kind 109, 69 groups, peek32(HI)=0x76
kind order identical after dropping GX9-only kinds: True
  (count deltas: kind 9 +1, 10 +1, 11 +1, 8 +1, 21 +1, 22 +1, 23 +1, 71 +1, 72 +1, 109 +1)
next-table record: gx80 ['0x6e','0x0','0x3','0x41fd6','0x10001','0x1']
               -> gx9  ['0x76','0x0','0x3','0x429b3','0x10001','0x1']  fields(1,2,4,5)==[True,True,True,True]
fw_ok rehearsal on image bytes: {...six checks...} => all_pass True
  raw: {'PAL_DESC+4':'0x467b88c','PAL_DESC+8':'0x170'(=368),'PAL_SRC+4':'0xff010101',
        'PAL_SRC+8':'0xffffffff','WTAB_LO':'0x9','WTAB_HI':'0x76'}
old map value at 0x04a23e08 = 0x75 (6 records before the real LO)
```

- 旧 map 的 `0x04a23e08` 落在**前一张 kind-0x75 表里**（差 −0x90 = 6 条记录），所以那里读 117 ≠ 9
  → 这解释了 §1.6 的“地址/结构存疑”，不是结构不同，是**地址偏了 6 条**。
- 补丁：`port/gx9/patches/43-theme2-wtab-gx9.patch.proposed`（`.proposed`：它会让门放行、theme2 组开始写 widget 表，
  属功能决策，留 lead 拍板）。编译验证（在 `build/gx9/tree` 上打→编译→**已还原**）：

```bash
cd build/gx9/tree && patch -p1 --dry-run < ../../../port/gx9/patches/43-theme2-wtab-gx9.patch.proposed
#   checking file src/theme2.c   (ok)
clang --target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft -O2 ... -c src/theme2.c -o out/sweep/tmp/theme2.o
#   exit 0，无 warning/error，产物 134,720 B（out/sweep/t144_theme2_compile.log）
patch -p1 -R ...   # 还原，树仍是 fail-closed（WTAB_LO 0x04a23e08 / WTAB_HI 0x00b260d8）
```

**建议的 `--done` 证据串**
`out/sweep/t144_widget_table.py + out/sweep/t144_widget_table.json：GX9 widget 表 = 0x04a23e98..0x04a262e0（387×24 B），62/62 kind 组与 GX80 同序 + 7 个 GX9 新组，peek32(LO)=9、peek32(HI)=0x76（GX80 的 0x6e 整体 +8）；旧 map 的 0x04a23e08 偏 -0x90（落在前一张 kind-0x75 表）；fw_ok() 5 条门在镜像上实测全 true；补丁 43-theme2-wtab-gx9.patch.proposed 编译 0 error 且树已还原`

---

## T145 — 4K 时序 mode 9→4

**结论：离线可收，且 mode=4 不依赖 T58。** 判据不是“行身份”，而是**同一张表写进 slot 的 driver id**。

**证据 A — 配对表（项目自带脚本复算，只用两张镜像）**

```bash
python out/config-fixes/verify_t58.py | sed -n '38,55p'
```

```
   GX80 mode 9    -> GX9 mode 4      (same 0x4xxxxxxx driver id 0x40000024)
   GX80 mode 9    -> GX9 mode 4      (same 0x4xxxxxxx driver id 0x40000025)
   mode ids that kept their value: 0/12
```

**证据 B — 一致性检查（脚本自带：把 44+45 打到 `expo.c` 的**临时副本**上，不碰工作树）**

```bash
python out/sweep/t145_mode4_check.py
```

```
slot 33 after the table: mode=0x4 nominal=0x18 fps=0x95e driver=0x40000024
A) stock slots carrying driver 0x40000024: [(31, '0x4'), (33, '0x4')]
   -> every stock slot with this driver uses mode 4; slot 33 uses 4 -> OK
B) new timing row mode = 4, slot mode = 4 -> OK
C) every site that claims a GX9 address is inside the image and still stock: True
PASS: mode 4 is consistent with the driver the same table writes
```

- 补丁 `port/gx9/patches/45-expo-pfw-mode4.patch.proposed`（**依赖 44 先应用**）：只改两个 `val`
  ——`0x0467d244`（slot 33 的 sensor mode）与 `0x04682a3c`（新时序行的 mode）都从 9 改 4。
  两处必须一起改，否则固件用 mode 9 去找刚用 mode 4 建出来的行，必然查不到。
- **一个必然的副作用**：`out/config-fixes/verify_t57.py` 里的
  `want = (9, 24, 2398, 3, 1, 0x40000024)` 是 T145 之前的旧期望，应用 45 后必须改成 `(4, 24, …)`，
  否则该脚本报 `FAIL: slot33 tuple`（我**没有**去改这个验收脚本，保持它的独立性）。
- `c24_fw_raw()` 的 `m={1,0,0,0}` 实验变体没动（§2.8 已注明是实验分支）。

**建议的 `--done` 证据串**
`port/gx9/patches/45-expo-pfw-mode4.patch.proposed + out/sweep/t145_mode4_check.py：slot 33 的 driver 0x40000024 在 stock 表里只出现在 mode 4 的 slot 31；verify_t58.py 复算 GX80 mode9↔GX9 mode4 12/12；patch 44+45 后 slot 33=(4,24,2398,3,1,0x40000024)、新时序行 mode=4，检查 PASS（verify_t57.py 的 want 需同步改为 mode 4）`

---

## T149 — 91 条未解里 56 条不是函数入口

**结论：离线可收（定性 + 根因定位）。** 分类复核通过，并且**查清了“为什么任何静态匹配器对这批都无效”**：
不是 patch-site 判据缺失，而是**24 个 patch site 里 19 个的宿主函数根本不在 map 里**。

**证据**

```bash
python out/sweep/t149_patchsites.py     # 91 条逐条，约 20 s
```

```
91 addresses: gap=30, exact=35, containing=24, boundary=2
containing(24) blockers: {'enclosing fn has no map row': 19, 'enclosing row REFUSE': 3,
                          'enclosing row mapped, site candidate': 1, 'not an address (override)': 1}
located (>=8-insn, unique) 0, candidate (4-7 insn) 1, override 1, no site 90
```

逐条产物：`out/sweep/t149_patchsites.tsv`（每行给 v13、kind、宿主函数、宿主 map 状态、对齐块、结论）。
四类的处置：

| 类 | 条数 | 能做什么 | 还缺什么 |
|---|---:|---|---|
| `exact`（其实是函数入口） | 35 | 它自己就是 map 行、当前 REFUSE（结构分不过线） | 调用图/差分，逐条另案（非本条） |
| `containing`（patch site） | 24 | 19 条宿主函数**不在 261 里**（没有行）；3 条宿主行 REFUSE；1 条是 `overrides.tsv` 注明“不是地址”的 `0x100010`；1 条给出候选 | 先解宿主函数（新增通道），或真机写watch |
| `gap`（空洞） | 30 | Ghidra 没有任何函数覆盖 → 没有宿主可对齐 | 运行期追踪（谁读/写这个地址）或数据流分析 |
| `boundary`（函数尾/头重叠） | 2 | 同一段字节既是 fn N 的尾又是 fn N+1 的头 | 调用边证据 |

**唯一有进展的那条**：`0x217ebe`（v12 `0x00217e3e`，同一函数 `0x217eba` 的 +4），宿主函数的 +0 行已经是 high
（`0x04140216`），按指令窗口对齐得到 **`0x414021c`**，并注明**朴素偏移平移会错**（会得到 `0x414021a`）：

```
0x217ebe | 0x217eba+0x4 (FUN_00217eba, 1044 B) | high (v12 0x00217e3a, codetail:high)
   window: covering block 6 insns, fn skel ratio 0.194
   verdict: CANDIDATE ... the twin's corresponding instruction is 0x414021c
            (a naive offset transfer would pick 0x414021a)
```

原因是 GX9 的序言变长（`push.w {r4..r8,lr}` 4 B vs `push {r4-r6,lr}` 2 B），所以 +4 与 +6 对不上。
这条给的是**候选**（6 条指令的窗口，未到 8 条的门槛），不能直接改 map。

**建议的 `--done` 证据串**
`out/sweep/t149_patchsites.py + out/sweep/t149_patchsites.tsv：91 条 = exact 35 / containing(patch site) 24 / gap 30 / boundary 2 复核一致；24 个 patch site 中 19 个宿主函数无 map 行、3 个宿主 REFUSE、1 个是 overrides 非地址、1 个（0x217ebe）给出 0x414021c 的 6 指令窗口候选（朴素 +4 会错到 0x414021a）→ 静态匹配器无效的根因是宿主函数未解，不是 patch-site 判据`

---

## T150 — 多对一共 10 行 + 3 条 code candidate

**结论：离线可收。** ICF 假设用“重定位屏蔽后逐条同构”硬判：
- `0x0403b572`（3 行）：三源**逐条同构** → 同一个函数体的三份拷贝，**全部保留**（ICF/重复入口合法）；
- `0x040b1c70`（2 行）：只有 `0x00202afc` 与目标**逐条同构**（sim 1.000，26/30 条字节相同），
  另一行 `0x00202a70` 是**隔壁函数**（sim 0.885）→ **降级**；
- `0x042d8ffa`（4 行）/ `0x042de734`（5 行）：**源两两不同 → ICF 不可能**，且 9 行没有一条与目标同构
  （最佳 0.76/0.74，逐字节相同仅 5/17、7/23）→ **9 行全部建议降 candidate**。

**证据**

```bash
python out/sweep/t150_icf.py
```

```
0x403b572  target 1340 B / 538 insns, 3 sources
   pair 0x000e36c6 vs 0x000e3762: rel_equal=True shape_sim=1.0
   pair 0x000e36c6 vs 0x000e3b56: rel_equal=True shape_sim=1.0
   pair 0x000e3762 vs 0x000e3b56: rel_equal=True shape_sim=1.0
   -> ICF-OK: every source is identical modulo relocations -> one body may legitimately serve all

0x40b1c70  target 76 B / 30 insns, 2 sources
   pair 0x00202a70 vs 0x00202afc: rel_equal=False shape_sim=0.8852
   reloc-identical to target: ['0x00202afc']  best rel-sim {'v12': '0x00202afc', 'sim': 1.0}
   -> COLLAPSE: ... only 0x00202afc is instruction-identical to the target

0x42d8ffa  target 54 B / 17 insns, 4 sources   （6 对全 rel_equal=False；最佳 0.7647）
0x42de734  target 68 B / 23 insns, 5 sources   （10 对全 rel_equal=False；最佳 0.7391）
   -> COLLAPSE-UNMATCHED
```

人工核对（`0x42d8ffa` 组，逐条反汇编）：四条是两个各 48–54 B 的**不同**菜单 handler
（`movs r0,#0x31/0x2d/0x2f/0x2b`，调用序列各异），而 GX9 目标是**又一个兄弟**（`movs r0,#0x2c`，调 `0x41a0036/0x414db9c…`）
——不是重编译差异，是**匹配器塌缩**。`0x40b1c70` 则相反：`0x202afc` 与目标逐条一致（`push{lr}; sub sp,#0x48; mov r4,r0; …`），
隔壁 `0x202a70` 是另一函数（无 push、参数在 r1）。

**处置（delta，未改 map）**：`out/sweep/t150_delta.tsv`（14 行：保留 4 / 降级 10）

```bash
python out/sweep/t150_delta.py            # dry-run：keep 4, downgrade 10, M2 343 -> 333
# 应用（lead 决定）：python out/sweep/t150_delta.py --write
```

**3 条 code candidate：0 条可升**

```bash
python out/sweep/t150_candidates.py
```

```
0x0020828c -> 0x4132228  sim 0.540, skel 0.707, raw 1/158  -> KEEP CANDIDATE
0x00315d90 -> 0x41d61ac  sim 0.525, skel 0.763, raw 2/61   -> KEEP CANDIDATE
0x003a50b2 -> 0x43011b6  sim 0.542, skel 0.750, raw 3/24   -> KEEP CANDIDATE
```

对照：被**确认**的那条 `0x202afc` 是 `sim 1.000 / 26-of-30 字节相同`；这三条连 3/24 都不到
→ 只是骨架相似，不是同源。所以 **“复核通过 →347”不成立，方向反而应是降级**。

**建议的 `--done` 证据串**
`out/sweep/t150_icf.py + t150_delta.tsv：0x0403b572 三源逐条同构（ICF-OK，保留 3 行）；0x040b1c70 只 0x00202afc 与目标逐条同构（sim 1.000，26/30 字节相同）→ 保留，0x00202a70 降级；0x042d8ffa/0x042de734 源两两不同且无一与目标同构（最佳 0.76/0.74，5/17、7/23）→ 9 行降 candidate，合计 10 行降级后 M2 343→333；3 条 code candidate 严格同构 0.52–0.54、逐字节相同 1–3 条，0 条可升（346/347 不成立）`

---

## T151 — 8 条 RAM 三角候选待上机

**结论：需上机（`[需上机]`），但成本比台账写的低——20 块真机 dump 已经在工作区，8 个地址全在覆盖内。**

**证据**

```bash
python out/sweep/t109_ram_dump_check.py | sed -n '/T151/,$p'
```

```
T151 candidates: the GX9 side is present in the dump ...
   0x01f5d0c8 -> 0x06137c90 (10 votes): 0x060c07ea (RAM pointer -> 0x060c07ea)
   0x01d7ab14 -> 0x05eca708 (4 votes): 0x00000000 (zero)
   0x0206e264 -> 0x0634fcb8 (3 votes): 0x00000000 (zero)
   0x01d75f3c -> 0x05ec3e34 (2 votes): 0x00000000 (zero)
   0x01d78c70 -> 0x05ec703c (2 votes): 0x00000500 (small int 0x500)
   0x01d7ada4 -> 0x05ecaac0 (2 votes): 0x7f040000 (other 0x7f040000)
   0x01d7c968 -> 0x05eccab8 (2 votes): 0x00000000 (zero)
   0x01f607e0 -> 0x0613c1f0 (2 votes): 0x0000010b (small int 0x10b)
```

- 源：`out/equiv_batch/t113_ram_candidates.tsv`（10/4/3/2/2/2/2/2 票）。覆盖性：8/8 都落在
  `out/ramdump/GX9RAM_full.BIN` 的 20 块之内（块 `0x05eb0000+0x50000`、`0x06137c00+0x800`、
  `0x0634fc00+0x2000`、`0x0613b000+0x1400`…）。
- 尝试过一条**离线第三通道**（在 168 个已定函数对里做“反向字面量引用集对应”）：8 条全部 0 命中
  ——因为这批候选来自 `movw/movt`/`add pc` 形式而不是单条 `ldr [pc]`（`addrmap-batch.md §9` 已指出这个盲区），
  这条通道在当前工具下走不通，**不冒充证据**。
- **[需上机] 要测什么**：同一状态读一次不够（这些是 RAM 全局，值本身不携带身份）。最小判据是**行为对应**：
  1. 用 `out/GX9LDR_RAM2.BIN`（20 块，已含全部 8 个地址）在**状态 A**（如回放/菜单首页）dump 一次；
  2. 切到**状态 B**（如录像中 / 换画幅档），再 dump 一次；
  3. 对每个候选，看 `(0x06137c90, 0x05eca708, …)` 的变化模式是否与 GX80 侧同名全局一致
     （GX80 侧的行为可从 `reports/ram-accessor.md` 的 115 个访问函数推断；若某个候选在 A/B 间完全不变而源全局
     在该场景必定变化，则该候选错）。
  4. 判据写死在 `out/sweep/t109_ram_dump_check.py` 的 T151 表里，改两行就能复用。

**建议**：本条保持 open，但把描述从“需真机 dump 复核”改成“真机 dump 已有（`GX9RAM_full.BIN`），
需 A/B 两次状态差分”；**不建议**仅凭单次 dump 通过。

---

## T65 — 画幅比例字的值↔档位

**结论：需上机（`[需上机]`）。** 位置复核仍在（5 个画幅字 + 2 个设置日志字都能在 dump 里读到），
但**“值↔档位”只能靠切档位读值**；本轮补了一条负面证据，说明静态枚举走不通。

**证据**

```bash
python out/sweep/t109_ram_dump_check.py | sed -n '/T65/,/T151/p'
```

```
T65 words in this dump (one time point ...):
   0x05ec2c78 画幅字: 0x000100f2
   0x05ec2c7c 画幅字: 0x00000000
   0x05ec2c80 画幅字: 0x00000000
   0x05ec2c88 画幅字: 0x010c0000
   0x05ec2c8c 画幅字: 0x0000ffff
   0x03eaf3dc 设置日志: 0x00270800
   0x03eaf3e0 设置日志: 0x00180c2f
```

**负面证据（本轮新做）**：把这 7 个地址当 4 字节字面量，**逐段扫 6 个可执行解密段**：

```
03_program 0x5ec2c80 -> 1 ['0x42b2fa0']      # 反汇编该处是 cmp r4,#0x80，代码字节巧合，不是字面量池
03_program 0x3eaf3dc -> 2 ['0x413e5a8','0x413f460']   # 两处均在函数体内、无 ldr [pc] 引用到它们
其余 5 个地址：0 命中
```

→ 这些 RAM 地址**不是以绝对字面量形式被引用的**（基址+偏移计算），所以“找到写者 → 枚举写入的立即数 → 得到档位表”
这条路在静态镜像上**不成立**。

**[需上机] 要测什么 / 怎么测**（比上次更省：20 块 dump 一次覆盖全部 7 个字）
1. 用 `out/GX9LDR_RAM2.BIN`（20 块）在同一台相机上，**每个画幅档位各 dump 一次**（4:3 / 3:2 / 16:9 / 1:1，共 4 次；
   若要覆盖 1:1 的变体再加 1 次）；
2. 每次只读 7 个字（`0x05ec2c78/c7c/c80/c88/c8c`、`0x03eaf3dc/3e0`），填成 4 行 × 7 列的取值表；
3. 判据：**同一档位重复两次必须是同一行**（否则还有别的状态位在动，需要先固定菜单状态）；
   4 个档位必须给出 4 个互不相同的组合（若两档相同，说明读的不是档位字，换地址）；
4. 上一次只捕捉到 2–3 次切换（`reports/ram-live-state.md:205-209`），所以本次必须**每次切换后立刻 dump**，
   并在日志里写清“档位 → 文件名”的对应。

---

## 附注：本轮对工作区做的改动（全部可逆）+ 一个数字口径

| 改动 | 文件 | 可逆性 |
|---|---|---|
| map 两行基址加 `loadtable:high` 通道（不改 class，M2 不变） | `out/gx9_port/gx9_addrmap_final.tsv:423,482` | 备份 `out/sweep/gx9_addrmap_final.tsv.bak`；`git`/`cp` 可还原 |
| 新脚本（只读输入） | `out/sweep/*.py`、`*.json`、`*.tsv`、`*.log` | 纯新增 |
| 两个 `.proposed` 补丁（theme2 WTAB、expo PFW/mode4） | `port/gx9/patches/43…`、`44…`、`45…` | 因为是 `.proposed`，`apply_patches.sh` **不会**自动应用 |
| `build/gx9/tree`、`build/gx9/tree_cfg` 试打补丁后**已全部还原** | — | 已核验（`grep 0x006b5a28 src/expo.c` 仍 2 处；theme2 仍 0x04a23e08/0x00b260d8） |

**数字口径**：`python port/gx9/verify.py --no-suite` 现在是 **M2 343/917**。
`reports/addrmap-batch.md` / 台账 T150 里的 “344 → 347” 是**旧基线**：`CURRENT.md:59` 已把 344 更正为 343
（撤掉 `0x002308ec→0x0417ecc2` 那条错映射）。所以：
- T150 若采纳本报告 delta（10 行降级）：**343 − 10 = 333/917**；
- “3 条 code candidate 复核通过 → 346” 不成立（0 条通过），如果仍要按旧口径写，正确写法是 **343 → 346 未达成**。

---

## 给 lead 的三句话摘要

1. **可以直接关 6 条：T109、T142、T144、T145、T149、T150** —— T109/T142 是“产物已在、只是没核验”（20/20 块、5/5+4/4+39/39 行）；T144 定位到 WTAB_LO=0x04a23e98 / WTAB_HI=0x04a262e0（哨兵 0x76，`fw_ok()` 5 条门实测全 true，补丁已编译 0 error）；T145 的 mode=4 由 driver 0x40000024 与 verify_t58 的 12/12 配对独立成立；T149/T150 是把“为什么解不动”钉死（19/24 patch site 的宿主函数根本不在 map 里；3 组多对一里 9 行不是 ICF、只有 1 行被确认，3 条 candidate 0 条可升）。
2. **T143 只能改口径或留 open**：5 个站点里 4 个已按镜像字节搬完并通过 `verify_t57.py`（11/12 site match，slot 33/35 行为都验了），唯一剩下的 `0x00280a00` 宿主函数 `0x002809b2` 不在 261 依赖集且 v1.2→v1.3 常数已从 0x0b 变成 0x00 —— 没有 GX9 孪生可指，硬猜就是 2 字节代码补丁。
3. **必须上机的是 T65 与 T151**，但**一次 20 块 dump 就能同时推进两条**（8 个候选地址 + T65 的 7 个字全部落在 `out/GX9LDR_RAM2.BIN` 的覆盖内，真机 dump `out/ramdump/GX9RAM_full.BIN` 已存在）；T151 还差 A/B 两次状态差分（单次 dump 不构成身份证据），T65 还差 4 次切档 dump，另外**不要**按旧口径把 T150 记成 347 —— 采纳本报告 delta 后是 **333/917**。
