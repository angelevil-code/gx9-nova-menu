# navv13 — navv12 + 实时 3D LUT（NOVA 的 Looks/Film 引擎底座）

> 2026-12-09 · `port/gx9/navv13/` · 产物 `out/GX9LDR_NAVV13.BIN`
>
> **navv13 = navv12 + 一个特性**：把 GX9 的 3D LUT 段接上。菜单里的 Looks 页（第 7 页）从
> “只显示”变成**真写**（flags/mode + 729 节点表），并提供一个可选的单点钩，让表在固件每次
> 推送时都生效（取景 + JPEG 同一条 apply）。**纯新增目录**：navv12 及以下、`repo/`、其他卡包
> 一字未改（构建门禁见 §7）。

```sh
sh port/gx9/navv13/build_navv13.sh        # 构建 + 静态/内核/整机/父级门禁 + 封尾
python port/gx9/navv13/mk_cards_navv13.py # 两张桌面卡（LUT / LUT 探针）
python tools/gen_lut_bin.py --cube my.cube --out a:\\NOVALUT.BIN   # 卡上的表
```

---

## 0. 一页纸（数字先给）

| 问题 | 答案 |
|---|---|
| 产物 | `out/GX9LDR_NAVV13.BIN`：**236,668 B** = 裸包 **236,628 B** + 40 B GX9S 自校验尾 |
| 哈希 | 封尾 `d5100dfe…650e9e`；裸包 `c15cfde1…b92528f`；入口符号 `0x00A13008` |
| 语言包 | `out/NOVALANG_NAVV13.BIN` **75,008 B** `7a5365dd…c51fc1f`，与 navv10/11/12 **逐字节相同**（navv13 不加词条；三个新行在中文包里回落英文） |
| 父级 | navv12 封尾 `f575485f…0ded021` / 裸包 `74eb284a…591e5b69`（构建门禁钉死） |
| 新断言 | **227 条**（静态 47 + 打包/格式 39 + 钩子/relay 91 + 整机 50），**0 failed** |
| 父级等价基线 | navv12 自己的 `test_navv12_equiv.py` 直接对拍 navv13↔navv12：**101 条全过**（8,388,608 B 帧逐字节、日志、6 补丁字、store 审计、文件集、8 场景） |
| 父级门禁 | navv12 发布 guard 57 + navv11 发布 guard 51 + 收尾再跑 navv12 guard 57 = **165 条**，0 failed |
| 构建检查合计 | **493 条，0 failed** |
| packer 与 NOVA | **逐字节一致**：同一张表（恒等 / 非对称渐变 / 随机 / 平表 / 全 63 / 稀疏单节点）在 armv7 目标码上 2916 B 完全相同；第三方轴主序在同一张表上 **727/729 节点不同** |
| flags | **0x07**（GX9 的 apply 把 flags 拆成 bit0/bit1/bit3；0x05 与 0x07 只差 bit1，0x05 = 只出色度） |
| 钩子 | 站点 `0x0403F31E`（`bl 0x0403E990`，apply 唯一的 `bl` 调用点）→ 8 B 跳板 `0x03E9F0EC` → 载荷里的 `lut3d_relay` |
| 钩点语义 | relay 写表/标志/签名后**调用固件自己的 apply**；LR 仍是 `0x0403F322`，与原来的 BL 返回语义完全一致 |
| 菜单 | Looks 页：`LUT On/Off`（真写 flags/mode）、`LUT select`（内置恒等表 / `a:\NOVALUT.BIN`）、`LUT strength`（`*` 预览） |
| LUTPROBE | 只读：日志给出 kind0/kind1 的 slot0/1 的 `valid,unit,flags,value,mode,sig0,sig1,serial`，**0 次写** |
| LUTHOOK=0 / LUTPROBE=0 | 与 **navv12 逐字节等价**：同一帧 0x800000 B、同一日志（只差 `gxld=`/`seal=` 这类“镜像自身”字段）、站点/跳板/段窗口 0 写（`test_navv13_lut.py` E 组 + navv12 自己的 101 条等价套件） |
| 真机跑过吗 | **没有**。所有结论是字节级/反汇编级/unicorn 级；真机效果、GX9 上的子格角序与轴名**未证实**（§8） |

---

## 1. 这一版到底做了什么

navv12 的菜单已有 13 页，其中第 7 页 `Looks`（`nav_pages_v8.c` 的 `R_LOOKS`）是 7 行
**只显示**：Cinelike / L.Monochrome / Grain / Film WB / … —— 因为 NOVA 的 `lut3d.c` 没有移植，
页面上没有任何一行能改相机。navv13 把这条产品缺口补上：

1. **表与段**（`lut3d_lite.c`）：NOVA `lut3d_pack()` 的 8 个奇偶子格打包 + GX9 的 section
   写入（flags `0x07`、value `0`、mode `7`、签名）；
2. **钩**（`lut_hook.c`）：`0x0403F31E` 的 4 字节 BL 改到 `0x03E9F0EC` 的 8 字节跳板；跳板
   绝对跳到 `lut3d_relay`；relay 在**不改 LR**的情况下写段并调用固件自己的 `0x0403E990`；
3. **菜单**：Looks 页三行——`LUT On/Off`（真写）、`LUT select`（恒等 / 卡表）、
   `LUT strength`（`*`，未实现）；确认时由 `v13_looks_commit()` 调引擎；
4. **只读探针**：`LUTPROBE=1` 读四个已知槽并打日志，**一个字节都不写**；
5. **卡上表**：`tools/gen_lut_bin.py` 把 `.cube`（17³/33³ 或任意 n）转成我们自己的
   `NOVALUT.BIN`（32 B 头 + 729×4 节点 + CRC32 + 签名种子）。

### 1.1 为什么是 `image+0x14E4`，不是 `0x205C`

`0x205C = 0x14E4 + 0xB78`，正好落在 8 字节签名之后，是 builder 另写的 0xA8 字节块；它到
image 末尾只剩 0xB0，**装不下 729×4 = 0xB64**。`0x14E4` 是 5 处 `movw` + 两条 apply 共同指向的
section，长 0xB78。证据：`reports/lut-debug-2026-12-09.md` §2.3、`reports/lut-audit-2026-12-09.md`。

### 1.2 为什么 flags 是 `0x07`

`0x8403E990`（按项目的运行时坐标 = `0x0403E990`）逐字段拆 flags：

```asm
ldrb r0,[r4,#4] ; and r0,r0,#1       -> bit0
ldrb r0,[r4,#4] ; ubfx r0,r0,#1,#1   -> bit1
ldrb r0,[r4,#4] ; ubfx r0,r0,#3,#1   -> bit3   （bit2 从未读）
```

`0x840466C4` 合成 `control = b0 | b1<<1 | b0<<2 | b3<<3` 写 `0x7C028E00`。`0x05` 与 `0x07`
**只差 bit1**；GX80 实测 + 第三方 GX9 路线都说 `0x07` 才是完整 LUT（`0x05` 只出色度）。
`0x841D10D4` 还对 `flags == 7` 做了独立分支——固件自己把 7 当档位。

---

## 2. packer：与 NOVA `lut3d_pack` 逐字节一致

`lut3d_lite.c:lut3d_pack()` 是 `repo/developer/src/lut3d.c` 的逐行移植（`grp_order = {0,4,1,2,5,6,3,7}`，
`d = parity(b,c,a)`，子格内 `i 外 / k 中 / j 内`）。`test_lut3d_pack.py` 把**原始 NOVA 文件**
（`-Dlut3d_pack=nova_lut3d_pack`，源码未改）和我们的实现分别编成 armv7 目标码，在同一 unicorn
里跑同一张表，比较 2916 B：

| 表 | 结果 |
|---|---|
| 恒等 | 2916 B 相同 |
| 非对称渐变 | 2916 B 相同 |
| 随机 6-bit | 2916 B 相同 |
| 平表（全 32） | 2916 B 相同 |
| 全 63 | 2916 B 相同 |
| 729 个稀疏单节点（每 37 个取一个） | 全部相同 |

同一张非对称表换成第三方的**轴主序** `n=(iy*9+icb)*9+icr`：**727/729 节点不同**（恒等表也
727/729 不同）。恒等表在两种顺序下都能被**各自的逆**还原成恒等，所以只跑“cube→pack→unpack”
的回归抓不到这个差异；唯一能抓住的是本节这种**跨 packer 逐字节**对比。测试同时断言：
NOVA 序和轴主序各自 self-roundtrip 都过（说明他们的回归为什么看不见）。

---

## 3. 钩：一个 BL、8 字节跳板、一次尾调用

```
0x0403F31E  bl 0x0403E990      （原始：ff f7 37 fb）
            ↓ 改成
0x0403F31E  bl 0x03E9F0EC      （本版：0xFEE5F65F，±16 MiB 内）
0x03E9F0EC  ldr.w pc,[pc,#0]   （8 B：df f8 00 f0 + <lut3d_relay|1>）
            ↓
lut3d_relay(r0 = image+0x14E4)  （载荷内，0x00A1C08C）
    · 菜单 OFF：什么都不写，只调用 0x0403E990
    · 菜单 ON ：2916 B 表 → sec+0x0C；flags=0x07；value=0；mode=7；签名=serial
    · 然后调用固件自己的 apply（LR 仍是 0x0403F322）
```

**为什么这样能保住 BL 语义**：原站点 `bl` 把返回地址 `0x0403F322` 放进 LR。跳板用
`ldr.w pc` 跳走，**不碰 LR**；C relay 的函数序言把 LR（= `0x0403F322|1`）压栈，调用 apply 后
用 `pop {pc}` 回到它。relay 内部的 apply 调用地址由 LR 反推
（`apply = LR - 0x992`），因此**运行在 `0x0…` 还是 `0x8…` 别名都成立**，镜像里也不出现
错误的 `0x8403E990`/`0x8403F31E` 常量（`check_navv13.py` 断言）。

**钩子里没有**：SD 读取、浮点、阻塞调用、分配。表在 entry 里从卡上读进 RAM
（`lut3d_init()`），relay 只做整数拷贝。`check_navv13.py` 对 relay 的反汇编断言无 VFP/NEON、
无 `fs_*`/`dly_tsk`/`icache_invalidate_all` 调用。

**fail-closed 安装**（`lut3d_hook_install()`）：
① 站点 + 两个邻居逐字节比对（`movw r0,#0x14E4` / `add r0,r4` / `mov r0,fp`）；
② 跳板槽必须是 `0xFF` 或**我们自己上一趟的跳板**（adopt，就地刷新，绝不擦）；
③ BL 编码后再解码回槽地址；
④ 写跳板/站点后各自回读；站点写坏立即用原字写回。
任何失败返回 `0x6x`，站点保持原样。**释放**：只有站点仍是我们那个 BL 才恢复
（走 `gx9_code_write`：IRQ_LOCK + DCCMVAC + ICIALLUIS/ICIALLU + BPIALLIS/BPIALL + 回读），
跳板**保留**（P0：别的核可能还握着旧分支），section 的 flags/value/mode/签名写回安装时快照。

---

## 4. 菜单（Looks 页 = 第 7 页）

| 行 | 行为 |
|---|---|
| `LUT On/Off` | SET 进编辑，UP/DOWN 选 OFF/ON，再 SET。ON：`lut3d_menu_apply(1, sel)` 立即写 flags `0x07`、value 0、mode 7 和当前表；OFF：flags 0 / mode 0。`LUTHOOK=1` 时 relay 在**每次固件 push** 上保持同一张表 |
| `LUT select` | `Identity`（内置 729×3 恒等表）或 `Card file`（`a:\NOVALUT.BIN`）。卡表只在安装期读/验一次（magic/version/size/mode/flags/CRC/节点范围），钩子里不再读卡。没有卡表时确认会被拒绝（`LUT_WHY_NOCARD`，行回退 + “No card LUT”） |
| `LUT strength` | **`*` 预览**：引擎没有强度旋钮，确认只提示 “Preview only”，不写任何东西（`nav_page_row_preview()` 里唯一的 per-row 例外） |

确认失败会把行值恢复成 SET 时的值，屏幕不会显示引擎拒绝的状态。

> **OFF 的精确语义**：确认 OFF 时立即把 flags/mode 写成 0/0（这是 LUTPROBE 能读到的“变化”）；
> 此后 relay 在 OFF 下是**纯直通**——它只调用固件自己的 apply，不再改写 section。所以相机的
> Photo Style 自己的 ROM LUT/风格不会被我们“关掉”，我们的自定义表也不会被应用。想要“每帧都
> 强制关掉相机自己的 LUT”不是本版的行为，也没有在真机验证过。

---

## 5. 卡上的表：`NOVALUT.BIN`

`tools/gen_lut_bin.py`：

```
python tools/gen_lut_bin.py --cube my.cube --out NOVALUT.BIN [--serial 0x...]
python tools/gen_lut_bin.py --identity --out NOVALUT.BIN
python tools/gen_lut_bin.py --inspect NOVALUT.BIN
python tools/gen_lut_bin.py --selftest
```

格式（**2948 B**，小端）：

| 偏移 | 内容 |
|---:|---|
| 0 | `"NVLUTBIN"`（8 B） |
| 8 | u16 version = 1 |
| 10 | u16 header size = 32 |
| 12 | u32 nodes = 729 |
| 16 | u32 mode = 7 |
| 20 | u32 flags = 7 |
| 24 | u32 serial（签名种子；落在被比较的字节上） |
| 28 | u32 CRC32（bytes 32..2947，zlib 多项式） |
| 32 | 2916 B = 729 × {u16 a, u16 bc}，**NOVA 奇偶子格序**（a=Y；bc = Cr \| Cb<<6） |

`.cube` 转换：9³ 格点是 BT.601 full-range YCbCr（Y=32·iy，Cb/Cr=32·n−128），先反算 RGB，
三线性采样 cube，再用 NOVA `cube.c` 的同一条整数流水线（19595/38470/7471、36984、46745）
量化到 6 bit；17³/33³ 都接受。`--identity` 生成的 2916 B 与目标 C packer **逐字节相同**
（`test_lut3d_pack.py` 断言），33³/17³ 的转换表也与 C packer 逐字节相同。

---

## 6. 日志（只有 LUTPROBE/LUTHOOK 至少一个非 0 才出现）

```
lutprobe=0/1 luthook=0/1 lutst=1|0x6x luton=0/1 lutsel=0/1 lutcard=0/1
lutw=N lutf=N lutr=N lutrel=0|0x7x lutflags=0x07 lutmode=7
lutk0i0=valid,unit,flags,value,mode,sig0,sig1,serial
lutk0i1=… lutk1i0=… lutk1i1=…
```

- `lutst`：0 = 没装/未请求；1 = 已装且回读通过；`0x6x` = fail-closed 拒绝码
  （`0x61` 站点/邻居、`0x62` 跳板槽、`0x64` BL 编解码、`0x65` 回读、`0x66` 站点回读、
  `0x67` 卡文件缺失/短、`0x68` 头/CRC、`0x69` 节点范围、`0x6A` 菜单要卡表但没有）；
- `lutw` 菜单写段次数；`lutf`/`lutr` relay 进入/写表次数；`lutrel` 释放结论（0/0x71/0x72/0x73）；
- `lutk*` 是 **LUTPROBE** 的只读快照；`valid=0` 表示槽指针不在 RAM 窗口/未对齐。

---

## 7. 构建门禁：为什么“没动 navv12 及以下”是哈希而不是承诺

`build_navv13.sh` 在构建前后各做一次：

1. **受保护源码清单**（`port/gx9/navv2…navv12`、`novahold`、`novanav`、`hookdraw`、`repo` 的
   路径/大小/mtime；`out*`/`__pycache__` 剪掉）；
2. **16 个 BIN 的 sha256**：9 个已发布（NOVAHOLD…NAVV5 里的 9 个）+ navv6…navv10 +
   navv11 + navv12；任一变化就拒绝出包；
3. 父级 navv12 的封尾/裸包哈希（`f575…` / `74eb…`）单独再钉一次；
4. 语言包必须是 navv12 的 `7a5365dd…`（75,008 B）；
5. 链接两次逐字节相同；封尾两次逐字节相同；entry 必须是 `0x00A13008`；
6. `test_navv12_guard.py` 与 `test_navv11_guard.py` 各跑一遍（父级/祖父级发布 guard）；
7. 收尾再跑一次清单 + 16 BIN + navv12 哈希。

本版另外**新增**了 `port/gx9/check_card_cfg.py` 的两个键（`LUTPROBE`/`LUTHOOK`），是纯增量：
其他卡包的 CFG 里没有这两个键，行为不变。

---

## 8. 未证实 / 证据边界（真机没跑过）

| 结论 | 级 | 说明 |
|---|---|---|
| section 起点/字段宽度、0x07 的控制位语义 | A | 反汇编 + 上游/第三方交叉；`check_navv13.py`/`tests` 复算 |
| packer 与 NOVA `lut3d_pack` 逐字节一致 | A | 目标码对拍（本版新增，唯一能抓 727/729 的测试） |
| 钩子安装/释放/SMP 发布/回读 | A（离线） | unicorn 跑真 C + 真字节；真机未跑 |
| 菜单 On/Off 真写 flags/mode、探针能读到 | A（离线） | 整机 unicorn，写窗口 hook 计数；真机未跑 |
| LUTHOOK=0/LUTPROBE=0 与 navv12 等价 | A（离线） | 帧/日志/站点/段窗口逐项；真机未跑 |
| GX9 上 8 个子格角序 `{0,4,1,2,5,6,3,7}` | C | 只在 GX80 验证过；我们与 NOVA 一致，但“NOVA 在 GX9 上也对”未证实 |
| 轴名 a=Y / b=Cr / c=Cb、9 级输入域 BT.601 full range | C | 上游 LIKELY/假设；判定实验见 `reports/lut-debug-2026-12-09.md` §6.3 |
| `0x0403F31E` 单点钩在 GX9 取景+JPEG 双生效 | C（他人真机） | 第三方 GX9 路线有 JPEG 证据；我们**未**真机复验 |
| 菜单直接写 section（LUTHOOK=0 时）的持续性 | C | 固件下一次 build 会重写；要“每帧生效”必须 LUTHOOK=1 |
| **navv13 → 旧版（navv11/12）同一 boot 回退** | 已知限制 | 旧版的 `slot_is_our_stub()` 要求 `STUB_SLOT+76..+103` 全 `FF`，不认我们在 +84 的 8 B 跳板；先跑过 navv13 再插旧卡，旧版会在主钩子 install 处 **fail-closed REFUSE（不写任何字节）**。反向（旧版→navv13）没问题，navv13 会 adopt。**回退旧版请先关机重启**（RAM 清空） |
| 段数据写与 AVIO 读的并发撕裂 | C | 钩子路径与固件 apply 同上下文（NOVA 同构做法）；UI 上下文的一次性菜单写未验证撕裂窗口 |

**第一次真机建议**：先跑 `GX9卡-navv13-LUT探针`（`LUTPROBE=1`，LUTHOOK=0）——它零写、只读，
先把四个槽的 `mode/flags/签名` 打出来；确认 `mode` 与 `flags` 的现状后，再跑
`GX9卡-navv13-LUT`（LUTHOOK=1）并用 Looks 页把 LUT 打开。如果只看日志、不想有任何代码补丁，
探针卡就是完整答案。

---

## 9. 文件

| 文件 | 作用 |
|---|---|
| `lut3d_lite.c/h` | NOVA packer 移植 + section 写/关/签名/校验 + 恒等表 + 节点索引 |
| `lut_hook.c/h` | 卡表加载/校验、LUTPROBE、菜单状态与 live 写、BL 编码/解码、跳板安装/释放、`lut3d_relay` |
| `navanav.c` | +LUTPROBE/LUTHOOK 两个 CFG 键、entry 初始化、安装、四条退出路径释放、日志、Looks 页确认 |
| `nav_pages_v8.c` | Looks 页改成 LUT 三行；`nav_page_row_preview()` 的唯一 per-row 例外 |
| `test_lut3d_pack.py` | 原始 NOVA 源码 vs 本实现（armv7 目标码同表 2916 B 对拍）+ 格式/签名/节点几何（39 条） |
| `test_lut3d_hook.py` | 真 C 模块在 unicorn：fail-closed、adopt、release、relay BL 语义、卡表、探针（88 条） |
| `test_navv13_lut.py` | 整机 payload：LUTPROBE/LUTHOOK/四条退出路径/菜单/等价（50 条） |
| `check_navv13.py` | 静态门禁：入口/封尾/符号/relay 无浮点无文件 IO/字符串/别名（47 条） |
| `mk_cards_navv13.py` | 两张桌面卡 + `check_card_cfg` + 封尾 verify |
| `apply_v13_lut_edits.py` | 把本版 19 处 hunk 脚本化地重放到 navv12 的新副本（同步用，可复现） |
| `build_navv13.sh` | 全离线构建 + 门禁 + 封尾 + 测试 + 发卡 |
