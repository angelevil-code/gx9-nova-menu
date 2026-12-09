# gx9-nova-menu

> **[中文](#中文) · [English](#english)**

**在 Panasonic Lumix DC-GX9 上跑 NOVA 菜单 —— 卡上载荷、只碰 RAM、断电即恢复。**
*Run the NOVA menu on a Panasonic Lumix DC-GX9 as a RAM-only SD-card payload — power off and everything is gone.*

> 与 Panasonic 无关联。**只在你自己拥有的机器上、自担风险使用。**
> Not affiliated with Panasonic. **Use only on hardware you own, at your own risk.**
> 开始前先读救回手册 / Read [`reports/recovery.md`](reports/recovery.md) first.

---

# 中文

把 NOVA 的界面接管到相机自己的屏幕上（864×480 面板，1:1 无缩放）：中文、上下选行、改值并持久化、
强调色、按键静音、关掉相机的 OSD 叠层。navv10 起还能**真的读写相机第 0 页的设置行**——
32 行里 24 行真读、22 行真写，写走相机固件自己的提交通道，写完回读校验。

运行时**不写 flash**、不改固件、不碰 EEPROM：所有代码都从 SD 卡读进 RAM，关机或拔电池即完全恢复。

## 现在能做什么

当前载荷是 **`navv10`**（= navv9 + 相机页 0 真读真写）。下面两张表按 **2026-12-09** 的真机情况分档：
**没上过真机的一律放在"尚未真机验证"里**；离线断言全绿不等于真机通过。

**真机已验证（8 项）**

| 能力 | 状态 |
|---|---|
| 一次性刷机 + 卡载荷加载（插卡约 5–8 秒进载荷） | ✅ |
| 全屏接管相机屏幕（864×480，右侧 144 px 填背景） | ✅ |
| 中文界面（自造语言包，按绘制字号打包字形） | ✅ 逐像素 0 差异 |
| 8 个键位实测（↑ ↓ ← → / MENU-SET / Fn2 / AF-AE / PLAYBACK） | ✅ 掩码逐键核对 |
| ↑/↓ 选行 / SET 改值 / Fn2 退出回固件 | ✅ |
| 4 页翻页（←/→） | ✅（navv3 的 4 页；9 页没跑过） |
| 强调色真变色 | ✅ 目视 + 日志 |
| 改值写盘：插卡后卡上出现 `NOVAUI.CFG` | ✅ 文件真机出现（重插读回未单独复测） |

**尚未真机验证（9 项）**

| 能力 | 现状 |
|---|---|
| 9 页 / 47 行 / 147 值菜单（navv6 起） | 离线断言全过；真机只跑过 4 页 |
| navv4 的两个缺陷修复（改值态按 ←/→ 误翻页、首次落盘默认值） | 已修，未复测 |
| `OSDOFF=1` 关相机 OSD 叠层（navv4） | 离线 7/7 + 38 条，真机未试 |
| `MUTEKEY=1`（navv5）/ `MUTEKEY=2` 选择性静音（navv9） | 离线全过；真机未试 |
| SMP 跨核 I-cache 广播（navv7 / navv9） | 离线；真机要看 `smpsync=` / `smpbit=` |
| 载荷自校验（`GX9S` 40 B 尾 + CRC32）与 P0 钩子恢复（navv9） | 离线；真机未试 |
| **navv10 页 0 真读 24 行** | 离线 24/24 与真机 dump 一致（21 行能对上值表，3 行显示 `?`）；真机未看 |
| **navv10 页 0 真写 22 行**（6 个位域项里的 5 个走固件读-改-写） | 19/22 离线写完回读一致；3 行写不进；真机未试 |
| **navv10 `sub==0` 的 level-1**（按 SET 打开相机原生界面） | 屏幕交接未证实 |

## 载荷演进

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
| `navv10` | navv9 + 相机页 0 真读真写（第 10 页 `Camera`） | **221,448 B / `8a390f05…`** |

> `navv7` / `navv8` 是 navv6 上的两条并行分支，不是 navv6 的直接替代；navv9 把两者合在一起。
> navv10 在 navv9 上**追加**第 10 页，不改前 9 页的任何索引：`REAL=0` 时与 navv9 逐字节等价。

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
4. **菜单**：navv9 的 9 页 / 47 行 / 147 值，加 navv10 的第 10 页 `Camera`（就是相机自己的第 0 页）。
   读：`p_peek16/8/32(mirror+off)`；写：填 `G_BLOCK`（`0x0613B0E0`）→ `p_call(0x04270043)` `level=2`
   → 固件自己的 case 体 → **回读同一个字段**校验。**没有一处直接写字段**：位域由固件的 `bfi`
   读-改-写（6 个位域里 `0x7C` 是 GATE、只读），邻位一位不动；写失败就显示回读的真值，不假装成功。
5. **按键静音**（`MUTEKEY`）：`0` 关；`1` 把按键发布入口 `0x041B4EE4` 改成 `movs r0,#1; bx lr`
   （相机不再在每次按键时停帧）；`2` 选择性——只吞 ↑↓←→/SET/BACK，保留快门、AE-LOCK、电源。
6. **关叠层**（`OSDOFF=1`）：清 LCD 可见性字的 `v[8]`（`+0x1CC` bit0）。`v[7]` 是我们自己的帧，
   **碰它必黑屏**。
7. **所有代码写都走 SMP 门**（navv7 起）：`IRQ_LOCK → 写 → 跨核 I-cache 广播`（19 条指令），
   不再假设“另一个核没在执行这段”。

> **基线固件**：官方 **Ver.1.5**（2020-07-21），下载包 `GX9__V15.zip` 100,196,752 B，
> 解出的 `GX9__V15.bin` 102,538,240 B，sha256 `c08354c9…b801`；
> 头部版本字 `0x0151`（BCD，读作 1.5.1，社区也常说 "1.51"）。本项目所有改动都相对这个镜像。

## 放到相机上

> **第一次上机，按这个顺序插三张卡：`GX9卡-探针v3-安全` → `GX9卡-设置读取` → `GX9卡-navv10-真读写`。**
> 每张约 1 分钟，前两张只读，第三张才可能改相机（也只写 RAM）。为什么是这个顺序、
> 每张看哪几行日志，见下一节「一次飞行能验证什么」。

1. 构建：`sh port/gx9/navv10/build_navv10.sh`，得到 `out/GX9LDR_NAVV10.BIN`（221,448 B，466 条断言全过）。
   改名为 `GX9LDR.BIN`，连同 `artifacts/NOVALANG_NAVV9.BIN`（75,008 B，改名为 `NOVALANG.BIN`）
   和一份 `NOVAHOLD.CFG`（`REAL=1`）放到卡根。两张成品卡也可以直接用
   `python port/gx9/navv10/mk_cards_navv10.py --force` 生成（真读写 / 对照）。
2. 相机开机 → 插卡 → 约 5–8 秒后屏幕换成 NOVA 菜单。
3. **↑/↓** 选行，**MENU/SET** 进编辑、再按一次确认，**Fn2** / **AF-AE LOCK** 退出，**←/→** 翻页。
   从第 1 页按一次 **←** 就是第 10 页 `Camera`。
4. 取卡 / 关机即恢复；`HOLD` 超时也会自己释放并回到取景。

> CFG 必须 ≤ 512 字节（固件会静默截断），文件名用 8.3。各载荷的 CFG 文件名不同
> （`NOVAHOLD.CFG` / `NAVSET.CFG`），**不要改名**。`OSDOFF` / `MUTEKEY` 默认都是 0，
> 要试就一次只开一个；`REAL` 默认 1，设 0 就退回 navv9 的行为。

## 一次飞行能验证什么

“一次飞行”= 插一张卡、按几步、取卡把日志拷回来。三张卡的分工是固定的：**前两张只读，
回答“这台机器现在是什么样”；第三张才回答“我们真的能改它吗”。**

| 顺序 | 卡（载荷） | 它验证什么 | 判据（日志 / 屏幕） |
|---|---|---|---|
| ① | `GX9卡-探针v3-安全`（navprobe3，`MYMENU=0`） | 机器是干净的：四个补丁站点都是原值，My Menu 列表全空，页 0 行表和“固件会重建 My Menu”的调用边都在 | `presitcode=…:0` ×4；`mylist=FFFF/…(23)`；`mybuild=… ok=1`；卡上只多一个 `NOVAHOLD.LOG` |
| ② | `GX9卡-设置读取`（navset，`L2SET=0`） | 固件自己的 level-0 读通道能被接住；页 0 行表形状对 | `[set] rdsum n=3 level1=3 valnz=0 ok=3`；`row i=0 id=000C st=4 ty=1 sub=05EB0E98 nv=4`；没有 `l2write`，`done=1 l2set=0` |
| ③ | `GX9卡-navv10-真读写`（navv10，`REAL=1`） | 页 0 真读 24 行、真写 22 行、位域项只动自己的位（6 个里 `0x7C` 只读）、8 个无字段行与 9 个 `sub==0` 行走原生界面；顺带 9 页翻页 / 静音 / SMP / 自校验 | 进页 10：`p0rd n=24 map=21 unk=3 none=8`；光标停 `Aspect Ratio` → SET → ↓（4:3→3:2）→ SET：屏幕变 3:2，`p0wr id=000C v=0200 back=0200 ok=1`，卡上出现 `NAVW10.LOG`；退出后相机自己的菜单里也是 3:2 |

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

**③ navv10-真读写（唯一会改相机的一张，且只写 RAM）**

- 先看 `p0rd n=24 map=21 unk=3 none=8`：24 行读到真值，21 行能对上值表，3 行只能显示 `?`，
  8 行本来就没有字段。
- 再试一行写：`Aspect Ratio` → SET → ↓ → SET。屏幕应显示 3:2；日志出现
  `p0wr id=000C v=0200 back=0200 ok=1`；卡上出现 `NAVW10.LOG`（每次真写或 level-1 之后立刻落盘，断电也留得住）。
  **真正算数的判据是退出后进相机自己的菜单**：那里也应该是 3:2。
- 失败长这样：`p0wr … ok=0 why=back`，屏幕回到**回读到的真值**，提示条写“未生效”。这不是 bug，
  是设计——3 行（`0x1A` / `0x36` / `0x07`）离线就是写不进去。
- 同一趟还能看：翻到第 7/8/9 页不黑屏不重启；按方向键时对焦点网格消失（`OSDOFF=1`）；
  按键不卡、快门和电源键仍有效（`MUTEKEY=2`）；日志里有 `smpsync=` / `smpbit=` / `seal=0`。

**一次飞行不能证明什么**

- 不能证明那 3 行在真机上一定写得进去（离线证不了，失败路径已做好）。
- 不能证明 level-1 的屏幕交接时序安全（相机原生界面是否马上可见、释放冻结帧是否安全）。
- 不能证明 SMP 广播在真机双核下真的生效——日志里的 `smpsync` / `smpbit` 只是“我们确实广播了”的计数。
- 断电后设置回到原样是**设计**，不是失败：载荷只写 RAM。

## 仓库结构

```
port/gx9/            载荷与工具（C + ARM 汇编 + Python 测试）
  novahold/          英文菜单载荷（基线）
  navv2/ … navv5/    改值+持久化 / 多页+强调色 / 6 页+OSDOFF / 按键静音
  navv6/ navv7/ navv8/  9 页菜单+自校验 / SMP+选择性静音 / UX 修复
  navv9/             产品版（navv7 的 SMP + navv8 的界面）
  navv10/            页 0 真读真写（生成式字段表 + 466 条断言）
  navprobe*/ navset/ 只读探针 / level-2 设置读写判决载荷
  nandbak/           出厂分区只读备份
  hookdraw/          诊断载荷（冻结 / 损坏定位 / 按键捕获）
  navlib/            菜单库（值存储、页面定义）
  nova_ui/           NOVA 界面移植 + 中文语言包
  cjk/               语言包打包器（mklang.py）
kit/                 固件容器工具（解密 / 重建 / 调用者扫描）+ 载荷封尾
tests/               跨模块测试（卡包端到端、文档数字一致性）
reports/             技术报告（固件地图、L2 提交、页 0 映射、安全审计、救回手册…）
docs/                文档索引 + 能力矩阵（`CAPABILITY-MATRIX.md`）
artifacts/           已发布的载荷 + 语言包 + 示例 CFG
verify_all.sh        一条命令跑全部门禁
```

`docs/CAPABILITY-MATRIX.md` 不是手写的：`python docs/gen_capability.py` 从
`out/page0-map/items.json`、`port/gx9/navv10/README.md` 和 `nav_pages_v8.c` 生成，
四个来源交叉核对不过就拒绝出文件。它需要工作区里的 `out/page0-map/items.json`（仓库副本不含 `out/`）。

## 构建与验证

依赖：clang（ARM 目标）、Python 3、`unicorn` / `capstone`（纯离线断言）。

```sh
sh verify_all.sh                                    # 25 道门禁（23 PASS + 2 KNOWN）
sh port/gx9/navv10/build_navv10.sh                  # 只构建 navv10（466 条断言 + 封尾）
sh port/gx9/navv9/build_navv9.sh                    # 只构建 navv9（2,102 条断言）
python port/gx9/hookdraw/test_hookdraw_keycap.py    # 按键捕获 12 条断言
```

当前：**25 道门禁**（含 `build_navv4.sh`、`build_navv5.sh`、`build_navv9.sh`、`build_navv10.sh`、
`build_navprobe.sh`；其中 2 道按设计以退出码 1 记 KNOWN）。navv9 的 2,102 条断言覆盖
SMP 广播 / 选择性静音 / UX / P0 恢复 / 封尾；navv10 的 466 条覆盖生成表、真固件写路径、
`REAL=0` 等价和产物哈希。

## 安全设计

- **只写 RAM**：载荷没有任何 flash 写入路径；`0x70` 写命令与 `0x40000000` 地址是红线。
- **失败必返回**：loader stub 三条失败分支全部落到同一出口，尾调用原函数；载荷自校验失败也直接返回。
- **改动可对账**：闪存只差 189 B / 4 处，其中只有 5 B 改语义，有逐字节 diff 报告可核对。
- **静音只动 4 字节**：`MUTEKEY=1/2` 只写按键入口那 4 个字节，站点不是预期字节（换了固件版本）
  就一个字节都不写；退出时只恢复自己的那 4 字节。
- **真写失败就说实话**：写完必回读；回读不等于请求值就显示回读的真值 +“未生效”，不重试、不假装。
- **校验不过就放行**：显示钩子在几何/字节校验失败时立即放行，不当场“猜”。
- **可卸载**：刷回官方固件包即清除全部改动（`reports/recovery.md` §4）。

## 我们与另一条技术路线的关系

同一台机器上还有一条独立路线 [`FuchaZ/gx9-firmware-lab`](https://github.com/FuchaZ/gx9-firmware-lab)
（热插卡 + 自建签名链），我们走卡载荷；两边的地址和字节结论交叉核对过，没有冲突。

- **借用**（都自己复核过）：① 把按键发布者入口 `0x041B4EE4` 改成 `movs r0,#1; bx lr`，相机就
  收不到键——这就是 navv5/navv9 的 `MUTEKEY`（`verify_sites.py` 22/22 PASS）；② AVIO 输出路径与
  结构确实存在。
- **规避**：替换入口前 4 字节是 guard 分支的函数（`cmp r0,#9` / `bhs` 被跳过 → `tbb` 越界）会跳飞；
  LUT 图像段的槽没激活（`table[0]==0`）时写多少节点都无效。细节见
  [`reports/adopt-or-avoid-2026-12-09.md`](reports/adopt-or-avoid-2026-12-09.md)。

## ⚠️ 已知限制（务必先读）

这份移植的定位是“**界面接管 + 一部分真的能改的相机设置**”。真话表见
[`docs/CAPABILITY-MATRIX.md`](docs/CAPABILITY-MATRIX.md)（每一行能不能真读、真写都列着）。

| 项 | 真实行为 |
|---|---|
| **页 10（相机页 0）真读 24 行** | ✅（离线）读的是相机 RAM 里的设置镜像；24 行里 21 行能反查值表，3 行只能显示 `?`。反查不到就显示 `?`，**不猜** |
| **页 10 真写 22 行** | ✅（离线）走固件自己的 level-2 commit（`0x04270042`），写完回读；位域项由固件 `bfi` 读-改-写（`0x7C` 是 GATE、只读），邻位不动 |
| 页 10 里的 3 行 | ⚠️ `0x1A` ISO Limit / `0x36` Shading Comp. / `0x07` Stabilizer：离线写不进。真机失败会显示回读真值 +“未生效” |
| 页 10 里的 8 个无字段行 | ⚠️ 显示 `?` + 行尾 `*`；SET **打开相机自己的界面**，不是改值 |
| 页 10 里的 9 个 `sub==0` 行 | ⚠️ SET 走 level-1 打开原生界面；`P0L1=1`（默认）会解除冻结把屏幕交还相机。**交接时序未证实**，不回来就 Fn2 / 关机 |
| **页 2–9（43 行）** | ⚠️ **只改显示**，不改相机；行尾 `*` + help“仅预览”，确认只改我们自己的 `.bss`，也不落卡 |
| 语言行（页 1 第 1 行） | ⚠️ **只记录，不切换界面**（卡上语言包只有中文） |
| 页 1 的另外 3 行 | ✅（真机，navv3）写 `NOVAUI.CFG`（我们的设置）；强调色立即变色 |
| 改值态 | ✅（离线逐像素）navv8 起有黄色边框 + `>` 光标 + 提示条；不再是“进/出改值态画面没变化” |
| 4 个 GX9 新增 id | ⚠️ `0x5B` / `0x90` / `0x8D` / `0x85` 没有名字；显示原始码，**不猜** |
| 真机覆盖 | ⚠️ navv4–navv10 全部没上过真机；`OSDOFF`、`MUTEKEY`、SMP、页 10 读写都只有离线证据 |

> 旧文档里写的“页 1–5 只改显示”是 6 页时代的范围。navv6 起内容页已经扩到 8 页，
> 现在准确的说法是“页 2–9（43 行）只改显示”；页 1 的 3 行写我们自己的 `NOVAUI.CFG`。

## 兼容与许可

- 目标机型：**DC-GX9（国行实测）**；同代 GX 系可能适用但**未验证**。
- 界面层来自 [NOVA](https://github.com/frxncyyy/nova)（Commons Clause），移植代码与产物
  **沿用同一许可**，见 [`LICENSE-NOVA.md`](LICENSE-NOVA.md)。**禁止商业售卖**。
- 仓库**不包含**官方固件镜像、固件解密密钥或 EEPROM/内存转储。

---

# English

This project takes over the camera's own display (864×480 panel, 1:1, no scaling) with the
[NOVA](https://github.com/frxncyyy/nova) UI: Chinese localization, row navigation, value editing
that persists, accent colours, key mute, and switching the camera's OSD overlay off. Since navv10
it also **really reads and writes the camera's own page-0 settings** — 24 of its 32 rows are read
from the camera's RAM, 22 are written through the firmware's own commit path and read back.

It **never writes flash at runtime**, never patches the firmware in memory, and never touches
EEPROM: everything is loaded from the SD card into RAM. Power the camera off and nothing remains.

## What works

The current payload is **`navv10`** (= navv9 + page-0 real read/write). The two tables below split
the state as of **2026-12-09**; anything that has not been on the camera stays in the second table —
green offline gates are not a hardware pass.

**Verified on hardware (8)**

| Capability | Status |
|---|---|
| One-time flash + card payload load (≈5–8 s after insertion) | ✅ |
| Full-screen takeover (864×480, right 144 px filled) | ✅ |
| Chinese UI (custom language pack, per-font glyph packing) | ✅ 0-pixel diff |
| 8 keys measured (↑ ↓ ← → / MENU-SET / Fn2 / AF-AE / PLAYBACK) | ✅ mask per key |
| ↑/↓ select, SET edits, Fn2 exits back to the firmware | ✅ |
| 4-page paging (←/→) | ✅ (navv3's 4 pages; 9 pages never ran) |
| Accent colour actually repaints | ✅ by eye + log |
| Edit + write: `NOVAUI.CFG` appears on the card | ✅ file seen on hardware (re-read after re-insertion not re-tested) |

**Not yet verified on hardware (9)**

| Capability | State |
|---|---|
| 9-page / 47-row / 147-value menu (since navv6) | all offline assertions green; only 4 pages ever ran on the camera |
| navv4's two defect fixes (paging while editing, first-save default) | fixed, not re-tested |
| `OSDOFF=1` (camera OSD overlay off, navv4) | 7/7 + 38 offline assertions green; never tried on hardware |
| `MUTEKEY=1` (navv5) / `MUTEKEY=2` selective mute (navv9) | all offline; never tried on hardware |
| SMP cross-core I-cache broadcast (navv7 / navv9) | offline; watch `smpsync=` / `smpbit=` on hardware |
| Payload self-check (`GX9S` 40 B trailer + CRC32) and P0 hook recovery (navv9) | offline; never tried on hardware |
| **navv10 page-0 real read, 24 rows** | 24/24 match the hardware dump offline (21 map to a value table, 3 show `?`); not seen on hardware |
| **navv10 page-0 real write, 22 rows** (5 of the 6 bitfields go through the firmware RMW) | 19/22 read back equal offline; 3 rows cannot be written; not tried on hardware |
| **navv10 `sub==0` level-1** (SET opens the camera's own UI) | screen handover unproven |

## Payload lineage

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
| `navv10` | navv9 + camera page-0 real read/write (page 10, `Camera`) | **221,448 B / `8a390f05…`** |

> `navv7` / `navv8` are two parallel branches off navv6, not replacements for it; navv9 merges both.
> navv10 **appends** page 10 and leaves the first 9 pages' indexes untouched: with `REAL=0` it is
> byte-for-byte equivalent to navv9.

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
4. **Menu**: navv9's 9 pages / 47 rows / 147 values plus navv10's page 10 `Camera` (the camera's own
   page 0). Read: `p_peek16/8/32(mirror+off)`. Write: fill `G_BLOCK` (`0x0613B0E0`) →
   `p_call(0x04270043)` with `level=2` → the firmware's own case body → **read the field back**.
   Nothing writes a field directly: bitfields go through the firmware's `bfi` read-modify-write
   (of the six, `0x7C` is a GATE row and stays read-only), so neighbours never move; a failed
   write shows the value that came back instead of pretending success.
5. **Key mute** (`MUTEKEY`): `0` off; `1` patches the key publisher entry `0x041B4EE4` to
   `movs r0,#1; bx lr` (the camera stops stalling on every key); `2` selective — only
   ↑↓←→/SET/BACK are swallowed, the shutter, AE-LOCK and power keys are kept.
6. **Overlay off** (`OSDOFF=1`): clears `v[8]` of the LCD visibility word (`+0x1CC` bit0).
   `v[7]` is our own frame — **touch it and the screen goes black**.
7. **Every code write goes through the SMP door** (since navv7): `IRQ_LOCK → write → cross-core
   I-cache broadcast` (19 instructions), instead of assuming the other core is not executing it.

> **Baseline firmware**: official **Ver.1.5** (2020-07-21). The download `GX9__V15.zip` is
> 100,196,752 bytes; the extracted `GX9__V15.bin` is 102,538,240 bytes, sha256 `c08354c9…b801`,
> with header version word `0x0151` (BCD — an internal 1.5.1 stamp, which the community also calls
> "1.51"). Every change here is a delta against that image.

## Putting it on the camera

> **First time on the camera, insert three cards in this order**: `GX9卡-探针v3-安全`
> (probe v3 - safe) → `GX9卡-设置读取` (settings read) → `GX9卡-navv10-真读写`
> (navv10 - real read/write). About a minute each; the first two are read-only,
> the third is the only one that may change the camera (RAM only). Why this order and which log
> lines to look at is the next section, "What one flight can verify".

1. Build: `sh port/gx9/navv10/build_navv10.sh` → `out/GX9LDR_NAVV10.BIN` (221,448 B, 466 assertions).
   Rename it to `GX9LDR.BIN` and copy it, `artifacts/NOVALANG_NAVV9.BIN` (75,008 B, rename to
   `NOVALANG.BIN`) and a `NOVAHOLD.CFG` with `REAL=1` to the card root. Ready-made cards can also be
   produced with `python port/gx9/navv10/mk_cards_navv10.py --force` (real read/write and control).
2. Power on the camera, insert the card — about 5–8 seconds later the screen becomes the NOVA menu.
3. **↑/↓** select a row, **MENU/SET** enters edit and confirms, **Fn2** / **AF-AE LOCK** exits,
   **←/→** flips pages. One **←** from page 1 is page 10, `Camera`.
4. Eject the card or power off and everything is restored. The `HOLD` timeout also releases and
   returns to the viewfinder.

> The CFG must stay ≤ 512 bytes (the firmware truncates silently). Filenames must be 8.3. Each
> payload has its own CFG name (`NOVAHOLD.CFG` / `NAVSET.CFG`) — **do not rename them**.
> `OSDOFF` and `MUTEKEY` default to 0; change one at a time. `REAL` defaults to 1; set it to 0 to
> get navv9's behaviour back.

## What one flight can verify

A "flight" is one card insertion, a few button presses, and the logs copied back. The three cards
have fixed jobs: **the first two are read-only and answer "what is this machine like right now";
the third answers "can we actually change it?"**

| Order | Card (payload) | What it verifies | Criteria (log / screen) |
|---|---|---|---|
| ① | `probe v3 - safe` (navprobe3, `MYMENU=0`) | the machine is clean: all four patch sites are original, the My Menu list is empty, the page-0 row table and the "firmware rebuilds My Menu" call edge exist | `presitcode=…:0` ×4; `mylist=FFFF/…(23)`; `mybuild=… ok=1`; only `NOVAHOLD.LOG` appears on the card |
| ② | `settings read` (navset, `L2SET=0`) | the firmware's own level-0 read channel answers us; the page-0 row table has the expected shape | `[set] rdsum n=3 level1=3 valnz=0 ok=3`; `row i=0 id=000C st=4 ty=1 sub=05EB0E98 nv=4`; no `l2write`, `done=1 l2set=0` |
| ③ | `navv10 - real read/write` (navv10, `REAL=1`) | page-0 real read (24 rows), real write (22), bitfields touch only their own bit (of the six, `0x7C` is read-only), the 8 field-less and 9 `sub==0` rows open the native UI; plus 9-page paging / mute / SMP / self-check | on page 10: `p0rd n=24 map=21 unk=3 none=8`; cursor on `Aspect Ratio` → SET → ↓ (4:3→3:2) → SET: screen shows 3:2, `p0wr id=000C v=0200 back=0200 ok=1`, `NAVW10.LOG` appears on the card; after exiting, the camera's own menu also says 3:2 |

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
  short, or whether the camera rebooted before the log was written; the log is flushed step by
  step, so whatever was written before a reboot is still on the card.
- This card proves the firmware's read path accepts us; it proves nothing about writing.

**③ navv10 - real read/write (the only card that may change the camera, and only in RAM)**

- First look for `p0rd n=24 map=21 unk=3 none=8`: 24 rows read real values, 21 map to a value
  table, 3 can only show `?`, 8 have no field at all.
- Then try one write: `Aspect Ratio` → SET → ↓ → SET. The screen should show 3:2; the log should
  contain `p0wr id=000C v=0200 back=0200 ok=1`; `NAVW10.LOG` appears on the card (every real write or level-1
  is flushed immediately, so it survives a power cut). **The criterion that really counts is the
  camera's own menu after exiting** — it should say 3:2 too.
- A failure looks like `p0wr … ok=0 why=back`: the row shows the **value read back**, and the hint
  row says it did not take. That is by design — the same 3 rows (`0x1A` / `0x36` / `0x07`) cannot
  be written offline either.
- The same flight also checks: paging to pages 7/8/9 without a black screen or reboot; the AF grid
  disappearing while pressing a direction key (`OSDOFF=1`); keys not stalling while shutter and
  power still work (`MUTEKEY=2`); `smpsync=` / `smpbit=` / `seal=0` in the log.

**What one flight cannot prove**

- That those 3 rows will be writable on real hardware (they cannot be proven offline; the failure
  path is in place).
- That the level-1 screen handover is safe in time (whether the native UI appears immediately and
  whether releasing the frozen frame is safe).
- That the SMP broadcast really worked on both cores — `smpsync` / `smpbit` only count that we
  broadcast.
- Settings returning after a power cycle is **by design**, not a failure: the payload only writes RAM.

## Repository layout

```
port/gx9/            payloads and tooling (C + ARM asm + Python tests)
  novahold/          baseline English menu payload
  navv2/ … navv5/    edit+persist / pages+accent / 6 pages+OSDOFF / key mute
  navv6/ navv7/ navv8/  9-page menu+self-check / SMP+selective mute / UX fixes
  navv9/             product build (navv7's SMP + navv8's UI)
  navv10/            page-0 real read/write (generated field table + 466 assertions)
  navprobe*/ navset/ read-only probe / level-2 settings read-write experiment
  nandbak/           read-only factory-partition backup
  hookdraw/          diagnostic payload (freeze / damage locator / key capture)
  navlib/            menu library (value store, page definitions)
  nova_ui/           NOVA UI port + Chinese language pack
  cjk/               language pack builder (mklang.py)
kit/                 firmware container tools (decrypt / rebuild / call-site scanner) + payload sealing
tests/               cross-module tests (end-to-end card package, doc-number consistency)
reports/             technical reports (firmware map, L2 commit, page-0 map, safety audits, recovery)
docs/                document index + capability matrix (`CAPABILITY-MATRIX.md`)
artifacts/           released payloads + language pack + example CFG
verify_all.sh        one command to run every gate
```

`docs/CAPABILITY-MATRIX.md` is not hand-written: `python docs/gen_capability.py` renders it from
`out/page0-map/items.json`, `port/gx9/navv10/README.md` and `nav_pages_v8.c`, and refuses to write
if the four sources disagree. It needs the workspace copy of `out/page0-map/items.json` (the repo
does not contain `out/`).

## Build and verify

Requires clang (ARM target), Python 3, and `unicorn` / `capstone` (offline assertions only).

```sh
sh verify_all.sh                                    # all 25 gates (23 PASS + 2 KNOWN)
sh port/gx9/navv10/build_navv10.sh                  # build navv10 only (466 assertions + seal)
sh port/gx9/navv9/build_navv9.sh                    # build navv9 only (2,102 assertions)
python port/gx9/hookdraw/test_hookdraw_keycap.py    # 12 assertions for key capture
```

Current state: **25 gates** (incl. `build_navv4.sh`, `build_navv5.sh`, `build_navv9.sh`,
`build_navv10.sh`, `build_navprobe.sh`; 2 of them are designed to exit 1 and count as KNOWN).
navv9's 2,102 assertions cover SMP broadcast / selective mute / UX / P0 recovery / sealing; navv10's
466 cover the generated table, the real-firmware write path, `REAL=0` equivalence and artefact
hashes.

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
- **Avoided**: replacing the entry of a function whose first 4 bytes are a guard branch
  (`cmp r0,#9` / `bhs` skipped → `tbb` runs off the table) jumps into garbage; writing LUT
  image-segment nodes while the slot is not active (`table[0]==0`) has no effect.
  Full table: [`reports/adopt-or-avoid-2026-12-09.md`](reports/adopt-or-avoid-2026-12-09.md).

## ⚠️ Known limitations (read this first)

This port is "**display takeover + some camera settings that really change**". The truth table is
[`docs/CAPABILITY-MATRIX.md`](docs/CAPABILITY-MATRIX.md) — it lists, row by row, whether we can
really read and really write it.

| Item | Real behaviour |
|---|---|
| **Page 10 (camera page 0): real read, 24 rows** | ✅ (offline) reads the camera's RAM settings mirror; 21 of the 24 map to a value table, 3 can only show `?`. No table match → `?`, **never a guess** |
| **Page 10: real write, 22 rows** | ✅ (offline) through the firmware's own level-2 commit (`0x04270042`), then read back; bitfields go through the firmware's `bfi` read-modify-write (`0x7C` is a GATE row, read-only), neighbours untouched |
| 3 rows on page 10 | ⚠️ `0x1A` ISO Limit / `0x36` Shading Comp. / `0x07` Stabilizer cannot be written offline. On hardware a failure shows the value read back + "did not take" |
| 8 field-less rows on page 10 | ⚠️ show `?` + a trailing `*`; SET **opens the camera's own UI**, it does not change a value |
| 9 `sub==0` rows on page 10 | ⚠️ SET takes level-1 to open the native UI; `P0L1=1` (default) releases the frozen frame and hands the screen back to the camera. **The handover timing is unproven**; if it does not come back, press Fn2 or power off |
| **Pages 2–9 (43 rows)** | ⚠️ **display only**: no camera change; trailing `*` + "preview only" help; confirming only changes our own `.bss`, not even the card |
| Language row (page 1, row 1) | ⚠️ **records only, does not switch the UI** (the card's language pack carries Chinese only) |
| The other 3 rows on page 1 | ✅ (hardware, navv3) write `NOVAUI.CFG` (our settings); the accent colour repaints immediately |
| Edit mode | ✅ (offline, pixel evidence) since navv8: yellow frame + `>` cursor + hint row — no longer "nothing changes when entering/leaving edit" |
| 4 GX9-only ids | ⚠️ `0x5B` / `0x90` / `0x8D` / `0x85` have no name; they show the raw code, **we do not invent one** |
| Hardware coverage | ⚠️ navv4–navv10 have never been on a camera; `OSDOFF`, `MUTEKEY`, SMP and page-10 read/write have offline evidence only |

> The old line "pages 1–5 are display only" was the 6-page era. Since navv6 the content pages grew
> to 8, so the accurate statement is "pages 2–9 (43 rows) are display only"; page 1's three rows
> write our own `NOVAUI.CFG`.

## Compatibility and licence

- Target: **DC-GX9 (verified on the China-market unit)**. Other GX-series bodies may work but are
  **unverified**.
- UI layer from [NOVA](https://github.com/frxncyyy/nova) (Commons Clause); the port and its build
  outputs **carry the same licence**, see [`LICENSE-NOVA.md`](LICENSE-NOVA.md).
  **Commercial sale is not permitted.**
- This repository **does not contain** official firmware images, firmware decryption keys, or
  EEPROM/memory dumps.
