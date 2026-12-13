# GX9 LUT 管线 · 权威参考手册

> **适用对象**：Panasonic DC-GX9（MC282），固件 **V1.5 / 0x0151**，program 段载入基址 `0x03E80000` [A]。
> **适用载荷线**：`port/gx9/navv28`（真机已验证"取景 + JPEG 都有 look"）、`navv34`（Fn2/直通）、
> `navv36`（青橙真 look 双端）为 LUT 数据通路的真机证据；`navv35`（签名 nonce / 真值日志）、
> `navv39`/`navv40`/`navv41`（胶卷选择器与修复）为离线证据。菜单/OSD/按键/卡加载不在这条通路上，
> 单列 **§11**，并逐条标注 GX80 源码结论 vs GX9 实测。
> **依据**：2026-12-12 的七份报告（`reports/lut-capture|gx9-mirror-builder|lut-boot-timing|ps0c-lut|upstream-lut-deep|navv35|lut-library-*.md`）＋ 2026-12-13 的三份边界调查（`reports/research-ui2-2026-12-13.md`、`reports/nova-src-answers-2026-12-13.md`、`reports/fuchaz-osd-2026-12-13.md`，只用于 §11）＋本手册编写时用 `out/gx9_dec/03_program.bin` 逐指令复核。
> **只读声明**：本手册只新增 `docs/LUT-PIPELINE.md`，没有改任何代码、台账、卡包或报告。
> **复算工具**：`python out/lut-capture/gx9dis.py r <addr> <len>`；`kit/callsites.py`；`out/lut-boot-timing/gate_sim.py`。

---

## 证据分级（全书统一口径）

| 级 | 含义 | 本书里的典型来源 |
|---|---|---|
| **A** | GX9 侧可复算：反汇编/字节、本仓库源码、可在本机重跑的脚本/仿真 | `out/gx9_dec/03_program.bin`（base `0x03E80000`）、`port/gx9/navv35/*`、`tools/cube2novalut.py` |
| **B** | 由 A 直接推出；或上游源码/真机日志明写、但未在 GX9 上独立复算 | 上游 `repo/developer/src/*`、第三方真机记录、用户目视/照片 |
| **C** | 未证：猜测、第三方自述、只在别的机型上成立 | novax9/Muyky 的 release note、未上机的推断 |

> 读法：**地址后面紧跟的 `[A]`/`[B]`/`[C]` 就是该条结论的证据级别。** 没有标级的句子，按所在段落/表格的级执行。
> 为了可读性，流程图、调用链和反汇编片段里的地址**沿用该图/该段首句的级**；逐条地址的证据级见**附录 A**。
> 凡写"未证"的地方，不要在下游代码/文档里升级成事实。

---

## 0. 30 分钟上手（先读这一页）

### 0.1 三句话

1. **GX9 固件没有"实时 LUT"这个功能开关。** 它只有"每份图像镜像里的一段 3D LUT 表"：`image + 0x14E4`，729 个节点 + `flags/value/mode` + 8 字节"变没变"签名 [A]。
2. **我们的载荷做两件事**：在显示 apply 的调用点把这张表写进 section；然后让**固件自己的** apply `0x0403E990` → 门闸 `0x0403E87E` 把它推到硬件 bank [A]。
3. **最容易踩的坑不是写表，是门闸**：当 `mode=7`、该 unit 的"已编程 mode"也是 7、签名又和影子相同时，固件**静默丢弃**这次上传——日志照样显示 apply 了几百次，画面却不动 [A]。

### 0.2 六个必须记住的地址

| 名字 | 地址 | 作用 | 级 |
|---|---|---|---|
| **apply** | `0x0403E990` | 固件每帧的 LUT 提交入口；现读 section，写 bank，调门闸 | A |
| **门闸 / committer** | `0x0403E87E` | 决定"这次要不要真上传 729 节点" | A |
| **签名影子** | `0x06359738 + unit*8` | 固件记住的"上次上传的签名"（每 unit 8 B） | A |
| **已编程 mode 表** | `0x05ECE76C + unit*4` | 固件记住的"该 unit 上次编程的 mode"（4 B/unit） | A |
| **签名比较器** | `0x0423C628` | 比 byte0..2 + `u16@4` + `u16@6`，**忽略 byte3** | A |
| **section 偏移** | `image + 0x14E4` | 3D LUT 段起点；镜像总长 `0x210C` | A |

### 0.3 四条禁令（违反任何一条都可能白忙或伤机）

1. **不写 `sec+0x000`（unit）**：它由固件按图像种类填，我们只读 [A]。
2. **不写 `sec+0xB78 .. sec+0xC1F`**：那是另一个 builder 的 `0xA8` 块，上游明确写"别碰" [B]。
3. **不改 `0x041C7E80` 函数本体**：它是 HOT，每次 develop 都重建 section；只能在它之前/之后接继电器 [A/B]。
4. **打补丁前必须验原字节**：两个 apply 站点的原字是 `fb 37 f7 ff` / `ff f7 eb b8`；不匹配就拒绝安装（fail-closed），绝不盲写 [A]。

### 0.4 30–35 分钟阅读路线

| 分钟 | 读什么 | 读完能做什么 |
|---|---|---|
| 0–5 | §0 + §1 | 说清整条链和三个参与者 |
| 5–15 | §2 + §3 | 看懂 section 每个字节、知道 `get_image` 从哪个池取图 |
| 15–22 | §4 + §5 + §6 | 能定位"写进去了但没上传"的 90% 情况 |
| 22–27 | §7 + §8 | 知道拍照链为什么特殊、表怎么从 `.cube` 来 |
| 27–30 | §9 | 拿到一张卡/一行日志时知道先看哪 5 个字段 |
| 30–35 | §11 | 分清"LUT 没生效"和"菜单/OSD/按键/首启"这四类边界问题（GX80 源码结论 vs GX9 实测） |

### 0.5 如果你现在只想跑通一张卡

```text
1. 用现成转换器出表：python tools/cube2novalut.py my.cube -o NOVALUT.BIN
2. 用现成出卡器：    python tools/mk_lut_cards.py --looks kodak-2383
3. 卡根目录四个文件：GX9LDR.BIN + NOVALUT.BIN + NOVAHOLD.CFG + NOVALANG.BIN
4. NOVAHOLD.CFG 至少要有：AWAY=1  LUTHOOK=1  LUTSTR=4
5. 插卡开机，等 4–6 秒；看取景。没变化先看 §9.3 的决策树。
```

---

## 1. 一张图：从用户选表到屏幕/照片

### 1.1 端到端（文字版）

```text
                         ┌──────────────────────────────┐
 用户选 .cube ──────────►│ tools/cube2novalut.py        │
 (任意 2³..65³)           │ 重采样到 9³ / 打包 / CRC / serial │
                         └──────────────┬───────────────┘
                                        ▼
                              NOVALUT.BIN (2948 B)
                                        │
   SD 卡根目录:  GX9LDR.BIN  +  NOVAHOLD.CFG  +  NOVALUT.BIN  +  NOVALANG.BIN
                                        │ 插卡开机；loader 校验 GX9S 自检
                                        ▼
 载荷 entry(): cfg_load() ──► lut3d_init()
                                 ├─ parse_card(): 读 NOVALUT.BIN，校验 magic/version/nodes/mode/flags/CRC
                                 ├─ navv35: 读 0x06359738[0/1] 的影子 → 给 serial 加每趟 nonce
                                 └─ capture_orig(): 只读原 section（释放时还原）
                                        │
                              SETTLE(默认 3000 ms) → install()
                                        │  打两个 apply 站点 → 跳板 0x03E9F0EC
                                        ▼
   每帧显示 apply: 0x0403F31E (LR=0x0403F322) ──┐
                                                 ├─► relay 写 section(image+0x14E4)
   回放/固定图 apply: 0x0403F7B6 (LR=0x0403E07A) ┘   （fixed: flags/mode=0 + D-cache clean）
                                        │
                                        ▼
             固件 apply 0x0403E990：现读 section
                ├─ 0x04040D00 → 0x040466C4  写 bank 控制字（unit/value/flags）
                ├─ 0x04040D0C → 0x04046706  清 bank
                └─ 门闸 0x0403E87E
                       ├─ 上传：0x0403E828(8 段描述符) → 0x04040D18 → 0x04046828
                       │        → staging 0x05EEE9FC（再交给硬件/DMA）
                       └─ 丢弃：直接 return（日志 lutf 仍然 +1）
                                        │
                                        ▼
            显示 bank: 0x7C028000 / 0x7C028E00（unit 0 / 非 0）
            拍照: 0x041C7E80 重建 still section（样式 mode/flags）→ JPEG（消费者未定，见 §7.6）
```

### 1.2 八个步骤，各自谁负责

| # | 步骤 | 发生什么 | 关键地址/文件 | 级 |
|---|---|---|---|---|
| 1 | 用户选表 | 选一条 look（.cube 或现成卡） | 任意外部 `.cube` | — |
| 2 | 打包 | 重采样到 9³、按 8 子格打包、算 CRC 与 serial | `tools/cube2novalut.py` | A |
| 3 | 卡文件 | 四个文件放 SD 根目录 | `GX9LDR.BIN` / `NOVAHOLD.CFG` / `NOVALUT.BIN` / `NOVALANG.BIN` | A |
| 4 | 载荷读入 | 卡挂载 → entry → `parse_card()` → 读影子 → 算 nonce | `parse_card()`，`0x06359738` | A |
| 5 | 写 section | 显示 apply 的 relay 每帧写 729 节点 + flags/mode/签名 | 站点 `0x0403F31E`；relay `0x03E9F0EC` | A |
| 6 | 门闸 | `mode=7` + 签名"变没变" + 模式表"编程没编程" 三者决定上传 | `0x0403E87E` | A |
| 7 | 上传硬件 | 8 段描述符 → 729 节点搬进 staging；bank 控制字单独写 | `0x0403E828` / `0x04040D18` / `0x04046828` / `0x05EEE9FC` | A（staging 消费者 B/C） |
| 8 | 显示/编码 | 显示块读 bank；拍照/编码链另有 builder + 未知消费者 | `0x7C028000` / `0x7C028E00`；`0x041C7E80` | A / B |

**上电时间轴（A，源码顺序 + 真机日志）**：

```text
t≈0      卡挂载 → entry() → payload_verify（GX9S 自检；唯一静默返回点）
         → init_mem → ui_init → cfg_load → SAFE/IDGATE → lut3d_init()
         → dly_tsk(SETTLE=3000 ms)
t≈3.0 s  rec_load(RO_SCR_LCD) 轮询（250 ms 一次，最多 10 s）
t≈3.x    probe_run()（只读）→ install()（打两个 apply 站点）
          → lut3d_menu_apply(1,1)（第一次写 section）
t≈4–6 s  第一次显示 apply；之后每帧 relay 写同一份字节
t≈8.4 s  第 200 帧的周期摘要（navv31+ 的 `when=final`）
```

> 关键：**SETTLE 只决定"我们什么时候开始写"**，不决定"写了有没有用"；生效与否在门闸（§6）。
> 第一次可能被消费的最早时刻 = install 完成后的第一次 apply；反相卡在这之前不该有任何变化。

### 1.3 与上游 GX80 的结构差异（为什么 hook 挂在"消费者"）

| | 上游 NOVA（GX80） | GX9（本管线） |
|---|---|---|
| 写在哪 | 每份图像镜像 `image+0x14E4` | 同一位置 |
| 注入点 | **生产者**：`0xE6842` 的 `bl 0xF7024`（造镜像的单点） | **消费者**：apply 的两个调用点（`0x0403F31E` / `0x0403F7B6`） |
| 覆盖 | 任何吃这份镜像的通路（取景/视频/拍照） | 只有走到 apply 的通路；拍照链是另一条 builder |
| 真机结果 | live view + JPEG 都带 look（上游自述）[B] | navv28 真机：取景 + JPEG 都带 [B]；机制见 §7.6 |

> 上游报告 `reports/upstream-lut-deep-2026-12-12.md` 的结论是"GX9 没有 `0xF7024` 那种 `(type,index)` 单点构造器" [A]：
> `0x0405056C` 只查表不构造；最接近的整镜像单点是 `0x041BA9EC`（`memcpy 0x210C`，克隆 live→still）[A/B]。
> 这就是为什么我们不能像 GX80 那样"在生产者出口一写、两条通路都吃到"——GX9 上 producer 与 consumer 是分开的。

### 1.4 三条链的分工（别混）

| 链 | 入口 | 对 section 做什么 | 对硬件做什么 |
|---|---|---|---|
| **显示 apply（dispatcher）** | `0x0403F31E`（`bl`，LR `0x0403F322`） | relay 写我们的表（flags 7 / mode 7 / 729 节点 / 签名） | 走 apply → 门闸 → bank/staging |
| **固定图/回放 apply** | `0x0403F7B6`（`b.w`，LR `0x0403E07A`） | relay 把 flags/value/mode **清 0**，节点/签名不动 | 走 apply；门闸见 mode 0 直接返回（但 bank 控制字/清 bank 已执行） |
| **拍照 builder** | `0x04051BDC → 0x040513BC → 0x041D09C0 → 0x041C7E80` | 固件自己重建：unit 归一化、mode=样式码、flags=样式表值；只有 PS `0x0C` 才搬 729 节点 | **链上没有 apply/committer**（静态闭包 0 命中）[A] |

---

## 2. 数据结构：`section = image + 0x14E4`

### 2.1 镜像与 section 的位置

```text
image 镜像（0x210C 字节，4 字节对齐）
  +0x0000  ...                        图像描述符主体
  +0x14D0  u32   (0x041D10BC 写的标志，和 record[4] 有关)          [A]
  +0x14D4  u16   strength（sec[4]==7 时 0x83，否则 0x80）          [A]
  +0x14D8  ...
  +0x14E4  ┌─────────── LUT section 起点（0xC20 字节到 +0x2104）───────────┐
           │ +0x000  u32 unit                                            │
           │ +0x004  u8  flags                                           │
           │ +0x005  u8  pad5                                            │
           │ +0x006  u16 value                                           │
           │ +0x008  u32 mode                                            │
           │ +0x00C  729 × u32 nodes（2916 B）                           │
           │ +0xB70  u8[8] signature                                     │
           │ +0xB78  u8[0xA8] 别的 builder 的块（禁写）                  │
           └─────────────────────────────────────────────────────────────┘
  +0x2054  = sec+0xB70（签名的镜像地址；PS 0x0C 分支会写这里）      [A]
  +0x205C  = sec+0xB78（0xA8 邻块起点，禁写）                        [A]
  +0x2104  8 B   紧跟 section 的效果块（由 0x0403F7C2 处理）          [A]
  +0x210C  image 结束
```

**算术闭合** [A]：`0x14E4 + 0xC20 = 0x2104`；`0x00C + 729*4 = 0xB70`；`0xB70 + 8 = 0xB78`。
`image + 0x2054` **就是** `sec + 0xB70`，不是独立的 model/version 字段（见 §2.2 的勘误行）。
我们只碰 `+0x000 .. +0xB77`（含签名）；`+0xB78..+0xC1F` 是邻块。

### 2.2 逐字段表：谁写、谁读、位含义

| 偏移 | 大小 | 字段 | 谁写 | 谁读 | 含义/位 | 级 |
|---|---|---|---|---|---|---|
| `+0x000` | u32 | **unit** | `0x041C7E80`：`kind!=0 ? 1 : 0`（`0x041C7E9E/0x041C7EDC`）；`0x0403EBBE`→`0x0403EAAE` 清 0；`0x0405B3E4` 对 kind 4 单图写 1 | apply `0x0403E996`；门闸 `0x0403E884/0x0403E89E`（只认 0/1，其它按 0）；`0x040466C4` 经描述符选 bank；`0x04046828` 选 staging 偏移 | 选择 bank 组与"影子/mode 表"下标。**不是"0=取景/1=拍照"**，见 §3.4 | A |
| `+0x004` | u8 | **flags** | relay：dispatcher 写 `0x07`，fixed 写 `0x00`；`0x041C7E80` 先清 0，尾部按样式表写（mode 7 → `0x05`）；上游写 `0x07` | apply `0x0403E9A0..0x0403E9B6` 只取 bit0/1/3；`0x041D10BC` 读 `image+0x14E8` 判 `==7` | bit0=enable；bit1=Y 也走 LUT（0x05/0x07 的唯一差别）；bit2=**从不读**；bit3=有符号 6-bit 增量（C） | A |
| `+0x005` | u8 | pad5 | 我们的写入按 0 处理；固件不读 | — | 不要单独写它；按 u32 整字写 `+4` 时它自然为 0 | A |
| `+0x006` | u16 | **value** | relay 写 0；`0x041C7E80` 尾部写样式表的 value（mode 7 表项 = 0） | apply `0x0403E99A`；`0x040466C4` 写进 bank 的 value 寄存器 | 所有 ROM 模式为 0；非 0 的语义未证（N5） | A（管道）/ C（非零语义） |
| `+0x008` | u32 | **mode** | relay 写 7；`0x041C7E80` 写样式码（0/1/2/3/5/6/8/0x1B/0x23/0x25/0x26/0x27…），PS 0x0C 分支写 7 | 门闸 `0x0403E896`（必须 7 才比签名）、`0x0403E8C0/0x0403E8D4`；`0x0403F580` 取样式表 value | `0`=关；`1..0x4D`=固件样式/ROM 表；`7`=custom（节点取自本段）；`0x4E`=门闸里"每次都重传"的特例（C 语义） | A |
| `+0x00C` | 2916 B | **nodes** | relay 整段写；`0x041C7E80` 只在 PS 0x0C 分支搬 8 段；其它情况**保留旧节点** | 门闸 `0x0403E8DC`（base=`sec+0xC`）→ `0x0403E828` 8 段描述符 → `0x04046828` 搬 staging | 729 × u32：低 16 位 = Y，高 16 位 = Cr 按位或 `Cb<<6`（6-bit）；8 子格见 §2.4 | A |
| `+0xB70` | 8 B | **signature** | relay / 上游 apply 写；**PS 0x0C 分支的 `0x041C7E80` 会把 `record[0x190/0x194]` 写到 `+0xB70/+0xB74`**（其它分支不写，保留上一次签名） | `0x0423C628`（门闸唯一调用点 `0x0403E8AA`）；日志 `lutsig/lutshadow` | 只比 byte0..2 + u16@4 + u16@6；byte3 被忽略；格式见 §2.5 | A |
| `+0xB78` | 0xA8 | 邻块 | 别的 builder（上游称 `0x16252A`） | 别的 builder | **禁写**；上游明确"别碰" | B |
| `image+0x2054` | 8 B | = **`sec+0xB70`（签名）** | PS 0x0C 分支由 `0x041C7E80` 写（源 `record[0x190/0x194]`） | 门闸按签名比较；全镜像没找到别的读点 | **不是独立的 model/version 字段**：地址算术就是签名位；源对（`0x05F7EB70`）称 model/version，语义 C | A（算术/写）/ C（语义） |

**apply 读 section 的原始指令**（A）：

```asm
0403E996: 00 68         ldr   r0, [r0]        ; sec[0] = unit
0403E99A: e0 88         ldrh  r0, [r4, #6]    ; sec[6] = value
0403E9A0: 20 79         ldrb  r0, [r4, #4]    ; sec[4] = flags
0403E9C2: 02 f0 9d f9   bl    #0x04040D00     ; -> 0x040466C4 写 bank
0403E9C8: 02 f0 a0 f9   bl    #0x04040D0C     ; -> 0x04046706 清 bank
0403E9CE: ff f7 56 ff   bl    #0x0403E87E     ; 门闸
```

### 2.3 flags 位语义（★ 0x05 / 0x07 的坑）

`0x040466C4` 把 apply 的栈描述符拼成 bank 控制字：

```text
control = flags.b0
        | flags.b1 << 1
        | flags.b0 << 2      ← bit2 来自 flags 的 bit0，不是 flags 的 bit2
        | flags.b3 << 3
```

| flags | 二进制 | 含义 | 结果 |
|---|---|---|---|
| `0x00` | 000 | 关 | 不启用 LUT（fixed 路径用） |
| `0x05` | 101 | bit0 + bit2（bit2 被忽略） | **只应用色度（chroma-only）**；亮度还是原图 |
| `0x07` | 111 | bit0 + bit1 + bit2 | **完整 Y+Cb+Cr**（我们和上游都用这个） |

要点 [A/B]：

- `0x05` 与 `0x07` **只差 bit1**；`0x040466C4` 的 b1 单独进控制字 bit1。
- `flags` 的 **bit2 从不被读**；把 `0x05` 改成 `0x07` 是"打开亮度 LUT"，不是"改 bit2"。
- 固件自己的"自定义 LUT"样式表项（`0x04693244[7]`）给的就是 **`flags=0x05`** [A]——所以拍照 builder 重建后默认丢 Y；要完整 look 必须在 builder 之后覆盖成 `0x07`（§7.5）。
- `flags` 必须按**字节**写；把它当 u32 写会同时写掉 `+5/+6/+7`，其中 `+6` 是 value [A]。

### 2.4 729 节点的 8 个子格

节点区不是线性 `iy/icb/icr`，而是 8 个奇偶子格，顺序固定为 `{0,4,1,2,5,6,3,7}` [A]：

| 子格 i | 节点数 | 相对 `sec+0xC` 的偏移 | 结束 |
|---|---|---|---|
| 0 | 125 | `+0x000` | `+0x1F4` |
| 1 | 100 | `+0x1F4` | `+0x384` |
| 2 | 100 | `+0x384` | `+0x514` |
| 3 | 80 | `+0x514` | `+0x654` |
| 4 | 100 | `+0x654` | `+0x7E4` |
| 5 | 80 | `+0x7E4` | `+0x924` |
| 6 | 80 | `+0x924` | `+0xA64` |
| 7 | 64 | `+0xA64` | `+0xB64` |

合计 `125+100+100+80+100+80+80+64 = 729`；`+0xB64` 相对 section 是 `0xB70`，正好接签名 [A]。
每个节点是 4 B：`u16 a=Y`、`u16 bc=Cr | (Cb<<6)`；`a` 6-bit，`bc` 12-bit [A]。
**不要按 `(iy*9+icb)*9+icr` 线性重排**——那是源表顺序，不是硬件顺序；恒等表看不出差别，非对称表会错 727/729 个节点
（本仓库 `test_lut3d_pack.py` 把上游 `lut3d.c` 与本实现同表比对过）[A]。

### 2.5 8 字节签名：格式与比较规则

```text
sig[0] = serial        & 0xFF
sig[1] = (serial >> 8) & 0xFF
sig[2] = (serial >>16) & 0xFF
sig[3] = 'L' (0x4C)                  ← 比较器忽略
sig[4] = (0x5800 | (serial>>24)) & 0xFF   ← u16@4 低字节
sig[5] = 0x58                        ← u16@4 高字节
sig[6] = 0x33 ('3')                  ← u16@6 低字节
sig[7] = 0x4C ('L')                  ← u16@6 高字节
```

- `serial` 的高 8 bit 编码"表身份/强度档"：rung 4 = 卡文件的高字节；rung 0..3 = `0x4D+rung` [A]。
- 比较器 `0x0423C628` 只读：`byte0`、`byte1`、`byte2`（`ldrsb`，但只做相等比较）、`u16@4`、`u16@6`；**不读 byte3** [A]。
- 任何一处不同 → 返回 1（"变过"）；全部相同 → 返回 0（"没变"）。
- 例：卡 serial `0x5449564E`（反相卡）→ 签名 `4e 56 49 4c 54 58 33 4c` = `NVILTX3L` [A]。
- 例：卡 serial `0x1773710F`（柯达 2383）→ 签名 `0f 71 73 4c 17 58 33 4c` [A]。

### 2.6 代码片段①：读 section

```c
/* 直接用整数地址，便于在 payload（无 libc）和 host 工具里共用。
 * host 上把 RD* 换成 memcpy/uintptr_t 即可。 */
typedef unsigned char  u8;
typedef unsigned short u16;
typedef unsigned int   u32;

#define LUT_SEC_OFF  0x14E4u
#define LUT_SIG_OFF  0xB70u
#define LUT_NODES    729u
#define LUT_SEC_LEN  0xC20u
#define LUT_USE_LEN  0xB78u

#define RD8(a)   (*(volatile u8  *)(a))
#define RD16(a)  (*(volatile u16 *)(a))
#define RD32(a)  (*(volatile u32 *)(a))
#define WR8(a,v) (*(volatile u8  *)(a) = (u8)(v))
#define WR16(a,v)(*(volatile u16 *)(a) = (u16)(v))
#define WR32(a,v)(*(volatile u32 *)(a) = (u32)(v))

static void lut_read_sec(u32 image, u32 *unit, u8 *flags, u16 *value,
                         u32 *mode, u8 sig_out[8])
{
    u32 sec = image + LUT_SEC_OFF;
    u32 i;
    *unit  = RD32(sec + 0x000);
    *flags = RD8 (sec + 0x004);
    *value = RD16(sec + 0x006);
    *mode  = RD32(sec + 0x008);
    for (i = 0; i < 8; i++) sig_out[i] = RD8(sec + LUT_SIG_OFF + i);
}
```

> 说明：`u32 image` 是镜像基址。payload 里已有 `p_peek8/16/32` 与 `p_poke*`，功能等价；host 工具里直接解包文件即可。
> 读 `sig_out` 后可用 §6.6 的 `lut_sig_equal` 与影子比较。

### 2.7 代码片段②：写整段表

```c
static void lut_sig_bytes(u8 s[8], u32 serial)   /* 见 §2.5 */
{
    s[0] = (u8)serial;
    s[1] = (u8)(serial >> 8);
    s[2] = (u8)(serial >> 16);
    s[3] = 'L';
    s[4] = (u8)(0x5800u | (serial >> 24));
    s[5] = (u8)((0x5800u | (serial >> 24)) >> 8);
    s[6] = 0x33;
    s[7] = 0x4C;
}

/* packed: 1458 个 u16（=729 个 u32），已经是硬件子格顺序（§8.8 的 pack 输出）。
 * 只写 +0x004..+0xB77；unit(+0x000) 与 +0xB78 之后一个字节都不碰。 */
static void lut_write_sec(u32 image, const u16 *packed, u32 serial)
{
    u32 sec = image + LUT_SEC_OFF;
    volatile u32 *dst = (volatile u32 *)(sec + 0x00C);
    u8 sig[8];
    u32 i;

    for (i = 0; i < LUT_NODES; i++)
        dst[i] = (u32)packed[2 * i] | ((u32)packed[2 * i + 1] << 16);

    WR8 (sec + 0x004, 0x07);   /* b0|b1|bit2(ignored)：完整 Y+Cb+Cr */
    WR8 (sec + 0x005, 0x00);
    WR16(sec + 0x006, 0x0000); /* value = 0 */
    WR32(sec + 0x008, 0x00000007u); /* mode = 7 custom */

    lut_sig_bytes(sig, serial);
    for (i = 0; i < 8; i++) WR8(sec + LUT_SIG_OFF + i, sig[i]);
}
```

> **缓存**：上面只是 CPU 写。display relay 路径不额外做 D-cache clean（现有实现如此）；fixed 路径由 relay 自己 clean `0xC20` 字节 [A]。
> 若你在任务上下文里"写完立刻 apply"，照 `lut_relay.S` 的现有做法办，不要自己发明第二条缓存序列。

### 2.8 必须知道的邻块

- `sec+0xB78 .. sec+0xC1F`（`0xA8`）是另一个 builder 的块；上游注释"属于 builder `0x16252A`，别碰" [B]。
- `image+0x2054` 就是 `sec+0xB70`（签名，8 B）；PS `0x0C` 分支由 `0x041C7E80` 从 `record[0x190/0x194]` 写入。不要再把它当"另一个 model/version 块" [A（地址算术）/ C（语义）]。
- `image+0x2104` 的 8 B 效果块由 `0x0403F7C2` 处理（`movw #0x2104; add r0,r4; bl 0x0403F7C2`）[A]；它不是 LUT 段。
- `image+0x14D0/0x14D4` 是拍照强度字段，`0x041D10BC` 会写；不要拿来当 section 控制字 [A]。

---

## 3. 三池与 `get_image`

### 3.1 调用约定

```c
u8 *get_image(u32 kind /* r0 */, u32 index /* r1 */);
```

- **纯查表**：返回 `base + clamp(index) * 0x210C`；不构造、不初始化、不写任何字段 [A]。
- `index` 越界**不会报错**，直接钳到 `0` [A]。
- `kind` 是"池编号/通道号"，不是"场景"；9 以上也合法（AVIO 通道 `0x22/0x23` 就走这条）[A]。
- 函数入口 `0x0405056C`；`cmp r0,#9; bhs` 后是 `tbb` 跳转表（表在 `0x04050574`）[A]。

### 3.2 三组静态池

| kind | 池基址 | 槽数 | 越界钳位 | 级 |
|---|---|---|---|---|
| `0` | **`0x0738D028`** | 8 | `cmp r1,#8; blo` 否则 `movs r1,#0` | A |
| `1,2,3` | **`0x0739D888`** | 164 (`0xA4`) | `cmp r1,#0xA4; blo` 否则 `0` | A |
| `>=9`（含 AVIO `0x22/0x23`） | **`0x0739D888`** | 164 | 同上 | A |
| `8` | **`0x074F0438`** | 1 | 不乘步长，直接返回基址 | A |
| `4,5,6,7` | 跳到别的模块 | — | `0x0405B126 / 0x04269A6E / 0x0426A7EC / 0x0426A340` | A |

字面量证据（A）：`0x04050628 = 0x0738D028`、`0x04050630 = 0x0739D888`、`0x0405062C = 0x074F0438`。
步长证据（A）：`0x04050584 movw r0,#0x843`、`0x04050588 muls r1,r0,r1`、`0x040505B0 add.w r0,r0,r1,lsl #2`
⇒ `index * 0x843 * 4 = index * 0x210C`。

### 3.3 槽地址公式（可直接用）

```c
#define LUT_IMG0_BASE   0x0738D028u   /* kind 0, 8 slots      */
#define LUT_IMG1_BASE   0x0739D888u   /* kind 1/2/3/>=9, 164  */
#define LUT_IMG8_BASE   0x074F0438u   /* kind 8, 1 slot       */
#define LUT_IMG_STRIDE  0x210Cu

static u32 lut_image_ptr(u32 kind, u32 index)
{
    if (kind == 8u) return LUT_IMG8_BASE;
    if (kind == 0u) {
        if (index >= 8u) index = 0u;
        return LUT_IMG0_BASE + index * LUT_IMG_STRIDE;
    }
    if (kind == 1u || kind == 2u || kind == 3u || kind >= 9u) {
        if (index >= 164u) index = 0u;
        return LUT_IMG1_BASE + index * LUT_IMG_STRIDE;
    }
    return 0u;   /* kind 4..7: 固件跳到别的模块，不在本表 */
}

static u32 lut_section_of(u32 kind, u32 index)
{
    u32 image = lut_image_ptr(kind, index);
    return image ? image + 0x14E4u : 0u;
}
```

> `kind 4..7` 不在这三个池里；上面的函数只是把 0/1/2/3/8/>=9 的规则写清楚。真正的 payload 里直接调用固件 `0x0405056C` 更稳，不要自己复制这张表。

### 3.4 谁用哪个池（这是最容易理解错的点）

| 路径 | `kind`/通道 | 池 | unit（`0x041C7E80` 归一化后） | 级 |
|---|---|---|---|---|
| 显示/AVIO 输出（通道 `0x22/0x23`） | `>=9` → 164 池 | `0x0739D888` | apply 读到什么就是什么（通常 0 或 1） | A |
| 拍照 wrapper `0x04051BDC` | **`kind = 0`**（`strb r6(=0)`） | `0x0738D028`（8 槽） | **0** | A |
| 别的 develop wrapper（如 `0x04050C66 → 0x040508FC`） | `kind = 8` | `0x074F0438`（单张） | 由 builder 写 | A |

**结论**：`unit = (record[4] != 0)` 只是"这个 image 属于 kind 0 还是非 0"的归一化，**不是**"取景/拍照"。
拍照主路径（`0x04051BDC`）写的是 `unit 0`；所以任何"`unit 1` 就是照片"的代码/文档都不可信 [A]。
"0 = live view、1 = stills" 是第三方规范的归纳，不是本镜像的代码事实 [C]。

### 3.5 常见误解

| 误解 | 事实 | 级 |
|---|---|---|
| "`get_image` 会造一份镜像" | 不会；只做 `base + index*0x210C`，没有 `memcpy`、没有初始化 | A |
| "只有 kind 0/1 两个池" | 三组池 + kind 4..7 外跳 + kind≥9 复用 164 池 | A |
| "`kind` 越界会返回 NULL" | 不会；钳到 0，照样返回有效指针 | A |
| "拍照和取景一定用同一个 image" | 不一定；显示走 164 池（通道 ≥9），拍照 wrapper 走 8 池（kind 0）。是否共享 slot 要看具体 wrapper | A/B |

---

## 4. 两个 apply 站点

### 4.1 总表

| | 站点 A（dispatcher） | 站点 B（fixed image） |
|---|---|---|
| 指令 | `0x0403F31E: bl 0x0403E990` | `0x0403F7B6: b.w 0x0403E990` |
| 原 4 字节 | `fb 37 f7 ff` | `ff f7 eb b8` |
| apply 入口的 LR | **`0x0403F322`** | **`0x0403E07A`**（不是 `b.w` 的下一条！见 §4.6） |
| 调用者 | AVIO 输出任务（通道 `0x22/0x23`）→ `0x0403D77A` → `0x0403D2A6` → `0x0403E042` → `0x0403EE68` → `0x0403F31E` | `0x0403E042`（`byte[desc+0x138]==0xff`）→ `0x0403E076 bl 0x0403F71E` → `0x0403F71E` 尾跳 |
| 覆盖场景 | 取景/显示/接显示输出的 develop（"显示一张图"的低频分发器） | 回放、auto-review、固定图（没有 AVIO 通道号的图） |
| relay 行为 | 写我们的整段表（flags 7 / value 0 / mode 7 / 729 节点 / 签名） | 把 flags/value/mode **清 0**，节点/签名/unit 不动；D-cache clean `0xC20`；`apfix++` |
| 级 | A | A |

全镜像只有这两条 `bl/blx/b.w` 指向 `0x0403E990`；也没有 4 字节函数指针字面量引用它 [A]。
两个站点被改成同一条 8 字节跳板 `0x03E9F0EC`（`ldr.w pc,[pc,#0]` + `.word relay|1`），relay 靠 LR 分流 [A]。

### 4.2 路径 A：dispatcher / 显示链

```text
0x03F6FA42  AVIO 输出任务，通道 0x23，消息类型 0x36
0x03F6FB14  AVIO 输出任务，通道 0x22，消息类型 0x35
   -> 0x0403D77A  develop 分发器
   -> 0x0403D2A6  显示/develop 主体
   -> 0x0403E042  通道分支（见下）
   -> 0x0403EE68  按 channel/index 解析出 image（内部 bl 0x0405056C）
   -> 0x0403F31E  bl apply
```

`0x0403E042` 的分支条件（A）：

```asm
0403E048: ldrb.w r0, [r0, #0x138]   ; desc+0x138
0403E04E: cmp    r0, #0xff
0403E050: beq    #0x0403E06C        ; == 0xff -> 路径 B（固定图）
; 否则：
0403E05E: ldrd   r1, r2, [r4, #0x13c]  ; r1 = channel, r2 = index
0403E062: bl     #0x0403EE68           ; -> 0x0403F31E -> apply
0403E066: b      #0x0403E07A
```

两条 AVIO 通道的状态指针不同：通道 `0x23` 用 `0x063575C4`，通道 `0x22` 用 `0x06357BB4` [A]。
注意：路径 A 是"显示/输出"链，**不是拍照编码链**；静态调用图里没有从拍照 record 到它的边 [A]。

### 4.3 路径 B：fixed image / 回放

```asm
0403E06C: cmp    r5, #0x22
0403E06E: beq    #0x0403E074
0403E070: movs   r0, #1
0403E072: b      #0x0403E076
0403E074: movs   r0, #0
0403E076: bl     #0x0403F71E      ; 返回地址 = 0x0403E07A
```

`0x0403F71E` 的要点（A）：

```asm
0403F71E: push {r4,r5,r6,lr}
0403F722: beq  #0x0403F7BA       ; r0==0 时换另一个固定 image
0403F724: ldr  r4, [pc,#0x10c]   ; -> 0x0635B854（固定 image）
0403F728: bl   #0x0403F5BC       ; 先清固定 image 的一堆字段
...
0403F7AC: movw r0, #0x14E4
0403F7B0: add  r0, r4            ; sec = image + 0x14E4
0403F7B2: pop.w {r4,r5,r6,lr}    ; 恢复调用者 LR = 0x0403E07A
0403F7B6: b.w  #0x0403E990       ; 尾跳 apply；LR 仍是 0x0403E07A
```

**关键**：`0x0403F7B6` 的 `b.w` 自身不会设置 LR；LR 是 `0x0403F71E` 在 `pop.w` 里恢复出来的 `0x0403E07A`。
所以 relay 里比较的是 **`lr & ~1 == 0x0403E07A`**，不是 `0x0403F7BA` [A]。固定 image 的主地址是 `0x0635B854` [A]；
另一条分支（`r0==0`）在 `0x0403F7BA` 换 image，字面量 `0x0403F838 = 0x06359748` [A]。

### 4.4 relay 的分流与两种行为

`0x03E9F0EC` 的 8 字节跳板跳到 `lut3d_relay`（`port/gx9/navv35/lut_relay.S`）[A]。硬约束：

- **零栈**：不碰 SP（无 push/pop/sub sp/add sp）；所有值在 `r0-r3/r12`；
- **不写 LR**：最后 `bx r3` 尾调 apply（`r3 = 0x0403E991`），LR 原样留给 apply 的 `pop {r4,pc}`；
- **无 `bl/blx`**：D-cache clean 是内联的 `DCCMVAC` 循环。

分流逻辑：

```text
if ((lr & ~1) == 0x0403E07A) {           // 固定图路径
    if (probe_only) goto call;
    if (!(sec 4 字节对齐 && 0x04000000 <= sec < 0x40000000)) goto call;
    sec[4..7]  = 0;                      // flags=0, value=0
    sec[8..0xB]= 0;                      // mode=0
    dcache_clean(sec, 0xC20); dsb sy;
    g_lut3d_apfix++;
} else {                                 // dispatcher 路径
    if (probe_only || !ready || !on) goto call;
    if (sec 不合法) goto call;
    // 写 2916 B 节点 + flags 0x07 / value 0 / mode 7 / 8 B 签名
    g_lut3d_writes++;                    // apbl= / lutr=
}
call: bx apply
```

要点：

- 固定图路径**不清节点、不清签名、不写 unit**；它只清控制字，让回放/固定图不套 look，也避免"回放二次上色" [A]。
- dispatcher 路径写的是**固件递进来的那个 `sec`**，不是固定槽；所以显示哪个 image，就写哪个 section [A]。
- relay 是**每帧**跑的（真机 `lutf=450` / 8.4 s ≈ 53/s）[A]；门闸决定要不要真上传（§6）。

### 4.5 为什么两个站点都必须装

- 只装 A：路径 B（回放/固定图）仍然会 apply 一个**还留着我们节点和 mode 7**的 section；结果固定图/回放被染色，或者至少行为不可控 [A/B]。
- 只装 B：取景没人写表。
- 两个都装 + 分流：A 写、B 清；这是 navv20 之后稳定下来的设计 [A]。

### 4.6 LR 陷阱（很多人会在这里写错）

| 你可能以为 | 实际 |
|---|---|
| `0x0403F7B6` 是 `b.w`，所以 apply 的 LR 是 `0x0403F7BA` | 不是。`0x0403F71E` 先 `pop.w {r4,r5,r6,lr}` 恢复成 `0x0403E07A`，再尾跳；apply 看到的是 `0x0403E07A` |
| 比较 LR 时直接用 `lr` | 要 `bic r1, lr, #1`；Thumb 返回地址 bit0 可能置位 |
| `0x0403E07A` 是 `bl 0x0403F71E` 的返回地址，所以它不是"站点" | 对，站点是 `0x0403F7B6`；`0x0403E07A` 是**运行时 LR**，用于分流，不是补丁地址 |

### 4.7 安装时的原字节校验（fail-closed）

| 检查 | 期望 | 失败后果 | 级 |
|---|---|---|---|
| 站点 A 4 字节 | `fb 37 f7 ff` | 返回 `LUT_WHY_SITE`，不装 | A |
| 站点 B 4 字节 | `ff f7 eb b8` | 返回 `LUT_WHY_SITE2`，不装 | A |
| 跳板槽 `0x03E9F0EC` | 全 `0xFF` 或已是本构建跳板 | `LUT_WHY_SLOT`，不装 | A |
| 跳板形状 | `ldr.w pc,[pc,#0]` + 目标字 | `LUT_WHY_BLOB`，不装 | A |
| BL 编码/回读 | 编码后再解码 == 目标；写后回读一致 | `LUT_WHY_ENC` / `LUT_WHY_READBK` | A |
| 站点回读 | 写后读回 == 跳板分支 | `LUT_WHY_VERIFY`，不装 | A |

> 站点 A/B 的邻居也不要被别的补丁占用；安装器只接受"原字"或"本构建留下的字"（收养），其它一律拒绝。
> 这就是为什么换一版载荷后第一次开机可能"没装上"：站点里是上一版的 B.W，新载荷如果不收养就会拒绝（第三方真机踩过，B）。

---

## 5. 推硬件链

### 5.1 链图

```text
apply 0x0403E990
  ├─ 0x04040D00 ─► 0x040466C4   写 bank 控制字（unit/value/flags → 0x7C028000/0x7C028E00 组）
  ├─ 0x04040D0C ─► 0x04046706   清 bank（0x7C028008 / 0x7C028E04 = 0）
  └─ 门闸 0x0403E87E
        ├─ 0x0403E828(sp, sec+0xC)   生成 8 段描述符（125/100/100/80/100/80/80/64）
        ├─ 0x04040D18 ─► 0x04046828   把节点搬进 staging 0x05EEE9FC
        └─ （硬件/DMA 消费 staging，未证）
```

### 5.2 apply 里逐条发生什么

`0x0403E990`（A，入口 0x20 字节栈帧）：

1. 从 `sec` 现读 `unit`（`+0`）、`value`（`+6`）、`flags`（`+4`，拆 bit0/1/3），装进栈描述符 `sp+0..+0x18`；
2. `0x04040D00` → `0x040466C4`：按 `unit` 选寄存器组，写 **value** 和 **control** 两个 16-bit 寄存器；
3. `0x04040D0C` → `0x04046706`：把 bank 的 `+8`（unit 0）/`+4`（unit 非 0）写 0（清 bank）；
4. `0x0403E87E`：门闸（§5.3）；
5. 返回 `r0 = 0xB54`（固定返回码，不是错误）。

**注意顺序**：控制字和清 bank 是**每帧无条件**做的；门闸只决定"729 节点要不要搬进 staging"。
所以"bank 控制字已经写了"不等于"节点已经上传" [A]。

### 5.3 门闸 `0x0403E87E`：精确伪代码

```c
/* 外部记账（固件 RAM；本文只读） */
static u8  shadow[2][8];       /* 0x06359738 + unit*8 */
static u32 mode_table[2];      /* 0x05ECE76C + unit*4 */

u32 gate(u8 *sec)
{
    u32 unit_raw = RD32(sec + 0x000);
    u32 unit     = (unit_raw == 0u) ? 0u : (unit_raw == 1u ? 1u : 0u);
    u32 changed  = 0u;
    u32 mode     = RD32(sec + 0x008);
    u32 tmode;

    if (mode == 7u) {                                   /* 0x0403E896..0x0403E89A */
        if (!lut_sig_equal(sec + 0xB70, shadow[unit])) {/* 0x0423C628（§6.6） */
            memcpy(shadow[unit], sec + 0xB70, 8);       /* 0x0403E8B8（ARM memcpy） */
            changed = 1u;                               /* r6 = 1 */
        }
    }

    tmode = mode_table[unit];                           /* 0x0403E8C0 */
    if (mode != tmode) {                                /* 0x0403E8C6..0x0403E8C8 */
        if (mode != 0u) {
            mode_table[unit] = mode;                    /* 0x0403E93E */
            goto upload;                                /* 0x0403E942 -> 0x0403E8D4 */
        }
        /* mode==0 且 table!=0：落到下面的 0x4E 检查 */
    }
    if (tmode == 0x4Eu) {                               /* 0x0403E8CC..0x0403E8CE */
        mode_table[unit] = mode;                        /* 0x0403E93E */
        goto upload;                                    /* 总是重传一次 */
    }
    if (!changed) return 0u;                            /* 0x0403E8D0..0x0403E98A */
    /* fallthrough */
upload:
    if (mode == 0u) return 0u;                          /* 0x0403E8D4..0x0403E8D8 */
    if (mode == 7u) {
        desc = build8_desc(sec + 0x00C);                /* 0x0403E964 -> 0x0403E828 */
    } else {
        /* ROM/样式模式：0x04693244 + mode*12 的 12 B 表项 */
        style = style_table[mode];                      /* 0x0403E8E2, literal 0x04693244 */
        if (style.id != mode || style.ptr == 0) return 0u;
        desc = build_from_style(style, sec + 0x00C);    /* 0x0403E904..0x0403E962 */
    }
    job = { unit, 0, 0, 0, 0, desc };                   /* sp+0x40..sp+0x5C */
    upload_stage(job);                                  /* 0x04040D18 -> 0x04046828 */
    return 0u;
}
```

逐条对应地址（A）：

| 行为 | 指令/地址 |
|---|---|
| unit 归一化（0/1，其它当 0） | `0x0403E884..0x0403E894` |
| 只有 `mode==7` 才比签名 | `0x0403E896..0x0403E89A` |
| 签名比较 + 影子更新 | `0x0403E8A2..0x0403E8B8`（`0x0423C628` + `0x041B1CB4` memcpy） |
| 读模式表 | `0x0403E8BE..0x0403E8C2`（literal `0x05ECE76C`） |
| `mode != table` 时强制 | `0x0403E8C6..0x0403E8CA`、`0x0403E93C..0x0403E942` |
| `table == 0x4E` 时强制 | `0x0403E8CC..0x0403E8CE` |
| "没变就不传" | `0x0403E8D0..0x0403E8D2` → `0x0403E98A` |
| `mode==0` 不传 | `0x0403E8D4..0x0403E8D8` |
| 7 → 8 段描述符 | `0x0403E964..0x0403E96A` → `0x0403E828` |
| 非 7 → 样式表 | `0x0403E8DA..0x0403E962`（literal `0x04693244`） |
| 上传 | `0x0403E970..0x0403E986` → `0x04040D18` |

### 5.4 上传路径：8 段描述符 → staging

`0x0403E828(desc, base)` 生成 8 项 `{u16 count; u16 pad; u32 src}`（A）：

| i | count | src（相对 `base`） |
|---|---|---|
| 0 | 125 | `+0x000` |
| 1 | 100 | `+0x1F4` |
| 2 | 100 | `+0x384` |
| 3 | 80 | `+0x514` |
| 4 | 100 | `+0x654` |
| 5 | 80 | `+0x7E4` |
| 6 | 80 | `+0x924` |
| 7 | 64 | `+0xA64` |

`0x04046828` 的搬运（A，按字节）：

- 参数是 `sp+0x40` 的 job 结构：`+0x00 unit`、`+0x18 desc`；
- 目标 staging 基址 literal `0x040468FC = 0x05EEE9FC`（下文记 `base`）；
- `unit != 0`：计数字写 `base + 0x40 + i*8`，数据区写 **`base + 0x1020 + i*0x1F4`**（绝对地址 `0x05EEFA1C + i*0x1F4`）；
- `unit == 0`：计数字写 `base + i*8`，数据区写 **`base + 0x80 + i*0x1F4`**（绝对地址 `0x05EEEA7C + i*0x1F4`）；
- 即 **步长是 `0x1F4` = 500 B**（125 × 4），数据区 `base+0x80`（unit 0）/ `base+0x1020`（unit≠0），
  8 段严格连续、每个 bank 8 × 500 B = 4000 B；
- 每段按 `ldrh src[i*2]` → `strh dst[i*2]`，即 **u16 粒度**；然后把 staging 数据区指针写进 staging 描述符的 `+4`；
- 每处理一段，`[job+0x18] += 8`（推进描述符）。

> **勘误（2026-12-13）**：本节此前把步长写成 `i*0x1F0`（496 B），**是错的**。
> 496 B 步长会让最宽的一段（125 节点 = 500 B）与下一段**重叠 4 B**；实际是严格 **8 × 500 B 连续 = 4000 B**，
> 所以步长是 `0x1F4`（`reports/lut33-2026-12-13.md` §3.4 用 `space.py` 复算；同报告 §1.1 的表格
> `0x000/0x1F4/0x384/0x514/0x654/0x7E4/0x924/0xA64` 与本节的 `src` 偏移自洽）。
> 数据区基址同时按 `base` 显式写出：`+0x80`（unit 0）/ `+0x1020`（unit≠0）。

**证据边界**（重要）：`0x04046828` 之后的消费者（硬件、DMA，或另一个上传函数）**没有**被静态证实 [C]。
本手册只把它写成"搬进 staging `0x05EEE9FC`"，不承诺 staging 的 ABI；不要基于本节的猜测去手写 staging 格式。
另有一处上游/第三方写法把最终地址写成 `0x85EEE9FC`（`0x80000000` 别名），本机未验证，按 `0x05EEE9FC` 为准 [C]。

### 5.5 bank 控制字：位与寄存器

`0x040466C4`（A）：

```text
unit == 0:
  0x7C028004 = descriptor.value          ; 16-bit
  0x7C028000 = control
unit != 0:
  0x7C028E02 = descriptor.value
  0x7C028E00 = control

control = b0 | (b1 << 1) | (b0 << 2) | (b3 << 3)
  其中 b0 = flags.bit0, b1 = flags.bit1, b3 = flags.bit3
```

`0x04046706`（清 bank，A）：

```text
0x7C028008 = 0
0x7C028E04 = 0
```

字面量（A）：`0x040468E0 = 0x7C028080`（`-0x80` → `0x7C028000`）、`0x040468DC = 0x7C028E80`（`-0x7E` → `0x7C028E02` 写 value；`-0x80` → `0x7C028E00` 写 control）。
**两个 bank 是真实存在的**：unit 决定写哪一组；这就是为什么 `unit` 不能乱改。

### 5.6 这条链上**没有**什么

- 拍照链 `0x041D09C0` 的 BL 闭包里没有 apply / committer / `0x04046828` / `0x040466C4`（0 命中）[A]。
- 全镜像没有第二处 `bl/b.w` 指向 apply/committer/upload；也没有 4 字节函数指针字面量指向它们 [A]。
- 所以"在拍照链里写 section 就会自动推硬件"**不成立**；推硬件只发生在显示 apply 的调用点上 [A]。
- 但"照片仍然带 look"是**真机事实**（navv28）[B]；解释见 §7.6，机制仍未证。

### 5.7 为什么 9³ 是硬件上限（8 段立即数 · 500 B 钳制 · bank 无维度寄存器）

> 这一节只回答一个问题：**为什么 17³ / 33³ 不可能**。三层证据从"固件能不能"推到"硬件几何"，
> 每层都标了级。脚本 `out/lut33/{space,xref,grid_exp}.py`，报告 `reports/lut33-2026-12-13.md`。

**① 计数是 8 条 `movs` 立即数，没有参数化的可能 [A]**

`0x0403E828(desc_out, base)` 生成 8 项 `{u16 count; u16 pad; u32 src}`，count 就是 8 条立即数：

```text
{0x7D, 0x64, 0x64, 0x50, 0x64, 0x50, 0x50, 0x40}  ->  {125,100,100,80,100,80,80,64}
和 = 729 = 9³      偏移 0x000/0x1F4/0x384/0x514/0x654/0x7E4/0x924/0xA64 -> 0xB64 = 2916 B
```

- 全镜像**没有任何地方把 729 当成一个数存着**，也**没有任何"读节点数"的循环**；这个函数的入参只有
  `(desc_out, base)` 两个。**改 729 等于重编译固件**，不是改某个配置项 [A]。
- 这 8 个数字也不是随便挑的：它就是**9 点轴的奇偶分解**。用同一套模板算 n=9 得到
  `{125,100,100,80,100,80,80,64}`（与固件逐项相同），n=17 得到 `{729,648,648,576,648,576,576,512}`、
  和 4913 = 17³。也就是说 "729 = 9³" 这件事在固件里**以 8 段拆分的形状**存在，`125 = ⌈9/2⌉³` 是其中最大的一段。

**② 每段的硬上限是 `0x1F4 = 500 B = 125 节点`，正好 `⌈9/2⌉³` [A]**

`0x04046828` 的搬运循环里：

```text
04046834: 40 f2 f4 1c    movw   ip, #0x1f4     ; 500 B 上限
04046860: fa 23          movs   r3, #0xfa      ; 否则钳到 250 个 u16 = 500 B
```

描述符的 `count` 字段照抄原值，但**真正的拷贝量被钳在 500 B**；而 staging 里每段的**位置本来就固定**
500 B 步进（§5.4 勘误后：8 × 500 B = 4000 B/bank）。所以超过 500 B 的部分**根本没有落脚处** ——
第 126 个节点要写的地址，就是下一段子表的第 1 个节点。**"更大的表"在这里不是变慢，是写坏别人的数据。**

**③ bank 只有 3 个 16-bit 寄存器，没有维度字段 [A/B]**

- 每个 bank 只有 **value / control / clear** 三个寄存器：`0x7C028000/4/8`（unit 0）、`0x7C028E00/2/4`（unit≠0）；
- 用 `out/lut33/xref.py` 解析全镜像 91,506 条 PC 相对 `ldr`，`0x7C028000..0x7C028FFF` 这页共 **57 条访问、
  去重 11 个地址**，除上面 6 个之外都是 getter/debug 读，**不参与上传**；
- **没有任何长度/维度/节点数字段**：固件从不告诉硬件"这张表是几阶"，几何由 9 点轴的奇偶分解固定死。

**结论（分级，别越级引用）**

| 级 | 说法 |
|---|---|
| **A** | 固件里**没有任何**能表达 17³/33³ 的代码路径、缓冲或常量；唯一上传器每段钳 500 B、每 bank 8 段 |
| **B** | 硬件 LUT 表的几何是固定 9³ —— 由"500 B 上限 = 125 节点 = ⌈9/2⌉³" + "bank 无维度寄存器"推出。**是强推断，不是数据手册** |
| **C** | 硅片里是否存在未启用的更大配置，**我们证伪不了**。只读快照 R1–R3 能把它从 B 推到 A；R4（写 RAM 试第 9 段）不是纯只读，要 lead 决定 |
| **A（第三方码级）** | 别的机型同样如此：Luminol 的取景硬件 LUT 也是 **9³ × 6-bit / 729 节点**；它的 17³/33³ 是**照片路径上的 CPU 侧烘焙**（NEON 四面体插值），不是硬件表（`reports/luminol-deep-2026-12-13.md` §0①） |

**由此推出的唯一一条可操作结论**：既然表**不能变宽**，想涨画质只能改"729 个节点**怎么算**"。
把"点采样"换成"在相机真实空间（YCbCr 9³ 晶格）里做最小二乘拟合"（`cube2novalut.py --fit`）：
48 条 look 的 17³ RGB 全域 PSNR **平均 41.75 → 43.10 dB（+1.35）**，最大 **+5.22**；46 好 / 2 平 / 0 差；
`verify_library.py` 的入口门禁是 `psnr9_fit ≥ 24 dB`（6 条真实第三方表 5 条通过，S-Log3 **19.90 dB 被标红**）。
注意这是 **RGB 立方上的 PSNR**，不是本机收益——同一条 S-Log3 在 YCbCr 卡表管线上只 **+0.71 dB**（19.19→19.90）。
全部离线可复算，见 `reports/lut-fit-2026-12-13.md` §0。

---

## 6. ★ 签名门闸（最容易踩的坑）

### 6.1 三份"记账"

| 记账 | 地址 | 大小 | 谁写 | 谁读 | 级 |
|---|---|---|---|---|---|
| **已编程 mode 表** | `0x05ECE76C + unit*4` | 4 B × 2 | 门闸在"强制上传"分支写 `0x0403E93E` | 门闸 `0x0403E8C2` | A |
| **签名影子** | `0x06359738 + unit*8` | 8 B × 2 | 门闸在"签名变了"分支写 `0x0403E8B8` | 门闸 `0x0403E8AA` → `0x0423C628` | A |
| **section 里的签名** | `sec+0xB70` | 8 B | relay / 上游 apply 写 | 门闸 | A |

> 内存类型/跨软关机行为：`0x05ECE76C` 与 `0x06359738` **不在 program/postboot 段的静态数据里**；
> 但它们是否与 `osddata` / Linux APU 等运行时段的映射重叠，**没有查清**（有报告按 postboot 段表推算它在最高装载端 `0x05570000` 之上，
> 但没有把 osddata/focus_selec 的运行时基址算进去）。
> 因此"软关机后是否保留"只能标 **B/C**（第三方真机记录说影子会保留，见 §6.8；我们自己的 navv35 未上机）。

### 6.2 规则表（按真固件字节）

| 输入 | 行为 | 结果 |
|---|---|---|
| `mode != 7` | 不比签名（`changed=0`）；若 `mode != table` 且 `mode != 0` → 写表 + 强制上传 | 上传一次 |
| `mode == 7`、签名与影子**不同** | memcpy 影子；`changed=1` | 走上传 |
| `mode == 7`、签名与影子**相同**、`table == 7` | `changed=0` → `return` | **静默不上传**（核心坑） |
| `mode == 7`、签名相同、`table != 7` | `mode != table` 且 `mode != 0` → 写表 + 强制上传 | 上传 |
| `mode == 0` | 无论签名/表怎样，最终 `mode==0` 返回 | 不上传（但控制字/清 bank 已执行） |
| `table == 0x4E` 且 `mode == 0x4E` | 特例：写表 + 跳过"变没变" | 每帧都上传 |

### 6.3 "签名撞影子 ⇒ 静默不上传"的完整条件

**三个条件同时成立**：

1. `sec.mode == 7`；
2. `mode_table[unit] == 7`（固件认为这个 unit 已经编程成 custom）；
3. `lut_sig_equal(sec+0xB70, shadow[unit]) == 1`（8 字节在**比较位**上相同：byte0..2 + u16@4 + u16@6）。

只要缺一个，就**不会命中**这个"三条件全成立"的丢弃分支（但不等于一定上传：还取决于 `mode/table` 的强制规则，见 §6.2）。
第 2 条最容易被忽略：如果模式表不是 7，签名相同也会强制上传。

### 6.4 现场形态：为什么"首启不生效 / 重启后失效 / 换表不生效"是同一个坑

| 现象 | 机制（B） | 判据 |
|---|---|---|
| **第一次开机没 look，第二次有** | 上一趟已把签名写进影子、模式表=7；这一趟写的是**同一个固定 serial** → 门闸判"没变"；若显示块也被复位，就整场无 look | `lutsig == lutshadow`（比较位），`lutnstep=0`，`lutmode=7`，`lutf>0` |
| **重启后要进菜单点一次 LUT 才生效** | 软关机不清 RAM：影子还在；固定 serial 与上次相同 → 判"已应用"；点一次 LUT 改变 serial（强度档/重选）才重传 | 同上；改动强度/重选后画面恢复 |
| **换了一张表但画面不变** | 只换了 2916 B 节点，`serial` 没变 → 比较位相同 → 门闸跳过 | `lutsig` 与换表前相同；节点内容变了也没用 |
| **首启就没装上（不是门闸）** | 载荷没跑到 install：GX9S 自检失败是**唯一不写日志的静默返回**（另一条静默是日志写盘失败被吞）；或站点被上一版占用、新载荷不收养 | 卡上无日志/旧日志；`when=boot` beacon 也没有；`verdict` 缺失 |

> 第三方真机记录（FuchaZ `PROGRESS §68`，2026-12-12，B）：软关机后 shadow 残留 + serial 相同 → 被当"已应用" → 重启后要点一次 LUT；
> 修法是"按固件规则与两个 unit 的 shadow 比较，相同就递增 serial 重算"。这与本节的 A 级机制完全对上。

### 6.5 正确做法：每趟开机一个 nonce

目标：**第一次 apply 时，section 签名在比较位上必然不同于固件影子**。两条独立保证：

1. **硬保证（正确性）**：先读影子，再选 serial；候选签名与任一 unit 的影子相同就 `+1`，直到不同。
2. **软保证（每趟不同）**：`p_ticks()` 做 mix 当 nonce；即使两次开机 tick 完全相同，硬保证也会让相邻两趟交替不同。

只改 serial 的**低 24 bit**；保留：

- `sig[3] = 'L'`；
- `u16@4 = 0x5800 | (serial>>24)`（表身份/强度档，不能乱改）；
- `u16@6 = "3L"`（比较位，不能动）。

### 6.6 代码片段③：读影子 + 算签名 + 判撞

```c
#define LUT_SIG_SHADOW 0x06359738u

static u8  g_shadow[2][8];
static u32 g_shadow_ok;

/* 纯读；返回 1 = 两个 unit 都读到了。地址必须 4 对齐且在固件 RAM 窗口。 */
static u32 lut_shadow_read(void)
{
    u32 u, i, ok = 1u;
    for (u = 0; u < 2u; u++) {
        u32 a = LUT_SIG_SHADOW + u * 8u;
        if ((a & 3u) || a < 0x04000000u || a >= 0x40000000u) { ok = 0u; break; }
        for (i = 0; i < 8u; i++) g_shadow[u][i] = RD8(a + i);
    }
    g_shadow_ok = ok;
    return ok;
}

static void lut_sig_bytes(u8 s[8], u32 serial);   /* §2.7 */
static u32  lut_sig_equal(const u8 *a, const u8 *b)
{
    return (a[0] == b[0] && a[1] == b[1] && a[2] == b[2] &&
            a[4] == b[4] && a[5] == b[5] &&
            a[6] == b[6] && a[7] == b[7]) ? 1u : 0u;
}

static u32 lut_nonce_seed(void)
{
    static u32 cached;
    u32 t;
    if (cached) return cached;
    t = p_ticks();                       /* payload 原语：ms since boot */
    t ^= t >> 16; t *= 0x7FEB352Du;
    t ^= t >> 15; t *= 0x846CA68Bu;
    t ^= t >> 16;
    if (!t) t = 0x9E3779B9u;
    cached = t;
    return t;
}

/* 输入卡表 serial，返回这一趟要写进 section 的 serial。 */
static u32 lut_serial_with_nonce(u32 serial_in)
{
    u8 cand[8];
    u32 low = (serial_in & 0x00FFFFFFu) ^ (lut_nonce_seed() & 0x00FFFFFFu);
    u32 hi  = serial_in & 0xFF000000u;
    u32 tries;

    for (tries = 0; tries < 4u; tries++) {
        u32 u, clash = 0u;
        lut_sig_bytes(cand, hi | low);
        if (g_shadow_ok) {
            for (u = 0; u < 2u; u++)
                if (lut_sig_equal(cand, g_shadow[u])) clash = 1u;
        }
        if (!clash) break;
        low = (low + 1u) & 0x00FFFFFFu;
    }
    return hi | low;
}
```

调用顺序（A）：

```text
lut3d_init():
    parse_card()            // 读 NOVALUT.BIN
    shadow_read()           // 只读 0x06359738[0..1]
    lut_str_refresh()       // rung -> packed 表；serial -> nonce
    capture_orig()          // 只读原 section，供释放还原
```

> `AWAY=0` 的卡不要武装 nonce（保持 navv31 的固定 serial）；`AWAY=1` 才武装。
> 这是为了"AWAY=0 与旧版逐字节等价"的可回归性，不是技术限制 [A]。

### 6.7 错误做法清单

| 做法 | 为什么错 | 级 |
|---|---|---|
| 只改 `sig[3]`（byte3） | 比较器**不读** byte3；改了等于没改 | A |
| 只改 `serial` 高 8 bit（身份字节） | 会破坏 rung/表身份编码，且比较位变了但语义也变了 | A |
| 每帧生成随机 serial | 比较位也许变了，但同一次 apply 里写节点和签名可能不一致；而且和"表身份"编码冲突 | B |
| 固定 serial 但每次重写节点 | 节点变了、签名没变 → 门闸判"没变" → 不上传（换表不生效的根因） | A |
| 只改 `u16@6`（"3L"） | 这是固件用来区分自己表的魔数；改它可能撞上固件内部签名 | B |
| 写 `sec+0xB78` 之后 | 别的 builder 的块；会破坏别的图像字段 | B |

### 6.8 第三方真机佐证（B）

- FuchaZ 2026-12-12 `PROGRESS §68`：真机复现"软关机后 shadow 残留 + serial 相同 → 被当已应用 → 重启后要点一次 LUT"；修法与本节的 nonce 思路一致（与两个 unit 的 shadow 比较，命中就递增）。
- 他的地址写作 `0x86359738`（疑似 `0x80000000` 别名）；本手册按本机镜像写 `0x06359738` [C 关于别名，A 关于本机地址]。
- `sweep-2026-12-12-pm.md` 也把"签名强制"列为当天最值钱的一条外部经验；但**我们自己的 navv35 还没上机**，所以"F1 真机有效"仍是 C。

| 版本 | 签名策略 | 日志 | 真机状态 |
|---|---|---|---|
| `navv28` | 固定 serial（卡文件） | 旧字段；`lutflags/lutmode` 是编译期常量 | 取景 + JPEG 带 look（B，本手册引用的真机成功证据） |
| `navv35` | 每趟 nonce + 与两个影子比对 | 真值 + `lutsig/lutshadow/lutnonce/lutnstep/lutlr0` | 离线验证（A）；真机未跑（C） |

### 6.9 门闸速查

| 你想问 | 看什么 | 结论 |
|---|---|---|
| 这次到底上传了吗？ | `lutf`/`apbl` 只证明 relay 跑了；`lutmode`/`lutflags` 真值 + 影子 | 不能只看 `lutf` |
| 为什么没上传？ | `mode_table` 是否 7、`lutsig` 是否等于 `lutshadow` | §6.3 三条件 |
| 换表为什么无效？ | serial 是否变；`lutsig` 是否与换表前相同 | 固定 serial 的典型坑 |
| 重启后为什么失效？ | 上一趟 `lutsig` == 这一趟 `lutshadow` | 软关机不清 RAM + 固定 serial |
| 怎么强制一次？ | 改强度档（0..3 会改 serial 高字节）、重选 LUT、或换一张不同 serial 的表 | 立即触发一次上传 |

---

## 7. 拍照链

### 7.1 调用链

```text
0x04051BDC  capture wrapper
  0x04051C7E  bl 0x040513BC   在栈上构建 capture record
  0x04051C86  bl 0x041D09C0   develop
      0x041D0CBE  bl 0x041C7E80   重建 image 的 LUT section
      0x041D0CC4  bl 0x041D10BC   按 sec[4] 设强度
      0x041D0CCE  b.w 0x041C7DBA   develop 尾
```

- 这条 wrapper 的 `kind` 恒为 **0**（`strb r6(=0), [sp+0x1a0]`）→ `0x041C7E80` 写 `sec[0]=0`（unit 0）[A]。
- `0x041C7E80` 是每个 develop job 都会跑的 section 重建点（`0x041D0CBE` 无条件 `bl`）[A]。
- 整条链**没有** apply/committer/`0x04046828`/`0x040466C4` 的静态调用边（BL 闭包 0 命中）[A]。
- 另一条 develop wrapper `0x04050C66 → 0x040508FC` 是 `kind=8` 单图池，并显式清 `record[0x188]/[0x18C]`，不会命中 PS 0x0C 分支 [A]。

### 7.2 capture record 的字段（只列用到的）

| 偏移 | 类型 | 内容 | 谁写 | 级 |
|---|---|---|---|---|
| `+0x000` | u32 | image 指针 | `0x040513BC` | A |
| `+0x004` | u8 | kind（这条 wrapper 恒 0） | `0x040513BC` | A |
| `+0x010` | u8 | 样式二级码（switch 用） | builder | A |
| `+0x012` | u8 | 样式二级码 | builder | A |
| `+0x014` | u8 | 样式二级码 | builder | A |
| `+0x02A` | u8 | **风格码**（= `source[0x188]`） | `0x040514C2` | A |
| `+0x18C` | u32 | 自定义 LUT 描述符指针（0 = 无） | `0x04051A42` 先清 0；命中时 `0x04051A6A` | A |
| `+0x190` | u32 | 报告称 model；实际被搬到 `sec+0xB70`（签名低 4 B） | `0x04051A76` 写 record；`0x041C7F50` 搬到 section | A |
| `+0x194` | u32 | 报告称 version；实际被搬到 `sec+0xB74`（签名高 4 B） | 同上 | A |
| `+0x118/+0x11C` | u32 | mode 0 时的兜底判定 | builder | A |
| `+0x15C` | u32 | 强度相关（`0x041D10BC` 读） | builder | A |

### 7.3 风格 0x0C 的判定（真正的判定不在 `0x041C7E80`）

**`0x041C7E80` 从不读全局风格**；它只读 `record[0x18C]`。真正的判定在 record builder `0x040513BC`（A）：

```asm
04051A40: mov  r2, sb
04051A42: str.w r9, [r4, #0x18c]     ; record[0x18C] = 0（默认；r9==sb==0）
04051A46: ldrb.w r0, [sl, #0x188]    ; ★ source[0x188] = 风格字节
04051A4A: cmp  r0, #0xc
04051A4C: bne  #0x04051a7a          ; 不是 0x0C -> 保持 0
04051A4E: ldrb.w r0, [r7, #0xab]    ; ★ 槽号（0..4）
04051A52: cmp  r0, #4
04051A54: bls  #0x04051a58
04051A56: movs r0, #0
04051A58: add.w r1, r8, r0, lsl #2
04051A5C: add.w r1, r1, #0x1000
04051A60: ldr.w r1, [r1, #0xcc]     ; slot_table[i] = *(u32*)(0x05F7DA90+0x10CC+i*4)
04051A64: cbz  r1, #0x04051a7a      ; 指针 0 -> 不写
04051A66: add.w r0, r8, r0, lsl #3
04051A6A: str.w r1, [r4, #0x18c]    ; ★ record[0x18C] = 描述符指针
04051A6E: add.w r0, r0, #0x1080
04051A72: ldrd r1, r0, [r0, #0x60]  ; pair = *(u32*)(0x05F7DA90+0x10E0+i*8)
04051A76: strd r1, r0, [r4, #0x190] ; record[0x190]/[0x194] = 两个 32-bit 对（报告称 model/version）
```

地址换算（A）：

```text
slot_table = 0x05F7DA90 + 0x10CC = 0x05F7EB5C   (5 × u32)
pair_table = 0x05F7DA90 + 0x10E0 = 0x05F7EB70   (5 × 8 B)
```

**所以"借 PS 0x0C"的正确问法不是"怎么把用户风格改成 0x0C"，而是"怎么把 `record[0x18C]` 填成我们自己的描述符指针，同时让分派走到 0x0C 分支"** [A]。

### 7.4 `0x041C7E80` 重建 section（逐条）

```asm
041C7E80: push.w {r4-r8,sb,sl,fp,lr}
041C7E84: mov  r5, r0                 ; r5 = record
041C7E86: ldrb r2, [r0, #4]           ; r2 = kind
041C7E88: ldr.w r8, [r0]              ; r8 = image
041C7E8C: movw r0, #0x14e4
041C7E96: ldr  r1, [r5]
041C7E98: add  r0, r1                 ; r0 = image+0x14E4 = sec
041C7E9C: cbz  r2, #0x41c7edc         ; kind==0 -> sec[0]=0
041C7E9E: str.w fp(=1), [r0]          ; kind!=0 -> sec[0]=1
041C7EA2: movw r2, #0x14e8
041C7EB4: strb r1(=0), [sl]           ; sec[4] = 0（先清 flags）
041C7EBC: str  r1(=0), [r4]           ; sec[8] = 0（先清 mode）
041C7EC0: ldrb.w r0, [r5, #0x2a]      ; 风格码
041C7EC6: subs r0, #0xb
041C7EC8: cmp  r0, #0xb               ; 只认 0x0B..0x15
041C7ECC: tbb  [pc, r0]               ; 表在 0x041C7ED0
```

`0x0C` 分支本体（A）：

```asm
041C7F04: ldr.w r0, [r5, #0x18c]      ; record[0x18C]
041C7F08: cmp  r0, #0
041C7F0A: beq  #0x41c7f54             ; 没有 LUT -> mode 保持 0
041C7F0C: movs r0, #7
041C7F12: str  r0, [r4]               ; sec[8] = 7
041C7F14: add  r1, r8                 ; r1 = image+0x14F0 = sec+0xC（节点区）
041C7F1C: bl   #0x0403E828            ; 用 sec+0xC 生成 8 段栈描述符
041C7F24..: 按 record[0x18C] 的 8 条目表逐段 memcpy（0x03FC5D62）
041C7F48: ldrd r1,r2,[r5,#0x190]      ; record[0x190]/[0x194]（报告称 model/version）
041C7F50: strd r1,r2,[r0,#0x54]       ; image+0x2054/+0x2058 = sec+0xB70/+0xB74（签名！）
041C7F54: b    #0x041c80ee
```

- 描述符 8 条目格式：`{u16 count; u16 pad; u32 src}`；目的地址固定为 `sec+0xC/+0x200/+0x390/+0x520/+0x660/+0x7F0/+0x930/+0xA70` [A]。
- 循环里先用描述符的 `count` 覆盖栈表 count，所以**目的偏移固定、长度由描述符决定**；描述符必须与固定布局一致，否则会空洞/重叠 [A]。
- `record[0x190/0x194]` 只在命中分支被搬到 `sec+0xB70/+0xB74`（签名）；不命中时它们不初始化（固件不读，所以没 bug）[A]。

### 7.5 尾部陷阱：固件把 `sec[4]` 改回 `0x05`

分支之后（A）：

```asm
041C80EE: ldr  r0, [r4]               ; r0 = sec[8] = 7
041C80F0: bl   #0x0403F580            ; u16 style_table[mode].value
041C80FC: strh r0, [r6]               ; sec[6] = value
041C8114: ldr  r0, [r4]
041C8116: bl   #0x0403F59E            ; u8 style_table[mode].flags
041C811A: strb r0, [sl]               ; sec[4] = flags   ← 覆盖！
```

样式表 `0x04693244`（12 B/项：`id`、`ptr@+4`、`flags@+8`、`value@+0xA`）里 **mode 7 的项是 `flags=0x05`、`value=0`** [A]：

```text
[07] id=0x07  ptr=0x00000000  flags=0x05  value=0x0000
```

⇒ **固件自己的"自定义 LUT"给的是 `flags=0x05`**（A）；按 0x05/0x07 的既有真机结论，这等于 **chroma-only、丢 Y**（B）。
要完整 look，必须在 `0x041C7E80` 之后、`0x041D10BC` 之前把 `sec[4]` 改成 `0x07` [A]。
紧接着的 `0x041D10BC` 读 `image+0x14E8`（= `sec[4]`）：`==7` 时强度初值 `0x83`，否则 `0x80`
（随后按 `record[0x15C]` 做缩放），最终写 `image+0x14D4` [A]——这是"它期望 section 是自定义 LUT"的强旁证 [B]。

### 7.6 真机事实与"消费者之谜"

**真机事实（B，2026-12-12，navv28）**：插 `GX9卡-LUT直通`（`AWAY=1 LUTHOOK=1 LUTSTR=4` + 反相表）→ 取景整幅反相；**拍出来的 JPEG 也反相**（把 JPEG 再反相一次得到自然照片）。卡上日志 `lutf=1 apbl=1`。

这与静态调用图（拍照链无 apply）**并不矛盾**，但说明：**JPEG 的 look 不是靠拍照链上的 apply 推的**。最简自洽解释（B/C，未证）：

> 显示 apply 已经把我们表推进了**某个 unit 的硬件 bank**（哪个 unit 取决于 display image 的 `sec[0]`；拍照 wrapper 自己写 unit 0）；
> 拍照 JPEG 的编码器/ISP **直接消费这个 bank**（或硬件内部的影子），
> 而不是读 `0x041C7E80` 重建后的 section。所以即使 builder 把 section 的 mode/flags 改回样式值，JPEG 仍然是我们的表。

如果这个解释成立，就解释了为什么：
- `lutf=1 apbl=1`（整个飞行只 apply 一次）也能让 JPEG 带 look；
- 拍照链静态上找不到推硬件的调用（硬件自己读 bank）；
- navv29 的 unit 计数器**看不到"拍照窗口内的新 unit 1 推"**：如果拍照消费的是显示已经推过的 bank，它不会在拍照窗口内产生新的推表动作（而不是"仪表一定测不到"）。

**仍未证**：到底是 bank、section、还是 `image+0x205C` 那块 `0xA8` 描述符；见 §10 N1。
**不要**把"JPEG 带 look"当成"section 重建后仍保留我们的表"——builder 确实会覆盖 mode/flags（A）。

### 7.7 备用路线：CAPLUT（14 字节补丁）

如果将来某固件/机型上"照片不带 look"（H1：编码器读 section 而不是 bank），让拍照 builder **自己**把 section 写成 mode 7 + 我们的 729 节点：

| # | 位置 | 长度 | 值 | 级 |
|---|---|---|---|---|
| 1 | 我们自己的 RAM 节点缓冲 `N`（4 字节对齐） | 2916 B | 729 × u32（§8.8 pack 输出） | A |
| 2 | 我们自己的 RAM 描述符 `D`（4 字节对齐） | 64 B | 8 × `{u16 count; u16 pad=0; u32 src}`（见下表） | A |
| 3 | `record+0x18C` | 4 B | `D` | A |
| 4 | `record+0x190` / `+0x194` | 8 B | 写到 `sec+0xB70/+0xB74`（**签名**）。先填 0 只适合一次性验证；换表/重跑要用与影子不同的 serial 签名 | A（写）/ C（语义） |
| 5 | `record+0x02A` | 1 B | **`0x0C`**（第 14 字节；让 `tbb` 进 0x0C 分支） | A |
| 6 | `image+0x14E4+4`（`sec[4]`） | 1 B | **`0x07`**（在 `0x041D0CC4` 的 relay 里，`0x041D10BC` 之前） | A |

描述符 `D`（A）：

```text
D+0x00: count=125  pad=0  src=N+0x000
D+0x08: count=100  pad=0  src=N+0x1F4
D+0x10: count=100  pad=0  src=N+0x384
D+0x18: count=80   pad=0  src=N+0x514
D+0x20: count=100  pad=0  src=N+0x654
D+0x28: count=80   pad=0  src=N+0x7E4
D+0x30: count=80   pad=0  src=N+0x924
D+0x38: count=64   pad=0  src=N+0xA64
```

插入点（A）：

- 站点 A：`0x04051C82`（`mov r1,r5` + `mov r0,sp`，4 B）→ relay/stub；写 `record+0x2A=0x0C`、`record+0x18C=D`、`+0x190/+0x194`，回到 `0x04051C86` 的 `bl 0x041D09C0`；
- 站点 B：`0x041D0CC4`（`bl 0x041D10BC`，4 B）→ relay；先 `sec[4]=0x07`，再执行原 `0x041D10BC`；
- 可选站点 C（`CAPLUT_SCOPE=1`）：`0x04052412` 的 kind-1 record。

> **13 字节不够**：`0x041C7E80` 先按 `record[0x2A]` 做 `tbb` 分派；用户当前风格是 Standard（`0x0B`）时，代码根本不读 `record[0x18C]`。
> 只有同时写 `record[0x2A]=0x0C`，才会进 `0x041C7F04`。这是 navv30 用负控制证明的（A）。
> **当前状态**：navv30 是备用路线，未发卡、未进 `verify_all.sh`；navv28 真机 JPEG 已经带 look，所以现在不需要跑它 [A/B]。

### 7.8 代码片段④：描述符 + record 补丁

```c
static void caplut_desc(u8 *D, u32 nodes)
{
    static const u16 cnt[8] = {125,100,100,80,100,80,80,64};
    static const u32 off[8] = {0x000,0x1F4,0x384,0x514,0x654,0x7E4,0x924,0xA64};
    u32 i;
    for (i = 0; i < 8u; i++) {
        WR16(D + i*8 + 0, cnt[i]);
        WR16(D + i*8 + 2, 0);
        WR32(D + i*8 + 4, nodes + off[i]);
    }
}

/* 在 0x04051C82 的 relay 里，record = sp（栈上） */
static void caplut_patch_record(u32 record, u32 D)
{
    WR8 (record + 0x02A, 0x0C);   /* 第 14 字节：走 0x0C 分支 */
    WR32(record + 0x18C, D);      /* 自定义描述符指针 */
    WR32(record + 0x190, 0);      /* 签名低 4 B（报告称 model）——先填 0 只适合一次性验证 */
    WR32(record + 0x194, 0);      /* 签名高 4 B（报告称 version）——换表要用 nonce 签名 */
}

/* 在 0x041D0CC4 的 relay 里：image = [record]，先改 flags，再执行被替换的 0x041D10BC */
static void caplut_fix_flags(u32 image)
{
    WR8(image + 0x14E4 + 4, 0x07);   /* 覆盖 builder 尾部写回的 0x05 */
}
```

### 7.9 拍照链的"不要做"

| 不要 | 原因 | 级 |
|---|---|---|
| 改 `0x041C7E80` 本体 | HOT；每次 develop 重建；改它会改变所有图像路径 | A/B |
| 写全局 slot 表 `0x05F7EB5C` | 会命中所有 develop job（回放/其它路径），是第三方"stale JPEG/回放损坏"的来源 | B |
| 写 `0x074F2544` 节点缓冲 | 共享、零余量；第三方明确说别用 | B |
| 改用户 Photo Style 字段（`0x03EAF002`/`0x0613810C`） | 有持久化/被覆盖风险；而且换了风格也不会让 slot 表长出指针 | A |
| 在拍照链里写 section 就以为会推硬件 | 静态链上没有 apply/committer；推硬件只发生在显示 apply | A |
| 在 `0x04051C86` 之前写 section | builder 随后会重建 mode/flags，等于白写 | A |

---

## 8. 9³ 格点与打包

### 8.1 为什么只能是 9³

- 固件 section 固定 **729 = 9×9×9** 节点；`parse_card()` 硬性要求 `nodes == 729`，`lut3d_apply_packed()` 只写 729 个 u16 对 [A]。
- 上游 `lut3d.h` 也写 `LUT3D_NODES 729`；没有更大的路径 [B]。
- 任意 `.cube`（2³..65³）都必须重采样到 9³。9³ 的中间过渡一定比 33³ 粗——这是格式上限，不是转换误差 [A]。
- 本节只回答"固件**格式**为什么是 9³"。硬件侧的三层推导（8 条立即数 = 729、每段 500 B 钳制 = ⌈9/2⌉³、
  bank 只有 3 个寄存器无维度字段）见 **§5.7**；门禁与"拟合 vs 采样"的收益见 `reports/lut-fit-2026-12-13.md`。

### 8.2 相机侧不是 RGB 立方

- 每个轴有 9 个格点：输入 code `32*n`（n=0..8），n=8 时用 255；Y 与 Cb/Cr 同一约定；色度中性 = n=4 = code 128 [A]。
- 恒等表 entry = `{ min(8*iy,63), min(8*icb,63), min(8*icr,63) }` [A]。
- 表坐标是 **YCbCr**，不是 RGB；`.cube` 是 RGB 立方，所以转换必须先 RGB→BT.601 全范围 YCbCr，再在 YCbCr 格点上采样 [A]。

### 8.3 608/729 越界（关键事实）

把 729 个格点反算成 RGB 后，**608 个落在 RGB [0,1]³ 之外**；最远 226.8/255 [A]：

```text
(Y=255, Cb=0,   Cr=0)   -> RGB ≈ (75.5, 390.2, 28.2)
(Y=0,   Cb=0,   Cr=255) -> RGB ≈ (257.7, -91.1, 0)
```

**色域外怎么取值，决定转换器的全部差异**。三种策略（`tools/cube2novalut.py --gamut`）[A]：

| 模式 | 语义 | 恒等 33³ → 9³ 的结果 |
|---|---|---|
| `clip` | 位置夹到立方体边界，取边界 LUT 值（`gen_lut_bin.py` 的行为） | **604/729 个节点对不上恒等表** |
| `delta` | 越界点 = 未夹颜色 + (LUT(夹后) − 夹后) | **729/729 精确**；默认 |
| `extend` | 位置与值都线性外推，允许 `.cube` 值超出 0..1（HDR） | **729/729 精确** |

- `clip` 下恒等表都对不上不是"转换器坏了"：那是把 YCbCr 表硬塞进 RGB 立方体的必然损失；要逐字节兼容老 packer 就用 `--gamut clip`，要恒等精确就用默认 `delta`。
- 反相 `.cube` 是 HDR 的（值域 `−0.7838 .. 1.7602`），只有 `extend` 能 729/729 复现已上机的那张反相表 [A]。

### 8.4 pack 顺序（硬件子格）

`lut3d_pack()` 是上游 `lut3d.c` 的逐行 port（A）：

- 外层 `d = 0..7`：按 `pb=d&1`、`pc=(d>>1)&1`、`pa=(d>>2)&1` 选奇偶；
- 中层 `g = 0..7`：`want = grp_order[g]`，`grp_order = {0,4,1,2,5,6,3,7}`；
- 内层 `i=pa..8 step2`（a=Y）、`k=pc..8 step2`（c=Cb）、`j=pb..8 step2`（b=Cr）；
- `m = ((i==8)<<2) | ((j==8)<<1) | (k==8)`；只收 `m == want`；
- 表下标 `(i*9 + k)*9 + j`（iy=i, icb=k, icr=j）；
- 输出 `packed[2n] = Y`、`packed[2n+1] = Cr | (Cb<<6)`。

**不要**按 `(iy*9+icb)*9+icr` 线性重排；恒等表看不出差别，非对称表会错 727/729 个节点 [A]。

### 8.5 量化

输出用上游 `cube.c` 的整数算术（与 `gen_lut_bin.py` 相同）[A]：

```text
Y  = (19595*R + 38470*G + 7471*B) >> 16
Cb = 128 + ((B - Y) * 36984 >> 16)
Cr = 128 + ((R - Y) * 46745 >> 16)
v6 = clamp((t + (2<<16)) >> 18, 0, 63)     // 即 round(code/4)
```

### 8.6 `NOVALUT.BIN` 格式（2948 B）

| off | size | 值 | 级 |
|---|---|---|---|
| 0 | 8 | `"NVLUTBIN"` | A |
| 8 | 2 | version = 1 | A |
| 10 | 2 | header size = 32 | A |
| 12 | 4 | nodes = 729 | A |
| 16 | 4 | mode = 7 | A |
| 20 | 4 | flags = 7 | A |
| 24 | 4 | serial（→ section `+0xB70`） | A |
| 28 | 4 | crc32(bytes[32:2948])，标准 zlib 多项式 `0xEDB88320` | A |
| 32 | 2916 | 729 × `{u16 Y, u16 (Cr 按位或 Cb<<6)}`，硬件顺序 | A |

`parse_card()` 对 magic/version/hdr/nodes/mode/flags/CRC 任何一项不符返回 `0x68`，节点越界返回 `0x69` [A]。
**没有 title 字段**（32 B 头占满）；`--title` 只写侧车 `.meta.json`，往 BIN 里塞标题会被 `parse_card()` 拒收 [A]。

### 8.7 强度档（不是固件字段）

- `LUTSTR=0..4` = 0/25/50/75/100%；rung 4 = 卡表原样，rung 0..3 = `identity + rung/4 × (card − identity)`，由 CPU 算好后上传 [A]。
- serial 编码：rung 4 = 卡表 serial；rung 0..3 = `(card_serial & 0x00FFFFFF) | ((0x4D+rung) << 24)`，四个值互不相同 [A]。
- 卡上 `LUTSTR=4` 会**覆盖** `a:\NOVAUI.CFG` 里上次存的档位；菜单里改的强度本轮有效并会存盘，但下次装机仍被 CFG 拉回 4 [A]。
- 强度 0 不是"关 LUT"，是"上传恒等表"；rung 4 才是卡表原样。

### 8.8 代码片段⑤：9³ pack

```c
static const u8 grp_order[8] = {0, 4, 1, 2, 5, 6, 3, 7};

/* lut: 729*3 字节，{Y,Cb,Cr}，每个 0..63，索引 (iy*9+icb)*9+icr
 * out: 1458 个 u16，硬件子格顺序（= section +0xC 起的内容） */
static void lut_pack_nodes(u16 *out, const u8 *lut)
{
    u32 n = 0, d, g, i, j, k;
    for (d = 0; d < 8u; d++) {
        u32 pb = d & 1u, pc = (d >> 1) & 1u, pa = (d >> 2) & 1u;
        for (g = 0; g < 8u; g++) {
            u32 want = grp_order[g];
            for (i = pa; i <= 8u; i += 2u)
                for (k = pc; k <= 8u; k += 2u)
                    for (j = pb; j <= 8u; j += 2u) {
                        u32 m = ((i == 8u) << 2) | ((j == 8u) << 1) | (k == 8u);
                        const u8 *e;
                        if (m != want) continue;
                        e = lut + ((i * 9u + k) * 9u + j) * 3u;
                        out[2u*n]     = (u16)(e[0] & 63u);
                        out[2u*n + 1u] = (u16)((e[2] & 63u) | ((u32)(e[1] & 63u) << 6));
                        n++;
                    }
        }
    }
}
```

### 8.9 一条 look 一张卡

- 载荷只认固定路径 `a:\NOVALUT.BIN`；没有索引文件、没有第 N 张表的读取路径 [A]。
- 菜单的 `LUT select` 是 identity / Card file 二选一；**不能在一张卡上放多个 look** [A]。
- 要换 look 就换卡上的 `NOVALUT.BIN`（或换卡）。`tools/mk_lut_cards.py --all` 一次生成 12 张。

---

## 9. 常见故障 → 判据

### 9.1 先做三件事

1. **按电源开关关机，再取卡读 `a:\NOVAHOLD.LOG`**（不要热拔卡；热拔会触发卡消失释放路径，把 section 还原、日志改写）[A]。
2. 看日志第一行 `verdict=` 与 `when=`；`when=boot` 是 navv35 的 boot beacon，`when=install` 是安装行，`when=final` 是第 200 帧摘要。
3. 记下这张卡的 `GX9LDR.BIN` sha256、`NOVALUT.BIN` 的 serial/sha256、以及 `NOVAHOLD.CFG` 的 LUT 键。

### 9.2 日志字段字典（LUT 相关）

| 字段 | 含义 | 怎么用 | 级 |
|---|---|---|---|
| `verdict=HOOKED` | 安装成功，两个站点都打上 | 否则看 `why=` | A |
| `why=0x..` | 拒绝码（SAFE/IDGATE/记录超时/install 失败…） | 按码查报告 | A |
| `lutf=` | relay **进入**次数（每帧 +1） | `lutf=0` = apply 没被调用/站点没装上；`lutf > apbl` = 有 fixed 路径进入 | A |
| `lutr=` / `apbl=` | dispatcher 路径**写 section** 次数（navv31 起 `lutr`=`apbl`，同一个 `lut3d_relay_writes()`） | 与 `lutf` 一起看；正常 AWAY 卡 `lutf==apbl` | A |
| `apfix=` | fixed 路径清 section 次数 | `>0` 说明走过回放/固定图 | A |
| `lutflags=` / `lutmode=` | **navv35 起是真值**；navv31 及以前是编译期常量（0x07/7），不可信 | 0x07/7 = 我们写的；0/0 = 被清 | A / 旧版 C |
| `lutunit=` | kind1/slot0 的 unit | 0 或 1 | A |
| `lutsig=` | 这一趟将写入的 8 B 签名（含 nonce） | 与 `lutshadow` 比 | A |
| `lutshadow=` | 初始化时读到的该 unit 影子 | 与 `lutsig` 比；相等 = 门闸会丢 | A |
| `lutshadowok=` | 1 = 两个 unit 都读到 | 0 = 未武装或读失败 | A |
| `lutnonce=` | 这一趟的 nonce 种子 | 两次开机应不同（软保证） | A |
| `lutnstep=` | 影子命中后 +1 的次数 | 1 = 恰好撞影子被规则救回 | A |
| `lutlr0=` | 第一次 apply 的 LR | `0x0403F322` = dispatcher；`0x0403E07A` = fixed | A |
| `lutlrn=` | LUTPROBE 记录的 distinct LR 集合 | 判断有没有新调用者 | A |
| `t_install_ms=` | install 开始时的 ms since boot | 0 = 没到 install；预期 4–6 s | A |
| `waited=` / `settle=` | 等待显示记录的时间 / SETTLE 设定 | 与 install 时刻对齐 | A |
| `lutcard=` / `lutstr=` / `lutlive=` | 卡表解析成功 / 强度档 / LUT 行是否活 | `lutcard=0` = 文件/CRC 失败 | A |

### 9.3 决策树（按顺序走）

```text
[0] 卡上有没有 NOVAHOLD.LOG？有没有 when=boot？
    ├─ 没有/只有旧日志 → 这一趟载荷没跑到 install（M1）
    │     · GX9S 自检失败是唯一不写日志的静默返回
    │     · 换卡/重插；记录 GX9LDR.BIN sha256
    └─ 有 → [1]

[1] verdict=HOOKED ?
    ├─ REFUSE why=... → 按 why 查（SAFE/IDGATE/记录超时/install 失败）
    └─ HOOKED → [2]

[2] lutf 与 apbl/apfix
    ├─ lutf=0 → 站点没装上或 apply 没被调用
    │     · 看 lutlr0/lutlrn；HOOKED 但 lutf=0 = 这一趟没有显示 apply
    └─ lutf>0 → [3]

[3] lutmode / lutflags（真值）
    ├─ mode != 7 → section 没写或被 builder 覆盖
    │     · 若 apbl>0 且刚写就被覆盖 → 拍照链 builder（正常）或 fixed 路径
    │     · 若 apbl=0 → relay 没走到写分支（ready/on/probe_only/sec 非法）
    ├─ mode==7、flags!=0x07 → 被 builder 改回 0x05（拍照链）→ CAPLUT 路线
    └─ mode==7、flags==0x07 → [4]

[4] lutsig vs lutshadow（按 §6.3 比较位）
    ├─ 相等 且 mode 表==7 → 门闸静默丢弃（M2）
    │     · 修：nonce（§6.5）或临时改强度/换 serial
    ├─ 不相等 → 门闸应上传；若画面仍无 → [5]
    └─ 不知道 mode 表 → 用 navv35 的 lutmode/lutshadow 反推

[5] 画面/JPEG
    ├─ 取景无 look
    │     · AWAYDOT=1：有点 = 载荷在跑但 LUT 被门闸/路径丢弃；无点 = 载荷没跑到 install
    │     · apfix>0 且 apbl≈0 = 每帧走 fixed 清零（M3）
    └─ 取景有 look、JPEG 无
          · 先在电脑上看 JPEG（不要在相机回放里判断）
          · 真无 → H1/H2/H4（§7.6 / N1）；用 CAPLUT 判 section vs bank
```

### 9.4 四类故障速查

| 故障 | 最可能原因 | 判据（日志字段） | 地址线索 | 处置 |
|---|---|---|---|---|
| **完全不生效** | ① 载荷没跑（GX9S 静默失败）② 站点没装/被占 ③ `lutcard=0` ④ fixed 路径每帧清零 | 无日志 / `verdict=REFUSE` / `lutf=0` / `lutcard=0` / `apfix>0` | 站点 `0x0403F31E`/`0x0403F7B6`；门闸 `0x0403E87E`；fixed 分支 `0x0403E042` [A] | 按 §9.3 逐层；①换卡重试 ②收养/重装 ③修文件 ④查为什么走 fixed |
| **只取景生效（照片不带）** | H1 编码器读 section（被 builder 改回样式）/ H2 拍照走另一个 unit 或另一个 wrapper 的 bank（本手册的拍照 wrapper 是 unit 0）/ H4 编码器不吃 3D LUT | `lutf/apbl`、`lutunit`、`apfix`；电脑看 JPEG | section `image+0x14E4`；bank `0x7C028000`/`0x7C028E00`；builder `0x041C7E80`；强度 `0x041D10BC` [A] | 我们引用的一次真机（navv28）JPEG 是带的；若复现，先用 CAPLUT 判 section vs bank（§7.7） |
| **首启不生效** | ① 上一趟影子=本趟签名（固定 serial）② 载荷第一趟没装上 | `lutsig == lutshadow`、`lutnstep=0`、`when=boot` 有无、`t_install_ms=0` | 影子 `0x06359738`；模式表 `0x05ECE76C`；站点安装 `0x03E9F0EC` [A] | ①用 nonce（§6.5）或换 serial ②换卡/看 loader canary |
| **重启后失效** | 软关机保留影子/模式表，固定 serial 判"已应用"；显示块被复位 | 本趟 `lutshadow` == 上趟 `lutsig`；`lutf>0`、`lutmode=7`、画面无 | 同上：`0x06359738` + `0x05ECE76C`；bank 是否被复位 `0x7C028000`/`0x7C028E00` [A/B] | 同"首启"；临时进菜单切一次强度可强制重传 |

### 9.5 一眼判据：AWAYDOT

`AWAYDOT=1` 在 back buffer 右上角画 2×2 品红点（每帧 4 个 store）[A]：

| 画面 | 含义 |
|---|---|
| 反相 + 点 | 正常：载荷跑了，LUT 被固件消费 |
| 没反相 + 有点 | 载荷在跑，LUT 写入被门闸/路径丢弃 → 抄 `lutsig/lutshadow/lutflags/apfix` |
| 没反相 + 没点 | 载荷没跑到 install → 看重启后的 `when=boot` / 换卡 |

### 9.6 不要做的诊断

| 不要 | 为什么 |
|---|---|
| 用相机回放判断 JPEG 带不带 look | 回放路径可能被 fixed 清空/二次上色；必须在电脑上看原图 |
| 相信 navv31 及以前的 `lutflags=/lutmode=` | 那是编译期常量，不是 section 真值 |
| 只看 `lutf` 就断定"apply 成功" | `lutf` 只证明 relay 跑了；上不上传由门闸决定 |
| 用 `SETTLE` 调小当根因 | 它只决定 install 时刻，不决定门闸；调小反而可能更早写、更早被丢弃 |
| 热拔卡看日志 | 触发卡消失释放路径，section 被还原、日志被改写 |
| 用柯达表判断"有没有效果" | 柯达对恒等表平均偏差只有 3.24/255；反相是 47.8/255，差 15 倍。校准眼睛请用反相卡 |

---

## 10. 未解清单（N1–N14）

> 这里写"不知道"的东西。**不要把下面的假设升级成事实**；每条都给了"怎么证"。

| # | 未解 | 为什么重要 | 怎么证 | 现状 |
|---|---|---|---|---|
| **N1** | **JPEG 的 look 到底由谁消费**：硬件 bank、section、还是 `image+0x205C` 的 `0xA8` 描述符？与 `0x041C7E80` 的先后顺序？ | 决定"照片带 look"是否稳定、是否要 CAPLUT；也决定 navv29 该测 unit 0 还是 unit 1 | 在 `0x041D09C0` 返回后、编码前对 `image+0x14E4` 与 `0x7C028000/0x7C028E00` 下读断点；或用只读仪表记录拍照窗口的 bank/ staging 访问 | 静态链无 apply；真机 JPEG 带 look（B）；机制 C |
| **N2** | `0x05ECE76C`（模式表）与 `0x06359738`（影子）是普通 RAM 还是 MMIO 段？软关机后保留多久？ | 决定"首启/重启失效"是否会发生，以及 nonce 是不是必需 | 连续两次开机比较 `lutshadow` 与上一趟 `lutsig`；再查 GX9 内存图的别名/MMIO 区 | 第三方真机说影子保留（B）；我们未上机；两份报告口径冲突 |
| **N3** | 显示块在开机时是否会消费上一趟留在 RAM 的 section（H1b）？ | 决定"LUT 是否可能在我们 install 之前就亮"、以及 `LUTPRE` 是否有价值 | 反相卡开机后计时：<2 s 就反相 = 是；4–6 s = 正常 install 时间轴 | 未证（C） |
| **N4** | `unit` 与 `kind`/场景的完整映射；kind 1/2/3 的真实用途 | `unit` 决定 bank 与影子；写错 bank 会显示/拍照串 | dump 三个池各槽的 `+0x000` 与 `+0x14E4`；按 `get_image` 调用者归类 | 只知 `unit=(kind!=0)`；拍照 wrapper kind=0（A）；场景映射 C |
| **N5** | `flags.bit3`、`value != 0`、`mode 0x4E` 的精确语义 | 影响"绝对输出/增量/亮度"行为；0x05/0x07 之外还有哪些位 | 用不改变节点的 A/B 卡逐位试；真机看直方图/色度 | bit1 有真机结论（B）；其余 C |
| **N6** | staging `0x05EEE9FC` 的完整排布（u16 粒度、unit 0/1 两套偏移）与最终消费者（硬件/DMA/`0x85EEE9FC` 别名？） | 决定我们能否在"上传"层做注入/校验；也是理解 0x04046828 的关键 | dump staging 前后内容；对 `0x05EEE9FC` 下读断点；查 DMA 描述符 | 代码 A；消费者 C |
| **N7** | `0x041BA9EC` 的 clone 方向（live→still）与触发频率 | 决定"挪 hook 到镜像构造点"是否可行 | 断点 `0x041BA9EC`，记录 `r0`、`[job+0xD8]`、`[job+0x2E8]`、`get_image` 返回值 | 静态 A（唯一 memcpy 0x210C）；方向 B；频率 C |
| **N8** | `record+0x190/0x194` 被写到 `sec+0xB70/+0xB74`（签名位），这对字的语义是什么（是固件自定义 LUT 的"签名对"，还是 model/version）？ | CAPLUT 路线填 0 是否安全；换表是否能触发门闸重传 | 找读点（全镜像只找到写）；真机 A/B 填 0/固件原值/nonce 签名 | 写 A；语义 C |
| **N9** | fixed-image 路径的完整触发条件（`byte[desc+0x138]==0xff` 之外）与 `0x06359748` 分支 | 影响回放/固定图是否被染色，以及 `apfix` 判据 | 在 `0x0403E042` 记录 desc+0x138、channel/index；真机回放 A/B | A（分支指令）；场景 B |
| **N10** | GX9 的 5 个 PS 0x0C slot 表出厂是否为空；节点缓冲 `0x074F2544` 是否有数据 | 决定"固件自己的 0x0C"是否跑过；CAPLUT 是否借的是空通路 | dump `0x05F7EB5C`（0x14 B）、`0x074F5E38`（0x140 B）、`0x074F2544`（0x38F4 B） | 未 dump（D1/D3）；C |
| **N11** | RAW 是否受 section/bank 影响；回放是否二次上色 | 影响产品安全与"照片颜色不对"的归因 | RAW+JPEG A/B，dcraw 解码比对；回放看 `apfix` 与画面 | 机制上 RAW 不应走 YUV LUT（B）；未实测 C |
| **N12** | 两个任务/两个核同时 apply/committer 的并发安全 | relay 在显示任务写 section，若拍照 task 同时 apply，可能写撕裂/影子乱序 | 真机压力：连拍 + 取景 + 回放；在 relay 里加序号/自旋锁实验 | 上游用双 plan + 单字发布（B）；我们无锁（A） |
| **N13** | 首次开机"载荷根本没跑"的可观测性（GX9S 静默失败） | 用户看到"没效果"但卡上无日志，无法区分 M1/M2 | loader stub canary；或把 boot beacon 提前到 `payload_verify` 之前 | navv35 的 `when=boot` 在 cfg_load 之后（A）；更早的静默返回 C |
| **N14** | `p_ticks()` 在 `lut3d_init()` 时刻的真实抖动；固定 clock 的两趟是否会碰撞 | 只影响"每趟不同"的软保证；正确性由硬保证兜底 | 连续两次开机比较 `lutnonce`/`lutsig` | 设计上不依赖（A）；真机未测 C |

### 10.1 如果只能先解三个

1. **N1（JPEG 消费者）**：它决定"照片带 look"是结构性的还是偶然的；也是所有"只取景生效"报障的最终判据。
2. **N2（影子/模式表的存储与跨软关机）**：它决定"首启/重启失效"是否会复发，以及 nonce 是否足够。
3. **N6（staging 消费者）或 N4（unit 映射）**：它们决定我们能不能在"上传"层做可观测/可注入，而不是每帧盲写。

---

## 11. 边界：菜单 / OSD / 按键 / 卡加载（LUT 手册里最容易混进来的四件事）

> 这一章不在 LUT 数据通路上，但每一件都会让人误判"LUT 坏了"。写它的目的只有两个：
> ① 把**GX80 上游源码结论**与 **GX9 实测**分开，避免把别的机型的寄存器/位值抄进 GX9；
> ② 把"界面成立 ≠ 功能成立"（navv40 的胶卷选择器）与"设计已定 ≠ 真机已验"写清楚。
> 证据级沿用全书：**A** = GX9 可复算；**B** = 上游源码/真机日志明写、未在 GX9 独立复算；**C** = 未证。

### 11.1 一页对照表（先看这张）

| 主题 | GX80 上游（`repo/developer/src`） | GX9 实测 / 我们的代码 | 能不能照抄 |
|---|---|---|---|
| **相机 OSD 平面** | `disp.c`：接管整屏后把 `v[4..6]`（平面 A/B/C）强制清 0，UI 平面 `v[7]` 只在"模式未知"时按 `VIS_DMODE` 补；`v[8]/v[9]` **只读、从不写** | 显示影子块 `0x05EE5DE4 + idx*0x400`；`+0x1CC` / `+0x20C` 的 **bit0 = OSD 平面 A/B 使能**；`v[8]→+0x1CC`、`v[9]→+0x20C`；`v[7]` 是 **UI 平面（我们的帧）**，碰必黑 | **结构可抄，字段不能抄**：GX9 主关 `v[8]`（`+0x1CC`），`v[9]`（`+0x20C`）是超集；`v[7]` 绝不碰 |
| **按键采样** | `fw.c`：把固件键扫描的 `bl` 改成 `key_tramp`，**每次扫描之后**读同一份键结构体，`pressed = raw & ~prev_raw` 压进 **`QN 32` 环形队列**；菜单开着把 `ks[0]/ks[1]` 清整字；短按组合键 **replay 8 次扫描** | 键字 `0x062191A8`（A）；我们的 `away_kp_press` 是**单个 latch**（A，navv40 日志）；navv42（在建）的源码才实现 32 深环（离线 B） | **结构全抄，地址/位值不能抄** |
| **卡加载时序** | `fw.c:102` `CARD_SETTLE_MS 4000`（卡插入后 4 s 内不碰文件系统）；`FS_QUIET_MS 2000`；派发器**每次 mount 都被调**；`uh_run()<0` + `task_alive()` + `loadmark` 三道锁；**没有循环重试** | 2026-12-12 16:19 冷启动：拔电池 → 插卡 → 开机 → 等 60 s，**卡上零日志**（A）⇒ 载荷这一趟没跑；"没等够 4 s"是 **B 级推断** | **思路可抄**（等静默 + 每次 mount 重来），**地址/文件名/TCB 布局不能抄** |
| **菜单持有** | `menu.c:785-817` 的 `menu_tick()` **没有任何 idle/超时分支**；退出只有快门半按 / Fn2 逐层 / 触摸 Close / 钩子判死；心跳 `>150` 次扫描 ≈ **1.5 s** | 我们的 **60 s 上限是自加的**，navv41 已删（`HOLDMAX` 默认 1,800,000 ms = 30 min，离线 B） | **"不做自动退出"可抄**；所有毫秒阈值要按 GX9 重测 |

### 11.2 OSD：为什么只能"关平面"，不能"盖住"

**GX9 的结构（字段 A / 叠层顺序 B+）**：相机 OSD 是一块**独立扫描平面**（控制字与 writer 是 A），
在混合顺序里叠在**我们合成的 UI 平面之上**（B+：冻结帧上网格仍出现的真机现象 + 平面源独立）。
所以"把菜单画满"盖不住对焦框/水平仪/直方图——只能关它的使能位。

| 字段 | 落点 | 语义 | 级 |
|---|---|---|---|
| `v[8]` | `0x05EE5DE4 + idx*0x400 + 0x1CC` **bit0** | OSD 平面 A 使能（对焦框/网格等在这块） | A（11 份真机 dump 的平面 A 都是 `0x10001C41`） |
| `v[9]` | 同块 `+0x20C` **bit0** | OSD 平面 B 使能；11 份 dump 里它**一直是关的**（`0x00001000`），清它是超集 | A |
| `v[7]` | UI 平面模式 | **我们自己的帧**；`v[7]=0` 会让我们的画面黑 | A（`osd-deep` 已证明） |

- 写点：可见性 applier `0x0407F9AA`（4 B B.W → 28 B 跳板）；叶子 `0x04066622` 用 `bfi` 把
  `v[8]→+0x1CC`、`v[9]→+0x20C`。**不要裸写 `0x05EE5DE4+0x1CC`**：相机自己的 builder 会按当时
  状态重建记录再压回来。
- **GX80 与 GX9 不一样**：上游清的是 `v[4..6]`（平面 A/B/C），`v[8]/v[9]` 在上游**从未被写**。
  所以"GX9 写 `v[8]=0`"是**我们新增的行为**，证据只有 GX9 dump + 离线仿真，不能记在"照抄上游"账上。
- **两种范围**：
  - **菜单级**（navv38 `OSDMENU=1`）：安装时只打补丁不武装；菜单占屏时由看门狗驱动**一次** pass，
    把两块 OSD 平面 bit0 清零；菜单消失先解除武装再驱动一次恢复。优点是取景里保留相机指示；
    缺点是**第一帧可能仍带框**（先合成、后关）。
  - **整会话**（navv4 legacy `OSDOFF=1`）：install 时 patch + arm + replay，filter 常驻，整趟都关。
    **2026-12-13 决定改回这一条**：上游 NOVA 在接管屏幕期间整段关相机叠层（GX80 用 `v[4..6]`），
    队友 FuchaZ 在 GX9 上用整会话 `OSDOFF=1`（真机日志 `osd0=0x10001C40`（bit0=0）→ 释放
    `0x10001C41`（bit0=1））。**旧卡在 AWAY 直通 + `OSDOFF=1` 时 `osdskip=1`，等于一次都没装过**（navv28 起）。
    **代价（用户已同意）**：取景里没有相机的电池 / 快门 / 对焦框 / 水平仪 / 直方图。
    **状态**：决定已下；我们自己的整会话卡**还没上机**。
- 回退：`OSDOFF=0` 回到相机 OSD；`OSDOFF=0 + OSDMENU=0` 完全不关。用法见
  [`docs/USAGE.md`](USAGE.md) §4.5。

**对 LUT 管线的影响**：没有。LUT 写的是 section、走 apply→committer；OSD 是显示层。
但"菜单里看到对焦框"与"LUT 没生效"是**两个独立问题**，别混在一趟里归因。

### 11.3 按键：为什么"连按几次才翻页"

**GX9 的实测（A）**：navv40 那趟真机，84 次交换 / 15.455 s（≈184 ms/次）；我们的
`away_kp_press` 是**一个 latch，不是队列** ⇒ 两次点按挤在两次交换之间时只剩一个事件。
日志形状：`ui=Film rows=12 sel=8 ... frames=85 held_ms=15455`（同一趟还有 LUT 回归 `apbl=0`，见 §11.6）。

**GX80 上游的正解（B，`fw.c`）**：

```
KEY_SITE 0x1651da 的 bl → key_tramp
  key_tramp: 先让固件自己的扫描跑完，再 key_after(ks)
  key_after: pressed = raw & ~prev_raw;   // 只认 0→1 沿
             if (pressed) q_push(pressed); // QN = 32 深 SPSC 环形队列
             prev_raw = raw;               // 每次扫描无条件更新
             菜单开着: ks[0] = ks[1] = 0;  // 整字清零，相机一个键都收不到
             短按组合键被扣下的那一下: replay_scans = 8;  // ≈80 ms（按 ~10 ms/扫描）
```

**我们的实现（navv42，在建，离线 B）**：`AWAY_KPQ_N 32`，采样器（或 KEYPOLL=0 时的看门狗）是**唯一生产者**，
每次与上一次扫描比较、只压 0→1 位图；`prev` 每次无条件更新；**不合成 release**；消费者每次交换
`pop` 一条；队列满**丢最新**并记 `awayqdrop=`。另有"按住 400 ms 后每 90 ms 重复方向键"。
**真机未验。**

> 为什么"采样更快"不够：快采样只降低漏采概率；**单 latch 的容量是 1**，两次事件挤在一起必丢。
> 队列才是结构解。**也不能靠"合成一个 release"去凑**——上游明文禁止（会变成两次事件）。

### 11.4 卡加载：4000 ms 静默期，不是"重试"

**GX80 上游（B，`fw.c:99-114`）**：

```c
#define CARD_SETTLE_MS 4000u
if (!card) { ... return 0; }
if (!fs_card_was) { fs_card_was = 1; fs_card_back = now; ... }
if (fs_card_back && now - fs_card_back < CARD_SETTLE_MS) return 0;  /* 4 s 内一律不许碰文件系统 */
```

- 派发器（2 KiB，`fwdisp.c`）在**每次卡挂载**时被调；`uh_run() < 0`（活着的 NOVA 任务）就
  **什么都不加载**；payload 侧再用 `task_alive()` + `.loadmark` 的 `'LOAD'` 字判断"这次是不是真的
  被重新拷进 RAM"。**重试不写在代码里**——拔插卡/切模式重挂载，系统层面自然"再试一次"。
- 录制期间/之后还有 `FS_QUIET_MS 2000`（录制时文件调用会卡在固件文件系统里）。

**GX9 侧（A + B）**：2026-12-12 16:19 冷启动（拔电池 → 插卡 → 开机 → 等 60 s）**卡上零日志**，
说明载荷这一趟根本没跑；别的场次"第二次开机 3 秒出效果"。⇒ **"插卡后第一次开机不加载"很可能是
没等够 4 秒**（B），不是卡坏。**它与"卡文件系统 `Full Repair Needed`"是两件事**：机内格式化后
首启不加载仍然复现（第 5 次）。
**绕法**：热插卡（开机后再插）、或二次开机；**别**在这一趟上继续堆变量。详见
[`docs/KNOWN-ISSUES.md`](KNOWN-ISSUES.md) KI-01。

### 11.5 菜单持有：上游没有 idle 计时器

- 上游 `menu.c:785-817` 的 `menu_tick()` 里**没有任何"开太久了"的分支**；`menu_open` 记的
  `opened_at` 只用于开场动画。退出只有：快门半按（`K_HALF`）、Fn2 逐层 `pop()`、触摸 Close、
  钩子判死后的 `menu_close()`。
- 安全网是**看门狗**，不是计时器：`++S.heartbeat > 150` 次扫描 ≈ **1.5 s** → 关菜单、清状态、
  还屏；显示 dead-man `DISP_DEAD_MS 3000`；交接兜底 `DISP_REL_TIMEOUT_MS 1500`。
- **我们的 60 s 上限是自加的**，navv41 已删：`HOLDMAX=`（默认 **1,800,000 ms = 30 min**）作为
  `HOLD=` 的上限；`HOLD_CEIL_MS=86400000` 只是解析边界。离线 B，真机未验。
  旧卡仍按各自 CFG 的 `HOLD`/`FRAMES` 释放——看到"菜单挂一会儿自己退出"先查卡上的值。

### 11.6 与本书其余部分的关系（边界声明）

- **不改变任何一个 LUT 地址**：本章的 `+0x1CC` / `0x062191A8` 等是显示/按键层，不是 `image+0x14E4`、
  `0x0403E990`、`0x0403E87E`、`0x06359738`。
- **不把 GX80 的位值当 GX9**：`v[4..6]`、`KEY_SITE 0x1651da`、`K_*` 位值、TCB 布局、SCR_W=720
  都是 GX80 的；GX9 用本章的字段/地址。
- **界面 ≠ 功能**：navv40 的胶卷选择器是反例——`ui=Film rows=12` 证明界面成立，`apbl=0` 证明
  功能没成立（CFG 511 B 截断）。判"能不能用"永远看功能字段（`apbl`/`luton`/`lutsig`），不看画面
  有没有格子。

### 11.7 English summary

- **OSD**: the camera OSD is a **separate scan-out plane above our UI plane**. On GX9 the enable bits are
  `+0x1CC` / `+0x20C` (written from `v[8]` / `v[9]`); `v[7]` is **our frame — never touch it**. Upstream
  GX80 clears `v[4..6]` (planes A/B/C) instead — **copy the structure, not the fields**. Whole-session
  `OSDOFF=1` is the 2026-12-13 decision (camera icons disappear; the user agreed); our own card has not
  run it yet. An `AWAY` card with `OSDOFF=1` used to take `osdskip=1`, i.e. it never installed the filter.
- **Keys**: a single latch drops taps (navv40 hardware log: 84 exchanges / 15.455 s). Upstream uses a
  **32-deep ring + 0→1 edges only + whole-word clear while the menu is open + replay 8 scans**; navv42
  (in progress) implements that shape offline. Its addresses and `K_*` bit values are GX80’s — do not copy them.
- **Card load**: upstream waits **4000 ms of silence** after a card is inserted (`CARD_SETTLE_MS`) before
  touching the file system, and “retries” by entering again on every mount — there is no retry loop. Our
  GX9 cold boot wrote zero log, so “the first boot after insertion does not load” is **most likely
  “did not wait 4 s”** (grade B), not a bad card.
- **Menu hold**: upstream has **no idle timer**; our 60 s cap was self-added and is removed in navv41
  (`HOLDMAX`, default 30 min, offline).
- **UI ≠ function**: navv40’s picker drew 12 cells (`ui=Film rows=12`) but the LUT stayed off
  (`apbl=0`, CFG truncated at 511 B). Always judge by the function fields (`apbl`, `luton`, `lutsig`),
  not by “the grid is visible”.

---

## 附录 A：地址索引（按用途）

| 地址 | 名字/用途 | 级 |
|---|---|---|
| `0x0403E990` | apply（LUT 提交入口） | A |
| `0x0403E87E` | 门闸 / committer | A |
| `0x0403E828` | 8 段上传描述符生成 | A |
| `0x04040D00` | apply → `0x040466C4` 写 bank | A |
| `0x04040D0C` | apply → `0x04046706` 清 bank | A |
| `0x04040D18` | 上传包装 → `0x04046828` | A |
| `0x04046828` | 节点搬进 staging `0x05EEE9FC` | A |
| `0x05EEE9FC` | staging 基址 | A |
| `0x040466C4` | bank 控制字合成/写 | A |
| `0x04046706` | 清 bank | A |
| `0x7C028000` / `0x7C028004` / `0x7C028008` | unit 0 control / value / clear | A |
| `0x7C028E00` / `0x7C028E02` / `0x7C028E04` | unit 非 0 control / value / clear | A |
| `0x06359738` | 签名影子（+unit*8） | A |
| `0x05ECE76C` | 已编程 mode 表（+unit*4） | A |
| `0x0423C628` | 签名比较器 | A |
| `0x0403F31E` | apply 站点 A（`bl`，LR `0x0403F322`） | A |
| `0x0403F7B6` | apply 站点 B（`b.w`，LR `0x0403E07A`） | A |
| `0x0403F71E` | fixed-image apply 包装 | A |
| `0x0403E042` | 通道/固定图分支（`desc+0x138==0xff`） | A |
| `0x0403E07A` | 站点 B 的运行时 LR | A |
| `0x0635B854` | 固定 image（路径 B 主） | A |
| `0x06359748` | 固定 image 另一分支（`r0==0`，字面量 `0x0403F838`） | A |
| `0x0405056C` | `get_image(kind,index)` | A |
| `0x0738D028` | kind 0 池（8 槽） | A |
| `0x0739D888` | kind 1/2/3/>=9 池（164 槽） | A |
| `0x074F0438` | kind 8 单图池 | A |
| `0x210C` | image 步长/大小 | A |
| `0x14E4` | section 在 image 内的偏移 | A |
| `0xB70` | 签名在 section 内的偏移 | A |
| `0xB78` | 邻块起点（禁写） | A |
| `0x040513BC` | capture record builder | A |
| `0x04051A46` | 风格字节判定（`source[0x188]==0x0C`） | A |
| `0x05F7EB5C` | PS 0x0C slot 指针表（5×u32） | A |
| `0x05F7EB70` | model/version 对表（5×8 B；实际被当作固件自定义 LUT 的**签名源**） | A |
| `0x074F5E38` | 描述符表（5×0x40） | A |
| `0x074F2544` | 节点缓冲（5×2916） | A |
| `0x041C7E80` | 拍照 section rebuild | A |
| `0x041C7F04` | 0x0C 分支（检查 `record[0x18C]`） | A |
| `0x041C80EE` / `0x041C8114` | 尾部 value/flags 写回 | A |
| `0x04693244` | 样式表（12 B/项） | A |
| `0x041D09C0` | capture develop | A |
| `0x041D0CC4` | `bl 0x041D10BC`（CAPLUT 站点 B） | A |
| `0x041D10BC` | 按 `sec[4]` 设强度 | A |
| `0x041D0CCE` | develop 尾 `b.w 0x041C7DBA` | A |
| `0x04051BDC` | capture wrapper | A |
| `0x04051C82` | record 补丁站点（CAPLUT A） | A |
| `0x04051C86` | `bl 0x041D09C0` | A |
| `0x03E9F0EC` | apply 跳板（8 B） | A |
| `0x041BA9EC` | 整镜像 clone（唯一 `memcpy 0x210C`） | A |
| `0x0403EBBE` / `0x0403EAAE` | 单镜像初始化 / 清 section 头 | A |
| `0x0405B3E4` | kind 4 单图写 `image+0x14E4=1` | A |
| `0x03FC5D62` | 固件 memcpy（拍照 builder 用） | A |
| `0x05EC0B4C` | UI mode 读取（`0x3001` 回放闸门的候选） | A（地址）/ C（语义） |
| `0x06357F08` | 旧文档误写的"模式表"；门闸真正用的是 `0x05ECE76C` | A |

## 附录 B：复现命令

```bash
cd D:/deepseek-harness/default-workspace/nova-gx9

# 反汇编任意地址（capstone，base 0x03E80000）
python out/lut-capture/gx9dis.py r 0x0403E87E 0x120
python out/lut-capture/gx9dis.py r 0x0403E990 0x50
python out/lut-capture/gx9dis.py r 0x0423C628 0x40
python out/lut-capture/gx9dis.py r 0x04046828 0xB0
python out/lut-capture/gx9dis.py r 0x0405056C 0x78

# 门闸仿真：真固件指令，看"上传/return"（A）
python out/lut-boot-timing/gate_sim.py

# 载荷时序仿真：真 BIN + 真卡文件（A）
python out/lut-boot-timing/payload_timeline.py

# 转换器自检（38 条）
python tools/cube2novalut.py --selftest

# 12 条 look + 295 条验证
python out/luts/build/mklooks.py
python out/luts/build/verify_library.py

# 出卡（桌面）
python tools/mk_lut_cards.py --looks kodak-2383 --force

# navv35 的离线证据 / 等价 / LUT boot 套件
cd port/gx9/navv35
sh build_navv35.sh
python -B test_navv35_lutboot.py --bin out/navv35.sealed.bin --nm out/navanav.nm.txt \
        --parent ../../out/GX9LDR_NAVV31.BIN
```

## 附录 C：术语与卡文件

| 术语 | 含义 |
|---|---|
| **section** | `image + 0x14E4` 的 0xC20 B 区域；前 0xB78 B 是本手册讨论的 LUT 段 |
| **image** | 0x210C B 的寄存器镜像；`get_image(kind,index)` 返回它的基址 |
| **unit** | section 的第一个 u32；固件按 `(kind!=0)` 归一化成 0/1；选 bank 与影子 |
| **mode** | section+8；7 = custom（节点取自本段）；其它是固件样式/ROM |
| **flags** | section+4；bit0 enable、bit1 Y、bit3 delta、bit2 忽略 |
| **shadow** | `0x06359738`，固件记住的"上次上传的签名" |
| **mode table** | `0x05ECE76C`，固件记住的"该 unit 上次编程的 mode" |
| **signature** | section+0xB70 的 8 B；只比 byte0..2 + u16@4 + u16@6 |
| **relay** | 我们装在 apply 站点上的分流器（`0x03E9F0EC` → `lut3d_relay`） |
| **CAPLUT** | 备用路线：在拍照 record/builder 上注入我们的表（navv30） |

**卡根目录四件套**：`GX9LDR.BIN`（载荷）、`NOVAHOLD.CFG`（开关）、`NOVALUT.BIN`（表）、`NOVALANG.BIN`（语言包）。
LUT 相关键：`AWAY=1`、`LUTHOOK=1`、`LUTSTR=0..4`、`LUTPROBE=1`（只读）、`AWAYDOT=1`（对照点）、`CAPLUT=1`（备用路线，navv30）。
`AWAY=1` 的语义是**不抢屏**：载荷不画首帧，让相机自己的取景帧上屏；LUT 仍由 relay 每帧写 section 并走 apply [A]。
`LUTPROBE=1` 是只读探针：记录 apply 的 LR/次数，不写 section；`LUTHOOK=1` 才是写表。

## 附录 D：本手册的边界

- **固件版本**：只对 V1.5（`0x0151`）的 `out/gx9_dec/03_program.bin` 负责；换固件后所有地址、原字节、门闸分支都要重新验。
- **我们自己的真机覆盖**：navv28 卡（取景 + JPEG 带 look）、navv34（Fn2/直通）、navv36（青橙真 look
  取景 + JPEG）是本手册引用的**真机成功证据**；navv40 上机证明了**胶卷选择器界面**成立、同时暴露
  LUT 回归（`apbl=0`，CFG 截断，§11.6）。navv35（nonce/真值日志）、navv29（仪表）、navv39/41、
  整会话 `OSDOFF=1` 与按键队列**未上机** [B/C]。
- **§11 的边界**：该章只写菜单/OSD/按键/卡加载的结论与证据级；它**不改变**本手册的 LUT 地址表，
  也不把 GX80 的位值/地址升级成 GX9 事实。
- **第三方结论**：novax9/Muyky/FuchaZ 的内容只作为旁证标 B/C；本手册不把 release note 当事实。
- **不做的事**：本手册不提供绕过签名/安装门的做法；所有补丁都要求原字节校验 + fail-closed。
- **勘误入口**：如果真机结果与本书冲突，以**固件字节 + 可重跑脚本**为准；先把冲突写进 `reports/`，再改本手册。

