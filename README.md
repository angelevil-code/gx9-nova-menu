# gx9-nova-menu

> **[中文](#中文) · [English](#english)**

**在 Panasonic Lumix DC-GX9 上跑 NOVA 菜单 —— 卡上载荷、只碰 RAM、不写 flash。**
*Run the NOVA menu on a Panasonic Lumix DC-GX9 as a RAM-only SD-card payload — the payload never writes flash.*

> 与 Panasonic 无关联。**只在你自己拥有的机器上、自担风险使用。**
> Not affiliated with Panasonic. **Use only on hardware you own, at your own risk.**
> 开始前先读救回手册 / Read [`reports/recovery.md`](reports/recovery.md) first.

---

# 中文

把 NOVA 的界面接管到相机自己的屏幕上（864×480 面板，1:1 无缩放）：中文、上下选行、改值并持久化、
强调色、按键静音、关掉相机的 OSD 叠层。navv14 这个版本还包括：**相机页 0（navv10）/ 相机页 9
（navv11）的真读真写**（写走固件自己的 level-2 提交通道，写完回读）、把提交排进相机 UI 任务的
队列（navv12）、以及**实时 3D LUT**（navv13）。

载荷**没有 flash 写入路径**：代码从 SD 卡读进 RAM，掉电后 RAM 镜像消失。但相机固件会不会把设置块
自行落盘，**未验证**（见「已知限制」）；不要把“拔电”当成回滚设置的保证。

## 现在能做什么

当前载荷是 **`navv14`**。下面两张表按 **2026-12-10** 的证据分档：**没上过真机的一律放在
“尚未真机验证”里**；离线断言全绿不等于真机通过。

**真机已验证（8 项）**

| 能力 | 状态 |
|---|---|
| 一次性刷机 + 卡载荷加载（插卡约 5–8 秒进载荷） | ✅ |
| 全屏接管相机屏幕（864×480，右侧 144 px 填背景） | ✅ |
| 中文界面满屏（真机目视；“逐像素 0 差异”是离线 oracle 对载荷帧缓冲，不是屏幕截图） | ✅ |
| 8 个键位实测（↑ ↓ ← → / MENU-SET / Fn2 / AF-AE / PLAYBACK） | ✅ 掩码逐键核对 |
| ↑/↓ 选行 / SET 改值 / Fn2 退出回固件 | ✅ |
| 4 页翻页（←/→） | ✅（navv3 的 4 页；navv6 起的 9 页没跑过） |
| 强调色真变色 | ✅ 目视 + 日志 |
| 改值写盘：插卡后卡上出现 `NOVAUI.CFG` | ✅ 文件真机出现（重插读回未单独复测） |

**尚未真机验证（其余全部）**

`navv4` 及之后的所有版本都没有上过机。下面只列用户最容易误以为“已经验过”的部分：

| 能力 | 现状 |
|---|---|
| 9 页 / 47 行 / 147 值菜单（navv6 起） | 离线断言全过；真机只跑过 4 页 |
| navv4 的两个缺陷修复 / `OSDOFF=1` / `MUTEKEY=1/2` | 离线全过；真机未试 |
| SMP 跨核 I-cache 广播（navv7 / navv9） | 离线；真机要看 `smpsync=` / `smpbit=` |
| 载荷自校验（`GX9S` 40 B 尾 + CRC32）与 P0 钩子恢复（navv9） | 离线；真机未试 |
| **相机页 0 真读 24 行** | 离线 24/24 与真机 dump 一致（21 行能对上值表，3 行显示 `?`）；真机未看 |
| **相机页 0 写路径 22 行**（按“可写”口径 21 行；`0x0007` state=2 不计） | 离线用真固件字节证过；`0x1A` 需 `L1A2STEP=1` 两步；真机未试 |
| **相机页 9 真读 17 行 / 写路径 16 行** | 离线 8/8 闭环（16 次提交里 8 次跑完；另 8 次 abort）；真机未试 |
| navv12 UI 任务队列（`UIHOOK=1 UIQ=1`） | 离线 571 条断言；真机未试 |
| navv13/14 实时 3D LUT（`LUTHOOK=1` / `LUTPROBE=1`） | 离线；第一次真机必须先跑 `LUT探针` 卡 |
| navv14 的 664 B 侧写审计 / 像素守卫重试 | 离线；真机未试 |
| navsub（合成 `sub` 值表实验） | 离线 202 条断言；不是产品链，未上机 |

## 载荷演进

```
novahold → navv2 → navv3 → navv4 → navv5 → navv6 → navv9 → navv10（页0真读写）
         → navv11（页9）→ navv12（UI任务队列）→ navv13（实时LUT）
         → navv14（全功能 + 三行回读修复 + 红队 P0/P1）
```

| 载荷 | 相对上一版新增 | 产物 |
|---|---|---|
| `novahold` | 英文基线：冻结上屏 + NOVA 界面（随后有中文版 `NOVAHOLD_ZH`） | `artifacts/GX9LDR_NOVAHOLD_ZH.BIN` 196,404 B / `7a5a43b3…` |
| `navv2` | 改值 + 持久化（`NOVAUI.CFG`） | 201,172 B / `32310fd3…` |
| `navv3` | 4 页 + 强调色 | 204,448 B / `d8b45b77…` |
| `navv4` | 6 页 / 28 行 / 121 值；`OSDOFF`；修掉改值态误翻页与首次落盘默认值 | 207,792 B / `c73e051c…` |
| `navv5` | `MUTEKEY=1`（整条按键发布入口静音） | 208,780 B / `aeba46c0…` |
| `navv6` | 9 页 / 47 行 / 147 值；语言行改只读；`GX9S` 自校验尾 + CRC32 | 211,008 B / `3deaf5a6…`（构建产物，未随仓库发布） |
| `navv7`（并行分支） | SMP 跨核 I-cache 广播 + `MUTEKEY=2` 选择性静音 | 213,496 B / `a279e128…` |
| `navv8`（并行分支） | 六项 UX 修复（`*` 预览标记、改值态可见、删假时钟/假键…） | 211,952 B / `e539a16c…` |
| `navv9` | **产品版**：navv7 的 SMP + navv8 的界面的合并 | 214,440 B / `1df755df…` |
| `navv10` | navv9 + 相机页 0 真读真写（`Camera` 页） | 221,448 B / `8a390f05…` |
| `navv11` | + 相机页 9 真读真写（17 读 / 16 写路径）；相机页 2/3 明确降级为只预览 | 229,840 B / `08d1b7c0…` |
| `navv12` | + UI 任务队列（`ui_wake` / `UIHOOK` / `UIQ`）：level-2 提交可排进相机自己的 UI 任务 | 232,736 B / `f575485f…` |
| `navv13` | + 实时 3D LUT：钩 `0x0403F31E` 单点，729 节点 → 2916 B section，flags `0x07`、mode 7 | 236,668 B / `d5100dfe…` |
| `navv14` | navv13 + 页 0 回读判据修复（`0x07`/`0x36`/`0x7C`）+ `0x1A` 单调闸门 + 红队 P0/P1 处置（664 B 侧写审计、abort 变致命、像素守卫重试） | **238,820 B / `146fdc99…`** |

> `navv7` / `navv8` 是 navv6 上的两条并行分支，不是 navv6 的直接替代；navv9 把两者合在一起。
> `navsub` 是独立实验载荷（9,712 B / `88cbc4d0…`，202 条断言），验证“合成 `sub` 值表能否让
> `0x7C` 过 level-2 闸门”，**不在上面的产品链里**。

## 它是怎么工作的

```
SD 卡                     闪存（一次性刷）                       RAM
┌──────────────┐   ┌─────────────────────────────┐   ┌────────────────────┐
│ GX9LDR.BIN   │   │ 0x0407D030 原: bl 0x0407C8EE │   │ 0x00A13000 载荷     │
│ (NOVA + 菜单)│   │            改: bl 0x03E9F000 │   │                    │
└──────────────┘   │ 0x03E9F000  152 B stub:     │   │                    │
                   │  fs_open→fs_read→校验魔数    │   │                    │
                   │  →清缓存→blx 载荷           │   │                    │
                   └─────────────────────────────┘   └────────────────────┘
                                  ↑ 卡插入时由固件自己的 loader 回调触发
```

1. **一次性**：刷一个自建固件包，只把 `0x0407D030` 的一条 `bl` 改成指向我们 152 B 的 stub。
   整包相对官方 Ver.1.5 只差 **4 处 / 189 B**，但其中**语义改动只有 5 B**——4 B 的 `bl` 加 1 B 版本字；
   另外 184 B 写在官方本来就是全 `FF` 的空洞里，没有覆盖任何原有字节。
   回滚就是在卡上放官方 1.51 刷回去（固件侧的版本门已静态证明是空转的）。
2. **每次插卡**：卡挂载回调进 stub → 读 `GX9LDR.BIN` → 校验 `GXLD` 魔数 → 载荷入口先过
   `GX9S` 40 B 自校验尾（长度 / ABI / 固件版本 / CRC32）→ 清缓存 → 跳进载荷。
   任何一步失败都**尾调用原函数**，相机行为与官方一致。
3. **显示接管**：载荷钩住 EGL 交换漏斗 `0x0480A442`，冻结上屏、按自己的内容合成，
   并写回调用者的 `*out`（索引语义保持）。退出时写回原 4 字节 + 清 I-cache。
4. **菜单**：navv9 的 9 页 / 47 行 / 147 值；navv10 把相机页 0 作为 `Camera` 页加进来；navv11 再追加
   相机页 9（真读写）和相机页 2/3（只预览）。读：`p_peek16/8/32(mirror+off)`；写：填 `G_BLOCK`
   （`0x0613B0E0`）→ `p_call(0x04270043)` `level=2` → 固件自己的 case 体 → **回读同一个字段**校验。
   **没有一处直接写字段**：位域由固件的 `bfi` 读-改-写；但“邻位一位不动”不是 6/6 都验过
   （`0x8D` 写 bit26 会把整字改成 `eep_fix` 的值，见 redteam 位域审计）。写失败就显示回读的真值，
   不假装成功。`0x1A` ISO Limit 有**单调闸门**：单发按设计不写；`L1A2STEP=1` 时先单字节 poke
   `0x0613B717=0x2B` 再提交，两份副本都回读一致才算成功。
5. **按键静音**（`MUTEKEY`）：`0` 关；`1` 把按键发布入口 `0x041B4EE4` 改成 `movs r0,#1; bx lr`
   （相机不再在每次按键时停帧）；`2` 选择性——只吞 ↑↓←→/SET/BACK，保留快门、AE-LOCK、电源。
6. **关叠层**（`OSDOFF=1`）：清 LCD 可见性字的 `v[8]`（`+0x1CC` bit0）。`v[7]` 是我们自己的帧，
   **碰它必黑屏**。
7. **实时 LUT**（navv13/14）：钩 `0x0403F31E` 这一条 `bl` 调用点（**不钩函数入口**），把 729 个节点
   按 NOVA 的 8 子格序打包成 **2916 B**，写进 GX9 的 LUT section（`image+0x14E4`），flags `0x07`、
   mode 7；`LUTHOOK=1` 时每次固件 push 都 relay 到固件自己的 `0x0403E990`。`LUTPROBE=1 LUTHOOK=0` 是零写探针。
8. **UI 任务队列**（navv12/14）：`UIHOOK=1 UIQ=1` 时页 0/9 的 level-2 提交排进相机自己的 UI 任务，
   用 `ui_wake` 投 `{0xC1,0xE8,0xE8004,0,0}`（固件 `0x03F6D638` 合成的块），1500 ms 超时失败；
   失败显示回读真值，不假装成功。
9. **所有代码写都走 SMP 门**（navv7 起）：`IRQ_LOCK → 写 → 跨核 I-cache 广播`（19 条指令），
   不再假设“另一个核没在执行这段”。

> **基线固件**：官方 **Ver.1.5**（2020-07-21），下载包 `GX9__V15.zip` 100,196,752 B，
> 解出的 `GX9__V15.bin` 102,538,240 B，sha256 `c08354c9…b801`；
> 头部版本字 `0x0151`（BCD，读作 1.5.1，社区也常说 “1.51”）。本项目所有改动都相对这个镜像。

## 放到相机上

> **第一次上机，先跑零写卡，再跑全功能卡：**
> `GX9卡-探针v3-安全` → `GX9卡-设置读取` → `GX9卡-navv14-LUT探针` → `GX9卡-navv14-全功能`。
> 前三张只读/零写，最后一张才可能改相机（也只写 RAM）。为什么是这个顺序、每张看哪几行日志，
> 见下一节「一次飞行能验证什么」。

1. 构建：`sh port/gx9/navv14/build_navv14.sh`，得到 `out/GX9LDR_NAVV14.BIN`
   （238,820 B，702 条断言全过）。改名为 `GX9LDR.BIN`，连同 `artifacts/NOVALANG_NAVV9.BIN`
   （75,008 B，改名为 `NOVALANG.BIN`）和一份 `NOVAHOLD.CFG` 放到卡根。
   两张成品卡也可以直接用 `python port/gx9/navv14/mk_cards_navv14.py --force` 生成
   （全功能 / LUT探针）。
2. 相机开机 → 插卡 → 约 5–8 秒后屏幕换成 NOVA 菜单。
3. **↑/↓** 选行，**MENU/SET** 进编辑、再按一次确认，**Fn2** / **AF-AE LOCK** 退出，**←/→** 翻页。
4. 取卡 / 关机即退出载荷；`HOLD` 超时也会自己释放并回到取景。

> CFG 必须 ≤ 512 字节（固件会静默截断），文件名用 8.3。各载荷的 CFG 文件名不同
> （`NOVAHOLD.CFG` / `NAVSET.CFG`），**不要改名**。`OSDOFF` / `MUTEKEY` / `UIHOOK` / `UIQ` /
> `LUTHOOK` / `LUTPROBE` / `L1A2STEP` 默认都是 0；要试就一次只开一个。`REAL` / `P9REAL` 默认 1。
>
> **同一个开机里不要换版本**：先跑过 navv13/14 再插更早的卡，旧版会在主钩子 install 处
> fail-closed `REFUSE`（不写任何字节）。换版本先关机重启（RAM 清空）。

## 一次飞行能验证什么

“一次飞行”= 插一张卡、按几步、取卡把日志拷回来。四张卡的分工是固定的：**前三张只读/零写，
回答“这台机器现在是什么样”；第四张才回答“我们真的能改它吗”。**

| 顺序 | 卡（载荷） | 它验证什么 | 判据（日志 / 屏幕） |
|---|---|---|---|
| ① | `GX9卡-探针v3-安全`（navprobe3，`MYMENU=0`） | 机器是干净的：四个补丁站点都是原值，My Menu 列表全空，页 0 行表和“固件会重建 My Menu”的调用边都在 | `presitcode=…:0` ×4；`mylist=FFFF/…(23)`；`mybuild=… ok=1`；卡上只多一个 `NOVAHOLD.LOG` |
| ② | `GX9卡-设置读取`（navset，`L2SET=0`） | 固件自己的 level-0 读通道能被接住；页 0 行表形状对 | `[set] rdsum n=3 level1=3 valnz=0 ok=3`；`row i=0 id=000C st=4 ty=1 sub=05EB0E98 nv=4`；没有 `l2write`，`done=1 l2set=0` |
| ③ | `GX9卡-navv14-LUT探针`（navv14，`LUTPROBE=1 LUTHOOK=0 UIHOOK=0 UIQ=0`） | LUT 的站点/表/菜单三件事能在不改画面的前提下装起来；相机不黑屏、不重启 | 探针只读；`LUT On/Off` 可进改值态但不装钩；判据见卡内 `怎么用.txt` 与 `reports/navv13-2026-12-09.md` §5 |
| ④ | `GX9卡-navv14-全功能`（navv14，`REAL=1 P9REAL=1 UIHOOK=1 UIQ=1 LUTHOOK=1`） | 页 0 真读真写、页 9 真读、LUT 真生效、13 页翻页、静音 / SMP / 自校验；顺带看 664 B 侧写审计字段 `p9side=` / `p0x=` / `p9x=` | 进相机页 0：`p0rd n=24 map=21 unk=3 none=8`；光标停 `Aspect Ratio` → SET → ↓（4:3→3:2）→ SET：屏幕变 3:2，`p0wr id=000C v=0200 back=0200 ok=1`；退出后相机自己的菜单里也是 3:2。LUT：`LUT On/Off` 选 ON，画面应变化，日志有 `lut=` 段 |

**① 探针v3-安全（只读）**

- 不接管屏幕、不钩任何函数、不写一个字节；插卡后约 5–6 秒跑完，屏幕保持原样。
- 四样东西：补丁站点 `presitcode` 必须全是 `0`；`mylist` 23 项全是 `FFFF`；`p15` 是 23 个槽 + 活行
  `F7 00 04 01`；`mybuild=0413E9D2:0120F9F77AFE … ok=1`。
- 判据不对的含义：`presitcode` 有 `1` 说明**上一趟的补丁字活过了断电**（不该发生，先别飞第二张）；
  有 `2` 说明固件不是我们分析的那版。`mybuild ok=0` 说明“写 2 字节让固件自己拷行”的模型要重查。
- 日志用 `python port/gx9/navprobe3/parse_dump.py NOVAHOLD.LOG` 解析。

**② 设置读取（只读）**

- 用固件自己的 level-0 通道读三次，**一次 level-1 / level-2 都不调**，也不接管屏幕。
- 判据：三次读都以 `level=1` 收尾（`rdsum n=3 level1=3`），行表 32 行 + `0xFFFF` 终止，
  第 0 行是 `0C 00 04 01 98 0E EB 05`。
- **`val=0000` 是预期，不是失败**：level-0 写的是 `G_ITEM`（选中行），不是 `G_VAL`。
  `item_after=000C` 才是“读通了”的结构性证据。
- 如果三条读没有以 `level=1` 收尾：先看 `SETTLE`（默认 3000 ms）是不是太短、相机是不是在
  日志写完前重启了；日志是分步落盘的，重启前的部分还在卡上。
- 这一张证明的是“固件的读路径认我们”；它不证明写。

**③ LUT探针（零写）**

- 同一份 navv14 BIN，只把 `LUTPROBE=1`、`LUTHOOK=0`、`UIHOOK=0`、`UIQ=0`。只装 LUT 站点检查，
  不执行 relay、不改画面；第一次上机先跑它，确认相机能正常取景、翻页、LUT 菜单能进。
- 如果探针卡都黑屏/重启：不要插全功能卡，先按 `reports/recovery.md` 处理。

**④ navv14-全功能（唯一会改相机的一张，且只写 RAM）**

- 先看 `p0rd n=24 map=21 unk=3 none=8`：24 行读到真值，21 行能对上值表，3 行只能显示 `?`，
  8 行本来就没有字段。
- 再试一行写：`Aspect Ratio` → SET → ↓ → SET。屏幕应显示 3:2；日志出现
  `p0wr id=000C v=0200 back=0200 ok=1`；卡上出现 `NAVW14.LOG`（每次真写或 level-1 之后立刻落盘，
  断电也留得住）。**真正算数的判据是退出后进相机自己的菜单**：那里也应该是 3:2。
- 失败长这样：`p0wr … ok=0 why=back`，屏幕回到**回读到的真值**，提示条写“未生效”。这不是 bug，
  是设计——写不进去的行本来就该这样显示。
- **664 B 侧写审计**：每次 `p0_call` / `p9_call` 前后各快照 `0x03EAF000..+0x664` 与它的 RAM 镜像
  `0x0613B518..+0x664`；日志 `p9side=<计数> <地址:旧:新;…>`（最多列 16 项），以及 `p0x=` / `p9x=`
  表示“本页还有几行也被改了”。非 0 时屏幕提示 **“Other rows changed: reboot”**——只有断电才能
  复原 RAM 镜像。
- 同一趟还能看：翻到相机页 2/3/9 不黑屏不重启；按方向键时对焦点网格消失（`OSDOFF=1`）；
  按键不卡、快门和电源键仍有效（`MUTEKEY=2`）；日志里有 `smpsync=` / `smpbit=` / `seal=0`。

**一次飞行不能证明什么**

- 不能证明页 0/页 9 的写在真机上一定成功（离线证的是“固件字节里有这条路径”）。
- 不能证明 level-1 的屏幕交接时序安全（相机原生界面是否马上可见、释放冻结帧是否安全）。
- 不能证明 SMP 广播在真机双核下真的生效——日志里的 `smpsync` / `smpbit` 只是“我们确实广播了”的计数。
- 不能证明“断电后设置一定回到原样”：载荷只写 RAM，但固件是否把设置块自行落盘**未验证**。
- 不能证明 LUT 在 GX9 真机上的颜色正确：第三方有 JPEG 证据，我们只有字节级/unicorn 级证据。

## 仓库结构

```
port/gx9/            载荷与工具（C + ARM 汇编 + Python 测试）
  novahold/          英文菜单载荷（基线）
  navv2/ … navv5/    改值+持久化 / 多页+强调色 / 6 页+OSDOFF / 按键静音
  navv6/ navv7/ navv8/  9 页菜单+自校验 / SMP+选择性静音 / UX 修复
  navv9/             产品版（navv7 的 SMP + navv8 的界面）
  navv10/            相机页 0 真读真写（生成式字段表 + 466 条断言）
  navv11/            相机页 9 真读真写 + 相机页 2/3 降级（636 条新增断言）
  navv12/            UI 任务队列（571 条新增断言）
  navv13/            实时 3D LUT（493 条断言；packer 与 NOVA 逐字节对拍）
  navv14/            navv13 + 页 0 回读修复 + 红队 P0/P1（702 条断言）
  navsub/            合成 sub 值表实验（202 条断言，非产品链）
  navprobe*/ navset/ 只读探针 / level-2 设置读写判决载荷
  nandbak/           出厂分区只读备份
  hookdraw/          诊断载荷（冻结 / 损坏定位 / 按键捕获）
  navlib/            菜单库（值存储、页面定义）
  nova_ui/           NOVA 界面移植 + 中文语言包
  cjk/               语言包打包器（mklang.py）
kit/                 固件容器工具（解密 / 重建 / 调用者扫描）+ 载荷封尾
tests/               跨模块测试（卡包端到端、文档数字一致性）
reports/             技术报告（固件地图、L2 提交、页 0/9 映射、红队、救回手册…）
docs/                文档索引 + 能力矩阵 + 质量方法（`docs/QUALITY.md`）
artifacts/           已发布的载荷 + 语言包 + 示例 CFG
verify_all.sh        一条命令跑全部门禁
```

`docs/CAPABILITY-MATRIX.md` 不是手写的：`python docs/gen_capability.py` 从
`out/page0-map/items.json`、`port/gx9/navv10/README.md` 和 `nav_pages_v8.c` 生成，
五个来源（含 `artifacts/GX9LDR_NAVV14.BIN` 与 navv14 报告的尺寸/哈希/断言数）交叉核对不过就拒绝出文件。
它需要工作区里的 `out/page0-map/items.json`（仓库副本不含 `out/`）。

## 构建与验证

依赖：clang（ARM 目标）、Python 3、`unicorn` / `capstone`（纯离线断言）。

```sh
sh verify_all.sh                                    # 30 道门禁（28 项期望 PASS + 2 项 KNOWN）
sh port/gx9/navv14/build_navv14.sh                  # 只构建 navv14（702 条断言）
sh port/gx9/navv13/build_navv13.sh                  # 只构建 navv13（493 条断言）
python port/gx9/hookdraw/test_hookdraw_keycap.py    # 按键捕获 12 条断言
```

当前：**30 道门禁**（17 道构建 + 11 道独立测试 + 2 道台账/回归；其中 `todo_gate` 与 `run_checks`
按设计以退出码 1 记 KNOWN）。navv12 新增 571 条、navv13 合计 493 条、navv14 自有 702 条；
navsub 202 条。所有数字都能在对应 `build_*.sh` 的输出和 `reports/` 里找到。

## 安全设计

- **只写 RAM**：载荷没有任何 flash 写入路径；`0x70` 写命令与 `0x40000000` 地址是红线。
- **失败必返回**：loader stub 三条失败分支全部落到同一出口，尾调用原函数；载荷自校验失败也直接返回。
- **改动可对账**：闪存只差 189 B / 4 处，其中只有 5 B 改语义，有逐字节 diff 报告可核对。
- **静音只动 4 字节**：`MUTEKEY=1/2` 只写按键入口那 4 个字节，站点不是预期字节（换了固件版本）
  就一个字节都不写；退出时只恢复自己的那 4 字节。
- **真写失败就说实话**：写完必回读；回读不等于请求值就显示回读的真值 +“未生效”，不重试、不假装。
- **侧写看得见**：每次固件调用前后快照 2×664 B 设置块，静默改动的字节进日志；别的行变了会在
  屏幕上提示重启（navv14）。
- **测试不吞异常**：navv14 起 `Fw.run()` 遇到 `UcError` 直接 abort 整个套件，不再把异常当返回值。
- **校验不过就放行**：显示钩子在几何/字节校验失败时立即放行，不当场“猜”。
- **可卸载**：刷回官方固件包即清除全部改动（`reports/recovery.md` §4）。

## 我们与另一条技术路线的关系

同一台机器上还有一条独立路线 [`FuchaZ/gx9-firmware-lab`](https://github.com/FuchaZ/gx9-firmware-lab)
（热插卡 + 自建签名链），我们走卡载荷；两边的地址和字节结论交叉核对过，没有冲突。

- **借用**（都自己复核过）：① 把按键发布者入口 `0x041B4EE4` 改成 `movs r0,#1; bx lr`，相机就
  收不到键——这就是 navv5/navv9 的 `MUTEKEY`（`verify_sites.py` 22/22 PASS）；② AVIO 输出路径与
  结构确实存在。
- **纠正**（旧说法已撤回）：不要替换函数入口（这是通用风险，需要重放序言；不是“他们毁机的根因”）；
  LUT 槽是否激活要看 `avio+0x138` / channel，不是 `table[0]==0` 的通用门。
- **LUT packer 对拍**：我们的 packer 与 `repo/developer/src/lut3d.c` 的 `lut3d_pack()` **逐字节相同**
  （6 组表 × 2916 B），验证方式是**跨 packer 对拍**——同一张 729×3 源表分别喂给两家 packer、
  比 2916 B 输出，而不是拿打包后的 729×4 去比打包前的 729×3。
- **727/729 撤回**：旧说法“第三方轴主序 727/729 个节点不同”是**比错了阶段**（打包后 vs 打包前）。
  对方 `cube2novaluts.py` 的源序与 NOVA `cube.c:87` 的 `node_rgb()` 一致（`(iy*9+icb)*9+icr`）；
  我们已在公开 issue 更正，`test_lut3d_pack.py` 里的稻草人断言也已删除。
- **详情**：[`reports/fuchaz-latest-2026-12-09.md`](reports/fuchaz-latest-2026-12-09.md)、
  [`reports/navv13-2026-12-09.md`](reports/navv13-2026-12-09.md) §2、
  [`reports/reply6-to-them-2026-12-09.md`](reports/reply6-to-them-2026-12-09.md)。
  `reports/adopt-or-avoid-2026-12-09.md` 里旧的“规避”两条已撤回，仅作历史。

## ⚠️ 已知限制（务必先读）

这份移植的定位是“**界面接管 + 一部分真的能改的相机设置**”。真话表见
[`docs/CAPABILITY-MATRIX.md`](docs/CAPABILITY-MATRIX.md)（每一行能不能真读、真写都列着）。

| 项 | 真实行为 |
|---|---|
| **相机页 9 的 16 次真实提交** | ⚠️ 在 unicorn 里只有 **8 次能跑完**（另 8 次因 MMIO 读 / 非法指令 abort）。**“16/16 闭环”已撤回，实际是 8/8 闭环**（闭环 = 跑完且回读一致）。8 个 abort 里含 `0x007B`、`0x005B`、`0x0025`、`0x0007`，所以 664 B 侧写审计只能取 abort 前已落盘的部分 |
| **664 B `eep_fix` 整块回灌** | ⚠️ 部分行提交会让固件把 `0x03EAF000..+0x664` 整块回灌 RAM 镜像 `0x0613B518`，静默改动用户没碰过的字段：`0x007B=1` 改 **10 B**（eep 1 + mirror 9），`0x002A=1` 改 **21 B**（eep 7 + mirror 14）。navv14 会把这些记进 `p9side=` / `p0x=` / `p9x=` 并提示重启，但**未上真机**；红队在真机 dump 上量到 33–35 B 非原值，与模拟器的 10/21 B 数字不能互搬（模拟器在 UI 收尾处 abort），机制同源 |
| **`0x0007`（Stabilizer）** | ⚠️ 行 `state=2`（相机自己灰显），**不计入“可写”**。虽然 level-2 真会存（`eep+0x6A`），但按相机可选口径它只是“强制写”的那一行，**页 0 和相机页 9 都不计入“可写”** |
| **相机页 0 写路径 22 行** | ✅（离线）22 条写路径；按“可写”口径 **21 行**（`0x0007` 不计）。回读修正涉及 `0x07` / `0x36` / `0x7C`（`0x7C` 是 GATE 行，不在 22 条里）：`eep+0x6A` / `eep+0x84` bit19 / `eep+0x88` bit9；`0x1A` 是单调闸门（单发不写，`L1A2STEP=1` 两步可写）。**全部未上真机** |
| **`0x7C` 4K PHOTO** | ⚠️ 回读已改真（`eep+0x88` bit9），但 `sub=0` 闸门仍在：SET **打开相机原生界面**，不是提交一行。`navsub` 只离线证明“合成 24 B sub 表能让闸门放行”，未上机 |
| **相机页 9 真读 / 写** | ✅（离线）17 行真读、16 条写路径；`0x0008` 有字段但 `sub==0` → `?` 只读；4 个 `sub==0` + 2 个 no-op 共 6 行走 level-1。**未上真机** |
| **页 0 里的 8 个无字段行 / 9 个 `sub==0` 行** | ⚠️ 8 行显示 `?` + 行尾 `*`；9 行 SET 走 level-1 打开原生界面（`P0L1=1` 会解除冻结把屏幕交还相机）。**交接时序未证实**，不回来就 Fn2 / 关机 |
| **navv11 追加的相机页 2/3（53 行）** | ⚠️ **只预览**：行尾 `*` + help“仅预览”，确认只改我们自己的 `.bss`，不写卡、不改相机；`P23L1=1` 时 SET 只发 level-1 打开原生界面 |
| **NOVA 页 2–9（43 行）** | ⚠️ **只改显示**，不写卡、不改相机；行尾 `*` + “仅预览”help |
| 语言行（页 1 第 1 行） | ⚠️ **只记录，不切换界面**（卡上语言包只有中文） |
| 页 1 的另外 3 行 | ✅（真机，navv3）写 `NOVAUI.CFG`（我们的设置）；强调色立即变色 |
| navv12 UI 队列（`UIHOOK=1 UIQ=1`） | ⚠️ offline only：UI 任务里跑 level-2 的完全安全性、1500 ms 超时行为都**未上真机**；卡顿时先把 `UIHOOK` 设 0 |
| navv13/14 LUT | ⚠️ 未上真机：`0x0403F31E` 单点钩在 GX9 1.5 上的实际效果、8 个奇偶子格角序（GX80 验证）都只有离线/第三方证据；三行 LUT 菜单字符串**不在语言包里**，中文 UI 下回落英文；`LUT strength` 只预览 |
| 版本切换 | ⚠️ navv11/12 的 `slot_is_our_stub()` 不认 navv13 在槽里的 8 B 跳板：**先跑过 navv13/14 再插旧卡会 fail-closed `REFUSE`**（不写任何字节）；换版本先关机重启 |
| 改值态 | ✅（离线逐像素）navv8 起有黄色边框 + `>` 光标 + 提示条 |
| 4 个 GX9 新增 id | ⚠️ `0x5B` / `0x90` / `0x8D` / `0x85` 没有名字；显示原始码，**不猜** |
| 断电是否复原 | ⚠️ **未验证**：载荷不写 flash，但设置块在 RAM，固件可能自行落盘（按可能持久化对待） |
| 真机覆盖 | ⚠️ **navv4 及之后的所有版本都没上过真机**；`OSDOFF`、`MUTEKEY`、SMP、页 0/9 读写、UI 队列、LUT 全部只有离线证据 |

> 旧文档里写的“页 1–5 只改显示”是 6 页时代的范围。navv6 起内容页已经扩到 8 页，
> 现在准确的说法是“NOVA 页 2–9（43 行）只改显示”；页 1 的 3 行写我们自己的 `NOVAUI.CFG`。

## 红队与自我纠错

2026-12-09 有两轮独立红队。他们不看我写的摘要，只认字节、日志和复算脚本；下面是**被推翻的说法**，
不是成绩单。每条都保留“原说法 → 实际 → 现状”，因为删掉错误比假装没说过更有用。

| # | 我们原来的说法 | 实际是什么 | 结论现状 |
|---|---|---|---|
| 1 | “`0x07` / `0x36` / `0x7C` 写不进去，离线证不了” | `0x07` / `0x36` **写成功了**，我们回读的是固件从存储值派生的字段：`0x07` 真值在 `eep+0x6A`（`mirror+0x38F2` 是 `1→4 / 2→5` 的生效码）、`0x36` 在 `eep+0x84` bit19；`0x7C` 的回读同样应看 `eep+0x88` bit9，但它的 `sub=0` 闸门仍在，SET 仍开原生屏 | navv14 把回读判据改到存储字段，派生值降级为 `eff=`；`0x7C` 仍不是可提交行；**都未上真机** |
| 2 | “`0x1A` 单发失败是 bug / 外设读导致写不进” | 是**单调闸门**：只有当前值 ≥ 请求值才写。11 份 dump 的当前值都是 `0x08`，8 个合法值全大于它，所以单发按设计不写 | navv14 单发报 `ok=0 why=monotonic` + “Clear ISO limit first”；`L1A2STEP=1` 时先单字节 poke `0x0613B717=0x2B` 再提交，双副本回读一致才算成功 |
| 3 | “`0x205C` 是 LUT 段” | `0x205C = 0x14E4 + 0xB78`，是紧邻 LUT 段的**另一块**；LUT section 指针就是 `image+0x14E4` | 已更正；`lut-debug` / `muyky-audit` 都按 `0x14E4` 重写 |
| 4 | “两个 packer 节点序不一致，727/729 个节点不同” | **比错了阶段**：拿打包后的 729×4 与打包前的 729×3 源序比。对方 `cube2novaluts.py` 的源序与 NOVA `cube.c:87 node_rgb()` 一致；我们的 packer 与 `repo/developer/src/lut3d.c` **逐字节相同（2916 B × 6 组表）**，验证方式是跨 packer 对拍 | 已对外撤回；`test_lut3d_pack.py` 的稻草人断言删除，只留站得住的四条 |
| 5 | “我们在自己的载荷上踩过 SMP I-cache 事故” | **不实**：我们在真机上没装过 navv7+ 的钩子；那是**静态审计 + 第三方经历**，不是我们的真机事故 | 已对外更正；结论（只本核失效 → 必须跨核广播）不变，修复在 navv7+，**尚未上机** |
| 6 | “相机页 0 / 9 16/16 端到端闭环” | 16 次真固件调用在 unicorn 里**全部在 handler 返回前 abort**，测试的 `Fw.run()` 把 `UcError` 吞成了返回值。映射两个 MMIO 页后：8/16 跑完、8/16 仍 abort；跑完的 8/8 回读一致 | **“16/16”撤回，改为“8 跑完 / 8 abort / 8 闭环”**；navv14 让 abort 变致命 |
| 7 | “`0x7C` 已经能真写了” | 只修了**回读**；`sub=0` 闸门还在，SET 仍打开相机原生屏，不是可提交行 | 已更正；`navsub` 只离线证明“合成 sub 表能让闸门放行”，未上机 |
| 8 | “LUT 不是我们的需求，可以不做” | **错**：NOVA 的 Looks / Film 全建在 3D LUT 上，不做 LUT 就没有完整的 NOVA 菜单 | 已采纳；navv13 做成实时 LUT（钩单条 `bl` 调用点，不钩函数入口） |
| 9 | “`flags 0x05` 是对方颜色不对的根因，必须改 `0x07`” | bit1 是真实控制位（A 级），但“0x05 只出色度、0x07 完整”来自上游文档/第三方；上游代码自己写 `0x05`，Muyky 在 GX9 实机说 `0x05` 完整生效——**我们把他的证据引反了**，因果未定 | 已更正：`0x07` 是方向不是已证根因；先做纯亮度 A/B，再改生产 flags |

> 红队的完整报告：[`reports/redteam-navv11-2026-12-09.md`](reports/redteam-navv11-2026-12-09.md)
> （navv11 的 P0/P1/P2）、[`reports/redteam-claims-2026-12-09.md`](reports/redteam-claims-2026-12-09.md)
> （27 处过度表述，6 处 P0）。处置结果见 `CHANGELOG.md` 的 12-09 深夜段。

## 兼容与许可

- 目标机型：**DC-GX9（国行实测）**；同代 GX 系可能适用但**未验证**。
- 界面层来自 [NOVA](https://github.com/frxncyyy/nova)（Commons Clause），移植代码与产物
  **沿用同一许可**，见 [`LICENSE-NOVA.md`](LICENSE-NOVA.md)。**禁止商业售卖**。
- 仓库**不包含**官方固件镜像、固件解密密钥或 EEPROM/内存转储。

---

# English

This project takes over the camera's own display (864×480 panel, 1:1, no scaling) with the
[NOVA](https://github.com/frxncyyy/nova) UI: Chinese localization, row navigation, value editing
that persists, accent colours, key mute, and switching the camera's OSD overlay off. The navv14
build also includes **real read/write of camera page 0 (navv10) and page 9 (navv11)** (writes go
through the firmware's own level-2 commit path and are read back), a queue that runs commits inside
the camera's own UI task (navv12), and a **real-time 3D LUT** (navv13).

The payload has **no flash-write path**: code is read from the SD card into RAM, and the RAM image
is gone after power-off. Whether the camera firmware itself persists the settings block to NVM is
**unverified** (see "Known limitations"); do not treat "pull the battery" as a rollback guarantee.

## What works

The current payload is **`navv14`**. The two tables below split the state as of **2026-12-10**;
anything that has not been on the camera stays in the second table — green offline gates are not a
hardware pass.

**Verified on hardware (8)**

| Capability | Status |
|---|---|
| One-time flash + card payload load (≈5–8 s after insertion) | ✅ |
| Full-screen takeover (864×480, right 144 px filled) | ✅ |
| Full-screen Chinese UI (seen on hardware; the "0-pixel diff" is an offline oracle against the payload framebuffer, not a screen capture) | ✅ |
| 8 keys measured (↑ ↓ ← → / MENU-SET / Fn2 / AF-AE / PLAYBACK) | ✅ mask per key |
| ↑/↓ select, SET edits, Fn2 exits back to the firmware | ✅ |
| 4-page paging (←/→) | ✅ (navv3's 4 pages; the 9-page menu never ran) |
| Accent colour actually repaints | ✅ by eye + log |
| Edit + write: `NOVAUI.CFG` appears on the card | ✅ file seen on hardware (re-read after re-insertion not re-tested) |

**Not yet verified on hardware (everything else)**

Nothing from navv4 onward has ever been on a camera. These are the rows users most often mistake for
already-verified:

| Capability | State |
|---|---|
| 9-page / 47-row / 147-value menu (since navv6) | all offline assertions green; only 4 pages ever ran |
| navv4's two defect fixes / `OSDOFF=1` / `MUTEKEY=1/2` | offline green; never tried on hardware |
| SMP cross-core I-cache broadcast (navv7 / navv9) | offline; watch `smpsync=` / `smpbit=` on hardware |
| Payload self-check (`GX9S` 40 B trailer + CRC32) and P0 hook recovery (navv9) | offline; never tried on hardware |
| **Camera page 0: real read, 24 rows** | 24/24 match the hardware dump offline (21 map to a value table, 3 show `?`); not seen on hardware |
| **Camera page 0: 22 write paths** (21 counted writable; `0x0007` state=2 excluded) | proven against real firmware bytes offline; `0x1A` needs `L1A2STEP=1`; not tried on hardware |
| **Camera page 9: 17 read / 16 write paths** | offline 8/8 closure (8 of 16 submissions complete; 8 abort); not tried on hardware |
| navv12 UI-task queue (`UIHOOK=1 UIQ=1`) | 571 offline assertions; not tried on hardware |
| navv13/14 real-time 3D LUT (`LUTHOOK=1` / `LUTPROBE=1`) | offline; the first hardware run must be the `LUT probe` card |
| navv14 664 B side-write audit / pixel-guard retry | offline; not tried on hardware |
| navsub (synthetic `sub` table experiment) | 202 offline assertions; not a product build, never on hardware |

## Payload lineage

```
novahold → navv2 → navv3 → navv4 → navv5 → navv6 → navv9 → navv10 (page-0 read/write)
         → navv11 (page 9) → navv12 (UI task queue) → navv13 (real-time LUT)
         → navv14 (full feature set + three-row readback fix + red-team P0/P1)
```

| Payload | Added over the previous one | Artefact |
|---|---|---|
| `novahold` | English baseline: frozen presentation + NOVA UI (a Chinese variant `NOVAHOLD_ZH` followed) | `artifacts/GX9LDR_NOVAHOLD_ZH.BIN` 196,404 B / `7a5a43b3…` |
| `navv2` | value editing + persistence (`NOVAUI.CFG`) | 201,172 B / `32310fd3…` |
| `navv3` | 4 pages + accent colour | 204,448 B / `d8b45b77…` |
| `navv4` | 6 pages / 28 rows / 121 values; `OSDOFF`; fixes paging-while-editing and the first-save default | 207,792 B / `c73e051c…` |
| `navv5` | `MUTEKEY=1` (mute the camera's key publisher) | 208,780 B / `aeba46c0…` |
| `navv6` | 9 pages / 47 rows / 147 values; read-only Language row; `GX9S` self-check trailer + CRC32 | 211,008 B / `3deaf5a6…` (build output, not published in the repo) |
| `navv7` (branch) | SMP cross-core I-cache broadcast + `MUTEKEY=2` selective mute | 213,496 B / `a279e128…` |
| `navv8` (branch) | six UX fixes (`*` preview mark, visible edit mode, no fake clock/keys…) | 211,952 B / `e539a16c…` |
| `navv9` | **product build**: navv7's SMP + navv8's UI merged | 214,440 B / `1df755df…` |
| `navv10` | navv9 + camera page-0 real read/write (the `Camera` page) | 221,448 B / `8a390f05…` |
| `navv11` | + camera page 9 real read/write (17 read / 16 write paths); camera pages 2/3 explicitly downgraded to preview-only | 229,840 B / `08d1b7c0…` |
| `navv12` | + UI-task queue (`ui_wake` / `UIHOOK` / `UIQ`): level-2 commits can run in the camera's own UI task | 232,736 B / `f575485f…` |
| `navv13` | + real-time 3D LUT: single-site hook at `0x0403F31E`, 729 nodes → 2916 B section, flags `0x07`, mode 7 | 236,668 B / `d5100dfe…` |
| `navv14` | navv13 + page-0 readback fixes (`0x07`/`0x36`/`0x7C`) + `0x1A` monotonic gate + red-team P0/P1 (664 B side-write audit, fatal aborts, pixel-guard retry) | **238,820 B / `146fdc99…`** |

> `navv7` / `navv8` are two parallel branches off navv6, not replacements for it; navv9 merges both.
> `navsub` is a standalone experiment (9,712 B / `88cbc4d0…`, 202 assertions) testing whether a
> synthetic `sub` table can get `0x7C` through the level-2 gate; it is **not** in the product chain.

## How it works

```
SD card                    flash (one-time flash)                  RAM
┌──────────────┐   ┌─────────────────────────────┐   ┌────────────────────┐
│ GX9LDR.BIN   │   │ 0x0407D030 was: bl 0x0407C8EE│   │ 0x00A13000 payload  │
│ (NOVA + menu)│   │          now: bl 0x03E9F000 │   │                    │
└──────────────┘   │ 0x03E9F000  152 B stub:     │   │                    │
                   │  fs_open→fs_read→check magic│   │                    │
                   │  →cache flush→blx payload   │   │                    │
                   └─────────────────────────────┘   └────────────────────┘
                                  ↑ runs from the firmware's own card-mount callback
```

1. **One-time**: flash a self-built firmware package that changes a single `bl` at `0x0407D030`
   to point at our 152 B stub. The whole image differs from stock Ver.1.5 by **4 places / 189 B**,
   but only **5 B are semantic** — the 4-byte `bl` plus a 1-byte version stamp; the other 184 B
   sit in holes that are all `FF` in the stock image and overwrite nothing. Rollback is flashing
   the official 1.51 from a card (the firmware-side version gate is statically proven to be a no-op).
2. **Every card insertion**: the card-mount callback enters the stub, which reads `GX9LDR.BIN`,
   checks the `GXLD` magic, and the payload entry then verifies the 40-byte `GX9S` trailer
   (length / ABI / firmware / CRC32) before flushing caches and branching in. **Any failure
   falls through to the original function** — the camera behaves exactly as stock.
3. **Display takeover**: the payload hooks the EGL swap funnel at `0x0480A442`, freezes the
   presentation, composites its own frame, and writes back through the caller's `*out`. On exit it
   restores the original 4 bytes and invalidates I-cache.
4. **Menu**: navv9's 9 pages / 47 rows / 147 values; navv10 adds camera page 0 as the `Camera` page;
   navv11 appends camera page 9 (real read/write) and camera pages 2/3 (preview only).
   Read: `p_peek16/8/32(mirror+off)`. Write: fill `G_BLOCK` (`0x0613B0E0`) → `p_call(0x04270043)`
   with `level=2` → the firmware's own case body → **read the field back**. Nothing writes a field
   directly: bitfields go through the firmware's `bfi` read-modify-write; but "neighbours never
   move" is not verified for all six (`0x8D` writing bit26 changes the whole word to the `eep_fix`
   value — see the red-team bitfield audit). A failed write shows the value that came back instead
   of pretending success. `0x1A` ISO Limit has a **monotonic gate**: a single shot does not write
   by design; with `L1A2STEP=1` the payload first pokes one byte `0x0613B717=0x2B`, then commits,
   and both copies must read back equal.
5. **Key mute** (`MUTEKEY`): `0` off; `1` patches the key publisher entry `0x041B4EE4` to
   `movs r0,#1; bx lr` (the camera stops stalling on every key); `2` selective — only
   ↑↓←→/SET/BACK are swallowed, the shutter, AE-LOCK and power keys are kept.
6. **Overlay off** (`OSDOFF=1`): clears `v[8]` of the LCD visibility word (`+0x1CC` bit0).
   `v[7]` is our own frame — **touch it and the screen goes black**.
7. **Real-time LUT** (navv13/14): hooks the single `bl` call site at `0x0403F31E` (**not** a function
   entry), packs 729 nodes in NOVA's 8-sublattice order into **2916 B**, writes them into GX9's LUT
   section (`image+0x14E4`) with flags `0x07` and mode 7; with `LUTHOOK=1` the relay calls the
   firmware's own `0x0403E990` on every push. `LUTPROBE=1 LUTHOOK=0` is a zero-write probe.
8. **UI-task queue** (navv12/14): with `UIHOOK=1 UIQ=1`, page 0/9 level-2 commits are queued into the
   camera's own UI task; `ui_wake` sends `{0xC1,0xE8,0xE8004,0,0}` (the block the firmware builds at
   `0x03F6D638`). A 1500 ms timeout fails honestly and shows the value read back.
9. **Every code write goes through the SMP door** (since navv7): `IRQ_LOCK → write → cross-core
   I-cache broadcast` (19 instructions), instead of assuming the other core is not executing it.

> **Baseline firmware**: official **Ver.1.5** (2020-07-21). The download `GX9__V15.zip` is
> 100,196,752 bytes; the extracted `GX9__V15.bin` is 102,538,240 bytes, sha256 `c08354c9…b801`,
> with header version word `0x0151` (BCD — an internal 1.5.1 stamp, which the community also calls
> "1.51"). Every change here is a delta against that image.

## Putting it on the camera

> **First time on the camera, run the zero-write card first, then the full card**:
> `probe v3 - safe` → `settings read` → `navv14 - LUT probe` → `navv14 - full feature`.
> The first three are read-only / zero-write; only the last may change the camera (RAM only).

1. Build: `sh port/gx9/navv14/build_navv14.sh` → `out/GX9LDR_NAVV14.BIN` (238,820 B, 702 assertions).
   Rename it to `GX9LDR.BIN` and copy it, `artifacts/NOVALANG_NAVV9.BIN` (75,008 B, rename to
   `NOVALANG.BIN`) and a `NOVAHOLD.CFG` to the card root. Ready-made cards can also be produced with
   `python port/gx9/navv14/mk_cards_navv14.py --force` (full / LUT probe).
2. Power on the camera, insert the card — about 5–8 seconds later the screen becomes the NOVA menu.
3. **↑/↓** select a row, **MENU/SET** enters edit and confirms, **Fn2** / **AF-AE LOCK** exits,
   **←/→** flips pages.
4. Eject the card or power off to leave the payload; the `HOLD` timeout also releases and returns
   to the viewfinder.

> The CFG must stay ≤ 512 bytes (the firmware truncates silently). Filenames must be 8.3. Each
> payload has its own CFG name (`NOVAHOLD.CFG` / `NAVSET.CFG`) — **do not rename them**.
> `OSDOFF` / `MUTEKEY` / `UIHOOK` / `UIQ` / `LUTHOOK` / `LUTPROBE` / `L1A2STEP` default to 0;
> change one at a time. `REAL` / `P9REAL` default to 1.
>
> **Do not switch versions in one boot**: after running navv13/14, inserting an older card makes the
> old payload fail-closed `REFUSE` at the main hook install (it writes nothing). Power-cycle first.

## What one flight can verify

A "flight" is one card insertion, a few button presses, and the logs copied back. The four cards
have fixed jobs: **the first three are read-only / zero-write and answer "what is this machine like
right now"; the fourth answers "can we actually change it?"**

| Order | Card (payload) | What it verifies | Criteria (log / screen) |
|---|---|---|---|
| ① | `probe v3 - safe` (navprobe3, `MYMENU=0`) | the machine is clean: all four patch sites are original, the My Menu list is empty, the page-0 row table and the "firmware rebuilds My Menu" call edge exist | `presitcode=…:0` ×4; `mylist=FFFF/…(23)`; `mybuild=… ok=1`; only `NOVAHOLD.LOG` appears on the card |
| ② | `settings read` (navset, `L2SET=0`) | the firmware's own level-0 read channel answers us; the page-0 row table has the expected shape | `[set] rdsum n=3 level1=3 valnz=0 ok=3`; `row i=0 id=000C st=4 ty=1 sub=05EB0E98 nv=4`; no `l2write`, `done=1 l2set=0` |
| ③ | `navv14 - LUT probe` (`LUTPROBE=1 LUTHOOK=0 UIHOOK=0 UIQ=0`) | the LUT hook site/table/menu can be set up without changing the picture; the camera does not black-screen or reboot | probe is read-only; `LUT On/Off` enters edit but does not install the hook; criteria in the card's `怎么用.txt` and `reports/navv13-2026-12-09.md` §5 |
| ④ | `navv14 - full feature` (`REAL=1 P9REAL=1 UIHOOK=1 UIQ=1 LUTHOOK=1`) | page-0 real read/write, page-9 real read, LUT really applies, 13-page paging, mute / SMP / self-check; also watch the 664 B audit fields `p9side=` / `p0x=` / `p9x=` | on camera page 0: `p0rd n=24 map=21 unk=3 none=8`; cursor on `Aspect Ratio` → SET → ↓ (4:3→3:2) → SET: screen shows 3:2, `p0wr id=000C v=0200 back=0200 ok=1`; after exiting, the camera's own menu also says 3:2. LUT: `LUT On/Off` ON should change the picture, log carries a `lut=` section |

**① probe v3 - safe (read-only)**

- Takes over nothing, hooks nothing, writes not a single byte; it finishes ≈5–6 s after insertion
  and the screen stays as it was.
- Four things to check: `presitcode` all `0`; `mylist` 23 × `FFFF`; `p15` is 23 empty slots + the
  active row `F7 00 04 01`; `mybuild=0413E9D2:0120F9F77AFE … ok=1`.
- Bad values mean: a `1` in `presitcode` means **a previous flight's patch word survived a power
  cycle** (should not happen — stop and investigate before card ②); a `2` means the firmware is not
  the version we analysed. `mybuild ok=0` means the "write 2 bytes, let the firmware copy the row"
  model needs re-checking.
- Parse with `python port/gx9/navprobe3/parse_dump.py NOVAHOLD.LOG`.

**② settings read (read-only)**

- Calls the firmware's level-0 channel three times, **without a single level-1 / level-2 call**, and
  does not take over the screen.
- Criteria: all three reads end with `level=1` (`rdsum n=3 level1=3`), the row table is 32 rows +
  `0xFFFF`, row 0 is `0C 00 04 01 98 0E EB 05`.
- **`val=0000` is expected, not a failure**: level-0 writes `G_ITEM` (the selected row), not
  `G_VAL`. `item_after=000C` is the structural proof that the read path answered.
- If the three reads do not end in `level=1`: check whether `SETTLE` (default 3000 ms) is too
  short, or whether the camera rebooted before the log was written; the log is flushed step by step.

**③ LUT probe (zero-write)**

- Same navv14 BIN with only `LUTPROBE=1`, `LUTHOOK=0`, `UIHOOK=0`, `UIQ=0`. It checks the LUT site
  and table without running the relay or changing the picture. Run this first on hardware; confirm
  the camera still frames, pages, and enters the LUT menu.
- If even the probe card black-screens or reboots, do not insert the full card; follow
  `reports/recovery.md`.

**④ navv14 - full feature (the only card that may change the camera, and only in RAM)**

- First look for `p0rd n=24 map=21 unk=3 none=8`: 24 rows read real values, 21 map to a value
  table, 3 can only show `?`, 8 have no field at all.
- Then try one write: `Aspect Ratio` → SET → ↓ → SET. The screen should show 3:2; the log should
  contain `p0wr id=000C v=0200 back=0200 ok=1`; `NAVW14.LOG` appears on the card. **The criterion
  that really counts is the camera's own menu after exiting** — it should say 3:2 too.
- A failure looks like `p0wr … ok=0 why=back`: the row shows the **value read back**, and the hint
  row says it did not take. That is by design — rows that cannot be written must say so.
- **664 B side-write audit**: before and after every `p0_call` / `p9_call`, the payload snapshots
  `0x03EAF000..+0x664` and its RAM mirror `0x0613B518..+0x664`; the log line `p9side=<count>
  <addr:old:new;…>` lists at most 16 items, and `p0x=` / `p9x=` count how many other rows also
  changed. If non-zero, the hint row says **"Other rows changed: reboot"** — only a power cycle
  restores the RAM mirror.
- The same flight also checks: paging to camera pages 2/3/9 without a black screen or reboot; the AF
  grid disappearing while pressing a direction key (`OSDOFF=1`); keys not stalling while shutter and
  power still work (`MUTEKEY=2`); `smpsync=` / `smpbit=` / `seal=0` in the log.

**What one flight cannot prove**

- That page 0/9 writes really succeed on hardware (offline only proves the firmware bytes contain
  the path).
- That the level-1 screen handover is safe in time.
- That the SMP broadcast really worked on both cores — `smpsync` / `smpbit` only count that we
  broadcast.
- That power-off restores settings: the payload writes RAM only, but the firmware may persist the
  settings block to NVM (**unverified**).
- That the LUT colours are correct on a GX9: a third party has JPEG evidence; we have byte-level /
  unicorn-level evidence only.

## Repository layout

```
port/gx9/            payloads and tooling (C + ARM asm + Python tests)
  novahold/          baseline English menu payload
  navv2/ … navv5/    edit+persist / pages+accent / 6 pages+OSDOFF / key mute
  navv6/ navv7/ navv8/  9-page menu+self-check / SMP+selective mute / UX fixes
  navv9/             product build (navv7's SMP + navv8's UI)
  navv10/            camera page-0 real read/write (generated field table + 466 assertions)
  navv11/            camera page-9 real read/write + pages 2/3 downgrade (636 new assertions)
  navv12/            UI-task queue (571 new assertions)
  navv13/            real-time 3D LUT (493 assertions; packer byte-compared with NOVA)
  navv14/            navv13 + page-0 readback fixes + red-team P0/P1 (702 assertions)
  navsub/            synthetic sub-table experiment (202 assertions, not a product build)
  navprobe*/ navset/ read-only probe / level-2 settings read-write experiment
  nandbak/           read-only factory-partition backup
  hookdraw/          diagnostic payload (freeze / damage locator / key capture)
  navlib/            menu library (value store, page definitions)
  nova_ui/           NOVA UI port + Chinese language pack
  cjk/               language pack builder (mklang.py)
kit/                 firmware container tools (decrypt / rebuild / call-site scanner) + payload sealing
tests/               cross-module tests (end-to-end card package, doc-number consistency)
reports/             technical reports (firmware map, L2 commit, page 0/9 map, red team, recovery)
docs/                document index + capability matrix + quality method (`docs/QUALITY.md`)
artifacts/           released payloads + language pack + example CFG
verify_all.sh        one command to run every gate
```

`docs/CAPABILITY-MATRIX.md` is not hand-written: `python docs/gen_capability.py` renders it from
`out/page0-map/items.json`, `port/gx9/navv10/README.md` and `nav_pages_v8.c`, and refuses to write
if the sources disagree. It needs the workspace copy of `out/page0-map/items.json` (the repo
does not contain `out/`).

## Build and verify

Requires clang (ARM target), Python 3, and `unicorn` / `capstone` (offline assertions only).

```sh
sh verify_all.sh                                    # all 30 gates (28 expected PASS + 2 KNOWN)
sh port/gx9/navv14/build_navv14.sh                  # build navv14 only (702 assertions)
sh port/gx9/navv13/build_navv13.sh                  # build navv13 only (493 assertions)
python port/gx9/hookdraw/test_hookdraw_keycap.py    # 12 assertions for key capture
```

Current state: **30 gates** (17 build + 11 independent tests + 2 ledger/regression; `todo_gate` and
`run_checks` are designed to exit 1 and count as KNOWN). navv12 added 571, navv13 totals 493,
navv14 has 702 own assertions; navsub has 202. Every number is traceable to the corresponding
`build_*.sh` output and `reports/`.

## Safety design

- **RAM only**: the payload has no flash-write path at all. The `0x70` write command and the
  `0x40000000` address range are hard red lines.
- **Every failure returns**: all three failure branches of the loader stub land on the same exit
  that tail-calls the original function; a failed payload self-check returns immediately too.
- **The flash delta is auditable**: 4 places / 189 bytes, of which only 5 bytes change semantics,
  with a byte-by-byte diff report.
- **Mute touches 4 bytes only**: `MUTEKEY=1/2` writes just the key entry word, refuses to write
  anything at all if the site is not the expected bytes (different firmware), and on exit restores
  only its own bytes.
- **A failed write tells the truth**: every write is read back; if the value differs, the row shows
  the value that came back plus "did not take" — no retry, no pretending.
- **Side writes are visible**: every firmware call snapshots 2×664 B of the settings block; silent
  changes are logged, and the screen asks for a reboot when other rows changed (navv14).
- **Tests do not swallow exceptions**: since navv14, `Fw.run()` aborts the suite on `UcError`
  instead of returning it as a status string.
- **Bail out rather than guess**: the display hook passes the frame through whenever geometry or
  pixel checks fail.
- **Uninstallable**: flashing the official firmware package removes every change
  (`reports/recovery.md` §4).

## Relationship to the other route

A second, independent route on the same body is
[`FuchaZ/gx9-firmware-lab`](https://github.com/FuchaZ/gx9-firmware-lab) (hot-insert + a self-built
signing chain); we use a card payload. The two sides cross-checked each other's addresses and
byte-level findings: no conflicts.

- **Borrowed** (each checked on our side): ① rewriting the key publisher entry `0x041B4EE4` to
  `movs r0,#1; bx lr` makes the camera stop receiving keys — this is navv5/navv9's `MUTEKEY`
  (`verify_sites.py` 22/22 PASS); ② the AVIO output path and its structures really exist.
- **Corrected** (old claims retracted): do not replace a function entry (general risk; replay the
  prologue if you must — it is not "the root cause of their brick"); whether a LUT slot is active
  depends on `avio+0x138` / channel, not on a universal `table[0]==0` gate.
- **LUT packer**: our packer is **byte-identical** to `repo/developer/src/lut3d.c`'s
  `lut3d_pack()` (6 tables × 2916 B). The verification is a **cross-packer comparison**: feed the
  same 729×3 source table to both packers and compare the 2916 B output — not post-pack 729×4
  against pre-pack 729×3.
- **727/729 retracted**: the old "727/729 nodes differ" claim compared the wrong stages. FuchaZ's
  `cube2novaluts.py` source order matches NOVA `cube.c:87 node_rgb()` (`(iy*9+icb)*9+icr`); we
  corrected it in the public issue, and the straw-man assertion in `test_lut3d_pack.py` is gone.
- Details: [`reports/fuchaz-latest-2026-12-09.md`](reports/fuchaz-latest-2026-12-09.md),
  [`reports/navv13-2026-12-09.md`](reports/navv13-2026-12-09.md) §2,
  [`reports/reply6-to-them-2026-12-09.md`](reports/reply6-to-them-2026-12-09.md).
  The two old "avoid" claims in `reports/adopt-or-avoid-2026-12-09.md` are retracted; that file is
  historical only.

## ⚠️ Known limitations (read this first)

This port is "**display takeover + some camera settings that really change**". The truth table is
[`docs/CAPABILITY-MATRIX.md`](docs/CAPABILITY-MATRIX.md) — it lists, row by row, whether we can
really read and really write it.

| Item | Real behaviour |
|---|---|
| **Camera page 9's 16 real submissions** | ⚠️ In unicorn only **8 complete** (8 abort on MMIO read / illegal instruction). **"16/16 closure" is retracted; the actual figure is 8/8 closure** (closure = completed and read back equal). The 8 aborts include `0x007B`, `0x005B`, `0x0025`, `0x0007`, so the 664 B audit can only use what was written before the abort |
| **664 B `eep_fix` block reload** | ⚠️ Some submissions make the firmware reload `0x03EAF000..+0x664` wholesale into the RAM mirror `0x0613B518`, silently changing fields the user never touched: `0x007B=1` changes **10 B** (eep 1 + mirror 9), `0x002A=1` changes **21 B** (eep 7 + mirror 14). navv14 logs these via `p9side=` / `p0x=` / `p9x=` and asks for a reboot, but **has never run on hardware**. The red team measured 33–35 B of non-original bytes on a real dump; the 10/21 B simulator numbers cannot be carried over (the simulator aborts at UI teardown) — the mechanism is the same |
| **`0x0007` (Stabilizer)** | ⚠️ Row `state=2` (the camera greys it out), **not counted as "writable"**. Level-2 really stores it (`eep+0x6A`), but by the camera's own selectability it is only the forced row — **excluded from the writable count on both page 0 and camera page 9** |
| **Camera page 0: 22 write paths** | ✅ (offline) 22 write paths; **21 counted writable** (`0x0007` excluded). The readback fixes cover `0x07` / `0x36` / `0x7C` (`0x7C` is a GATE row, not one of the 22): `eep+0x6A` / `eep+0x84` bit19 / `eep+0x88` bit9; `0x1A` is a monotonic gate (single shot does not write; `L1A2STEP=1` two-step does). **Never on hardware** |
| **`0x7C` 4K PHOTO** | ⚠️ Readback fixed (`eep+0x88` bit9), but the `sub=0` gate remains: SET **opens the camera's own UI**, it does not commit a row. `navsub` only proves offline that a synthetic 24 B sub table passes the gate; never on hardware |
| **Camera page 9: read / write** | ✅ (offline) 17 rows read, 16 write paths; `0x0008` has a field but `sub==0` → `?`, read-only; 4 `sub==0` + 2 no-op rows (6 total) take level-1. **Never on hardware** |
| **8 field-less / 9 `sub==0` rows on page 0** | ⚠️ 8 show `?` + `*`; 9 take level-1 to open the native UI (`P0L1=1` releases the frozen frame and hands the screen back). **The handover timing is unproven**; press Fn2 or power off if it does not come back |
| **Camera pages 2/3 added by navv11 (53 rows)** | ⚠️ **preview only**: trailing `*` + "preview only" help; confirming only changes our own `.bss`, not even the card; with `P23L1=1` SET only sends level-1 to open the native UI |
| **NOVA pages 2–9 (43 rows)** | ⚠️ **display only**: no card write, no camera change; trailing `*` + "preview only" help |
| Language row (page 1, row 1) | ⚠️ **records only, does not switch the UI** (the card's language pack carries Chinese only) |
| The other 3 rows on page 1 | ✅ (hardware, navv3) write `NOVAUI.CFG` (our settings); the accent colour repaints immediately |
| navv12 UI queue (`UIHOOK=1 UIQ=1`) | ⚠️ offline only: level-2 inside the camera UI task, and the 1500 ms timeout, are **unverified on hardware**; on UI stutter, set `UIHOOK=0` first |
| navv13/14 LUT | ⚠️ never on hardware: the `0x0403F31E` single-site hook on GX9 1.5 and the 8 odd/even sublattice corner order (proven on GX80) have offline/third-party evidence only; the three LUT menu strings are **not in the language pack**, so Chinese UI falls back to English; `LUT strength` is preview only |
| Version switching | ⚠️ navv11/12's `slot_is_our_stub()` does not recognise navv13's 8 B trampoline: **running navv13/14 first and then an older card fails closed with `REFUSE`** (writes nothing). Power-cycle to switch |
| Edit mode | ✅ (offline, pixel evidence) since navv8: yellow frame + `>` cursor + hint row |
| 4 GX9-only ids | ⚠️ `0x5B` / `0x90` / `0x8D` / `0x85` have no name; they show the raw code, **we do not invent one** |
| Power-off restore | ⚠️ **unverified**: the payload does not write flash, but the settings block lives in RAM and the firmware may persist it (treat it as possibly persistent) |
| Hardware coverage | ⚠️ **nothing from navv4 onward has ever been on a camera**; `OSDOFF`, `MUTEKEY`, SMP, page 0/9 read/write, the UI queue and the LUT all have offline evidence only |

> The old line "pages 1–5 are display only" was the 6-page era. Since navv6 the content pages grew
> to 8, so the accurate statement is "NOVA pages 2–9 (43 rows) are display only"; page 1's three
> rows write our own `NOVAUI.CFG`.

## Red team and self-correction

On 2026-12-09 there were two independent red-team rounds. They do not read my summaries — only
bytes, logs and re-computation scripts. Below are the **claims they overturned**, not a scorecard.
Each keeps "old claim → what was actually true → current status", because deleting a mistake is
worse than admitting it.

| # | What we used to say | What was actually true | Current status |
|---|---|---|---|
| 1 | "`0x07` / `0x36` / `0x7C` cannot be written; unprovable offline" | `0x07` / `0x36` **wrote successfully**; we read back fields the firmware derives from the stored value: `0x07` lives at `eep+0x6A` (`mirror+0x38F2` is the `1→4 / 2→5` effective code), `0x36` at `eep+0x84` bit19. `0x7C`'s readback should also use `eep+0x88` bit9, but its `sub=0` gate remains, so SET still opens the native UI | navv14 moves the readback to the stored field and demotes the derived value to `eff=`; `0x7C` is still not a commit row; **nothing on hardware** |
| 2 | "`0x1A` single-shot failure is a bug / an external read blocks the write" | It is a **monotonic gate**: it writes only when the current value ≥ the requested value. All 11 dumps have `0x08`; all 8 legal values are greater, so a single shot does not write by design | navv14 reports `ok=0 why=monotonic` + "Clear ISO limit first"; with `L1A2STEP=1` it pokes one byte `0x0613B717=0x2B`, then commits, and both copies must read back equal |
| 3 | "`0x205C` is the LUT section" | `0x205C = 0x14E4 + 0xB78`, an adjacent block; the LUT section pointer is `image+0x14E4` | corrected; `lut-debug` / `muyky-audit` were rewritten around `0x14E4` |
| 4 | "the two packers disagree on node order; 727/729 nodes differ" | **We compared different stages**: post-pack 729×4 vs pre-pack 729×3 source order. FuchaZ's `cube2novaluts.py` source order matches NOVA `cube.c:87 node_rgb()`; our packer is **byte-identical** to `repo/developer/src/lut3d.c` (6 tables × 2916 B), verified by cross-packer comparison | retracted publicly; the straw-man assertion in `test_lut3d_pack.py` is gone |
| 5 | "we hit an SMP I-cache incident in our own payload" | **Not true**: we never installed the navv7+ hooks on hardware; it was **static audit + a third party's experience**, not our own hardware incident | corrected publicly; the conclusion (local-only invalidation → must broadcast) stands, the fix is in navv7+, **never on hardware** |
| 6 | "camera pages 0 / 9 closed the loop 16/16 end-to-end" | All 16 real firmware calls **abort before the handler returns** in unicorn; the test's `Fw.run()` swallowed `UcError` into a return value. With two MMIO pages mapped: 8/16 complete, 8/16 still abort; the 8 that complete all read back equal | **"16/16" retracted; "8 complete / 8 abort / 8 closure"**; navv14 makes aborts fatal |
| 7 | "`0x7C` can already really write" | only the **readback** was fixed; the `sub=0` gate remains, SET still opens the camera's native UI, so it is not a commit row | corrected; `navsub` only proves offline that a synthetic sub table passes the gate; never on hardware |
| 8 | "the LUT is not our requirement, we can skip it" | **Wrong**: NOVA's Looks / Film are built on the 3D LUT; without it the NOVA menu is incomplete | accepted; navv13 ships a real-time LUT (hooks a single `bl` call site, not a function entry) |
| 9 | "`flags 0x05` is the root cause of their wrong colours; must use `0x07`" | bit1 is a real control bit (grade A), but "0x05 is chroma-only, 0x07 is complete" comes from upstream docs / third parties; upstream code itself writes `0x05`, and Muyky says `0x05` works fully on a GX9 — **we quoted his evidence backwards**; causality is unproven | corrected: `0x07` is a direction, not a proven root cause; run a pure-luma A/B before changing production flags |

> Full red-team reports: [`reports/redteam-navv11-2026-12-09.md`](reports/redteam-navv11-2026-12-09.md)
> (navv11 P0/P1/P2) and [`reports/redteam-claims-2026-12-09.md`](reports/redteam-claims-2026-12-09.md)
> (27 overclaims, 6 P0). Disposition is in the 12-09 late-night section of `CHANGELOG.md`.

## Compatibility and licence

- Target: **DC-GX9 (verified on the China-market unit)**. Other GX-series bodies may work but are
  **unverified**.
- UI layer from [NOVA](https://github.com/frxncyyy/nova) (Commons Clause); the port and its build
  outputs **carry the same licence**, see [`LICENSE-NOVA.md`](LICENSE-NOVA.md).
  **Commercial sale is not permitted.**
- This repository **does not contain** official firmware images, firmware decryption keys, or
  EEPROM/memory dumps.
