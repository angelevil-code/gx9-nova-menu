# 拍照带 look：`CAPTURE-LUT-SPEC.md` 逐条核对 + 拍照路径分析（2026-12-12）

> 对象：[`hoangphi01/novax9` 的 `docs/CAPTURE-LUT-SPEC.md`](https://github.com/hoangphi01/novax9/blob/main/docs/CAPTURE-LUT-SPEC.md)（2026-12-11 15:19Z 提交，本轮从
> `raw.githubusercontent.com` 取到 200 OK 的全文）与其 v0.1.3 的 "saved photos now carry the selected film" 自述。
> 方法：**纯离线**。全部 A 级结论用本仓库官方 1.5 明文镜像 `out/gx9_dec/03_program.bin`
> （base `0x03E80000`）重新反汇编/扫描得出；复算脚本本轮新建在 `out/lut-capture/gx9dis.py`。
> **没有连相机、没有改 `port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、卡包；没有写任何载荷。**
> 本轮**没有真机**，下文不出现"已上机"。

---

## 0. 结论（先看这三段）

### 0.1 规范有几条对不上？

**逐条核对 16 项：12 项 ✔（逐字节/逐指令成立）；1 项 ✘（与我们的镜像直接冲突）；3 项 ≈
（语义口径不对或只是 C 级）。另外 #8/#10 的字段宽度在表内重叠（一处表格瑕疵），#14 是
"只证机制、不证现象"的硬件项（已计入 ≈）。**

- **硬冲突（1 项）**：§1/§2 的核心功能断言 —— "**single funnel for both live view and the
  saved JPEG** … grade at the push and you grade both … **no separate encode path**"。
  我们的镜像里 apply `0x0403E990` **只挂在 AVIO 输出任务**（通道 `0x23`/`0x22`）的显示 develop 链上；
  拍照的 section 是**另一条链**在 `0x041C7E80` 里重建的（`0x04051C7E → 0x040513BC → 0x041D09C0
  → 0x041C7E80`），这条链**没有任何一处直接调用 apply 或 committer**。两条直接调用图不相交
  （唯一可能的连接是 AVIO 消息队列的运行时投递，静态不能证伪）。
  ⇒ "一个漏斗把 LUT 烘进 JPEG" 在我们的镜像里**没有证据支持**，至少不是"没有独立编码通路"。
- **口径不对/未证（3 项）**：
  1. §3 `unit (0 = live view, 1 = stills)` —— 字段存在、确实决定 2 组硬件 LUT 寄存器；
     `0x041C7E80` 把拍照 record 的 `kind`（`record+4`）**归一化**成 0/1（kind==0→0，否则→1），
     所以 unit 只区分 "kind 0 池 / 非 0 池"，"0=取景 / 1=拍照" 仍是规范的归纳，**没有代码级证据**。
  2. §2 `0x0403f31e` = "**live view + still capture**" —— 我们能证的是它是 **AVIO 输出任务的
     显示/develop 调用点**（两个通道 `0x23`/`0x22` 都进它），不是"拍照编码"的调用点。
  3. §6 的 HOT 频率（`0x04230A02` ~1236 次/s、`0x041C7E80` "每帧"）—— 地址/函数身份 A 级，
     频率是他们的硬件测量（C），我们不反驳也未能确认。
- **表内自相矛盾（#8/#10 的表格瑕疵）**：§3 字段表把 `sec+0x04` 写成 **u32 flags**，同时把 `sec+0x06` 写成
  **u16 value** —— 两个字段在字节上重叠（+4..+7 与 +6..+7）。反汇编的真实读法是
  **`ldrb [sec+4]` 取 flags，`ldrh [sec+6]` 取 value**；写 u32 flags 会顺带写掉 value。
- **只证机制、不证现象（#14，硬件项）**：§5 "constant signature freezes the saved file on the first film
  of a session"。签名比较与"不变化就不重传"的机制我们逐条对上了（A），但"照片冻结在本次会话
  第一卷"是硬件行为，本轮没有真机，不能证。
- 成立的 12 项：身份/版本、漏斗链、两个 caller 的指令与 LR、`sec=image+0x14E4`、flags 位定义、
  `0x05` vs `0x07`、`sec+6`、`mode=7`、729×4B 节点布局、`+0xb70` 签名与比较器 `0x0423C628`、
  安全预检 model/version/原指令字——**全部与我们的镜像一致**，其中 `+0xb70` 我们**已经实现**
  （见 §2 第 13 条）。

### 0.2 拍照为什么不带 look？

**静态能证明的**：apply 的两个调用点都在 AVIO 输出链里（§3.1）；拍照链在 `0x041C7E80` 里重建
section（`unit=(kind!=0)`、`flags=样式表值`（mode 7 **是 0x05**）、`mode=样式码`，只有
Photo Style `0x0c` 才有自定义 LUT 指针），这条链**不调用 apply**（§3.3，本轮对
`0x041D09C0..0x041D0CCE` 全段扫描 0 命中）。所以"显示侧的 apply 推表" 与 "拍照 encode 读表"
之间**没有静态可见的交接点**。

**为什么表现为"只有预览"**，按证据强弱排：

1. **H1（最可能，A 级机制 + 未证时序）**：拍照 develop 每次都把 section **重建**成固件样式
   （mode 写成 0x23/0x25/0x26/0x27 之类，flags 写成样式表值；连 mode 7 的固件值都是 **0x05**），
   而我们的写入发生在 AVIO 显示 apply 上、在这之后被覆盖。编码器（或 `+0x205C` 那块 0xA8 B 的
   ISP 描述符）读到的是重建后的 section ⇒ JPEG 是固件样式，预览帧一直是我们表。
2. **H2（未证）**：两个 unit 是两组硬件 bank（`0x040466C4` 按 `[sec+0]` 选寄存器组，A 级）；
   显示侧只推了 unit 0，拍照用的 unit 1 没人推。若拍照确实不在 AVIO 链上，这条与 H1 叠加。
3. **H3（A 级机制，已被我们规避）**：签名不变就不重传。mode 已是 7 且签名等于 `0x06359738[unit]`
   时 committer 直接跳过上传。我们 navv20 每次换表换 serial，所以**不是**我们当前的主要候选；
   但对手 0.1.2 的"换 look 无效"很可能就是这条。
4. **H4（未证，但必须排除）**：JPEG 编码器根本不消费 3D LUT bank，3D LUT 只在显示通路。
   若如此，任何在 apply/section 上做的改动都不会进 JPEG，只能走像素后处理或官方 Photo Style。
   FuchaZ Flight 2B2 的蓝 JPEG（B 级）与 novax9 0.1.3 自述（C 级）都**反对**这条，但都不是我们的证据。

### 0.3 最小改动

**不要碰 `0x041C7E80`**（规范自己把它列为 HOT；它每次 develop 都重建 section，时机敏感）。
最小改动是**一处 4 B BL 站点**：

- 站点 `0x041D0CC4`（`bl 0x041D10BC`，就在 `0x041D0CBE bl 0x041C7E80` 之后）换成 relay：
  从 `r0 = record` 取 `image = [record]`；仅当 `sec[0] == 1`（非 live 池）、LUT 开、
  非只读探针时：写 `image+0x14E4` 的 section（flags `0x07` / value `0` / mode `7` / 729×4 B /
  换表换的 serial 签名），**再用固件自己的 `0x0403E990(sec)` 推一次**（覆盖"HW bank"模型），
  最后执行被替换的 `0x041D10BC(record)`。
- 这样同时覆盖 §3.5 的 H1（section 在 builder 之后、`0x041D10BC` 读到 flags==7 之前被我们改写，
  它会按 `0x83` 走"自定义强度"）与 H2（bank 被 apply 正式上传）。
- 前置条件：**先跑一次只读探针**（`LUTHOOK=0 LUTPROBE=1`），确认拍照那一路的 `sec/unit` 到底
  有没有进 apply；如果已经进了，这个改动就是多余的，只需查 serial/时序。
- 风险与真机 dump 清单见 §5.4、§5.5。

> **重要更正（前提）**：`CURRENT.md:83-84` 与 `reports/hw-verified-2026-12-11.md:68` 都写着
> **`LUTHOOK`（实时 LUT）尚未真机验证**。因此"我们目前只有取景预览"**不是我们的一手观察**；
> 目前能引用的"预览有、JPEG 没有"只有 novax9 用户 issue #2/#3（C 级），而 FuchaZ 的 2B2
> 真机日志/照片（B 级）显示 **JPEG 也出 LUT（蓝色）**。本报告把这一条当作**待验证前提**处理，
> 不当作既成事实。

---

## 1. 证据分级与复算

| 级别 | 含义 | 本报告用法 |
|---|---|---|
| **A** | 本仓库官方 1.5 明文镜像逐字节/逐指令复算，脚本可重跑 | 地址、指令字、字段偏移、比较器语义、调用图 |
| **B** | 第三方真机日志/照片（FuchaZ / Muyky），原文或日志在公开仓库 | 只作旁证，注明来源 |
| **C** | 对手自述（novax9 release note / spec / issue 回复） | 只作待核对的断言 |

复算脚本：`out/lut-capture/gx9dis.py`（capstone Thumb 反汇编 + 定址）。本轮新增的地址级结论都可
用它重放到 `out/gx9_dec/03_program.bin`。旧的 A 级证据：`reports/lut-audit-2026-12-09.md:44`、
`reports/lut-debug-2026-12-09.md:258`、`reports/navv20-2026-12-11.md:36-44`、`reports/muyky-audit-2026-12-09.md:139`。

---

## 2. 规范逐条核对表

> 表里"我们的证据"默认 A 级；引用旧报告时标行号。`一致?` 只有三种：**✔**（逐条成立）、
> **≈**（部分/口径不同/未证）、**✘**（与镜像冲突）。

| # | 他们的断言（原文要点） | 我们的证据 | 一致? | 备注 |
|---|---|---|---|---|
| 1 | GX9 MC282，fw 1.5（`0x0151`），program 载入基址 `0x03e80000`，file offset = addr − base | 版本 u16 @ `0x03F60002` = **`0x0151`**（4 B：`51 01 22 06`）；型号串 @ `0x03F1C020` = **`DC-GX9\0`**；我们的镜像基址/偏移约定一致 | ✔ | 身份门可原样使用 |
| 2 | 单漏斗：HW ← `0x04040d18` / `0x04046828` ← `0x0403e87e` ← `0x0403e990` ← callers | 逐条命中：`0x0403E990` 尾部 `bl 0x0403E87E`（`0x0403E9CE`）；`0x0403E87E` 上传分支 `bl 0x04040D18`（`0x0403E986`）；`0x04040D18` 内 `bl 0x04046828`（`0x04040D1E`，**全镜像唯一调用者**）；`0x04046828` 把 8 个子格写进 staging 表 `0x05EEE9FC`（8 组 125/100/100/80/100/80/80/64 = 729） | ✔ | 链本身 A 级；`0x85EEE9FC` 的最终 MMIO 落在 postboot，未复算（C→A 的边界） |
| 3 | 同一条漏斗同时服务 live view 与 saved JPEG；"grade at the push and you grade both"，**没有独立编码通路** | apply 只有 2 个直接调用点（本轮独立复扫：`bl` 1 + `b.w` 1，字面量引用 0）；两点都在 **AVIO 输出任务**链上（§3.1）。拍照链 `0x04051C7E → 0x040513BC → 0x041D09C0 → 0x041C7E80` 全段无 apply/committer 调用（§3.3） | **✘** | **本报告的核心冲突项**。不是"链错"，是"把显示侧的推表当成编码侧的推表" |
| 4 | caller 1：`0x0403f31e` `bl 0x0403e990`，原字 `0xfb37f7ff`，用于 live view + still capture，入口 `r0 = sec` | 站点字节 `fb 37 f7 ff`（LE 字 `0xFFF737FB`，同一串字节，只是"原字"按大端写法记录）；`bl` 返回地址 `0x0403F322`；apply 入口 `r0 = image+0x14E4` | ✔（地址/指令） | "live view + still capture" 这半句见 §4.2 |
| 5 | caller 2：`0x0403f7b6` `b.w 0x0403e990`（尾跳，`LR = 0x0403e07a`），用于 playback / auto-review | `0x0403F71E` 内 `pop.w {r4,r5,r6,lr}` 后 `b.w 0x0403E990`（`0x0403F7B6`），LR 恢复为 `0x0403E07A`。该函数用**固定全局 image**（`0x0635B854` 或 `0x06359748`），先 `0x0403F5BC` 清一堆字段 | ✔ | "playback/auto-review" 与我们的"固定图像/回看"是同一结论（`reports/navv20-2026-12-11.md:57-86`） |
| 6 | `sec = image + 0x14e4` | `0x0403F318 movw r0,#0x14E4; add r0,r4; bl 0x0403E990`；`0x0403F7AC` 同形；全镜像 `movw #0x14E4` 只有 5 处（apply×2、image 清零、`0x0405B3E4`、`0x041C7E8C`） | ✔ | `0x205C` 是 `0x14E4+0xB78` 的**紧邻另一块**，不是 section（我方旧结论正确，`reports/muyky-audit-2026-12-09.md:139`） |
| 7 | `sec+0x00` u32 unit（0=live, 1=stills），**保留、别动** | apply `ldr r0,[sec]`，把 unit 放进描述符；committer 用 unit 选 `0x06359738 + unit*8` 的签名影子与 `0x05ECE76C + unit*4` 的已编程 mode；`0x040466C4` 按 `[sec+0]` 选**两组 HW 寄存器**。**但**：拍照 builder `0x041C7E80` 把 `unit` **归一化**为 `(byte[record+4] != 0)`（kind 0→0，其余→1）；committer 只认 0/1 | ≈ | 字段与"别动"成立；**"0=取景/1=拍照"未证**，unit 只是 kind 归一化后的 0/1。我们 navv20 不写 `sec+0`，符合"别动" |
| 8 | `sec+0x04` u32 flags；apply 读 **bit0/1/3**，bit2 忽略 | `0x0403E9A0 ldrb [r4,#4]; and #1`；`0x0403E9A8 ubfx #1,#1`；`0x0403E9B0 ubfx #3,#1`；**没有 bit2 的读取**。`0x040466C4` 拼 `control = b0 OR b1<<1 OR b0<<2 OR b3<<3` | ✔ | 补充：control 的 bit2 来自 **flags bit0**，不是 flags bit2；写 flags bit2 确实无效 |
| 9 | `0x05` = 只有色度（丢 Y）；`0x07` = 完整 Y+Cb+Cr；bit1 = luma | `0x05` vs `0x07` 只差 bit1；bit1 进 `control` 的 bit1。三条独立证据：反汇编（本轮）、NOVA `repo/developer/src/feat.c:918` 原注释、Muyky 真机 A/B（B 级）。**附加 A 级新证**：固件样式表 `0x04693244`（12 B/项）里 **mode 7 的 flags 是 `0x05`**，mode `0x1B/0x1C/0x23/0x25/0x26/0x27` 才是 `0x07` | ✔ | 连固件自己的"自定义 LUT"都是 chroma-only；要完整 look 必须在 builder 之后覆盖成 `0x07` |
| 10 | `sec+0x06` u16 = 0 | apply `ldrh r0,[r4,#6]` 放进描述符交给 `0x04040D00`；我们写 u16 0（`lut3d_lite.c:82-84`）。**语义**规范没给 | ✔ | 与 #8 的 u32 宽度重叠，见 §4.4 |
| 11 | `sec+0x08` u32 mode = **7**（custom 9×9×9） | committer `ldr r0,[r4,#8]; cmp #7` 走自定义分支；mode 表 `0x04693244` 的其它值是固件样式码（3/5/6/8/0x23/0x26/0x27…）；我们写 7 | ✔ | `0x4E` 是 committer 的特判值（`cmp r1,#0x4E`），规范未提，不影响结论 |
| 12 | `sec+0x0c` 2916 B = 729×u32；`node = y OR (cr<<16) OR (cb<<22)`；Venus 8 子格 | 我们的 packer 输出 `w = Y OR Cr<<16 OR Cb<<22`（`lut3d_lite.c` 的 `w = packed[2i] OR packed[2i+1]<<16`，`packed[2i+1] = Cr OR (Cb<<6)`）；8 子格顺序 `{0,4,1,2,5,6,3,7}` 与上游 `repo/developer/src/lut3d.c` **2916 B 逐字节相同**（`reports/navv13-2026-12-09.md:47-58`） | ✔ | 这条我们**独立复算过**，不是照抄 |
| 13 | `sec+0xb70` 8 B 变化签名；比较器 `0x0423c628` 比 bytes 0,1,2 与 `+4/+6` 两个 u16，**忽略 byte3**，对 `0x06359738[unit]`；不同才上传 | 逐条命中：`0x0403E89C ldr r0,=0x06359738`；`add.w r7,r0,unit*8`；`add.w r0,sec,#0xB70`；`bl 0x0423C628`；`cmp r0,#1; bne skip`；`memcpy(shadow,sec+0xB70,8)`。比较器本体：`ldrb/ldrsb [0..2]`、`ldrh [4]`、`ldrh [6]`，**不读 [3]**，不同返回 1 | ✔ | 布局与我们实现完全一致：`lut3d_sig_write()` `port/gx9/navv20/lut3d_lite.c:52-63`（byte3='L'，u16@4=`0x5800 OR (serial>>24)`，u16@6=`0x4C33`）；relay 里同样写 `+0xB70/+0xB74`（`port/gx9/navv20/lut_relay.S:126-134`）。**这一条不是"照他们的"，我们 12-09 就这么写了** |
| 14 | 签名不变 → 不重传；**常数签名会把 saved file 冻结在本次会话第一卷**（预览仍更新） | 机制 A 级：mode==7 时先比签名，`r6=1` 才继续；`cmp r6,#0; beq 0x403E98A`（跳过 `0x04040D18`）；mode==已编程值且签名相同 → 直接返回。**"照片冻结"现象未证** | ≈ | 机制我们完全同意；"卷"是内存/缓存语义，不是胶卷；现象需真机 |
| 15 | HOT：`0x04230a02` ISP-commit（~1236 次/s）、`0x041c7e80` stills section builder（每帧、在 capture develop 路径上）——**不要 hook** | 两个地址都是函数入口：`0x04230A02 push.w {r4-r8,lr}`（合法入口）；`0x041C7E80` 只有一个静态调用者 `0x041D0CBE`（在 `0x041D09C0` 的 develop 尾段），函数体写 section（见 §3.3） | ≈ | 地址/函数身份 A；**"1236 次/s"与"每帧"是硬件测量（C）**，我们不反驳，但也不能确认。阻止 hook 的理由（它每 develop 都重建 section）成立 |
| 16 | 安全：预检原字（`0x0403f31e == 0xfb37f7ff`）、model `"DC-GX9"` @ `0x03f1c020`、version `0x0151` @ `0x03f60002` | 三条全部逐字节命中（同 #1/#4） | ✔ | 我们的安装门禁本来就是这套（`port/gx9/navv20/lut_hook.c`），可互相校验 |

**统计**：✔ 12 项（#1,#2,#4,#5,#6,#8,#9,#10,#11,#12,#13,#16）；✘ 1 项（#3）；
≈ 3 项（#7 unit 语义、#14 现象、#15 频率）。按任务口径"对不上"= **1 条硬冲突（#3）+ 2 条语义口径
（#7 的 unit 映射、#4/#5 把 f31e 说成拍照）+ 1 条表内矛盾（#8/#10 字段重叠）**。

---

## 3. 拍照路径 vs 取景路径

### 3.1 apply 的两个入口，以及它们真正挂在哪

全 program 段对 `0x0403E990` 的直接分支只有 2 条（本轮独立复扫确认，与 `reports/navv20-2026-12-11.md:36-44` 一致）：

```
0x0403F31E  fb 37 f7 ff   bl  #0x0403E990      ; 返回地址 0x0403F322
0x0403F7B6  ff f7 eb b8   b.w #0x0403E990      ; 尾跳，LR = 0x0403E07A
```

**路径 A 的真实调用链（A 级，逐条 bl 目标）**：

```
0x03F6FA42  (AVIO 输出任务，通道 0x23，消息类型 0x36)
0x03F6FB14  (AVIO 输出任务，通道 0x22，消息类型 0x35)
    -> 0x0403D77A  (develop 分发器；按 mode 0x22/0x23 分支)
    -> 0x0403D2A6  (显示/develop 主体)
    -> 0x0403D6B8  -> 0x0403E042  (AVIO 通道函数：ldrb [desc+0x138] 作为闸门)
    -> 0x0403EE68  (把 channel/index 解析成真正的 image，再干活)
    -> 0x0403F31E  -> 0x0403E990  (apply)
```

两条 AVIO 通道的 `.data` 状态指针也各不相同（A 级字面量）：通道 `0x23` 用 `0x063575C4`，
通道 `0x22` 用 `0x06357BB4`。`0x0403E042` 的分支条件是 `byte[desc+0x138]`：

- `== 0xff` → 走 **路径 B**（`0x0403F71E`，固定 image `0x0635B854` / `0x06359748`，先清后推）；
- 否则 → 走路径 A，`0x0403EE68(channel = byte[desc+0x138], r1 = [desc+0x13c], r2 = [desc+0x140], r3)`。

`0x0403EE68` 里 `bl 0x0405056C` 才是"image 解析器"（下面 §3.2）；apply 拿到的 `sec` 来自
**解析后的 image**，不是调用者传进来的描述符。

**结论**：路径 A 是 **AVIO 输出/显示 develop**。规范把它叫 "dispatcher path / live view + still
capture" 只对了一半：它确实是"显示一张图"的低频分发器，但**没有一条从拍照 record 到它的静态调用边**。

### 3.2 `get_image(kind, index)`：三个 image 池

`0x0405056C(r0 = kind/channel, r1 = index)` 是本项目旧报告里的"分发器"（28 个调用者，只返回指针）。
本轮把它解开了（A 级，字面量已定址）：

| kind / channel | 池基址 | 槽数 | 说明 |
|---|---|---|---|
| `0` | `0x0738D028` | **8**（`0x843*4 = 0x210C` 步长） | 旧报告称 "kind 0 table / 8 slots"，我们头文件同值（`port/gx9/navv20/lut_hook.h:60`） |
| `1,2,3` 以及 **≥9（含 AVIO 0x22/0x23）** | `0x0739D888` | **164**（`0xA4`，越界归 0） | 与 `lut_hook.h:61` 的 `LUT_IMG1_BASE` 同值 |
| `8` | `0x074F0438` | 1 | 单张固定图 |
| `4..7` | 跳到别的模块（`0x405B126 / 0x4269A6E / 0x426A7EC / 0x426A340`） | — | 不是本报告的 image 池 |

**这条很关键**：AVIO 通道 `0x22/0x23` 走"≥9"分支 ⇒ **显示侧 apply 解析出来的 image 来自
164 槽池 `0x0739D888`**，也就是拍照 record 用的**同一个池**（不是 8 槽的 live view 池）。
所以"拍照走的是另一个 image"这句话要精确成：**同一个 164 槽池里的不同 slot**；`slot` 来自
描述符 `[desc+0x13c]`。要不要给某个 slot 单独补写，我们已经有 `slot_sec(kind, idx)` 的基址/步长
（`lut_hook.c` 的 `LUT_IMG0_BASE/LUT_IMG1_BASE/LUT_IMG_STRIDE`），但目前 **只有菜单写入路径用它**，
apply relay 只写"固件递进来的那个 sec"。

### 3.3 拍照链：record 构建 → 自定义 LUT 指针 → section 重建

拍照/出图侧的调用链（A 级，逐条 bl）：

```
0x04051C7E  bl 0x040513BC        ; 在栈上构建 capture record
0x04051C86  bl 0x041D09C0        ; develop（JPEG/图像处理）
   0x041D09C0 -> ... -> 0x041D0CBE  bl 0x041C7E80   ; 重建 image 的 LUT section
   0x041D09C0 -> 0x041D0CC4         bl 0x041D10BC   ; 按 flags 设强度/模式字段
   0x041D09C0 -> 0x041D0CCE         b.w 0x041C7DBA  ; develop 尾
```

> **注（证据边界）**：这条链"是不是最终 JPEG 编码器"是**推断**——`0x041D09C0` 的调用者都在
> `0x0405xxxx`（显示/图像服务区），函数体是"record → section → 强度 → develop 尾"，没有出现
> JPEG 的 SOI/EOI 标记；`a:\%08d.jpg` 文件名字符串确实在 `0x040EFxxx` 模块（A 级存在），但本轮
> 没有把"写卡"链逐条追到 `0x041D09C0`。本报告把它叫"拍照/出图链"；结论**不依赖**"它就是编码器"
> 这个命名，只依赖"它是唯一在拍照 record 上重建 LUT section 的链"（A 级）。

`0x040513BC`（record 构建）做了这些事（A 级）：

- `r6 = byte[r1]`（调用者给的 **kind**）；`image = get_image(kind, [r1+4])`；`record[0] = image`，
  `record[4] = kind`；
- `record[0x18C] = 0`；**只有当 `[source+0x188] == 0x0c`（Photo Style 0x0C）时** 才从一个
  slot 表里取自定义 LUT 指针写进 `record[0x18C]`，并把 `record[0x190/0x194]` 填上
  （地址 `0x074F2544` 一族的 slot table，正是 `reports/lumix-fresh-2026-12-11.md:98-100`
  说"别用"的那条官方风格路线的表）；
- 其余字段（`+0x10..+0x2a`、色温/风格/锐度…）从 source 拷。

`0x041C7E80`（record → image section，A 级逐指令）：

```
r5 = record; r8 = [record] = image; sec = image+0x14E4
sec[0] = (byte[record+4] != 0) ? 1 : 0  ; unit：kind 归一化成 0/1，不是 kind 原值
sec[4] = 0                              ; flags 先清 0
sec[8] = 0                              ; mode 先清 0
switch (record[0x2a] / record[0x10] / record[0x14] / record[0x12]) {
    ... 写 sec[8] = 0x23 / 0x25 / 0x26 / 0x27 / 3 / 5 / 6 / 8 ...  ; 固件样式码
}
if (record[0x18C] != 0) {               ; 只有 Photo Style 0x0C + slot 表命中
    sec[8] = 7;
    copy 8 组（125/100/100/80/100/80/80/64）节点 -> sec+0x0C;  // 用 0x0403E828/0x03FC5D62
}
sec+6 (u16) = 0x0403F580(sec[8]);       ; 样式表 +0xa 的 u16
sec+4 (u8)  = 0x0403F59E(sec[8]);       ; 样式表 +8 的 flags
```

- 样式表是 `0x04693244`（12 B/项：`id`、指针、`flags@+8`、`value@+0xa`）。**mode 7 的 flags 是
  `0x05`**（chroma-only！），mode `0x1B/0x1C/0x23/0x25/0x26/0x27` 是 `0x07`，mode 0 是 0。
  ⇒ 固件自己的"自定义 LUT"默认**只出色度**，这正是 0x05/0x07 那个坑的固件侧来源；谁要完整 look
  就必须在 builder 之后把 flags 覆盖成 `0x07`。
- `record[4] = kind` 被归一化成 `sec[0] = (kind != 0)`：kind 0 → unit 0，kind≠0 → unit 1。
  所以 kind 1/2/3（共用 164 槽池）都进 unit 1 的 bank；kind 4..7 跳到别的模块，kind 8 是单张固定图。
  我们的守卫应按 **`sec[0] == 1`**，而不是按 kind 数值。
- 自定义节点只有在 **Photo Style 0x0C 且 slot 表命中** 时才由固件填；正常拍照 `record[0x18C]=0`，
  所以固件只会把 section 写成"样式码 + 样式 flags"（mode 7 时是 0x05，其余多是 0x07）。
- **节点区不会被 builder 清空**（只有自定义分支会写）；所以上一次显示侧写进去的 729 节点可能还留在
  section 里，但 mode/flags 已被改成固件值——"表还在、控制字被改掉"正是这类 bug 的典型形态。

`0x041D10BC`（紧随 builder，A 级）：

```
image = [record]; image+0x14D0 = (byte[record+4] ? 1 : 0)
flags = byte[image+0x14E8]        ; 就是 sec+4
strength = (flags == 7) ? 0x83 : 0x80
image+0x14D4 = strength ...
```

**这条是最有价值的旁证**：拍照 develop **自己会读 `sec+4` 并区分 flags==7**（自定义 LUT 走 0x83
强度，否则 0x80）。说明这条链**预期** section 里可能已经有自定义 LUT，并且它相信 section 的内容；
但它**自己不调用 apply**，也不备份/恢复 section。

对 `0x041D09C0..0x041D0CCE` 全段扫描 apply/committer/`0x04230A02`：**0 命中**（本轮脚本）。
apply 的 `0x04046828` staging 表是 `0x05EEE9FC`（与 FuchaZ 报告的链尾 `0x85EEE9FC` 同一对象），
拍照链没有碰它。

### 3.4 两个 LUT bank 是真实存在的

- `0x0403E990` → `0x04040D00` → `0x040466C4`：按 `[sec+0]`（unit）**二选一寄存器组**：
  unit==0 写 `0x7C028000`（合成字）与 `0x7C028004`（控制字），基址字面量 `0x7C028080`；
  unit!=0 写 `0x7C028E00`（合成字）与 `0x7C028E02`（控制字），基址字面量 `0x7C028E80`。
  ⇒ 两组真实存在的硬件 bank。
- committer 的"该 unit 已编程的 mode"存在 **`0x05ECE76C + unit*4`**（`0x05E…` 是 MMIO 区，
  与规范的 UI mode 寄存器 `0x05EC0B4C` 同段）；签名影子在 RAM `0x06359738 + unit*8`。
- 所以 unit 不是纯软件标签，它决定"哪组硬件寄存器被写、哪个影子被比较"。

### 3.5 为什么现在"只有预览"——候选机制与判定

| 机制 | 内容 | 证据 | 状态 |
|---|---|---|---|
| **H1** | 拍照 develop 的 `0x041C7E80` 在最后一次显示 apply 之后把 section 重建（mode=样式码、flags=样式表值，mode 7 是 0x05），JPEG 读到的是固件样式 | builder 逐指令（A）+ 两链直接调用图不相交（A） | **最可能**；时序需真机 |
| **H2** | 两个 bank：显示侧推 unit 0，拍照 unit 1 无人推 | 两组寄存器 mux（A）+ unit 由 record kind 归一化而来（A） | 未证；取决于拍照 slot 是否进过 AVIO apply |
| **H3** | 签名不变 → committer 跳过上传 | 比较/跳过分支（A） | 机制成立；我们 navv20 已按表换 serial，风险低 |
| **H4** | JPEG 编码器不消费 3D LUT bank（LUT 只在显示通路） | 无我们的一手证据；FuchaZ 2B2（B）与 novax9 0.1.3（C）反对 | 未证但必须排除；若成立则本方案作废 |

**H1 与 H4 是二选一的关键**，一次真机 dump 就能分开（§5.5）。

另外，`0x041D10BC` 读 `sec+4 == 7` 并给 0x83 强度，说明**拍照链期待 section 已经是自定义状态**。
如果我们在它之前把 section 改成 flags=7/mode=7/729 节点，它会按 0x83 走；若编码器从
section 或 `+0x205C` 描述符取表，这就足够；若编码器只认硬件 bank，则还需要 apply 推一次。
两种模型我们的 relay 都覆盖（见 §5）。

---

## 4. 规范里对不上的细节（逐条展开）

### 4.1 "single funnel bakes into the JPEG / no separate encode path"（✘，核心）

规范说"没有独立编码通路"，我们的镜像是**有**一条独立的拍照 develop 链（§3.3），它：
1. 用 `get_image(kind, slot)` 选自己的 image；
2. 在 `0x041C7E80` 里**重建** section（不是复用显示侧写好的）；
3. 不调用 apply/committer。

即使显示侧的 apply 确实把同一张 image 的表推上了硬件 bank，拍照链在它之后重建 section 也会
改变下游读到的 section/描述符。**"一个漏斗"在静态上只对"两个 caller 汇到 `0x0403E990`"成立；
对"一张 JPEG 因此被染色"不成立。** 这正好解释了"显示有、照片没有"这一类报告。

### 4.2 `0x0403f31e` = "live view + still capture"（≈）

我们只能证它是 AVIO 输出任务（`0x22/0x23` 两个通道）→ `0x0403D77A` → … → apply。
拍照编码链没有静态边进来。规范把"显示"和"拍照编码"合并成一条，是它的**推断**，不是我们的观察。

### 4.3 `unit (0 = live view, 1 = stills)`（≈）

我们的镜像：`0x041C7E80` 把 `record[4]`（kind）**归一化**成 `sec[0] = (kind != 0)`；
`get_image` 的 kind 0..8 里 0 是 8 槽池、1/2/3 是 164 槽池、8 是单张。`kind` 与"取景/拍照"的
对应关系**没有代码级证据**；"unit 只有 0/1 有意义"是 committer 的行为，"0=取景、1=拍照"是
规范的归纳。写代码时**不要**把 `unit=1` 当"拍照"用，应按 `sec[0]` 与 `get_image` 的实际解析
（以及 §5.1 探针实测）为准。

### 4.4 `sec+0x04` u32 flags 与 `sec+0x06` u16 value 重叠（表内矛盾）

apply 的真实读法：`ldrb [sec+4]`（flags，只读 bit0/1/3）+ `ldrh [sec+6]`（value）。
把 flags 当 u32 写（`*(u32*)(sec+4)=7`）会同时写 `+5/+6/+7`，其中 `+6` 是 value。
我们的 C/汇编都是按字节写（`lut3d_lite.c:81-88`、`lut_relay.S:126-134`），所以没问题；
但规范这张表如果被第三方照抄成 u32 写，会把 value 写成 0（恰好也是 0，才没出事）。

### 4.5 原指令字的写法（备注，不算冲突）

规范写 `0xfb37f7ff`，镜像里的字节序列是 `fb 37 f7 ff`（小端 32 位字 `0xFFF737FB`）。
两种写法指同一串字节；安装门禁按字节比较即可（我们本来就是这么做的）。

---

## 5. 最小改动方案

### 5.1 第 0 步：只读探针（零写，先做）

`navv20` 的 `LUTPROBE=1 + LUTHOOK=0` 已能记录 apply 的 LR（`lutlr=0x0403F322,0x0403E07A`）。
本轮建议**只加日志、不装钩子写路径**，把下面这些记下来（都走现有 `LUTPROBE` 通道，卡上开关）：

| 字段 | 内容 | 用途 |
|---|---|---|
| `lutsec=` | 去重后的 sec 指针（最多 8 个） | 判断拍照 image 的 sec 是否进过 apply |
| `lutu=` | 每个 sec 的 `[sec+0]`（unit） | 判断是 0 还是 1 |
| `lutmod=` | 每个 sec 的 `[sec+8]`（mode）与 `[sec+4]`（flags） | 判断拍照时 section 是"样式码"还是 7（注意 mode 7 的固件 flags 是 0x05） |
| `lutcap=` | 按下快门/写卡动作时的快照（可由日志时间戳或一个按键标记触发） | 对齐"拍照窗口"与 apply |
| `lutsh0/1=` | `0x06359738/0x06359740` 的 8 B 影子 | 判断 unit 0/1 上一次被接受的是哪个签名 |
| `lutjm0/1=` | `0x05ECE76C/0x05ECE770` 的已编程 mode | 判断 bank 是否已经是 7 |

判据：
- 如果拍照 image 的 `sec`（unit=1, mode=7）出现在 apply 列表里 → 漏斗覆盖拍照，问题在**时序/签名**，
  不需要 §5.2 的注入；
- 如果只出现 unit 0（或根本没出现拍照 slot）→ 走 §5.2；
- 如果 apply 里出现了 unit=1、签名也变了，但 JPEG 仍然是原样 → **H4 成立**（编码器不读 bank/section），
  本节方案作废，只能改走像素后处理/官方 Photo Style。

### 5.2 改动：在 `0x041D0CC4` 注入"写 section + 推一次"

**站点**：`0x041D0CC4` 原指令 `bl 0x041D10BC`（字节 `00 f0 fa f9`），前一条 `0x041D0CC2 mov r0,r4`
（r4 = record），后一条 `0x041D0CC8 mov r0,r4`（准备尾跳）。这是**唯一**一处"builder 刚写完 section、
还没进 develop 尾"的接缝。

**relay 逻辑**（C 可写；这是普通任务上下文，不是零栈的 apply 钩子）：

```
r0 = record
image = *(u32*)record          ; record+0
sec = image + 0x14E4
if (g_lut3d_on && g_lut3d_ready && !g_lut3d_probe_only && sec[0] == 1 && sec_ok(sec)) {
    copy 2916 B nodes (our packer)      -> sec+0x0C
    sec[4]=0x07; sec[5]=0; u16(sec+6)=0; sec[7]=0
    u32(sec+8)=7
    sig_write(sec, serial)               ; byte3='L' / 0x5800|hi / 0x4C33
    dcache_clean(sec, 0xB78)             ; DCCMVAC + DSB（沿用 navv20 的序列）
    apply(sec)                           ; bl 0x0403E990 —— 固件自己的漏斗
}
r0 = record
0x041D10BC(record)                       ; 执行被替换的指令
return
```

- **守卫用 `sec[0] == 1`，不是 `kind` 数值**：builder 已经把 kind 归一化成 0/1；`sec[0] == 0`
  表示 kind 0（8 槽 live 池），必须跳过，避免污染取景 bank。kind 4..7/8 也都会进 unit 1，
  若担心固定图（kind 8）被染色，可再加 `byte[record+4] != 8` 或 UI mode 闸门。
- `serial` 用 `g_lut3d_serial[g_lut3d_sel]`（我们已有"一张表一个 serial"）；换 look 必须换 serial。
- 站点只 1 处；relay 的入口/退出要保留 r4-r11、SP、LR（正常 AAPCS 函数即可，因为这里是任务上下文，
  不像 apply 钩子那样零栈）。
- 失败安全：站点原字不匹配 → 不装（沿用 navv20 的 fail-closed）；relay 里任何 `sec_ok` 失败 → 只
  执行原 `0x041D10BC`，不写、不推。

**为什么选这里，而不是别处**：
- 不钩 `0x041C7E80`（规范列为 HOT，且它每次 develop 都重建 section，钩入口会改变重建语义）；
- 不钩 apply 的第二个站点（`0x0403F7B6` 是回放固定图，规范明确不要染色）；
- 不钩 `0x04230A02`（ISP-commit，热）；
- `0x04051C86`（`bl 0x041D09C0`）太早：builder 随后会把 section 重写，等于白写。

### 5.3 时机

- **在拍照 develop 里**（每次按下快门后的 `0x041D09C0`），不在"参数更新回调"里。
- 不在取景帧里反复写（虽然签名会跳过上传，但没必要把写放大到每帧）。
- 如果后续发现同一 image 在回放时也走 `0x041D09C0`，再加 **UI mode 闸门**：读
  `*(volatile u16*)0x05EC0B4C`，`0x3001`（回放）时跳过。镜像里同族代码 `0x041B2ED0`
  确实拿 `0x3001` 比较，且 `0x05EC0B4C` 字面量就在 `0x041B2F30`（A 级）；但"回放时一定等于
  0x3001"是规范的说法（C），第一次真机应把读数一起记下来。

### 5.4 风险

| 风险 | 说明 | 缓解 |
|---|---|---|
| **RAW** | 3D LUT 在 ISP 的 YUV/显示链路里，RAW 是传感器数据，理论上不受影响；但若编码器把 section 描述符也用于 RAW 旁路，可能污染 | RAW+JPEG 模式 A/B：相机内 RAW 用 dcraw 解码，比 LUT-on/off 的 RGB 直方图；预期无差异 |
| **预览** | 我们写的是拍照 slot（164 槽池），不是 8 槽 live 池；理论上不污染取景 | 取景 A/B；`lutu=` 日志确认没有 unit 0 的新写入 |
| **回放二次上色** | 若回放也用同一个 image/section，已烘进 JPEG 的 look 会被再套一次 | 路径 B 已恢复 0/0/0（navv20 的 `apfix`）；必要时加 `0x05EC0B4C==0x3001` 闸门 |
| **并发/重入** | relay 可能在图像任务里调 apply，而 AVIO 任务同时在 apply；committer 会写全局 staging `0x05EEE9FC` 和签名影子 | relay 里加一个单字节自旋锁（只在本核 IRQ 关断范围内），或只在 `lutf` 计数空闲时推；第一次真机先"只写 section、不 apply"跑一遍（模型 H1），再"写+apply"跑一遍（H2），分开验 |
| **签名/时序** | 换 look 不换 serial → committer 跳过；DMB/DSB 不完整 → 切换后第一张花 | 已有 serial；沿用 navv20 的 DCCMVAC + DSB；必要时按 FuchaZ 的 `dsb sy` 前栅栏再补 |
| **失败恢复** | 站点被别的补丁占用、字节不符 | fail-closed + 释放时只恢复"仍是我们的"那个字（navv20 已有） |

### 5.5 如果证据不足——需要一次什么样的真机 dump

**一次飞行，三张卡/三个变量，全部只读：**

1. **探针卡**（`LUTHOOK=0 LUTPROBE=1` + 纯亮度反相 LUT：`Y'=63−Y`，Cb/Cr 恒等，flags=7、mode=7、
   serial=1）。取景 → 空拍 3 张 → 换普通 LUT（serial=2）→ 再 3 张 → 关机。
   日志要含 §5.1 的 `lutsec/lutu/lutmod/lutsh0/lutsh1/lutjm0/lutjm1` 与快门窗口标记。
2. **写 section 卡**（在 §5.2 站点写 section，**不**调 apply）。同上流程。
3. **写 + apply 卡**（§5.2 完整 relay）。同上流程。
   每张卡的 JPEG 都拷到电脑，**按文件名/EXIF 对齐**（不要重蹈 FuchaZ `PANA4258/4260` 看错文件的覆辙，
   `reports/fuchaz-latest-2026-12-09.md:125`）。

**判据（一次就能分开 H1/H2/H4）**：

| 观测 | 结论 | 下一步 |
|---|---|---|
| 探针卡：拍照窗口内出现 `unit=1, mode=7` 的 sec，且 `lutjm1` 从非 7 变 7 | 漏斗已覆盖拍照 | 查签名/serial；不需要改站点 |
| 探针卡：拍照窗口只有 `unit=0`，或拍照 sec 从未出现 | H1/H2 成立 | 上 §5.2 的写 section 卡 |
| 写 section 卡：JPEG 出现反相（电脑上看），预览不变 | 编码器读 section（H1 修好） | 再评是否需要 apply；回放闸门 |
| 写 section 卡：JPEG 不变；写+apply 卡：JPEG 变 | 编码器读 HW bank（H2） | 保留 apply；处理并发/回放 |
| 两卡都不变，且探针卡确认 unit=1 的签名/模式都变过 | **H4**（LUT 只在显示通路） | 本节方案作废；改走像素后处理或官方 Photo Style 0x0C 路线 |

**还需要 dump 的原始数据**（放到卡上，不要只发结论）：
- 每个出现过的 `sec` 的 `0..0xB78` 全 0xB78 字节（尤其 `+4/+6/+8/+0xB70`）；
- `0x06359738` 起 16 B（unit 0/1 签名影子）；
- `0x05ECE76C` 起 8 B（unit 0/1 已编程 mode）——若读 MMIO 有顾虑，可只读 RAM 影子；
- 拍照 develop 时 `0x041D10BC` 看到的 `image+0x14D0/0x14D4/0x14E8` 三个值；
- 同一场景 LUT-on/off 的 JPEG 各一张（RAW+JPEG 模式各一组）。

---

## 6. 哪些是我们已验证的、哪些是照他们的、哪些是未证

### 6.1 已验证（A 级，本轮/本仓库复算）

- 身份：`DC-GX9` @ `0x03F1C020`、`0x0151` @ `0x03F60002`。
- apply 只有 2 个直接调用点：`0x0403F31E bl`、`0x0403F7B6 b.w`；LR 分别 `0x0403F322` / `0x0403E07A`。
- `sec = image + 0x14E4`；`sec+0` unit、`+4` flags(bit0/1/3)、`+6` u16、`+8` mode、`+0xC` 729×4 B、
  `+0xB70` 8 B 签名——逐字段与我们的实现一致。
- 签名比较器 `0x0423C628`：比 byte0/1/2 与 `+4/+6` 两个 u16，**忽略 byte3**，对 `0x06359738[unit]`；
  不同返回 1；不同才 `memcpy` 到影子并触发上传。
- `0x05` vs `0x07` 只差 bit1；`0x040466C4` 的 `control = b0|b1<<1|b0<<2|b3<<3`。
- `0x0403E990 → 0x0403E87E → 0x04040D18 → 0x04046828`，`0x04046828` 唯一调用者是 `0x04040D1E`，
  staging 表 `0x05EEE9FC`，8 组 729 节点。
- **拍照链**：`0x04051C7E → 0x040513BC → 0x041D09C0 →（`0x041D0CBE`）→ `0x041C7E80`；
  `0x041C7E80` 把 kind 归一化成 `unit=(kind!=0)`、flags=样式表值（**mode 7 是 0x05**）、mode=样式码；
  只有 Photo Style `0x0C` 才有自定义节点；`0x041D10BC` 按 `flags==7` 给 0x83 强度。
- **调用图不相交**：拍照链在 `0x041D09C0..0x041D0CCE` 内 0 次调用 apply/committer/`0x04230A02`。
- `get_image` 三个池：`0x0738D028`(8 槽)、`0x0739D888`(164 槽，AVIO 通道 ≥9 也用它)、`0x074F0438`(单张)。
- 我们**已经实现** `+0xB70` 签名：`port/gx9/navv20/lut3d_lite.c:52-63`（以及 `lut_relay.S:126-134`），
  不是照规范补的。

### 6.2 照他们的（C 级自述，我们未独立验证）

- novax9 v0.1.3 "saved photos now carry the selected film"——**只是 release note**；
  0.1.1 有"自称修好 AF、实际关掉 LUT"的前科（`reports/sweep-2026-12-12.md:116`）。
- "0x0403F31E 是 live view + still capture"、"unit 0=live/1=stills"——我们只能证一半（§4.2/§4.3）。
- "0x04230A02 ~1236 次/s"、"0x041C7E80 每帧"——频率是他们的硬件测量。
- "常数签名把照片冻结在本次会话第一卷"——机制我们同意，现象未验。
- "0x85EEE9FC 是最终 HW MMIO"——链到 `0x04046828` 是 A，`0x05EEE9FC → 0x85EEE9FC` 的映射
  来自 FuchaZ 报告（B），不是我们的复算。

### 6.3 未证（必须真机）

- 拍照的那张 image/slot 是否曾经被 AVIO apply 覆盖过（§5.1 的探针就能答）。
- JPEG 编码器到底读"硬件 bank"还是"section/`0x205C` 描述符"（H1 vs H2 vs H4）。
- RAW 是否受影响；回放是否二次上色；并发 apply 是否安全。
- 我们自己的 `LUTHOOK` 在真机上到底给不给取景上色——**它从来没上过机**
  （`CURRENT.md:83-84`、`reports/hw-verified-2026-12-11.md:68`）。

---

## 7. 复算索引（本轮脚本与可重放地址）

| 结论 | 地址/文件 | 复算方式 |
|---|---|---|
| apply 2 个 caller | `0x0403F31E` / `0x0403F7B6` | `python kit/callsites.py 0x0403E990` + `python out/lut-audit/scan_bw.py 0x0403E990` |
| apply 字段/位 | `0x0403E990`..`0x0403E9D8` | `python out/lut-capture/gx9dis.py r 0x8403E990 0x70` |
| committer/签名 | `0x0403E87E`..`0x0403E98C` | `... r 0x8403E87E 0x50` |
| 比较器 | `0x0423C628`..`0x0423C660` | `... r 0x8423C628 0x40` |
| 硬件控制/上传 | `0x04040D00/0x04040D18/0x04046828` | `... r 0x84040D00 0x40` / `... r 0x84046828 0x30` |
| AVIO → apply | `0x03F6FA42` / `0x03F6FB14` → `0x0403D77A` → `0x0403D2A6` → `0x0403E042` → `0x0403EE68` | `kit/callsites.py` 逐级 |
| 固定 image 路径 | `0x0403F71E`；image `0x0635B854`/`0x06359748` | `... r 0x8403F71E 0x50` + 字面量 |
| image 解析池 | `0x0405056C`；`0x0738D028`/`0x0739D888`/`0x074F0438` | `... r 0x8405056C 0x40` + 字面量 `0x04050628/0x04050630/0x0405062C` |
| 拍照 record | `0x040513BC`（+0x18C 只在 style 0x0C） | `... r 0x840513BC 0x100` + `... r 0x84051A42 0x30` |
| 拍照 section builder | `0x041C7E80`（unit=(kind!=0)、flags=样式表值、mode=样式、style 0x0C→7） | `... r 0x841C7E80 0xF0` |
| 强度/回读 | `0x041D10BC`（读 `image+0x14E8`==7 → 0x83） | `... r 0x841D10BC 0x40` |
| 拍照 develop | `0x041D09C0`；build at `0x041D0CBE`，`bl 0x041D10BC` at `0x041D0CC4` | `... r 0x841D09C0 0x60` + 全段扫描 |
| 两 AVIO 状态/寄存器 | `0x063575C4` / `0x06357BB4`；`0x05ECE762` | 字面量 `0x03F6FAB8/0x03F6FB80/0x03F6FB84` |
| UI mode 读取 | `0x041B2ED0`（`cmp 0x3001`），字面量 `0x05EC0B4C` @ `0x041B2F30` | `... r 0x841B2E90 0x30` |
| 我们已有实现 | `port/gx9/navv20/lut3d_lite.c:52-63,73-90`；`lut_hook.h:59-62`；`lut_relay.S:126-134` | 读文件 |

---

## 8. 一句话给决策

**规范把"接口"写对了（12/16 逐字节成立，含我们已实现的 `+0xB70` 签名），但把"这个接口会自动
把 look 烘进 JPEG"写成了结论；我们的镜像里拍照是另一条 develop 链，在 `0x041C7E80` 里重建 section
且从不调用 apply。** 最小改动是在 `0x041D0CC4` 这个"builder 之后、`0x041D10BC` 之前"的接缝上
补一次"写 section + 用固件自己的 apply 推一次"（`sec[0]==1` 守卫、换表换 serial、失败只走原指令）；
但**先跑一次只读探针**，用 `sec/unit/mode/签名影子 + 电脑看 JPEG` 把 H1/H2/H4 分开——
如果探针显示拍照的 unit=1 section 从来没进过 apply，这个改动就是必须的；如果已经进了而 JPEG 仍不带，
那说明编码器根本不吃这个 bank，方案要作废、改走像素后处理或官方 Photo Style 路线。

---

## 勘误（2026-12-12 · 真机否证）

**本文的核心推断"拍照链不读我们写的显示 section，所以 JPEG 是出厂画面"—— 已被真机否证。**

真机证据（`reports/navv28-2026-12-12.md` + 用户照片）：
- 插 `GX9卡-LUT直通`（`AWAY=1 LUTHOOK=1 LUTSTR=4` + 反相表）→ 取景整幅反相；
- **拍出来的 JPEG 也反相**：把 JPEG 再反相一次得到完全自然的室内照片
  （`out/lut-jpeg-test/photos/lut_on_1.png` 与 `..._inverted.png`）；
- 卡上日志 `verdict=HOOKED away=1 awaystate=pass awaylut=1 lutcard=1 lutstr=4 lutf=1 apbl=1`。

⇒ 静态调用图（BL 闭包里没有 bank 写点）**不足以否定运行时通路**：
`lutf=1 / apbl=1` 说明整个飞行里 apply 只跑了一次，而照片仍然带上了 look —— 
最可能的情况是**拍照链在某个时点消费了同一份 section**（或 apply 那一次的写入对拍照链同样有效）。
**具体是哪个消费者、与 `0x041C7E80` 的先后顺序，仍未查清。**

**教训**：本轮我用"BL 闭包无写点"下了强结论，被真机推翻。以后静态分析只能给"候选"，不能给"不可能"。
