# 为什么 `GX9卡-LUT直通`（navv28 `AWAY=1`）在真机上"一个日志都没有"

> 2026-12-12 · agent `away-install-bug` · **只读分析 + 仿真，没有改一行载荷代码**
> 证据分级沿用项目口径：**A** = 逐字节/逐指令复算或脚本可复现；**B** = 由 A 直接推出（含"同一台机的真机先例"）；
> **C / 未证** = 没有独立验证，只能给判据。
>
> **本文最重要的一句话（先看）**：`NOVAHOLD.LOG` 是 `entry()` **最后一行**才写的；而 `entry()` 里
> **所有拒绝路径（SAFE / IDGATE / 取不到显示记录 / install 失败 / probe-only）都会写日志**。
> 所以"**连一个字节都没有**"**不是"被拒绝"**，它只剩三种可能：**载荷自检没通过（静默返回）**、
> **装机中途死了**、**日志写盘失败**。这三种的现场表现几乎一样，本文给出用一次上机把它们分开的判据。

---

## 0. 一页纸

| 问题 | 回答 | 级 |
|---|---|---|
| **最可能的根因是什么？** | **装机阶段在真机上死掉了**（项目自己的急救判据就是这句），最可能的落点是**本卡第一次在真机上走到的 LUT 安装段**（`lut3d_init()` → `lut3d_hook_install()` → navv28 新增的 `lut3d_menu_apply(1,1)` 自动武装）。**不是** IDGATE/SAFE 拒绝。 | **B** |
| **为什么不是"被拒绝"？** | ① 代码里每条拒绝都 `log_entry()`；② 仿真把固件版本字改成 `0x0152` 逼 IDGATE 拒绝，得到 **1542 B 日志**：`refuse=idgate verdict=REFUSE why=0x00000033`。**拒绝一定有日志。** | **A** |
| **"零日志"能说明什么？** | 只说明：**载荷没有走到 `entry()` 末尾那次写盘**。可能 = 没跑 / 跑一半死了 / 写盘失败。**不能**区分"没装上"和"装上了但屏幕上看不出"。 | **A** |
| **"屏幕是相机取景、没有菜单"说明什么？** | **几乎什么都不说明**。`AWAY=1` 的设计就是"钩子装着、不占屏、菜单只在点一下 Fn2 时出来"（`怎么做.txt` 自己写的）。**正常工作**的 AWAY 卡屏幕**也**是相机取景、**也**没有菜单。 | **A** |
| **"画面没有反相"说明什么？** | 弱证据。它只有在"取景链真的每帧调用 LUT apply 站点"成立时才是判据，而这一条**正是 navv28 这张卡要做实验去证的东西**（navv28 报告 §7 未证第 1 条）。 | **B** |
| **CFG 有 navv28 不认识的键 / 超 512 截断吗？** | **没有**。509 B ≤ 511 B 不截断；**39 行 39 个键全部识别、全部在范围内、无未知键、无重复键**（`out/away-install-analysis/audit_cfg.py`）。 | **A** |
| **是"上一次补丁还在 RAM 里"导致 IDGATE 拒绝吗？** | **不是**。① 拒绝会写日志（见上）；② navv26 与 navv28 的 `hook_swap` **同地址 `0x00A13B34`**，两版写进 funnel 的补丁字**完全相同 `0x9E29F694`**，上一轮残留会被 idgate **当成"自己的字"接受**，根本不会拒绝。 | **A** |
| **仿真里这条路通不通？** | **通**。用真卡那 509 B CFG + 真 268616 B BIN 跑：走到 `log_entry`，写 **1530 B** 日志，`verdict=HOOKED away=1 awaystate=pass awaylut=1 awaylutw=0`，无 fault。navv28 自带 AWAY 套件 **131 条断言 0 失败**。 | **A（仅离线）** |
| **那为什么真机上一个字节都没有？** | 仿真证明的是"字节和逻辑没问题"，**不能**证明"真机会过"。真机独有的三件事仿真全放过了：① 卡上那份文件到底是不是这 268 616 B；② 固件 RAM 里的真实跳转/缓存/时序；③ 卡到底能不能写。 | — |
| **要不要给 navv28 打补丁？** | **要，但先打"观测补丁"（`INSTLOG=1` 阶段信标），不要盲改功能代码。** 现在这个版本把"第一次写日志"放在整条安装链的最后，导致这次飞行**什么信息都没留下**——这是设计缺陷，先修它。 | **B** |
| **用户下次上机能自己确认什么？** | **点一下 Fn2**：进我们的菜单 ⇒ 载荷**装上了**（死在 install 之后 / 或只是日志没写成）；**完全没反应** ⇒ 关在 install 之前（或根本没跑）。配合"卡上文件重核 sha256"，一次上机就能把三种可能砍到一种。 | **B** |

---

## 1. 现场与已知事实

### 1.1 时间线（据任务描述 + 卡上文件时间）

| 时间 | 事件 | 证据 |
|---|---|---|
| 12-11 某时 | 同一台机上"**LUTHOOK=1 + MUTEKEY + P9REAL 三开**"的卡 → **install 阶段崩、无日志**；改"只开 REAL=1"后一次通过 | `reports/hw-verified-2026-12-11.md` §四.2（真机观察，B 级记录） |
| 12-12 04:34 | `GX9卡-总卡`（navv26，266 844 B）出包 | 文件 mtime |
| 12-12 08:33 | **总卡上机正常**：菜单出来、写设置成功、日志 2153 B，`verdict=HOOKED-THEN-RELEASED rel=0` | `GX9卡-总卡/NOVAHOLD.LOG` 与 `out/hwlog-2026-12-12-navv26-totalcard.log` |
| 12-12 08:33 之后 | 用户正常释放并**关机**（软关机，RAM 不清） | 日志 `rel=0 restore ok` |
| 12-12 10:08 | `GX9卡-LUT直通`（navv28，268 616 B，`AWAY=1 LUTHOOK=1 LUTSTR=4 REAL=0`）出包 | 文件 mtime |
| 12-12 上午 | 插该卡开机：**屏幕是相机取景（正常，不反相）、没有我们的菜单、SD 卡根目录没有 `NOVAHOLD.LOG`（0 字节）** | 任务描述 |

### 1.2 卡包本身是好的（A：逐文件核对）

| 文件 | 值 | 结论 |
|---|---|---|
| `GX9LDR.BIN` | 268 616 B，sha256 `3d3e56aa1430ae4e…63f67`，`== port/gx9/navv28/out/navv28.sealed.bin` | 与发布产物**逐字节相同** |
| 封尾 | `GX9S` trailer：fmt=1 abi=1 fw=`0x0151` len=268 576 crc=`0x0EA9ECF4`（实算 MATCH）flags=1 pad=0 → `kit/payload_seal.py verify` **PASS rc=0** | 自检**应当**通过 |
| `NOVAHOLD.CFG` | 509 B，40 行（1 注释 + 39 键），末行 `AWAY=1`，LF 行尾 | 见 §6 |
| `NOVALUT.BIN` | 2948 B，sha256 `6cbcb8ad…9408` = `out/lut-jpeg-test/NOVALUT.BIN`（反相表） | 表正确 |
| `NOVALANG.BIN` | 75 008 B，sha256 `7a5365dd…1fc1f` = 总卡同一份 | 语言包正确 |

> 注意：以上核对的是**桌面目录里的副本**。**SD 卡上的那份**本机无法验证（当前没有挂载任何可移动盘）——
> 而这正是下面 H2 的入口。

---

## 2. 关键：`NOVAHOLD.LOG` 是怎么写出来的，哪些路不写

### 2.1 `entry()` 的全部退出路径（A：`port/gx9/navv28/navanav.c` 逐条对过）

| # | 行号 | 条件 | 写日志？ | 仿真实测 |
|---|---|---|---|---|
| 1 | **3505** | **GX9S 密封自检失败**（`payload_verify != PV_OK`，且不是"老格式且长度正好"） | **❌ 不写**（`return 0;`，连 `init_mem()` 都没跑） | M6：`log bytes: 0`，只有 `entry` 一个阶段 |
| 2 | 3519 | `UNINSTALL=1`（卸载卡） | ✅ `nova_uninstall()` → `log_uninstall()` | — |
| 3 | 3531 | **SAFE / IDGATE 拒绝** | ✅ `log_entry()` | **M5：1542 B，`refuse=idgate verdict=REFUSE why=0x00000033`** |
| 4 | 3631 | 取不到显示记录（`rec_load` 超时 `WAIT`） | ✅ `log_entry()` | — |
| 5 | 3642 | `HOOK=0` 只读飞行 | ✅ `log_entry()` | — |
| 6 | 3662 | `install()` 失败（funnel/slot/编码/读回） | ✅ `log_entry()` | — |
| 7 | 3772 | 装好钩子后记录又没了 | ✅ 释放 + `log_entry()` | — |
| 8 | 3790 | `pix_guard` 判首帧是空/坏缓冲 | ✅ 释放 + `log_entry()` | — |
| 9 | **3806**（返回 3807） | **正常**（`V_HOOKED`） | ✅ `log_entry()` | M1：1530 B |

**结论（A）：`entry()` 里唯一不写日志的提前返回，是第 3505 行的密封自检。**

### 2.2 还有第二条"静默"路：日志写盘失败被吞掉（A）

`navanav.c:2978`：
```c
if (p_file_write(LOG_PATH, log, len) < 0) return;         /* swallow: PAYLOAD-RULES 5 */
```
`p_file_write()`（`plat_gx9.c:63`）用 `fs_open(&f, path, 1, 1)`（= 写/建，会截断）打开，然后
`fs_write` → `if (n != (int)len) return -3;` → `fs_close` → `if (c != 0) return -4;`。
**任何一步失败都只返回负值，调用方直接 `return`，卡上一个字节都不会有，屏幕上也没有任何提示。**
仿真 M7（把 `a:\NOVAHOLD.LOG` 的 open 打成失败）得到 **0 B 日志，但整条安装链全部走完、funnel 与两个 LUT 站点都已打上**。

### 2.3 第一次写日志在整条安装链的**末尾**（A）

`entry()` 的顺序（行号为 navv28）：

```
3505 自检 → init_mem → ui_init → cfg_load → 3526 gate_eval
3540   lut3d_init()            ← LUT 表/4 个 section 原值/强度（本卡第一次上真机走这里）
3616   dly_tsk(SETTLE=3000)    ← 3 秒
3631   rec_load 轮询（最多 WAIT）
3653   install()              ← 第一处固件写：funnel 打上 B.W
3675   st.away=1（AWAY 武装）
3689   ui_install（UIHOOK=0 无动作）
3702   osdskip=1（AWAY 故意不碰 OSD 平面）
3748   lut3d_hook_install()   ← 两处 LUT 站点打上
3758   lut3d_menu_apply(1,1)  ← navv28 新增：装机时自动武装 LUT
3804   nova_wd_start()
3806   log_entry()            ← 第一次写 NOVAHOLD.LOG
```

**因此：从开机到卡上出现第一个日志字节，中间隔着 `SETTLE=3000 ms` 和整条安装链。**
这一段里任何一次 fault / hang，卡上都是 **0 字节**。

### 2.4 所以"零日志"只剩三种状态（A）

| 状态 | 含义 | 固件被改了吗 | 屏幕 | Fn2 |
|---|---|---|---|---|
| **S1 没跑** | 自检静默返回（`return 0`） | **没有**（一个字节没写） | 相机原样取景 | 无我们的反应 |
| **S2 跑一半死了** | 在 3505 之后、3806 之前 fault/hang | **看死在哪**：install 之前 = 没改；install 之后 = funnel/LUT 站点已打 | AWAY 下**都是**相机取景 | install 之后 ⇒ **菜单能出来** |
| **S3 跑完了但没写成** | 安装成功，`p_file_write` 失败 | 改了（钩子全在） | 相机取景 + AWAY pass | **菜单能出来** |

**"没有日志"不能区分 S1/S2/S3 —— 但它能明确排除"被拒绝"（§2.1 #3）。**

---

## 3. 任务问题 1：载荷到底装了没有？

### 3.1 从入口到第一次写日志，每一段失败会留下什么（A）

| 段 | 代码 | 这一段的硬件接触 | 崩在这里的后果 |
|---|---|---|---|
| 自检 | `payload_verify` | 只读 RAM | **静默返回，相机原样**（S1） |
| `init_mem/ui_init/cfg_load` | 清 .bss/建页/读 CFG | 卡读 CFG、语言包 | 无日志，未打补丁 |
| **`lut3d_init()`** | 读 `NOVALUT.BIN`、算 729 节点、**读 4 个 LUT section 原值**、读 `NOVAUI.CFG` | **本卡第一次上机的新接触** | 无日志，**未打补丁**（M8 实证：funnel/lutA/lutB 全 ORIG） |
| 加固/页面模型 | REAL=0 等 | 只读 | 无日志，未打补丁 |
| `dly_tsk(3000)` | 睡 3 s | — | 若这时关机 → 无日志（H4） |
| `rec_load` 轮询 | 读显示记录 | 只读 | 失败会写日志（REFUSE） |
| **`install()`** | 打 funnel B.W + 写 stub | **第一处固件写** | 无日志，funnel **已被打**（M2/M9：`0x9E29F694`） |
| `st.away=1` | 只写 RAM | — | 无日志，AWAY pass 生效 → **屏幕=取景、没菜单** |
| `ui_install / osdskip / mute(0)` | UIHOOK=0、AWAY 跳过 OSD、MUTEKEY=0 | 无 | — |
| **`lut3d_hook_install()`** | 打 2 个 LUT 站点 + 跳板 | 本卡第一次 | 无日志，funnel 已打；若正好崩在两次写之间则 LUT 站点只打一个 |
| **`lut3d_menu_apply(1,1)`** | 写 2 个 section（2916 B 节点 + 头 + 签名） | **本卡第一次；navv28 新增的"装机就武装"** | 无日志，funnel+LUT 站点**都已打**（M9） |
| `nova_wd_start` | `acre_tsk` | 内核 | 无日志 |
| `log_entry` | 写卡 | 卡写 | S3 |

**任务点名的三种"失败"要分清"逻辑失败"和"硬件故障"（A）：**

- **CFG 解析失败**：`cfg_load()` 先 `cfg_default()` 再读文件；读不到 / 解析不出任何键 → `cfg.file=0`、
  用默认值，**不会中止**，后面照常写日志（仿真 `--no-cfg` 那一跑：1933 B，`cfg=0 cfgfile=0`）。
  所以"CFG 坏了"**不可能**造成零日志。
- **SAFE / IDGATE 拒绝**：写到 `REFUSE` 日志再返回（M5：1542 B）。**不可能**造成零日志。
- **LUT 段"初始化失败"**：`lut3d_init()` 是 `void`；`parse_card()` 失败只是把 `lutcard` 置 0；
  `lut3d_hook_install()` 失败是 fail-closed 返回一个 `0x6x` 码 → 日志里是
  `lutst=0xNN`（装钩失败码）/ `lutcard=0 lutcardwhy=0xNN` / `awaylut=0`。
  **逻辑失败也都写日志**。只有一种情况不写：**这段代码在真机上真的 fault / hang 了**（那才是上表的"崩"）。
  仿真里这段没有任何 fault（M1）；所以真机若崩，崩因在"仿真替掉的东西"上（真实 RAM/缓存/时序/section 物理页）。

### 3.2 对比 navv26：这不是 navv28 的"代码回归"（A）

- 逐文件 sha256：navv26 与 navv28 之间**只有 `navanav.c` 不同**；`lut_hook.c/.h`、`lut3d_lite.c`、
  `lut_str.c`、`lut_cfg.c`、`plat_gx9.c`、`idgate.c`、`ui.c` **全部逐字节相同**。
- 也就是说：**LUT 安装那套代码在 navv26 里就是同一份**，navv26 的卡**只要把 `LUTHOOK` 写成 1 就会走同一条路**。
- 结论：**不是"navv26 会写日志、navv28 不会"的回归**；而是 **navv28 这张卡第一次让真机走到"LUTHOOK=1"这条路**
  （总卡是 `LUTHOOK=0`，`lut3d_init` 根本不会被调用，仿真 M2/M3 的 `never entered` 列表里就有 `lut3d_init/lut3d_hook_install/lut3d_menu_apply`）。
- navv28 在这条路上**只多了一件事**：装机时主动调一次 `lut3d_menu_apply(1,1)`
  （`navanav.c:3758`，条件 `cfg.away && !cfg.lutprobe && st.lutinst && lut3d_card_ok()`）。
  navv26 里这个函数**只在菜单里按 SET 才会被调用**——而那张卡从来没有在真机上打开过 LUT 菜单。

### 3.3 同一台机的真机先例（B）

`reports/hw-verified-2026-12-11.md` §四：

> **白名单写卡一次开三个未验证特性（`LUTHOOK`/`MUTEKEY`/`P9REAL`）→ install 阶段崩、无日志。**
> 改为"只开 `REAL=1`"的最小卡后一次通过。

这一条同时给出两个信息：① 这台机**真的**在 `LUTHOOK=1` 参与的装机里崩过、且**确实 0 日志**；
② **当时没有定位到是哪一个开关**（三个一起开，违反"一张卡只改一个变量"），所以 `LUTHOOK=1` 至今仍是
`reports/hw-verified-2026-12-11.md` §六 的"尚未真机验证"项。今天这张卡**又是 LUTHOOK=1**。

---

## 4. 任务问题 2 前一半：AWAY 安装路径逐行审查

审的对象：`away_toggle_mask()`（1851）、`away_key_act()`（1869）、`away_try_menu()`（1908）、
`away_dot_paint()`（1928）、`nova_suppress()`（1944）、`entry()` 3675 的 AWAY 武装块、`hook_swap` 2059 起的 AWAY 分支。

| 检查项 | 结论 | 依据 |
|---|---|---|
| 未初始化指针 | **无**。`away_try_menu()` 的 `rec_t r` 只作 `rec_load` 的输出；`away_dot_paint()` 先判 `st.back/stride/h` 再写 | 逐行 |
| 除零 | **无**。`away_*` 无除法；`log_emit` 的除法只有 `sb_d` 的 `%10`/`/10`（常量） | 逐行 |
| 越界 | `away_dot_paint()` 写 `back + y*stride + (SCR_W-4)*BYTES_PX`，且 `stride >= SCR_W*BYTES_PX` 已判；4 个 u32 = 16 B，落在最后一个像素行内 | A |
| 栈溢出 | `away_try_menu` 56 B、`entry` 72 B、`log_emit` **4168 B**（`static char log[4096]` 之外还有 `ev/ev9/ev23/side`）。**4168 是 navv26 就有的数**，总卡真机写成功过 → 不是新增风险 | `out/navanav.su` + 总卡日志 |
| 调用不存在的符号 | **无**。`nm` 里 `entry/hook_swap/lut3d_*/away_*` 全部解析；未进入列表里的 `osd_off_install`/`pix_guard`/`compose` 是 AWAY **故意**不调用（M1 的 `never entered`） | 链接 + 仿真 |
| `st.keyword` 未初始化就读 | 读前由 `key_setup()` 写过（`p_peek32(KEYADDR)`）；`KEYADDR=0` 时 `away_idle=0`，且 `hook_swap` 的整个按键块被 `if (cfg.keyaddr)` 跳过 → 不会用未初始化的字 | A |
| 前缀键吞键 | `AWAYKEY`→`AWAYDOT`→`AWAY` 顺序正确（本卡没有 `AWAYKEY/AWAYDOT` 行，即使有也不会被 `AWAY` 吞掉） | A |
| `nova_suppress()` 改法 | 顶部加 `if (away_pass_state()) return 0u;`，只影响 AWAY pass；`st.away_supp++` 只在 `cfg.away` 时加，navv26 语义不变 | A |

**结论：AWAY 这套新代码里没有"一眼可见的崩溃点"。** 真正可疑的不是它，而是它**让 `LUTHOOK=1` 第一次上机**。

### 4.1 但这段代码有两个**产品级**问题（不是崩溃，但会误导判读）

1. **验收判据建立在一个未证前提上。** `怎么做.txt` 写"取景应当整幅负片"。可这条只有在
   "固件在实时取景链里每帧都调用 LUT apply 站点"成立时才成立——而那正是 navv28 §7 未证第 1 条。
   于是"画面正常"既可能是"载荷没跑"，也可能是"载荷跑了、LUT 也武装了、但取景链不消费这个 section"。
   **这张卡的屏幕判据无法自证。**
   还有一层：我们只写 `kind0/slot0` 与 `kind1/slot0`（`0x0738E50C` / `0x0739ED6C`）。第三方项目在**别的机型/
   别的固件**上观察到"固件真正消费的 live slot 会变（slot 0/6/7/1）"（`reports/fuchaz-latest-2026-12-09.md:118`），
   如果这台 GX9 的 live slot 不是 0，那么**即使载荷完全正常、钩子每帧都在写，画面也不会变**。
   这一条本轮无法判定，但它是"不反相"的第二个合法解释。
2. **一张卡同时改了 6 个开关**（`AWAY` 新开、`LUTHOOK` 0→1、`LUTSTR` 0→4、`REAL` 1→0、
   `P9REAL` 1→0、`SUBMIT_GUARD` 1→0，另加一个 `NOVALUT.BIN`），而项目自己的铁律是
   "**一张卡只改一个变量**"（12-11 那次事故写下的规则）。这次等于把"定位"这件事本身做没了。

   哪些是**上过机**的、哪些是**第一次**（A：`out/hwlog-*.log` 逐份查 `real=/p9real=/guard=`）：

   | 开关 | 总卡（08:33 正常） | LUT直通卡 | 历史真机日志里出现过？ |
   |---|---|---|---|
   | `REAL` | 1 | **0** | 存档日志**全部** `real=1` → **0 从未上过机** |
   | `P9REAL` | 1 | 0 | navv18/navv19 日志 `p9real=0` → 上过机 |
   | `SUBMIT_GUARD` | 1 | 0 | guard 是 navv23 才有的；navv18/19 无 guard → 等价于 0，上过机 |
   | `LUTHOOK` | 0 | **1** | **从未**（12-11 三开那次崩在 install，未定位） |
   | `LUTSTR` | 0 | **4** | 从未（引擎从未真正飞过） |
   | `AWAY` | —(无此键) | **1** | 从未（navv28 第一天） |
   | `NOVALUT.BIN` | 无 | 有 | 从未 |

---

## 5. 任务问题 2 后一半：unicorn 仿真（真卡字节，一台机器）

### 5.1 方法

- 机器：`port/gx9/navv28/navv28_harness.py`（navv23 的 GuardMachine + acre_tsk + LUT 槽 + UI 传输桩），
  navv26 用 `navv26_harness.py`；两者都是**先跑通 2000+ 条父套件**的那台机器。
- 输入：**桌面卡目录里的原始字节**（`GX9LDR.BIN` 268 616 B、`NOVAHOLD.CFG` 509 B、`NOVALUT.BIN`、
  `NOVALANG.BIN`），不做任何改写；`loader_status.bytes_read` 由 `v6_harness` 按映射长度写 = 268 616。
- 新增探针脚本（只读、不改 `port/gx9/**`）：
  - `out/away-install-analysis/run_real_card.py` —— 真卡跑一遍 + 阶段追踪（`UC_HOOK_CODE` 按符号表打点）
    + 未映射访问捕获 + 跑完后 funnel/LUT 站点字的现场读回；
  - `out/away-install-analysis/audit_cfg.py` —— CFG 与解析器对表；
  - 矩阵输出：`out/away-install-analysis/matrix.txt`；navv28 自带 AWAY 套件：`out/away-install-analysis/away-suite.log`。

### 5.2 矩阵（A，离线）

| # | 飞行 | 日志 | 走到的阶段（末尾） | 跑完后固件 |
|---|---|---|---|---|
| **M1** | **navv28 + 真 `LUT直通` 卡（509 B）** | **1530 B** | …`lut3d_menu_apply` → `rec_load` → `nova_wd_start` → `log_entry` | funnel/LUT-A/LUT-B **全 PATCHED** |
| M2 | navv26 + 真 `总卡`（484 B） | 1499 B | …`osd_off_install` → `pix_guard` → `compose` → `log_entry` | funnel PATCHED，LUT 两站点 **ORIG** |
| M3 | navv28 BIN + 总卡 CFG（无 `AWAY`） | 1499 B（与 M2 **同字节**） | 同 M2 | 同 M2 |
| M4 | M1 去掉 `NOVALUT.BIN` | 1546 B | 到 `lut3d_hook_install`，**不进** `lut3d_menu_apply` | funnel PATCHED，LUT 站点 PATCHED，section 不写 |
| M5 | M1 把固件版本字改成 `0x0152`（逼 IDGATE 拒绝） | **1542 B** | `gate_eval → idgate_check → log_entry` | 全 ORIG（零写） |
| **M6** | **M1 把 `bytes_read` 报少 16 B（模拟卡上文件被截断）** | **0 B** | **只有 `entry`** | 全 ORIG |
| **M7** | **M1 但日志 open 失败** | **0 B** | **整条链走完** | 全 PATCHED |
| M8 | M1 在 `lut3d_init` 注入"死掉" | **0 B** | `…idgate_check → lut3d_init` | **全 ORIG**（还没到 install） |
| M9 | M1 在 `lut3d_menu_apply` 注入"死掉" | **0 B** | `…install → lut3d_hook_install → lut3d_menu_apply` | funnel+LUT 站点 **PATCHED** |
| M10 | 兄弟卡 `LUT直通-无LUT`（同 BIN，`LUTHOOK=0`） | 1331 B | 不调 `lut3d_init`，**不打开 `NOVALUT.BIN`** | funnel PATCHED，LUT 站点 ORIG |

M1 里那行日志（真机上**本应**看到的样子，节选）：

```
... verdict=HOOKED why=0x00000000 cfg=39 cfgfile=1 site=0x0480A442 ... rel=0 sitew=0xB5704A40
lutprobe=0 luthook=1 lutst=1 luton=1 lutsel=1 lutcard=1 lutw=2 ... lutstr=4 lutstrp=100
away=1 awaystate=pass awaysw=0 apass=0 asupp=0 awayent=0 awayex=0 awaybad=0 awaylut=1 awaylutw=0 awaydot=0 awaydots=0 awaykey=0x00000080 osdskip=1 ...
```

M1/M2 的 `cfg=39` vs `cfg=38`、`gxld=0x00041920` vs `0x00041234` 都和卡对得上 → 说明仿真是**用真卡字节**在跑。

### 5.3 仿真说明了什么、没说明什么

- **说明（A）**：卡包字节 + 这条代码路径在模型里**是通的**；卡目录里的 CFG 没有键被吞、没有越界值；
  `NOVALUT.BIN` 会被读到并通过 CRC（`lutcard=1`）。
- **说明（A）**：**三种"零日志"状态在模型里都能复现**（M6/M8/M9/M7），而**所有拒绝都会写日志**（M5）。
- **不说明**：真机的 RAM 跳转/缓存/时序、`fs_read`/`fs_write` 的真实行为、**SD 卡上那份字节是否等于目录里这份**。
- navv28 自带套件 `test_navv28_away.py`：**131 条 0 失败**（`away-suite.log`），含"AWAY 每帧放行、
  LUT 钩子仍被调用、Fn2 点按切菜单、按住 2 s 释放还原站点"——**仍然是离线**。

> **别把"仿真通过"当"真机会通过"。** 这次的现象恰好落在仿真**结构上看不见**的那一层：真实卡字节/真实时序/真实写盘。

---

## 6. 任务问题 3：CFG 有没有 navv28 不认识的键 / 超限

`out/away-install-analysis/audit_cfg.py` 按 `cfg_parse()` 的 `key_match()` 顺序与 `cfg_num()` 范围重放：

- 文件 **509 B**；载荷 `p_file_read(CFG_PATH, cfgbuf, sizeof cfgbuf - 1)` = 最多读 **511 B** → **不截断**；
- 39 个键**全部命中**解析器（`cfg=39`），**无未知键、无重复、无被前一个键前缀吞掉**；
- 全部在范围内（`FRAMES=6000` = `MAX_FRAMES` 上界；`LUTSTR=4` = 上界；`KEYADDR=0x062191A8`、`KEY_BACK=0x480` 等均合法）；
- 唯一的"顺序敏感"点（`AWAY` 是 `AWAYKEY`/`AWAYDOT` 的前缀）在解析器里已经按 `AWAYKEY → AWAYDOT → AWAY` 排好，
  且本卡根本没有 `AWAYKEY/AWAYDOT` 行。

**结论（A）：CFG 不是原因。** navv26 的 484 B 也同理（38 键）。

---

## 7. 任务问题 4：是不是"上一次补丁还在 RAM 里"导致 IDGATE 拒绝

**不是。两层否掉：**

1. **IDGATE 拒绝会写日志（A）**。`entry()` 3531 拒绝分支先 `log_entry()` 再返回；M5 实测 1542 B 日志：
   `refuse=idgate verdict=REFUSE why=0x00000033`。所以"零日志"与"被 IDGATE 拒"**不相容**。
   （"被 SAFE=1 拒"同理：`a:\GX9SAFE.TXT` 存在会写 `refuse=safefile` 的日志。）
2. **残留补丁根本不会被拒（A）**。idgate 的第 4 项检查是"站点字 == 分析的原值 **或** 本次飞行自己的补丁字"
   （`idgate.c: ig_ok()`；navv19 起就是这样）。而 navv26 与 navv28 的 `hook_swap` **同地址 `0x00A13B34`**
   → 两版写进 `0x0480A442` 的 B.W **完全相同 `0x9E29F694`**（M1/M2 实测）→ 上一轮没还原的残留会被
   **当作"自己的字"采纳**，`install()` 走 ADOPT 分支（`cleaned=`），不会拒绝。

顺带：任务描述的上一轮结尾是 `verdict=HOOKED-THEN-RELEASED … rel=0`，`rel=0` = 站点已读回复原，
所以那一轮**本来就干净**。

**唯一还值得留一句的风险**：如果上一轮是"菜单亮着直接关机"而没释放，funnel 会留在 RAM 里；
那下一次 `install()` 走 ADOPT，日志会出现 `cleaned=1`——但**不会**是零日志。

---

## 8. 根因排序（A/B/C）

### H1（**最可能**，B）—— 装机阶段在真机上死掉，且死点在"本卡第一次走到"的 LUT 段

- **能解释**：零日志 ✅；屏幕是相机取景 ✅（`AWAY=1` 不占屏；若死在 `install()` 之前，相机根本没被碰过）；
  没有菜单 ✅（同上，或用户没点 Fn2）；不反相 ✅（LUT 没装上，或只装了一半）。
- **证据**：① 唯一新增的硬件路径就是 LUT（§3.2）；② 同一台机 12-11 有 `LUTHOOK=1` 参与时
  "install 阶段崩、无日志"的真机先例，且从未定位（§3.3）；③ 项目急救判据原文：
  "**没有 `NOVAHOLD.LOG` = install 阶段崩了**"（`reports/firmware-map-2026-12-09.md:869`、`reports/navv9-2026-12-09.md:178`）；
  ④ 仿真证明这条链在模型里走得通，所以如果真机崩了，崩点一定在"仿真替掉/看不见"的东西上
  （真实固件 RAM 的缓存一致性、真实时序、真实 section 物理页）——而 LUT 段正是本卡唯一的新接触面；
  ⑤ `REAL=0` 虽然**也是第一次上机**（§4.1 表），但它只是**减少**与相机的交互（`p0_set_real(0)` 后
  事件环为空、页值走默认），而同一台机 `REAL=1` 的总卡 2.5 小时前刚跑通 → 它不构成装机崩溃候选。
- **不能确定**：具体是 `lut3d_init`/`capture_orig`（install 之前，M8）还是 `lut3d_hook_install`/`lut3d_menu_apply`
  （install 之后，M9）——**这就是 Fn2 要分的类**。

### H2（次可能，B/C）—— 载荷根本没跑：SD 卡上那份 `GX9LDR.BIN` 与目录里不一致（截断/坏拷）

- **能解释**：零日志 ✅（自检静默 `return 0`，M6）；相机完全原样 ✅；没菜单 ✅；不反相 ✅。
- **为什么有可能**：`GX9卡-LUT直通` 是 10:08 新出的包，用户现拷到卡；自检失败**按设计就是静默**（不写卡、不碰固件）。
- **怎么 2 分钟内否掉**：把卡插电脑，核 **大小 268 616 B + sha256 `3d3e56aa1430ae4e5824669a28da6d7488b710ee1c555ba862f9d727ae663f67`**。
  一致 → H2 出局；不一致 → **就是它**。

### H3（可能，C）—— 安装成功，但卡写失败（写保护/满/FAT 异常）

- **能解释**：零日志 ✅（M7）；屏幕是取景 ✅（AWAY pass）；没菜单 ✅（AWAY 本来就不显示菜单）。
- **不能解释**：不反相——除非"取景链不消费 LUT section"（未证）。所以 H3 成立时"不反相"必须另有解释。
- **怎么否掉**：卡上写一个任意小文件（在电脑上写，或在相机上跑一次会写日志的卡）；再上机看 `NOVAHOLD.LOG`。

### H4（可能性低，C）—— 开机后不到 ~4 秒就关机/拔卡

- **能解释**：零日志 ✅（第一次写盘在 `SETTLE=3000` + 安装链之后）。
- **怎么否掉**：下次插卡后**等 15 秒**再断电。

### 已经排除的

- **IDGATE / SAFE 拒绝**（§7：拒绝有日志）
- **CFG 键/超限/截断**（§6）
- **"上一轮补丁残留导致拒绝"**（§7：同址同字，会被采纳）
- **卡包内容错误**（§1.2：逐文件 sha 与发布产物一致——**前提是 SD 卡上就是这份**）

---

## 9. 修复建议（按优先级；具体到位置）

> 约束：本轮**只读**，下列补丁**没有落地**，只给位置与骨架。

### P0（**必须先做**）：给安装链加"阶段信标"，让下一次飞行一定留下东西

现在的问题是**可观测性**：整条安装链只有末尾一次写盘，崩在中途就什么都不知道。建议在 navv28 上加一个新键
`INSTLOG`（默认 0，产品卡字节不变）和一个把**最后到达的阶段**写进独立文件的函数。**用独立文件**（不覆盖
`NOVAHOLD.LOG`），这样"日志存在"和"安装成功"不再混为一谈。

```c
/* 建议位置：navanav.c，紧跟 log_emit() 之后（约 2983 行，sb_* 已有） */
static void log_stage(u32 s, u32 a)                 /* INSTLOG=1 才写；truncate 写，永远只剩最后一行 */
{
    static char b[96]; sbuf t; u32 n;
    t.p = b; t.n = sizeof b - 1u;
    sb_s(&t, "NOVA-GX9 STAGE "); sb_d(&t, s);
    sb_s(&t, " a=0x"); sb_x8(&t, a);
    sb_s(&t, " gxld=0x"); sb_x8(&t, p_peek32(0x00A13000u + 4u));
    sb_s(&t, "\n");
    n = (u32)((sizeof b - 1u) - t.n);
    (void)p_file_write("a:\\NOVASTG.LOG", b, n);     /* 失败就失败，绝不改变飞行 */
}
```

调用点（都在 `entry()` 里；`INSTLOG=1` 时才有动作）：

| 阶段 | 放在哪（navv28 现行号） | `a=` 放什么 | 崩在这里说明 |
|---|---|---|---|
| 0 | **`entry()` 第一行（3505 自检之前）** | `status` | 载荷进了 entry（能区分"loader 没调我们"） |
| 1 | 自检 + `init_mem()` 之后 | `vrc` | 自检过/没过 |
| 2 | `cfg_load()` 之后 | `cfg.keys*100+cfg.file` | CFG 读到没 |
| 3 | `gate_eval()` 之后 | `gw` | 门禁拒绝码 |
| 4 | `lut3d_init()` 之后 | `lut3d_card_reason()` | **LUT 表/section 读取**（本卡新增） |
| 5 | `install()` 之后 | `st.sitew` | **funnel 打上没**（这是 Fn2 能不能用的分界） |
| 6 | `ui_install/osdskip/mute` 之后 | `0` | — |
| 7 | `lut3d_hook_install()` 之后 | `lut3d_hook_active()` | **LUT 站点打上没** |
| 8 | `lut3d_menu_apply()` 之后 | `st.away_lutw` | **section 写成功没** |
| 9 | 末尾 `log_entry()` **之前** | `0` | 只差写盘 |

**代价**：装机多 10 次几十字节的 truncate 写（`INSTLOG=0` 时一次都没有）。
**为什么值得**：下一次飞行不管死在哪，卡上都有一行 `STAGE n`，根因从"猜"变成"读"。
（阶段 0 写在自检之前，**故意**牺牲"未验证镜像不写卡"这条洁癖——只写 30 字节、不碰固件、不碰其他文件。
若坚持保守，就只从阶段 1 开始，代价是 H2 仍然不可观测。）

### P0b（同一次改动里）：把第一行 `NOVAHOLD.LOG` 提前

即使不加 `INSTLOG`，也建议把 `log_entry()` 从 3806 **上移到 `install()` 成功之后立刻写一次**
（`verdict=HOOKED` 那一刻字段就是对的），末尾再 `log_final` 覆盖成完整版。
这样"装上了没"这件事**永远有日志**，只有"install 之前死"才是零日志——而那种情况恰恰**没动固件**、最安全。

### P1（不用改代码）：把这张卡的验收判据从"看反相"改成"点 Fn2"

- **点一下 Fn2**：出现我们的菜单 = 载荷**装上了**（funnel 钩子活着）。这是**唯一**不依赖未证前提的判据。
- 再点一下回取景；按住 2 s = 释放（屏幕 `Restored: OK`）。
- "反相"只能当**附加**观察，不能当"载荷在不在"的证据（§4.1）。

### P2（下一次实验怎么排）：把 6 个变量拆开

| 卡 | 改动 | 目的 |
|---|---|---|
| A | navv28 + `AWAY=1`，**`LUTHOOK=0`**（就是现成的 `GX9卡-LUT直通-无LUT`） | 单独验 AWAY/Fn2/菜单；**应当有日志** |
| B | navv26 + `LUTHOOK=1 LUTSTR=4`，其余照抄总卡（现成 `GX9卡-判LUT-开`） | 单独验 LUT 安装段（**这张卡至今没上过机**） |
| C | navv28 + `AWAY=1 LUTHOOK=1 LUTPROBE=1` | LUT 只装观察钩、**不写 section**：把"装钩"和"写 section"分开 |
| D | navv28 + `AWAY=1 LUTHOOK=1 LUTSTR=0` | 表是恒等表，仍会走 `menu_apply`，但画面一定不变 → 排除"写 section 才崩" |

只要 **A 有日志、B 没日志**，就可以把 H1 收窄到 LUT 安装段；再用 C/D 分"装钩"与"写 section"。

### P3（真定位到功能 bug 之后才动功能代码）

若信标把死点指到 `lut3d_menu_apply`（阶段 8 没写出来），第一候选改动是：
**AWAY 卡的自动武装不要放在装机路径里，改到第一次 `hook_swap` 交换里做一次**（和 `hook_swap` 的
`away_want` 一样"每帧只试一次、失败不阻塞"）。理由：装机路径死在 `install()` 之后会让相机留在
"钩子已打、日志没有、用户不知道"的状态；放到帧路径里，至少 `NOVAHOLD.LOG` 已经先写下来了。

---

## 10. 用户下次上机**自己就能确认**的判据

**准备（2 分钟，电脑上）**
1. 把 `GX9卡-LUT直通` 插电脑，核 `GX9LDR.BIN`：**大小 268 616 B**，
   sha256 应为 `3d3e56aa1430ae4e5824669a28da6d7488b710ee1c555ba862f9d727ae663f67`。
   → 不一致 = **H2 命中**，重拷即可，别再上机。

**飞行（1 分钟）**
2. 插卡、开机、**等 15 秒**（第一次写盘在 3 秒 settle + 安装链之后）。
3. **点一下 Fn2（按下再松开，别按住）**，看屏幕：
   - **出现我们的菜单** ⇒ 载荷**装上了** → H1-后段/H3；看卡上有没有 `NOVAHOLD.LOG`：
     有 = 只是上次没等够/没写成；没有 = 卡写失败（H3，换张卡/去掉写保护）。
   - **屏幕完全没反应** ⇒ 关在 `install()` 之前（或根本没跑）→ H1-前段（`lut3d_init`）/ H2。
4. 再点一下 Fn2 回取景；**按住 Fn2 约 2 秒**可释放（屏幕 `Restored: OK`）。正常关机、拔卡、看日志。

**判读表**

| 现象 | 结论 |
|---|---|
| 有 `NOVAHOLD.LOG` + `away=1 awaystate=pass awaylut=1` | 载荷正常；"不反相"= 取景链不消费该 section（navv28 §7.1 的答案，**不是安装 bug**） |
| 有日志 + `verdict=REFUSE refuse=idgate` | 被身份闸门拒（上一轮真残留了）→ 拔电池 2 分钟再飞 |
| 有日志 + `awaystate=off` | `install()` 失败（`why=0x2x` 会写在同一行） |
| **没日志 + Fn2 有菜单** | 装上了但**死在日志之前**（H1-后段）或写盘失败（H3）→ 上 `INSTLOG` 卡一锤定音 |
| **没日志 + Fn2 没反应** | **install 之前就死了**（H1-前段：`lut3d_init`）或载荷没跑（H2）→ 先核卡上 sha256 |

**最省事的一步**：直接插 `GX9卡-LUT直通-无LUT`（同 BIN，只把 `LUTHOOK` 改成 0）。
**它有日志、有菜单 ⇒ 问题 100% 在 LUT 段；它也没日志 ⇒ 问题在 AWAY 或卡/写入层面。**

---

## 11. 复现命令与产物

```bash
# 真卡字节在 unicorn 里跑一遍（阶段 + 固件站点字）
python -B out/away-install-analysis/run_real_card.py --which navv28 --card "C:/Users/Administrator/Desktop/GX9卡-LUT直通"
python -B out/away-install-analysis/run_real_card.py --which navv26 --card "C:/Users/Administrator/Desktop/GX9卡-总卡"
# 三种"零日志"状态 / 一次拒绝
python -B out/away-install-analysis/run_real_card.py --which navv28 --card "…/GX9卡-LUT直通" --bytes-read 268600   # 自检静默返回
python -B out/away-install-analysis/run_real_card.py --which navv28 --card "…/GX9卡-LUT直通" --fail-log-open        # 写盘失败
python -B out/away-install-analysis/run_real_card.py --which navv28 --card "…/GX9卡-LUT直通" --crash-at lut3d_init   # 装机前死
python -B out/away-install-analysis/run_real_card.py --which navv28 --card "…/GX9卡-LUT直通" --crash-at lut3d_menu_apply
python -B out/away-install-analysis/run_real_card.py --which navv28 --card "…/GX9卡-LUT直通" --fwver 0x0152          # IDGATE 拒绝仍写日志
# CFG 对表
python -B out/away-install-analysis/audit_cfg.py --cfg "C:/Users/Administrator/Desktop/GX9卡-LUT直通/NOVAHOLD.CFG"
# navv28 自带 AWAY 套件
cd port/gx9/navv28 && python -B test_navv28_away.py --bin out/navv28.sealed.bin --nm out/navanav.nm.txt
```

| 产物 | 内容 |
|---|---|
| `out/away-install-analysis/matrix.txt` | M1–M10 全部输出（阶段链 + 日志字节数 + 固件站点字） |
| `out/away-install-analysis/away-suite.log` | navv28 AWAY 套件 131 条，0 失败 |
| `out/away-install-analysis/run_real_card.py` | 真卡 unicorn 驱动器（只读） |
| `out/away-install-analysis/audit_cfg.py` | CFG/解析器对表（只读） |

**本 agent 没有写**：`port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、任何桌面卡包
（本 agent 的全部写入都在 `reports/` 与 `out/away-install-analysis/`；`port/gx9/navv20/out/lutlr/*`
在 11:11 有变化，那是**另一个并发 agent 的构建**，不是本轮产生的）。

---

## 12. 未证清单（真机才能回答）

| # | 未证 | 怎么证 |
|---|---|---|
| 1 | SD 卡上那份 `GX9LDR.BIN` 是否等于目录里的 268 616 B | 卡插电脑核 size + sha256 |
| 2 | 这台机 `LUTHOOK=1` 的装机段到底会不会崩、崩在哪 | `INSTLOG` 卡一次上机 |
| 3 | AWAY 下 Fn2 点按在真机的手感（会不会被读成 2 s 按住） | 点一下看菜单；同时看日志 `awaysw=` |
| 4 | 取景链是否每帧调用 LUT apply 站点（决定"反相"是不是有效判据） | 有日志后看 `lutf`/`apbl` 是否增长 |
| 5 | 卡写是否可靠（写保护/满/时序） | 换一张已知可写的卡飞一次 |
