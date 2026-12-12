# 换表测试卡：真 look + 可观测量（三张表 / 三张卡 / 6 步）

> 2026-12-12 · 交付：桌面 `GX9卡-换表测试-1反相`、`-2红蓝`、`-3纯绿`（各 5 个文件，8.3 安全名，无子目录）
> 生成物：`out/lut-observe/`（`gen_tables.py` 造表、`mk_cards_lut_observe.py` 造卡、`verify.json`、
> `cards.json`、`previews/`、`looks/`、`expected-*.png`）
> 载荷：**navv34**（`out/GX9LDR_NAVV34.BIN`，270 824 B，sha256 `ac918b7d…a6320`）——**2026-12-12 真机上唯一跑过的那一版**
> 基线说明：`port/gx9/navv36` 目录存在但**没有构建产物**（`out/GX9LDR_NAVV36.BIN` 在写本报告时仍不存在，
> 18:58 只产出了语言包），所以按任务约定**用 navv34 当基线**。据其源码，navv36 = navv34 的按键采样器 + navv35 的首开 LUT
> 修复（目录里的 README 还是 navv34 的副本、没更新）；等它发布后三张卡只需换 `GX9LDR.BIN`（§9）。**本报告没有一行是上机结论；真机未跑。**

---

## 0. 一页纸（回答 lead 的三个问题）

| 问题 | 答案 | 级 |
|---|---|---|
| **三张表能不能造出来？** | **能，而且造出来了**：`NOVALUT.BIN`（反相，基准）/ `NOVALU0.BIN`（R↔B 互换）/ `NOVALU1.BIN`（只留 G），各 2 948 B，各自 serial 不同（`0xEC5D4FC7` / `0xEDB4C1FB` / `0xAEFE0546`）。**反相表的 2 916 字节节点区与真机验过的那张表逐字节相同**（节点区 sha256 `c74f5dec…`）；三张表的 729 个节点都被独立复算过，**最大误差 0 LSB**。 | A |
| **卡是“一张切三档”还是“三张卡”？** | **三张卡**。`LUTSLOT`（槽位选择 + Looks 页 “LUT slot” 行）是 **navv32/33** 才有的；navv34/35/36 都从 navv31 分叉，**源码里没有 `lutslot`、发布的 navv34 BIN 里连这个字符串都搜不到**。navv33 有槽位却**没有** navv34 的按键快采样、也**没有** navv35/36 的首开 LUT 修复，用它做菜单切档在直通里大概率按不出菜单。所以三张卡的**载荷、CFG、语言包逐字节相同**；载荷真正读的那个 2 948 B 文件只有 `NOVALUT.BIN` 不同（`怎么做.txt` 是给人看的，各卡各写各的，载荷不读它）。 | A |
| **用户几步能验完？** | **6 步**（3 次开机 + 1 次菜单 + 1 行报告；每步一个动作，见 §6 与卡上的 `怎么做.txt`）。最少 4 步就能回答“换表到底换没换”（3 次开机 + 报告）；第 ⑤ 步顺手回答“强度档会不会真的变”。 | A |
| 强度档能验吗？ | 能，且**同一张卡**就能验：Fn2 进菜单后直接落在第 6 页 Looks、第 3 行 “LUT strength”（CFG 里 `PAGE=6 SEL=2`），100%→0% 确认，画面应恢复原样。离线已证明这一行会把 section 换成 **100/50/0% 的混合表**、签名换成 rung 专用值、并在 `a:\NOVAUI.CFG` 写下 `LUTSTR=n`（§5.3）。 | A |
| 上机了吗？ | **没有。** 全部结论来自桌面工具链、源码与真 BIN 的 unicorn 飞行（45/45 断言）。上机判据与“没变化怎么办”见 §6/§7。 | 未证 |

---

## 1. 为什么是三张卡（不是一张卡切三档）

### 1.1 代码与 BIN 两层证据

| 版本 | 来源（README 自述） | `lutslot` 相关符号 | `KEYPOLL` 快采样 | 首开 LUT nonce |
|---|---|---:|---:|---:|
| navv32 / navv33 | navv31 + AWAY + **LUTSLOT** | **11**（`port/gx9/navv33/lut_hook.c`） | 0 | 0 |
| **navv34**（本卡） | navv31 + **直通按键快采样** | **0** | 有（`away_kp_sample`） | 0 |
| navv35 | navv31 + 首开 LUT 修复 | 0 | 0 | 有（`lut3d_set_nonce`） |
| navv36 | navv34 + 首开 LUT 修复（据源码；README 未更新） | 0 | 有 | 有（**尚未构建**） |

- `grep -c lutslot port/gx9/navv34/lut_hook.c port/gx9/navv34/navanav.c` → **0 / 0**；navv35、navv36 同样为 0。
- 直接查发布的载荷：`b"lutslot" in out/GX9LDR_NAVV34.BIN` → **False**（同一份 BIN 里 `lutcard=` 是 `True`，
  说明这是“这一版没有这个功能”，不是搜错字符串）。
- navv34 的 CFG 检查器也**不认**这个键：`port/gx9/navv34/check_cfg_navv34.py` 的 `KNOWN` 集合里没有
  `LUTSLOT`，写了会被判成“卡上有一个载荷不解析的开关”而 FAIL。所以本卡**故意不写 `LUTSLOT=0`**——
  一张卡上一个被静默忽略的开关，正是这个项目的卡检查器要挡的东西。

### 1.2 为什么不用 navv33 拼“一张卡切三档”

navv33 的 `GX9卡-LUT总卡` 确实是一张卡三个槽（`NOVALUT/NOVALU0/NOVALU1` + `LUTSLOT=0`），但它缺两样
**本实验仰赖的东西**：

1. **直通里没有 5 ms 按键采样**。navv34 的报告（`reports/navv34-2026-12-12.md` §2.3 R2）已经证明：
   AWAY 直通下相机固件自己的 UI 任务活着、会吃掉同一个键字，navv31/33 那种“每帧一采”的点按会被漏掉。
   navv33 上按 Fn2 大概率进不了菜单 → 槽位根本切不了。
2. **没有首开 LUT nonce**（navv35 的 F1）：固定 serial 的表一旦被固件认为“已装过”，上传就被门闸丢掉。
   而“换槽位”恰恰要求固件每次都重新上传。

两个修复不在同一版里；本任务**不许改 `port/gx9/**`**，所以不造新载荷。结论：**三张卡，换卡即换表**。

---

## 2. 三张表怎么造的（同一张源图、同一套几何、同一个转换器）

### 2.1 三个传输函数（全部是 RGB 上的仿射变换）

| 表 | 文件 | 传输函数 | 在 YCbCr 里是什么 | 画面应该变成 |
|---|---|---|---|---|
| L1 基准 | `NOVALUT.BIN` | `RGB → YCbCr → Y'=252-Y（Cb/Cr 不动） → RGB` | 纯亮度反相（可分离、仿射） | **整幅负片**：白变黑、黑变白；色相不变（红仍是红，只是明暗翻转） |
| L2 | `NOVALU0.BIN` | `RGB' = (B, G, R)` | R/B 两轴互换 | **蓝→红、红→蓝**，绿基本不动 |
| L3 | `NOVALU1.BIN` | `RGB' = (0, G, 0)` | 投影到 G 轴（另两轴归零） | **整幅只剩绿色** |

三个都是**仿射**的，这一点不是巧合，是这个实验成立的根据：

- **插值不引入误差**：三线性插值对仿射表在格点之间是精确的，所以“表是什么，画面就是什么”，
  不需要为插值算法（三线性/tetrahedral）辩论；
- **色域外可以精确延拓**：BT.601 全范围的 729 个 YCbCr 格点里有 **608 个在 RGB 色域外**。
  仿射映射在色域外的*线性延拓*是唯一确定的，所以 729 个节点全部有数学定义、不是编出来的。

### 2.2 怎么生成（任务要求的工具链）

1. `out/lut-observe/gen_tables.py` 用**同一份恒等 33³ 几何**写出三个标准 `.cube`
   （`out/lut-observe/looks/look-1-invert.cube` 等，`TITLE/LUT_3D_SIZE 33/DOMAIN 0..1`）。
2. 逐个交给项目自己的转换器，参数显式：
   ```
   python tools/cube2novalut.py looks/look-1-invert.cube -o NOVALUT.BIN --gamut extend --title "…"
   ```
   **为什么 `--gamut extend` 而不是 auto**：auto 对非无彩色的 cube 会选 `delta`，而 `delta` 把
   “clamp 后的色差”加回未 clamp 的节点色，色域外节点会留下残差；对仿射 look，线性外插（extend）
   才与传输函数**在全部 729 个节点上完全相等**。反相档的等价性由 `cube2novalut.py --selftest` 的
   既有断言背书（`invert 33^3 --gamut extend reproduces mk_invert_lut's table exactly`）。
3. 序列号用转换器的**内容哈希**（`serial = SHA-256(节点区)[:4]`），三张表因此天然不同：
   固件在“签名变了”时才重传，这是换表能被看见的前提之一。

### 2.3 校验（`gen_tables.py`，60 条，0 失败）

| 检查 | 结果 |
|---|---|
| 容器：2 948 B / `NVLUTBIN` / v1 / hdr 32 / 729 节点 / mode 7 / flags 7 / CRC32 覆盖 0x20..0xB83 / 每个 u16 在范围内 | 三张全过 |
| **节点顺序**用另一个程序重读：`out/lut-jpeg-test/mk_invert_lut.py` 的 `unpack()`→`pack()` 复现节点区 | 三张全过（“two different programs, same bytes”） |
| **逐节点解析复算**：格点→RGB（BT.601）→传输函数→NOVA `cube.c` 整数 YCbCr→6 bit，与文件里的 729 个节点比 | **最大误差 0 LSB，729/729 精确**（三张都是） |
| 反相表 == 真机验过的那张表（`out/lut-jpeg-test/NOVALUT.BIN`） | **节点区逐字节相同**（`sha256 c74f5dec…` 前缀一致），但 serial 由 `0x5449564E` 变成 `0xEC5D4FC7`（**故意换签名**，否则固件门闸会认为“已装过”而丢弃） |
| 三张表两两不同 | 729 / 729 / 728 个节点不同；三个 serial 互不相同 |
| 预览（见 §3）在源图上确实变了 / 彼此不同 / 强度阶梯单调 | 全过（数值见 §3.3） |

产物指纹：

| 文件 | 字节 | serial | CRC32 | sha256 |
|---|---:|---|---|---|
| `NOVALUT.BIN` | 2948 | `0xEC5D4FC7` | `0xE24E30EC` | `f1475403a7d0c1e7…` |
| `NOVALU0.BIN` | 2948 | `0xEDB4C1FB` | `0xF11FADC5` | `3d3a674a1d047d43…` |
| `NOVALU1.BIN` | 2948 | `0xAEFE0546` | `0x2B96693D` | `f4bc861cba48c5cd…` |

---

## 3. “一眼可辨”的数值证据

### 3.1 同一张源图

- **真机彩照**：`out/lut-jpeg-test/photos/control_1.png`（900×675，2026-12-12 那次 LUT 实验拍的那张
  桌面照片，蓝屏 + 米色墙 + 白纸/红章）。三张表的预览都用它，所以操作者在相机里看到的应当就是这三张图之一。
- **色卡**：`out/lut-observe/source-chart.png`（6 块纯色，用来给下面的表提供精确数字）。

### 3.2 色卡数字（输入 → 三张表的输出，RGB 8 bit）

| 输入色 | ①反相 | ②R↔B | ③只留 G |
|---|---|---|---|
| SKY (90,150,220) | (62,122,192) | **(221,150,91)** 蓝→橙红 | (1,151,0) |
| RED (200,40,40) | (255,116,116) | **(39,40,198)** 红→蓝 | (1,40,1) |
| GREEN (40,150,60) | (78,188,98) | (60,150,38) | (0,150,0) |
| WHITE (245,245,245) | **(9,9,9)** 白→黑 | (243,243,243) | (0,244,0) |
| BLACK (18,18,18) | **(234,234,234)** 黑→白 | (18,18,18) | (2,18,0) |
| SKIN (222,174,140) | (105,57,23) | (138,174,221) | (0,174,0) |

断言（`gen_tables.py` 每块色都逐条查过）：反相档 `Y'≈252-Y`（检查容差 ±16，实测最大偏差 4）；
换红蓝档 `R'≈B、B'≈R`（±14 内）；只留绿档 `R'≤8、B'≤8`，且每块都保留 G。

### 3.3 预览（what the camera should show）

![三张表的预期画面](../out/lut-observe/expected-3up.png)

![色卡上的三种效果](../out/lut-observe/expected-chart-3up.png)

![强度阶梯：100% / 50% / 0%](../out/lut-observe/expected-strength.png)

| 度量（对 900×675 源照片，逐像素平均绝对差 /255） | 值 |
|---|---|
| 反相 vs 源 | **119.2** |
| 红蓝 vs 源 | **27.0** |
| 只留绿 vs 源 | **55.3** |
| 反相 vs 红蓝 / 反相 vs 绿 / 红蓝 vs 绿 | 127.6 / 157.4 / 55.3 |
| 强度阶梯（反相表 100/75/50/25/0%） | **119.2 / 89.2 / 60.5 / 30.2 / 0.0** |

预览是把**量化后的 729 节点**按 9³ 三线性（32 码步进、最后一段 224→255 单列、节点值还原为 `4×v6`）
推到图像上的结果，所以它就是固件应当算出来的样子（仿射表下与插值算法无关）。

---

## 4. 卡的内容

### 4.1 三张卡（桌面）

| 卡 | `NOVALUT.BIN` 的内容 | 应该看到 |
|---|---|---|
| `GX9卡-换表测试-1反相` | 反相（`Y'=252-Y`），基准 | 整幅负片：白纸变黑、黑字变白 |
| `GX9卡-换表测试-2红蓝` | `RGB'=(B,G,R)` | 蓝变红、红变蓝 |
| `GX9卡-换表测试-3纯绿` | `RGB'=(0,G,0)` | 整幅只剩绿色 |

每张卡 5 个文件（无子目录、8.3 名）：`GX9LDR.BIN` 270 824 B、`NOVAHOLD.CFG` 458 B、`NOVALUT.BIN`
2 948 B、`NOVALANG.BIN` 75 008 B、`怎么做.txt`。载荷与语言包三张**逐字节相同**
（`ac918b7d…a6320` / `7a5365dd…fc1f`）。

### 4.2 CFG（三张卡逐字节相同，sha256 `912c992e055da5bb…`）

```
HOOK=1 PROBE=0 FRAMES=6000 OSDOFF=1 MUTEKEY=0 REAL=0 P9REAL=0 P9L1=1 P23L1=1 P0L1=1
KEYADDR=0x062191A8
KEY_UP=0x08 KEY_PREV=0x40 KEY_DOWN=0x10 KEY_NEXT=0x20 KEY_SET=0x1000 KEY_BACK=0x480   ← 六个键位
UIHOOK=0 LUTPROBE=0 LUTHOOK=1 LUTSTR=4 L1A2STEP=0 WHITELIST_STRICT=0
SUBMIT_GUARD=0 GUARD_WIN=1 GUARD_MEASURE=0 PSTYLE_PROBE=0 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0
UNINSTALL=0 FUSE=0 SAFE=1 IDGATE=1
AWAY=1 AWAYDOT=1 AWAYDB=0 AWAYBOTH=1 AWAYLOG=1 KEYPOLL=5
PAGE=6 SEL=2
```

三处判断：

- **`LUTSLOT=0` 没写**：navv34 不解析（§1.1）。任务给的六键位 + 五个开关都在，`LUTSTR=4`=100%。
- **`PAGE=6 SEL=2`**：navv34 支持（`navanav.c:4014/4016`），作用是**进菜单就落在 Looks 页、
  “LUT strength” 行**，把第 ⑤ 步从“翻 6 页找一行”降到“进去就在”。它不影响取景画面。
- **`AWAYDOT=1`**：右上角 2×2 品红点，是“载荷到底跑没跑”的判据（navv35 的 F4 用法）。

### 4.3 卡检查器

每张卡都跑了 `port/gx9/navv34/check_cfg_navv34.py`：

| 卡 | 无 profile | `--profile lut` |
|---|---|---|
| 1反相 / 2红蓝 / 3纯绿 | PASS | **PASS -- NOVAHOLD.CFG is a valid navv34 card (lut)** |

检查器覆盖：每一行都是 `KEY=VALUE`、键全部是这一版解析的（打错一个键 = FAIL）、值在 payload
强制的范围内、`KEYADDR` 与六个键位是实测字、`LUTSTR/KEYPOLL/AWAY/AWAYBOTH/AWAYLOG` 等要等于
这一版契约的值、CFG ≤ 512 B（实测 458 B）。

---

## 5. 离线证据：真 BIN 上的三张卡（45/45 断言）

`mk_cards_lut_observe.py` 把每张卡的 CFG + 那张表一起喂给 **navv34 的 unicorn 机器**
（`port/gx9/navv34/navv34_harness.py`，脚本只读、不写 `port/gx9/**`），跑真 BIN。

### 5.1 每张卡（12 条 × 3）

| 断言 | 结果 |
|---|---|
| `verdict=HOOKED`、`away=1 awaystate=pass`、`awaylut=1`、`lutcard=1`、`lutstr=4`、`awaydot=1` | 三张卡全过 |
| **图像 section 里的 2 916 字节节点区 == 这张卡自己的表** | 三张卡全过（这是“换表”在载荷层的直接证据） |
| **section 的 8 字节签名 == 这张卡 serial 推出的签名** | ①`c7 4f 5d 4c ec 58 33 4c` ②`fb c1 b4 4c ed 58 33 4c` ③`46 05 fe 4c ae 58 33 4c` |
| 段头 `flags=0x07 mode=7`（LUT 开、用卡表） | 全过 |
| 开机**不会**凭空造 `a:\NOVAUI.CFG`（强度只在确认时落盘） | 全过 |
| 5 次直通交换：`apass=5 suppressed=0`（真的放行、不抢屏） | 全过 |
| 触发固件自己的 apply 站点 `0x0403F31E` 仍能到达我们的 relay（帧计数 +1） | 全过 |
| `awaydots>0`（品红点真的画了） | 全过 |

### 5.2 三张卡是三个不同的 section

三张卡各自写入的节点区互不相同（表两两差异 729/729/728 个节点），签名也不同——即“**同一份载荷、
同一份 CFG，只有表不同**”在内存里的形态被逐字节确认。

### 5.3 强度档（Looks 页第 3 行的确认处理器 `v21_looks_strength()`，9 条）

| 动作 | section 节点区 | 签名 | `a:\NOVAUI.CFG` | 日志 |
|---|---|---|---|---|
| 装好（rung 4） | 卡表原样 | 卡 serial `0xEC5D4FC7` | 不存在 | `lutstr=4 lutstrp=100` |
| 确认 rung 2 | **50% 混合表**（`lut9_strength` 的整数算术复算一致） | `0x4F5D4FC7` | `LUTSTR=2` | `lutstr=2 lutstrp=50` |
| 确认 rung 0 | **恒等表**（= 画面恢复正常） | `0x4D5D4FC7` | `LUTSTR=0` | `lutstr=0 lutstrp=0` |

也就是说：**“强度档会不会真的变”在载荷这一侧已经有逐字节答案**（表、签名、落盘文件三者一起变），
真机只需回答“像素上看得见吗”与“改完立刻生效吗”。

---

## 6. 怎么验（6 步，与卡上的 `怎么做.txt` 一致）

1. **关机 → 插【① 反相】卡 → 开机**（约 3 秒，先别按键）。第一次开机就该有变化。
   同一张卡要看第二遍：**先拔电池 ≥2 分钟**再开（原因见 §7）。
2. **看取景**：应当**整幅负片**（白纸变黑、黑字变白）。这是基准——真机上已经见过它。
3. **关机 → 换【② 红蓝】卡 → 开机**：画面里的蓝色应当变红、红色应当变蓝。
4. **关机 → 换【③ 纯绿】卡 → 开机**：整个画面只剩绿色（红和蓝都没有了）。
5. **（验强度，任意一张卡上）** 点一下 Fn2 进菜单（会直接落在第 6 页 Looks、选中第 3 行
   “LUT strength”）；SET 进入、上下键把 100% 改成 0%、SET 确认；按 Fn2 回取景：效果应当**消失**
   （画面恢复正常）；再改回 100% → 效果回来。
6. **报告**：③④ 每张卡的画面都变了吗？⑤ 强度改到 0% 后画面恢复了吗？三张卡是不是三种画面？

卡上另附【没变化怎么办】三分支（画面变了 / 有点没变 / 连点都没有）与日志判读（`lutcard=`、
`lutf=/apbl=`、`lutstr=`、`awaydots=`、`a:\NAVAWAY.LOG`）。

---

## 7. 未证清单（只有真机才能回答）与已知风险

| # | 未证项 | 上机怎么判 |
|---|---|---|
| 1 | **三张卡在 LCD 上是不是三种画面**（本报告的核心问题） | 就是 §6 的 ③④；三张必须明显不同 |
| 2 | 换表之后固件端的心跳（`lutf/apbl`）是否仍随帧增长 | 日志 `lutf=`/`apbl=`；不涨 = apply 没被调用 |
| 3 | 强度 0% 是否**立刻**在取景上可见（离线只证明表/签名/文件变了） | ⑤ 改完回取景看 |
| 4 | 2×2 品红点是否可见 / 是否闪烁 | 右上角；`awaydots` 在涨即可 |
| 5 | `PAGE=6 SEL=2` 是否真的把菜单开在 Looks 页第 3 行 | 点 Fn2 后看标题/选中行；不在就手动翻 |
| 6 | 三张卡各自第一次开机的**上传**是否都成功 | 见下面的门闸风险 |

### 7.1 navv34 的已知风险：同一张表第二次开机可能“没变化”

navv35 的报告（`reports/navv35-2026-12-12.md` §3）已经定位：固件门闸 `0x0403E87E` 在
`mode==7` 且模式表已是 7 时，**只有 section 签名与影子 `0x06359738[unit*8]` 不同才上传**；
影子是 RAM，**跨软关机保留**（navv35 §6 第 5 步就是让操作者用两趟日志证明这一点）。
navv34 没有 navv35 的每趟 nonce，所以：

- **本组三张表的 serial 都是新的**（`0xEC5D4FC7`/`0xEDB4C1FB`/`0xAEFE0546`，都不等于上次真机那张
  反相表的 `0x5449564E`），**每张卡的第一次开机应当上传**；
- **同一张卡第二次关机再开**：影子已经等于它的签名 → 门闸丢弃上传 → 画面可能不变（但品红点还在，
  `lutf/apbl` 还会涨）。这正是 navv35 修的那个 bug；
- **对策**：同一张卡要看第二遍，**拔电池 ≥2 分钟**清 RAM；或者直接换下一张卡（serial 不同）；
  或者等 navv36（nonce 版）发布后按 §9 换 `GX9LDR.BIN`。

这不是本卡设计的问题，是基线的已知缺陷；本报告把它写清楚，免得把“门闸丢弃”误记成“换表失败”。

### 7.2 明确不声称的

- **没有上机**：本报告任何地方都不写“已验证在真机上如何”。
- **不声称 navv36 就绪**：写报告时 `out/GX9LDR_NAVV36.BIN` 不存在；navv36 的构建/验证由它的负责人交付。
- **不声称 navv34 的 `lutf/apbl` 能证明“上传成功”**：它只证明 apply 被调用，不证明门闸放行——
  这正是 7.1 要操作者用画面 + 品红点区分的原因。

---

## 8. 复现

```sh
cd /d/deepseek-harness/default-workspace/nova-gx9

# 1) 三张表 + 校验 + 预览（60 条；重跑会重写 looks/*.cube 与三个 BIN）
python -B out/lut-observe/gen_tables.py

# 2) 三张卡 + CFG 检查 + unicorn 飞行（43 条 + 45 条）
python -B out/lut-observe/mk_cards_lut_observe.py --force

# 3) 只复核不写盘
python -B out/lut-observe/gen_tables.py --check
python -B out/lut-observe/mk_cards_lut_observe.py --no-unicorn     # 只重查卡文件与 CFG
```

单卡检查器：

```sh
python -B port/gx9/navv34/check_cfg_navv34.py "C:\Users\Administrator\Desktop\GX9卡-换表测试-1反相\NOVAHOLD.CFG" --profile lut
```

---

## 9. 交付清单与 navv36 就绪后的换法

```
桌面/
  GX9卡-换表测试-1反相/   GX9LDR.BIN  NOVAHOLD.CFG  NOVALUT.BIN(=反相)  NOVALANG.BIN  怎么做.txt
  GX9卡-换表测试-2红蓝/   GX9LDR.BIN  NOVAHOLD.CFG  NOVALUT.BIN(=红蓝)  NOVALANG.BIN  怎么做.txt
  GX9卡-换表测试-3纯绿/   GX9LDR.BIN  NOVAHOLD.CFG  NOVALUT.BIN(=纯绿)  NOVALANG.BIN  怎么做.txt

out/lut-observe/
  gen_tables.py              造表 + 60 条校验 + 预览
  mk_cards_lut_observe.py    造卡 + CFG 检查 + 45 条 unicorn 断言
  NOVALUT.BIN / NOVALU0.BIN / NOVALU1.BIN (+ .meta.json)
  looks/*.cube               三个 33³ 源 LUT（同一几何）
  previews/*.png             三张预览 + 色卡预览 + 强度阶梯
  source-photo.png           源图（真机彩照，900×675）
  source-chart.png           色卡
  expected-3up.png / expected-chart-3up.png / expected-strength.png
  verify.json / verify.txt   60 条
  cards.json / cards-verify.txt  43 条 + 45 条
```

**navv36 就绪后（一行都不用改 CFG）**：把三张卡的 `GX9LDR.BIN` 换成 `out/GX9LDR_NAVV36.BIN`
（先跑 `kit/payload_seal.py verify` 与 navv36 自己的检查器）；`NOVAHOLD.CFG` 的键集不变，
三张 `NOVALUT.BIN` 是 navv13 起就稳定的 2 948 B 格式，可直接沿用。那样 §7.1 的“第二次开机被门闸
丢弃”风险也一并消失。

---

## 10. 断言数（本交付）

| 套件 | 条数 | 结果 |
|---|---:|---|
| `out/lut-observe/gen_tables.py` | 60 | 全过（含逐节点 0 LSB 复算、反相表逐字节等价、预览/色卡/强度量化断言） |
| `out/lut-observe/mk_cards_lut_observe.py`（文件/CFG/卡面） | 43 | 全过 |
| 同上（unicorn：3 张卡 × 12 + 强度 9） | 45 | 全过 |
| **合计** | **148** | **0 失败** |
