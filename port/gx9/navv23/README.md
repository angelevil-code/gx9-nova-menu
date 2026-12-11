# navv23 — navv19 + 提交护栏（读-改-写 + 掩码 diff + 超范围自动回滚）

> 2026-12-11 · 交付目录 `port/gx9/navv23/` · 发布物 `out/GX9LDR_NAVV23.BIN`
> 父版本 navv19（`out/GX9LDR_NAVV19.BIN`，sha256 `c737e1bd…7c57273`，只读输入）
> 依据：`reports/p0-rest-rows-2026-12-11.md`（13/14 条未开放行在 abort 之前已经改了别的行的字段）
> 与 `reports/brand-sweep-2026-12-11.md` §2.3 建议 1（FX30 的事务判据：白名单/最大改动/读回 diff/计数器豁免/自动回滚）

---

## 0. 一句话结论

navv23 只加一件事：**给每一次页 0 / 页 9 的二级提交包一层护栏**。`SUBMIT_GUARD=0`（默认）时护栏代码
一行不跑、日志一个字段不加，**与 navv19 逐字节等价**（`test_navv23_equiv.py` 86 checks，帧缓冲 /
日志 / 补丁字 / 存储审计 / 卡上文件全等）；`SUBMIT_GUARD=1` 时每次提交按五步走：

| 步 | 做什么 | 代码 |
|---|---|---|
| 1 | 提交前快照 live RAM（三块，见 §2） | `sg_begin()` |
| 2 | `G_BLOCK` + `p_call(0x04270043)`（navv10 起就在用的提交） | `p0_call()/p9_call()` |
| 3 | 再快照一次，逐字节 diff | `sg_end()` |
| 4 | 判定 diff ⊆ 本行 mask；超范围 → 4a 用快照写回、4b 第三次快照确认、4c 本行字段用原值提交回去 | `sg_end()` + `p?_commit_core()` |
| 5 | 日志 `guard=ok|rollback|cap`、`side=<超范围字节>`、`地址:旧:新`（≤8 条） | `p0wr/p9wr` + `p0gd/p9gd` |

真机未跑；离线证据来自**真固件字节 + 真 dispatcher（0x04270042）+ unicorn**：
388 + 86 + 61 条 navv23 断言 + navv19 的 392 + 209 + 117 + 75 条继承断言，构建时 1458 条全部 PASS。

---

## 1. 为什么是“护栏”，不是“再关一批行”

`p0-rest-rows` 的结论是：页 0 的 14 条 ABORT 行里 **13 条在 abort 之前就已经写了别的行的声明字段**
（12 条会写 `0x0613B63D 00→01`，那是 `0x005B` 的字段）。所以：

* “能跑完 = 安全”是错的（`0x005B` 跑完但侧写 18 B）；
* “ABORT = 没写”也是错的（值在 abort 前就落盘了）；
* 于是只能“一律不开放”——**安全，但不可测量**。

护栏把这件事变成**可测量、可回滚**：每次提交都告诉你 diff 到底在哪、有没有超出本行字段；超了就当场
按快照写回并**再读一次证明写回成功**。这才有条件在真机上逐行试那 26 行（页 0）+ 9 行（页 9）。

---

## 2. 快照哪三块（以及为什么不只快照那两块 664 B）

```
窗口   SG_WIN 0x06137C90 + 0x4740   ← 页 0/页 9 的全部 41 个字段地址都在里面，
                                      并且包含 SG_MIR = 0x0613B518 + 0x664（“那两块 664 B”之一）
eep    SG_EEP 0x03EAF000 + 0x664    ← case body 回灌的那块 eep 副本
计数器 SG_CTR 0x03E9F100 + 0x20     ← 我们自己的 loader_status，只登记、绝不回滚
```

**为什么不是只快照 0x0613B518+0x664 / 0x03EAF000+0x664**（任务注释里的字面写法）：实测
`out/sidebar-whitelist/whitelist.json` 里 `0x000A`（已知 SIDEBAR）的 3 个侧写字节在
`0x061381FA / 0x061381FB / 0x06138201` —— 在 `0x0613B518` **以下 0x33xx**，两块 664 B 根本看不见。
只审计那两块的话，`0x000A` 会被判成 clean，而这正是本模块要抓的错误。

`GUARD_WIN=0` 保留字面写法，用来**证明**这件事：同一台机器、同一个真 dispatcher、同一次提交——

| CFG | 0x000A 的判决 | side | 3 个侧写字节 |
|---|---|---|---|
| `GUARD_WIN=1`（默认） | `guard=rollback` | 3 | 写回并确认 |
| `GUARD_WIN=0` | `guard=ok` | 0 | **留在 RAM 里**（`test_navv23_guard.py` M2） |

所以默认 `GUARD_WIN=1`；字面写法作为可复现的反例保留。

## 3. mask 从哪来（不许手写）

`page0_live.c` 的 `p0_mask_fill()` / `page9_live.c` 的 `p9_mask_fill()` 直接读**编译进镜像的字段表**
`P0F[] / P9F[]`（由 `page0_fields.h / page9_fields.h` 生成，而这两份头又是 `gen_fields.py` 从
`out/page0-map/items.json` / `out/page-map-others/items.json` 生成的，构建时 `--check` 校验）：

```
addr   = f->addr                 # read_field 的地址
width  = f->width                # 1 / 2 / 4
bits   = f->kind == P0K_BIT ? 1 << (f->bit & 7) : 0xFF
bitoff = f->kind == P0K_BIT ? f->bit >> 3 : 0     # 位域只允许它所在的那一个字节动
eep    = (f->addr 在 0x0613B518+0x664 内) ? 0x03EAF000 + (f->addr - 0x0613B518) : 0
in_win / in_eep = 该字段是否真落在对应区域内
```

`sg_mask_of(page,item,&o)` 把同一份 mask 导出给测试；`test_navv23_guard.py` 的 M1 用
**自己从 page0_fields.h/page9_fields.h 重新解析出来的表**逐行比对 41 个字段行的
addr / eep / width / bits / bitoff / 区域归属（共 287 条断言）。`check_navv23.py` C4 另外静态断言
`submit_guard.c` 里**没有任何一个手写的字段地址字面量**。

## 4. 三条硬限制（照 FX30 的判据）

1. **最大改动字节数 = 64**（`SG_MAX_CHANGED`，`sg_max()` 可读）。
   理由：一次合法提交实测只改 **2 字节**（0x0016：`0x0613B5B4` + `0x03EAF09C`，见 §6），位域行
   最多 1–2 字节；64 是它的 16 倍，仍只有窗口的 1/10。超了直接判失败（`guard=cap`）并回滚——
   防的是“mask 写宽了，于是把一次大面积写当成合法提交”。64 而不是 8：给真机上的固件附带写
   留余量（`p0-rest-rows` 里 ABORT 行的块内改动是 7–19 B，侧写把它们判成 rollback 而不是 cap，
   判决词更准）。
2. **回滚后再快照一次**（`rb=ok|fail`）。写回是 `p_poke8(addr, 快照字节)`，逐字节、不重算；
   写回后**再读一遍**，任何一字节没落地就是 `rb=fail`。日志与页面都照实说（提示行
   `Rollback failed`，绝不显示成功）。测试 G4 用一个“把写回吃掉的”内存写注入器强制这条路径。
3. **计数器区豁免**（`SG_CTR`，`sg_exempt()`）。护栏**看得见**对 `0x03E9F100` 的改动（日志 `ctr=`），
   但**绝不写回**：把我们自己的崩溃计数改回去等于毁证据。测试 G6 让“相机”在提交中写计数器，
   提交后计数器保留、`side=0`、`guard=ok`。

## 5. `GUARD_MEASURE=1`：逐行测量（默认关闭）

`SUBMIT_GUARD=1` + `GUARD_MEASURE=1` 时，第 2 帧自动跑一轮（`navanav.c hook_swap`）：

* 页 0：**26 条未开放行**全枚举；其中 16 条有值表 → 逐条提交一次；10 条无字段/无值表 → `mask=skip`。
* 页 9：15 条未开放行全枚举；其中 **9 条**有值表 → 逐条提交一次；6 条 skip。
* 每条用的值 = **该行值表里第一个与当前值不同的合法值**（`state==4` 就是“在该行 sub 表里”，
  与 `out/sidebar-whitelist/whitelist.json` 的 `value_table` 同口径；测试会把每一行的 `v=` 用头文件
  + dump 复算一遍）。
* 每提交一次，**立刻用原值再提交一次恢复**（走的也是同一条护栏路径），然后读回、写一行日志。
* 每行之后重写 `a:\NAVGUARD.LOG`（崩溃也能留下已完成的行）。
* 整轮结束再跑一次**全量快照比对**：`round=ok` 或 `round=residual N`。

一行一条（真实输出）：

```
navv23 navguard round: guard=1 win=1 max=64
p0 0016 r=0006 v=0001 idx=0 mask=ok side=0 rb=na rest=ok
p0 000A r=0007 v=0002 idx=1 mask=ok side=0 rb=na rest=ok
p0 001A r=000D v=002B idx=0 mask=none side=0 rb=na rest=ok     ← mock 下单调门禁拒绝：没有发提交
p0 0002 r=0001 mask=skip why=no_value_table_or_gate
...
round=ok residual=0 rows=41 measured=25 skipped=16 guard_ok=24 guard_rb=0 guard_cap=0 rest_fail=0 side=0
```

> 注意：mock dispatcher 下所有可提交行都是 `mask=ok`（mock 只写字段本身）；真实侧写由
> `test_navv23_guard.py` 用**真 dispatcher** 和故障注入分别验证（§6）。测量卡在真机上跑时，
> 这 41 行就是那 26+15 行的真实答案。

**安全**：`GUARD_MEASURE` 没有 `SUBMIT_GUARD` 时在 `entry()` 里被强制关掉（`sg_set_measure(cfg.guard
&& cfg.gmeasure)`）；关掉时 `sg_measure_round()` 直接返回 0、不写任何文件。

## 6. 两种结果（真 dispatcher，0x04270042）

**`0x0016`（measured CLEAN）** —— `test_navv23_guard.py` G2：

```
p0wr id=0016 v=0001 back=0001 ok=1 side=0 guard=ok rb=na
```
diff = **恰好 2 字节**（`0x0613B5B4:00→01` 自己的字段 + `0x03EAF09C:00→01` 它的 eep 副本），
没有第三个字节，不回滚，`rc=1`。

**`0x000A`（measured SIDEBAR）** —— G3：

```
p0wr id=000A v=0002 back=0001 ok=0 why=guard guard=rollback side=3 rb=ok
p0gd 061381FA:88:00;061381FB:01:00;06138201:06:00;
```
* 3 个侧写字节被**按快照写回**，第三次快照确认 `rb=ok`；
* 本行自己的字段 `0x0002` 也被“原值提交”还原成 `0x0001`（`back=0001`，`rc=0`）；
* 提交后**三块区域与提交前逐字节相同**（G3 断言 `d == []`）；
* 页面提示 `Rolled back`（G9 用真 UI 按键路径读 `ui_toast_get()` 验证）。

**写回失败**（G4，注入器让写回不落地）：`rb=fail`、提示 `Rollback failed`、**不假装成功**。

## 7. 与 navv19 的关系

```
navv19（只读输入）                        navv23（本目录）
├─ 菜单/页模型/LUT/语言包/白名单/REAL=0  → 逐字节相同
├─ 提交顺序/读回/why 分类/日志字段        → 相同（SUBMIT_GUARD=0 时连 guard= 都不打印）
├─ submit_guard.c/.h                     → 新增：三块快照、mask diff、回滚+确认、测量轮
├─ page0_live.c / page9_live.c           → L2 提交外面包护栏；p0_mask/p9_mask 从字段表生成；
│                                           ok=0 why=guard；p0gd/p9gd 明细环
├─ navanav.c                             → SUBMIT_GUARD / GUARD_WIN / GUARD_MEASURE 三个键；
│                                          仅护栏开启时打印 guard= 普查行；测量轮触发；
│                                          "Rolled back" / "Rollback failed" 提示
├─ check_navv23.py                       → 61 条静态检查
├─ navv23_harness.py                     → navv19 的机器 + 真 dispatcher 模式 + 三个故障注入器
├─ test_navv23_guard.py                  → 388 条：7 项要求 + mask 生成 + 窗口反例
└─ test_navv23_equiv.py                  → 86 条：SUBMIT_GUARD=0 vs navv19 逐字节
```

继承套件（nvav19 的**未修改文件**，跑在 navv23 的 BIN 上）：`test_navv19_whitelist` 392、
`test_navv19_fixes` 209、`test_navv19_evidence` 117、`test_navv19_equiv` 75，全部通过。

未改动：navv19 及以下、`repo/`、`_todo.json`、`CURRENT.md`、其他卡包、`verify_all.sh`。构建脚本对
navv2..navv19 / novahold / novanav / hookdraw / repo 做前后 manifest 校验，对已发布 BIN 做前后 sha256
校验（navv20/21/22 是并行分支，本构建既不读也不钉）。

## 8. 产物与卡

| 产物 | 说明 |
|---|---|
| `out/GX9LDR_NAVV23.BIN` | 封尾版 252,500 B（raw 252,460 + 40 B GX9S），entry `0x00A13008` |
| `out/NOVALANG_NAVV23.BIN` | navv19 语言包逐字节副本（navv23 不新增界面串） |
| 桌面 `GX9卡-navv23-护栏写` | `REAL=1 SUBMIT_GUARD=1`（P9REAL=1、OSDOFF=1、SAFE=1、IDGATE=1…） |
| 桌面 `GX9卡-navv23-测量` | `REAL=1 SUBMIT_GUARD=1 GUARD_MEASURE=1`（会真的改设置，实验台专用） |

两张卡都带全 6 个键位，过 `port/gx9/check_card_cfg.py`（exit 0），并在 unicorn 里启动验证
（`mk_cards_navv23.py`）。

## 9. 复算

```sh
cd D:/deepseek-harness/default-workspace/nova-gx9
sh port/gx9/navv23/build_navv23.sh        # 编译 + 全部静态/unicorn 套件 + 卡

python port/gx9/navv23/check_navv23.py --elf port/gx9/navv23/out/navv23.elf \
  --bin port/gx9/navv23/out/navv23.bin --sealed port/gx9/navv23/out/navv23.sealed.bin \
  --nm port/gx9/navv23/out/navanav.nm.txt                       # 61
python port/gx9/navv23/test_navv23_guard.py \
  --bin port/gx9/navv23/out/navv23.sealed.bin \
  --nm port/gx9/navv23/out/navanav.nm.txt                       # 388
python port/gx9/navv23/test_navv23_equiv.py \
  --bin port/gx9/navv23/out/navv23.sealed.bin --parent out/GX9LDR_NAVV19.BIN   # 86
```

## 10. 未证 / 边界（明说）

* **真机未跑**。`0x0016`/`0x000A`/`0x001A` 的结果来自真固件字节 + 真 dispatcher + unicorn；
  真机上的 EEPROM 落盘时刻、以及三块区域之外的 RAM，本版不审计。
* **回滚是 RAM 写回**，不是“撤销固件已经做的 EEPROM 写”。`rb=ok` 只说明 RAM 里读回来了；
  持久化与否取决于固件自己什么时候落盘。best effort，报告里不夸大。
* **只有三块区域被审计**。字段在这三块之外的行（例如 0x000C / 0x0003 的 `0x061381xx`）也在窗口里，
  能审计；但**窗口之外**的侧写看不见——本版没有外推到窗口外。
* **64 字节上限是工程取值**，不是硬件常数；理由见 §4，`sg_max()` 与日志 `sgmax=` 都把它写明。
* **测量卡会真的改设置**：页 0 的 16 条 + 页 9 的 9 条各提交一次再恢复。真机上请先在备用卡上跑，
  把 `a:\NAVGUARD.LOG` 发回来；若 `round=residual` 非 0，日志里有地址。
* `GUARD_MEASURE` 的触发依赖 `HOOK=1`（第 2 个被抑制的 exchange）。`HOOK=0` 的纯探针飞行不会自动跑，
  需要显式按键/另行触发（本版没有做，未证）。
