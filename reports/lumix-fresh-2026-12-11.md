# Lumix 生态晨扫 · 2026-12-11（GX9 / NOVA / 第三家）

> **采集窗口**：2026-12-11 00:00Z – 13:05Z（本报告截止；北京时间 08:00–21:05）
> **方法**：`api.github.com` 未认证（core 60/h 用 35、search 10/min）+ `raw.githubusercontent.com` 直读原始文件 + `web_search` / `web_fetch`。所有计数与时间戳均取自本轮 API/页面字节，未用上一轮报告的数字顶替。
> **证据分级**：**A** = 本轮直接读到的 API/文件字节；**B** = 多源互证；**C** = 单方声称（含作者自述）。
> **纪律**：只新建本文件；未改代码 / `_todo.json` / `CURRENT.md` / 卡包。不重复 `web-sweep3-2026-12-09.md`、`fuchaz-latest-2026-12-09.md`、`muyky-audit-2026-12-09.md` 已写过的事实（已知项只在时间线里作背景，不重新论证）。

---

## 0. 一页纸

1. **有第三家，今天正式成形**：`Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA`（建库 12-10 18:48:43Z，今天 11:13–11:19Z 收尾）。新账号（2026-12-07 注册）、Python、CC0、1.4 MB，把 **NOVA 的完整 3D 胶片架 UI** 移植到 GX9，并**同时为我们和 FuchaZ 的两个 loader base 出二进制**（`0x00A13000` / `0x04758000`）。**作者明说：只做过 Unicorn 仿真验证，没上过真机。**
2. **novax9 今天有动静，但没有新固件**：14 条 commit 全是文档/站点（07:54Z–12:56Z），实质动作是把 **saved-JPEG（拍照不带 LUT）的逆向路径公开**成 help-wanted；新开 #4/#5 两个求助 issue。**star 18、fork 2、开放 issue 5；源码仍未开放**（仓库树里只有 HTML/文档/图片，没有 `.c/.S`）。
3. **今天最该记住的一条"人事"**：**Muyky 在 12:33:32Z 把"自称已实机验证"的完整修复方案直接贴在 novax9 #4**（`0x0403F31E` 单点、`flags=0x07`、`sec+0xb70` 签名、SMP cache 序列、AF 半按闪烁修法，并给出自己 `poc/gx9_tramp.S`）。**我们这半区的实机知识，今天流进了闭源对手的 issue。**（该方案我方尚未独立复现，按 B/C 级对待）
4. **我们仓库：0 fork、6 star、0 watcher、1 个开放 issue**（Muyky 12-09 那条，今天 0 新评论）。**没人 fork 我们，今天也没有新的入站 issue。**
5. **上游 `frxncyyy/nova` 今天 0 commit**（最后一次 commit 仍是 11-24，push 停在 12-02）；今天只有 2 个新 issue（#24 GX85 FN1、#25 GX7 Mark I 自定义固件）。**上游没有任何"要支持 GX9"的代码动作。**
6. **中文/日文社区今天未获取到任何 GX9 改造新帖**（知乎/B站/5ch/価格.com 检索均无当日内容，详见 §8）。
7. 一个侦察盲点：GitHub `gx9` 关键词搜索前 20 **没有** Mujito 那个仓库（索引/排序问题），是靠 `nova lumix` 组合词才挖到的。**以后固定跑组合词 + `pushed:>=`**。

---

## 1. 第三家：有，但要分清是哪一种

**结论：今天确实有第三家进场，但它是"下游整合者"，不是新的竞争源头。**

| 层次 | 是谁 | 证据 | 对我们意味着什么 |
|---|---|---|---|
| **固件项目层（真·第三家）** | `Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA` | 新号 12-07 注册；12-10 18:48Z 建库；15 个 commit；今天 11:13–11:19Z 连改 5 次 README；1★/0 fork | 技术路线上**同时吃三家**：novax9 的安装路径、我方 + FuchaZ 的 loader ABI、上游 NOVA 的 UI。它消费我们的成果，不与我们抢"谁先上机" |
| **测试者层（第三方验证者，不是新项目）** | `zctorbuildsthing`、`JimiZhou`、`hxhc`、`jsunny1998` | 在 novax9 #1/#2/#3 里做独立反汇编与真机像素级复测；`zctorbuildsthing` 独立推出"卡运行时没 hook、帧路由在固件侧" | 与 Muyky 结论互证；这类人是生态里的"审计员"，可争取，不可得罪 |
| **商业层** | EOSHD 的 **Magic Lumix**（Andrew Reid） | [EOSHD 主题帖](https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/)：已 hack **S9 + GX80**；帖内作者称下一步是 G9 II / GX80；另有一条评论提到将来会加 GX80/85 与 **GX9**（时间未确认） | 今天对 GX9 无交集；它走"App + 相机内菜单"，不是固件刷写，是另一种形态 |

**判断口径**：
- 如果"第三家"指**另一支独立做 GX9 固件的人**——**是**，Mujito123。
- 如果指**能和我们抢首发/抢用户的项目**——**不是**。Mujito 没上机、1★、0 fork、0 开放 issue；它是"把两边成果拼起来再发一遍"的形态。
- 如果指**商业势力**——Magic Lumix 存在，但**今天不碰 GX9**。

**Mujito 与我们的具体耦合（这条比"第三家"本身更重要）**：

- `gx9_hal.h` 顶部注释直接写：`angelevil-code/gx9-nova-menu (port/gx9/sdk/gx9.h, port/gx9/novahold/sites.h)`（[源文件](https://github.com/Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA/blob/main/NAJMAH-GX9/src/gx9_hal.h)）；
- 使用与我方相同的 `FB_A=0x09DB0800` / `FB_B=0x09A2C800`；
- 明确为 **`0x00A13000`（我们的 loader base）** 出 `GX9LDR_0x00A13000.BIN`，为 FuchaZ 的 `0x04758000` 另出一份（[README](https://github.com/Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA/blob/main/README.md)）；
- 仓库里还带 `REDDIT_POST.md` 草稿、8 张截图（其中 3 张文件名是 `emu_*` = 仿真器画面）、`REDTEAM_AUDIT_REPORT.txt`。

**风险不是"它抄我们"，是"它挂我们的 loader base 分发未上机二进制"**——用户若把它当 `gx9-nova-menu` 的官方载荷装上，出事会记在我们头上。

---

## 2. 时间线（UTC）

> 只列今天与生态相关的动作；我方已知项（FuchaZ LUT 优化、我们 navv17/18/19、首次真机写值）标注"已知"不展开。

| UTC | 来源 | 事件 | 与我们关系 |
|---|---|---|---|
| 00:15:47 | [JoshuaStorm/gm-storm1](https://github.com/JoshuaStorm/gm-storm1) | 新仓库：GM1 的 Rust `no_std` LUT/胶片颗粒/UI 固件（15.6 MB，2★） | 其它机型（GM1），非 GX9 |
| 01:29:15 | [lmsccc/gx9-firmware-lab](https://github.com/lmsccc/gx9-firmware-lab) | `lmsccc` fork 了 FuchaZ 仓库（此人也是 novax9 的 2 个 fork 之一） | 围观者，0 自有 commit |
| 02:53:19 | [frxncyyy/nova#24](https://github.com/frxncyyy/nova/issues/24) | 新 issue：GX85 FN1 键总回到滤镜菜单 | 上游，GX85 侧，非 GX9 |
| 03:29:18 | [wlxz-v/lumix-s9-photo-mod](https://github.com/wlxz-v/lumix-s9-photo-mod) | S9（FW 0210）隐藏拍照能力研究推送（12-10 建库） | 其它机型，中文作者 |
| 06:48:42 | [frxncyyy/nova#25](https://github.com/frxncyyy/nova/issues/25) | 新 issue：GX7 Mark I 自定义固件 + Post Focus | 上游，邻机（GX7 一代） |
| 07:54:38 | [novax9 commit 35e1912](https://github.com/hoangphi01/novax9/commit/35e191213) | 承认部分机器回放偏色（in progress） | 对方，缺陷面扩大 |
| 08:28:33 | [open-camera-firmware commit b0a8913](https://github.com/iampaulc/open-camera-firmware/commit/b0a891350) | 加入 MC361（DMC-G80/G81/**G85**）`encMode=3` key（PR #5） | **GX85 同代钥匙公开**，可借鉴 |
| 08:36:45 | [novax9 commit 845bcd0](https://github.com/hoangphi01/novax9/commit/845bcd0af) | 公开 colour/capture-path 逆向地图（help wanted） | 对方，实质开放 |
| 08:38:12 | [novax9#4](https://github.com/hoangphi01/novax9/issues/4) | 开 help-wanted：把 LUT 接进 JPEG 编码，附地址 | 对方，卡点公开 |
| 09:05:01 | [novax9#5](https://github.com/hoangphi01/novax9/issues/5) | 开 help-wanted：AF 半按实时取景拉伸/闪烁 | 对方，等 AF 镜头测试者 |
| 09:59:13 | [我方 commit e088809](https://github.com/angelevil-code/gx9-nova-menu/commit/e08880942) | 首次真机写值验证（Color Space sRGB↔AdobeRGB） | 我方，已知 |
| 10:40:58 | [FuchaZ](https://github.com/FuchaZ/gx9-firmware-lab) | push（LUT 优化，HEAD 更新） | 已知，不重复 |
| 11:13:52–11:19:43 | [Mujito commit 843544b…ad4e732](https://github.com/Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA/commits/main) | README 5 连改后收尾；仓库最后 push 11:19:43Z | **第三家成形** |
| 11:30:24 | [novax9 commit d637cfb](https://github.com/hoangphi01/novax9/commit/d637cfb78) | 更正：workaround 是普通关机再开（warm boot），不是冷启动 | 对方 |
| 12:33:32 | [novax9#4 评论](https://github.com/hoangphi01/novax9/issues/4#issuecomment-7620567751) | **Muyky 贴出自称真机验证的 saved-JPEG 完整修法**（地址/flag/签名/cache/播放态/AF 闪烁；我方未复现） | **半区知识外流，最高优先级** |
| 12:41:37 | [Muyky commit 113f381](https://github.com/Muyky/gx9-film-test/commit/113f3810b) | README 改中英双语（自报 GX9LDR v5.2） | 友军，纯文档 |
| 12:43:08 | [novax9 commit ff528e3](https://github.com/hoangphi01/novax9/commit/ff528e33b) | README 增加每日 "What's new" | 对方，信息更透明 |
| 12:44:43 | [FuchaZ#1 评论](https://github.com/FuchaZ/gx9-firmware-lab/issues/1#issuecomment-7620838894) | 我方指出其 `port/gx9_lut.h` 的 `GX9_PS_RECALC` 第二参数传 0 会写地址 0 | 我方，已知 |
| 12:51:53 | [我方 commit fbdfd63](https://github.com/angelevil-code/gx9-nova-menu/commit/fbdfd637b) | 状态板/README/能力矩阵更新 | 我方，已知 |
| 12:56:33 | [novax9 commit ee45e91](https://github.com/hoangphi01/novax9/commit/ee45e9149) | 对齐"分阶段披露"口径（RRC） | 对方，无技术增量 |
| （背景）12-10 18:48:43 | [Mujito 建库](https://api.github.com/repos/Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA) | 仓库创建；12-10 另有 10 个 commit | 第三家前置动作 |

**另有一条今日事故（对方半区，已知不展开）**：FuchaZ 把读卡 hook 提前到 `0x8407CF9A`（媒体任务第一轮），文件系统未就绪导致"插卡即崩、循环重启"，靠三键救回。原始记录：[INCIDENT-2026-12-11-hookmsg-boot-loop.md](https://github.com/FuchaZ/gx9-firmware-lab/blob/main/docs/rescue/INCIDENT-2026-12-11-hookmsg-boot-loop.md)。**该文档自身状态块矛盾**（开头写"已关闭/已救回"，下面又写"现行未解决"），引用时需回查 POSTMORTEM。

---

## 3. 三栏

### 3.1 可借鉴（具体抄什么）

| # | 事项 | 具体可抄 | 来源 |
|---|---|---|---|
| 1 | **saved-JPEG 单点 funnel 修法** | `0x0403F31E` 是全固件唯一 `bl 0x0403e990` 调用点（原 opcode `0xFB37F7FF`），Live View 与 Still JPEG 共用同一条 3D LUT MMIO 漏斗；入口 `r0=sec=image_struct+0x14e4`；**保留 `sec+0` 的 unit**，写 `sec+4=0x07`、`sec+6=0`、`sec+8=7`；8 个 sub-lattice 729×4 B 拷到 `sec+0xc`；写 `sec+0xb70` 8 B 变化签名（`0x0423c628` 对 `0x06359738[unit]` 比较，返回 1 触发 unit0/1 上传）；播放态用 `0x05ec0b4c`（`0x1001` 实时 / `0x3001` 回放）判别避免二次上色。**Muyky 自称已在真机验证，我方未复现（B/C）** | [novax9#4 Muyky 评论](https://github.com/hoangphi01/novax9/issues/4#issuecomment-7620567751)、落地实现 [poc/gx9_tramp.S](https://github.com/Muyky/gx9-film-test/blob/main/poc/gx9_tramp.S) |
| 2 | **SMP cache 同步序列** | GX9 是 4 核 A7 SMP，`0x043269a0` 只失效本核：`IRQ_LOCK(0x04326468)` + `DCCMVAC` + `ICIALLUIS` + `BPIALLIS` + `DSB` + `ISB` + `IRQ_RESTORE(0x041b1c30)` | 同上 |
| 3 | **"公开卡点"式社区运营** | novax9 把最难的 bug 拆成 #4/#5，附地址与"别 hook 哪个函数"，既吸到外部 RE 又不泄露 loader/密钥；再配 `contrib/<handle>/` 目录收 PR | [novax9#4](https://github.com/hoangphi01/novax9/issues/4)、[contrib/README](https://github.com/hoangphi01/novax9/blob/main/contrib/README.md) |
| 4 | **贡献者安全规则** | 三条可直接搬进我们的 CONTRIBUTING：每个补丁 preimage-guard、card-out=stock、永不 hook 热函数 | [SAFE_RULE.md](https://github.com/hoangphi01/novax9/blob/main/docs/SAFE_RULE.md) |
| 5 | **GX85/G85 同代钥匙** | MC361（G80/G81/G85）`encMode=3` key 今天进 `open-camera-firmware`，若我们要碰 G85 侧可省一轮 | [commit b0a8913](https://github.com/iampaulc/open-camera-firmware/commit/b0a891350) |
| 6 | **载荷自检三件套** | 空文件 `A:\GX9SAFE.TXT` kill switch；`GXLD` 头断言 `entry == BASE+8`；同一源码双 base 重定位构建（0x00A13000 / 0x04758000） | [Mujito README](https://github.com/Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA/blob/main/README.md) |
| 7 | **Panasonic v2 容器打包器** | GM1 项目的 `patcher/`：CRC32+SHA-256 校验 + `GM1__V11.bin` 打包 | [gm-storm1](https://github.com/JoshuaStorm/gm-storm1) |

### 3.2 需规避（具体躲什么）

| # | 事项 | 具体规避 | 依据 |
|---|---|---|---|
| 1 | **热函数 `0x041c7e80`** | **绝不 trampoline/wrap**；它每帧跑，包装会因时序导致回放图损坏、JPEG 带上陈旧 look。novax9 先踩过，Muyky 再确认 | [novax9#4](https://github.com/hoangphi01/novax9/issues/4#issuecomment-7620567751) |
| 2 | **`flags=0x05`** | 实机 `0x05` 会跳过亮度 Y 通道，必须 `0x07` 才是 Y+Cb+Cr。FuchaZ 12-09 的日志用过 `flags=0x05`，若复用需回查 | 同上 |
| 3 | **`Photo Style 0x0c` / slot table `0x05f7eb5c` / 写 `0x074f2544`** | 这条"官方风格"路线**不需要也不该走**，是 stale JPEG 与回放损坏的来源 | 同上 |
| 4 | **flash 里的开机早期 hook** | `0x8407CF9A`（媒体任务第一轮）执行时 FS 未就绪 ⇒ 插卡必崩、循环重启，且 RAM 层绕不过去，只能三键救回。**继续坚持卡载荷/RAM-only** | [FuchaZ 事故记录](https://github.com/FuchaZ/gx9-firmware-lab/blob/main/docs/rescue/INCIDENT-2026-12-11-hookmsg-boot-loop.md) |
| 5 | **给 Mujito 的二进制背书/合并** | 它给我们的 base 出了 `GX9LDR_0x00A13000.BIN`，但**从未上机**；1 天新号、README 5 连改、截图含 `emu_*`。不要 link、不要转、不要在 README 里承认兼容 | [Mujito 仓库](https://github.com/Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA)、[gx9_hal.h](https://github.com/Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA/blob/main/NAJMAH-GX9/src/gx9_hal.h) |
| 6 | **许可证污染** | Mujito 声明 **CC0-1.0**，但它编译的是 NOVA（**MIT + Commons Clause**，禁止售卖、须保留版权声明）。CC0 与上游冲突；我们若看它的代码，许可基线回到 NOVA | [NOVA LICENSE](https://github.com/frxncyyy/nova/blob/main/LICENSE)、[Mujito LICENSE](https://github.com/Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA/blob/main/LICENSE) |
| 7 | **推荐 novax9 给用户** | 源码未开、一次性 flash loader + EEPROM unlock 不可逆；已知 #1 半按闪烁、#2/#3 JPEG 不带 look；0.1.1 还出现"修 AF 反而关掉 LUT"的回归。**继续只作参考** | [issues](https://github.com/hoangphi01/novax9/issues)、[changelog](https://hoangphi01.github.io/novax9/changelog.html) |
| 8 | **对上游承诺 GX9** | `frxncyyy/nova` 今天 0 commit，#5/#10 两条 GX9 请求仍是 open；不要把"上游会支持"写进任何对外文档 | [nova#5](https://github.com/frxncyyy/nova/issues/5)、[nova#10](https://github.com/frxncyyy/nova/issues/10) |

### 3.3 无价值（今日不跟进）

| 事项 | 为什么无价值 |
|---|---|
| [249xa33106-bit/lumixora](https://github.com/249xa33106-bit/lumixora)（2★，97 MB JS，无描述） | 今天 09:57Z 有 push，但与相机固件无关，无法判断用途 |
| [higheye244-svg/LumixLauncher](https://github.com/higheye244-svg/LumixLauncher)、[gunqiu/lumix-auto](https://github.com/gunqiu/lumix-auto)、[wassim292uw/lumix-os](https://github.com/wassim292uw/lumix-os) | 名字撞车（启动器/汽车/Linux 发行版），不是相机项目 |
| **Magic Lumix 对 GX9** | 今日只覆盖 S9 + GX80；帖内下一步是 G9 II / GX80，GX9 仅见"将来会加"的评论（时间未确认）；[EOSHD 帖](https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/) |
| [価格.com GX7MK3→GX9 帖](https://bbs.kakaku.com/bbs/K0001032987/ClassCD=97/SortRule=2/ResView=all/Page=4/) | 只是 ExifTool 改 `Model` 字符串骗过 darktable，**不是固件改造**；无当日新帖 |
| 5ch 命中 | 全是汽车（GX9 车型）与车灯噪音，与相机无关 |

---

## 4. novax9 专项（今天的实际变化）

| 项 | 数值 / 状态 | 证据 |
|---|---|---|
| star / fork / 开放 issue | **18★ / 2 fork / 5 open** | [repo API](https://api.github.com/repos/hoangphi01/novax9) |
| 今天 commit | **14 条，全部 docs/site**（07:54Z–12:56Z），**无新固件** | [commits](https://github.com/hoangphi01/novax9/commits/main) |
| 最新 release | `v0.1.3-beta`（12-10 18:03:38Z，test build，资产 `GX9LDR.BIN` / `NOVALUTS.BIN` / `SHA256SUMS`）——**changelog 只写到 0.1.2，0.1.3 未入 changelog** | [releases](https://github.com/hoangphi01/novax9/releases) |
| 源码是否开放 | **否**。仓库 45 个条目全是 HTML/文档/图片；`docs/DEVELOPER.md` 明说 full loader/payload source 仍私有 | [仓库树](https://github.com/hoangphi01/novax9)、[DEVELOPER.md](https://github.com/hoangphi01/novax9/blob/main/docs/DEVELOPER.md) |
| 今天开放了什么 | saved-JPEG 的 capture-path 逆向地图（`0x040513bc`/`0x04051a42`/`0x041c7e80`/`0x0425392e`/`0x05ec0b4c` 等）+ #4/#5 求助 issue + `contrib/` | 同上 |
| 事故报告 | **repo 内没有"变砖"级报告**；3 条用户 issue 都是功能缺陷：#1 半按闪烁、#2 JPEG 不带 look、#3 换 look 无效；#4/#5 为维护者求助 | [issues](https://github.com/hoangphi01/novax9/issues) |
| fork 者 | `lmsccc`（12-10 08:18）、`WangSilvester`（12-10 07:29），均 0 commit | [forks](https://github.com/hoangphi01/novax9/forks) |

**关键判断**：novax9 今天**没有变强，但变透明**。它把最难的一环交给社区，而社区里真能解的人（Muyky）已经给了答案。**它公开路线说明它离"JPEG 带 look"只差一次实机验证**——这会让它在"真机可用"这个维度进一步领先。

---

## 5. 我们仓库 / 上游

### 5.1 `angelevil-code/gx9-nova-menu`

| 项 | 数值 | 证据 |
|---|---|---|
| star | **6** | repo API + 页面 JSON `"stargazerCount":6` 双重确认 |
| fork | **0**（forks API 返回空数组；页面 `forksCount:0`） | [forks API](https://api.github.com/repos/angelevil-code/gx9-nova-menu/forks) |
| watcher | **0** | repo `subscribers_count` |
| 开放 issue | **1**（#1，Muyky 12-09 提的 navv13 预览建议；今天 0 新评论） | [issue #1](https://github.com/angelevil-code/gx9-nova-menu/issues/1) |
| 今天 commit | 7 条（我方 navv17/18/19 + 首次真机写值 + 文档），最后 push 12:51:53Z | [commits](https://github.com/angelevil-code/gx9-nova-menu/commits/main) |
| 结论 | **没人 fork 我们；今天没有新的外部 star 证据（时间序列拿不到，见 §8）；没有新的入站 issue** | — |

### 5.2 上游 `frxncyyy/nova`

| 项 | 数值 | 证据 |
|---|---|---|
| star / fork / 开放 issue | **115★ / 22 fork / 25 open**（12-08 时 86★，三天 +29） | [repo API](https://api.github.com/repos/frxncyyy/nova) |
| 今天 commit | **0**（最后 commit `a9cc1b0e8` 2026-11-24；最后 push 12-02） | [commits](https://github.com/frxncyyy/nova/commits/main) |
| 今天 issue | #24（02:53:19Z，GX85 FN1）、#25（06:48:42Z，GX7 Mark I 自定义固件） | [#24](https://github.com/frxncyyy/nova/issues/24)、[#25](https://github.com/frxncyyy/nova/issues/25) |
| GX9 请求 | #5 "Any plan to support gx9?" 最后更新 **12-10**（今天无动静）；#10 "gx9 please" 同样停在 12-10 | [#5](https://github.com/frxncyyy/nova/issues/5)、[#10](https://github.com/frxncyyy/nova/issues/10) |

---

## 6. 其它机型（今天）

| 机型 | 今天动作 | 价值 |
|---|---|---|
| **GX85 / G85** | `open-camera-firmware` 加入 MC361 `encMode=3` key（08:28Z）；nova #24 新 issue | **中**：同代钥匙，若碰 G85 可省事 |
| **S9** | `wlxz-v/lumix-s9-photo-mod` 03:29Z 推送：结论是 HDR/HRS/多重曝光/RAW 显影"引擎在、菜单不在、派发被裁剪"，25 个 `rec_test` 入口只有 1 个真能跑 | 低（结论是负面的，但"证伪"本身省别人投入） |
| **GM1** | `JoshuaStorm/gm-storm1` 今天 00:15Z 建库、12:28Z 推送：Rust `no_std` LUT + 颗粒 + L10 风格 UI，自称 pre-hardware 验证完成 | 低（非 GX9），但打包器/仿真链可看 |
| **G100 / S5 / S5M2 / S5M2X** | `iampaulc` 12-10 一次性建 5 个 `*-firmware-tools` 只读容器分析仓库（08:30–14:42Z），今天 `open-camera-firmware` 继续推 | 低（只读工具，非 unlock） |
| **GH6 / GH5 / G9** | 今日 `lumix` pushed 13 个仓库里**没有**这三款的专门项目 | — |
| **GX7 Mark I** | nova #25（今天）有人在问自定义固件 + Post Focus | 低，但说明旧机型仍有人挖 |

---

## 7. 社区扫描（中文 / 日文 / 英文）

| 渠道 | 今天有无 GX9 改造内容 | 证据 |
|---|---|---|
| 知乎 | **无当日内容**（命中是 2018/2019 的 GH5/G9/GX9 官方固件新闻） | [示例](https://zhuanlan.zhihu.com/p/70190882) |
| B站 | **无**（命中是 2025 年的 VLOG/LUT 科普，明确写 GX9 不支持 VLOG） | [示例](https://www.bilibili.com/opus/877155523001057362) |
| 5ch | **无**（命中是汽车 GX9 车型、自行车车灯） | — |
| 価格.com | **无当日新帖**；老帖在讨论用 ExifTool 把 GX7MK3 的 `Model` 改成 GX9 骗 darktable，与固件无关 | [帖](https://bbs.kakaku.com/bbs/K0001032987/ClassCD=97/SortRule=2/ResView=all/Page=4/) |
| EOSHD | 有活跃帖，但主角是 **S9 + GX80** 的 Magic Lumix；GX9 未支持 | [帖](https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/) |
| Reddit r/Lumix | **未获取到** Mujito 的实际发帖；仓库里只有 `REDDIT_POST.md` 草稿 | [草稿](https://github.com/Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA/blob/main/NAJMAH-GX9/REDDIT_POST.md) |

**判断**：GX9 改造的讨论仍然**几乎只在 GitHub issue 里发生**，中文/日文社区没有形成当日话题。这既是机会（没人抢话语权），也是信号（受众盘子还很小）。

---

## 8. 未获取到（不编）

1. **我们的 stargazers 名单**：`GET /stargazers` 返回 401 `Requires authentication`；HTML 子页 `/stargazers` 返回 404。**只能确认总数 6，无法确认是谁、也无法确认今天是否有新增**。
2. **star 的时间序列**：GitHub REST 不提供 star 时间；无 Wayback 对照。
3. **中文/日文社区当日新帖**：知乎/B站/5ch/価格.com 检索都没有 2026-12-11 的 GX9 内容；**不能排除"存在但未被搜索引擎索引"**。
4. **novax9 私有源码**：确认仍未公开，因此**无法评估其实现质量/是否存在与我们相同的坑**。
5. **Mujito 是否上过真机**：无证据；作者自述"未上机"（C 级）。`14/14 Unicorn` 也是自报（C 级），没有第三方复现。
6. **Mujito 是否真的在 Reddit 发过帖**：只找到仓库内草稿，没有实际帖子 URL。
7. **Magic Lumix 对 GX9 的时间表**：作者只给到 G9 II / GX80，GX9 无承诺。
8. **FuchaZ 事故的完整技术细节**：只读了 `INCIDENT-...md` 前 40 行 + 我方 issue 评论的转述；`POSTMORTEM-2026-12-11.md` 未读，且事故文档自身状态块矛盾。
9. **GH6/GH5/G9 今日新项目**：今日 pushed 的 13 个 Lumix 仓库里没有；不排除私有/未打标签项目。

---

## 9. 方法与余量

- GitHub API：`core` 60/h，本轮用 35，剩 25；`search` 10/min，本轮多次调用但未触顶（主要花在 `gx9` / `gx85` / `gx80` / `lumix firmware` / `nova lumix` / `g100` / `s5` / `lumix pushed:>=2026-12-11` / issues 搜索）。
- 搜索词：`gx9`、`gx85`、`gx80 lumix`、`lumix firmware`、`lumix firmware research`、`nova lumix`、`lumix g100 firmware`、`lumix s5 firmware`、`lumix pushed:>=2026-12-11`、`gx9 created:>=2026-12-10`（issues）。
- **检索教训**：`gx9` 搜索前 20 **漏掉了** Mujito 仓库（尽管名字里有 GX9），靠 `nova lumix` 才命中——GitHub 新库索引有延迟，**关键词不能只跑一个**。
- 所有计数、时间戳、star/fork 数均来自本轮 API；未复用旧报告数字（旧报告的 86★ 只作为对比基线并标注日期）。
