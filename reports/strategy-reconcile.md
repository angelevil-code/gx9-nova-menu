# 本轮战略复核：验收台真相、全量移植 vs 载荷路径（T110）、台账口径校正

> 生成：2026-12-06 晚 · 角色：lead（根 agent）
> 只读输入：`reports/HANDOVER-2026-12-06.md`、`CURRENT.md`、`_todo.json`、
> `out/gx9_port/gx9_addrmap_final.tsv`、`build/gx9-rewrite-{build,literals}.log`、
> `build/gx9/tree/NOT_FOR_DEVICE`、`out/literals_explain.txt`（本轮生成）
> 写出：本文件、`out/literals_explain.txt`、`tests/todo_gate.py`（编码修复）
> **未改**：`repo/`、`build/gx9/tree*`、`out/gx9_port/*.tsv`、任何既有报告。
> 标注：`[O]` 直接观测、`[D]` 机械推导、`[I]` 推断。

---

## 0. 一页纸

| 问题 | 答复 |
|---|---|
| 验收台现在什么状态 | `python port/gx9/verify.py --no-suite` → **3 PASS / 1 WARN / 3 FAIL / 1 SKIP**，退出码 1。三个 FAIL 是 **M2 地址映射 37.5%**、**M4 字面量 639 处**、**M5 构建状态**；M6 本轮从 SKIP 刷新为 WARN（88.8%）。`[O]` |
| M5「构建失败」是真失败吗 | **不是编译器失败，是 fail-closed 生效**。构建日志首行是 `GX9-PARTIAL TREE: NOT FOR DEVICE -- unresolved v1.2 literals remain`，`NOVA.BIN` 确实产出了（607,084 B），但**每个树目录都盖了 `NOT_FOR_DEVICE`**，验收台拒绝把它算作产物——这是设计意图，不是缺陷。`[O]` |
| M4 那 639 处到底是什么 | **GX80 v1.2 的固件地址字面量**，分布在 28 个文件、524 个不同地址。其中 **`natmenu*` 占 399 处（62%）**，`natmenu_table.inc` 单文件 366 处。`[O]` |
| 全量移植的卡点能用离线办法解决吗 | **不能**。639 处里绝大多数是 ram 区状态地址（`0x1f6xxxx`/`0x1d6xxxx` 一类），而 ram 区映射是 **1/423**。解这些地址必须做逐地址差分实验，**必须相机**。`[D]` |
| T110 该选哪条路 | **产品走载荷/mod 路径，全量移植降为研究线**。理由见 §3：风险不对称 + 证据不对称。`[D]` |
| 哪些台账项其实已经完成 | **T118、T123 已被 T137/T138 覆盖**（OSD0/OSD1 已真机确认）。这是本轮最重要的口径校正，见 §4。`[O]` |
| 15 条 open 里几条不用相机 | **8 条纯离线**（本轮已派 5 个子 agent 覆盖），**3 条必须相机**（T65/T105/T109），**1 条要用户决策**（T44），**1 条本轮给结论**（T110），**2 条可关**（T118/T123）。`[D]` |

---

## 1. 验收台真实现状（M1–M8）

命令：`python port/gx9/verify.py --no-suite`（2026-12-06 21:11）`[O]`

| # | 指标 | 数值 | 阈值 | 结果 |
|---|---|---|---|---|
| M1 | 固件解密 | 36/36 节；不变量 17/17 | 节数一致 + 17/17 | **PASS** |
| M2 | 地址映射 | **344/917 = 37.5%** | PASS≥90% / WARN≥50% | **FAIL** |
| M3 | SDK 解析 | #error 0/43 = 100% | 0 error PASS | **PASS** |
| M4 | 字面量 | **639 处 / 524 地址** | 0 PASS / ≤10 WARN | **FAIL** |
| M5 | 构建状态 | error 0；entry 无；产物 无 | 0 error + entry + 产物受控 | **FAIL** |
| M6 | 图谱审计 | **88.8%（87/98）**，样本 11.6% | PASS≥90% 且样本≥30 | **WARN**（本轮刷新缓存后） |
| M7 | 真机证据 | 37 block / 70 轮 | ≥16 block 且 ≥10 轮 | **PASS** |
| M8 | 测试套件 | n/a | 由 run_checks.py 调起时跳过 | SKIP |

**M2 分区明细**（这是全量移植的成本表）：

| region | 已定/总数 | 百分比 |
|---|---|---|
| program_code | 169/261 | 64.8% |
| program_data | 113/117 | 96.6% |
| postboot | 39/73 | 53.4% |
| **ram** | **1/423** | **0.2%** |
| settings_ram | 22/43 | 51.2% |

**一个必须记下的事实**：`CURRENT.md` 写「地址映射 347/917」，验收台实测是 **344/917**。`[O]`
差的 3 条来自 map 文件在 18:54 之后又被改过（`map_audit.json` mtime 08:41 早于 map mtime 18:54，
M6 就是因为这个才 SKIP）。**以后引用数字一律以 `verify.py` 实跑为准，不抄状态板。**

### 1.1 M6 从"看不见"变成"看得见"（本轮刷新）

`out/gx9_port/map_audit.json` 之前早于 map（08:41 vs 18:54 → 缓存失效 → M6 SKIP）。
本轮实跑 `python port/gx9/map_audit.py`（约 3 分钟，21:13:48–21:16:53）后 M6 有真数字：`[O]`

| 项 | 数值 |
|---|---|
| anchors | +638 pairs（`anchor_map.tsv`） |
| mapped pairs | 847 |
| 有 ≥1 个已映射被调用者的对 | 98 |
| **调用边一致** | **87 / 98 = 88.8%** |
| class anchor | 34/39 = 87.2% |
| class high | 53/58 = 91.4% |
| class medium | **0/1 = 0.0%** ← 唯一一条 medium 就不一致，提示 medium 档可能系统性偏松 |
| 样本覆盖 | 98/847 = **11.6%**（阈值要求 ≥30%，这是第二个 WARN 来源） |

**11 对「0 一致」可疑边**（本轮实测），最可疑的一条：

```
src 0x0023096c -> dst 0x0417ecc2   (4 mapped callees, none matched)
```

4 个被调用者**全都已映射却一个都不匹配** → 几乎必然至少有一个映射是错的。
这条比盲扫 261 个地址划算得多：只要找出 4 个 callee 里"改哪一个能让 3/4 对上"，
就能**直接产出一条映射修正**。已把这 11 对作为**现成负样本**同步给 `addrmap-batch`，
用于校准它的助记符预筛 + token 比对评分器（能把这些对判低分 = 评分器有判别力）。

---

## 2. M4/M5 的根因链（一句话版）

```
repo/developer/ (GX80 v1.2 源码)
   │  rewrite_gx9.py：v1.2 字面量 --(v13 列)--> v1.3 --(GX9 map, class high|single)--> GX9 地址
   │  两级都必须解析，任一处缺失 → 保留原 v1.2 字面量
   ▼
build/gx9/tree/   ← 仍含 639 处 GX80 字面量 → 盖 NOT_FOR_DEVICE
   │  build.sh 照常编译（编译本身 0 error，NOVA.BIN 607,084 B）
   ▼
check_literals.py  → REFUSED（退出码 1）→ 验收台 M4 FAIL
verify.py M5       → 拒绝把 NOT_FOR_DEVICE 树的产物算作 release → M5 FAIL
```

**结论**：M4 与 M5 是**同一个根因**的两个观测面，不是两个独立 bug。
只要 639 处不清零，M5 就永远 FAIL —— 而且**它应该 FAIL**（`rewrite_gx9.py` 的注释原话：
"A tree with raw v1.2 addresses in it is worse than no tree: it builds, and then writes the
wrong code into someone's camera."）`[O]`

### 2.1 639 处的分布（本轮实测，`out/literals_explain.txt`）

`--explain` 输出 971 条匹配：**地址 634 / 字符串 6 / 注释 327 / 白名单 4**。
注释不计入门禁，故门禁数是 639（`--max-print 0` 口径）。地址类按文件聚合：`[O]`

| 文件 | 地址处数 | 说明 |
|---|---|---|
| `src/natmenu_table.inc` | **366** | 原生菜单表，一行一条地址；**单文件占 57%** |
| `src/natmenu.c` | 33 | 菜单逻辑 |
| `src/gx80_state.h` | 26 | 状态字集中定义 |
| `src/expo.c` | 22 | 曝光 |
| `src/g9_camset.c` | 20 | 相机设置 |
| `src/native.c` | 20 | |
| `src/disp.c` | 19 | **显示簇（部分已有 GX9 实测值）** |
| `src/theme2_layout.inc` | 18 | 主题布局（与 T59 调色板相关） |
| `src/feat.c` | 16 | |
| `src/hud.c` | 16 | **显示簇** |
| `src/opengate.c` | 15 | |
| `src/usbcam.h` | 9 | |
| `src/fw.c` | 6 | **显示簇** |
| 其余 15 个文件 | ~60 | |

**家族聚合**：`natmenu*` = **399 处（62%）**；显示簇 `disp.c+hud.c+fw.c` = **41 处（6.4%）**。

### 2.2 为什么"显示簇"不能一口气消掉

显示簇那 41 处里，`SCR_LCD 0x03dc3058`、`OSD0 0x0564cd00`、`OSD1 0x059d0d00` 在 map 里都是
**REFUSE**（`out/gx9_port/gx9_addrmap_final.tsv:891/908/909`）。`[O]`

我们**确实**有它们的 GX9 实测值（`0x07F98248` / `0x09A2C800` / `0x09DB0800`，见 §4），
但 `rewrite_gx9.py` 要求**两级**解析：还缺 v1.2→v1.3 那一级，且这些是 ram 区地址，
把"运行期实测值"写进源码常量需要额外证明**跨启动稳定**。所以即便把显示簇全部提升，
也只降到 ~598 处，**离 0 还差得远**。

**这就是必须做取舍的原因。**

---

## 3. T110 决策：产品走载荷/mod 路径，全量移植降为研究线

### 3.1 两条路的证据对比

| 维度 | 全量移植（换 NOVA.BIN） | 载荷/mod 路径（`a:\GX9LDR.BIN` + 钩子） |
|---|---|---|
| 当前证据 | 编译 0 error，但 639 处字面量未解、树 `NOT_FOR_DEVICE`、**无 release 产物** `[O]` | **9 项能力全部真机验证**（HANDOVER §一），含写内存/刷包/装钩子/跑载荷/dump/上屏/NOVA 出图 `[O]` |
| 还差什么 | 639 处字面量清零；其中 ram 区 422/423 未解 → **逐地址差分实验**，成本无上界 `[D]` | 画面稳定（时序，本轮在做）、UI、若干 RAM 值 |
| 产物大小 | NOVA.BIN 607,084 B，要整体覆盖固件 | 载荷 6,292 B，卡上放一个文件即可撤除 |
| 失败后果 | 地址写错 = **把错误代码写进别人相机**；HANDOVER §五：**相机无变砖恢复方案** | 载荷只在 RAM 里动；拔卡/删文件即恢复；已实测断电复位 |
| 可逆性 | **不可逆**（无恢复方案） | **完全可逆** |
| 已达成的可见效果 | 无（树不能上机） | 屏幕上真的出现了我们的像素与 NOVA 渲染的图 `[O]` |

### 3.2 结论

**产品线走载荷/mod；全量移植保留为研究线，只在"某个 RAM 地址被差分实验解出来"时推进一格。**

三条支撑理由（都可复核）：

1. **风险不对称**：载荷路径已反复证明可逆、断电复位；全量移植要整体覆盖固件，而项目自己写明**无变砖恢复方案**。在无恢复手段的前提下做不可逆替换，不是工程选择问题，是红线问题。
2. **证据不对称**：载荷路径 9/9 有真机证据；全量移植的关键前提（ram 映射）是 1/423，且 62% 的字面量集中在菜单表这种**纯 RAM 地址表**上——它不会因为再多读几份文档而自解，只能靠差分实验一个个钉。
3. **交付价值**：用户要的是"在 GX9 上看到 NOVA 的东西"。这一点已经达成（T137/T138），现在缺的是**稳定**和**像界面**，这两件事都在载荷路径上，且不需要碰闪存。

### 3.3 对台账的处置

- **T110** → 本轮关闭，`verify=reports/strategy-reconcile.md §3`。
- 全量移植相关（T05/T17/T113、M2/M4/M5）**不关闭**，但**改变定位**：从"交付阻塞项"变为"研究线的进度指标"。报告里引用 M2/M4/M5 时须注明这一点，否则容易把研究线误读成交付线。

---

## 4. 台账口径校正：OSD0/OSD1 已真机确认，T118/T123 已被 T137/T138 覆盖

### 4.1 事实

`CURRENT.md` §四 与台账 T118/T123 仍写着「等 OSD0」「OSD 缓冲二次定位」，但：

| 证据 | 内容 | 时点 |
|---|---|---|
| **T137（done）** | 载荷直接写 `0x09DB0800`/`0x09A2C800`，**用户目视确认**屏幕出现品红/白棋盘 | 真机 |
| **T138（done）** | NOVA 渲染器真机 `osd0=0x09A2C800 osd1=0x09DB0800 stride=5120` → `verdict=PRESENT wrote=1 passes=140 samples=2048 alpha_ok=1973`，屏幕见黑白棋盘+品红/蓝块 | 真机 |
| **HANDOVER §二** | 把「帧缓冲（物理）A `0x09DB0800` / B `0x09A2C800`」列入「关键地址（真机实测/三方互证）」 | 21:02 交接 |

**写入某地址后屏幕出现该图案 ⇒ 该地址就是扫描输出缓冲。** 这是直接的物理证据，
比任何静态推导都强。`[O]`

### 4.2 口径差异的成因（必须记录，但不改旧报告）

`reports/nova-display-port.md`（成文 19:43–20:17）在 §197 写「**未上机确认**」是**正确的**——
该报告成文时真机还没跑。真机结果（T137/T138）在之后产生。**这是时间差，不是矛盾。**

按本项目既有约定（`nova-display-port.md` §9「与既有报告的口径差异，如实记录，不改旧报告」），
这里**不改**那份报告，而是记录：**凡引用 `nova-display-port.md` §197 的"未上机确认"，
须同时引用 T137/T138 的实测结果。**

### 4.3 处置

- **T118**（L1 最小上屏载荷，等 OSD0）→ **关闭**。两重理由：
  ① 其目标"在 GX9 上画出一帧我们的像素"已由 T137 达成，NOVA 渲染器版本由 T138 达成；
  ② 其**唯一的编译期阻塞条件已解除并实测构建通过**，见 §4.4。
- **T123**（OSD 缓冲二次定位）→ **关闭**。缓冲地址已由 `reports/surface-hunt.md` 推导 + T137/T138 实测确认；
  不再需要扩 dump 到 `0x07C00000/0x09000000` 窗口。
- **T133**（每帧 OSD 发布函数 + `req[]` 结构）→ **保持 open**，但**理由变了**：
  它不是"为了找到缓冲地址"（已解决），而是"为了找一个每帧必经、可安全插入重绘的点消除闪烁"。
  这正是 HANDOVER §四第 1 条"让画面稳定"。本轮已派子 agent 专攻。

### 4.4 本轮实测：T118 的编译期约束已解除，`min.c` 构建通过

T118 原文要求「`OSD0` 未定则 `#error`」。现在 `OSD0` 已由真机确认，于是直接把实测值喂进去：

```
sh port/gx9/nova_min/build_min.sh --osd0=0x09A2C800
  → 40 passed, 0 failed（静态红线）
  → 23 checks, 0 failed（host selftest：写边界 / fail-closed / fs 失败路径）
  → artefact: out/real/GX9LDR.BIN (4,372 B)
```

`[O]` 关键交叉验证：`min.c` 里 `_Static_assert(OSD1_BASE == OSD0_BASE + OSD_FRAME)`，
用 `OSD0=0x09A2C800` 自动推出 `OSD1=0x09DB0800`，而 `0x09DB0800` 正是**另一条独立路径**
（`surface-hunt.md` 从表面记录 `+0x10/+0x14` 读出的实测值）给出的数字。`[O]`

**两条独立路径得出同一对地址 ⇒ OSD0/OSD1 的确认是可信的，不是循环论证。**

附带价值：`min.c` 运行时不只是画像素，它还会**只读校验**两块缓冲是否持有同一幅画面
（`WHY_DIFF 5`）。相机一回来，跑这个载荷就等于对"OSD0 地址正确"再做一次自证——
比纯静态断言更强。

---

## 5. 15 条 open 的分类（决定本轮怎么排）

| 类别 | 条目 | 本轮处置 |
|---|---|---|
| **纯离线（可并行）** | T05、T17、T113（地址映射/字面量）、T57、T58、T59（LVM/4K/调色板）、T80（文档精读）、T133（每帧发布点） | 已派 5 个子 agent 覆盖 |
| **必须相机** | **T65**（画幅比例值↔档位）、**T105**（装真 loader stub，要写闪存）、**T109**（扩展 dump 20 块） | 相机未接，本轮无法推进；见 §6 |
| **要用户决策** | T44（30 分钟相机流程 + 上机路线选择） | `reports/hardware-runbook.md` 已有对应章节，待用户确认走哪条 |
| **本轮给结论** | **T110** | §3，本轮关闭 |
| **可关（已被覆盖）** | **T118、T123** | §4，本轮关闭 |

**关键路径判断**：9 条 open 里 3 条硬依赖相机，且其中 T109（扩展 dump）是解 ram 423 个地址的唯一手段——
而 ram 是 M2/M4 的主缺口。**相机不在线 = 全量移植线完全停滞；载荷线只剩时序与 UI。** `[D]`

---

## 6. 真机状态（本轮实测）

```
python port/gx9/usb_read.py --list
  → no Panasonic USB device at all -> cable/port/power problem, or camera is off
```

交叉验证（Windows PnP，`Get-PnpDevice -PresentOnly`）`[O]`：

| VID:PID | 设备 |
|---|---|
| `0C45:6A09` | Integrated Webcam（笔记本内置） |
| `8087:0026` | Intel Wireless Bluetooth |
| — | **无任何 `04da:*`（Panasonic）设备** |

**结论**：相机当前不在线（关机 / 未插 / 未进 service 模式）。所有需要真机的项本轮不可能推进。

**给用户的动作**：按 `reports/hardware-runbook.md` §0.1 进 service 模式，确认 PnP 里出现 `04da:2370`。
离线产物本轮会全部准备好，相机一上电即可按 runbook 顺序跑。

---

## 7. 附带修复与缺陷发现

### 7.1 修复：`todo_gate.py` 在 GBK 控制台崩溃

| 项 | 内容 |
|---|---|
| 现象 | `UnicodeEncodeError: 'gbk' codec can't encode character '\u2194'`，台账**打印到 T05 就中断**，看起来像门禁挂了 |
| 修复 | 显式把 stdout/stderr 切 UTF-8（`errors='replace'`）。**不改任何判定逻辑**，退出语义不变（有 open → 1） |
| 验证 | `python tests/todo_gate.py` → 无 Traceback，完整打印 138 条，`open = 15`，退出码 1 `[O]` |

### 7.2 缺陷发现：台账 78% 的 `verify` 是同一句占位证据（**严重**）

**事实** `[O]`：`_todo.json` 138 条只有 31 个不同的 `verify` 字符串，其中 **108 条共用同一句**：

```
out/ram_literals_final.tsv：resolved 7 / candidate 98 / refuse 333；结论=按区域重排…TCB 平移 +0x44FD74C、菜单页0 +0x418FE2C
```

这句与绝大多数条目标题无关：T01（固件包校验）、T40（loader stub 288 B/57 检查）、T104/T105（装 hook / 真 loader）、T106（卡启动链）——**全都指到同一份 literals TSV**。
台账 schema 只有 `id/title/status/why/updated/verify`，没有别的证据字段，所以这 108 条**按项目硬规则 3 等于没有出处**。

**为什么之前没被发现（值得记一笔）**：我第一轮做的是"检查 `verify` 里提到的路径是否存在"，
`out/ram_literals_final.tsv` **确实存在**，于是 119 条全部判为合格。
**"路径存在"≠"证据对应本条"** —— 这是本次审计方法本身的缺陷，记在这里防止再犯。
真正的检查必须是「标题断言 ↔ 证据内容」的语义对应，不是路径存在性。

**影响**：台账是本项目的项目管理骨架（`AGENTS.md` 硬规则 B/C 都建立在它上面）。
78% 的条目证据失真，意味着"收工时 open=0"只能说明状态被改了，**不能说明每件事真有出处**。

**处置**：已派子 agent `ledger-evidence` 做逐条回溯，产出**补丁** `out/verify-repair.json`
（不直接改台账，由 lead 复核后应用）；找不到证据的条目一律写 `EVIDENCE-MISSING`，**不许编**。
本轮 lead 新关闭的条目（T110/T118/T123 等）全部写**真实可核**的 `verify`，作为新口径的样板。

**另注**：正因为这个缺陷，本报告 §4 对 T118/T123 的关闭**不以台账 `verify` 为依据**，
而是以 `HANDOVER` §二 + 本轮实跑（`build_min.sh --osd0=0x09A2C800` 40+23 项全过）为依据。

---

## 8. 出处

| 结论 | 出处 |
|---|---|
| M1–M8 数值与三个 FAIL | `python port/gx9/verify.py --no-suite`（本轮实跑，21:11） |
| 344/917 与分区明细 | 同上 M2 明细；`out/gx9_port/gx9_addrmap_final.tsv` |
| 639 处 / 524 地址 / 28 文件 | `build/gx9-rewrite-literals.log`；`python port/gx9/check_literals.py --tree build/gx9/tree` |
| NOT_FOR_DEVICE 与 607,084 B | `build/gx9/tree/NOT_FOR_DEVICE`；`build/gx9-rewrite-build.log`（首行 + `release:` 行） |
| 显示簇 41 处在 map 里是 REFUSE | `out/gx9_port/gx9_addrmap_final.tsv:891,908,909` |
| 两级重写与 fail-closed 契约 | `port/gx9/rewrite_gx9.py` 文件头 docstring |
| OSD0/OSD1 真机确认 | `_todo.json` T137/T138；`reports/HANDOVER-2026-12-06.md:30` |
| "未上机确认"的时点成因 | `reports/nova-display-port.md:197`（成文 19:43–20:17）vs 交接 21:02 |
| 无变砖恢复方案 | `reports/HANDOVER-2026-12-06.md:61` |
| 相机不在线 | `python port/gx9/usb_read.py --list` + `Get-PnpDevice -PresentOnly` |
| `min.c` 构建通过 40+23 项 | `sh port/gx9/nova_min/build_min.sh --osd0=0x09A2C800` → `out/real/GX9LDR.BIN` 4,372 B；`out/real/build-info.txt` |
| loader stub 57/57 | `python port/gx9/check_loader.py` → `SUMMARY: 57 passed, 0 failed`（本轮实跑） |
| 台账 108/138 共用同一 `verify` | 对 `_todo.json` 的统计（31 个不同 verify 字符串，最大重复 108）；见 `out/verify-repair.json`（修复补丁，待复核） |
| 字面量按文件分布（366/33/26…） | `out/literals_explain.txt`（本轮生成，971 条匹配） |
