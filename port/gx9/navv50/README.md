# navv50 —— navv49（熔断）+ navv47（开机守卫）合并：**最终安全版**

基线：两条分支**各自**从 navv46 独立切出。navv50 = `navv46 + navv49 的 fuse 模块/7 处调用点 + navv47 的守卫模块/3 处调用点`，
是两边的**并集**，没有改 navv46 / navv47 / navv49 任何一个字节（M0/I5 断言）。

- 报告：`reports/navv50-2026-12-13.md`
- 交付：`out/GX9LDR_NAVV50.BIN`（= `out/navv50.sealed.bin`，286 720 B）+ 桌面 `GX9卡-navv50-胶卷`
- CFG：navv46 的 **710 B 原版**（`md5 290f8925c100a2788d4d8628a2f217ce`），只换 BIN；本版不新增 CFG 键

## 合并顺序（代码里是源码顺序，不是承诺）

```
entry()：
  1  payload_verify / init_mem
  2  fuse_boot(&g_fuse)                     ← 熔断 gate：第一个行为动作
  3  if (FUSED) { recover ? : notice; return V_FUSE }   ← 熔断态在这里就返回
  4  nova_boot_guard()                      ← 守卫：修上一次的残留（熔断态走不到这里）
  5  ui_init(); … cfg_load();               ← 第一次读卡在守卫之后
  6  UNINSTALL 卡放行
  7  if (guard==REFUSE && HOOK) { log; return V_REFUSE } ← 守卫拒绝：**没有 claim**
  8  gates / LUT / 页面准备 …
  9  fuse_claim(&g_fuse, t0)                ← 守卫修完之后、install() 之前
 10  iw = install();                        ← 不可返回点
```

四条规则因此是**结构**保证：

1. **熔断 gate 是第一个动作**，比守卫还早；熔断态直接 `return V_FUSE`，守卫根本不跑。
2. **守卫在 install() 之前、在 cfg_load() 之前**（它修的是上一次的残留）。
3. **claim 在守卫之后、install 之前**：守卫拒绝在 `return V_REFUSE` 处就结束，那次**从未 claim**，所以
   `fail` 不会加（无需回滚）；`fuse_abort()` 仍保留给 install() 自己的拒绝（navv49 原有行为）。
4. 日志字段两边都保留：`guard= stale= gwhy= gsite= gsitew=`（navv47）与
   `fuse_kept<N> fuse_fail<N> fuse_try<N> fuse=ok fuse=recovered`（navv49）；干净 AWAY=0 首飞一个都不打。

## 熔断态（最高优先级）

`fail >= 3` 且没有恢复令牌时：**零固件写、零任务、零 `dly_tsk`、零像素、零 install、返回 `V_FUSE`**。
守卫**不执行**（连站点都不读——测试用读钩子量到 0 次站点读）。唯一卡 I/O：
读 `a:\NOVAFUSE.OK`（令牌）、读/写一次 `a:\NOVAFUSE.TXT`（幂等通知）。

恢复：卡根目录放 `a:\NOVAFUSE.OK`（用后截断）或开机按住 **Fn2+SET**；恢复后的这一飞**照常跑守卫**
（这正是"7 处残留 + 3 次失败 → 第 4 次熔断 → 放令牌 → 第 5 次 guard=1 stale=7 修好并 install"的场景）。

## 守卫（navv47 原样）

7 个站点三态判定：原厂字 → 干净；**我们的**（精确补丁字，或 Thumb `B.W`/`BL` 落点在本项目独占的
`[0x03E9F098,0x03E9F100)` / `[0x04758020,0x0475802C)`）→ 放回原厂字节 + 回读（`guard=1 stale=N`）；
**别人的** → `guard=2` 拒绝、整趟零写（两相结构：第一相只分类）。守卫只读写固件字，**不碰卡**。

## 构建与闸门

```sh
cd port/gx9/navv50
sh build50.sh     # 重编 navanav.c + fuse.c，链接其余 36 个 navv46 .o -> out/navv50.sealed.bin
sh check50.sh     # 2 479 条断言：2 471 绿 + 8 条红断言落在 7 个点名条件里
sh publish50.sh   # -> ../../../out/GX9LDR_NAVV50.BIN + 桌面 GX9卡-navv50-胶卷
```

`build50.sh` 只重编两个源文件；其余 36 个 `.o` 与 navv46 **逐字节相同**（M0 断言）。
`test_navv50_merge.py` 是本次新增的 **395 条**（合并顺序、AWAY=0 逐字节等价、熔断态审计、
交互场景、claim 不回滚、证明、恢复、日志字段、边界）。

## 文件

| 文件 | 作用 |
|---|---|
| `navanav.c` | 唯一被合并的载荷源文件（两边调用点/日志字段的并集 + 顺序注释） |
| `fuse.c` / `fuse.h` | navv49 的熔断模块，**逐字节未改** |
| `navanav.ld` | navv49 的链接期断言（.bss 不得进入 canary A/B 区） |
| `build50.sh` | 重编 navanav.c + fuse.c 后链接（输出 `out/navv50.*`） |
| `check50.sh` | 一条命令的闸门；7 个点名预期红 |
| `publish50.sh` | 两件交付物（flat BIN + 桌面卡），校验 CFG 仍是 navv46 的 710 B |
| `test_navv50_merge.py` | **395 条**：本版自己的合并契约 |
| `test_navv47_guard.py` | 从 `navv47/` **逐字节复制**（md5 相同）；在 navv50 上 **306/306 全绿** |
| `test_navv49_fuse.py` | 从 `navv49/` **逐字节复制**；在 navv50 上 270 条中 **269 绿 + 1 条树审计预期红** |
| `test_navv46_root.py` / `test_navv43_*.py` / `test_navv44_install.py` / `test_navv45_order.py` / `bisect_navv44.py` | 从 navv49（= navv46）**逐字节复制**，未改；放在本目录只为了让套件解析到 navv50 自己的 `out/navanav.nm.txt` |

## 预期红（点名，不隐藏）

| 条件 | 套件 | 断言 | 为什么 |
|---|---|---|---|
| R_F15 | fuse | 1 | 树审计只认识 navv49 的新文件；navv50 多了 `build50.sh`/`check50.sh`/`test_navv50_merge.py` |
| R_A2 | root | 1 | "t0 与 patch 相邻"——navv49 的 **RAM-only claim** 就插在两者之间（按设计；不产生卡 I/O） |
| R_E8 | equiv | 2 | 种下的外来 funnel 字：守卫比 navv46 的 idgate 更早拒绝（`refuse=guard why=0x2A` vs `refuse=idgate why=0x35`）；裁决/站点字节/FB/I-O 相同，只有日志文本不同（= navv47 的 R4） |
| R2 | io | 1 | navv46 自己的：AWAY 看门狗的卡探测被移除，"路径上有卡 I/O"这条断言按设计不成立 |
| R1 | merge | 1 | navv45 自己把 `dly_tsk` 顺序倒过来，"先干活后 dly" 的旧 pin |
| R5 | merge | 1 | O7 种了外来 OSD 字：守卫整趟先拒绝（与 R_E8 同一策略的第二个站点） |
| R3 | order | 1 | navv45 的"只加一行"审计；navv46+ 早就不是一行 |

## 边界（诚实清单）

- **真机未跑**。下面所有"已验证"都是 unicorn 上的结果；上机结论等真机。
- 熔断计数器在 `0x00B2F000`（loader 1 MiB 读窗口之外、program 段之外、slot 之内）。**这台机器复位/软关机
  是否保留这段 DRAM 仍未证**——载荷只能测（`fuse_kept` + canary A/B），不能证。若实测不保留，熔断等于失效，
  这是 navv49 已列的前提。
- **假阳性**：连续 3 次"走到 install 却没活过 30 s/120 帧，也没有正常 release"的正常关机 → 会误熔断；
  按"宁可多熔断一次"接受，Fn2+SET / NOVAFUSE.OK 可恢复。
- **熔断态不跑守卫**（按题目要求）：熔断返回时上一次的站点残留**留在 RAM 里**，不会由本版放回。
  如果那些残留本身能让固件复位，熔断态仍可能复位循环——但**不会再安装任何东西**。这是"熔断态绝不复位（熔断状态
  不被复位/绕过）"优先于"顺手清残留"的直接代价，列为未证风险。
- 守卫只覆盖 `entry()` 之后；固件在载荷被调起**之前**执行残留的路径（别人 §29/§30 的钩内 tick 方案）本版不做。
