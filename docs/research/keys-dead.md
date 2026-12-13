# keys-dead —— 插卡后"按键全死、画面仍活"的根因排查（只读分析）

> 事故：2026-12-13 21:40，`private/strip/card-nodraw`（`STRIP=nudgel`），插卡开机 → 取景全屏负片（上一轮
> `style-write` 残留）→ **画面是活的、会动**，但 **MENU / 回放 / 快门半按 / Fn 全部无反应**；软关机无效，
> 拔电池恢复。
>
> 交付二进制本体 = `private/strip/src/out/strip.sealed.bin` = `card*/GX9LDR.BIN` =
> **302,376 B，sha256 `f02dcd9c…`**（四份逐字节相同，已核）。本文所有"模型测量"都在这份二进制上做。
>
> **纪律**：本文不上真机、不写卡；只跑 unicorn 只读探针 + 读代码/日志/历史报告。每条结论标 **已证(模型)** /
> **已证(文档/日志)** / **推断** / **未证**。

---

## 0. 结论先行（给 lead）

1. **不是我们 `nav_key()` 的短路把相机键任务饿死的。** 这个假设**可以证伪**，不是"一行改动"能修的东西：
   `nav_key()` 是我们载荷自己的 `static` 菜单键处理（`navanav.c:2897`），相机的键路径是
   `0x041B58A6`(扫描) → `0x041B4EE4`(发布)，相机**不会调进我们的函数**。模型对交付 BIN 的相机侧 store（6 个区段，见 §2）
   审计：**键代码页 `0x041Bxxxx` 0 次写、键记录页 `0x06219xxx` 0 次写、键字 `0x062191A8` 0 次写**
   ——开机、空闲 2 s、三击 Fn2 之后都一样（§2 表）。
2. **不是 strip 新建任务抢锁。** 交付卡与 navv54 对照**创建的任务完全相同**：2 个，
   `itskpri=120 / stksz=1024`（采样）与 `itskpri=125 / stksz=4096`（watchdog）。而 navv50 真机日志
   证明这两个任务在**按键正常**的那趟里都活着并且跑了几万拍
   （`awaykptask=235 awayktcb=4 awayktlive=1 awayktask=21600 awaykpri=120 wdruns=12211 wdpri=125
   keys=11 keyreads=2279 held_ms=136042`）；navv51 那趟同样（`keys=9 awayktask=2435 wdruns=1362`）。
3. **strip 在"键路径/任务/锁"上的新增，实测只有两样，都在按键之后**：一次 LUT section 写
   （两 kind，各 745 个 store）与**一次** `a:\NAVOSTR.LOG` 写（watchdog 任务里）。开机期 strip 新增 **0**
   个 store、**0** 个文件。
4. **最可能的根因（推断，未证）：不是 strip 的代码。** 21:40 那趟不是清洁状态：相机 RAM 还带着
   21:05 `style-write` 的反相风格表（软关机不清 RAM，见 `_todo.json` T394 原文）；而且那是
   "**插卡第一次开机**"，正撞上本项目已知未解的"首启不加载"（`CURRENT.md:51`）——
   **我们甚至无法证明那趟载荷跑过**。"画面活 + 按键全死 + 拔电池恢复"是**相机自身键/UI 任务卡死**的
   典型形态（FuchaZ 真机事故态："键字全 0、键扫描任务没启动"，
   `reports/web-sweep-github-2026-12-08.md:599`；我们自己的风险表 R6 也写着"退出未恢复 ⇒ 相机按键全死"，
   `reports/swallow-study-2026-12-09.md:440`）。
5. **真正可疑的"我们的新东西"不是 strip，是 navv54**：21:40 是 **navv54 家族第一次上机**
   （`port/gx9/navv54/README.md:9`："真机：本轮未跑"）。navv54 相对最后一版真机按键正常的 navv52，
   开机期唯一新增的**卡文件**是 `a:\NOVAFLG.DAT`（读 1 次 + 写 1 次，实测），位置在卡挂载回调里 ——
   与 navv46 根因同类（跨任务/挂载期 fs 非重入）。**这条没被排除，且比 strip 更值得先排除。**
6. **证据缺口**：21:40 那趟的 `NOVAHOLD.LOG` / `NAVOSTR.LOG` **没有取回**。卡上有能直接判案的字段
   （`guard= stale= refuse= gwhy= gsite= lstries= wdboot= wdruns= awaykptask= awayktask= awayktlive=
   keys= keymask= keyreads=`），没有它们就只能推断。**下次任何异常：先拔电池，再取卡读日志。**

---

## 1. 逐项 diff：strip 相对 navv50 到底新增了什么

### 1.1 代码级：strip 的基线是 **navv54**，不是 navv50

`private/strip/README.md:25` 写明基线 `port/gx9/navv54` 逐字节复制；本仓库核对：

| 文件 | 与 navv54 的关系 |
|---|---|
| `private/strip/src/*.c|*.h|*.S|*.inc` | **只有 `navanav.c` 不同**（+328 行）；`strip.c/strip.h/cjk16.inc/font5x7.inc` 为新增；其余 17 个源文件逐字节相同（我用 `cmp` 逐个核过） |
| `navanav.c` 的 diff | navv54→strip 共 **24 个 hunk / 535 行 diff**（忽略 CRLF），下面全部列出 |

而 **navv54 相对 navv50（真机按键正常）本身还有 navv51/52/53/54 的演进**；navv51/52 在真机跑过且按键正常
（§1.4），**navv53/54 从未上机**。

> 顺带纠正一个前提：任务里说"strip 版（navv58 之后、含 STRIP）"，但**strip 的基线是 navv54**，不是 navv58
> （`private/strip/README.md:25`；本仓库也无 `port/gx9/navv58/` 源码目录，`out/GX9LDR_NAVV58.BIN` 是另一条
> 构建）。所以 "strip 相对 navv5x 新增了什么" 的正确答案是 **navv54→strip 的那 7 处**（§1.2），
> 而不是 navv58→strip。

### 1.2 navv54 → strip 的 7 处改动（`navanav.c`，行号为 strip 版）

| # | 位置 | 改了什么 | 碰键/任务/锁？ |
|---|---|---|---|
| 1 | `navanav.c:764` `nav_bid()` | 只读访问器，给 beacon 带 `bid=` | 否 |
| 2 | `navanav.c:1150` `st.stripmen` | 新计数（RAM） | 否 |
| 3 | `navanav.c:1271-1274` `cfg.strip/stripmode` | CFG 两个键 | 否 |
| 4 | `navanav.c:1797-1824` `nav_strip_rec / strip_epoch / nav_strip_swaps / nav_strip_owned` | 1 个 `static u32` 计数 + 4 个只读判定 | 否（见 §3.4/§3.5） |
| 5 | `navanav.c:2780, 3425-3428` `strip_blocks_fn2()` | `cfg.strip && cfg.away`，配置层关旧菜单 | 只关**我们自己的**菜单 |
| 6 | `navanav.c:2798` `nav_menu_open(u32 for_exit)` + `nav_key()` 顶部短路 `navanav.c:2914` | 拒绝旧菜单入口 / 任何键都不驱动旧菜单 | 只影响**我们自己的**页面（§3.3） |
| 7 | `navanav.c:3780` `strip_task_tick(...)`；`navanav.c:3865` `if (!cfg.exitwatch && !strip_on()) return;`；`navanav.c:4127` `strip_epoch++`；`navanav.c:6887` 之后 strip 线；`navanav.c:6878` 强制 `OSDOFF=OSDMENU=AWAYDOT=0` | 每 10 ms 一次 strip tick；**EXITWATCH=0 时也建 watchdog 任务**；每交换 +1；开机强制不装 OSD/DOT | **这是唯一碰"任务/IO"的两处** |

**关键**：本卡（`card-nodraw/NOVAHOLD.CFG`）里 `EXITWATCH` 未写 ⇒ 默认 1 ⇒ `navanav.c:3865` 的那半句
**不生效**；`MUTEKEY=0` / `UIHOOK=0` ⇒ 键发布口、键任务 BL、相机 UI recv **一个站点都不装**。

### 1.3 navv54 → strip 新增的"运行期动作"（模型实测，见 §2）

- **开机期**：strip 新增 **0 个相机内存 store、0 个文件**（与 navv54 对照逐项相同）。
- **空闲（不按键）**：strip 新增 **0 个 store**（`strip_task_tick` 在无键、无 toast 时只碰自己的 RAM）。
- **一次 Fn2 三击之后**：新增 **LUT section 写**（2 个 kind）与 **1 次 `a:\NAVOSTR.LOG` 写**（都在
  watchdog 任务里）。这是本功能唯一的运行期 I/O。

### 1.4 真机基线（谁真的在相机上跑过、按键是否正常）

| 版本 | 真机 | 按键 | 证据 |
|---|---|---|---|
| navv50 | 15:30，连续 136 s（`held_ms=136042`） | **正常**，`keys=11`；采样任务 `awayktask=21600`、watchdog `wdruns=12211` 都在跑 | `out/hwlog-2026-12-13-navv50-film.log` |
| navv51 | 16:54 | **正常**，`keys=9`；**两个任务都活着**：`awaykptask=235 awayktask=2435 awayktlive=1 wdruns=1362 keyreads=242` | `out/hwlog-2026-12-13-navv51-osdoff-NOVAHOLD.log` |
| navv52 | 18:00 | **正常**（SET 崩屏是另一问题，`setpage=0` 说明我们的 SET 分支没跑到） | `out/hwlog-2026-12-13-navv52-film.log` |
| navv53 / navv54 | **从未上机**（两版 README 都写"真机未跑"） | — | `port/gx9/navv53/README.md:125`、`port/gx9/navv54/README.md:9` |
| strip 卡（21:40） | 是 | **全死** | 无日志（未取回） |

---

## 2. 模型测量（只读探针，交付二进制 `f02dcd9c…`）

复现：`python private/keys-dead/probe_keypath.py`、`python private/keys-dead/probe_boot_delta.py`
（unicorn；每个数字都来自探针自己的 `UC_HOOK_MEM_WRITE`，不采信载荷自报的计数）。

审计覆盖 6 个**相机侧**区段：`0x00000000–0x00100000`、`0x03E00000–0x06220000`（含键代码页、键记录页、
内核任务表、全部补丁站点）、`0x07380000–0x073C0000`（LUT 段）、`0x07D00000–0x08000000`、
`0x09A00000–0x0A200000`（帧缓冲）、`0x10000000–0x10001000`。**不覆盖载荷自己的映像**——那里写的是
我们自己的 `.bss`/任务栈，不是相机（且给它加 ranged hook 会让这套 unicorn 把自身 .bss 写误报成
`UC_ERR_WRITE_UNMAPPED`，已在本轮 bisect 过；脚本注释里写了这一点）。

### 2.1 开机（entry）——四版逐项相同

| 版本 | acre_tsk | 补丁站点写入 | 键代码页 / 键记录页 store | 相机侧 store 总数 |
|---|---|---|---|---|
| navv50（真机按键 OK） | 2 个：120/1024、125/4096 | `0x0480A442`×1、`0x0403F31E`×1、`0x0403F7B6`×1 | **0 / 0** | program 64、postboot1 4、low 32、LUT 两槽各 1490 |
| navv52（真机按键 OK） | 同上 | 同上 | **0 / 0** | 同上 |
| navv54（从未上机） | 同上 | 同上 | **0 / 0** | 同上 |
| **strip 降级卡** | 同上 | 同上 | **0 / 0** | 同上 |

⇒ 开机时 **没有任何一版**写过键发布口 `0x041B4EE4`、键任务 BL `0x041B5C2C`、键扫描调用点
`0x041B5C12`、相机 UI recv `0x03F6D5B4`；**strip 卡开机与 navv50/52 在相机内存上完全同形**。

> 口径说明：这一节是**代码级**对比 —— 四个版本都灌同一份 CFG/同一张卡文件（`OSDMENU=0` 等），
> 不是各自历史卡。模型里 `acre_tsk` 的 id 是 harness 固定返回值（真实机上是 235/236），
> **只有优先级 120/125 与栈大小 1024/4096 是有意义的字段**。

### 2.2 开机卡 I/O（逐版差异只有一处）

| 版本 | `NOVABOOT.DAT` | `NOVAFLG.DAT`（navv54 新增） | `NOVAHOLD.LOG` | `NOVALU*` |
|---|---|---|---|---|
| navv50 / navv52 | 写 1 | **无** | 写 2 | 读（12 张预载） |
| **navv54 / strip 卡** | 写 1 | **读 1 + 写 1** | 写 2 | 读（12 张预载） |

⇒ **strip 没有新增任何开机 I/O；navv54 新增了 `a:\NOVAFLG.DAT` 的一次读 + 一次写**，位置在
`nav_flg_boot()`（调用点 `navanav.c:6887`），即**卡挂载回调里**、`log_path_select()` 之后。

### 2.3 空闲 2 s（不按键）

| 卡 | 相机侧 store |
|---|---|
| navv54 对照（无 STRIP 键） | **0** |
| **`STRIP=nudgel`** | **0** |
| `STRIP=1`（绘制卡） | 0（toast 未出现） |

⇒ strip 的 10 ms tick 在无键时 **一个相机字节都不写**（与 README §3 的 H 组一致）。

### 2.4 三击 Fn2 之后（一次手势）

| 卡 | 相机侧 store | 文件 I/O |
|---|---|---|
| navv54 对照 | 0 | 0（旧菜单路径没被走到） |
| **`STRIP=nudgel`** | **LUT section 两 kind 各 745 store** | **`a:\NAVOSTR.LOG`：open 1 / write 1 / close 1** |
| `STRIP=1` | framebuffer 87,510 store（toast）+ LUT 0 | `a:\NAVOSTR.LOG` 1 次（随后 1 s 内 1,050,120 个 FB store = 重画） |

日志/计数也吻合：`strip=1 stripmode=2 stripwd=7 stripfn2=6 striptri=2 stripnext=2 stripapply=2
stripafail=0 stripbcn=2 stripbcnw=2`。

### 2.5 交换回调：降级卡与 navv54 **同形**

- 直接调 `hook_swap(surface, idxp)` 20 次：**两版 return 全为 0**（= 放行这次交换，相机自己 swap）。
- 40 次真实 wrapper：`strip_epoch` 两版都 **+40**（一次交换 +1，无重复/递归）。

---

## 3. 逐条回答任务里的怀疑清单

### 3.1 "strip 有没有 `acre_tsk` 建新任务？优先级/栈？"
**没有新任务。已证(模型)**：交付卡与 navv54 对照都恰好 2 次 `acre_tsk`，参数逐字段相同
（`prio=120 stksz=1024` / `prio=125 stksz=4096`）。navv50 也是这两个任务；navv51 真机日志
`awaykptask=235 … awayktask=2435 wdruns=1362` 证明它们当时在跑而按键正常。
（唯一"多建任务"的分支是 `navanav.c:3865`："EXITWATCH=0 且 strip on 时仍建 watchdog" —— 本卡没写
EXITWATCH，默认 1，**这半句不生效**。）

### 3.2 "新任务会不会抢按键任务持有的锁（`lock(0x19)` / 文件流 / 互斥）？"
**开机期不会：strip 新增 0 个文件、0 个 store（§2.1/2.2）。** 运行期 strip **唯一**新增的跨任务资源是
`a:\NAVOSTR.LOG` 的一次写（`strip.c:192 bcn_write()`，由 `strip_task_tick()` 调用、在 watchdog 任务里）。
这与 navv46 的根因同类（`plat_gx9.c` 的**同一个无锁静态文件流** `g_stream`、fs 层非重入；navv45 是
"任务在 entry 的 log 写里 fopen ⇒ loader3 reset"）。**但它只发生在按键之后**，不能解释"插卡开机就全死"。
`lock 0x19` 只在挂载/loader 期被持有，本卡开机期没有新增任何卡访问 ⇒ 未新增该风险。
**结论：推断"不是它"，但它是唯一值得顺手关掉的运行期新 I/O（§5 候选 2）。**

### 3.3 "`nav_key()` 的短路会不会提前 return，让相机拿不到它需要的东西？"
**不会。已证**，四条独立理由：
1. `nav_key()` 是**我们载荷自己的 `static` 函数**（`navanav.c:2897`），相机固件不可能调用它；相机键路径是
   固件里的 `0x041B58A6`（扫描）/ `0x041B4EE4`（发布）/ `0x041B5BF4`（任务包装）。
2. 短路体 `if (cfg.strip) { st.keyev++; st.stripmen++; return 0u; }`（`navanav.c:2914`）返回的 0 只表示
   "不释放旧菜单"，唯一消费它的是我们自己的 `hook_swap`（`if (nav_key(press)) …`）。
3. 更彻底：strip 卡上 `hook_swap` 的 tap 分支**在运行时门之前**就先被 `strip_blocks_fn2()` 挡下
   （`navanav.c:3425-3428`，tap 处 `navanav.c:4215` 起），`nav_key()` 在真机上**根本到不了**。
4. 模型 store 审计：整趟（开机 + 2 s 空闲 + 两次三击）**对键代码页/键记录页/键字 0 次写**。

### 3.4 "`strip_epoch++` 放在 hook_swap 顶部无条件执行，会不会双调/递归？"
**不会。已证(模型)**：`hook_swap` 只在交换入口被 stub 调一次；40 次 wrapper ⇒ +40。
它是 `static u32`（`navanav.c:1813`），无指针、无 `volatile` 需求、无递归。多核并发时最坏丢 1 次计数，
而该值只用于"宽松方向的 frontflip 判定"（宁可少报，`nav_strip_swaps()` 只被 takeover 自检读）。
**对键子系统零影响。**

### 3.5 "`nav_strip_owned()` 读了哪些全局？会不会读到未初始化的指针？"
**不会。已证**：它只读 4 个 `.bss` 里的 u32 标志（`st.composed / st.away_menu / st.exiting /
st.released`，`navanav.c:1824-1829`），**没有任何指针**。而且降级卡上它**不可达**：
`strip_paint_now()` 在 `g.mode == STRIP_MODE_NUDGE` 时直接返回（`strip.c:675`），
`strip_yield_check()` 在 `pv_on==0` 时直接返回（`strip.c:627`，nudgel 永不建立基线）。

### 3.6 "钩子装在哪？会不会返回'已处理'让发布口不再发布？"
**我们没装在键路径上。已证(模型)**：开机只写 3 个站点 —— 交换漏斗 `0x0480A442`（`sites.h:43`）、
LUT apply A/B `0x0403F31E` / `0x0403F7B6`（`navanav.c:1555-1556`）。键发布口 `0x041B4EE4`、
键任务 BL `0x041B5C2C`、相机 UI recv `0x03F6D5B4` 只有 `MUTEKEY=1/2`、`UIHOOK=1` 时才装，
本卡两个键都是 0（`card-nodraw/NOVAHOLD.CFG`），模型 store 也证明没写。
另外降级卡上交换钩子**从不 suppress**：`hook_swap` 返回 0，模型 20/20 都是 0；`nova_suppress()` 只在
"我们占屏"的合成分支里，而该分支被 `strip_on()/strip_blocks_fn2()` 挡死（`navanav.c:4228`）。

### 3.7 "会不会把键字清成 0 / 某些位一直不清（MUTEKEY 变体）？"
**不会。已证(模型)**：`0x062191A8` 全程 **0 次写**；键记录页 `0x06219000..0x0621A000` **0 次写**。
我们只读它：每交换 1 次（`hook_swap`）+ 每 10 ms tick 1 次（`nova_wd_tick`，与 navv50/51/52 相同）。
`MUTEKEY=0` ⇒ `mute_key.c/mute_key2.c` 不被调用；navv19 那个"清 `record+0x00`"的教训在这张卡上不存在。

---

## 4. 根因：三层（已证 / 推断 / 未证）

### 4.1 已证（模型 + 文档/日志）
1. 交付卡对相机键子系统 **0 次写**（键代码页、键记录页、键字、三个键站点），开机/空闲/手势后均然。
2. 交付卡与 navv54 对照 **任务完全同形**（2 个，120/1024、125/4096）；这两个任务在 navv50/51 真机
   按键正常的飞行里就在跑。
3. 交付卡开机在相机内存上 **与 navv50/52 同形**（3 个补丁站点、LUT 段、同样数量的任务、同样的键读）。
4. strip 的运行期新增只有两样，且都在**按键之后**：LUT section 写、1 次 beacon 文件写。
5. 21:40 的相机 RAM **不是清洁状态**：`style-write` v2 在 21:05 把 21 张照片风格表整块写成反相
   （`private/style-write/README.md:69-79,116-131`），而"软关机不清 RAM"（`_todo.json` T394 原文）。
   21:40 用户看到的"负片取景"就是这堆残留。
6. 21:05（**早于 strip 卡**）用户已经报过"拍照没有咔哒声、半按快门没有反馈"
   （`private/style-write/README.md:302`）—— 同一个"键/UI 反馈"子系统在 strip 上场前就有异常。
7. 21:40 是 navv54 家族**第一次上机**（`port/gx9/navv54/README.md:9`）；相对最后一版真机按键正常的
   navv52，navv54 唯一新增的开机卡动作是 `a:\NOVAFLG.DAT` 的读 1 + 写 1（另有两处只是往既有日志/beacon 多写几个字节）。

### 4.2 推断（最可能，未证）
> **"按键全死 + 画面活 + 只能拔电池" 是相机自身键/UI 任务侧的卡死，不是我们对键的写。**
> 21:40 那趟在相机 RAM 里带着上一轮实验的破坏性残留（21 张反向风格表），这使"清洁状态"这个前提不成立；
> 而我们的交付二进制在结构上无法写键子系统（§4.1-1）。

支撑这条推断的**外部同类证据**（别人的真机）：
- FuchaZ 记录的事故态：**`0x062191A8` 全 0、键扫描任务没启动、三键失效**
  （`reports/web-sweep-github-2026-12-08.md:599`）——与我们"画面活、按键全死"同形。
- 他文档里的因果链："**拒绝 + 键全死 + 拔电池**"（`reports/read-fuchaz-full-2026-12-13.md:390,425,614`）
  —— 说明这类形态在别的载荷/固件组合上也出现过，且恢复手段就是拔电池。
- 我们自己的风险表 R6（`reports/swallow-study-2026-12-09.md:440`）："退出未恢复 / 载荷 fault ⇒
  相机按键全死"，缓解手段同样是断电。

### 4.3 未证（必须靠下一张卡回答）
1. **21:40 的键字到底有没有变化** —— 键扫描/发布是否还活着（§5 探针就是为这个问题设计的）。
2. **是不是相机侧卡死**：需要"拔电池后清洁 RAM + 同一张卡再开一次"的对照（§5 协议第 3 步）。
3. **`a:\NOVAFLG.DAT` 那次开机写有没有参与**（navv54 新增；navv46 同类缺陷）。
4. **`style-write` 的 21 块反相有没有副作用**（它自己 §10 说"与我们的写操作无关"，但那只证明
   "地址不重叠"，没有证明"相机读到反相表不会卡"）。
5. **为什么软关机无效而拔电池有效**：最自洽的解释是"坏状态在 RAM 里"（补丁/数据/任务状态），
   而拔电池会重载 program 段。**这条本身就把嫌疑指向"RAM 残留"，而不是"卡上代码每次开机都做的事"**
   —— 因为后者拔电池重开后还会再发生一次（除非它只在"首次插卡开机"那趟发生）。

> 注意最后这条的推论：如果 21:40 之后**拔电池、同一张卡再开**按键就正常，那么**根因必然在
> RAM 残留/一次性状态**，strip 的代码每趟都会执行同样的动作，不可能"只坏一次"。

### 4.4 最大的混淆项：21:40 那趟，我们的载荷**可能根本没跑起来**

这是"负片"之外第二个必须写清的坑：

- 21:40 是"**插卡开机**"（`_todo.json` T394 原文："插卡第一次开机 取景全屏负片"）。
- 本项目有一个**已知未解 bug**：**"插卡后第一次开机不加载（开两次可用；根因未定）"**
  （`CURRENT.md:51`，另见 `CURRENT.md:65,128,136`、`HANDOFF.md:224`）。最可能机制是**卡首启读
  `a:\GX9LDR.BIN` 偶发短读/坏块 ⇒ `GX9S` 自检静默返回**（`CURRENT.md:136`）。
- 如果那趟正是"首启不加载"，那么 21:40 上**我们的代码一行都没执行**：取景的负片由 21:05 的
  `style-write` 残留解释（它写的是相机自己的 21 张风格表），"按键全死"只能是**相机自己**的问题。
- 反过来说：**没有 `NOVAHOLD.LOG`，我们连"载荷这次有没有跑"都无法证明**（日志里的 `when=boot`/
  `lstries=` 就是为这个问题加的证据）。这使"strip 导致按键全死"在证据上更站不住，而不是更站得住。

⇒ 下一次上机的第一步不是测 strip，而是**先确认载荷这趟到底跑没跑**（取卡看日志有没有本趟
`when=final`、`lstries=` 是否增长；见 §5.1 的判定树）。

---

## 5. 判别实验（零风险，只读探针）+ 三个修复候选

### 5.1 只读探针设计：`KEYLOG=1`（只观察、不修改键）

目的：回答"插卡后键字还在变吗"，从而判断卡在**发布口之后**（相机消费者）还是**扫描/发布之前**。

实现（下一次构建，本轮不烧卡）：
- 新 CFG 键 `KEYLOG`（默认 **0**，本实验卡写 1）。只在**任务上下文**动作，**不装新钩子**：
  复用 `nova_wd_tick()` 已经做的那 1 次键字读（`navanav.c:3712`），与上一次采样比较：
  ```c
  if (cfg.keylog && kw != st.klog_last) {
      st.klog_last = kw; st.klog_n++;
      bcn_raise_key(kw, now);        /* 只写 RAM 的一行，10 ms 后由本任务 p_file_write 落卡 */
  }
  ```
  落卡文件：`a:\NAVOKEY.LOG`，一行
  `KEY t=<ms> kw=0x........ n=<change#> bid=<id>`；每 100 tick 再写一行 `KEYHB t=… n=…`（心跳，
  证明"我们的任务活着"；每 1000 tick 一行，约 10 s，减少写卡）。
- **只读性**：整条路径 0 个相机内存 store（模型用同样的 store 审计可以复核）；
  唯一 I/O 是卡上的 `NAVOKEY.LOG`。
- 卡上其它键与分析无关，全部保持"最小接触"：`AWAY=1 HOOK=1 LUTHOOK=1 LUTPRE=1 OSDMENU=0 OSDOFF=0
  OSDHEAL=0 OSDV9AUTO=0 MUTEKEY=0 UIHOOK=0 KEYADDR=0x062191A8 KEYPOLL=5 EXITWATCH=1`，
  **不写 `STRIP`**（先不引入 strip）。

判定树（读 `NAVOKEY.LOG`）：

| 观测 | 含义 | 指向 |
|---|---|---|
| 按键时 `kw` 行持续出现（`n` 增长） | 键扫描 + 发布口**活着** | 卡在**发布口之后**（相机自己的 UI/键消费者），**不是我们的钩子/键字** |
| `kw` 恒 0、但 `KEYHB` 心跳继续 | 我们的任务活着，**键字根本没被相机更新** | 相机**键扫描任务没启动/死了**（FuchaZ 形态），是启动期问题 |
| `KEYHB` 也停、日志半截、无 `when=final` | **我们的任务死了** | 是**我们**的问题，看最后一行 `t=/bid=` |
| 日志里 `refuse=2 / guard=2 / gsite=` | 开机守卫拒绝（残留不是我们的字） | 残留/别人的补丁 —— 与按键无关但能解释"为何这趟什么都没装" |

实验协议（真机，约 5 分钟）：
1. **拔电池 ≥ 2 分钟**（清 RAM 残留：21:05 的反相风格表就是残留）。
2. **不插卡开机** → 逐个键试（MENU/回放/半按/Fn/DISP/SET）→ 记基线（全部正常才继续）。
3. 关机（软关机即可）→ 插**探针卡** → 开机 → 逐个键 → 关机 → **先取卡读 `NAVOKEY.LOG` +
   `NOVAHOLD.LOG`**（这次务必取回）。
4. 若第 3 步键正常 → **不拔电池**、只断电换卡为 `STRIP=nudgel` 卡 → 同样按键 → 取日志。
   同一 RAM 状态下若这一步复现，才说明是 strip；若不复现，说明是 RAM 残留/一次性状态。
5. 只有第 4 步复现，才按候选 2 → 3 二分（先关 beacon，再关 navv54 的开机标记写）。

> 如果不想先出新构建：**现有日志字段已经能回答一部分**。下次异常请先取卡，看
> `when=final` 有没有到、`wdboot=/wdruns=`（任务体进没进）、`awayktask=/awayktlive=`（采样任务活没活）、
> `keys=/keymask=/keyreads=/awaykw=`（键字看不看得见）、`guard=/stale=/refuse=/gwhy=/gsite=`
> （开机守卫有没有拒绝）、`lstries=/lopen=/lread=/lret=`（loader 到底进没进）。

### 5.2 修复候选（按风险从低到高）

**候选 1 —— 卡配置，零代码：交付"已知良好形状 + 完全不碰键"**
```
AWAY=1  HOOK=1  LUTHOOK=1  LUTARM=1  LUTPRE=1  LUTSTR=4  LUTSEL=4
KEYADDR=0            # 唯一官方"不读键"开关（navanav.c:6215 默认值；键读全部在 if(cfg.keyaddr) 后，
                     #  如 navanav.c:3712 的 tick 读、以及 hook_swap 里的每交换读）
HOLD=1800000 HOLDMAX=1800000   # 常驻直通，不靠按键退出
KEYPOLL=0            # 不建采样任务
EXITWATCH=0          # 不建 watchdog 任务
MUTEKEY=0 UIHOOK=0 OSDMENU=0 OSDOFF=0 OSDHEAL=0 OSDV9AUTO=0
```
- 风险：**最低**（只在卡上；结构上不读键、不建任务；补丁只剩漏斗 + 两个 LUT 站点，与 navv50/52 相同）。
- 代价：没有 Fn2 手势；换 look = 换 `NOVALUT.BIN` + 重启（用户已接受这条退路）。
- 判据：**这版再死 ⇒ 不是我们的代码**（我们连键字都不读、一个任务都不建）；活着 ⇒ 逐项加回
  （先加 `KEYADDR/KEYPOLL`，再加 strip）。

**候选 2 —— 一处代码 + 默认关：strip 运行期不再碰文件流**
- `strip.c:192 bcn_write()` 加门：`g.bcn_on`（`strip_arm()` 从新 CFG `STRIPBCN` 取，**默认 0**）。
  效果：唯一新增的"任务里 p_file_write"消失；LUT section 写保留，诊断靠 `NOVAHOLD.LOG` 的
  `stripnudge=/stripapply=/stripbcn=`（不再有 `NAVOSTR.LOG`）。
- 风险：低（删除一条 I/O 路径；不动键、不动任务参数）。
- 定位：如果未来"按了一下 Fn2 之后才全死"复现，这就是第一嫌疑。

**候选 3 —— 中风险，只用于定位，不建议随功能交付：把 navv54 的开机标记写做成开关**
- 新 CFG `BID`（默认 1 保持现状）：`BID=0` 时跳过 `nav_flg_boot()`（`navanav.c:6887`）与
  `boot_beacon_write()`，让下一趟的**开机 I/O 与 navv52 完全一致**（只剩 `NOVABOOT.DAT` + 日志）。
- 风险：中（动的是共享日志代码；只是跳过，不改格式；会丢 `bid=` 诊断）。
- 理由：21:40 是 navv54 家族首次上机，而它是相对 navv52 **唯一新增的开机卡文件访问**，同类缺陷
  （挂载回调里的 fs 访问）在 navv45/navv46 上真机炸过。**如果 `BID=0` 后按键恢复，根因类就是它，
  与 strip 无关。**

---

## 6. 证据缺口 / 我没能证的东西

1. **21:40 的 `NOVAHOLD.LOG` / `NAVOSTR.LOG` 没取回** —— 这是唯一能一眼定案的证据。本文只能推断。
2. **相机固件里"谁在按键后阻塞"没有实测**：我们只知道键字/发布口地址（`reports/key-input-gx9.md:4,15-17`），
   不知道 21:40 时 `0x062191A8` 是否还在变。§5 探针就是为它设计的。
3. **模型 ≠ 真机**：所有"0 次写"都是 unicorn 上的测量；它证明的是**代码路径**，不是"这台相机上
   一定没发生"。真机上唯一的新变量（时序、缓存、卡速、挂载期）模型不覆盖。
4. **`style-write` 21 块反相对相机 UI 是否有副作用**：只有"地址不重叠"的论据
   （`private/style-write/README.md:130-131`），没有"相机不受影响"的论据。
5. **strip 的 12.5 Hz 绘制路径（`STRIP=1`）** 不在本文范围：那条已知会让屏幕卡死，本文只处理
   `STRIP=nudgel` 的"按键全死"。绘制卡的卡死机理仍未证（README §12 的口径，我不改）。

---

## 7. 复现本文所有数字

```sh
cd <workspace>/nova-gx9
python private/keys-dead/probe_keypath.py    # 交付卡 vs navv54 vs 绘制卡：相机侧 store 审计
python private/keys-dead/probe_boot_delta.py # navv50/52/54/strip 四版开机对比（任务/补丁/文件）
```

产物：`probe_keypath.json`、`probe_boot_delta.json`（本目录），以及两个脚本本身。
两个脚本都**只跑 unicorn**，不碰相机、不写卡；探针的 hook 是"只记录不修改"的 `UC_HOOK_MEM_WRITE`。

---

## 附录 A：本文引用的关键地址

| 地址 | 是什么 | 出处 |
|---|---|---|
| `0x062191A8` | 相机键字（键扫描结构首字） | `navanav.c:785`、`reports/key-input-gx9.md:4` |
| `0x041B58A6` | 键扫描函数 | `reports/key-input-gx9.md:15` |
| `0x041B5C12` | 键扫描唯一调用点 | 同上 |
| `0x041B5BF4` | 键扫描任务包装（调度器 `0x03F793C6` 周期调用） | `reports/key-input-gx9.md:17` |
| `0x041B4EE4` | 键记录发布口（MUTEKEY=1 站点） | `navanav.c:1553` |
| `0x041B5C2C` | 键任务 BL（MUTEKEY=2 站点） | `navanav.c:1554` |
| `0x03F6D5B4` | 相机 UI 任务 recv（UIHOOK=1 站点） | `navanav.c:1557` |
| `0x0480A442` | 交换漏斗（每趟必装） | `sites.h:43` |
| `0x0403F31E` / `0x0403F7B6` | LUT apply A/B（LUTHOOK=1） | `navanav.c:1555-1556` |
| `0x03E9F098` | 104 B 跳板槽 | `sites.h:87` |
| `0x0738D028+0x14E4` / `0x0739D888+0x14E4` | 两个 LUT section（我们唯一写的"相机数据"） | `lut_hook.h:59-61` |
| `0x00B2F000` | navv49 RAM 熔断记录（32 B） | `fuse.h` |
| `0x03FC2820` | `acre_tsk`（内核任务创建） | `navv43_harness.py:48` |
