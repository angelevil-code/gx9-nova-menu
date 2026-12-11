# navv25 — navv23 + `PSTYLE_PROBE`（请固件重算一次 Photo Style 派生表）+ 第 4 审计区

> 2026-12-11 · 交付目录 `port/gx9/navv25/` · 发布物 `out/GX9LDR_NAVV25.BIN`
> 基线 **navv23**（`out/GX9LDR_NAVV23.BIN`，sha256 `db394096…e75181f`，**只读输入，未改一个字节**）
> 依据：`reports/pstyle-probe-2026-12-11.md`（`0x0032` 到不了门禁；`0x001F` 是真正的免费触发器）

---

## 0. 一句话结论

navv25 只在 navv23 上多两件事：**`PSTYLE_PROBE=1` 时用已验证的 `G_BLOCK + p_call(0x04270043)`
把同一个空提交（默认 `0x001F`/`0`）做两遍，请固件重跑一次 Photo Style/派生菜单刷新**；以及
**第 4 审计区 `0x05EB0000 + 0x9800`**（派生菜单表）——navv23 的护栏窗口看不见它。

两个开关都默认关闭：`PSTYLE_PROBE=0` 时第 4 区不启用、日志不多一个字段、不写 `a:\NAVPS.LOG`，
**与 navv23 逐字节等价**（`test_navv25_equiv.py` 117 条：帧 / 日志 / 补丁字 / store 审计 / 卡文件全等）。

真机未跑；离线证据 = 真固件字节 + 真 dispatcher（`0x04270042`）+ unicorn。

---

## 1. 为什么是 `0x001F`，不是 `0x0032`

`reports/pstyle-probe-2026-12-11.md` 逐指令/逐字节的结论（A 级）：

| | `0x0032` | `0x001F` |
|---|---|---|
| 页 0 行表的 `sub` 指针 | `0x00000000` | `0x05EB53B8` |
| L2 门禁 `0x0413F8BE` | 所有 value 都 **REJECT** | `0/1/2` 都 **ACCEPT** |
| 到 case `0x0426E814` | **否**（死代码） | **是** |
| `0x0413E53A`（派生菜单/PS 刷新） | 不执行 | 执行 |
| 派生菜单表首调/二次 | — | **127 B / 0 B**（幂等） |

两者共享同一个 case body `0x0426E814`，但 `0x0032` 的锁是锁着的。navv25 默认用 `0x001F`；
`0x0032` 只作为**负对照**（`PSTYLE_ITEM=0x0032`，预期 `pscase=0 psrej=0101`、日志
`PS probe: no effect`、**不判成功**）。

case body 逐字节（A，capstone 复算）：

```
0x0426E814  ba f1 00 0f   cmp.w sl, #0
0x0426E818  4a d0         beq   0x0426E8B0        <- sl==0 直接去 pop，不置握手
0x0426E81A  cf f6 8e fe   bl    0x0413E53A        <- 派生菜单/PS 刷新
0x0426E81E  41 f7 1e fb   bl    0x041AFE5E        <- 写 u32 1 到 0x061293F8（回执）
0x0426E822  bd e8 f0 5f   pop.w {r4,r5,r6,r7,r8,sb,sl,fp,ip,lr}
0x0426E826  01 20         movs  r0, #1
0x0426E828  f7 f7 16 b8   b.w   0x04265858        <- 0x04265868 置 G_BLOCK+0x14 = 1
```

---

## 2. 开关语义

| CFG 键 | 默认 | 含义 |
|---|---|---|
| `PSTYLE_PROBE` | `0` | `1` = 本飞行跑一次探针（**需 `REAL=1` 且 `SUBMIT_GUARD=1`**，否则 latch OFF） |
| `PSTYLE_ITEM` | `0x001F` | 提交两次的 item id（`0xFFFF` 上限；`0x0032` 可做负对照） |
| `PSTYLE_VALUE` | `0x0000` | 提交两次的 value（`0x001F` 的合法值 `0/1/2`；`0` 最中性） |

开关在 `entry()` 里、第一次页构建之前 latch：

```c
sg_set_menu((cfg.guard && cfg.real && cfg.psprobe) ? 1 : 0);
ps_reset();
```

触发点与 `GUARD_MEASURE` 同一位置——第 2 个被抑制的 exchange（`hook_swap`），
且要求 `st.verdict == V_HOOKED`（真装上了 hook 的飞行）；**只跑一次**（`ps_ran`）。

---

## 3. 两次提交做什么、记录什么

每一遍都走**与菜单提交完全相同的路径**（不是 `p0_commit()`——`0x001F` 是 `P0K_NONE`，
`p0_commit()` 会在 `why=gate` 处直接返回，连 dispatcher 都不进）：

```
G_BLOCK{page=0, item=PSTYLE_ITEM, value=PSTYLE_VALUE, level=2, table=0x05EB08E0}
  -> p_call(0x04270043)           只调这一个已解析的固件入口
  -> case 0x0426E814 -> 0x0413E53A -> 0x041AFE5E -> 0x04265858
```

`p0_l2_submit_hs()` 在提交前把 `G_BLOCK+0x14`（作业完成握手字节）清 0，提交后**先读回它**，
再恢复整个 `G_BLOCK`。两遍都包在护栏里，但 mask 是**空的**：WIN/EEP/CTR 三个设置区任何一个
字节动了都会被写回，并判探针失败。

两遍之间读回 `0x061293F8`（psflag）和第 4 区（菜单块），**不连发**。

`a:\NAVPS.LOG`（只有 `PSTYLE_PROBE=1` 才会写）：

```
navv25 PSTYLE probe: item=001F value=0000 (two identical guarded submits)
ps1 case=1 apply=1 flag=0->1 rej=0000 win=0 eep=0 ctr=0 x664=0 reg=127
ps2 case=1 apply=1 flag=1->1 rej=0000 win=0 eep=0 ctr=0 x664=0 reg=0
pscrit psflag=0->1 && psrej=0000 && win=0 && eep=0 && ctr=0 && x664=0 && second=0
pstyle=ok
psprobe=1 pst=1 item=001F value=0000 pscase=2 psapply=2 psflag=0->1 psrej=0000 psreg1=127 psreg2=0 win=0 eep=0 ctr=0 x664=0 second=0 psok=1 pstyle=ok
```

字段口径：

| 字段 | 怎么来 | 含义 |
|---|---|---|
| `pscase` | `G_BLOCK+0x14` 握手（0x04265868 在 case 跑完时置 1） | 两遍里 case body 跑完的次数（0/1/2） |
| `psapply` | **= `pscase`**（见下） | `0x0413E53A` 的次数 |
| `psflag` | 读 `0x061293F8`（只读） | 回执：首遍 `0->1`，第二遍 `1->1` |
| `psrej` | 读 `0x061387B4/B5`（**在护栏回滚之前**） | `0000` 接受 / `0101` 门禁拒绝 |
| `psreg1` | 第 4 区第一遍 diff | 预期 127（真机若本来同态也可能是 0，都允许） |
| `psreg2` | 第 4 区第二遍 diff | **必须 0**（幂等） |
| `win/eep/ctr/x664` | 护栏的分区 census（两遍合计） | 必须全 0 |
| `second` | = `psreg2` | 判据里的一词 |

**为什么 `psapply == pscase` 是实测结论，不是拍脑袋**：到 `+0x14` 握手的唯一路径经过
`0x0426E81A`（`bl 0x0413E53A` 之后再 `bl 0x041AFE5E`，然后走 `b.w 0x04265858`）；
`sl==0` 的分支 `0x0426E8B0` 直接 `b 0x0426EA3A`（pop），**永远不会置 `+0x14`**。
所以看到握手 = apply 这个 BL 返回过。仿真里还用 unicorn 在 `0x0426E814` / `0x0413E53A`
上各挂一个代码钩子独立计数，与 payload 的 `pscase/psapply` 完全一致（`test_navv25_probe.py` P3–P5）。

**为什么不是代码计数器**：`reports/pstyle-probe-2026-12-11.md` §3.3 建议第一张卡不要加代码 hook
（少一处补丁，少一分风险）。`0x001F` 的 case body 自带两个可观测点（握手 + 回执），够用。
navv25 因此**没有 trampoline、没有 `gx9_code_write`、不碰 `0x84003AB3`**，也不写
`0x061293F8` / `0x061387B4`（只读）。

**成功判据（原样写进日志）**：

```
psflag=0->1 && psrej=0000 && win/eep/ctr/x664=0 && second=0
```

外加 `pscase=2`、`psapply=2`、`psreg1 <= 0x100`、`psok=1`、`pstyle=ok`。

**失败**（`pscase=0`、`psreg2 != 0`、或任何设置区字节动了）：日志写
`PS probe: no effect ...` / `pstyle=no effect psok=0`，屏幕提示 `PS probe: no effect`，**不判成功**。

---

## 4. 第 4 审计区（菜单块）

```
SG_MENU      0x05EB0000
SG_MENU_LEN  0x9800        # 0x05EB0000..0x05EB9800，包含首调 127 B 的 0x05EB96xx 表
SG_PS_MAXDIFF 0x100        # 首调派生 diff 上限（实测 127 < 256）
```

* **只在 `PSTYLE_PROBE=1` 时启用**：`sg_menu_snap()` / `sg_menu_diff()` / `sg_menu_rebase()`
  在 latch 为 0 时直接 no-op / 返回 0；第 4 区**不在** `SG_R[]` 的写回集合里——它的 127 B 是
  **派生状态**，是探针要测量的效果，回滚它等于把探针的测量对象擦掉。
* **判据是幂等**：首调 `≤ 0x100`，第二调 `= 0`。
* 第 4 区有独立缓冲区（`sg_menu[0x9800]`），不占用原三区的 3 份快照。
* 测试 P2 用**合成**的菜单块变化验证：写 1 字节 → `diff=1`；写 127 字节 → `diff=127`；
  rebase 后 → 0；`PSTYLE_PROBE=0` 时同样的合成变化 **看不见**（返回 0，因为根本没快照）。

---

## 5. 与 navv23 的关系

```
navv23（只读输入）                          navv25（本目录）
├─ 菜单/页模型/LUT/语言包/白名单/REAL=0    → 逐字节相同
├─ 提交顺序/读回/why 分类/日志字段          → 相同（PSTYLE_PROBE=0 时连 psprobe= 都不打印）
├─ submit_guard.c/.h                       → + SG_MENU/第 4 区 + 分区 census + ps_* 探针
├─ page0_live.c                            → + p0_l2_submit_hs() / p0_l2_last_rej()
├─ navanav.c                               → + 三个 PSTYLE_* 键、一次性触发、提示、psprobe= 汇总行
├─ check_navv25.py                         → 110 条静态检查（navv23 的 + 探针自己的性质）
├─ mk_cards_navv25.py                      → 两张卡（PS 探针 / 对照）
├─ test_navv25_probe.py                    → 144 条（两证人、第 4 区、负对照、护栏回滚）
├─ test_navv25_equiv.py                    → 117 条（PSTYLE_PROBE=0 vs navv23 逐字节）
└─ build_navv25.sh                         → 编译 + 全部门禁 + 两张卡
```

**没有改动** navv23 及更早的任何文件（构建脚本对 `port/gx9/navv2..navv19 + navv23`、
`novahold`、`novanav`、`hookdraw`、`repo/` 做前后 manifest 校验；对已发布 BIN 做前后 sha256 校验）。
`repo/`、`_todo.json`、`CURRENT.md`、其他卡包、`verify_all.sh`、共享 `check_card_cfg.py` 都没动。

继承套件（navv23 的**未修改文件**，跑在 navv25 的 BIN 上）：`test_navv23_guard.py` 388 条、
`test_navv23_equiv.py` 86 条；navv19 的 `test_navv19_whitelist` 392、`fixes` 209、`evidence` 117、
`equiv` 75；`test_navv12_guard`、`test_navv11_guard` 全部通过。

---

## 6. 验证（构建时打印的总数）

| 套件 | 条数 | 说明 |
|---|---:|---|
| `check_navv25.py` | **110** | 静态：镜像/护栏 inert/五步/掩码/三限/日志面/6 个 CFG 键/测量轮/.bss/探针性质 |
| `test_navv25_probe.py` | **144** | 开关 latch、第 4 区（含合成 127 B）、单次/两次提交、psflag/psrej/psreg、负对照 0x0032、护栏回滚、飞行触发、ITEM/VALUE |
| `test_navv25_equiv.py` | **117** | `PSTYLE_PROBE=0` vs navv23 逐字节；`PSTYLE_PROBE=1` 只多自己的证据 |
| 继承 `test_navv23_guard.py` | 388 | navv23 的护栏行为在本 BIN 上不变 |
| 继承 `test_navv23_equiv.py` | 86 | `SUBMIT_GUARD=0` 仍与 navv19 逐字节 |
| 继承 navv19 `whitelist`/`fixes`/`evidence`/`equiv` | 392 / 209 / 117 / 75 |
| 继承 navv12 guard（两次）+ navv11 guard | 57 + 57 / 51 |
| **本轮新增合计 / 构建时全部** | **371（≥250） / 1803** | 110 + 144 + 117 |

关键仿真结果（`PSTYLE_PROBE=1`，REAL dispatcher）：

```
第一次提交 0x001F: case=1 apply=1 psflag=0->1 rej=0000 reg1=127 win=eep=ctr=x664=0
第二次提交 0x001F: case=1 apply=1 psflag=1->1 rej=0000 reg2=0
psok=1 pstyle=ok
负对照 0x0032:     case=0 apply=0 psflag=0->0 rej=0101(读在回滚前) reg1=reg2=0 win=4(被回滚)
                  psok=0 pstyle=no effect
```

---

## 7. 产物与卡

| 产物 | 说明 |
|---|---|
| `out/GX9LDR_NAVV25.BIN` | 封尾版（raw + 40 B GX9S），entry `0x00A13008` |
| `out/NOVALANG_NAVV25.BIN` | navv19 语言包逐字节副本（navv25 不新增界面目录串） |
| 桌面 `GX9卡-navv25-PS探针` | `REAL=1 SUBMIT_GUARD=1 PSTYLE_PROBE=1 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0` |
| 桌面 `GX9卡-navv25-对照` | `PSTYLE_PROBE=0`（与 navv23 行为等价；三个 PSTYLE 键都拼在默认值上） |

两张卡都带全 6 个键位，过 `check_cfg_navv25.py`（exit 0）；并在 unicorn（REAL dispatcher）里启动验证：
探针卡 `ps_probe_done=1 ps_ok=1`、`a:\NAVPS.LOG` 有 `pstyle=ok`、提示行 `PS probe: ok`；
对照卡 `ps_probe_done=0`、无 `a:\NAVPS.LOG`、无 `psprobe=` 字段。

**上机判据一句话**：读 `a:\NAVPS.LOG` 最后一行——`pstyle=ok` 且
`psflag=0->1 psrej=0000 win=eep=ctr=x664=0 second=0 psok=1`、屏幕 `PS probe: ok` 即成功；
`pstyle=no effect` / `psreg2≠0` / 设置区非 0 即失败（关机拔电池 ≥2 分钟，换对照卡，回传日志）。

---

## 8. 复算

```sh
cd D:/deepseek-harness/default-workspace/nova-gx9
sh port/gx9/navv25/build_navv25.sh        # 编译 + 全部静态/unicorn 套件 + 两张卡

python port/gx9/navv25/check_navv25.py --elf port/gx9/navv25/out/navv25.elf \
  --bin port/gx9/navv25/out/navv25.bin --sealed port/gx9/navv25/out/navv25.sealed.bin \
  --nm port/gx9/navv25/out/navanav.nm.txt                       # 110
python port/gx9/navv25/test_navv25_probe.py \
  --bin port/gx9/navv25/out/navv25.sealed.bin \
  --nm port/gx9/navv25/out/navanav.nm.txt                       # 144
python port/gx9/navv25/test_navv25_equiv.py \
  --bin port/gx9/navv25/out/navv25.sealed.bin --parent out/GX9LDR_NAVV23.BIN   # 117
```

依赖：Python 3 + `capstone` + `unicorn`（本机已装）+ `tools/env.sh` 的 llvm-mingw。

---

## 9. 未证 / 边界（明说）

* **真机未跑**。全部结果来自真固件字节 + 真 dispatcher（`0x04270042`）+ unicorn。
  真机上 `0x001F` 两次提交的耗时、首次 127 B 派生重算的屏幕表现（可能一次性菜单重绘）都还没实测。
* **首调 `psreg1` 可能是 0**：如果相机此前已经处于同一派生状态，第一遍也可能 0 B。判据只要求
  `≤ 0x100` 且第二遍必须 0；`127` 是仿真里从 dump 状态出发的测量值，不是硬性要求。
* **`psapply` 是按 case body 的控制流推导的**（到握手的唯一路径经过 apply BL），不是独立代码计数器；
  仿真里用 unicorn 在 `0x0413E53A` 的独立计数与它逐次相符。真机上如果固件在别处调用
  `0x0413E53A`，本探针不会把它算进 `psapply`（它只数本 case 的完成次数）——这是有意的口径。
* **`0x061293F8` 若在探针前已经是 1**（例如操作员先开过相机菜单），首遍的 `0->1` 不成立，
  探针会按失败报 `no effect`。这是判据的保守方向：重开机再飞一次即可。
* **回滚是 RAM 写回**，不是撤销固件已经做的 EEPROM 写；`rb=ok` 只说明 RAM 里读回来了。
* **`G_BLOCK+0x14` 是固件作业块的握手字节**：探针在提交前清 0、提交后读回、随后恢复整个 G_BLOCK。
  仿真与 navv23 的 0x0016 commit 都验证过这一字节由 `0x04265868` 置 1；真机行为仍以 `a:\NAVPS.LOG` 为准。
* `0x05EB0000..0x05EB9800` 以外的派生状态不在第 4 区内（按报告的范围取值）；窗口外未审计。
