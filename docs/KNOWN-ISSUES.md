# 已知问题（2026-12-13）

> **这份文件只列"现在还没修好"的东西**，每条都写：现象 → 我们知道的根因（以及知道到哪一步）→
> 临时绕法 → 证据。**"有根因"不等于"有修复"**；"离线修好"不等于"真机通过"。
> 适用于 Panasonic Lumix DC-GX9（固件 1.5x）的卡载荷线 `navv34`–**`navv51`（终版）**。
> 证据标记沿用全仓库：**A** = GX9 字节/日志可复算 · **B** = 上游源码或真机日志明写、未在 GX9 独立复算 ·
> **C** = 未证。真机日志在工作区 `out/`（不在 git），本文件引用时给出字段与文件名。
> 另见 [`README.md`](../README.md) 的「已知限制」与 [`docs/USAGE.md`](USAGE.md) 的操作步骤。
>
> **2026-12-13 更新**：新增 **KI-06 / KI-07 / KI-08**（装完 ≈1 s 复位 · 上一趟残留打死下一次开机 ·
> 熔断从来没生效），并把 KI-02 从"离线修好"升级到**真机指纹已出现**。
> **2026-12-13 收尾更新（navv51）**：**KI-03 标记为已修**（双触发 = 两个生产者喂同一个 0→1 沿，navv51 改单消费者；
> 环形队列本体已在 navv50 真机跑起来），并新增 **KI-09**（选完胶卷 `SET` 后不回页面 / Fn2 回不去）也标为**已修**。
> 这两条的修法都在 **navv51（离线 1,690 条断言）**，**navv51 本身未上机**——状态写的是"已修"，不是"已验证"。
> 六个根因的完整复盘（现象→根因→证据→怎么避免）在 [`ROOT-CAUSES.md`](ROOT-CAUSES.md)。

## 一页速查

| # | 问题 | 现在能用吗 | 一句话根因 | 临时绕法 | 状态 |
|---|---|---|---|---|---|
| **KI-01** | 插卡后第一次开机不加载，第二次/热插才行 | ⚠️ 能绕 | 卡插入后要等 **4000 ms 静默**再读卡；我们的 loader 没等（B） | 热插卡；或二次开机 | 未修（要改闪存 loader 或只写进文档） |
| **KI-02** | navv40 胶卷选择器界面在、LUT 却不开（`apbl=0`） | ❌ 该版不能用 | `NOVAHOLD.CFG` 616 B > 旧读缓冲 511 B，`AWAY=1` 被截断丢掉（A） | 用 navv36 卡；或把 CFG 减到 <511 B | ✅ **已修，且真机指纹已出现**（navv41 离线 1104 断言；navv45 真机 `cfg=47 cfgfile=1 awaycfg=1 lutarm=1` + `luton=1 lutf=2 apbl=2`） |
| **KI-03** | 连按几次才翻页 / 单击丢 / **按一下跳两格** | ⚠️ 旧卡能绕 | ① 按键事件是**单 latch 不是队列**，交换又慢（≈184 ms/次）（A）② **双触发**：5 ms 采样任务与交换钩子喂同一个 0→1 沿（A，navv50 现场） | 按慢一点、按住再松；`awaydup=` 非零说明 ② 还在发生 | **② 已修（navv51，离线）**：单消费者去重；① 的环形队列本体**已在 navv50 真机跑起来**（`awayktlive=1 awayqpush=9 awayqpop=9 awayqdrop=0`） |
| **KI-04** | 菜单中英混 | ✅ 能用 | 三份语言包（75,008 / 80,736 / 95,744 B）没合并；屏上仍剩 84 条英文（A/B） | 无（不影响功能） | 未修 |
| **KI-05** | 菜单挂着会"自己退出"（旧卡约 60 s） | ⚠️ 看卡 | 60 s 是**我们自加的上限**，上游没有 idle 计时器（B） | 用 `AWAY=1` 的卡；navv41 起调 `HOLDMAX` | navv41 已删上限（离线）；navv45 真机已见 `holdmax=1800000` **被正确解析**，但那一趟 ≈1 s 就复位，**长挂仍未验** |
| **KI-06** | 装上了、青橙也上屏了，**约 1 秒后整机复位**，之后每 ~2 s boot loop | ❌ 该版不能用（navv45 及更早） | 任务上下文与 `entry()` **共用一个无锁文件流** `g_stream`（`plat_gx9.c:76`）⇒ 日志写卡时被抢（A） | 换 navv46+ 的卡 | navv46 修（AWAY 下看门狗零文件 I/O，`cardprobe=0`），**离线，真机未跑** |
| **KI-07** | 菜单开着关机/复位过之后，**下一次开机白屏或复位循环**，日志只有 install、之后为空 | ⚠️ 只能靠拔电池躲开 | **上一趟的 4 字节站点残留 + 跳板**还在 RAM 里，固件在载荷被调起**之前**就执行它（I；队友 FuchaZ 同机型先命名） | 拔电池 ≥2 分钟；别在菜单里直接关机 | navv47 开机守卫（7 站点三态 + 回读，离线 306 断言），**真机未跑** |
| **KI-08** | "崩溃自动熔断"从来没拦下过任何一次 boot loop | ❌ 旧版等于没有 | 计数器在 `0x03E9F100`，落在 **`program` 段装载跨度内**，每次开机被镜像重写成 0（A） | — | navv49 搬到 `0x00B2F000`（镜像/RAM 窗口之外），`fail>=3` 熔断；**离线 270 断言**。**navv50 真机 `fuse=ok`、boot#2 `fuse_kept1`** ⇒ 记录跨复位保留（选址与保留前提都已成立） |
| **KI-09** | 胶片页按 `SET` 后没反应 / Fn2 回不去取景（navv50 现场） | ⚠️ 旧卡只能绕 | ① **双触发**（KI-03 ②）把页面状态带偏（`page=0`、`awayex=0`）② `SET` 后没有"留在胶片页"的语义，Fn2 也没有独立回取景的路径 ③ 该趟胶片页 `SET` **根本没触发**（`filmpend=0`）（A，navv50 现场） | 换 navv51 卡；旧卡先 Fn2 再长按 2 s | **已修（navv51，离线）**：`SET` 留在胶片页、首末行翻页、Fn2 往返（`M12(3)/(3b)`） |

> 还有两条**不是缺陷**、但最容易被当成故障：**取景里没有相机图标**（整会话 `OSDOFF=1`，见
> [`USAGE`](USAGE.md) §4.5）和**相机自己的字段名是英文**（相机原始文本，不是漏译）。见本文 §三。

---

## KI-01 插卡后第一次开机不加载（首启）

**现象**

- 装/换电池后第一次开机（或刚从电脑上拔下卡插入后开机）：取景**没有任何变化**，卡上**一个字节日志都没有**。
- 第二次开机（不拔电池）或**开机后热插卡**：2–6 秒内正常出效果。
- 2026-12-12 当天在真机上复现 **5 次**，包括卡已经**机内格式化**、电脑侧检查 Healthy 之后（20:35 那趟）。

**我们知道的根因**

- **GX80 上游的做法（B）**：卡插入后先等 **`CARD_SETTLE_MS = 4000 ms`** 的静默期，期间**一律不碰文件系统**
  （`repo/developer/src/fw.c:102`，判定在 `nova_fs_ok()`，`fw.c:112`）。派发器在**每次卡挂载**时都会被调
  （`fwdisp.c`），所以"重试"在系统层面是免费的；**代码里刻意没有循环重试**——在派发器里死等会把相机的
  media task 卡住。录制期间/之后还有 `FS_QUIET_MS = 2000 ms`（`fw.c:97`）。
- **我们这边（A + B）**：闪存里的 loader stub 在**卡挂载回调**里读 `GX9LDR.BIN`，没有"等 4 秒"这道闸门。
  卡刚插入时文件系统还没就绪，这一趟读不到/读不全；载荷的 `GX9S` 自检**静默返回**（这是"零日志"的来源，
  不是根因）。⇒ **最可能是没等够 4 秒**（B 级推断）。
- **已经被排除的归因**：①"卡文件系统坏了"——格式化后仍复现（第 5 次），不是根因（`Full Repair Needed`
  是另一条独立风险，见 §四）；②"签名门闸判已加载"——若载荷跑了，它至少会写日志/改 section，而这一趟是
  **零日志**；③"每趟 nonce 不够"——navv35/navv36 的 per-boot nonce 没能消除它。

**临时绕法（按推荐顺序）**

1. **热插卡**：先不插卡开机，等相机自己的取景出来，再插卡（约 3–5 秒出效果）。
2. **二次开机**：卡留在机内，电源开关关机再开（不拔电池）。
3. 如果卡刚在电脑上写过：**安全弹出**再拔；必要时**机内格式化**（会清空卡）。
4. 别在这一趟上继续做"是不是 LUT/表坏了"的判断——先让载荷真的跑起来（看卡上有没有 `NOVAHOLD.LOG`）。

**证据**

- 2026-12-12 16:19 冷启动：拔电池 → 插卡 → 开机 → 等 60 s → 关机取卡，**卡上零日志、文件时间未变**（A）。
- 2026-12-12 20:35 青橙那趟：**第一次开机没变化，第二次才变化**；卡已机内格式化并 Healthy（A）。
- 上游 `fw.c:99-114` 的 `CARD_SETTLE_MS` / `FS_QUIET_MS`（B）。
- 相关报告：`reports/away-install-bug-2026-12-12.md`、`reports/lut-boot-timing-2026-12-12.md` §4、
  `reports/nova-src-answers-2026-12-13.md` §4。

**状态 / 下一步**

- 未修。两条路：①改闪存里的 loader stub 加"等静默"（根修，但要再刷一次闪存）；②不改闪存，只把
  "热插/二次开机"写进文档（零风险，当前采用）。在拿到"等 4 s 后首启就成功"的真机证据之前，
  这条保持 **B**。

---

## KI-02 navv40 的 LUT 回归：胶卷选择器界面成立、功能没开

**现象**

- 2026-12-12 22:35，navv40 卡上机：`Film` 页（代码 `page=6`，右上 `7/9`）**12 格胶卷筒画出来了**
  （`ui=Film rows=12 sel=8`），方向键能移动选中格（`sel=8`）；但该版 **LUT 没开**（`apbl=0`），
  换表不会生效。
- 日志关键字段：`luthook=1 lutf=926 lutr=0 apbl=0 lutsel=0 lutflags=0x07 lutmode=7 cfg=30`。

**我们知道的根因（A，已离线复现）**

- 卡上 `NOVAHOLD.CFG` **616 B**，navv40 的读缓冲是 `char cfgbuf[512]` + `p_file_read(..., sizeof(buf)-1)`
  ⇒ 最多读到 **511 B**。`AWAY=1` 落在截断点之后，**整行被丢掉**。
- `cfg.away = 0` ⇒ 安装期的 arm 段（唯一的 `lut3d_menu_apply(1,1)`）不执行 ⇒ `g_lut3d_on = 0`
  ⇒ relay 跑了 926 次、**一个 section 字节没写**（`apbl=0`）。`cfg=30` 正好是"截到第 30 个键"的指纹。
- 同一个截断还让 `FRAMES/HOLD` 预算生效，15,455 ms 后把菜单释放掉（`held_ms=15455`）。
- **navv41 的修复（离线，1104 条断言）**：缓冲 2048 B；`n >= 2047` 时打 `cfgtrunc=1`；arm 门改成
  `(AWAY || LUTARM)`；表不再以 `NOVALUT.BIN` 为唯一前提（`NOVALU<n>` → `NOVALUT` → 恒等表三档）；
  `HOLDMAX` 默认 30 min；新增活性断言逼问 `apbl` 是否真的动。

**临时绕法**

1. **换 navv36 卡**（那一版不受影响；注意 navv36 没有 12 格选择器）。
2. 或把 `NOVAHOLD.CFG` **删到 <511 B**（删注释/可选键），保证 `AWAY=1` 落在前 511 B 内；改完用
   `check_card_cfg.py` 类检查器核对。
3. 不要在 navv40 卡上判定"选择器功能不行"——界面是好的，坏的是 LUT 开关被截断。

**证据**

- `out/hwlog-2026-12-12-navv40-film.log`（真机 `when=final`）：`ui=Film rows=12 sel=8 ... apbl=0 ... cfg=30`。
- `reports/navv41-2026-12-12.md` §1.2（616 B 逐字节偏移表）与 §4.1 L8 组（同一份 616 B 文件喂 navv40 → `apbl=0`，
  喂 navv41 → `apbl>0`）。
- navv41 卡：`NOVAHOLD.CFG` 604 B，`LUTSEL=4`，`HOLDMAX=1800000`。

**状态 / 下一步**

- 修复已构建（`out/GX9LDR_NAVV41.BIN`，280,532 B，sha256 `baa90daa…`），navv41 本身**没上过机**；
  但同一条修法在 **navv45** 上被真机证实（navv45 = navv44 整目录 + 一行，继承 navv41 的 CFG 修复）。
- **2026-12-13 真机指纹（A）**：`out/hwlog-2026-12-13-navv45-install-ok.log` boot#1 行
  `cfg=47 cfgfile=1 awaycfg=1 lutarm=1` + `lutw=4 luton=1 lutf=2 apbl=2 awaylutsrc=2`
  —— 47 个键全部解析、`AWAY` 生效、LUT 真的写了 section（`cfg=30`、`apbl=0`、`cfgtrunc=` 缺席这些旧指纹都不在）。
- 仍然要盯：这条卡是 710 B（> 511 B），所以它**同时**证明了"缓冲不再截断"这件事；
  但 `cfgtrunc=1` 这条**告警路径**本身还没有人喂过 >2047 B 的 CFG（离线断言有，真机没有）。

---

## KI-03 连按几次才翻页 / 单击丢

**现象**

- 方向键点一下不翻页，连点几次才动一下；Fn2 有时点一下不进菜单。
- 这不是"按键坏了"：长按/慢按通常有效，且相机自己的界面按键正常。

**我们知道的根因**

- **A（GX9 真机日志）**：navv40 那趟 **84 次交换 / 15.455 s**（≈**184 ms 一次交换**）；我们的
  `away_kp_press` 是**一个 latch，不是队列**。两次点按挤在两次交换之间时，latch 只能记住一个 ⇒
  丢事件。快采样（5 ms）只降低漏采概率，**容量仍是 1**，所以"采样更快"不能根治。
- **B（GX80 上游正解，`repo/developer/src/fw.c`）**：
  - 把固件键扫描入口的 `bl` 改成 `key_tramp`；**每次扫描之后**读同一份键结构体；
  - `pressed = raw & ~prev_raw`（**只认 0→1 沿**），压进 **`QN 32` 深 SPSC 环形队列**；
  - `prev_raw` **每次扫描无条件更新**，**绝不合成 release**；
  - 菜单开着时 `ks[0] = ks[1] = 0`（整字清零，相机一个键都收不到）；
  - 短按组合键被扣下的那一下用 **`replay_scans = 8`** 补回相机（≈80 ms，按 ~10 ms/扫描）。
- **我们的实现（navv42 起）**：`AWAY_KPQ_N 32`；5 ms 采样任务（`KEYPOLL=0` 时是看门狗）逐扫描比较、
  只压 0→1 位图；消费者每次交换 `pop` 一条；队列满**丢最新**并记 `awayqdrop=`；
  另加"按住 400 ms 后每 90 ms 重复方向键"。
- **navv50 真机（A）**：`awayktlive=1 awayktask=21600 awaykpri=120`、`awayqpush=9 awayqpop=9 awayqdrop=0`
  —— 采样任务这次**真的跑起来了**、环形队列也没丢事件；但同一趟暴露了**双触发**（见下）。
- **navv51 的修法（离线）**：两个生产者喂同一个 0→1 沿 ⇒ **队列只补电平、不再自己发事件**
  （`qn = q & ~st.keyword`，只有电平解码器"没见过"的位才解码）；重复的被抑制并计入 **`awaydup=`**
  （只在非零时打印，保证没被扰动的飞行日志与 navv50 逐 token 相同）。断言：`test_navv43_fix.py`
  111/111（含 K2"20 ms 快速点按不丢"、K3/K5b"两次点按 = 两次事件"）与 `M12(1)`"一次 LEFT 只移动一格"。

**临时绕法**

- 按慢一点、**按住再松**（让按下沿至少落进一次交换）；方向键想要连发就长按（仅 navv42 起有重复；
  旧卡没有，只能一次一次按）。
- 不要用"连点很快"当作判据；判断有没有生效看 `awaytap` / 菜单是否真的切换。

**证据**

- `out/hwlog-2026-12-12-navv40-film.log`：`frames=85 ... held_ms=15455`（84 次交换）。
- 上游 `fw.c:185-245`（`QN 32`、`pressed = raw & ~prev_raw`、清整字、`replay_scans = 8`）。
- `reports/research-ui2-2026-12-13.md` §0 第 1 行与 §2；`reports/nova-src-answers-2026-12-13.md` §1。

**状态 / 下一步**

- **已修（navv51，离线）**：双触发（"按一下跳两格"）由**单消费者**解决；环形队列本体**已在 navv50 真机上成立**。
  注意措辞：这里是"已修"，不是"已验证"——**navv51 本身未上机**。
- 上机判据（卡上就能看，三条）：① 一次点按 = 一次事件（菜单只动一格）；② `awaydup=` 若常驻非零
  ⇒ 两个生产者仍在赛跑，把日志报上来；③ `awayqdrop=` 保持 `0`。
- 历史别丢：navv45 那趟 `awayktlive=0` —— 采样任务被内核接受了、一次都没跑起来，进菜单实际靠
  每帧一次的旧路径。这个坑的根因见 [`ROOT-CAUSES.md`](ROOT-CAUSES.md) 第 1 条（优先级 200/210 → 125/120
  是"死代码第一次跑起来"的开关）。

---

## KI-04 菜单中英混

**现象**

- 胶卷选择器卡上：`胶片 / 移动 / 已应用 / 没有胶片表` 是中文，但 `LUT On/Off` / `LUT select` /
  `LUT strength` 等仍是英文；相机自己的字段名/值（`4:3`、`FINE`、`AWB`）本来就是英文。
- 按 `reports/i18n-lut-2026-12-12.md` §0：**屏上仍有 84 条英文** = 82 条符号/数值 + 2 条按设计不译
  （CFG/日志字段，必须保持 ASCII）。

**我们知道的根因**

- **三个语言包按版本各带一部分，没有合并**：
  - navv34 **默认卡**的旧包 **75,008 B**（navv19 时代的 122 条之前那份）；
  - 胶卷卡用的 **80,736 B 包**（navv39/40/41 的 `NOVALANG`）= 共享 `zh.txt` + navv8 的补充 +
    navv39 的 20 条（`Film / Move / Apply / ...` 与 12 个胶片名），**不含** LUT 行；
  - 专门的 **145 条包 95,744 B**（`NOVALANG_NAVV34_ZH.BIN`）= 122 条（含 `LUT 开关 / LUT 选择 /
    LUT 强度`、释放通知等）+ 23 条（navv21/22/23/25/32/33 新文案）。
- 结果是：胶卷卡上**新页面中文、旧 LUT 行英文**。不是 `tr()` 坏了，也不是字形缺失——是包的内容不同。

**临时绕法**

- 无（不影响功能）。如果只想要全中文，可以用 navv34 的 145 条包开老页面（但没有 12 格选择器）；
  这些包不能直接互换，因为字形表与随版本的页面不同。

**证据**

- `reports/i18n-lut-2026-12-12.md` §0（145 条 / 84 条剩余 / 23 条新增清单）与 §1（`LUT slot` 等只在 navv33）。
- `port/gx9/navv39/lang_zh_navv39.txt`（20 条，无 `LUT On/Off`）；`port/gx9/cjk/lang/zh.txt`
  （共享包也没有这三条 LUT 行）。
- 包大小与 sha：navv39/40/41 的 `NOVALANG` 80,736 B `a5ff11ba…`；145 条包 95,744 B `aba3adb5…`。

**状态 / 下一步**

- 未修。修法是**把三份包合并**（保留字形并集、补 23 条 key），然后重建 navv39+ 的
  `NOVALANG` 并核对 128 KiB 上限；这是纯离线工作，但会改变产物哈希，需要单独一版。

---

## KI-05 菜单持有上限（旧 60 s）

**现象**

- 旧的非直通（`AWAY=0`）菜单卡在菜单里停留约 60 秒后，菜单自己退回取景/相机界面；用户以为"菜单崩了"。
- navv40 那趟更短：**15,455 ms** 就被释放（`held_ms=15455`）。

**我们知道的根因**

- **GX80 上游没有 idle 计时器**：`menu.c:785-817` 的 `menu_tick()` 里没有任何"开太久了"的分支；
  `opened_at` 只用于开场动画。安全网是**看门狗**（`heartbeat > 150` 次扫描 ≈ 1.5 s）与显示
  dead-man（3000 ms）——它们只在任务"死了"时触发，不是空闲计时。
- **我们的 60 s 上限是自加的**：`MAX_HOLD_MS=60000` 被当成 `HOLD=` 的上限；navv40 还有解析 bug：
  `key_match()` 是前缀匹配，`HOLDMAX=…` 会被更早的 `HOLD` 规则吞掉、整行跳过——这就是"60 s 政策"
  在 navv40 还活着的原因。
- navv41 已改：删掉 60 s 上限；新增 `HOLDMAX=`（默认 **1,800,000 ms = 30 min**）作为 `HOLD=` 的上限；
  `HOLD_CEIL_MS=86400000` 只是解析边界；并修 `HOLDMAX` 的解析次序（A/B 离线）。
- 注意"释放"不等于"崩溃"：日志会打 `released=1` / `exit=…` / `held_ms`；若真的钩子死了，看
  `verdict`/`restore`。

**临时绕法**

- 用 `AWAY=1` 的直通卡：预算判据只在 `AWAY=0` 生效（`navv28` 语义），直通里不会因预算把菜单踢掉。
- 确实需要长挂菜单：升级到 navv41 后把 `HOLD` 调到需要的值（受 `HOLDMAX` 约束，最大 30 min 默认）。
- 旧卡：按一下方向键不等于"续命"；要么改 CFG 的 `HOLD`/`FRAMES`，要么接受它会释放。

**证据**

- `reports/navv41-2026-12-12.md` §3（`held_ms=15455` 的两个后果、`HOLDMAX` 解析次序、L6 组 20 分钟假时钟）。
- 上游 `repo/developer/src/menu.c:785-817`、`fw.c:201`、`disp.h:54-56`（B）。
- `reports/nova-src-answers-2026-12-13.md` §3。

**状态 / 下一步**

- 上限已删（navv41，离线）；**真机未验**。上机看 `held_ms` 是否还能超过 60 s，以及 `HOLDMAX` 是否被
  正确解析（`HOLDMAX=` 不再被 `HOLD` 吞掉）。

---

## KI-06 navv45：装上了、青橙也上屏了，≈1 秒后整机复位

**现象（A 真机日志 + 用户目视）**

- `out/hwlog-2026-12-13-navv45-install-ok.log` boot#1：
  `when=install verdict=HOOKED t_install_ms=3775 … lutw=4 luton=1 lutf=2 apbl=2 awaylutsrc=2`；
  用户目视**青橙上屏**（这是这台相机历史上第一次 `when=install` 成功）。
- 约 **1 秒后**黑屏 + 震动复位；之后每 ~2 s 重来一遍；后续日志文件为空（**没有 `when=final`**）。
- 别误读 `frames=0 held_ms=11`：`held_ms = p_ticks() - st.t0`，而 `t0` 取在 `install()` 的**前一行** ⇒
  11 是"`install()` 自己跑了 11 ms"，不是"载荷只活了 11 ms"。

**根因（A 日志 / I 机制）**

- 同一份日志里 `wdruns=1` 出现在**由 `log_entry()` 自己写出来**的日志里 ⇒ 看门狗任务在日志落盘之前已经跑过第一拍。
- `p_fopen()/p_fclose()` 共用**一个**无锁 `static fs_file g_stream`（`plat_gx9.c:76`）⇒
  任务开文件把日志流的固件状态换掉 ⇒ 复位。载荷自己的日志用局部 `fs_file`（`plat_gx9.c:63-73`），
  所以撞的是**固件那一层**。

**证据**

- `out/hwlog-2026-12-13-navv45-install-ok.log`（boot#1 行；`verdict=HOOKED` 且**没有** `exit=`/`restore=`）。
- `reports/navv46-2026-12-13.md` §0（为什么 `wdruns=1` 只可能来自任务抢跑）。
- `port/gx9/navv46/plat_gx9.c:63-82`（局部流 vs 单一 `g_stream`）。

**状态 / 下一步**

- navv46 已修：**AWAY 飞行下看门狗一拍都不碰文件系统**，新增 `cardprobe=` 把"这个任务一次文件都没开"
  变成卡上的数字。**离线，真机未跑**。
- 上机判据：`when=install` 之后必须能看到 `when=final`（或至少 30 s 不复位）；
  若仍复位，下一个嫌疑是 `away_kp_task`（见 [`ROOT-CAUSES.md`](ROOT-CAUSES.md) 第 1 条）。

---

## KI-07 关机/复位过的机器，下一次开机被**上一趟的残留**打死

**现象（B 第三方同机型 + I 机制）**

- 菜单开着直接关机（或异常复位）之后，**下一次开机**白屏 / 黑屏+震动 / ~2 s boot loop；
  日志只有 `when=install`（甚至只有上一趟的内容），后续文件为空。
- **"把开关关掉"不是通用解**：`OSDOFF=0` / `OSDMENU=0` 只是"这一趟不再新增残留"，
  **清不掉已经存在于 RAM 里的**。

**根因**

- 上一趟把 4 字节的 `B.W` 写进固件站点（`0x0480A442` 交换漏斗、`0x0407F9AA` OSD applier 等），
  跳板放在 loader 槽 `0x03E9F098..0x03E9F0FF` 的 104 B `0xFF` 填充里。
- 关机（软开关）**确定**不清 RAM；复位后是否清**没有单独实验**（保留的证据与分级见 KI-08），
  但每次复位后同样的站点字节还在，现场表现与"保留"一致。下一次开机固件**在载荷被调起之前**就执行那个站点
  ⇒ 跳进上一版的跳板（字面量已失效或已被写成 `0xFF`）⇒ 复位；复位又不清 RAM ⇒ 死循环。

**证据**

- **命名与首个补丁（B）**：队友 **FuchaZ / gx9-nova-lab** 在同一台 GX9 上先记录（工作区
  `out/fuchaz-1213/PROGRESS.md:3093`），补丁 `0017`（`f741f9e0`）用钩子里的 tick 判定挡住；
  单变量对照"只改 `OSDOFF=0` 后 4/4 不白屏、原版 1/1 白屏"。
- 机制推演（I）：`reports/navv47-2026-12-13.md` §1.2；与 10:15 之后那台机器的 boot loop 时间线一致。
- **我们的实现（离线 A）**：navv47 开机守卫在 `entry()` 最开头（`init_mem()` 之后、`cfg_load()` 之前）
  判 **7 个站点**三态：原厂字 / 我们的残留（含旧版：落点在我们独占的两个窗口里）/ 别人的字。
  是我们的 ⇒ 写回原厂字 + **回读**（`guard=1 stale=N`）；是别人的 ⇒ `guard=2` **整趟拒绝、零字节写**
  （两相结构：第一相只分类，第二相才写）。`test_navv47_guard.py` **306 条**断言。

**状态 / 下一步**

- navv47 单独交付；**navv50 = navv47 + navv49 的并集**（顺序 `fuse_boot → guard → cfg_load → …`）。
  两者**真机都未跑**（离线断言：navv47 1994 条里 8 条点名红、navv49 1708 条里 3 条继承红、navv50 合并套件）。
- **代价要写清**：判成"别人的字"时这一趟会被**拒绝**（相机看起来没反应），只能换卡 / 拔电池恢复。
  这是 fail-closed 的代价，不是新 bug。
- 两条修法互补，别二选一：队友的 `0017` 在钩子被**调用时**判 tick，我们的在载荷被**调起后**判站点字节。

---

## KI-08 RAM 熔断从来没生效（计数器地址选在 `program` 段内）

**现象**

- 2026-12-11 navv24 的"失败计数熔断"上线后，真机 boot loop **一次都没被它拦住**。

**根因（A）**

- 计数器在 `0x03E9F100`；`0x03E9F100 - 0x03E80000 = 0x1F100`，落在 `program` 段
  `[0x03E80000, 0x047F0000)` 的**装载跨度内**。三级 loader **每次开机把 `program` 段重装**，
  这 32 B 被写成镜像内容（我们的镜像是全 `00`）⇒ 计数永远停在"本次开机第 1 次"。
- **不是 DRAM 被清，是位置选错。**

**证据**

- `reports/navv24-2026-12-11.md` §4（段表 + 每次开机重装 + 与 stock 的 4 处差分）。
- `reports/fuse-2026-12-13.md` §0.1（对照表：为什么 navv24 无效、为什么 navv49 的位置不同）。

**状态 / 下一步**

- **navv49**：32 B 记录搬到 **`0x00B2F000`** —— 在 loader 1 MiB 读窗口 `[0x00A13000,0x00B13000)`
  **之外**（高出 `0x1C000` = 112 KiB），也在 `program` 段之外。判据不是"数复位次数"，而是
  **"这一趟走到 `install()`（第一次写固件）却没有回来证明自己"**；**连续 3 次**之后第 4 次开机
  **零固件写、零任务、零 `dly_tsk`**；`NOVAFUSE.OK`（一次性）或开机按住 Fn2+SET 恢复。
- **还缺一条真机事实（C）→ 已关闭（A，2026-12-13 真机）**：**复位后 RAM 是否保留**。
  navv49 把它做成卡上实验：`fuse_kept<N>` 字段 + 两根 canary（A = `0x00B12000` 在窗口内、
  B = `0x00B2E000` 在窗口外）。navv50 上机后，**boot#2 出现 `fuse_kept1`** ⇒ 那条 32 B 记录
  **跨过了这次关机/复位** ⇒ **DRAM 保留成立**，熔断的生死前提有答案了（同趟 `guard=0 stale=0 fuse=ok`）。
- navv50 真机：守卫 + 熔断 + 菜单同趟成立（活 136 s）；但 `fail>=3` 的**熔断路径本身**
  仍未在真机上触发过（离线 270 条断言），这一条保持 🧪。

---

## KI-09 胶片页按 `SET` 后"没反应" / Fn2 回不去取景

**现象（A，navv50 真机 2026-12-13）**

- 在十二格胶片页选好一格按 `SET`：画面不变、菜单还停在那里；再按 `Fn2` 回不到取景。
- 同一趟日志指纹：`filmpend=0 filmapply=0 filmread_ms=0 filmto=0`、`page=0`、`awayex=0`、
  `awaystate=menu`（菜单一直占着屏）。

**根因（两条叠在一起）**

1. **双触发把页面状态带偏**（KI-03 ②）：一次按下被算两次，`page` / `sel` 一次跳两格，于是"以为在胶片页"、
   实际 `page=0`（`Interface` 页）；`filmpend=0` 说明胶片页的 `SET` 根本没被处理到。
2. **`SET` / `Fn2` 的行为本身没定死**：旧版 `SET` 成功后没有"留在胶片页"的语义，`Fn2` 也没有一条
   "任意页一次回取景、再点一次回菜单"的独立路径；页面状态一乱就回不去。

**修法（navv51，离线）**

- `SET` ⇒ 只置挂起位（`filmpend=1`）、把 `LUTSEL` 落到所选槽并写 `NOVAUI.CFG`；**菜单留在胶片页**
  （退出一律走 Fn2）。换表的卡 I/O 由看门狗任务在 200 ms 预算内完成，**不经交换回调**
  （ROOT-CAUSES 第 3 条那条纪律）。
- `Fn2` 任意页一次点按 ⇒ 回取景（`awaystate=pass`、`awayex=1`）；**再点一次** ⇒ 回菜单。
- 断言：`test_navv43_grid.py` 315 条（含 `SET` 换表）+ `M12(3)`（`SET` 后留在胶片页）+
  `M12(3b)`（`menu → pass(awayex=1) → menu`：三条）。

**证据**

- `out/hwlog-2026-12-13-navv50-film.log` boot#1：`awaystate=menu`、`awayex=0`、`page=0`、
  `filmpend=0 filmapply=0`（字段上下文见 [`USAGE`](USAGE.md) §12.1d）。
- `reports/navv51-2026-12-13.md` §8 ②③（修法与断言）与 §6（1,690 条断言表）。
- 同期还修了**胶片页键位冲突**：旧版 ←/→ 在所有页都是翻页，网格页里用户期待"格内移动"。
  navv51：←/→ 一格、↑/↓ 一行、**首行 ↑ = 上一页、末行 ↓ = 下一页**。
  `test_navv43_grid.py` 里 `UP wraps row 1 -> row 3 (0 -> 8)` 这一条**按新要求作废**，check51 逐条点名。

**状态 / 下一步**

- **已修（navv51，离线：1,690 条断言 / 1,688 绿 + 2 条点名红）**；**navv51 未上机**。
- 上机判据：胶片页 `SET` 之后 ① 画面当场变 ② 菜单**仍停在 `FILM` 页**（`ui=Film`、`page=6`、
  右上 `7/9`）③ `NOVAUI.CFG` 里 `LUTSEL=n` 已写 ④ `Fn2` 一次 `awaystate=pass`、再一次回到 `menu`
  ⑤ 对应时刻 `filmpend` / `filmapply` 为 `1`。
- 旧的临时绕法（navv50 及更早）：`SET` 之后先按 `Fn2`；不行再**长按 Fn2 2 秒**释放回原厂；
  别在胶片页反复点按（双触发会让页面跳得更远）。

---

## 三、不是缺陷，别误报

| 现象 | 真相 | 去哪看 |
|---|---|---|
| 取景/菜单里没有相机的电池、快门、对焦框、水平仪、直方图 | 整会话 `OSDOFF=1` **主动关掉**了相机 OSD；用户已同意这个代价 | [`USAGE`](USAGE.md) §4.5 |
| 相机的字段名/值是英文（`4:3`、`FINE`、`AWB`） | 相机自己画的文本，不走我们的语言包 | 本文 KI-04 |
| 菜单在旧卡上自己退出 | 旧卡的 `HOLD`/`FRAMES` 预算（历史 60 s 上限） | 本文 KI-05；日志 `held_ms` |
| `LUTSTR=0` / 菜单选 `0%` 后画面"没效果" | 0% = 恒等表 = 没有 LUT（设计如此） | [`USAGE`](USAGE.md) §6 |
| 柯达 2383 上机"看不出变化" | 那张表平均偏差只有 3.2/255，本来就轻；不是没生效 | 日志 `lutf`/`apbl` 在涨即是生效 |

---

## 四、卡卫生（操作规则，不是代码缺陷）

1. **机内格式化**：在电脑（Windows/macOS）上格式化过的卡，必须在**相机里重新格式化**再用于本项目。
   松下官方也要求"PC 上格式化过的卡要在相机上重新格式化"；64 GB+ 的 exFAT 卡尤其容易出问题。
2. **拔卡前必须"安全弹出"**：没做"安全删除硬件"就拔，**很可能是**这张卡后来报
   `OperationalStatus: Full Repair Needed` 的来源（假设，C；没有做对照实验）。
3. **看到 `Full Repair Needed` 怎么办**：先备份照片 → **机内格式化** → 重新拷卡包。
   **不要**在这种卡上继续做"载荷有没有生效"的结论——相机挂载它会**卡死**（写卡符号常转、画面冻结），
   只能关机 → 拔电池 → 拔卡恢复。
4. **卡死/重启循环**：先拔电池断电，再拔卡；两样都拿掉再上电（见 [`USAGE`](USAGE.md) §11）。
5. **一张卡只改一个变量**：这是本项目踩过坑之后定下的实验纪律。

> 外部旁证（B/C）：队友 FuchaZ 12-10 记录过"只写出一个文件 / 首次插卡报卡满 / 机内格式化后仍偶发
> 重新插卡"，归因于 128 GB TF + 卡套的写入/挂载异常；JimiZhou 在国行 GX9 上记录过"macOS 格式化的
> exFAT 卡假报卡满，机内格式化解决"。**"Windows 报 Full Repair Needed"目前仍是我们自己的观察**，
> 不要写成"别人也遇到过"。

---

# English summary

> The same nine issues, one line each. The Chinese sections above are authoritative; this is a
> reading aid, not a second source of truth.

| # | Issue | Known root cause | Workaround | Status |
|---|---|---|---|---|
| **KI-01** | First boot after inserting the card does nothing; the second boot or a hot-plug works | Upstream waits **4000 ms of silence** after a card is inserted (`CARD_SETTLE_MS`, `fw.c:102`); our loader stub does not (B). Not a bad card: it still reproduced after an in-camera format | Hot-plug after the camera UI appears, or boot a second time | Unfixed (needs a loader-stub change or documentation only) |
| **KI-02** | navv40’s film picker UI works but the LUT is off (`apbl=0`) | The card’s `NOVAHOLD.CFG` is 616 B, past the old 511 B buffer; `AWAY=1` is truncated away, so the install-time arm never runs (A) | Use a navv36 card, or trim the CFG below 511 B | ✅ **Fixed, hardware fingerprint seen**: navv41 offline; navv45 hardware shows `cfg=47 cfgfile=1 awaycfg=1 lutarm=1` and `luton=1 lutf=2 apbl=2` |
| **KI-03** | Several presses are needed to turn one page; single taps are lost; **one press jumps two cells** | ① `away_kp_press` was **one latch, not a queue**, and one exchange takes ≈184 ms (A) ② **double trigger**: the 5 ms sampler and the swap-hook poll feed the same 0→1 edge (A, navv50 scene) | Press more slowly / press-and-release clearly; a non-zero `awaydup=` means ② is still happening | **② fixed (navv51, offline)**: single consumer; ① the ring itself **did run on navv50 hardware** (`awayktlive=1 awayqpush=9 awayqpop=9 awayqdrop=0`) |
| **KI-04** | Mixed Chinese/English in the menu | Three language packs were never merged (75,008 / 80,736 / 95,744 B); 84 visible strings remain English | None (function unaffected) | Unfixed |
| **KI-05** | The menu exits by itself after ~60 s (old cards) | The 60 s cap is **self-added**; upstream has no idle timer at all (B) | Use an `AWAY=1` card; after navv41 raise `HOLD` up to `HOLDMAX` | Cap removed in navv41 (offline); navv45 parsed `holdmax=1800000` but reset after ≈1 s, so a long hold is still unverified |
| **KI-06** | The payload installs and the teal look reaches the panel, then the camera resets after ≈1 s and loops every ~2 s | The task context and `entry()` share **one unlocked file stream** (`static fs_file g_stream`, `plat_gx9.c:76`); the watchdog opens a file while `log_entry()` is writing (A) | Use a navv46+ card | Fixed in navv46 (no file I/O in the AWAY watchdog, new `cardprobe=` field), **offline, not on hardware** |
| **KI-07** | After a power-off/reset with the menu open, the **next boot** goes white or resets in a loop (log has only `install`, then nothing) | The **previous flight’s 4-byte site words and trampoline survive in RAM**; the firmware executes that site *before* the payload is entered (I; named first by teammate FuchaZ on the same model) | Pull the battery for ≥2 min; do not power off from inside the menu | navv47 boot guard (7 sites, three-state, restore + read-back; 306 offline assertions), **not on hardware** |
| **KI-08** | The "crash fuse" has never stopped a single boot loop | The counter sat at `0x03E9F100`, **inside the `program` segment**, rewritten to zero on every boot (A) | — | navv49 moves it to `0x00B2F000` (outside the loader window and `program`), `fail>=3` ⇒ zero writes; **270 offline assertions**. **navv50 hardware: `fuse=ok`, boot#2 `fuse_kept1`** ⇒ the record survives a reset (both the siting and the survival premise now hold) |
| **KI-09** | On the film page, `SET` does nothing and Fn2 cannot get back to the live view (navv50 scene) | ① the **double trigger** (KI-03 ②) drags the page state off (`page=0`, `awayex=0`) ② `SET` had no "stay on the film page" semantics and Fn2 had no independent way back ③ on that flight the film-page `SET` **never fired at all** (`filmpend=0`) (A) | Use a navv51 card; on older cards press Fn2 and then hold 2 s | **Fixed (navv51, offline)**: `SET` stays on the film page, first/last row turn the page, Fn2 round-trip (`M12(3)/(3b)`) |

**Card hygiene (not a code defect)**: format in the camera (Panasonic requires it for cards formatted on a
PC); “safely eject” before pulling the card; a card that Windows reports as
`OperationalStatus: Full Repair Needed` **hangs the camera on mount** — back up, format in the camera, and
do not draw payload conclusions from that card. A camera hang is recovered by powering off, pulling the
battery and then the card.

---

## 维护规则

- 新增条目只写**还没修好**的；修好后**保留一条"已修 + 离线/真机"记录**，不要直接删（读者需要知道
  旧卡是什么行为）。
- "已验证"必须能落到**真机日志字段**或**可复算的字节/源码**；只凭"应该没问题"的，不写进这份文件。
- 证据级变化（B → A/C）时改级别并写清是哪一趟真机/哪份日志；**不要把 B 悄悄升级成事实**。
