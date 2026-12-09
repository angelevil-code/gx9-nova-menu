# redteam-navv11 — 对 `port/gx9/navv11/` 的独立证伪

> 2026-12-09 · 红队报告 · 只读复核（未改 `port/gx9/**` 源码、`repo/`、`_todo.json`、`CURRENT.md`、卡包）
>
> 结论先说：**字段映射没有找到错格**（6 个抽样 + 全部 16 个写目标逐条对过 `write_ins`）。
> 但“**16/16 用真固件字节端到端证通**”**不成立**：16 次真实 `0x04270042` 调用全部在 Unicorn 里
> 中途 abort，测试的 `Fw.run()` 把 `UcError` 吞掉，调用者从不检查；离线看到的“回读一致”是
> **处理器还没跑完时的中途快照**。此外，部分成功提交会由固件自己把 **设置总块 `eep_fix`（0x664 B）**
> 拷回 RAM 镜像，**静默改动别的声明字段**，而载荷只重读当前行、不刷新其它行。
> 因此：**现在只能按“只读页”上真机，不能按“真读写”上。**

---

## 0. 结论摘要

| 严重度 | 条数 | 一句话 |
|---|---:|---|
| **P0** | **2** | ①“16/16 真固件端到端”不成立：16/16 调用 abort，异常被测试吞掉；②部分成功提交（如 `0x007B`/`0x002A`）会静默改动别的声明字段（已见 Rec Quality、0x005B），页面不刷新 → 显示的“真值”会过期 |
| **P1** | **4** | ①`0x0007 Stabilizer` 行 state=2，分析报告自己说它“不是可选行”，navv11 仍把它算进 16 行可写，且 5 个选项全叫“0”，只有 0x05 能改到另一个值并读回；②`gen_fields.py` 把 GX80 的“无标签哨兵 0”当成标签“0”，Stabilizer 五个选项全显示“0”；③“断电全部复原”没有证据，`eep_fix` 是 RAM 里的设置总块，固件很可能把它持久化；④UI 把 state≠4 的值也列出来（0x0029 的 0x03、0x0007 的 0x00），选了必“未生效” |
| **P2** | **8** | 文档/测试自身的数字、顺序、口径问题（见 §2.3） |

**最危险的一条（按“上真机后果”排）**：
部分普通提交（如 `0x007B`/`0x002A`）会触发固件的 **`eep_fix` 设置总块→镜像整块回灌**（`0x03EAF000 → 0x0613B518`，`0x664 B`），
**改动用户没碰过的声明字段**；而载荷只重读当前行，菜单仍显示旧值。用户在过期显示上继续改下一项，
就可能把相机留在“他没选过”的设置组合里。这个风险在本次真实 dump 上已经**实测出现**
（`0x007B=1` 使 `0x0008 Rec Quality 0x0020→0x0021`、`0x005B 0x00→0x01`）。

**能不能上真机**：**不能按“真读写”上**。可以按“只读页”上（`P9REAL=0`，或回退 `REAL=0` 的 navv10 基线）做
真机观察；写路径要等 P0-1 的测试修复 + P0-2 的全镜像回归 + P1-1 的 state/label 处理之后，
再一行一行上机。

---

## 1. 我查了什么（覆盖与复算方式）

### 1.1 原始产物（全部自己读，不引用摘要）

- 源码/生成器/测试：`port/gx9/navv11/README.md`、`gen_fields.py`、`page0_fields.h`、`page9_fields.h`、
  `p23_fields.h`、`page0_live.c`、`page9_live.c`、`page0_page.c`、`pages_v11.c`、`p23_page.c`、
  `ui.c`、`navanav.c`、`navv11_harness.py`、`test_navv11_{fields,real,live,equiv,guard}.py`、`check_navv11.py`。
- 分析产物：`out/page0-map/items.json`、`out/page-map-others/items.json`；报告
  `reports/page0-map-2026-12-09.md`、`reports/page-map-others-2026-12-09.md`、`reports/navv11-2026-12-09.md`。
- 固件：`out/gx9_dec/03_program.bin`（`0x970000 B`，装载 `0x03E80000`）。
- 真机 dump：`out/ramdump/GX9RAM.BIN`（`GXRM`，13 个块；含 `0x03EAF000` 的 `0x3C00 B` 设置块、
  `0x06137C00` 的 `0x800 B` 镜像）。
- 产物：`out/GX9LDR_NAVV11.BIN`（`229840 B`，sha `08d1b7c0…`）、
  `port/gx9/navv11/out/navv11.bin`（`229800 B`，sha `7782e08a…`）、
  `out/NOVALANG_NAVV11.BIN`（`75008 B`，sha `7a5365dd…` = navv10 的那份）。

### 1.2 工具

- `capstone 5.0.7` 反汇编真固件；`unicorn 2.1.4` 起裸 ARM 上下文，直接调 `0x04270042`。
- `kit/callsites.py` 没有直接用它；我用的是“真固件 + 真 dump + 自己写的 hook”，原因见 Q1。
- 自写脚本在 `out/redteam-navv11/`（只新增，不碰源码）：
  `verify_writes.py`（写目标/PC/字段）、`probe16.py`（16 行异常探针）、
  `mirror_diff.py`（全镜像 diff）、`field_values.py`（其它声明字段的**逻辑值**变化）、
  `field_collateral.py`（逐字节归属）、`emulate_full.py`（映射 MMIO 后重跑）、
  `equiv_check.py`（REAL=0 独立复算）、`bitcheck`（位域逐位）等。
- 所有“数字”都用脚本复算；没有手算。

### 1.3 我跑过的套件（全部 0 failed）

| 套件 | 自报断言 | 我的结果 |
|---|---:|---|
| `check_navv11.py`（带 build 同款参数） | 148 | 148 / 0 |
| `test_navv11_fields.py` | 183 | 183 / 0 |
| `test_navv11_real.py`（真固件） | 90 | 90 / 0（**但见 P0-1：异常被吞**） |
| `test_navv11_live.py`（载荷 + mock 分派器） | 118 | 118 / 0 |
| `test_navv11_equiv.py` | 46 | 46 / 0 |
| `test_navv11_guard.py` | 51 | 51 / 0 |
| navv10 父级 6 套（104/129/76/70/42/45） | 466 | 466 / 0 |

合计 `636 + 466 = 1102`，数字本身对得上（见 Q7）。

### 1.4 我没做的

- **没有真机**，没有断电/上电，没有真实 EEPROM 读写；所有“持久化”结论只能是“未证实”。
- **没有重新构建**（用已发布 BIN；构建在我复核期间被另一进程重跑过，产物哈希仍是
  `7782e08a… / 08d1b7c0…`，逐字节可复现，所以我的证据仍对应当前产物）。
- 没有独立重跑页 2/3 的“8/5 个有 case 行”（只查了 24+16 个默认行）；没有 SMP/并发；没有像素级 UI 复核；
  没有 level-1 的真实屏幕交接。
- 没有把 32 个页 0 字段全部从固件重新推一遍（navv10 父级套件 + 我抽的 5 条 + 全部 16 条页 9 写目标）。

---

## 2. 问题清单

### 2.1 P0

#### P0-1 “16/16 真固件端到端”不成立：16 次调用全部 abort，测试吞掉异常

| 项 | 内容 |
|---|---|
| 位置 | `port/gx9/navv11/test_navv11_real.py:136-149`（`Fw.run()` 捕获 `UcError` 后 `return str(exc)`）；`:252-260`、`:333-336` 等调用点从不检查返回值；`:271` 仍断言 16/16。`port/gx9/navv11/README.md:26,245`；`reports/navv11-2026-12-09.md:16,69,240` |
| 现象 | 我用同一份 `Fw` 跑 16 行：**15 行 `Invalid memory read`**（`0x10000000` 或 `0x7C015090`），**1 行 `0x0027` 直接 `Invalid instruction`**（PC 跑到 `0x041B4CBC`）。16/16 都在字段 store 之后、handler 返回之前 abort；测试把异常字符串丢掉，继续读字段，于是“回读 = 请求”通过。把两个 MMIO 页 `0x10000000`、`0x7C000000` 映射成 0 后：**8/16 能干净跑完，8/16 仍 `Invalid instruction`**；而且 handler 尾部在 bare 模型停止点之后**还做了约 300–900 次额外写**（例：`0x007B` 3263→3558，`0x0022` 3800→4682）。 |
| 为什么是问题 | 这不是“真固件字节端到端”，只是“**在模型 abort 之前，字段 store 已经执行过**”。handler 的尾部（读外设、分支、再写）是未建模的，真机上它可能再改写、拒绝、或提交别的状态；离线回读是**中途快照**，不能支撑“写→回读→还原全部一致”的结论。整个“能不能上真机”的判断压在这条最硬的证据上，而它是空的。 |
| 建议改法 | ① `Fw.run()` 不要在测试里吞异常：`run()` 返回状态，所有调用点 `assert err is None`；有异常就让套件 FAIL。② 对 `0x10000000/0x7C015090` 做**确定性 MMIO stub**（固定值 + 记录读），要求 handler 干净返回到 `STOP`；如果做不到，就在 README/报告里把结论降级为“store 指令在 abort 前命中，handler 未完成”。③ 新增一条“completion”断言：只有 `emu_start` 正常停在 `STOP` 才允许写 `back`。④ 在报告里明确区分“字段 store 证据”和“commit 完成证据”。 |

#### P0-2 部分成功提交会静默改动别的声明字段；页面只重读当前行

| 项 | 内容 |
|---|---|
| 位置 | `port/gx9/navv11/page9_live.c:313-343`（`p9_commit` 只 `p9_read_raw(row)` 当前行，不刷新其它行）；`port/gx9/navv11/navanav.c:999-1001`（确认后只 `nav_redraw_mode`）；`port/gx9/navv11/ui.c:237-316`（`page_build()` 只在 `ui_init`/`ui_set_page` 调，`p9_refresh()` 只在 `pages_v11.c:38` 的 page build 里）；`README.md:28,359`；`reports/navv11-2026-12-09.md:190` |
| 现象（实测，真固件 + 真 dump） | ① 部分成功提交（`0x007B/0x0025/0x0019/0x0007/0x002A/0x0006`）后，固件把 **`0x664 B` 从 `0x03EAF000`（设置总块）整块拷到 `0x0613B518`（RAM 镜像）**；本次 dump 里有 16–17 B 与镜像不同。② `0x007B=1`（Snap Movie ON）后：`0x0008 Rec Quality` 从 `0x0020 → 0x0021`，`0x005B` 从 `0x00 → 0x01`。③ `0x002A=1`（Ex. Tele Conv.）后：`Rec Quality 0x0020 → 0x8020`。④ 把 `0x390C` 的 `eep_fix` 字改成与镜像的兄弟位不同，再写 `0x0025=1`：bit4/bit8 被改成 `eep_fix` 的值（即 **Picture Mode / Mic Level Disp. 两个页 9 设置被静默改掉**）。⑤ 写 5 → 写回 4 后，镜像里仍有 **33–35 B** 不是原值（例：`0x061384xx` 那一片 UI/结果区；`0x005B` 仍是 1）。⑥ 载荷的 `p9_idx[3]` 还是 0：菜单继续显示 `0x005B=OFF`，而字段已经是 ON，直到用户翻页重建。 |
| 为什么是问题 | `README.md:359` 说“每次真写都先读后写，**只碰 `items.json` 里 A/B 级证据的字段**”，`README.md:28` 说“位域只动一位”。**在效果层面这两句都不成立**：固件自己的提交路径会回灌整块 `eep_fix`、会把别的声明字段改掉。载荷既不知道、也不记录、也不刷新；用户在页 9 看到的“相机真实值”可能已经过期。这不是“写错地址”（地址我逐条验过），而是**写一个字段、静默改另一个字段**，属于 P0。 |
| 建议改法 | ① 每次 `p9_commit` 成功后调用 `p9_refresh()`（或至少重读所有字段），再做 redraw；日志里加 `p9chg` 记录“非目标字段变化”。② 离线回归改成“**整镜像 + 设置总块** before/after diff”，不是只读目标字段；把所有非预期变化列成断言（可以接受白名单，例如 UI 刷新 `0x061387B4`，但必须显式）。③ 如果固件的整块回灌不可接受，就别声称“只碰字段”；要么不做写，要么先证明 `eep_fix` 与镜像在真机上恒同步（目前没有证据）。④ 位域断言要加“`eep_fix` 与镜像兄弟位不同”的场景（见 `out/redteam-navv11/eep_divergence.log`）。 |

### 2.2 P1

#### P1-1 `0x0007 Stabilizer`：分析报告说“不是可选行”，navv11 仍算进 16 行可写

| 项 | 内容 |
|---|---|
| 位置 | `reports/page-map-others-2026-12-09.md:111`（“`0x07` 的 `state=2`（非 4）：按 page0-map 的口径，`state==4` 才是可选行；这一行即使有字段也不会被选中。”）和 `:380`（“`state==2/1` 的行（页 9 `0x07`…）**不是可选行**”）；`port/gx9/navv11/page9_fields.h:108`（`0x0007` 的 `gate=0`、`nsub=5`）；`test_navv11_real.py:239-240`（测试自己写“the analysis's non-selectable row”，然后在 `:271` 把它算进 16/16）；`README.md:26,257`；`reports/navv11-2026-12-09.md:240`（“16/16 可证，而不是 15/16”） |
| 现象 | 行表里 `0x0007` 的 **row state = 2**（不是 4）；navv11 的生成器只看 `sub_zero`/`gate`，不看 row state，所以把它当 REAL 可写。UI 给它 5 个选项；我逐值跑真固件：`0x01→0x04`、`0x02→0x05`、`0x04→0x04`、`0x05→0x05`、`0x00→0x04`（0x00 是 state=1，被闸门拒，且这次**干净返回**）。只有 `0x05` 是“能改到另一个值并读回来”；`0x04` 是当前值 no-op。 |
| 为什么是问题 | 相机自己的 UI 按分析口径**不会选中**这一行；载荷却把它做成可编辑，等于绕过了相机自己的可用性判断。加上 5 个选项全显示“0”（P1-2）和 1/2 被改写，用户根本无法预测自己选了什么。把 `0x07` 计入“16 行真写”是把“handler 肯收”当成了“相机可选”；这两个不是一回事。 |
| 建议改法 | ① 在生成表里把 row state≠4 的行标成 GATE/level-1（或至少加 `state` 字段让 UI 显示“当前不可选”），除非有新的真机证据说明 state=2 仍应强制可写；② 如果要保留“强制写”，必须在 README 一页纸里写清楚“15 行相机可选 + 1 行强制”，不能写“16/16”；③ 把 5 个值名修好（P1-2），并标注 1/2 的改写语义。 |

#### P1-2 Stabilizer 五个选项全叫“0”：把 GX80 的“无标签哨兵”当成了标签

| 项 | 内容 |
|---|---|
| 位置 | `port/gx9/navv11/gen_fields.py:132-136`（正则把“带引号的字符串”和裸 `0` 都抓进来）、`:152-153`（`strip('"')` 后 `0` 变成字符串 `"0"`）、`:208`（`all(x for x in g[1])`，`"0"` 是真值 → 通过）；生成结果 `page9_fields.h:77`、`page0_fields.h:83` |
| 现象 | `p9_nm_13[5] = { "0", "0", "0", "0", "0" }`（页 0 的 `p0_nm_18` 同样）。GX80 `natmenu_table.inc` 的 `nm_values[34..38]` 本来就是 `0`（无标签哨兵）；解析器把它变成字符串 `"0"`，`all(x)` 又认为非空，于是“GX80 原始值序列完全匹配”这条通道被误触发。 |
| 为什么是问题 | 用户看到 5 个一模一样的“0”，无法区分；这与生成器注释“labels only when … every label is non-empty”（`gen_fields.py:32-33`）在效果上相反。它是“不臆造名称”原则的反例：`0` 不是名称，是缺失。 |
| 建议改法 | ① 解析时把裸 `0` 映射成 `None`（或空串），`all(...)` 自然失败 → 回退到 `0xNNNN` 原始码；② 只对 `NM_K_LIST`/`NM_K_LISTSCREEN` 取 `nm_values`，跳过 `NM_K_SCREEN`（Stabilizer 就是 SCREEN）；③ 加一条生成器测试：任何 `nm[]` 元素不得是 `"0"` 或空；④ 页 0 的 `p0_nm_18` 一起修（继承缺陷）。 |

#### P1-3 “断电全部复原”没有证据；`eep_fix` 是 RAM 设置总块，固件可能持久化

| 项 | 内容 |
|---|---|
| 位置 | `port/gx9/navv11/README.md:358`（“只写 RAM … 不写任何非易失固件；**断电全部复原**”）；`reports/navv11-2026-12-09.md:190`（“断电/RAM 复原”）；`out/page0-map/items.json:constants.eep_fix = 0x03EAF000`；`out/page-map-others/items.json` 每行 `writes[]` 里的 `eep+off` |
| 现象 | `0x03EAF000` 是 `GX9RAM.BIN` 里的一个 `0x3C00 B` RAM 块（dump 块 `0x3eaf000`），分析报告称它“设置总块”；case 体（固件自己的 setter）双写 `eep+off'`。一次提交后固件还会把这块的 `0x664 B` 拷回镜像——这更像“设置存储”而不是普通缓存。没有断电实验、没有 NVM 证据。 |
| 为什么是问题 | 相机设置菜单的常识是“改了就记住”；固件把值写进设置总块，很可能在某个时机落盘。如果落盘，`断电全部复原` 就是**错的承诺**，用户会以为试错可以靠断电回滚。即使不落盘，也没有证据支持这句承诺。 |
| 建议改法 | ① 删掉“断电全部复原”这句，改成“写的是 RAM 设置块；是否持久化未验证，按会持久化对待”；② 如果要保留，做一次真机断电/上电实验（读回同一个字段）再写；③ 卡包里加“先记录原值”的提示；④ 评估 `REAL=0/P9REAL=0` 作为安全回退。 |

#### P1-4 UI 把 state≠4 的值也列出来，选了必“未生效”

| 项 | 内容 |
|---|---|
| 位置 | `port/gx9/navv11/page9_live.c:235-256`（`p9_choices` 直接返回 `nsub`；`p9_choice` 返回 `nm` 或原始码，不看 state）；`page9_fields.h` 的行 10/13（i.Resolution / Stabilizer）；`out/page-map-others/items.json` 的 `sub_states` |
| 现象 | 页 9 有两处 state=1 的值：`0x0029 i.Resolution` 的 `0x0003`、`0x0007 Stabilizer` 的 `0x0000`。UI 会把它们列进选项。真固件闸门 `0x0413C810` 只接受 state==4（反汇编：`ldrb r0,[r0,#2]; cmp r0,#4; bne → 0`）；我实测写 `0x0003` / `0x0000`：字段不变，镜像里只有 `0x061387B4` 的 2 字节 UI 刷新，没有设置写入。 |
| 为什么是问题 | 菜单提供“永远不可能成功”的选项，用户会反复看到“未生效”；虽然**没有危险副作用**（我实测过），但这是“真读真写”页面的诚实性问题。`README.md:210` 把它说成“运行期状态，设计不是 bug”，但这两条在**静态 dump 里就已经是 state=1**，不是运行期才变的。 |
| 建议改法 | ① page build 时读行表 `sub` 指针的 `state` 字节，把 state≠4 的项标灰/隐藏（或显示“不可用”）；② 如果保留，help 里写明“该值当前不可选”；③ 加测试：所有列出的 choice 的 state 必须 ==4（对当前 dump）。 |

### 2.3 P2（文档/测试自身，不影响功能但会误导复核）

| ID | 位置 | 现象 | 建议 |
|---|---|---|---|
| P2-1 | `test_navv11_real.py:13-20` | docstring 仍写“B 15 of the 16 … C the one row that cannot be proved: 0x0007”，但 B 组实际断言 16/16，C 组又证明 0x0007。读者会被自相矛盾的说明带偏。 | 改成“15 camera-selectable + 1 forced（state=2）”，或直接按 P1-1 处理。 |
| P2-2 | `reports/navv11-2026-12-09.md:266` | 文件清单写 `test_navv11_live.py 96 条`；README `:230` 和 `reports/navv11-2026-12-09.md:162` 都是 **118**，实跑也是 118。 | 改成 118；或删掉文件清单里的条数，只保留 README 的表。 |
| P2-3 | `README.md:30,206`；`reports/navv11-2026-12-09.md:20` | “REAL=0 与 navv10 **逐字节等价**”。实测：两个 payload 在公共 `221408 B` 里有 **197016 B 不同**；日志只有 `gxld=` 不同（sealed 时 `seal=` 也不同）；真正逐字节相同的是**冻结帧 `0x800000 B`、阴影块 `0x400 B`、16 步每步帧**。 | 改成“**观测等价**（帧/阴影/16 步哈希/日志字段；仅 `gxld`/`seal` 例外）”，不要写成镜像逐字节相同。 |
| P2-4 | `port/gx9/navv10/README.md:31`（继承）；`port/gx9/navv11/README.md:28` 只声明页 9 的 5 个 | “6 个位域其余位不动”不是 6/6 都验过：页 0 的 `0x0018`/`0x0017`/`0x007E` 有兄弟位断言；`0x0036` **写不进去**（word 不变，navv10 自己也把它列 UNPROVEN）；`0x008D` 写 bit26 会把整个字从 `0x0003882A` 改成“`eep_fix` 原值 `0x1013C82A` + setter 的 bit26 = `0x1413C82A`”，**兄弟位变了**；`0x007C` 是 nsub=0 只读。页 9 的 5 个（0x390C bit3/4/8/9、0x3910 bit11）在本 dump 上逐位只动一位，但这是“`eep_fix` 与镜像恰好相同”的结果（见 P0-2 ④）。 | 页 0 的“6 个”改成“3 个已验 + 1 个写不进 + 1 个会随 `eep_fix` 回灌 + 1 个只读”；页 9 的“5 个”加一句“仅当 `eep_fix` 与镜像兄弟位一致时”。 |
| P2-5 | `README.md:121`；`reports/navv11-2026-12-09.md:180-184` | 写的顺序是“回读 → 最后把 G_BLOCK 写回”；代码是 `p9_call()` 先恢复 G_BLOCK（`page9_live.c:100-101`），`p9_commit()` 再回读（`:328`）。 | 文档改成“p_call 返回 → 恢复 G_BLOCK → 回读”；或把 `p9_read_raw` 挪到 `p9_call` 内部、恢复之前（如果担心恢复动作影响结果——地址不重叠，影响不了，但文档要对）。 |
| P2-6 | `README.md:71-73` | “页 9 的 17 个字段的写指令全部在某个 case 体内”。实际上多数 `write_ins` 在 case 体调用的 setter 里（例：`0x000A` case `0x0426E3BC`，`write_ins` `0x041A10C0`；`0x005B` case `0x0426E7DE`，`write_ins` `0x04021350`）。可达性结论（只能经跳表进入 case → setter）成立，但“在 case 体内”不准确。 | 改成“写指令在 case 体可达的 setter 链上；17 条写路径都只能由 `0x0426E066` 的跳表进入”。 |
| P2-7 | README §7 的 `636 + 466`（= 1,102） | `636 + 466 = 1102` 数字对；但 466 条是 **navv10 自己的产物**的父级回归，不是 navv11 行为的断言。把两者相加叫“1,102 条断言”容易被读成“navv11 有 1,102 条证据”。 | 写成“navv11 新增 636 + navv10 父级 466（基线未变）”，不要给一个总数字当 navv11 的证据量。 |
| P2-8 | `port/gx9/navv11/ui.c:211-212` | 注释说“camera values … read at page build and **re-read after every commit**”；实际只重读被提交的那一行（`p9_commit`），其它行不重读（P0-2）。 | 改成“committed row is re-read; other rows refresh on next page build”，或实现全量重读。 |

### 2.4 证伪清单逐条回答（Q1–Q7）

| # | 问题 | 回答 | 证据 |
|---:|---|---|---|
| 1 | 字段映射有没有错一格？ | **没有发现**。6 个抽样（3A+3B）+ 全部 16 个写目标：`PC==write_ins` 且 `address==write_abs`，`read_field==write_target`，回读值对。 | §4.1；`all16_pc.log`、`verify_writes.log` |
| 2 | “写→回读→还原”会不会自证循环？ | **不是“我们写哪读哪”的自证**（载荷不直接 store 字段，是固件 setter 写的），**但也不是“设置生效”的证明**：回读是 RAM 镜像在**handler 未跑完时**的中途值；0x0007 的 1→4/2→5、`eep_fix` 回灌、未建模尾部都能让字段在我们写之外变化。 | §4.8；P0-1/P0-2 |
| 3 | `sub` 值表反查：挑的 state==4 值真可选吗？挑到 state 3/2 会怎样？ | 16 个选值都在值表里且 state==4，闸门 `0x0413C810` 只收 4；页 9 没有 state 2/3 的值，只有两处 state=1（`0x0029` 的 3、`0x0007` 的 0）——写了会被静默拒，字段不变，镜像里只有 `0x061387B4` 的 2 B UI 刷新。 | P1-4；`probe16.log`、`verify_writes.log` |
| 4 | 6 个位域的“其余位不动”是真固件字节还是 mock？ | 页 9 的 5 个：**真固件字节**，本 dump 上逐位只动目标位。页 0 的 6 个（继承 navv10）：只有 `0x0018/0x0017/0x007E` 有兄弟位断言；`0x0036` 写不进；`0x008D` 写 bit26 会把整字改成 `eep_fix` 值（兄弟位变）；`0x007C` 只读。 | P2-4；`bitcheck.log` |
| 5 | `REAL=0` 与 navv10 真的逐字节等价吗？ | **观测等价成立**：冻结帧/阴影块 0 差异、16 步每步帧相同、日志字段仅 `gxld`（sealed 另有 `seal`）不同、0 调用 0 store；**payload 不是逐字节相同**（197016/221408 B 不同）。REAL=1 对照能发现差异（336 B、页数 13 vs 10）。 | §4.4；`equiv_check.log` |
| 6 | 页 9 复用页 0 的假设：10 个同 id 行逐项相同用什么方法？会不会 mirror 基址不同？ | 两页行表的 `id/state/type/sub` 逐项相同（同 sub 指针/值表/state）；同一 id 在 page 0/9 两组 G_BLOCK 下 case 体执行轨迹逐 PC 相同（31–34 条），`write_ins/write_abs` 相同。**mirror 基址不同的担心可以排除**（写地址是 case 体常量，不走行表数据）。 | §4.3；`verify_writes.log` |
| 7 | 1,102 / 17/16 / 24/22 数得对吗？ | **636+466=1102 对**；页 9 **17 读/16 写**（gate 口径）、页 0 **24 读/22 写** 对。**但 `reports/navv11-2026-12-09.md:266` 把 live 套件写成 96 条，实际 118 条**（README/本报告/实跑都是 118）。 | §4.5；P2-2 |

---

## 3. 被推翻的结论（我们哪里说大了）

1. **“16/16 用真固件字节跑通写→回读→还原 / end-to-end”** —— **收回**。
   准确说法：**16/16 的字段 store 在模型 abort 之前执行；15/16 的 store 也把请求值读回；`0x0007` 的 store 后读回被 setter 改写；0/16 能证明 handler 跑完再返回**。
   证据：`out/redteam-navv11/probe16.log`（16 行 err）、`emulate_full.log`（映射 MMIO 后 8/16 完成、8/16 仍 invalid）。
2. **“每次真写只碰 items.json 里 A/B 级证据的字段”** —— **收回**。
   真实 dump 上 `0x007B=1` 改 `Rec Quality` 和 `0x005B`；`0x002A=1` 改 `Rec Quality`；`eep_fix` 整块 `0x664 B` 回灌；写回原值后仍有 33–35 B 非原值。
   （“载荷没有直接 store 字段”这句仍成立，见 §4；被推翻的是“效果上只碰目标字段”。）
3. **“位域只动一位 / 6 个位域其余位不动”** —— **收回通用性**。
   页 9 的 5 个在**本 dump** 上只动一位；但把 `eep_fix` 的 `0x390C` 兄弟位改掉后，`0x0025` 会改 bit4/bit8；页 0 的 `0x008D` 实测就把整个字改成了 `eep_fix` 值。
4. **“断电全部复原”** —— **没有证据，按会持久化对待**。
   `eep_fix` 是 `0x3C00 B` 的 RAM 设置块；固件双写它；没有上电/断电实验。
5. **“REAL=0 与 navv10 逐字节等价”** —— **收窄**。
   逐字节相同的是冻结帧/阴影/每步帧；payload 有 197016 B 不同，日志有 `gxld`（sealed 还有 `seal`）不同。
6. **“0x07 因此 16/16 可证，而不是 15/16”** —— **收窄**。
   在 handler 层，“写 5 能读回 5”成立；但分析报告自己把 row state=2 判为“不是可选行”，所以按分析口径，相机 UI 可选的是 **15 行**，`0x07` 是“强制写”的第 16 行。
7. **“写指令全部在 case 体内”** —— **改为**“在 case 体可达的 setter 链上”（P2-6，不影响可达性结论）。

---

## 4. 确认站得住的结论（红队也要写清楚哪些是真的）

### 4.1 字段映射没有错格：6 个抽样 + 全部 16 个写目标

我按 Q1 抽了 6 条（3 个 A、3 个 B；多于要求的 2+2），从 `items.json` 的 `write_ins`/`write_asm`
反查真固件，逐条起 unicorn 调 `0x04270042`，用 `UC_HOOK_MEM_WRITE` 检查“**PC == write_ins 且 address == write_abs**”：

| item | 级别 | kind | read/write target | write_ins | 实际 asm | PC/地址命中 | 回读 |
|---|---|---|---|---|---|---|---|
| `0x000A` Metering Mode | A | direct8 | `mirror+0x38F6` (`0x0613B586`) | `0x041A10C0` | `strb r4,[r5]` | 是 | 0001→0002 |
| `0x0029` i.Resolution | A | direct8 | `mirror+0x3928` (`0x0613B5B8`) | `0x040207E8` | `strb r2,[r1]` | 是 | 0000→0006 |
| `0x005B` Item 0x005B | A | direct8 | `mirror+0x39AD` (`0x0613B63D`) | `0x04021350` | `strb r0,[r1]` | 是 | 0000→0001 |
| `0x0025` Continuous AF | B | bitfield bit3 | `mirror+0x390C` (`0x0613B59C`) | `0x04022DC4` | `str r1,[r0]` | 是 | bit3 0→1 |
| `0x007E` Diffraction Comp. | B | bitfield bit11 | `mirror+0x3910` (`0x0613B5A0`) | `0x04022A7E` | `str r1,[r0]` | 是 | bit11 0→1 |
| `0x007B` Snap Movie | B | direct8 | `mirror+0x3A4D` (`0x0613B6DD`) | `0x04022FCA` | `strb r0,[r1]` | 是 | 0000→0001 |

另外，把全部 16 个可写行的 `write_abs`/`write_ins` 都过了一遍：**16/16 的 store PC 命中、地址命中**；
`read_field == write_target` 16/16（`out/redteam-navv11/all16_pc.log`）。
**没有发现“错一格”**；Q1 的最高危假设可以排除（至少对页 9 的 22 行）。

### 4.2 页 9 的读侧数字：17 / 16 / 1 / 5（自己从 dump 复算）

不引用 `items.json` 的 `live_values`，直接用 `P9F` 的地址读 `GX9RAM.BIN`，再查行表 `0x05EB23C0`
自己的值表：

- **17** 行有字段（8 A + 9 B）；**16** 行的当前值在值表里；**1** 行 `0x0008` 读 `0x0020` 但 sub 表为空（→“?”只读）；
  **5** 行无字段（`0x0023/0x0032/0x001F/0x0055/0x0028`）。`read=17 map=16 unk=1 none=5` 与 README 一致。
- 页 0：`P0F` 24 个字段（16 D8 + 2 D16 + 6 BIT），`0x0002`/`0x007C` 两个 gate → **24 读 / 22 写**，与 README 一致。
- 页 9 的 5 个位域：`0x0025` bit3、`0x002D` bit4、`0x0027` bit8、`0x002A` bit9（同一字 `0x390C`），
  `0x007E` bit11（`0x3910`）；真固件实测每个只动目标位（本 dump）。

### 4.3 页 9 复用页 0 的假设：站得住

- 10 个同 id 行（`0x06/07/0A/19/1F/29/32/55/5B/7E`）在两张行表里的 `id/state/type/sub` **逐项相同**
  （同一 sub 指针、同一值表、同一 state；`0x0007` 的 state=2 也是两边相同）。
- 用真固件分别以 page 0/table `0x05EB08E0` 和 page 9/table `0x05EB23C0` 调同一个 id：
  case 体执行轨迹**逐 PC 相同**（31–34 条指令），`write_ins`/`write_abs` 相同。
- 所以“mirror 基址不同 / 同 id 指向不同字段”的担心可以排除；写地址是 case 体里的常量，不走行表数据。

### 4.4 `REAL=0` 与 navv10：观测等价（不是镜像逐字节相同）

我自己用 `P11Machine` 并排 boot 两次（navv11 raw vs navv10 raw，剥 40 B 尾）：

- 冻结帧 `0x800000 B`：**0 字节不同**；阴影块 `0x400 B`：**0 字节不同**。
- 日志字段集：无新增/缺失；值只差 `gxld=`（sealed 时另加 `seal=`）；`cfg=`/`pages=`/`rows=` 相同。
- 16 步按键：**每一步帧相同、CRC 相同**；终值 15 项相同。
- REAL=0：`disp=[]`、`l1=l2=0`、镜像窗口 `writes=0`、无 `NAVW11.LOG`。
- **对照实验**（防止测试不敏感）：REAL=1 时 navv11 与 navv10 的帧差 **336 B**、页数 13 vs 10、日志多 10 个
  `p9*/p23*` 字段 → 这个比较是能发现差异的。
- 因此 Q5 的“等价”**在观测层面成立**；但“逐字节”只对帧/阴影成立，payload/日志不是。

### 4.5 数量与产物：1102、636、466、17/16、24/22、哈希/尺寸

- 6 个 navv11 套件实跑：148+183+90+118+46+51 = **636**；6 个 navv10 父级：104+129+76+70+42+45 = **466**；
  **合计 1102**，全部 0 failed。
- 页 9：**17 读 / 16 写（gate 口径）**；页 0：**24 读 / 22 写**（脚本复算，见 4.2）。
- 产物：raw `229800 B` / `7782e08a…`；sealed `229840 B` / `08d1b7c0…`；`sealed = raw + 40 B`；
  入口 `entry @ 0x00A13008`（`navanav.nm.txt`）；`NOVALANG_NAVV11.BIN 75008 B` 与 navv10 逐字节相同。
- 守卫：51 条全过，744 个受保护文件 path/size/mtime 不变，14 个 BIN 哈希不变。

### 4.6 写面确实很窄（这部分设计是好的）

- 载荷自身只有 **3 处 `p_call`**（`p0_call`/`p9_call`/`p23_open`），镜像窗口里的直接 store 只有
  `G_BLOCK`（`p_poke8/16/32`），没有直接写任何字段；`check_navv11.py` 的这条红线我复核过源码。
- 页 2/3：`p23_fields.h` 的结构体没有地址成员；`p23_page.c` 只有 level-1；我用真固件独立跑了
  **24+16 个默认行**，声明字段变化 **0/0**；页 2/3 的 8/5 个有 case 行载荷从不调用。
- `REAL=0` 的 0 调用/0 store 我独立复算过；`P9REAL=0` 的全只读我只跑了官方 live 套件（118 条中覆盖），没有单独独立复算——见 §6。

### 4.7 `0x0007` 的值映射（handler 层）

- 逐值真固件：`0x01→0x04`、`0x02→0x05`、`0x04→0x04`、`0x05→0x05`、`0x00→0x04`（拒绝，干净返回）。
- `0x05` 的闭环 `0x04→0x05→0x04` 在 handler 层成立；但“相机 UI 可选”不成立（P1-1）。

### 4.8 Q2 专项：回读不是“我们写哪读哪”的自证，但也不是“设置生效”的证明

- **读的是同一个字段**：`page9_live.c:65-73` 的 `p9_read_raw()` 读 `P9F[row].addr`；`p9_commit()` 在
  `p9_call(2, …)` 之后（`:327-328`）读它。16 个字段的 `read_field == write_target` 全部相同（我逐条验过）。
- **载荷不直接写该字段**：`p9_call()` 只写 `G_BLOCK` 的 5 个偏移（`:95-99`），然后 `p_call(0x04270043)`；
  字段是**固件自己的 case body/setter** 写的。所以不是“我们把值写在能被读回的地方”。
- **回读值确实可能因我们写之外的原因变**：
  ① `0x0007` 的 setter 把 1→4、2→5（实测）；
  ② 成功后固件把 `eep_fix` 的 `0x664 B` 整块拷回镜像（实测，见 P0-2）；
  ③ handler 尾部在我们模型 abort 之后还可能再写（见 P0-1）。
  因此“回读 == 请求”**不是恒等式**，`0x0007` 写 1 读 4 就是反例；它至少能证明“固件提交路径在那一刻
  产出了这个值”。
- **它不能证明的**：① 设置是否作用到硬件/画质/防抖；② 相机以后会不会重算/覆盖；③ 这个值在
  **handler 跑完之后**是否还是它——离线测试看到的是中途快照（P0-1）。载荷自己在真机上是等 `p_call`
  返回后再读，若尾部改写，它会显示“未生效”或回读值（fail-safe），但**其它字段的变化它看不见**（P0-2）。
- **结论**：**不是自证循环**（没有“我们写字段 → 我们读字段”的闭环），但证据强度低于文案：
  “真读真写”目前只能说到“**固件自己的提交路径在 RAM 镜像里写入了这个值，且我们在同一字段读到了它**”，
  不能说“相机设置真正生效/持久/最终”。

---

## 5. 如果就这样上真机：最坏后果

**前提**：载荷不直接写字段，只 `poke G_BLOCK → p_call(0x04270043)`；它不写 boot/固件；所以**不会刷砖**。
最坏是**相机设置被改乱/被持久化**，以及**屏幕/冻结交接**出问题。

1. **静默改别的设置（已实测）**：用户改 Snap Movie / Ex. Tele，固件回灌 `eep_fix` 设置块，`Rec Quality`、
   `0x005B` 等字段变了；菜单仍显示旧值。用户接着按旧值改另一项，最后相机停在一个他没选过的组合。
   如果这些字段影响录制（画质/防抖/长焦），**可能录出不符合预期的素材**——这是最实际的损失。
2. **页 9 显示过期**：提交后不 `p9_refresh()`；`0x005B` 会显示 OFF 而实际 ON。用户按显示做决定，信息是错的。
3. **强制写 state=2 的 Stabilizer**：相机自己的 UI 不选它；载荷强制写 5。handler 肯收，但相机是否在
   当前模式下真正接受、会不会改变别的模式状态，**未证实**；最坏是防抖行为/模式异常（可恢复，但用户难解释）。
4. **handler 尾部未建模**：16/16 调用在裸模型里 abort；真机上那 8 个“Invalid instruction”路径会读到真实外设，
   分支可能不同，可能再改写字段/提交别的状态。离线“回读一致”不能预测真机最终值；载荷自己的回读是
   fail-safe（不一致会显示“未生效”），但**其它字段的变化不会被发现**。
5. **断电不一定回滚**：`eep_fix` 是设置总块；如果固件落盘，`断电全部复原` 是错的，坏值会留着。
6. **level-1 屏幕交接未验证**：页 9 的 6 行 + 页 2/3 全部行会调固件打开处理器并立刻释放冻结；
   如果时序不对，可能黑屏/花屏/相机界面被盖住 → 需要 Fn2/关机。不会砖，但会吓人。

**结论**：**现在不能按“真读写”上真机**。可上的是：
- **只读观察**：`REAL=1, P9REAL=0`（页 9 全“?”只读，0 调用）或 `REAL=0`（navv10 基线）；
- 写路径要等：P0-1 的 completion 断言 + P0-2 的全镜像/设置块回归 + P1-1 的 state/label 处理；
- 第一次真机写：只开一行（建议 `0x000A`/`0x0029` 这种单一 D8，别先碰 0x07/位域），
  上机前记录整块 `0x03EAF000` + 镜像 `0x06137C00..` 的原始值；写后立刻读回并记录；
  断电/上电再读一次，确认是否持久化。

---

## 6. 覆盖边界（没查的，别当成“没问题”）

- 没有真机、没有断电、没有真实 EEPROM/NVM；P1-3 只能标“未证实”。
- 没有独立重推页 0 的 32 个字段（用了 navv10 的 466 条父级 + 5 个抽样 + 16 个页 9 写目标）；
  页 0 的 `0x36`“写不进”、`0x8D` 兄弟位变化是这次新发现的**继承问题**，不是 navv11 新代码。
- 没有查页 2/3 的 8/5 个“有 case”行的提交语义（navv11 不调用它们；只查了默认行）。
- 没有做 SMP/并发：真机上相机主循环可能与我们的 `p_call` 并发，回读与其它字段的变化有竞态可能。
- 没有做 UI 像素/截图复核；没有在真实浏览器里看菜单。
- 没有查 `kit/callsites.py` 本身；Q1 用的是独立 hook，不依赖它的输出。
- 没有验证 `check_card_cfg.py` 的两张卡（README 说 PASS；我没有打开卡包复核）。
- 没有验证 `build_navv11.sh` 的“两次链接逐字节相同”（构建期间另一进程重跑过，哈希未变，但我没自己跑链接）。
- `REAL=0` 的独立复算仍用项目的 `P11Machine`（同一模拟器），只是比较逻辑是我自己写的；没有换第二个模拟器交叉。

---

## 附录 A：复跑命令（全部只读）

```bash
cd <workspace>

# Q1/Q7：原有套件
python port/gx9/navv11/check_navv11.py --elf port/gx9/navv11/out/navv11.elf \
  --bin port/gx9/navv11/out/navv11.bin --sealed port/gx9/navv11/out/navv11.sealed.bin \
  --disasm port/gx9/navv11/out/navanav.disasm.txt --readelf port/gx9/navv11/out/navanav.readelf.txt \
  --json9 out/page-map-others/items.json --hdr0 port/gx9/navv11/page0_fields.h \
  --hdr9 port/gx9/navv11/page9_fields.h --hdr23 port/gx9/navv11/p23_fields.h
python port/gx9/navv11/test_navv11_fields.py
python port/gx9/navv11/test_navv11_real.py
python port/gx9/navv11/test_navv11_live.py --bin port/gx9/navv11/out/navv11.bin \
  --readelf port/gx9/navv11/out/navanav.readelf.txt
python port/gx9/navv11/test_navv11_equiv.py --bin port/gx9/navv11/out/navv11.bin \
  --navv10 out/GX9LDR_NAVV10.BIN
python port/gx9/navv11/test_navv11_guard.py

# 红队自写（只读固件/dump，不写源码）
python out/redteam-navv11/verify_writes.py      # Q1 + Q6（6 抽样 + 10 同 id）
python out/redteam-navv11/probe16.py            # 16 行 abort 探针
python out/redteam-navv11/emulate_full.py       # 映射 MMIO 后重跑
python out/redteam-navv11/mirror_diff.py        # 全镜像 diff（含 0x664 B 回灌）
python out/redteam-navv11/field_values.py       # 其它声明字段的逻辑值变化
python out/redteam-navv11/equiv_check.py        # REAL=0 独立复算 + REAL=1 对照
```

证据文件都在 `out/redteam-navv11/`：`verify_writes.log`、`probe16.log`、`emulate_full.log`、
`mirror_diff.log`、`field_values.log`、`eep_divergence.log`、`equiv_check.log`、`bitcheck.log`、
`all16_pc.log`、`readside.log`、`restore.log`、`p23_independent.log`、以及各套件的 `*.log`。
