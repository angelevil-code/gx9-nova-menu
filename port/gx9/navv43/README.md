# navv43 — navv42 + 两个 P0（LUT 活性层回归 + 胶卷 SET 的 SD 卡 I/O 移出交换回调）

> 2026-12-13 · 交付目录 `port/gx9/navv43/` · 发布物 `out/GX9LDR_NAVV43.BIN`（**282 392 B**，
> sha256 `613420bd4ddf0af57b93ab3c559d7d827ff8681641e3afbe8d22105285845ad7`）
> 基线：**navv42 整目录复制**；navv42 及更早**一个字节都没改**（构建对受保护树 + 46 个已发布 BIN
> 做前后 sha256 校验）。**真机未跑**；完整报告见 `reports/navv43-2026-12-13.md`。

## navv43 相对 navv42 的改动（本目录自己的四个改动）

1. **P0-1：navv41 的 LUT 活性层并回来**。navv42 删掉了 navv41 的活性层，红队把继电器的
   `g_lut3d_on` 门改成永假后 navv42 的套件仍全绿而 `apbl=0`（相机不变色）——navv40 事故的同款。
   navv43 三方合并（`navv40 base / navv42 ours / navv41 theirs`，只有 `navanav.c` 有实质冲突），
   把 `LUTARM`、三档 arm（`awaylutsrc=0/1/2`）、`HOLDMAX`、卡截断拒绝（`why=0x29 cfgclip`）并回来，
   并让 `test_navv43_live.py`（131 条）进门禁；构建里自动跑**变异自检**（继电器永假 ⇒ **21 条红**，
   门槛 20）。
2. **P0-4：胶卷 SET 的卡 I/O 移出显示交换回调**。`hook_swap()` 只落 3 个 store
   （`pending_look`/`pending_cfg`/请求位）；读 `NOVALU<n>.BIN`（200 ms 预算）→ 提交 section →
   切表成功后写 `NOVAUI.CFG`（同样 200 ms）全部在 `nova_wd_tick()` 任务里。失败/超时 ⇒ 表不变、
   `lutrt=1`、不写 CFG。`test_navv43_io.py`（50 条）用按地址计数的 I/O 钩子证明 17 次真实交换里
   零文件 I/O。
3. **P1-2：首启 4 s 卡门**（对齐上游 `fw.c:102` 的 `CARD_SETTLE_MS 4000`）。只在"第一次读已失败"
   之后等满 4 s（原来 CFG 600 ms / LUT 1000 ms），日志 `cardsettle_ms=`；卡就绪的快速路径零改动，
   AWAY=0 仍与 navv42 逐字节等价。
4. **P1-3：OSD heal 退避 1→2→4→8 tick**（上限 8），新请求清零、失败回退一档。

**P1-1（菜单开着时挡 KEY_SET）与 P1-4 未做**：见 `reports/navv43-2026-12-13.md` §4 的现状与落点。

## 以下是 navv42 原文（其自身的三件事在 navv43 里全部保留，仍然有效）

## 这一版修的三件事（下面 §1..§6 是 navv40 原文，仍然有效）

1. **CFG 被 512 B 截断（根因）**：`static char cfgbuf[512]` 只读 511 B，而 navv40 交付卡的
   `NOVAHOLD.CFG` 是 **616 B**，`AWAY=1` 在偏移 **529** ⇒ `AWAY/KEYPOLL/OSDMENU/AUTOBACK/LUTPRE/
   AWAYDOT/AWAYBOTH/AWAYDB` 全被静默丢弃，22:35 那次飞行按 **AWAY=0** 跑（真机日志 `cfg=30`、
   无 `away=` 段）。navv43：缓冲 **2048**，读满时 `cfgtrunc=1` 明说，不再静默。
2. **一次按压 = 恰好一个事件 / 按住连发**：5 ms 采样器喂 **32 深按键队列**（只认 0→1，
   `prev` 每次扫描无条件更新，绝不合成 release），钩子每交换 pop 一个；按住 400 ms 后每 90 ms
   连发；只对方向键。单击 20/50/100/200 ms 各恰好一步（K1..K8）。
3. **菜单第一帧就没有对焦框**：两段式开启——tap 只置请求，`osd_off_plane_visible()` 确认平面已灭
   才画第一帧（≤200 ms 有界，超时记 `osdlate=1`）；OSD 过渡是看门狗 **tick 的第一条语句**；
   退出当场 `osd_off_menu_disarm()`（一次 store，无固件调用），相机自己下一次可见性 pass 就恢复；
   常驻自愈 + 有界重试 + 10 Hz 退避（O1..O11）。

**卡**：`GX9卡-navv43-胶卷` = `OSDOFF=0 OSDMENU=1 OSDV8=1 OSDV9=0`（菜单级两段式；回取景恢复）。
`OSDOFF=1` 仍可整趟关 OSD，且 **navv43 起在 AWAY 卡上不再被跳过**。
**断言**：7 个套件 **1 138 条**（99 + 182 + 315 + 111 + 80 + 225 + 126），任一条失败不出 BIN。

---

# navv40 — navv39（胶卷界面）+ navv37（首启与调度）+ navv38（OSD/退出）的合并版

> 2026-12-12 · 交付目录 `port/gx9/navv40/` · 发布物 `out/GX9LDR_NAVV43.BIN`
> 基线：**navv39 整目录复制**，然后把 navv37/navv38 相对 navv36 的改动**逐条移植**进来。
> navv36/37/38/39 及更早**一个字节都没改**（构建对受保护树 + 43 个已发布 BIN + 共享检查器
> 做前后 sha256 校验）。
> **真机未跑**：下面的结论来自离线验证（unicorn 逐字节 + 静态读 ELF/BIN + 依赖表算术），
> 未证项见 §6。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| 这一版是什么？ | 三版合体：navv39 的**胶卷选择器**（12 格 / 真的换表 / LUTSEL 持久化）+ navv37 的**首启/调度/日志**（优先级 120/125、先干活再 dly_tsk、4 槽日志轮转 + `boot#N`、CFG/LUT 有界重试、LUTPRE）+ navv38 的**菜单级 OSD 抑制与退出**（安装时只打补丁不武装、看门狗驱动一次 hide/show、`nav_menu_close()` 唯一出口、>150 ms 停摆兜底、一次点按回取景、2 s 长按仍只释放、`OSDMENU=0` 可整条关）。 |
| 三个特性真的同时在线？ | **是**，`test_navv43_merge.py` 在交付 BIN 上逐条量：T_CTSK 里 120/125、反汇编里"先干活再 dly_tsk"、连续 5 次开机 4 个槽位轮转且每行 `boot#N t_entry=`、菜单占屏时 `v[8]`/`v[9]` 的 bit0 同时归零、退出后恢复、编辑态一次点按回取景且值回滚、胶卷 12 格几何 + SET 真的换表。**223 条全过**。 |
| 有没有互相打架？ | 只有一处真冲突，已按"保功能、砍花活"的原则裁掉花活：navv38 的 **AUTOBACK**（SET 存强度行后自动退出菜单）在 navv39 里**没有可触发的行**了——第 6 页整页换成了 12 格胶卷，SET 的语义变成"应用这张表并留在页上（可以接着往下翻）"。所以胶卷页的 SET **不退出菜单**（这正是验收要求 3 的第一条），退出只走 Fn2。代码里 AUTOBACK 开关与 `autoback=` 日志字段保留（诚实打印），触发条件按页面判据保留（第 6 页进不了 EDIT，因此可证不可达），见 §3。 |
| AWAY=0 还是 navv39 吗？ | **是，逐字节**：`test_navv43_equiv.py` 用 navv39 自己的 14 个场景对**已发布 navv39 BIN** 比对（帧 / 整空间 store 审计 / 日志 / 固件补丁字 / 卡文件 / IO 计数），**182/182 通过**。navv39 本身又是对 navv36 逐字节等价的，所以 AWAY=0 这条链是 39→36 的传递。 |
| BIN | **280 708 B**（sealed，raw 280 668 + 40 B GX9S），sha256 见 §5；两次独立链接 + 两次封装逐字节相同。比 navv39 的 277 772 B 多 2 936 B（navv38 的 28 字节 trampoline + navv37 的轮转/重试代码与 25 个新日志字段）。 |
| 断言多少条？ | **915 条**：静态 **69** + AWAY=0 等价 **182** + 胶片页 **315** + 按键采样器 **126** + 本轮合并 **223**。一条命令全跑完，任一条失败不出 BIN。 |
| 上机一句话？ | 插桌面 `GX9卡-navv43-胶卷`：开机取景是**青橙**；点一下 Fn2 进菜单，翻到第 6 页（标题 FILM，右上 `7/9`）→ 4×3 胶卷筒，相机自己的对焦框/箭头**不再盖在我们的页面上**；方向键选、SET 换 look（画面立刻变、菜单留着）、Fn2 回取景（对焦框回来）；关机再开仍停在刚选那条；日志分成最多四份、每份开头写着第几次开机。 |

---

## 1. 卡（桌面，直接拷到 SD 卡根目录）

`GX9卡-navv43-胶卷/`（19 个文件，全 8.3 名，无子目录）：

| 文件 | 内容 |
|---|---|
| `GX9LDR.BIN` | `out/GX9LDR_NAVV43.BIN`（280 708 B，sealed） |
| `NOVAHOLD.CFG` | `AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 AWAYDOT=1 AWAYLOG=0 AUTOBACK=1 LUTPRE=1 OSDMENU=1` + 实测键掩码；**`OSDOFF=0`**（见 §3.3） |
| `NOVAUI.CFG` | `LUTSTR=4` / `LUTSEL=4`（青橙 = 第 4 格；开机高亮它） |
| `NOVALANG.BIN` | `out/NOVALANG_NAVV43.BIN`（80 736 B，与 navv39 的包**逐字节相同**：本版不新增任何字符串） |
| `NOVALUT.BIN` | 青橙表（与 `NOVALU4.BIN` 逐字节相同 = 开机直通时 arm 的那张） |
| `NOVALU0..11.BIN` | 12 条胶片表（每条 2 948 B） |
| `NOVALU.TXT` | 12 个中文名，一行一个（可改；载荷里另烘了同样的名字） |
| `怎么做.txt` | 上机步骤、日志读法、注意 |

**12 条 look（格子顺序 = NOVALU 编号 = `CARD` 行号）**

| # | look | 名字 | # | look | 名字 |
|---|---|---|---|---|---|
| 0 | portra-400 | 波特拉 400 | 6 | kodak-2383 | 柯达 2383 |
| 1 | portra-160 | 波特拉 160 | 7 | eterna | 埃特纳 |
| 2 | ektar-100 | 埃克塔 100 | 8 | gold-200 | 柯达金 200 |
| 3 | velvia-50 | 维尔维亚 50 | 9 | pro-400h | 富士 400H |
| 4 | **teal-orange** | **青橙**（默认） | 10 | acros-100 | 阿科斯 100 |
| 5 | classic-chrome | 经典铬 | 11 | mono-soft | 柔和黑白 |

---

## 2. 合并进来的是什么（三版各自的改动，逐条）

### 2.1 navv37：首启 + 调度 + 日志（`navanav.c` / `lut_hook.c`）

| 项 | 改动 | 日志证据 |
|---|---|---|
| 优先级 | 采样任务 `AWAY_KP_PRIO` **210 → 120**；看门狗新增 `EXIT_WD_PRIO = 125`（`cfg.away` 时用它，AWAY=0 仍 200） | `awaykpri=120 wdpri=125`，T_CTSK 里可读 |
| 先干活再睡 | 两个任务都改成**先 tick/采样，再 `dly_tsk`**（AWAY=0 保持 navv36 的 250 ms 顺序） | 反汇编可证（见 §5 W 组） |
| 日志轮转 | 4 槽：`a:\NOVAHOLD.LOG` / `NOVAHOL1.LOG` / `NOVAHOL2.LOG` / `NOVAHOL3.LOG`，槽 = `(boot#-1) % 4`；序号在 `a:\NOVABOOT.DAT`（magic `NBT1` + LE u32） | 连续开机能读到 4 份 |
| 每行头 | 每行（含 beacon 与 final）以 `boot#N t_entry=<ms>` 开头 | 文件第一行即证 |
| CFG 重试 | 首次读失败后再试 **3×200 ms**，用了几次记 `cfgretry=` | `cfgretry=1` / `3` |
| LUT 重试 | `NOVALUT.BIN` 读失败再试 **10×100 ms**，用了几次记 `lutretry=` | `lutretry=1` / `10` |
| LUTPRE | `LUTPRE=1`：settle 前先写一次表（成败记 `lutpre=`；引擎没装上则回滚记 3） | `lutpre=1` + section 写入字节数 +1 张表 |

### 2.2 navv38：菜单级 OSD + 退出（`osd_off.c/.h` / `navanav.c` / `ui.c/.h`）

| 项 | 改动 |
|---|---|
| MENU-SCOPED OSD | 安装时**只打补丁、不武装**（`osd_off_install_menu()`）；菜单占屏时由看门狗驱动**一次** builder/applier pass，把 `v[8]` **和** `v[9]` 的 bit0 强制为 0（只动 LCD 输出）；菜单消失先解除武装再驱动一次恢复（从相机自己的状态回来） |
| M2 契约 | **交换钩子里一次固件调用都不做**：`osd_off_menu_hide()/show()` 只从看门狗任务调用，`osdwant`/`osdpending` 只是给任务的请求闩锁 |
| 唯一出口 | `nav_menu_close()`：清 `nav_mode`（经 `nav_edit_abandon()` 回滚编辑值）+ 编辑态 + 计数 + 请求恢复 OSD；**Fn2 点按 / 看门狗兜底 / 释放通知**都走它 |
| 停摆兜底 | 点按闩锁超过 **150 ms** 没被钩子消费（相机停交换）→ 看门狗关菜单（`awaywdc=`） |
| 闩锁门 | 采样器只在"检测器电平为 0"或"钩子停摆"时才敢闩（消除重复闩锁吃掉释放的回归） |
| 回取景 | **一次点按从任何状态**（含 EDIT）回取景；`awayedit=` 记在编辑态里的点按 |
| 长按 | 2 s 长按**仍只走释放**（navv22 的 one-release-path），不额外退出 |
| 回退 | `OSDMENU=0` 整条关（不补丁、不 trampoline、不动显示块，画面即 navv39） |
| 徽标 | 状态行 `Look off`（`LOOKBADGE=1`，画在 hint 行右侧，宽度从图例里扣，不重叠） |

### 2.3 navv39：胶卷界面（原样保留）

12 格 4×3、`CARD[12][15][3]` 烘表、←→±1 / ↑↓±4、SET 应用 `NOVALU<n>.BIN`（校验在读入前完成，
失败不动 section/CFG）、`LUTSEL=n` + `LUTSTR=4` 写 `NOVAUI.CFG`、Fn2 回取景、缺表优雅回退、
开机按 `LUTSEL` arm（`film_look_get()`）。

---

## 3. 冲突与裁决（"保功能、砍花活"）

### 3.1 第 6 页的 SET 语义（唯一的真冲突）

- navv38 的 AUTOBACK：SET **保存强度行**后自动退出菜单（缺陷 3 的修法）。
- navv39 的胶卷页：第 6 页**整页**是 12 格，**没有任何行**，SET = 应用当前格的表。
- 裁决：**保胶卷页**。SET 应用并**留在页上**（可以接着翻下一格、再按 SET 再换），退出只走 Fn2。
  这同时满足验收要求 3："在胶卷页按 SET 不应触发退出菜单"。
- 代码形态：`nav_key()` 里 `if (film && nav_mode == MODE_NAV) film_apply(); else if (nav_mode ==
  MODE_EDIT) { … autoback 判据 … }`。第 6 页进不了 EDIT（`nav_enter_edit()` 只能由 SET 的最后一个
  分支进入，而第 6 页的 SET 被 `film` 分支先接住），所以 AUTOBACK 的触发条件在本版**可证不可达**；
  开关和 `autoback=` 日志字段保留，如实打印。

### 3.2 OSD 抑制 vs 胶卷页绘制

不冲突：OSD 抑制作用在**相机自己的 OSD 平面**（`v[8]`/`v[9]`），我们的页面画在 UI 平面，
两条路径不共享状态；且 hide/show 只在看门狗任务里做，不参与合成。测试里第 6 页在屏时
两个 OSD 字的 bit0 同时为 0，退出后逐字回到开机值（§5 O/F 组）。**没有启用 `OSDMENU=0`
回退**——功能全在。

### 3.3 卡上为什么不写 `OSDOFF=1`

`OSDOFF=1` 是"整趟飞行把相机 OSD 关掉"（navv4 的语义），和 navv38 的"只在菜单占屏时关"是两条
不同的路，同一张卡上同时写会互相打架（且 entry 里会先后走两次安装）。本版卡显式写 `OSDOFF=0`，
由 `OSDMENU=1` 负责。

---

## 4. 构建与验证（一条命令）

```sh
cd port/gx9/navv40 && sh build_navv43.sh
```

跑完依次：静态字段检查 (`gen_fields.py --check`) → 编译 35 个对象 → 链接（两次，逐字节比对）
→ 封装 GX9S → 语言包（钉 sha256）→ 烘表自检 → **静态 69** → **AWAY=0 等价 182** →
**胶片页 315** → **合并 223** → **采样器 126** → 写桌面卡 → 受保护树/43 个 BIN 前后 sha256 复核。

任一条失败不出 BIN。

---

## 5. 验证清单（本轮新增的 223 条怎么分组）

| 组 | 条数 | 量的是什么 |
|---|---|---|
| S | 50 | 三版的符号与字面量都在**这个** BIN 里（`lut3d_card_reload` / `osd_off_*` / `nav_menu_close` / `log_path_select` / `boot#` / `t_entry=` / `cfgretry=` … `Look off`），navv39 的 `looks_grid_*`/`film_cfg_*`/`lut3d_look_apply` 没丢，日志自称 `NAVV43` |
| W | 7 | 反汇编：`away_kp_task` 与 `nova_wd_task` 里 **work 的调用序号 < `dly_tsk`**（`dly_tsk` 是地址 0x041B2F34，按 `movw/movt`+`blx` 认出来） |
| P | 12 | `acre_tsk()` 实参：AWAY=1 时两任务优先级 **{120,125}**、entry 分别是采样/看门狗、栈 1 KiB/4 KiB；AWAY=0 时**只建看门狗**且 **200**，日志无 `awaykpri=` |
| L | 30 | 连续 5 次开机：槽位 0→1→2→3→0 轮转、每份以 `boot#N t_entry=` 开头、写次数 ≥2（beacon+final）、`NOVABOOT.DAT` = `NBT1`+LE 计数、**旧槽不被覆盖**、AWAY=0 不建计数文件也不加头 |
| R | 11 | 读失败注入：`cfgretry=1`（重试后读到卡）/ `3`（三次后回落默认、飞行照常）/ `lutretry=1`（重试后真的 arm）/ `10`（放弃，`awaylut=0`）/ 一次读成不打印 |
| T | 5 | `LUTPRE=1` → `lutpre=1`，section 写入字节数 **5864 > 2932**（早写一次），但最终 section 与 LUTPRE=0 **逐字节相同** |
| O | 30 | 菜单级 OSD：装好但**未武装**、钩子进 applier **0 次**、看门狗**一次** pass 后 `v[8]`/`v[9]` bit0 同为 0、UI 平面不动、hidden 期间相机重建也压不回来（record 的两个 OSD 字被清零、其余字段不变）、退出后显示块与开机快照**逐字节相同**；`OSDMENU=0` 不补丁、不写 trampoline、菜单照用；外来 applier → `osdms=0x31` fail-closed；AWAY=0 一条都不做 |
| X | 22 | 退出：编辑态**一次点按**回取景（`awayedit=1 awayclose=1 abandons=1`，值回滚到 SET 时）、下次打开不粘 EDIT、停摆 500 ms 后看门狗关（`awaywdc=1`）且同 tick 恢复平面、50 ms 不算停摆且钩子路径仍优先、1.9 s 不退出 / **2.1 s → exit=hard → released=1 → restore=ok** 且 applier 复原、释放后再交换不重复计数（幂等） |
| F | 26 | 胶卷页在这一切之下：开机按 `LUTSEL=4` arm（section=青橙节点）、网格开在该格、Fn2 进、**OSD 被关**、RIGHT 只动光标不动页、SET **应用并留在菜单**（两个 live section 都是该表节点、`LUTSEL=5`、其它字节保留）、Fn2 一次回取景且 OSD 逐字恢复、离开菜单不回滚 look；`OSDMENU=0` 时同样能换表能退出 |
| B | 4 | 三个来源 BIN 仍是已发布字节；navv40 比 navv39 大（合并有成本） |

---

## 6. 未证 / 限制（**真机未跑**）

1. **真机一次都没跑**。所有"应看到"都是离线（unicorn + 固件真字节）与静态读 BIN 的结论。
2. **优先级 120/125 是否真的被调度**：来源是 navv37 对 2026-12-12 卡片的分析（210/200 建了任务
   却 `awaywdpoll=0`）+ 上游 GX9 卡加载器用 120 起长任务。离线只能证明**交出去的 T_CTSK 是 120/125**，
   不能证明内核一定调度——这正是 navv37 要在日志里打 `wdruns=`/`awayktask=` 的原因；下一张卡看这两个数
   就能定论。
3. **`v[9]`（第二块 OSD 平面）是否在所有机身上都该关**：navv38 的依据是固件自己的全关 helper
   （0x04068F02）也清 `+0x20C` bit0。本版按"菜单占屏时两块都关、退出按相机原值恢复"实现；
   真机上若画面异常，把 `OSDMENU` 改 0 即可整条回退。
4. **轮转的写入时机**：`p_file_write` 是 truncate 写，所以一份日志只保留**最后一次**写的行
   （beacon 会被 final 覆盖）。轮转的价值是"4 次开机各留一份"，不是"一份里保留全部行"。
5. 胶片页的 720 宽回退组、烘表与名字的算法细节沿用 navv39 的结论（见 `navv39/README.md` §2），
   本版未改。

---

## 7. 产物

| 文件 | 说明 |
|---|---|
| `port/gx9/navv40/` | 源码 + 构建 + 五个测试套件 + 说明 |
| `out/GX9LDR_NAVV43.BIN` | 交付 BIN（280 708 B，sealed） |
| `out/NOVALANG_NAVV43.BIN` | 语言包（80 736 B，与 navv39 逐字节相同） |
| `~/Desktop/GX9卡-navv43-胶卷/` | 19 个文件的卡 |
| `reports/navv40-2026-12-12.md` | 本轮报告 |

---

## 8. 目录里新增/改动的文件（相对 navv39）

| 文件 | 状态 |
|---|---|
| `navanav.c` | **三方合并**：navv39 + navv37 的 241 行 + navv38 的 265 行（4 处冲突人工裁决；复现与复核脚本随目录交付：`merge_navanav.py` / `check_merge_navanav.py`） |
| `lut_hook.c/.h` | 合并进 navv37 的 `lut3d_card_reload()`（另手写 1 个头声明） |
| `osd_off.c/.h` | 换成 navv38 的菜单级版本（navv39 该文件与 navv36 相同） |
| `ui.c` | navv39 的重写 + navv38 的 `Look off` 徽标（3 处：标志/宽度/右对齐绘制） |
| `ui.h` | 加 `ui_look_off_set()` / `ui_look_off()` |
| `build_navv43.sh` `quick_build.sh` `check_navv43.py` `check_cfg_navv43.py` `mk_cards_navv43.py` `navv43_harness.py` `navv43_osd_harness.py` | 由 navv39 对应文件改名并按合并后的依赖更新 |
| `test_navv43_equiv.py` `test_navv43_grid.py` `test_navv43_kp.py` | 继承的三个套件（等价套件的父改成 navv39） |
| `test_navv43_merge.py` | **本轮新增**：三版同时在线 223 条 |
| `mklang_v39.py` `lang_zh_navv39.txt` `lang_extra_navv39.txt` | 原样保留（语言包与 navv39 逐字节相同） |
