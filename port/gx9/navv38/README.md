# navv38 — navv36 + **修掉你真机上报的四个界面缺陷**（AF 叠层 / Fn2 回不来 / SET 不自动回 / Look off）

> 2026-12-12 · 交付目录 `port/gx9/navv38/` · 发布物 `out/GX9LDR_NAVV38.BIN`（**274 728 B**，
> sha256 `42267413635c935e1c210bfd73b8f1a284112bae18c2564adb5d3ffc24b4827e`；两次独立链接 + 两次封装逐字节相同）
> 基线：**navv36**（`out/GX9LDR_NAVV36.BIN`，272 976 B，sha256 `8004795d…e72bc6`）**整目录复制**，
> 只改 **5 个载荷源文件**：`navanav.c`、`osd_off.c`、`osd_off.h`、`ui.c`、`ui.h`。
> navv36 及更早、`repo/`、`_todo.json`、`CURRENT.md`、`verify_all.sh`、其他卡包**一个字节都没改**
> （构建对 2 624 个受保护源文件 + 40 个已发布 BIN 做前后 sha256 校验；本版还额外要求**没有**改动
> `port/gx9/navv37/`——那是另一个 agent 的工作，本版连读都不依赖它）。
> **真机未跑**：本报告所有结论来自 ① 真固件字节（`out/gx9_dec/03_program.bin` +
> `out/ramdump/A1-liveview.BIN` 的真显示影子块）、② unicorn 里跑**真 builder → 真 applier →
> 我们的 28 字节跳板**、③ 已发布的 **navv36 BIN 逐字节等价**对照。未证项见 §7。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| ① 相机 AF 框浮在菜单上 — **是哪一层在画？** | **相机的 OSD 平面**：`0x05EE5DE4+0x1CC` bit0（平面 A）与 `+0x20C` bit0（平面 B），独立的扫描平面，**叠在我们合成的 UI 平面之上**。证据：`reports/osd-deep-2026-12-08.md` §2.2（"OSD 平面有自己的源缓冲 +0x220/+0x224，与我们的 UI 缓冲不同；builder 在 OSD 平面打开时**主动把 A 层强制关掉**"），以及 11 份真机 dump 里 `+0x1CC=0x10001C41` / `+0x20C=0x00001000` 完全一致。**它不是 A/B/C，也不是我们冻的那一层** —— 所以"把菜单画满"永远盖不住它，官方量法只有一个：**关平面**。 |
| 那 OSDOFF 为什么没用？ | 因为 **AWAY 卡上 OSDOFF 是被故意跳过的**（navv28 起 `osdskip=1`，理由写在代码里：直通飞行要让取景"看起来就是相机"）。也就是说 青橙/反相 这类卡**从来没有装过** OSD 平面过滤器 —— 用户看到的 AF 框不是"关了一半"，是**一次都没关过**。navv4 的 `OSDOFF=1` 只在 AWAY=0 的冻结卡上生效。 |
| 怎么修的？ | **MENU-SCOPED 模式**：AWAY 卡照旧在 install 阶段打上可见性 applier（`0x0407F9AA`，4 字节 B.W + 28 字节近跳板，可逆），但**不武装**（`armed=0`，取景像素一个不动）。菜单占屏时由**看门狗任务**武装并驱动**一次**固件可见性 pass，`v[8]=0` **且** `v[9]=0`（两块 OSD 平面，仅 LCD 输出）→ `+0x1CC`/`+0x20C` bit0 归零；菜单消失时**先解除武装再驱动一次 pass**，于是平面按**相机当时自己的状态**恢复，而不是按我们记下的旧值。全程**不在交换钩子里做**（那里一次固件调用都不能有）。 |
| ② 短按 Fn2 回不到取景 — 为什么？ | 三个原因叠加，**其中两个在本版是真实缺陷**：<br>**(a) 编辑态**：旧代码在菜单里收到 tap 只把 `away_menu=0`，**没有清 `nav_mode`**，于是模式停在 EDIT（下次进菜单还是编辑态，行还锁着）。本版：**一次点按就回取景**，并顺带取消编辑（值回到 SET 时的值）。<br>**(b) 钩子停摆**：把 tap 变成状态变化**只能在交换钩子里**（菜单状态住在那儿）。相机在你按 SET 之后可能**停止交换画面**，闩锁就一直挂着，钩子永远吃不到它 —— 而 2 秒长按由看门狗的"钩子停摆宽限"完成，这正是卡片上"短按没反应、长按直接卸载"的形状。本版：**看门狗也有一条完成路径**（`awaywdc=`）。<br>**(c) 重复闩锁（本版发现并修）**：`away_kp_note()` 过去对**采样器自己的电平**做沿检测，于是在"钩子已经解过的按下还按着"时（看门狗 10 ms tick，帧 25–40 ms）会再闩一次；下一次交换把这条合成高电平喂给检测器，而那次交换通常正是**松手** —— 松手被吞掉，检测器电平卡在高位，**下一次点按就没有沿了**。本版加门：只有检测器电平还是 0（或钩子已停摆 >150 ms）才允许闩锁。 |
| ③ SET 后不自动回取景 | 新增 `AUTOBACK=1`（默认开，AWAY 门控）：在 **Looks 页强度行**（模型里唯一的百分比行，`V13_LOOKS_PAGE`/`V21_STR_ROW`）按 SET **存好并回取景**。存不下时（如卡上没有 `NOVALUT.BIN`）**不自动退出**，屏幕留着那句原因（错误提示不能被我抢走）。`AUTOBACK=0` 退回 navv36 行为。 |
| ④ `LUTSTR=0` 停在菜单 | 状态行（navv8 的 hint row，第 444–479 行）右侧新增 **`Look off`** 徽标（强调色、右对齐，图例的可用宽度里扣掉它的宽度，保证"单独重绘这一行 == 整页重绘"的老性质仍然成立）。判据是**引擎活状态**：`lut3d_strength()==0` 或 section `mode==0`，不是页面模型。`LOOKBADGE=0` 可关。并且与 ③ 联动：0% 时按 SET 也能正常回取景。 |
| AWAY=0 还是 navv36 吗？ | **是，逐字节**：`test_navv38_equiv.py` 拿**已发布 navv36 BIN** 跑 **14 场景 182 条**（帧 / 整空间 store 审计 / 日志 / 固件补丁字 / 卡文件 / I/O 计数）。四个修复**全部 AWAY 门控**：AWAY=0 时 `osd_off_install_menu()` 不调用、`AUTOBACK` 分支不进、徽标不画、`nav_menu_close()` 不会被调用，新日志字段一个都不打印。 |
| 断言多少条？ | 本版自有 **1 181 条**：静态 **336** + AWAY=0 等价 **182** + AWAY **149** + Fn2 **41** + 采样器 **126** + 兜底 **93** + LUT 开机 **84** + navv31↔navv38 对照 **40** + **本版新增的缺陷套件 130**（`test_navv38_menu.py`，见 §6）；外加卡自检（`mk_cards_navv38.py`：46 条 CFG 检查 + 44 条 unicorn 断言）与父套件（`run_parents.sh`，navv19..navv26 原文件未改）。 |
| 上机一句话？ | 插桌面 `GX9卡-navv38-青橙`：取景**带青橙**；点 Fn2 进菜单 —— **菜单上不该有会动的对焦框**；再点一下**一定回取景**（编辑态里也一样）；在 Looks 页强度行按 SET **存好并自动回取景**；调到 0% 时状态行出现 **Look off**；按住 2 秒 → `Restored: OK` 并还原。 |

---

## 1. 卡（桌面，拷到 SD 卡根目录）

| 卡 | CFG | 应该看到什么 |
|---|---|---|
| `GX9卡-navv38-青橙` | `AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 AWAYDOT=1 AWAYLOG=0 AUTOBACK=1 OSDMENU=1 LOOKBADGE=1` + `out/luts/teal-orange/NOVALUT.BIN` | 取景**带青橙**；Fn2 进菜单**无对焦框**、再点**回取景**、按住 2 s → `Restored: OK`；强度行 SET 自动回取景；0% 时 `Look off` |

5 个文件：`GX9LDR.BIN`（= `out/GX9LDR_NAVV38.BIN`）、`NOVAHOLD.CFG`（485 B）、`NOVALUT.BIN`
（Teal and orange，2 948 B，sha256 `fd1daa9b…c2673937`）、`NOVALANG.BIN`（navv19 包 75 008 B）、`怎么做.txt`。
8.3 安全名、无子目录（PAYLOAD-RULES 6）。卡自检：`mk_cards_navv38.py` 会在 unicorn 里按**这张卡的 CFG**
把"装 OSD 路径 → 开菜单 → 看门狗隐藏 → 点按回取景 → 看门狗恢复 → 2 s 长按释放"整条走一遍。

`AWAYLOG=0` 是按需求写的：不再往卡上写 `a:\NAVAWAY.LOG`（想看每次状态变化就把这一行改成 1）。

---

## 2. 缺陷 ①：AF 叠层是谁画的、为什么"盖"不住、本版怎么遮

### 2.1 是哪一层

| 事实 | 证据 | 等级 |
|---|---|---|
| 相机 OSD 是**独立扫描平面**，有自己的源缓冲与使能位 | `reports/osd-deep-2026-12-08.md` §2.2：影子块 `+0x220/+0x224` 是每会话不同的总线句柄（`0x92220000…0x9DB40000`），而我们的 UI 平面源 `+0x120` 始终是 `0x19A2C800/0x19DB0800` | **A**（字节级） |
| 平面 A 使能 = `+0x1CC` bit0，平面 B = `+0x20C` bit0 | 叶子 `0x04066622` 的 `bfi r1,r6,#0,#1` + `str.w`；"全平面关"函数 `0x04068F02` 对 `+0xac/+0x10c/+0x190/+0x1cc/+0x20c` 一律 `bic #1` | **A** |
| 11 份真机 dump：平面 A **开着**（`+0x1CC=0x10001C41`），平面 B 关着（`+0x20C=0x00001000`） | `out/ramdump/*.BIN` | **A** |
| 它是**叠在 UI 平面之上**被混合的 | 冻结 swap / 钉住 UI 源都挡不住网格（真机事实）+ 上表的独立使能位与独立缓冲 | **B+** |
| AF 框/网格属于这块平面 | 报告 Q1 裁决（"不是 A/B/C，是第四块平面"） | **B** |

**结论**：`OSDOFF` 关的是 `v[8]`（平面 A），而 **AWAY 卡上 OSDOFF 从来没装过**（`osdskip=1`）。
所以用户看到的不是"只关了一半"，是"一次都没关"。

### 2.2 为什么不能在菜单里"画满盖住"

`compose()`/`compose_band()` 写的是 **UI 平面**（`+0x190`/`+0x120` 指向的那两块缓冲）。相机 OSD
是**另一块平面、且在上层**：我们写满 720×480（甚至把 720..864 的右边缘也填掉）也只会改变
"下面那张图"。这条在 `reports/osd-deep-2026-12-08.md` 里已经被"冻结 swap 后网格仍然出现"这句
真机事实钉死。`REPAIR=1` 的每 8 帧抽样也帮不上：它比的是**我们这块缓冲**的字节。

### 2.3 本版的做法：只在菜单期间关平面（MENU-SCOPED）

```
install (AWAY=1, OSDMENU=1)         菜单进屏 (tap 打开)                菜单离屏 (tap/自动回/看门狗)
  osd_off_install_menu()               st.osdwant = 1                     st.osdwant = 0
    ├ 4 字节 B.W @0x0407F9AA           st.osdpending = 1                  st.osdpending = 1
    ├ 28 字节跳板 @0x03E9F0C8                          │                                   │
    ├ 捕获相机自己的 11 字记录（builder 强制 pass）      ▼                                   ▼
    └ armed = 0                       ┌──────── 看门狗任务 nova_wd_tick()（10 ms）────────┐
       平面照旧可见                    │ should hide: osd_off_menu_hide()                  │
       取景像素一个不动                │   armed=1 → 一次 builder/applier pass → v[8]=v[9]=0 │
                                       │ should show: osd_off_menu_show()                   │
                                       │   armed=0 → 一次 builder/applier pass → 按相机状态恢复│
                                       └───────────────────────────────────────────────────┘
```

* **只碰 2 个字**：`+0x1CC` 与 `+0x20C` 的 bit0（LCD 输出 `v[0]==0`）。`v[7]`（我们的 UI 平面）、
  `v[4..6]`（A/B/C）、`v[1..3]`、`v[10]` **一个字节都不动** —— `test_navv38_menu.py` M3 用
  "整个 0x400 字节块只有这两个字变了"来断言，M4 再拿**相机形状的 11 字记录**打一遍 applier，断言
  记录里只有 `v[8]` 被改成 0。
* **钩子零固件调用**：M2 在 applier 上挂代码钩子，断言"打开菜单那次交换 + 之后 3 次交换"里
  applier **进入 0 次**；隐藏/恢复各只进入 **1 次**，而且都发生在 `nova_wd_tick()` 里。
* **fail-closed**：applier 序言不对（M7 把 `0x0407F9AA` 改成 `nop`）→ `osdmenu=0 osdms=0x31`，
  跳板不写、applier 不动、一个字节都不改。
* **可逆**：释放路径（长按 2 s / Exit NOVA / 拔卡）走 `osd_off_disarm(1)`：先解除武装、把捕获的
  记录按"直通"再压一遍（平面回开），再把 applier 的 4 字节还原；**28 字节跳板故意不清**（另一个核
  可能还拿着那条 B.W，见 P0-1）。Q1/R1 断言了还原后的 applier 字、平面 bit0、funnel 字。

### 2.4 为什么把"驱动一次 pass"放在**任务**里，而不是钩子里

`osd_off_menu_hide()/show()` 要拿固件自旋锁 `0x13` 并调用可见性 builder（`0x0406C2B2`）。交换钩子
运行在显示回调里，项目的硬规矩是**那里不调用固件、不做任何可能阻塞的事**（navv31 的
`pix_guard()` 教训）。看门狗任务在 AWAY 时是 **10 ms** tick，已经在真机上被证明在跑（navv36 的
`a:\NAWAY.LOG` 信标就是它写的），所以把"一次固件调用"放在它身上：钩子只置一个 latch，任务执行。

**代价**：菜单进/离屏后最多 **10 ms** 内平面才切换（肉眼不可见）；一次进/出各一次固件 pass。

---

## 3. 缺陷 ②：短按 Fn2 回不到取景

### 3.1 旧代码的三个真实原因

| # | 原因 | 证据 | 本版修法 |
|---|---|---|---|
| a | 菜单里的 tap 只清 `away_menu`，**不清 `nav_mode`**：回取景后仍停在 EDIT，下次进菜单还是编辑态、行还锁着 | navv36 的 `hook_swap()` MENU 分支（`st.away_menu = 0u;` 之后直接 `return 0u`） | `nav_menu_close()`：一处出口，先把编辑**无像素地**收掉（值回滚），再改状态 |
| b | tap 只能由**交换钩子**消费；相机在 SET 之后停摆时闩锁永远挂着，2 s 长按却由看门狗的"钩子停摆宽限"完成 → "短按没反应、长按卸载" | `away_kp_take()` 只在 `hook_swap()` 里被调用；`nova_wd_tick()` 里 `stalled` 的宽限路径 | 看门狗：**挂起超过 150 ms**（`AWAY_MENU_STALL_MS`）的闩锁由它关闭菜单（`awaywdc=` 计数），同一 tick 把 OSD 平面恢复 |
| c | **重复闩锁**：`away_kp_note()` 只看采样器自己的电平，钩子已解过的按下被看门狗再闩一次；下一次交换（通常正是松手）被合成高电平喂进检测器 → 松手被吞 → 电平卡高 → 下一点按没有沿 | 本版新增的 `N5` 用例：旧逻辑下"press → tick → release → tap"第二下不生效 | 闩锁门：只在**检测器电平为 0**或**钩子已停摆 >150 ms** 时闩 |

### 3.2 现在的契约（写清楚，别猜）

* **一次短按 = 回取景**，从 NAV **和** EDIT 都一样。EDIT 里那一下**同时取消编辑**（值回到 SET 时的值）
  ——底行图例本来就写着 `Fn2 Cancel`。
* 相机停摆时也能回来（看门狗完成，最多等 150 ms）。
* 2 秒长按仍然**只**走"释放"这条路（`EXIT_HARD` + `Restored: OK`），**不会被 tap 抢走**。

`sits` 断言：N1（EDIT 一次点按）、N2（下次进菜单是 NAV）、N3（无交换也能关）、N4（不抢正常路径、
50 ms 不算停摆）、N5（重复闩锁回归）。

---

## 4. 缺陷 ③：SET 保存后自动回取景（`AUTOBACK=1`）

* **触发条件**：`cfg.away && cfg.autoback && !nav_confirm_bad &&` 页面是 `Looks`（第 7 页）
  且行是 `V21_STR_ROW`（强度行）。
* **为什么只有这一行**：它是模型里唯一的"百分比/强度"行（`lut3d_strength()` 0/25/50/75/100 %）。
  其它行（页面 0/相机页/语言/菜单样式…）的 SET 仍然**就地确认**，不抢屏幕。
* **存不下就不走**：`v21_looks_strength()` 返回 0（例如卡上没有 `NOVALUT.BIN`）时
  `nav_confirm_bad=1`，AUTOBACK 不触发，屏幕留着 "No card LUT" 那句话。
* **怎么实现的**：`nav_key()` 只置 `nav_back_want`；真正的出口还是 `hook_swap()` 里的
  `nav_menu_close()`（"谁占着屏幕"只有它知道）。
* 断言：O1（默认开：存好 + 回取景 + section 换成新 rung）、O2（`AUTOBACK=0` 留在菜单）、
  O3（拒绝时不自动退）、O4（非强度行不退）、O5（AWAY=0 没有这些字段）。

---

## 5. 缺陷 ④：`Look off`

* 判据 = **引擎活状态**：`lut3d_strength()==0` 或 section `mode==0`；`LUTHOOK=0`/`LUTPROBE=1` 时
  不显示（没有 look 可丢）。
* 位置 = **状态行**（navv8 的 hint row，`HINTS_Y0=444`，高 36），强调色右对齐；
  图例的可用宽度里**扣掉**它的宽度，因此"单独重绘这一行 == 整页重绘"仍然成立
  （`nav_redraw_hints()`/`nav_redraw_mode()` 都会先 `nav_sync_status()`）。
* 字符串是英文 `Look off`：语言包里没有这个 key，按既有规则**回落英文**（和
  `ui_draw_exit_notice()` 的牌子一样）。**未证**：中文包下这四个字不会翻译。
* `LOOKBADGE=0` 关；AWAY=0 **永不**显示（逐字节等价的红线）。
* 断言：P1（0% 时 `lookoff=1` 且状态行像素真的不同）、P2（`LOOKBADGE=0` 时与 rung-4 的状态行**逐
  字节相同** —— 负控）、P3（徽标跟引擎走，不跟页面模型）、P4（从菜单把 look 关到 0，徽标出现）。

---

## 6. 这一套怎么自己跑

```bash
cd port/gx9/navv38
sh build_navv38.sh                     # 编译 + 链接两遍 + 封装两遍 + 全部套件 + 两张卡
python -B test_navv38_menu.py --bin out/navv38.sealed.bin --nm out/navanav.nm.txt   # 本版新增的缺陷套件
python -B check_navv38.py --elf out/navv38.elf --bin out/navv38.bin \
        --sealed out/navv38.sealed.bin --nm out/navanav.nm.txt                      # 336 静态
python -B test_navv38_equiv.py --bin out/navv38.sealed.bin \
        --parent ../../out/GX9LDR_NAVV36.BIN --parent-nm ../navv36/out/navanav.nm.txt   # 182 等价
```

`test_navv38_menu.py` 用的是 `navv38_osd_harness.py`（navv36 机器的子类）：它把**真固件段**
（`out/gx9_dec/03_program.bin`，`0x03E80000`）、**真 loader 槽**（`out/loader_gx9.bin`）、
**真显示影子块**（`out/ramdump/A1-liveview.BIN` 的 `0x05EB0000+0x50000`）和两个面板探针桩都铺进
unicorn，于是"关平面/开平面"走的是**相机自己的 builder 与 applier 指令**，不是我们的 Python 模型。
（这一套是从 `port/gx9/navv4/test_navv4_osdoff.py` 的 `OsdMachine` 搬过来的——那是 OSDOFF 契约
当初的测量机器；GXRM 解析这里修了头部偏移：`+4=ver`、`+8=count`。）

---

## 7. 未证 / 风险（别当成已验证）

| 项 | 状态 | 说明 |
|---|---|---|
| **真机**：菜单上真的没有 AF 框了 | **未证** | 离线能证明的只到"`+0x1CC`/`+0x20C` bit0 被真 applier 清零，且 UI 平面不动"。`+0x1CC bit0 在硬件上是否就是'该平面参与扫描'"仍沿用 osd-deep 报告 §5.4 的判断（**B+**，报告当时结论是"真机未验证"）。 |
| **真机**：AF 框到底是不是这块平面 | **B**（不是 A） | 报告 Q1 的裁决是"独立 OSD 平面"，但"网格像素就在这块缓冲里"只有 B 级证据。本版的做法（两块 OSD 平面一起关）是**超集**：即使 AF 框在平面 B，也一起没了。 |
| **真机**：从任务里驱动一次 builder/applier pass 安全 | **未证** | navv4 的 install/replay 是在 install 上下文做同一件事；把它挪到运行中的任务、且相机正在显示，是新的用法。风险与回退：`osdms` 记录状态码；失败只是"平面没切"，不写任何放弃路径；`OSDMENU=0` 可以整条关掉。 |
| **真机**：短按在编辑态确实回来 | **未证**（离线已证状态机） | N1/N2/N3/N5 证明载荷的状态机在编辑态、无交换、重复闩锁三种情况下都只用一个 tap；真机剩下的变量是相机自己的键字行为。 |
| **真机**：2 s 长按仍释放 | **未证**（离线已证） | Q1：`exit=hard` → notice → `released=1 restore=ok`，applier 回原字、平面回开、funnel 回原字。 |
| 中文包不翻译 `Look off` | **已知限制** | 语言包是 navv19 的，一个字节没改（`build` 里是硬检查）；未知 key 回落英文是既有契约。 |
| `AUTOBACK` 只认强度行 | **设计选择** | 别的行 SET 仍然就地确认。若以后要"所有百分比行"自动回，把判据换成"值文本含 %"即可，但会改动更多页面语义。 |
| OSD 平面关掉期间相机会不会"以为 OSD 关了"而不画别的东西 | **未证** | 我们只改 `v[8]/v[9]` 两个字，没有动 painter；若真机上出现"菜单里别的相机元素也消失"，这是预期（就是整块 OSD 被关）。 |

---

## 8. 与 navv36 的差异（一表看完）

| 文件 | 改了什么 |
|---|---|
| `navanav.c` | `nav_menu_close()` + `nav_edit_abandon()`（唯一出口）；MENU 分支的 tap 走它；看门狗的**停摆完成**与**OSD 过渡**两个服务；`away_kp_note()` 的重复闩锁门；`AUTOBACK` 请求位与 `nav_key()` 里的置位；`entry()` 的 `osd_off_install_menu()`；释放路径的 `st.osdmenu` 分支；`nav_look_off()`/`nav_sync_status()`；三个新 CFG 键；AWAY 日志里的 9 个新字段（全部 AWAY 门控） |
| `osd_off.c/.h` | `install()` 参数化成 `install_mode(menu, both)`；`osd_off_install_menu()` / `osd_off_menu_hide()` / `osd_off_menu_show()` / `osd_off_menu_state()` / `osd_off_menu_switches()`；`OSD_WHY_MENU=0x3B`；filter 在 `both` 时连带把 `v[9]` 置 0（`OSDOFF=1` 的字节不变） |
| `ui.c/.h` | `ui_look_off_set()/ui_look_off()`、`LOOK_OFF_TEXT "Look off"`、hints() 里的徽标与宽度扣减 |
| 新增文件 | `navv38_osd_harness.py`（真固件 OSD 机器）、`test_navv38_menu.py`（130 条缺陷套件） |
| 未改 | `lut_hook.c/.h`、`lut3d_lite.c/.h`、`lut_relay.S`、`page0_live.c`、`page9_live.c`、`pages_v11.c`、`i18n_pack_v8.c`、`gfx.c`、`assets.c` …（`check_navv38.py` B 段逐字节比对 navv36） |
