# 已知问题（2026-12-13）

> **这份文件只列"现在还没修好"的东西**，每条都写：现象 → 我们知道的根因（以及知道到哪一步）→
> 临时绕法 → 证据。**"有根因"不等于"有修复"**；"离线修好"不等于"真机通过"。
> 适用于 Panasonic Lumix DC-GX9（固件 1.5x）的卡载荷线 `navv34`–`navv42`。
> 证据标记沿用全仓库：**A** = GX9 字节/日志可复算 · **B** = 上游源码或真机日志明写、未在 GX9 独立复算 ·
> **C** = 未证。真机日志在工作区 `out/`（不在 git），本文件引用时给出字段与文件名。
> 另见 [`README.md`](../README.md) 的「已知限制」与 [`docs/USAGE.md`](USAGE.md) 的操作步骤。

## 一页速查

| # | 问题 | 现在能用吗 | 一句话根因 | 临时绕法 | 状态 |
|---|---|---|---|---|---|
| **KI-01** | 插卡后第一次开机不加载，第二次/热插才行 | ⚠️ 能绕 | 卡插入后要等 **4000 ms 静默**再读卡；我们的 loader 没等（B） | 热插卡；或二次开机 | 未修（要改闪存 loader 或只写进文档） |
| **KI-02** | navv40 胶卷选择器界面在、LUT 却不开（`apbl=0`） | ❌ 该版不能用 | `NOVAHOLD.CFG` 616 B > 旧读缓冲 511 B，`AWAY=1` 被截断丢掉（A） | 用 navv36 卡；或把 CFG 减到 <511 B | navv41 离线修好，**真机未跑** |
| **KI-03** | 连按几次才翻页 / 单击丢 | ⚠️ 能绕 | 按键事件是**单 latch 不是队列**，交换又慢（≈184 ms/次）（A） | 按慢一点、按住再松 | navv42（在建）的 32 深环离线，**真机未验** |
| **KI-04** | 菜单中英混 | ✅ 能用 | 三份语言包（75,008 / 80,736 / 95,744 B）没合并；屏上仍剩 84 条英文（A/B） | 无（不影响功能） | 未修 |
| **KI-05** | 菜单挂着会"自己退出"（旧卡约 60 s） | ⚠️ 看卡 | 60 s 是**我们自加的上限**，上游没有 idle 计时器（B） | 用 `AWAY=1` 的卡；navv41 起调 `HOLDMAX` | navv41 已删上限（离线），**真机未验** |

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

- 修复已构建（`out/GX9LDR_NAVV41.BIN`，280,532 B，sha256 `baa90daa…`），**真机一次都没跑**。
- 上机先看四个数：`cfg=45`、`cfgtrunc=` 缺席、`awaylutsrc=2`、`apbl>0`；再加 `luton=1`、
  `held_ms` 不停在 15,000。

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
- **我们的实现（navv42，在建，离线）**：`AWAY_KPQ_N 32`，唯一生产者（5 ms 采样器，或 `KEYPOLL=0` 时的看门狗）
  逐扫描比较、只压 0→1 位图；消费者每次交换 `pop` 一条；队列满**丢最新**并记 `awayqdrop=`；
  另加"按住 400 ms 后每 90 ms 重复方向键"。**真机未验。**

**临时绕法**

- 按慢一点、**按住再松**（让按下沿至少落进一次交换）；方向键想要连发就长按（仅 navv42 起有重复；
  旧卡没有，只能一次一次按）。
- 不要用"连点很快"当作判据；判断有没有生效看 `awaytap` / 菜单是否真的切换。

**证据**

- `out/hwlog-2026-12-12-navv40-film.log`：`frames=85 ... held_ms=15455`（84 次交换）。
- 上游 `fw.c:185-245`（`QN 32`、`pressed = raw & ~prev_raw`、清整字、`replay_scans = 8`）。
- `reports/research-ui2-2026-12-13.md` §0 第 1 行与 §2；`reports/nova-src-answers-2026-12-13.md` §1。

**状态 / 下一步**

- 未修完。navv42 的环形队列源码已实现、离线套件在跑，下一趟真机看 `away_kpq` / `awayqdrop` / `awaytap`
  三个数即可判定"一次点按 = 一个事件"是否成立。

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

> The same five open issues, one line each. The Chinese sections above are authoritative; this is a
> reading aid, not a second source of truth.

| # | Issue | Known root cause | Workaround | Status |
|---|---|---|---|---|
| **KI-01** | First boot after inserting the card does nothing; the second boot or a hot-plug works | Upstream waits **4000 ms of silence** after a card is inserted (`CARD_SETTLE_MS`, `fw.c:102`); our loader stub does not (B). Not a bad card: it still reproduced after an in-camera format | Hot-plug after the camera UI appears, or boot a second time | Unfixed (needs a loader-stub change or documentation only) |
| **KI-02** | navv40’s film picker UI works but the LUT is off (`apbl=0`) | The card’s `NOVAHOLD.CFG` is 616 B, past the old 511 B buffer; `AWAY=1` is truncated away, so the install-time arm never runs (A) | Use a navv36 card, or trim the CFG below 511 B | Fixed offline in navv41, **not on hardware** |
| **KI-03** | Several presses are needed to turn one page; single taps are lost | `away_kp_press` is **one latch, not a queue**, and one exchange takes ≈184 ms (A). Upstream uses a **32-deep ring + 0→1 edges + whole-word clear + replay 8 scans** (B) | Press more slowly / press-and-release clearly | navv42 (in progress) has the ring offline, **not on hardware** |
| **KI-04** | Mixed Chinese/English in the menu | Three language packs were never merged (75,008 / 80,736 / 95,744 B); 84 visible strings remain English | None (function unaffected) | Unfixed |
| **KI-05** | The menu exits by itself after ~60 s (old cards) | The 60 s cap is **self-added**; upstream has no idle timer at all (B). navv40 also swallowed `HOLDMAX` in the `HOLD` prefix match | Use an `AWAY=1` card; after navv41 raise `HOLD` up to `HOLDMAX` | Cap removed in navv41 (offline), **not on hardware** |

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
