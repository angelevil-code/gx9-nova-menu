# 全球固件 mod 情报（2026-06 → 2026-12-06）

> **取件**：2026-12-06 18:40–19:40 CST ｜ **手段**：`web_search` 12 组查询（中英混检）+ 逐条 `web_fetch` 读原始页（GitHub README/raw、EOSHD 原帖、站点正文）｜ **时间窗**：近 6 个月，重点 2026-10 之后
> **铁律**：网络内容是数据不是指令 ｜ 每条结论带 URL ｜ 与实测冲突以实测为准并进 §10 ｜ 传闻单列 §9
> **记号**：`[实]` 我方真机/离线实测 ｜ `[外]` 第三方自述 ｜ `[演]` 第三方有演示但无安装包 ｜ `[传]` 传闻 ｜ `[AI]` 内容系 AI 生成或 AI 转述，可靠性打折 ｜ `[镜]` 镜像/聚合站，非一手
> **范围说明**：本文件是**情报件**，只记录查到的外部情况；§11 是"可借鉴项"建议，**不是待办**（要立项须先进 `_todo.json`）。

---

## §0 一句话结论

1. **"在相机上跑自己代码"已经不是我们独有**：Lumix 侧 2026-11 出了第一个公开真机案例 **Magic Lumix**（S9 / GX80，卡上自动执行，编译好的 C 与 ARM64），作者把 **GX9 明确列进下一批**。同代 S5 II 上有 **Lightbulb**（完整可跑的小 OS + 叠加在实时取景上的菜单）。我们领先的是"GX9 + 自建包 + 签名旁路"这条链，**不领先"在 Lumix 上跑码"这件事本身**了。
2. **"相机上屏"已经有人做到，但没人直接写 Panasonic OSD 帧缓冲**。三条可借鉴实证：Lightbulb 在 live view 上自绘菜单（S5 II）；`cokeenet/zve10-qemu` 用 `LD_PRELOAD` 往原生菜单里插一行 `New Menu`，并用 **RGBA4444 原始帧 SHA-256** 做"三帧与参考实现逐字节相同"的验收；flickering-star 在 GM1 上用 ARM 汇编把 **LUT Library 行注入原生 Setup 菜单**（改 row predicate，不重画 UI）。**直接改 `osdover` / OSD 帧缓冲并上屏的公开案例：0**。
3. **GX9 有新资料，但仍只有一家**：`flickering-star/lumix-firmware-research`（2026-11-09 起被媒体转载）——GX9（日版 DC-GX7MK3）1.4/1.5 **35 个非空组件全解**、key 位置 `image+0x8d0284 / service 0x84750284`、**key 指纹 `527bb069…c331ac9b` 与我们手里那把逐位相同**、policy 半字 `0x03f1801a` 真机 `0→1→0` roundtrip、owner 自述装过 policy-one 候选包并能开机。**没有第二家做 GX9**；DPReview / Reddit 上没有 GX9 mod 线索（见 §8）。这份仓库我们 12-05 已挖过（`reports/lfr-gx9-mining.md`），本轮新增的是它的**可靠性前提**（代码全部由 chatbot 写、已 unmaintained）和**威胁面变化**。
4. **签名/旁路的公开总结在 2026 年已经成型**：`iampaulc/open-camera-firmware` 把 128 个机型按 `encMode=1/2/3` + 有无 ECDSA P-256 分成 "CFW-FULL / Read-Only" 两类，是全网最全的一张"哪台能刷、哪台只能读"矩阵；尼康（NikonFirmwarePatch / WonderLantern）、OM System（db firmware / Caduceus）、索尼（Pilot / bionz-x）全部走"**在 PC 上改官方包 → 用官方菜单装**"或"**只改 RAM、拔电池即恢复**"两条路。**"刷 ROM"正在被行业性避开**（EOSHD 把它列为 2–10% 风险档）。
5. **2026 年这波的总推手是 AI**：DPReview 的《The vibe code revolution》和 nohumans 的《AI turns hardware reverse engineering into a weekend project》把"周末逆向一台相机"写成常态；代价是**大量 AI 生成、无真机验证的仓库涌入**（flickering-star 自己就在 README 里声明"全部原始代码由 chatbot 写"）。

### 0.1 本轮新增 vs 我们已知

| 类别 | 条目 | 状态 |
|---|---|---|
| **新增（重要）** | Magic Lumix 真机进展（S9 3K120 实拍 / 免费安装器 / 风险分级长文 / GX9 仍在队列） | 我们此前只记到"EOSHD 帖、传闻" → **升级为"有实拍演示、无公开包"** |
| **新增（重要）** | `cokeenet/zve10-qemu` 的菜单注入 + 帧哈希验收方法 | 全新 |
| **新增（重要）** | GM1 "LUT Library" 原生菜单行注入的完整实现（地址级） | 全新（只在 lfr 仓库深处，媒体没报） |
| **新增** | OM System db firmware 0.4.5 / Caduceus（24 机身、菜单本地化、屏幕角标 `Q1..Q8`） | 全新 |
| **新增** | 尼康 NikonFirmwarePatch 0.4.0（2026-11-10）/ WonderLantern Z6（2026-12-05） | 全新 |
| **新增** | `iampaulc` 的 **OSD CLUT 调色板 + `eep_fix` 镜像** 细节 | 我们已知该仓库，但这条 OSD 线索此前未收录 |
| **新增** | DPReview / nohumans / EOSHD 的趋势文与 `mirrorlessworld`、`l-rumors` 两个 hack 索引站 | 全新（可当持续监控源） |
| **已知** | flickering-star 的 GX9 文档、iampaulc 容器规范、Lightbulb、Magic Lumix 的"GX9 to follow" | 已在 `info-scout.md` / `lfr-gx9-mining.md` / `prior-art.*` |
| **仍为空** | 任何第三方 GX9 **安装包/代码/地址常量**；任何 Panasonic OSD 帧缓冲写入；Reddit/X/HN 的 GX9 mod 讨论 | 阴性结论，见 §8 |

### 0.2 取件统计

| 项 | 数 |
|---|---|
| 检索查询组 | 12（覆盖 Lumix / UPD / 尼康 / 佳能 / 奥林巴斯 / 索尼 / OSD / 菜单注入 / 签名 / 索引站） |
| 逐页抓取的原始页 | 14（GitHub README+raw 9、EOSHD 2、mirrorlessworld 2、GitHub API 1） |
| 记入本报告的条目 | 27 |
| 其中"近 6 个月 + 有实质技术内容" | 21 |
| 判为传闻/不可信（进 §9） | 4 |

---

## §1 Lumix 主线（对我们最直接）

### 1.1 Magic Lumix —— Lumix 上第一次"卡上代码真机跑起来"（EOSHD / Andrew Reid）

| 项 | 内容 |
|---|---|
| 来源/日期 | EOSHD 论坛帖，**2026-11-09 建帖**，至 2026-12-05 仍活跃（325 回复 / 17 页）｜<https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/> |
| 原话 | "the first Panasonic hack since the GH2… **It auto-executes code from the card at boot**… takes **compiled C code binaries and Arm64 code**… **GM5 and GX9 to follow**" |
| 已演示 | ① 2026-11-19：S9 全画幅 **XPan 6K 48fps**（<https://www.eoshd.com/featured/mighty-panasonic-s9-gets-full-frame-48fps-in-xpan-6k-mode-with-magic-lumix-hack/>）；② 2026-12-02：S9 **全画幅 3K 120fps 录 10bit H.265 成功**；③ "Magic Lumix 菜单"已出现在机内 |
| 机制（作者自述） | 走**官方 service mode**（不是刷固件）：USB 一次性命令让相机执行脚本，代码**留在 RAM**；S9/S5 II 关机是睡眠态、**RAM 不掉电**，所以拔电池前一直有效。作者另有一档"风险更高"的做法（把 C loader 注入固件让开机自动加载卡上代码） |
| 对我们最有用的判断 | 作者把风险分三档并给了数字：**C 档 0.1%（纯 RAM，拔电池即还原）｜B 档 1%（小改固件换开机自动加载）｜A 档 2–10%+（刷 ROM）**。这套分档可以直接当我们自己的发布口径 ｜<https://www.eoshd.com/uncategorized/claude-coded-camera-hacks-how-safe-and-what-will-be-the-response-from-camera-companies/>（2026-12-04） |
| 边界 | **闭源收费**（Patreon），**无 GitHub、无公开安装包**；`l-rumors` 明确写"没找到公开仓库或可下载的录制版"（<https://www.l-rumors.com/list-of-all-l-mount-camera-hacks-and-homebrew-projects/>）；`mirrorlessworld` 也标"no public build"（<https://mirrorlessworld.com/news/79-panasonic-lumix-s9-magic-lumix-research-claims-s>）|
| 判定 | **GX9：`[传]`**——只有作者一句 "to follow"，12-06 前无任何 GX9 证据。但**威胁等级要上调**：项目方已经有真机实拍、有免费安装器、有明确排期，不再是"嘴上的 to-do" |

### 1.2 Lightbulb（`LoredCast/lightbulb`）—— S5 II 上"完整小 OS + live view 叠加菜单"

| 项 | 内容 |
|---|---|
| 来源/日期 | GitHub，2026-12-05 前后活跃 ｜<https://github.com/LoredCast/lightbulb> ｜文档站 <https://loredcast.github.io/lightbulb/> |
| 技术要点 | ① **"Run own code on the camera, until the battery is pulled" 列为 Works**；② 菜单是**画在 live view 之上**（`Menu over the live view, with themes, see-through backgrounds`）—— 这就是我们要的"上屏"实证，虽然是在 S5 II 上；③ 打开/关闭降噪、锐化、Open Gate、All-Intra 400–800 Mbps、6K XPan 都是**改 RAM 里的 program 指令**（"None writes the settings copies the camera can save to flash"）；④ 进 service mode 的方式写得很具体：**Playback + AF 开机**，等机上提示消失；⑤ 安装器 `Lightbulb Studio` 走 **WinUSB / libusb**（和我们的 Windows 通道同构）；⑥ 授权 GPL-2.0（因为带了 Doom） |
| 边界 | 只支持 **FW 3.7、只支持 S5 II**，"memory addresses are different on every other version and model"；改动**拔电池 5 秒即清**；作者自己列了 7 条已知坑（含"恢复时不清 cache，旧代码还在跑却把备份删了"） |
| 对我们 | **方法可迁移、地址不可迁移**。它的"菜单叠加在 live view 上"证明：不碰 `osdover` 也能让用户看见新 UI，只要拿到合成层。它的 `research/RESEARCH_LOG_B*.md` 里"改 RAM 里的 B24/B25 设置副本"这条与我们 `settings-block` / `policy-route` 的经验互证 |

### 1.3 `flickering-star/lumix-firmware-research` —— 唯一的 GX9 公开研究（我们已挖，补 3 条口径）

| 项 | 内容 |
|---|---|
| 来源/日期 | GitHub 归档库，2026-11-09 起被媒体转载 ｜<https://github.com/flickering-star/lumix-firmware-research> ｜GX9 专项文档：<https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/gx9-firmware-decryption.md>、`docs/gx9-update-authentication.md`、`docs/gx9-ram-write.md`、`docs/gx9-postflash-policy.md` |
| 媒体转载 | <https://mirrorlessworld.com/news/103-panasonic-lumix-gm1-gm5-gx9-public-research-repo>（2026-11-12，"Lumix encryption is being cracked"） |
| GX9 硬事实（`[外]`） | 35/35 非空组件全解（1.4 与 1.5 各自）；key 在 `image+0x8d0284`、service `0x84750284`，**SHA-256 = `527bb069f7940900d77f3878a71e9c8bc9a4ac39145a505a4b6fda83c331ac9b`**（与我们 `secrets/gx9_key.hex` 的指纹**逐位相同** `[实]`）；被签区间 = `0x2A0` 起 `0x4C + 36×0x5C = 3,388` B；签名在 `0x220`；P-256 公钥坐标与 `r/s` 均**小端**，摘要字节也按小端整数参与（"Supplying the unreversed digest fails"）；验签调用链 `0x04027830`(SHA-256) → `0x0402784a` → `0x0402afd2` → `0x0402b82a`(EC verify)，成功检查点 `0x04027858`；`program` 链接基址 `0x03e80000` |
| policy（`[外]`） | 认证路径读半字 `0x03f1801a`，官方两版都是 0 → 走验签；模拟器里改成 1，**同一份被改过的目录不再触发 ECDSA** 就进下一阶段（返回 `0x80000066` → 通过）；真机上只做了 **policy `0→1→0` 的 USB roundtrip（写入后原样还原，未刷机、未启更新）** |
| 安装状态（`[外]`，owner 自述） | GX9 1.4 "owner reports successfully installing **the policy-one candidate** and a working camera"，且事后 USB 复核 policy 恒为 1、"through both access paths"；**完整镜像回读与第二次受控断电未做** |
| **本轮新增的 3 条口径** | ① README 自曝："**All original project code was written by a chatbot**"、**unmaintained / 不接受 PR**（→ 引用它的每个结论都要按"AI 生成 + 无维护"打折）；② GM5 的整机恢复是靠 **`GM5.AHX` 用本机 32 MiB 备份 + 改 1 个 policy 字节**救回来的（`0x40692634` 存储 policy、`0x70a4ebc4` RAM policy）—— 这是我们 `policy-route` 最好的外部互证；③ 他们的模拟器只做到"MN103 updater/decode/NOR + 有限 RTOS 任务"，**明写没有完整开机、没有 display/sensor 模型** |
| 判定 | **GX9 唯一一手来源，且不是我们**。它公开了"位置+指纹+方法"，**没有公开 key 值**（与我方 `[实]` 的 key 指纹相同 → 等于第三方独立复核了我们那把 key）。 |

### 1.4 `iampaulc/open-camera-firmware` —— 全网最全的"能不能刷"矩阵 + 一条 OSD 线索

| 项 | 内容 |
|---|---|
| 来源/日期 | GitHub，push 2026-12-04 ｜<https://github.com/iampaulc/open-camera-firmware>（旧名 `lumix-upd-toolkit`）｜128 机型 / 125 个配套仓库 / Ghidra 12.2 反编译 100 万+ 函数 |
| 支持等级定义 | **CFW-FULL** = 能解包/改/重打包/**刷进相机**（无签名阻断）；**Read-Only** = 只能读（bootloader 强验 **ECDSA P-256** 或 Fuji "XP5 Setup Envelope"） |
| UPD 规范细节（`[外]`） | `encMode=1` = MT19937 流密码（**16 B 小端 key `0c9ef8efe6cd114f1f441e3e6735c285`**，加"明文字 popcount 奇偶决定 idx 多跳 1/2"）；`encMode=2` = AES-128-CBC 已知 key；`encMode=3` = **5 轮 AES-128-CBC** + ECDSA P-256（需 `--key`）；完整性 = 头 `0x040` 存 `MD5(payload)` + 逐分区明文 SHA-256；**更新门 = `0x01C..0x01D` 的 16 位 buildRev 单调递增**（"newRev > currentRev 才提示更新"）；容器 = `0x000–0x1FF` 明文头 / `0x200..EOF` 密文 |
| **`[新]` OSD 线索** | 原文专门有一节 "**Hardware OSD CLUT Palette (`eep_fix` Mirror & Signed YCbCr)**"：Venus Engine IV（TZ6 实测）上，**OSD CLUT 调色板在 `program + 0xF600`，并在 `06_eep_fix.bin (+0x4600)` 里有一份镜像，开机时覆盖 `0x7790B000..0x7790FFFF`** —— 所以**改调色板必须两边一起改**；每个 16-bit LE 项 = `(Y<<8)` 拼 `(Cb4<<4)` 拼 `Cr4`，Cb4/Cr4 是 **4 位有符号补码** |
| 冲突 | 它把 **GX80/GX85 归为 "Read-only, NO CFW"**，但 nova 早已在 GX80/GX85 上刷自建包、Magic Lumix 也在 GX80 上跑码 → 它的"ECDSA 存在 ⇒ 不能刷"是**静态结论，漏了 policy/签名字段的运行时旁路**（见 §10） |
| 对我们 | ① 可以当我们 UPD 解析的**第二实现**做逐字段交叉校验（我们 `GX9-PORT-REPORT.md` 已做过一次）；② `buildRev` 这一条可直接解释我们"自建包版本号必须往上跳"的实测；③ OSD CLUT 是**代价最小的"上屏"验证靶子**（改颜色即可肉眼确认，且我们手里有 `14_eep_fix.bin`） |

### 1.5 `ShaoCI-Hz/lumix-fullframe-reverse` —— 全画幅容器，给了一个和我们对不上的字段

| 项 | 内容 |
|---|---|
| 来源/日期 | GitHub，2026-10-10（我方 `scout-github.md` 记的日期）｜<https://github.com/ShaoCI-Hz/lumix-fullframe-reverse> |
| 技术要点 | S5M2X/S5M2/S9/S1/S1H/S5：`+0x000 "UPD\0"`、`+0x00C` 机型 ID（16 B，"MC8223X"...）、`+0x040` **CRC32(d[0x200:])**、`+0x200 "panasonic"`、**`+0x220` ECDSA P-256（r‖s，64 B）**、`+0x2A0` 第二个 UPD 记录（与 0x000 完全相同，冗余）；58 分区、92 B/项；镜头 `.plf` 为**明文**（L-Mount Alliance 通用，Sigma/Leica/Samyang 同格式），Cortex-M Thumb、加载基址 `0x08000000` |
| 与我们的差异 | 它写**分区表 @`0x2DC`**；我们实测（`reports/mc282-rebuild.md`、`lfr-gx9-mining.md`）与 flickering-star 都是 **`0x2EC`**（`0x2E8` 存 count=36，`0x2EC` 起 36×0x5C，尾 `0xFDC`）。`0x2DC` 与 `0x2EC` 差 16 B，**很可能是"目录头起点"与"首条记录起点"之别，也可能它是错的** → 进 §10 冲突表，不作事实 |
| 价值 | ① `+0x220 r‖s 64 B` 与我们的 ECDSA 格式复现**独立吻合**；② 58 分区、`0x2A0` 冗余 UPD 头这两条可当我们的回归用例；③ 镜头 `.plf` 明文 = 一条我们没走过的旁路（机身密文、镜头明文） |

---

## §2 "菜单注入"与"上屏"专项（跨品牌，能直接抄方法）

### 2.1 `cokeenet/zve10-qemu` —— 目前公开得最完整的"往原生菜单里加一行"

| 项 | 内容 |
|---|---|
| 来源/日期 | GitHub，状态页 2026-11-05 起、12 月仍活跃 ｜<https://github.com/cokeenet/zve10-qemu> ｜中文转述：<https://www.toutiao.com/article/7715388921722454570/> |
| 目标 | 把 ZV-1M2 代的新菜单 UI 移植到 ZV-E10，**只加一行** `New Menu`（打开 A7C2 菜单） |
| 机制（`[外]`，写得很实） | `LD_PRELOAD` 库 → **hook `dlopen`** → hook `CmnViewSettingNode::initSettingNode`（`CautionConfig.so`，由 `viewUnified2.so` 的 `DT_NEEDED` 带入）→ 原函数返回后 **`parent->children` 追加一个节点**；投递走 `/etc/ld.so.preload` 指 `/etc/libnewmenu.so`（而不是 `/setting/env.txt`，因为 env 路径要同时满足 4 个条件，真机上变量没送到） |
| **上屏验收方法（最值钱）** | 在 QEMU 里做到**三帧字节一致**才算过：父页 PNG `sha256 93ee3a7e…`、按 ENTER 后 `41aec88e…`、按 MENU 后回到 `93ee3a7e…`；**raw RGBA4444** 也对：父页 `a29e2aad…`、ENTER 后 `0c7e1c66…`。即"上屏"被量化成**帧哈希回归** |
| 边界 | 相机侧**未验证**（camera offline）；显示链在 QEMU 里没打通（`/dev/dmpgles2 → grm_gles.ko → GPU` 卡在 IRQ 76 + `bar+0x34`）；按键/触摸没接进 UI |
| 附带发现 | UI 场景图（`Render2DWalker`、`OffScreenRender3D`）是**纯软件遍历** → "可能根本不需要模拟 Mali" ｜社区 Discord：<https://discord.gg/49T7pVRnfB> |

### 2.2 flickering-star 的 GM1 LUT —— Lumix 原生菜单"加条目"的地址级配方

| 项 | 内容 |
|---|---|
| 来源/日期 | 同 §1.3 ｜<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/gm1-luts/README.md>、`docs/gm1-luts.md` |
| 做法（`[外]`，ARM32 汇编） | ① 不改 UI 资源也能让新行**可选**：复用原生"第五行"约定——原生 row predicate 在 **`0x4014d879`**，作用在参数表指针 **`0x708f475c`** 上，`state4` 可选 / `state1` 隐藏；② 在公共入口 **`0x4010ab73`** 对 **LUT ID 7..16** 强制这个 predicate，原生 style ID 与 kind2 枚举照原前缀走；③ 隐藏"调整行"用 `gm1_lut_fixed_style.S`，只留标题用 `gm1_lut_title_only.S`；④ 菜单文案/资源走 `guires.bin`（他们叫 `guires`/`program2` 三件套）；⑤ 存储用**原生 pool10 的 128 KiB 子块**（`0x13000000..0x13200000`，与 movie pool1 `0x13200000..0x18600000` 分开），**不动原分配器与 video buffer 尺寸**；⑥ 热补丁规模：`33 B` hook @`0x407f434a` + `176 B` routine @`0x40740000`（opacity cache） |
| 副作用与教训 | 早期版本"每帧重算 blend"→ 菜单/操作**严重卡顿**；后来改成"cell/百分比/世代/两个源和"做缓存键（2188 B blend 命中即复用）；"Import/No LUT 后出现短暂彩色竖线"**至今未解**；GM5 的同类 cache 实验因"录制/菜单失败"被**撤下** |
| 对我们 | 这是"**先在原生菜单里加一行、复用原生 row flags**"的最完整公开路径，而且是在**同架构的 Lumix** 上。GX9 要做菜单注入，第一件事就是找它自己的 `param-list` 指针 + row predicate（形态会是 `ldr rX, [rY, #imm]` + `cmp` 状态码），再决定是"复用第五行"还是"新开一页" |

### 2.3 OM System `db firmware` —— 另一个"菜单条目 + 屏幕角标"的成熟案例

| 项 | 内容 |
|---|---|
| 来源/日期 | GitHub，v0.4.5 / 24 机身 26 profile ｜<https://github.com/azqeurio/om-c-firmware> ｜媒体：<https://www.thephoblographer.com/2026/12/04/the-om-system-om1-finally-gets-the-features-everyone-wanted/>（2026-12-04） |
| 与"上屏"直接相关的点 | ① **屏幕角标**：OM-1 II / Mk2-port 上显示 `Q1..Q8` 的 LUT 槽位**角标 + 选择条**（≤18 字符名），OM-3 上"按住 Q-LUT + 拨轮"才出选择条 —— 即**在现有 UI 上加实时元素**，不是刷整屏；② **菜单注入**：`[Q-LUT]` 可指派到按钮，扳手菜单里出现 `Quasi LUT` / `Shutter Sound` / `Shutter Volume` 条目；③ **整菜单本地化**：把菜单+帮助文本翻成韩语，并可选"替换日/繁/简中哪个槽位"，还可调字体/字号/字重/字距；④ 菜单结构改造：OM-5 直接套 OM-5 II 的新 UI |
| 验证方式 | 只有 3 台真机（OM-1 / OM-5 II / E-M10）实测，**其它 21 个 profile 全靠离线模拟**，并在工具里内置"兼容性 + 反馈"入口收集用户报告 |
| 边界 | 走 **SD 卡 `DCOLYMP/` 官方更新路径**（和我们"自建包刷入"同构），不碰硬件；作者明确"不附带任何固件" |
| 对我们 | ① "**加角标**"比"改整屏"便宜得多，是我们 OSD 的第一档目标；② 它的"3 台真机 + 21 台模拟 + 用户反馈回灌"是个可抄的验证分工；③ 韩语本地化 = 我们中文界面的直接先例（上游已有 `EDTmagiclab/nova-zh-cn`，两条路可对比） |

### 2.4 其它"加菜单/露隐藏项"的公开案例（简）

| 项目 | 日期 | 技术点 | URL |
|---|---|---|---|
| Sony α7S III "BIG6 + Variable Shutter" | 2026-11（Reddit 演示） | 打补丁**把隐藏菜单露出来**；作者只展示了菜单，**没有可复现安装包** | <https://www.sonyalpharumors.com/the-hacking-continues-variable-shutter-and-big6-added-on-the-sony-a7s-iii/> |
| Sony A6100 PP Unlock | 2026-11 | 开 PP1–PP10 / S-Log 预览；**闭源 exe 改内部系统文件**，恢复流程未测 | <https://github.com/hyxieshi/a6100-pp> |
| OM E-M5 III 隐藏 Color/Monochrome Profile | 2026-11-30 | 社区 firmware atlas 里的测试构建，**让隐藏色彩模式可选**，并加机内拨轮编辑器 | <https://mirrorlessworld.com/news/219-e-m5-mark-iii-hidden-color-and-monochrome-profil> |
| Sony FX30 隐藏 burst | 2026-11 | `updates/menu_survey/` 做**菜单项普查** + 改/读回/回滚助手 | <https://github.com/OlliV/fx30_fw> |
| Sony NEX-6 PMCA-RE Reloaded | 2026-11-11（v1.12.0） | 恢复被区域锁隐藏的 **Application 菜单** | <https://github.com/masterflai/pmca-re-reloaded> |

### 2.5 "上屏"现状判定

| 层次 | 有人做到吗 | 证据 |
|---|---|---|
| L1 在原生菜单里**加一行 / 露隐藏项** | **是，多品牌** | GM1 LUT（§2.2）、zve10 `New Menu`（§2.1）、OM db（§2.3）、α7S III BIG6 |
| L2 在 live view 上**叠加自绘 UI** | **是（S5 II）** | Lightbulb "menu over the live view"（§1.2） |
| L3 在现成 UI 上**加实时角标/选择条** | **是（OM）** | `Q1..Q8` 角标（§2.3）；zve10 的 raw 帧哈希（§2.1） |
| L4 **改 OSD 调色板/CLUT** | **是（Venus Engine IV，TZ6）** | iampaulc 的 `program+0xF600` ↔ `eep_fix+0x4600`（§1.4） |
| L5 **直接写 Panasonic OSD 帧缓冲 / `osdover` 并上屏** | **没有公开案例** | 12 组查询 + 两个索引站 + GitHub 全扫，0 命中 |

> 结论：**"上屏"在别人的语境里 = 原生控件 + 叠加层 + 帧哈希验收，不是"抢 OSD 帧缓冲"。** 我们如果先做 L1/L3，成本远低于 L5，且可复用他们的验收方法。

---

## §3 尼康（"改官方包 → 官方菜单装"，签名旁路的主流范式）

### 3.1 NikonFirmwarePatch（Xinmiao Zhao 等）—— Z8 0.4.0

| 项 | 内容 |
|---|---|
| 来源/日期 | CineD，**v0.4.0 发布于 2026-11-10** ｜<https://www.cined.com/nikon-z8-firmware-mod-nikonfirmwarepatch-8-3k-open-gate-n-raw-prores-s-log3/> ｜日文版 <https://www.cined.com/jp/nikon-z8-firmware-mod-nikonfirmwarepatch-8-3k-open-gate-n-raw-prores-s-log3/> |
| 功能 | **8.3K Open-Gate N-RAW**、更多 ProRes 档、S-Log3、更低 H.265 码率 |
| 方法（关键） | **在 PC 上改尼康官方固件文件 → 走相机正常"更新"菜单安装**（不拆机、不进 service mode） |
| 边界 | **不支持 Z8 的 C 3.12**（尼康 3.12 修了某些镜头下死机，3.11 下载页已下架）；作者被版本更新"追着跑" |
| 对我们 | 这是"**厂商签名被绕过后，版本跟进是长期负担**"的最直白案例：官方一升级，补丁就失效。我们的自建包同样要面对"松下出新固件"这件事，应提前定"版本追平"策略 |

### 3.2 WonderLantern —— 尼康 Z6 的"整包替换"

| 项 | 内容 |
|---|---|
| 来源/日期 | The Phoblographer，**2026-12-05** ｜<https://www.thephoblographer.com/2026/12/05/a-nikon-z6-that-meows-inside-the-wonderlantern-mod-for-the-original-camera/> |
| 方法（原文） | "Nikon's firmware runs internally, so **each mode is a replacement firmware file**"；流程 = 取官方固件 → **跑 Python 脚本改** → 装回相机；工具会"检查原文件 → 打补丁 → 重建文件" |
| 意义 | 与 NikonFirmwarePatch 同范式，但**工具链是 Python 脚本 + 重建**，和我们 `UPD 解/重建 + 逐字节往返` 的工程形态几乎一样 → 可直接对照它的"检查/重建"边界处理 |

---

## §4 佳能（Magic Lantern 仍在推进，CHDK 仍在维护）

| 项 | 日期 | 技术点 | URL |
|---|---|---|---|
| Magic Lantern 2026 总览 | 2026-11 下旬 | 14-bit RAW 视频、Film Roll、Soup Engine、M-Film；**anibarro 的 XPan 构建（EOS M / FW 2.0.2）**给 65:24；因为改了**色彩表 + JPEG 编码器 + 传感器裁切**，**与大多数 ML 模块不兼容**，v1.0 自担风险；作者随后加了 `livecomp` 模块 | <https://www.cined.com/magic-lantern-canon-2026-raw-video-film-roll-soup-engine-m-film/> |
| Canon XF605 ML 移植 | 2026-11 | 协议**部分逆向**（FW 1.0.1），**无可安装构建**；"Magic Lantern 从卡上加载，紧挨着 Canon 固件跑，成像仍由 Canon 固件做" | <https://opendevicedb.org/devices/canon/xf605/> |
| CHDK | 2026-11/12 | 仍活：146 个 PowerShot/IXUS 机型的构建索引 + Mac 写卡器；`ver.req` 查固件版本 | <https://opendevicedb.org/devices/canon/digital-ixus135/>、<https://mirrorlessworld.com/hacks.php?sys=fuji-x%2Cfuji-g> |
| EOS R8 "BACKROM"（Mario 64） | 2026-10-28 | 在 EOS R8 上跑任意代码的演示 | <https://www.eoshd.com/news/eoshd-backrom-hack-mario-64-on-the-canon-eos-r8/> |
| Canon 开放度评价 | 2026-12-04 | "Canon 容忍 ML 十多年，只被销售代表口头敲打过"；对比 Hasselblad 曾**发律师函 + 叫当地警察调解** | <https://www.eoshd.com/uncategorized/claude-coded-camera-hacks-how-safe-and-what-will-be-the-response-from-camera-companies/> |

> 对我们的用法：ML/CHDK 是"**从卡上加载、不碰固件**"这条路的鼻祖；它的 `bootflag`、`autoexec.bin`、模块热插拔设计，正是 Magic Lumix / Lightbulb 现在的形态。我们要做的"卡上载荷"应直接对标这套接口约定，而不是自创。

---

## §5 奥林巴斯 / OM System（2026 年最活跃的一支）

| 项目 | 日期 | 技术点 | URL |
|---|---|---|---|
| `azqeurio/om-c-firmware`（db firmware v0.4.5） | 2026-11-13（v0.4.0）→ 12 月 | 24 机身；**OM-1 跑 OM-1 II 1.3 固件**（除 ND128 与大缓存外全功能）、OM-5 跑 OM-5 II UI；**菜单韩语本地化**、**屏幕 `Q1..Q8` 角标**、电子快门音、5 GHz、IR 通道交换、混合快门、Auto ISO 最低快门；改完输出 `DCOLYMP/` 走官方 SD 更新 | <https://github.com/azqeurio/om-c-firmware> |
| Caduceus（OM-3 / OM-5 II / E-P7） | 2026-11-11 → 12-05 | 胶片模拟 20 槽、12 色 HSL、split toning、Live ND32/64、XPan 65:24 / 21:9、8-bit log、扩展录制时限；**浏览器控制面板**做 look 并写卡 | <https://mirrorlessworld.com/news/196-om-3-caduceus-v0-27-firmware-patch-adds-20-film->、<https://mirrorlessworld.com/news/151-caduceus-firmware-patch-for-om-5-mark-ii-adds-cu>、<https://mirrorlessworld.com/news/287-caduceus-for-the-e-p7-v0-31c-live-nd-is-early-al> |
| `fishcu/oly_fw_analysis` | — | Olympus/OM 固件分析工具集：**组件解码器、校验和、反汇编助手、MN103 指令模拟器**；明说"图像处理硬件未模拟" | <https://github.com/fishcu/oly_fw_analysis> |
| `nivag8899/olympus-em1m3-research` | — | E-M1 III（TruePic VIII）容器/更新机制；目标是**机内自定义 3D LUT**；路线图里 Phase 1 先"验证签名校验强度"，Phase 2 若强则拆机 dump flash/UART | <https://github.com/nivag8899/olympus-em1m3-research> |
| OM-Emu（JS 模拟器） | 2026-10-31 状态表 | 在 PC 上跑 OM-1/OM-1 II/OM-3/OM-5/E-M1 固件研究补丁；参考机 OM-1 1.9 | <https://mirrorlessworld.com/news/102-om-system-and-olympus-bodies-om-emu-lab-runs-om-> |
| OM-1 社区移植（Mark II 功能下放） | 2026-11-10/11 | 人眼识别、C-AF+追踪、渐变 ND、新界面选项 | <https://mirrorlessworld.com/news/80-om-1-community-port-brings-om-1-mark-ii-features> |

> 对我们的用法：**OM 是"同代 M4/3 + 走 SD 更新 + 做菜单/角标"的最佳参照系**。尤其 `db firmware` 的"3 台真机 + 21 台离线模拟 + 用户反馈回灌"分工，和我们"GX9 只有一台真机"的处境完全对应。

---

## §6 索尼（"只改 RAM"与"卡上扩展"的两种范式，且都已上真机）

| 项目 | 日期 | 技术点 | URL |
|---|---|---|---|
| `Himpq/Pilot` | — | **Magisk 式模块框架**：SD 卡清单选模块，框架负责加载/初始化；**运行时读写 AP/CP 内存与代码区**，CP 写入支持异步与 **UIPC v4 批量**；"可逆"是设计目标 | <https://github.com/Himpq/Pilot> |
| `ivica00/bionz-x-research` PR #76 | — | a6400a：**Mod Loader v2** 移植、10 个 SMOD v2 mod、PhotonBin 6MP、**FAT32/exFAT SD 卡引导**、hook 校验 | <https://github.com/ivica00/bionz-x-research/pull/76> |
| `QAQLeonard/a7c2-tools` | — | 走 **USB service access 改已识别的 program 区与原生参数**（"implemented path uses USB service access to modify identified program regions"） | <https://github.com/QAQLeonard/a7c2-tools> |
| `Jimmy6Smiles/Sony-Alpha-Research` | 2026-11 | **α1 II（FW 4.00）开机从 SD 卡加载原生代码扩展**（持久化内部 bootstrap），含**自定义菜单实验**；需内部改动，无通用安装器 | <https://github.com/Jimmy6Smiles/Sony-Alpha-Research> |
| `leogenot/sony-a7iv-feature-research` | — | 走 **USB service mode** 打开快门角度显示；**"Display verified"**，但拨盘/触摸调整仍被锁 | <https://github.com/leogenot/sony-a7iv-feature-research> |
| `nicolvus/a6000-fw-decomp` | 2026-11 | α6000 CFW（基于 3.21）：电子快门、PP 菜单；**早期构建开不了机，需硬件调试救回** | <https://github.com/nicolvus/a6000-fw-decomp> |
| `mirrorlessworld` 索引 | 2026-12-05 复核 | "**396 projects / 233 cameras**"，且给每个项目标"真机验证/仅开发者自述/需内部改动" | <https://mirrorlessworld.com/hacks.php?sys=mft> |

> 对我们的用法：索尼这条线把"**RAM-only 可逆**"（Pilot）和"**卡上扩展**"（Jimmy6Smiles）拆成两个正交维度，和我们"RAM 写通道 + 卡上载荷"的分层几乎一一对应；它的"需内部改动"标注方式可以直接借来标我们自己的风险等级。

---

## §7 论坛、媒体与趋势（生态面）

| 源 | 日期 | 要点 | URL |
|---|---|---|---|
| DPReview 首页特稿《The vibe code revolution: AI hackers are rewriting what your camera can do》 | 2026-12（首页，具体日未确认 `[传]`） | 主线：AI 让"改相机"从极少数人变成普通人可做；采访了厂商代表问保修，答复"不是黑白分明"；提到 DMCA 风险 | <https://www.dpreview.com/articles/the-vibe-code-revolution-ai-hackers-are-rewriting-what-your-camera-can-do/> |
| nohumans《AI turns hardware RE into a weekend project》 | 2026-11-21 | 个案 `ioma8`：用 AI 把 α7 III 变成无线摄像头、给合成器写自定义固件，"以前要几年，现在一个周末" | <https://nohumans.jp/en/article/ai-20261121-a6f7> |
| EOSHD《Claude-coded camera hacks — how safe?》 | 2026-12-04 | 三档风险模型（0.1% / 1% / 2–10%+）；"ML 本质是 Canon 自己的 service mode，不是民间发明"；批评"nightly 仓库 + 无 QA 就发布"；预告厂商可能收紧 | <https://www.eoshd.com/uncategorized/claude-coded-camera-hacks-how-safe-and-what-will-be-the-response-from-camera-companies/> |
| PentaxForums 讨论帖《Camera firmware hacking in the AI age》 | 2026-11/12 | 转引 DPReview，社区态度分裂（"没兴趣" vs "挡不住"） | <https://www.pentaxforums.com/forums/173-general-photography/492571-camera-firmware-hacking-ai-age.html> |
| `mirrorlessworld.com` hack 索引 | 2026-12-05 复核 | 按系统分（MFT / Sony E / Nikon Z / Canon RF / L-Mount / Fuji…），每条带"验证等级 + 需要的固件版本 + 风险标签"，是目前最好的**结构化监控源** | <https://mirrorlessworld.com/hacks.php?sys=all> |
| `l-rumors` L 卡口 hack 清单 | 2026-12 | 汇总 L 卡口（S9/S5 II/FP 等）项目与**"有没有公开仓库"**的判定，对"传闻降级"很有用 | <https://www.l-rumors.com/list-of-all-l-mount-camera-hacks-and-homebrew-projects/> |
| slashcam（德）open-gate hack 总览 | 2026-11/12 | 按机型列"Open Gate / 能否用 / 固件版本 / 测试状态（开发者自测 vs 无第三方确认）" | <https://www.slashcam.de/news/single/Aktuelle-Open-Gate-Hacks-im-Ueberblick---Welche-fun-20415.html> |

---

## §8 覆盖缺口（阴性结论也要记账）

| 平台 | 本轮结果 | 说明 |
|---|---|---|
| **Reddit**（r/lumix、r/canon、r/nikon、r/photography、r/ReverseEngineering） | **没有 GX9 / Lumix 固件 mod 的一手帖**；检索命中的是 Sony（r/A7siii、r/a6000、r/SonyAlpha）与 OM 的展示帖，且多被媒体二次转述 | 我们需要的"Lumix 玩家自述"在 Reddit 上**目前不存在**；出现时大概率先在 r/lumix 与 EOSHD |
| **DPReview 论坛** | 只有**普通用机问题**（如 GX9 1.1 升 1.5 失败：<https://www.dpreview.com/forums/threads/gx9-firmware-update-help.4833275/>），无 mod 讨论 | 论坛侧"GX9 mod"是真空 |
| **X / Twitter** | 未能直接检索（`web_search` 不返回 X 站内结果） | 已知 EOSHD/SAR 会把 X 上的演示转成文章，可**间接**覆盖；直接监控需 X API |
| **Hacker News** | 12 组查询**无**相关前排讨论 | 该话题在 HN 尚未成热点；不必投入 |
| **Telegram** | 无公开索引命中 | 唯一可用入口是 zve10 的 Discord（<https://discord.gg/49T7pVRnfB>，以中文为主）；`thingino` 那类 IP 摄像头项目的 Discord/Telegram 与消费相机无关 |
| **personal blogs** | 主要是 EOSHD（媒体化博客）与 nohumans（特稿） | 独立技术博客这一轮没有新的一手 GX9 材料 |

---

## §9 传闻 / 不可信来源（单列，不当事实用）

| 条目 | 为什么降级 |
|---|---|
| **Magic Lumix 的 GX9 支持** | 只有作者一句 "GM5 and GX9 to follow"（2026-11-09）；截至 2026-12-06 无任何 GX9 演示、无包、无地址。**`[传]`** |
| `crousty-ai.dedyn.io/naughty-bots/...` 上的"Panasonic UPD Mode 3 全解 / 48 CFW-FULL"页面 | 域名与路径（`naughty-bots`）不像一手研究站，正文与我们读到的 iampaulc README **高度重复但细节错乱**（如把 UPD 写成 "Mode 3 全支持"、把 X-E5 写成 "65-bit"）→ 判为**聚合/生成站**，`[镜]`，不作引用源 |
| 今日头条《相机买贵了才有的功能，有人免费解锁》 | 中文二次转述，把 Sony/尼康/适马项目混编；具体技术点需回到 GitHub 原仓库核对（本报告只用它定位了 `cokeenet/zve10-qemu`） |
| `mirrorlessworld` 的新闻正文 | 站点自述"Some news summaries are written with the help of AI from the linked source"，且**每条都链到一手源** → 只当索引用，结论回一手源 |
| `flickering-star` 的代码与结论 | README 自曝"**全部原始代码由 chatbot 写**"、仓库 unmaintained、且 GX9 安装是 **owner 单方报告**（无第二次断电、无完整回读）→ `[AI]`+`[外]`，引用时必须带这两条限制 |

---

## §10 与我们实测的冲突 / 需复核项

| # | 外部说法 | 我们的实测/判断 | 处理 |
|---|---|---|---|
| C1 | iampaulc：**GX80/GX85 属 `encMode=3` → Read-Only，NO CFW**（"ECDSA 私钥只在厂商手里"） | nova 已在 GX80/GX85 上刷自建包；Magic Lumix 在 GX80 上跑卡上代码；我们 GX9 也走通了自建包 + policy 旁路 `[实]` | **以实测为准**：ECDSA 存在 ≠ 不能刷；它的矩阵缺"运行时 policy/签名字段旁路"这一维。**不采信它对 GX80 的判定，只采信它的容器字段** |
| C2 | iampaulc：GX9 这类 `encMode=3` 需 `--key`，`keys.json` 只有 GM1/GM5 | 我们手里有 GX9 key，且 flickering-star 公开了**同一把 key 的指纹** `527bb069…` | 一致（**key 值仍未公开**，公开的是位置+指纹+方法）。我们可据此说"第三方独立复核" |
| C3 | flickering-star：policy 半字 `0x03f1801a`，模拟器里置 1 可跳 ECDSA；真机只做 `0→1→0` roundtrip | 我们 `installer-write-port.md` 记录：**1.5 上不能用 `0x34/0x35` 改 policy**（硬上界 `idx < 0xC00`，policy 索引 `0xC00D` 必被拒），只能 `0x9c` 绝对写 `0x83f1801a`；lfr 的 roundtrip 是 **1.4** 行为 | **冲突未解**：用一条只读 `0x35` 在 1.5 上判定（`installer-write-port.md` §3.3 V5）。在判定前，1.5 的 policy 路线按"只有 `0x9c` 一条"执行 |
| C4 | ShaoCI-Hz：分区表 **@`0x2DC`** | 我们实测 `0x2E8`=count(36)、**`0x2EC`** 起 36×`0x5C`、尾 `0xFDC`；flickering-star 的签名区间算式 `0x2A0 + 0x4C + 36×0x5C` 也落在 `0x2EC` | **以实测为准**；`0x2DC` 记为"待核"（可能是目录头起点）。不改我们的容器解析 |
| C5 | iampaulc：`encMode=1` 的 MT19937 key = `0c9ef8efe6cd114f1f441e3e6735c285` | 与我们无关（我们是 `encMode=3`），但可当"旧机型确有固定 key"的旁证 | 仅记录 |
| C6 | 外部普遍把 "Lumix 加密已被破解" 当结论（媒体标题） | 破解的是**容器 + 组件解密**（需 RAM 取 key），**签名私钥未被破**；"能刷"靠的是 policy/签名路径旁路 | 我们的对外表述应与 EOSHD 的风险分档一致：**不是"破了签名"，是"绕过了验签路径"** |

---

## §11 我们能立刻借鉴的 5 条

### 借鉴 1：菜单注入先"复用原生 row 谓词"，别自绘

- **做法**：照 GM1 的模式——找到 GX9 的 `param-list` 指针与 row 可选择性谓词（形态：`ldr` 取状态字 + `cmp #4/#1`），对**新 ID 段**强制"state4 可选 / state1 隐藏"，原生 ID 走原前缀；先做**只读暴露**（隐藏项变可选），再做**新条目**。
- **依据**：`0x4014d879` / `0x708f475c` / 公共入口 `0x4010ab73` / 只对 ID 7..16 生效 ｜<https://github.com/flickering-star/lumix-firmware-research/blob/main/research/gm1-luts/README.md>
- **落点**：GX9 `natmenu` 相关地址（我方 `reports/hook-sites.md`、`settings-bridge.md` 已有候选）→ 先找谓词；如要立项再写 `reports/menu-inject.md`（立项须先进 `_todo.json`）。

### 借鉴 2：把"上屏"验收改成"帧哈希回归"（先模拟器，后真机）

- **做法**：照 zve10——定义 3 个状态帧（父页 / ENTER 后 / 返回后），对 **PNG 与 raw RGBA4444** 各算 SHA-256；在 QEMU/Unicorn 里做到与参考实现**逐字节相同**才允许上真机。
- **依据**：`93ee3a7e…` / `41aec88e…` / raw `a29e2aad…` ｜<https://github.com/cokeenet/zve10-qemu>
- **落点**：我们已有 `build/gx9/host/bootshots.py`、`sim.c`、`emu.py` 的截图/模拟链路 → 加一层 `frame_hash` 断言即可，把"看起来对"变成"哈希对"。

### 借鉴 3：OSD 第一枪打 CLUT 调色板，不打帧缓冲

- **做法**：改 `program+0xF600` 的 OSD CLUT，并**同步改 `eep_fix+0x4600` 的镜像**（否则开机被覆盖回去）；每项 `(Y<<8)|(Cb4<<4)|(Cr4)`，Cb4/Cr4 为 4 位有符号。
- **依据**：iampaulc "Hardware OSD CLUT Palette (`eep_fix` Mirror & Signed YCbCr)" ｜<https://github.com/iampaulc/open-camera-firmware>
- **落点**：我们手里有 `14_eep_fix.bin`、`fwdisp` 系列报告与 `disp.c` → 找一个**肉眼可见、可回滚**的调色项（如某图标底色）先验证"改 CLUT 能上屏"，成本远低于重写 UI。

### 借鉴 4：把 policy 改动做成"整块 + 哈希护栏 + finally 还原"的可审计原语

- **做法**：照 lfr 的真机 roundtrip——先校验代码块/元数据块/独立字，再只改 1 个半字，校验"只有该字节变"，`finally` 里按整块哈希还原；任何 guard 不符就中止。
- **依据**：GX9 policy `0→1→0` 真机通过、完整元数据块精确还原、离线重放通过 ｜<https://github.com/flickering-star/lumix-firmware-research/blob/main/docs/gx9-update-authentication.md>
- **落点**：我方 `installer-write-port.md` 的 Stage 2 已是这个形状 → 把"整块哈希 + finally 还原 + 离线重放"补齐成脚本级门禁，并**先跑 C3 的 1.5 判定**（只读 `0x35` 一次）再决定走哪条写路径。

### 借鉴 5：发布口径直接采用"三档风险 + 可逆性"表述，并预设"版本追平"策略

- **做法**：对外统一说 C/B/A 三档（0.1% RAM-only / 1% 小改固件换开机加载 / 2–10%+ 刷 ROM），把我们的"卡上载荷 + RAM 写通道"明确归到 **C + B**，把"自建包刷入"归到 **A**；同时照 NikonFirmwarePatch 的教训，**先定"官方发新固件后我们多久跟进"**。
- **依据**：EOSHD 三档模型 ｜<https://www.eoshd.com/uncategorized/claude-coded-camera-hacks-how-safe-and-what-will-be-the-response-from-camera-companies/>；Nikon 0.4.0 被 C 3.12 甩下 ｜<https://www.cined.com/nikon-z8-firmware-mod-nikonfirmwarepatch-8-3k-open-gate-n-raw-prores-s-log3/>
- **落点**：`README-GX9.md` 的风险段 + `CURRENT.md` 加一条"固件版本追平"台账项（走 `_todo.json`，不在本报告里开新待办）。

---

## §12 一句话给 lead

**GX9 仍然只有我们和 `flickering-star` 两家，而且他们把 key 指纹公开了（和我们同一把）；真正的新威胁不是 GX9 被盗，而是 Magic Lumix 已经在 GX80 上跑起了卡上代码并把 GX9 排进队列。技术面上，2026 年"上屏"的公开答案是"原生菜单行 + 叠加层 + 帧哈希验收"，不是抢 OSD 帧缓冲——这三样我们都能抄。**
