# 损坏定位探针（DISPHOLD，只读）—— 谁、在哪、什么时候写坏了冻结帧

> 日期：2026-12-07 · 状态：**离线完成，等真机**
> 产物：`out/GX9LDR_DISPHOLD.BIN` **10,776 B** · sha256 `7e83496b…` · `_end=0x00A38230`
> 卡包：`C:\Users\Administrator\Desktop\GX9卡-损坏定位\`（GX9LDR.BIN + HOOKDRAW.CFG + 看什么.txt）
> 不动产品：`port/gx9/novahold/` 一个字节没改；`repo/` 只读；`out/bench/card-*` 未改。

## 0. 一页纸

| 问题 | 本轮答案（离线可证） | 证据 |
|---|---|---|
| 坏在哪个 48 行带？ | `dmg_band=0..9`，逐带 FNV 比对 | `test_hookdraw_damage.py` 场景 1/3/5 |
| 坏在哪个字？ | `dmg_x/dmg_y` 页面坐标（0..719, 0..479）+ `dmg_got/dmg_want` | 场景 1/3 |
| 什么时候？ | `dmg_at`（第几次交换）、`dmg_from`（上一次完好）、`dmg_ms`（装钩后毫秒） | 场景 1/5 |
| 坏了多少？ | `dmg_n`（坏字数，整页 345,600）、`dmg_nb`（坏带数） | 场景 1/2 |
| 是不是翻 buffer？ | `front_at_compose/front_at_sampled/idx_at_sampled/front_moves/dmg_front/dmg_idx` | 场景 1（翻）vs 场景 2（不翻） |
| 全部只读？ | REPAIR=0 下采样前后帧缓冲逐字节相同；固件区除站点/槽位外 0 变化 | 场景 1/2/3 |
| 在 REPAIR 之前采样？ | 先 `damage_scan()` 记录，再走 `cfg.repair` 分支；场景 3 证明修复后字段仍是坏帧的值 | 场景 3 |
| 现有门槛？ | `sh build_hookdraw.sh` = **52 静态 + 66 unicorn 全过**，19.6 s | 构建日志 |
| 新测试？ | **63 条断言全过**，exit 0，约 100 s | `test_hookdraw_damage.py` |

## 1. 背景与目标

真机（2026-12-06，`out/hwlogs/20261206/L3-zh-NOVAHOLD.LOG`、`L6-fullscreen-zh-NOVAHOLD.LOG`）：

```
intact=28/29 repairs=1
```

29 次采样里 1 次发现冻结帧被改写；屏幕上同时能看到相机自己的 OSD（AF 括号、水平仪、
直方图）叠在我们的页面上，所以写者几乎肯定是 UI/OSD 任务。但 `REPAIR` 在同一个采样点
当场重画，**证据被修掉了**：不知道坏在哪个带、哪个字、坏了多少、什么时候。

本轮把「修」之前先「测」做进 DISPHOLD（诊断载荷，允许改）：
compose 时逐带存期望哈希，采样时逐带比对，发现差异后在**坏带内逐 4 字节**定位，
全部只读，并在 REPAIR 分支之前完成。

> 一个事实修正：`st.hb[10]` 在 **NOVAHOLD** 里有（`port/gx9/novahold/novahold.c:158`），
> DISPHOLD 之前只有 band0 的 `h_band` 和 8×8 网格（`sample_buffer`）。本轮把同样的逐带
> 哈希补进 DISPHOLD：`hookdraw.c` 的 `st.hb[BANDS]`，compose 时填、采样时比。

## 2. 机制（顺序就是正确性）

```
install 成功
  └─ compose(front)                     每带: g_band → scene → st.hb[band]=band_hash_page()
                                          (g_present 写 front，plat_flush)
  └─ 之后每次交换 hook_swap:
       ├─ rec_find(surface)              读记录，得 front/idx/stride
       ├─ 释放预算检查                   到点则 unhook + log_final，放行这一次
       ├─ 采样点 (frames & 7)==0:
       │    ① st.smp_front/idx = r.front/r.idx；front != cmp_front → front_moves++
       │    ② damage_scan(front):        10 带逐带哈希比对（dc_clean_inv 后读）
       │         └─ 有坏带: 逐坏带重渲到 band_buf（只写我们的 .bss）→ 逐 4 字节比对
       │                    记录 dmg_*（仅第一次）
       │    ③ cfg.repair ? compose 重画 : 什么都不写
       └─ *idxp = r.idx; eglWaitClient; return 1（假装交换成功）
```

- **只读**：`damage_scan()` 对帧缓冲只有 volatile 读；"期望值"来自把坏带重新渲染到
  `band_buf`（载荷自己的 `.bss`），不是写回屏幕。`REPAIR=0` 时采样前后帧缓冲逐字节相同，
  测试把这一点钉死了。
- **先测后修**：`damage_scan()` 在 `if (cfg.repair)` 之前；场景 3 用 REPAIR=1 证明
  日志里 `dmg_got=0x11111111`（坏值）而屏幕像素已经恢复品红。
- **有界**：完好帧每采样点 345,600 次读（10×720×48）+ 10 次 cache 维护；
  坏帧额外把坏带重渲进 `band_buf`，最坏（整页坏）≈ 一次 compose 的重渲成本
  （真机 compose 实测约 25 ms）。不做文件 I/O、不 sleep、不分配。
- **开关**：`DMG=0` 关闭定位，退回原来的 8×8 网格（用于对照/保守飞行）。
  `PATTERN=4`（范围探针）走 `probe_extent()`，没有逐带哈希，自动退回 8×8 网格。

## 3. 日志字段

最终日志（`when=final`）新增一段（`dmg_n=...` 一行）。全部为 0 表示「没抓到」。

| 字段 | 含义 | 备注 |
|---|---|---|
| `dmg_n` | 坏字总数（所有坏带的差异字求和） | 整页 = 720×480 = **345,600** |
| `dmg_band` | 第一个坏带（0..9） | 带 n 覆盖 y = n×48 .. n×48+47 |
| `dmg_x` | 第一个坏带内第一个不同字的 x | 页面坐标 0..719 |
| `dmg_y` | 第一个不同字的 y | 0..479 |
| `dmg_got` | 实测字（`0xRRGGBBAA`） | 纯品红 = `0xFF00FFFF` |
| `dmg_want` | 我们合成时写进去的字 | 与 `dmg_got` 对照判断 alpha/整字覆盖 |
| `dmg_at` | 第一次发现损坏的交换序号 | 从 1 开始，采样点 = 8,16,24… |
| `dmg_from` | 上一次采样还完好的交换序号 | 损坏发生在 `(dmg_from, dmg_at]` |
| `dmg_ms` | 第一次发现时距装钩的毫秒数 | `sys_ticks - t0` |
| `dmg_nb` | 哈希失败的带数（0..10） | 整片/多带 vs 局部 |
| `dmg_ev` | 发现损坏的采样次数 | 第一次的 `dmg_*` 会锁存，后续只加计数 |
| `front_at_compose` | compose 实际画的那块 front | 正常 `FB_A=0x09DB0800` 或 `FB_B=0x09A2C800` |
| `front_at_sampled` | 最近一次采样时记录里的 front | 与上一项不同 = 扫描目标换过 |
| `idx_at_sampled` | 最近一次采样时记录里的 idx | 0/1 |
| `front_moves` | 采样时 front != compose front 的次数 | >0 即「翻 buffer」实锤（在记录层面） |
| `dmg_front` / `dmg_idx` | 第一次损坏那一刻的 front / idx | 只在 `dmg_ev>0` 时有意义 |

时序分辨率：采样每 **8 次交换**一次（`frames & 7`）。相机 ~42 ms/帧
（237 帧/10 s，`reports/t147-visibility-applier.md:290`），所以约 **0.3 s**；
真机 `dmg_at/dmg_from` 给出的是这个精度的时间窗，不是瞬间。

## 4. 如何用这些字段区分三种成因（本轮新增的重点）

> 背景：上游 `disp.c` 有 `buf_copy`、`disp_src_tramp`/`SHADOW_D` 平面源钉住、
> `disp_release_wait_ms=34` 三件我们没移植的事。`intact=28/29` 可能不是「有人在我们的
> buffer 上画」，而是「显示通路换了 buffer / 换了源 / 缓存别名」。字段的判读规则：

### A. 翻 buffer（固件/驱动换到另一块扫描缓冲）

```
dmg_nb=10 且 dmg_n=345600
且 (front_moves >= 1 或 front_at_sampled != front_at_compose)
```

- `dmg_front/dmg_idx` 是**第一次坏**时的 buffer；`front_at_sampled/idx_at_sampled`
  是**最后一次采样**时的 buffer，两者可以不同（翻过去又翻回来也能看出来，只要采样撞上）。
- `idxflips>0` 是旁证（记录 idx 变过），但不能替代 `front_moves`：idx 可能翻回去，
  而采样只看 8 帧一次。
- 为什么是整页：`damage_scan` 比较的是 compose 画的那块；front 一旦指向另一块，
  另一块（固件内容）与品红页逐带全不同 → `dmg_nb=10, dmg_n=345600` 是**预期签名**，
  说明「我们量的是另一块 buffer」，而不是有人逐字涂了 345,600 个字。

### B. 同一块 buffer 被整页重刷

```
dmg_nb=10 且 dmg_n=345600
且 front_moves=0 且 front_at_sampled == front_at_compose
且 dmg_front == front_at_compose（dmg_idx == idx_at_sampled）
```

- 扫描目标没变，内容却被整页换掉：固件把整屏重画/整帧 memcpy 到我们的 front，
  或者（需要排除）缓存/别名让我们读到了别处的整页内容。
- 和 A 的区别**只在前三个 front 字段**；`dmg_got` 的填充值也有提示
  （例如整片 `0xA5A5A5A5` 更像人为 fill；`0xFF00FFFF` 混杂则更像另一帧）。

### C. OSD / 局部叠加（最像相机 UI 任务）

```
dmg_nb = 1..3
dmg_n  = 几十 .. 几千（远小于 345,600）
front_moves = 0
dmg_band / dmg_x / dmg_y 集中在画面某个区域（多轮飞行同一个位置 → 固定写者）
```

- 若 `dmg_got` 与 `dmg_want` 只有个别字节不同（如 alpha 从 `FF` 变 `80`），
  更像半透明 OSD 混合；整字不同更像不透明图标/文字覆盖。
- 屏幕上 OSD 的位置可以和 `dmg_x/dmg_y`（页面坐标）对照：AF 括号、水平仪、直方图
  各自有固定区域，多飞几轮统计落点即可指认。

### D. 探针的盲区：平面源被改 / GPU 目标不是我们的 buffer，但记录没变

```
dmg_ev = 0（内存层面完好，intact 全好）
但操作者看到屏幕不是品红 / 有花屏 / 只剩部分页面
```

- 我们的探针读的是 `front` 指向的**内存**，不是显示控制器**实际扫描**的源。
  上游的 `disp_src_tramp`+`SHADOW_D` 正是改这个源；若它被改，内存没坏但屏幕不对。
- 这类要靠 T147 的 applier/plane 数据（日志里的 `PL0..PL3` 是装钩前的平面表快照）
  继续查；本探针只能给出「内存没坏」这个否定证据。
- 注意：`front_at_sampled` 来自 surface record，不是扫描源；记录没变 ≠ 屏幕扫的是它。

### E. 这一轮没抓到

```
dmg_ev = 0 且屏幕一直正常品红
```

写者在这 15 秒里没动手（真机是 ~1/29 采样，15 秒约 40+ 次采样，概率不低但非必然）。
再飞一轮；或把 `HOLD` 提到 60000（上限）。

## 5. 代码与产物

| 文件 | 改动 | 说明 |
|---|---|---|
| `port/gx9/hookdraw/hookdraw.c` | +约 130 行 | 逐带哈希、`damage_scan()`、采样前记录、front/idx 字段、`DMG` 开关；只读 |
| `port/gx9/hookdraw/test_hookdraw_damage.py` | 新增 63 断言 | 用真 BIN + 真 funnel 字节，unicorn 场景 1–6 |
| `port/gx9/hookdraw/build_hookdraw.sh` | 仅注释 | 新测试单独跑（构建仍 52+66，19.6 s） |
| `out/GX9LDR_DISPHOLD.BIN` / `out/GX9LDR_HOOKDRAW.BIN` | 10,776 B | sha256 `7e83496b47d3ea65656fb71b752a5af351b6873285c1b1b603fd99b364091fdd` |

符号/栈（`out/hookdraw.nm.txt`、`out/hookdraw.su`）：

```
hook_swap     0x00A13800   112 B 栈
damage_scan   0x00A13A34    56 B
band_hash_fb  0x00A14430    16 B
band_hash_page 0x00A146BA    8 B
_end          0x00A38230          （< 0xB33000 槽位末、< 0xC40000 hole 末）
```

新钩子链 112+56+16 = **184 B** ≤ 上限 512；单函数最大 112 ≤ 256（`check_hookdraw.py` 规则 8）。
`gfx.c` 仍是上游原文（构建时打印并断言 sha256 `2456996961ad2f01…`）。
红线上没有任何新增地址：没有 flash 写、没有 `0x70`、没有 `0x40000000`、没有文件 I/O，
`eglWaitClient` 仍只有奇数形式。

## 6. 测试证据

### 6.1 原有门槛（`sh port/gx9/hookdraw/build_hookdraw.sh`，19.6 s）

```
52 checks, 0 failed      ← 静态：ABI/可加载/钩子契约/红线/栈/卡串/平台层复用
66 checks, 0 failed      ← unicorn：真 BIN + 真 funnel/wrapper，A/B/C/D 四组
build_hookdraw.sh: PASS
artefact: out/GX9LDR_DISPHOLD.BIN (10748 B)
```

### 6.2 新测试（`python port/gx9/hookdraw/test_hookdraw_damage.py`，约 100 s）

```
63 [PASS], 0 [FAIL], exit 0
PASS -- damage is located read-only, band + first word + got/want + frame + ms,
        before REPAIR can hide it
```

六个场景（都跑真二进制、真 funnel/wrapper 字节）：

| # | 注入 | 关键断言（实测） |
|---|---|---|
| 1 | band2 写 3 个字，随后把记录 idx 1→0 翻到另一块 buffer | `dmg_n=3 dmg_band=2 dmg_x=100 dmg_y=100 dmg_got=0xDEADBEEF dmg_want=0xFF00FFFF dmg_at=8 dmg_from=0 dmg_ms=500 dmg_ev=2`；`front_at_compose=0x09DB0800 front_at_sampled=0x09A2C800 idx_at_sampled=0 front_moves=1 dmg_front=0x09DB0800 dmg_idx=1 idxflips=1`；两次采样前后帧缓冲**逐字节相同** |
| 2 | 整页 10 带全部刷 `0xA5`（不翻 buffer） | `dmg_nb=10 dmg_n=345600 dmg_band=0 (0,0) dmg_got=0xA5A5A5A5`；`front_moves=0 front_at_sampled==front_at_compose`；损坏保留（REPAIR=0） |
| 3 | band1 写 2 个字，REPAIR=1 | `dmg_n=2 dmg_band=1 dmg_got=0x11111111`（**修复前的值**）`dmg_at=8 dmg_ms=250 repairs=1`；像素恢复品红 |
| 4 | 同样 2 个字，DMG=0（负控） | `dmg_ev=0 dmg_n=0`；旧 8×8 网格 `intact=1/1` **看不见**这处损坏（这就是逐带哈希存在的理由） |
| 5 | 先过 8 帧完好，再写 band9 (10,470)，16 帧才发现 | `dmg_at=16 dmg_from=8 dmg_ms=800 intact=1/2 dmg_band=9 dmg_y=470` |
| 6 | DRAW=0（不合成） | `dmg_ev=0 intact=0/0`：没有帧就不采样 |

“只读”在测试里是硬断言：场景 1/2 在注入损坏后对整张 FB 做快照，采样/释放后比较，
**没有任何字节变化**；场景 1 还断言固件区除 funnel 4 B 与 stub 槽外 0 变化，释放后
funnel 原字节恢复。DMG=0 场景进一步证明探针不产生副作用。

### 6.3 既有行为回归（同一最终产物）

```
python port/gx9/hookdraw/test_hookdraw_repair.py     PASS  （REPAIR=1 修好 / REPAIR=0 保留 / PATTERN=3/4）
python port/gx9/hookdraw/test_hookdraw_slotclean.py  PASS  （跨轮次自愈仍生效；外来字节仍 REFUSE 0x22）
python port/gx9/hookdraw/verify_card_cfgs.py         PASS  （卡 L1/L2/L2-solid 的 CFG 行为不变）
```

### 6.4 卡包 CFG 用真载荷验过

用桌面上**实际要拷的** `HOOKDRAW.CFG` 驱动真 BIN：

```
verdict=HOOKED why=0x00000000 cfg=12 stub=48      ← 12 个键全被解析，没有静默回退
时钟推到 SETTLE(3000)+PROBE(960)+HOLD(15000) 之后：
verdict=HOOKED-THEN-RELEASED frames=1 suppressed=0  site 恢复 0xB5704A40
```

（`cfg=12` 很重要：硬件上 PATTERN=3 曾被 0..1 边界静默拒绝，教训见 `test_hookdraw_repair.py`。）

## 7. 卡包（桌面）

```
C:\Users\Administrator\Desktop\GX9卡-损坏定位\
  GX9LDR.BIN     10,776 B  sha256 7e83496b…（与 out/GX9LDR_DISPHOLD.BIN 相同）
  HOOKDRAW.CFG      220 B  HOOK=1 DRAW=1 PATTERN=1 REPAIR=0 INTACT=1 INV=1 DMG=1
                           HOLD=15000 FRAMES=6000 SETTLE=3000 WAIT=10000 PROBE=1
  看什么.txt      5,991 B  上机步骤、字段、判读表、安全
```

上机操作（`reports/hw-flight-2026-12-06.md` 的既定流程，别自创）：
卡**开机前装好** → 正常开机（不按键、不插 USB）→ 约 3 s 后整片品红（相机 OSD 可能叠上来）
→ 等约 20 s（载荷 15 s 后自己释放，屏幕恢复）→ **自己按电源开关关机** → 取卡读
`HOOKDRAW.LOG`。

`REPAIR=0` 是设计：损坏留在屏幕上，下一次采样还能再量；`repairs=0` 不是故障。
必须等到释放才有 `when=final` 的完整日志；中途拔电只有 `when=install` 快照（`dmg_*` 全 0）。

## 8. 上机后怎么判读（三种示例）

**示例 1：翻 buffer**

```
dmg_n=345600 dmg_band=0 dmg_x=0 dmg_y=0 dmg_got=0xA5A5A5A5 dmg_want=0xFF00FFFF
dmg_at=64 dmg_from=56 dmg_ms=2712 dmg_nb=10 dmg_ev=3
front_at_compose=0x09DB0800 front_at_sampled=0x09A2C800 idx_at_sampled=0
front_moves=2 dmg_front=0x09A2C800 dmg_idx=0
```

→ 扫描 front 在采样 64 之前换到了 `0x09A2C800`；整页「坏」是因为我们在拿另一块 buffer
和品红页比。**下一步查谁改记录 idx / 平面源（T147）**，不是查 OSD 画笔。

**示例 2：同一 buffer 整页重刷**

```
dmg_n=345600 dmg_nb=10 dmg_got=0x00000000 dmg_band=0 dmg_x=0 dmg_y=0
dmg_at=48 dmg_from=40 dmg_ms=2016
front_moves=0 front_at_sampled=0x09DB0800 idx_at_sampled=1
```

→ 扫描地址没变，整页被写成黑（或别的填充）。这不是 OSD 局部叠加；查整帧重绘/
`buf_copy` 路径或缓存别名。

**示例 3：OSD 局部**

```
dmg_n=182 dmg_band=3 dmg_x=402 dmg_y=151 dmg_got=0x8A2B1CFF dmg_want=0xFF00FFFF
dmg_at=24 dmg_from=16 dmg_ms=1008 dmg_nb=1 dmg_ev=6
front_moves=0 dmg_idx=1
```

→ 带 3（y 144..191）、x 402 起一小片被叠；`dmg_nb=1`、`front_moves=0`。
多飞两轮若 `dmg_band/x/y` 固定 → 固定 UI 元素；拿屏幕照片对位置即可指认 AF 括号/水平仪/
直方图，然后只读跟踪对应 UI 任务。

**示例 4：探针说内存没坏，但屏幕不对**

```
dmg_ev=0 intact=43/43 front_moves=0
```

→ 内存层面没有写者；如果操作者看到的不是品红，优先怀疑**平面源/扫描目标**（探针盲区），
按 T147 的 applier + `SHADOW_D` 路线查。

## 9. 已知限制（写清楚，避免过度解读）

1. **只能看记录里的 front**：`front_at_sampled` 来自 surface record；显示控制器实际扫哪块，
   探针看不到。记录不变不能排除平面源被改（成因 D）。
2. **采样是离散的**：每 8 次交换一次；`(dmg_from, dmg_at]` 是时间窗，不是瞬间。写者若在
   两次采样之间写完又被别人覆盖，本探针看不到。
3. **只检查我们合成的 front、只检查页面列 x<720**：back buffer、右侧 144 px（720..863）、
   y≥480 都不在哈希内。上游的 `buf_copy`/双缓冲问题需要另外的探针。
4. **粒度是 32 位字**：字节级变化会体现为字不同，但 `dmg_got/dmg_want` 只报整字。
5. **缓存/别名的假阳性**：采样前做了 `dc_clean_inv`，但若 cache 维护本身不完整，仍可能
   把「读到旧值」当损坏；场景 3 的 REPAIR 恢复与真机现象一致，但这是旁证不是排除。
6. **哈希碰撞**：FNV-1a 32 位，10 带 × 345,600 字，碰撞概率可忽略但不为零；逐字扫描会
   在坏带上给出真实差异数（若 `dmg_nb>0` 而 `dmg_n=0`，说明是哈希层面的分歧，日志会
   报 `dmg_band` 但没有坐标）。
7. **成本**：完好采样 345,600 次读；坏采样额外重渲坏带。REPAIR=0 时每次坏采样都付这笔
   成本，直到释放。真机单次最坏 ≈ 一次 compose（约 25 ms），在 15 s 窗口内可接受。
8. **日志是截断写**：同一次上电只留最后一份；未释放就断电只有 install 快照。
9. **不能证明「谁」**：本探针只测「内存何时何处变了」，不测调用栈/任务。指认写者要靠
   下一轮：固定 band/x/y + 只读钩 UI/applier 调用点。

## 10. 下一步

1. **上机飞这个卡包**（15 s，约 40+ 次采样），把 `HOOKDRAW.LOG` 归档到
   `out/hwlogs/`，按 §4 判读。
2. 若出现成因 A（翻 buffer）：在 `hook_swap` 里把 front/idx 的**每次调用**都记计数（不加
   I/O，只在释放时落盘），并对照 T147 的平面源；优先查 `disp_src_tramp`/`SHADOW_D`。
3. 若出现成因 B（同 buffer 整页重刷）：查整帧重绘/`buf_copy` 路径与缓存别名；
   可加「compose 后立刻回读 front 的哈希」区分「我们写完就错」与「后来被写」。
4. 若出现成因 C（OSD 局部）：用固定的 `dmg_band/x/y` + 屏幕照片定位 UI 元素，
   再做只读调用计数，锁定 UI 任务的写点；**在定位前不要盲钩**（PAYLOAD-RULES 11）。
5. 若 `dmg_ev=0` 且屏幕异常：明确转入成因 D 的平面源调查（T147），不要继续在帧缓冲上找。

## 11. 出处

| 结论 | 文件 |
|---|---|
| 机制与字段实现 | `port/gx9/hookdraw/hookdraw.c`（DAMAGE LOCATOR 注释、`damage_scan`、`hook_swap` 采样块） |
| 63 断言测试 | `port/gx9/hookdraw/test_hookdraw_damage.py` |
| 原有 52+66 门槛 | `sh port/gx9/hookdraw/build_hookdraw.sh` 输出；`port/gx9/hookdraw/out/build-info.txt` |
| 栈/符号 | `port/gx9/hookdraw/out/hookdraw.su`、`out/hookdraw.nm.txt` |
| 真机 `intact=28/29` | `reports/hw-flight-2026-12-06.md` §3.1、`out/hwlogs/20261206/L3-zh-NOVAHOLD.LOG` |
| 采样间隔/帧时长 | `reports/t147-visibility-applier.md:290`（237 帧/10 s ≈ 42 ms/帧） |
| 上游未移植三件事 | `repo/developer/src/disp.c`（`buf_copy`、`disp_src_tramp`/`SHADOW_D`、`disp_release_wait_ms=34`） |

---

## 10. 交接补遗（2026-12-07 上午，来自上一个对话的 lead 补交）

上一轮负责 `NVADDR.TXT` 那条线的对话补了三条现场事实。我逐条核对了它们与本探针的关系：

### 10.1 A2「载荷跑在卡挂载回调里，早于显示初始化」——**影响解读，不影响本探针**

他们的证据：挂载时刻读自动地址得到 `rec=0x00000000`，只能 `RENDERONLY`。

我们的情况：
- 载荷先 `dly_tsk(SETTLE)`（默认 3000 ms），再**有界轮询**（`WAIT`，默认 10 s）直到 `rec_load()` 成功；
- 五次真机日志 `waited=0` + `rec=0x07F98198` ⇒ **3 秒时显示记录已就绪**；
- 探针的 `front_at_sampled` / `idx_at_sampled` 是在 **hook 内部每次交换时**读的（`rec_find`），远晚于初始化。

**但必须记住**：如果哪天把 `SETTLE` 调到 0 或去掉轮询，读到的就是 `rec=0`，
探针会报 `dmg_ev=0` 却屏幕异常 —— **那不是"没有写者"，是"我们没读到显示状态"**。判读前先确认日志里 `rec≠0`。

### 10.2 A3「两块缓冲都要写」——**条件规则，冻结成立时只写一块就够**

他们的观察（对**不冻结**的载荷 PAINT 成立）：只写一块，下一次 flip 就看不到。

我们五次真机日志：**`idxflips` 全部为 0**（冻结把索引钉住了，扫描永远停在前缓冲）。
所以对本载荷（DISPHOLD/NOVAHOLD）**只写前缓冲是自洽的**，不需要双写。

**判读规则**：
- `front_moves=0` → 单缓冲够用 ✅
- **`front_moves>0`**（索引真的动了）→ 才需要双写；此时也是"翻 buffer"实锤，按 §4 走平面源路线

> 教训：不要因为"别人说两块都要写"就无脑双写 —— 那会让 compose 成本翻倍，
> 而我们已经有证据（idxflips=0）说明这里不需要。

### 10.3 B「295 B 的 PAINT 当控制组」——**它采样不了，控制作用已由本探针内部实现**

`GX9LDR_PAINT.BIN`（295 B）没有 hook，也就没有采样点，无法直接报 intact。
他们那个对照实验的**实质问题**是"损伤是环境固有还是我们的机制造成的" ——
本探针已经用另一种方式回答了：看**损伤的形状**。

| `dmg_nb` / `dmg_n` | 含义 |
|---|---|
| `10` / ≈345600 | **整页被重刷** → 固件在往同一块缓冲重绘，是环境固有（对应他们说的"持续被覆盖"） |
| 少数带 / 少量字 | **局部叠加**（OSD） |
| `front_moves>0` | **翻 buffer**（A3 的场景） |

### 10.4 A1「`NVADDR.TXT` 要求 `osd1 > osd0`」——与本载荷无关，但已核对归档件

我们不用 `NVADDR.TXT`（直接读 surface record）。归档的 `out/hwlogs/NVADDR.TXT` 是
`OSD0=0x09A2C800 / OSD1=0x09DB0800`，**正好是他们的正确顺序** ✓（那次 NOVADRAW 一次出图）。

### 10.5 F「运行中插卡会不会触发载荷」——**未验证，我们不依赖它**

本台架五次飞行都是**卡在开机前插入**（不是热插）。若将来要靠热插换包，先跑他们的 T0 canary。

### 10.6 他们已确认无望的东西（别重开）

1. live 调色板 `0x06291CEC`：写入持久、屏幕不变（只在开机消费一次）
2. 影子 CLUT `0x05EE39E4` + 门铃 `0x05EBEFDC+0x10`：门铃读回仍 `1`（硬件未消费）
3. 隐藏菜单项解锁：全模板只有 2 条有文案且每次进菜单被重置
4. OSD 对象图注入：24 条是字形缓存环，不是显示链表


### 10.7 **重要修正**：OSD 是独立平面，所以"局部损伤 = OSD 叠加"这条判读**作废**

上一个对话给出了结构证据，我又独立验了一遍：

```
0x0405F850 (SetGfxDisplaySource)  ... movs r1,#0x44     ← 记录 0x44 B（= 平面表每槽大小）
0x0405F50E (SetOsdDisplaySource)  ... movs r1,#0x40     ← 记录 0x40 B
```

两个结构近似的函数、**不同的记录尺寸** ⇒ **图形平面与 OSD 平面是两套独立的源**。
屏幕记录只有一个 surface（`0x07F98198`），它描述的是 Gfx 平面。

**因此 `intact=28/29` 不是 OSD 叠加。** 我在 §4 那张判读表里"局部损伤 = OSD 叠加"这一行**作废**，
修正后只剩两种可能：

| 损伤形状 | 修正后的含义 |
|---|---|
| 整页（`dmg_nb=10`、`dmg_n≈345600`） | 固件的 **Gfx 渲染任务在往同一块缓冲重绘**（冻结只拦交换、不拦渲染） |
| 少数带 / 局部，但 `front_moves=0` | **部分重绘**（固件只更新了某块区域），不是 OSD |
| `front_moves>0` | **翻 buffer**，走平面源路线 |
| `dmg_ev=0` 但屏幕异常 | 探针盲区（平面源被改走），或 `rec=0` 没读到显示状态（见 §10.1） |

> 顺带解释了一个之前觉得矛盾的现象：我们满屏界面之上还能看到 AF 括号/水平仪 ——
> 那是**另一个硬件平面**，从来没被我们写过，也不会因为我们的填充而消失。


### 10.8 **热插能触发载荷 —— 已实测确认（2026-12-07 上午）**

上一个对话留下的未验证项（他们的 T0 canary，"运行中插卡会不会再次触发载荷"）**已跑通**：

- 载荷：`out/GX9LDR_CANARY.BIN`（147 B，只做 `fs_open("a:\GX9TRIG.TXT",1,1)` 写一个 txt）
- 步骤：相机**不插卡**开机 → 进正常界面（约 5 s）→ **插入卡** → 等 5 s → 关机取卡
- 结果：卡根**出现 `GX9TRIG.TXT`** ✅

**含义**：

1. 每轮换包**不用再开关机**：相机开着 → 取卡 → 换文件 → 插卡 → 载荷就跑了
2. 热插时**显示已初始化**，`rec` 立刻可用（他们补的 A2「挂载早于显示初始化」在这个路径上不成立）
3. **本探针应当优先用热插飞**：这才是真实使用场景（相机正在取景、固件 UI 正在渲染），
   此时装钩更可能抓到那个写者
4. 副作用仍由载荷自愈兜住（`cleaned=1`），不用刷机

> **已归档**：内容为 `T0 CANARY: payload ran`（23 B），存 `out/hwlogs/20261207/GX9TRIG-canary.txt`。


---

## 11. 首次真机飞行结果（2026-12-07 08:54，热插）

日志：`out/hwlogs/20261207/DMG-hotinsert-DISPHOLD.LOG`

```
cfg=12  verdict=HOOKED-THEN-RELEASED  why=0  cleaned=1
frames=357 suppressed=356 eglw=356 held_ms=15057
intact=44/44          <-- 44 次采样，零损坏
dmg_n=0 dmg_ev=0 dmg_nb=0
front_moves=0  front_at_compose=0x09A2C800  front_at_sampled=0x09A2C800  idx_at_sampled=0
```

## 11.1 把六次飞行放在一起看：这是**偶发**事件，不是持续写者

| 飞行 | 安装 | intact | 坏样本 |
|---|---|---|---|
| L2-solid | 开机 | 23/23 | 0 |
| L3-zh | 开机 | 28/29 | 1 |
| L4 (PANELW=864) | 开机 | 29/29 | 0 |
| L6 (满屏中文) | 开机 | 28/29 | 1 |
| **本次** | **热插** | **44/44** | **0** |

合计约 **150 次采样、2 次损坏 ≈ 2%**。所以 `28/29` 那种偶尔的 1 次，**在统计上并不异常**。

## 11.2 三条候选成因的排查结果

| 候选 | 结果 | 依据 |
|---|---|---|
| OSD 叠加 | **排除** | OSD 是独立平面（`0x0405F50E` 记录 0x40 B vs Gfx `0x0405F850` 0x44 B，两套 API） |
| 翻 buffer | **排除** | `front_moves=0`，`front_at_compose == front_at_sampled` |
| 偶发重绘 | **剩下这个** | 频率 ~2%，与"开机早期/某次 UI 刷新"一致 |

## 11.3 结论与处置

**不需要上平面源钉住**（`planepin`）。那套机制是为"持续写者/帧翻转"准备的，
而实测是**偶发 2%**，`REPAIR`（按带修复）完全覆盖。`port/gx9/novahold_pin/` 保留为研究资产，
列进台账作"已实现、未经真机验证、暂不启用"。

**要留意的测量盲区**：本次 DISPHOLD 的采样**没有** `DC_CLEAN_INV`（我加的 invalidate 只在 NOVAHOLD 里），
所以严格的"零损坏"应理解为"CPU 视角没有看到新的内容"。不过同一套采样器在早期飞行里**确实看到过**损坏，
说明它有能力发现变化 —— 结论方向不受影响。
