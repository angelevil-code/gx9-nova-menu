# NOVA-HOLD：冻结交换 + 在冻结的帧上画真正的 NOVA 界面

> 生成：2026-12-06 · 角色 `nova-hold` · 项目 NOVA-GX9（Panasonic Lumix DC-GX9 固件移植）
> 只读输入：`port/gx9/PAYLOAD-RULES.md`、`reports/{frame-hook,nova-ui,swap-hook-constants,L1-BENCH-CARD,nova-display-port,surface-hunt}.md`、
> `repo/developer/src/{gfx.c,assets.c,gfx.h,plat.h,menu.h,pages.c,menu.c,disp.c}`、`repo/developer/docs/DESIGN.md`、
> `out/gx9_memplan.json`、`out/gx9_dec/05_postboot1.bin`、`out/loader_gx9.bin`、`out/hwlogs/NVADRAW.LOG`、
> `port/gx9/{hookdraw,nova_ui,nova_min}/**`（只读、复制，未改）
> 写出（仅这几处）：`port/gx9/novahold/**`、`out/GX9LDR_NOVAHOLD.BIN`、`out/bench/card-L3b/**`、本文件。
> **未改** `repo/`、`CURRENT.md`、`_todo.json`、任何既有 `reports/*.md`、`port/gx9/hookdraw/**`、`port/gx9/nova_ui/**`、`port/gx9/nova_min/**`。
> 标注：`[O]` 直接观测（可逐字节/逐指令复核）、`[D]` 机械推导、`[I]` 推断（须真机确认）。

---

## 0. 一页纸

| 问题 | 答复 |
|---|---|
| **产物** | `out/GX9LDR_NOVAHOLD.BIN` = **176,780 B**，sha256 `1826d3a7c0167fbe66839305c3e61b7d9193799941e034ce8dd5e58955d55546`（两次全量构建同值 `[O]`） |
| **体积构成** | `.text 175,812 + .data 968 + .got 68 + .bss 141,501`（符号跨度 141,504）；1 MiB 上限的 **16.9 %**；比 NOVAUI **+3,368 B**、比 DISPHOLD **+168,200 B** `[O]` |
| **`_end`** | **`0x00A60F04`**，距 memplan `slot_end 0x00B33000` 还有 **860,412 B**（`0xD20FC`）；远低于 hole end `0xC40000` `[O]` |
| **行为** | 开机 → 等 3 s → 读表面记录 → 只读探针 → **装钩**（漏斗 `0x0480A442` → 48 B 近端 stub `0x03E9F098`）→ **重读记录** → 把 NOVA `Interface` 页渲染进当前前台帧 → 每次交换被抑制 N 次（`*idxp=现索引` + `eglWaitClient` + 返回 1）→ 预算到 → 恢复原 4 字节、让**这一次**交换真的发生（不 `buf_copy`）`[O]` |
| **验证** | **静态 133 项 + unicorn 124 项全过**（跑真二进制、执行 `05_postboot1.bin` 里真实的 wrapper `0x047F420A` 与漏斗 `0x0480A442`；**720×480 = 345,600 像素与独立 oracle 逐像素 0 差异**；负控 + 5 条 fail-closed）`[O]` |
| **渲染策略（结论）** | **渲染一次 + 抑制 N 次**；`RERENDER=0` 默认。相机遇上的每帧渲染约 **25 ms**（`DESIGN.md:78`），60 Hz 预算 16.67 ms ⇒ 每帧重渲必然掉帧；页面是静态的，重渲只能"修损坏"不能"出新内容"。`RERENDER=N` 留给真机诊断（见 §2.1）`[D]` |
| **平台层** | 两份 `plat_gx9.c/h` **逐字节相同**（sha256 `63eecfaa…`/`2c29f353…`，本来就都是 `nova_min` 的副本）⇒ 合并 = **只保留一份** + 合并后的符号表（§1.3）；没有任何一方的 `p_*` 覆盖另一方的语义 |
| **bss/data 打架吗** | **不打架，但必须共享一个 band buffer**：两者各有一个 `u32[720*48]`（138,240 B）；合并后只有 **1 个** `band_buf`。合并 bss 141,501 B，而"两份直接相加"是 280,666 B ⇒ 省 **139,165 B**，也避免两条渲染路径各看一块缓冲的隐性错位（§2.3） |
| **入口顺序** | **先装钩、再重读记录、最后画**。先画的话，画完到装钩之间任何一次真交换都会把我们那帧换走，冻结下来的会是固件的帧（§2.4） |
| **还差什么** | 相机证据（plane A 会不会叠在冻结帧上、`eglWaitClient` 真机语义、25 ms 是否成立、释放后固件帧是否新鲜）；另有两个**既有载荷**的隐患：DISPHOLD 的卡片路径是双反斜杠、DISPHOLD 的 `entry` 有"记录读得太早"的竞态（§3.5）。逐条见 §5 |

---

## 1. 架构与符号合并

### 1.1 文件集与来源（复制，不是 fork）

| 文件 | 来源 | 说明 |
|---|---|---|
| `novahold.c` | **新写**（861 行） | 合并载荷本体：配置、记录校验、像素守卫、装钩/卸钩、抑制钩、渲染、探针、日志、入口 |
| `novahold.ld` | 新写（2 行） | `ENTRY(entry)` + `INCLUDE ../nova_payload_gx9.ld`（基址 `0x00A13000`，`_end ≤ 0xB33000` 由链接脚本断言） |
| `build_novahold.sh` | 新写 | 一条命令：编译 → 链接 → GXLD → 静态 133 → unicorn 124 → 复制交付 |
| `check_novahold.py` | 新写 | 静态红线；复用 `check_min` 的 ELF 读取与 `check_ui.scan_constants`（扫描"真实函数内"的常量） |
| `test_novahold_unicorn.py` | 新写 | 14 个场景、124 条断言；独立 B.W 编解码器 + `ui_oracle` 逐像素 oracle |
| `plat_gx9.c/.h` | **逐字节复制** `port/gx9/nova_min/` | checker 第 15 组断言 sha256 相同 |
| `sites.h`、`stub.S`、`blob.S` | **逐字节复制** `port/gx9/hookdraw/` | 钩点/字面量/stub 的字节证据不重新发明；48 B stub 与 DISPHOLD 完全相同 |
| `ui.c`、`ui.h`、`ui_i18n.c` | **逐字节复制** `port/gx9/nova_ui/` | `Interface` 页代码原样；checker 断言 sha256 相同 |

> 这条"复制而不修改"不是洁癖：它让**已经验过的字节**（stub 48 B、B.W、页面的 30 次文本调用/221 个字形）原封不动地进入最终产物，静态检查只需证明"没漂移"。`[O]`

### 1.2 运行流程

```
entry(loader_status)                                   [novahold.c:784]
  init_mem()                                            .data LMA->VMA, .bss=0
  cfg_load()                                            a:\NOVAHOLD.CFG，缺失则 a:\HOOKDRAW.CFG
  dly_tsk(SETTLE=3000)                                  等固件把 UI/扫描输出拉起来
  rec_load(SCR_LCD)                                     +0x2C -> 记录；w/h/stride/idx/缓冲对全部校验
  probe_run()        (PROBE=1)                          60x16ms 采样 idx 翻转 + A/B 差 + 4 个平面槽 + 9 个站点
  if !HOOK -> verdict=PROBEONLY, 写日志, 返回            零写入
  st.t0 = p_ticks()
  install()                                             fail-closed 阶梯 (a)..(g)：漏斗字节/字面量/调用者/
                                                        loader 槽/104B 全 0xFF/stub 形状/B.W 回解/stub 回读/站点回读
  st.rr = RERENDER; st.verdict = HOOKED
  rec_load(SCR_LCD)  <<< 关键：装钩后重读               换过前台也不会画错缓冲
  front_looks_like_pixels(front)                        2048 采样 alpha 守卫
  compose(front, stride)                                10 个 band：g_band -> ui_draw_page -> g_band_hash ->
                                                        g_present -> dcache_clean；h0..h9 入库
  写 install 日志；返回

wrapper 0x047F420A  --bl-->  漏斗 0x0480A442          （运行期，GUI 任务）
  [已补丁] b.w 0x03E9F098
    push {r0-r3,r12,lr}
    ldr r3,=hook_swap|1  ; blx r3
    hook_swap(surface, idxp):                            [novahold.c:388]
        frames++
        rec_find(surface) -> 记录；不成立 -> skip，返回 0（放行）
        预算到 -> unhook()（恢复原 4 字节）+ 写终态日志 + 返回 0   <-- 这一次交换真的发生
        INTACT 且每 8 帧 -> 采样 front 与 h_exp 比           （只测，不修）
        RERENDER=N 且倒计时到 -> compose(front)             （默认 N=0，不执行）
        *idxp = 记录里的现索引
        eglWaitClient()（|1，Thumb）                       排空 GPU，代替这次交换
        suppressed++; return 1
    suppress -> movs r0,#1 ; bx lr                     固件以为换过了
    pass     -> 重放 ldr r2,[pc,#0x100] / push {r4,r5,r6,lr}，从 0x0480A446 继续
```

### 1.3 两份 `plat_gx9.c`：合并后的符号表

两份文件**逐字节相同**（`hookdraw/`、`nova_ui/`、`nova_min/` 三个位置同 sha256），所以"合并"不是取舍而是**去重**：`novahold/plat_gx9.c` 只放一份，链接时只有一个定义，不存在"谁覆盖谁"。

`plat_gx9.c` 的完整函数表（19 个）与它在合并载荷里的状态：

| 符号 | 语义（`plat.h`） | DISPHOLD 用 | NOVAUI 用 | NOVAHOLD 链接 |
|---|---|:-:|:-:|:-:|
| `memcpy` / `memset` | 编译器可能发出的 libc 调用 | – | – | 未链接（本载荷无调用） |
| `p_memcpy` / `p_memset` | fw.c:36-37 | – | – | 未链接 |
| `p_ticks` | `sys_ticks`（ms） | ✅ | ✅ | ✅ |
| `p_peek32/16/8` | volatile 读 | ✅ | ✅ | ✅ |
| `p_poke32/16` | volatile 写 | – | – | 未链接 |
| `p_poke8` | volatile 写 | ✅ | – | ✅ |
| `p_file_read` | `fs_open(2,0)/read/close` | ✅ | ✅ | ✅ |
| `p_file_write` | `fs_open(1,1)/write/close`（截断语义，铁律 8） | ✅ | ✅ | ✅ |
| `p_file_remove` | `fs_remove` | – | – | 未链接 |
| `p_fopen/p_fread/p_fclose/p_fseek/p_fsize` | 单流顺序读（`g_stream`） | – | – | 未链接 |
| `p_call` / `p_log` | 通用固件调用 / no-op | – | – | 未链接 |
| 17 个 `PLAT_GX9_ALLOW_UNPORTED` | 显式失败（`-1`/0），绝不假成功 | – | – | 未编译（无该宏） |

合并后实际链接的 7 个（`llvm-nm` 实证）：`p_ticks 0x00A154A2`、`p_peek32/16/8 0x00A154AC..B4`、`p_poke8 0x00A154B8`、`p_file_read 0x00A154BC`、`p_file_write 0x00A154FE`。

**为什么不会语义互踩**：
1. `p_peek*`/`p_poke*` 是无状态 volatile 访问器，两边语义本来就一样（都抄自 fw.c:40-76）；
2. `p_ticks` 只有一个语义（`sys_ticks`），合并后只用于 HOLD 预算；NOVAUI 原来的"重绘循环计时"被 `RERENDER` 的倒计时取代（不需要第二份时间语义）；
3. 文件 I/O 的 `g_stream` 只属于 `p_fopen` 一族；合并载荷不用流式 API（全部是 `p_file_read`/`p_file_write` 一次性读写），`g_stream` 被 `--gc-sections` 丢掉 ⇒ 不存在"一边打开、另一边截断"的交错；
4. `dly_tsk`/`dcache_clean`/`icache_invalidate_all`/`fs_*` 都来自 `gx9.h` 的同一批入口，没有第二套地址。

### 1.4 内存布局（合并后）

| 段 | 地址 / 大小 | 内容 |
|---|---|---|
| `.hdr` | `0x00A13000` / 8 B | `GXLD` + size word（= 文件长 176,780 = `0x2B28C`） |
| `.text` | `0x00A13008` / 175,812 B | 入口、载荷本体、上游 `gfx.c`、`ui.c`、5 套字模 + 134,272 B `asset_blob`、`icons_M`、字符串 |
| `.got` | `0x00A3DEC0` / 68 B | `-fPIC` 的 17 个字，全部指向本镜像内部（checker 断言，无固件指针泄漏） |
| `.data` | VMA `0x00A3E2C0` / LMA `0x00A3DF04` / 900 B | 页面静态数据（`v_lang` 等）、`MEASURED_FB`、函数指针、`SITES[]`、`TW[]`；`init_mem` 从 LMA 拷到 VMA |
| `.bss` | `0x00A3E644` / 141,501 B | **1 个** `band_buf` 138,240 B + 日志 2,300 B + `cfgbuf` 512 + `st`/`pr`/杂项 |
| `_end` | **`0x00A60F04`** | `__bss_end`（`.bss` 后 3 B 对齐） |

---

## 2. 五个设计点（结论 + 理由）

### 2.1 渲染一次 vs 每帧重渲 —— 结论：**一次**，`RERENDER=0` 默认

| 量 | 值 | 出处 |
|---|---|---|
| 上游设置页渲染（模拟器） | **0.61 ms/帧** | `repo/developer/docs/DESIGN.md:71` |
| 同渲染器在相机上的量级 | **~25 ms/帧** | `repo/developer/docs/DESIGN.md:78` |
| 60 Hz 帧预算 | **16.67 ms** | 1/60 s |
| 每帧重渲的代价 | 25 ms > 16.67 ms ⇒ 每次抑制都超预算；交换点被拖到 ~40 ms/次 ⇒ 上限 ~25 Hz，`FRAMES=300` 的 5 s 冻结会被拉长到 ≥12.5 s | `[D]` |
| 重渲能带来什么 | **零新内容**：页面是静态的（时钟写死 `21:07`，无输入、无菜单状态），重画同一批像素只可能"修复第三方写坏的地方" | `[O]`（`ui.c` 无状态；`novahold.c:335` 只调 `ui_draw_page()`） |
| 重渲的位置 | 在 `hook_swap` 内（交换点），是**最高风险位置**（钩子崩 = 相机 reset，铁律 11）；一次 25 ms 的整帧工作在语义上仍"有界"，但违背该铁律的精神 | `[D]` |
| 栈 | 正常钩子链最深 **184 B**（`hook_swap→log_emit→p_file_write`）；`RERENDER` 页链 **736 B**（`hook_swap→compose→scene→ui_draw_page→preview→wrap_c→g_textb_cfit→glyph_draw→g_fill`） | `out/novahold.su` 等，checker 第 13 组 `[O]` |

⇒ **渲染一次 + 抑制 N 次**。`RERENDER=N`（`N≥1`）在每次被抑制的交换上做一次整帧重画；实现用**倒计时**而不是 `suppressed % N`（运行期取模会拖进 `__aeabi_uidivmod`，链接期就报未定义）。N 的建议：`0`（默认）；`60` = 约 1 次修复/秒、25 ms/1000 ms = 2.5 % 占空比；`1` = 每帧都画，**不可用于 60 fps**。unicorn 里 `RERENDER=2` 已验：第 2、4 次抑制各重画一次、像素恢复到 0 差异、`rerenders=2`、`egl=0`（§3.2 S5）。

### 2.2 两份平台层怎么合 —— 结论：**去重成一份，取"被用到的并集"**

两份 `plat_gx9.c/h` 的 sha256 相同（`63eecfaa…` / `2c29f353…`），本来就是 `nova_min` 的复制品，所以不存在"功能集合取并集"的代码工作；需要证明的是**合并后没有语义分叉**：

- 两边用到的并集 = `{p_ticks, p_peek32, p_peek16, p_peek8, p_poke8, p_file_read, p_file_write}`（§1.3 表），全部由同一份实现提供；`--gc-sections` 只保留这 7 个，静态检查逐个断言存在。
- 有状态的只有 `g_stream`（`p_fopen` 一族）与 `dc_clean_inv` 函数指针；前者未被引用 → 丢弃；后者是合并载荷自己的只读指针（`0x04326778`，ARM 偶数地址）。
- 不存在"一方的 `p_peek32` 覆盖另一方"：链接命令 `--no-undefined`，重复定义会直接链接失败；静态检查还断言 `band_buf`/`hook_swap`/`entry` 各只有一份。

### 2.3 两个载荷的 bss/data 会不会打架 —— 结论：**不会，但共享一个 band buffer**

| 项 | DISPHOLD | NOVAUI | 合并后 |
|---|---:|---:|---:|
| `.bss`（llvm-size） | 140,769 | 139,897 | **141,501** |
| 其中 `band_buf` | 138,240 | 138,240 | **138,240（1 个）** |
| `.data` | 28 | 956 | **968** |
| `_end` | `0x00A377C0` | `0x00A5FB80` | **`0x00A60F04`** |

- 直接相加会是 **280,666 B** bss（两块 band buffer）；合并后 141,501 B ⇒ **省 139,165 B** `[O]`。
- 更重要的不是容量而是**语义**：两条渲染路径（`compose()` 与原来的 `render_band()`）必须看同一块 `band_buf`，否则"画进 band 的像素"和"`g_present` 读的像素"可能来自不同缓冲——这类错位在单测里不一定暴露，真机上就是花屏/半帧。合并文件天然只有一份。
- 上限对照：`out/gx9_memplan.json` 的 `slot_end = 0xB33000`；`_end 0xA60F04`，余 **860,412 B**；文件 176,780 B ≤ 1 MiB；`.data` 900 B < 链接脚本的 8 KiB 槽。`[O]`

### 2.4 入口顺序 —— 结论：**先装钩，再重读记录，最后渲染**

1. 先渲染再装钩：画完到装钩之间（`install` 要做 ~20 次读、48 B stub 写、4 B 站点写、两次 cache flush）随时可能发生一次**真交换**；一交换，我们刚画的那块就成了 back，屏幕换回固件的帧，随后装钩"冻结"的是**固件的帧**，不是我们的。
2. 装钩后 front 不再改变（没有真交换），此时读记录/画 front 才是无竞态的。
3. **装钩后必须重读记录**（`novahold.c:832`）：`SETTLE=3000` + `PROBE`（60×16 ms = 960 ms）期间 UI 完全可能已经翻过前台；若沿用装钩前读到的 `front`，就会画到 back 上——屏幕继续显示固件帧，而日志仍写 `HOOKED`。这是 DISPHOLD `entry` 现存的一个竞态（§3.5-b），NOVA-HOLD 特意避开。
4. 日志语义因此变强：`when=install verdict=HOOKED composed=1` 成立 ⇒ "钩已装 + 我们画的那一帧正在被扫描"（DRAW=0 时 `composed=0` 表示故意只冻结）。

### 2.5 释放后要不要恢复固件画面 —— 结论：**不 `buf_copy`，让那一次交换真的发生**

`frame-hook.md §5.4/§8.1` 的释放路径：预算到 → 恢复漏斗原 4 字节 → `return 0`（放行）→ 固件自己的 `eglSwapBuffers` + 驱动提交 + `str r0,[r4]` 把新索引写回 → wrapper 再写记录 `+0x0E`。屏幕从"我们的帧"切到**固件的 back buffer**——那正是固件在冻结期间一直画的缓冲。

- **不做 copy** 的理由：(a) 我们只有 `front`，固件的"最新一帧"在 back 里，且它的内容我们无法命名；(b) 1.4 MB（可见 720×480）的拷贝比一次交换慢，还要抢 GPU 正在用的缓冲；(c) DISPHOLD 已验证的释放就是"让交换发生"，改它需要新的真机证据。
- unicorn 证据（S1）：释放后 `egl=1/submit=1/idx→0`、站点恢复 `0xB5704A40`，而 `FB_B` 区域与运行前快照**逐字节相同** ⇒ 释放确实没有拷贝；下一帧由固件自己画。
- 代价：若 GUI 在冻结期间没有画过新帧，释放后显示的是**固件的一帧旧画面**（仍是固件自己的内容，不是我们的残留）；下一次 UI 事件/重绘即更新。`[I]`（真机观察项）

---

## 3. 验证证据（全部离线、可复跑）

### 3.1 静态红线：133 项全过（`check_novahold.py`）

| 组 | 断言 | 数 |
|---|---|---:|
| 1 卡片 ABI | `GXLD`、size 字 == 文件长 == LMA 跨度、入口 `base+8+Thumb`、`_end ≤ 0xB33000` 且 `< 0xC40000`、≤ 1 MiB | 8 |
| 2 可加载性 | 0 未定义符号、0 重定位节、`.data` 加载源字节 == 节内容、`.data` 是唯一 LMA≠VMA 段、`.got` 17 个字全在本镜像内 | 7 |
| 3 上游渲染器 | 14 个 `g_*` 符号 + 6 个有函数体 + `gfx.c` sha256 `24569969…` 不变 | 21 |
| 4 上游字模 | 5 套字体 + `icons_M` + `asset_blob` 恰 134,272 B + 5 张字形表 + `assets.c` sha256 `71a41f48…` 不变 | 14 |
| 5 页面层 | `ui_*` 5 个符号、`scene()` 分支到 `ui_draw_page`（实际是 `bne.w` 尾调用，不是 `bl`） | 6 |
| 6 页面文本 | `Interface/Language/Menu style/…` 22 个串都在镜像里 | 1 |
| 7 钩点契约 | 漏斗/原字节/字面量地址/字面量值/stub 槽/loader 槽字/两个实测缓冲/奇数 `eglWaitClient`/`0xB538`（`movw` 物化）/偶数形式不存在 | 11 |
| 8 stub 形状 | 48 B、`push.w {r0-r3,r12,lr}`、hook 字面量 0、site `0x0480A544`、cont `0x0480A447`、恰 1 个 `blx`、`bx lr` 收尾 | 7 |
| 9 B.W | 可编码、独立解码器解回 stub 槽、距离 −9,876,398（9.42 MiB < 16 MiB） | 3 |
| 10 地址策略 | 10 个 GX80 v1.2 值不出现；窗口内物化指针只能是 SDK/9 站点/平面表/记录读/两个实测缓冲/3 个 ARM 缓存入口；无 map 黑名单串 | 15 |
| 11 Thumb 位 | 无偶数固件入口；`fs_*/dly_tsk/sys_ticks` 带 |1；`dcache_clean`/`clean+invalidate` 偶数；`icache` 以 `dcache+0x114`（偶数+偶数）到达 | 5 |
| 12 红线 | `0x40000000` 不作为字出现；`0x70` 不物化、不在可执行代码里（68 个数据命中全在字模/字符串）；无 flash 窗口常量 | 4 |
| 13 栈预算 | 每函数 ≤256 B；正常钩子链 184 B ≤512；`RERENDER` 页链 736 B ≤1024 | 5 |
| 14 卡片契约 | `a:\NOVAHOLD.CFG`、`a:\NOVAHOLD.LOG`、回退 `a:\HOOKDRAW.CFG`、`NOVAHOLD`/`HOOKED-THEN-RELEASED`/`PROBEONLY`/`REFUSE` | 7 |
| 15 合并来源 | `plat_gx9.{c,h}` == `nova_min`；`sites.h/stub.S/blob.S` == `hookdraw`；`ui.{c,h}/ui_i18n.c` == `nova_ui`（8 个文件） | 8 |
| 16 合并符号 | 7 个平台符号、唯一 `band_buf` 138,240 B 在 `.bss`、`hook_swap` 地址为奇数 `0x00A13801`、唯一 `entry` | 11 |

> 两个细节值得记：`0xB538` 不可编码为 Thumb 修改立即数，clang 用 `movw r1,#0xb538`（`novahold.disasm.txt:1182`），字面量池扫描器抓不到，checker 直接扫反汇编；`icache_invalidate_all` 被折成 `movw/movt 0x0432688C` + `add.w #0x114`（`a13fbc..a13fc6`），所以检查"偶数 + 偶数偏移"而不是找 `0x043269A0` 这个字。

### 3.2 unicorn：124 项断言，跑**真二进制 + 真固件字节**

模型：载荷槽 `0x00A13000` + 从 `out/gx9_dec/05_postboot1.bin` 载入的**真实** wrapper `0x047F420A`（26 B）与漏斗 `0x0480A442`（30 B）+ 显示状态 `0x07DF5BE8` + 表面记录 `0x07F98198` + 平面表 `0x05F8D890` + 两个实测缓冲（各 3.6 MiB 的"固件帧"像素图样，A/B 不同）+ loader 槽；`eglSwapBuffers`/驱动提交/`eglWaitClient`/三个 cache 入口/`fs_*`/`dly_tsk`/`sys_ticks` 打桩并计数。代码钩子**只覆盖固件窗口**（`0x03E00000+0x2000000`），页面渲染在 unicorn 里原生跑，单场景 ~1 s。

| 场景 | 断言要点 | 数 |
|---|---|---:|
| **S1 默认** `HOOK=1 FRAMES=3 DRAW=1` | 装钩日志 `HOOKED why=0`；站点 4 B == 参考编码器 `94f6299e`；stub 48 B 落在 `0x03E9F098`、hook 字面量 `0x00A13801`（奇数）；**720×480 每像素 == `ui_oracle` 输出（345,600 px，0 差异）**；整块 8 MiB 窗口 == 快照 + 仅前台 720×480 补丁（back/守卫/右侧 560 列/≥480 行未动）；**10 个 band 哈希 == oracle**；`tw=2572`；3 次抑制：`egl=0 submit=0 eglw=3`、记录索引 `1→1`、holding 期间日志不变；第 4 次释放：站点恢复、`egl=1 submit=1`、索引→0、终态 `HOOKED-THEN-RELEASED frames=4 suppressed=3 rerenders=0`；**无 `buf_copy`**：回来的 `FB_B` 与快照逐字节相同，我们的帧仍在 `FB_A`；固件窗口除站点+stub 外一个字节没变 | 36 |
| **S2 负控** `HOOK=0` | `PROBEONLY`；站点未补丁；帧缓冲零写；同一次调用**真的**走 `eglSwapBuffers`（1 次）、索引翻到 0 | 7 |
| **S3 只读探针** `PROBE=1 HOOK=0` | 9 行 `P <站点>=0x…,0x…` 与内存逐字相同；`PL0 sel=6 addr=0x19A2C800`；零写入；不补丁 | 7 |
| **S4 只冻结** `DRAW=0 FRAMES=2` | `composed=0`；帧缓冲零字节；2 次抑制仍 `egl=0 submit=0 eglw=2`、索引不变；释放正常 | 8 |
| **S5 重渲旋钮** `RERENDER=2 FRAMES=4` | 画完后改坏一个像素；第 1 次抑制不重画、第 2 次重画且**整帧恢复 0 差异**；`egl=0/eglw=2`；终态 `rerenders=2 suppressed=4 frames=5`；释放恢复 | 16 |
| **S6 完整帧检测** `INTACT=1 FRAMES=9` | 改坏一个像素后 9 次抑制；第 8 次采样 `intact=0/1`（检测到，未修，`rerenders=0`） | 4 |
| **S7 说不清就不抑制** | 记录不再指向实测缓冲对 → 该次交换**放行**：`egl=1 submit=1`、索引由固件写、`suppressed=0`、零像素写 | 8 |
| **S8 五条 fail-closed** | 漏斗改 1 字节 → `REFUSE why=0x21`；字面量漂移 → `0x21`；stub 填充被占 → `0x22`；记录缓冲对不符 → `0x14`；前台不像像素 → `0x16`（装钩后失败：卸钩 + **把 104 B 填回 0xFF**）；每条都零帧缓冲写、站点保持/恢复原字节 | 29 |
| **S9 配置回退** | 卡上只有 `a:\HOOKDRAW.CFG` → `cfgfile=2`，`HOOK=0` 生效 | 3 |
| **S10 记录换序** | 记录把 B 写在前（`a=0x09A2C800`）→ 日志 `front=0x09A2C800`，页面**画在记录指定的那块**，另一块实测缓冲逐字节未动；抑制/释放正常 | 6 |

### 3.3 逐像素比对（最硬的一条）

```
oracle: 720x480, 30 text calls, 221 glyph instances, tw=2572
oracle band hashes: 098109D4 84482AEA D3725B82 CB641D9B FCFC4CE2 39E92E83 A364F314 F0059A64 C272860A 9AF5DCA8
[PASS] S1: 720x480 front buffer == NOVA page pixel by pixel (720x480 = 345600 px)
[PASS] S1: 10 band hashes == oracle
[PASS] S1: logged text-width sum == oracle  (C=2572 py=2572)
```

`ui_oracle.py` 与载荷**不共享代码**：它直接解析 `assets.c` 的 4-bit RLE 字形/cmap/kerning，按 `ui.c` 的布局重画，再由 `g_present` 的整数变换（`(c<<8)|a`）转成 OSD 字。因此"整帧 0 差异"同时钉住 221 个字形实例的每个覆盖像素、10 个 band 的 FNV、以及 29 个字符串（`TW[]` 29 项）的 advance+kerning 总和。`[O]`

### 3.4 可复现

```bash
sh port/gx9/novahold/build_novahold.sh   # 两次全量：编译+链接+静态 133+unicorn 124+复制
run1=1826d3a7c0167fbe66839305c3e61b7d9193799941e034ce8dd5e58955d55546
run2=1826d3a7c0167fbe66839305c3e61b7d9193799941e034ce8dd5e58955d55546
REPRODUCIBLE: identical sha256 across two builds
```

`gfx.c` / `assets.c` 的 sha256 与既有报告一致（`24569969…` / `71a41f48…`），checker 每组都复核。`[O]`

### 3.5 顺手发现的两个既有载荷问题（不在我的写域，未改）

| # | 问题 | 证据 | 影响 / 建议 |
|---|---|---|---|
| a | **DISPHOLD 的卡片路径是双反斜杠**：C 源里是 `"a:\\\\HOOKDRAW.CFG"`（4 个反斜杠）⇒ 镜像里是 `a:\\HOOKDRAW.CFG`（两个反斜杠） | `port/gx9/hookdraw/hookdraw.c:56-57`；`out/GX9LDR_DISPHOLD.BIN` 里该串为 `a:\\\\HOOKDRAW.CFG`（Python `repr`），而所有**上机验证过**的载荷（`out/GX9LDR_NOVADRAW.BIN`、`out/hwlogs/NVADRAW.LOG` 真实存在）都是单反斜杠 `a:\NVADDR.TXT` | `[O]` 字节；`[I]` 固件 `fs_open` 是否容忍双分隔符。若不容忍，**L1 卡的 `HOOKDRAW.CFG` 不会被读到**（DRAW 回默认 1，屏上出现棋盘，破坏 L1 的"只改一个变量"），`HOOKDRAW.LOG` 也可能不出现。建议 L1 前先确认日志是否出现；或把这条当"未知"，用 NOVAHOLD 的 `DRAW=0` 飞行替代 L1 的冻结验证（本载荷用单反斜杠 + `a:\HOOKDRAW.CFG` 回退，`cfgfile=2` 已在 unicorn 验过） |
| b | **DISPHOLD 的 `entry` 有"记录读得太早"的竞态**：先 `rec_load`（:675）→ `probe_run` 60×16 ms ≈ 960 ms（:687）→ `install`（:698）→ 用**探针前**读到的 `r.front` 画（:708） | `port/gx9/hookdraw/hookdraw.c:675,687,698,708` | `[D]` 探针期间只要发生一次真交换，`r.front` 已是 back ⇒ L2（DRAW=1）会把画面画到非扫描缓冲，屏幕继续显示固件帧，日志却写 `HOOKED`。**L1 不受影响**（DRAW=0）。L2 前建议采用 NOVAHOLD 的做法：装钩后重读记录再画（`novahold.c:832`） |

> 这两条都不改旧文件（写域限制），只报告。第 (a) 条与本轮 L3 的关系见 §4.1。

### 3.6 一条真实（unicorn）日志

```
NOVA-GX9 NOVAHOLD v1 gxld=0x0002B28C when=final verdict=HOOKED-THEN-RELEASED why=0x00000000 cfg=8 cfgfile=1 site=0x0480A442 slot=0x03E9F098 stub=48
rec=0x07F98198 surf=0x0977A200 idx=1 w=1280 h=720 stride=5120 front=0x09DB0800 back=0x09A2C800 mfb=0x09DB0800/0x09A2C800
frames=3 suppressed=2 passed=1 skip=0 eglw=2 rerenders=0 intact=0/0 composed=1 held_ms=0 band0=0x098109D4
ui=Interface rows=4 sel=0 tw=2572
bands=10 h0=098109D4 h1=84482AEA h2=D3725B82 h3=CB641D9B h4=FCFC4CE2 h5=39E92E83 h6=A364F314 h7=F0059A64 h8=C272860A h9=9AF5DCA8
probe=1 n=60 flips=0 dAB=64
PL0 out=0 sel=6 addr=0x19A2C800 sq=0x00000050 w=720 h=720
PL1..PL3 out=0 sel=0 addr=0x00000000 …
P SWAP=0xB5704A40,0x460C3A14
P VISSITE=… / P VISFN=… / P LOCKA=… / P LOCKR=… / P EGLW=… / P PLANE=… / P DCACHE=… / P UITASK=…
```

---

## 4. 上机步骤与判据（**L3 必须在 L1 通过后才跑**）

### 4.1 前置：L1 必须已通过

按 `reports/L1-BENCH-CARD.md`：
- 阶段 A：`P3` 钩子在（`0x0407D030` → `0x03E9F000`）、`P4` loader 288 B 与 `out/loader_gx9.bin` 相同、`P6` 版本 `0x0154`；
- 阶段 B/C：卡上出现 `HOOKDRAW.LOG`、`frames>0`、**`idx_before == idx_after`**、屏上不变/不黑不花。

> **若 L1 没通过（尤其"没有日志"），不要跑 L3**：分不清是钩点、loader、还是路径问题。注意 §3.5-a：L1 的 DISPHOLD 路径带双反斜杠，若"没有日志但屏上出现棋盘"，优先怀疑它，而不是重刷固件。

### 4.2 卡上放什么（`out/bench/card-L3b/`）

```
a:\GX9LDR.BIN     = out/GX9LDR_NOVAHOLD.BIN（176,780 B，sha256 1826d3a7…）
a:\NOVAHOLD.CFG   = HOOK=1 FRAMES=600 HOLD=15000 SETTLE=3000 PROBE=1 DRAW=1 INTACT=1 RERENDER=0
a:\CARD-L3B.TXT   （给操作者看的说明，固件不读）
```

### 4.3 飞行顺序（一次只改一个变量）

| 飞次 | 配置 | 目的 | 屏上 | 日志判据 |
|---|---|---|---|---|
| **L3a** | `DRAW=0` | **只冻结**（第二次证明"新载荷的钩子仍然挂在每帧上"，与 L1 同构但多了探针/守卫/单反斜杠路径） | **完全不变** | `verdict=HOOKED`、`composed=0`、`suppressed>0`、`eglw==suppressed`、`idx` 与 entry 日志相同 |
| **L3b** | `DRAW=1`（卡上的默认） | **冻结 + 画 NOVA `Interface` 页** | 左 720×480 出现 §3.2 的页面（顶栏 `NOVA │ Interface │ 21:07`、4 行、第 0 行灰底+3 px 琥珀条、右侧预览卡、底部键位条）；右侧 144 px 保留固件内容；**不闪** | 见 §4.4 |

> L3a 的 CFG 需要 PC 改 `DRAW=1`→`DRAW=0` 再写卡；若相机/读卡器不在手边，也可以直接跑 L3b，但"画面不对"时少一层定位。

### 4.4 日志判据（`a:\NOVAHOLD.LOG`，每条都能一眼判）

| # | 判据 | 通过意味着 | 不符时说明 |
|---|---|---|---|
| 1 | 文件存在 | loader 链通、`a:\NOVAHOLD.LOG` 路径正确 | 没有日志 → §4.1 / 卡片 / 文件名 |
| 2 | `when=install verdict=HOOKED why=0x00000000 composed=1` | 写前断言全过（漏斗/字面量/调用者/loader 槽/104 B/stub 形状/B.W/回读）、钩子装上、页面已画 | `REFUSE why=0x21/0x22/0x24/0x25/0x26/0x27` → 字节断言失败，**一个字节没写**；`0x14` → 记录不是实测缓冲对；`0x16` → 前台不像像素（SETTLE 太早） |
| 3 | `front=0x09A2C800` 或 `front=0x09DB0800`，`mfb=0x09DB0800/0x09A2C800` | 画的是实测缓冲之一、且来自记录 | 别的值 ⇒ 记录/地址策略异常 |
| 4 | `tw=2572`、`ui=Interface rows=4 sel=0` | 页面代码路径跑通 | 不符 ⇒ 镜像/页面漂移 |
| 5 | `bands=10 h0=098109D4 … h9=9AF5DCA8`（与 §3.2 的 10 个值逐字相同） | **真机上也把整页画对了**（逐 band FNV 是独立于日志文本的硬指标） | 任一不符 ⇒ 渲染/字模/像素路径问题 |
| 6 | `frames=suppressed+1` 且 `suppressed≥1`、`eglw==suppressed`、`passed=1` | 每次抑制都排空了 GPU、最后一次是真交换 | `eglw<suppressed` ⇒ `0x047F83AE` 语义不对；`suppressed=0` ⇒ 钩子没被调到（看 `skip`/`why`） |
| 7 | **entry 日志的 `idx` == 终态日志的 `idx`** | 冻结期间前台索引从未改变（L1 判据 3 的等价物） | 变了 ⇒ 还有第二条改索引的路 |
| 8 | `intact=k/m`，`k==m` | 冻结期间**没有别的硬件层/任务写这块缓冲** | `k<m` ⇒ 有第三方在写 front（plane A / GUI 另一条路），页面会被局部覆盖 |
| 9 | `rerenders=0`（RERENDER=0） | 没有在钩子里重画 | — |
| 10 | `PL0 sel=6`；`PL1..PL3` 若 `sel=18/19/20` 且 `addr!=0` | 只是**预判** plane A/B/C 是否在用 | 与 §5-1 的已知失败模式对照 |

### 4.5 失败分支与回退

| 现象 | 最可能原因 | 下一步 |
|---|---|---|
| 没有 `NOVAHOLD.LOG` | 卡片/loader/文件名；或（若沿用 L1 卡的 DISPHOLD）§3.5-a 的双反斜杠 | 复核 P3/P4/P6；用本载荷的单反斜杠路径重试 |
| 有日志但 `verdict=REFUSE` | 写前断言不符（固件不是 1.54 / loader 槽被占 / 记录变了） | 带日志回来；**不要**盲目重试写 |
| `HOOKED` 但屏上一点没变 | `DRAW=0`；或 `composed=0`；或画到了 back（检查 `front` 与 entry/final `idx`） | 改 `DRAW=1`；把 `SETTLE` 加到 5000 让记录稳定 |
| 页面出现但**闪** | 抑制没生效（`suppressed` 不涨 / `eglw<suppressed` / `idx` 在变） | 回 L1 判据 3；不要继续 |
| 页面**局部被吃**/半帧 | 第三方写 front（plane A 或 GUI） | 看 `intact=k/m`；这是 A1 另外两件套（applier/平面源）的活，见 §5 |
| 相机自己重启 | 钩子内异常 | 拔电池；带日志回来分析（`loader3` abort 会 reset，铁律 11） |
| 想中止 | 冻结到 `FRAMES=600/HOLD=15000` 会自动释放；随时可关机 | 只写 RAM，断电即恢复；没碰 flash/EEPROM |

---

## 5. 还差什么

| # | 缺什么 | 影响 | 怎么拿到 |
|---|---|---|---|
| 1 | **plane A / 硬件叠加层**（`disp.c:220-227` 的已知失败模式） | 冻结帧上可能复现直方图/水平仪；本载荷只做交换抑制，**不钩 applier**（GX9 的 `v[0..10]` 记录布局未测，钩了就是猜） | 真机日志 `PL0..PL3` 先预判；要根治需 applier 钩 + 平面源钉住（A1 另两件套，`reports/frame-hook.md §9`） |
| 2 | **"front 不会被第三方写"的所有权假设** | `INTACT` 每 8 帧采样 band 0 的 8×8 网格，能**测**不能**防**；若 GUI 的下一帧目标其实是 front（而不是 back），页面会被逐步覆盖 | L3b 的 `intact=k/m` 就是判据；持续 `k<m` ⇒ 需要 applier/平面源，或改为"每 N 帧重渲"（`RERENDER=60`）应急 |
| 3 | **释放后的"新鲜度"** | 若 GUI 在冻结期间完全空闲，释放后回到的固件帧可能是冻结前的一帧（内容仍是固件的，不是我们的） | 真机观察；必要时在释放前等一个 UI 事件（不在本版） |
| 4 | **真机耗时** | 25 ms/帧来自 `DESIGN.md:78` 的同代机量级，GX9 未测；`RERENDER=1` 是否真的 >16.7 ms 需实测 | L3b 日志的 `held_ms/frames` 可反推交换频率；`RERENDER` 试验单独飞 |
| 5 | **`eglWaitClient` 的真机语义** | 若它阻塞，UI 会卡顿（`suppressed` 增长变慢）；若它不是排空而是空操作，GPU 队列可能与我们的写竞争 | 看 `eglw` 与画面；A 线早已把它列为中风险（`frame-hook.md §8.2`） |
| 6 | **只接受实测缓冲对** | 若某模式（回放/TV out）记录指向别的缓冲，会 `REFUSE why=0x14`（fail-closed，不是崩溃） | 先 `PROBE=1` 看 `rec/front/back`；需要的话再扩白名单（要有证据） |
| 7 | **输入/时钟/多语言** | 页面是静态快照（时钟写死 `21:07`，无按键） | 同 NOVAUI 的 TODO（`reports/nova-ui.md §7`） |
| 8 | **HUD 所有权守卫** | 本页不透明、整屏接管，不需要；一旦要在 live view 上叠加/Peek 就必须加（`hud.h:15-22`） | 后续叠加页时实现 |
| 9 | **既有载荷的两条隐患** | §3.5 的 DISPHOLD 双反斜杠 + entry 竞态；会影响 L1/L2 的判读 | 由写域负责人修 `port/gx9/hookdraw/hookdraw.c`（本轮未改） |

---

## 6. 复现

```bash
cd nova-gx9
sh port/gx9/novahold/build_novahold.sh          # 编译 -> 静态 133 -> unicorn 124 -> 交付
python port/gx9/novahold/check_novahold.py --elf port/gx9/novahold/out/novahold.elf \
  --bin port/gx9/novahold/out/novahold.bin --disasm port/gx9/novahold/out/novahold.disasm.txt
python port/gx9/novahold/test_novahold_unicorn.py --bin out/GX9LDR_NOVAHOLD.BIN
cat port/gx9/novahold/out/build-info.txt         # size / sha256 / _end / 上游 hash
```

| 结论 | 出处 |
|---|---|
| 漏斗/字面量/stub/唯一调用者 | `sites.h`（复制自 `hookdraw`）、`reports/swap-hook-constants.md §1.1-1.3, §4` |
| 抑制/释放/三件套的机制原意 | `repo/developer/src/disp.c:11-36,55-89,153-241`；`reports/frame-hook.md §5.4/§8.1` |
| 页面内容/几何/配色/字体 | `repo/developer/src/{pages.c:226-242,274,menu.c:17-18,28-40,895-983,gfx.c,assets.c}`；`reports/nova-ui.md §3` |
| 耗时量级 | `repo/developer/docs/DESIGN.md:71,78` |
| 实测帧缓冲/记录/平面表 | `reports/{surface-hunt,plane-present,nova-display-port}.md`；`_todo.json` T137/T138 |
| 本产物数字 | `port/gx9/novahold/out/build-info.txt`、`novahold.size.txt`、`build-run{1,2}.log` |
| 逐像素 oracle | `port/gx9/nova_ui/ui_oracle.py`（只读引用，未复制/未改） |

---

## lead 补记（2026-12-06 后续轮）

本文 §风险 把「冻结帧所有权」列为最大风险。现已加 `REPAIR`（默认 1）：
采样点发现帧被破坏 → 当场 re-compose（代价只在真坏时付；`RERENDER=1` 才是每帧重画）。
证据与边界见 `reports/nova-hold-zh.md §7`，测试 `port/gx9/novahold/test_novahold_repair.py`。
**这只把"测"变成"修"，"防"仍要 T147 的可见性 applier + 平面源钉住，需要上机测记录布局。**
