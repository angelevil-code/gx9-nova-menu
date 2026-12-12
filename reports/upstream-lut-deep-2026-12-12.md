# 上游 NOVA 的 LUT / look 流水线深读：一台「没有实时 LUT」的机身是怎么做出实时 LUT 的

> 2026-12-12 · agent `upstream-lut-deep` · **纯本地源码分析，未联网、未改 `repo/`、未改台账、未改卡包**
>
> 只读输入：`repo/developer/src/{lut3d,lutc,looks,filmdb,pstyle,feat,cube,menu,pages,disp,hud,native,monograin,grain,fw,looks,fwid}.{c,h}`、
> `repo/developer/src/{lutgroups,vlogluts}.h`、`repo/developer/src/tramp.S`、
> `repo/developer/docs/{ENGINEERING-NOTES,DESIGN}.md`、`repo/developer/emu.py`、`repo/developer/gen/mkluts.py`、
> `repo/developer/tools/port13/addrmap_v12_v13.tsv`。
> 对照我方现状时只**读**了 `port/gx9/navv26/**`、`port/gx9/navv28/**`、`reports/lut-{capture,jpeg-test}-2026-12-12.md`、
> `reports/upstream-port-2026-12-11.md`、`CURRENT.md`（引用处均标出，未做任何修改）。

## 证据分级

| 级 | 含义 |
|---|---|
| **A** | `repo/` 源码里能直接读到，或上游自己的 `emu.py` 断言里能读到 |
| **B** | 上游 `repo/developer/docs/ENGINEERING-NOTES.md` 记录的**真机**结论（源码里看不到硬件现象） |
| **C** | 只有注释/转述，`repo/` 内没有可复算证据 |
| **未定** | 没有证据，下文明确写"未定" |

> ⚠️ 重要局限：源码注释反复引用 `map/lut3d-and-sections.md`、`map/photo-style-apply.md`、`map/grain-stage.md`、
> `map/display-ownership.md` 等文件，**这些 `map/*.md` 并不在 `repo/` 里**。凡是只能靠它们证实的内容，
> 本文一律降级为 C 或"未定"，不替上游补故事。

---

## 0. 一页纸

| 问题 | 上游的答案 | 关键位置 |
|---|---|---|
| **LUT 写在哪** | **不是显示链的 section，而是"每份图像作业的寄存器镜像"（0x210C 字节/份）里 `image+0x14E4` 的 3D LUT 段**。镜像由固件 `0xF7024(type,index)` 现造，上游把 `0xE6842` 那条 `bl 0xF7024` 改成自己的 trampoline，在**固件造完、写硬件之前**改这一段 | `tramp.S:19-32`、`fw.c:274-285`、`lut3d.h:15-47`、`lut3d.c:4-16` |
| **取景怎么看到 look** | 不靠 UI：LUT 在"推硬件之前"就进了镜像，**任何走这条链的画面自然带 look**。UI 只占 OSD 层（只冻结 UI 面，视频面不受它管），再加一个 80px 的 `Peek` 条 + 24 色块/灰阶**按真表算出来的**图表预览 | `disp.h:16-25`、`menu.c:1264-1285`、`menu.c:594-634`、`feat.c:850-855` |
| **照片怎么带 look** | **同一个 section**：拍照也是 `0xF7024` 造镜像，只是 `type≠0`、段里 `+0x00 unit=1`（取景是 unit 0）。上游 hook 不区分 type，所以两条都写。曲线那半走的是固件自己的 Photo Style 行（A..D 四个记录全装） | `lut3d.c:6-7`、`monograin.c:52`、`feat.c:595-604`、`feat.c:143-156`、`ENGINEERING-NOTES.md:319`(B) |
| **胶片风格怎么实现** | **两者都有**：42 字节 tone 曲线记录 + 144 字节色彩 family，**再加**一张 9×9×9 3D LUT（`a:\NOVALUTS.BIN` 的记录号）。"胶片"= 中性基底 + 3D LUT；`filmdb.c` 只是货架标签/包装数据，**不是** look 数据 | `looks.h:5-18`、`feat.c:697-702`、`filmdb.h:3-17` |
| **Photo Style 怎么切** | **不写"样式"字段**。它把 look 装进**所有 7 个风格 × 所有 ISO 变体行**的 A/B/C/D 记录里（所以选哪个风格都出同一个 look），再置"重算请求字"让固件自己重算；切 Cinelike 才走固件自己的 setter | `feat.c:106,143-156`、`pstyle.c:9-14`、`pstyle.c:50-55`、`native.c:142,209` |
| **GX80/GX9 差异与降级** | **完全没有 GX9 支持**。它做三件事：开机验 4 个字判固件版本（不匹配就"inert"）、每个补丁点先验原字节（不符就拒绝）、运行时再验 hook 是否装上（没装上就关功能并报错）。**没有**"机身不支持 X 就退化"的能力探测 | `fwid.h:19-32`、`fw.c:278`、`feat.c:929` |

---

## 1. 上游 LUT 流水线全景图

### 1.1 一张图

```
① 用户选                                     menu.c:445-455  lut_set()        （Live LUT 浏览页）
                                             pages.c:74      pick_lut()       （设置页的 Look/Live LUT）
   │
   ▼
② 规则层  feat_lut_select()  feat.c:857      V-Log 基底的 LUT 会把 film 顶掉；关掉 LUT 再把 film 放回
   │                                         （look_stash/stash_on  feat.c:753,862-863）
   ▼
③ 落"静态 look"（曲线 + 颜色）feat_apply_look()  feat.c:133
   ├─ 曲线 → 装进固件 Photo Style 描述符表：7 个风格 × 每行 A|B|C|D 四个 42B 记录
   │        feat.c:143-156 → pstyle_install_curve() pstyle.c:234
   ├─ 颜色 → 9 条 family 记录（每条 0x13E 字节）family_edit_all(5) feat.c:158 / fam_from_look 108
   └─ 置重算请求字 1 → 0x0206FC5C            pstyle_refresh() pstyle.c:9-14
   │
   ▼
④ 组引擎计划  feat_apply_engine()  feat.c:901
   ├─ 取表      feat_lut_table()    feat.c:672   pack 记录 / 内置 V-Log / LUTnn.GX3 / LUTS\*.cube
   ├─ 上基底    feat_lut_hw_table() feat.c:816   V-Log: T(node)=cube(lift(node))  cube.c:138 (CUBE_VLOG_LIFT)
   │                                            或 resample_lift() feat.c:803
   ├─ 不透明度  lut_blend()         feat.c:839   s=0 → 基底（恒等 / plain lift），s=100 → 原表
   ├─ 胶片合成  lut9_strength() + lut9_compose()  feat.c:924-925 →  T = LiveLUT(film(x))
   ├─ 打包       lut3d_pack()        lut3d.c:25   729 节点 → 8 个子格（125/100/100/80/100/80/80/64）× {u16 a, u16 bc}
   └─ 发布计划   plans[2] + cur_plan（单字发布）  feat.c:556-557,917-928
   │
   ▼
⑤ 装 hook   p_ip_hook(1)  fw.c:274-285
   验 `0xE6842: bl 0xF7024`（原字节 10 F0 EF FB）→ 改成 `bl ip_tramp` → 全核 I-cache 失效
   （没有这个 site 就返回 0，feat.c:929 把引擎关掉并报 "Image-engine hook site not as expected"）
   │
   ▼
⑥ 固件每份作业造镜像   0xF7024(type, index) → 0x03268710 + index*0x210C   [emu.py:902]
   type 0 = 取景/视频（段里 unit=0），type≠0 = 拍照（unit=1）
   │
   ▼
⑦ trampoline  ip_tramp  tramp.S:19-32 → ip_edit() fw.c:273 → feat_ip_edit() feat.c:595
   写 image+0x14E4：
     +0x00 unit   ← **永不写**（固件按 type 填）
     +0x04 flags  ← 0x07（0x05 时相机只应用色度部分，真机结论）
     +0x06 u16    ← 0
     +0x08 u32    ← 7（custom）
     +0x0C..+0xB70 ← 729 个节点（u16 a, u16 bc）
     +0xB70..     ← 8 字节签名（固件比 byte0..2 + u16@4 + u16@6，忽略 byte3）
   另外还可写：tone（0x5C/0x68 段）、chroma 增益（0x800 段）、WB 增益（0x10/0x2E/0x44）、纹理
   │
   ▼
⑧ 固件把镜像写进 ISP     writer 0xE6194/0xE6082 [C]；签名变或 mode 变才重传 729 节点（比较器 0x2FF504）[C]
   │
   ▼
⑨ 屏幕（unit 0）/ JPEG（unit 1）都带 look          真机结论：ENGINEERING-NOTES.md:319 (B)
```

### 1.2 为什么这条链能"用一个点服务两条通路"

* 寄存器镜像是**参数块**，不是"显示用的 buffer"：同一份结构，`type` 决定段里的 `unit`（0=取景/视频，1=拍照），
  但 `+0x14E4` 以下的布局**完全相同**（`lut3d.c:6-7` 与 `monograin.c:52` 的注释独立确认了这一点：
  "same offsets for live (unit A) and stills (unit B)"）。
* 因为写入点在**生产者**（造镜像的 `0xF7024`）而不是**消费者**（某个 `apply`），任何消费者只要吃这份镜像就都吃到 LUT。
* 上游还特意让段里的 `unit` 字段由固件自己填（`lut3d.c:6-8` "Written by the builder - never touch"；
  `lut3d.c` 全文没有任何 `sec[0]` 写入）——所以"取景/拍照各用哪个 unit"不需要它操心。

### 1.3 两条 look 路径，别混

| 路径 | 内容 | 生效方式 | 位置 |
|---|---|---|---|
| **静态 look（常驻）** | 42B 曲线 + 144B family 颜色 | 写固件的 **RAM 表**（描述符行 + family 记录），由固件自己每次造镜像时读 | `feat.c:133-168`、`pstyle.c` 全文 |
| **3D LUT（常驻）** | 729×3 的 9³ 表 | 写**每份镜像**的 `+0x14E4` 段 | `feat.c:595-604`、`lut3d.c:59-80` |
| **"即时引擎"（Apply instantly）** | 曲线 + 饱和度 + WB + 纹理 | 同样写每份镜像（`tone_install`/`chroma_install`/`wb_scale3`/`mg_grain_edit`） | `feat.c:599-603,918-922` |

> 关键设计：**曲线默认不走 hook**。`want_tone = cfg.live && (have_look || tone_active())`（`feat.c:904`）——
> 也就是说 look 的曲线是靠"改固件自己的 Photo Style 表"生效的，只有用户显式打开"即时"才进镜像。
> 这解释了为什么上游不必每帧写 42 字节曲线，也让**照片自动带曲线**（固件自己那条链一直读这张表）。

---

## 2. 六个必答问题（逐条给源码）

### Q1. 它把 LUT 写到哪里？

**答：写到固件"每份图像作业的寄存器镜像"里 `image + 0x14E4` 的 3D LUT 段；不是我们那种"显示链 section"。**

* 镜像本体：`0xF7024` 返回，`0x210C` 字节、4 字节对齐（`lut3d.h:5`）；
  槽表 `0x03268710 + index*0x210C`，`emu.py:902` 的断言是
  `img == 0x03268710 + 3 * 0x210c`（A，上游自己的测试已经钉死）。
* 写入点：`0xE6842` 那条 `bl 0xF7024`（原字节 `10 F0 EF FB`）。
  `fw.c:276-283` 把它换成 `bl ip_tramp`；`tramp.S:19-32` 先跑固件自己的 `0xF7024`（`ldr r12, ip_fn` →
  `0xF7025`），拿到 `r0` 后 `bl ip_edit(image, type)`，再把原 `r0` 返回。
  即：**先让固件造好镜像，再原地改，再让固件拿去写硬件**。
* 段内布局（`lut3d.c:4-16`，A）：

| 偏移 | 类型 | 内容 |
|---|---|---|
| +0x000 | u32 | unit（0 = 取景/视频，1 = 拍照）—— 固件填，**永不写** |
| +0x004 | u8 | flags：b0 enable（→ ctrl b0/b2）、b1（→ ctrl b1）、b3（→ ctrl b3）；ROM mode 7 与恒等模式是 0x05，mode 0 是 0x00；`+0x005` 永不写 |
| +0x006 | u16 | unit 寄存器 +0x04 的值（所有 ROM 模式为 0） |
| +0x008 | u32 | mode：0 关，1..0x4D = ROM 表，**7 = 自定义（节点取自本段）** |
| +0x00C | — | 729 节点 × {u16 a, u16 bc}，8 个子格起于 +0x00C/+0x200/+0x390/+0x520/+0x660/+0x7F0/+0x930/+0xA70，计数 125/100/100/80/100/80/80/64 |
| +0xB70 | u8[8] | 签名（比较字节 0,1,2、u16@4、u16@6；**byte3 被 0x2FF504 忽略**） |
| +0xB78.. | — | 属于另一个 builder 0x16252A，**别碰** |

* 段大小 0xC20（`0x14E4 + 0xC20 = 0x2104`，离镜像尾 `0x210C` 还剩 8 字节）（`lut3d.h:15`，A）。
* **flags 的关键经验值**：`feat.c:918` 注释 —— "absolute output: with 0x05 the camera applies only the chroma part
  (**hardware result**)"。即 flags 的 **bit1** 决定亮度是否也走 LUT；上游最终一律 `0x07`。
  `lut3d.h:38-42` 里对 bit3 的"有符号 6-bit 增量"只是 LIKELY（C）。
* 写节点用的是整字拷贝：`lut3d_apply_packed()` 一次 `729 × u32` 拷贝（2916 B）+ 改 4 个字段 + 8 字节签名
  （`lut3d.c:59-70`，A）。

### Q2. 它怎么让"取景"看到 look？

**答：根本不用"让"——LUT 在推硬件之前就写进镜像了，所以相机自己的取景画面天然带 look。UI 占不占屏不影响这件事。**

分三层说：

1. **视频面不被 UI 冻结（A，但"全程在刷"是推断）**。NOVA 的显示所有权模型只管 **UI 那一个 OpenVG 窗口面**
   （OSD0/OSD1 双缓冲，`disp.h:5-14`）：它冻结的是 `0x964408` 的 swap 漏斗、把 plane-D 的源地址钉到 F、
   并把 A/B/C 平面关掉（`disp.h:16-20`）。**视频面不在它管理的对象里**——
   "因此视频仍在更新"是合理推断（`Peek` 模式下能看到活动画面是它的间接支持），
   但上游没有单独验证过"菜单全屏时视频面仍在刷"，故列为**推断**。
2. **菜单本身是半透明/可让位的（A）**：
   * 背板亮度 = `cfg.opacity`，`pages.c:284` 把它写进 `T.bg` 的 alpha，`ui.c:21` 又强制 ≥140/255；
   * `Peek` 模式（DISP 键、或"Try live"按钮）只留底部 **80px 一条**，注释直接写着
     "peek: one strip, **the picture stays visible**"（`menu.c:1264-1285`）；
     在 Live LUT 页的缩略条里 `◂▸` 直接换 LUT（`menu.c:568` → `lut_set()`），**边看画面边换**。
   * 平时（默认 `opacity=100` → alpha 255）背板是不透明的，所以真正"边看边选"是 Peek 模式，不是全屏菜单。
3. **不改真表也能判断（A）**：Live LUT 页右侧预览卡不是画效果图，是把 24 色块 + 11 级灰阶
   **按真表算**：RGB→BT.601 全范围 YCbCr→`lut9_apply_ycc()`（和相机同一条整数数学）→RGB
   （`menu.c:594-607`；V-Log 基底时先过 `vlog_preview` 曲线 `menu.c:629-632`）。
   表来自 `feat_lut_preview()`（`feat.c:850-855`，含当前不透明度、含基底合成）。
   胶片详情页同理（`menu.c:608-622`）。

> 补一条：菜单关掉后，相机屏幕上的常驻 HUD chip 还会显示当前 look / LUT 名（`feat.c:1047-1051`）。

### Q3. 它怎么让"拍出来的照片"带 look？

**答：同一个 section、同一条 `0xF7024` 链——因为拍照也是"造一份镜像"。曲线那半靠固件自己的 Photo Style 行（A..D 全装）。**

* `lut3d.c:6-7` 与 `monograin.c:52` 独立确认：`type != 0` 的镜像就是拍照，段内偏移**完全一样**，
  只是 `+0x000 unit` 变成 1。`monograin.h:27` 也写 "Works for live view, video (type 0 images) and
  stills (type != 0)"。
* `feat_ip_edit()` 的 LUT 分支**不看 type**（`feat.c:597-604`，`(void)type`），只有纹理/噪声分支把 type 传下去
  （`feat.c:603`）——所以"取景有、照片没有"这种事在结构上不会发生在 LUT 上。
* 上游文档给出真机结论：**"3D LUT verified on camera (live view and JPEG) with 0x07"**
  （`ENGINEERING-NOTES.md:319`，B）。这是最关键的一条外部确认：
  **它在 GX80 上真的同时改了取景和 JPEG。**
* 曲线：`feat.c:152` 用 `PS_A | PS_B | PS_C | PS_D` **四个记录全装**。
  `ENGINEERING-NOTES.md:233` 的说法是 "A + stills C/D"。四个 bank 具体谁服务取景谁服务照片，
  `repo/` 里没有完整语义 → **部分未定**（见 §5 N6）。
  但"装四个而不是只装 A"这条是可抄的具体动作。
* 拍照里**另有一条独立旁路**只给"颗粒"用：颗粒改的是**开发请求**（`0x02001938 + i*0x328` 的
  `req+0x134/+0x138`），靠两个 `ldrd` 换 BL stub 打进去（`grain.c:1-20`，`ENGINEERING-NOTES.md:398`）。
  这反证了：**LUT/色调走的是 IP 镜像，颗粒走的是开发请求，两者不是一条链**（`grain.c:7-8`
  "the tone/colour (IP image, 3D LUT, style) is untouched because that is driven by settings+0x6b, not by this flag"）。
* 边界：RAW 是否受影响，`repo/` 里**没有**针对 LUT 的说法（`ENGINEERING-NOTES.md:220` 的 "JPEG only (RAW
  untouched)" 说的是颗粒）→ **未定**。

### Q4. `looks.c` 的"胶片风格"是怎么实现的？一张 3D LUT，还是曲线+矩阵？存在哪里？

**答：三层叠加，主戏是 9³ 3D LUT。**

`struct look`（`looks.h:5-15`，A）：

| 字段 | 含义 |
|---|---|
| `rec[42]` | **42 字节 tone 曲线记录**：前 14 字节 = 28 个宽度 nibble（低半字节先），后 28 字节 = 每段增量 ×32；输出域 0..16384（Q14）（`feat.c:23-35`，A） |
| `fam` / `has_fam` | **144 字节色彩 family**：16 字节（8 个 u16 增益，落到 family+0x10）+ 128 字节扇区表（落到 family+0x40）（`feat.c:108-117`，A） |
| `family_src` | 直接指某条 ROM family（`-1` = 不用）（`feat.c:111`） |
| `lut` | **`a:\NOVALUTS.BIN` 的记录号**，`-1` = 该 look 不用 3D LUT（Lumix 风格就是这样）（`looks.h:10`，A） |
| `var[4]` / `nvar` | 同一支胶片的其它扫描（变体）对应的记录号 |
| `lutname` | 记录里的 20 字节名，运行时**按名核对**，防止换了 pack 后索引错位（`feat.c:705-718`，A） |
| `grain` | 该胶片的颗粒默认档 |
| `group` | 货架分组（`look_groups` 5 组：Cinema / Lumix-style / Film colour / Film B&W / Creative，`looks.c:105`） |

* **"胶片"= 中性基底 + 3D LUT**：`Standard` 的 tone 记录装到**每个**风格行 + Standard 色彩 family，再把该胶片的
  〖Rec.709 进〗LUT 送进 3D LUT 段（`ENGINEERING-NOTES.md:189-195`；`feat.c:697-702`）。
  Strength 0..100 = 把 LUT 往恒等表拉（`feat.c:924` `lut9_strength`）。
* **pack 文件格式**（`gen/mkluts.py:5-10`，A；读取端 `feat.c:605-619`）：
  `'NLUT' + u16 count + u16 record_size(2212)`，之后每条 2212 字节：
  `name[20] + group(u8@20) + flags(u8@21) + pad[2] + table[2187]@24`，尾 1 字节补齐。
  `LUT_REC = 2212`（`feat.c:605`），读取用 `fseek(8 + idx*2212 + 24)` 一次 2187 字节（`feat.c:692`）。
  记录总数据 `LOOKS_PACK_RECORDS = 326`（`looks.h:18`），LUT 槽上限 `MAXLUT 340`（`feat.h:67`）。
* **`filmdb.c` 不是 look 数据**：它是货架的**包装/标签元数据**
  （`name/brand/stock/desc/process/kind/iso/shelf/grain/punch/colour/warmth/painter/style/leader/ink[5][2]/top/word/num/sub`，
  `filmdb.h:3-12`，A）外加 5 张 256 项标签渲染剖面 `prof_ang/light/spec/metal/dark`（`filmdb.h:17`）。
  用名字和 `looks.c` 对齐（`filmdb.h:4` "the look's name in looks.c (checked at start-up)"）。
  **把 filmdb 当"风格数据"来找 LUT 是找不到的。**
* 卡片上的 look 文件：`a:\LOOKnn.GXL`（`'GXL1' + name[16] + rec[42] + s16 saturation%`，`feat.c:52,56-66`，A）。
* 转换链：`.cube` → 9³（`cube.c:1-11` 固定点、流式、N=2..65；`cube.h:18-24`）；
  `.GX3` = 16 字节头 + 2187 字节表（`feat.c:686-689`）；
  内置 V-Log LUT 两张直接编译进镜像（`vlogluts.h:1-9`，2187 B/张）。

### Q5. `pstyle.c` 怎么切 Photo Style？写哪个字段、怎么让固件接受？

**答：它基本"不切"。它把 look 写进所有风格共用的行，让风格选择变得无关；真要新增风格（Cinelike）才去动固件的"可选风格表 + 菜单值表"，并用固件自己的 setter。**

地址（`pstyle.h:8-16`，A）：

| 名字 | 地址 | 用途 |
|---|---|---|
| `PS_DESC_TABLE` | `0x00599E1C` | 0x2D 行 × 0x18：`{index, A, B, C, D, ev-word}`，A..D 是 42 字节记录指针 |
| `PS_FAMILY_TABLE` | `0x0059A254` | 9 条 × 0x13E 色彩 family |
| `PS_UI_STATE` | `0x01F5D0C8` | `+0x384` 界面风格值（只读，`pstyle_current`） |
| `PS_SETTINGS` | `0x020709B8` | `+0x22` 风格、`+0x29` 基底风格、`+0x17` ISO 索引（只读） |
| `PS_HOLDER` | `0x0206ED64` | `+4` 当前行、`+0x1F0` 当前 family（只读） |
| `PS_REQUEST` | `0x0206FC5C` | **每帧重算请求字**（写 1 就要求下一帧重算） |

**"怎么让固件接受"的三个手段（这才是干货）：**

1. **请求字 + 固件自己的重算路径**（`pstyle.c:4-14`，A）：`pstyle_refresh()` 用原子 OR 把 1 写进
   `0x0206FC5C`；固件的 AE/param 任务帧函数 `0xDDC08` 把它拷到 `0x0206FBAC`，调度器 `0xD82A4` 的 case 0
   （每帧）调 `0xDD222` → `0xE0BC4(settings, holder)` 重算，然后清字。**不直接改镜像，让固件自己重算。**
2. **记录指针双缓冲，骗过固件的缓存**（`pstyle.c:230-244`，A）：每行两条 44 字节缓冲 + `cflip[]` 交替，
   注释写明"固件的缓存 `0x248E5E` 在记录指针没变时跳过重算"，所以每次安装都要换一个指针。
   先写数据、`__atomic_thread_fence`、再改 4 个指针字。
3. **先验原字节再动手，且能精确还原**（`pstyle.c:234-256`）：`p_peek32(b) != row` 或 `!= rom_desc[...]` 就返回 -2；
   `rom_desc[0x2D*6]` 是从固件映像里抄出来的原始指针表（`pstyle.c:59-105`），还原就是抄回去。
   family 用 16 位写（`pstyle.c:263-266`），保证 lo/hi 增益对不撕裂。

**风格映射**（`pstyle.c:28-37`，A）：
`ROW_K0[11] = {0x01,0x02,0x03,0x01,0x29,0x04,0x05,0x01,0x1D,0x1E,0x1F}`，`FAMILY[11] = {0,1,2,0,0,3,4,0,5,6,7}`；
扩展 ISO 变体 k=1..3 落在 9..0x17 行，L.Monochrome 单独 0x29+k。fill 规则 `pstyle_row_ptrs()`（`pstyle.c:50-55`）：
B 空用 A、C 空用 A、D 空用（C→C，否则 B→B，否则 A）。

**真要"新增一个风格"**（Cinelike D/V）：改固件的**允许风格表**（40 个模式描述符 + 1 个 live 副本）和
**菜单值表**（8 个代码引用 + 5 个 data 引用），值 8/9 克隆自 row 6，然后
`ui_call(FW_STYLE_SET|1, style, 0, 0, 0)`（setter `0x00392078`）**通过固件自己的 setter 切风格**
（`native.c:141-199`，A；`native.c:209`）。名字/图标另用 `pstyle_names_enable()` 挂两个查表函数
（`0xA2FF2C` / `0xA324D8`，`pstyle.c:277-348`）。

### Q6. GX80 与 GX9 的差异：上游有没有"机身不支持 X 就退化"的逻辑？怎么探测能力？

**答：没有。它不是"能力探测 + 退化"，而是"版本锁定 + 每个补丁点验字节 + 运行时验 hook"。**

| 机制 | 内容 | 位置 |
|---|---|---|
| 固件版本闸 | 开机读 4 个 BL 指令字，只认 v1.2 或 v1.3；都不是 → `NB_WRONGFW`，任务变 inert（只留 PC mailbox，不装 hook、不 patch、不读文件、不调固件） | `fwid.h:1-32`（A） |
| 编译期分版本 | `FW=13 ./build.sh` 生成 v1.3 专用二进制；地址靠 `tools/port13/addrmap_v12_v13.tsv` 机械迁移，每个"原字节/签名"数组都换成对应版本 | `fwid.h:3-4`、`addrmap_v12_v13.tsv:1,89`（A） |
| 补丁点验字节 | 每个 hook 装之前先读原字节，不符就返回错误、**什么都不改**；调用方把错误翻成用户可见提示并关掉该功能 | `fw.c:278`、`feat.c:929`、`pstyle.c:236-238,340`（A） |
| 运行时验 hook | `p_ip_hook(on)` 返回"hook 是否在位"，`feat_apply_engine` 用它决定是否把 `cur_plan` 清空 | `fw.c:274-285`、`feat.c:929`（A） |
| 无能力探测 | 没有任何地方读硬件寄存器判断"这台机的 3D LUT 支不支持 mode 7 / 绝对输出"；0x05→0x07 是**一次真机实验**的结论写死在代码里 | `feat.c:918`（B） |
| 无 GX9/GX85/GX7 分支 | 全仓没有机型判断；`g9_*.c` 是"把 G9 的功能移植到 GX80"，不是"支持多个机型" | `feat.c:24-34`、`g9_camset.h:66` |

> 这一条对我们最重要：**上游没有"GX9 化"的现成代码可抄**。可抄的是它的**方法论**：
> 先找到"生产者单点"，再验原字节，再让固件自己推。

---

## 3. 逐函数表

> 只列与 LUT / look / Photo Style / 推镜像 有关的。行号以 2026-12-12 的 `repo/` 为准。

### 3.1 入口与决策

| 函数 | 文件:行 | 作用 | 读/写哪些固件地址 |
|---|---|---|---|
| `feat_lut_select` | `feat.c:857` | 选/关 Live LUT（1-based）；V-Log 基底顶掉 film、关掉再放回；末尾 `feat_apply_look()` | — |
| `feat_lut_set_base` | `feat.c:866` | 切某张卡的基底（V-Log / 相机风格），落 NOVA.CFG `lutbase.NAME` | — |
| `feat_lut_base` | `feat.c:782` | 查基底：先查表，再按名/TITLE 猜（b24） | — |
| `card_vlog_hint` / `has_vlog` | `feat.c:776` / `765` | 文件名 / TITLE 里认 V-LOG、V709、VLG | — |
| `lut_vbase` | `feat.c:795` | 当前 LUT 是否 V-Log 基底 | — |
| `feat_apply_look` | `feat.c:133` | 总装：先还原工厂表 → 装曲线 → 装 family → 装 LUT → 要重算 | 写 `0x599E1C` 行指针、`0x59A254` family、`0x0206FC5C` |
| `feat_apply_engine` | `feat.c:901` | 组 `plan`、发布、装 hook；什么都不用就卸 hook | 写 `0xE6842`（代码） |
| `feat_lut_preview` | `feat.c:850` | 菜单预览用的表（含不透明度、含基底） | — |
| `feat_hw_table` | `feat.c:932` | 把"当前真正送硬件的表"导出来（测试/预览） | — |

### 3.2 取表（四种来源）

| 函数 | 文件:行 | 作用 |
|---|---|---|
| `luts_scan` | `feat.c:608` | 读 pack 头（`NLUT`+count+2212），填名字/分组；再接内置 V-Log 两张 |
| `luts_scan_card` | `feat.c:623` | 扫 `a:\LUT00..16.GX3` + `a:\LUTS\*.CUB`（分组 = 最后那组 "Custom"） |
| `cube_cache_step` | `feat.c:660` | 后台把 `.cube` 逐个转成 9³（6-bit 打包，`pk6/up6` `feat.c:656-657`），避免滚动列表时解析 |
| `feat_lut_table` | `feat.c:672` | **统一取表**：cube（缓存/现转）→ 内置 V-Log → `.GX3`（`fseek`/`fread`）→ pack 记录（一次 seek） |
| `cube_convert` | `cube.c:138` | `.cube` 流式 → 2187 B 表；`CUBE_VLOG_LIFT` = 在"抬升后的点"采样 |
| `cube_list` | `cube.c:281` | 走固件目录 API 列 `a:\LUTS\*.CUB`（只认 8.3 名） |
| `film_load` / `feat_film_lut_index` | `feat.c:724` / `706` | 胶片 → pack 记录号；名字不符就按名搜（换 pack 也认得出） |

### 3.3 合成（基底 / 不透明度 / 胶片叠加）

| 函数 | 文件:行 | 作用 |
|---|---|---|
| `feat_lut_hw_table` | `feat.c:816` | 把基底合进表：V-Log 时 `.cube` 用 `CUBE_VLOG_LIFT` 直接采，`.GX3` 走 `resample_lift` |
| `resample_lift` | `feat.c:803` | `dst(node) = src(lift(node))`，整数三线性；lift = `Y'=32+0.875Y`、`C'=128+0.875(C-128)`（`feat.c:747`） |
| `lut_load` | `feat.c:829` | 带缓存（idx + 基底都对才复用） |
| `lut_blend` | `feat.c:839` | 不透明度：`dst = base + s/100*(src-base)`；`base` = 恒等表或 plain lift 表（`vlog_lut[VLOG_LIFT]`） |
| `lut9_strength` | `lutc.c:51` | 胶片 Strength：向恒等表插值 |
| `lut9_compose` | `lutc.c:29` | `out = b(a(x))`：**一台机器只有一张 LUT，所以 `T = LiveLUT(film(x))`**（`feat.c:697-702,924-925`） |
| `lut9_identity` | `lutc.c:37` | 恒等表（节点值 = `min(63, 8*n)`） |
| `lut9_sample` | `lutc.c:12` | 在 9³ 表上三线性取样（预览/合成用；节点 0,32,…,224,255，末格 31 宽） |
| `lut9_apply_ycc` | `lutc.c:65` | 单像素全链路（菜单图表用） |

### 3.4 编码（表 → 段）

| 函数 | 文件:行 | 作用 | 写哪里 |
|---|---|---|---|
| `lut3d_pack` | `lut3d.c:25` | 729×(Y,Cb,Cr) → 硬件顺序（8 子格 × 8 组，`grp_order = {0,4,1,2,5,6,3,7}`），每节点 {u16 a=Y, u16 bc} | `packed[]` |
| `lut3d_apply_packed` | `lut3d.c:59` | 27 个 u32 循环（729 节点）整字拷贝 + flags/u16/mode/签名 | `image+0x14E4`：+4=0x05、+6=0、+8=7、+0xC..、+0xB70.. |
| `sig_write` | `lut3d.c:48` | 签名：byte0..2 = serial、byte3='L'、u16@4 = `0x5800` 或 (`serial>>24`)、u16@6=`0x4C33`（"3L"魔数，避开固件任何自定义表签名） | `+0xB70..+0xB77` |
| `lut3d_set_flags` | `lut3d.c:82` | 单独改 flags（plan 里 0x07 ≠ 5 时补一刀） | `+0x04` |
| `lut3d_install` / `lut3d_disable` | `lut3d.c:72` / `87` | 便捷/关闭（当前主路径**未使用**，仅保留） | `+0x14E4` |
| `tone_install` | `lut3d.c:102` | 42B 记录 → 段 0x5C/0x68：28 个宽度 u16@+0x6C、bank1 增量@+0xA4、bank2@+0xDC | 镜像 +0x6C/+0xA4/+0xDC |
| `chroma_install` | `lut3d.c:126` | 段 0x800 的 4 个 u16 增益（128=1.0）按百分比缩放 | 镜像 +0x804..+0x80A |
| `wb_scale3` | `lut3d.c:143` | 从**未被动过的副本** `+0x4C..+0x52` 读原始增益，写到 `+0x10/+0x2E/+0x44`（三处同写，幂等） | 镜像 +0x10..+0x16 / +0x2E.. / +0x44.. |
| `mg_grain_edit` | `monograin.c:50` | 纹理：NR 索引 `+0x85C`、细节增益 `+0x99A`、post 副本 `+0x1462`；type 不影响偏移 | 镜像 |
| `mg_mono_lut` | `monograin.c:36` | 强制 ROM 单色 LUT：`mode = 0x17 + 11*filter + tone`、flags 0x07 | 镜像 +0x14E4 |

### 3.5 推硬件（hook 与并发）

| 函数 | 文件:行 | 作用 | 说明 |
|---|---|---|---|
| `p_ip_hook` | `fw.c:274` | 装/卸 `0xE6842` 的 `bl 0xF7024` → `bl ip_tramp`；返回是否在位 | 先验 `p_peek16(0xE6842)==0xF010 && p_peek16(0xE6844)==0xFBEF`（**半字读**，因为该 site 不是 4 字节对齐） |
| `ip_tramp` | `tramp.S:19-32` | 调固件 `0xF7025`（即 `0xF7024` 的 Thumb 入口）拿镜像 → `bl ip_edit` → 返回原 r0 | 注释："must be short and re-entrant (IP tasks 34/35)" |
| `ip_edit` | `fw.c:273` | 计数 `nova_ip_calls`、记 `nova_ip_types`（**哪些 type 真被看到**，按 type 置位 `1<<(type&31)`） | 这是上游的"运行时能力观测"手段 |
| `feat_ip_edit` | `feat.c:595` | 按 `plan` 顺序写：WB → tone → chroma → LUT → 纹理 | `plan` 是**不可变块 + 单字指针发布**，因为两个 IP 任务可能同时进来 |
| `plan` 结构 | `feat.c:556` | `{serial, lut_on, lut_flags, tone_on, sat_on, texture, wb_on, sat, wb_r/g/b, rec[42], packed[1458] aligned(4)}` | `packed` 必须 4 字节对齐（整字拷贝） |
| `plans[2] / cur_plan` | `feat.c:557,917,928` | 双缓冲：写备用块，最后一条 `cur_plan = p` 发布 | 无锁、无临界区 |

### 3.6 静态 look（Photo Style 侧）

| 函数 | 文件:行 | 作用 | 读/写 |
|---|---|---|---|
| `pstyle_refresh` | `pstyle.c:9` | 请求下一帧重算：原子 OR 1 | 写 `0x0206FC5C` |
| `pstyle_refresh_pending` | `pstyle.c:14` | 字还没被消掉 = 还没重算 | 读 `0x0206FC5C` |
| `pstyle_current/base/iso_variant/live_row/live_family` | `pstyle.c:17-25` | 读当前风格/基底/ISO 变体/实际行/实际 family | 读 `0x01F5D0C8+0x384`、`0x020709B8+0x29/+0x17`、`0x0206ED64+4/+0x1F0` |
| `pstyle_row_for` / `pstyle_family_for` / `pstyle_rows_of_style` | `pstyle.c:30/38/39` | 风格 × ISO 变体 → 描述符行（11 个风格，含隐藏 8/9/10） | — |
| `pstyle_row_ptrs` | `pstyle.c:50` | 复算固件 fill 规则（B/C/D 为空时回落） | 读 `0x599E1C + 0x18*row` |
| `pstyle_install_curve` | `pstyle.c:234` | 写 42B 记录到双缓冲，再改 A..D 指针（`which` 位掩码） | 写 `0x599E1C+0x18*row+4..+16` |
| `pstyle_restore_row/all` | `pstyle.c:245/250` | 从编译进去的 `rom_desc` 精确还原 | 同上 |
| `pstyle_restore_family` / `all` | `pstyle.c:259/268` | 从 `rom_fam[9*0x13E]` 还原（16 位写） | 写 `0x59A254 + f*0x13E` |
| `pstyle_names_enable` | `pstyle.c:334` | 挂两个查表函数 trampoline，给风格 8/9 出名字/图标 | 改 `0xA2FF2C`、`0xA324D8`（`enc_bw` 编 BL） |
| `fam_from_look` / `fam_sat` / `fam_mixer` | `feat.c:108/118/122` | 把 look 的颜色 / 用户饱和度 / 8 段 mixer 写进 **5 条 family** | 写 `0x59A254..`（family+0x10 增益、+0x40/+0x60 饱和、+0x80/+0xA0 色相） |
| `rec_decode` / `knots_at` / `rec_blend` | `feat.c:25/30/37` | 42B 记录的编解码与插值（28 段，标准宽度表 `LAYOUT` `feat.c:23`，总宽 16512） | — |
| `look_curve_y` / `feat_film_curve_y` | `feat.c:88/731` | 预览用曲线（胶片走"Standard→LUT 亮度"） | — |
| `cinelike_enable` | `native.c:161` | 把 8/9 加进允许风格表 + 菜单值表（40+1 / 8+5 个引用） | 写代码字 + data 字；`FW_STYLE_SET 0x00392078`（`native.c:142`） |

### 3.7 UI 预览

| 函数 | 文件:行 | 作用 |
|---|---|---|
| `lut_rgb` | `menu.c:599` | RGB→BT.601 YCbCr→`lut9_apply_ycc`→RGB（和相机同一条整数数学） |
| `lut_preview_tick` | `menu.c:623` | 光标停 220ms 后取表（`feat_lut_preview`），算 24 色块 + 11 级灰阶；V-Log 基底先过 `feat_vlog_preview()` |
| `detail_preview_tick` | `menu.c:614` | 胶片详情页的曲线 + 色块（从 NOVALUTS.BIN 一次 seek） |
| `draw_peek` | `menu.c:1267` | Peek：底部一条 80px，画面保留；`◂▸` 直接换 LUT/换胶片 |
| `ui_bg_alpha` | `ui.c:21` | 菜单背板透明度（≥140/255） |

### 3.8 能力/版本

| 函数 | 文件:行 | 作用 |
|---|---|---|
| `fwid_detect` | `fwid.h:24-32` | 读 4 个 BL 字 → 12 / 13 / 0（未知）；0 就 inert |
| `p_ip_hook` 返回值 | `fw.c:282-285` | hook 是否在位；`feat.c:929` 据此关引擎 |
| `nova_ip_types` | `fw.c:271-273` | 运行时记录"见过哪些 image type"（诊断用） |

---

## 4. 上游做到、而我们没做（重点）

> 我方引用：`port/gx9/navv26/**`（navv26 那张卡）、`port/gx9/navv28/**`（LUTHOOK 开关所在）、
> `reports/lut-capture-2026-12-12.md`、`reports/lut-jpeg-test-2026-12-12.md`、`CURRENT.md`。

### 4.1 根本差异：hook 挂在"消费者"还是"生产者"

| | 上游 | 我们 |
|---|---|---|
| 写入点 | `0xE6842` 的 `bl 0xF7024`——**每份镜像造完、写硬件之前**（`fw.c:274-285`、`tramp.S:19-32`） | `0x0403F31E` 的 `bl 0x0403E990`——**显示 apply 的调用点**（`port/gx9/navv26/lut_hook.c:4-6`；`port/gx9/check_card_cfg.py:51` 写明 "LUTHOOK=1 = 装 0x0403F31E 的单点 BL"） |
| 覆盖面 | 所有吃这份镜像的通路（取景 + 视频 + 拍照） | 只有走到那个 apply 的通路（我方结论：只有 AVIO 输出链，`reports/lut-capture-2026-12-12.md:22-25`） |
| 拍照 | 自动带（`ENGINEERING-NOTES.md:319` 真机：live view + JPEG） | 静态结论是**不带**：拍照 section 在 `0x041C7E80` 另建，链上没有 apply（`reports/lut-capture-2026-12-12.md:48-61`） |

**这是第一优先要改的东西：把注入点从 apply 的调用点挪到"造镜像"的那条链上。**
GX9 上等价物待找（见 §6 U9），但方向明确。

### 4.2 unit 覆盖：我们只推了 unit 0

* 上游**不写** `+0x00 unit`，写"固件刚造出来的那一份"，所以 unit 0 和 unit 1 都被写到（`lut3d.c:6-8`）。
* 我方自述："显示侧只推了 unit 0，拍照用的 unit 1 没人推"（`reports/lut-capture-2026-12-12.md:61`）。

### 4.3 flags：0x07（绝对输出）不是 0x05

* 上游真机结论：0x05 只应用色度部分，**0x07 才是绝对 Y/Cb/Cr**（`feat.c:918`，B）。
* 我方已实现（`port/gx9/navv26/lut3d_lite.c:108`、`lut3d_lite.h:55`），但**真机未验证**（`reports/lut-jpeg-test-2026-12-12.md` §6）。
  可抄的具体点：**这条是上游踩过的坑，别再自己试 0x05**。

### 4.4 并发安全：双 plan + 单字发布

* 上游：`plans[2]` + `cur_plan` 单字发布，原因是 hook 跑在**两个 IP 任务**里、可能同时在两个核上
  （`feat.c:553-557`、`tramp.S:28`）。写备用块、最后 `cur_plan = p`（`feat.c:928`）。
* 我们：目前在 apply 调用点写 section，**没有"计划块"这一层**（`port/gx9/navv26/lut_hook.c:353` 直接
  `lut3d_apply_packed(sec, ...)`）。一旦把 hook 挪到造镜像的链上，**必须**补这套，否则两任务并发会写撕裂。

### 4.5 一台机器只有一张 LUT → 必须做合成

* 上游：`T = LiveLUT(film(x))`，加载时合成一次（`feat.c:697-702,923-926`），并提供整数合成/插值/强度三件套
  （`lutc.c:29/43/51`）。
* 我们：只有一张卡表 + 一个强度档（`lut_cfg.h:18,49`），**没有"胶片 ∘ 用户 LUT"这种组合**，
  也没有基底（V-Log）到"相机风格"的切换。我们已逐字节复刻了 `lutc` 的强度数学（`CURRENT.md:24,43`），
  但**只用了一半**。

### 4.6 基底（V-Log L / 相机风格）+ 不透明度

* 上游：每条卡 LUT 记一个基底；V-Log 基底时**把 V-Log L 记录装到所有风格行**，并且送硬件的表是
  `cube(lift(node))`（`cube.c` 的 `CUBE_VLOG_LIFT`，`cube.h:23,40-41`）或 `resample_lift()`（`feat.c:803-827`）；
  不透明度在送硬件前把表往"基底表"拉（`feat.c:835-847`）。
* 我们：**没有基底概念**，也没有 `uplift` 采样模式；只有一个 5 档强度。
  这块是"看起来像 Lumix 实时 LUT"的关键（S9 的用户预期就是 LUT+基底+不透明度）。

### 4.7 Photo Style 侧：曲线/颜色装进固件表（而不是每帧写镜像）

* 上游：look 的曲线装进**所有** 7 个风格的行、A..D 四个记录（`feat.c:143-156`），颜色装进 5 条 family
  （`feat.c:158`），然后只置请求字（`pstyle.c:9-14`）。
* 我们：`pstyle` 已开始移植（`port/gx9/patches/pstyle_romdesc_gx9.patch:1-20` 已把 GX9 的
  `0x3B × 0x18` 描述符表 `0x044CB6B4` 和记录池 `0x044CAEFE+0x2A*idx` 灌进去），但：
  **`rom_fam`（family 表）条数未知**（`reports/upstream-port-2026-12-11.md:99,249,393`），
  **风格→行映射未解**（U4），**重算请求字在 GX9 的地址未定位** → 目前"改表但固件不重算"的风险很高。
  上游的"双缓冲骗缓存"（`pstyle.c:230-244`）在 GX9 是否必要还未知（`reports/upstream-port-2026-12-11.md:248` 初步"无缓存"）。

### 4.8 UI：让用户真的看得到

| 能力 | 上游 | 我们 |
|---|---|---|
| 取景里有 look | 一直有（hook 在生产者） | **没有**：持屏期间 LCD 是冻结帧（`reports/lut-jpeg-test-2026-12-12.md:24-25`，真机 `hw-flight-2026-12-06.md` L1 `idxflips=0`） |
| Peek 条 / 边看边换 | 有（`menu.c:1264-1285`、`menu.c:568`） | 无 |
| 按真表算的色块/灰阶预览 | 有（`menu.c:594-634`，`feat.c:850`） | 无（只有强度档） |
| 屏幕上的 look 提示 | 有（HUD chip `feat.c:1047-1051`） | 待查 |
| LUT 浏览/分组/命名 | 12 组、名字 19 字符、按名核对（`lutgroups.h:2-5`、`feat.c:711-713`） | 单卡表，无列表 |

### 4.9 文件与转换生态

* 上游：pack（326 条）+ `LUTnn.GX3`（16 头 + 2187）+ `LUTS\*.CUB`（**在相机上**转换，2..65 节点，后台逐个转、
  6-bit 打包缓存 9 张）+ 内置两张 V-Log LUT + `LOOKnn.GXL`（曲线 look）（`feat.c:608-696`、`cube.c`）。
* 我们：单张 `NOVALUT.BIN`（2948 B）。
  可抄的具体点：**`.cube` 在相机上转**（`cube.c:1-11` 的固定点/流式/无 64 位除法的写法，2..65 节点，
  只 12*N²+3KB 内存）+ 后台一次一张 + 打包缓存（`feat.c:652-670`）。

### 4.10 颜色/WB 的前置修正

* 上游：每支胶片一个特征性 WB 偏移（`feat.c:562-587`），在镜像里按 `+2%R/-2%B`、`+1%G` 换算成三个百分比
  写 `+0x10/+0x2E/+0x44`（`feat.c:908-921`、`lut3d.c:143-162`）；还有"饱和度"与 8 段色相/饱和度 mixer
  （`feat.c:118-131`）。
* 我们：没有前置 WB，也没有 family 级饱和度（只有 LUT 强度）。

---

## 5. 上游也没做、或没给出证据的（需我们自己解）

| # | 事项 | 上游状态 | 依据 |
|---|---|---|---|
| N1 | **型号适配** | 完全没有：只支持 GX80 v1.2/v1.3，靠 `fwid` + 原字节校验，不存在"其它机型退化" | `fwid.h:1-32` |
| N2 | **硬件能力探测** | 没有运行时探测（不读寄存器问"支不支持 mode 7 / 绝对输出"）；0x07 是一次实验结论 | `feat.c:918` |
| N3 | **8 个子格的语义** | 只给出计数与摆放（`lut3d.c:12-13,21-45`），"a=Y, b=Cr, c=Cb" 标 **LIKELY** | `lut3d.h:19-20`（C） |
| N4 | **flags bit1/bit3 的精确语义** | bit1 靠真机试出来；bit3 = "有符号 6-bit 增量" 明确写 LIKELY；"control register = b0 + b1×2 + b0×4 + b3×8" 是推断 | `lut3d.h:38-42`（C） |
| N5 | **签名比较器的作用域** | 只说"8 字节签名变了才重载节点"，比较器在 `0x2FF504`，**没说影子是全局还是每 unit** | `lut3d.c:14`、`lut3d.h:29-33`（C） |
| N6 | **照片侧的曲线 bank 语义** | 只写 "A + stills C/D"（`ENGINEERING-NOTES.md:233`）；A/B/C/D 谁服务取景、谁服务照片、谁服务 ISO 变体，`repo/` 里没有完整说明 | 未定 |
| N7 | **RAW 是否带 look** | 未提（"JPEG only" 那句是讲颗粒的） | 未定 |
| N8 | **`0x14E4` 之后 +0xB78.. 那块归谁** | 只说"属于 builder 0x16252A，别碰"，没内容 | `lut3d.c:15`（C） |
| N9 | **GX80 之外的 ROM 模式表（1..0x4D）** | 只给了表地址 `0x6CC72C + mode*12 + 8` 是 flags 的来源，没给模式清单 | `lut3d.c:66`（C） |
| N10 | **照片侧"谁把镜像写进编码器"** | 上游只证明"同一个 builder 服务两条链 + 真机 JPEG 带 look"；`repo/` 里没有拍照侧 committer 的说明 | 未定（对 GX9 是致命的，见 §6 U10） |
| N11 | **多任务下的顺序保证** | 双 plan 解决"写撕裂"，但没讨论"两个任务先后造镜像时，硬件状态谁最后生效" | 未定 |

---

## 6. GX9 可移植性判断

> 我方证据来自 `reports/lut-capture-2026-12-12.md`（我方 1.5 明文镜像逐指令复算）与
> `reports/upstream-port-2026-12-11.md`（pstyle 侧）。下面的 U 编号接该报告的 U1..U8，从 **U9** 起。

### 6.1 分层结论

| 层 | 上游实现 | 对 GX9 的判断 | 理由 |
|---|---|---|---|
| **LUT 段编码**（`lut3d_pack/apply/sig_write`） | `lut3d.c:25-80` | ✅ **已可移植，且我方已实现** | GX9 同址 `sec = image+0x14E4`（`lut-capture:119`，A）、同样 8 子格 125/100/100/80/100/80/80/64 = 729（`lut-capture:115`，A）、签名比较器 `0x0423C628` 语义一致（忽略 byte3，对 `0x06359738[unit]`，`lut-capture:126`，A） |
| **flags 0x07** | `feat.c:918` | ✅ 已实现，**待真机** | `port/gx9/navv26/lut3d_lite.c:108`；验证方法就是现成的反相 LUT 实验（`reports/lut-jpeg-test-2026-12-12.md` §4） |
| **不透明度/强度** | `lutc.c:43-58`、`feat.c:839` | ✅ 已实现（逐字节一致） | `CURRENT.md:24,43` |
| **合成（film∘LUT）** | `lutc.c:29-36` | ✅ 数学可直接抄；**数据链没有**（我们没有胶片库） | `lutc.c` 无固件依赖 |
| **基底 + lift/不透明度模型** | `feat.c:742-855`、`cube.c` | 🟡 逻辑可抄，**要定 GX9 的基底语义**：GX9 有没有 V-Log？没有就退化成"仅相机风格"（这也是 S9 的一种基底） | 上游模型本身机型无关，`lift` 常数是实现选择 |
| **hook 位置** | 生产者（`0xE6842`） | ❗**必须换**：GX9 要先找到"造镜像的单点"。我方现在的 `0x0403F31E` 是消费者 | `fw.c:274` vs `port/gx9/navv26/lut_hook.c:4-6` |
| **并发 plan** | `feat.c:556,917` | 🔴**必须补** | 一旦 hook 换位置，两个任务并发的前提就出现了 |
| **pstyle 曲线/家族** | `pstyle.c` 全文 | 🟡 一半有一半没有：描述符表已重生成（`pstyle_romdesc_gx9.patch`），family 表**条数未知**、风格→行映射未解、请求字未定位 | `reports/upstream-port-2026-12-11.md:99,244-249,393` |
| **名字/图标/Cinelike** | `pstyle.c:277-348`、`native.c:161` | 🔴 不建议现在做（GX9 零基础） | 同上 §4.1 D 块 |
| **UI（peek/图表/浏览）** | `menu.c:594-634,1264-1285` | 🟢 只要你有一条能拿到表的 C 接口，就能做；**与机型无关** | 纯渲染 + `lutc` 数学 |

### 6.2 需要 GX9 自己解的未知点（U9 起）

| # | 未知点 | 为什么关键 | 建议解法 | 风险 |
|---|---|---|---|---|
| **U9** | GX9 有没有"寄存器镜像表 + 单点 builder"？基址/步长是多少？（GX80：`0x03268710 + n*0x210C`） | 决定我们能不能把 hook 挪到生产者 | 离线：在我方镜像里找"`0x210C` 步长的表"、"`0x14E4` 的 5 处 `movw`"（我方已知 2 处 apply、1 处清零、`0x0405B3E4`、`0x041C7E8C`，`lut-capture:119`）→ 反推 `r0` 的来源函数，看谁调它、带什么 type | 低（纯静态） |
| **U10** | GX9 拍照链（`0x041C7E80` 重建 section 之后）**由谁把表推给硬件**？ | 如果是同一 committer 的另一个调用者 → 我们只要写对 section 就可能已经生效；如果拍照链自己 MMIO → 必须另找注入点 | 静态：把 `0x04040D18/0x04046828` 的所有调用者再扫一遍（我方现有结论"唯一调用者"是在 apply 链里成立的，`lut-capture:115`）；再用**反相 LUT 真机**做判决（已有实验设计） | 中（判错会得出"写了但没用"） |
| **U11** | GX9 的造镜像函数会不会被两个任务并发进入（GX80：IP tasks 34/35） | 决定 plan 双缓冲是不是必需 | 静态看该函数的调用者集合 + 任务上下文 | 低 |
| **U12** | GX9 的 `+0x04 flags` bit1 是否同样 = "亮度也走 LUT" | 0x05/0x07 判错会得到"只有颜色变了"的假象 | 反相 LUT 真机（亮度反相最好判） | 低（有现成实验） |
| **U13** | GX9 是否也有"记录指针没变就跳过重算"的缓存（GX80 `0x248E5E`） | 决定 pstyle 要不要双缓冲 | 我方初步：`0x04003120` 每次入口都 `bl 0x04003B50` 重读表 → 疑似无缓存，需真机确认 | 低 |
| **U14** | GX9 的"重算请求字"在哪（GX80 `0x0206FC5C`） | 没有它，改完 pstyle 表固件不重算 = 不生效 | 静态：从 `0x04003120` 附近找"被每帧消费、写完清零"的字 | 中（这是 pstyle 生效的钥匙） |

### 6.3 我的建议顺序（最小、可验证、每步都能回退）

1. **先做判决实验，不改架构**：用现成的反相 LUT + 两张只差一个开关的卡，判"我们的写法到底进不进 JPEG"
   （`reports/lut-jpeg-test-2026-12-12.md` 已备好工具与判据）。**这一步的结论决定后面所有事**：
   * 若 JPEG 已经带 → U10 不存在问题，剩余工作全在 UI/产品化；
   * 若不带 → 走第 2 步。
2. **静态找 U9/U10**（只读镜像，零风险）：目标是在 GX9 上找到"造镜像 → 写硬件"的那条链，
   并回答"拍照是走同一个 committer 还是另一条"。产出应是"注入点候选 + 原字节 + 调用图"，不是代码。
3. **小步换注入点**：在候选点后面加 relay（照上游 `ip_tramp` 的形状：调固件原函数 → 改 section → 返回原值），
   **同时补双 plan 发布**（`feat.c:556` 的形状），**并且只写 `flags=0x07 / mode=7 / 729 节点 / 签名`**，
   `+0x00 unit` 一个字节都不碰。
4. **再做 pstyle**：先解 U14（请求字）与 U4（风格→行），再解 U6（family 条数），最后才允许写 family。
   ——注意 `reports/upstream-port-2026-12-11.md:393` 的告警：family 是**唯一能一次改坏全部风格**的写操作。
5. **最后做 UI**：Peek 条 + 按真表算的 24 色块。这两件与机型无关，随时可做，而且**它们不依赖"取景里有 look"**
   ——这点很重要：上游的图表预览本来就是"不进画面也能判断"的手段。

---

## 7. 一句话回答 lead 的三个问题

1. **上游的 LUT 写到哪？**
   写到固件**每份图像作业的寄存器镜像**里 `image+0x14E4` 的 3D LUT 段（mode 7、flags **0x07**、729 节点、
   `+0xB70` 8 字节签名）；注入点是**造镜像的那条 bl** `0xE6842`（`bl 0xF7024`，上游称 "image-processing push"）
   ——不是显示链的 apply。

2. **怎么让取景和照片都带 look？**
   因为写的是**生产者**：`0xF7024(type,index)` 对取景（type 0、unit 0）和拍照（type≠0、unit 1）造的是
   **同一个结构、同一段偏移**，hook 不区分 type，所以两条都改到（真机已验证 live view + JPEG）。
   曲线那半则根本不进镜像：装进固件自己的 Photo Style 行（A..D 四个记录全装），由固件自己每条链去读。

3. **我们缺哪几块？**
   四块，按重要性：
   ① **注入点错了**（我们在 apply 的调用点，只覆盖 AVIO 显示链；要在"造镜像"的单点）+
   ② **没有并发安全的计划块**（双 plan/单字发布）；
   ③ **没有基底/不透明度的 Real-Time-LUT 模型**（V-Log lift、`T = LiveLUT(film(x))` 合成）；
   ④ **没有"让用户看见"的三件套**（Peek 条、按真表算的色块、以及最重要的：取景里真的有 look——它是我方
   "持屏即冻结帧"的架构决定的，不是 LUT 代码的问题）。

---

## 8. 附：本次阅读的边界

* 只读了 `repo/` 里的源码与上游自带文档；`map/*.md`（上游逆向笔记）**不在仓库里**，凡依赖它们的结论都标了 C/未定。
* 没有反汇编 GX80 固件本体（`decrypted_v12/` 不在 `repo/`）；文中所有地址都来自 `repo/` 里的注释、
  `emu.py` 断言或 `addrmap_v12_v13.tsv`，未独立复算。
* "真机已验证"的结论（flags 0x05→0x07、live view+JPEG 带 LUT、grain 的 JPEG-only）全部来自
  `repo/developer/docs/ENGINEERING-NOTES.md`，属 B 级引用，不是本文的实验。
* 我方 GX9 侧的结论一律引用既有报告/代码，**本文没有做任何新的 GX9 复算**（那属于另一个 agent 的范围）。
