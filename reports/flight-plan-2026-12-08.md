# 联合飞行计划（2026-12-08）：一次插卡，验完 v3 剩下的全部项

> **状态**：卡包已上桌、离线预演全绿、**真机结论待用户插卡**。
> 本文件不含任何源码改动；`port/gx9/{navv2,navv3,novahold,hookdraw}` 一个字节都没动，
> `_todo.json` / `CURRENT.md` 也没动（lead 拥有）。

## 一句话

桌面 `GX9卡-联合测试\` 四个文件 → **12 步主剧本 + 两次空手插卡**，一轮覆盖 6 项待验；
三份结束日志的**预期数字不是估的**：用同一份卡包（桌面上那三个原文件）在 unicorn 里
按同一串按键跑了一遍，结果在 `out/flight-2026-12-08/predict.log`；
判定表里 "离线预演" 一列的每个数字都能在这份日志里逐字找到。

---

## 1. 卡包

| 文件 | 大小 | sha256 前 16 | 来源 |
|---|---|---|---|
| `GX9LDR.BIN` | 204,448 B | `d8b45b77439355fc` | `out/GX9LDR_NAVV3.BIN`（逐字节相同） |
| `NOVAHOLD.CFG` | **298 B** | `c9f927f12b5fa74e` | 本轮设计（下文 §2） |
| `NOVALANG.BIN` | 37,512 B | `d609bf95ba96c2b6` | `out/cjk/NOVALANG.BIN` |
| `怎么用.txt` | 6,029 B | `84436cc1671f0f4a` | 面向普通用户的操作剧本 |

路径：`C:\Users\Administrator\Desktop\GX9卡-联合测试\`（卡根只放这三个 GX9 文件；
`NOVAUI.CFG` / `NAV*.LOG` 是这一轮**跑出来**的，不是拷进去的）。

> 载荷哈希与 `reports/navv3.md` 记录的 `d8b45b77…` 一致；语言包与 `out/cjk/` 一致。

---

## 2. CFG：298 B / 19 键，为什么每个键是这个值

**512 B 预算**：载荷把 CFG 读进固定的 `char cfgbuf[512]`（`navanav.c:295`），超了**静默截断**，
后面的键（往往正是 `KEYADDR`）根本不会被解析 —— 菜单会变成"能看不能按"，而且没有任何报错。
本文件 298 B，留 214 B 余量；`tests/test_card_package.py` 的 `< 512 B` 那条也过。
**19 个键全部被解析**这件事本身在日志里可查：`cfg=19`。

```
# NOVA-GX9 v3 JOINT FLIGHT 2026-12-08: 4 pages + accent + edit/save + Fn2 + HOLD
HOOK=1
DRAW=1
PROBE=1
INTACT=1
REPAIR=1
FRAMES=6000
HOLD=60000
SETTLE=3000
RERENDER=0
PAGE=0
SEL=3
KEYADDR=0x062191A8
KEY_UP=0x08
KEY_DOWN=0x10
KEY_SET=0x1000
KEY_BACK=0x480
KEY_AFAE=0x400
KEY_PREV=0x40
KEY_NEXT=0x20
```

| 键 | 值 | 为什么这么设 | 拿掉/改错会怎样 |
|---|---|---|---|
| `HOOK=1` | 装钩 | 不冻结画面就没有菜单，后面所有项都无从谈起 | 只剩只读探针，屏幕不变 |
| `DRAW=1` | 画页面 | 本轮所有"现象"都是画出来的 | 屏幕不变，用户看不到任何东西 |
| `PROBE=1` | 只读探针 | 免费多一组证据（`probe=`/`PL0..3`/`P site=`），一次读不写 | 少了显示面证据，不影响交互 |
| `INTACT=1` | 完整性采样 | **量化已知问题**：相机 OSD 会不会改写我们冻结的帧（`intact_ok/intact_n`、`rep_bands`） | 坏帧要等肉眼发现 |
| `REPAIR=1` | 只补坏带 | 让 OSD 盖掉的地方自己补回来，用户才看得清页面 | OSD 会把画面花掉，剧本里的"看到红色"就不可靠 |
| `FRAMES=6000` | 帧上限＝最大 | 保证释放原因是**时间**不是帧数 —— 这样 `held_ms≈60000` 才解释得通，HOLD 项才有判据 | 帧数先到会提前退出，`held_ms` 变成噪声 |
| `HOLD=60000` | 60 s（上限） | 两个用途：①给 12 步留足时间；②它本身就是 HOLD 自动退出的判据（第三次插卡什么都不按） | 太小会打断剧本；大于 60000 会被钳到 60000 |
| `SETTLE=3000` | 等显示起来 | 沿用 v3 卡上已验证的值 | 改小有 `REFUSE`（拿不到扫描记录）风险 |
| `RERENDER=0` | 不周期重画 | 保持 0，日志 `rerenders=0`，排除"重画把翻页结果盖掉了"的混淆 | 周期重画会让 `redraws`/像素证据变浑浊 |
| `PAGE=0` | 起始页 0 | **必须**从 Interface 起：只有页 0 的 4 行是持久设置（nav_store 的 4 个键）。显式写出来还有一个作用：给 `cfg=` 一个确定数字，用来检测 512 B 截断 | 停在别的页，改值就写不进 `NOVAUI.CFG` |
| `SEL=3` | 起始选中 Accent colour | **12 步里最重要的一处省步**：省掉 3 次 `↓`（页 0 第 4 行才是强调色） | 要多按 3 下，60 秒更紧 |
| `KEYADDR=0x062191A8` | 实测按键字 | 真机 8 份 dump + 本轮捕获确认的唯一地址 | 设 0 = 退回 novahold（只画不响应） |
| `KEY_UP=0x08` | 实测 | 上/下在本剧本里只用于**改值**（`↓` 两次） | 改不了值 → `edits=0`，无 `NOVAUI.CFG` |
| `KEY_DOWN=0x10` | 实测 | 同上 | 同上 |
| `KEY_SET=0x1000` | 实测 | 进改值 / 确认（本剧本按 4 次） | `edits=0`，值永远改不动 |
| `KEY_BACK=0x480` | Fn2 `0x80` + AF/AE `0x400` | 退出键。两个位都是**实测**的，任一都能出来 —— 万一 Fn2 被相机抢走，还有 AE-LOCK 兜底 | 出不来，只能等 60 秒超时（也能退，但 Fn2 那项就没验到） |
| `KEY_AFAE=0x400` | 实测 | 只计数、不动作（日志 `keyev`+1）。与 `KEY_BACK` 重叠：AE-LOCK 会被 `KEY_BACK` 先吃掉，这正是兜底设计 | 无影响（纯记录位） |
| `KEY_PREV=0x40` | 实测 ← | **本轮新开**：4 页翻页。旧卡是 0（当时左右键没测到） | 没有 ← 测试项 |
| `KEY_NEXT=0x20` | 实测 → | 同上 | 没有 → 测试项 |

刻意**没写**的键：`VAL0..VAL3`（默认值就等于页 0 的默认值，写了是噪声；而且第二次插卡会被
`NOVAUI.CFG` 覆盖，写了反而误导）、`WAIT`/`PANELW`（用默认）。

---

## 3. 操作剧本（12 步，一把按完）

**前置**：卡根清空所有 GX9 文件（尤其 `NOVAUI.CFG` —— 留着就分不清"这一次落盘"了），
只拷三个文件；相机先开机取景，再插卡；约 5 s 出菜单，标题 `Interface`，高亮在**第 4 行**。

| 步 | 按键 | 预期屏幕现象 | 日志/文件里的对应物 |
|---|---|---|---|
| 1 | `MENU/SET` | 第 4 行左边缘出现竖条（进改值态）。整屏不变是正常的 | `keys`+1 |
| 2 | `↓` | **变红**，同一时刻 5 处：行左竖条、行右值（`Lumix yellow`→`Leica red`）、行尾箭头、卡片顶部图标、卡片小字里被选中的那条 | `edits`+1、`editbands`+9；离线：整页只动 **3,923 像素**，全部落在行 3 与卡片内（行外 0 像素） |
| 3 | `MENU/SET` | 回选行态，红色留着 | `keys`+1；值被确认 → 内存里的 `ACCENT=1`（脏） |
| 4 | `←` | 标题跳到 `Focus`（第 4 页，往回翻 = 绕到最后一页） | `pagesw`=1 |
| 5 | `→` | 回 `Interface`；整页重画，强调色仍是红 | `pagesw`=2 |
| 6 | `→` | `Image Quality`（第 2 页，5 行） | `pagesw`=3 |
| 7 | `MENU/SET` | 第 1 行 `Aspect Ratio` 进改值态 | `keys`+1 |
| 8 | `↓` | 该行右值 `4:3`→`3:2` | `edits`+1、`editbands` 合计 18 |
| 9 | `MENU/SET` | 确认，画面看不出变化（正常：页 1..3 的值只进内存） | `keys`+1；**不写卡** |
| 10 | `→` | `Exposure`（第 3 页） | `pagesw`=4 |
| 11 | `→` | `Focus`（第 4 页） | `pagesw`=5 |
| 12 | `Fn2` | 屏幕回到取景画面（**这一步触发存档**） | `when=final`、`keys=12`、`pagesw=5`、写 `NOVAUI.CFG` |

**两次空手插卡**（不用按任何键，是 6 项里另外两项的唯一测法）：

| 轮次 | 做什么 | 为什么必须单独一轮 |
|---|---|---|
| 第 1 次 | 12 步剧本 → `Fn2` 退出 | 主剧本。退出前把 `NOVANAV.LOG` 改名 `NAV1.LOG`（下次插卡会覆盖） |
| 第 2 次 | 只看不动，约 5 s，然后 `Fn2` | **持久化**只能"再插一次"看出来；日志改名 `NAV2.LOG` |
| 第 3 次（可选） | 插卡后**一下都不按**，等 60 s 自己退 | `Fn2` 退出和 `HOLD` 自动退出**互斥**，一次只能走一条；日志 `NAV3.LOG` |

> 时间预算：12 步要在菜单出现后 60 s 内按完（`HOLD=60000` 是上限）。每步 2~3 s、
> 整套约 40 s。超了会自己退出 —— 那也测到了 HOLD，但第 3、5 项要重来一次。
> 改名空间够用（8.3 名字）：载荷只按名字读 `NOVAHOLD.CFG` / `NOVALANG.BIN` / `NOVAUI.CFG`，
> 多出来的 `NAV1/2/3.LOG` 不会被读，也不会影响下一次插卡。

---

## 4. 判定表

`结论` 栏留空给用户回填（通过 / 失败 / 待定）。`离线预演` 是 unicorn 用**同一份卡包**跑出来的结果。

| # | 项目 | 用户看到的现象 | 日志 / 文件证据（期望值） | 通过判据 | 离线预演 | 结论 |
|---|---|---|---|---|---|---|
| 1 | 4 页翻页（←/→） | 步 4 `Focus`、步 5 `Interface`、步 6 `Image Quality`（5 行）、步 10 `Exposure`、步 11 `Focus` | `NAV1.LOG`：`pages=4`、`pagesw=5`、`page=3`、`fullpage=3`、`ui=Focus`、`rows=4` | `pages=4` 且 `pagesw=5` 且结束页 `page=3` | **通过**：pagesw=5 / page=3（离线单次翻页改 15,860 px） | |
| 2 | 强调色重着色 | 步 2 同一时刻 5 处变红（行 3 里 3 处 + 卡片里 2 处）；翻页后每页的选中行色条都是红的；**页面背景和其它行不变** | 颜色在日志里没有字段 → 靠"眼睛 + 文件"两条：`edits=2`、`editbands=18`；`NOVAUI.CFG` 里 `ACCENT=1`；离线像素比对：只动 3,923 px、全在行 3/卡片内，色条 3×60 px 由 `0xFFC400FF` 变 `0xE2242CFF` | 屏幕确实变红 **且** `ACCENT=1` **且** 红色只出现在强调色元素上（不是整屏换色） | **通过**（`ACCENT=1`；`test_navv3_pages.py` P4：3,923 px、行外 0 px） | |
| 3 | 改值 + SET 确认 + 退出 → 落盘 | 步 12 后屏幕回取景；卡根**多出** `NOVAUI.CFG` | 文件 44 B，逐字节：`LANG_IDX=0` / `MENU_STYLE=0` / `S9_GUIDE=1` / **`ACCENT=1`**；日志 `when=final`、`verdict=HOOKED-THEN-RELEASED`、`cfgfile=1` | 文件存在 **且** `ACCENT=1` **且** `LANG_IDX=0`（不是 1 —— 那是页 1 的确认泄漏到持久设置） | **通过**：44 B / 四行如上 | |
| 4 | 重插卡后值仍在（持久化） | 第 2 次插卡：第 4 行高亮是**红**、值 `Leica red`；第 1 行 `Language` 变成 `Auto (camera)` | `NAV2.LOG` 的**安装**记录里 `fullval=1`、`val=1`（开机整页合成时强调色已经是 1，不靠看图就能判）；`NOVAUI.CFG` 内容不变（干净退出不写盘） | `fullval=1`（或屏幕变红） | **通过**：安装记录 fullval=1 / val=1 | |
| 5 | Fn2 退出 | 步 12 一按就回取景，不用等 60 s | `NAV1.LOG`：`when=final` + `keys=12` + **`held_ms` 明显小于 60000**（20~55 s 量级） | `held_ms < 60000` 且 `keys=12` | **通过**（离线时钟为 0，`held_ms` 无参考值；判据是"小于 60000"） | |
| 6 | HOLD 自动退出（可选） | 第 3 次插卡后什么都不按，约 60 s 自己回取景 | `NAV3.LOG`：`when=final`、`keys=0`、`held_ms≈60000`、`verdict=HOOKED-THEN-RELEASED`；`NOVAUI.CFG` 与第 1 轮**逐字节相同**（不脏不写） | `keys=0` 且 `held_ms≥60000` | **通过**：注入时钟 → held_ms=61000 / keys=0 / 文件未动 | |
| 附 1 | CFG 被完整解析 | —（`512 B` 截断的排查项） | `cfg=19`（安装与结束两条都一样） | `cfg=19` | **通过**：install/final 都是 19 | |
| 附 2 | 中文界面没被打坏 | 菜单是中文（不是英文） | 结束页 `Focus` 的 `tw=1758`；`Interface` 页是 `tw=1694`（英文回退值是 2572） | `tw=1758`（结束在页 4）或 `1694`（结束在页 1） | **通过**：1758 / 1694 | |
| 附 3 | 相机 OSD 叠层的干扰 | 对焦框/箭头盖在画面上，按方向键时相机自己在动 | `intact=x/y`（采样里有多少次帧完全没被改写）、`rep_bands`（被改写并被 `REPAIR` 补回的带数） | **不是通过/失败项**：只要 `intact` 的数小于样本数，就说明"相机确实在改写我们冻结的帧"；`rep_bands>0` 说明补画在干活 | 离线：`intact=3/3`、`rep_bands=0`（模拟器里没有 OSD 任务） | |

---

## 5. 三份日志的逐字段期望值

### `NAV1.LOG`（第 1 次插卡，12 步）

安装记录（`when=install`）：`verdict=HOOKED`、`cfg=19`、`cfgfile=1`、`composed=1`、
`page=0`、`pages=4`、`sel=3`、`fullsel=3`、`fullval=0`、`rows=4`、`ui=Interface`、`tw=1694`、
`mode=NAV`、`val=0`、`edits=0`、`keys=0`、`keybad=0`、`m_prev=0x00000040`、`m_next=0x00000020`、
`m_set=0x00001000`、`m_back=0x00000480`。

结束记录（`when=final`）：

```
when=final verdict=HOOKED-THEN-RELEASED why=0x00000000 cfg=19 cfgfile=1 composed=1 rerenders=0
page=3 pages=4 fullpage=3 pagesw=5 scrolls=0
ui=Focus rows=4 sel=0 fullsel=0 fullval=0 tw=1758
mode=NAV val=0 edits=2 editbands=18 keys=12 keybad=0
m_prev=0x00000040 m_next=0x00000020 m_set=0x00001000 m_back=0x00000480
```

真机上会变的字段（正常范围）：`held_ms`＝你实际花的时间（期望 15000~55000）、`frames`≈
`held_ms`×帧率（< 6000，否则是帧数先到）、`intact=a/b`（b≈frames/8）、`rep_bands`（OSD 干扰越强越大）。

### `NAV2.LOG`（第 2 次插卡，只看 + Fn2）

安装：`verdict=HOOKED`、`cfg=19`、`page=0`、`pages=4`、`sel=3`、`fullsel=3`、**`fullval=1`**、
**`val=1`**、`tw=1694`、`keys=0`。
结束：`when=final`、`keys=1`、`pagesw=0`、`edits=0`、`page=0`、`ui=Interface`、`fullval=1`、`val=1`。

### `NAV3.LOG`（第 3 次插卡，什么都不按）

`when=final`、`keys=0`、`pagesw=0`、`edits=0`、`page=0`、`ui=Interface`、`fullval=1`、`val=1`、
**`held_ms≈60000`**、`verdict=HOOKED-THEN-RELEASED`。

---

## 6. 失败模式解码（拿 `NAV1.LOG` 对表）

下表每一行都**跑过**：`out/flight-2026-12-08/fault_modes.py` 把对应的那个键置 0（等价于真机上
该键的位没被识别），再走完全同样的 12 步。原始输出在 `out/flight-2026-12-08/fault_modes.log`。

| 结束日志长这样 | 离线复现（把哪个键弄坏） | 说明什么 |
|---|---|---|
| `cfg=19 pagesw=5 page=3 ui=Focus edits=2 keys=12` | 正常 | 按计划执行，卡上 `ACCENT=1` |
| `pagesw=4 page=0 ui=Interface keys=11` | `KEY_PREV=0` | **← 没被识别**：少 1 次事件，后面整体错位一页 |
| `pagesw=1 page=3 ui=Focus keys=8` | `KEY_NEXT=0` | **→ 没被识别**：4 次 `→` 全没计入，只有步 4 的 `←` 生效 |
| `pagesw=5 edits=0 keys=8`，卡上**没有** `NOVAUI.CFG` | `KEY_SET=0` | **SET 没被识别**（按了 4 次），值改不动 |
| `pagesw=5 edits=0 keys=10`，卡上**没有** `NOVAUI.CFG` | `KEY_DOWN=0` | **↓ 没被识别**（按了 2 次） |
| 只有 `when=install`、`keys=0` | `KEY_BACK=0` | 一直没释放（Fn2/AE-LOCK 都没识别）；等 60 秒再看一次 |
| `when=final` 且 `held_ms≈60000`，但你**按过** Fn2 | — | Fn2 没被识别，退出其实是超时（换 AE-LOCK 再试） |
| `cfg<19` | 截到 220 B → `cfg=13` | CFG 被截断/写短。**缺的键会静默回到默认值**（`KEY_PREV/NEXT` 默认 0、`HOLD` 默认 15000、`FRAMES` 默认 300），行为跟着变：本例翻页全废、强调色被多改一格成 `ACCENT=2` |
| 文件里出现 `LANG_IDX=1` | — | 页 1 的 `SET` 确认泄漏到持久设置（回归项，代码有"只有页 0 才落卡"的门禁） |

规律：`keys = 12 − 坏掉那个键按了几次`（`←`1 次 / `→`4 次 / `SET`4 次 / `↓`2 次 / `Fn2`1 次），
所以 `keys` 一少就能定位到是哪一键，再配合 `pagesw`/`edits` 分清"翻页坏"还是"改值坏"。

## 7. 离线预演怎么跑（可复现）

```bash
python out/flight-2026-12-08/predict_flight.py      # 读桌面卡包原文件，跑 12 步 + 两次插卡 + HOLD
python out/flight-2026-12-08/fault_modes.py         # 把一个键弄坏再跑一遍，给 §6 的表提供实测行
```

它做的事：unicorn 里装 `GX9LDR.BIN`，用卡上**原文件**的 `NOVAHOLD.CFG`/`NOVALANG.BIN`，
按真机实测掩码（`0x1000/0x10/0x40/0x20/0x80`）逐步按键，每一步都从 **RAM 符号**读活状态
（`ui_page` / `nav_mode` / `nav_edit_row` / `v_accent` / `v_lang`），最后读回写出的
`a:\NOVAUI.CFG`。输出见 `out/flight-2026-12-08/predict.log`。

顺带跑过的三个只读门禁（都 PASS）：

```bash
python port/gx9/navv3/test_navv3_pages.py      # 169 断言全过（§4 第 2 项的像素证据来自这里的 P4）
python port/gx9/hookdraw/verify_card_cfgs.py   # hookdraw 三张 bench 卡仍成立
python tests/test_card_package.py              # 桌上三个旧卡包与 out/ 产物仍一致
```

三者都是只读运行；第一个的原始输出留档在 `out/flight-2026-12-08/navv3_pages.log`。

---

## 8. 观察项（本轮**只记录不改**，都是离线可复现的）

### 8.1 改值状态下按 ← / → 会翻页（代码注释与实现不符）

`navanav.c:702-705` 的注释写 "`nav_page_step()` ignores them outside NAV"，但
`nav_page_step()`（`navanav.c:598-604`）没有任何模式判断，`ui_page_next/prev()`（`ui.c:225-239`）也没有。
`predict_flight.py` 的 probe 段实测：

```
start      : page=0 mode=NAV  sel=3 row=-1
after SET  : page=0 mode=EDIT sel=3 row=3
after RIGHT: page=1 mode=EDIT sel=0 row=3     ← 翻了页，而且 nav_edit_row 还停在 3（新页的行）
```

影响：改值态误按左右键会翻页，`nav_edit_row` 指向新页的**同一行号**（页 1 行 3 是
`Long Shtr NR`，页 0 行 3 是 `Accent colour`）；再按 `SET` 会确认到错误的行上 ——
因为 `nav_confirm_edit()` 有"只有页 0 才落卡"的门禁，**不会污染 `NOVAUI.CFG`**，但用户会看到
一次莫名的值变化。本轮剧本刻意不按左右键，`怎么用.txt` 里也写了警告。
建议（下一轮）：`nav_page_step()` 开头加 `if (nav_mode != MODE_NAV) return;`，并补一条回归断言。

### 8.2 第一次落盘把 `LANG_IDX=0` 写进文件，而页面当时显示的是 `English`（索引 1）

`entry()` 里 `nav_store_load()` 找不到 `NOVAUI.CFG` 时（`nav_store_stats[1] != 0`），页 0 保留
`ui.c` 自己的默认值（`v_lang=1`）；而退出时 `nav_store_save()` 写的是 **store** 的值（默认 0）。
结果：第 2 次插卡 `Language` 行会显示 `Auto (camera)`（离线实测 `v_lang` 1→0）。
不坏、不影响中文界面（`tw` 仍是 1694），但属于"文件里存的"和"屏幕上显示的"不一致。
`怎么用.txt` 里把它写成**预期现象**，避免用户以为是 bug。

### 8.3 OSD 叠层有量化指标了

`INTACT=1` + `REPAIR=1` 打开后，日志的 `intact=x/y` 与 `rep_bands=` 就是"相机改写我们冻结帧"
的次数与宽度。这一轮的期望不是"必须全 intact"（OSD 一定会动它），而是**拿到真机的实际比例**，
作为后续是否要加"局部重画/屏蔽 OSD"的输入。

---

## 9. 边界

- **没碰真机、没改源码**：`port/gx9/{navv2,navv3,novahold,hookdraw}` 90 分钟内无文件变动；
  只新增了 `out/flight-2026-12-08/`（CFG 源文件 + 两个预演脚本 + 三份日志）、桌面卡包、本文件。
- **HOLD 分支**离线能跑（注入 `clock`），但真机的 `held_ms` 绝对值与帧率只能上机看。
- 未覆盖（不在本轮范围）：`DISP`(0x800)、`PLAYBACK`(0x100) 等其他键；OSD 抑制本身；
  页 1..3 的行值是否真的写进相机（代码明确只进内存，本轮只验证"不污染持久设置"）。
