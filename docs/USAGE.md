# 使用手册：把实时 LUT 用起来

> **适用**：Panasonic Lumix DC-GX9（固件 1.5x），卡载荷 **`navv34`**（2026-12-12 真机上跑过的那一版）。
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
| **回原厂** | **按住 Fn2 2 秒** → 关机 → 拔电池 ≥2 分钟 → 取卡 → 不带卡开机 | `Restored: OK`；之后就是原厂相机 |
| **卡住了 / 菜单乱** | **BACK + AF/AE 一起按住 2 秒**（硬退出），或直接拔电池 | 回到取景；必要时拔电池 ≥2 分钟 |
| **相机反复重启 + 咔哒声** | **立刻断电：先拔电池，再拔卡** | 见 §11，两样都要拿掉 |

---

## 1. 卡里有什么

卡根目录（8.3 文件名，**不要子目录**）：

| 文件 | 大小 | 必填 | 作用 |
|---|---:|:--:|---|
| `GX9LDR.BIN` | 270,824 B | ✅ | `navv34` sealed 载荷；sha256 前 8 位 `ac918b7d` |
| `NOVAHOLD.CFG` | ≤511 B | ✅ | 开关（见下表）；超过 511 B 会被截断 |
| `NOVALUT.BIN` | 2,948 B | ✅* | 你要的 look；32 B 头 + 729 节点 × 4 B |
| `NOVALANG.BIN` | 75,008 B | 可选 | 中文语言包（菜单行名仍回退英文，见 README 已知限制） |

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

## 4. 进菜单

**直通模式下点一下 Fn2** —— **按下就生效，不用等松开**。✅ 真机 2026-12-12（navv34）。

**预期**：屏幕被我们的菜单占住，第一页是 `Interface`；相机自己的取景停止刷新（这就是“占屏”）。

按键：

| 键 | 作用 |
|---|---|
| ↑ / ↓ | 选行 |
| `SET`（MENU/SET） | 进改值态（黄框 + `>`）；再按一次确认 |
| ← / → | 翻页（`Looks` 是第 7 页） |
| Fn2 | 回取景（**不退出**，钩子和 LUT 都还在） |
| 按住 Fn2 2 s | 退出（见 §8） |

**如果按不出来**：短按可能落在两次采样之间而整次丢失（§10 第 6 条）。**再点一次**即可；
连续几次都不行，就长按 2 秒退出再重来，或者用硬退出。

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

### 12.2 已归档的真机日志

| 日志 | 日期 | 证明了什么 | 在哪 |
|---|---|---|---|
| `hwlog-2026-12-12-navv28-away-lut.log` | 12-12 | 取景 + JPEG 带 LUT（122 行，行首 `awaylut=1`） | 仓库 [`docs/hwlogs/`](hwlogs/) |
| `hwlog-2026-12-11-navv18-coldboot.log` 等 4 份 | 12-11 | 菜单线 10 项（满屏 864 / 9 页 / 8 键位 / `0x0016` 真写…） | 仓库 [`docs/hwlogs/`](hwlogs/) |
| `hwlog-2026-12-12-navv34-away-menu.log` | 12-12 | Fn2 进菜单 + 直通 LUT（全文见 §12.1） | 工作区 `out/`（**不在 git 里**，所以全文抄在上面） |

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
| `LUTSTR=0` 等于没有 LUT | 🧪 离线（A） | `port/gx9/navv34/lut_str.c`：rung 0 = 0% 混合 = 恒等表 |
| 菜单强度改完存 `NOVAUI.CFG`，卡上 `LUTSTR` 优先 | 🧪 离线 | `navanav.c`（`lut_cfg_stats` / `cfg.lutstr_set` 覆盖 `NOVAUI.CFG`） |
| 一张卡 8 槽位 | 🧪 离线，真机未验 | navv32/navv33 报告与断言 |
| 9³ = 729 节点是格式上限 | 🧪 离线（A，格式） | `tools/cube2novalut.py`、`lut3d_lite.h` |
| IBIS 反复上电风险 | ⚠️ C 级（第三方自述，无实例） | [`reports/sweep-2026-12-12.md`](../reports/sweep-2026-12-12.md) §138 |

### 12.4 还没证的（别当成能用）

- 12 条 film look 在真机上的**颜色**；RAW 不带 LUT（预期，未证）；
- 菜单里改强度、8 槽位切换、回放分流：**只有离线证据**；
- `navv35` 的“第一次开机就生效”（每趟换签名）：**只有离线证据**；
- 冷启动失败的**具体归因**（载荷没跑 / 走了 fixed-image / 门闸判已加载）——现象确认，机制未定案；
- 拔卡看门狗、硬退出：离线断言有，真机没跑过；
- “按住 2 秒退出”目前只有**一次**真机飞行，样本还不够。

---

# English · User manual: getting the real-time LUT working

> **Applies to**: Panasonic Lumix DC-GX9 (firmware 1.5x) with the card payload **`navv34`** (the version
> that ran on hardware on 2026-12-12).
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
| **Back to stock** | **hold Fn2 2 s** → power off → pull the battery ≥2 min → remove the card → boot without it | `Restored: OK`; afterwards it is a stock camera |
| **The menu is stuck** | **hold BACK + AF/AE together for 2 s** (hard exit), or pull the battery | back to the live view; pull the battery ≥2 min if needed |
| **The camera keeps rebooting with a click** | **cut power now: battery first, then the card** | see §11; both have to come out |

---

## 1. What is on the card

Card root (8.3 names, **no subdirectories**):

| File | Size | Required | Role |
|---|---:|:--:|---|
| `GX9LDR.BIN` | 270,824 B | ✅ | the navv34 sealed payload; sha256 starts with `ac918b7d` |
| `NOVAHOLD.CFG` | ≤511 B | ✅ | switches (below); anything longer is truncated |
| `NOVALUT.BIN` | 2,948 B | ✅* | the look you want; 32 B header + 729 nodes × 4 B |
| `NOVALANG.BIN` | 75,008 B | optional | Chinese language pack (the menu row names still fall back to English) |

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

## 4. Opening the menu

**In pass-through, tap Fn2 once** — **it acts on the press, no need to wait for the release**.
✅ hardware, 2026-12-12 (navv34).

**Expected**: our menu takes the screen and starts on `Interface`; the camera’s own live view stops
refreshing (that is what “taking the screen” means).

| Key | Action |
|---|---|
| ↑ / ↓ | select a row |
| `SET` (MENU/SET) | enter edit mode (yellow frame + `>`); press again to confirm |
| ← / → | page ( `Looks` is page 7 ) |
| Fn2 | back to the live view (**does not exit**; hooks and LUT stay) |
| hold Fn2 2 s | exit (§8) |

**If it will not open**: a short tap can fall between two samples and be lost entirely (§10 item 6).
**Tap again**; if several tries fail, hold 2 s to exit and start over, or use the hard exit.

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
| 6 | The look is there but Fn2 will not open the menu | a short tap fell between two samples and was lost | is `awaytap` growing? | tap again; hold 2 s to exit and retry; navv34 samples every 5 ms |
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
| `LUTSTR=0` means no LUT | 🧪 offline (A) | `port/gx9/navv34/lut_str.c`: rung 0 = a 0% blend = the identity table |
| Menu strength is saved to `NOVAUI.CFG`, the card’s `LUTSTR` wins | 🧪 offline | `navanav.c` (`lut_cfg_stats` / `cfg.lutstr_set` overriding `NOVAUI.CFG`) |
| 8 slots on one card | 🧪 offline, never on hardware | navv32/navv33 reports and assertions |
| 9³ = 729 nodes is the format limit | 🧪 offline (A, format) | `tools/cube2novalut.py`, `lut3d_lite.h` |
| IBIS repeated power-up risk | ⚠️ grade C (competitor’s self-report, no instance) | [`reports/sweep-2026-12-12.md`](../reports/sweep-2026-12-12.md) §138 |

### 12.4 Not proven yet (do not treat as usable)

- The **colours** of the 12 film looks on hardware; RAW carrying no LUT (expected, unproven).
- Changing strength in the menu, the 8-slot switch, the playback split: **offline evidence only**.
- navv35’s “first boot just works” (a fresh signature per boot): **offline evidence only**.
- The **cause** of the cold-start failure (payload never ran / fixed-image path / gate thought it was
  loaded) — the symptom is confirmed, the mechanism is not settled.
- The card-gone watchdog and the hard exit: offline assertions exist, never run on hardware.
- “Hold 2 s to exit” has exactly **one** hardware flight so far; not enough samples.
