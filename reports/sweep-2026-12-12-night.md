# GX9 / Lumix 生态扫描 · 2026-12-12 夜（第二轮增量）

> **采集窗口**：`2026-12-12T10:41Z`（上一轮截止）→ `2026-12-12T12:22Z`（本报告截止，北京时间 18:41 → 20:22）。
> **方法**：GitHub REST（未认证；本轮重新取 `rate_limit`，core 60/h 可用）+ 仓库 contents API 直读 `PROGRESS.md`/`README`/`faq.html` + EOSHD 论坛页 HTML 解析 + 松下官方支持页 + `web_search`。所有时间戳/计数/下载数取自**本轮** API 或页面字节，未沿用上一轮数字。
> **本机环境两个限制（影响方法，不影响结论）**：① `raw.githubusercontent.com` 被拦（HTTP 000），原文一律走 `api.github.com/.../contents`；② 本机 `jq` 不可用、控制台 GBK，JSON 用 Python 解析并把中文写入临时 UTF-8 文件再读。
> **证据分级**：**A** = 本轮直接读到的 API/文件/页面字节；**B** = 多源互证或由 A 直接推出；**C** = 单方自述、页面相对时间或未验证假设（明确标注）。
> **纪律**：只新建本文件；未改代码、`_todo.json`、`CURRENT.md`、卡包。每条带 URL；拿不到的一律进 §5，不补、不猜。

---

## 0. 一页纸

### 今晚最重要的三条

1. **#7 的报告者把"菜单撕裂"缩小成了一个很硬的形态（11:52:49Z）**：**每次**开菜单都在，**约 2 秒后才渐入**（不是瞬时），**所有 tab 都中**，**关菜单即自行恢复**，**后屏和 EVF 同时坏**，**与场景/显示模式无关**。他还复述了一句关键判断："卡上 runtime 自己什么都不 hook（取景是固件侧的事），如果固件在开菜单时 latch 了一个 pitch/分辨率却不刷新，就正好解释逐行错位"。→ 这是本轮**唯一新增的、可直接用于我们白屏/花屏排除法的真机数据**（[#7 comment](https://github.com/hoangphi01/novax9/issues/7#issuecomment-7651081948)）。
2. **维护者发了"在屏上取数"的测试构建思路（11:18:53Z），但公开侧拿不到这个 BIN**：`0.1.3AFTEST` 在胶片名下面画三行状态（`L` 当前取景宽高 / `D` 变化后 latch 的宽高 / `u` 状态字），让没有 AF 镜头的他也能远程读真机数字。**该评论正文 2,524 字符、不含任何附件链接**；releases 仍只有 v0.1.0–v0.1.3、提交里也没有对应产物。同一帖把"崩溃/重启循环 → **电池和 SD 卡一起拔**、等 20 s、只装电池、换回正常 0.1.3"写成测试构建硬规则（与 10:41Z `IMPORTANT_NOTICE` 第④条一致）（[#5 comment](https://github.com/hoangphi01/novax9/issues/5#issuecomment-7650617799)、[releases](https://github.com/hoangphi01/novax9/releases)）。
3. **"卡文件系统坏"这条线：外部只有"卡满/机内格式化"，没有任何人报过"真损坏"**。最接近我们的不是对手，而是**队友 FuchaZ 12-10 的 §15**：只写出 `GX9E1.TXT`、`E1B/E2` 缺失 → 判为**卡写入/挂载异常**；同一轮相机首次插卡报"卡已满"、重插才正常；之后间歇报"重新插入 SD 卡/换一张卡"，**机内格式化后仍出现**，他怀疑 128 GB TF + 卡套/金手指/卡座接触，并给出"2 GB 写读校验或确认后重分区 32 GB FAT32"的下一步（[PROGRESS §15](https://github.com/FuchaZ/gx9-firmware-lab/blob/main/PROGRESS.md)）。→ **"Windows 报 Full Repair Needed / 文件系统真坏了"目前仍是我们的独有观察**，详见 §3。

### 对其他问题的直接回答

| 问题 | 回答 |
|---|---|
| novax9 10:41Z 后有新东西吗？ | **没有新版本、没有新二进制、没有新提交**：`since=10:41:29Z` 的 commits 返回 **0 条**；releases 仍 4 个（v0.1.3 是 12-11T21:05Z）。有新**评论**：`#7` 一条（11:52:49Z）、`#5` 一条（维护者 11:18:53Z）、`#1` 一条（10:42:03Z）。仓库 `updated_at=12:00:44Z` 来自 #7 评论，**不是代码**（A）。 |
| issue #7 / #9 有新回复吗？ | **#7 有**（报告者回答 5 问，见上）；**#9 仍然 0 回复**（截至 12:21:56Z，`comments=0`）。维护者没在 #9 里回，但在 #5 的测试构建说明里覆盖了"冻死/崩溃"的处置。 |
| 有人报"卡需要格式化 / 首启不生效 / 卡死"吗？ | **卡需要格式化：无**。**首启不生效：无**（他们只有 FAQ 的"卡-only 更新必须拔电池冷启动"）。**卡死：10:41Z 后 0 条**；#9（10:29Z）是**镜头相关 UI 冻死**，不是卡。 |
| FuchaZ 下午/晚上有新 commit 吗？ | **没有**。`main` HEAD 仍是 `09150d1f`（08:00:26Z），另一个分支 `docs/lut-2026-12-09` 停在 `84b9e5c1`，无 PR。 |
| Muyky/上游有新动静吗？ | Muyky 最后提交 12-11T12:41:37Z；Mujito 最后 12-11T11:19:43Z（0.1.3 之前那批 README 刷）；上游 `frxncyyy/nova` 今日 0 提交，PR #29 仍停在 06:39Z。 |
| 新项目？ | 今日新建两个，都**与 GX9 固件无关**：`wynnmod/lumen`（S5M2）、`hjq73602-sys/LUMIX-PAD`（S5 安卓传图 App）。另有 `TomaszBojanowski/gpxcam-t1000e`（Lumix GPS 卡）今日活跃，但其"damaged file system"说的是**GPS 卡自己的存储**，不是相机 SD 卡。 |

---

## 1. 时间线（UTC；北京时间 = UTC+8）

| UTC | 来源 | 事件 | 与我们关系 |
|---|---|---|---|
| 12-12 10:42:03 | [novax9 #1](https://github.com/hoangphi01/novax9/issues/1#issuecomment-7650126483) | `kaweewattt` 补测：Olympus 12-40 f2.8 上**只在被摄体明亮时**出 AF 半按拉伸，附两段视频 | 把 #5 的"与场景亮度相关"从"可能"变成"他的稳定复现"；我们做取景 A/B 时**别在暗环境测** |
| 12-12 11:13:53–11:21:53 | [我方 gx9-nova-menu](https://github.com/angelevil-code/gx9-nova-menu/commits/main) | 4 条提交：hot-insert 使用指南重写、23 条中文串、`LUT-PIPELINE.md`（1,523 行）、6 个第三方 `.cube` 转换/加载（13/33/65 网格，unicorn 验证） | **我方，不是对手**；公开仓 `pushed_at=11:21:55Z` 即来自这里，检索时别误判成"对手更新" |
| 12-12 11:18:53 | [novax9 #5](https://github.com/hoangphi01/novax9/issues/5#issuecomment-7650617799) | 维护者回复：做 **0.1.3AFTEST** 测试构建，胶片名下方画 `L`/`D`/`u` 三行；给出"听到咔哒/闷响或重启循环 → **电池和 SD 卡一起拔**、等 20 s、只装电池、换回 0.1.3"；**正文无附件链接** | ★ 低成本真机取数法；安全口径与 10:41Z `IMPORTANT_NOTICE` 第④条一致 |
| 12-12 11:21:55 | [我方仓库](https://github.com/angelevil-code/gx9-nova-menu) | `pushed_at` 更新（同 11:21:53 的 `.cube` 提交） | 仅作时间参照 |
| 12-12 11:52:49 | [novax9 #7](https://github.com/hoangphi01/novax9/issues/7#issuecomment-7651081948) | 报告者回答 5 问：**每次**都发生；**约 2 s 后渐入**；**所有 tab**；**关菜单恢复正常**；**后屏+EVF 都坏**；与场景/显示模式**无关** | ★★ 本轮最重要外部数据：把"菜单打开→延迟重配/一次 latch 未刷新"钉得更死 |
| 12-12 ≈11:2x | [EOSHD p21](https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/page/21/?do=findComment&comment=862717) | Andrew：**固件 dump 工具在做**，Mac/Windows App **经 USB 只读**取固件、无需改机；想要 GH7/S5 OG/S5 II X/S1H 的 dump | 生态门槛可能下降；**名单里仍无 GX9**（C：页面相对时间"1 hour ago"） |
| 12-12 11:57:48 | [gpxcam-t1000e](https://github.com/TomaszBojanowski/gpxcam-t1000e/commit/0052cf73) | 合并 docs 分支；此前 09:33–09:46Z 有 3 条关于"damaged file system / 时区随文件系统丢失"的测试与文档提交 | **易误读**：那是 GPS 卡（T1000-E）自己的存储/文件系统，不是 LUMIX SD 卡（A：提交说明与测试文件均为 `tz_store`/`test_storage`） |
| 12-12 ≈12:0x | [EOSHD p21](https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/page/21/?do=findComment&comment=862722) | Andrew 再确认：周末放下载链接；提供固件 dump 的人送终身 Magic Lumix Pro | 对手生态在扩"素材来源"，仍非 GX9（C：页面相对时间"22 minutes ago"） |
| 12-12 12:00:44 | GitHub API | novax9 仓库 `updated_at` 变化 | **来自 #7 评论，不是提交**（A） |
| 12-12 12:15–12:22 | GitHub API | v0.1.3 资产下载数 **12 / 12 / 8**（上一轮 10:41Z 为 **9 / 9 / 4**）；仓库 **25★ / 2 fork / 9 open issues**；无 0.1.4 | 采用面**缓慢**增长，仍是个位数到十几的下载量；别把它当装机量（A，快照） |

---

## 2. 三栏

### 2.1 可借鉴（具体抄什么）

1. **"在屏上打状态字"的取数法（AFTEST 的 `L`/`D`/`u`）**：他没有 AF 镜头、不能复现，于是让用户看屏幕读数字——`L`=当前取景宽高、`D`=变化后 latch 的宽高（只闪一帧也留住）、`u`=状态字。**具体动作**：我们的白屏/花屏调查卡也应在取景角上打一行 `W H S M T`（plane w/h、stride、mode、tick），用户拍一张照片回传即可判"几何有没有变"，不依赖串口/U 盘日志（[#5](https://github.com/hoangphi01/novax9/issues/5#issuecomment-7650617799)）。
2. **#7 的五问现场问卷可直接固化成模板**：①每次还是偶发？②所有 tab 还是只有 COLOUR？③关菜单是否自行恢复？④后屏还是 EVF？⑤随场景/显示模式变不变？——报告者的回答（每次、~2 s、全 tab、恢复、双屏、无关）把范围压到"菜单打开触发的延迟重配 + 全屏合成路径"。**具体动作**：我们遇到新白屏/花屏现场，先按这 5 问收数据再动手。
3. **"约 2 秒后渐入"是一条新的时间线索**：不是逐帧错，也不像瞬时 latch，更像**开菜单后 1–3 s 内某个延迟任务/重配**才发生。**具体动作**：我们 Fn2 开菜单的实验里，把采样点从"打开瞬间"扩到 `0 / 500 ms / 1 s / 2 s / 3 s`，并查菜单打开路径上的延迟/定时器。
4. **机内格式化写成安装指南第一步（三方一致，可照抄口径）**：JimiZhou 两次实测、Muyky README、novax9 FAQ 都写"**在相机里格式化**，尤其 64 GB+ 的 exFAT 卡，避免 macOS exFAT 引发的误报满卡"（[Muyky README](https://github.com/Muyky/gx9-film-test)、[novax9 FAQ](https://github.com/hoangphi01/novax9/blob/main/faq.html)、[JimiZhou 12-11](https://github.com/hoangphi01/novax9/issues/2#issuecomment-7607708278)）。**具体动作**：指南首屏加一句"PC/macOS 格式化过的卡必须机内再格，>32 GB 尤其"。
5. **卡目录卫生：FAT32 8.3 短名 + 清 `._*`**：S5 的 Luminol 明确写"`<= 32 GB` 的 FAT32 卡须遵守纯 ASCII 8.3 短文件名；刷机时保持卡槽 1 根目录简洁并清理 `._*` 隐藏文件"（[Luminol README](https://github.com/LumiMod/Luminol)）。**具体动作**：卡包交付检查加两条——根目录只留短名文件、删 `._*`/`.DS_Store`；写卡后做只读校验。
6. **松下官方错误码当故障树用**：官方 GX9 错误表里有 `Memory card Error` / `Memory card error. Format this card.` / `Please check the card.` / `Insert SD card again.` / `This card is not formatted with this camera…`，且明确"**在 PC 等设备上格式化过的卡，要在相机上重新格式化**"（[错误消息表](https://help.na.panasonic.com/answers/troubleshooting-error-messages-panasonic-lumix-cameras/)、[GX9 格式化步骤](https://help.na.panasonic.com/answers/how-to-format-the-sd-card-on-a-lumix-camera/)）。**具体动作**：把这几条映射到"卡坏 / 固件没加载 / 签名没上传"三条排查分支。
7. **崩溃/重启循环的安全条款（他们今天第二次写）**："听到咔哒/闷响或重启循环 → 立刻**电池和 SD 卡一起拔**，等 20 s，只装电池"（[#5](https://github.com/hoangphi01/novax9/issues/5#issuecomment-7650617799)）。**具体动作**：进我们真机 SOP；与我们今晚"卡 FS 坏"叠加时，先拔卡冷启动确认"是卡还是固件"。
8. **EOSHD 的"USB 只读 dump"工具值得盯**：如果周末真发布，它是社区认可的**低风险**取固件路径，可能带来新的第三方 GX9 尝试者；也给我们一条"让别人独立复现我们地址"的入口（**但当前名单无 GX9**，别当成 GX9 支持）（[EOSHD p21](https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/page/21/?do=findComment&comment=862722)）。

### 2.2 需规避（具体规避什么）

1. **别把 `0.1.3AFTEST` 当成"已公开、可下载"的构建**：评论说"attached file"，但正文无链接，releases/commits 也没有产物。我们在对外口径或内部复现里引用它，会踩"引用不存在的东西"（A）。
2. **别把 #7 里报告者那句 "card runtime hooks nothing itself" 当技术结论**：那是**用户**的复述/推断，不是维护者确认；同帖维护者只确认了"取景渲染路径、可能是 stride/pitch 失配"。
3. **别把 #9 的"拔插镜头脱困"当通用恢复步骤**：那是镜头事件耦联的 UI 冻死（Olympus 14-150 / 12-40），他自己也是先按 Trash 再拔插镜头；常规恢复仍应是断电/拔卡（[#9](https://github.com/hoangphi01/novax9/issues/9)）。
4. **别把"菜单 2 s 后裂"归因到颜色/LUT 引擎**：颜色正常、菜单正常，坏的是取景层；颜色线（签名/上传）与显示线（plane 几何）要分开查。
5. **别拿 gpxcam 的 "damaged file system" 当相机 SD 卡证据**：它说的是 GPS 卡自己的 `tz_store` 存储（[commit 7045f858](https://github.com/TomaszBojanowski/gpxcam-t1000e/commit/7045f858)）。
6. **卡状态可疑时停止写卡下结论**：FuchaZ §15 的原话教训是"E1-only 是**卡写入/挂载异常**，不能据此判断 seal/init_mem；**停止在该卡上继续做载荷结论**，换已知好卡/卡套后再测"。今晚我们撞到 `Full Repair Needed`，正好落在同一条纪律上。
7. **别把 docs/SEO/多语/标签当进展**：本轮 novax9 **0 提交**；#6 的 `documentation`、#5 的 `help wanted` 是标签，`updated_at` 变化不代表新评论。
8. **别用 release 下载数推断装机量**：v0.1.3 三个资产 12/12/8，可能含重复下载/CI/我们自己的核对下载；只能说"仍很小"。

### 2.3 无价值

1. **novax9 本轮 0 提交、0 新 release、0 二进制**：`since=10:41:29Z` 为空；仓库 `updated_at` 12:00:44Z 是评论所致（A）。
2. **元数据/标签类变化**：#6 打 `documentation`/`enhancement`、#5 打 `help wanted`（上一轮已澄清，本轮无新增技术含义）。
3. **#8（彻底关 NR）**：功能请求，作者自称"以前逆向见过隐藏 NR index 0"但无地址/证据（C），与 LUT/显示线无关。
4. **`hjq73602-sys/LUMIX-PAD`**：今天 06:14Z 新建的 Kotlin 安卓 App（S5 一代 Wi-Fi 监看 + USB 导 RAW + 端侧 LUT），0★、98 KB、README 是方案书（[repo](https://github.com/hjq73602-sys/LUMIX-PAD)）；S5 App，与 GX9 固件无交集。
5. **`TomaszBojanowski/gpxcam-t1000e`**：Lumix 蓝牙 GPS 卡项目，今日活跃但与固件/LUT 无关；其"文件系统损坏"是 GPS 卡自己的存储（[repo](https://github.com/TomaszBojanowski/gpxcam-t1000e)）。
6. **邻域三仓今日动态**：`wynnmod/lumen` 只是把 `v0.1.1-flashfast-rc1` 提升为 `hw_verified`（S5M2）；`FilipNone/hesperus-novem` 08:04Z 发 0.8.0（S9 仿真）；`JoshuaStorm/gm-storm1` 04:52Z 提交（GM1）——都无 GX9 相关（[lumen](https://github.com/wynnmod/lumen)、[hesperus](https://github.com/FilipNone/hesperus-novem)、[gm-storm1](https://github.com/JoshuaStorm/gm-storm1)）。
7. **Mujito 的 5 条 README 提交是 12-11 的**（11:13–11:19Z），不是今天；今天 0 动作（[repo](https://github.com/Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA)）。
8. **中文社区**：本轮 B 站 API 返回反爬 HTML（非 JSON），未取到可用新内容；见 §5。

---

## 3. 明确回答：有没有人也遇到"卡文件系统坏"这类问题？他们的解法是什么？

### 3.1 一句话结论

**有"卡满/格式/挂载异常"的同族记录（外部 2 人 + 官方文档 + 邻域项目），但没有任何一条是"Windows 报 Full Repair Needed / 卡文件系统真损坏"。** 公开侧最接近我们的是**队友 FuchaZ 12-10 §15**（写入/挂载异常、卡满、重插、机内格式化后仍偶发"重新插入 SD 卡"）。也就是说：**"卡卫生"别人踩过、有成熟解法；"卡 FS 真坏导致首启不加载"目前仍是我们的独有观察。**

### 3.2 逐条证据与解法

| # | 来源 / 时间 | 现象（原文要点） | 他们的解法 | 与我们的差异 |
|---|---|---|---|---|
| 1 | **JimiZhou**（国行 GX9 用户）[12-11 02:31Z](https://github.com/hoangphi01/novax9/issues/2#issuecomment-7607708278) | **macOS 格式化的 exFAT 64 GB 卡**：0.1.2 能启动，但相机报**假"memory card full"**（卡还有 ~58 GB，且当时还能写照片） | **机内重新格式化**（相机自己的 exFAT 布局）→ 错误消失、loader 正常 | 他是"能写能拍但报满"；我们是"PC 判文件系统坏、首启不加载" |
| 2 | **JimiZhou** [12-12 09:02Z](https://github.com/hoangphi01/novax9/issues/2#issuecomment-7648802418) | 同上问题**复现**："macOS 格式化的 exFAT 卡会假报卡满并拒绝拍摄；机内格式化后一切正常" | 机内格式化；建议在安装指南写">32 GB 卡"这一条 | 同上；他们把这条转成了 FAQ（见 #4） |
| 3 | **Muyky**（GX9 RAM-only 端口作者）[README](https://github.com/Muyky/gx9-film-test)（最后更新 12-11T12:41Z） | 快速使用第 1 条：**"先机内格式化 SD 卡（尤其 64 GB+，避免 macOS exFAT 格式化引发误报满卡）"**，中英双语各写一遍 | 机内格式化 | 与我们"卡坏"不同层，但同属"PC 格式化 exFAT 的坑" |
| 4 | **novax9 FAQ**（09:33Z 的 `6cdbaa3` 把 JimiZhou 的修法收进 FAQ）[faq.html](https://github.com/hoangphi01/novax9/blob/main/faq.html) / [commit](https://github.com/hoangphi01/novax9/commit/6cdbaa3cf6347d8dddbf64b2b723a163df72629e) | 新增 Q："相机说 memory card full 但卡还有空间？" A："通常是电脑（如 macOS exFAT）格式化所致；**在相机里格式化**，GX9 会写自己的布局；**>32 GB 这是可靠解法**；用相机格式化过的卡（安装指南要求 FAT32）" | 机内格式化 | 他们把用户实测**转成官方口径**，署名 JimiZhou |
| 5 | **松下官方**（GX9 适用）[格式化指南](https://help.na.panasonic.com/answers/how-to-format-the-sd-card-on-a-lumix-camera/) / [错误消息表](https://help.na.panasonic.com/answers/troubleshooting-error-messages-panasonic-lumix-cameras/) | "**若卡在 PC 或其他设备上格式化过，请在相机上重新格式化**"；GX9 错误表含 `Memory card Error`、`Format this card?`、`Please check the card`、`Insert SD card again`、`This card is not formatted with this camera…` | 机内格式化 / 换卡 / 重插 / 送修 | 官方只给"格式化/换卡"，不含"文件系统坏了怎么救数据" |
| 6 | **Luminol**（S5/S5D 开源固件）[README](https://github.com/LumiMod/Luminol) | "**<=32 GB 的 FAT32 卡须遵守纯 ASCII 8.3 短文件名**；刷机时保持卡槽 1 根目录简洁并**清理 `._*` 隐藏文件**" | 8.3 短名 + 清 `._*` + 根目录精简 | 不同机型，但这是**卡目录卫生**的成熟做法，可直接抄 |
| 7 | **FuchaZ**（队友，12-10 晚 §15）[PROGRESS](https://github.com/FuchaZ/gx9-firmware-lab/blob/main/PROGRESS.md) | ① debug E1B 只写出 `GX9E1.TXT`、`E1B/E2` 缺失；**同一轮首次插卡报"卡已满"，重插才正常**；离线 `payload_seal.py verify` 全 PASS → 判为**卡写入/挂载异常**，不是载荷问题；② 相机**间歇报"重新插入 SD 卡/换一张卡"，在相机内格式化后仍出现**；③ 当前卡是 **128 GB TF + SD 卡套**，新卡、无备用卡，写入/挂载不可靠 | ① 停止在该卡上做载荷结论，换已知好卡/卡套；② 重插/更换 TF 卡套、清洁金手指/卡座、直接读 microSD；③ 机内格式化 + 连续写 canary/status 确认小文件能落地；④ 仍报"卡满/重新插入" → **2 GB 写读校验，或经确认重分区 32 GB FAT32** | **最接近我们**：同属"写入/挂载异常"，且已经把"卡套/触点"列为嫌疑；但他没看到 Windows 侧 `Full Repair Needed`，也没把"首启不加载"归因到卡 |

### 3.3 与我们今晚事实的对照

| 今晚事实 | 公开侧对照 | 判断 |
|---|---|---|
| 首启不加载 ≈ **SD 卡文件系统坏了**（Windows 报 `Full Repair Needed`） | 无人报过同形态；FuchaZ §15 只有"写入/挂载异常 + 卡满 + 重插" | **独有（暂）**；但 §15 的"停止在该卡上做结论"完全适用 |
| JPEG 带 look（早前已验） | novax9 0.1.3 有第三方像素级确认（09:02Z，上一窗口）；本轮**无新增**第三方验证 | 我们不是唯一，但本轮对手没有新证据 |
| 相机卡死一次（写卡符号常转、画面冻结，拔电池恢复） | #9（10:29Z）是**镜头相关 UI 冻死**；#5 的测试构建安全条款把"重启循环/咔哒声"写成"拔电池+卡" | 同族但**触发不同**；本轮 10:41Z 后无新增卡死报告 |
| 签名门闸 `0x0403E87E` / 影子 `0x06359738` / 模式表 `0x05ECE76C` 由队友 FuchaZ 独立验证 | 公开层面仍只有**地址**（novax9 spec、Muyky 分析）；"签名≠影子才上传"的行为**没有**外部独立记录 | 行为仍属我方产出；本轮外部无新增 |

### 3.4 为什么"卡坏"这条仍然算我们的独有发现

- 外部所有人（JimiZhou、Muyky、novax9 FAQ、松下官方）都把问题停在"**假报卡满 → 机内格式化**"，没有人走到"**PC 侧文件系统结构损坏 → 相机加载器读不到文件**"。
- 队友 FuchaZ 走到"**写入/挂载异常**"，但他归因到**卡套/触点**，下一步是"换卡套/重分区 32 GB FAT32"，**没有**记录 Windows 报 `Full Repair Needed` 这一层。
- 因此：对外可以说"我们观察到一种社区尚未记录的失效形态"（C，需要我们自己补证据：`chkdsk` 原始输出、格式化前后对照、换卡对照）；**不要说"别人也遇到过"**——本轮检索不支持。

---

## 4. 逐目标结论

### 4.1 novax9（`hoangphi01/novax9`）

- **版本**：无 0.1.4。releases 仍 4 个；v0.1.3（12-11T21:05Z）资产 `GX9LDR.BIN` 213,392 B（下载 **12**）/ `NOVALUTS.BIN` 721,120 B（**12**）/ `SHA256SUMS`（**8**）。上一轮 10:41Z 为 9/9/4（[releases](https://github.com/hoangphi01/novax9/releases/tag/v0.1.3)）。
- **提交**：10:41:28Z 的 `98dde9d1`（IMPORTANT_NOTICE 5 条安全经验）之后 **0 条**（`since=10:41:29Z` 返回空）。
- **评论**：
  - **#7**：报告者 11:52:49Z 回答 5 问（详见 §0/§1），并认同"stride/pitch + 一次 latch 未刷新"的方向；关键补充是"**~2 s 后渐入**"（[comment](https://github.com/hoangphi01/novax9/issues/7#issuecomment-7651081948)）。
  - **#5**：维护者 11:18:53Z 发 `0.1.3AFTEST` 说明（`L`/`D`/`u` + 安全条款），**正文无附件链接**（[comment](https://github.com/hoangphi01/novax9/issues/5#issuecomment-7650617799)）。
  - **#1**：kaweewattt 10:42:03Z 确认"12-40 f2.8 + 明亮场景"才复现（[comment](https://github.com/hoangphi01/novax9/issues/1#issuecomment-7650126483)）。
  - **#9**：仍 **0 回复**（12:21:56Z 复核）。
- **"卡需要格式化 / 首启不生效 / 卡死"三类新报告**：**均无**。卡相关只有 FAQ 的旧条目；首启只有"卡-only 更新必须拔电池"；卡死只有 #9（10:29Z，镜头相关）。
- **仓库面**：25★ / 2 fork / 9 open issues；`updated_at=12:00:44Z` 来自评论（A）。

### 4.2 FuchaZ（`FuchaZ/gx9-firmware-lab`，我方同源仓）

- **今日下午/晚上无新提交**：`main` HEAD = `09150d1f`（08:00:26Z，PROGRESS 66–69 + patch 0014），另一分支 `docs/lut-2026-12-09` 停在 `84b9e5c1`，无 PR；`PROGRESS.md` 最后仍是 §69（15:5x，疑似串键未定位，三条候选方向未验证）。
- **他有没有遇到卡文件系统问题**：**有，而且记录在 §15（2026-12-10 晚）**——E1-only 写入、首次插卡"卡已满"、重插正常、机内格式化后仍偶发"重新插入 SD 卡"、128 GB TF+卡套、判为写入/挂载异常，下一步"换卡套/清洁触点/机内格式化+canary/**2 GB 写读校验或重分区 32 GB FAT32**"（[PROGRESS](https://github.com/FuchaZ/gx9-firmware-lab/blob/main/PROGRESS.md)）。
- **注意**：他的 PROGRESS 截止 08:00Z 提交，**没有**记录今晚的 `Full Repair Needed` / 首启不加载归因；不能把他的 §15 直接当作"今晚卡坏"的验证。

### 4.3 Muyky / Mujito / 上游 `frxncyyy/nova`

| 目标 | 本轮状态（A） | 备注 |
|---|---|---|
| [Muyky/gx9-film-test](https://github.com/Muyky/gx9-film-test) | 0 提交 / 0 issue / 0 release（最后提交 12-11T12:41:37Z，双语 README v5.2） | README 已写"机内格式化，尤其 64 GB+，避免 macOS exFAT 怪癖"（中英各一遍） |
| [Mujito123/NAJMAH…](https://github.com/Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA) | 0 提交 / 0 issue；release `v1.0.0`（12-10T19:06Z）`NAJMAH-GX9.zip` 下载 **0** | 12-11 那 5 条 README 刷是在窗口前 |
| [frxncyyy/nova](https://github.com/frxncyyy/nova)（上游） | 0 提交；PR #29 仍 06:39Z（无新评论）；8 个 open PR | PR #20/#18（GX85 Open Gate）等无变化 |

### 4.4 EOSHD（Magic Lumix）

- 20 小时前 Andrew 回"授权适用于 S5 II、GX80、G9 II、GH7 等"——**仍无 GX9**。
- 本轮新增（≈11:2xZ、≈12:0xZ，页面相对时间，C）：**固件 dump 工具在做**，"Mac/Windows App 经 USB 只读读固件，无风险、不用改机"；征集 GH7 / S5 OG / S5 II X / S1H 的 dump；"周末放下载链接，提供固件者送终身 Magic Lumix Pro"（[comment 862717](https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/page/21/?do=findComment&comment=862717)、[comment 862722](https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/page/21/?do=findComment&comment=862722)）。
- 判断：**短期不构成 GX9 竞争压力**；但"USB 只读 dump"若落地，会降低外部复现门槛（值得下周再看一次）。

### 4.5 新出现项目（GitHub，今日）

| 仓库 | 首次出现 | 今日动态 | 判定 |
|---|---|---|---|
| [wynnmod/lumen](https://github.com/wynnmod/lumen) | 12-12T03:35Z 建仓 | 08:46Z `FLSHFST.LMD`（Burst HUD/120Hz）、08:50Z 把 v0.1.1-flashfast-rc1 提升为 `hw_verified` | S5M2 RTOS 热加载底座；工程形态可看，**无 GX9** |
| [hjq73602-sys/LUMIX-PAD](https://github.com/hjq73602-sys/LUMIX-PAD) | 12-12T06:14Z 建仓 | 08:22Z 最后 push；README 是方案书（Kotlin/Compose/NDK/OpenGL，S5 平板传图+RAW+LUT） | **与 GX9 固件无关**；0★ |
| [TomaszBojanowski/gpxcam-t1000e](https://github.com/TomaszBojanowski/gpxcam-t1000e) | 更早（非今日建仓） | 09:33–11:57Z 多条提交：tz_store 测试、GUIDE/HARDWARE 文档、11:57Z 合并 docs | Lumix GPS 卡；**"damaged file system" 指 GPS 卡自身存储，别误读** |
| [FilipNone/hesperus-novem](https://github.com/FilipNone/hesperus-novem) | 更早 | 08:04Z 发 0.8.0（保留位/向量编码按未定义处理） | S9 仿真器；邻域 |
| [JoshuaStorm/gm-storm1](https://github.com/JoshuaStorm/gm-storm1) | 更早 | 04:52Z 提交 | GM1 no_std Rust；邻域 |

**按关键词 `gx9` / `lumix firmware` / `lumix lut` 的仓库检索**：除上述与我方三仓外，没有新的 GX9 相关仓库（`gx9 created:>2026-12-01` 命中 8 个，全是已知仓；`lumix created:>2026-12-11` 只命中 lumen 和 LUMIX-PAD）。

### 4.6 中文社区

- B 站搜索 API 返回**反爬 HTML**（非 JSON），本轮未取到新视频数据；`web_search` 中文查询也无 GX9 固件新内容命中。**不据此下"没有新内容"的结论**，只记"未获取"（见 §5）。

---

## 5. 未获取到（不编）

1. **`0.1.3AFTEST` 二进制本体**：评论无附件链接、releases/commits 无产物 → 无法核对它是否存在、大小、哈希、是否真能跑（[#5](https://github.com/hoangphi01/novax9/issues/5#issuecomment-7650617799)）。
2. **EOSHD 两条新帖的精确 UTC 时间**：页面只给"1 hour ago / 22 minutes ago"，本报告只能给 ≈11:2xZ / ≈12:0xZ（C）。
3. **#9 的维护者回复**：截至 12:21:56Z 仍无；他是否会在 #9 单独回，未知。
4. **B 站/中文社区**：API 反爬（返回 HTML），未用浏览器二次尝试。
5. **Reddit / DPReview 站内检索**：`reddit.com/search.json` 连接失败；因此"Windows `Full Repair Needed` + Lumix"的论坛级实证**未取到**（GitHub 全域搜索 + web 搜索均未命中）。
6. **issue 附件视频内容**：#1/#7/#9 的用户视频未看，只能引用文字描述。
7. **FuchaZ 未提交的本地进展**：公开侧不可见；只能确认他 08:00Z 后无提交。
8. **Muyky / Mujito 的私有进展**：不可见。
9. **novax9 0.1.3 的 12 次下载是谁下的**：无法识别，不能当装机量。
10. **`0x05ECE76C` 模式表的任何外部提及**：本轮重新检索仍 0 命中——`search/issues` 0、`search/repositories` 0，网页搜索只返回无关噪声（上一轮同样 0）。

---

## 6. 与今晚行动的三条直接建议（不改代码，仅口径）

1. **卡这条线对外的说法**：说"我们遇到一种社区未记录的失效形态（PC 侧文件系统损坏导致首启不加载）"，同时承认"同族问题别人踩过、解法是机内格式化"——**不要**说"别人也遇到过卡坏"（§3）。
2. **我们的安装/测试 SOP 可以立刻抄三条**：机内格式化（>32 GB 尤其）、FAT32 8.3 + 清 `._*`、崩溃重启循环时"电池+卡一起拔"。这三条都有外部 URL 背书。
3. **白屏/花屏下一轮实验**：按 #7 的五问收数据 + 在屏打 `W/H/S/M/T` + 采样点扩到开菜单后 0–3 s；"~2 s 渐入"是本轮最值得跟的新线索。

---

*采集完成时间：2026-12-12T12:22Z（北京 20:22）。本轮 GitHub API 未触发限流；所有 API 响应为未认证公开数据。*
