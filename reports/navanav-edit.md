# NOVA-NAV-EDIT：SET 进入编辑、UP/DOWN 改值（NAV / EDIT 双模式）

> 生成：2026-12-08 · 角色 `nav-edit` · 项目 NOVA-GX9（Panasonic Lumix DC-GX9 固件移植）
> 只读输入：`port/gx9/PAYLOAD-RULES.md`、`reports/novanav.md`、`reports/nova-hold.md`、
> `port/gx9/novanav/**`（只读，K 套件与骨架的运行基线）、`port/gx9/novahold/**`（只读，回归基线）、
> `port/gx9/nova_ui/**`、`repo/developer/src/{gfx.c,assets.c,ui.c,menu.c,menu.h,pages.c}`、
> `out/GX9LDR_NOVAHOLD*.BIN`、`out/GX9LDR_NOVANAV.BIN`（只读，前后哈希守卫）
> 写出（仅这几处）：`port/gx9/navanav/**`、`out/GX9LDR_NOVANAV_EDIT.BIN`、
> 桌面卡包 `GX9卡-编辑功能\`、本文件。
> **未改** `repo/`、`port/gx9/novahold/**`、`port/gx9/novanav/**`、`out/GX9LDR_NOVAHOLD*.BIN`、
> `out/GX9LDR_NOVANAV.BIN`、`out/bench/card-*`、`CURRENT.md`、`_todo.json`（构建脚本前后各哈希一次）。
> 标注：`[O]` 直接观测（可逐字节/逐指令复核）、`[D]` 机械推导、`[I]` 推断（须真机确认）。

---

## 0. 一页纸

| 问题 | 答复 |
|---|---|
| **产物** | `out/GX9LDR_NOVANAV_EDIT.BIN` = **199,236 B**，sha256 `104b0b9abb3c1194ade39f3c57a95d0dd641371ddb79e30cf0c733cbe859079e`（**两次全量构建同值** `[O]`） |
| **体积构成** | `.text 198,080` + `.data 1,156` + `.bss 207,453`（`llvm-size`）；`_end = 0x00A76900`，距 memplan `slot_end 0xB33000` 还有 **771,840 B** `[O]` |
| **新增交互** | **NAV**（默认）：UP/DOWN 移选中行；**SET** → **EDIT**：锁定该行，UP/DOWN **改值**（循环）；**SET** 确认 → NAV；**BACK** 取消（值恢复）→ NAV；**NAV 下 BACK** 才退出 `[O]`（unicorn） |
| **改什么值** | 行 0 语言 **20 项循环**、行 1 菜单样式 `NOVA`/`Lumix S9`、行 2 辅助线 `ON`/`OFF`、行 3 强调色 **4 主题循环**（`ui.c` 的页面模型，`menu.c:123-131 change()` 的 `% nch` 语义）`[O]` |
| **重画范围** | 选中移动：仍只重画**两行**（5/10 band，**不碰预览卡**，novanav 不变）；改值：重画**该行 + 预览面板**（9/10 band，卡片 216×352 必须跟着变，因为卡片显示值列表）`[O]` |
| **日志** | 新增 `mode=NAV/EDIT`、`val=`（当前行值索引）、`edits=`（成功改值次数）、`editbands=`（改值重画的 band 数）、`fullval=`（整页合成时的值）`[O]` |
| **CFG** | 与 novanav 完全兼容（`KEYADDR/KEY_UP/KEY_DOWN/KEY_SET/KEY_BACK/KEY_AFAE/SEL`），默认值就是实测值；**只新增** `VAL0..VAL3`（起始值 / oracle 旋钮）`[O]` |
| **验证** | **静态 212 + 交互/EDIT 385 + novahold 回归 124 = 721 项全过**；novanav 的 K1–K8、K10 **原封不动**跑在本二进制上全过；`KEYADDR=0` 时帧缓冲与 novahold **逐字节相同** `[O]` |
| **硬约束** | 只写 RAM（漏斗 4 B、stub 槽 48 B、一个扫描输出缓冲里的整页/两行/行+卡）、Thumb 位、fail-closed；`repo/` 一行没动；产物名 `GX9LDR_NOVANAV_EDIT`，`NOVAHOLD`/`NOVANAV` 产物前后哈希不变 `[O]` |
| **还没做** | 真机未验证（本节所有像素/状态证据来自 unicorn；上机脚本见 §5）；EDIT 下**没有**额外的"正在编辑"高亮（进编辑不重画，见 §1.3）；按住不连发（novanav 的已知限制，未变） |

---

## 1. 接口

### 1.1 一次被抑制的交换里发生什么（`hook_swap`，`navanav.c`，与 novanav 相同 + EDIT 分派）

```
frames++ → rec_find()                       （看不懂记录就直接放行，与 novahold 相同）
        → 预算到? → unhook + log_final + return 0        （释放 = 这一次交换真的换）
        → if (cfg.keyaddr) {                    ←── KEYADDR=0 时**整块不进**，一次 load 都不执行
              kw = p_peek32(KEYADDR);           ←── 每个被抑制的交换**恰好一次**
              if (kw != 上次) { press = kw & ~上次; 上次 = kw;
                                if (press && nav_key(press)) { unhook + log_final + return 0 } }
          }
        → INTACT 抽样 / RERENDER=N（与 novahold 相同）
        → *idxp = 原索引 → eglWaitClient() → suppressed++ → return 1
```

`nav_key()` 按掩码分派：`BACK` → **EDIT 里是取消（不释放）**，NAV 里返回 1 让调用方释放；
`UP/DOWN` → `nav_step(±1)`（模式决定是移选中还是改值）；`SET` → **EDIT 里确认、NAV 里进入编辑**；
`AFAE` → 只计数。任何掩码为 0 的键永远不是事件。

### 1.2 CFG 键（`a:\NOVAHOLD.CFG`，沿用 novahold 的卡契约，无新文件名）

| 键 | 默认（本版实测值） | 范围 | 含义 |
|---|---|---|---|
| `KEYADDR` | **`0x062191A8`** | `0..0xFFFFFFFF`，见 §1.7 | 按键字地址；**0 = 关闭**（退回静态页） |
| `KEY_UP` | `0x00000008` | u32 掩码 | 上（NAV 移行 / EDIT 改值） |
| `KEY_DOWN` | `0x00000010` | u32 掩码 | 下（同上） |
| `KEY_SET` | **`0x00001000`** | u32 掩码 | **MENU/SET**：进入编辑 / 确认 |
| `KEY_BACK` | `0x00000080` | u32 掩码 | Fn2：**EDIT 取消**、NAV 退出（`[D]` GX80 `K_FN2`，未实测） |
| `KEY_AFAE` | `0x00000400` | u32 掩码 | AF/AE-LOCK（实测）；只计数 |
| `SEL` | `0` | `0..15`，越界忽略 | 页面**起始**选中行（测试的整页 oracle 也用它） |
| **`VAL0`** | `1` | `0..19` | **新增**：行 0（语言）起始值索引 |
| **`VAL1`** | `0` | `0..1` | **新增**：行 1（菜单样式）起始值 |
| **`VAL2`** | `1` | `0..1` | **新增**：行 2（辅助线）起始值（1 = ON，与 novahold 截图一致） |
| **`VAL3`** | `0` | `0..3` | **新增**：行 3（强调色）起始值 |
| 其余 | — | — | `HOOK/FRAMES/HOLD/SETTLE/WAIT/PANELW/PROBE/DRAW/INTACT/PATTERN/INV/RERENDER/REPAIR` 与 novanav **完全一致** |

默认值来源（未改，沿用 2026-12-07 实测）：`0x062191A8` 是固件按键扫描结构的第一个字；空闲全 0，
按住上/下/MENU/AE-LOCK 分别读到 `8 / 0x10 / 0x1000 / 0x400`，该结构前 `0x50` 字节里只有
`+0x00/+0x01` 变化 ⇒ 干净的"当前按住"掩码字。`VAL0..3` 的默认值就是 `ui.c:61` 的
`{1,0,1,0}`（English / NOVA / ON / Lumix yellow），所以**空卡=novahold 的那张截图**，
`VALn` 不改等于没写。**只读纪律不变**：按键字永远不写（E9 用整会话写钩证明 0 次）。

### 1.3 模式状态机

```
  ┌──────────────────────────── NAV  (nav_mode = 0) ─────────────────────────────┐
  │  UP / DOWN : sel ±1（到端钳位；无变化不重画）      重画 两行（5 band）        │
  │  预览卡不重画（novanav 既有行为）                                            │
  └───────────────┬─────────────────────────────────────────────▲────────────────┘
                  │ SET（进入编辑，锁定当前行，记住原值）        │ SET（确认，值保留）
                  ▼                                             │
  ┌──────────────────────────── EDIT  (nav_mode = 1) ───────────┴────────────────┐
  │  UP / DOWN : 值 ±1 mod n（循环）              重画 该行 + 预览卡（9 band）   │
  │  BACK : 取消 → 值恢复 + 重画（没改过就不重画），**不释放** → 回 NAV          │
  └──────────────────────────────────────────────────────────────────────────────┘

  NAV 下 BACK ──► unhook + log_final + return 0 ──► 这一次交换真的换（退出）
  FRAMES / HOLD 到点 ──► 同一条释放路径（与模式无关；不是取消）
```

| 模式 | 键 | 效果 | 重画 |
|---|---|---|---|
| NAV | UP / DOWN | UP: sel−1 / DOWN: sel+1（到端钳位；无变化不重画） | 旧行+新行（5 band） |
| NAV | **SET** | → EDIT，锁定当前行，记住值；**不重画**（页面没变） | 0 |
| NAV | **BACK** | 退出：恢复漏斗 4 字节，让**这一次**交换真的发生 | — |
| NAV | AF/AE | 只计数 | 0 |
| **EDIT** | UP / DOWN | 值 `±1 mod n`（**循环**；`n≤1` 或落回同值不重画） | **该行 + 预览卡（9 band）** |
| **EDIT** | **SET** | 确认 → NAV（值保留）；**不重画** | 0 |
| **EDIT** | **BACK** | **取消** → NAV，值恢复为 SET 时的值并重画（没改过就不重画）；**不释放** | 该行 + 预览卡（9 band，仅真改过时） |
| EDIT | AF/AE | 只计数 | 0 |
| 任意 | `FRAMES`/`HOLD` 到点 | 释放（与模式无关；**不是取消**，屏幕上的值保持） | — |

**为什么是两个模式**：`menu.c:569` 用 LEFT/RIGHT 改值、UP/DOWN 移列表，即上游需要两组方向键；
GX9 只有一组实测方向键（`0x08/0x10`）加 MENU/SET（`0x1000`）与 Fn2（`0x80`），所以用 SET 锁存
"这两个键现在干什么"。BACK 在 EDIT 里只取消、**永不释放**，避免"想撤销却掉出菜单"。

**进入 EDIT 为什么不重画**：页面在模式切换时一个像素都不变（本轮不加"正在编辑"高亮，`ui.c` 的
布局一行不改）。操作者看到的第一反馈就是第一次 UP/DOWN 改值；`mode=` 写进日志。
**代价**：操作者若在 NAV 误按 SET，第一次 Fn2 只是取消，需要再按一次才退出（见 §5）。

### 1.4 日志（`a:\NOVAHOLD.LOG`，沿用原名，novahold 套件才能读）

在 novanav 那行之后追加 `mode= val= edits= editbands=`，并把 `fullval=` 放在 `fullsel=` 旁。
下面是**按卡包 CFG 实跑**（DOWN → SET → DOWN → SET → UP → SET → UP → Fn2 → Fn2）：

```
NOVA-GX9 NOVANAV-EDIT v1 gxld=0x00030A44 when=final verdict=HOOKED-THEN-RELEASED ...
frames=18 suppressed=17 passed=1 skip=0 eglw=17 rerenders=0 intact=2/2 repairs=0 rep_bands=0 composed=1 panelw=864 ...
nav keyaddr=0x062191A8 keybad=0 keys=9 sel=0 fullsel=0 fullval=1 keyreads=18 redraws=2 navbands=10
    mode=NAV val=1 edits=2 editbands=27 m_up=0x00000008 m_down=0x00000010 m_set=0x00001000
    m_back=0x00000080 m_afae=0x00000400
```

| 字段 | 含义 |
|---|---|
| `mode=` | 退出时的模式：`NAV` / `EDIT`（`nav_mode` 的活值） |
| `val=` | **当前选中行**的值索引（`ui_value_get(sel)`；EDIT 里就是被锁的那行） |
| `edits=` | UP/DOWN 在 EDIT 里**成功改值**的次数（取消把值放回去**不**扣减，与 `keys=`/`redraws=` 一样是累计历史） |
| `editbands=` | 改值重画累计的 band 数：一次改值 = 9；取消时的恢复重画也算一次（各 9） |
| `fullval=` | 最近一次**整页**合成时选中行的值索引（与 `fullsel=` 配套，`bands=`/`band0=` 属于它） |
| 其余 | 与 novanav 完全相同（`keyaddr/keybad/keys/sel/fullsel/keyreads/redraws/navbands/m_*`） |

### 1.5 重画范围（`nav_redraw_edit`，`navanav.c`）

1. `ui_row_box(r)` = `x 12..480, y 86+86r..+86`；`ui_preview_box()` = `x 492..708, y 86..438`（`ui.c` 的
   `PV_X/PV_Y/PV_W/PV_H`，与 `menu.c:921-948 preview_item()` 的卡片同尺寸）。
2. 两矩形并集跨 **9 个 band**（`preview` 从 y=86 到 438，几乎整页高）；每个 band：
   `g_band(band_buf, band_y0, 48)` → `ui_draw_row(r)` → `ui_draw_preview()`（页面顺序：先列表后卡片）
   → **分别** `present_rect()` 两段（行一段、卡片一段），**480..492 的 12 px 缝隙和 band 里其它
   像素一个字节都不写**。
3. `ui_draw_row` 先用自己的矩形填页面底色（novanav 已做）；`preview()` 同样先填自己的矩形
   （**本轮新增**，否则圆角外会残留上一条 band 的旧像素——这是 E2/E5/E12 的整页 oracle 抓出来的）。
4. `cfg.intact` 时刷新这 9 个 band 的 `hb_osd`，否则 INTACT 采样会把自己的重画当"别人弄坏了"（E10）。

**写多少**：行矩形 468×86=40,248 px + 卡片 216×352=76,032 px = **116,280 px**（页面 345,600 px 的 34%）。
**变多少**（卡包 CFG 实跑，行 1 `NOVA→Lumix S9`）：**7,374 px 变化，其中 6,618 在卡片内，矩形外 0** `[O]`。

### 1.6 退出与预算

`KEY_BACK`（NAV）和 `FRAMES`/`HOLD` 到点走的是**同一条** novahold 释放路径（`unhook(); log_final();
return 0;`）：恢复漏斗 4 原始字节，返回 0 让这一次交换真的执行。EDIT 里的 BACK 不走这条路
（只 `nav_cancel_edit()`），所以取消不会释放。K5/K6/E3/E4 分别证明。

### 1.7 fail-closed（与 novanav 逐行相同，未改）

* `KEYADDR` 必须在 `0x04000000..0x3FFFFFFF` 且 4 字节对齐（**判据写成"地址高 6 位 ∈ 1..15"**，
  镜像里不会出现 `0x04000000`/`0x40000000` 常量）；不合格 ⇒ `keybad=1`、`keyaddr=0`、**一次都不读**。
* `KEYADDR=0` 显式关闭：`if (cfg.keyaddr)` 不成立 ⇒ 一次 load 都没有（E6 用内存读钩证明 0 次）。
* 其余装钩梯子/像素守卫/记录校验与 novahold 逐行相同；novahold 的三套件在本二进制上（`KEYADDR=0`）
  **124 项全过**。
* 值只在 `0..n-1` 内写：`ui_value_set()` 越界**拒绝**（不是钳位），`VALn` 也先对行长度做范围检查，
  所以坏 CFG 只会退回默认值，不会伪造一个索引。

---

## 2. 与 novanav 的关系（补丁式来源，不是 fork）

### 2.1 文件清单

| 文件 | 行数 | 来源 | 差异 |
|---|---|---|---|
| `navanav.c` | 1,335 | `novanav/novanav.c`（1,178 行） | **10 个 hunk，+166 / −9 行**（`novanav-edits.patch`） |
| `ui.c` | 359 | `nova_ui/ui.c`（278 行） | **4 个 hunk，+83 / −2 行**（`ui-edits.patch`） |
| `ui.h` | 56 | `nova_ui/ui.h`（35 行） | **1 个 hunk，+21 行**（`ui-h-edits.patch`） |
| `plat_gx9.c/h`、`sites.h`、`stub.S`、`blob.S`、`ui_i18n.c` | — | `nova_min` / `hookdraw` / `nova_ui` | **逐字节相同** `[O]` |
| `navanav.ld` | 2 | `novanav.ld` | 相同（`ENTRY(entry)` + `INCLUDE ../nova_payload_gx9.ld`） |
| `check_navanav.py` | 658 | `novanav/check_novanav.py`（579 行） | +EDIT 组（第 5/13/15/16/17 组） |
| `test_navanav_edit.py` | 626 | **新写** | 复用 novanav 骨架 + E0–E12 |
| `build_navanav.sh` | 148 | `novanav/build_novanav.sh` | 产物名、EDIT 测试、`NOVANAV` 产物也进守卫 |

### 2.2 `ui.c` 的 4 处编辑（`ui-edits.patch`，检查器重建验证）

```
@@ 1  SEL 变成运行期状态：      #define SEL 0 → int ui_nav_sel; #define SEL ui_nav_sel
@@ 2  row() 先填自己的矩形：     g_fill(LIST_X, y, LIST_W, ROW_H, U_BG)
@@ 3  四个值变成活状态：         static int v_lang... → int v_lang = 1, v_style = 0, ...
@@ 4  preview() 先填自己的矩形： g_fill(PV_X, PV_Y, PV_W, PV_H, U_BG)
@@ 5  末尾追加两个接口：         行级（novanav）+ 值/预览（navanav）
```

第 3 处让测试按名字读"这一行显示的值"（`v_lang/v_style/v_guide/v_accent`，与上游 `pages.c` 把
`item->val` 指向配置字段是同一个模型）；第 4 处让卡片能像行一样单独画（圆角外不残留）。

### 2.3 `navanav.c` 的 10 个 hunk（`novanav-edits.patch`）

1. 文件头：EDIT 说明 + "为什么两个模式" + "一次编辑花多少"。
2. `MODE_NAV/MODE_EDIT` + `nav_mode/nav_edit_row/nav_edits/nav_fullval`（文件级，**测试从 RAM 读活状态**）。
3. `cfg_t` 加 `val0..val3`。
4. `compose()` 记 `nav_fullval`。
5. 交互段：`nav_redraw_edit` / `nav_edit_step` / `nav_enter_edit` / `nav_confirm_edit` /
   `nav_cancel_edit` / `nav_step`，并把 `nav_key` 换成 EDIT 分派。
6. 日志横幅 `NOVA-GX9 NOVANAV-EDIT`。
7. 日志 nav 行：加 `fullval=`，并加 `mode=/val=/edits=/editbands=`（同一处）。
8. `cfg_default()` 加 `VAL0..3` 默认值。
9. `cfg_parse()` 加 `VAL0..VAL3`。
10. `entry()`：`nav_edit_row = -1`（init_mem 只能清零）+ 应用 `VALn`。

### 2.4 来源怎么证明（不是"看一眼 diff"）

`check_navanav.py` 第 15 组把 `ui-edits.patch`、`ui-h-edits.patch`、`novanav-edits.patch` **逐个 hunk
应用**到只读基线（`port/gx9/nova_ui/ui.c|ui.h`、`port/gx9/novanav/novanav.c`），**上下文必须逐行
精确匹配（无 fuzz）**，再与本目录文件**逐字节比较**；并且断言 hunk 数就是 **4 / 1 / 10**，
多一个静默 hunk 就失败。所以"上游 + 就这些改动"是哈希，不是承诺 `[O]`。

---

## 3. 测试证据

### 3.1 六条硬要求 → 场景

| 要求 | 场景 | 断言（关键数字）`[O]` |
|---|---|---|
| ① SET 进入编辑 | **E1** | `nav_mode==EDIT`、`nav_edit_row==0`、sel/值不变、**帧缓冲 0 字节变化**、两条重画路径各进 0 次、漏斗仍挂 |
| ② EDIT 下 UP/DOWN 改值且只重画该行+预览 | **E2 / E5 / E12** | 值 1→2；**整帧 == 用该值整页合成的 oracle（逐像素）**；矩形外 0 字节变化；行内和卡片内都真的变了；12 个值（行 0 的 8 个 + 行 3 的 4 个）逐个复验 |
| ③ BACK 取消恢复原值 | **E3** | 值回到 SET 时的值、**帧与进编辑前逐字节相同**、`egl==0`（没释放）、漏斗仍挂、`edits` 不扣减 |
| ④ NAV 下 BACK 退出 | **E4**（+K5） | `egl==1 submit==1`、漏斗 4 字节恢复、`frames=2 suppressed=1`、值一个没动 |
| ⑤ 未受影响区域逐字节不变 | **E2 / E3 / E5 / E12** | 把"行矩形 + 卡片矩形"清 0 后前后**逐字节相等**；每个变化像素都落在两矩形内（`outside=0`）；其它三行、顶栏、提示行、轨道、12 px 缝隙都不动 |
| ⑥ `KEYADDR=0` 退回静态页 | **E6**（+K4） | 按键字 **0 次读**、值/模式不变、帧缓冲与 `GX9LDR_NOVAHOLD.BIN` **逐字节相同**、10 个 band 哈希相同 |

### 3.2 新场景 E0–E12（`test_navanav_edit.py`）

| 场景 | 证明什么 | 关键数字 `[O]` |
|---|---|---|
| E0 | 空卡起步状态 | `mode=NAV val=1 edits=0 editbands=0`；值 `{1,0,1,0}`；帧 == 整页 oracle |
| E1 | SET 进入编辑且不画 | 0 字节变化；`nav_redraw_edit/nav_redraw_rows` 各 0 次；第二次 SET 确认回 NAV |
| E2 | 改值 + 只画行与卡片 | 1→2；整帧 == oracle(`Language=2`)；矩形外 0；卡片内变化 >0；两矩形各自 == oracle；4 次空转 0 重画；第二次改值 2→3；`edits=2 editbands=18` |
| E3 | BACK 取消 | 值回退、帧 == 取消前；`egl=0`；再 BACK 才释放；`mode=NAV val=0 edits=1 editbands=18` |
| E4 | NAV BACK 退出 | `egl=1 submit=1`；`frames=2 suppressed=1`；值未动 |
| E5 | 四行都能改、只动该行+卡片 | 行 0/1/2/3 各一步：整帧 == 对应 oracle；另外三行逐字节相同；`outside=0` |
| E6 | `KEYADDR=0` 静态页 | 0 次读；5 个按键事件无效果；帧/后台缓冲/10 个 band == novahold |
| E7 | SET 确认 | 值保留；确认 0 重画；确认后 UP/DOWN 又移选中（两行 == oracle，矩形外不变）；取消（未改过）也不重画 |
| E8 | `KEY_SET=0` 关掉 SET | 不进 EDIT、0 重画；DOWN 仍移选中；日志 `m_set=0x00000000` |
| E9 | 按键字只读 + 日志字段 | 整会话（含 2 次改值 + 1 次取消）对按键页 **0 次写**；`keys=7 mode=NAV val=2 edits=2 editbands=27` |
| E10 | 改值不触发假损坏 | `INTACT=1` 下 `repairs=0 rep_bands=0`，所有采样 `intact=n/n` |
| E11 | 四个列表循环/两端回绕 | 行 0（20）/1（2）/2（2）/3（4）：0→UP→n−1→DOWN→0→DOWN→1，每步整页 oracle |
| E12 | 值全扫（卡片不溢出） | 行 0 的 `0,1,2,5,6,10,17,19` 与行 3 的 `0..3`：整帧 == oracle、矩形外 0 |

### 3.3 复用 novanav 的套件（K1–K8、K10 原样）

`test_navanav_edit.py` 直接 `import test_novanav_keys`，把 `SYMS` 换成新二进制的符号表后**原样调用**
它的场景函数：K1（0→1→2→1 像素级）、K2（无变化零成本）、K3（只写两行）、K4（`KEYADDR=0`==novahold）、
K5（BACK 释放）、K6（HOLD 释放）、K7（坏地址不读）、K8（掩码全 0）、K10（CFG 覆盖）。**全部通过**。
`T.k9` 被 E9 取代：K9 的固定按键序列末尾那次 BACK 现在语义是"取消"，E9 用同一性质（按键字只读）
在新语义下重证。

### 3.4 novahold 回归（`KEYADDR=0`）

`test_novanav_regression.py` 给每个场景的 CFG 追加 `KEYADDR=0`，然后**原封不动**执行 novahold 三套件：

```
test_novahold_unicorn.py   124 checks, 0 failed
test_novahold_repair.py    PASS
test_novahold_idxflip.py   PASS
REGRESSION PASS: all 3 novahold suites pass on out/navanav.bin with KEYADDR=0
```

### 3.5 静态红线（`check_navanav.py`：212 项）

novanav/novahold 的 17 组全部保留并针对 EDIT 扩展：第 5 组要求值接口与预览调用**真的被调到**；
第 13 组给 EDIT 链单独预算（**784 B ≤ 1024**）；第 15 组补丁式来源（§2.4）；第 16 组要求
`nav_mode/nav_edit_row/nav_edits/nav_fullval` 是 `.bss` 里的 4 字节、四个值在 `.data/.bss` 里
初值就是 `{1,0,1,0}`；第 17 组要求 `VAL0..VAL3`、`mode=/val=/edits=/editbands=/fullval=` 全在镜像里，
且 `mode=` 不是硬编码字符串（`mode=NAV`/`mode=EDIT` 不出现，NAV/EDIT 是运行期二选一）。

### 3.6 复现（一条命令全门禁）

```sh
sh port/gx9/navanav/build_navanav.sh
#  1 stub → 2 编译 → 3 链接 → 4 GXLD → 5 静态 212 → 6 交互+EDIT 385 → 7 novahold 回归 124+repair+idxflip → 8 复制
```

两次全量构建：`104b0b9a…079e` == `104b0b9a…079e`，`cmp` 逐字节相同 `[O]`。

---

## 4. 关键数字

| 项 | 值 |
|---|---|
| 载荷 | **199,236 B**（novanav 197,940 B，**+1,296 B**；novahold 177,320 B） |
| `_end` / 余量 | `0x00A76900` / **771,840 B** 到 `slot_end` |
| 文本/数据/bss | 198,080 / 1,156 / 207,453 |
| `ui_value_set` / `ui_draw_preview` / `nav_redraw_edit` | `0x00A15D00` / `0x00A15D38` / `0x00A144D8` |
| `nav_mode` / `nav_edit_row` / `nav_edits` / `nav_fullval` | `0x00A44000` / `0x00A43FFC` / `0x00A44004` / `0x00A44008`（`.bss`） |
| `v_lang` / `v_style` / `v_guide` / `v_accent` | `0x00A43AC8` / `0x00A667CC` / `0x00A43ACC` / `0x00A667D0` |
| 一次移动的重画 | 5/10 band，两行 468×86 |
| 一次改值的重画 | **9/10 band**，行 468×86 + 卡片 216×352 = 116,280 px 写入 |
| 一次改值的变化 | 例（行 1 NOVA→Lumix S9）：7,374 px，其中卡片 6,618，**矩形外 0** |
| 读取次数 | 每个进入 poll 的交换 **1** 次；安装 1 次 latch |
| 栈 | 常规钩链 192 B；两行键链 408 B；**EDIT 行+卡片链 784 B**；整页 RERENDER 链 720 B |
| 断言 | 静态 212 + 交互/EDIT 385 + novahold 回归 124 = **721** |

---

## 5. 真机上按什么键看到什么（上机脚本）

卡包（桌面）：`GX9卡-编辑功能\`，三个文件都必须拷到卡根（`怎么用.txt` 是给人看的，可不拷）：

| 文件 | 大小 | sha256 |
|---|---|---|
| `GX9LDR.BIN`（= `out/GX9LDR_NOVANAV_EDIT.BIN`） | 199,236 B | `104b0b9abb3c1194ade39f3c57a95d0dd641371ddb79e30cf0c733cbe859079e` |
| `NOVAHOLD.CFG` | 391 B | `091db4c5a230ed10e80deb37fe5d02b41e2816a625ca8f178652f8658af7ebe1` |
| `NOVALANG.BIN`（与交互框架卡同文件，中文 4 套字形） | 35,396 B | `fbefb33a1b4cff3438c80d9f07c560050ac5171b03a6ec604aaa62c392496f29` |

CFG 里 `HOLD=60000`、`FRAMES=6000`（60 秒或 6000 次交换后自动释放，与上一版卡一致）。

**操作序列**（照抄，别自创）：卡开机前装好 → 正常开机（不按键、不插 USB）→ 等 → 按下面 → 自己按
电源开关关机 → 取卡读 `NOVAHOLD.LOG`。

| 按什么 | 屏幕上看到什么 | 日志里应有的 |
|---|---|---|
| （插卡后等 10 秒） | 满屏中文 Interface 页，第 1 行（语言）高亮，右边预览卡显示语言列表 | `mode=NAV val=1`（退出时） |
| **上/下** | 选中行在 4 行间移动（到端停住）；**只有两行在变**，预览卡不跟着变（novanav 的既有行为） | `redraws=` +1、`navbands=` +5 |
| **SET（MENU）** | 画面不变（进入编辑；日志记 `mode=EDIT`） | 无新日志（日志只在安装/释放写） |
| **上/下** | **该行的值变**；右边预览卡同时变：大字值、5 项列表里的高亮（长列表还会滚动）、帮助文字 | `edits=` +1、`editbands=` +9 |
| **SET** | 值保留，回到 NAV；按上/下又变成移行 | `mode=NAV` |
| **Fn2**（编辑中） | 值**变回**进编辑前的样子，预览卡一起回去，**不出菜单** | `edits` 不扣减，`editbands=` +9 |
| **Fn2**（NAV 中） | 退出，回到取景 | `verdict=HOOKED-THEN-RELEASED` |
| （60 秒到） | 自动释放，回到固件画面 | 同上 |

**验收要点**：① 改值时**只有"该行 + 预览卡"在变**（第 3 行那条 ON/OFF 最容易看）；② Fn2 取消后
值必须回到原样；③ 取消之后**还在菜单里**（要再按一次 Fn2 才退出）；④ 日志里 `mode=/val=/edits=
/editbands=` 四个字段存在且与操作次数一致（一次改值 `editbands` +9）。
**风险提示**：`KEY_BACK=0x80` 仍是**推断**（上游 GX80 的 `K_FN2`），若 Fn2 不响应，把 CFG 里
`KEY_BACK` 改成实测值即可，其余键（UP/DOWN/SET）都是实测的。

---

## 6. 未做 / 已知限制

1. **真机未验证**：本轮全部证据来自 unicorn（真实固件字节 + 真实漏斗 + 真实记录布局），
   相机不在线。上机阶梯见 §5，失败第一件事看 `keybad=` 与 `mode=`。
2. **进入 EDIT 没有视觉标记**：不重画是刻意的（页面不变），操作者靠"第一下上下"判断。
   若要加高亮，属于 `ui.c` 布局层改动，本轮按任务要求不碰。
3. **移动选中不刷新预览卡**（novanav §6.1 的既有行为）：改第一次值时卡片会自动追上当前行。
4. **按住不连发**（novanav §6.3）：每个 0→1 边沿算一次，长列表要按 19 次才能绕一圈。
5. **`HOLD`/`FRAMES` 释放不是取消**：预算到点直接退出，屏幕上的值保持（不会回滚）。
6. `val=` 是"当前选中行"的值，不是"最后改过的那一行"；EDIT 里两者相同（sel 锁定）。

---

## 7. 产物与证据文件

| 路径 | 内容 |
|---|---|
| `out/GX9LDR_NOVANAV_EDIT.BIN` | 载荷（199,236 B） |
| `port/gx9/navanav/out/build-info.txt` | 构建信息（哈希、`_end`、尺寸、键值、模式说明） |
| `port/gx9/navanav/out/navanav.{disasm.txt,readelf.txt,nm.txt,size.txt,su}` | 反汇编/符号/大小/栈 |
| `port/gx9/navanav/{ui-edits,ui-h-edits,novanav-edits}.patch` | 三份来源补丁（检查器逐 hunk 应用验证） |
| `port/gx9/navanav/{check_navanav.py,test_navanav_edit.py,build_navanav.sh}` | 门禁三件套 |
| `reports/navanav-edit.md` | 本文件 |
| `C:\Users\Administrator\Desktop\GX9卡-编辑功能\` | 上机卡包（§5） |

**未改**（构建脚本前后两次哈希、逐项核对）：`out/GX9LDR_NOVAHOLD.BIN`、`out/GX9LDR_NOVAHOLD_ZH.BIN`、
`out/GX9LDR_NOVAHOLD_PIN_ZH.BIN`、`out/GX9LDR_NOVANAV.BIN`、`out/bench/card-*`、`port/gx9/novahold/**`、
`port/gx9/novanav/**`、`CURRENT.md`、`_todo.json`。
