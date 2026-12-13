# 使用手册：把实时 LUT 用起来

> **适用**：Panasonic Lumix DC-GX9（固件 1.5x）。**键位与界面以终版 `navv51` 为准**
> （`artifacts/GX9LDR_NAVV51.BIN`，285,376 B / sha256 `563e7dc9…`；**离线 1,690 条断言，真机未跑**，
> 见 [`reports/navv51-2026-12-13.md`](../reports/navv51-2026-12-13.md)）。
> 真机跑过的最近一版是 **`navv50`**（2026-12-13：开机守卫 + RAM 熔断 + 菜单，`out/hwlog-2026-12-13-navv50-film.log`）。
> **胶卷选择器**（12 格）见 **§5A**；**整会话 OSD 全关**（取景里没有相机图标）见 **§4.5**。
> 每一处"已验证"都写着它指到哪个**真机日志字段**；没有真机字段的一律标 **🧪 离线**。
>
> **先读**：根目录 [`README.md`](../README.md) 的「⚠️ 已知限制（务必先读）」和救回手册
> [`reports/recovery.md`](../reports/recovery.md)。**只在你自己的机器上用，自担风险。**
>
> **证据标记**（和 README 同一套）：
> ✅ **真机** —— 有卡上日志或照片可查 · 🧪 **离线** —— 只有断言 / unicorn / 真固件指令仿真 ·
> ⚠️ **未证** —— 没有证据，只能给判据。

一句话：**卡上放四个文件，先不插卡开机、界面出来再插卡，取景就有 look；点一下 Fn2 进菜单；
按住 Fn2 两秒回原厂。**

---

## 0. 30 秒速查

| 我想…… | 做这个 | 应该看到 / 听到 |
|---|---|---|
| **第一次用**（刚装/换电池） | 装电池 → **不插卡**开机 → 等取景出来 → **插卡** | 3–5 秒内取景带上 look（反相测试卡 = 整幅负片） |
| **日常换卡内容** | 按住 Fn2 2 秒退出 → 关机 → 换卡上文件 → 热插或二次开机 | `Restored: OK` → 再插卡后重新出现 look |
| **进菜单** | 直通下**点一下 Fn2** | 菜单占屏，停在 `Interface` 页 |
| **调强度** | 菜单 → `Looks` 页 → `LUT strength` → `SET` → ↑/↓ → `SET` | 回取景立刻变化 |
| **换 look** | 换卡根目录的 `NOVALUT.BIN` → 重新上卡 | 新 look；日志 `lutcard=1` |
| **选胶卷（12 格）** | 菜单 → `Film` 页（标题 FILM，右上 `7/9`；代码里 `page=6`）→ 方向键选 → `SET` | 画面当场变；`LUTSEL` 记住（§5A；navv40 该功能回归待修） |
| **取景里没有相机图标** | 正常：整会话 `OSDOFF=1` 关了相机 OSD（§4.5） | 不是故障；电池/快门/对焦框都不显示 |
| **回原厂** | **按住 Fn2 2 秒** → 关机 → 拔电池 ≥2 分钟 → 取卡 → 不带卡开机 | `Restored: OK`；之后就是原厂相机 |
| **卡住了 / 菜单乱** | **BACK + AF/AE 一起按住 2 秒**（硬退出），或直接拔电池 | 回到取景；必要时拔电池 ≥2 分钟 |
| **相机反复重启 + 咔哒声** | **立刻断电：先拔电池，再拔卡** | 见 §11，两样都要拿掉 |

---

## 1. 卡里有什么

卡根目录（8.3 文件名，**不要子目录**）：

| 文件 | 大小 | 必填 | 作用 |
|---|---:|:--:|---|
| `GX9LDR.BIN` | 270,824 B（navv34） | ✅ | sealed 载荷；版本不同大小不同（navv40 = 280,708 B，navv41 = 280,532 B），以发布报告为准 |
| `NOVAHOLD.CFG` | ≤511 B（navv40 及更早） | ✅ | 开关（见下表）；**navv41 起读 2048 B**，超限打 `cfgtrunc=1`。旧版超过 511 B 会**静默丢尾部键**（这正是 navv40 的 LUT 回归根因，见 §5A.4） |
| `NOVALUT.BIN` | 2,948 B | ✅* | 你要的 look；32 B 头 + 729 节点 × 4 B |
| `NOVALU0..11.BIN` | 每张 2,948 B | 可选 | 12 格选择器用的 12 条表（§5A）；`NOVALUT.BIN` 是开机默认那张 |
| `NOVALANG.BIN` | 75,008 B（navv34 原包）/ 80,736 B（navv39–41）/ 95,744 B（145 条包） | 可选 | 中文语言包；三份包没有合并，屏上会中英混（见 README「已知限制」） |

\* `LUTHOOK=0` 的对照卡可以不放 `NOVALUT.BIN`。

**`NOVAHOLD.CFG` 里真正会用的键**（一行一个 `键=值`，`#` 开头是注释）：

| 键 | 常用值 | 含义 |
|---|---|---|
| `AWAY` | `1` | **直通**：钩子装着、LUT 生效，但界面不占屏，屏幕是相机自己的实时取景。`0` = 我们抢屏画菜单（老形态） |
| `LUTHOOK` | `1` / `0` | 装 / 不装 LUT 引擎。`0` 是对照卡：证明“画面变了”是 LUT 造成的 |
| `LUTSTR` | `0..4` | 强度档：`0`=0% · `1`=25% · `2`=50% · `3`=75% · `4`=卡片原样。**`0` 就是恒等表 = 没有 LUT（陷阱）** |
| `LUTPROBE` | `0` | `1` = 只装站点不写表（零写探针），日常用 `0` |
| `KEYPOLL` | `5` | navv34 的按键快采样周期（ms）；`0` = 关，退回 navv31 行为（短按更容易丢） |
| `EXITWATCH` | `1` | 拔卡看门狗：每 2 s 探测一次，连续两次失败就当卡没了，走释放。`0` 只给回归测试 |
| `AWAYLOG` | `1` | 直通里每 200 帧重写一次摘要日志（`lutf`/`apbl` 会持续涨） |
| `AWAYDOT` | `0` / `1` | `1` = 右上角画一个 2×2 品红点：**只看“载荷到底跑没跑”时最有用** |
| `AWAYBOTH` | `1` | 两块扫描缓冲都画（菜单进得去的前提之一） |
| `REAL` / `P9REAL` | `0` | 不写相机设置。LUT 卡保持 `0`；只有菜单线的写设置卡才开 |

> **一张卡只改一个变量。** 这是这个项目踩过坑之后定下来的规矩：一次开多个新机制，真机崩了就无法归因
> （README「红队与自我纠错」#11）。

---

## 2. 第一次用（装 / 换电池之后）

**这里有个必读的坑：冷启动第一次开机，载荷可能根本不加载。**
GX9 开机早期，loader 在文件系统完全就绪前读卡；这一趟读不利索（短读/坏块）时，载荷的 `GX9S` 自检
会**静默返回**——卡上一个字节日志都没有，画面也不变。

### 做法（推荐：热插绕开它）

1. 把四个文件拷到卡根目录，安全弹出。
2. 卡**先不要插**，装好电池。
3. 开机，等相机自己的取景界面出来（约 3 秒）。
4. **现在插卡。**
5. 盯住取景，等 **3–5 秒**。

**预期现象**：卡上是反相测试表时，取景**整幅变负片**（白纸变黑、黑字变白）；
普通 film look 的变化只有几个色阶，肉眼可能看不出——**别用肉眼判“有没有生效”**，看日志（§9）。

**如果没变化**：取卡读 `NOVAHOLD.LOG`。没有日志 ⇒ 这一趟没装上，再插一次（热插可以重复做，不用关机）；
有日志 ⇒ 按 §10 排查。（拔卡超过约 2–4 秒，看门狗会先走一次退出，见 §8；插回去会重新装，这是正常的。）

> 为什么热插行：载荷跑在**卡挂载回调**里，运行中插卡会再触发一次挂载，而那一刻文件系统早就挂好、
> 显示也初始化完了。✅ 真机 2026-12-07 canary：不插卡开机 → 插卡 → 卡上出现 `GX9TRIG.TXT`
> （[`reports/MORNING-CHECKLIST.md`](../reports/MORNING-CHECKLIST.md) §J）。

---

## 3. 日常用法：三种上卡方式

| 方式 | 步骤 | 出效果 | 证据 |
|---|---|---|---|
| **热插卡**（首选） | 不插卡开机 → 取景出来 → 插卡 | 约 3 秒（canary 记录 ≤5 秒） | ✅ 真机（2026-12-07 canary，此后换包一直走热插） |
| **二次开机** | 卡在机内（**关机后再插卡也行**）→ 电源开关关机 → 再开机（**不拔电池**） | 2–3 秒 | ✅ 真机 2026-12-12（navv34；判定树见 [`reports/lut-boot-timing-2026-12-12.md`](../reports/lut-boot-timing-2026-12-12.md) §6） |
| **冷启动第一次开机** | 装/换电池后直接开机 | **可能完全不生效** | ⚠️ 已知问题；二次开机或热插通常即可 |

**为什么“二次开机 2–3 秒”比“安装耗时”还快**：相机软关机不清 RAM，上一趟写进 RAM 的 LUT section
可能被相机自己的显示初始化直接消费掉，所以有时比载荷重新安装还早出画面；而正常的安装时间轴是
开机后约 4–6 秒（`SETTLE=3000` + 轮询 + 探针 + 装钩 + 第一次 apply）。
两种都正常，不用纠结。

---

## 4. 进菜单与键位（navv51 定稿）

**直通模式下点一下 Fn2** —— **按下就生效，不用等松开**。✅ 真机 2026-12-12（navv34）与
2026-12-13（navv50：`awaystate=menu`，菜单连开 136 秒、`held_ms=136042`）。

**预期**：屏幕被我们的菜单占住，第一页是 `Interface`；相机自己的取景停止刷新（这就是“占屏”）。
navv51 的版面是 **864 全宽三列**（L1 页轨 180 / L2 行轨 160 / 列表余宽，页眉 60 px、行高 52、7 行、
页脚基线 458），真实像素见 `artifacts/navv51-ui.png`（unicorn 跑 BIN 读 front buffer，不是 mockup）。

**键位表（navv51 定稿 —— 以这张为准）**

| 键 | 普通页 | 胶片页（十二格选择器，标题 `FILM`，右上 `7/9`） |
|---|---|---|
| ↑ / ↓ | 移动行 | 格内上下移动（**一格一行**） |
| ← / → | 翻页 | 格内左右移动（一格一格走） |
| — | — | **首行再按 ↑ = 上一页；末行再按 ↓ = 下一页**（不再在格网两头绕回） |
| `SET`（MENU/SET） | 进入编辑 / 确认 | 应用该胶卷（**画面立即换**），**菜单留在胶片页** |
| `BACK` | 取消编辑 / 退回 | 取消编辑 / 退回 |
| `Fn2` 一次 | 回取景（**不退出**，钩子与 LUT 都还在） | 同左；**再按一次**重新进菜单 |
| `Fn2` 长按 2 秒 | 释放并回原厂，屏上 `Restored: OK`（§8） | 同左 |

**这一版修掉的三个真机缺陷**（2026-12-13 navv50 上机现场，日志 `out/hwlog-2026-12-13-navv50-film.log`）：

1. **双触发**：一次按下被算两次（左右一格跳两格）。根因是两个生产者喂同一个 0→1 沿
   （5 ms 采样任务 + 交换钩子的每帧轮询）。navv51 改成**单消费者**：队列只补电平、不自己发事件，
   重复事件被抑制并计数（`awaydup=`，非零才打印）。
2. **胶片页键位冲突**：旧版左右也是翻页，网格页里用户期待"格内移动"。navv51 按上表分开。
3. **`SET` 后不退出 / Fn2 回不去**：navv50 真机 `awayex=0`、`page=0`（Fn2 没把页面带回取景）。
   navv51：`SET` 只置挂起位、选槽与 `LUTSEL` 落盘，**菜单留在胶片页**；`Fn2` 任意页一次回取景、
   再点一次回菜单。

**证据级别（必须看清）**：上面"Fn2 进菜单 / 长按 2 秒退出 / 菜单占屏"有真机日志；
**胶片页的键位语义、`SET` 后留在胶片页、Fn2 往返，都是 navv51 的 🧪 离线断言**
（`sh check51.sh`：1,690 条，1,688 绿 + 2 条点名红）。**navv51 本身还没上机**——
navv50 那趟恰恰是这三处键位的故障现场。三个缺陷各自的机器判据写在
[`reports/navv51-2026-12-13.md`](../reports/navv51-2026-12-13.md) §8。

> 点名作废的一条断言：`test_navv43_grid.py` 的 `UP wraps row 1 -> row 3 (0 -> 8)` 就是本轮
> **要求改掉**的行为（首行 ↑ 现在翻上一页），check51 把它逐条点名，不藏。

**如果按不出来**：短按仍可能落在两次采样之间（§10 第 13 条 / KI-03）。**再点一次**即可；
连续几次都不行，就长按 2 秒退出再重来，或者用硬退出（BACK + AF/AE 2 秒）。

### 4.5 画面为什么没有相机图标了（OSD 全关）

**如果你用的卡是"整会话 `OSDOFF=1`"（2026-12-13 之后按这个决定出的卡）**：相机自己的对焦框、水平仪、
直方图、网格、电池/快门/对焦指示都不再出现。**这是我们主动关的**，不是相机坏了、也不是取景坏了。
旧卡（navv34 / navv36 / navv40 / navv41 的默认配置）仍是 `OSDOFF=0`，还会看到这些图标。

**为什么关**：

- 相机 OSD 是**独立扫描平面，叠在我们的 UI 平面之上**（字段 A；叠层顺序 B+，依据是冻结帧上网格仍出现）。
  GX9 实测：显示影子块
  `0x05EE5DE4 + idx*0x400` 里有 `+0x1CC` / `+0x20C` 两个控制字，**`bit0` = 该平面使能**；
  叶子 `0x04066622` 把 `v[8]` 写 `+0x1CC`、`v[9]` 写 `+0x20C`。`v[7]` 是 **UI 平面（我们自己的帧）**，
  **碰它必黑屏**。
- 只在菜单占屏时关（navv38 的 `OSDMENU=1`），菜单出现的**第一帧**仍可能带对焦框（先合成、后关）。
  上游 NOVA 在接管屏幕期间**整段**把相机叠层关掉（GX80 用 `v[4..6]`）；队友 FuchaZ 在 GX9 上用
  **整个会话 `OSDOFF=1`**。FuchaZ 的 GX9 真机日志：
  武装时 `osd0=0x10001C40`（bit0=0），释放后 `0x10001C41`（bit0=1）。
- 我们以前在 AWAY 直通 + `OSDOFF=1` 时**跳过**了这件事（`osdskip=1`，navv28 起）——这些卡等于**一次都没装过**；
  现在改回整会话。

**代价（用户已同意）**：取景里看不到相机的**电池、快门速度、对焦框**等指示。要读这些，进相机自己的
播放/菜单界面（我们释放或让位时会走恢复路径）。

**怎么回退**（改卡上 `NOVAHOLD.CFG`，改完重新上卡）：

| 想要 | 配置 | 说明 |
|---|---|---|
| 整会话关（推荐、与上游一致） | `OSDOFF=1` | 相机 OSD 全程不显示 |
| 只在菜单里关 | `OSDOFF=0` + `OSDMENU=1` | navv38 起的菜单级方案；第一帧可能仍带框 |
| 完全不关 | `OSDOFF=0` + `OSDMENU=0` | 画面与 navv39 基线一致 |

> **不要直接写 `0x05EE5DE4+0x1CC`**：相机自己的 builder 会按它当时的状态重建记录，裸写会被盖回来。
> 我们只走可见性 applier `0x0407F9AA` + 固件自己的重放，并且 `v[7]` 一个字节都不碰。
> 状态：这是 2026-12-13 的决定；**我们自己的整会话卡真机未验**（FuchaZ 的 GX9 记录是旁证）。

---

## 5. 换 look

### 5.1 换卡上的 `NOVALUT.BIN`（唯一真机验证过的方式）

1. 按住 Fn2 2 秒退出（看到 `Restored: OK`）。
2. 电源开关关机，取卡。
3. 在电脑上把新的 `NOVALUT.BIN` **覆盖**到卡根目录。**文件名不能改，长度必须还是 2,948 B。**
4. 重新上卡（热插或二次开机）。

**为什么必须换文件、不能只“改内容”**：卡表头里有一个 4 字节 serial，固件靠它判断“这张表变没变”、
要不要重传。转换器默认用**节点内容哈希**当 serial，所以换表就换签名；`--serial` 是给复刻老表用的，
**不要拿它把新表钉成旧签名**（固件会以为没变而跳过上传）。

### 5.2 多槽（一张卡放多个 look）—— 只有 navv33，且**真机未验**

- slot 0 = `NOVALUT.BIN`；slot 1..7 = `NOVALU0.BIN`..`NOVALU6.BIN`（`LUTNAME0..7` 可改名，8.3）。
- CFG 写 `LUTSLOT=0..7` 选开机槽；菜单第 4 行 `LUT slot` 当场切。
- 槽号不持久化：重启回到 CFG 的 `LUTSLOT`。
- **🧪 只有离线证据（navv32/navv33 的断言）**，真机一次都没跑过。要用请自己先小步验证。

> §5.2 的 8 槽位（navv32/33）与 §5A 的 12 格选择器（navv39 起）是**两条不同的路**，不要混用：
> 12 格读的是 `NOVALU0..11.BIN`，8 槽位读的是 `NOVALUT.BIN` + `NOVALU0..6.BIN`，页面也不同。

---

## 5A. 胶卷选择器怎么用（navv39 起）

`Looks` 页从三行文字变成 **4×3 = 12 个胶卷筒**：每格上半是这条 look 自己的颜色烘表（4 个探针色 +
11 级灰楔），下边是名字。**看图选，不用先换卡。**

### 5A.1 界面与按键（navv51 定稿）

| 动作 | 键 | 结果 |
|---|---|---|
| 移动选中格 | ← / →（左右一格）、↑ / ↓（上下**一行**） | 琥珀框移到相邻格；到格网边界**不再绕回** |
| 换页 | 首行按 ↑ = 上一页；末行按 ↓ = 下一页 | 翻到相邻页；普通页仍是 ← / → 翻页 |
| 应用这张 look | `SET` | 立刻把 `NOVALU<n>.BIN` 写进 LUT section（画面当场变），**菜单留在胶片页**，可以接着选 |
| 回取景 | `Fn2` 一次 | 回实时取景；刚选的 look 保持；**再按一次**回菜单 |
| 退出 | 按住 Fn2 约 2 秒 | `Restored: OK`（§8） |

> **这张表是 navv51 的离线契约**（`test_navv43_grid.py` 315 条 + `test_navv51_merge.py` M12）。
> 真机上验证过的是**两件不同的事**：navv40 的**界面**（`ui=Film rows=12 sel=8`，12 格画出来、方向键能移）；
> 以及 navv50 的**故障现场**（`filmpend=0` = 胶片页 `SET` 根本没触发，`page=0` = 页面状态被双触发带偏）。
> `SET` 换表、`LUTSEL` 记住、首末行翻页**都还没在真机上成立**。

- 12 格 = `NOVALU0.BIN` … `NOVALU11.BIN`；**`NOVALUT.BIN` 是开机默认那张**（发布卡里通常与某一格同字节）。
- 名字读卡根 `NOVALU.TXT`（一行一个）；没有就用载荷里烘死的名字。
- 页面上的色卡是**离线用真实 9³ 表算好、烘进载荷的**，运行期没有图像解码/插值；没有 `NOVASW.BIN` 也能画。

### 5A.2 记住选择

`SET` 成功后写卡根 `NOVAUI.CFG` 的 `LUTSEL=n`（同时写 `LUTSTR=4`），**关机再开仍停在这条**：
开机 arm 先读 `LUTSEL`，有 `0..11` 就应用 `NOVALU<n>.BIN`；读不到/越界才回落 `NOVALUT.BIN`。
（这一条是 navv39/navv41 的**离线断言**；真机未验。）

### 5A.3 缺表 / 坏表怎么回退

| 情况 | 行为 |
|---|---|
| 该格 `NOVALU<n>.BIN` 缺失 / 太短 / CRC 错 / 节点越界 | **section 与 `NOVAUI.CFG` 一个字节都不改**，底部提示"没有胶片表 / 未应用"；选择停在原处 |
| 开机时 `LUTSEL` 指的文件缺失/坏 | 回落 `NOVALUT.BIN` 的 arm 路径（画面仍有默认 look） |
| 连 `NOVALUT.BIN` 都没有 | 回落恒等表（= 没有 LUT）；菜单仍能用 |
| 没有 `NOVAUI.CFG` | 照常画格子，默认高亮来自 `SEL`/第 0 格；`SET` 时新建该文件 |

### 5A.4 当前状态（务必先看）

- **界面在真机上成立**：2026-12-12 22:35 navv40，日志 `ui=Film rows=12 sel=8`（12 格真的画出来了）。
- **但 navv40 的 LUT 是关的**：同一行 `apbl=0`（`lutf=926`），画面不会变。根因已定位：卡上
  `NOVAHOLD.CFG` **616 B** 超过旧读缓冲 **511 B**，`AWAY=1` 被截断丢弃。navv41 已离线修好
  （缓冲 2048 B / 超限打 `cfgtrunc=1` / arm 门 `AWAY|LUTARM` / 三档表回落）。
- **这条回归已经有真机答案**：navv45 真机 `cfg=47 awaycfg=1 lutarm=1 luton=1 apbl=2`，
  navv50 真机 `luton=1 lutf=8153 apbl=8153` —— "CFG 被截断 ⇒ LUT 整趟不开"不再成立。
- **还缺的是选择器自己的那一步**：navv50 真机 `filmpend=0 filmapply=0`，说明胶片页的 `SET` **一次都没触发**
  （同趟 `page=0 awayex=0`，页面状态被双触发带偏）。navv51 的 `SET`/首末行翻页/Fn2 往返只有 🧪 离线断言
  （`test_navv43_grid.py` 315 条 + `M12`），**navv51 未上机**。
- **日常换 look 的稳妥做法仍是 §5.1**（直接换卡上的 `NOVALUT.BIN`）：它每一步都有真机日志，
  而选择器要等 navv51 上机。

---

## 6. 调强度

三个地方，按优先级：

| 层级 | 怎么做 | 生效 | 持久 |
|---|---|---|---|
| **卡级**（最可靠） | 改 `NOVAHOLD.CFG` 的 `LUTSTR=0..4` | 下次上卡 | ✅ 卡上文件 |
| **菜单级** | `Looks` → `LUT strength` → `SET` → ↑/↓ 选 `0%`/`25%`/`50%`/`75%`/`100%` → `SET` | 立刻（写 section） | 顺手存进卡上 `NOVAUI.CFG`，**但下次开机卡上的 `LUTSTR` 优先** |
| 不写键（`LUTSTR` 缺席） | — | — | 退到 `NOVAUI.CFG` 里存的那一档，默认 100% |

**陷阱**：`LUTSTR=0`（或菜单里选 `0%`）**等于没有 LUT**——它是恒等表，画面和没装一样。
“我明明装了 LUT 却没变化”最常见的原因就是这个。

---

## 7. 换一张卡 / 换一个版本

1. 按住 Fn2 2 秒退出（`Restored: OK`）。
2. 电源开关关机（**不要在菜单里直接关机** —— GX9 关机不清 RAM，补丁会留着）。
3. 换卡。
4. 上卡。

> 换版本也一样。若上一次没退出就换了卡，新卡会被身份闸门拒绝；**先按 Fn2，再拔电池 ≥2 分钟**。

---

## 8. 退出与彻底回原厂

**四条退出路径，走同一条释放路径**（`nova_release_run()`，navv22 起统一）：

| 触发 | 怎么做 | 证据 |
|---|---|---|
| 按住 Fn2 约 2 秒 | 直通、菜单里都行 | ✅ 真机 2026-12-12 |
| 菜单最后一行 `Exit NOVA` + `SET` | 在菜单里 | 🧪 离线（navv22 断言） |
| **BACK + AF/AE 一起按住 2 秒** | 硬退出；**菜单卡住、按键不灵时用这个** | 🧪 离线（navv22 / navv31 断言） |
| 拔卡 | 看门狗每 2 秒探测一次，连续两次打不开卡上文件就当卡已拔出 | 🧪 离线（navv22），真机未验 |

**预期**：屏幕出现 `Restored: OK`（约停 2 秒），然后回到相机原厂行为。
日志：`rel=0` = 原字节已恢复并回读一致；**直通卡上按住 Fn2 走的是硬退出路径**，所以会打
`exit=hard` + `restore=ok`、`rbad=0`、`rsite=<本次改过的站点数>`。唯一不打 `exit=` 的是
**`AWAY=0` 菜单模式下按 Fn2 的 `EXIT_FN2`**（为了和 navv19 的日志逐字节一致），它只在失败时打
`restore=FAIL`。

**彻底回原厂（连 RAM 也清干净）：**

1. 走上面任意一条退出路径，看到 `Restored: OK`。
2. 用**电源开关**关机。
3. **拔电池 ≥2 分钟** —— 关机不清 RAM，这一段等的是 RAM 掉电。
4. 取卡。
5. **不带卡开机** = 原厂相机。

> **热拔卡也会退出**（`EXITWATCH=1` 默认）：约 2–4 秒后看门狗走释放路径，插回去会重新装一遍。
> 所以“换卡内容”其实是一次自动退出 + 自动重装，不需要额外操作——但**日志会被这次退出改写**。

---

## 9. 日志判读（卡根 `NOVAHOLD.LOG`）

日志是**截断写**：`when=install`（安装那一刻）会被 `when=final`（每 200 帧的摘要）覆盖。
**想留某一趟的安装行，就别让它跑到第 200 帧**——或者干脆只读 `when=final`，判据是一样的。

一张好卡的 `when=final` 行（2026-12-12 navv34 真机，节选）：

```
verdict=HOOKED ... when=final frames=401 suppressed=133 passed=268
lutcard=1 lutstr=4 lutstrp=100 lutf=995 apbl=995 apfix=0 lutlive=1
away=1 awaystate=menu awaytap=1 awayseen=1 awayfn2=214 awaykp=5 awaykptask=1
```

| 字段 | 好值 | 含义 |
|---|---|---|
| `verdict` | `HOOKED` | 装上并跑到了写日志这一步。`REFUSE why=0x…` 是被门拒绝（按 `why` 查报告） |
| `when` | `install` / `final` | 安装行 / 每 200 帧的摘要 |
| `away` | `1` | 直通模式在跑 |
| `awaystate` | `pass` / `menu` | `pass`=取景；`menu`=我们的菜单占屏 |
| `awaytap` / `awayseen` / `awayfn2` | ≥1 / ≥1 / 毫秒 | Fn2 点按被记到几次 / 看到几次按下沿 / 最后一次按了多久 |
| `awaykp` / `awaykptask` | `5` / `1` | 快采样周期 ms / 采样任务建起来了 |
| `luthook` | `1` | LUT 钩子装着 |
| `lutcard` | `1` | `NOVALUT.BIN` 过了魔数/长度/CRC；`0` 看 `lutcardwhy`：`0x67` 缺失/打不开，`0x68` 头或 CRC 错，`0x69` 节点越界 |
| `lutstr` / `lutstrp` | `4` / `100` | 卡表原样 / 百分比；`0`/`0` = 恒等表 = 没有 LUT |
| `lutf` / `apbl` | 在涨 | 固件调用 LUT apply 的次数（`apbl` = dispatcher 路径） |
| `apfix` | `0` | `>0` = 走了 fixed-image 路径（那条路径每帧把 section 清零） |
| `rel` / `restore` / `rbad` / `rsite` | `0` / `ok` / `0` / 站点数 | 释放结果：`rel=0` = 原字节已恢复并回读一致；`restore=ok rbad=0` 跟着 `exit=` 一起打印（`AWAY=0` 的 `EXIT_FN2` 除外） |
| `exit` | `menu` / `hard` / `card` | 哪条路退出的：**直通卡按住 Fn2 = `hard`**；`Exit NOVA` 行 = `menu`；拔卡 = `card`（`AWAY=0` 菜单模式按 Fn2 的 `EXIT_FN2` 不打这个字段） |
| `guard` / `stale` | `0/0` · `1/N` · `2/…` | navv47 开机守卫的三态：`0` = 7 个站点全是原厂字（干净）；`1` = 清掉上一趟**我们自己的**残留 `stale=N` 个并回读一致；`2` = 站点上是**别人的**字 ⇒ 整趟拒绝、零字节写，此时附 `gwhy=0x… gsite=0x… gsitew=0x…`。**`AWAY=1` 的每一趟都打印**，所以 `guard=0 stale=0` 本身就是"守卫跑过、没找到残留"的卡上事实 |
| `fuse_kept<N>` | 出现即"跨开机记录还在" | navv49+ 的 RAM 熔断：**读到一条有效记录**，`N` = 这一趟之前它已经记录过几次开机。**第二次开机能看见 `fuse_kept1` ⇔ 这条记录跨过了那次关机/复位**（§12.1d 就是这种；也是"复位不清 DRAM"的实验读数） |
| `fuse_fail<N>` / `fuse_try<N>` | 出现即"在循环里" | `fuse_fail<N>` = 这一趟继承的**连续未证明**次数（0 不打印）；`fuse_try<N>` = 这一趟自己写下的计数，**只在 >1 时打印**（说明本趟已经在一轮 loop 里面） |
| `fuse` | `ok` / `recovered` | `ok` = 这一趟**自证成功**（活满 30 s / 120 次交换，或完整释放）；`recovered` = 操作者在这一趟清掉了熔断记录（`NOVAFUSE.OK` 或开机按住 Fn2+SET）。两个都没有 = 熔断这一趟什么都没做（首次开机的正常形态） |
| `geochg` | 不出现 / `1`、`2`… | 交换之间几何（`w/h/stride/front`）变了几次；**只在 >0 时打印**。出现即说明相机中途切过分辨率，我们往**新 front** 重绘了一帧（竞品 novax9 正栽在这上面） |
| `awaydup` | 不出现 / `N` | navv51 的新字段：被抑制的**重复按键事件**数（同一个 0→1 沿被两个生产者各喂了一次）。**只在非零时打印**；若真机上常驻非零 ⇒ 去重还在救场，把这个日志报上来 |

navv50 真机（2026-12-13，`out/hwlog-2026-12-13-navv50-film.log` boot#1）里这些字段长这样：

```
boot#1 t_entry=656 ... seal=0 guard=0 stale=0 refuse=- fuse=ok when=final verdict=HOOKED ... cfg=47 cfgfile=1 awaycfg=1 holdmax=1800000 lutarm=1
frames=2279 suppressed=400 passed=1879 ... held_ms=136042
away=1 awaystate=menu awaysw=1 apass=1878 asupp=400 ... awayktcb=4 awayktlive=1 awayktask=21600 awaykpri=120 ... awayqpush=9 awayqpop=9 awayqdrop=0
filmpend=0 filmapply=0 filmread_ms=0 filmto=0 filmcfg=0 lutrt=0
```

判读：`guard=0 stale=0` = 守卫跑过、没有残留要清；`fuse=ok` = 这一趟自证成功（活 136 s）；
`awaystate=menu` + `asupp=400` = 菜单真的占屏；`awayktlive=1` = 5 ms 采样任务**这次真的跑起来了**
（navv45 那趟是 `0`）；`awayqdrop=0` = 环形队列没丢事件；
`filmpend=0 filmapply=0` = 胶片页 `SET` **一次都没触发**（navv51 ③ 的现场，修法见 §4）。

> ⚠️ `lutflags=0x07` / `lutmode=7` 在 navv34 及更早是**编译期常量**，不能当证据；navv35 起才打印真值。

---

## 10. 故障排查表

| # | 现象 | 最可能原因 | 怎么确认 | 怎么做 |
|---|---|---|---|---|
| 1 | 冷启动第一次开机没效果 | 这一趟载荷没跑到 install（loader 读卡不利索 → 自检静默返回） | 卡上有没有 `NOVAHOLD.LOG` | 二次开机或热插重来（§2–3） |
| 2 | 热插了，完全没反应，卡上无日志 | `GX9LDR.BIN` 名字/大小不对、卡没插好、复制不完整 | 核对 270,824 B、sha256 前 8 位 `ac918b7d`、8.3 名 | 改好后重插；换一张卡试 |
| 3 | 有日志但 `verdict=REFUSE why=0x…` | 被门拒绝（IDGATE / SAFE / 取不到显示记录） | 看 `why` | 上次会话没退出 → 先 Fn2，再拔电池 ≥2 分钟；换版本同理 |
| 4 | `lutcard=0` | `NOVALUT.BIN` 长度/头/CRC 不对 | `lutcardwhy`：`0x67`/`0x68`/`0x69` | 重新生成（`tools/cube2novalut.py`），核对 2,948 B |
| 5 | 日志健康（`lutf` 在涨）但画面不变 | ① 走了 fixed-image 路径（`apfix>0`）② 固件门闸判“这张表已加载” ③ 这个 look 本来就太轻 | ①看 `apfix` ②同会话把强度 0%→100% 切一次（强制换签名） | ①③换张更明显的表试 ②等 navv35 的门闸修法（离线） |
| 6 | 画面有 look，但 Fn2 按不出来 | 短按落在两次采样之间被整次丢失 | `awaytap` 有没有涨 | 再点一次；必要时长按 2 s 退出重来；navv34 已把采样做到 5 ms |
| 7 | 菜单能进，改强度没反应 | `LUT On/Off=OFF`、`LUT select=Identity`、或强度 0% | 三行的值 | 改成 `ON` / `Card file` / `>0%` |
| 8 | 退出后画面还带 look | 释放没走完 / 又插了卡 | 屏幕有没有 `Restored: OK`；日志 `rel=0`（或 `restore=ok rbad=0`） | 再按住 Fn2 2 s；不行用 BACK+AF/AE 2 s；再不行拔电池 |
| 9 | **相机反复重启，伴随咔哒/闷响** | boot loop 反复给 IBIS 上电 | 目视 + 声音 | **立刻断电：先拔电池，再拔卡**，见 §11 |
| 10 | 卡上日志只有一行 / 看不出哪一趟 | 截断写：`final` 覆盖了 `install` | 看 `when=` | 下次先电源开关关机再取卡；或只看最后一次 |
| 11 | 换卡后提示/什么都按不动 | 上次会话没退出，补丁留在 RAM，身份闸门拒绝新卡 | 日志 `REFUSE why=0x35` | 先 Fn2，再拔电池 ≥2 分钟 |
| 12 | 菜单里直接关机了 | 软开关不清 RAM | — | 下次开机照常可用；养成“先 Fn2 再关机”的习惯 |
| 13 | **连按几次才翻页 / 单击丢 / 按一下跳两格** | ① 旧卡按键事件是**一个 latch，不是队列**（KI-03）；navv40 那趟 84 次交换 / 15.455 s（≈184 ms/次）② **双触发**：采样任务与交换钩子喂同一个 0→1 沿 | `awaytap` 涨了但菜单没动 ⇒ ①；**按一次跳两格** ⇒ ②；`awaydup=` 非零就是 ② 还在发生 | 按慢一点、按住再松；② 已由 **navv51 修成单消费者**（离线）；环形队列本体**已在 navv50 真机跑起来**（`awayktlive=1 awayqpush=9 awayqpop=9 awayqdrop=0`） |
| 14 | **取景/菜单里没有相机的电池、快门、对焦框** | 正常：整会话 `OSDOFF=1` 把相机 OSD 关了（§4.5） | 把 `OSDOFF=0` 改回来就出现 | 不用修；只想菜单里关 → 见 §4.5 的回退表 |
| 15 | 菜单挂一会儿自己退回取景 | 旧卡的 `HOLD=` / `FRAMES=` 预算（自加的 60 s 上限是历史）；navv41 起 `HOLDMAX` 默认 30 min | 日志 `held_ms` / `exit=` | 改大 `HOLD`（navv41 受 `HOLDMAX` 约束）或升级 |
| 16 | **卡插电脑提示“需要修复” / 相机插卡卡死（写卡符号常转、画面冻结）** | exFAT 文件系统损坏（Windows 报 `OperationalStatus: Full Repair Needed`） | Windows 侧检查；相机端卡死只能拔电池 | **机内格式化**（先备份照片）；**拔卡前一定“安全弹出”**；卡死时 关机 → 拔电池 → 拔卡 |
| 17 | **选胶卷按 `SET` 了但画面不变** | ① navv40 卡：该版 LUT 回归（`apbl=0`，KI-02）② navv50 卡：胶片页 `SET` 根本没触发（`filmpend=0 filmapply=0`，KI-09） | 日志 `apbl=` / `filmpend=`；`cfg=30` 说明 CFG 被截断 | ① 换 navv46+ 的卡（CFG 修复已被 navv45/navv50 真机证实）② 等 navv51 上机（`SET` 留在胶片页 + 首末行翻页已按 KI-09 修，🧪 离线） |

---

## 11. 安全红线

1. **崩溃 → 自动重启循环，必须同时拿掉电池和卡。**
   反复重启会反复给 IBIS（防抖）上电，伴随咔哒声或闷响。另一条路线（`Mujito123/NAJMAH-GX9`）的
   README 明确警告：这种循环要**电池和 SD 一起拔**，否则可能损坏 IBIS 硬件。
   **这是对手的自述、没有实例（⚠️ C 级），但代价太高，按最坏情况处理。**
   操作顺序：**先拔电池断电，再取卡**；下次上电前两样都必须是空的。
2. **不要在菜单里直接关机。** GX9 的电源开关是软开关，关机不清 RAM；先 Fn2 退出。
3. **不要热拔卡“看看会怎样”。** navv22 起拔卡约 2–4 秒后会触发释放并改写日志——不危险，但会破坏你要
   比较的那一趟现场。
4. **一张卡只改一个变量。** 多变量实验失败时无法归因，这是踩过的坑。
5. **拔电池不是万能恢复。** 它清 RAM，但对“反复重启”这种状态有硬件风险（见第 1 条），
   而且会把你要查的现场一起清掉。能先读日志就先读。

---

## 12. 证据附录

### 12.1 2026-12-12 navv34 真机日志（全文）

卡上 `NOVAHOLD.LOG`，`when=final` 摘要，navv34 + 反相表 + `AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5`：

```
NOVA-GX9 NOVANAV-EDIT v1 gxld=0x000421C0 seal=0 refuse=- when=final verdict=HOOKED why=0x00000000 cfg=38 cfgfile=1 site=0x0480A442 slot=0x03E9F098 stub=48 cleaned=0 rel=0 sitew=0xB5704A40
rec=0x07F98198 surf=0x0977A200 idx=1 idxflips=0 w=1280 h=720 stride=5120 front=0x09DB0800 back=0x09A2C800 mfb=0x09DB0800/0x09A2C800
frames=401 suppressed=133 passed=268 skip=0 eglw=133 rerenders=0 intact=17/17 repairs=0 rep_bands=0 composed=1 panelw=864 waited=0 held_ms=16600 band0=0x183B5E01
ui=Interface rows=4 sel=0 tw=1527
nav keyaddr=0x062191A8 keybad=0 keys=1 sel=0 fullsel=0 fullval=0 page=0 pages=9 fullpage=0 pagesw=0 pageblocked=0 scrolls=0 osdreq=1 osdoff=0 osdarm=0 osdst=0 osd0=0x00000000 osdsite=0x00000000 osdrel=0 mutereq=0 mute=0 mutest=0x00000000 muteq=0 mutel=0
lutprobe=0 luthook=1 lutst=1 luton=1 lutsel=1 lutcard=1 lutw=2 lutf=995 lutr=995 apbl=995 apfix=0 lutobs=0 lutrel=0 lutflags=0x07 lutmode=7 lutstr=4 lutstrp=100 lutstrsrc=0 lutstrset=1 lutcfgw=0 lutlive=1
away=1 awaystate=menu awaysw=1 apass=267 asupp=133 awayent=1 awayex=0 awaybad=0 awaylut=1 awaylutw=0 awaydot=0 awaydots=0 awaykey=0x00000080 awaytap=1 awayseen=1 awayfn2=214 awaypix=0x16 awaydb=0 awayboth=1 awaylog=1 awaykp=5 awaykptask=1 awaypoll=0 awayhit=0 awayedge=0 awayfed=0 awaykwn=0 osdskip=1 smpcfg=1 actlr=0x00006040 smpbit=1 smpsync=5 smplock=5 smplocal=0 keyreads=400 redraws=0 navbands=0 mode=NAV val=0 edits=0 editbands=0 modebands=0 hintbands=0 toasts=0 m_up=0x00000008 m_down=0x00000010 m_set=0x00001000 m_back=0x00000480 m_afae=0x00000400 m_prev=0x00000040 m_next=0x00000020
bands=10 h0=183B5E01 h1=84482AEA h2=17FDCF58 h3=CDC4AC3A h4=37F98753 h5=E1C4E7A3 h6=6D8EF81D h7=246D987E h8=1D04C8F5 h9=88DE760E
probe=0
```

判读：`awaystate=menu` + `suppressed=133` = 菜单真的占屏 133 次交换；`awaytap=1 awayfn2=214` = 抓到一次
214 ms 的点按；`lutf=995 apbl=995 apfix=0` = LUT 一直走 dispatcher 路径；`rel=0` = 这一趟还没释放。

### 12.1b 2026-12-12 20:35 青橙（navv36）真机日志（全文）

工作区 `out/hwlog-2026-12-12-navv36-teal-jpeg.log`（不在 git 里，所以全文抄在这里）：

```
NOVA-GX9 NOVANAV-EDIT v1 gxld=0x00042A28 seal=0 refuse=- when=final verdict=HOOKED-THEN-RELEASED why=0x00000000 cfg=39 cfgfile=1 site=0x0480A442 slot=0x03E9F098 stub=48 cleaned=0 rel=0 sitew=0xB5704A40 wd=1 exit=hard released=1 restore=ok rsite=2 rbad=0 osd=0/0 lutrb=1404415865/1404415865
site=0480A442:B5704A40/B5704A40
site=0403F31E:FB37F7FF/FB37F7FF
rec=0x07F98198 surf=0x0977A200 idx=1 idxflips=0 w=1280 h=720 stride=5120 front=0x09DB0800 back=0x09A2C800 mfb=0x09DB0800/0x09A2C800
frames=4069 suppressed=1779 passed=2290 skip=0 eglw=1779 rerenders=2 intact=215/215 repairs=0 rep_bands=0 composed=1 panelw=864 waited=0 held_ms=319621 band0=0x7294CA0F
ui=Looks rows=3 sel=2 tw=1130
nav keyaddr=0x062191A8 keybad=0 keys=77 sel=2 fullsel=2 fullval=0 page=6 pages=9 fullpage=6 pagesw=8 pageblocked=0 scrolls=9 osdreq=1 osdoff=0 osdarm=0 osdst=0 osd0=0x00000000 osdsite=0x00000000 osdrel=0 mutereq=0 mute=0 mutest=0x00000000 muteq=0 mutel=0
lutprobe=0 luthook=1 lutst=0 luton=0 lutsel=1 lutcard=1 lutw=10 lutf=18588 lutr=18574 apbl=18574 apfix=14 lutobs=0 lutrel=0 lutflags=0x52 lutmode=1404415865 lutunit=3821887476 lutsig=0xCD7A344C4D58334C lutshadow=0x0000000000000000 lutshadowok=1 lutnonce=0x2AD70DCD lutnstep=0 lutlr0=0x0403F322 lutnonceon=1 t_install_ms=3775 lutstr=0 lutstrp=0 lutstrsrc=0 lutstrset=5 lutcfgw=4 lutlive=1
away=1 awaystate=off awaysw=8 apass=2290 asupp=1779 awayent=5 awayex=4 awaybad=0 awaylut=1 awaylutw=0 awaydot=1 awaydots=2286 awaykey=0x00000080 awaytap=8 awayseen=8 awayfn2=2036 awaypix=0x16 awaydb=0 awayboth=1 awaylog=0 awaykp=5 awaykptask=235 awaykpset=1 awayktcb=4 awayktlive=0 awayktask=0 awaywdpoll=0 awaywdfed=0 awaypoll=0 awayhit=0 awayedge=0 awayfed=0 awaykwn=0 osdskip=1 smpcfg=1 actlr=0x00006040 smpbit=1 smpsync=8 smplock=8 smplocal=0 keyreads=4021 redraws=25 navbands=120 mode=NAV val=0 edits=9 editbands=81 modebands=52 hintbands=12 toasts=11 m_up=0x00000008 m_down=0x00000010 m_set=0x00001000 m_back=0x00000480 m_afae=0x00000400 m_prev=0x00000040 m_next=0x00000020
bands=10 h0=7294CA0F h1=EEC6ABA4 h2=E3343CB9 h3=0353DE5D h4=A11636B3 h5=6551E70A h6=FD9A3D4B h7=09BF2BC9 h8=A6EE0DBB h9=88DE760E
probe=0
```

**判读与边界**：`apbl=18574`（不是安装行的 1）证明 LUT 引擎在整个会话里一直在写 section；
但这是**释放瞬间的 final 摘要**——`lutstr=0 lutstrp=0 lutstrset=5` 说明整趟调过 5 次强度、释放时停在 0%。
"取景看到青橙、照片也带青橙"来自**操作者 20:33 的目视**（三张照片在工作区
`out/teal-jpeg-photos/`），不是从这一行字段推出来的。两条证据要一起看。

### 12.1c 2026-12-12 22:40 navv40 胶卷选择器真机日志（全文）

工作区 `out/hwlog-2026-12-12-navv40-film.log`：

```
NOVA-GX9 NOVANAV-EDIT v1 gxld=0x0004485C seal=0 refuse=- when=final verdict=HOOKED-THEN-RELEASED why=0x00000000 cfg=30 cfgfile=1 site=0x0480A442 slot=0x03E9F098 stub=48 cleaned=1 rel=0 sitew=0xB5704A40
rec=0x07F98198 surf=0x0977A200 idx=1 idxflips=0 w=1280 h=720 stride=5120 front=0x09DB0800 back=0x09A2C800 mfb=0x09DB0800/0x09A2C800
frames=85 suppressed=84 passed=1 skip=0 eglw=84 rerenders=0 intact=10/10 repairs=0 rep_bands=0 composed=1 panelw=864 waited=0 held_ms=15455 band0=0x855808E4
ui=Film rows=12 sel=8 tw=938
nav keyaddr=0x062191A8 keybad=0 keys=17 sel=8 fullsel=8 fullval=0 page=6 pages=9 fullpage=6 pagesw=5 pageblocked=0 scrolls=0 osdreq=0 osdoff=0 osdarm=0 osdst=0 osd0=0x00000000 osdsite=0x00000000 osdrel=0 mutereq=0 mute=0 mutest=0x00000000 muteq=0 mutel=0
lutprobe=0 luthook=1 lutst=0 luton=0 lutsel=0 lutcard=1 lutw=0 lutf=926 lutr=0 apbl=0 apfix=0 lutobs=0 lutrel=0 lutflags=0x07 lutmode=7 lutstr=4 lutstrp=100 lutstrsrc=1 lutstrset=1 lutcfgw=0 lutlive=1 smpcfg=1 actlr=0x00006040 smpbit=1 smpsync=8 smplock=8 smplocal=0 keyreads=84 redraws=0 navbands=0 mode=NAV val=0 edits=0 editbands=0 modebands=0 hintbands=1 toasts=1 m_up=0x00000008 m_down=0x00000010 m_set=0x00001000 m_back=0x00000480 m_afae=0x00000400 m_prev=0x00000040 m_next=0x00000020
bands=10 h0=855808E4 h1=7BFDA0A3 h2=1C8090AC h3=066B83C0 h4=863CCAD9 h5=68821B79 h6=B55EC058 h7=003B59F9 h8=2EA4824C h9=62AFEAB9
probe=0
```

**判读**：`ui=Film rows=12 sel=8` = 12 格界面真在屏上（代码 `page=6`，即右上 `7/9`；选中第 8 格）；`apbl=0` = LUT 一次都没写；
`cfg=30` = 只解析到 30 个键（616 B 的 CFG 被截在 511 B，`AWAY=1` 丢失）；`held_ms=15455` = 15.5 秒后
被 `HOLD` 预算释放。这四项合起来就是 KI-02。

### 12.1d 2026-12-13 navv50 真机日志（守卫 + 熔断 + 菜单；`when=final` 节选）

工作区 `out/hwlog-2026-12-13-navv50-film.log`，两趟（boot#1 / boot#2）。**这不是全文**——
10 行 × 每行 200+ token 太长，这里只抄与新字段有关的部分；字段顺序与卡上一致：

```
boot#1 t_entry=656 NOVA-GX9 NOVANAV-EDIT v1 gxld=0x00045FD8 seal=0 guard=0 stale=0 refuse=- fuse=ok when=final verdict=HOOKED why=0x00000000 cfg=47 cfgfile=1 awaycfg=1 holdmax=1800000 lutarm=1 site=0x0480A442 slot=0x03E9F098 stub=48 cleaned=0 rel=0 sitew=0xB5704A40
frames=2279 suppressed=400 passed=1879 skip=0 eglw=400 rerenders=0 intact=50/50 repairs=0 rep_bands=0 composed=1 panelw=864 waited=0 held_ms=136042 band0=0x183B5E01
lutprobe=0 luthook=1 lutst=1 luton=1 lutsel=1 lutcard=1 lutw=4 lutf=8153 lutr=8153 apbl=8153 apfix=0 … t_install_ms=3750 lutstr=4 lutstrp=100 lutstrsrc=1 lutstrset=2 lutcfgw=0 lutlive=1
away=1 awaystate=menu awaysw=1 apass=1878 asupp=400 awayent=1 awayex=0 awaybad=0 awaylut=1 … holdms=1800000 holdmax=1800000 … awaytap=1 awayseen=1 awayfn2=175 … awaykp=5 awaykptask=235 awaykpset=1 awayktcb=4 awayktlive=1 awayktask=21600 awaykpri=120 … awayqpush=9 awayqpop=9 awayqdrop=0 …
filmpend=0 filmapply=0 filmread_ms=0 filmto=0 filmcfg=0 lutrt=0
```

**判读**：

- `guard=0 stale=0` = 开机守卫跑过、7 个站点全是原厂字（**没有残留要清**）；`fuse=ok` = 熔断这一趟自证成功。
- `frames=2279 held_ms=136042` = 菜单连开 **136 秒**、这一趟**没有复位**（navv45 那趟 ≈1 s 就复位，KI-06）。
- `luton=1 lutf=8153 apbl=8153` = LUT 整趟在写（`t_install_ms=3750`）；`awaystate=menu` + `asupp=400` = 菜单真的占屏。
- `awayktlive=1 awayktask=21600 awaykpri=120` = **5 ms 采样任务这一次真的跑起来了**（navv45 是 `0`）；
  `awayqpush=9 awayqpop=9 awayqdrop=0` = 环形队列没有丢事件。
- `awayex=0` + `page=0` + `filmpend=0` = 这一趟的三个缺陷现场（Fn2 没回到取景、页面状态被带偏、
  胶片页 `SET` 没触发），navv51 的 ①②③ 就是照这三条修的（[`reports/navv51-2026-12-13.md`](../reports/navv51-2026-12-13.md) §8）。

**boot#2 的那一条（DRAM 实验）**：第二趟安装行出现 **`fuse_kept1`** ⇒ navv49/navv50 那条 32 B 记录
**跨过了这次关机/复位** ⇒ **DRAM 保留成立**（这是 RAM 熔断方案的生死前提）。
第二趟其余读数：`guard=0 stale=0 frames=272 held_ms=28215`、`awayent=3 awayex=2 awaytap=5`、`keys=25`。

> **证据边界（照实说）**：记录这次读数的是 2026-12-13 工作区那份日志；**当前留在工作区里的副本只保留了
> boot#1 的 10 行**（boot#2 的摘要在 [`reports/navv51-2026-12-13.md`](../reports/navv51-2026-12-13.md) §8
> 与台账里；boot#1 的全文就是上面这段）。要复现，下一次上机时把两趟日志分别另存。

### 12.2 已归档的真机日志

| 日志 | 日期 | 证明了什么 | 在哪 |
|---|---|---|---|
| `hwlog-2026-12-12-navv28-away-lut.log` | 12-12 | 取景 + JPEG 带 LUT（122 行，行首 `awaylut=1`） | 仓库 [`docs/hwlogs/`](hwlogs/) |
| `hwlog-2026-12-11-navv18-coldboot.log` 等 4 份 | 12-11 | 菜单线 10 项（满屏 864 / 9 页 / 8 键位 / `0x0016` 真写…） | 仓库 [`docs/hwlogs/`](hwlogs/) |
| `hwlog-2026-12-12-navv34-away-menu.log` | 12-12 | Fn2 进菜单 + 直通 LUT（全文见 §12.1） | 工作区 `out/`（**不在 git 里**，所以全文抄在上面） |
| `hwlog-2026-12-12-navv36-teal-jpeg.log` | 12-12 | **青橙真 look** 取景 + JPEG（`apbl=18574`；全文见 §12.1b） | 工作区 `out/`（**不在 git 里**，全文见 §12.1b） |
| `hwlog-2026-12-12-navv40-film.log` | 12-12 | 胶卷选择器界面成立 + LUT 回归（`ui=Film rows=12` / `apbl=0`；全文见 §12.1c） | 工作区 `out/`（**不在 git 里**，全文见 §12.1c） |
| `hwlog-2026-12-13-navv50-film.log` | 12-13 | 守卫 + 熔断 + 菜单同趟成立（`guard=0 stale=0 fuse=ok`，活 136 s）；三处键位故障现场；boot#2 `fuse_kept1`（节选见 §12.1d） | 工作区 `out/`（**不在 git 里**，节选见 §12.1d） |

### 12.3 每条结论的出处

| 结论 | 级别 | 出处 |
|---|---|---|
| 热插卡会重新触发载荷 | ✅ 真机 | [`reports/MORNING-CHECKLIST.md`](../reports/MORNING-CHECKLIST.md) §J（canary）、[`reports/collab-2026-12-08.md`](../reports/collab-2026-12-08.md) §2 |
| 二次开机 2–3 秒出效果 | ✅ 真机（操作者记录） | 里程碑提交 `aacb9d7`；[`reports/lut-boot-timing-2026-12-12.md`](../reports/lut-boot-timing-2026-12-12.md) §6 判定树 |
| 冷启动第一次开机可能不加载 | ⚠️ 真机现象，归因 B/C | [`reports/away-install-bug-2026-12-12.md`](../reports/away-install-bug-2026-12-12.md) §1.1、[`reports/lut-boot-timing-2026-12-12.md`](../reports/lut-boot-timing-2026-12-12.md) §4 M1 |
| 点一下 Fn2 进菜单 | ✅ 真机 | §12.1 `awaystate=menu awaytap=1` |
| 按住 2 秒退出、`Restored: OK` | ✅ 真机（同一次飞行） | 里程碑提交 `aacb9d7`；离线断言 navv22/navv33 145 条 |
| 退出有四条路 | 🧪 离线 | `port/gx9/navv34/navanav.c` 顶部 `EXIT_FN2/MENU/CARD/HARD` 注释 + navv22 报告 |
| 拔卡看门狗 2 s × 2 | 🧪 离线；真机未验 | 同上；`EXIT_WD_PROBE_MS=2000`、`EXIT_WD_FAILS=2` |
| 硬退出 = BACK + AF/AE 2 s | 🧪 离线 | `EXIT_HARD_MS=2000`，navv22 / navv31 断言 |
| Fn2 短按采样不稳 | ✅ 真机现象 + 🧪 机制 | [`reports/navv34-2026-12-12.md`](../reports/navv34-2026-12-12.md) §2.1 / §2.4 |
| **按键单击丢的真因 = 单 latch 不是队列** | ✅ 真机日志 + 🧪 上游源码 | navv40 日志 `frames=85 held_ms=15455`（84 次交换/15.455 s）；上游 `repo/developer/src/fw.c` `QN 32` 环形队列、`pressed = raw & ~prev_raw` |
| **青橙真 look 取景 + JPEG 双端成立** | ✅ 真机 2026-12-12 20:33 | 日志 `out/hwlog-2026-12-12-navv36-teal-jpeg.log`（`lutf=18588 apbl=18574`）；照片 `out/teal-jpeg-photos/`（不在 git）；卡表 sha256 `fd1daa9b…3937` |
| **胶卷选择器 12 格界面在真机上画出来了** | ✅ 真机 2026-12-12 22:35 | `out/hwlog-2026-12-12-navv40-film.log`：`ui=Film rows=12 sel=8` |
| **navv40 的 LUT 回归（`apbl=0`）** | ✅ 真机现象 + 🧪 根因（离线复现） | 同上日志 `apbl=0`；`reports/navv41-2026-12-12.md` §1.2（CFG 616 B 截在 511 B，`AWAY=1` 丢失） |
| **整会话 OSD 关闭等价物（队友 GX9 真机）** | ✅ 真机（队友） | FuchaZ `OSDOFF=1` 日志 `osd0=0x10001C40` → 释放 `0x10001C41`；`reports/fuchaz-osd-2026-12-13.md` |
| **navv50：守卫 + 熔断 + 菜单同趟成立** | ✅ 真机 2026-12-13 | `out/hwlog-2026-12-13-navv50-film.log` boot#1：`guard=0 stale=0 fuse=ok frames=2279 held_ms=136042 awaystate=menu awayktlive=1`（§12.1d） |
| **DRAM 跨复位保留（RAM 熔断的生死前提）** | ✅ 真机 2026-12-13 | 同一份日志 boot#2：**`fuse_kept1`** ⇒ 32 B 记录跨过了那次关机/复位（摘要见 [`reports/navv51-2026-12-13.md`](../reports/navv51-2026-12-13.md) §8） |
| **navv51 的键位**（胶片页 ↑/↓ 一格一行、首末行翻页、`SET` 留在胶片页、Fn2 往返） | 🧪 离线 | `sh check51.sh`：**1,690 条 / 1,688 绿 / 2 条点名红**；`test_navv43_grid.py` 315 + `test_navv51_merge.py` M12 |
| **navv51 的 864 全宽三列版面** | 🧪 离线（真实像素） | `artifacts/navv51-ui.png`（unicorn 读 front buffer）+ `test_navv51_ui.py` 272 条 |
| GX9 OSD 平面字段 `+0x1CC` / `+0x20C` | ✅（A，真机 dump 11 份 + 固件字节） | `reports/navv38-2026-12-12.md` §1.1、[`reports/osd-deep-2026-12-08.md`](../reports/osd-deep-2026-12-08.md) |
| 上游"插卡后 4000 ms 静默" | 🧪 GX80 源码（B） | `repo/developer/src/fw.c:102` `CARD_SETTLE_MS 4000u`；GX9 侧只是推断 |
| 上游"菜单没有 idle 计时器" | 🧪 GX80 源码（B） | `repo/developer/src/menu.c:785-817`；`fw.c:201` 心跳 150 次扫描 ≈1.5 s |
| `LUTSTR=0` 等于没有 LUT | 🧪 离线（A） | `port/gx9/navv34/lut_str.c`：rung 0 = 0% 混合 = 恒等表 |
| 菜单强度改完存 `NOVAUI.CFG`，卡上 `LUTSTR` 优先 | 🧪 离线 | `navanav.c`（`lut_cfg_stats` / `cfg.lutstr_set` 覆盖 `NOVAUI.CFG`） |
| 一张卡 8 槽位 | 🧪 离线，真机未验 | navv32/navv33 报告与断言 |
| 9³ = 729 节点是格式上限 | 🧪 离线（A，格式） | `tools/cube2novalut.py`、`lut3d_lite.h` |
| IBIS 反复上电风险 | ⚠️ C 级（第三方自述，无实例） | [`reports/sweep-2026-12-12.md`](../reports/sweep-2026-12-12.md) §138 |

### 12.4 还没证的（别当成能用）

- 12 条 film look 在真机上的**颜色准确性**（青橙只有"看得到"，没有色度判据）；RAW 不带 LUT（预期，未证）；
- **12 格选择器的换表功能**：界面（navv40 `ui=Film rows=12`）与"CFG 修好后的 LUT 链路"
  （navv45 `luton=1 apbl=2` / navv50 `lutf=8153 apbl=8153`）分别真机成立，但**胶片页 `SET` → 换表 →
  `LUTSEL` 记住**这一整条还没在真机上跑通（navv50 `filmpend=0 filmapply=0`）；
- **navv51 本身没上机**：三处按键修复与 864 三列版面全部只有 🧪 离线断言（1,690 条）；上机要看哪些字段，
  写在 [`reports/navv51-2026-12-13.md`](../reports/navv51-2026-12-13.md) §9；
- **864 页面在真机上怎么显示**：面板 864、帧 1280，`864..1279` 填页面底色；真机是"只显示 864"还是
  "整帧缩放"**未证**（若是缩放，右侧会是纯黑，视觉可接受，但没有真机图）；
- **`awaydup=` 的真机含义**：常驻非零 ⇒ 两个生产者仍在赛跑（navv51 的去重还在救场），这正是要比对的证据；
- **整会话 OSD 全关**：我们自己的卡还没上机（只有队友 FuchaZ 的 GX9 记录与上游设计）；
- **按键队列**（32 深环 + 0→1 + replay 8）：队列本体在 **navv50 真机上真的跑起来了**
  （`awayktlive=1 awayktask=21600`、`awayqpush=9 awayqpop=9 awayqdrop=0`）；navv51 的**单消费者去重**
  （`awaydup=`）仍是离线断言；
- 菜单里改强度、8 槽位切换、回放分流：**只有离线证据**；
- `navv35` 的“第一次开机就生效”（每趟换签名）：**只有离线证据**；
- 冷启动失败的**具体归因**（没等够 4 s / 载荷没跑 / 走了 fixed-image / 门闸判已加载）——现象确认，
  "4000 ms 静默"是 GX80 源码给的解释（B），GX9 未定案；
- 拔卡看门狗、硬退出：离线断言有，真机没跑过；
- “按住 2 秒退出”目前只有**一次**真机飞行，样本还不够。

---

# English · User manual: getting the real-time LUT working

> **Applies to**: Panasonic Lumix DC-GX9 (firmware 1.5x). **The key map and the layout follow the final
> build `navv51`** (`artifacts/GX9LDR_NAVV51.BIN`, 285,376 B / sha256 `563e7dc9…`;
> **1,690 offline assertions, not yet on hardware** — see
> [`reports/navv51-2026-12-13.md`](../reports/navv51-2026-12-13.md)). The most recent build that ran on
> hardware is **`navv50`** (2026-12-13: boot guard + RAM fuse + menu,
> `out/hwlog-2026-12-13-navv50-film.log`). **Film picker** (12 cells) is §5A; **whole-session OSD off**
> (no camera icons in the live view) is §4.5. Every “verified” claim names the **hardware log field** it
> points at; anything without one is marked **🧪 offline**.
> **Read first**: “⚠️ Known limitations (read this first)” in [`README.md`](../README.md) and the recovery
> manual [`reports/recovery.md`](../reports/recovery.md). **Use it only on hardware you own, at your own
> risk.**
>
> **Evidence marks** (same as the README): ✅ **hardware** (a card log or photo you can check) ·
> 🧪 **offline** (assertions / unicorn / real firmware instructions) · ⚠️ **unproven**.

In one sentence: **put four files on the card, power on without the card and insert it once the camera’s
screen is up, and the live view carries the look; tap Fn2 to open the menu; hold Fn2 for two seconds to go
back to stock.**

---

## 0. Quick reference (30 seconds)

| I want to… | Do this | Expected |
|---|---|---|
| **Use it for the first time** (battery just fitted) | Fit the battery → power on **without the card** → wait for the live view → **insert the card** | the look appears in 3–5 s (an inverter card = a full negative) |
| **Change the card contents** | Hold Fn2 2 s to exit → power off → swap the files → hot-plug or boot again | `Restored: OK` → the look appears again after re-inserting |
| **Open the menu** | in pass-through, **tap Fn2 once** | the menu takes the screen, starting on `Interface` |
| **Change strength** | menu → `Looks` page → `LUT strength` → `SET` → ↑/↓ → `SET` | the live view changes immediately |
| **Change the look** | overwrite `NOVALUT.BIN` in the card root → insert again | the new look; log `lutcard=1` |
| **Pick a film (12 cells)** | menu → `Film` page (title FILM, header `7/9`; `page=6` in code) → arrows → `SET` | the picture changes at once; `LUTSEL` remembers (§5A; navv40’s function regressed) |
| **No camera icons in the live view** | normal: whole-session `OSDOFF=1` turns the camera OSD off (§4.5) | not a fault; battery/shutter/focus indicators are gone |
| **Back to stock** | **hold Fn2 2 s** → power off → pull the battery ≥2 min → remove the card → boot without it | `Restored: OK`; afterwards it is a stock camera |
| **The menu is stuck** | **hold BACK + AF/AE together for 2 s** (hard exit), or pull the battery | back to the live view; pull the battery ≥2 min if needed |
| **The camera keeps rebooting with a click** | **cut power now: battery first, then the card** | see §11; both have to come out |

---

## 1. What is on the card

Card root (8.3 names, **no subdirectories**):

| File | Size | Required | Role |
|---|---:|:--:|---|
| `GX9LDR.BIN` | 270,824 B (navv34) | ✅ | the navv34 sealed payload; other versions differ (navv40 = 280,708 B, navv41 = 280,532 B) — use the release report |
| `NOVAHOLD.CFG` | ≤511 B (navv40 and earlier) | ✅ | switches (below); **navv41 reads 2048 B** and prints `cfgtrunc=1`. Older builds **silently drop the tail keys** past 511 B (that is the navv40 LUT regression, §5A.4) |
| `NOVALUT.BIN` | 2,948 B | ✅* | the look you want; 32 B header + 729 nodes × 4 B |
| `NOVALU0..11.BIN` | 2,948 B each | optional | the twelve tables used by the picker (§5A); `NOVALUT.BIN` is the boot default |
| `NOVALANG.BIN` | 75,008 B (navv34) / 80,736 B (navv39–41) / 95,744 B (145-entry pack) | optional | Chinese language pack; the three packs were never merged, so some rows are mixed Chinese/English (README “Known limitations”) |

\* a `LUTHOOK=0` control card needs no `NOVALUT.BIN`.

**The `NOVAHOLD.CFG` keys that actually matter** (one `key=value` per line, `#` starts a comment):

| Key | Usual value | Meaning |
|---|---|---|
| `AWAY` | `1` | **pass-through**: hooks installed and the LUT live, but our UI does not take the screen — you see the camera’s own live view. `0` = we take the screen and draw the menu (the old mode) |
| `LUTHOOK` | `1` / `0` | install / do not install the LUT engine. `0` is the control card that proves “the picture changed” is caused by the LUT |
| `LUTSTR` | `0..4` | strength: `0`=0% · `1`=25% · `2`=50% · `3`=75% · `4`=the card table untouched. **`0` is the identity table = no LUT (a trap)** |
| `LUTPROBE` | `0` | `1` = install the sites without writing the table (a zero-write probe); keep `0` in daily use |
| `KEYPOLL` | `5` | navv34’s fast key-sampling period (ms); `0` disables it and reverts to navv31 behaviour (taps get lost more often) |
| `EXITWATCH` | `1` | card-gone watchdog: probes every 2 s and takes the release path after two consecutive failures. `0` is only for regression tests |
| `AWAYLOG` | `1` | in pass-through, rewrite the summary log every 200 frames (`lutf`/`apbl` keep growing) |
| `AWAYDOT` | `0` / `1` | `1` paints a 2×2 magenta dot in the top-right corner — the quickest “is the payload even running?” check |
| `AWAYBOTH` | `1` | draw into both scan buffers (a precondition for the menu working) |
| `REAL` / `P9REAL` | `0` | no camera-setting writes. Keep `0` on LUT cards; only the menu line’s write cards turn these on |

> **Change one variable per card.** That rule comes from a real burn: a card that enabled several new
> mechanisms at once crashed during install and could not be attributed (README “Red team and
> self-correction” #11).

---

## 2. First use (after fitting / changing the battery)

**There is a trap you must know: the first boot after a cold start may not load the payload at all.**
Early in the GX9’s boot the loader reads the card before the file system is fully ready; if that read comes
up short (short read / bad block), the payload’s `GX9S` self-check **returns silently** — not one byte of
log on the card, and no change on screen.

### What to do (recommended: hot-plug around it)

1. Copy the four files to the card root and eject safely.
2. **Do not insert the card yet**; fit the battery.
3. Power on and wait for the camera’s own live view (about 3 s).
4. **Now insert the card.**
5. Watch the live view for **3–5 s**.

**Expected**: with the inverting test table the whole frame turns into a **negative** (white paper goes
black, black text goes white). A normal film look shifts only a few levels and may not be visible by eye —
**do not judge “did it work” by eye**, read the log (§9).

**If nothing happens**: take the card out and read `NOVAHOLD.LOG`. No log ⇒ the payload did not run this
time; insert it again (hot-plug can be repeated without powering off). A log exists ⇒ troubleshoot with §10.
(If the card stays out for more than about 2–4 s the watchdog takes an exit first — see §8 — and the next
insert reinstalls; that is normal.)

> Why hot-plug works: the payload runs inside the **card-mount callback**, and inserting a card while the
> camera runs triggers the mount again — by then the file system is mounted and the display is initialised.
> ✅ hardware, 2026-12-07 canary: boot without a card → insert → `GX9TRIG.TXT` appears on the card
> ([`reports/MORNING-CHECKLIST.md`](../reports/MORNING-CHECKLIST.md) §J).

---

## 3. Daily use: three ways to get the card in

| Way | Steps | Effect appears | Evidence |
|---|---|---|---|
| **Hot-plug** (preferred) | boot without the card → wait for the live view → insert the card | about 3 s (the canary recorded ≤5 s) | ✅ hardware (2026-12-07 canary; card swaps have used hot-plug since) |
| **Second boot** | card in the camera (**inserting it after power-off is fine**) → power off with the switch → power on again (**no battery pull**) | 2–3 s | ✅ hardware, 2026-12-12 (navv34; decision tree in [`reports/lut-boot-timing-2026-12-12.md`](../reports/lut-boot-timing-2026-12-12.md) §6) |
| **First boot after a cold start** | just power on with the card in | **may not work at all** | ⚠️ known issue; boot a second time or hot-plug |

**Why “second boot in 2–3 s” can be faster than an install takes**: the camera does not clear RAM on a soft
power-off, so the LUT section left in RAM by the previous session can be consumed by the camera’s own
display initialisation — sometimes before the payload has reinstalled. A normal install timeline is about
4–6 s after power-on (`SETTLE=3000` + polling + probe + hooks + first apply). Both are normal.

---

## 4. Opening the menu, and the key map (navv51, final)

**In pass-through, tap Fn2 once** — **it acts on the press, no need to wait for the release**.
✅ hardware, 2026-12-12 (navv34) and 2026-12-13 (navv50: `awaystate=menu`, the menu stayed up for 136 s,
`held_ms=136042`).

**Expected**: our menu takes the screen and starts on `Interface`; the camera’s own live view stops
refreshing (that is what “taking the screen” means). navv51 lays the menu out as **864-wide three
columns** (page rail 180 / row rail 160 / the rest for the list; 60 px header, 52 px rows, 7 rows,
footer baseline 458). Real pixels: `artifacts/navv51-ui.png` (unicorn reads the front buffer — not a
mockup).

**Key map (navv51, final — this table is authoritative)**

| Key | Ordinary pages | Film page (12-cell picker, title `FILM`, header `7/9`) |
|---|---|---|
| ↑ / ↓ | move the row | move inside the grid, **one row at a time** |
| ← / → | page | move inside the grid, one cell at a time |
| — | — | **↑ on the first row = previous page; ↓ on the last row = next page** (no more wrapping around the grid) |
| `SET` (MENU/SET) | edit / confirm | apply that film (**the picture changes at once**); **the menu stays on the film page** |
| `BACK` | cancel edit / go back | cancel edit / go back |
| `Fn2` once | back to the live view (**no exit**; hooks and LUT stay) | same; **tap again** to return to the menu |
| hold `Fn2` 2 s | release and go back to stock; `Restored: OK` on screen (§8) | same |

**The three hardware defects this version fixes** (seen on navv50 on 2026-12-13,
`out/hwlog-2026-12-13-navv50-film.log`):

1. **Double trigger**: one press counted twice (one ←/→ press jumped two cells). Two producers fed the same
   0→1 edge (the 5 ms sampler and the per-frame poll in the swap hook). navv51 makes it a **single
   consumer**: the queue only fills in the level, it no longer emits events; suppressed duplicates are
   counted in `awaydup=` (printed only when non-zero).
2. **Film-page key conflict**: ←/→ used to page everywhere, but inside a grid users expect in-grid moves.
   navv51 separates them as in the table.
3. **`SET` never left the page / Fn2 could not get back**: navv50 logged `awayex=0`, `page=0`.
   In navv51 `SET` only sets the pending bit and persists the slot + `LUTSEL`; **the menu stays on the
   film page**; `Fn2` returns to the live view from any page and a second tap returns to the menu.

**Evidence level (read this)**: “Fn2 opens the menu / hold 2 s exits / the menu owns the screen” have
hardware logs. **The film-page key semantics, `SET` staying on the page and the Fn2 round-trip are navv51
offline assertions** (`sh check51.sh`: 1,690 assertions, 1,688 green + 2 named red). **navv51 itself has
not been on hardware** — navv50 is exactly where those three defects were seen. Machine criteria for each
fix: [`reports/navv51-2026-12-13.md`](../reports/navv51-2026-12-13.md) §8.

> One assertion is retired by name: `test_navv43_grid.py`’s `UP wraps row 1 -> row 3 (0 -> 8)` is the
> behaviour this round was asked to change (↑ on the first row now turns the page). check51 names it
> instead of hiding it.

**If it will not open**: a short tap can still fall between two samples (§10 item 6 / KI-03).
**Tap again**; if several tries fail, hold 2 s to exit and start over, or use the hard exit
(BACK + AF/AE for 2 s).

### 4.5 Why are the camera icons gone? (system OSD fully off)

**If your card is “whole-session `OSDOFF=1`”** (the decision of 2026-12-13): the camera’s own focus frame,
level gauge, histogram, grid, battery / shutter / focus indicators are all gone. **We turned them off on
purpose** — the camera is not broken and the live view is not broken. Older cards (navv34 / navv36 /
navv40 / navv41 default) still ship `OSDOFF=0` and still show them.

**Why**:

- The camera OSD is a **separate scan-out plane composited above our UI plane** (fields A; stacking
  order B+, based on the grid still showing on a frozen frame). On GX9: the display
  shadow block `0x05EE5DE4 + idx*0x400` has two control words, `+0x1CC` / `+0x20C`, with **`bit0` =
  plane enable**; the leaf `0x04066622` writes `v[8]` into `+0x1CC` and `v[9]` into `+0x20C`.
  `v[7]` is the **UI plane (our own frame)** — **touch it and the screen goes black**.
- Closing it only while the menu is up (navv38’s `OSDMENU=1`) can still leave the focus frame on the
  **first frame** (we compose, then hide). Upstream NOVA keeps the camera overlay planes off for the whole
  time it owns the screen (GX80 uses `v[4..6]`); teammate FuchaZ uses **whole-session `OSDOFF=1`** on GX9.
  His GX9 hardware log: `osd0=0x10001C40` (bit0=0) while armed, `0x10001C41` (bit0=1) after release.
- We used to **skip** this under `AWAY=1` + `OSDOFF=1` (`osdskip=1`, since navv28) — those cards never
  installed the filter at all. We are switching back to whole-session now.

**Cost (the operator agreed)**: no camera **battery / shutter speed / focus frame** in the live view.
Use the camera’s own playback/menu screen to read them (the release path restores visibility).

**How to revert** (edit `NOVAHOLD.CFG` on the card, then re-insert):

| Want | Config | Note |
|---|---|---|
| off for the whole session (recommended, matches upstream) | `OSDOFF=1` | camera OSD never shown |
| only inside the menu | `OSDOFF=0` + `OSDMENU=1` | navv38 menu-scoped path; first frame may still show it |
| never off | `OSDOFF=0` + `OSDMENU=0` | same picture as the navv39 baseline |

> **Do not write `0x05EE5DE4+0x1CC` directly** — the camera’s own builder rebuilds the record and will
> overwrite it. We go through the visibility applier `0x0407F9AA` + the firmware’s own replay, and never
> touch `v[7]`. Status: decided 2026-12-13; **our own whole-session card has not been on hardware**
> (FuchaZ’s GX9 record is the supporting evidence).

---

## 5. Changing the look

### 5.1 Replace `NOVALUT.BIN` on the card (the only hardware-verified way)

1. Hold Fn2 for 2 s to exit (`Restored: OK`).
2. Power off with the switch and take the card out.
3. **Overwrite** `NOVALUT.BIN` in the card root. **Keep the name; the length must still be 2,948 B.**
4. Insert the card again (hot-plug or second boot).

**Why you must replace the file, not just “edit the contents”**: the card table carries a 4-byte serial
that the firmware uses to decide whether the table changed and needs re-uploading. The converter uses a
**hash of the node contents** as the serial by default, so a new table means a new signature. `--serial`
exists to reproduce an old table — **do not use it to pin a new table to an old signature** (the firmware
would skip the upload).

### 5.2 Multiple slots (several looks on one card) — navv33 only, and **never on hardware**

- slot 0 = `NOVALUT.BIN`; slots 1..7 = `NOVALU0.BIN`..`NOVALU6.BIN` (`LUTNAME0..7` renames them, 8.3).
- Write `LUTSLOT=0..7` in the CFG to pick the boot slot; row 4 of the menu, `LUT slot`, switches it live.
- The slot number is not persisted: a reboot returns to the CFG’s `LUTSLOT`.
- **🧪 Offline evidence only** (navv32/navv33 assertions); never run on hardware. Verify in small steps
  first.

> The 8 slots of §5.2 (navv32/33) and the 12-cell picker of §5A (since navv39) are **two different
> paths**: the picker reads `NOVALU0..11.BIN`, the slots read `NOVALUT.BIN` + `NOVALU0..6.BIN`.

---

## 5A. How to use the film picker (since navv39)

The `Looks` page becomes **4×3 = 12 film canisters**; the top of each cell is that look’s baked colour
chart (4 probe colours + an 11-step grey wedge), the name is below. **Pick by eye, no card swap.**

| Action | Key | Result |
|---|---|---|
| move the selection | ← / → (one cell), ↑ / ↓ (one **row**) | amber frame moves; **no wrapping** at the grid edges |
| change page | ↑ on the first row = previous page; ↓ on the last row = next page | goes to the adjacent page; ordinary pages still page with ← / → |
| apply this look | `SET` | writes `NOVALU<n>.BIN` into the LUT section at once (picture changes), **the menu stays on the film page** |
| back to the live view | `Fn2` once | returns; the selected look stays; **tap again** to come back to the menu |
| exit | hold Fn2 ~2 s | `Restored: OK` (§8) |

> **This table is navv51’s offline contract** (`test_navv43_grid.py` 315 + `test_navv51_merge.py` M12).
> Two different things *were* seen on hardware: navv40’s **UI** (`ui=Film rows=12 sel=8` — the 12 cells
> draw, the arrows move) and navv50’s **failure scene** (`filmpend=0` = the film-page `SET` never fired,
> `page=0` = the page state was dragged off by the double trigger). `SET` switching, remembering
> `LUTSEL`, and the first/last-row page turns are **still not hardware-proven**.

- Twelve cells = `NOVALU0.BIN` … `NOVALU11.BIN`; **`NOVALUT.BIN` is the boot default**.
- Names come from `NOVALU.TXT` (one per line); without it, the names baked into the payload are used.
- The colour charts are **pre-computed offline from the real 9³ tables and baked into the payload**;
  there is no image decode or interpolation at runtime, and `NOVASW.BIN` is not read.

**Remembering the choice**: a successful `SET` writes `LUTSEL=n` (and `LUTSTR=4`) into `NOVAUI.CFG`;
the next boot arms with `LUTSEL` and applies `NOVALU<n>.BIN`. Missing / out-of-range `LUTSEL` falls back
to `NOVALUT.BIN`. (This is navv39/navv41 **offline** evidence; not hardware-verified.)

**Fallbacks**: if the selected `NOVALU<n>.BIN` is missing / short / bad CRC / out of range, **neither the
section nor `NOVAUI.CFG` changes**; the hint row says “no film table / not applied”. At boot, a missing
`LUTSEL` target falls back to `NOVALUT.BIN`; with no `NOVALUT.BIN` at all it falls back to the identity
table (no LUT). Without `NOVAUI.CFG` the grid still draws and `SET` creates the file.

**Status (read this first)**:

- **The UI is real on hardware**: 2026-12-12 22:35, navv40, log `ui=Film rows=12 sel=8`.
- **But navv40’s LUT was off**: same line, `apbl=0` (`lutf=926`), the picture could not change. Root
  cause: the card’s `NOVAHOLD.CFG` is **616 B**, past the old **511 B** read buffer, so `AWAY=1` was
  truncated away. navv41 fixed it offline (2048 B buffer / `cfgtrunc=1` / arm gate `AWAY|LUTARM` /
  three-tier fallback).
- **That regression now has a hardware answer**: navv45 showed `cfg=47 awaycfg=1 lutarm=1 luton=1 apbl=2`
  and navv50 showed `luton=1 lutf=8153 apbl=8153` — “CFG truncated ⇒ the LUT stays off” no longer holds.
- **What is still missing is the picker’s own step**: navv50 logged `filmpend=0 filmapply=0`, i.e. the
  film-page `SET` **never fired** (same flight `page=0 awayex=0`, the page state dragged off by the double
  trigger). navv51’s `SET` / first-last-row page turns / Fn2 round-trip are 🧪 offline assertions
  (`test_navv43_grid.py` 315 + `M12`); **navv51 has not been on hardware**.
- **The safe way to change a look is still §5.1** (replace `NOVALUT.BIN` on the card): every step there has
  a hardware log, while the picker waits for navv51 to fly.

---

## 6. Strength

| Level | How | Takes effect | Persistent |
|---|---|---|---|
| **Card level** (most reliable) | edit `LUTSTR=0..4` in `NOVAHOLD.CFG` | next insert | ✅ card file |
| **Menu level** | `Looks` → `LUT strength` → `SET` → ↑/↓ pick `0%`/`25%`/`50%`/`75%`/`100%` → `SET` | immediately (rewrites the section) | saved to `NOVAUI.CFG` on the card, **but the card’s `LUTSTR` wins on the next boot** |
| Key absent (`LUTSTR` absent) | — | — | falls back to the rung stored in `NOVAUI.CFG`, default 100% |

**The trap**: `LUTSTR=0` (or `0%` in the menu) **means no LUT** — it is the identity table and looks
exactly like nothing was installed. It is the most common reason for “I installed a LUT but nothing
changed”.

---

## 7. Swapping a card / a version

1. Hold Fn2 for 2 s to exit (`Restored: OK`).
2. Power off with the switch (**do not power off while the menu is open** — the GX9 does not clear RAM and
   the patches would stay).
3. Swap the card.
4. Insert it.

> Same for a version change. If you swapped cards without exiting, the next card is refused by the identity
> gate; **press Fn2 first, then pull the battery for ≥2 minutes**.

---

## 8. Exiting and going back to stock

**Four exit triggers, one shared release path** (`nova_release_run()`, unified since navv22):

| Trigger | How | Evidence |
|---|---|---|
| Hold Fn2 for about 2 s | pass-through or menu | ✅ hardware, 2026-12-12 |
| `Exit NOVA` (last menu row) + `SET` | inside the menu | 🧪 offline (navv22 assertions) |
| **Hold BACK + AF/AE together for 2 s** | hard exit; **use this if the menu hangs or keys stop responding** | 🧪 offline (navv22 / navv31 assertions) |
| Remove the card | the watchdog probes every 2 s; two failed opens in a row mean “card gone” | 🧪 offline (navv22); not on hardware |

**Expected**: `Restored: OK` on screen (for about 2 s), then stock behaviour.
The log: `rel=0` = the original bytes are back and read back equal; **on a pass-through card a Fn2 hold
takes the hard-exit path**, so it prints `exit=hard` + `restore=ok`, `rbad=0` and
`rsite=<number of sites this run changed>`. The only exit that does not print `exit=` is **`EXIT_FN2`
(pressing Fn2 in `AWAY=0` menu mode)**, which stays byte-identical to a navv19 log and prints
`restore=FAIL` only on failure.

**Back to stock completely (RAM included):**

1. Take any exit trigger above until `Restored: OK`.
2. Power off with the **power switch**.
3. **Pull the battery for ≥2 minutes** — a soft power-off does not clear RAM; this is the step that does.
4. Remove the card.
5. Boot **without the card** = a stock camera.

> **Pulling the card while it runs also exits** (`EXITWATCH=1` by default): about 2–4 s later the watchdog
> takes the release path, and inserting the card again reinstalls. So “swapping the card contents” is really
> an automatic exit + reinstall — but **the log of that session gets rewritten by the exit**.

---

## 9. Reading the log (`NOVAHOLD.LOG` in the card root)

The log is written by **truncating**: `when=install` is overwritten by the `when=final` summary every 200
frames. To keep one session’s install line, do not let it reach frame 200 — or simply read `when=final`; the
criteria are the same.

A good card’s `when=final` line (navv34 on hardware, 2026-12-12, trimmed):

```
verdict=HOOKED ... when=final frames=401 suppressed=133 passed=268
lutcard=1 lutstr=4 lutstrp=100 lutf=995 apbl=995 apfix=0 lutlive=1
away=1 awaystate=menu awaytap=1 awayseen=1 awayfn2=214 awaykp=5 awaykptask=1
```

| Field | Good value | Meaning |
|---|---|---|
| `verdict` | `HOOKED` | installed and reached the log write. `REFUSE why=0x…` is a gate refusal (look `why` up in `reports/`) |
| `when` | `install` / `final` | install line / every-200-frames summary |
| `away` | `1` | pass-through is running |
| `awaystate` | `pass` / `menu` | `pass` = live view; `menu` = our menu owns the screen |
| `awaytap` / `awayseen` / `awayfn2` | ≥1 / ≥1 / ms | Fn2 taps counted / press edges seen / how long the last press lasted |
| `awaykp` / `awaykptask` | `5` / `1` | fast-sampling period in ms / the sampler task was created |
| `luthook` | `1` | the LUT hook is installed |
| `lutcard` | `1` | `NOVALUT.BIN` passed magic/length/CRC; on `0` check `lutcardwhy`: `0x67` missing/unopenable, `0x68` header or CRC wrong, `0x69` node out of range |
| `lutstr` / `lutstrp` | `4` / `100` | card table untouched / percentage; `0`/`0` = identity = no LUT |
| `lutf` / `apbl` | growing | how many times the firmware called LUT apply (`apbl` = dispatcher path) |
| `apfix` | `0` | `>0` means the fixed-image path was taken (that path clears the section every frame) |
| `rel` / `restore` / `rbad` / `rsite` | `0` / `ok` / `0` / site count | release result: `rel=0` = original bytes restored and read back equal; `restore=ok rbad=0` is printed alongside `exit=` (except for `AWAY=0`’s `EXIT_FN2`) |
| `exit` | `menu` / `hard` / `card` | which trigger exited: **a Fn2 hold on a pass-through card = `hard`**; the `Exit NOVA` row = `menu`; card removal = `card` (pressing Fn2 in `AWAY=0` menu mode is `EXIT_FN2` and prints no such field) |
| `guard` / `stale` | `0/0` · `1/N` · `2/…` | navv47 boot guard, three states: `0` = all 7 sites hold the stock word (clean); `1` = restored `stale=N` sites that were **our own** leftovers and read them back; `2` = **somebody else’s** bytes are on a site ⇒ the whole flight is refused with zero writes, and `gwhy=0x… gsite=0x… gsitew=0x…` says which one. **Printed on every `AWAY=1` flight**, so `guard=0 stale=0` is itself a fact on the card that the guard ran and found nothing |
| `fuse_kept<N>` | its presence = “the cross-boot record survived” | navv49+ RAM fuse: a **valid record was found**; `N` = how many boots it had already recorded before this one. **Seeing `fuse_kept1` on a second boot ⇔ the record crossed that power-off/reset** (§12.1d is exactly that; it is also the “does DRAM survive a reset” measurement) |
| `fuse_fail<N>` / `fuse_try<N>` | their presence = “this boot is inside a loop” | `fuse_fail<N>` = the consecutive-unproven count this boot inherited (0 is not printed); `fuse_try<N>` = the count this boot wrote, **printed only when > 1** |
| `fuse` | `ok` / `recovered` | `ok` = this flight **proved itself** (30 s / 120 exchanges, or a complete release); `recovered` = the operator cleared a fused record on this boot (`NOVAFUSE.OK` or Fn2+SET at power-on). Neither = the fuse did nothing at all this flight (the normal first-boot shape) |
| `geochg` | absent / `1`, `2`… | how many times the geometry (`w/h/stride/front`) changed between exchanges; **printed only when > 0**. Its presence means the camera switched resolution mid-flight and we repainted into the **new front** (where the competitor novax9 fell over) |
| `awaydup` | absent / `N` | new in navv51: **duplicate key events suppressed** (the same 0→1 edge fed once by two producers). **Printed only when non-zero**; if it stays non-zero on hardware, the de-duplication is still saving the day — send that log |

A navv50 hardware line (2026-12-13, `out/hwlog-2026-12-13-navv50-film.log` boot#1) looks like this:

```
boot#1 t_entry=656 ... seal=0 guard=0 stale=0 refuse=- fuse=ok when=final verdict=HOOKED ... cfg=47 cfgfile=1 awaycfg=1 holdmax=1800000 lutarm=1
frames=2279 suppressed=400 passed=1879 ... held_ms=136042
away=1 awaystate=menu awaysw=1 apass=1878 asupp=400 ... awayktcb=4 awayktlive=1 awayktask=21600 awaykpri=120 ... awayqpush=9 awayqpop=9 awayqdrop=0
filmpend=0 filmapply=0 filmread_ms=0 filmto=0 filmcfg=0 lutrt=0
```

Reading: `guard=0 stale=0` = the guard ran and had nothing to restore; `fuse=ok` = the flight proved
itself (it lived 136 s); `awaystate=menu` + `asupp=400` = the menu really owned the screen;
`awayktlive=1` = the 5 ms sampler **actually ran this time** (it was `0` on navv45);
`awayqdrop=0` = the ring lost no events; `filmpend=0 filmapply=0` = the film-page `SET` **never fired**
(the scene behind navv51’s defect ③, fixed in §4).

> ⚠️ In navv34 and earlier `lutflags=0x07` / `lutmode=7` are **compile-time constants**; they are not
> evidence. navv35 is the first version that prints the real values.

---

## 10. Troubleshooting

| # | Symptom | Most likely cause | How to confirm | What to do |
|---|---|---|---|---|
| 1 | Nothing on the first boot after a cold start | the payload never reached install this time (the loader’s read came up short → silent self-check return) | is there any `NOVAHOLD.LOG` on the card? | boot a second time or hot-plug (§2–3) |
| 2 | Hot-plugged, nothing at all, no log | wrong `GX9LDR.BIN` name/size, bad contact, incomplete copy | check 270,824 B, sha256 starting `ac918b7d`, 8.3 name | fix and re-insert; try another card |
| 3 | A log exists but `verdict=REFUSE why=0x…` | gate refusal (IDGATE / SAFE / no display record) | look at `why` | the previous session did not exit → Fn2 first, then battery ≥2 min; same for a version change |
| 4 | `lutcard=0` | `NOVALUT.BIN` length/header/CRC wrong | `lutcardwhy`: `0x67`/`0x68`/`0x69` | regenerate with `tools/cube2novalut.py`; check for 2,948 B |
| 5 | A healthy log (`lutf` growing) but no change on screen | ① fixed-image path (`apfix>0`) ② the firmware gate thinks this table is already loaded ③ the look is simply too subtle | ① check `apfix` ② switch strength 0%→100% in the same session (forces a new signature) | ①③ try a more obvious table ② wait for navv35’s gate fix (offline) |
| 6 | The look is there but Fn2 will not open the menu | a short tap fell between two samples and was lost | is `awaytap` growing? | tap again; hold 2 s to exit and retry; navv34 samples every 5 ms. A **double** register (one press = two cells) is the two-producer bug, fixed in navv51 (`awaydup=` counts the suppressed duplicates) |
| 7 | The menu opens, but a strength change does nothing | `LUT On/Off=OFF`, `LUT select=Identity`, or strength 0% | the three row values | set `ON` / `Card file` / `>0%` |
| 8 | The look is still there after exiting | the release did not complete / the card was re-inserted | did `Restored: OK` appear? log `rel=0` (or `restore=ok rbad=0`)? | hold Fn2 2 s again; then BACK+AF/AE 2 s; then pull the battery |
| 9 | **The camera keeps rebooting with a click / dull thud** | boot loop powering IBIS repeatedly | eyes + ears | **cut power now: battery first, then the card**; see §11 |
| 10 | Only one old line in the log | truncating writes: `final` overwrote `install` | check `when=` | power off with the switch before taking the card next time; or just read the last line |
| 11 | After a card swap nothing responds | the previous session did not exit, patches are still in RAM, the identity gate refuses the new card | log `REFUSE why=0x35` | Fn2 first, then battery ≥2 min |
| 12 | Powered off while the menu was open | soft switch does not clear RAM | — | it still boots fine next time; get into the habit of Fn2 before powering off |

---

## 11. Safety rules

1. **A crash → automatic reboot loop must have the battery and the card removed together.**
   Repeated reboots power the IBIS (stabiliser) again and again, with a clicking or dull thud. The other
   route (`Mujito123/NAJMAH-GX9`) warns in its README that such a loop needs **battery and SD removed
   together**, or the IBIS hardware may be damaged. **This is a competitor’s self-report with no known
   instance (⚠️ grade C), but the price is too high not to treat as the worst case.** Order: **pull the
   battery to cut power, then remove the card**; both must be out before the next power-up.
2. **Do not power off while the menu is open.** The GX9’s power switch is a soft switch and does not clear
   RAM; exit with Fn2 first.
3. **Do not pull the card “just to see what happens”.** Since navv22, pulling it triggers the release after
   about 2 s and rewrites the log — not dangerous, but it destroys the scene you wanted to compare.
4. **One variable per card.** Multi-variable experiments cannot be attributed — a real burn.
5. **Pulling the battery is not a universal recovery.** It clears RAM, but on a reboot loop it carries
   hardware risk (item 1), and it destroys the evidence you wanted to read. Read the log first when you can.

---

## 12. Evidence appendix

### 12.1 The 2026-12-12 navv34 hardware log (full text)

`NOVAHOLD.LOG` on the card, `when=final` summary, navv34 + the inverter + `AWAY=1 LUTHOOK=1 LUTSTR=4
KEYPOLL=5`:

```
NOVA-GX9 NOVANAV-EDIT v1 gxld=0x000421C0 seal=0 refuse=- when=final verdict=HOOKED why=0x00000000 cfg=38 cfgfile=1 site=0x0480A442 slot=0x03E9F098 stub=48 cleaned=0 rel=0 sitew=0xB5704A40
rec=0x07F98198 surf=0x0977A200 idx=1 idxflips=0 w=1280 h=720 stride=5120 front=0x09DB0800 back=0x09A2C800 mfb=0x09DB0800/0x09A2C800
frames=401 suppressed=133 passed=268 skip=0 eglw=133 rerenders=0 intact=17/17 repairs=0 rep_bands=0 composed=1 panelw=864 waited=0 held_ms=16600 band0=0x183B5E01
ui=Interface rows=4 sel=0 tw=1527
nav keyaddr=0x062191A8 keybad=0 keys=1 sel=0 fullsel=0 fullval=0 page=0 pages=9 fullpage=0 pagesw=0 pageblocked=0 scrolls=0 osdreq=1 osdoff=0 osdarm=0 osdst=0 osd0=0x00000000 osdsite=0x00000000 osdrel=0 mutereq=0 mute=0 mutest=0x00000000 muteq=0 mutel=0
lutprobe=0 luthook=1 lutst=1 luton=1 lutsel=1 lutcard=1 lutw=2 lutf=995 lutr=995 apbl=995 apfix=0 lutobs=0 lutrel=0 lutflags=0x07 lutmode=7 lutstr=4 lutstrp=100 lutstrsrc=0 lutstrset=1 lutcfgw=0 lutlive=1
away=1 awaystate=menu awaysw=1 apass=267 asupp=133 awayent=1 awayex=0 awaybad=0 awaylut=1 awaylutw=0 awaydot=0 awaydots=0 awaykey=0x00000080 awaytap=1 awayseen=1 awayfn2=214 awaypix=0x16 awaydb=0 awayboth=1 awaylog=1 awaykp=5 awaykptask=1 awaypoll=0 awayhit=0 awayedge=0 awayfed=0 awaykwn=0 osdskip=1 smpcfg=1 actlr=0x00006040 smpbit=1 smpsync=5 smplock=5 smplocal=0 keyreads=400 redraws=0 navbands=0 mode=NAV val=0 edits=0 editbands=0 modebands=0 hintbands=0 toasts=0 m_up=0x00000008 m_down=0x00000010 m_set=0x00001000 m_back=0x00000480 m_afae=0x00000400 m_prev=0x00000040 m_next=0x00000020
bands=10 h0=183B5E01 h1=84482AEA h2=17FDCF58 h3=CDC4AC3A h4=37F98753 h5=E1C4E7A3 h6=6D8EF81D h7=246D987E h8=1D04C8F5 h9=88DE760E
probe=0
```

Reading: `awaystate=menu` + `suppressed=133` = the menu really owned the screen for 133 swaps;
`awaytap=1 awayfn2=214` = one 214 ms tap was caught; `lutf=995 apbl=995 apfix=0` = the LUT kept taking the
dispatcher path; `rel=0` = this session had not released yet.

### 12.2 Archived hardware logs

| Log | Date | What it proves | Where |
|---|---|---|---|
| `hwlog-2026-12-12-navv28-away-lut.log` | 12-12 | live view + JPEG carry the LUT (`awaylut=1`) | repo [`docs/hwlogs/`](hwlogs/) |
| `hwlog-2026-12-11-navv18-coldboot.log` and 3 more | 12-11 | the menu line’s 10 items (full 864 width / 9 pages / 8 keys / a real `0x0016` write…) | repo [`docs/hwlogs/`](hwlogs/) |
| `hwlog-2026-12-12-navv34-away-menu.log` | 12-12 | Fn2 opens the menu + pass-through LUT (full text in §12.1) | workspace `out/` (**not in git**, hence the copy above) |
| `hwlog-2026-12-12-navv36-teal-jpeg.log` | 12-12 | **teal-orange real look** in the live view + JPEG (`apbl=18574`; full text in §12.1b) | workspace `out/` (**not in git**, copy in §12.1b) |
| `hwlog-2026-12-12-navv40-film.log` | 12-12 | film-picker UI works + LUT regression (`ui=Film rows=12` / `apbl=0`; full text in §12.1c) | workspace `out/` (**not in git**, copy in §12.1c) |
| `hwlog-2026-12-13-navv50-film.log` | 12-13 | guard + fuse + menu all working in one flight (`guard=0 stale=0 fuse=ok`, 136 s alive); the failure scene behind the three key defects; boot#2 `fuse_kept1` (excerpt in the Chinese §12.1d above) | workspace `out/` (**not in git**, excerpt in §12.1d) |

### 12.3 Where every claim comes from

| Claim | Grade | Source |
|---|---|---|
| Hot-plug re-triggers the payload | ✅ hardware | [`reports/MORNING-CHECKLIST.md`](../reports/MORNING-CHECKLIST.md) §J (canary), [`reports/collab-2026-12-08.md`](../reports/collab-2026-12-08.md) §2 |
| Second boot shows the effect in 2–3 s | ✅ hardware (operator’s record) | milestone commit `aacb9d7`; decision tree in [`reports/lut-boot-timing-2026-12-12.md`](../reports/lut-boot-timing-2026-12-12.md) §6 |
| The first boot after a cold start may not load | ⚠️ hardware symptom, cause B/C | [`reports/away-install-bug-2026-12-12.md`](../reports/away-install-bug-2026-12-12.md) §1.1, [`reports/lut-boot-timing-2026-12-12.md`](../reports/lut-boot-timing-2026-12-12.md) §4 M1 |
| One Fn2 tap opens the menu | ✅ hardware | §12.1 `awaystate=menu awaytap=1` |
| Hold 2 s exits, `Restored: OK` | ✅ hardware (same flight) | milestone commit `aacb9d7`; 145 offline assertions from navv22/navv33 |
| There are four exit triggers | 🧪 offline | the `EXIT_FN2/MENU/CARD/HARD` comment block at the top of `port/gx9/navv34/navanav.c` + the navv22 report |
| Card-gone watchdog: 2 s × 2 | 🧪 offline; not on hardware | same; `EXIT_WD_PROBE_MS=2000`, `EXIT_WD_FAILS=2` |
| Hard exit = BACK + AF/AE for 2 s | 🧪 offline | `EXIT_HARD_MS=2000`, navv22 / navv31 assertions |
| Fn2 short-press sampling is unreliable | ✅ hardware symptom + 🧪 mechanism | [`reports/navv34-2026-12-12.md`](../reports/navv34-2026-12-12.md) §2.1 / §2.4 |
| **A lost single tap = one latch, not a queue** | ✅ hardware log + 🧪 upstream source | navv40 log `frames=85 held_ms=15455` (84 exchanges / 15.455 s); upstream `repo/developer/src/fw.c` `QN 32` ring, `pressed = raw & ~prev_raw` |
| **Teal-orange real look in the live view + JPEG** | ✅ hardware, 2026-12-12 20:33 | `out/hwlog-2026-12-12-navv36-teal-jpeg.log` (`lutf=18588 apbl=18574`); photos in `out/teal-jpeg-photos/` (not in git); table sha256 `fd1daa9b…3937` |
| **Film-picker 12-cell UI drew on hardware** | ✅ hardware, 2026-12-12 22:35 | `out/hwlog-2026-12-12-navv40-film.log`: `ui=Film rows=12 sel=8` |
| **navv40 LUT regression (`apbl=0`)** | ✅ hardware symptom + 🧪 root cause (offline) | same log `apbl=0`; `reports/navv41-2026-12-12.md` §1.2 (CFG 616 B cut at 511 B, `AWAY=1` lost) |
| **Whole-session OSD-off equivalent (teammate’s GX9)** | ✅ hardware (teammate) | FuchaZ `OSDOFF=1` log `osd0=0x10001C40` → release `0x10001C41`; `reports/fuchaz-osd-2026-12-13.md` |
| GX9 OSD plane fields `+0x1CC` / `+0x20C` | ✅ (A: 11 hardware dumps + firmware bytes) | `reports/navv38-2026-12-12.md` §1.1, [`reports/osd-deep-2026-12-08.md`](../reports/osd-deep-2026-12-08.md) |
| Upstream “4000 ms of silence after insertion” | 🧪 GX80 source (B) | `repo/developer/src/fw.c:102` `CARD_SETTLE_MS 4000u`; the GX9 side is an inference |
| Upstream “the menu has no idle timer” | 🧪 GX80 source (B) | `repo/developer/src/menu.c:785-817`; `fw.c:201` heartbeat 150 scans ≈1.5 s |
| `LUTSTR=0` means no LUT | 🧪 offline (A) | `port/gx9/navv34/lut_str.c`: rung 0 = a 0% blend = the identity table |
| Menu strength is saved to `NOVAUI.CFG`, the card’s `LUTSTR` wins | 🧪 offline | `navanav.c` (`lut_cfg_stats` / `cfg.lutstr_set` overriding `NOVAUI.CFG`) |
| 8 slots on one card | 🧪 offline, never on hardware | navv32/navv33 reports and assertions |
| 9³ = 729 nodes is the format limit | 🧪 offline (A, format) | `tools/cube2novalut.py`, `lut3d_lite.h` |
| **navv50: guard + fuse + menu all working in one flight** | ✅ hardware 2026-12-13 | `out/hwlog-2026-12-13-navv50-film.log` boot#1: `guard=0 stale=0 fuse=ok frames=2279 held_ms=136042 awaystate=menu awayktlive=1` |
| **DRAM survives a reset (the fuse’s make-or-break premise)** | ✅ hardware 2026-12-13 | same log, boot#2: **`fuse_kept1`** ⇒ the 32 B record crossed that power-off/reset (summary in [`reports/navv51-2026-12-13.md`](../reports/navv51-2026-12-13.md) §8) |
| **The navv51 key map** (film page: one row at a time, first/last row turns the page, `SET` stays, Fn2 round-trip) | 🧪 offline | `sh check51.sh`: **1,690 assertions / 1,688 green / 2 named red**; `test_navv43_grid.py` 315 + `test_navv51_merge.py` M12 |
| **The navv51 864-wide three-column layout** | 🧪 offline (real pixels) | `artifacts/navv51-ui.png` (unicorn reads the front buffer) + `test_navv51_ui.py` 272 assertions |
| IBIS repeated power-up risk | ⚠️ grade C (competitor’s self-report, no instance) | [`reports/sweep-2026-12-12.md`](../reports/sweep-2026-12-12.md) §138 |

### 12.4 Not proven yet (do not treat as usable)

- The **colour accuracy** of the 12 film looks on hardware (teal-orange is only “visible”, with no
  colorimetric criterion); RAW carrying no LUT (expected, unproven).
- **The 12-cell picker’s switching function**: the UI (navv40) and the LUT path after the CFG fix
  (navv45/navv50) are each hardware-proven, but the **film-page `SET` → table switch → `LUTSEL`
  remembered** chain has never run on hardware (navv50 `filmpend=0 filmapply=0`).
- **navv51 has not been on hardware**: the three key fixes and the 864-wide layout are 🧪 offline
  assertions only (1,690); what to look for on the next flight is in
  [`reports/navv51-2026-12-13.md`](../reports/navv51-2026-12-13.md) §9.
- **How the 864 page is displayed on hardware**: panel 864, frame 1280, `864..1279` filled with the page
  background; whether the camera shows “only 864” or scales the whole 1280 frame is **unproven**.
- **What `awaydup=` means on hardware**: standing non-zero ⇒ the two producers are still racing (the
  de-duplication is saving the day) — that is exactly the evidence to compare.
- **Whole-session OSD off**: our own card has not run it (only teammate FuchaZ’s GX9 record and the
  upstream design).
- **The key queue** (32-deep ring + 0→1 + replay 8): the ring itself **did** run on navv50 hardware
  (`awayktlive=1 awayktask=21600`, `awayqpush=9 awayqpop=9 awayqdrop=0`); navv51’s single-consumer
  de-duplication (`awaydup=`) is still offline.
- Changing strength in the menu, the 8-slot switch, the playback split: **offline evidence only**.
- navv35’s “first boot just works” (a fresh signature per boot): **offline evidence only**.
- The **cause** of the cold-start failure (did not wait 4 s / payload never ran / fixed-image path / gate
  thought it was loaded) — the symptom is confirmed; “4000 ms of silence” is the GX80 source’s
  explanation (B), not settled on GX9.
- The card-gone watchdog and the hard exit: offline assertions exist, never run on hardware.
- “Hold 2 s to exit” has exactly **one** hardware flight so far; not enough samples.
