# NOVA-NAV：冻结页 + 按键轮询（交互框架）

> 生成：2026-12-07 · 角色 `nav-payload` · 项目 NOVA-GX9（Panasonic Lumix DC-GX9 固件移植）
> 只读输入：`port/gx9/PAYLOAD-RULES.md`、`reports/{nova-hold,novahold-pin,frame-hook,nova-ui,surface-hunt}.md`、
> `repo/developer/src/{gfx.c,assets.c,gfx.h,plat.h,menu.h,menu.c,pages.c,ui.c,ui.h,disp.c}`、
> `port/gx9/novahold/**`（只读）、`port/gx9/{hookdraw,nova_min,nova_ui}/**`（只读）、
> `out/GX9LDR_NOVAHOLD*.BIN`（只读，回归基线）、`out/cjk/NOVALANG.BIN`、`out/bench/card-L3-hold-zh/NOVALANG.BIN`
> 写出（仅这几处）：`port/gx9/novanav/**`、`out/GX9LDR_NOVANAV.BIN`、桌面卡包 `GX9卡-交互框架\`、本文件。
> **未改** `repo/`、`port/gx9/novahold/**`、`out/GX9LDR_NOVAHOLD*.BIN`、`out/bench/card-*`、`CURRENT.md`、`_todo.json`。
> 标注：`[O]` 直接观测（可逐字节/逐指令复核）、`[D]` 机械推导、`[I]` 推断（须真机确认）。

---

## 0. 一页纸

| 问题 | 答复 |
|---|---|
| **产物** | `out/GX9LDR_NOVANAV.BIN` = **178,860 B**，sha256 `d3d8dd6e499036a0a559a33426e7226901598c5728d793532ae05fb9704bc1cf`（两次全量构建同值 `[O]`） |
| **体积构成** | `.text 177,888` + `.got 72` + `.data 900` + `.bss 141,633`（`llvm-size`: text 177,888 / data 972 / bss 141,633）；`_end = 0x00A61788`，距 memplan `slot_end 0x00B33000` 还有 **858,232 B** `[O]` |
| **按键接口** | `KEYADDR=0x062191A8`（实测，8 份真机 dump）、`KEY_UP=0x08`、`KEY_DOWN=0x10`、`KEY_SET=0x1000`、`KEY_BACK=0x80`（`[D]` 上游 K_FN2）、`KEY_AFAE=0x400`（实测，只计数）。**全部可配置，`KEYADDR=0` = 关闭** |
| **默认值** | **开箱即按**：空卡（无 CFG）就是"实测地址 + 实测位值"；卡包里再显式写一遍，方便操作员改 |
| **一次被抑制的交换** | 先查预算 → 再 `p_peek32(KEYADDR)` **恰好一次** → 只有"字变了且是 0→1 边沿且命中掩码"才动作 → 否则一个比较就继续 → `*idxp` 写回原索引 + `eglWaitClient` + 返回 1 `[O]` |
| **按一次键的成本** | 只重画**受影响的两行**：两行跨 5 个 band（共 10 个），只 present `ui_row_box()` 给出的 468×86 矩形；**不碰预览卡、不碰顶栏、不碰提示行**。实测改 76,568 px / 345,600，矩形外 0 字节 `[O]` |
| **退出** | `KEY_BACK` 或 `FRAMES`/`HOLD` 到点 → 恢复漏斗 4 字节 + 让**这一次**交换真的发生（novahold 的释放路径，无 `buf_copy`）`[O]` |
| **验证** | **静态 170 项 + 交互 149 项 + novahold 回归 124 项 + repair + idxflip 全过**；`KEYADDR=0` 时帧缓冲、band 哈希、计数器与 `GX9LDR_NOVAHOLD.BIN` 逐字节相同 `[O]` |
| **硬约束** | 只写 RAM（漏斗 4 B、stub 槽 48 B、一个扫描输出缓冲里的整页 + 两行）、Thumb 位、fail-closed；`repo/` 一行没动；产物名 `GX9LDR_NOVANAV*`，从未写 `out/GX9LDR_NOVAHOLD*.BIN`（构建脚本前后各哈希一次，不等就报错）`[O]` |
| **还没做** | 预览卡不随选中刷新（§6.1）、按住不连发（§6.3）、SET/AFAE 只计数（§6.2）、真机未验证（§6.8） |

---

## 1. 接口

### 1.1 一次被抑制的交换里发生什么（`hook_swap`，`novanav.c:601`）

```
frames++ → rec_find()                       （看不懂记录就直接放行，与 novahold 相同）
        → 预算到? → unhook + log_final + return 0        （释放 = 这一次交换真的换）
        → if (cfg.keyaddr) {                    ←── KEYADDR=0 时**整块不进**，一次 load 都不执行
              kw = p_peek32(KEYADDR);           ←── 每个被抑制的交换**恰好一次**（已挂内存读钩计数）
              keyreads++
              if (kw != 上次) { press = kw & ~上次; 上次 = kw;
                                if (press && nav_key(press)) { unhook + log_final + return 0 } }
          }
        → INTACT 抽样 / RERENDER=N（与 novahold 相同）
        → *idxp = 原索引 → eglWaitClient() → suppressed++ → return 1
```

`nav_key()`（`novanav.c:522`）按掩码分派：`BACK` → 返回 1 让调用方走释放；`UP/DOWN` → `nav_move(±1)`；
`SET`、`AFAE` → 只 `keys++`；任何掩码为 0 的键永远不是事件。

### 1.2 CFG 键（`a:\NOVAHOLD.CFG`，沿用 novahold 的卡契约）

| 键 | 默认（本版实测值） | 范围 | 含义 |
|---|---|---|---|
| `KEYADDR` | **`0x062191A8`** | `0..0xFFFFFFFF`，但见 §1.7 | 按键字地址；**0 = 关闭**（退回静态页） |
| `KEY_UP` | `0x00000008` | u32 掩码 | 上移掩码（实测：按住「上」该字 = 8） |
| `KEY_DOWN` | `0x00000010` | u32 掩码 | 下移掩码（实测 = 0x10） |
| `KEY_SET` | `0x00001000` | u32 掩码 | SET/MENU 掩码（实测 = 0x1000）；目前只计数 |
| `KEY_BACK` | `0x00000080` | u32 掩码 | 退出掩码（`[D]` GX80 K_FN2，GX9 未实测） |
| `KEY_AFAE` | `0x00000400` | u32 掩码 | AF/AE-LOCK（实测 = 0x400）；只计数，这张菜单用不到 |
| `SEL` | `0` | `0..15`，越界忽略 | 页面**起始**选中行（也给测试当"整页基准"） |
| 其余 | — | — | `HOOK/FRAMES/HOLD/SETTLE/PROBE/DRAW/INTACT/RERENDER/REPAIR/PANELW/WAIT/PATTERN/INV` 与 novahold 完全一致 |

**默认值来源**（lead 2026-12-07 提供并已独立复核）：`0x062191A8` 是固件按键扫描结构的第一个字；
五份空闲 dump 全 0，按住上/下/MENU/AE-LOCK 分别读到 `8 / 0x10 / 0x1000 / 0x400`，且该结构前 `0x50`
字节里只有 `+0x00/+0x01` 变化 ⇒ 干净的"当前按住"掩码字。`KEY_BACK=0x80` 是**推断**（上游 GX80 的
`K_FN2`，`repo/developer/src/plat.h:45`），所以它和其他四个一样是 CFG 键，随时可改。

### 1.3 事件解码（为什么"按住不抖、松开不响"）

* 只有**字变化**才解码；没变化 ⇒ 一次比较，零重画（`test_novanav_keys.py` K2 用代码钩子证明
  `nav_redraw_rows` 一次都没进）。
* 只认 **0→1 边沿**（`press = now & ~prev`）：按住时字不变 ⇒ 不重复；松开是 1→0 ⇒ 不是事件。
* 安装时**latch** 一次空闲字（`key_setup`，`novanav.c:534`）：装载荷时已经按住的键不会被当成一次按下。
* 掩码之外的位变化（同一结构里的别的位）只花一次比较，不触发任何动作（K8 证明）。

### 1.4 日志（`a:\NOVAHOLD.LOG`，沿用原名，见 §2.4）

在 novahold 原有字段之后新增一行。下面是**插卡 CFG 的实跑**（按两下「下」再按 Back）：

```
nav keyaddr=0x062191A8 keybad=0 keys=3 sel=2 fullsel=0 keyreads=5 redraws=2 navbands=10
    m_up=0x00000008 m_down=0x00000010 m_set=0x00001000 m_back=0x00000080 m_afae=0x00000400
```

| 字段 | 含义 |
|---|---|
| `keyaddr=` | **当前生效**的按键字地址（被拒绝或关闭时是 `0x00000000`） |
| `keybad=` | 1 = 你填的地址没通过窗口/对齐检查，已退回"不读按键" |
| `keys=` | 累计按键事件（命中掩码的 0→1 边沿数，含 BACK/SET/AFAE） |
| `sel=` | 当前选中行（**活值**；页面行与 nav 行各一个，取值相同） |
| `fullsel=` | 最近一次**整页**合成用的 sel（`bands=`/`band0=` 那几个哈希属于它） |
| `keyreads=` | 被抑制的交换里读按键字的次数（= 进入 poll 的交换数，不含安装 latch） |
| `redraws=` / `navbands=` | 两行重画的次数 / 累计 band 数（一次移动 = 5 个 band） |
| `m_*=` | 当前生效的五个掩码（`m_back` 特意加前缀：日志里 `back=` 已经是"后台缓冲地址"） |

### 1.5 只重画两行（`nav_redraw_rows`，`novanav.c:480`）

1. `ui_row_box(old/new)` 给出两行各自的矩形：`x=12 w=468`，`y=86+86*i h=86`（`ui.c` 的布局常量）。
2. 对两行覆盖的每个 band（**5 个**，不是 10 个）：`g_band(band_buf, band_y0, 48)` → `ui_draw_row(old)`
   → `ui_draw_row(new)`。`ui_draw_row` 就是页面自己的 `row(i)`，它现在会**先用自己的矩形填页面底色**，
   所以单独画一行 = 整页里那一行的逐像素结果（`test_novanav_keys.py` K3 拿整页 oracle 比对证明）。
3. `present_rect()`（`novanav.c:456`，照抄 `gfx.c:362 g_present` 的 OSD 转换 `(c<<8)|a`）只把
   `[12,480) × 该 band 与两行的交集` 写进帧缓冲，然后 `plat_flush` 这段。`g_present` 会写满 720 列，
   那样会连预览卡一起重写，所以这里另写了一个矩形版。
4. `cfg.intact` 时重算这 5 个 band 的 `hb_osd`，否则 INTACT 采样会把自己的重画当成"别人弄坏了"。

### 1.6 退出

`KEY_BACK` 和预算到点走的是**同一条**代码（`unhook(); log_final(); return 0;`）：恢复漏斗 4 原始字节，
返回 0 让**这一次**交换真的执行（`eglSwapBuffers` + 驱动提交 + 索引翻转）。K5/K6 分别证明
BACK 与 HOLD 都能单独触发，且触发后下一次交换直穿已恢复的漏斗。

### 1.7 fail-closed（比 novahold 多一条）

* `KEYADDR` 必须在 `0x04000000..0x3FFFFFFF` 且 4 字节对齐（判据写成"地址高 6 位 ∈ 1..15"，
  这样镜像里**不会**出现 `0x04000000`/`0x40000000` 常量 —— 后者是项目红线）。不合格 ⇒ `keybad=1`、
  `keyaddr=0`、**一次都不读**，行为退回静态页（K7 用 5 个坏地址证明：不 fault、0 次读、画面与
  novahold 逐像素相同）。
* `KEYADDR=0` 显式关闭：`if (cfg.keyaddr)` 不成立 ⇒ 一次 load 都没有（K4 用内存读钩证明 0 次）。
* 其余装钩梯子/像素守卫/记录校验与 novahold 逐行相同，novahold 的 5 条 fail-closed 场景在本二进制上
  重跑仍然全过（§3.3）。

---

## 2. 与 novahold 的关系（复制，不是 fork）

### 2.1 文件清单

| 文件 | 行数 | 来源 | 差异 |
|---|---|---|---|
| `novanav.c` | 1,178 | `novahold/novahold.c`（960 行） | 13 处 hunk，+261 / −43 行（§2.2） |
| `ui.c` | 303 | `nova_ui/ui.c`（278 行） | 3 处（§2.3），检查器**重建后逐字节比对** |
| `ui.h` | 45 | `nova_ui/ui.h` | 末尾追加 1 段 |
| `ui_i18n.c` / `plat_gx9.c` / `plat_gx9.h` | — | `nova_ui` / `nova_min` | **逐字节相同** |
| `sites.h` / `stub.S` / `blob.S` | — | `hookdraw` | **逐字节相同** |
| `novanav.ld` | 2 | `novahold.ld` | 相同 |
| `check_novanav.py` | 579 | `check_novahold.py` | +4 组新检查（§2.3、§3.4） |
| `test_novanav_keys.py` | 673 | **新写** | 交互契约（K1–K10） |
| `test_novanav_regression.py` | 96 | **新写** | 用 `KEYADDR=0` 跑 novahold 三套件 |
| `build_novanav.sh` | 144 | `build_novahold.sh` | 产物名、回归入口、NOVAHOLD 产物前后哈希守卫 |

### 2.2 `novanav.c` 改了什么

1. 头注释：交互层说明 + 实测按键字及其出处（`[O]`/`[D]` 分开标）。
2. `DEF_KEYADDR/DEF_KEY_UP/DEF_KEY_DOWN/DEF_KEY_SET/DEF_KEY_BACK/DEF_KEY_AFAE`（`novanav.c:148` 起）。
3. `cfg_t`：`keyaddr, key_up, key_down, key_set, key_back, key_afae, sel0, keybad`。
4. `hstate`：`keyword, keyev, keyreads, redraws, navbands, fullsel`。
5. 交互段（`novanav.c:447-548`）：`present_rect` / `nav_redraw_rows` / `nav_move` / `nav_key` / `key_setup`。
6. `hook_swap` 里的 poll（`novanav.c:630-648`）。
7. `compose()` 记录 `fullsel`。
8. 日志：横幅 `NOVANAV v1` + nav 行；`sel=` 仍由页面行给出（nav 行再给一次，值相同）。
9. `cfg_default()`：实测默认值（`novanav.c:981-984`）。
10. `cfg_parse()`：`KEYADDR/KEY_UP/KEY_DOWN/KEY_SET/KEY_BACK/KEY_AFAE/SEL`（`novanav.c:1040-1052`）。
11. `entry()`：`key_setup()` + 起始 `SEL`（`novanav.c:1099-1100`）。
12. `st.magic = "NVNV"`（novahold 是 `"NVHD"`）。
13. `MAX_KEYADDR/MAX_SEL` 常量。

### 2.3 `ui.c` / `ui.h` 的三处编辑（检查器重建验证）

```
@@ -50,7 +50,12 @@   #define SEL 0  →  int ui_nav_sel; #define SEL ui_nav_sel   （SEL 变成运行期状态）
@@ -162,6 +167,7 @@  row() 开头加 g_fill(LIST_X, y, LIST_W, ROW_H, U_BG)  （一行能单独画）
@@ -275,4 +281,23 @@ 末尾追加 ui_set_selected_row / ui_draw_row / ui_row_box
```

`check_novanav.py` 第 15 组不是"看一眼 diff"：它从 `port/gx9/nova_ui/ui.c` **重新构造**出期望文件
（三处替换各断言唯一命中），再与本目录 `ui.c` **逐字节**比较；`ui.h` 同样按"上游 + 末尾追加"比较。
所以"上游 + 且只有这三处"是哈希，不是承诺 `[O]`。

### 2.4 为什么日志还叫 `a:\NOVAHOLD.LOG`

novahold 的三套验收件都按这个路径读日志。保留原名，`test_novanav_regression.py` 就能把**那三套件原封不动**
跑在本二进制上（`KEYADDR=0`），"KEYADDR=0 与 novahold 一致"这条硬要求就由 novahold 自己的 124 项断言
来证明，而不是由本报告重新表态。日志第一行的 payload 名已改成 `NOVA-GX9 NOVANAV v1`，文件自己说得出
自己是哪一版。

---

## 3. 测试证据

### 3.1 四条硬要求 → 场景

| 要求 | 场景 | 断言 |
|---|---|---|
| ① RAM 里写按键字，sel 0→1→2→1 | **K1** | 每步 `ui_nav_sel`（符号地址读出）+ 该步帧与"整页 SEL=n oracle"逐像素相同；`keys=4 sel=1`；`keyreads=7`；**内存读钩 = 8 = 7 次轮询 + 1 次安装 latch** |
| ② 按键不变不重画 | **K2** | 4 次交换字不变 ⇒ `nav_redraw_rows` 进入 **0** 次；按住 4 次 ⇒ 仍 1 次（不重复）；`redraws=1 navbands=5` |
| ③ 只重画受影响的两行 | **K3** | 76,568 px 变化**全部**落在 row(0)/row(1) 矩形内（矩形外 0 个）；394 行逐字节相同；`x≥492` 的预览卡 **0** px 被写；两行矩形与整页 oracle 相同 |
| ④ `KEYADDR=0` 与 novahold 完全一致 | **K4** + §3.3 | 帧缓冲/后台缓冲/10 个 band 哈希/全部共享日志字段与 `out/GX9LDR_NOVAHOLD.BIN` 相同；按键字 **0 次读**；novahold 三套件在 `KEYADDR=0` 下 124 项全过 |

### 3.2 `test_novanav_keys.py`：K0–K10（149 项）

| 场景 | 证明什么 | 关键数字 `[O]` |
|---|---|---|
| K1 | 0→1→2→1，像素级正确，读取次数 | reads=8（7+latch）、navbands=15、redraws=3、keys=4 |
| K2 | 无变化零成本；按住不重复；松开不算 | 4 次空转 0 次重画；按住后仍 1 次 |
| K3 | 只写两行（逐字节） | 76,568/345,600 px；矩形外 0；394 行相同；卡区 0 |
| K4 | `KEYADDR=0` == novahold | 帧/band 哈希/字段全等；reads=0 |
| K5 | BACK 立即释放（走 novahold 的释放路径） | frames=2 suppressed=1，egl=1，漏斗恢复 |
| K6 | HOLD 仍能释放（按键逻辑没吃掉超时） | clock+1500ms ⇒ 这一交换换出去 |
| K7 | 坏 KEYADDR 被拒绝且**不读** | 5 个坏地址：0 reads、keybad=1、页面与 novahold 相同 |
| K8 | 地址开、掩码全 0 ⇒ 不动作 | 4 次交换 reads=5，redraws=0，sel=0，0 字节变化 |
| K9 | 按键字**只读** | 整个会话对按键页 **0 次写**；keys=6；BACK 释放 |
| K10 | CFG 真的能覆盖默认值 | `KEY_DOWN=0x20` 生效、默认位失效；`KEY_BACK=0` 不退出；最终 keys=1 |

### 3.3 回归：novahold 的三套件跑本二进制（`KEYADDR=0`）

`test_novanav_regression.py` 给每个场景的 CFG 追加 `KEYADDR=0`（novahold 的件不知道这个键；默认值现在是
实测地址，而 harness 不映射 `0x062191A8`），然后**原封不动**执行那三套件（不改 `port/gx9/novahold/`
任何文件；用 `runpy` 只读执行，且关掉 `__pycache__`）。

```
test_novahold_unicorn.py   124 checks, 0 failed   (像素/band 哈希/抑制/释放/探针/5 条 fail-closed/
                                                   RERENDER/INTACT/pass-through/CFG fallback/pair order)
test_novahold_repair.py    PASS -- 损坏帧被按带修回，且只重合成 1 个 band
test_novahold_idxflip.py   PASS -- idxflips=0 冻结成立；把索引挪一下 => idxflips=1
REGRESSION PASS: all 3 novahold suites pass on out/GX9LDR_NOVANAV.BIN with KEYADDR=0
```

### 3.4 静态红线（`check_novanav.py`：170 项）

novahold 的 16 组全部保留（卡 ABI、可加载性、上游 gfx/assets 哈希、字体、页面、钩子契约、stub 形状、
B.W、地址政策、Thumb 位、0x70/0x40000000 红线、栈预算、卡契约、来源、合并符号），并新增/改写：

* 第 5 组：行级接口 4 个符号 + 反汇编里确实调到了 `ui_draw_row`；
* 第 13 组：**两行键链 408 B**（`hook_swap→nav_key→nav_move→nav_redraw_rows→ui_draw_row→row→g_textb_r→…`），
  连同原 192 B 常规链 / 720 B RERENDER 链一起卡在预算内；
* 第 15 组：`ui.c`/`ui.h` 用"上游 + 三处编辑"**重建后逐字节比较**；
* 第 16 组：`ui_nav_sel` 是 1 个字且在 `.bss`（`init_mem` 清零 ⇒ 没有 CFG 也从第 0 行开始）；
* 第 17 组：7 个 CFG 键名、13 个日志 token、**实测按键字 `0x062191A8` 就是编译进去的默认值**、
  该地址本身满足载荷自己的窗口/对齐规则。

### 3.5 复现

```sh
sh port/gx9/novanav/build_novanav.sh
#  1 stub → 2 编译 → 3 链接 → 4 GXLD → 5 静态 170 → 6 交互 149 → 7 回归 124+repair+idxflip → 8 复制
```

产物：`out/GX9LDR_NOVANAV.BIN`；证据：`port/gx9/novanav/out/{build-info.txt,novanav.disasm.txt,novanav.readelf.txt,novanav.nm.txt}`。

---

## 4. 关键数字

| 项 | 值 |
|---|---|
| 载荷 | 178,860 B（novahold 177,320 B，**+1,540 B**） |
| `_end` / 余量 | `0x00A61788` / 858,232 B 到 `slot_end` |
| `ui_nav_sel` | `0x00A61748`，4 B，`.bss` |
| `nav_redraw_rows` | `0x00A143D8`，232 B |
| 一次移动的重画 | 5 / 10 band，2 行，468×86 ×2 矩形 |
| 一次移动写/变化的像素 | 写 80,496 px（两行矩形 468×86×2），其中 76,568 px 发生变化，矩形外 0 |
| 读取次数 | 每个进入 poll 的交换 **1** 次；安装 1 次 latch |
| 栈 | 常规钩链 192 B；两行键链 408 B；整页 RERENDER 链 720 B |

---

## 5. 等按键地址回来后要改哪一行

> 现在已经有实测值了（本版默认就是它）。这一节回答"以后要换地址 / 要加动作时改哪里"。

**首选：一行代码都不用改。** 卡上 `NOVAHOLD.CFG` 就是接口：

```
KEYADDR=0x062191A8      # 换地址就改这里；写 0 就是关闭
KEY_UP=0x08
KEY_DOWN=0x10
KEY_SET=0x1000
KEY_BACK=0x80
KEY_AFAE=0x400
SEL=0
```

要改**载荷里的默认值**（新固件换了地址、或想让空卡直接对）：

| 要改什么 | 哪一行 | 改成什么 | 改完怎么验 |
|---|---|---|---|
| 默认按键字 | `port/gx9/novanav/novanav.c:148`（`#define DEF_KEYADDR`） | 新的 u32 | `check_novanav.py` 第 17 组会比对 `KEY_WORD` 常量 —— **同时改 `check_novanav.py` 里的 `KEY_WORD`**，否则静态检查故意失败 |
| 默认掩码 | `novanav.c:149-153`（`DEF_KEY_UP/DOWN/SET/BACK/AFAE`） | 新位值 | `test_novanav_keys.py` K9 会读日志里的 `m_*` 复核 |
| 起始选中行 | `novanav.c:984` 的 `cfg.sel0`（或卡上 `SEL=`） | 0..3 | 整页 oracle 用的 `SEL=n` 走的是同一条路 |
| 按键字不是 32 位整字（例如要 `p_peek16` 或要右移） | `novanav.c:635`（`u32 kw = p_peek32(cfg.keyaddr);` 唯一一行） | `p_peek16(...) >> n` 等 | 读钩计数断言不变；`keyreads` 仍是 1/交换 |
| 窗口/对齐规则要变 | `novanav.c:541`（`t6 = cfg.keyaddr >> 26;` 那三行） | 新判据 | K7 的坏地址表跟着加 |
| 新增一个键（比如 DISP） | `novanav.c:522`（`nav_key`）+ `cfg_t`/`cfg_default`/`cfg_parse`/日志 | 照 `KEY_AFAE` 的样子三处加 | K10 的覆盖测试照抄 |
| **要按住连发** | `novanav.c:630` 的 poll 块内（字没变的分支） | 用 `p_ticks()` 记"上次触发"，按住超过 N ms 且 `press` 之外再发一次 `nav_key(held & masks)`；再加一个 `KEY_REPEAT_MS` CFG 键（默认 0 = 关） | 测试里 `m.clock += N` 后调 `wrapper()` 即可断言（K6 就是这么推进时钟的） |
| **要让预览卡跟着选中刷新** | `novanav.c:480`（`nav_redraw_rows`）+ `ui.c` 的 `preview()` | 见 §6.1：这会把"只改两行"变成"改两行 + 卡区"，K3 的断言要同步改成"卡区除外的行不变" | — |
| 要让 `SET` 改值 | `novanav.c:522` 的 `SET` 分支 + `ui.c` 的 `preview()` | 改 `it->val` 后重画该行 + 预览卡 | — |

---

## 6. 已知边界与风险

### 6.1 预览卡不随选中刷新（有意）

要求写的是"重画只重画受影响的两行（不要整页重画）"，而右侧预览卡在 `x=492..708`、`y=86..438`，
**跨越全部四行**。若让它跟着选中变，被写的像素就会落到"未受影响的行"里，K3 那条"未受影响的行逐字节
相同"就不再成立。所以本版严格只画两行：移动后列表高亮是对的、行内容是对的，**预览卡仍显示第 0 行
（Language）的内容**。这是可测量的事实（K3 断言卡区 0 px 被写），不是遗漏。
要改的话：在 `nav_redraw_rows` 里加第三个矩形（卡区），把 `present_rect` 也用它跑一遍，
并把 K3 的"未受影响的行"改成"卡区以外的行"。成本：每次移动多 216×352 px 的合成与写。

### 6.2 `SET` / `AFAE` 只解码、只计数

按任务范围，本版只做"选中移动 + 重画"。`SET` 要改值就得重画预览卡（§6.1），所以先进日志；
`AFAE` 这张菜单用不到，同样只计数。两者都在 `nav_key` 里有明确的落点。

### 6.3 没有按住连发

实测掩码是"当前按住"的瞬时值，按住时字不变 ⇒ 按设计只触发一次。lead 已提示要做连发得自己用
`p_ticks()` 计时；插入点见 §5 最后几行。本版没做：它会在 swap 钩子里引入时间状态，且 4 行的页面
一下一下按就够用。

### 6.4 按键字的缓存一致性 `[I]`

载荷用 `p_peek32`（volatile load）读。若该字被 DMA 或另一个核更新而 CPU 侧是 cacheable 映射，
可能读到旧值。真机上尚无证据表明需要 `dcache_clean_inv`；如果第一次飞行出现"按了要等一会才动"，
第一个要查的就是这里（在 poll 前对该地址做一次 `plat_dcache_clean_inv`，成本 1 条 cache 指令）。

### 6.5 窗口内但未映射的地址 `[D]`

载荷只能检查"在 RAM 窗口内 + 4 字节对齐"。窗口内但没映射的字，读它就是一次 data abort（在真机上
会带走 GUI 任务）。没有 abort 处理器的载荷无法预先探测映射，所以这条只能靠操作员先确认地址可读
（`out/ramdump/` 里验证过再填）。

### 6.6 `KEY_BACK` 是推断值

`0x80` 来自上游 GX80 的 `K_FN2`（`plat.h:45`），GX9 上尚未实测。它是 CFG 键、日志里打印实际生效值，
真机一测就能确认或改掉；即使错了，最坏情况是"按 Fn2 不退出"，`FRAMES/HOLD` 仍会释放。
`KEY_UP/DOWN/SET/AFAE` 是实测值。

### 6.7 CFG 缓冲 511 B

沿用 novahold 的 `char cfgbuf[512]`：文件超过 511 字节会被截断（后面的键静默不生效）。卡包那份 451 B。
若以后 CFG 要变长，改 `novanav.c` 的 `cfgbuf` 大小即可（只影响 .bss +512 B/倍）。

### 6.8 真机未验证

unicorn 能证明的是逻辑与像素（真实 wrapper/漏斗字节、真实字体、真实表面记录），证明不了：按键字在
真机上的缓存行为、`eglWaitClient` 在按压时的实际耗时、以及"两行重画"在 GUI 任务里的实际时延。
第一次真机飞行建议：`PROBE=1 DRAW=1 INTACT=1`，按几次上下，然后看日志的
`keys/sel/keyreads/redraws/navbands` 与屏幕上的高亮是否一致。

---

## 7. 交付物

### 7.1 载荷与证据

| 文件 | 大小 | sha256 |
|---|---|---|
| `out/GX9LDR_NOVANAV.BIN` | 178,860 B | `d3d8dd6e499036a0a559a33426e7226901598c5728d793532ae05fb9704bc1cf` |

### 7.2 桌面卡包 `C:\Users\Administrator\Desktop\GX9卡-交互框架\`

| 文件 | 大小 | sha256（前 16） | 说明 |
|---|---|---|---|
| `GX9LDR.BIN` | 178,860 B | `d3d8dd6e499036a0` | 本版载荷 |
| `NOVAHOLD.CFG` | 451 B | `f206b7499697a7de` | **实测值**：`KEYADDR=0x062191A8` + 五个掩码 |
| `NOVALANG.BIN` | 35,396 B | `fbefb33a1b4cff34` | 中文语言包（本版是英文页，载荷暂不加载；与已飞过的中文卡同一份） |
| `怎么用.txt` | 4,129 B | `2abfa0ef571a6def` | 现场说明：该看到什么、能按什么、日志怎么读、CFG 怎么改、边界 |

卡上 CFG 已用真载荷验过 `[O]`：`cfg=14`（14 个键全部解析）、`keyaddr=0x062191A8`、`keybad=0`、五个
掩码正确；按一次「下」⇒ sel 0→1，只改 76,568 px（矩形外 0）；按两次 ⇒ sel=2、`redraws=2 navbands=10`；
按 Back ⇒ `egl=1`、漏斗 4 字节恢复、`keys=3 keyreads=5 sel=2 verdict=HOOKED-THEN-RELEASED frames=5
suppressed=4`。

### 7.3 代码

`port/gx9/novanav/`：`novanav.c`、`ui.c`、`ui.h`、`ui_i18n.c`、`plat_gx9.{c,h}`、`sites.h`、`stub.S`、
`blob.S`、`novanav.ld`、`check_novanav.py`、`test_novanav_keys.py`、`test_novanav_regression.py`、
`build_novanav.sh`，以及卡包的仓库源 `card/GX9卡-交互框架/{NOVAHOLD.CFG,怎么用.txt}`（与桌面卡包逐字节相同）。
