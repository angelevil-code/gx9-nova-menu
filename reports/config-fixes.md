# 配置/时序类三条：T57 / T58 / T59（离线静态修复 + unicorn 验证）

> 2026-12-06 · 角色：配置/时序修复（`config-fixes`）· 台账项 **T57 / T58 / T59**
> 输入（只读）：`out/gx80_dec/03_program.bin`（GX80 V1.3，运行时基址 `0x0020000`）、
> `out/gx9_dec/03_program.bin`（GX9 V1.5，运行时基址 `0x03E80000`）、`out/gx9_dec/05..09_postboot*.bin`、
> `out/gx9_port/gx9_addrmap_final.tsv`、`out/gx9_port/gx9_addrmap_union.tsv`、
> `build/gx9/REWRITE_REPORT.tsv`、`repo/developer/src/{theme2.c,expo.c}`、既有报告
> `reports/{lvm-4k,palette-consumer,clut-hunt,hole-dump,regression-audit,nova-port-spec,gx9-memory-map}.md`。
> **写域**：本文件 + `port/gx9/patches/40-theme2-palette-gx9.patch` + `port/gx9/patches/42-lvm-slot33-gx9.patch`
> + `out/config-fixes/**`（验证脚本与证据）。`repo/`、`_todo.json`、`CURRENT.md`、任何既有 `reports/*.md` **未改**；
> 未上机、未写闪存、未碰 `0x70` / `0x40000000`。
> 标注：`[O]` 直接观测（读字节/反汇编/构建产物）、`[D]` 机械推导（地址算术、表结构闭合）、`[I]` 推断（未验证）。

---

## 0. 一页纸

| 台账 | 结论 | 改了什么 | 验证 | 还差什么 |
|---|---|---|---|---|
| **T59** 调色板 4 个索引期望值 | **已修**（4 个 stock 值改对） | `src/theme2.c` 4 行（`PAL_THEME` 的 expect 列） | unicorn 跑了真 ARM/Thumb `theme2.c` 4 个用例（C1–C4） | 整组仍 **fail-closed**：`fw_ok()` 的 `PAL_N=303` vs GX9 `368`、`WTAB_LO/WTAB_HI` 未定位（§1.6，另案） |
| **T57** LVM 槽位 35→33 | **已修**（槽位地址迁移） | `src/expo.c` 6 个 per-LVM 地址 + 行 LVM 值 + 2 处运行期站点 | `out/config-fixes/verify_t57.py`：12 个站点逐个对镜像核 + 模拟写入 | 同一组还有 5 个站点是 GX80 v1.2（§2.6），所以整组仍 fail-closed；`mode 9→4` 建议但未改 |
| **T58** mode 0/1 四行映射 | **REFUSE 成立**（不是回避，是唯一正确结论） | 无（只读分析） | `out/config-fixes/verify_t58.py`：反汇编 walker + 8 条判别通道逐条否定 | 需要真机运行期追踪（或另一机型的 GX9 世代 4K 表）才能定 |

三条**都没有给相机写任何东西**；两份 patch 只进 `port/gx9/patches/`，由 `apply_patches.sh` 在重建树上重放。

关键数字（本轮实测，可复算）：

```
GX9 调色板描述符 0x0467be4c = {0, 0x0467b88c, 0x170=368, 0}
  6   @0x0467b8a4 = 0xffffb316      248 @0x0467bc6c = 0x80ffb316
  254 @0x0467bc84 = 0xffffb316      284 @0x0467bcfc = 0xe6ffb316
GX9 per-LVM 71 槽：slot 35 = (0xa, 30, 2997, (3,1), 0x4000000a)   ← 活槽（stock 4K 29.97）
                  slot 33 = 全空（0x0000ffff / 0xffff）             ← 新 LVM 落点
读表 72×20B @0x0467cb64：row29 0x0467cda8 = (35,30)、row46 0x0467cefc = (35,30)、row60 0x0467d014 = (31,30)
4K 时序 26 行 @0x04682910（表头 0x04682a48 = {0xb,0,0x04681cb8,0x04682ab8}）；
  mode {0,1,2,3} 各两行（r0..r3 与 r21..r24），fps 集合全是 {0, 5994}
```

---

## 1. T59 — 调色板 4 个索引的 `jpoke` 期望值

### 1.1 现状（改之前）

`repo/developer/src/theme2.c` 的 `PAL_THEME[]`（`repo/developer/src/theme2.c:58-72`）把 GX80 V1.2 的 stock 值写死在 `expect` 列：

```c
59:    { 131, 0, 0xffff00ffu, 0xffe8e8e8u },  /* NEW: S9 item text   */
...
63:    {   6, 0, 0xffedc414u, 0xffffc400u },  /* gold highlight text -> S9 yellow  */
64:    { 254, 0, 0xffedc414u, 0xffffc400u },
65:    { 248, 0, 0x80edc414u, 0x80ffc400u },
66:    { 284, 0, 0xe6edc414u, 0xe6ffc400u },
```

写之前先比对（`jpoke()`，`theme2.c:30-37`）：

```c
30: static int jpoke(u32 addr, u32 expect, u32 v)
32:     if (nj >= T2_MAX_PATCH) return -4;
33:     if (p_peek32(addr) != expect) return -1;      /* <-- fail-closed 的单点判断 */
34:     J[nj].addr = addr; J[nj].orig = expect; ... nj++;
35:     { extern void p_poke32_j(u32 a, u32 v); p_poke32_j(addr, v); }
```

### 1.2 证据：GX9 的实测值 `[O]`

直接读 `out/gx9_dec/03_program.bin`（基址 `0x03E80000`），并用 `out/gx80_dec/03_program.bin` 做同索引对照：

| idx | 地址 | GX80 V1.2 | **GX9 V1.5（实测）** | 差值 |
|---:|---|---|---|---|
| 6 | `0x0467b8a4` | `0xffedc414` | **`0xffffb316`** | 金 → 蓝 |
| 248 | `0x0467bc6c` | `0x80edc414` | **`0x80ffb316`** | 金 → 蓝，alpha `0x80` 保留 |
| 254 | `0x0467bc84` | `0xffedc414` | **`0xffffb316`** | 金 → 蓝 |
| 284 | `0x0467bcfc` | `0xe6edc414` | **`0xe6ffb316`** | 金 → 蓝，alpha `0xe6` 保留 |

对前 303 条逐 dword 全比：**只有 9 条被 GX9 改过** `[O]`
（`6, 236, 237, 238, 239, 248, 252, 254, 284`；其中 `236..239/252` 是 NOVA 不碰的空槽/alpha 槽），
其余 `0..302` 索引恒等，303..367 是 65 条追加（51 条非零）。这与 `reports/lvm-4k.md` §6.2 **独立吻合**，
且本轮是直接读镜像得到的，不依赖该报告的结论。

### 1.3 代码路径核实：台账写的“整组 fail-closed”**不准确** `[O]`

这是本轮必须纠正的一点。两条不同的路径：

**(a) 期望值不匹配 → 单条跳过，不是整组失败**（`theme2.c:82-96`）：

```c
82: static int apply_palette(void)
84:     int live = (p_peek32(PAL_CUR) == PAL_SRC);
85:     for (u32 i = 0; i < N_PAL; i++) {
87:         int rc = jpoke(PAL_SRC + 4u * p->idx, p->stock, p->s9);
88:         if (rc == -1) continue;          /* <-- 期望值不符：跳过这一条，继续下一条 */
89:         if (rc < 0) return rc;           /* 只有 -4（journal 满）才整组退 */
```

即：4 条期望值不符时，那 4 条被**静默跳过**，其余 9 条照写，`theme2_apply()` 仍返回 `nj>=0`（“成功”）。
这是**静默半应用**，比“整组失败”更隐蔽。

**(b) 真正会整组退的是 `fw_ok()` 门 + `theme2_apply()`**（`theme2.c:48-54`、`347`）：

```c
48: static int fw_ok(void)
50:     if (p_peek32(PAL_DESC + 4) != PAL_SRC || p_peek32(PAL_DESC + 8) != PAL_N) return 0;
51:     if (p_peek32(PAL_SRC + 4) != 0xff010101u || p_peek32(PAL_SRC + 8) != 0xffffffffu) return 0;
52:     if (p_peek32(WTAB_LO) != 9 || p_peek32(WTAB_HI) != 0x6e) return 0;
347:     if (!fw_ok()) return -1;             /* <-- 整组退，一个字节都不写 */
```

GX9 上这几条的实际状态（全部实测）：

| 检查 | 代码期望 | GX9 实际 | 结果 |
|---|---|---|---|
| `PAL_DESC+4 == PAL_SRC` | `0x0467b88c` | `0x0467b88c` `[O]` | ✅ |
| `PAL_DESC+8 == PAL_N` | **303** | **`0x170` = 368** `[O]` | ❌ 整组退 |
| `PAL_SRC+4/8` | `0xff010101` / `0xffffffff` | 同 `[O]` | ✅ |
| `WTAB_LO == 9` | 9 | 映射地址 `0x04a23e08` 上读到 **117** `[O]` | ❌（地址/结构存疑，§1.6） |
| `WTAB_HI == 0x6e` | `0x6e` | `WTAB_HI` 仍是 GX80 字面量 `0x00b260d8`（addrmap **REFUSE**，`gx9_addrmap_final.tsv:470`）`[O]` | ❌ 且该地址不在任何已解密段内 |

所以：**4 个期望值不匹配本身不会让整组失败**；整组失败另有原因（`PAL_N` 与 widget 表地址）。台账的措辞应改为
“期望值不符 → 单条静默跳过；整组 fail-closed 来自 `fw_ok()`”。

### 1.4 改了什么

`port/gx9/patches/40-theme2-palette-gx9.patch`（**只改 expect 列，S9 目标值不动**）：

```diff
--- a/src/theme2.c
+++ b/src/theme2.c
@@ -60,10 +60,10 @@
     { 134, 0, 0xffff00ffu, 0xff5a4a00u },
-    {   6, 0, 0xffedc414u, 0xffffc400u },  /* gold highlight text -> S9 yellow  LIKELY */
-    { 254, 0, 0xffedc414u, 0xffffc400u },
-    { 248, 0, 0x80edc414u, 0x80ffc400u },
-    { 284, 0, 0xe6edc414u, 0xe6ffc400u },
+    {   6, 0, 0xffffb316u, 0xffffc400u },  /* GX9 stock is blue 0xffffb316 (GX80 v1.2: gold 0xffedc414) -> S9 yellow */
+    { 254, 0, 0xffffb316u, 0xffffc400u },
+    { 248, 0, 0x80ffb316u, 0x80ffc400u },
+    { 284, 0, 0xe6ffb316u, 0xe6ffc400u },
     { 269, 0, 0xff262521u, 0xff000000u },
```

- 生效方式：`sh port/gx9/apply_patches.sh build/gx9/tree`（幂等；本轮已对 `build/gx9/tree` 与
  `build/gx9/tree_cfg` 各应用一次：8 个既有 patch “already”，本 patch “applied”）。
- **没有改** `PAL_N=303`、`WTAB_LO/WTAB_HI`、`PAL_CUR/PAL_LIVE/PAL_LIVE_PM`（§1.6 给出建议值与理由）。

### 1.5 unicorn 验证（真二进制、真内存布局、不开相机）`[O]`

`out/config-fixes/t59/run_t59.py`：把**真的** `theme2.c`（ARMv7 Thumb，`-O0 -fno-inline`）与一个宿主 harness
链接到 `0x00100000`，在 unicorn 里映射 GX9 运行时页（`0x03C00000/0x04670000/0x04A20000/0x00B20000`），
用 `out/gx9_dec/03_program.bin` 的 368 条 stock 调色板填内存，然后 `theme2_apply(T2_F_PALETTE)`：

```
C1 unpatched, count 303, GX9 words  rc=27  nj=27  flags=0x1  four(6/248/254/284)=stock   PASS
C2 unpatched, count 368             rc=-1  nj=0   flags=0x0  four=stock                 PASS
C3 patched,   count 303             rc=39  nj=39  flags=0x1  four=S9                    PASS
C4 patched,   count 368             rc=-1  nj=0   flags=0x0  four=stock                 PASS
```

解读：
- **C1**（期望值不符 + 门放行）→ `nj=27`（=9 条 × 3 写），4 条**没写**、其余 9 条写了，返回“成功” ⇒ 证明是**单条静默跳过**；
- **C2**（真 GX9 描述符计数 368）→ `-1` / 0 写 ⇒ 证明**整组 fail-closed 是 `PAL_N` 引起的**；
- **C3**（打上 patch 后，门用 303 放行以便隔离 4 个值）→ `nj=39`（=13×3），13 条全变 S9（含 `6/248/254/284`
  与 live/premultiplied 副本）⇒ 证明 **4 个期望值就是所需修复**；
- **C4**（patch 后仍用真 GX9 368）→ 仍 `-1` ⇒ patch 40 **不改变**门的状态（门是另案，符合预期）。

C3 明细（`out/config-fixes/t59/run_t59.py` 输出节选）：

```
idx   6 : 0xffffb316 -> 0xffffc400   S9 OK
idx 254 : 0xffffb316 -> 0xffffc400   S9 OK
idx 248 : 0x80ffb316 -> 0x80ffc400   S9 OK
idx 284 : 0xe6ffb316 -> 0xe6ffc400   S9 OK
live table (rgba of S9): all OK
```

附带结论：**正确期望值 = `0xffffb316 / 0x80ffb316 / 0xffffb316 / 0xe6ffb316`**（idx 6/248/254/284）。

### 1.6 没改的（为什么）与建议

| # | 项 | 现状 | 建议 | 为什么这轮不改 |
|---|---|---|---|---|
| 1 | `PAL_N` | 303，GX9 是 368 `[O]` | `#define PAL_N 368u`（一行） | 单独改它**不解除**阻塞（`WTAB` 仍让 `fw_ok` 返回 0），且在 widget 表未定位前放行门会让 `apply_colours()` 开始写未验证的 widget 表——**保留 fail-closed 更安全**。三项要一起改并一起验证。 |
| 2 | `WTAB_LO` | 映射 `0x04a23e08` 读到 117（≠9）`[O]`；addrmap 结论只有 2 个 medium 互证（`gx9_addrmap_final.tsv` 469 行） | 重新定位 GX9 widget 表首地址（要求首 u32=9、24 字节记录、尾 `0x6e`） | 证据不足：GX80 的 `[0xb24218,0xb260d8+4)`（328 条）在 GX9 六个段里**逐字节搜索 0 命中**（内容全变），所以不能靠内容孪生钉死；`0x4a23e08` 只是“某结构”。拿不准 → 不改。 |
| 3 | `WTAB_HI` | 仍是 `0x00b260d8`（REFUSE，`gx9_addrmap_final.tsv:470`）`[O]` | 与 #2 一起定 | 同上。 |
| 4 | `PAL_CUR` / `PAL_LIVE` / `PAL_LIVE_PM` | 三个 GX80 **RAM** 指针全部未重写（REFUSE，`gx9_addrmap_final.tsv:886/893/894`）`[O]` | 要么重定位，要么在 GX9 上关掉 `live` 分支 | 这有个**小概率真实风险**：`live = (p_peek32(0x03c64e9c) == PAL_SRC)`，若 GX9 那 4 字节恰好等于 `0x0467b88c`（程序区指针，形态合法），`apply_palette()` 会把 13 个字写进 `0x03de42xx/0x03de4axx`——那是 GX9 的无关 RAM。概率低，但这是“写错地方”而不是“拒绝”。建议在 GX9 版把 `live` 恒置 0（一行），待 RAM 映射定案再开。 |
| 5 | 消费时机 | `reports/palette-consumer.md` 已证：`0x06291CEC` 只在开机被 `avio_plane_colp_init` 消费一次；而 `PAL_SRC 0x0467b88c` 是**源表**，展开器 `FUN_041f89e8` 也只在开机跑一次 `[O]`（该报告的验证） | 即使门全过，24p/换主题之后写源表也可能“写进去但画面不变” | 这是“能不能看到效果”的问题，不是“值对不对”的问题；本轮只负责后者。上机验证要给两条判据（见 §1.7）。 |

### 1.7 上机验证方法（等 §1.6 的门项修好之后）

1. 用 RAM 载荷读 4 个字：`0x0467b8a4 / 0x0467bc6c / 0x0467bc84 / 0x0467bcfc`，期望全为 `0xffffb316` 系列（§1.2）——
   读不到/值不同就说明镜像不是 V1.5，先停。
2. 调 `theme2_apply(T2_F_PALETTE)`，读回同一 4 个字：期望 `0xffffc400 / 0x80ffc400 / 0xffffc400 / 0xe6ffc400`，
   且 `theme2_patched_words()` 应为 **39**（13×3，live 关掉时是 **13**）。非 39/13 就说明还有一条跳过（把返回值
   与目标值一起打进 `.LOG`，按 `apply_palette()` 的 `continue` 语义逐条对）。
3. 画面判据（独立于 1/2）：按 `reports/palette-consumer.md` §7.2 的 A 方案改**影子 CLUT** `0x05EE39E4` + 门铃，
   若门铃被硬件自清且画面变色 ⇒ 这条链真的在消费；若不变 ⇒ 源表在开机后已无消费者，palette 组对 GX9 只有
   “文件/内存正确”意义，没有视觉意义。这两条要分开记，别混。
4. 回滚：全部是 RAM 写；`theme2_restore()` 或断电。

### 1.8 风险

- 低：patch 40 只改 `expect` 常量（`.rodata`），不新增/删除代码；C3/C4 已覆盖“门放行/不放行”两种。
- 中：**别在 `WTAB` 未定时为了“让它跑起来”把 `fw_ok()` 整段删掉**——那会让 `apply_colours()`（写 widget 表）、
  `apply_words()`（写代码字）在 GX9 未验证地址上执行。要放行就按 §1.6 #1+#2+#3 **成套**改并各自带验证。

---

## 2. T57 — LVM 槽位 35 → 33

### 2.1 现状（改之前）

`repo/developer/src/expo.c:68-81` 的 `PFW[]`（“4K 24p full width”数据补丁组）按 GX80 V1.2 的习惯把新 LVM 放进
**slot 35**（GX80 的 35 是空槽）。重写器把其中 6 个字面量搬到了 GX9 的 slot 35 地址，其余站点保持 GX80 值：

```c
68: static patch_t PFW[] = {
69:     { 0x00280a00, 2, 1, {0x0b,0x20},           {0x0d,0x20} },        /* code: camera id */
70:     { 0x006b5a28, 4, 0, {0x21,0,0,0},          {0x23,0,0,0} },       /* row 14 LVM 33 -> 35 */
71:     { 0x006b5a2c, 4, 0, {0x1e,0,0,0},          {0x18,0,0,0} },       /* row 14 f12 30 -> 24 */
72:     { 0x006b5c50, 4, 0, {0xff,0xff,0,0},       {9,0,0,0} },          /* LVM35 sensor mode */
73:     { 0x006b5cee, 2, 0, {0xff,0xff},           {24,0} },             /* LVM35 nominal */
74:     { 0x006b5d60, 2, 0, {0xff,0xff},           {0x5e,0x09} },        /* LVM35 fps*100=2398 */
75:     { 0x006b5ea4, 4, 0, {0xff,0xff,0,0},       {3,0,0,0} },          /* pair */
76:     { 0x006b5ea8, 4, 0, {0xff,0xff,0,0},       {1,0,0,0} },
77:     { 0x006b5fe0, 4, 0, {0xff,0xff,0,0},       {0x24,0,0,0x40} },    /* driver 0x40000024 */
78:     { 0x006ba8d0, 4, 0, {0x0a,0,0,0},          {9,0,0,0} },          /* timing row 21 mode */
79:     { 0x006ba8d4, 4, 0, {0,0,0,0},             {0x5e,0x09,0,0} },
80:     { 0x006ba8d8, 4, 0, {0x94,0x97,0x6b,0x00}, {0,0,0,0} },          /* -> NEWREC */
81: };
```

重写树（`build/gx9/tree/src/expo.c`）里，`0x006b5c50/5cee/5d60/5ea4/5ea8/5fe0` 被搬成
`0x0467d24c / 0x0467d322 / 0x0467d3b0 / 0x0467d510 / 0x0467d514 / 0x0467d6bc`（= **slot 35**）；
`0x006b5a28/2c`、`0x00280a00` 未搬（addrmap REFUSE，`REWRITE_REPORT.tsv:344-346`），`0x04682a3c/40/44`
搬了地址但 expect 值仍是 GX80 的（`0x0a` / `0x6b9794`）。

### 2.2 槽位布局核实 `[O]`

GX9 per-LVM 五张表（基址与步长由 `reports/lvm-4k.md` §5.1 给出，本轮**重新从镜像算**并四边界闭合）：

```
mode    0x0467d1c0 +4i      nominal 0x0467d2dc +2i     fps*100 0x0467d36a +2i
pair    0x0467d3f8 +8i      driver  0x0467d630 +4i      i = 0..70
GX9 空槽写法 = 0x0000ffff（32 位）/ 0xffff（16 位）；GX80 旧写法 0xffffffff
```

**GX9 已分配 24 槽**：`0,4,5,7,8,11,13,14,17,23,24,31,32,35,36,37,39,40,41,43,44,59,60,61` `[O]`

| 槽 | mode | nominal | fps×100 | pair | driver | 判定 |
|---:|---|---:|---:|---|---|---|
| **35** | `0x0a` | 30 | 2997 | (3,1) | `0x4000000a` | **活槽**（stock 4K 29.97 全幅） |
| **33** | `0xffff` | `0xffff` | `0xffff` | (`0xffff`,`0xffff`) | `0x0000ffff` | **空槽**（五张表同时空） |
| 34 | `0xffff` | … | … | … | … | 也空（备选） |
| 62 | `0xffff` | **24** | `0xffff` | `0xffff` | `0x0000ffff` | “半初始化”，别用 `[O]` |

读表（72×20B @`0x0467cb64`，`{lvm, nominal, ptr, a, b}`）里**谁指向 35 / 33** `[O]`：

```
row 29  @0x0467cda8  lvm=35 nominal=30
row 46  @0x0467cefc  lvm=35 nominal=30
row 60  @0x0467d014  lvm=31 nominal=30      ← NOVA 的 “row 14” 在 GX9 上是这一行（stock 31，不是 33）
rows naming LVM 33: none
```

### 2.3 “会毁 stock 4K30p”的机制（具体到字段）

`reports/lvm-4k.md` 的口径是“(lvm, nominal) 与 per-LVM 槽的 (lvm, nominal) 配对消费”。据此：

1. stock 有 **两行**读表（row29 / row46）都写 `(lvm 35, nominal 30)`，它们会去 slot 35 取 `(mode 0xa, 30, 2997, …)`；
2. NOVA 把 slot 35 的五个字段覆盖成 `(mode 9, nominal 24, fps 2398, pair (3,1), driver 0x40000024)`；
3. 于是 row29/row46 要的 `(35, 30)` **再也对不上** slot 35 的 nominal 24 / fps 2398；
4. 同一份 `PFW` 还把时序表最后一行改成 `(mode 9, 2398, NEWREC)`，并（`c24_fw_raw` 的 full-height 分支）
   把 slot 的模式字改成 1 —— 任何仍走 slot 35 的路径都会拿到 24p 的读出行 + 24p 的时序记录，而传感器/编码器
   仍在 4K 30p 语境 ⇒ 就是“stock 4K30p 被毁”的形态。

**但今天真机上不会发生**（这点很重要）：`c24_set()` 先做全组校验再写（`repo/developer/src/expo.c:154`）：

```c
153:     PFW[N(PFW) - 1].val[0..3] = 0;
154:     if ((c24_bad_index = first_bad(PFW, N(PFW))) >= 0) return C24E_PFW;   /* 任一站不符 → 一个字节都不写 */
```

`first_bad()`（`expo.c:136`）在 GX9 上**必然**先撞到未搬站点（`0x00280a00`、`0x006b5a28`），随后还有
`0x04682a3c`（expect `0x0a`，GX9 是 `0x0b`）与 `0x04682a44`（expect `0x6b9794`，GX9 是 `0x04681cb8`）。
所以 `PFW` 在 GX9 上是**死组**：既不写 slot 35，也不写任何东西。T57 的“毁 stock”是**潜在**风险，
不是已发生的损伤 —— 这也解释了为什么之前上机没看到 4K30p 坏掉。

### 2.4 改了什么

`port/gx9/patches/42-lvm-slot33-gx9.patch`（GX9 树专用；slot 地址按 `base + idx*stride` 算术，33 号槽已验证为空）：

| 字段 | 改前（slot 35） | 改后（slot 33） | 期望值（空槽） |
|---|---|---|---|
| sensor mode | `0x0467d24c` | **`0x0467d244`** | `0x0000ffff` |
| nominal fps | `0x0467d322` | **`0x0467d31e`** | `0xffff` |
| fps×100 | `0x0467d3b0` | **`0x0467d3ac`** | `0xffff` |
| pair a / b | `0x0467d510` / `0x0467d514` | **`0x0467d500` / `0x0467d504`** | `0x0000ffff`/`0x0000ffff` |
| driver id | `0x0467d6bc` | **`0x0467d6b4`** | `0x0000ffff` |
| 运行期覆盖 `c24_fw_raw()`（`expo.c:444-448`） | `p_code_patch(0x0467d24c, …)` | **`0x0467d244`** | — |
| 运行期读取 `c24_is_full()`（`expo.c:451`） | `p_peek32(0x0467d24c)` | **`0x0467d244`** | — |
| 读表行 LVM 值（`PFW` 第 2 条） | 写 `0x23`(35) | 写 **`0x21`(33)** | （该站点地址仍未搬，见 §2.6） |

diff 片段（完整见 patch 文件）：

```diff
-    { 0x0467d24c, 4, 0, {0xff,0xff,0,0},       {9,0,0,0} },           /* LVM35 sensor mode */
-    { 0x0467d322, 2, 0, {0xff,0xff},           {24,0} },
-    { 0x0467d3b0, 2, 0, {0xff,0xff},           {0x5e,0x09} },
-    { 0x0467d510, 4, 0, {0xff,0xff,0,0},       {3,0,0,0} },
-    { 0x0467d514, 4, 0, {0xff,0xff,0,0},       {1,0,0,0} },
+    { 0x0467d244, 4, 0, {0xff,0xff,0,0},       {9,0,0,0} },           /* LVM33 sensor mode */
+    { 0x0467d31e, 2, 0, {0xff,0xff},           {24,0} },
+    { 0x0467d3ac, 2, 0, {0xff,0xff},           {0x5e,0x09} },
+    { 0x0467d500, 4, 0, {0xff,0xff,0,0},       {3,0,0,0} },           /* pair a */
+    { 0x0467d504, 4, 0, {0xff,0xff,0,0},       {1,0,0,0} },           /* pair b */
...
-    { 0x0467d6bc, 4, 0, {0xff,0xff,0,0},       {0x24,0,0,0x40} },
+    { 0x0467d6b4, 4, 0, {0xff,0xff,0,0},       {0x24,0,0,0x40} },     /* LVM33 driver = stock LVM31 的 0x40000024 */
-        p_code_patch(0x0467d24c, m, 4); p_code_patch(0x04682a3c, m, 4);
+        p_code_patch(0x0467d244, m, 4); p_code_patch(0x04682a3c, m, 4);
- int c24_is_full(void) { return p_peek32(0x04682a3c) == 1 && p_peek32(0x0467d24c) == 1; }
+ int c24_is_full(void) { return p_peek32(0x04682a3c) == 1 && p_peek32(0x0467d244) == 1; }
```

同时把块注释、driver 注释、“row 14” 注释改写为 GX9 版本（明说哪些站点仍未搬）。

### 2.5 验证 `[O]`

**(a) 静态核对**：`python out/config-fixes/verify_t57.py`（12 个站点逐个对镜像）：

```
kind   n  address     expected(orig)  image now       verdict
code   2  0x00280a00  0b20            -               NOT A GX9 SECTION (still v1.2)
data   4  0x006b5a28  21000000        -               NOT A GX9 SECTION (still v1.2)
data   4  0x006b5a2c  1e000000        -               NOT A GX9 SECTION (still v1.2)
data   4  0x0467d244  ffff0000        ffff0000        match
data   2  0x0467d31e  ffff            ffff            match
data   2  0x0467d3ac  ffff            ffff            match
data   4  0x0467d500  ffff0000        ffff0000        match
data   4  0x0467d504  ffff0000        ffff0000        match
data   4  0x0467d6b4  ffff0000        ffff0000        match
data   4  0x04682a3c  0a000000        0b000000        MISMATCH -> group fails closed (unported)
data   4  0x04682a40  00000000        00000000        match
data   4  0x04682a44  94976b00        b81c6804        MISMATCH -> group fails closed (unported)

site list before/after: removed 0x467d24c/322/3b0/510/514/6bc -> added 0x467d244/31e/3ac/500/504/6b4
1) slot 33 = 0x0000ffff / 0xffff / 0xffff / 0x0000ffff / 0x0000ffff / 0x0000ffff  全部 OK
   slot 35 (live) = (0xa, 0x1e, 0xbb5, 0x3, 0x1, 0x4000000a)
2) sites naming slot 35: none
3) rows naming LVM 35: 29 (0x0467cda8), 46 (0x0467cefc)，都是 nominal 30；rows naming LVM 33: none
4) 模拟按表序写入：7/12 站点会写（5 个被未搬站点挡住）
   slot 33 after = (0x9, 0x18, 0x95e, 0x3, 0x1, 0x40000024)   == expected
   slot 35 before == after                                     UNCHANGED
5) c24_fw_raw/c24_is_full 已用 0x0467d244；代码里 0 stale 0x0467d24c
PASS
```

**(b) 构建**：新树（rewrite `--allow-partial` + 10 个 patch）`./build.sh 0x00a13000`：
`release out/NOVA.BIN 607,084 B / test out/test/NOVA.BIN 612,204 B / payload 613,620 B`、`_end 00b0cdac / payload 00b0d1ac`，
**产物大小与 `_end` 和打 patch 前完全相同**（差异只有 20 字节常量/立即数，见下）`[O]`。
把两份 patch 反向回滚后重编（`build/gx9/tree_base`）逐字节对比
（下面是 **cmp 的文件偏移**，运行时地址 = 偏移 + NOVA 基址 `0x00a1f000`）：

```
differing bytes: 20
0x 95ba                     1 B   c24_fw_raw 的 movw 立即数 0xd24c -> 0xd244
0xab171c..0xab1742         12 B   4 条调色板 stock 常量（每条 3 B）
0xab190e                    1 B   PFW 行 LVM 值 0x23 -> 0x21
0xab1924..0xab1974          6 B   6 个 per-LVM 槽地址的低字节
```

⇒ 改动只落在常量/立即数上，**没有改变代码体积或布局** `[O]`。

**(c) 字面量门禁**：`check_literals.py --tree build/gx9/tree`：`639 处 / 524 地址`（与打 patch 前 **完全一致**，
CURRENT.md 也记 639/524）⇒ 没有引入新的 GX80 字面量 `[O]`。

### 2.6 影响面 / 回归分析

- **对 stock 行为：零影响** `[D]`：① slot 33 在五张表里都空、且没有任何读表行指向 33（§2.2）；
  ② `PFW` 组在 GX9 上仍 fail-closed（5 个未搬站点，§2.5），所以连 slot 33 也不会被写；
  ③ 不再读写 slot 35。
- **如果保持 35**：一旦有人把剩下的 5 个站点补上，`first_bad()` 全过 → row29/row46 的 `(35,30)` 失配 → §2.3 的破坏。
  也就是说 35 是**定时炸弹**，33 把它拆了。
- **选 33 而不是 34**：两者都空；33 是 `reports/lvm-4k.md` §5.4 的推荐（“组后第一个空槽”，GX80 选 35 也是同规则）。
  34 与 33 完全等价，纯设计选择。
- **同组仍未搬的 5 个站点**（决定这组还能不能真上机）：
  | 站点 | 现状 | GX9 应是 | 证据强度 |
  |---|---|---|---|
  | `PFW[0]` code `0x00280a00` {0x0b,0x20}→{0x0d,0x20} | GX80 代码地址 | 未定位（addrmap REFUSE） | 缺 |
  | 读表行 LVM `0x006b5a28`（expect 0x21 → 0x23） | GX80 地址/值 | `0x0467d014`，stock **31** → 写 **33** | medium（`0x467d014=31` 与唯一 `{31,30}` 行） |
  | 读表行 nominal `0x006b5a2c`（0x1e→0x18） | GX80 地址 | `0x0467d018`，stock 30 → 24 | medium（同上） |
  | 时序行 mode `0x04682a3c`（expect `0x0a`→ 写 9） | 值不匹配（GX9 是 `0x0b`） | expect `0x0b`；写 **4**（见下） | 值 [O]，写什么 [I] |
  | 时序行 NEWREC `0x04682a44`（expect `0x006b9794`） | 值不匹配（GX9 是 `0x04681cb8`） | expect `0x04681cb8` | [O] |
  | `c24_set()` 的终结检查 `p_peek32(0x04682a48) != 0x0a` | GX80 表头值 | GX9 表头 = **0x0b** | [O] |

- **`mode` 值 9 的问题**（建议，未改）：`PFW` 写进 slot 的是 sensor mode **9**（GX80 的 mode id）。
  `reports/lvm-4k.md` §3.1 的角色映射给出 **GX80 mode 9 ↔ GX9 mode 4**（driver `0x40000024/25` 两侧完全相同、
  fps 集合相同、子表 h 2720→2984）。而且 NOVA 给这个槽的 driver 恰恰是 **`0x40000024` = GX9 slot 31（mode 4）的
  driver** `[O]`——所以 “mode 9 + driver(mode 4)” 自相矛盾，GX9 版应为 **4**。
  但这条要和时序行 mode（同样 9→4）、`NEWREC` 的构造一起改，属于“24p 重定时设计”，不在 T57 槽位范围内，
  故**只给建议不动手** `[I]`。

### 2.7 上机验证方法（等 §2.6 的 5 个站点补上之后）

1. **先静态**：`python out/config-fixes/verify_t57.py` 必须 PASS（12/12 站点都 match），否则别上机。
2. RAM 只读：读 slot 33 六个字（应全 `0x0000ffff`/`0xffff`）、slot 35 六字（应是 §2.2 的活槽值）、
   读表 row29/46/60 的 `(lvm, nominal)`。任何一项与本节表不符 → 镜像不是 V1.5 → 停。
3. 调 `c24_set(C24_2398_FW)`：期望**今天返回 `C24E_PFW`(-4)**（组里仍有未搬站点）；
   5 个站点补齐后应返回 0，并且**没有**写 slot 35（再用步骤 2 读回 slot 35 应逐字节不变）。
4. 回归判据（stock 4K 30p）：在相机菜单里选 stock 4K 30p（29.97）录 10 s，检查文件名/帧率标签仍是 29.97，
   且 `S+0x1db`（quality id）不变；同时读 row29/row46 的 `(35,30)` 仍能解析到 slot 35 的 2997。
5. 断电回滚（纯 RAM）。

### 2.8 风险

- 低：本轮只动 6 个数据地址 + 2 个运行期站点 + 1 个行值；组仍 fail-closed，**没有任何写入路径被打开**。
- 中：`PFW` 行值从 `0x23` 改成 `0x21` 后，若有人只搬地址不搬 expect（`0x006b5a28` → `0x0467d014` 而 expect 仍写
  `0x21`），则该站点会**恒 mismatch**（GX9 stock 是 31）——这仍然是 fail-closed，安全，但会让人以为“patch 坏了”。
  已在 patch 头注释里写明正确写法。
- 中：`c24_fw_raw` 的 `m={1,0,0,0}` 是“full sensor height 实验变体”，它把 slot 的 mode 覆盖成 1；同一套分析
  （mode id 需按 GX9 映射）也适用于它，本轮没有改它的值。

---

## 3. T58 — 4K 时序 mode 0/1 四行：REFUSE 成立

### 3.1 现状

GX80 `{mode 0,1} × {fps 0, 5994}` 共 4 行（`0x6ba8dc` 表 r0–r3）在 GX9 上找不到唯一落点；
`reports/lvm-4k.md` §3.2 把这 4 行标 REFUSE。本轮的活是**证明 REFUSE 是对的**。

### 3.2 证据 1：固件只按 `(mode, fps)` 查行 `[O]`

`out/config-fixes/verify_t58.py` 用 capstone 反汇编 GX9 的查行函数 `0x040dd83e`（36 字节）`[O]`：

```
040dd840  ldr   r7, [pc, #0x214]        ; r7 = 0x04682910 (4K 行表基址，池字 @0x040dda58)
040dd868  add.w r5, r4, r4, lsl #1      ; r5 = 3*row
040dd86c  ldr.w r2, [r7, r5, lsl #2]    ; r2 = row.mode        (stride 12)
040dd870  cmp   r2, #0xb                ; mode > 0x0b -> 结束
040dd852  cmp   r2, r6                  ; 与参数 mode 比
040dd85a  ldrh  r5, [r5, #4]            ; r5 = row.fps (u16 @+4)
040dd85c  cmp   r5, r1                  ; 与参数 fps 比
040dd860  cmp   r2, #0xb                ; 哨兵 0x0b -> 未找到
```

⇒ **行身份 = `(mode u32, fps u16@+4)`**，stride 12，哨兵 mode `0x0b`；函数里**没有第三个比较字段、没有行号常量**。
（表头 `0x04682a48` 是 `{0xb, 0, 0x04681cb8, 0x04682ab8}`，是第二个哨兵；`reports/lvm-4k.md` 的“26 行 + 表头”成立。）

### 3.3 证据 2：mode id 在 GX9 **整体重排** `[O]`

用 per-LVM 的稳定 driver id 组（`0x4xxxxxxx`，两侧逐字节相同）配对，**只从镜像算**：

| GX80 mode | GX9 mode | driver id |
|---:|---:|---|
| 2 | **5** | `0x40000005/06/08` |
| 3 | **6** | `0x40000001` |
| 6 | **9** | `0x4000001c/1d/1f` |
| 7 | **0xa** | `0x4000000a/0b` |
| 8 | **0xa** | `0x4000000c` |
| 9 | **4** | `0x40000024/25` |

（`0x10000xxx` 组整体 +1/+2 漂移，所以 4→8、5→7 两对不能靠 id 相等，只能按 mode 角色 + 帧率对，
见 `reports/lvm-4k.md` §3.1；这两对不参与本节论证。）
**12 对里 0 对保持原值** ⇒ “GX80 mode 0 就是 GX9 mode 0”是**假设**，不是证据。

### 3.4 证据 3：八条判别通道逐条否定 `[O]`

| 通道 | GX80 r0–r3 | GX9 八个候选 | 每个 GX80 行的候选数 | 结论 |
|---|---|---|---|---|
| fps | `{0,5994}` | `{0,5994}` | **4** | 不能定位到行 |
| 家族标签 `+0x02` | `[2]` | `[3]` | **0** | 两侧都常量，无孪生 |
| 记录 `+0x00` | `[0x0000]` | `[0xffff]` | **0** | 同上 |
| 时基 `+0x04` | `[0x40740, 0x80e80]` (4/8×66 MHz) | `[0x9e340]` (8×81 MHz) | **0** | GX9 侧常量 |
| 子表指针 `+0x1c` | `[0]` | `[0]` | **8** | 两侧都 0 |
| H `+0x08` | `[770,1310]` | `[690,765,982]` | **0** | 无相等值（时钟/读出全换） |
| VD `+0x0c` | `[840,1430,3710,3809]` | `[1376,1766,1958,4354,4400,4424]` | **0** | 同上 |
| 帧长（时钟归一） | 1,100,700 @66 MHz | 5994 行全是 1,351,000 @81 MHz | **0** | 59.94 行按定义同帧长 |
| **`(mode,fps)` 原样** | 4 个键 | 8 行 | **1** | **唯一能 1:1 的只有“mode id 不变”，而 §3.3 已证伪** |

补充事实 `[O]`：
- GX9 八个候选的 `0x3c` 记录里，**mode 2 与 mode 3 逐字节相同**（`r21≡r23`、`r22≡r24`）⇒ 它们是**别名**，
  两个 mode 名指向同一份读出行；这让“0/1 → 2/3”与“0/1 → 0/1”两种假设都只剩数据形态上的可能性。
- **per-LVM 表根本不引用这些 mode**：GX80 可达 mode = `{2,3,4,5,6,7,8,9}`，GX9 = `{4,5,6,7,8,9,0xa}`；
  `mode 0/1`（以及 GX9 的 2/3）**没有任何视频 LVM 指向它们** ⇒ 没有行为消费者可供观察/测试。
- 整镜 32 位扫描：八个候选记录指针**各只有 1 处引用**，就是行表自己的 `+8` 字段 ⇒ **没有任何代码字面量给这些行命名**。
- GX9 行表里 mode 0/1 在表头（r0–r3），mode 2/3 在表尾（r21–r24）；而已配对的 **18 行里 12/18 的位置变了**
  （r8→r9、r9→r17、r10→r18、r11→r8、r12→r10、r13→r11、r14→r12、r15→r13、r16→r14、r17→r15、r18→r16、r21→r25），
  只有 r4–r7/r19/r20 恰好没动 ⇒ “位置相同”同样不是通道（若它是通道，那 12 行就该给出 12 个反例）。

### 3.5 结论：REFUSE 是正确的行为

- 唯一能给出唯一落点的假设是 “mode id 在 GX9 上不变”，它被 §3.3 的 12/12 反例推翻；
- 其它任何通道要么在 GX9 侧退化为常量，要么根本没有跨机型孪生；
- 4K 时序记录写错 = 传感器读出行数与编码器帧率不匹配（`reports/lvm-4k.md` §2.3 的帧长公式；
  GX9 时钟 81 MHz、GX80 66 MHz，H/L/VD 不能照搬），后果是坏帧/挂起，且**真机上没有可回退的测试通道**
  （这两组 mode 不被视频路径引用，你甚至看不到现象）；
- 台账 `T58` 的 REFUSE 不是“回避”，而是**在这份数据下唯一不失分的答案**：给任何 dst 都是猜。

**能定案的做法（需要新证据，不是再读一遍镜像）**：
1. 真机运行期追踪：在 `0x040dd83e` 下断/钩子，切换 4K 各档时记录 `(mode, fps)` 与返回行号 —— 直接读出哪一行被谁用；
2. 拿到 GX9 世代另一机型（G95/G90/G100 等）的明文 4K 表，若它的 mode 编号已从别处可知，可做“同世代二机型”三角验证；
3. 或者接受“这两组 mode 在 GX9 视频路径上不可达”，把 4 行标成 `UNREACHABLE` 而不是“映射未知”
   （这需要先证明无人引用，§3.4 已给出支持证据，但“无人引用”≠“不存在别的路径”，故仍建议保持 REFUSE）。

---

## 4. 复现清单

```bash
cd /d/deepseek-harness/default-workspace/nova-gx9
. tools/env.sh
export PYTHONIOENCODING=utf-8

# 1) 从头重建 GX9 树 + 全部 10 个 patch（含本轮新增 40/42）
rm -rf build/gx9/tree_cfg
python port/gx9/rewrite_gx9.py --allow-partial --out-tree build/gx9/tree_cfg \
       --report build/gx9/tree_cfg_REWRITE.tsv --summary build/gx9/tree_cfg_summary.json
cp port/gx9/sdk/gx9.h      build/gx9/tree_cfg/sdk/gx80.h
cp port/gx9/fwdisp_gx9.ld  build/gx9/tree_cfg/fwdisp.ld
sh port/gx9/apply_patches.sh build/gx9/tree_cfg        # 10 applied

# 2) 构建 + 字面量门禁
( cd build/gx9/tree_cfg && FW=12 OPT=-O2 ./build.sh 0x00a13000 )
python port/gx9/check_literals.py --tree build/gx9/tree_cfg     # 639 处 / 524 地址（与基线一致）

# 3) 三条验证
python out/config-fixes/verify_t57.py       # T57：12 站点 + 模拟写入，PASS
python out/config-fixes/verify_t58.py       # T58：walker 反汇编 + 8 通道 + REFUSE
python out/config-fixes/t59/run_t59.py      # T59：unicorn C1..C4，PASS

# 4) 基线对比（可选）
cp -r build/gx9/tree_cfg build/gx9/tree_base && rm -rf build/gx9/tree_base/out
( cd build/gx9/tree_base && patch -p1 -R < ../../../port/gx9/patches/40-theme2-palette-gx9.patch \
   && patch -p1 -R < ../../../port/gx9/patches/42-lvm-slot33-gx9.patch \
   && FW=12 OPT=-O2 ./build.sh 0x00a13000 )
cmp -l build/gx9/tree_base/out/NOVA.BIN build/gx9/tree_cfg/out/NOVA.BIN | wc -l   # 20
```

产物：

| 文件 | 内容 |
|---|---|
| `port/gx9/patches/40-theme2-palette-gx9.patch` | T59：4 个 stock 值 |
| `port/gx9/patches/42-lvm-slot33-gx9.patch` | T57：slot 35→33（6 地址 + 行值 + 2 运行期站点） |
| `out/config-fixes/verify_t57.py` | T57 静态核对 + 模拟写入 |
| `out/config-fixes/verify_t58.py` | T58 判别通道审计 |
| `out/config-fixes/t59/run_t59.py`、`harness.c`、`link.ld` | T59 unicorn 用例（编译 + 运行） |
| `out/config-fixes/{theme2.c,expo.c}.pristine` | 打 patch 前的树源码快照（diff 基线） |
| `out/config-fixes/t59/*.elf,*.bin` | 两个被测 ARM 二进制 |

改动落点确认：`build/gx9/tree/src` 与 `build/gx9/tree_cfg/src` **逐文件 md5 全同**（0 差异），
所以“在 `tree_cfg` 上构建成功”等价于“`build/gx9/tree` 也能构建”；两份 patch 已同时应用到
`build/gx9/tree` 与 `build/gx9/tree_cfg`（`apply_patches.sh` 幂等）。

---

## 5. 本轮没做 / 留给后面的

1. **`fw_ok()` 的三项门**（`PAL_N`、`WTAB_LO`、`WTAB_HI`）——必须成套修：先定位 GX9 的 widget 表（判据：首 u32=9、
   24 字节记录、尾 `0x6e`），再放行；否则 theme2 在 GX9 上永远是“拒绝执行”状态（这本身是安全行为）。
2. **`theme2` 的 3 个 GX80 RAM 指针**（`PAL_CUR 0x03c64e9c`、`PAL_LIVE 0x03de4208`、`PAL_LIVE_PM 0x03de4a08`）：
   建议在 GX9 版先把 `live` 分支关掉（`int live = 0;` 一行），防止小概率写错 RAM。
3. **`PFW` 的 5 个未搬站点**（§2.6 表）与 `mode 9→4`：这是“4K 24p 全幅”在 GX9 上能否成立的全部剩余工作，
   其中 4 条是 medium 证据、需要真机/差分再确认。
4. **T58 的运行期追踪**：需要真机（本轮红线：不许上机）。
5. `feat.c:417` 的用户可见文案仍是 “LVM 35 …”（`repo/developer/src/feat.c:417`），`opengate.c:11` 注释同理 ——
   纯文案，未改；等 §2.6 定案后一并更新。
