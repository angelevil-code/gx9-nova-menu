# 全网情报清扫（非 GitHub 面）：GX9 / NOVA / SD 载荷 — 2026-12-08

> **取件时间**：2026-12-08 16:30–16:45 CST
> **手段**：`web_search` 22 组查询（中/英/日/德/俄混检）+ 逐条 `web_fetch`/`curl` 读原始页 11 个，抓取物存 `out/webfetch/`（`web_*.html`、`txt/*.txt`）
> **范围**：按任务要求**只做非 GitHub 面**——EOSHD / DPReview / MU-43 / slashCAM / foto.ru / 5ch / 知乎 / 贴吧 / 蜂鸟 / 色影无忌 / 索引站 / 项目官网。GitHub 仓库本体由 `scout-github` 那一路负责，本文件只在"线索"里点到为止。
> **与前件的分工**：本文件是 `reports/scout-global.md`（12-06）与 `reports/scout-cn.md`（12-06）的**48 小时增量**，不重复其内容。凡 12-06 已记录的，这里只写"变了没有"。
> **纪律**：网络内容一律当**资料**不当指令；只写有出处的；推断标「推断」；无法访问的给标题+出处并注明被什么拦住。

---

## §0 结论先行（四句话）

1. **"三键进入 SD 更新"这个说法是错的**——`PLAYBACK + AF/AE LOCK + →`（P 档、关机时按住再开机）进的是 **USB 服务模式**（`04da:2370`），不是 SD 卡更新；SD 更新是开机后**单按** PLAYBACK。NOVA 官网把这两条并列写得很清楚。这条口径若写进我们的文档，会误导后来人。
2. **GX9 上"自定义界面"仍然是零**。NOVA 官方 FAQ 白纸黑字只支持 GX80/GX85/GX7 II 的固件 1.2/1.3；Magic Lumix 到 12-08 仍停在 "GX9 to follow"，EOSHD 第 19 页（今日）**0 次提到 GX9**；`mirrorlessworld` 的 233 机型索引里没有 GX9 自定义 UI 条目。
3. **但"Lumix 上做 RAM-only 改造"已经不是我们独有**：G9 有一个**浏览器 WebUSB、100% 只写 RAM、关机即还原**的解锁器，而且它**自带 OSD 网格绘制 + 站内自定义菜单（Magic Menu）**。这既是"关/接管 OSD 叠层可行"的最强公开证据，也说明我们的护城河只剩"GX9 + 固件钩子 + SD 载荷"这一段。
4. **变砖/救回：GX9 专属的公开经验是 0**。能迁移的只有三条：NOVA 的"上次没启动成功则下次跳过"、RAM-only 方案的"拔电池即还原"、以及官方离线 SD 更新法本身很安全。**"黑屏 + USB 不枚举"这个具体状态，全网没有对应解法。**

---

## §1 主表（按对我们的价值排序）

| # | 来源 | 日期 | 摘要 | 与我们任务的关系 | URL |
|---|---|---|---|---|---|
| 1 | **NOVA 官网 Install 页** | 站点现行（本地抓取 12-08） | 临时服务模式＝关机、模式盘 **P**、按住 **PLAYBACK + AF/AE LOCK + RIGHT** 再开机，USB 才暴露 `04da:2370`；或做一次性 **region unlock** 让该接口常规开机常驻。装 NOVA 需**两次官方固件更新**（由安装器从松下固件现做更新文件）+ SD 卡放下述文件 | **直接纠正我方口径**：三键≠SD更新。region unlock 让接口常驻是降摩擦手段 | <https://frxncyyy.github.io/nova/install.html> |
| 2 | **NOVA 官网 FAQ** | 同上 | ①支持机型：**仅 GX80/GX85/GX7 II，固件 1.2 或 1.3**；②"NOVA 自身只在相机工作内存运行，关机即消失，唯一风险时刻是那次固件准备"；③**崩溃安全**：某次带 NOVA 启动未完成，下次启动自动跳过 NOVA，相机正常可用 | **GX9 空白的硬证据**；②③是变砖防护与对外话术的直接模板 | <https://frxncyyy.github.io/nova/faq.html> |
| 3 | **G9 Unlocker v2.7（浏览器 WebUSB 工具站）** | 站点现行 | "**100% volatile RAM-only** · Zero SD card needed · Zero camera menus · **Power off to restore stock**"；P 档 + 驱动盘 Single，按住 **Playback + AF/AE LOCK** 开机；上传 RAM 约 12s。含 **On-Camera OSD & Magic Menu**：`Frame Guide Off`/2.39:1/2.00:1/1.85:1/9:16/4:5/1:1/三分线/十字线、Guide Color、**Auto-hide guides in Menus & Playback**、**2-Page Magic Menu（实时取景按 WB 唤出）** | **最有价值的外部实现**：同一套"服务模式 + 只写 RAM + 关机还原"被我方验证可行；且证明**能在实时取景上自绘叠加层并挂自定义菜单**。但它是 G9，且是"加/改自己的 guide"，**不是关厂商的 AF 框/箭头** | <https://anthtogs.github.io/lumix-g9-ram-unlocker/> |
| 4 | **松下官方 GX9 下载页** | 站点现行 | 固件史只有 **1.1（2018-04-23）/1.2（10-23）/1.3（12-20）/1.4（2019-07-09）/1.5（2020-07-21）**；下载名 `GX9__V15.zip`（**双下划线**），解出 `GX9__V15.bin`，**100,196,752 bytes** | **"1.51"全网无记录**（见 §4-4）；文件名/大小是 SD 载荷伪装与 updater 校验的对齐点 | <https://av.jpn.support.panasonic.com/support/global/cs/dsc/download/fts/dl/gx9.html> |
| 5 | **EOSHD「Magic Lumix」主帖** | 建帖 11-09，**最后回复 6 小时前** | 19 页 / **364 回复**（12-06 时 17 页 / 325 回复）；帖内作者拒用 Magic Lantern 代码，原话"**their open source license forces you to open source your code too, and I don't want to**"。**第 19 页全文 0 次出现 GX9**，讨论全在 S9 的 RAW app | **GX9 仍为 `[传]`**；平台期已从"要做 GX9"转为"做 S9 的 RAW 生态"，GX9 排期实质降温 | <https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/page/19/> |
| 6 | **slashCAM 论坛（德语）** | **2026-12-07 14:00** | 用户 Totao："**Es gibt einen RAM-Hack, der beim Ausschalten wieder weg ist. Etwas nerviger dafür aber weniger Risiko.**"（有个 RAM-Hack，关机就没了，麻烦一点但风险更小），随后列 G9 可解锁项 | **第三方旁证**：我们的取舍（RAM-only 换低风险）在德语圈是共识级说法，可用于对外解释风险 | <https://www.slashcam.de/forum/viewtopic.php?t=165117> |
| 7 | **foto.ru 论坛（俄语）m43 mod 长帖** | **2026-12-07 22:27** | 第 1558 页（全帖 31,143 条）。用户 Александр Евгеньевич："又出了非官方固件……这次是松下 **GH-7**，含与奥林巴斯/OM 镜头的双防抖、扩展视频模式等。**Работает с карты памяти без перепрошивки камеры**（从存储卡运行，不重刷相机）" | 俄语圈在跟，且同样走"卡上载荷、不刷机"；**本页无 GX9** | <https://foto.ru/forums/topics/novosti-i-perspektivy-razvitiya-sistemy-m43-mod/page/1558> |
| 8 | **DPReview：GX9 对焦框能否关掉** | 2017 起帖，GX9 用户跟帖 | GX9 用户："I also like Panasonic to add this feature, either **remove the focus box completely** for manual lenses or make the marks more translucent. **For now I made the focus box big enough so each corner lands on the Third line intersections, that way I can disable the Guide Lines.**" | **最接近"关 OSD"的社区讨论，结论是没有方法、只能绕**。反证我方问题的真实性 | <https://www.dpreview.com/forums/post/63317683> |
| 9 | **CHDK 论坛：Display (bitmap overlay)** | 长期帖 | Canon 侧 OSD 叠层结构："Overlaid items (here, **the AF frame**) are in **the second buffer**, with no other content"；源叠加缓冲为 **RGBA 32bpp、尺寸固定** | 虽为 Canon，但给了"**AF 框在独立第二缓冲**"的结构参照，支持我方 OSD 平面模型「推断」 | <https://chdk.setepontos.com/d/12788-display-bitmap-overlay/103> |
| 10 | **43rumors：GH7 解锁报道** | 2026 年内 | "designed to run **entirely in the camera's temporary memory (DRAM)**, without overwriting the firmware… writes **nothing to flash, EEPROM, or NVRAM**. **Removing the battery clears the changes**" | 主流媒体报道口径，可直接引用作"RAM-only 不改 flash"的佐证 | <https://www.43rumors.com/panasonic-gh7-power-unlocked-through-hacking-om-sync-is-olympus-sigma-af-unlocks-5-1k-32-5-4k-169-up-to-60p/> |
| 11 | **mirrorlessworld Hacks 索引** | "**396 projects / 233 cameras, checked 5 Dec 2026**" | 当前最全的相机 hack 索引；Micro Four Thirds 分类下 Panasonic 只有两条：`flickering-star` 的 GM1/GM5/GX9 研究仓（11-12 收录）、Magic Lumix。**无 GX9 自定义 UI 条目** | 阴性结论的**可复查**依据；也建议列为长期监控源 | <https://mirrorlessworld.com/hacks.php?sys=mft> |
| 12 | **DPReview：坏机是否靠固件更新变砖** | 长期帖 | "Panasonic… use **off line method which is very very safe**"（离线 SD 更新法，很安全）；指松下的更新不依赖 PC 端刷写 | 说明官方路径本身低风险，风险集中在我们**改过的包**上 | <https://www.dpreview.com/forums/thread/4596840> |
| 13 | **DPReview：GX9 摔后不开机** | 3 个月前 | 建议"进技师用的 **special service mode**"，但**未给出具体按键**；其余建议是拆镜头、机身盖、送修 | GX9 的"不开机"公开讨论只到"送修/进服务模式"，**无自助救回流程** | <https://www.dpreview.com/forums/post/67313372> |
| 14 | **知乎：松下 G/GX/GH 刷机破解中文菜单指南** | 页面未标日期（正文自述针对 2008–2013 固件） | 明确适用 **2008–2013 旧固件**，机型仅 **G1/G2/G3/GH1/GH2/GX1/GF1/GF2/GF3/TZ10**；工具为 PTool | **重要阴性**：PTool 路线**不覆盖 GX9**（Venus 新架构）。别再往这条线投入 | <https://zhuanlan.zhihu.com/p/579977035> |
| 15 | **百度贴吧：GX9 1.3 固件帖** | 2019 | 实操口径："要空的内存卡 把固件放进去 然后电池要满 **开机 按回放** 就有提示了" | 与官方"单按 PLAYBACK"一致，**反证三键说法**；中文圈只有这种级别的讨论 | <https://tieba.baidu.com/p/6187317550> |
| 16 | **smzdm：AI 破解综述两篇** | 2026-10 之后 | 提到"11 月小红书那条 **M43 破解项目汇总**，187 个赞、37 条评论，问得最多的就仨字：**哪里下**"；主体讲尼康/索尼/奥巴 | 中文圈**有热度、无 GX9 技术内容**；小红书那条汇总帖是唯一值得追的中文线索 | <https://post.smzdm.com/p/ak8omm79/> / <https://post.smzdm.com/p/a3mroep5/> |
| 17 | **gamestar（德语）** | 2026 年内 | 转述松下官方回应：AI 破解"**wahrscheinlich schwer aufzuhalten**"（大概很难阻止） | 厂商态度，可用于判断"官方会不会封堵服务模式" | <https://www.gamestar.de/artikel/nach-mathe-und-cybersicherheit-ki-kamera,3464133.html> |
| 18 | **fuji-x-forum（德语）NOVA 讨论** | 近期 | 用户理解："固件没被替换，NOVA 从 SD 卡运行，**没有这张卡相机就是原样**" | 用户心智模型与我们文档一致，可直接借用表述 | <https://www.fuji-x-forum.de/topic/62418-nova-third-party-firmware-upgrade-oder-so/> |

---

## §2 能直接用的结论（已交叉核实，可进文档/代码/话术）

### 2.1 「三键」是 USB 服务模式，不是 SD 更新 —— 必须改口径
- 官方 SD 更新：**开机后单按 PLAYBACK**（贴吧实操 + DPReview 均如此）。
- USB 服务模式：**关机 → 模式盘 P → 按住 PLAYBACK + AF/AE LOCK + 右方向键 → 开机**，此时 USB 出现 `04da:2370`。
- 出处：NOVA 官网 Install 页与 FAQ 页（两页都写，互相独立）。同款组合在 G9 Unlocker 上是"**Playback + AF/AE LOCK**"（少一个右键，且是 P 档 + 驱动盘 Single）。
- 「推断」少一个右键的差异，可能是 G9 与 GX80/GX9 服务模式的机型差异，也可能是站点表述省略——**需真机复核，别照抄**。

### 2.2 NOVA 的架构与我们完全同构 —— 我们的路线不是孤例，但也因此不新
NOVA 官方描述拆开是三段，逐段对上我们的设计：

| NOVA | 我们 |
|---|---|
| 安装器从松下固件**现做更新文件**，走官方 SD 更新装进去（**两次**） | 改包 + 一次 SD 更新写入钩子 |
| 之后 payload 从 **SD 卡顶层**加载（`GX80LDR.BIN` / `NOVA12.BIN` / `NOVA13.BIN` / `LUTS\` / `NOVA.CFG`） | SD 卡载荷 |
| "NOVA 自身只在工作内存运行，关机即消失" | 运行时只写 RAM |

**含义**：我们的"flash 钩子 + SD 载荷 + RAM 常驻"是这条赛道的**标准架构**，不是独创。真正没人做的是**把它落到 GX9 上**。

### 2.3 可直接照搬的两个工程细节
1. **崩溃安全跳过**（NOVA FAQ 原话）：某次启动未完成 → 下次启动**自动跳过 loader**，相机按原厂正常启动。这正是我们"黑屏救回"最该先做的东西——比任何救砖工具都便宜。
2. **文件名校验是硬门**：NOVA FAQ 专门列了"是不是 `GX80LDR.BIN` 而不是 `GX80LDR.BIN.bin`"。GX9 侧同理，**`GX9__V15.bin` 是双下划线**（官方页原文），而 DPReview 网友写成单下划线 `GX9_V15.bin`——社区普遍写错，相机不会容错。

### 2.4 OSD 叠层：能做"加"，没人做"关"
- G9 Unlocker 证明：在实时取景上**自绘** guide/网格/十字线、改颜色、进菜单/回放自动隐藏、并挂一个自绘的 2 页菜单——**全部可行，且走 RAM**。
- 但它提供的是 `Frame Guide Off` 这类**自己那层的开关**，**不是**关掉厂商的 AF 框与四方向箭头。
- GX9 用户侧的公开诉求停在"希望松下加这个功能 / 让框更透明"，社区给的办法是**把 AF 框放大到四角压在三分线交点上，从而关掉引导线**——纯绕路。
- **结论：关厂商 OSD 叠层，全网无公开方法**（详见 §4-2）。

### 2.5 变砖风险的外部标定
- RAM-only 方案在三个独立来源里被描述为"**拔电池/关机即还原**"（43rumors 的 GH7、G9 Unlocker 站点、slashCAM 12-07 帖）。这与我们"运行时只写 RAM"的设计目标一致，可以作为对外风险说明的第三方依据。
- 官方离线 SD 更新法被 DPReview 评为"very very safe"（原文如此）。**风险不在官方路径，在我们改过的包。**

---

## §3 只是线索（有信号，但不足以据此行动）

| 线索 | 为什么只是线索 | 出处 |
|---|---|---|
| **Magic Lumix 要出"Mac/Windows 改机 App"，明确不走固件更新** | 仅见于 EOSHD 排行榜页的**检索片段**，我未能在正文页核到原句；且与"免费发布 / 考虑开源 / 闭源付费"三种表态并存，方向未定 | <https://www.eoshd.com/comments/leaderboard?in=forums-pid&time=week> |
| **Magic Lumix 目标固件已推到 S9 的 2.1** | 索引站已按"reaches firmware 2.1"收录；说明项目在动，但**动的方向与 GX9 无关** | <https://mirrorlessworld.com/hacks.php?sys=l-mount%2Cnikon-z%2Cleica-m%2Cmft%2Ccanon-rf> |
| **`iampaulc/lumix-upd-toolkit` 声称可 decrypt/unpack/repack/re-sign** | 标称支持的是 **DMC-TZ6 / FZ45 / FZ40 等 MN103S 老机**，非 GX9 的 Venus/ARM。**别假设能直接用** | <https://github.com/iampaulc/lumix-upd-toolkit>（经 talkback.sh / libhunt 索引发现） |
| **UPD 容器含 ECDSA P-256 签名（r‖s, 64B @ +0x220）、+0x2A0 冗余第二记录、@0x2DC 分区表 92B×58** | 来自 S5M2X 全画幅研究，**同族容器但不同机型**；可作字段布局参照，不可直接套 GX9 | <https://github.com/ShaoCI-Hz/lumix-fullframe-reverse> |
| **"S5 上五轮 AES 密钥明文在 program 里；MC8xxx 上密钥不在固件里，所以全部卡在 cannot decrypt"** | 这是**最有价值的一条架构判断**：老平台密钥在固件内 → GX9 能被解出 key 是符合规律的；也预示后续新机型更难 | <https://github.com/doubleloves/lumix-s5m2x-research> |
| **小红书 11 月「M43 破解项目汇总」帖（187 赞 / 37 评）** | 中文圈唯一像"汇总"的东西，但**正文抓不到**（登录墙）；只能确认存在与热度 | 经 <https://post.smzdm.com/p/ak8omm79/> 转述 |
| **5ch デジカメ板有相机 hack 长帖** | 抓到的是 2018 年 GH2 固件帖（<https://itest.5ch.io/mevius/test/read.cgi/dcamera/1526532507/>），**未见 GX7MK3/GX9 专属技术帖** | 同上 |
| **Personal View（personal-view.com）** | 历史上是松下破解主站（GH1/GH2/PTool 时代），但本轮检索只捞到旧帖与"内容晦涩"的吐槽，**无 2026 年活动迹象** | <http://dev.dvinfo.net/conf/index.php?threads/where-best-to-read-about-the-hacks.507385/> |

---

## §4 全网都没找到公开答案的问题（决定我们是"开荒"还是"重复劳动"）

> 这一节是本报告最重要的产出。每条都给了检索覆盖面，便于复查。

### 4.1 GX9 上的自定义界面 / 菜单 —— **0**
- NOVA 官方 FAQ 明确排除 GX9（只 GX80/GX85/GX7 II，fw 1.2/1.3）。
- Magic Lumix 只有 11-09 一句 "GM5 and GX9 to follow"；**12-08 的第 19 页 0 次提到 GX9**。
- `mirrorlessworld` 233 机型 / 396 项目索引（12-05 核对）**无 GX9 自定义 UI 条目**。
- 中文/日文/俄文/德文论坛均无。
- **判定：开荒。** 但护城河比 12-06 时窄——"在 Lumix 上自绘菜单"已被 G9 Unlocker 公开做到。

### 4.2 关掉相机 OSD 叠层（对焦框网格、四方向箭头）—— **0**
- 唯一相关社区讨论是"求松下加这个功能"+"放大 AF 框绕过引导线"（DPReview）。
- G9 Unlocker 只控制**自己画的** guide 层，未涉及厂商 AF 框。
- CHDK（Canon）有 OSD 双缓冲结构知识，但**无 Panasonic 对应物**。
- **判定：开荒。** 这条比 4.1 更硬——连"别人做到过"的间接证据都没有。

### 4.3 UPD 包重建 / 签名的**完整**流程 —— **半开荒**
- 有：老机型（MN103S）工具链、全画幅容器字段布局、ECDSA P-256 位置。
- 没有：**针对 GX9 / 1.5 的端到端、可验证、公开的重建+重签流程**。GX9 的 key 只出现在 `flickering-star` 一个仓里，且该仓明确"unmaintained、不含二进制、不含改好的 UPD"。
- 补充证据（反面）：`mirrorlessworld` 转述该仓时写"**no complete physical NOR backup or modified-firmware installation has been demonstrated**"——与"owner 装过 policy-one 候选包"不矛盾，但说明**没有一次完整的改包上机闭环被公开演示**。
- **判定：我们若打通闭环，是全网第一次。**

### 4.4 GX9 固件「1.51」—— **全网 0 条记录**
- 官方页固件史止于 **Ver.1.5（2020-07-21）**，无 1.51。
- 中日英德俄检索"GX9 1.51 / GX9 firmware 1.51"均无对应发布记录。
- **推断**：我们手里的"1.51"很可能来自**本地 dump 的版本串**（构建号/区域后缀），而非官方发布号。**对外文档必须写清是哪一个**，否则复现者按官方 1.5 下载会对不上 hash。
- **行动建议**：在 `CURRENT.md` 里把"1.51"标注为"内部 dump 版本串，官方无此版本"，并附官方固件史 URL。

### 4.5 GX9 黑屏 + USB 不枚举 的救回经验 —— **0**
- DPReview 的 GX9 不开机帖只到"进技师 service mode"（**未给按键**）或"送修"。
- 变砖讨论（DPReview 4596840）是品牌级泛论，非 GX9 案例。
- **没有任何人公开描述过 GX9 的 USB 不枚举状态及其恢复。**
- 能借的只有设计层：NOVA 的"下次启动跳过 loader"、RAM-only 的"拔电池还原"。
- **判定：这是当前最孤立的战场。** 建议优先做"启动失败自动跳过"的保险丝，而不是继续找现成救砖法。

---

## §5 与 12-06 侦察件的差异（增量清单）

| 项 | 12-06 记录 | 12-08 现状 |
|---|---|---|
| Magic Lumix 帖规模 | 17 页 / 325 回复 | **19 页 / 364 回复**，最后回复 6 小时前 |
| Magic Lumix 的 GX9 | "GM5 and GX9 to follow" | **无进展**；第 19 页 0 次提及 GX9；话题转向 S9 RAW app |
| Magic Lumix 许可 | "闭源收费（Patreon），无公开包" | **表态反复**（免费发布 / 或开源 / 闭源付费），但**正文已证实作者拒绝开源**；仍无公开包 |
| 我们掌握的"三键" | 记为"三键进入 SD 更新" | **纠正**：三键 = USB 服务模式；SD 更新是单按 PLAYBACK |
| GX9 固件版本 | 我们写 1.51 | **官方无 1.51**，止于 1.5；需重新标注 |
| OSD 叠层外部证据 | "直接改 osdover / OSD 帧缓冲并上屏的公开案例：0" | **收紧但需修订**：G9 Unlocker 公开做到了"自绘 guide 层 + 自定义菜单"，但仍**不是**关厂商 OSD。原表述可保留，建议加注 G9 这条 |
| 变砖救回 | 未单列 | **新增 §4.5**：GX9 专属公开经验为 0；给出两条可迁移设计 |

---

## §6 抓不到的东西（访问受限，仅给标题与出处）

| 目标 | 状态 | 拦截方式 | 出处 |
|---|---|---|---|
| DPReview 全部主题页 | ✗ | Cloudflare "Just a moment…"（curl 与 web_fetch 均 403） | 仅能用检索片段，如 <https://www.dpreview.com/forums/threads/gx9-firmware-update-help.4833275/> |
| 知乎正文 | ✗ | 反爬跳转页（抓到 650B 空壳） | <https://zhuanlan.zhihu.com/p/579977035> |
| 百度贴吧正文 | ✗ | "百度安全验证"（2.4KB） | <https://tieba.baidu.com/p/6187317550> |
| LINUX DO 正文 | ✗ | Cloudflare | <https://linux.do/t/topic/3002429> |
| 小红书 | ✗ | 未直接检索到可访问帖；仅经 smzdm 二手转述 | — |
| 色影无忌 / 蜂鸟 / CHH 的 GX9 破解讨论 | ✗ | **不是被拦，是确实没有**：三家只出评测与 2018–2019 固件新闻 | 例：<https://qicai.fengniao.com/535/5352376.html>、<https://info.xitek.com/allpage/news/201809/26-326284.html> |
| 5ch GX7MK3 专属帖 | ✗ | 未找到；只捞到 2018 GH2 帖 | <https://itest.5ch.io/mevius/test/read.cgi/dcamera/1526532507/> |
| X/Twitter | ✗ | 无可用检索入口；本轮未获得任何 X 原帖 URL | — |

> 「推断」X/Twitter 上可能有零散的实操片段，但因无登录、无 API，本轮无法取证。**若要做，建议单独开一轮带浏览器会话的检索，而不是继续用 web_search 撞。**

---

## §7 一条需要 lead 立刻裁决的口径冲突

**任务背景里说 NOVA 是 `niuiic/nova`，但 NOVA 官网的每一页页脚都指向 `frxncyyy/nova`。**

- 官网 **Install / FAQ / Update 三页页脚一致**（逐页抓取核实）：`https://github.com/frxncyyy/nova`，许可 "MIT + Commons Clause"，"Some features were studied from and ported after the Lumix G9 firmware: thanks to the `flwrgirl/lumix-g9-firmware` project"；首页经检索片段亦同。**我未逐字抓取首页正文**，此处标注以免过度断言。
- 出处：<https://frxncyyy.github.io/nova/faq.html>、<https://frxncyyy.github.io/nova/install.html>

**两种可能**：「推断」① `niuiic/nova` 是 fork/镜像，② 背景里的仓名记错了。**若我们在照 `niuiic/nova` 的架构做移植，而官方实为 `frxncyyy/nova`，存在照抄旧分叉的风险。** 建议由 `scout-github` 那一路用仓库 API 核对两者关系（我看到 `out/webfetch/` 已有 `s_user_niuiic.json`，说明那边已在查）。

---

## §8 建议的下一步（供 lead 取舍，非待办）

1. **改口径**（10 分钟成本，防误导）：三键 = USB 服务模式；1.51 = 内部版本串。
2. **做保险丝**：照 NOVA 的"启动未完成则下次跳过"给我们的钩子加一个标志位。这比继续找救砖法收益高得多——因为 §4.5 证明救砖法不存在。
3. **抄 G9 Unlocker 的分发形态**：浏览器 WebUSB + Zadig/WinUSB，免装驱动、跨平台。它已证明这条路在 Lumix 上可用。
4. **OSD 方向不要等外部答案**：§4.2 是真空。要么自己啃 `osdover`，要么学 G9 那套"叠自己一层"绕开。
5. **长期监控源**（比反复搜索省力）：`mirrorlessworld/hacks.php`（有 233 机型结构化索引）、EOSHD 90652 帖、slashCAM 165117 帖、foto.ru m43 mod 帖。

---

## 附：本报告引用的抓取物

- `out/webfetch/frxncyyy.github.io_nova_install.html.html`
- `out/webfetch/frxncyyy.github.io_nova_faq.html.html`
- `out/webfetch/anthtogs.github.io_lumix-g9-ram-unlocker_.html`
- `out/webfetch/av.jpn.support.panasonic.com_support_global_cs_dsc_download_fts_dl_gx9.html.html`
- `out/webfetch/web_www.eoshd.com_comments_topic_90652-...-.html` → `out/webfetch/txt/eoshd_p19.txt`
- `out/webfetch/web_www.slashcam.de_forum_viewtopic.php_t_165117.html` → `out/webfetch/txt/slashcam.txt`
- `out/webfetch/web_foto.ru_forums_topics_..._page_1558.html` → `out/webfetch/txt/foto_ru.txt`
- 被拦而留空壳的：`out/webfetch/web_zhuanlan.zhihu.com_p_579977035.html`、`web_tieba.baidu.com_p_6187317550.html`、`web_www.dpreview.com_forums_threads_gx9-firmware-update-help.4833275_.html`、`web_linux.do_t_topic_3002429.html`

> 未修改任何既有文件；`reports/` 下只新增本文件。
