# NOVA-GX9 前人成果侦察报告（prior art）

- 侦察时间：2026-12-05
- 侦察范围：Lumix/Venus 逆向、同代机型符号产物、跨品牌二进制匹配方法论、社区一手帖、工具链
- 方法：GitHub API（repos/commits/contents）+ codeload tarball 下载到 `nova-work/` + 对本地 `out/gx9_dec/` 做离线地址验证 + 网站全文抓取
- 本地分析目录：`nova-work/lumix-firmware-research-main/`、`nova-work/lumix-g9-firmware-main/`、`nova-work/open-camera-firmware-main/`、`nova-work/wonder-lantern-z30-main/`、`nova-work/ghidriff-main/`
- **未改动** `fw/`、`out/gx9_dec/`、`secrets/`（只读打开）

> 结论先行：**没有发现任何人发布过可用的 GX9（DC-GX9 / GX7MK3）mod，也没有完整的 GX9 符号表公开。**
> 但 `flickering-star/lumix-firmware-research` 在 2026-11-09 发布了**GX9 命名函数地址（部分）**，我们已用本地 V15 明文逐条验证（见 §0.2）；这是目前最接近"别人已经做过"的东西，已单独写 `reports/urgent-gx9-lead.md`。

---

## §0 两个前置事实（本报告的地基）

### 0.1 GX9 明文里没有可直接读的主程序符号表（负面结论，省时间用）

对 `out/gx9_dec/03_program.bin`（9,895,936 B，链接基址 `0x03e80000`）做了 code-pointer/name-pointer 成对扫描：

- `03_program.bin`：只命中 `47 70 47 70 ...`（即 `bx lr` 填充）被误读成 `"GpGpGp…"`，**不是符号表**。
- `05_postboot1.bin`：存在**明文导出表**，8 字节一项 `{code_ptr, name_ptr}`，位于 `0x04bc42xx` 起，名称串在 `0x04b4c39b` 附近（`eglBindAPI`、`eglQueryFrameDMP`、`eglCreateWindowSurface` …）。
- `06_postboot2.bin`：命中 `co64/stsz/ctts` 等 MP4 box 名，是媒体容器表，不是符号。

**含义**：`program_code` 的 261 个地址别指望在 GX9 明文里"查名字"。主程序是 stripped；图形库（postboot1）是带名导出的。要做映射只能走 §1 的二进制匹配路线。

### 0.2 已核实：lfr 公布的 GX9 地址在我们的 V15 副本上有效

用 `out/gx9_dec/03_program.bin`（base `0x03e80000`）逐条验证 `lumix-firmware-research` 文档里的 GX9 1.4 地址：

| 地址 | 文档角色 | 我们 V15 副本的实际字节 | 判定 |
|---|---|---|---|
| `0x03f1801a` | 更新策略半字 | `0x0000` | ✅ 与文档"官方镜像为 0"一致 |
| `0x040ebb49` | 原生路径解析器 | `b500 244a f202 4528` | ✅ 合法 Thumb 序言 `push {lr}` |
| `0x0409a0a5` | 原生 open | `e9ff 4f81 b093 460c` | ✅ 合法 Thumb-2 |
| `0x03fef621` | 原生 read | `e9ff 4f83 b09b 465f` | ✅ 合法 Thumb-2 |
| `0x04098137` | 原生 close | `e9f3 4f81 b007 464f` | ✅ 合法 Thumb-2 |
| `0x04014f80` | updater 编排入口 | `2d e9 f3 4f` = `push.w {r0-r11,lr}` | ✅ |
| `0x0402b82a` | 椭圆曲线验签 | `70 b5 ba b0` = `push {r4-r6,lr}; sub sp,#0xe8` | ✅ |
| `0x047f6d9d` | `eglGetDisplay` | 超出 `03_program.bin` 末尾（`0x047f0000`） | ⚠️ 在 postboot1，非 program |

复核命令（可重跑）：

```bash
cd nova-gx9 && python - <<'EOF'
import struct
d=open('out/gx9_dec/03_program.bin','rb').read(); B=0x03e80000
for a in (0x03f1801a,0x040ebb49,0x0409a0a5,0x03fef621,0x04098137,0x04014f80,0x0402b82a):
    print(hex(a), d[a-B:a-B+8].hex(' '))
EOF
```

**含义**：lfr 的 GX9 地址表不是纸上谈兵，1.4→1.5 也没有把这些入口挪走。可以直接拿来当锚点。

---

## §1 【A 类】能直接用的

### A1. `flwrgirl/lumix-g9-firmware` — G9 的 Ghidra 种子+批量导出流水线（最该抄的工程件）

- URL：https://github.com/flwrgirl/lumix-g9-firmware ｜ 文档：https://github.com/flwrgirl/lumix-g9-firmware/blob/main/docs/ghidra.md
- 10★，最后 push 2026-11-11，126 KB
- 事实（已下载 `nova-work/lumix-g9-firmware-main/`）：Ghidra 12.2 + JDK 25 + `ARM:LE:32:v7`，主程序基址 **`0x060A0000`**，`loader3` 基址 `0x00000000`；`tools/ghidra/` 下有 5 个脚本：
  - `G9SeedProgram.java` / `G9SeedLoader.java`：标出启动/中断入口，把已知字面量池标成 data
  - `G9ExportLoader.java`：导出 **C 伪代码 + 原生汇编 listing + 函数表 + 摘要**
  - `G9PackProgram.java`：把已保存的 domain 导出成便携 `.gzf`（注意：在活动事务里导出会失败，必须 `-readOnly -noanalysis` 二次跑）
  - `G9RetryFunction.java`：对超时函数单独重跑
- 实测产出（仓库 `docs/ghidra.md` 记录）：主程序识别 **24,628 个函数**，导出 24,627 份 C 文本，832 份带 warning
- **我们能怎么用**：这是"把一部 Lumix 主程序变成 2.4 万份可比对 C"的现成模板。照抄命令，只换三处：

```bash
ghidra/support/analyzeHeadless.bat local/ghidra-projects GX9-program \
  -import out/gx9_dec/03_program.bin -loader BinaryLoader \
  -loader-baseAddr 0x03e80000 -processor ARM:LE:32:v7 -cspec default \
  -analysisTimeoutPerFile 600 -scriptPath <copy of G9 tools/ghidra> \
  -preScript GX9SeedProgram.java \
  -postScript G9ExportLoader.java local/gx9-program-analysis program
```

  `GX9SeedProgram.java` 由 `G9SeedProgram.java` 改：入口换成我们已知的 `03_program` 启动桩 + §0.2 的 6 个已验证入口当种子。之后 GX80 的 C 与 GX9 的 C 做文本/图相似度匹配，比字节匹配稳得多。

### A2. `flickering-star/lumix-firmware-research` — GX9 已验证地址表 + 26,938 内核符号 + 更新验签旁路

- URL：https://github.com/flickering-star/lumix-firmware-research ｜ 11★，push 2026-11-29（GX9 内容 commit 日期 **2026-11-09**）
- 这是任务清单里"已知"的那个库，但**你本地 `nova-work/lfr` 并不存在**，且它的 GX9 文档/工具是 11-09 才发的。已下载 `nova-work/lumix-firmware-research-main/`。
- 可直接引用的产物：
  - `docs/gx9-firmware-decryption.md`：GX9 **1.4 与 1.5 全部 35 个非空组件**解密、RAM 里 `0x8d0284` 的 16 字节 key、10 个 RAM 组件与 1.4 逐字节吻合；还给了 1.4 的镜像镜像站（Panasonic 官方 1.4 已 404）
  - `docs/gx9-update-authentication.md`：**签名覆盖范围**（文件 `0x2a0` 起 `0x4c + 36×0x5c = 3388` 字节）、P-256 公钥点、验签调用链（`0x040275da` 哈希 → `0x0402784a` → `0x0402af82` → `0x0402b82a`）、**旁路候选**：把 `0x03f1801a` 半字改成 1，改过的目录在模拟器里就能不调 ECDSA 进入下一阶段
  - `docs/gx9-lumimod-reference.md`：GX9 1.5 的原生文件 API 表（见 §0.2）+ 126 个图形导出 → GX9 地址的对照方法
  - `docs/gx9-sd-update-route.md`：GX9 第二条更新路径——构造 `a:\MC282.upd` / `a:\MC282e.upd`，入口 `0x03f7bf94`、模型串 `0x041b6128`、格式化 `0x041afaec`、updater 入口 `0x04014f80`
  - `evidence/gx9-kernel-symbols.json` + `tools/gx9_kernel_symbols.py`：从 6 MiB USB RAM 抓取里解出 **26,938 个 Linux kallsyms**（T 8802 / t 7511），含 token 压缩表解码、原生锚点自校验
  - `tools/gx9_update_decode.py`、`tools/gx9_update_auth_verify.py`（支持 `--native` 走 Unicorn 跑真机指令）、`tools/gx9_usb_capture_windows.py`、`tools/gx9_update_policy_probe_windows.py`
- **我们能怎么用**：
  1. §0.2 的 6 个地址直接当 GX9 种子给 A1 的 Ghidra 脚本；
  2. `gx9_update_auth_verify.py --native` 可在**不碰相机**的前提下，对我们改过的 UPD 目录做验签回归；
  3. 若走"改半字旁路 + 重打包"路线，`0x03f1801a` 是唯一被真机验证过的写点（README 记录 owner 完成 `0→1→0` roundtrip）。

### A3. `iampaulc/open-camera-firmware` — 通用 UPD 编解码 + 现成 Ghidra 批量导出脚本

- URL：https://github.com/iampaulc/open-camera-firmware ｜ 56★，2026-12-05，241 KB
- 自带 `ghidra_scripts/ExportAllC.java`、`DisassembleEntry.java`；`brands/lumix.mjs` 覆盖 `encMode=1/2/3`；`keys.json` 目前只到 GM1/GM5
- README 声称 128 机型验证、Ghidra 12.2 反编译 **1,000,000+ 函数**，但**逐机型仓库里没有 GX9 / GX80 / G9 / GH5 / G85 / G95**（我逐个 404 验证过：`lumix-gx9-firmware-tools`、`lumix-gx80-…`、`lumix-g9-…` 全 404）
- **我们能怎么用**：`ExportAllC.java` 比 G9 的导出器更通用（不需要机型专用 seed），可作为 A1 的备选；`brands/lumix.mjs` 的 UPD 解析可当第二实现交叉验证我们自己的 unpack 结果。

### A4. `clearbluejar/ghidriff` — 一条命令的 Ghidra 二进制 diff（JSON + Markdown）

- URL：https://github.com/clearbluejar/ghidriff ｜ 830★，2026-11-29，PyPI 有包
- 基于 pyghidra 的 Ghidra Diff 引擎，输出 `*.diff.json` / `*.diff.md` / side-by-side HTML，含 added/deleted/modified 函数、字符串 diff、callers/callees diff
- **我们能怎么用**：

```bash
pip install ghidriff -i https://pypi.tuna.tsinghua.edu.cn/simple
ghidriff out/gx80_dec/03_program.bin out/gx9_dec/03_program.bin \
  --engine VersionTrackingDiff -o nova-work/diff-gx80-gx9
```

  比"261 个地址逐个找"强的地方：它会对**全部**函数给出相似度与匹配对，我们再按地址过滤那 261 个，顺带拿到 GX80 有、GX9 没有/新增的函数。

### A5. Ghidra 自带 BSim — 函数指纹库（正是"函数哈希库"需求）

- 官方教程：https://ghidra.re/ghidra_docs/GhidraClass/BSim/BSimTutorial_Evaluating_Matches.html
- 实战指南：https://www.pentestpartners.com/security-blog/fuzzy-matching-with-ghidra-bsim-a-guide/ （明确讲"对 stripped firmware 做模糊匹配"）
- **我们能怎么用**：把 GX80 主程序灌进 BSim 建库（LSH 向量 + 可执行文件级相似度），再把 GX9 主程序对库查询。BSim 的特征来自反编译 p-code，**对重编译造成的寄存器分配/指令选择差异有容忍度**，正好打我们"重编译过、字节对不上"的痛点。也可以把 A1 导出的 C 当作人工核对层。

### A6. Magic Lantern `gensig` / `finsig` — "同一份源码多次编译"的经典解法

- URL：https://magiclantern.fandom.com/wiki/Gensig_finsig
- 原理：从**已定位**的函数生成带通配符的字节签名（立即数/地址位用 `??` 掩掉），再在全库/其它机型 dump 上扫；`finsig` 用一份已知签名文件去**自动找齐**另一份 dump 的所有函数
- **我们能怎么用**：这正是我们"GX80 已知 261 个地址 → GX9 重编译"的标准场景。先按 A5/A4 得到候选，再用 gensig 式通配符签名去 GX9 上确认/纠偏，可把"8/10 SDK 入口"推到全量。注意 ML 的签名是 Thumb/ARM 通用思路，工具本身要移植（`magic-lantern/tools/`），不是开箱即用。

---

## §2 【B 类】有思路可借鉴的

### B1. `yis2014/Lumix_S5` — "Own the Signature" + SD 补丁容器（98★）

- URL：https://github.com/yis2014/Lumix_S5 ｜ 98★，2026-11-25
- 关键做法（README 明写，真机验证过）：
  - 5 轮 AES-128-CBC 解全部 47 分区
  - **换公钥自签**：RAM 里替换 ECDSA 信任锚 `K2@0x86F53722` / `K3@0x86F537C0`，用本地私钥签自己的固件，机身验签函数 `0x868C08C6` 被绕过
  - 启动链 detour：`0x800003C4` → `0x8000E300`；任意执行 `0x87086300`
  - SD 底座 `sd_toolkit/`：生成/校验 `SD:\LUMIX_ML\PATCHES.BIN`（`LMLX` 协议 + CRC32 + 禁写区护栏），"一次最小激活 + 后续纯 SD 卡、拔卡即原厂"
  - 19 个半字纯 RAM 补丁，电源键热重启仍生效、拔电池还原
- **我们能怎么用**：`LMLX` 容器 + 禁写区护栏 + CRC 的设计，可直接对照我们 `GX9SD001` 插件格式做安全项补强（尤其"每处原字节校验"）；"换公钥"路线对我们 GX9 也可评估（我们已定位验签链 `0x0402b82a`）。

### B2. `LumiMod/Luminol` + `Lumix_Tool` + `s5-update-bypass` — S5 全家桶（214★/101★）

- URL：https://github.com/LumiMod/Luminol （214★，2026-12-05，S5/S5D 第三方扩展固件，插件机制 + LUT 容器）
- URL：https://github.com/LumiMod/Lumix_Tool （101★，2026-12-05，中文 GUI，实为 S5 专用）
- URL：https://github.com/LumiMod/s5-update-bypass （service-mode RAM 工具，关掉更新 ECDSA 校验）
- URL：https://github.com/LumiMod/s5-emulator （3★，QEMU 跑 S5 V2.9）
- 事实：`Lumix_Tool` README 明确"**现阶段仅支持 DC-S5 官方固件 2.9**"；`Luminol` 亦为 S5/S5D
- **我们能怎么用**：方法论层——他们的"一次 USB 激活 + 常驻插件 loader + SD 模块"与我们同构，可参考其插件头/CRC/缓存同步顺序；**但机型完全不可套用**，S5 是 64 位，我们 32 位 Thumb-2。lfr 的 `gx9-lumimod-reference.md` 已经做过这层甄别，直接读那篇更省事。

### B3. `gavenomix/lumix-gx8-emulator` — 把真固件跑在 PC 上（2★，但思路最对我们）

- URL：https://github.com/gavenomix/lumix-gx8-emulator ｜ 2★，2026-12-05
- URL（取 key 的前置项目）：https://github.com/gavenomix/lumix-gx8-usb-service
- 事实：4 个 ARM 核 + 中断/定时器/存储芯片/SD/按键/触摸；**能走完三级 loader 进主程序**，能跑官方 UPD 升级（2.2 及 1.1/2.0/2.1→2.2），能模拟 service-mode 按键进入、ROM BACKUP/restore
- **我们能怎么用**：这是"SD 卡启动类 mod 的离线试车台"。GX8 与 GX9 同为 Venus 代 Cortex-A7，外围模型（SD/按键/loader 链）重合度高；把我们的 GX9 插件在 GX8 模拟器上改到能跑，是"上真机前唯一能做的动态验证"。注意作者自述"模拟器里能跑 ≠ 硬件如此"。

### B4. `HBHManagement/lumix-g81-recording-limit-hack` — 与 GX80 同代同源的独立 RE（0★，信息密度高）

- URL：https://github.com/HBHManagement/lumix-g81-recording-limit-hack ｜ 2026-12-03
- 核心文档：`docs/REVERSE-ENGINEERING-G81.md`（57 KB）
- 可借的点：
  - **G80/G81/G85 的 V1.60 固件字节完全相同**，"同一份源码不同 model tag"的直接证据——支持我们对 GX9 做链式映射的假设
  - USB vendor service：VID `0x04DA` / PID `0x2370`（与 GX9 一致）
  - 程序模块是**5 轮 AES-128-CBC（avchd_info 4 轮）**，key 可在 RAM dump 的明文影子里做 key-schedule 搜索复原
  - 明确记录 Magic Lumix 当时状态："GX80 和 S9 已破，发布被押后；G81 移植未被承诺"
- **我们能怎么用**：G81/G80/G85 是 GX80 的近亲，其常量扫描（`tools/const_scan.py`、`limit_hunt.py`）与 `tools/lumix_upd.py` 可作为我们 UPD 解析的第二实现；`docs/SAFE-FLASH-PROTOCOL.md` 的刷机安全流程可直接对照我们的安装流程。

### B5. `ShaoCI-Hz/lumix-fullframe-reverse` — 函数指纹 + 种子传播（24★）

- URL：https://github.com/ShaoCI-Hz/lumix-fullframe-reverse ｜ 24★，2026-10-14，中文文档齐全
- 可借的点：L 卡口镜头固件 **2,096 个函数指纹**；以 **133 个已验证入口为种子**，Ghidra 交叉验证把函数从 1,095 推到 **1,824（+66.6%）**，找回 226 个叶子函数；UPD 58 分区、ECDSA P-256 位于 `+0x220` 覆盖整镜像
- **我们能怎么用**：**"种子 + 传播"正是我们缺的那一步**——我们有 8/10 个 SDK 入口（种子），用其指纹传播流程（xref + 调用图 + 字面量池）可把 261 个里剩下的补齐。文档 `docs/zh/` 按步骤写了怎么从种子扩函数。

### B6. `d3n3m4/yipeng-gh5s` — RAM-only 安装 + 浏览器安装器（3★）

- URL：https://github.com/d3n3m4/yipeng-gh5s ｜ 2026-12-05
- 做法：网页安装器把 mod 写进相机内存，拔电池 5 秒即还原，全程不写 flash
- **我们能怎么用**：如果 GX9 的 flash 写入风险暂时不可控，这是我们可复制的"零写入"分发形态；其 GH5S（与 GX9 同为 2017 代）的 Open Gate 补丁位置对我们查功能表也有旁证价值。

### B7. `WonderLantern/wonder-lantern-z30` — 跨品牌最佳工程范式（347★，中文）

- URL：https://github.com/WonderLantern/wonder-lantern-z30 ｜ 347★，2026-12-05
- 架构：**相机里只刷一次"加载器固件"**，之后所有功能都是卡上的 `Z30/WL.PATCH`；带 GUI 打包器、CRC/身份/**每处原字节**校验、失败即不改内存、`WL.LOG` 一行结果
- **我们能怎么用**：这是把"SD 卡 mod"做成产品的完整答案（我们 `GX9SD001` 方向一致）。可直接抄它的交付形态：单次 loader + 卡文件 + 校验清单 + 恢复路径 + 图文教程。`PATCH_GUIDE.md` 与 `patch.py` 是现成骨架。

### B8. `Siegfried82/lumix-s1m2-research` — 反面教材/边界情报（19★）

- URL：https://github.com/Siegfried82/lumix-s1m2-research ｜ 19★，2026-12-03，110 MB
- 事实：S1M2 62 项提取、49 项 `flags=3` 仍无验证明文，未取得真机完整 RAM；功能解锁支线已暂停
- **我们能怎么用**：知道"哪些路已经被人走死"（S1M2 受保护主程序明文未恢复），避免重复投入；其 UPD 封装/加载链文档可当参考。

---

## §3 【C 类】排除的

| 条目 | URL | 时间 | 为什么排除 |
|---|---|---|---|
| `Rzbck/OpenGH5` | https://github.com/Rzbck/OpenGH5 | 2026-10-29 | 只有路线图，固件研究状态 "Planning"，**无任何产物** |
| `iampaulc/*-firmware-tools` 逐机型库 | https://github.com/iampaulc | 2026-11-30~12-05 | 只有 GM1/GM5/GF/TZ/LX 等老机型，**无 GX9/GX80/G9/GH5/G85/G95**（逐个 404 验证） |
| `LumiMod/Lumix_Tool` | https://github.com/LumiMod/Lumix_Tool | 2026-12-05 | README 明确"现阶段仅支持 DC-S5 固件 2.9" |
| `LumiMod/Luminol` | https://github.com/LumiMod/Luminol | 2026-12-05 | S5/S5D 专用扩展固件，64 位平台 |
| OM System / Olympus 系（`azqeurio/om-c-firmware`、`fishcu/oly_fw_analysis`、Caduceus） | 见 https://43addict.com/2026/11/09/the-golden-age-of-mft-modding-community-developers-are-unlocking-custom-firmware-for-om-system-olympus-and-panasonic-micro-four-thirds-cameras/ | 2026-11-09 | TruePic 平台、不同架构、补丁式而非地址重映射，方法不迁移 |
| "GX9 工程模式"帖（小红书/抖音） | https://www.xiaohongshu.com/discovery/item/6404b08e00000000120303f1 | — | 只是按键组合进 service menu，不涉及固件 |
| 韩文"GX9 解除录制限制"帖 | https://m.slrclub.com/v/hot_article/726653 | 2020 | 走菜单/按键路径，不是固件 mod |
| `frxncyyy/nova` 本身 | https://github.com/frxncyyy/nova | 2026-12-05 | 我们自己，非 prior art |
| `Magic Lumix` | https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/ | 2026-11/12 | **S9 + GX80 已破，GX9 明确"on the to-do list"，未发布**；闭源、Patreon 收费、需 USB 激活。见 §4 |

---

## §4 社区一手情报（谁在做、做到哪）

### 4.1 Magic Lumix（EOSHD）——最接近的竞争者，GX9 在排期里但没做

- 主帖：https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/
- 报道：https://www.eoshd.com/featured/mighty-panasonic-s9-gets-full-frame-48fps-in-xpan-6k-mode-with-magic-lumix-hack/
- 日文转述：https://cameota.com/panasonic/53232.html （2026-11-21，提到 GX7MkII 跑 DOOM）
- 一手要点（帖子原文）：
  - "So far the S9 and GX80 have the hack." 卡上代码开机自执行，收编译好的 C/Arm64 二进制
  - "**GX9 is on the to-do list**" ／ "GM5 and GX9 to follow"
  - 必须先用 app 经 **USB 与相机对话"打开"一次**，之后功能才从 SD 卡加载；"It doesn't go via firmware update"
  - 闭源，Mac Apple Silicon 先行，部分功能 Patreon 早鸟
  - G81 独立报告记其发布被押后（曾提 10 万美元捐赠门槛），G81 移植未承诺：https://github.com/HBHManagement/lumix-g81-recording-limit-hack/blob/main/docs/REVERSE-ENGINEERING-G81.md
- **判断**：他们的"USB 一次性激活 + 卡上执行"路线与我们"纯 SD 卡"不同，但**他们一旦做 GX9，会立刻覆盖我们的目标机型**。这是时间压力来源，不是可借用件。

### 4.2 行业盘点（可作为引用与线索源）

- 43addict《The golden age of MFT modding》2026-11-09：https://43addict.com/2026/11/09/the-golden-age-of-mft-modding-community-developers-are-unlocking-custom-firmware-for-om-system-olympus-and-panasonic-micro-four-thirds-cameras/ —— 点名 GM1/GM5 解密成功，OM/奥林巴斯与 Lumix 双线并进
- mirrorlessworld 汇总页：https://mirrorlessworld.com/hacks.php?sys=mft —— 明确写 "Panasonic Lumix GM1, GM5, **GX9**: public research repo covers service USB, update authentication"
- 中文报道（AI 反编译 Sigma FP → SD 卡自加载）：https://www.163.com/dy/article/LC6E3U6U0531MNSL.html （2026-11-20）
- 韩文（GX9 录制限制，走菜单而非固件）：https://www.popco.net/zboard/zboard.php?id=dica_forum_panasonic&no=24783

---

## §5 下一步最该借用的技术（按性价比排序）

1. **A1 + A2 组合：G9 的 Ghidra 流水线 + lfr 的 GX9 种子地址**
   目标：把 `out/gx9_dec/03_program.bin` 变成 2 万份可比对 C，同时得到函数边界/调用图。
   成本：一次 `analyzeHeadless`（10 分钟级）+ 改 seed 脚本。
2. **A4 ghidriff / A5 BSim：批量函数匹配，替代目前的"逐个字节比对"**
   先把 GX80↔GX9 全量配对跑出来，再筛我们那 261 个地址。这一步能把"8/10"直接推到全量候选。
3. **A6 gensig 式通配符签名：对 261 个做最终确认**
   寄存器/立即数位掩掉后匹配，专治"重编译"。
4. **B5 种子传播：用 8 个已知入口扩调用图**
   与 2、3 互补，主要补叶子函数。
5. **B3 GX8 模拟器：上真机前唯一动态验证**
   把插件在模拟器里跑通，再去碰 GX9。
6. **B1/B7 的容器与安全设计：`LMLX`/`WL.PATCH` 的校验与回滚**
   直接补强我们的安装器，不涉及逆向。

### 明确不建议现在做的事

- 别再在 GX9 明文里找主程序符号名（§0.1 已证伪，`GpGp…` 是 `bx lr` 填充）
- 别照搬 LumiMod/S5 的地址或 64 位假设
- 别等 Magic Lumix——闭源且未承诺 GX9 时间
