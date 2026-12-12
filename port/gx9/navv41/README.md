# navv41 — navv40 + “LUT 点不亮”的根因修复（P0/P1/P2）

> 2026-12-12 · 交付目录 `port/gx9/navv41/` · 发布物 `out/GX9LDR_NAVV41.BIN`
> 基线：**navv40 整目录复制**（`port/gx9/navv40` 一个字节都没改，构建对受保护树 + 44 个已发布 BIN
> 做前后 sha256 校验）。
> **真机未跑**：下面的结论来自离线验证（unicorn 逐字节 + 静态读 ELF/BIN + 对真机日志的字段级复现），
> 未证项见 §6。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| 这一版是什么？ | navv40 的**修复版**。navv40 的功能一件没少（胶卷页 / 首启调度日志 / 菜单级 OSD / 退出），修的是“LUT 根本没开”这个 P0，加上“挂 15 秒被踢出”的 P1，以及“915 条断言全绿却漏了它”的 P2。 |
| LUT 为什么没开？ | **CFG 只读了 511 字节**。卡上 `NOVAHOLD.CFG` 是 **616 B**，`cfgbuf[512]` 在第 511 字节截断，`AWAY=1` 在第 **529** 字节 —— 被静默丢掉。navv40 于是按 `AWAY=0` 跑，而“开机把表写进 section”只在 AWAY 分支里，`g_lut3d_on` 一直是 0，继电器跑 926 次、**一个字节都没写**（`apbl=0`）。真机日志的 `cfg=30` 就是这 30 个键。 |
| LUTSEL 为什么没读到？ | **读到了**（本盘的 `NOVAUI.CFG` 108 B，一次读完，`film_look_get()` 正常返回 4）。问题在于**根本没走到用它那一步**：`AWAY=0` 时不进安装期 arm，`film_look_get()` 只在“进胶片页”时才被调用，而 hw 日志里 `sel=8` 是用户用方向键从 4 挪到 8 的（`keys=17`）。所以 `lutsel=0` 不是读失败，是 **`lut3d_menu_apply()` 一次都没被调用**。 |
| `lutf=926 lutr=0` 怎么解释？ | relay 每次 apply 都进（`g_lut3d_frames++` 在最前面），但写 section 的三道门是 `probe_only / ready / on`；`on==0` → 直接 `bx` 到固件 apply，不写、不计数。 |
| 15 秒被踢出？ | `held_ms=15455` = `DEF_HOLD_MS(15000)` + 轮询粒度。预算**只在 AWAY=0 时生效** —— 同一个截断的第二个后果。释放后 funnel 4 字节被还原，载荷整体卸载，所以“再按 Fn2 进不去”是**释放**的必然结果（见 §3.2 的说明与断言）。 |
| 为什么 navv36 好、navv40 坏？ | navv36 的卡 **CFG 小于 512 B**，键没被截断，AWAY=1 读到了，`apbl=4213`。navv40 的卡多了 `LUTSEL`/`AUTOBACK`/`LUTPRE`/`OSDMENU`/`KEYPOLL` 等键，涨到 616 B —— 同一份代码，卡先越过了缓冲区。 |
| 这版改了什么？ | ① CFG 缓冲 **512 → 2048**；**截断不再等于“半张卡照跑”**：超长时 `cfgtrunc=1` + `cfglen=/cfgmax=` + **拒绝安装**（`why=0x29 cfgclip`）。② 开机点亮**不再只靠 AWAY**：`AWAY \|\| LUTARM`，而且**表不是前提**（`NOVALU<n>` → `NOVALUT` → 恒等表三档，记 `awaylutsrc=2/1/0`），`LUTHOOK=1` 的飞行不可能再“装上却关着”。③ `HOLDMAX=`（默认 1800000 = 30 分钟）取代硬上限 60 s，并修好 `HOLDMAX` 被 `HOLD` 前缀吃掉的解析次序。④ **`awaycfg=0/1` 无条件打印**（navv40 只在 AWAY 块里打 `away=`，被截断时整行消失，日志看起来和 AWAY=0 的卡一模一样）。⑤ 卡**瘦身到 310 B / 15 键**（只拼非默认值），对 1023 B 的卡策略留 3 倍余量。⑥ 新增**活性断言**：用真卡跑一趟，`apbl>0`、`luton=1`、section 的 729 节点逐字节等于所选 `NOVALU<n>.BIN`。 |
| AWAY=0 还是 navv40 吗？ | **是，逐字节**：`test_navv41_equiv.py` 用同样 14 个场景对**已发布 navv40 BIN** 比对（帧 / 整空间 store 审计 / 日志 / 固件补丁字 / 卡文件 / IO 计数），**182/182 通过**。所有新日志字段都挂在“这张卡没拼的键”或 AWAY 上。 |
| BIN | `out/GX9LDR_NAVV41.BIN`（**280 720 B** sealed，raw 280 680 + 40 B GX9S，sha256 `533624b6…3d426f6f`）；两次独立链接 + 两次封装逐字节相同。 |
| 断言多少条？ | **1 104 条**：静态 **84** + 卡自检 **57** + AWAY=0 等价 **182** + 胶片页 **315** + 合并 **227** + **活性 113** + 采样器 **126**。一条命令全跑完，任一条失败不出 BIN。 |

---

## 1. 卡（桌面，直接拷到 SD 卡根目录）

`GX9卡-navv41-胶卷/`（19 个文件，全 8.3 名，无子目录）：

| 文件 | 内容 |
|---|---|
| `GX9LDR.BIN` | `out/GX9LDR_NAVV41.BIN`（sealed） |
| `NOVAHOLD.CFG` | **310 B / 15 键**，只拼**与载荷默认值不同**的键：`AWAY=1 LUTHOOK=1 LUTARM=1 LUTSTR=4 LUTPRE=1 FRAMES=6000 HOLD=1800000 HOLDMAX=1800000 REAL=0 P9REAL=0 AWAYLOG=0 AWAYDOT=1 KEY_BACK=0x480 KEY_PREV=0x40 KEY_NEXT=0x20`。3 倍余量（1023 B 卡策略 / 2047 B 读缓冲） |
| `NOVAUI.CFG` | `LUTSTR=4` / `LUTSEL=4`（青橙 = 第 4 格；开机高亮它，**也是开机点亮的依据**） |
| `NOVALANG.BIN` | 语言包（80 736 B，与 navv39/navv40 **逐字节相同**：本版不新增字符串） |
| `NOVALUT.BIN` | 青橙表（与 `NOVALU4.BIN` 逐字节相同） |
| `NOVALU0..11.BIN` | 12 条胶片表（每条 2 948 B） |
| `NOVALU.TXT` | 12 个中文名，一行一个 |
| `怎么做.txt` | 上机步骤、日志读法、注意（含“卸载后要重新插卡”） |

**12 条 look**（格子顺序 = NOVALU 编号 = `CARD` 行号）：0 portra-400 / 1 portra-160 / 2 ektar-100 /
3 velvia-50 / **4 teal-orange（青橙，默认）** / 5 classic-chrome / 6 kodak-2383 / 7 eterna /
8 gold-200 / 9 pro-400h / 10 acros-100 / 11 mono-soft。

---

## 2. 根因：三个问题，一条证据链

### 2.1 真机日志先复现，再解释

```
frames=85 suppressed=84 passed=1 held_ms=15455 ...
luthook=1 lutst=0 luton=0 lutsel=0 lutcard=1 lutf=926 lutr=0 apbl=0 apfix=0
lutflags=0x07 lutmode=7 ... verdict=HOOKED-THEN-RELEASED
```

这份日志里有**三个相互否证**的事实，指向同一个原因：

1. `lutf=926` ⇒ 继电器装了、跑了 926 次；`apbl=0` ⇒ 一次也没写。说明 `g_lut3d_on==0`（写 section 的最后一道门）。
2. 日志里**没有 `away=` 块**（`awaystate/apass/asupp/awaylut/awaytap/...` 全都没有），而且
   `lutflags=0x07 lutmode=7` 是**常量分支**打的（AWAY=1 时才改成真读 section，并追加
   `lutunit/lutsig/lutshadow/lutnonce`）⇒ **`cfg.away == 0`**。
3. `cfg=30`（不是卡上的 42 个键）⇒ 读进来的文件**只有 30 个键**。

把这三条对上卡：`NOVAHOLD.CFG` **616 B**，`cfgbuf[512]` + `p_file_read(..., 511)` ⇒
**第 511 字节之后全丢**。逐字节算一下：`UNINSTALL` 在第 494–505 字节（第 30 个键），`FUSE` 506、
`SAFE` 513、`IDGATE` 520、**`AWAY=1` 529**、`AWAYDB` 536、`AWAYBOTH` 545、`AWAYLOG` 556、
`AWAYDOT` 566、`KEYPOLL` 576、`AUTOBACK` 586、`LUTPRE` 597、`OSDMENU` 606。
**`cfg=30` 与“截在 511”精确吻合。**

> 这不是推断：把 navv40 的已发布 BIN 放进 unicorn，喂**那张真卡的 616 B CFG**，跑出来的日志与真机
> 字段级一致（`cfg=30`、无 away 块、`luthook=1 lutcard=1 luton=0 lutsel=0 apbl=0`、
> `lutflags=0x07 lutmode=7`）。`test_navv41_live.py` 的 L8 组把这条 A/B 固化成了断言。

### 2.2 navv36 为什么好

navv36 的卡 CFG 小于 512 B（键少：没有 `LUTSEL/LUTPRE/OSDMENU/AUTOBACK/KEYPOLL`），
一次读完、`AWAY=1` 生效、安装期 `lut3d_menu_apply(1,1)` 跑到，于是 `apbl=4213`。
**代码没坏，是卡先越过了缓冲区。**

### 2.3 还有两条“同类但独立”的变暗路径（都已修）

| 路径 | navv40 的行为 | 为什么危险 |
|---|---|---|
| 卡上只有 `NOVALU<n>.BIN`、没有 `NOVALUT.BIN` | arm 的前置是 `lut3d_card_ok()`（= `NOVALUT.BIN` 校验通过），于是**整块跳过** | 用户按说明书只放单条表 → 又不亮，且日志只写 `awaylut=0` |
| 卡上没有任何表 | 同上，跳过 | `LUTHOOK=1` 等于空转 |

### 2.4 LUTSEL 到底有没有读到

**读到了**。`film_look_get()` → `film_cfg_read_look()` 读 `a:\NOVAUI.CFG`（108 B），
`line_key()` 认识 `LUTSEL`，`parse_look()` 接受 0..11。navv39 的胶片页测试（315 条）里
“重启后按 LUTSEL=n 点亮”一直是绿的。本盘 hw 日志里 `sel=8` 与 `LUTSEL=4` 的差别来自
**用户在页面上按了方向键**（`keys=17`），不是解析失败。
真正的问题是：**`AWAY=0` 时不进安装期 arm**，而胶片页只有被打开才同步高亮 → `lut3d_menu_apply()`
一次都没被调用，所以 `lutsel=0`（这个字段是“menu_apply 用过的 sel”，不是“卡上写的 LUTSEL”）。

---

## 3. 三件事怎么修的

### 3.1 P0 让 LUT 开起来

1. **缓冲区**：`cfgbuf[512] → cfgbuf[2048]`；`cfg_take()` 在 `n >= 2047` 时置 `cfg.trunc`，
   日志打 **`cfgtrunc=1` + `cfglen=` + `cfgmax=`**，并且 **`gate_eval()` 直接拒绝**
   （`verdict=REFUSE refuse=cfgclip why=0x29`）—— 半张卡不是配置，静默按默认值跑正是 2026-12-12
   丢了 926 次 LUT 的原因。卡侧另设 1023 B 策略上限（`port/gx9/check_card_cfg.py`，原 512 B）。
2. **点亮不再以 `AWAY` 为唯一条件**：`if ((cfg.away || cfg.lutarm) && !cfg.lutprobe && st.lutinst)`。
   `LUTARM=1` 是 navv41 新增键（默认 0，所以 AWAY=0 的等价性一分不差），交付卡上拼了它 ——
   **双点火**：AWAY 再丢一次，LUT 仍然亮。
3. **表不是前提**：三档依次尝试，最后一档一定成功（`lut3d_menu_apply(1u,0u)` = 恒等表，
   flags 0x07 / mode 7 照写，`apbl` 照样涨）：
   | `awaylutsrc=` | 用的表 | 触发条件 |
   |---|---|---|
   | 2 | `NOVAUI.CFG` 的 `LUTSEL=n` → `NOVALU<n>.BIN` | 卡上有这条 look |
   | 1 | `a:\NOVALUT.BIN` | 没有可用的 LUTSEL（无文件/坏文件/无 NOVAUI.CFG） |
   | 0 | 恒等表（sel 0） | 卡上一条表都没有 |

   **契约**：`LUTHOOK=1` 的飞行不可能“装上了却关着”。`luton=0` 只会出现在两种合法情况：
   `LUTPROBE=1`（观察模式，本来就不许写）或钩子没装上（`lutst=0x6x`）。
4. 日志新增 `awaylutsrc=`：**“这张画面来自哪个文件”**从此可直接回答（navv40 答不出）。
5. 日志新增 **`awaycfg=`（无条件）**：`cfg.away` 的真值每趟都打。navv40 只在 AWAY 块里打 `away=`，
   被截断时那个块整块消失，日志与“一张 AWAY=0 的卡”无法区分 —— 这正是这次事故最误导人的地方。

### 3.2 P1 把“自动踢出”改掉

- `held_ms=15455` 的 15 s 是 `DEF_HOLD_MS`，**只在 AWAY=0 生效**；AWAY=1 本来没有预算。
  截断一修，这条自动消失。
- **上限**：`MAX_HOLD_MS=60000` 不再用于 `HOLD=`；`HOLD=` 现在按 `HOLD_CEIL_MS=86400000`（24 h）
  解析，并被 **`HOLDMAX=`（默认 1800000 = 30 min）** 夹住。`HOLDMAX` 必须在 `HOLD` **之前**测
  —— `key_match()` 是前缀匹配，navv40 里 `HOLDMAX=1800000` 会被当成 `HOLD` 行、值解析成
  `MAX=...` 而失败、整行被跳过（这就是“60 s 政策”活下来的原因）。测试 S8 组用“不得有前缀遮蔽”
  的规则把这一类错误彻底封住。
- **释放就是卸载**：`nova_release_finish()` 还原 funnel 4 字节，交换钩子随之消失 ——
  “再按 Fn2 进不去”是**释放**的必然结果，不是第二个 bug。所以：
  - AWAY=1 的卡**没有预算**，菜单一直挂着，只有操作员主动退出（Fn2 长按 2 s / SET 在 Exit NOVA 行）；
  - 菜单开→关（点按 Fn2）**不是释放**，可以无限次进出（L7 组连续 3 轮断言）；
  - 一旦真的释放（长按/退出/拔卡），本次开机就不再进菜单，**要重新插卡或重新开机** ——
    这条写进了卡上的 `怎么做.txt`、README §3.3 和报告。

### 3.3 P2 断言要能抓住这类回归

navv40 的 915 条断言为什么全绿还漏了？因为它们**没有一条**做这两件事：
(a) 把**真正发出去的那张卡**（19 个文件、616 B 的 CFG）喂给机器；
(b) 问一句“**section 里真的有字节被写进去吗**”。

navv41 新增：

- **`test_navv41_live.py`（113 条）—— 活性断言**。核心三段：
  1. L1/L2：真卡跑起来 → `cfg=45`、`cfgtrunc` 缺席、`away=1`、`luton=1 lutsel=1`、
     `lut3d_menu_state(on)=1`、section 的 2916 节点 == `NOVALU4.BIN`；
  2. L3：**真的走一次继电器**（`blx` 到 trampoline、LR=0x0403F322）→ `apbl` 0→1、连打 6 次 → 6，
     section 仍是所选表；错误 LR（0x0403E07A）只涨 `apfix` 不涨 `apbl`；
  3. L4：操作员路径（Fn2→右翻到第 6 页→RIGHT→SET）→ 两个 live section 都换成第 5 格、
     `NOVAUI.CFG` 写 `LUTSEL=5`、离开菜单后仍然保持；再打一次 apply 仍是第 5 格。
- **A/B 反证**（L8）：`cardconf/navv40-card.cfg` 是真机那张 616 B 的卡。navv40 读它 → `cfg=30`、
  无 away 块、`luton=0 lutsel=0`、打 6 次 apply `apbl` 仍是 0（**真机日志的原样复现**）；
  navv41 读同一个文件 → `cfg=42`、`away=1`、`awaylutsrc=2`、`apbl>0`。
  **同一张卡、两个载荷、两种结果** —— 根因闭环。
- **`check_navv41.py` S8 组（15 条静态断言）**：解析链里**任何键字面量都不得被更早的前缀吞掉**
  （这条直接抓住 `HOLDMAX` vs `HOLD`）；交付卡的 45 个键**逐个按 `key_match` 的语义**验证“识别为它
  自己”；`cfgbuf[2048]`、`cfgtrunc`、`DEF_HOLDMAX_MS`、`HOLD_CEIL_MS`、arm 门、三档表都在。

---

## 4. 构建与验证（一条命令）

```sh
cd port/gx9/navv41 && sh build_navv41.sh
```

顺序：静态字段检查 → 编排 35 个对象 → 链接（两次逐字节比对）→ 封装 GX9S → 语言包（钉 sha256）
→ 发布 BIN → 写桌面卡（19 文件全覆盖校验）→ **卡自检 63** → 烘表自检 → **静态 89** →
**AWAY=0 等价 196** → **胶片页 315** → **合并 227** → **活性 119** → **采样器 126** →
受保护树/44 个 BIN 前后 sha256 复核。

任一条失败不出 BIN。

---

## 5. 验证清单（本轮新增/变更的部分）

| 组 | 条数 | 量的是什么 |
|---|---|---|
| S8（`check_navv41.py`） | 20 | CFG 解析链 vs 交付卡：无前缀遮蔽、15 键逐个识别、2048 缓冲、`cfgtrunc/cfglen/cfgmax`、`WHY_CFGCLIP` 拒绝门、`awaycfg=` 无条件、`DEF_HOLDMAX_MS/HOLD_CEIL_MS`、arm 门 `(AWAY \|\| LUTARM)`、三档表 |
| L（`test_navv41_live.py`） | **119** | 真卡整卡读入（`cfg=15`、`awaycfg=1`）/ 引擎点亮（`luton=1`、`awaylutsrc=2`、section==`NOVALU4.BIN`）/ **relay 真写**（`apbl` 0→1→6，错误 LR 不涨 `apbl`）/ 操作员 SET 路径 / 三档表 / **20 分钟不释放** / 菜单反复进出 / 释放的终局 / **navv40 A/B 复现** / 超长 CFG **拒绝安装**（`cfgclip`）/ 等价性负向（AWAY=0+LUTARM=0 不点亮） |
| R4（`test_navv41_merge.py`） | 3 | “没有可读表”不再等于“没有 LUT”：`awaylut=1`、`awaylutsrc=0`、`awaylutw=0` |
| B（`test_navv41_merge.py`） | 2 | navv41 与 navv40 的镜像不同，且差距 < 8 KiB（是修复不是重写） |

继承的套件全部照跑并全绿：静态 69 + 新增 S8 20 = **89**；卡自检 **63**；等价 **196**（对 **navv40**，
含 14 条“只多 `awaycfg=` 这一个 token”的定向断言）；胶片页 **315**；合并 **227**；采样器 **126**；
活性 **119**。**合计 1 135 条**。

### 5.1 逐条对应验收要求

| 要求 | 证据 |
|---|---|
| 1. `AWAY=0` 与 navv40 逐字节等价 | `test_navv41_equiv.py` 182/182（14 场景 × 13 项：帧、日志掩码、补丁字、整空间 store 审计、卡文件、IO 计数…） |
| 2. AWAY=1 会话（含胶片页选表）后 `apbl>0`、`luton=1`、section 729 节点 == `NOVALU<n>.BIN` | L2/L3/L4（boot 后 == `NOVALU4.BIN`；SET 后 == `NOVALU5.BIN`；`apbl` 0→1→6） |
| 3. 没有 `NOVAUI.CFG` 时默认 `on=1` 且用 `NOVALUT.BIN` | L5 第 1 段（`awaylutsrc=1`、section==`NOVALUT.BIN`、`apbl>0`） |
| 4. `NOVAUI.CFG` 有 `LUTSEL=4` 时选第 4 张 | L2/L4（`awaylutsrc=2`、section==`NOVALU4.BIN`）、胶片页 G5b 的 0/6/11 三例 |
| 5. 挂菜单 20 分钟不自动释放 | L6（20×60 s 假时钟；`released` 缺席、`awaystate=menu`、`held_ms=1200000`、LUT 仍亮） |
| 5b. 卡上 CFG ≤ 1023 B（越短越好） | 交付卡 **310 B / 15 键**（C 组 3 条 + S8 2 条 + 卡自检 2 条） |
| 5c. CFG 超限必须**报错并拒绝安装**，不能静默截断 | L9（2713 B 卡 → `cfgtrunc=1`、`cfglen=2047 cfgmax=2047`、`REFUSE why=0x29 refuse=cfgclip`、funnel 未补、section 未写） |
| 5d. 日志里能看出 `awaycfg` 的真值 | L1（`awaycfg=1`）、L10（`awaycfg=0` 且没有 away 块） |
| 6. 胶片页几何/换表/持久化不回归 | `test_navv41_grid.py` 315/315 |

---

## 6. 未证 / 限制（**真机未跑**）

1. **真机一次都没跑**。所有结论来自：离线 unicorn 逐字节、静态读 ELF/BIN、以及对 2026-12-12 真机日志
   的**字段级复现**（同 BIN + 同卡 ⇒ 同日志形状）。下一张卡要看的就是 §7 的四个数。
2. **`cfg=45` 是否在真机上成立**：离线用同一份 604 B 文件成立。若真机日志仍是 `cfg=30` 或出现
   `cfgtrunc=1`，说明文件系统返回了不同的字节数 —— 那时 `cfgtrunc=1` 会直接指出来（不再静默）。
3. **`apbl>0` 的真机数值不知**：可能是每次 apply 一次。离线连打 6 次 = 6。
4. **`LUTARM` 的第二点火**：只在离线证明“AWAY=0 + `LUTARM=1` 会 arm”。真机上 `LUTARM=1` 的卡
   与 `AWAY=1` 的卡效果应相同（两条路都 arm 一次，第二次是幂等覆盖）。
5. **菜单 20 分钟**：用假时钟模拟（`p_ticks` 的调用点在 hook 与 task 里），真机挂机 20 分钟未测。
6. 胶片页几何/烘表/名字算法沿用 navv39/navv40 的结论（见 `navv40/README.md` §2.3），本版未改。
7. `HOLDMAX` 的上限 24 h 只是解析器边界，不是产品承诺。

---

## 7. 上机先看这四个数

日志在卡根 `a:\NOVAHOLD.LOG`（最多四份轮转）：

| 字段 | 期望 | 含义 |
|---|---|---|
| `cfg=` | **45**（navv40 卡的 42） | 整张卡被读完 |
| `cfgtrunc=` | **缺席** | 没有截断 |
| `awaylutsrc=` | **2** | 用的是 `NOVAUI.CFG` 指的第 4 张（青橙） |
| `apbl=` | **> 0** | section 真的被写了（navv40 这里是 0） |

再加 `luton=1`、`lutw=4`、`verdict=HOOKED`、`awaystate=pass`。

---

## 8. 产物

| 文件 | 说明 |
|---|---|
| `port/gx9/navv41/` | 源码 + 构建 + 六个测试套件 + 卡配置存根（`cardconf/`）+ 说明 |
| `out/GX9LDR_NAVV41.BIN` | 交付 BIN（sealed） |
| `out/NOVALANG_NAVV41.BIN` | 语言包（与 navv39/navv40 逐字节相同） |
| `~/Desktop/GX9卡-navv41-胶卷/` | 19 个文件的卡 |
| `reports/navv41-2026-12-12.md` | 本轮报告 |

---

## 9. 相对 navv40 的改动文件

| 文件 | 状态 |
|---|---|
| `navanav.c` | CFG 缓冲 512→2048、`cfg_take/cfgtrunc`、`HOLDMAX/LUTARM` 解析（含 `HOLDMAX` 前置于 `HOLD`）、`HOLD_CEIL_MS` 夹取、安装期三档 arm（`awaylutsrc`）、日志新增 `cfgtrunc/holdmax/lutarm/awaylutsrc/holdms`、beacon 自称 `NAVV41` |
| `test_navv41_live.py` | **新增**：113 条活性断言（真卡 + relay 真写 + A/B 反证） |
| `check_navv41.py` | **新增 S8 组**（15 条）：解析链前缀遮蔽、交付卡逐键识别、缓冲/上限/arm 门 |
| `check_cfg_navv41.py` | 卡的检查器：上限 512→2048、补 `LUTPRE/AUTOBACK/OSDMENU/LOOKBADGE/LUTARM/HOLDMAX`、新增 `--profile film` |
| `mk_cards_navv41.py` | 新卡 CFG（关键键前置 + `HOLDMAX/HOLD/LUTARM`）、`cardconf/` 存根、HOWTO 重写（含“卸载后要重新插卡”） |
| `build_navv41.sh` | 父本改 navv40；受保护树加 `navv40`；先发布+写卡再跑套件（活性套件要用真卡）；新增活性套件 |
| `test_navv41_equiv.py` | 父本 navv40（BIN + nm） |
| `test_navv41_merge.py` | R4 改为新契约、B 组改为“不同但接近”、`--bin40` |
| `navv41_harness.py` / `navv41_osd_harness.py` / `quick_build.sh` | 改名（内容仅身份） |
| `README.md` / `cardconf/*.cfg` | 本文；`navv40-card.cfg` = 真机那张 616 B 卡（A/B 固件） |

| `port/gx9/check_card_cfg.py`（共享） | 卡策略上限 **512 → 1023 B**（按 lead 复核要求；只放宽、不收紧，其他卡包的卡不受影响），报错文案改成“载荷读缓冲 2048 B / navv41 超限会拒绝安装并打 cfgtrunc” |

**未改**：`navv40` 及更早的所有目录、`repo/`、`_todo.json`、`CURRENT.md`、其他卡包、`verify_all.sh`
（构建对它们做前后 sha256 复核，任一变化即拒绝发布）。
