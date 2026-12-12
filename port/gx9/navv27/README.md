# navv27 — navv26 + 真正能"换 Photo Style"（PSTYLE_SET）

> 2026-12-12 · 基线：`port/gx9/navv26/`（未改动一个字节）。本目录是**复制**出来再加功能的。
> 证据等级沿用项目口径：**A** = 我逐指令/逐字节复算过且脚本可复现；**B** = 由 A 直接推出；
> **C/未证** = 没有独立验证。
> 报告：`reports/navv27-2026-12-12.md`；本文件是"怎么用 + 为什么这样写"。

---

## 0. 一页纸

| 问题 | 答案 | 级 |
|---|---|---|
| 权威字段？ | **`0x03EAF002 = style`、`0x03EAF003 = variant`**（664 B 设置块 `0x03EAF000` 的 `+2/+3`） | A |
| `0x0613B51A/B` | 664 B 块的 **RAM 镜像**；publisher 第一条动作 `memcpy(0x0613B518, 0x03EAF000, 0x664)`，直接写会被覆盖 | A |
| `0x0613810C/D` | **生效副本**（`mirror+0x47C/+0x47D`）；全镜像只有一个写点（publisher 里），被 1,447 条读指令消费 | A |
| `0x06350C68` | **不是**第三份；PS 引擎内部工作码，11 份 dump 恒 00 | A |
| 怎么改？ | 写 2 字节 → 让固件发布（`PSTYLE_PUB=1` 调 `0x0401E03E`；`PSTYLE_PUB=0` 等下一次 republish） | A（写点）/ **未证**（真机调用） |
| 可逆？ | 先存原值到 `a:\NAVPS27.ORIG`（8 B，跨重启）；`PSTYLE_RESTORE=1` 或菜单 "Restore style" 还原 | A（离线） |
| 失败会怎样？ | 三处读回不一致、或 664 B EEP/RAM、`0x03E9F100` 出现 mask 外变化 → 把我们的 2 字节写回，日志 `sync=...FAIL` / `mask=bad`、`rb=ok/fail` | A（离线） |
| 关掉时？ | `PSTYLE_SET=0`（默认）与 navv26 **逐字节等价**：帧、日志、站点字、store audit、卡文件 | A（52 条断言） |
| 真机？ | **未跑**。发布器调用安全 = 未证；上机判据与回滚见 §6/§7 | — |

---

## 1. 复制规则（本目录只有这些和 navv26 不同）

`check_navv27.py` B 组每次构建都重算：

* **新增**：`pstyle.c` / `pstyle.h`（全部新逻辑）
* **修改**：`navanav.c`（CFG 5 键、latch、一次 run、菜单行、日志行）、`pages_v11.c/h`（"Restore style" 行）
* **其余所有 payload 源文件**（`.c/.h/.S/.ld`，60+ 个）**与 navv26 逐字节相同**
* 改名/新增的构建与测试脚本不算 payload（`build_navv27.sh`、`check_*`、`test_navv27_*`、`mk_cards_navv27.py`、`navv27_harness.py`）

navv26 及更早目录、`repo/`、`check_card_cfg.py`、`verify_all.sh`、`CURRENT.md`、`_todo.json` 都没动：
`build_navv27.sh` 在开工前/收工后各做一次 path/size/mtime manifest 与 sha256 校验，任一变化拒绝发布。

---

## 2. 三份表示与发布器（照抄 ps-u1，附本轮复核）

```
0x03EAF000 +2/+3   ← 权威（EEP 侧设置块）
0x0613B518 +2/+3   ← 664 B RAM 镜像（publisher 先整块 memcpy 再写）
0x06137C90 +0x47C/+0x47D = 0x0613810C/D  ← 生效副本（ISP/菜单读它）
```

发布链（`reports/ps-u1-2026-12-12.md` §2 的图，本轮在固件字节上复核）：

```
0x0401E03E (republish hook; 36 bl + 130 b.w 调用点，都是设置 setter 尾部)
  └ 0x0401DC60(idx=0): 从 0x03EAF000+2/+3 读 {style, variant, bit10, 0}
  └ 与 shadow 0x05EC7021 比较；不同则写 shadow
  └ 0x0401C530 publisher:
        0x04013CDA  memcpy(0x0613B518, 0x03EAF000, 0x664)
        strb       0x03EAF002, 0x0613B51A, mirror+0x47C   ← style
        strb       0x03EAF003, 0x0613B51B, mirror+0x47D   ← variant
        再把 ~100 个派生字段写进 ISP/菜单状态（含 EEP+0x80 bit10）
```

`PSTYLE_STYLE` 是**索引**，不是原始码：`0x0401DC60` 用 `cmp r1,#N` 特判的 13 个码
`{0B,10,11,12,27,34,44,49,4A,4B,52,56,64}` 就是这张表（`pstyle.c: ps_codes[13]`）。
`check_navv27.py` E 组用 capstone 重新扫描 `0x0401DC60` 并和 C 表比对——表改了构建就拒绝。
索引 0 = `0x0B` = 本机 dump 里的当前值，所以卡上不写 `PSTYLE_STYLE` 等于"请求不改"。
**屏幕顺序未证**（要一次菜单逐项 dump 才能把索引对上名字）。

---

## 3. 发布器能不能从我们的上下文安全调用？（本轮实测，结论：未证）

在 navv27 harness 里让 payload 用**真** `0x0401E03E`（`pub_mock=False`）：

| 观察 | 结果 |
|---|---|
| 三处权威写 | **成功落盘**：调用返回前/故障前，`0x03EAF002`、`0x0613B51A`、`0x0613810C` 都已变成请求值（测试 P2/P3/P4 断言） |
| 函数是否返回 | **没有**。unicorn 停在 `UC_ERR_INSN_INVALID`，不是 payload 的错 |
| 它做了什么 | 进入固件的 **ARM 模式 IRQ 锁/恢复例程** `0x04326468 / 0x041B1C30`：`cpsid i`、`mrs apsr`、`mrc p15`、`ldrex/strex` |
| 读了哪块没映射 | IRQ 恢复慢路径读**硬件寄存器 `0x10000000`**（dump 模型没映射）；最后跳到 dump 不携带的 RAM 结构/回调 |
| 结论 | **离线只能证明"写点对"，不能证明"调用安全"**。真机是否挂起/死锁 = **未证** |

因此实现给了两条路，默认安全：

| 键 | 默认 | 含义 |
|---|---|---|
| `PSTYLE_PUB=0` | **0** | 只写 2 字节；等固件自己下一次 republish（就是那 130 个 setter 尾部）。日志 `sync=eep:mir:eff=defer`，**不是失败**；release 时再读一次，若固件已发布则变 `ok` |
| `PSTYLE_PUB=1` | — | 显式调用 `0x0401E03E`；调用前先核对固件前导字 `0x5FFCE92D / 0x46682100`，不一致就 `why=pubpre` 且**一个字节都不写**。交付卡用这个（任务要求"调发布器"） |

> 交付卡的 `怎么用.txt` 里写了：不想冒这个险就把 `PSTYLE_PUB=1` 改成 `0`。

---

## 4. CFG（新增 5 键，全部默认关）

| 键 | 范围 | 默认 | 作用 |
|---|---|---|---|
| `PSTYLE_SET` | 0/1 | **0** | 1 = 本次飞行执行一次"写 2 字节 + 发布 + 读回 + 护栏" |
| `PSTYLE_STYLE` | 0..255（>12 拒绝） | 0 | 13 码表的**索引**（0=0x0B，1=0x10，2=0x11 …） |
| `PSTYLE_VAR` | 0..255（>3 拒绝） | 1 | variant 字节（dump 值 1） |
| `PSTYLE_PUB` | 0/1 | **0** | 1 = 调 `0x0401E03E`；0 = 等固件 republish |
| `PSTYLE_RESTORE` | 0/1 | **0** | 1 = 一次性还原（读 `a:\NAVPS27.ORIG`） |

`PSTYLE_SET=1` **需要 `REAL=1` 且 `SUBMIT_GUARD=1`**；缺一个就拒绝（`why=real` / `why=guard`），
一个字节不写。`PSTYLE_RESTORE` 同样要求这两个门。

时序（与 navv25 的 PSTYLE_PROBE 同点位）：安装成功后的**第 2 次被抑制交换**执行；若同时有
`PSTYLE_SET=1` 与 `PSTYLE_RESTORE=1`，restore 等到第 3 次，让 set 的读回自成证据。

日志（`a:\NOVAHOLD.LOG` 一行 + `a:\NAVPS27.LOG` 同名一行）：

```
psset=0x11/0x01 orig=0x0b/0x01 pub=1 sync=eep:mir:eff=ok sty=2 var=1 mask=ok dg=0 rb=- eep=0x11 mir=0x11 eff=0x11
psrest=0x0b/0x01 orig=0x0b/0x01 pub=1 sync=eep:mir:eff=ok ... 
```

* `eep` = `0x03EAF002/3`（权威） · `mir` = `0x0613B51A/B`（RAM 镜像） · `eff` = `0x0613810C/D`（生效）
* `sync=eep:mir:eff=ok` / `FAIL` / `defer`（`PSTYLE_PUB=0` 尚未发布）/ `skip`（被拒绝）
* `dg=` 只在 FAIL/mask bad 时用：1=EEP、2=RAM、4=CTR 哪一段先不同
* `rb=ok` = 回滚后三处都回到原值；`rb=fail` = 回滚也没能让三处一致

屏幕 toast：`Style OK` / `Style not applied`；还原：`Style restored` / `Style not restored`。

---

## 5. 护栏（mask）与回滚

执行前快照：`0x03EAF000+0x664`（EEP）、`0x0613B518+0x664`（RAM）、`0x03E9F100+0x20`（计数器区），
并把原值存进 `a:\NAVPS27.ORIG`（`'P','S','2','7', style, variant, ~style, ~variant`）。

判据（全部满足才算 `ok`）：

1. `EEP+2/+3 == 请求`；EEP **其它 662 字节一个都不许变**；
2. `PSTYLE_PUB=1` 时 RAM 664 B 必须等于"EEP 快照把 +2/+3 换成请求"（publisher 的整块 memcpy）；
   `PSTYLE_PUB=0` 时 RAM 664 B 必须**一个都不变**；
3. `0x03E9F100+0x20` 不变；
4. 生效副本 `mirror+0x47C/+0x47D == 请求`。

任何一条不满足 → 把 **我们写的那 2 个字节**写回原值（`p_poke8` 只有这两处），
若 publisher 被调用过就再发布一次让 RAM/生效副本跟上；然后读回三处算 `rb=ok/fail`。
**不**会把整块 664 B 反向覆盖（外部写进来的字节不是我们的，F9 断言它保持原样）。

`check_navv27.py` D 组静态证明：`pstyle.c` 里 `p_poke8` 的目标只有 `PS_EEP_STYLE`/`PS_EEP_VAR`（run/rollback/restore 共 6 个调用点，两个目标）；
全树没有对 `0x0613B51A/B`、`0x0613810C/D` 的 store；`0x84003AB3` / `0x04003AB2` 一次都不出现。

---

## 6. 构建与验证

```sh
cd D:/deepseek-harness/default-workspace/nova-gx9
sh port/gx9/navv27/build_navv27.sh          # ~8 min（含全部 parent 套件）
```

产物：`out/GX9LDR_NAVV27.BIN`（sealed，raw 271,224 B + 40 B 尾）、`out/NOVALANG_NAVV27.BIN`
（= navv19 的包，逐字节相同）、桌面 `GX9卡-navv27-换风格`。

| 套件 | 断言 | 证明什么 |
|---|---:|---|
| `check_navv27.py` | **76** | 产物/seal/entry、**复制规则**、5 键接线、写纪律、13 码表与发布器前导字从固件重推 |
| `test_navv27_equiv.py` | **52** | `PSTYLE_SET=0` 是 navv26 **逐字节**（9 场景 × 帧/日志/站点/store/卡文件）；OFF 时 EEP 连读都不读 |
| `test_navv27_set.py` | **116** | 写 2 字节、13 码全遍历、variant、越界拒绝、publisher 一次、读回三处、mask 三种破坏、回滚、同机/跨重启/菜单还原、preflight、**真 publisher 未证** |
| `test_navv27_features/combo/release.py`（改名副本） | 90+42+53 = **185** | 三个 navv26 套件跑在 navv27 harness 上 |
| navv26 原套件（**未改动**，跑在本 BIN） | 112+90+42+53 = **297** | 六模块零回归（PSTYLE 关时整卡仍是 navv26） |
| **navv27 相关合计** | **726** | 本轮新写 244 + 改名副本 185 + 原套件 297 |
| navv19..navv25 parent 套件 | **2,311** | 从 navv19 到 navv25 的每一条历史断言 |
| **总计** | **3,037** | 其中本轮新写 **244** 条 |

`test_navv27_features.py / _combo.py / _release.py` 是 navv26 三套件的改名副本（90/42/53）；
正式构建同时跑 navv26 目录里**未改动**的原件（更强的"未改动"证明），两者都计入 726。
正式构建跑的是 `navv26/` 里**未改动**的原件（更强的"未改动"证明），三者不重复计数。

关键复算（脚本，不手算）：

```
0x06137C90 + 0x47C  = 0x0613810C
0x06137C90 + 0x3888 = 0x0613B518
0x0401C530 -> 0x0401E024 / 0x0401E0B2   (publisher 只有 2 个调用者)
0x0401E03E <- 36 bl + 130 b.w
publisher 前导字 @0x0401E03E = 0x5FFCE92D, @0x0401E042 = 0x46682100
```

---

## 7. 上机判据（一句话）与回滚

**判据**：插卡开机，屏幕出现 **`Style OK`**，且 `a:\NOVAHOLD.LOG` 有
`psset=0x11/0x01 ... pub=1 sync=eep:mir:eff=ok mask=ok rb=-`（三处读回一致）；
`a:\NAVPS27.ORIG` = 8 B 且 `style/variant` 等于你改之前的原值。

**回滚**（任选，前两条不需要重新编译）：

1. 菜单最后一页（Camera3）倒数第二行 **`Restore style`** → SET。
2. CFG 改 `PSTYLE_RESTORE=1`、`PSTYLE_SET=0`，插卡开机一次（跨重启有效：读 `NAVPS27.ORIG`）。
3. 兜底：关机拔电池 ≥2 分钟（所有站点都在 RAM；EEP 侧只改过 +2/+3）。
4. 若 `PSTYLE_PUB=1` 让相机卡住：拔卡/拔电池；下一次用 `PSTYLE_RESTORE=1`（或把 PUB 改 0）恢复。

**失败如何判定**：`sync=...FAIL` 或 `mask=bad` → 卡自己已把 2 字节写回并记 `rb=ok`；
若 `rb=fail`，用第 2/3 条。`why=real/guard/style/var/pubpre` = 根本没写，改 CFG 再来。

**未证清单**（报告 §5 展开）：发布器真机安全、`PSTYLE_STYLE` 索引↔屏幕名字、
variant 合法语义、EEP 持久化到物理 NVRAM 的时机。
