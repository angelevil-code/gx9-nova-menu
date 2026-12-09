# Muyky `gx9-film-test` 地址定义交叉核对（2026-12-09）

> **任务**：把 `Muyky/gx9-film-test` 的 178 个地址 `#define` 与我们自己的地址表逐条对照，分「一致 / 冲突 / 他们有我们没有」三类，冲突用**我们的镜像**反汇编裁决，并比较两边的加载/钩子做法。
> **只读**：本文只新建本文件与 `out/muyky-audit/`（源码快照 + 复算脚本），**没有改** `port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、卡包。
> **对象**：仓库 `Muyky/gx9-film-test`——**两个 commit**：`540a42ab`（12:50:45Z initial，`sdk/gx9.h` 22,015 B / 167 条地址 define）与 `42917132`（14:53:25Z **v5.2**，`sdk/gx9.h` 23,247 B / **178** 条地址 define ← 任务口径）。**地址表审计以 v5.2 为准**；加载/钩子/恢复架构两版一致（v5.2 只改颗粒站点、LUT `flags` 0x05→0x07、配置持久化）。全仓 **65 文件 / 461,679 B（451 KiB）**。
> **镜像**：`out/gx9_dec/`（stock 1.51 明文，program @ `0x03E80000`，postboot1 @ `0x047F0000`）；**服务地址 = 运行时 + 0x80000000**。
> **证据分级**沿用 `reports/firmware-map-2026-12-09.md §1.2`：A = 指令/字节级；B = 强推断；C = 转述/未复算。**他们的地址没有一条因为"他们说是"就采信**——凡是能落进解密段的，全部在本机重读字节；落在 RAM 的，用"4 字节对齐字面量引用数"给我们能给的最强离线等级。

---

## 0. 结论摘要

| 项 | 数 | 一句话 |
|---|---:|---|
| 他们的 `#define`（总数 / 任务口径 178 / 真地址） | 188 / 178 / **123** | 188 个 `#define`；184 个带 0x 值（另 6 个是 `0x10/0x2e/0x44/0x4c/0x5c/0x68` 短常量）；任务口径 178 = ≥4 位 hex；其中 55 条是偏移/掩码/尺寸/原指令，不是地址 |
| **一致** | **29** | 同地址同含义，是我们地址表的**独立第二来源**；含 4 条我方报告已经算过、但没进固件地图的 |
| **冲突** | **3 条 define + 1 组文档级** | 2 条 EGL API 名、1 条表语义、1 组 LUT 段偏移（他们仓库内部自相矛盾）；**4 组裁决全部指向我们**，其中 LUT 那条他们自己的 `gx9.h`/README/`gx9_tramp.S` 也站我们这边 |
| **他们有我们没有** | **91** | 38 条我方报告里已出现但没进 §7 地址表；53 条我方完全没有 |
| 其中**值得马上补进固件地图** | **~45** | 见 §5，按 P0/P1 分组、可直接粘贴 |
| **值得马上抄的做法** | **3 条 P0** | 崩溃熔断 `GX9BOOT.RUN`、DISP 安全模式、装前身份闸门 |

**五句话**：

1. **一致面很硬**：LUT 链（`0x0403F31E`/`0x0403E990`/`0x0403E87E`/`0x06359738`）、按键链（`0x041B5C2C` 站点、`0x041B4EE4` 发布者、`0x062191A8`/`0x062191F8` 结构）、`0x0407F9AA`、`0x047F0000/0x04C30000/0x0537..`、`0x09A2C800/0x09DB0800`、`0x06137C90` 全部对上——**同一个地址、同一个含义**。
2. **`0x041FFECE` 必须用奇数指针调**这条我们最近才定的规矩，他们用 `FW()` 宏的 `(addr)|1` **独立复现**了（A 级：`2d e9 f0 47` 是 Thumb 序言，偶数地址 `bx` 必切 ARM 态）。
3. **冲突全在他们"起名/写文档"这一层，不在地址层**：`0x047F9C64` 是 `eglSwapBuffers` 不是 `eglWaitNative`，`0x047F9CE6` 是 `eglCopyBuffers` 不是 `eglSwapBuffers`（EGL 分发表 `0x04BC4320` 逐项可读）；`0x045563C0` 是**文本命令表**不是键名表；LUT 段偏移**就是 `0x14E4`**，`0x205C = 0x14E4 + 0xB78` 是紧邻的另一块（段长算术闭合）。
4. **他们仓库自己打架**：`sdk/gx9.h`/README/`gx9_tramp.S` 写 `+0x14E4`（对），`GX9_PORTING_ANALYSIS.md`/`tools/emu_gx9_hud_lut_poc.py`/`tools/ghidra_import_gx9.py` 写 `+0x205C`（错）——**同一个仓库两种说法**，我们 12-09 的 web-sweep 已经提醒过"别照抄 README"，现在可以说得更准：README 早已改对，是 analysis/emu/ghidra 三处没跟上。
5. **最值得抄的不是地址，是恢复路径**：他们有一套**崩溃熔断（SD 上 `GX9BOOT.RUN`，3 次失败永久跳过）+ DISP 按住 1 s 安全模式 + 装前身份/指纹闸门**；我们的载荷**没有任何"这次别装"的逃生门**，一旦钩子把机器挂死只能重刷。这是本轮最高价值的发现，见 §4.2。

---

## 1. 取证与方法

### 1.1 取文件（raw / API，未 clone）

| 文件 | 大小 | 用途 |
|---|---:|---|
| `sdk/gx9.h` | **23,247 B / 310 行**（v5.2；首版 22,015 B / 167 条） | **178 个地址 define 的唯一来源** |
| `poc/gx9_ldr.c` | **70,624 B / 1,981 行**（v5.2；首版 65,907 B / 1,871 行） | 加载/钩子/恢复/熔断做法（两版 install/uninstall/熔断/cold 段**逐字节相同**） |
| `poc/gx9_tramp.S` | 5,450 B | 跳板结构、`ICIALLUIS/BPIALLIS` 序列、cold bootstrap |
| `poc/gx9_ldr.ld` | 1,036 B | 载荷落点 `0x04780000`、`GXLD` 头、SD entry `+8` |
| `tools/gx9_ram_poc.py` | 17,294 B | USB 注入安全阶梯、SHA-256 回读、`--revert` |
| 全仓 65 文件 | 451 KiB | 关键词检索（`04270042`/`0613B0E0`/`05EB0000`/`p_peek`…） |

快照：`out/muyky-audit/src/`（抓取时的混合快照：`gx9_ldr.c`/README 是 12:50Z 首版，`gx9.h`/`tramp.S`/`tools/*` 是 v5.2）、`src_head/`（v5.2 关键文件）、`gx9h-540a42ab.h` 与 `gx9h-42917132.h`（两个 commit 的 header 规范副本，脚本读后者），另有 `tree.json`。他们源码里 **`p_peek`/`p_poke` 出现 0 次**，`0x04270042`、`0x0613B0E0`、`0x05EB0000`、`0x05EB08E0`、`0x0413F8BE` **全部 0 命中**——与"纯 RAM、不碰原生设置"的侦察结论一致，也说明**两项目是互补的**（他们做胶片/ISP/HUD，我们做原生菜单/设置/UI）。

### 1.2 我们这一侧的语料

| 来源 | 条数 | 说明 |
|---|---:|---|
| `reports/firmware-map-2026-12-09.md §7.1–7.8` | 199 行 / 220 地址 | 主表 |
| `port/gx9/*/sites.h`（9 份） | ~60 define | 载荷常量 |
| `port/gx9/*/plat_gx9.h`（20 份） | ~20 | 平台层映射 |
| `port/gx9/sdk/gx9.h` | 43 条 | 我方 SDK |
| `reports/*.md` 全量地址索引 | **6,463 个地址 / 216 个文件** | 判"我方报告里到底有没有" |

### 1.3 复算脚本（`out/muyky-audit/scripts/`）

| 脚本 | 作用 |
|---|---|
| `parse_ours.py` | 从地图/头文件/`_todo.json` 抽我方地址语料 → `ours.json` |
| `index_reports.py` | 216 份报告全量地址索引 → `ours_reports.json` |
| `compare.py` | 他们的 178 条 × 我方语料，精确地址连接 → `compare.json` |
| `classify.py` | 三分类 + 排除非地址 → `classified.json` |
| `verify_bytes.py` | **对每个 `*_ORIG` 原指令、每个函数入口逐字节读镜像** |
| `verify_new.py` | 对 95 条"他们有我们没有"逐条给离线等级 |
| `scan_literals.py` | RAM 地址的 4 字节对齐字面量引用计数 |
| `emit_tables.py` / `emit_appendix.py` | 生成报告表格 |

一次全跑：`python out/muyky-audit/scripts/verify_bytes.py`（关键结果见 §3）。

### 1.4 一条必须先说的口径

**"他们有我们没有"不等于"他们是对的"**。这 91 条里：

- **A-bytes 34 条**（字节/字符串/表能直接读出来，语义另说）；
- **A-entry 27 条**（函数入口成立：前面是 `pop {..,pc}`/`bx lr`/填充，或首指令是 `push`）；
- **A-lit 25 条**（RAM 地址，在 `.text` 里被 4 字节对齐字面量引用 N 次，N 已逐条计数）；
- **A-算术/代码 2 条**（`0x0621924C` 由 `memcpy(dst=src+0x54)` 直接证明；`0x0403E9DA` 代码形态成立、入口可达性未证，6 段全扫 0 个 `bl/b.w`/字面量）；
- **B 1 条**（`0x0738E50C`：算术推导 + 对方实机 `apsec=` 日志）；
- **C 2 条**（`0x42520000` 公式算出、`0x05EC6951` 只有他们实机说法）。

---

## 2. 三类对照

### 2.1 一致（29 条）

> 判据：**同一运行时地址 + 同一含义**，且我方是独立得出（地图/头文件/我方报告），不是转述他们。

| 地址 | 他们的名字 | 我方对应 | 我方来源 | 备注（他们的说法） |
|---|---|---|---|---|
| `0x03E80000` | GX9_PROGRAM_BASE | program 运行时基址 | 地图 §7.1 | 9,895,936 B (0x970000) |
| `0x03F60002` | GX9_VERSION_WORD_ADDR | 版本字 | 地图 §7.1 | u16 0x0151 = 1.5 |
| `0x04622BAA` | GX9_ECDSA_PUBKEY_LE | P-256 公钥 | 地图 §7.1 | Panasonic 64 B ECDSA 公钥 |
| `0x04622C3C` | GX9_ECDSA_DESC | 密钥描述符 `{ptr"ecdsa-p256",0x40,0x04622BAA}` | `pubkey-port.md:36` | 三方逐字节相同（我们 12-08 已读过） |
| `0x0738D028` | GX9_IMAGE_STRUCT_0 | kind0 表 / image struct unit 0 | 地图 §7.5 | 同一对象两种叫法；`0x0405056C(0)` 返回它 |
| `0x0403E87E` | GX9_LUT3D_WRITER | 签名变更检测 / 写入器 | 地图 §7.5 | "不同才上传" |
| `0x0403E990` | GX9_LUT3D_PUSH | **LUT apply** | 地图 §7.5 | 入参 = `image+0x14E4` |
| `0x0403F31E` | GX9_LUT_SITE | apply 入口 1 | 地图 §7.5 | `bl 0x0403E990` |
| `0x06359738` | GX9_LUT3D_CACHED_SIG | 影子签名表 | 地图 §7.5 | `unit*8` 选一项 8 B |
| `0x03EA0000` | GX9_EEPROM_MIRROR_A | settings shadow（area 0x10） | 地图 §7.7 | 他们叫 Bank A，我们叫 area 0x10，同一基址 |
| `0x0405F50E` | GX9_AVIO_SET_OSD_SRC | `SetOsdDisplaySource` | 地图 §7.2 | 符号自证 |
| `0x041B5BF4` | GX9_KEY_TICK_FN | 按键任务体（100 Hz tick） | 地图 §7.3 | 唯一读 `0x062191A8` 的函数 |
| `0x041B58A6` | GX9_KEY_SCAN_RAW | `key_scan` | 地图 §7.3 | 唯一写 mask 的函数 |
| `0x041B5C2C` | GX9_KEY_SITE | MUTEKEY=2 站点 | 地图 §7.8 | 原 `bl 0x041B5150`，`%4=0` |
| `0x041B4EE4` | GX9_KEY_DISPATCH_FN | **发布者（静音站点）** | 地图 §7.3 | 原 4 B `30 b5 85 b0` |
| `0x0407F9AA` | GX9_OSD_PLANE_FN | **可见性 applier** | 地图 §7.2；sites.h | `v[0..10]→4 叶子` |
| `0x041B5CA0` | GX9_COLD_SITE | 发布者调用点 1 | 地图 §7.3 | 地址一致；"cold" 语义见 §3.5 |
| `0x062191A8` | GX9_ST_KS_RAW | **按键掩码字** / 扫描结构首字 | 地图 §7.3 | 我们已否决"写它吞键" |
| `0x06137C90` | GX9_ST_S2 | 设置镜像基址（G_BLOCK=+0x3450） | 地图 §7.7 | 他们称"858 refs"；我们数到 **program 858 条对齐字面量**（+postboot1 1 条），吻合 |
| `0x047F0000` | GX9_POSTBOOT1_BASE | postboot1 基址 | 地图 §7.1 | 4,456,448 B 吻合 |
| `0x04C30000` | GX9_POSTBOOT2_BASE | postboot2 基址 | 地图 §7.1 | 7,602,176 B 吻合 |
| `0x05370000` | GX9_POSTBOOT3_BASE | postboot3 基址 | 地图 §7.1 | 131,072 B |
| `0x05390000` | GX9_POSTBOOT4_BASE | postboot4 基址 | 地图 §7.1 | 131,072 B |
| `0x053B0000` | GX9_POSTBOOT5_BASE | postboot5 基址 | 地图 §7.1 | 1,835,008 B |
| `0x0977A200` | GX9_OPENVG_SURF_LIVE | surface handle | `collab-2026-12-08.md:57` | 真机日志 `surf=0x0977A200` |
| `0x09A2C800` | GX9_OSD0 | FB_B / 帧缓冲 B | 地图 §7.2 | 与 `0x09DB0800` 成对，差 `0x384000` |
| `0x09DB0800` | GX9_OSD1 | FB_A / 帧缓冲 A | 地图 §7.2 | 同上（他们 A/B 命名与我们相反，地址集合一致） |
| `0x0403B9FA` | GX9_GRAIN_BLEND_SITE | GX80 `g9grain.c:127` 站点孪生 | `code-resume.md:90` | 原 `bl 0x0403BAEE`，映射 high |
| `0x0403BAEE` | GX9_GRAIN_BLEND_FN | 其上条的原目标 | 同上 | 两侧同地址 |

**这 29 条里最值钱的 6 条**（因为他们给了我们一条从未有过的第二来源）：

1. `0x041FFECE` 的**奇数指针**（见下表）；2. `0x041B5C2C` 站点原指令 `0xFA90F7FF`；3. `0x041B4EE4` 原 4 B `0xB085B530`；4. **LUT 段 = `image+0x14E4`**；5. `0x0403E990` 的入参就是 section 而非 image；6. `0x04780000..0x047F0000` 是干净洞（我们量到 100% `0xFF`，他们据此选载荷落点）。

**关于 `0x041FFECE`（任务点名项）**：

| 断言 | 证据 | 等级 |
|---|---|---|
| 入口字节 `2d e9 f0 47` = `push.w {r4-r8,sb,sl,lr}`，**Thumb**；`0x041FFECA` 是 4 B 前的 ARM 指令 `00 20 82 e5` | 本轮读 `03_program.bin +0x37FECE` | A |
| 他们 `FW(int, gx9_nand_read_logical, 0x041ffeceu, ...)` 的宏展开是 `(0x041ffece)\|1 = 0x041FFECF` | `sdk/gx9.h:131` + 宏定义 `:11` | A（读源码） |
| ⇒ 与我们 §2.8「**必须用奇数指针 `0x041FFECF` 调，偶数会 `bx` 切 ARM 态崩**」**完全一致**，这是独立第二来源 | 地图 §2.8；`nand-backup §1.2` | A |

### 2.2 冲突（3 条 define + 1 组文档级）

| # | 地址 | 他们的说法 | 我们的说法 | 裁决 | 判据 |
|---|---|---|---|---|---|
| K1 | `0x14E4` / `0x205C` | `GX9_LUT3D_SEC_OFFSET=0x14E4`（对），但 `GX9_PORTING_ANALYSIS.md:123`、`emu_gx9_hud_lut_poc.py:5/7/252`、`ghidra_import_gx9.py:46/48` 说 **LUT 段在 `+0x205C`** | LUT 段 = `+0x14E4`；`0x205C = 0x14E4+0xB78` 是**紧邻的另一块**（`0x0403E870` 的返回值） | **我们对**；他们仓库内部 3:3 分裂，**他们自己的 `gx9.h`/README/`gx9_tramp.S` 也站我们这边** | `0x0403F318 movw r0,#0x14E4; add r0,r4; bl 0x0403E990`；`0x0403E8A2 add.w r0,r4,#0xB70`；`0x14E4+0xB78=0x205C`；段长 `0xC+729*4+8=0xB78` |
| K2 | `0x047F9C64` | `GX9_EGL_WAIT_NATIVE = 0x047f9c64`（"eglWaitNative"） | `0x047F9C64` = **`eglSwapBuffers`** API 实现 | **我们对**；真正的 `eglWaitNative` 在 `0x047F9C3E` | 分发表 `0x04BC43F0 = {fn 0x047F9C3F, "eglWaitNative"}`、`0x04BC43F8 = {0x047F9C65, "eglSwapBuffers"}`；`0x047F9C3E: 70 b5` 是函数序言 |
| K3 | `0x047F9CE6` | `GX9_EGL_SWAP_BUFFERS = 0x047f9ce6`（"eglSwapBuffers"；callers 0x480a450…） | `0x047F9CE6` = **`eglCopyBuffers`**（交换漏斗内部调的就是它） | **我们对**；他们把"漏斗调用的那个函数"与"EGL API 名"混为一谈 | 分发表 `0x04BC4400 = {fn 0x047F9CE7, "eglCopyBuffers"}`；`0x0480A450 bl 0x047F9CE6` |
| K4 | `0x045563C0` | `GX9_KEY_NAME_TABLE`：116 项 `{u32 mask, const char *name}` | **116 项 ASCII 文本命令表** `{u32 命令码, ptr 命令名}`；index 92 = `SET_OSDDSPMODE` | **我们对**（他们的"键名表"只覆盖前 ~20 项） | 表项逐条读：`WAIT / CAPTURE_SCREEN / POWER_OFF / KEY_UP / KEY_DOWN / KEY_LEFT / KEY_RIGHT / KEY_CENTER / KEY_PLAY / KEY_DISPLAY / KEY_DELETE / KEY_SHUTTER_HALF …`，index 92 `SET_OSDDSPMODE`；我方 `menu-injection §2.0` 已定 A |

> **§3 给每一条的完整裁决与字节证据。** 这里只放结论表。

### 2.3 他们有我们没有（91 条）

- **A. 我方报告已出现、但没进固件地图：38 条**（表见附录 A）。典型：`0x0403E870`、`0x04040D00/0C/18`、`0x0423C628`、`0x047F6D3E`、`0x047F9E0C`、`0x0483DEC6`、`0x041A7D1C`、`0x041B4F22`、NAND 十个逻辑分区、`0x044CB4BC` 等。
- **B. 我方完全没有：53 条**（附录 B）。典型：**第二套 FS 原始层** `0x04178700..0x0417988A`、**内核原语** `0x041BA116` / `0x05ECAB44` / `0x05ECAB5C` / ThreadX `0x043197F4`、`0x05ED1BF4..1C08`、**状态结构** `0x05EC6EB4`（29 条字面量引用）/`0x05EC6951/52`/`0x05EC7090`/`0x05EC0B4C`/`0x05EC662C`、**显示** `0x047F79B2`/`0x047F9902`/`0x07E67774`/`0x04BC4320`、**P-256 常量** `0x04554A10/70`、AES S-box `0x0461F8DC`、颗粒链 13 条（1 个 playback 站点 + 6 个 `is_effect_needed` 调用点 + 1 个 CHK 函数 + 5 个 blur 站点）等。

**判定为"不值得补"的**：颗粒（grain）13 条——不是我们的目标（我们做菜单/设置），且需要真机验证才敢用；`0x0403B9xx` 的 blur KEEP/SKIP 归类只是他们的说法（C）。

---

## 3. 冲突项的裁决（我们的镜像说了算）

### 3.1 K1：LUT 段是 `0x14E4`，`0x205C` 是紧邻的另一块

**反汇编（`03_program.bin`，逐指令）**：

```
0403F314  01 f0 ee fc   bl   0x04040CF4
0403F318  41 f2 e4 40   movw r0, #0x14E4        ; ← LUT section 偏移
0403F31C  20 44         add  r0, r4             ; r0 = image + 0x14E4
0403F31E  ff f7 37 fb   bl   0x0403E990         ; LUT push，r0 = section 指针
```

```
0403E870  10 b5         push {r4, lr}           ; GX9_LUT3D_GET_SEC
0403E872  11 f0 7b fe   bl   0x0405056C         ; 取 image struct（kind 0）
0403E876  42 f2 5c 01   movw r1, #0x205C        ; ← 它是 +0x205C，不是 LUT 段
0403E87A  08 44         add  r0, r1
0403E87C  10 bd         pop  {r4, pc}
```

**算术闭合**（`reports/firmware-map-2026-12-09.md §6.2`，A）：

```
section 布局： +0x00 unit(u32) +0x04 flags(u8) +0x06 value(u16) +0x08 mode(u32)
              +0x0C 729×u32 节点表（2916 B = 0xB64）
              +0xB70 8 B 签名
段长 = 0x0C + 0xB64 + 8 = 0xB78
0x14E4 + 0xB78 = 0x205C        ← GET_SEC 返回的正是"LUT 段之后那一块"
```

**裁决**：**我们赢**。`0x14E4` 是 LUT 段；`0x205C` 是紧随其后的另一块（可能是 8 子格描述符/尾部数据，语义仍是 C）。他们 `sdk/gx9.h` 的注释（`0x205c = 0x14e4 + 0xb78 tail sub-block`）其实已经写对了——**错的只是 `GX9_PORTING_ANALYSIS.md:123` 与两个工具脚本里没更新的旧假设**；他们运行时的代码完全不引用这两个常量，所以"错文档"没有变成"错载荷"。

> 旁证：他们自己 10:21 在 issue 里更正过 `+0x205C = +0x14E4 + 0xB78`；我们 `reports/web-sweep3-2026-12-09.md:92` 当时记的是"README 仍留旧说法"——本轮逐行核对：**README:72 已经是 `r0 = r4 + 0x14E4`（对）**，旧说法只剩 ANALYSIS/emu/ghidra 三处。

### 3.2 K2：`0x047F9C64` 是 `eglSwapBuffers`，不是 `eglWaitNative`

**EGL 分发表（`0x04BC4320` 起，`{fn, name_ptr}` 成对，逐项读串）**：

| 表项 | fn | 名字 | 说明 |
|---|---|---|---|
| `0x04BC43F0` | `0x047F9C3F` | `eglWaitNative` | 入口 `0x047F9C3E: 70 b5`（`push {r4,r5,r6,lr}`） |
| `0x04BC43F8` | `0x047F9C65` | **`eglSwapBuffers`** | 入口 `0x047F9C64: 70 b5 …`，内部 `bl 0x047F6D3E`（他们的 `EGL_GET_STATE`） |
| `0x04BC4400` | `0x047F9CE7` | **`eglCopyBuffers`** | 入口 `0x047F9CE6: 2d e9 f0 41`（`push.w {r4-r8,lr}`） |

**裁决**：`0x047F9C64` = `eglSwapBuffers`。他们的 `GX9_EGL_WAIT_NATIVE` **名字错、地址也错**（真 `eglWaitNative` = `0x047F9C3E`），而且这不是"无害笔误"：**任何社区用户按他们的名字去 hook `0x047F9C64`，钩到的其实是交换 API**。他们自己的 HUD 站点 `0x047F9E0C` 恰好落在这个函数体内（`0x047F9C64+0x1A8`），所以**产品能跑，只是文档在害人**。

> 同一口坑我们自己 12-06 也踩过：`sites.h` 曾把 `0x04BC4400` 的 name 和下一项的 fn 拼在一起，见地图 §8-16。两边都是"读表时错位一项"——这类错误**只能靠逐项读 `{fn,name}` 成对来防**。

### 3.3 K3：`0x047F9CE6` 是 `eglCopyBuffers`，不是 `eglSwapBuffers`

**证据链**：

1. 分发表：`0x04BC4400 = {0x047F9CE7, "eglCopyBuffers"}`（上表）。
2. 交换漏斗 `0x0480A442` 内部：`0x0480A450  ef f7 49 fc` = `bl 0x047F9CE6` —— 漏斗调的是 `eglCopyBuffers`，然后 `0x0480A456 bl 0x04809F10`（driver submit）才真正翻页。
3. 他们的 callers 注释（`0x480a450, 0x4815cfa, 0x4815f4c`）本身是对的——**那三个确实是 `0x047F9CE6` 的调用者**，但由此推出"所以它叫 eglSwapBuffers"是错的。

**裁决**：**我们对**。这条对**他们自己的载荷无影响**（他们没有 hook `0x047F9CE6`），但对我们有警示价值：`0x047F9CE6` 是漏斗内部第一步，`0x047F9C64` 才是 API 入口。

### 3.4 K4：`0x045563C0` 是文本命令表，不是键名表

**逐项读表（我们镜像）**：

```
045563C0  value=00000000  name='WAIT'
045563C8  value=20000000  name='CAPTURE_SCREEN'
045563D0  value=00000000  name='POWER_OFF'
045563D8  value=00000004  name='KEY_UP'
045563E0  value=00000008  name='KEY_DOWN'
045563E8  value=00000001  name='KEY_LEFT'
045563F0  value=00000002  name='KEY_RIGHT'
045563F8  value=00000010  name='KEY_CENTER'
...
045566A0  value=00000000  name='SET_OSDDSPMODE'   ← index 92
```

- 名字是 **ASCII 命令**，不是按键的人类可读名（`KEY_UP` 是命令名，不是"上键"标签）；
- 表里 116 项**只有约 20 项是 `KEY_*` 命令**，其余是 `WAIT/CAPTURE_SCREEN/POWER_OFF/…`；
- 唯一引用点是我们已定位的**文本命令解析器 `0x0414B0F0`**（`0x0414B122` 装表基址），命中后发 IPC `{0xc1,0,0xe8,…}`（`osd-deep §2.0/Q2`，A）；
- **值列是"第二套键码"**：`KEY_UP=4 / KEY_DOWN=8 / KEY_CENTER=0x10 / KEY_SHUTTER_HALF=0x100`，正好等于我们 `§4.5` 记的 `key+0x50` 记录里的编码（**≠ mask**）。这解释了他们的误解来源：前 20 项的值确实是键码。

**裁决**：**我们对**。准确说法：`0x045563C0` = **116 项文本命令表**，`{u32 命令码, ptr ASCII 命令名}`；"键名表"只描述了前 1/5。

### 3.5 K5（软冲突）：`0x041B5CA0` 不是"冷启动一次性站点"，是热路径上的发布调用点

他们说：`GX9_COLD_SITE 0x041b5ca0 /* Cold one-shot bootstrap site: bl #0x041b4ee4 (0 Hz when idle!) */`。

我们的镜像：

```
041B5BF4  2d e9 43 f8   push.w {r3,r4,r5,r6,r7,r8,sb,lr}   ; ← 函数入口 = 按键任务体
...
041B5C10  bc48          ldr  r0,[pc,#0x2f0]               ; 0x062191A8
041B5C12  fff748fe      bl   0x041B58A6                  ; key_scan
041B5C2C  fff790fa      bl   0x041B5150                  ; key_pack（就是我们的 MUTEKEY 站点）
...
041B5C96  fff744f9      bl   0x041B4F22                  ; diff(prev,cur)
041B5C9A  28b1          cbz  r0, 0x041B5CA8               ; 无变化 → 跳过发布
041B5CA0  fff720f9      bl   0x041B4EE4                  ; ← 他们的 COLD_SITE：发布者
041B5CA4  18b1          cbz  r0, 0x041B5CAE               ; 返回 0 → 回滚臂
```

**裁决**：**地址对，语义描述错**。

- 它确实在按键任务里、被 `cbz` 门控——**"空闲时 0 次"在"没有键变化"这个意义上是成立的**；
- 但"cold / one-shot"给人"只在冷启动执行一次"的错觉：**每次按键/转盘变化都会走这里**，含菜单里每一次导航；
- 他们靠"进入后第一件事就把原指令写回"把它变成一次性，**功能上安全**；但对任何照抄的人，必须知道这是**热路径**：装/卸钩子时若该函数正在跑（100 Hz），竞争窗口比"冷站点"大得多。

> 正确表述建议：`0x041B5CA0 = 按键任务体 0x041B5BF4 里的发布者调用点（diff 门控，有键变化即执行）`——这与我方地图 §7.3 的"发布者调用点 1"一致。

---

## 4. 他们做法 vs 我们做法

### 4.1 架构对照

| 维度 | Muyky / GX9LDR v5.2 | 我们 / navv13 | 判定 |
|---|---|---|---|
| 落地方式 | **纯 RAM**：USB Service Mode 注入 `0x04780000`，关机/拔电 100% 恢复 | **刷 1.54**：loader 钩 `0x0407D030 → 0x03E9F000` stub → 载荷 `0x00A13000` | 目标不同，不可比 |
| 冷启动触发 | **首次按键**：`0x041B5CA0` 引导 → 自恢复原指令 → 建任务/装钩子 | 开机即由 loader 钩加载，**不需要按键/PC** | 我们更省事；他们更"可撤" |
| 钩子寻址 | 载荷放 `0x04780000`，所有站点都在 ±16 MiB 内，**直接编 `BL`**（`gx9_ldr.ld:5-6` 明说） | 载荷离 `0x0480A442` 有 62 MiB，**超出 `B.W` 范围**，必须借 `0x03E9F098` 近端槽 + 跳板 | 他们的选址省掉跳板；我们的选址有 1 MiB 空间 |
| 补丁原子性 | `irq_lock` → `*(u32*)site=insn` → SMP 失效 → `irq_restore` | **桥接写**：`poke16(site,0xE7FE)`（16-bit `b .`，新到核自旋）→ publish → settle → `str` 整字 → 回读 → 三态站点判定 | **我们更稳**（见 §4.3） |
| SMP I-cache | `DCCMVAC`×N + `ICIALLUIS`+`ICIALLU`+`BPIALLIS`+`BPIALL`+`DSB`+`ISB`（`gx9_tramp.S:139-164`） | 同一序列（19 条），外加 **ACTLR bit6 / MPIDR U 位检测**，非 SMP 时降级为本核维护 | 基本并列；我们多了**检测与降级** |
| 站点校验 | 每站点 4 B == `*_ORIG` 才写；`gx9_fw_identity_ok()` 还查版本字 + `"DC-GX9"` + 关键站点 | 三态（原字节/我们的补丁/陌生字节）+ 回读 + `REFUSE` + 卸载后回读 | 我们更严；他们多了版本/机型闸门 |
| 恢复路径 | **有**：SD 熔断文件、DISP 安全模式、`--revert`、卸载全站点 | **无**：载荷无条件安装；挂死只能重刷 | **他们更好，必须抄** |
| 诊断 | `g_boot` 状态机（`GB_*`/`FUSE_*`）+ 失败计数 + 心跳 + 原始键掩码 + 重入计数 | navanav 日志（`REFUSE`/`sitew=`/`mutest=` 等）+ `loader_status` | 各有千秋 |
| 载荷自校验 | USB 注入回读 **SHA-256** 比对后才 arm；`GXLD` 头 | `GX9S` 40 B trailer + CRC-32/IEEE；`loader_status` | 并列 |
| 原生设置 | **完全不碰**（`p_peek/p_poke` 0 次，菜单/设置链 0 命中） | 主战场 | 互补 |

### 4.2 值得抄（P0，按性价比排序）

**P0-1｜崩溃熔断（crash-loop fuse）——我们完全没有的逃生门。**

他们的做法（v5.2 `gx9_ldr.c:1741-1794` 熔断结构、`1767-1793` 读/写、`1825-1930` boot FSM；首版行号 `1604-1683`/`1715-1821`，两版逻辑相同）：

```
SD 文件 A:\GX9BOOT.RUN = {magic "GX9R", state, fail_count, checksum}
state = READY(0) / STARTING(1) / SKIPPED(2) / LOCKED(3)
上电后、装钩子之前：
  fail_count >= 3 或 state == LOCKED  → 直接退出，一个钩子都不装
  state == STARTING（上次装到一半没活到 READY）→ fails++；>=3 则写 LOCKED 退出
  否则写 STARTING → 装钩子 → 跑 2000 ms 且 scans>0 → 写 READY, fail_count=0
```

**为什么值得抄**：我们的 stub 只要卡上还有 `A:\GX9LDR.BIN` 就把它拉到 `0x00A13000` 并装钩子（`port/gx9/loader_gx9.S:19`），**没有任何"这次别装"的判断**。如果某版载荷在真机上装完就挂，**下一次开机还是同一套流程**，机主没有任何"这次别装"的入口——只能重刷 1.54（而重刷本身也有风险）。这套熔断只需要在 **loader stub 或载荷最前面 200 B** 加"读文件 → 判 → 写文件"，就能把"变砖"降级成"最多黑 3 次"。

**P0-2｜DISP 安全模式（按住 DISP 1 s → 零钩子启动）。**

他们 `gx9_sd_boot_task`（v5.2 `gx9_ldr.c:1825`）在装钩子前轮询键状态（`0x062191A8`/`0x062191F8` 的原始值），按住 DISP ≥1000 ms → `GB_SAFE`，**零钩子返回**。我们有一个更便宜、更不依赖时序的等价物：**SD 卡根目录放一个 `A:\GX9SAFE.TXT` 就跳过载荷**（`fs_open` 成功即跳过）。两者可以都做：文件优先，按键兜底。

**P0-3｜装前身份闸门。**

他们 `gx9_fw_identity_ok()`（v5.2 `:1795`）同时查：版本字 `==0x0151`、机型串 `"DC-GX9"`、每个站点 4 B `==*_ORIG`。我们站点字检查更严（三态+回读），但**没有版本/机型断言**。加两行即可：`*(u16*)0x03F60002 == 0x0154`（我们自己的 1.54）且 `*(u32*)0x03F1C020 == 0x472D4344u`（LE `"DC-G"`）——**防止把我们的载荷装到 1.51/别的机型上**。

**P1-a｜`get_tcb` + 任务存活检查。**

`0x041BA116` = `TCB *get_tcb_by_id(int tskid)`（`add.w r0,base,tskid<<2; ldr r0,[r0,#-4]`，tskid 0 = self）。他们用它确认后台任务真的被创建（还查 `tcb[0]=="THRD"`）。我们可以在建完任务后读一次 TCB 指针非 0，作为"任务起来了"的 A 级证据，比 `acre_tsk` 返回值更硬。

**P1-b｜注入/写内存的"写→回读→哈希→再 arm"纪律。**

他们 `tools/gx9_ram_poc.py`：`--check`（纯只读）→ `--stage-a`（2 B smoke，写 `0x5A5A` 读回再恢复 `0xFFFF`）→ `--stage-a-osd`（零代码画一条金条）→ `--load`（整载荷 SHA-256 回读比对**通过后才 arm cold site**）→ `--revert`。**任何"改了代码/装了钩子"的动作，前面都要有一次可回滚的最小验证**——这条对我们每次上机前同样适用。

### 4.3 我们更稳的地方（别被"开源了"带偏）

1. **补丁原子性**：ARMv7 对并发执行只保证 16-bit `B/NOP/BKPT/SVC` 原子；32-bit Thumb-2 `BL` **不在集合里**（地图 §2.9，A）。他们的 `irq_lock + str` 只关本核中断，**不阻止别的核取指**，和我们的桥接写比少了两层保护（`b .` 自旋 + 发布/结算 + 回读）。他们是在**首次按键时**（100 Hz 按键任务里）装钩子——若那一刻正好有别的核/中断在取指，撞上的概率不为零，只是比常驻热路径低——**是时序运气，不是设计**。
2. **站点三态 + 卸载回读**：陌生字节永不覆盖、卸载后回读校验（navv13）。他们只比较 `== ORIG` 就写，若站点已是"别人的补丁"会直接覆盖。
3. **SMP 能力检测**：我们用 `ACTLR bit6`/`MPIDR U` 判断是否真 SMP，非 SMP 时**不发 IS 广播**（避免在单核上做无意义/未定义的广播）；他们无条件发 `ICIALLUIS/BPIALLIS`。在我们的架构上这是正确性问题，不只是风格。
4. **表格/地址证据链**：我们每行有等级和出处；他们 `gx9.h` 的注释大量"verified/real-HW"却**没有一条给出日志/哈希**，只有 issue 里那 5 组可复核。

### 4.4 两处 v5.2 主动"往我们这边改"（收敛信号）

| 项 | 首版（12:50Z） | v5.2（14:53Z） | 我们一直的结论 |
|---|---|---|---|
| LUT `flags` | `sec[0x004]=0x05`（bit0+bit2） | **`0x07`**（bit0+bit1+bit3，"FULL Y+Cb+Cr"） | `0x07` 才是全通道（`lut-audit` 逐字节：`0x0403E9A0` 读 bit0/1/3） |
| NAND 读调用 | 只写 `0x041FFECE` | README 补一句 **"Thumb 调用 `0x041FFECF`"** | 必须奇数指针（地图 §2.8，A） |

> 这两条正是 `reports/web-sweep3-2026-12-09.md:93` 记的"公开分歧"；**v5.2 自己改到了我们的读数上**。剩下没改的，就是我们 §3 指出的 EGL 命名、`0x045563C0` 语义、以及 analysis/emu/ghidra 三处 `+0x205C` 旧说法。

### 4.5 共同踩过的坑（两边都中）

| 坑 | 我们 | 他们 |
|---|---|---|
| EGL 分发表 `{fn,name}` 错位一项 | `sites.h` 曾把 `0x047F9CE6` 当 `eglSwapBuffers`（§8-16，已改） | `gx9.h:232-233` 同款错位（未改） |
| 把"漏斗内部调用"当 API 入口 | 12-05 曾怀疑 `0x0480A442` 不是 swap；12-06 更正 | 把 `0x047F9CE6`（漏斗第一步）叫 `eglSwapBuffers` |
| 把 `0x062191A8` 当"挡相机"的开关 | 已否决（§8-11） | 没写它；但把 `0x045563C0` 当键名表，思路类似 |
| 把函数内标号当函数 | `0x0403D600`（§6.5） | 未发现明确例子（`0x0738D028` 的 "image struct" 与我们 "kind0 表" 是同一对象，不算冲突） |

---

## 5. 值得补进固件地图的地址（可直接复制）

> 只列**P0/P1**，格式对齐 `reports/firmware-map-2026-12-09.md §7`（运行时 `|` 服务 `|` 名称 `|` 作用 `|` 等级 `|` 出处）。服务地址 = 运行时 + `0x80000000`；NAND 逻辑地址无服务地址，写 `—`。
> 建议作为新的 **§7.9「Muyky 交叉确认 / 新增」** 追加，等级按本文口径（语义未证的一律 `A（地址）/ B（语义）`）。

### 5.1 P0：显示 / EGL（我们显示链缺的 API 级坐标）

| 运行时 | 服务 | 名称 | 作用 | 等级 | 出处 |
|---|---|---|---|---|---|
| `0x04BC4320` | `0x84BC4320` | **EGL 分发表基址** | 30+ 项 `{fn, name_ptr}`；`0x04BC43F0/43F8/4400` 依次 `eglWaitNative/eglSwapBuffers/eglCopyBuffers` | A | 本文 §3.2，本轮逐项读表 |
| `0x047F9C3E` | `0x847F9C3E` | **`eglWaitNative`** | 表项 `0x04BC43F0` 的 fn；`push {r4,r5,r6,lr}` | A | 本文 §3.2 |
| `0x047F6D3E` | `0x847F6D3E` | **EGL 全局状态 getter** | `eglSwapBuffers`/`eglWaitNative` 入口都先 `bl` 它；状态块 `0x07E67774` | A（地址）/ B（语义） | `postboot-match.md:143`；本文 |
| `0x07E67774` | `0x87E67774` | **EGL 全局状态块** | `+0x1C` = 状态指针；他们称 `+0x24=0x30A1 (EGL_OPENVG_API)`、`+0x44=SURF` | A（地址，16 条字面量）/ C（字段） | 本文字面量扫描 |
| `0x047F79B2` | `0x847F79B2` | **`eglCreateWindowSurface`** | 表项 `0x04BC4340` 的 fn；`push.w` | A | 本文读表 |
| `0x047F9902` | `0x847F9902` | **`eglGetCurrentSurface`** | 表项 `0x04BC43D0` 的 fn | A | 本文读表 |
| `0x047F9E0C` | `0x847F9E0C` | **`eglSwapBuffers` 内 present 站点** | 原 `44 f0 5b f8` = `bl 0x0483DEC6`；在 `0x047F9C64..0x047F9E48` 体内 | A（字节）；"每帧"= B（他们说法） | `reply-to-muyky-2026-12-09.md:9`；本文 |
| `0x0483DEC6` | `0x8483DEC6` | **present helper** | 上述站点原目标；`push {r4,r5,r6,lr}` | A | 同上 |
| `0x0977A200` | `0x8977A200` | **OpenVG surface handle** | 真机 `surf=`；`+0x14=720 +0x18=1280 +0x68=DWD` | A（句柄）/ C（字段） | `collab-2026-12-08.md:57`；地图 §3.3 |

### 5.2 P0：按键 / 相机状态（都是"读一眼就知道 UI 在干什么"的地址）

| 运行时 | 服务 | 名称 | 作用 | 等级 | 出处 |
|---|---|---|---|---|---|
| `0x05EC6EB4` | `0x85EC6EB4` | **按键/输入管理器结构** | **29 条 4 对齐字面量引用**，集中在 `0x0413FD80..0x04142xxx` | A（地址）/ C（字段） | 本文 §1.3；他们称 23 refs |
| `0x04142026` | `0x84142026` | 按键事件 handler | `ldr r0,[r0,#4]` + 多位判定；调用者 5 处：`0x04142156 / 0x041423E0 / 0x0414273A / 0x0414AB82 / 0x0414ACF4`（`kit/callsites.py` 复算） | A（入口）/ B（语义） | 本文反汇编 |
| `0x04142D5C` | `0x84142D5C` | 转盘事件 handler | `ldr r0,[r0,#0x30]; tst #0x0C000000` | A（入口）/ B（语义） | 本文反汇编 |
| `0x041B5150` | `0x841B5150` | `key_pack` | 把 `0x062191A8` 扫描结果打包成 `0x062191F8` 的 0x54 B 记录 | A | 地图 §7.8（已有，补名称） |
| `0x041B4F22` | `0x841B4F22` | **key diff** | 比较 prev/cur 0x54 B；`0x041B5C96` 唯一调用点 | A | `swallow-study:74` |
| `0x0621924C` | `0x8621924C` | **`ST_KS_PREV`** | `= 0x062191F8 + 0x54`，发布前 `memcpy(dst=+0x54, src=0x062191F8, 0x54)` | A（算术+代码） | 本文 `0x041B5C16..20` |
| `0x05EC6951` | `0x85EC6951` | 卡写保护标志 | u8，1 = 写保护 | C | 本文；他们实机 |
| `0x05EC6952` | `0x85EC6952` | 卡状态 | u8，0 = 无卡，2 = 就绪；字面量 `0x041B29B4` | A（地址）/ B（语义） | 本文字面量扫描 |
| `0x05EC7090` | `0x85EC7090` | 相机模式结构 | `[+0x2C]?6:[+0x08]`，1 = 拍摄；6 条字面量 | A（地址）/ B（语义） | 本文 |
| `0x05EC0B4C` | `0x85EC0B4C` | UI 屏幕 u16 | `0x1001` = 拍摄 live view，`0x3001` = 回放 | A（地址）/ B（语义） | 本文 |
| `0x05EC662C` | `0x85EC662C` | 实时 RTC 结构 | 12 B，`0x0423825C` 在 `cpsid i` 下 memcpy | A（地址+拷贝点）/ B（字段） | 本文 |
| `0x041A7D1C` | `0x841A7D1C` | `is_recording(mode)` | mode 0 查 `+0x521/+0xA85/+0xA86` | A（入口）/ B（语义） | 本文；`batch-match` |

### 5.3 P0：内核原语（我们 SDK 只有 43 条，这些是缺口）

| 运行时 | 服务 | 名称 | 作用 | 等级 | 出处 |
|---|---|---|---|---|---|
| `0x041BA116` | `0x841BA116` | `get_tcb(tskid)` | `base + tskid*4` 取指针，`tskid 0` 走 `0x0432672C`（self） | A | 本文反汇编 |
| `0x05ECAB44` | `0x85ECAB44` | `max_tskid` | 19 条字面量，含 `acre_tsk 0x03FC28E4` | A | 本文 |
| `0x05ECAB5C` | `0x85ECAB5C` | `max_mplid` | 6 条字面量，含 `cre_mpl/ref_mpl/get_mpl/pget_mpl/rel_mpl` | A | 本文 |
| `0x05ED1BF4` | `0x85ED1BF4` | **ThreadX 系统时钟** | **就是 `sys_ticks 0x04079CE8` 里 `ldr r1,[pc]; ldr r4,[r1]` 读的那个字** | A | 本文 `0x04079CE8: ldr r1,[pc,#0xC]` → 池 `0x05ED1BF4` |
| `0x05ED1BF8` | `0x85ED1BF8` | `_tx_thread_system_state` | ISR 嵌套深度 | A（地址）/ B（语义） | 本文 |
| `0x05ED1C00/04/08` | `0x85ED…` | ThreadX timer list start/end/cur | 6 条字面量 | A（地址）/ C（语义） | 本文 |
| `0x043197F4` | `0x843197F4` | ThreadX timer ISR | **ARM 指令**（`b0 0f 10 ee …`） | A（字节）/ B（语义） | 本文 |

### 5.4 P1：第二套 FS 原始层（我们的 `fs_*` 是另一层，互不替代）

| 运行时 | 服务 | 名称 | 作用 | 等级 |
|---|---|---|---|---|
| `0x04178700` | `0x84178700` | `fs_raw_open` | `push.w {r0-r3,…}`，≥7 参数，内部 `bl 0x04177F18` | A（入口）/ B（API） |
| `0x04178836` | `0x84178836` | `fs_raw_close` | `push.w`；被我们的 `fs_close 0x04209BC0` 内部 `bl` | A |
| `0x04178928` | `0x84178928` | `fs_raw_read` | `push.w` | A |
| `0x041789EA` | `0x841789EA` | `fs_raw_write` | `push.w` | A |
| `0x04178B0A` | `0x84178B0A` | `fs_raw_seek` | `push.w {r2-r8,sb,sl,lr}` | A |
| `0x04178B98` | `0x84178B98` | `fs_raw_tell` | `push {r3,r4,r5,lr}` | A |
| `0x0417988A` | `0x8417988A` | `fs_raw_size` | `push {r4,r5,r6,lr}; sub sp,#0x248` | A |

> 交叉确认：我们 `reports/SEND-2026-12-08-final.md:254` 已看到 `fs_close 本体 0x04209BC0 … bl 0x04178836`——**两层是嵌套关系，不是同一函数**。他们 `fw_fopen 0x03F9DC88` 是更上一层的 C 风格包装（`"r"/"w"/"r+"` 解析）。

### 5.5 P1：LUT / ISP 链（我们 lut-audit 已有，补进 §7 便于查）

| 运行时 | 服务 | 名称 | 作用 | 等级 |
|---|---|---|---|---|
| `0x0403E828` | `0x8403E828` | `LUT3D_PACK_INIT` | 8 个子格描述符（125/100/100/80/100/80/80/64） | A（入口）/ B（语义） |
| `0x0403E870` | `0x8403E870` | `LUT3D_GET_SEC` | 返回 `image+0x205C`（**不是** LUT 段） | A |
| `0x0404051C` | `0x8404051C` | **ISP WB1 push** | ISP 站点 `0x0403F042` 的原目标；紧接着 `+0x24/+0x40/+0x5C/+0x68/+0x114` 各一次 push | A（入口）/ B（角色） |
| `0x0403F042` | `0x8403F042` | **ISP 级联推送站点** | 原 `01 f0 6b fa` = `bl 0x0404051C`，`r0 = r4 = image` | A（字节）/ B（可钩） |
| `0x04040D00` | `0x84040D00` | LUT HW ctrl push | `0x0403E990` 内 `bl` | A（入口）/ B（语义） |
| `0x04040D0C` | `0x84040D0C` | LUT HW trigger | 同上 | A |
| `0x04040D18` | `0x84040D18` | LUT 8 子格 upload | 同族；**不再由 `0x0403E990` 直调**（我们 lut-audit 已标"后段未证实"） | A（入口）/ B（语义） |
| `0x0403E9DA` | `0x8403E9DA` | `CHROMA_SAT_SCALER` | 紧跟 `0x0403E990` 的 `pop`，**无 push 的叶子代码**；读 `[image+0x99A]`×`[global+0x3B0]>>7` 写回 | A（代码/语义）/ **C（入口可达性）**：6 段全扫 0 个 `bl/b.w`、0 个字面量引用 |
| `0x0423C628` | `0x8423C628` | LUT 签名比较器 | `push {r4,lr}`，逐字节比较 | A |
| `0x05ECE76C` | `0x85ECE76C` | LUT 缓存模式 `[2]` | 1 条字面量 `0x0403EC9C` | A（地址）/ C（语义） |
| `0x04693244` | `0x84693244` | LUT ROM 描述符表 | `{0,0,0,1,0x046851D4,5,2,0x04685AC0…}` | A（字节）/ C（语义） |
| `0x0738E50C` | `0x8738E50C` | **LUT 段 unit0** | `0x0738D028 + 0x14E4` | B（推导 + 他们实机 `apsec=`） |

### 5.6 P1：身份 / 密码 / 色彩表

| 运行时 | 服务 | 名称 | 作用 | 等级 |
|---|---|---|---|---|
| `0x03F1C020` | `0x83F1C020` | `"DC-GX9"` | 机型串 | A（字节） |
| `0x03F1C040` | `0x83F1C040` | `"GX9__"` | 产品码（我们 settings-block 已用） | A |
| `0x04077110` | `0x84077110` | `"MC282"` #1 | 机型描述符 | A（字节） |
| `0x041B6170` | `0x841B6170` | `"MC282"` #2 | identity builder `0x041B612C` 用 | A（字节） |
| `0x0475022C` | `0x8475022C` | ThreadX banner | `"ThreadX SMP/Cortex-A7/RVDS Version G5.6.1.5.1 / v2.0rel2.6"` | A（字节） |
| `0x04554A10` | `0x84554A10` | **P-256 素数 p** | 32 B LE，`ff…ff 00…00 01 00 00 00 ff…ff` | A（字节，逐字节比对） |
| `0x04554A70` | `0x84554A70` | **P-256 生成元 G** | 64 B LE，Gx/Gy 与 NIST 参数逐字节一致 | A（字节） |
| `0x0461F8DC` | `0x8461F8DC` | **AES S-box** | `63 7c 77 7b f2 6b 6f c5 …`；xref `0x0402BF6C` | A（字节） |
| `0x04622C3C` | `0x84622C3C` | ECDSA 描述符 | `{0x0472DCFE "ecdsa-p256", 0x40, 0x04622BAA}` | A（字节；我们已有） |
| `0x044CB4BC` | `0x844CB4BC` | gamma 曲线记录 | 42 B stride 0x2A；我们 `code-resume:153` 已对上 tone idx7 | A（地址）/ B（语义） |
| `0x044CB940` | `0x844CB940` | Photo Style 行表 | 指针行 stride 0x18，指向 `0x044CB4BC` 一族 | A（字节）/ B（语义） |
| `0x044CBEC0` | `0x844CBEC0` | 色彩族记录 | stride 0x13E，16 轴 | A（字节）/ C（语义） |

### 5.7 P1：settings / NAND 逻辑分区（补全 §2.8 的表）

| 逻辑地址 | 名称 | 大小 | 等级 |
|---|---|---:|---|
| `0x40B80000` | postboot3（备份自检用） | 128 KiB | A（字面量） |
| `0x40DA0000` | eep_ow_a | 128 KiB | A（字面量；地图 §2.8 已写） |
| `0x40DC0000` | eep_ow_b | 128 KiB | A |
| `0x40DE0000` | eep_adj | 128 KiB | A |
| `0x40E00000` | eep_fix | 128 KiB | A（program 3 条对齐字面量 + `nand-backup:152-156` 分区表；postboot1 另有 256 个同值表项，属数据不算引用） |
| `0x40E20000` | history | 256 KiB | A（字面量 3 条） |
| `0x42440000` | ninsho_db | 640 KiB | A（`nand-backup:152`） |
| `0x42520000` | eep_net_a | 128 KiB | C（无字面量，公式算出） |
| `0x42540000` | eep_net_b | 128 KiB | A（字面量 1 条） |
| `0x42560000` | wifi_info | 128 KiB | A（字面量 2 条） |
| `0x42580000` | nfc_info | 128 KiB | A（字面量 4 条） |
| `0x03EB5AA0` / `0x03ED5AA0` | Bank A/B `"_PANA"` 魔数 | 128 KiB×2 | A（字节；`0x03ED5AA0` 是我们新补） |

> **不补**：颗粒链 13 条（`0x041E0B84` / `0x040FC72C` / `0x040FA398…` 6 个 CHK 站点 / `0x0403B696…` 5 个 blur 站点）——不在我们目标内，且他们的 KEEP/SKIP 分类只有自述（C）。若将来做"原生颗粒"，再按附录 B 逐条验。

---

## 6. 不采信 / 待验证

| 他们的说法 | 为什么不采信 | 要什么才能升级 |
|---|---|---|
| `0x0738E50C` "real-HW verified" 9³ LUT 段 | RAM 地址，离线读不到；段起点是算术推导 | 真机 dump `0x0738D028..+0x3000` 或一次 `apsec=` 日志（FuchaZ 已有 `apsec=0x0738E50C`，算 B） |
| `0x047F9E0C` "fires every OpenVG frame" | 字节对（`bl 0x0483DEC6`）；"每帧"是行为断言 | 真机计数器（我们已有 `hud_presents` 式做法可移植） |
| `0x05EC6951/52` 卡状态语义 | u8 地址无字面量，只有 `0x05EC6952` 1 条 | 插/拔卡 dump 对照 |
| `0x05EC6EB4` 结构字段布局 | 29 条引用证明它是真对象；字段是他们的 | 真机 dump + 反汇编逐字段 |
| `0x05ED1BF4` 是 ThreadX 时钟 | **我们独立确认它就是 `sys_ticks` 读的变量**（A）；"ThreadX 命名"仍是他们的 | 无需 |
| `0x043197F4` 是 timer ISR | ARM 指令成立；语义未复算 | 中断向量/调用点 |
| `0x0403E9DA` 是独立函数入口 | 代码形态/语义成立；但 6 段全扫 **0 个 `bl/b.w`、0 个字面量引用** ⇒ 入口可达性未证（间接调用/死代码二选一） | 找到 `blx`/跳表调用者后再当函数用 |
| 颗粒 KEEP/SKIP 分类 | 自述 | 真机出图对照 |
| `0x045563C0` 116 项 "key name table" | 已证伪（§3.4） | — |
| `GX9_EGL_WAIT_NATIVE/SWAP_BUFFERS` 命名 | 已证伪（§3.2/3.3） | — |

---

## 附录 A：我方报告已出现、未入固件地图（38 条）

| 地址 | 他们的名字 | 他们的说法（节选） | 我方等级 | 我方出处 |
|---|---|---|---|---|
| `0x03EB5AA0` | GX9_EEPROM_PANA_A | `"_PANA"` 魔数（Bank A） | A-bytes | ramdump.md:115 |
| `0x03EC0000` | GX9_EEPROM_MIRROR_B | 128 KiB Bank B（`_PANA` @ `0x03ED5AA0`） | A-bytes | lfr-gx9-mining.md:105 |
| `0x03F1C040` | GX9_FW_PREFIX_STR | `"GX9__"` | A-bytes | settings-block.md:80 |
| `0x0403BD70` | GX9_GRAIN_BLUR_FN | Soft-Focus blur（GX80 孪体） | A-bytes | code-tail.md:85 |
| `0x0403E828` | GX9_LUT3D_PACK_INIT | 8 子格描述符 | A-entry | lut-audit:182 |
| `0x0403E870` | GX9_LUT3D_GET_SEC | 返回 `image+0x205C` | A-entry | lut-audit:77 |
| `0x0403F042` | GX9_ISP_SITE | `bl 0x0404051C`，`r0=image` | A-bytes | web-sweep3:146 |
| `0x04040D00` | GX9_LUT3D_HW_CTRL | LUT 控制推送 | A-entry | lut-audit:44 |
| `0x04040D0C` | GX9_LUT3D_HW_TRIG | LUT 触发 | A-entry | lut-audit:44 |
| `0x04040D18` | GX9_LUT3D_HW_UPLOAD | 8 子格上传 | A-entry | lut-audit:126 |
| `0x040505CA` | GX9_LUT3D_INIT_5SLOTS | 5 槽 × 729 词 | A-entry | 地图 §6.2:921 |
| `0x04077110` | GX9_MC282_STR_1 | `"MC282"` | A-bytes | gx9-target-fields:284 |
| `0x04178836` | GX9_FS_RAW_CLOSE | `fs_raw_close`（我们 `fs_close` 内部调它） | A-entry | SEND-final:254 |
| `0x041A7D1C` | GX9_IS_RECORDING_FN | `is_recording(mode)` | A-entry | batch-match:265 |
| `0x041B4F22` | GX9_KEY_DIFF_FN | key prev/cur diff | A-entry | swallow-study:74 |
| `0x041B5150` | GX9_KEY_PACK | `key_pack` | A-entry | 地图 §7.8:224 |
| `0x041B6170` | GX9_MC282_STR_2 | `"MC282"` #2 | A-bytes | gx9-target-fields:285 |
| `0x0423C628` | GX9_LUT3D_SIG_CMP | 8 B 签名比较器 | A-entry | 地图 §6.3:933 |
| `0x044CB4BC` | GX9_GAMMA_REC_SAMPLE | gamma 42 B 记录 | A-bytes | code-resume:153 |
| `0x0475022C` | GX9_THREADX_BANNER | ThreadX 版本串 | A-bytes | lfr-gx9-mining:115 |
| `0x04780000` | GX9_NOVA_BASE | 448 KiB 干净洞 | A-bytes（全 `FF`）/ A（0 字面量引用） | web-sweep3:51 |
| `0x047F6D3E` | GX9_EGL_GET_STATE | EGL 状态 getter | A-entry | postboot-match:143 |
| `0x047F9E0C` | GX9_HUD_SITE | `bl 0x0483DEC6` | A-bytes | reply-to-muyky:9 |
| `0x0483DEC6` | GX9_EGL_PRESENT_FN | present helper | A-entry | reply-to-muyky:9 |
| `0x05EC0B4C` | GX9_ST_UI_SCREEN | UI 屏幕 u16 | A-lit（1 条） | ramdump-analysis:272 |
| `0x05EC7090` | GX9_ST_CAM_MODE_BASE | 相机模式 | A-lit（6 条） | data-match:86 |
| `0x062191F8` | GX9_ST_KS_EVT | 0x54 B 键事件记录 | A-lit（2 条） | 地图 §4.5:725 |
| `0x0738E50C` | GX9_LUT3D_SECTION_0 | LUT 段 unit0 | B（推导+对方实机） | web-sweep3:92 |
| `0x40B80000` | GX9_NAND_POSTBOOT3_ADDR | postboot3 | A-lit | docs-digest:183 |
| `0x40DA0000` | GX9_NAND_EEP_OW_A_ADDR | eep_ow_a | A-lit | 地图 §2.8:207 |
| `0x40DC0000` | GX9_NAND_EEP_OW_B_ADDR | eep_ow_b | A-lit | 地图 §2.8:207 |
| `0x40DE0000` | GX9_NAND_EEP_ADJ_ADDR | eep_adj | A-lit | 地图 §2.8:207 |
| `0x40E00000` | GX9_NAND_EEP_FIX_ADDR | eep_fix | A-lit | 地图 §2.8:207 |
| `0x42440000` | GX9_NAND_NINSHO_DB_ADDR | ninsho_db | A-lit | nand-backup:152 |
| `0x42520000` | GX9_NAND_EEP_NET_A_ADDR | eep_net_a | C | nand-backup:153 |
| `0x42540000` | GX9_NAND_EEP_NET_B_ADDR | eep_net_b | A-lit | nand-backup:154 |
| `0x42560000` | GX9_NAND_WIFI_INFO_ADDR | wifi_info | A-lit | nand-backup:155 |
| `0x42580000` | GX9_NAND_NFC_INFO_ADDR | nfc_info | A-lit | nand-backup:156 |

## 附录 B：我方完全没有（53 条）

| 地址 | 他们的名字 | 他们的说法（节选） | 我方等级 | 处置建议 |
|---|---|---|---|---|
| `0x03ED5AA0` | GX9_EEPROM_PANA_B | `"_PANA"`（Bank B） | A-bytes | P1 补表 |
| `0x03F1C020` | GX9_MODEL_STR | `"DC-GX9"` | A-bytes | P1 补表 |
| `0x0403B696` | GX9_GRAIN_BLUR_SITE0 | blur 1/2 downsample | A-bytes | 不相关 |
| `0x0403B7B2` | GX9_GRAIN_BLUR_SITE1 | gaussian | A-bytes | 不相关 |
| `0x0403B852` | GX9_GRAIN_BLUR_SITE2 | upsample | A-bytes | 不相关 |
| `0x0403B954` | GX9_GRAIN_BLUR_SITE3_KEEP | **MUST KEEP**（sharp A_Y/A_C DMA） | A-bytes | 不相关 |
| `0x0403B9D4` | GX9_GRAIN_BLUR_SITE4 | blur D_Y/D_C | A-bytes | 不相关 |
| `0x0403E9DA` | GX9_CHROMA_SAT_SCALER | 4 通道 chroma 缩放 | A（代码）/ C（入口） | P1 补表（先找调用者） |
| `0x0404051C` | GX9_ISP_WB1_FN | WB #1 push | A-entry | P1 补表 |
| `0x040FA398` | GX9_GRAIN_CHK_SITE0 | `is_effect_needed` 调用点 | A-bytes | 不相关 |
| `0x040FAF2A` | GX9_GRAIN_CHK_SITE1 | 同上 | A-bytes | 不相关 |
| `0x040FB114` | GX9_GRAIN_CHK_SITE2 | 同上 | A-bytes | 不相关 |
| `0x040FB22A` | GX9_GRAIN_CHK_SITE3 | 同上 | A-bytes | 不相关 |
| `0x040FB4DC` | GX9_GRAIN_CHK_SITE4 | 同上 | A-bytes | 不相关 |
| `0x040FB602` | GX9_GRAIN_CHK_SITE5 | 同上 | A-bytes | 不相关 |
| `0x040FC72C` | GX9_GRAIN_CHK_FN | `is_effect_needed(req)` | A-entry | 不相关 |
| `0x04142026` | GX9_KEY_BTN_HANDLER | 按键 handler（读 `[r0+4]`） | A-entry | P0 补表 |
| `0x04142D5C` | GX9_KEY_DIAL_HANDLER | 转盘 handler（`[r0+0x30]&0x0C000000`） | A-entry | P0 补表 |
| `0x04178700` | GX9_FS_RAW_OPEN | 原始 FS open | A-entry | P1 补表 |
| `0x04178928` | GX9_FS_RAW_READ | 原始 FS read | A-entry | P1 补表 |
| `0x041789EA` | GX9_FS_RAW_WRITE | 原始 FS write | A-entry | P1 补表 |
| `0x04178B0A` | GX9_FS_RAW_SEEK | 原始 FS seek | A-entry | P1 补表 |
| `0x04178B98` | GX9_FS_RAW_TELL | 原始 FS tell | A-entry | P1 补表 |
| `0x0417988A` | GX9_FS_RAW_SIZE | 原始 FS size | A-entry | P1 补表 |
| `0x041BA116` | GX9_UITRON_GET_TCB | `get_tcb_by_id` | A-entry | P0 补表 |
| `0x041E0B84` | GX9_GRAIN_SITE | 播放/RAW-dev 颗粒站点 | A-bytes | 不相关 |
| `0x043197F4` | GX9_TX_TIMER_ISR | ThreadX timer ISR（ARM） | A-bytes | P0 补表 |
| `0x044CB940` | GX9_PSTYLE_ROW_TABLE | Photo Style 行表 | A-bytes | P1 补表 |
| `0x044CBEC0` | GX9_COLOUR_FAMILY_BASE | 色彩族记录 | A-bytes | P1 补表 |
| `0x04554A10` | GX9_P256_PRIME_LE | P-256 素数 p | A-bytes（逐字节） | P1 补表 |
| `0x04554A70` | GX9_P256_GEN_LE | P-256 生成元 G | A-bytes（逐字节） | P1 补表 |
| `0x0461F8DC` | GX9_AES_SBOX | AES S-box | A-bytes | P1 补表 |
| `0x04693244` | GX9_LUT3D_ROM_TABLE | ROM LUT 描述符表 | A-bytes | P1 补表 |
| `0x047F79B2` | GX9_EGL_CREATE_WINSURF | `eglCreateWindowSurface` | A-entry | P0 补表 |
| `0x047F9902` | GX9_EGL_GET_CUR_SURF | `eglGetCurrentSurface` | A-entry | P0 补表 |
| `0x0496421C` | GX9_PB1_MAKE_YC_WB_REF | MakeYCParam WB 引用 | A-bytes | 仅记录 |
| `0x04964A9C` | GX9_PB1_FILM_GRAIN_STR | Film Grain 强度字节 | A-entry | 仅记录 |
| `0x04BC4320` | GX9_PB1_EGL_PROC_TABLE | EGL `{fn,name}` 表基址 | A-bytes | P0 补表 |
| `0x05EC662C` | GX9_ST_RTC | 12 B RTC | A-lit | P0 补表 |
| `0x05EC6951` | GX9_ST_CARD_PROTECTED | 卡写保护 | C | P0 补表（待验证） |
| `0x05EC6952` | GX9_ST_CARD_STATE_RAW | 卡状态（0/2） | A-lit | P0 补表 |
| `0x05EC6EB4` | GX9_KEY_STATE_BASE | 按键管理器结构（29 refs） | A-lit | P0 补表 |
| `0x05ECAB44` | GX9_UITRON_MAX_TSKID | max tskid | A-lit（19） | P0 补表 |
| `0x05ECAB5C` | GX9_UITRON_MAX_MPLID | max mplid | A-lit（6） | P0 补表 |
| `0x05ECE76C` | GX9_LUT3D_CACHED_MODE | LUT 缓存模式 | A-lit | P1 补表 |
| `0x05ED1BF4` | GX9_TX_SYSTEM_CLOCK | ThreadX 时钟（= 我们 `sys_ticks` 的源） | A-lit | P0 补表 |
| `0x05ED1BF8` | GX9_TX_SYSTEM_STATE | ISR 嵌套 | A-lit | P0 补表 |
| `0x05ED1C00` | GX9_TX_TIMER_LIST_START | timer list | A-lit | P0 补表 |
| `0x05ED1C04` | GX9_TX_TIMER_LIST_END | timer list | A-lit | P0 补表 |
| `0x05ED1C08` | GX9_TX_TIMER_CUR_PTR | timer list | A-lit | P0 补表 |
| `0x0621924C` | GX9_ST_KS_PREV | 上一份 0x54 B 记录 | **A（算术+代码）**：`memcpy(dst=0x0621924C, src=0x062191F8, 0x54)` @ `0x041B5C16..20` | P0 补表 |
| `0x07E67774` | GX9_EGL_GLOBAL_STATE | EGL 全局状态块 | A-lit（16） | P0 补表 |
| `0x40E20000` | GX9_NAND_HISTORY_ADDR | history 256 KiB | A-lit | P1 补表 |

## 附录 C：复算与可重复性

```bash
# 0) 取文件（不 clone）
cd out/muyky-audit/src
curl -s https://api.github.com/repos/Muyky/gx9-film-test/git/trees/main?recursive=1 -o tree.json
# 按 tree.json 的 path 逐个 raw 下载（见 §1.1）

# 1) 我们的语料
python out/muyky-audit/scripts/parse_ours.py        # -> ours.json
python out/muyky-audit/scripts/index_reports.py     # -> ours_reports.json (6,463 addr / 216 files)

# 2) 三分类
python out/muyky-audit/scripts/compare.py           # -> compare.json
python out/muyky-audit/scripts/classify.py          # -> classified.json (184 条)
python out/muyky-audit/scripts/verify_new.py        # 逐条离线等级

# 3) 字节级裁决（关键）
python out/muyky-audit/scripts/verify_bytes.py      # 21/21 个 *_ORIG 全部 OK
python out/muyky-audit/scripts/scan_literals.py 05EC6EB4 05ED1BF4 ...
```

**复算结论**：他们 21 个 `*_ORIG` 原指令**全部**与我们的镜像逐字节一致（`ok=21 fail=0`）——这是他们仓库里质量最高的一部分；而命名/文档层的 4 组冲突全部落在"人类解释"上，不在字节上。

---

## 数据来源

| 类型 | 路径 |
|---|---|
| 他们的源码快照 | `out/muyky-audit/src/`（67 文件 / 491 KB，含 `tree.json`） |
| 机器可读分类 | `out/muyky-audit/classified.json`、`compare.json`、`ours.json`、`ours_reports.json` |
| 复算脚本 | `out/muyky-audit/scripts/*.py` |
| 我们的地图 | `reports/firmware-map-2026-12-09.md`（§2.8/§2.9/§3.1/§4/§6.2/§7/§8） |
| 前置外部审计 | `reports/web-sweep3-2026-12-09.md`（§3–§5）、`reports/reply-to-muyky-2026-12-09.md` |
| LUT 复算 | `reports/lut-audit-2026-12-09.md`（#1/#12/#16、勘误-3） |
| 密钥/密码 | `reports/pubkey-port.md:36`、`reports/settings-block.md` |
| NAND | `reports/nand-backup-2026-12-09.md:152-156`、地图 §2.8 |
| 按键 | `reports/swallow-study-2026-12-09.md:74`、地图 §4.1–4.5 |
| 镜像 | `out/gx9_dec/03_program.bin`、`05_postboot1.bin`、`06_postboot2.bin`、`07/08/09_postboot*.bin` |
