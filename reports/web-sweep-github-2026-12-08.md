# GitHub 全网扫荡：Lumix GX9 / GX85 / GX80 固件破解 · NOVA 移植 · SD 卡载荷

> 侦察日期：**2026-12-08**（Asia/Shanghai）· 侦察员：gh-sweep
> 范围：GitHub 仓库搜索 8 组关键词 × (updated / created) + 6 个仓库的近期提交 + 3 份递归 tree + 13 份 README/文档原文
> 本文只写**有出处**的事实；凡属推断一律标「推断」。

---

## 0. 结论先行（30 秒版）

1. **和我们做同一台机器、同一条路线（GX9 + NOVA + 卡载荷）的，全世界只有 1 个对手：`hoangphi01/GX9-nova`**（2026-12-05 建，fork 自 NOVA，最后一推 2026-12-07）。
   它把**AES 密钥、解密、策略持久化、USB 服务模式、启动升级三键**全打通了，但**卡在"首次安装"（delivery）**，自己写着 "no safe, USB-reachable way"、"NOVA build is finished… the blocker is the first-install bootstrap"。**没有显示接管、没有 UI。**
2. **`FuchaZ/gx9-firmware-lab` 今天（12-08）一天推了 10 个提交**，里面有两条对我们极重要的真机结果：
   `c334d4a6`「全零签名 + 0x0153 实验包**弹更新确认**」、`ba287739`「全零包**卡在 30% 未写入**」。→ "签名全 0 是否放行"这个悬案，公开侧**已经有真机答案的一半**了。
3. **`niuiic/nova` 已经 404**，NOVA 上游现在是 **`frxncyyy/nova`**（86★）。`hoangphi01/GX9-nova` 与 `FuchaZ` 的 README 都已改指向它，**我们的文档还写着 niuiic/nova → 应更正**。
4. **`angelevil-code/gx9-nova-menu` 不是别人，是我们自己**（2026-12-08 建）。我拉了它的 `reports/firmware-delta-1.54.md` 与本机同名文件比 md5：**完全相同**（`8be5497d230647ee81deec0efc8eb430`）。→ 已排除出竞争对手，但**需要你确认这次公开是否是预期的**（见 §7 风险）。
5. **OSD 叠层：全网没有任何人公开过 GX9 上的关闭方案。** 最接近的是 `anthtogs` 在 **G9** 上用 `AVIO_WfmForceMute` 静音波形 + "clean overlays"清音频条（**只关单个元素，不是关整层**）。GX9 侧只有 `hoangphi01` 把符号名记下来了，并且**明确说 `AVIO_PLANE*` 字符串没法 xref、framebuffer 是运行期指针**——他没做成。
6. **`0x0480A442`（我们的显示交换漏斗）在全网 0 命中**：仓库文档、提交信息、web 搜索都没有。**`GX9LDR.BIN` 也 0 命中**。这两条是干净的空白。

---

## 1. 方法与限制（可复现）

| 手段 | 结果 |
|---|---|
| `api.github.com/search/repositories` 8 组关键词（`gx9` / `gx85` / `gx80` / `lumix` / `lumix firmware` / `nova lumix` / `lumix reverse` / `panasonic firmware hack`）+ `user:niuiic`、`user:hoangphi01` | ✅ 可用。未认证限速 **10 次/分钟**，我撞到过一次 |
| `api.github.com/search/code?q=0480A442` | ❌ **HTTP 401 Requires authentication**（实测，非推测）。所以"全仓代码搜索"这条路是真的断的 |
| `api.github.com/repos/<full>/commits` | ✅ 可用（core 60/小时，本机已被别的进程用掉 28） |
| `api.github.com/repos/<full>/git/trees/<br>?recursive=1` | ✅ 可用（3 个仓库：501 / 362 / 23 条 entry） |
| `raw.githubusercontent.com` 直取文件 | ✅ 不受 API 限速，本次主力（13 份文档） |
| `grep.app/api/search` | ❌ **HTTP 429 `{"error":{"code":"challenge"}}`（Vercel Security Checkpoint）**，curl 与 web_fetch 两条路都被挡。要过得开浏览器过验证 |
| `web_search`（外部搜索引擎） | ✅ 用于反查 `0x0480A442` / `0x062191A8` / `GX9LDR.BIN`，**均无命中**（弱证据，仅作旁证） |

> 因此：**"代码级"空白判定 = GitHub 代码搜索不可用 + 12 份最相关仓库的 README/文档/提交信息人工检索 + web 搜索旁证**。
> 这不是"绝对证明不存在"，但足以判定"**没有公开、可被检索到的方案**"。

---

## 2. 两个必须先纠正的事实

### 2.1 `niuiic/nova` → 已不存在，上游是 `frxncyyy/nova`

- `https://raw.githubusercontent.com/niuiic/nova/main/README.md` → **404**
- `q=user:niuiic` 45 个仓库，**没有 nova**（全是 neovim 插件）
- `frxncyyy/nova`：86★ / 13 fork / created 2026-11-21 / pushed 2026-12-02，描述与 NOVA 完全一致；`hoangphi01/GX9-nova` 的 `parent` 字段直接写着 **`frxncyyy/nova`**

**推断**：NOVA 换了 owner（转移或重建）。**动作**：把 `README-GX9.md`、`reports/*` 里所有 `niuiic/nova` 链接改为 `frxncyyy/nova`（外部 README 已经这么写了，我们落后了）。

### 2.2 `angelevil-code/gx9-nova-menu` = 我们自己

| 证据 | 内容 |
|---|---|
| 仓库描述 | "NOVA menu on a Panasonic DC-GX9 as a RAM-only SD-card payload (display takeover, Chinese UI, value editing)" |
| README 里的地址 | `0x0407D030` → `0x03E9F000`（152 B stub）→ `0x00A13000`；钩 `0x0480A442`；"整包只差 189 B / 4 处" |
| README 里的路径 | `port/gx9/novahold`、`navv2`、`navv3`、`hookdraw`、`navlib`、`nova_ui`、`cjk/mklang.py`、`kit/`、`verify_all.sh`、`reports/firmware-delta-1.54.md` |
| **决定性证据** | 拉取 `reports/firmware-delta-1.54.md`，与本机 `D:\...\nova-gx9\reports\firmware-delta-1.54.md` **md5 完全一致** = `8be5497d230647ee81deec0efc8eb430`；文件首段引用的内部路径 `out/gx9_pkg/step2b_real_loader.bin`、`fw/GX9__V15.bin` 也只有我们有 |

→ 这是**我们的公开仓库**，不是竞品。后文不再把它计入对手。

---

## 3. 仓库总表

> 相关性判据：**高** = 直接做 GX9（或同代 GX 系）+ 固件/载荷/移植；**中** = 做 Lumix 固件改造/逆向但机型或路线不同；**低** = 同生态但只沾边（LUT 工具、遥控、仿真器、纯文档）。
> 「★新」= **2026-11-01 之后 created**（本次重点）。

| # | 仓库 | 创建 | 最近推送 | 相关性 | 一句话结论 | URL |
|---|---|---|---|---|---|---|
| 1 | `hoangphi01/GX9-nova` ★新 | 2026-12-05 | 2026-12-07 | **高** | **唯一同题对手**：GX9 的 AES 密钥拿到、35 段全解密、策略/USB/三键全摸清，**卡在首次安装**，无显示接管 | [↗](https://github.com/hoangphi01/GX9-nova) |
| 2 | `FuchaZ/gx9-firmware-lab` ★新 | 2026-12-08 | **2026-12-08** | **高** | 另一条路线（换公钥+自建签名链）已真机跑通并**已回滚回官方**；今天复刻了我们的 189 B，并给出"全零签名"真机结果 | [↗](https://github.com/FuchaZ/gx9-firmware-lab) |
| 3 | `iampaulc/lumix-gx9-firmware-tools` ★新 | 2026-12-07 | 2026-12-07 | **高** | GX9 固件容器/分区/反编译的**只读**工具仓：36 分区、encMode=3 + ECDSA P-256，明写 "blocks custom flashing" | [↗](https://github.com/iampaulc/lumix-gx9-firmware-tools) |
| 4 | `iampaulc/open-camera-firmware` ★新 | 2026-11-30 | 2026-12-07 | **高** | 135 机型的总工具箱；**UPD encMode=1/2 可重打包重签**、encMode=3 只读；`keys.json` 已有 GM1/GM5 的 encMode3 密钥 | [↗](https://github.com/iampaulc/open-camera-firmware) |
| 5 | `frxncyyy/nova` ★新 | 2026-11-21 | 2026-12-02 | **高** | **NOVA 上游**（GX80/GX85/GX7M2，fw 1.2/1.3）：一次性改固件 + 每次开机读卡上 `GX80LDR.BIN`——**我们架构的祖师爷** | [↗](https://github.com/frxncyyy/nova) |
| 6 | `anthtogs/lumix-g9-ram-unlocker` ★新 | 2026-11-28 | 2026-12-07 | **高** | G9 v2.7 纯 RAM USB 注入；**公开了 `AVIO_FB_PUBLISH` 钩子与 `AVIO_WfmForceMute`**，是"关 OSD 元素"最近的一次 | [↗](https://github.com/anthtogs/lumix-g9-ram-unlocker) |
| 7 | `LumiMod/LumixTool` ★新 | 2026-11-22 | 2026-12-08 | 中高 | 113★，S5 的离线工具箱（RAM 补丁 + postboot2 + 音效 + LUT）；提交里出现 **`physical key gate 0x066BFD22`** 钩子 | [↗](https://github.com/LumiMod/LumixTool) |
| 8 | `doubleloves/lumix-s5m2x-research` ★新 | 2026-11-30 | 2026-12-07 | 中 | S5M2X 的 12 批/450+ 份中文报告：容器格式、**任意 flash 写原语**、kernel diff、DISP 深挖 | [↗](https://github.com/doubleloves/lumix-s5m2x-research) |
| 9 | `iampaulc/lumix-gx80-firmware-tools` ★新 | 2026-12-07 | 2026-12-07 | 中 | **GX85/GX80 同款只读工具**（encMode=3），姊妹仓，可对照分区差异 | [↗](https://github.com/iampaulc/lumix-gx80-firmware-tools) |
| 10 | `flwrgirl/lumix-g9-firmware` ★新 | 2026-11-11 | 2026-11-11 | 中 | G9 固件解密/反编译上游；NOVA 与 anthtogs 都公开致谢它 | [↗](https://github.com/flwrgirl/lumix-g9-firmware) |
| 11 | `flickering-star/lumix-firmware-research` | 2026-10-26 | 2026-12-06 | 中 | 描述已改成 **"Unmaintained … GM1/GM5 service USB …"**，不再主打 GX9；仍是 GX9 1.4 的静态底稿 | [↗](https://github.com/flickering-star/lumix-firmware-research) |
| 12 | `LoredCast/lightbulb` ★新 | 2026-12-03 | 2026-12-06 | 中 | S5 II 的自研软件+研究（12★）；README 层未见 OSD 叠层方案 | [↗](https://github.com/LoredCast/lightbulb) |
| 13 | `Clashiee/lumix-g9-vlog-unlock` ★新 | 2026-12-07 | 2026-12-07 | 中低 | G9 2.7 **永久** V-Log 解锁（与 RAM-only 相对的另一条路） | [↗](https://github.com/Clashiee/lumix-g9-vlog-unlock) |
| 14 | `gavenomix/lumix-gx8-emulator` ★新 | 2026-11-26 | 2026-12-04 | 中低 | GX8 真固件的 PC 模拟器（同代 SoC，可借来做载荷回归） | [↗](https://github.com/gavenomix/lumix-gx8-emulator) |
| 15 | `HBHManagement/lumix-g81-recording-limit-hack` ★新 | 2026-12-03 | 2026-12-07 | 中低 | G81 29:59→99:59：固件解码器 + **Safe-Flash-Protokoll**（刷机安全协议） | [↗](https://github.com/HBHManagement/lumix-g81-recording-limit-hack) |
| 16 | `iampaulc/lumix-gm1-firmware-tools` / `gm5` ★新 | 2026-12-04 | 2026-12-04 | 中低 | **唯二有 encMode=3 密钥的机型**（GM1/GM5），说明"GX9 的 key 他们也没有" | [↗](https://github.com/iampaulc/lumix-gm1-firmware-tools) |
| 17 | `joshmadison/lumix-lf1-firmware-research` ★新 | 2026-11-30 | 2026-12-02 | 低 | 单人 LF1 研究，方法论可参考 | [↗](https://github.com/joshmadison/lumix-lf1-firmware-research) |
| 18 | `Siegfried82/lumix-s1m2-research` | 2026-10-09 | 2026-12-03 | 低 | S1M2：UPD 安装机制、跨平台源码、PTP/USB | [↗](https://github.com/Siegfried82/lumix-s1m2-research) |
| 19 | `Lucas-Qh-Lai/lumix-s5-all-in-one` ★新 | 2026-11-29 | 2026-12-06 | 低 | 102★ S5 "Mode-A" 一体化 CFW + QEMU/Unicorn 校验套件 | [↗](https://github.com/Lucas-Qh-Lai/lumix-s5-all-in-one) |
| 20 | `niuiic/nova` | — | — | **已消失** | **404**，见 §2.1 | — |
| — | `kajeagentspi/gh7-unlocker` | — | — | 低 | GH7 1.8 的纯 Python DRAM patcher（USB Service Mode `04DA:2370`），搜索旁路发现 | [↗](https://github.com/kajeagentspi/gh7-unlocker) |

**★新（2026-11 之后 created）共 15 个真·相关仓库**；其中 **12 个在 2026-12-04 之后还有推送**——这个赛道这两天非常热。
（`iampaulc` 一家在 11-27 ~ 12-07 之间开了 **40+ 个** per-model 仓库，表里只列与我们相关的，其余归为低相关。）

---

## 4. 他们做到了哪一步（每条带出处）

### 4.1 `hoangphi01/GX9-nova` —— 最接近我们的对手，卡在"送货"

出处：`STATUS.md`（Last updated 2026-12-07）、`developer/docs/BLUEPRINT.md`、`developer/docs/GX9-ARCHITECTURE.md`

| 能力 | 进度 | 出处 |
|---|---|---|
| **GX9 AES-5 密钥** | ✅ **从真机 RAM 里抠出来了**：`0x84750000` 页 + 偏移 `0x2c4`，fingerprint `527bb069…`；验证方式=35/35 组件全解密 | `STATUS.md` §Key status |
| 固件解密 | ✅ `program` + postboot 全解到 `work/gx9-decoded/` | `STATUS.md` Phase 0 |
| 容器判断 | ✅ "GX9 UPD 容器 == GX80 的"，5 轮 AES-128-CBC == NOVA 的 `installer/gx80inst/aes5.py` | `STATUS.md` Key facts |
| 载入地址 | ✅ `program` 载入 `0x00080000`（GX80 是 `0x20000`）→ 所有 GX80 绝对地址在 GX9 上全错 | 同上 |
| **启动升级三键** | ✅ **`UP + DELETE + MOVIE`**，掩码 `0x508` @ `0x41b5de6`，用键名表 `0x045563c4` 交叉确认（"社区缺的那块"） | `STATUS.md` Overnight session |
| 服务模式 | ✅ `Playback + AF/AE LOCK + UP`，枚举 `04da:2370`，`read16 0x80208000 → fe2b` | `STATUS.md` Phase 0 |
| 策略持久化 | ✅ policy word `0x03f1801a`(1=accept)、`eep_fix`=bank 3、commit `0x04226060`/`0x0426ad9e`、`request_commit 0x0409f4a4`、dirty flag `0x05ec70d4` | 同上 |
| USB 2370 分发器 | ✅ postboot5 `0x053fbd16`：`0x9b`/`0x9c` 任意 RAM 读写、`0x35`/`0x34` bank r/w、块读、~60 状态 op；**没有任何 opcode 写 flash** | 同上 |
| **首次安装（delivery）** | ❌ **卡死**。原话："there is **no safe, USB-reachable way** to establish policy=1 (or run code persistently) on this global GX9"；"NOVA build is finished… the blocker is the first-install bootstrap, which is **unsolved**" | `STATUS.md` Honest verdict |
| 显示接管 / UI | ❌ 没有。整篇只到 "Phase 2: 把 hello 载荷塞进 RAM"，Phase 3/4 未开始 | `STATUS.md` Rough roadmap |
| 对 OSD 的认知 | 只有符号名清单 + **一条负面结论**："OSD/Gfx framebuffer base address is a **runtime RAM pointer**… `AVIO_PLANE*` **can't be xref'd**" | `BLUEPRINT.md` §"graphics/OSD subsystem" |
| 他们记下的 GX9 地址 | LCD/OSD 分辨率 ≈ **720×480**；GX80 类比 OSD0 `0x0564cd00` / OSD1 `0x059d0d00`、stride **5120**；段表 `postboot2` `0x04c30000`/`0x84c30000` | `BLUEPRINT.md`、`GX9-ARCHITECTURE.md` |

> 他们还留了 14 份 developer 文档（`GX9-HOOKS.md` 11 KB、`GX9-RUNTIME-INJECT.md` 5 KB、`ENGINEERING-NOTES.md` 48 KB、`GX80-TO-GX9.md` 5 KB、`GX9-BOOTSTRAP.md` 15 KB）。**`GX9-HOOKS.md` 值得下一轮专门读**——很可能有钩子点对照表。

### 4.2 `FuchaZ/gx9-firmware-lab` —— 今天一天 10 连推，真机数据最多

出处：`README.md` + `commits?per_page=20`（全部 2026-12-08）

| 提交 | 时间 | 内容（原文） | 价值 |
|---|---|---|---|
| `350c76f9` | 06:13 | 「工具：造**对方同款最小改动** + 清签名包（**4 处/189 B**）」 | **他们已经复刻了我们的 189 B/4 处改法** |
| `ba287739` | 06:10 | 「记录回官方成功：**公钥/三键/版本全部回官方**；**全零包卡 30% 未写入**」 | ① 公钥可换回官方 = **换公钥链路已闭环**；② 全零签名包**刷不动**（卡 30%） |
| `c334d4a6` | 04:03 | 「记录真机结果：**全零签名 + 0x0153 实验包弹更新确认**」 | **签名区全 0 也能进到"确认更新"这一步**（≠刷成功，见上一条） |
| `c3a5ba83` | 03:44 | 「工具：造签名区全零的只读实验包（验证 updater 是否放行无签名包）」 | 实验方法可直接复用 |
| `b5dfb174` | 03:25 | 「回信-4：回答第四轮 23 问（**P0 认证分流结论**）」 | 与我们的 `reports/reply4` 是对接的（协作方，非敌方） |

README 自述状态（`§2 当前状态`）：

- flash 里现在是 **`GX9_auto_stage1_3key.bin`**（项目公钥 + 三键入口恢复官方）
- 信任链：**"只认项目签名；官方签名包会被拒"** ← 这句话等价于「**公钥替换 + 自建签名链已在真机生效**」
- 三键：✅ 真冷启动可用（待机唤醒不触发）
- `0x8407D030` 卡加载点：离线包已造 + 审计通过，**本机未刷**
- **未解**：四核 icache 一致性 `0x843269A0` 只失效本核（他们标为"最大未解风险"）、"签名全 0 是否放行"未定论、`KEY_SITE`/`touch_hook`/`29:59` 未定位
- 事故态实测：`0x83F79020` 三路 ADC 全 0、**`0x062191A8` 全 0**，键扫描任务没起来

### 4.3 `iampaulc` 家族 —— 容器圣经，但 GX9 明确"只读"

出处：`iampaulc/lumix-gx9-firmware-tools/README.md`、`iampaulc/open-camera-firmware/README.md`

- GX9：`GX9__V15.bin`、**v1.51 (0x0151)**（与我们版本字 `0x0151` 一致）、**36 分区（9 个明文 `flg=2` + 27 个加密 `flg=3`）**
- `encMode=3` 定义：**5 轮 AES-128-CBC（需 per-model `--key`）+ ECDSA P-256 签名 → 明确 "blocks custom flashing"，标为 Read-Only**
- 全局统计：135 机型，**98 CFW-FULL / 30 Read-Only**；Lumix 53 个里 **43 可刷、10 只读**，**GX9/GX80/GX8/GX7 全在只读那 10 个里**
- **UPD Mode 2 完整密码学规格（可直接抄）**：MT19937(N=624,M=397,MATRIX_A=0x9908B0DF) + `init_by_array()`，16 B LE key `0c9ef8efe6cd114f1f441e3e6735c285`；每 32-bit LE word 异或 `temper(W_idx)`，**索引步进 `+1 + (popcount(P_i) mod 2)`**（明文奇偶决定跳一个 MT word）；完整性 `MD5(Plaintext[payloadOffset..])` 存 `0x040..0x04F`；**更新接受门 `buildRev` 16-bit 单调计数** 存 `0x01C..0x01D`（镜像到 `payloadOffset+0x10` 与 `program+0x802`），`encrypt --version X.YY` 会自动 bump
- 提交 `e0cdb5ba` `feat(encMode=3): add general keys.json catalog with GM1 & GM5 auto-lookup` → **只收录了 GM1/GM5 两个 encMode3 密钥，没有 GX9**
- 附带一条 **OSD CLUT 先例**（Venus IV / TZ6，非 GX9）：`program + 0xF600` 的 OSD CLUT 调色板**在 `06_eep_fix.bin`(`+0x4600`) 有一份镜像**，开机覆写 `0x7790B000..0x7790FFFF`，**所以改调色板必须同时改两个分区**；每 16-bit LE = `(Y<<8)|(Cb4<<4)|Cr4`，**Cb4/Cr4 是 4-bit 有符号补码**

### 4.4 `frxncyyy/nova`（NOVA 上游）—— 我们的架构就是从这来的

出处：`README.md`

- 机型：**GX80 / GX85 / GX7 Mark II（MC262），fw 1.2 · 1.3**，真机验证 region EG
- 机制：**"Once, the camera gets a small preparation (a slightly modified Panasonic firmware). From then on, every time it starts it looks for a file called `GX80LDR.BIN` on the SD card."**
- 卸载：`Remove NOVA` = 再刷一次官方包，"so the camera no longer accepts NOVA-signed files"
- 风险点自述："The one risky moment is the first-time preparation. **The camera rewrites its firmware twice**"
- 版本闸：每个 build **拒绝在非目标版本上跑**
- 致谢：UI 与 LUT 工具"studied from the Lumix G9 firmware and ported to the GX80"，来自 `flwrgirl/lumix-g9-firmware`
- 提交只到 **2026-11-24**（`a9cc1b0e` Native NOVA Installer/Webcam、Remove NOVA、Film WB、fw 1.3 status）→ **上游没有 GX9 计划**

### 4.5 `anthtogs/lumix-g9-ram-unlocker` —— "关 OSD"最接近的一次（但是在 G9）

出处：`README.md` + 提交信息

- 机型 G9 v2.7；入口 **`Playback(▶) + AF/AE LOCK` 开机**（与我们/FuchaZ 的服务模式键一致）；`04DA:2370`
- 提交 `bfa76378`：「Zero-Tap Auto-Run via **atomic 1-shot `AVIO_FB_PUBLISH` hook**（no SD card, no Activate menu）」
  → **他们钩的是"帧发布"函数 `AVIO_FB_PUBLISH`**，这就是 G9 上的"显示交换漏斗"
- 提交 `7cace6db`：「…**hide Waveform under Magic Menu via `AVIO_WfmForceMute`**」
- 提交 `6162c0c9`：「**clear L/R audio bar** under Magic Menu, and add Open WB Menu」
- README 功能表：「**Clean Overlays** — automatically hides the Waveform Monitor while the Magic Menu is open and sits cleanly above the bottom audio meters」
- 提交 `8383228b`：「use live G9 **shutter keys (0x5F/0x60)**」← G9 键码
- 全部 RAM-only：断电即恢复，**零 flash 写**

> **判读**：`AVIO_WfmForceMute` / 清音频条 = **按元素静音**，不是把 OSD 硬件叠层整层关掉。而且它依赖的是 **G9 的 `AVIO_FB_PUBLISH`**——我在 GX9 固件里**没扫到这个字符串**（见 §5.4），说明这一招**不能 1:1 搬到 GX9**。

### 4.6 `LumiMod/LumixTool`（113★）—— 同类工程化做得最成熟的

出处：`README.md` + 提交

- 机型 **S5 (fw 2.9)**；入口 **回放键 + `AF-ON` 开机**，`04DA:2370`
- 「写入前校验 **13 处固件特征锚点**，只改写 **19 个易失性 RAM 半字**」← 与我们"锚点+最小改"思路同源
- 音效写 RAM `0x8F000000` 起，写前检查不覆盖
- 提交 `454e01aa`：「feat(luminol): add **Dual-Mode Flash-Free loader** (Pure RAM + postboot2 v3 Online Manual entry)」
- 提交 `bec50ef0`：Revert「fix(luminol): hook **physical key gate `0x066BFD22`** in postboot2 v2 for real hardware」
  → **`0x066BFD22` 是 S5 上的"物理按键闸门"地址**（我们的对应物是 `0x062191A8`）
- 提交 `6277a467`：「feat(restore): **prepare DC-S5 recovery cards from official 2.9 firmware**」← 救回卡做法
- 提交 `6dbb8f1d`：v0.5.0「LUT v3.8 dual-channel, **SD write probe**」

### 4.7 `doubleloves/lumix-s5m2x-research` —— 报告体量最大（S5M2X，非 GX9）

出处：`README.md`、`docs/` tree、提交

- 12 批、450+ 份中文报告；`docs/` 362 条 entry
- 2026-12-07 `3605d4f7` 一批 13 份：**「全库字节级/寄存器级拆解（443，15k 行）+ V21–V27 版本差分 + DISP/格式深挖（445）+ 全库一致性审计 280 条修正」**
- 明确有 **「任意内存/寄存器读写、VOU/平面/AVIO 调试、EEPROM 写」** 的调试台（README 表格，VA `0x11FD25D18`，计数 `0xAA`）
- 2026-12-03 `90b331a2` 批 10 含 **「SD-boot master report」**；批 9 含 **「SD 优先/NAND 回退方案（452）」**；另有 **「H1 左半显示层排除（442）」**
- 我拉了 `docs/445-格式与DISP深挖.md`（7390 B）：**全文 0 处** `OSD`/`overlay`/`叠层`——即他们的 DISP 深挖**不是**在解 OSD 叠层

---

## 5. 四个技术点的公开状态（逐条对账）

### 5.1 关掉相机 OSD / UI 硬件叠层

| 谁 | 做到哪 | 出处 |
|---|---|---|
| `anthtogs` (G9) | **按元素**静音：`AVIO_WfmForceMute` 关波形、清 L/R 音频条；"clean overlays" | 提交 `7cace6db`、`6162c0c9`；README |
| `hoangphi01` (GX9) | 只有**符号名**，且断言 **`AVIO_PLANE*` 无法 xref**、framebuffer 是运行期指针 → **没做成** | `BLUEPRINT.md` |
| `doubleloves` (S5M2X) | 有 AVIO/平面调试台，但 DISP 深挖文档**不提 OSD 叠层** | `docs/445-…md`（0 命中） |
| `LoredCast/lightbulb` (S5 II) | README 层**无** OSD 方案 | README 全文检索 0 命中 |
| `iampaulc` | 只有 **OSD CLUT 调色板**镜像先例（TZ6，非 GX9、非叠层开关） | `open-camera-firmware/README.md` |
| 我们 | 有 `SetOsdDisplaySource = 0x0405F50E` / `SetGfxDisplaySource = 0x0405F850` 与 **3 个调用点**（`0x047F41D4`/`0x047F2032`/`0x047F328C`），并已证 **"无每帧调用"** | `reports/osd-publish.md`、`reports/lead-answers-2026-12-07.md` |

**→ 结论：GX9 上的"整层关闭"方案，全网空白。** 公开世界里最深的一步是 **G9 的按元素静音**，而它的钩子点（`AVIO_FB_PUBLISH`）在 GX9 固件里**不存在**（§5.4），所以**不能直接搬**。

### 5.2 方向键 / Fn2 / SET 的键位掩码 `0x062191A8`

| 谁 | 内容 | 出处 |
|---|---|---|
| `FuchaZ` | 把它当**事故态探针**：黑屏事故里 `0x062191A8` **全 0**、`0x83F79020` 三路 ADC 全 0 → 判定"键扫描任务没启动，别指望三键兜底" | `README.md §3.1` |
| `hoangphi01` | 走的是**键名表**路线：键名表 `0x045563c4` → 反查出升级三键 `UP+DELETE+MOVIE`、掩码 `0x508` @ `0x41b5de6` | `STATUS.md` |
| `LumiMod` (S5) | 另一个"键闸门"：`0x066BFD22`（postboot2），曾试图 hook、**又 revert 了**（说明该点不稳） | 提交 `bec50ef0` |
| `anthtogs` (G9) | 快门键码 `0x5F`/`0x60` | 提交 `8383228b` |

**→ 结论：`0x062191A8` 作为"键矩阵快照地址"在公开侧只有 FuchaZ 的**只读观测**，**没有任何人公开过它的位定义、也没有人公开过"Fn2/SET/方向键"的掩码表**。`hoangphi01` 的**键名表 `0x045563c4`** 是唯一公开的"键名→掩码"数据来源，**这条最值得我们去核**（我们 `reports/key-input-gx9.md` 应该有对应内容，可交叉验证）。

### 5.3 显示交换漏斗 `0x0480A442` / 等价钩子点

| 检索面 | 结果 |
|---|---|
| 8 组仓库搜索 + 20 个仓库的 README/文档人工检索 | **0 命中** |
| `web_search` "0x0480A442 lumix" | **0 命中** |
| GitHub 代码搜索 | 不可用（401）——这是唯一没覆盖到的面 |
| 公开世界**等价物** | 只有 **G9 的 `AVIO_FB_PUBLISH`**（anthtogs 提交 `bfa76378`，称 "atomic 1-shot" 钩子） |

**→ 结论：`0x0480A442` 这个具体地址是干净的空白。** 但请注意："钩帧发布函数"这个**思路**在 G9 上已公开（`AVIO_FB_PUBLISH`），**思路不独特，地址与 GX9 适配独特**。

### 5.4 GX9 固件里到底有没有 G9 的那套符号（我现场扫的）

方法：对 `out/gx9_dec/*.bin`（35 段解密产物）做 ASCII 字符串扫描（脚本 `out/webfetch/scan_strings.py`）。

| 符号 | G9（anthtogs 用） | **GX9（我们扫到没）** |
|---|---|---|
| `AVIO_FB_PUBLISH` | ✅ | ❌ **没有** |
| `AVIO_WfmForceMute` / `Wfm*` | ✅ | ❌ **没有** |
| `AVIO_PLANE_SetOsdDisplaySource` | — | ✅ `03_program.bin` |
| `AVIO_PLANE_SetGfxDisplaySource` / `SetGfxDisplayArea` | — | ✅ `03_program.bin` |
| `AVIO_PLANE_SetVisibility` / **`GetVisibility`** | — | ✅ `03_program.bin`、`35_focus_selec.bin` |
| `AVIO_PLANE_SetTransparency_Individual` / `Control_PicTransparency` | — | ✅ |
| **`AVIO_PLANE_SetZebraParameters`** | — | ✅ ← 斑马纹/过曝警告的开关 |
| `AVIO_PLANE_DispOverExpWarning` | — | ✅ |
| `AVIO_PLANE_SetPeaking` / `SetPeakingHint` | — | ✅ ← 峰值（对焦辅助）叠层 |
| `AVIO_PLANE_MONL_BufUnder` / `MONT_BufUnder` / `MONT2_BufUnder` | — | ✅ ← **"底层缓冲"三兄弟，疑似"叠在下面的那一层"** |
| `AVIO_PLANE_SET_BLOCK_INIT` / `_HDMI` / `_MOVR` | — | ✅ |
| `SET_OSDDSPMODE` / `SET_OSDPC` / `SET_OSDMD` | — | ✅ ← **OSD 显示模式设置** |
| `SET_OSDMSG` / `SET_OSDMSG_ONE_SHOT` / `CLEAR_OSDMSG` | — | ✅ |
| `OSD_DATA`、`selPlane` | — | ✅ |
| 小写表 `avio_plane_*`（294 个 distinct） | — | ✅ 含 `avio_plane_set_zom_gfx_enable`、`avio_plane_monw_dumpProhibit`、`avio_plane_notice_lcdevf` |
| `eLdVOU_SetZomSource` | — | ✅ |

> ⚠️ **必须说清楚**：`AVIO_PLANE_SetVisibility` / `SetTransparency_Individual` / `SetOsdDisplaySource` 这三个**我们自己早就记过了**（`reports/scout-progress2.md:23,78,228`，2026-12-06），不是我这次新发现。
> **本次新增、我们报告里此前没有的**：`GetVisibility`、`SetZebraParameters`、`MONL/MONT/MONT2_BufUnder`、`SET_OSDDSPMODE`、`SET_OSDPC`、`SET_OSDMD`、`SET_OSDMSG*`/`CLEAR_OSDMSG`、`selPlane`、以及**小写 `avio_plane_*` 表 294 个**。
> 另一条线索：**`35_focus_selec.bin` 里同样集中出现这批大写 `AVIO_PLANE_*` 字符串**——可作为独立锚点做交叉验证（是否同源未验证，**推断**它含一份追踪/日志表）。

### 5.5 UPD 包重建 / 签名 / 公钥替换

| 谁 | 能力 | 关键事实 | 出处 |
|---|---|---|---|
| `iampaulc` | **encMode=1/2 可重打包重签**（43 个 Lumix 机型是 CFW-FULL）；**encMode=3 只读** | Mode2 全套密码学规格 + `buildRev` 版本闸 + MD5 位置；`keys.json` 只收 GM1/GM5 的 encMode3 key | `open-camera-firmware/README.md`、提交 `e0cdb5ba` |
| `FuchaZ` | **公钥替换 + 自建信任链**（GX9 真机） | "信任链：**只认项目签名；官方签名包会被拒**"；"公钥/三键/版本**全部回官方**"（可逆） | `README.md §2`、提交 `ba287739` |
| `FuchaZ` | **清签名包（全 0 签名）实验** | 全零签名 + `0x0153` 包**能弹更新确认**，但**卡 30% 未写入** | 提交 `c334d4a6`、`ba287739` |
| `hoangphi01` | 计划中，未做 | Phase 4 = "write a GX9 SD loader + **patch pubkey + sign** → install from SD" | `STATUS.md` roadmap |
| `doubleloves` | S5M2X 上**任意 flash 写原语** | 与签名链正交（走的是写原语，不是过验签） | 仓库描述 |
| `HBHManagement` | G81 **Safe-Flash-Protokoll** | 刷机安全流程（非 GX9） | 仓库描述 |
| 我们 | 造出 1.54 包并**真机刷成功**（189 B/4 处） | `reports/firmware-delta-1.54.md` | 本机 |

**→ 结论：`encMode=3 + ECDSA` 这个"不可刷"论断被 `iampaulc` 写死，但 `FuchaZ` 已用公钥替换绕过并在真机生效。**
**"签名全 0 是否放行"公开侧答案是：能过到确认页、过不了写入（卡 30%）**——这条把我们的悬案推进了一大步。

---

## 6. 可复用的东西（具体到文件/函数/地址）

| 东西 | 出处（文件/提交） | 我们能不能直接用 |
|---|---|---|
| **UPD Mode2 完整算法**（MT19937 + popcount 奇偶跳索引 + MD5@0x040 + `buildRev`@0x01C 镜像到 `payloadOffset+0x10`/`program+0x802`） | `open-camera-firmware/README.md` §"How Panasonic UPD Mode 2 Works" | **能，直接抄公式**。我们的 GX9 是 encMode3，但**容器外壳/头/MD5/buildRev 的布局应当同族**——用来校验 `kit/UpdImage` 的字段假设 |
| **GX9 分区表事实**：36 分区 = 9 明文 `flg=2` + 27 加密 `flg=3`，v1.51(0x0151) | `lumix-gx9-firmware-tools/README.md` | **能，作为独立校验**（我们数出的段名 loader1-3/program/postboot1-5/eep_* 与之对账） |
| **GX9 `program` 载入 `0x00080000`**（GX80 `0x20000`） | `hoangphi01/STATUS.md` | **能，立刻可对**（我们所有绝对地址的基址假设） |
| **GX9 密钥在 RAM `0x84750000 + 0x2c4`，fingerprint `527bb069…`** | 同上 | **能验证**：如果我们的 `fw/aes5.py` 走的密钥与之同源，fingerprint 应能复现 |
| **启动升级三键 `UP+DELETE+MOVIE`，掩码 `0x508` @ `0x41b5de6`，键名表 `0x045563c4`** | `hoangphi01/STATUS.md` | **能，且高价值**——**键名表 `0x045563c4` 正好能补我们 `reports/key-input-gx9.md` 的位定义** |
| **策略持久化链**：policy `0x03f1801a`(1=accept)、`eep_fix`=bank3、commit `0x04226060`/`0x0426ad9e`、`request_commit 0x0409f4a4`、dirty `0x05ec70d4` | 同上 | **能**，这是"policy 持久化"的另一半地图 |
| **USB 2370 分发器**：postboot5 `0x053fbd16`，`0x9b`/`0x9c` RAM 读写，**无一 opcode 写 flash** | 同上 | **能**，省掉我们再排一遍 |
| **OSD/Gfx framebuffer 是运行期 RAM 指针、`AVIO_PLANE*` 不可 xref**（负面结论） | `hoangphi01/BLUEPRINT.md` | **有用但与我们结论冲突**：我们 `reports/osd-publish.md` 是**靠字符串把函数找到了**（`0x0405F50E`/`0x0405F850`）。→ **推断**：他们只查了"代码里引用了字符串"，没查"日志/追踪表里的字符串常量池"；这条反而证明**我们的 xref 路线比他们强** |
| **GX80 OSD0 `0x0564cd00` / OSD1 `0x059d0d00` / stride `5120`**（GX9 类比用） | 同上 | **能当候选扫描种子** |
| **GX9 LCD/OSD ≈ 720×480** | 同上 | 与我们的 864×480 面板口径**不一致**（我们是实测面板 864×480）→ **推断**：720×480 是 OSD 层的逻辑分辨率，864×480 是 LCD 物理分辨率。**值得实测确认** |
| **G9 的 `AVIO_FB_PUBLISH` 一次性原子钩子**（"atomic 1-shot"） | `anthtogs` 提交 `bfa76378` | **思路可借，符号在 GX9 不存在**。但它证明"钩帧发布 + 一次性"是可落地的范式 |
| **按元素静音 OSD**：`AVIO_WfmForceMute` | `anthtogs` 提交 `7cace6db` | 同上：GX9 无同名，但 `AVIO_PLANE_SetPeaking`/`SetZebraParameters`/`DispOverExpWarning` 是 GX9 侧的**同类元素级开关**——**这是我们做"部分关 OSD"最短的路** |
| **13 锚点 + 19 个 RAM 半字的最小改法** | `LumiMod/LumixTool` README | **能借方法论**（我们已有"189 B/4 处"，可互证） |
| **救回卡做法**（从官方固件造 recovery card） | `LumiMod` 提交 `6277a467` | **能**，与我们 `reports/recovery.md` 互补 |
| **OSD CLUT 双分区镜像**（`program+0xF600` ↔ `eep_fix+0x4600`，开机覆写 `0x7790B000`）+ `(Y<<8)|(Cb4<<4)|Cr4` 有符号 4-bit | `open-camera-firmware/README.md` | **能验证**：我们是 `eep_fix`/CLUT 路线的，这条**正好解释"改调色板为什么要在两个分区同时改"**（TZ6 结论，GX9 需实测） |
| **NOVA 上游源码**（GX80 完整 UI/LUT/installer） | `frxncyyy/nova` | 我们本机 `repo/` 已是它，**继续用**；但**链接要改** |
| **GX9 14 份 developer 文档**（`GX9-HOOKS.md` / `GX9-RUNTIME-INJECT.md` / `ENGINEERING-NOTES.md` 48 KB） | `hoangphi01/GX9-nova` | **下一轮必读**，尤其 `GX9-HOOKS.md` |

---

## 7. 明确的空白（全网都还没有公开方案）

> 判定口径见 §1：GitHub 代码搜索不可用，以下空白是"**仓库/文档/提交/网页层面查不到**"，不是"绝对不存在"。

1. **GX9 上关闭 OSD / UI 硬件叠层的方案 —— 完全空白**
   公开侧最深只到 G9 的**按元素静音**（波形、音频条）。**整层关闭（`AVIO_PLANE_SetVisibility` / `SET_OSDDSPMODE` 这一层）没有任何人写过**，连"这两个函数地址是多少"都没人公开。我们的 `SetOsdDisplaySource=0x0405F50E` / `SetGfxDisplaySource=0x0405F850` 已是公开世界最强的定位。
2. **显示交换漏斗 `0x0480A442` —— 0 命中**
   仓库、文档、提交、web 搜索全部无。**只有我们**。
3. **`GX9LDR.BIN` 这个名字和 `GXLD` 魔数 —— 0 命中**
   （`GX80LDR.BIN` 是 NOVA 公开的，`GX9LDR` 是我们的命名。）
4. **`0x062191A8` 的位定义 —— 空白**
   只有 FuchaZ 的"事故态全 0"观测；**没有位表、没有 Fn2/SET/方向键掩码**。谁公开了键名表 `0x045563c4` 的内容？——`hoangphi01` 只说了"用它确认三键"，**没贴表**。
5. **GX9 上的"每帧发布"钩子 —— 空白，而且我们自己已经证否**
   `reports/osd-publish.md`：全固件只有 3 个调用点，**没有每帧循环调用**。公开侧没人碰过这个问题（他们连"有没有每帧"都没问）。
6. **GX9 的 encMode=3 密钥 —— 公开侧明确没有**
   `iampaulc` 的 `keys.json` 只有 GM1/GM5；GX9 被列为 Read-Only。**`hoangphi01` 有，但明确写在 `keys/gx9_content_key.txt`（git-ignored，不提交）**。→ 公开世界里**没有** GX9 密钥。
7. **GX9 的四核 icache 一致性 —— 空白且致命**
   FuchaZ 标注 `0x843269A0` **只失效本核**，是他们"最大未解风险"；公开侧**无人**解决多核 I-cache 同步。
8. **"签名全 0 是否放行"的定论 —— 半空白**
   公开只有"能弹确认 + 卡 30%"，**没有成功案例**。FuchaZ 自己写"未定论"。

---

## 8. 我们现在的独特性判断

### 8.1 我们独有（公开侧查不到，或只有我们有真机结果）

| 我们的东西 | 独特性 | 依据 |
|---|---|---|
| **GX9 上"一次性闪存钩子 + 卡载荷"真机跑通** | **独有**。FuchaZ 有 `0x8407D030` 但**本机未刷**（README 自述）；hoangphi **卡在 delivery**；NOVA 上游只有 GX80 | `FuchaZ/README §2`、`hoangphi/STATUS.md` |
| **显示接管（钩 `0x0480A442`，864×480 全屏，退出还 4 字节 + 清 I-cache）** | **独有**。公开侧连这个地址都没有；G9 的等价物不适用 GX9 | §5.3、§5.4 |
| **中文 UI + 逐字号字形打包（逐像素 0 差异）** | **独有**。所有对手都是英文 UI | 我们 README |
| **改值持久化到卡（`NOVAUI.CFG`）+ 4 页 + 强调色** | **独有**（NOVA 上游的 UX 是触摸 tile，我们是行选+确认） | 我们 README |
| **`0x0407D030 → stub → 152 B` 且整包只差 189 B/4 处** | **曾独有，今天被追平**：FuchaZ `350c76f9`「造对方同款最小改动（4 处/189 B）」 | FuchaZ 提交 |
| **`AVIO_PLANE` 字符串 xref 方法论（找得到 `0x0405F50E`/`0x0405F850` + 3 个调用点）** | **我们领先**：hoangphi 断言"不可 xref"直接放弃 | `osd-publish.md` vs `BLUEPRINT.md` |

### 8.2 我们 **不** 独特（别对外宣称是首创）

1. **"SD 卡载荷 + 一次性改固件"这个架构本身是 NOVA 的**（`GX80LDR.BIN` + "slightly modified Panasonic firmware"，`frxncyyy/nova` README 白纸黑字）。我们只是**第一个把它搬到 GX9**。
2. **"钩帧发布/交换函数"的思路**在 G9 上已公开（`anthtogs` 的 `AVIO_FB_PUBLISH`）。我们独特的是**GX9 的具体地址与适配**，不是思路。
3. **"最小字节改动 + 锚点校验"** 的工程风格 `LumiMod`（13 锚点/19 半字）早就公开了。
4. **"publickey 替换 + 自建信任链"** 是 FuchaZ 已经做成并公开声明的，我们没做（我们是单点 bl 改）。
5. **"纯 RAM、断电即恢复"** 是 2026-12 这个赛道的**通用口号**（`anthtogs`、`LumiMod`、`wlxz-v/*`、`d3n3m4` 全都这么写），**不构成差异化**。

### 8.3 三条最该立刻做的事（按性价比）

1. **改链接**：`niuiic/nova` → `frxncyyy/nova`（§2.1）。现在的对外文档是**死链**。
2. **读 `hoangphi01` 的 `GX9-HOOKS.md` + `GX9-RUNTIME-INJECT.md` + `ENGINEERING-NOTES.md`**：他们花了两天把 USB/策略/键表全摸了一遍，**我们可能重复劳动**；尤其**键名表 `0x045563c4`** 能直接补我们的键位掩码空白。
3. **确认 `angelevil-code/gx9-nova-menu` 的公开是否是预期**：它现在公开了我们的 `0x0407D030`、`0x0480A442`、`GX9LDR.BIN` 契约、以及 `reports/recovery.md`。如果这是有意开源——很好，**但要注意 FuchaZ/hoangphi 会立刻看到并复刻**（FuchaZ 今天已经在复刻 189 B 了）。

---

## 9. 附录：本次落盘的原始文件

全部在 `out/webfetch/`（临时目录，未改动任何既有文件）：

```
s_lumix_updated.json  s_lumix_created.json  s_gx9.json  s_gx85.json  s_gx80.json
s_lumix_firmware.json s_nova_lumix.json  s_lumix_reverse.json  s_panasonic_firmware_hack.json
s_user_niuiic.json    s_user_hoangphi01.json
c_FuchaZ_gx9-firmware-lab.json  c_frxncyyy_nova.json  c_iampaulc_open-camera-firmware.json
c_doubleloves_lumix-s5m2x-research.json  c_LumiMod_LumixTool.json  c_anthtogs_lumix-g9-ram-unlocker.json
t_hoangphi01_GX9-nova.json  t_doubleloves_lumix-s5m2x-research.json  t_iampaulc_open-camera-firmware.json
r_hoangphi.json
raw/  ← 13 份 README/文档原文（A_…、B_…、C_…、D_…、E_…、F_…、G_…、H_…、I_…、J_…、K_…、L_…、Y_…）
raw/Y_STATUS.md  raw/Y_DIARY.md  raw/Y_LESSONS.md  raw/developer_docs_{BLUEPRINT,GX9-ARCHITECTURE,GX9-MVP,GX9-SERVICE-MODE}.md
raw/G_445_disp.md
gh.py  scan_strings.py
```

**未做的事（受限于工具）**：
- GitHub 代码搜索（401）——无法做全站字面量搜索
- grep.app（429 Vercel challenge）——需要开浏览器过验证
- 未 clone 任何仓库（遵守规则），全部走 API + raw
- `hoangphi01` 的 `GX9-HOOKS.md`、`anthtogs` 的 `docs/ARCHITECTURE.md`、`LumiMod` 的 `docs/S5_V29_FINDINGS` 未细读（下一轮）

---

# 10. 追加核实（lead 三问 · 2026-12-08 晚）

> 本节优先级高于前文：**§10.1 / §10.2 / §10.3 的一手证据推翻了前文的若干推断，以本节为准。**

## 10.1 官方固件身份：两个数字都对，是「zip」与「zip 里的 bin」——我们**不是** dump

### 10.1.1 Panasonic 官方下载页原文（一手）

出处：<https://av.jpn.support.panasonic.com/support/global/cs/dsc/download/fts/dl/gx9.html>

| 官方页面字段 | 官方值 |
|---|---|
| Downloaded File Name | **`GX9__V15.zip`** |
| **File Size** | **100,196,752 bytes** |
| Compression Format | **ZIP** |
| Extracted File Name | **`GX9__V15.bin`** |
| Date / Version | **Jul. 21, 2020 / Ver.1.5** |
| 历史版本 | Ver.1.1 (Apr. 23, 2018) · 1.2 (Oct. 23, 2018) · 1.3 (Dec. 20, 2018) · 1.4 (Jul. 9, 2019) · **1.5 (Jul. 21, 2020)** |

### 10.1.2 我们手里的两个文件，正好对上官方那两个数字

| 本地文件 | 字节数 | 对谁 | 证据 |
|---|---|---|---|
| `fw/GX9__V15.zip` | **100,196,752** | **= 官方页面 "File Size"（逐字节相等）** | `ls -l`；sha256 `6e26fb00…` |
| └ 内含唯一 entry `GX9__V15.bin` | uncompressed **102,538,240**，compressed 100,196,630 | = 官方 "Extracted File Name" | `zipfile.ZipInfo` |
| `fw/GX9__V15.bin` | **102,538,240** = `0x61C9C00` | = 上面那个 entry 解开后的文件 | sha256 `c08354c9…` |

**决定性校验（本次新做）**：zip entry 的 CRC32 = `0x7C4B2DF4`，本地 bin 现算 CRC32 = **`0x7C4B2DF4`** → **完全一致**。
→ 我们这份 102,538,240 B 的镜像**就是从官方 zip 里解出来的那一个文件**，逐字节相同。**不是设备 dump。**

佐证：`reports/upd-format.md:29` 本来就这么记的——
`fw/GX9__V15.bin | 102,538,240 B = 0x61C9C00 | c08354c9… | MC282 | 0x0151（BCD 1.5.1；官网标 Ver.1.5）`。

### 10.1.3 `0x0151` 到底是什么（本次做了跨机型实测）

读各机型 UPD 头 `0x01C..0x01F`（`0x01C` 与 `0x01E` 两半，取自 `reports/upd-format.md:70`），实测：

| 机型 | 官方版本号（Panasonic 页面） | 头 `0x01C` | 头 `0x01E` |
|---|---|---|---|
| DMC-GX8 | Ver.2.2 | `0x0220` | `0x0220` |
| DMC-GX80 | Ver.1.3 | `0x0130` | `0x0130` |
| **DC-GX9** | **Ver.1.5** | **`0x0151`** | **`0x0151`** |
| GM1 / GM5 | Ver.1.1 | 本地文件缺失（`nova-work/gm1|gm5/*.bin` 不在盘上），**未获取到** | — |

**事实**：
1. 该字段是 **BCD**，`0x0151` 读作 **1.5.1**、`0x0130` 读作 1.3.0、`0x0220` 读作 2.2.0。
2. **Panasonic 只把这一版叫 "Ver.1.5"，官方版本历史里没有 1.51、也没有 1.5.1 这个对外名称。**
3. GX8/GX80 的末位是 `0`，**只有 GX9 是 `1`**。

**因此（分两说，不合并）**：
- 「**`0x0151` = 1.5.1 的内部编码**」——**事实**（BCD 直读）。
- 「**存在官方 1.51 版本**」——**不成立**（官方页面只有 Ver.1.5）。
- 末位 `1` 的含义有**两种可能的读法**，目前**无法判定**（标**推断**）：
  (a) 同一 Ver.1.5 的**第一次重打包/修订**（Panasonic 换过下载文件但没改版本名）；
  (b) 非公共版本位的内部 build 计数。
  → 对外表述建议：**"官方 Ver.1.5（2020-07-21），内部版本字 0x0151（BCD 1.5.1）"**；**不要说"官方 1.51"**。
  → 旁证：`iampaulc` 也把它读成 "v1.51 (0x0151)"（`lumix-gx9-firmware-tools/README.md`），说明"读成 1.51"是**社区惯例**，不是官方命名。

### 10.1.4 结论

> **我们这份 102,538,240 B 就是官方下载包的载荷，不是设备 dump。**
> 「100,196,752」和「102,538,240」**不矛盾**：前者是 **zip**，后者是 **zip 里的 bin**；两个数字都能在 Panasonic 官方页面逐字对上。
> 「0x0151」是**内部版本字（BCD 1.5.1）**；官方对外只叫 **Ver.1.5**；**没有官方 "1.51" 这个版本名**。

---

## 10.2 `niuiic/nova` vs `frxncyyy/nova`：**不是 fork 关系，也无法证明有血缘**

### 10.2.1 GitHub API 一手结果

出处：`GET https://api.github.com/repos/frxncyyy/nova`（HTTP 200）
`GET https://api.github.com/repos/frxncyyy/nova/releases/latest`（HTTP 200）

| 字段 | 值 |
|---|---|
| `full_name` | `frxncyyy/nova` |
| `fork` | **`false`** |
| `parent` / `source` | **`null` / `null`** |
| `created_at` | **2026-11-21T09:34:06Z** |
| `pushed_at` | 2026-12-02T16:54:43Z |
| `default_branch` | `main` |
| `stargazers_count` / `forks_count` | **86** / **13** |
| `open_issues_count` / `subscribers` | 18 / 7 |
| `size` | 6774 KB |
| `homepage` | <https://frxncyyy.github.io/nova/> |
| `license` | **`NOASSERTION`（GitHub 显示 "Other"）** |
| **latest release** | **`v1.0.0` "NOVA 1.0.0"**，`published_at` **2026-12-02T15:46:37Z**，非 prerelease |

`v1.0.0` 的 12 个 asset：`NOVA-1.0.0.zip`、`NOVA-1.0.0.zip.sha256`、`NOVA-Installer-1.0.0-{linux-x64.tar.gz, macos-arm64.zip, macos-x64.zip, windows-x64.zip}`、`NOVA-Webcam-1.0.0-{同四平台}`、`SHA256SUMS`、`SHA256SUMS-webcam`。

Release 正文首行：*"Film simulations, Real-Time LUTs, V-Log L, cinema video modes, S9-style menu and a 1080p USB webcam for the **Panasonic Lumix DMC-GX80 / GX85 / GX7 Mark II** (firmware **1.2** and **1.3**)."*

### 10.2.2 `niuiic/nova` 的状态

| 检查 | 结果 |
|---|---|
| `raw.githubusercontent.com/niuiic/nova/main/README.md` | **404** |
| `search/repositories?q=user:niuiic` → 45 个仓库 | **没有 nova**（全是 neovim/Lua/TS 插件） |
| `GET /repos/niuiic/nova` | **未获取到**（HTTP **403 rate limit exceeded**，core 配额用尽） |
| `frxncyyy/nova` 的 `parent` | **null** → 若它曾是 niuiic/nova 的 fork，parent 本应指向（即使父仓被删也会留 id），**但为 null** |

### 10.2.3 结论（分清事实与推断）

- **事实**：`frxncyyy/nova` **`fork=false`、`parent=null`**，即**不是**用 GitHub fork 按钮建的，**API 层面没有任何指向 `niuiic/nova` 的血缘字段**。
- **事实**：`frxncyyy/nova` 的提交历史**从 2026-11-21 才开始**，首个提交是 `3145bec9`"Add NOVA source, generators, simulator, tests and developer tools"，之后 `f54484e4` installer、`e17bdb4e` README、`385391e9` 网站、`a9cc1b0e`(11-24) Native Installer/Webcam。**没有更早历史**。
- **推断**：这是一次**"把源码重新推到一个新仓库"**（重推/迁仓），而不是 fork；`niuiic/nova` 已删或转私有。**"谁才是正统 NOVA"在 API 上无法证明，只能靠内容一致（描述、站点、致谢 flwrgirl）判断。**
- **对我们直接有用的**：`frxncyyy/nova` 是**当前的活跃主仓**（有 release、有网站、有 86★、有 18 个 open issue），`hoangphi01/GX9-nova` 的 `parent` 也指向它。**文档链接应改指向它**（§2.1 的判断成立，但"换 owner"的说法应降级为"来源不可考，当前主仓是它"）。
- **license**：GitHub API 只给 `NOASSERTION`；仓库 `LICENSE` 与官网页脚均写 **MIT + Commons Clause（禁止销售）**。引用时**不要写成纯 MIT**。

---

## 10.3 两条路确认：**SD 更新（刷机）** vs **USB 服务模式（只读/内存）**

### 10.3.1 SD 更新 = 开机 →**进回放模式**（不是"上电时按住"）

**官方原文**（<https://av.jpn.support.panasonic.com/support/global/cs/dsc/download/fts/step2.html>）：

1. 关机 → 插满电电池 → 插入已放好 `.bin` 的 SD 卡
2. **Turn on the power switch**
3. **「Set to Playback mode」** ← **就是这一步**
4. "PLEASE WAIT" → Screen 1（更新确认页）
5. 光标 **←（LEFT）** 选 "Yes" → 按 **MENU/SET** → 开始刷（约 2–3 分钟）

准备步骤（<https://av.jpn.support.panasonic.com/support/global/cs/dsc/download/fts/step1.html>）：卡要**用本机格式化**，`.bin` 放**根目录**，**卡上只能有 1 个固件文件**（放 2 个以上会失败）。

**NOVA 的说法一致**（<https://frxncyyy.github.io/nova/install.html>）：
> "you pick the SD card from a list, **put it in the camera, press PLAYBACK**, tick the box, press _Start the update_, then choose **Yes** on the camera."

**判定**：lead 的说法「**SD 更新 = 开机后单按 `PLAYBACK`**」**基本正确，但要精确化为**：
> 把卡插好 → **开机** → **按一下 PLAYBACK 进回放模式** → 才出更新确认页。
> **不是**"上电瞬间按住 PLAYBACK"（那是服务模式三键里的一环，见 §10.3.2）。

### 10.3.2 USB 服务模式 = `P` 档 + **PLAYBACK + AF/AE LOCK + RIGHT(→)** 上电

**NOVA 官方文档原文**（<https://frxncyyy.github.io/nova/install.html>，`docs/region-unlock.md` 第 12–15、22–24、44–50 行）：

> "camera off, mode dial on **P**, hold **PLAYBACK + AF/AE LOCK + RIGHT arrow** while switching on"
> "on a stock retail camera, Panasonic **hides the USB service interface** (`04da:2370`) unless you hold PLAYBACK + AF/AE LOCK + RIGHT **every time** you switch the camera on"

**三源交叉验证**：

| 来源 | 组合 | 备注 |
|---|---|---|
| **NOVA 官方**（install.html / region-unlock.md） | 关机、**P 档**、按 **PLAYBACK + AF/AE LOCK + RIGHT(→)** 上电 | 最具体，含档位与方向键 |
| `anthtogs/lumix-g9-ram-unlocker` README | "Hold **Playback (▶) + AF/AE LOCK** while turning the camera **ON**" | 未提 P 档/方向键 |
| `LumiMod/LumixTool` README | 关机，按 **回放键(▶) + `AF-ON`** 再开机，设备管理器出现 `04DA:2370` | S5 上该键叫 AF-ON |
| `hoangphi01/GX9-nova` STATUS.md | `Playback + AF/AE LOCK + UP`，**P 档**，枚举 `04da:2370` | 写的是 **UP**，与 NOVA 的 **RIGHT** 不一致 |

**判定**：lead 的说法「`PLAYBACK + AF/AE LOCK + →`，P 档关机按住再开机」**被 NOVA 官方文档逐字证实**。
`hoangphi01` 的 "UP" **推断**是笔误（同代机型上 RIGHT 才是区域解锁/服务模式的第三键）；**建议实机验一次 RIGHT vs UP**——这直接决定我们救回时该按哪个。

### 10.3.3 服务模式里**能**做什么、**不能**做什么

**能**（`hoangphi01/STATUS.md`，他们在真机上跑了 `04da:2370` live trace 并反了 postboot5 分发器 `0x053fbd16`）：

| 操作 | opcode | 范围 |
|---|---|---|
| 任意 **RAM 读/写** | `0x9b` / `0x9c` | ✅ 真机验证（R2 阶段 "RAM writes work (`0x9c`)"） |
| bank 读/写 | `0x35` / `0x34` | ✅ 但**只到 RAM 镜像**，不落 flash |
| 块读 | — | ✅ |
| 状态查询 | ~60 个 op | ✅ |

**不能**（同一出处，原文）：

- "**No opcode writes flash, commits a bank, or calls an arbitrary address.**"
- postboot5 的 NOR flash 例程在 `0x053fd8a2` 是个**孤儿岛**——"nothing invokes it"，live 路径对 program/erase **只回状态**；
- 真正写 flash 的是 `program` **自己内部**的 save/commit 路径 `0x041ffdbe`，**USB 够不到**；
- 结论原文："**every avenue for a USB-reachable persistent write is exhausted and negative.** A `0x9c`-only bootstrap cannot cause any flash write."

**另一条硬限制**（同一出处，对我们很致命）：
> "**service mode keeps the imaging pipeline idle**, so a RAM-injected hook never fires; and leaving service mode is a power cycle that wipes RAM."

**判定**：
> **USB 服务模式 = 「内存通道」**（读/写 RAM、读 bank、状态查询），**没有任何公开证据表明它能写 flash / 提交 bank / 执行任意地址**。
> **刷机只有一条路：SD 更新（回放模式）**，且包必须过签名闸。服务模式的价值是**读密钥/读状态/注入 RAM**，不是刷机，**也不是稳定的载荷运行环境**。

### 10.3.4 公开的 `04da:2370` 客户端（谁在做）

| 项目 | 形态 | 出处 |
|---|---|---|
| **NOVA Installer** | 官方 installer，用 `0x9b/0x9c`；`installer/project/gx80_policy_probe.py` | <https://github.com/frxncyyy/nova> |
| `anthtogs/lumix-g9-ram-unlocker` | **WebUSB**（浏览器直连）+ macOS + Windows + Android APK | <https://github.com/anthtogs/lumix-g9-ram-unlocker> |
| `LumiMod/LumixTool` | Windows/Android/macOS(IOKit)，含**一键装 WinUSB/Zadig** 引导 | <https://github.com/LumiMod/LumixTool> |
| `kajeagentspi/gh7-unlocker` | 纯 Python 3，DRAM patcher（GH7 1.8） | <https://github.com/kajeagentspi/gh7-unlocker> |
| `hoangphi01/GX9-nova` | `developer/tools/gx9/gx9_findkey.py`、`g97 lumix_native.py` | <https://github.com/hoangphi01/GX9-nova> |
| `flickering-star/lumix-firmware-research` | GM1/GM5 service USB 协议 | <https://github.com/flickering-star/lumix-firmware-research> |

**共性**：VID:PID 都是 **`04DA:2370`**，vendor class **ff/a0/b0**，Windows 侧一律 **Zadig→WinUSB**，macOS 用 IOKit 免驱。**协议没有公开规范文档，全是各家自己 RE 出来的同一套 opcode。**

### 10.3.5 ⚠️ 救回通道的重大发现：**region unlock 能让 `04da:2370` 常驻**

出处：<https://github.com/frxncyyy/nova/blob/main/docs/region-unlock.md>（原文，2026-12-02 版）

> "**Plug-and-play USB (`04da:2370`):** on a stock retail camera, Panasonic hides the USB service interface unless you hold PLAYBACK + AF/AE LOCK + RIGHT every time you switch the camera on. **After the region unlock, `04da:2370` is available on every normal power-on**"

**怎么开**（原文步骤）：

1. 关机、**P 档** → 按住 **PLAYBACK + AF/AE LOCK + RIGHT** 上电 → 松开（= 临时服务模式）
2. 按 **PLAYBACK** 进回放 → 同时按住 **AF/AE LOCK + UP** → **保持按住关机**
3. 屏幕闪一下黄色 **`!`** → 区域锁已解除
4. 之后**每次正常开机**都有 `04da:2370`

**副作用（原文）**：关机时不再显示 `LUMIX` 标志而是闪黄色 `!`；Setup 菜单底部多出 **`ROM BACKUP`** 项；PAL 机身解锁 **30p/60p**；日版机身解锁全部菜单语言。

**怎么退回**（原文）：P 档开机 → 按住 **MENU/SET + RIGHT** 关机 → 出现 **INITIAL SETTINGS** 选区码界面 → 选回原区域。选区会**恢复出厂设置并重新隐藏 `04da:2370`**。

**⛔ 官方文档点名的高危操作（原文）**：
> "**Do not hold Fn1 + Fn2 at power-on.** That enters Panasonic's factory adjustment sequencer, **which writes calibration EEPROM** and is meant for factory jigs only."
> "Leave `Setup → ROM BACKUP` alone … **Never run `SDALL→DSC`, `ADJFLAG`, or `WBADJ`**."（`DSC→SD` 才是只读设置导出）

**对我们的意义（分事实/推断）**：

- **事实**：`04da:2370` 的可见性由一个**持久化的 initial-settings 区域标志**决定，而**不是**按键组合本身；按键组合只是"临时解锁"。
- **推断（高价值，需实测）**：FuchaZ 记录的事故态是 **`0x062191A8` 全 0、键扫描任务没启动、三键失效**（§4.2）。但 `04da:2370` 的常驻是**标志位**、不依赖键扫描——**所以 region unlock 过之后，即使黑屏到按键全失效，USB 服务接口仍有可能枚举**。这是目前唯一一个**不依赖按键**的救回假设。
- **代价（必须由 lead 决策）**：region unlock **会持久写 initial-settings 区**，与我们"运行时只写 RAM、绝不碰 EEPROM/持久区"的红线**直接冲突**。它改的不是固件、不做签名，但**是持久状态改动**，且官方文档明说选区会清设置。
- **附带的第二个价值**：`ROM BACKUP → DSC→SD` 是**官方菜单里就有的只读设置导出**，可作为我们拿 EEPROM 快照的**免提权通道**（前提：只碰 `DSC→SD`）。

### 10.3.6 两条路的对照（一句话版）

| | **SD 更新** | **USB 服务模式 `04da:2370`** |
|---|---|---|
| 触发 | 卡插好 → **开机 → 按 PLAYBACK 进回放** → 确认页 | 关机 **P 档** + **PLAYBACK+AF/AE LOCK+RIGHT** 上电（或 region-unlock 后**免按键**） |
| 能干什么 | **刷固件**（唯一刷机通道），约 2–3 分钟 | **读写 RAM**、读 bank、状态查询；**不能写 flash** |
| 需要什么 | 过签名闸的 `*.bin` 放卡根 | 无需签名，但**只在 RAM 生效，断电即失** |
| 救回价值 | **有**（回滚官方包 = 唯一恢复手段） | **有**（读密钥/读状态/判活），但**不是刷机** |
| 载荷能否长期跑 | ✅ 一次性钩子装进 flash 后，卡载荷每次开机跑 | ❌ imaging pipeline idle，注入的钩子不触发 |

---

## 10.4 对前文的修正（以本节为准）

| 前文位置 | 原表述 | 修正后 |
|---|---|---|
| §0-3 / §2.1 | "NOVA 换了 owner（转移或重建）" | **`frxncyyy/nova` 的 `fork=false` / `parent=null`，提交史从 2026-11-21 起**；`niuiic/nova` 404。**血缘无法证明**，只能说"当前主仓是 frxncyyy/nova" |
| §2.1 | 只说了 404 | 补：`user:niuiic` 45 仓无 nova；`/repos/niuiic/nova` 因 core 配额用尽**未获取到**（403） |
| §3 表注 | — | 补：`frxncyyy/nova` **有正式 release `v1.0.0`（2026-12-02）**，license 为 `NOASSERTION`/MIT+Commons Clause |
| §5.5 / §7 | "官方固件 1.5 / 1.51" 混用 | **官方只有 Ver.1.5（2020-07-21）**；`0x0151` 是内部 BCD 版本字；**没有官方 1.51** |
| §1 限制 | — | 补：**core API 配额在 §10.2 之后用尽（403）**，后续 GitHub API 调用不可用；raw 文件仍可拉 |

