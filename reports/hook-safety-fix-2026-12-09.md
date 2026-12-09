# navv4 / navv5 P0 钩子恢复隐患修复报告（2026-12-09）

**范围**：`port/gx9/navv4`、`port/gx9/navv5`（两者都没上过真机）。依据
`reports/hook-safety-2026-12-09.md` §7 自审表的 P0 项：**G2.12 / G4.9**（恢复路径先恢复站点、
立刻擦 trampoline）、**G4.9**（上一趟残留补丁只 REFUSE 不收养）、**G2.11**（恢复不回读）。
同时把 §7 里与之绑定的“擦除前无静默”从设计上消除。

**没有改**：`navv2/`、`navv3/`、`novahold/`、`novanav/`、`hookdraw/`、`repo/` 的源码一个字节都没动
（`novahold.c` 只作参考阅读，未被 navv4/v5 直接 `#include` 或复制）。受保护清单的 `out*` 剪枝规则
保持不变。

**产物**（旧 → 新）：

| 产物 | 大小 | sha256 |
|---|---|---|
| `out/GX9LDR_NAVV4.BIN` 旧 | 207,472 B | `ee57f17699da8ace0ea0ad2b8422343cdc27050844b7af1e99165055547801d0` |
| `out/GX9LDR_NAVV4.BIN` **新** | **207,792 B** | **`c73e051cbeb4c0c1f11e566eb70c6d88beef4da939bcfb0edf41b632976ae3ab`** |
| `out/GX9LDR_NAVV5.BIN` 旧 | 208,460 B | `5c6cc1881c1cd151fce1a929bb4254b4bfa68f34b50c01a8dfaf1ad01747c26c` |
| `out/GX9LDR_NAVV5.BIN` **新** | **208,780 B** | **`aeba46c0fbb8e2a135dd0dffda7f0ac627cd87f84a9e15585cb40bb282b6459f`** |

**7 个已发布 BIN 的 sha256 全部不变**（构建脚本前后各校验一次，见 §6）：

```
45d26d15…  GX9LDR_NOVAHOLD.BIN          7a5a43b3…  GX9LDR_NOVAHOLD_ZH.BIN
1d4e7b87…  GX9LDR_NOVAHOLD_PIN_ZH.BIN   d036d527…  GX9LDR_NOVANAV.BIN
104b0b9a…  GX9LDR_NOVANAV_EDIT.BIN      32310fd3…  GX9LDR_NAVV2.BIN
d8b45b77…  GX9LDR_NAVV3.BIN
```

---

## 1. P0-1：恢复/回滚路径不再擦 trampoline（最危险的一条）

**修法**：`wipe_stub()` / `wipe_stubv()` 函数**整体删除**，所有调用点一并删除；站点一旦补过，
恢复路径只写回原 4 字节，trampoline 原样留着继续可执行。下一次 `install()` 用
`slot_is_our_stub()` / `osd_off_slot_matches()` **原地收养**（只差一个 hook 字面量，改写不会让
任何一条指令进入半写状态）。

| 位置（navv4 / navv5 行号） | 改动 |
|---|---|
| `navanav.c:806-812` / `:828-834` | 改写 `slot_is_our_stub()` 上方注释：解释“为什么永不擦”（固件只做本核 `ICIALLU`，不擦是唯一安全解；DISPHOLD 实测断电不清该 RAM） |
| `navanav.c` 删除 `wipe_stub()` | 原 `:846-852`（v5 `:893-899`）整函数删除 |
| `navanav.c:838-857` / `:860-879` | 新增 `restore_site(patched)`：只在站点仍等于**我们的**补丁字时写回原 4 字节，`dcache_clean` + `icache_invalidate_all` + **回读**，失败重试一次 |
| `navanav.c:859-863` / `:881-885` | `unhook()` 改为 `st.rel = restore_site(st.patched); st.done = 1u;`（不再擦、不再无条件写） |
| `navanav.c:877` / `:899` | `hook_swap()` 开头 `if (st.done) return 0u;`：释放后旧 `B.W` 跳进来是 **pass-through**（trampoline 会重放两条被替换指令并跳回 `0x0480A446`），不重复计数、不再抑制交换 |
| `navanav.c:1021-1129` / `:1049-1157` | `install()` 的 (e) 段：padding 非 0xFF 时，只有 `slot_is_our_stub()` 为真才继续；`st.cleaned=1` 表示**原地回收**；别人的字节不覆盖、不擦 |
| `navanav.c:1558-1566`(install 失败的 `st.done` 闸) / `:1586-1604`、`:1657-1677`（两处回滚）：只 `unhook()`，不再 `wipe_stub()` |
| `osd_off.c` 删除 `wipe_stubv()` | 原 `:85-91` 整函数删除 |
| `osd_off.c:112-116` / `:112-116` | `restore_site()`：只恢复**我们的** applier 补丁字（`g.patch`），否则返回 `OSD_REL_NOTOURS` 不写 |
| `osd_off.c:233` / `:233` | 槽位非 0xFF 且非我们自己的 trampoline → 先把站点修回、再拒绝；**不擦** |
| `osd_off.c:328` / `:329` | `osd_off_disarm()` 只 `g.rel = restore_site()`，不擦 |
| `osd_off.c:144` / `:144` | `osd_vis_filter()` 的 `!g.installed → return 0` 确认加注释：释放/失败后跳进来是**原样 pass-through** |

## 2. P0-2：install 站点检查改三态

`install()` 现在先读站点字（`st.sitew`，进日志），再判：

- `ORIG` → 正常安装；
- `OUR_PATCH`（站点字 == 本次 `enc_bw()` 编出来的 B.W）→ **收养**：`st.patched = patch`，继续
  用本次的 hook 字面量重写 stub、站点原样保留。**不再 REFUSE**，避免“站点永久停在补丁态、
  `release()` 永不跑”；
- `OTHER` → 拒绝，`sitew=0x%08X` 把**实际读到的字节**写进卡日志；`why` 沿用 novahold 已发布的
  `0x21`（“funnel 的字节不是我们分析的那份”），不新造码。

OSDOFF 同型：`osd_off_install()` 在 `g.site` 上判 `ORIG / OUR_PATCH / OTHER`，`OUR_PATCH` 收养并
重写 28 B trampoline 的字面量；`OTHER` 返回 `OSD_WHY_SITE (0x31)` 并把字写进 `osdsite=`。

| 位置 | 改动 |
|---|---|
| `navanav.c:1021-1128`（v5 `:1049-1156`） | 安装梯子重排：(a) 邻居/字面量 → (b) loader 槽 → (c) 编码 → (d) 三态 → (e) padding 收养 → (f) blob → (g) 写 stub/回读 → (h) 写站点/回读 |
| `osd_off.c:190-286`（两树同文件） | `osd_off_install()` 同型三态 + 收养；`g.site`/`g.patch`/`g.adopt` 记录判定 |
| `navanav.c:1183-1189`、`1251-1254`（v5 `:1220-1228`、`1288-1292`） | 日志新增 `rel=`、`sitew=`、`osdsite=`、`osdrel=` |
| `osd_off.h:52-55、69-72` | `OSD_REL_*` 码与 `osd_off_site_word()` / `osd_off_rel()` 访问器 |

## 3. P0-3：`unhook()` 写回后回读校验

`restore_site()` 的流程：只写**自己的**站点 → `dcache_clean(4)` → `icache_invalidate_all()` →
`p_peek32(FUNNEL)` 回读；不符重试一次，仍不符 `st.rel = 0x41`（日志 `rel=0x41`），并且
**trampoline 不擦**。站点写回时若发现站点已不是我们的补丁字 → `rel=0x42`，**一个字节都不写**。
`install()` (h) 段的站点写回读失败是“我们自己刚写的”，所以**无条件**撤销（不经过归属检查），
再把结果记进 `rel=`。

OSDOFF 对应 `osdrel=`：`0=恢复并回读 / 0x41=回读不符 / 0x42=不是我们的字（未写） / 0x43=从未打补丁`。

---

## 4. 补丁链（provenance）

| 链 | 变化 | 说明 |
|---|---|---|
| `navv3/navanav.c --v4-edits.patch--> navv4/navanav.c` | navanav.c 段 **18 → 27 hunks**（整文件 34 → 43） | 新增收养状态/恢复函数/三态安装/日志字段。`check_navv4.py` 期望值同步为 27，并用它自己的 `apply_hunks()` 严格上下文重建、逐字节比较 |
| `navv4/navanav.c --v5-edits.patch--> navv5/navanav.c` | **仍 12 hunks**（内容仍只有 MUTEKEY） | 用同一个 diff 重新生成；navv5 的 P0 改动与 navv4 **逐字节相同**，因此不进入 v5 patch |
| `navv5/navanav.c` 的行尾 | 原文件是 **CRLF**（唯一一个），本次随编辑统一成 LF | `check_navv5.py` 用 `read_text()` 归一化比较，行为不变；LF 才能让 v5 patch 正常生成 |
| `navv5/osd_off.c`、`osd_off.h` | 与 navv4 **逐字节相同** | navv5 的 checker 本来就断言这一点 |

`navv5/out/protected-before.txt` 基线被**有意刷新**（两次）：第一次因为 navv4 的源码按 P0 修改
（脚本会打印 “baseline taken now -- 505 protected files”），第二次因为 navv4/README.md 的
文档更新（只改了 1 行清单，diff 已核对为 `port/gx9/navv4/README.md` 一项）。旧基线保留为
`navv5/out/protected-before-20261208.txt`。`build_navv5.sh` 的 `PARENT_BIN_SHA` 改为新 navv4
哈希（`c73e051c…`），构建前后都会复核。

## 5. 测试：新增 + 修改

**新增 `test_navv4_hooksafe.py`（57 条断言，H1–H7）**，在 navv4/navv5 两个构建里都对本 BIN 跑：

- **H1**（7）正常释放后：站点回原值；**48 B trampoline 仍是完整 blob、不是 0xFF**；`rel=0` 等。
- **H2**（4）释放后把旧 `B.W` 写回站点（模拟另一核 I-cache）：直接调 `hook_swap()` 返回 0、
  `*idxp` 未动；整条 wrapper 路径**真的 swap**（`eglSwapBuffers` 跑到）、无 fault。
- **H3**（8）站点已是我们的 B.W + 槽位里是旧字面量的 stub：install **收养**，`verdict=HOOKED`、
  `why=0`、`cleaned=1`、`sitew=` 是那个 B.W；字面量被改成本 payload 的 `hook_swap|1`；释放后站点回原值。
- **H4**（6）站点是别人的 4 字节：`verdict=REFUSE`、`why=0x21`、`sitew=0x12345678`、不写槽位。
- **H5**（8）用代码钩子在 `ICIALLU` 处把刚写回的字再次改掉（模拟“写了没生效”）：日志 `rel=0x41`、
  站点仍补丁态、**trampoline 不擦**，且旧 B.W 进来仍 pass-through。
- **H6**（8）同一份 RAM 连续两次 install→release：第二次 `verdict=HOOKED cleaned=1`，不 REFUSE、
  不泄漏槽位，两次释放都回原值。
- **H7**（15，另 main() 1 条符号检查）OSDOFF：释放后 applier 回原值而 **28 B trampoline 保留可执行**（`osdrel=0`）；
  applier 已是我们的 B.W 时收养并改写字面量；别人的 applier 字 → `osdst=49 (0x31)`、`osdsite=` 实际字、不覆盖。

**修改的既有测试**：

| 文件 | 变化 | 原因 |
|---|---|---|
| `test_navv4_osdoff.py` | **38 → 43** 条 | O3 由“槽位回到 0xFF”改为“槽位仍是可执行 blob + `osdrel=0`”；O1 增加 `osdsite=` 两条；O4 增加 `osdrel=0x42` 一条 |
| `test_navv4_novahold_regression.py`（新增运行器） | **124 → 128** 条 | 复用受保护的 `novanav/test_novanav_regression.py` 的 KEYADDR=0 机制，只把 **1 条被 P0-1 取代的断言**（“pixel-guard REFUSE 后槽位擦回 0xFF”）换成更强的 5 条：槽位仍是 `2de90f50` 起头的 stub、不是 0xFF、字面量指向本 payload、旧 B.W 跳进来 pass-through 且真的 swap |
| `build_navv4.sh` / `build_navv5.sh` | 增加 hooksafe 套件；回归改用 navv4 的本地运行器 | 受保护的 novahold 套件本身一个字节没改；被取代的断言在运行器 docstring 里逐条说明 |

**断言总数（脚本打印的 `N checks, 0 failed` 之和；navv5 另含 `verify_mutekey_site.py` 的 19 条）**：

| 载荷 | 修前 | 修后 | 差 |
|---|---:|---:|---:|
| navv4 | 1,198（329+406+38+263+38+124） | **1,264**（329+406+38+263+**43**+**57**+**128**） | +66 |
| navv5 | 1,390（366+19+136+406+38+263+38+124） | **1,456**（366+19+136+406+38+263+**43**+**57**+**128**） | +66 |

+66 = OSDOFF +5（O1×2、O3×2、O4×1）+ 新增 hooksafe 57 + novahold 回归 +4（替换断言 1→5）。
静态检查 329/366 条**数目不变**（站点三态是行为变化，不是新的静态常量）。

## 6. 重建结果（两棵树都从零重建、全部断言通过）

```
sh port/gx9/navv4/build_navv4.sh   → PASS
  329 + 406 + 38 + 263 + 43 + 57 + 128 = 1264 checks, 0 failed
  out/GX9LDR_NAVV4.BIN  207,792 B  sha256 c73e051c…ae3ab

sh port/gx9/navv5/build_navv5.sh   → PASS
  366 + 19 + 136 + 406 + 38 + 263 + 43 + 57 + 128 = 1456 checks, 0 failed
  out/GX9LDR_NAVV5.BIN  208,780 B  sha256 aeba46c0…6459f
```

两棵树都：受保护 BIN 前后 sha256 相同；受保护源码清单前后相同；两次独立链接逐字节相同；
`NOVALANG.BIN` 49584 B / `dfa9ce19…` 不变；父 BIN（navv5 要求 navv4）哈希一致。

## 7. 桌面卡包（4 张，已重做）

工具：`python port/gx9/mk_cards_navv45.py`（只换 `GX9LDR.BIN`；`NOVAHOLD.CFG`、`怎么用.txt`
按 sha256 前后比对确认**一个字节没动**；`NOVALANG.BIN` 必须是 49,584 B / `dfa9ce19…`；
每张卡再调 `python port/gx9/check_card_cfg.py <CFG>` 并要求 PASS）。

| 卡 | 旧 BIN | 新 BIN（= out 产物） | CFG（未动） | 怎么用.txt（未动） | CFG 校验 |
|---|---|---|---|---|---|
| `GX9卡-navv4-OSDOFF0` | 207,472 `ee57f176…` | **207,792 `c73e051c…`** | `edd787fc…` (276 B) | `6d6bf93d…` (1,821 B) | **PASS** |
| `GX9卡-navv4-OSDOFF1` | 207,472 `ee57f176…` | **207,792 `c73e051c…`** | `e8014227…` (276 B) | `e3878ec9…` (1,843 B) | **PASS** |
| `GX9卡-navv5-全开` | 208,460 `5c6cc188…` | **208,780 `aeba46c0…`** | `0b5c4c66…` (301 B) | `1301e66c…` (1,886 B) | **PASS** |
| `GX9卡-navv5-只静音` | 208,460 `5c6cc188…` | **208,780 `aeba46c0…`** | `4f8e22d8…` (301 B) | `c713d1a9…` (1,892 B) | **PASS** |

四张卡：`GX9LDR.BIN` 的 sha256 与新产物一致；`NOVALANG.BIN` 全部 49,584 B / `dfa9ce19…`。

> 注意：navv5 两张卡的 `怎么用.txt` 里本来写着“GX9LDR.BIN（208,460 B）”。按本次要求
> “怎么用.txt 保留原有内容不动”，该字节数已过时（真实 208,780 B）；功能与按键说明不受影响。
> navv4 卡的文字没有引用 BIN 大小。若要把这句改掉，只需改卡上的 txt，不需要重编。

## 8. 残余风险 / 下一次真机飞行释放时最坏会怎样

**已经消除的**（本次三条）：

1. 释放/回滚后 trampoline 被擦成 0xFF，旧 `B.W` 跳进来当场崩 —— 现在**任何路径都不擦**；
2. 上一趟崩溃留下“站点=我们的补丁、槽位=旧 stub”时新飞行直接 REFUSE、站点永久停在补丁态 ——
   现在三态识别 + **收养**（或先修复站点再拒绝），不会再留永久补丁；
3. 写回不生效被当成成功 —— 现在回读 + `rel=`/`osdrel=` 如实上报，且不擦。

**下一次真机释放仍出问题时的最坏后果**（按严重度排）：

1. **写回失败但回读也恰好读到原值**（例如整条 cache line 被外部恢复）→ 站点其实还是补丁：
   不崩。旧 B.W 进 trampoline → `hook_swap` 因 `st.done=1` 直接返回 0 → **真 swap 照常发生**，
   画面正常回到相机。代价只是“funnel 还绕一趟 stub”，直到断电。
2. **写回失败且 `rel=0x41` 上报**：同上，站点留补丁、stub 留着，安全；日志会明确写出 `rel=0x41`
   （这是本次新增的唯一“可诊断”点）。
3. **跨 boot 窗口**：RAM 不清，新 payload 覆盖 `0x00A13000` 后、`entry()→install()` 跑起来之前，
   若固件恰好从旧 B.W 进 stub，stub 的字面量还指着**旧 payload 的 hook_swap 地址**。新 payload
   里那个地址可能已是别的函数 → 可能 fault 一次（loader3 abort 会 reset）。`install()` 一跑就会
   收养并改写字面量，窗口是“卡挂载回调到 install”的毫秒级，且只在这条链上发生。这是**尚未消除**的
   残余里最坏的一条，但它需要一个“上一次恢复失败 + 本次恰好在窗口内 swap”的双重条件。
4. **OSDOFF 恢复失败**：applier 留补丁，但 `g.installed=0` → filter 对所有记录
   `return 0`（原样 pass-through），相机 OSD 平面维持原状（可能还开着），**不崩**；下一次 install 收养。
5. **仍未修的 P0（不在本次范围）**：G2.1 站点是 4×`p_poke8` 而非单次对齐字存储、G2.6 没有跨核
   I-cache 失效/停核、G2.10 安装时没有停核。也就是说 **install 那一刻**仍可能被另一核读到半写的
   站点或旧 I-cache（本次只保证“恢复/回滚不再制造 0xFF 陷阱”和“收养不再 REFUSE”）。真机上若在
   **安装**瞬间崩，仍应怀疑这三条，而不是本次修的恢复路径。
6. **`st.done` 的跨核可见性**：ARMv7 普通内存、无屏障，另一核可能晚一点看到 `st.done=1`，多跑一次
   hook 逻辑（多计一帧或抑制一次交换）；不会崩，也不影响画面（下一帧就 pass-through）。

## 9. 证据文件

- 构建日志（本次运行的完整输出，已归档）：`port/gx9/navv4/out/build-fix-20261209.log`、
  `port/gx9/navv5/out/build-fix-20261209.log`；卡包运行：`reports/hook-safety-fix-2026-12-09-cards.log`。
  每次构建的 `build-info.txt` 在各自 `out/` 下。
- 反汇编/符号：`port/gx9/navv{4,5}/out/navanav.disasm.txt`、`navanav.readelf.txt`。
- 新测试：`port/gx9/navv4/test_navv4_hooksafe.py`（H1–H7，57 条）、
  `port/gx9/navv4/test_navv4_novahold_regression.py`。
- 卡包工具：`port/gx9/mk_cards_navv45.py`。
