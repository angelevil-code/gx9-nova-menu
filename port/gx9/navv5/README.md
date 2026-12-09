# navv5 — NOVA-GX9 载荷（navv4 + MUTEKEY：把相机的按键发布者静音）

本目录是**纯新增**产物：`port/gx9/navv4/` 的完整副本作为起点，只改本目录内的文件。
`navv2/`、`navv3/`、`navv4/`、`novahold/`、`novanav/`、`hookdraw/`、`repo/` 全部是只读输入；
`build_navv5.sh` 在构建前后各校验一次受保护目录清单（`out/protected-before.txt`，504 个文件的
路径/大小/mtime）、7 个已发布 BIN 的 sha256、以及父产物 `out/GX9LDR_NAVV4.BIN` 的 sha256，
任一变化即拒绝出包。清单**剪掉任何 `out*` 目录与 `__pycache__`**（navv4 踩过的坑：`out/` 与
`out_zh/` 会让构建在整套 `verify_all.sh` 里产生顺序依赖）。

- 产物：`out/GX9LDR_NAVV5.BIN`（GXLD，208,460 B，入口 `0x00A13009`，Thumb）
- 构建：`sh port/gx9/navv5/build_navv5.sh`（约 3 分钟，全部离线）
- 证据：`port/gx9/navv5/out/build-info.txt`、`navanav.disasm.txt`、`navanav.readelf.txt`、
  `out/mutekey/verify_site.{json,out}`

## 1. 与 navv4 的差异（只有一条）

| # | 差异 | 代码 | 测试 |
|---|---|---|---|
| G | 新增 CFG **`MUTEKEY=0/1`（默认 0）**。为 1 时把相机**按键记录发布者** `0x041B4EE4` 的入口 4 字节改成 `01 20 70 47`（`movs r0,#1 ; bx lr`），相机按键路径不再在每次按键时停帧；**4 条退出路径都先恢复原 4 字节** | `mute_key.c/.h`、`navanav.c`（12 个 hunk / 74 行新增，见 `v5-edits.patch`） | `test_navv5_mutekey.py` T1–T6（136 条） |

其余一切（键位、hook、卡片契约、日志文件名、6 页菜单、OSDOFF、存储语义、帧缓冲策略）与 navv4
**逐字节相同**：`check_navv5.py` 第 15 组逐个文件比对 navv5 与 navv4 的 sha256，并把
`navv5/navanav.c` 从 `navv4/navanav.c + v5-edits.patch` 重建后逐字节比对（严格上下文，无 fuzz）。

**MUTEKEY=0 时**：`mute_key_install()` 根本不被调用，站点连**读**都不读一次（T1 用 unicorn 的
内存读钩子计数 0），日志只多出 5 个常量字段——navv4 的飞行就是默认飞行。

## 2. 为什么这条值得做（问题与实测）

- 我们实测：**没人按键时 23.4–24.3 fps，有人按键时掉到 1.66–11.85 fps**；载荷自身只占
  0.8–2.3%，97% 是相机在收到按键消息后自己停帧。
- 另一条路线（FuchaZ）用"把按键发布者入口改成 `return 1`"在真机上静音成功：他们实测
  6.19 → **19.62 fps（只静音按键）→ 23.37 fps（+触摸）**，贴着 23.77 的天花板。
- 我们自己的独立复核：`reports/swallow-study-2026-12-09.md`（749 行）+
  `out/swallow-study/verify_sites.py`（**22/22 PASS**，用**我们的** `03_program.bin`，base
  `0x03E80000`）确认这些地址在我们镜像里同样成立、可直接用。

## 3. 站点证据（每一字节的出处）

**目标站点**：`0x041B4EE4`，相机键记录的发布者函数入口。

| 项 | 值 | 出处 |
|---|---|---|
| 入口 4 字节 | `30 b5 85 b0` = `0xB085B530`（`push {r4,r5,lr} ; sub sp,#0x14`） | `verify_sites.py` K1.1/K1.2；`verify_mutekey_site.py` S1 |
| 前一个半字 | `0xBDF8`（`pop {r3,r4,r5,r6,r7,pc}`）——函数边界，没人会掉进我们要覆盖的入口 | S2 |
| 后两字 | `0x24004605`（`mov r5,r0 ; movs r4,#0`）、`0x20062201`（`movs r2,#1 ; movs r0,#6`） | S3；`verify_sites.py` K1.3 |
| 函数尾 bl | `0x041B4F16 = 0xFEEDF065`（`bl 0x0421ACF4`，真正发布的地方） | S4；K1.4 |
| 唯一键任务调用者 | `0x041B5CA0 = 0xF920F7FF`（`bl 0x041B4EE4`）+ `0x041B5CA4 = 0xB118`（`cbz r0,0x041B5CAE`） | S5；K4.1/K5.1 |
| 成功臂 | 返回 1 → `0x041B5CA6 strb r5,[r4]`、`0x041B5CA8 str r5,[r4,#0x2c]` | S5.3/S5.4；K5.2 |
| busy latch | `r4 = 0x05ECAC60`（字面量 @`0x041B5F00`），`+0x2c = 0x05ECAC8C` → **固件自己清** | S6；K5.3/K5.4 |
| 补丁字 | `01 20 70 47` = `0x47702001`（`movs r0,#1 ; bx lr`），独立解码复核 | S7 |
| 触摸路径 | 构建产物里 `0x062191F8`（key+0x50）/`0x05ECAC8C`/`0x041F8A8A`/`0x000E8001` **各 0 次引用**；镜像里 `0x000E8001` 仍只出现 1 次（没动触摸） | S8/S9 |

**为什么必须返回 1**：调用者 `0x041B5CA0 bl` → `0x041B5CA4 cbz r0,...`。返回 1 走成功臂，
固件自己清 busy latch `0x05ECAC8C`；返回 0 会走回滚臂（`0x041B5CAE` 起），每个 tick 把
`key+0xA4` 覆盖回 `key+0x50`。

离线复核命令（构建会跑，也可单独跑）：

```
python port/gx9/navv5/verify_mutekey_site.py     # 19/19 PASS，写 out/mutekey/verify_site.json
python out/swallow-study/verify_sites.py         # 22/22 PASS（原始研究脚本，未改）
```

## 4. 安全闸门（每一条都有测试）

`MUTEKEY=1` 时，`mute_key_install()` 在**写任何一个字节之前**逐条硬校验；任一条不成立即
**一个字节都不写**并把拒绝码写进日志：

| # | 闸门 | 拒绝码 |
|---|---|---|
| 1 | `KEYADDR == 0x062191A8`（我们得先能看见键，才允许让相机看不见；**这一条在读取站点之前**） | `mute=0x47` |
| 2 | 站点 4 字节 == `30 b5 85 b0` | `mute=0x41` |
| 3 | 相邻字节符合预期：前半字 `0xBDF8`、`+4`/`+8` 两字、函数尾 `0xFEEDF065` | `mute=0x42` |
| 4 | 调用者形状仍是 `bl site` + `cbz r0,...`（"返回 1 = 成功臂"的前提） | `mute=0x43` |
| 5 | 写 4 字节 → `dcache_clean(0x0432688C)` → `icache_invalidate_all(0x043269A0)` → **回读**；失败**重试一次**，仍失败则恢复原字节 | `mute=0x44`（已恢复） |

**4 条退出路径都必须先 `mute_key_release()`**（T3 逐条构造）：

1. `HOLD` 到期（`hook_swap`）
2. `KEY_BACK` 释放（`hook_swap`）
3. 帧数耗尽（`hook_swap`）
4. 安装失败回滚（`entry()`：换帧后重读记录失败 / 前缓冲不像像素 → REFUSE 前先回滚）

`mute_key_release()` **只在站点仍持有我们的补丁字 `01 20 70 47` 时**才写回原 4 字节，再
clean+invalidate+回读；站点是别人的字节时**绝不覆盖**（`mutel=0`，`mute=0x45`）。

**只改这 4 字节**：不写 `0x062191A8`、不写 `key+0x50`（`0x062191F8`）、不 hook 按键任务、
不碰 raw-ADC 旁路、**不用 trampoline**（入口覆盖是可逆的，不需要跳板）。T2 用 unicorn 的写钩子
覆盖"发布者函数 + 调用者 + 键字页 + 键管理器页"四个窗口，整个飞行**只有站点的 4 个地址**被写过，
每个字节 2 次（装 4 + 还 4），合计 8 次。

## 5. 日志字段

| 字段 | 含义 |
|---|---|
| `mutereq=` | CFG 请求值（0/1） |
| `mute=` | `0` 从未安装 / `1` 已安装（本飞行） / `0x4x` 拒绝原因（0x41 站点、0x42 邻居、0x43 调用者、0x44 回读、0x45 释放时是别人的字节、0x46 恢复失败、0x47 KEYADDR 不匹配） |
| `mutest=0x........` | 安装前读到的**站点原 4 字节** |
| `muteq=` | 补丁字回读是否一致（1/0） |
| `mutel=` | 释放时是否成功恢复原 4 字节（1/0；MUTEKEY=0 或从未安装时为 0） |

`mute=` 是"这次飞行装过什么"（sticky），`mutel=` 是"退出时还回去没有"。

## 6. 测试（全部离线：unicorn + 静态）

| 套件 | 条数 | 内容 |
|---|---|---|
| `check_navv5.py` | **366** | navv4 的 17 组静态红线（ABI/可加载性/渲染器/字体/hook/stub/B.W/地址政策/Thumb/红线/栈预算/卡片契约/键接口…）+ 第 18 组 MUTEKEY 契约（站点/补丁/邻居字在镜像里、KEYADDR 比较是 `movw #0x91a8`+`movt #0x621`、符号与日志 token、**只有一个 `p_poke8` 存储点**、两条 cache 各一处、闸门先于读站点、`release()` 只恢复自己的字节、安装顺序在 hook 与 OSDOFF 之后、`mute_key_release()` 先于每个 `osd_off_disarm(1)`、栈预算） |
| `verify_mutekey_site.py` | **19** | 从本次构建用的镜像重新推导站点每一字节（S1–S9） |
| `test_navv5_mutekey.py` | **136** | T1–T6（见下） |
| `../navv4/test_navv4_edit.py` | 406 | navv4 的 EDIT 契约，跑在**本 BIN** 上 |
| `test_navv5_store.py` | 38 | navv4 的持久化套件（S1–S8），只把载荷路径改成 navv5 |
| `../navv4/test_navv4_pages.py` | 263 | 6 页/28 行/121 值 + 强调色 + CJK |
| `../navv4/test_navv4_osdoff.py` | 43 | OSDOFF O0–O4（真 builder/applier；O3 断言 trampoline 不擦） |
| `../navv4/test_navv4_hooksafe.py` | 57 | P0 钩子恢复契约 H1–H7（收养 / pass-through / rel=0x4x / 两次循环 / OSDOFF） |
| `../navv4/test_navv4_novahold_regression.py` | 128 | novahold 三个验收套件（KEYADDR=0；一条 0xFF 回滚断言被 P0-1 取代） |
| **合计** | **1456** | 0 failed |

T1–T6 具体覆盖（条数为**各自断言数**，合计 136）：

| 小节 | 条数 | 断言什么 |
|---|---|---|
| **T1** | 12 | `MUTEKEY=0` 与 navv4 **逐字节一致**：`0x384000` B 冻结帧相同、`0x400` B 显示影子块相同、navv4 写的 **80 个日志字段**值全同（唯一允许不同的是 `gxld=`：它打印镜像自己的尺寸字，208,780 vs 207,792 是构造使然）、站点 **0 次读、0 次写**、5 个 mute 字段是常量 |
| **T1b** | 6 | 显式写 `MUTEKEY=0`：只剩 `cfg=` +1（多解析一行），帧/影子块/其余字段仍与 navv4 相同 |
| **T2** | 18 | `MUTEKEY=1` → 站点变成 `01 20 70 47`，邻居不动；注入 14 步键序列（NAV 移动 + SET 进 EDIT + 改值 + 确认 + BACK），与 `MUTEKEY=0` 的**选择轨迹逐步相同、每一步的帧相同、keys/redraws/navbands/edits/editbands 全同**；写审计：只有站点 4 字节被写（装 4 + 还 4 = 8 次），键字/键记录/busy latch/调用者**零写** |
| **T3** | 21 | 4 条退出路径逐条构造：HOLD 到期、KEY_BACK、帧数耗尽、`entry()` 像素闸门回滚——每条都断言站点恢复 `30 b5 85 b0`、`mutel=1`、`mute=1`、该次交换真的 swap |
| **T4** | 50 | 6 个拒绝场景（站点不是 prologue / 换了 prologue / 前一字节不是返回 / `+4` 变了 / 尾部变了 / 调用者 `cbz` 变了）→ **整个发布者+调用者窗口 0 次写**、函数字节原样、`mute=0x41/0x42/0x43`、`verdict=HOOKED`、页面照常合成、后续交换照常抑制（飞行继续） |
| **T5** | 13 | `KEYADDR=0x06219200`（同页可读）与 `KEYADDR=0`：`mute=0x47`、**站点 0 次读 0 次写**、`mutest=0`、`verdict=HOOKED`，且在我们配置的键字上仍能正常解码按键（sel 0→1） |
| **T6** | 11 | 释放后站点恢复原字、`mutel=1`、`mute=1`、`muteq=1`、`mutest=0xB085B530`、8 次字节写；之后的交换直接走真 funnel（`egl=2`） |
| **T6b** | 5 | 站点半路被别人写成 `DE AD BE EF` 时**绝不覆盖**、`mutel=0`、飞行正常结束 |

## 7. 构建链与自洽性

`v5-edits.patch`（**12 个 hunk / 1 个文件**）是唯一的"差异来源"，`check_navv5.py` 用严格上下文
（无 fuzz）把它应用到 `navv4/navanav.c` 后与 `navv5/navanav.c` 逐字节比较：

```
navv4/navanav.c --v5-edits.patch(12)--> navv5/navanav.c
其余 18 个源文件                        == navv4 的同名文件（sha256 逐个比对）
mute_key.c / mute_key.h                 新增（navv4 没有这两个文件）
nav_store_v4.c                          #include "../navlib/nav_store.c"（sha256 pinned）
```

> 生成补丁的坑：这台机器上的 `diff` 是 **WinuxCmd 1.2.1**，它对第一个 hunk 会写出错误的旧起点
> （`@@ -1,3 +41,14 @@`），所以 `v5-edits.patch` 用 Python `difflib.unified_diff` 生成，
> 并由 `check_navv5.py` 反向重建验证（逐字节相等）。

`build_navv5.sh` 步骤：

1. 受保护 BIN sha256（7 个）+ 504 文件清单校验（前后各一次）+ 父产物 `GX9LDR_NAVV4.BIN` sha256 校验
2. 汇编 swap stub（48 B）和 visibility trampoline（28 B，链接在 `0x03E9F0C8`）
3. 编译上游 `gfx.c/assets.c`（哈希不变）、平台层、i18n、`ui.c`、`navanav.c`、`nav_pages_v4.c`、
   `nav_store_v4.c`、`osd_off.c`、**`mute_key.c`**、两个 blob
4. 链接 `0x00A13000`，GXLD 尺寸校验，第二次独立链接要求逐字节相同
5. `check_navv5.py` 366 条
6. `verify_mutekey_site.py` 19 条（站点证据，从本次镜像重推）
7. 重新生成 `NOVALANG.BIN` 并要求 sha256 == navv4 的（**MUTEKEY 不加任何字符串**）
8. `test_navv5_mutekey.py` 136 条 + navv4 的 edit/store/pages/osdoff/hooksafe（806 条）+ novahold 回归（128 条）
9. 复制到 `out/GX9LDR_NAVV5.BIN`，写 `out/build-info.txt`，再校验一次受保护清单与 7 个 BIN

## 8. 卡片开关 / 真机建议

```
MUTEKEY=1
```

（`a:\NOVAHOLD.CFG`，与 navv4 同一张卡同一份文件；不加这一行就是 navv4。）

- **建议顺序**：先 `MUTEKEY=0` 跑一遍 navv4 已验证的动线（翻页/改值/退出），确认 navv5 与 navv4
  行为一致；再单独开 `MUTEKEY=1`，按键 10 次观察"按键时不再停帧"，并确认**菜单仍能看见每一次按键**
  （这是我们自己的 `0x062191A8` 读取，不经过被静音的发布者）。
- 日志里先看 `mute=1 muteq=1`，再看出门时 `mutel=1`；若看到 `mute=0x4x`，说明**一个字节都没写**，
  按 §4 的表查是哪一条闸门（0x47 = KEYADDR 不是 0x062191A8）。
- `MUTEKEY=1` 下判读帧率时，注意相机在按键时的停帧**本来就来自相机**；静音后我们这边的载荷成本
  仍然只有 0.8–2.3%。

## 9. 若 MUTEKEY=1 在真机出现异常：最坏后果与快速退回

**最坏后果（有界，且只在本载荷持有期间）**

1. 站点字节不匹配（别的固件版本）→ 拒绝安装，**一个字节都不写**，`mute=0x4x`，菜单照常，相机照常
   卡顿。这是最容易发生的"异常"，没有副作用。
2. 站点匹配但我们的语义判断错（例如它还有第三个调用者、或某个调用者把"1"理解为"记录已更新"而去读
   旧记录）：**相机的按键路径在我们持屏期间部分失灵**（我们自己的菜单仍能读 `0x062191A8`，所以
   菜单通常还能用）。最坏是相机按键任务被卡住 → 我们也读不到新的键值 → 看不到 BACK。
   但这**仍然有界**：`FRAMES`/`HOLD`（默认 300 次交换 / 15 s）一到，`hook_swap` 自己释放——先
   `mute_key_release()` 恢复 4 字节，再解 OSDOFF、再还 funnel。相机按键路径在下一个 tick 恢复。
3. 不会变砖：载荷**从不写 flash**，只改 RAM 里的 4 个字节；**断电重启一定恢复**（`30 b5 85 b0`
   来自加载到 RAM 的 program 段，重新上电即重新加载）。即使 `mute_key_release()` 因站点被第三方
   改写而拒绝恢复（`mutel=0`），也只影响本次上电周期。

**快速退回（三条，代价从低到高）**

1. **改卡片文本**：把 `a:\NOVAHOLD.CFG` 里的 `MUTEKEY=1` 改成 `MUTEKEY=0`（或整行删掉），重新上电
   跑一遍。`MUTEKEY=0` 连站点都不读，等于 navv4。
2. **换卡片 BIN**：把 `a:\GX9LDR.BIN` 换回 `out/GX9LDR_NAVV4.BIN`（同一个 loader 契约，无需别的改动）。
3. **断电重启**：按住电源关机再开。RAM 里的 4 字节随断电消失，`out/GX9LDR_NAVV5.BIN` 本身不含任何
   持久化补丁——它只在运行时改那 4 个字节。

若真机出现异常，请带回 `a:\NOVAHOLD.LOG`。判断优先级：`mutel=1` 说明我们已经还回去了，异常另有
原因；`mutel=0` + `mute=0x45` 说明站点被别人改过，我们没敢写。
